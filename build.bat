@echo off
setlocal
cd /d "%~dp0"
call install.bat
if errorlevel 1 exit /b 1
set "PY=.venv\Scripts\python.exe"
"%PY%" -m pip install -r requirements-build.txt || goto failed
"%PY%" -m unittest discover -s tests -v || goto failed
"%PY%" -m PyInstaller --clean --noconfirm --onedir --windowed --name MasterguardWatch --collect-all libusb_package --hidden-import usb.backend.libusb1 --hidden-import usb.util desktop.py || goto failed
start "" /wait "dist\MasterguardWatch\MasterguardWatch.exe" --smoke
if errorlevel 1 goto failed
copy /y README.md dist\MasterguardWatch\ >nul
copy /y VALIDATION.md dist\MasterguardWatch\ >nul
copy /y USB_SETUP.md dist\MasterguardWatch\ >nul
copy /y COPYING.txt dist\MasterguardWatch\ >nul
copy /y check_usb.bat dist\MasterguardWatch\ >nul
echo Built and checked dist\MasterguardWatch\MasterguardWatch.exe
echo Keep the complete folder, including _internal.
pause
exit /b 0
:failed
echo Build failed. Review the error above. No USB driver has been installed.
pause
exit /b 1
