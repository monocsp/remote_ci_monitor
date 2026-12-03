@echo off
rem Double-click this file to make this Windows 11 computer an rcm worker, without WSL.
rem It runs rcm-native-worker.ps1 next to it. When that file is missing it downloads it into a new
rem folder of its own: a file that somebody left in TEMP, or half a download, must never run.
setlocal
set "url=https://raw.githubusercontent.com/monocsp/remote_ci_monitor/v0.15.1/examples/windows/rcm-native-worker.ps1"
set "script=%~dp0rcm-native-worker.ps1"
set "folder="
if not exist "%script%" set "folder=%TEMP%\rcm-native-worker-%RANDOM%%RANDOM%%RANDOM%"
if defined folder set "script=%folder%\rcm-native-worker.ps1"
if defined folder mkdir "%folder%" || (set "folder=" & set "script=")
if defined folder powershell -NoProfile -ExecutionPolicy Bypass -Command "$ErrorActionPreference = 'Stop'; $ProgressPreference = 'SilentlyContinue'; Invoke-WebRequest -UseBasicParsing $env:url -OutFile ($env:script + '.part'); if (@(Get-Content -LiteralPath ($env:script + '.part'))[-1] -ne '# end of rcm-native-worker.ps1') { throw 'the download is not whole' }; Move-Item -LiteralPath ($env:script + '.part') $env:script"
set "code=1"
if not exist "%script%" echo FAILED: the installation script could not be downloaded; nothing was run.
if exist "%script%" powershell -NoProfile -ExecutionPolicy Bypass -File "%script%" %*
if exist "%script%" set "code=%ERRORLEVEL%"
if defined folder rmdir /s /q "%folder%"
rem A double-clicked window closes at the end, so wait for a key, but only when somebody can press one.
powershell -NoProfile -Command "exit [int]([Console]::IsInputRedirected -or -not [Environment]::UserInteractive)" && pause
exit /b %code%
