"""D2 — Windows 에서 떠나기의 치우기가 `worker-sessions` 를 옮기지 못하던 일.

원인(진짜 `rcm leave` 를 돌려 잠금 파일을 연 쪽을 찾았다): 폴더 안에 열린 핸들이 하나라도 있으면
Windows 는 그 폴더의 이름을 바꾸지 못한다(액세스 거부). 열어 둔 것은 치우기 자신이었다.

- 치우기가 죽은 세션의 잠금(`_check_workers` 가 돌려주는 fd)을 `_take` 가 끝날 때까지 쥐고 있었다.
  Rust 워커가 끝난 뒤의 `left` 기동이 그렇다(세션 폴더의 주인 `rcmw` 는 이미 없다).
- Python 워커는 자기 세션 폴더의 `lock` 을 쥔 채 `clean_inside` 를 불렀다.
  `release_session_locks` 는 죽은 세션의 것만 놓는다.

고침: Windows 에서는 옮기기 앞에 쥔 잠금을 놓고, `clean_inside` 는 자기 세션 잠금도 놓는다. 그 틈에
다른 프로세스가 파일을 열면 옮기기가 막혀 `in_use` 로 남는다(결정 754 — 제자리에서 지우지 않는다).
"""

from __future__ import annotations

import os
import sys
from pathlib import Path
from types import SimpleNamespace

import test_m17_pr5_leave as pr5
from remote_ci_monitor import leave_cleanup, leave_notifier, winfiles
from remote_ci_monitor import remote_worker as rw

# 떠나기 시험이 쓰는 같은 가짜 · 진짜 Windows 계정과 갈고리 되돌리기
pc = pr5.pc
_restore_hooks = pr5._restore_hooks
HEX = pr5.HEX


def dead_session(pc) -> Path:
    """주인이 없는 세션 폴더 — `lock` · `owner.json` · `ok_at.json`."""
    folder = pc.data / "worker-sessions" / HEX
    folder.mkdir(parents=True)
    (folder / "lock").write_bytes(b"")
    (folder / "owner.json").write_text("{}")
    (folder / "ok_at.json").write_text("{}")
    return folder


def posix_locks(monkeypatch) -> None:
    """Windows 가 아닌 곳에서 Windows 로 보이는 계정이 쓸 잠금(`flock`)."""
    import fcntl

    def try_lock(path):
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            os.close(fd)
            return None
        return fd

    monkeypatch.setattr(winfiles, "try_lock", try_lock)
    monkeypatch.setattr(winfiles, "unlock", os.close)


def test_d2_the_cleanup_lets_go_of_the_dead_session_locks_before_it_moves_worker_sessions(
    pc, monkeypatch
):
    if sys.platform != "win32":
        posix_locks(monkeypatch)
    folder = dead_session(pc)
    free_at_the_move: list[bool] = []
    real = leave_cleanup.HOOKS.rename

    def watch(src, dst):
        if os.path.basename(src) == "worker-sessions":
            fd = rw.try_lock(folder / "lock")  # 이 프로세스가 쥐고 있으면 잠기지 않는다
            free_at_the_move.append(fd is not None)
            if fd is not None:
                rw._release(fd)
        real(src, dst)

    leave_cleanup.HOOKS.rename = staticmethod(watch)
    res = pc.clean()
    assert free_at_the_move == [True], pc.text()
    assert res.state == "done", (res, pc.text())
    assert not (pc.data / "worker-sessions").exists()


def test_d2_a_session_that_a_live_worker_holds_still_stops_the_cleanup(pc, monkeypatch):
    if sys.platform != "win32":
        posix_locks(monkeypatch)
    folder = dead_session(pc)
    held = rw.try_lock(folder / "lock")
    assert held is not None
    try:
        res = pc.clean()
    finally:
        rw._release(held)
    assert res.state == "live_worker", (res, pc.text())
    assert (folder / "lock").exists()


def test_d2_a_name_another_program_grabs_in_the_gap_stays_and_is_reported(pc, monkeypatch):
    # 놓은 틈에 누가 쥐어 옮기기가 막히면 지우지 않고 남긴다 — 표식도 남는다(결정 754)
    if sys.platform != "win32":
        posix_locks(monkeypatch)
    dead_session(pc)

    def blocked(src, dst):
        if os.path.basename(src) == "worker-sessions":
            raise PermissionError(13, "in use")
        os.rename(src, dst)

    leave_cleanup.HOOKS.rename = staticmethod(blocked)
    res = pc.clean()
    assert res.state == "in_use", (res, pc.text())
    assert str(pc.data / "worker-sessions") in res.left
    assert (pc.data / "worker-sessions" / HEX / "owner.json").exists()
    assert pc.marker() is not None


def test_d2_a_worker_gives_up_its_own_session_lock(tmp_path, monkeypatch):
    if sys.platform != "win32":
        posix_locks(monkeypatch)
        monkeypatch.setattr(rw.winapi, "IS_WINDOWS", True)
    worker = rw.RemoteWorker.__new__(rw.RemoteWorker)
    worker._session_fd = rw.try_lock(tmp_path / "lock")
    assert worker._session_fd is not None
    worker.release_own_session()
    assert worker._session_fd is None
    again = rw.try_lock(tmp_path / "lock")
    assert again is not None, "the lock is free once the worker gave it up"
    rw._release(again)
    worker.release_own_session()  # 두 번 불러도 괜찮다


def _worker_holding(monkeypatch, *, windows: bool):
    released: list[int] = []
    monkeypatch.setattr(rw, "_release", released.append)
    monkeypatch.setattr(rw.winapi, "IS_WINDOWS", windows)
    worker = rw.RemoteWorker.__new__(rw.RemoteWorker)
    worker._session_fd = 7
    return worker, released


def test_b_f1_only_on_windows_a_worker_gives_up_its_own_session_lock(monkeypatch):
    # POSIX 는 기준과 같아야 한다 — 거기서 이 잠금은 치우기 내내 「살아 있음」을 지킨다
    worker, released = _worker_holding(monkeypatch, windows=False)
    worker.release_own_session()
    assert released == [] and worker._session_fd == 7
    worker, released = _worker_holding(monkeypatch, windows=True)
    worker.release_own_session()
    assert released == [7] and worker._session_fd is None


def test_b_f6_hand_over_never_gives_up_the_own_session_lock(monkeypatch):
    # 레인이 아직 도는 길은 자기 세션이 「살아 있음」이어야 한다(LV128)
    calls: list[str] = []

    def boom():
        calls.append("own")
        raise AssertionError("hand_over must not release the own session lock")

    worker = SimpleNamespace(
        release_session_locks=lambda: calls.append("dead"),
        release_own_session=boom,
        _leave_halt=None,
        leave_lock=None,
        session_id="c" * 32,
        _threads=(),
    )
    monkeypatch.setattr(leave_notifier, "run", lambda *a, **k: 0)
    assert leave_notifier.hand_over(SimpleNamespace(), SimpleNamespace(), worker) == 0
    assert calls == ["dead"]


def test_d2_clean_inside_gives_up_the_own_session_lock_before_the_cleanup(tmp_path):
    order: list[str] = []

    def fake_clean(_args, **_kw):
        order.append("clean")
        return SimpleNamespace(state="done", left=[], blocked=[], kept=[])

    worker = SimpleNamespace(
        release_session_locks=lambda: order.append("dead"),
        release_leave=lambda: order.append("leave"),
        release_own_session=lambda: order.append("own"),
        session_id="b" * 32,
        signalled=False,
    )
    cfg = SimpleNamespace(
        token="tok-one-aaaaaaaa",
        data_path=tmp_path,
        server="http://127.0.0.1:9",
        name="w1",
        path=tmp_path / "worker.toml",
    )
    env = leave_notifier.Env(log=lambda line: None, clean=fake_clean)
    args = SimpleNamespace(config=None, data=None)
    assert leave_notifier.clean_inside(args, cfg, worker, env) == 0
    assert order[-1] == "clean" and "own" in order[:-1], order
