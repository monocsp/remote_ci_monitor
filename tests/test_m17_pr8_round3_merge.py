# ruff: noqa: F811  # 픽스처(`srv` · `empty` · `fake_services`)를 가져와 인자로 받는다
"""M17 PR8 3라운드 — 합치기가 마지막 점검과 은퇴 표식 사이에 잡을 받지 않는다(M1).

노크 · 찾기 · hello 는 대역이고 서비스 관리자는 `fake_services` 다. 노크는 시험이 손으로 부르는
`tick_merge` 가 부르고, 시간은 `srv.clock.advance()` 로만 민다.
"""

from __future__ import annotations

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import coordinators
from remote_ci_monitor.handover import read_marker, worker_config_path
from remote_ci_monitor.store import StoreError
from test_coordinators_merge import empty, finish_jobs, merge, srv  # noqa: F401


def refused_at_the_store(s) -> bool:
    """HTTP 관문을 지나지 않는 길(점검 스위퍼 · 반복 시도)이 쓰는 저장소의 거절."""
    try:
        with s.store._write() as conn:
            s.store._refuse_if_handing_over(conn)
    except StoreError:
        return True
    return False


def test_m1_an_automatic_merge_blocks_admission_while_it_joins_and_after_it_retires(
    empty, monkeypatch
):
    seen: dict = {}
    real = coordinators._register_worker_service

    def during_the_join(config, target):
        seen["submit"] = empty.submit()[0]  # 마지막 빈 점검 뒤, 은퇴 표식 앞
        seen["store"] = refused_at_the_store(empty)
        seen["row"] = dict(empty.row() or {})
        return real(config, target)

    monkeypatch.setattr(coordinators, "_register_worker_service", during_the_join)
    empty.app.tick_coordinators()
    assert seen["submit"] == 409  # 열린 문이 없다 — 점검과 표식 사이에 잡이 들어오지 못한다
    assert seen["store"] is True
    assert seen["row"].get("kind") == "merge" and seen["row"].get("closing") is True
    assert read_marker(empty.cfg.data_dir)["kind"] == "merge"
    assert empty.state() == "retired"
    assert refused_at_the_store(empty)


def test_m1_a_failed_automatic_join_opens_admission_again(empty, monkeypatch):
    monkeypatch.setattr(coordinators, "write_marker_new", lambda *a, **k: False)
    empty.app.tick_coordinators()
    assert not worker_config_path(empty.cfg).exists()
    assert empty.row() is None  # 닫았던 문을 도로 연다
    assert not refused_at_the_store(empty)
    status, _ = empty.submit()
    assert status == 201


def test_m1_a_failed_manual_join_cancels_the_row_and_reopens(srv, monkeypatch):
    monkeypatch.setattr(coordinators, "write_marker_new", lambda *a, **k: False)
    merge(srv)
    srv.app.tick_merge()
    assert srv.row() is None
    assert not refused_at_the_store(srv)


def test_m1_a_job_that_arrives_between_the_outer_check_and_the_closing_is_not_stranded(
    empty, monkeypatch
):
    ids: list[int] = []
    real = empty.app._merge_idle
    calls = {"n": 0}

    def idle():
        answer = real()
        calls["n"] += 1
        if calls["n"] == 2 and not ids:  # 겉 점검을 지난 직후 — 닫는 트랜잭션 앞
            ids.append(empty.queued_job())
        return answer

    monkeypatch.setattr(empty.app, "_merge_idle", idle)
    empty.app.tick_coordinators()
    assert ids, "the job was not injected"
    assert not worker_config_path(empty.cfg).exists()  # 잡이 있는 채로 서브가 되지 않았다
    assert read_marker(empty.cfg.data_dir) is None
    assert empty.row() is None  # 닫지 않았다
    finish_jobs(empty, ids[0])
    empty.app.tick_merge()  # 다음 고리에서 잡이 없으면 합친다
    assert read_marker(empty.cfg.data_dir)["kind"] == "merge"


def test_m1_a_closing_row_left_by_a_crash_is_opened_again_by_the_next_tick(empty):
    from remote_ci_monitor.core import handover as ch

    with empty.store.handover_tx() as tx:
        tx.put(
            {
                "v": 2,
                "kind": ch.KIND_MERGE,
                "id": "dead",
                "state": ch.MERGING,
                "to_url": "http://192.0.2.9:8787",
                "auto": True,
                "closing": True,
            }
        )
    assert refused_at_the_store(empty)
    empty.app.tick_merge()
    assert empty.row() is None  # 자동 합치기의 닫힌 행은 지운다
    assert not refused_at_the_store(empty)


def test_m1_a_manual_closing_row_keeps_the_merge_but_drops_the_closing(srv):
    merge(srv)
    with srv.store.handover_tx() as tx:
        row = dict(tx.row)
        row["closing"] = True
        tx.put(row)
    assert refused_at_the_store(srv)
    srv.app._reopen_stale_closing()  # 서비스를 건드리기 전에 죽은 합치기 — 다시 노크로 이어 간다
    row = srv.row()
    assert row is not None and row["state"] == "merging" and "closing" not in row
    assert not refused_at_the_store(srv)


@pytest.mark.parametrize("state", ["merging"])
def test_m1_a_merging_row_without_closing_does_not_gate_the_store(srv, state):
    merge(srv)
    assert srv.row()["state"] == state
    assert not refused_at_the_store(srv)  # 기다리는 동안은 점검 · 반복 시도가 그대로 돈다
