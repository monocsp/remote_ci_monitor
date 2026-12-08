"""메인 교체 A 쪽의 흐름(M9 PR3) — 제안 · 복사 · 드레인 · 봉인 · 취소 · 리스.

명세는 docs/m9-workplan.md §4.3 · §5 의 PR3 행. 시간은 `srv.clock.advance()` 로만 민다(벽시계 sleep
없음). 실제 서비스 관리자 · 홈 · 8787 에는 닿지 않는다.
"""

from __future__ import annotations

import threading

import pytest

from handover_support import HandoverServer, fake_services  # noqa: F401
from remote_ci_monitor.core import handover as ch
from remote_ci_monitor.core.model import QUEUED, SUCCEEDED, Requester, Source
from remote_ci_monitor.store import StoreError
from test_worker_api import GIT_SHA, T0


@pytest.fixture
def srv(tmp_path, fake_services):  # noqa: F811
    s = HandoverServer(tmp_path)
    s.paired("build-02")
    yield s
    s.close()


def hold_draining(srv: HandoverServer) -> tuple[str, int]:
    """원격 워커 build-03 에서 도는 잡 하나를 둔 채 `draining` 으로 간다 — 봉인이 미뤄진다."""
    srv.registered("build-03")
    jid = srv.queued_job()
    assert srv.claimed("build-03") == jid
    hid = srv.to_draining()
    assert srv.state() == ch.DRAINING, srv.row()
    return hid, jid


# ── 권한 · 상태 ──────────────────────────────────────────────────────────────


@pytest.mark.parametrize("who", ["alice", "build-02", None, "basic"])
def test_ho24_offer_needs_an_admin_token(srv, who):
    headers = {"Authorization": "Basic YTpi"} if who == "basic" else None
    status, _ = srv.req(
        "POST",
        "/api/handover",
        token=None if who == "basic" else who,
        json_body={"target": "build-02"},
        headers=headers,
    )
    assert status in (401, 403)
    assert srv.row() is None


def test_ho94_only_the_target_sees_the_handover_key_in_its_heartbeat(srv):
    srv.registered("build-03")
    srv.offer("build-02")
    _, other = srv.heartbeat("build-03")
    _, target = srv.heartbeat("build-02")
    assert "handover" not in other
    assert target["handover"]["role"] == "target"


def test_ho96_a_copying_coordinator_still_takes_jobs(srv):
    srv.to_copying()
    before = srv.jobs_count()
    status, body = srv.submit()
    assert status == 201, body
    assert srv.jobs_count() == before + 1


def test_ho9_two_offers_at_once_only_one_wins(srv):
    srv.paired("build-03")
    barrier = threading.Barrier(2)
    out: list[tuple[int, dict]] = []

    def go(name: str) -> None:
        barrier.wait()
        out.append(srv.api("POST", "/api/handover", {"target": name}))

    threads = [threading.Thread(target=go, args=(n,)) for n in ("build-02", "build-03")]
    [t.start() for t in threads]
    [t.join() for t in threads]
    statuses = sorted(s for s, _ in out)
    assert statuses == [200, 409], out
    loser = next(b for s, b in out if s == 409)
    assert loser["code"] == "handover_active"


# ── 드레인 ───────────────────────────────────────────────────────────────────


def test_ho41_a_draining_coordinator_hands_out_no_job(srv):
    srv.registered("build-03", lanes=2)
    running = srv.queued_job()
    assert srv.claimed("build-03", 1) == running
    ids = [srv.queued_job() for _ in range(3)]
    srv.to_draining()
    assert srv.state() == ch.DRAINING
    status, _ = srv.claim("build-03", 2)
    assert status == 204
    srv.clock.advance(10)
    assert all(srv.store.get_job(i).state == QUEUED for i in ids)


def test_ho40_a_job_running_on_a_remote_worker_finishes_for_real(srv):
    hid, jid = hold_draining(srv)
    status, _ = srv.finish("build-03", jid, SUCCEEDED, exit_code=0)
    assert status == 200
    assert srv.store.get_job(jid).state == SUCCEEDED
    assert srv.state() == ch.DRAINING  # 판정은 다음 회차 — 아직 봉인 전
    srv.app.tick_handover()
    assert srv.state() == ch.SEALED
    assert srv.row()["id"] == hid


def test_ho42_draining_waits_for_the_running_job_then_seals(srv):
    _hid, jid = hold_draining(srv)
    srv.app.tick_handover()
    assert srv.state() == ch.DRAINING
    srv.finish("build-03", jid, SUCCEEDED, exit_code=0)
    srv.app.tick_handover()
    assert srv.state() == ch.SEALED


def test_ho80_an_uploading_bundle_keeps_the_coordinator_draining(srv):
    srv.registered("build-03")
    jid = srv.queued_job()
    conn = srv.store._conn()
    conn.execute(
        "INSERT INTO job_artifacts (job_id, state, reserved_bytes, collected_at) "
        "VALUES (?, 'uploading', 0, ?)",
        (jid, "2026-09-06T12:00:00Z"),
    )
    srv.to_draining()
    assert srv.state() == ch.DRAINING
    conn.execute("UPDATE job_artifacts SET state='ready' WHERE job_id=?", (jid,))
    srv.app.tick_handover()
    assert srv.state() == ch.SEALED


def test_ho43_a_silent_target_cancels_a_drain_and_the_pause_goes_back(srv):
    hold_draining(srv)
    assert srv.store.get_paused() is not None
    srv.clock.advance(121)
    srv.app.tick_handover()
    assert srv.row() is None
    assert srv.store.get_paused() is None
    status, _ = srv.submit()
    assert status == 201


def test_ho95_a_copying_handover_expires_without_heartbeats(srv):
    srv.to_copying()
    srv.clock.advance(121)
    srv.app.tick_handover()
    assert srv.row() is None


def test_ho140_heartbeats_keep_a_copying_handover_alive(srv):
    hid = srv.to_copying()
    for _ in range(26):  # 5초마다 130초
        srv.clock.advance(5)
        srv.progress("build-02", hid, "copying")
        srv.app.tick_handover()
    assert srv.state() == ch.COPYING


# ── 취소 ─────────────────────────────────────────────────────────────────────


def test_ho44_deleting_a_sealed_handover_reopens_the_coordinator(srv):
    srv.registered("build-03")
    jid = srv.queued_job()
    srv.to_sealed()
    status, _ = srv.submit()
    assert status == 409
    status, body = srv.api("DELETE", "/api/handover")
    assert status == 200, body
    status, _ = srv.submit()
    assert status == 201
    assert srv.claimed("build-03") == jid


def test_ho107_a_cancelled_handover_leaves_no_self_token_and_no_folder(srv):
    hid = srv.to_sealed()
    name = srv.row()["self_token_name"]
    assert srv.store.token_row(name) is not None
    srv.api("DELETE", "/api/handover")
    assert srv.store.token_row(name) is None
    assert not (srv.cfg.data_dir / "handover" / hid).exists()


def test_ho49_a_full_disk_while_sealing_cancels_and_leaves_no_copy(srv):
    def full(src, dst):
        dst.write_bytes(b"partial")
        raise OSError(28, "No space left on device")

    srv.app.handover_copy_fn = full
    hid = srv.to_draining()
    assert srv.row() is None
    assert not any((srv.cfg.data_dir / "handover").glob(f"{hid}*"))
    assert srv.store.get_paused() is None


def test_ho152_a_leaving_target_cancels_an_offer(srv):
    srv.to_copying()
    assert srv.app.handover_cancel_for_leave("build-02") is True
    assert srv.row() is None
    assert srv.store.handover_last()["code"] == "target_left"


def test_ho152_leaving_a_sealed_handover_does_nothing(srv):
    srv.to_sealed()
    assert srv.app.handover_cancel_for_leave("build-02") is False
    assert srv.state() == ch.SEALED


# ── 관문 ─────────────────────────────────────────────────────────────────────


def test_ho104_a_sealed_coordinator_answers_other_workers_with_503(srv):
    srv.registered("build-03")
    srv.to_sealed()
    status, body = srv.register("build-03")
    assert status == 503
    assert body["code"] == "handing_over"


def test_ho64_a_sealed_coordinator_adds_no_job_row_by_any_path(srv):
    srv.to_sealed()
    before = srv.jobs_count()
    srv.app.sweep_checks()
    with pytest.raises(StoreError):
        srv.store.create_job(
            preset="ok",
            inputs={},
            key="k",
            concurrency_group=None,
            source=Source(mode="git_ref", ref=GIT_SHA),
            requester=Requester(name="alice-laptop", label="a@h"),
            timeout_seconds=60,
            join_key=None,
            now=T0,
        )
    assert srv.jobs_count() == before


@pytest.mark.parametrize(
    "who",
    [None, "alice", "build-02", "basic"],
)
@pytest.mark.parametrize(
    ("method", "path"),
    [
        ("GET", "/api/handover"),
        ("GET", "/api/handover/targets"),
        ("POST", "/api/handover/start"),
        ("DELETE", "/api/handover"),
        ("POST", "/api/handover/live"),
    ],
)
def test_ho182_the_admin_routes_refuse_everyone_but_an_admin(srv, who, method, path):
    srv.offer("build-02")
    row = srv.row()
    paused = srv.store.get_paused()
    headers = {"Authorization": "Basic YTpi"} if who == "basic" else None
    status, _ = srv.req(
        method,
        path,
        token=None if who == "basic" else who,
        json_body={"id": row["id"], "old_main_gone": True},
        headers=headers,
    )
    assert status in (401, 403)
    assert srv.row() == row
    assert srv.store.get_paused() == paused


def test_ho_reasons_the_status_shows_the_handover_and_the_pause_reason(srv):
    assert srv.status()["handover"] is None
    hold_draining(srv)
    doc = srv.status()
    assert doc["handover"]["state"] == ch.DRAINING
    assert doc["server"]["paused"]["reason"] == "handover"
    status, health = srv.req("GET", "/api/health")
    assert health["handover"]["state"] == ch.DRAINING


# ── 검토 1라운드(LOW 2 · LOW 3) ───────────────────────────────────────────────


def test_review1_low2_progress_that_is_not_known_is_null_and_not_zero(srv):
    srv.offer("build-02")  # 아직 heartbeat 가 없다 — 진행은 모른다
    _, doc = srv.api("GET", "/api/handover")
    assert doc["handover"]["done_bytes"] is None and doc["handover"]["total_bytes"] is None
    summary = srv.status()["handover"]
    assert summary["done_bytes"] is None and summary["total_bytes"] is None


def test_review1_low2_known_progress_is_shown_as_sent(srv):
    hid = srv.to_copying()
    srv.progress("build-02", hid, done_bytes=0, total_bytes=0)
    summary = srv.status()["handover"]
    assert summary["done_bytes"] == 0 and summary["total_bytes"] == 0  # 0 은 아는 값이다


def test_review1_low3_an_unreadable_handover_row_is_not_reported_as_no_handover(srv, monkeypatch):
    def broken():
        raise StoreError("database is locked")

    # 관문은 요청마다 행을 읽으므로 상태 문서 쪽만 깨뜨린다 — 이 두 곳이 못 읽음을 가려야 한다
    monkeypatch.setattr(srv.app, "handover_summary", broken)
    monkeypatch.setattr(srv.app, "handover_health", broken)
    marker = {"state": None, "error": "unreadable"}
    assert srv.status()["handover"] == marker
    status, health = srv.req("GET", "/api/health")
    assert health["handover"] == marker
