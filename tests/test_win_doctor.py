"""Windows 의 `rcm doctor`: 설치 안내 · 서비스 PATH · 작업 파일 · 프로브의 트리.

`docs/m5y-workplan.md` §4.8 의 시험이다. 위쪽은 어느 OS 에서나 돈다 — `doctor.PLATFORM` 과
`winapi.IS_WINDOWS` 를 바꾸고 레지스트리 자리에 가짜를 넣는다. `windows_only` 가 붙은 시험은 진짜
Windows API 를 쓴다(레지스트리는 읽기만 한다).
"""

from __future__ import annotations

import contextlib
import io
import os
import re
import subprocess
import sys
import time
from functools import partial
from pathlib import Path
from types import SimpleNamespace

import pytest

from remote_ci_monitor import doctor, winapi, winproc
from remote_ci_monitor.core import doctor as dc
from remote_ci_monitor.core import setup as core

try:
    with contextlib.redirect_stderr(io.StringIO()):
        from remote_ci_monitor import cli
except SystemExit:  # PR7 전의 Windows: import 가 종료 2 다
    cli = None

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
needs_cli = pytest.mark.skipif(cli is None, reason="cli.py still refuses this system")

TOOL = "rcm-win-tool"
HOME = r"C:\Users\me"


@pytest.fixture
def windows(tmp_path, monkeypatch) -> Path:
    """Windows 인 척하는 doctor 와 빈 홈. 레지스트리의 PATH 는 빈 폴더 하나다."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setattr(doctor, "PLATFORM", "win32")
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setenv("USERPROFILE", str(home))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setattr(doctor, "is_tty", lambda: False)
    registry(monkeypatch, str(tmp_path / "empty"), "")
    return home


def registry(monkeypatch, system: str | None, user: str | None) -> None:
    monkeypatch.setattr(doctor, "registry_paths", lambda: (system, user))


def tool_in(folder: Path, name: str = TOOL) -> str:
    """`folder` 에 실행할 수 있는 도구를 두고 그 폴더를 돌려준다."""
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / (f"{name}.cmd" if sys.platform == "win32" else name)
    path.write_text("@exit /b 0\n" if sys.platform == "win32" else "#!/bin/sh\nexit 0\n")
    path.chmod(0o755)
    return str(folder)


def spec(*tools: dict) -> doctor.Spec:
    """`/worker/spec` 의 답 — 이 머신의 풀에 도구 하나가 필요한 프리셋."""
    preset = {
        "name": "build",
        "requires": [TOOL],
        "env_passthrough": ["PATH"],
        "env": {},
        "pool": "win",
        "pools": [],
        "placement": "pool",
        "checks": [],
        "source_modes": ["tree"],
        "repo": None,
        "unreachable_checks": [],
    }
    return doctor.parse_spec(
        {
            "generation": "1:0",
            "probe_interval_seconds": 600,
            "probes": [],
            "presets": [preset],
            "tools": list(tools),
        }
    )


def run_for(home: Path, environ=None, **opts) -> doctor._Run:
    context = doctor.Context(
        environ=dict(os.environ if environ is None else environ),
        discover=lambda seconds: [],
        ls_remote=lambda url, git, env: None,
        worker_service_path="/opt/homebrew/bin:/usr/bin",
    )
    return doctor._Run(doctor.Options(role="worker", **opts), context, "worker", str(home))


def measured(run: doctor._Run, answer: doctor.Spec) -> dc.PresetRow:
    env = run.service_env()
    run.measure(answer, env, pool="win", accept_any=False)
    (row,) = run.rows
    return row


# ── 설치 안내 ────────────────────────────────────────────────────────────────


def test_nw59_the_hints_of_other_systems_are_not_shown(windows):
    tool = {"name": TOOL, "install": {"darwin": "brew install x", "linux": "apt-get install x"}}
    row = measured(run_for(windows), spec(tool))
    assert row.state == dc.MISSING
    assert [m["install"] for m in row.missing] == [""]
    shown = str(row.to_json())
    assert "brew" not in shown and "apt-get" not in shown


def test_nw70_the_hint_for_any_system_is_shown(windows):
    tool = {"name": TOOL, "install": {"any": "get x from its page", "linux": "apt-get install x"}}
    row = measured(run_for(windows), spec(tool))
    assert [m["install"] for m in row.missing] == ["get x from its page"]
    assert "apt-get" not in str(row.to_json())


@pytest.mark.parametrize(("platform", "name"), [("darwin", "darwin"), ("linux", "linux")])
def test_the_other_systems_keep_their_names(platform, name):
    assert doctor.os_name(platform) == name


@pytest.mark.parametrize("what", ["python", "git"])
def test_rcms_own_needs_have_a_windows_hint(what):
    text = doctor.install_hint(what, platform="win32", package_manager=None, root=False)
    assert text.startswith("winget install ")


def test_the_host_sampler_needs_no_command_on_windows():
    row = doctor.sampler_requirement({"PATH": ""}, "win32")
    assert row["state"] == "ok"
    assert "/usr/sbin" not in row["detail"]


# ── 서비스 PATH ──────────────────────────────────────────────────────────────


def test_nw86_a_tool_only_the_terminal_finds_is_missing(windows, tmp_path, monkeypatch):
    terminal = tool_in(tmp_path / "terminal")
    monkeypatch.setenv("PATH", terminal)
    run = run_for(windows)
    assert measured(run, spec()).state == dc.MISSING
    assert run.service["manager"] == dc.TASK
    assert terminal not in (run.service["path"] or "")


@pytest.mark.parametrize("which", ["system", "user"])
def test_a_tool_on_either_registry_path_is_found(windows, tmp_path, monkeypatch, which):
    here, empty = tool_in(tmp_path / "registry"), str(tmp_path / "empty")
    monkeypatch.setenv("PATH", empty)
    registry(monkeypatch, *((here, empty) if which == "system" else (empty, here)))
    run = run_for(windows)
    assert measured(run, spec()).state != dc.MISSING
    assert not run.undecided


@pytest.mark.parametrize("paths", [(None, "x"), ("x", None), (None, None)])
def test_an_unreadable_registry_path_is_unknown_not_the_terminals(
    windows, tmp_path, monkeypatch, paths
):
    monkeypatch.setenv("PATH", tool_in(tmp_path / "terminal"))
    registry(monkeypatch, *paths)
    run = run_for(windows)
    env = run.service_env()
    assert "PATH" not in env
    assert run.path_known is False and run.service["path"] is None
    assert [u for u in run.undecided if "the service PATH is unknown" in u]
    run.measure(spec(), env, pool="win", accept_any=False)
    assert run.rows == []  # 재지 않은 것을 「빠짐」이라 하지 않는다


def test_the_service_path_is_system_then_user_without_empty_entries():
    """빈 칸은 「현재 폴더」로 읽혀 없는 도구를 「워크스페이스에 있을지 모른다」로 만든다."""
    join = doctor.join_paths
    assert join(r'C:\a;;"C:\b c";', r" C:\d ;", sep=";") == r"C:\a;C:\b c;C:\d"
    assert join("", "", sep=";") == ""


def test_the_terminal_environment_does_not_leak_into_the_measurement(windows, monkeypatch):
    monkeypatch.setenv("JAVA_HOME", "shell-only")
    monkeypatch.setenv("SystemRoot", r"C:\Windows")
    env = run_for(windows).service_env()
    assert "JAVA_HOME" not in env
    assert env["SYSTEMROOT"] == r"C:\Windows"


@windows_only
def test_the_real_registry_path_is_read_and_expanded():
    system, user = doctor.registry_paths()
    assert system and user is not None
    root = os.environ["SystemRoot"].lower()
    assert f"{root}\\system32" in system.lower()
    assert not re.search(r"%SystemRoot%", system, re.I)


# ── 작업 파일 ────────────────────────────────────────────────────────────────


def task_file(folder: Path, config: str, label: str = "com.remote-ci-monitor.worker") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    raw = core.task_xml(
        command=r"C:\Tools\rcm venv\Scripts\pythonw.exe",
        arguments=core.keeper_arguments(config),
        user="S-1-5-21-1-2-3-1001",
        label=label,
    )
    path = folder / f"{label}.xml"
    path.write_bytes(raw)
    return path


@needs_cli
def test_the_task_setup_wrote_says_which_config_the_worker_reads(windows):
    path = task_file(windows / ".config" / "rcm" / "service", r"D:\work dir\worker.toml")
    sf = doctor.read_service_file(path)
    assert (sf.manager, sf.command) == (dc.TASK, "worker")
    assert sf.launch["config"] == r"D:\work dir\worker.toml"
    assert sf.program == r"C:\Tools\rcm venv\Scripts\python.exe"
    run = run_for(windows)
    run.service_env()
    assert run._service_file.path == path
    assert run.service["file"] == os.path.join("~", ".config", "rcm", "service", path.name)
    assert run.service_launch()["config"] == r"D:\work dir\worker.toml"


@needs_cli
def test_the_task_next_to_the_given_config_comes_first(windows, tmp_path):
    task_file(windows / ".config" / "rcm" / "service", r"C:\one\worker.toml")
    given = tmp_path / "trial" / "worker.toml"
    own = task_file(given.parent / "service", str(given), label="com.example.trial")
    run = run_for(windows, config=str(given))
    run.service_env()
    assert run._service_file.path == own


@needs_cli
def test_several_tasks_are_for_the_user_to_choose(windows):
    for label in ("com.example.one", "com.example.two"):
        task_file(windows / ".config" / "rcm" / "service", r"C:\w.toml", label=label)
    with pytest.raises(doctor.DoctorUsage, match="--service-file"):
        run_for(windows).service_env()


def test_a_task_file_that_is_not_one_is_undecided(windows):
    folder = windows / ".config" / "rcm" / "service"
    folder.mkdir(parents=True)
    (folder / "com.remote-ci-monitor.worker.xml").write_bytes(b"<Task>")
    run = run_for(windows)
    run.service_env()
    assert [u for u in run.undecided if "cannot read the service file" in u]
    with pytest.raises(doctor.ConfigUnknown):
        run.service_launch()


def test_a_task_of_another_program_is_not_a_candidate(windows):
    folder = windows / ".config" / "rcm" / "service"
    folder.mkdir(parents=True)
    raw = core.task_xml(command=r"C:\x\backup.exe", arguments=["-q"], user="S-1-5-18", label="b")
    (folder / "backup.xml").write_bytes(raw)
    run = run_for(windows)
    run.service_env()
    assert run._service_file is None and run.undecided == []


def test_a_given_service_file_must_exist(windows):
    with pytest.raises(doctor.DoctorUsage, match="not found"):
        run_for(windows, service_file=str(windows / "gone.xml")).service_env()


# ── 홈 ──────────────────────────────────────────────────────────────────────


def test_the_home_is_the_profile_of_the_account(monkeypatch):
    """Git Bash 의 `HOME` 은 다른 폴더일 수 있다. 워커는 `USERPROFILE` 로 돈다."""
    environ = {"HOME": "/c/other", "USERPROFILE": HOME}
    monkeypatch.setattr(doctor, "PLATFORM", "win32")
    assert doctor.known_home(environ) == HOME
    monkeypatch.setattr(doctor, "PLATFORM", "linux")
    assert doctor.known_home(environ) == "/c/other"


def test_a_windows_home_is_hidden_in_a_path_list():
    text = r"C:\Windows;c:\users\ME\bin;C:\Users\me;C:\Users\me2\bin"
    assert dc.mask_home(text, HOME) == r"C:\Windows;~\bin;~;C:\Users\me2\bin"
    assert dc.mask_home(HOME + r"\.config\rcm\worker.toml", HOME) == r"~\.config\rcm\worker.toml"


def test_a_windows_home_is_hidden_inside_a_sentence():
    text = r"cannot read c:\users\me\x.toml or C:/Users/me/y (C:\Users\me2\z)"
    assert dc.hide_home(text, HOME) == r"cannot read ~\x.toml or ~/y (C:\Users\me2\z)"


# ── 프로브의 트리 ─────────────────────────────────────────────────────────────


class FakeTree:
    """시한을 넘기는 명령. 부른 차례를 남긴다."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        kill = partial(self.calls.append, "leader only")
        self.proc = SimpleNamespace(communicate=self.communicate, returncode=None, kill=kill)

    def communicate(self, timeout=None):
        if "terminate" in self.calls:
            return "", ""
        raise subprocess.TimeoutExpired("git", timeout)

    def terminate(self) -> bool:
        self.calls.append("terminate")
        return True

    def close(self) -> None:
        self.calls.append("close")


@pytest.mark.parametrize("probe", ["git", "python"])
def test_nw81_a_probe_over_its_time_ends_the_whole_tree_once(monkeypatch, probe):
    tree = FakeTree()
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winproc, "spawn", lambda argv, **kwargs: tree)
    if probe == "git":
        assert doctor._git_version("git", {"PATH": ""}) is None
    else:
        assert doctor.measure_python("python", {"PATH": ""}) is None
    assert tree.calls == ["terminate", "close"]


def test_a_probe_that_answers_is_read_from_the_tree(monkeypatch):
    tree = FakeTree()
    tree.proc = SimpleNamespace(
        communicate=lambda timeout=None: ("git version 2.53.0.windows.2\n", ""), returncode=0
    )
    started = []
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winproc, "spawn", lambda argv, **kw: started.append((argv, kw)) or tree)
    assert doctor._git_version(r"C:\git.exe", {"PATH": "x"}) == (2, 53)
    assert tree.calls == ["close"]
    ((argv, kwargs),) = started
    assert argv == [r"C:\git.exe", "--version"]
    assert kwargs["env"] == {"PATH": "x"}


#: 시한을 넘기는 git: 콘솔에서 떼어 낸 손자를 남기고 잠든다
SLOW_GIT = """import os, subprocess, sys, time
child = subprocess.Popen(
    [sys.executable, "-c", "import time; time.sleep(120)"],
    creationflags=subprocess.DETACHED_PROCESS,
)
with open(os.environ["RCM_TEST_PIDS"], "w") as fh:
    fh.write(f"{os.getpid()} {child.pid}")
time.sleep(120)
"""


@windows_only
def test_nw81_a_real_probe_over_its_time_leaves_no_process(tmp_path, monkeypatch):
    script = tmp_path / "git.py"
    script.write_text(SLOW_GIT, encoding="utf-8")
    git = tmp_path / "git.cmd"
    git.write_text(f'@"{sys.executable}" "{script}"\n', encoding="utf-8")
    pids = tmp_path / "pids"
    monkeypatch.setattr(doctor, "GIT_VERSION_TIMEOUT", 3.0)
    began = time.monotonic()
    assert doctor._git_version(str(git), {**os.environ, "RCM_TEST_PIDS": str(pids)}) is None
    deadline = began + 3.0 + 5.0
    leader, child = map(int, pids.read_text().split())
    left = [leader, child]
    while left and time.monotonic() < deadline:
        left = [pid for pid in left if winproc.look_up(pid).state != winproc.GONE]
        time.sleep(0.05)
    assert left == []
