"""M7 PR4 — 양보: 묻는 컴퓨터가 더 빨리 끝낼 다른 컴퓨터에 잡을 넘긴다(명세 `docs/m7-workplan.md`
§4.4 · §7.1 의 PK18 · PK19 · PK21 · PK25 · PK30 · PK31 · PK33 · PK34 · PK35 · PK36 · PK53 · PK54 ·
PK56 ·
PK58 · PK59 · PK63 · PK65 · PK73 · PK99).

세 층이다. 순수 층은 계획 `make_plan` 에 첫 양보 시각을 넣고 `claim_gate` 가 「이 컴퓨터가 집어도
되는
잡 번호」를 내는 것을 본다(시계는 손으로 민다). 저장소 층은 `Claimant.choosy` · `open_ids` 가 고르는
SQL 의 셋째 갈래에만 걸리는지 본다. 서버 층은 시험 서버(`M5nServer`)와 가짜 워커로 claim 이 같은
규칙을
따르는지 본다. 모든 시간은 주입한 시계로 민다 — 실제로 자지 않는다.
"""

from __future__ import annotations

import json
from datetime import timedelta
from typing import Any

import pytest

from jobfactory import NOW as JF_NOW
from jobfactory import PRESETS as JF_PRESETS
from remote_ci_monitor.core import model
from remote_ci_monitor.core import queue as q
from remote_ci_monitor.core import routing as r
from remote_ci_monitor.core.model import QUEUED, Requester, Source
from remote_ci_monitor.store import Claimant
from test_routing_m7 import (
    A_HOST,
    B_HOST,
    B_WORKER,
    BUSY,
    OK,
    capable,
    cpu_sample,
    med,
    run_queue,
    wi,
)
from test_server_m5n import HOST_B, HOST_C, PRESETS, M5nServer

# ── 순수: 계획 + 문 ────────────────────────────────────────────────────────────

C_HOST, C_WORKER = "hC", "mac-03"
HM = {A_HOST: {"gate:full": med(900)}, B_HOST: {"gate:full": med(300)}}
CHOOSY = frozenset({"gate"})
FRESH = {(B_WORKER, 1): r.LaneFacts(asked_age=1.0), (C_WORKER, 1): r.LaneFacts(asked_age=1.0)}
BOTH_OK = {A_HOST: OK, B_HOST: OK, C_HOST: OK}


def world(jobs, hm=None, *, workers=None):
    """묻는 컴퓨터 A(로컬 레인)와 B · C(원격). 큐 계산은 한 번 — 시각은 `JF_NOW` 기준이다."""
    workers = workers or [wi(None, A_HOST), wi(B_WORKER, B_HOST)]
    allowed = frozenset({w.worker for w in workers})
    rows = run_queue(
        jobs,
        workers,
        host_medians=hm or HM,
        placement=lambda j: q.Placement(workers=allowed),
    )
    return list(rows.values())


def ask(rows, host, clock, t, *, cpu=None, lanes=None, choosy=CHOOSY, yield_seconds=300.0):
    """`t` 초 뒤에 `host` 가 묻는다. 단조 시계도 같은 만큼 흐른다."""
    now = JF_NOW + timedelta(seconds=t)
    mono = 1000.0 + t
    plan = r.make_plan(
        rows,
        presets=JF_PRESETS,
        now=now,
        cpu=cpu or {A_HOST: OK, B_HOST: OK},
        lanes=FRESH if lanes is None else lanes,
        yield_seconds_of=lambda _preset: yield_seconds,
        first_yield=clock.first_yield_fn(now, mono),
    )
    return r.claim_gate(rows, plan, choosy=choosy, host=host, clock=clock, mono=mono)


def test_pk19_a_yield_lasts_three_hundred_seconds_even_when_the_target_and_the_estimate_change():
    """PK19 — 양보 상대가 살아 있고 예상이 계속 바뀌고 새 잡이 계속 온다. `yield_seconds = 300`: 첫
    양보 뒤 299초까지 묻는 컴퓨터는 그 잡을 못 집고 301초의 물음에서 집는다."""
    clock = r.YieldClock()
    first = ask(world([capable(1)]), A_HOST, clock, 0)
    assert (first.open_ids, first.yielding) == ((), (1,))
    # 100초째: 상대가 B 에서 C 로 바뀌고 새 잡이 하나 더 온다 — 처음 시각은 그대로다
    two = [wi(None, A_HOST), wi(B_WORKER, B_HOST), wi(C_WORKER, C_HOST)]
    hm = {**HM, B_HOST: {"gate:full": med(700)}, C_HOST: {"gate:full": med(200)}}
    mid = ask(world([capable(1), capable(2)], hm, workers=two), A_HOST, clock, 100, cpu=BOTH_OK)
    assert mid.open_ids == () and set(mid.yielding) == {1, 2}
    late = ask(world([capable(1)], hm, workers=two), A_HOST, clock, 299, cpu=BOTH_OK)
    assert late.open_ids == ()
    over = ask(world([capable(1)], hm, workers=two), A_HOST, clock, 301, cpu=BOTH_OK)
    assert over.open_ids == (1,)


def test_pk19_the_first_yield_belongs_to_the_job_and_dies_with_it():
    clock = r.YieldClock()
    ask(world([capable(1)]), A_HOST, clock, 0)
    assert clock.first_at(1) == 1000.0
    assert clock.first_at(2) is None  # 양보한 적 없는 잡
    clock.prune({2, 3})  # 큐에서 없어진 잡의 시각은 지운다
    assert clock.first_at(1) is None
    clock.note_yield(1, 5000.0, B_HOST)
    clock.forget(1)
    assert clock.first_at(1) is None


def test_pk59_a_job_that_a_submission_joins_keeps_its_first_yield():
    """PK59 — 양보되는 잡에 같은 커밋의 제출이 200초째에 합류한다: 집히는 상한은 첫 양보 + 300초
    그대로다(합류는 시계를 만지지 않는다)."""
    clock = r.YieldClock()
    rows = world([capable(1)])
    ask(rows, A_HOST, clock, 0)
    assert ask(rows, A_HOST, clock, 200).open_ids == ()  # 이 사이에 제출이 합류한다
    assert clock.first_at(1) == 1000.0
    assert ask(rows, A_HOST, clock, 299).open_ids == ()
    assert ask(rows, A_HOST, clock, 301).open_ids == (1,)


def test_pk21_a_target_lane_that_stopped_asking_is_a_target_for_nine_seconds_not_eleven():
    """PK21 — 양보 상대의 레인이 비었지만 워커가 드레인 중이라 11초째 묻지 않는다: 묻는 컴퓨터가
    그 잡을 집는다. 9초째에는 아직 안 집는다."""
    rows = world([capable(1)])
    nine = {(B_WORKER, 1): r.LaneFacts(asked_age=9.0, idle_age=30.0)}
    eleven = {(B_WORKER, 1): r.LaneFacts(asked_age=11.0, idle_age=30.0)}
    assert ask(rows, A_HOST, r.YieldClock(), 0, lanes=nine).open_ids == ()
    assert ask(rows, A_HOST, r.YieldClock(), 0, lanes=eleven).open_ids == (1,)


def test_pk25_the_idle_slow_computer_waits_and_the_other_computer_takes_it_when_its_lane_frees():
    """PK25 — 노는 컴퓨터의 실측은 60분, 묻는 잡의 다른 컴퓨터 레인은 5분 뒤에 비고 실측은
    10분이다. `yield_seconds = 300`: 노는 컴퓨터는 집지 않고 다른 컴퓨터의 레인이 비면 그쪽이
    집는다."""
    hm = {A_HOST: {"gate:full": med(3600)}, B_HOST: {"gate:full": med(600)}}
    running = [wi(None, A_HOST), wi(B_WORKER, B_HOST, state="busy", job_id=9)]
    busy = capable(9, state="running", started_min=0, lane=1, worker_name=B_WORKER)
    clock = r.YieldClock()
    rows = world([busy, capable(1)], {**hm, B_HOST: {"gate:full": med(300)}}, workers=running)
    mine = ask(rows, A_HOST, clock, 0)
    assert mine.open_ids == () and mine.yielding == (1,)
    # 5분 뒤 B 의 레인이 비었다 — B 가 묻는다. B 가 먼저 끝내므로 B 가 집는다
    free = world([capable(1)], hm)
    theirs = ask(free, B_HOST, clock, 300)
    assert theirs.open_ids == (1,)


def test_pk31_a_busy_computer_does_not_take_the_job_the_idle_one_does():
    """PK31 — 대기와 실측이 같고 두 컴퓨터 모두 레인이 빈다. 묻는 쪽의 CPU 는 95, 다른 쪽은 10 이다:
    바쁜 쪽은 집지 않고 다른 쪽이 집는다."""
    same = {A_HOST: {"gate:full": med(600)}, B_HOST: {"gate:full": med(600)}}
    rows = world([capable(1)], same)
    cpu = {A_HOST: BUSY, B_HOST: OK}
    assert ask(rows, A_HOST, r.YieldClock(), 0, cpu=cpu).open_ids == ()
    assert ask(rows, B_HOST, r.YieldClock(), 0, cpu=cpu).open_ids == (1,)


def test_pk33_a_lane_held_by_load_is_not_part_of_the_other_computers_estimate():
    """PK33 — 다른 컴퓨터의 레인 2 가 부하로 막혔고(`held`) 레인 1 은 오래 걸리는 잡을 돈다: 막힌
    레인은 그 컴퓨터의 예상 끝에 안 들어간다. 양보하지 않는다."""
    hm = {A_HOST: {"gate:full": med(900)}, B_HOST: {"gate:full": med(2000)}}
    workers = [
        wi(None, A_HOST),
        wi(B_WORKER, B_HOST, lane=1, state="busy", job_id=9),
        wi(B_WORKER, B_HOST, lane=2, state="held"),
    ]
    busy = capable(9, state="running", started_min=0, lane=1, worker_name=B_WORKER)
    rows = world([busy, capable(1)], hm, workers=workers)
    (row,) = [x for x in rows if x.job.id == 1]
    opts = {o.host: o for o in row.options}
    assert opts[B_HOST].lane == 1  # 막힌 레인 2 가 아니라 레인 1 의 끝이다
    got = ask(rows, A_HOST, r.YieldClock(), 0, lanes={(B_WORKER, 1): r.LaneFacts(asked_age=1.0)})
    assert got.open_ids == (1,)


def test_pk73_a_job_the_plan_does_not_know_is_never_open():
    """PK73 — 계획에 없는 `fastest` 잡은 `open_ids` 에 없다: 그 회차에 아무도 집지 않는다."""
    rows = sorted(world([capable(1), capable(2)]), key=lambda x: x.job.id)
    old_plan = r.make_plan(
        rows[:1], presets=JF_PRESETS, now=JF_NOW, cpu={A_HOST: OK, B_HOST: OK}, lanes=FRESH
    )  # 낡은 계획 — 잡 2 가 아직 없을 때 만들었다
    got = r.claim_gate(rows, old_plan, choosy=CHOOSY, host=B_HOST, clock=r.YieldClock(), mono=1.0)
    assert got.open_ids == (1,)  # B 는 잡 1 을 집을 수 있다 — 잡 2 는 계획에 없어 열리지 않는다
    fresh = r.make_plan(
        rows, presets=JF_PRESETS, now=JF_NOW, cpu={A_HOST: OK, B_HOST: OK}, lanes=FRESH
    )
    got = r.claim_gate(rows, fresh, choosy=CHOOSY, host=B_HOST, clock=r.YieldClock(), mono=1.0)
    assert got.open_ids == (1, 2)  # 계획이 새로 되면 규칙대로 집힌다


def test_pk35_the_gate_only_names_jobs_of_choosy_presets_and_leaves_the_rest_alone():
    rows = world([capable(1)])
    plain = r.claim_gate(
        rows,
        r.make_plan(rows, presets=JF_PRESETS, now=JF_NOW, cpu=BOTH_OK, lanes=FRESH),
        choosy=frozenset({"other"}),
        host=A_HOST,
        clock=r.YieldClock(),
        mono=1.0,
    )
    assert plain.open_ids == () and plain.yielding == ()


# ── 저장소: 고르는 SQL 의 셋째 갈래에만 걸린다 ─────────────────────────────────


@pytest.fixture
def store(tmp_path):
    from remote_ci_monitor.store import Store

    s = Store(tmp_path / "rcm.sqlite3")
    yield s
    s.close()


NOW_S = JF_NOW


def make(store, preset: str, n: int = 0, **kw: Any):
    kw.setdefault("placement", model.PLACEMENT_CAPABLE)
    return store.create_job(
        preset=preset, inputs={}, key=preset, concurrency_group=kw.pop("group", None),
        source=Source(mode="tree", tree_hash=f"{preset}-{n}"),
        requester=Requester(name="alice-laptop", label="alice@host"),
        timeout_seconds=600, join_key=None, now=NOW_S, state=QUEUED, **kw,
    )  # fmt: skip


def claimant(**kw: Any) -> Claimant:
    base = dict(
        worker="w1", pool="default", host_key="hw", fingerprint_hash=None,
        capable=("fast", "plain"), accept_any=True, known=("fast", "plain", "pooled"),
    )  # fmt: skip
    return Claimant(**{**base, **kw})


def test_pk35_a_yielded_high_job_is_skipped_and_the_normal_job_behind_it_is_taken(store):
    """PK35 — `high` 잡이 양보되고 `normal` 잡이 뒤에 있다. 한 레인이 묻는다: 그 레인은 같은
    물음에서
    `normal` 잡을 집는다."""
    high = make(store, "fast", 1, priority=10)
    normal = make(store, "plain", 2)
    got = store.claim(1, NOW_S, claimant=claimant(choosy=("fast",), open_ids=()))
    assert got is not None and got.id == normal.id
    assert store.get_job(high.id).state == QUEUED


def test_pk35_the_same_asker_takes_the_high_job_when_it_is_open(store):
    high = make(store, "fast", 1, priority=10)
    make(store, "plain", 2)
    got = store.claim(1, NOW_S, claimant=claimant(choosy=("fast",), open_ids=(high.id,)))
    assert got is not None and got.id == high.id


def test_pk36_pinned_and_pool_jobs_are_taken_where_they_were_sent_and_never_wait(store):
    """PK36 — `--machine` 으로 지정한 잡과 `--pool` 로 낸 잡. 프리셋은 `fastest` 이고 다른 컴퓨터가
    더
    빠르다: 둘 다 지정한 곳에서 다음 물음에 집힌다."""
    store_pinned = make(store, "fast", 1, target_worker="@local", placement=model.PLACEMENT_POOL)
    pooled = make(store, "fast", 2, placement=model.PLACEMENT_POOL)
    c = claimant(worker="@local", choosy=("fast",), open_ids=())
    first = store.claim(1, NOW_S, claimant=c)
    assert first is not None and first.id == store_pinned.id
    second = store.claim(2, NOW_S, claimant=c)
    assert second is not None and second.id == pooled.id


def mark_removing(store, name: str, now) -> None:
    """M5z 의 삭제 표시를 서버가 쓰는 모양 그대로 둔다(`begin_device_removal` 의 표시 줄)."""
    from remote_ci_monitor.core import devices as device_rules
    from remote_ci_monitor.core.status import iso

    token = store.token_row(name)
    assert token is not None
    mark = {
        "by": "admin",
        "at": iso(now),
        "created_at": device_rules.connected_at_text(token.created_at),
    }
    store._conn().execute(
        "INSERT OR REPLACE INTO server_state (key, value) VALUES (?, ?)",
        (device_rules.removal_key(name), json.dumps(mark)),
    )


def test_pk63_a_worker_with_a_removal_mark_gets_no_job_even_when_the_job_is_open(store):
    """PK63 — 삭제 표시가 있는 워커가 `open_ids` 에 든 잡을 두고 묻는다(M5z): claim 은 204 다."""
    job = make(store, "fast", 1)
    store.add_token("w1", admin=False, now=NOW_S, kind="worker")
    mark_removing(store, "w1", NOW_S)
    got = store.claim(
        1,
        NOW_S,
        worker_name="w1",
        claimant=claimant(choosy=("fast",), open_ids=(job.id,)),
        session_id=None,
    )
    assert got is None


def test_pk58_a_job_of_a_held_group_is_not_taken_even_after_its_yield_time_ran_out(store):
    """PK58 — `irreversible` 잡의 그룹 홀드가 열려 있고 같은 그룹의 `fastest` 잡이 `yield_seconds`
    를
    다 썼다: 어느 컴퓨터도 그 잡을 집지 않는다."""
    job = make(store, "fast", 1, group="g", concurrency_scope=model.SCOPE_GLOBAL)
    store._conn().execute(
        "INSERT INTO irreversible_holds (job_id, concurrency_group, concurrency_scope, pool, "
        "host_key, worker_name, cause, created_at) VALUES (999, 'g', 'global', 'default', NULL, "
        "NULL, 'test', 1)"
    )
    open_now = claimant(choosy=("fast",), open_ids=(job.id,))  # 시간이 다 돼 열려 있다
    assert store.claim(1, NOW_S, claimant=open_now) is None
    assert store.claim(1, NOW_S, claimant=claimant(host_key="other", choosy=("fast",),
                                                   open_ids=(job.id,))) is None  # fmt: skip
    assert store.get_job(job.id).state == QUEUED


def test_the_gate_does_not_touch_a_claimant_without_choosy_presets(store):
    job = make(store, "fast", 1)
    got = store.claim(1, NOW_S, claimant=claimant())
    assert got is not None and got.id == job.id


# ── 서버 ───────────────────────────────────────────────────────────────────────

SLOW, FAST = "build-02", "mac2-worker"  # 느린 컴퓨터 HOST_B · 빠른 컴퓨터 HOST_C
NAME = "fastany"
FASTANY = f"""
[[presets]]
name = "{NAME}"
placement = "any-capable"
machine_choice = "fastest"
argv = ["sh", "-c", "echo fast"]

[[presets]]
name = "fastgroup"
placement = "any-capable"
machine_choice = "fastest"
concurrency_group = "devices"
concurrency_scope = "global"
argv = ["sh", "-c", "echo fastgroup"]

[[presets]]
name = "poolgroup"
pool = "mac2"
concurrency_group = "devices"
concurrency_scope = "global"
argv = ["sh", "-c", "echo poolgroup"]
"""
FACT = {"missing_tools": [], "workspace_tools": [], "missing_passthrough": []}
CUSTOM = {n: FACT for n in (NAME, "fastgroup", "poolgroup")}


@pytest.fixture
def ys(tmp_path):
    s = M5nServer(tmp_path, presets=PRESETS + FASTANY)
    yield s
    s.close()


def history(srv: M5nServer, seconds: float, *, host_key: str, who: str, preset: str, n: int = 3):
    for i in range(n):
        start = srv.clock() - timedelta(hours=2 + i)
        made = srv.store.create_job(
            preset=preset, inputs={}, key=preset, concurrency_group=None,
            source=Source(mode="tree", tree_hash=f"h-{preset}-{host_key}-{seconds}-{i}"),
            requester=Requester(name="alice-laptop", label="alice@host"),
            timeout_seconds=600, join_key=None, now=start - timedelta(seconds=5), state=QUEUED,
        )  # fmt: skip
        srv.store._conn().execute(
            "UPDATE jobs SET state='succeeded', started_at=?, finished_at=?, host_key=?, "
            "worker_name=? WHERE id=?",
            (start.timestamp(), (start + timedelta(seconds=seconds)).timestamp(), host_key, who,
             made.id),
        )  # fmt: skip
    srv.app._mark_medians_dirty()
    srv.app._mark_dirty()


def two_computers(srv: M5nServer, *, slow: float = 600, fast: float = 300, preset: str = NAME):
    """느린 컴퓨터 SLOW 와 빠른 컴퓨터 FAST — 둘 다 그 프리셋을 받고 자기 실측이 있고 CPU 가
    한가하다."""
    srv.reported(SLOW, host_key=HOST_B, presets=CUSTOM)
    srv.reported(FAST, host_key=HOST_C, presets=CUSTOM)
    history(srv, slow, host_key=HOST_B, who=SLOW, preset=preset)
    history(srv, fast, host_key=HOST_C, who=FAST, preset=preset)
    samples(srv)


def rereport(srv: M5nServer) -> None:
    """reload 가 세대를 올린 뒤 두 컴퓨터가 새 세대로 다시 보고한다(옛 세대의 보고는 집지
    못한다)."""
    srv.reported(SLOW, host_key=HOST_B, presets=CUSTOM)
    srv.reported(FAST, host_key=HOST_C, presets=CUSTOM)
    samples(srv)


def samples(srv: M5nServer) -> None:
    cpu_sample(srv, SLOW)
    cpu_sample(srv, FAST)


def idle_fast_asks(srv: M5nServer) -> None:
    """FAST 가 방금 물었다 — 일이 없어 204. 이 레인이 듣고 있다는 것이 남는다."""
    assert srv.claim(FAST)[0] == 204


def routing_record(srv: M5nServer, jid: int) -> dict[str, Any]:
    row = (
        srv.store._conn()
        .execute("SELECT payload FROM events WHERE job_id=? AND kind='routing'", (jid,))
        .fetchone()
    )
    return json.loads(row["payload"])


def test_pk30_the_idle_proven_computer_takes_the_job_and_its_estimated_end_is_the_earlier(ys):
    """PK30 — 한 컴퓨터의 레인 앞에 잡이 있고 다른 컴퓨터는 증명됐고 논다. 실측은 같다: 노는
    컴퓨터의 다음 물음이 잡을 집는다. 기록의 예상 끝은 그쪽이 이르다."""
    two_computers(ys, slow=300, fast=300)
    first = ys.queued(NAME)
    assert ys.claim(SLOW)[0] == 200  # FAST 가 아직 묻지 않았다 — 기다릴 이유가 없다
    queue = [ys.queued(NAME) for _ in range(3)]
    samples(ys)
    status, body = ys.claim(FAST)
    assert status == 200 and int(body["job"]["id"]) == queue[0]
    rec = routing_record(ys, queue[0])
    ends = {o["machine"]: o["finish_in"] for o in rec["options"]}
    assert ends[FAST] < ends[SLOW]
    assert rec["mode"] == "fastest" and rec["took"] == FAST
    assert ys.finish(SLOW, first, "succeeded", exit_code=0)[0] == 200


def test_pk18_a_plan_that_raises_never_stops_the_claim_of_a_remote_or_the_local_lane(
    ys, monkeypatch
):
    """PK18 — 잡이 기다리는 동안 양보 계획이 예외를 던진다: 로컬 레인과 원격 레인이 같은 물음에서
    잡을 집는다. 로컬 레인은 `down` 이 되지 않는다."""
    ys.app.measure_capabilities()
    two_computers(ys)

    def boom(*a: Any, **k: Any):
        raise RuntimeError("queue calculation failed")

    monkeypatch.setattr(r, "make_plan", boom)
    remote_job, local_job = ys.queued(NAME), ys.queued(NAME)
    local = ys.app.local_claimant(ys.clock())  # 예외가 밖으로 나오지 않는다
    assert local.choosy == () and local.open_ids == ()
    got = ys.store.claim(1, ys.clock(), claimant=local, now_fn=ys.clock)
    assert got is not None and got.id in (remote_job, local_job)
    assert ys.claim(SLOW)[0] == 200  # 원격도 같은 물음에서 집는다
    assert all(w.state != "down" for w in ys.app.all_worker_infos(ys.clock()) if w.worker is None)


def test_pk73_a_job_submitted_after_the_plan_was_made_is_not_taken_until_the_plan_is_new(
    ys, monkeypatch
):
    """PK73 — 제출이 커밋됐지만 아직 알려지지 않은 `fastest` 잡이 있을 때 노는 레인이 묻는다(낡은
    계획): 그 물음은 그 잡을 안 집고, 계획이 새로 되면 규칙대로 집힌다."""
    two_computers(ys)
    idle_fast_asks(ys)
    snap = ys.app._snapshot()  # 이 스냅샷에는 새 잡이 없다
    jid = ys.queued(NAME)
    monkeypatch.setattr(ys.app, "_snapshot", lambda **k: snap)
    samples(ys)
    assert ys.claim(SLOW)[0] == 204
    monkeypatch.undo()
    ys.app._mark_dirty()
    ys.clock.advance(1)
    samples(ys)
    idle_fast_asks_again = ys.claim(FAST)
    assert idle_fast_asks_again[0] == 200 and int(idle_fast_asks_again[1]["job"]["id"]) == jid


def test_pk36_a_job_pinned_with_machine_is_taken_by_that_machine_while_a_faster_one_idles(ys):
    two_computers(ys)
    idle_fast_asks(ys)
    status, body = ys.post_job(NAME, machine=SLOW, token="admin")
    assert status == 201, body
    jid = int(body["job_id"])
    if body["state"] != QUEUED:
        assert (
            ys.req("PUT", f"/jobs/{jid}/tree", token="admin", body=__import__("test_server").TAR)[0]
            == 200
        )
    samples(ys)
    got = ys.claim(SLOW)
    assert got[0] == 200 and int(got[1]["job"]["id"]) == jid


def test_pk56_a_pool_preset_next_to_a_fastest_one_is_taken_as_today(ys):
    """PK56 — `fastest` 프리셋 옆의 `pool` 프리셋. 기본 풀에 원격 워커가 있고 `requires` 의 도구가
    그 워커에 없다: 그 워커가 오늘처럼 집고 `tool_missing` 으로 바로 끝난다."""
    two_computers(ys)
    pooled = ys.queued("needtool")
    fast = ys.queued(NAME)
    samples(ys)
    got = ys.claim(SLOW)
    assert got[0] == 200 and int(got[1]["job"]["id"]) == pooled
    assert ys.store.get_job(fast).state == QUEUED  # 그 잡은 아직 아무도 안 집었다


def test_pk34_a_group_that_is_busy_on_one_computer_blocks_the_new_job_everywhere(ys):
    """PK34 — `concurrency_scope = "global"` 인 그룹의 잡이 한 컴퓨터에서 돌고 같은 그룹의 새 잡이
    `fastest` 로 기다린다. 다른 컴퓨터는 논다: 새 잡은 어디서도 집히지 않고 이유는
    `blocked_by_group` 이다."""
    two_computers(ys, preset="fastgroup")
    running = ys.queued("fastgroup")
    assert ys.claim(SLOW)[0] == 200
    waiting = ys.queued("fastgroup")
    samples(ys)
    assert ys.claim(FAST)[0] == 204
    row = ys.row(waiting)
    assert row["reason"] == "blocked_by_group"
    assert ys.store.get_job(running).state == "running"


def test_pk99_the_asking_lane_takes_the_fastest_job_whose_group_has_a_pool_job_behind_it(ys):
    """PK99 — `fastest` 잡 J 와 뒤에 선 같은 그룹의 풀 잡 K(범위 `global`), 다른 컴퓨터가 더 빠르다.
    묻는 레인이 하나: 묻는 레인이 J 를 집고 K 는 J 가 끝난 뒤에 집힌다."""
    two_computers(ys, preset="fastgroup")
    idle_fast_asks(ys)
    j = ys.queued("fastgroup")
    k = ys.queued("poolgroup")
    samples(ys)
    status, body = ys.claim(SLOW)
    assert status == 200 and int(body["job"]["id"]) == j
    assert routing_record(ys, j)["code"] == r.CODE_GROUP_QUEUED
    assert ys.finish(SLOW, j, "succeeded", exit_code=0)[0] == 200
    again = ys.claim(SLOW)
    assert again[0] == 200 and int(again[1]["job"]["id"]) == k


def yield_state(srv: M5nServer, *, running_seconds: float = 300) -> tuple[int, int]:
    """FAST 가 도는 잡 R 을 갖고(예상 `running_seconds`) 느린 SLOW 가 J 를 양보하는 때. (R, J)."""
    two_computers(srv, slow=1500, fast=running_seconds)
    # R 은 다른 작업 트리다 — 뒤에 합류하는 제출이 R 이 아니라 J 로 가게
    made = srv.store.create_job(
        preset=NAME, inputs={}, key=NAME, concurrency_group=None,
        source=Source(mode="tree", tree_hash="running-tree"),
        requester=Requester(name="alice-laptop", label="alice@host"),
        timeout_seconds=600, join_key=None, now=srv.clock(), state=QUEUED,
        placement=model.PLACEMENT_CAPABLE,
    )  # fmt: skip
    srv.app._mark_dirty()
    r_id = made.id
    assert srv.claim(FAST)[0] == 200
    j = srv.queued(NAME)
    return r_id, j


def beat(srv: M5nServer, running: int) -> None:
    assert srv.heartbeat(FAST, jobs=[running])[0] == 200
    assert srv.heartbeat(SLOW, jobs=[])[0] == 200
    samples(srv)


def test_pk53_a_job_that_is_yielded_for_over_ten_seconds_is_waiting_for_machine_not_unscheduled(ys):
    """PK53 — 노는 레인이 있는데 잡이 11초 넘게 양보되고 있다: `reason` 이 `waiting_for_machine`
    이고
    `not_scheduled` 가 아니다. 웹의 「확인이 필요한 작업」에 없다."""
    running, jid = yield_state(ys)
    assert ys.claim(SLOW)[0] == 204
    for _ in range(3):
        ys.clock.advance(4)
        beat(ys, running)
        assert ys.claim(SLOW)[0] == 204
    row = ys.row(jid)
    assert row["reason"] == model.REASON_WAITING_FOR_MACHINE == "waiting_for_machine"
    assert row["reason"] != "not_scheduled"
    assert model.REASON_WAITING_FOR_MACHINE not in model.ACTIONABLE_REASONS


def test_pk54_a_yielded_row_ends_when_the_chosen_machine_ends_and_the_finished_job_keeps_why(ys):
    """PK54 — 양보 중인 잡의 행과 그 잡이 끝난 뒤의 `GET /jobs/N`: 행의 `estimate.finish_at` 은 고른
    머신의 예상 끝과 같은 시각이다. 끝난 잡도 고른 이유를 갖고 있다."""
    running, jid = yield_state(ys)
    assert ys.claim(SLOW)[0] == 204
    row = ys.row(jid)
    choice = row["routing_choice"]
    assert (choice["mode"], choice["code"], choice["machine"]) == ("fastest", "yielded", FAST)
    assert choice["until"] is not None
    from datetime import datetime

    finish = datetime.fromisoformat(row["estimate"]["finish_at"].replace("Z", "+00:00"))
    mine = next(o for o in choice["options"] if o["machine"] == FAST)
    assert abs((finish - ys.clock()).total_seconds() - mine["finish_in_seconds"]) <= 1
    assert row["expected_lane"]["worker"] == FAST
    # FAST 의 일이 끝나고 FAST 가 이 잡을 집어 끝낸다
    assert ys.finish(FAST, running, "succeeded", exit_code=0)[0] == 200
    samples(ys)
    got = ys.claim(FAST)
    assert got[0] == 200 and int(got[1]["job"]["id"]) == jid
    assert ys.finish(FAST, jid, "succeeded", exit_code=0)[0] == 200
    done = ys.view(jid)["routing_choice"]
    assert (done["mode"], done["machine"]) == ("fastest", FAST)
    assert done["code"] == "yielded"


def test_pk65_a_target_that_is_being_removed_is_not_waited_for(ys):
    """PK65 — 양보 상대에 삭제 표시가 생긴다(M5z): 묻는 컴퓨터가 다음 물음에서 잡을 집는다."""
    running, jid = yield_state(ys)
    assert ys.claim(SLOW)[0] == 204
    mark_removing(ys.store, FAST, ys.clock())
    ys.clock.advance(1)
    samples(ys)
    ys.app._mark_dirty()
    status, body = ys.claim(SLOW)
    assert status == 200 and int(body["job"]["id"]) == jid


def test_pk59_a_submission_that_joins_a_yielded_job_does_not_move_its_first_yield(ys):
    """PK59 — 양보되는 잡에 같은 커밋의 제출이 합류한다: `joined: true` 이고 첫 양보 시각은
    그대로다."""
    running, jid = yield_state(ys)
    assert ys.claim(SLOW)[0] == 204
    first = ys.app._yields.first_at(jid)
    assert first is not None
    ys.clock.advance(5)
    beat(ys, running)
    status, body = ys.req(
        "POST",
        "/jobs",
        token="alice",
        json_body={
            "preset": NAME,
            "inputs": {},
            "source": {
                "mode": "tree", "repo": "org/app", "base_sha": "abc123f", "dirty": True,
                "tree_hash": __import__("test_server_m5n").TREE_HASH,
                "bytes": len(__import__("test_server_m5n").TAR),
            },
            "requester_label": "bob@host",
            "join": True,
        },
    )  # fmt: skip
    assert status in (200, 201), body
    assert body["joined"] is True and int(body["job_id"]) == jid
    assert ys.claim(SLOW)[0] == 204
    assert ys.app._yields.first_at(jid) == first


# ── 검토 2라운드 ──────────────────────────────────────────────────────────────


def test_r2_1_the_local_lane_builds_its_claimant_before_the_admit_gate():
    """MED 1 — `admit` 안(= `_admit_lock` 안)에서 신원을 만들면 계획이 그 락 안에서 만들어진다.
    신원은 `admit` 을 부르기 전에 만들고 `admit` 안에서는 그 값을 쓴다."""
    import threading

    from remote_ci_monitor.worker import Worker

    inside = {"now": False}
    built_inside: list[bool] = []

    class FakeStore:
        def get_paused(self):
            return None

        def claim(self, lane, now, **kw):
            return None

    stop = threading.Event()

    def admit(lane, now, claim):
        inside["now"] = True
        try:
            claim()
        finally:
            inside["now"] = False
            stop.set()
        return None, None

    def claimant(now):
        built_inside.append(inside["now"])
        return None

    w = Worker(
        1, FakeStore(), None, stop=stop, admit=admit, claimant=claimant,  # type: ignore[arg-type]
    )  # fmt: skip
    w.wake.set()
    w.run()
    assert built_inside == [False]


def test_r2_2_a_trial_check_never_touches_the_yield_clock(ys):
    """MED 2 — 시운전이 보는 신원은 양보 시계를 건드리지 않는다. 그 컴퓨터가 양보하는 잡은
    「그 컴퓨터가 집을 대기 잡」에 세지 않는다(시운전이 그 잡에 비키지 않는다)."""
    running, jid = yield_state(ys)
    assert ys.app._yields.first_at(jid) is None
    seen = ys.app.claimant_for(SLOW, "mac2", ys.clock(), gate=False)
    assert ys.app._yields.first_at(jid) is None  # 읽기만 했다
    assert NAME in seen.choosy and jid not in seen.open_ids
    assert ys.store.waiting_for_worker(SLOW, "mac2", seen.capable) == 1  # 옛 호출은 세던 것
    got = ys.store.waiting_for_worker(
        SLOW, "mac2", seen.capable, choosy=seen.choosy, open_ids=seen.open_ids
    )
    assert got == 0
    asked = ys.app.claimant_for(SLOW, "mac2", ys.clock())  # 레인이 묻는 길은 시계를 시작한다
    assert asked.choosy == seen.choosy and ys.app._yields.first_at(jid) is not None


def test_r2_4_a_plan_lock_that_times_out_fails_open_like_an_exception(ys, monkeypatch):
    """LOW 4 — 계획 잠금을 못 얻어도 잡이 `yield_seconds` 를 넘겨 붙잡히지 않는다. 예외와 같은
    길(제한
    없이 집는다)이다."""
    from remote_ci_monitor import server as srv_mod

    running, jid = yield_state(ys)
    monkeypatch.setattr(srv_mod, "ROUTING_GATE_LOCK_SECONDS", 0.01)
    assert ys.app._plan_lock.acquire(timeout=1)
    try:
        assert ys.app.routing_gate(SLOW, ys.clock()) == ((), ())
    finally:
        ys.app._plan_lock.release()


def test_r2_3_the_pure_plan_for_200_waiting_jobs_and_8_lanes_is_measured():
    """MED 3 — 순수 층의 한 회차(큐 계산 + 계획 + 문): 대기 200 · 레인 8(컴퓨터 둘, 넷씩). 넘으면
    `ROUTING_PLAN_SECONDS` 를 1.0 으로 늘려야 한다."""
    import time

    from remote_ci_monitor import server as srv_mod

    workers = [wi(None, A_HOST, lane=i) for i in range(1, 5)] + [
        wi(B_WORKER, B_HOST, lane=i) for i in range(1, 5)
    ]
    lanes = {(B_WORKER, i): r.LaneFacts(asked_age=1.0) for i in range(1, 5)}
    best = None
    for _ in range(3):
        t0 = time.perf_counter()
        rows = world([capable(i) for i in range(1, 201)], workers=workers)
        plan = r.make_plan(
            rows, presets=JF_PRESETS, now=JF_NOW, cpu={A_HOST: OK, B_HOST: OK}, lanes=lanes
        )
        r.claim_gate(rows, plan, choosy=CHOOSY, host=A_HOST, clock=r.YieldClock(), mono=1.0)
        took = time.perf_counter() - t0
        best = took if best is None else min(best, took)
    print(f"R2_3 pure round, 200 waiting, 8 lanes: {best * 1000:.1f} ms")
    assert best < 0.05 or srv_mod.ROUTING_PLAN_SECONDS >= 1.0


def test_r2_3_the_claim_time_plan_costs_under_fifty_milliseconds_for_200_jobs_and_8_lanes(ys):
    """MED 3 — 대기 200 · 레인 8 에서 문의 한 번(계획을 새로 만드는 물음)이 50 ms 안이다. 넘으면
    `ROUTING_PLAN_SECONDS` 를 1.0 으로 늘려야 한다(명세 §4.4 「비용」). 잰 시간은 출력에 남는다."""
    import time

    from remote_ci_monitor import server as srv_mod

    two_computers(ys)
    for _ in range(200):
        ys.queued(NAME)
    samples(ys)
    best = None
    for _ in range(5):
        ys.app._plan_cache = None
        ys.app._mark_dirty()
        t0 = time.perf_counter()
        ys.app.routing_gate(SLOW, ys.clock())
        took = time.perf_counter() - t0
        best = took if best is None else min(best, took)
    print(f"R2_3 claim-time plan, 200 waiting: {best * 1000:.1f} ms")
    assert best < 0.05 or srv_mod.ROUTING_PLAN_SECONDS >= 1.0
