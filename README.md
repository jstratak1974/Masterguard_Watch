# Masterguard Watch 1.0 — A1000 / native USB

Independent Windows 10/11 x64 Python/PySide6 utility. Based on the supplied USB-capable service tool v2. **Not a vendor release.** Device ID is consistent with the Phoenixtec bridge. Actual firmware, interface and settings support must be verified on your device.
 
The preview folder contains screenshots from the isolated simulator, not measurements from your hardware.

**If the red alarm or bypass is present:** use the monitor only. Do not rely on battery backup, remove mains to test it, force an inverter transfer, clear the record, silence the alarm or change parameters. Arrange qualified UPS service. This utility cannot diagnose a failed DC bus from a single stored number, change the power path or repair a fault. Do not open the enclosure. No automatic shutdown or other protection is provided; this is not a safety system or a substitute for vendor monitoring.

## First use

1. Extract the entire folder to a short writable local path, e.g. C:\UPS\Watch. Install 64-bit Python 3.12 or 3.11 from https://www.python.org/downloads/windows/ with the launcher. No admin rights needed for normal use. Dependencies are downloaded from PyPI, not bundled.
2. Double-click install.bat. This creates a private .venv, not a USB driver. Run demo.bat **before** touching the driver. Look for SIMULATION / NO USB. Change the scenario to Bypass + failure, Low battery or USB lost. Maintenance is a simulated healthy unloaded unit for exercising the editor. Simulation never connects to real hardware. Settings reset on demo restart; simulated logs are separate.
3. For real readings follow USB_SETUP.md, then run.bat. Do not launch PPSet or another USB client at the same time. Only one suitable cable may be connected. The utility starts with WH and requires a valid Q3 before showing live measurements. The address, including a non-default 07, is obtained from the reply. No scanning other addresses or COM ports.
4. Check model, firmware, ID, cell count, mains/output and status against the panel or a separate PPSet session. Use **Battery and UPS → Save raw read-only report**. This may include a serial number. Never share unredacted logs publicly. If the driver is missing, a raw report cannot resolve that; start with check_usb.bat.
5. For this UPS, compare **Overview** with **Stored faults**. The first is the current state; the second is a snapshot of five records. Code 1 = DC bus fault, 9 = battery fault. A history value such as 0511 is kept raw; it is not asserted to be 511 volts. The recorded time is the UPS's own elapsed-time field, not the current Windows clock. Never infer that a fault is fixed just because a record was erased.
6. Only once communication is reliable, set Preferences → Start in the tray when I sign in to Windows → Save preferences. This is a per-user Windows Run entry, NOT a boot service. It runs only in an active sign-in session. Disable it before moving the folder. Monitoring stops on exit, logoff or sleep. Notifications depend on Windows settings. Re-launching reveals the running dashboard. Closing hides the window if the tray is available. Use **Exit monitor** to quit or **Pause and release USB** before using a compatible vendor client.

## Windows executable

Build on Windows, not inside WSL. Run build.bat with an internet connection and a writable folder. This runs the offline tests, builds the windowed EXE with PyInstaller, then checks the packaged imports and simulated identification. It neither installs a Windows USB driver nor opens a real UPS during tests. If the check fails, keep the full console output. The unsigned application is at:

    dist\MasterguardWatch\MasterguardWatch.exe

Keep the complete folder, including _internal. The .bat launchers in the source folder use the virtual environment. For a build use the executable directly; switches are --demo (offline), --tray (background), --settings (one editor session) and --smoke (dependency/startup check only). For source diagnostics run .venv\Scripts\python.exe desktop.py from Command Prompt. Do not run live mode and the older maintenance tool together.

## Monitoring

* Native USB via PyUSB + libusb. The app does not install drivers, initiate battery tests, clear faults, send shutdown commands, or automatically change settings. No network service or remote control.
* A worker thread serializes communication. Live Q3 polling defaults to 5 seconds (2–60). FLT history and GBS battery data alternate roughly every 30 s. A reconnect re-reads WH. Failure invalidates current tiles and backs off up to 60 seconds. Historical readings, device records and trend points are not proof of present status. The chart keeps 240 samples in memory; CSV keeps daily values. Runtime is shown as minutes:seconds, not decimal minutes.
* Default PC-only alarm limits: 90% load, 20% charge. Status changes can trigger a tray notification and an event. There is no separate front panel LED sensor. A bypass indication can have several causes. Lack of a decoded flag is not an electrical safety check.
* Cell voltage is per electrochemical cell. The pack display is Q3 cell voltage × WH series cells. For example, 2.30 V × 18 = 41.4 V estimated; it is not a capacity measurement. The configured WH field is distinct from a live Q3 report.
* Activity → Open data folder: %LOCALAPPDATA%\MasterguardWatch\USB (Simulation for demo). Daily samples and events CSV default to 30 days; cleanup on first write daily. Preferences are local JSON. changes.jsonl records settings and serials, not automatically purged. Keep audit files private. A prepared record without verification means unknown outcome, not success. Special access to the settings mode is a workflow guard, not a security boundary or the OEM expert password.

## Separate device settings

**Never change settings to address a red LED or bypass.** For authorized maintenance only, after service and independent confirmation of the correct hardware and firmware. First practice in the simulator (Maintenance). No real configuration write has been validated on this physical UPS.

* Exit the USB monitor via the tray. Launch device_settings.bat, or the compiled EXE with --settings. An ordinary or sign-in instance cannot apply changes. The modal editor suspends polling and alerts; it closes after approximately 90 seconds without a new review. On return, monitoring resumes in read-only mode. Preferences are always local to the PC.
* Only three choices are exposed: alarm beeper, two-digit protocol ID, and number of external battery cabinets (0–2). This count is NOT the number of internal 12 V batteries, and is not the 18-cell count. If there are no separate external cabinets, leave the count at 0. Changing it can invalidate runtime estimates. Disabling the beeper can remove audible warnings. A new ID may break communications with other clients.
* Guardrails: single identifiable A1000, 18 cells, serial, consistent WH/GS, normal live readings at 230 V / 50 Hz, 0% load, no active bypass/failure/test or battery alerts, plus operator verification that all outputs are physically unloaded. A displayed 0% alone is not proof of unloaded outputs. The guard checks reported flags, not a physical inspection. No access to charging, calibration, cells, thresholds, voltage, fault deletion, reset, raw commands or inverter controls.
* Review one change, check the authorization box and type the exact phrase the screen shows. The current ID must match. A separate Yes/No dialog defaults to No. Review expires after 75 seconds. The application rereads identity, settings and live conditions just before a single allowed SS command. It then verifies the complete configuration again. No automatic retry. On any uncertain result stop, inspect the audit file and have the configuration checked independently before considering further action. PPSet may require its original driver.

## Development and scope

Run test.bat or python -m unittest discover -s tests -v with dependencies installed. No hardware required. See VALIDATION.md. Series A WH parsing also recognizes A700/A2000/A3000 but the target is A1000. Unsupported or malformed data is rejected, not filled with demo values. Earlier RS-232 functionality stays in the original service tool. This build is native USB only.

Protocol references: the supplied MASTERGUARD Series A manual and previous source package, Network UPS Tools [Masterguard subdriver](https://github.com/networkupstools/nut/blob/master/drivers/nutdrv_qx_masterguard.c) (Edgar Fuß, 2020–2021, Mathematisches Institut der Universität Bonn), and [QX Phoenixtec USB transport](https://github.com/networkupstools/nut/blob/master/drivers/nutdrv_qx.c) (NUT contributors). The latter describes the data transfer, descriptor matching and endpoint; it does not certify Windows compatibility. Independent Python implementation with adapted user-provided transport, parser and tests. Distributed under GPL v2 or later; see COPYING.txt. External packages retain their respective licenses. No OEM utilities, passwords or drivers included.
