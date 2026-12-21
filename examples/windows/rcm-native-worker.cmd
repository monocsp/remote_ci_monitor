@echo off
if exist "%~dp0rcm-install-windows.cmd" call "%~dp0rcm-install-windows.cmd" %* & call exit /b %%ERRORLEVEL%%
echo rcm-native-worker.cmd is now rcm-install-windows.cmd and needs it beside it; get it from https://github.com/monocsp/remote_ci_monitor/releases and run that. Nothing was done.
exit /b 1
