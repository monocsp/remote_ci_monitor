"""멈추는 길의 감시 고리가 레인을 기다리는 동안 CPU 를 쓰지 않는다 — 돈 횟수로 본다.

`stopping` 이 켜진 뒤 `stopping.wait(0.2)` 는 바로 돌아온다. 레인이 잡을 마무리하는 동안 감시 고리가
쉬지 않고 돌았다(운영에서 관찰). 시계는 쓰지 않는다 — 레인은 시험이 붙잡고, 고리가 정지 뒤에 도는
횟수가 문턱을 넘으면 레인을 놓는다. 쉬는 자리(`_idle_wait`)는 가짜로 바꿔 부른 횟수를 센다.
"""

from __future__ import annotations

import threading
from typing import Any

from remote_ci_monitor import remote_worker as rw
from remote_ci_monitor.config import WorkerConfig

SPIN_LIMIT = 200


class _NoSampler:
    def __init__(self, *a: Any, **k: Any) -> None:
        pass

    def start(self) -> None:
        pass


def _worker(tmp_path, monkeypatch) -> rw.RemoteWorker:
    w = rw.RemoteWorker(
        WorkerConfig(server="http://x", token="t", pool="default", lanes=1, data_dir=str(tmp_path))
    )
    for name in (
        "_sweep_workspaces",
        "check_protocol",
        "prepare_sessions",
        "send_dead_queues",
        "schedule_rechecks",
        "measure_and_report",
        "heartbeat_once",
        "log",
    ):
        monkeypatch.setattr(w, name, lambda *a, **k: None)
    monkeypatch.setattr(w, "register", lambda: {"pool": "default", "lanes": 1})
    monkeypatch.setattr(w, "_heartbeat_loop", lambda: None)
    monkeypatch.setattr(w, "_watchdog_loop", lambda: None)
    monkeypatch.setattr(rw, "sweep_sessions", lambda *a, **k: None)
    monkeypatch.setattr(rw, "HostSampler", _NoSampler)
    return w


def test_stop_spin_the_supervision_loop_rests_while_a_lane_finishes_its_job(tmp_path, monkeypatch):
    w = _worker(tmp_path, monkeypatch)
    release = threading.Event()
    monkeypatch.setattr(w, "_lane_loop", lambda lane: release.wait(30))  # 잡을 마무리하는 레인
    spins = {"after_stop": 0, "rests": 0}

    def drained() -> bool:
        if w.stopping.is_set():
            spins["after_stop"] += 1
            if spins["after_stop"] >= SPIN_LIMIT:
                release.set()  # 쉬지 않고 돈다 — 시험이 레인을 놓아 끝낸다
        else:
            w.stopping.set()  # 첫 바퀴에서 멈춤 요청이 온다
        return False

    def rest(seconds: float) -> bool:
        spins["rests"] += 1
        release.set()  # 쉬는 자리에 들어오면 레인이 마무리한다
        for t in w._threads:  # 끝날 때까지 기다려 고리를 더 돌리지 않는다
            t.join(10)
        return False

    monkeypatch.setattr(w, "_drained", drained)
    w._idle_wait = rest  # type: ignore[attr-defined]
    w.run()
    assert spins["after_stop"] < SPIN_LIMIT, (
        f"the loop spun {spins['after_stop']} times after stopping without resting"
    )
    assert spins["rests"] >= 1
