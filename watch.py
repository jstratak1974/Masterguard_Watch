"""Single-owner polling state machine. Background reads cannot route to the editor."""

import csv, json, os, time
from pathlib import Path
from datetime import date, timedelta
from protocol import parse
from engine import stamp, identify, read, live, condition, Editor, Demo, open_device

DEFAULTS = dict(period=5, warning=90, low=20, notify=True, retention=30)
METRICS = {
    "input_v": "Input voltage",
    "output_v": "Output voltage",
    "frequency_hz": "Input frequency",
    "load_pct": "Output load",
    "charge_pct": "Battery charge",
    "runtime_s": "Runtime estimate",
    "cell_v": "Voltage per cell",
    "pack_v": "Pack estimate",
    "temperature_c": "UPS temperature",
}
MODES = ["Normal", "Bypass + failure", "Mains lost", "Low battery", "USB lost", "Maintenance"]


def home(demo):
    path = (
        Path(os.environ.get("LOCALAPPDATA", Path.home() / ".local" / "share"))
        / "MasterguardWatch"
        / ("Simulation" if demo else "USB")
    )
    path.mkdir(parents=True, exist_ok=True)
    return path


def prefs(path):
    try:
        v = json.loads((path / "preferences.json").read_text(encoding="utf-8"))
        if not isinstance(v, dict) or type(v.get("notify")) is not bool:
            raise ValueError()
        for key, a, b in [
            ("period", 2, 60),
            ("warning", 50, 100),
            ("low", 5, 50),
            ("retention", 1, 365),
        ]:
            if type(v.get(key)) is not int or not a <= v[key] <= b:
                raise ValueError()
        return {k: v[k] for k in DEFAULTS}
    except (OSError, ValueError, AssertionError, AttributeError):
        return DEFAULTS.copy()


def save_prefs(path, values):
    tmp = path / "preferences.tmp"
    tmp.write_text(json.dumps(values, indent=2), encoding="utf-8")
    tmp.replace(path / "preferences.json")


class Journal:
    def __init__(self, path):
        self.path = path
        self.day = None
        self.last = 0

    def append(self, which, row, retention):
        day = date.today()
        if self.day != day:
            cutoff = (day - timedelta(days=retention - 1)).isoformat()
            for pattern in ["events-????-??-??.csv", "samples-????-??-??.csv"]:
                for f in self.path.glob(pattern):
                    if f.stem[-10:] < cutoff:
                        f.unlink(missing_ok=True)
            self.day = day
        file = self.path / f"{which}-{day.isoformat()}.csv"
        with file.open("a", newline="", encoding="utf-8") as fp:
            w = csv.writer(fp)
            if fp.tell() == 0:
                w.writerow(
                    ["time", "category", "detail"]
                    if which == "events"
                    else ["time", "model", "address", "condition", *METRICS, "status_bits", "test_bits"]
                )
            w.writerow(row)

    def sample(self, h, q, cond, retention):
        self.append(
            "samples",
            [
                q["time"],
                h["model"],
                q["address"],
                cond,
                *[q[k] for k in METRICS],
                "B:" + q["status_bits"],
                "T:" + q["test_bits"],
            ],
            retention,
        )

    def recent(self):
        from collections import deque

        out = deque(maxlen=150)
        for f in sorted(self.path.glob("events-*.csv"))[-4:]:
            with f.open(encoding="utf-8") as fp:
                it = csv.reader(fp)
                next(it, None)
                out.extend(x for x in it if len(x) == 3)
        return list(out)


class Session:
    def __init__(self, path, demo=False, factory=None):
        self.path = path
        self.demo = Demo() if demo else None
        self.factory = (lambda: self.demo) if demo else (factory or open_device)
        self.link = None
        self.hw = None
        self.editor = Editor(path / "changes.jsonl")
        self.history = None
        self.slow = 0
        self.optional = 0
        self.device = None
        self.history_error = ""

    def close(self):
        self.editor.ticket = None
        if self.link:
            try:
                self.link.close()
            finally:
                self.link = None
                self.hw = None

    def connect(self):
        if not self.link:
            self.link = self.factory()
        if not self.hw:
            self.hw = identify(self.link)
            self.slow = 0
            self.history = None
            self.optional = 0
            self.history_error = ""
        return self.hw

    def run(self, action, arg=None):
        if action == "exit":
            self.close()
            return {}
        if action == "pause":
            self.close()
            return {}
        if action == "mode":
            if not self.demo or arg not in MODES:
                raise ValueError("Not a simulation")
            self.demo.mode = arg
            self.slow = 0
        if self.demo and self.demo.mode == "USB lost":
            self.close()
            raise RuntimeError("Simulated USB cable disconnection")
        if action == "apply":
            if not self.link:
                raise RuntimeError("Session ended; read settings again.")
            try:
                return self.editor.apply(self.link, *arg)
            finally:
                self.close()
        if action == "inspect":
            self.connect()
            return self.editor.inspect(self.link)
        if action not in ("poll", "mode", "refresh", "details"):
            raise ValueError("Unknown monitoring operation")
        if action == "details":
            logs = {}
            try:
                if not self.link:
                    self.link = self.factory()
                name = "WH"
                try:
                    logs[name] = self.link.query(name)
                    addr = parse(name, logs[name])["address"]
                    for name in ("Q3", "GS", "GSN", "GBS", "FLT"):
                        logs[name] = self.link.query(name, addr)
                except Exception as e:
                    logs["error"] = name + ": " + str(e)
                return logs
            finally:
                self.close()
        h = self.connect()
        addr = h["address"]
        # A fresh Q3 is mandatory. Optional diagnostic errors cannot create a fake healthy state.
        q = live(self.link, h)
        reply = dict(hw=h, live=q, source="Simulator" if self.demo else self.link.label)
        if time.monotonic() >= self.slow or action == "refresh":
            n = ("FLT", "GBS")[self.optional % 2]
            self.optional += 1
            if action == "refresh":
                n = "FLT"
            self.slow = time.monotonic() + 30
            try:
                reply[n] = read(self.link, n, addr)
            except Exception as e:
                reply["aux_error"] = n + ": " + str(e)
        return reply


class State:
    """Return one event per distinct live/communication transition, never on every tick."""

    def __init__(self):
        self.level = "waiting"
        self.message = "Connecting to the UPS…"
        self.active = None
        self.faults = None

    def change(self, level, msg):
        if (level, msg) == (self.level, self.message):
            return
        prev = self.level
        self.level, self.message = level, msg
        if level == "normal":
            return ("Recovered" if prev not in ("waiting", "paused") else "Connected", msg)
        return (level.title(), msg)

    def update(self, payload, cfg):
        triggered = []
        d = payload["live"]
        lvl, info = condition(d, cfg["warning"], cfg["low"])
        item = self.change(lvl, info)
        if item:
            triggered.append(item)
        if "FLT" in payload:
            records = [r for r in payload["FLT"] if r["code"] != "0"]
            if records != self.faults and records:
                triggered.append(
                    (
                        "Stored history" if self.faults is None else "History changed",
                        " / ".join(
                            f"{r['code']} {r['description']} [{r['raw_value']}] @ {r['device_time']}"
                            for r in records
                        ),
                    )
                )
            self.faults = records
        return triggered
