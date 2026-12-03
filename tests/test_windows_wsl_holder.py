"""Windows PC 가 WSL2 를 거쳐 워커가 되는 길 (dev-lite 카드 WH, 2026-12-03).

WSL 안의 워커는 평범한 Linux 워커다(`rcm setup --role worker` 가 쓰는 systemd user unit). 없던 것은
Windows 쪽이다. WSL 은 부팅 때 뜨지 않고, systemd 서비스는 배포판을 살려 두지 않는다(Microsoft 의
「Use systemd to manage Linux services with WSL」). `examples/windows/rcm-wsl-worker.ps1` 이 로그온
때 배포판을 띄우고 붙잡는 예약 작업을 만든다.

- WH1 스크립트의 계약 — PowerShell 이 없는 CI 에서도 글로 읽어 잠근다.
- WH2 PowerShell 5.1 이 읽는 꼴이고 실제 파서가 오류 없이 읽는다.
- WH3 배포판이 없거나 systemd 가 안 돌면 한 줄로 말하고 0 이 아닌 값으로 끝난다.
  그때는 아무것도 등록하지 않는다.
- WH4 등록 · 되읽기 · 붙잡기 · 되살리기 · 두 번 실행 · 제거(가짜 wsl.exe, 진짜 작업 스케줄러).
- WH5 문서 — 두 사용 안내의 「Windows (WSL)」, README, CHANGELOG.
- WH6 `.gitattributes` 의 `*.sh text eol=lf`.

WH4 는 이 PC 의 작업 스케줄러에 임시 작업을 만들었다가 지운다. 시험이 중간에 죽으면 작업이 남으므로
`RCM_TEST_TASK_SCHEDULER=1` 을 준 Windows 에서만 돈다.
"""

from __future__ import annotations

import json
import os
import re
import shutil
import subprocess
import sys
import time
import uuid
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "examples" / "windows" / "rcm-wsl-worker.ps1"
USAGE = ROOT / "docs" / "usage.md"
USAGE_KO = ROOT / "docs" / "usage.ko.md"
GUIDES = [pytest.param(USAGE, id="en"), pytest.param(USAGE_KO, id="ko")]
BOM = b"\xef\xbb\xbf"

#: Windows 에서는 5.1(`powershell`)을 먼저 쓴다 — 스크립트가 약속한 판이다
POWERSHELL = shutil.which("powershell") or shutil.which("pwsh")
needs_powershell = pytest.mark.skipif(POWERSHELL is None, reason="no PowerShell on PATH")
needs_windows = pytest.mark.skipif(sys.platform != "win32", reason="needs Windows")


def script_text() -> str:
    assert SCRIPT.is_file(), f"missing {SCRIPT.relative_to(ROOT)}"
    return SCRIPT.read_text(encoding="utf-8-sig")


def code() -> str:
    """주석을 뺀 스크립트 — 주석에 적힌 낱말로 시험이 초록이 되지 않게 한다."""
    text = re.sub(r"<#.*?#>", "", script_text(), flags=re.S)
    return re.sub(r"(?m)^\s*#.*$", "", text)


def run_ps(
    *args: str,
    path_first: Path | None = None,
    timeout: float = 90,
    more: dict[str, str] | None = None,
):
    env = {**os.environ, **(more or {})}
    if path_first is not None:
        env["PATH"] = f"{path_first}{os.pathsep}{env['PATH']}"
    return subprocess.run(
        [POWERSHELL, "-NoProfile", "-NonInteractive", *args],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        env=env,
        stdin=subprocess.DEVNULL,
    )


def run_script(*args: str, path_first: Path | None = None, timeout: float = 90):
    assert SCRIPT.is_file(), f"missing {SCRIPT.relative_to(ROOT)}"
    bypass = ["-ExecutionPolicy", "Bypass"] if sys.platform == "win32" else []
    return run_ps(*bypass, "-File", str(SCRIPT), *args, path_first=path_first, timeout=timeout)


def one_error_line(r: subprocess.CompletedProcess) -> str:
    lines = [ln for ln in r.stderr.splitlines() if ln.strip()]
    assert len(lines) == 1, (r.returncode, r.stdout, r.stderr)
    assert lines[0].startswith("rcm-wsl-worker: "), lines
    return lines[0]


# ── WH1 스크립트의 계약 ───────────────────────────────────────────────────────

CONTRACT = [
    ("three actions", r"@\('register', 'status', 'unregister'\) -notcontains \$Action"),
    ("distribution parameter", r"\[string\]\$Distribution\b"),
    ("task name parameter", r"\[string\]\$TaskName\b"),
    ("logon trigger for this user", r"New-ScheduledTaskTrigger -AtLogOn -User \$"),
    ("repeating trigger", r"-Once .*-RepetitionInterval \(New-TimeSpan -Minutes 1\)"),
    ("no elevation", r"-LogonType Interactive -RunLevel Limited"),
    ("starts on battery", r"-AllowStartIfOnBatteries"),
    ("goes on when unplugged", r"-DontStopIfGoingOnBatteries"),
    ("no time limit", r"-ExecutionTimeLimit \(\[TimeSpan\]::Zero\)"),
    ("one instance", r"-MultipleInstances IgnoreNew"),
    (
        "holds the distribution open",
        r"--distribution \$\w+ --exec env RCM_WSL_HOLDER=\$TaskName sleep infinity",
    ),
    ("the holder loops", r"while \(`?\$true\)"),
    ("reads the account back", r"LogonType\)\" -ne 'Interactive'.*RunLevel\)\" -ne 'Limited'"),
    ("reads the limit back", r"ExecutionTimeLimit -ne 'PT0S'"),
    ("reads the battery settings back", r"DisallowStartIfOnBatteries.*StopIfGoingOnBatteries"),
    ("asks systemd", r"systemctl is-system-running"),
    ("looks at the holder process", r"Win32_Process"),
    ("removes without a prompt", r"Unregister-ScheduledTask .*-Confirm:\$false"),
]


@pytest.mark.parametrize(("what", "pattern"), CONTRACT, ids=[w for w, _ in CONTRACT])
def test_wh1_script_contract(what: str, pattern: str):
    assert re.search(pattern, code(), re.S), f"script lacks {what}: /{pattern}/"


FORBIDDEN = [
    ("a token or config file", r"RCM_WORKER_TOKEN|RCM_TOKEN|worker\.toml|pair_secret|\$token"),
    ("a password", r"-Password|Get-Credential|ConvertTo-SecureString"),
    ("elevation", r"RunLevel Highest|-Verb RunAs"),
    ("stopping or installing WSL", r"--shutdown|--terminate|--install|--unregister"),
    ("RestartCount, which did not restart a killed task", r"-RestartCount"),
    ("PowerShell 7 syntax", r"&&|\|\||\?\?|\?\."),
]


@pytest.mark.parametrize(("what", "pattern"), FORBIDDEN, ids=[w for w, _ in FORBIDDEN])
def test_wh1_script_never_does(what: str, pattern: str):
    # 출력 문장에 나오는 `wsl --shutdown` 같은 안내는 실행이 아니다 — 문자열을 찍는 줄은 뺀다
    lines = [ln for ln in code().splitlines() if not re.match(r"\s*(Write-Line|Stop-Script)\b", ln)]
    assert lines
    assert not re.search(pattern, "\n".join(lines)), f"script has {what}"


# ── WH2 PowerShell 5.1 이 읽는 꼴 ─────────────────────────────────────────────


def test_wh2_script_has_a_bom_and_only_comments_are_korean():
    """5.1 은 BOM 없는 파일을 시스템 코드 페이지로 읽는다. 그러면 한국어 주석이 깨지고
    줄 끝까지 삼킬 수 있다."""
    assert SCRIPT.is_file(), f"missing {SCRIPT.relative_to(ROOT)}"
    assert SCRIPT.read_bytes().startswith(BOM)
    assert re.search(r"(?m)^\s*#.*[가-힣]", script_text()), "comments are Korean in this repository"
    assert code().isascii(), "script output and identifiers are English"


@needs_powershell
def test_wh2_real_powershell_parses_the_script():
    assert SCRIPT.is_file(), f"missing {SCRIPT.relative_to(ROOT)}"
    quoted = str(SCRIPT).replace("'", "''")
    r = run_ps(
        "-Command",
        "$e = $null; $t = $null; "
        "$null = [Management.Automation.Language.Parser]::ParseFile("
        f"'{quoted}', [ref]$t, [ref]$e); "
        "foreach ($x in $e) { $x.ToString() }; 'errors=' + @($e).Count",
    )
    assert r.stdout.split()[-1:] == ["errors=0"], (r.stdout, r.stderr)


# ── WH3 실패는 한 줄과 0 이 아닌 종료 ─────────────────────────────────────────

MISSING = "rcm-no-such-distribution"


@needs_powershell
def test_wh3_a_missing_distribution_is_one_line_and_exit_1():
    """Windows 밖의 pwsh 에는 wsl.exe 가 없다 — 그때도 같은 꼴로 끝난다."""
    r = run_script("register", "-Distribution", MISSING)
    assert r.returncode == 1, (r.stdout, r.stderr)
    line = one_error_line(r)
    if sys.platform == "win32" and shutil.which("wsl.exe"):
        assert f"distribution '{MISSING}' does not exist" in line
        assert "nothing was registered" in line
    else:
        assert "wsl.exe" in line
    assert "registered for" not in r.stdout


@needs_powershell
@pytest.mark.parametrize("args", [(), ("register",), ("register", "-Distribution", "a b'; exit 0")])
def test_wh3_no_or_unusable_distribution_name_is_usage_exit_2(args: tuple[str, ...]):
    r = run_script(*args)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert "-Distribution" in one_error_line(r)


@needs_powershell
@pytest.mark.parametrize(
    ("args", "named"),
    [
        (("registr", "-Distribution", "Fake-1.0"), "registr"),
        (("status", "-Distribution", "Fake-1.0", "-TaskName", "two words"), "-TaskName"),
    ],
)
def test_wh3_a_wrong_action_or_task_name_is_usage_exit_2(args: tuple[str, ...], named: str):
    r = run_script(*args)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert named in one_error_line(r)


#: 배포판 하나(Fake-1.0)만 아는 가짜 wsl.exe. 이름표 파일 `systemd.txt` 로 systemd 의 답을 바꾼다.
#: `utf16.txt` 가 있으면 `WSL_UTF8` 을 모르는 옛 wsl.exe 처럼 목록을 UTF-16 으로 낸다. `none.txt` 가
#: 있으면 배포판이 하나도 없다 — 진짜처럼 안내문을 표준 출력에 찍고 0 이 아닌 값으로 끝난다.
FAKE_WSL = r"""
using System; using System.IO; using System.Threading;
static class P { static int Main(string[] a) {
  string line = string.Join(" ", a);
  string here = AppDomain.CurrentDomain.BaseDirectory;
  if (line.StartsWith("--list") && File.Exists(Path.Combine(here, "none.txt"))) {
    Console.WriteLine("There are no installed distributions."); return -1; }
  if (line.StartsWith("--list") && File.Exists(Path.Combine(here, "utf16.txt"))) {
    byte[] b = System.Text.Encoding.Unicode.GetBytes("Fake-1.0\r\n");
    using (Stream o = Console.OpenStandardOutput()) o.Write(b, 0, b.Length);
    return 0; }
  if (line == "--list --quiet" || line == "--list --running --quiet") {
    Console.WriteLine("Fake-1.0"); return 0; }
  if (line == "--distribution Fake-1.0 --exec systemctl is-system-running") {
    string dir = AppDomain.CurrentDomain.BaseDirectory;
    string s = File.ReadAllText(Path.Combine(dir, "systemd.txt")).Trim();
    Console.WriteLine(s); return s == "running" ? 0 : 1; }
  if (line.StartsWith("--distribution Fake-1.0 --exec ") && line.EndsWith("sleep infinity")) {
    Thread.Sleep(Timeout.Infinite); return 0; }
  Console.Error.WriteLine("unexpected: " + line); return 64; } }
"""


@pytest.fixture
def fake_wsl(tmp_path: Path) -> Path:
    d = tmp_path / "fake wsl"
    d.mkdir()
    src = d / "wsl.cs"
    src.write_text(FAKE_WSL, encoding="utf-8")
    r = run_ps(
        "-Command",
        f"Add-Type -TypeDefinition ([IO.File]::ReadAllText('{src}')) "
        f"-OutputAssembly '{d / 'wsl.exe'}' -OutputType ConsoleApplication",
    )
    assert (d / "wsl.exe").is_file(), (r.stdout, r.stderr)
    (d / "systemd.txt").write_text("running")
    return d


def task_names() -> set[str]:
    r = run_ps("-Command", "(Get-ScheduledTask -TaskPath '\\').TaskName")
    return set(r.stdout.splitlines())


def clean_up(name: str, fake: Path) -> None:
    """임시 작업과 가짜 wsl.exe 를 지운다. 시험이 어디서 실패했든 남기지 않는다."""
    run_ps(
        "-Command",
        f"Stop-ScheduledTask '{name}' -ErrorAction SilentlyContinue; "
        f"Unregister-ScheduledTask '{name}' -Confirm:$false -ErrorAction SilentlyContinue; "
        f"Get-Process wsl -ErrorAction SilentlyContinue | "
        f"Where-Object {{ $_.Path -eq '{fake / 'wsl.exe'}' }} | Stop-Process -Force",
    )
    assert name not in task_names()


@needs_windows
@pytest.mark.parametrize("utf16", [False, True], ids=["utf8", "utf16"])
def test_wh3_systemd_not_running_is_one_line_and_registers_nothing(fake_wsl: Path, utf16: bool):
    (fake_wsl / "systemd.txt").write_text("offline")
    if utf16:
        (fake_wsl / "utf16.txt").write_text("")
    name = f"rcm-TEMPORARY-{uuid.uuid4().hex[:8]}"
    args = ("register", "-Distribution", "Fake-1.0", "-TaskName", name)
    try:
        r = run_script(*args, path_first=fake_wsl)
        assert r.returncode == 1, (r.stdout, r.stderr)
        line = one_error_line(r)
        assert "systemd is not running in 'Fake-1.0'" in line and "offline" in line
        assert "nothing was registered" in line
        assert name not in task_names()
    finally:
        clean_up(name, fake_wsl)


@needs_windows
def test_wh3_the_no_distributions_notice_is_not_read_as_names(fake_wsl: Path):
    (fake_wsl / "none.txt").write_text("")
    r = run_script("register", "-Distribution", "Fake-1.0", path_first=fake_wsl)
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert "does not exist (installed: none)" in one_error_line(r)


# ── WH4 진짜 작업 스케줄러 ────────────────────────────────────────────────────


def holders(fake: Path) -> list[int]:
    """가짜 wsl.exe 로 떠 있는 붙잡기 프로세스."""
    r = run_ps(
        "-Command",
        "ConvertTo-Json @(Get-CimInstance Win32_Process -Filter \"Name='wsl.exe'\" | "
        f"Where-Object {{ $_.ExecutablePath -eq '{fake / 'wsl.exe'}' }} | "
        "ForEach-Object { [int]$_.ProcessId })",
    )
    return json.loads(r.stdout or "[]")


def task_state(name: str) -> str:
    return run_ps("-Command", f"\"$((Get-ScheduledTask '{name}').State)\"").stdout.strip()


def wait_for_new_holder(fake: Path, old: list[int], seconds: float) -> list[int]:
    """새로 생긴 붙잡기 프로세스를 기다린다."""
    end = time.monotonic() + seconds
    while time.monotonic() < end:
        now = holders(fake)
        if set(now) - set(old):
            return now
        time.sleep(1)
    raise AssertionError(f"no new holder within {seconds}s (old {old})")


@needs_windows
@pytest.mark.slow
@pytest.mark.skipif(
    os.environ.get("RCM_TEST_TASK_SCHEDULER") != "1",
    reason="registers a temporary scheduled task; set RCM_TEST_TASK_SCHEDULER=1",
)
def test_wh4_register_hold_restart_register_again_and_remove(fake_wsl: Path):
    name = f"rcm-TEMPORARY-{uuid.uuid4().hex[:8]}"
    rest = ("-Distribution", "Fake-1.0", "-TaskName", name)

    def do(action: str) -> subprocess.CompletedProcess:
        return run_script(action, *rest, path_first=fake_wsl)

    try:
        r = do("status")
        assert r.returncode == 1 and "not registered" in r.stdout, (r.stdout, r.stderr)

        r = do("register")
        assert r.returncode == 0, (r.stdout, r.stderr)
        assert name in task_names()
        first = holders(fake_wsl)
        assert len(first) == 1 and str(first[0]) in r.stdout, (first, r.stdout)
        for typed in ("Fake-1.0", "fake-1.0"):
            args = ("status", "-Distribution", typed, "-TaskName", name)
            r = run_script(*args, path_first=fake_wsl)
            assert r.returncode == 0, (r.stdout, r.stderr)

        # 두 번째 등록은 붙잡고 있는 프로세스를 건드리지 않는다(돌던 작업이 죽지 않는다)
        r = do("register")
        assert r.returncode == 0 and "updated" in r.stdout, (r.stdout, r.stderr)
        assert holders(fake_wsl) == first

        # 붙잡는 wsl.exe 가 죽으면 바깥 반복문이 5초 뒤 다시 띄운다
        run_ps("-Command", f"Stop-Process -Force -Id {first[0]}")
        second = wait_for_new_holder(fake_wsl, first, 30)

        assert len(second) == 1, second

        # 작업이 통째로 멈추면 1분마다 도는 방아쇠가 다시 띄운다. 스케줄러는 powershell 만 죽이고
        # wsl.exe 는 남긴다. 되살아난 작업은 하나를 더 띄우지 않고 남은 것을 이어받는다
        run_ps("-Command", f"Stop-ScheduledTask -TaskName '{name}'")
        assert task_state(name) != "Running"
        assert holders(fake_wsl) == second
        end = time.monotonic() + 100
        while task_state(name) != "Running" and time.monotonic() < end:
            time.sleep(1)
        assert task_state(name) == "Running"
        time.sleep(8)  # 하나 더 띄울 거라면 이미 띄웠을 시간
        assert holders(fake_wsl) == second
        # 이어받은 것이 죽으면 새로 띄운다
        run_ps("-Command", f"Stop-Process -Force -Id {second[0]}")
        assert len(wait_for_new_holder(fake_wsl, second, 30)) == 1

        # 사람이 친 같은 꼴의 명령은 이 작업의 것이 아니다. 멈춘 작업도 지운다
        by_hand = subprocess.Popen(
            [fake_wsl / "wsl.exe", "--distribution", "Fake-1.0", "--exec", "sleep", "infinity"],
            stdin=subprocess.DEVNULL,
        )
        run_ps("-Command", f"Stop-ScheduledTask -TaskName '{name}'")
        r = do("unregister")
        assert r.returncode == 0, (r.stdout, r.stderr)
        assert name not in task_names() and holders(fake_wsl) == [by_hand.pid]
        assert by_hand.poll() is None
        r = do("unregister")
        assert r.returncode == 0 and "nothing to remove" in r.stdout, (r.stdout, r.stderr)
    finally:
        clean_up(name, fake_wsl)


@needs_windows
@pytest.mark.skipif(
    os.environ.get("RCM_TEST_TASK_SCHEDULER") != "1",
    reason="registers a temporary scheduled task; set RCM_TEST_TASK_SCHEDULER=1",
)
def test_wh4_a_task_somebody_else_made_is_left_alone(fake_wsl: Path):
    name = f"rcm-TEMPORARY-{uuid.uuid4().hex[:8]}"
    run_ps(
        "-Command",
        f"Register-ScheduledTask '{name}' -Action (New-ScheduledTaskAction -Execute cmd.exe "
        "-Argument '/c exit 0')",
    )
    try:
        assert name in task_names()
        for action in ("register", "unregister"):
            args = (action, "-Distribution", "Fake-1.0", "-TaskName", name)
            r = run_script(*args, path_first=fake_wsl)
            assert r.returncode == 1, (r.stdout, r.stderr)
            assert "was not made by this script" in one_error_line(r)
        assert name in task_names()
    finally:
        run_ps("-Command", f"Unregister-ScheduledTask '{name}' -Confirm:$false")
        assert name not in task_names()


# ── WH5 문서 ─────────────────────────────────────────────────────────────────


def flat(text: str) -> str:
    return re.sub(r"\s+", " ", text)


def windows_section(path: Path) -> str:
    """`### Windows (WSL)` 부터 다음 제목 직전까지(`####` 는 안에 든다)."""
    m = re.search(
        r"^### Windows \(WSL\)[ \t]*$(.*?)(?=^#{1,3} )", path.read_text("utf-8"), re.M | re.S
    )
    assert m, f"{path.name}: no '### Windows (WSL)'"
    return m.group(1)


WORKER_MUST = [
    ("a worker heading", r"#### [^#]*(worker|워커)"),
    ("Ubuntu 24.04", r"wsl --install -d Ubuntu-24\.04"),
    ("systemd", r"\[boot\] systemd=true"),
    ("pipx", r"pipx install git\+https://github\.com/monocsp/remote_ci_monitor"),
    (
        "pairing with --server",
        r"rcm setup --role worker --pair --server http://192\.0\.2\.10:8787",
    ),
    ("no multicast", r"multicast|멀티캐스트"),
    ("linger", r"sudo loginctl enable-linger \$USER"),
    ("the script", r"\.\./examples/windows/rcm-wsl-worker\.ps1"),
    ("register", r"rcm-wsl-worker\.ps1 register -Distribution Ubuntu-24\.04"),
    ("status", r"rcm-wsl-worker\.ps1 status -Distribution Ubuntu-24\.04"),
    ("unregister", r"rcm-wsl-worker\.ps1 unregister -Distribution Ubuntu-24\.04"),
    ("worker check", r"rcm worker --check"),
    ("the unit", r"systemctl --user status rcm-worker"),
    ("sleep stops it", r"[Ss]leep|절전"),
    ("sign-out stops it", r"[Ss]ign(ing)? out|로그아웃"),
    ("wsl --shutdown stops it", r"wsl --shutdown"),
    ("no administrator rights", r"administrator|관리자 권한"),
    ("services do not hold WSL", r"do(es)? not keep|살려 두지 않"),
    ("what is not verified", r"[Nn]ot verified|확인하지 못했다"),
]


@pytest.mark.parametrize("path", GUIDES)
@pytest.mark.parametrize(("what", "pattern"), WORKER_MUST, ids=[w for w, _ in WORKER_MUST])
def test_wh5_usage_windows_section_covers_a_worker(path: Path, what: str, pattern: str):
    worker = windows_section(path).partition("\n#### ")
    assert worker[1], f"{path.name}: no worker part in Windows (WSL)"
    text = flat("#### " + worker[2])
    assert re.search(pattern, text), f"{path.name} lacks {what}: /{pattern}/"


def test_wh5_both_guides_show_the_same_commands():
    def blocks(path: Path) -> list[str]:
        found = re.findall(r"```(?:sh|powershell|ini)\n(.*?)```", windows_section(path), re.S)
        return [re.sub(r"<[^>]*>|\s+#.*", "", b) for b in found]

    en, ko = blocks(USAGE), blocks(USAGE_KO)
    assert any("rcm-wsl-worker.ps1" in b for b in en)
    assert [b.split() for b in en] == [b.split() for b in ko]


def test_wh5_changelog_and_operating_name_the_script():
    changelog = (ROOT / "CHANGELOG.md").read_text("utf-8")
    assert "examples/windows/rcm-wsl-worker.ps1" in changelog
    operating = (ROOT / "docs" / "operating.md").read_text("utf-8")
    assert "usage.md#windows-wsl" in operating


# ── WH6 줄 끝 ────────────────────────────────────────────────────────────────


def test_wh6_gitattributes_keeps_shell_scripts_lf():
    path = ROOT / ".gitattributes"
    assert path.is_file(), "missing .gitattributes"
    assert "*.sh text eol=lf" in path.read_text("utf-8").splitlines()
