"""M10 PR1 — 메인이 옮겨 간 것을 끊기가 따라간다(docs/m10-workplan.md LV130 · LV142, M9 PR2).

`rcm leave` 와 알리미의 요청은 `server-moved.json` 으로 시작하고, 503 `handed_over` 를 만나면
`MoveFollower` 가 따라간다. 짝지은 워커는 새 주소가 같은 신원을 증명해야 옮기고 증명하지 못하면
토큰은 그 서버로 가지 않는다. 서버 둘은 `Recorder`(짝지은) · `Scripted`(짝짓지 않은)다.
"""

from __future__ import annotations

from pathlib import Path
from typing import Any

import pytest

from m10_system_guard import refuse_real_system  # noqa: F401
from remote_ci_monitor import client
from test_leave_cli_m10 import GET, POST, REMOVED, Box, Scripted, device_doc, job
from test_leave_notifier_m10 import NOW, Stage, iso, leaving_box
from test_pairing_client import Coordinator, Recorder, Seen, impostor_hello, jbody


@pytest.fixture
def home(refuse_real_system) -> Path:  # noqa: F811
    return refuse_real_system


@pytest.fixture
def scripted():
    boxes: list[Scripted] = []

    def make(routes: dict[tuple[str, str], list[Any]]) -> Scripted:
        server = Scripted(routes)
        boxes.append(server)
        return server

    yield make
    for server in boxes:
        server.close()


@pytest.fixture
def pair_servers():
    made: list[Recorder] = []

    def make() -> Recorder:
        rec = Recorder()
        made.append(rec)
        return rec

    yield make
    for rec in made:
        rec.close()


def authorized(rec: Recorder) -> list[str]:
    return [f"{s.method} {s.path.split('?')[0]}" for s in rec.with_authorization()]


HELLO = ("POST", "/pair/hello")
LEFT_DEVICE = ("GET", "/worker/device")
LEFT_POST = ("POST", "/worker/leave")


# ── LV130 — 알리미는 시작할 때 `server-moved.json` 의 서버로 간다 ──────────────────


def test_lv130_the_notifier_starts_at_the_server_the_move_file_names(home, monkeypatch, scripted):
    new = scripted({GET: [(200, device_doc(jobs=[job(7)])), (401, {"error": "invalid token"})]})
    new.routes[POST] = [REMOVED]
    old = scripted({})
    box = leaving_box(home, monkeypatch, old.url)
    client.write_server_moved(
        box.data / client.SERVER_MOVED_FILE,
        frm=old.url,
        to=new.url,
        pair_id=None,
        at=iso(NOW),
        chain=1,
    )
    assert Stage(box, after=5).run() == 0
    assert old.requests == []  # 옛 주소로 가는 요청이 0건이다
    assert new.count(*GET) >= 1 and new.count(*POST) == 1
    assert not box.config.exists()


def test_lv130_a_move_file_from_another_server_is_not_followed(home, monkeypatch, scripted):
    new = scripted({})
    old = scripted({GET: [(401, {"error": "invalid token"})]})
    box = leaving_box(home, monkeypatch, old.url)
    client.write_server_moved(
        box.data / client.SERVER_MOVED_FILE,
        frm="http://127.0.0.1:9",  # 설정의 `server` 와 다르다 — 사람이 고친 것이다
        to=new.url,
        pair_id=None,
        at=iso(NOW),
        chain=1,
    )
    Stage(box, after=3).run()
    assert new.requests == [] and old.requests


# ── LV142 — `handed_over` 를 따라간다(M9 PR2) ─────────────────────────────────────


def paired_pair(pair_servers, coord: Coordinator) -> tuple[Recorder, Recorder]:
    old, new = pair_servers(), pair_servers()
    old.routes[HELLO] = coord.hello_route()
    new.routes[HELLO] = coord.hello_route()
    old.routes[LEFT_DEVICE] = lambda _r, _s: jbody(
        503,
        {"error": "handed over", "code": "handed_over", "to_url": new.url},
    )
    return old, new


def test_lv142_a_proven_new_coordinator_is_followed_and_the_move_is_written(
    home, monkeypatch, pair_servers
):
    coord = Coordinator()
    old, new = paired_pair(pair_servers, coord)

    def device(_r: Recorder, _s: Seen):
        return jbody(200, device_doc(jobs=[job(7)]))

    def leave(_r: Recorder, s: Seen):
        import hashlib

        from remote_ci_monitor.core import pairing as cp

        nonce = s.headers.get("X-RCM-Pair-Nonce", "")
        mac = cp.pair_mac(
            coord.k,
            "rcm-leave-v1",
            "POST",
            "/worker/leave",
            "200",
            "removed",
            nonce,
            hashlib.sha256(s.body).hexdigest(),
        )
        doc = {"v": 1, "name": "build-01", "state": "removed", "cancelled": [7], "leave_mac": mac}
        return jbody(200, doc)

    seen: list[Any] = []

    def leave_seen(rec: Recorder, s: Seen):
        # 치우기는 이 파일도 지운다 — 보낼 때의 파일을 본다
        seen.append(client.read_server_moved(box.data / client.SERVER_MOVED_FILE))
        return leave(rec, s)

    new.routes[LEFT_DEVICE] = device
    new.routes[LEFT_POST] = leave_seen
    box = Box(home, monkeypatch, old.url, pair_secret=coord.pair_secret)
    res = box.run(yes=True)
    assert (res.state, res.exit) == ("removed", 0), box.text()
    moved = seen[0] or {}
    assert moved.get("to") == new.url and moved.get("from") == old.url
    assert authorized(old) == ["GET /worker/device"]  # 알림을 받은 그 한 번뿐이다
    assert authorized(new) == ["GET /worker/device", "POST /worker/leave"]


def test_lv142_a_new_coordinator_that_cannot_prove_itself_gets_no_token(
    home, monkeypatch, pair_servers
):
    coord = Coordinator()
    old, new = paired_pair(pair_servers, coord)
    new.routes[HELLO] = impostor_hello
    box = Box(home, monkeypatch, old.url, pair_secret=coord.pair_secret)
    before = box.config_bytes()
    res = box.run(yes=True)
    assert (res.state, res.why, res.exit) == ("leaving", "unverified", 3), box.text()
    assert authorized(new) == []  # 증명하지 못한 서버로 토큰이 가지 않는다
    assert box.config_bytes() == before
    assert client.read_server_moved(box.data / client.SERVER_MOVED_FILE) is None


def test_lv142_the_notifier_follows_the_announcement_to_the_next_request(
    home, monkeypatch, scripted
):
    new = scripted({GET: [(200, device_doc(jobs=[job(7)])), (401, {"error": "invalid token"})]})
    new.routes[POST] = [REMOVED]
    old = scripted({})
    old.routes[GET] = [(503, {"error": "handed over", "code": "handed_over", "to_url": new.url})]
    box = leaving_box(home, monkeypatch, old.url)
    assert Stage(box, after=5).run() == 0
    assert old.with_token() == [GET]  # 알림을 받은 한 번뿐이다
    assert new.count(*POST) == 1
    moved = client.read_server_moved(box.data / client.SERVER_MOVED_FILE)
    assert moved is None or moved["to"] == new.url  # 치운 뒤에는 파일도 없다
    assert not box.config.exists()


def test_lv142_the_notifier_goes_on_at_the_new_server_in_its_next_turn(home, monkeypatch, scripted):
    """한 번 옮기면 다음 바퀴도 새 서버다 — 같은 알림을 다시 받아 사슬을 채우지 않는다."""
    new = scripted({GET: [(200, device_doc(jobs=[job(7)]))], POST: [(202, REMOVING_DOC)]})
    old = scripted({})
    old.routes[GET] = [(503, {"error": "handed over", "code": "handed_over", "to_url": new.url})]
    box = leaving_box(home, monkeypatch, old.url)
    Stage(box, after=4).run()
    assert old.with_token() == [GET]
    assert new.count(*GET) >= 3  # 둘째 · 셋째 바퀴도 새 서버로 간다


REMOVING_DOC = {"v": 1, "name": "build-01", "state": "removing", "cancelling": [7], "cancelled": []}
