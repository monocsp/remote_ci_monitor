"""M5z PR1 — 연결된 기기 목록과 기기 삭제의 서버(docs/m5z-workplan.md §4.1~§4.7 · §7.1 의 DV 행).

서버는 in-process HTTP(`test_pairing_pool.PoolServer`)다. 시계는 손으로 밀고 janitor 는 시험이
부른다(`tick`). 진짜 sleep 도 벽시계 시한도 없다. 토큰 · 세션 · `pair_id` 는 실행 중에 만든다.
"""

from __future__ import annotations

import base64
import json
import secrets
import sqlite3
import threading
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import server as server_mod
from remote_ci_monitor.core.admission import Hold
from remote_ci_monitor.core.devices import DRIVER_PREFIX
from remote_ci_monitor.core.model import (
    CANCELLED,
    CANCELLING,
    LOST,
    PLACEMENT_CAPABLE,
    PLACEMENT_POOL,
    QUEUED,
    RUNNING,
    SCHEDULED,
    SUCCEEDED,
    UPLOADING,
    Requester,
    RetryPolicy,
    Source,
)
from remote_ci_monitor.events import KIND_JOB_CHANGED, KIND_JOB_FINISHED
from remote_ci_monitor.release_driver import TOKEN_PREFIX
from remote_ci_monitor.server import ApiError, App, make_server
from remote_ci_monitor.store import Store
from test_cli_m5b4 import check, env, home  # noqa: F401 — 픽스처도 들여온다
from test_cli_m5b4 import row as check_row
from test_knock_server import Device, claim, ready_window
from test_pairing_pool import PoolServer
from test_pairing_server import fresh_pair_id, want_reject
from test_server import sh
from test_worker_api import GRACE, HEARTBEAT, SAMPLE, T0, TIMEOUT
from test_worker_lost import drain
from test_worker_selfstop_m5tb import _reload_with

G = 600  # 설정이 없을 때의 끊김 유예(초)
BUILD = "build-01"
OTHER = "build-02"
MBP = "mbp"
LINUX = "linux"
ADMIN = "macmini-admin"
DRIVER = "store-driver:app:1"

DEVICE_PRESETS = [
    sh("ok", "echo ok"),
    sh("lin", "echo linux", pool=LINUX),
    sh("anycap", "echo any", placement="any-capable"),
    sh("ship", "echo ship", pool=LINUX, irreversible=True, concurrency_group="devices"),
    sh("ship2", "echo ship", pool=LINUX, irreversible=True, concurrency_group="store"),
    sh("ship3", "echo ship", pool=LINUX, irreversible=True, concurrency_group="web"),
]

ROW_KEYS = {
    "name",
    "kind",
    "state",
    "pool",
    "bound_pool",
    "paired",
    "paired_host",
    "connected_at",
    "last_seen_at",
    "lanes",
    "jobs",
    "targeted",
    "requested",
    "holds",
    "pool_waiting",
    "closes_in_seconds",
    "removing",
}
JOB_KEYS = {"id", "preset", "state", "requester", "joiners", "irreversible"}


def micros(t: datetime) -> str:
    """`connected_at` 의 글(§4.2) — 시험의 독립 구현. 소수 여섯 자리를 늘 적는다."""
    return t.strftime("%Y-%m-%dT%H:%M:%S.") + f"{t.microsecond:06d}Z"


class DeviceServer(PoolServer):
    """`PoolServer` + 기기 이름 둘(worker `build-01` · client `mbp`) + 삭제 도우미."""

    def __init__(self, tmp_path: Path, **kw: Any):
        kw.setdefault("presets", DEVICE_PRESETS)
        super().__init__(tmp_path, **kw)
        self.worker_token(BUILD)
        self.tokens[MBP] = self.store.add_token(MBP, now=T0)

    def reboot(self) -> None:
        """서버만 다시 뜬다 — 같은 DB · 새 `App`. 메모리에 있던 것은 모두 사라진다."""
        self.httpd.shutdown()
        self.httpd.server_close()
        self.app.shutdown()
        self.store.close()
        self.store = Store(self.cfg.data_dir / "rcm.sqlite3")
        self.store.recover_on_start(self.clock.now)
        self.app = App(self.cfg, self.store, now_fn=self.clock, mono_fn=self.clock.mono)
        self.httpd = make_server(self.app, bind="127.0.0.1", port=0)
        self.port = self.httpd.server_address[1]
        self.thread = threading.Thread(
            target=self.httpd.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True
        )
        self.thread.start()

    # ── 잡 ──

    def put(
        self,
        *,
        preset: str = "lin",
        pool: str = LINUX,
        state: str = QUEUED,
        target: str | None = None,
        placement: str = PLACEMENT_POOL,
        by: str = "alice-laptop",
        retry: RetryPolicy | None = None,
    ) -> int:
        """저장소에 바로 넣는 대기 잡 — 지정 · any-capable · 예약처럼 제출 길이 긴 모양을 만든다."""
        job = self.store.create_job(
            preset=preset,
            inputs={},
            key=preset,
            concurrency_group=None,
            source=Source(mode="tree"),
            requester=Requester(by, f"{by}@host"),
            timeout_seconds=60,
            join_key=None,
            now=self.clock.now,
            state=state,
            pool=pool,
            placement=placement,
            target_worker=target,
            not_before=self.clock.now + timedelta(days=2) if state == SCHEDULED else None,
            retry=retry,
        )
        return job.id

    def running_on(self, worker: str, *, preset: str = "lin", lane: int = 1) -> int:
        jid = self.queued_job("alice", preset=preset)
        assert self.claimed(worker, lane) == jid
        return jid

    def state_of(self, jid: int) -> str:
        job = self.store.get_job(jid)
        assert job is not None
        return job.state

    # ── 기기 ──

    def devices(self) -> dict[str, dict[str, Any]]:
        """`GET /api/devices` → 이름별 줄. 같은 이름이 두 번 나오면 실패."""
        status, doc = self.req("GET", "/api/devices", token="admin")
        assert status == 200, (status, doc)
        names = [d["name"] for d in doc["devices"]]
        assert len(names) == len(set(names)), names
        return {d["name"]: d for d in doc["devices"]}

    def device(self, name: str = BUILD) -> dict[str, Any]:
        rows = self.devices()
        assert name in rows, sorted(rows)
        return rows[name]

    def body_for(self, row: dict[str, Any]) -> dict[str, Any]:
        """다이얼로그가 보내는 본문 — 줄의 `connected_at` 과 `jobs` · `targeted` 의 번호 모두."""
        return {
            "name": row["name"],
            "connected_at": row["connected_at"],
            "jobs": [j["id"] for j in [*row["jobs"], *row["targeted"]]],
        }

    def post_remove(self, body: Any, *, token: str | None = "admin"):
        return self.req("POST", "/api/devices/remove", token=token, json_body=body)

    def remove(self, name: str = BUILD, row: dict[str, Any] | None = None):
        """목록을 새로 읽어(또는 먼저 읽은 `row` 로) 그대로 보낸다."""
        return self.post_remove(self.body_for(row or self.device(name)))

    def tick(self) -> None:
        """janitor 한 차례 — 유예 판정 다음에 삭제의 마무리(§4.6)."""
        self.app.mark_lost_workers(self.clock.now)
        self.app.tick_device_removals()

    def replaced(self, name: str, *, kind: str = "worker", now: datetime | None = None) -> None:
        """같은 이름을 교체로 다시 짝짓는다 — 교환이 쓰는 것과 같은 저장소 문장이다."""
        self.tokens[name] = self.store.add_paired_token(
            name,
            kind=kind,
            pool=LINUX if kind == "worker" else None,
            pair_id=fresh_pair_id(),
            paired_host=name,
            paired_addr="127.0.0.1",
            now=now or self.clock.now,
            replace=True,
        )
        if kind == "worker":
            self.new_process(name)

    def marks(self) -> dict[str, dict[str, Any]]:
        """`server_state` 의 삭제 표시 — 이름 → 값."""
        rows = self.store._conn().execute(
            "SELECT key, value FROM server_state WHERE key LIKE 'device_removal:%'"
        )
        return {r["key"].split(":", 1)[1]: json.loads(r["value"]) for r in rows}

    def revoked_at(self, name: str) -> datetime | None:
        info = self.store.token_row(name)
        assert info is not None, f"the token row of {name} is gone"
        return info.revoked_at

    def count(self, table: str, column: str, name: str) -> int:
        return (
            self.store._conn()
            .execute(f"SELECT count(*) FROM {table} WHERE {column}=?", (name,))
            .fetchone()[0]
        )

    def dead_pools(self) -> Any:
        status, body = self.req("GET", "/api/health")
        assert status == 200 and body["ok"] is True, body
        assert "pools_without_workers" in body, sorted(body)
        return body["pools_without_workers"]

    def held_job(self, worker: str, preset: str) -> int:
        """그 워커의 표식 잡이 멈춤을 확인받지 못하고 닫혀 홀드가 열린다."""
        jid = self.running_on(worker, preset=preset)
        assert self.store.finish(
            jid, LOST, now=self.clock.now, summary="x", hold_cause="worker_unreachable"
        )
        assert self.store.has_open_hold(jid)
        return jid


@pytest.fixture
def ds(tmp_path):
    s = DeviceServer(tmp_path)
    yield s
    s.close()


# ── 목록: 누가 나오나 (§4.1 · 결정 501) ──────────────────────────────────────


def test_dv1_workers_and_clients_are_listed_once_and_admin_tokens_are_not(ds):
    rows = ds.devices()
    assert (rows[BUILD]["kind"], rows[MBP]["kind"]) == ("worker", "client")
    assert ADMIN not in rows


def test_dv2_release_driver_tokens_and_revoked_clients_are_not_listed(ds):
    ds.store.add_token(DRIVER, now=T0)
    assert MBP in ds.devices()
    assert ds.store.revoke_token(MBP, T0)
    rows = ds.devices()
    assert DRIVER not in rows and MBP not in rows


def test_dv2_the_driver_prefix_is_the_one_the_release_driver_writes():
    # DV2: 목록이 보는 접두어가 드라이버가 쓰는 토큰 이름과 갈리면 배포 토큰이 목록에 샌다
    assert DRIVER.startswith(DRIVER_PREFIX) and DRIVER_PREFIX == f"{TOKEN_PREFIX}:"


def test_dv3_dv4_a_worker_without_a_registration_is_unregistered_then_idle(ds):
    row = ds.device()
    assert (row["state"], row["last_seen_at"]) == ("unregistered", None)
    assert row["connected_at"] == micros(T0)
    ds.clock.advance(5)
    ds.registered(BUILD, pool=LINUX)  # DV4: `devices()` 가 줄이 하나인지도 본다
    row = ds.device()
    assert (row["state"], row["pool"], row["lanes"]) == ("idle", LINUX, 1)
    assert row["last_seen_at"] == "2026-09-06T12:00:05Z"


def test_dv5_the_state_of_a_worker_is_idle_busy_held_or_down(ds):
    ds.registered(BUILD, pool=LINUX, lanes=2)
    assert ds.device()["state"] == "idle"
    ds.app._hold[(BUILD, 2)] = (Hold("cpu_busy"), ds.clock.now)
    assert ds.device()["state"] == "idle"  # 한 레인만 막혔다
    ds.app._hold[(BUILD, 1)] = (Hold("cpu_busy"), ds.clock.now)
    assert ds.device()["state"] == "held"
    ds.app._hold.clear()
    ds.running_on(BUILD)
    assert ds.device()["state"] == "busy"  # 레인 둘 중 하나만 일한다
    ds.clock.advance(TIMEOUT)
    assert ds.device()["state"] == "busy"
    ds.clock.advance(1)
    assert ds.device()["state"] == "down"


def test_dv6_dv7_a_quiet_worker_keeps_its_job_and_counts_the_grace_down(ds):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD)
    ds.clock.advance(TIMEOUT + 1)
    row = ds.device()
    assert row["state"] == "down"
    assert row["jobs"] == [
        {
            "id": jid,
            "preset": "lin",
            "state": "running",
            "requester": "alice@host",
            "joiners": 0,
            "irreversible": False,
        }
    ]
    # DV7: 마지막으로 들은 때부터 센 남은 유예다
    assert row["closes_in_seconds"] == G - (TIMEOUT + 1)
    ds.clock.advance(30)
    assert ds.device()["closes_in_seconds"] == G - (TIMEOUT + 1) - 30
    ds.clock.advance(G)
    assert ds.device()["closes_in_seconds"] == 0  # 지난 유예는 음수가 아니다


def test_dv8_a_worker_registered_in_another_pool_shows_both_pools(ds):
    ds.registered(BUILD, pool="default")
    ds.store._conn().execute("UPDATE tokens SET pool=? WHERE name=?", (LINUX, BUILD))
    row = ds.device()
    assert (row["pool"], row["bound_pool"]) == ("default", LINUX)


def test_dv8_an_unregistered_worker_shows_the_pool_its_token_is_bound_to(ds):
    ds.store._conn().execute("UPDATE tokens SET pool=? WHERE name=?", (LINUX, BUILD))
    row = ds.device()
    assert (row["pool"], row["bound_pool"]) == (LINUX, LINUX)
    assert ds.device(OTHER)["pool"] is None and ds.device(OTHER)["bound_pool"] is None


def test_dv9_a_client_row_has_no_state_pool_or_last_seen(ds):
    row = ds.device(MBP)
    for key in ("state", "pool", "bound_pool", "last_seen_at", "removing", "closes_in_seconds"):
        assert row[key] is None, key
    assert (row["jobs"], row["targeted"], row["holds"]) == ([], [], [])


def test_dv10_a_revoked_worker_with_a_registration_row_is_revoked(ds):
    ds.registered(BUILD, pool=LINUX)
    assert ds.store.revoke_token(BUILD, ds.clock.now)
    assert ds.device()["state"] == "revoked"
    ds.clock.advance(TIMEOUT + 1)
    assert ds.device()["state"] == "revoked"
    # 행도 없는 폐기된 워커는 이미 지운 기기다
    assert ds.store.revoke_token(OTHER, ds.clock.now)
    assert OTHER not in ds.devices()


def test_dv11_pairing_again_with_replace_moves_connected_at(ds):
    first = ds.device()["connected_at"]
    ds.clock.advance(90)
    ds.pair_worker(BUILD, name=BUILD, replace=True, pool=LINUX)
    second = ds.device()["connected_at"]
    assert (first, second) == (micros(T0), micros(T0 + timedelta(seconds=90)))


def test_dv12_a_failed_read_of_the_worker_table_is_a_5xx_without_devices(ds):
    ds.devices()
    ds.store._conn().execute("ALTER TABLE workers RENAME TO workers_away")
    status, doc = ds.req("GET", "/api/devices", token="admin")
    assert 500 <= status < 600, (status, doc)
    assert "devices" not in doc, doc


# ── 줄의 모양 (§4.2 · 결정 502) ──────────────────────────────────────────────


def test_dv15_the_list_has_exactly_the_frozen_keys_and_no_token_secret(ds):
    w = ds.pair_worker("build-04", name="build-04", pool=LINUX)
    ds.proof_registered(w, pool=LINUX)
    ds.running_on("build-04")
    ds.put(target="build-04")
    ds.put(by=MBP)
    status, doc = ds.req("GET", "/api/devices", token="admin")
    assert status == 200, doc
    assert set(doc) == {"v", "generated_at", "devices"} and doc["v"] == 1
    assert doc["generated_at"] == "2026-09-06T12:00:00Z"
    jobs = []
    for row in doc["devices"]:
        assert set(row) == ROW_KEYS
        jobs += [*row["jobs"], *row["targeted"], *row["requested"]]
    assert len(jobs) >= 3 and all(set(j) == JOB_KEYS for j in jobs)
    text = json.dumps(doc)
    sha = [r[0] for r in ds.store._conn().execute("SELECT sha256 FROM tokens")]
    for secret in (*ds.tokens.values(), *sha, w["pair_id"], w["pair_secret"], "127.0.0.1"):
        assert secret not in text


def test_dv88_a_worker_forgotten_after_a_week_stays_in_the_list(ds):
    ds.registered(BUILD, pool=LINUX)
    ds.clock.advance(8 * 86400)
    assert ds.store.forget_workers(ds.clock.now - timedelta(days=7)) == [BUILD]
    row = ds.device()
    assert (row["state"], row["last_seen_at"], row["lanes"]) == ("unregistered", None, None)


def two_sessions(ds: DeviceServer, preset: str = "lin") -> int:
    """세션 A 가 작업을 쥔 채 30초 조용하고 그사이 세션 B 가 등록해 들린다. A 의 작업 번호."""
    ds.registered(BUILD, pool=LINUX, lanes=2)
    jid = ds.running_on(BUILD, preset=preset)
    ds.clock.advance(30)
    ds.new_process(BUILD)
    ds.registered(BUILD, pool=LINUX, lanes=2)
    assert ds.heartbeat(BUILD, jobs=[])[0] == 200
    assert ds.state_of(jid) == RUNNING
    return jid


def test_dv89_a_heard_device_counts_the_grace_of_the_earlier_session(ds):
    two_sessions(ds)
    row = ds.device()
    assert row["state"] == "busy"
    assert row["closes_in_seconds"] == G - 30
    ds.clock.advance(10)
    ds.heartbeat(BUILD, jobs=[])
    assert ds.device()["closes_in_seconds"] == G - 40


def test_dv92_a_heard_session_with_its_own_job_has_no_closing_time(ds):
    ds.registered(BUILD, pool=LINUX)
    ds.running_on(BUILD)
    row = ds.device()
    assert row["state"] == "busy" and row["closes_in_seconds"] is None
    # 토큰이 폐기되면 취소가 닿지 않는다 — 그 세션을 막 들었어도 유예를 센다
    assert ds.store.revoke_token(BUILD, ds.clock.now)
    assert ds.device()["closes_in_seconds"] == G


def pool_jobs(ds: DeviceServer) -> None:
    ds.registered(OTHER)  # 등록한 기기만 지정할 수 있다. 다른 풀이라 아래 셈에 들지 않는다
    for state in (UPLOADING, QUEUED, SCHEDULED):
        ds.put(state=state)
    ds.put(target=OTHER)
    ds.put(preset="anycap", placement=PLACEMENT_CAPABLE)
    ds.put(preset="ok", pool="default")


def test_dv102_dv103_pool_waiting_counts_only_for_the_last_worker_of_the_pool(ds):
    ds.registered(BUILD, pool=LINUX)
    pool_jobs(ds)
    assert ds.device()["pool_waiting"] == 3
    assert ds.device("lin-01")["pool_waiting"] is None  # 등록하지 않은 기기
    ds.registered(OTHER, pool=LINUX)  # DV103: 같은 풀의 다른 워커 행
    assert [ds.device(n)["pool_waiting"] for n in (BUILD, OTHER)] == [None, None]


def test_dv104_pool_waiting_of_the_default_pool_needs_a_server_without_local_lanes(tmp_path):
    for lanes, want in ((1, None), (0, 1)):
        s = DeviceServer(tmp_path / str(lanes), lanes=lanes)
        try:
            s.registered(BUILD)
            s.put(preset="ok", pool="default")
            assert s.device()["pool_waiting"] == want, lanes
        finally:
            s.close()


def test_dv105_requested_lists_the_unfinished_jobs_of_that_client_only(ds):
    ds.registered(BUILD, pool=LINUX, lanes=2)
    done = ds.put(by=MBP)
    assert ds.claimed(BUILD, 1) == done
    assert ds.finish(BUILD, done, "succeeded", exit_code=0)[0] == 200
    running = ds.put(by=MBP)
    assert ds.claimed(BUILD, 1) == running
    queued, scheduled = ds.put(by=MBP), ds.put(by=MBP, state=SCHEDULED)
    other = ds.put(by="bob-desk")
    ds.store.add_joiner(other, MBP, f"{MBP}@host", ds.clock.now)  # 합류만 한 작업
    assert [(j["id"], j["state"]) for j in ds.device(MBP)["requested"]] == [
        (running, "running"),
        (queued, "queued"),
        (scheduled, "scheduled"),
    ]
    (job,) = ds.device("bob-desk")["requested"]
    assert (job["id"], job["joiners"]) == (other, 1)
    assert ds.device(BUILD)["requested"] == []


def test_dv106_targeted_lists_the_waiting_jobs_that_name_that_device(ds):
    ds.registered(BUILD, pool=LINUX)
    ds.registered(OTHER, pool=LINUX)
    mine = [ds.put(target=BUILD, state=s) for s in (UPLOADING, QUEUED, SCHEDULED)]
    theirs = ds.put(target=OTHER, preset="ship")
    ds.put()
    assert [j["id"] for j in ds.device()["targeted"]] == mine
    (job,) = ds.device(OTHER)["targeted"]
    assert (job["id"], job["irreversible"]) == (theirs, True)  # 기다리는 표식 작업도 말한다


def test_dv107_holds_lists_the_open_holds_that_device_left(ds):
    ds.registered(BUILD, pool=LINUX)
    ds.registered(OTHER, pool=LINUX)
    open_hold = ds.held_job(BUILD, "ship")
    released = ds.held_job(BUILD, "ship2")
    assert ds.store.release_hold(released, kind="admin", by=ADMIN, reason=None, now=ds.clock.now)
    theirs = ds.held_job(OTHER, "ship3")
    assert ds.device()["holds"] == [{"job_id": open_hold, "group": "devices"}]
    assert ds.device(OTHER)["holds"] == [{"job_id": theirs, "group": "web"}]


def test_dv117_lanes_is_null_without_a_registration_and_for_a_client(ds):
    assert [ds.device(n)["lanes"] for n in (BUILD, MBP)] == [None, None]
    ds.registered(BUILD, pool=LINUX, lanes=3)
    ds.clock.advance(TIMEOUT + 1)
    assert ds.device()["lanes"] == 3  # 끊겨도 등록한 레인 수다


def test_dv118_paired_and_paired_host_say_how_the_device_was_connected(ds):
    ds.pair_worker(BUILD, name="build-04", pool=LINUX)
    rows = ds.devices()
    keys = ("kind", "paired", "paired_host")
    assert tuple(rows["build-04"][k] for k in keys) == ("worker", True, BUILD)
    assert tuple(rows[MBP][k] for k in keys) == ("client", False, None)


def test_dv124_connected_at_keeps_six_digits_on_a_whole_second(ds):
    assert T0.microsecond == 0
    assert ds.device()["connected_at"].endswith(":00.000000Z")
    ds.clock.advance(0.25)
    ds.store.add_token("build-05", kind="worker", now=ds.clock.now)
    assert ds.device("build-05")["connected_at"].endswith(":00.250000Z")


# ── 인증 (§4.3) ─────────────────────────────────────────────────────────────


def basic(secret: str) -> dict[str, str]:
    return {"Authorization": "Basic " + base64.b64encode(f"admin:{secret}".encode()).decode()}


def test_dv13_the_list_needs_an_admin_bearer_token(tmp_path):
    s = DeviceServer(tmp_path, read_auth="basic")
    try:
        got = [s.req("GET", "/api/devices", token=who)[0] for who in (None, MBP, BUILD)]
        got.append(s.req("GET", "/api/devices", headers=basic(s.tokens["admin"]))[0])
        assert got == [401, 403, 403, 401]
        assert s.req("POST", "/api/devices", json_body={})[0] == 405  # 메서드를 먼저 본다
        assert s.req("GET", "/api/devices", token="admin")[0] == 200
    finally:
        s.close()


def test_dv13_dv14_only_an_admin_bearer_token_removes_a_device(tmp_path):
    s = DeviceServer(tmp_path, read_auth="basic")
    try:
        s.registered(BUILD, pool=LINUX)
        jid = s.running_on(BUILD)
        body = s.body_for(s.device())
        before = s.snapshot()
        got = [s.post_remove(body, token=who)[0] for who in (None, MBP, BUILD)]
        admin = basic(s.tokens["admin"])
        got.append(s.req("POST", "/api/devices/remove", json_body=body, headers=admin)[0])
        assert got == [401, 403, 403, 401]
        # 관리자 검사가 본문보다 먼저다 — 토큰 없는 요청은 본문이 무엇이든 401(§4.3)
        assert s.req("POST", "/api/devices/remove", body=b"not json")[0] == 401
        assert s.req("GET", "/api/devices/remove")[0] == 405
        # DV14: 거절된 요청은 아무것도 바꾸지 않았다
        assert s.snapshot() == before and s.marks() == {}
        assert s.state_of(jid) == RUNNING and s.revoked_at(BUILD) is None
    finally:
        s.close()


# ── 삭제: 작업이 없는 기기 (§4.3 · §4.6) ─────────────────────────────────────


def test_dv15_the_removal_answers_have_exactly_the_frozen_keys(ds):
    ds.registered(BUILD, pool=LINUX)
    stale = ds.device()
    jid = ds.running_on(BUILD)
    secrets_ = [*ds.tokens.values()]
    secrets_ += [r[0] for r in ds.store._conn().execute("SELECT sha256 FROM tokens")]
    status, changed = ds.remove(row=stale)
    assert (status, set(changed)) == (409, {"error", "code", "device"})
    assert set(changed["device"]) == ROW_KEYS
    status, going = ds.remove()
    assert (status, going) == (
        202,
        {"v": 1, "name": BUILD, "state": "removing", "cancelling": [jid], "cancelled": []},
    )
    status, gone = ds.remove(OTHER)
    assert (status, gone) == (200, {"v": 1, "name": OTHER, "state": "removed", "cancelled": []})
    status, unknown = ds.remove(row={**stale, "name": "nobody"})
    assert (status, set(unknown)) == (404, {"error", "code"})
    status, bad = ds.post_remove({})
    assert (status, set(bad)) == (400, {"error", "code"})
    text = json.dumps([changed, going, gone, unknown, bad])
    assert [x for x in secrets_ if x in text] == []


def test_dv16_dv17_removing_an_idle_worker_revokes_it_and_drops_its_rows(ds):
    ds.registered(BUILD, pool=LINUX)
    ds.heartbeat(BUILD, jobs=[], host_sample=SAMPLE)
    ds.app.note_register_addr(BUILD, "192.0.2.7")
    assert BUILD in ds.app._worker_samples and BUILD in ds.app._register_addrs
    machines = ds.req("GET", "/api/machines", token="admin")[1]
    assert BUILD in json.dumps(machines)
    ds.clock.advance(5)
    assert ds.remove()[0] == 200
    assert ds.revoked_at(BUILD) == ds.clock.now
    # DV17
    assert ds.count("workers", "name", BUILD) == 0
    assert ds.count("worker_sessions", "worker_name", BUILD) == 0
    assert BUILD not in ds.devices() and ds.marks() == {}
    assert BUILD not in [w["worker"] for w in ds.workers()]
    assert BUILD not in json.dumps(ds.req("GET", "/api/machines", token="admin")[1])
    # 메모리에 남은 것도 치웠다 — 같은 이름의 새 기기가 옛 기기의 표본을 이어받지 않는다
    app = ds.app
    memory = (app._worker_samples, app._register_addrs, app._reports, app._host_facts)
    assert [BUILD in d for d in (*memory, app._worker_impls)] == [False] * 5
    # 폐기된 토큰이라 그 워커의 다음 요청은 401 이다
    assert ds.heartbeat(BUILD, jobs=[])[0] == 401


def test_dv18_removing_one_device_leaves_another_quiet_worker_alone(ds):
    ds.registered(OTHER, pool=LINUX)
    ds.clock.advance(20 * 86400)
    ds.registered(BUILD, pool=LINUX)
    quiet = ds.store.get_worker(OTHER)
    assert ds.remove()[0] == 200
    assert ds.store.get_worker(OTHER) == quiet
    assert ds.count("worker_sessions", "worker_name", OTHER) == 1
    assert ds.revoked_at(OTHER) is None


# ── 삭제: 도는 작업이 있는 기기 ──────────────────────────────────────────────


def test_dv19_dv20_a_running_job_is_cancelled_by_the_worker_before_the_token_is_revoked(ds):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD)
    assert ds.remove()[0] == 202
    assert ds.state_of(jid) == CANCELLING and ds.revoked_at(BUILD) is None
    assert ds.device()["state"] == "removing"
    assert ds.device()["removing"] == {"by": ADMIN, "at": "2026-09-06T12:00:00Z"}
    ds.tick()  # 작업이 남아 있는 동안은 기다린다
    ds.clock.advance(2)
    status, body = ds.heartbeat(BUILD, jobs=[jid])
    assert (status, body.get("cancel")) == (200, [jid])
    # DV20: 워커가 멈췄다고 보고한 다음 janitor 차례에 끝난다
    ds.clock.advance(1)
    assert ds.finish(BUILD, jid, "cancelled")[0] == 200
    assert ds.revoked_at(BUILD) is None
    ds.clock.advance(1)
    ds.tick()
    job = ds.store.get_job(jid)
    assert (job.state, job.cancelled_by) == (CANCELLED, ADMIN)
    assert ds.revoked_at(BUILD) >= job.finished_at
    assert BUILD not in ds.devices() and ds.marks() == {}


def test_dv19_the_cancel_fills_the_same_columns_as_an_ordinary_cancel(ds):
    ds.registered(BUILD, pool=LINUX, lanes=2)
    plain = ds.running_on(BUILD, lane=1)
    removed = ds.running_on(BUILD, lane=2)
    assert ds.cancel(plain, token="admin")[0] == 200
    assert ds.remove()[0] == 202
    a, b = ds.store.get_job(plain), ds.store.get_job(removed)
    assert b.cancel is not None and a.cancel == b.cancel
    assert a.transitions[-1] == b.transitions[-1]


def test_dv22_a_job_that_finished_before_the_confirmation_keeps_its_result(ds):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD)
    row = ds.device()
    assert ds.finish(BUILD, jid, "succeeded", exit_code=0)[0] == 200
    status, body = ds.remove(row=row)
    assert (status, body.get("cancelled")) == (200, [])
    assert ds.state_of(jid) == SUCCEEDED


def test_dv23_a_job_the_dialog_did_not_show_stops_the_removal(ds):
    ds.registered(BUILD, pool=LINUX)
    row = ds.device()
    jid = ds.running_on(BUILD)
    status, body = ds.remove(row=row)
    assert (status, body.get("code")) == (409, "device_changed")
    assert [j["id"] for j in body["device"]["jobs"]] == [jid]
    assert ds.state_of(jid) == RUNNING
    assert ds.revoked_at(BUILD) is None and ds.marks() == {}
    # 지정한 대기 작업이 새로 생긴 때도 같다
    row = ds.device()
    waiting = ds.put(target=BUILD)
    status, body = ds.remove(row=row)
    assert (status, [j["id"] for j in body["device"]["targeted"]]) == (409, [waiting])
    assert (ds.state_of(jid), ds.state_of(waiting)) == (RUNNING, QUEUED)


def test_dv24_dv25_a_device_being_removed_gets_no_new_job_and_another_one_does(ds):
    ds.registered(BUILD, pool=LINUX, lanes=2)
    ds.registered(OTHER, pool=LINUX)
    ds.running_on(BUILD)
    assert ds.remove()[0] == 202
    waiting = ds.queued_job("alice", preset="lin")
    assert ds.claim(BUILD, 2)[0] == 204
    assert ds.state_of(waiting) == QUEUED
    assert ds.claimed(OTHER) == waiting  # DV25


def test_dv26_a_claim_that_passed_authentication_before_the_removal_gets_nothing(ds):
    ds.registered(BUILD, pool=LINUX)
    token = ds.store.verify_token(ds.tokens[BUILD])
    assert token is not None
    waiting = ds.queued_job("alice", preset="lin")
    claimant = ds.app.claimant_for(BUILD, LINUX, ds.clock.now)
    assert ds.remove()[0] == 200
    for who in (None, claimant):
        got = ds.store.claim(
            1,
            ds.clock.now,
            pool=LINUX,
            worker_name=BUILD,
            claimant=who,
            session_id=ds.session(BUILD),
            claim_seq=1,
            grace_seconds=G,
        )
        assert got is None
    assert ds.state_of(waiting) == QUEUED
    assert ds.count("jobs", "worker_name", BUILD) == 0


def test_dv27_waiting_jobs_that_name_the_device_are_closed_with_it(ds):
    ds.registered(BUILD, pool=LINUX)
    ds.registered(OTHER)
    mine = [ds.put(target=BUILD, state=s) for s in (UPLOADING, QUEUED, SCHEDULED)]
    others = [ds.put(), ds.put(target=OTHER)]
    status, body = ds.remove()
    assert (status, body.get("cancelled")) == (200, mine)
    for jid in mine:
        job = ds.store.get_job(jid)
        assert (job.state, job.summary_code) == (CANCELLED, "cancelled_before_start")
        assert (job.cancelled_by, job.finished_at) == (ADMIN, ds.clock.now)
    assert [ds.state_of(j) for j in others] == [QUEUED, QUEUED]


def test_dv28_jobs_that_name_the_device_during_the_removal_are_closed_at_the_end(ds):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD)
    assert ds.remove()[0] == 202
    late = [ds.put(target=BUILD, state=s) for s in (UPLOADING, QUEUED, SCHEDULED)]
    assert ds.finish(BUILD, jid, "cancelled")[0] == 200
    sub = ds.app.bus.subscribe()
    try:
        ds.tick()
        events = drain(sub)
    finally:
        ds.app.bus.unsubscribe(sub)
    for left in late:
        job = ds.store.get_job(left)
        assert (job.state, job.summary_code) == (CANCELLED, "cancelled_before_start")
        assert job.cancelled_by == ADMIN
    finished = [e.data["job_id"] for e in events if e.kind == KIND_JOB_FINISHED]
    assert sorted(finished) == late  # 마무리가 닫은 작업도 발행한다
    assert ds.revoked_at(BUILD) is not None


def test_dv29_dv30_a_quiet_worker_is_removed_when_the_disconnect_grace_ends(ds):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD)
    ds.clock.advance(TIMEOUT + 1)
    assert ds.remove()[0] == 202
    ds.clock.advance(G - (TIMEOUT + 1) - 1)  # 마지막으로 들은 때부터 G - 1
    ds.tick()
    row = ds.device()
    assert (row["state"], row["closes_in_seconds"]) == ("removing", 1)
    assert ds.state_of(jid) == CANCELLING and ds.revoked_at(BUILD) is None
    # DV30: G 를 넘긴 첫 차례
    ds.clock.advance(2)
    ds.tick()
    job = ds.store.get_job(jid)
    assert (job.state, job.summary_code) == (LOST, "worker_unreachable")
    assert ds.revoked_at(BUILD) == ds.clock.now and BUILD not in ds.devices()


def unconfirmed(ds: DeviceServer, preset: str) -> int:
    """들리는 워커가 취소를 확인하지 않는다. 시한 바로 앞 차례까지 본 뒤 작업 번호를 준다."""
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD, preset=preset)
    ds.clock.advance(1)
    assert ds.remove()[0] == 202
    for _ in range(GRACE + 2 * HEARTBEAT - 1):
        ds.clock.advance(1)
        assert ds.heartbeat(BUILD, jobs=[jid])[0] == 200
        ds.tick()
    assert ds.state_of(jid) == CANCELLING and ds.revoked_at(BUILD) is None
    return jid


def test_dv31_an_unconfirmed_cancel_ends_the_removal_after_its_own_deadline(ds):
    jid = unconfirmed(ds, "lin")
    ds.clock.advance(1)
    ds.tick()
    job = ds.store.get_job(jid)
    assert (job.state, job.summary_code) == (CANCELLED, "cancel_unconfirmed")
    assert ds.revoked_at(BUILD) is not None and BUILD not in ds.devices()


def test_dv32_the_group_hold_of_an_irreversible_job_outlives_the_device(ds):
    jid = unconfirmed(ds, "ship")
    ds.clock.advance(1)
    ds.tick()
    assert BUILD not in ds.devices()
    assert ds.store.hold_of(jid)["released_at"] is None
    assert jid in [h["job_id"] for h in ds.status()["irreversible_holds"]]


def test_dv33_an_open_hold_does_not_stop_the_removal_and_stays_open(ds):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.held_job(BUILD, "ship")
    assert ds.device()["holds"] == [{"job_id": jid, "group": "devices"}]
    assert ds.remove()[0] == 200
    assert ds.store.has_open_hold(jid)


# ── 재시작 · 실패 · 다시 누르기 (§4.6 · §4.7) ────────────────────────────────


def test_dv38_a_removal_goes_on_after_the_server_restarts(ds):
    ds.registered(BUILD, pool=LINUX, lanes=2)
    jid = ds.running_on(BUILD)
    assert ds.remove()[0] == 202
    waiting = ds.queued_job("alice", preset="lin")
    ds.clock.advance(30)
    ds.reboot()
    row = ds.device()
    assert (row["state"], [j["state"] for j in row["jobs"]]) == ("removing", ["cancelling"])
    # 기동 뒤 아직 못 들은 세션에는 취소가 닿지 않았다. 유예는 기동한 때부터 다시 센다(결정 266)
    assert row["closes_in_seconds"] == G
    assert ds.claim(BUILD, 2)[0] == 204 and ds.state_of(waiting) == QUEUED
    assert ds.heartbeat(BUILD, jobs=[jid])[1]["cancel"] == [jid]
    assert ds.device()["closes_in_seconds"] is None
    assert ds.finish(BUILD, jid, "cancelled")[0] == 200
    ds.tick()
    assert ds.revoked_at(BUILD) is not None and BUILD not in ds.devices()


def break_worker_deletes(ds: DeviceServer, name: str) -> None:
    """마무리 트랜잭션의 가운데(토큰 폐기 다음의 행 삭제)에서 진짜 DB 오류를 낸다."""
    ds.store._conn().execute(
        f"CREATE TRIGGER boom BEFORE DELETE ON workers WHEN OLD.name='{name}' "
        "BEGIN SELECT RAISE(ABORT, 'boom'); END"
    )


def test_dv39_a_database_error_in_the_middle_of_the_finish_undoes_all_of_it(ds):
    ds.registered(BUILD, pool=LINUX)
    break_worker_deletes(ds, BUILD)
    status, body = ds.remove()
    assert (status, body.get("state"), body.get("cancelling")) == (202, "removing", [])
    ds.tick()
    assert ds.revoked_at(BUILD) is None and ds.count("workers", "name", BUILD) == 1
    assert list(ds.marks()) == [BUILD]
    ds.store._conn().execute("DROP TRIGGER boom")
    ds.tick()
    assert ds.revoked_at(BUILD) is not None and ds.count("workers", "name", BUILD) == 0
    assert ds.marks() == {}


def test_dv39_one_failing_removal_does_not_hold_up_the_others(ds):
    jobs = {}
    for name in (BUILD, OTHER):  # 실패하는 쪽이 이름 순으로 먼저다
        ds.registered(name, pool=LINUX)
        jobs[name] = ds.running_on(name)
        assert ds.remove(name)[0] == 202
    for name, jid in jobs.items():
        assert ds.finish(name, jid, "cancelled")[0] == 200
    break_worker_deletes(ds, BUILD)
    ds.tick()
    assert list(ds.marks()) == [BUILD] and OTHER not in ds.devices()


def test_dv40_pressing_again_during_the_removal_keeps_the_first_mark(ds):
    ds.tokens["admin2"] = ds.store.add_token("second-admin", admin=True, now=T0)
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD)
    assert ds.remove()[0] == 202
    first = ds.marks()
    assert (first[BUILD]["by"], first[BUILD]["at"]) == (ADMIN, "2026-09-06T12:00:00Z")
    ds.clock.advance(7)
    ds.put(target=BUILD)  # 삭제 중에 새로 온 작업은 다시 누를 때 대조하지 않는다
    body = {"name": BUILD, "connected_at": micros(T0), "jobs": []}
    status, again = ds.post_remove(body, token="admin2")
    assert (status, again.get("cancelling"), again.get("cancelled")) == (202, [jid], [])
    assert ds.marks() == first
    assert ds.store.get_job(jid).cancel.by == ADMIN


def test_dv41_a_removed_device_is_404_and_keeps_its_first_revocation_time(ds):
    ds.registered(BUILD, pool=LINUX)
    row = ds.device()
    assert ds.remove(row=row)[0] == 200
    first = ds.revoked_at(BUILD)
    assert first is not None
    ds.clock.advance(60)
    status, body = ds.remove(row=row)
    assert (status, body.get("code")) == (404, "no_such_device")
    assert ds.revoked_at(BUILD) == first


def test_dv42_admin_and_release_driver_tokens_cannot_be_removed(ds):
    ds.tokens[DRIVER] = ds.store.add_token(DRIVER, now=T0)
    for name in (ADMIN, DRIVER, "nobody"):
        body = {"name": name, "connected_at": micros(T0), "jobs": []}
        status, doc = ds.post_remove(body)
        assert (status, doc.get("code")) == (404, "no_such_device"), name
    for who in ("admin", DRIVER):
        assert ds.store.verify_token(ds.tokens[who]) is not None
    assert ds.marks() == {}


def test_dv43_pairing_again_during_the_removal_voids_the_mark(ds):
    ds.registered(BUILD, pool=LINUX)
    ds.running_on(BUILD)
    assert ds.remove()[0] == 202
    ds.clock.advance(3)
    ds.replaced(BUILD)
    ds.tick()
    assert ds.marks() == {} and ds.revoked_at(BUILD) is None
    assert ds.store.verify_token(ds.tokens[BUILD]) is not None
    assert ds.count("workers", "name", BUILD) == 1


def test_dv44_removing_a_revoked_worker_keeps_the_first_revocation_time(ds):
    ds.registered(BUILD, pool=LINUX)
    assert ds.store.revoke_token(BUILD, ds.clock.now)
    ds.clock.advance(30)
    assert ds.device()["state"] == "revoked"
    assert ds.remove()[0] == 200
    assert ds.count("workers", "name", BUILD) == 0 and ds.revoked_at(BUILD) == T0


# ── client (결정 512) ───────────────────────────────────────────────────────


def test_dv45_removing_a_client_leaves_the_jobs_it_asked_for_running(ds):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.put(by=MBP)
    assert ds.claimed(BUILD) == jid
    assert ds.req("GET", "/api/whoami", token=MBP)[0] == 200
    status, body = ds.remove(MBP)
    assert (status, body.get("state"), body.get("cancelled")) == (200, "removed", [])
    assert ds.state_of(jid) == RUNNING
    assert ds.req("GET", "/api/whoami", token=MBP)[0] == 401
    assert MBP not in ds.devices()


def test_dv119_a_client_is_revoked_in_the_request_and_never_marked(ds):
    begin = getattr(ds.store, "begin_device_removal", None)
    assert begin is not None
    begin(
        MBP,
        connected_at=micros(T0),
        shown=[],
        by=ADMIN,
        now=ds.clock.now,
        grace_seconds=GRACE,
    )
    assert ds.revoked_at(MBP) == ds.clock.now and ds.marks() == {}


# ── 본문 (§4.3) ─────────────────────────────────────────────────────────────


def test_dv46_a_body_of_another_shape_is_400_and_changes_nothing(ds):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD)
    good = ds.body_for(ds.device())
    bad = [
        {**good, "force": True},
        {**good, "jobs": [str(jid)]},
        {**good, "jobs": [jid + 0.5]},
        {**good, "jobs": [True]},
        {**good, "jobs": None},
        {**good, "jobs": {"812": 1}},
        {**good, "name": ""},
        {**good, "name": 7},
        {**good, "name": "build-\ud800"},
        {k: v for k, v in good.items() if k != "jobs"},
        {k: v for k, v in good.items() if k != "name"},
        [good],
        "build-01",
    ]
    for body in bad:
        status, doc = ds.post_remove(body)
        assert (status, doc.get("code")) == (400, "bad_device_request"), body
    for raw in (b"", b"{", b"\xff\xfe", b"[" * 50_000):
        status, doc = ds.req("POST", "/api/devices/remove", token="admin", body=raw)
        assert (status, doc.get("code")) == (400, "bad_device_request"), raw[:4]
    assert ds.marks() == {} and ds.state_of(jid) == RUNNING and ds.revoked_at(BUILD) is None


def test_dv115_connected_at_is_required_in_exactly_the_form_of_the_list(ds):
    ds.registered(BUILD, pool=LINUX)
    good = ds.body_for(ds.device())
    missing = {k: v for k, v in good.items() if k != "connected_at"}
    bad = [missing] + [
        {**good, "connected_at": v}
        for v in (
            None,
            1788696000,
            "2026-09-06T12:00:00Z",
            "2026-09-06T12:00:00.000000+00:00",
            "2026-09-06T12:00:00.000000Z\n",
            "2026-13-06T12:00:00.000000Z",
        )
    ]
    for body in bad:
        status, doc = ds.post_remove(body)
        assert (status, doc.get("code")) == (400, "bad_device_request"), body
    assert ds.revoked_at(BUILD) is None and ds.marks() == {}
    assert ds.post_remove(good)[0] == 200


def test_dv47_the_removed_name_needs_replace_to_be_used_again(ds):
    ds.registered(BUILD, pool=LINUX)
    assert ds.remove()[0] == 200
    status, body = ds.open("worker", name=BUILD, pool=LINUX)
    assert (status, body.get("code")) == (409, "name_taken")
    w = ds.pair_worker(BUILD, name=BUILD, replace=True, pool=LINUX)
    ds.new_process(BUILD)
    ds.proof_registered(w, pool=LINUX)
    assert ds.device()["state"] == "idle" and ds.revoked_at(BUILD) is None


# ── 앞 세션의 작업 (F36) ─────────────────────────────────────────────────────


def test_dv90_dv91_a_job_of_an_earlier_session_waits_for_its_own_grace(ds):
    jid = two_sessions(ds)  # 세션 A 를 마지막으로 들은 지 30초
    assert ds.remove()[0] == 202
    quiet = 30
    while quiet < G - 10:
        ds.clock.advance(30)
        quiet += 30
        assert ds.heartbeat(BUILD, jobs=[])[0] == 200
        ds.tick()
        if quiet == 60:  # DV90: `kill_at + 2H`(20초)를 이미 넘겼다
            assert 30 > GRACE + 2 * HEARTBEAT
        assert ds.device()["state"] == "removing"
        assert ds.state_of(jid) == CANCELLING and ds.revoked_at(BUILD) is None
    # DV91: A 를 마지막으로 들은 때부터 G 를 넘긴 첫 차례
    ds.clock.advance(G - quiet + 1)
    assert ds.heartbeat(BUILD, jobs=[])[0] == 200
    ds.tick()
    job = ds.store.get_job(jid)
    assert (job.state, job.summary_code) == (LOST, "worker_unreachable")
    assert ds.revoked_at(BUILD) is not None and BUILD not in ds.devices()


# ── 교체와 삭제가 겹칠 때 (§4.3 2번 · §4.4) ──────────────────────────────────


def replaced_during_removal(ds: DeviceServer) -> tuple[int, int]:
    """지우는 중에 새 컴퓨터가 같은 이름으로 짝짓고 등록했다. (앞의 작업, 기다리는 작업)."""
    ds.registered(BUILD, pool=LINUX, lanes=2)
    jid = ds.running_on(BUILD)
    waiting = ds.queued_job("alice", preset="lin")
    assert ds.remove()[0] == 202
    ds.clock.advance(1)
    w = ds.pair_worker(BUILD, name=BUILD, replace=True, pool=LINUX)
    ds.new_process(BUILD)
    ds.proof_registered(w, pool=LINUX, lanes=2)
    assert list(ds.marks()) == [BUILD]  # 옛 토큰의 표시가 아직 남아 있다
    return jid, waiting


def test_dv93_a_replaced_device_gets_jobs_before_the_next_janitor_turn(ds):
    _jid, waiting = replaced_during_removal(ds)
    status, body = ds.claim(BUILD, 2)
    assert status == 200, (status, body)
    assert body["job"]["id"] == waiting


def test_dv94_the_list_does_not_call_a_replaced_device_removing(ds):
    replaced_during_removal(ds)
    row = ds.device()
    assert row["removing"] is None and row["state"] == "busy"


def test_dv95_a_removal_of_the_new_token_overwrites_the_old_mark(ds):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD)
    assert ds.remove()[0] == 202
    ds.clock.advance(5)
    ds.replaced(BUILD)
    row = ds.device()
    assert row["connected_at"] == micros(ds.clock.now)
    status, body = ds.remove(row=row)
    assert (status, body.get("cancelling")) == (202, [jid])
    assert ds.marks()[BUILD]["created_at"] == row["connected_at"]
    ds.tick()
    assert ds.revoked_at(BUILD) is None  # 앞의 작업이 아직 안 닫혔다
    ds.clock.advance(G + 1)
    ds.tick()
    assert ds.state_of(jid) == LOST
    assert ds.revoked_at(BUILD) == ds.clock.now and ds.marks() == {}


@pytest.mark.parametrize("name", [BUILD, MBP])
def test_dv112_dv114_a_removal_of_the_token_seen_before_a_replace_is_refused(ds, name):
    kind = "worker" if name == BUILD else "client"
    if kind == "worker":
        ds.registered(BUILD, pool=LINUX)
    row = ds.device(name)
    ds.clock.advance(60)
    ds.replaced(name, kind=kind)
    status, body = ds.remove(row=row)
    assert (status, body.get("code")) == (409, "device_changed")
    assert body["device"]["connected_at"] == micros(ds.clock.now) != row["connected_at"]
    assert ds.store.verify_token(ds.tokens[name]) is not None and ds.marks() == {}


def reconnect_by_exchange(ds: DeviceServer, route: str, kind: str, name: str) -> None:
    """같은 이름을 교체로 다시 연결한다. 저장소를 부르지 않고 기기가 하는 HTTP 교환을 그대로 한다.
    `code` 는 `rcm pair` 의 코드, `knock` 은 「근처 기기」 탭의 연결이다."""
    body: dict[str, Any] = {"name": name, "replace": True}
    if kind == "worker":
        body["pool"] = LINUX
    if route == "code":
        out = ds.paired_by_exchange(kind, name, **body)
    else:
        dev = Device(name, role=kind)
        ready = ready_window(ds, dev, kind, **body)
        status, payload = claim(ds, dev.claim_body(ready["window_id"], kind))
        assert status == 200, payload
        out = json.loads(payload)
    assert out["name"] == name
    ds.tokens[name] = out["token"]


@pytest.mark.parametrize("route", ["code", "knock"])
@pytest.mark.parametrize(("kind", "name"), [("worker", BUILD), ("client", MBP)])
def test_dv112_dv114_a_device_connected_again_by_a_real_exchange_is_not_removed(
    ds, route, kind, name
):
    """다이얼로그가 열린 사이 진짜 교환으로 다시 연결됐다. 먼저 읽은 줄로 보낸 삭제는 거절되고 새
    연결은 그대로다. 409 에 실려 온 줄로 다시 확인하면 지워진다."""
    row = ds.device(name)
    ds.clock.advance(60)
    reconnect_by_exchange(ds, route, kind, name)
    token = ds.tokens[name]
    status, body = ds.remove(row=row)
    assert (status, body.get("code")) == (409, "device_changed"), body
    assert body["device"]["connected_at"] == micros(ds.clock.now) != row["connected_at"]
    assert ds.store.verify_token(token) is not None and ds.marks() == {}
    assert ds.device(name)["connected_at"] == body["device"]["connected_at"]
    status, again = ds.remove(row=body["device"])
    assert status in (200, 202), (status, again)
    ds.tick()
    assert ds.store.verify_token(token) is None
    assert name not in ds.devices()


def test_dv113_a_replace_within_the_same_second_is_another_device(ds):
    ds.replaced(BUILD, now=T0 + timedelta(seconds=0.2))
    row = ds.device()
    ds.replaced(BUILD, now=T0 + timedelta(seconds=0.5))
    status, body = ds.remove(row=row)
    assert (status, body.get("code")) == (409, "device_changed")
    assert ds.store.verify_token(ds.tokens[BUILD]) is not None and ds.marks() == {}


def test_dv124_a_device_connected_on_a_whole_second_can_be_removed(ds):
    ds.registered(BUILD, pool=LINUX)
    row = ds.device()
    assert row["connected_at"].endswith(".000000Z")
    assert ds.remove(row=row)[0] == 200


# ── 발행 · janitor (F42 · §4.6) ─────────────────────────────────────────────


def test_dv116_the_answer_comes_after_the_changed_jobs_were_published(tmp_path):
    s = DeviceServer(tmp_path, lanes=0)
    try:
        s.registered(BUILD, pool=LINUX)
        jid = s.running_on(BUILD)
        waiting = s.put(target=BUILD)
        row = s.device()
        sub = s.app.bus.subscribe()
        try:
            s.app.wake.clear()
            assert s.remove(row=row)[0] == 202
            assert s.app.wake.is_set()
            events = [(e.kind, e.data.get("job_id"), e.data.get("state")) for e in drain(sub)]
        finally:
            s.app.bus.unsubscribe(sub)
        assert (KIND_JOB_CHANGED, jid, "cancelling") in events
        assert (KIND_JOB_FINISHED, waiting, "cancelled") in events
    finally:
        s.close()


class OneTurn:
    """`App.stop` 의 대역 — janitor 고리를 한 바퀴만 돌린다(진짜 5초를 기다리지 않는다)."""

    def __init__(self) -> None:
        self.turns = 0

    def wait(self, _seconds: float) -> bool:
        self.turns += 1
        return self.turns > 1


def test_dv30_the_janitor_loop_judges_lost_jobs_first_and_survives_a_failure(ds, monkeypatch):
    # DV30 은 한 차례 안에서 작업이 `lost` 가 되고 삭제가 끝난다. 그래서 순서를 잠근다
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD)
    assert ds.remove()[0] == 202
    ds.clock.advance(G + 1)
    with monkeypatch.context() as m:
        m.setattr(ds.app, "stop", OneTurn())
        ds.app._janitor_loop()
    assert ds.state_of(jid) == LOST and ds.revoked_at(BUILD) is not None
    # 마무리가 실패해도 janitor 의 다음 일(예약 판정)은 돈다
    turns: list[str] = []

    def boom() -> None:
        raise RuntimeError("boom")

    with monkeypatch.context() as m:
        m.setattr(ds.app, "stop", OneTurn())
        m.setattr(ds.app, "tick_device_removals", boom)
        m.setattr(ds.app, "tick_schedule", lambda: turns.append("schedule"))
        ds.app._janitor_loop()
    assert turns == ["schedule"]
    assert "device removals" in (ds.app.last_error or "")


# ── 풀의 마지막 워커 · 경보 (§4.7 · 결정 511) ─────────────────────────────────


def test_dv34_removing_the_last_worker_of_a_pool_keeps_its_jobs_and_raises_the_alarm(ds):
    ds.registered(BUILD, pool=LINUX)
    waiting = ds.queued_job("alice", preset="lin")
    assert ds.dead_pools() == []
    assert ds.remove()[0] == 200
    assert ds.state_of(waiting) == QUEUED
    assert ds.dead_pools() == [LINUX]
    ds.registered(OTHER, pool=LINUX)
    assert ds.dead_pools() == []


@pytest.mark.parametrize("state", [SCHEDULED, UPLOADING])
def test_dv35_a_scheduled_or_uploading_job_is_enough_for_the_alarm(ds, state):
    ds.registered(BUILD, pool=LINUX)
    assert ds.remove()[0] == 200
    ds.put(state=state)
    assert ds.dead_pools() == [LINUX]


def test_dv36_a_pool_nobody_waits_for_is_not_in_the_alarm(ds):
    ds.registered(BUILD, pool=LINUX)
    done = ds.running_on(BUILD)
    assert ds.finish(BUILD, done, "succeeded", exit_code=0)[0] == 200
    assert ds.remove()[0] == 200
    assert ds.dead_pools() == []


def test_dv99_dv100_jobs_that_do_not_wait_for_the_pool_are_not_in_the_alarm(ds):
    ds.put(preset="anycap", placement=PLACEMENT_CAPABLE)
    assert ds.dead_pools() == []
    ds.registered(BUILD)  # 기본 풀은 로컬 레인이 받으므로 경보와 상관없다
    ds.put(target=BUILD)  # DV100
    assert ds.dead_pools() == []
    ds.put()
    assert ds.dead_pools() == [LINUX]


def test_dv101_the_default_pool_is_in_the_alarm_only_without_local_lanes(tmp_path):
    for lanes, want in ((1, []), (0, ["default"])):
        s = DeviceServer(tmp_path / str(lanes), lanes=lanes)
        try:
            s.put(preset="ok", pool="default")
            assert s.dead_pools() == want, lanes
        finally:
            s.close()


@pytest.mark.parametrize(
    "broken, fixed",
    [
        (
            "ALTER TABLE workers RENAME TO workers_away",
            "ALTER TABLE workers_away RENAME TO workers",
        ),
        (
            "ALTER TABLE jobs RENAME COLUMN target_worker TO target_away",
            "ALTER TABLE jobs RENAME COLUMN target_away TO target_worker",
        ),
    ],
    ids=["workers", "jobs"],
)
def test_dv96_an_unreadable_table_is_null_and_not_an_empty_list(ds, broken, fixed):
    ds.put()
    assert ds.dead_pools() == [LINUX]
    ds.store._conn().execute(broken)
    assert ds.dead_pools() is None  # `dead_pools` 가 HTTP 200 · `ok` 가 그대로인지도 본다
    assert ds.dead_pools() is None
    said = [ln for ln in ds.logs if "pools without workers" in ln]
    assert len(said) == 1 and "OperationalError" in said[0], ds.logs  # 같은 까닭은 한 번만
    ds.store._conn().execute(fixed)
    assert ds.dead_pools() == [LINUX]


# ── `rcm check` 의 pools 행 (§4.7) ───────────────────────────────────────────

UNKNOWN_POOLS = "could not tell which pools have no worker"


def test_dv37_check_fails_and_names_the_pool_without_workers(ds, env, capsys):  # noqa: F811
    env(ds)
    ds.registered(BUILD, pool=LINUX)
    ds.queued_job("alice", preset="lin")
    assert ds.remove()[0] == 200
    code, out = check(capsys)
    assert (code, check_row(out, "pools")) == (1, ("FAIL", "default (1 lane) · linux (no workers)"))


def test_dv37_check_does_not_name_the_default_pool_twice(tmp_path, env, capsys):  # noqa: F811
    s = DeviceServer(tmp_path, lanes=0)
    try:
        env(s)
        s.put(preset="ok", pool="default")
        assert s.dead_pools() == ["default"]
        code, out = check(capsys)
        assert (code, check_row(out, "pools")) == (
            1,
            ("FAIL", "default (no local lanes, no workers)"),
        )
    finally:
        s.close()


def health_with(ds: DeviceServer, monkeypatch, change) -> None:
    """진짜 health 본문에서 `pools_without_workers` 만 바꾼다."""
    real = ds.app.health

    def changed():
        status, body = real()
        change(body)
        return status, body

    monkeypatch.setattr(ds.app, "health", changed)


@pytest.mark.parametrize("value", [None, "linux", {"linux": 1}, 0])
def test_dv97_check_fails_when_the_server_could_not_tell(ds, env, capsys, monkeypatch, value):  # noqa: F811
    env(ds)
    ds.registered(BUILD, pool=LINUX)
    health_with(ds, monkeypatch, lambda body: body.update(pools_without_workers=value))
    code, out = check(capsys)
    detail = f"default (1 lane) · linux ({BUILD}/1 idle) — {UNKNOWN_POOLS}"
    assert (code, check_row(out, "pools")) == (1, ("FAIL", detail))


def test_dv98_check_takes_a_missing_key_of_an_old_server_as_no_alarm(ds, env, capsys, monkeypatch):  # noqa: F811
    env(ds)
    ds.registered(BUILD, pool=LINUX)
    health_with(ds, monkeypatch, lambda body: body.pop("pools_without_workers"))
    _code, out = check(capsys)
    assert check_row(out, "pools") == ("ok", f"default (1 lane) · linux ({BUILD}/1 idle)")


def test_dv111_check_fails_when_the_health_request_for_the_row_fails(ds, env, capsys, monkeypatch):  # noqa: F811
    """`server.workers[]` 로 대신 판정하지 않는다 — 거기서는 워커 행이 없는 풀이 보이지 않는다."""
    env(ds)
    ds.registered(BUILD, pool=LINUX)
    real, calls = ds.app.health, []

    def second_fails():
        calls.append(1)
        if len(calls) > 1:  # 첫 요청은 `server` 행의 것이다
            raise RuntimeError("boom")
        return real()

    monkeypatch.setattr(ds.app, "health", second_fails)
    code, out = check(capsys)
    assert len(calls) == 2
    status, detail = check_row(out, "pools")
    assert (code, status) == (1, "FAIL") and detail.endswith(f"— {UNKNOWN_POOLS}")


# ── 삭제와 겹친 요청 (PR #357 의 엣지 점검) ──────────────────────────────────
#
# 겹치는 순서는 두 단계 사이의 함수를 감싸 그 안에서 삭제나 등록을 부른다. 잠들지 않는다.

CHECK_PRESETS = [
    *DEVICE_PRESETS,
    sh("simcheck", "echo check", pool=LINUX, source_modes=["git_ref"], repo="app"),
    sh("scenario", "echo qa", pool=LINUX, checks=["simcheck"]),
]
SOME_SHA = "0" * 40  # 감싼 `resolve_ref` 의 답 — 원격을 부르지 않는다


@pytest.fixture
def checked(tmp_path):
    """점검이 필요한 워커 `build-01` 이 있는 서버 — 스위퍼는 시험이 부른다."""
    s = DeviceServer(tmp_path, presets=CHECK_PRESETS)
    try:
        facts = {"missing_tools": [], "workspace_tools": [], "missing_passthrough": []}
        report = {
            "generation": s.registered(BUILD, pool=LINUX)["generation"],
            "host_key": f"worker:{BUILD}",
            "accept_any": True,
            "fingerprint": {},
            "presets": {"scenario": facts, "simcheck": facts},
        }
        status, body = s.req("POST", "/worker/capabilities", token=BUILD, json_body=report)
        assert status == 200, body
        yield s
    finally:
        s.close()


def removed_while_the_ref_is_resolved(ds: DeviceServer, monkeypatch) -> list[int]:
    """ref 를 푸는 몇 초 사이에 관리자가 그 기기를 지웠다."""
    answers: list[int] = []

    def resolve(*_a: Any, **_kw: Any) -> str:
        if not answers:
            answers.append(ds.remove()[0])
        return SOME_SHA

    monkeypatch.setattr(server_mod, "resolve_ref", resolve)
    return answers


def job_rows(ds: DeviceServer) -> int:
    return ds.store._conn().execute("SELECT count(*) FROM jobs").fetchone()[0]


def test_edge1_a_check_is_not_created_for_a_worker_removed_meanwhile(checked, monkeypatch):
    answers = removed_while_the_ref_is_resolved(checked, monkeypatch)
    assert checked.app.sweep_checks() == []
    assert answers == [200] and job_rows(checked) == 0
    # ref 는 풀렸다 — 점검 칸에 「ref 를 못 풀었다」를 남기지 않는다
    assert checked.app._check_errors == {}


def test_edge1_the_wrong_cause_of_an_earlier_sweep_is_dropped_too(checked, monkeypatch):
    def no_ref(*_a: Any, **_kw: Any) -> str:
        raise RuntimeError("no such ref")

    monkeypatch.setattr(server_mod, "resolve_ref", no_ref)
    assert checked.app.sweep_checks() == []
    assert checked.app._check_errors == {(BUILD, "simcheck"): "ref_unresolved"}
    removed_while_the_ref_is_resolved(checked, monkeypatch)
    assert checked.app.sweep_checks() == []
    assert checked.app._check_errors == {}


def test_edge1_a_recheck_of_a_worker_removed_meanwhile_creates_nothing(checked, monkeypatch):
    answers = removed_while_the_ref_is_resolved(checked, monkeypatch)
    status, body = checked.req(
        "POST", f"/machines/{BUILD}/recheck", token="admin", json_body={"checks": ["simcheck"]}
    )
    assert answers == [200] and job_rows(checked) == 0
    item = {"preset": "simcheck", "job_id": None, "error_code": "not_submitted"}
    assert (status, body) == (200, {"jobs": [item], "skipped": []})


def test_edge1_a_submission_that_names_a_worker_removed_meanwhile_is_400(checked, monkeypatch):
    body = {
        "preset": "simcheck",
        "inputs": {},
        "source": {"mode": "git_ref", "ref": "main"},
        "machine": BUILD,
        "join": False,
    }
    answers = removed_while_the_ref_is_resolved(checked, monkeypatch)
    raced = checked.req("POST", "/jobs", token="alice", json_body=body)
    assert answers == [200] and job_rows(checked) == 0, raced
    # 모르는 머신을 지정했을 때와 같은 답이다
    assert raced == checked.req("POST", "/jobs", token="alice", json_body=body)
    assert raced[0] == 400 and "unknown machine" in raced[1]["error"]


def test_edge1_a_job_for_the_local_lanes_needs_no_worker_row(ds):
    assert ds.state_of(ds.put(preset="ok", pool="default", target="@local")) == QUEUED


def once_before(monkeypatch, obj: Any, name: str, meanwhile) -> None:
    """`obj.name` 이 처음 불릴 때 그 바로 앞에 `meanwhile` 을 끼워 넣는다."""
    real, done = getattr(obj, name), []

    def wrapped(*a: Any, **kw: Any) -> Any:
        if not done:
            done.append(1)
            meanwhile()
        return real(*a, **kw)

    monkeypatch.setattr(obj, name, wrapped)


def gone_rows(ds: DeviceServer) -> tuple[int, int]:
    return ds.count("workers", "name", BUILD), ds.count("worker_sessions", "worker_name", BUILD)


@pytest.mark.parametrize("step", ["open_session", "register_worker"])
def test_edge2_a_registration_that_lands_after_the_removal_brings_nothing_back(
    ds, monkeypatch, step
):
    """인증을 지난 등록이 삭제의 마무리 뒤에 DB 에 닿았다. 새 프로세스의 등록(`open_session`)과 같은
    프로세스의 재등록(`register_worker`) 둘 다 본다."""
    ds.registered(BUILD, pool=LINUX)
    if step == "open_session":
        ds.new_process(BUILD)
    answers: list[int] = []
    once_before(monkeypatch, ds.store, step, lambda: answers.append(ds.remove()[0]))
    raced = ds.register(BUILD, pool=LINUX)
    assert answers == [200]
    assert gone_rows(ds) == (0, 0) and BUILD not in ds.devices()
    assert raced[0] == 401
    assert raced == ds.register(BUILD, pool=LINUX)  # 폐기된 토큰이 받는 답과 같다


def test_edge2_a_removal_right_after_the_registration_is_a_401_and_no_server_error(ds, monkeypatch):
    ds.registered(BUILD, pool=LINUX)
    ds.new_process(BUILD)
    once_before(monkeypatch, ds.app, "_hear", lambda: ds.remove())  # 세션 행을 커밋한 다음이다
    assert ds.register(BUILD, pool=LINUX)[0] == 401
    assert gone_rows(ds) == (0, 0) and ds.app.last_error is None


def test_edge2_a_paired_worker_gets_the_proof_that_it_was_removed(ds, monkeypatch):
    """짝지은 워커는 거절 MAC 이 달린 401 을 받아야 스스로 멈춘다. 겹친 등록의 401 에도 달린다."""
    w = ds.pair_worker(BUILD, name=BUILD, replace=True, pool=LINUX)
    ds.proof_registered(w, pool=LINUX)
    session, nonce = ds.session(BUILD), secrets.token_hex(32)
    body = ds.register_body(session, pool=LINUX, pair_proof=ds.proof(w, session))
    once_before(monkeypatch, ds.store, "register_worker", lambda: ds.remove())
    status, doc, sent = ds.post_register(w["token"], body, nonce)
    assert status == 401, doc
    want = want_reject(ds, w["pair_id"], "POST", "/worker/register", 401, "", "", nonce, sent)
    assert doc["pair_reject_mac"] == want


def connected_again(ds: DeviceServer) -> None:
    """관리자가 그 기기를 지웠고 새 컴퓨터가 같은 이름으로 짝짓고 등록했다."""
    assert ds.remove()[0] == 200
    ds.clock.advance(1)
    w = ds.pair_worker(BUILD, name=BUILD, replace=True, pool=LINUX)
    ds.new_process(BUILD)
    ds.proof_registered(w, pool=LINUX)


def test_edge2_a_late_registration_does_not_fence_the_device_connected_again(ds, monkeypatch):
    ds.registered(BUILD, pool=LINUX)
    ds.new_process(BUILD)
    once_before(monkeypatch, ds.store, "open_session", lambda: connected_again(ds))
    assert ds.register(BUILD, pool=LINUX)[0] == 401
    assert gone_rows(ds) == (1, 1)
    assert ds.heartbeat(BUILD, jobs=[])[0] == 200  # 새 컴퓨터의 세션이 그대로 현재다


def revoked(ds: DeviceServer) -> None:
    assert ds.store.revoke_token(BUILD, ds.clock.now)


@pytest.mark.parametrize("meanwhile", [revoked, connected_again])
def test_edge2_a_claim_in_flight_gets_no_job_once_its_token_is_gone(ds, monkeypatch, meanwhile):
    """인증을 지난 claim 이 받은 작업은 그 워커가 보고할 수 없어 `lost` 로 닫힌다."""
    ds.registered(BUILD, pool=LINUX)
    waiting = ds.queued_job("alice", preset="lin")
    once_before(monkeypatch, ds.app, "admit", lambda: meanwhile(ds))
    assert ds.claim(BUILD)[0] == 204
    assert ds.state_of(waiting) == QUEUED
    assert ds.claim(BUILD)[0] == {revoked: 401, connected_again: 200}[meanwhile]


def test_edge2_a_claim_in_flight_gets_no_job_once_its_worker_row_is_gone(ds, monkeypatch):
    """토큰은 유효한데 행만 없어진 경우(결정 505) — 오래 조용한 워커의 정리와 겹쳤다."""
    ds.registered(BUILD, pool=LINUX)
    waiting: list[int] = []

    def forgotten() -> None:
        assert ds.store.forget_workers(ds.clock.now + timedelta(seconds=1)) == [BUILD]
        waiting.append(ds.put())

    once_before(monkeypatch, ds.app, "admit", forgotten)
    assert ds.claim(BUILD)[0] == 204
    assert [ds.state_of(j) for j in waiting] == [QUEUED]
    assert ds.claim(BUILD)[1]["code"] == "not_registered"


# 요청의 시작과 그 요청 안의 마무리 사이에 끼어든 일


def janitor_first(ds: DeviceServer) -> None:
    ds.app.tick_device_removals()


def paired_first(ds: DeviceServer) -> None:
    ds.clock.advance(1)
    ds.replaced(BUILD)


def janitor_then_paired(ds: DeviceServer) -> None:
    janitor_first(ds)
    paired_first(ds)


@pytest.mark.parametrize("meanwhile", [paired_first, janitor_then_paired])
def test_edge3_a_removal_overtaken_by_a_new_pairing_answers_with_the_new_device(
    ds, monkeypatch, meanwhile
):
    """아무것도 지워지고 있지 않은데 202 「지우는 중」을 답하지 않는다(§4.3 의 409)."""
    ds.registered(BUILD, pool=LINUX)
    row = ds.device()
    once_before(monkeypatch, ds.store, "finish_device_removal", lambda: meanwhile(ds))
    status, body = ds.remove(row=row)
    assert (status, body.get("code")) == (409, "device_changed"), body
    assert body["device"] == ds.device()
    assert body["device"]["connected_at"] == micros(ds.clock.now) != row["connected_at"]
    assert ds.marks() == {} and ds.revoked_at(BUILD) is None


@pytest.mark.parametrize("meanwhile", [paired_first, janitor_then_paired])
def test_edge3_a_removal_overtaken_after_it_cancelled_jobs_does_not_say_nothing_changed(
    ds, monkeypatch, meanwhile
):
    """첫 단계가 앞 연결의 작업을 취소한 다음 같은 이름이 다시 연결됐다. 새 연결은 그대로이고 앞
    연결의 작업은 취소됐다. 글이 그 둘을 말한다. 첫 단계 전에 막힌 409 의 글은 그대로다."""
    ds.registered(BUILD, pool=LINUX)
    running, waiting = ds.running_on(BUILD), ds.put(target=BUILD)
    row = ds.device()
    once_before(monkeypatch, ds.store, "finish_device_removal", lambda: meanwhile(ds))
    status, body = ds.remove(row=row)
    assert (status, body.get("code")) == (409, "device_changed"), body
    assert set(body) == {"error", "code", "device"}
    assert (ds.state_of(running), ds.state_of(waiting)) == (CANCELLING, CANCELLED)
    assert ds.marks() == {} and ds.revoked_at(BUILD) is None
    assert body["device"]["connected_at"] != row["connected_at"]
    assert "nothing" not in body["error"]
    assert "connected again" in body["error"] and "was not removed" in body["error"]
    assert "may already be cancelled" in body["error"]
    # 같은 본문을 다시 보내면 첫 단계에서 막힌다 — 이때는 정말 아무것도 바뀌지 않는다
    before = ds.store.get_job(running), ds.store.get_job(waiting), ds.device()
    status, body = ds.remove(row=row)
    assert (status, body.get("code")) == (409, "device_changed"), body
    assert body["error"] == "the device changed since it was shown, nothing was removed"
    assert (ds.store.get_job(running), ds.store.get_job(waiting), ds.device()) == before


def test_edge3_a_removal_the_janitor_finished_first_answers_removed(ds, monkeypatch):
    ds.registered(BUILD, pool=LINUX)
    once_before(monkeypatch, ds.store, "finish_device_removal", lambda: janitor_first(ds))
    status, body = ds.remove()
    assert (status, body.get("state")) == (200, "removed")
    assert BUILD not in ds.devices()


def test_edge3_a_failed_finish_of_a_device_already_gone_answers_removed(ds, monkeypatch):
    """janitor 가 먼저 끝냈고 이 요청의 마무리는 DB 오류로 실패했다."""
    ds.registered(BUILD, pool=LINUX)
    real = ds.store.finish_device_removal

    def finish(name: str, now_fn: Any) -> Any:
        real(name, now_fn)
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(ds.store, "finish_device_removal", finish)
    status, body = ds.remove()
    assert (status, body.get("state")) == (200, "removed")


# 본문과 저장소의 오류


def test_edge4_a_job_number_with_too_many_digits_is_400(ds):
    """파이썬은 4300자리가 넘는 정수를 `JSONDecodeError` 가 아닌 `ValueError` 로 거절한다."""
    ds.registered(BUILD, pool=LINUX)
    head = json.dumps(ds.body_for(ds.device())).removesuffix("[]}")
    raw = f"{head}[{'1' * 5000}]}}".encode()
    status, doc = ds.req("POST", "/api/devices/remove", token="admin", body=raw)
    assert (status, doc.get("code")) == (400, "bad_device_request")
    assert ds.marks() == {} and ds.revoked_at(BUILD) is None


def broken_begin(ds: DeviceServer, monkeypatch, message: str) -> None:
    def begin(*_a: Any, **_kw: Any) -> Any:
        raise sqlite3.OperationalError(message)

    monkeypatch.setattr(ds.store, "begin_device_removal", begin)


def test_edge5_a_removal_on_a_busy_database_is_503_like_a_claim(ds, monkeypatch):
    ds.registered(BUILD, pool=LINUX)
    body = ds.body_for(ds.device())
    broken_begin(ds, monkeypatch, "database is locked")
    status, headers, raw = ds.req(
        "POST", "/api/devices/remove", token="admin", json_body=body, raw=True
    )
    doc = json.loads(raw)
    assert (status, doc.get("code"), doc.get("retry_after")) == (503, "database_busy", 1)
    assert headers.get("Retry-After") == "1"
    assert ds.app.last_error is None  # 서버 결함이 아니다


def test_edge5_a_broken_database_is_not_called_busy(ds, monkeypatch):
    ds.registered(BUILD, pool=LINUX)
    body = ds.body_for(ds.device())
    broken_begin(ds, monkeypatch, "no such table: server_state")
    assert ds.post_remove(body)[0] == 500


def test_edge6_a_removal_that_keeps_failing_is_logged_once_per_cause(ds):
    def said() -> list[str]:
        return [line for line in ds.logs if "device removal" in line]

    def break_with(message: str) -> None:
        ds.store._conn().execute("DROP TRIGGER IF EXISTS boom")
        ds.store._conn().execute(
            "CREATE TRIGGER boom BEFORE DELETE ON workers "
            f"BEGIN SELECT RAISE(ABORT, '{message}'); END"
        )

    ds.registered(BUILD, pool=LINUX)
    break_with("boom")
    assert ds.remove()[0] == 202
    assert len(said()) == 1 and "boom" in said()[0]
    ds.app.record_error("something else")
    for _ in range(3):
        ds.tick()
    assert len(said()) == 1  # 5초마다 같은 줄을 쌓지 않는다
    assert ds.app.last_error == "something else"  # 다른 오류를 덮지 않는다
    break_with("bang")  # 까닭이 바뀌면 다시 적는다
    ds.tick()
    ds.tick()
    assert len(said()) == 2 and "bang" in said()[1]
    # 성공하면 잊는다 — 같은 이름의 다음 삭제가 같은 까닭으로 실패하면 다시 적는다
    ds.store._conn().execute("DROP TRIGGER boom")
    ds.tick()
    assert BUILD not in ds.devices()
    ds.clock.advance(1)
    w = ds.pair_worker(BUILD, name=BUILD, replace=True, pool=LINUX)
    ds.new_process(BUILD)
    ds.proof_registered(w, pool=LINUX)
    break_with("bang")
    assert ds.remove()[0] == 202
    assert len(said()) == 3


# ── 처음부터 맞던 동작을 잠근다 (PR #357 의 엣지 점검) ───────────────────────


def test_edge8_a_worker_that_never_returns_after_a_restart_is_removed_when_its_grace_ends(ds):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD)
    assert ds.remove()[0] == 202
    ds.clock.advance(100)
    ds.reboot()
    ds.clock.advance(G)  # 유예는 기동한 때부터 다시 센다(결정 266)
    ds.tick()
    assert ds.device()["state"] == "removing" and ds.state_of(jid) == CANCELLING
    ds.clock.advance(1)
    ds.tick()
    job = ds.store.get_job(jid)
    assert (job.state, job.summary_code) == (LOST, "worker_unreachable")
    assert ds.revoked_at(BUILD) == ds.clock.now and BUILD not in ds.devices()


def test_edge8_a_job_that_succeeds_after_the_cancel_went_out_keeps_its_result(ds):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD)
    assert ds.remove()[0] == 202
    assert ds.heartbeat(BUILD, jobs=[jid])[1]["cancel"] == [jid]
    assert ds.finish(BUILD, jid, "succeeded", exit_code=0)[0] == 200
    ds.tick()
    assert ds.state_of(jid) == SUCCEEDED
    assert ds.revoked_at(BUILD) is not None and BUILD not in ds.devices()


def test_edge8_a_job_with_a_retry_policy_gets_no_next_attempt_on_the_device(ds):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.put(target=BUILD, retry=RetryPolicy(75, 60, 3))
    assert ds.claimed(BUILD) == jid
    assert ds.remove()[0] == 202
    assert ds.finish(BUILD, jid, "failed", exit_code=75)[0] == 200
    assert ds.state_of(jid) == CANCELLED
    ds.tick()
    assert BUILD not in ds.devices()
    assert job_rows(ds) == 1  # 다음 시도를 만들지 않았다


def test_edge8_a_next_attempt_that_already_waits_for_the_device_is_closed_with_it(ds):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.put(target=BUILD, retry=RetryPolicy(75, 60, 3))
    assert ds.claimed(BUILD) == jid
    assert ds.finish(BUILD, jid, "failed", exit_code=75)[0] == 200
    (nxt,) = [j["id"] for j in ds.device()["targeted"]]
    status, body = ds.remove()
    assert (status, body["cancelled"]) == (200, [nxt])
    assert ds.state_of(nxt) == CANCELLED and job_rows(ds) == 2


def test_edge8_a_removal_goes_through_while_the_server_is_paused(ds):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD)
    waiting = ds.put()
    assert ds.req("POST", "/pause", token="admin", json_body={})[0] == 200
    assert ds.remove()[0] == 202
    assert ds.heartbeat(BUILD, jobs=[jid])[1]["cancel"] == [jid]
    assert ds.finish(BUILD, jid, "cancelled")[0] == 200
    ds.tick()
    assert ds.state_of(jid) == CANCELLED and BUILD not in ds.devices()
    assert ds.store.get_paused() is not None and ds.state_of(waiting) == QUEUED


def test_edge8_a_revoked_worker_with_a_running_job_is_removed_when_the_grace_ends(ds):
    """토큰이 먼저 폐기돼 취소가 닿지 않는다. 폐기 시각은 처음 것을 지킨다."""
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD)
    assert ds.store.revoke_token(BUILD, ds.clock.now)
    ds.clock.advance(30)
    assert ds.device()["closes_in_seconds"] == G - 30
    status, body = ds.remove()
    assert (status, body["cancelling"]) == (202, [jid])
    assert ds.device()["state"] == "removing"
    ds.clock.advance(G - 30)
    ds.tick()
    assert ds.state_of(jid) == CANCELLING and BUILD in ds.devices()
    ds.clock.advance(1)
    ds.tick()
    assert ds.state_of(jid) == LOST and BUILD not in ds.devices()
    assert ds.revoked_at(BUILD) == T0


def test_edge8_a_reload_that_only_changes_the_grace_is_refused_and_keeps_the_promise(
    ds, monkeypatch
):
    ds.registered(BUILD, pool=LINUX)
    jid = ds.running_on(BUILD)
    ds.clock.advance(TIMEOUT + 1)
    assert ds.remove()[0] == 202
    promised = ds.device()["closes_in_seconds"]
    assert promised == G - (TIMEOUT + 1)

    def edit(fresh: Any) -> None:
        fresh.server.disconnect_grace_seconds = 300

    with pytest.raises(ApiError) as e:
        _reload_with(ds, monkeypatch, edit)
    assert e.value.status == 409
    assert ds.device()["closes_in_seconds"] == promised
    ds.clock.advance(promised)
    ds.tick()
    assert ds.state_of(jid) == CANCELLING
    ds.clock.advance(1)
    ds.tick()
    assert ds.state_of(jid) == LOST and BUILD not in ds.devices()
