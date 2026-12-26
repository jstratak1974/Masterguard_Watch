"""USB session, isolated simulator, alarms and exclusive, audited settings."""

from dataclasses import dataclass, replace, asdict
from datetime import datetime
import os, json, time, math, re
from protocol import parse, command


def stamp():
    return datetime.now().astimezone().isoformat(timespec="seconds")


def read(link, name, addr="00"):
    return parse(name, link.query(name, addr), addr)


def identify(link):
    hw = read(link, "WH")
    if not 1 <= hw["cells"] <= 100:
        raise ValueError("Invalid cell count")
    return hw


def live(link, hw):
    d = read(link, "Q3", hw["address"])
    d["pack_v"] = round(d["cell_v"] * hw["cells"], 2)
    d["time"] = stamp()
    return d


def reasons(d, warning=90, low=20):
    rules = [
        ("ups_failed", "UPS failure"),
        ("bypass", "Bypass active"),
        ("utility_fail", "Utility failure"),
        ("shutdown_active", "Shutdown active"),
        ("battery_low", "Battery low"),
        ("battery_disconnected", "Battery disconnected"),
        ("replace_battery", "Battery service due"),
        ("parallel_error", "Parallel error"),
        ("test_running", "Test running"),
    ]
    tags = [label for bit, label in rules if d[bit]]
    if d["test_result"] == "Failed":
        tags.append("Battery test failed")
    if d["load_pct"] >= warning:
        tags.append("High load")
    if d["charge_pct"] <= low:
        tags.append("Low charge")
    if d["output_v"] == 0:
        tags.append("No output voltage reported")
    return tags


def condition(d, warning=90, low=20):
    tags = reasons(d, warning, low)
    if (
        d["ups_failed"]
        or d["battery_low"]
        or d["battery_disconnected"]
        or d["shutdown_active"]
        or d["parallel_error"]
        or not d["output_v"]
    ):
        return "critical", "  ·  ".join(tags)
    if tags:
        return "warning", "  ·  ".join(tags)
    return "normal", "Mains available  ·  No listed alarms"


FIELDS = {"beeper": "UPS audible alarm", "packs": "External battery cabinets", "id": "Communication ID"}


def display(field, value):
    if field == "beeper":
        return ("Disabled", "Enabled")[value]
    return f"{value:02d}" if field == "id" else str(value)


@dataclass(frozen=True)
class Snapshot:
    model: str
    serial: str
    fw: str
    aux: str
    cells: int
    id: int
    packs: int
    beeper: int


def snapshot(link):
    h = identify(link)
    a = h["address"]
    sn = read(link, "GSN", a)
    cfg = read(link, "GS", a)
    if cfg["packs"] != h["packs"]:
        raise ValueError("WH and GS disagree about the external batteries")
    if len(sn) < 5 or len(set(sn.strip())) < 2:
        raise ValueError("Missing or placeholder UPS serial number")
    return Snapshot(h["model"], sn, h["firmware"], h["firmware_aux"], h["cells"], **cfg)


def plan(old, field, new):
    # Only three fixed-format, single-field settings. No raw send function in the UI.
    if not isinstance(old, Snapshot) or type(new) is not int or field not in FIELDS:
        raise ValueError("Unsupported setting")
    if old.model not in ("A1000", "A1000-19") or old.cells != 18 or not old.serial.strip():
        raise ValueError("Writes require a positively identified A1000 with 18 cells and serial number.")
    limits = {"id": 99, "beeper": 1, "packs": 2}
    for k, maxval in limits.items():
        if type(getattr(old, k)) is not int or not 0 <= getattr(old, k) <= maxval:
            raise ValueError("Unexpected stored parameters")
    if not 0 <= new <= limits[field] or getattr(old, field) == new:
        raise ValueError("Select a different value in the supported range")
    data = {"id": f"{new:02d}--", "beeper": f"---{new}", "packs": f"--{new}-"}[field]
    return f"SS{data},{old.id:02d}", replace(old, **{field: new})


def guard(data):
    flags = reasons(data)
    if (
        flags
        or data["test_result"] not in ("Not running", "Passed")
        or data["test_bits"][2] == "1"
        or data["status_bits"] != "00000000"
        or data["load_pct"] != 0
        or not 1.8 <= data["cell_v"] <= 2.5
        or not 160 <= data["input_v"] <= 276
        or not 47 <= data["frequency_hz"] <= 53
        or not 198 <= data["output_v"] <= 254
    ):
        raise ValueError(
            "Settings locked: require normal 230 V / 50 Hz online status, no alarms, no test and 0% load. "
            + ", ".join(flags)
        )


def audit(path, record):
    with path.open("a", encoding="utf-8") as f:
        f.write(json.dumps(dict(time=stamp(), **record), ensure_ascii=True) + "\n")
        f.flush()
        os.fsync(f.fileno())


class Editor:
    """Exclusive and one-use review; never retry a write, even on timeouts."""

    def __init__(self, path):
        self.path = path
        self.ticket = None
        self.blocked = False

    def inspect(self, link):
        self.ticket = None
        state = snapshot(link)
        q = read(link, "Q3", f"{state.id:02d}")
        if self.blocked:
            return state, "Uncertain result. End the session and verify with PPSet before another edit."
        try:
            if state.model not in ("A1000", "A1000-19") or state.cells != 18:
                raise ValueError("Only an 18-cell A1000 is eligible")
            guard(q)
        except ValueError as e:
            return state, str(e)
        self.ticket = (state, time.monotonic())
        return state, ""

    def apply(self, link, review, field, new, confirmation, ack):
        ticket, self.ticket = self.ticket, None
        if not ticket or ticket[0] != review or self.blocked or time.monotonic() - ticket[1] > 75:
            raise ValueError("Review expired or missing. Read settings again.")
        required = f"APPLY {review.id:02d}"
        if ack is not True or confirmation != required:
            raise ValueError("Missing explicit confirmation")
        wire, expected = plan(review, field, new)
        if snapshot(link) != review:
            raise ValueError("Identity or settings changed. No write sent.")
        guard(read(link, "Q3", f"{review.id:02d}"))
        if time.monotonic() - ticket[1] > 75:
            raise ValueError("Review expired")
        entry = {"before": asdict(review), "target": asdict(expected), "field": field}
        audit(self.path, dict(entry, outcome="Prepared"))
        self.blocked = True
        try:
            link.send_setting(wire)
            time.sleep(0.65)
            after = snapshot(link)
            if after != expected:
                raise ValueError("Read-back differs from the intended configuration")
            audit(self.path, dict(entry, outcome="Verified", after=asdict(after)))
        except Exception as exc:
            try:
                audit(self.path, dict(entry, outcome="Unverified", error=str(exc)))
            except OSError:
                pass
            raise RuntimeError(f"Outcome UNKNOWN — do not repeat. Verify with PPSet. {exc}") from exc
        self.blocked = False
        return after


def open_device():
    from bridge import devices, PhoenixtecLink

    rows = devices()
    if not rows:
        raise ConnectionError(
            "No accessible 06DA:0002 device. Check driver (Code 28), cable and other UPS software."
        )
    if len(rows) != 1:
        raise ConnectionError("Multiple USB bridges found. Connect only one for identification.")
    link = PhoenixtecLink()
    link.open(rows[0][1], 2.5)
    return link


class Demo:
    """Memory-only USB replacement; never imports a USB backend."""

    def __init__(self):
        self.addr = "07"
        self.packs = 0
        self.beeper = 1
        self.mode = "Normal"
        self.i = 0
        self.connected = True

    def close(self):
        pass

    def query(self, name, address="00"):
        command(name, address)
        a = self.addr
        if name == "WH":
            title = f"A 1000  + {self.packs} Bat Pack"
            return f"({a} 10.08 03.09 {title:30} {self.packs} 230 50.00 018 02.30 006.00 017.00 018 10 40 160 276 47.00 53.00"
        if name == "Q3":
            self.i += 1
            x = math.sin(self.i * 0.56)
            mains = "Mains lost" in self.mode
            fault = self.mode == "Bypass + failure"
            low = self.mode == "Low battery"
            load = 0 if self.mode == "Maintenance" else 11 + int(4 * x)
            v = 0 if mains or low else 235.2 + 1.6 * x
            inp = f"{v:05.1f}"
            batt = 1.84 if low else 2.05 if mains else 2.28 + 0.012 * x
            bits = "11000000" if low else "10000000" if mains else "00110000" if fault else "00000000"
            pct = 8 if low else 62 if mains else 96
            rt = "001.04" if low else "033.17"
            return f"({a} {inp} 235.1 230.0 {load:03d} 49.9 {batt:05.2f} 21.3 {rt} {pct:03d} {bits} 00000000"
        if address != a:
            raise ValueError("Address mismatch")
        if name == "GSN":
            return f"({a},SSN=DEMO-A1000  0001"
        if name == "GS":
            return f"({a},{a} {self.packs} {self.beeper}"
        if name == "GBS":
            return f"({a},096 0033 0000 1000 1000 1000 100 02.28"
        if name == "FLT":
            return f"({a},1 0511 0000:00:08:36 9 0010 0000:00:06:46 " + " ".join(
                ["0 0000 0000:00:00:00"] * 3
            )
        raise ValueError(name)

    def send_setting(self, msg):
        if not msg.endswith("," + self.addr):
            raise ValueError("Bad destination")
        if msg[2:5] == "---":
            self.beeper = int(msg[5])
        elif msg[2:4] == "--":
            self.packs = int(msg[4])
        else:
            self.addr = msg[2:4]
