"""다른 신원의 메인에 합치기(M9 PR6) — 요청 · 대기 잡 · 노크 · 서브가 되기 · 빈 메인의 자동 노크.

명세는 docs/m9-workplan.md §4.8 2 · 3 과 §5 의 PR6 행. 노크 · 찾기 · hello 는 대역이고 서비스
관리자는 `fake_services` 다(실제 launchctl · 8787 · 망에 닿지 않는다). 노크는 시험이 손으로 부르는
`tick_merge` 가 부르고(`merge_autorun = False`), 시간은 `srv.clock.advance()` 로만 민다.
"""

from __future__ import annotations

import tomllib

import pytest

from coordinators_support import OTHER, OWN_NAME, Knock, Net, found
from handover_support import HandoverServer, fake_services  # noqa: F401
from remote_ci_monitor.handover import read_marker, worker_config_path


def make(tmp_path, *, paired: bool = True) -> HandoverServer:
    s = HandoverServer(tmp_path, advertise=True, advertise_name=OWN_NAME)
    if paired:
        s.paired("build-02")
    s.net = Net()
    s.net.plug(s.app)
    s.knock = Knock()
    s.app.coord_knock_fn = s.knock
    s.app.merge_autorun = False  # 노크는 시험이 `tick_merge` 로 부른다
    s.retired_calls = []
    s.app.handover_on_retired = lambda kind, code: s.retired_calls.append((kind, code))
    return s


@pytest.fixture
def srv(tmp_path, fake_services):  # noqa: F811
    s = make(tmp_path)
    s.services = fake_services
    yield s
    s.close()


def merge(srv: HandoverServer, url: str = OTHER, token: str = "admin"):
    return srv.api("POST", "/api/merge", {"url": url}, token=token)


def finish_jobs(srv: HandoverServer, *ids: int) -> None:
    for jid in ids:
        srv.store._conn().execute("UPDATE jobs SET state='succeeded' WHERE id=?", (jid,))


def schedule_job(srv: HandoverServer, jid: int, not_before: float) -> None:
    srv.store._conn().execute(
        "UPDATE jobs SET state='scheduled', not_before=? WHERE id=?", (not_before, jid)
    )


# ── 시작 · 거절 ──────────────────────────────────────────────────────────────


def test_a_merge_row_has_an_id_the_target_and_the_prior_pause(srv):
    status, body = merge(srv)
    assert status == 200, body
    row = srv.row()
    assert row["v"] == 2 and row["kind"] == "merge" and row["state"] == "merging"
    assert row["to_url"] == OTHER and row["by"] == "macmini-admin"
    assert row["id"] and "prior_paused" in row and row["started_at"]
    assert body["handover"]["id"] == row["id"]


@pytest.mark.parametrize(
    "body",
    [
        {},
        {"url": ""},
        {"url": 5},
        {"url": "ftp://192.0.2.9:21"},
        {"url": "http://user:pw@192.0.2.9:8787"},
        {"url": "not a url"},
    ],
)
def test_a_merge_needs_an_http_address(srv, body):
    status, _ = srv.api("POST", "/api/merge", body)
    assert status == 400
    assert srv.row() is None


def test_a_merge_cannot_start_while_a_handover_is_in_progress(srv):
    srv.to_copying()
    status, body = merge(srv)
    assert status == 409 and body["code"] == "handover_active"
    assert srv.row()["kind"] == "handover"


def test_ho163_a_scheduled_job_refuses_the_merge(srv):
    jid = srv.queued_job()
    schedule_job(srv, jid, 1_900_000_000.0)
    status, body = merge(srv)
    assert status == 409 and body["code"] == "merge_has_scheduled"
    assert body["scheduled"] == 1 and body["latest_not_before"]
    assert srv.row() is None


def test_ho184_the_merge_route_is_for_admins_only(srv):
    for who in (None, "alice", "build-02"):
        status, _ = merge(srv, token=who)
        assert status in (401, 403)
    basic = {"Authorization": "Basic YTpi"}
    status, _ = srv.req("POST", "/api/merge", token=None, json_body={"url": OTHER}, headers=basic)
    assert status in (401, 403)
    assert srv.row() is None


def test_the_merge_route_takes_only_post_and_get_needs_an_admin_too(srv):
    status, _ = srv.api("PUT", "/api/merge", {"url": OTHER})
    assert status == 405
    status, _ = srv.api("GET", "/api/merge", token="alice")
    assert status == 403
    status, body = srv.api("GET", "/api/merge")
    assert status == 200 and body["merge"] is None
    assert body["counts"]["scheduled"] == 0 and "paired" in body["counts"]


# ── 기다림 · 막힘 · 취소 ─────────────────────────────────────────────────────


def test_ho136_a_merging_coordinator_refuses_new_jobs_and_keeps_the_rows(srv):
    merge(srv)
    before = srv.jobs_count()
    status, body = srv.submit()
    assert status == 409 and body["code"] == "handing_over"
    assert srv.jobs_count() == before


def test_a_merging_coordinator_keeps_serving_claims_and_reads(srv):
    merge(srv)
    status, _ = srv.api("GET", "/api/status")
    assert status == 200
    status, body = srv.heartbeat("build-02")
    assert status == 200, body


def test_ho135_the_knock_waits_until_the_waiting_jobs_are_done(srv):
    j1, j2 = srv.queued_job(), srv.queued_job()
    status, body = merge(srv)
    assert status == 200, body
    srv.app.tick_merge()
    assert srv.knock.calls == []
    finish_jobs(srv, j1)
    srv.app.tick_merge()
    assert srv.knock.calls == []
    finish_jobs(srv, j2)
    srv.app.tick_merge()
    assert srv.knock.calls == [OTHER]


def test_a_running_job_also_holds_the_knock_back(srv):
    jid = srv.queued_job()
    srv.store._conn().execute("UPDATE jobs SET state='running' WHERE id=?", (jid,))
    merge(srv)
    srv.app.tick_merge()
    assert srv.knock.calls == []
    finish_jobs(srv, jid)
    srv.app.tick_merge()
    assert srv.knock.calls == [OTHER]


def test_ho164_the_delete_with_the_merge_id_lifts_the_merging(srv):
    status, body = merge(srv)
    hid = body["handover"]["id"]
    status, _ = srv.submit()
    assert status == 409
    status, body = srv.api("DELETE", f"/api/handover?id={hid}")
    assert status == 200 and body["handover"] is None
    assert srv.row() is None
    status, _ = srv.submit()
    assert status == 201
    assert srv.knock.calls == []


def test_a_delete_with_another_id_leaves_the_merging(srv):
    merge(srv)
    status, body = srv.api("DELETE", "/api/handover?id=nope")
    assert status == 409 and body["code"] == "no_handover"
    assert srv.state() == "merging"


def test_a_lifted_merge_never_knocks_later(srv):
    j1 = srv.queued_job()
    status, body = merge(srv)
    srv.api("DELETE", f"/api/handover?id={body['handover']['id']}")
    finish_jobs(srv, j1)
    srv.app.tick_merge()
    assert srv.knock.calls == []


def test_the_code_is_shown_to_admins_while_the_knock_waits(srv):
    merge(srv)
    seen: dict = {}

    def peek():
        seen["admin"] = srv.api("GET", "/api/merge")
        seen["alice"] = srv.api("GET", "/api/merge", token="alice")
        seen["status"] = srv.api("GET", "/api/status")

    srv.knock.on_show = peek
    srv.app.tick_merge()
    status, body = seen["admin"]
    assert status == 200 and body["merge"]["code"] == "ABCD-EFGH"
    assert body["merge"]["to_url"] == OTHER and body["merge"]["auto"] is False
    assert seen["alice"][0] == 403
    assert "ABCD-EFGH" not in str(seen["status"][1])  # 코드는 누구나 읽는 상태 문서에 없다


def test_a_knock_that_fails_gives_the_coordinator_back(srv):
    from remote_ci_monitor.knock_client import KnockStop

    merge(srv)
    srv.knock.fail = KnockStop("no coordinator connected this machine within 60 minutes")
    srv.app.tick_merge()
    assert srv.row() is None
    assert srv.store.handover_last()["code"] == "knock_failed"
    status, _ = srv.submit()
    assert status == 201
    assert not worker_config_path(srv.cfg).exists()


# ── 서브가 된다 ──────────────────────────────────────────────────────────────


def test_ho137_after_the_approval_this_computer_is_a_worker_of_the_other_coordinator(srv):
    status, body = merge(srv)
    hid = body["handover"]["id"]
    srv.app.tick_merge()
    conf = tomllib.loads(worker_config_path(srv.cfg).read_text())
    assert conf["server"] == OTHER
    assert conf["token"] == srv.knock.doc["token"] and conf["name"] == "me-worker"
    assert conf["pair_secret"] == srv.knock.doc["pair_secret"]
    marker = read_marker(srv.cfg.data_dir)
    assert marker["kind"] == "merge" and marker["id"] == hid and marker["to_url"] == OTHER
    assert marker["became_sub_at"] and marker["at"]
    assert srv.retired_calls == [("retired", None)]
    assert srv.services.words("bootstrap")  # 워커 서비스를 올렸다


def test_the_server_service_is_not_touched_by_a_merge(srv):
    merge(srv)
    srv.app.tick_merge()
    assert not srv.services.words("bootout")
    assert not srv.services.words("remove")


def test_an_existing_worker_config_is_moved_aside(srv):
    conf = worker_config_path(srv.cfg)
    conf.parent.mkdir(parents=True, exist_ok=True)
    conf.write_text('server = "http://old:8787"\n')
    _, body = merge(srv)
    srv.app.tick_merge()
    assert (conf.parent / f"worker.toml.before-{body['handover']['id']}").exists()
    assert tomllib.loads(conf.read_text())["server"] == OTHER


def test_a_cancel_after_the_approval_changes_nothing(srv):
    _, body = merge(srv)
    srv.app.tick_merge()
    status, _ = srv.api("DELETE", f"/api/handover?id={body['handover']['id']}")
    assert status in (409, 503)
    assert read_marker(srv.cfg.data_dir) is not None


def test_a_service_that_fails_to_start_keeps_the_coordinator_working(srv):
    srv.services.fail_bootstrap = True
    merge(srv)
    srv.app.tick_merge()
    assert read_marker(srv.cfg.data_dir) is None
    assert srv.retired_calls == []
    assert srv.row() is None
    status, _ = srv.submit()
    assert status == 201


# ── 빈 메인의 자동 노크 ──────────────────────────────────────────────────────


@pytest.fixture
def empty(tmp_path, fake_services):  # noqa: F811
    s = make(tmp_path, paired=False)
    s.services = fake_services
    s.net.found = [found("other")]
    yield s
    s.close()


def test_ho165_an_empty_coordinator_knocks_once_without_being_asked(empty):
    empty.app.tick_coordinators()
    assert empty.knock.calls == [OTHER]
    assert empty.store.handover_row() is None or empty.state() != "merging"


def test_ho165_a_coordinator_with_a_job_never_knocks_by_itself(empty):
    empty.queued_job()
    empty.app.tick_coordinators()
    assert empty.knock.calls == []


def test_ho165_a_coordinator_with_a_paired_device_never_knocks_by_itself(srv):
    srv.net.found = [found("other")]
    srv.app.tick_coordinators()
    assert srv.knock.calls == []


def test_the_auto_knock_is_sent_once_per_other_coordinator_even_after_a_restart(empty):
    empty.knock.fail = RuntimeError("expired")
    empty.app.tick_coordinators()
    assert empty.knock.calls == [OTHER]
    assert (
        empty.store._conn()
        .execute("SELECT 1 FROM server_state WHERE key=?", (f"merge_knocked:{OTHER}",))
        .fetchone()
    )
    empty.clock.advance(60)
    empty.app.tick_coordinators()
    empty.app._merge_knocked.clear()  # 서버를 다시 켠 것과 같다 — 기억은 DB 에만 있다
    empty.clock.advance(60)
    empty.app.tick_coordinators()
    assert empty.knock.calls == [OTHER]


def test_an_auto_knock_does_not_stop_the_coordinator_from_taking_jobs(empty):
    def during():
        status, _ = empty.submit()
        assert status == 201

    empty.knock.on_show = during
    empty.app.tick_coordinators()
    assert empty.knock.calls == [OTHER]


def test_an_auto_knock_that_was_approved_runs_the_jobs_that_came_meanwhile_first(empty):
    jid = []

    def during():
        jid.append(empty.queued_job())

    empty.knock.on_show = during
    empty.app.tick_coordinators()
    assert not worker_config_path(empty.cfg).exists()  # 잡이 남아 있어 아직이다
    finish_jobs(empty, jid[0])
    empty.app.tick_merge()
    assert tomllib.loads(worker_config_path(empty.cfg).read_text())["server"] == OTHER
    assert read_marker(empty.cfg.data_dir)["kind"] == "merge"


def test_the_auto_knock_code_is_shown_to_admins(empty):
    seen: dict = {}
    empty.knock.on_show = lambda: seen.update(doc=empty.api("GET", "/api/merge")[1])
    empty.app.tick_coordinators()
    assert seen["doc"]["merge"]["auto"] is True and seen["doc"]["merge"]["code"] == "ABCD-EFGH"


# ── 리뷰 1 (MED 1 · MED 2 · LOW 3) ───────────────────────────────────────────


def test_review1_med1_a_scheduled_job_that_came_during_the_auto_knock_is_not_stranded(empty):
    def during():
        jid = empty.queued_job()
        schedule_job(empty, jid, 1_900_000_000.0)

    empty.knock.on_show = during
    empty.app.tick_coordinators()
    empty.app.tick_merge()
    assert not worker_config_path(empty.cfg).exists()
    assert read_marker(empty.cfg.data_dir) is None
    assert empty.retired_calls == []
    status, _ = empty.submit()
    assert status == 201  # 이 메인은 계속 일한다


def test_review1_med1_the_idle_check_counts_scheduled_jobs(srv):
    jid = srv.queued_job()
    schedule_job(srv, jid, 1_900_000_000.0)
    assert srv.app._merge_idle() is False


def test_review1_med2_a_marker_that_already_exists_is_found_before_the_service_is_touched(srv):
    from remote_ci_monitor.handover import write_marker_new

    assert write_marker_new(srv.cfg.data_dir, {"v": 1, "kind": "merge", "id": "old"})
    merge(srv)
    srv.app.tick_merge()
    assert srv.services.words("bootstrap") == []
    assert srv.retired_calls == []
    assert not worker_config_path(srv.cfg).exists()


def test_review1_med2_a_marker_that_appears_during_the_knock_is_found_before_the_service_is_touched(
    srv,
):
    # `tick_merge` already returns early for a marker that exists when the tick starts (S7), so
    # that case never reaches `_join`. A marker that shows up while the knock waits for the
    # approval does: `_join` must find it before it writes the config or starts the service.
    from remote_ci_monitor.handover import write_marker_new

    def other_main_wins():
        assert write_marker_new(srv.cfg.data_dir, {"v": 1, "kind": "merge", "id": "old"})

    srv.knock.on_show = other_main_wins
    merge(srv)
    srv.app.tick_merge()
    assert srv.knock.calls == [OTHER]
    assert read_marker(srv.cfg.data_dir)["id"] == "old"
    assert srv.services.words("bootstrap") == []
    assert srv.services.words("bootout") == []
    assert srv.retired_calls == []
    assert not worker_config_path(srv.cfg).exists()


def test_review1_med2_a_failed_marker_write_takes_the_worker_service_down_again(srv, monkeypatch):
    from remote_ci_monitor import coordinators

    monkeypatch.setattr(coordinators, "write_marker_new", lambda *a, **k: False)
    merge(srv)
    srv.app.tick_merge()
    assert srv.services.words("bootstrap") != []  # 서비스는 올라갔다가
    assert srv.services.words("bootout") != []  # 내려왔다
    assert srv.retired_calls == []
    assert not worker_config_path(srv.cfg).exists()


def test_review1_low3_the_previous_worker_config_comes_back_when_writing_the_new_one_fails(
    srv, monkeypatch
):
    from remote_ci_monitor import coordinators

    conf = worker_config_path(srv.cfg)
    conf.parent.mkdir(parents=True, exist_ok=True)
    conf.write_text("# mine\n")

    def boom(*a, **k):
        raise OSError("disk full")

    monkeypatch.setattr(coordinators, "write_private", boom)
    merge(srv)
    srv.app.tick_merge()
    assert conf.read_text() == "# mine\n"
    assert read_marker(srv.cfg.data_dir) is None
