"""M7 PR1 — `core/admission.cpu_state`(명세 `docs/m7-workplan.md` §4.1 끝의 「PR2 와 PR3 이
함께 쓰는 입력 둘」 1). 부하 게이트의 표본 검사와 같은 답을 내는 순수 함수다. 시계는 인자고 DB 도
소켓도 없다.

규범은 `decide` 의 순서다. `decide` 는 고치지 않고, 이 파일이 두 함수의 답을 표본 여러 모양으로
나란히 잠근다(PK97).
"""

from datetime import UTC, datetime, timedelta

import pytest

from remote_ci_monitor.core import admission
from remote_ci_monitor.core.model import HostSample

NOW = datetime(2026, 12, 4, 12, 0, 0, tzinfo=UTC)
CFG = admission.AdmissionConfig(
    policy="load", cpu_max_percent=80.0, samples=3, cooldown_seconds=30.0, stale_seconds=15.0
)


def _at(seconds_ago: float) -> str:
    return (NOW - timedelta(seconds=seconds_ago)).isoformat().replace("+00:00", "Z")


def sample(
    busy: list[object] | None,
    *,
    age: float = 0.0,
    spacing: float = 5.0,
    cpu: object = "default",
) -> HostSample:
    """`busy` 는 창의 항목마다의 `cpu_busy`(오래된 것부터). 항목 간격은 `spacing` 초다."""
    values = busy if busy is not None else []
    n = len(values)
    history = tuple(
        {"at": _at(age + spacing * (n - 1 - i)), "cpu_busy": v} for i, v in enumerate(values)
    )
    last = values[-1] if values else None
    return HostSample(
        name="mac",
        source="local",
        sampled_at=NOW - timedelta(seconds=age),
        interval_seconds=5.0,
        cpu={"busy": last} if cpu == "default" else cpu,  # type: ignore[arg-type]
        history=history,
    )


def gate(s: HostSample | None) -> admission.Hold | None:
    """레인 2 · 정책 `load` · 쿨다운 없음의 `decide`."""
    return admission.decide(lane=2, sample=s, now=NOW, last_admit_at=None, cfg=CFG)


# 표본 모양 여섯 — 없음 · 낡음 · 둘뿐 · `cpu_busy` 가 빈 값 하나 · 끊긴 창 · 정상 셋(80 과 80.1)
SHAPES = {
    "none": (None, admission.CPU_UNKNOWN, None),
    "stale": (sample([10.0, 10.0, 10.0], age=16.0), admission.CPU_UNKNOWN, None),
    "two-only": (sample([10.0, 10.0]), admission.CPU_UNKNOWN, None),
    "blank-value": (sample([10.0, None, 10.0]), admission.CPU_UNKNOWN, None),
    "broken-window": (sample([10.0, 10.0, 10.0], spacing=11.0), admission.CPU_UNKNOWN, None),
    "no-cpu": (sample([10.0, 10.0, 10.0], cpu=None), admission.CPU_UNKNOWN, None),
    "exactly-80": (sample([50.0, 80.0, 60.0]), admission.CPU_OK, 80.0),
    "just-over-80": (sample([50.0, 80.1, 60.0]), admission.CPU_BUSY, 80.1),
}


@pytest.mark.parametrize("shape", sorted(SHAPES))
def test_pk97_cpu_state_answers_like_the_gate_for_every_sample_shape(shape):
    """PK97 — 앞 다섯(+ CPU 칸 없음)은 `unknown`, 80 은 `ok`, 80.1 은 `busy` 이고 모두 `decide` 와
    같은 답(`no_sample` · 열림 · `cpu_busy`)이다. 최댓값은 `ok` · `busy` 일 때만 싣는다."""
    s, want, highest = SHAPES[shape]
    got = admission.cpu_state(sample=s, now=NOW, cfg=CFG)
    assert (got.state, got.highest) == (want, highest), shape
    hold = gate(s)
    expected_hold = {
        admission.CPU_UNKNOWN: admission.HOLD_NO_SAMPLE,
        admission.CPU_BUSY: admission.HOLD_CPU_BUSY,
        admission.CPU_OK: None,
    }[want]
    assert (hold.code if hold else None) == expected_hold, shape


def test_pk97_a_window_shorter_than_the_setting_is_unknown_not_ok():
    """PK97 — 표본이 `samples` 보다 적으면 한가한 것으로 읽지 않는다. 한 번 잰 값으로 「빈
    컴퓨터」를 고르면 막 켠 머신이 일을 다 받는다(`m7-short-cpu-window-is-ok`)."""
    cfg = admission.AdmissionConfig(
        policy="load", cpu_max_percent=80.0, samples=5, cooldown_seconds=30.0, stale_seconds=15.0
    )
    three = sample([1.0, 1.0, 1.0])
    assert admission.cpu_state(sample=three, now=NOW, cfg=cfg).state == admission.CPU_UNKNOWN
    assert (
        admission.decide(lane=2, sample=three, now=NOW, last_admit_at=None, cfg=cfg).code
        == admission.HOLD_NO_SAMPLE
    )


def test_pk97_the_cooldown_does_not_change_cpu_state():
    """`decide` 는 쿨다운을 창보다 먼저 본다 — `cpu_state` 에는 쿨다운이 없다. 쿨다운 중이어도
    표본이 정상이면 `ok` 다(쿨다운은 이 함수의 일이 아니다)."""
    s = sample([5.0, 5.0, 5.0])
    assert admission.cpu_state(sample=s, now=NOW, cfg=CFG).state == admission.CPU_OK
