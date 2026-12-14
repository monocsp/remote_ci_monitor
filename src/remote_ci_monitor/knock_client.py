"""기기 쪽 knock(M5w · docs/m5w-workplan.md §4.5 · §4.2 · 결정 396 · 399 · 401 · 412 · 420 · 424).

`rcm setup --role worker|client --knock` 이 쓰는 I/O 다. 순서는 `setup.run` 이 쥐고, 여기는 그
가운데 기기만의 일을 한다.

- 기기(`new_device`): 실행마다 기기 비밀(`knock_secret`, hex 64자)과 그 파생 knock id, 코드와
  코드 키(scrypt 한 번)를 만든다. 기기 비밀 · 코드 · 코드 키는 어떤 출력 · 로그 · 파일에도 쓰지
  않는다. 기기 비밀은 `POST /pair/knock` · `POST /pair/knock/claim` 본문에만 실린다(결정 420).
- 알림(`Announcement` · `start_announcing` · `stop_announcing`): `--server` 가 없을 때만 PR1 의
  `KnockResponder` 로 `_rcm-knock._tcp` 를 알린다. 첫 송신이 Local Network 거부 등으로 막히면
  「waiting」 줄을 찍기 전에 멈춘다(§4.5 ③). 기다리는 동안 알림이 죽으면(망이 바뀜 · 소켓 오류)
  한 번 다시 시작하고, 안 되면 한 줄로 말하고 알리지 않는 채 계속 신청한다. 끝날 때는 언제나
  goodbye 를 보낸다.
- 신청 고리(`Waiter.wait_ready`): `--server` 면 그 URL 하나, 아니면 `discover()` 를 30초마다 다시
  불러 찾은 코디네이터 최대 8곳에 2초마다 신청한다. 429 는 `Retry-After` 동안 그 URL 을 쉰다.
  ready 증명이 자기 코드 키로 맞을 때만 돌려준다. 틀리면 그 창에 mismatch 를 한 번 보고하고 계속
  기다린다. 60분이 지나면 포기한다.
- claim(`Waiter.claim`): 기기 비밀과 코드 키 증명을 보내고, 응답 MAC 이 맞는 200 만 돌려준다.
  창이 닫혔으면(404) None 을 돌려주고, 그러면 setup 은 다시 기다린다.

HTTP 는 리디렉트를 따르지 않고(m5tc 309) 응답을 4096 바이트까지만 읽는다(`client` 의 hello 와
같은 오프너 · 같은 한도). 서버가 기기로 연결하는 길은 없다. 언제나 기기가 당겨 온다(결정 404).
"""

from __future__ import annotations

import errno
import http.client
import json
import re
import secrets
import urllib.error
import urllib.request
from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Any

from remote_ci_monitor.core import knock as ck
from remote_ci_monitor.core import pairing as cpair
from remote_ci_monitor.core.setup import retry_after_seconds

#: 한 서버에 신청하는 간격(초, §4.7 상수)
KNOCK_POLL_SECONDS = 2.0
#: LAN 모드에서 코디네이터를 다시 찾는 간격(초)
KNOCK_REDISCOVER_SECONDS = 30.0
#: 찾은 코디네이터가 0 인 동안 그 줄을 다시 내는 간격(초, 결정 424)
KNOCK_NONE_FOUND_EVERY_SECONDS = 120.0
#: 아무도 연결하지 않으면 포기하는 시간(분)
KNOCK_GIVE_UP_MINUTES = 60
#: 한 URL 의 연결 실패 경고를 다시 내는 간격(초, §4.5 ④)
KNOCK_WARN_EVERY_SECONDS = 600.0
#: LAN 모드에서 신청하는 코디네이터 수의 상한(`remote_worker.PAIR_DISCOVERY_MAX` 와 같다, F23 ·
#: T21). 무거운 모듈을 들여오지 않으려고 값을 따로 들고, 시험이 둘을 맞춘다
KNOCK_DISCOVERY_MAX = 8
#: 신청 하나의 연결 · 보내기 · 읽기 전체 시한(초) — hello 와 같다
KNOCK_REQUEST_DEADLINE_SECONDS = 10.0

#: 교환과 같은 고정 404(§4.2 「claim」) — 창이 닫혔거나 그 창이 이 기기의 것이 아니다
_NO_WINDOW = {"error": "no open pairing window for that code", "code": "no_pairing_window"}
_MAY_BE_ISSUED = (
    "a token may have been issued: on the coordinator check rcm token list (paired from) and "
    "revoke it"
)


class KnockStop(Exception):
    """기다림을 끝내는 실패. `usage` 면 종료 2, 아니면 종료 1 이다. 문장에는 비밀이 없다."""

    def __init__(self, message: str, *, usage: bool = False):
        super().__init__(message)
        self.usage = usage


class CodeNotShown(Exception):
    """stdout 에 기기 줄 · 코드 줄을 쓰지 못했다(닫힌 stdout · 끊긴 파이프). `__cause__` 가 그
    오류다. stderr 쪽 경고 줄의 오류는 이것이 아니다(P6 LOW 2)."""


@dataclass(frozen=True)
class Device:
    """이 실행의 기기. knock id 는 공개 이름표이고, 기기 비밀 · 코드 · 코드 키는 repr 에도 싣지
    않는다(예외 · 디버그 출력에 새지 않게)."""

    knock_id: str
    host_name: str
    os_name: str
    version: str
    role: str
    secret: str = field(repr=False)
    code: str = field(repr=False)
    code_key: bytes = field(repr=False)

    @property
    def short(self) -> str:
        """양쪽 화면의 표지 — knock id 의 앞 6자."""
        return ck.knock_short(self.knock_id)


def new_device(*, host_name: str, os_name: str, version: str, role: str) -> Device:
    """기기 비밀 · knock id · 코드 · 코드 키를 새로 만든다(§4.2, 실행마다 새것). 코드는 서버와 같은
    생성기(`pairing.new_code`)이고, 코드 키는 scrypt 한 번이다."""
    from remote_ci_monitor import pairing

    secret = secrets.token_hex(32)
    code = pairing.new_code()
    return Device(
        knock_id=ck.knock_id_of(secret),
        host_name=host_name,
        os_name=os_name,
        version=version,
        role=role,
        secret=secret,
        code=code,
        code_key=cpair.pair_code_key(code),
    )


# ── HTTP 한 번 ──────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Reply:
    """익명 POST 하나의 답. `status` 0 은 답을 받지 못했다는 뜻이고, 그때 `sent` 는 요청이 나갔을
    수 있는지다(연결하지 못했으면 거짓). `doc` 은 4096 바이트 안의 JSON 이 아니면 None 이다."""

    status: int
    doc: Any
    retry_after: str | None = None
    sent: bool = True


def post_json(
    url: str, path: str, body: dict[str, Any], clock: Callable[[], float], deadline: float
) -> Reply:
    """`POST <url><path>` 하나 — 익명(토큰 · nonce 헤더 없음), 리디렉트를 따르지 않고(309) 연결 ·
    보내기 · 머리 · 본문 모두 `deadline` 초 안이다. 답은 `PAIR_RESPONSE_MAX_BYTES` 까지만 읽는다.
    예외를 내지 않는다."""
    from remote_ci_monitor import __version__
    from remote_ci_monitor import client as rc
    from remote_ci_monitor.setup import _before_send

    data = json.dumps(body).encode()
    req = urllib.request.Request(
        url + path,
        data=data,
        method="POST",
        headers={
            "User-Agent": f"rcm/{__version__}",
            "Accept": "application/json",
            "Content-Type": "application/json",
            "Content-Length": str(len(data)),
        },
    )
    end = clock() + deadline
    resp: Any
    try:
        opener = rc._hello_opener(end, clock)  # mutcheck: knock-follows-redirect
        resp = opener.open(req, timeout=max(0.05, end - clock()))
        status = int(resp.status)
    except urllib.error.HTTPError as e:
        resp, status = e, int(e.code)
    except urllib.error.URLError as e:
        return Reply(0, None, sent=not _before_send(e.reason))
    except http.client.InvalidURL:
        return Reply(0, None, sent=False)
    except (TimeoutError, http.client.HTTPException, OSError, ValueError):
        return Reply(0, None)
    try:
        headers = getattr(resp, "headers", None)
        retry = headers.get("Retry-After") if headers is not None else None
        try:
            doc = rc.read_bounded_json(resp, rc.PAIR_RESPONSE_MAX_BYTES, end, clock=clock)
        except rc.BoundedRead as b:
            if b.why == "no_answer" and (status == 200 or status >= 500):
                return Reply(0, None)
            doc = None
    finally:
        try:
            resp.close()
        except Exception:  # noqa: BLE001 — 닫기 실패는 답을 바꾸지 않는다
            pass
    return Reply(status, doc, retry_after=retry)


# ── 화면과 알림 ──────────────────────────────────────────────────────────────


def _name(device: Device) -> str:
    return ck.clean_knock_name(device.host_name) or "—"


def show(
    device: Device,
    *,
    server: str | None,
    in_wsl: bool,
    out: Any,
    say: Callable[[str], None],
    coordinator: str | None = None,
) -> None:
    """② 기기 화면: stdout 에 기기 줄과 코드 줄을 한 번(코드는 이 두 줄에만 있다). 역할 없는
    setup 이 코디네이터를 찾아서 정했으면(`coordinator`, M8 §4.3) 그 줄이 코드 줄 앞에 하나 더
    든다. LAN 모드이고 WSL 안이면 stderr 에 경고 한 줄을 「waiting」 줄보다 먼저 낸다(결정 424,
    F49)."""
    from remote_ci_monitor import cli

    name = _name(device)
    lines = (
        f"this machine: {name} · {device.os_name} · rcm {device.version} · asks to be a "
        f"{device.role}\n"
        + (f"{coordinator}\n" if coordinator else "")
        + f"code: {cpair.format_pair_code(device.code)}  — type it on the coordinator's web page "
        f"(Nearby tab), next to {name} · {device.short}\n"
    )
    try:
        out.write(lines)
        out.flush()
    except (OSError, ValueError) as e:
        raise CodeNotShown(str(e)) from e
    if server is None and in_wsl:  # mutcheck: knock-wsl-hint-missing
        say(f"warning: {cli.WSL_MULTICAST_HINT} — pass --server <URL> if no coordinator shows up")


def waiting_line(device: Device, server: str | None, *, announcing: bool = True) -> str:
    """「waiting」 줄 — 기기 비밀도 코드도 싣지 않는다(knock id 의 표지는 이미 stdout 에 있다).
    LAN 모드인데 알리지 못하면 「announcing」 이라고 하지 않는다(P5 1라운드 GAP 2)."""
    from remote_ci_monitor import client as rc

    if server:
        where = f"asking {rc.redact_userinfo(server)}"
    elif announcing:
        where = "announcing on this network"
    else:
        where = "asking the coordinators found on this network (not announcing)"
    return f"waiting for a coordinator to connect this machine (Ctrl-C to stop) — {where}"


def start_announcing(device: Device, factory: Callable[..., Any], *, platform: str) -> Any:
    """③ `_rcm-knock._tcp` 알림을 시작한다. 소켓을 못 열거나 첫 송신이 막히면(`BLOCKED_CODES`,
    macOS Local Network 거부) 「waiting」 줄을 찍기 전에 종료 1 이다(LF33). 아무도 듣지 못하는데
    「알리는 중」 이라고 말하지 않는다."""
    from remote_ci_monitor.mdns import BLOCKED_CODES, LOCAL_NETWORK_HINT

    responder = factory(
        device.knock_id,
        host_name=device.host_name,
        os_name=device.os_name,
        version=device.version,
        role=device.role,
    )
    if not responder.start():
        raise KnockStop(
            f"cannot announce on this network: {responder.error} — or pass --server <URL>"
        )
    code = responder.first_send_error
    if code in BLOCKED_CODES:  # mutcheck: knock-local-network-ignored
        stop_announcing(responder)
        hint = f" — {LOCAL_NETWORK_HINT}" if platform == "darwin" else ""
        raise KnockStop(f"cannot send on this network: {code}{hint} — or pass --server <URL>")
    return responder


def stop_announcing(responder: Any) -> None:
    """알림을 멈추며 goodbye(같은 PTR · TXT, TTL 0)를 보낸다(LF44). 성공 · 실패 · Ctrl-C 모두."""
    if responder is not None:
        responder.stop()  # mutcheck: knock-no-goodbye


_ERRNO_IN_TEXT = re.compile(r"\[Errno (\d+)\]")


def _errno_text(text: str) -> str:
    """`OSError: [Errno 50] Network is down` 같은 글에서 errno 이름(`ENETDOWN`)을, 없으면 글
    그대로(제어문자를 걷어 200자까지)."""
    from remote_ci_monitor.mdns import SEND_ERROR

    if text.startswith(SEND_ERROR):
        return text[len(SEND_ERROR) :]
    m = _ERRNO_IN_TEXT.search(text)
    if m is not None and int(m.group(1)) in errno.errorcode:
        return errno.errorcode[int(m.group(1))]
    return _server_text(text) or "unknown error"


def announce_trouble(responder: Any) -> str | None:
    """알림이 죽었으면 그 까닭, 살았으면 None. `error` 는 연속 송신 실패(`cannot send on this
    network: <errno>`)나 응답기 스레드의 예외이고, 끝난 스레드는 받기가 실패했다는 뜻이다(소켓이
    닫힘 · 망이 바뀜 — PR1 의 `_serve` 는 그 errno 를 남기지 않는다)."""
    error = getattr(responder, "error", None)
    if error:
        return _errno_text(str(error))
    thread = getattr(responder, "_thread", None)
    if thread is not None and not thread.is_alive():
        return "its socket stopped receiving"
    return None


class Announcement:
    """③ LAN 모드의 알림 하나와 그 건강(P5 1라운드 GAP 2). `start` 는 처음 알림이고 막히면
    `KnockStop` 이다(LF33). 그 밖의 첫 송신 오류와, 기다리는 동안 `check` 가 본 죽음은 같은
    규칙이다: 한 번(실행 전체에서) 다시 시작해 보고, 안 되면 stderr 에 한 줄을 한 번 내고 알리지
    않은 채 둔다(찾은 코디네이터에는 계속 신청한다). 알리지 못하는데 알린다고 하지 않는다."""

    def __init__(
        self,
        device: Device,
        factory: Callable[..., Any],
        *,
        platform: str,
        say: Callable[[str], None],
    ):
        self.device = device
        self.factory = factory
        self.platform = platform
        self.say = say
        self.responder: Any = None
        self.restarted = False
        #: 알리기를 그만둔 까닭 — 알리고 있으면 None
        self.lost: str | None = None

    @property
    def on(self) -> bool:
        return self.responder is not None

    def start(self) -> None:
        self.responder = start_announcing(self.device, self.factory, platform=self.platform)
        code = self.responder.first_send_error
        if code is not None:  # `BLOCKED_CODES` 가 아닌 송신 오류 — 죽은 알림과 같은 규칙
            self._recover(code)

    def check(self) -> None:
        """기다리는 고리가 돌 때마다 — 죽었으면 다시 시작하거나 그만둔다."""
        if self.responder is None:
            return
        why = announce_trouble(self.responder)
        if why is not None:
            self._recover(why)

    def _recover(self, why: str) -> None:
        stop_announcing(self.responder)  # 죽은 소켓에도 goodbye 를 해 본다
        self.responder = None
        if not self.restarted:
            self.restarted = True
            again, why_again = self._again()
            if again is not None:
                self.responder = again
                self.say(f"the announcement on this network stopped ({why}) — started it again")
                return
            why = why_again or why
        self.lost = why
        self.say(
            f"no longer announcing on this network: {why} — still asking any coordinator found "
            "here; or stop and run again with --server <URL>"
        )

    def _again(self) -> tuple[Any, str | None]:
        d = self.device
        try:
            r = self.factory(
                d.knock_id, host_name=d.host_name, os_name=d.os_name, version=d.version, role=d.role
            )
            if not r.start():
                return None, _errno_text(str(r.error or ""))
        except Exception as e:  # noqa: BLE001 — 다시 시작은 덤이다. 실패는 그만두는 까닭이 된다
            return None, _errno_text(f"{type(e).__name__}: {e}")
        code = r.first_send_error
        if code is not None:
            stop_announcing(r)
            return None, code
        return r, None

    def stop(self) -> None:
        stop_announcing(self.responder)
        self.responder = None


# ── 신청 고리 ────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Ready:
    """검증한 ready — 이 URL 의 이 창이 이 기기의 코드를 안다."""

    url: str
    window_id: str
    kind: str
    pool: str | None


@dataclass
class _Target:
    """신청하는 서버 하나의 상태."""

    url: str
    next_at: float
    warned_at: float | None = None


class Waiter:
    """④ 신청 고리 · ⑤ ready 검증 · ⑥ claim. 시계 · 잠 · 찾기 · HTTP 는 주입한다(시험은 시계를
    손으로 민다). `wait_ready` 는 여러 번 불릴 수 있고(claim 이 창이 닫혔다고 하면) 60분은 처음
    만든 때부터 잰다."""

    def __init__(
        self,
        device: Device,
        *,
        server: str | None,
        say: Callable[[str], None],
        clock: Callable[[], float],
        sleep: Callable[[float], None],
        discover: Callable[[], list[Any]],
        post: Callable[..., Reply] = post_json,
        first_contact: Callable[[str], None] | None = None,
        health: Callable[[], None] | None = None,
    ):
        self.device = device
        self.server = server
        self.say = say
        self.clock = clock
        self.sleep = sleep
        self.discover = discover
        self.post = post
        self.started = clock()
        self.give_up_at = self.started + KNOCK_GIVE_UP_MINUTES * 60
        self.targets: dict[str, _Target] = {}
        if server is not None:
            self.targets[server] = _Target(server, self.started)
        self.next_discover = self.started
        self.found_count: int | None = None
        self.none_said_at: float | None = None
        self.dropped: set[str] = set()
        self.reported: set[tuple[str, str]] = set()
        #: URL 마다 첫 신청 직전에 한 번 부른다(평문 경고, §4.5 ② · F38)
        self.first_contact = first_contact
        self.contacted: set[str] = set()
        #: 고리가 돌 때마다 부른다 — LAN 모드의 알림 건강(`Announcement.check`, P5 1라운드 GAP 2)
        self.health = health

    # ── 찾기(LAN 모드) ──────────────────────────────────────────────────────

    def _discover(self, now: float) -> None:
        try:
            found = list(self.discover())
        except Exception:  # noqa: BLE001 — 찾기는 부가 기능이다. 실패는 0 곳과 같다
            found = []
        urls: list[str] = []
        for f in found:
            url = str(getattr(f, "address", "") or "").rstrip("/")
            if url and url not in self.dropped and url not in urls:
                urls.append(url)
        urls = urls[:KNOCK_DISCOVERY_MAX]
        self.targets = {u: self.targets.get(u) or _Target(u, now) for u in urls}
        self.next_discover = now + KNOCK_REDISCOVER_SECONDS
        self._count_line(len(urls), urls, now)

    def _count_line(self, n: int, urls: list[str], now: float) -> None:
        """④′ 찾은 수가 바뀌면 한 줄. 0 이면 바로, 그 뒤 0 인 동안 120초마다(결정 424)."""
        if n == 0:
            due = self.none_said_at is None or now - self.none_said_at >= (
                KNOCK_NONE_FOUND_EVERY_SECONDS
            )
            if self.found_count != 0 or due:  # mutcheck: knock-none-found-silent
                self.say(
                    "found 0 coordinators on this network — pass --server <URL> if the "
                    "coordinator is elsewhere"
                )
                self.none_said_at = now
        elif n != self.found_count:
            self.say(f"found {n} coordinator(s) on this network: {', '.join(urls)}")
        self.found_count = n

    # ── 고리 ────────────────────────────────────────────────────────────────

    def wait_ready(self) -> Ready:
        """검증된 ready 하나를 돌려준다. 60분이 지나면 `KnockStop`(종료 1)."""
        while True:
            now = self.clock()
            if now >= self.give_up_at:  # mutcheck: knock-never-gives-up
                raise KnockStop(
                    f"no coordinator connected this machine within {KNOCK_GIVE_UP_MINUTES} "
                    "minutes — run it again"
                )
            if self.health is not None:  # mutcheck: knock-dead-announcement-unnoticed
                self.health()
            if self.server is None and now >= self.next_discover:
                self._discover(now)
            for target in list(self.targets.values()):
                if target.url in self.targets and target.next_at <= now:
                    ready = self._knock(target)
                    if ready is not None:
                        return ready
            self._pause()

    def _pause(self) -> None:
        now = self.clock()
        wake = [self.give_up_at, *(t.next_at for t in self.targets.values())]
        if self.server is None:
            wake.append(self.next_discover)
        self.sleep(max(0.0, min(wake) - now))

    def _knock(self, target: _Target) -> Ready | None:
        d = self.device
        if target.url not in self.contacted:
            # 기기 비밀을 실은 첫 요청 **전에** — LAN 모드의 URL 은 찾은 뒤에야 안다(P3 1라운드)
            self.contacted.add(target.url)
            if self.first_contact is not None:  # mutcheck: knock-plain-warning-after-the-secret
                self.first_contact(target.url)
        nonce = secrets.token_hex(32)
        body = {
            "v": 1,
            "knock_secret": d.secret,
            "host_name": d.host_name,
            "os": d.os_name,
            "version": d.version,
            "role": d.role,
            "nonce": nonce,
        }
        reply = self.post(
            target.url, "/pair/knock", body, self.clock, KNOCK_REQUEST_DEADLINE_SECONDS
        )
        now = self.clock()
        target.next_at = now + KNOCK_POLL_SECONDS
        doc = reply.doc
        if reply.status == 200 and isinstance(doc, dict) and doc.get("state") == "waiting":
            return None
        if reply.status == 200 and isinstance(doc, dict) and doc.get("state") == "ready":
            return self._ready(target, nonce, doc)
        if reply.status == 429:
            # 그 URL 은 `Retry-After`(없거나 깨지면 10초, 최대 60초) 동안 쉰다(LF107)
            pause = max(KNOCK_POLL_SECONDS, retry_after_seconds(reply.retry_after))
            target.next_at = now + pause  # mutcheck: knock-ignores-retry-after
            return None
        if reply.status == 404 and not (isinstance(doc, dict) and doc.get("code")):
            self._old_server(target)
            return None
        self._warn(target, now, reply)
        return None

    def _ready(self, target: _Target, nonce: str, doc: dict[str, Any]) -> Ready | None:
        """⑤ ready 증명을 자기 코드 키로 본다. 맞을 때만 `Ready`. 틀리면 그 창에 mismatch 를 한 번
        보고하고(기기 비밀과 함께) claim proof 는 보내지 않는다(LF62, T16)."""
        d = self.device
        ok = ck.verify_knock_ready(d.code_key, d.knock_id, nonce, doc)
        if ok:  # mutcheck: knock-claim-before-ready-proof
            return Ready(target.url, doc["window_id"], doc["kind"], doc["pool"])
        window = doc.get("window_id")
        if not isinstance(window, str) or cpair.WINDOW_ID_RE.fullmatch(window) is None:
            self._warn(target, self.clock(), Reply(200, None))
            return None
        if (target.url, window) in self.reported:
            return None
        self.reported.add((target.url, window))
        mismatch = {"v": 1, "knock_secret": d.secret, "window_id": window, "mismatch": True}
        self.post(
            target.url, "/pair/knock/claim", mismatch, self.clock, KNOCK_REQUEST_DEADLINE_SECONDS
        )
        self.say(
            f"the coordinator at {_shown(target.url)} opened a window for this machine with a "
            "different code — check the code typed there"
        )
        return None

    def _old_server(self, target: _Target) -> None:
        """knock 을 모르는 옛 서버(404, 본문에 `code` 없음, §4.8). `--server` 면 종료 1, LAN 모드면
        그 URL 을 빼고 한 줄."""
        shown = _shown(target.url)
        if self.server is not None:
            raise KnockStop(
                f"the server at {shown} does not accept knocks (rcm older than this) — upgrade "
                "rcm there, or use rcm pair there and rcm setup --pair here"
            )
        self.dropped.add(target.url)
        self.targets.pop(target.url, None)
        self.say(
            f"the server at {shown} does not accept knocks (rcm older than this) — skipping it"
        )

    def _warn(self, target: _Target, now: float, reply: Reply) -> None:
        """연결 실패 · 5xx · 모르는 답은 다시 시도한다. 경고는 URL 마다 600초에 한 번."""
        if target.warned_at is not None and now - target.warned_at < KNOCK_WARN_EVERY_SECONDS:
            return
        target.warned_at = now
        why = f"answered {reply.status}" if reply.status else "no answer"
        self.say(f"no answer from {_shown(target.url)} ({why}) — still trying")

    # ── claim ───────────────────────────────────────────────────────────────

    def claim(self, ready: Ready) -> dict[str, Any] | None:
        """⑥ claim: 기기 비밀과 코드 키 증명을 보낸다. 응답 MAC 까지 맞는 200 이면 그 본문, 창이
        닫혔거나(404) 잠시 못 쓰면(429 · 503 `pair_failed` · 보내지 못함) None(계속 기다린다).
        증명이 맞지 않는 200, `name_taken`, 보낸 뒤 답 없음은 `KnockStop`(종료 1)."""
        d = self.device
        nonce = secrets.token_hex(32)
        proof = ck.knock_claim_proof(
            d.code_key, d.knock_id, ready.window_id, ready.kind, d.host_name, nonce
        )
        body = {
            "v": 1,
            "knock_secret": d.secret,
            "window_id": ready.window_id,
            "host_name": d.host_name,
            "worker_nonce": nonce,
            "proof": proof,
        }
        from remote_ci_monitor import client as rc

        reply = self.post(
            ready.url, "/pair/knock/claim", body, self.clock, rc.PAIR_EXCHANGE_DEADLINE_SECONDS
        )
        shown = _shown(ready.url)
        status, doc = reply.status, reply.doc
        if status == 200:
            ok = ck.verify_knock_response(
                d.code_key,
                knock_id=d.knock_id,
                window_id=ready.window_id,
                kind=ready.kind,
                host_name=d.host_name,
                worker_nonce=nonce,
                body=doc,
            )
            if not ok:  # mutcheck: knock-saves-without-response-mac
                raise KnockStop(
                    f"the server at {shown} answered but does not know this code — it is not the "
                    "coordinator that showed it; nothing was saved"
                )
            return dict(doc)
        if status == 0 and not reply.sent:
            self.say(f"cannot reach {shown} to claim the window — nothing was sent; still waiting")
            return None
        if status == 404:
            self.say(
                f"the window on {shown} closed before this machine claimed it (cancelled or "
                "expired) — still waiting"
            )
            return None
        if status == 429:
            target = self.targets.get(ready.url)
            if target is not None:
                pause = max(KNOCK_POLL_SECONDS, retry_after_seconds(reply.retry_after))
                target.next_at = self.clock() + pause
            return None
        code = doc.get("code") if isinstance(doc, dict) else None
        if status == 503 and code == "pair_failed":
            self.say(
                f"the coordinator at {shown} could not store the token and closed the window — "
                "still waiting"
            )
            return None
        if status == 409 and code == "name_taken":
            name = doc.get("name") if isinstance(doc, dict) else None
            named = (
                f" named '{name}'"
                if isinstance(name, str) and cpair.PAIR_NAME_RE.fullmatch(name)
                else ""
            )
            raise KnockStop(
                f"the coordinator already has a token{named} — pick another name (or replace) "
                "on its Nearby tab and connect again; nothing was saved"
            )
        if status == 0 or status >= 500:  # mutcheck: knock-claim-lost-answer-no-hint
            raise KnockStop(f"no answer to the claim from {shown} — {_MAY_BE_ISSUED}")
        said = _server_text(doc.get("error") if isinstance(doc, dict) else None)
        raise KnockStop(
            f"the coordinator at {shown} answered {status}: {said or 'no error message'} — "
            "nothing was saved"
        )


def _shown(url: str) -> str:
    from remote_ci_monitor import client as rc

    return rc.redact_userinfo(url)


def _server_text(value: Any) -> str:
    """서버가 준 글자 — 제어문자를 걷어 200자까지(교환 오류 문장과 같은 규칙)."""
    from remote_ci_monitor.core import doctor as dc

    return dc.clean_text(value, 200)


__all__ = [
    "KNOCK_DISCOVERY_MAX",
    "KNOCK_GIVE_UP_MINUTES",
    "KNOCK_NONE_FOUND_EVERY_SECONDS",
    "KNOCK_POLL_SECONDS",
    "KNOCK_REDISCOVER_SECONDS",
    "KNOCK_WARN_EVERY_SECONDS",
    "Announcement",
    "Device",
    "KnockStop",
    "Ready",
    "Reply",
    "Waiter",
    "new_device",
    "post_json",
    "announce_trouble",
    "show",
    "start_announcing",
    "stop_announcing",
    "waiting_line",
]
