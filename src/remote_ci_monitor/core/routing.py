"""어디로 보냈을지의 판단 — 규칙 `choose` · 계획 · 기록 · 득실 숫자(M7 §4.2 · §4.4 · §4.5).

순수 함수만 있다. 시계 · DB · 소켓을 보지 않고 `now` 와 입력을 받는다. 규칙(`choose`)은 PR2 가
**적기만** 하는 데 쓰고 PR4 가 같은 함수의 답을 claim 에 쓴다. 그래서 기록에 적은 판단과 나중에
실제로 하는 일이 같은 규칙에서 나온다.

낱말: 컴퓨터(`host`)는 물리 머신 하나이고 워커는 그 위에서 잡을 집는 프로세스다. 한 컴퓨터에
워커가 둘이어도 후보는 하나다. 「묻는 컴퓨터」는 지금 잡을 달라고 한 쪽이고 「상대」는 그 잡을 더
일찍 끝낼 것으로 보이는 다른 컴퓨터다.
"""

from __future__ import annotations

from collections.abc import Callable, Iterable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field, replace
from datetime import datetime, timedelta
from statistics import median
from typing import Any

from remote_ci_monitor.core.admission import CPU_BUSY, CPU_OK, CPU_UNKNOWN, CpuState
from remote_ci_monitor.core.model import (
    FAILED,
    PLACEMENT_CAPABLE,
    SUCCEEDED,
    QueueRow,
    RouteOption,
)

LOCAL_NAME = "@local"
MODE_FIRST_FREE = "first-free"
MODE_FASTEST = "fastest"
#: 기록 모양의 판. 읽는 쪽이 모르는 판은 건너뛴다
RECORD_VERSION = 1

CODE_WOULD_YIELD = "would_yield"
CODE_YIELDED = "yielded"
CODE_YIELD_EXPIRED = "yield_expired"
CODE_NOT_PLANNED = "not_planned"
CODE_ONE_MACHINE = "one_machine"
CODE_NO_HISTORY = "no_history"
CODE_CPU_UNKNOWN = "cpu_unknown"
CODE_TARGET_BUSY = "target_busy"
CODE_TARGET_UNSURE = "target_unsure"
CODE_TARGET_LATE = "target_late"
CODE_SMALL_GAIN = "small_gain"
CODE_BEST_HERE = "best_here"
CODE_GROUP_QUEUED = "group_queued"

#: 다른 컴퓨터가 이만큼(초) 일찍 끝나야 묻는 쪽이 양보한다(묻는 쪽이 바쁘지 않을 때)
MIN_GAIN_SECONDS = 60.0
#: 더 빠른 컴퓨터를 기다리는 시간의 상한(초). PR4 가 `yield_seconds` 키로 바꾼다
YIELD_SECONDS = 300.0
#: 노는 원격 레인이 이 안에 물었거나 이 안에 비었으면 상대로 친다(초)
ASK_FRESH_SECONDS = 10.0
#: 예상이 그 컴퓨터 자기 실측이라고 칠 최소 표본 수(`QueueConfig.min_samples` 와 같다)
MIN_SAMPLES = 2
SOURCE_MEASURED = "measured"

#: 켜도 되나(`ready`)의 문턱 — PR4 가 같은 값으로 스스로 켠다
READY_DECIDED = 50
READY_MOVED = 20
READY_YES = "yes"
READY_NO = "no"
READY_NOT_ENOUGH = "not enough runs"

_CPU_RANK = {CPU_OK: 0, CPU_UNKNOWN: 1, CPU_BUSY: 2}
_MOVED_CODES = frozenset({CODE_WOULD_YIELD, CODE_YIELDED, CODE_YIELD_EXPIRED})
_DECIDED_STATES = frozenset({SUCCEEDED, FAILED})


@dataclass(frozen=True)
class LaneFacts:
    """원격 레인 하나의 「물은 시각」 — 지금으로부터 몇 초 전인가. 모르면 None.

    `asked_age` 는 마지막으로 잡을 달라고 한 지 몇 초인가이고 `idle_age` 는 그 레인이 비기
    시작한 지 몇 초인가다. 서버가 다시 떠서 아직 못 들었으면 `asked_age` 는 None 이다."""

    asked_age: float | None = None
    idle_age: float | None = None
    #: 그 레인의 기기를 지우는 중이다(M5z) — 양보의 상대가 아니다
    removing: bool = False


@dataclass(frozen=True)
class Verdict:
    """묻는 컴퓨터 하나의 답 — `take` 면 집고 아니면 `target` 컴퓨터에 양보한다."""

    take: bool
    code: str
    target: str | None = None


class _LazyVerdicts(Mapping[str, Verdict]):
    """컴퓨터마다의 답을 **물을 때** 한 번 셈한다. 대기 잡 300개 · 컴퓨터 20대의 계획이 모든 쌍을
    견주지 않는다 — 읽는 쪽은 잡마다 묻는 컴퓨터 하나만 본다(상태 문서는 먼저 묻는 컴퓨터,
    기록은 집은
    컴퓨터)."""

    def __init__(self, options: Sequence[RouteOption], judge: Callable[[RouteOption], Verdict]):
        self._by_host = {o.host: o for o in options}
        self._judge = judge
        self._memo: dict[str, Verdict] = {}

    def __getitem__(self, host: str) -> Verdict:
        if host not in self._memo:
            self._memo[host] = self._judge(self._by_host[host])  # 모르는 컴퓨터는 KeyError
        return self._memo[host]

    def __iter__(self) -> Iterator[str]:
        return iter(self._by_host)

    def __len__(self) -> int:
        return len(self._by_host)


@dataclass(frozen=True)
class PlanEntry:
    """대기 잡 하나의 계획 — 후보와 컴퓨터마다의 답."""

    options: tuple[RouteOption, ...] = ()
    verdicts: Mapping[str, Verdict] = field(default_factory=dict)
    cpu: Mapping[str, CpuState] = field(default_factory=dict)
    best_host: str | None = None
    group_queued: bool = False
    #: 계획을 만들 때 쓴 입력 — 집은 레인으로 다시 판정할 때 같은 것을 쓴다(`taken_by`)
    lanes: Mapping[tuple[str | None, int], LaneFacts] = field(default_factory=dict)
    yield_seconds: float = YIELD_SECONDS


@dataclass(frozen=True)
class RoutedJob:
    """득실 숫자가 읽는 한 줄 — 끝난 잡과 그 잡의 `routing` 기록."""

    job_id: int
    preset: str
    state: str
    finished_at: datetime | None
    recorded_at: datetime
    record: Mapping[str, Any]


@dataclass(frozen=True)
class RoutingLine:
    """프리셋 · 모드 하나의 득실(M7 §4.2 의 표). 모르는 수는 None 이다."""

    preset: str
    mode: str
    decided: int
    moved: int
    other: int
    error: int | None
    saved: int
    net: int | None
    ready: str

    def as_json(self) -> dict[str, Any]:
        return {
            "preset": self.preset,
            "mode": self.mode,
            "decided": self.decided,
            "moved": self.moved,
            "other": self.other,
            "error": self.error,
            "saved": self.saved,
            "net": self.net,
            "ready": self.ready,
        }


def machine_name(worker: str | None) -> str:
    """워커 id → 화면의 이름. 로컬 레인(None)은 `@local` 이다."""
    return worker if worker else LOCAL_NAME


def host_of_lane(host_key: str | None, worker: str | None) -> str:
    """레인이 사는 컴퓨터. 모르면 그 워커 혼자 쓰는 컴퓨터로 친다(`worker:<이름>`)."""
    return host_key or f"worker:{machine_name(worker)}"


def computer_cpu(states: Iterable[CpuState]) -> CpuState:
    """한 컴퓨터의 CPU 상태 — 그 컴퓨터 워커들의 상태 가운데 가장 나쁜 것(`busy` > `unknown` >
    `ok`, 결정 534). 숫자는 창의 최댓값 가운데 가장 큰 것이고 `unknown` 이면 None 이다(0 이 아니다).
    워커가 하나도 없으면 모른다."""
    got = list(states)
    if not got:
        return CpuState(CPU_UNKNOWN)
    worst = max(got, key=lambda s: _CPU_RANK.get(s.state, 1)).state
    if worst == CPU_UNKNOWN:
        return CpuState(CPU_UNKNOWN, None)
    known = [s.highest for s in got if s.highest is not None]
    return CpuState(worst, max(known) if known else None)


def _seconds(a: datetime, b: datetime) -> float:
    return (b - a).total_seconds()


def _cpu_of(cpu: Mapping[str, CpuState], host: str) -> CpuState:
    return cpu.get(host) or CpuState(CPU_UNKNOWN)


def _lane_is_heard(opt: RouteOption, now: datetime, lanes: Mapping[Any, LaneFacts]) -> bool:
    """상대의 노는 **원격** 레인이 최근 물었거나 빈 지 얼마 안 됐나(조건 8). 로컬 레인은 서버 안의
    스레드라 보지 않고, 일하는 레인(시작이 뒤)은 비는 시각이 이미 예상에 들어 있다."""
    if opt.worker is None:
        return True
    facts = lanes.get((opt.worker, opt.lane))
    if facts is not None and facts.removing:  # 지우는 중인 기기는 일하는 레인이어도 상대가 아니다
        return False
    if opt.start is None or opt.start > now:
        return True
    if facts is None:
        return False
    asked = facts.asked_age is not None and facts.asked_age <= ASK_FRESH_SECONDS
    fresh = facts.idle_age is not None and facts.idle_age < ASK_FRESH_SECONDS
    return asked or fresh


def _decide(
    asker: RouteOption,
    options: Sequence[RouteOption],
    *,
    now: datetime,
    cpu: Mapping[str, CpuState],
    lanes: Mapping[Any, LaneFacts],
    group_queued: bool,
    first_yield_at: datetime,
    yield_seconds: float,
) -> Verdict:
    """묻는 컴퓨터 `asker` 가 이 잡을 집어도 되나. 조건은 §4.4 의 표 순서이고 앞의 것이 코드다."""
    others = [o for o in options if o.host != asker.host]
    if not others:
        return Verdict(True, CODE_ONE_MACHINE, None)  # 1
    # 상대는 끝을 아는 후보 가운데 가장 이른 것이다. 모두 모르면 이름순 첫 후보다
    target = min(
        others,
        key=lambda o: (o.end is None, o.end if o.end is not None else now, o.host),
    )
    for each in (asker, target):  # 2: 자기 컴퓨터의 실측이어야 한다
        if each.source != SOURCE_MEASURED or each.sample_count < MIN_SAMPLES:
            return Verdict(True, CODE_NO_HISTORY, target.host)
    here, there = _cpu_of(cpu, asker.host), _cpu_of(cpu, target.host)
    if CPU_UNKNOWN in (here.state, there.state):  # 3
        return Verdict(True, CODE_CPU_UNKNOWN, target.host)
    if there.state == CPU_BUSY:  # 4
        return Verdict(True, CODE_TARGET_BUSY, target.host)
    if not target.trusted or target.end is None or asker.end is None:  # 5
        return Verdict(True, CODE_TARGET_UNSURE, target.host)
    if target.start is None or _seconds(first_yield_at, target.start) > yield_seconds:  # 6
        return Verdict(True, CODE_TARGET_LATE, target.host)
    gain = _seconds(target.end, asker.end)
    if gain < 0:  # 7: 상대가 더 늦다
        return Verdict(True, CODE_BEST_HERE, target.host)
    if here.state != CPU_BUSY and gain < MIN_GAIN_SECONDS:
        return Verdict(True, CODE_SMALL_GAIN, target.host)
    if not _lane_is_heard(target, now, lanes):  # 8
        return Verdict(True, CODE_TARGET_UNSURE, target.host)
    if group_queued:  # 9
        return Verdict(True, CODE_GROUP_QUEUED, target.host)
    return Verdict(False, CODE_WOULD_YIELD, target.host)


def choose(
    options: Sequence[RouteOption],
    *,
    now: datetime,
    cpu: Mapping[str, CpuState],
    lanes: Mapping[tuple[str | None, int], LaneFacts],
    group_queued: bool,
    first_yield_at: datetime,
    yield_seconds: float = YIELD_SECONDS,
) -> dict[str, Verdict]:
    """컴퓨터마다 「집어도 된다」나 「양보한다」와 그 코드(§4.4). 하나라도 모르면 집는다.

    `options` 는 그 잡의 후보(컴퓨터마다 하나), `cpu` 는 컴퓨터마다의 CPU 상태, `lanes` 는 원격
    레인마다의 물은 시각, `group_queued` 는 같은 `concurrency_group` 의 다른 대기 잡이 있나,
    `first_yield_at` 은 이 잡이 처음 양보를 시작한 시각이다. 적기만 하는 PR2 는 지금을 준다."""
    return {
        o.host: _decide(
            o,
            options,
            now=now,
            cpu=cpu,
            lanes=lanes,
            group_queued=group_queued,
            first_yield_at=first_yield_at,
            yield_seconds=yield_seconds,
        )
        for o in options
    }


def _group_of(row: QueueRow, presets: Mapping[str, Any]) -> str | None:
    """그 대기 잡의 유효한 그룹. 표식을 달기 전에 제출된 잡은 프리셋의 지금 그룹이다."""
    if row.job.concurrency_group:
        return row.job.concurrency_group
    preset = presets.get(row.job.preset)
    if preset is not None and getattr(preset, "irreversible", False):
        return preset.concurrency_group or None
    return None


def _best_host(options: Sequence[RouteOption]) -> str | None:
    known = [o for o in options if o.end is not None]
    if not known:
        return None
    return min(known, key=lambda o: (o.end, o.host)).host  # type: ignore[type-var,return-value]


def make_plan(
    rows: Sequence[QueueRow],
    *,
    presets: Mapping[str, Any],
    now: datetime,
    cpu: Mapping[str, CpuState],
    lanes: Mapping[tuple[str | None, int], LaneFacts],
    yield_seconds: float = YIELD_SECONDS,
) -> dict[int, PlanEntry]:
    """큐 행들 → 잡 번호마다의 계획. `any-capable` 로 놓인 대기 잡만 든다(풀 잡 · 지정 잡 ·
    점검 · 시운전은 옮기지도 양보하지도 않는다)."""
    waiting = [r for r in rows if r.job.is_waiting]
    in_group: dict[str, int] = {}
    for row in waiting:
        group = _group_of(row, presets)
        if group is not None:
            in_group[group] = in_group.get(group, 0) + 1
    plan: dict[int, PlanEntry] = {}
    for row in waiting:
        job = row.job
        if job.placement != PLACEMENT_CAPABLE or job.target_worker:
            continue
        group = _group_of(row, presets)
        # 같은 그룹의 **다른** 대기 잡이 있으면 이 잡을 양보하는 동안 뒤의 잡이 먼저 집혀 이 잡이
        # 그 잡이 끝날 때까지 막힐 수 있다(F60)
        queued = group is not None and in_group.get(group, 0) > 1
        plan[job.id] = PlanEntry(
            options=row.options,
            verdicts=_LazyVerdicts(
                row.options,
                lambda o, options=row.options, queued=queued: _decide(
                    o,
                    options,
                    now=now,
                    cpu=cpu,
                    lanes=lanes,
                    group_queued=queued,
                    first_yield_at=now,
                    yield_seconds=yield_seconds,
                ),
            ),
            cpu=cpu,  # 컴퓨터마다 하나다 — 잡마다 다시 만들지 않고 같은 표를 나눠 쓴다
            best_host=_best_host(row.options),
            group_queued=queued,
            lanes=lanes,
            yield_seconds=yield_seconds,
        )
    return plan


def taken_by(
    entry: PlanEntry, *, host: str, worker: str | None, lane: int, now: datetime
) -> PlanEntry:
    """실제로 잡을 집은 레인으로 계획을 다시 판정한다(검증 1).

    계획은 claim 앞에서 만든다. 그 뒤 부하 게이트가 멈췄던 레인을 열었거나, 앞에 업로드 중인
    잡이 있어
    계획이 레인을 잘못 짚었을 수 있다. 집은 컴퓨터의 후보를 「이 레인이고 지금 시작한다」로 바꿔
    규칙을
    다시 돌린다. 끝은 지금 + 그 컴퓨터의 예상이다. 그 컴퓨터가 후보에 없거나 예상을 모르면 계획을
    그대로 둔다(모르는 것을 지어내지 않는다)."""
    mine = next((o for o in entry.options if o.host == host), None)
    if mine is None or mine.expected_seconds is None:
        return entry
    moved = replace(
        mine,
        worker=worker,
        lane=lane,
        start=now,
        end=now + timedelta(seconds=mine.expected_seconds),
        trusted=True,
    )
    options = tuple(moved if o.host == host else o for o in entry.options)
    return replace(
        entry,
        options=options,
        verdicts=choose(
            options,
            now=now,
            cpu=entry.cpu,
            lanes=entry.lanes,
            group_queued=entry.group_queued,
            first_yield_at=now,
            yield_seconds=entry.yield_seconds,
        ),
        best_host=_best_host(options),
    )


def _finish_in(opt: RouteOption, now: datetime) -> int | None:
    """그 후보가 끝나기까지 남은 초. 끝을 모르면 None 이다(0 이 아니다)."""
    if opt.end is None:
        return None
    return max(0, round(_seconds(now, opt.end)))


def _expected(opt: RouteOption) -> int | None:
    return None if opt.expected_seconds is None else round(opt.expected_seconds)


def _cpu_json(state: CpuState) -> tuple[str, float | None]:
    pct = None if state.state == CPU_UNKNOWN else state.highest
    return state.state, pct


def _machine_of(options: Sequence[RouteOption], host: str | None) -> str | None:
    for o in options:
        if o.host == host:
            return machine_name(o.worker)
    return None


def routing_record(
    entry: PlanEntry | None,
    *,
    now: datetime,
    took: str | None,
    took_host: str | None,
    mode: str = MODE_FIRST_FREE,
) -> dict[str, Any]:
    """claim 뒤에 `events` 에 적는 한 줄(§4.2). 계획에 없던 잡이면 `not_planned` 이고 후보는
    빈 목록이다. 계획은 있는데 집은 컴퓨터가 후보에 없으면 후보는 남기고 `not_planned` 다."""
    options = entry.options if entry is not None else ()
    verdict = entry.verdicts.get(took_host or "") if entry is not None else None
    code = verdict.code if verdict is not None else CODE_NOT_PLANNED
    best = None
    if verdict is not None and entry is not None:
        # 양보하는 기록의 best 는 양보하는 상대다 — 같은 시각에 끝나면 이름순으로 묻는 쪽이 앞선다
        best_host = verdict.target if verdict.code == CODE_WOULD_YIELD else entry.best_host
        best = _machine_of(options, best_host)
    listed = []
    for o in options:
        cpu_state, cpu_pct = _cpu_json(entry.cpu.get(o.host) or CpuState(CPU_UNKNOWN))  # type: ignore[union-attr]
        listed.append(
            {
                "host": o.host,
                "machine": machine_name(o.worker),
                "finish_in": _finish_in(o, now),
                "expected": _expected(o),
                "source": o.source,
                "samples": o.sample_count,
                "cpu": cpu_state,
                "cpu_pct": cpu_pct,
            }
        )
    return {
        "v": RECORD_VERSION,
        "mode": mode,
        "took": took,
        "took_host": took_host,
        "code": code,
        "best": best,
        "yielded_seconds": 0,
        "options": listed,
    }


def _asker_of(options: Sequence[RouteOption], now: datetime) -> RouteOption | None:
    """먼저 묻는 쪽 — 가장 일찍 비는 레인의 컴퓨터. `first-free` 는 그 컴퓨터가 집는다. 같은 때 비면
    더 늦게 끝내는 쪽을 고른다: 양보할지가 갈리는 것은 느린 쪽이 먼저 물을 때이기 때문이다."""
    if not options:
        return None
    return min(
        options,
        key=lambda o: (
            o.start is None,
            o.start if o.start is not None else now,
            o.end is None,
            -(o.end.timestamp()) if o.end is not None else 0.0,
            o.host,
        ),
    )


def choice_json(
    entry: PlanEntry | None, *, now: datetime, mode: str = MODE_FIRST_FREE
) -> dict[str, Any] | None:
    """대기 행의 `routing_choice`(§4.5) — 지금의 계산이다. `machine` 은 규칙이 고른 컴퓨터의
    워커이고
    `expected_lane.worker` 와 다를 수 있다. 모르는 초는 None 이다."""
    if entry is None:
        return None
    asker = _asker_of(entry.options, now)
    verdict = entry.verdicts.get(asker.host) if asker is not None else None
    if asker is None or verdict is None:
        code, machine = CODE_NOT_PLANNED, None
    else:
        code = verdict.code
        machine = (
            machine_name(asker.worker)
            if verdict.take
            else _machine_of(entry.options, verdict.target)
        )
    ordered = sorted(
        entry.options, key=lambda o: (o.end is None, o.end if o.end is not None else now, o.host)
    )
    options = []
    for o in ordered:
        cpu_state, cpu_pct = _cpu_json(entry.cpu.get(o.host) or CpuState(CPU_UNKNOWN))
        options.append(
            {
                "machine": machine_name(o.worker),
                "finish_in_seconds": _finish_in(o, now),
                "source": o.source,
                "cpu": cpu_state,
                "cpu_pct": cpu_pct,
            }
        )
    return {"mode": mode, "code": code, "machine": machine, "until": None, "options": options}


def _valid_record(record: Any) -> bool:
    return (
        isinstance(record, Mapping)
        and record.get("v") == RECORD_VERSION
        and isinstance(record.get("options"), list)
        and all(isinstance(o, Mapping) for o in record["options"])
    )


def choice_from_record(record: Mapping[str, Any] | None) -> dict[str, Any] | None:
    """끝났거나 도는 잡의 `routing_choice` — 남긴 기록에서 같은 모양으로 읽는다. 모르는 판이면
    None."""
    if not _valid_record(record):
        return None
    assert record is not None
    code = record.get("code")
    yielded = code in (CODE_WOULD_YIELD, CODE_YIELDED)
    machine = record.get("best") if yielded else record.get("took")
    options = [
        {
            "machine": o.get("machine"),
            "finish_in_seconds": o.get("finish_in"),
            "source": o.get("source"),
            "cpu": o.get("cpu"),
            "cpu_pct": o.get("cpu_pct"),
        }
        for o in record["options"]
    ]
    return {
        "mode": record.get("mode"),
        "code": code,
        "machine": machine,
        "until": None,
        "options": options,
    }


def _number(value: Any) -> float | None:
    if isinstance(value, bool) or not isinstance(value, int | float):
        return None
    return float(value)


def routing_stats(rows: Iterable[RoutedJob], *, since: datetime | None = None) -> list[RoutingLine]:
    """프리셋 · 모드마다 득실을 센다(§4.2 의 표). 끝난 시각이 `since` 보다 앞선 잡과 모르는 판의
    기록은 센 것에 들지 않는다. 한 잡에 기록이 여럿이면 가장 늦은 것이다."""
    latest: dict[int, RoutedJob] = {}
    for row in rows:
        if not _valid_record(row.record) or row.finished_at is None:
            continue
        if since is not None and row.finished_at < since:
            continue
        kept = latest.get(row.job_id)
        if kept is None or row.recorded_at >= kept.recorded_at:
            latest[row.job_id] = row
    groups: dict[tuple[str, str], list[RoutedJob]] = {}
    for row in latest.values():
        groups.setdefault((row.preset, str(row.record.get("mode"))), []).append(row)
    return [_line(preset, mode, items) for (preset, mode), items in sorted(groups.items())]


def _line(preset: str, mode: str, items: list[RoutedJob]) -> RoutingLine:
    decided = moved = other = 0
    errors: list[float] = []
    saved = 0.0
    for item in items:
        if item.state not in _DECIDED_STATES:
            other += 1
            continue
        decided += 1
        rec = item.record
        actual = _seconds(item.recorded_at, item.finished_at)  # type: ignore[arg-type]
        options = rec["options"]
        took_host = rec.get("took_host")
        took = next((o for o in options if o.get("host") == took_host), None)
        expected = _number(took.get("finish_in")) if took is not None else None
        if expected is not None:
            errors.append(abs(actual - expected))
        code = rec.get("code")
        if code not in _MOVED_CODES:
            continue
        moved += 1
        if code == CODE_YIELD_EXPIRED:
            saved -= _number(rec.get("yielded_seconds")) or 0.0
        elif mode == MODE_FASTEST:
            # 적용한 뒤: 양보한 컴퓨터에서 돌았다면 끝났을 예상에서 실제 끝을 뺀다
            others = [
                v
                for o in options
                if o.get("host") != took_host and (v := _number(o.get("finish_in"))) is not None
            ]
            if others:
                saved += min(others) - actual
        else:
            best = next((o for o in options if o.get("machine") == rec.get("best")), None)
            ahead = _number(best.get("finish_in")) if best is not None else None
            if ahead is not None:
                saved += actual - ahead
    error = median(errors) if errors else None
    net = saved - moved * error if error is not None else None
    return RoutingLine(
        preset=preset,
        mode=mode,
        decided=decided,
        moved=moved,
        other=other,
        error=None if error is None else round(error),
        saved=round(saved),
        net=None if net is None else round(net),
        ready=_ready(decided, moved, net),
    )


def _ready(decided: int, moved: int, net: float | None) -> str:
    if net is None or decided < READY_DECIDED or moved < READY_MOVED:
        return READY_NOT_ENOUGH
    return READY_YES if net > 0 else READY_NO
