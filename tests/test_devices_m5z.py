"""M5z PR1 — 연결된 기기 목록과 기기 삭제의 서버(docs/m5z-workplan.md §4.1~§4.7 · §7.1 의 DV 행).

서버는 in-process HTTP(`test_pairing_pool.PoolServer`)다. 시계는 손으로 밀고 janitor 는 시험이
부른다(`tick`). 진짜 sleep 도 벽시계 시한도 없다. 토큰 · 세션 · `pair_id` 는 실행 중에 만든다.
"""

from __future__ import annotations

import base64
import json
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor.core.admission import Hold
from remote_ci_monitor.core.model import (
    LOST,
    PLACEMENT_CAPABLE,
    PLACEMENT_POOL,
    QUEUED,
    RUNNING,
    SCHEDULED,
    UPLOADING,
    Requester,
    Source,
)
from test_pairing_pool import PoolServer
from test_pairing_server import fresh_pair_id
from test_server import sh
from test_worker_api import T0, TIMEOUT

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
