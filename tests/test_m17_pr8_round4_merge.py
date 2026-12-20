# ruff: noqa: F811  # 픽스처(`srv` · `empty` · `fake_services`)를 가져와 인자로 받는다
"""M17 PR8 4라운드 — 합치는 도중의 두 번째 노크가 닫힌 문을 다시 열지 못한다(H1)."""

from __future__ import annotations

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import coordinators
from remote_ci_monitor.handover import read_marker, write_marker_new
from test_coordinators_merge import empty, merge, srv  # noqa: F401
from test_m17_pr8_round3_merge import refused_at_the_store


def _second_knock_during_the_join(s, monkeypatch) -> dict:
    """서비스를 올리는 순간(문이 닫힌 채 `_join` 이 도는 중) 점검 고리가 한 번 더 돈다."""
    seen: dict = {}
    real = coordinators._register_worker_service

    def during_the_join(config, target):
        s.knock.fail = RuntimeError("the second knock failed")
        s.app.tick_merge()
        seen["submit"] = s.submit()[0]
        seen["store"] = refused_at_the_store(s)
        seen["knocks"] = len(s.knock.calls)
        return real(config, target)

    monkeypatch.setattr(coordinators, "_register_worker_service", during_the_join)
    return seen


def test_h1_a_second_knock_during_an_automatic_join_does_not_reopen_admission(empty, monkeypatch):
    seen = _second_knock_during_the_join(empty, monkeypatch)
    empty.app.tick_coordinators()
    assert seen["submit"] == 409  # 열린 문이 없다
    assert seen["store"] is True
    assert seen["knocks"] == 1  # 두 번째 노크를 보내지도 않았다
    assert read_marker(empty.cfg.data_dir)["kind"] == "merge"
    assert empty.state() == "retired"
    assert empty.row()["state"] == "retired"


def test_h1_a_second_knock_during_a_manual_join_does_not_cancel_the_row(srv, monkeypatch):
    merge(srv)
    seen = _second_knock_during_the_join(srv, monkeypatch)
    srv.app.tick_merge()
    assert seen["submit"] == 409
    assert seen["store"] is True
    assert seen["knocks"] == 1
    assert read_marker(srv.cfg.data_dir)["kind"] == "merge"
    assert srv.row()["state"] == "retired"


def test_h1_a_failing_knock_never_cancels_a_closing_row(srv):
    """다른 길로 닫힌 행에 닿은 노크의 실패도 그 행을 지우지 못한다."""
    merge(srv)
    with srv.store.handover_tx() as tx:
        row = dict(tx.row)
        row["closing"] = True
        tx.put(row)
    srv.knock.fail = RuntimeError("no")
    hid = srv.row()["id"]
    srv.app._merge_begin(hid, srv.row()["to_url"], auto=False)
    row = srv.row()
    assert row is not None and row["id"] == hid and row.get("closing") is True
    assert refused_at_the_store(srv)


def test_s7_a_retired_marker_stops_the_merge_tick(srv):
    merge(srv)
    assert write_marker_new(srv.cfg.data_dir, {"v": 1, "kind": "merge", "id": "x"})
    srv.app.tick_merge()
    assert srv.knock.calls == []
