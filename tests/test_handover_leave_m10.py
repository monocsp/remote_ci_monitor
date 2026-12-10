"""M10 PR1 — 메인 교체와 끊기가 만나는 두 곳(docs/m10-workplan.md LV118, docs/m9-workplan.md HO189).

LV118: 교체 대상이 `offered` · `copying` 중에 `POST /worker/leave` 를 부르면 교체가 취소되고
(`last.code` 가 `target_left`) 끊기가 진행된다. HO189: 은퇴 ⑥ 이 `worker.toml` 을 쓰는 동안
설정 잠금을 쥔다. 시간은 주입한 시계, 서비스 관리자는 `fake_services` 대역이다.
"""

from __future__ import annotations

import threading
import tomllib
from typing import Any

import pytest

from handover_support import (
    TO_URL,
    HandoverServer,
    fake_services,  # noqa: F401
)
from remote_ci_monitor import config_lock
from remote_ci_monitor.core import handover as ch
from remote_ci_monitor.handover import worker_config_path


@pytest.fixture
def srv(tmp_path, fake_services):  # noqa: F811
    s = HandoverServer(tmp_path, lanes=2)
    s.services = fake_services
    s.cfg.server.port = 0
    s.paired("build-02")
    yield s
    s.close()


def leave(srv: HandoverServer, name: str = "build-02") -> tuple[int, Any]:
    # 본문은 정확히 {v, jobs} 다 — 세션 필드를 싣지 않는다(legacy)
    return srv.req("POST", "/worker/leave", token=name, json_body={"v": 1, "jobs": []}, legacy=True)


# ── LV118 ────────────────────────────────────────────────────────────────────


def test_lv118_a_target_that_leaves_while_offered_cancels_the_handover(srv):
    srv.offer("build-02")
    assert srv.state() == ch.OFFERED
    status, body = leave(srv)
    assert status in (200, 202), (status, body)
    assert srv.row() is None
    assert srv.store.handover_last()["code"] == ch.CODE_TARGET_LEFT


def test_lv118_a_target_that_leaves_while_copying_cancels_the_handover(srv):
    srv.to_copying("build-02")
    assert srv.state() == ch.COPYING
    status, body = leave(srv)
    assert status in (200, 202), (status, body)
    assert srv.row() is None
    assert srv.store.handover_last()["code"] == ch.CODE_TARGET_LEFT


def test_lv118_another_worker_leaving_keeps_the_handover(srv):
    srv.paired("build-03")
    srv.offer("build-02")
    status, body = leave(srv, "build-03")
    assert status in (200, 202), (status, body)
    assert srv.state() == ch.OFFERED


def test_lv118_a_target_that_leaves_after_the_seal_is_told_to_wait_and_the_handover_stays(srv):
    srv.to_sealed("build-02")
    assert srv.state() == ch.SEALED
    status, body = leave(srv)
    assert status == 503 and body.get("code") == ch.HANDING_OVER
    assert srv.state() == ch.SEALED


# ── HO189 ────────────────────────────────────────────────────────────────────


def test_ho189_the_retirement_writes_worker_toml_only_while_it_holds_the_config_lock(srv):
    hid = srv.sealed_and_served()
    status, body = srv.confirm("build-02", hid)
    assert status == 200, body
    target = worker_config_path(srv.cfg)
    target.parent.mkdir(parents=True, exist_ok=True)
    waiting = threading.Event()
    done = threading.Event()
    result: list[bool] = []

    def run() -> None:
        # 잠금을 기다리다 한 줄을 쓰면 신호를 올린다 — 진짜 기다림 없이 맞춘다
        real = srv.app.log
        srv.app.log = lambda line: (
            waiting.set() if "waiting for another rcm process" in str(line) else None
        )
        try:
            result.append(srv.app.finish_retirement(hid))
        finally:
            srv.app.log = real
            done.set()

    with config_lock.hold(target):
        thread = threading.Thread(target=run, name="retire-six")
        thread.start()
        assert waiting.wait(15), "the retirement did not wait for the config lock"
        assert not target.exists()  # 잠금이 풀리기 전에는 설정이 쓰이지 않는다
        assert not done.is_set()
    thread.join(30)
    assert result == [True]
    assert tomllib.loads(target.read_text())["server"] == TO_URL
