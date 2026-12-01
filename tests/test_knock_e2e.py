"""M5w PR5 e2e — 진짜 서버와 진짜 기기 코드가 함께 돈다(docs/m5w-workplan.md §4.2 ~ §4.5 · §7 의
PR5 행 LF3 · LF8 · LF9 · LF23 · LF25 · LF32 · LF61 · LF119).

서버는 in-process HTTP(`test_pairing_server.PairServer`, 주입 시계)다. 기기는 `rcm setup --knock`
의 본체(`setup.run`)를 그대로 돌린다(`test_setup_knock.Fake` 의 가짜 바깥 세계). 관리자는 웹 화면이
부르는 admin 라우트(`/pair/nearby` · `/pair/nearby/search` · `/pair` · `/pair/cancel`)를 같은 서버에
HTTP 로 부르고, 받은 응답 바이트를 모두 남긴다.

시간은 하나의 손 시계로 간다. 기기의 잠이 서버 시계(속도 상한 · 창 만료가 읽는 시계)도 같은 만큼
밀고, 잠이 끝날 때 관리자 일을 한다(`Linked`). 실제로 기다리지 않는다. mDNS 는 가짜 소켓뿐이다.
기기가 알린 진짜 패킷을 서버의 진짜 검색 함수(`search_knocks`)가 가짜 소켓으로 받는다. 진짜 망에
`_rcm-knock._tcp` 를 알리거나 묻지 않는다(이 맥에는 운영 서버가 돈다). 기기 비밀 · 코드 · 토큰은
실행 중에 만든다(§8 — 커밋하는 64자 hex 리터럴은 없다).
"""

from __future__ import annotations

import json
import re
import socket
import threading
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import knock_client as kc
from remote_ci_monitor import server as server_mod
from remote_ci_monitor.core.mdns import MDNS_PORT
from remote_ci_monitor.nearby import KNOCK_RATE_PER_ADDR
from test_knock_server import Device as WireDevice
from test_knock_server import paired_rows, token_rows
from test_nearby_server import use_packets
from test_pairing_server import PairServer
from test_setup_knock import (  # noqa: F401 — `home` 는 격리 픽스처(autouse)
    Announcer,
    Clock,
    Fake,
    client,
    code_forms,
    found_at,
    go,
    home,
    worker,
)

SHORT_RE = re.compile(r"next to .+ · ([0-9a-f]{6})$", re.M)


# ── 한 손 시계 ───────────────────────────────────────────────────────────────


class Linked(Clock):
    """기기의 손 시계. 잠 한 번이 서버 시계도 같은 초만큼 민다. 잠이 끝난 때 등록한 관리자 일을
    차례로 부른다. 일은 끝났으면 True 를 돌려 목록에서 빠진다. 일에서 난 예외는 `errors` 에 남는다
    — 기기의 경계(`setup.run`)가 삼키지 않게 잠 밖으로 내지 않는다."""

    def __init__(self, servers: list[PairServer], **kw: Any) -> None:
        super().__init__(**kw)
        self.servers = list(servers)
        self.jobs: list[Callable[[float], bool]] = []
        self.errors: list[BaseException] = []

    def sleep(self, seconds: float) -> None:
        for s in self.servers:
            s.clock.advance(seconds)
        super().sleep(seconds)
        left = []
        for job in self.jobs:
            try:
                done = job(self.t)
            except Exception as e:  # noqa: BLE001 — 시험이 끝에 다시 낸다
                self.errors.append(e)
                done = True
            if not done:
                left.append(job)
        self.jobs = left


# ── 관리자(웹 화면이 부르는 admin 라우트) ────────────────────────────────────


class Web:
    """관리자 쪽 — 웹 화면과 같은 admin 라우트를 부르고 받은 응답 본문 바이트를 모두 남긴다."""

    def __init__(self, ps: PairServer) -> None:
        self.ps = ps
        self.seen: list[bytes] = []

    def call(self, method: str, path: str, body: Any = None) -> tuple[int, Any]:
        status, _, payload = self.ps.req(method, path, token="admin", json_body=body, raw=True)
        self.seen.append(payload)
        return status, json.loads(payload) if payload else None

    def devices(self) -> list[dict[str, Any]]:
        status, doc = self.call("GET", "/pair/nearby")
        assert status == 200, (status, doc)
        return doc["devices"]

    def row(self, short: str) -> dict[str, Any] | None:
        return next((d for d in self.devices() if d["short"] == short), None)

    def open(self, knock_id: str, code: str, kind: str = "worker", **body: Any) -> dict:
        status, doc = self.call(
            "POST", "/pair", {"kind": kind, "knock_id": knock_id, "code": code, **body}
        )
        assert status == 201, (status, doc)
        return doc

    def cancel(self, kind: str, window_id: str) -> None:
        status, doc = self.call("POST", "/pair/cancel", {"kind": kind, "id": window_id})
        assert status == 200, (status, doc)

    def windows(self) -> list[dict[str, Any]]:
        status, doc = self.call("GET", "/pair")
        assert status == 200, (status, doc)
        return doc["windows"]

    def window(self, window_id: str) -> dict[str, Any]:
        return next(w for w in self.windows() if w["id"] == window_id)


def shown(fake: Fake) -> tuple[str, str]:
    """기기 화면(stdout)의 표지와 코드 — 관리자가 웹에서 고르는 줄과 치는 값."""
    m = SHORT_RE.search(fake.out.getvalue())
    code = fake.code()
    assert m and code, fake.text
    return m.group(1), code


def connect_when_listed(
    web: Web, fake: Fake, kind: str = "worker", opened: list[dict] | None = None, **body: Any
) -> Callable[[float], bool]:
    """관리자가 목록에서 기기 화면의 표지를 찾으면 그 줄에 창을 연다(한 번)."""

    def job(t: float) -> bool:
        short, code = shown(fake)
        row = web.row(short)
        if row is None:
            return False
        doc = web.open(row["id"], code, kind, **body)
        if opened is not None:
            opened.append(doc)
        return True

    return job


# ── 기기의 HTTP 기록(`Waiter.post` 를 감싼다) ─────────────────────────────────


class Posts:
    """기기가 보낸 익명 POST 와 받은 답. `before` · `after` 로 요청 앞뒤에 일을 끼운다."""

    def __init__(self, clock: Clock) -> None:
        self.clock = clock
        self.log: list[dict[str, Any]] = []
        self.before: Callable[[str, str, dict[str, Any]], None] | None = None
        self.after: Callable[[str, str, dict[str, Any], kc.Reply], None] | None = None

    def install(self, monkeypatch: pytest.MonkeyPatch) -> None:
        real_init = kc.Waiter.__init__
        posts = self

        def init(waiter: kc.Waiter, *a: Any, **kw: Any) -> None:
            real_init(waiter, *a, **kw)
            real = waiter.post

            def post(url: str, path: str, body: dict[str, Any], *rest: Any) -> kc.Reply:
                if posts.before is not None:
                    posts.before(url, path, body)
                reply = real(url, path, body, *rest)
                posts.log.append(
                    {
                        "t": posts.clock(),
                        "url": url,
                        "path": path,
                        "kind": "proof" if "proof" in body else "other",
                        "status": reply.status,
                        "retry_after": reply.retry_after,
                        "doc": reply.doc,
                    }
                )
                if posts.after is not None:
                    posts.after(url, path, body, reply)
                return reply

            waiter.post = post

        monkeypatch.setattr(kc.Waiter, "__init__", init)

    def knocks(self, url: str | None = None) -> list[dict[str, Any]]:
        return [p for p in self.log if p["path"] == "/pair/knock" and url in (None, p["url"])]

    def claims(self) -> list[dict[str, Any]]:
        return [p for p in self.log if p["path"] == "/pair/knock/claim" and p["kind"] == "proof"]


# ── 녹음 중계(기기 ↔ 서버의 바이트 전부) ──────────────────────────────────────


class Tap:
    """기기와 서버 사이의 TCP 중계. 연결마다 기기 → 서버(`up`) · 서버 → 기기(`down`) 바이트를 그대로
    남긴다. 기기는 이 주소만 안다(LAN 모드면 `discover` 가 이 주소를 준다)."""

    def __init__(self) -> None:
        self.lsock = socket.create_server(("127.0.0.1", 0))
        self.lsock.settimeout(0.1)
        self.port = self.lsock.getsockname()[1]
        self.upstream: int | None = None
        self.conns: list[dict[str, bytearray]] = []
        self._stop = threading.Event()
        self._threads: list[threading.Thread] = []
        self.thread = threading.Thread(target=self._serve, daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def _serve(self) -> None:
        while not self._stop.is_set():
            try:
                c, _ = self.lsock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            rec = {"up": bytearray(), "down": bytearray()}
            self.conns.append(rec)
            t = threading.Thread(target=self._relay, args=(c, rec), daemon=True)
            self._threads.append(t)
            t.start()

    def _relay(self, c: socket.socket, rec: dict[str, bytearray]) -> None:
        assert self.upstream is not None
        try:
            u = socket.create_connection(("127.0.0.1", self.upstream), timeout=15)
        except OSError:
            c.close()
            return
        c.settimeout(15)
        back = threading.Thread(target=self._pump, args=(u, c, rec["down"]), daemon=True)
        back.start()
        self._pump(c, u, rec["up"])
        back.join(15)
        for s in (c, u):
            try:
                s.close()
            except OSError:
                pass

    @staticmethod
    def _pump(src: socket.socket, dst: socket.socket, buf: bytearray) -> None:
        try:
            while True:
                data = src.recv(65536)
                if not data:
                    break
                buf += data
                dst.sendall(data)
        except OSError:
            pass
        finally:
            try:
                dst.shutdown(socket.SHUT_WR)
            except OSError:
                pass

    def by_request(self, line: bytes) -> list[dict[str, bytearray]]:
        return [r for r in self.conns if bytes(r["up"]).startswith(line)]

    def close(self) -> None:
        self._stop.set()
        self.lsock.close()
        self.thread.join(5)
        for t in self._threads:
            t.join(15)


# ── 서버 · 기기 준비 ─────────────────────────────────────────────────────────


@pytest.fixture
def made(tmp_path):
    """이 시험이 띄운 서버 · 중계 — 끝나면 모두 닫는다."""
    things: list[Any] = []
    yield things
    for t in reversed(things):
        t.close()


def server(made: list[Any], path: Path, **kw: Any) -> PairServer:
    ps = PairServer(path, **kw)
    made.append(ps)
    return ps


def restart(ps: PairServer) -> None:
    """같은 data_dir · 같은 포트로 서버를 다시 띄운다(새 App — 창은 메모리에만 있었다, 결정 291)."""
    port = ps.port
    ps.httpd.shutdown()
    ps.httpd.server_close()
    ps.app.shutdown()
    ps.app = server_mod.App(ps.cfg, ps.store, now_fn=ps.clock, mono_fn=ps.clock.mono)
    ps.app.log = ps.logs.append  # type: ignore[method-assign]
    ps.httpd = server_mod.make_server(ps.app, bind="127.0.0.1", port=port)
    ps.thread = threading.Thread(
        target=ps.httpd.serve_forever, kwargs={"poll_interval": 0.1}, daemon=True
    )
    ps.thread.start()


def config_of(cfg: Path, name: str = "worker.toml") -> dict[str, Any]:
    return tomllib.loads((cfg / name).read_text(encoding="utf-8"))


@pytest.fixture
def cfg(tmp_path) -> Path:
    return tmp_path / "xdg-config" / "rcm"


def raise_job_errors(clock: Linked) -> None:
    if clock.errors:
        raise clock.errors[0]


# ── 웹에서 시작한 연결 한 번(LF3 · LF8 · LF32) ────────────────────────────────


class Flow:
    """LAN 모드 기기 하나와 서버 하나. 기기는 처음 30초 동안 코디네이터를 찾지 못한다. 그동안
    관리자가 「검색」으로 기기의 mDNS 알림을 찾아(진짜 패킷 · 진짜 검색 함수) 창을 열고, 취소하고,
    다시 연다. 그다음 기기가 중계를 거쳐 서버에 신청하고 claim 한다."""

    def __init__(self, made: list[Any], tmp_path: Path, monkeypatch: pytest.MonkeyPatch):
        self.tap = Tap()
        made.append(self.tap)
        self.ps = server(made, tmp_path / "srv", public_url=self.tap.url)
        self.tap.upstream = self.ps.port
        self.web = Web(self.ps)
        self.clock = Linked([self.ps])
        self.announcer = Announcer()
        self.fake = Fake(self.clock, announcer=self.announcer)
        self.posts = Posts(self.clock)
        self.posts.install(monkeypatch)
        self.searched: dict[str, Any] = {}
        self.opened: list[dict] = []
        self.cancelled: list[str] = []
        self.fake.world.discover = lambda: found_at(self.tap.url) if self.searched else []
        self.clock.jobs.append(self._admin)

    def _admin(self, t: float) -> bool:
        short, code = shown(self.fake)
        packets = [(p, ("127.0.0.1", MDNS_PORT)) for p in self.announcer.packets()]
        use_packets(self.ps, packets)
        status, doc = self.web.call("POST", "/pair/nearby/search", {})
        assert status == 202, (status, doc)
        assert self.ps.app.nearby_search.wait(30)
        row = self.web.row(short)
        assert row is not None, self.web.devices()
        self.searched.update(row)
        first = self.web.open(row["id"], code)
        self.web.cancel("worker", first["id"])
        self.cancelled.append(first["id"])
        self.opened.append(self.web.open(row["id"], code))
        return True

    def run(self, cfg: Path) -> int:
        self.tokens_before = token_rows(self.ps)
        code = go(self.fake, *worker())
        raise_job_errors(self.clock)
        self.after = {"windows": self.web.windows(), "devices": self.web.devices()}
        self.config = config_of(cfg)
        return code


def test_lf3_the_token_and_pair_secret_reach_only_the_device_s_claim_answer(
    made, tmp_path, monkeypatch, cfg
):
    """LF3: 웹에서 시작한 연결 한 번(검색 · 창 열기 · 취소 · 다시 열기 · 목록 · claim). 관리자가
    받은 응답 본문 어디에도, 서버 로그에도 발급 토큰과 `pair_secret` 이 없다. 기기 ↔ 서버 녹음에서
    토큰과 `pair_secret` 은 기기의 claim 연결의 답에만 있다."""
    flow = Flow(made, tmp_path, monkeypatch)
    assert flow.run(cfg) == 0, flow.fake.text
    assert flow.searched["via"] == ["mdns"]  # 검색이 기기의 알림을 찾았다(신청 전)
    token, pair_secret = flow.config["token"], flow.config["pair_secret"]
    pair_key = pair_secret.split(":", 1)[1]
    assert token_rows(flow.ps) == flow.tokens_before + 1
    used = [w for w in flow.after["windows"] if w["state"] == "used"]
    assert [w["id"] for w in used] == [flow.opened[0]["id"]]
    gone = next(w for w in flow.after["windows"] if w["id"] == flow.cancelled[0])
    assert (gone["state"], gone["reason"]) == ("closed", "cancelled")
    assert flow.after["devices"] == []  # 연결된 기기는 목록에서 빠진다
    assert len(flow.web.seen) == 7  # 검색 · 목록 · 열기 · 취소 · 열기 · 창 목록 · 목록
    for blob in (*flow.web.seen, "\n".join(flow.ps.logs).encode()):
        for secret in (token, pair_secret, pair_key):
            assert secret.encode() not in blob
    claims = flow.tap.by_request(b"POST /pair/knock/claim ")
    assert len(claims) == 1
    for rec in flow.tap.conns:
        for secret in (token, pair_secret, pair_key):
            assert secret.encode() not in bytes(rec["up"])
            want = rec is claims[0]
            assert (secret.encode() in bytes(rec["down"])) is want, (secret[:4], want)


def test_lf8_the_code_is_in_no_byte_between_device_and_server_nor_in_any_mdns_packet(
    made, tmp_path, monkeypatch, cfg
):
    """LF8: 같은 흐름의 기기 ↔ 서버 요청 · 응답 바이트 전부(신청 · claim · 주소 확인)와 기기가 보낸
    mDNS 패킷 전부에 코드 원문이 없다(하이픈 있는 꼴 · 뺀 꼴 · 소문자). 녹음이 평문을 읽는다는
    대조로, 같은 녹음에서 토큰은 찾힌다."""
    flow = Flow(made, tmp_path, monkeypatch)
    assert flow.run(cfg) == 0, flow.fake.text
    _, code = shown(flow.fake)
    forms = [f.encode() for f in code_forms(code)]
    knocks = flow.tap.by_request(b"POST /pair/knock ")
    assert knocks and flow.tap.by_request(b"POST /pair/knock/claim ")
    assert flow.tap.by_request(b"POST /pair/hello ")
    packets = flow.announcer.packets()
    assert len(packets) >= 2  # 첫 알림과 끝의 goodbye
    recorded = [bytes(r["up"]) + bytes(r["down"]) for r in flow.tap.conns]
    assert any(flow.config["token"].encode() in b for b in recorded)  # 녹음이 평문을 본다
    for blob in (*recorded, *packets, *flow.web.seen):
        for form in forms:
            assert form not in blob


def test_lf32_the_server_opens_no_connection_toward_the_device(made, tmp_path, monkeypatch, cfg):
    """LF32: knock 에는 주소 칸이 없다. 기기의 출발 주소(127.0.0.1)에서 듣는 가짜 수신기를 두고
    검색 · 창 열기 · claim 전 과정을 돈다. 수신기의 accept 는 0 이다. 이 프로세스의 TCP 연결은 모두
    중계나 서버의 포트로만 나간다(서버가 어디로도 걸지 않는다)."""
    accepted: list[Any] = []
    trap = socket.create_server(("127.0.0.1", 0))
    trap.settimeout(0.1)
    stop = threading.Event()

    def listen() -> None:
        while not stop.is_set():
            try:
                accepted.append(trap.accept())
            except TimeoutError:
                continue
            except OSError:
                return

    lt = threading.Thread(target=listen, daemon=True)
    lt.start()
    dialed: list[Any] = []
    real_connect = socket.socket.connect

    def connect(sock: socket.socket, address: Any) -> Any:
        dialed.append(address)
        return real_connect(sock, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    try:
        flow = Flow(made, tmp_path, monkeypatch)
        assert flow.run(cfg) == 0, flow.fake.text
    finally:
        stop.set()
        trap.close()
        lt.join(5)
    assert accepted == []
    ports = {flow.tap.port, flow.ps.port}
    assert dialed, "no connection was recorded"
    assert {a[1] for a in dialed if isinstance(a, tuple)} <= ports, dialed
    assert all(isinstance(a, tuple) and a[0] == "127.0.0.1" for a in dialed), dialed


# ── 코디네이터 둘(LF9) ───────────────────────────────────────────────────────


def test_lf9_two_coordinators_connect_one_waiting_machine_and_only_one_token_exists(
    made, tmp_path, monkeypatch, cfg
):
    """LF9: 같은 망에 코디네이터 둘(시험 서버 둘)이 있고 두 관리자가 모두 대기 기기를 연결한다.
    기기는 먼저 검증된 ready 하나만 claim 한다. 기기 설정의 서버는 하나, 두 서버의 그 기기 토큰을
    합치면 정확히 1개다. 다른 쪽 창은 쓰이지 않은 채 열려 있다가 그 서버 시계로 만료된다."""
    a = server(made, tmp_path / "a")
    b = server(made, tmp_path / "b")
    clock = Linked([a, b])
    fake = Fake(clock, announcer=Announcer())
    fake.world.discover = lambda: found_at(a.dialed, b.dialed)
    posts = Posts(clock)
    posts.install(monkeypatch)
    wa, wb = Web(a), Web(b)
    got_a: list[dict] = []
    got_b: list[dict] = []
    clock.jobs.append(connect_when_listed(wa, fake, opened=got_a))
    clock.jobs.append(connect_when_listed(wb, fake, opened=got_b))
    before = paired_rows(a) + paired_rows(b)
    assert go(fake, *worker()) == 0, fake.text
    raise_job_errors(clock)
    assert got_a and got_b  # 두 관리자가 모두 열었다
    assert config_of(cfg)["server"] == a.dialed
    assert paired_rows(a) + paired_rows(b) == before + 1
    assert paired_rows(a) == 1 and paired_rows(b) == 0
    (won,) = posts.claims()
    assert won["url"] == a.dialed and won["status"] == 200
    claimed_at = won["t"]
    assert [p for p in posts.knocks(b.dialed) if p["t"] > claimed_at] == []
    assert wa.window(got_a[0]["id"])["state"] == "used"
    other = wb.window(got_b[0]["id"])
    assert other["state"] == "open"
    b.clock.advance(10 * 60 + 1)
    other = wb.window(got_b[0]["id"])
    assert (other["state"], other["reason"]) == ("closed", "expired")


# ── 취소 · 재시작(LF23 · LF25) ───────────────────────────────────────────────


def test_lf23_a_window_cancelled_before_the_claim_answers_404_and_mints_nothing(
    made, tmp_path, monkeypatch, cfg
):
    """LF23: 관리자가 창을 연 뒤 기기가 claim 하기 바로 전에 웹에서 「취소」를 누른다. 창은
    `closed` · `cancelled`, 그 창으로 한 기기의 claim 은 404 이고 토큰 행이 늘지 않는다. 기기는
    끝나지 않고 다시 기다린다(Ctrl-C 로 130)."""
    ps = server(made, tmp_path / "srv")
    clock = Linked([ps], interrupt_at=20.0)
    fake = Fake(clock)
    web = Web(ps)
    opened: list[dict] = []
    clock.jobs.append(connect_when_listed(web, fake, opened=opened))
    posts = Posts(clock)

    def cancel_first(url: str, path: str, body: dict[str, Any]) -> None:
        if path == "/pair/knock/claim" and "proof" in body and opened:
            web.cancel("worker", opened[0]["id"])

    posts.before = cancel_first
    posts.install(monkeypatch)
    before = token_rows(ps)
    assert go(fake, *worker(server=ps.dialed)) == 130, fake.text
    raise_job_errors(clock)
    (claim,) = posts.claims()
    assert claim["status"] == 404
    assert claim["doc"] == {
        "error": "no open pairing window for that code",
        "code": "no_pairing_window",
    }
    w = web.window(opened[0]["id"])
    assert (w["state"], w["reason"]) == ("closed", "cancelled")
    assert token_rows(ps) == before
    assert not (cfg / "worker.toml").exists()
    later = [p for p in posts.knocks() if p["t"] > claim["t"]]
    assert later and all(p["doc"] == {"v": 1, "state": "waiting"} for p in later)


def test_lf25_a_server_restart_forgets_the_knock_window_and_its_claim_mints_nothing(
    made, tmp_path, monkeypatch, cfg
):
    """LF25: knock 창이 열린 동안(기기가 ready 를 받은 뒤, claim 전) 서버가 재시작한다. 재시작 뒤
    그 `window_id` 로 한 claim 은 404 이고 토큰 행이 늘지 않는다. 기기는 다시 기다린다."""
    ps = server(made, tmp_path / "srv")
    clock = Linked([ps], interrupt_at=20.0)
    fake = Fake(clock)
    web = Web(ps)
    opened: list[dict] = []
    clock.jobs.append(connect_when_listed(web, fake, opened=opened))
    posts = Posts(clock)
    restarted: list[float] = []

    def restart_first(url: str, path: str, body: dict[str, Any]) -> None:
        if path == "/pair/knock/claim" and "proof" in body and not restarted:
            restarted.append(clock())
            restart(ps)

    posts.before = restart_first
    posts.install(monkeypatch)
    before = token_rows(ps)
    assert go(fake, *worker(server=ps.dialed)) == 130, fake.text
    raise_job_errors(clock)
    assert restarted
    (claim,) = posts.claims()
    assert claim["status"] == 404 and claim["doc"]["code"] == "no_pairing_window"
    assert claim["doc"] is not None and "token" not in claim["doc"]
    assert web.windows() == []
    assert token_rows(ps) == before and paired_rows(ps) == 0
    assert not (cfg / "worker.toml").exists()


# ── 직접 신청(LF61) · 속도 상한 끝까지(LF119) ─────────────────────────────────


def test_lf61_a_direct_knock_shows_up_as_a_direct_row_at_once(made, tmp_path, monkeypatch):
    """LF61: 기기가 `--server` 로만(mDNS 없이 — 알림기를 부르면 시험이 실패한다) 기다린다. 첫 신청
    전에는 목록에 그 기기가 없고, 첫 신청의 답을 받은 바로 그때(첫 신청 뒤 0초, 상한 2초 안)
    `GET /pair/nearby` 에 `via: ["direct"]` 행이 있다."""
    ps = server(made, tmp_path / "srv")
    clock = Linked([ps], interrupt_at=3.0)
    fake = Fake(clock)
    web = Web(ps)
    posts = Posts(clock)
    seen: list[tuple[float, Any]] = []

    def look(url: str, path: str, body: dict[str, Any], *reply: Any) -> None:
        if path == "/pair/knock" and len(seen) < 2:
            seen.append((clock(), web.row(shown(fake)[0])))

    posts.before = look
    posts.after = look
    posts.install(monkeypatch)
    assert go(fake, *client(server=ps.dialed)) == 130, fake.text
    (t0, row0), (t1, row1) = seen[:2]
    assert row0 is None
    first = posts.knocks()[0]
    assert first["doc"] == {"v": 1, "state": "waiting"}
    # 두 시각은 같은 손시계라 늘 0 이다. 이 줄은 명세의 2초를 적어 둘 뿐이고, 행을 지키는 것은
    # 첫 신청 전에는 없던 줄이 첫 답 직후에 있다는 것과 그 via 다(아래 단언).
    assert t1 - first["t"] <= 2.0
    assert row1 is not None
    assert row1["via"] == ["direct"]
    assert (row1["name"], row1["role"], row1["os"]) == ("build-01", "client", "macos")
    assert row1["addrs"] == ["127.0.0.1"]


def test_lf119_a_full_rate_limit_holds_the_real_device_for_retry_after_then_it_connects(
    made, tmp_path, monkeypatch, cfg
):
    """LF119: 진짜 서버의 상한기를 같은 루프백 주소의 신청 40번으로 채운 뒤 진짜 기기 코드를 띄운다.
    서버 상한기와 기기의 시각 · 잠은 같은 손 시계다. 기기의 첫 신청은 429 와 `Retry-After: 10` 을
    받고, 그 서버로의 다음 신청은 10초 뒤(12초 전)에 나가 `waiting` 을 받는다. 관리자가 창을 연 뒤
    기기가 `worker.toml` 을 쓰고 종료 0 이다."""
    ps = server(made, tmp_path / "srv")
    filler = WireDevice("filler")
    for _ in range(KNOCK_RATE_PER_ADDR):
        status, doc = ps.req("POST", "/pair/knock", json_body=filler.knock_body())
        assert (status, doc) == (200, {"v": 1, "state": "waiting"}), doc
    clock = Linked([ps])
    fake = Fake(clock)
    web = Web(ps)
    posts = Posts(clock)
    posts.install(monkeypatch)
    opened: list[dict] = []

    def connect_after_waiting(t: float) -> bool:
        if not any(p["doc"] == {"v": 1, "state": "waiting"} for p in posts.knocks()):
            return False
        return connect_when_listed(web, fake, opened=opened)(t)

    clock.jobs.append(connect_after_waiting)
    assert go(fake, *worker(server=ps.dialed)) == 0, fake.text
    raise_job_errors(clock)
    knocks = posts.knocks()
    assert knocks[0]["status"] == 429
    assert knocks[0]["retry_after"] == "10"
    assert knocks[0]["doc"]["code"] == "knock_rate_limited"
    assert [k["status"] for k in knocks].count(429) == 1, knocks
    gap = knocks[1]["t"] - knocks[0]["t"]
    assert 10.0 <= gap < 12.0, gap
    assert knocks[1]["doc"] == {"v": 1, "state": "waiting"}
    assert opened
    doc = config_of(cfg)
    assert doc["server"] == ps.dialed and doc["name"] == "build-01"
    assert ps.store.verify_token(doc["token"]) is not None
