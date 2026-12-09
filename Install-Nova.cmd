@echo off
cd /d "%~dp0"
where py >nul 2>nul
if errorlevel 1 (
  python install_apk.py --nova --mode proxy
) else (
  py -3 install_apk.py --nova --mode proxy
)
pause
