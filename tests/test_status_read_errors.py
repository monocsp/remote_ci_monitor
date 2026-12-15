"""상태 문서가 읽지 못한 것은 값이 비는 대신 오류로 남는다(M5z PR3, PR2 의 「Edge audit」 GAP 둘).

워커 표나 일시정지 여부를 읽지 못하면 `/api/status` 는 원격 워커 없음 · 일시정지 아님으로 답한다.
모양과 값은 얼린 계약이라 그대로 둔다. 대신 까닭을 `record_error` 로 남겨 서버 로그와
`server.last_error` 에서 보이게 한다. 같은 까닭은 한 번만 적고, 다시 읽히면 잊는다.
"""

from __future__ import annotations

import sqlite3
from typing import Any

import pytest

from test_devices_m5z import BUILD, LINUX, DeviceServer


@pytest.fixture
def ds(tmp_path):
    s = DeviceServer(tmp_path)
    yield s
    s.close()


def status(ds: DeviceServer) -> dict[str, Any]:
    """저장소를 새로 읽은 `/api/status`. 시계를 기다리지 않고 0.2초 캐시를 비운다."""
    ds.app._mark_dirty()
    code, doc = ds.req("GET", "/api/status")
    assert code == 200, doc
    return doc


def said(ds: DeviceServer, what: str) -> list[str]:
    return [line for line in ds.logs if line.startswith(f"error: {what}: ")]


def test_gap_worker_table_that_cannot_be_read_is_recorded_once_per_cause(ds):
    def rename(old: str, new: str) -> None:
        ds.store._conn().execute(f"ALTER TABLE {old} RENAME TO {new}")

    ds.registered(BUILD, pool=LINUX)
    healthy = status(ds)
    assert BUILD in [w["worker"] for w in healthy["server"]["workers"]]
    assert healthy["server"]["last_error"] is None
    rename("workers", "workers_away")
    broken = status(ds)
    # 값과 모양은 전과 같다 — 원격 워커와 그 풀이 빠진다
    assert set(broken) == set(healthy) and set(broken["server"]) == set(healthy["server"])
    assert [w["worker"] for w in broken["server"]["workers"] if w["worker"]] == []
    assert LINUX not in [p["name"] for p in broken["pools"]]
    # 그 사실이 로그에 자세히, 공개되는 `last_error` 에는 예외 이름까지만 남는다
    lines = said(ds, "worker table")
    assert len(lines) == 1 and "OperationalError: no such table" in lines[0], ds.logs
    assert status(ds)["server"]["last_error"] == "worker table: OperationalError"
    # 같은 까닭은 다시 적지 않고 다른 오류를 덮지 않는다
    ds.app.record_error("something else")
    assert status(ds)["server"]["last_error"] == "something else"
    assert len(said(ds, "worker table")) == 1
    # 다시 읽히면 잊는다 — 또 깨지면 새 일이다
    rename("workers_away", "workers")
    assert BUILD in [w["worker"] for w in status(ds)["server"]["workers"]]
    rename("workers", "workers_away")
    status(ds)
    status(ds)
    assert len(said(ds, "worker table")) == 2


def test_gap_pause_state_that_cannot_be_read_is_recorded_once_per_cause(ds, monkeypatch):
    def break_with(message: str) -> None:
        def boom() -> Any:
            raise sqlite3.OperationalError(message)

        monkeypatch.setattr(ds.store, "get_paused", boom)

    assert ds.req("POST", "/pause", token="admin", json_body={})[0] == 200
    healthy = status(ds)
    assert healthy["server"]["paused"] is not None
    break_with("database is locked")
    broken = status(ds)
    assert set(broken["server"]) == set(healthy["server"])
    assert broken["server"]["paused"] is None  # 값은 그대로 둔다
    lines = said(ds, "pause state")
    assert len(lines) == 1 and "OperationalError: database is locked" in lines[0], ds.logs
    assert broken["server"]["last_error"] == "pause state: OperationalError"
    ds.app.record_error("something else")
    assert status(ds)["server"]["last_error"] == "something else"
    assert len(said(ds, "pause state")) == 1
    break_with("disk I/O error")  # 까닭이 바뀌면 다시 적는다
    status(ds)
    status(ds)
    assert len(said(ds, "pause state")) == 2
    monkeypatch.undo()  # 다시 읽히면 잊는다
    assert status(ds)["server"]["paused"] is not None
    break_with("disk I/O error")
    status(ds)
    assert len(said(ds, "pause state")) == 3
