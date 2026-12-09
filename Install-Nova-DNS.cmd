@echo off
cd /d "%~dp0"
echo Router/hotspot DNS mode: no car proxy settings required.
where py >nul 2>nul
if errorlevel 1 (
  python install_apk.py --nova --mode dns
) else (
  py -3 install_apk.py --nova --mode dns
)
pause
