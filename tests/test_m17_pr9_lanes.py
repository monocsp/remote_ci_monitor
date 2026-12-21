"""옮기는 중에 도는 워커(M17 §13.9).

자리를 고르다 `paths.Moving`(SystemExit)이 오르면 heartbeat 를 돌리는 스레드가 소리 없이
끝난다. 넘김 러너를 띄우는 자리가 그것을 받아 다음 heartbeat 에 다시 한다."""

from __future__ import annotations

import json

import pytest

import remote_ci_monitor.remote_worker as rw
from remote_ci_monitor import paths
from remote_ci_monitor.config import WorkerConfig


@pytest.fixture
def moving(tmp_path, monkeypatch):
    local = tmp_path / "local"
    (local / paths.ROOT_NAME).mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setattr(paths.winapi, "IS_WINDOWS", True)
    marker = local / paths.ROOT_NAME / ".moving.json"
    marker.write_text(json.dumps({"v": 1, "phase": "moving", "tasks": {}, "names": []}))
    return marker


def worker(tmp_path, logs):
    cfg = WorkerConfig(
        server="http://127.0.0.1:1",
        token="t",
        pair_secret="a" * 32 + ":" + "ab" * 32,
        data_dir=str(tmp_path / "wd"),
    )
    return rw.RemoteWorker(cfg, log=logs.append, wait_fn=lambda s: True)


def test_wm188_a_handover_offer_heard_while_the_files_move_is_kept_for_the_next_heartbeat(
    tmp_path, moving
):
    logs: list[str] = []
    w = worker(tmp_path, logs)
    section = {"id": "h1", "state": "offered", "role": "target", "seen_addr": "10.0.0.5"}
    w._handover_heard(section)  # SystemExit 이 오르지 않는다
    assert w._handover_runner is None and "h1" not in w._handover_ended
    assert any("moving" in line for line in logs)
