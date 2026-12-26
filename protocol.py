"""Masterguard A-series ASCII protocol. Independent Python implementation.
Reference: NUT nutdrv_qx_masterguard.c (Edgar Fuss, 2020–2021), see README.
"""

import re, math

FAULTS = dict(
    zip(
        "0123456789ABCDEF",
        [
            "None",
            "DC bus fault",
            "Inverter fault",
            "Overtemperature",
            "Battery overvoltage",
            "Battery-mode overload",
            "Bypass-mode overload",
            "Inverter output short circuit",
            "Fan locked",
            "Battery fault",
            "Charger fault",
            "Emergency power-off",
            "Parallel operation error",
            "MCU communication error",
            "Reserved",
            "Reserved",
        ],
    )
)
TESTS = [
    "Not running",
    "Running",
    "Passed",
    "Failed",
    "Not possible",
    "Aborted",
    "Runtime calibration running",
    "Unknown",
]
READ = ("WH", "Q3", "GBS", "FLT", "GS", "GSN")
ADDRESSED = {"GBS", "FLT", "GS", "GSN"}


def command(name, address="00"):
    if name not in READ:
        raise ValueError("Command not allowed")
    if not re.fullmatch(r"[0-9]{2}", address):
        raise ValueError("Invalid slave address")
    return name + ("," + address if name in ADDRESSED else "")


def number(s):
    v = float(s)
    if not math.isfinite(v):
        raise ValueError("Non-finite number")
    return v


def duration(s):
    m, sec = s.split(".")
    if not 0 <= int(sec) < 60:
        raise ValueError("Invalid seconds")
    return int(m) * 60 + int(sec)


def flags(b, t=None):
    if not re.fullmatch("[01]{8}", b) or (t is not None and not re.fullmatch("[01]{8}", t)):
        raise ValueError("Invalid flags")
    out = dict(
        utility_fail=b[0] == "1",
        battery_low=b[1] == "1",
        bypass=b[2] == "1",
        ups_failed=b[3] == "1",
        offline_type=b[4] == "1",
        test_running=b[5] == "1",
        shutdown_active=b[6] == "1",
        status_bits=b,
    )
    if t is not None:
        out.update(
            replace_battery=t[3] == "1",
            battery_disconnected=t[4] == "1",
            parallel_error=t[1] == "1",
            test_result=TESTS[int(t[5:], 2)],
            test_bits=t,
        )
    return out


def addressed(s, addr):
    if not s.startswith("(" + addr + ","):
        raise ValueError("Wrong or missing reply address")
    return s[4:]


def parse(name, raw, address="00"):
    s = raw.strip("\r\n")
    if not s.startswith("("):
        raise ValueError("Unexpected response (possibly unsupported command)")
    if name == "WH":
        if len(s) != 112 or not re.fullmatch(r"\d{2}", s[1:3]):
            raise ValueError("Unknown WH format")
        model = re.match(r"([AE])\s*(\d+)(?=\s|$|-19)", s[16:46])
        if not model or model.groups() not in [("A", n) for n in ("700", "1000", "2000", "3000")]:
            raise ValueError("Not a supported Series A")
        ident = "".join(model.groups()) + ("-19" if "-19" in s[16:46] else "")
        if not re.fullmatch("[0-9]{2}\\.[0-9]{2}", s[4:9]) or not s[47].isdigit():
            raise ValueError("Unknown firmware or pack count")
        return dict(
            packs=int(s[47]),
            address=s[1:3],
            firmware=s[4:9],
            firmware_aux=s[10:15],
            model=ident,
            model_raw=s[16:46].strip(),
            cells=int(s[59:62]),
            configured_cell_v=number(s[63:68]),
            rated_input_v=number(s[49:52]),
            rated_hz=number(s[53:58]),
        )
    if name == "Q3":
        f = s[1:].split()
        if len(f) != 12 or f[0] != address or not re.fullmatch("[0-9]{3}[.][0-5][0-9]", f[8]):
            raise ValueError("Invalid Q3 format or wrong UPS address")
        names = [
            "input_v",
            "input_fault_v",
            "output_v",
            "load_pct",
            "frequency_hz",
            "cell_v",
            "temperature_c",
        ]
        d = dict(zip(names, map(number, f[1:8])))
        d.update(address=f[0], runtime_s=duration(f[8]), charge_pct=number(f[9]), **flags(f[10], f[11]))
        if not (
            0 <= d["charge_pct"] <= 100
            and 0 <= d["load_pct"] <= 999
            and 0 <= d["cell_v"] <= 5
            and 0 <= d["input_v"] <= 999
            and 0 <= d["output_v"] <= 999
            and 0 <= d["frequency_hz"] <= 100
            and -60 <= d["temperature_c"] <= 180
        ):
            raise ValueError("Implausible measurement")
        return d
    if name == "GBS":
        f = addressed(s, address).split()
        if len(f) != 8:
            raise ValueError("Unknown GBS format")
        return dict(
            zip(
                [
                    "charge_pct",
                    "hold_min",
                    "recharge90_min",
                    "ageing_permille",
                    "time_ageing_permille",
                    "cycle_ageing_permille",
                    "calibration_pct",
                    "cell_v",
                ],
                map(number, f),
            )
        )
    if name == "FLT":
        f = addressed(s, address).split()
        if len(f) != 15:
            raise ValueError("Expected five fault records")
        rows = []
        for i in range(0, 15, 3):
            code, val, elapsed = f[i : i + 3]
            if not re.fullmatch(r"\d{4}:\d{2}:\d{2}:\d{2}", elapsed):
                raise ValueError("Invalid fault time")
            number(val)
            rows.append(
                dict(
                    slot=i // 3 + 1,
                    code=code,
                    description=FAULTS.get(code, "Unknown"),
                    raw_value=val,
                    device_time=elapsed,
                )
            )
        return rows
    if name == "GS":
        m = re.fullmatch(r"([0-9]{2}) ([0-9]) ([01])", addressed(s, address))
        if not m or m[1] != address:
            raise ValueError("Inconsistent device settings")
        return {"id": int(m[1]), "packs": int(m[2]), "beeper": int(m[3])}
    if name == "GSN":
        v = addressed(s, address)
        if not re.fullmatch(r"SSN=[ -~]{1,40}", v) or not v[4:].strip():
            raise ValueError("Invalid serial number")
        return v[4:].strip()
    raise ValueError("Unsupported read")
