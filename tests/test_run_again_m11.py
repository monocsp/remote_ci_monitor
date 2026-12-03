"""M11 PR3 — 「다시 돌리기」 `POST /jobs/{id}/run-again`(명세 `docs/m11-workplan.md` §4.9).

서버는 `test_reuse_submit_m11` 과 같은 `M5nServer`(주입 시계 · TOML · in-process HTTP)다. 원본
잡은 진짜 생산자(`make_snapshot` → manifest · blob)로 올리고 원격 워커가 집어 끝낸다. 그래야
재사용 잡 #B 가 진짜 길로 생기고, 새 잡 #C 가 `running` 을 거치는지(= 다시 재사용되지 않았는지)를
잡 행의 전이로 본다. 시간은 주입 시계로만 민다.

- SH73 요청자 본인이 부르면 새 잡이 돈다 — tree 는 원래 풀, git_ref 는 같은 sha.
- SH74 거절: blob 이 없으면 `source_gone`, 재사용 잡이 아니면 `job_not_reused`, 남의 잡 403,
  토큰 없음 401.
- SH87 admin 이 부르면 요청자는 admin 토큰의 이름이고, 풀이 프리셋에서 빠졌으면
  `POST /jobs` 와 같은 400.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

import test_reuse_submit_m11 as base
from remote_ci_monitor.materialize import blob_path
from test_reuse_submit_m11 import (
    PRESETS,
    WORKER,
    events,
    git_job,
    mktree,
    passed_git,
    post_job,
    reload_with,
    reused_of,
    snap_of,
    started,
    transitions,
    tree_job,
)
from test_server_m5n import HOST_C

srv = base.srv  # 같은 서버 픽스처
gsrv = base.gsrv  # 진짜 bare 레포를 원격으로 둔 서버

LINUX_WORKER = "mac2-worker"


def linux_worker(srv: Any) -> None:
    """풀 `linux` 의 워커 하나 — `gate-pools` 프리셋의 `--pool linux` 잡이 여기서 돈다."""
    srv.reported(LINUX_WORKER, pool="linux", host_key=HOST_C)


def passed_on(srv: Any, snap: Any, preset: str, worker: str, **kw: Any) -> int:
    """#A — 올리고 `worker` 가 집어 끝낸다(`passed_job` 은 기본 풀 워커만 쓴다)."""
    jid, _ = tree_job(srv, snap, preset, **kw)
    assert srv.claimed(worker) == jid
    srv.clock.advance(5)
    assert srv.finish(worker, jid, "succeeded", exit_code=0)[0] == 200
    srv.clock.advance(5)
    return jid


def job_count(srv: Any) -> int:
    return int(srv.store._conn().execute("SELECT COUNT(*) FROM jobs").fetchone()[0])


def run_again(srv: Any, jid: int, token: str | None = "bob") -> tuple[int, Any]:
    return srv.req("POST", f"/jobs/{jid}/run-again", token=token, json_body={})


def reused_tree(srv: Any, tmp_path: Any) -> tuple[Any, int, int]:
    """`(snap, 원본 A, 재사용 잡 B)` — A 는 alice 가 풀 linux 에서 통과, B 는 bob 이 같은 것을
    같은 풀로 내 재사용됐다."""
    linux_worker(srv)
    snap = snap_of(mktree(tmp_path))
    a = passed_on(srv, snap, "gate-pools", LINUX_WORKER, pool="linux")
    b, resp = tree_job(srv, snap, "gate-pools", token="bob", label="bob@desk", pool="linux")
    assert reused_of(resp)["job_id"] == a, resp
    assert srv.store.get_job(b).summary_code == "reused_result"
    return snap, a, b


def test_sh73_the_requester_runs_a_reused_tree_job_again_in_its_original_pool(srv, tmp_path):
    snap, a, b = reused_tree(srv, tmp_path)
    before = srv.store.get_job(b)
    status, resp = run_again(srv, b, "bob")
    assert status == 200, resp
    c = resp["job_id"]
    assert c not in (a, b) and resp["state"] == "queued" and resp["url"].endswith(f"/#/jobs/{c}")
    # 재사용으로 답하지 않고 진짜로 돈다: 풀 linux 의 워커가 집어 `running` 을 거친다
    assert srv.claimed(LINUX_WORKER) == c
    assert started(srv, c)
    job = srv.store.get_job(c)
    assert job.pool == "linux" and job.requester.name == "bob-desk"
    assert job.source.tree_hash == snap.tree_hash
    assert len(events(srv, c, "source_verified")) == 1  # 올린 내용이 해시의 내용임을 서버가 봤다
    assert events(srv, c, "reuse_eligible") == []  # `reuse: false` 라 자격 사건이 없다
    srv.clock.advance(3)
    assert srv.finish(LINUX_WORKER, c, "succeeded", exit_code=0)[0] == 200
    done = srv.store.get_job(c)
    assert done.state == "succeeded" and done.summary_code != "reused_result"
    doc = srv.req("GET", f"/jobs/{c}", token="bob")[1]
    assert doc["reused_from"] is None
    # 원본 재사용 잡은 바뀌지 않는다
    after = srv.store.get_job(b)
    assert (after.state, after.summary_code, after.summary_args, after.finished_at) == (
        before.state,
        before.summary_code,
        before.summary_args,
        before.finished_at,
    )
    assert transitions(srv, b) == ["uploading", "succeeded"]


def test_sh73_a_reused_git_ref_job_runs_again_on_the_same_commit_not_the_moved_ref(gsrv):
    a = passed_git(gsrv, "deploy-on", "main")
    sha = gsrv.remote.main
    status, resp = git_job(gsrv, "deploy-on", "main", token="bob")
    assert status == 201 and reused_of(resp)["job_id"] == a, resp
    d = resp["job_id"]
    assert gsrv.store.get_job(d).source.sha == sha
    # ref 가 움직였다 — 다시 돌리는 것은 그 커밋이지 ref 의 새 끝이 아니다
    moved = gsrv.remote.push_commit("later.txt", "later\n", "later")
    assert moved != sha
    status, resp = run_again(gsrv, d, "bob")
    assert status == 200, resp
    e = resp["job_id"]
    assert gsrv.claimed(WORKER) == e and started(gsrv, e)
    job = gsrv.store.get_job(e)
    assert job.source.sha == sha and job.source.ref == "main", job.source
    assert len(events(gsrv, e, "source_verified")) == 1
    assert gsrv.store.get_job(d).summary_code == "reused_result"


def test_sh74_a_blob_that_left_the_server_refuses_without_making_a_job(srv, tmp_path):
    snap, _a, b = reused_tree(srv, tmp_path)
    manifest = json.loads((srv.app.job_dir(b) / "manifest.json").read_text())
    prefix = manifest["blob_prefix"]
    victim = manifest["files"][0]["sha256"]
    blob_path(srv.app.blobs_dir(), prefix + victim).unlink()
    jobs = job_count(srv)
    status, err = run_again(srv, b, "bob")
    assert status == 409 and err["code"] == "source_gone", err
    assert job_count(srv) == jobs  # 잡을 만들기 전에 거절했다 — 큐에 쓸모없는 잡이 남지 않는다


def test_sh74_a_job_that_was_not_reused_answers_job_not_reused(srv, tmp_path):
    snap = snap_of(mktree(tmp_path))
    a = base.passed_job(srv, snap)
    jobs = job_count(srv)
    status, err = run_again(srv, a, "alice")
    assert status == 409 and err["code"] == "job_not_reused", err
    assert job_count(srv) == jobs
    assert run_again(srv, 99999, "alice")[0] == 404


def test_sh74_a_token_that_is_neither_the_requester_nor_admin_is_403(srv, tmp_path):
    _snap, _a, b = reused_tree(srv, tmp_path)
    jobs = job_count(srv)
    status, err = run_again(srv, b, "alice")  # alice 는 원본의 요청자일 뿐 #B 의 요청자가 아니다
    assert status == 403, err
    assert job_count(srv) == jobs


def test_sh74_no_token_is_401_and_makes_no_job(srv, tmp_path):
    _snap, _a, b = reused_tree(srv, tmp_path)
    jobs = job_count(srv)
    status, _ = run_again(srv, b, None)
    assert status == 401
    assert job_count(srv) == jobs


def test_sh87_an_admin_token_runs_it_again_in_its_own_name_and_the_original_pool(srv, tmp_path):
    _snap, _a, b = reused_tree(srv, tmp_path)
    status, resp = run_again(srv, b, "admin")
    assert status == 200, resp
    c = resp["job_id"]
    job = srv.store.get_job(c)
    assert job.pool == "linux" and job.requester.name == "macmini-admin"
    assert srv.claimed(LINUX_WORKER) == c and started(srv, c)


def test_sh87_a_pool_that_left_the_preset_is_the_same_400_as_post_jobs(srv, tmp_path):
    snap, _a, b = reused_tree(srv, tmp_path)
    head = 'name = "gate-pools"\npools = ["linux"]\n'
    assert head in PRESETS
    reload_with(srv, PRESETS.replace(head, 'name = "gate-pools"\n', 1))
    jobs = job_count(srv)
    status, err = run_again(srv, b, "bob")
    assert status == 400, err
    # 같은 본문의 `POST /jobs` 가 내는 답과 같다
    s2, e2 = post_job(srv, snap, "gate-pools", token="bob", pool="linux")
    assert (s2, e2["error"]) == (400, err["error"])
    assert job_count(srv) == jobs


@pytest.mark.parametrize("token", ["bob", "admin"])
def test_a_second_press_after_the_first_joins_the_running_job(srv, tmp_path, token):
    """합류는 지금 규칙 그대로다 — 같은 키의 활성 실제 실행이 있으면 그 잡에 붙는다."""
    _snap, _a, b = reused_tree(srv, tmp_path)
    first = run_again(srv, b, token)[1]
    second = run_again(srv, b, token)[1]
    assert second["job_id"] == first["job_id"] and second["joined"] is True


def test_sh87_an_admin_press_checks_the_blobs_under_the_originals_prefix(tmp_path):
    """token 범위 서버의 blob 은 올린 토큰의 접두어 아래에 있다. admin 이 누르면 admin 의
    접두어가 아니라 #B 의 manifest 에 적힌 접두어로 확인해야 한다 — 아니면 blob 이 멀쩡한데
    `source_gone` 이 된다."""
    from test_server_m5n import M5nServer

    s = M5nServer(tmp_path, presets=PRESETS, extra='snapshot_cache_scope = "token"')
    try:
        s.reported(WORKER, pool="default", host_key=HOST_C)
        snap = snap_of(mktree(tmp_path))
        a = base.passed_job(s, snap)  # alice 의 통과
        b, resp = tree_job(s, snap)  # 같은 토큰이 다시 낸다 — token 범위에서도 재사용된다
        assert reused_of(resp)["job_id"] == a, resp
        prefix = json.loads((s.app.job_dir(b) / "manifest.json").read_text())["blob_prefix"]
        assert prefix == "alice-laptop/"
        status, got = run_again(s, b, "admin")
        assert status == 200, got
        assert s.claimed(WORKER) == got["job_id"] and started(s, got["job_id"])
    finally:
        s.close()
