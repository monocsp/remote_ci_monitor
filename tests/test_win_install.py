"""새 Windows 컴퓨터를 한 번의 실행으로 네이티브 워커로 만드는 설치 (docs/m5y-workplan.md §4.12).

앞 절반은 `examples/windows/rcm-install-windows.ps1`(Windows · Python · rcm), 뒤 절반은
`remote_ci_monitor.worker_install`(git · 짝짓기 · `Path` · 부팅 작업 · 확인)이다.

- 글로 읽는 시험: `rcm/ci`(macOS)는 PowerShell 을 못 돌린다. 순서와 갈래를 ps1 의 글에서 잠근다.
- `worker_install`: 바깥을 `Computer` 로 바꿔 끼워 어느 OS 에서나 순서와 판단을 본다.
- `windows_only`: 진짜 PowerShell 과 진짜 venv 를 임시 폴더에서 돌린다. winget 과 GitHub 는
  가짜이고 rcm 자리에는 작은 가짜 wheel 이 깔린다. 승격, 작업 등록, 레지스트리 쓰기는 없다.
"""

from __future__ import annotations

import contextlib
import hashlib
import http.server
import io
import json
import os
import re
import subprocess
import sys
import threading
import zipfile
from pathlib import Path
from types import SimpleNamespace

import pytest

from remote_ci_monitor import (
    __version__,
    cli,
    setup,
    win_installer,
    winapi,
    winfiles,
    worker_install,
)
from remote_ci_monitor.core import setup as core
from remote_ci_monitor.pair_state import PairStateWriter
from remote_ci_monitor.worker_install import LABEL, Process, World
from test_pairing_client import Coordinator, Recorder, jbody
from test_windows_wsl_holder import needs_powershell, run_ps
from test_windows_wsl_install import with_functions

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")


@pytest.fixture(autouse=True)
def own_installer_mutex(monkeypatch):
    """스크립트의 설치 뮤텍스는 계정마다 하나다 — 병렬로 도는 시험이 서로를 막지 않게 시험마다 자기
    이름을 쓴다(진짜 이름의 시험은 `test_m17_pr9_round3_bootstrap`)."""
    import uuid

    monkeypatch.setenv("RCM_TEST_INSTALLER_MUTEX", f"Local\\rcm-test-{uuid.uuid4().hex}")


ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "examples" / "windows" / "rcm-install-windows.ps1"
LAUNCH = ROOT / "examples" / "windows" / "rcm-install-windows.cmd"
SERVER = "http://192.0.2.10:8787"
SID = "S-1-5-21-1-2-3-1001"
TOKEN = "worker-token-of-the-test"
PAIR_SECRET = "0a" * 16 + ":" + "0b" * 32


# ── ps1 의 글 ─────────────────────────────────────────────────────────────────


def script() -> str:
    """주석을 뺀 스크립트. 주석의 낱말로 시험이 초록이 되지 않게 한다."""
    assert SCRIPT.is_file(), f"missing {SCRIPT.name}"
    text = SCRIPT.read_text(encoding="ascii")
    text = re.sub(r"<#.*?#>", "", text, flags=re.S)
    return re.sub(r"(?m)^\s*#.*$|  # .*$", "", text)


def body(name: str) -> str:
    """함수 하나의 글."""
    code = script()
    start = code.index(f"function {name}")
    return code[start : code.index("\n}\n", start)]


def first(text: str, pattern: str) -> int:
    found = re.search(pattern, text)
    assert found, f"no {pattern!r}"
    return found.start()


#: 파일을 만들거나 바꾸거나 다른 프로그램에게 시키는 것
CHANGES = r"New-Item|WriteAll|-OutFile|Remove-Item|Invoke-(Here|Program)\b"


def test_nw108_the_script_is_ascii_and_says_how_it_ends():
    assert SCRIPT.is_file() and LAUNCH.is_file(), "missing script"
    raw = SCRIPT.read_bytes()
    assert raw.isascii() and b"\r" not in raw
    assert LAUNCH.read_bytes().isascii()
    assert "Exit codes: 0" in raw.decode()


def test_nw108_the_script_calls_rcm_commands_that_exist():
    calls = re.findall(r"remote_ci_monitor\.cli ((?:--)?[a-z-]+(?: (?:--)?[a-z-]+)*)", script())
    assert calls == ["--no-follow version --json"]
    for call in calls:
        cli.build_parser().parse_args(call.split())


def test_nw108_the_script_passes_options_the_second_half_knows():
    flags = re.findall(r"' ?(--[a-z]+)'|\" (--[a-z]+) \$", body("Invoke-Install"))
    given = sorted(a or b for a, b in flags)
    # 스크립트가 넘기는 것은 이제 설치기(win_installer)가 받는다 — 역할과 지우기가 더해졌다(M17 PR9)
    assert given == ["--lanes", "--pair", "--pool", "--role", "--server", "--uninstall"]
    words = ["--server", SERVER, "--pair", "--lanes", "2", "--pool", "windows", "--role", "worker"]
    args = win_installer.parse_args(words)
    assert (args.server, args.pair, args.lanes, args.pool) == (SERVER, True, 2, "windows")
    assert args.role == "worker" and win_installer.parse_args(["--uninstall"]).uninstall


def test_nw126_the_elevation_check_comes_before_anything_is_made():
    start = body("Invoke-Install")
    assert first(start, "Assert-Computer") < first(start, r"Get-Python|Install-Rcm|Invoke-Here")
    check = body("Assert-Computer")
    assert "Stop-Usage" in check[first(check, r"if \(Test-Elevated\)") :]
    assert not re.search(CHANGES, check + body("Test-Elevated") + body("Stop-Usage"))
    assert "exit 2" in body("Stop-Usage")
    # 함수 밖에서 맨 먼저 불리는 것이 Invoke-Install 이고 그 앞에는 글자 검사만 있다
    main = script()[first(script(), r"(?m)^if \(\$PSVersionTable") :]
    assert not re.search(CHANGES, main)
    last = "try { Invoke-Install } catch { Stop-Install $_.Exception.Message }"
    assert main.rstrip().endswith(last)


def test_nw136_windows_11_on_x64_is_checked_before_anything_is_made():
    check = body("Assert-Computer")
    assert re.search(r"if \(\$build -lt 22000\) \{ Stop-Usage ", check)
    assert re.search(r"if \(\$machine -ne 'AMD64'\) \{ Stop-Usage ", check)
    assert not re.search(CHANGES, body("Get-WindowsBuild") + body("Get-Architecture"))


def test_nw127_the_checksum_is_compared_before_the_wheel_is_installed():
    wheel, install = body("Get-Wheel"), body("Install-Rcm")
    compare = first(wheel, r"if \(\$have -ne \$digest\) \{")
    assert first(wheel, r"-OutFile \$file") < first(wheel, "Get-FileHash") < compare
    assert "Stop-Install" in wheel[compare:] and wheel.rstrip().endswith("return $file")
    assert "exit 1" in body("Stop-Install")
    # 깔기 전에 Get-Wheel 을 지난다. 견주지 않는 길은 사용자가 준 파일뿐이다
    assert first(install, r"\$file = Get-Wheel") < first(install, "-m pip ")
    assert re.findall(r"\$file = (\S+)", install) == ["$Wheel", "Get-Wheel"]
    assert "--no-index --no-deps" in install


def test_nw131_what_runs_is_looked_at_before_the_folder_changes():
    install = body("Install-Rcm")
    look = first(install, r"\$busy = Get-RunningInstall")
    branch = first(install, r"if \(-not \$busy\.Known -or \$busy\.Rows\.Count\) \{")
    changes = first(install, r"Remove-Item|New-Item|-m venv|-m pip ")
    assert look < branch < changes
    # 그 갈래는 늘 끝난다. 아래의 바꾸는 줄로 내려가지 않는다
    inside = install[branch : install.index("\n        }\n", branch)]
    assert inside.rstrip().endswith("return") and "Stop-Install" in inside
    # 조회가 실패하면 「모른다」다
    failed = body("Get-RunningInstall")
    assert re.search(r"catch \{ return @\{ Known = \$false; Rows = @\(\) \} \}", failed)
    assert "if (-not $me.ExecutablePath) { throw" in failed


def test_nw134_the_script_installs_the_version_of_this_tree():
    assert re.findall(r"(?m)^\$Version = '(.*)'$", script()) == [__version__]
    # 두 번 누르는 파일은 브랜치가 아니라 그 릴리스 태그의 스크립트를 받는다
    url = re.search(r'set "url=(.*)"', LAUNCH.read_text("ascii"))
    assert url and f"/v{__version__}/examples/windows/{SCRIPT.name}" in url[1]


def accepts(name: str, text: str) -> bool:
    """`-Server` 나 `-Pool` 이 지나는 정규식. ps1 에서 꺼낸다."""
    found = re.search(rf"\${name} -notmatch '(\\A.*?\\z)'", script())
    assert found, name
    return re.search(found[1].replace("\\z", "\\Z"), text) is not None


def test_what_goes_into_a_command_line_is_a_plain_word():
    """두 값은 Python 을 부르는 명령 줄에 따옴표 없이 들어간다."""
    assert accepts("Server", SERVER) and accepts("Server", "https://build-01.lan")
    assert accepts("Pool", "windows") and accepts("Pool", "win-11_x.2")
    for end in (" --pair", '"', "&calc", "\n", "/x", "#", "@evil", "%20", "`", "$x", ";"):
        assert not accepts("Server", SERVER + end), end
        assert not accepts("Pool", "windows" + end), end
    for text in ("", "ftp://host", "x http://host", "http://", "http://host:", "http://u:p@host"):
        assert not accepts("Server", text), text
    for text in ("", "--pair", "-x", "a" * 65):
        assert not accepts("Pool", text), text


def test_tls_is_raised_before_anything_is_downloaded():
    code = script()
    line = r"(?m)^\[Net\.ServicePointManager\]::SecurityProtocol = .* -bor \[Net\..*\]::Tls12$"
    assert first(code, line) < first(code, r"(?m)^try \{ Invoke-Install \}")


def test_nw133_the_marker_is_looked_at_before_the_folder_is_emptied():
    install = body("Install-Rcm")
    look = first(install, r"\$marked = Test-Path -LiteralPath \(Join-Path \$Venv \$Marker\)")
    refuse = first(
        install, r"if \(-not \$marked -and @\(Get-ChildItem .*\)\.Count\) \{\s+Stop-Install"
    )
    assert look < refuse < first(install, r"Remove-Item|New-Item|-m venv|-m pip ")
    # 비우는 동안에도 표지는 남고, 새로 만들 때는 표지가 먼저다. 어디서 끊겨도 다음 실행이 알아본다
    assert re.search(r"Where-Object \{ \$_\.Name -ne \$Marker \} \| Remove-Item", install)
    assert "Remove-Item -LiteralPath $Venv" not in install
    assert first(install, "WriteAllText") < first(install, "-m venv")


def test_the_file_to_double_click_runs_only_its_own_download():
    lines = LAUNCH.read_text("ascii").splitlines()
    code = "\n".join(line for line in lines if not line.startswith("rem "))
    # 받은 글은 새로 만든 폴더에 있고, 다 받은 뒤에야 그 이름이 된다
    assert (
        "%TEMP%\\rcm-install-windows-%RANDOM%" in code
        and "%TEMP%\\rcm-install-windows.ps1" not in code
    )
    assert re.search(r'mkdir "%folder%" \|\| \(set "folder=" & set "script="\)', code)
    # PowerShell 5.1 은 끊긴 다운로드를 다 받은 것으로 안다. 마지막 줄로 안다
    end = SCRIPT.read_text("ascii").splitlines()[-1]
    assert end == f"# end of {SCRIPT.name}"
    got = first(code, re.escape("-OutFile ($env:script + '.part'); if ("))
    assert got < first(code, re.escape(f"-ne '{end}') {{ throw ")) < first(code, "Move-Item")
    assert "$ErrorActionPreference = 'Stop'" in code
    # 마지막 말은 설치의 종료 코드다. `pause` 는 물어볼 사람이 있을 때만 온다
    run = first(code, r'(?m)^if exist "%script%" powershell .* %\*$')
    assert run < first(code, 'set "code=%ERRORLEVEL%"') < first(code, "&& pause")
    assert lines[-1] == "exit /b %code%" and code.count("pause") == 1


def test_the_script_names_the_task_of_the_worker():
    assert f"$TaskName = '{LABEL}'" in script()


def test_the_script_never_elevates_and_never_ends_a_process():
    code = "\n".join(
        line for line in script().splitlines() if not re.match(r"\s*(if .*)?Write-Info", line)
    )
    assert not re.search(r"RunAs|Stop-Process|taskkill|Unregister|schtasks|SetEnvironment", code)


# ── worker_install ───────────────────────────────────────────────────────────


class Registry:
    """`winreg` 의 사용자 `Path` 하나."""

    HKEY_CURRENT_USER, KEY_QUERY_VALUE, KEY_SET_VALUE = 1, 1, 2
    REG_SZ, REG_EXPAND_SZ, REG_DWORD = 1, 2, 4

    def __init__(self, value=None, kind=2):
        self.value, self.kind, self.writes = value, kind, 0

    def OpenKey(self, root, name, reserved, access):  # noqa: N802 — winreg 의 이름
        assert (root, name) == (1, "Environment")
        return contextlib.nullcontext(self)

    def QueryValueEx(self, key, name):  # noqa: N802
        if self.value is None:
            raise FileNotFoundError(2, "no value")
        return self.value, self.kind

    def SetValueEx(self, key, name, reserved, kind, value):  # noqa: N802
        self.value, self.kind, self.writes = value, kind, self.writes + 1

    def ExpandEnvironmentStrings(self, text):  # noqa: N802
        return text.replace("%USERPROFILE%", r"C:\Users\me")


class Computer:
    """rcm 을 막 깐 컴퓨터. 등록하면 작업이 생기고 워커가 떠서 `registers_after` 초 뒤 등록된다."""

    def __init__(self, tmp_path: Path, monkeypatch) -> None:
        self.local, self.profile = tmp_path / "local", tmp_path / "home"
        self.xdg = tmp_path / "xdg"
        self.root = self.local / "Programs" / "rcm"
        scripts = self.root / "venv" / "Scripts"
        scripts.mkdir(parents=True)
        for name in ("python.exe", "pythonw.exe", "rcm.exe"):
            (scripts / name).write_bytes(name.encode())
        self.profile.mkdir()
        self.python = scripts / "python.exe"
        self.config = self.xdg / "rcm" / "worker.toml"
        self.staged = self.config.parent / "service" / f"{LABEL}.xml"
        for name in ("HOME", "USERPROFILE"):
            monkeypatch.setenv(name, str(self.profile))
        monkeypatch.setenv("XDG_CONFIG_HOME", str(self.xdg))
        # 워커 데이터의 기본 자리는 `%LOCALAPPDATA%` 아래다(M17 4.9) — 진짜 계정에선 프로필 아래다
        monkeypatch.setenv("LOCALAPPDATA", str(self.profile / "AppData" / "Local"))
        self.out = io.StringIO()
        self.now = 0.0
        self.task: str | None = None
        self.task_known = True
        self.change_task = lambda xml: xml  # 등록한 것과 다르게 답하는 스케줄러
        self.elevated_calls: list[tuple[str, str]] = []
        self.elevated_error: OSError | None = None
        self.elevated_code = 0
        self.ran: list[tuple[str, str]] = []
        self.run_code = 0
        self.rcm_calls: list[list[str]] = []
        self.answers: list[str | None] = []
        self.pool_on_page = ["windows"]
        self.role_on_page = "worker"
        self.started: float | None = None
        self.registers_after: float | None = 5.0
        self.others: list[Process] = []
        self.process_error: OSError | None = None
        self.own_path: str | None = str(self.python)
        self.registry = Registry(r"%USERPROFILE%\bin")
        self.verdicts: dict[str, str] = {}
        self.rejected = False
        self.reply: str | None = "y"
        self.asked: list[str] = []
        self.held = False
        self.before_hold = lambda: None  # 쓴 뒤 쥐기 전에 끼어드는 다른 프로그램
        self.world = World(
            windows=True,
            environ={"LOCALAPPDATA": str(self.local)},
            home=lambda: self.profile,
            out=self.out,
            python=str(self.python),
            elevated=lambda: False,
            run_elevated=self.run_elevated,
            system_folder=lambda: "/windows/system32",
            sid=lambda: SID,
            account_sid=self.account_sid,
            processes=self.processes,
            service_path=lambda: "",
            winget=lambda: None,
            run=self.run,
            rcm=self.rcm,
            ask_code=lambda: "ABCDE-FGHJK\n",
            ask=self.ask,
            discover=lambda: [],
            registry=lambda: self.registry,
            announce=lambda: None,
            task_there=lambda label: (self.task is not None) if self.task_known else None,
            task_xml=self.task_xml,
            hold=self.hold,
            worker_state=self.worker_state,
            hello=lambda server, cfg: self.verdicts.get(server, "ok"),
            token_rejected=lambda cfg: self.rejected,
            clock=lambda: self.now,
            sleep=self.sleep,
        )

    def install(self, *argv: str) -> int:
        self.out.truncate(0)
        self.out.seek(0)
        return worker_install.main(list(argv), self.world)

    @property
    def said(self) -> str:
        return self.out.getvalue()

    # 바깥

    def sleep(self, seconds: float) -> None:
        assert seconds > 0
        self.now += seconds

    def account_sid(self, name: str) -> str:
        if name.casefold() == r"pc\me":
            return SID
        raise OSError(1332, "no such account")

    def processes(self) -> list[Process]:
        if self.process_error:
            raise self.process_error
        me = Process(os.getpid(), 900001, self.own_path, 20)
        return [me, Process(900001, 900000, str(self.python), 19), *self.others]

    def run(self, program: str, arguments: str) -> int:
        self.ran.append((program, arguments))
        if "/Run" in arguments and self.run_code == 0:
            self.started = self.now
        return self.run_code

    def ask(self, question: str) -> str | None:
        self.asked.append(question)
        return self.reply

    @contextlib.contextmanager
    def hold(self, path: Path):
        self.before_hold()
        data = path.read_bytes()
        self.held = True
        yield data, str(path)
        self.held = False

    def run_elevated(self, program: str, arguments: str) -> int:
        self.elevated_calls.append((program, arguments))
        assert self.held or "/Create" not in arguments
        if self.elevated_error:
            raise self.elevated_error
        words = core.split_arguments(arguments)
        if self.elevated_code == 0:
            if words[0] == "/Create":
                self.task = Path(words[words.index("/XML") + 1]).read_bytes().decode("utf-16")
            self.started = self.now
        return self.elevated_code

    def task_xml(self, label: str) -> str | None:
        assert label == LABEL
        return self.task and self.change_task(self.task)

    def worker_state(self, cfg) -> SimpleNamespace:
        up = self.started is not None and self.registers_after is not None
        if up and self.now >= self.started + self.registers_after:
            return SimpleNamespace(state="ok", text="the worker is registered")
        return SimpleNamespace(state="warn", text="no paired worker has run yet")

    def write_config(self, pool="windows", lanes=1, server=SERVER, secret=PAIR_SECRET) -> None:
        text = f'server = "{server}"\npool = "{pool}"\nlanes = {lanes}\ntoken = "{TOKEN}"\n'
        text += f'name = "pc"\npair_secret = "{secret}"\n' if secret else ""
        self.config.parent.mkdir(parents=True, exist_ok=True)
        if sys.platform == "win32":
            winfiles.write_private(self.config, text.encode())
        else:
            self.config.write_text(text)
            self.config.chmod(0o600)

    def write_task(self, python: Path | None = None) -> bytes:
        data = core.task_xml(
            command=str((python or self.python).with_name("pythonw.exe")),
            arguments=core.keeper_arguments(self.config),
            user=SID,
            label=LABEL,
        )
        self.staged.parent.mkdir(parents=True, exist_ok=True)
        self.staged.write_bytes(data)
        return data

    def rcm(self, python, argv, answer, on_line) -> int:
        """`rcm setup` 이 하는 일: 코드를 보이고, 승인되면 `worker.toml` 과 작업 XML 을 쓴다."""
        assert python == str(self.python)
        self.rcm_calls.append(list(argv))
        self.answers.append(answer)
        args = setup.build_parser().parse_args(argv[1:])  # 지금 파서에 있는 플래그다
        assert argv[0] == "setup" and args.role == "worker"
        assert not self.config.exists()
        assert not self.staged.exists() or args.force == ["service"]
        if args.knock:
            on_line("this machine: pc · other · rcm 0.15.1 · asks to be a worker")
            on_line(
                "code: ABCDE-FGHJK  — type it on the coordinator's web page (Nearby tab), next to "
                "pc · 0a1b2c"
            )
            on_line("waiting for a coordinator to connect this machine (Ctrl-C to stop) — asking")
        pool = self.pool_on_page.pop(0) if len(self.pool_on_page) > 1 else self.pool_on_page[0]
        if self.role_on_page != "worker":
            on_line(f"paired with {SERVER} as 'pc' · client")
            return 0
        if args.pool is not None and args.pool != pool:
            on_line(f"rcm: --pool {args.pool} differs from the coordinator's pool '{pool}' — none")
            return 2
        self.write_config(pool=pool, lanes=args.lanes)
        self.write_task()
        on_line(f"paired with {SERVER} as 'pc' · pool {pool}")
        on_line("next — register the boot task yourself (setup registers nothing).")
        return 0

    def done(self) -> None:
        """설치를 마친 컴퓨터."""
        assert self.install("--server", SERVER) == 0, self.said
        assert self.config.is_file() and self.task
        self.elevated_calls.clear()
        self.rcm_calls.clear()


@pytest.fixture
def pc(tmp_path, monkeypatch) -> Computer:
    return Computer(tmp_path, monkeypatch)


def files(root: Path) -> dict[str, bytes]:
    return {str(p.relative_to(root)): p.read_bytes() for p in root.rglob("*") if p.is_file()}


def test_a_new_computer_ends_with_a_registered_worker(pc):
    assert pc.install("--server", SERVER) == 0, pc.said
    assert len(pc.rcm_calls) == 1
    (argv,) = pc.rcm_calls
    assert argv[argv.index("--lanes") + 1] == "1" and "--knock" in argv
    assert (pc.root / "bin" / "rcm.exe").read_bytes() == b"rcm.exe"
    facts = core.task_facts(pc.task)
    assert (facts.user, facts.run_level) == (SID, "LeastPrivilege")
    assert facts.command == str(pc.python.with_name("pythonw.exe"))
    assert facts.arguments[-1] == str(pc.config)
    assert f"{SERVER}/#/nearby" in pc.said and "ABCDE-FGHJK" in pc.said and "0a1b2c" in pc.said
    # 사람이 칠 등록 줄은 보이지 않는다. 이 설치가 한다
    assert "register the boot task yourself" not in pc.said
    assert "This computer is a worker" in pc.said


def test_nw111_a_second_run_pairs_registers_and_elevates_nothing(pc, tmp_path):
    pc.done()
    before = files(tmp_path)
    assert pc.install("--server", SERVER) == 0, pc.said
    assert (pc.rcm_calls, pc.elevated_calls, pc.ran) == ([], [], [])
    assert files(tmp_path) == before
    assert pc.registry.writes == 1  # 첫 실행의 것


def test_nw112_a_refused_prompt_keeps_the_pairing_and_gives_the_line(pc):
    pc.elevated_error = OSError(0, "cancelled")
    pc.elevated_error.winerror = winapi.ERROR_CANCELLED
    assert pc.install("--server", SERVER) == 1
    assert pc.config.is_file() and pc.task is None
    lines = [line.strip() for line in pc.said.splitlines()]
    where = lines.index(core.task_lines(LABEL, pc.staged)["register"])
    assert "administrator's PowerShell" in lines[where - 1]
    assert "This computer is a worker" not in pc.said


def test_nw113_the_next_run_goes_on_at_the_registration(pc):
    pc.elevated_error = OSError("no")
    assert pc.install("--server", SERVER) == 1
    pc.elevated_error = None
    paired = pc.config.read_bytes()
    assert pc.install("--server", SERVER) == 0, pc.said
    assert len(pc.rcm_calls) == 1  # 첫 실행의 것
    assert pc.config.read_bytes() == paired
    assert len(pc.elevated_calls) == 2


def test_nw114_the_path_of_the_account_keeps_its_words(pc):
    pc.registry.value = r"%USERPROFILE%\bin;C:\tools;"
    assert pc.install("--server", SERVER) == 0, pc.said
    folder = str(pc.root / "bin")
    assert pc.registry.value == rf"%USERPROFILE%\bin;C:\tools;{folder}"
    assert pc.registry.kind == Registry.REG_EXPAND_SZ


@pytest.mark.parametrize(("value", "joined"), [(None, "{0}"), ("", "{0}"), ("C:\\x", "C:\\x;{0}")])
def test_the_path_may_be_missing_or_empty(pc, value, joined):
    pc.registry.value = value
    assert worker_install.add_to_path(pc.world, pc.root / "bin")
    assert pc.registry.value == joined.format(pc.root / "bin")


def test_a_folder_that_is_on_the_path_is_not_added_again(pc):
    pc.registry.value = r'C:\a;"c:\users\ME\bin\"'
    assert not worker_install.add_to_path(pc.world, Path(r"C:\Users\me\bin"))
    assert pc.registry.writes == 0


def test_a_path_that_cannot_be_written_is_a_warning(pc):
    pc.registry = Registry(7, Registry.REG_DWORD)
    assert pc.install("--server", SERVER) == 0
    assert "warning: rcm could not be put on the Path" in pc.said and pc.registry.value == 7


@pytest.mark.parametrize("answer", [True, OSError("cannot tell")], ids=["elevated", "unknown"])
def test_nw115_an_elevated_window_makes_nothing(pc, tmp_path, answer):
    def elevated() -> bool:
        if isinstance(answer, OSError):
            raise answer
        return answer

    pc.world.elevated = elevated
    before = files(tmp_path)
    assert pc.install("--server", SERVER) == 2
    assert "ordinary window" in pc.said
    assert files(tmp_path) == before
    assert (pc.rcm_calls, pc.elevated_calls, pc.registry.writes) == ([], [], 0)


def test_nw125_pair_without_a_server_makes_nothing(pc, tmp_path):
    before = files(tmp_path)
    assert pc.install("--pair") == 2
    assert "-Server" in pc.said and files(tmp_path) == before and pc.rcm_calls == []


def test_nw116_no_secret_is_shown_or_put_on_a_command_line(pc):
    assert pc.install("--server", SERVER) == 0
    assert pc.config.is_file()
    assert TOKEN in pc.config.read_text("utf-8") and PAIR_SECRET in pc.config.read_text("utf-8")
    for text in (pc.said, repr(pc.elevated_calls), repr(pc.rcm_calls), repr(pc.ran)):
        assert TOKEN not in text and PAIR_SECRET not in text


def test_nw116_with_the_real_setup_and_a_coordinator(pc, monkeypatch):
    """진짜 `rcm setup --knock` 이 가짜 코디네이터와 짝짓고, 그 줄을 설치가 읽는다."""
    import test_setup_knock as knock

    for name in ("RCM_CONFIG", "RCM_SERVER", "RCM_TOKEN", "RCM_WORKER_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    made = []

    def rcm(python, argv, answer, on_line) -> int:
        code = setup.run(setup.build_parser().parse_args(argv[1:]), fake.world)
        for line in fake.text.splitlines():
            on_line(line)
        return code

    fake = knock.Fake(
        platform="win32",
        base_prefix=r"C:\Program Files\Python312",
        task_user=lambda: SID,
        pythonw=lambda: str(pc.python.with_name("pythonw.exe")),
    )
    server = knock.KnockServer(fake, pool="windows")
    try:
        pc.world.rcm = rcm
        code = pc.install("--server", server.url)
        made = [server.coord.token, server.coord.pair_secret]
        assert code == 0, pc.said
    finally:
        server.close()
    assert all(secret in pc.config.read_text("utf-8") for secret in made)
    for text in (pc.said, repr(pc.elevated_calls)):
        assert not any(secret in text for secret in made)
    assert "1. Open this page:" in pc.said and fake.code() in pc.said
    assert "register the boot task yourself" not in pc.said
    # setup 이 쓴 XML 을 그대로 등록했다
    assert pc.task.encode("utf-16-le") == pc.staged.read_bytes()[2:]


def test_nw118_only_schtasks_is_elevated_and_once(pc):
    assert pc.install("--server", SERVER) == 0
    assert len(pc.elevated_calls) == 1
    ((program, arguments),) = pc.elevated_calls
    assert Path(program) == Path("/windows/system32/schtasks.exe")
    assert core.split_arguments(arguments) == ("/Create", "/TN", LABEL, "/XML", str(pc.staged))


def test_nw119_a_worker_that_does_not_register_is_not_done(pc):
    pc.registers_after = None
    log = core.keeper_log(pc.profile)
    log.parent.mkdir(parents=True)
    log.write_text("".join(f"line {i}\n" for i in range(50)) + "cannot reach the server\n")
    assert pc.install("--server", SERVER) == 1
    assert str(log) in pc.said and "cannot reach the server" in pc.said
    assert "line 49" in pc.said and "line 0\n" not in pc.said
    assert "This computer is a worker" not in pc.said
    assert pc.now == worker_install.REGISTERED_SECONDS


def test_nw119_a_missing_log_is_said(pc):
    pc.registers_after = None
    assert pc.install("--server", SERVER) == 1
    assert "there is no such file yet" in pc.said


CHANGED = {
    "account": (SID, "S-1-5-21-1-2-3-1002"),
    "rights": ("LeastPrivilege", "HighestAvailable"),
    "program": ("pythonw.exe", "other.exe"),
    "arguments": ("worker.toml", "other.toml"),
}


@pytest.mark.parametrize("what", CHANGED)
@pytest.mark.parametrize("when", ["nw128 read back", "nw129 there before"])
def test_nw128_nw129_another_task_is_refused(pc, what, when):
    old, new = CHANGED[what]
    if when.startswith("nw129"):
        pc.write_config()
        pc.task = pc.write_task().decode("utf-16").replace(old, new)
        before = pc.task
    else:
        pc.change_task = lambda xml: xml.replace(old, new)
    assert pc.install("--server", SERVER) == 1
    lines = [line.strip() for line in pc.said.splitlines()]
    task = core.task_lines(LABEL, pc.staged)
    assert lines.index(task["end"]) < lines.index(task["delete"])
    assert "This computer is a worker" not in pc.said
    if when.startswith("nw129"):
        assert pc.task == before and pc.elevated_calls == [] and pc.ran == []


@pytest.mark.parametrize("user", [r"PC\me", SID.lower(), f" {SID} "])
def test_the_same_account_by_another_name_is_the_same_task(pc, user):
    pc.change_task = lambda xml: xml.replace(SID, user)
    assert pc.install("--server", SERVER) == 0, pc.said


def test_a_task_that_cannot_be_read_back_is_not_done(pc):
    pc.change_task = lambda xml: None
    assert pc.install("--server", SERVER) == 1
    assert "cannot be read back" in pc.said


def test_an_unknown_task_state_never_registers(pc):
    pc.task_known = False
    assert pc.install("--server", SERVER) == 1
    assert pc.elevated_calls == []


def test_a_refused_registration_says_the_code(pc):
    pc.elevated_code = 5
    assert pc.install("--server", SERVER) == 1
    assert "schtasks ended with 5" in pc.said and pc.config.is_file()


def unknown(pc: Computer, how: str) -> None:
    if how == "query":
        pc.process_error = OSError("no snapshot")
    else:
        pc.own_path = None


@pytest.mark.parametrize("how", ["query", "own path"])
def test_nw130_an_unknown_answer_counts_as_running(pc, how):
    pc.done()
    program, task = pc.root / "bin" / "rcm.exe", pc.task
    program.write_bytes(b"older")
    unknown(pc, how)
    assert pc.install("--server", SERVER) == 0, pc.said
    assert program.read_bytes() == b"older" and str(program) in pc.said
    assert pc.task == task and pc.elevated_calls == [] and pc.ran == []


def test_a_running_rcm_keeps_its_launcher_and_an_idle_one_is_replaced(pc):
    pc.done()
    program = pc.root / "bin" / "rcm.exe"
    program.write_bytes(b"older")
    pc.others = [Process(77, 4, str(pc.python).upper(), 5)]
    assert pc.install("--server", SERVER) == 0
    assert program.read_bytes() == b"older"
    pc.others = [Process(77, 4, None, 5), Process(78, 4, str(pc.root / "venv2" / "python.exe"), 5)]
    assert pc.install("--server", SERVER) == 0
    assert program.read_bytes() == b"rcm.exe"


def test_the_installation_and_its_parents_do_not_count(pc):
    found = worker_install.running(pc.root / "venv", pc.world)
    assert found == []
    # 부모의 번호를 나중에 뜬 다른 프로세스가 받았다. 그것은 조상이 아니다
    late = Process(900000, 4, str(pc.python), 30)
    pc.others = [late]
    assert worker_install.running(pc.root / "venv", pc.world) == [late]


def test_a_task_somebody_ended_is_started_again(pc):
    """멈춘 뒤 다시 실행하라는 안내를 따른 컴퓨터: 작업은 맞고 워커만 없다."""
    pc.done()
    pc.started = None
    assert pc.install("--server", SERVER) == 0, pc.said
    assert [core.split_arguments(a) for _, a in pc.ran] == [("/Run", "/TN", LABEL)]
    assert pc.elevated_calls == []
    pc.started, pc.run_code = None, 1  # 보통 창에서는 시작할 수 없다
    assert pc.install("--server", SERVER) == 0, pc.said
    assert [core.split_arguments(a)[0] for _, a in pc.elevated_calls] == ["/Run"]


def test_a_worker_in_a_terminal_is_not_pushed_out_by_the_task(pc):
    pc.write_config()
    pc.started, pc.now = 0.0, 100.0
    assert pc.install("--server", SERVER) == 1
    assert "Ctrl-C" in pc.said and pc.elevated_calls == []


def test_nw132_other_lanes_are_said_and_not_written(pc):
    pc.done()
    before = pc.config.read_bytes()
    assert pc.install("--server", SERVER, "--lanes", "4", "--pool", "other") == 0
    assert pc.config.read_bytes() == before
    assert "-Lanes 4 was not applied" in pc.said and "-Pool other was not applied" in pc.said
    assert pc.install("--server", SERVER, "--lanes", "1") == 0
    assert "not applied" not in pc.said


def test_the_given_lanes_go_to_a_new_worker(pc):
    assert pc.install("--server", SERVER, "--lanes", "3") == 0
    assert "lanes = 3" in pc.config.read_text("utf-8")


def test_another_pool_on_the_page_gives_a_new_code(pc):
    pc.pool_on_page = ["default", "default", "windows"]
    assert pc.install("--server", SERVER) == 0, pc.said
    assert len(pc.rcm_calls) == 3 and 'pool = "windows"' in pc.config.read_text("utf-8")


def test_a_pool_that_stays_wrong_never_starts_a_worker(pc):
    pc.pool_on_page = ["default"]
    assert pc.install("--server", SERVER) == 1
    assert len(pc.rcm_calls) == worker_install.PAIR_TRIES
    assert not pc.config.exists() and pc.elevated_calls == []


def test_a_client_is_not_a_worker(pc):
    pc.role_on_page = "client"
    assert pc.install("--server", SERVER) == 1
    assert "not as a worker" in pc.said and pc.elevated_calls == []


def test_a_typed_code_goes_through_standard_input_only(pc):
    pc.pool_on_page = ["anything"]  # 풀은 코디네이터의 창이 정했다
    assert pc.install("--pair", "--server", SERVER) == 0, pc.said
    assert pc.answers == ["ABCDE-FGHJK"]
    assert "ABCDE" not in repr(pc.rcm_calls) and "--pool" not in pc.rcm_calls[0]


FOUND = SimpleNamespace(name="mini", address="http://192.0.2.66:8787", version="0.15.1")


def test_a_coordinator_that_was_found_is_used_after_a_yes(pc):
    """망의 답은 누구나 낼 수 있다. 이름과 주소를 보이고 한 번 묻고, 관리자 토큰을 넣을 곳으로는
    그 주소를 보이지 않는다."""
    pc.world.discover = lambda: [FOUND]
    assert pc.install() == 0, pc.said
    assert len(pc.asked) == 1 and pc.rcm_calls[0][-2:] == ["--server", FOUND.address]
    before, _, screen = pc.said.partition("CONNECT THIS COMPUTER")
    assert f"mini   {FOUND.address}" in before
    screen = screen.partition("Waiting for the connection")[0]
    assert "rcm page you already use" in screen and "Nearby" in screen
    assert "192.0.2.66" not in screen and "http" not in screen and "mini" not in screen


@pytest.mark.parametrize("reply", ["", "n", "no", "maybe", None])
def test_a_coordinator_that_was_found_is_not_used_without_a_yes(pc, reply):
    pc.world.discover = lambda: [FOUND]
    pc.reply = reply
    assert pc.install() == 2
    assert "-Server" in pc.said and "CONNECT THIS COMPUTER" not in pc.said
    assert (pc.rcm_calls, pc.elevated_calls) == ([], []) and not pc.config.exists()


@pytest.mark.parametrize("extra", ["a" * 200, "\u202e", "\x1b[2K"], ids=["long", "bidi", "escape"])
def test_an_address_that_cannot_be_shown_as_it_is_is_not_asked_about(pc, extra):
    """보인 글과 쓰는 글이 다르면 사람이 다른 주소에 예라고 답한다."""
    odd = SimpleNamespace(name="mini", address=f"http://mini{extra}:8787", version="0.15.1")
    pc.world.discover = lambda: [odd]
    assert pc.install() == 2
    assert pc.asked == [] and pc.rcm_calls == [] and "-Server" in pc.said


def test_a_program_that_does_not_end_is_given_up(monkeypatch):
    def run(command, *, timeout=None, **_):
        if timeout is None:
            return subprocess.CompletedProcess(command, 0)
        raise subprocess.TimeoutExpired(command, timeout)

    monkeypatch.setattr(worker_install.subprocess, "run", run)
    assert worker_install._run("winget.exe", "install") is None


def test_several_answers_are_not_chosen_from(pc):
    pc.world.discover = lambda: [FOUND, FOUND]
    assert pc.install() == 0, pc.said
    assert "--server" not in pc.rcm_calls[0] and "several coordinators" in pc.said
    assert pc.asked == [] and "192.0.2.66" not in pc.said


def test_what_answers_on_the_network_never_replaces_a_pairing(pc):
    """짝지은 컴퓨터는 망에 묻지 않는다. 주소를 줘도 다른 서버면 파일이 그대로다."""
    pc.done()
    before = pc.config.read_bytes()
    pc.world.discover = lambda: pytest.fail("looked on the network")
    assert pc.install() == 0, pc.said
    pc.verdicts[FOUND.address] = "mismatch"
    assert pc.install("--server", FOUND.address) == 1
    assert pc.config.read_bytes() == before and pc.rcm_calls == []


def test_a_question_without_a_terminal_has_no_answer(monkeypatch):
    monkeypatch.setattr(sys, "stdin", io.StringIO("y\n"))
    assert World().ask("? ") is None


@pytest.mark.parametrize(
    ("change", "said"),
    [
        (lambda pc: pc.write_config(secret=None), "not paired"),
        (lambda pc: pc.verdicts.update({SERVER: "mismatch"}), "is not the coordinator"),
        (lambda pc: setattr(pc, "rejected", True), "rejected the token"),
    ],
    ids=["no pairing", "another server", "revoked"],
)
def test_a_pairing_that_does_not_fit_is_kept_and_named(pc, change, said):
    pc.write_config()
    change(pc)
    before = pc.config.read_bytes()
    assert pc.install("--server", SERVER) == 1
    assert said in pc.said and "--force config" in pc.said
    assert pc.config.read_bytes() == before
    assert (pc.rcm_calls, pc.elevated_calls) == ([], [])


def test_the_line_that_pairs_anew_is_one_the_setup_knows(pc):
    pc.write_config(secret=None)
    pc.write_task()
    pc.install()
    (line,) = [x for x in pc.said.splitlines() if "--force config" in x]
    args = setup.build_parser().parse_args(line.split(" setup ")[1].split())
    assert (args.role, args.knock, args.force) == ("worker", True, ["config", "service"])


def test_a_worker_of_another_coordinator_is_not_taken_over(pc):
    other = "http://192.0.2.99:8787"
    pc.done()
    pc.verdicts[other] = "mismatch"
    assert pc.install("--server", other) == 1
    assert f"belongs to {SERVER}, not to {other}" in pc.said
    pc.verdicts[other] = "ok"  # 같은 코디네이터의 다른 주소
    assert pc.install("--server", other) == 0


def test_a_silent_coordinator_is_not_a_reason_to_pair_again(pc):
    pc.write_config()
    pc.verdicts[SERVER] = "unavailable"
    pc.rejected = True  # 묻지도 않는다
    assert pc.install() == 0, pc.said
    assert "gives no proof now" in pc.said


def test_the_task_file_of_an_older_python_is_moved_aside(pc, tmp_path):
    pc.write_config()
    old = pc.write_task(tmp_path / "old" / "python.exe")
    assert pc.install("--server", SERVER) == 0, pc.said
    assert pc.staged.with_name(f"{LABEL}.xml.old").read_bytes() == old
    assert core.task_facts(pc.task).command == str(pc.python.with_name("pythonw.exe"))


def test_a_left_task_file_is_compared_to_the_letter(pc):
    """계정 · 프로그램 · 인자는 같고 명령이 하나 더 든 파일. 그대로 등록하면 그 명령도 돈다."""
    pc.write_config()
    text = pc.write_task().decode("utf-16")
    extra = text.replace("</Actions>", "<Exec><Command>other.exe</Command></Exec></Actions>")
    assert extra != text
    one, two = core.task_facts(extra), core.task_facts(text)
    assert (one.user, one.command, one.arguments) == (two.user, two.command, two.arguments)
    pc.staged.write_bytes(extra.encode("utf-16"))
    assert pc.install("--server", SERVER) == 0, pc.said
    assert pc.task == text and "other.exe" not in pc.staged.read_bytes().decode("utf-16")


@pytest.mark.parametrize("how", ["changed", "gone"])
def test_a_task_file_changed_before_the_prompt_is_never_registered(pc, how):
    """다른 프로그램이 이 설치가 쓴 XML 을 승인 창 전에 바꾼다."""

    def other_program() -> None:
        if how == "gone":
            pc.staged.unlink()
        else:
            text = pc.staged.read_bytes().decode("utf-16")
            changed = text.replace("LeastPrivilege", "HighestAvailable")
            pc.staged.write_bytes(changed.encode("utf-16"))

    pc.before_hold = other_program
    assert pc.install("--server", SERVER) == 1
    assert pc.elevated_calls == [] and pc.task is None
    assert "no administrator rights were asked for" in pc.said
    # 바뀐 파일을 손으로 등록하라고 하지 않는다
    assert "/Create" not in pc.said and "This computer is a worker" not in pc.said


def test_the_task_file_is_written_again_when_it_is_gone(pc):
    pc.write_config()
    assert pc.install("--server", SERVER) == 0, pc.said
    assert core.task_facts(pc.staged.read_bytes()).user == SID


def test_git_is_installed_for_this_account_and_its_absence_is_no_failure(pc, tmp_path):
    pc.world.winget = lambda: "/apps/winget.exe"
    assert pc.install("--server", SERVER) == 0
    ((program, arguments),) = pc.ran
    assert program == "/apps/winget.exe" and "--id Git.Git" in arguments
    assert "--scope user" in arguments
    assert "warning: there is no git" in pc.said
    if sys.platform == "win32":
        (tmp_path / "git.exe").write_bytes(b"")
        pc.world.service_path = lambda: str(tmp_path)
        assert pc.install("--server", SERVER) == 0
        assert len(pc.ran) == 1 and "git is there" in pc.said


def test_ctrl_c_says_how_to_go_on(pc):
    def stop(*a):
        raise KeyboardInterrupt

    pc.world.rcm = stop
    assert pc.install("--server", SERVER) == 1
    assert "goes on from here" in pc.said


def test_it_is_only_for_windows(pc):
    pc.world.windows = False
    assert pc.install() == 2


@pytest.mark.parametrize("argv", [["--lanes", "0"], ["--lanes", "65"], ["--server", "ftp://x"]])
def test_a_wrong_option_is_usage(pc, argv):
    assert pc.install(*argv) == 2 and pc.rcm_calls == []


def test_the_real_questions_to_the_coordinator(pc):
    """`World` 의 진짜 `hello` · `token_rejected` · `worker_state` 를 루프백 서버와 파일로."""
    paired, other, server = Coordinator(), Coordinator(), Recorder()
    ask = World()
    try:
        pc.write_config(server=server.url, secret=paired.pair_secret)
        cfg = worker_install.load(pc.config)
        assert ask.hello(server.url, cfg) not in ("ok", "mismatch")  # 짝짓기를 모르는 서버
        server.routes[("POST", "/pair/hello")] = other.hello_route()
        assert ask.hello(server.url, cfg) == "mismatch"
        server.routes[("POST", "/pair/hello")] = paired.hello_route()
        assert ask.hello(server.url, cfg) == "ok"
        server.routes[("GET", "/api/whoami")] = lambda rec, seen: jbody(200, {"name": "pc"})
        assert ask.token_rejected(cfg) is False
        server.routes[("GET", "/api/whoami")] = lambda rec, seen: jbody(401, {"error": "no"})
        assert ask.token_rejected(cfg) is False  # 증명이 없는 거절
        server.routes[("GET", "/api/whoami")] = lambda rec, seen: paired.reject(
            seen, 401, {"error": "no"}
        )
        assert ask.token_rejected(cfg) is True
    finally:
        server.close()
    assert ask.hello(server.url, cfg) not in ("ok", "mismatch")
    assert ask.token_rejected(cfg) is False  # 답이 없다

    assert ask.worker_state(cfg).state != "ok"
    assert pc.profile in cfg.data_path.parents
    ended = subprocess.Popen([sys.executable, "-c", ""])
    ended.wait(timeout=20)
    for pid, want in ((os.getpid(), True), (ended.pid, False)):  # 끝난 워커의 파일은 남아 있다
        state = PairStateWriter(cfg.data_path, cfg.pair_id, pid=pid)
        state.start(thread=False)
        assert ask.worker_state(cfg).state != "ok"  # 떴지만 아직 등록되지 않았다
        state.update(server_identity="verified", dialed=cfg.server)
        state.registered()
        state.tick()
        assert (ask.worker_state(cfg).state == "ok") is want


# ── 진짜 Windows ─────────────────────────────────────────────────────────────


@windows_only
def test_the_account_is_the_same_by_name_and_by_sid():
    me = subprocess.run(["whoami"], capture_output=True, text=True, check=True).stdout.strip()
    assert winapi.account_sid(me) == winapi.user_sid()
    with pytest.raises(OSError):
        winapi.account_sid("no-such-account-of-rcm-tests")


@windows_only
def test_elevation_is_what_the_system_says():
    """관리자 묶음이 토큰에서 켜져 있으면 승격된 것이다(`net session` 은 그때만 된다)."""
    import ctypes

    assert winapi.is_elevated() is bool(ctypes.windll.shell32.IsUserAnAdmin())


@windows_only
def test_a_real_child_of_the_folder_is_seen_and_this_process_is_not(tmp_path):
    """venv 의 실행기는 venv 의 `python.exe` 이고 진짜 Python 은 그 자식이다. 실행기가 보인다."""
    venv = Path(sys.prefix)
    if venv == Path(sys.base_prefix):
        pytest.skip("not in a virtual environment")
    before = {p.pid for p in worker_install.running(venv, World()) or []}
    child = subprocess.Popen(
        [sys.executable, "-c", "input()"], stdin=subprocess.PIPE, stdout=subprocess.DEVNULL
    )
    try:
        now = worker_install.running(venv, World())
        assert now is not None and os.getpid() not in {p.pid for p in now}
        assert child.pid in {p.pid for p in now} - before
    finally:
        child.communicate(b"\n", timeout=20)
    assert worker_install.running(tmp_path, World()) == []


@windows_only
def test_the_shell_gives_the_exit_code_of_the_program():
    """승격하는 함수를 `open` 으로 부른다. 승격도 승인 창도 없다."""
    cmd = os.path.join(winapi.system_folder(), "cmd.exe")
    assert winapi.run_elevated(cmd, "/d /c exit 7", verb="open") == 7
    with pytest.raises(OSError) as e:
        winapi.run_elevated(cmd + ".missing", "", verb="open")
    assert winapi.error_code(e.value) == 2


#: 다른 프로세스가 해 보는 일. 되면 0, 막히면 winerror 로 끝난다
ATTEMPTS = {
    "write": "open(p, 'r+b')",
    "truncate": "open(p, 'wb')",
    "delete": "os.unlink(p)",
    "rename": "os.rename(p, p + '.x')",
    "replace": "open(p + '.n', 'wb').close(); os.replace(p + '.n', p)",
    "rename the folder": "os.rename(d, d + '.x')",
    "rename the folder above": "os.rename(os.path.dirname(d), os.path.dirname(d) + '.x')",
}


@windows_only
def test_a_held_file_cannot_be_changed_by_another_process(tmp_path):
    path = tmp_path / "config" / "service" / "task.xml"
    path.parent.mkdir(parents=True)
    path.write_bytes(b"the task")

    def other(what: str) -> int:
        code = "import os, sys; p = sys.argv[1]; d = os.path.dirname(p)\n"
        code += f"try:\n    {ATTEMPTS[what]}\nexcept OSError as e:\n    sys.exit(e.winerror or 1)"
        return subprocess.run([sys.executable, "-c", code, str(path)], check=False).returncode

    with World().hold(path) as (data, place):
        assert data == b"the task"
        assert os.path.samefile(place, path)
        got = {what: other(what) for what in ATTEMPTS}
        assert all(got.values()), got
        assert path.read_bytes() == b"the task"  # 여느 프로그램처럼 읽는 것은 된다
    assert other("rename the folder above") == 0  # 놓으면 된다. 막은 것이 쥔 손이다


@windows_only
def test_a_file_somebody_can_write_is_not_held(tmp_path):
    path = tmp_path / "task.xml"
    path.write_bytes(b"the task")
    with open(path, "r+b"), pytest.raises(OSError) as e, World().hold(path):
        pytest.fail("held")
    assert winapi.error_code(e.value) == 32


@windows_only
def test_the_held_path_goes_through_no_junction(tmp_path):
    """정션은 파일을 쥔 채로도 다른 폴더로 돌릴 수 있다."""
    real = tmp_path / "real"
    real.mkdir()
    (real / "task.xml").write_bytes(b"x")
    link = tmp_path / "link"
    subprocess.run(["cmd", "/c", "mklink", "/J", link, real], capture_output=True, check=True)
    try:
        with World().hold(link / "task.xml") as (_, place):
            assert Path(place).parent.name == "real"
    finally:
        os.rmdir(link)


@windows_only
def test_schtasks_reads_a_held_file(tmp_path):
    """진짜 `schtasks.exe` 가 쥔 파일을 열어 읽는다. 작업이 아닌 XML 이라 등록될 것이 없다. 아무와도
    나누지 않고 연 파일에는 다른 말을 한다."""
    path = tmp_path / "nothing.xml"
    path.write_bytes("\ufeff<Nothing/>".encode("utf-16-le"))
    program = os.path.join(winapi.system_folder(), "schtasks.exe")

    def ask() -> bytes:
        done = subprocess.run(
            [program, "/Create", "/TN", "no-such-task-of-rcm-tests", "/XML", str(path)],
            stdin=subprocess.DEVNULL,
            capture_output=True,
            check=False,
        )
        assert done.returncode != 0
        return done.stdout + done.stderr

    free = ask()
    assert b"Nothing" in free
    with World().hold(path):
        assert ask() == free
    fd = winapi._create_file(path, 3, 0, None)
    try:
        assert b"Nothing" not in ask()
    finally:
        os.close(fd)


@windows_only
def test_the_xml_of_a_real_task_is_read_without_changing_it():
    """읽기만 한다. 명령이 있는 Windows 자신의 작업이다."""
    found = worker_install._task_xml(r"\Microsoft\Windows\Defrag\ScheduledDefrag")
    if found is None:
        pytest.skip("this Windows has no such task")
    assert "defrag" in core.task_facts(found).command.casefold()
    assert worker_install._task_xml("no-such-task-of-rcm-tests") is None


@windows_only
def test_a_child_gets_the_code_on_standard_input_and_its_lines_come_back(tmp_path, monkeypatch):
    """`rcm` 자리에 작은 모듈을 두고 진짜 파이프로 주고받는다."""
    package = tmp_path / "remote_ci_monitor"
    package.mkdir()
    (package / "__init__.py").write_text("")
    (package / "cli.py").write_text(
        "import sys\nprint(sys.argv[1:])\nprint('한 · —', input(), file=sys.stderr)\nsys.exit(3)\n",
        encoding="utf-8",
    )
    real = subprocess.Popen

    def popen(argv, **kw):  # `-I` 는 PYTHONPATH 를 안 본다. 이 시험만 폴더를 더한다
        assert argv[1] == "-I" and "ABCDE" not in repr(argv)
        code = f"import sys, runpy; sys.path.insert(0, {str(tmp_path)!r}); del sys.argv[0]; "
        code += "runpy.run_module('remote_ci_monitor.cli', run_name='__main__')"
        return real([argv[0], "-I", "-u", "-X", "utf8", "-c", code, "cli", *argv[7:]], **kw)

    monkeypatch.setattr(subprocess, "Popen", popen)
    lines: list[str] = []
    assert worker_install._rcm(sys.executable, ["setup", "--pair"], "ABCDE", lines.append) == 3
    assert "한 · — ABCDE" in lines


# ── 진짜 PowerShell ──────────────────────────────────────────────────────────


@needs_powershell
def test_the_parser_of_powershell_takes_the_script():
    quoted = str(SCRIPT).replace("'", "''")
    r = run_ps(
        "-Command",
        "$e = $null; $t = $null; $null = [Management.Automation.Language.Parser]::ParseFile("
        f"'{quoted}', [ref]$t, [ref]$e); foreach ($x in $e) {{ $x.ToString() }}; "
        "'errors=' + @($e).Count",
    )
    assert r.stdout.split()[-1:] == ["errors=0"], (r.stdout, r.stderr)


def run_script(tmp_path: Path, *argv: str):
    """스크립트를 통째로. 폴더는 임시 폴더를 가리킨다."""
    words = ["-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), *argv]
    return run_ps(*words, more={"LOCALAPPDATA": str(tmp_path / "local")})


@windows_only
@pytest.mark.parametrize(
    ("argv", "said"),
    [
        (["-Pair"], "-Server"),
        (["-Lanes", "0"], "-Lanes"),
        (["-Server", "http://x/y z"], "-Server"),
        (["-Pool", "a b"], "-Pool"),
        (["-Wheel", "nothing.whl"], "nothing.whl"),
    ],
    ids=lambda v: v if isinstance(v, str) else None,
)
def test_nw125_wrong_use_ends_with_2_and_makes_no_file(tmp_path, argv, said):
    r = run_script(tmp_path, *argv)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert said in r.stderr
    assert list(tmp_path.rglob("*")) == []


#: 진짜 rcm 대신 깔리는 것. `version` 에 답하고, 뒤 절반은 받은 인자를 적는다
STUB_CLI = """\
import json, sys
from . import __version__
if sys.argv[1:] == ["--no-follow", "version", "--json"]:
    print(json.dumps({"version": __version__, "follow": {"installed": __version__}}))
elif sys.argv[1:] == ["version", "--json"]:  # 따라간 버전이 대신 답한다
    print(json.dumps({"version": "98.0.0", "follow": {"installed": "98.0.0"}}))
else:
    sys.exit(9)
"""
STUB_INSTALL = """\
import pathlib, sys
pathlib.Path(sys.prefix, "called.txt").write_text(" ".join(sys.argv[1:]))
print("second half runs")
sys.exit(1 if "--pair" in sys.argv else 0)
"""


def wheel(folder: Path, version: str = __version__) -> Path:
    path = folder / f"remote_ci_monitor-{version}-py3-none-any.whl"
    info = f"remote_ci_monitor-{version}.dist-info"
    parts = {
        "remote_ci_monitor/__init__.py": f'__version__ = "{version}"\n',
        "remote_ci_monitor/cli.py": STUB_CLI,
        "remote_ci_monitor/win_installer_real.py": STUB_INSTALL,
        f"{info}/METADATA": f"Metadata-Version: 2.1\nName: remote-ci-monitor\nVersion: {version}\n",
        f"{info}/WHEEL": "Wheel-Version: 1.0\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
    }
    folder.mkdir(exist_ok=True)
    with zipfile.ZipFile(path, "w") as zf:
        for name, text in parts.items():
            zf.writestr(name, text)
        zf.writestr(f"{info}/RECORD", "".join(f"{n},,\n" for n in [*parts, f"{info}/RECORD"]))
    return path


class Release(http.server.BaseHTTPRequestHandler):
    """가짜 GitHub: 릴리스 하나와 그 wheel."""

    data = b""
    digest = ""

    def do_GET(self):  # noqa: N802 — http.server 의 이름
        name = f"remote_ci_monitor-{__version__}-py3-none-any.whl"
        if self.path == f"/api/v{__version__}":
            found = {"assets": [{"name": "other"}, {"name": name, "digest": self.digest}]}
            answer = json.dumps(found).encode()
        else:
            assert self.path == f"/files/v{__version__}/{name}"
            answer = self.data
        self.send_response(200)
        self.send_header("Content-Length", str(len(answer)))
        self.end_headers()
        self.wfile.write(answer)

    def log_message(self, *a):
        pass


@pytest.fixture
def github(tmp_path):
    handler = type("OneRelease", (Release,), {})
    handler.data = wheel(tmp_path / "release").read_bytes()
    handler.digest = "sha256:" + hashlib.sha256(handler.data).hexdigest()
    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    handler.url = f"http://127.0.0.1:{server.server_port}"
    yield handler
    server.shutdown()
    server.server_close()


def quote(value: object) -> str:
    return "'" + str(value).replace("'", "''") + "'"


def drive(tmp_path: Path, github, more: str = "", **given: object):
    """함수만 읽고 폴더와 바깥을 바꿔 `Invoke-Install` 을 돌린다. Python 은 진짜다."""
    base = Path(sys.base_prefix) / "python.exe"
    values = {
        "Version": __version__,
        "Wanted": given.get("Wheel") and Path(str(given["Wheel"])).name.split("-")[1],
        "Api": f"{github.url}/api",
        "Download": f"{github.url}/files",
        "TaskName": "no-such-task-of-rcm-tests",
        "Marker": "made-by-rcm-native-worker.txt",
        "WingetSeconds": 60,
        "Server": "",
        "Pool": "",
        "Wheel": "",
        "Root": tmp_path / "local" / "Programs" / "rcm",
        **given,
    }
    values["Wanted"] = values["Wanted"] or __version__
    lines = [f"${name} = {quote(value)}" for name, value in values.items()]
    lines += [
        re.search(r"(?s)\$WingetPython = .*?'\n\n", script())[0],
        "$Pair = $false",
        "$Lanes = 0",
        "$Role = ''",
        "$Uninstall = $false",
        r'$Venv = Join-Path $Root "versions\$Wanted\venv"',
        "$VenvPython = Join-Path $Venv 'Scripts\\python.exe'",
        "$ProgressPreference = 'SilentlyContinue'",
        "function Test-Elevated { return $false }",
        f"function Get-RegisteredPython {{ {quote(base)} }}",
        more,
        "try { Invoke-Install } catch { Stop-Install $_.Exception.Message }",
    ]
    return with_functions(tmp_path, "\n".join(lines), script=SCRIPT)


def venv_of(tmp_path: Path, version: str = __version__) -> Path:
    """판마다 자기 폴더다(M17 §4.7) — 새 판은 도는 판을 건드리지 않고 그 옆에 선다."""
    return tmp_path / "local" / "Programs" / "rcm" / "versions" / version / "venv"


def packages(tmp_path: Path, version: str = __version__) -> list[str]:
    found = venv_of(tmp_path, version).glob("Lib/site-packages/remote_ci_monitor*")
    return sorted(p.name for p in found)


@windows_only
@pytest.mark.slow  # venv 를 정말 만든다
def test_a_release_is_checked_installed_and_handed_on(tmp_path, github):
    r = drive(tmp_path, github, "$Lanes = 2", Server=SERVER, Pool="windows")
    assert r.returncode == 0, (r.stdout, r.stderr)
    called = (venv_of(tmp_path) / "called.txt").read_text()
    assert called == f"--server {SERVER} --lanes 2 --pool windows"
    assert f"rcm {__version__} is installed" in r.stdout and "second half runs" in r.stdout
    assert not (tmp_path / "local" / "Programs" / "rcm" / "download").exists()
    # 다시: 아무것도 받거나 깔지 않는다. 뒤 절반의 종료 코드가 그대로 나온다
    stamp = {p: p.stat().st_mtime_ns for p in venv_of(tmp_path).rglob("*.py")}
    r = drive(tmp_path, github, "$Pair = $true", Server=SERVER, Api="http://127.0.0.1:9/none")
    assert r.returncode == 1 and f"rcm {__version__} is there" in r.stdout, (r.stdout, r.stderr)
    assert stamp == {p: p.stat().st_mtime_ns for p in venv_of(tmp_path).rglob("*.py")}


@windows_only
@pytest.mark.parametrize("digest", ["sha256:" + "0" * 64, "", "md5:0"])
def test_nw110_a_wheel_with_another_checksum_is_not_installed(tmp_path, github, digest):
    github.digest = digest
    r = drive(tmp_path, github)
    assert r.returncode == 1, (r.stdout, r.stderr)
    assert "checksum" in r.stdout
    assert packages(tmp_path) == [] and not list(tmp_path.glob("local/**/*.whl"))


@windows_only
def test_nw133_a_folder_this_installation_did_not_make_is_left_alone(tmp_path, github):
    venv = venv_of(tmp_path)
    (venv / "Scripts").mkdir(parents=True)
    (venv / "Scripts" / "python.exe").write_bytes(b"mine")
    (venv / "pyvenv.cfg").write_text("home = x")
    before = files(tmp_path / "local")
    r = drive(tmp_path, github)
    assert r.returncode == 1 and "did not make it" in r.stdout, (r.stdout, r.stderr)
    assert files(tmp_path / "local") == before


@windows_only
def test_nw109_the_empty_python_of_the_store_is_no_python(tmp_path, github):
    """`WindowsApps` 의 `python.exe` 만 있는 컴퓨터. 그 파일은 부르면 표시를 남기는 진짜 프로그램이
    아니라 빈 파일이다. 가짜 winget 은 받은 인자를 적기만 한다."""
    apps = tmp_path / "Microsoft" / "WindowsApps"
    apps.mkdir(parents=True)
    (apps / "python.exe").write_bytes(b"")
    (apps / "winget.cmd").write_text(f'@echo %*>>"{tmp_path}\\winget.txt"\r\n@exit /b 5\r\n')
    system = os.path.join(os.environ["SystemRoot"], "System32")
    more = f"function Get-RegisteredPython {{ }}\n$env:PATH = {quote(f'{apps};{system}')}"
    r = drive(tmp_path, github, more)
    assert r.returncode == 1 and "winget ended with 5" in r.stdout, (r.stdout, r.stderr)
    (line,) = (tmp_path / "winget.txt").read_text().splitlines()
    assert "--id Python.Python.3.12 " in line and "--scope user " in line
    assert not (tmp_path / "local").exists()


@windows_only
def test_a_winget_that_does_not_end_is_given_up(tmp_path, github):
    apps = tmp_path / "apps"
    apps.mkdir()
    (apps / "winget.cmd").write_text("@ping -n 9 127.0.0.1 >nul\r\n")
    system = os.path.join(os.environ["SystemRoot"], "System32")
    more = f"function Get-RegisteredPython {{ }}\n$env:PATH = {quote(f'{apps};{system}')}"
    r = drive(tmp_path, github, more, WingetSeconds=1)
    assert r.returncode == 1 and "did not end within 1 seconds" in r.stdout, (r.stdout, r.stderr)


@windows_only
def test_without_winget_the_address_is_given(tmp_path, github):
    system = os.path.join(os.environ["SystemRoot"], "System32")
    more = f"function Get-RegisteredPython {{ }}\n$env:PATH = {quote(system)}"
    r = drive(tmp_path, github, more)
    assert r.returncode == 1 and "https://www.python.org/downloads/windows/" in r.stdout
    assert not (tmp_path / "local").exists()


@windows_only
@pytest.mark.slow  # venv 를 정말 만든다
def test_a_run_cut_off_before_the_marker_goes_on(tmp_path, github):
    venv_of(tmp_path).mkdir(parents=True)
    r = drive(tmp_path, github)
    assert r.returncode == 0 and f"rcm {__version__} is installed" in r.stdout, (r.stdout, r.stderr)


@windows_only
@pytest.mark.slow  # venv 를 정말 만든다
@pytest.mark.parametrize("how", ["running", "unknown"])
def test_nw131_a_running_install_is_not_changed(tmp_path, github, how):
    """설치본의 Python 이 도는 동안 더 새 wheel 을 준다. 모르는 것도 도는 것으로 친다."""
    assert drive(tmp_path, github).returncode == 0
    venv = venv_of(tmp_path)
    newer = wheel(tmp_path / "newer", "99.0.0")
    more = "function Get-CimInstance { throw 'no answer' }" if how == "unknown" else ""
    child = None
    if how == "running":
        python = venv / "Scripts" / "python.exe"
        child = subprocess.Popen([python, "-c", "input()"], stdin=subprocess.PIPE)
    try:
        # 새 판은 도는 판 옆에 서고 도는 판의 파일은 그대로다
        before = files(venv)
        r = drive(tmp_path, github, more, Wheel=newer)
        assert r.returncode == 0 and "rcm 99.0.0 is installed" in r.stdout, (r.stdout, r.stderr)
        assert files(venv) == before
        # 망가진 설치본도 도는 중이면 지우지 않는다
        (venv / "Lib" / "site-packages" / "remote_ci_monitor" / "cli.py").write_text("broken(")
        before = files(venv)
        r = drive(tmp_path, github, more)
        assert r.returncode == 1 and "nothing was deleted" in r.stdout, (r.stdout, r.stderr)
        if child:
            assert f"process {child.pid}  python.exe" in r.stdout and "Ctrl-C" in r.stdout
            assert "schtasks /End /TN" in r.stdout  # 보통 창은 그 작업을 못 볼 수 있다
        assert files(venv) == before
    finally:
        if child:
            child.communicate(b"\n", timeout=20)


@windows_only
@pytest.mark.slow  # venv 를 정말 만든다
def test_an_idle_install_is_brought_to_the_given_version_and_a_broken_one_is_made_anew(
    tmp_path, github
):
    assert drive(tmp_path, github).returncode == 0
    newer = wheel(tmp_path / "newer", "99.0.0")
    r = drive(tmp_path, github, Wheel=newer)
    assert r.returncode == 0 and "rcm 99.0.0 is installed" in r.stdout, (r.stdout, r.stderr)
    assert "checksum is not compared" in r.stdout
    # 이 스크립트보다 새것이 있으면 내리지 않는다 — 새 판은 옆에 서 있고 이 스크립트는 자기 판의
    # 폴더에서 자기 일을 한다. 도는 새 판의 폴더는 바이트 하나도 바뀌지 않는다(B8: 옛 설치기는 도는
    # 새 작업을 옛 판으로 돌리지 않는다 — 그 거절은 둘째 절반의 `test_r4_b8_*` 가 잠근다)
    newer_venv = venv_of(tmp_path, "99.0.0")
    newer_before = files(newer_venv)
    r = drive(tmp_path, github)
    assert r.returncode == 0 and f"rcm {__version__} is there" in r.stdout, (r.stdout, r.stderr)
    assert files(newer_venv) == newer_before
    assert any("99.0.0" in name for name in packages(tmp_path, "99.0.0"))
    venv = venv_of(tmp_path)
    (venv / "Lib" / "site-packages" / "remote_ci_monitor" / "cli.py").write_text("broken(")
    (venv / "left-over.txt").write_text("x")
    r = drive(tmp_path, github)
    assert r.returncode == 0 and "making it anew" in r.stdout, (r.stdout, r.stderr)
    assert not (venv / "left-over.txt").exists()
    assert any(__version__ in name for name in packages(tmp_path))


@windows_only
@pytest.mark.parametrize(
    "change",
    [
        "function Test-Elevated { return $true }",
        "function Get-WindowsBuild { return 19045 }",
        "function Get-Architecture { return 'ARM64' }",
    ],
    ids=["elevated", "Windows 10", "ARM64"],
)
def test_nw126_nw136_a_computer_that_cannot_gets_no_file(tmp_path, github, change):
    r = drive(tmp_path, github, change)
    assert r.returncode == 2, (r.stdout, r.stderr)
    assert not (tmp_path / "local").exists()


# ── 두 번 누르는 파일 ────────────────────────────────────────────────────────


def double_click(tmp_path: Path, url: str = "", script: str = "", argv: tuple[str, ...] = ()):
    """`.cmd` 를 임시 폴더에서 돌린다. 표준 입력은 열려 있고 아무 글자도 오지 않는 파이프다."""
    folder, temp = tmp_path / "a folder", tmp_path / "temp"
    folder.mkdir()
    temp.mkdir(exist_ok=True)
    text = LAUNCH.read_text("ascii")
    if url:
        text = re.sub(r'(?m)^set "url=.*"$', lambda m: f'set "url={url}"', text)
    (folder / LAUNCH.name).write_bytes(text.replace("\n", "\r\n").encode("ascii"))
    if script:
        (folder / SCRIPT.name).write_text(script, "ascii")
    child = subprocess.Popen(
        ["cmd", "/d", "/c", str(folder / LAUNCH.name), *argv],
        env={**os.environ, "TEMP": str(temp), "TMP": str(temp)},
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
    )
    out: list[bytes] = []
    reader = threading.Thread(target=lambda: out.append(child.stdout.read()))
    reader.start()
    try:
        code = child.wait(timeout=60)
    finally:
        child.stdin.close()
        child.kill()
        reader.join(timeout=20)
        child.stdout.close()
    return code, out[0].decode("ascii", "replace")


@windows_only
@pytest.mark.parametrize("code", [0, 1, 2])
def test_the_file_to_double_click_keeps_the_exit_code(tmp_path, code):
    script = f"param([string]$Server, [switch]$Pair) 'got ' + $Server + $Pair; exit {code}\n"
    got, out = double_click(tmp_path, script=script, argv=("-Server", SERVER, "-Pair"))
    assert got == code, out
    assert f"got {SERVER}True" in out


@pytest.fixture
def web():
    """경로 하나에 답 하나. 없는 경로는 404, `cut` 은 중간에 끊긴다."""
    pages: dict[str, bytes] = {}

    class Handler(http.server.BaseHTTPRequestHandler):
        def do_GET(self):  # noqa: N802 — http.server 의 이름
            page = pages.get(self.path)
            self.send_response(404 if page is None else 200)
            longer = 1000 if self.path == "/cut" else 0
            self.send_header("Content-Length", str(len(page or b"") + longer))
            self.end_headers()
            self.wfile.write(page or b"")

        def log_message(self, *a):
            pass

    server = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    threading.Thread(target=server.serve_forever, daemon=True).start()
    yield SimpleNamespace(pages=pages, url=f"http://127.0.0.1:{server.server_port}")
    server.shutdown()
    server.server_close()


@windows_only
def test_the_file_to_double_click_downloads_the_script_when_it_is_alone(tmp_path, web):
    web.pages["/script"] = b"'downloaded runs'; exit 7\n# end of rcm-install-windows.ps1\n"
    code, out = double_click(tmp_path, web.url + "/script")
    assert code == 7 and "downloaded runs" in out
    assert list((tmp_path / "temp").iterdir()) == []


@windows_only
@pytest.mark.parametrize("path", ["/none", "/cut"])
def test_a_failed_download_runs_nothing(tmp_path, web, path):
    """`%TEMP%` 에는 누가 둔 같은 이름의 파일이 있다."""
    mark = tmp_path / "ran.txt"
    planted = f"'x' | Set-Content -LiteralPath {quote(mark)}\n"
    (tmp_path / "temp").mkdir()
    (tmp_path / "temp" / SCRIPT.name).write_text(planted, "ascii")
    web.pages["/cut"] = planted.encode()
    code, out = double_click(tmp_path, web.url + path)
    assert code == 1 and "could not be downloaded" in out
    assert not mark.exists()
    assert [p.name for p in (tmp_path / "temp").iterdir()] == [SCRIPT.name]
