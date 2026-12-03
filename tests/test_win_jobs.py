"""Windows 워커가 잡 하나를 돌리는 법 — 트리 · 멈춤 · 남은 자식 · 종료 코드 · 환경 · 도구 · 경로
지우기(docs/m5y-workplan.md §4.2 · §4.4).

위쪽은 어느 OS 에서나 돈다. `winapi` 자리에 가짜를 넣고 시계를 손으로 밀어 무엇을 언제 불렀는지
본다. `windows_only` 시험은 진짜 명령을 돌린다. 멈춤을 보내는 것은 자기 숨은 콘솔을 가진 프로세스
(`DRIVER`) 안에서 돌린다 — pytest 의 콘솔에는 아무것도 보내지 않는다.
"""

from __future__ import annotations

import errno
import io
import json
import os
import subprocess
import sys
import tarfile
import textwrap
import threading
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path, PureWindowsPath
from types import SimpleNamespace

import pytest

import remote_ci_monitor
from remote_ci_monitor import runner, winapi, winproc
from remote_ci_monitor.core import capability as cap
from remote_ci_monitor.core import jobenv, outcome
from remote_ci_monitor.core.model import Preset, Source
from remote_ci_monitor.core.progress import parse_marker

SRC = Path(remote_ci_monitor.__file__).resolve().parents[1]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
#: venv 의 `python.exe` 는 진짜 인터프리터를 자식으로 띄운다(M1b)
PYTHON = getattr(sys, "_base_executable", sys.executable)
NOW = datetime(2026, 12, 3, tzinfo=UTC)
CONSOLE_BREAK = 0xC000013A


def api_error(code: int) -> OSError:
    error = PermissionError(errno.EACCES, "fake") if code == 5 else OSError(22, "fake")
    error.winerror = code
    return error


class Clock:
    """손으로 미는 시계. `sleep` 이 그만큼 밀고, `step` 을 주면 볼 때마다 그만큼 간다 — 멈출 때를
    기다리는 시험이 쓴다. 나머지는 멈춰 두어 펌프가 몇 바퀴 돌았는지에 기대지 않는다."""

    def __init__(self) -> None:
        self.now = 100.0
        self.step = 0.0

    def __call__(self) -> float:
        self.now += self.step
        return self.now

    def sleep(self, seconds: float) -> None:
        self.now += seconds

    def wall(self) -> datetime:
        return NOW + timedelta(seconds=self.now)


class Observer:
    """`stop_at` · `cancel_at` 은 시계의 시각이다. 주면 시계가 저절로 간다."""

    def __init__(self, clock, *, stop_at: float = 1e9, cancel_at: float = 1e9) -> None:
        self.clock, self.stop_at, self.cancel_at = clock, stop_at, cancel_at
        if min(stop_at, cancel_at) < 1e9:
            clock.step = 0.05
        self.data = b""

    def phase(self, phase: str) -> None:
        pass

    def output(self, data: bytes) -> None:
        self.data += data

    def should_stop(self) -> bool:
        assert self.clock.now < 130.0, "the job never ended"
        return self.clock() >= self.stop_at

    def should_cancel(self) -> bool:
        return self.clock() >= self.cancel_at


def spec(workspace, log_path: Path, argv, **kw) -> runner.RunSpec:
    fields = {
        "job_id": 7,
        "preset_name": "p",
        "env": {"PATH": "C:\\bin", "PATHEXT": ".EXE;.CMD"},
        "env_passthrough": (),
        "timeout_seconds": None,
        "inputs": {},
        "requester_label": "me",
        "source": Source(mode="tree"),
    }
    return runner.RunSpec(
        argv=tuple(argv), workspace=workspace, log_path=log_path, **{**fields, **kw}
    )


# ── 가짜 Windows ────────────────────────────────────────────────────────────


class FakeProc:
    pid = 4242
    stdin = stderr = None

    def __init__(self, api, argv, kwargs) -> None:
        self.api, self.argv, self.kwargs = api, argv, kwargs
        self.returncode: int | None = None
        read, self.write = os.pipe()
        self.stdout = os.fdopen(read, "rb")

    def end(self, code: int) -> None:
        if self.returncode is None:
            self.returncode = code

    def close_pipe(self) -> None:
        if self.write >= 0:
            os.close(self.write)
            self.write = -1

    def poll(self):
        return self.returncode

    def kill(self) -> None:
        self.end(1)

    def wait(self, timeout=None):
        assert self.returncode is not None, "waited for a process that does not end"
        return self.returncode


class FakeWindows:
    """Job Object 하나. 부른 이름과 그때의 시각을 `calls` 에 남긴다. `start` 는 명령이 재개된 순간의
    일, `on_break` 는 Ctrl-Break 를 받은 트리가 하는 일이다."""

    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.calls: list[tuple[str, float]] = []
        self.fail: dict[str, OSError] = {}
        self.active: int | OSError = 1
        self.start = lambda proc: None
        self.on_break = lambda proc: None
        self.proc: FakeProc | None = None

    def popen(self, argv, **kwargs):
        self.calls.append(("popen", self.clock.now))
        self.proc = FakeProc(self, argv, kwargs)
        return self.proc

    def __getattr__(self, name):
        if name.isupper():
            return getattr(winapi, name)

        def call(*args):
            self.calls.append((name, self.clock.now))
            if name in self.fail:
                raise self.fail[name]
            if name == "create_job":
                return 77
            if name == "console_pids":
                return [4242]
            if name == "resume_process":
                self.start(self.proc)
            if name == "send_ctrl_break":
                self.on_break(self.proc)
            if name == "terminate_job":
                self.active = 0 if isinstance(self.active, int) else self.active
                self.proc.end(args[1])
                self.proc.close_pipe()
            if name == "job_active":
                if isinstance(self.active, OSError):
                    raise self.active
                return self.active
            return None

        return call

    def at(self, name: str) -> list[float]:
        return [when for called, when in self.calls if called == name]


@pytest.fixture
def clock() -> Clock:
    return Clock()


@pytest.fixture
def on_windows(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)


@pytest.fixture
def api(monkeypatch, on_windows, clock):
    fake = FakeWindows(clock)
    monkeypatch.setattr(winproc, "winapi", fake)
    monkeypatch.setattr(winproc.subprocess, "Popen", fake.popen)
    monkeypatch.setattr(runner, "_is_file", lambda path: path == "C:\\bin\\tool.exe", raising=False)
    monkeypatch.setattr(runner, "_sleep", clock.sleep, raising=False)
    monkeypatch.setattr(runner, "POLL_SECONDS", 0.01)

    def killpg(pgid, sig):
        """가짜 pid 로 진짜 그룹에 신호가 가지 않게 한다 — Windows 가지가 빠진 코드에서도."""
        fake.calls.append(("killpg", clock.now))
        if sig:
            fake.proc.end(-sig)
            fake.proc.close_pipe()
        raise ProcessLookupError

    monkeypatch.setattr(runner.os, "killpg", killpg, raising=False)

    def unblock() -> None:
        if fake.proc is not None:
            fake.proc.end(99)
            fake.proc.close_pipe()

    stuck = threading.Timer(10.0, unblock)  # 끝내지 못한 잡은 시험을 멈추지 않고 실패한다
    stuck.daemon = True
    stuck.start()
    yield fake
    stuck.cancel()
    stuck.join()
    if fake.proc is not None:
        fake.proc.close_pipe()


def run(api, tmp_path, observer=None, **kw):
    job = spec(tmp_path, tmp_path / "log.txt", ["tool", "x"], **kw)
    return runner.run_job(
        job,
        observer or Observer(api.clock),
        now_fn=api.clock.wall,
        mono_fn=api.clock,
        environ={},
    )


def ends(code: int, *, output: bytes = b"", left: int = 0, holds_pipe: bool = False):
    """바로 `output` 을 찍고 `code` 로 끝나는 명령. 자식 `left` 개가 남는다."""

    def start(proc: FakeProc) -> None:
        os.write(proc.write, output)
        proc.api.active = left if isinstance(proc.api.active, int) else proc.api.active
        proc.end(code)
        if not holds_pipe:
            proc.close_pipe()

    return start


def leader_ends(proc: FakeProc) -> None:
    """Ctrl-Break 를 받은 리더가 정리하고 5 로 끝난다."""
    proc.end(5)
    proc.close_pipe()


def test_nw9_a_cancelled_job_gets_ctrl_break_then_its_grace_then_the_end(api, tmp_path):
    api.active = 3  # 무시하는 리더와 자식 · 손자
    result = run(api, tmp_path, Observer(api.clock, cancel_at=101.0), grace_seconds=10)
    assert result.cancelled is True
    [asked] = api.at("send_ctrl_break")
    ended = api.at("terminate_job")[0]
    assert asked >= 101.0
    assert 10.0 <= ended - asked < 15.0
    assert api.active == 0


def test_a_tree_that_cannot_be_asked_is_ended_at_once(api, tmp_path):
    """콘솔이 없는 워커(§4.2 3번)."""
    api.fail["console_pids"] = api_error(6)
    result = run(api, tmp_path, Observer(api.clock, cancel_at=101.0), grace_seconds=10)
    assert result.cancelled is True and api.at("send_ctrl_break") == []
    assert 101.0 <= api.at("terminate_job")[0] < 102.0


def test_members_still_cleaning_up_keep_their_grace_after_the_leader_ended(api, tmp_path):
    api.active, api.on_break = 2, leader_ends
    result = run(api, tmp_path, Observer(api.clock, cancel_at=101.0), grace_seconds=10)
    assert (result.rc, result.cancelled) == (5, True)
    assert 10.0 <= api.at("terminate_job")[0] - api.at("send_ctrl_break")[0] < 15.0


def test_nw8_a_marked_job_whose_count_cannot_be_read_is_not_gone(api, tmp_path):
    api.active, api.on_break = api_error(6), leader_ends
    result = run(
        api, tmp_path, Observer(api.clock, stop_at=101.0), irreversible=True, grace_seconds=1
    )
    assert result.lost is True
    assert result.group_gone is False


def test_a_marked_job_runs_without_the_supervisor_and_is_gone_at_zero(api, tmp_path):
    """결정 453: 감독자 파일을 거치지 않는다. 125 로 끝나도 감독자의 말로 읽지 않는다."""
    api.start = ends(125, output=runner.SUPERVISOR_MARKER + b"launch_failed\n")
    result = run(api, tmp_path, irreversible=True)
    assert (result.rc, result.group_gone) == (125, True)
    assert api.proc.argv == ["C:\\bin\\tool.exe", "x"]


@pytest.mark.parametrize("holds_pipe", [True, False])
def test_what_a_finished_command_left_is_ended_without_grace(api, tmp_path, holds_pipe):
    """결정 451. 파이프를 쥔 자식이면 출력이 끝나지 않으므로 러너가 먼저 알아채야 한다."""
    api.start = ends(0, output=b"tail\n", left=1, holds_pipe=holds_pipe)
    observer = Observer(api.clock)
    result = run(api, tmp_path, observer, grace_seconds=10)
    assert (result.rc, result.cancelled, result.lost) == (0, False, False)
    assert api.active == 0 and api.clock.now < 105.0
    assert observer.data == b"tail\n"


def test_the_output_of_a_finished_command_is_read_to_the_end(api, tmp_path, monkeypatch):
    """남은 자식을 끝낸 뒤에도 명령이 남긴 출력은 모두 로그에 간다 — 유예가 0 이어도."""
    monkeypatch.setattr(runner, "READ_CHUNK", 8)
    monkeypatch.setattr(runner, "POLL_SECONDS", 1.0)  # 읽는 스레드가 늦어도 이만큼은 기다린다
    lines = b"".join(b"line %03d\n" % n for n in range(400))
    api.start = ends(0, output=lines, left=1, holds_pipe=True)
    api.clock.step = 0.05
    observer = Observer(api.clock)
    assert run(api, tmp_path, observer, grace_seconds=0).rc == 0
    assert observer.data == lines
    assert (tmp_path / "log.txt").read_bytes() == lines


def test_a_pipe_held_outside_the_tree_does_not_hold_the_lane(api, tmp_path):
    """트리는 끝났는데 파이프가 안 닫힌다. Windows 에서는 읽는 중인 파이프를 닫다가 멈추기 쉽다."""
    outside: list[int] = []
    finished = ends(0, output=b"done\n", left=1, holds_pipe=True)

    def start(proc: FakeProc) -> None:
        outside.append(os.dup(proc.write))
        finished(proc)

    api.start, api.clock.step = start, 0.05
    try:
        assert run(api, tmp_path, grace_seconds=1).rc == 0
    finally:
        os.close(outside[0])


def test_a_pipe_that_does_not_close_does_not_hold_the_lane(api, tmp_path):
    """위 시험은 Windows 에서만 닫기가 멈춘다. 여기서는 어느 OS 에서나 멈춘다."""
    free, closed = threading.Event(), threading.Event()

    class Held:
        def __init__(self, pipe) -> None:
            self.pipe, self.fileno = pipe, pipe.fileno

        def close(self) -> None:
            free.wait(10.0)
            self.pipe.close()
            closed.set()

    finished = ends(0, output=b"done\n")

    def start(proc: FakeProc) -> None:
        proc.stdout = Held(proc.stdout)
        finished(proc)

    api.start = start
    try:
        assert run(api, tmp_path).rc == 0
        assert not closed.is_set(), "the lane waited for the pipe to close"
    finally:
        free.set()
        assert closed.wait(10.0)


def test_a_failing_observer_ends_the_tree(api, tmp_path):
    api.start = lambda proc: os.write(proc.write, b"line\n")

    class Broken(Observer):
        def output(self, data: bytes) -> None:
            raise RuntimeError("observer")

    with pytest.raises(RuntimeError) as caught:
        run(api, tmp_path, Broken(api.clock), grace_seconds=0)
    assert caught.value.group_gone is True
    assert api.at("terminate_job") and api.at("close_handle")


def test_a_tree_that_refuses_to_end_is_closed(api, tmp_path):
    """`TerminateJobObject` 가 실패하면 핸들을 닫아 커널이 끝내게 하고 사라졌다고 하지 않는다."""

    def close(handle) -> None:
        api.calls.append(("closed", api.clock.now))
        api.proc.end(1)
        api.proc.close_pipe()

    api.fail["terminate_job"] = api_error(5)
    api.close_handle = close
    result = run(
        api, tmp_path, Observer(api.clock, stop_at=101.0), irreversible=True, grace_seconds=1
    )
    assert result.lost is True and result.group_gone is False
    assert len(api.at("closed")) == 1


# ── 종료 코드 ───────────────────────────────────────────────────────────────


def test_nw36_a_crash_code_is_carried_whole(api, tmp_path):
    api.start = ends(0xC0000005)
    result = run(api, tmp_path)
    assert result.rc == 3221225477
    text, code, args = outcome.exit_summary(result.rc, None, [], [])
    assert (text, code, args) == ("exit 3221225477", "exit_code", {"code": 3221225477})


def test_a_number_no_exit_code_can_be_is_still_refused():
    assert outcome.exit_summary(2**32 - 1, None, [], [])[0] == "exit 4294967295"
    assert outcome.exit_summary(2**32, None, [], [])[0] == "exit ?"
    assert outcome.exit_summary(-(2**31), None, [], [])[0] == "exit ?"


def test_nw37_a_ctrl_break_that_also_stops_the_worker_is_lost(api, tmp_path):
    observer = Observer(api.clock)
    finished = ends(CONSOLE_BREAK)

    def start(proc: FakeProc) -> None:
        observer.stop_at = api.clock.now + 0.6  # 잡이 끝난 뒤에야 워커가 안다
        finished(proc)

    api.start = start
    result = run(api, tmp_path, observer)
    assert (result.rc, result.lost) == (CONSOLE_BREAK, True)


def test_nw38_a_ctrl_break_that_does_not_reach_the_worker_is_a_failure(api, tmp_path):
    api.start = ends(CONSOLE_BREAK)
    result = run(api, tmp_path)
    assert (result.rc, result.lost, result.cancelled) == (CONSOLE_BREAK, False, False)
    assert 1.0 <= (result.finished - result.started).total_seconds() < 3.0


def test_another_exit_code_is_not_waited_for(api, tmp_path):
    api.start = ends(1)
    result = run(api, tmp_path)
    assert (result.rc, result.lost, api.clock.now) == (1, False, 100.0)


# ── 띄우기 ──────────────────────────────────────────────────────────────────


def test_a_command_the_job_object_refuses_is_launch_failed(api, tmp_path):
    """§4.2 2번. 오류 번호는 권한 오류와 같지만 파일의 권한을 고치라는 말이 아니다."""
    api.fail["assign_process"] = api_error(5)
    with pytest.raises(runner.RunnerError) as caught:
        run(api, tmp_path, irreversible=True)
    assert caught.value.code == "launch_failed"
    assert caught.value.group_gone is True
    assert api.proc.returncode == 1


def test_nw19_a_marker_with_a_windows_line_end_has_a_clean_name(api, tmp_path):
    api.start = ends(0, output=b"::rcm::step::name\r\n")
    observer = Observer(api.clock)
    run(api, tmp_path, observer)
    assert parse_marker(observer.data.decode().split("\n")[0]) == ("step", "name")


# ── 환경 ────────────────────────────────────────────────────────────────────

MACHINE = {
    "SystemRoot": "C:\\Windows",
    "TEMP": "C:\\t",
    "USERPROFILE": "C:\\Users\\me",
    "Path": "C:\\bin",
    "RCM_TOKEN": "fake-token",
    "RCM_WORKER_TOKEN": "fake-token",
    "DEPLOY_KEY": "fake-secret",
}
DEFAULT_PASSTHROUGH = Preset(name="p", argv=("x",)).env_passthrough


def test_nw14_the_environment_holds_what_windows_needs_and_no_secret(on_windows, tmp_path):
    job = spec(tmp_path, tmp_path / "log", ["x"], env={}, env_passthrough=DEFAULT_PASSTHROUGH)
    env = runner.build_env(job, MACHINE)
    assert env.get("SYSTEMROOT") == "C:\\Windows" and env.get("TEMP") == "C:\\t"
    assert env["PATH"] == "C:\\bin" and env["HOME"] == "C:\\Users\\me"
    assert not {"RCM_TOKEN", "RCM_WORKER_TOKEN", "DEPLOY_KEY"} & set(env)
    assert not [v for v in env.values() if v.startswith("fake-")]


def test_a_preset_name_in_another_case_replaces_the_value(on_windows, tmp_path):
    """Windows 는 `Path` 와 `PATH` 를 같은 이름으로 읽는다. 둘 다 주면 어느 쪽인지 알 수 없다."""
    job = spec(
        tmp_path,
        tmp_path / "log",
        ["x"],
        env={"Path": "C:\\mine", "home": "C:\\h", "rcm_job_id": "9"},
        env_passthrough=DEFAULT_PASSTHROUGH,
    )
    env = runner.build_env(job, MACHINE)
    names = [name.upper() for name in env]
    assert len(names) == len(set(names))
    assert (env["Path"], env["home"], env["RCM_JOB_ID"]) == ("C:\\mine", "C:\\h", "7")


def test_what_the_worker_reports_missing_is_what_the_job_misses(on_windows):
    asked = ("PATH", "HOME", "LANG", "java_home")
    unset = jobenv.missing_passthrough(asked, MACHINE, preset_env={"JAVA_HOME": "C:\\j"})
    assert unset == ("LANG",)
    env = jobenv.job_env(asked, {}, MACHINE)
    assert env["PATH"] == "C:\\bin" and env["SYSTEMROOT"] == "C:\\Windows"


def test_one_switch_decides_which_rules_the_environment_follows(monkeypatch):
    """§4.1. 보고하는 쪽(`jobenv`)과 띄우는 쪽(`runner`)이 다른 값을 보면 답이 갈린다."""
    for windows in (True, False):
        monkeypatch.setattr(winapi, "IS_WINDOWS", windows)
        env = jobenv.job_env(("HOME",), {}, MACHINE)
        assert ("SYSTEMROOT" in env, "HOME" in env) == (windows, windows)
        unset = jobenv.missing_passthrough(("HOME",), MACHINE, preset_env={})
        assert unset == (() if windows else ("HOME",))


# ── 도구 ────────────────────────────────────────────────────────────────────


def files(monkeypatch, *paths: str) -> None:
    monkeypatch.setattr(runner, "_is_file", lambda path: path in paths, raising=False)


def test_nw21_a_worker_without_bash_cannot_take_a_job_that_needs_it(on_windows, monkeypatch):
    files(monkeypatch)
    missing, workspace = runner.measure_tools(("bash",), {"PATH": "C:\\bin;.;tools"})
    report = cap.CapabilityReport(
        worker="w",
        generation="g",
        host_key="h",
        accept_any=False,
        fingerprint=cap.Fingerprint(probes={}, hash=None, stale=False),
        presets={"p": cap.PresetFacts(tuple(missing), tuple(workspace))},
        measured_at=NOW,
    )
    preset = Preset(name="p", argv=("bash", "x.sh"), requires=("bash",))
    verdict = cap.verdict(preset, report, generation="g", now=NOW, max_age_seconds=60)
    assert (verdict.state, verdict.detail) == (cap.INELIGIBLE, {"tools": ["bash"]})


def test_nw40_a_tool_only_in_the_workspace_is_missing_and_not_started(api, tmp_path, monkeypatch):
    files(monkeypatch, "W:\\ws\\tool.exe", "W:\\ws\\tool.cmd")
    workspace = PureWindowsPath("W:\\ws")
    env = {"PATH": "C:\\bin;.;", "PATHEXT": ".EXE;.CMD"}
    assert runner.missing_tools(("tool",), env, workspace) == ["tool"]
    job = spec(workspace, tmp_path / "log", ["tool"], env=env)
    with pytest.raises(runner.RunnerError) as caught:
        runner.run_job(job, Observer(api.clock), mono_fn=api.clock, environ={})
    assert caught.value.code == "launch_executable_missing"
    assert api.calls == []


def test_nw41_a_cmd_named_without_its_extension_starts_as_the_checked_file(
    api, tmp_path, monkeypatch
):
    files(monkeypatch, "C:\\two\\tool.cmd", "C:\\three\\tool.exe")
    env = {"Path": 'C:\\one;"C:\\two";C:\\three', "PATHEXT": ".EXE;.CMD"}
    assert runner.missing_tools(("tool",), env, tmp_path) == []
    api.start = ends(0)
    run(api, tmp_path, env=env, requires=("tool",))
    assert api.proc.argv == ["C:\\two\\tool.cmd", "x"]
    assert "tool ok" in (tmp_path / "log.txt").read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "found"),
    [
        ("tools\\build", "W:\\ws\\tools\\build.cmd"),
        ("./tools/build.cmd", "W:\\ws\\tools\\build.cmd"),
        ("tools/run.sh", "W:\\ws\\tools\\run.sh"),  # 띄울 수 없다는 말은 Windows 가 한다
        ("C:\\abs\\x.exe", "C:\\abs\\x.exe"),
        ("C:\\abs\\x", "C:\\abs\\x.exe"),
        ("tools\\none", None),
        ("D:x.exe", None),  # D: 의 현재 폴더 기준
    ],
)
def test_a_name_with_a_folder_is_looked_up_in_the_workspace(on_windows, monkeypatch, name, found):
    files(
        monkeypatch,
        "W:\\ws\\tools\\build",
        "W:\\ws\\tools\\build.cmd",
        "W:\\ws\\tools\\run.sh",
        "C:\\abs\\x.exe",
        "D:x.exe",
    )
    assert runner.windows_tool(name, {"PATHEXT": ".EXE;.CMD"}, "W:\\ws") == found


def test_a_rooted_name_without_a_drive_is_not_a_tool_of_the_worker(on_windows, monkeypatch):
    files(monkeypatch, "/usr/bin/git")
    assert runner.measure_tools(("/usr/bin/git",), {"PATH": "C:\\bin"}) == (["/usr/bin/git"], [])


def test_the_commands_of_rcm_find_git_the_same_way(on_windows, monkeypatch):
    files(monkeypatch, "C:\\git\\git.exe")
    monkeypatch.setenv("PATHEXT", ".COM;.EXE")
    assert runner.find_tool("git", "C:\\git;.") == "C:\\git\\git.exe"


APPS = "C:\\Users\\me\\AppData\\Local\\Microsoft\\WindowsApps"
WSL = "MicrosoftCorporationII.WindowsSubsystemForLinux_8wekyb3d8bbwe"
APP_INSTALLER = "Microsoft.DesktopAppInstaller_8wekyb3d8bbwe"
STORE_PYTHON = "PythonSoftwareFoundation.Python.3.12_qbz5n2kfra8p0"


def aliases(monkeypatch, **packages: str) -> None:
    """`WindowsApps` 의 앱 별칭과 그 별칭이 여는 패키지. 나머지 파일은 별칭이 아니다."""
    known = {f"{APPS}\\{name}.exe": package for name, package in packages.items()}

    def package(path):
        if path not in known:
            raise api_error(4390)
        return known[path]

    monkeypatch.setattr(winapi, "app_alias_package", package, raising=False)


@pytest.mark.parametrize(
    ("folder", "launcher"),
    [
        ("C:\\Windows\\System32", "C:\\Windows\\System32\\bash.exe"),
        ("c:/WINDOWS/system32/", "c:/WINDOWS/system32/bash.exe"),
        (APPS, f"{APPS}\\bash.exe"),
    ],
)
def test_the_wsl_launcher_is_not_the_bash_a_job_needs(on_windows, monkeypatch, folder, launcher):
    """그 `bash` 는 잡을 다른 파일 시스템에서 `RCM_*` 없이 돌린다(결정 448 · 458)."""
    aliases(monkeypatch, bash=WSL)
    files(monkeypatch, launcher, "C:\\git\\bin\\bash.exe")
    assert runner.measure_tools(("bash",), {"PATH": folder}) == (["bash"], [])
    assert runner.missing_tools(("bash.exe",), {"PATH": folder}) == ["bash.exe"]
    found = runner.windows_tool("bash", {"PATH": f"{folder};C:\\git\\bin"})
    assert found == "C:\\git\\bin\\bash.exe"


def test_the_python_that_only_opens_the_store_is_not_a_python(on_windows, monkeypatch):
    aliases(monkeypatch, python=APP_INSTALLER, python3=APP_INSTALLER, winget=APP_INSTALLER)
    files(monkeypatch, *(f"{APPS}\\{n}.exe" for n in ("python", "python3", "winget")))
    asked = ("python", "python3", "winget")  # `winget` 은 같은 패키지의 진짜 도구다
    assert runner.measure_tools(asked, {"PATH": APPS}) == (["python", "python3"], [])
    files(monkeypatch, f"{APPS}\\python3.exe", "C:\\py\\python3.exe")
    assert runner.find_tool("python3", f"{APPS};C:\\py") == "C:\\py\\python3.exe"


def test_a_python_installed_from_the_store_is_a_python(on_windows, monkeypatch):
    """같은 자리의 같은 꼴이지만 진짜다. 무엇인지 읽지 못한 파일도 있는 도구로 친다."""
    aliases(monkeypatch, python=STORE_PYTHON)
    files(monkeypatch, f"{APPS}\\python.exe", f"{APPS}\\python3.exe")
    for name in ("python", "python3"):
        assert runner.windows_tool(name, {"PATH": APPS}) == f"{APPS}\\{name}.exe"


# ── 공개 문구의 경로 ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("text", "public"),
    [
        ("cannot open C:\\Users\\Some One\\ws\\a b.txt", "cannot open <path>"),
        ("bad 'D:/Users/Some One/x' here", "bad '<path>' here"),
        ("no share \\\\server\\Some One\\x", "no share <path>"),
        ("fetch https://host/some/one failed", "fetch https:<path> failed"),
        ("got C:\\Users\\Some One\nnext", "got <path>\nnext"),
    ],
)
def test_nw42_a_windows_path_is_not_in_the_public_text(on_windows, text, public):
    shown = runner.safe_error(ValueError(text))
    assert shown == f"ValueError: {public}"
    assert not [word for word in ("Users", "Some", "One", "server") if word in shown]


@pytest.mark.parametrize(
    ("text", "public"),
    [
        ("cannot open C:\\Users\\me\\x y", "cannot open C:\\Users\\me\\x y"),
        ("cannot open /home/me/x y", "cannot open <path> y"),
        ("bad 'C:/Users/me' \\\\srv\\x", "bad 'C:<path>' \\\\srv\\x"),
    ],
)
def test_nw77_elsewhere_the_text_is_what_it_was(monkeypatch, text, public):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    assert runner.safe_error(ValueError(text)) == f"ValueError: {public}"


# ── POSIX 는 그대로 ──────────────────────────────────────────────────────────


@pytest.mark.skipif(sys.platform == "win32", reason="the POSIX worker")
def test_nw29_a_job_elsewhere_never_reaches_windows(tmp_path, monkeypatch):
    from remote_ci_monitor import remote_worker as rw
    from remote_ci_monitor import winfiles
    from remote_ci_monitor.config import WorkerConfig
    from test_worker_m5e import FakeWorkerClient, claim_payload

    reached: list[str] = []
    for module, name in [
        (winapi, "open_dll"),
        (winproc, "spawn"),
        (winproc, "look_up"),
        (winfiles, "replace"),
        (winfiles, "remove_tree"),
        (winfiles, "try_lock"),
        (winfiles, "unlock"),
    ]:
        monkeypatch.setattr(module, name, lambda *a, _name=name, **kw: reached.append(_name))
    body = io.BytesIO()
    with tarfile.open(fileobj=body, mode="w:gz") as tar:
        tar.addfile(tarfile.TarInfo("a"), io.BytesIO())
    client = FakeWorkerClient(body.getvalue())
    config = WorkerConfig(server="http://fake", token="t", data_dir=str(tmp_path / "data"))
    worker = rw.RemoteWorker(config, client=client, log=lambda m: None, environ=dict(os.environ))
    client.worker = worker
    worker.prepare_sessions()
    worker.run_claimed(1, claim_payload(7, argv=["sh", "-c", "exit 0"]))
    worker._settle_reported([])
    worker._drop_own_session()
    assert "finish" in client.calls
    assert reached == []


# ── 여기부터 진짜 Windows ────────────────────────────────────────────────────

#: 잡 하나를 진짜로 돌리고 결과를 JSON 한 줄로 찍는 프로세스. 자기 숨은 콘솔을 갖는다
DRIVER = textwrap.dedent(
    """
    import json, sys, time
    from pathlib import Path
    from remote_ci_monitor import runner, winproc
    from remote_ci_monitor.core.model import Source

    argv, folder, options = json.loads(sys.argv[1])
    cancel = options.pop("cancel", False)

    class Observer:
        data = b""
        asked = None
        def phase(self, phase): pass
        def output(self, data): self.data += data
        def should_stop(self): return False
        def should_cancel(self):
            if cancel and self.asked is None and b"ready" in self.data:
                self.asked = time.monotonic()
            return self.asked is not None

    seen = Observer()
    job = runner.RunSpec(
        job_id=7, preset_name="p", argv=tuple(argv), env={}, env_passthrough=("PATH",), inputs={},
        requester_label="me", source=Source(mode="tree"), workspace=Path(folder),
        log_path=Path(folder).with_name("log.txt"), **options)
    began = time.monotonic()
    result = runner.run_job(job, seen)
    ended = time.monotonic()
    text = seen.data.decode()
    ready = [line.split()[1:] for line in text.splitlines() if line.startswith("ready")]
    pids = [int(p) for p in (ready or [[]])[0]]
    print(json.dumps({
        "rc": result.rc, "cancelled": result.cancelled, "timed_out": result.timed_out,
        "gone": result.group_gone, "text": text, "pids": pids,
        "left": [p for p in pids if winproc.look_up(p).state != winproc.GONE],
        "took": ended - (seen.asked or began)}))
    """
)
#: Ctrl-Break 를 받아도 안 끝나는 리더와 그 자식, 콘솔에서 떼어 낸 손자. 모두 60초 뒤 스스로 끝난다
STUBBORN = textwrap.dedent(
    """
    import os, signal, subprocess, sys, time
    signal.signal(signal.SIGBREAK, lambda *a: print("break", flush=True))
    child = (
        "import signal, subprocess, sys, time\\n"
        "signal.signal(signal.SIGBREAK, signal.SIG_IGN)\\n"
        "p = subprocess.Popen([sys.executable, '-c', 'import time; time.sleep(60)'],"
        " creationflags=8, stdin=-3, stdout=-3, stderr=-3)\\n"
        "print(p.pid, flush=True)\\n"
        "time.sleep(60)\\n"
    )
    kid = subprocess.Popen([sys.executable, "-c", child], stdout=subprocess.PIPE, text=True)
    print("ready", os.getpid(), kid.pid, kid.stdout.readline().strip(), flush=True)
    end = time.monotonic() + 60
    while time.monotonic() < end:
        time.sleep(0.1)
    """
)


def drive(tmp_path: Path, argv, **options) -> dict:
    workspace = tmp_path / "ws"
    workspace.mkdir(exist_ok=True)
    options.setdefault("timeout_seconds", None)
    done = subprocess.run(
        [PYTHON, "-c", DRIVER, json.dumps([argv, str(workspace), options])],
        env={**os.environ, "PYTHONPATH": str(SRC), "PYTHONUTF8": "1"},
        creationflags=winapi.CREATE_NO_WINDOW,
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    return json.loads(done.stdout)


@windows_only
@pytest.mark.parametrize("irreversible", [False, True])
def test_nw9_a_real_tree_is_asked_then_ended(tmp_path, irreversible):
    seen = drive(
        tmp_path,
        [PYTHON, "-c", STUBBORN],
        cancel=True,
        grace_seconds=2,
        irreversible=irreversible,
    )
    assert seen["cancelled"] is True and len(seen["pids"]) == 3
    assert "break" in seen["text"], "the leader was never asked"
    assert 2.0 <= seen["took"] < 7.0
    assert seen["left"] == []
    assert seen["gone"] is (True if irreversible else None)


@windows_only
def test_nw35_a_job_over_its_time_limit_ends_with_its_tree(tmp_path):
    seen = drive(tmp_path, [PYTHON, "-c", STUBBORN], timeout_seconds=2, grace_seconds=1)
    assert seen["timed_out"] is True and len(seen["pids"]) == 3
    assert seen["left"] == []
    assert seen["took"] < 2 + 1 + 5


class Plain:
    """아무것도 멈추지 않는 관찰자."""

    def __init__(self) -> None:
        self.data = b""

    def phase(self, phase: str) -> None: ...

    def output(self, data: bytes) -> None:
        self.data += data

    def should_stop(self) -> bool:
        return False

    def should_cancel(self) -> bool:
        return False


def real(tmp_path: Path, argv, **kw):
    """진짜 명령을 끝까지 돌리고 (결과, 출력)을 준다."""
    workspace = tmp_path / "ws"
    workspace.mkdir(exist_ok=True)
    options = {"env": {}, "env_passthrough": DEFAULT_PASSTHROUGH, "timeout_seconds": 30, **kw}
    job = spec(workspace, tmp_path / "log.txt", argv, **options)
    observer = Plain()
    return runner.run_job(job, observer), observer.data.decode("utf-8", "replace")


@windows_only
def test_nw10_the_exit_code_of_the_command_is_the_exit_code_of_the_job(tmp_path):
    result, _ = real(tmp_path, [PYTHON, "-c", "raise SystemExit(7)"])
    assert result.rc == 7


@windows_only
def test_nw17_a_detached_child_holding_a_file_ends_and_the_workspace_goes(tmp_path):
    from remote_ci_monitor import remote_worker as rw

    kid = "import time; f = open('held', 'w'); f.write('x'); f.flush(); time.sleep(60)"
    leader = textwrap.dedent(
        f"""
        import os, subprocess, sys, time
        none = subprocess.DEVNULL
        kid = subprocess.Popen(
            [sys.executable, "-c", {kid!r}], creationflags=8, stdin=none, stdout=none, stderr=none)
        while not (os.path.exists("held") and os.path.getsize("held")):
            time.sleep(0.02)
        print(kid.pid, flush=True)
        """
    )
    result, text = real(tmp_path, [PYTHON, "-c", leader])
    assert result.rc == 0, text
    assert winproc.look_up(int(text)).state == winproc.GONE
    lane = SimpleNamespace(config=SimpleNamespace(keep_workspace_on_failure=False))
    began = time.monotonic()
    rw.RemoteWorker._cleanup(lane, SimpleNamespace(workspace=tmp_path / "ws"), failed=False)
    assert not (tmp_path / "ws").exists()
    assert time.monotonic() - began < 5.0


@windows_only
def test_nw39_a_job_with_the_default_environment_opens_a_socket(tmp_path):
    code = "import socket; s = socket.socket(); s.bind(('127.0.0.1', 0)); print('bound')"
    result, text = real(tmp_path, [PYTHON, "-c", code])
    assert (result.rc, text.strip()) == (0, "bound")


@windows_only
def test_nw41_a_real_cmd_is_started_from_the_path_of_the_job(tmp_path, monkeypatch):
    tools, decoys = tmp_path / "my tools", tmp_path / "decoys"
    for folder in (tools, decoys, tmp_path / "ws"):
        folder.mkdir()
        (folder / "mytool.cmd").write_text("@echo %~f0;%~1;\n@exit /b 3\n", encoding="ascii")
    monkeypatch.setenv("PATH", str(decoys))  # 이 프로세스의 PATH — Popen 이 혼자 찾으면 여기다
    path = {"PATH": str(tools), "PATHEXT": ".EXE;.CMD"}
    result, text = real(tmp_path, ["mytool", "a b"], env=path, requires=("mytool",))
    assert result.rc == 3
    assert f"{tools / 'mytool.cmd'};a b;" in text


def make_alias(path: Path, package: str) -> None:
    """Windows 가 만드는 것과 같은 앱 별칭(빈 파일 + 재분석 정보)."""
    import ctypes
    import msvcrt

    path.write_bytes(b"")
    text = "\0".join([package, f"{package}!App", "C:\\nowhere\\app.exe", "0", ""])
    body = (3).to_bytes(4, "little") + text.encode("utf-16-le")
    data = (0x8000001B).to_bytes(4, "little") + len(body).to_bytes(4, "little") + body
    fd = os.open(path, os.O_RDWR)
    try:
        handle = ctypes.c_void_p(msvcrt.get_osfhandle(fd))
        done = ctypes.byref(ctypes.c_uint32())
        control = ctypes.WinDLL("kernel32").DeviceIoControl
        assert control(handle, 0x900A4, data, len(data), None, 0, done, None)
    finally:
        os.close(fd)


@windows_only
def test_a_real_alias_tells_which_package_it_opens(tmp_path):
    apps, tools = tmp_path / "apps", tmp_path / "tools"
    for folder in (apps, tools):
        folder.mkdir()
    for name, package in [("bash", WSL), ("python3", APP_INSTALLER), ("python", STORE_PYTHON)]:
        make_alias(apps / f"{name}.exe", package)
        (tools / f"{name}.exe").write_bytes(b"")
    names = ("bash", "python3", "python")
    assert runner.measure_tools(names, {"PATH": str(apps)}) == (["bash", "python3"], [])
    found = [runner.windows_tool(name, {"PATH": f"{apps};{tools}"}) for name in names]
    assert found == [
        str(tools / "bash.exe"),
        str(tools / "python3.exe"),
        str(apps / "python.exe"),
    ]


@windows_only
def test_nw40_a_real_tool_of_the_current_folder_is_not_started(tmp_path, monkeypatch):
    (tmp_path / "ws").mkdir()
    (tmp_path / "ws" / "mytool.cmd").write_text("@echo ran > ran\n", encoding="ascii")
    monkeypatch.chdir(tmp_path / "ws")
    with pytest.raises(runner.RunnerError) as caught:
        real(tmp_path, ["mytool"], env={"PATH": str(tmp_path / "empty")})
    assert caught.value.code == "launch_executable_missing"
    assert not (tmp_path / "ws" / "ran").exists()


@windows_only
def test_a_shell_script_as_the_command_is_launch_failed(tmp_path):
    (tmp_path / "ws").mkdir()
    (tmp_path / "ws" / "x.sh").write_text("echo hi\n", encoding="ascii")
    with pytest.raises(runner.RunnerError) as caught:
        real(tmp_path, ["./x.sh"])
    assert (caught.value.code, caught.value.group_gone) == ("launch_failed", True)


@windows_only
def test_a_command_that_may_not_be_run_is_a_permission_error(tmp_path):
    """Job Object 가 거절한 것과 번호(WinError 5)가 같다. 이쪽은 파일의 권한이 문제다."""
    (tmp_path / "ws").mkdir()
    tool = tmp_path / "ws" / "x.exe"
    tool.write_bytes(Path(PYTHON).read_bytes())
    subprocess.run(
        ["icacls", str(tool), "/deny", "*S-1-1-0:(X)"], check=True, stdout=subprocess.DEVNULL
    )
    with pytest.raises(runner.RunnerError) as caught:
        real(tmp_path, ["./x.exe"])
    assert caught.value.code == "launch_permission_denied"


@windows_only
def test_a_real_command_the_job_object_refuses_never_runs(tmp_path, monkeypatch):
    def refuse(job, pid):
        raise api_error(5)

    monkeypatch.setattr(winapi, "assign_process", refuse)
    with pytest.raises(runner.RunnerError) as caught:
        real(tmp_path, [PYTHON, "-c", "open('ran', 'w')"])
    assert caught.value.code == "launch_failed"
    assert not (tmp_path / "ws" / "ran").exists()


@windows_only
def test_a_real_worker_reports_a_marked_job_and_leaves_nothing(tmp_path):
    """받은 잡 하나를 끝까지: 풀고, 돌리고, 보고하고, 읽기 전용 파일이 든 폴더까지 지운다."""
    from remote_ci_monitor import remote_worker as rw
    from remote_ci_monitor.config import WorkerConfig

    sent: list[tuple] = []

    class Server:
        server, token = "http://fake", "t"

        def download_tree(self, job_id, dest):
            dest.parent.mkdir(parents=True, exist_ok=True)
            member = tarfile.TarInfo("read only")
            member.mode = 0o444
            with tarfile.open(dest, "w:gz") as tar:
                tar.addfile(member, io.BytesIO())

        def phase(self, *args, **kw):
            return {}

        log = phase

        def finish(self, *args, **kw):
            sent.append((*args, kw["group_gone"]))
            return {}

    config = WorkerConfig(server="http://fake", token="t", data_dir=str(tmp_path))
    worker = rw.RemoteWorker(config, client=Server(), log=lambda m: None)
    worker.prepare_sessions()
    preset = {"argv": [PYTHON, "-c", "pass"], "env_passthrough": list(DEFAULT_PASSTHROUGH)}
    job = {"id": 7, "preset": "p", "source": {"mode": "tree"}, "irreversible": True}
    worker.run_claimed(1, {"job": job, "preset": preset})
    assert worker._senders == {} or worker._senders[7].join(10) is None
    assert sent == [(7, "succeeded", 0, None, True)]
    assert list((tmp_path / "workspaces").iterdir()) == []
    worker._drop_own_session()
    assert list((tmp_path / rw.SESSIONS_DIR).iterdir()) == []
