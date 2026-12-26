"""Phoenixtec native USB transport, based on the on-wire interface described by
NUT nutdrv_qx.c (phoenixtec_command). See README for reference and scope.
Only the matching legacy Masterguard USB bridge is supported.
"""

import time
from protocol import command
import re

VID, PID = 0x06DA, 0x0002
MANUFACTURER, PRODUCT = "Phoenixtec Power", "USB Cable (V2.00)"
ENDPOINT = 0x81


def backend():
    import usb.core
    import usb.backend.libusb1
    import libusb_package

    b = usb.backend.libusb1.get_backend(find_library=libusb_package.find_library)
    if b is None:
        raise RuntimeError(
            "libusb 1.0 backend missing; run install.bat or rebuild the complete distribution."
        )
    return usb.core, b


def key(device):
    return (device.bus, device.address)


def candidates():
    core, b = backend()
    return list(core.find(find_all=True, idVendor=VID, idProduct=PID, backend=b))


def devices():
    # Enumeration reads descriptors already cached by the OS; no UPS commands.
    return [(f"06DA:0002 | bus {d.bus}, address {d.address}", key(d)) for d in candidates()]


def usb_error(exc):
    return (
        f"USB: {exc}. Check Device Manager, close other UPS clients, verify the "
        "WinUSB/libusb-compatible driver, then disconnect/reconnect the data cable. "
        "Command outcome may be unknown; no automatic retry."
    )


def timeout_error(exc):
    return (
        getattr(exc, "backend_error_code", None) == -7
        or getattr(exc, "errno", None) == 110
        or type(exc).__name__ == "USBTimeoutError"
    )


class PhoenixtecLink:
    def __init__(self):
        self.dev = None
        self.interface = None
        self.timeout = 3.0
        self.label = ""
        self.uncertain = False

    def open(self, target, timeout):
        import usb.util

        self.close()
        found = [d for d in candidates() if key(d) == tuple(target)]
        if len(found) != 1:
            raise RuntimeError("USB device selection changed or is ambiguous; refresh devices.")
        d = found[0]
        self.dev = d
        try:
            # Same VID/PID is also used by other bridge protocols. Refuse them.
            maker = usb.util.get_string(d, d.iManufacturer)
            product = usb.util.get_string(d, d.iProduct)
            if maker != MANUFACTURER or product != PRODUCT:
                raise ValueError(
                    f"Unsupported USB descriptors: {maker!r}, {product!r}; expected {MANUFACTURER!r}, {PRODUCT!r}."
                )
            cfg = d.get_active_configuration()
            matches = [
                (it, ep)
                for it in cfg
                for ep in it
                if ep.bEndpointAddress == ENDPOINT
                and (ep.bmAttributes & 3) == 3
                and it.bAlternateSetting == 0
            ]
            if len(matches) != 1:
                raise ValueError("Expected one interrupt-IN endpoint 0x81 on an active interface.")
            idx = matches[0][0].bInterfaceNumber
            usb.util.claim_interface(d, idx)
            self.interface = idx
            self.timeout = float(timeout)
            self.label = f"Native USB {VID:04X}:{PID:04X} | bus {d.bus}, address {d.address} | {maker} / {product}"
            self.uncertain = False
        except Exception as e:
            self.close()
            raise RuntimeError(usb_error(e)) from e

    def close(self):
        if self.dev is not None:
            import usb.util

            try:
                if self.interface is not None:
                    usb.util.release_interface(self.dev, self.interface)
            except Exception:
                pass
            finally:
                try:
                    usb.util.dispose_resources(self.dev)
                except Exception:
                    pass
        self.dev = None
        self.interface = None
        self.label = ""
        self.uncertain = False

    def _drain(self):
        # A late reply must not be interpreted as the next response. Bounded drain;
        # after a failed transfer demand a longer quiet interval, not a write retry.
        quiet = 350 if self.uncertain else 50
        end = time.monotonic() + 2.0
        for _ in range(32):
            if time.monotonic() >= end:
                break
            try:
                self.dev.read(ENDPOINT, 1024, timeout=quiet)
            except Exception as e:
                if timeout_error(e):
                    return
                raise
        raise RuntimeError("USB receive queue did not become idle; reconnect the data cable.")

    def query(self, name, address="00"):
        cmd = command(name, address)
        return self._transfer(cmd, False)

    def send_setting(self, cmd):
        if self.uncertain:
            raise RuntimeError("No write after an uncertain transfer")
        if not re.fullmatch(r"SS(?:[0-9]{2}--|--[0-2]-|---[01]),[0-9]{2}", cmd):
            raise ValueError("Not an allowed setting")
        self._transfer(cmd, True)

    def _transfer(self, cmd, setting):
        if self.dev is None:
            raise RuntimeError("USB closed")
        wire = (cmd + "\r").encode("ascii")
        try:
            self._drain()
            # Vendor OUT, endpoint recipient. Send the complete ASCII command in
            # a single transfer (not eight-byte HID reports).
            written = self.dev.ctrl_transfer(0x42, 0x0D, 0, 0, wire, timeout=1000)
            if written != len(wire):
                raise RuntimeError("Incomplete USB write")
            if setting:
                self.uncertain = False
                return None
            end = time.monotonic() + self.timeout
            reply = bytearray()
            while time.monotonic() < end and len(reply) < 1024:
                remaining = max(1, int((end - time.monotonic()) * 1000))
                chunk = bytes(self.dev.read(ENDPOINT, 1024, timeout=remaining))
                if not chunk:
                    continue
                reply.extend(chunk)
                if len(reply) > 1024:
                    raise ValueError("USB reply too long")
                while b"\r" in reply:
                    frame, _, rest = reply.partition(b"\r")
                    reply = bytearray(rest)
                    frame = frame.strip(b"\n")
                    if not frame or frame == wire[:-1]:
                        continue
                    result = frame.decode("ascii", errors="strict")
                    self.uncertain = False
                    return result
            raise TimeoutError("No complete CR-terminated USB reply")
        except Exception as e:
            self.uncertain = True
            message = (
                "No reply / incomplete USB reply"
                if timeout_error(e) or isinstance(e, TimeoutError)
                else str(e)
            )
            raise RuntimeError(usb_error(message)) from e
