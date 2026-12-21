<#
.SYNOPSIS
Turns a Windows 11 computer into an rcm coordinator, a coordinator with a worker, or a worker,
without WSL, in one run. Run it again with a newer rcm to upgrade.

.DESCRIPTION
Checks Windows, installs Python and rcm for this account when they are missing (each version of rcm
in its own folder), then goes on in Python (remote_ci_monitor.win_installer_real): it picks the role,
pairs a worker with its coordinator, and asks for administrator rights once, for the tasks that
start rcm with Windows, the firewall rule, and, if you agree, the OpenSSH server.

Run it in an ordinary window. The worker and its jobs run as this account without those rights, and
no password is stored. Without -Role it looks for a coordinator on this network: with none it makes
this computer a coordinator with a worker, with one it makes it a worker.

You can run it again at any time. What is there is kept. It never ends a running worker, and while
one runs it changes neither rcm nor its folder.

Exit codes: 0 the worker was seen registered, 1 a step failed, 2 usage, or this computer or this
window cannot do it.

.PARAMETER Role
coordinator, coordinator-worker or worker. Without it the network decides, as above.

.PARAMETER Uninstall
Take rcm's firewall rules and network changes back, and the keys it put in. It asks before it removes
an OpenSSH server that rcm installed, and the answer is no unless you say yes.

.PARAMETER Server
Address of the coordinator, as http://HOST:8787. Without it the script looks on this network and
asks whether what answered is yours.

.PARAMETER Pair
Type a code here that the coordinator gave (rcm pair), instead of typing this computer's code on the
coordinator's page. Needs -Server.

.PARAMETER Lanes
How many jobs may run at once, 1 to 64. One when it is not given. An existing worker.toml is kept.

.PARAMETER Pool
The pool this worker takes jobs from, "windows" when it is not given. Another pool chosen on the
coordinator's page is refused: that page starts with "default". With -Pair the coordinator decides.

.PARAMETER Wheel
Install this file instead of the release. For tests. Its checksum is not compared.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File rcm-install-windows.ps1 -Role worker -Server http://192.0.2.10:8787
#>
[CmdletBinding()]
param(
    [ValidateSet('', 'coordinator', 'coordinator-worker', 'worker')][string]$Role = '',
    [switch]$Uninstall,
    [string]$Server = '',
    [switch]$Pair,
    [int]$Lanes = 0,
    [string]$Pool = '',
    [string]$Wheel = ''
)

# This file is ASCII only: Windows PowerShell 5.1 reads a file without a BOM as the system code page.
# The reasons behind each step are in src/remote_ci_monitor/worker_install.py and in
# docs/m5y-workplan.md, section 4.12.

$ErrorActionPreference = 'Stop'
# The release this script installs. The release commit raises it together with __version__.
$Version = '1.0.1'
$Api = 'https://api.github.com/repos/monocsp/remote_ci_monitor/releases/tags'
$Download = 'https://github.com/monocsp/remote_ci_monitor/releases/download'
$TaskName = 'com.remote-ci-monitor.worker'
# An installer that needs longer than this waits for something that nobody sees
$WingetSeconds = 1800
# In a folder this installation made. Without it a folder belongs to somebody else.
$Marker = 'made-by-rcm-native-worker.txt'
$WingetPython = 'install --id Python.Python.3.12 --exact --scope user --source winget --silent ' +
    '--disable-interactivity --accept-package-agreements --accept-source-agreements'

# == Screen ==

function Write-Info([string]$Text) { Write-Host "  $Text" }
function Write-Step([string]$Text) {
    Write-Host ''
    Write-Host "== $Text" -ForegroundColor Cyan
}

function Stop-Usage([string]$Text) {
    [Console]::Error.WriteLine("rcm-install-windows: $Text")
    exit 2
}

function Stop-Install([string]$Text) {
    Write-Host ''
    Write-Host "FAILED: $Text" -ForegroundColor Red
    Write-Host ''
    Write-Info 'What was done so far stays. When the cause is gone, run the same thing again; it goes on from here.'
    exit 1
}

# == Programs ==

function Invoke-Program([string]$File, [string]$Arguments, [int]$Seconds = 60) {
    # Both streams are read while it runs, or a full pipe would stop it. -1: it did not run or end.
    $info = New-Object Diagnostics.ProcessStartInfo
    $info.FileName = $File
    $info.Arguments = $Arguments
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardInput = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.StandardOutputEncoding = [Text.Encoding]::UTF8
    $info.StandardErrorEncoding = [Text.Encoding]::UTF8
    try { $process = [Diagnostics.Process]::Start($info) } catch { return @{ Code = -1; Out = ''; Err = "$($_.Exception.Message)" } }
    $process.StandardInput.Close()
    $out = $process.StandardOutput.ReadToEndAsync()
    $err = $process.StandardError.ReadToEndAsync()
    if (-not $process.WaitForExit($Seconds * 1000)) {
        $process.Kill()
        return @{ Code = -1; Out = ''; Err = "no answer within $Seconds seconds" }
    }
    return @{ Code = $process.ExitCode; Out = $out.Result.Trim(); Err = $err.Result.Trim() }
}

function Get-LastLine($Answer) {
    $lines = @("$($Answer.Err)`n$($Answer.Out)" -split "`r?`n" | Where-Object { $_.Trim() })
    if ($lines.Count) { return $lines[-1].Trim() }
    return "exit code $($Answer.Code)"
}

function Invoke-Here([string]$File, [string]$Arguments, [int]$Seconds = 0) {
    # In this window, so that questions and progress are seen. -1: it did not end in time.
    $process = Start-Process -FilePath $File -ArgumentList $Arguments -NoNewWindow -PassThru
    $null = $process.Handle  # without it 5.1 does not know the exit code
    if (-not $Seconds) { $process.WaitForExit() }
    elseif (-not $process.WaitForExit($Seconds * 1000)) {
        $process.Kill()
        return -1
    }
    return $process.ExitCode
}

# == This computer ==

function Test-Elevated {
    $me = [Security.Principal.WindowsPrincipal][Security.Principal.WindowsIdentity]::GetCurrent()
    return $me.IsInRole([Security.Principal.WindowsBuiltInRole]::Administrator)
}

function Get-WindowsBuild { return [Environment]::OSVersion.Version.Build }

function Get-Architecture {
    if ($env:PROCESSOR_ARCHITEW6432) { return $env:PROCESSOR_ARCHITEW6432 }
    return $env:PROCESSOR_ARCHITECTURE
}

function Assert-Computer {
    $build = Get-WindowsBuild
    if ($build -lt 22000) { Stop-Usage "this is build $build of Windows; Windows 11 (22000 or newer) is needed" }
    $machine = Get-Architecture
    if ($machine -ne 'AMD64') { Stop-Usage "this computer is $machine; only x64 is supported" }
    if (Test-Elevated) {
        Stop-Usage 'run this in an ordinary window, not as administrator; it asks for the rights it needs'
    }
}

# == One installer at a time ==

$InstallerMutex = $null

function Enter-Installer {
    # The same name the Python half takes (Global\rcm-installer-SID). It is taken before anything is
    # written, so a second window cannot download into or install over what this one is making.
    $sid = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $created = $false
    $name = "Global\rcm-installer-$sid"
    # Tests run many installers at once on one account; they name a mutex of their own in Local\
    if ($env:RCM_TEST_INSTALLER_MUTEX -match '\ALocal\\rcm-test-[A-Za-z0-9-]{1,64}\z') { $name = $env:RCM_TEST_INSTALLER_MUTEX }
    $script:InstallerMutex = New-Object Threading.Mutex($false, $name, [ref]$created)
    $got = $false
    try { $got = $script:InstallerMutex.WaitOne(0) } catch [Threading.AbandonedMutexException] { $got = $true }
    if (-not $got) {
        Stop-Install 'another rcm installer of this account is running; nothing was changed. Wait for it to end and run this again'
    }
}

function Exit-Installer {
    # Handed over right before the Python half starts: it takes the same mutex as its first act, and if
    # a third window got it in between, the Python half stops without changing anything.
    if ($script:InstallerMutex) {
        $script:InstallerMutex.ReleaseMutex()
        $script:InstallerMutex.Dispose()
        $script:InstallerMutex = $null
    }
}

# == Python ==

function Get-RegisteredPython {
    # Where every Python installer says it is (PEP 514). A window opened before has an old PATH.
    foreach ($hive in 'HKCU:', 'HKLM:') {
        $root = "$hive\Software\Python\PythonCore"
        if (-not (Test-Path $root)) { continue }
        foreach ($version in @(Get-ChildItem $root)) {
            $key = Join-Path $version.PSPath 'InstallPath'
            if (-not (Test-Path $key)) { continue }
            $folder = (Get-Item $key).GetValue('')
            if ($folder) { Join-Path $folder 'python.exe' }
        }
    }
}

function Find-Python {
    $places = @(Get-RegisteredPython)
    $places += @(Get-Command python.exe -All -CommandType Application -ErrorAction SilentlyContinue |
            ForEach-Object { $_.Source })
    # In WindowsApps there is an empty python.exe that opens the Store, or the Store's own Python
    $test = 'import sys, sysconfig; print(sys.version_info >= (3, 11, 4) and ' +
        "sysconfig.get_platform() == 'win-amd64' and 'windowsapps' not in sys.base_prefix.lower())"
    foreach ($place in $places) {
        if ($place -match '\\WindowsApps\\' -or -not (Test-Path -LiteralPath $place)) { continue }
        $answer = Invoke-Program $place "-I -c `"$test`""
        if ($answer.Code -eq 0 -and $answer.Out -eq 'True') { return $place }
    }
    return ''
}

function Get-Python {
    $python = Find-Python
    if (-not $python) {
        Write-Info 'installing Python 3.12 for this account'
        $winget = Get-Command winget -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
        if (-not $winget) {
            Stop-Install ('there is no Python 3.11.4 or newer and no winget to install it; get Python 3.12 (64-bit) from ' +
                'https://www.python.org/downloads/windows/')
        }
        $code = Invoke-Here $winget.Source $WingetPython $WingetSeconds
        $python = Find-Python
        $how = if ($code -eq -1) { "winget did not end within $WingetSeconds seconds" } else { "winget ended with $code" }
        if (-not $python) { Stop-Install "Python could not be installed ($how)" }
    }
    Write-Info "Python is $python"
    return $python
}

# == rcm ==

function Get-RcmVersion {
    # '' when rcm does not run. --no-follow: else a version that rcm follows could answer for this one
    $answer = Invoke-Program $VenvPython '-I -X utf8 -m remote_ci_monitor.cli --no-follow version --json'
    if ($answer.Code -ne 0) { return '' }
    try { return "$(($answer.Out | ConvertFrom-Json).version)" } catch { return '' }
}

function Get-RunningInstall {
    # What runs from the installed folder. Known is false when that cannot be told; then nothing there is changed.
    try {
        $answer = Invoke-Program $Python "-I -X utf8 -c `"import os, sys; print(os.path.realpath(sys.argv[1]))`" `"$Venv`""
        if ($answer.Code -ne 0 -or -not $answer.Out) { throw 'no path' }
        $inside = $answer.Out.TrimEnd('\') + '\'
        $all = @(Get-CimInstance Win32_Process)
        $me = $all | Where-Object { $_.ProcessId -eq $PID }
        if (-not $me.ExecutablePath) { throw 'cannot read the path of a process' }
        $rows = @($all | Where-Object {
                $_.ExecutablePath -and $_.ExecutablePath.StartsWith($inside, [StringComparison]::OrdinalIgnoreCase) })
    } catch { return @{ Known = $false; Rows = @() } }
    return @{ Known = $true; Rows = $rows }
}

function Show-Running($Busy) {
    if (-not $Busy.Known) {
        Write-Info 'it cannot be told whether the installed rcm is running'
        return
    }
    Write-Info 'the installed rcm is running:'
    foreach ($row in $Busy.Rows) { Write-Info "  process $($row.ProcessId)  $($row.Name)" }
    Write-Info 'To end it (its jobs end too):'
    # Both: an ordinary window may not see the task, so its absence here says nothing
    Write-Info "  if it started with Windows, in an administrator's PowerShell: schtasks /End /TN '$TaskName'"
    Write-Info '  if it was started in a terminal, press Ctrl-C there'
}

function Test-Newer([string]$Left, [string]$Right) {
    $numbers = foreach ($text in $Left, $Right) { [version]($text -replace '\A(\d{1,9}\.\d{1,9}\.\d{1,9}).*\z', '$1') }
    return $numbers[0] -gt $numbers[1]
}

function Get-Wheel([string]$Folder) {
    $name = "remote_ci_monitor-$Version-py3-none-any.whl"
    try {
        $release = Invoke-RestMethod -UseBasicParsing -TimeoutSec 30 "$Api/v$Version"
        $asset = @($release.assets | Where-Object { $_.name -eq $name })
        $digest = if ($asset.Count -eq 1) { "$($asset[0].digest)" } else { '' }
        if ($digest -notmatch '\Asha256:[0-9a-f]{64}\z') { throw "release v$Version has no checksum for $name" }
        $null = New-Item -ItemType Directory -Force -Path $Folder
        $file = Join-Path $Folder $name
        Invoke-WebRequest -UseBasicParsing "$Download/v$Version/$name" -OutFile $file
    } catch { Stop-Install "could not download rcm $Version ($($_.Exception.Message))" }
    $have = 'sha256:' + (Get-FileHash -LiteralPath $file -Algorithm SHA256).Hash.ToLowerInvariant()
    if ($have -ne $digest) {
        Remove-Item -LiteralPath $file
        Stop-Install "the checksum of $name is not the one of the release; it was not installed"
    }
    return $file
}

function Install-Rcm {
    $there = Test-Path -LiteralPath $Venv
    $have = ''
    if ($there) {
        # An empty folder is a run that was cut off before the marker, and there is nothing to lose in it
        $marked = Test-Path -LiteralPath (Join-Path $Venv $Marker)
        if (-not $marked -and @(Get-ChildItem -LiteralPath $Venv -Force).Count) {
            Stop-Install "$Venv is there, but this installation did not make it; nothing in it was changed. Move it away"
        }
        $have = Get-RcmVersion
        if ($have -eq $Wanted) {
            Write-Info "rcm $have is there"
            return
        }
        if ($have -and -not $Wheel -and (Test-Newer $have $Wanted)) {
            Write-Info "rcm $have is there; it is newer than the $Wanted of this script and stays"
            return
        }
        $busy = Get-RunningInstall
        if (-not $busy.Known -or $busy.Rows.Count) {
            Show-Running $busy
            if (-not $have) { Stop-Install "rcm does not work in $Venv and has to be made anew; nothing was deleted" }
            Write-Info "rcm $have stays as it is. The worker follows the coordinator's version by itself."
            if (Test-Newer $Wanted $have) { Write-Info "To install rcm $Wanted here, end the worker and run this again." }
            return
        }
    }
    # New for every run: two runs never write into the same folder, and this one removes only its own
    $folder = Join-Path $Root ('download\' + [Guid]::NewGuid().ToString('N'))
    if ($Wheel) {
        Write-Info "installing $Wheel; its checksum is not compared with a release"
        $file = $Wheel
    } else {
        Write-Info "downloading rcm $Wanted"
        $file = Get-Wheel $folder
    }
    if ($there -and -not $have) {
        Write-Info "rcm does not work in $Venv; making it anew"
        # The marker stays, or a run that is cut off here would not know its own folder
        Get-ChildItem -LiteralPath $Venv -Force | Where-Object { $_.Name -ne $Marker } | Remove-Item -Recurse -Force
    }
    if (-not $have) {
        # The marker comes first: a run that is cut off here still knows its own folder
        $null = New-Item -ItemType Directory -Force -Path $Venv
        [IO.File]::WriteAllText((Join-Path $Venv $Marker), "Made by rcm-install-windows.ps1, which may delete this folder.`r`n")
        $answer = Invoke-Program $Python "-I -m venv `"$Venv`"" 600
        if ($answer.Code -ne 0) { Stop-Install "could not make $Venv ($(Get-LastLine $answer))" }
    }
    $answer = Invoke-Program $VenvPython "-I -m pip --isolated install --no-index --no-deps --force-reinstall `"$file`"" 600
    if ($answer.Code -ne 0) { Stop-Install "could not install rcm ($(Get-LastLine $answer))" }
    if (Test-Path -LiteralPath $folder) { Remove-Item -LiteralPath $folder -Recurse -Force }
    # The folder above it goes only when nothing else is in it (the delete is not recursive)
    try { [IO.Directory]::Delete((Split-Path $folder -Parent)) } catch { }
    $have = Get-RcmVersion
    if ($have -ne $Wanted) { Stop-Install "rcm $Wanted was installed, but it does not answer with its version" }
    Write-Info "rcm $have is installed"
}

# == From start to end ==

function Invoke-Install {
    Assert-Computer
    Enter-Installer
    Write-Step 'Python'
    $script:Python = Get-Python
    Write-Step 'rcm'
    Install-Rcm
    $arguments = '-I -X utf8 -m remote_ci_monitor.win_installer_real'
    if ($Role) { $arguments += " --role $Role" }
    if ($Uninstall) { $arguments += ' --uninstall' }
    if ($Server) { $arguments += " --server $Server" }
    if ($Pair) { $arguments += ' --pair' }
    if ($Lanes) { $arguments += " --lanes $Lanes" }
    if ($Pool) { $arguments += " --pool $Pool" }
    Exit-Installer
    exit (Invoke-Here $VenvPython $arguments)
}

if ($PSVersionTable.PSEdition -eq 'Core' -and -not $IsWindows) { Stop-Usage 'run this on Windows 11' }
if ($Pair -and -not $Server) { Stop-Usage '-Pair needs the address of the coordinator, as -Server http://HOST:8787' }
if ($PSBoundParameters.ContainsKey('Lanes') -and ($Lanes -lt 1 -or $Lanes -gt 64)) { Stop-Usage '-Lanes takes 1 to 64' }
if ($Pool -and $Pool -notmatch '\A[A-Za-z0-9][A-Za-z0-9._-]{0,63}\z') {
    Stop-Usage '-Pool takes letters, digits, dot, dash and underscore'
}
if ($Server) {
    $Server = $Server.Trim().TrimEnd('/')
    if ($Server -notmatch '://') {
        if ($Server -notmatch ':\d+\z') { $Server += ':8787' }
        $Server = "http://$Server"
    }
    # It goes into a command line and onto the screen
    if ($Server -notmatch '\Ahttps?://[A-Za-z0-9.-]+(:[0-9]{1,5})?\z') {
        Stop-Usage '-Server takes an address like http://192.0.2.10:8787'
    }
}
$Wanted = $Version
if ($Wheel) {
    if (-not (Test-Path -LiteralPath $Wheel -PathType Leaf)) { Stop-Usage "there is no file $Wheel" }
    $Wheel = (Get-Item -LiteralPath $Wheel).FullName
    if ((Split-Path $Wheel -Leaf) -notmatch '\Aremote_ci_monitor-([0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9}[0-9A-Za-z.+]{0,64})-py3-none-any\.whl\z') {
        Stop-Usage '-Wheel takes a file named remote_ci_monitor-VERSION-py3-none-any.whl'
    }
    $Wanted = $Matches[1]
}

$Root = Join-Path $env:LOCALAPPDATA 'Programs\rcm'
$Venv = Join-Path $Root "versions\$Wanted\venv"
$VenvPython = Join-Path $Venv 'Scripts\python.exe'
# 5.1 may start with an old TLS, and GitHub takes 1.2 or newer
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$ProgressPreference = 'SilentlyContinue'  # the progress bar of 5.1 makes downloads slow

try { Invoke-Install } catch { Stop-Install $_.Exception.Message }

# rcm-install-windows.cmd looks for the next line: 5.1 does not notice a download that was cut off
# end of rcm-install-windows.ps1
