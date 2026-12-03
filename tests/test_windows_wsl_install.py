"""새 Windows 11 컴퓨터를 한 번의 실행으로 WSL 워커로 만드는 설치 스크립트.

`examples/windows/install-rcm-worker.ps1`(Windows 쪽 순서) · `rcm-wsl-setup.sh`(배포판 안의 일) ·
`install-rcm-worker.cmd`(두 번 누르는 파일) · `rcm-wsl-worker.ps1 -AtStartup`(로그인 전에 뜨는
작업).

- WI1 파일의 꼴과 하지 않는 일 — PowerShell 이 없는 CI 에서도 글로 읽어 잠근다.
- WI2 코디네이터 찾기 — 진짜 mDNS 응답 바이트를 루프백의 가짜 응답기로 보낸다.
- WI3 순서와 판단 — 스크립트의 함수를 읽어 바깥과 닿는 함수만 가짜로 바꾼다(UAC · 재시작 ·
  레지스트리를 정말 건드리지 않는다).
- WI4 Windows 에서 통째로 — 가짜 wsl.exe 와 가짜 코디네이터로 처음부터 요약까지.
- WI5 배포판 안의 스크립트 — 임시 HOME 과 가짜 도구(POSIX 에서만).
- WI6 로그인 전에 뜨는 작업 — 관리자가 아니면 아무것도 바꾸지 않는다.
- WI7 문서.
"""

from __future__ import annotations

import http.server
import json
import os
import re
import shutil
import socket
import stat
import subprocess
import sys
import threading
import time
import tomllib
import uuid
from collections.abc import Iterator
from pathlib import Path

import pytest

from remote_ci_monitor.core import mdns
from remote_ci_monitor.core import pairing as cp
from test_windows_wsl_holder import (
    BOM,
    USAGE,
    USAGE_KO,
    flat,
    needs_powershell,
    needs_windows,
    run_ps,
    windows_section,
)

ROOT = Path(__file__).resolve().parents[1]
FOLDER = ROOT / "examples" / "windows"
INSTALL = FOLDER / "install-rcm-worker.ps1"
LAUNCH = FOLDER / "install-rcm-worker.cmd"
HOLDER = FOLDER / "rcm-wsl-worker.ps1"
LINUX = FOLDER / "rcm-wsl-setup.sh"
needs_posix = pytest.mark.skipif(sys.platform == "win32", reason="runs the Linux script")
GUIDES = [pytest.param(USAGE, id="en"), pytest.param(USAGE_KO, id="ko")]


def read(path: Path) -> str:
    assert path.is_file(), f"missing {path.relative_to(ROOT)}"
    return path.read_text(encoding="utf-8-sig")


def ps_code(path: Path) -> str:
    text = re.sub(r"<#.*?#>", "", read(path), flags=re.S)
    return re.sub(r"(?m)^\s*#.*$|  # .*$", "", text)


def sh_code() -> str:
    return re.sub(r"(?m)^\s*#.*$|  # .*$", "", read(LINUX))


# ── WI1 꼴과 하지 않는 일 ─────────────────────────────────────────────────────


@pytest.mark.parametrize("path", [INSTALL, HOLDER], ids=lambda p: p.name)
def test_wi1_powershell_files_have_a_bom_and_print_english(path: Path):
    assert path.read_bytes().startswith(BOM)
    assert re.search(r"(?m)^\s*#.*[가-힣]", read(path)), "comments are Korean in this repository"
    assert ps_code(path).isascii()


def test_wi1_shell_script_is_lf_ascii_outside_comments_and_parses_before_it_runs():
    raw = LINUX.read_bytes()
    assert raw.startswith(b"#!/usr/bin/env bash\n") and b"\r" not in raw
    assert sh_code().isascii()
    # `bash -s` 는 표준 입력에서 읽는다. 마지막 줄까지 다 읽은 뒤에 시작하고, 안에서 부르는 명령이
    # 남은 스크립트를 먹지 못하게 입력을 막는다
    assert raw.decode().rstrip().endswith('main "$@" </dev/null; exit $?')


def test_wi1_double_click_file_is_plain():
    raw = LAUNCH.read_bytes()
    assert raw.isascii()
    text = raw.decode()
    # GitHub 의 raw 주소는 LF 로 준다. 그러면 cmd 의 라벨과 여러 줄 괄호가 깨질 수 있다
    assert not re.search(r"(?m)^\s*:[A-Za-z]|goto|\($", text)
    assert "-ExecutionPolicy Bypass" in text and "install-rcm-worker.ps1" in text
    assert "pause" in text
    assert "*.cmd text eol=crlf" in (ROOT / ".gitattributes").read_text("utf-8").splitlines()


@needs_powershell
def test_wi1_real_powershell_parses_the_installer():
    quoted = str(INSTALL).replace("'", "''")
    r = run_ps(
        "-Command",
        "$e = $null; $t = $null; $null = [Management.Automation.Language.Parser]::ParseFile("
        f"'{quoted}', [ref]$t, [ref]$e); foreach ($x in $e) {{ $x.ToString() }}; "
        "'errors=' + @($e).Count",
    )
    assert r.stdout.split()[-1:] == ["errors=0"], (r.stdout, r.stderr)


@needs_posix
def test_wi1_bash_parses_the_linux_script():
    r = subprocess.run(["bash", "-n", str(LINUX)], capture_output=True, text=True)
    assert r.returncode == 0, r.stderr


NEVER = [
    ("stops or deletes a distribution", r"--shutdown|--unregister|--set-default\b|--set-version"),
    ("a password", r"-Password\b|Get-Credential|ConvertTo-SecureString|LogonType Password"),
    ("a token", r"RCM_WORKER_TOKEN|RCM_TOKEN|pair_secret"),
    ("a transcript, which would keep the code", r"Start-Transcript"),
    ("PowerShell 7 syntax", r"&&|\|\||\?\?|\?\."),
]


@pytest.mark.parametrize(("what", "pattern"), NEVER, ids=[w for w, _ in NEVER])
def test_wi1_installer_never(what: str, pattern: str):
    # 안내 문장을 찍는 줄은 실행이 아니다
    lines = [
        ln
        for ln in ps_code(INSTALL).splitlines()
        if not re.match(r"\s*(Write-\w+|Stop-Install)\b", ln) and not re.match(r"\s*[('\"]", ln)
    ]
    assert len(lines) > 100
    assert not re.search(pattern, "\n".join(lines)), f"installer has {what}"


def test_wi1_only_a_distribution_this_run_made_is_terminated():
    """남이 쓰던 배포판을 끄는 길이 없다 — 끄는 줄은 새 배포판을 다루는 함수 안에만 있다."""
    code = ps_code(INSTALL)
    assert code.count('Invoke-Wsl "--terminate') == 1
    body = code[code.index("function Initialize-NewDistribution") :]
    assert 'Invoke-Wsl "--terminate' in body[: body.index("\nfunction ", 1)]


def test_wi1_downloads_are_pinned_and_match_the_repository():
    """Rust 는 레포의 핀과 같고, 받는 파일마다 sha256 이나 서명 키의 지문이 있다."""
    code = sh_code()
    pin = tomllib.loads((ROOT / "rust" / "rust-toolchain.toml").read_text("utf-8"))
    assert f"RUST_TOOLCHAIN={pin['toolchain']['channel']}\n" in code
    assert len(re.findall(r"(?m)^\w+_SHA256=[0-9a-f]{64}$", code)) == 3
    assert re.search(r"(?m)^NODE_VERSION=22\.", code)
    assert "EB4C1BFD4F042F6DDDCCEC917721F63BD38B4796" in code  # Google 의 Linux 패키지 서명 키
    assert "sha256sum -c" in code


# ── PowerShell 함수만 읽어 부르기 ─────────────────────────────────────────────


def with_functions(
    tmp_path: Path, body: str, *, env: dict[str, str] | None = None, timeout=90, script=INSTALL
):
    """스크립트의 함수를 정의만 하고(본문은 돌리지 않는다) `body` 를 돌린다."""
    driver = tmp_path / "driver.ps1"
    quoted = str(script).replace("'", "''")
    driver.write_text(
        "$ErrorActionPreference = 'Stop'\n$e = $null; $t = $null\n"
        "$ast = [Management.Automation.Language.Parser]::ParseFile("
        f"'{quoted}', [ref]$t, [ref]$e)\n"
        "foreach ($f in $ast.FindAll({ param($x) "
        "$x -is [Management.Automation.Language.FunctionDefinitionAst] }, $false)) "
        "{ . ([scriptblock]::Create($f.Extent.Text)) }\n" + body + "\n",
        encoding="utf-8-sig",
    )
    old = dict(os.environ)
    os.environ.update(env or {})
    try:
        bypass = ["-ExecutionPolicy", "Bypass"] if sys.platform == "win32" else []
        return run_ps(*bypass, "-File", str(driver), timeout=timeout)
    finally:
        os.environ.clear()
        os.environ.update(old)


# ── WI2 코디네이터 찾기 ───────────────────────────────────────────────────────


class Responder:
    """루프백에서 같은 답들을 돌려주는 가짜 mDNS 응답기."""

    def __init__(self, packets: list[bytes]):
        self.packets = packets
        self.questions: list[mdns.Question] = []
        self.sock = socket.socket(socket.AF_INET, socket.SOCK_DGRAM)
        self.sock.bind(("127.0.0.1", 0))
        self.sock.settimeout(0.2)
        self.port = self.sock.getsockname()[1]
        self.stop = False
        self.thread = threading.Thread(target=self.run, daemon=True)
        self.thread.start()

    def run(self) -> None:
        while not self.stop:
            try:
                data, addr = self.sock.recvfrom(2048)
            except (TimeoutError, ConnectionResetError):
                continue
            self.questions += mdns.decode(data)[0]
            for p in self.packets:
                self.sock.sendto(p, addr)

    def close(self) -> None:
        self.stop = True
        self.thread.join()
        self.sock.close()


def answer(name: str, ip: str, port: int = 8787, version: str = "0.15.1", **kw) -> bytes:
    txt = {"v": version, "name": name, "lanes": "2"}
    return mdns.encode_response(mdns.instance_name(name), f"{name}.local.", port, [ip], txt, **kw)


def find(tmp_path: Path, packets: list[bytes]) -> tuple[list[dict], Responder]:
    r = Responder(packets)
    try:
        out = with_functions(
            tmp_path,
            f"$found = @(Find-Coordinator -Group '127.0.0.1' -Port {r.port} "
            "-From @('127.0.0.1') -Seconds 2)\nConvertTo-Json -Compress -InputObject $found",
        )
    finally:
        r.close()
    assert out.returncode == 0, (out.stdout, out.stderr)
    return json.loads(out.stdout), r


@needs_powershell
def test_wi2_reads_the_servers_own_answer_bytes(tmp_path: Path):
    found, r = find(
        tmp_path, [answer("macmini", "192.0.2.10"), answer("linux", "192.0.2.11", 9999)]
    )
    assert sorted((f["Name"], f["Url"], f["Version"]) for f in found) == [
        ("linux", "http://192.0.2.11:9999", "0.15.1"),
        ("macmini", "http://192.0.2.10:8787", "0.15.1"),
    ]
    assert r.questions and {(q.name, q.qtype) for q in r.questions} == {(mdns.SERVICE, 12)}


@needs_powershell
def test_wi2_ignores_goodbyes_knocks_and_broken_packets(tmp_path: Path):
    good = answer("macmini", "192.0.2.10")
    loop = good[:12] + b"\xc0\x0c" + good[14:]  # 자기를 가리키는 압축 포인터
    knock = mdns.encode_knock_response("build-02", {"v": "1", "id": "a" * 32, "name": "build-02"})
    packets = [answer("gone", "192.0.2.12", ttl_ptr=0), loop, good[:60], b"\x00", knock, good]
    found, _ = find(tmp_path, packets)
    assert [f["Name"] for f in found] == ["macmini"]


CHOOSE = """
$script:asked = 0
function Find-Coordinator {{ {found} }}
function Test-CanAsk {{ ${can} }}
function Read-Answer([string]$Text) {{ $script:asked++; '{reply}' }}
function Write-Info([string]$Text) {{ [Console]::Out.WriteLine($Text) }}
function Stop-Install([string]$Text) {{ [Console]::Out.WriteLine("STOP $Text"); exit 1 }}
'server=' + (Select-Coordinator '{given}')
"asked=$script:asked"
"""
ONE = "[pscustomobject]@{Name='a'; Url='http://192.0.2.10:8787'; Version='0.15.1'}"
TWO = ONE + "; [pscustomobject]@{Name='b'; Url='http://192.0.2.11:8787'; Version='0.15.1'}"


@needs_powershell
@pytest.mark.parametrize(
    ("given", "found", "can", "reply", "want"),
    [
        ("http://192.0.2.9:8787/", TWO, "true", "", "server=http://192.0.2.9:8787 asked=0"),
        ("192.0.2.9:8787", TWO, "true", "", "server=http://192.0.2.9:8787 asked=0"),
        ("", ONE, "true", "", "server=http://192.0.2.10:8787 asked=0"),
        ("", TWO, "true", "2", "server=http://192.0.2.11:8787 asked=1"),
        ("", "", "true", "http://192.0.2.5:8787", "server=http://192.0.2.5:8787 asked=1"),
        ("", "", "false", "", "STOP .*-Server"),
        ("", TWO, "false", "", "STOP .*-Server"),
        ("http://x;reboot", ONE, "true", "", "STOP .*address"),
        ("http://user:pw@192.0.2.9:8787", ONE, "true", "", "STOP .*address"),
    ],
)
def test_wi2_server_parameter_then_one_answer_then_a_question(
    tmp_path: Path, given, found, can, reply, want
):
    r = with_functions(tmp_path, CHOOSE.format(given=given, found=found, can=can, reply=reply))
    assert re.search(want, " ".join(r.stdout.split())), (r.stdout, r.stderr)


VERSION = """
function Stop-Install([string]$Text) {{ [Console]::Out.WriteLine("STOP $Text"); exit 1 }}
function Invoke-RestMethod {{ [pscustomobject]@{{ version = {version} }} }}
$clock = [Diagnostics.Stopwatch]::StartNew()
try {{ [Console]::Out.WriteLine("got " + (Get-CoordinatorVersion 'http://192.0.2.10:8787')) }}
finally {{ [Console]::Out.WriteLine("ms=" + $clock.ElapsedMilliseconds) }}
"""


@needs_powershell
@pytest.mark.parametrize(
    ("version", "want"),
    [
        ("'0.15.1'", "got 0.15.1 "),
        ("'0.16.0rc1'", "got 0.16.0rc1 "),
        ("'0.16.0.dev3+g1a2b3c4'", r"got 0.16.0.dev3\+g1a2b3c4 "),
        ("'0.14.9'", "STOP .*0.15.0"),
        ("'0.15'", "STOP .*does not answer like"),
        ("'0.15.1-'", "STOP .*does not answer like"),
        ("'0.15.1' + [char]10 + 'x'", "STOP .*does not answer like"),
        ("'99999999999.0.0'", "STOP .*does not answer like"),
        ("'0.15.1' + ('a' * 5000) + '!'", "STOP .*does not answer like"),
        ("'0.15.1' + ('a' * 40) + '!'", "STOP .*does not answer like"),
    ],
)
def test_wi2_a_hostile_version_is_refused_at_once(tmp_path: Path, version: str, want: str):
    """답하는 쪽은 아직 믿을 수 없는 서버다. 긴 글로 정규식을 붙잡아 둘 수 없어야 한다."""
    r = with_functions(tmp_path, VERSION.format(version=version), timeout=30)
    text = flat(r.stdout) + " "
    assert re.search(want, text), (r.stdout, r.stderr)
    assert int(re.search(r"ms=(\d+)", text)[1]) < 2000, text


# ── WI3 순서와 판단 ───────────────────────────────────────────────────────────

#: 바깥과 닿는 함수를 모두 가짜로 바꾼다. 부른 순서를 찍는다
FLOW = """
$script:Settings = @{{ Server = 'http://192.0.2.10:8787'; Distribution = 'Ubuntu-24.04'
  LinuxChecks = $false; Pool = ''; SignInOnly = ${signin}; NewDistribution = $false
  StartupTask = ${startup}; RestartFor = '{restart_for}' }}
$script:Distribution = 'Ubuntu-24.04'
$script:wsl = '{wsl}'
function Say($t) {{ [Console]::Out.WriteLine("CALL $t") }}
function Write-Step([string]$Text) {{ }}
function Write-Info([string]$Text) {{ [Console]::Out.WriteLine($Text) }}
function Assert-Windows {{ }}
function Save-Settings {{ }}
function Get-BootTime {{ 'boot-2' }}
function Get-WslState {{ $script:wsl }}
function Get-Distribution {{ @({distros}) }}
function Invoke-Elevated([string[]]$Steps) {{
  Say "elevated $($Steps -join ',')"; $script:wsl = '{after}'; {code} }}
function Register-Resume {{ Say 'resume at sign-in' }}
function Test-CanAsk {{ $true }}
function Read-Answer([string]$Text) {{ Say 'asked'; '{reply}' }}
function Restart-ThisComputer {{ Say 'restart' }}
function Stop-Install([string]$Text) {{ Say "STOP $Text"; exit 1 }}
Initialize-Wsl
Say "ready startup=$($script:Settings.StartupTask)"
"""


def flow(tmp_path: Path, **kw) -> tuple[int, list[str], str]:
    base = {
        "signin": "false", "startup": "false", "restart_for": "", "wsl": "ready",
        "distros": "", "after": "ready", "code": "0", "reply": "n",
    }  # fmt: skip
    r = with_functions(tmp_path, FLOW.format(**{**base, **kw}))
    calls = [ln[5:] for ln in r.stdout.splitlines() if ln.startswith("CALL ")]
    return r.returncode, calls, r.stdout + r.stderr


@needs_powershell
def test_wi3_a_fresh_computer_elevates_once_and_never_restarts_without_a_yes(tmp_path: Path):
    code, calls, out = flow(tmp_path, wsl="missing", after="restart")
    assert calls == ["elevated wsl,startup", "resume at sign-in", "asked"], out
    assert code == 3 and "restart" in out.lower()

    code, calls, out = flow(tmp_path, wsl="missing", after="restart", reply="y")
    assert calls[-1] == "restart", out


@needs_powershell
def test_wi3_wsl_already_there_elevates_only_for_the_startup_task(tmp_path: Path):
    assert flow(tmp_path)[1] == ["elevated startup", "ready startup=True"]
    # 두 번째 실행과 -SignInOnly 는 UAC 를 띄우지 않는다
    assert flow(tmp_path, startup="true")[1] == ["ready startup=True"]
    assert flow(tmp_path, signin="true")[1] == ["ready startup=False"]


@needs_powershell
def test_wi3_a_refused_prompt_is_fatal_only_when_wsl_is_missing(tmp_path: Path):
    _, calls, out = flow(tmp_path, code="-1")
    assert calls == ["elevated startup", "ready startup=False"], out
    code, calls, out = flow(tmp_path, wsl="missing", after="missing", code="-1")
    assert code == 1 and calls[-1].startswith("STOP "), out


@needs_powershell
def test_wi3_a_restart_that_changed_nothing_is_not_asked_for_again(tmp_path: Path):
    """재시작을 한 번 했는데도 가상화가 안 켜졌으면 끝없이 재시작시키지 않는다."""
    code, calls, out = flow(tmp_path, wsl="restart", startup="true", restart_for="boot-1")
    assert code == 1 and calls[-1].startswith("STOP ") and "asked" not in calls, out
    # 아직 재시작하지 않았으면 다시 알린다
    code, calls, _ = flow(tmp_path, wsl="restart", startup="true", restart_for="boot-2")
    assert code == 3 and calls == ["resume at sign-in", "asked"]


@needs_powershell
def test_wi3_an_old_wsl_with_distributions_is_not_updated_under_them(tmp_path: Path):
    code, calls, out = flow(tmp_path, wsl="old", distros="'Debian'")
    assert code == 1 and "wsl --update" in calls[-1] and "Debian" in calls[-1], out
    assert not any(c.startswith("elevated") for c in calls)


@needs_powershell
def test_wi3_the_pairing_screen_keeps_code_and_token_apart(tmp_path: Path):
    r = with_functions(
        tmp_path,
        "function Write-Color([string]$Text, [string]$Color) { [Console]::Out.WriteLine($Text) }\n"
        "$a = 'http://192.0.2.10:8787', 'ABCDE-FGHJK', 'build-01', '3f9a1c', 'linux'\n"
        "Show-Pairing @a $false\n'SECOND'\nShow-Pairing @a $true",
    )
    assert r.returncode == 0, (r.stdout, r.stderr)
    text, _, again = flat(r.stdout).partition("SECOND")
    assert "http://192.0.2.10:8787/#/nearby" in text
    assert "rcm token add <name> --admin" in text
    assert "A B C D E - F G H J K" in text and "3f9a1c" in text and "build-01" in text
    assert re.search(r"code is NOT a token", text)
    # 토큰(2)이 먼저, 코드(4)가 나중이다. 코드는 화면에 한 번만 나온다
    assert text.index("ADMIN TOKEN") < text.index("PAIRING CODE")
    assert text.count("A B C D E") == 1 and "ABCDE-FGHJK" not in text
    # 풀 칸은 default 로 채워져 있고 토큰은 그 풀에 묶인다. 그대로 두면 남의 잡이 온다
    assert re.search(r"holds \"default\"\. Clear it and type: linux ", text)
    # 화면의 글자 그대로(i18n 의 영어). 다시 짝지을 때만 시킨다
    label = "Replace the token with this name"
    assert f'"{label}"' in (ROOT / "src/remote_ci_monitor/web/i18n.js").read_text("utf-8")
    assert label not in text and re.search(rf"[Tt]ick \"{label}\"", again)


ELEVATED = """
$script:Distribution = 'F'; $script:ElevatedUser = 'S-1-5-21-1'
function Say($t) {{ [Console]::Out.WriteLine("CALL $t") }}
function Write-Step([string]$Text) {{ }}
function Read-Answer([string]$Text) {{ Say 'paused' }}
function Invoke-WslHere([string]$Arguments) {{ Say "wsl $Arguments"; {wsl} }}
function Invoke-Wsl([string]$Arguments) {{ @{{ Code = {version}; Lines = @() }} }}
function Invoke-Holder([string]$Arguments) {{ Say "holder $Arguments"; {holder} }}
Invoke-ElevatedStep @({steps})
"""
REGISTER = "holder register -AtStartup -UserSid S-1-5-21-1"
UNREGISTER = "holder unregister -AtStartup -UserSid S-1-5-21-1"
INSTALL_WSL = "wsl --install --no-distribution"


@needs_powershell
@pytest.mark.parametrize(
    ("steps", "wsl", "version", "holder", "code", "want"),
    [
        ("'wsl','startup'", "0", "0", "0", 0, [INSTALL_WSL, REGISTER]),
        # 옛 WSL 만 있는 Windows 는 새 패키지까지 받는다
        ("'wsl'", "0", "1", "0", 0, [INSTALL_WSL, "wsl --update"]),
        # WSL 이 안 깔리면 작업을 등록하지 않는다
        ("'wsl','startup'", "5", "0", "0", 10, [INSTALL_WSL, "paused"]),
        # 안 되는 시작 작업을 남기지 않는다
        ("'startup'", "0", "0", "1", 11, [REGISTER, UNREGISTER, "paused"]),
        ("'unstartup'", "0", "0", "0", 0, [UNREGISTER]),
        ("'unstartup'", "0", "0", "1", 11, [UNREGISTER, "paused"]),
    ],
)
def test_wi3_the_elevated_run_says_what_failed_with_its_exit_code(
    tmp_path: Path, steps, wsl, version, holder, code, want
):
    body = ELEVATED.format(steps=steps, wsl=wsl, version=version, holder=holder)
    r = with_functions(tmp_path, body)
    assert [ln[5:] for ln in r.stdout.splitlines() if ln.startswith("CALL ")] == want, r.stderr
    assert r.returncode == code


def test_wi3_the_elevated_run_takes_its_programs_from_the_system_folder():
    """PATH 는 사용자가 바꿀 수 있다. 그 PATH 의 wsl.exe 를 관리자 권한으로 돌리지 않는다."""
    code = ps_code(INSTALL)
    start = code[code.index("if ($ElevatedSteps) {") :]
    assert re.search(r"\$Wsl = Get-SystemProgram 'wsl\.exe'", start[: start.index("Copy-Files")])
    assert not re.search(r"Start-Process powershell\.exe", code)
    assert re.search(r"if \(\$AtStartup\) \{\s*\$Wsl = .*\\System32\\wsl\.exe", ps_code(HOLDER))


REMOVE = """
$script:Distribution = 'F'; $script:HomeFolder = 'H'
$script:Settings = @{{ StartupTask = ${startup} }}
function Say($t) {{ [Console]::Out.WriteLine("CALL $t") }}
function Write-Step([string]$Text) {{ }}
function Write-Info([string]$Text) {{ [Console]::Out.WriteLine($Text) }}
function Stop-Install([string]$Text) {{ Say "STOP $Text"; exit 1 }}
function Test-CanAsk {{ ${can} }}
function Read-Answer([string]$Text) {{ Say 'asked'; '{reply}' }}
function Unregister-Resume {{ Say 'no resume' }}
function Save-Settings {{ Say "saved startup=$($script:Settings.StartupTask)" }}
function Get-SettingsPath {{ 'no-such-file' }}
function Get-Distribution {{ @({distros}) }}
function Invoke-LinuxStep([string]$Command, [string]$User = '') {{ Say "linux $Command" }}
function Invoke-Elevated([string[]]$Steps) {{ Say "elevated $($Steps -join ',')"; {code} }}
function Invoke-Holder([string]$Arguments) {{ Say "holder $Arguments"; {holder} }}
Invoke-Uninstall
Say 'end'
"""


@needs_powershell
@pytest.mark.parametrize(
    ("kw", "want"),
    [
        ({}, ["no resume", "linux remove", "holder unregister", "end"]),
        ({"can": "true", "reply": "n"}, ["asked", "end"]),
        ({"distros": "'Debian'"}, ["no resume", "holder unregister", "end"]),
        (
            {"startup": "true"},
            ["no resume", "linux remove", "elevated unstartup", "saved startup=False"]
            + ["holder unregister", "end"],
        ),
        # 권한을 거절하면 작업이 남는다. 다 지웠다고 하지 않고, 다음에 다시 묻게 적어 둔다
        (
            {"startup": "true", "code": "-1"},
            [
                "no resume",
                "linux remove",
                "elevated unstartup",
                "STOP .*starts with Windows is still there",
            ],
        ),
        (
            {"holder": "1"},
            ["no resume", "linux remove", "holder unregister", "STOP .*sign-in task.* still there"],
        ),
    ],
)
def test_wi3_uninstall_removes_both_tasks_or_says_what_is_left(tmp_path: Path, kw, want):
    base = {"startup": "false", "can": "false", "reply": "", "distros": "'F'", "code": "0"}
    r = with_functions(tmp_path, REMOVE.format(**{**base, "holder": "0", **kw}))
    calls = [ln[5:] for ln in r.stdout.splitlines() if ln.startswith("CALL ")]
    assert len(calls) == len(want), (calls, r.stderr)
    for got, pattern in zip(calls, want, strict=True):
        assert re.fullmatch(pattern, got), (calls, pattern)
    if want[-1] == "end" and "linux remove" in want:
        assert "rcm token revoke" in r.stdout and "wsl --unregister F" in r.stdout


STARTUP_ROW = """
$script:HomeFolder = 'H'; $script:Distribution = 'F'
$script:Settings = @{{ StartupTask = ${startup} }}
function Invoke-Holder([string]$Arguments) {{ [Console]::Out.WriteLine("CALL $Arguments"); {code} }}
$row = Get-StartupRow
[Console]::Out.WriteLine("$($row[0]): $($row[1])")
"""


@needs_powershell
def test_wi3_the_last_step_says_what_it_saw_of_the_startup_task(tmp_path: Path):
    """로그인한 사람이 있는 동안 본 것은 로그인하기 전에 되는 증거가 아니다."""

    def row(startup: str, code: str) -> str:
        return flat(with_functions(tmp_path, STARTUP_ROW.format(startup=startup, code=code)).stdout)

    seen = row("true", "0")
    assert "CALL status -AtStartup ok: " in seen
    assert "not observed" in seen and "nobody signed in" in seen
    unseen = row("true", "1")
    assert " note: " in unseen and "registered" in unseen and "unregister -AtStartup" in unseen
    assert "CALL" not in row("false", "0") and "note: " in row("false", "0")
    for path in (INSTALL, HOLDER):
        assert "without a sign-in session" not in ps_code(path)


# ── WI4 통째로(가짜 wsl.exe · 가짜 코디네이터) ────────────────────────────────

#: 인자와 표준 입력의 길이를 적고, `<명령>.txt` 의 글을 답한다. 첫 줄은 종료 코드다
FAKE_WSL = r"""
using System; using System.IO;
static class P { static int Main(string[] a) {
  string dir = AppDomain.CurrentDomain.BaseDirectory;
  string line = string.Join(" ", a);
  string key = null;
  int at = Array.IndexOf(a, "-s");
  if (at > 0) { key = a[at + 2]; Console.In.ReadToEnd(); }
  else if (line == "--version") key = "version";
  else if (line == "--list --quiet") key = "list";
  else if (line.StartsWith("--install ")) {
    key = "install";
    if (!File.Exists(Path.Combine(dir, "broken.txt")))
      File.WriteAllText(Path.Combine(dir, "list.txt"), "0\nFake-1.0\n"); }
  else if (line.StartsWith("--terminate ")) {
    key = "terminate"; File.Copy(Path.Combine(dir, "state2.txt"), Path.Combine(dir, "state.txt"),
      true); }
  File.AppendAllText(Path.Combine(dir, "calls.log"), line + "\n");
  // knock2.txt 가 있으면 첫 번째 연결의 답이고, 한 번 쓰고 나면 knock.txt 로 간다
  string once = Path.Combine(dir, "knock2.txt");
  if (key == "knock" && File.Exists(once)) {
    File.Copy(once, Path.Combine(dir, "now.txt"), true); File.Delete(once); key = "now"; }
  else if (key == "knock") File.Copy(Path.Combine(dir, "state3.txt"),
    Path.Combine(dir, "state.txt"), true);
  if (key == null) { Console.Error.WriteLine("unexpected: " + line); return 64; }
  string file = Path.Combine(dir, key + ".txt");
  string[] answer = File.Exists(file) ? File.ReadAllLines(file) : new string[] { "0" };
  var utf8 = new StreamWriter(Console.OpenStandardOutput(), new System.Text.UTF8Encoding(false));
  for (int i = 1; i < answer.Length; i++) utf8.WriteLine(answer[i]);
  utf8.Flush();
  // hang.txt 가 있으면 연결을 끝없이 기다린다
  if (key == "knock" && File.Exists(Path.Combine(dir, "hang.txt")))
    System.Threading.Thread.Sleep(System.Threading.Timeout.Infinite);
  return int.Parse(answer[0]); } }
"""
FAKE_HOLDER = """param([string]$Action, [string]$Distribution, [switch]$AtStartup)
Add-Content -Path "$PSScriptRoot\\holder.log" -Value "$Action $Distribution $AtStartup"
[Console]::Out.WriteLine("holder says $Action")
exit 0
"""
STATE = """0
rcm-wsl::uid=1000
rcm-wsl::user=me
rcm-wsl::systemd=running
rcm-wsl::paired={paired}
rcm-wsl::pool={pool}
rcm-wsl::rcm={rcm}
rcm-wsl::knock=
"""
KNOCK = """0
rcm-wsl::pid=77
this machine: build-01 · wsl · rcm 0.15.1 · asks to be a worker
code: ABCDE-FGHJK  — type it on the coordinator's web page (Nearby tab), next to build-01 · 3f9a1c
waiting for a coordinator to connect this machine (Ctrl-C to stop) — asking http://x
paired with http://x as 'build-01' · pool default · 3 presets can come here
next — install and start the service yourself (setup registers nothing):
  sudo loginctl enable-linger $USER
"""
VERIFY = """0
rcm-wsl::ok=service|active, enabled
rcm-wsl::ok=rcm worker --check|exit 0
"""


class Health(http.server.BaseHTTPRequestHandler):
    version_ = "0.15.1"

    def do_GET(self):
        body = json.dumps({"ok": True, "version": self.version_}).encode()
        self.send_response(200 if self.path == "/api/health" else 404)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *a):
        pass


@pytest.fixture
def coordinator():
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Health)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    yield f"http://127.0.0.1:{srv.server_port}"
    srv.shutdown()
    srv.server_close()


@pytest.fixture
def fake(tmp_path: Path) -> Iterator[Path]:
    """가짜 wsl.exe 와 스크립트의 사본이 든 폴더. 붙잡는 작업은 진짜로 등록하지 않는다."""
    d = tmp_path / "fake wsl"
    d.mkdir()
    (d / "wsl.cs").write_text(FAKE_WSL, encoding="utf-8")
    r = run_ps(
        "-Command",
        f"Add-Type -TypeDefinition ([IO.File]::ReadAllText('{d / 'wsl.cs'}')) "
        f"-OutputAssembly '{d / 'wsl.exe'}' -OutputType ConsoleApplication",
    )
    assert (d / "wsl.exe").is_file(), (r.stdout, r.stderr)
    for name, text in {
        "version": "0\nWSL 3.0\n",
        "list": "0\nFake-1.0\n",
        "state": STATE.format(paired="no", pool="", rcm="0.14.0"),
        "state3": STATE.format(paired="yes", pool="linux", rcm="0.15.1"),
        "state2": STATE.format(paired="no", pool="", rcm=""),
        "knock": KNOCK,
        "verify": VERIFY,
    }.items():
        (d / f"{name}.txt").write_text(text, encoding="utf-8")
    src = tmp_path / "from"
    src.mkdir()
    shutil.copy(INSTALL, src)
    shutil.copy(LINUX, src)
    (src / HOLDER.name).write_text(FAKE_HOLDER, encoding="utf-8-sig")
    # 배포판이 등록되는 자리도 이 시험의 것으로 바꾼다. 진짜 WSL 의 등록은 읽지도 쓰지도 않는다
    key = f"HKCU:\\Software\\rcm-TEMPORARY-{uuid.uuid4().hex[:8]}"
    text = (src / INSTALL.name).read_text("utf-8-sig")
    real = r"HKCU:\Software\Microsoft\Windows\CurrentVersion\Lxss"
    assert text.count(real) == 1
    (src / INSTALL.name).write_text(text.replace(real, key), encoding="utf-8-sig")
    (d / "lxss.key").write_text(key)
    yield d
    run_ps("-Command", f"if (Test-Path '{key}') {{ Remove-Item -Recurse '{key}' }}")


def install(fake: Path, server: str, *args: str) -> tuple[subprocess.CompletedProcess, list[str]]:
    home = fake.parent / "home"
    old = os.environ.get("LOCALAPPDATA")
    os.environ["LOCALAPPDATA"] = str(home)
    try:
        r = run_ps(
            "-ExecutionPolicy", "Bypass", "-File", str(fake.parent / "from" / INSTALL.name),
            "-Distribution", "Fake-1.0", *(["-Server", server] if server else []), *args,
            path_first=fake,
        )  # fmt: skip
    finally:
        if old is not None:
            os.environ["LOCALAPPDATA"] = old
    log = fake / "calls.log"
    calls = log.read_text("utf-8").splitlines() if log.is_file() else []
    log.unlink(missing_ok=True)
    return r, calls


def commands(calls: list[str]) -> list[str]:
    """배포판 안에서 돌린 것만: `root: packages` 처럼."""
    out = []
    for c in calls:
        m = re.search(r"(?:--user (\S+) )?--cd \S+ --exec bash -s -- (.*)$", c)
        if m:
            out.append((f"{m[1]}: " if m[1] else "") + m[2])
    return out


@needs_windows
def test_wi4_an_existing_distribution_is_reused_and_never_reset(fake: Path, coordinator: str):
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert not [c for c in calls if re.search(r"--(install|terminate|import|manage|set)", c)]
    assert [c.split()[0 if c[0] != "r" or c[1] != "o" else 1] for c in commands(calls)] == [
        *("state", "packages", "linger", "clock", "rcm", "reach", "knock", "state"),
        *("service", "verify"),
    ]  # fmt: skip
    assert "rcm 0.15.1" in commands(calls)
    assert f"knock {coordinator} linux" in commands(calls)
    assert "A B C D E - F G H J K" in r.stdout and "/#/nearby" in r.stdout
    assert "paired with" in r.stdout
    # setup 이 사람에게 시키는 줄은 이 스크립트가 대신 하므로 보이지 않는다
    assert "install and start the service yourself" not in r.stdout
    holder = (fake.parent / "home" / "rcm-wsl-worker" / "holder.log").read_text("utf-8")
    assert holder.splitlines() == ["register Fake-1.0 False", "status Fake-1.0 False"]


@needs_windows
def test_wi4_running_it_again_does_not_pair_again(fake: Path, coordinator: str):
    (fake / "state.txt").write_text(
        STATE.format(paired="yes", pool="linux", rcm="0.15.0"), encoding="utf-8"
    )
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 0, (r.stdout, r.stderr)
    names = " ".join(commands(calls))
    # 짝지은 워커는 스스로 코디네이터의 판을 따라간다 — 도는 rcm 을 갈아 끼우지 않는다
    assert "knock" not in names and "rcm 0." not in names
    assert "service" in names and "verify" in names


@needs_windows
def test_wi4_a_new_distribution_gets_a_user_and_one_restart_of_its_own(
    fake: Path, coordinator: str
):
    (fake / "list.txt").write_text("0\nDebian\n", encoding="utf-8")
    (fake / "state.txt").write_text(
        STATE.format(paired="no", pool="", rcm="")
        .replace("uid=1000", "uid=0")
        .replace("=me", "=root"),
        encoding="utf-8",
    )
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "--install --distribution Fake-1.0 --no-launch" in calls
    assert [c for c in calls if "--terminate" in c] == ["--terminate Fake-1.0"]
    assert "root: new-user /etc/wsl.conf rcm" in commands(calls)
    assert "root: linger me" in commands(calls)


def registered(fake: Path, *names: str) -> None:
    """WSL 이 배포판을 적어 두는 자리(시험용)에 이름을 적는다."""
    key = (fake / "lxss.key").read_text()
    lines = [f"$null = New-Item -Force '{key}'"]
    for n in names:
        lines.append(f"$k = New-Item '{key}\\{{{uuid.uuid4()}}}'")
        lines.append(f"Set-ItemProperty $k.PSPath DistributionName '{n}'")
    r = run_ps("-Command", "; ".join(lines))
    assert r.returncode == 0, r.stderr


def settings(fake: Path) -> dict:
    path = fake.parent / "home" / "rcm-wsl-worker" / "settings-Fake-1.0.json"
    return json.loads(path.read_text("utf-8")) if path.is_file() else {}


@needs_windows
def test_wi4_could_not_ask_wsl_is_not_the_same_as_no_distribution(fake: Path, coordinator: str):
    """목록을 못 물었는데 「없다」로 읽으면, 쓰던 Ubuntu 를 새것으로 알고 고치고 끈다."""
    registered(fake, "Debian", "Fake-1.0")
    (fake / "list.txt").write_text("1\nsome error in some language\n", encoding="utf-8")
    for _ in range(2):
        r, calls = install(fake, coordinator, "-SignInOnly")
        assert r.returncode == 1, (r.stdout, r.stderr)
        assert re.search(r"could not ask WSL.*Fake-1\.0", flat(r.stdout)), r.stdout
        assert "wsl --install --no-distribution" in flat(r.stdout)  # WSL 만 지워진 때
        assert not [c for c in calls if re.search(r"--(install|terminate)|bash -s", c)], calls
        assert settings(fake) == {}
    # -Uninstall 도 「없으니 할 일이 없다」고 하지 않는다
    r, calls = install(fake, coordinator, "-Uninstall")
    assert r.returncode == 1 and "could not ask WSL" in flat(r.stdout), r.stdout


@needs_windows
@pytest.mark.parametrize("answer", ["0\n", "-1\nno distributions, says some language\n"])
def test_wi4_no_distribution_at_all_is_installed(fake: Path, coordinator: str, answer: str):
    """새 WSL 은 빈 목록을 0 으로, 옛 WSL 은 안내문과 -1 로 답한다. 둘 다 등록된 것이 없다."""
    (fake / "list.txt").write_text(answer, encoding="utf-8")
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "--install --distribution Fake-1.0 --no-launch" in calls


@needs_windows
def test_wi4_a_registered_distribution_that_wsl_does_not_list_is_not_new(
    fake: Path, coordinator: str
):
    """설치 · 변환 · 내보내기 중인 배포판은 `--list` 에 안 나온다."""
    registered(fake, "fake-1.0")
    (fake / "list.txt").write_text("0\nDebian\n", encoding="utf-8")
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 1 and "busy" in r.stdout, (r.stdout, r.stderr)
    assert not [c for c in calls if re.search(r"--(install|terminate)|bash -s", c)], calls
    assert not settings(fake).get("NewDistribution")


@needs_windows
def test_wi4_a_failed_install_leaves_no_claim_on_the_name(fake: Path, coordinator: str):
    """못 깔았으면, 나중에 사람이 손으로 깐 같은 이름의 배포판은 우리 것이 아니다."""
    (fake / "list.txt").write_text("0\nDebian\n", encoding="utf-8")
    (fake / "broken.txt").write_text("", encoding="utf-8")
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 1 and "could not be installed" in flat(r.stdout), (r.stdout, r.stderr)
    assert settings(fake)["NewDistribution"] is False


@needs_windows
def test_wi4_a_pairing_with_another_coordinator_stops_before_anything_changes(
    fake: Path, coordinator: str
):
    paired = STATE.format(paired="yes", pool="linux", rcm="0.15.1")
    theirs = "http://192.0.2.77:8787"
    (fake / "state.txt").write_text(f"{paired}rcm-wsl::server={theirs}\n", encoding="utf-8")
    (fake / "same.txt").write_text("0\nrcm-wsl::same=no\n", encoding="utf-8")
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert commands(calls) == ["state", f"same {coordinator}"]
    text = flat(r.stdout)
    assert theirs in text and coordinator in text
    assert f"-Server {theirs}" in text and "-Uninstall" in text and "worker.toml" in text
    assert settings(fake) == {} and not (fake.parent / "home/rcm-wsl-worker/holder.log").exists()

    # 같은 코디네이터의 다른 주소(호스트 이름 · auto)면 그대로 간다
    (fake / "same.txt").write_text("0\nrcm-wsl::same=yes\n", encoding="utf-8")
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 0 and "service" in names(calls), (r.stdout, r.stderr)
    assert "could not tell" not in r.stdout

    # 알 수 없으면 거절하지 않고 그렇다고 말한다
    (fake / "same.txt").write_text("0\nrcm-wsl::same=unknown\n", encoding="utf-8")
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert re.search(rf"note .*{re.escape(theirs)}.*could not tell", flat(r.stdout)), r.stdout

    # 글자가 같으면 묻지 않는다
    (fake / "state.txt").write_text(
        f"{paired}rcm-wsl::server={coordinator.upper().replace('HTTP', 'http')}/\n",
        encoding="utf-8",
    )
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 0 and "same" not in names(calls), (r.stdout, calls)


@needs_windows
def test_wi4_remembered_answers_are_shown_and_can_be_turned_off(fake: Path, coordinator: str):
    r, _ = install(fake, coordinator, "-SignInOnly", "-LinuxChecks")
    assert r.returncode == 0 and "remembered from" not in r.stdout, (r.stdout, r.stderr)
    # 시작 작업은 이미 있다고 적어 둔다. 이 시험이 실패해도 UAC 창을 띄우지 않는다
    path = fake.parent / "home" / "rcm-wsl-worker" / "settings-Fake-1.0.json"
    path.write_text(json.dumps({**settings(fake), "StartupTask": True}), encoding="utf-8")

    r, _ = install(fake, "")
    said = re.search(r"remembered from the last run: (.*?) To change", flat(r.stdout))
    assert said and said[1] == f"-Server {coordinator} -LinuxChecks -SignInOnly", r.stdout
    assert settings(fake)["SignInOnly"] is True

    # 화면이 알려 준 줄 그대로. 5.1 의 `-File` 은 `-SignInOnly:$false` 를 받지 못한다
    line = re.search(r"-ExecutionPolicy Bypass -Command '(.*?)'", flat(r.stdout))
    assert line and line[1].endswith("-SignInOnly:$false"), r.stdout
    r = run_ps(
        *("-ExecutionPolicy", "Bypass", "-Command", f"{line[1]} -LinuxChecks:$false"),
        path_first=fake,
        more={"LOCALAPPDATA": str(fake.parent / "home")},
    )
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert settings(fake)["SignInOnly"] is False and settings(fake)["LinuxChecks"] is False
    # 남은 것은 주소뿐이다
    assert re.search(r"last run: -Server \S+ To change", flat(r.stdout)), r.stdout


@needs_windows
def test_wi4_uninstall_from_start_to_end(fake: Path, coordinator: str):
    assert install(fake, coordinator, "-SignInOnly")[0].returncode == 0
    assert settings(fake)
    r, calls = install(fake, coordinator, "-Uninstall")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert commands(calls) == ["remove"] and settings(fake) == {}
    assert not [c for c in calls if re.search(r"--(unregister|terminate|shutdown)", c)]
    holder = (fake.parent / "home" / "rcm-wsl-worker" / "holder.log").read_text("utf-8")
    assert holder.splitlines()[-1] == "unregister Fake-1.0 False"

    # 워커가 안 내려가면 작업을 지우지 않고 실패로 끝난다
    (fake / "remove.txt").write_text("1\nthe worker is still running\n", encoding="utf-8")
    r, _ = install(fake, coordinator, "-Uninstall")
    assert r.returncode == 1 and "the worker is still running" in r.stdout
    assert len(holder.splitlines()) == len(
        (fake.parent / "home" / "rcm-wsl-worker" / "holder.log").read_text("utf-8").splitlines()
    )


#: 새 콘솔에서 설치를 띄우고, 연결을 기다리기 시작하면 그 콘솔에 진짜 Ctrl-C 를 보낸다
CTRL_C = """
import ctypes, pathlib, subprocess, sys, time
k = ctypes.windll.kernel32
log, out, *cmd = sys.argv[1:]
k.SetConsoleCtrlHandler(None, False)  # 부모가 Ctrl-C 를 꺼 두었으면 물려받는다
with open(out, "wb") as f:
    p = subprocess.Popen(cmd, stdout=f, stderr=subprocess.STDOUT)
end = time.monotonic() + 60
while time.monotonic() < end and p.poll() is None:
    if pathlib.Path(out).read_bytes().count(b"Ctrl-C stops it"):
        break
    time.sleep(0.2)
time.sleep(1)
k.SetConsoleCtrlHandler(None, True)  # 이 프로세스는 살아남아 결과를 본다
print("sent", k.GenerateConsoleCtrlEvent(0, 0), "alive", p.poll() is None, flush=True)
try:
    print("ended", p.wait(30))
except subprocess.TimeoutExpired:
    p.kill()
    print("still running")
"""


@needs_windows
def test_wi4_ctrl_c_while_waiting_ends_the_waiting_side_in_linux(fake: Path, coordinator: str):
    """wsl.exe 만 죽으면 배포판 안의 `rcm setup --knock` 이 한 시간을 더 기다리고, 다음 실행이
    「이미 기다리는 것이 있다」고 멈춘다."""
    (fake / "hang.txt").write_text("")
    (fake / "knock.txt").write_text("\n".join(KNOCK.split("\n")[:4]) + "\n", encoding="utf-8")
    driver = fake.parent / "ctrl_c.py"
    driver.write_text(CTRL_C, encoding="utf-8")
    said, out = fake.parent / "said.txt", fake.parent / "out.txt"
    env = {
        **os.environ,
        "LOCALAPPDATA": str(fake.parent / "home"),
        "PATH": f"{fake}{os.pathsep}{os.environ['PATH']}",
    }
    hidden = subprocess.STARTUPINFO()
    hidden.dwFlags |= subprocess.STARTF_USESHOWWINDOW
    with said.open("wb") as f:
        subprocess.run(
            [
                *(sys.executable, str(driver), str(fake / "calls.log"), str(out)),
                *("powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File"),
                *(str(fake.parent / "from" / INSTALL.name), "-Distribution", "Fake-1.0"),
                *("-Server", coordinator, "-SignInOnly"),
            ],
            creationflags=subprocess.CREATE_NEW_CONSOLE,
            startupinfo=hidden,
            stdout=f,
            stderr=subprocess.STDOUT,
            env=env,
            timeout=120,
        )
    text = said.read_text("utf-8")
    assert "sent 1 alive True" in text and "ended" in text, (
        text,
        out.read_text("utf-8", "replace"),
    )
    end = time.monotonic() + 10
    while time.monotonic() < end:
        calls = (fake / "calls.log").read_text("utf-8").splitlines()
        if calls[-1] == "--distribution Fake-1.0 --exec kill 77":
            break
        time.sleep(0.2)
    assert calls[-1] == "--distribution Fake-1.0 --exec kill 77", calls
    # 기다리던 wsl.exe 도 남지 않는다
    left = run_ps(
        "-Command",
        f"@(Get-Process wsl -ErrorAction SilentlyContinue | Where-Object Path -eq "
        f"'{fake / 'wsl.exe'}').Count",
    )
    assert left.stdout.strip() == "0", left.stdout


@needs_windows
def test_wi4_an_existing_distribution_that_runs_as_root_is_left_alone(fake: Path, coordinator: str):
    (fake / "state.txt").write_text(
        STATE.format(paired="no", pool="", rcm="").replace("uid=1000", "uid=0"), encoding="utf-8"
    )
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert "root" in r.stdout and "nothing in it was changed" in r.stdout
    assert commands(calls) == ["state"]


@needs_windows
@pytest.mark.parametrize("new", [False, True], ids=["existing", "new"])
def test_wi4_says_what_it_changes_about_the_clock_and_how_to_undo_it(
    fake: Path, coordinator: str, new: bool
):
    if new:
        (fake / "list.txt").write_text("0\nDebian\n", encoding="utf-8")
    undo = "systemctl enable --now systemd-timesyncd"
    (fake / "clock.txt").write_text(f"0\nturned off; to undo: {undo}\n", encoding="utf-8")
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert commands(calls).count("root: clock") == 1 and undo in r.stdout


@needs_windows
def test_wi4_linux_checks_ask_for_the_tools_and_the_linux_pool(fake: Path, coordinator: str):
    r, calls = install(fake, coordinator, "-SignInOnly", "-LinuxChecks")
    assert r.returncode == 0, (r.stdout, r.stderr)
    got = commands(calls)
    assert "root: packages checks" in got and "rust" in got
    assert f"knock {coordinator} linux" in got
    assert "service linux checks" in got and "verify checks" in got
    # 다음 실행은 스위치를 다시 주지 않아도 같은 것을 한다
    assert "verify checks" in commands(install(fake, coordinator, "-SignInOnly")[1])


@needs_windows
@pytest.mark.parametrize(
    ("file", "text", "said"),
    [
        ("packages", "1\nE: could not get lock\n", "could not get lock"),
        ("knock", "1\nrcm-wsl::pid=7\nno coordinator connected this machine\n", "no coordinator"),
        ("verify", "1\nrcm-wsl::fail=service|failed\n", "service"),
    ],
)
def test_wi4_a_failed_step_says_what_and_how_to_go_on(
    fake: Path, coordinator: str, file: str, text: str, said: str
):
    (fake / f"{file}.txt").write_text(text, encoding="utf-8")
    r, _ = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert said in r.stdout
    assert "run it again" in r.stdout.lower() and INSTALL.name in r.stdout
    # 실패하면 성공이라고 말하지 않는다
    assert "This computer is a worker" not in r.stdout


WRONG_POOL = """2
rcm-wsl::pid=77
code: QQQQQ-RRRRR  — type it on the coordinator's web page (Nearby tab), next to build-01 · 3f9a1c
rcm setup: --pool linux differs from the coordinator's pool 'default' — nothing was issued
"""


def names(calls: list[str]) -> list[str]:
    return [c.removeprefix("root: ").split()[0] for c in commands(calls)]


@needs_windows
def test_wi4_the_wrong_pool_on_the_page_gives_a_new_code_not_a_worker(fake: Path, coordinator: str):
    (fake / "knock2.txt").write_text(WRONG_POOL, encoding="utf-8")
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert names(calls)[6:] == ["knock", "knock", "state", "service", "verify"]
    first, _, second = r.stdout.partition("Q Q Q Q Q - R R R R R")
    assert "A B C D E - F G H J K" in second and "Clear it and type" in second
    # 화면의 옛 창은 10분 동안 열려 있어 새 연결을 막는다(실제로 409 를 받았다)
    assert 'press "Cancel"' in second and 'press "Cancel"' not in first
    # 토큰이 나가지 않았으니 바꿀 것도 없다
    assert "Replace the token" not in r.stdout


@needs_windows
def test_wi4_settings_for_another_pool_are_moved_aside_and_paired_again(
    fake: Path, coordinator: str
):
    (fake / "state.txt").write_text(
        STATE.format(paired="yes", pool="default", rcm="0.15.1"), encoding="utf-8"
    )
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert names(calls)[5:] == ["aside", "knock", "state", "service", "verify"], calls
    assert re.search(r"pool 'default'.*not 'linux'", flat(r.stdout))
    assert "Replace the token with this name" in r.stdout
    # 치운 설정의 토큰은 코디네이터에서 아직 쓸 수 있다
    assert re.search(r"old token still exists.*rcm token revoke", flat(r.stdout))
    # -Pool 로 그 풀을 원한다고 하면 그대로 쓴다
    (fake / "state.txt").write_text(
        STATE.format(paired="yes", pool="default", rcm="0.15.1"), encoding="utf-8"
    )
    r, calls = install(fake, coordinator, "-SignInOnly", "-Pool", "default")
    assert r.returncode == 0 and "service default" in commands(calls), (r.stdout, calls)
    assert "aside" not in names(calls) and "knock" not in names(calls)


@needs_windows
def test_wi4_a_worker_that_runs_in_another_pool_is_left_alone(fake: Path, coordinator: str):
    """도는 워커에는 잡이 있을 수 있다. 끄지 않고, 안 켰다고 하지도 않는다."""
    (fake / "state.txt").write_text(
        STATE.format(paired="yes", pool="build", rcm="0.15.1"), encoding="utf-8"
    )
    (fake / "aside.txt").write_text("1\nthe worker runs with them\n", encoding="utf-8")
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 1 and names(calls)[-1] == "aside", (r.stdout, calls)
    text = flat(r.stdout)
    assert "the worker runs with them" in text and "-Pool build" in text
    assert "-Uninstall" in text and "NOT started" not in text


@needs_windows
def test_wi4_a_pool_that_stays_wrong_never_starts_the_worker(fake: Path, coordinator: str):
    """rcm 이 막아 주지 못했어도(옛 판) 짝지은 뒤 파일의 풀을 다시 읽는다."""
    wrong = STATE.format(paired="yes", pool="default", rcm="0.15.1")
    (fake / "state3.txt").write_text(wrong, encoding="utf-8")
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert "service" not in names(calls) and names(calls)[-1] == "aside"


@needs_windows
def test_wi4_a_waiting_pairing_is_not_started_twice(fake: Path, coordinator: str):
    text = STATE.format(paired="no", pool="", rcm="0.15.1").replace("knock=", "knock=4242")
    (fake / "state.txt").write_text(text, encoding="utf-8")
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 1 and "4242" in r.stdout, (r.stdout, r.stderr)
    assert commands(calls) == ["state"]


@needs_windows
def test_wi4_a_coordinator_too_old_to_pair_stops_before_anything_changes(
    fake: Path, coordinator: str, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(Health, "version_", "0.14.2")
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 1 and "0.15.0" in r.stdout, (r.stdout, r.stderr)
    assert commands(calls) == []


@needs_windows
def test_wi4_a_strange_version_never_reaches_a_command_line(
    fake: Path, coordinator: str, monkeypatch: pytest.MonkeyPatch
):
    monkeypatch.setattr(Health, "version_", "0.15.1; reboot")
    r, calls = install(fake, coordinator, "-SignInOnly")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert commands(calls) == []


# ── WI5 배포판 안의 스크립트 ──────────────────────────────────────────────────


def tool(home: Path, name: str, body: str) -> None:
    path = home / ".local" / "bin" / name
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(f'#!/bin/bash\necho "{name} $*" >>"$HOME/calls"\n{body}\n')
    path.chmod(path.stat().st_mode | stat.S_IXUSR)


def linux(home: Path, *args: str) -> subprocess.CompletedProcess:
    env = {"HOME": str(home), "PATH": f"/mnt/c/Windows:{os.environ['PATH']}", "USER": "me"}
    with LINUX.open("rb") as script:
        return subprocess.run(
            ["bash", "-s", "--", *args], stdin=script, capture_output=True, text=True, env=env
        )


def called(home: Path) -> str:
    path = home / "calls"
    return path.read_text() if path.exists() else ""


PAIRED = 'server = "http://192.0.2.10:8787"\ntoken = "t"\npool = "linux"\n\n[host]\ngpu = "off"\n'


def unit_text(home: Path) -> str:
    return f"[Service]\nStandardOutput=append:{home}/log/rcm/worker.log\n"


@pytest.fixture
def home(tmp_path: Path) -> Path:
    h = tmp_path / "home"
    (h / ".config" / "rcm" / "service").mkdir(parents=True)
    (h / ".config" / "rcm" / "worker.toml").write_text(PAIRED)
    (h / ".config" / "rcm" / "worker.toml").chmod(0o600)
    (h / ".config" / "rcm" / "service" / "rcm-worker.service").write_text(unit_text(h))
    tool(h, "systemctl", 'case "$*" in *is-active*) cat "$HOME/active" 2>/dev/null || exit 3 ;; '
         '*start*) echo active >"$HOME/active" ;; esac')  # fmt: skip
    tool(h, "sleep", "")
    tool(h, "pipx", "")
    tool(h, "python3", f'exec "{sys.executable}" "$@"')
    return h


@needs_posix
def test_wi5_service_is_installed_once_with_the_tool_folders(home: Path):
    r = linux(home, "service", "linux", "checks")
    assert r.returncode == 0, (r.stdout, r.stderr)
    units = home / ".config" / "systemd" / "user"
    assert (units / "rcm-worker.service").read_text() == unit_text(home)
    drop = (units / "rcm-worker.service.d" / "10-rcm-wsl.conf").read_text()
    assert "Environment=PATH=%h/.cargo/bin:/usr/local/bin:/usr/bin:/bin" in drop
    assert ":/usr/lib/wsl/lib:" in drop  # 호스트 표본이 찾는 nvidia-smi 의 자리
    assert "/mnt/" not in drop  # Windows 의 PATH 는 잡에 들어가지 않는다
    conf = home / ".config" / "rcm" / "worker.toml"
    doc = tomllib.loads(conf.read_text())
    url = "https://github.com/monocsp/remote_ci_monitor.git"
    assert doc["repos"] == [{"name": "rcm", "url": url}]
    assert doc["token"] == "t" and doc["host"] == {"gpu": "off"}
    assert stat.S_IMODE(conf.stat().st_mode) == 0o600
    assert "enable rcm-worker.service" in called(home) and "start rcm-worker" in called(home)

    # rcm 이 만든 유닛은 이 폴더의 로그에 쓴다. 없으면 systemd 가 209/STDOUT 으로 끝낸다
    assert (home / "log" / "rcm").is_dir()

    # 두 번째 실행은 파일을 그대로 두고 도는 워커를 다시 시작하지 않는다
    before = conf.read_text()
    (home / "calls").unlink()
    r = linux(home, "service", "linux", "checks")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert conf.read_text() == before
    assert not re.search(r"systemctl --user (re)?start", called(home))


@needs_posix
def test_wi5_a_running_worker_is_not_restarted_for_a_new_setting(home: Path):
    (home / "active").write_text("active\n")
    r = linux(home, "service", "linux", "checks")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert not re.search(r"systemctl --user (re)?start", called(home))
    assert "rcm-wsl::note=" in r.stdout and "systemctl --user restart rcm-worker" in r.stdout


@needs_posix
def test_wi5_somebody_elses_repository_entry_and_unit_stay(home: Path):
    conf = home / ".config" / "rcm" / "worker.toml"
    conf.write_text(PAIRED + '\n[[repos]]\nname = "rcm"\nurl = "git@example.com:fork.git"\n')
    units = home / ".config" / "systemd" / "user"
    units.mkdir(parents=True)
    (units / "rcm-worker.service").write_text("mine\n")
    before = conf.read_text()
    r = linux(home, "service", "linux", "checks")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert conf.read_text() == before and "fork.git" in r.stdout
    assert (units / "rcm-worker.service").read_text() == "mine\n"


@needs_posix
@pytest.mark.parametrize(
    ("before", "after"),
    [
        ("", "[boot]|systemd=true||[user]|default=rcm"),
        ("[boot]|systemd=true|", "[boot]|systemd=true||[user]|default=rcm"),
        ("[boot]|systemd=false|[x]|y=1|", "[boot]|systemd=true|[x]|y=1||[user]|default=rcm"),
        ("[boot]|a=b|[user]|default=root", "[boot]|systemd=true|a=b|[user]|default=rcm"),
    ],
)
def test_wi5_wsl_conf_gets_systemd_and_the_user_and_keeps_the_rest(
    tmp_path: Path, before: str, after: str
):
    conf = tmp_path / "wsl.conf"
    conf.write_text(before.replace("|", "\n"))
    for _ in range(2):  # 두 번 해도 같다
        r = linux(tmp_path, "wsl-conf", str(conf), "rcm")
        assert r.returncode == 0, (r.stdout, r.stderr)
        assert conf.read_text().strip() == after.replace("|", "\n")


@needs_posix
def test_wi5_another_pool_does_not_start_and_is_moved_aside_unread(home: Path):
    conf = home / ".config" / "rcm" / "worker.toml"
    secret = 'token = "tok-SENTINEL"\npair_secret = "pair-SENTINEL"\n'
    conf.write_text(f'pool = "default"\n{secret}')
    conf.chmod(0o600)
    r = linux(home, "state")
    assert "rcm-wsl::pool=default" in r.stdout
    said = r.stdout + r.stderr
    r = linux(home, "service", "linux", "checks")
    said += r.stdout + r.stderr
    assert r.returncode == 1 and "'default', not 'linux'" in r.stdout
    assert "systemctl" not in called(home).split("is-system-running")[-1]

    (home / "active").write_text("active\n")  # 도는 워커의 설정은 건드리지 않는다
    r = linux(home, "aside")
    said += r.stdout + r.stderr
    assert r.returncode == 1 and conf.is_file()
    (home / "active").unlink()
    r = linux(home, "aside")
    said += r.stdout + r.stderr
    assert r.returncode == 0, (r.stdout, r.stderr)
    moved = [p for p in conf.parent.iterdir() if p.name.startswith("worker.toml.")]
    assert not conf.exists() and len(moved) == 1 and secret in moved[0].read_text()
    assert stat.S_IMODE(moved[0].stat().st_mode) == 0o600
    assert not (conf.parent / "service" / "rcm-worker.service").exists()

    # 깨진 파일의 파서 오류도 줄을 내보내지 않는다
    conf.write_text(f"{secret}pair_secret = broken-SENTINEL\n")
    for args in (("state",), ("service", "linux", "checks"), ("verify",)):
        r = linux(home, *args)
        said += r.stdout + r.stderr
    assert "SENTINEL" not in said


def test_wi5_nothing_prints_the_worker_settings():
    """worker.toml 에는 token 과 pair_secret 이 있다."""
    assert "worker.toml" not in "\n".join(
        ln for ln in ps_code(INSTALL).splitlines() if not re.match(r"\s*[('\"]|\s*Write-", ln)
    )
    reads = re.findall(r"\b(?:cat|head|tail|sed|grep|less|awk|cp|tee)\b[^\n]*", sh_code())
    assert not [x for x in reads if "$conf" in x.split("#")[0] or "worker.toml" in x]


@needs_posix
def test_wi5_state_names_the_coordinator_but_no_secret(home: Path):
    conf = home / ".config" / "rcm" / "worker.toml"
    assert "rcm-wsl::server=http://192.0.2.10:8787\n" in linux(home, "state").stdout
    for server, want in [
        ("auto", "auto"),
        ("http://who:pw-SENTINEL@192.0.2.10:8787", "http://192.0.2.10:8787"),
        ("http://who:pw@pw-SENTINEL@192.0.2.10:8787", "http://192.0.2.10:8787"),
        ("http://x\\nrcm-wsl::pool=linux", "?"),  # 값이 줄을 끊어 다른 답인 척하지 못한다
    ]:
        conf.write_text(f'server = "{server}"\ntoken = "tok-SENTINEL"\npool = "build"\n')
        r = linux(home, "state")
        assert f"rcm-wsl::server={want}\n" in r.stdout and "SENTINEL" not in r.stdout + r.stderr
        assert "rcm-wsl::pool=linux" not in r.stdout


class PairServer(http.server.BaseHTTPRequestHandler):
    """`POST /pair/hello` 만 답하는 코디네이터. `key` 로 신원을 증명한다."""

    key = b"k" * 32

    def do_POST(self):
        body = json.loads(self.rfile.read(int(self.headers["Content-Length"])))
        k = cp.derive_pair_secret(self.key, body["pair_id"])
        challenge = cp.make_challenge(self.key, body["pair_id"], int(time.time()), b"12345678")
        mac = cp.hello_mac(k, body["pair_id"], body["nonce"], body["dialed"], challenge)
        out = json.dumps({"v": 1, "challenge": challenge, "mac": mac}).encode()
        self.send_response(200)
        self.send_header("Content-Length", str(len(out)))
        self.end_headers()
        self.wfile.write(out)

    def log_message(self, *a):
        pass


@needs_posix
def test_wi5_same_asks_the_coordinator_to_prove_it(home: Path, monkeypatch: pytest.MonkeyPatch):
    """주소는 이름 · IP · auto 로 다를 수 있다. 짝지을 때 나눈 비밀을 아는 서버가 그 서버다."""
    srv = http.server.ThreadingHTTPServer(("127.0.0.1", 0), PairServer)
    threading.Thread(target=srv.serve_forever, daemon=True).start()
    url = f"http://127.0.0.1:{srv.server_port}"
    rcm = home / ".local" / "bin" / "rcm"
    rcm.write_text(f"#!{sys.executable}\n")
    rcm.chmod(0o755)
    conf = home / ".config" / "rcm" / "worker.toml"
    secret = cp.format_pair_secret("a" * 32, cp.derive_pair_secret(PairServer.key, "a" * 32))
    paired = f'server = "auto"\ntoken = "tok-SENTINEL"\npair_secret = "{secret}"\n'
    conf.write_text(paired)
    try:
        said = []

        def same(to: str = url) -> str:
            r = linux(home, "same", to)
            assert r.returncode == 0, (r.stdout, r.stderr)
            said.append(r.stdout + r.stderr)
            return r.stdout.strip().removeprefix("rcm-wsl::same=")

        assert same() == "yes"
        monkeypatch.setattr(PairServer, "key", b"x" * 32)
        assert same() == "no"
        assert same("http://127.0.0.1:1") == "unknown"  # 답이 없다
        conf.write_text('server = "auto"\ntoken = "tok-SENTINEL"\n')  # 손으로 만든 토큰
        assert same() == "unknown"
        conf.write_text(paired)
        tool(home, "rcm", "")  # rcm 의 파이썬을 못 찾는다
        assert same() == "unknown"
        assert "SENTINEL" not in "".join(said) and secret[33:] not in "".join(said)
    finally:
        srv.shutdown()
        srv.server_close()


@needs_posix
def test_wi5_remove_takes_the_service_out_and_keeps_the_settings(home: Path):
    units = home / ".config" / "systemd" / "user"
    conf = home / ".config" / "rcm" / "worker.toml"
    assert linux(home, "service", "linux").returncode == 0
    drop = units / "rcm-worker.service.d" / "10-rcm-wsl.conf"
    assert drop.is_file()
    # 안 멈추면 아무것도 지우지 않는다
    r = linux(home, "remove")
    assert r.returncode == 1 and "still running" in r.stdout, (r.stdout, r.stderr)
    assert drop.is_file() and (units / "rcm-worker.service").is_file()

    (home / "active").unlink()
    r = linux(home, "remove")
    assert r.returncode == 0 and "stopped and removed" in r.stdout, (r.stdout, r.stderr)
    assert "systemctl --user disable --now rcm-worker.service" in called(home)
    assert "daemon-reload" in called(home).splitlines()[-1]
    assert not drop.parent.exists() and not (units / "rcm-worker.service").exists()
    assert conf.read_text() == PAIRED
    assert linux(home, "remove").returncode == 0  # 두 번 해도 된다


@needs_posix
def test_wi5_remove_keeps_a_unit_and_a_drop_in_that_somebody_wrote(home: Path):
    units = home / ".config" / "systemd" / "user"
    (units / "rcm-worker.service.d").mkdir(parents=True)
    (units / "rcm-worker.service").write_text("[Service]\n# mine\n")
    (units / "rcm-worker.service.d" / "mine.conf").write_text("[Service]\n")
    r = linux(home, "remove")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "# mine" in (units / "rcm-worker.service").read_text()
    assert (units / "rcm-worker.service.d" / "mine.conf").is_file()


@needs_posix
def test_wi5_the_clock_has_one_master(home: Path):
    """WSL 은 시계를 Windows 에 맞춘다. timesyncd 도 맞추면 시계가 약 2.5초씩 뒤로 뛰었다
    (2026-12-03, WSL2 커널 6.18.58.1)."""
    tool(home, "systemctl", 'case "$*" in *is-enabled*|*is-active*) [ ! -e "$HOME/off" ] ;; '
         '*disable*) [ -e "$HOME/stuck" ] || : >"$HOME/off" ;; esac')  # fmt: skip
    (home / "stuck").touch()
    r = linux(home, "clock")
    assert r.returncode == 1 and "systemd-timesyncd" in r.stdout, (r.stdout, r.stderr)
    (home / "stuck").unlink()
    r = linux(home, "clock")
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert "systemctl disable --now systemd-timesyncd" in called(home)
    assert "turned off" in r.stdout and "systemctl enable --now systemd-timesyncd" in r.stdout
    # 이미 꺼져 있으면 바꾸지 않고, 바꿨다고 하지도 않는다
    (home / "calls").unlink()
    r = linux(home, "clock")
    assert r.returncode == 0 and "disable" not in called(home) and "turned off" not in r.stdout


@needs_posix
def test_wi5_rcm_is_installed_from_the_release_tag_and_only_when_it_differs(home: Path):
    tool(home, "rcm", 'echo \'{"version":"0.14.0","follow":{"installed":"0.14.0"}}\'')
    r = linux(home, "rcm", "0.14.0")
    assert r.returncode == 0 and "pipx" not in called(home), (r.stdout, r.stderr)
    # 가짜 pipx 는 아무것도 깔지 않는다 — 깔린 판을 다시 읽어 다르면 실패다
    r = linux(home, "rcm", "0.15.1")
    want = "pipx install --force git+https://github.com/monocsp/remote_ci_monitor@v0.15.1"
    assert want in called(home)
    assert r.returncode == 1 and "0.14.0" in r.stdout, (r.stdout, r.stderr)


@needs_posix
def test_wi5_a_download_with_another_checksum_is_refused(home: Path):
    tool(home, "curl", 'while [ $# -gt 0 ]; do [ "$1" = -o ] && echo bad >"$2"; shift; done')
    tool(home, "uname", "echo x86_64")
    if not shutil.which("sha256sum"):
        tool(home, "sha256sum", 'exec shasum -a 256 "$@"')
    r = linux(home, "rust")
    assert r.returncode == 1 and "checksum" in r.stdout, (r.stdout, r.stderr)
    assert not (home / ".cargo").exists()


@needs_posix
def test_wi5_knock_says_its_pid_and_passes_the_pool_only_when_given(home: Path):
    tool(home, "rcm", "true")
    r = linux(home, "knock", "http://192.0.2.10:8787", "-")
    assert re.search(r"(?m)^rcm-wsl::pid=\d+$", r.stdout), (r.stdout, r.stderr)
    linux(home, "knock", "http://192.0.2.10:8787", "linux")
    base = "rcm setup --role worker --knock --server http://192.0.2.10:8787"
    assert called(home).splitlines() == [base, f"{base} --pool linux"]


@needs_posix
def test_wi5_verify_fails_when_the_worker_does_not_run_or_is_refused(home: Path):
    tool(home, "loginctl", "echo yes")
    doc = {"version": "0.15.1", "follow": {"mode": "follow", "install": "wheel"}}
    tool(home, "rcm", f"[ $1 = worker ] && exit 2; echo '{json.dumps(doc)}'")
    r = linux(home, "verify")
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert "rcm-wsl::fail=service|" in r.stdout
    assert re.search(r"rcm-wsl::fail=rcm worker --check\|exit 2", r.stdout)


# ── WI6 로그인 전에 뜨는 작업 ─────────────────────────────────────────────────

STARTUP = [
    ("a startup trigger", r"New-ScheduledTaskTrigger -AtStartup"),
    ("no stored password", r"-LogonType S4U -RunLevel Limited"),
    ("reads the trigger back", r"MSFT_TaskBootTrigger"),
    ("its own process", r"--exec env RCM_WSL_HOLDER=\$TaskName sleep 2147483647"),
    ("the account read back", r"-ne 'S4U' -or .*RunLevel\)\W+-ne 'Limited'"),
    ("for the user who called", r"\[string\]\$UserSid"),
]


@pytest.mark.parametrize(("what", "pattern"), STARTUP, ids=[w for w, _ in STARTUP])
def test_wi6_the_startup_task(what: str, pattern: str):
    assert re.search(pattern, ps_code(HOLDER)), f"lacks {what}: /{pattern}/"


@needs_powershell
def test_wi6_each_task_must_run_as_its_own_kind(tmp_path: Path):
    """두 작업은 로그온 종류가 다르다. 바뀐 것을 서로의 것으로 읽지 않는다."""
    r = with_functions(
        tmp_path,
        r"""
function Get-HolderCommand($Name) { 'x' }
function Show($Startup, $Logon, $Level, $Trigger) {
    $script:AtStartup = $Startup
    $on = [pscustomobject]@{ Enabled = $true; CimClass = @{ CimClassName = $Trigger }
        Repetition = @{ Interval = 'PT1M' } }
    $set = @{ Enabled = $true; ExecutionTimeLimit = 'PT0S'; MultipleInstances = 'IgnoreNew' }
    $task = @{ Settings = $set; Triggers = @($on); Actions = @(@{ Arguments = 'x' })
        Principal = @{ LogonType = $Logon; RunLevel = $Level } }
    [Console]::Out.WriteLine("$Startup $Logon ${Level}: $(@(Get-TaskProblem $task 'F') -join ';')|")
}
Show $true S4U Limited MSFT_TaskBootTrigger
Show $true Interactive Limited MSFT_TaskBootTrigger
Show $true S4U Highest MSFT_TaskBootTrigger
Show $false Interactive Limited MSFT_TaskLogonTrigger
Show $false S4U Limited MSFT_TaskLogonTrigger
$script:AtStartup = $true; $script:TaskName = 'rcm-wsl-startup-F'
[Console]::Out.WriteLine((Get-HolderLine 'F'))
$script:AtStartup = $false; $script:TaskName = 'rcm-wsl-worker-F'
[Console]::Out.WriteLine((Get-HolderLine 'F'))
""",
        script=HOLDER,
    )
    assert r.returncode == 0, (r.stdout, r.stderr)
    assert r.stdout.split("\n")[:-1] == [
        "True S4U Limited: |",
        "True Interactive Limited: it runs as Interactive, Limited|",
        "True S4U Highest: it runs as S4U, Highest|",
        "False Interactive Limited: |",
        "False S4U Limited: it runs as S4U, Limited|",
        "--distribution F --exec env RCM_WSL_HOLDER=rcm-wsl-startup-F sleep 2147483647",
        "--distribution F --exec env RCM_WSL_HOLDER=rcm-wsl-worker-F sleep infinity",
    ]


def is_admin() -> bool:
    import ctypes

    return bool(ctypes.windll.shell32.IsUserAnAdmin())


@needs_windows
@pytest.mark.parametrize("action", ["register", "unregister"])
def test_wi6_without_administrator_rights_nothing_changes(action: str):
    if is_admin():
        pytest.skip("runs as an administrator")
    r = run_ps(
        "-ExecutionPolicy", "Bypass", "-File", str(HOLDER), action, "-AtStartup",
        "-Distribution", "rcm-no-such-distribution",
    )  # fmt: skip
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert "administrator" in r.stderr and "nothing was changed" in r.stderr


# ── WI7 문서 ─────────────────────────────────────────────────────────────────

DOC_MUST = [
    ("the one line", r"install-rcm-worker\.ps1 -OutFile"),
    ("the file to double-click", r"install-rcm-worker\.cmd"),
    ("-Server", r"-Server http://192\.0\.2\.10:8787"),
    ("-LinuxChecks", r"-LinuxChecks"),
    ("-SignInOnly", r"-SignInOnly"),
    ("-Uninstall", r"-Uninstall"),
    ("the page", r"#/nearby"),
    ("the admin token", r"rcm token add <name> --admin"),
    ("the code is not a token", r"not a token|토큰이 아니"),
    ("without a sign-in", r"before anybody signs in|로그인하기 전"),
    ("what decides it", r"status -AtStartup -Distribution Ubuntu-24\.04"),
    ("the clock", r"sudo systemctl disable --now systemd-timesyncd"),
    ("how to undo the clock", r"sudo systemctl enable --now systemd-timesyncd"),
    ("remembered answers", r"-SignInOnly:\$false"),
    ("the task is not seen on a fresh computer", r"(does not exist yet|아직 없)"),
    ("another coordinator", r"(another coordinator|다른 코디네이터)"),
    ("the pool", r"(Clear|지우고).{0,80}`linux`"),
    ("no Windows password", r"Windows password|Windows 암호"),
]


@pytest.mark.parametrize("path", GUIDES)
@pytest.mark.parametrize(("what", "pattern"), DOC_MUST, ids=[w for w, _ in DOC_MUST])
def test_wi7_usage_describes_the_installer(path: Path, what: str, pattern: str):
    assert re.search(pattern, flat(windows_section(path))), f"{path.name} lacks {what}"


def test_wi7_changelog_names_the_installer():
    assert "examples/windows/install-rcm-worker.ps1" in (ROOT / "CHANGELOG.md").read_text("utf-8")


def test_wi7_public_files_name_no_private_address():
    for path in (INSTALL, LAUNCH, HOLDER, LINUX):
        text = read(path)
        assert not re.search(r"\b(10|192\.168|172\.(1[6-9]|2\d|3[01]))\.\d+\.\d+", text), path.name
        assert not re.search(r"(?i)[A-Z]:\\Users\\|/home/[a-z]", text), path.name
