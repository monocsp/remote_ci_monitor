"""M10 §13 3 ~ 5 행 — 설정 잠금 `<worker.toml>.lock`.

잠금 파일은 0600 의 빈 파일이고 지우지 않는다. 설정이 링크면 링크 옆의 잠금과 대상 옆의 잠금을 이
차례로 둘 다 쥔다. 쥔 쪽이 있으면 시한 없이 기다리고 처음과 1분마다 한 줄을 쓴다.
"""

from __future__ import annotations

import errno
import fcntl
import os
import stat
import threading
from pathlib import Path

import pytest

from m10_system_guard import refuse_real_system  # noqa: F401
from remote_ci_monitor import config_lock


def _lock_file(config: Path) -> Path:
    return config.with_name(config.name + ".lock")


def test_lv169_the_lock_file_is_empty_0600_and_stays(tmp_path):
    config = tmp_path / "rcm" / "worker.toml"  # 설정 폴더가 아직 없다(새 컴퓨터)
    with config_lock.hold(config):
        assert _lock_file(config).exists()
    lock = _lock_file(config)
    assert lock.exists(), "the lock file is never removed"
    assert lock.stat().st_size == 0
    assert stat.S_IMODE(lock.stat().st_mode) == 0o600
    assert sorted(p.name for p in config.parent.iterdir()) == ["worker.toml.lock"]


def test_lv153_a_second_holder_waits_and_says_so_every_minute(tmp_path):
    config = tmp_path / "worker.toml"
    fd = os.open(_lock_file(config), os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    lines: list[str] = []
    clock = {"now": 0.0}
    napped: list[float] = []

    def sleep(seconds: float) -> None:
        napped.append(seconds)
        clock["now"] += seconds
        if clock["now"] >= 125:  # 125 초 뒤 쥔 쪽이 놓는다
            fcntl.flock(fd, fcntl.LOCK_UN)

    with config_lock.hold(config, say=lines.append, sleep=sleep, monotonic=lambda: clock["now"]):
        assert clock["now"] >= 125
    os.close(fd)
    waiting = [ln for ln in lines if "waiting for another rcm process" in ln]
    assert waiting and all(str(config) in ln for ln in waiting)
    assert len(waiting) == 3  # 처음, 1분, 2분
    assert set(napped) == {0.2}


def test_lv153_a_stop_signal_ends_the_wait(tmp_path):
    config = tmp_path / "worker.toml"
    fd = os.open(_lock_file(config), os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    stopped = {"yes": False}

    def sleep(_: float) -> None:
        stopped["yes"] = True

    with pytest.raises(config_lock.Interrupted):
        with config_lock.hold(config, sleep=sleep, stop=lambda: stopped["yes"]):
            pytest.fail("the lock was never free")
    os.close(fd)


def test_lv167_a_link_takes_the_lock_beside_the_link_and_beside_the_target(tmp_path):
    target = tmp_path / "dotfiles" / "worker.toml"
    target.parent.mkdir()
    target.write_text("x = 1\n")
    link = tmp_path / "rcm" / "worker.toml"
    link.parent.mkdir()
    link.symlink_to(target)
    seen: list[bool] = []

    def other_can_take(path: Path) -> bool:
        fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            return False
        finally:
            os.close(fd)
        return True

    with config_lock.hold(link):
        seen.append(other_can_take(_lock_file(link)))
        seen.append(other_can_take(_lock_file(target)))
    assert seen == [False, False]


def test_lv166_a_folder_without_write_rights_goes_on_without_a_lock(tmp_path, monkeypatch):
    config = tmp_path / "worker.toml"
    real_open = os.open

    def deny(path, flags, *a, **kw):
        if str(path).endswith(".lock"):
            raise PermissionError(errno.EACCES, "denied")
        return real_open(path, flags, *a, **kw)

    monkeypatch.setattr(os, "open", deny)
    lines: list[str] = []
    ran = []
    with config_lock.hold(config, say=lines.append):
        ran.append(1)
    assert ran == [1]
    assert lines == []  # 쓸 권한이 없는 폴더에는 rcm 의 다른 쪽도 쓸 수 없다


def test_lv166_a_lock_that_cannot_be_judged_is_cannot_lock(tmp_path, monkeypatch):
    config = tmp_path / "worker.toml"

    def nolock(fd, op):
        raise OSError(errno.ENOLCK, "no locks")

    monkeypatch.setattr(fcntl, "flock", nolock)
    with pytest.raises(config_lock.CannotLock) as got:
        with config_lock.hold(config):
            pytest.fail("a lock that cannot be judged must not be treated as taken")
    assert got.value.errname == "ENOLCK"
    # 쓰는 쪽은 한 줄을 쓰고 그대로 쓴다
    lines: list[str] = []
    with config_lock.hold(config, say=lines.append, required=False):
        pass
    assert any(ln.startswith(f"cannot lock {_lock_file(config)} (ENOLCK)") for ln in lines)


def test_lv171_a_config_left_half_moved_is_put_back_by_the_next_holder(tmp_path):
    config = tmp_path / "worker.toml"
    aside = tmp_path / (".worker.toml.rcm-left-" + "ab" * 16)
    aside.write_text('token = "T1"\n')
    with config_lock.hold(config):
        assert config.read_text() == 'token = "T1"\n'
        assert not aside.exists()


def test_lv171_a_leftover_beside_a_present_config_is_deleted(tmp_path):
    config = tmp_path / "worker.toml"
    config.write_text('token = "T2"\n')
    aside = tmp_path / (".worker.toml.rcm-left-" + "cd" * 16)
    aside.write_text('token = "T1"\n')
    with config_lock.hold(config):
        pass
    assert config.read_text() == 'token = "T2"\n'
    assert not aside.exists()


def test_lv158_two_threads_hold_in_turn(tmp_path):
    config = tmp_path / "worker.toml"
    inside: list[int] = []
    order: list[str] = []

    def work(tag: str) -> None:
        with config_lock.hold(config):
            inside.append(1)
            assert len(inside) == 1, "two holders at once"
            order.append(tag)
            inside.pop()

    threads = [threading.Thread(target=work, args=(t,)) for t in "ab"]
    [t.start() for t in threads]
    [t.join(10) for t in threads]
    assert sorted(order) == ["a", "b"]
