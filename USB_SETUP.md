# Native USB setup — Windows 10/11 x64

## What the two Device Manager screenshots tell us

* Device: USB Cable (V2.00)
* Hardware family: USB\VID_06DA&PID_0002 (REV_0006 is a revision, not a COM number).
* Code 28: no driver installed. Windows can read the basic device identifier without offering application access.
* Target: Phoenixtec Power, USB Cable (V2.00), interrupt IN 0x81. ID alone is insufficient; another model uses the same pair. The program refuses nonmatching descriptor strings, ambiguous enumeration and incompatible endpoints before sending a UPS command. The USB manufacturer string is not the Driver Provider field in Device Manager.
* No COM selection, RS-232 baud rate, HID report or generic USB-serial converter driver. This is native Phoenixtec vendor USB. A USB-to-RS232 adapter on the UPS serial socket is a different connection and is **not** supported by this resident utility.

## Safe commissioning sequence

1. Test on a separate authorized Windows PC, not a system relying on the UPS for critical protection. Make sure that loss of communications will not affect protected loads, shutdown supervision or existing monitoring. Do not disconnect UPS power to test communications. Check that the exact USB data cable is the one attached to this UPS. Do not hot-swap batteries.
2. Run check_usb.bat from the extracted folder. It only lists matching PnP devices and, if the Python environment exists, checks libusb enumeration. It does NOT send UPS commands, install drivers, modify policies or prove that Q3 works. Match all hardware ID components before proceeding. A new USB port or a second cable can change enumeration.
3. For Code 28, first check Windows Update and the original signed manufacturer software for the matching driver if you need PPSet. A vendor driver is not necessarily a WinUSB binding. Never replace a functional driver used by another monitoring or shutdown client on a production PC.
4. This program needs a compatible libusb binding. If permitted on a dedicated test PC with no working binding for this interface, use the signed Zadig executable from **https://zadig.akeo.ie/**. Record any existing service/driver name and have a restoration method available. Choose Options → List All Devices if needed. Select ONLY **USB Cable (V2.00)**, double-check **06DA / 0002**, and choose **WinUSB** as the target driver. Stop if multiple matches, a hub/composite parent, a different name/ID or any doubt. Do not select generic HID, an unrelated UPS, the USB controller, mouse or keyboard. Do not disable driver signature enforcement. Use Install Driver only for that confirmed target. No driver binary or automatic binding is included.
5. Check Device Manager again: no yellow warning and a working device. Run check_usb.bat; the intended Windows service is WinUSB. A WinUSB binding may prevent PPSet / other UPS software using the previous vendor driver. Pause releases the application's handle; it does not switch drivers. To restore, use the original vendor installer or the previously saved driver through Device Manager, following local IT policy. Do not cycle the UPS output.
6. Close competing UPS applications if doing so is safe. Run run.bat. A healthy Windows device alone does NOT prove the UPS is healthy. Wait for identification, compare the readings with the actual unit, and verify that the screen is not labelled Simulation. Capture the read-only report. Verify broadly consistent readings and observe a few polls. Do not attempt changes with an unresolved alarm or an unsupported firmware variant.

## If it cannot connect

| Symptom | Next step |
|---|---|
| No PnP entry | Check the PC USB port, known-good data cable, actual hardware ID and UPS communications port. No mains changes. |
| Code 28 | Driver binding is missing. Python installation will not correct it. |
| No backend | Run install.bat. For a build, keep the full dist folder and check the build smoke result. |
| Access denied or device busy | Check WinUSB and other software or services. Do not disable existing protection to test. |
| Descriptor or endpoint mismatch | Stop. Do not edit the allowlist. Save the Device Manager Details page and actual descriptor text for review. |
| WH/Q3 error or repeated timeout | Verify a single directly attached bridge; inspect the read-only report. Unsupported firmware can use different field widths. Do not try writes. |
| Intermittent disconnect | The monitor invalidates its live display and retries read-only identification. It does not reset or power-cycle the interface. |
| Settings unavailable | Normal monitor is intentionally read only. Alarm, load, model, missing or inconsistent replies, or unexpected status may block editing. Do not bypass these checks. |

## References

* Microsoft, Device Manager [Code 28](https://learn.microsoft.com/windows-hardware/drivers/install/cm-prob-failed-install)
* [libusb and Windows](https://github.com/libusb/libusb/wiki/Windows) and [Zadig](https://zadig.akeo.ie/)
* [Network UPS Tools driver source](https://github.com/networkupstools/nut/blob/master/drivers/nutdrv_qx.c), search for PHOENIXTEC_VENDORID and phoenixtec_command
* The supplied MASTERGUARD Series A manual, operating indicators, external cabinets and troubleshooting. Follow the correct model/version service guidance. This is a development aid, not a certified alarm system.
