"""`POST /pair` — 본문을 붙잡은 사이 관리자 토큰이 폐기되거나 바뀌면 창은 열리지 않는다.

서버는 토큰을 보고 본문을 읽는다. 본문을 늦게 보내는 사이 그 토큰이 폐기돼도 창이 열렸다. 쓰는 자리
(창을 만드는 잠금 안)에서 **인증한 그 토큰**이 지금도 살아 있는지 본다 — 로그인 표가 쓰는 방식이다
(`test_login_link_m8.py` 의 IN155). 시계는 쓰지 않는다: 서버가 인증을 마치면 시험이 알려 받고, 그때
토큰을 바꾼 뒤 본문을 놓는다.
"""

from __future__ import annotations

import hashlib
import http.client
import json
import threading

import pytest

from test_pairing_server import T0, PairServer


@pytest.fixture
def ps(tmp_path):
    s = PairServer(tmp_path)
    yield s
    s.close()


def held_open(ps: PairServer, change) -> tuple[int, bytes]:
    """헤더만 보내 서버가 admin 을 인증하게 한 뒤, `change()` 를 하고 본문을 보낸다."""
    authed = threading.Event()
    real = ps.app.require_admin

    def signalling(token):
        got = real(token)
        authed.set()  # 서버가 이 토큰을 인증했다 — 이제 본문을 기다린다
        return got

    ps.app.require_admin = signalling  # type: ignore[method-assign]
    body = json.dumps({"kind": "worker"}).encode()
    conn = http.client.HTTPConnection("127.0.0.1", ps.port, timeout=15)
    conn.putrequest("POST", "/pair")
    conn.putheader("Authorization", f"Bearer {ps.tokens['admin']}")
    conn.putheader("Content-Type", "application/json")
    conn.putheader("Content-Length", str(len(body)))
    conn.endheaders()
    assert authed.wait(10), "the server never authenticated the request"
    change()  # 인증은 끝났고 본문은 아직이다
    conn.send(body)
    resp = conn.getresponse()
    payload = resp.read()
    conn.close()
    return resp.status, payload


def test_pair_open_revoked_a_token_revoked_while_the_body_is_held_opens_no_window(ps):
    status, payload = held_open(ps, lambda: ps.store.revoke_token("macmini-admin", T0))
    assert status == 401, payload
    assert ps.app._pair_windows.windows == []


def test_pair_open_revoked_a_token_replaced_while_the_body_is_held_opens_no_window(ps):
    def replace() -> None:
        # 같은 이름의 행에 새 비밀이 든다(다시 내기 · `--replace` 가 남기는 끝 상태)
        conn = ps.store._conn()
        conn.execute(
            "UPDATE tokens SET sha256=? WHERE name=?",
            (hashlib.sha256(b"new").hexdigest(), "macmini-admin"),
        )

    status, payload = held_open(ps, replace)
    assert status == 401, payload
    assert ps.app._pair_windows.windows == []


def test_pair_open_revoked_a_live_token_still_opens_the_window(ps):
    status, payload = held_open(ps, lambda: None)
    assert status == 201, payload
    assert len(ps.app._pair_windows.windows) == 1
