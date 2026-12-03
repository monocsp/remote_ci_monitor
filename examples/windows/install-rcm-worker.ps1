<#
.SYNOPSIS
Turns a Windows 11 computer into an rcm worker inside WSL2, in one run.

.DESCRIPTION
Checks Windows, finds the coordinator on this network, installs WSL2 and Ubuntu 24.04 when they are
missing, installs rcm in the coordinator's version, shows a pairing code for the coordinator's web
page, starts the worker and the tasks that keep it running, and reads everything back.

You can run it again at any time. What is there is kept. It asks for administrator rights once, and
only to install WSL and to register the task that starts with Windows. It never restarts the
computer without asking. It never touches another distribution, and never resets an existing
Ubuntu-24.04. It neither asks for nor stores a Windows password.

Exit codes: 0 done and observed, 1 a step failed, 2 usage, 3 a restart of Windows is needed.

.PARAMETER Server
Address of the coordinator, as http://HOST:8787. Without it the script looks on this network.

.PARAMETER Pool
The pool this worker takes jobs from. The worker does not start in any other pool: the token is
bound to the pool chosen on the coordinator's page, and that page starts with "default".

.PARAMETER LinuxChecks
Also installs what the repository's own Linux check job needs.

.PARAMETER SignInOnly
Do not register the task that starts with Windows. The worker then starts when you sign in.

.PARAMETER Uninstall
Stops the worker and removes the service and the tasks. Ubuntu, rcm and the settings stay.

.EXAMPLE
powershell -ExecutionPolicy Bypass -File install-rcm-worker.ps1
#>
[CmdletBinding()]
param(
    [string]$Server = '',
    [string]$Distribution = 'Ubuntu-24.04',
    [string]$Pool = 'linux',
    [switch]$LinuxChecks,
    [switch]$SignInOnly,
    [switch]$Uninstall,

    # 재시작한 뒤 Windows 가 스스로 부를 때 붙는다
    [switch]$Resume,

    # 관리자 권한으로 다시 부를 때만 쓴다
    [string]$ElevatedSteps = '',
    [string]$ElevatedUser = ''
)

# 이 파일은 UTF-8 BOM 으로 저장한다. Windows PowerShell 5.1 은 BOM 이 없으면 시스템 코드 페이지로 읽는다.
#
# 무엇을 했는지 적어 두고 믿지 않는다. 단계마다 지금의 상태를 보고 모자란 것만 한다. 그래서 어디서
# 끊겨도 다시 돌리면 된다. 파일에 남기는 것은 사람이 준 답과, 눈으로 알 수 없는 몇 가지뿐이다.
#
# 근거로 삼은 문서와 소스(2026-12-03 확인):
# - WSL 설치에는 관리자 권한과 재시작이 필요하다
#   https://learn.microsoft.com/windows/wsl/install
# - WSL 은 vmcompute 서비스가 있으면 가상 머신 플랫폼이 켜진 것으로 본다
#   (microsoft/WSL, WslInstall.cpp 의 CheckForMissingOptionalComponents)
# - RunOnce 는 다음 로그인 때 한 번 돌고 지워진다
#   https://learn.microsoft.com/windows/win32/setupapi/run-and-runonce-registry-keys

$ErrorActionPreference = 'Stop'
$Source = 'https://raw.githubusercontent.com/monocsp/remote_ci_monitor/main/examples/windows'
# WSL 이 이 사용자의 배포판을 적어 두는 자리(배포판마다 하나, 이름은 DistributionName.
# 2026-12-03 Windows 11 에서 읽어 확인했다)
$LxssKey = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss'
$Files = 'install-rcm-worker.ps1', 'rcm-wsl-worker.ps1', 'rcm-wsl-setup.sh'

# ── 화면 ─────────────────────────────────────────────────────────────────────

function Write-Info([string]$Text) { Write-Host "  $Text" }
function Write-Color([string]$Text, [string]$Color) { Write-Host $Text -ForegroundColor $Color }
function Write-Step([string]$Text) {
    Write-Host ''
    Write-Color "== $Text" 'Cyan'
}

function Test-CanAsk { return [Environment]::UserInteractive -and -not [Console]::IsInputRedirected }
function Read-Answer([string]$Text) { return (Read-Host $Text) }

function Exit-Install([int]$Code) {
    # 재시작 뒤에 스스로 열린 창은 끝나면 사라진다. 읽을 때까지 붙잡는다
    if ($script:Resume -and (Test-CanAsk)) { $null = Read-Host 'Press Enter to close this window' }
    exit $Code
}

function Get-InstallCommand {
    $script = Join-Path $script:HomeFolder 'install-rcm-worker.ps1'
    return "powershell -ExecutionPolicy Bypass -File `"$script`" -Distribution $script:Distribution"
}

function Stop-Install([string]$Text) {
    Write-Host ''
    Write-Color "FAILED: $Text" 'Red'
    Write-Host ''
    Write-Info 'What was done so far stays. When the cause is gone, run it again; it goes on from here:'
    Write-Info "  $(Get-InstallCommand)"
    Exit-Install 1
}

# ── 설정 ─────────────────────────────────────────────────────────────────────

function Get-SettingsPath { return (Join-Path $script:HomeFolder "settings-$script:Distribution.json") }

function Read-Settings {
    $settings = @{
        Server = ''; Pool = 'linux'; LinuxChecks = $false; SignInOnly = $false
        NewDistribution = $false; StartupTask = $false; RestartFor = ''
    }
    $path = Get-SettingsPath
    if (Test-Path -LiteralPath $path) {
        $stored = [IO.File]::ReadAllText($path) | ConvertFrom-Json
        foreach ($name in @($settings.Keys)) {
            if ($null -ne $stored.$name) { $settings[$name] = $stored.$name }
        }
    }
    return $settings
}

function Save-Settings {
    [IO.File]::WriteAllText((Get-SettingsPath), ($script:Settings | ConvertTo-Json))
}

function Show-Remembered($Given) {
    # 전에 준 답이 말없이 이기지 않게, 이번에 주지 않은 것을 보여 준다
    $old = @()
    if ($script:Settings.Server -and -not $Given.ContainsKey('Server')) { $old += "-Server $($script:Settings.Server)" }
    if ($script:Settings.Pool -ne 'linux' -and -not $Given.ContainsKey('Pool')) { $old += "-Pool $($script:Settings.Pool)" }
    foreach ($name in 'LinuxChecks', 'SignInOnly') {
        if ($script:Settings[$name] -and -not $Given.ContainsKey($name)) { $old += "-$name" }
    }
    if (-not $old) { return }
    Write-Info "remembered from the last run: $($old -join ' ')"
    Write-Info '  To change one, give it again, as -Pool NAME. To turn a switch off, run this in PowerShell:'
    # 5.1 은 `-File` 로 받은 `-스위치:$false` 를 글자로 보고 거절한다. `-Command` 로는 된다
    Write-Info ('  powershell -ExecutionPolicy Bypass -Command ''& (Join-Path $env:LOCALAPPDATA ' +
        "rcm-wsl-worker\install-rcm-worker.ps1) -Distribution $script:Distribution -SignInOnly:`$false'")
}

function Copy-Files([string]$From) {
    # 내려받은 폴더는 지워질 수 있다. 재시작 뒤와 제거 때 쓸 사본을 한자리에 둔다
    $null = New-Item -ItemType Directory -Force -Path $script:HomeFolder
    foreach ($name in $script:Files) {
        $to = Join-Path $script:HomeFolder $name
        $near = if ($From) { Join-Path $From $name } else { '' }
        if ($near -and (Test-Path -LiteralPath $near)) {
            if ($near -ne $to) { Copy-Item -LiteralPath $near -Destination $to -Force }
            continue
        }
        try {
            Invoke-WebRequest -UseBasicParsing "$script:Source/$name" -OutFile "$to.new"
            Move-Item -LiteralPath "$to.new" -Destination $to -Force
        } catch { Stop-Install "could not download $name ($($_.Exception.Message))" }
    }
}

# ── 코디네이터 찾기 ──────────────────────────────────────────────────────────
#
# WSL2 의 NAT 는 멀티캐스트를 넘기지 않으므로 Windows 쪽에서 묻는다. 묻고 읽는 규칙은
# src/remote_ci_monitor/core/mdns.py 와 같다. 응답은 바깥에서 온 바이트라 어긋나면 버린다.

function Read-DnsName([byte[]]$Packet, [int]$At) {
    $labels = @()
    $next = -1
    for ($jumps = 0; $jumps -lt 64; $jumps++) {
        if ($At -ge $Packet.Length) { throw 'name runs past the packet' }
        $length = [int]$Packet[$At]
        if ($length -eq 0) {
            if ($next -lt 0) { $next = $At + 1 }
            return @{ Name = (($labels -join '.') + '.').ToLowerInvariant(); Next = $next }
        }
        if (($length -band 0xC0) -eq 0xC0) {
            if ($At + 1 -ge $Packet.Length) { throw 'name runs past the packet' }
            if ($next -lt 0) { $next = $At + 2 }
            $At = (($length -band 0x3F) -shl 8) -bor $Packet[$At + 1]
            continue
        }
        if ($length -gt 63 -or $At + 1 + $length -gt $Packet.Length) { throw 'bad label' }
        $labels += [Text.Encoding]::UTF8.GetString($Packet, $At + 1, $length)
        $At += 1 + $length
    }
    throw 'name does not end'
}

function Read-DnsNumber([byte[]]$Packet, [int]$At) {
    if ($At + 1 -ge $Packet.Length) { throw 'number runs past the packet' }
    return ([int]$Packet[$At] -shl 8) -bor $Packet[$At + 1]
}

function Read-DnsRecord([byte[]]$Packet) {
    if ($Packet.Length -lt 12 -or ($Packet[2] -band 0x80) -eq 0) { throw 'not an answer' }
    $at = 12
    $questions = Read-DnsNumber $Packet 4
    $count = (Read-DnsNumber $Packet 6) + (Read-DnsNumber $Packet 8) + (Read-DnsNumber $Packet 10)
    for ($i = 0; $i -lt $questions; $i++) { $at = (Read-DnsName $Packet $at).Next + 4 }
    for ($i = 0; $i -lt $count; $i++) {
        $name = Read-DnsName $Packet $at
        $at = $name.Next
        $type = Read-DnsNumber $Packet $at
        $alive = ((Read-DnsNumber $Packet ($at + 4)) + (Read-DnsNumber $Packet ($at + 6))) -ne 0
        $size = Read-DnsNumber $Packet ($at + 8)
        $at += 10
        if ($at + $size -gt $Packet.Length) { throw 'record data runs past the packet' }
        $data = $null
        if ($type -eq 1 -and $size -eq 4) {
            $data = $Packet[$at..($at + 3)] -join '.'
        } elseif ($type -eq 12) {
            $data = (Read-DnsName $Packet $at).Name
        } elseif ($type -eq 33 -and $size -ge 7) {
            $data = @{
                Port = Read-DnsNumber $Packet ($at + 4)
                Target = (Read-DnsName $Packet ($at + 6)).Name
            }
        } elseif ($type -eq 16) {
            $data = @{}
            for ($p = $at; $p -lt $at + $size; $p += 1 + $Packet[$p]) {
                if ($p + 1 + $Packet[$p] -gt $at + $size) { throw 'text runs past the record' }
                $key, $value = [Text.Encoding]::UTF8.GetString($Packet, $p + 1, $Packet[$p]) -split '=', 2
                $data[$key] = $value
            }
        }
        [pscustomobject]@{ Name = $name.Name; Type = $type; Alive = $alive; Data = $data }
        $at += $size
    }
}

function Select-DnsData($Records, [int]$Type, [string]$Name) {
    foreach ($record in $Records) {
        if ($record.Type -eq $Type -and $record.Name -eq $Name) { return $record.Data }
    }
}

function Read-Coordinator([byte[]]$Packet, [string]$Service) {
    $records = @(Read-DnsRecord $Packet)
    foreach ($ptr in $records) {
        # TTL 0 은 떠난다는 인사다
        if ($ptr.Type -ne 12 -or $ptr.Name -ne $Service -or -not $ptr.Alive) { continue }
        $srv = Select-DnsData $records 33 $ptr.Data
        if (-not $srv) { continue }
        $address = Select-DnsData $records 1 $srv.Target
        if (-not $address) { continue }
        $name = $ptr.Data.Substring(0, $ptr.Data.Length - $Service.Length - 1)
        $version = ''
        $txt = Select-DnsData $records 16 $ptr.Data
        if ($txt) {
            $version = "$($txt['v'])"
            if ($txt['name']) { $name = $txt['name'] }
        }
        # 바깥에서 온 글이 화면에 나온다. 제어 문자(터미널 명령)를 뺀다
        [pscustomobject]@{
            Name = $name -replace '[\x00-\x1f\x7f-\x9f]', ''
            Url = "http://${address}:$($srv.Port)"
            Version = $version -replace '[^0-9A-Za-z.+-]', ''
        }
    }
}

function Find-Coordinator {
    param([string]$Group = '224.0.0.251', [int]$Port = 5353, [string[]]$From = @(), [double]$Seconds = 3)
    $service = '_rcm._tcp.local.'
    if (-not $From) {
        $From = @([Net.NetworkInformation.NetworkInterface]::GetAllNetworkInterfaces() |
                Where-Object { "$($_.OperationalStatus)" -eq 'Up' -and "$($_.NetworkInterfaceType)" -ne 'Loopback' } |
                ForEach-Object { $_.GetIPProperties().UnicastAddresses } |
                Where-Object { "$($_.Address.AddressFamily)" -eq 'InterNetwork' } |
                ForEach-Object { $_.Address.ToString() })
    }
    # 질문 하나: PTR _rcm._tcp.local.
    $query = [byte[]](0, 0, 0, 0, 0, 1, 0, 0, 0, 0, 0, 0)
    foreach ($label in $service.TrimEnd('.').Split('.')) {
        $query += [byte]$label.Length
        $query += [Text.Encoding]::ASCII.GetBytes($label)
    }
    $query = [byte[]]($query + [byte[]](0, 0, 12, 0, 1))

    $target = New-Object Net.IPEndPoint ([Net.IPAddress]::Parse($Group)), $Port
    $sockets = @()
    foreach ($address in $From) {
        # 랜카드마다 따로 묻는다. 하나가 안 되어도(VPN 등) 나머지로 묻는다
        try {
            $ip = [Net.IPAddress]::Parse($address)
            $udp = New-Object Net.Sockets.UdpClient (New-Object Net.IPEndPoint $ip, 0)
            $level = [Net.Sockets.SocketOptionLevel]::IP
            $udp.Client.SetSocketOption($level, [Net.Sockets.SocketOptionName]::MulticastInterface, $ip.GetAddressBytes())
            $udp.Client.SetSocketOption($level, [Net.Sockets.SocketOptionName]::MulticastTimeToLive, 255)
            $sockets += $udp
        } catch { continue }
    }
    $found = @{}
    $clock = [Diagnostics.Stopwatch]::StartNew()
    $sent = 0
    try {
        while ($clock.Elapsed.TotalSeconds -lt $Seconds) {
            if ($sent -lt 2 -and $clock.Elapsed.TotalSeconds -ge 0.5 * $sent) {
                $sent++
                foreach ($udp in $sockets) {
                    try { $null = $udp.Send($query, $query.Length, $target) } catch { continue }
                }
            }
            Start-Sleep -Milliseconds 50
            foreach ($udp in $sockets) {
                while ($udp.Available -gt 0) {
                    try {
                        $peer = New-Object Net.IPEndPoint ([Net.IPAddress]::Any), 0
                        $answers = @(Read-Coordinator $udp.Receive([ref]$peer) $service)
                    } catch { continue }
                    foreach ($answer in $answers) {
                        # 같은 서버가 랜카드마다 답할 수 있다
                        $key = "$($answer.Name) $(([uri]$answer.Url).Port)"
                        if (-not $found.ContainsKey($key)) { $found[$key] = $answer }
                    }
                }
            }
        }
    } finally { foreach ($udp in $sockets) { $udp.Close() } }
    return @($found.Values | Sort-Object Name, Url)
}

function Format-Server([string]$Text) {
    $url = $Text.Trim().TrimEnd('/')
    if ($url -notmatch '://') {
        if ($url -notmatch ':\d+\z') { $url += ':8787' }
        $url = "http://$url"
    }
    # 주소는 명령줄과 화면에 그대로 들어간다. 계정이나 경로가 든 것은 받지 않는다
    if ($url -notmatch '\Ahttps?://[A-Za-z0-9.-]+(:[0-9]{1,5})?\z') {
        Stop-Install 'that is not an address of a coordinator; it looks like http://192.0.2.10:8787'
    }
    return $url
}

function Select-Coordinator([string]$Given) {
    if ($Given) { return (Format-Server $Given) }
    Write-Info 'looking for a coordinator on this network'
    $found = @(Find-Coordinator | Where-Object { $_ })
    if ($found.Count -eq 1) {
        Write-Info "found $($found[0].Name), $($found[0].Url), rcm $($found[0].Version)"
        return (Format-Server $found[0].Url)
    }
    $what = if ($found.Count) { 'several coordinators answered' } else { 'no coordinator answered on this network' }
    if (-not (Test-CanAsk)) { Stop-Install "$what; say which one with -Server http://HOST:8787" }
    Write-Info "$what."
    for ($i = 0; $i -lt $found.Count; $i++) {
        Write-Info "  $($i + 1)  $($found[$i].Name)  $($found[$i].Url)  rcm $($found[$i].Version)"
    }
    if (-not $found.Count) { Write-Info 'The address is the one you open the rcm web page with.' }
    $ask = if ($found.Count) { 'Number from the list, or address of the coordinator' } else { 'Address of the coordinator' }
    $reply = "$(Read-Answer $ask)".Trim()
    if (-not $reply) { Stop-Install 'no coordinator was chosen' }
    $number = 0
    if ([int]::TryParse($reply, [ref]$number) -and $number -ge 1 -and $number -le $found.Count) {
        return (Format-Server $found[$number - 1].Url)
    }
    return (Format-Server $reply)
}

function Get-CoordinatorVersion([string]$Url) {
    try { $health = Invoke-RestMethod -UseBasicParsing -TimeoutSec 10 "$Url/api/health" } catch {
        Stop-Install "no rcm coordinator answers at $Url ($($_.Exception.Message)); give its address with -Server"
    }
    $version = "$($health.version)"
    # 이 글자가 pipx 의 명령줄에 들어간다. 답하는 쪽은 아직 믿을 수 없으므로 길이를 묶고, 겹친 반복을
    # 쓰지 않는다(되돌아가며 끝없이 맞춰 보게 만들 수 있다)
    if ($version -notmatch '\A([0-9]{1,9}\.[0-9]{1,9}\.[0-9]{1,9})([0-9A-Za-z.+-]{0,63}[0-9A-Za-z])?\z') {
        Stop-Install "$Url does not answer like an rcm coordinator"
    }
    if ([version]$Matches[1] -lt [version]'0.15.0') {
        Stop-Install "the coordinator runs rcm $version; pairing from its web page needs 0.15.0 or newer, so upgrade it first"
    }
    return $version
}

# ── WSL ──────────────────────────────────────────────────────────────────────

function Start-Wsl([string]$Arguments) {
    $info = New-Object Diagnostics.ProcessStartInfo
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
    return [Diagnostics.Process]::Start($info)
}

function Invoke-Wsl([string]$Arguments) {
    $process = Start-Wsl $Arguments
    $process.StandardInput.Close()
    $out = $process.StandardOutput.ReadToEndAsync()
    $err = $process.StandardError.ReadToEndAsync()
    # WSL 이 안 깔린 Windows 의 wsl.exe 는 키를 누르라고 기다릴 수 있다
    if (-not $process.WaitForExit(90000)) {
        $process.Kill()
        return @{ Code = -1; Lines = @() }
    }
    $lines = @(($out.Result + "`n" + $err.Result) -replace "`0", '' -split "`r?`n" |
            ForEach-Object { $_.Trim() } | Where-Object { $_ })
    return @{ Code = $process.ExitCode; Lines = $lines }
}

function Invoke-WslHere([string]$Arguments) {
    # 내려받는 진행 막대가 보이게 이 창에서 돌린다
    $process = Start-Process -FilePath $script:Wsl -ArgumentList $Arguments -NoNewWindow -Wait -PassThru
    return $process.ExitCode
}

function Get-RegisteredDistribution {
    # 설치 · 변환 중이라 `--list` 에 안 나오는 것도 여기에는 있다
    if (-not (Test-Path $script:LxssKey)) { return }
    Get-ChildItem $script:LxssKey | ForEach-Object { $_.GetValue('DistributionName') } | Where-Object { $_ }
}

function Get-Distribution {
    # 「하나도 없다」와 「못 물었다」를 가린다. 못 물은 것을 없는 것으로 읽으면 쓰던 배포판을 새것으로
    # 안다. 새 WSL 은 하나도 없으면 빈 목록과 0 을 주고(WslClient.cpp 의 ListDistributions), 옛 WSL 과
    # WSL 이 안 깔린 Windows 는 그 나라 말의 안내문과 0 이 아닌 값을 준다. 글은 읽지 않고 등록된 것을 본다
    $answer = Invoke-Wsl '--list --quiet'
    if ($answer.Code -eq 0) { return @($answer.Lines) }
    $known = @(Get-RegisteredDistribution)
    if ($known.Count) {
        Stop-Install ("could not ask WSL for its distributions (wsl.exe exit $($answer.Code)), but Windows has " +
            "$($known -join ', ') registered. Nothing in them was changed. See what this says: wsl --status. If WSL itself is gone, " +
            "install it without a distribution, as administrator: wsl --install --no-distribution")
    }
    return @()
}

function Get-WslState {
    # missing 깔아야 한다 · old Windows 에 든 옛 WSL 이다 · restart 깔렸고 재시작을 기다린다 · ready
    if ((Invoke-Wsl '--version').Code -ne 0) {
        if (@(Get-Distribution).Count) { return 'old' }
        return 'missing'
    }
    if (Get-Service vmcompute -ErrorAction SilentlyContinue) { return 'ready' }
    $feature = Get-CimInstance Win32_OptionalFeature -Filter "Name = 'VirtualMachinePlatform'"
    if ($feature -and $feature.InstallState -eq 1) { return 'restart' }
    return 'missing'
}

function Assert-Windows {
    $system = Get-CimInstance Win32_OperatingSystem
    if ([int]$system.BuildNumber -lt 22000) {
        Stop-Install "this is build $($system.BuildNumber) of Windows; Windows 11 (22000 or newer) is needed"
    }
    # 하이퍼바이저가 이미 돌면 Win32_Processor 는 펌웨어 값을 False 로 답한다
    $on = (Get-CimInstance Win32_ComputerSystem).HypervisorPresent -or
        @(Get-CimInstance Win32_Processor | Where-Object { $_.VirtualizationFirmwareEnabled }).Count
    if (-not $on) {
        Stop-Install ('virtualization is off in the firmware of this computer; turn it on in the BIOS/UEFI ' +
            'setup (Intel VT-x, AMD SVM), see https://aka.ms/enablevirtualization')
    }
    Write-Info "Windows 11, build $($system.BuildNumber); virtualization is on"
}

function Get-BootTime { return (Get-CimInstance Win32_OperatingSystem).LastBootUpTime.ToString('s') }

function Get-SystemProgram([string]$Name) {
    # PATH 는 사용자가 바꿀 수 있다. 관리자 권한으로 돌 것은 Windows 폴더에서 바로 집는다
    $path = Join-Path "$env:SystemRoot\System32" $Name
    if (-not (Test-Path -LiteralPath $path)) { Stop-Install "$path was not found" }
    return $path
}

function Invoke-Elevated([string[]]$Steps) {
    # 권한을 올린 쪽은 다른 관리자 계정일 수 있다. 작업의 주인은 SID 로 건넨다
    $me = [Security.Principal.WindowsIdentity]::GetCurrent().User.Value
    $script = Join-Path $script:HomeFolder 'install-rcm-worker.ps1'
    $arguments = "-NoProfile -ExecutionPolicy Bypass -File `"$script`" -Distribution $script:Distribution " +
        "-ElevatedSteps $($Steps -join ',') -ElevatedUser $me"
    $shell = Get-SystemProgram 'WindowsPowerShell\v1.0\powershell.exe'
    try {
        $process = Start-Process $shell -Verb RunAs -ArgumentList $arguments -Wait -PassThru
    } catch { return -1 }
    return $process.ExitCode
}

function Register-Resume {
    $key = 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce'
    $script = Join-Path $script:HomeFolder 'install-rcm-worker.ps1'
    if (-not (Test-Path $key)) { $null = New-Item -Path $key }
    $command = "powershell.exe -NoProfile -ExecutionPolicy Bypass -File `"$script`" -Distribution $script:Distribution -Resume"
    Set-ItemProperty -Path $key -Name "rcm-worker-$script:Distribution" -Value $command
}

function Unregister-Resume {
    Remove-ItemProperty -Path 'HKCU:\Software\Microsoft\Windows\CurrentVersion\RunOnce' `
        -Name "rcm-worker-$script:Distribution" -ErrorAction SilentlyContinue
}

function Restart-ThisComputer { & "$env:SystemRoot\System32\shutdown.exe" /r /t 5 }

function Initialize-Wsl {
    $state = Get-WslState
    if ($state -eq 'old' -and @(Get-Distribution).Count) {
        Stop-Install ('this WSL is older than the one the worker needs, and updating it stops what runs in ' +
            "$(@(Get-Distribution) -join ', '). When nothing important runs there, run: wsl --update")
    }
    $restarted = $script:Settings.RestartFor -and $script:Settings.RestartFor -ne (Get-BootTime)
    $steps = @()
    if ($state -ne 'ready' -and $state -ne 'restart') { $steps += 'wsl' }
    if (-not $script:Settings.SignInOnly -and -not $script:Settings.StartupTask) { $steps += 'startup' }
    if ($steps) {
        Write-Info 'Windows now asks for administrator rights, once. They are used only to:'
        if ($steps -contains 'wsl') { Write-Info '  - install WSL2 (a Windows feature and the WSL package)' }
        if ($steps -contains 'startup') { Write-Info '  - register a task that starts WSL before anybody signs in' }
        $code = Invoke-Elevated $steps
        if ($steps -contains 'wsl') {
            if ($code -eq 10) { Stop-Install 'WSL could not be installed; the administrator window said why' }
            if ($code -ne 0 -and $code -ne 11) {
                Stop-Install 'the administrator rights were refused, and WSL cannot be installed without them'
            }
            $state = Get-WslState
        }
        if ($steps -contains 'startup') {
            $script:Settings.StartupTask = ($code -eq 0)
            Save-Settings
            if ($code -ne 0) {
                Write-Info 'the task that starts with Windows is NOT registered; the worker will start when you sign in'
            }
        }
    }
    if ($state -eq 'ready') {
        $script:Settings.RestartFor = ''
        Save-Settings
        return
    }
    if ($restarted) {
        Stop-Install ('WSL still does not work after the restart; "wsl --status" says what is missing ' +
            '(often virtualization in the BIOS/UEFI setup)')
    }
    $script:Settings.RestartFor = Get-BootTime
    Save-Settings
    Register-Resume
    Write-Host ''
    Write-Color '  WSL is installed. Windows needs a RESTART before it works.' 'Yellow'
    Write-Info 'After the restart, sign in as the same user. This installation then goes on by itself.'
    if ((Test-CanAsk) -and (Read-Answer 'Save your work first. Restart now? [y/N]') -match '\A\s*y') {
        Restart-ThisComputer
    } else { Write-Info 'Not restarting. Restart Windows when it suits you.' }
    exit 3
}

# ── 배포판 안 ────────────────────────────────────────────────────────────────

function Invoke-Linux([string]$Command, [string]$User = '', [scriptblock]$OnLine = { param($l) Write-Info $l }) {
    if ($Command -notmatch '\A[A-Za-z0-9 ._:/+-]+\z') { Stop-Install "refusing to run this in Linux: $Command" }
    $who = if ($User) { "--user $User " } else { '' }
    $process = Start-Wsl "--distribution $script:Distribution ${who}--cd / --exec bash -s -- $Command"
    $err = $process.StandardError.ReadToEndAsync()
    $values = @{}
    $rows = @()
    $last = ''
    try {
        # StandardInput 은 5.1 에서 BOM 을 붙일 수 있다. 바이트를 그대로 보낸다
        $text = [IO.File]::ReadAllText((Join-Path $script:HomeFolder 'rcm-wsl-setup.sh')) -replace "`r", ''
        $bytes = (New-Object Text.UTF8Encoding $false).GetBytes($text)
        try {
            $process.StandardInput.BaseStream.Write($bytes, 0, $bytes.Length)
            $process.StandardInput.BaseStream.Flush()
            $process.StandardInput.Close()
        } catch [IO.IOException] { $last = '' }  # 배포판이 바로 끝났다. 까닭은 종료 코드와 stderr 에 있다
        while ($true) {
            # 기다리는 동안에도 Ctrl-C 가 먹게 조금씩 기다린다
            $reading = $process.StandardOutput.ReadLineAsync()
            while (-not $reading.Wait(200)) { continue }
            $line = $reading.Result
            if ($null -eq $line) { break }
            $line = $line.TrimEnd()
            if ($line -match '\Arcm-wsl::([a-z]+)=(.*)\z') {
                $key = $Matches[1]
                $value = $Matches[2]
                if ('ok', 'fail', 'note' -contains $key) { $rows += , @($key, $value) } else { $values[$key] = $value }
                if ($key -eq 'pid') { $script:WaitingPid = $value }
            } elseif ($line) {
                $last = $line.Trim()
                & $OnLine $line
            }
        }
        $process.WaitForExit()
    } finally { if (-not $process.HasExited) { $process.Kill() } }
    if (-not $last) { $last = ($err.Result -replace "`0", '' -replace '\s+', ' ').Trim() }
    return @{ Code = $process.ExitCode; Values = $values; Rows = $rows; Last = $last }
}

function Invoke-LinuxStep([string]$Command, [string]$User = '') {
    $answer = Invoke-Linux $Command $User
    if ($answer.Code -ne 0) { Stop-Install "in $script:Distribution, '$(($Command -split ' ')[0])': $($answer.Last)" }
    return $answer
}

function Initialize-Distribution {
    $name = @(Get-Distribution) | Where-Object { $_ -eq $script:Distribution } | Select-Object -First 1
    if ($name) {
        if (-not $script:Settings.NewDistribution) { Write-Info "$name is there; it is used as it is, with its own user" }
        return
    }
    if (@(Get-RegisteredDistribution) -contains $script:Distribution) {
        Stop-Install ("$script:Distribution is registered, but WSL does not list it; it may be busy (being installed, " +
            'converted or exported). Nothing in it was changed. See what this says: wsl --list --all --verbose')
    }
    # 먼저 적는다. 깔다가 끊겨도 이 배포판이 우리가 만든 것임을 안다
    $script:Settings.NewDistribution = $true
    Save-Settings
    Write-Info "installing $script:Distribution (a few hundred MB to download)"
    $code = Invoke-WslHere "--install --distribution $script:Distribution --no-launch"
    if (@(Get-Distribution) -notcontains $script:Distribution) {
        # 못 깔았다. 나중에 사람이 손으로 깐 같은 이름의 배포판을 우리 것으로 알지 않는다
        $script:Settings.NewDistribution = $false
        Save-Settings
        Stop-Install ("$script:Distribution could not be installed (wsl.exe exit $code). Try by hand: " +
            "wsl --install --web-download --no-launch -d $script:Distribution")
    }
}

function Initialize-NewDistribution {
    # 이 실행이 만든 배포판에서만 부른다. 꺼지는 것도 그 배포판 하나뿐이다
    $null = Invoke-LinuxStep 'new-user /etc/wsl.conf rcm' 'root'
    $answer = Invoke-Wsl "--terminate $script:Distribution"
    if ($answer.Code -ne 0) { Stop-Install "could not restart the new distribution: $($answer.Lines -join ' ')" }
}

function Get-LinuxState {
    $state = (Invoke-LinuxStep 'state').Values
    $up = '\A(running|degraded|starting)\z'
    if ($script:Settings.NewDistribution -and ($state.uid -eq '0' -or $state.systemd -notmatch $up)) {
        Initialize-NewDistribution
        $state = (Invoke-LinuxStep 'state').Values
    }
    if ($state.uid -notmatch '\A[0-9]+\z' -or $state.user -notmatch '\A[A-Za-z0-9._-]+\z') {
        Stop-Install "$script:Distribution did not answer as expected"
    }
    if ($state.uid -eq '0') {
        Stop-Install ("the default user of $script:Distribution is root, and jobs must not run as root. Give it an " +
            'ordinary default user ([user] default= in /etc/wsl.conf); nothing in it was changed')
    }
    if ($state.systemd -notmatch $up) {
        Stop-Install ("systemd does not run in $script:Distribution ($($state.systemd)). Put systemd=true under [boot] in " +
            "its /etc/wsl.conf, then run: wsl --terminate $script:Distribution; nothing in it was changed")
    }
    if ($script:Settings.NewDistribution) {
        $script:Settings.NewDistribution = $false
        Save-Settings
    }
    if ($state.paired -ne 'yes' -and $state.knock) {
        Stop-Install ("a pairing already waits in $script:Distribution (process $($state.knock)). Finish that one, or end " +
            "it with: wsl -d $script:Distribution -- kill $($state.knock)")
    }
    return $state
}

function Assert-SameCoordinator($State) {
    # 다른 코디네이터와 짝지은 설정을 이 코디네이터의 것으로 알고 지나치지 않는다. 같은 코디네이터를
    # 이름 · IP · auto 로 적을 수 있으므로 글자가 다르면 그 서버가 짝지을 때 나눈 비밀을 아는지 묻는다
    $script:OtherAddress = ''
    $theirs = "$($State.server)"
    $mine = $script:Settings.Server
    if ($State.paired -ne 'yes' -or -not $theirs -or $theirs.TrimEnd('/') -eq $mine) { return }
    $same = (Invoke-LinuxStep "same $mine").Values.same
    if ($same -eq 'yes') { return }
    if ($same -ne 'no') {
        $script:OtherAddress = $theirs
        return
    }
    $folder = '~/.config/rcm'
    Write-Info "this computer is paired with the coordinator at $theirs."
    Write-Info "The one at $mine is another coordinator, or one whose pairing key was made anew. To go on, either"
    if ($theirs -match '://') {
        Write-Info "  - keep the old one:    $(Get-InstallCommand) -Server $theirs"
    }
    Write-Info "  - or change to $mine. Take the worker out, move its settings aside and install again:"
    Write-Info "      $(Get-InstallCommand) -Uninstall"
    Write-Info ("      wsl -d $script:Distribution --exec sh -c 'cd $folder && mv worker.toml worker.toml.old && " +
        "mv -f service/rcm-worker.service service/rcm-worker.service.old'")
    Write-Info "      $(Get-InstallCommand) -Server $mine"
    Write-Info '    The old token stays valid on the old coordinator until you revoke it there: rcm token revoke <name>'
    Stop-Install "this worker belongs to $theirs, not to $mine; nothing was changed"
}

# ── 짝짓기 ───────────────────────────────────────────────────────────────────

function Show-Pairing([string]$Url, [string]$Code, [string]$Name, [string]$Mark, [string]$Pool, [bool]$Replace, [bool]$Cancel = $false) {
    $line = '=' * 74
    Write-Host ''
    Write-Color $line 'Yellow'
    Write-Color '  CONNECT THIS COMPUTER. Do this in a browser, best on the coordinator.' 'Yellow'
    Write-Color $line 'Yellow'
    Write-Host ''
    Write-Host '  1. Open this page:'
    Write-Host ''
    Write-Color "         $Url/#/nearby" 'White'
    Write-Host ''
    Write-Host '  2. The page wants an ADMIN TOKEN, unless this browser already has one.'
    Write-Host '     It is NOT on this screen. Make one on the coordinator, the computer'
    Write-Host '     that runs "rcm serve", and put it in the token box of the page:'
    Write-Host ''
    Write-Color '         rcm token add <name> --admin' 'White'
    Write-Host ''
    if ($Cancel) {
        # 코디네이터의 옛 창은 10분 동안 열려 있고, 그동안 새 연결을 409 로 거절한다
        Write-Color '  First press "Cancel" where the page still waits for the last try.' 'Yellow'
        Write-Color '  Until you do, it refuses a new connection for up to ten minutes.' 'Yellow'
        Write-Host ''
    }
    Write-Host '  3. In the list, find this computer and press Connect:'
    Write-Host ''
    Write-Color "         $Name   mark $Mark" 'White'
    Write-Host ''
    Write-Host '  4. A window opens. Its Pool box holds "default". Clear it and type:'
    Write-Host ''
    Write-Color "         $Pool" 'Green'
    Write-Host ''
    Write-Host '     With "default" left there, jobs of other projects could come to this'
    Write-Host '     computer, so this installation refuses it.'
    if ($Replace) {
        Write-Host ''
        Write-Color '     Also tick "Replace the token with this name".' 'Yellow'
    }
    Write-Host ''
    Write-Host '  5. In the same window, type this PAIRING CODE (without the spaces):'
    Write-Host ''
    Write-Color "         $($Code.ToCharArray() -join ' ')" 'Green'
    Write-Host ''
    Write-Host '  The code is NOT a token. It goes only into the window of step 5 and works'
    Write-Host '  for this one connection. The token box of step 2 does not take it.'
    Write-Color $line 'Yellow'
    Write-Host ''
    Write-Info 'Waiting for the connection, at most 60 minutes. Ctrl-C stops it.'
}

function Connect-Worker([bool]$Replace, [bool]$Cancel) {
    # 되면 True, 화면에서 다른 풀을 골랐으면 False
    $script:WaitingPid = ''
    $script:ReplaceToken = $Replace
    $script:CancelFirst = $Cancel
    $script:Paired = $false
    $done = $false
    try {
        $answer = Invoke-Linux "knock $($script:Settings.Server) $($script:Settings.Pool)" '' {
            param($l)
            if ($l -match '\Acode:\s+([A-Z0-9-]+)\s.*next to (.+) \S ([0-9a-f]{6})\z') {
                Show-Pairing $script:Settings.Server $Matches[1] $Matches[2] $Matches[3] $script:Settings.Pool `
                    $script:ReplaceToken $script:CancelFirst
            } elseif ($l -notmatch '\A(this machine:|waiting for a coordinator)' -and -not $script:Paired) {
                Write-Info $l
                # 그 뒤는 사람이 칠 명령이다. 이 스크립트가 대신 하므로 보이지 않는다
                if ($l -match '\Apaired with ') { $script:Paired = $true }
            }
        }
        $done = $true
    } finally {
        # Ctrl-C: wsl.exe 만 죽이면 Linux 쪽은 계속 기다린다
        if (-not $done -and $script:WaitingPid -match '\A[0-9]+\z') {
            $null = Invoke-Wsl "--distribution $script:Distribution --exec kill $script:WaitingPid"
        }
    }
    if ($answer.Code -eq 0) { return $true }
    if ($answer.Last -match "differs from the coordinator's pool") { return $false }
    Stop-Install "this computer was not connected: $($answer.Last)"
}

function Initialize-Pairing($State) {
    $wanted = $script:Settings.Pool
    $replace = $false
    $cancel = $false
    for ($try = 1; $try -le 5; $try++) {
        if ($State.paired -eq 'yes') {
            if ($State.pool -eq $wanted) { return }
            Write-Color "  This computer is paired for the pool '$($State.pool)', not '$wanted'." 'Yellow'
            Write-Info 'The token is bound to that pool on the coordinator, and jobs of other projects could come here.'
            Write-Info "To keep that pool on purpose, run this again with -Pool $($State.pool)."
            $aside = Invoke-Linux 'aside'
            if ($aside.Code -ne 0) {
                Stop-Install ("$($aside.Last). Keep it with -Pool $($State.pool), or take the worker out with " +
                    '-Uninstall first and then run this again')
            }
            Write-Color '  The worker was NOT started.' 'Yellow'
            Write-Info 'The old token still exists on the coordinator. Replace it in step 4 below, or revoke it there:'
            Write-Info '  rcm token list, then rcm token revoke <name>'
            # 짝짓고도 또 다른 풀이면 같은 말을 되풀이하지 않는다
            if ($try -ge 3) { break }
            $replace = $true
            $cancel = $false
            Write-Info 'Pair it again:'
        }
        if (Connect-Worker $replace $cancel) {
            $State = (Invoke-LinuxStep 'state').Values
            if ($State.paired -ne 'yes') {
                Stop-Install 'connected, but not as a worker; choose the role "worker" in the window of the page'
            }
            if ($State.pool -eq $wanted) { return }
        } else {
            $cancel = $true
            Write-Color "  Another pool was chosen on the page. Nothing was connected. Here is a new code for the pool '$wanted':" 'Yellow'
        }
    }
    Stop-Install "this computer was not paired for the pool '$wanted'; the worker was not started"
}

# ── 붙잡는 작업 ──────────────────────────────────────────────────────────────

function Invoke-Holder([string]$Arguments) {
    $script = Join-Path $script:HomeFolder 'rcm-wsl-worker.ps1'
    $shell = Get-SystemProgram 'WindowsPowerShell\v1.0\powershell.exe'
    $process = Start-Process $shell -NoNewWindow -Wait -PassThru -ArgumentList (
        "-NoProfile -ExecutionPolicy Bypass -File `"$script`" $Arguments -Distribution $script:Distribution")
    return $process.ExitCode
}

function Get-StartupRow {
    # 등록할 때는 배포판이 아직 없어서 아무것도 못 봤을 수 있다. 여기서 한 번 더 본다
    if (-not $script:Settings.StartupTask) {
        return 'note', 'no task starts with Windows; the worker starts when you sign in'
    }
    if ((Invoke-Holder 'status -AtStartup') -eq 0) {
        return 'ok', ('startup task|holds WSL open now, while you are signed in; not observed: a start of Windows ' +
            'with nobody signed in')
    }
    return 'note', ('the task that starts with Windows is registered but holds nothing open now; the sign-in task ' +
        "does. To remove it, in an administrator's PowerShell: powershell -ExecutionPolicy Bypass -File " +
        "`"$(Join-Path "$script:HomeFolder" 'rcm-wsl-worker.ps1')`" unregister -AtStartup -Distribution $script:Distribution")
}

# ── 처음부터 끝까지 ──────────────────────────────────────────────────────────

function Invoke-Install {
    Write-Step 'This computer'
    Assert-Windows
    $names = @(Get-Distribution)  # 못 물으면 여기서 멈춘다. 아직 아무것도 하지 않았다

    Write-Step 'The coordinator'
    $script:Settings.Server = Select-Coordinator $script:Settings.Server
    $version = Get-CoordinatorVersion $script:Settings.Server
    Write-Info "$($script:Settings.Server) runs rcm $version"

    Write-Step 'WSL'
    $state = $null
    if ($names -contains $script:Distribution -and -not $script:Settings.NewDistribution -and
        (Get-WslState) -eq 'ready') {
        # 쓰던 배포판은 먼저 읽기만 한다. 쓸 수 없는 것이면 권한을 묻거나 답을 저장하기 전에 멈춘다
        Initialize-Distribution
        $state = Get-LinuxState
        Assert-SameCoordinator $state
    }
    Save-Settings
    Initialize-Wsl
    Unregister-Resume
    if (-not $state) {
        Initialize-Distribution
        $state = Get-LinuxState
        Assert-SameCoordinator $state
    }
    Write-Info "the worker will run as the Linux user $($state.user)"
    $checks = if ($script:Settings.LinuxChecks) { ' checks' } else { '' }

    Write-Step 'Programs the worker needs'
    $null = Invoke-LinuxStep "packages$checks" 'root'
    $null = Invoke-LinuxStep "linger $($state.user)" 'root'
    $null = Invoke-LinuxStep 'clock' 'root'
    if ($state.paired -eq 'yes' -and $state.rcm) {
        Write-Info "rcm $($state.rcm) is there and paired; the worker follows the coordinator's version by itself"
    } else { $null = Invoke-LinuxStep "rcm $version" }
    if ($checks) { $null = Invoke-LinuxStep 'rust' }
    $null = Invoke-LinuxStep "reach $($script:Settings.Server)"

    Write-Step 'Pairing'
    Initialize-Pairing $state
    Write-Info "this computer is paired for the pool '$($script:Settings.Pool)'"

    Write-Step 'Keeping it running'
    if ((Invoke-Holder 'register') -ne 0) { Stop-Install 'the task that holds WSL open from sign-in could not be registered' }
    $service = Invoke-LinuxStep "service $($script:Settings.Pool)$checks"

    Write-Step 'Reading everything back'
    $verify = Invoke-Linux "verify$checks"
    $rows = @($service.Rows) + @($verify.Rows)
    if ((Invoke-Holder 'status') -eq 0) { $rows += , @('ok', 'from sign-in on|a task holds WSL open') }
    else { $rows += , @('fail', 'from sign-in on|the task does not hold WSL open') }
    $rows += , @(Get-StartupRow)
    if ($script:OtherAddress) {
        $rows += , @('note', ("the worker is paired with $($script:OtherAddress); this installation could not tell " +
                "whether $($script:Settings.Server) is the same coordinator"))
    }
    Show-Summary $rows $verify.Code
}

function Show-Summary($Rows, [int]$Code) {
    Write-Step 'What was observed'
    $bad = $Code -ne 0
    foreach ($row in $Rows) {
        if (-not $row) { continue }
        $name, $detail = $row[1] -split '\|', 2
        if ($row[0] -eq 'fail') {
            $bad = $true
            Write-Color ('  FAIL  {0,-26} {1}' -f $name, $detail) 'Red'
        } elseif ($row[0] -eq 'ok') {
            Write-Host ('  ok    {0,-26} {1}' -f $name, $detail)
        } else { Write-Color "  note  $($row[1])" 'Yellow' }
    }
    if ($bad) { Stop-Install 'the worker is not ready; see the FAIL lines above' }
    Write-Host ''
    Write-Color '  This computer is a worker. The coordinator lists it: rcm machines' 'Green'
    Write-Host ''
    Write-Info 'Not observed: a restart of Windows. To see whether the worker comes back before anybody'
    Write-Info 'signs in, restart, wait five minutes without signing in, and run "rcm machines" elsewhere.'
    Write-Info 'While this computer sleeps, no job runs: set it not to sleep.'
    if ($script:Settings.LinuxChecks) {
        Write-Info 'No check job arrives before the coordinator has its preset (CONTRIBUTING.md).'
    }
    Write-Host ''
    Write-Info 'To remove the worker again:'
    Write-Info "  $(Get-InstallCommand) -Uninstall"
    Exit-Install 0
}

function Invoke-Uninstall {
    Write-Step "Removing the worker from $script:Distribution"
    if ((Test-CanAsk) -and (Read-Answer 'This stops the worker and any job it runs. Go on? [y/N]') -notmatch '\A\s*y') {
        Write-Info 'nothing was changed'
        return
    }
    Unregister-Resume
    if (@(Get-Distribution) -contains $script:Distribution) { $null = Invoke-LinuxStep 'remove' }
    if ($script:Settings.StartupTask) {
        Write-Info 'Windows now asks for administrator rights to remove the task that starts with Windows'
        if ((Invoke-Elevated @('unstartup')) -ne 0) { Stop-Install 'the task that starts with Windows is still there' }
        $script:Settings.StartupTask = $false
        Save-Settings
    }
    if ((Invoke-Holder 'unregister') -ne 0) { Stop-Install 'the sign-in task is still there' }
    if (Test-Path -LiteralPath (Get-SettingsPath)) { Remove-Item -LiteralPath (Get-SettingsPath) }
    Write-Host ''
    Write-Info 'Removed: the worker service, the tasks and the answers stored on Windows. Still there:'
    Write-Info "  - the worker's token. On the coordinator: rcm token list, then rcm token revoke <name>"
    Write-Info "  - $script:Distribution with rcm and its settings. This deletes ALL of it, your own files included:"
    Write-Info "      wsl --unregister $script:Distribution"
    Write-Info "  - systemd-timesyncd stays off there. To turn it on again:"
    Write-Info "      wsl -d $script:Distribution -u root -- systemctl enable --now systemd-timesyncd"
    Write-Info "  - the folder of this script: $script:HomeFolder"
}

function Invoke-ElevatedStep([string[]]$Steps) {
    # 0 됨 · 10 WSL 을 못 깔았다 · 11 작업을 못 등록하거나 못 지웠다
    $code = 0
    if ($Steps -contains 'wsl') {
        Write-Step 'Installing WSL2'
        $exit = Invoke-WslHere '--install --no-distribution'
        # Windows 에 든 옛 WSL 이면 새 패키지까지 받는다. 배포판이 하나도 없을 때만 여기로 온다
        if ($exit -eq 0 -and (Invoke-Wsl '--version').Code -ne 0) { $exit = Invoke-WslHere '--update' }
        if ($exit -ne 0) {
            Write-Color "wsl.exe ended with $exit" 'Red'
            $code = 10
        }
    }
    $who = "-AtStartup -UserSid $script:ElevatedUser"
    if ($code -eq 0 -and $Steps -contains 'startup') {
        Write-Step 'The task that starts with Windows'
        if ((Invoke-Holder "register $who") -ne 0) {
            # 안 되는 작업이 5초마다 헛돌게 두지 않는다
            $null = Invoke-Holder "unregister $who"
            $code = 11
        }
    }
    if ($Steps -contains 'unstartup' -and (Invoke-Holder "unregister $who") -ne 0) { $code = 11 }
    if ($code -ne 0) { $null = Read-Answer 'Press Enter to close this window' }
    exit $code
}

# ── 시작 ─────────────────────────────────────────────────────────────────────

function Stop-Usage([string]$Text) {
    [Console]::Error.WriteLine("install-rcm-worker: $Text")
    exit 2
}

if ($PSVersionTable.PSEdition -eq 'Core' -and -not $IsWindows) { Stop-Usage 'run this on Windows 11' }
if ($Distribution -notmatch '\A[A-Za-z0-9][A-Za-z0-9._-]*\z') {
    Stop-Usage '-Distribution takes letters, digits, dot, dash and underscore'
}
if ($Pool -notmatch '\A[A-Za-z0-9][A-Za-z0-9._-]{0,63}\z') {
    Stop-Usage '-Pool takes letters, digits, dot, dash and underscore'
}

$HomeFolder = Join-Path $env:LOCALAPPDATA 'rcm-wsl-worker'
# 5.1 은 옛 TLS 로 시작할 수 있다. GitHub 는 1.2 부터 받는다
[Net.ServicePointManager]::SecurityProtocol = [Net.ServicePointManager]::SecurityProtocol -bor [Net.SecurityProtocolType]::Tls12
$ProgressPreference = 'SilentlyContinue'  # 5.1 의 진행 막대는 내려받기를 느리게 한다

try {
    if ($ElevatedSteps) {
        $Wsl = Get-SystemProgram 'wsl.exe'
        # 권한을 올린 쪽의 LOCALAPPDATA 는 다른 계정의 것일 수 있다. 부른 쪽의 사본 옆에서 찾는다
        $HomeFolder = $PSScriptRoot
        if ($ElevatedUser -notmatch '\AS-1-[0-9-]+\z') { Stop-Usage '-ElevatedUser takes a SID' }
        Invoke-ElevatedStep ($ElevatedSteps -split ',')
    }
    $found = Get-Command wsl.exe -CommandType Application -ErrorAction SilentlyContinue | Select-Object -First 1
    if (-not $found) { Stop-Install 'wsl.exe was not found; this Windows cannot run WSL' }
    $Wsl = $found.Source
    Copy-Files $PSScriptRoot
    $Settings = Read-Settings
    foreach ($name in 'Server', 'Pool', 'LinuxChecks', 'SignInOnly') {
        if ($PSBoundParameters.ContainsKey($name)) {
            $value = $PSBoundParameters[$name]
            $Settings[$name] = if ($value -is [string]) { $value } else { [bool]$value }
        }
    }
    if ($Uninstall) { Invoke-Uninstall } else {
        Show-Remembered $PSBoundParameters
        Invoke-Install
    }
} catch {
    Stop-Install $_.Exception.Message
}
exit 0
