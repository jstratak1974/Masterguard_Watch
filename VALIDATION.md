# Acceptance checklist — Masterguard Watch 1.0

## Completed without real UPS hardware

* Python 3.12 Linux: 33 automated tests (unittest discovery). Includes replay of protocol examples, simulated polling and offscreen Qt dashboard/editor, settings guard checks, timeout/partial writes, wrong address and identity, USB framing/fragmentation, alarms, loss/recovery, event retention, read-back failure and no-repeat behavior.
* Linux PyInstaller folder build plus --smoke successful. The startup check imports the application, checks libusb-package and runs a simulated read. The Windows build additionally checks for the native libusb backend.
* Runtime wheels resolved for CPython 3.12 / Windows AMD64; the packages included qwindows.dll, qoffscreen.dll, QtWidgets and the libusb DLL. No wheels or precompiled EXE are shipped in this source ZIP.
* NOT tested: physical UPS or live SS configuration, actual WinUSB driver or USB transfers, PPSet coexistence, native Windows build, tray notifications/registry login, Windows suspend and resume, device-specific firmware layouts or actual runtime calibration. Simulation and example frames do not establish firmware compatibility.

## Check on Windows, in order

- [ ] Extract the entire folder, run install.bat, test.bat and demo.bat. No admin elevation for the app. In demo change Normal → Bypass + failure → USB lost → Normal. Check the tray/status and Activity. USB loss must not leave healthy-looking live values.
- [ ] In demo select Maintenance. Open Device settings; pick a different simulated value, acknowledge, type APPLY 07 for the simulated address and verify. Return to the monitor. No real UPS is contacted.
- [ ] Check the actual UPS bridge with check_usb.bat and USB_SETUP.md. If any existing vendor client is required, use a dedicated test PC rather than disrupting it.
- [ ] Start run.bat. Compare WH identity, Q3, live alarms and history against the front panel/other verified reference. Save the report. Raw FLT and the dashboard answer different questions. Do not erase the history. Verify the app can be paused, resumed and exited from the tray.
- [ ] Confirm Windows sign-in startup on a test PC and that notifications are permitted. Never induce an outage to test. Use the simulator instead.
- [ ] To build: build.bat. Keep the whole dist folder. Exit any source instance, run the packaged application with --demo first, then test read-only mode.
- [ ] Never use the editor to test USB connectivity. If the UPS is alarmed or in bypass, keep settings unchanged. Have a technician assess the fault independently. Additional testing under controlled bench conditions is required before any hardware write.

## Troubleshooting information to share privately

Windows edition, Device Manager problem code and service name, check_usb.bat result with unique IDs redacted, dashboard message and raw read-only report (remove the serial number in GSN). No passwords are needed. Do not send power commands or modify settings to collect a report.
