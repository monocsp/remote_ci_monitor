"""M10 PR1 — 짝지은 워커의 `rcm leave`(docs/m10-workplan.md §13 · LV21 · LV28 · LV29 · LV76).

대체 서버는 `test_pairing_client` 의 `Recorder` 와 `Coordinator` 다. hello 와 `leave_mac` ·
거절 MAC 을 진짜 키로 계산한다. 시간은 `Box.tick`(주입 시계)이 밀고, 진짜 잠은 없다.
"""

from __future__ import annotations

import hashlib
from typing import Any

import pytest

from m10_system_guard import refuse_real_system  # noqa: F401
from remote_ci_monitor.core import pairing as cp
from test_leave_cli_m10 import Box, device_doc, job
from test_pairing_client import Coordinator, Recorder, Seen, jbody


@pytest.fixture
def home(refuse_real_system):  # noqa: F811
    return refuse_real_system


@pytest.fixture
def rec():
    r = Recorder()
    yield r
    r.close()


GET = ("GET", "/worker/device")
POST = ("POST", "/worker/leave")
HELLO = ("POST", "/pair/hello")


def leave_answer(coord: Coordinator, s: Seen, status: int, doc: dict[str, Any], what: str):
    """이 요청에 대한 `leave_mac` 이 맞는 답(`what` 은 200 · 202 면 state, 409 면 code)."""
    nonce = s.headers.get("X-RCM-Pair-Nonce", "")
    mac = cp.pair_mac(
        coord.k,
        "rcm-leave-v1",
        "POST",
        "/worker/leave",
        str(status),
        what,
        nonce,
        hashlib.sha256(s.body).hexdigest(),
    )
    return jbody(status, {**doc, "leave_mac": mac})


def paired_box(home, monkeypatch, rec: Recorder, coord: Coordinator) -> Box:
    rec.routes[HELLO] = coord.hello_route()
    return Box(home, monkeypatch, rec.url, pair_secret=coord.pair_secret)


def test_lv21_the_signed_401_ends_the_wait_and_only_then_the_settings_go(home, monkeypatch, rec):
    # LV21 — 202 뒤 줄의 `closes_in_seconds` 가 줄어들다가 거절 MAC 이 맞는 401 이 온다
    coord = Coordinator()
    box = paired_box(home, monkeypatch, rec, coord)
    left = {"n": 0}
    seen_at_get: list[tuple[bool, bool]] = []

    def get(_rec: Recorder, s: Seen):
        left["n"] += 1
        seen_at_get.append((box.config.exists(), box.marker() is not None))
        if left["n"] == 1:
            return jbody(200, device_doc(jobs=[job(7)]))
        if left["n"] <= 3:
            doc = device_doc(jobs=[job(7)], closes_in_seconds=180 - 60 * left["n"])
            return jbody(200, doc)
        return coord.reject(s, 401, {"error": "invalid token"})

    def post(_rec: Recorder, s: Seen):
        doc = {"v": 1, "name": "build-01", "state": "removing", "cancelling": [7], "cancelled": []}
        return leave_answer(coord, s, 202, doc, "removing")

    rec.routes[GET] = get
    rec.routes[POST] = post
    res = box.run(yes=True)
    assert (res.state, res.proven, res.exit) == ("removed", True, 0)
    assert "closes in" in box.text()
    assert all(config and not marker for config, marker in seen_at_get)  # 401 전: 그대로
    assert not box.config.exists()
    assert box.marker() is None


@pytest.mark.parametrize("kind", ["missing", "wrong"])
def test_lv28_a_removed_answer_without_a_good_leave_mac_is_not_proof(home, monkeypatch, rec, kind):
    # LV28 — `leave_mac` 이 없거나 틀리면 종료 3 · `leaving` · `unverified`
    coord = Coordinator()
    box = paired_box(home, monkeypatch, rec, coord)
    before = box.config_bytes()

    def post(_r: Recorder, _s: Seen):
        doc = {"v": 1, "name": "build-01", "state": "removed", "cancelled": [7]}
        if kind == "wrong":
            doc["leave_mac"] = "0" * 64
        return jbody(200, doc)

    rec.routes[GET] = lambda _r, _s: jbody(200, device_doc(jobs=[job(7)]))
    rec.routes[POST] = post
    res = box.run(yes=True)
    assert (res.state, res.why, res.exit) == ("leaving", "unverified", 3)
    assert box.config_bytes() == before and box.config.exists()


def test_lv29_a_signed_401_on_the_first_read_means_the_admin_removed_it_first(
    home, monkeypatch, rec
):
    # LV29
    coord = Coordinator()
    box = paired_box(home, monkeypatch, rec, coord)
    rec.routes[GET] = lambda _r, s: coord.reject(s, 401, {"error": "invalid token"})
    res = box.run(yes=True)
    assert (res.state, res.proven, res.exit) == ("removed_earlier", True, 0)
    assert "already removed" in box.text()
    assert not box.config.exists()


def test_lv76_an_unsigned_401_is_not_proof_on_the_first_read(home, monkeypatch, rec):
    # LV76 (a) — 거절 MAC 없는 401
    coord = Coordinator()
    box = paired_box(home, monkeypatch, rec, coord)
    before = box.config_bytes()
    rec.routes[GET] = lambda _r, _s: jbody(401, {"error": "invalid token"})
    res = box.run(yes=True)
    assert (res.state, res.why, res.exit) == ("leaving", "unverified", 3)
    assert box.config_bytes() == before


def test_lv76_an_unsigned_401_after_a_202_waits_sixty_seconds_then_leaves(home, monkeypatch, rec):
    # LV76 (b) — 증명 없는 401 이 61초 이어진다(가짜 시계)
    coord = Coordinator()
    box = paired_box(home, monkeypatch, rec, coord)
    before = box.config_bytes()
    first_bad: dict[str, float] = {}
    offsets: list[float] = []

    def get(_r: Recorder, _s: Seen):
        if "posted" not in first_bad:
            return jbody(200, device_doc(jobs=[job(7)]))
        first_bad.setdefault("t", box.tick.t)
        offsets.append(box.tick.t - first_bad["t"])
        return jbody(401, {"error": "invalid token"})

    def post(_r: Recorder, s: Seen):
        first_bad["posted"] = box.tick.t
        doc = {"v": 1, "name": "build-01", "state": "removing", "cancelling": [7], "cancelled": []}
        return leave_answer(coord, s, 202, doc, "removing")

    rec.routes[GET] = get
    rec.routes[POST] = post
    res = box.run(yes=True)
    assert (res.state, res.why, res.exit) == ("leaving", "wait_timeout", 3)
    assert any(55 <= o < 60 for o in offsets)  # 59초에는 아직 기다린다
    assert offsets[-1] > 60  # 61초에 끝난다
    assert box.config_bytes() == before
