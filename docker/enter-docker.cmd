@echo off
chcp 65001 >nul
setlocal
set "ADTOOLBOX_DOCKER_DIR=%~dp0"
wsl.exe -d Ubuntu-24.04 --cd "%ADTOOLBOX_DOCKER_DIR%." --exec bash ./enter-docker.sh %*
if errorlevel 1 pause
