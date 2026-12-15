"""M5w PR2: `rcm setup --role worker|client --knock` — 기기가 코디네이터의 연결을 기다린다
(docs/m5w-workplan.md §4.5 · §4.2 「기기의 검증」 · §7 의 PR2 행).

서버는 진짜가 아니라 §4.2 와이어대로 답하는 가짜 코디네이터(`KnockServer`)다. 요청을 기록하는
루프백 HTTP 서버(`test_pairing_client.Recorder`) 위에서, 기기 화면(stdout)에 뜬 코드로 ready
증명과 응답 MAC 을 진짜처럼 계산한다. 관리자가 기기 화면의 코드를 웹에 치는 일과 같다. 진짜
서버와 함께 도는 행은 PR5 다.

mDNS 는 가짜 소켓뿐이다. 진짜 망에 `_rcm-knock._tcp` 를 알리지 않고 `_rcm._tcp` 서버도 찾지
않는다(LAN 모드의 `discover` 는 시험이 정한 목록을 준다). 시간은 손으로 미는 시계와 그 시계를
미는 잠으로 잰다. 실제로 기다리지 않는다. 기기 비밀 · 코드 · 토큰은 실행 중에 만든다(§8 —
커밋하는 64자 hex 리터럴은 없다).
"""

from __future__ import annotations

import errno
import io
import json
import os
import re
import secrets
import signal
import threading
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import __version__, cli, mdns, setup
from remote_ci_monitor import knock_client as kc
from remote_ci_monitor.core import knock as ck
from remote_ci_monitor.core import pairing as cp
from remote_ci_monitor.core.mdns import TYPE_PTR, TYPE_TXT, Found, decode
from remote_ci_monitor.mdns import BLOCKED_CODES, LOCAL_NETWORK_HINT, KnockResponder
from test_pairing_client import Coordinator, Recorder, Seen, jbody

RCM = Path("/opt/rcm-test/venv/bin/rcm")
LABEL = "test.rcm.knock-worker"
SYSTEM_PLACE_NAMES = ("LaunchAgents", "LaunchDaemons", "system")

GIVE_UP = "no coordinator connected this machine within 60 minutes — run it again"
DOES_NOT_KNOW = (
    "answered but does not know this code — it is not the coordinator that showed it; "
    "nothing was saved"
)
NO_SCRYPT = (
    "this Python has no hashlib.scrypt (it was built without OpenSSL 1.1+) — rcm cannot pair "
    "here: use a Python built with OpenSSL, or set server and a token from rcm token add by hand"
)
WAITING = "waiting for a coordinator to connect this machine (Ctrl-C to stop)"
CODE_RE = re.compile(r"code: ([A-Z2-7]{5}-[A-Z2-7]{5})")


# ── 격리 ─────────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch) -> Path:
    """임시 HOME · XDG 와 셸의 `RCM_*` 없음. 시스템 자리 · passwd 의 홈도 임시 폴더다. WSL 판정은
    없는 파일을 읽는다(시험 머신이 리눅스여도 같은 결과)."""
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    for name in (
        "RCM_CONFIG",
        "RCM_SERVER",
        "RCM_TOKEN",
        "RCM_WORKER_TOKEN",
        "RCM_SERVER_DATA_DIR",
        "RCM_CLIENT_CONFIG",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    places = tuple(tmp_path / "sys" / n for n in SYSTEM_PLACE_NAMES)
    monkeypatch.setattr(setup, "SYSTEM_SERVICE_PLACES", places)
    monkeypatch.setattr(setup, "account_home", lambda: tmp_path / "account-home")
    monkeypatch.setattr(cli, "PROC_VERSION", tmp_path / "no-proc-version")
    return h


@pytest.fixture
def cfg(tmp_path) -> Path:
    return tmp_path / "xdg-config" / "rcm"


class Runaway(BaseException):
    """시계가 시험의 상한을 넘었다 — 기다림이 끝나지 않는 구현을 멈춘다(`Exception` 이 아니라
    setup 의 경계가 삼키지 않는다)."""


class Clock:
    """손으로 미는 단조 시계와 그 시계를 미는 잠. `interrupt_at` 을 넘는 잠은 Ctrl-C 다. 시계가
    `limit` 을 넘거나 잠이 `MAX_SLEEPS` 번을 넘으면(0초 잠으로 도는 고리) `Runaway` 다."""

    MAX_SLEEPS = 20_000

    def __init__(self, *, limit: float = 3 * 3600.0, interrupt_at: float | None = None):
        self.t = 0.0
        self.limit = limit
        self.interrupt_at = interrupt_at
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        assert seconds >= 0, seconds
        self.slept.append(seconds)
        self.t += seconds
        if self.interrupt_at is not None and self.t >= self.interrupt_at:
            raise KeyboardInterrupt
        if self.t > self.limit or len(self.slept) > self.MAX_SLEEPS:
            raise Runaway(f"still waiting at {self.t} after {len(self.slept)} sleeps")


class Stamped(io.StringIO):
    """줄마다 그 줄을 쓴 때(시계)를 남기는 stderr."""

    def __init__(self, clock: Clock):
        super().__init__()
        self.clock = clock
        self.lines: list[tuple[float, str]] = []

    def write(self, s: str) -> int:
        for line in s.splitlines():
            if line:
                self.lines.append((self.clock(), line))
        return super().write(s)


class Sock:
    """knock 응답기의 소켓 대역. 보낸 패킷을 모은다. 받기는 닫히거나 `kill` 될 때까지 짧게 기다렸다
    시간 초과로 돌아가 응답기 스레드가 산다. `kill` 은 망이 바뀌어 소켓이 죽은 것이다(받기가
    OSError, 스레드가 끝난다)."""

    def __init__(self, send_error: OSError | None = None):
        self.send_error = send_error
        self.sent: list[bytes] = []
        self.closed = False
        self.dead = threading.Event()

    def settimeout(self, t: float | None) -> None:
        pass

    def sendto(self, data: bytes, addr: tuple[str, int]) -> int:
        if self.send_error is not None:
            raise self.send_error
        self.sent.append(bytes(data))
        return len(data)

    def recvfrom(self, bufsize: int) -> tuple[bytes, tuple[str, int]]:
        if self.dead.wait(0.02):
            raise OSError(errno.EBADF, "Bad file descriptor")
        raise TimeoutError

    def kill(self) -> None:
        self.dead.set()

    def close(self) -> None:
        self.closed = True
        self.dead.set()


class Unopenable:
    """`Announcer` 의 다음 응답기가 소켓을 열지 못한다(`start()` 가 False)."""

    def __init__(self, error: OSError):
        self.error = error


class Announcer:
    """`World.knock_responder` 대역 — 진짜 `KnockResponder` 를 가짜 소켓으로 만든다. 만들 때마다
    새 소켓이고, `later` 는 두 번째부터의 소켓(None 은 성한 소켓, OSError 는 보내기마다 그 오류,
    `Unopenable` 은 열지 못함)이다. 마지막 것이 그 뒤에도 쓰인다. 응답기의 시계는 0 에 멈춰
    스레드가 announce 를 더 보내지 않는다(패킷 순서가 시험마다 같다)."""

    def __init__(self, send_error: OSError | None = None, *, later: tuple[Any, ...] = ()):
        self.specs: list[Any] = [send_error, *later]
        self.socks: list[Sock] = []
        self.made: list[KnockResponder] = []

    @property
    def sock(self) -> Sock:
        return self.socks[0]

    def __call__(self, knock_id: str, **kw: Any) -> KnockResponder:
        spec = self.specs[min(len(self.made), len(self.specs) - 1)]

        def factory() -> Any:
            if isinstance(spec, Unopenable):
                raise spec.error
            s = Sock(spec)
            self.socks.append(s)
            return s

        r = KnockResponder(knock_id, sock_factory=factory, clock=lambda: 0.0, **kw)
        self.made.append(r)
        return r

    def packets(self) -> list[bytes]:
        return [p for s in self.socks for p in s.sent]


def no_announcer(knock_id: str, **kw: Any) -> Any:
    raise AssertionError("announced on the network")


class Fake:
    """가짜 바깥 세계 — TTY 아님 · 서비스 관리자 조회 없음 · 가짜 시계 · 가짜 `discover`."""

    def __init__(
        self,
        clock: Clock | None = None,
        *,
        host: str = "build-01.lan",
        found: Callable[[], list[Found]] | None = None,
        announcer: Callable[..., Any] = no_announcer,
        stamped: bool = False,
        **kw: Any,
    ):
        self.clock = clock or Clock()
        self.out = io.StringIO()
        self.err: io.StringIO = Stamped(self.clock) if stamped else io.StringIO()
        self.discovered = 0

        def discover() -> list[Found]:
            self.discovered += 1
            return list(found()) if found else []

        fields: dict[str, Any] = {
            "platform": "darwin",
            "stdin": io.StringIO(""),
            "stdout": self.out,
            "stderr": self.err,
            "interactive": lambda: False,
            "addresses": lambda: [],
            "is_local_address": lambda a: a in ("127.0.0.1", "0.0.0.0"),
            "port_in_use": lambda host, port: False,
            "service_loaded": lambda manager, label: False,
            "host_facts": lambda: {"os": "darwin", "arch": "arm64", "root": False},
            "find_rcm": lambda: (RCM, False),
            "services": lambda: [],
            "host_name": lambda: host,
            "clock": self.clock,
            "sleep": self.clock.sleep,
            "discover": discover,
            "knock_responder": announcer,
        }
        fields.update(kw)
        self.world = setup.World(**fields)

    @property
    def text(self) -> str:
        return self.out.getvalue() + self.err.getvalue()

    def code(self) -> str | None:
        """기기 화면에 뜬 코드 — 관리자가 웹에 치는 값."""
        m = CODE_RE.search(self.out.getvalue())
        return m.group(1) if m else None


def go(fake: Fake, *argv: str) -> int:
    return setup.run(setup.build_parser().parse_args(list(argv)), fake.world)


def worker(*extra: str, server: str | None = None) -> list[str]:
    where = ["--server", server] if server else []
    return ["--role", "worker", "--knock", "--label", LABEL, "--yes", *where, *extra]


def client(*extra: str, server: str | None = None) -> list[str]:
    where = ["--server", server] if server else []
    return ["--role", "client", "--knock", "--yes", *where, *extra]


def files_under(root: Path) -> list[str]:
    if not root.exists():
        return []
    # 설정 잠금 파일(`worker.toml.lock`, M10 §13 22 행) 하나만 뺀다 — 비교는 그대로 정확하다
    return sorted(
        str(p.relative_to(root))
        for p in root.rglob("*")
        if p.is_file() and p.name != "worker.toml.lock"
    )


def found_at(*urls: str) -> list[Found]:
    """`discover()` 의 답 — 루프백의 가짜 코디네이터들."""
    out = []
    for i, url in enumerate(urls):
        port = int(url.rsplit(":", 1)[1])
        out.append(Found(f"coord-{i}", f"coord-{i}.local.", port, ("127.0.0.1",), "0.15.0"))
    return out


# ── §4.2 와이어대로 답하는 가짜 코디네이터 ────────────────────────────────────


class KnockServer:
    """`POST /pair/knock` · `POST /pair/knock/claim` · `POST /pair/hello` 를 §4.2 대로 답한다.

    `open_after` 번째 신청까지는 `waiting`, 그 뒤 창을 연다(ready). 증명 · MAC 은 기기 화면의
    코드로 계산한다. `ready_proof="wrong"` 이면 엉터리 ready 증명(위장 서버), `response_mac=
    "wrong"` 이면 엉터리 응답 MAC 이다. `knock_answer` · `claim_answer` 로 답을 바꿔 끼운다."""

    def __init__(
        self,
        fake: Fake,
        *,
        kind: str = "worker",
        pool: str | None = "default",
        name: str = "build-01",
        count: int = 2,
        open_after: int = 1,
        ready_proof: str = "right",
        response_mac: str = "right",
    ):
        self.fake = fake
        self.kind = kind
        self.pool = pool if kind == "worker" else None
        self.name = name
        self.count = count if kind == "worker" else None
        self.open_after = open_after
        self.ready_proof = ready_proof
        self.response_mac = response_mac
        self.window_id = secrets.token_hex(8)
        self.coord = Coordinator()
        self.rec = Recorder()
        self.knocks: list[dict[str, Any]] = []
        self.claims: list[dict[str, Any]] = []
        self.knock_times: list[float] = []
        self.closed = False
        self.used = False
        self._key: tuple[str, bytes] | None = None
        self.knock_answer: Callable[[KnockServer, dict[str, Any]], Any] | None = None
        self.claim_answer: Callable[[KnockServer, dict[str, Any]], Any] | None = None
        self.rec.routes[("POST", "/pair/knock")] = self._knock
        self.rec.routes[("POST", "/pair/knock/claim")] = self._claim
        self.rec.routes[("POST", "/pair/hello")] = self.coord.hello_route()

    @property
    def url(self) -> str:
        return self.rec.url

    def key(self) -> bytes:
        code = self.fake.code()
        assert code is not None, "the device showed no code before it knocked"
        if self._key is None or self._key[0] != code:
            self._key = (code, cp.pair_code_key(cp.normalize_pair_code(code)))
        return self._key[1]

    def ready(self, doc: dict[str, Any]) -> dict[str, Any]:
        kid = ck.knock_id_of(doc["knock_secret"])
        if self.ready_proof == "right":
            proof = ck.knock_ready_proof(
                self.key(), kid, doc["nonce"], self.window_id, self.kind, self.pool
            )
        else:
            proof = os.urandom(32).hex()
        return {
            "v": 1,
            "state": "ready",
            "window_id": self.window_id,
            "kind": self.kind,
            "pool": self.pool,
            "proof": proof,
        }

    def _knock(self, rec: Recorder, s: Seen) -> Any:
        doc = json.loads(s.body)
        self.knocks.append(doc)
        self.knock_times.append(self.fake.clock())
        if self.knock_answer is not None:
            got = self.knock_answer(self, doc)
            if got is not None:
                return got
        if self.closed or self.used or len(self.knocks) <= self.open_after:
            return jbody(200, {"v": 1, "state": "waiting"})
        return jbody(200, self.ready(doc))

    def _claim(self, rec: Recorder, s: Seen) -> Any:
        doc = json.loads(s.body)
        self.claims.append(doc)
        if self.claim_answer is not None:
            got = self.claim_answer(self, doc)
            if got is not None:
                return got
        if doc.get("mismatch") is True:
            self.closed = True
            return jbody(200, {"v": 1, "state": "closed", "reason": "code_mismatch"})
        kid = ck.knock_id_of(doc["knock_secret"])
        want = ck.knock_claim_proof(
            self.key(), kid, doc["window_id"], self.kind, doc["host_name"], doc["worker_nonce"]
        )
        if doc.get("window_id") != self.window_id or doc.get("proof") != want or self.used:
            return jbody(
                404, {"error": "no open pairing window for that code", "code": "no_pairing_window"}
            )
        self.used = True
        sn = secrets.token_hex(32)
        mac = ck.knock_response_mac(
            self.key(),
            knock_id=kid,
            window_id=self.window_id,
            kind=self.kind,
            host_name=doc["host_name"],
            worker_nonce=doc["worker_nonce"],
            server_nonce=sn,
            name=self.name,
            pool=self.pool,
            presets_count=self.count,
            token=self.coord.token,
            pair_secret=self.coord.pair_secret,
        )
        if self.response_mac != "right":
            mac = os.urandom(32).hex()
        return jbody(
            200,
            {
                "v": 1,
                "name": self.name,
                "kind": self.kind,
                "pool": self.pool,
                "presets_count": self.count,
                "token": self.coord.token,
                "pair_secret": self.coord.pair_secret,
                "server_nonce": sn,
                "mac": mac,
            },
        )

    def proof_claims(self) -> list[dict[str, Any]]:
        return [c for c in self.claims if "proof" in c]

    def mismatches(self) -> list[dict[str, Any]]:
        return [c for c in self.claims if c.get("mismatch") is True]

    def secrets_seen(self) -> set[str]:
        return {d["knock_secret"] for d in [*self.knocks, *self.claims]}

    def close(self) -> None:
        self.rec.close()


@pytest.fixture
def servers():
    made: list[KnockServer] = []

    def make(fake: Fake, **kw: Any) -> KnockServer:
        s = KnockServer(fake, **kw)
        made.append(s)
        return s

    yield make
    for s in made:
        s.close()


@pytest.fixture
def rec():
    r = Recorder()
    yield r
    r.close()


def code_forms(code: str) -> list[str]:
    flat = cp.normalize_pair_code(code)
    return [flat, cp.format_pair_code(flat), flat.lower(), cp.format_pair_code(flat).lower()]


def goodbyes(packets: list[bytes]) -> list[bytes]:
    """TTL 0 인 knock PTR · TXT 가 든 패킷(goodbye)."""
    out = []
    for p in packets:
        _, records = decode(p)
        ttl0 = {r.rtype for r in records if r.ttl == 0}
        if {TYPE_PTR, TYPE_TXT} <= ttl0:
            out.append(p)
    return out


# ════════════════════════════════════════════════════════════════════════════
# 연결되는 길
# ════════════════════════════════════════════════════════════════════════════


def test_lf72_worker_knock_with_server_shows_the_code_once_and_writes_the_issued_config(
    servers, cfg
):
    """LF72: `--server` 로 기다린 기기가 연결된다. stdout 에는 `ABCDE-FGHJK` 꼴 코드가 한 번,
    knock id 의 앞 6자 표지가 있다. 쓴 설정과 stderr 에는 코드가 없다. 쓴 `worker.toml` 은 0600
    이고 서버가 낸 토큰 · `pair_secret` · 창의 풀 · 토큰 이름을 담는다."""
    fake = Fake()
    srv = servers(fake, pool="lin")
    code = go(fake, *worker(server=srv.url))
    assert code == 0, fake.text
    shown = fake.code()
    assert shown is not None
    out = fake.out.getvalue()
    assert len(CODE_RE.findall(out)) == 1
    assert sum(out.count(f) for f in code_forms(shown)) == 1
    kid = ck.knock_id_of(srv.knocks[0]["knock_secret"])
    lines = out.splitlines()
    assert lines[0] == (
        f"this machine: build-01 · macos · rcm {__version__} · asks to be a worker"
    ), lines
    assert lines[1] == (
        f"code: {shown}  — type it on the coordinator's web page (Nearby tab), next to "
        f"build-01 · {kid[:6]}"
    )
    path = cfg / "worker.toml"
    text = path.read_text(encoding="utf-8")
    err = fake.err.getvalue()
    for form in code_forms(shown):
        assert form not in text and form not in err
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    doc = tomllib.loads(text)
    assert (doc["server"], doc["pool"], doc["name"]) == (srv.url, "lin", "build-01")
    assert (doc["token"], doc["pair_secret"]) == (srv.coord.token, srv.coord.pair_secret)
    assert f"{WAITING} — asking {srv.url}" in err, err
    assert "announcing" not in err
    assert f"paired with {srv.url} as 'build-01' · pool lin · " in err
    assert len(srv.proof_claims()) == 1 and srv.mismatches() == []
    assert srv.coord.hellos == 1  # ⑦ 주소 확인


def test_lf103_the_device_secret_is_in_no_output_file_or_packet(servers, cfg):
    """LF103: LAN 모드로 연결된 기기의 stdout · stderr · 쓴 설정 · 보낸 mDNS 패킷 어디에도 기기
    비밀이 없다. 비밀은 신청 본문에만 있다(knock id 는 그 파생)."""
    fake_announcer = Announcer()
    fake = Fake(announcer=fake_announcer)
    srv = servers(fake)
    fake.world.discover = lambda: found_at(srv.url)
    assert go(fake, *worker()) == 0, fake.text
    seen = srv.secrets_seen()
    assert len(seen) == 1
    (secret,) = seen
    assert cp.HEX64_RE.fullmatch(secret)
    kid = ck.knock_id_of(secret)
    text = (cfg / "worker.toml").read_text(encoding="utf-8")
    packets = fake_announcer.packets()
    assert packets, "nothing was announced"
    assert any(kid.encode() in p for p in packets)  # 알리는 것은 knock id
    for blob in (fake.out.getvalue(), fake.err.getvalue(), text):
        assert secret not in blob and secret.upper() not in blob
    for p in packets:
        assert secret.encode() not in p


def test_lf44_success_and_ctrl_c_both_send_the_goodbye(servers, cfg):
    """LF44: 저장에 성공해도, 기다리다 Ctrl-C 로 끝나도 마지막 패킷은 TTL 0 PTR · TXT(goodbye)다."""
    ok = Announcer()
    fake = Fake(announcer=ok)
    srv = servers(fake)
    fake.world.discover = lambda: found_at(srv.url)
    assert go(fake, *worker()) == 0, fake.text
    assert goodbyes(ok.packets()) == [ok.packets()[-1]]

    stopped = Announcer()
    fake2 = Fake(Clock(interrupt_at=1.0), announcer=stopped)
    assert go(fake2, *worker("--force")) == 130, fake2.text
    assert goodbyes(stopped.packets()) == [stopped.packets()[-1]]
    assert len(stopped.packets()) >= 2  # announce 뒤 goodbye


def test_lf79_ctrl_c_while_waiting_is_130_and_writes_nothing(servers, cfg):
    """LF79: 기다리는 중 Ctrl-C 는 종료 130 이고 설정 파일이 없다(`--server` · LAN 모드 둘 다)."""
    fake = Fake(Clock(interrupt_at=5.0))
    srv = servers(fake, open_after=10**6)
    assert go(fake, *worker(server=srv.url)) == 130, fake.text
    assert files_under(cfg) == []
    assert "interrupted — nothing was written" in fake.err.getvalue()
    assert srv.knocks, "it never knocked"

    fake2 = Fake(Clock(interrupt_at=5.0), announcer=Announcer())
    assert go(fake2, *client()) == 130, fake2.text
    assert files_under(cfg) == []


def test_lf64_a_worker_knock_the_coordinator_opens_as_client_writes_client_toml_only(servers, cfg):
    """LF64: `--role worker --knock` 기기를 관리자가 client 로 연다. 기기는 claim 전에 client 로
    다시 계획해 `client.toml` 만 쓴다. `worker.toml` 은 없다."""
    fake = Fake()
    srv = servers(fake, kind="client")
    code = go(fake, *worker(server=srv.url))
    assert code == 0, fake.text
    assert (cfg / "client.toml").is_file()
    assert not (cfg / "worker.toml").exists()
    doc = tomllib.loads((cfg / "client.toml").read_text(encoding="utf-8"))
    assert (doc["server"], doc["token"]) == (srv.url, srv.coord.token)
    err = fake.err.getvalue()
    assert "the coordinator chose client for this machine (you asked for worker)" in err, err
    assert len(srv.proof_claims()) == 1


def test_lf64_the_replan_checks_the_new_file_before_any_claim(servers, cfg):
    """LF64 · ① 다시: 관리자가 고른 kind 의 설정이 이미 있으면(`--force` 없음) claim 없이 종료 2
    이다. 토큰은 0 이다."""
    cfg.mkdir(parents=True)
    (cfg / "client.toml").write_text('server = "http://x:1"\n')
    fake = Fake()
    srv = servers(fake, kind="client")
    assert go(fake, *worker(server=srv.url)) == 2, fake.text
    assert srv.claims == []
    assert "exists — pass --force config to replace it" in fake.err.getvalue()
    assert not (cfg / "worker.toml").exists()


def test_lf75_a_different_pool_stops_before_the_claim_with_exit_2(servers, cfg):
    """LF75: `--pool lin` 을 준 기기를 관리자가 `default` 풀로 연다 — claim 0, 종료 2."""
    fake = Fake()
    srv = servers(fake, pool="default")
    assert go(fake, *worker("--pool", "lin", server=srv.url)) == 2, fake.text
    assert srv.claims == []
    assert (
        "--pool lin differs from the coordinator's pool 'default' — nothing was issued"
        in fake.err.getvalue()
    )
    assert files_under(cfg) == []


def test_lf62_a_wrong_ready_proof_gets_one_mismatch_report_and_no_claim_proof(servers, cfg):
    """LF62: 같은 망의 위장 `_rcm._tcp` 서버가 ready 를 엉터리 증명으로 계속 답한다. 기기는 그
    서버에 claim proof 를 하나도 보내지 않고 mismatch 보고를 정확히 한 번(기기 비밀과 함께)
    보낸다. 진짜 코디네이터가 창을 열면 그쪽으로 연결된다."""
    fake = Fake(announcer=Announcer())
    fake_srv = servers(fake, ready_proof="wrong", open_after=0)
    # 위장 서버는 mismatch 를 받아도 창을 닫지 않고 계속 ready 를 준다
    fake_srv.claim_answer = lambda s, doc: (
        jbody(200, {"v": 1, "state": "closed", "reason": "code_mismatch"})
        if doc.get("mismatch")
        else None
    )
    real = servers(fake, open_after=4)
    fake.world.discover = lambda: found_at(fake_srv.url, real.url)
    assert go(fake, *worker()) == 0, fake.text
    assert len(fake_srv.knocks) >= 3, "the impostor was asked only once"
    assert fake_srv.proof_claims() == []
    assert len(fake_srv.mismatches()) == 1
    (report,) = fake_srv.mismatches()
    assert set(report) == {"v", "knock_secret", "window_id", "mismatch"}
    assert report["window_id"] == fake_srv.window_id
    assert ck.knock_id_of(report["knock_secret"]) == ck.knock_id_of(real.knocks[0]["knock_secret"])
    err = fake.err.getvalue()
    assert (
        f"the coordinator at {fake_srv.url} opened a window for this machine with a different "
        "code — check the code typed there"
    ) in err, err
    doc = tomllib.loads((cfg / "worker.toml").read_text(encoding="utf-8"))
    assert doc["server"] == real.url


def test_two_coordinators_only_the_first_verified_ready_is_claimed(servers, cfg):
    """Q7(결정 401): 먼저 검증되는 ready 하나만 claim 하고, 그 뒤 다른 서버로 신청하지 않는다."""
    fake = Fake(announcer=Announcer())
    first = servers(fake, open_after=1)
    second = servers(fake, open_after=1)
    fake.world.discover = lambda: found_at(first.url, second.url)
    assert go(fake, *worker()) == 0, fake.text
    assert len(first.proof_claims()) + len(second.proof_claims()) == 1


# ════════════════════════════════════════════════════════════════════════════
# 실패하는 길
# ════════════════════════════════════════════════════════════════════════════


def test_lf80_a_wrong_response_mac_saves_nothing_and_exits_1(servers, cfg):
    """LF80: claim 200 의 MAC 이 틀리다 — 저장 0, 종료 1, m5tc 의 문장."""
    fake = Fake()
    srv = servers(fake, response_mac="wrong")
    assert go(fake, *worker(server=srv.url)) == 1, fake.text
    assert DOES_NOT_KNOW in fake.err.getvalue(), fake.err.getvalue()
    assert files_under(cfg) == []
    assert srv.coord.token not in fake.text


def test_lf74_an_old_server_with_server_is_exit_1_and_saves_nothing(rec, cfg):
    """LF74: knock 을 모르는 옛 서버(404, 본문에 `code` 없음)에 `--server` 로 — 종료 1 과 안내,
    저장 0."""
    fake = Fake()
    assert go(fake, *worker(server=rec.url)) == 1, fake.text
    err = fake.err.getvalue()
    assert (
        f"the server at {rec.url} does not accept knocks (rcm older than this) — upgrade rcm "
        "there, or use rcm pair there and rcm setup --pair here"
    ) in err, err
    assert rec.paths() == ["POST /pair/knock"]
    assert files_under(cfg) == []


def test_lan_mode_skips_an_old_server_and_keeps_asking_the_others(rec, servers, cfg):
    """§4.8: LAN 모드에서 옛 서버는 그 URL 을 빼고 한 줄 남긴다. 다른 코디네이터는 계속 묻는다."""
    fake = Fake(announcer=Announcer())
    srv = servers(fake, open_after=3)
    fake.world.discover = lambda: found_at(rec.url, srv.url)
    assert go(fake, *worker()) == 0, fake.text
    assert rec.paths() == ["POST /pair/knock"]
    assert f"the server at {rec.url} does not accept knocks" in fake.err.getvalue()


def test_lf81_an_existing_config_is_exit_2_with_no_announce_and_no_request(rec, cfg):
    """LF81: 대상 설정이 있고 `--force` 가 없다 — 알림 0 · 신청 0 · 찾기 0 으로 종료 2."""
    cfg.mkdir(parents=True)
    (cfg / "worker.toml").write_text('server = "http://x:1"\n')
    announcer = Announcer()
    fake = Fake(announcer=announcer)
    assert go(fake, *worker()) == 2, fake.text
    assert "exists — pass --force config to replace it" in fake.err.getvalue()
    assert announcer.made == [] and fake.discovered == 0
    fake2 = Fake()
    assert go(fake2, *worker(server=rec.url)) == 2, fake2.text
    assert rec.seen == []
    assert CODE_RE.search(fake.out.getvalue() + fake2.out.getvalue()) is None


def test_lf82_no_scrypt_is_exit_2_before_a_code_is_made(monkeypatch, rec, cfg):
    """LF82: 이 파이썬에 `hashlib.scrypt` 가 없다 — 코드를 만들기 전에 `PAIR_NO_SCRYPT` 와
    종료 2."""
    from remote_ci_monitor import pairing

    made: list[str] = []
    monkeypatch.setattr(cp, "scrypt_available", lambda: False)
    monkeypatch.setattr(pairing, "new_code", lambda: made.append("code") or "ABCDEFGHJK")
    announcer = Announcer()
    fake = Fake(announcer=announcer)
    assert go(fake, *worker(server=rec.url)) == 2, fake.text
    assert NO_SCRYPT in fake.err.getvalue()
    assert made == [] and announcer.made == [] and rec.seen == []
    assert files_under(cfg) == []


def test_lf33_a_refused_announce_exits_1_before_the_waiting_line(cfg):
    """LF33: `--server` 없는 기기의 첫 알림이 `EHOSTUNREACH`(macOS Local Network 거부)로 막힌다 —
    종료 1 과 Local Network 안내, 「waiting」 줄은 없고 코디네이터도 찾지 않는다."""
    assert "EHOSTUNREACH" in BLOCKED_CODES
    announcer = Announcer(send_error=OSError(errno.EHOSTUNREACH, "No route to host"))
    fake = Fake(announcer=announcer)
    assert go(fake, *worker()) == 1, fake.text
    err = fake.err.getvalue()
    assert (
        f"cannot send on this network: EHOSTUNREACH — {LOCAL_NETWORK_HINT} — or pass --server <URL>"
    ) in err, err
    assert WAITING not in err
    assert fake.discovered == 0
    assert files_under(cfg) == []


def test_lf69_nobody_connects_within_60_minutes_is_exit_1(cfg):
    """LF69: 60분 동안 아무도 연결하지 않는다(시계 주입) — 종료 1 과 그 줄, 설정 파일 없음. 60분이
    지난 뒤 오래 끌지 않는다."""
    clock = Clock()
    fake = Fake(clock, announcer=Announcer())
    assert go(fake, *worker()) == 1, fake.text
    assert GIVE_UP in fake.err.getvalue()
    assert files_under(cfg) == []
    assert 3600.0 <= clock.t <= 3600.0 + 31.0, clock.t


def test_name_taken_is_exit_1_and_saves_nothing(servers, cfg):
    """§4.5 ⑥: claim 409 `name_taken` — 종료 1, 저장 0. 이름은 관리자가 웹에서 고친다."""
    fake = Fake()
    srv = servers(fake)
    srv.claim_answer = lambda s, doc: jbody(
        409, {"error": "a token named 'build-01' exists", "code": "name_taken", "name": "build-01"}
    )
    assert go(fake, *worker(server=srv.url)) == 1, fake.text
    err = fake.err.getvalue()
    assert "the coordinator already has a token named 'build-01'" in err, err
    assert "--replace" not in err
    assert files_under(cfg) == []


def test_a_window_that_closes_before_the_claim_keeps_the_device_waiting(servers, cfg):
    """§4.5 ⑥: claim 404(창이 닫혔다 — 취소 · 만료)면 한 줄 남기고 계속 기다린다. 관리자가 다시
    열면 연결된다."""
    fake = Fake()
    srv = servers(fake)
    first: list[bool] = []

    def once_404(s: KnockServer, doc: dict[str, Any]) -> Any:
        if not first:
            first.append(True)
            return jbody(
                404, {"error": "no open pairing window for that code", "code": "no_pairing_window"}
            )
        return None

    srv.claim_answer = once_404
    assert go(fake, *worker(server=srv.url)) == 0, fake.text
    assert len(srv.proof_claims()) == 2
    assert "closed before this machine claimed it" in fake.err.getvalue()


def test_lf73_a_redirect_on_knock_or_claim_is_never_followed(servers, rec, cfg):
    """LF73: knock · claim 에 서버가 3xx 로 답한다 — 기기는 따라가지 않는다(다른 호스트로 간
    요청 0). knock 의 3xx 뒤에는 계속 묻고, claim 의 3xx 는 저장 0 · 종료 1 이다."""
    rec.routes[("POST", "/pair/knock")] = lambda r, s: jbody(200, {"v": 1, "state": "waiting"})
    rec.routes[("POST", "/pair/knock/claim")] = lambda r, s: jbody(500, {})
    away = {"Location": rec.url + "/pair/knock"}

    fake = Fake()
    srv = servers(fake, open_after=2)
    srv.knock_answer = lambda s, doc: (
        jbody(302, {"error": "moved"}, away) if len(s.knocks) == 1 else None
    )
    assert go(fake, *worker(server=srv.url)) == 0, fake.text

    fake2 = Fake()
    srv2 = servers(fake2, open_after=1)
    srv2.claim_answer = lambda s, doc: jbody(
        307, {"error": "moved"}, {"Location": rec.url + "/pair/knock/claim"}
    )
    assert go(fake2, *worker("--force", server=srv2.url)) == 1, fake2.text
    assert "nothing was saved" in fake2.err.getvalue()
    assert rec.seen == []
    # 둘째 실행은 아무것도 쓰지 않았다 — 첫째 실행의 설정 그대로다
    assert tomllib.loads((cfg / "worker.toml").read_text())["server"] == srv.url


# ════════════════════════════════════════════════════════════════════════════
# 기다리는 동안의 줄과 간격
# ════════════════════════════════════════════════════════════════════════════


def test_lf104_under_wsl_the_lan_mode_warns_once_before_the_waiting_line(tmp_path, monkeypatch):
    """LF104: `--server` 없는 기기가 WSL 안에서 돈다(`/proc/version` 에 `microsoft`) — stderr 에
    `WSL_MULTICAST_HINT` 를 담은 경고 한 줄이 「waiting」 줄보다 앞에 한 번. `--server` 면 없다."""
    proc = tmp_path / "proc-version"
    proc.write_text("Linux version 5.15.153.1-microsoft-standard-WSL2\n", encoding="utf-8")
    monkeypatch.setattr(cli, "PROC_VERSION", proc)
    fake = Fake(Clock(interrupt_at=1.0), announcer=Announcer())
    assert go(fake, *worker()) == 130, fake.text
    lines = fake.err.getvalue().splitlines()
    warned = [i for i, line in enumerate(lines) if cli.WSL_MULTICAST_HINT in line]
    waiting = [i for i, line in enumerate(lines) if line.startswith(WAITING)]
    assert len(warned) == 1 and len(waiting) == 1, lines
    assert warned[0] < waiting[0]
    assert lines[warned[0]] == (
        f"warning: {cli.WSL_MULTICAST_HINT} — pass --server <URL> if no coordinator shows up"
    )

    fake2 = Fake(Clock(interrupt_at=1.0), platform="linux")
    srv = Recorder()
    try:
        srv.routes[("POST", "/pair/knock")] = lambda r, s: jbody(200, {"v": 1, "state": "waiting"})
        assert go(fake2, *worker(server=srv.url)) == 130, fake2.text
    finally:
        srv.close()
    assert cli.WSL_MULTICAST_HINT not in fake2.err.getvalue()
    # 경고는 없어도 신청의 `os` 는 `wsl` 이다(§4.2 「TXT 키」)
    assert json.loads(srv.seen[0].body)["os"] == "wsl"


def test_lf105_found_zero_coordinators_at_once_then_every_120_seconds(cfg):
    """LF105: LAN 모드 기기가 찾은 코디네이터가 0 이다 — 그 줄이 첫 찾기 뒤 바로 나오고, 120초가
    지나기 전에는 다시 나오지 않으며, 120초 뒤 첫 찾기에 다시 나온다(시계 주입)."""
    clock = Clock(interrupt_at=300.0)
    fake = Fake(clock, announcer=Announcer(), stamped=True)
    assert go(fake, *worker()) == 130, fake.text
    zero = (
        "found 0 coordinators on this network — pass --server <URL> if the coordinator is elsewhere"
    )
    assert isinstance(fake.err, Stamped)
    stamps = [t for t, line in fake.err.lines if line == zero]
    assert stamps == [0.0, 120.0, 240.0], fake.err.lines
    assert fake.discovered >= 10  # 30초마다 다시 찾는다


def test_found_count_line_appears_when_the_number_changes(servers, cfg):
    """§4.5 ④′: 찾기마다 수가 바뀌면 `found <n> coordinator(s) on this network: <URL>, …` 한 줄."""
    clock = Clock(interrupt_at=100.0)
    fake = Fake(clock, announcer=Announcer(), stamped=True)
    a = servers(fake, open_after=10**6)
    b = servers(fake, open_after=10**6)
    rounds = [[a.url], [a.url], [a.url, b.url]]

    def found() -> list[Found]:
        urls = rounds.pop(0) if rounds else [a.url, b.url]
        return found_at(*urls)

    fake.world.discover = found
    assert go(fake, *worker()) == 130, fake.text
    assert isinstance(fake.err, Stamped)
    lines = [(t, line) for t, line in fake.err.lines if line.startswith("found ")]
    assert lines == [
        (0.0, f"found 1 coordinator(s) on this network: {a.url}"),
        (60.0, f"found 2 coordinator(s) on this network: {a.url}, {b.url}"),
    ], lines


def test_lf107_a_429_holds_that_server_until_retry_after(servers, cfg):
    """LF107: 서버가 `POST /pair/knock` 에 429 `knock_rate_limited` · `Retry-After: 10` 으로
    답한다 — 기기는 끝나지 않고, 그 서버로의 다음 신청은 10초가 지나기 전에는 나가지 않는다.
    `Retry-After` 가 없으면 10초, 600 이면 60초까지만 기다린다."""
    for header, gap in (("10", 10.0), (None, 10.0), ("600", 60.0), ("soon", 10.0)):
        clock = Clock(interrupt_at=150.0)
        fake = Fake(clock)
        srv = servers(fake, open_after=10**6)
        headers = {} if header is None else {"Retry-After": header}

        def limited(s: KnockServer, doc: dict[str, Any], h: dict[str, str] = headers) -> Any:
            if len(s.knocks) == 1:
                return jbody(
                    429,
                    {
                        "error": "too many knock requests — try again in a few seconds",
                        "code": "knock_rate_limited",
                    },
                    h,
                )
            return None

        srv.knock_answer = limited
        assert go(fake, *worker(server=srv.url)) == 130, (header, fake.text)
        t = srv.knock_times
        assert len(t) >= 3, (header, t)
        assert t[1] - t[0] >= gap, (header, t)
        assert t[1] - t[0] <= gap + 2.0, (header, t)
        assert t[2] - t[1] <= 2.0 + 1e-9, (header, t)  # 429 가 끝나면 다시 2초마다


def test_knock_bodies_follow_the_wire_and_carry_a_fresh_nonce(servers, cfg):
    """§4.2: 신청 본문은 정확히 일곱 키이고 `knock_id` 가 없다. nonce 는 매번 새것, 기기 비밀은
    한 실행에서 같다. 2초마다 묻는다."""
    clock = Clock(interrupt_at=9.0)
    fake = Fake(clock)
    srv = servers(fake, open_after=10**6)
    assert go(fake, *client(server=srv.url)) == 130
    assert len(srv.knocks) >= 4
    for doc in srv.knocks:
        assert ck.knock_request_ok(doc), doc
        assert doc["role"] == "client" and doc["os"] == "macos" and doc["host_name"] == "build-01"
    assert len({d["nonce"] for d in srv.knocks}) == len(srv.knocks)
    assert len({d["knock_secret"] for d in srv.knocks}) == 1
    gaps = [b - a for a, b in zip(srv.knock_times, srv.knock_times[1:], strict=False)]
    assert all(abs(g - 2.0) < 1e-9 for g in gaps), gaps


# ════════════════════════════════════════════════════════════════════════════
# 사용법
# ════════════════════════════════════════════════════════════════════════════


def test_knock_with_pair_or_a_coordinator_role_is_exit_2(rec, cfg):
    """§4.5 「인자」 · F29: `--knock` 와 `--pair` 함께 → 2. role 이 worker · client 가 아니면 2."""
    fake = Fake()
    assert go(fake, *worker("--pair", server=rec.url)) == 2
    assert "--knock and --pair do not go together" in fake.err.getvalue()
    fake2 = Fake()
    argv = ["--role", "coordinator", "--knock", "--yes", "--bind", "127.0.0.1"]
    assert go(fake2, *argv) == 2
    assert "--knock is for --role worker or --role client" in fake2.err.getvalue()
    assert rec.seen == [] and files_under(cfg) == []


def test_knock_with_yes_needs_no_server_pool_or_lanes(cfg):
    """§4.5 「인자」: `--yes` 에도 `--server` 는 필요 없다. 풀은 창이 정하고 lanes 는 1 이다."""
    fake = Fake(Clock(interrupt_at=1.0), announcer=Announcer())
    argv = ["--role", "worker", "--knock", "--yes", "--label", LABEL]
    assert go(fake, *argv) == 130, fake.text
    assert "without questions needs" not in fake.err.getvalue()
    assert f"{WAITING} — announcing on this network" in fake.err.getvalue()


def test_the_announcer_gets_this_runs_knock_id_and_the_txt_values(cfg):
    """③: 알림 응답기는 이 실행의 knock id 와 이름 · os · 판 · 역할로 만든다."""
    announcer = Announcer()
    fake = Fake(Clock(interrupt_at=1.0), announcer=announcer, host="mac-mini.local")
    assert go(fake, *client()) == 130
    (r,) = announcer.made
    out = fake.out.getvalue()
    assert r.knock_id[:6] in out
    txt = r.txt_fn()
    assert (txt["name"], txt["os"], txt["role"]) == ("mac-mini", "macos", "client")
    assert txt["ver"] == __version__
    assert isinstance(mdns.KnockResponder, type)


# ════════════════════════════════════════════════════════════════════════════
# claim 의 답 · 다시 계획 · 평문 경고(P3 1라운드 지적)
# ════════════════════════════════════════════════════════════════════════════

MAY_BE_ISSUED = (
    "a token may have been issued: on the coordinator check rcm token list (paired from) and "
    "revoke it"
)
INTERRUPTED_MAY_BE_ISSUED = (
    "interrupted — nothing was written; a token may have been issued: on the coordinator check "
    "rcm token list (paired from) and revoke it, then open a new window"
)


def intercept(monkeypatch, wrap: Callable[[Callable[..., kc.Reply]], Callable[..., kc.Reply]]):
    """기기의 HTTP 한 번(`Waiter.post`)을 감싼다 — 진짜 요청 앞뒤에 Ctrl-C · 보내지 못함을 끼운다.
    서버 스레드가 아니라 기기 쪽에서 일어나야 하는 일이라 가짜 서버로는 만들 수 없다."""
    real_init = kc.Waiter.__init__

    def init(self: kc.Waiter, *a: Any, **kw: Any) -> None:
        real_init(self, *a, **kw)
        self.post = wrap(self.post)

    monkeypatch.setattr(kc.Waiter, "__init__", init)


def is_claim(path: str, body: dict[str, Any]) -> bool:
    return path == "/pair/knock/claim" and "proof" in body


def test_lf107_a_huge_retry_after_keeps_the_device_waiting(servers, cfg):
    """LF107 · P3 1라운드 MED: 위장 응답기가 `POST /pair/knock` 에 4301자리 `Retry-After` 의 429 로
    답한다. 기기 명령은 끝나지 않고(예외로 종료 1 이 아니다) 그 서버를 상한 60초 동안 쉰다."""
    clock = Clock(interrupt_at=150.0)
    fake = Fake(clock)
    srv = servers(fake, open_after=10**6)
    huge = {"Retry-After": "9" * 4301}

    def limited(s: KnockServer, doc: dict[str, Any]) -> Any:
        if len(s.knocks) == 1:
            return jbody(429, {"error": "too many", "code": "knock_rate_limited"}, huge)
        return None

    srv.knock_answer = limited
    assert go(fake, *worker(server=srv.url)) == 130, fake.text
    assert "unexpected error" not in fake.err.getvalue()
    t = srv.knock_times
    assert len(t) >= 3, t
    assert 60.0 <= t[1] - t[0] <= 62.0, t


def test_claim_sent_but_unanswered_is_exit_1_and_says_a_token_may_have_been_issued(servers, cfg):
    """§4.5 ⑥ · P3 1라운드 MED: claim 을 보낸 뒤 답이 없다(연결이 끊김) 또는 503 이 아닌 5xx 다.
    서버가 토큰을 냈을 수 있으니 종료 1 과 「a token may have been issued」 안내(m5tc `--pair` 의
    `PAIR_NO_ANSWER` 와 같은 길), 저장 0 이다."""
    for answer in ("drop", jbody(500, {}), jbody(502, {"error": "bad gateway"})):
        fake = Fake()
        srv = servers(fake)
        srv.claim_answer = lambda s, doc, a=answer: a if "proof" in doc else None
        assert go(fake, *worker(server=srv.url)) == 1, (answer, fake.text)
        err = fake.err.getvalue()
        assert f"no answer to the claim from {srv.url} — {MAY_BE_ISSUED}" in err, (answer, err)
        assert "nothing was saved" not in err
        assert len(srv.proof_claims()) == 1
        assert files_under(cfg) == []


def test_claim_429_holds_the_server_for_retry_after_then_connects(servers, cfg):
    """§4.5 ⑥ · LF107: claim 이 429 와 `Retry-After: 20` 을 받는다. 기기는 끝나지 않고 그 서버로
    20초 동안 보내지 않으며, 그 뒤 다시 기다려 연결된다."""
    fake = Fake()
    srv = servers(fake)
    claimed_at: list[float] = []
    limited = {"error": "too many", "code": "knock_rate_limited"}

    def once_429(s: KnockServer, doc: dict[str, Any]) -> Any:
        if "proof" in doc and not claimed_at:
            claimed_at.append(fake.clock())
            return jbody(429, limited, {"Retry-After": "20"})
        return None

    srv.claim_answer = once_429
    assert go(fake, *worker(server=srv.url)) == 0, fake.text
    assert len(srv.proof_claims()) == 2
    after = [t for t in srv.knock_times if t > claimed_at[0]]
    assert after, srv.knock_times
    assert 20.0 <= after[0] - claimed_at[0] <= 22.0, (claimed_at, srv.knock_times)
    assert tomllib.loads((cfg / "worker.toml").read_text())["server"] == srv.url


def test_claim_503_pair_failed_keeps_the_device_waiting(servers, cfg):
    """§4.5 ⑥: claim 503 `pair_failed`(서버가 토큰을 저장하지 못하고 창을 닫았다)는 한 줄 뒤 계속
    기다린다. 관리자가 다시 열면 연결된다."""
    fake = Fake()
    srv = servers(fake)
    failed: list[bool] = []

    def once_503(s: KnockServer, doc: dict[str, Any]) -> Any:
        if "proof" in doc and not failed:
            failed.append(True)
            return jbody(503, {"error": "could not store the token", "code": "pair_failed"})
        return None

    srv.claim_answer = once_503
    assert go(fake, *worker(server=srv.url)) == 0, fake.text
    assert len(srv.proof_claims()) == 2
    err = fake.err.getvalue()
    assert (
        f"the coordinator at {srv.url} could not store the token and closed the window — "
        "still waiting"
    ) in err, err
    assert MAY_BE_ISSUED not in err


def test_a_claim_that_could_not_be_sent_keeps_the_device_waiting(monkeypatch, servers, cfg):
    """§4.5 ⑥: claim 을 보내기 전에 연결하지 못했다(요청이 나가지 않음) — 토큰은 없으니 한 줄 뒤
    계속 기다리고, 다음 ready 에서 연결된다."""
    skipped: list[bool] = []

    def wrap(post: Callable[..., kc.Reply]) -> Callable[..., kc.Reply]:
        def once_unsent(url: str, path: str, body: dict[str, Any], *a: Any) -> kc.Reply:
            if is_claim(path, body) and not skipped:
                skipped.append(True)
                return kc.Reply(0, None, sent=False)
            return post(url, path, body, *a)

        return once_unsent

    intercept(monkeypatch, wrap)
    fake = Fake()
    srv = servers(fake)
    assert go(fake, *worker(server=srv.url)) == 0, fake.text
    assert skipped == [True] and len(srv.proof_claims()) == 1
    err = fake.err.getvalue()
    assert f"cannot reach {srv.url} to claim the window — nothing was sent; still waiting" in err
    assert MAY_BE_ISSUED not in err


def interrupt_after_the_claim(monkeypatch) -> None:
    """claim 요청이 나가고 답을 받은 직후 Ctrl-C — 기기는 서버가 토큰을 냈는지 모른다."""

    def wrap(post: Callable[..., kc.Reply]) -> Callable[..., kc.Reply]:
        def then_ctrl_c(url: str, path: str, body: dict[str, Any], *a: Any) -> kc.Reply:
            got = post(url, path, body, *a)
            if is_claim(path, body):
                raise KeyboardInterrupt
            return got

        return then_ctrl_c

    intercept(monkeypatch, wrap)


def test_ctrl_c_during_the_claim_is_130_and_says_a_token_may_have_been_issued(
    monkeypatch, servers, cfg
):
    """§4.5 ⑥ · LF79: claim 중 Ctrl-C 는 종료 130, 아무것도 쓰지 않고, 토큰이 발급됐을 수 있다고
    말한다(`--pair` 의 교환 중 Ctrl-C 와 같은 안내)."""
    interrupt_after_the_claim(monkeypatch)
    fake = Fake()
    srv = servers(fake)
    assert go(fake, *worker(server=srv.url)) == 130, fake.text
    assert INTERRUPTED_MAY_BE_ISSUED in fake.err.getvalue(), fake.err.getvalue()
    assert len(srv.proof_claims()) == 1
    assert files_under(cfg) == []


def test_ctrl_c_during_the_claim_after_a_replan_still_says_a_token_may_have_been_issued(
    monkeypatch, servers, cfg
):
    """§4.5 ⑤ ⑥ · P3 1라운드 MED: `--role worker` 기기를 관리자가 client 로 열어 기기가 다시
    계획한 뒤 claim 중 Ctrl-C — 종료 130, 쓴 것 0, 그리고 같은 안내다. 경계가 다시 계획하기 전의
    계획을 보면 이 안내가 사라진다."""
    interrupt_after_the_claim(monkeypatch)
    fake = Fake()
    srv = servers(fake, kind="client")
    assert go(fake, *worker(server=srv.url)) == 130, fake.text
    err = fake.err.getvalue()
    assert "the coordinator chose client for this machine (you asked for worker)" in err, err
    assert INTERRUPTED_MAY_BE_ISSUED in err, err
    assert len(srv.proof_claims()) == 1
    assert files_under(cfg) == []


def test_lan_mode_warns_about_a_plain_url_before_its_first_knock(monkeypatch, servers, cfg):
    """§4.5 ② · F38 · P3 1라운드 LOW: LAN 모드에서 찾은 코디네이터의 평문 URL 경고는 그 URL 로
    기기 비밀을 실은 첫 신청을 보내기 **전에** 한 번 나온다(claim 직전이 아니라)."""
    events: list[tuple[str, str]] = []

    def warnings(urls: list[str]) -> list[str]:
        events.extend(("warn", u) for u in urls)
        return [f"plain text to {u}" for u in urls]

    monkeypatch.setattr(cli, "pair_url_warnings", warnings)
    fake = Fake(announcer=Announcer())
    srv = servers(fake, open_after=3)

    def knocked(s: KnockServer, doc: dict[str, Any]) -> Any:
        events.append(("knock", s.url))
        return None

    srv.knock_answer = knocked
    fake.world.discover = lambda: found_at(srv.url)
    assert go(fake, *worker()) == 0, fake.text
    assert events[0] == ("warn", srv.url), events
    assert events.count(("warn", srv.url)) == 1, events
    assert fake.err.getvalue().count(f"warning: plain text to {srv.url}") == 1


def test_lf64_a_client_knock_the_coordinator_opens_as_worker_writes_worker_toml_only(servers, cfg):
    """LF64(거꾸로): `--role client --knock` 기기를 관리자가 worker 로 연다. 기기는 claim 전에
    worker 로 다시 계획해 창의 풀 · 이름으로 `worker.toml` 만 쓴다. `client.toml` 은 없다."""
    fake = Fake()
    srv = servers(fake, kind="worker", pool="lin", name="build-07")
    assert go(fake, *client("--label", LABEL, server=srv.url)) == 0, fake.text
    assert (cfg / "worker.toml").is_file()
    assert not (cfg / "client.toml").exists()
    doc = tomllib.loads((cfg / "worker.toml").read_text(encoding="utf-8"))
    assert (doc["server"], doc["pool"], doc["name"]) == (srv.url, "lin", "build-07")
    assert doc["token"] == srv.coord.token
    err = fake.err.getvalue()
    assert "the coordinator chose worker for this machine (you asked for client)" in err, err
    assert len(srv.proof_claims()) == 1


# ════════════════════════════════════════════════════════════════════════════
# P5 1라운드 엣지 감사 GAP(대기 중 생긴 파일 · 죽은 알림 · SIGTERM · SIGHUP · 시험 잠금)
# ════════════════════════════════════════════════════════════════════════════

THEIRS = 'server = "http://theirs:8787"\ntoken = "kept"\n'
UNSAVED = (
    "issued as 'build-01' but not saved — on the coordinator: rcm token revoke build-01, then "
    "open a new window"
)
NO_LONGER = "no longer announcing on this network: "


def at(clock: Clock, when: float, do: Callable[[], None]) -> Callable[[float], None]:
    """시계를 미는 잠 — 시계가 `when` 을 처음 넘는 잠 뒤에 `do` 를 한 번 부른다."""
    done: list[bool] = []

    def sleep(seconds: float) -> None:
        clock.sleep(seconds)
        if clock.t >= when and not done:
            done.append(True)
            do()

    return sleep


def put_theirs(cfg: Path, name: str = "worker.toml") -> Callable[[], None]:
    def put() -> None:
        cfg.mkdir(parents=True, exist_ok=True)
        (cfg / name).write_text(THEIRS)

    return put


def test_p5_gap1_a_config_that_appears_while_waiting_is_kept_and_no_claim_is_sent(servers, cfg):
    """P5 1라운드 GAP 1(a): 시작 때 없던 `worker.toml` 이 60분 대기 중에 생긴다(사용자 · 다른
    `rcm setup`). ready 를 검증한 뒤 claim **전에** 다시 보고, `--force` 가 없으면 claim 0 ·
    종료 2 · 그 파일 그대로다. 토큰은 나가지 않았다. `--force config` 면 claim 하고 바꾼다."""
    clock = Clock()
    fake = Fake(clock)
    srv = servers(fake, open_after=5)
    fake.world.sleep = at(clock, 4.0, put_theirs(cfg))
    assert go(fake, *worker(server=srv.url)) == 2, fake.text
    assert srv.claims == []
    assert (cfg / "worker.toml").read_text() == THEIRS
    err = fake.err.getvalue()
    assert (
        f"{cfg / 'worker.toml'} appeared while this machine was waiting — run again with --force "
        "config, or move that file away (no claim was sent; nothing was written)"
    ) in err, err
    assert MAY_BE_ISSUED not in err

    (cfg / "worker.toml").unlink()
    clock2 = Clock()
    fake2 = Fake(clock2)
    srv2 = servers(fake2, open_after=5)
    fake2.world.sleep = at(clock2, 4.0, put_theirs(cfg))
    assert go(fake2, *worker("--force", "config", server=srv2.url)) == 0, fake2.text
    assert tomllib.loads((cfg / "worker.toml").read_text())["token"] == srv2.coord.token


def test_p5_gap1_two_runs_on_one_path_the_later_one_does_not_claim(servers, cfg):
    """P5 1라운드 GAP 1: 같은 `worker.toml` 을 노리는 `rcm setup --knock` 둘이 같이 기다린다.
    먼저 연결된 쪽(A)이 쓰고, 뒤에 ready 를 받은 쪽(B)은 claim 하지 않고 종료 2 다. A 의 토큰이
    든 파일은 그대로다."""
    clock_b = Clock()
    fake_b = Fake(clock_b)
    srv_b = servers(fake_b, open_after=5)
    fake_a = Fake()
    srv_a = servers(fake_a, name="build-01")
    first: list[int] = []

    def run_a() -> None:
        first.append(go(fake_a, *worker(server=srv_a.url)))

    fake_b.world.sleep = at(clock_b, 4.0, run_a)
    assert go(fake_b, *worker(server=srv_b.url)) == 2, fake_b.text
    assert first == [0], fake_a.text
    assert srv_b.claims == [] and len(srv_a.proof_claims()) == 1
    doc = tomllib.loads((cfg / "worker.toml").read_text())
    assert (doc["server"], doc["token"]) == (srv_a.url, srv_a.coord.token)
    assert "appeared while this machine was waiting" in fake_b.err.getvalue()


def test_p5_gap1_a_config_that_appears_after_the_claim_is_not_replaced(monkeypatch, servers, cfg):
    """P5 1라운드 GAP 1(b): claim 이 토큰을 받은 뒤 · 쓰기 전에 그 파일이 생긴다. 쓰지 않고
    종료 1, 그 파일 그대로, 받은 토큰의 이름으로 폐기하라고 말한다(`_unsaved` 길)."""

    def wrap(post: Callable[..., kc.Reply]) -> Callable[..., kc.Reply]:
        def then_put(url: str, path: str, body: dict[str, Any], *a: Any) -> kc.Reply:
            got = post(url, path, body, *a)
            if is_claim(path, body):
                put_theirs(cfg)()
            return got

        return then_put

    intercept(monkeypatch, wrap)
    fake = Fake()
    srv = servers(fake)
    assert go(fake, *worker(server=srv.url)) == 1, fake.text
    assert (cfg / "worker.toml").read_text() == THEIRS
    err = fake.err.getvalue()
    assert f"{cfg / 'worker.toml'} appeared after the claim — it was not replaced" in err, err
    assert UNSAVED in err, err
    assert len(srv.proof_claims()) == 1


def test_p5_gap1_a_config_that_appears_during_the_write_is_not_replaced(monkeypatch, servers, cfg):
    """P5 1라운드 GAP 1(b) 의 좁은 틈: 쓰기 직전 검사를 지난 뒤, 임시 파일을 쓰는 사이에 그
    파일이 생긴다. 이름 바꾸기가 아니라 「없을 때만 만드는」 링크라서 덮지 않는다 — 종료 1, 그
    파일 그대로, 임시 파일은 남지 않고, 폐기 안내다."""
    real_fsync = os.fsync

    def fsync_then_put(fd: int) -> None:
        real_fsync(fd)
        if not (cfg / "worker.toml").exists():
            put_theirs(cfg)()

    monkeypatch.setattr(os, "fsync", fsync_then_put)
    fake = Fake()
    srv = servers(fake)
    assert go(fake, *worker(server=srv.url)) == 1, fake.text
    assert (cfg / "worker.toml").read_text() == THEIRS
    assert files_under(cfg) == ["worker.toml"]
    assert UNSAVED in fake.err.getvalue(), fake.err.getvalue()


def kill_first_announcement(announcer: Announcer) -> Callable[[], None]:
    """첫 응답기의 소켓이 죽는다(망이 바뀜) — 그 스레드가 끝날 때까지 기다려 시험이 흔들리지
    않게 한다."""

    def kill() -> None:
        announcer.sock.kill()
        thread = announcer.made[0]._thread
        assert thread is not None
        thread.join(5)
        assert not thread.is_alive()

    return kill


def test_p5_gap2_a_dead_announcement_is_restarted_once_then_reported(servers, cfg):
    """P5 1라운드 GAP 2: LAN 모드에서 기다리는 중 알림 소켓이 죽는다(망이 바뀜). 기기는 한 번
    다시 시작해 보고, 그것도 안 되면(망이 내려감) stderr 에 한 줄을 한 번 내고 찾은 코디네이터에
    계속 신청한다 — 연결되면 종료 0 이다. 그 뒤로 다시 시작하지 않는다."""
    announcer = Announcer(later=(Unopenable(OSError(errno.ENETDOWN, "Network is down")),))
    clock = Clock()
    fake = Fake(clock, announcer=announcer)
    srv = servers(fake, open_after=30)
    fake.world.discover = lambda: found_at(srv.url)
    fake.world.sleep = at(clock, 10.0, kill_first_announcement(announcer))
    assert go(fake, *worker()) == 0, fake.text
    err = fake.err.getvalue()
    lines = [x for x in err.splitlines() if x.startswith(NO_LONGER)]
    assert lines == [
        f"{NO_LONGER}ENETDOWN — still asking any coordinator found here; or stop and run again "
        "with --server <URL>"
    ], err
    assert len(announcer.made) == 2
    assert len(srv.proof_claims()) == 1


def test_p5_gap2_a_dead_announcement_that_restarts_keeps_announcing(servers, cfg):
    """P5 1라운드 GAP 2: 죽은 알림을 다시 시작해 되면 한 줄로 알리고 계속 알린다. 끝날 때
    goodbye 는 새 소켓으로 나간다."""
    announcer = Announcer(later=(None,))
    clock = Clock()
    fake = Fake(clock, announcer=announcer)
    srv = servers(fake, open_after=30)
    fake.world.discover = lambda: found_at(srv.url)
    fake.world.sleep = at(clock, 10.0, kill_first_announcement(announcer))
    assert go(fake, *worker()) == 0, fake.text
    err = fake.err.getvalue()
    assert NO_LONGER not in err, err
    assert err.count("the announcement on this network stopped (") == 1, err
    assert "— started it again" in err
    assert len(announcer.made) == 2
    second = announcer.socks[1].sent
    assert goodbyes(second) == [second[-1]]


def test_p5_gap2_a_send_error_at_start_that_is_not_blocked_is_the_same_rule(servers, cfg):
    """P5 1라운드 GAP 2: 시작 때 첫 송신이 `BLOCKED_CODES` 가 아닌 오류(`EADDRNOTAVAIL`)로
    실패한다. 종료 1 이 아니라 한 번 다시 시작해 보고, 안 되면 그 줄을 한 번 내고 「waiting」 줄은
    「announcing」 이라고 하지 않는다. 찾은 코디네이터로는 연결된다."""
    assert "EADDRNOTAVAIL" not in BLOCKED_CODES
    announcer = Announcer(OSError(errno.EADDRNOTAVAIL, "Can't assign requested address"))
    fake = Fake(announcer=announcer)
    srv = servers(fake, open_after=3)
    fake.world.discover = lambda: found_at(srv.url)
    assert go(fake, *worker()) == 0, fake.text
    err = fake.err.getvalue()
    assert err.count(f"{NO_LONGER}EADDRNOTAVAIL — ") == 1, err
    assert f"{WAITING} — announcing on this network" not in err, err
    lan_only = f"{WAITING} — asking the coordinators found on this network (not announcing)"
    assert lan_only in err, err
    assert len(announcer.made) == 2


def raise_at(clock: Clock, when: float, sig: int) -> Callable[[float], None]:
    return at(clock, when, lambda: signal.raise_signal(sig))


class Outside:
    """시험 밖의 신호 처리기 — setup 이 제 것을 걸었다가 돌려놓는지 본다. 이것이 불리면 setup 이
    그 신호를 받지 못한 것이다."""

    def __init__(self, sig: int):
        self.sig = sig
        self.reached: list[int] = []

    def __call__(self, signum: int, frame: Any) -> None:
        self.reached.append(signum)

    def __enter__(self) -> Outside:
        self.before = signal.signal(self.sig, self)
        return self

    def __exit__(self, *exc: Any) -> None:
        signal.signal(self.sig, self.before)


def test_p5_gap3_sigterm_while_waiting_is_like_ctrl_c(servers, cfg):
    """P5 1라운드 GAP 3: 기다리는 동안 SIGTERM(`kill` · 서비스 관리자)을 받으면 Ctrl-C 와 같다 —
    goodbye, 종료 130, 쓴 것 0. 처리기는 기다림 안에서만이고 끝나면 원래 것으로 돌아간다."""
    with Outside(signal.SIGTERM) as outside:
        announcer = Announcer()
        clock = Clock()
        fake = Fake(clock, announcer=announcer)
        srv = servers(fake, open_after=10**6)
        fake.world.discover = lambda: found_at(srv.url)
        fake.world.sleep = raise_at(clock, 6.0, signal.SIGTERM)
        code = go(fake, *worker())
        after = signal.getsignal(signal.SIGTERM)
    assert code == 130, fake.text
    assert "interrupted — nothing was written" in fake.err.getvalue()
    assert goodbyes(announcer.packets()) == [announcer.packets()[-1]]
    assert files_under(cfg) == []
    assert outside.reached == [] and after is outside


def test_p5_gap3_sighup_during_the_claim_says_a_token_may_have_been_issued(
    monkeypatch, servers, cfg
):
    """P5 1라운드 GAP 3: 터미널이 닫혀(SIGHUP) claim 을 보낸 직후 멈춘다 — 종료 130, 쓴 것 0,
    「a token may have been issued」 안내(Ctrl-C 와 같다)."""

    def wrap(post: Callable[..., kc.Reply]) -> Callable[..., kc.Reply]:
        def then_hup(url: str, path: str, body: dict[str, Any], *a: Any) -> kc.Reply:
            got = post(url, path, body, *a)
            if is_claim(path, body):
                signal.raise_signal(signal.SIGHUP)
            return got

        return then_hup

    intercept(monkeypatch, wrap)
    with Outside(signal.SIGHUP) as outside:
        fake = Fake()
        srv = servers(fake)
        code = go(fake, *worker(server=srv.url))
        after = signal.getsignal(signal.SIGHUP)
    assert code == 130, fake.text
    assert INTERRUPTED_MAY_BE_ISSUED in fake.err.getvalue(), fake.err.getvalue()
    assert files_under(cfg) == []
    assert outside.reached == [] and after is outside


def test_p5_gap3_sigterm_during_the_goodbye_after_a_claim_names_the_token(
    monkeypatch, servers, cfg
):
    """P5 1라운드 GAP 3: claim 이 토큰을 받은 뒤 goodbye 를 보내는 사이에 SIGTERM — 종료 130,
    쓴 것 0. 토큰은 발급됐으니 그 이름으로 폐기하라고 말한다."""
    real_stop = kc.stop_announcing

    def stop_then_term(responder: Any) -> None:
        real_stop(responder)
        signal.raise_signal(signal.SIGTERM)

    monkeypatch.setattr(kc, "stop_announcing", stop_then_term)
    with Outside(signal.SIGTERM) as outside:
        fake = Fake(announcer=Announcer())
        srv = servers(fake)
        fake.world.discover = lambda: found_at(srv.url)
        code = go(fake, *worker())
    assert code == 130, fake.text
    err = fake.err.getvalue()
    assert f"interrupted — nothing was written; {UNSAVED}" in err, err
    assert files_under(cfg) == []
    assert outside.reached == []


def test_p5_gap3_an_ignored_sighup_stays_ignored(servers, cfg):
    """P5 1라운드 GAP 3: `nohup` 처럼 SIGHUP 을 무시하게 띄웠으면 기다리는 동안에도 그대로다."""
    seen: list[Any] = []
    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        clock = Clock()
        fake = Fake(clock)
        srv = servers(fake, open_after=3)
        fake.world.sleep = at(clock, 1.0, lambda: seen.append(signal.getsignal(signal.SIGHUP)))
        assert go(fake, *worker(server=srv.url)) == 0, fake.text
    finally:
        signal.signal(signal.SIGHUP, before)
    assert seen == [signal.SIG_IGN]


@pytest.mark.skipif(
    getattr(os, "geteuid", lambda: 1)() == 0, reason="root writes into a read-only folder"
)
def test_p5_gap4_an_unwritable_config_folder_names_the_token_to_revoke(servers, cfg):
    """P5 1라운드 GAP 4(시험 잠금): 설정 폴더를 쓸 수 없다. claim 이 토큰을 받은 뒤 쓰기가
    실패한다 — 종료 1, 파일 0(임시 파일도), 그 토큰의 이름으로 폐기하라는 안내."""
    cfg.mkdir(parents=True)
    cfg.chmod(0o500)
    try:
        fake = Fake()
        srv = servers(fake)
        code = go(fake, *worker(server=srv.url))
    finally:
        cfg.chmod(0o700)
    assert code == 1, fake.text
    err = fake.err.getvalue()
    assert f"cannot write {cfg / 'worker.toml'}: " in err, err
    assert UNSAVED in err, err
    assert files_under(cfg) == []
    assert len(srv.proof_claims()) == 1


def test_p5_gap4_a_closed_stdout_stops_before_any_knock(servers, cfg):
    """P5 1라운드 GAP 4: stdout 이 닫혀 코드를 보일 수 없다 — 아무도 이 기기를 연결할 수 없으니
    신청 · 알림 전에 종료 1 이고 그 까닭을 말한다. 기기 비밀은 나가지 않았다."""
    announcer = Announcer()
    fake = Fake(announcer=announcer)
    srv = servers(fake)
    fake.world.discover = lambda: found_at(srv.url)
    fake.out.close()
    assert go(fake, *worker()) == 1
    err = fake.err.getvalue()
    assert "cannot show the code on stdout (" in err, err
    assert ") — nothing was sent; nothing was written" in err, err
    assert srv.knocks == [] and announcer.made == []
    assert files_under(cfg) == []


# ── P6 확인 지적(batch-4) ─────────────────────────────────────────────────────


def no_hard_links(monkeypatch, cfg: Path, *, then: Callable[[], None] | None = None) -> list[str]:
    """하드 링크를 못 만드는 파일 시스템(FAT · 일부 네트워크 드라이브) — 설정 자리로의 `os.link` 는
    `EPERM` 이다. `then` 이 있으면 그 실패 직전에 부른다(검사와 폴백 사이에 파일이 생긴다)."""
    real_link = os.link
    tried: list[str] = []

    def link(src: Any, dst: Any, *a: Any, **kw: Any) -> None:
        if Path(dst).parent != cfg:
            real_link(src, dst, *a, **kw)
            return
        tried.append(str(dst))
        if then is not None:
            then()
        raise PermissionError(errno.EPERM, os.strerror(errno.EPERM), str(dst))

    monkeypatch.setattr(os, "link", link)
    return tried


def test_p6_med1_without_hard_links_a_file_that_appeared_is_not_replaced(monkeypatch, servers, cfg):
    """P6 MED 1(a): 하드 링크가 없는 파일 시스템에서 링크가 `EPERM` 이고, 그 사이 설정 파일이
    생겼다. 폴백은 있는지 보고 `FileExistsError` 로 멈춘다 — 종료 1, 그 파일 그대로, 임시 파일
    없음, 받은 토큰의 이름으로 폐기하라는 안내."""
    tried = no_hard_links(monkeypatch, cfg, then=put_theirs(cfg))
    fake = Fake()
    srv = servers(fake)
    assert go(fake, *worker(server=srv.url)) == 1, fake.text
    assert tried == [str(cfg / "worker.toml")]
    assert (cfg / "worker.toml").read_text() == THEIRS
    assert files_under(cfg) == ["worker.toml"]
    err = fake.err.getvalue()
    assert f"cannot write {cfg / 'worker.toml'}: " in err, err
    assert UNSAVED in err, err
    assert len(srv.proof_claims()) == 1


def test_p6_med1_without_hard_links_the_config_is_still_written(monkeypatch, servers, cfg):
    """P6 MED 1(b): 하드 링크가 없는 파일 시스템이고 그 자리는 비어 있다 — 폴백이 이름 바꾸기로
    쓴다. 종료 0, 설정 폴더에 받은 토큰이 든 `worker.toml` 하나(임시 파일 없음), 0600."""
    tried = no_hard_links(monkeypatch, cfg)
    fake = Fake()
    srv = servers(fake)
    assert go(fake, *worker(server=srv.url)) == 0, fake.text
    assert tried == [str(cfg / "worker.toml")]
    assert [p for p in files_under(cfg) if "/" not in p] == ["worker.toml"]
    doc = tomllib.loads((cfg / "worker.toml").read_text())
    assert (doc["server"], doc["token"]) == (srv.url, srv.coord.token)
    assert (cfg / "worker.toml").stat().st_mode & 0o777 == 0o600


def test_p6_low2_a_failing_warning_line_is_not_called_a_closed_stdout(
    tmp_path, monkeypatch, servers, cfg
):
    """P6 LOW 2: 코드는 stdout 에 보였고, stderr 쪽 경고 줄(WSL)을 내다가 오류가 났다. 그것을
    「cannot show the code on stdout」 이라 부르지 않는다 — 경계의 원래 길(예상 못 한 오류,
    종료 1)로 가고, 아무것도 신청하지 않았다."""
    proc = tmp_path / "proc-version"
    proc.write_text("Linux version 5.15.153.1-microsoft-standard-WSL2\n", encoding="utf-8")
    monkeypatch.setattr(cli, "PROC_VERSION", proc)
    real_say = setup._say

    def say(world: setup.World, line: str) -> None:
        if cli.WSL_MULTICAST_HINT in line:
            raise OSError(errno.EIO, "stderr broke")
        real_say(world, line)

    monkeypatch.setattr(setup, "_say", say)
    announcer = Announcer()
    fake = Fake(announcer=announcer)
    srv = servers(fake)
    fake.world.discover = lambda: found_at(srv.url)
    assert go(fake, *worker()) == 1, fake.text
    assert fake.code() is not None
    err = fake.err.getvalue()
    assert "cannot show the code on stdout" not in err, err
    assert "rcm: setup stopped on an unexpected error (" in err, err
    assert "stderr broke" in err, err
    assert srv.knocks == [] and announcer.made == []
    assert files_under(cfg) == []


def test_rp163_a_knock_re_pair_keeps_implementation_and_rust_binary(servers, cfg):
    """# RP163: `--knock --force config` 도 옛 `worker.toml` 의 `implementation` · `rust_binary` 를
    새 파일에 옮긴다(`--pair` 와 같은 `_paired_config` 길)."""
    cfg.mkdir(parents=True)
    (cfg / "worker.toml").write_text(
        'server = "http://x:1"\ntoken = "old"\n'
        'implementation = "rust"\nrust_binary = "/opt/rcm-test/bin/helper-worker"\n'
    )
    fake = Fake()
    srv = servers(fake, pool="lin")
    assert go(fake, *worker("--force", "config", server=srv.url)) == 0, fake.text
    doc = tomllib.loads((cfg / "worker.toml").read_text(encoding="utf-8"))
    assert doc["implementation"] == "rust", doc
    assert doc["rust_binary"] == "/opt/rcm-test/bin/helper-worker", doc
    assert doc["token"] == srv.coord.token
