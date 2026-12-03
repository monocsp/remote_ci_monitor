"""어디로 보냈을지의 판단 — 규칙 `choose` · 계획 · 기록 · 득실 숫자(M7 §4.2 · §4.4).

순수 함수만 있다. 시계 · DB · 소켓을 보지 않고 `now` 와 입력을 받는다. 이 모듈의 규칙(`choose`)은
PR2 가 **적기만** 하는 데 쓰고 PR4 가 같은 함수의 답을 claim 에 쓴다 — 기록에 적은 판단과 나중에
실제로 하는 일이 같은 규칙에서 나온다.
"""

from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from remote_ci_monitor.core.admission import CpuState
from remote_ci_monitor.core.model import QueueRow, RouteOption

LOCAL_NAME = "@local"
MODE_FIRST_FREE = "first-free"
MODE_FASTEST = "fastest"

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

MIN_GAIN_SECONDS = 60.0
YIELD_SECONDS = 300.0
ASK_FRESH_SECONDS = 10.0
MIN_SAMPLES = 2
READY_DECIDED = 50
READY_MOVED = 20
READY_YES = "yes"
READY_NO = "no"
READY_NOT_ENOUGH = "not enough runs"


@dataclass(frozen=True)
class LaneFacts:
    """원격 레인 하나의 「물은 시각」(M7 §4.1 끝) — 지금으로부터 몇 초 전인가. 모르면 None."""

    asked_age: float | None = None
    idle_age: float | None = None


@dataclass(frozen=True)
class Verdict:
    """묻는 컴퓨터 하나의 답 — `take` 면 집고 아니면 `target` 컴퓨터에 양보한다."""

    take: bool
    code: str
    target: str | None = None


@dataclass(frozen=True)
class PlanEntry:
    """대기 잡 하나의 계획 — 후보와 컴퓨터마다의 답."""

    options: tuple[RouteOption, ...] = ()
    verdicts: Mapping[str, Verdict] = field(default_factory=dict)
    cpu: Mapping[str, CpuState] = field(default_factory=dict)
    best_host: str | None = None
    group_queued: bool = False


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
    """프리셋 · 모드 하나의 득실(M7 §4.2 의 표)."""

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
        return {}


def machine_name(worker: str | None) -> str:
    return worker if worker else LOCAL_NAME


def host_of_lane(host_key: str | None, worker: str | None) -> str:
    return ""


def computer_cpu(states: Iterable[CpuState]) -> CpuState:
    return CpuState("unknown")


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
    return {}


def make_plan(
    rows: Sequence[QueueRow],
    *,
    presets: Mapping[str, Any],
    now: datetime,
    cpu: Mapping[str, CpuState],
    lanes: Mapping[tuple[str | None, int], LaneFacts],
    yield_seconds: float = YIELD_SECONDS,
) -> dict[int, PlanEntry]:
    return {}


def routing_record(
    entry: PlanEntry | None, *, took: str | None, took_host: str | None, mode: str = MODE_FIRST_FREE
) -> dict[str, Any]:
    return {}


def choice_json(
    entry: PlanEntry | None, *, now: datetime, mode: str = MODE_FIRST_FREE
) -> dict[str, Any] | None:
    return None


def choice_from_record(record: Mapping[str, Any] | None) -> dict[str, Any] | None:
    return None


def expected_lane_json(row: QueueRow) -> dict[str, Any] | None:
    return None


def routing_stats(rows: Iterable[RoutedJob], *, since: datetime | None = None) -> list[RoutingLine]:
    return []
