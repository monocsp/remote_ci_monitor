"""레인들의 첫 claim 을 흩는다(M5x PR2 · docs/m5x-workplan.md §4.4 · 결정 434 · 435 · 436).

레인 1 은 바로 claim 하고, 레인 k ≥ 2 는 `r × CLAIM_MIN_INTERVAL`(r 은 `rand_fn` 의 [0, 1))을
`stopping.wait` 로 한 번 기다린 뒤 고리에 든다. 지금까지는 레인 48 개의 첫 claim 이 10 ms 안에 몰려
서버의 동시 요청 상한 32 를 넘었다(m5x §3.2 M4).

레인 고리는 시험이 직접 부른다. `stopping` 은 기다리지 않고 부른 기록만 남기는 가짜이고,
클라이언트도 claim 을 세는 가짜다. 시계를 기다리는 시험은 대기가 정지로 끊기는지 보는 XR24
하나다.
"""

from __future__ import annotations

import threading
import time
from typing import Any

import pytest

from remote_ci_monitor.config import WorkerConfig
from remote_ci_monitor.remote_worker import (
    CLAIM_MIN_INTERVAL,
    DRAIN_WAIT_SECONDS,
    RemoteWorker,
)


class FakeClient:
    """claim 을 `events` 에 적는다. `stop_on_claim` 이면 첫 claim 에서 정지를 켜 고리를 끝낸다."""

    def __init__(self, events: list[tuple[str, Any]], stop_on_claim: bool = True):
        self.events = events
        self.stop_on_claim = stop_on_claim
        self.worker: RemoteWorker | None = None

    def claim(self, lane: int, wait: float, claim_seq: int | None = None) -> None:
        self.events.append(("claim", lane))
        if self.stop_on_claim and self.worker is not None:
            self.worker.stopping.set()
        return None  # 빈 204


class RecordingStop(threading.Event):
    """`stopping` 대역 — 기다리지 않고 `("wait", 초)` 를 적은 뒤 `hook` 을 부른다. `hook` 이 정지
    여부를 바꿀 수 있다(켜져 있으면 참을 돌려준다)."""

    def __init__(self, events: list[tuple[str, Any]], hook=None):
        super().__init__()
        self.events = events
        self.hook = hook

    def wait(self, timeout: float | None = None) -> bool:
        self.events.append(("wait", timeout))
        if self.hook is not None:
            self.hook(timeout)
        return self.is_set()


def worker(rand: float, events: list[tuple[str, Any]], *, stop_on_claim: bool = True):
    client = FakeClient(events, stop_on_claim)
    w = RemoteWorker(
        WorkerConfig(server="http://x", token="t", pool="default", lanes=48),
        client=client,
        rand_fn=lambda: rand,
    )
    client.worker = w
    return w


def until_first_claim(events: list[tuple[str, Any]]) -> list[tuple[str, Any]]:
    """첫 claim 까지(그 claim 포함)의 기록."""
    for i, e in enumerate(events):
        if e[0] == "claim":
            return events[: i + 1]
    return list(events)


# ── XR22 · XR33: 대기의 값 ──────────────────────────────────────────────────────


@pytest.mark.parametrize("r", [0.5, 0.999])
def test_xr22_lane_one_has_no_first_claim_delay(r):
    """XR22 — 레인 1 의 첫 claim 앞 대기는 난수와 상관없이 정확히 0 이다."""
    assert worker(r, [])._first_claim_delay(1) == 0.0


@pytest.mark.parametrize("r", [0.0, 0.5, 0.999])
@pytest.mark.parametrize("lane", [2, 3, 48])
def test_xr33_lanes_two_and_up_wait_r_times_the_claim_interval(lane, r):
    """XR33 — 레인 k ≥ 2 의 대기는 `r × CLAIM_MIN_INTERVAL`(r = 0 → 0.0, 0.5 → 0.5, 0.999 →
    0.999). 폭은 1.0 초이고 새 상수나 설정 키는 없다(결정 435)."""
    assert CLAIM_MIN_INTERVAL == 1.0
    got = worker(r, [])._first_claim_delay(lane)
    assert got == r * CLAIM_MIN_INTERVAL
    assert 0.0 <= got < 1.0


# ── XR22 · XR33: 고리가 실제로 기다리는가 ─────────────────────────────────────


def test_xr22_lane_one_claims_without_waiting_first():
    """XR22 — 레인 1 은 첫 claim 전에 `stopping.wait` 를 한 번도 부르지 않는다."""
    events: list[tuple[str, Any]] = []
    w = worker(0.5, events)
    w.stopping = RecordingStop(events)
    w._lane_loop(1)
    assert until_first_claim(events) == [("claim", 1)], events


def test_xr33_lane_two_waits_once_then_claims():
    """XR33 — r = 0.5 이면 레인 2 는 첫 claim 전에 `stopping.wait(0.5)` 를 정확히 한 번 부르고 그
    뒤 claim 한다."""
    events: list[tuple[str, Any]] = []
    w = worker(0.5, events)
    w.stopping = RecordingStop(events)
    w._lane_loop(2)
    assert until_first_claim(events) == [("wait", 0.5), ("claim", 2)], events


# ── XR24: 정지가 대기를 끊는다 ────────────────────────────────────────────────


def test_xr24_a_stop_during_the_first_claim_wait_ends_the_lane_without_a_claim():
    """XR24 — 레인 2 가 0.999 초짜리 첫 claim 대기에 든 뒤 0.05 초에 정지가 켜진다. 레인은 claim
    없이 끝나고 정지 뒤 0.5 초 안에 돌아온다 — 대기가 정지로 끊긴다. `time.sleep` 처럼 끊기지 않는
    대기면 정지 뒤 0.9 초 넘어 돌아온다(F39: claim 0 회만으로는 그런 대기도 통과한다)."""
    events: list[tuple[str, Any]] = []
    w = worker(0.999, events, stop_on_claim=False)
    assert w._first_claim_delay(2) == 0.999

    class Stop(threading.Event):
        """진짜로 기다리는 정지 — 부른 대기를 적는다."""

        def wait(self, timeout: float | None = None) -> bool:
            events.append(("wait", timeout))
            return super().wait(timeout)

    w.stopping = Stop()
    lane = threading.Thread(target=w._lane_loop, args=(2,), daemon=True)
    lane.start()
    # 레인이 대기에 들 때를 기다리지 않는다 — 끊기지 않는 대기는 `stopping.wait` 를 부르지 않아
    # 그 신호가 없다. 스레드가 늦게 떠 정지가 먼저 켜져도 맞는 구현은 곧바로 돌아온다
    time.sleep(0.05)
    stopped_at = time.monotonic()
    w.stopping.set()
    lane.join(5)
    back = time.monotonic() - stopped_at
    assert not lane.is_alive()
    assert ("claim", 2) not in events, events
    assert events[0] == ("wait", 0.999), events
    assert back < 0.5, f"the lane came back {back:.3f}s after the stop"


# ── XR25: 대기 중에 켜진 paused · 드레인 · finishing ──────────────────────────


def test_xr25_paused_during_the_first_claim_wait_holds_the_claim_until_resumed():
    """XR25 — 첫 claim 을 기다리는 동안 `paused` 가 켜지면 켜져 있는 동안 claim 0 회, 풀리면 그때
    claim 한다(흩기는 `paused` 검사보다 앞이다 — 결정 436)."""
    events: list[tuple[str, Any]] = []
    w = worker(0.5, events)
    claims_while_paused: list[int] = []

    def hook(timeout: float | None) -> None:
        waits = [e for e in events if e[0] == "wait"]
        if len(waits) == 1:
            w.paused = True  # 첫 claim 대기 중에 켜진다
        elif len(waits) == 4:
            claims_while_paused.append(sum(1 for e in events if e[0] == "claim"))
            w.paused = False

    w.stopping = RecordingStop(events, hook)
    w._lane_loop(2)
    assert until_first_claim(events) == [
        ("wait", 0.5),
        ("wait", 1.0),
        ("wait", 1.0),
        ("wait", 1.0),
        ("claim", 2),
    ], events
    assert claims_while_paused == [0]


def test_xr25_a_drain_during_the_first_claim_wait_holds_the_claim_until_it_ends():
    """XR25 — 첫 claim 을 기다리는 동안 드레인이 켜지면 레인은 claim 없이 「잡 없이 기다림」에 든다
    (`_lane_waits`). 드레인이 풀리면 그때 claim 한다.

    첫 claim 대기 안에서는 레인이 아직 「잡 없이 기다림」이 아니고 워커도 드레인을 마치지 않는다
    (P5 1라운드 E1 — 대기 전에 레인을 idle 로 넣는 고침이면 드레인이 일찍 끝난다). 레인 고리는
    이 스레드에서 돌므로 `_threads` 의 레인 2 는 이 스레드이고, 레인 1 은 띄우지 않은
    스레드(죽은 레인)다.
    대기 뒤 드레인 갈래에서는 같은 판정이 참이다 — 거짓 판정이 스레드 목록 탓이 아님을 보인다."""
    events: list[tuple[str, Any]] = []
    w = worker(0.5, events)
    w._threads = [threading.Thread(target=lambda: None), threading.current_thread()]
    in_first_wait: list[tuple[bool, bool]] = []
    idle_while_draining: list[tuple[bool, bool]] = []

    def hook(timeout: float | None) -> None:
        waits = [e for e in events if e[0] == "wait"]
        if len(waits) == 1:
            w.draining.set()  # 첫 claim 대기 중에 켜진다
            in_first_wait.append((2 in w._idle_lanes, w._drained()))
        elif len(waits) == 3:
            idle_while_draining.append((2 in w._idle_lanes, w._drained()))
            w.draining.clear()

    w.stopping = RecordingStop(events, hook)
    w._lane_loop(2)
    assert until_first_claim(events) == [
        ("wait", 0.5),
        ("wait", DRAIN_WAIT_SECONDS),
        ("wait", DRAIN_WAIT_SECONDS),
        ("claim", 2),
    ], events
    assert in_first_wait == [(False, False)], "the lane counted as idle inside its first wait"
    assert idle_while_draining == [(True, True)]


def test_xr25_finishing_during_the_first_claim_wait_ends_the_lane_without_a_claim():
    """XR25 (Python 만) — 첫 claim 을 기다리는 동안 `finishing` 이 켜지면 레인은 claim 0 회로 끝난다
    (M5t-c §4.3 — 끝내는 중에는 새 claim 이 없다)."""
    events: list[tuple[str, Any]] = []
    w = worker(0.5, events)

    def hook(timeout: float | None) -> None:
        w.finishing = "pair"

    w.stopping = RecordingStop(events, hook)
    w._lane_loop(2)
    assert events == [("wait", 0.5)], events
