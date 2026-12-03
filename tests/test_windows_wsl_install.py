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
import tomllib
from pathlib import Path

import pytest

from remote_ci_monitor.core import mdns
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
    key = "install"; File.WriteAllText(Path.Combine(dir, "list.txt"), "0\nFake-1.0\n"); }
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
def fake(tmp_path: Path) -> Path:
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
    return d


def install(fake: Path, server: str, *args: str) -> tuple[subprocess.CompletedProcess, list[str]]:
    home = fake.parent / "home"
    old = os.environ.get("LOCALAPPDATA")
    os.environ["LOCALAPPDATA"] = str(home)
    try:
        r = run_ps(
            "-ExecutionPolicy", "Bypass", "-File", str(fake.parent / "from" / INSTALL.name),
            "-Distribution", "Fake-1.0", "-Server", server, *args,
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
