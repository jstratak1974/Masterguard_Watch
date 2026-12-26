@echo off
setlocal
cd /d "%~dp0"
echo Windows USB identity and driver check. No driver is installed or changed.
powershell.exe -NoProfile -Command "$d = @(Get-PnpDevice -PresentOnly | Where-Object { $_.InstanceId -match '^USB\\VID_06DA.*PID_0002' }); if (!$d.Count) {Write-Host 'No matching USB device present.'}; foreach($p in $d){$p | Format-List FriendlyName,Class,Status,InstanceId; Get-PnpDeviceProperty -InstanceId $p.InstanceId -KeyName DEVPKEY_Device_ProblemCode,DEVPKEY_Device_Service,DEVPKEY_Device_HardwareIds,DEVPKEY_Device_BusReportedDeviceDesc -ErrorAction SilentlyContinue | Format-Table KeyName,Data -Wrap}"
echo Code 28 = no installed driver. Service WinUSB is the intended binding.
if exist .venv\Scripts\python.exe (
  echo Checking libusb enumeration - no UPS commands sent...
  .venv\Scripts\python.exe -c "from bridge import devices; print(devices())"
)
pause
