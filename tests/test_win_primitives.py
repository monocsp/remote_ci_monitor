"""Windows 프로세스 트리와 파일의 바탕 (`winapi.py` · `winproc.py` · `winfiles.py`).

`docs/m5y-workplan.md` §4.1 ~ §4.6 의 시험이다. 위쪽은 어느 OS 에서나 돈다 — `winapi` 자리에 가짜를
넣고 부른 순서를 본다. `windows_only` 가 붙은 시험은 진짜 Windows API 를 쓰고 Windows 에서만 돈다.
그 시험들은 자기가 띄운 프로세스와 `tmp_path` 만 건드리고, 띄운 프로세스는 핸들을 쥐고 있다가 끝에
정리한다.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
import threading
import time
from pathlib import Path
from types import SimpleNamespace

import pytest

import remote_ci_monitor
from remote_ci_monitor import winapi, winfiles, winproc
from remote_ci_monitor.core import winrules

SRC = Path(remote_ci_monitor.__file__).resolve().parents[1]
#: `conftest` 가 시험마다 홈을 바꾸기 전의 값
REAL_PROFILE = os.environ.get("USERPROFILE", "")
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")


def api_error(code: int) -> OSError:
    """Windows 가 내는 것과 같은 꼴의 오류. POSIX 의 `OSError` 에는 `winerror` 가 없어 붙인다."""
    error = PermissionError(13, "fake") if code in (5, 32, 33) else OSError(22, "fake")
    error.winerror = code
    return error


class Clock:
    """손으로 미는 시계. `sleep` 이 시간을 민다."""

    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


# ── 들여오기 ────────────────────────────────────────────────────────────────

IMPORT_PROBE = """
import ctypes, ctypes.wintypes, sys  # 이들이 스스로 여는 것은 세지 않는다
opened = []
sys.addaudithook(lambda event, args: opened.append(args) if event == "ctypes.dlopen" else None)
import remote_ci_monitor.core.winrules
import remote_ci_monitor.winapi
import remote_ci_monitor.winproc
import remote_ci_monitor.winfiles
print("opened", len(opened))
"""


def test_nw33_importing_the_modules_opens_no_dll():
    done = subprocess.run(
        [sys.executable, "-c", IMPORT_PROBE],
        env={**os.environ, "PYTHONPATH": str(SRC)},
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert (done.returncode, done.stdout.strip()) == (0, "opened 0"), done.stderr


def test_is_windows_says_what_the_platform_is():
    assert winapi.IS_WINDOWS is (sys.platform == "win32")


@pytest.mark.skipif(sys.platform == "win32", reason="only elsewhere is there nothing to open")
def test_opening_a_dll_elsewhere_is_an_os_error():
    """POSIX 에서 잘못 부르면 부른 쪽의 `except OSError` 가 받는다(AttributeError 가 아니다)."""
    with pytest.raises(OSError):
        winapi.open_dll("kernel32")


def test_the_creation_flags_have_the_documented_values():
    """POSIX 의 `subprocess` 에는 이 이름들이 없어 `winapi` 가 값을 적는다."""
    assert winapi.CREATE_SUSPENDED == 0x4
    assert winapi.CREATE_NEW_PROCESS_GROUP == 0x200
    assert winapi.CREATE_NO_WINDOW == 0x08000000


# ── 트리: 가짜 api ───────────────────────────────────────────────────────────


class FakeProc:
    """멈춘 채 만들어진 프로세스. 끝내면 `poll` 이 값을 준다."""

    def __init__(self, calls: list, argv, kwargs) -> None:
        self.calls, self.argv, self.kwargs = calls, argv, kwargs
        self.pid = 4242
        self.returncode: int | None = None
        self.stdin = self.stderr = None
        self.stdout = SimpleNamespace(close=lambda: calls.append("close-stdout"))

    def poll(self):
        return self.returncode

    def kill(self):
        self.calls.append("kill-process")
        self.returncode = 1

    def wait(self, timeout=None):
        return self.returncode


class FakeApi:
    """부른 차례를 `calls` 에 남긴다. `fail` 에 적은 이름은 그 오류를 낸다."""

    def __init__(self) -> None:
        self.calls: list = []
        self.fail: dict[str, BaseException] = {}
        self.active: int | list[int] = 1
        self.console = [4242, 1]

    def __getattr__(self, name):
        if name.isupper():
            return getattr(winapi, name)

        def call(*args):
            self.calls.append((name, *args))
            if name in self.fail:
                raise self.fail[name]
            if name == "create_job":
                return 77
            if name == "console_pids":
                return self.console
            if name == "job_active":
                return self.active.pop(0) if isinstance(self.active, list) else self.active
            return None

        return call

    def names(self) -> list[str]:
        return [c if isinstance(c, str) else c[0] for c in self.calls]


@pytest.fixture
def api(monkeypatch) -> FakeApi:
    fake = FakeApi()

    def popen(argv, **kwargs):
        fake.calls.append("popen")
        if "popen" in fake.fail:
            raise fake.fail["popen"]
        fake.proc = FakeProc(fake.calls, argv, kwargs)
        return fake.proc

    monkeypatch.setattr(winproc, "winapi", fake)
    monkeypatch.setattr(winproc.subprocess, "Popen", popen)
    return fake


def test_nw31_a_process_the_job_refuses_is_ended_and_never_resumed(api):
    api.fail["assign_process"] = api_error(5)
    with pytest.raises(OSError):
        winproc.spawn(["tool"])
    assert api.proc.returncode == 1, "멈춘 프로세스가 남았다"
    assert "kill-process" in api.calls
    assert "resume_process" not in api.names()
    assert ("close_handle", 77) in api.calls


def test_a_process_that_cannot_be_resumed_is_ended(api):
    api.fail["resume_process"] = api_error(5)
    with pytest.raises(OSError):
        winproc.spawn(["tool"], stdout=subprocess.PIPE)
    assert api.proc.returncode == 1
    assert "close-stdout" in api.calls
    assert ("close_handle", 77) in api.calls


def test_ctrl_c_between_creating_and_resuming_leaves_nothing(api):
    api.fail["assign_process"] = KeyboardInterrupt()
    with pytest.raises(KeyboardInterrupt):
        winproc.spawn(["tool"])
    assert api.proc.returncode == 1
    assert "resume_process" not in api.names()


def test_nw32_the_job_kills_on_close_before_anything_is_assigned(api):
    tree = winproc.spawn(["tool", "x"], cwd="W", creationflags=0x10)
    assert api.calls == [
        ("create_job",),
        ("set_kill_on_close", 77),
        "popen",
        ("assign_process", 77, 4242),
        ("resume_process", 4242),
    ]
    assert tree.pid == 4242 and tree.proc is api.proc
    # CREATE_SUSPENDED | CREATE_NEW_PROCESS_GROUP | 부른 쪽의 플래그
    assert api.proc.kwargs == {"cwd": "W", "creationflags": 0x4 | 0x200 | 0x10}


def test_nothing_is_started_when_the_job_cannot_kill_on_close(api):
    api.fail["set_kill_on_close"] = api_error(5)
    with pytest.raises(OSError):
        winproc.spawn(["tool"])
    assert "popen" not in api.calls
    assert ("close_handle", 77) in api.calls


def test_a_missing_tool_raises_what_popen_raised_and_closes_the_job(api):
    api.fail["popen"] = FileNotFoundError(2, "no")
    with pytest.raises(FileNotFoundError):
        winproc.spawn(["tool"])
    assert ("close_handle", 77) in api.calls


def test_a_polite_stop_goes_to_the_group_of_the_leader(api):
    tree = winproc.spawn(["tool"])
    assert tree.ask_to_stop() is True
    assert api.calls[-1] == ("send_ctrl_break", 4242)


def test_no_ctrl_break_is_sent_to_a_group_outside_this_console(api):
    """다른 콘솔의 그룹 번호로 보낸 Ctrl-Break 는 보낸 쪽이 받을 수 있다(Windows 11 에서 잼)."""
    tree = winproc.spawn(["tool"])
    api.console = [1, 2]
    assert tree.ask_to_stop() is False
    api.fail["console_pids"] = api_error(6)  # 콘솔이 없다
    assert tree.ask_to_stop() is False
    del api.fail["console_pids"]
    api.console = [4242]
    api.proc.returncode = 0  # 리더가 끝났다 — 남은 것은 `terminate` 가 끝낸다
    assert tree.ask_to_stop() is False
    assert "send_ctrl_break" not in api.names()


def test_a_ctrl_break_that_cannot_be_sent_says_so(api):
    tree = winproc.spawn(["tool"])
    api.fail["send_ctrl_break"] = api_error(6)
    assert tree.ask_to_stop() is False


def test_a_count_that_cannot_be_read_is_not_empty(api):
    tree = winproc.spawn(["tool"])
    api.active = 3
    assert tree.active() == 3
    api.fail["job_active"] = api_error(5)
    clock = Clock()
    assert tree.active() is None
    assert tree.wait_empty(1.0, clock=clock, sleep=clock.sleep) is False
    assert 101.0 <= clock.now < 101.1


def test_waiting_for_an_empty_tree_ends_when_the_count_is_zero(api):
    tree = winproc.spawn(["tool"])
    api.active = [2, 1, 0]
    clock = Clock()
    assert tree.wait_empty(5.0, clock=clock, sleep=clock.sleep) is True
    assert len(clock.slept) == 2


def test_a_closed_tree_never_uses_its_handle_again(api):
    """닫은 핸들 번호는 다시 쓰인다. 남의 핸들에 끝내기를 보내면 안 된다."""
    tree = winproc.spawn(["tool"])
    assert tree.terminate() is True
    assert api.calls[-1] == ("terminate_job", 77, 1)
    tree.close()
    done = len(api.calls)
    assert api.calls[-1] == ("close_handle", 77)
    tree.close()
    assert (tree.terminate(), tree.active(), tree.ask_to_stop()) == (True, None, False)
    assert len(api.calls) == done


def test_a_handle_that_cannot_be_closed_is_not_a_tree_that_ended(api):
    """닫지 못했으면 커널이 트리를 끝냈는지 모른다. 그 번호로 다시 부르지도 않는다."""
    tree = winproc.spawn(["tool"])
    api.fail["close_handle"] = api_error(6)
    tree.close()
    done = len(api.calls)
    tree.close()
    assert (tree.terminate(), tree.active()) == (False, None)
    assert len(api.calls) == done


def test_leaving_the_with_block_ends_the_tree(api):
    with pytest.raises(KeyboardInterrupt), winproc.spawn(["tool"]):
        raise KeyboardInterrupt
    assert api.calls[-2:] == [("terminate_job", 77, 1), ("close_handle", 77)]


def test_a_tree_that_cannot_be_terminated_says_so(api):
    tree = winproc.spawn(["tool"])
    api.fail["terminate_job"] = api_error(5)
    assert tree.terminate() is False


# ── 프로세스 신원: 가짜 api ──────────────────────────────────────────────────


class FakeProcesses:
    """`OpenProcess` · 기다리기 · 생성 시각만 있는 가짜. 값이 오류면 그 오류를 낸다."""

    ERROR_INVALID_PARAMETER = 87
    ERROR_ACCESS_DENIED = 5
    error_code = staticmethod(winapi.error_code)

    def __init__(self, *, handle=9, ended=False, created=133) -> None:
        self.handle, self.ended, self.created = handle, ended, created
        self.closed: list[int] = []

    def _give(self, value):
        if isinstance(value, OSError):
            raise value
        return value

    def open_process(self, pid):
        return self._give(self.handle)

    def process_ended(self, handle):
        return self._give(self.ended)

    def process_created(self, handle):
        return self._give(self.created)

    def close_handle(self, handle):
        self.closed.append(handle)


@pytest.mark.parametrize(
    ("values", "state", "start"),
    [
        ({}, "alive", "win:133"),
        ({"ended": True}, "gone", None),
        ({"handle": api_error(87)}, "gone", None),
        ({"handle": api_error(5)}, "alive", None),
        ({"handle": api_error(8)}, "unknown", None),
        ({"ended": api_error(6)}, "unknown", None),
        ({"created": api_error(5)}, "alive", None),
    ],
)
def test_a_process_is_looked_up_without_signals(monkeypatch, values, state, start):
    fake = FakeProcesses(**values)
    monkeypatch.setattr(winproc, "winapi", fake)
    monkeypatch.setattr(os, "kill", lambda *a: pytest.fail("os.kill"))
    assert winproc.look_up(1234) == winproc.Process(state, start)
    assert winproc.process_start(1234) == start
    assert fake.closed == ([] if "handle" in values else [9, 9])


@pytest.mark.parametrize("pid", [0, -1, 1 << 32])
def test_a_number_no_process_can_have_is_gone(monkeypatch, pid):
    """DWORD 로 잘리면 남의 pid 가 된다."""
    monkeypatch.setattr(winproc, "winapi", FakeProcesses())
    assert winproc.look_up(pid) == winproc.Process("gone", None)


# ── 파일: 가짜 api 와 시계 ───────────────────────────────────────────────────


def refuse_times(monkeypatch, name: str, count: int, error: OSError) -> list:
    """`os.<name>` 이 `count` 번 거절한 뒤 원래대로 돈다."""
    real, calls = getattr(os, name), []

    def call(*args, **kwargs):
        calls.append(args)
        if len(calls) <= count:
            raise error
        return real(*args, **kwargs)

    monkeypatch.setattr(winfiles.os, name, call)
    return calls


def test_a_refused_replace_is_tried_again(tmp_path, monkeypatch):
    src, dst = tmp_path / "new", tmp_path / "old"
    src.write_text("new")
    dst.write_text("old")
    calls, clock = refuse_times(monkeypatch, "replace", 15, api_error(5)), Clock()
    winfiles.replace(src, dst, clock=clock, sleep=clock.sleep)
    assert dst.read_text() == "new" and not src.exists()
    assert len(calls) == 16 and set(clock.slept) == {0.02}


def test_a_replace_refused_for_two_seconds_raises(tmp_path, monkeypatch):
    src = tmp_path / "new"
    src.write_text("new")
    refuse_times(monkeypatch, "replace", 10**6, api_error(5))
    clock = Clock()
    with pytest.raises(PermissionError):
        winfiles.replace(src, tmp_path / "old", clock=clock, sleep=clock.sleep)
    assert 102.0 <= clock.now < 102.1


@pytest.mark.parametrize("error", [PermissionError(1, "no"), api_error(33)])
def test_a_permission_error_that_is_not_a_busy_file_is_not_retried(tmp_path, monkeypatch, error):
    src, clock = tmp_path / "new", Clock()
    src.write_text("new")
    refuse_times(monkeypatch, "replace", 10**6, error)
    with pytest.raises(PermissionError):
        winfiles.replace(src, tmp_path / "old", clock=clock, sleep=clock.sleep)
    assert clock.slept == []


def test_a_folder_in_the_way_of_a_replace_is_not_waited_for(tmp_path, monkeypatch):
    """파일로 폴더를 덮으려 해도 Windows 는 5 를 준다. 기다려도 풀리지 않는다."""
    src, dst, clock = tmp_path / "new", tmp_path / "folder", Clock()
    src.write_text("new")
    dst.mkdir()
    if sys.platform != "win32":  # 진짜 Windows 는 스스로 거절한다
        refuse_times(monkeypatch, "replace", 10**6, api_error(5))
    with pytest.raises(PermissionError):
        winfiles.replace(src, dst, clock=clock, sleep=clock.sleep)
    assert clock.slept == []


def test_another_replace_error_is_not_retried(tmp_path):
    clock = Clock()
    with pytest.raises(FileNotFoundError):
        winfiles.replace(tmp_path / "none", tmp_path / "old", clock=clock, sleep=clock.sleep)
    assert clock.slept == []


def test_a_folder_with_read_only_files_is_removed(tmp_path):
    top = tmp_path / "ws"
    (top / "a" / "b").mkdir(parents=True)
    locked = top / "a" / "b" / "ro.txt"
    locked.write_text("x")
    locked.chmod(stat.S_IREAD)
    assert winfiles.remove_tree(top) is True
    assert not top.exists()
    assert winfiles.remove_tree(top) is True  # 없으면 지워진 것이다


def test_a_folder_that_stays_is_given_up_after_two_seconds(tmp_path, monkeypatch):
    top = tmp_path / "ws"
    top.mkdir()
    monkeypatch.setattr(winfiles.shutil, "rmtree", lambda *a, **k: None)
    clock = Clock()
    assert winfiles.remove_tree(top, clock=clock, sleep=clock.sleep) is False
    assert 102.0 <= clock.now < 102.1
    assert top.exists()


def slow_first_sweep(monkeypatch, clock: Clock, *, skip: bool) -> None:
    """첫 훑기가 5 초 걸린다. `skip` 이면 그 훑기는 아무것도 못 지운다."""
    real, calls = winfiles.shutil.rmtree, []

    def rmtree(*args, **kwargs):
        calls.append(args)
        if len(calls) == 1:
            clock.now += 5.0
            if skip:
                return
        real(*args, **kwargs)

    monkeypatch.setattr(winfiles.shutil, "rmtree", rmtree)


def test_a_slow_first_sweep_still_leaves_time_to_try_again(tmp_path, monkeypatch):
    """2 초는 다시 하는 시간이다. 큰 폴더를 오래 훑었다고 잠깐 막힌 파일을 포기하지 않는다."""
    top, clock = tmp_path / "ws", Clock()
    top.mkdir()
    slow_first_sweep(monkeypatch, clock, skip=True)
    assert winfiles.remove_tree(top, clock=clock, sleep=clock.sleep) is True
    assert not top.exists()


def test_a_folder_that_cannot_be_looked_at_is_not_removed(tmp_path, monkeypatch):
    """`os.path.lexists` 는 볼 수 없는 경로에도 거짓이다. 「없다」만 지워진 것이다."""
    top, clock = tmp_path / "ws", Clock()
    top.mkdir()
    (top / "f").write_text("x")
    real = os.lstat

    def lstat(path, **kwargs):
        if os.fspath(path) == os.fspath(top):
            raise PermissionError(13, "no")
        return real(path, **kwargs)

    with monkeypatch.context() as patch:
        patch.setattr(winfiles.os, "lstat", lstat)
        answer = winfiles.remove_tree(top, clock=clock, sleep=clock.sleep)
    assert answer is False
    assert (top / "f").exists()


def test_the_retired_rmtree_argument_is_used_only_where_it_is_the_only_one(tmp_path, monkeypatch):
    """`onerror` 는 3.12 부터 쓰지 말라는 인자고 `onexc` 는 3.11 에 없다."""
    top, seen, real = tmp_path / "ws", [], winfiles.shutil.rmtree
    top.mkdir()

    def rmtree(path, **kwargs):
        seen.extend(kwargs)
        real(path, **kwargs)

    monkeypatch.setattr(winfiles.shutil, "rmtree", rmtree)
    assert winfiles.remove_tree(top) is True
    assert seen == ["onexc" if sys.version_info >= (3, 12) else "onerror"]


def test_removing_a_link_leaves_what_it_points_at(tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep").write_text("x")
    link = tmp_path / "link"
    try:
        link.symlink_to(outside, target_is_directory=True)
    except OSError:
        pytest.skip("this account cannot create symbolic links")
    assert winfiles.is_reparse(link)
    assert winfiles.remove_tree(link) is True
    assert not os.path.lexists(link) and (outside / "keep").exists()


@pytest.mark.parametrize(
    ("attributes", "tag", "mode", "expected"),
    [
        (0x10, 0, stat.S_IFDIR, False),
        (0x410, 0xA0000003, stat.S_IFDIR, True),  # 정션
        (0x420, 0xA000000C, stat.S_IFLNK, True),  # 심링크
        (0x420, 0x9000001A, stat.S_IFREG, False),  # 클라우드 파일 — 다른 곳을 가리키지 않는다
        (0x410, 0, stat.S_IFDIR, True),  # 꼬리표를 모르면 링크로 센다
    ],
)
def test_only_reparse_points_that_lead_elsewhere_are_links(
    monkeypatch, attributes, tag, mode, expected
):
    found = SimpleNamespace(st_file_attributes=attributes, st_reparse_tag=tag, st_mode=mode)
    with monkeypatch.context() as patch:
        patch.setattr(winfiles.os, "lstat", lambda path: found)
        answer = winfiles.is_reparse("x")
    assert answer is expected


def test_a_path_that_cannot_be_looked_at_counts_as_a_link(tmp_path):
    assert winfiles.is_reparse(tmp_path / "none") is True
    assert winfiles.is_reparse(tmp_path) is False


ME = "S-1-5-21-1-2-3-1001"


def descriptor(monkeypatch, sddl) -> None:
    """DACL 읽기를 바꿔 끼운다. `sddl` 이 오류면 그 오류를 낸다."""

    def read(target):
        if isinstance(sddl, OSError):
            raise sddl
        return sddl

    def full_sid(text):
        known = {"BU": "S-1-5-32-545", "LA": ME}
        if text not in known and not text.startswith("S-1-"):
            raise api_error(1337)
        return known.get(text, text)

    fake = SimpleNamespace(
        read_sddl=read, user_sid=lambda: ME, full_sid=full_sid, error_code=winapi.error_code
    )
    monkeypatch.setattr(winfiles, "winapi", fake)


def test_a_private_file_has_no_problem(monkeypatch, tmp_path):
    descriptor(monkeypatch, winrules.private_sddl(ME))
    assert winfiles.private_problem(tmp_path) is None
    # 내 계정이 줄임말로 적혀 있어도 나다(기본 제공 관리자 계정)
    descriptor(monkeypatch, "O:LAD:P(A;;FA;;;LA)(A;;FA;;;SY)")
    assert winfiles.private_problem(tmp_path) is None


def test_a_file_others_can_open_names_who(monkeypatch, tmp_path):
    descriptor(monkeypatch, f"O:{ME}D:(A;;FA;;;{ME})(A;;FR;;;BU)")
    assert "S-1-5-32-545" in (winfiles.private_problem(tmp_path) or "")
    line = winfiles.private_fix(tmp_path)
    assert line.startswith(f'icacls "{tmp_path}" /inheritance:r /grant:r "*{ME}:')
    assert line.count("S-1-5-32-545") == 1


@pytest.mark.parametrize("sddl", [api_error(5), "", "garbage", f"O:{ME}"])
def test_an_access_list_that_cannot_be_read_is_a_problem(monkeypatch, tmp_path, sddl):
    descriptor(monkeypatch, sddl)
    assert "cannot be read" in (winfiles.private_problem(tmp_path) or "")
    assert "icacls" in winfiles.private_fix(tmp_path)


def test_the_line_to_type_is_given_even_when_my_account_is_unknown(monkeypatch, tmp_path):
    """오류 안내를 만드는 중이다. 여기서 예외가 나면 원래 오류가 가려진다."""

    def unknown():
        raise api_error(5)

    descriptor(monkeypatch, f"O:{ME}D:(A;;FA;;;{ME})(A;;FR;;;BU)")
    monkeypatch.setattr(winfiles.winapi, "user_sid", unknown)
    assert '/grant:r "*S-1-3-4:' in winfiles.private_fix(tmp_path)  # OWNER RIGHTS


def test_a_principal_without_a_known_sid_is_a_stranger(monkeypatch, tmp_path):
    descriptor(monkeypatch, f"O:{ME}D:(A;;FA;;;{ME})(A;;FR;;;ZZ)")
    assert "ZZ" in (winfiles.private_problem(tmp_path) or "")


# ── 여기부터 진짜 Windows ────────────────────────────────────────────────────

#: venv 의 `python.exe` 는 진짜 인터프리터를 자식으로 띄운다(M1b). pid 하나를 다루려고 바탕
#: 인터프리터를 바로 띄운다. 모든 자식은 60초 뒤 스스로 끝난다 — 시험이 죽어도 남지 않는다.
PYTHON = getattr(sys, "_base_executable", sys.executable)
SLEEPER = "import time; time.sleep(60)"
#: 콘솔에서 떼어 낸 손자를 띄우고 두 pid 를 찍는 리더
LEADER = f"""
import os, subprocess, sys, time
none = subprocess.DEVNULL
kid = subprocess.Popen(
    [sys.executable, "-c", {SLEEPER!r}], creationflags=0x8, stdin=none, stdout=none, stderr=none
)
print(os.getpid(), kid.pid, flush=True)
time.sleep(60)
"""
#: 트리를 쥐고 자기 pid 와 트리의 pid 를 찍는 프로세스
HOLDER = f"""
import os, subprocess, sys, time
from remote_ci_monitor import winproc
tree = winproc.spawn([sys.executable, "-c", {LEADER!r}], stdout=subprocess.PIPE, text=True)
print(os.getpid(), tree.proc.stdout.readline().strip(), flush=True)
time.sleep(60)
"""
#: 트리를 쥔 프로세스와 상관없는 프로세스를 함께 띄우는 바깥
OUTER = f"""
import os, subprocess, sys, time
holder = subprocess.Popen([sys.executable, "-c", {HOLDER!r}], stdout=subprocess.PIPE, text=True)
other = subprocess.Popen([sys.executable, "-c", {SLEEPER!r}])
print(os.getpid(), other.pid, holder.stdout.readline().strip(), flush=True)
time.sleep(60)
"""


def child_env() -> dict[str, str]:
    return {**os.environ, "PYTHONPATH": str(SRC), "PYTHONUTF8": "1"}


class Watched:
    """시험이 띄운 프로세스들. pid 가 아니라 핸들로 본다 — 끝난 pid 는 다시 쓰인다.

    시험할 모듈을 쓰지 않고 Windows 를 직접 부른다."""

    def __init__(self) -> None:
        import ctypes

        self.kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
        self.kernel32.OpenProcess.restype = ctypes.c_void_p
        for name in ("WaitForSingleObject", "TerminateProcess"):
            getattr(self.kernel32, name).argtypes = (ctypes.c_void_p, ctypes.c_uint32)
        self.kernel32.CloseHandle.argtypes = (ctypes.c_void_p,)
        self.handles: dict[int, int] = {}

    def add(self, *pids: int) -> None:
        for pid in pids:
            handle = self.kernel32.OpenProcess(0x100000 | 0x1000 | 0x1, False, pid)
            assert handle, "a process to watch is not there"
            self.handles[pid] = handle

    def alive(self, *pids: int) -> list[int]:
        return self.left_after(0.0, *pids)

    def left_after(self, seconds: float, *pids: int) -> list[int]:
        """`seconds` 안에 안 끝난 것. 커널이 깨워 주므로 끝나는 대로 돌아온다."""
        deadline = time.monotonic() + seconds
        left = []
        for pid in pids:
            wait = max(0, int((deadline - time.monotonic()) * 1000))
            if self.kernel32.WaitForSingleObject(self.handles[pid], wait) != 0:
                left.append(pid)
        return left

    def kill(self, pid: int) -> None:
        assert self.kernel32.TerminateProcess(self.handles[pid], 9)

    def close(self) -> None:
        for handle in self.handles.values():
            self.kernel32.TerminateProcess(handle, 9)
            self.kernel32.CloseHandle(handle)


@pytest.fixture
def watched():
    group = Watched()
    yield group
    group.close()


def pids_of(stream) -> list[int]:
    line = stream.readline()
    assert line.strip(), "the process ended before it said its pids"
    return [int(p) for p in line.split()]


@windows_only
def test_nw32_a_killed_holder_takes_the_detached_grandchild_with_it(watched):
    with subprocess.Popen(
        [PYTHON, "-c", HOLDER], stdout=subprocess.PIPE, text=True, env=child_env()
    ) as holder:
        mine, leader, kid = pids_of(holder.stdout)
        watched.add(mine, leader, kid)
        assert watched.alive(mine, leader, kid) == [mine, leader, kid]
        watched.kill(mine)
        left = watched.left_after(5.0, leader, kid)
        assert left == []


@windows_only
def test_nw79_an_inner_tree_dies_alone_inside_an_outer_job(watched):
    tree = winproc.spawn([PYTHON, "-c", OUTER], stdout=subprocess.PIPE, text=True, env=child_env())
    with tree, tree.proc.stdout:
        outer, other, holder, leader, kid = pids_of(tree.proc.stdout)
        watched.add(outer, other, holder, leader, kid)
        assert tree.active() == 5
        watched.kill(holder)
        assert watched.left_after(5.0, leader, kid) == []
        # 쥔 프로세스는 자기 핸들을 닫는 중에 안쪽을 끝낸다 — 그것까지 사라진 뒤에 수를 센다
        assert watched.left_after(5.0, holder) == []
        # 다른 검사가 도는 컴퓨터에서 이 수가 한 번 3 이었다. 한 번만 읽지 않고 2 가 되는지 본다
        until = time.monotonic() + 5.0
        while tree.active() != 2 and time.monotonic() < until:
            time.sleep(0.01)
        assert tree.active() == 2
        assert watched.alive(outer, other) == [outer, other]
        assert tree.terminate() is True
        assert tree.wait_empty(5.0) is True
        assert watched.left_after(5.0, outer, other) == []


@windows_only
def test_a_real_process_the_job_refuses_never_runs(tmp_path, monkeypatch):
    """배정이 실패한 진짜 명령은 첫 줄도 돌지 않는다."""
    started: list[subprocess.Popen] = []
    real = subprocess.Popen

    def popen(*args, **kwargs):
        started.append(real(*args, **kwargs))
        return started[-1]

    def refuse(job, pid):
        raise api_error(5)

    monkeypatch.setattr(winproc.subprocess, "Popen", popen)
    monkeypatch.setattr(winapi, "assign_process", refuse)
    marker = tmp_path / "ran"
    with pytest.raises(OSError):
        winproc.spawn([PYTHON, "-c", f"open({str(marker)!r}, 'w').close()"])
    assert started[0].wait(timeout=5) == 1
    assert not marker.exists()


@windows_only
def test_a_command_keeps_its_exit_code_and_its_leftovers_end(watched):
    code = LEADER.replace("time.sleep(60)\n", "os._exit(0xC0000005 - 2**32)\n")
    with winproc.spawn([PYTHON, "-c", code], stdout=subprocess.PIPE, text=True) as tree:
        with tree.proc.stdout:
            _, kid = pids_of(tree.proc.stdout)
        watched.add(kid)
        assert tree.proc.wait(timeout=10) == 3221225477
        assert tree.active() == 1
        assert watched.alive(kid) == [kid]
    assert watched.left_after(5.0, kid) == []


#: 자기 숨은 콘솔에서 Ctrl-Break 를 보내는 프로세스. pytest 의 콘솔로는 아무것도 보내지 않는다
BREAKER = """
import signal, subprocess, sys, time
from remote_ci_monitor import winproc
hits = []
signal.signal(signal.SIGBREAK, lambda *a: hits.append(1))
LISTENER = '''
import signal, sys, time
signal.signal(signal.SIGBREAK, lambda *a: sys.exit(5))
print("ready", flush=True)
for _ in range(600):
    time.sleep(0.1)
'''
def tree(**kw):
    made = winproc.spawn([sys.executable, "-c", LISTENER], stdout=subprocess.PIPE, text=True, **kw)
    made.proc.stdout.readline()
    return made
polite = tree()
print("sent", polite.ask_to_stop(), polite.proc.wait(timeout=10))
hidden = tree(creationflags=0x08000000)  # 자기 콘솔을 갖는다
print("other console", hidden.ask_to_stop())
for _ in range(50):
    time.sleep(0.01)
print("self", len(hits), "hidden", hidden.proc.poll())
hidden.terminate()
print("terminated", hidden.proc.wait(timeout=10), hidden.wait_empty(5.0))
"""


@windows_only
def test_a_real_ctrl_break_reaches_only_the_tree_of_this_console():
    done = subprocess.run(
        [PYTHON, "-c", BREAKER],
        creationflags=0x08000000,
        env=child_env(),
        capture_output=True,
        text=True,
        timeout=15,
    )
    assert done.stdout.splitlines() == [
        "sent True 5",
        "other console False",
        "self 0 hidden None",
        "terminated 1 True",
    ], done.stderr


@windows_only
def test_a_real_process_is_looked_up_by_its_creation_time():
    with subprocess.Popen([PYTHON, "-c", "input()"], stdin=subprocess.PIPE) as first:
        found = winproc.look_up(first.pid)
        assert found.state == winproc.ALIVE
        assert found.start is not None and found.start.removeprefix("win:").isdigit()
        assert winproc.look_up(first.pid) == found
        assert winproc.process_start(os.getpid()) not in (None, found.start)
        # `OpenProcess` 는 pid 의 아래 두 비트를 버린다 — 없는 pid 가 이웃을 열면 안 된다
        assert winproc.look_up(first.pid + 1).state == winproc.GONE
        first.communicate(b"\n", timeout=10)
        # `first` 가 아직 핸들을 쥐고 있어 pid 는 열린다. 그래도 끝난 프로세스다
        assert winproc.look_up(first.pid) == winproc.Process(winproc.GONE, None)


@windows_only
def test_the_job_handle_is_not_inherited():
    import ctypes

    job = winapi.create_job()
    try:
        flags = ctypes.c_uint32(0xFFFF)
        kernel32 = ctypes.WinDLL("kernel32")
        assert kernel32.GetHandleInformation(ctypes.c_void_p(job), ctypes.byref(flags))
        assert flags.value == 0
        assert winapi.job_active(job) == 0
    finally:
        winapi.close_handle(job)


@windows_only
def test_a_stop_from_another_thread_never_meets_a_closed_handle():
    """취소는 다른 스레드에서 온다. 닫기와 겹쳐도 예외 없이 끝나고 트리는 비어 있다."""
    tree = winproc.spawn([PYTHON, "-c", SLEEPER])
    errors: list[BaseException] = []

    def stop() -> None:
        try:
            for _ in range(200):
                tree.active()
                tree.terminate()
        except BaseException as e:  # noqa: BLE001 — 스레드의 예외를 시험으로 옮긴다
            errors.append(e)

    threads = [threading.Thread(target=stop) for _ in range(4)]
    for thread in threads:
        thread.start()
    tree.close()
    for thread in threads:
        thread.join(timeout=10)
    assert errors == []
    assert tree.proc.wait(timeout=5) is not None
    assert tree.active() is None


@windows_only
def test_a_real_handle_that_stays_open_is_not_called_ended(watched):
    """닫기를 막아 둔 핸들은 `CloseHandle` 이 실패하고 트리는 살아 있다."""
    import ctypes

    kernel32 = ctypes.WinDLL("kernel32", use_last_error=True)
    tree = winproc.spawn([PYTHON, "-c", SLEEPER])
    watched.add(tree.pid)
    job = ctypes.c_void_p(tree._job)
    protect = 0x2  # HANDLE_FLAG_PROTECT_FROM_CLOSE
    assert kernel32.SetHandleInformation(job, protect, protect)
    try:
        tree.close()
        assert watched.alive(tree.pid) == [tree.pid]
        assert tree.terminate() is False
    finally:
        kernel32.SetHandleInformation(job, protect, 0)
        kernel32.CloseHandle(job)
    assert watched.left_after(5.0, tree.pid) == []
    tree.proc.wait(timeout=5)


@windows_only
def test_this_account_has_a_sid_and_a_profile_folder():
    assert winapi.user_sid().startswith("S-1-5-")
    assert winapi.full_sid("BU") == "S-1-5-32-545"
    assert os.path.samefile(winapi.user_profile_dir(), REAL_PROFILE)
    assert winapi.long_paths_enabled() in (True, False)


@windows_only
def test_a_private_file_is_private_from_its_first_byte(tmp_path):
    fd = winfiles.create_private(tmp_path / "token")
    try:
        # 아직 한 바이트도 안 썼을 때 이미 비공개다
        assert winfiles.private_problem(fd) is None
        acl = winrules.parse_sddl(winapi.read_sddl(fd))
        assert acl.protected and len(acl.allowed) == 3
        os.write(fd, b"a\nb\n")
    finally:
        os.close(fd)
    assert (tmp_path / "token").read_bytes() == b"a\nb\n"
    assert winfiles.private_problem(tmp_path / "token") is None
    with pytest.raises(FileExistsError):
        winfiles.create_private(tmp_path / "token")


@windows_only
def test_writing_a_private_file_replaces_one_others_could_read(tmp_path):
    target = tmp_path / "한글 설정.toml"
    target.write_text("old")
    subprocess.run(
        ["icacls", str(target), "/grant", "*S-1-5-32-545:R"], check=True, capture_output=True
    )
    assert winfiles.private_problem(target) is not None
    winfiles.write_private(target, b"secret = 1\n")
    assert target.read_bytes() == b"secret = 1\n"
    assert winfiles.private_problem(target) is None
    assert [p.name for p in tmp_path.iterdir()] == [target.name]


@windows_only
def test_a_failed_private_write_leaves_no_temporary_file(tmp_path, monkeypatch):
    refuse_times(monkeypatch, "replace", 10**6, api_error(5))
    clock = Clock()
    with pytest.raises(PermissionError):
        winfiles.write_private(tmp_path / "t", b"x", clock=clock, sleep=clock.sleep)
    assert list(tmp_path.iterdir()) == []


@windows_only
def test_files_in_a_private_folder_are_private(tmp_path):
    folder = tmp_path / "private"
    winfiles.make_private_folder(folder)
    assert winfiles.private_problem(folder) is None
    (folder / "plain").write_text("x")
    assert winfiles.private_problem(folder / "plain") is None
    with pytest.raises(FileExistsError):
        winfiles.make_private_folder(folder)


@windows_only
def test_the_printed_line_makes_an_opened_file_private_again(tmp_path):
    target = tmp_path / "빈칸 든 token"
    winfiles.write_private(target, b"x")
    for who in ("*S-1-5-32-545:R", "*S-1-5-4:R"):
        subprocess.run(["icacls", str(target), "/grant", who], check=True, capture_output=True)
    problem = winfiles.private_problem(target) or ""
    assert "S-1-5-32-545" in problem and "S-1-5-4" in problem
    subprocess.run(winfiles.private_fix(target), check=True, capture_output=True)
    assert winfiles.private_problem(target) is None


@windows_only
def test_the_line_without_my_account_still_lets_the_owner_in(tmp_path, monkeypatch):
    target = tmp_path / "token"
    winfiles.write_private(target, b"x")
    subprocess.run(
        ["icacls", str(target), "/grant", "*S-1-5-32-545:R"], check=True, capture_output=True
    )

    def unknown():
        raise api_error(5)

    with monkeypatch.context() as patch:
        patch.setattr(winapi, "user_sid", unknown)
        line = winfiles.private_fix(target)
    subprocess.run(line, check=True, capture_output=True)
    assert winfiles.private_problem(target) is None
    assert target.read_bytes() == b"x"


LOCKER = """
import sys, time
from remote_ci_monitor import winfiles
fd = winfiles.try_lock(sys.argv[1])
print("locked" if fd is not None else "busy", flush=True)
time.sleep(60)
"""


@windows_only
def test_a_lock_keeps_others_out_until_its_process_is_killed(tmp_path):
    path = tmp_path / "s1" / "lock"
    path.parent.mkdir()
    with subprocess.Popen(
        [PYTHON, "-c", LOCKER, str(path)], stdout=subprocess.PIPE, text=True, env=child_env()
    ) as first:
        try:
            assert first.stdout.readline().strip() == "locked"
            assert winfiles.try_lock(path) is None
            clock = Clock()
            with pytest.raises(TimeoutError):
                winfiles.wait_lock(path, 1.0, clock=clock, sleep=clock.sleep)
            assert 101.0 <= clock.now < 101.1
        finally:
            first.kill()
        fd = winfiles.wait_lock(path, 5.0)
    try:
        # 공유 삭제 핸들이라 잠근 채로 폴더가 지워진다(M3a)
        assert winfiles.remove_tree(path.parent) is True
    finally:
        winfiles.unlock(fd)


@windows_only
def test_an_unlocked_file_can_be_locked_again(tmp_path):
    fd = winfiles.try_lock(tmp_path / "lock")
    assert fd is not None and winfiles.try_lock(tmp_path / "lock") is None
    winfiles.unlock(fd)
    again = winfiles.try_lock(tmp_path / "lock")
    assert again is not None
    winfiles.unlock(again)
    assert winfiles.try_lock(tmp_path / "no folder" / "lock") is None
    with pytest.raises(OSError):
        winfiles.wait_lock(tmp_path / "no folder" / "lock")


@windows_only
def test_a_file_being_read_is_replaced_once_the_reader_is_done(tmp_path):
    src, dst = tmp_path / "new", tmp_path / "old"
    src.write_text("new")
    dst.write_text("old")
    reader = dst.open()
    clock = Clock()

    def sleep(seconds: float) -> None:
        clock.sleep(seconds)
        if len(clock.slept) == 3:
            reader.close()

    winfiles.replace(src, dst, clock=clock, sleep=sleep)
    assert dst.read_text() == "new" and len(clock.slept) == 3


@windows_only
def test_a_file_held_through_a_slow_first_sweep_is_removed_once_it_is_free(tmp_path, monkeypatch):
    top, clock = tmp_path / "ws", Clock()
    top.mkdir()
    (top / "held").write_text("x")
    slow_first_sweep(monkeypatch, clock, skip=False)
    reader = (top / "held").open()

    def sleep(seconds: float) -> None:
        clock.sleep(seconds)
        reader.close()

    try:
        assert winfiles.remove_tree(top, clock=clock, sleep=sleep) is True
    finally:
        reader.close()
    assert not top.exists() and len(clock.slept) == 1


@windows_only
def test_a_real_folder_that_refuses_to_be_looked_at_is_not_removed(tmp_path):
    """파이썬은 거절된 폴더를 부모의 목록에서 다시 찾으므로 둘 다 막는다."""
    parent = tmp_path / "parent"
    top = parent / "ws"
    top.mkdir(parents=True)
    (top / "f").write_text("x")
    denied = {top: "(RA,RD)", parent: "(RD)"}
    clock = Clock()
    try:
        for path, rights in denied.items():
            subprocess.run(
                ["icacls", str(path), "/deny", f"*S-1-1-0:{rights}"],
                check=True,
                capture_output=True,
            )
        with pytest.raises(PermissionError):
            os.lstat(top)
        answer = winfiles.remove_tree(top, clock=clock, sleep=clock.sleep)
    finally:
        for path in (parent, top):
            subprocess.run(["icacls", str(path), "/remove:d", "*S-1-1-0"], capture_output=True)
    assert answer is False
    assert (top / "f").exists()


def make_junction(link: Path, target: Path) -> None:
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(link), str(target)], check=True, capture_output=True
    )


@windows_only
def test_removing_a_junction_keeps_the_files_behind_it(tmp_path):
    outside, top = tmp_path / "outside", tmp_path / "ws"
    outside.mkdir()
    top.mkdir()
    keep = outside / "keep"
    keep.write_text("x")
    keep.chmod(stat.S_IREAD)
    try:
        make_junction(top / "j", outside)
        assert winfiles.is_reparse(top / "j") and not winfiles.is_reparse(top)
        assert winfiles.remove_tree(top) is True
        make_junction(tmp_path / "j2", outside)
        assert winfiles.remove_tree(tmp_path / "j2") is True
        assert not os.path.lexists(tmp_path / "j2")
        assert keep.read_text() == "x"
        assert not os.access(keep, os.W_OK), "바깥 파일의 읽기 전용을 풀었다"
    finally:
        keep.chmod(stat.S_IWRITE)


@windows_only
@pytest.mark.parametrize("kind", ["junction", "symlink"])
def test_a_read_only_link_is_removed_and_its_target_stays_read_only(tmp_path, kind):
    """Windows 의 `os.chmod` 는 링크 자신을 고친다. 풀지 않으면 그 링크는 지워지지 않는다."""
    outside, top = tmp_path / "outside", tmp_path / "ws"
    outside.mkdir()
    top.mkdir()
    links = [top / "inside", tmp_path / "alone"]
    clock = Clock()
    outside.chmod(stat.S_IREAD)
    try:
        for link in links:
            if kind == "junction":
                make_junction(link, outside)
            else:
                try:
                    link.symlink_to(outside, target_is_directory=True)
                except OSError:
                    pytest.skip("this account cannot create symbolic links")
            link.chmod(stat.S_IREAD)
            assert link.lstat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY
        for path in (top, links[1]):
            assert winfiles.remove_tree(path, clock=clock, sleep=clock.sleep) is True
            assert not os.path.lexists(path)
        assert outside.stat().st_file_attributes & stat.FILE_ATTRIBUTE_READONLY
    finally:
        for path in (outside, *links):
            if os.path.lexists(path):
                path.chmod(stat.S_IWRITE)


@windows_only
def test_an_opened_file_knows_whether_it_is_inside_a_folder(tmp_path):
    """검사와 열기 사이에 폴더가 정션으로 바뀌어도 연 핸들은 진짜 자리를 말한다."""
    inside, outside = tmp_path / "ws", tmp_path / "ws-other"
    for folder in (inside, outside):
        folder.mkdir()
        (folder / "f").write_text("x")
    make_junction(inside / "j", outside)
    for path, expected in ((inside / "f", True), (inside / "j" / "f", False)):
        fd = os.open(path, os.O_RDONLY | os.O_BINARY)
        try:
            assert winfiles.opened_inside(fd, inside) is expected
        finally:
            os.close(fd)
