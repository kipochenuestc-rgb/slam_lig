@echo off
chcp 65001 >nul
wsl.exe -d Ubuntu-24.04 --cd "%~dp0." --exec bash ./rqt-graph.sh %*
if errorlevel 1 pause
