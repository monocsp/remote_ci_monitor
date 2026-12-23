"""M7 PR2 — 어디로 보냈을지를 적기만 한다(명세 `docs/m7-workplan.md` §4.2 · §4.4 · §4.5 · §7.1 의
PK24 · PK26 · PK27 · PK32 · PK38 · PK51 · PK52 · PK55 · PK60 · PK75 · PK76 · PK77 · PK78 · PK93 ·
PK95 · PK98 · PK100 · PK105).

두 층이다. 위는 순수 함수다: 규칙 `choose` · 계획 `make_plan` · 기록의 모양 · 득실 숫자
`routing_stats` · 큐 계산이 남기는 `options` · `chosen` · 두 열쇠의 JSON · `rcm top` 과 `rcm jobs`
의 글. 시계 · DB · 소켓이 없다. 아래는 시험 서버(`test_server_m5n.M5nServer`)와 가짜 워커로 서버가
claim 뒤에 한 줄을 적고, 그것이 claim 의 답을 바꾸지 않는지 본다. 시계는 주입한 것을 손으로 민다.

마지막 쪽은 앞 검토가 남긴 것이다(`refresh_preset_paths` · 도구 설치 목록 · `reload_config` 글).
"""

from __future__ import annotations

import json
import sqlite3
from dataclasses import replace
from datetime import UTC, datetime, timedelta
from typing import Any

import pytest

from jobfactory import CFG, PRESETS, QA, job
from jobfactory import NOW as JF_NOW
from remote_ci_monitor.core import admission
from remote_ci_monitor.core import queue as q
from remote_ci_monitor.core import routing as r
from remote_ci_monitor.core.admission import CpuState
from remote_ci_monitor.core.model import (
    PLACEMENT_CAPABLE,
    QUEUED,
    RUNNING,
    HostSample,
    Median,
    RouteOption,
    WorkerInfo,
)
from remote_ci_monitor.core.queue import compute_queue
from remote_ci_monitor.core.status import iso, queue_row_json

NOW = datetime(2026, 12, 4, 12, 0, 0, tzinfo=UTC)


def at(seconds: float) -> datetime:
    return NOW + timedelta(seconds=seconds)


OK = CpuState("ok", 4.0)
BUSY = CpuState("busy", 91.5)
UNKNOWN = CpuState("unknown")


def opt(
    host: str,
    who: str | None = None,
    *,
    lane: int = 1,
    start: float | None = 0,
    end: float | None = 600,
    source: str = "measured",
    n: int = 6,
    trusted: bool = True,
    expected: float | None = None,
) -> RouteOption:
    """한 컴퓨터의 후보 하나. 시각은 `NOW` 에서 몇 초 뒤인가로 준다."""
    if expected is None and start is not None and end is not None:
        expected = end - start
    return RouteOption(
        host=host,
        worker=who,
        lane=lane,
        start=None if start is None else at(start),
        end=None if end is None else at(end),
        expected_seconds=expected,
        source=source,
        sample_count=n,
        trusted=trusted,
    )


A_HOST, B_HOST = "hA", "hB"
B_WORKER = "linux-01"
FRESH = {(B_WORKER, 1): r.LaneFacts(asked_age=1.0)}


def verdicts(
    options: list[RouteOption],
    *,
    cpu: dict[str, CpuState] | None = None,
    lanes: dict[Any, r.LaneFacts] | None = None,
    group_queued: bool = False,
    now: datetime = NOW,
) -> dict[str, r.Verdict]:
    return r.choose(
        options,
        now=now,
        cpu=cpu if cpu is not None else {A_HOST: OK, B_HOST: OK},
        lanes=lanes if lanes is not None else FRESH,
        group_queued=group_queued,
        first_yield_at=now,
        yield_seconds=300,
    )


def pair(a_end: float = 660, b_end: float = 600, **b: Any) -> list[RouteOption]:
    """묻는 컴퓨터 A(로컬 레인)와 상대 B(원격 레인, 지금 놀고 있다)."""
    return [
        opt(A_HOST, None, start=0, end=a_end),
        opt(B_HOST, B_WORKER, start=b.pop("start", 0), end=b_end, **b),
    ]


# ── 규칙 `choose` (§4.4 의 아홉 조건) ──────────────────────────────────────────


@pytest.mark.parametrize(
    ("a_end", "take", "code"),
    [(659, True, r.CODE_SMALL_GAIN), (660, False, r.CODE_WOULD_YIELD)],
)
def test_pk75_the_gain_boundary_is_sixty_seconds_when_the_asker_is_idle(a_end, take, code):
    """PK75 — 다른 컴퓨터가 59초 일찍 끝낼 것으로 나온다 · 60초 일찍 끝낼 것으로 나온다. 묻는 쪽은
    안 바쁘다: 59초면 묻는 쪽이 집고 60초면 양보한다."""
    got = verdicts(pair(a_end=a_end))[A_HOST]
    assert (got.take, got.code) == (take, code)
    if not take:
        assert got.target == B_HOST


def test_pk75_a_busy_asker_yields_for_an_equal_finish_but_not_for_a_later_one():
    """묻는 쪽이 바쁘면 같거나 이르기만 하면 된다. 더 늦으면 `best_here` 다."""
    busy = {A_HOST: BUSY, B_HOST: OK}
    same = verdicts(pair(a_end=600), cpu=busy)[A_HOST]
    assert (same.take, same.code) == (False, r.CODE_WOULD_YIELD)
    later = verdicts(pair(a_end=599), cpu=busy)[A_HOST]
    assert (later.take, later.code) == (True, r.CODE_BEST_HERE)
    assert verdicts(pair(a_end=599))[A_HOST].code == r.CODE_BEST_HERE


def test_pk27_a_borrowed_history_never_counts_as_a_reason_to_yield():
    """PK27 — 프리셋이 한 컴퓨터에서만 돌아 다른 컴퓨터의 예상 출처가 `measured_other` 다: 양보하지
    않고 기록 코드는 `no_history` 다."""
    got = verdicts(pair(source="measured_other"))[A_HOST]
    assert (got.take, got.code) == (True, r.CODE_NO_HISTORY)
    own = verdicts([opt(A_HOST, None, end=660, source="preset"), *pair()[1:]])[A_HOST]
    assert own.code == r.CODE_NO_HISTORY
    few = verdicts(pair(n=1))[A_HOST]
    assert few.code == r.CODE_NO_HISTORY


def test_the_order_of_the_nine_conditions_is_the_tables():
    """조건이 둘 이상 안 맞으면 표의 앞 번호가 코드다."""
    # 하나뿐이면 1번
    assert verdicts(pair()[:1])[A_HOST].code == r.CODE_ONE_MACHINE
    # no_history 와 cpu_unknown 이 함께면 no_history
    both = verdicts(pair(source="measured_other"), cpu={A_HOST: UNKNOWN, B_HOST: OK})[A_HOST]
    assert both.code == r.CODE_NO_HISTORY
    assert verdicts(pair(), cpu={A_HOST: UNKNOWN, B_HOST: OK})[A_HOST].code == r.CODE_CPU_UNKNOWN
    assert verdicts(pair(), cpu={A_HOST: OK})[A_HOST].code == r.CODE_CPU_UNKNOWN
    assert verdicts(pair(), cpu={A_HOST: OK, B_HOST: BUSY})[A_HOST].code == r.CODE_TARGET_BUSY
    assert verdicts(pair(trusted=False))[A_HOST].code == r.CODE_TARGET_UNSURE
    # 시작이 양보 시간(300초) 밖이면 target_late. 300초 정각은 안이다
    assert verdicts(pair(start=301, b_end=700, a_end=900))[A_HOST].code == r.CODE_TARGET_LATE
    assert verdicts(pair(start=300, b_end=600, a_end=900))[A_HOST].code == r.CODE_WOULD_YIELD


def test_an_unknown_finish_is_never_a_reason_to_yield():
    """끝을 모르는 후보(레인이 막혀 있다)와는 견주지 못한다 — 묻는 쪽이 집는다."""
    unknown_b = [opt(A_HOST, None, end=660), opt(B_HOST, B_WORKER, start=None, end=None)]
    assert verdicts(unknown_b)[A_HOST].code == r.CODE_TARGET_UNSURE
    unknown_a = [opt(A_HOST, None, start=None, end=None), *pair()[1:]]
    assert verdicts(unknown_a)[A_HOST].code == r.CODE_TARGET_UNSURE


@pytest.mark.parametrize(
    ("asked", "idle", "code"),
    [
        (11.0, None, r.CODE_TARGET_UNSURE),
        (9.0, None, r.CODE_WOULD_YIELD),
        (10.0, None, r.CODE_WOULD_YIELD),
        (None, None, r.CODE_TARGET_UNSURE),
        (None, 5.0, r.CODE_WOULD_YIELD),
        (11.0, 11.0, r.CODE_TARGET_UNSURE),
    ],
)
def test_pk105_a_silent_idle_remote_lane_is_not_a_target(asked, idle, code):
    """PK105 — 다른 컴퓨터가 더 빠르고, 그 컴퓨터의 노는 원격 레인이 11초 동안 묻지 않았다 · 9초
    전에 물었다. 앞은 `target_unsure`, 뒤는 `would_yield`. 빈 지 10초가 안 됐으면 아직 안 물었어도
    상대다."""
    lanes = {(B_WORKER, 1): r.LaneFacts(asked_age=asked, idle_age=idle)}
    assert verdicts(pair(), lanes=lanes)[A_HOST].code == code


def test_pk105_a_local_lane_is_a_thread_in_the_server_and_is_never_asked_about():
    """로컬 레인은 서버 안의 스레드라 물은 시각을 보지 않는다. 일하는 레인(시작이 뒤)도 같다."""
    local_b = [opt(A_HOST, B_WORKER, end=660), opt(B_HOST, None, end=600)]
    got = verdicts(local_b, lanes={})[A_HOST]
    assert got.code == r.CODE_WOULD_YIELD
    busy_remote = pair(start=100, b_end=600)
    assert verdicts(busy_remote, lanes={})[A_HOST].code == r.CODE_WOULD_YIELD


def test_pk98_a_job_whose_group_has_another_waiting_job_is_not_yielded():
    """PK98 — 같은 `concurrency_group` 의 다른 대기 잡 K 가 있으면 J 의 코드는 `group_queued`."""
    with_k = verdicts(pair(), group_queued=True)[A_HOST]
    assert (with_k.take, with_k.code) == (True, r.CODE_GROUP_QUEUED)
    assert verdicts(pair())[A_HOST].code == r.CODE_WOULD_YIELD


def test_every_host_gets_its_own_answer():
    """A 가 물으면 B 에 양보하지만 B 가 물으면 B 가 집는다(더 빠르니까 `best_here`)."""
    got = verdicts(pair(a_end=900, b_end=600))
    assert (got[A_HOST].take, got[A_HOST].code) == (False, r.CODE_WOULD_YIELD)
    assert (got[B_HOST].take, got[B_HOST].code) == (True, r.CODE_BEST_HERE)


# ── 컴퓨터의 CPU(§4.2 · 결정 534) ──────────────────────────────────────────────


def _cpu_sample(busy: list[float], *, age: float = 0.0) -> HostSample:
    history = tuple(
        {"at": iso(NOW - timedelta(seconds=age + 5 * (len(busy) - 1 - i))), "cpu_busy": v}
        for i, v in enumerate(busy)
    )
    return HostSample(
        name="w",
        source="worker",
        sampled_at=NOW - timedelta(seconds=age),
        interval_seconds=5.0,
        cpu={"busy": busy[-1]},
        history=history,
    )


GATE_CFG = admission.AdmissionConfig(
    policy="load", cpu_max_percent=80.0, samples=3, cooldown_seconds=30.0, stale_seconds=15.0
)


def test_pk95_the_cpu_number_is_the_window_maximum_and_unknown_is_null_not_zero():
    """PK95 — 한 컴퓨터는 새 표본(최근 세 표본 12 · 30 · 18), 한 컴퓨터는 낡은 표본: 앞의 `cpu_pct`
    는 30 이고 뒤는 `null` 이다(0 이 아니다)."""
    fresh = admission.cpu_state(sample=_cpu_sample([12.0, 30.0, 18.0]), now=NOW, cfg=GATE_CFG)
    stale = admission.cpu_state(
        sample=_cpu_sample([12.0, 30.0, 18.0], age=16.0), now=NOW, cfg=GATE_CFG
    )
    assert (r.computer_cpu([fresh]).state, r.computer_cpu([fresh]).highest) == ("ok", 30.0)
    assert r.computer_cpu([stale]) == CpuState("unknown", None)
    entry = r.PlanEntry(
        options=tuple(pair()),
        cpu={A_HOST: r.computer_cpu([fresh]), B_HOST: r.computer_cpu([stale])},
    )
    rec = r.routing_record(entry, now=NOW, took=r.LOCAL_NAME, took_host=A_HOST)
    by_machine = {o["machine"]: o for o in rec["options"]}
    assert by_machine[r.LOCAL_NAME]["cpu"] == "ok"
    assert by_machine[r.LOCAL_NAME]["cpu_pct"] == 30.0
    assert by_machine[B_WORKER]["cpu"] == "unknown"
    assert by_machine[B_WORKER]["cpu_pct"] is None


def test_the_computers_cpu_is_the_worst_of_its_workers_and_its_pct_the_highest_known():
    """한 컴퓨터에 워커가 둘이면 가장 나쁜 상태(`busy` > `unknown` > `ok`)다. 숫자는 `unknown`
    이면 null 이고 아니면 창의 최댓값 가운데 가장 큰 것이다."""
    assert r.computer_cpu([OK, BUSY, UNKNOWN]).state == "busy"
    assert r.computer_cpu([OK, UNKNOWN]).state == "unknown"
    assert r.computer_cpu([OK, UNKNOWN]).highest is None
    assert r.computer_cpu([CpuState("ok", 10.0), CpuState("ok", 55.5)]).highest == 55.5
    assert r.computer_cpu([CpuState("busy", 91.5), UNKNOWN]).highest == 91.5
    assert r.computer_cpu([]).state == "unknown"


# ── 큐 계산이 남기는 것: `options` · `chosen` ───────────────────────────────────


def wi(who: str | None, host: str, lane: int = 1, state: str = "idle", **kw: Any) -> WorkerInfo:
    return WorkerInfo(
        lane=lane, state=state, worker=who, host_key=host, since=JF_NOW - timedelta(minutes=30),
        **kw,
    )  # fmt: skip


def med(seconds: float, n: int = 6) -> Median:
    return Median(seconds=float(seconds), wait_seconds=None, sample_count=n)


def capable(id_: int, key: str = "gate:full", **kw: Any):
    return replace(job(id_, key, **kw), placement=PLACEMENT_CAPABLE)


def run_queue(jobs, workers, *, host_medians, paused=False, presets=None, placement=None):
    return {
        row.job.id: row
        for row in compute_queue(
            jobs,
            workers=workers,
            paused=paused,
            medians={},
            presets=presets if presets is not None else PRESETS,
            cfg=CFG,
            now=JF_NOW,
            placement=placement
            or (lambda j: q.Placement(workers=frozenset({None, B_WORKER}))),
            host_medians=host_medians,
        )
    }  # fmt: skip


def test_pk93_expected_lane_is_the_lane_the_queue_calculation_placed_the_job_on():
    """PK93 — `pool` 잡 · `first-free` 의 `any-capable` 잡 · 서버가 정지된 때의 잡. 앞 둘의
    `expected_lane` 은 큐 계산이 그 잡에 놓은 (워커, 레인)이고 `ahead_job_id` 가 그 레인의 앞
    잡과 맞는다. 정지 때는 `null` 이다."""
    # 로컬 레인(A)이 더 빠르다 — 훑는 순서에서는 먼저 나오므로 「마지막으로 본 레인」과 다르다
    workers = [wi(None, A_HOST), wi(B_WORKER, B_HOST)]
    hm = {A_HOST: {"gate:full": med(100)}, B_HOST: {"gate:full": med(400)}}
    jobs = [
        capable(1),
        replace(job(2), placement="pool"),
    ]

    def where(j):
        return q.Placement(workers=frozenset({None, B_WORKER} if j.id == 1 else {None}))

    rows = run_queue(jobs, workers, host_medians=hm, placement=where)
    first, second = rows[1], rows[2]
    assert queue_row_json(first)["expected_lane"] == {"worker": "@local", "lane": 1}
    assert first.ahead_job_id is None
    assert queue_row_json(second)["expected_lane"] == {"worker": "@local", "lane": 1}
    assert second.ahead_job_id == 1
    paused = run_queue(jobs, workers, host_medians=hm, paused=True, placement=where)
    for row in paused.values():
        assert queue_row_json(row)["expected_lane"] is None
        assert row.options == () and row.chosen is None


def test_expected_lane_is_null_for_running_rows_and_has_no_lane_for_a_remote_less_row():
    workers = [wi(None, A_HOST, state="busy", job_id=9)]
    running = job(9, state=RUNNING, started_min=1, lane=1)
    rows = run_queue([running], workers, host_medians={})
    assert queue_row_json(rows[9])["expected_lane"] is None
    assert queue_row_json(rows[9])["routing_choice"] is None


def test_options_keep_the_earliest_lane_of_each_computer_and_not_one_per_lane():
    """컴퓨터마다 가장 이른 하나로 줄인다 — 같은 컴퓨터의 두 레인(로컬 + 원격 워커)은 후보 하나다.
    컴퓨터를 모르는 워커는 그 워커 혼자 쓰는 컴퓨터로 친다."""
    workers = [
        wi(None, A_HOST, lane=1),
        wi("build-02", A_HOST, lane=1),  # 같은 컴퓨터의 원격 워커
        wi(B_WORKER, B_HOST),
        replace(wi("lonely", B_HOST), host_key=None),
    ]
    hm = {A_HOST: {"gate:full": med(100)}, B_HOST: {"gate:full": med(400)}}
    rows = run_queue(
        [capable(1)],
        workers,
        host_medians=hm,
        placement=lambda j: q.Placement(workers=frozenset({None, "build-02", B_WORKER, "lonely"})),
    )
    options = rows[1].options
    # 가장 일찍 끝나는 컴퓨터부터 — 혼자 쓰는 컴퓨터는 이 잡을 돌린 적이 없어 다른 컴퓨터들의
    # 중앙값이다
    assert [o.host for o in options] == [A_HOST, "worker:lonely", B_HOST]
    assert [o.worker for o in options] == [None, "lonely", B_WORKER]
    assert all(o.end is not None for o in options)
    assert options[0].expected_seconds == 100 and options[0].source == "measured"
    assert rows[1].chosen == (None, 1)


def test_pk32_two_workers_of_one_computer_are_one_candidate_and_never_yield_to_each_other():
    """PK32 — 같은 `host_key` 의 `@local` 과 원격 워커가 모두 할 수 있고 다른 컴퓨터는 없다:
    먼저 묻는 쪽이 집는다. 기록 코드는 `one_machine` 이다."""
    workers = [wi(None, A_HOST), wi("build-02", A_HOST)]
    hm = {A_HOST: {"gate:full": med(100)}}
    rows = run_queue(
        [capable(1)],
        workers,
        host_medians=hm,
        placement=lambda j: q.Placement(workers=frozenset({None, "build-02"})),
    )
    (only,) = rows[1].options
    got = verdicts([only], cpu={A_HOST: OK}, now=JF_NOW)[A_HOST]
    assert (got.take, got.code) == (True, r.CODE_ONE_MACHINE)


def test_pk27_a_host_without_its_own_history_is_a_borrowed_estimate_in_the_options():
    workers = [wi(None, A_HOST), wi(B_WORKER, B_HOST)]
    hm = {A_HOST: {"gate:full": med(600)}}  # B 컴퓨터는 이 잡을 돌린 적이 없다
    rows = run_queue([capable(1)], workers, host_medians=hm)
    by_host = {o.host: o for o in rows[1].options}
    assert by_host[B_HOST].source == "measured_other"
    assert by_host[A_HOST].source == "measured"
    got = verdicts(list(rows[1].options), now=JF_NOW)[A_HOST]
    assert (got.take, got.code) == (True, r.CODE_NO_HISTORY)


def test_pk76_a_lane_behind_a_job_that_ran_over_is_not_trusted_and_nobody_yields_to_it():
    """PK76 — 다른 컴퓨터의 앞 잡이 예상 시간을 넘겨 돌고 있다: 양보하지 않고 기록 코드는
    `target_unsure` 다."""
    workers = [wi(None, A_HOST), wi(B_WORKER, B_HOST, state="busy", job_id=10)]
    hm = {A_HOST: {"gate:full": med(900)}, B_HOST: {"gate:full": med(300)}}
    running = replace(
        job(10, state=RUNNING, started_min=60, lane=1), worker_name=B_WORKER, host_key=B_HOST
    )
    rows = run_queue([running, capable(11)], workers, host_medians=hm)
    by_host = {o.host: o for o in rows[11].options}
    assert by_host[B_HOST].trusted is False
    assert by_host[A_HOST].trusted is True
    got = verdicts(list(rows[11].options), lanes={}, now=JF_NOW)[A_HOST]
    assert (got.take, got.code) == (True, r.CODE_TARGET_UNSURE)
    # 같은 모양에서 앞 잡이 예상 안이면 믿고 양보한다
    fresh = replace(running, started_at=JF_NOW - timedelta(seconds=10))
    rows = run_queue([fresh, capable(11)], workers, host_medians=hm)
    assert {o.host: o.trusted for o in rows[11].options}[B_HOST] is True
    assert verdicts(list(rows[11].options), lanes={}, now=JF_NOW)[A_HOST].code == r.CODE_WOULD_YIELD


def test_pk98_the_plan_sees_another_waiting_job_of_the_same_group():
    """PK98 — 기록만 하는 설정의 `any-capable` 잡 J 와 같은 `concurrency_group` 의 대기 잡 K 가 있고
    다른 컴퓨터가 J 를 60초 넘게 일찍 끝낸다: J 의 코드가 `group_queued` 이고 `would_yield` 가
    아니다."""
    workers = [wi(None, A_HOST), wi(B_WORKER, B_HOST)]
    hm = {A_HOST: {"qa": med(900)}, B_HOST: {"qa": med(300)}}
    qa = replace(QA, placement=PLACEMENT_CAPABLE)
    presets = {**PRESETS, "qa": qa}
    facts = {(B_WORKER, 1): r.LaneFacts(asked_age=1.0)}
    cpu = {A_HOST: OK, B_HOST: OK}

    def plan(jobs):
        rows = run_queue(jobs, workers, host_medians=hm, presets=presets)
        return r.make_plan(list(rows.values()), presets=presets, now=JF_NOW, cpu=cpu, lanes=facts)

    j = capable(1, "qa", group="devices", preset="qa")
    k = capable(2, "qa", group="devices", preset="qa")
    both = plan([j, k])
    assert both[1].verdicts[A_HOST].code == r.CODE_GROUP_QUEUED
    assert both[2].verdicts[A_HOST].code == r.CODE_GROUP_QUEUED
    assert plan([j])[1].verdicts[A_HOST].code == r.CODE_WOULD_YIELD
    # 다른 그룹이면 막지 않는다
    other = capable(2, "qa", group="other", preset="qa")
    assert plan([j, other])[1].verdicts[A_HOST].code == r.CODE_WOULD_YIELD


def test_the_plan_names_only_waiting_any_capable_jobs():
    workers = [wi(None, A_HOST), wi(B_WORKER, B_HOST)]
    hm = {A_HOST: {"gate:full": med(900)}, B_HOST: {"gate:full": med(300)}}
    rows = run_queue([capable(1), replace(job(2), placement="pool")], workers, host_medians=hm)
    plan = r.make_plan(list(rows.values()), presets=PRESETS, now=JF_NOW, cpu={}, lanes={})
    assert set(plan) == {1}


# ── 기록의 모양(§4.2) ──────────────────────────────────────────────────────────


def test_the_record_has_the_specs_shape_and_numbers():
    entry = r.PlanEntry(
        options=(opt(B_HOST, B_WORKER, end=640), opt(A_HOST, None, end=1720)),
        verdicts={A_HOST: r.Verdict(False, r.CODE_WOULD_YIELD, B_HOST)},
        cpu={A_HOST: BUSY, B_HOST: OK},
        best_host=B_HOST,
    )
    rec = r.routing_record(entry, now=NOW, took="mac2", took_host=A_HOST)
    assert rec["v"] == 1 and rec["mode"] == "first-free"
    assert (rec["took"], rec["took_host"]) == ("mac2", A_HOST)
    assert (rec["code"], rec["best"], rec["yielded_seconds"]) == ("would_yield", B_WORKER, 0)
    assert rec["options"][0] == {
        "host": B_HOST,
        "machine": B_WORKER,
        "finish_in": 640,
        "expected": 640,
        "source": "measured",
        "samples": 6,
        "cpu": "ok",
        "cpu_pct": 4.0,
    }
    json.dumps(rec)


def test_pk38_an_unknown_second_is_null_in_the_record_not_zero():
    """PK38 — 후보 하나는 예상을 모른다: 모르는 초는 `null` 이다."""
    entry = r.PlanEntry(
        options=(opt(A_HOST, None, end=660), opt(B_HOST, B_WORKER, start=None, end=None)),
        verdicts={A_HOST: r.Verdict(True, r.CODE_TARGET_UNSURE, B_HOST)},
        cpu={A_HOST: OK, B_HOST: OK},
        best_host=A_HOST,
    )
    rec = r.routing_record(entry, now=NOW, took=r.LOCAL_NAME, took_host=A_HOST)
    unknown = next(o for o in rec["options"] if o["machine"] == B_WORKER)
    assert unknown["finish_in"] is None and unknown["expected"] is None
    known = next(o for o in rec["options"] if o["machine"] == r.LOCAL_NAME)
    assert known["finish_in"] == 660


def test_a_job_the_plan_did_not_know_is_recorded_as_not_planned_with_no_options():
    rec = r.routing_record(None, now=NOW, took="mac2", took_host=A_HOST)
    assert rec["code"] == r.CODE_NOT_PLANNED and rec["options"] == []
    assert rec["best"] is None and rec["took"] == "mac2"


def test_a_host_the_plan_did_not_list_is_recorded_as_not_planned_but_keeps_the_options():
    entry = r.PlanEntry(options=tuple(pair()), verdicts={}, cpu={A_HOST: OK, B_HOST: OK})
    rec = r.routing_record(entry, now=NOW, took="stranger", took_host="hZ")
    assert rec["code"] == r.CODE_NOT_PLANNED and len(rec["options"]) == 2


# ── 큐 행의 `routing_choice` ───────────────────────────────────────────────────


def test_pk52_a_waiting_rows_choice_has_mode_machine_and_every_option_with_null_for_unknown():
    entry = r.PlanEntry(
        options=(opt(B_HOST, B_WORKER, end=480), opt(A_HOST, None, start=0, end=2460)),
        verdicts={A_HOST: r.Verdict(False, r.CODE_WOULD_YIELD, B_HOST)},
        cpu={A_HOST: BUSY, B_HOST: OK},
        best_host=B_HOST,
    )
    got = r.choice_json(entry, now=NOW)
    assert got is not None
    assert (got["mode"], got["code"], got["machine"], got["until"]) == (
        "first-free",
        "would_yield",
        B_WORKER,
        None,
    )
    assert got["options"][0] == {
        "machine": B_WORKER,
        "finish_in_seconds": 480,
        "source": "measured",
        "cpu": "ok",
        "cpu_pct": 4.0,
    }
    assert got["options"][1]["cpu"] == "busy"
    unknown = r.PlanEntry(
        options=(opt(A_HOST, None, end=660), opt(B_HOST, B_WORKER, start=None, end=None)),
        verdicts={A_HOST: r.Verdict(True, r.CODE_TARGET_UNSURE, B_HOST)},
        cpu={A_HOST: OK},
    )
    options = r.choice_json(unknown, now=NOW)["options"]  # type: ignore[index]
    nulls = [o for o in options if o["finish_in_seconds"] is None]
    assert [o["machine"] for o in nulls] == [B_WORKER]
    assert nulls[0]["cpu"] == "unknown" and nulls[0]["cpu_pct"] is None


def test_pk52_the_row_json_carries_both_keys_and_only_any_capable_rows_have_a_choice():
    workers = [wi(None, A_HOST), wi(B_WORKER, B_HOST)]
    hm = {A_HOST: {"gate:full": med(900)}, B_HOST: {"gate:full": med(300)}}
    rows = run_queue([capable(1), replace(job(2), placement="pool")], workers, host_medians=hm)
    for row in rows.values():
        doc = queue_row_json(row)
        assert "expected_lane" in doc and doc["routing_choice"] is None  # 서버가 채운다
    assert queue_row_json(rows[1])["expected_lane"] is not None


def test_a_record_read_back_has_the_same_choice_shape_for_a_finished_job():
    entry = r.PlanEntry(
        options=tuple(pair()),
        verdicts={A_HOST: r.Verdict(False, r.CODE_WOULD_YIELD, B_HOST)},
        cpu={A_HOST: OK, B_HOST: OK},
        best_host=B_HOST,
    )
    rec = r.routing_record(entry, now=NOW, took=r.LOCAL_NAME, took_host=A_HOST)
    got = r.choice_from_record(rec)
    assert got is not None
    assert (got["mode"], got["code"], got["machine"], got["until"]) == (
        "first-free",
        "would_yield",
        B_WORKER,
        None,
    )
    assert {o["machine"] for o in got["options"]} == {B_WORKER, r.LOCAL_NAME}
    assert r.choice_from_record(None) is None
    assert r.choice_from_record({"v": 99}) is None


# ── `rcm top` · `rcm jobs`(PK51) ──────────────────────────────────────────────


def choice_doc(code: str, mode: str = "first-free", machine: str = "linux-01") -> dict[str, Any]:
    return {
        "mode": mode,
        "code": code,
        "machine": machine,
        "until": None,
        "options": [
            {"machine": "linux-01", "finish_in_seconds": 480, "source": "measured",
             "cpu": "ok", "cpu_pct": 4.0},
            {"machine": "build-01", "finish_in_seconds": 2460, "source": "measured",
             "cpu": "busy", "cpu_pct": 91.5},
        ],
    }  # fmt: skip


def queued_row(choice: dict[str, Any] | None) -> dict[str, Any]:
    return {
        "id": 7,
        "key": "gate",
        "state": "queued",
        "position": 1,
        "priority": 0,
        "reason": "waiting_for_lane",
        "placement": "capable",
        "target_worker": None,
        "requester": {"label": "alice@host"},
        "source": {"mode": "tree"},
        "estimate": {"source": "measured", "sample_count": 6, "waited_seconds": 5},
        "routing_choice": choice,
        "expected_lane": None,
    }


def test_pk51_a_first_free_row_says_not_applied_in_rcm_top_and_rcm_jobs():
    """PK51 — `first-free` 프리셋의 대기 잡. 다른 컴퓨터가 더 빠르다: `rcm top` 과 `rcm jobs` 에
    「not applied」가 있고 「going to」는 없다."""
    from remote_ci_monitor import cli
    from remote_ci_monitor.core.render_text import render_queue_row

    row = queued_row(choice_doc(r.CODE_WOULD_YIELD))
    top = "\n".join(render_queue_row(row, None, None))
    jobs = cli._jobs_placement_text(row)
    for text in (top, jobs):
        assert "not applied" in text, text
        assert "going to" not in text, text
        assert "linux-01" in text and "~8m" in text and "build-01 ~41m" in text, text


def test_pk51_an_applied_choice_says_going_to_and_a_missing_history_says_so():
    from remote_ci_monitor.core.render_text import render_queue_row, routing_choice_text

    applied = routing_choice_text(choice_doc("yielded", "fastest"))
    assert applied is not None and applied.startswith("going to linux-01")
    assert "not applied" not in applied
    none = routing_choice_text(choice_doc(r.CODE_NO_HISTORY))
    assert none == "first free machine — no history on linux-01"
    # 이유가 없는 코드(`best_here` 등)와 모르는 모양은 아무 말도 안 한다
    assert routing_choice_text(choice_doc(r.CODE_BEST_HERE)) is None
    assert routing_choice_text({"mode": 3}) is None
    assert routing_choice_text(None) is None
    # 다른 줄을 늘리지 않는다 — 없으면 오늘의 두 줄 그대로다
    assert len(render_queue_row(queued_row(None), None, None)) == 2
    assert len(render_queue_row(queued_row(choice_doc(r.CODE_WOULD_YIELD)), None, None)) == 3


# ── 득실 숫자(§4.2 의 표) ──────────────────────────────────────────────────────


def routed(
    i: int,
    *,
    code: str = r.CODE_WOULD_YIELD,
    actual: float = 1500,
    state: str = "succeeded",
    preset: str = "p",
    mode: str = "first-free",
    best_in: float | None = 500,
    took_in: float | None = 1500,
    took: str = "mac2",
    took_host: str = A_HOST,
    took_machine: str = r.LOCAL_NAME,
    yielded: float = 0,
) -> r.RoutedJob:
    """기록 시각을 기준으로 `actual` 초 뒤에 끝난 잡. 후보는 둘: 걸은 컴퓨터와 `linux-01`."""
    rec = {
        "v": 1,
        "mode": mode,
        "took": took,
        "took_host": took_host,
        "code": code,
        "best": B_WORKER,
        "yielded_seconds": yielded,
        "options": [
            {"host": B_HOST, "machine": B_WORKER, "finish_in": best_in, "expected": best_in,
             "source": "measured", "samples": 6, "cpu": "ok", "cpu_pct": 4.0},
            {"host": took_host, "machine": took_machine, "finish_in": took_in,
             "expected": took_in, "source": "measured", "samples": 6, "cpu": "ok", "cpu_pct": 4.0},
        ],
    }  # fmt: skip
    return r.RoutedJob(
        job_id=i,
        preset=preset,
        state=state,
        finished_at=at(actual),
        recorded_at=NOW,
        record=rec,
    )


def batch(decided: int, moved: int, **kw: Any) -> list[r.RoutedJob]:
    kept = {"code": r.CODE_BEST_HERE, "best_in": 900, **kw}
    out = [routed(i, **kw) for i in range(moved)]
    out += [routed(100 + i, **kept) for i in range(decided - moved)]
    return out


def line_of(rows: list[r.RoutedJob], **kw: Any) -> r.RoutingLine:
    (line,) = r.routing_stats(rows, **kw)
    return line


def test_pk77_ready_needs_fifty_decided_and_twenty_moved_and_a_positive_net():
    """PK77 — `decided` 49 · `moved` 20 · `net` 양수인 기록: `not enough runs`. `decided` 50:
    `yes`."""
    short = line_of(batch(49, 20))
    assert (short.decided, short.moved) == (49, 20)
    assert short.net is not None and short.net > 0
    assert short.ready == r.READY_NOT_ENOUGH
    enough = line_of(batch(50, 20))
    assert (enough.decided, enough.moved, enough.ready) == (50, 20, r.READY_YES)
    assert line_of(batch(50, 19)).ready == r.READY_NOT_ENOUGH


def test_pk77_a_non_positive_net_is_no_and_an_unmeasurable_error_is_not_enough():
    """모자라지 않은데 `net` 이 0 이하면 `no` 다. `error` 를 못 재면 `net` 은 null 이고 문턱을
    넘어도 `not enough runs` 다(PK127)."""
    # 옮겼다면 벌었을 시간이 음수 — 옮긴 쪽이 더 늦게 끝난 잡들
    worse = line_of(batch(50, 20, best_in=3000))
    assert worse.net is not None and worse.net <= 0
    assert worse.ready == r.READY_NO
    unmeasured = line_of(batch(50, 20, took_in=None))
    assert unmeasured.error is None and unmeasured.net is None
    assert unmeasured.ready == r.READY_NOT_ENOUGH


def test_the_numbers_saved_error_and_net():
    """`saved` 는 옮긴 잡의 (실제 끝 − best 후보의 예상 끝)의 합, `error` 는 걸은 컴퓨터 후보의
    (실제 끝 − 예상 끝) 절댓값의 중앙값, `net = saved − moved × error`."""
    rows = [
        routed(1, actual=1520),  # error 20, saved 1020
        routed(2, actual=1540),  # error 40, saved 1040
        routed(3, actual=1470, code=r.CODE_BEST_HERE),  # error 30, 옮기지 않았다
    ]
    line = line_of(rows)
    assert (line.decided, line.moved) == (3, 2)
    assert line.error == 30
    assert line.saved == 1020 + 1040
    assert line.net == 2060 - 2 * 30
    j = line.as_json()
    assert j["preset"] == "p" and j["mode"] == "first-free" and j["net"] == 2000
    assert set(j) == {
        "preset",
        "mode",
        "decided",
        "moved",
        "other",
        "error",
        "saved",
        "net",
        "ready",
    }


def test_cancelled_lost_and_timed_out_jobs_are_not_decided_but_counted_apart():
    rows = [routed(1), routed(2, state="cancelled"), routed(3, state="lost"),
            routed(4, state="timed_out"), routed(5, state="failed")]  # fmt: skip
    line = line_of(rows)
    assert (line.decided, line.other) == (2, 3)


def test_each_preset_and_each_mode_gets_its_own_line():
    rows = [routed(1, preset="a"), routed(2, preset="b"), routed(3, preset="a", mode="fastest",
            code=r.CODE_YIELDED)]  # fmt: skip
    lines = r.routing_stats(rows)
    assert {(x.preset, x.mode) for x in lines} == {("a", "first-free"), ("b", "first-free"),
                                                   ("a", "fastest")}  # fmt: skip
    fastest = next(x for x in lines if x.mode == "fastest")
    assert fastest.moved == 1


def test_a_yield_that_expired_counts_as_a_loss_of_the_waited_time():
    """적용한 뒤 `yield_expired` 로 끝난 잡은 양보한 시간만큼 음수로 센다."""
    lost = routed(1, mode="fastest", code=r.CODE_YIELD_EXPIRED, yielded=300, actual=1500)
    line = line_of([lost])
    assert (line.moved, line.saved) == (1, -300)


def test_pk100_error_is_measured_on_the_candidate_of_the_computer_that_took_the_job():
    """PK100 — 같은 `host_key` 의 `@local` 과 원격 워커, 다른 컴퓨터 하나. 원격 워커가 집었고 그
    컴퓨터 후보의 `machine` 은 `@local` 이다: `took_host` 가 그 컴퓨터의 `host` 와 같고 `error`
    는 그 후보의 예상 끝으로 계산된다."""
    rows = [routed(1, took="build-02", took_host=A_HOST, took_machine="@local", actual=1530)]
    line = line_of(rows)
    assert line.error == 30  # 걸은 컴퓨터(A) 후보의 예상 1500 과 실제 1530 의 차이
    assert rows[0].record["took"] != rows[0].record["options"][1]["machine"]


def test_the_stats_only_count_jobs_finished_after_since():
    rows = [routed(1, actual=1500), routed(2, actual=-86400 * 3)]
    assert line_of(rows, since=at(-86400)).decided == 1
    assert line_of(rows).decided == 2


def test_a_record_the_reader_does_not_know_is_skipped():
    bad = r.RoutedJob(9, "p", "succeeded", at(10), NOW, {"v": 99})
    junk = r.RoutedJob(10, "p", "succeeded", at(10), NOW, {"v": 1, "options": "nope"})
    assert r.routing_stats([bad, junk, routed(1)])[0].decided == 1


# ── 서버: claim 뒤에 한 줄을 적는다 ─────────────────────────────────────────────

from test_server_m5n import HOST_B, HOST_C, M5nServer  # noqa: E402 — 위의 순수 시험이 먼저 읽히게

PRESET = "anywhere"
FAST, SLOW = "mac2-worker", "build-02"  # 빠른 컴퓨터 HOST_C · 느린 컴퓨터 HOST_B


@pytest.fixture
def rs(tmp_path):
    s = M5nServer(tmp_path)
    yield s
    s.close()


def history(rs: M5nServer, seconds: float, *, host_key: str, who: str, n: int = 3) -> None:
    """`anywhere` 를 그 컴퓨터에서 돌려 끝낸 잡 n 개 — 그 컴퓨터의 실측 표본이 된다."""
    from remote_ci_monitor.core.model import Requester, Source

    for i in range(n):
        start = rs.clock() - timedelta(hours=2 + i)
        made = rs.store.create_job(
            preset=PRESET,
            inputs={},
            key=PRESET,
            concurrency_group=None,
            source=Source(mode="tree", tree_hash=f"h-{host_key}-{seconds}-{i}"),
            requester=Requester(name="alice-laptop", label="alice@host"),
            timeout_seconds=600,
            join_key=None,
            now=start - timedelta(seconds=5),
            state=QUEUED,
        )
        cols = {
            "state": "succeeded",
            "started_at": start.timestamp(),
            "finished_at": (start + timedelta(seconds=seconds)).timestamp(),
            "host_key": host_key,
            "worker_name": who,
        }
        sql = ", ".join(f"{k}=?" for k in cols)
        rs.store._conn().execute(f"UPDATE jobs SET {sql} WHERE id=?", (*cols.values(), made.id))
    rs.app._mark_medians_dirty()
    rs.app._mark_dirty()


def cpu_sample(rs: M5nServer, who: str, busy=(10.0, 10.0, 10.0), *, age: float = 0.0):
    now = rs.app.now_fn()
    hist = tuple(
        {"at": iso(now - timedelta(seconds=age + 5 * (len(busy) - 1 - i))), "cpu_busy": v}
        for i, v in enumerate(busy)
    )
    rs.app._worker_samples[who] = HostSample(
        name=who,
        source="worker",
        sampled_at=now - timedelta(seconds=age),
        interval_seconds=5.0,
        os="linux",
        cpu={"busy": busy[-1]},
        history=hist,
    )


def two_computers(rs: M5nServer, *, with_history: bool = True) -> None:
    """느린 컴퓨터(build-02 · HOST_B)와 빠른 컴퓨터(mac2-worker · HOST_C). 둘 다 `anywhere` 를
    받는다."""
    rs.reported(SLOW, host_key=HOST_B)
    rs.reported(FAST, host_key=HOST_C)
    if with_history:
        history(rs, 600, host_key=HOST_B, who=SLOW)
        history(rs, 300, host_key=HOST_C, who=FAST)


def routing_events(rs: M5nServer, jid: int) -> list[dict[str, Any]]:
    rows = (
        rs.store._conn()
        .execute("SELECT payload FROM events WHERE job_id=? AND kind='routing' ORDER BY id", (jid,))
        .fetchall()
    )
    return [json.loads(row["payload"]) for row in rows]


def test_pk38_a_claimed_any_capable_job_leaves_exactly_one_record_and_finishing_adds_none(rs):
    """PK38 — `any-capable` 잡이 집히고 끝난다: 그 잡의 `routing` 기록이 하나다."""
    two_computers(rs)
    rs.claim(FAST)  # 일이 없어 204 — 이 레인이 물었다는 것이 남는다
    jid = rs.queued(PRESET)
    status, body = rs.claim(SLOW)
    assert status == 200 and int(body["job"]["id"]) == jid
    (rec,) = routing_events(rs, jid)
    assert (rec["took"], rec["took_host"]) == (SLOW, HOST_B)
    assert {o["machine"] for o in rec["options"]} == {SLOW, FAST}
    assert rs.finish(SLOW, jid, "succeeded", exit_code=0)[0] == 200
    assert len(routing_events(rs, jid)) == 1


def test_pk26_the_other_computers_sample_age_at_the_threshold_is_known_one_second_more_is_not(rs):
    """PK26 — 다른 컴퓨터의 표본 나이가 문턱과 정확히 같다 · 문턱을 1초 넘었다: 같으면 CPU 를 아는
    것으로 쓰고(양보 계획) 넘으면 `cpu_unknown` 이고 묻는 쪽이 집는다."""
    two_computers(rs)
    limit = rs.app.admission_config(remote=True).stale_seconds
    codes = []
    for age in (limit, limit + 1):
        cpu_sample(rs, SLOW)
        cpu_sample(rs, FAST, age=age)
        assert rs.claim(FAST)[0] == 204  # 일이 없다 — 이 레인이 물었다는 것만 남는다
        jid = rs.queued(PRESET)
        known = rs.app.routing_cpu(rs.app.now_fn()).get(HOST_C, UNKNOWN)
        assert known.state == ("ok" if age == limit else "unknown")
        status, _ = rs.claim(SLOW)
        assert status == 200
        codes.append(routing_events(rs, jid)[0]["code"])
        rs.finish(SLOW, jid, "succeeded", exit_code=0)
    assert codes == [r.CODE_WOULD_YIELD, r.CODE_CPU_UNKNOWN]


def test_pk95_a_stale_sample_has_a_null_cpu_pct_in_the_server_record(rs):
    two_computers(rs)
    cpu_sample(rs, SLOW, busy=(12.0, 30.0, 18.0))
    cpu_sample(rs, FAST, busy=(5.0, 5.0, 5.0), age=60)
    jid = rs.queued(PRESET)
    assert rs.claim(SLOW)[0] == 200
    options = {o["machine"]: o for o in routing_events(rs, jid)[0]["options"]}
    assert (options[SLOW]["cpu"], options[SLOW]["cpu_pct"]) == ("ok", 30.0)
    assert (options[FAST]["cpu"], options[FAST]["cpu_pct"]) == ("unknown", None)


def test_pk32_the_local_lane_and_a_remote_worker_of_one_computer_are_one_candidate(rs):
    """PK32 — 서버: 같은 컴퓨터의 `@local` 과 원격 워커가 모두 받고 다른 컴퓨터는 없다."""
    rs.app.measure_capabilities()
    here = rs.app.local_host_key()
    rs.reported(SLOW, host_key=here)
    jid = rs.queued(PRESET)
    assert rs.claim(SLOW)[0] == 200
    (rec,) = routing_events(rs, jid)
    assert rec["code"] == r.CODE_ONE_MACHINE
    assert [o["host"] for o in rec["options"]] == [here]


def test_a_job_the_plan_did_not_contain_is_recorded_not_planned(rs, monkeypatch):
    two_computers(rs)
    jid = rs.queued(PRESET)
    monkeypatch.setattr(type(rs.app), "routing_plan", lambda self, job, now: {})
    assert rs.claim(SLOW)[0] == 200
    (rec,) = routing_events(rs, jid)
    assert rec["code"] == r.CODE_NOT_PLANNED and rec["options"] == []


def test_pool_jobs_and_targeted_jobs_leave_no_record(rs):
    rs.reported(SLOW, host_key=HOST_B)
    pooled = rs.queued("needtool")  # 풀 mac2 의 프리셋
    assert rs.claim(SLOW)[0] == 200
    assert routing_events(rs, pooled) == []


def run_claims(tmp_path, *, recording: bool, monkeypatch) -> list[Any]:
    """같은 일을 같은 차례로 — 기록 코드를 빼거나 두고 누가 무엇을 집는지만 남긴다."""
    s = M5nServer(tmp_path)
    try:
        if not recording:
            monkeypatch.setattr(type(s.app), "routing_plan", lambda self, job, now: {})
            monkeypatch.setattr(type(s.app), "record_routing", lambda self, *a, **k: None)
        two_computers(s)
        cpu_sample(s, SLOW)
        cpu_sample(s, FAST)
        ids = [s.queued(PRESET) for _ in range(3)]
        out: list[Any] = []
        for who in (SLOW, FAST, SLOW, FAST):
            status, body = s.claim(who)
            took = int(body["job"]["id"]) if status == 200 else None
            out.append((who, status, None if took is None else took - ids[0]))
            if took is not None:
                assert s.finish(who, took, "succeeded", exit_code=0)[0] == 200
            s.clock.advance(1)
        recorded = [len(routing_events(s, i)) for i in ids]
        assert recorded == ([1, 1, 1] if recording else [0, 0, 0])
        return out
    finally:
        s.close()


def test_pk24_recording_changes_neither_who_takes_a_job_nor_the_order(tmp_path, monkeypatch):
    """PK24 — 기록만 하는 설정(`first-free`)으로 정해진 잡 묶음을 돌린다. 다른 컴퓨터가 더 빠르다고
    나온다: 집는 워커와 차례가 기록 코드를 뺀 판과 같다."""
    (tmp_path / "a").mkdir()
    (tmp_path / "b").mkdir()
    with_it = run_claims(tmp_path / "a", recording=True, monkeypatch=monkeypatch)
    without = run_claims(tmp_path / "b", recording=False, monkeypatch=monkeypatch)
    assert with_it == without
    assert [row[1] for row in with_it] == [200, 200, 200, 204]
    assert [row[2] for row in with_it if row[2] is not None] == [0, 1, 2]


def test_pk78_a_failing_write_does_not_change_the_claim_and_logs_once(rs, monkeypatch):
    """PK78 — 기록을 쓰는 DB 트랜잭션이 실패한다: 잡은 오늘처럼 워커에 간다. 오류는 로그에 한
    번이다."""
    two_computers(rs)
    lines: list[str] = []
    monkeypatch.setattr(rs.app, "log", lines.append)

    def boom(*a: Any, **k: Any):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(rs.store, "record_routing", boom)
    jid = rs.queued(PRESET)
    status, body = rs.claim(SLOW)
    assert status == 200 and int(body["job"]["id"]) == jid
    assert rs.store.get_job(jid).state == RUNNING
    assert [line for line in lines if "routing" in line] != []
    assert len([line for line in lines if "routing" in line]) == 1


def test_a_plan_that_cannot_be_built_does_not_stop_the_claim(rs, monkeypatch):
    two_computers(rs)

    def boom(*a: Any, **k: Any):
        raise RuntimeError("queue calculation failed")

    monkeypatch.setattr(type(rs.app), "_queue_rows", boom)
    jid = rs.queued(PRESET)
    status, body = rs.claim(SLOW)
    assert status == 200 and int(body["job"]["id"]) == jid
    (rec,) = routing_events(rs, jid)
    assert rec["code"] == r.CODE_NOT_PLANNED


def test_pk52_status_and_the_job_document_carry_both_keys_and_schema_version_stays_1(rs):
    """PK52 — 대기 행의 `/api/status` 와 잡 문서: `routing_choice` 에 `mode` · `machine` ·
    후보마다의 `finish_in_seconds` 가 있다. `schema_version` 은 1 이다."""
    two_computers(rs)
    jid = rs.queued(PRESET)
    status = rs.status()
    assert status["schema_version"] == 1
    row = rs.row(jid)
    assert row["expected_lane"] is not None
    assert set(row["expected_lane"]) == {"worker", "lane"}
    choice = row["routing_choice"]
    assert choice["mode"] == "first-free" and choice["until"] is None
    assert {o["machine"] for o in choice["options"]} == {SLOW, FAST}
    assert all(isinstance(o["finish_in_seconds"], int) for o in choice["options"])
    assert choice["machine"] in {SLOW, FAST}
    one = rs.view(jid)
    assert one["routing_choice"] == choice and one["expected_lane"] == row["expected_lane"]
    # 풀 잡에는 선택이 없다
    pooled = rs.queued("needtool")
    assert rs.row(pooled)["routing_choice"] is None


def test_pk52_a_finished_job_shows_the_recorded_choice_in_recent_and_the_job_document(rs):
    two_computers(rs)
    jid = rs.queued(PRESET)
    assert rs.claim(SLOW)[0] == 200
    running = rs.row(jid)
    assert running["routing_choice"]["mode"] == "first-free"
    assert running["expected_lane"] is None
    assert rs.finish(SLOW, jid, "succeeded", exit_code=0)[0] == 200
    recent = {j["id"]: j for p in rs.status()["pools"] for j in p["recent"] or []}[jid]
    assert recent["routing_choice"]["mode"] == "first-free"
    assert recent["expected_lane"] is None
    assert rs.view(jid)["routing_choice"] == recent["routing_choice"]


def test_a_status_document_still_goes_out_when_the_choice_cannot_be_built(rs, monkeypatch):
    two_computers(rs)
    jid = rs.queued(PRESET)

    def boom(*a: Any, **k: Any):
        raise RuntimeError("no plan today")

    monkeypatch.setattr(type(rs.app), "plan_from_rows", boom)
    assert rs.row(jid)["routing_choice"] is None
    assert rs.machines_doc()["machines"]
    assert rs.spec(SLOW)[0] == 200


def test_pk60_an_old_database_opens_with_the_same_version_and_counts(tmp_path):
    """PK60 — v27 DB 사본을 새 빌드로 연다: `user_version` 이 27 그대로이고 잡 · 사건 · 토큰의 수가
    같다."""
    from remote_ci_monitor.store import Store

    s = M5nServer(tmp_path)
    try:
        two_computers(s)
        s.queued(PRESET)
        s.claim(SLOW)

        def counts(store: Store) -> dict[str, int]:
            con = store._conn()
            return {
                "version": con.execute("PRAGMA user_version").fetchone()[0],
                **{
                    t: con.execute(f"SELECT COUNT(*) FROM {t}").fetchone()[0]
                    for t in ("jobs", "events", "tokens")
                },
            }

        before = counts(s.store)
        again = Store(s.cfg.data_dir / "rcm.sqlite3")  # 새 빌드가 같은 DB 를 연다
        try:
            assert counts(again) == before
        finally:
            again.close()
        assert before["version"] == 28 and before["events"] > 0  # M19 가 올렸다
    finally:
        s.close()


def test_pk55_the_queue_calculation_still_equals_the_frozen_golden():
    """PK55 — 새 키가 하나도 없는 설정: 큐 계산이 골든과 같다. 더한 열쇠 두 개 말고 행의 열쇠는
    그대로다."""
    import test_queue_m5n as golden

    assert golden._mismatches(golden.per_pool_rows) == []
    rows = compute_queue(
        [job(1)], workers=[wi(None, A_HOST)], paused=False, medians={}, presets=PRESETS,
        cfg=CFG, now=JF_NOW,
    )  # fmt: skip
    doc = queue_row_json(rows[0])
    assert doc["expected_lane"] == {"worker": "@local", "lane": 1}
    assert doc["routing_choice"] is None


# ── `GET /api/routing` · `rcm machines --decisions` ─────────────────────────────


def seed_records(rs: M5nServer, n: int, *, moved: int) -> None:
    """끝난 잡 n 개와 그 잡의 `routing` 기록 — 득실 숫자가 읽는 것을 DB 에 직접 둔다."""
    from remote_ci_monitor.core.model import Requester, Source

    for i in range(n):
        made = rs.store.create_job(
            preset=PRESET, inputs={}, key=PRESET, concurrency_group=None,
            source=Source(mode="tree", tree_hash=f"seed-{i}"),
            requester=Requester(name="alice-laptop", label="alice@host"),
            timeout_seconds=600, join_key=None, now=rs.clock() - timedelta(hours=3),
            state=QUEUED,
        )  # fmt: skip
        start = rs.clock() - timedelta(hours=2)
        done = start + timedelta(seconds=1500)
        rs.store._conn().execute(
            "UPDATE jobs SET state='succeeded', started_at=?, finished_at=? WHERE id=?",
            (start.timestamp(), done.timestamp(), made.id),
        )
        rec = routed(i, code=r.CODE_WOULD_YIELD if i < moved else r.CODE_BEST_HERE,
                     best_in=500 if i < moved else 900).record  # fmt: skip
        rs.store._conn().execute(
            "INSERT INTO events (job_id, at, kind, payload) VALUES (?, ?, 'routing', ?)",
            (made.id, start.timestamp(), json.dumps(rec)),
        )
    rs.app._mark_dirty()


def test_the_routing_route_gives_one_line_per_preset_and_mode_and_asks_for_a_sane_window(rs):
    seed_records(rs, 3, moved=2)
    status, doc = rs.req("GET", "/api/routing?days=14")
    assert status == 200, doc
    assert doc["days"] == 14
    (line,) = doc["presets"]
    assert (line["preset"], line["mode"], line["decided"], line["moved"]) == (
        PRESET,
        "first-free",
        3,
        2,
    )
    assert line["ready"] == r.READY_NOT_ENOUGH
    assert rs.req("GET", "/api/routing")[1]["days"] == 14
    for bad in ("0", "46", "x", "-1", "1.5"):
        assert rs.req("GET", f"/api/routing?days={bad}")[0] == 400, bad
    assert rs.req("GET", "/api/routing?days=45")[0] == 200
    assert rs.req("POST", "/api/routing", token="alice", json_body={})[0] == 405


def test_the_routing_route_is_read_like_machines_and_hides_from_worker_tokens(rs):
    assert rs.req("GET", "/api/routing", token="alice")[0] == 200
    assert rs.req("GET", "/api/routing", token=SLOW)[0] == 403  # 워커 토큰은 읽기 API 를 못 쓴다
    assert rs.req("POST", "/api/routing", body=b"{}", raw=True)[0] in (401, 403, 405)


def test_the_routing_document_carries_only_numbers_and_names(rs):
    seed_records(rs, 2, moved=1)
    text = json.dumps(rs.req("GET", "/api/routing")[1])
    assert HOST_B not in text and HOST_C not in text


def client_config(rs: M5nServer, tmp_path) -> list[str]:
    """운영의 client.toml 을 열지 않게 시험 서버를 가리키는 설정 파일을 준다."""
    path = tmp_path / "client.toml"
    path.write_text(f'server = "http://127.0.0.1:{rs.port}"\ntoken = "{rs.tokens["alice"]}"\n')
    path.chmod(0o600)
    return ["machines", "--decisions", "--client-config", str(path)]


def test_rcm_machines_decisions_prints_one_line_per_preset_and_json_is_the_document(
    rs, capsys, tmp_path
):
    from remote_ci_monitor import cli

    seed_records(rs, 3, moved=2)
    base = client_config(rs, tmp_path)
    assert cli.main([*base, "--days", "7"]) == 0
    out = capsys.readouterr().out
    assert PRESET in out and "first-free" in out and "not enough runs" in out
    assert cli.main([*base, "--json"]) == 0
    doc = json.loads(capsys.readouterr().out)
    assert doc["days"] == 14 and doc["presets"][0]["preset"] == PRESET


def test_rcm_machines_decisions_says_when_nothing_was_recorded_yet(rs, capsys, tmp_path):
    from remote_ci_monitor import cli

    assert cli.main(client_config(rs, tmp_path)) == 0
    assert "no routing records" in capsys.readouterr().out


def test_the_parser_knows_decisions_and_days():
    from remote_ci_monitor import cli

    args = cli.build_parser().parse_args(["machines", "--decisions", "--days", "7"])
    assert args.decisions is True and args.days == 7
    plain = cli.build_parser().parse_args(["machines"])
    assert plain.decisions is False and plain.days == 14


# ── 앞 검토가 남긴 것 ──────────────────────────────────────────────────────────


def test_refresh_preset_paths_reads_the_preset_list_once(rs):
    """프리셋 목록을 두 번 읽으면 그 사이에 설정을 갈아 끼운 reload 가 끼어 두 읽기가 다른
    목록이 되고 `fresh[key]` 가 KeyError 로 선다."""

    class Counting:
        def __init__(self, inner):
            self._inner = inner
            self.reads = 0

        @property
        def presets(self):
            self.reads += 1
            return self._inner.presets

        def __getattr__(self, name):
            return getattr(self._inner, name)

    counting = Counting(rs.app.config)
    rs.app.config = counting
    rs.app.refresh_preset_paths()
    assert counting.reads == 1


def test_the_reload_docstring_does_not_promise_a_re_entrant_inner_call():
    """안쪽 잠금은 없어졌다(꽂는 구간은 본문을 한 단계 내어 쓴다) — 「안쪽 호출은 다시 들어간다」는
    지금 말이 아니다."""
    from remote_ci_monitor.server import App

    doc = App.reload_config.__doc__ or ""
    assert "재진입" not in doc and "안쪽 호출" not in doc


TOOL_PRESETS = """
[[presets]]
name = "linux-only"
placement = "any-capable"
requires = ["rcm-m7-linux-tool"]
argv = ["true"]
[presets.needs]
os = ["linux"]

[[presets]]
name = "anywhere-tool"
placement = "any-capable"
requires = ["rcm-m7-any-tool"]
argv = ["true"]

[[tools]]
name = "rcm-m7-linux-tool"
version_probe = "linuxprobe"

[[tools]]
name = "rcm-m7-any-tool"
version_probe = "anyprobe"
"""


def test_the_server_does_not_count_the_tools_of_a_preset_that_cannot_come_to_this_computer(
    tmp_path,
):
    """`needs.os` 가 이 컴퓨터와 맞지 않는 프리셋의 도구는 「이 컴퓨터에 적용되는 프로브」에 들지
    않는다. 비밀이 필요한 역할 프리셋도 같다. 컴퓨터의 OS 를 모르면 지금처럼 센다."""
    probes = (
        '[[probes]]\nname = "linuxprobe"\nargv = ["true"]\n'
        '[[probes]]\nname = "anyprobe"\nargv = ["true"]\n'
    )
    s = M5nServer(
        tmp_path,
        probes=probes,
        presets=TOOL_PRESETS + '\n[repos.release.presets]\nupload = "anywhere-tool"\n',
    )
    try:
        s.generation(SLOW)
        now = s.app.now_fn()
        view = next(v for v in s.app.machine_views(now) if v.id == SLOW)
        s.app._worker_samples[SLOW] = HostSample(
            name=SLOW, source="worker", sampled_at=now, interval_seconds=5.0, os="darwin"
        )
        applying = s.app._applying_probes("mac2", view, now)
        assert "linuxprobe" not in applying  # needs.os = linux 인데 이 컴퓨터는 darwin
        assert "anyprobe" not in applying  # 비밀이 필요한 역할 프리셋
        s.app._worker_samples[SLOW] = replace(s.app._worker_samples[SLOW], os="linux")
        assert "linuxprobe" in s.app._applying_probes("mac2", view, now)
        s.app._worker_samples.pop(SLOW)
        assert "linuxprobe" in s.app._applying_probes("mac2", view, now)  # 모르면 센다
    finally:
        s.close()


# 워커의 `rcm doctor` — `test_tool_versions_m8` 의 고정물을 가져다 쓴다
from test_doctor_cli import LACK, env, script, spec_doc, srv, svcbin, worker  # noqa: E402,F401
from test_doctor_cli import preset as doctor_preset  # noqa: E402
from test_tool_versions_m8 import sub  # noqa: E402,F401


def test_doctor_does_not_ask_to_install_what_a_preset_that_cannot_come_needs(
    sub,  # noqa: F811 — 가져온 고정물
    capsys,
):
    """`needs_os` 가 이 컴퓨터와 맞지 않거나 비밀이 필요한 역할 프리셋의 도구는 「설치할 것」에 들지
    않는다. 설치해도 그 프리셋은 오지 않는다."""
    base = {**doctor_preset("p", placement="any-capable", requires=(LACK,)), "role": False}
    sub.spec(base)
    _code, doc = sub.run(capsys)
    # 도구가 없어서만 못 온다 — 설치하면 온다
    assert [i["tool"] for i in doc["to_install"]] == [LACK]
    sub.spec({**base, "needs_os": ["linux"]})  # 이 컴퓨터는 darwin 이다
    _code, doc = sub.run(capsys)
    assert doc["to_install"] == []
    sub.spec({**base, "role": True})
    _code, doc = sub.run(capsys)
    assert doc["to_install"] == []


# ── 2라운드: 검증의 지적(review-1.md) ──────────────────────────────────────────


def busy_and_idle_options() -> r.PlanEntry:
    """묻는 컴퓨터 A 는 레인 1 에서 250초 뒤에 비고(끝 550), 상대 B 는 지금 놀아 400초에 끝난다."""
    options = (
        opt(B_HOST, B_WORKER, start=0, end=400),
        RouteOption(A_HOST, None, 1, at(250), at(550), 300.0, "measured", 6, True),
    )
    cpu = {A_HOST: OK, B_HOST: OK}
    return r.PlanEntry(
        options=options,
        verdicts=r.choose(
            options, now=NOW, cpu=cpu, lanes=FRESH, group_queued=False, first_yield_at=NOW
        ),
        cpu=cpu,
        best_host=B_HOST,
        lanes=FRESH,
    )


def test_r2_1_the_record_is_judged_on_the_lane_that_really_took_the_job():
    """검증 1 — 계획은 claim 앞에서 만든다. 부하로 멈췄던 레인 2 가 이번에 들어와 잡을 집었는데
    계획은
    그 컴퓨터의 다른 레인(250초 뒤에 빈다)을 후보로 갖고 있었다. 기록은 집은 레인(시작 = 지금)으로
    다시 판정한다: 550초가 아니라 300초에 끝나므로 `best_here` 다."""
    plan = busy_and_idle_options()
    assert plan.verdicts[A_HOST].code == r.CODE_WOULD_YIELD  # 낡은 계획의 답
    taken = r.taken_by(plan, host=A_HOST, worker=None, lane=2, now=NOW)
    assert taken.verdicts[A_HOST].code == r.CODE_BEST_HERE
    rec = r.routing_record(taken, now=NOW, took=r.LOCAL_NAME, took_host=A_HOST)
    mine = next(o for o in rec["options"] if o["host"] == A_HOST)
    assert (mine["finish_in"], rec["code"]) == (300, r.CODE_BEST_HERE)
    # 다른 컴퓨터의 후보와 계획 자체는 건드리지 않는다
    assert next(o for o in plan.options if o.host == A_HOST).lane == 1
    # 후보에 없는 컴퓨터가 집었으면 계획을 그대로 둔다
    assert r.taken_by(plan, host="hZ", worker="x", lane=1, now=NOW) == plan


def test_r2_1_a_lane_that_was_held_at_the_plan_and_admitted_now_is_recorded_as_itself(rs):
    """검증 1 의 서버 쪽 — `admission = "load"` 인 서버에서 워커 레인 2 가 CPU 때문에 멈췄다가
    이번에
    들어온다. 레인 1 은 앞 잡이 돌고 있어 계획의 후보는 레인 1(끝이 1200초 뒤)이다. 기록의 그 컴퓨터
    후보는 집은 레인의 600초여야 한다."""
    rs.app.config.server.admission = "load"
    rs.reported(FAST, host_key=HOST_C)
    gen = rs.generation(SLOW, lanes=2)
    assert rs.report(SLOW, gen, host_key=HOST_B)[0] == 200
    history(rs, 600, host_key=HOST_B, who=SLOW)
    history(rs, 300, host_key=HOST_C, who=FAST)
    first = rs.queued(PRESET)
    assert rs.claim(SLOW, 1)[0] == 200  # 레인 1 이 앞 잡을 돌린다
    second = rs.queued(PRESET)
    rs.clock.advance(40)  # 쿨다운(30초)이 지난다
    cpu_sample(rs, SLOW, busy=(95.0, 95.0, 95.0))
    assert rs.claim(SLOW, 2)[0] == 204  # 레인 2 가 부하로 멈춘다 — 계획은 이 레인을 뺀다
    rs.clock.advance(1)  # 0.2초 안의 계획은 같이 쓰므로 그 나이를 넘긴다
    cpu_sample(rs, SLOW, busy=(10.0, 10.0, 10.0))
    status, body = rs.claim(SLOW, 2)
    assert status == 200 and int(body["job"]["id"]) == second
    (rec,) = routing_events(rs, second)
    mine = next(o for o in rec["options"] if o["machine"] == SLOW)
    assert mine["finish_in"] == 600, rec
    assert routing_events(rs, first)  # 앞 잡도 기록이 있다


def test_r2_6_a_tie_never_names_the_asker_as_the_best():
    """검증 6 — 묻는 쪽이 바쁘고 같은 시각에 끝나면 `would_yield` 다. `best` 는 양보하는 상대이지
    이름순으로 앞선 묻는 컴퓨터가 아니다."""
    options = (opt(A_HOST, None, end=600), opt(B_HOST, B_WORKER, end=600))
    cpu = {A_HOST: BUSY, B_HOST: OK}
    plan = r.PlanEntry(
        options=options,
        verdicts=r.choose(
            options, now=NOW, cpu=cpu, lanes=FRESH, group_queued=False, first_yield_at=NOW
        ),
        cpu=cpu,
        best_host=A_HOST,  # 이름순 — 동률이면 묻는 쪽이 앞선다
    )
    assert plan.verdicts[A_HOST].code == r.CODE_WOULD_YIELD
    rec = r.routing_record(plan, now=NOW, took=r.LOCAL_NAME, took_host=A_HOST)
    assert rec["best"] == B_WORKER
    assert r.choice_from_record(rec)["machine"] == B_WORKER  # type: ignore[index]


def test_r2_5_a_device_being_removed_is_not_a_target():
    """검증 5 — 삭제 중인 기기는 양보의 상대가 아니다(조건 8). 일하는 레인이어도 그렇다."""
    got = verdicts(pair(), lanes={(B_WORKER, 1): r.LaneFacts(asked_age=1.0, removing=True)})
    assert got[A_HOST].code == r.CODE_TARGET_UNSURE
    busy_lane = pair(start=100)
    got = verdicts(busy_lane, lanes={(B_WORKER, 1): r.LaneFacts(removing=True)})
    assert got[A_HOST].code == r.CODE_TARGET_UNSURE


def test_r2_5_the_server_marks_the_lanes_of_a_device_being_removed(rs):
    from remote_ci_monitor.core import devices as device_rules

    two_computers(rs)
    token = rs.store.token_row(SLOW)
    mark = json.dumps({"created_at": device_rules.connected_at_text(token.created_at)})
    rs.store._conn().execute(
        "INSERT INTO server_state (key, value) VALUES (?, ?)",
        (device_rules.removal_key(SLOW), mark),
    )
    lanes = rs.app.routing_lanes(rs.app.now_fn())
    assert lanes[(SLOW, 1)].removing is True
    assert lanes[(FAST, 1)].removing is False


def test_r2_4_a_remote_lane_that_just_finished_a_job_counts_as_just_freed(rs):
    """검증 4 — 원격 레인이 방금 비었는지는 등록 시각이 아니라 마지막 잡이 끝난 시각으로 본다."""
    two_computers(rs)
    jid = rs.queued(PRESET)
    assert rs.claim(SLOW)[0] == 200
    assert rs.finish(SLOW, jid, "succeeded", exit_code=0)[0] == 200
    rs.clock.advance(5)
    lane = rs.app.routing_lanes(rs.app.now_fn())[(SLOW, 1)]
    assert lane.idle_age == 5.0
    rs.clock.advance(600)
    for who in (SLOW, FAST):
        assert rs.heartbeat(who, jobs=[])[0] == 200  # 살아 있다
    lanes = rs.app.routing_lanes(rs.app.now_fn())
    assert lanes[(SLOW, 1)].idle_age is None
    # 한 번도 일하지 않은 레인은 등록 뒤로 오래 놀았을 뿐이다 — 방금 빈 것이 아니다
    assert lanes[(FAST, 1)].idle_age is None


def test_r2_2_without_a_waiting_any_capable_job_a_claim_never_reads_the_status_snapshot(
    rs, monkeypatch
):
    """검증 2 — 로컬 레인은 0.5초마다 묻는다. 기다리는 `any-capable` 잡이 없으면 스냅샷을 읽지
    않는다."""
    two_computers(rs)

    reads: list[int] = []
    real = type(rs.app)._snapshot

    def counting(self: Any, **kw: Any):
        reads.append(1)
        return real(self, **kw)

    monkeypatch.setattr(type(rs.app), "_snapshot", counting)
    pooled = rs.queued("needtool")  # 풀 잡만 기다린다
    reads.clear()
    assert rs.app.routing_plan(rs.store.get_job(pooled), rs.app.now_fn()) == {}
    assert rs.claim(SLOW)[0] == 200  # 풀 잡을 집는 claim 도 스냅샷을 읽지 않는다
    assert reads == []
    assert routing_events(rs, pooled) == []


@pytest.mark.parametrize("lock", ["_plan_lock", "_snap_lock"])
def test_r2_2_a_busy_calculation_never_holds_a_claim_back(rs, monkeypatch, lock):
    """검증 2 — 계획의 잠금을 짧은 시한으로 얻고, 못 얻으면 계획 없이 간다(그 잡은 `not_planned`).
    느린 계산은 시험이 잠금을 붙잡고 있는 것으로 흉내 낸다."""
    from remote_ci_monitor import server

    monkeypatch.setattr(server, "ROUTING_LOCK_SECONDS", 0.01)
    two_computers(rs)
    jid = rs.queued(PRESET)
    if lock == "_snap_lock":
        # 다른 요청이 스냅샷을 읽는 중이다. claim 은 끝난 뒤 스냅샷을 더럽히려고 같은 잠금을 쓰므로
        # 계획만 따로 본다 — 기다리지 않고 빈 계획이다
        with rs.app._snap_lock:
            assert rs.app.routing_plan(rs.store.get_job(jid), rs.app.now_fn()) == {}
        return
    with getattr(rs.app, lock):
        status, body = rs.claim(SLOW)
    assert status == 200 and int(body["job"]["id"]) == jid
    (rec,) = routing_events(rs, jid)
    assert rec["code"] == r.CODE_NOT_PLANNED


def test_r2_7_a_queue_that_cannot_be_read_is_logged_once(rs, monkeypatch):
    """검증 7 — 스냅샷이 큐를 못 읽으면 `snap.jobs` 가 비어 계획이 소리 없이 비었다."""
    two_computers(rs)
    jid = rs.queued(PRESET)
    lines: list[str] = []
    monkeypatch.setattr(rs.app, "log", lines.append)
    real = type(rs.app)._snapshot

    def broken(self: Any, **kw: Any):
        return replace(real(self, **kw), jobs=[], queue_error="cannot read the queue")

    monkeypatch.setattr(type(rs.app), "_snapshot", broken)
    job = rs.store.get_job(jid)
    assert rs.app.routing_plan(job, rs.app.now_fn()) == {}
    assert rs.app.routing_plan(job, rs.app.now_fn()) == {}
    assert len([x for x in lines if "routing plan failed" in x]) == 1


def test_r2_3_the_routing_rows_query_starts_from_the_jobs_of_the_window(rs):
    """검증 3 — `events` 전체를 훑지 않는다. 질의 계획의 첫 표는 `jobs_finished` 색인으로 찾는
    `jobs` 이고
    `events` 는 `job_id` 로 찾는다."""
    from remote_ci_monitor import store as store_module

    two_computers(rs)
    plan = " | ".join(
        row["detail"]
        for row in rs.store._conn().execute(
            "EXPLAIN QUERY PLAN " + store_module.ROUTING_ROWS_SQL, ("routing", 0.0)
        )
    )
    first, _, rest = plan.partition(" | ")
    assert "jobs" in first and "jobs_finished" in first, plan
    assert "events_job" in rest and "SCAN" not in rest, plan


def test_r2_6_the_v0_16_0_database_opens_and_keeps_its_schema(tmp_path):
    """옛 판(v0.16.0)이 만든 DB — 그 판의 `store.py` 가 만든 표와 색인을 `tests/fixtures` 에
    덤프해 두었다
    (`sqlite_master` 의 `sql`). 새 빌드가 그 파일을 열어 마이그레이션 없이 쓰고, 기록을 적고
    읽고, 표와
    색인을 하나도 바꾸지 않는다."""
    from pathlib import Path

    from remote_ci_monitor.core.model import Requester, Source
    from remote_ci_monitor.store import DB_VERSION, Store

    schema = (Path(__file__).parent / "fixtures" / "db_v0_16_0_schema.sql").read_text()
    path = tmp_path / "old.sqlite3"
    con = sqlite3.connect(path)
    con.executescript(schema)
    con.execute(f"PRAGMA user_version={DB_VERSION}")
    con.commit()
    before = sorted(tuple(x) for x in con.execute("SELECT type, name, sql FROM sqlite_master"))
    con.close()
    store = Store(path)
    try:
        made = store.create_job(
            preset=PRESET, inputs={}, key=PRESET, concurrency_group=None,
            source=Source(mode="tree", tree_hash="old"),
            requester=Requester(name="a", label="a@h"),
            timeout_seconds=60, join_key=None, now=NOW, state=QUEUED,
        )  # fmt: skip
        store.record_routing(made.id, {"v": 1, "options": [], "mode": "first-free"}, NOW)
        store._conn().execute(
            "UPDATE jobs SET state='succeeded', started_at=?, finished_at=? WHERE id=?",
            (NOW.timestamp(), NOW.timestamp() + 5, made.id),
        )
        rows = store.routing_rows(NOW - timedelta(days=1))
        assert [x.job_id for x in rows] == [made.id]
        assert store.routing_records([made.id])[made.id][1]["mode"] == "first-free"
        after = sorted(
            tuple(x)
            for x in store._conn().execute("SELECT type, name, sql FROM sqlite_master").fetchall()
        )
        assert after == before
        assert store._conn().execute("PRAGMA user_version").fetchone()[0] == DB_VERSION
    finally:
        store.close()


def test_r2_1_an_uploading_job_ahead_does_not_move_the_recorded_lane(rs):
    """검증 1 의 다른 입력 — 앞에 업로드 중인 잡이 있다. 큐 계산은 그 잡도 레인에 놓지만 claim 은
    `queued` 만 집는다. 빠른 컴퓨터(build-02)의 레인을 그 잡이 차지한 것으로 계산돼도 기록은
    집은 레인으로
    다시 판정해 지금 시작하는 300초다."""
    rs.reported(SLOW, host_key=HOST_B)
    rs.reported(FAST, host_key=HOST_C)
    history(rs, 300, host_key=HOST_B, who=SLOW)  # build-02 가 빠르다
    history(rs, 600, host_key=HOST_C, who=FAST)
    status, body = rs.post_job(PRESET)  # 올리지 않은 tree 잡 — `uploading`
    assert status == 201 and body["state"] == "uploading"
    jid = rs.queued(PRESET)
    status, got = rs.claim(SLOW)
    assert status == 200 and int(got["job"]["id"]) == jid
    (rec,) = routing_events(rs, jid)
    mine = next(o for o in rec["options"] if o["machine"] == SLOW)
    assert mine["finish_in"] == 300, rec


def test_r2_2_the_plan_only_needs_the_jobs_ahead_and_the_ones_of_the_same_group(rs):
    """검증 2 — 잡 하나의 계획을 위해 대기 잡 수백 개를 다 계산하지 않는다. 뒤의 잡은 앞 잡의 자리에
    영향이 없다. 같은 그룹의 뒤 잡은 조건 9 가 보므로 남긴다."""
    grouped = replace(capable(5, "qa", group="devices", preset="qa"), priority=0)
    ahead = replace(capable(3, "qa", preset="qa"), priority=0)
    behind = replace(capable(9, "qa", preset="qa"), priority=0)
    behind_group = replace(capable(8, "qa", group="devices", preset="qa"), priority=0)
    behind_other = replace(capable(7, "qa", group="other", preset="qa"), priority=0)
    higher = replace(capable(12, "qa", preset="qa"), priority=1)
    running = job(1, state=RUNNING, started_min=1, lane=1)
    others = [ahead, behind, behind_group, behind_other, higher, running]
    kept = {j.id for j in rs.app._jobs_ahead_of(grouped, others)}
    assert kept == {1, 3, 8, 12}  # 도는 잡 · 앞선 잡 · 더 높은 우선순위 · 같은 그룹의 뒤 잡
    plain = replace(capable(5, "qa", preset="qa"), priority=0)
    assert {j.id for j in rs.app._jobs_ahead_of(plain, others)} == {1, 3, 12}


def test_r2_2_a_claim_that_finds_nothing_plans_nothing(rs, monkeypatch):
    """기다리는 잡이 없어 204 인 물음은 계획도 스냅샷도 부르지 않는다 — 로컬 레인은 0.5초마다
    묻는다."""
    two_computers(rs)
    calls: list[int] = []
    monkeypatch.setattr(type(rs.app), "routing_plan", lambda self, job, now: calls.append(1) or {})
    monkeypatch.setattr(type(rs.app), "_snapshot", lambda self, **kw: calls.append(2))
    assert rs.claim(SLOW)[0] == 204
    assert calls == []
