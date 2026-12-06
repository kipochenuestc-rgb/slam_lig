@echo off
setlocal
wsl.exe -d Ubuntu-24.04 --cd "%~dp0." -- bash ./run-map-demo.sh
if not errorlevel 1 exit /b 0
echo Autoware startup failed. See the error above.
pause
exit /b 1
