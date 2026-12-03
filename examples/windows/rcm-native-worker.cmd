@echo off
rem Double-click this file to make this Windows 11 computer an rcm worker, without WSL.
rem It runs rcm-native-worker.ps1 next to it, and downloads that file first when it is missing.
setlocal
set "url=https://raw.githubusercontent.com/monocsp/remote_ci_monitor/v0.15.1/examples/windows/rcm-native-worker.ps1"
set "script=%~dp0rcm-native-worker.ps1"
if not exist "%script%" set "script=%TEMP%\rcm-native-worker.ps1"
if not exist "%~dp0rcm-native-worker.ps1" powershell -NoProfile -ExecutionPolicy Bypass -Command "$ProgressPreference = 'SilentlyContinue'; Invoke-WebRequest -UseBasicParsing $env:url -OutFile $env:script"
powershell -NoProfile -ExecutionPolicy Bypass -File "%script%" %*
pause
