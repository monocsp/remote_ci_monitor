"""M11 PR1 — 통과한 일의 재사용: 제출 · 판정 · 설정 · 보이는 것(서버 통합).

명세 `docs/m11-workplan.md` §4.1~§4.5 · §7.1(PR1 행). 서버는 `test_server_m5n.M5nServer` 다 —
in-process HTTP · 주입 시계 · 설정은 TOML 파일(reload 가능) · 원격 워커는 HTTP 로 흉내 낸다.

- 원본 잡 #A 는 진짜 생산자(`client.make_snapshot` → manifest · blob)로 올리고, 원격 워커 `mbp`
  (기본 풀)가 claim · finish 한다. 그래야 `definition` · `source_verified` 사건과 지문이 진짜 길로
  남는다.
- 시간은 주입 시계(`srv.clock.advance`)로만 민다. 벽시계 sleep 은 없다.
"""

from __future__ import annotations

import json
import os
from datetime import timedelta
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor.client import Client, make_snapshot
from test_server_m5n import HOST_C, PROBES, M5nServer
from test_server_m5n import PRESETS as M5N_PRESETS

FAST_PRESETS = """
[[presets]]
name = "gate"
argv = ["sh", "-c", "echo gate"]
[[presets.inputs]]
name = "scope"
type = "choice"
choices = ["full", "fast"]
default = "full"

[[presets]]
name = "gate-off"
reuse = false
argv = ["sh", "-c", "echo gate"]

[[presets]]
name = "gate-pools"
pools = ["linux"]
argv = ["sh", "-c", "echo gate"]

[[presets]]
name = "qa-devices"
concurrency_group = "devices"
argv = ["sh", "-c", "echo qa"]

[[presets]]
name = "qa-global"
concurrency_group = "devices"
concurrency_scope = "global"
argv = ["sh", "-c", "echo qa"]

[[presets]]
name = "qa-host"
concurrency_group = "cpu"
concurrency_scope = "host"
argv = ["sh", "-c", "echo qa"]

[[presets]]
name = "qa-on"
concurrency_group = "devices"
reuse = true
argv = ["sh", "-c", "echo qa"]

[[presets]]
name = "store-gate"
concurrency_group = "store"
concurrency_scope = "host"
argv = ["sh", "-c", "echo store"]

[[presets]]
name = "gate-art"
artifacts = ["out/*"]
artifacts_on = "failure"
argv = ["sh", "-c", "echo art"]

[[presets]]
name = "deploy"
source_modes = ["git_ref"]
repo = "app"
concurrency_group = "deploy"
argv = ["sh", "-c", "echo deploy"]

[[presets]]
name = "deploy-bare"
source_modes = ["git_ref"]
repo = "app"
argv = ["sh", "-c", "echo deploy"]

[[presets]]
name = "deploy-on"
source_modes = ["git_ref"]
repo = "app"
concurrency_group = "deploy"
reuse = true
argv = ["sh", "-c", "echo deploy"]

[[presets]]
name = "supp"
supersede = "all"
argv = ["sh", "-c", "echo supp"]
"""

#: M5n 의 프리셋 여섯(워커 보고의 사실 표가 이 이름들을 안다) 뒤에 우리 것을 붙인다
PRESETS = M5N_PRESETS + FAST_PRESETS
WORKER = "mbp"


@pytest.fixture
def srv(tmp_path):
    s = M5nServer(tmp_path, presets=PRESETS)
    s.reported(WORKER, pool="default", host_key=HOST_C)
    yield s
    s.close()


# ── 올리는 쪽(진짜 생산자) ────────────────────────────────────────────────────


def mktree(tmp_path: Path, name: str = "t", body: str = "alpha\n") -> Path:
    root = tmp_path / name
    root.mkdir(exist_ok=True)
    (root / "a.txt").write_text(body)
    run = root / "run.sh"
    run.write_text("#!/bin/sh\necho hi\n")
    run.chmod(0o755)
    os.symlink("a.txt", root / "link") if not (root / "link").is_symlink() else None
    return root


def snap_of(root: Path) -> Any:
    snap = make_snapshot(root)
    snap.tar_path.unlink()  # 이 시험들은 manifest 길만 쓴다
    return snap


def client_of(srv: M5nServer, token: str = "alice") -> Client:
    return Client(f"http://127.0.0.1:{srv.port}", srv.tokens[token])


def job_body(
    snap: Any,
    preset: str = "gate",
    *,
    token: str = "alice",
    label: str | None = None,
    inputs: dict[str, Any] | None = None,
    claimed: str | None = None,
    branch: str | None = "feat/x",
    **extra: Any,
) -> dict[str, Any]:
    return {
        "preset": preset,
        "inputs": inputs or {},
        "source": {
            "mode": "tree",
            "repo": "org/app",
            "branch": branch,
            "base_sha": "abc123f",
            "dirty": True,
            "tree_hash": claimed or snap.tree_hash,
            "bytes": snap.bytes,
        },
        "requester_label": label or f"{token}@laptop",
        **extra,
    }


def post_job(
    srv: M5nServer, snap: Any, preset: str = "gate", *, token: str = "alice", **kw: Any
) -> tuple[int, Any]:
    body = job_body(snap, preset, token=token, **kw)
    return srv.req("POST", "/jobs", token=token, json_body=body)


def send_manifest(srv: M5nServer, jid: int, snap: Any, token: str = "alice") -> tuple[int, Any]:
    return srv.req("POST", f"/jobs/{jid}/tree/manifest", token=token, json_body=snap.manifest())


def send_blobs(srv: M5nServer, jid: int, snap: Any, missing: list[str], token: str = "alice"):
    return client_of(srv, token).upload_blobs(jid, snap, missing)


def tree_job(
    srv: M5nServer, snap: Any, preset: str = "gate", *, token: str = "alice", **kw: Any
) -> tuple[int, dict[str, Any]]:
    """제출 → manifest → (빠진 blob) — 클라이언트가 하는 그대로. `(잡 번호, 마지막 응답)`."""
    status, resp = post_job(srv, snap, preset, token=token, **kw)
    assert status in (200, 201), resp
    jid = int(resp["job_id"])
    if resp.get("joined") or resp.get("state") not in ("uploading",):
        return jid, resp
    status, up = send_manifest(srv, jid, snap, token)
    assert status == 200, up
    if up["missing"]:
        up = send_blobs(srv, jid, snap, up["missing"], token)
    return jid, up


def passed_job(
    srv: M5nServer, snap: Any, preset: str = "gate", *, seconds: int = 5, **kw: Any
) -> int:
    """#A — 올리고, 원격 워커가 집어 `seconds` 동안 돌아 `succeeded` 로 끝낸다."""
    jid, _ = tree_job(srv, snap, preset, **kw)
    assert srv.claimed(WORKER) == jid
    srv.clock.advance(seconds)
    assert srv.finish(WORKER, jid, "succeeded", exit_code=0)[0] == 200
    srv.clock.advance(5)
    return jid


def reused_of(resp: Any) -> dict[str, Any] | None:
    return resp.get("reused_from") if isinstance(resp, dict) else None


def transitions(srv: M5nServer, jid: int) -> list[str]:
    return [t.state for t in srv.store.get_job(jid).transitions]


def events(srv: M5nServer, jid: int, kind: str) -> list[dict[str, Any]]:
    rows = (
        srv.store._conn()
        .execute("SELECT payload FROM events WHERE job_id=? AND kind=? ORDER BY id", (jid, kind))
        .fetchall()
    )
    return [json.loads(r[0]) for r in rows]


def started(srv: M5nServer, jid: int) -> bool:
    """그 잡이 `running` 을 거쳤나."""
    return "running" in transitions(srv, jid)


def reload(srv: M5nServer, head: str) -> dict[str, Any]:
    """설정 파일을 다시 쓰고 `POST /reload`(admin)."""
    srv.write(head)
    status, body = srv.req("POST", "/reload", token="admin", json_body={})
    assert status == 200, body
    return body


# ── 1. 기본 켜짐 ──────────────────────────────────────────────────────────────


def test_sh1_a_preset_without_any_reuse_setting_answers_from_a_passed_job(srv, tmp_path):
    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap)
    jid, resp = tree_job(srv, snap, token="bob", label="bob@desk")
    assert jid != a
    assert resp["state"] == "succeeded" and resp["missing"] == []
    assert reused_of(resp)["job_id"] == a
    job = srv.store.get_job(jid)
    assert job.state == "succeeded" and job.exit_code == 0
    assert transitions(srv, jid) == ["uploading", "succeeded"]
    assert job.worker_name is None and job.started_at is None
    assert not started(srv, jid)


def runs(srv: M5nServer, jid: int) -> bool:
    """그 잡이 큐에 서서 워커가 집으면 `running` 을 거친다."""
    return srv.claimed(WORKER) == jid and started(srv, jid)


def other_tree(tmp_path: Path, name: str = "o") -> Any:
    """A 의 blob 만으로 짠 다른 트리 — `missing` 이 비지만 `tree_hash` 는 다르다."""
    root = tmp_path / name
    root.mkdir()
    same = "#!/bin/sh\necho hi\n"
    (root / "a.txt").write_text(same)
    (root / "run.sh").write_text(same)
    (root / "run.sh").chmod(0o755)
    return snap_of(root)


def test_sh2_a_claimed_hash_that_the_manifest_does_not_prove_never_reuses(srv, tmp_path):
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap)
    other = other_tree(tmp_path)
    status, resp = post_job(srv, other, token="bob", claimed=snap.tree_hash)
    assert status == 201, resp
    jid = resp["job_id"]
    status, up = send_manifest(srv, jid, other, "bob")
    assert status == 200 and up["missing"] == [], up
    assert up["state"] == "queued" and reused_of(up) is None
    assert srv.store.get_job(jid).state == "queued"
    assert events(srv, jid, "source_verified") == []


def test_sh4_an_input_that_differs_runs_the_job(srv, tmp_path):
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap)
    jid, up = tree_job(srv, snap, inputs={"scope": "fast"})
    assert up["state"] == "queued" and reused_of(up) is None
    assert runs(srv, jid)


@pytest.mark.parametrize(
    ("what", "line"),
    [
        ("argv", None),
        ("env", 'env = { K = "v" }\n'),
        ("env_passthrough", 'env_passthrough = ["HOME"]\n'),
        ("requires", 'requires = ["sh"]\n'),
        ("timeout_seconds", "timeout_seconds = 999\n"),
        ("repo", 'source_modes = ["tree", "git_ref"]\nrepo = "app"\n'),
        ("description", 'description = "now with a text"\n'),
    ],
)
def test_sh5_a_reload_that_changes_what_runs_runs_the_job_again(srv, tmp_path, what, line):
    head = 'name = "gate"\nargv = ["sh", "-c", "echo gate"]\n'
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap)
    if what == "argv":
        new = 'name = "gate"\nargv = ["sh", "-c", "echo gate2"]\n'
    else:
        new = head + line
    assert head in PRESETS
    reload_with(srv, PRESETS.replace(head, new, 1))
    jid, up = tree_job(srv, snap)
    if what == "description":
        assert reused_of(up) is not None  # 말만 바뀌었다
    else:
        assert up["state"] == "queued" and reused_of(up) is None
        assert runs(srv, jid)


def refresh_report(srv: M5nServer) -> None:
    """워커가 지금 세대로 같은 지문을 다시 보고한다(주기 보고를 흉내 낸다)."""
    gen = srv.heartbeat(WORKER)[1]["generation"]
    assert srv.report(WORKER, gen, host_key=HOST_C)[0] == 200


def reload_with(srv: M5nServer, presets: str, probes: str = PROBES) -> dict[str, Any]:
    """설정을 다시 쓰고 `POST /reload`, 워커는 새 세대로 다시 보고한다(같은 지문)."""
    srv.write(probes + presets)
    status, body = srv.req("POST", "/reload", token="admin", json_body={})
    assert status == 200, body
    gen = srv.heartbeat(WORKER)[1]["generation"]
    assert srv.report(WORKER, gen, host_key=HOST_C)[0] == 200
    return body


@pytest.mark.parametrize("case", ["fingerprint", "no_report", "null_fingerprint"])
def test_sh6_an_environment_that_cannot_be_matched_runs_the_job(srv, tmp_path, case):
    from test_server_m5n import ok_probe

    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap)
    gen = srv.heartbeat(WORKER)[1]["generation"]
    if case == "fingerprint":
        assert srv.report(WORKER, gen, host_key=HOST_C, probes={"xc": ok_probe("Xc 2")})[0] == 200
    elif case == "no_report":
        srv.app.forget_report(WORKER)
    else:
        srv.store._conn().execute("UPDATE jobs SET fingerprint_hash=NULL WHERE id=?", (a,))
    jid, up = tree_job(srv, snap)
    assert up["state"] == "queued" and reused_of(up) is None
    assert runs(srv, jid)


def run_as(srv: M5nServer, snap: Any, state: str, **kw: Any) -> int:
    """`state` 로 끝난 잡 하나 — `--no-reuse` 로 내서 큐에 세우고 저장소로 닫는다."""
    jid, _ = tree_job(srv, snap, reuse=False, **kw)
    assert srv.store.finish(jid, state, now=srv.clock(), exit_code=1 if state == "failed" else None)
    srv.clock.advance(5)
    return jid


@pytest.mark.parametrize(
    "state", ["failed", "timed_out", "exhausted", "cancelled", "lost", "expired"]
)
def test_sh7_a_key_without_a_pass_runs_and_answers_with_its_own_result(srv, tmp_path, state):
    snap = snap_of(mktree(tmp_path))
    run_as(srv, snap, state)
    jid, up = tree_job(srv, snap)
    assert up["state"] == "queued" and reused_of(up) is None
    assert runs(srv, jid)
    assert srv.finish(WORKER, jid, "succeeded", exit_code=0)[0] == 200
    got = srv.store.get_job(jid)
    assert got.state == "succeeded" and got.exit_code == 0 and got.summary_code != "reused_result"


def test_sh8_a_newer_cancelled_or_lost_job_does_not_hide_the_pass(srv, tmp_path):
    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap)
    run_as(srv, snap, "cancelled")
    run_as(srv, snap, "lost")
    _, up = tree_job(srv, snap)
    assert reused_of(up)["job_id"] == a


def test_sh9_a_newer_failure_of_a_no_reuse_run_stops_the_reuse(srv, tmp_path):
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap)
    run_as(srv, snap, "failed")
    jid, up = tree_job(srv, snap)
    assert up["state"] == "queued" and reused_of(up) is None
    assert runs(srv, jid)


# ── SH10 · SH11 설정: 안전상 빼기는 오류가 아니라 규칙이다 ─────────────────────────

BASE_P = (
    'name = "p"\nsource_modes = ["tree", "git_ref"]\nrepo = "app"\nargv = ["sh", "-c", "echo p"]\n'
)
P_CASES: dict[str, tuple[str, str]] = {
    # 이름: (p 에 더할 줄, 설정 끝에 붙일 표) — 첫 제출 때는 평범했다가 reload 로 빼는 것만 켠다
    "irreversible": ("irreversible = true\n", ""),
    "local_only": ("local_only = true\n", ""),
    "keep": ('artifacts = ["out/*"]\nartifacts_on = "failure"\nkeep = true\n', ""),
    "artifacts_always": ('artifacts = ["out/*"]\n', ""),
    "check_preset_target": (
        "",
        '\n[[presets]]\nname = "needs-p"\nchecks = ["p"]\nargv = ["sh", "-c", "echo n"]\n',
    ),
    "release_preset": ("", '\n[repos.app.release.presets]\ngate = "p"\n'),
}


@pytest.mark.parametrize("case", sorted(P_CASES))
def test_sh10_a_reload_that_turns_a_safety_mark_on_stops_reusing_without_failing(
    srv, tmp_path, case
):
    snap = snap_of(mktree(tmp_path))
    plain = PRESETS + "\n[[presets]]\n" + BASE_P
    reload_with(srv, plain)
    passed_job(srv, snap, "p")
    add, tail = P_CASES[case]
    lines: list[str] = []
    srv.app.log = lines.append
    reload_with(srv, PRESETS + "\n[[presets]]\n" + BASE_P + add + tail)
    assert [ln for ln in lines if "reuse" in ln] == []  # `reuse = true` 를 안 적었으면 경고가 없다
    jid, up = tree_job(srv, snap, "p")
    assert up["state"] == "queued" and reused_of(up) is None
    if case != "local_only":
        assert runs(srv, jid)


def test_sh10_only_a_preset_that_wrote_reuse_true_gets_the_warning_line(srv, tmp_path):
    lines: list[str] = []
    srv.app.log = lines.append
    reload_with(
        srv,
        PRESETS
        + "\n[[presets]]\n"
        + BASE_P
        + "irreversible = true\nreuse = true\n"
        + '\n[[presets]]\nname = "q"\nirreversible = true\nargv = ["sh", "-c", "echo q"]\n',
    )
    warned = [ln for ln in lines if "reuse = true has no effect" in ln]
    assert warned == ["preset 'p': reuse = true has no effect (irreversible)"]


def test_sh10_the_frozen_mark_of_the_candidate_is_zero_and_only_the_exclusion_blocks(srv, tmp_path):
    """(나) 표식 없는 `host` 그룹 프리셋의 #A 뒤 reload 로 `irreversible = true` 를 더한다."""
    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap, "qa-host")
    assert srv.store.get_job(a).irreversible is False  # claim 때 얼린 0
    lines: list[str] = []
    srv.app.log = lines.append
    head = 'name = "qa-host"\n'
    reload_with(srv, PRESETS.replace(head, head + "irreversible = true\n", 1))
    assert [ln for ln in lines if "reuse" in ln] == []
    jid, up = tree_job(srv, snap, "qa-host")
    assert up["state"] == "queued" and reused_of(up) is None
    assert runs(srv, jid)


def test_sh11_reuse_false_runs_the_job_again_with_no_warning(srv, tmp_path):
    from remote_ci_monitor.config import reuse_warnings

    assert reuse_warnings(srv.cfg) == []
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap, "gate-off")
    jid, up = tree_job(srv, snap, "gate-off")
    assert up["state"] == "queued" and reused_of(up) is None
    assert runs(srv, jid)


# ── SH14 · SH15 · SH19 · SH20 · SH21 · SH22 ──────────────────────────────────


def test_sh14_the_age_runs_from_the_original_finish_and_a_reused_job_is_no_candidate(srv, tmp_path):
    day = 86400
    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap)
    srv.clock.advance(6 * day)
    refresh_report(srv)  # 워커는 쉬는 동안에도 한도 안에 다시 보고한다 — 낡은 보고는 지문이 아니다
    b, up = tree_job(srv, snap, token="bob")
    assert reused_of(up)["job_id"] == a
    srv.clock.advance(day - 20)  # #A 뒤 7일에서 조금 모자란다 — #B 는 후보가 아니다, #A 만 본다
    refresh_report(srv)
    c, up = tree_job(srv, snap)
    assert reused_of(up)["job_id"] == a  # (나) #B 를 가리키지 않는다
    srv.clock.advance(day)  # #A 뒤 8일
    refresh_report(srv)
    d, up = tree_job(srv, snap)
    assert up["state"] == "queued" and reused_of(up) is None


def test_sh15_a_database_without_definition_events_runs_and_keeps_its_versions(srv, tmp_path):
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap)
    srv.store._conn().execute("DELETE FROM events WHERE kind='definition'")
    jid, up = tree_job(srv, snap)
    assert up["state"] == "queued" and reused_of(up) is None
    assert srv.store._conn().execute("PRAGMA user_version").fetchone()[0] == 28  # M19
    assert srv.status()["schema_version"] == 1


def test_sh19_a_client_that_ignores_the_new_keys_finishes_without_an_upload_error(srv, tmp_path):
    from remote_ci_monitor.client import upload_cached

    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap)
    status, resp = post_job(srv, snap, token="bob")  # 본문에 `reuse` 가 없다
    assert status == 201, resp
    jid = resp["job_id"]
    up = upload_cached(client_of(srv, "bob"), jid, snap)  # 오늘의 클라이언트: 새 키를 읽지 않는다
    assert up["state"] == "succeeded"
    got = srv.store.get_job(jid)
    assert got.state == "succeeded" and got.exit_code == 0
    assert reused_of(up)["job_id"] == a


def test_sh20_a_keep_request_runs_the_job_again(srv, tmp_path):
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap, "gate-art")
    jid, up = tree_job(srv, snap, "gate-art", keep=True)
    assert up["state"] == "queued" and reused_of(up) is None
    assert runs(srv, jid)


def test_sh21_without_a_pass_the_second_session_joins_with_one_the_nobody_runs(srv, tmp_path):
    first = snap_of(mktree(tmp_path, "one", body="one\n"))
    _, r1 = post_job(srv, first, token="alice")
    _, r2 = post_job(srv, first, token="bob")
    assert r2["joined"] is True and r2["job_id"] == r1["job_id"]  # 오늘 그대로
    second = snap_of(mktree(tmp_path, "two", body="two\n"))
    a = passed_job(srv, second)
    _, b1 = post_job(srv, second, token="alice")
    _, b2 = post_job(srv, second, token="bob")
    assert b2["joined"] is True and b2["job_id"] == b1["job_id"]
    status, up = send_manifest(srv, b1["job_id"], second, "alice")
    assert status == 200 and reused_of(up)["job_id"] == a
    # 둘 다 같은 잡 하나를 가리키고 그 잡은 돌지 않고 0 으로 끝났다
    doc = srv.req("GET", f"/jobs/{b1['job_id']}", token="alice")[1]
    assert doc["state"] == "succeeded" and doc["exit_code"] == 0
    assert not started(srv, b1["job_id"])


def test_sh21_two_real_threads_with_a_pass_start_no_job(srv, tmp_path):
    """같은 키를 두 스레드가 동시에 낸다 — 합류하든 각자 재사용되든 `running` 을 거친 잡이 없고 둘
    끝난 잡으로 답을 받는다."""
    import threading

    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap)
    barrier = threading.Barrier(2)
    got: dict[str, Any] = {}

    def submit(who: str) -> None:
        barrier.wait(timeout=10)
        got[who] = tree_job(srv, snap, token=who)

    threads = [threading.Thread(target=submit, args=(w,)) for w in ("alice", "bob")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert set(got) == {"alice", "bob"}
    for who, (jid, resp) in got.items():
        doc = srv.req("GET", f"/jobs/{jid}", token=who)[1]
        assert doc["state"] == "succeeded" and doc["exit_code"] == 0, (who, resp)
        assert not started(srv, jid)
        assert jid != a


def test_sh22_fifty_reused_jobs_do_not_move_the_estimate(srv, tmp_path):
    snap = snap_of(mktree(tmp_path))
    # 표본이 되려면 `min_job_seconds`(30) 이상 돌아야 하고 중앙값은 표본 둘부터다
    a = passed_job(srv, snap, seconds=40)
    a2 = passed_job(srv, snap, seconds=40, reuse=False)
    key = srv.store.get_job(a).key
    since = srv.clock() - timedelta(days=30)
    before = len(srv.store.list_sample_rows(since))
    assert before == 2
    # 같은 키로 대기 중인 잡의 추정(`/api/status`)을 재사용 전후로 견준다
    waiting, _ = tree_job(srv, snap, inputs={"scope": "fast"})

    def estimate() -> tuple[Any, Any]:
        rows = [r for p in srv.status()["pools"] for r in p["queue"] if r["id"] == waiting]
        est = rows[0]["estimate"]
        return est["expected_seconds"], est["sample_count"]

    est_before = estimate()
    assert est_before[1] == 2
    for _ in range(50):
        _, up = tree_job(srv, snap)
        assert reused_of(up) is not None
    assert estimate() == est_before
    assert len(srv.store.list_sample_rows(since)) == before  # 소요 중앙값의 표본
    # 단계 중앙값의 표본도 그대로다 — 재사용 잡은 `sample = 0` 이다
    assert set(srv.store.list_step_sample_ids(key, since=since, limit=100)) == {a, a2}


# ── SH34 ~ SH41 ──────────────────────────────────────────────────────────────


def test_sh34_a_token_scope_server_reuses_only_the_same_requesters_pass(tmp_path):
    s = M5nServer(tmp_path, presets=PRESETS, extra='snapshot_cache_scope = "token"')
    try:
        s.reported(WORKER, pool="default", host_key=HOST_C)
        snap = snap_of(mktree(tmp_path))
        a = passed_job(s, snap)
        # bob 도 같은 트리의 blob 을 자기 몫으로 올려 `missing` 이 비게 한다(다른 입력으로)
        tree_job(s, snap, token="bob", inputs={"scope": "fast"})
        jid, up = tree_job(s, snap, token="bob")
        assert up["missing"] == [] and up["state"] == "queued" and reused_of(up) is None
        assert s.cancel(jid, "bob")[0] == 200  # 합류하지 않게 치운다
        _, again = tree_job(s, snap)  # alice 는 자기 통과를 쓴다
        assert reused_of(again)["job_id"] == a
    finally:
        s.close()


@pytest.mark.parametrize("case", ["machine", "at", "no_join", "release_route"])
def test_sh35_a_submission_that_names_where_or_when_never_reuses(srv, tmp_path, case):
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap)
    if case == "release_route":
        token = srv.store.verify_token(srv.tokens["alice"])
        status, resp = srv.app.submit(job_body(snap), token, via_release_route=True)
        assert status == 201, resp
        status, up = send_manifest(srv, resp["job_id"], snap)
        assert status == 200, up
        want = "queued"
    else:
        extra: dict[str, Any] = {
            "machine": {"token": "admin", "machine": WORKER},
            "at": {"start_in_seconds": 3600},
            "no_join": {"join": False},
        }[case]
        _, up = tree_job(srv, snap, **{"token": "alice", **extra})
        want = "scheduled" if case == "at" else "queued"
    assert up["state"] == want and reused_of(up) is None


def test_sh36_a_reused_submission_leaves_the_queued_job_of_its_branch_alone(srv, tmp_path):
    first = snap_of(mktree(tmp_path, "one", body="one\n"))
    a = passed_job(srv, first, "supp")
    second = snap_of(mktree(tmp_path, "two", body="two\n"))
    waiting, up = tree_job(srv, second, "supp")
    assert up["state"] == "queued"
    # 같은 요청자 · 같은 브랜치 · 같은 입력 — 큐에 들어오는 잡이었다면 #W 를 치웠을 제출이다
    _, again = tree_job(srv, first, "supp")
    assert reused_of(again)["job_id"] == a
    assert srv.store.get_job(waiting).state == "queued"


def test_sh38_a_tar_upload_never_reuses(srv, tmp_path):
    from test_server import TAR

    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap)
    status, resp = post_job(srv, snap, token="bob")
    jid = resp["job_id"]
    status, up = srv.req("PUT", f"/jobs/{jid}/tree", token="bob", body=TAR)
    assert status == 200 and up["state"] == "queued" and reused_of(up) is None
    assert events(srv, jid, "source_verified") == []
    assert runs(srv, jid)


def test_sh39_a_restart_forgets_the_machine_reports_and_runs_the_job(tmp_path):
    first = M5nServer(tmp_path, presets=PRESETS)
    first.reported(WORKER, pool="default", host_key=HOST_C)
    snap = snap_of(mktree(tmp_path))
    passed_job(first, snap)
    tokens = dict(first.tokens)
    first.close()
    again = M5nServer(tmp_path, presets=PRESETS, tokens=tokens)
    try:
        jid, up = tree_job(again, snap)
        assert up["state"] == "queued" and reused_of(up) is None
    finally:
        again.close()


def test_sh40_another_pool_runs_the_job(srv, tmp_path):
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap, "gate-pools")
    jid, up = tree_job(srv, snap, "gate-pools", pool="linux")
    assert up["state"] == "queued" and reused_of(up) is None
    assert srv.store.get_job(jid).pool == "linux"


def add_finished(
    srv: M5nServer,
    *,
    key: str,
    state: str,
    join_key: str | None,
    who: str,
    names: tuple[str, ...] = (),
) -> int:
    from remote_ci_monitor.core.model import QUEUED, Requester, Source

    job = srv.store.create_job(
        preset="gate",
        inputs={},
        key=key,
        concurrency_group=None,
        source=Source(mode="tree", repo="org/app", tree_hash="ab" * 32, bytes=1),
        requester=Requester(name=who, label=who),
        timeout_seconds=60,
        join_key=join_key,
        now=srv.clock(),
        state=QUEUED,
    )
    srv.clock.advance(5)
    assert srv.store.finish(
        job.id, state, now=srv.clock(), exit_code=1 if state == "failed" else 0, fail_names=names
    )
    return job.id


def test_sh41_reused_jobs_are_not_counted_in_the_failure_window(srv, tmp_path):
    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap)
    key = srv.store.get_job(a).key
    for _ in range(3):
        add_finished(srv, key=key, state="failed", join_key=None, who="alice-laptop", names=("t1",))
    for _ in range(20):
        _, up = tree_job(srv, snap)
        assert reused_of(up) is not None
    last = add_finished(
        srv, key=key, state="failed", join_key=None, who="alice-laptop", names=("t1",)
    )
    got = srv.store.get_job(last)
    rows, window, nameless = srv.store.failure_stats(last, key, got.finished_at, window=10)
    assert window == 5  # 마지막 실패 · 앞의 실패 셋 · #A — 재사용 잡 스물은 세지 않는다
    assert [(r.name, r.seen) for r in rows] == [("t1", 4)]


# ── SH63 SH70 SH71 SH84 SH85 SH86 SH88 SH91 ───────────────────────────────────


def test_sh63_an_open_hold_on_the_group_makes_the_reused_submission_wait_behind_it(srv, tmp_path):
    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap, "store-gate")
    srv.store._conn().execute(
        "INSERT INTO irreversible_holds (job_id, concurrency_group, concurrency_scope, pool, "
        "cause, created_at) VALUES (?, 'store', 'host', 'default', 'worker_lost', ?)",
        (a, srv.clock().timestamp()),
    )
    jid, up = tree_job(srv, snap, "store-gate", token="bob")
    assert up["state"] == "queued" and reused_of(up) is None
    assert srv.claim(WORKER)[0] == 204  # 홀드 뒤에서 기다린다
    srv.store._conn().execute(
        "UPDATE irreversible_holds SET released_at=? WHERE job_id=?", (srv.clock().timestamp(), a)
    )
    assert runs(srv, jid)


@pytest.mark.parametrize("case", ["no_probes", "no_success_logs"])
def test_sh70_a_server_that_cannot_tell_environments_runs_without_a_warning(tmp_path, case):
    from remote_ci_monitor.config import reuse_warnings

    if case == "no_probes":
        s = M5nServer(tmp_path, presets=PRESETS, probes="")
    else:
        s = M5nServer(
            tmp_path,
            presets=PRESETS,
            extra="retention_days_success = 0\nworkspace_retention_days = 0",
        )
    try:
        # 이 서버가 재사용을 못 하는 것은 설정 오류가 아니다 — 키를 적지 않은 `gate` 는 경고가 없다
        assert [w for w in reuse_warnings(s.cfg) if "preset 'gate'" in w] == []
        gen = s.generation(WORKER, pool="default")
        assert (
            s.report(WORKER, gen, host_key=HOST_C, probes={} if case == "no_probes" else None)[0]
            == 200
        )
        snap = snap_of(mktree(tmp_path))
        passed_job(s, snap)
        jid, up = tree_job(s, snap)
        assert up["state"] == "queued" and reused_of(up) is None
    finally:
        s.close()


@pytest.mark.parametrize("case", ["no_reuse", "no_join", "release_route", "plain"])
def test_sh84_the_eligibility_survives_a_restart_between_submit_and_manifest(tmp_path, case):
    first = M5nServer(tmp_path, presets=PRESETS)
    first.reported(WORKER, pool="default", host_key=HOST_C)
    snap = snap_of(mktree(tmp_path))
    a = passed_job(first, snap)
    if case == "release_route":
        token = first.store.verify_token(first.tokens["alice"])
        status, resp = first.app.submit(job_body(snap), token, via_release_route=True)
    else:
        extra = {"no_reuse": {"reuse": False}, "no_join": {"join": False}, "plain": {}}[case]
        status, resp = post_job(first, snap, **extra)
    assert status == 201, resp
    jid = int(resp["job_id"])
    marked = events(first, jid, "reuse_eligible")
    assert bool(marked) == (case == "plain")  # 자격이 DB 에 사건으로 남는다
    tokens = dict(first.tokens)
    first.close()
    again = M5nServer(tmp_path, presets=PRESETS, tokens=tokens)
    try:
        again.reported(WORKER, pool="default", host_key=HOST_C)
        status, up = send_manifest(again, jid, snap)
        assert status == 200, up
        if case == "plain":
            assert reused_of(up)["job_id"] == a
        else:
            assert up["state"] == "queued" and reused_of(up) is None
            assert events(again, jid, "reuse_eligible") == []
    finally:
        again.close()


@pytest.mark.parametrize(
    ("preset", "reused"),
    [("qa-devices", False), ("qa-global", False), ("qa-host", True), ("qa-on", True)],
)
def test_sh86_a_shared_resource_group_reuses_only_when_it_is_host_scoped_or_marked(
    srv, tmp_path, preset, reused
):
    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap, preset)
    lines: list[str] = []
    srv.app.log = lines.append
    jid, up = tree_job(srv, snap, preset, token="bob")
    if reused:
        assert reused_of(up)["job_id"] == a
    else:
        assert up["state"] == "queued" and reused_of(up) is None
        assert [ln for ln in lines if "reuse" in ln] == []


def test_sh88_check_and_trial_jobs_are_neither_candidates_nor_the_newest_verdict(srv, tmp_path):
    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap)
    jk, key = (
        srv.store._conn().execute("SELECT join_key, key FROM jobs WHERE id=?", (a,)).fetchone()
    )
    for who in ("rcm:trial", "rcm:check"):
        add_finished(srv, key=key, state="failed", join_key=jk, who=who)
    _, up = tree_job(srv, snap)
    assert reused_of(up)["job_id"] == a


def test_sh91_a_server_that_does_not_join_never_reuses_and_says_so_only_when_asked(tmp_path):
    s = M5nServer(tmp_path, presets=PRESETS, extra="join_duplicates = false")
    try:
        lines: list[str] = []
        s.app.log = lines.append
        s.reported(WORKER, pool="default", host_key=HOST_C)
        snap = snap_of(mktree(tmp_path))
        passed_job(s, snap)
        jid, up = tree_job(s, snap)
        assert up["state"] == "queued" and reused_of(up) is None
        assert [
            ln for ln in lines if "preset 'gate'" in ln
        ] == []  # 시작 때 `gate` 에는 경고가 없다
        head = 'name = "gate"\n'
        reload_with(s, PRESETS.replace(head, head + "reuse = true\n", 1))
        warned = [ln for ln in lines if "preset 'gate'" in ln and "has no effect" in ln]
        assert warned == ["preset 'gate': reuse = true has no effect (join_duplicates_off)"]
    finally:
        s.close()


# ── git_ref 제출(약속 G①: 프리셋이 `reuse = true` 를 적을 때만) ────────────────────


@pytest.fixture
def gsrv(tmp_path, monkeypatch):
    """진짜 bare 레포를 원격으로 둔 서버 — `main` 과 `v1.0.0`(주석 태그)은 같은 커밋이다."""
    from gitrepo import build_remote, isolate_git_env

    isolate_git_env(tmp_path, monkeypatch)
    root = tmp_path / "remote"
    root.mkdir()
    remote = build_remote(root)
    base = tmp_path / "server"
    base.mkdir()
    s = M5nServer(base, presets=PRESETS, repo_url=remote.url)
    s.reported(WORKER, pool="default", host_key=HOST_C)
    s.remote = remote  # type: ignore[attr-defined]
    yield s
    s.close()


def git_job(srv: M5nServer, preset: str, ref: str, token: str = "alice", **extra: Any):
    body = {
        "preset": preset,
        "inputs": {},
        "source": {"mode": "git_ref", "ref": ref},
        "requester_label": f"{token}@laptop",
        **extra,
    }
    return srv.req("POST", "/jobs", token=token, json_body=body)


def passed_git(srv: M5nServer, preset: str, ref: str) -> int:
    status, resp = git_job(srv, preset, ref)
    assert status == 201, resp
    jid = int(resp["job_id"])
    assert srv.claimed(WORKER) == jid
    srv.clock.advance(5)
    assert srv.finish(WORKER, jid, "succeeded", exit_code=0)[0] == 200
    srv.clock.advance(5)
    return jid


def test_sh37_a_marked_git_ref_preset_answers_another_name_of_the_same_commit(gsrv):
    a = passed_git(gsrv, "deploy-on", "main")
    status, resp = git_job(gsrv, "deploy-on", "v1.0.0", token="bob")
    assert status == 201, resp
    assert resp["state"] == "succeeded" and resp["joined"] is False
    assert reused_of(resp)["job_id"] == a
    assert resp["sha"] == gsrv.remote.main
    job = gsrv.store.get_job(resp["job_id"])
    assert job.state == "succeeded" and job.exit_code == 0 and job.source.sha == gsrv.remote.main
    assert transitions(gsrv, job.id) == ["succeeded"]


def test_sh85_an_unmarked_git_ref_preset_runs_until_it_writes_reuse_true(gsrv):
    from remote_ci_monitor.config import reuse_warnings

    a = passed_git(gsrv, "deploy", "main")
    assert reuse_warnings(gsrv.cfg) == []
    status, resp = git_job(gsrv, "deploy", "v1.0.0")
    assert status == 201 and resp["state"] == "queued" and reused_of(resp) is None
    assert gsrv.cancel(resp["job_id"])[0] == 200  # 합류하지 않게 치운다
    # 그룹이 없는 배포 스크립트도 같다 — `git_ref_unmarked` 가 막고 그룹 규칙이 막는 게 아니다
    passed_git(gsrv, "deploy-bare", "main")
    status, resp = git_job(gsrv, "deploy-bare", "v1.0.0")
    assert status == 201 and resp["state"] == "queued" and reused_of(resp) is None
    lines: list[str] = []
    gsrv.app.log = lines.append
    head = 'name = "deploy"\n'
    reload_with(gsrv, PRESETS.replace(head, head + "reuse = true\n", 1))
    assert [ln for ln in lines if "reuse" in ln] == []  # 그 값이 뜻대로 적용됐다 — 경고가 아니다
    status, resp = git_job(gsrv, "deploy", "main")
    assert status == 201 and reused_of(resp)["job_id"] == a


def test_sh71_a_reused_git_ref_job_posts_its_commit_status_through_the_real_hook(gsrv, tmp_path):
    """실제 알림 env → 실제 상태 훅 → 가짜 GitHub. 재사용 잡 행의 `source` 에 sha 가 있어야 한다."""
    import subprocess

    from ci_fakes import FakeClock, FakeGitHub, load_templates
    from remote_ci_monitor.core.notify import NotifyRule
    from remote_ci_monitor.notify import Notifier

    _cfg, _wait, _watch, statusmod = load_templates()
    gh = FakeGitHub(FakeClock())
    token_file = tmp_path / "gh.token"
    token_file.write_text("gh-watch-token-value\n")
    token_file.chmod(0o600)
    seen: list[dict[str, str]] = []

    def hook(argv, **kw):
        env = dict(kw["env"])
        seen.append(env)
        rc = statusmod.main(
            [
                "--github", "monocsp/remote_ci_monitor",
                "--token-file", str(token_file),
                "--server", "http://127.0.0.1:9",
                "--api-url", gh.url,
            ],
            env=env,
        )  # fmt: skip
        return subprocess.CompletedProcess(argv, rc, b"", b"")

    try:
        a = passed_git(gsrv, "deploy-on", "main")
        status, resp = git_job(gsrv, "deploy-on", "v1.0.0", token="bob")
        assert reused_of(resp)["job_id"] == a
        gsrv.cfg.notify = (NotifyRule(name="status", argv=("hook",)),)
        notifier = Notifier(gsrv.store, gsrv.cfg, gsrv.app.bus, now_fn=gsrv.clock, run=hook)
        job = gsrv.store.get_job(resp["job_id"])
        assert notifier.deliver(job) == 1
        env = seen[-1]
        assert env["RCM_JOB_ID"] == str(job.id) and env["RCM_REUSED_FROM"] == str(a)
        assert env["RCM_SOURCE_MODE"] == "git_ref" and env["RCM_SOURCE_SHA"] == gsrv.remote.main
        posted = gh.posted(gsrv.remote.main)
        assert [b["state"] for _, b in posted] == ["success"]
    finally:
        gh.close()


def test_sh17_the_hook_of_a_reused_job_fires_once_with_the_reused_env(srv, tmp_path):
    import subprocess
    import threading

    from remote_ci_monitor.core.notify import NotifyRule
    from remote_ci_monitor.notify import Notifier

    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap)
    calls: list[dict[str, str]] = []
    done = threading.Event()
    lock = threading.Lock()
    target: dict[str, int] = {}

    def hook(argv, **kw):
        with lock:
            calls.append(dict(kw["env"]))
            if calls[-1]["RCM_JOB_ID"] == str(target.get("id")):
                done.set()
        return subprocess.CompletedProcess(argv, 0, b"", b"")

    srv.cfg.notify = (NotifyRule(name="n", argv=("hook",)),)
    notifier = Notifier(srv.store, srv.cfg, srv.app.bus, now_fn=srv.clock, run=hook)
    notifier.start()
    try:
        status, resp = post_job(srv, snap, token="bob")
        target["id"] = jid = int(resp["job_id"])
        status, up = send_manifest(srv, jid, snap, "bob")
        assert reused_of(up)["job_id"] == a
        assert done.wait(timeout=10), "the hook of the reused job never ran"
        notifier.scan()  # 다시 훑어도 같은 (잡, 규칙)은 한 번뿐이다
        mine = [c for c in calls if c["RCM_JOB_ID"] == str(jid)]
        assert len(mine) == 1
        env = mine[0]
        assert env["RCM_STATE"] == "succeeded" and env["RCM_REUSED_FROM"] == str(a)
        assert env["RCM_SUMMARY"] == f"passed in job #{a}, not run again"
        assert env["RCM_SUMMARY"].isascii() and env["RCM_EXIT_CODE"] == "0"
    finally:
        notifier.stop()


# ── 격리 검토 1라운드의 지적(batch-2) ────────────────────────────────────────


def test_sh6_a_report_older_than_three_probe_intervals_is_not_the_environment(srv, tmp_path):
    """HIGH #1(나이) — 꺼진 워커의 낡은 보고가 지금 환경으로 쳐지면 바뀐 머신의 옛 통과로 답한다.
    한도는 `report_stale` 이 이미 쓰는 3 × `probe_interval_seconds` 다."""
    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap)
    limit = 3 * srv.cfg.server.probe_interval_seconds
    srv.clock.advance(limit - 60)  # 한도 안 — 보고는 아직 지금 환경이다
    _, up = tree_job(srv, snap, token="bob")
    assert reused_of(up)["job_id"] == a
    srv.clock.advance(120)  # 한도를 넘었다 — 모름이고 돌린다
    jid, up = tree_job(srv, snap)
    assert up["state"] == "queued" and reused_of(up) is None
    refresh_report(srv)  # 새 보고가 오면 다시 쓸 수 있다
    assert srv.cancel(jid)[0] == 200
    _, again = tree_job(srv, snap)
    assert reused_of(again)["job_id"] == a


def test_sh6_a_report_of_an_older_generation_is_not_the_environment(srv, tmp_path):
    """HIGH #1(세대) — reload 로 프로브가 바뀐 뒤 워커가 다시 보고하기 전의 보고는 옛 세대다."""
    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap)
    srv.write(PROBES + PRESETS + '\n[[presets]]\nname = "late"\nargv = ["true"]\n')
    assert srv.req("POST", "/reload", token="admin", json_body={})[0] == 200
    jid, up = tree_job(srv, snap)
    assert up["state"] == "queued" and reused_of(up) is None
    refresh_report(srv)
    assert srv.cancel(jid)[0] == 200
    _, again = tree_job(srv, snap)
    assert reused_of(again)["job_id"] == a


TIMEOUT_PROBE = {"state": "timeout", "value": None}


def report_probe(srv: M5nServer, probe: dict[str, Any]) -> None:
    gen = srv.heartbeat(WORKER)[1]["generation"]
    assert srv.report(WORKER, gen, host_key=HOST_C, probes={"xc": probe})[0] == 200


def test_sh6_a_report_that_carries_an_old_probe_value_is_not_the_environment(srv, tmp_path):
    """N1 — 프로브가 시간 초과라 앞 값을 이어 쓴 보고(`fingerprint.stale`)는 해시가 같아도 지금
    환경을 모르는 것이다. 다시 잘 재면 다시 쓴다."""
    snap = snap_of(mktree(tmp_path))
    a = passed_job(srv, snap)
    report_probe(srv, TIMEOUT_PROBE)
    jid, up = tree_job(srv, snap)
    assert up["state"] == "queued" and reused_of(up) is None
    report_probe(srv, {"state": "ok", "value": "Xc 1"})  # 다시 잘 쟀다
    assert srv.cancel(jid)[0] == 200
    _, again = tree_job(srv, snap)
    assert reused_of(again)["job_id"] == a


def test_sh6_a_pass_recorded_under_a_carried_probe_value_is_never_an_origin(srv, tmp_path):
    """N1(기원 쪽) — 이어 쓴 값으로 잡이 집어 간 통과는 어떤 환경에서 돌았는지 모른다. 나중에 잘 잰
    보고와 해시가 같아도 그 통과는 다시 쓰이지 않는다."""
    snap = snap_of(mktree(tmp_path))
    report_probe(srv, TIMEOUT_PROBE)  # 앞 보고가 있으니 `xc` 는 앞 값을 잇고 stale 이다
    a = passed_job(srv, snap)
    report_probe(srv, {"state": "ok", "value": "Xc 1"})
    jid, up = tree_job(srv, snap)
    assert up["state"] == "queued" and reused_of(up) is None
    # 잘 잰 환경에서 돈 통과는 다시 쓰인다(대조)
    assert runs(srv, jid)
    assert srv.finish(WORKER, jid, "succeeded", exit_code=0)[0] == 200
    _, again = tree_job(srv, snap)
    assert reused_of(again)["job_id"] == jid != a


def test_n3_a_manifest_finishing_inside_the_reload_gap_is_not_reused(srv, tmp_path):
    """N3 — reload 는 새 설정을 먼저 꽂고 세대를 나중에 올린다. 그 틈에 끝나는 manifest 가
    옛 프로브의 보고를 지금 것으로 보면 안 된다."""
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap)
    status, resp = post_job(srv, snap, token="bob")
    jid = int(resp["job_id"])
    seen: list[Any] = []
    real = srv.app.measure_preset_env  # 설정을 꽂은 뒤 · 세대를 올리기 전에 불린다

    def in_the_gap() -> None:
        seen.append(send_manifest(srv, jid, snap, "bob"))
        return real()

    srv.app.measure_preset_env = in_the_gap  # type: ignore[method-assign]
    try:
        reload_with(srv, PRESETS + '\n[[presets]]\nname = "late"\nargv = ["true"]\n')
    finally:
        srv.app.measure_preset_env = real  # type: ignore[method-assign]
    ((status, up),) = seen
    assert status == 200 and up["state"] == "queued" and reused_of(up) is None


def test_r2_a_reload_that_fails_in_the_gap_still_moves_the_generation_exactly_once(srv):
    """R2 — 틈에서 예외가 나도 세대는 한 번 올라가고 표지가 풀린다. 새 프로브 목록이 꽂힌 채
    옛 보고가 지금 것으로 남지 않는다."""
    epoch, n = srv.app.generation.split(":")
    real = srv.app.measure_preset_env

    def boom(*a: Any, **k: Any) -> None:
        raise RuntimeError("boom")

    srv.app.measure_preset_env = boom  # type: ignore[method-assign]
    try:
        with pytest.raises(RuntimeError):
            srv.app.reload_config()
    finally:
        srv.app.measure_preset_env = real  # type: ignore[method-assign]
    assert srv.app.generation == f"{epoch}:{int(n) + 1}"
    assert srv.app._config_settling is False


def test_r2_two_reloads_cannot_overlap_in_the_swap(srv):
    """제안 — 한 reload 가 설정을 꽂고 세대를 올리는 동안 다른 스레드는 그 구간에 못 들어온다."""
    import threading

    real = srv.app.measure_preset_env
    got: list[bool] = []

    def other_thread() -> None:
        ok = srv.app._reload_lock.acquire(blocking=False)
        got.append(ok)
        if ok:
            srv.app._reload_lock.release()

    def in_the_swap(*a: Any, **k: Any) -> None:
        t = threading.Thread(target=other_thread)
        t.start()
        t.join(timeout=10)
        return real(*a, **k)

    srv.app.measure_preset_env = in_the_swap  # type: ignore[method-assign]
    try:
        srv.app.reload_config()
    finally:
        srv.app.measure_preset_env = real  # type: ignore[method-assign]
    assert got == [False]


def test_n3_a_local_measurement_that_a_reload_overtakes_keeps_the_old_generation(srv):
    """N3 — 재기 시작할 때 세대를 잡는다. 도는 사이 reload 가 세대를 올리면 그 보고는 옛 세대(낡은
    것)다 — 끝에서 세대를 읽으면 옛 프로브의 값이 새 세대로 둔갑한다."""
    import remote_ci_monitor.hostsample as hostsample

    gen = srv.app.generation
    real = hostsample.run_probes

    def overtaken(probes, env):
        srv.app.bump_generation()
        return real(probes, env)

    hostsample.run_probes = overtaken
    try:
        srv.app.measure_capabilities()
    finally:
        hostsample.run_probes = real
    assert srv.app.report_of("@local").generation == gen


@pytest.mark.parametrize("bad", [0, "false", None, 1.5])
def test_the_reuse_key_of_a_submission_must_be_a_bool(srv, tmp_path, bad):
    """LOW #5 — `{"reuse": 0}` 이 「켬」으로 읽혀 끄려던 클라이언트가 재사용으로 답을 받던 것."""
    snap = snap_of(mktree(tmp_path))
    passed_job(srv, snap)
    status, resp = post_job(srv, snap, reuse=bad)
    assert status == 400, resp
    assert "reuse" in resp["error"]


def test_the_recorded_definition_of_a_remote_job_uses_the_timeout_it_was_frozen_with(tmp_path):
    """HIGH #2 — 제출 때 얼린 `timeout_seconds` 로 돈 잡의 정의는 그 값으로 남는다. 대기 중 reload
    프리셋의 값을 바꿔도 마찬가지다."""
    import dataclasses

    from remote_ci_monitor.core.reuse import definition_hash

    s = M5nServer(tmp_path, presets=PRESETS)
    try:
        s.reported(WORKER, pool="default", host_key=HOST_C)
        snap = snap_of(mktree(tmp_path))
        jid, _ = tree_job(s, snap, "gate")
        frozen = s.store.get_job(jid).timeout_seconds
        head = 'name = "gate"\n'
        reload_with(s, PRESETS.replace(head, head + "timeout_seconds = 61\n", 1))
        assert s.claimed(WORKER) == jid
        now_preset = s.app.config.preset("gate")
        assert now_preset.timeout_seconds == 61 and frozen != 61
        want = definition_hash(dataclasses.replace(now_preset, timeout_seconds=frozen), None)
        assert s.store.definition_of(jid) == want
    finally:
        s.close()
