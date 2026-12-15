"""Windows 워커의 자동 시작: 부팅 작업 XML · `rcm setup --role worker` · 지킴이 · 측정 스크립트.

`docs/m5y-workplan.md` §4.8 의 시험이다. 위쪽은 어느 OS 에서나 돈다. Windows 는 `World.platform` 과
가짜 트리로 흉내 낸다. `windows_only` 가 붙은 시험은 진짜 Windows API 를 쓴다. 작업을 등록하는
시험은 없다. 작업 XML 은 `TASK_VALIDATE_ONLY`(등록하지 않는 검사)에만 넣는다.

`rcm setup` 전체를 도는 시험은 `cli` 를 부른다. `cli` 가 Windows 를 거절하는 동안(PR7 전)에는
Windows 에서 건너뛴다.
"""

from __future__ import annotations

import contextlib
import importlib.util
import io
import json
import os
import subprocess
import sys
import time
import uuid
import xml.etree.ElementTree as ET
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import pytest

from remote_ci_monitor import setup, winapi, winfiles, winproc, worker_keeper
from remote_ci_monitor.core import setup as core
from remote_ci_monitor.core import winrules

try:
    with contextlib.redirect_stderr(io.StringIO()):
        from remote_ci_monitor import cli
except SystemExit:  # PR7 전의 Windows: import 가 종료 2 다
    cli = None

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
needs_cli = pytest.mark.skipif(cli is None, reason="cli.py still refuses this system")

ROOT = Path(__file__).resolve().parents[1]
SID = "S-1-5-21-1-2-3-1001"
LABEL = "com.example.rcm-worker-test"
PYTHONW = r"C:\Tools\rcm venv\Scripts\pythonw.exe"
NS = {"t": "http://schemas.microsoft.com/windows/2004/02/mit/task"}


# ── `rcm setup --role worker` ────────────────────────────────────────────────


@pytest.fixture
def cfg(tmp_path, monkeypatch) -> Path:
    """임시 홈과 설정 폴더. 셸의 `RCM_*` 와 `./rcm.toml` 은 보이지 않는다."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    for name in ("RCM_CONFIG", "RCM_SERVER", "RCM_TOKEN", "RCM_WORKER_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    return tmp_path / "xdg" / "rcm"


class Windows:
    """Windows 인 척하는 바깥 세계. `queries` 에 서비스 조회를 모은다."""

    def __init__(self, **kw) -> None:
        self.out, self.err = io.StringIO(), io.StringIO()
        self.queries: list[tuple[str, str]] = []
        loaded = kw.pop("loaded", False)

        def ask(manager, label):
            self.queries.append((manager, label))
            return loaded

        fields = {
            "platform": "win32",
            "stdin": io.StringIO(""),
            "stdout": self.out,
            "stderr": self.err,
            "interactive": lambda: False,
            "service_loaded": ask,
            "host_facts": lambda: {"os": "windows", "arch": "x86_64", "root": False},
            "find_rcm": lambda: (Path(r"C:\Tools\rcm venv\Scripts\rcm.exe"), False),
            "services": lambda: [],
            "base_prefix": r"C:\Program Files\Python312",
            "task_user": lambda: SID,
            "pythonw": lambda: PYTHONW,
        }
        fields.update(kw)
        self.world = setup.World(**fields)

    def setup(self, *extra: str) -> int:
        argv = ["--role", "worker", "--yes", "--server", "http://192.0.2.10:8790"]
        argv += ["--pool", "win", "--lanes", "1", "--label", LABEL, *extra]
        return setup.run(setup.build_parser().parse_args(argv), self.world)


@pytest.fixture
def no_commands(monkeypatch) -> list:
    """setup 이 띄우려 한 프로그램. 하나도 띄우지 않는다."""
    ran: list = []

    def refuse(argv, *a, **k):
        ran.append(argv)
        raise AssertionError(f"setup started {argv}")

    monkeypatch.setattr(subprocess, "run", refuse)
    monkeypatch.setattr(subprocess, "Popen", refuse)
    return ran


def written_task(cfg: Path) -> ET.Element:
    path = cfg / "service" / f"{LABEL}.xml"
    assert path.is_file(), "setup wrote no task"
    raw = path.read_bytes()
    assert raw.startswith(b"\xff\xfe")  # UTF-16 LE 와 BOM — 작업 스케줄러가 내보내는 꼴
    return ET.fromstring(raw)


def text_of(task: ET.Element, path: str) -> str | None:
    return task.findtext("/".join(f"t:{part}" for part in path.split("/")), namespaces=NS)


def register_lines(err: str) -> list[str]:
    return [line.strip() for line in err.splitlines() if "schtasks /Create" in line]


@needs_cli
def test_nw58_setup_writes_a_boot_task_and_registers_nothing(cfg, no_commands):
    windows = Windows()
    assert windows.setup() == 0, windows.err.getvalue()
    task = written_task(cfg)
    triggers = {child.tag.split("}")[1] for child in task.find("t:Triggers", NS)}
    assert triggers == {"BootTrigger", "RegistrationTrigger"}
    assert text_of(task, "Principals/Principal/LogonType") == "S4U"
    assert text_of(task, "Principals/Principal/RunLevel") == "LeastPrivilege"
    assert text_of(task, "Principals/Principal/UserId") == SID
    staged = cfg / "service" / f"{LABEL}.xml"
    assert register_lines(windows.err.getvalue()) == [
        f"schtasks /Create /TN '{LABEL}' /XML '{staged}'"
    ]
    assert no_commands == []
    assert windows.queries == [(core.TASK, LABEL)]


@needs_cli
def test_nw58_the_task_starts_the_keeper_with_the_absolute_config(cfg, no_commands):
    assert Windows().setup() == 0
    task = written_task(cfg)
    assert text_of(task, "Actions/Exec/Command") == PYTHONW
    words = ["-m", "remote_ci_monitor.worker_keeper", "--config", str(cfg / "worker.toml")]
    assert text_of(task, "Actions/Exec/Arguments") == subprocess.list2cmdline(words)


@needs_cli
def test_nw82_the_task_has_no_time_limit_and_normal_priority(cfg, no_commands):
    assert Windows().setup() == 0
    task = written_task(cfg)
    wanted = {
        "ExecutionTimeLimit": "PT0S",
        "Priority": "5",
        "DisallowStartIfOnBatteries": "false",
        "StopIfGoingOnBatteries": "false",
        "MultipleInstancesPolicy": "IgnoreNew",
        "RestartOnFailure/Interval": "PT1M",
        "RestartOnFailure/Count": "255",
    }
    assert {name: text_of(task, f"Settings/{name}") for name in wanted} == wanted


@needs_cli
def test_nw83_the_register_line_keeps_the_password_and_a_task_that_is_there(cfg, no_commands):
    windows = Windows()
    assert windows.setup() == 0
    err = windows.err.getvalue()
    (line,) = register_lines(err)
    assert not {"/RP", "/RU", "/F"} & set(line.upper().split())
    above = err[: err.index(line)].rstrip().splitlines()[-1]
    assert "administrator" in above
    below = err[err.index(line) :].splitlines()[1]  # 승인하는 사람이 볼 것(다른 관리자일 수 있다)
    for word in ("check that file first", "UserId", "Command", "S4U", "LeastPrivilege"):
        assert word in below


@needs_cli
def test_the_report_names_the_other_lines_and_no_posix_command(cfg, no_commands):
    """상태 · 끝내기 · 다시 시작 · 지우기 줄이 나오고 macOS · Linux 의 줄은 안 나온다(§4.8)."""
    windows = Windows()
    assert windows.setup() == 0
    err = windows.err.getvalue()
    for verb in ("Query", "End", "Run", "Delete"):
        assert f"schtasks /{verb} /TN '{LABEL}'" in err
    for word in ("launchctl", "systemctl", "loginctl", "cp -n", "rm -f", "chmod", "mode 600"):
        assert word not in err
    assert "& 'C:\\Tools\\rcm venv\\Scripts\\rcm.exe' doctor --role worker" in err
    assert "worker.log" in err


@needs_cli
@pytest.mark.parametrize(
    ("loaded", "said"), [(True, "already registered"), (None, "could not tell")]
)
def test_a_task_that_is_there_or_unknown_is_said(cfg, no_commands, loaded, said):
    windows = Windows(loaded=loaded)
    assert windows.setup() == 0
    warnings = [w for w in windows.err.getvalue().splitlines() if w.startswith("warning:")]
    assert any(said in w and LABEL in w for w in warnings), warnings


def test_nw85_a_store_python_writes_nothing(cfg, no_commands):
    windows = Windows(
        base_prefix=r"C:\Program Files\WindowsApps\PythonSoftwareFoundation.Python.3.12_x64__q"
    )
    assert windows.setup() == 1
    (line,) = windows.err.getvalue().splitlines()
    assert "python.org" in line and "Python.Python.3.12" in line
    assert windows.out.getvalue() == ""
    assert [p for p in cfg.parent.rglob("*") if p.is_file()] == []


def test_the_store_check_reads_a_whole_folder_name():
    assert core.store_python(r"c:\users\me\appdata\local\microsoft\windowsapps\python.exe")
    assert not core.store_python(r"C:\Program Files\Python312")
    assert not core.store_python(r"C:\work\WindowsApps-old\py")


@needs_cli
def test_a_store_python_is_no_matter_for_a_client(cfg, no_commands):
    windows = Windows(base_prefix=r"C:\Program Files\WindowsApps\P")
    argv = ["--role", "client", "--yes", "--server", "http://192.0.2.10:8790"]
    assert setup.run(setup.build_parser().parse_args(argv), windows.world) == 0


@needs_cli
def test_without_pythonw_there_is_nothing_to_register(cfg, no_commands):
    windows = Windows(pythonw=lambda: None)
    assert windows.setup() == 1
    assert "pythonw.exe" in windows.err.getvalue()
    assert not (cfg / "worker.toml").exists()


@needs_cli
def test_an_unreadable_account_writes_nothing(cfg, no_commands):
    def unknown():
        raise OSError(22, "fake")

    windows = Windows(task_user=unknown)
    assert windows.setup() == 1
    assert "account" in windows.err.getvalue()
    assert not (cfg / "worker.toml").exists()


@needs_cli
def test_a_config_path_the_scheduler_would_expand_is_refused(cfg, tmp_path, no_commands):
    """작업 스케줄러는 명령 줄의 `%NAME%` 을 펼친다 — 지킴이가 다른 설정을 읽게 된다."""
    windows = Windows()
    assert windows.setup("--config", str(tmp_path / "a%TEMP%b" / "worker.toml")) == 2
    assert "%TEMP%" in windows.err.getvalue()
    assert not (tmp_path / "a%TEMP%b").exists()


@pytest.mark.parametrize("bad", [r"C:\a%TEMP%b\w.toml", r"C:\a$(Arg0)\w.toml", "C:\\a\x01\\w.toml"])
def test_a_task_never_holds_text_the_scheduler_changes(bad):
    with pytest.raises(ValueError):
        core.task_xml(command=PYTHONW, arguments=["--config", bad], user=SID, label=LABEL)


def test_one_percent_sign_is_fine():
    raw = core.task_xml(command=PYTHONW, arguments=["--config", r"C:\50% x"], user=SID, label=LABEL)
    assert core.task_facts(raw).arguments == ("--config", r"C:\50% x")


def test_task_facts_reads_back_what_setup_wrote():
    words = ["-m", core.KEEPER_MODULE, "--config", r"C:\사용자 & 나\worker.toml"]
    raw = core.task_xml(command=PYTHONW, arguments=words, user=SID, label=LABEL)
    facts = core.task_facts(raw)
    assert (facts.user, facts.logon, facts.run_level) == (SID, "S4U", "LeastPrivilege")
    assert (facts.command, facts.arguments) == (PYTHONW, tuple(words))
    assert facts == core.task_facts(raw.decode("utf-16"))  # 조회가 주는 글


def test_the_arguments_come_back_as_they_were_given():
    words = ["C:\\a b\\", "x", "", 'say "hi"', "C:\\c\\", "tail\\\\", 'q\\"', "한글 폴더"]
    assert core.split_arguments(subprocess.list2cmdline(words)) == tuple(words)
    assert core.split_arguments("  ") == ()


@pytest.mark.parametrize("raw", [b"", b"<Task>", b"<Other/>", "<Task/>"])
def test_task_facts_refuses_what_is_not_a_task(raw):
    with pytest.raises(ValueError):
        core.task_facts(raw)


#: PowerShell 이 뜻을 두는 글자들. 모두 Windows 의 파일 이름에 쓸 수 있다
ODD = "a $HOME `n $(1) it's ‘b’ ‚c‛ “d” [xy]; & 한글"


def test_the_printed_lines_hold_paths_powershell_leaves_alone():
    """큰따옴표 안의 `$이름` 과 역따옴표는 바뀐다. 작은따옴표 안에서는 작은따옴표만 겹쳐 쓴다 —
    PowerShell 은 굽은 작은따옴표도 따옴표로 읽는다."""
    quoted = "'a $HOME `n $(1) it''s ‘‘b’’ ‚‚c‛‛ “d” [xy]; & 한글'"
    path = Path(ODD)
    lines = core.task_lines(LABEL, path)
    assert lines["register"] == f"schtasks /Create /TN '{LABEL}' /XML {quoted}"
    assert core.task_remove_lines(None, None, [path]) == [f"Remove-Item -LiteralPath {quoted}"]
    doctor = core.doctor_command("worker", rcm=path, config=path, windows=True)
    assert doctor == f"& {quoted} doctor --role worker --config {quoted}"


def test_the_manager_of_windows_is_the_task_scheduler():
    assert core.manager_of("win32") == core.TASK
    assert core.service_file_name(LABEL, core.TASK) == f"{LABEL}.xml"
    assert core.label_of_file(f"{LABEL}.xml") == (LABEL, core.TASK)


# ── 이미 있는 작업 알아보기 ────────────────────────────────────────────────────


@pytest.fixture
def system_root(tmp_path, monkeypatch) -> Path:
    tasks = tmp_path / "System32" / "Tasks"
    tasks.mkdir(parents=True)
    monkeypatch.setenv("SystemRoot", str(tmp_path))
    return tasks


def test_a_task_without_a_file_is_absent(system_root, monkeypatch):
    monkeypatch.setattr(setup, "_query", lambda argv: pytest.fail("nothing to ask"))
    assert setup.service_loaded(core.TASK, LABEL) is False


@pytest.mark.parametrize(("answer", "known"), [((0, ""), True), ((1, ""), None), (None, None)])
def test_a_task_with_a_file_is_there_only_when_the_scheduler_says_so(
    system_root, monkeypatch, answer, known
):
    (system_root / LABEL).write_text("x")
    asked = []
    monkeypatch.setattr(setup, "_query", lambda argv: asked.append(argv) or answer)
    assert setup.service_loaded(core.TASK, LABEL) is known
    (argv,) = asked
    assert argv[1:] == ["/Query", "/TN", LABEL]
    assert os.path.isabs(argv[0])


def test_a_task_folder_nobody_can_see_is_unknown(tmp_path, monkeypatch):
    monkeypatch.setattr(setup, "_query", lambda argv: None)
    monkeypatch.setenv("SystemRoot", str(tmp_path / "gone"))
    assert setup.service_loaded(core.TASK, LABEL) is None
    monkeypatch.delenv("SystemRoot")
    assert setup.service_loaded(core.TASK, LABEL) is None


def test_the_scan_looks_only_at_this_accounts_home_on_windows(tmp_path, monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    assert setup.account_home() == tmp_path
    assert setup.scan_homes() == [tmp_path]
    places = [place for place, _root, _home in setup.service_places([tmp_path], {})]
    assert places and all(place.is_relative_to(tmp_path) for place in places)
    monkeypatch.delenv("USERPROFILE")
    with pytest.raises(setup.SetupFailed, match="USERPROFILE"):
        setup.scan_homes()


# ── 쓰기: 진짜 Windows ────────────────────────────────────────────────────────


@windows_only
def test_nw69_the_written_worker_config_is_private(tmp_path):
    path = tmp_path / "rcm" / "worker.toml"
    setup.write_synced(path, b'token = "x"\n', 0o600)
    acl = winrules.parse_sddl(winapi.read_sddl(path))
    allowed = {winapi.full_sid(who) for who in acl.allowed}
    assert allowed == {winapi.user_sid(), "S-1-5-18", "S-1-5-32-544"}
    assert acl.protected  # 부모 폴더의 항목을 물려받지 않는다
    assert path.read_bytes() == b'token = "x"\n'
    setup.write_synced(path, b"two\n", 0o600)
    assert path.read_bytes() == b"two\n"
    assert winfiles.private_problem(path) is None
    assert [p.name for p in path.parent.iterdir()] == ["worker.toml"]


@pytest.fixture
def plain_cli(monkeypatch):
    """`cli.write_private` 가 폴더의 접근 목록을 물려받는 파일을 쓰는 지금의 Windows."""

    def write(path, data, mode):
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_bytes(data)

    fake = SimpleNamespace(write_private=write)
    monkeypatch.setitem(sys.modules, "remote_ci_monitor.cli", fake)
    monkeypatch.setattr(sys.modules["remote_ci_monitor"], "cli", fake, raising=False)


def worker_plan(folder: Path) -> setup.Plan:
    files = [
        setup.Planned(folder / "worker.toml", b"new\n", 0o600, "config"),
        setup.Planned(folder / "service" / "x.xml", b"task", 0o644, "service"),
    ]
    return setup.Plan(role="worker", config=files[0].path, files=files)


def test_setup_without_pairing_writes_through_the_private_path_on_windows(
    plain_cli, monkeypatch, tmp_path
):
    """사람이 나중에 토큰을 넣을 파일이다. `cli.write_private` 의 모드로는 비공개가 안 된다."""
    private = []
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winfiles, "write_private", lambda path, data: private.append((path, data)))
    plan = worker_plan(tmp_path)
    setup._write(plan)
    assert private == [(f.path, f.data) for f in plan.files]


@pytest.fixture
def open_folder(tmp_path) -> Path:
    """안에 만드는 파일을 이 컴퓨터의 모든 사용자가 읽는 폴더."""
    grant = ["icacls", str(tmp_path), "/grant", "*S-1-5-32-545:(OI)(CI)R"]
    subprocess.run(grant, capture_output=True, timeout=30, check=True)
    (tmp_path / "probe").write_text("x")
    assert winfiles.private_problem(tmp_path / "probe") is not None
    return tmp_path


@windows_only
def test_the_worker_config_is_private_without_pairing_too(plain_cli, open_folder):
    plan = worker_plan(open_folder / "rcm")
    setup._write(plan)
    for planned in plan.files:
        assert winfiles.private_problem(planned.path) is None
        assert planned.path.read_bytes() == planned.data


@windows_only
def test_a_config_put_back_after_a_failed_write_is_private(plain_cli, open_folder):
    (open_folder / "worker.toml").write_bytes(b"old\n")
    (open_folder / "service").write_text("a file, not a folder")
    with pytest.raises(setup.SetupFailed):
        setup._write(worker_plan(open_folder))
    assert (open_folder / "worker.toml").read_bytes() == b"old\n"
    assert winfiles.private_problem(open_folder / "worker.toml") is None


@needs_cli
def test_the_token_line_says_who_can_open_the_file(cfg, no_commands):
    windows = Windows()
    assert windows.setup() == 0
    (line,) = [x for x in windows.err.getvalue().splitlines() if "put it in" in x]
    assert "(only this account, SYSTEM and administrators can open it)" in line


@windows_only
def test_a_new_only_write_keeps_the_file_that_appeared(tmp_path):
    path = tmp_path / "worker.toml"
    setup.write_synced(path, b"one\n", 0o600, exclusive=True)
    assert winfiles.private_problem(path) is None
    with pytest.raises(FileExistsError):
        setup.write_synced(path, b"two\n", 0o600, exclusive=True)
    assert path.read_bytes() == b"one\n"
    assert [p.name for p in tmp_path.iterdir()] == ["worker.toml"]


def powershell(script: Path, *args: str) -> subprocess.CompletedProcess[str]:
    exe = Path(os.environ["SystemRoot"], "System32", "WindowsPowerShell", "v1.0", "powershell.exe")
    argv = [str(exe), "-NoProfile", "-NonInteractive", "-ExecutionPolicy", "Bypass"]
    argv += ["-File", str(script), *args]
    return subprocess.run(
        argv, capture_output=True, text=True, errors="replace", timeout=60, check=False
    )


#: 1 은 `TASK_VALIDATE_ONLY`, 2 는 `TASK_LOGON_S4U`. 검사만 하고 등록하지 않는다
VALIDATE = """param($Name, $File)
$ErrorActionPreference = 'Stop'
$service = New-Object -ComObject Schedule.Service
$service.Connect()
$text = [IO.File]::ReadAllText($File)
[void]$service.GetFolder('\\').RegisterTask($Name, $text, 1, $null, $null, 2)
'accepted'
"""


@windows_only
def test_nw84_windows_accepts_the_task_without_registering_it(tmp_path):
    folder = tmp_path / "한글 폴더 & 나"
    folder.mkdir()
    name = f"rcm-validate-only-{uuid.uuid4().hex}"
    raw = core.task_xml(
        command=str(folder / "pythonw.exe"),
        arguments=["-m", core.KEEPER_MODULE, "--config", str(folder / "worker.toml")],
        user=winapi.user_sid(),
        label=name,
    )
    (folder / "task.xml").write_bytes(raw)
    script = tmp_path / "validate.ps1"
    script.write_text(VALIDATE, encoding="utf-8-sig")
    done = powershell(script, name, str(folder / "task.xml"))
    assert (done.returncode, done.stdout.strip()) == (0, "accepted"), done.stderr
    assert setup.service_loaded(core.TASK, name) is False


#: 받은 인자를 옆의 파일에 한 줄로 더한다
ECHO = """import json, os, sys
with open(os.path.join(os.path.dirname(__file__), "said.jsonl"), "a", encoding="utf-8") as fh:
    fh.write(json.dumps(sys.argv[1:]) + "\\n")
"""


@windows_only
def test_powershell_runs_the_printed_lines_as_they_are_written(boot, monkeypatch, tmp_path):
    """찍은 줄을 진짜 PowerShell 5.1 로 돌린다. `schtasks` 와 `rcm` 자리에는 받은 인자를 적는
    Python 을 둔다."""
    folder = tmp_path / ODD
    folder.mkdir()
    echo, odd, sibling = tmp_path / "echo.py", folder / "w[xy].toml", folder / "wx.toml"
    odd_echo = folder / "echo.py"
    for path in (echo, odd_echo):
        path.write_text(ECHO, encoding="utf-8")
    odd.write_text("mine")
    sibling.write_text("not mine")
    program = f"& '{sys.executable}' '{echo}'"
    task = core.task_lines(LABEL, odd)
    rcm = Path(r"C:\x\rcm.exe")
    doctor = core.doctor_command("worker", rcm=rcm, config=odd, service_file=odd, windows=True)
    monkeypatch.setattr(boot, "__file__", str(odd_echo))
    lines = [
        *(line.replace("schtasks", program, 1) for line in task.values()),
        doctor.replace(str(rcm), program, 1),
        boot.command_line("register", folder),
        *core.task_remove_lines(None, None, [odd]),
    ]
    script = tmp_path / "printed.ps1"
    script.write_text("\n".join(lines), encoding="utf-8-sig")
    done = powershell(script)

    def said(where: Path) -> list[list[str]]:
        path = where / "said.jsonl"
        text = path.read_text(encoding="utf-8") if path.exists() else ""
        return [json.loads(line) for line in text.splitlines()]

    assert said(tmp_path) == [
        ["/Create", "/TN", LABEL, "/XML", str(odd)],
        ["/Query", "/TN", LABEL, "/V", "/FO", "LIST"],
        ["/End", "/TN", LABEL],
        ["/Run", "/TN", LABEL],
        ["/Delete", "/TN", LABEL],
        ["doctor", "--role", "worker", "--config", str(odd), "--service-file", str(odd)],
    ]
    assert said(folder) == [["register", "--work", str(folder)]]
    assert not odd.exists()
    assert sibling.read_text() == "not mine"  # `[xy]` 가 와일드카드로 읽히지 않았다
    assert (done.returncode, done.stderr) == (0, "")


@windows_only
def test_this_python_has_a_windowless_twin():
    found = setup.find_pythonw()
    assert found is not None and Path(found).name.lower() == "pythonw.exe"


# ── 지킴이 ────────────────────────────────────────────────────────────────────


class Clock:
    """손으로 미는 시계. `sleep` 이 시간을 민다."""

    def __init__(self) -> None:
        self.now = 1000.0

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds


class Spawner:
    """워커를 띄우는 척한다. `runs` 는 (돈 시간, 종료 코드 또는 예외)이고 다 쓰면 종료 0 이다."""

    def __init__(self, clock: Clock, runs, output: bytes = b"") -> None:
        self.clock, self.runs, self.output = clock, list(runs), output
        self.started: list[float] = []
        self.ended: list[float] = []
        self.argv: list[list[str]] = []
        self.kwargs: list[dict] = []
        self.closed = 0

    def __call__(self, argv, **kwargs):
        assert len(self.started) < 20, "the keeper does not stop"
        self.started.append(self.clock.now)
        self.argv.append(list(argv))
        self.kwargs.append(kwargs)
        seconds, code = self.runs.pop(0) if self.runs else (0.0, 0)
        if isinstance(code, BaseException):
            self.ended.append(self.clock.now)
            raise code

        def wait():
            self.clock.now += seconds
            self.ended.append(self.clock.now)
            return code

        def close():
            self.closed += 1

        proc = SimpleNamespace(wait=wait, stdout=io.BytesIO(self.output), pid=4242)
        return SimpleNamespace(proc=proc, terminate=lambda: True, close=close)

    def waits(self) -> list[float]:
        return [b - a for a, b in zip(self.ended, self.started[1:], strict=False)]


def keep(tmp_path, spawner: Spawner, **kw) -> int:
    kw.setdefault("environ", {"USERPROFILE": str(tmp_path)})
    return worker_keeper.run(
        r"C:\cfg\worker.toml",
        spawn=spawner,
        clock=spawner.clock,
        sleep=spawner.clock.sleep,
        **kw,
    )


def log_text(home: Path) -> str:
    path = home / ".local" / "share" / "rcm-worker" / "worker.log"
    return path.read_text(encoding="utf-8")


def test_nw22_a_worker_that_died_is_started_again_after_ten_seconds(tmp_path):
    spawner = Spawner(Clock(), [(0.0, 1)])
    assert keep(tmp_path, spawner) == 0
    (wait,) = spawner.waits()
    assert 10.0 <= wait <= 12.0


def test_nw56_a_worker_that_ended_with_0_stays_down(tmp_path):
    spawner = Spawner(Clock(), [(3600.0, 0), (0.0, 0)])
    assert keep(tmp_path, spawner) == 0
    assert len(spawner.started) == 1


def test_nw57_failures_that_come_quickly_wait_longer_up_to_five_minutes(tmp_path):
    spawner = Spawner(Clock(), [(5.0, 2)] * 8)
    assert keep(tmp_path, spawner) == 0
    assert spawner.waits() == [10, 20, 40, 80, 160, 300, 300, 300]


def test_a_worker_that_ran_a_minute_starts_the_waits_over(tmp_path):
    spawner = Spawner(Clock(), [(1.0, 1), (1.0, 1), (60.0, 1), (1.0, 1), (1.0, 1)])
    assert keep(tmp_path, spawner) == 0
    assert spawner.waits() == [10, 20, 10, 10, 20]


def test_a_worker_that_cannot_be_started_is_a_failure_to_try_again(tmp_path):
    spawner = Spawner(Clock(), [(0.0, OSError(2, "gone")), (0.0, 1)])
    assert keep(tmp_path, spawner) == 0
    assert spawner.waits() == [10, 20]
    assert "could not start the worker" in log_text(tmp_path)


def test_the_worker_is_started_hidden_by_the_same_python(tmp_path):
    spawner = Spawner(Clock(), [])
    assert keep(tmp_path, spawner, python=r"C:\v\Scripts\python.exe") == 0
    (argv,), (kwargs,) = spawner.argv, spawner.kwargs
    assert argv == [
        r"C:\v\Scripts\python.exe",
        "-m",
        "remote_ci_monitor.cli",
        "worker",
        "--config",
        r"C:\cfg\worker.toml",
    ]
    assert kwargs["creationflags"] == winapi.CREATE_NO_WINDOW
    assert kwargs["stdin"] == subprocess.DEVNULL
    assert spawner.closed == 1  # 남은 프로세스는 커널이 끝낸다


def test_the_worker_python_is_the_console_one():
    folder = PureWindowsPath(r"C:\v\Scripts")
    assert core.console_python(str(folder / "pythonw.exe")) == str(folder / "python.exe")
    assert core.console_python(str(folder / "PythonW.exe")) == str(folder / "python.exe")
    assert core.console_python(str(folder / "python.exe")) == str(folder / "python.exe")


@pytest.mark.parametrize("environ", [{}, {"USERPROFILE": ""}])
def test_nw121_a_missing_profile_is_filled_for_the_worker(tmp_path, environ):
    spawner = Spawner(Clock(), [])
    assert keep(tmp_path, spawner, environ=environ, profile_dir=lambda: str(tmp_path)) == 0
    (kwargs,) = spawner.kwargs
    assert kwargs["env"]["USERPROFILE"] == str(tmp_path)
    assert "worker exited with 0" in log_text(tmp_path)


def test_the_profile_that_is_there_is_kept(tmp_path):
    spawner = Spawner(Clock(), [])
    environ = {"UserProfile": str(tmp_path), "PATH": "x"}
    assert keep(tmp_path, spawner, environ=environ, profile_dir=lambda: pytest.fail("known")) == 0
    env = spawner.kwargs[0]["env"]
    assert (winrules.env_get(env, "USERPROFILE"), env["PATH"]) == (str(tmp_path), "x")
    assert len([name for name in env if name.upper() == "USERPROFILE"]) == 1


@pytest.mark.parametrize("answer", [OSError(5, "no"), ""])
def test_nw135_without_a_profile_no_worker_is_started(tmp_path, monkeypatch, answer):
    monkeypatch.chdir(tmp_path)

    def profile_dir():
        if isinstance(answer, OSError):
            raise answer
        return answer

    spawner = Spawner(Clock(), [])
    assert keep(tmp_path, spawner, environ={}, profile_dir=profile_dir) == 1
    assert spawner.started == []
    assert list(tmp_path.iterdir()) == []  # 로그도 없다


def test_the_worker_output_goes_to_the_log(tmp_path):
    spawner = Spawner(Clock(), [], output="등록했습니다\nline two\n".encode())
    assert keep(tmp_path, spawner) == 0
    text = log_text(tmp_path)
    assert text.index("등록했습니다\nline two\n") < text.index("worker exited with 0")


def test_the_log_moves_on_at_the_limit_and_keeps_one_old_file(tmp_path):
    log = worker_keeper.Log(tmp_path / "worker.log", limit=10)
    for chunk in (b"a" * 8, b"b" * 8, b"c" * 8):
        log.write(chunk)
    log.close()
    assert (tmp_path / "worker.log").read_bytes() == b"c" * 8
    assert (tmp_path / "worker.log.1").read_bytes() == b"b" * 8
    assert len(list(tmp_path.iterdir())) == 2


def test_the_log_goes_on_from_the_size_it_finds(tmp_path):
    (tmp_path / "worker.log").write_bytes(b"old" * 3)
    log = worker_keeper.Log(tmp_path / "worker.log", limit=10)
    log.write(b"new")
    log.close()
    assert (tmp_path / "worker.log").read_bytes() == b"new"
    assert (tmp_path / "worker.log.1").read_bytes() == b"old" * 3


def test_a_log_that_cannot_move_on_is_still_written(tmp_path, monkeypatch):
    """누가 로그를 열고 있으면 이름을 못 바꾼다 — 워커의 출력은 그대로 이어 쓴다."""

    def busy(*a, **k):
        raise PermissionError(13, "busy")

    monkeypatch.setattr(worker_keeper.os, "replace", busy)
    log = worker_keeper.Log(tmp_path / "worker.log", limit=4)
    log.write(b"aaaa")
    log.write(b"bbbb")
    log.close()
    assert (tmp_path / "worker.log").read_bytes() == b"aaaabbbb"


def test_a_log_nobody_can_write_does_not_stop_the_worker(tmp_path):
    (tmp_path / ".local").write_text("a file, not a folder")
    spawner = Spawner(Clock(), [(0.0, 1)], output=b"x" * 100_000)
    assert keep(tmp_path, spawner) == 0
    assert len(spawner.started) == 2


def test_the_log_limit_is_ten_megabytes():
    assert worker_keeper.LOG_LIMIT == 10_000_000


def test_the_keeper_needs_the_config():
    with pytest.raises(SystemExit) as stop:
        worker_keeper.main([])
    assert stop.value.code == 2


def test_importing_the_keeper_opens_no_dll():
    probe = (
        "import ctypes, sys\n"
        "opened = []\n"
        "sys.addaudithook(lambda e, a: opened.append(a) if e == 'ctypes.dlopen' else None)\n"
        "import remote_ci_monitor.worker_keeper\n"
        "print(len(opened))\n"
    )
    env = {**os.environ, "PYTHONPATH": str(ROOT / "src")}
    done = subprocess.run(
        [sys.executable, "-c", probe], env=env, capture_output=True, text=True, timeout=60
    )
    assert (done.returncode, done.stdout.strip()) == (0, "0"), done.stderr


#: 진짜 지킴이 아래의 워커 자리: 첫 번은 손자를 남기고 3 으로, 다음은 0 으로 끝난다
WORKER = """import os, subprocess, sys
here = os.path.dirname(os.path.abspath(sys.argv[0]))
mark = os.path.join(here, "ran")
if os.path.exists(mark):
    print("second run")
    sys.exit(0)
child = subprocess.Popen(
    [sys.executable, "-c", "import time; time.sleep(120)"],
    creationflags=subprocess.DETACHED_PROCESS,
)
with open(mark, "w") as fh:
    fh.write(str(child.pid))
print("first run")
sys.exit(3)
"""


@windows_only
def test_a_real_keeper_restarts_a_real_worker_and_leaves_nothing(tmp_path):
    script = tmp_path / "worker.py"
    script.write_text(WORKER, encoding="utf-8")

    def spawn(argv, **kwargs):
        assert argv[1:3] == ["-m", "remote_ci_monitor.cli"]
        return winproc.spawn([argv[0], str(script)], **kwargs)

    # LOCALAPPDATA 가 없으니 로그는 홈 아래 옛 자리에 쓰인다(`log_text`) — 다른 시험과 같다
    environ = {k: v for k, v in os.environ.items() if k != "LOCALAPPDATA"}
    environ["USERPROFILE"] = str(tmp_path)
    slept: list[float] = []
    code = worker_keeper.run("x", environ=environ, spawn=spawn, sleep=slept.append)
    assert (code, slept) == (0, [10.0])
    text = log_text(tmp_path)
    assert text.index("first run") < text.index("worker exited with 3") < text.index("second run")
    pid = int((tmp_path / "ran").read_text())
    deadline = time.monotonic() + 5
    while winproc.look_up(pid).state != winproc.GONE and time.monotonic() < deadline:
        time.sleep(0.05)
    assert winproc.look_up(pid).state == winproc.GONE


# ── 측정 스크립트 (등록하지 않는다) ─────────────────────────────────────────────

MEASURE = ROOT / "scripts" / "acceptance" / "m5y_boot_task.py"


@pytest.fixture(scope="module")
def boot():
    assert MEASURE.is_file(), "there is no measuring script"
    found = importlib.util.spec_from_file_location("m5y_boot_task", MEASURE)
    module = importlib.util.module_from_spec(found)
    found.loader.exec_module(module)
    return module


@pytest.fixture
def no_schtasks(boot, monkeypatch):
    """작업 스케줄러를 부르면 실패한다 — 시험은 아무것도 등록하지 않는다."""
    monkeypatch.setattr(boot, "schtasks", lambda *args: pytest.fail(f"schtasks {args}"))


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8790",
        "http://localhost:8790",
        "http://[::1]:8790",
        "http://192.0.2.10:8787",
        "http://192.0.2.10",
        "http://me:pw@192.0.2.10:8790",
        "ftp://192.0.2.10:8790",
        "http://192.0.2.10:99999",
    ],
)
def test_the_measured_server_is_a_test_server_elsewhere(boot, url):
    assert boot.server_problem(url)
    assert boot.server_problem("http://192.0.2.10:8790") is None


def test_the_identity_is_read_without_the_words(boot):
    """`whoami` 의 문구는 Windows 의 언어를 따른다."""
    text = f"사용자 {SID}\n그룹 S-1-5-32-545\n레이블 S-1-16-8192\n"
    assert boot.identity(text, SID) == {"same_account": True, "elevated": False}
    assert boot.identity(text, SID[:-1])["same_account"] is False
    assert boot.identity(text.replace("8192", "12288"), SID)["elevated"] is True
    assert boot.identity("", SID) == {"same_account": False, "elevated": None}


def test_the_task_path_is_compared_without_showing_it(boot):
    same = boot.path_difference(r"C:\A;;c:\b" + "\\", (r"c:\a", r"C:\B"))
    assert same == {"same": True, "only_task": 0, "only_registry": 0}
    other = boot.path_difference(r"C:\a", (r"C:\a", r"C:\b;C:\c"))
    assert other == {"same": False, "only_task": 0, "only_registry": 2}
    assert boot.path_difference("x", (None, "y"))["same"] is None


def test_the_silence_is_counted_to_both_ends(boot):
    assert boot.longest_gap([1, 2, 3, 9, 10], 1, 10) == 6
    assert boot.longest_gap([1, 2], 1, 30) == 28
    assert boot.longest_gap([1, 2], 5, 30) is None


def test_a_task_after_power_off_continued_or_started_again_or_is_gone(boot):
    beats = [100.0, 101.0, 500.0, 501.0]
    assert boot.after_power(beats, [50.0], 99.0, 502.0) == ("continued", 500.0)
    assert boot.after_power(beats, [50.0, 499.0], 99.0, 502.0) == ("started again", 500.0)
    assert boot.after_power(beats, [50.0], 99.0, 900.0) == ("not running", None)
    assert boot.after_power([100.0, 101.0], [50.0], 99.0, 102.0) == ("no stop was seen", None)


def test_the_registered_task_is_the_same_when_the_account_became_a_name(boot):
    raw = core.task_xml(command=PYTHONW, arguments=["a"], user=SID, label=LABEL)
    staged = core.task_facts(raw)
    named = core.task_facts(raw.decode("utf-16").replace(SID, r"BOX\me"))
    assert boot.same_task(staged, named, r"box\ME", SID)
    assert not boot.same_task(staged, named, r"box\you", SID)
    asked_more = raw.decode("utf-16").replace("LeastPrivilege", "HighestAvailable")
    assert not boot.same_task(staged, core.task_facts(asked_more), r"box\me", SID)


def test_what_was_not_measured_is_a_dash(boot):
    rows = boot.facts_rows({"server": {"error": "server: URLError"}})
    assert {value for number, _what, value in rows if number != "!"} == {"—"}
    assert ("!", "a probe failed", "server: URLError") in rows
    numbers = {number for number, *_ in [*rows, *boot.register_rows({})]}
    assert numbers == {"!", "B1", "B2", "B3", "B4", "B5", "B10", "B13", "B16"}


@pytest.mark.parametrize(
    ("text", "shown"),
    [
        ("WARNING: it already exists. Do you want to replace it (Y/N)? ", "yes"),
        ("경고: 이미 있습니다. 바꾸시겠습니까(Y/N)? ", "yes"),
        ("Die Aufgabe ist vorhanden. Ersetzen (J/N)? ", "yes"),
        ("그 이름의 작업이 있습니다.", "—"),
        ("ERROR: Access is denied.", "—"),
        ("", "—"),
    ],
)
def test_b13_is_a_dash_when_the_words_do_not_tell(boot, text, shown):
    """schtasks 의 글은 Windows 의 언어를 따른다. 묻는 꼴이 안 보인다고 안 물은 것은 아니다."""
    rows = boot.register_rows({"first": 0, "second": 1, "asked": boot.asks(text)})
    assert ("B13", "it asks before it replaces", shown) in rows


def test_b10_tells_a_missing_file_from_a_value_that_cannot_be_read(boot, monkeypatch, tmp_path):
    def shown() -> str:
        facts = {"credentials": boot.probe_credentials(tmp_path, {})}
        (value,) = [v for _n, what, v in boot.facts_rows(facts) if "protected at logon" in what]
        return value

    def refuse(name, data):
        raise OSError(5, "no")

    monkeypatch.setattr(boot, "_crypt", lambda name, data: boot.SECRET)
    assert shown() == "—"  # 파일이 없다 — DPAPI 에 묻지도 못했다
    (tmp_path / "secret.bin").write_bytes(b"x")
    assert shown() == "yes"
    monkeypatch.setattr(boot, "_crypt", refuse)
    assert shown() == "no"


def test_the_measuring_script_wants_windows(boot, monkeypatch, capsys):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    assert boot.main(["measure"]) == 2
    assert "Windows" in capsys.readouterr().err


@windows_only
def test_registering_and_cleaning_need_the_prepared_folder(
    boot, no_schtasks, monkeypatch, tmp_path
):
    monkeypatch.setattr(boot, "is_admin", lambda: False)
    assert boot.main(["register", "--work", str(tmp_path)]) == 2
    monkeypatch.setattr(boot, "is_admin", lambda: True)
    assert boot.main(["register", "--work", str(tmp_path)]) == 2  # 파일이 없다
    assert boot.main(["register"]) == boot.main(["cleanup"]) == 2


@pytest.fixture
def no_task(boot, no_schtasks, monkeypatch, tmp_path):
    """시험 작업이 등록돼 있지 않은 컴퓨터."""
    tasks = tmp_path / "System32"
    (tasks / "Tasks").mkdir(parents=True)
    monkeypatch.setattr(boot, "system_tool", lambda name: str(tasks / name))
    monkeypatch.setattr(boot.time, "sleep", lambda seconds: None)


def test_cleanup_leaves_a_folder_it_did_not_make(boot, no_task, tmp_path, capsys):
    """`--work` 에 진짜 설정 폴더를 준 실수. 토큰이 든 `worker.toml` 을 지우면 안 된다."""
    folder = tmp_path / "rcm"
    folder.mkdir()
    (folder / "worker.toml").write_text('token = "mine"\n')
    (folder / "facts.json").write_text("{}")
    assert boot.cleanup(folder) == 2
    assert sorted(p.name for p in folder.iterdir()) == ["facts.json", "worker.toml"]
    assert (folder / "worker.toml").read_text() == 'token = "mine"\n'
    assert "nothing was deleted" in capsys.readouterr().err
    assert boot.cleanup(tmp_path / "missing") == 2
    assert not (tmp_path / "missing").exists()


def test_cleanup_keeps_files_it_did_not_make(boot, no_task, tmp_path, capsys):
    folder = tmp_path / "work"
    folder.mkdir()
    (folder / boot.MARKER).write_bytes(boot.MARK)
    (folder / "worker.toml").write_text("ours")
    (folder / "notes.txt").write_text("not ours")
    assert boot.cleanup(folder) == 1
    (line,) = capsys.readouterr().err.splitlines()
    assert "other files" in line
    assert sorted(p.name for p in folder.iterdir()) == sorted([boot.MARKER, "notes.txt"])
    (folder / "notes.txt").unlink()
    assert boot.cleanup(folder) == 0  # 표식이 남아 있어 다시 할 수 있다
    assert not folder.exists()


def test_cleanup_can_be_run_again_when_the_folder_was_in_use(boot, no_task, monkeypatch, tmp_path):
    """파일은 지웠는데 폴더를 못 지웠다. 표식이 남아야 다음 정리가 거절되지 않는다."""
    folder = tmp_path / "work"
    folder.mkdir()
    (folder / boot.MARKER).write_bytes(boot.MARK)

    def busy(path):
        raise PermissionError(13, "in use")

    with monkeypatch.context() as patch:
        patch.setattr(Path, "rmdir", busy)
        assert boot.cleanup(folder) == 1
    assert boot.cleanup(folder) == 0
    assert not folder.exists()


def test_cleanup_removes_the_empty_folder_of_a_prepare_that_died(boot, no_task, tmp_path):
    """폴더를 만들고 표식을 쓰기 전에 죽었다. 빈 폴더라 잃을 것이 없다."""
    folder = tmp_path / "work"
    folder.mkdir()
    assert boot.cleanup(folder) == 0
    assert not folder.exists()


@windows_only
def test_what_prepare_made_is_cleaned(boot, no_task, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(boot, "is_admin", lambda: False)
    work = tmp_path / "work"
    assert boot.main(["prepare", "--work", str(work)]) == 0
    lines = capsys.readouterr().out.splitlines()
    (number,) = [n for n, line in enumerate(lines) if "'register'" in line]
    assert "check task.xml first" in lines[number + 1]
    assert boot.main(["cleanup", "--work", str(work)]) == 0
    assert not work.exists()


@windows_only
@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("<LogonType>S4U<", "<LogonType>InteractiveToken<"),
        ("LeastPrivilege", "HighestAvailable"),
        ("<UserId>{me}<", "<UserId>S-1-5-18<"),
        ("<Arguments>", "<Arguments>-c x "),
        ("</Exec>", "</Exec><Exec><Command>other</Command></Exec>"),
    ],
)
def test_register_refuses_a_task_file_that_was_changed(
    boot, no_schtasks, monkeypatch, tmp_path, capsys, old, new
):
    monkeypatch.setattr(boot, "is_admin", lambda: False)
    work = tmp_path / "work"
    assert boot.main(["prepare", "--work", str(work)]) == 0
    monkeypatch.setattr(boot, "is_admin", lambda: True)
    text = (work / "task.xml").read_bytes().decode("utf-16")
    old = old.format(me=winapi.user_sid())
    assert old in text
    changed = b"\xff\xfe" + text.replace(old, new, 1).encode("utf-16-le")
    (work / "task.xml").write_bytes(changed)
    assert boot.main(["register", "--work", str(work)]) == 2
    assert "nothing was registered" in capsys.readouterr().err


@windows_only
def test_register_hands_over_the_task_file_prepare_wrote(boot, monkeypatch, tmp_path):
    """다른 관리자가 승인해도 계정은 시험 폴더의 주인이다(B14)."""
    monkeypatch.setattr(boot, "is_admin", lambda: False)
    work = tmp_path / "work"
    assert boot.main(["prepare", "--work", str(work)]) == 0
    monkeypatch.setattr(boot, "is_admin", lambda: True)
    monkeypatch.setattr(winapi, "user_sid", lambda: SID)  # 창은 다른 계정의 것이다
    calls = []
    monkeypatch.setattr(boot, "schtasks", lambda *args: calls.append(args) or (0, b""))
    assert boot.main(["register", "--work", str(work)]) == 0
    assert calls == [("/Create", "/TN", boot.TASK, "/XML", str(work / "task.xml"))] * 2


def test_register_wants_the_folder_prepare_made(boot, no_schtasks, monkeypatch, tmp_path, capsys):
    monkeypatch.setattr(boot, "is_admin", lambda: True)
    (tmp_path / "task.xml").write_bytes(b"x")
    assert boot.register(tmp_path) == 2
    assert "prepare" in capsys.readouterr().err
    assert [p.name for p in tmp_path.iterdir()] == ["task.xml"]


@windows_only
def test_the_measured_login_is_this_session(boot):
    logon = boot.logon_time()
    assert logon is None or 0 < time.time() - logon < 400 * 86400


@windows_only
def test_the_probes_run_outside_a_task_too(boot, no_schtasks, monkeypatch, tmp_path, capsys):
    """작업 안에서 돌 것을 여기서 그대로 돌린다. 작업만 빼고 모두 진짜다."""
    monkeypatch.setattr(boot, "is_admin", lambda: False)
    work = tmp_path / "한글 work"
    assert boot.main(["prepare", "--work", str(work)]) == 0
    assert "register" in capsys.readouterr().out
    facts = core.task_facts((work / "task.xml").read_bytes())
    assert facts.arguments == (str(MEASURE), "in-task", "--work", str(work))
    assert boot.main(["prepare", "--work", str(work)]) == 1  # 있는 폴더는 쓰지 않는다

    assert boot.in_task(work, beat=lambda seconds: (work / "stop").touch()) == 0
    found = boot.read_json(work / "facts.json")
    assert [name for name, value in found.items() if "error" in value] == []
    assert found["identity"]["same_account"] is True
    assert found["config"] == {"read": True}
    assert found["console"] == {"sent": True, "exit": 5, "left": 0}
    assert found["credentials"] == {"unprotect": True}
    assert found["server"] == {}
    assert len(boot.read_beats(work)) == 1
    (start,) = boot.read_starts(work)
    assert len(start["processes"]) == 2
    assert boot.alive({"processes": start["processes"][1:]}) == []  # 자손이 남지 않았다
    shown = str(boot.facts_rows(found))
    assert winapi.user_sid() not in shown and str(tmp_path) not in shown
    assert {p.name for p in work.iterdir()} <= set(boot.FILES)
