"""M5w PR3 서버 — knock 창 · 직접 신청 · claim · mismatch · 속도 상한(docs/m5w-workplan.md §4.2 ·
§4.3 · §4.4 「속도 상한」 · §4.7 · §7).

서버는 in-process HTTP(`test_pairing_server.PairServer`, 주입 시계)다. 기기는 진짜 기기 코드가
아니라 `core.knock` 로 와이어대로 신청 · claim 을 보내는 시험용 기기(`Device`)다. 진짜 기기와
함께 도는 행은 PR5 의 e2e 가 맡는다.

출발 주소가 여럿 필요한 시험은 소켓 없이 핸들러를 부른다(`send`). HTTP 로 가면 출발 주소가
언제나 127.0.0.1 이기 때문이다. 기기 비밀 · 코드 · 토큰은 실행 중에 만든다(§8 — 커밋하는 64자
hex 리터럴은 없다). 시계는 손으로 민다. 진짜 잠은 없다.
"""

from __future__ import annotations

import base64
import email.message
import hashlib
import io
import json
import secrets
import socket
import sqlite3
import threading
from typing import Any

import pytest

from remote_ci_monitor import cli
from remote_ci_monitor import pairing as pairing_mod
from remote_ci_monitor import server as server_mod
from remote_ci_monitor.core import pairing as cp
from remote_ci_monitor.core.knock import (
    knock_claim_proof,
    knock_id_of,
    verify_knock_ready,
    verify_knock_response,
)
from remote_ci_monitor.store import StoreError
from test_pairing_server import OrderLock, PairServer, run_named

WAITING = b'{"v":1,"state":"waiting"}'
BAD_KNOCK = b'{"error":"bad knock request","code":"bad_knock_request"}'
NO_WINDOW = b'{"error":"no open pairing window for that code","code":"no_pairing_window"}'
RATE_LIMITED = "knock_rate_limited"
ADDR = "192.0.2.10"


# ── 시험용 기기 ─────────────────────────────────────────────────────────────


_CODE_KEYS: dict[str, bytes] = {}


def code_key_of(code: str) -> bytes:
    """scrypt 는 코드마다 한 번만(시험이 빨리 돌게)."""
    if code not in _CODE_KEYS:
        _CODE_KEYS[code] = cp.pair_code_key(code)
    return _CODE_KEYS[code]


class Device:
    """와이어대로 말하는 시험용 기기 — 기기 비밀 · 코드는 실행마다 새로 만든다(§4.2)."""

    def __init__(
        self,
        host_name: str = "mac-mini",
        *,
        os_name: str = "macos",
        version: str = "0.15.0",
        role: str = "worker",
        secret: str | None = None,
    ) -> None:
        self.secret = secret or secrets.token_hex(32)
        self.knock_id = knock_id_of(self.secret)
        self.short = self.knock_id[:6]
        self.host_name = host_name
        self.os_name = os_name
        self.version = version
        self.role = role
        self.code = pairing_mod.new_code()
        self.nonce = ""
        self.worker_nonce = ""

    @property
    def code_key(self) -> bytes:
        return code_key_of(self.code)

    def knock_body(self, **override: Any) -> dict[str, Any]:
        self.nonce = secrets.token_hex(32)
        body = {
            "v": 1,
            "knock_secret": self.secret,
            "host_name": self.host_name,
            "os": self.os_name,
            "version": self.version,
            "role": self.role,
            "nonce": self.nonce,
        }
        body.update(override)
        return body

    def claim_body(self, window_id: str, kind: str, *, code_key: bytes | None = None) -> dict:
        self.worker_nonce = secrets.token_hex(32)
        key = self.code_key if code_key is None else code_key
        return {
            "v": 1,
            "knock_secret": self.secret,
            "window_id": window_id,
            "host_name": self.host_name,
            "worker_nonce": self.worker_nonce,
            "proof": knock_claim_proof(
                key, self.knock_id, window_id, kind, self.host_name, self.worker_nonce
            ),
        }

    def mismatch_body(self, window_id: str) -> dict:
        return {"v": 1, "knock_secret": self.secret, "window_id": window_id, "mismatch": True}


# ── 출발 주소를 고르는 요청(소켓 없이 핸들러를 부른다) ──────────────────────


def send(
    ps: PairServer,
    path: str,
    body: Any = None,
    *,
    addr: str = ADDR,
    method: str = "POST",
    raw: bytes | None = None,
    token: str | None = None,
) -> tuple[int, dict[str, str], bytes]:
    """`client_address` 를 `addr` 로 둔 핸들러에 요청 하나를 넣고 (상태, 헤더, 본문 바이트)."""
    data = raw if raw is not None else (b"" if body is None else json.dumps(body).encode())
    h = server_mod.Handler.__new__(server_mod.Handler)
    msg = email.message.Message()
    msg["Content-Length"] = str(len(data))
    msg["Content-Type"] = "application/json"
    if token is not None:
        msg["Authorization"] = f"Bearer {ps.tokens.get(token, token)}"
    h.headers = msg
    h.command, h.path = method, path
    h.request_version, h.requestline = "HTTP/1.1", f"{method} {path} HTTP/1.1"
    h.client_address = (addr, 40000)
    h.close_connection = False
    h.app = ps.app
    h.server = ps.httpd
    h.wfile = io.BytesIO()
    h.body = server_mod._BodyReader(io.BytesIO(data), len(data))
    h.rfile = h.body
    h._dispatch_inner()
    out = h.wfile.getvalue()
    head, _, payload = out.partition(b"\r\n\r\n")
    lines = head.decode("latin-1").split("\r\n")
    status = int(lines[0].split()[1])
    headers = {}
    for line in lines[1:]:
        k, _, v = line.partition(":")
        headers[k.strip().lower()] = v.strip()
    return status, headers, payload


def knock(ps: PairServer, dev: Device, *, addr: str = ADDR, **override: Any) -> tuple[int, Any]:
    status, _, payload = send(ps, "/pair/knock", dev.knock_body(**override), addr=addr)
    return status, payload


def claim(ps: PairServer, body: dict, *, addr: str = ADDR) -> tuple[int, bytes]:
    status, _, payload = send(ps, "/pair/knock/claim", body, addr=addr)
    return status, payload


def open_knock(ps: PairServer, dev: Device, kind: str = "worker", **body: Any):
    return ps.req(
        "POST",
        "/pair",
        token="admin",
        json_body={"kind": kind, "knock_id": dev.knock_id, "code": dev.code, **body},
    )


def opened_knock(ps: PairServer, dev: Device, kind: str = "worker", **body: Any) -> dict:
    status, doc = open_knock(ps, dev, kind, **body)
    assert status == 201, (status, doc)
    return doc


def windows(ps: PairServer) -> list[dict]:
    status, doc = ps.req("GET", "/pair", token="admin")
    assert status == 200, doc
    return doc["windows"]


def window(ps: PairServer, wid: str) -> dict:
    return next(w for w in windows(ps) if w["id"] == wid)


def failures(ps: PairServer, kind: str = "worker") -> int:
    state = ps.app.pair_window_state(kind)
    assert state is not None
    return state["failures"]


def token_rows(ps: PairServer) -> int:
    return int(ps.store._conn().execute("SELECT COUNT(*) FROM tokens").fetchone()[0])


def paired_rows(ps: PairServer) -> int:
    q = "SELECT COUNT(*) FROM tokens WHERE pair_id IS NOT NULL"
    return int(ps.store._conn().execute(q).fetchone()[0])


def ready_window(ps: PairServer, dev: Device, kind: str = "worker", **body: Any) -> dict:
    """기기가 신청해 목록에 오른 뒤 관리자가 창을 열고, 기기가 ready 를 받는다."""
    assert knock(ps, dev)[1] == WAITING
    opened_knock(ps, dev, kind, **body)
    status, payload = knock(ps, dev)
    assert status == 200, payload
    ready = json.loads(payload)
    assert verify_knock_ready(dev.code_key, dev.knock_id, dev.nonce, ready), ready
    return ready


@pytest.fixture
def ps(tmp_path):
    s = PairServer(tmp_path)
    yield s
    s.close()


# ── 창 열기 · 권한 ──────────────────────────────────────────────────────────


def test_lf2_knock_windows_open_only_with_an_admin_bearer_token(tmp_path):
    for read_auth in ("none", "basic"):
        s = PairServer(tmp_path / read_auth, read_auth=read_auth)
        try:
            dev = Device()
            assert knock(s, dev)[1] == WAITING
            body = {"kind": "worker", "knock_id": dev.knock_id, "code": dev.code}
            seen = [s.req("POST", "/pair", json_body=body)[0]]
            seen.append(s.req("POST", "/pair", token="alice", json_body=body)[0])
            seen.append(s.req("POST", "/pair", token="build-02", json_body=body)[0])
            basic = f"macmini-admin:{s.tokens['admin']}".encode()
            auth = {"Authorization": "Basic " + base64.b64encode(basic).decode()}
            seen.append(s.req("POST", "/pair", json_body=body, headers=auth)[0])
            assert set(seen) <= {401, 403}, (read_auth, seen)
            assert windows(s) == []
        finally:
            s.close()


def test_lf4_the_code_is_nowhere_after_a_knock_window_opens(ps):
    dev = Device()
    assert knock(ps, dev)[1] == WAITING
    status, doc = open_knock(ps, dev)
    assert status == 201, doc
    assert doc["code"] is None and doc["knock_id"] == dev.knock_id
    texts = [json.dumps(doc)]
    texts.append(json.dumps(ps.req("GET", "/pair", token="admin")[1]))
    texts.append(json.dumps(ps.req("GET", "/pair/nearby", token="admin")[1]))
    texts.append(json.dumps(ps.req("GET", "/api/status", token="admin")[1]))
    texts.append(json.dumps(ps.req("GET", "/api/machines", token="admin")[1]))
    texts.extend(ps.logs)
    blob = "\n".join(texts)
    assert cp.format_pair_code(dev.code) not in blob
    assert dev.code not in blob


def test_lf6_a_taken_name_refuses_the_claim_and_keeps_the_window_and_the_old_token(ps):
    old = ps.store.add_token("mac-mini", admin=False, now=ps.clock())
    dev = Device("mac-mini")
    ready = ready_window(ps, dev)
    status, payload = claim(ps, dev.claim_body(ready["window_id"], "worker"))
    assert status == 409 and json.loads(payload)["code"] == "name_taken", payload
    assert window(ps, ready["window_id"])["state"] == "open"
    assert ps.req("GET", "/api/whoami", token=old)[0] == 200


def test_lf6_b_a_replace_knock_window_swaps_the_token_of_that_name(ps):
    """replace 로 연 knock 창의 claim 은 같은 이름의 토큰을 바꾼다 — 옛 토큰은 401, 새 토큰은
    통과, 그 이름의 살아 있는 행은 하나다(P5 GAP, m5tc PI19 b 와 같은 규칙)."""
    first = ps.paired_by_exchange("worker", "build-01")
    ps.tokens["old"] = first["token"]
    dev = Device("elsewhere")
    ready = ready_window(ps, dev, name=first["name"], replace=True)
    status, payload = claim(ps, dev.claim_body(ready["window_id"], "worker"))
    assert status == 200, payload
    out = json.loads(payload)
    assert out["name"] == first["name"]
    ps.tokens["new"] = out["token"]
    assert ps.req("GET", "/worker/spec", token="old")[0] == 401
    assert ps.req("GET", "/worker/spec", token="new")[0] == 200
    active = [t for t in ps.store.list_tokens() if t.name == first["name"] and t.revoked_at is None]
    assert len(active) == 1
    assert ps.store.token_pair_id(first["token"]) is None


def test_lf7_the_admin_picks_the_kind_and_admin_is_not_a_kind(ps):
    dev = Device("build-box", role="worker")
    ready = ready_window(ps, dev, "client")
    assert ready["kind"] == "client" and ready["pool"] is None
    status, payload = claim(ps, dev.claim_body(ready["window_id"], "client"))
    assert status == 200, payload
    assert verify_knock_response(
        dev.code_key,
        knock_id=dev.knock_id,
        window_id=ready["window_id"],
        kind="client",
        host_name=dev.host_name,
        worker_nonce=dev.worker_nonce,
        body=json.loads(payload),
    )
    info = ps.store.verify_token(json.loads(payload)["token"])
    assert (info.kind, info.pool, info.admin) == ("client", None, False)
    other = Device("other-box")
    assert knock(ps, other)[1] == WAITING
    admins = sum(1 for t in ps.store.list_tokens() if t.admin)
    status, doc = open_knock(ps, other, "admin")
    assert (status, doc["code"]) == (400, "bad_pair_admin_request")
    assert sum(1 for t in ps.store.list_tokens() if t.admin) == admins


def test_lf10_a_replayed_claim_and_six_wrong_proofs_never_mint_a_second_token(ps):
    dev = Device()
    ready = ready_window(ps, dev)
    body = dev.claim_body(ready["window_id"], "worker")
    status, payload = claim(ps, body)
    assert status == 200, payload
    before = token_rows(ps)
    assert claim(ps, body) == (404, NO_WINDOW)
    dev2 = Device("build-two")
    ready2 = ready_window(ps, dev2)
    wrong = code_key_of(pairing_mod.new_code())
    answers = [
        claim(ps, dev2.claim_body(ready2["window_id"], "worker", code_key=wrong)) for _ in range(6)
    ]
    assert answers == [(404, NO_WINDOW)] * 6
    w = window(ps, ready2["window_id"])
    assert (w["state"], w["reason"]) == ("closed", "too_many_wrong_codes")
    assert token_rows(ps) == before


# ── claim 경쟁: 창 잠금 하나가 claim · claim · 취소 · mismatch 를 차례로 세운다 ──────


def pause_claim_inside(ps: PairServer, monkeypatch, thread: str):
    """`thread` 이름의 claim 이 증명을 맞춘 뒤(잠금 안, 행을 쓰기 전) `go` 까지 멈추게 한다.
    다른 스레드는 멈추지 않는다. 기다림의 10초는 결과를 정하지 않는 안전 한도다."""
    inside, go = threading.Event(), threading.Event()
    real = ps.app.pair_presets_count

    def paused(pool: str) -> int:
        if threading.current_thread().name == thread:
            inside.set()
            go.wait(10)
        return real(pool)

    monkeypatch.setattr(ps.app, "pair_presets_count", paused)
    return inside, go


def race(ps: PairServer, first: tuple[str, Any], second: tuple[str, Any], *, hold: bool) -> dict:
    """`first` 가 잠금 안에서 멈춘 사이 `second` 가 잠금 앞에 온 뒤 `first` 를 풀어 준다.
    `hold` 면 `first` 는 잠금을 잡자마자 멈추고(OrderLock.hold), 아니면 claim 이 행을 쓰기 직전에
    멈춘다(`pause_claim_inside` 가 미리 걸어 둔다). 잠금이 없으면 `second` 는 기다리지 않고 먼저
    끝난다 — 그래서 `seen` 은 「잠금 앞에 옴」 또는 「끝남」 어느 쪽에도 켜진다."""
    lock = ps.app._pair_windows.lock
    assert isinstance(lock, OrderLock)
    (name1, fn1), (name2, fn2) = first, second
    results: dict = {}
    held, go = threading.Event(), threading.Event()
    if hold:
        lock.hold[name1] = (held, go)
    t1 = run_named(name1, fn1, results, threading.Event())
    assert (held if hold else ps.inside).wait(10)
    seen = threading.Event()
    lock.arrive[name2] = seen
    t2 = run_named(name2, fn2, results, seen)
    assert seen.wait(10)
    (go if hold else ps.go).set()
    t1.join(10)
    t2.join(10)
    return results


@pytest.fixture
def locked(ps, monkeypatch):
    """창 잠금을 순서를 볼 수 있는 잠금으로 바꾸고 `claim-1` 이 행을 쓰기 직전에 멈추게 한다."""
    monkeypatch.setattr(ps.app._pair_windows, "lock", OrderLock())
    ps.inside, ps.go = pause_claim_inside(ps, monkeypatch, "claim-1")
    return ps


def test_lf10_b_two_claims_with_one_secret_at_once_mint_one_token(locked):
    """같은 기기 비밀의 claim 둘이 겹쳐도 토큰은 하나이고 둘째는 같은 404 다(P5 GAP)."""
    ps = locked
    dev = Device()
    ready = ready_window(ps, dev)
    before = token_rows(ps)
    one = dev.claim_body(ready["window_id"], "worker")
    two = dev.claim_body(ready["window_id"], "worker")
    results = race(
        ps,
        ("claim-1", lambda: ps.app.pair_knock_claim(one, ADDR)),
        ("claim-2", lambda: ps.app.pair_knock_claim(two, ADDR)),
        hold=False,
    )
    assert results["claim-2"] == (404, "no_pairing_window"), results
    assert isinstance(results["claim-1"], dict) and results["claim-1"]["name"] == "mac-mini"
    assert token_rows(ps) == before + 1
    assert window(ps, ready["window_id"])["state"] == "used"


def test_lf10_c_a_claim_and_a_cancel_at_once_end_in_one_of_two_orders(locked):
    """claim 과 취소가 겹치면 claim 200 → 취소 404, 또는 취소 200 → claim 404 뿐이다. 취소된
    창으로 토큰이 나가지 않는다(P5 GAP, m5tc G3 와 같은 규칙)."""
    ps = locked
    dev = Device("box-c1")
    ready = ready_window(ps, dev)
    before = token_rows(ps)
    body = dev.claim_body(ready["window_id"], "worker")
    results = race(
        ps,
        ("claim-1", lambda: ps.app.pair_knock_claim(body, ADDR)),
        ("cancel-1", lambda: ps.app.pair_cancel({"kind": "worker"})),
        hold=False,
    )
    assert results["cancel-1"] == (404, "no_open_window"), results
    assert isinstance(results["claim-1"], dict), results
    assert window(ps, ready["window_id"])["state"] == "used"
    assert token_rows(ps) == before + 1

    dev2 = Device("box-c2")
    ready2 = ready_window(ps, dev2)
    body2 = dev2.claim_body(ready2["window_id"], "worker")
    results = race(
        ps,
        ("cancel-2", lambda: ps.app.pair_cancel({"kind": "worker"})),
        ("claim-2", lambda: ps.app.pair_knock_claim(body2, ADDR)),
        hold=True,
    )
    assert results["claim-2"] == (404, "no_pairing_window"), results
    assert results["cancel-2"]["reason"] == "cancelled", results
    w = window(ps, ready2["window_id"])
    assert (w["state"], w["reason"]) == ("closed", "cancelled")
    assert token_rows(ps) == before + 1


def test_lf63_b_a_claim_and_a_mismatch_report_at_once_end_in_one_of_two_orders(locked):
    """claim 과 mismatch 보고가 겹치면 claim 200 → mismatch 404(창은 used), 또는 mismatch 가
    닫은 뒤 claim 404 뿐이다. 닫힌 창으로 토큰이 나가지 않는다(P5 GAP)."""
    ps = locked
    dev = Device("box-m1")
    ready = ready_window(ps, dev)
    before = token_rows(ps)
    body = dev.claim_body(ready["window_id"], "worker")
    report = dev.mismatch_body(ready["window_id"])
    results = race(
        ps,
        ("claim-1", lambda: ps.app.pair_knock_claim(body, ADDR)),
        ("mismatch-1", lambda: ps.app.pair_knock_claim(report, ADDR)),
        hold=False,
    )
    assert results["mismatch-1"] == (404, "no_pairing_window"), results
    assert isinstance(results["claim-1"], dict), results
    assert window(ps, ready["window_id"])["state"] == "used"
    assert token_rows(ps) == before + 1

    dev2 = Device("box-m2")
    ready2 = ready_window(ps, dev2)
    body2 = dev2.claim_body(ready2["window_id"], "worker")
    report2 = dev2.mismatch_body(ready2["window_id"])
    results = race(
        ps,
        ("mismatch-2", lambda: ps.app.pair_knock_claim(report2, ADDR)),
        ("claim-2", lambda: ps.app.pair_knock_claim(body2, ADDR)),
        hold=True,
    )
    assert results["claim-2"] == (404, "no_pairing_window"), results
    assert results["mismatch-2"] == {"v": 1, "state": "closed", "reason": "code_mismatch"}
    w = window(ps, ready2["window_id"])
    assert (w["state"], w["reason"]) == ("closed", "code_mismatch")
    assert token_rows(ps) == before + 1


def test_lf24_an_unused_knock_window_expires_on_the_server_clock(ps):
    dev = Device()
    ready = ready_window(ps, dev, ttl_minutes=10)
    ps.clock.advance(599)
    assert window(ps, ready["window_id"])["state"] == "open"
    assert json.loads(knock(ps, dev)[1])["state"] == "ready"
    ps.clock.advance(2)
    w = window(ps, ready["window_id"])
    assert (w["state"], w["reason"]) == ("closed", "expired")
    assert w["closed_at"] == w["expires_at"]
    assert knock(ps, dev) == (200, WAITING)


def test_lf26_rcm_pair_sees_the_knock_window_and_cancel_closes_it(
    ps, capsys, monkeypatch, tmp_path
):
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for name in ("RCM_CONFIG", "RCM_SERVER", "RCM_TOKEN", "RCM_CLIENT_CONFIG"):
        monkeypatch.delenv(name, raising=False)
    dev = Device()
    ready = ready_window(ps, dev)
    admin = ["--server", f"http://127.0.0.1:{ps.port}", f"--token={ps.tokens['admin']}"]
    rc = cli.main(["pair", "--worker", *admin])
    out, err = capsys.readouterr()
    assert rc == 1, err
    assert "a worker pairing window is already open until" in err, err
    assert "rcm pair --cancel --worker" in err, err
    assert cli.main(["pair", "--cancel", "--worker", *admin]) == 0, capsys.readouterr().err
    w = window(ps, ready["window_id"])
    assert (w["state"], w["reason"]) == ("closed", "cancelled")


def test_lf34_a_loopback_server_without_public_url_opens_no_knock_window(tmp_path):
    s = PairServer(tmp_path, public_url="", bind="127.0.0.1")
    try:
        dev = Device()
        assert knock(s, dev)[1] == WAITING
        status, doc = open_knock(s, dev)
        assert (status, doc["code"]) == (409, "pair_unreachable")
        assert windows(s) == []
    finally:
        s.close()


def test_lf36_two_admins_opening_the_same_kind_get_one_201_and_one_409(ps):
    ps.tokens["admin2"] = ps.store.add_token("second-admin", admin=True, now=ps.clock())
    a, b = Device("box-a"), Device("box-b")
    for d in (a, b):
        assert knock(ps, d)[1] == WAITING
        d.code_key  # noqa: B018 — scrypt 를 미리 돌려 두 요청이 거의 같이 잠금에 닿게
    barrier = threading.Barrier(2)
    results: dict[str, tuple[int, Any]] = {}

    def go(name: str, dev: Device, token: str) -> None:
        barrier.wait()
        body = {"kind": "worker", "knock_id": dev.knock_id, "code": dev.code}
        results[name] = ps.req("POST", "/pair", token=token, json_body=body)

    threads = [
        threading.Thread(target=go, args=("a", a, "admin")),
        threading.Thread(target=go, args=("b", b, "admin2")),
    ]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    statuses = sorted(r[0] for r in results.values())
    assert statuses == [201, 409], results
    loser = next(r for r in results.values() if r[0] == 409)
    assert loser[1]["code"] == "pair_window_open"


def test_lf36_b_one_machine_has_one_open_window_whatever_the_kind(ps):
    """한 knock id 에 열린 창은 kind 와 상관없이 하나다(P5 GAP). worker 창이 열린 기기에 client
    창을 또 열면 같은 409 `pair_window_open` 이고 창은 그대로 하나다. 그래서 기기가 ready 로 받는
    창과 근처 목록 행이 보이는 창이 언제나 같다. 다른 기기 · CLI 창은 kind 당 하나 규칙 그대로다."""
    dev = Device("box-one")
    ready = ready_window(ps, dev, "worker")
    first = window(ps, ready["window_id"])
    status, doc = open_knock(ps, dev, "client")
    assert (status, doc["code"]) == (409, "pair_window_open"), doc
    assert doc["expires_at"] == first["expires_at"]
    assert "worker pairing window is already open" in doc["error"], doc
    opened = [(w["id"], w["kind"]) for w in windows(ps) if w["state"] == "open"]
    assert opened == [(ready["window_id"], "worker")]
    status, payload = knock(ps, dev)
    again = json.loads(payload)
    assert (status, again["state"], again["window_id"], again["kind"]) == (
        200,
        "ready",
        ready["window_id"],
        "worker",
    )
    rows = ps.req("GET", "/pair/nearby", token="admin")[1]["devices"]
    row = next(d for d in rows if d["id"] == dev.knock_id)
    assert (row["window"]["id"], row["window"]["kind"]) == (ready["window_id"], "worker")
    # 다른 기기의 client 창은 열린다 — 막는 것은 한 기기의 둘째 창뿐이다
    other = Device("box-two")
    assert knock(ps, other)[1] == WAITING
    assert open_knock(ps, other, "client")[0] == 201


def test_lf39_the_open_and_paired_log_lines_name_the_machine_but_hold_no_secret(ps):
    dev = Device("mac-mini")
    ready = ready_window(ps, dev)
    status, payload = claim(ps, dev.claim_body(ready["window_id"], "worker"), addr="192.0.2.44")
    assert status == 200, payload
    out = json.loads(payload)
    opened = [line for line in ps.logs if "window opened by" in line]
    assert len(opened) == 1, ps.logs
    assert "macmini-admin" in opened[0] and "mac-mini" in opened[0] and dev.short in opened[0]
    paired = [line for line in ps.logs if "paired from 192.0.2.44" in line]
    assert len(paired) == 1, ps.logs
    assert f"knock {dev.short}" in paired[0]
    blob = "\n".join(ps.logs)
    for secret in (dev.code, cp.format_pair_code(dev.code), out["token"], out["pair_secret"]):
        assert secret not in blob


def test_lf63_a_mismatch_report_closes_the_window_and_mints_nothing(ps):
    dev = Device()
    ready = ready_window(ps, dev)
    status, payload = claim(ps, dev.mismatch_body(ready["window_id"]))
    assert status == 200 and json.loads(payload) == {
        "v": 1,
        "state": "closed",
        "reason": "code_mismatch",
    }
    w = window(ps, ready["window_id"])
    assert (w["state"], w["reason"]) == ("closed", "code_mismatch")
    assert paired_rows(ps) == 0
    assert any("closed — the machine reported a different code" in line for line in ps.logs)


def test_lf65_a_cli_exchange_does_not_see_a_knock_window(ps):
    dev = Device()
    ready_window(ps, dev)
    body = ps.exchange_body(dev.code, "worker", "build-01")
    status, doc = ps.exchange(body)
    assert (status, doc["code"]) == (404, "no_pairing_window")
    assert failures(ps) == 0


def test_lf66_hundreds_of_anonymous_knocks_and_claims_run_no_scrypt(ps, monkeypatch):
    dev = Device()
    ready = ready_window(ps, dev)
    stranger = Device("stranger")
    wrong_key = code_key_of(pairing_mod.new_code())
    calls: list[int] = []
    real = hashlib.scrypt

    def spy(*a: Any, **kw: Any) -> bytes:
        calls.append(1)
        return real(*a, **kw)

    monkeypatch.setattr(hashlib, "scrypt", spy)
    for i in range(300):
        if i % 10 == 0:
            ps.clock.advance(10)  # 속도 상한 창을 넘긴다 — 여기서 보는 것은 scrypt 다
        assert knock(ps, dev)[0] == 200
        assert knock(ps, stranger)[0] == 200
        status, _ = claim(ps, stranger.claim_body(ready["window_id"], "worker", code_key=wrong_key))
        assert status == 404
    assert calls == []


def test_lf67_the_knock_routes_are_anonymous_writes_and_the_nearby_routes_are_not(tmp_path):
    import test_pairing_server as probe

    for read_auth in ("none", "basic"):
        s = PairServer(tmp_path / read_auth, read_auth=read_auth)
        try:
            for path in ("/pair/knock", "/pair/knock/claim"):
                assert s.req("POST", path, body=b"{}", raw=True)[0] == 400
                for method in ("PUT", "DELETE"):
                    assert s.req(method, path, body=b"{}", raw=True)[0] == 405
            assert s.req("GET", "/pair/nearby", raw=True)[0] == 401
            assert s.req("POST", "/pair/nearby/search", body=b"{}", raw=True)[0] == 401
            assert {("POST", "/pair/knock"), ("POST", "/pair/knock/claim")} <= probe.ANON_ACCEPTED[
                read_auth
            ]
        finally:
            s.close()


def test_lf68_a_knock_id_not_in_the_nearby_list_is_device_gone(ps):
    dev = Device()
    status, doc = open_knock(ps, dev)
    assert (status, doc["code"]) == (409, "device_gone")
    assert doc["error"] == "that machine is no longer waiting — search again"
    assert windows(ps) == []


def test_lf86_a_stranger_who_copies_a_knock_id_gets_the_plain_waiting_bytes(ps):
    stranger = Device("stranger")
    assert knock(ps, stranger) == (200, WAITING)
    dev = Device()
    ready_window(ps, dev)
    assert knock(ps, stranger) == (200, WAITING)


def test_lf87_another_secret_cannot_claim_or_close_the_window(ps):
    dev = Device()
    ready = ready_window(ps, dev)
    other = Device("other")
    wid = ready["window_id"]
    assert claim(ps, other.claim_body(wid, "worker", code_key=dev.code_key)) == (404, NO_WINDOW)
    assert claim(ps, other.mismatch_body(wid)) == (404, NO_WINDOW)
    w = window(ps, wid)
    assert w["state"] == "open"
    assert failures(ps) == 0


def test_lf88_a_right_secret_cannot_reach_another_knock_window_or_a_cli_window(ps):
    me = Device("me")
    assert knock(ps, me)[1] == WAITING
    them = Device("them")
    ready = ready_window(ps, them)
    cli_doc = ps.opened("client")
    cli_key = code_key_of(cp.normalize_pair_code(cli_doc["code"]))
    assert claim(ps, me.claim_body(ready["window_id"], "worker", code_key=them.code_key)) == (
        404,
        NO_WINDOW,
    )
    assert claim(ps, me.claim_body(cli_doc["id"], "client", code_key=cli_key)) == (404, NO_WINDOW)
    assert window(ps, ready["window_id"])["state"] == "open"
    assert window(ps, cli_doc["id"])["state"] == "open"
    assert failures(ps, "worker") == 0 and failures(ps, "client") == 0


def malformed_knocks(dev: Device) -> list[dict]:
    good = dev.knock_body()
    out = []
    for key in good:
        out.append({k: v for k, v in good.items() if k != key})
    out.append({**good, "knock_id": dev.knock_id})
    out.append({**good, "extra": 1})
    out.append({**good, "knock_secret": dev.secret[:-1]})
    out.append({**good, "knock_secret": dev.secret.upper()})
    out.append({**good, "os": "windows"})
    out.append({**good, "role": "admin"})
    return out


def malformed_claims(dev: Device, wid: str) -> list[dict]:
    good = dev.claim_body(wid, "worker")
    out = [{k: v for k, v in good.items() if k != key} for key in good]
    out.append({**good, "knock_id": dev.knock_id})
    out.append({**good, "mismatch": True})
    out.append({**good, "knock_secret": "zz" * 32})
    out.append({**dev.mismatch_body(wid), "mismatch": False})
    return out


def test_lf90_bad_shapes_are_the_same_400_with_or_without_a_window(ps):
    dev = Device()
    before = [send(ps, "/pair/knock", b)[::2] for b in malformed_knocks(dev)]
    assert set(before) == {(400, BAD_KNOCK)}
    fake_wid = secrets.token_hex(8)
    before_claims = [send(ps, "/pair/knock/claim", b)[::2] for b in malformed_claims(dev, fake_wid)]
    assert set(before_claims) == {(400, BAD_KNOCK)}
    ps.clock.advance(10)  # 속도 상한의 다음 창 — 여기서 보는 것은 꼴 검사다
    ready = ready_window(ps, dev)
    after = [send(ps, "/pair/knock", b)[::2] for b in malformed_knocks(dev)]
    assert after == before
    claims = malformed_claims(dev, ready["window_id"])
    assert {send(ps, "/pair/knock/claim", b)[::2] for b in claims} == {(400, BAD_KNOCK)}
    assert failures(ps) == 0
    assert window(ps, ready["window_id"])["state"] == "open"


def test_lf91_a_body_over_one_kib_is_413_and_adds_no_row(ps):
    big = json.dumps({"v": 1, "pad": "x" * 1100}).encode()
    for path in ("/pair/knock", "/pair/knock/claim"):
        assert send(ps, path, raw=big)[0] == 413
    assert ps.req("GET", "/pair/nearby", token="admin")[1]["devices"] == []


def test_lf92_non_json_non_utf8_and_deep_bodies_are_400_not_500(ps):
    for path in ("/pair/knock", "/pair/knock/claim"):
        for raw in (b"{nope", b"\xff\xfe{}", b"[" * 1000):
            assert send(ps, path, raw=raw)[::2] == (400, BAD_KNOCK), (path, raw[:4])


def test_lf93_a_store_failure_after_a_right_proof_closes_the_window_as_pair_failed(ps, monkeypatch):
    dev = Device()
    ready = ready_window(ps, dev)

    def broken(*a: Any, **kw: Any) -> str:
        raise StoreError("disk full")

    monkeypatch.setattr(ps.store, "add_paired_token", broken)
    status, payload = claim(ps, dev.claim_body(ready["window_id"], "worker"))
    assert status == 503 and json.loads(payload)["code"] == "pair_failed", payload
    w = window(ps, ready["window_id"])
    assert (w["state"], w["reason"]) == ("closed", "pair_failed")
    assert paired_rows(ps) == 0


@pytest.mark.parametrize(
    "error", [StoreError("disk full"), sqlite3.OperationalError("disk I/O error")]
)
def test_lf93_b_a_store_failure_reading_the_name_is_pair_failed_too(ps, monkeypatch, error):
    """claim 이 이름을 보려고 토큰 행을 읽다가 저장소가 실패해도 쓰기 실패와 같은 503
    `pair_failed` 이고 창은 `pair_failed` 로 닫힌다(P5 GAP). 500 한 줄이 아니다."""
    dev = Device()
    ready = ready_window(ps, dev)

    def broken(*a: Any, **kw: Any) -> Any:
        raise error

    monkeypatch.setattr(ps.store, "token_row", broken)
    status, payload = claim(ps, dev.claim_body(ready["window_id"], "worker"))
    monkeypatch.undo()
    assert status == 503 and json.loads(payload)["code"] == "pair_failed", payload
    w = window(ps, ready["window_id"])
    assert (w["state"], w["reason"]) == ("closed", "pair_failed")
    assert paired_rows(ps) == 0
    assert any("the token could not be stored" in line for line in ps.logs), ps.logs


def test_lf94_knock_id_and_code_go_together(ps):
    dev = Device()
    assert knock(ps, dev)[1] == WAITING
    for body in ({"knock_id": dev.knock_id}, {"code": dev.code}):
        status, doc = ps.req("POST", "/pair", token="admin", json_body={"kind": "worker", **body})
        assert (status, doc["code"]) == (400, "bad_pair_admin_request"), doc
    assert windows(ps) == []


def test_lf95_a_badly_shaped_code_is_400_and_the_answer_does_not_echo_it(ps):
    dev = Device()
    assert knock(ps, dev)[1] == WAITING
    for code in ("ABCDEFGHJ", "ABCDEFGH0J", 1234567890):
        status, doc = open_knock(ps, dev, code=code)
        assert (status, doc["code"]) == (400, "bad_pair_admin_request"), doc
        assert str(code) not in json.dumps(doc)
    assert windows(ps) == []


def test_lf96_one_address_gets_40_answers_then_429_with_retry_after(ps):
    dev = Device()
    seen = []
    for _ in range(100):
        status, headers, payload = ps.req(
            "POST", "/pair/knock", json_body=dev.knock_body(), raw=True
        )
        seen.append(status)
        if status == 429:
            doc = json.loads(payload)
            assert doc["code"] == RATE_LIMITED
            assert doc["error"] == "too many knock requests — try again in a few seconds"
            assert headers.get("Retry-After") == "10"
            assert headers.get("Connection") == "close"
    assert seen == [200] * 40 + [429] * 60


class _CountingBody(io.BytesIO):
    """요청 본문 자리 — 서버가 몇 바이트를 읽었는지 `tell()` 로 본다."""


def test_lf96_b_a_refused_knock_reads_no_byte_of_a_large_declared_body(ps):
    """429 는 본문을 읽지 않는다(§4.2 ① · F46 · 결정 421). 1 MiB 를 선언하고 앞 조각만 보낸
    요청이 거절될 때 `_dispatch` 의 어느 단계도(거절 응답 · 답 뒤 정리) 본문을 먹지 않는다."""
    dev = Device()
    for _ in range(40):
        assert knock(ps, dev)[0] == 200
    for path in ("/pair/knock", "/pair/knock/claim"):
        raw = _CountingBody(b'{"v":1,"knock_secret":"' + b"0" * 64)
        h = server_mod.Handler.__new__(server_mod.Handler)
        msg = email.message.Message()
        msg["Content-Length"] = str(1024 * 1024)
        msg["Content-Type"] = "application/json"
        h.headers = msg
        h.command, h.path = "POST", path
        h.request_version, h.requestline = "HTTP/1.1", f"POST {path} HTTP/1.1"
        h.client_address = (ADDR, 40000)
        h.close_connection = False
        h.app = ps.app
        h.server = ps.httpd
        h.wfile = io.BytesIO()
        h.rfile = raw
        h._dispatch()
        head = h.wfile.getvalue().partition(b"\r\n\r\n")[0].decode("latin-1")
        assert head.startswith("HTTP/1.1 429 "), head
        assert "Retry-After: 10" in head and "Connection: close" in head
        assert h.close_connection is True
        assert raw.tell() == 0, (path, raw.tell())


def test_lf96_c_over_a_socket_the_429_comes_before_the_declared_body(ps, monkeypatch):
    """진짜 소켓: 1 MiB 를 선언하고 앞 조각만 보낸 채 기다린다. 서버는 나머지를 기다리지 않고
    429 를 보내고 연결을 닫는다. 서버 소켓의 읽기 시한을 120초로 늘려 두었으니, 본문을 기다리는
    서버라면 15초 안에 답이 오지 않는다(이 15초는 멈춤을 막는 울타리이고 잰 값이 아니다)."""
    monkeypatch.setattr(server_mod.Handler, "timeout", 120)
    dev = Device()
    for _ in range(40):
        status, _, _ = ps.req("POST", "/pair/knock", json_body=dev.knock_body(), raw=True)
        assert status == 200
    head = (
        b"POST /pair/knock HTTP/1.1\r\nHost: 127.0.0.1\r\n"
        b"Content-Type: application/json\r\nContent-Length: 1048576\r\n\r\n"
    )
    got = b""
    closed = False
    with socket.create_connection(("127.0.0.1", ps.port), timeout=15) as s:
        s.sendall(head + b'{"v":1,"knock_secret":"')
        try:
            while True:
                chunk = s.recv(4096)
                if not chunk:
                    closed = True
                    break
                got += chunk
        except ConnectionResetError:
            closed = True  # 안 읽은 조각을 둔 채 닫으면 RST 가 FIN 뒤에 올 수 있다
        except TimeoutError:
            pass
    status_line, _, rest = got.partition(b"\r\n")
    assert status_line == b"HTTP/1.1 429 Too Many Requests", got
    headers, _, payload = rest.partition(b"\r\n\r\n")
    assert b"Retry-After: 10" in headers and b"Connection: close" in headers
    assert json.loads(payload)["code"] == RATE_LIMITED
    assert closed


def test_lf97_fifty_addresses_share_the_total_of_400(ps):
    dev = Device()
    seen = []
    for i in range(50):
        for _ in range(10):
            status, headers, payload = send(
                ps, "/pair/knock", dev.knock_body(), addr=f"192.0.2.{i + 1}"
            )
            seen.append(status)
            if status == 429:
                assert json.loads(payload)["code"] == RATE_LIMITED
                assert headers["retry-after"] == "10"
    assert seen.count(200) == 400
    assert seen.count(429) == 100


def test_lf102_the_device_secret_is_in_no_answer_list_or_log(ps):
    dev = Device()
    ready = ready_window(ps, dev)
    status, payload = claim(ps, dev.claim_body(ready["window_id"], "worker"))
    assert status == 200, payload
    dev2 = Device("second")
    ready2 = ready_window(ps, dev2)
    assert claim(ps, dev2.mismatch_body(ready2["window_id"]))[0] == 200
    dev3 = Device("third")
    assert knock(ps, dev3)[1] == WAITING
    texts = [payload.decode(), json.dumps(opened_knock(ps, dev3))]
    texts.append(json.dumps(ps.req("GET", "/pair", token="admin")[1]))
    texts.append(json.dumps(ps.req("GET", "/pair/nearby", token="admin")[1]))
    texts.extend(ps.logs)
    blob = "\n".join(texts)
    for d in (dev, dev2, dev3):
        assert d.secret not in blob


def test_lf115_knock_and_claim_count_in_the_same_bucket(ps):
    dev = Device()
    wid = secrets.token_hex(8)
    first = [knock(ps, dev)[0] for _ in range(40)]
    assert first == [200] * 40
    assert claim(ps, dev.claim_body(wid, "worker"))[0] == 429
    ps.clock.advance(10)
    second = [claim(ps, dev.claim_body(wid, "worker"))[0] for _ in range(40)]
    assert second == [404] * 40
    assert knock(ps, dev)[0] == 429


def test_lf116_a_new_window_empties_the_table(ps):
    app = ps.app
    for i in range(360):
        assert app.knock_admit(f"10.1.{i // 250}.{i % 250}")
    for _ in range(40):
        assert app.knock_admit("192.0.2.77")
    assert not app.knock_admit("192.0.2.77")
    ps.clock.advance(10)
    assert app.knock_admit("192.0.2.77")
    assert app.knock_rate.tracked_addrs() == 1
    for w in range(20):
        ps.clock.advance(10)
        for i in range(400):
            app.knock_admit(f"10.{2 + w}.{i // 250}.{i % 250}")
            assert app.knock_rate.tracked_addrs() <= 400


def test_lf117_refused_requests_do_not_fill_the_total(ps):
    app = ps.app
    for n in range(5):
        for _ in range(40):
            assert app.knock_admit(f"192.0.2.{n + 1}")
    for _ in range(300):
        assert not app.knock_admit("192.0.2.1")
    assert [app.knock_admit("192.0.2.99") for _ in range(40)] == [True] * 40


def test_lf118_a_steady_flood_writes_one_summary_line_a_minute(ps):
    dev = Device()
    ps.clock.advance(0.05)
    tick_ms = 50
    while tick_ms < 125_000:
        send(ps, "/pair/knock", dev.knock_body(), addr="192.0.2.30")
        tick_ms += 100
        ps.clock.advance(0.1)
    lines = [line for line in ps.logs if "over the rate limit" in line]
    assert len(lines) == 3, lines
    for line in lines:
        assert "192.0.2.30" in line and "refused " in line
        assert dev.secret not in line
