# rcm-native-worker.ps1 is now rcm-install-windows.ps1. This line forwards every argument.
& (Join-Path $PSScriptRoot 'rcm-install-windows.ps1') @args
exit $LASTEXITCODE
