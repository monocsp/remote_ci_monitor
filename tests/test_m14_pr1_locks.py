"""M14 PR1 — flock 여섯 자리가 Windows 에서 `winfiles` 의 잠금을 쓴다 (`docs/m14-workplan.md` §4.2).

잠금은 데이터 밖의 한 바이트(자리 `2**40`)이고 `msvcrt.locking` 은 파일의 지금 위치부터 잠그므로,
잠그기 전에 그 자리로 가고 잠근 뒤에 0 으로 돌아온다(결정 738, F60).

`locks` 는 두 가지로 돈다. `fake` 는 `msvcrt` 와 `winapi.open_shared` 를 바꿔 끼워 어느 OS 에서나
돌고(`rcm/ci` 의 변이가 이 짝을 쓴다), `real` 은 진짜 Windows API 를 써서 Windows 에서만 돈다.
"""

from __future__ import annotations

import errno
import os
import subprocess
import sys
import time
from pathlib import Path

import pytest

import remote_ci_monitor
from remote_ci_monitor import (
    become,
    config_lock,
    install,
    leave_marker,
    winapi,
    winfiles,
    worker_helper,
)

SRC = Path(remote_ci_monitor.__file__).resolve().parents[1]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
LOCK_BYTE = 2**40
BINARY = getattr(os, "O_BINARY", 0)


class FakeMsvcrt:
    """`msvcrt.locking` 의 흉내: 같은 파일의 겹치는 자리를 다른 fd 가 잠그면 EACCES 다. 부른 자리를
    `calls` 에, 잠긴 구간을 `locks` 에 남긴다."""

    LK_UNLCK, LK_LOCK, LK_NBLCK = 0, 1, 2

    def __init__(self) -> None:
        self.calls: list[tuple[int, int, int]] = []  # (모드, 지금 위치, 바이트 수)
        self.locks: list[tuple[tuple[int, int], int, int, int]] = []  # (파일, 시작, 끝, fd)

    def locking(self, fd: int, mode: int, count: int) -> None:
        at = os.lseek(fd, 0, os.SEEK_CUR)
        found = os.fstat(fd)
        key = (found.st_dev, found.st_ino)
        self.calls.append((mode, at, count))
        if mode == self.LK_UNLCK:
            self.locks[:] = [lock for lock in self.locks if not (lock[3] == fd and lock[1] == at)]
            return
        for other, start, end, _ in self.locks:
            if other == key and start < at + count and at < end:
                raise PermissionError(errno.EACCES, "locked")
        self.locks.append((key, at, at + count, fd))


@pytest.fixture(params=["fake", "real"])
def locks(request, monkeypatch):
    """`fake` 면 가짜 `msvcrt` (부른 것을 기록), `real` 이면 None — 진짜 Windows 에서만 돈다."""
    if request.param == "real":
        if sys.platform != "win32":
            pytest.skip("real Windows API")
        return None
    return fake_windows(monkeypatch)


def fake_windows(monkeypatch) -> FakeMsvcrt:
    fake = FakeMsvcrt()
    monkeypatch.setitem(sys.modules, "msvcrt", fake)
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(
        winapi,
        "open_shared",
        lambda path: os.open(path, os.O_RDWR | os.O_CREAT | BINARY, 0o600),
    )
    return fake


@pytest.fixture
def fake(monkeypatch) -> FakeMsvcrt:
    return fake_windows(monkeypatch)


def deny_open(monkeypatch) -> None:
    """잠금 파일을 열 수 없다(쓰기 거부) — `winapi.open_shared` 가 EACCES 를 낸다."""

    def refuse(path):
        raise PermissionError(errno.EACCES, "denied", os.fspath(path))

    monkeypatch.setattr(winapi, "open_shared", refuse)


# ── WM122 · WM95: 잠금의 자리 ────────────────────────────────────────────────


def test_wm122_try_lock_and_unlock_leave_the_position_at_zero_and_the_size_alone(fake, tmp_path):
    path = tmp_path / "lock"
    fd = winfiles.try_lock(path)  # 빈 잠금 파일
    assert fd is not None
    assert os.lseek(fd, 0, os.SEEK_CUR) == 0
    assert os.fstat(fd).st_size == 0
    winfiles.unlock(fd)
    assert path.stat().st_size == 0
    path.write_bytes(b"0123456789abc")  # 데이터가 든 파일
    fd = winfiles.try_lock(path)
    assert fd is not None
    assert os.lseek(fd, 0, os.SEEK_CUR) == 0
    assert os.fstat(fd).st_size == 13
    winfiles.unlock(fd)
    assert path.stat().st_size == 13


def test_wm122_the_position_is_zero_for_the_real_api_too(tmp_path):
    if sys.platform != "win32":
        pytest.skip("real Windows API")
    path = tmp_path / "lock"
    fd = winfiles.try_lock(path)
    assert fd is not None
    try:
        assert os.lseek(fd, 0, os.SEEK_CUR) == 0
        assert os.fstat(fd).st_size == 0
    finally:
        winfiles.unlock(fd)
    assert path.stat().st_size == 0


def test_wm95_the_lock_byte_lies_outside_the_data_and_the_data_stays_readable(fake, tmp_path):
    path = tmp_path / "left.lock"
    path.write_bytes(b"0123456789abc")
    fd = winfiles.try_lock(path)
    assert fd is not None
    try:
        assert fake.calls == [(fake.LK_NBLCK, LOCK_BYTE, 1)]
        (_, start, end, _) = fake.locks[0]
        assert start >= path.stat().st_size and end == start + 1
        assert path.read_bytes() == b"0123456789abc"  # 다른 핸들이 데이터를 읽는다
    finally:
        winfiles.unlock(fd)
    # 풀 때도 같은 자리다 — 0 번 바이트를 푸는 척하지 않는다
    assert fake.calls[-1] == (fake.LK_UNLCK, LOCK_BYTE, 1) and fake.locks == []


def test_wm95_another_process_reads_the_data_of_a_locked_file(tmp_path):
    if sys.platform != "win32":
        pytest.skip("real Windows API")
    path = tmp_path / "left.lock"
    path.write_bytes(b"0123456789abc")
    fd = winfiles.try_lock(path)
    assert fd is not None
    try:
        done = subprocess.run(
            [sys.executable, "-c", "import sys; print(open(sys.argv[1], 'rb').read().decode())"]
            + [str(path)],
            capture_output=True,
            text=True,
            timeout=60,
            env={**os.environ, "PYTHONPATH": str(SRC)},
        )
        assert (done.returncode, done.stdout.strip()) == (0, "0123456789abc"), done.stderr
        assert path.stat().st_size == 13
    finally:
        winfiles.unlock(fd)


# ── WM9: lock_state ─────────────────────────────────────────────────────────


def test_wm9_lock_state_tells_mine_from_held_from_unknown(locks, tmp_path):
    path = tmp_path / "lock"
    state, fd = winfiles.lock_state(path)
    assert state == "mine" and isinstance(fd, int)
    try:
        assert winfiles.lock_state(path) == ("held", None)
    finally:
        winfiles.unlock(fd)
    again = winfiles.lock_state(path)
    assert again[0] == "mine"
    winfiles.unlock(again[1])
    assert winfiles.lock_state(tmp_path / "no folder" / "lock") == ("unknown", None)


# ── WM3: config_lock ────────────────────────────────────────────────────────


def test_wm3_a_second_config_lock_waits_says_so_and_goes_on_after_the_first_lets_go(
    locks, tmp_path
):
    config = tmp_path / "worker.toml"
    first = config_lock.hold(config)
    first.__enter__()
    lines: list[str] = []
    polls: list[float] = []

    def sleep(seconds: float) -> None:
        polls.append(seconds)
        if len(polls) == 3:
            first.__exit__(None, None, None)

    inside: list[int] = []
    with config_lock.hold(config, say=lines.append, sleep=sleep):
        inside.append(len(polls))
    assert lines == [f"waiting for another rcm process that is changing {config}"]
    assert inside == [3] and polls == [config_lock.POLL_SECONDS] * 3  # 놓은 뒤에야 들어왔다
    with config_lock.hold(config):  # 둘째가 놓은 뒤에는 누구든 쥔다
        pass


def test_wm3_the_wait_says_it_again_every_minute(fake, tmp_path):
    config = tmp_path / "worker.toml"
    first = config_lock.hold(config)
    first.__enter__()
    clock = [0.0]
    lines: list[str] = []

    def sleep(seconds: float) -> None:
        clock[0] += 30.0
        if clock[0] >= 130.0:
            first.__exit__(None, None, None)

    with config_lock.hold(config, say=lines.append, sleep=sleep, monotonic=lambda: clock[0]):
        pass
    assert len(lines) == 3  # 처음, 1분, 2분


# ── WM4: leave_marker.notifier_lock ─────────────────────────────────────────


def test_wm4_the_notifier_lock_held_elsewhere_is_held_and_mine_once_it_is_let_go(locks, tmp_path):
    path = tmp_path / leave_marker.LOCK_NAME
    state, fd = leave_marker.notifier_lock(path)
    assert state == "mine" and isinstance(fd, int)
    assert leave_marker.notifier_lock(path) == ("held", None)
    winfiles.unlock(fd)
    state, fd = leave_marker.notifier_lock(path)
    assert state == "mine"
    winfiles.unlock(fd)


HOLDER = """
import sys, time
from remote_ci_monitor import leave_marker
state, fd = leave_marker.notifier_lock(__import__("pathlib").Path(sys.argv[1]))
print(state, flush=True)
time.sleep(60)
"""


@windows_only
def test_wm4_a_notifier_in_another_process_holds_the_lock_until_it_dies(tmp_path):
    path = tmp_path / leave_marker.LOCK_NAME
    env = {**os.environ, "PYTHONPATH": str(SRC), "PYTHONUTF8": "1"}
    with subprocess.Popen(
        [sys.executable, "-c", HOLDER, str(path)], stdout=subprocess.PIPE, text=True, env=env
    ) as other:
        try:
            assert other.stdout.readline().strip() == "mine"
            assert leave_marker.notifier_lock(path) == ("held", None)
        finally:
            other.kill()
            other.wait(timeout=30)
    # 죽은 프로세스의 잠금은 풀린다. 언제 풀리는지는 Windows 가 정하므로 잠깐 다시 해 본다
    for _ in range(500):
        state, fd = leave_marker.notifier_lock(path)
        if state != "held":
            break
        time.sleep(0.01)
    assert state == "mine"
    winfiles.unlock(fd)


# ── WM5: 열 수 없는 잠금 파일 ───────────────────────────────────────────────


def test_wm5_a_lock_file_that_cannot_be_opened_is_cannot_lock_not_no_lock(
    fake, tmp_path, monkeypatch
):
    deny_open(monkeypatch)
    config = tmp_path / "worker.toml"
    lock = config_lock.lock_path(config)
    with pytest.raises(config_lock.CannotLock) as got:
        with config_lock.hold(config):
            pytest.fail("a lock that cannot be opened must not be treated as taken")
    assert got.value.errname == "EACCES"
    lines: list[str] = []
    ran: list[int] = []
    with config_lock.hold(config, say=lines.append, required=False):
        ran.append(1)
    assert ran == [1]
    assert lines == [f"cannot lock {lock} (EACCES) — rcm goes on without the lock"]


def test_wm5_the_notifier_lock_of_a_file_that_cannot_be_opened_is_unknown(
    fake, tmp_path, monkeypatch
):
    deny_open(monkeypatch)
    monkeypatch.setattr(leave_marker, "last_lock_errno", None)
    assert leave_marker.notifier_lock(tmp_path / leave_marker.LOCK_NAME) == ("unknown", None)
    assert leave_marker.last_lock_errno == "EACCES"


@windows_only
def test_wm5_a_folder_that_refuses_writes_makes_the_lock_unopenable_for_real(tmp_path):
    folder = tmp_path / "locked"
    folder.mkdir()
    me = os.environ["USERNAME"]
    subprocess.run(["icacls", str(folder), "/deny", f"{me}:(W)"], check=True, capture_output=True)
    try:
        assert leave_marker.notifier_lock(folder / leave_marker.LOCK_NAME) == ("unknown", None)
        config = folder / "worker.toml"
        with pytest.raises(config_lock.CannotLock):
            with config_lock.hold(config):
                pytest.fail("not locked")
        lines: list[str] = []
        with config_lock.hold(config, say=lines.append, required=False):
            pass
        assert len(lines) == 1 and lines[0].startswith("cannot lock ")
        assert lines[0].endswith("rcm goes on without the lock")
    finally:
        subprocess.run(["icacls", str(folder), "/remove:d", me], capture_output=True)


# ── WM6: become._take_lock ──────────────────────────────────────────────────


def runner_in(tmp_path: Path, clock: list[float]) -> become.HandoverRunner:
    deps = become.RunnerDeps(
        mono_fn=lambda: clock[0], wait=lambda s: clock.__setitem__(0, clock[0] + s) or False
    )
    return become.HandoverRunner(
        None,
        pair_secret="x:00",
        worker_data=tmp_path / "wd",
        config_dir=tmp_path / "cfg",
        server_data_dir=tmp_path / "data",
        deps=deps,
    )


def test_wm6_a_runner_that_cannot_lock_for_thirty_seconds_says_no_and_leaves_the_run_file(
    locks, tmp_path
):
    wd = tmp_path / "wd"
    wd.mkdir()
    (wd / become.RUN_FILE).write_bytes(b'{"keep": "me"}')
    state, held = winfiles.lock_state(wd / become.LOCK_FILE)
    assert state == "mine"
    clock = [0.0]
    runner = runner_in(tmp_path, clock)
    try:
        assert runner._take_lock() is False
    finally:
        winfiles.unlock(held)
    assert clock[0] >= become.LOCK_WAIT_SECONDS
    assert (wd / become.RUN_FILE).read_bytes() == b'{"keep": "me"}'
    assert runner._take_lock() is True  # 놓은 뒤에는 쥔다
    runner._drop_lock()
    assert winfiles.try_lock(wd / become.LOCK_FILE) is not None  # 놓았다


# ── WM7: POSIX 는 그대로 flock ──────────────────────────────────────────────


class FakeFcntl:
    LOCK_SH, LOCK_EX, LOCK_NB, LOCK_UN = 1, 2, 4, 8

    def __init__(self) -> None:
        self.calls: list[int] = []

    def flock(self, fd: int, operation: int) -> None:
        self.calls.append(operation)


def test_wm7_off_windows_every_lock_place_still_calls_flock_and_never_winfiles(
    tmp_path, monkeypatch
):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)

    def never(*args, **kwargs):
        raise AssertionError("the POSIX branch must not reach winfiles")

    for name in ("try_lock", "wait_lock", "unlock", "lock_state", "lock_attempt"):
        monkeypatch.setattr(winfiles, name, never)
    wanted = FakeFcntl.LOCK_EX | FakeFcntl.LOCK_NB

    seen = FakeFcntl()
    monkeypatch.setattr(config_lock, "fcntl", seen)
    with config_lock.hold(tmp_path / "worker.toml"):
        pass
    assert seen.calls == [wanted, FakeFcntl.LOCK_UN]

    seen = FakeFcntl()
    monkeypatch.setattr(leave_marker, "fcntl", seen)
    state, fd = leave_marker.notifier_lock(tmp_path / "left.lock")
    assert (state, seen.calls) == ("mine", [wanted])
    os.close(fd)

    seen = FakeFcntl()
    monkeypatch.setattr(worker_helper, "fcntl", seen)
    fd = worker_helper._flock(
        tmp_path / "h" / "retired.lock", clock=lambda: 0.0, wait=bool, seconds=1
    )
    assert (fd is not None, seen.calls) == (True, [wanted])
    os.close(fd)

    seen = FakeFcntl()
    monkeypatch.setattr(become, "fcntl", seen)
    (tmp_path / "wd").mkdir()
    (tmp_path / "wd" / become.RUN_FILE).write_bytes(
        b"{}"
    )  # 진행이 남으면 잠금 파일을 지우지 않는다
    runner = runner_in(tmp_path, [0.0])
    assert runner._take_lock() is True and seen.calls == [wanted]
    runner._drop_lock()

    seen = FakeFcntl()
    monkeypatch.setattr(install, "fcntl", seen)
    with install.locked(install.Env(home=tmp_path / "home")):
        pass
    assert seen.calls == [wanted]


# ── 나머지 Windows 갈래: worker_helper · install ────────────────────────────


def test_pr1_the_helper_lock_waits_its_seconds_then_gives_up(locks, tmp_path):
    path = tmp_path / "wd" / "helper-retired.lock"
    first = worker_helper._flock(path, clock=lambda: 0.0, wait=lambda s: None, seconds=1.0)
    assert first is not None
    clock = [0.0]
    waited: list[float] = []

    def wait(seconds: float) -> None:
        waited.append(seconds)
        clock[0] += seconds

    try:
        second = worker_helper._flock(path, clock=lambda: clock[0], wait=wait, seconds=3.0)
    finally:
        winfiles.unlock(first)
    assert second is None and waited == [1.0, 1.0, 1.0]
    third = worker_helper._flock(path, clock=lambda: 0.0, wait=lambda s: None, seconds=1.0)
    assert third is not None
    worker_helper._release(third)  # 놓는다 — 다시 쥘 수 있다
    fourth = winfiles.try_lock(path)
    assert fourth is not None
    winfiles.unlock(fourth)


def test_pr1_the_installer_lock_does_not_wait_and_says_busy(locks, tmp_path):
    env = install.Env(home=tmp_path / "home")
    with install.locked(env):
        with pytest.raises(install.Busy):
            with install.locked(env):
                pytest.fail("a second installer must not get in")
    with install.locked(env):  # 놓은 뒤에는 들어간다
        pass


# ── WM8: owned_by_me ────────────────────────────────────────────────────────

ME = "S-1-5-21-1111111111-2222222222-3333333333-1001"
OTHER = "S-1-5-18"


def sddl_of(owner: str) -> str:
    return f"O:{owner}G:{owner}D:P(A;;FA;;;{ME})(A;;FA;;;SY)"


def test_wm8_the_owner_is_compared_with_my_sid_not_assumed(monkeypatch, tmp_path):
    monkeypatch.setattr(winapi, "user_sid", lambda: ME)
    monkeypatch.setattr(winapi, "full_sid", lambda text: text)
    target = tmp_path / "file"
    for owner, answer in ((ME, True), (OTHER, False)):
        monkeypatch.setattr(winapi, "read_sddl", lambda path, owner=owner: sddl_of(owner))
        assert winfiles.owned_by_me(target) is answer


def test_wm8_an_owner_given_as_an_abbreviation_is_expanded_before_the_comparison(
    monkeypatch, tmp_path
):
    monkeypatch.setattr(winapi, "user_sid", lambda: "S-1-5-18")
    monkeypatch.setattr(winapi, "full_sid", lambda text: {"SY": "S-1-5-18"}.get(text, text))
    monkeypatch.setattr(winapi, "read_sddl", lambda path: sddl_of("SY"))
    assert winfiles.owned_by_me(tmp_path / "file") is True


def test_wm8_an_owner_that_cannot_be_read_is_not_mine(monkeypatch, tmp_path):
    monkeypatch.setattr(winapi, "user_sid", lambda: ME)

    def unreadable(path):
        raise PermissionError(errno.EACCES, "denied")

    monkeypatch.setattr(winapi, "read_sddl", unreadable)
    assert winfiles.owned_by_me(tmp_path / "file") is False
    monkeypatch.setattr(winapi, "read_sddl", lambda path: "not a descriptor")
    assert winfiles.owned_by_me(tmp_path / "file") is False


@windows_only
def test_wm8_a_file_i_made_is_mine_and_a_system_file_is_not(tmp_path):
    mine = tmp_path / "mine.txt"
    mine.write_text("x")
    assert winfiles.owned_by_me(mine) is True
    assert winfiles.owned_by_me(tmp_path) is True
    system = Path(os.environ.get("SystemRoot", r"C:\Windows")) / "win.ini"
    if system.exists():
        assert winfiles.owned_by_me(system) is False
    assert winfiles.owned_by_me(tmp_path / "does not exist") is False


# ── ssh_offer.default_user ──────────────────────────────────────────────────


def test_pr1_the_ssh_offer_user_on_windows_is_username(monkeypatch):
    from remote_ci_monitor import ssh_offer

    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setenv("USERNAME", "alice")
    monkeypatch.delenv("USER", raising=False)
    assert ssh_offer.default_user() == "alice"


def test_pr1_the_notifier_gives_its_lock_back_by_unlocking_not_by_closing(locks, tmp_path):
    # Windows 는 잠긴 채 닫힌 파일의 잠금을 나중에 푼다 — `winfiles.unlock` 이 풀고 닫는다
    path = tmp_path / leave_marker.LOCK_NAME
    state, fd = leave_marker.notifier_lock(path)
    assert state == "mine"
    leave_marker.release_lock(fd)
    state, fd = leave_marker.notifier_lock(path)
    assert state == "mine"
    leave_marker.release_lock(fd)


def test_pr1_a_failing_unlock_does_not_stop_the_notifier_from_ending(fake, monkeypatch):
    # POSIX 의 `release_lock` 은 `os.close` 의 OSError 를 삼킨다 — Windows 도 같아야 끝이 안 터진다
    def broken(fd: int) -> None:
        raise OSError(errno.EBADF, "bad fd")

    monkeypatch.setattr(winfiles, "unlock", broken)
    leave_marker.release_lock(999)
