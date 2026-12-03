<#
.SYNOPSIS
Keeps a WSL distribution running from Windows sign-in on, so that the rcm worker inside it
(a systemd user unit) keeps running.

.DESCRIPTION
register    checks that the distribution exists and runs systemd, registers a Task Scheduler task
            for the current user, starts it, reads it back and looks for the process that holds
            the distribution open. Running it again updates the task and stops nothing.
status      reads the same things back and changes nothing. It does not start a stopped distribution.
unregister  stops and removes the task. The distribution may then shut down, with any running job.

With -AtStartup the three actions work on a second task, which starts with Windows before anybody
signs in. It stores no password (an S4U logon), so registering and removing it needs an
administrator's PowerShell. It runs next to the sign-in task, not instead of it. Whether WSL starts
this way on your computer is what 'status -AtStartup' shows: it looks for the task's own process
inside the distribution.

Exit codes: 0 everything was observed, 1 something is missing or failed, 2 usage.

Without -AtStartup it asks for no administrator rights (not tried with an account outside the
Administrators group). It asks for no password, and never reads or stores the worker's token. Set
the worker up inside WSL first: docs/usage.md, "Windows (WSL)".

Sign-out, shutdown and restart end the task; it starts again at the next sign-in. Nothing runs
while the computer sleeps.
'wsl --shutdown' kills running jobs; the task then starts the distribution again within seconds.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File rcm-wsl-worker.ps1 register -Distribution Ubuntu-24.04
#>
[CmdletBinding()]
param(
    [Parameter(Position = 0)]
    [string]$Action = 'status',

    # WSL 배포판 이름 (`wsl --list --quiet` 가 찍는 것)
    [Parameter(Position = 1)]
    [string]$Distribution = '',

    # 비우면 rcm-wsl-worker-<배포판>
    [string]$TaskName = '',

    # Windows 가 뜰 때 시작하는 작업을 다룬다(관리자 권한이 필요하다)
    [switch]$AtStartup,

    # 작업을 돌릴 사용자의 SID. 다른 관리자 계정으로 권한을 올렸을 때 준다
    [string]$UserSid = ''
)

# 이 파일은 UTF-8 BOM 으로 저장한다. Windows PowerShell 5.1 은 BOM 이 없으면 시스템 코드 페이지로 읽는다.
#
# 근거로 삼은 Microsoft 문서(2026-12-03 확인):
# - systemd 서비스는 WSL 인스턴스를 살려 두지 않는다
#   https://learn.microsoft.com/windows/wsl/systemd
# - 배포판은 15초, VM 은 60초 놀면 꺼진다(instanceIdleTimeout · vmIdleTimeout 의 기본값)
#   https://learn.microsoft.com/windows/wsl/wsl-config
# - 작업은 기본으로 72시간 뒤에 멈춘다. PT0S 는 제한 없음이다
#   https://learn.microsoft.com/windows/win32/taskschd/tasksettings-executiontimelimit
# - 대화형 토큰 작업은 사용자가 로그온해 있을 때만 돈다
#   https://learn.microsoft.com/windows/win32/taskschd/principal-logontype
# - 반복 기간을 비우면 끝없이 반복한다
#   https://learn.microsoft.com/windows/win32/taskschd/repetitionpattern-duration
# - S4U 로그온은 암호를 저장하지 않는다. 대신 Windows 의 네트워크 자격 증명과 암호화된 파일에 닿지
#   못한다. WSL 의 네트워크는 가상 머신의 것이라 상관없다. 등록에는 관리자 권한이 필요했다
#   (Windows 11 에서 "Access is denied", 2026-12-03)
#   https://learn.microsoft.com/windows/win32/taskschd/principal-logontype
# - WSL 서비스는 배포판을 Windows 세션이 아니라 사용자 SID 로 찾고, 세션 0 에서 시작한 것은
#   로그아웃 때 끝내지 않는다(microsoft/WSL, LxssUserSessionFactory.cpp 의 FindSessionLockHeld 와
#   TerminateSession). 소스를 읽은 것이고 이 스크립트로 재시작을 겪어 본 것은 아니다

$ErrorActionPreference = 'Stop'

function Write-Line([string]$Text) { [Console]::Out.WriteLine($Text) }

function Stop-Script([int]$Code, [string]$Text) {
    # 오류는 언제나 한 줄이다
    [Console]::Error.WriteLine('rcm-wsl-worker: ' + ($Text -replace '\s+', ' ').Trim())
    exit $Code
}

# ── WSL ──────────────────────────────────────────────────────────────────────

function Invoke-Wsl([string]$Arguments) {
    # 5.1 은 네이티브 명령의 stderr 를 오류 레코드로 바꾼다. 그래서 프로세스를 직접 띄운다.
    # WSL_UTF8 이 없으면 wsl.exe 자신의 출력은 UTF-16 이다.
    $info = New-Object System.Diagnostics.ProcessStartInfo
    $info.FileName = $script:Wsl
    $info.Arguments = $Arguments
    $info.UseShellExecute = $false
    $info.CreateNoWindow = $true
    $info.RedirectStandardInput = $true
    $info.RedirectStandardOutput = $true
    $info.RedirectStandardError = $true
    $info.StandardOutputEncoding = [Text.Encoding]::UTF8
    $info.StandardErrorEncoding = [Text.Encoding]::UTF8
    $info.EnvironmentVariables['WSL_UTF8'] = '1'
    $process = [Diagnostics.Process]::Start($info)
    $process.StandardInput.Close()
    $out = $process.StandardOutput.ReadToEndAsync()
    $err = $process.StandardError.ReadToEndAsync()
    if (-not $process.WaitForExit(120000)) {
        $process.Kill()
        Stop-Script 1 "'wsl.exe $Arguments' did not answer within 120 seconds"
    }
    $lines = @(($out.Result -replace "`0", '') -split "`r?`n" |
            ForEach-Object { $_.Trim() } | Where-Object { $_ })
    return @{ Code = $process.ExitCode; Lines = $lines; Error = ($err.Result -replace "`0", '') }
}

function Get-Distribution([string]$Arguments) {
    # 배포판이 하나도 없으면 wsl.exe 는 안내문을 찍고 0 이 아닌 값으로 끝난다. 이름이 아니다
    $answer = Invoke-Wsl $Arguments
    if ($answer.Code -eq 0) { $answer.Lines }
}

function Get-SystemdState([string]$Name) {
    # 답은 정해진 낱말이다. 그 밖의 줄(wsl.exe 의 번역된 안내)은 답으로 치지 않는다.
    $answer = Invoke-Wsl "--distribution $Name --exec systemctl is-system-running"
    $words = 'initializing|starting|running|degraded|maintenance|stopping|offline|unknown'
    $state = $answer.Lines | Where-Object { $_ -cmatch "^($words)$" } | Select-Object -Last 1
    if ($state) { return $state }
    return "no answer, wsl.exe exit $($answer.Code)"
}

function Test-SystemdUp([string]$State) {
    # degraded 는 실패한 유닛이 있다는 말이고 systemd 자신은 돈다
    return @('initializing', 'starting', 'running', 'degraded') -ccontains $State
}

# ── 작업 ─────────────────────────────────────────────────────────────────────

function Get-HolderLine([string]$Name) {
    # 이름표가 있어야 사람이 친 `sleep infinity` 나 다른 작업의 것을 자기 것으로 알지 않는다.
    # 시작할 때 도는 작업은 잠드는 길이도 다르다. 배포판 안에서는 다른 사용자도 `ps` 로 가려낸다
    if ($AtStartup) { return "--distribution $Name --exec env RCM_WSL_HOLDER=$TaskName sleep 2147483647" }
    return "--distribution $Name --exec env RCM_WSL_HOLDER=$TaskName sleep infinity"
}

function Get-HolderCommand([string]$Name) {
    # 붙잡는 명령은 작업 안에 통째로 적는다. 이 파일을 옮기거나 지워도 작업은 그대로 돈다.
    # `sleep` 이 도는 동안 WSL 은 배포판을 놀고 있다고 보지 않는다. 죽으면 5초 뒤 다시 띄운다.
    # 작업만 멈추면 스케줄러는 powershell 을 죽이고 wsl.exe 는 남긴다. 되살아난 작업은 남은 것을
    # 기다렸다가 이어받는다. 하나 더 띄우면 멈출 때마다 쌓인다.
    $exe = $script:Wsl -replace "'", "''"
    $line = Get-HolderLine $Name
    return '-NoProfile -NonInteractive -WindowStyle Hidden -Command ' +
        "`"while (`$true) { `$left = @(Get-CimInstance Win32_Process -Filter 'Name=''wsl.exe''' | " +
        "Where-Object { `$_.CommandLine -like '*$line*' } | ForEach-Object { `$_.ProcessId }); " +
        "if (`$left) { Wait-Process -Id `$left -ErrorAction SilentlyContinue } else { & '$exe' $line }; " +
        'Start-Sleep -Seconds 5 }"'
}

function Get-Task {
    try {
        return Get-ScheduledTask -TaskPath '\' -TaskName $script:TaskName
    } catch {
        # 없는 것과 못 읽은 것은 다르다
        if ($_.CategoryInfo.Category -eq 'ObjectNotFound') { return $null }
        throw
    }
}

function Test-OwnTask($Task) {
    # 이름만 같은 남의 작업을 덮거나 지우지 않는다
    if ($Task.Description -ne $script:Description) { return $false }
    try {
        $account = New-Object Security.Principal.NTAccount($Task.Principal.UserId)
        $sid = $account.Translate([Security.Principal.SecurityIdentifier])
    } catch { return $false }
    return $sid -eq $script:Owner
}

function Register-Holder([string]$Name) {
    $shell = Join-Path $env:SystemRoot 'System32\WindowsPowerShell\v1.0\powershell.exe'
    $run = New-ScheduledTaskAction -Execute $shell -Argument (Get-HolderCommand $Name)
    # 방아쇠가 둘이다. 로그온이 바로 띄우고, 1분마다 도는 것이 통째로 멈춘 작업을 되살린다.
    # 이미 돌고 있으면 IgnoreNew 가 새 실행을 버린다. 작업 스케줄러의 「실패하면 다시 시작」은
    # 쓰지 않는다. 0 이 아닌 종료와 강제 종료 어느 쪽에서도 다시 띄우지 않았다(Windows 11, 2026-12-03).
    if ($AtStartup) {
        $start = New-ScheduledTaskTrigger -AtStartup
        $principal = New-ScheduledTaskPrincipal -UserId $script:OwnerName -LogonType S4U -RunLevel Limited
    } else {
        $start = New-ScheduledTaskTrigger -AtLogOn -User $script:Me.Name
        $principal = New-ScheduledTaskPrincipal -UserId $script:Me.Name -LogonType Interactive -RunLevel Limited
    }
    $again = New-ScheduledTaskTrigger -Once -At (Get-Date) -RepetitionInterval (New-TimeSpan -Minutes 1)
    $settings = New-ScheduledTaskSettingsSet -AllowStartIfOnBatteries -DontStopIfGoingOnBatteries `
        -DontStopOnIdleEnd -StartWhenAvailable -MultipleInstances IgnoreNew `
        -ExecutionTimeLimit ([TimeSpan]::Zero)
    $null = Register-ScheduledTask -TaskPath '\' -TaskName $script:TaskName -Force `
        -Description $script:Description -Action $run -Trigger @($start, $again) `
        -Principal $principal -Settings $settings
}

function Get-TaskProblem($Task, [string]$Name) {
    # 등록한 값이 아니라 스케줄러가 돌려준 값을 본다
    $set = $Task.Settings
    if (-not $set.Enabled) { 'the task is disabled' }
    if ($AtStartup) {
        if ("$($Task.Principal.LogonType)" -ne 'S4U' -or "$($Task.Principal.RunLevel)" -ne 'Limited') {
            "it runs as $($Task.Principal.LogonType), $($Task.Principal.RunLevel)"
        }
    } elseif ("$($Task.Principal.LogonType)" -ne 'Interactive' -or "$($Task.Principal.RunLevel)" -ne 'Limited') {
        "it runs as $($Task.Principal.LogonType), $($Task.Principal.RunLevel)"
    }
    if ($set.ExecutionTimeLimit -ne 'PT0S') { "it has a time limit ($($set.ExecutionTimeLimit))" }
    if ($set.DisallowStartIfOnBatteries -or $set.StopIfGoingOnBatteries) { 'it stops on battery' }
    if ("$($set.MultipleInstances)" -ne 'IgnoreNew') { 'it may run twice at once' }
    $on = @($Task.Triggers | Where-Object { $_.Enabled })
    $kind = if ($AtStartup) { 'MSFT_TaskBootTrigger' } else { 'MSFT_TaskLogonTrigger' }
    if (-not ($on | Where-Object { $_.CimClass.CimClassName -eq $kind })) {
        if ($AtStartup) { 'it does not start with Windows' } else { 'it does not start at sign-in' }
    }
    if (-not ($on | Where-Object {
                $_.Repetition.Interval -eq 'PT1M' -and -not $_.Repetition.Duration })) {
        'it is not started again every minute'
    }
    $actions = @($Task.Actions)
    if ($actions.Count -ne 1 -or $actions[0].Arguments -ne (Get-HolderCommand $Name)) {
        'its command differs from the one this script writes'
    }
}

function Get-HolderId([string]$Name) {
    $line = Get-HolderLine $Name
    Get-CimInstance Win32_Process -Filter "Name = 'wsl.exe'" |
        Where-Object { $_.CommandLine -and $_.CommandLine.TrimEnd().EndsWith($line, 'OrdinalIgnoreCase') } |
        ForEach-Object { [int]$_.ProcessId }
}

function Wait-Holder([string]$Name) {
    # 바로 죽는 wsl.exe 도 잠깐은 보인다. 3초 뒤에도 같은 프로세스가 있어야 붙잡은 것으로 친다.
    $end = (Get-Date).AddSeconds(30)
    do {
        $before = @(Get-HolderId $Name)
        Start-Sleep -Seconds 3
        $same = @(Get-HolderId $Name | Where-Object { $before -contains $_ })
        if ($same) { return $same[0] }
    } while ((Get-Date) -lt $end)
    return $null
}

function Get-StartupHolder([string]$Name) {
    # 다른 세션의 명령줄은 관리자가 아니면 못 읽는다. 배포판 안에서는 누구나 본다.
    # 꺼진 배포판에 물으면 그 물음이 배포판을 켜므로 켜져 있을 때만 묻는다.
    if (@(Get-Distribution '--list --running --quiet') -notcontains $Name) { return $null }
    $answer = Invoke-Wsl "--distribution $Name --exec ps -o pid=,etimes=,args= -C sleep"
    foreach ($text in $answer.Lines) {
        if ($text -match '\A(\d+)\s+(\d+)\s+sleep 2147483647\z') {
            return @{ Id = [int]$Matches[1]; Since = (Get-Date).AddSeconds(-[int]$Matches[2]) }
        }
    }
    return $null
}

function Wait-StartupHolder([string]$Name) {
    $end = (Get-Date).AddSeconds(60)
    do {
        $holder = Get-StartupHolder $Name
        if ($holder) { return $holder }
        Start-Sleep -Seconds 3
    } while ((Get-Date) -lt $end)
    return $null
}

# ── 세 동작 ──────────────────────────────────────────────────────────────────

function Invoke-Register {
    $listed = @(Get-Distribution '--list --quiet')
    # 대소문자는 WSL 이 적어 둔 대로 쓴다
    $found = $listed | Where-Object { $_ -eq $Distribution } | Select-Object -First 1
    if (-not $found) {
        $known = if ($listed) { $listed -join ', ' } else { 'none' }
        Stop-Script 1 ("distribution '$Distribution' does not exist (installed: $known); " +
            'nothing was registered')
    }
    $state = Get-SystemdState $found
    if (-not (Test-SystemdUp $state)) {
        Stop-Script 1 ("systemd is not running in '$found' ($state); it needs WSL 2 and " +
            'systemd=true under [boot] in /etc/wsl.conf; nothing was registered')
    }
    Write-Line "distribution $found exists, systemd is $state"

    $old = Get-Task
    if ($old -and -not (Test-OwnTask $old)) {
        Stop-Script 1 ("task '$TaskName' exists and was not made by this script for $found and " +
            'this user; nothing was changed (pass another -TaskName)')
    }
    Register-Holder $found
    $task = Get-Task
    if (-not $task) { Stop-Script 1 "task '$TaskName' is not there after registering it" }
    $problems = @(Get-TaskProblem $task $found)
    if ($problems) { Stop-Script 1 "task '$TaskName' reads back wrong: $($problems -join '; ')" }
    $done = if ($old) { 'updated' } else { 'registered' }
    Write-Line "task $TaskName $done for the current user; read back:"
    Write-Line '  starts at sign-in, started again every minute if it stopped'
    Write-Line '  no time limit, keeps running on battery, no administrator rights'

    # 이미 돌고 있으면 IgnoreNew 라서 아무 일도 없다
    Start-ScheduledTask -TaskPath '\' -TaskName $script:TaskName
    $holder = Wait-Holder $found
    if (-not $holder) {
        Stop-Script 1 ("task '$TaskName' is registered, but no process held $found open within " +
            '30 seconds; run status, or unregister to remove it')
    }
    Write-Line "holding $found open: wsl.exe, process $holder"
    Write-Line 'not checked here: the worker itself. Inside WSL: systemctl --user status rcm-worker'
    Write-Line 'still stops it: sign-out, sleep, shutdown, restart, wsl --shutdown'
}

function Invoke-StartupRegister {
    # 배포판이 아직 없어도 등록한다. 설치 스크립트가 권한을 한 번만 올리려고 먼저 부른다
    $old = Get-Task
    if ($old -and -not (Test-OwnTask $old)) {
        Stop-Script 1 ("task '$TaskName' exists and was not made by this script for $Distribution " +
            'and this user; nothing was changed (pass another -TaskName)')
    }
    Register-Holder $Distribution
    $task = Get-Task
    if (-not $task) { Stop-Script 1 "task '$TaskName' is not there after registering it" }
    $problems = @(Get-TaskProblem $task $Distribution)
    if ($problems) { Stop-Script 1 "task '$TaskName' reads back wrong: $($problems -join '; ')" }
    Write-Line "task $TaskName registered; read back: starts with Windows, no password stored"
    Start-ScheduledTask -TaskPath '\' -TaskName $script:TaskName

    if ($script:Owner -ne $script:Me.User -or
        @(Get-Distribution '--list --quiet') -notcontains $Distribution) {
        Write-Line "not observed: $Distribution is not there yet for this account"
        return
    }
    $holder = Wait-StartupHolder $Distribution
    if (-not $holder) {
        $last = (Get-ScheduledTaskInfo -TaskPath '\' -TaskName $script:TaskName).LastTaskResult
        Stop-Script 1 ("task '$TaskName' is registered, but it did not get a process into " +
            "$Distribution within 60 seconds (last result $last); WSL does not start this way " +
            'here. The sign-in task is not affected')
    }
    Write-Line "observed: the startup task runs process $($holder.Id) in $Distribution, while you are signed in"
    Write-Line 'not observed: a start of Windows with nobody signed in'
}

function Invoke-StartupStatus {
    $bad = 0
    $task = Get-Task
    if ($task) {
        $problems = if (Test-OwnTask $task) { @(Get-TaskProblem $task $Distribution) } else {
            @('it was not made by this script for this distribution and user')
        }
        if ($problems) {
            Write-Line "FAIL  startup task  ${TaskName}: $(@($problems) -join '; ')"
            $bad++
        } else { Write-Line "ok    startup task  $TaskName is $($task.State)" }
    } elseif (Test-Admin) {
        Write-Line "FAIL  startup task  $TaskName is not registered"
        $bad++
    } else {
        Write-Line "-     startup task  $TaskName is not visible without administrator rights"
    }
    $holder = Get-StartupHolder $Distribution
    if ($holder) {
        $boot = (Get-CimInstance Win32_OperatingSystem).LastBootUpTime
        $after = [int]($holder.Since - $boot).TotalSeconds
        Write-Line ("ok    holder        process $($holder.Id) in $Distribution, started " +
            "$($holder.Since.ToString('yyyy-MM-dd HH:mm:ss')), $after seconds after Windows")
    } else {
        Write-Line "FAIL  holder        the startup task has no process in $Distribution"
        $bad++
    }
    if ($bad) { exit 1 }
}

function Test-Admin {
    $role = [Security.Principal.WindowsBuiltInRole]::Administrator
    return (New-Object Security.Principal.WindowsPrincipal($script:Me)).IsInRole($role)
}

function Invoke-Status {
    $bad = 0
    $listed = @(Get-Distribution '--list --quiet')
    $found = $listed | Where-Object { $_ -eq $Distribution } | Select-Object -First 1
    if ($found) { $Distribution = $found }
    $task = Get-Task
    if (-not $task) {
        Write-Line "FAIL  task          $TaskName is not registered"
        $bad++
    } else {
        $problems = if (Test-OwnTask $task) { @(Get-TaskProblem $task $Distribution) } else {
            @('it was not made by this script for this distribution and user')
        }
        if ("$($task.State)" -ne 'Running') { $problems = @($problems) + "it is $($task.State), not Running" }
        if ($problems) {
            Write-Line "FAIL  task          ${TaskName}: $(@($problems) -join '; ')"
            $bad++
        } else {
            Write-Line "ok    task          $TaskName is running"
        }
    }

    $holder = @(Get-HolderId $Distribution)
    if ($holder) {
        Write-Line "ok    holder        wsl.exe, process $($holder[0])"
    } else {
        Write-Line "FAIL  holder        no wsl.exe holds $Distribution open"
        $bad++
    }

    # 꺼진 배포판에 systemd 를 물으면 그 물음이 배포판을 켠다. 그래서 켜져 있을 때만 묻는다.
    if (-not $found) {
        Write-Line "FAIL  distribution  $Distribution does not exist"
        $bad++
    } elseif (@(Get-Distribution '--list --running --quiet') -notcontains $Distribution) {
        Write-Line "FAIL  distribution  $Distribution is not running"
        $bad++
    } else {
        $state = Get-SystemdState $Distribution
        if (Test-SystemdUp $state) {
            Write-Line "ok    distribution  $Distribution is running, systemd is $state"
        } else {
            Write-Line "FAIL  distribution  $Distribution is running, systemd is not ($state)"
            $bad++
        }
    }
    Write-Line '-     worker        not checked here; inside WSL: systemctl --user status rcm-worker'
    if ($bad) { exit 1 }
}

function Invoke-Unregister {
    $task = Get-Task
    if (-not $task) {
        Write-Line "task $TaskName is not registered, nothing to remove"
        return
    }
    if (-not (Test-OwnTask $task)) {
        Stop-Script 1 ("task '$TaskName' was not made by this script for $Distribution and this " +
            'user; nothing was changed')
    }
    # 먼저 끈다. 멈추기만 하면 1분마다 도는 방아쇠가 그사이에 다시 띄울 수 있다.
    Disable-ScheduledTask -TaskPath '\' -TaskName $script:TaskName | Out-Null
    Stop-ScheduledTask -TaskPath '\' -TaskName $script:TaskName
    Unregister-ScheduledTask -TaskPath '\' -TaskName $script:TaskName -Confirm:$false
    if (Get-Task) { Stop-Script 1 "task '$TaskName' is still there after removing it" }
    Write-Line "task $TaskName removed"

    foreach ($id in @(Get-HolderId $Distribution)) {
        Stop-Process -Id $id -Force -ErrorAction SilentlyContinue
    }
    Start-Sleep -Seconds 1
    if (@(Get-HolderId $Distribution)) {
        Stop-Script 1 "the task is removed, but a wsl.exe still holds $Distribution open"
    }
    Write-Line "nothing holds $Distribution open from here; WSL may shut it down, with any running job"
}

# ── 시작 ─────────────────────────────────────────────────────────────────────

if (@('register', 'status', 'unregister') -notcontains $Action) {
    Stop-Script 2 "unknown action '$Action'; use register, status or unregister"
}
# 이름은 작업의 명령줄에 그대로 들어간다. 따옴표나 빈칸이 든 이름은 받지 않는다.
if ($Distribution -notmatch '\A[A-Za-z0-9][A-Za-z0-9._-]*\z') {
    Stop-Script 2 ('give the distribution as -Distribution NAME (letters, digits, dot, dash, ' +
        'underscore); wsl --list --quiet prints the names')
}
if (-not $TaskName) {
    $TaskName = if ($AtStartup) { "rcm-wsl-startup-$Distribution" } else { "rcm-wsl-worker-$Distribution" }
}
if ($UserSid -and ($UserSid -notmatch '\AS-1-[0-9-]+\z' -or -not $AtStartup)) {
    Stop-Script 2 '-UserSid takes a SID (S-1-...) and goes with -AtStartup'
}
if ($TaskName -notmatch '\A[A-Za-z0-9][A-Za-z0-9._-]*\z') {
    Stop-Script 2 '-TaskName takes letters, digits, dot, dash and underscore'
}

try {
    $found = Get-Command wsl.exe -CommandType Application -ErrorAction SilentlyContinue |
        Select-Object -First 1
    if (-not $found) { Stop-Script 1 'wsl.exe was not found; run this on Windows with WSL installed' }
    $Wsl = $found.Source
    if ($AtStartup) {
        # 관리자 권한으로 돌고 작업에도 적힌다. 사용자가 바꿀 수 있는 PATH 에서 찾지 않는다
        $Wsl = "$env:SystemRoot\System32\wsl.exe"
    }
    $Me = [Security.Principal.WindowsIdentity]::GetCurrent()
    $Description = "remote_ci_monitor: holds the WSL distribution $Distribution open for rcm worker"
    $Owner = $Me.User
    if ($AtStartup) {
        $Description += ', from startup'
        if ($UserSid) { $Owner = New-Object Security.Principal.SecurityIdentifier($UserSid) }
        if ($Action -ne 'status' -and -not (Test-Admin)) {
            Stop-Script 1 ("$Action -AtStartup needs an administrator's PowerShell " +
                '(Run as administrator); nothing was changed')
        }
    }
    $OwnerName = $Owner.Translate([Security.Principal.NTAccount]).Value
    switch ($Action) {
        'register' { if ($AtStartup) { Invoke-StartupRegister } else { Invoke-Register } }
        'status' { if ($AtStartup) { Invoke-StartupStatus } else { Invoke-Status } }
        'unregister' { Invoke-Unregister }
    }
} catch {
    Stop-Script 1 "$Action failed: $($_.Exception.Message)"
}
exit 0
