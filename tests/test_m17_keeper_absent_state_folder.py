"""M17 지킴이 — 상태 폴더가 폴더가 될 수 없으면 떠난 표시는 「없음」이다.

`.local` 이 파일이면 그 아래 표시를 열 때 POSIX 는 `NotADirectoryError` 로, Windows 는
`FileNotFoundError` 로 답한다. 둘 다 표시가 없는 것이다 — 로그도 못 쓰는 자리에서 워커를 못 띄우면
지킴이가 아무것도 못 지킨다. 표시가 **있는데** 못 읽을 때만 떠난 것으로 본다(X4).
모든 자리는 임시 폴더이고 운영 폴더에는 닿지 않는다.
"""

from __future__ import annotations

import errno

import pytest

from m17_pr7_support import Clock, Spawner
from remote_ci_monitor import worker_keeper


class Mark:
    """`_left_file` 이 돌려주는 경로 대역 — 읽으면 `error` 로 실패한다."""

    def __init__(self, error: BaseException) -> None:
        self.error = error

    def read_text(self, *a, **k):
        raise self.error


def mark_that_fails(monkeypatch, error: BaseException) -> None:
    monkeypatch.setattr(worker_keeper, "_left_file", lambda *a, **k: Mark(error))


# KEEPER-ABSENT-1
@pytest.mark.parametrize(
    "error",
    [
        NotADirectoryError(errno.ENOTDIR, "Not a directory"),
        FileNotFoundError(errno.ENOENT, "No such file"),
    ],
    ids=["not-a-directory", "not-found"],
)
def test_a_mark_whose_folder_cannot_exist_is_not_left(monkeypatch, error):
    mark_that_fails(monkeypatch, error)
    assert worker_keeper.is_left("worker", "C:/x/worker.toml") is False


# KEEPER-ABSENT-2
def test_a_mark_that_exists_but_cannot_be_read_still_counts_as_left(monkeypatch):
    mark_that_fails(monkeypatch, PermissionError(errno.EACCES, "denied"))
    assert worker_keeper.is_left("worker", "C:/x/worker.toml") is True


# KEEPER-ABSENT-3
def test_a_standby_keeper_with_no_state_folder_is_not_active(monkeypatch):
    monkeypatch.setattr(
        worker_keeper,
        "activation_file",
        lambda *a, **k: Mark(NotADirectoryError(errno.ENOTDIR, "Not a directory")),
    )
    assert worker_keeper.is_active("worker", "C:/x/worker.toml") is False


# KEEPER-ABSENT-4
def test_the_keeper_starts_a_plain_worker_when_the_state_folder_cannot_exist(tmp_path, monkeypatch):
    mark_that_fails(monkeypatch, NotADirectoryError(errno.ENOTDIR, "Not a directory"))
    spawner = Spawner(Clock(), [(0.0, 1)])
    code = worker_keeper.run(
        str(tmp_path / "worker.toml"),
        environ={"USERPROFILE": str(tmp_path), "HOME": str(tmp_path)},
        spawn=spawner,
        clock=spawner.clock,
        sleep=spawner.clock.sleep,
        python="py",
    )
    assert code == 0
    assert len(spawner.started) == 2
