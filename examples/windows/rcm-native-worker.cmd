@echo off
rem rcm-native-worker.cmd is now rcm-install-windows.cmd. This line forwards every argument.
call "%~dp0rcm-install-windows.cmd" %*
exit /b %ERRORLEVEL%
