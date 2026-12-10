"""M10 PR3 — 서브의 화면이 부르는 두 라우트: `GET /api/devices/here` · `POST /api/devices/leave`
(docs/m10-workplan.md §4.6 · 결정 629, 시나리오 LV105 · LV106 · LV121 ~ LV124).

서버는 in-process HTTP 다. 요청의 출발 주소는 서버가 받은 소켓의 상대 주소를 바꿔 끼워(`peer`)
만든다. 진짜 소켓은 늘 루프백이라 주소 길을 탈 수 없기 때문이다. 호스트 열쇠는 서버의 두 함수를
고정해 정한다. 시간은 주입한 시계고 진짜 sleep 은 없다. 시험 가드(`refuse_real_system`)가 서비스
관리자와 `~/.ssh` 를 막는다.
"""

from __future__ import annotations

from contextlib import contextmanager
from typing import Any

import pytest

from handover_support import HandoverServer, fake_services  # noqa: F401
from m10_system_guard import refuse_real_system  # noqa: F401
from remote_ci_monitor.core import handover as ch
from test_worker_api import T0

LOCAL_KEY = "hk-main"
OWN_IP = "192.0.2.10"
A_IP, B_IP, PHONE_IP = "192.0.2.21", "192.0.2.31", "192.0.2.50"
HOSTS = {"build-01": "hk-a", "build-02": "hk-b"}
JOB_BODY = {"jobs": []}


@contextmanager
def peer(srv: HandoverServer, addr: str):
    """서버가 받는 연결의 상대 주소를 `addr` 로 보이게 한다."""
    orig = srv.httpd.get_request

    def get_request():
        sock, got = orig()
        return sock, (addr, got[1], *got[2:])

    srv.httpd.get_request = get_request  # type: ignore[method-assign]
    try:
        yield
    finally:
        del srv.httpd.get_request


def at(srv: HandoverServer, addr: str, method: str, path: str, **kw: Any):
    with peer(srv, addr):
        return srv.req(method, path, **kw)


def client(srv: HandoverServer, name: str, host: str | None, kind: str = "client") -> str:
    """`paired_host` 가 있는 브라우저 토큰 하나."""
    srv.tokens[name] = srv.store.add_token(name, now=T0, kind=kind, admin=kind == "admin")
    if host is not None:
        srv.store._conn().execute("UPDATE tokens SET paired_host=? WHERE name=?", (host, name))
    return srv.tokens[name]


def worker(srv: HandoverServer, name: str, addr: str, *, paired: bool = True) -> None:
    """워커 하나를 `addr` 에서 heartbeat 한 상태로 — `paired` 거짓이면 손으로 만든 토큰이다."""
    if paired:
        srv.paired(name)
    else:
        srv.registered(name)
    srv.store._conn().execute("UPDATE tokens SET paired_host=? WHERE name=?", (name, name))
    with peer(srv, addr):
        status, body = srv.heartbeat(name, jobs=[])
    assert status == 200, body


@pytest.fixture
def srv(tmp_path, fake_services):  # noqa: F811
    s = HandoverServer(tmp_path, lanes=2)
    s.services = fake_services
    s.app.host_of = lambda w, report=None: HOSTS.get(w)  # type: ignore[method-assign]
    s.app.local_host_key = lambda: LOCAL_KEY  # type: ignore[method-assign]
    s.app.pair_ips_fn = lambda: [OWN_IP]
    s.cfg.server.port = 0
    worker(s, "build-01", A_IP)
    worker(s, "build-02", B_IP)
    client(s, "build-01-web", "build-01")
    client(s, "build-02-web", "build-02")
    yield s
    s.close()


def row_of(srv: HandoverServer, name: str) -> dict[str, Any]:
    status, body = srv.req("GET", "/api/devices", token="admin")
    assert status == 200, body
    return next(d for d in body["devices"] if d["name"] == name)


def leave_body(srv: HandoverServer, name: str = "build-01") -> dict[str, Any]:
    d = row_of(srv, name)
    return {"name": name, "connected_at": d["connected_at"], "jobs": []}


def untouched(srv: HandoverServer, name: str) -> None:
    """끊기가 아무것도 바꾸지 않았다 — 토큰 · 삭제 표시 · 서버 상태."""
    row = srv.store.token_row(name)
    assert row is not None and row.revoked_at is None, name
    assert name not in srv.store.removal_marks(), name


# ── LV106 ────────────────────────────────────────────────────────────────────


def test_lv106_a_client_of_the_computer_gets_only_its_own_worker_lines(srv):
    status, body = at(srv, A_IP, "GET", "/api/devices/here", token="build-01-web")
    assert status == 200, body
    assert body["v"] == 1 and body["why"] is None
    assert body["computer"]["workers"] == ["build-01"]
    assert [d["name"] for d in body["devices"]] == ["build-01"]
    assert body["devices"][0]["paired"] is True
    assert "generated_at" in body


def test_lv106_a_client_without_a_computer_is_told_so_and_gets_no_lines(srv):
    client(srv, "phone-web", None)
    status, body = at(srv, A_IP, "GET", "/api/devices/here", token="phone-web")
    assert status == 200, body
    assert body["why"] == "no_computer" and body["computer"] is None and body["devices"] == []


def test_lv106_one_host_name_on_two_computers_is_no_computer(srv):
    # 같은 paired_host 를 쓰는 워커 둘이 다른 호스트 열쇠 — 어느 컴퓨터인지 알 수 없다
    srv.store._conn().execute("UPDATE tokens SET paired_host='build-01' WHERE name='build-02'")
    status, body = at(srv, A_IP, "GET", "/api/devices/here", token="build-01-web")
    assert status == 200, body
    assert body["why"] == "no_computer" and body["devices"] == []


@pytest.mark.parametrize("host", [None, "build-01"])
def test_lv106_an_admin_token_is_never_this_computer(srv, host):
    client(srv, "main-web", host, kind="admin")
    status, body = at(srv, A_IP, "GET", "/api/devices/here", token="main-web")
    assert status == 200, body
    assert body["why"] == "no_computer" and body["devices"] == []


def test_lv106_a_token_of_one_computer_from_the_address_of_another_is_a_mismatch(srv):
    status, body = at(srv, B_IP, "GET", "/api/devices/here", token="build-01-web")
    assert status == 200, body
    assert body["why"] == "address_mismatch" and body["devices"] == []
    assert body["computer"]["workers"] == ["build-01"]


def test_lv106_a_loopback_address_proves_nothing(srv):
    status, body = srv.req("GET", "/api/devices/here", token="build-01-web")
    assert status == 200, body
    assert body["why"] == "address_mismatch" and body["devices"] == []


def test_lv106_a_worker_token_may_not_read_it(srv):
    status, body = at(srv, A_IP, "GET", "/api/devices/here", token="build-01")
    assert status == 403, body


# ── LV105 · LV122 · LV123 ────────────────────────────────────────────────────


def test_lv105_the_client_of_the_computer_leaves_it(srv):
    body = leave_body(srv)
    status, answer = at(
        srv, A_IP, "POST", "/api/devices/leave", token="build-01-web", json_body=body
    )
    assert status in (200, 202), answer
    assert answer["name"] == "build-01" and answer["state"] in ("removed", "removing")
    other = srv.store.token_row("build-02")
    assert other is not None and other.revoked_at is None


def test_lv105_another_computers_client_is_refused_and_nothing_changes(srv):
    body = leave_body(srv)
    status, answer = at(
        srv, B_IP, "POST", "/api/devices/leave", token="build-02-web", json_body=body
    )
    assert status == 403 and answer.get("code") == "not_this_computer", answer
    untouched(srv, "build-01")


def test_lv105_another_computers_client_from_the_address_of_the_target_is_refused(srv):
    # 주소 길은 맞다(build-01 의 주소) — 그래도 토큰 길이 다른 컴퓨터를 말하면 끊을 수 없다
    status, answer = at(
        srv, A_IP, "POST", "/api/devices/leave", token="build-02-web", json_body=leave_body(srv)
    )
    assert status == 403 and answer.get("code") == "not_this_computer", answer
    untouched(srv, "build-01")


@pytest.mark.parametrize("host", [None, "build-01"])
def test_lv105_an_admin_token_is_refused_even_with_a_paired_host(srv, host):
    client(srv, "main-web", host, kind="admin")
    status, answer = at(
        srv, A_IP, "POST", "/api/devices/leave", token="main-web", json_body=leave_body(srv)
    )
    assert status == 403 and answer.get("code") == "no_computer", answer
    untouched(srv, "build-01")


def test_lv105_a_worker_token_is_refused(srv):
    status, answer = at(
        srv, A_IP, "POST", "/api/devices/leave", token="build-01", json_body=leave_body(srv)
    )
    assert status == 403, answer
    untouched(srv, "build-01")


def test_lv105_no_token_is_401(srv):
    status, answer = at(srv, A_IP, "POST", "/api/devices/leave", json_body=leave_body(srv))
    assert status == 401, answer
    untouched(srv, "build-01")


def test_lv122_the_address_of_another_computer_does_not_leave_this_one(srv):
    body = leave_body(srv)
    status, answer = at(
        srv, B_IP, "POST", "/api/devices/leave", token="build-01-web", json_body=body
    )
    assert status == 403 and answer.get("code") == "not_this_computer", answer
    untouched(srv, "build-01")
    # 같은 토큰이 그 컴퓨터의 주소에서 보내면 간다
    status, answer = at(
        srv, A_IP, "POST", "/api/devices/leave", token="build-01-web", json_body=body
    )
    assert status in (200, 202), answer


def test_lv122_a_worker_of_another_computer_is_not_in_the_proof(srv):
    body = leave_body(srv, "build-02")
    status, answer = at(
        srv, A_IP, "POST", "/api/devices/leave", token="build-01-web", json_body=body
    )
    assert status == 403 and answer.get("code") == "not_this_computer", answer
    untouched(srv, "build-02")


def test_lv123_a_worker_made_by_hand_cannot_be_left_from_the_page(tmp_path, fake_services):  # noqa: F811
    s = HandoverServer(tmp_path, lanes=2)
    try:
        s.app.host_of = lambda w, report=None: HOSTS.get(w)  # type: ignore[method-assign]
        s.app.local_host_key = lambda: LOCAL_KEY  # type: ignore[method-assign]
        s.app.pair_ips_fn = lambda: [OWN_IP]
        worker(s, "build-02", B_IP, paired=False)
        client(s, "build-02-web", "build-02")
        assert row_of(s, "build-02")["paired"] is False
        status, answer = at(
            s,
            B_IP,
            "POST",
            "/api/devices/leave",
            token="build-02-web",
            json_body=leave_body(s, "build-02"),
        )
        assert status == 409 and answer.get("code") == "device_not_paired", answer
        untouched(s, "build-02")
    finally:
        s.close()


def test_lv105_a_body_of_the_wrong_shape_is_400_after_the_proof_of_the_token(srv):
    status, answer = at(
        srv,
        A_IP,
        "POST",
        "/api/devices/leave",
        token="build-01-web",
        json_body={"name": "build-01"},
    )
    assert status == 400, answer
    assert answer.get("code") == "bad_device_request"


# ── LV121 ────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "method,path", [("GET", "/api/devices/here"), ("POST", "/api/devices/leave")]
)
@pytest.mark.parametrize("payload", [None, {"nope": 1}])
def test_lv121_the_two_routes_without_a_token_are_401_and_not_400(srv, method, path, payload):
    status, answer = srv.req(method, path, json_body=payload)
    assert status == 401, (status, answer)
    status, answer = srv.req(method, path, body=b"{not json")
    assert status == 401, (status, answer)


def test_lv121_the_wrong_method_is_405(srv):
    status, _ = srv.req("POST", "/api/devices/here", token="build-01-web", json_body={})
    assert status == 405
    status, _ = srv.req("GET", "/api/devices/leave", token="build-01-web")
    assert status == 405


# ── LV124 (a) ────────────────────────────────────────────────────────────────


def test_lv124_a_target_that_leaves_from_the_page_while_offered_cancels_the_handover(srv):
    srv.offer("build-02")
    assert srv.state() == ch.OFFERED
    body = leave_body(srv, "build-02")
    status, answer = at(
        srv, B_IP, "POST", "/api/devices/leave", token="build-02-web", json_body=body
    )
    assert status in (200, 202), answer
    assert srv.row() is None
    assert srv.store.handover_last()["code"] == ch.CODE_TARGET_LEFT


def test_lv124_another_computer_leaving_keeps_the_handover(srv):
    srv.offer("build-02")
    status, answer = at(
        srv, A_IP, "POST", "/api/devices/leave", token="build-01-web", json_body=leave_body(srv)
    )
    assert status in (200, 202), answer
    assert srv.state() == ch.OFFERED


def test_lv124_a_refused_leave_does_not_cancel_the_handover(srv):
    srv.offer("build-02")
    body = leave_body(srv, "build-02")
    status, answer = at(
        srv, A_IP, "POST", "/api/devices/leave", token="build-01-web", json_body=body
    )
    assert status == 403, answer
    assert srv.state() == ch.OFFERED


def test_lv124_a_stale_body_answered_409_leaves_the_offered_handover_as_it_was(srv):
    srv.offer("build-02")
    body = leave_body(srv, "build-02")
    body["connected_at"] = "2020-01-01T00:00:00.000000Z"  # 낡은 본문 — 그사이 다시 연결됐다
    status, answer = at(
        srv, B_IP, "POST", "/api/devices/leave", token="build-02-web", json_body=body
    )
    assert status == 409 and answer.get("code") == "device_changed", answer
    assert srv.state() == ch.OFFERED
    untouched(srv, "build-02")


def test_lv124_after_the_seal_the_write_gate_answers_409_handing_over(srv):
    srv.to_sealed("build-02")
    body = leave_body(srv, "build-02")
    status, answer = at(
        srv, B_IP, "POST", "/api/devices/leave", token="build-02-web", json_body=body
    )
    assert status == 409 and answer.get("code") == ch.HANDING_OVER, answer
    assert srv.state() == ch.SEALED
    untouched(srv, "build-02")
