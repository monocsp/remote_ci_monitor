"""M5w PR2: 기기 쪽 knock 의 부품(`knock_client` · `core/setup` 의 순수 판정, docs/m5w-workplan.md
§4.5 · §4.2).

`rcm setup --knock` 의 흐름 전체는 `tests/test_setup_knock.py` 가 본다. 여기서는 HTTP 한 번
(리디렉트 · 한도 · 연결 실패), 기기 비밀과 코드 만들기, 신청 고리의 상한과 경고 간격, 순수
판정을 따로 잠근다. HTTP 는 루프백의 `Recorder` 뿐이고 시간은 손으로 민다.
"""

from __future__ import annotations

import socket
from typing import Any

import pytest

from remote_ci_monitor import knock_client as kc
from remote_ci_monitor.core import knock as ck
from remote_ci_monitor.core import pairing as cp
from remote_ci_monitor.core import setup as core
from remote_ci_monitor.core.mdns import Found
from test_pairing_client import Recorder, jbody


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


def closed_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


class Stop(BaseException):
    """신청 고리를 시험이 끊는다."""


class Clock:
    def __init__(self, stop_at: float):
        self.t = 0.0
        self.stop_at = stop_at

    def __call__(self) -> float:
        return self.t

    def sleep(self, seconds: float) -> None:
        assert seconds >= 0
        self.t += seconds
        if self.t >= self.stop_at:
            raise Stop


def device(role: str = "worker") -> kc.Device:
    return kc.new_device(host_name="build-01", os_name="macos", version="0.15.0", role=role)


# ── HTTP 한 번 ───────────────────────────────────────────────────────────────


def test_lf73_post_json_does_not_follow_a_redirect(rec, other):
    """LF73: 3xx 는 따라가지 않는다 — 답은 그 3xx 이고 다른 호스트로 간 요청은 0 이다."""
    rec.routes[("POST", "/pair/knock")] = lambda r, s: jbody(
        302, {"error": "moved"}, {"Location": other.url + "/pair/knock"}
    )
    reply = kc.post_json(rec.url, "/pair/knock", {"v": 1}, Clock(1e9), 10.0)
    assert reply.status == 302 and reply.sent
    assert other.seen == []
    assert rec.paths() == ["POST /pair/knock"]


def test_post_json_reads_at_most_4096_bytes_and_carries_retry_after(rec):
    """§4.2: 응답은 4096 바이트 안에서만 읽는다(넘으면 본문 없음). 429 의 `Retry-After` 를
    넘긴다."""
    rec.routes[("POST", "/pair/knock")] = lambda r, s: jbody(200, {"pad": "x" * 5000})
    assert kc.post_json(rec.url, "/pair/knock", {}, Clock(1e9), 10.0).doc is None
    rec.routes[("POST", "/pair/knock")] = lambda r, s: jbody(
        429, {"code": "knock_rate_limited"}, {"Retry-After": "10"}
    )
    reply = kc.post_json(rec.url, "/pair/knock", {}, Clock(1e9), 10.0)
    assert (reply.status, reply.retry_after) == (429, "10")
    assert reply.doc == {"code": "knock_rate_limited"}


def test_post_json_to_a_closed_port_says_nothing_was_sent():
    """연결하지 못했으면 `sent` 가 거짓이다 — claim 이 「발급됐을 수 있다」 와 가른다."""
    reply = kc.post_json(f"http://127.0.0.1:{closed_port()}", "/pair/knock", {}, Clock(1e9), 5.0)
    assert (reply.status, reply.sent) == (0, False)


def test_post_json_sends_the_body_as_json_without_a_token(rec):
    rec.routes[("POST", "/pair/knock")] = lambda r, s: jbody(200, {"v": 1, "state": "waiting"})
    kc.post_json(rec.url, "/pair/knock", {"v": 1, "a": "b"}, Clock(1e9), 10.0)
    assert len(rec.seen) == 1
    seen = rec.seen[0]
    assert seen.body == b'{"v": 1, "a": "b"}'
    assert seen.headers.get("Content-Type") == "application/json"
    assert rec.with_authorization() == []


# ── 기기 ─────────────────────────────────────────────────────────────────────


def test_new_device_makes_a_secret_its_knock_id_and_a_code_key():
    """§4.2: 기기 비밀은 소문자 hex 64자, knock id 는 그 파생, 코드는 10자 base32 이고 코드 키는
    그 코드의 scrypt 다. 실행마다 새것이다."""
    d = device()
    assert cp.HEX64_RE.fullmatch(d.secret)
    assert d.knock_id == ck.knock_id_of(d.secret)
    assert d.short == d.knock_id[:6]
    assert cp.pair_code_shape_ok(d.code)
    assert d.code_key == cp.pair_code_key(d.code)
    again = device()
    assert again.secret != d.secret and again.code != d.code


def test_device_repr_hides_the_secret_the_code_and_the_key():
    d = device()
    shown = repr(d)
    assert d.knock_id in shown
    assert d.secret not in shown and d.code not in shown and d.code_key.hex() not in shown


def test_the_lan_cap_is_the_paired_auto_cap():
    """F23: LAN 모드는 찾은 코디네이터 최대 8개 — 짝지은 `auto` 의 후보 상한과 같다."""
    from remote_ci_monitor.remote_worker import PAIR_DISCOVERY_MAX

    assert kc.KNOCK_DISCOVERY_MAX == PAIR_DISCOVERY_MAX == 8


# ── 신청 고리 ────────────────────────────────────────────────────────────────


def waiter(clock: Clock, post: Any, *, server: str | None = None, found: Any = list) -> Any:
    said: list[tuple[float, str]] = []
    w = kc.Waiter(
        device(),
        server=server,
        say=lambda line: said.append((clock(), line)),
        clock=clock,
        sleep=clock.sleep,
        discover=found,
        post=post,
    )
    return w, said


def test_lan_mode_asks_at_most_8_coordinators():
    """F23 · T21: 찾은 코디네이터가 열이어도 신청은 여덟 곳에만 간다."""
    urls = [f"http://192.0.2.{i}:8787" for i in range(1, 11)]
    found = [
        Found(f"c{i}", f"c{i}.local.", 8787, (f"192.0.2.{i + 1}",), "0.15.0") for i in range(10)
    ]
    asked: list[str] = []

    def post(url: str, path: str, body: dict[str, Any], clock: Any, deadline: float) -> kc.Reply:
        asked.append(url)
        return kc.Reply(200, {"v": 1, "state": "waiting"})

    clock = Clock(1.0)
    w, said = waiter(clock, post, found=lambda: found)
    with pytest.raises(Stop):
        w.wait_ready()
    assert asked == urls[:8]
    line = "found 8 coordinator(s) on this network: " + ", ".join(urls[:8])
    assert line in [s for _, s in said]


def test_connection_failures_warn_once_per_600_seconds_and_keep_trying():
    """§4.5 ④: 연결 실패는 다시 시도하고 경고는 URL 마다 600초에 한 번이다."""
    calls: list[float] = []
    clock = Clock(1300.0)

    def post(url: str, path: str, body: dict[str, Any], c: Any, deadline: float) -> kc.Reply:
        calls.append(clock())
        return kc.Reply(0, None, sent=False)

    w, said = waiter(clock, post, server="http://192.0.2.7:8787")
    with pytest.raises(Stop):
        w.wait_ready()
    warns = [t for t, line in said if line.startswith("no answer from http://192.0.2.7:8787")]
    assert warns == [0.0, 600.0, 1200.0], said
    assert len(calls) == 650  # 2초마다 계속 묻는다


def test_a_5xx_is_retried_not_the_end():
    """결정 412: 5xx 는 종료가 아니라 다시 시도다."""
    clock = Clock(10.0)
    answers = iter([kc.Reply(503, {"code": "busy"})] * 3)

    def post(url: str, path: str, body: dict[str, Any], c: Any, deadline: float) -> kc.Reply:
        return next(answers, kc.Reply(200, {"v": 1, "state": "waiting"}))

    w, _ = waiter(clock, post, server="http://192.0.2.7:8787")
    with pytest.raises(Stop):
        w.wait_ready()


# ── 순수 판정(core/setup.py) ─────────────────────────────────────────────────


def test_retry_after_seconds_defaults_to_10_and_caps_at_60():
    """§4.2: `Retry-After` 가 없거나 깨지면 10초, 최대 60초."""
    assert core.retry_after_seconds("10") == 10.0
    assert core.retry_after_seconds("3") == 3.0
    assert core.retry_after_seconds("600") == 60.0
    for broken in (None, "", "soon", "-1", "1.5", "Wed, 21 Oct 2015 07:28:00 GMT", "１０"):
        assert core.retry_after_seconds(broken) == 10.0, broken


def test_lf107_a_huge_retry_after_is_the_cap_not_a_crash():
    """LF107 · P3 1라운드 MED: 위장 응답기가 4301자리 `Retry-After` 를 준다. 파이썬의 `int()` 는
    4300자리를 넘는 문자열에 `ValueError` 를 낸다. 숫자 길이를 먼저 보고, 긴 숫자는 상한 60초다.
    앞의 0 은 길이에 세지 않는다."""
    assert core.retry_after_seconds("9" * 4301) == 60.0
    assert core.retry_after_seconds("1" + "0" * 7) == 60.0
    assert core.retry_after_seconds("0" * 4400 + "5") == 5.0
    assert core.retry_after_seconds("0" * 4400) == 0.0


def test_knock_os_names_the_platform():
    assert core.knock_os("darwin", False) == "macos"
    assert core.knock_os("linux", False) == "linux"
    assert core.knock_os("linux", True) == "wsl"
    assert core.knock_os("freebsd14", False) == "other"


def test_knock_version_fits_the_wire_shape():
    """§4.2 `version`: `^[0-9A-Za-z.+-]{1,32}$` 에 맞춘다 — 개발 판도 신청이 거절되지 않게."""
    assert core.knock_version("0.14.2") == "0.14.2"
    assert core.knock_version("0.15.0.dev3+g1a2b3c4") == "0.15.0.dev3+g1a2b3c4"
    long = core.knock_version("1.0.0+" + "a" * 60)
    assert len(long) == 32 and ck.version_ok(long)
    assert core.knock_version("0.1 beta_2") == "0.1beta2"
    assert core.knock_version("") == "0"
    assert core.knock_version("한글") == "0"


def test_knock_problem_names_the_usage_errors():
    assert core.knock_problem("worker", pair=False, knock=True) is None
    assert core.knock_problem("client", pair=False, knock=True) is None
    assert core.knock_problem(None, pair=False, knock=True) is None
    assert core.knock_problem("coordinator", pair=False, knock=False) is None
    assert core.knock_problem("worker", pair=True, knock=True) == (
        "--knock and --pair do not go together — pick one"
    )
    for role in ("coordinator", "coordinator-worker"):
        assert core.knock_problem(role, pair=False, knock=True) == (
            "--knock is for --role worker or --role client"
        )


def test_the_knock_flag_is_in_the_shared_setup_parser():
    """F28: `--knock` 은 setup 과 운영 보호 훅이 함께 쓰는 정의에 있다."""
    assert core.parse_args(["--role", "worker", "--knock"]).knock is True
    assert core.parse_args(["--role", "worker"]).knock is False


# ── 알림의 건강(P5 1라운드 GAP 2) ────────────────────────────────────────────


class Thread:
    def __init__(self, alive: bool = True):
        self.alive = alive

    def is_alive(self) -> bool:
        return self.alive


class Responder:
    """`KnockResponder` 대역 — 소켓 없이 `error` · 스레드 · 첫 송신 오류만 흉내 낸다."""

    def __init__(self, *, opens: bool = True, first: str | None = None, error: str | None = None):
        self.opens = opens
        self.first_send_error = first
        self.error = error
        self._thread: Thread | None = None
        self.stopped = 0

    def start(self) -> bool:
        if not self.opens:
            return False
        self._thread = Thread()
        return True

    def stop(self) -> None:
        self.stopped += 1


def announcement(*made: Responder) -> tuple[kc.Announcement, list[str], list[Responder]]:
    queue = list(made)
    used: list[Responder] = []
    said: list[str] = []

    def factory(knock_id: str, **kw: Any) -> Responder:
        r = queue.pop(0)
        used.append(r)
        return r

    a = kc.Announcement(device(), factory, platform="linux", say=said.append)
    return a, said, used


def test_p5_gap2_an_announcement_with_a_send_error_restarts_once_then_stops_for_good():
    """P5 1라운드 GAP 2: 응답기의 `error`(연속 송신 실패, `cannot send on this network: <errno>`)를
    `check` 가 본다. 한 번 다시 시작하고, 새것도 죽으면 그 errno 로 한 줄을 내고 그만둔다. 그 뒤의
    `check` 는 조용하다. 죽은 것마다 goodbye 를 해 본다."""
    first, second = Responder(), Responder()
    a, said, used = announcement(first, second)
    a.start()
    assert a.on and said == []
    a.check()
    assert said == [] and used == [first]
    first.error = "cannot send on this network: ENETDOWN"
    a.check()
    assert said == ["the announcement on this network stopped (ENETDOWN) — started it again"]
    assert a.on and a.responder is second and first.stopped == 1
    second.error = "cannot send on this network: EADDRNOTAVAIL"
    a.check()
    a.check()
    assert said[1:] == [
        "no longer announcing on this network: EADDRNOTAVAIL — still asking any coordinator found "
        "here; or stop and run again with --server <URL>"
    ]
    assert not a.on and a.lost == "EADDRNOTAVAIL" and second.stopped == 1
    assert used == [first, second]


def test_p5_gap2_a_dead_thread_and_a_restart_that_cannot_open_name_the_errno():
    """P5 1라운드 GAP 2: 응답기 스레드가 끝났다(받기 실패). 다시 시작이 소켓을 열지 못하면 그
    errno 이름(`[Errno N]` 에서)으로 말한다. `stop` 은 두 번 불려도 된다."""
    import errno

    first = Responder()
    broken = Responder(opens=False)
    broken.error = f"OSError: [Errno {errno.ENETDOWN}] Network is down"
    a, said, _ = announcement(first, broken)
    a.start()
    assert first._thread is not None
    first._thread.alive = False
    a.check()
    assert said == [
        "no longer announcing on this network: ENETDOWN — still asking any coordinator found "
        "here; or stop and run again with --server <URL>"
    ]
    a.stop()
    a.stop()
    assert kc.announce_trouble(first) == "its socket stopped receiving"
    assert kc.waiting_line(device(), None, announcing=False).endswith(
        "— asking the coordinators found on this network (not announcing)"
    )
