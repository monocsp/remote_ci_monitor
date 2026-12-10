# ruff: noqa: F811 — 가져온 픽스처 `fake` 를 시험의 인자로 다시 쓴다
"""M7 PR7 — 배치를 적지 않은 프리셋도 증명된 다른 컴퓨터를 스스로 쓴다(명세 `docs/m7-workplan.md`
§4.9 · §7.1 의 PK116 · PK117 · PK118 · PK123 · PK125 · PK134~PK136 · PK138~PK140).

PK115(진짜 워커 둘로 도는 실기)는 `(live)` 행이라 이 파일에 없다.

세 층이다. 위는 설정(`parse_preset`)이 자동 프리셋을 가르는 규칙, 가운데는 시험 서버
(`test_server_m5n.M5nServer`)와 가짜 워커가 판정 · claim · 고리 · 라우트에 그 규칙을 쓰는지,
아래는 저장소 스위치의 씨앗(`seed_repo_share`)이다. 시계는 주입한 것을 손으로 민다 — 잠이나 벽시계에
기대지 않는다.

분배기 컴퓨터는 `COORD` 로 못 박고 시운전 대상은 `HOST_B` 의 원격 워커 `build-02`(풀 `mac2`)다.
제 풀(`default`)의 워커는 `mbp` 다. 「씨앗을 피하는 준비」(명세 §7.1 아래): 서버를 띄우지 않는
시험은 씨앗을 안 부르므로 따로 준비가 없다.
"""

from __future__ import annotations

import json
import shutil
from typing import Any

import pytest

from gitrepo import build_remote
from remote_ci_monitor.config import parse_preset
from remote_ci_monitor.core import trial as tr
from remote_ci_monitor.core.model import PLACEMENT_CAPABLE, PLACEMENT_POOL
from remote_ci_monitor.store import Store
from test_cli_m5n import fake  # noqa: F401  (CLI 시험이 쓰는 픽스처다)
from test_cli_m5n import run as cli_run
from test_server_m5n import HOST_B, HOST_C, M5nServer
from test_trials_m7 import (
    COORD,
    ask,
    bases,
    key_state,
    local_sample,
    now_of,
    put_cpu,
    run_trial,
    trial_jobs,
    verdict_of,
)

PRESETS = """
[[presets]]
name = "auto"
source_modes = ["tree", "git_ref"]
repo = "app"
trial_runs = 1
argv = ["sh", "-c", "echo auto"]

[[presets]]
name = "treeauto"
argv = ["sh", "-c", "echo tree"]

[[presets]]
name = "needslinux"
source_modes = ["git_ref"]
repo = "app"
argv = ["true"]
[presets.needs]
os = ["linux"]

[[presets]]
name = "explicit_tree"
placement = "any-capable"
argv = ["true"]

[[presets]]
name = "pinned"
pool = "mac2"
argv = ["true"]

[[presets]]
name = "defpool"
pool = "default"
argv = ["true"]

[[repos]]
name = "other"
url = "{other_url}"

[[presets]]
name = "otherauto"
source_modes = ["git_ref"]
repo = "other"
trial_runs = 1
argv = ["true"]
"""
NAMES = [
    "auto",
    "treeauto",
    "needslinux",
    "explicit_tree",
    "pinned",
    "defpool",
    "otherauto",
]


def presets_toml(tmp_path) -> str:
    return PRESETS.replace("{other_url}", str(tmp_path / "other.git"))


@pytest.fixture
def srv(tmp_path):
    s = M5nServer(tmp_path, presets=presets_toml(tmp_path), tokens=None)
    s.app._local_host_key = COORD
    s.app.measure_capabilities()
    yield s
    s.close()


def report(
    s: M5nServer,
    worker: str = "build-02",
    *,
    pool: str = "mac2",
    host: str = HOST_B,
    lanes: int = 1,
    accept_any: bool = True,
    names: list[str] | None = None,
) -> str:
    gen = s.generation(worker, pool=pool, lanes=lanes)
    body = {
        n: {
            "missing_tools": [],
            "workspace_tools": [],
            "missing_passthrough": [],
            "missing_paths": [],
        }
        for n in names or NAMES
    }
    status, resp = s.report(
        worker,
        gen,
        host_key=host,
        accept_any=accept_any,
        presets=None,
        extra={"presets": body, "repos": ["app", "other"]},
    )
    assert status == 200, resp
    return gen


def ready(s: M5nServer, worker: str = "build-02", **kw: Any) -> None:
    report(s, worker, **kw)
    put_cpu(s, worker)
    ask(s, worker)


def switch(s: M5nServer, on: Any, *, token: str = "admin", repo: str = "app"):
    return s.req("POST", f"/api/repos/{repo}/share", token=token, json_body={"on": on})


def state_doc(s: M5nServer, key: str) -> dict[str, Any] | None:
    row = s.store._conn().execute("SELECT value FROM server_state WHERE key=?", (key,)).fetchone()
    return json.loads(row["value"]) if row else None


def row_of(s: M5nServer, jid: int) -> dict[str, Any]:
    for pool in s.status()["pools"]:
        for r in pool["queue"]:
            if r["id"] == jid:
                return r
    raise AssertionError(f"job {jid} is not in the queue")


def routing_repos(s: M5nServer) -> list[dict[str, Any]]:
    status, doc = s.req("GET", "/api/routing", token="alice")
    assert status == 200, doc
    return doc["repos"]


# ─────────────────────────────────────────────────────────────────────────────
# 1. 설정 — 무엇이 자동 프리셋인가(PK118)
# ─────────────────────────────────────────────────────────────────────────────


def mk(**kw: Any):
    return parse_preset({"name": "x", "argv": ["true"], **kw})


def test_pk118_a_preset_with_no_placement_written_is_automatic_and_capable():
    p = mk()
    assert p.auto is True and p.placement == PLACEMENT_CAPABLE
    # 큐 행과 잡 문서의 값은 오늘의 `capable` 이다 — 새 값이 생기지 않는다
    assert p.pool == "default"


def test_pk118_local_only_irreversible_and_a_pool_scope_group_stay_where_they_are():
    assert mk(local_only=True).auto is False
    assert mk(local_only=True).placement == PLACEMENT_POOL
    assert mk(irreversible=True).auto is False
    assert mk(irreversible=True).placement == PLACEMENT_POOL
    grouped = mk(concurrency_group="g")  # 범위의 기본은 `pool`
    assert grouped.auto is False and grouped.placement == PLACEMENT_POOL


def test_pk118_a_group_with_host_or_global_scope_is_automatic():
    assert mk(concurrency_group="g", concurrency_scope="host").auto is True
    assert mk(concurrency_group="g", concurrency_scope="global").auto is True


def test_pk118_what_a_person_wrote_is_left_alone():
    for kw in ({"pool": "default"}, {"pools": ["default"]}, {"placement": "pool"}):
        p = mk(**kw)
        assert p.auto is False and p.placement == PLACEMENT_POOL, kw
    explicit = mk(placement="any-capable")
    assert explicit.auto is False and explicit.placement == PLACEMENT_CAPABLE


# ─────────────────────────────────────────────────────────────────────────────
# 2. 제 풀은 오늘처럼(PK117)
# ─────────────────────────────────────────────────────────────────────────────


def test_pk117_a_dedicated_remote_worker_in_the_home_pool_still_takes_the_job(srv):
    report(srv, "mbp", pool="default", host=HOST_C, accept_any=False)
    jid = srv.queued("treeauto")
    status, body = srv.claim("mbp")
    assert status == 200 and body["job"]["id"] == jid, (status, body)


def test_pk117_an_accept_any_home_worker_without_a_passing_verdict_still_takes_the_job(srv):
    """검토 1 MED 2 — `accept_any = true` 인 제 풀의 워커도 그 프리셋의 판정이 eligible 이
    아니어도(보고에 그 프리셋이 없다) 오늘 풀 잡처럼 집는다. `takes_capable` 이 `capable` 에
    `home_capable` 을 더한다."""
    report(srv, "mbp", pool="default", host=HOST_C, accept_any=True, names=["pinned"])
    jid = srv.queued("treeauto")
    claimant = srv.app.claimant_for("mbp", "default", now_of(srv))
    assert claimant.accept_any is True and "treeauto" not in claimant.capable, claimant
    assert "treeauto" in claimant.home_capable
    status, body = srv.claim("mbp")
    assert status == 200 and body["job"]["id"] == jid, (status, body)


def test_pk117_a_local_lane_that_takes_no_any_capable_job_still_takes_it(tmp_path):
    s = M5nServer(
        tmp_path,
        presets=presets_toml(tmp_path),
        tokens=None,
        extra="local_accept_any = false\n",
    )
    try:
        s.app._local_host_key = COORD
        s.app.measure_capabilities()
        jid = s.queued("treeauto")
        now = now_of(s)
        local = s.app.local_claimant(now)
        assert "treeauto" in local.home_capable
        got = s.store.claim(1, now, pool="default", claimant=local, now_fn=s.app.now_fn)
        assert got is not None and got.id == jid
    finally:
        s.close()


# ─────────────────────────────────────────────────────────────────────────────
# 3. 스위치의 길 — 켜고 끈다(PK116)
# ─────────────────────────────────────────────────────────────────────────────


def test_pk116_only_an_admin_flips_the_switch_and_an_unknown_repo_is_404(srv):
    assert switch(srv, True, token="alice")[0] == 403
    assert srv.req("POST", "/api/repos/app/share", json_body={"on": True})[0] in (401, 403)
    assert switch(srv, True, repo="nope")[0] == 404
    assert switch(srv, "yes")[0] == 400
    assert srv.req("POST", "/api/repos/app/share", token="admin", json_body={})[0] == 400
    assert srv.req("GET", "/api/repos/app/share", token="admin")[0] == 405
    status, body = switch(srv, True)
    assert status == 200 and body == {"repo": "app", "share": True}, body
    assert routing_repos(srv) == [
        {"name": "app", "share": True, "auto": ["auto", "needslinux"]},
        {"name": "other", "share": False, "auto": ["otherauto"]},
    ]
    assert switch(srv, False)[1] == {"repo": "app", "share": False}
    assert [r["share"] for r in routing_repos(srv)] == [False, False]
    value = state_doc(srv, "repo_share:app")
    assert value is not None and value["on"] is False and value["v"] == 1
    assert value["by"] == "macmini-admin"


def test_pk116_while_it_is_on_a_trial_is_made_and_a_git_job_goes_there_then_it_stops(srv):
    assert switch(srv, True)[0] == 200
    bases(srv, 6, preset="auto")
    ready(srv)
    made = run_trial(srv)  # 시운전 한 번이 곧 증명(`trial_runs = 1`)
    assert srv.store.get_job(made).preset == "auto"
    v = verdict_of(srv, preset="auto")
    assert (v["state"], v["code"]) == ("eligible", "ok"), v
    on_job = srv.queued("auto", git=True)
    status, body = srv.claim("build-02")
    assert status == 200 and body["job"]["id"] == on_job, (status, body)
    assert srv.finish("build-02", on_job, "succeeded", exit_code=0)[0] == 200

    assert switch(srv, False)[0] == 200
    off_job = srv.queued("auto", git=True)
    assert srv.claim("build-02")[0] == 204
    assert srv.store.get_job(off_job).state == "queued"
    put_cpu(srv, "build-02")
    ask(srv)
    assert srv.app.create_trials() == []  # 새 시운전은 0개
    notes = {n["worker"]: n for n in row_of(srv, off_job)["placement_detail"]}
    note = notes["build-02"]
    assert (note["state"], note["code"], note["detail"]) == (
        "ineligible",
        "repo_not_shared",
        {"repo": "app"},
    ), note


# ─────────────────────────────────────────────────────────────────────────────
# 4. 켰다가 끈 저장소와 한 번도 켜지 않은 저장소(PK123 · PK134)
# ─────────────────────────────────────────────────────────────────────────────


def test_pk123_after_it_is_switched_off_a_proven_machine_takes_the_tree_job_not_the_git_job(srv):
    assert switch(srv, True)[0] == 200
    bases(srv, 6, preset="auto")
    ready(srv)
    run_trial(srv)
    assert verdict_of(srv, preset="auto")["code"] == "ok"
    assert switch(srv, False)[0] == 200
    git_job = srv.queued("auto", git=True)  # 먼저 낸 쪽이 먼저 집히는 순서다
    tree_job = srv.queued("auto")
    status, body = srv.claim("build-02")
    assert status == 200 and body["job"]["id"] == tree_job, (status, body)
    lane = row_of(srv, git_job)["expected_lane"]
    assert (lane or {}).get("worker") != "build-02", lane
    notes = {n["worker"]: n for n in row_of(srv, git_job)["placement_detail"]}
    assert notes["build-02"]["code"] == "repo_not_shared"
    assert [r["share"] for r in routing_repos(srv)][0] is False
    # 끈 뒤에 그 컴퓨터에 새 시운전이 생기지 않는다
    assert srv.finish("build-02", tree_job, "succeeded", exit_code=0)[0] == 200
    put_cpu(srv, "build-02")
    ask(srv)
    assert srv.app.create_trials() == []


def test_pk134_a_repo_never_switched_on_sends_nothing_anywhere_and_runs_at_home(srv):
    assert state_doc(srv, "repo_share:app") is None  # 열쇠가 없다 = 꺼짐
    bases(srv, 3, preset="auto")
    ready(srv)
    git_job = srv.queued("auto", git=True)
    tree_job = srv.queued("auto")
    assert srv.claim("build-02")[0] == 204  # K 는 증명이 없고 J 는 저장소가 꺼졌다
    for _ in range(3):  # 30초 고리를 세 번
        put_cpu(srv, "build-02")
        ask(srv)
        assert srv.app.create_trials() == []
        srv.clock.advance(30)
    assert trial_jobs(srv) == []
    assert not [k for k in srv.store.trial_state_rows()]
    notes = {n["worker"]: n for n in row_of(srv, git_job)["placement_detail"]}
    assert notes["build-02"]["code"] == "repo_not_shared"
    assert verdict_of(srv, preset="auto")["code"] == "trial_needed"
    assert routing_repos(srv)[0]["share"] is False and "by" not in routing_repos(srv)[0]
    # 제 풀의 워커는 둘 다 집는다
    report(srv, "mbp", pool="default", host=HOST_C, lanes=2)
    first = srv.claim("mbp", 1)
    second = srv.claim("mbp", 2)
    assert (first[0], second[0]) == (200, 200)
    assert {first[1]["job"]["id"], second[1]["job"]["id"]} == {git_job, tree_job}


# ─────────────────────────────────────────────────────────────────────────────
# 5. 증명할 수 없을 때(PK125)
# ─────────────────────────────────────────────────────────────────────────────


def test_pk125_an_automatic_preset_that_cannot_be_proven_is_not_sent_anywhere(srv, monkeypatch):
    assert switch(srv, True)[0] == 200
    local_sample(srv, monkeypatch, os="darwin")
    ready(srv)
    put_cpu(srv, "build-02", os="linux")
    ask(srv)
    # 기준 없음: 분배기 컴퓨터가 설정상 못 돈다
    assert verdict_of(srv, "@local", "needslinux")["code"] == "os_mismatch"
    v = verdict_of(srv, preset="needslinux")
    assert (v["state"], v["code"], v["detail"]) == (
        "ineligible",
        "trial_unavailable",
        {"why": "no_base"},
    ), v
    # `tree` 만 받는다
    v = verdict_of(srv, preset="treeauto")
    assert (v["state"], v["code"], v["detail"]) == (
        "ineligible",
        "trial_unavailable",
        {"why": "tree_only"},
    ), v
    assert srv.app.create_trials() == []
    assert srv.claim("build-02")[0] == 204
    # 비교: 사람이 `any-capable` 을 적은 프리셋은 오늘처럼 증명 없이 받는다
    v = verdict_of(srv, preset="explicit_tree")
    assert (v["state"], v["code"], v["detail"]) == ("eligible", "ok", {"unproven": "tree_only"}), v


# ─────────────────────────────────────────────────────────────────────────────
# 6. 다른 풀의 명세(PK138)
# ─────────────────────────────────────────────────────────────────────────────


def test_pk138_an_automatic_preset_is_in_another_pools_spec_and_a_pinned_one_is_not(srv):
    gen = srv.generation("build-02", pool="mac2")
    status, spec = srv.spec("build-02")
    assert status == 200, spec
    names = [p["name"] for p in spec["presets"]]
    assert "auto" in names and "treeauto" in names, names
    assert "defpool" not in names, names
    body = {
        n: {"missing_tools": [], "workspace_tools": [], "missing_passthrough": []} for n in names
    }
    status, resp = srv.report(
        "build-02",
        gen,
        presets=None,
        extra={"presets": body, "repos": ["app", "other"]},
    )
    assert status == 200, resp
    presets = srv.machines()["build-02"]["presets"]
    assert presets["auto"]["code"] in ("trial_needed", "trial_unavailable"), presets["auto"]
    assert presets["defpool"] == {"state": "ineligible", "code": "other_pool", "detail": {}}


# ─────────────────────────────────────────────────────────────────────────────
# 7. 제 풀의 전용 워커는 다섯 곳에서도 후보다(PK139)
# ─────────────────────────────────────────────────────────────────────────────

CHECK_PRESETS = """
[[presets]]
name = "simcheck"
source_modes = ["git_ref"]
repo = "app"
argv = ["sh", "-c", "echo check"]

[[presets]]
name = "gated"
checks = ["simcheck"]
argv = ["sh", "-c", "echo gated"]
"""


@pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH")
def test_pk139_a_dedicated_home_worker_is_a_candidate_in_the_queue_the_submit_and_the_health(
    tmp_path,
):
    root = tmp_path / "remote"
    root.mkdir()
    remote = build_remote(root)
    s = M5nServer(tmp_path, repo_url=remote.url, presets=CHECK_PRESETS, tokens=None)
    try:
        s.cfg.server.lanes = 0  # 로컬 레인이 없다 — 살아 있는 워커는 W 하나다
        s.app._local_host_key = COORD
        s.app.measure_capabilities()
        report(s, "mbp", pool="default", host=HOST_C, accept_any=False, names=["simcheck", "gated"])
        v = verdict_of(s, "mbp", "gated")
        assert (v["state"], v["code"]) == ("unknown", "check_needed"), v
        # 처음: 30초 고리 한 번이 W 를 지정한 점검 잡을 하나 건다
        made = s.app.sweep_checks()
        assert len(made) == 1, made
        assert s.store.get_job(made[0]).target_worker == "mbp"
        assert s.claimed("mbp") == made[0]
        assert s.finish("mbp", made[0], "succeeded", exit_code=0)[0] == 200
        v = verdict_of(s, "mbp", "gated")
        assert (v["state"], v["code"]) == ("eligible", "ok"), v
        # 통과 뒤
        status, body = s.post_job("gated")
        assert status == 201, body
        assert "mbp" in body["placement"]["eligible_now"], body["placement"]
        jid = int(body["job_id"])
        from test_server_m5n import TAR

        status, resp = s.req("PUT", f"/jobs/{jid}/tree", token="alice", body=TAR)
        assert status == 200, resp
        row = row_of(s, jid)
        assert row["reason"] != "no_capable_machine", row
        assert (row["expected_lane"] or {}).get("worker") == "mbp", row["expected_lane"]
        status, health = s.req("GET", "/api/health")
        assert status == 200
        assert "gated" not in health["capacity"]["unreachable"], health["capacity"]
        status, got = s.claim("mbp")
        assert status == 200 and got["job"]["id"] == jid, (status, got)
    finally:
        s.close()


# ─────────────────────────────────────────────────────────────────────────────
# 8. 끌 때 기다리는 시운전을 닫는다(PK140)
# ─────────────────────────────────────────────────────────────────────────────


def test_pk140_switching_off_closes_a_queued_trial_and_lets_a_running_one_finish(srv):
    assert switch(srv, True)[0] == 200
    bases(srv, 8, preset="auto")
    report(srv, "build-02", pool="mac2", host=HOST_B)
    report(srv, "mac2-worker", pool="mac2", host=HOST_C)
    for w in ("build-02", "mac2-worker"):
        put_cpu(srv, w)
        ask(srv, w)
    made = srv.app.create_trials()
    assert len(made) == 2, made
    by_worker = {srv.store.get_job(j).target_worker: j for j in made}
    queued_trial, running_trial = by_worker["build-02"], by_worker["mac2-worker"]
    status, body = srv.claim("mac2-worker")  # T2 는 돈다. T 는 C 가 아직 묻지 않았다
    assert status == 200 and body["job"]["id"] == running_trial
    assert switch(srv, False)[0] == 200
    closed = srv.store.get_job(queued_trial)
    assert closed.state == "cancelled" and closed.cancelled_by == tr.TRIAL_REQUESTER
    assert closed.summary_code == "cancelled_before_start"
    assert srv.claim("build-02")[0] == 204
    assert srv.finish("mac2-worker", running_trial, "succeeded", exit_code=0)[0] == 200
    srv.app.settle_trials()
    assert srv.store.get_job(running_trial).state == "succeeded"
    assert len(key_state(srv, "mac2-worker", "auto").equal) == 1
    kept = srv.store.trial_state_rows().get(tr.state_key("build-02", "auto"))
    state = tr.TrialState.from_json(kept) if kept else None
    assert state is None or state.equal == ()  # T 때문에 C 의 셈이 바뀌지 않는다


# ─────────────────────────────────────────────────────────────────────────────
# 9. 새 설치의 첫 저장소(PK135 · PK136)
# ─────────────────────────────────────────────────────────────────────────────


def test_pk135_a_new_install_starts_its_first_repo_on_and_never_turns_it_on_again(tmp_path):
    fresh = Store(tmp_path / "scratch" / "rcm.sqlite3")
    try:
        seed = json.loads(
            fresh._conn()
            .execute("SELECT value FROM server_state WHERE key='repo_share_seed'")
            .fetchone()["value"]
        )
        assert seed["state"] == "fresh" and seed["repo"] is None and seed["v"] == 1
    finally:
        fresh.close()
    s = M5nServer(tmp_path, presets=presets_toml(tmp_path), tokens=None, workers=True)
    try:
        on = state_doc(s, "repo_share:app")
        assert on is not None and on["on"] is True and on["by"] == "rcm:install"
        assert state_doc(s, "repo_share:other") is None
        done = state_doc(s, "repo_share_seed")
        assert done is not None and (done["state"], done["repo"]) == ("done", "app")
        assert [r for r in routing_repos(s)] == [
            {"name": "app", "share": True, "auto": ["auto", "needslinux"]},
            {"name": "other", "share": False, "auto": ["otherauto"]},
        ]
        assert "by" not in json.dumps(routing_repos(s))
        assert switch(s, False)[0] == 200
        # 다시 띄워도(시작에서 부르는 그 함수) 켜지 않는다
        assert s.store.seed_repo_share(["app", "other"], now_of(s)) is None
        assert [r["share"] for r in routing_repos(s)] == [False, False]
        assert state_doc(s, "repo_share_seed")["state"] == "done"
    finally:
        s.close()


def test_pk135_every_repo_is_not_turned_on_only_the_first(tmp_path):
    store = Store(tmp_path / "x" / "rcm.sqlite3")
    try:
        store.seed_repo_share(["first", "second", "third"], _now())
        assert store.repo_share_map() == {"first": True}
    finally:
        store.close()


def _now():
    from datetime import UTC, datetime

    return datetime(2026, 12, 5, tzinfo=UTC)


def _old_db(tmp_path, jobs: bool) -> tuple[Store, M5nServer | None]:
    """PR7 앞의 빌드가 만든 DB 를 흉내 낸다 — 새 DB 를 만든 뒤 씨앗 행을 지운다."""
    store = Store(tmp_path / "old" / "rcm.sqlite3")
    store._conn().execute("DELETE FROM server_state WHERE key='repo_share_seed'")
    return store, None


@pytest.mark.parametrize("case", ["with-jobs", "pruned-jobs"])
def test_pk136_an_upgraded_install_turns_nothing_on_whatever_the_jobs_table_holds(tmp_path, case):
    store, _ = _old_db(tmp_path, jobs=case == "with-jobs")
    try:
        assert store.seed_repo_share(["app"], _now()) is None
        assert store.repo_share_map() == {}
        doc = json.loads(
            store._conn()
            .execute("SELECT value FROM server_state WHERE key='repo_share_seed'")
            .fetchone()["value"]
        )
        assert doc["state"] == "upgrade"
        # 저장소를 하나 더해도 켜지 않는다
        assert store.seed_repo_share(["app", "second"], _now()) is None
        assert store.repo_share_map() == {}
    finally:
        store.close()


def test_pk136_a_new_install_that_started_without_repos_turns_its_first_repo_on_later(tmp_path):
    store = Store(tmp_path / "late" / "rcm.sqlite3")
    try:
        assert store.seed_repo_share([], _now()) is None  # 저장소 없이 시작했다
        assert store.repo_share_map() == {}
        row = store._conn().execute("SELECT value FROM server_state WHERE key='repo_share_seed'")
        assert json.loads(row.fetchone()["value"])["state"] == "fresh"
        store.seed_repo_share(["app"], _now())  # `rcm reload` 가 첫 저장소를 더했다
        assert store.repo_share_map() == {"app": True}
        row = store._conn().execute("SELECT value FROM server_state WHERE key='repo_share_seed'")
        done = json.loads(row.fetchone()["value"])
        assert (done["state"], done["repo"]) == ("done", "app")
    finally:
        store.close()


def test_pk136_a_reload_that_succeeds_calls_the_seed(tmp_path):
    s = M5nServer(tmp_path, presets=presets_toml(tmp_path), tokens=None)
    try:
        assert state_doc(s, "repo_share:app") is None
        status, body = s.req("POST", "/reload", token="admin", json_body={})
        assert status == 200, body
        on = state_doc(s, "repo_share:app")
        assert on is not None and on["by"] == "rcm:install"
    finally:
        s.close()


# ── rcm machines --repo-share (뒷길, 웹 스위치와 같은 라우트) ──────────────────────


def test_pk120_the_cli_back_door_posts_the_same_route_as_the_web_switch(fake, capsys):
    """# PK120 — 뒷길은 웹 스위치와 같은 라우트에 `{"on": true}` 를 건다."""
    fake.route("POST", "/repos/app/share", {"repo": "app", "share": True})
    code, out, err = cli_run(capsys, ["machines", "--repo-share", "app=on"])
    assert code == 0, err
    sent = fake.calls("POST", "/repos/app/share")
    assert len(sent) == 1 and sent[0].body == {"on": True}, sent
    assert "app" in out and "on" in out
    fake.route("POST", "/repos/app/share", {"repo": "app", "share": False})
    code, out, err = cli_run(capsys, ["machines", "--repo-share", "app=off"])
    assert code == 0, err
    assert fake.calls("POST", "/repos/app/share")[-1].body == {"on": False}


@pytest.mark.parametrize("bad", ["app", "app=maybe", "=on", "app=ON"])
def test_pk120_the_cli_back_door_refuses_a_malformed_value_without_asking_the_server(
    fake, capsys, bad
):
    code, _, err = cli_run(capsys, ["machines", "--repo-share", bad])
    assert code == 2 and "NAME=on" in err, err
    assert fake.calls("POST", "/repos/app/share") == []


def test_pk120_the_cli_back_door_says_admin_on_403_and_unknown_repo_on_404(fake, capsys):
    fake.route("POST", "/repos/app/share", {"error": "admin token required"}, status=403)
    code, _, err = cli_run(capsys, ["machines", "--repo-share", "app=on"])
    assert code == 2 and "admin" in err, err
    fake.route("POST", "/repos/nope/share", {"error": "no such repo"}, status=404)
    code, _, err = cli_run(capsys, ["machines", "--repo-share", "nope=on"])
    assert code == 2 and "unknown repo 'nope'" in err, err


def test_pk116_the_routing_doc_names_the_auto_presets_of_each_repo(srv):
    """검토 1 MED 1 — `/api/routing` 의 `repos[]` 가 저장소마다 자동 프리셋의 이름을 낸다(웹이
    그 이름만 센다). 손으로 `placement` 를 적은 프리셋과 풀을 적은 프리셋은 들어 있지 않다."""
    repos = {r["name"]: r for r in routing_repos(srv)}
    assert repos["app"]["auto"] == ["auto", "needslinux"], repos
    assert repos["other"]["auto"] == ["otherauto"], repos
    assert set(repos["app"]) == {"name", "share", "auto"}
