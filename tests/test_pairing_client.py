"""M5t-c PR3: 짝지은 머신은 토큰을 보내기 전에 서버를 확인한다(docs/m5tc-workplan.md §4.2 · §4.3).

관문(F19 의 여섯 자리) · 요청 nonce(340) · 거절 검증(340 · 342) · 리디렉트 안 따름(309) · 믿지 못할
답 읽기(341) · hello 물러섬 · 다시 hello(J11 · J14) · 설정 키 `pair_secret`.

앞부분은 이 파일과 `test_pairing_worker_e2e.py` · `test_pair_state.py` 가 함께 쓰는
도우미다 — 요청을 기록하는 루프백 서버(`Recorder`)와 짝지은 코디네이터 흉내(`Coordinator`).
값(키 · `pair_id` · 토큰 · nonce)은 실행 중에 만든다 — 커밋하는 64자 hex 리터럴은 없다(§8,
gitleaks). `core/pairing.py` 의 계산으로 진짜 코디네이터와 같은 hello · 거절 MAC 을 만든다.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import secrets
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass, field
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

import remote_ci_monitor.client as rc
from remote_ci_monitor.config import ConfigError, load_client_config, load_worker_config
from remote_ci_monitor.core import pairing as cp

# ════════════════════════════════════════════════════════════════════════════
# 도우미
# ════════════════════════════════════════════════════════════════════════════


@dataclass
class Seen:
    method: str
    path: str
    headers: Any  # `http.client.HTTPMessage` — 이름의 대소문자를 가리지 않는다
    body: bytes


Answer = tuple[int, dict[str, str], bytes]
Route = Callable[["Recorder", Seen], "Answer | str"]


def jbody(status: int, doc: Any, headers: dict[str, str] | None = None) -> Answer:
    raw = json.dumps(doc).encode()
    return status, {"Content-Type": "application/json", **(headers or {})}, raw


@dataclass
class Recorder:
    """루프백 HTTP 서버. `routes[(method, path)]` 가 답을 정한다(없으면 404). 받은 요청은 `seen`.

    답이 문자열이면 특수 동작이다: `"hang"`(연결만 받고 답하지 않음), `"drip"`(200 머리 뒤 조금씩
    흘림), `"drip_headers"`(상태 줄 뒤 머리 줄을 하나씩 흘림 — 다 보내면 `dripped` 를 켠다),
    `"drop"`(답 없이 연결을 끊음 — 연결 실패)."""

    routes: dict[tuple[str, str], Route] = field(default_factory=dict)
    seen: list[Seen] = field(default_factory=list)
    released: threading.Event = field(default_factory=threading.Event)
    dripped: threading.Event = field(default_factory=threading.Event)

    def __post_init__(self) -> None:
        rec = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a: Any) -> None:  # 시험 출력을 더럽히지 않는다
                pass

            def _any(self) -> None:
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                path = self.path.split("?")[0]
                s = Seen(self.command, self.path, self.headers, body)
                rec.seen.append(s)
                fn = rec.routes.get((self.command, path))
                ans = fn(rec, s) if fn else jbody(404, {"error": "not found"})
                if ans == "drop":
                    self.close_connection = True
                    return
                if ans == "hang":
                    rec.released.wait(30)
                    return
                if ans == "drip":
                    self.send_response(200)
                    self.send_header("Content-Type", "application/json")
                    self.send_header("Content-Length", "100000")
                    self.end_headers()
                    for _ in range(60):
                        if rec.released.is_set():
                            return
                        try:
                            self.wfile.write(b" ")
                            self.wfile.flush()
                        except OSError:
                            return
                        time.sleep(0.2)
                    return
                if ans == "drip_headers":
                    # 머리 줄 하나하나는 소켓 시한 안에 오지만 끝나지 않는다(P6 G3)
                    try:
                        self.wfile.write(b"HTTP/1.1 200 OK\r\n")
                        self.wfile.flush()
                        for i in range(90):  # http.client 의 머리 상한(100) 밑
                            if rec.released.is_set():
                                return
                            self.wfile.write(f"X-Drip-{i}: x\r\n".encode())
                            self.wfile.flush()
                            time.sleep(0.02)
                        self.wfile.write(b"Content-Length: 0\r\n\r\n")
                        self.wfile.flush()
                    except OSError:
                        return
                    rec.dripped.set()
                    return
                status, headers, raw = ans  # type: ignore[misc]
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                try:
                    self.wfile.write(raw)
                except OSError:
                    pass

            do_GET = do_POST = do_PUT = do_DELETE = _any

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.thread = threading.Thread(target=self.httpd.serve_forever, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def paths(self) -> list[str]:
        return [f"{s.method} {s.path.split('?')[0]}" for s in self.seen]

    def with_authorization(self) -> list[Seen]:
        return [s for s in self.seen if any(k.lower() == "authorization" for k in s.headers)]

    def close(self) -> None:
        self.released.set()
        self.httpd.shutdown()
        self.httpd.server_close()


class Coordinator:
    """짝지은 코디네이터의 신원 — `pair.key` 와 그 머신의 `pair_id`. hello 와 거절 MAC 을 진짜처럼
    계산한다."""

    def __init__(self) -> None:
        self.key = os.urandom(32)
        self.pair_id = os.urandom(16).hex()
        self.k = cp.derive_pair_secret(self.key, self.pair_id)
        self.pair_secret = cp.format_pair_secret(self.pair_id, self.k)
        self.token = secrets.token_urlsafe(32)
        self.hellos = 0

    def hello_route(self, *, now: int | None = None) -> Route:
        def route(rec: Recorder, s: Seen) -> Answer:
            self.hellos += 1
            doc = json.loads(s.body)
            c = cp.make_challenge(self.key, doc["pair_id"], int(now or time.time()), os.urandom(8))
            k = cp.derive_pair_secret(self.key, doc["pair_id"])
            mac = cp.hello_mac(k, doc["pair_id"], doc["nonce"], doc["dialed"], c)
            return jbody(200, {"v": 1, "challenge": c, "mac": mac})

        return route

    def reject(
        self,
        s: Seen,
        status: int,
        doc: dict[str, Any],
        *,
        nonce: str | None = None,
        path: str | None = None,
        body: bytes | None = None,
        k: bytes | None = None,
    ) -> Answer:
        """이 요청(`s`)에 대한 MAC 이 맞는 거절. 인자로 한 칸씩 틀리게 만든다."""
        n = nonce if nonce is not None else s.headers.get("X-RCM-Pair-Nonce", "")
        mac = cp.pair_reject_mac(
            k or self.k,
            s.method,
            path if path is not None else s.path.split("?")[0],
            status,
            doc.get("code", "") or "",
            doc.get("reason", "") or "",
            n,
            cp.body_sha256(s.body if body is None else body),
        )
        return jbody(status, {**doc, "pair_reject_mac": mac})


def impostor_hello(rec: Recorder, s: Seen) -> Answer:
    """형식은 맞지만 엉터리 `mac` 의 hello(J2) — 위장 서버는 `pair.key` 가 없다."""
    c = f"{int(time.time())}.{os.urandom(8).hex()}.{os.urandom(32).hex()}"
    return jbody(200, {"v": 1, "challenge": c, "mac": os.urandom(32).hex()})


class FakeClock:
    """손으로 미는 단조 시계."""

    def __init__(self, t: float = 1000.0) -> None:
        self.t = t

    def __call__(self) -> float:
        return self.t

    def advance(self, s: float) -> None:
        self.t += s


@pytest.fixture
def rec():
    r = Recorder()
    yield r
    r.close()


@pytest.fixture
def other():
    r = Recorder()
    yield r
    r.close()


@pytest.fixture
def coord():
    return Coordinator()


def write_private(path: Path, text: str, mode: int = 0o600) -> Path:
    path.write_text(text)
    path.chmod(mode)
    return path


class Ticker:
    """관문의 다시 풀기 스레드가 부르는 기다림(J14) — 시험이 손으로 한 바퀴씩 민다. 스레드는
    `wait(30)` 에서 멈춰 있고, `tick()` 이 한 번 풀어 주면 다음 풀기를 하고 다시 여기로 온다.
    진짜 잠은 없다 — 안전망의 시한만 있다(오면 바로 깬다)."""

    def __init__(self) -> None:
        self.cond = threading.Condition()
        self.seconds: list[float] = []
        self.allowed = 0
        self.closed = False

    def __call__(self, seconds: float) -> bool:
        with self.cond:
            self.seconds.append(seconds)
            n = len(self.seconds)
            self.cond.notify_all()
            self.cond.wait_for(lambda: self.closed or self.allowed >= n, timeout=10)
            return self.closed

    def arrived(self, n: int) -> None:
        """스레드가 `n` 번째 기다림에 왔다 — 그 앞의 풀기가 다 끝났다."""
        with self.cond:
            assert self.cond.wait_for(lambda: len(self.seconds) >= n, timeout=10), self.seconds

    def tick(self) -> None:
        """한 바퀴: 기다림 하나를 풀고, 다음 풀기가 끝나 다시 기다릴 때까지."""
        with self.cond:
            n = len(self.seconds)
            self.allowed = n
            self.cond.notify_all()
        self.arrived(n + 1)

    def close(self) -> None:
        with self.cond:
            self.closed = True
            self.cond.notify_all()


class Names:
    """이름 해석 주입(J14). 지금 답할 주소 집합과, 누가(어느 스레드가) 물었는지를 남긴다."""

    def __init__(self, *addresses: str) -> None:
        self.answer = set(addresses)
        self.threads: list[str] = []

    def __call__(self, host: str) -> set[str]:
        self.threads.append(threading.current_thread().name)
        return set(self.answer)


def paired_client(rec: Recorder, coord: Coordinator, **kw: Any) -> rc.Client:
    gate = rc.PairGate(rec.url, coord.pair_secret, **kw)
    return rc.Client(rec.url, coord.token, pair=gate)


# ════════════════════════════════════════════════════════════════════════════
# PI17 · PI39 (k) 설정 키 `pair_secret`
# ════════════════════════════════════════════════════════════════════════════


def test_pi17_pair_secret_in_a_0644_file_is_refused(tmp_path, coord):
    text = f'server = "http://127.0.0.1:1"\npair_secret = "{coord.pair_secret}"\n'
    w = write_private(tmp_path / "worker.toml", text, 0o644)
    with pytest.raises(ConfigError, match="chmod 600"):
        load_worker_config(w, environ={})
    c = write_private(tmp_path / "client.toml", text, 0o644)
    with pytest.raises(ConfigError, match="chmod 600"):
        load_client_config(c, environ={})


def test_pi17_pair_secret_loads_from_a_0600_file(tmp_path, coord):
    text = f'server = "http://127.0.0.1:1"\npair_secret = "{coord.pair_secret}"\n'
    w = write_private(tmp_path / "worker.toml", text)
    assert load_worker_config(w, environ={}).pair_secret == coord.pair_secret
    c = write_private(tmp_path / "client.toml", text)
    assert load_client_config(c, environ={}).pair_secret == coord.pair_secret


@pytest.mark.parametrize("bad", ["short", "upper", "dots"])
def test_pi39_k_a_malformed_pair_secret_is_a_config_error(tmp_path, coord, bad):
    pid, khex = coord.pair_secret.split(":")
    value = {
        "short": f"{pid[:31]}:{khex}",
        "upper": f"{pid.upper()}:{khex}",
        "dots": f"../{pid[3:]}:{khex}",
    }[bad]
    for name, load in (("worker.toml", load_worker_config), ("client.toml", load_client_config)):
        f = write_private(
            tmp_path / name, f'server = "http://127.0.0.1:1"\npair_secret = "{value}"\n'
        )
        with pytest.raises(ConfigError, match="pair_secret is malformed") as ei:
            load(f, environ={})
        assert value not in str(ei.value)  # 값은 문장에 싣지 않는다
        assert khex not in str(ei.value)


# ════════════════════════════════════════════════════════════════════════════
# PI1 · PI2 관문: 위장 서버는 hello 만 받는다
# ════════════════════════════════════════════════════════════════════════════


def test_pi1_an_impostor_receives_only_the_hello_at_every_token_site(rec, coord, tmp_path):
    """F19 의 여섯 자리 — `_request` · `download_tree` · `download_bundle` · `download` · `events` ·
    `follow._headers` — 가 모두 관문을 지난다(변이 `pair-gate-skipped-in-download`)."""
    from remote_ci_monitor import follow

    rec.routes[("POST", "/pair/hello")] = impostor_hello
    client = paired_client(rec, coord)
    worker = rc.WorkerClient(rec.url, coord.token, pair_secret=coord.pair_secret)
    calls = [
        lambda: client.health(),
        lambda: client.get_json("/api/status"),
        lambda: client.download("/shelf/1/file", tmp_path / "f"),
        lambda: client.download_bundle(1, tmp_path / "b.tar"),
        lambda: next(iter(client.events())),
        lambda: worker.download_tree(1, tmp_path / "t.tgz"),
        lambda: worker.spec(),
        lambda: worker.whoami(),
    ]
    for call in calls:
        hellos = rec.paths().count("POST /pair/hello")
        with pytest.raises(rc.PairUnverified) as ei:
            call()
        assert ei.value.hello.verdict == "mismatch"
        assert rec.paths().count("POST /pair/hello") == hellos + 1
        client.pair.next_hello_at = None  # 물러섬을 건너뛰어 자리마다 hello 를 다시 본다
        worker.pair.next_hello_at = None
    follow.set_pair_gate(client.pair)
    try:
        with pytest.raises(follow.FollowError):
            follow._headers(coord.token, "application/json", rec.url + "/api/health")
    finally:
        follow.set_pair_gate(None)
    assert rec.with_authorization() == []
    assert set(rec.paths()) == {"POST /pair/hello"}


def test_pi1_a_gate_carries_no_token_to_a_server_it_did_not_verify(rec, other, coord):
    """P3 2라운드 HIGH 1 의 뿌리: 관문의 J1 은 그 관문의 서버 하나에 대한 것이다. 다른 서버로 가는
    요청(관문을 나눠 쓴 클라이언트 · 따라가기)은 hello 없이 거절되고 토큰을 싣지 않는다."""
    from remote_ci_monitor import follow

    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    other.routes[("GET", "/api/status")] = lambda r, s: jbody(200, {"ok": True})
    gate = rc.PairGate(rec.url, coord.pair_secret)
    assert gate.hello().verdict == "ok"
    elsewhere = rc.Client(other.url, coord.token, pair=gate)
    with pytest.raises(rc.ClientError):
        elsewhere.get_json("/api/status")
    follow.set_pair_gate(gate)
    try:
        with pytest.raises(follow.FollowError):
            follow._headers(coord.token, "application/json", other.url + "/api/health")
        assert "Authorization" in follow._headers(
            coord.token, "application/json", rec.url + "/api/health"
        )
    finally:
        follow.set_pair_gate(None)
    assert other.with_authorization() == []
    assert rec.paths() == ["POST /pair/hello"]  # 다른 서버 때문에 hello 를 다시 하지 않는다


def test_pi1_a_real_coordinator_passes_and_the_token_request_carries_a_nonce(rec, coord):
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    rec.routes[("GET", "/api/status")] = lambda r, s: jbody(200, {"ok": True})
    client = paired_client(rec, coord)
    assert client.get_json("/api/status") == {"ok": True}
    assert rec.paths() == ["POST /pair/hello", "GET /api/status"]
    hello, req = rec.seen
    assert "authorization" not in {k.lower() for k in hello.headers}
    assert "X-RCM-Pair-Nonce" not in hello.headers  # hello 에는 토큰이 없다
    assert req.headers["Authorization"] == f"Bearer {coord.token}"
    assert re.fullmatch(r"[0-9a-f]{64}", req.headers["X-RCM-Pair-Nonce"])


def test_pi45_every_token_request_carries_a_fresh_nonce(rec, coord):
    """변이 `reject-nonce-not-fresh` — 프로세스마다 nonce 하나를 모든 요청에 쓰면 빨갛다."""
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    rec.routes[("GET", "/api/status")] = lambda r, s: jbody(200, {})
    rec.routes[("GET", "/worker/spec")] = lambda r, s: jbody(200, {})
    client = paired_client(rec, coord)
    for _ in range(5):
        client.get_json("/api/status")
    worker = rc.WorkerClient(rec.url, coord.token, pair_secret=coord.pair_secret)
    for _ in range(5):
        worker.spec()
    nonces = [s.headers["X-RCM-Pair-Nonce"] for s in rec.seen if s.path != "/pair/hello"]
    assert len(nonces) == 10 and len(set(nonces)) == 10


def test_pi1_an_unpaired_client_sends_no_hello_and_no_nonce(rec, coord):
    rec.routes[("GET", "/api/status")] = lambda r, s: jbody(200, {})
    rc.Client(rec.url, coord.token).get_json("/api/status")
    assert rec.paths() == ["GET /api/status"]
    assert "X-RCM-Pair-Nonce" not in rec.seen[0].headers


# ════════════════════════════════════════════════════════════════════════════
# PI45 · PI52 거절 검증(340 · 342)
# ════════════════════════════════════════════════════════════════════════════


def reject_answer(coord: Coordinator, case: str, s: Seen) -> Answer:
    if case == "verified":
        return coord.reject(s, 401, {"error": "a valid worker token is required"})
    if case == "no_mac":
        return jbody(401, {"error": "a valid worker token is required"})
    if case == "wrong_mac":
        return jbody(401, {"error": "x", "pair_reject_mac": os.urandom(32).hex()})
    if case == "replayed":
        return coord.reject(s, 401, {"error": "x"}, nonce=secrets.token_hex(32))
    if case == "other_k":
        return coord.reject(s, 401, {"error": "x"}, k=Coordinator().k)
    if case == "other_path":
        return coord.reject(s, 401, {"error": "x"}, path="/api/other")
    if case == "other_body":
        return coord.reject(s, 401, {"error": "x"}, body=b'{"pool": "other"}')
    assert case == "other_status"
    nonce = s.headers["X-RCM-Pair-Nonce"]
    mac = cp.pair_reject_mac(coord.k, s.method, s.path, 403, "", "", nonce, cp.body_sha256(s.body))
    return jbody(401, {"error": "x", "pair_reject_mac": mac})


@pytest.mark.parametrize(
    "case",
    [
        "verified",
        "no_mac",
        "wrong_mac",
        "replayed",
        "other_k",
        "other_path",
        "other_body",
        "other_status",
    ],
)
def test_pi45_a_reject_is_verified_only_with_this_requests_mac(rec, coord, case):
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: reject_answer(coord, case, s)
    worker = rc.WorkerClient(rec.url, coord.token, pair_secret=coord.pair_secret)
    with pytest.raises(rc.ClientError) as ei:
        worker.heartbeat([1])
    assert ei.value.status == 401
    assert ei.value.reject_verified is (case == "verified")


@pytest.mark.parametrize("changed", [False, True])
def test_pi52_the_mac_binds_the_bytes_the_worker_streamed(rec, coord, tmp_path, changed):
    """흘려 올리는 파일 본문도 보낸 바이트로 해시한다. 서버가 받은 본문이 다르면(경로 위 변조)
    검증되지 않는다."""
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()

    def upload(r: Recorder, s: Seen) -> Answer:
        got = s.body + (b"x" if changed else b"")
        return coord.reject(s, 409, {"error": "x", "code": "session_fenced"}, body=got)

    rec.routes[("PUT", "/worker/jobs/7/artifacts")] = upload
    worker = rc.WorkerClient(rec.url, coord.token, pair_secret=coord.pair_secret)
    p = tmp_path / "bundle.tar"
    p.write_bytes(os.urandom(200_000))
    with pytest.raises(rc.ClientError) as ei:
        worker.upload_bundle(7, p)
    assert ei.value.status == 409
    assert ei.value.reject_verified is (not changed)
    got = hashlib.sha256(rec.seen[-1].body).hexdigest()
    assert got == hashlib.sha256(p.read_bytes()).hexdigest()


def test_pi45_an_unpaired_client_does_not_judge_rejects(rec, coord):
    rec.routes[("GET", "/api/status")] = lambda r, s: jbody(401, {"error": "nope"})
    with pytest.raises(rc.ClientError) as ei:
        rc.Client(rec.url, coord.token).get_json("/api/status")
    assert ei.value.reject_verified is None


# ════════════════════════════════════════════════════════════════════════════
# PI37 리디렉트(309)
# ════════════════════════════════════════════════════════════════════════════


def test_pi37_paired_requests_do_not_follow_a_redirect(rec, other, coord, tmp_path):
    """변이 `paired-follows-redirect`."""
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()

    def to(r: Recorder, s: Seen) -> Answer:
        return 307, {"Location": other.url + s.path}, b""

    for path in ("/api/status", "/jobs/1/artifacts/archive", "/events", "/worker/jobs/1/tree"):
        rec.routes[("GET", path)] = to
    other.routes[("GET", "/api/status")] = lambda r, s: jbody(200, {})
    client = paired_client(rec, coord)
    worker = rc.WorkerClient(rec.url, coord.token, pair_secret=coord.pair_secret)
    for call in (
        lambda: client.get_json("/api/status"),
        lambda: client.download_bundle(1, tmp_path / "b"),
        lambda: next(iter(client.events())),
        lambda: worker.download_tree(1, tmp_path / "t"),
    ):
        with pytest.raises(rc.ClientError) as ei:
            call()
        assert 300 <= ei.value.status < 400
    assert other.seen == []


def test_pi37_a_hello_redirect_is_other(rec, other, coord):
    rec.routes[("POST", "/pair/hello")] = lambda r, s: (307, {"Location": other.url + "/x"}, b"")
    h = rc.pair_hello(rec.url, coord.pair_id, coord.k)
    assert (h.verdict, h.status) == ("other", 307)
    assert other.seen == []


def test_pi37_an_old_token_client_still_follows_redirects_as_today(rec, other, coord):
    rec.routes[("GET", "/api/status")] = lambda r, s: (307, {"Location": other.url + s.path}, b"")
    other.routes[("GET", "/api/status")] = lambda r, s: jbody(200, {"there": True})
    assert rc.Client(rec.url, coord.token).get_json("/api/status") == {"there": True}
    assert len(other.with_authorization()) == 1  # 오늘 동작 그대로(결과를 기록해 고정)


# ════════════════════════════════════════════════════════════════════════════
# PI48 믿지 못할 답(341) · J2~J5 분류
# ════════════════════════════════════════════════════════════════════════════


class CountingRead:
    """`read_bounded_json` 이 읽은 바이트 수를 센다."""

    def __init__(self, data: bytes) -> None:
        self.data = data
        self.got = 0

    def read1(self, n: int) -> bytes:
        out = self.data[self.got : self.got + n]
        self.got += len(out)
        return out

    read = read1


def test_pi48_a_bounded_read_stops_at_one_byte_past_the_cap():
    r = CountingRead(b" " * (1 << 20))
    with pytest.raises(rc.BoundedRead) as ei:
        rc.read_bounded_json(r, rc.PAIR_RESPONSE_MAX_BYTES, float("inf"))
    assert ei.value.why == "too_big"
    assert r.got <= rc.PAIR_RESPONSE_MAX_BYTES + 1


@pytest.mark.parametrize("raw", [b"[" * 4000, b"\xff\xfe{}", b"not json"])
def test_pi48_a_broken_body_is_a_shape_error_not_an_exception(raw):
    """변이 `hello-recursion-not-caught`."""
    with pytest.raises(rc.BoundedRead) as ei:
        rc.read_bounded_json(CountingRead(raw), rc.PAIR_RESPONSE_MAX_BYTES, float("inf"))
    assert ei.value.why == "shape"


def test_pi48_a_body_too_deep_for_any_python_is_a_shape_error():
    """3.12 의 C 재귀 한도는 만 단계쯤이라 상한(4 KiB) 안의 본문은 깊이 초과에 닿지 않는다. 상한을
    늘려 어느 판에서나 `RecursionError` 가 나는 깊이를 준다."""
    raw = b"[" * 200_000
    with pytest.raises(RecursionError):  # 이 판에서도 깊이 초과다
        json.loads(raw)
    with pytest.raises(rc.BoundedRead) as ei:
        rc.read_bounded_json(CountingRead(raw), len(raw), float("inf"))
    assert ei.value.why == "shape"


HELLO_TABLE = [
    ("big_200", lambda r, s: jbody(200, {"pad": "x" * (1 << 20)}), "other"),
    ("deep_200", lambda r, s: (200, {"Content-Type": "application/json"}, b"[" * 5000), "other"),
    ("utf8_200", lambda r, s: (200, {"Content-Type": "application/json"}, b"\xff\xfe"), "other"),
    ("v2", lambda r, s: jbody(200, {"v": 2, "challenge": "x", "mac": "y"}), "other"),
    ("404", lambda r, s: jbody(404, {"error": "no"}), "other"),
    ("405", lambda r, s: jbody(405, {"error": "no"}), "other"),
    ("503", lambda r, s: jbody(503, {"error": "busy"}), "unavailable"),
    ("429", lambda r, s: jbody(429, {"error": "slow down"}), "unavailable"),
    ("500", lambda r, s: jbody(500, {"error": "boom"}), "unavailable"),
    (
        "421",
        lambda r, s: jbody(421, {"error": "x", "code": "host_not_this_server"}),
        "refused_address",
    ),
    ("impostor", impostor_hello, "mismatch"),
    ("drop", lambda r, s: "drop", "unavailable"),
]


@pytest.mark.parametrize("name, answer, verdict", HELLO_TABLE, ids=[t[0] for t in HELLO_TABLE])
def test_pi36_hello_answers_are_classified_by_the_table(rec, coord, name, answer, verdict):
    rec.routes[("POST", "/pair/hello")] = answer
    assert rc.pair_hello(rec.url, coord.pair_id, coord.k).verdict == verdict


def test_pi36_a_true_coordinator_hello_is_ok_with_its_challenge(rec, coord):
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    h = rc.pair_hello(rec.url, coord.pair_id, coord.k)
    assert h.verdict == "ok" and cp.CHALLENGE_RE.fullmatch(h.challenge or "")
    assert h.dialed == cp.canonical_dialed(rec.url)


@pytest.mark.parametrize("mode", ["drip", "hang"])
def test_pi48_d_e_a_drip_or_a_silent_server_is_no_answer_within_the_deadline(rec, coord, mode):
    """변이 `hello-body-unbounded` — 시한 상수는 줄여 주입한다."""
    rec.routes[("POST", "/pair/hello")] = lambda r, s: mode
    t0 = time.monotonic()
    h = rc.pair_hello(rec.url, coord.pair_id, coord.k, deadline_seconds=0.6)
    assert h.verdict == "unavailable"
    assert time.monotonic() - t0 < 3.0


class TickingClock:
    """부를 때마다 `step` 초씩 가는 단조 시계 — 소켓 읽기 하나가 시계를 한 번 본다."""

    def __init__(self, step: float = 1.0, t: float = 1000.0) -> None:
        self.t, self.step = t, step

    def __call__(self) -> float:
        self.t += self.step
        return self.t


def test_g3_a_server_dripping_header_lines_cannot_hold_the_hello_past_its_deadline(rec, coord):
    """P6 G3 · §4.3 「믿지 못할 답 읽기」: hello 의 전체 기한(10초)은 응답 머리 단계에도 걸린다.
    머리 줄을 하나씩, 소켓 시한보다 짧은 간격으로 흘리는 서버도 hello 를 기한 넘어 붙잡지 못한다
    — 판정은 `unavailable`(J4)이고 서버가 머리를 다 보내기 전에 끝난다. 기한은 주입한 시계로
    잰다(소켓 읽기마다 1초) — 시험은 진짜 10초를 기다리지 않는다. 옛 길은 urllib 의 소켓 조작별
    시한만 걸려 머리 90줄(진짜 2초 남짓)을 다 읽었다."""
    rec.routes[("POST", "/pair/hello")] = lambda r, s: "drip_headers"
    h = rc.pair_hello(rec.url, coord.pair_id, coord.k, clock=TickingClock())
    assert not rec.dripped.is_set()  # 머리를 다 받기 전에 끝났다
    assert (h.verdict, h.status) == ("unavailable", 0)


@pytest.mark.parametrize("raw", [b"[" * 5000, b"x" * (1 << 20)])
def test_pi48_f_g_a_hostile_error_body_is_an_http_error_line(rec, coord, raw):
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    rec.routes[("POST", "/worker/claim")] = lambda r, s: (409, {}, raw)
    worker = rc.WorkerClient(rec.url, coord.token, pair_secret=coord.pair_secret)
    with pytest.raises(rc.ClientError) as ei:
        worker.claim(1)
    assert ei.value.status == 409
    assert ei.value.message == "HTTP 409"


def test_f62_an_unpaired_client_also_survives_a_deep_error_body(rec, coord):
    rec.routes[("GET", "/api/status")] = lambda r, s: (409, {}, b"[" * 5000)
    with pytest.raises(rc.ClientError) as ei:
        rc.Client(rec.url, coord.token).get_json("/api/status")
    assert ei.value.message == "HTTP 409"


# ════════════════════════════════════════════════════════════════════════════
# hello 물러섬 · 다시 hello(J14) · 연결 실패 뒤(J11)
# ════════════════════════════════════════════════════════════════════════════


def test_pi36_hello_backoff_is_5_10_20_40_60_and_j1_resets_it(rec, coord):
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    clock = FakeClock()
    gate = rc.PairGate(rec.url, coord.pair_secret, clock=clock)
    sent_at: list[float] = []
    for _ in range(200):
        n = len(rec.seen)
        with pytest.raises(rc.PairUnverified):
            gate.ensure()
        if len(rec.seen) > n:
            sent_at.append(clock.t)
        clock.advance(1)
    gaps = [b - a for a, b in zip(sent_at, sent_at[1:], strict=False)]
    assert gaps[:6] == [5, 10, 20, 40, 60, 60]
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    clock.advance(60)
    gate.ensure()
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    gate.invalidate()
    before = len(rec.seen)
    with pytest.raises(rc.PairUnverified):
        gate.ensure()
    clock.advance(5)
    with pytest.raises(rc.PairUnverified):
        gate.ensure()
    assert len(rec.seen) - before == 2  # J1 이 물러섬을 5초로 되돌렸다


def test_pi49_a_after_600_seconds_the_next_token_request_starts_with_a_hello(rec, coord):
    """변이 `rehello-timer-ignored`."""
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    rec.routes[("GET", "/api/status")] = lambda r, s: jbody(200, {})
    clock = FakeClock()
    client = paired_client(rec, coord, clock=clock)
    for _ in range(10):
        client.get_json("/api/status")
        clock.advance(59)
    assert rec.paths().count("POST /pair/hello") == 1
    clock.advance(600)
    client.get_json("/api/status")
    assert rec.paths()[-2:] == ["POST /pair/hello", "GET /api/status"]


def test_pi49_b_a_name_whose_addresses_change_is_checked_again(rec, coord):
    """J14 를 실제 길로 — 시험은 `recheck_addresses()` 를 손으로 부르지 않는다. 첫 J1 이 관문의
    다시 풀기 데몬 스레드를 띄우고, 그 스레드가 30초마다(주입한 기다림) 이름을 다시 푼다. 바뀐 것을
    본 뒤 첫 토큰 요청 앞에 hello 가 있다. 이름 풀이는 토큰 요청의 스레드에서 하지 않는다."""
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    rec.routes[("GET", "/api/status")] = lambda r, s: jbody(200, {})
    url = rec.url.replace("127.0.0.1", "localhost")
    names, ticker = Names("127.0.0.1"), Ticker()
    gate = rc.PairGate(url, coord.pair_secret, resolve=names, recheck_wait=ticker)
    client = rc.Client(url, coord.token, pair=gate)
    try:
        client.get_json("/api/status")  # J1 — 스레드가 뜨고 그때의 집합을 잰다
        ticker.arrived(1)
        client.get_json("/api/status")
        ticker.tick()  # 30초 — 같은 집합
        client.get_json("/api/status")
        assert rec.paths().count("POST /pair/hello") == 1
        names.answer = {"192.0.2.9"}
        ticker.tick()  # 30초 — 바뀌었다
        client.get_json("/api/status")
        assert rec.paths()[-2:] == ["POST /pair/hello", "GET /api/status"]
        assert set(ticker.seconds) == {rc.PAIR_RESOLVE_RECHECK_SECONDS}
        assert set(names.threads) == {"rcm-pair-recheck"}  # 토큰 요청은 풀이를 기다리지 않는다
    finally:
        ticker.close()
        gate.stop()


def test_pi49_b_an_ip_url_has_no_name_to_resolve(rec, coord):
    called: list[str] = []
    gate = rc.PairGate(rec.url, coord.pair_secret, resolve=lambda h: called.append(h) or set())
    gate.recheck_addresses()
    assert called == []
    # 실제 길에서도 — J1 뒤에 다시 풀기 스레드가 뜨지 않는다
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    rec.routes[("GET", "/api/status")] = lambda r, s: jbody(200, {})
    rc.Client(rec.url, coord.token, pair=gate).get_json("/api/status")
    assert gate.verified() and not gate.rechecking()
    assert called == []


def test_pi4_b_a_connection_failure_after_j1_sends_a_hello_first(rec, coord):
    """J11 — 끊겼다 돌아온 뒤 첫 요청은 hello 다. 그 사이 주소를 차지한 장치는 토큰을 못 받는다.
    hello 를 「mDNS 로 찾았을 때만」 거는 구현은 여기서 빨갛다."""
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    rec.routes[("GET", "/api/status")] = lambda r, s: jbody(200, {})
    client = paired_client(rec, coord)
    client.get_json("/api/status")
    rec.routes[("GET", "/api/status")] = lambda r, s: "drop"
    with pytest.raises(rc.ClientError) as ei:
        client.get_json("/api/status")
    assert ei.value.status == 0 and not isinstance(ei.value, rc.PairUnverified)
    # 같은 주소를 위장 장치가 차지했다
    mark = len(rec.seen)
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    rec.routes[("GET", "/api/status")] = lambda r, s: jbody(200, {"impostor": True})
    with pytest.raises(rc.PairUnverified):
        client.get_json("/api/status")
    taken = rec.seen[mark:]
    assert [s.path for s in taken] == ["/pair/hello"]
    assert not any("Authorization" in s.headers for s in taken)
