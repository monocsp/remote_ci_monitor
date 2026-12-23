"""세션 쪽 클라이언트 — 스냅샷 tar 만들기 · 제출 · 업로드 · 폴링 wait. `urllib.request` 만 쓴다.

- 스냅샷 규칙(파일 선택·tree_hash)은 순수 계층 `core/snapshot.py`. 여기서는 git 을 부르고
  파일을 읽는다.
- tar.gz 는 **임시 파일에 먼저** 만들어 크기를 확인한 뒤 `Content-Length` 와 함께 PUT 한다
  (Codex 리뷰 B4: 스트리밍 tar 는 Content-Length 를 못 준다).
- `wait` 는 2초 폴링. 종료 코드 0/1/2/3. 서버 연결 실패가 60초 넘게 이어지면 3(「모른다」).
"""

from __future__ import annotations

import calendar
import contextlib
import errno
import hashlib
import http.client
import io
import ipaddress
import json
import os
import secrets
import socket
import stat
import subprocess
import tarfile
import tempfile
import threading
import time
import urllib.error
import urllib.parse
import urllib.request
import zlib
from collections.abc import Callable, Iterable, Iterator
from dataclasses import dataclass
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

from remote_ci_monitor import __version__, winapi, winfiles
from remote_ci_monitor.core import pairing as cpair
from remote_ci_monitor.core.model import (
    EXIT_CODE_BY_STATE,
    EXIT_UNKNOWN,
    RETRIED,
    TERMINAL_STATES,
    InputSpec,
    Preset,
)
from remote_ci_monitor.core.render_text import (
    CAUSE_NOT_FOUND,
    CAUSE_SERVER_ERROR,
    CAUSE_TIMEOUT,
    CAUSE_UNREACHABLE,
)
from remote_ci_monitor.core.snapshot import (
    IgnoreRule,
    index_modes,
    is_ignored,
    link_problem,
    normalize_mode,
    parse_ignore,
    parse_ignore_pattern,
    select_files,
    tree_hash,
)

POLL_SECONDS = 2.0
CONNECTION_GRACE_SECONDS = 60.0
RCMIGNORE = ".rcmignore"
SSE_IDLE_TIMEOUT_SECONDS = 30.0
SSE_TICK_SECONDS = 5.0
REFETCH_MIN_SECONDS = 1.0
SSE_WAKE_KINDS = frozenset({"hello", "job_changed", "job_finished", "marker", "reset", "lag"})
#: 워커 클라이언트 요청 하나의 소켓 시한(`WorkerClient` 의 기본값). 워커의 등록 대기가 빚진
#: finish 를 기다리는 상한이 이 값으로 정해진다(remote_worker `OWED_FINISH_WAIT_SECONDS`)
WORKER_REQUEST_TIMEOUT_SECONDS = 15.0


#: 메인 교체가 받는 파일의 임시 자리 — 받는 자리 옆의 전용 폴더다(O3). 이 안은 통째로 임시다
PART_FOLDER = ".rcm-part"


def _is_link_or_reparse(path: Path) -> bool:
    """심볼릭 링크나 Windows 재해석 지점(정션 따위)인가 — 따라가지 않고 본다."""
    try:
        st = path.lstat()
    except OSError:
        return False
    return stat.S_ISLNK(st.st_mode) or bool(getattr(st, "st_file_attributes", 0) & 0x400)


def _drop_part(part: Path, created: bool) -> None:
    """이 부름이 만든 임시 파일만 지운다."""
    if created:  # mutcheck: handover-part-deletes-what-it-did-not-create
        part.unlink(missing_ok=True)


@dataclass(frozen=True)
class SseEvent:
    kind: str
    id: int | None
    data: dict[str, Any]


class ClientError(Exception):
    """서버가 거부했거나(status) 닿지 않았다(status 0)."""

    def __init__(self, status: int, message: str, body: dict[str, Any] | None = None):
        super().__init__(message)
        self.status = status
        self.message = message
        self.body = body or {}
        #: 짝지은 머신만: 이 거절(401 · 403 · 409)의 `pair_reject_mac` 이 이 요청의 nonce 와 보낸
        #: 본문으로 검증됐나(M5t-c 340 · 342). 짝짓지 않았거나 그 밖의 답이면 None
        self.reject_verified: bool | None = None
        #: 요청이 서버에 나가지 않은 것이 확실하다(연결 거부 · 이름 풀이 실패 · 길 없음) — 쓰기도
        #: 다시 보내도 된다. 시한이 넘었거나 연결이 끊긴 것은 서버가 받았을 수 있어 거짓이다
        self.not_sent = False


# ── 짝지은 머신의 관문 (M5t-c §4.2 · §4.3, PR3) ──────────────────────────────
#
# 설정에 `pair_secret` 이 있는 머신은 F19 의 여섯 자리 모두에서 서버를 「확인됨」으로 본 뒤에만
# 토큰을 싣는다. 확인은 `POST /pair/hello` 의 MAC 하나뿐이다(J1). 토큰 요청은 리디렉트를 따르지
# 않고(309) 요청마다 새 nonce 를 싣는다 — 거절(401 · 403 · 409)의 `pair_reject_mac` 을 그 nonce 와
# 보낸 본문의 sha256 으로 검증한다(340 · 342). 값(토큰 · `pair_secret` · K · nonce)은 찍지 않는다.

#: hello 하나의 연결 · 보내기 · 읽기 전체 시한(§4.3 「믿지 못할 답 읽기」)
PAIR_HELLO_DEADLINE_SECONDS = 10.0
#: setup 교환 응답의 시한(PR4 가 쓴다)
PAIR_EXCHANGE_DEADLINE_SECONDS = 30.0
#: hello · 교환 응답 본문의 상한 — 4097번째 바이트가 오면 멈춘다
PAIR_RESPONSE_MAX_BYTES = 4096
#: 토큰 요청의 오류 본문을 읽는 상한(F62) — 서버의 `MAX_JSON_BODY` 와 같다
CLIENT_ERROR_BODY_MAX = 65536
#: 워커가 서버에서 받는 manifest 답의 상한(M11) — 서버가 manifest 를 검사하는 한도(항목 20만 개)
#: 보다 넉넉하다. 넘으면 읽기를 멈춘다
MAX_MANIFEST_ANSWER = 64 * 1024 * 1024
#: 확인된 뒤에도 마지막 J1 에서 이만큼 지나면 다음 토큰 요청 앞에 hello(J14, 341)
PAIR_REHELLO_SECONDS = 600.0
#: 이름 URL 의 주소를 다시 푸는 간격과 한 번 푸는 시한(J14)
PAIR_RESOLVE_RECHECK_SECONDS = 30.0
PAIR_RESOLVE_DEADLINE_SECONDS = 5.0
#: hello 물러섬 5 → 10 → 20 → 40 → 60초(J2~J5), J1 이 5초로 되돌린다
PAIR_HELLO_BACKOFF_START = 5.0
PAIR_HELLO_BACKOFF_MAX = 60.0
#: 짝지은 머신의 요청 헤더(340)
NONCE_HEADER = "X-RCM-Pair-Nonce"


class BoundedRead(Exception):
    """믿지 못할 답을 다 읽지 못했다. `why`: `no_answer`(시한 · 끊김) · `too_big` · `shape`."""

    def __init__(self, why: str):
        super().__init__(why)
        self.why = why


def _sock_of(obj: Any) -> Any:
    """응답(또는 `HTTPError`) 밑의 소켓 — 남은 시간으로 시한을 다시 건다. 못 찾으면 None."""
    for _ in range(4):
        fp = getattr(obj, "fp", None)
        sock = getattr(getattr(fp, "raw", None), "_sock", None)
        if sock is not None:
            return sock
        if fp is None:
            return None
        obj = fp
    return None


def read_bounded_json(
    resp: Any, cap: int, deadline: float, *, clock: Callable[[], float] = time.monotonic
) -> Any:
    """인증되기 전의 답을 읽는다(§4.3 「믿지 못할 답 읽기」, V2-1). `deadline` 은 `clock` 의 절대
    시각이다. 조각으로 읽으며 소켓 시한을 남은 시간으로 다시 건다 — urllib 의 시한은 소켓 조작마다라
    조금씩 흘리는 서버를 막지 못한다. `cap` 을 넘는 바이트(`cap + 1` 번째)가 오면 멈춘다. UTF-8 ·
    JSON · 깊이 초과의 예외 전부는 「모양 틀림」이다(M8 — `RecursionError` 는 `ValueError` 가
    아니다)."""
    buf = bytearray()
    reader = getattr(resp, "read1", None) or resp.read
    while True:
        left = deadline - clock()
        if left <= 0:
            raise BoundedRead("no_answer")
        sock = _sock_of(resp)
        if sock is not None:
            with contextlib.suppress(OSError):
                sock.settimeout(left)
        try:
            chunk = reader(min(65536, cap + 1 - len(buf)))  # mutcheck: hello-body-unbounded
        except (TimeoutError, OSError, http.client.HTTPException, ValueError):
            raise BoundedRead("no_answer") from None
        if not chunk:
            break
        buf += chunk
        if len(buf) > cap:
            raise BoundedRead("too_big")
    try:
        return json.loads(bytes(buf).decode("utf-8"))
    except (ValueError, RecursionError):  # mutcheck: hello-recursion-not-caught
        raise BoundedRead("shape") from None


class _DeadlineIO(socket.SocketIO):
    """소켓 읽기마다 남은 시간을 시한으로 다시 건다 — 응답 머리를 한 줄씩 흘리는 서버도 전체
    기한을 넘기지 못한다(§4.3 「믿지 못할 답 읽기」, P6 G3). urllib 의 시한은 소켓 조작마다라
    머리 단계를 막지 못한다."""

    def __init__(self, sock: Any, end: float, clock: Callable[[], float]):
        super().__init__(sock, "rb")
        self._end, self._clock = end, clock

    def readinto(self, b: Any) -> int | None:
        left = self._end - self._clock()
        if left <= 0:
            raise TimeoutError("the hello deadline passed")
        self._sock.settimeout(left)
        return super().readinto(b)


class _DeadlineSocket:
    """연결한 소켓을 감싼다 — 보내기와 `makefile`(http.client 가 응답을 읽는 파일)이 전체 기한
    안에서만 일한다. 그 밖은 원래 소켓 그대로다."""

    def __init__(self, sock: Any, end: float, clock: Callable[[], float]):
        self._sock, self._end, self._clock = sock, end, clock

    def _left(self) -> float:
        left = self._end - self._clock()
        if left <= 0:
            raise TimeoutError("the hello deadline passed")
        return left

    def sendall(self, data: Any, *args: Any) -> None:
        self._sock.settimeout(self._left())  # 3.5 뒤로 sendall 의 시한은 전체에 걸린다
        self._sock.sendall(data, *args)

    def makefile(self, mode: str = "r", *args: Any, **kwargs: Any) -> Any:
        if mode != "rb":
            return self._sock.makefile(mode, *args, **kwargs)
        raw = _DeadlineIO(self._sock, self._end, self._clock)
        self._sock._io_refs += 1  # `socket.makefile` 과 같게 — 연결을 닫아도 응답은 읽힌다
        return io.BufferedReader(raw)

    def __getattr__(self, name: str) -> Any:
        return getattr(self._sock, name)


def _deadline_connection(base: type, end: float, clock: Callable[[], float]) -> Any:
    """`base`(HTTP · HTTPS 연결) 위에 전체 기한을 거는 연결 만들기. 연결도 남은 시간 안에서다."""

    def make(host: str, **kw: Any) -> Any:
        conn = base(host, **kw)
        connect = conn.connect

        def deadline_connect() -> None:
            conn.timeout = max(0.05, end - clock())
            connect()
            conn.sock = _DeadlineSocket(conn.sock, end, clock)

        conn.connect = deadline_connect
        return conn

    return make


class _DeadlineHTTP(urllib.request.HTTPHandler):
    def __init__(self, end: float, clock: Callable[[], float]):
        super().__init__()
        self._end, self._clock = end, clock

    def http_open(self, req: Any) -> Any:
        conn = _deadline_connection(http.client.HTTPConnection, self._end, self._clock)
        return self.do_open(conn, req)


class _DeadlineHTTPS(urllib.request.HTTPSHandler):
    def __init__(self, end: float, clock: Callable[[], float]):
        super().__init__()
        self._end, self._clock = end, clock

    def https_open(self, req: Any) -> Any:
        conn = _deadline_connection(http.client.HTTPSConnection, self._end, self._clock)
        return self.do_open(conn, req, context=self._context)


def _hello_opener(end: float, clock: Callable[[], float]) -> urllib.request.OpenerDirector:
    """hello 하나의 오프너 — 리디렉트를 따르지 않고(309) 연결 · 보내기 · 머리 · 본문 모두 `end`
    (`clock` 의 절대 시각) 안에서다."""
    return urllib.request.build_opener(
        _NoRedirect, _DeadlineHTTP(end, clock), _DeadlineHTTPS(end, clock)
    )


@dataclass(frozen=True)
class Hello:
    """hello 하나의 판정. `verdict` 는 `core.pairing.classify_hello` 의 이름이다 — 화면 · JSON ·
    로그에 그대로 내보내지 않는다(§4.3). `status` 0 은 답이 없었다는 뜻이다."""

    verdict: str
    status: int
    dialed: str
    challenge: str | None = None
    #: 은퇴한 서버가 503 `handed_over` 로 답하며 알려 준 새 주소 — 힌트일 뿐이다. 믿는 근거는 그
    #: 주소의 hello 증명뿐이다(M9 PR2)
    moved_to: str | None = None


def _base_url(server: str) -> str:
    url = server if "://" in server else "http://" + server
    return url.rstrip("/")


def redact_userinfo(url: str) -> str:
    """`scheme://user:pass@host…` 의 사용자 정보를 `***` 로 지운다 — 로그 · 경고 키 · 상태 파일에
    싣는 주소(P6 G5). 사용자 정보가 없으면 그대로다."""
    scheme, sep, rest = url.partition("://")
    if not sep:
        scheme, rest = "", url
    # 마지막 `@` 까지 지운다(Rust `redact_userinfo` 와 같다) — 비밀번호의 `/` 에서 끊지 않는다
    if "@" not in rest:
        return url
    return f"{scheme}{sep}***@{rest.rsplit('@', 1)[1]}"


def pair_hello(
    server: str,
    pair_id: str,
    k: bytes,
    *,
    deadline_seconds: float | None = None,
    clock: Callable[[], float] = time.monotonic,
) -> Hello:
    """`POST /pair/hello` 하나(익명 — 토큰 · nonce 헤더를 싣지 않는다). 리디렉트를 따르지 않는다
    (309 — 3xx 는 「그 밖의 응답」). 답은 `read_bounded_json` 의 한도로 읽는다."""
    url = _base_url(server)
    dialed = cpair.canonical_dialed(url)
    if dialed is None:
        # 정규형이 없다(사용자 정보 · 틀린 포트 · 모르는 스킴) — J5. 그 주소는 문장 · 경고 키 ·
        # 상태 파일에 실리므로 사용자 정보를 지운다(P6 G5)
        return Hello("other", 0, redact_userinfo(url))  # mutcheck: hello-dialed-keeps-userinfo
    nonce = secrets.token_hex(32)  # mutcheck: pair-hello-nonce-reused
    body = json.dumps({"v": 1, "pair_id": pair_id, "nonce": nonce, "dialed": dialed}).encode()
    headers = {
        "User-Agent": f"rcm/{__version__}",
        "Accept": "application/json",
        "Content-Type": "application/json",
        "Content-Length": str(len(body)),
    }
    req = urllib.request.Request(url + "/pair/hello", data=body, method="POST", headers=headers)
    end = clock() + (PAIR_HELLO_DEADLINE_SECONDS if deadline_seconds is None else deadline_seconds)
    try:
        # 연결 · 보내기 · 머리 · 본문 모두 한 전체 기한 안에서다(P6 G3) — urllib 의 시한은 소켓
        # 조작마다라, 머리 줄을 흘리는 서버가 hello 를 몇 분 붙잡고 `ensure()` 의 잠금 뒤에
        # heartbeat · 레인이 섰다
        opener = _hello_opener(end, clock)  # mutcheck: hello-deadline-skips-headers
        resp: Any = opener.open(req, timeout=max(0.05, end - clock()))
        status = int(resp.status)
    except urllib.error.HTTPError as e:
        resp, status = e, int(e.code)
    except (TimeoutError, urllib.error.URLError, http.client.HTTPException, OSError, ValueError):
        return Hello("unavailable", 0, dialed)
    try:
        try:
            doc = read_bounded_json(resp, PAIR_RESPONSE_MAX_BYTES, end, clock=clock)
        except BoundedRead as b:
            if b.why == "no_answer":
                return Hello("unavailable", 0 if status == 200 else status, dialed)
            doc = None
    finally:
        with contextlib.suppress(Exception):
            resp.close()
    verdict = cpair.classify_hello(status, doc, k, pair_id, nonce, dialed)
    challenge = doc.get("challenge") if verdict == "ok" and isinstance(doc, dict) else None
    hint = None
    if status == 503 and isinstance(doc, dict):
        hint = moved_target(doc)  # mutcheck: m9-hello-hint-ignored
    return Hello(verdict, status, dialed, challenge, hint)


def hello_sentence(h: Hello) -> str:
    """J2 · J3 · J4 · J5 의 로그 문장(§4.3 「워커 로그 문장」). 값은 싣지 않고 주소는 `dialed`."""
    d = h.dialed
    if h.verdict == "mismatch":
        return (
            f"server at {d} could not prove it is the coordinator this worker was paired with —"
            " another machine may hold this address, or the coordinator's pair.key was reset"
            " (then pair again: rcm pair --worker on the coordinator, then rcm setup --role worker"
            " --pair); not sending the token, retrying"
        )
    if h.verdict == "refused_address":
        return (
            f"the coordinator does not answer to {d} — use the URL rcm pair printed, or set"
            " public_url on the coordinator; not sending the token, retrying"
        )
    what = str(h.status) if h.status else "no answer"
    return f"cannot verify the server at {d} yet ({what}) — not sending the token, retrying"


#: 짝지은 클라이언트가 무엇인가 한 뒤 서버를 잃었을 때의 꼬리(V1-4 — 2 는 fail-open)
PAIR_AFTER_SEND = "the job (or window) stays on the server; the result is unknown here"
#: 짝지은 클라이언트의 401 칸(§4.3 「짝지은 클라이언트」)
PAIR_TOKEN_REJECTED = "the coordinator rejected this token (revoked or replaced) — pair again"
PAIR_401_UNPROVED = "the server answered 401 without proof from the coordinator"


def client_hello_sentence(h: Hello, *, role: str = "client", tail: str = "nothing was sent") -> str:
    """짝지은 클라이언트의 J2 · J3 문장(§4.3 「짝지은 클라이언트」) — 워커 문장과 같은 뜻이다.
    끝은 아무것도 보내기 전이면 「nothing was sent」, 무엇인가 한 뒤면 `PAIR_AFTER_SEND` 다.
    `rcm doctor` 도 이 문장을 쓴다(토큰을 보내지 않고 다시 시도하지도 않는다) — `role` 이 다시
    짝짓는 명령을 고른다."""
    d = h.dialed
    if h.verdict == "mismatch":
        return (
            f"server at {d} could not prove it is the coordinator this machine was paired with —"
            " another machine may hold this address, or the coordinator's pair.key was reset"
            f" (then pair again: rcm pair --{role} on the coordinator, then rcm setup --role {role}"
            f" --pair); {tail}"
        )
    if h.verdict == "refused_address":
        return (
            f"the coordinator does not answer to {d} — use the URL rcm pair printed, or set"
            f" public_url on the coordinator; {tail}"
        )
    what = str(h.status) if h.status else "no answer"
    return f"cannot verify the server at {d} ({what}) — {tail}"


def pair_stops_wait(e: BaseException) -> str | None:
    """기다리는 명령(`rcm wait` · `rcm run` 의 기다림 · `rcm top --watch`)이 무엇인가 한 뒤 받은
    J2 · J3 이면 종료 3 의 문장, 아니면 None(J4 · J5 는 오늘의 재연결 · 기다림이다, V1-4)."""
    if isinstance(e, PairUnverified) and e.hello.verdict in ("mismatch", "refused_address"):
        return client_hello_sentence(e.hello, tail=PAIR_AFTER_SEND)
    return None


class PairUnverified(ClientError):
    """짝지은 머신이 서버를 확인하지 못해 토큰 요청을 보내지 않았다(J2~J5). 상태 0 이다 — 부르는
    쪽의 「못 닿음」 길(재시도)로 간다. 토큰은 나가지 않았다."""

    def __init__(self, hello: Hello):
        super().__init__(0, hello_sentence(hello))
        self.hello = hello
        #: 이 클라이언트가 앞서 토큰 요청 하나를 끝냈나(V1-4 — 「무엇인가 한 뒤」면 3). 짝지은
        #: 클라이언트(`Client._auth`)가 단다
        self.after_send = False


class PairElsewhere(ClientError):
    """관문이 확인한 서버가 아닌 곳으로 가는 토큰 요청(P3 2라운드 HIGH 1). 관문의 J1 은 그 서버
    하나에 대한 것이다 — 다른 서버로는 hello 도 토큰도 보내지 않는다. 상태 0(「못 닿음」 길)."""

    def __init__(self, dialed: str, url: str):
        super().__init__(
            0,
            f"the pairing check is for {redact_userinfo(dialed)}, not {redact_userinfo(url)}"
            " — not sending the token",
        )


#: 끊는 중(`"leaving"`)에도 토큰을 싣는 요청 — 기기 줄 읽기 · 끊기. 교체 라우트는 접두어로 본다
LEAVING_PATHS = frozenset({"/worker/device", "/worker/leave"})
LEAVING_PREFIX = "/worker/handover/"


def token_allowed(closed: str | None, path: str | None) -> bool:
    """`Client.token_closed` 가 이 요청에 토큰을 싣게 두나(M10 §4.3 「토큰 관문」). hello 는 토큰을
    싣지 않으므로 이 관문을 지나지 않는다. 경로를 모르는 요청은 닫힌 쪽이다."""
    if closed is None:
        return True
    if closed != "leaving" or path is None:
        return False
    route = path.split("?", 1)[0]
    return route in LEAVING_PATHS or route.startswith(LEAVING_PREFIX)


class PairClosed(ClientError):
    """끝내는 중(J6 · J7 · J9) — 이 프로세스는 더 토큰을 보내지 않는다(R19)."""

    def __init__(self, why: str):
        super().__init__(0, f"stopping: {why} — not sending the token")


def _is_ip(host: str) -> bool:
    try:
        ipaddress.ip_address(host.split("%", 1)[0])
    except ValueError:
        return False
    return True


def _resolve_addresses(host: str) -> set[str]:
    """이름 URL 의 주소 집합 — `PAIR_RESOLVE_DEADLINE_SECONDS` 까지만 기다린다(J14). 넘기거나
    실패하면 `OSError` — 부르는 쪽은 이전 집합을 그대로 둔다."""
    box: dict[str, Any] = {}

    def run() -> None:
        try:
            box["v"] = {str(ai[4][0]) for ai in socket.getaddrinfo(host, None)}
        except OSError as e:
            box["e"] = e

    th = threading.Thread(target=run, name="rcm-pair-resolve", daemon=True)
    th.start()
    th.join(PAIR_RESOLVE_DEADLINE_SECONDS)
    if "v" not in box:
        raise OSError(f"cannot resolve {host}")
    return box["v"]


class PairGate:
    """짝지은 머신의 신원 관문 하나(§4.3). `Client` · `WorkerClient` · 따라가기가 토큰을 싣기 전에
    `ensure()` 를 부른다. 「확인됨」은 마지막 J1 에서 `PAIR_REHELLO_SECONDS` 안이고 이름 URL 의 주소
    집합이 그때와 같을 때다(J14). 확인되지 않았으면 hello 를 하고, 앞선 hello 가 실패했으면 hello
    물러섬(5 → 60초)이 지날 때까지 hello 없이 거절한다. `clock` 은 단조 시계다(시험이 민다)."""

    def __init__(
        self,
        server: str,
        pair_secret: str,
        *,
        clock: Callable[[], float] = time.monotonic,
        hello_fn: Callable[..., Hello] | None = None,
        resolve: Callable[[str], Iterable[str]] | None = None,
        recheck_wait: Callable[[float], Any] | None = None,
    ):
        parsed = cpair.parse_pair_secret(pair_secret)
        if parsed is None:
            raise ValueError("pair_secret is malformed")
        self.pair_id, self._k = parsed
        self._pair_secret = pair_secret
        self.server = _base_url(server)
        self.clock = clock
        self._hello_fn = hello_fn or pair_hello
        self._resolve = resolve or _resolve_addresses
        self._lock = threading.Lock()
        self._hello_lock = threading.Lock()
        self._verified_at: float | None = None
        self._addresses: frozenset[str] | None = None
        self._moved = False
        self._backoff = PAIR_HELLO_BACKOFF_START
        #: 다음 hello 를 보낼 수 있는 때(앞선 hello 가 실패했을 때만). None 이면 바로
        self.next_hello_at: float | None = None
        self.last: Hello | None = None
        #: hello 마다 부른다(워커의 경고 · 상태 파일). 값은 넘기지 않는다
        self.listeners: list[Callable[[Hello], None]] = []
        #: 끝내는 중의 이유 — 있으면 토큰 0(R19)
        self.closed: str | None = None
        # J14 의 다시 풀기 스레드(`rcm-pair-recheck`) — 이름 URL 이면 첫 J1 이 띄운다. 기다림은
        # 시험이 주입한다(손으로 미는 한 바퀴). 넣지 않으면 `_recheck_wake` 를 30초 기다린다
        self._recheck_wait = recheck_wait
        self._recheck_wake = threading.Event()
        self._recheck_stopped = False
        self._recheck_thread: threading.Thread | None = None

    @property
    def dialed(self) -> str:
        return cpair.canonical_dialed(self.server) or redact_userinfo(self.server)

    def _fresh(self) -> bool:
        if self._verified_at is None or self._moved:
            return False
        age = self.clock() - self._verified_at
        return age < PAIR_REHELLO_SECONDS  # mutcheck: rehello-timer-ignored

    def verified(self) -> bool:
        with self._lock:
            return self._fresh()

    def hello(self) -> Hello:
        """hello 하나를 보내고 판정을 남긴다. J1 이면 「확인됨」 시계와 hello 물러섬을 새로 한다."""
        h = self._hello_fn(self.server, self.pair_id, self._k)
        now = self.clock()
        with self._lock:
            self.last = h
            if h.verdict == "ok":  # mutcheck: pair-gate-ignores-verify-result
                self._verified_at = now
                self._moved = False
                self._addresses = None  # 다음 다시 풀기가 J1 때의 집합을 잰다
                self._backoff = PAIR_HELLO_BACKOFF_START
                self.next_hello_at = None
            else:
                self._verified_at = None
                self.next_hello_at = now + self._backoff
                self._backoff = min(self._backoff * 2, PAIR_HELLO_BACKOFF_MAX)
        if h.verdict == "ok":
            self._start_recheck()  # mutcheck: name-recheck-never-started
        for fn in list(self.listeners):
            fn(h)
        return h

    def _start_recheck(self) -> None:
        """J14 — 이름 URL 이면 다시 풀기 데몬 스레드를 띄운다(한 번). 이미 돌면 깨워 이 J1 의
        집합을 바로 재게 한다. IP URL 은 풀 이름이 없다."""
        host = urlsplit(self.server).hostname or ""
        if not host or _is_ip(host) or self._recheck_stopped:
            return
        with self._lock:
            th = self._recheck_thread
            if th is None or not th.is_alive():
                th = threading.Thread(
                    target=self._recheck_loop, name="rcm-pair-recheck", daemon=True
                )
                self._recheck_thread = th
                th.start()
                return
        self._recheck_wake.set()

    def _recheck_loop(self) -> None:
        """`PAIR_RESOLVE_RECHECK_SECONDS` 마다 이름을 다시 푼다. 토큰 요청은 이 스레드를 기다리지
        않는다 — 바뀐 것을 본 뒤의 첫 토큰 요청이 hello 한다(`_fresh`). 끝내는 중이거나 멈추면
        끝난다."""
        while not self._recheck_stopped and self.closed is None:
            self.recheck_addresses()
            if self._recheck_wait is not None:
                if self._recheck_wait(PAIR_RESOLVE_RECHECK_SECONDS):
                    return
            else:
                self._recheck_wake.wait(PAIR_RESOLVE_RECHECK_SECONDS)
                self._recheck_wake.clear()

    def hello_at(self, server: str) -> Hello:
        """다른 후보 URL 에 같은 비밀로 hello 하나(다시 찾기 검증, 310). 이 관문의 상태는 바꾸지
        않는다 — 옮길지는 부르는 쪽이 J1 의 수로 정한다."""
        return self._hello_fn(_base_url(server), self.pair_id, self._k)

    def sibling(self, server: str) -> PairGate:
        """같은 비밀 · 시계 · 주입으로 다른 서버를 보는 새 관문(서버를 옮긴 뒤). 확인됨의 기록은
        가져가지 않는다 — 새 서버의 첫 토큰 요청 앞에 hello 가 있다."""
        return PairGate(
            server,
            self._pair_secret,
            clock=self.clock,
            hello_fn=self._hello_fn,
            resolve=self._resolve,
            recheck_wait=self._recheck_wait,
        )

    def serves(self, url: str) -> bool:
        """`url` 이 이 관문이 확인하는 서버로 가나 — 정규형 `dialed` 가 같을 때만(308)."""
        base = _base_url(url)
        if base == self.server:
            # 이 관문의 서버 그대로다 — 정규형이 없는 주소(사용자 정보 등)라도 hello 로 판정한다
            # (J5). 「다른 서버」 로 보면 hello 없이 연결 실패를 끝없이 되풀이한다(P6 G5)
            return True  # mutcheck: gate-own-unparsable-server-elsewhere
        there = cpair.canonical_dialed(base)
        return there is not None and there == cpair.canonical_dialed(self.server)

    def ensure(self, url: str | None = None) -> None:
        """토큰을 싣기 전. 확인됨이면 그대로, 아니면 hello — J1 이 아니면 `PairUnverified`.
        `url` 은 그 토큰 요청이 가는 곳이다. 이 관문의 서버가 아니면 hello 없이 `PairElsewhere` —
        서버를 옮긴 뒤 옛 주소로 가는 따라가기가 새 서버의 J1 으로 토큰을 싣지 않게."""
        if self.closed is not None:
            raise PairClosed(self.closed)
        if url is not None and not self.serves(url):  # mutcheck: pair-gate-other-server-gets-token
            raise PairElsewhere(self.dialed, _base_url(url))
        with self._hello_lock:  # 여러 스레드가 한꺼번에 hello 하지 않게
            with self._lock:
                if self._fresh():
                    return
                last = self.last
                waiting = self.next_hello_at is not None and self.clock() < self.next_hello_at
            if waiting and last is not None:
                raise PairUnverified(last)
            h = self.hello()
        if h.verdict != "ok":
            raise PairUnverified(h)

    def invalidate(self) -> None:
        """「확인 전」으로 — 연결 실패(J11) · 검증되지 않은 거절(J6′ · J12′)."""
        with self._lock:
            self._verified_at = None

    def recheck_addresses(self) -> None:
        """이름 URL 의 주소를 다시 푼다(J14). J1 뒤 첫 풀이가 그때의 집합이고, 그 뒤 달라지면 「확인
        전」이다. IP URL 은 보지 않는다. 풀지 못하면 이전 집합을 그대로 둔다."""
        host = urlsplit(self.server).hostname or ""
        if not host or _is_ip(host):
            return
        try:
            got = frozenset(str(a) for a in self._resolve(host))
        except Exception:  # noqa: BLE001 — 실패 · 시한은 「바뀌지 않음」
            return
        with self._lock:
            if self._verified_at is None:
                return
            if self._addresses is None:
                self._addresses = got
            elif got != self._addresses:
                self._addresses = got
                self._moved = True

    def rechecking(self) -> bool:
        """다시 풀기 스레드가 돌고 있다(J14)."""
        th = self._recheck_thread
        return th is not None and th.is_alive()

    def stop(self) -> None:
        """다시 풀기 스레드를 멈춘다 — 이 관문을 더 쓰지 않을 때(서버를 옮김 · 끝)."""
        self._recheck_stopped = True
        self._recheck_wake.set()

    def reject_verified(
        self, method: str, path: str, status: int, body: Any, nonce: str, sent_sha256: str
    ) -> bool:
        """이 거절의 `pair_reject_mac` 이 그 요청의 nonce 와 보낸 본문으로 맞나(340 · 342)."""
        return cpair.verify_pair_reject(  # mutcheck: reject-mac-not-verified
            self._k, method, path, status, body, nonce, sent_body_sha256=sent_sha256
        )

    def leave_verified(
        self, status: int, what: str, answer: Any, nonce: str | None, sent_sha256: str | None
    ) -> bool:
        """`POST /worker/leave` 의 200 · 202 · 409 본문 `leave_mac` 이 맞나(M10 결정 604).

        그 요청의 nonce 와 보낸 본문으로 맞춰 본다. `what` 은 200 · 202 면 `state`, 409 면 `code`
        다. 참이 아닌 모든 경우(키 없음 · 꼴 틀림 · 다른 nonce · 다른 본문)는 증명이 아니다."""
        if not isinstance(answer, dict) or nonce is None or sent_sha256 is None:
            return False
        want = cpair.pair_mac(
            self._k,
            "rcm-leave-v1",
            "POST",
            "/worker/leave",
            str(int(status)),
            what,
            nonce,
            sent_sha256,
        )
        return cpair.same_mac(answer.get("leave_mac"), want)

    def register_proof(self, challenge: str, worker_session_id: str) -> dict[str, str]:
        """등록 본문의 `pair_proof`(§4.2 「등록 증명」)."""
        mac = cpair.register_proof_mac(self._k, self.pair_id, challenge, worker_session_id)
        return {"challenge": challenge, "mac": mac}


# ── 메인이 옮겨 간 것을 따라간다 (M9 PR2, docs/m9-workplan.md §4.2 · 결정 596 · 597) ──────────────
#
# 옛 메인 A 의 알림(503 `handed_over` + `to_url`)이 본선이다. 짝지은 기기는 `to_url` 이 같은
# 신원을 증명해야 옮기고(hello, 결정 310) 짝짓지 않은 기기는 A 의 알림을 믿는다(§9 의 위험).
# 알림을 놓친 짝지은 기기는 mDNS 로 다시 찾는다 — 증명하는 서버가 정확히 하나일 때만. 옮기면
# `server-moved.json` 을 쓰고 설정 파일은 고치지 않는다. 토큰은 증명받지 못한 서버로 가지 않는다.

#: 옛 메인이 은퇴하며 주는 503 의 코드(`to_url` 이 따른다)와 교체 중의 코드(기다린다)
HANDED_OVER = "handed_over"
HANDING_OVER = "handing_over"
SERVER_MOVED_FILE = "server-moved.json"
#: 한 번의 성공(2xx) 없이 이어서 따라가는 횟수의 끝 — 알림이 서로를 가리키는 고리(A → B → A)를
#: 막는다
MOVE_CHAIN_MAX = 3
#: 알림의 `to_url` 길이 상한
MOVED_URL_MAX = 2048
#: `server-moved.json` 의 크기 상한 — 우리가 쓴 파일은 수백 바이트다
MOVED_FILE_MAX_BYTES = 65536
#: 이 시간(초)이 지나면 「성공 없이 이어 옮긴 횟수」를 잊는다 — 임시로 서로를 가리킨 서버를 영영
#: 못 따라가게 되지 않는다
MOVE_CHAIN_RESET_SECONDS = 600.0
#: 다시 찾을 때 hello 를 보내는 후보의 상한(`remote_worker.PAIR_DISCOVERY_MAX` 와 같다)
DISCOVERY_CANDIDATES_MAX = 8


def _server_url_ok(url: Any) -> bool:
    """서버 주소로 쓸 수 있는 글인가 — http(s) · 호스트 있음 · 사용자 정보 · 질의 · 조각 없음 ·
    공백과 제어 문자 없음 · 포트가 읽힘. 알림은 믿지 못할 입력이다."""
    if not isinstance(url, str) or not url or len(url) > MOVED_URL_MAX:
        return False
    if not url.isascii() or any(c.isspace() or ord(c) < 32 or ord(c) == 127 for c in url):
        return False
    try:
        parts = urlsplit(url)
        if parts.port == 0:
            return False
    except ValueError:  # 읽히지 않는 포트
        return False
    return (
        parts.scheme in ("http", "https")
        and bool(parts.hostname)
        and not parts.username
        and not parts.password
        and not parts.query
        and not parts.fragment
    )


def moved_target(body: Any) -> str | None:
    """503 `handed_over` 본문의 `to_url`(끝의 `/` 뗀 것). 알림이 아니거나 주소를 믿을 수 없으면
    None — http(s) 가 아니거나 사용자 정보 · 질의 · 조각 · 제어 문자가 있으면 믿지 않는다(§4.2
    2)."""
    if not isinstance(body, dict) or body.get("code") != HANDED_OVER:
        return None
    url = body.get("to_url")
    return url.rstrip("/") if _server_url_ok(url) else None


def announced_target(e: BaseException) -> str | None:
    """옛 메인이 요청 하나에 알린 새 주소(힌트) — 503 `handed_over` 의 `to_url`, 또는 짝지은
    기기의 hello 가 받은 503 `handed_over`(은퇴한 서버는 hello 도 503 이라 토큰 요청에 닿지
    못한다). 믿는 근거는 아니다 — 짝지은 기기는 이 주소의 hello 증명을 받아야 하고 짝짓지 않은
    기기는 알림을 믿는다."""
    if isinstance(e, PairUnverified):
        return e.hello.moved_to
    if isinstance(e, ClientError) and e.status == 503:
        return moved_target(e.body)
    return None


def waits_for_handover(e: BaseException) -> bool:
    """교체 중의 503 `{"code": "handing_over"}` — 기동 요청이 연결 실패처럼 기다려야 하는 답 (§4.2
    9)."""
    return (
        isinstance(e, ClientError)
        and e.status == 503
        and isinstance(e.body, dict)
        and e.body.get("code") == HANDING_OVER
    )


def _server_key(url: str) -> tuple[str, str, int | None, str]:
    parts = urlsplit(_base_url(url))
    default = 443 if parts.scheme == "https" else 80
    try:
        port = parts.port or default
    except ValueError:
        port = None
    return parts.scheme, (parts.hostname or "").lower(), port, parts.path.rstrip("/")


def same_server(a: str, b: str) -> bool:
    """같은 서버 주소인가 — 끝의 `/` · 대소문자 · 기본 포트를 무시한다."""
    return _server_key(a) == _server_key(b)


def is_loopback_url(url: str) -> bool:
    """호스트가 루프백(`127.0.0.0/8` · `::1` · `localhost`)인가. 루프백 주소의 서버는 이 기계의
    서버라 다른 기계로 옮겨 갈 수 없다 — mDNS 로 따라가지 않는다(§4.2 3)."""
    if not url:
        return False
    host = (urlsplit(_base_url(url)).hostname or "").rstrip(".")
    if host == "localhost" or host.endswith(".localhost"):
        return True
    try:
        ip = ipaddress.ip_address(host.split("%", 1)[0])
        return ip.is_loopback or ip.is_unspecified
    except ValueError:
        pass
    try:  # `127.1` · 십진 · 십육진 — 운영체제가 읽는 IPv4 꼴
        v4 = ipaddress.IPv4Address(socket.inet_aton(host))
    except (OSError, ValueError):
        return False
    return v4.is_loopback or v4.is_unspecified


def read_server_moved(path: Path) -> dict[str, Any] | None:
    """`server-moved.json` 을 읽는다 — 모양이 틀리면 None(파일을 지우지는 않는다)."""
    try:
        with path.open("rb") as fh:
            raw = fh.read(MOVED_FILE_MAX_BYTES + 1)
        if len(raw) > MOVED_FILE_MAX_BYTES:
            return None  # 아주 큰 파일은 우리가 쓴 것이 아니다
        doc = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return None
    if not isinstance(doc, dict) or doc.get("v") != 1:
        return None
    if not isinstance(doc.get("from"), str) or not doc["from"] or not _server_url_ok(doc.get("to")):
        return None
    if doc.get("pair_id") is not None and not isinstance(doc.get("pair_id"), str):
        return None
    if not isinstance(doc.get("at"), str):
        return None
    chain = doc.get("chain", 1)  # 옛 파일에는 없다 — 한 번 옮긴 것으로 센다
    if isinstance(chain, bool) or not isinstance(chain, int) or chain < 0:
        return None
    return doc


def _moved_at_epoch(text: Any) -> float | None:
    """파일의 `at`(`%Y-%m-%dT%H:%M:%SZ`)의 epoch 초. 읽을 수 없으면 None."""
    try:
        return float(calendar.timegm(time.strptime(str(text), "%Y-%m-%dT%H:%M:%SZ")))
    except (ValueError, OverflowError):
        return None


def moved_chain(doc: dict[str, Any] | None, now: float) -> int:
    """파일이 세는 「성공 없이 이어 옮긴 횟수」. 앞 옮김에서 `MOVE_CHAIN_RESET_SECONDS` 가 지났거나
    읽을 수 없으면 0 이다. 시계는 부르는 쪽이 넘긴다(프로세스가 다시 떠도 파일이 사슬을 건넨다)."""
    if doc is None:
        return 0
    at = _moved_at_epoch(doc.get("at"))
    # 시계가 거꾸로 간 파일(`at` 이 지금보다 한참 뒤)도 오래된 것이다 — 아니면 사슬이 영영 안 잊힌다
    # mutcheck: m13-moved-chain-future-stamp
    stale = at is None or abs(now - at) > MOVE_CHAIN_RESET_SECONDS
    if stale:
        return 0
    return int(doc.get("chain", 1))


def move_chain_full(path: Path, now: float) -> bool:
    """방금 `MOVE_CHAIN_MAX` 번 옮겼나 — 그렇다면 다음 알림은 따르지 않는다(Python 워커의 메모리
    사슬과 같은 한도를 Rust 워커 · 앞단이 파일로 센다)."""
    return moved_chain(read_server_moved(path), now) >= MOVE_CHAIN_MAX


def write_server_moved(
    path: Path, *, frm: str, to: str, pair_id: str | None, at: str, chain: int = 1
) -> None:
    """`{v: 1, from, to, pair_id | null, at, chain}` 를 0600 으로 쓴다 — 임시 파일 → `fsync` →
    `os.replace`. `chain` 은 이어 옮긴 횟수다."""
    doc = {"v": 1, "from": frm, "to": to, "pair_id": pair_id, "at": at, "chain": chain}
    path.parent.mkdir(parents=True, exist_ok=True)
    # 임시 파일 이름은 쓸 때마다 고유하다 — heartbeat · 레인 · 보내는 스레드가 함께 옮겨도 서로의
    # 임시 파일을 밟지 않는다. mkstemp 는 0600 으로 만든다
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(json.dumps(doc, sort_keys=True))
            fh.flush()
            os.fsync(fh.fileno())
        os.replace(tmp, path)
    except BaseException:
        with contextlib.suppress(OSError):
            tmp.unlink()
        raise


def forget_server_moved(path: Path) -> None:
    with contextlib.suppress(OSError):
        path.unlink()


def remember_move(
    path: Path, *, configured: str, current: str, to: str, pair_id: str | None, at: str
) -> None:
    """옮긴 것을 적는다. `from` 은 설정의 글이다 — 앞서 옮긴 파일이 지금 서버를 `to` 로 가리키면
    그 파일의 `from` 을 이어 가서(A → B → C 의 `from` 은 A) 시작할 때 설정의 `server` 와 맞는다.
    쓰지 못해도 옮김은 이미 됐다 — 부르는 쪽이 오류를 받아 로그로 남긴다."""
    prev = read_server_moved(path)
    frm = prev["from"] if prev is not None and same_server(prev["to"], current) else configured
    # 사슬은 앞 옮김이 600초 안이면 하나 늘고 아니면 1 이다 — 시각은 새 `at` 이 잰다
    now_at = _moved_at_epoch(at)
    chain = 1 if now_at is None else moved_chain(prev, now_at) + 1
    write_server_moved(path, frm=frm, to=to, pair_id=pair_id, at=at, chain=chain)


def apply_server_moved(
    configured: str, path: Path, *, prove: Callable[[str], bool] | None = None
) -> tuple[str, dict[str, Any] | None]:
    """시작할 때의 규칙(§4.2 2): 파일의 `from` 이 설정의 `server` 와 같으면 `to` 를 쓴다. 다르면
    사람이 `server` 를 바꾼 것이다 — 파일을 무시하고 지운다. 짝지은 기기는 `to` 를 쓰기 전에 hello
    로 다시 증명받는다(`prove`) — 증명하지 못하면 설정의 주소로 시작한다(파일은 그대로). (쓸 주소,
    문서)."""
    doc = read_server_moved(path)
    if doc is None:
        return configured, None
    if not same_server(doc["from"], configured):  # mutcheck: m9-moved-file-ignores-from
        forget_server_moved(path)
        return configured, None
    if prove is not None and not prove(doc["to"]):
        return configured, None
    return doc["to"], doc


def apply_moved_to_config(
    cfg: Any, path: Path, *, prove: Callable[[str], bool] | None = None, skip: bool = False
) -> dict[str, Any] | None:
    """설정 하나(워커 · 클라이언트)에 `apply_server_moved` 를 한 번 적용한다. 설정의 글은
    `cfg.configured_server` 에 남는다 — 세션 폴더의 주인(`owner_of`)과 다음 `from` 이 그 글을
    본다. 두 번째 부름(앞단 `handoff` 가 `cmd_worker` 뒤에 또 부른다)은 같은 결과를 돌려주고
    아무것도 다시 안 한다. 서버가 비었거나 `auto` 면 쓸 것이 없다."""
    if getattr(cfg, "moved_applied", False):
        return getattr(cfg, "server_moved", None)
    cfg.moved_applied = True
    cfg.configured_server = cfg.server
    cfg.server_moved = None
    # 플래그 · 환경 변수로 한 번 준 주소는 설정의 글이 아니다 — 파일을 보지도 지우지도 쓰지도 않는다
    cfg.moved_skipped = skip
    if skip or cfg.server.strip().lower() in ("", "auto"):
        return None
    to, doc = apply_server_moved(cfg.server, path, prove=prove)
    if doc is not None:
        cfg.server = to
        cfg.server_moved = doc
    return doc


def pick_proving(gate: PairGate, urls: Iterable[str]) -> tuple[str | None, str]:
    """후보 최대 `DISCOVERY_CANDIDATES_MAX` 개에 hello — J1 이 정확히 하나면 (그 URL, "one"),
    아니면 (None, "none" · "ambiguous")(결정 310). 토큰은 hello 를 통과한 서버에만 간다."""
    cands = list(dict.fromkeys(str(u).rstrip("/") for u in urls if u))[:DISCOVERY_CANDIDATES_MAX]
    proved = []
    for u in cands:
        if gate.hello_at(u).verdict == "ok":  # mutcheck: m9-fixed-url-moves-without-proof
            proved.append(u)
    if len(proved) == 1:
        return proved[0], "one"
    return None, "ambiguous" if proved else "none"


def _lost_contact(e: ClientError) -> bool:
    """서버에 닿지 못했다(상태 0). 짝지은 기기의 hello 가 답을 받지 못한 것(J4)도 닿지 못한 것이다
    — 다른 신원이 답한 것(J2 · J3)과 끝내는 중 · 다른 서버로 가는 요청은 아니다."""
    if e.status != 0 or isinstance(e, (PairClosed, PairElsewhere)):
        return False
    if isinstance(e, PairUnverified):
        return e.hello.verdict == "unavailable" and e.hello.status == 0
    return True


def _resendable(method: str, e: ClientError) -> bool:
    """같은 요청을 다시 보내도 되나 — 읽기(GET), 서버가 실행하지 않았다고 답한 503, 토큰을
    보내기도 전에 막힌 것(hello 가 증명되지 않음), 나가지 않은 것이 확실한 연결 실패(`not_sent`).
    시한이 넘었거나 끊긴 쓰기(`POST /jobs`)는 서버가 받았을 수 있다 — 다시 보내면 잡이 둘이
    된다."""
    safe = (
        method == "GET"
        or e.status == 503
        or isinstance(e, (PairUnverified, PairElsewhere))
        or e.not_sent
    )
    return safe  # mutcheck: m9-submit-resent


class MoveFollower:
    """`Client._request` 가 503 `handed_over` · 연결 실패를 만났을 때 부르는 따라가기(§4.2 2 · 3 ·
    5).

    `__call__` 이 참이면 클라이언트의 서버(와 관문)를 바꿨다 — 부르는 쪽이 같은 요청을 한 번 다시
    보낸다. 짝짓지 않은 기기는 알림만 믿고 mDNS 를 쓰지 않는다(`candidates` 가 없다)."""

    def __init__(
        self,
        *,
        configured: str,
        moved_path: Path | None,
        candidates: Callable[[], Iterable[str]] | None,
        say: Callable[[str], None],
        now: Callable[[], str] | None = None,
    ):
        self.configured = configured
        self.moved_path = moved_path
        self.candidates = candidates
        self.say = say
        self.now = now or (lambda: time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime()))
        self.moves = 0
        self.moved_at = 0.0

    def settled(self) -> None:
        """요청 하나가 2xx 를 받았다 — 이어 따라가는 횟수를 센 것을 지운다."""
        self.moves = 0

    def __call__(self, client: Client, e: ClientError) -> bool:
        guard = getattr(client, "move_guard", None)
        if guard is not None and not guard():
            return False
        cur = client.server
        gate = client.pair
        hint = announced_target(e)
        if hint is not None:
            target = hint  # mutcheck: m9-wait-ignores-to-url
            proved = False
        elif self.candidates is not None and gate is not None and _lost_contact(e):
            if gate.hello_at(cur).verdict == "ok":
                return False  # 평범한 재시작이다 — 같은 서버를 다른 꼴의 주소로 다시 찾았을 뿐이다
            target, proved = self._find(gate), True
        else:
            return False
        if target is None or same_server(target, cur):
            return False
        if self.moves and time.monotonic() - self.moved_at > MOVE_CHAIN_RESET_SECONDS:
            self.moves = 0
        if self.moves >= MOVE_CHAIN_MAX:
            return False
        if gate is None and cur.startswith("https://") and target.startswith("http://"):
            return False  # 증명할 수 없는 기기는 https 에서 http 로 내려가지 않는다
        if gate is not None and not proved:
            # 짝지은 기기는 알림의 주소가 같은 신원을 증명해야 옮긴다 — 증명하지 못하면 토큰은
            # 가지 않는다
            if gate.hello_at(target).verdict != "ok":  # mutcheck: m9-client-moves-without-proof
                return False
        client.server = target
        if gate is not None:
            client.pair = gate.sibling(target)
            gate.stop()
        self.moves += 1
        self.moved_at = time.monotonic()
        self.say(f"server moved: {cur} → {target}")
        if self.moved_path is not None:
            pair_id = gate.pair_id if gate is not None else None
            try:
                remember_move(
                    self.moved_path,
                    configured=self.configured,
                    current=cur,
                    to=target,
                    pair_id=pair_id,
                    at=self.now(),
                )
            except OSError as err:
                self.say(f"cannot remember the move in {self.moved_path}: {err.strerror or err}")
        return True

    def _find(self, gate: PairGate) -> str | None:
        assert self.candidates is not None
        try:
            urls = list(self.candidates())
        except Exception:  # noqa: BLE001 — 찾기가 실패하면 「못 찾음」이다
            return None
        url, how = pick_proving(gate, urls)
        if how == "ambiguous":
            self.say(
                "several servers prove this machine's identity — a copied data_dir is not"
                " supported (decision 289)"
            )
        return url


class _Hashing:
    """흘려 올리는 본문을 보내면서 sha256 을 잰다(342 — 머신은 실제로 보낸 바이트를 해시한다)."""

    def __init__(self, inner: Any):
        self.inner = inner
        self.sha = hashlib.sha256()

    def read(self, n: int = -1) -> bytes:
        chunk = self.inner.read(n)
        if chunk:
            self.sha.update(chunk)
        return chunk


def _sent_sha256(body: Any) -> str:
    if isinstance(body, _Hashing):
        return body.sha.hexdigest()
    if isinstance(body, (bytes, bytearray)):
        return hashlib.sha256(bytes(body)).hexdigest()
    return hashlib.sha256(b"").hexdigest()


def _answer(status: int, raw: bytes) -> Any:
    """2xx 본문을 JSON 으로 읽는다. JSON 이 아니면(앞의 프록시 · 잘린 응답) 서버는 답했지만
    알아들을 수 없다 — 502 `ClientError` 로 바꿔 부르는 쪽이 다시 해 보게 한다(M5t-b P6-1 G4).
    `json.loads` 의 예외가 그대로 나가면 보내는 스레드가 죽는다."""
    try:
        return json.loads(raw)  # mutcheck: worker-2xx-not-json-escapes
    except ValueError as e:
        raise ClientError(502, f"HTTP {status} with an answer that is not JSON") from e


class _BlobStream:
    """`WorkerClient.blobs` 가 주는 읽기 전용 스트림. 읽다가 네트워크가 끊기면 상태 0 `ClientError`
    이고(tarfile 이 삼키지 못하는 예외라 그대로 올라간다), `finish()` 가 본문을 끝까지 읽어
    `Content-Length` 와 맞는지 본다."""

    def __init__(self, resp: Any, inner: Client, max_bytes: int | None = None) -> None:
        raw = resp.headers.get("Content-Length")
        self._expected = int(raw) if raw and raw.isdigit() else None
        self._resp = resp
        self._inner = inner
        self._seen = 0
        self._max = max_bytes

    def read(self, size: int = -1) -> bytes:
        try:
            data = self._resp.read(size) if size > 0 else self._resp.read()
        except (TimeoutError, urllib.error.URLError, http.client.HTTPException, OSError) as e:
            raise self._inner._unreachable(e) from e
        self._seen += len(data)
        if self._max is not None and self._seen > self._max:
            raise ClientError(502, "the blob answer is larger than the manifest allows")
        if not data and size != 0 and self._expected is not None and self._seen < self._expected:
            # 본문이 잘렸다 — tarfile 이 「읽을 수 없는 묶음」으로 먼저 보지 않게 끊김으로 올린다
            raise ClientError(
                0, f"blob download incomplete: {self._seen} of {self._expected} bytes"
            )
        return data

    def finish(self) -> None:
        while self.read(65536):
            pass
        if self._expected is not None and self._seen != self._expected:
            raise ClientError(
                0, f"blob download incomplete: {self._seen} of {self._expected} bytes"
            )


class WorkerClient:
    """원격 워커가 서버에 말하는 쪽(M5b-3) — `/worker/*` 만. 재시도는 없다(정책은 워커 루프가).

    `Client` 와 같은 `_request` 규칙: Bearer 토큰 · JSON 오류 본문의 `error` → `ClientError`.
    """

    def __init__(
        self,
        server: str,
        token: str,
        *,
        timeout: float = WORKER_REQUEST_TIMEOUT_SECONDS,
        pair_secret: str | None = None,
        clock: Callable[[], float] = time.monotonic,
        resolve: Callable[[str], Iterable[str]] | None = None,
        pool: str | None = None,
        recheck_wait: Callable[[float], Any] | None = None,
    ):
        #: 짝지은 워커의 신원 관문(M5t-c §4.3). 짝짓지 않았으면 None — 오늘 그대로
        self.pair: PairGate | None = (
            PairGate(server, pair_secret, clock=clock, resolve=resolve, recheck_wait=recheck_wait)
            if pair_secret
            else None
        )
        self._inner = Client(server, token, timeout=timeout, pair=self.pair, judge_401=False)
        self.server = self._inner.server
        self.token = token
        self.timeout = timeout
        #: 워커 세션 id(M5t-b 결정 260). spec 을 뺀 모든 `/worker/*` 요청이 싣는다 — JSON
        #: 본문은 `worker_session_id`, 본문이 없는 라우트는 `X-RCM-Worker-Session` 헤더로.
        #: 클라이언트 하나가 프로세스 하나의 세션이다. `RemoteWorker` 는 자기 세션으로 덮어쓴다
        self.session_id: str | None = secrets.token_hex(16)
        #: 이 워커의 풀(M5t-c §4.5 「질의 `pool`」). 있으면 `/worker/spec` 이 `?pool=` 로 싣는다 —
        #: 등록 전의 서버가 `default` 가 아니라 이 풀로 거르게. `rcm worker` · `--check` · doctor 가
        #: 설정의 풀(`WorkerConfig.pool`)을 넣는다(§13 「PR2」 4번).
        #: None 이면 오늘처럼 질의가 없다(서버는 등록 풀, 등록 전이면 `default` 로 거른다)
        self.pool: str | None = pool
        # claim · heartbeat 순번(결정 339-a). 부르는 쪽이 값을 주면 그것을 쓴다(`RemoteWorker`).
        # 안 주면 이 클라이언트가 센다 — 호출이 차례로 끝나므로 마지막 claim 번호가 끝난 claim 이다
        self._claim_seq = 0
        self._hb_seq = 0
        self._log_offsets: dict[int, int] = {}  # 잡마다 서버가 받은 로그 오프셋(결정 329)

    @property
    def token_closed(self) -> str | None:
        """끊기 표식을 본 뒤의 토큰 관문(M10 §4.3) — 안쪽 `Client` 의 값이다."""
        return self._inner.token_closed

    @token_closed.setter
    def token_closed(self, value: str | None) -> None:
        self._inner.token_closed = value

    def _session_headers(self) -> dict[str, str] | None:
        return {"X-RCM-Worker-Session": self.session_id} if self.session_id else None

    def _post(self, path: str, body: dict[str, Any], *, timeout: float | None = None) -> Any:
        if self.session_id is not None:
            body = {"worker_session_id": self.session_id, **body}
        status, _, raw = self._inner._request("POST", path, json_body=body, timeout=timeout)
        if status == 204 or not raw:
            return None
        return _answer(status, raw)

    def register(
        self,
        *,
        pool: str,
        lanes: int,
        host_name: str | None,
        version: str,
        host: dict[str, Any] | None = None,
        previous_sessions: list[str] | None = None,
        unverified_sessions: list[str] | None = None,
        pair_proof: dict[str, str] | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {
            "pool": pool,
            "lanes": lanes,
            "host_name": host_name,
            "version": version,
            # 워커 프로토콜 2(M5t-b §4.10) — 세션은 `_post` 가 싣는다
            "worker_protocol": 2,
            "previous_sessions": list(previous_sessions or []),
            "unverified_sessions": list(unverified_sessions or []),
        }
        if host is not None:
            body["host"] = host  # 호스트 사실(M5t-a §4.5) — 더하기만, 옛 서버는 무시한다
        if pair_proof is not None:
            body["pair_proof"] = pair_proof  # 짝지은 워커의 등록 증명(M5t-c §4.2) — 옛 서버는 무시
        return self._post("/worker/register", body)

    def spec(self) -> dict[str, Any]:
        """`GET /worker/spec` — 잴 프로브와 프리셋 요구 사항(M5n §4.2)."""
        status, _, raw = self._inner._request("GET", self._spec_path())
        return json.loads(raw) if raw else {}

    def _spec_path(self) -> str:
        if self.pool is None:
            return "/worker/spec"
        return "/worker/spec?pool=" + urllib.parse.quote(self.pool, safe="")

    def spec_answer(self) -> Any:
        """`GET /worker/spec` 의 본문 그대로(빈 본문은 None). `spec()` 은 빈 본문을 `{}` 로 바꿔
        워커 루프가 멈추지 않게 하지만, `rcm doctor` 는 그것을 「서버가 알아볼 수 없는 답을
        줬다」로 보여야 한다 — 빈 명세를 「올 프리셋 0개」로 읽지 않게."""
        return self._inner.get_json(self._spec_path())

    def capabilities(self, body: dict[str, Any]) -> dict[str, Any]:
        """`POST /worker/capabilities` — 이 워커가 잰 지문과 프리셋별 도구(M5n §4.2)."""
        return self._post("/worker/capabilities", body) or {}

    def claim(
        self, lane: int, wait_seconds: int = 0, *, claim_seq: int | None = None
    ) -> dict[str, Any] | None:
        """잡이 있으면 claim 응답, 없으면(204) None. long-poll 이라 타임아웃을 넉넉히 둔다.
        `claim_seq` 는 세션별 claim 순번이다(M5t-b 결정 339-a)."""
        if claim_seq is None:
            self._claim_seq += 1
            claim_seq = self._claim_seq
        body: dict[str, Any] = {"lane": lane, "wait_seconds": wait_seconds, "claim_seq": claim_seq}
        return self._post("/worker/claim", body, timeout=self.timeout + wait_seconds + 5)

    def heartbeat(
        self,
        jobs: list[int],
        host_sample: dict[str, Any] | None = None,
        *,
        seq: int | None = None,
        claims_settled: int | None = None,
        handover: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        """`seq` · `claims_settled` 는 목록을 찍은 순간의 값이다(M5t-b 결정 339-a). `handover` 는
        메인 교체의 대상일 때 러너의 진행(`{id, phase, done_bytes, total_bytes}`)이다(M9 §4.5)."""
        if seq is None:
            self._hb_seq += 1
            seq = self._hb_seq
        if claims_settled is None:
            claims_settled = self._claim_seq
        body: dict[str, Any] = {"jobs": list(jobs), "seq": seq, "claims_settled": claims_settled}
        if host_sample is not None:
            body["host_sample"] = host_sample
        if handover is not None:
            body["handover"] = handover
        return self._post("/worker/heartbeat", body) or {}

    # ── 메인 교체의 대상 쪽(M9 PR4, `docs/m9-workplan.md` §4.3 · §4.5) ──

    @staticmethod
    def _hq(hid: str, **query: str) -> str:
        pairs = {"id": hid, **query}
        return urllib.parse.urlencode(pairs)

    def handover_plan(self, hid: str) -> dict[str, Any]:
        """`GET /worker/handover/plan` — 옛 메인의 점검 자료."""
        return self._inner.get_json(f"/worker/handover/plan?{self._hq(hid)}") or {}

    def handover_files(self, hid: str, phase: str) -> list[dict[str, Any]]:
        """`GET /worker/handover/files?phase=copy|final` — 평문 목록 `[{path, size, mtime_ns}]`."""
        got = self._inner.get_json(f"/worker/handover/files?{self._hq(hid, phase=phase)}")
        return list(got) if isinstance(got, list) else []

    def handover_sum(self, hid: str, path: str) -> dict[str, Any]:
        """`GET /worker/handover/sum` — 옛 메인이 보낸 파일의 sha256."""
        return self._inner.get_json(f"/worker/handover/sum?{self._hq(hid, path=path)}") or {}

    def handover_boxes(self, hid: str) -> dict[str, Any]:
        """`GET /worker/handover/boxes` — 잠긴 상자 다섯(봉인 뒤에만)."""
        return self._inner.get_json(f"/worker/handover/boxes?{self._hq(hid)}") or {}

    def handover_answer(self, body: dict[str, Any]) -> dict[str, Any]:
        """`POST /worker/handover/answer` — 점검 답."""
        return self._post("/worker/handover/answer", body) or {}

    def handover_confirm(self, body: dict[str, Any]) -> dict[str, Any]:
        """`POST /worker/handover/confirm` — `pair.key` 를 가졌다는 증명."""
        return self._post("/worker/handover/confirm", body) or {}

    def handover_abort(self, body: dict[str, Any]) -> dict[str, Any]:
        """`POST /worker/handover/abort` — 대상 러너의 되돌림을 옛 메인에 알린다."""
        return self._post("/worker/handover/abort", body) or {}

    def handover_fetch(
        self,
        what: str,
        hid: str,
        dest: Path,
        *,
        path: str | None = None,
        on_bytes: Callable[[int], None] | None = None,
    ) -> tuple[int, str, str | None]:
        """`GET /worker/handover/file` · `db` 를 `dest` 에 흘려 받는다(`.part` → 교체).
        `(받은 바이트, 받으며 잰 sha256, 서버가 헤더로 준 sha256)`. `Content-Length` 와 다르면
        `ClientError`(잘린 파일을 놓지 않는다)."""
        query = self._hq(hid, path=path) if path is not None else self._hq(hid)
        headers = {"User-Agent": f"rcm/{__version__}", **(self._session_headers() or {})}
        nonce = self._inner._auth(headers, force=True)
        req = urllib.request.Request(
            self.server + f"/worker/handover/{what}?{query}", method="GET", headers=headers
        )
        dest.parent.mkdir(parents=True, exist_ok=True)
        # 임시 파일은 받는 자리 옆의 전용 폴더에만 둔다(O3) — 받은 트리의 `foo.part` 와 섞이지 않고,
        # 이름이 짧아 긴 경로에서도 늘지 않는다. 늘 새 이름이라 남이 미리 놓은 것을 따라 쓰거나
        # 비우지 않는다(`xb` 는 있으면 실패)
        # `dest` 가 이미 그 전용 폴더 안이면(러너가 옮기는 이름 공간 밖에서 받는다, M-e) 그대로 쓴다
        folder = dest.parent if dest.parent.name == PART_FOLDER else dest.parent / PART_FOLDER
        folder.mkdir(exist_ok=True)
        if _is_link_or_reparse(folder) or not folder.is_dir():
            raise OSError(f"{PART_FOLDER} is not a plain folder — nothing is downloaded into it")
        part = folder / f"{secrets.token_hex(6)}.part"
        created = False  # 이 부름이 만든 파일만 지운다 — 있던 이름에 실패했다면 남의 것이다
        digest = hashlib.sha256()
        received = 0
        try:
            with self._inner._open(req, timeout=max(self.timeout, 60.0)) as resp:
                raw = resp.headers.get("Content-Length")
                expected = int(raw) if raw and raw.isdigit() else None
                said = resp.headers.get("X-RCM-Sha256")
                with part.open("xb") as fh:  # mutcheck: handover-part-reuses-the-name
                    created = True
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        fh.write(chunk)
                        digest.update(chunk)
                        received += len(chunk)
                        if on_bytes is not None:
                            on_bytes(len(chunk))
        except urllib.error.HTTPError as e:
            _drop_part(part, created)
            raise self._inner._http_error(e, "GET", req, nonce, b"") from e
        except (TimeoutError, urllib.error.URLError, http.client.HTTPException) as e:
            _drop_part(part, created)
            raise self._inner._unreachable(e) from e
        except OSError:
            _drop_part(part, created)  # 디스크가 찼다 · 쓸 수 없다 — 부르는 쪽이 되돌린다
            raise
        if expected is not None and received != expected:
            _drop_part(part, created)
            raise ClientError(0, f"handover download incomplete: {received} of {expected} bytes")
        part.replace(dest)
        return received, digest.hexdigest(), said

    def download_tree(self, job_id: int, dest: Path) -> int:
        """`GET /worker/jobs/{id}/tree` 를 `dest` 에 흘려 받는다(`.part` → 교체). 받은 바이트 수.
        `Content-Length` 와 다르면 `ClientError`(잘린 다운로드로 자재화하지 않는다)."""
        url = self.server + f"/worker/jobs/{job_id}/tree"
        headers = {
            "User-Agent": f"rcm/{__version__}",
            "Accept": "application/gzip",
            **(self._session_headers() or {}),
        }
        nonce = self._inner._auth(headers, force=True)  # mutcheck: pair-gate-skipped-in-tree
        req = urllib.request.Request(url, method="GET", headers=headers)
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        received = 0
        try:
            with self._inner._open(req, timeout=max(self.timeout, 60.0)) as resp:
                expected_raw = resp.headers.get("Content-Length")
                expected = int(expected_raw) if expected_raw else None
                with part.open("wb") as fh:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        fh.write(chunk)
                        received += len(chunk)
        except urllib.error.HTTPError as e:
            part.unlink(missing_ok=True)
            raise self._inner._http_error(e, "GET", req, nonce, b"") from e
        except (TimeoutError, urllib.error.URLError, http.client.HTTPException, OSError) as e:
            part.unlink(missing_ok=True)
            raise self._inner._unreachable(e) from e
        if expected is not None and received != expected:
            part.unlink(missing_ok=True)
            raise ClientError(0, f"snapshot download incomplete: {received} of {expected} bytes")
        part.replace(dest)
        return received

    def manifest(self, job_id: int) -> Any:
        """`GET /worker/jobs/{id}/manifest` — 그 잡의 파일 목록 `{files, links}`(M11 §4.6). 세션은
        헤더로 싣는다. 본문이 JSON 이 아니면 502 `ClientError` 다."""
        headers = {
            "User-Agent": f"rcm/{__version__}",
            "Accept": "application/json",
            "Accept-Encoding": "gzip",  # 목록이 tar 보다 클 때가 있다. 옛 서버는 무시한다
            **(self._session_headers() or {}),
        }
        nonce = self._inner._auth(headers, force=True)
        req = urllib.request.Request(
            self.server + f"/worker/jobs/{job_id}/manifest", method="GET", headers=headers
        )
        try:
            with self._inner._open(req, timeout=max(self.timeout, 60.0)) as resp:
                raw = resp.read(MAX_MANIFEST_ANSWER + 1)  # 서버가 말한 크기를 믿지 않는다
                packed = (resp.headers.get("Content-Encoding") or "").lower() == "gzip"
                said = resp.headers.get("Content-Length")
        except urllib.error.HTTPError as e:
            raise self._inner._http_error(e, "GET", req, nonce, b"") from e
        except (TimeoutError, urllib.error.URLError, http.client.HTTPException, OSError) as e:
            raise self._inner._unreachable(e) from e
        if len(raw) > MAX_MANIFEST_ANSWER:
            raise ClientError(502, "the manifest answer is too large")
        if said and said.isdigit() and len(raw) < int(said):
            # 연결이 닫히며 본문이 잘리면 끊김이다(상태 0) — 「알아볼 수 없는 답」이 아니다
            raise ClientError(0, f"manifest download incomplete: {len(raw)} of {said} bytes")
        if packed:
            inflate = zlib.decompressobj(16 + zlib.MAX_WBITS)
            try:
                raw = inflate.decompress(raw, MAX_MANIFEST_ANSWER + 1)
            except zlib.error as e:
                raise ClientError(502, "the manifest answer is not valid gzip") from e
            if len(raw) > MAX_MANIFEST_ANSWER or inflate.unconsumed_tail:
                raise ClientError(502, "the manifest answer is too large")
        return _answer(200, raw)

    @contextlib.contextmanager
    def blobs(
        self, job_id: int, hashes: list[str], *, max_bytes: int | None = None
    ) -> Iterator[_BlobStream]:
        """`POST /worker/jobs/{id}/blobs` — 해시마다 내용을 멤버 이름 = 해시로 담은 tar.gz 를 흘려
        읽는 스트림(M11 §4.6). 본문은 `{"sha256": [...]}` 이고 세션은 헤더다(본문에 싣지 않는다).
        물려 받은 스트림은 `with` 안에서만 쓴다. 끊김(시간 초과 · 연결 오류 · 잘린 본문)은 상태 0
        `ClientError` 다 — 읽는 쪽이 되돌아가기가 아니라 끊김으로 본다. `max_bytes` 를 넘게 보내는
        서버는 502 `ClientError` 다(서버가 말한 `Content-Length` 도 믿지 않는다)."""
        body = json.dumps({"sha256": list(hashes)}).encode()
        headers = {
            "User-Agent": f"rcm/{__version__}",
            "Accept": "application/gzip",
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
            **(self._session_headers() or {}),
        }
        nonce = self._inner._auth(headers, force=True)
        req = urllib.request.Request(
            self.server + f"/worker/jobs/{job_id}/blobs", data=body, method="POST", headers=headers
        )
        try:
            resp = self._inner._open(req, timeout=max(self.timeout, 60.0))
        except urllib.error.HTTPError as e:
            raise self._inner._http_error(e, "POST", req, nonce, body) from e
        except (TimeoutError, urllib.error.URLError, http.client.HTTPException, OSError) as e:
            raise self._inner._unreachable(e) from e
        with resp:
            stream = _BlobStream(resp, self._inner, max_bytes)
            yield stream
            stream.finish()  # 다 읽었는지 — 잘린 본문으로 캐시를 채우지 않는다

    def phase(self, job_id: int, phase: str) -> dict[str, Any]:
        return self._post(f"/worker/jobs/{job_id}/phase", {"phase": phase}) or {}

    def log(self, job_id: int, data: bytes, offset: int | None = None) -> dict[str, Any]:
        """로그 조각 하나. `offset` 은 조각의 첫 바이트가 그 잡 스트림의 몇째 바이트인가(M5t-b
        결정 329) — 세션이 있으면 서버가 요구한다. 빈 본문은 오프셋 질의다(응답의 `offset`).
        주지 않으면 이 클라이언트가 그 잡에서 받은 마지막 `offset` 에 잇는다(덧붙임과 같은 뜻 —
        `RemoteWorker` 는 늘 준다)."""
        headers = dict(self._session_headers() or {})
        if offset is None and self.session_id is not None:
            offset = self._log_offsets.get(job_id, 0)
        if offset is not None:
            headers["X-RCM-Log-Offset"] = str(int(offset))
        status, _, raw = self._inner._request(
            "POST",
            f"/worker/jobs/{job_id}/log",
            data=data,
            content_length=len(data),
            content_type="application/octet-stream",
            timeout=max(self.timeout, 60.0),
            extra_headers=headers or None,
        )
        out = _answer(status, raw) if raw else {}
        got = out.get("offset") if isinstance(out, dict) else None
        if isinstance(got, int) and not isinstance(got, bool):
            self._log_offsets[job_id] = got
        return out

    def finish(
        self,
        job_id: int,
        outcome: str,
        exit_code: int | None,
        summary: str | None = None,
        *,
        artifacts: dict[str, Any] | None = None,
        finished_at: str | None = None,
        summary_code: str | None = None,
        summary_args: dict[str, Any] | None = None,
        group_gone: bool | None = None,
        log_bytes: int | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"outcome": outcome, "exit_code": exit_code}
        if log_bytes is not None:
            # 그 잡이 낸 스트림 전체 바이트(M5t-b §4.6) — 서버가 `log_complete` 를 정한다
            body["log_bytes"] = log_bytes
        if group_gone is not None:
            # 그 잡의 프로세스 그룹이 사라졌다는 확인(M5t-b 결정 330) — 모르면 싣지 않는다
            body["group_gone"] = group_gone
        if summary is not None:
            body["summary"] = summary
        if summary_code is not None:
            # 프로세스가 뜨기 전의 실패(`outcome.PREFLIGHT_CODES`) — 문자열 summary 로 우회하지
            # 않는다(M5j G4 · F2b). 서버는 아는 코드만 받고, 인자도 코드가 선언한 모양만 남긴다.
            body["summary_code"] = summary_code
            body["summary_args"] = dict(summary_args or {})
        if artifacts is not None:
            # 처분은 **있으면** 싣는다. 통째로 없으면 서버는 `unknown` 으로 읽는다(M5e §5).
            body["artifacts"] = artifacts
        if finished_at is not None:
            # 실행 종료 시각 — 수집·업로드 시간이 job_seconds 에 섞이지 않게(M5e §10)
            body["finished_at"] = finished_at
        return self._post(f"/worker/jobs/{job_id}/finish", body) or {}

    def upload_bundle(self, job_id: int, tar_path: Path) -> dict[str, Any]:
        """`PUT /worker/jobs/{id}/artifacts` — 모은 묶음을 흘려 올리고 영수증을 받는다(M5e §6).

        파일 객체를 그대로 넘긴다 — 기가 단위 묶음을 메모리에 올리지 않는다.
        """
        size = tar_path.stat().st_size
        with tar_path.open("rb") as fh:
            status, _headers, raw = self._inner._request(
                "PUT",
                f"/worker/jobs/{job_id}/artifacts",
                data=fh,
                content_length=size,
                content_type="application/x-tar",
                timeout=max(self.timeout, 300.0),
                extra_headers=self._session_headers(),
            )
        return _answer(status, raw) if raw else {}

    def bundle_status(self, job_id: int) -> dict[str, Any]:
        """`GET /worker/jobs/{id}/artifacts` — 모호한 finish 응답을 푼다(M5e §6)."""
        status, _headers, raw = self._inner._request(
            "GET", f"/worker/jobs/{job_id}/artifacts", extra_headers=self._session_headers()
        )
        return _answer(status, raw) if raw else {}

    def health(self) -> dict[str, Any]:
        return self._inner.health()

    def whoami(self) -> dict[str, Any]:
        return self._inner.whoami()


# ── 스냅샷 ───────────────────────────────────────────────────────────────────


@dataclass(frozen=True)
class Entry:
    """스냅샷 파일 하나 — manifest · 전체 tar · 부분 tar 의 **단일 출처**(M5)."""

    path: str
    mode: int
    size: int
    sha256: str
    kind: str  # "file" | "link" (실행 비트는 mode)
    target: str | None = None


@dataclass(frozen=True)
class Snapshot:
    root: Path
    files: tuple[str, ...]
    tree_hash: str
    base_sha: str | None
    dirty: bool | None
    repo: str | None
    tar_path: Path
    bytes: int
    entries: tuple[Entry, ...] = ()
    #: 체크아웃의 브랜치 이름. **표시용**이다 — 신원(`tree_hash`)에는 안 들어간다 (M5h)
    branch: str | None = None

    @property
    def total_bytes(self) -> int:
        return sum(e.size for e in self.entries if e.kind != "link")

    def manifest(self) -> dict[str, Any]:
        """서버 `POST /jobs/{id}/tree/manifest` 본문."""
        return {
            "files": [
                {"path": e.path, "mode": e.mode, "size": e.size, "sha256": e.sha256}
                for e in self.entries
                if e.kind != "link"
            ],
            "links": [
                {"path": e.path, "target": e.target} for e in self.entries if e.kind == "link"
            ],
        }


def _git_on_windows(root: Path, *args: str) -> bytes | None:
    return _ask_git_on_windows(root, *args)[0]


def _ask_git_on_windows(root: Path, *args: str) -> tuple[bytes | None, str]:
    """git 의 출력을 바이트로, 실패면 None 과 까닭 한 줄. 보내는 폴더에 든 `git.exe` 가 돌지 않게
    PATH 에서 찾은 경로로 띄운다(`gitops.git_command`)."""
    from remote_ci_monitor import gitops

    try:
        out = subprocess.run(
            [gitops.git_command(os.environ), "-C", str(root), *args],
            capture_output=True,
            timeout=120,
            check=False,
            env={**os.environ, "LC_ALL": "C"},
        )
    except subprocess.TimeoutExpired as e:
        return None, f"git did not answer in {e.timeout:g} seconds"
    except OSError as e:
        return None, e.strerror or type(e).__name__
    if out.returncode == 0:
        return out.stdout, ""
    said = out.stderr.decode("utf-8", errors="replace").strip().splitlines()
    return None, said[0] if said else f"git exited with {out.returncode}"


def _git(root: Path, *args: str) -> str | None:
    if winapi.IS_WINDOWS:  # 기본 인코딩이 UTF-8 이 아니다(M1)
        raw = _git_on_windows(root, *args)
        return None if raw is None else raw.decode("utf-8", errors="replace")
    try:
        out = subprocess.run(
            ["git", "-C", str(root), *args],
            capture_output=True,
            text=True,
            errors="replace",  # mutcheck: client-git-decode-strict
            timeout=60,
            check=False,
        )
    except (OSError, subprocess.TimeoutExpired):
        return None
    if out.returncode != 0:
        return None
    return out.stdout


def _git_candidates(root: Path) -> list[str] | None:
    """git 체크아웃이면 추적 + 무시되지 않은 미추적 파일 목록. 아니면 None."""
    if winapi.IS_WINDOWS:
        return _git_candidates_on_windows(root)
    if _git(root, "rev-parse", "--is-inside-work-tree") is None:
        return None
    raw = subprocess.run(
        ["git", "-C", str(root), "ls-files", "-z", "--cached", "--others", "--exclude-standard"],
        capture_output=True,
        timeout=120,
        check=False,
    )
    if raw.returncode != 0:
        return None
    return [p.decode("utf-8", errors="surrogateescape") for p in raw.stdout.split(b"\0") if p]


def _git_candidates_on_windows(root: Path) -> list[str] | None:
    """git 폴더인데 git 이 못 읽으면 `OSError` 다. None 을 주면 git 폴더가 아닌 것이 되어 무시한
    파일까지 모두 보낸다. git 폴더인지는 git 의 문구가 아니라 `.git` 이 있는가로 가른다 — 소유자가
    다르거나 git 이 없거나 답이 늦어도 있다."""
    inside, reason = _ask_git_on_windows(root, "rev-parse", "--is-inside-work-tree")
    if inside is None:
        dot_git = _git_above(root)
        if dot_git is None:
            return None
        raise OSError(f"git cannot read {dot_git} ({reason}), so the ignored files are not known")
    raw = _git_on_windows(root, "ls-files", "-z", "--cached", "--others", "--exclude-standard")
    if raw is None:
        raise OSError("git ls-files failed")
    return [p.decode("utf-8", errors="surrogateescape") for p in raw.split(b"\0") if p]


def _git_above(root: Path) -> Path | None:
    """`root` 나 그 위 폴더의 첫 `.git`(폴더나 파일). 있는지 알 수 없으면 있는 것으로 친다."""
    for folder in (root, *root.parents):
        try:
            os.lstat(folder / ".git")
        except (FileNotFoundError, NotADirectoryError):
            continue
        except OSError:
            pass
        return folder / ".git"
    return None


def _walk_on_windows(
    root: Path, rules: list[IgnoreRule], progress: Callable[[str], None] | None
) -> list[str]:
    """git 이 아닌 폴더의 파일. 정션은 트리 밖으로 이어지므로 들어가지 않고 이름을 알린다(M5b).
    `rules` 가 빼는 폴더의 이름은 말하지 않는다."""
    out: list[str] = []
    skipped: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        rel = Path(dirpath).relative_to(root).as_posix()
        prefix = "" if rel == "." else rel + "/"
        links = {d for d in dirnames if winfiles.is_reparse(os.path.join(dirpath, d))}
        dirnames[:] = [d for d in dirnames if d != ".git" and d not in links]
        skipped += [prefix + d for d in links if not is_ignored(prefix + d, rules, is_dir=True)]
        out += [prefix + name for name in filenames]
    _say_skipped_folders(skipped, progress)
    return out


def _say_skipped_folders(folders: list[str], progress: Callable[[str], None] | None) -> None:
    """한 줄로. pnpm 의 `node_modules` 처럼 정션이 수천 개인 폴더가 있다."""
    if not folders or not progress:
        return
    names = ", ".join(sorted(folders)[:5]) + (", …" if len(folders) > 5 else "")
    progress(
        f"snapshot: skipping {len(folders)} linked folder(s), "
        f"the files behind a junction are not sent: {names}"
    )


def _entries_on_windows(
    root: Path, files: list[str], *, is_git: bool, progress: Callable[[str], None] | None
) -> dict[str, Entry]:
    """보낼 파일 · 링크를 경로별로. 실행 비트와 링크는 git 목록에서 오고 git 이 모르는 파일은 100644
    다(결정 461). 정션 너머의 파일(`git ls-files` 는 그것도 준다)과 밖을 가리키는 링크는 빼고 이름을
    말한다."""
    modes: dict[str, int] = {}
    if is_git:
        raw = _git_on_windows(root, "ls-files", "-s", "-z")
        if raw is None:  # 빈 목록으로 치면 실행 비트가 모두 사라진 트리를 보낸다
            raise OSError("git ls-files failed")
        modes = index_modes(raw)
        files = _outside_junctions(root, files, progress)
    text_links: bool | None = None  # git 이 링크를 글 파일로 두는 저장소인가
    out: dict[str, Entry] = {}
    for rel in files:
        path = root / rel
        mode = modes.get(rel, 0o100644)
        target = None
        if os.path.islink(path):
            target = os.readlink(path).replace("\\", "/")
        elif mode == 0o120000:
            if text_links is None:
                answer = _git(root, "config", "--type=bool", "core.symlinks")
                text_links = answer is not None and answer.strip() == "false"
            if text_links:
                target = path.read_bytes().decode("utf-8", errors="surrogateescape")
        if target is None:
            digest = _digest(path)[1]
            exact = normalize_mode(0o644 if mode == 0o120000 else mode, is_symlink=False)
            out[rel] = Entry(rel, exact, os.path.getsize(path), digest, "file")
            continue
        reason = link_problem(rel, target)
        if reason is None:
            digest = hashlib.sha256(target.encode("utf-8", errors="surrogateescape")).hexdigest()
            out[rel] = Entry(rel, 0o120000, 0, digest, "link", target)
        elif progress:
            progress(f"snapshot: skipping symlink {rel} -> {target} ({reason})")
    return out


def _outside_junctions(
    root: Path, files: list[str], progress: Callable[[str], None] | None
) -> list[str]:
    """정션인 폴더 아래의 파일을 뺀 목록."""
    behind: dict[str, str] = {"": ""}  # 폴더 → 그 위(자신 포함)의 첫 정션, 없으면 빈 글자

    def junction_above(folder: str) -> str:
        if folder not in behind:
            above = junction_above(folder.rpartition("/")[0])
            behind[folder] = above or (folder if winfiles.is_reparse(root / folder) else "")
        return behind[folder]

    kept = [rel for rel in files if not junction_above(rel.rpartition("/")[0])]
    _say_skipped_folders(sorted({name for name in behind.values() if name}), progress)
    return kept


def _add_on_windows(tar: tarfile.TarFile, root: Path, entry: Entry) -> None:
    """디스크의 모드와 종류가 아니라 `entry` 의 것으로 담는다 — 목록과 tar 가 같은 트리를 말한다."""
    info = tarfile.TarInfo(entry.path)
    if entry.target is not None:
        info.type, info.linkname = tarfile.SYMTYPE, entry.target
        tar.addfile(info)
        return
    info.mode = entry.mode & 0o777
    with (root / entry.path).open("rb") as fh:
        st = os.fstat(fh.fileno())
        info.size, info.mtime = st.st_size, int(st.st_mtime)
        tar.addfile(info, fh)


def _walk_candidates(root: Path) -> list[str]:
    out: list[str] = []
    for dirpath, dirnames, filenames in os.walk(root):
        dirnames[:] = [d for d in dirnames if d != ".git"]
        rel_dir = Path(dirpath).relative_to(root)
        for name in filenames:
            out.append(str(rel_dir / name) if str(rel_dir) != "." else name)
    return out


def _digest(path: Path) -> tuple[int, str]:
    st = path.lstat()
    if os.path.islink(path):
        target = os.readlink(path)
        return normalize_mode(st.st_mode, is_symlink=True), hashlib.sha256(
            target.encode()
        ).hexdigest()
    h = hashlib.sha256()
    with path.open("rb") as fh:
        for chunk in iter(lambda: fh.read(1 << 20), b""):
            h.update(chunk)
    return normalize_mode(st.st_mode, is_symlink=False), h.hexdigest()


def _link_stays_inside(root: Path, rel: str, progress: Callable[[str], None] | None) -> bool:
    """밖을 가리키는 심링크(절대 경로 · `..` 탈출)는 서버가 거부한다 — 미리 이름을 말하고 뺀다."""
    path = root / rel
    if not os.path.islink(path):
        return True
    target = os.readlink(path)
    if os.path.isabs(target):
        reason = "absolute target"
    else:
        joined = os.path.normpath(os.path.join(os.path.dirname(rel), target))
        reason = "points outside the tree" if joined.startswith("..") else ""
    if not reason:
        return True
    if progress:
        progress(f"snapshot: skipping symlink {rel} -> {target} ({reason})")
    return False


def _tar_filter(info: tarfile.TarInfo) -> tarfile.TarInfo:
    # 사용자 이름·uid 는 빌드 머신과 무관하고 개인정보다 — 비운다
    info.uid = info.gid = 0
    info.uname = info.gname = ""
    return info


def make_snapshot(
    root: Path,
    *,
    excludes: list[str] | None = None,
    tar_dir: Path | None = None,
    progress: Callable[[str], None] | None = None,
) -> Snapshot:
    """작업 트리를 tar.gz 로. `.rcmignore` + `--exclude` 적용. tar_path 는 호출자가 지운다."""
    root = root.resolve()
    rules = []
    ignore_file = root / RCMIGNORE
    if ignore_file.is_file():
        rules = parse_ignore(ignore_file.read_text(encoding="utf-8", errors="replace"))
    for pat in excludes or []:
        rule = parse_ignore_pattern(pat)
        if rule is not None:
            rules.append(rule)
    candidates = _git_candidates(root)
    is_git = candidates is not None
    if candidates is None and winapi.IS_WINDOWS:
        candidates = _walk_on_windows(root, rules, progress)
    if candidates is None:
        candidates = _walk_candidates(root)
    # `git ls-files --others` 는 안에 자기 `.git` 이 있는 디렉터리(중첩 checkout · worktree)를
    # `dir/` 로 준다 — 파일이 아니라 열 수 없고 그 안은 이 트리의 일부도 아니다(실배치에서
    # `snapshot failed: Is a directory` 로 발견). 빼고 이름을 말한다.
    nested = [c[:-1] for c in candidates if c.endswith("/")]
    candidates = [c for c in candidates if not c.endswith("/")]
    if nested and progress:
        for rel in nested[:5]:
            progress(f"snapshot: skipping nested checkout {rel}/ (its own .git)")
    files = select_files(candidates, rules=rules, present=lambda p: os.path.lexists(root / p))
    on_windows: dict[str, Entry] = {}
    if winapi.IS_WINDOWS:
        on_windows = _entries_on_windows(root, files, is_git=is_git, progress=progress)
        files = list(on_windows)  # 밖을 가리키는 링크는 이미 뺐다
    else:
        files = [rel for rel in files if _link_stays_inside(root, rel, progress)]
    if progress:
        progress(f"snapshot: {len(files)} files")
        if not is_git and len(files) > 200:
            progress(
                f"snapshot: {root} is not a git checkout — everything under it is included; "
                "add a .rcmignore or use --dir"
            )
    entries: list[tuple[str, int, str]] = []
    full: list[Entry] = []
    for rel in files:
        if rel in on_windows:
            full.append(on_windows[rel])
            entries.append((rel, on_windows[rel].mode, on_windows[rel].sha256))
            continue
        mode, digest = _digest(root / rel)
        entries.append((rel, mode, digest))
        path = root / rel
        if os.path.islink(path):
            full.append(Entry(rel, mode, 0, digest, "link", os.readlink(path)))
        else:  # 실행 비트는 mode 가 말한다 — kind 는 file | link 둘뿐
            full.append(Entry(rel, mode, os.path.getsize(path), digest, "file"))
    th = tree_hash(entries)
    base_sha = dirty = repo = branch = None
    if is_git:
        head = _git(root, "rev-parse", "HEAD")
        base_sha = head.strip() if head else None
        # 표시용이다 — `tree_hash` 에도 합류 신원에도 안 들어간다(M5h §4.2). detached 면
        # `git` 이 문자열 `HEAD` 를 준다: 그건 브랜치 이름이 아니라 「없다」다.
        head_ref = _git(root, "rev-parse", "--abbrev-ref", "HEAD")
        name = head_ref.strip() if head_ref else ""
        branch = name if name and name != "HEAD" else None
        status = _git(root, "status", "--porcelain", "--untracked-files=all")
        dirty = bool(status.strip()) if status is not None else None
        remote = _git(root, "remote", "get-url", "origin")
        repo = remote.strip() if remote else None
    fd, tmp_name = tempfile.mkstemp(prefix="rcm-tree-", suffix=".tar.gz", dir=tar_dir)
    os.close(fd)
    tar_path = Path(tmp_name)
    with tarfile.open(tar_path, "w:gz", compresslevel=6) as tf:
        for entry in on_windows.values():
            _add_on_windows(tf, root, entry)
        for rel in files if not on_windows else ():
            tf.add(root / rel, arcname=rel, recursive=False, filter=_tar_filter)
    size = tar_path.stat().st_size
    if progress:
        progress(f"snapshot: {size / 1e6:.1f} MB · tree {th[:12]}")
    return Snapshot(
        root=root,
        files=tuple(files),
        tree_hash=th,
        base_sha=base_sha,
        dirty=dirty,
        repo=repo,
        branch=branch,
        tar_path=tar_path,
        bytes=size,
        entries=tuple(full),
    )


# ── HTTP ─────────────────────────────────────────────────────────────────────


class _Reader:
    """파일을 청크로 읽어 주며 진행률 콜백을 부른다(urllib 이 data 로 받는다)."""

    def __init__(self, fh, total: int, progress: Callable[[int, int], None] | None):
        self.fh = fh
        self.total = total
        self.sent = 0
        self.progress = progress

    def read(self, n: int = -1) -> bytes:
        chunk = self.fh.read(n if n and n > 0 else 1 << 16)
        if chunk:
            self.sent += len(chunk)
            if self.progress:
                self.progress(self.sent, self.total)
        return chunk

    def __len__(self) -> int:
        return self.total


class _NoRedirect(urllib.request.HTTPRedirectHandler):
    """3xx 를 따라가지 않는다 — 응답은 `HTTPError(3xx)` 로 올라온다."""

    def redirect_request(self, req, fp, code, msg, headers, newurl):  # noqa: D401
        return None


_NO_REDIRECT = urllib.request.build_opener(_NoRedirect)


class Client:
    cache_supported: bool | None = None  # 마지막 submit 응답의 cache 플래그(모르면 None)

    def __init__(
        self,
        server: str,
        token: str | None = None,
        *,
        timeout: float = 15.0,
        follow_redirects: bool = True,
        pair: PairGate | None = None,
        judge_401: bool = True,
    ):
        if not server:
            raise ClientError(0, "no server configured (use --server, RCM_SERVER or client.toml)")
        if "://" not in server:
            server = "http://" + server
        self.server = server.rstrip("/")
        self.token = token
        self.timeout = timeout
        # `rcm shelf get` 은 남의 서버 주소도 받는다 — 그 서버가 다른 곳으로 보내도 따라가지
        # 않는다(M5p §16). 나머지 명령은 오늘 그대로다
        self.follow_redirects = follow_redirects
        #: 짝지은 머신의 신원 관문(M5t-c §4.3). 있으면 토큰 요청은 관문 · nonce · 리디렉트 안 따름
        self.pair = pair
        #: 요청 하나가 답을 받았다 — 그 뒤의 J2 · J3 은 「무엇인가 한 뒤」다(V1-4)
        self.sent = False
        #: 짝지은 클라이언트의 401 칸(§4.3 V1-4)을 여기서 판정하나. 워커는 자기 판정 표(J6 ·
        #: J6′)가 있으므로 끈다(`WorkerClient`)
        self.judge_401 = judge_401
        #: 끊기 표식을 본 뒤의 관문(M10 §4.3). None 이 아니면 토큰을 싣는 요청은 `token_allowed`
        #: 가 허락한 것뿐이다 — `"leaving"` 은 기기 줄 읽기 · 끊기 · 교체 라우트만, `"left"` 는 없다
        self.token_closed: str | None = None
        #: 마지막 토큰 요청의 nonce 와 보낸 본문의 sha256 — 거절 · 끊기 답의 MAC 을 맞춰 볼 때 쓴다
        self.last_nonce: str | None = None
        self.last_sent_sha256: str | None = None
        #: 메인이 옮겨 간 것을 따라가는 곳(M9 PR2, `MoveFollower`). 없으면 오늘 그대로다
        self.follower: MoveFollower | None = None
        #: 기다리는 명령이 「마지막으로 본 잡이 있을 때만 옮긴다」를 걸 때 쓴다. 거짓이면 옮기지
        #: 않는다
        self.move_guard: Callable[[], bool] | None = None

    def _open(self, req: urllib.request.Request, *, timeout: float) -> Any:
        # 부를 때마다 고른다 — 시험이 `urllib.request.urlopen` 을 갈아 끼우는 자리를 지킨다.
        # 짝지은 머신은 리디렉트를 따르지 않는다(309) — 토큰을 다른 호스트로 실어 나르지 않게
        if self.follow_redirects and self.pair is None:  # mutcheck: paired-follows-redirect
            return urllib.request.urlopen(req, timeout=timeout)
        return _NO_REDIRECT.open(req, timeout=timeout)

    def _open_always(self, req: urllib.request.Request, *, timeout: float) -> Any:
        """오늘 언제나 리디렉트를 따르던 자리(묶음 받기 · 이벤트 — F40). 짝지은 머신만 따르지
        않는다. 옛 머신은 오늘 그대로다(PI37)."""
        if self.pair is None:
            return urllib.request.urlopen(req, timeout=timeout)
        return _NO_REDIRECT.open(req, timeout=timeout)

    def _auth(
        self, headers: dict[str, str], *, force: bool = False, path: str | None = None
    ) -> str | None:
        """토큰을 싣는다(F19 의 자리마다). 짝지은 머신은 관문을 먼저 지나고(`PairGate.ensure` — J1
        이 아니면 `PairUnverified`, 토큰은 나가지 않는다) 요청마다 새 nonce 를 싣는다. 실은
        nonce(짝짓지 않았으면 None). `force` 는 토큰 없는 호출도 `Bearer` 를 싣던 자리(트리 ·
        묶음 받기). `path` 는 끊는 중 관문(`token_closed`)이 어느 요청인지 아는 자리다."""
        if not self.token and not force:
            return None
        if self.token_closed is not None and not token_allowed(self.token_closed, path):
            raise PairClosed(self.token_closed)  # mutcheck: leave-token-gate-open
        nonce = None
        if self.pair is not None:
            try:
                self.pair.ensure(self.server)
            except PairUnverified as e:
                e.after_send = self.sent
                raise
            nonce = secrets.token_hex(32)  # mutcheck: reject-nonce-not-fresh
            headers[NONCE_HEADER] = nonce
        headers["Authorization"] = f"Bearer {self.token}"
        return nonce

    def _http_error(
        self, e: urllib.error.HTTPError, method: str, req: Any, nonce: str | None, body: Any
    ) -> ClientError:
        """HTTP 오류 답 → `ClientError`. 오류 본문은 `CLIENT_ERROR_BODY_MAX` 까지만 읽고 파싱 예외
        전부(`RecursionError` 포함)를 빈 본문으로 둔다(F62). 짝지은 머신의 401 · 403 · 409 는
        `reject_verified` 를 단다(340 · 342)."""
        try:
            payload = e.read(CLIENT_ERROR_BODY_MAX)
        except (OSError, http.client.HTTPException, ValueError):
            payload = b""
        try:
            parsed = json.loads(payload) if payload else {}
        except (ValueError, RecursionError):
            parsed = {}
        if not isinstance(parsed, dict):
            parsed = {}
        msg = parsed.get("error")
        err = ClientError(e.code, msg if isinstance(msg, str) and msg else f"HTTP {e.code}", parsed)
        if self.pair is not None and nonce is not None and e.code in (401, 403, 409):
            path = str(getattr(req, "selector", "")).split("?", 1)[0]
            err.reject_verified = self.pair.reject_verified(
                method, path, e.code, parsed, nonce, _sent_sha256(body)
            )
            if e.code == 401 and self.judge_401:
                return self._pair_401(err)
        return err

    def _pair_401(self, err: ClientError) -> ClientError:
        """짝지은 클라이언트가 받은 401(§4.3 「짝지은 클라이언트」의 401 칸). 검증되면 오늘의 401
        처리에 「rejected this token」 문장을 단다. 검증되지 않으면 새 hello 를 한다 — J1 이면 「401
        without proof」, 아니면 그 hello 의 판정(`PairUnverified`)이다. 「무엇인가 한 뒤」인지는
        이 401 을 받기 전의 `sent` 로 본다."""
        assert self.pair is not None
        if err.reject_verified:  # mutcheck: client-401-unproved-taken-as-revoked
            out = ClientError(401, PAIR_TOKEN_REJECTED, err.body)
            out.reject_verified = True
            return out
        self.pair.invalidate()
        h = self.pair.hello()
        if h.verdict != "ok":
            pe = PairUnverified(h)
            pe.after_send = self.sent
            return pe
        out = ClientError(401, PAIR_401_UNPROVED, err.body)
        out.reject_verified = False
        return out

    def _unreachable(self, e: BaseException) -> ClientError:
        if self.pair is not None:
            self.pair.invalidate()  # J11 — 다시 닿으면 첫 토큰 요청 앞에 hello
        reason = getattr(e, "reason", None) or e
        err = ClientError(0, f"cannot reach {self.server}: {reason}")
        err.not_sent = isinstance(reason, (ConnectionRefusedError, socket.gaierror)) or getattr(
            reason, "errno", None
        ) in (errno.ECONNREFUSED, errno.ENETUNREACH, errno.EHOSTUNREACH, errno.EADDRNOTAVAIL)
        return err

    def _request(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        data: Any = None,
        content_length: int | None = None,
        timeout: float | None = None,
        content_type: str | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        """요청 하나. 메인이 옮겨 갔으면(503 `handed_over` · 닿지 않음) 따라간 뒤 같은 요청을 한
        번 다시 보낸다 — 흘려 올리는 본문(`data`)은 다시 보낼 수 없어 따라가지 않는다."""
        sent = {
            "json_body": json_body,
            "data": data,
            "content_length": content_length,
            "timeout": timeout,
            "content_type": content_type,
            "extra_headers": extra_headers,
        }
        try:
            out = self._request_once(method, path, **sent)
        except ClientError as e:
            follower = self.follower
            if follower is None or data is not None or not _resendable(method, e):
                raise
            if not follower(self, e):
                raise
            out = self._request_once(method, path, **sent)
        if self.follower is not None:
            self.follower.settled()
        return out

    def _request_once(
        self,
        method: str,
        path: str,
        *,
        json_body: Any = None,
        data: Any = None,
        content_length: int | None = None,
        timeout: float | None = None,
        content_type: str | None = None,
        extra_headers: dict[str, str] | None = None,
    ) -> tuple[int, dict[str, str], bytes]:
        url = self.server + path
        headers = {"User-Agent": f"rcm/{__version__}", "Accept": "application/json"}
        if extra_headers:
            headers.update(extra_headers)
        nonce = self._auth(headers, path=path)
        self.last_nonce = nonce  # 끊기 답의 `leave_mac` 을 그 요청의 nonce 로 확인한다(M10)
        body: Any = None
        if json_body is not None:
            body = json.dumps(json_body).encode()
            headers["Content-Type"] = "application/json"
            headers["Content-Length"] = str(len(body))
        elif data is not None:
            body = data
            if nonce is not None and not isinstance(data, (bytes, bytearray)):
                body = _Hashing(data)  # 흘려 올리는 본문은 보내면서 해시한다(342)
            headers["Content-Type"] = content_type or "application/octet-stream"
            if content_length is not None:
                headers["Content-Length"] = str(content_length)
        elif method in ("POST", "PUT"):
            body = b""
            headers["Content-Length"] = "0"
        self.last_sent_sha256 = _sent_sha256(body)
        req = urllib.request.Request(url, data=body, method=method, headers=headers)
        try:
            with self._open(req, timeout=timeout or self.timeout) as resp:
                out = resp.status, dict(resp.headers), resp.read()
            self.sent = True
            return out
        except urllib.error.HTTPError as e:
            # 401 칸(V1-4)은 이 답을 받기 전의 `sent` 를 본다 — 그래서 판정이 먼저다
            err = self._http_error(e, method, req, nonce, body)
            self.sent = True
            raise err from e
        except (TimeoutError, urllib.error.URLError, http.client.HTTPException, OSError) as e:
            raise self._unreachable(e) from e

    def artifacts(self, job_id: int) -> dict[str, Any]:
        """`GET /jobs/{id}/artifacts` — 보호 문서(매니페스트 포함, M5e §6)."""
        return self.get_json(f"/jobs/{job_id}/artifacts") or {}

    def ack_artifacts(self, job_id: int, bundle_sha256: str) -> dict[str, Any]:
        """`POST /jobs/{id}/artifacts/ack` — 트리에 **적용까지 끝낸 뒤에** 보낸다(M5e §7)."""
        return (
            self.post_json(f"/jobs/{job_id}/artifacts/ack", {"bundle_sha256": bundle_sha256}) or {}
        )

    def download_bundle(self, job_id: int, dest: Path) -> int:
        """아카이브를 `dest` 에 흘려 받는다(`.part` → 교체). 받은 바이트 수.

        `Content-Length` 와 다르면 `ClientError` — 잘린 묶음을 트리에 풀지 않는다.
        """
        url = self.server + f"/jobs/{job_id}/artifacts/archive"
        headers = {"User-Agent": f"rcm/{__version__}", "Accept": "application/x-tar"}
        nonce = self._auth(headers, force=True)  # mutcheck: pair-gate-skipped-in-bundle
        req = urllib.request.Request(url, method="GET", headers=headers)
        dest.parent.mkdir(parents=True, exist_ok=True)
        part = dest.with_name(dest.name + ".part")
        received = 0
        try:
            with self._open_always(req, timeout=max(self.timeout, 60.0)) as resp:
                raw = resp.headers.get("Content-Length")
                expected = int(raw) if raw else None
                with part.open("wb") as fh:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        fh.write(chunk)
                        received += len(chunk)
        except urllib.error.HTTPError as e:
            part.unlink(missing_ok=True)
            raise self._http_error(e, "GET", req, nonce, b"") from e
        except (TimeoutError, urllib.error.URLError, http.client.HTTPException, OSError) as e:
            part.unlink(missing_ok=True)
            raise self._unreachable(e) from e
        if expected is not None and received != expected:
            part.unlink(missing_ok=True)
            raise ClientError(0, f"artifact download incomplete: {received} of {expected} bytes")
        part.replace(dest)
        return received

    def download(
        self, path: str, dest: Path, *, timeout: float | None = None, max_bytes: int | None = None
    ) -> int:
        """`GET <path>` 의 바이트를 `dest` 에 흘려 받는다(보관함 파일 · zip, M5p §16).
        받은 바이트 수를 돌려준다.

        토큰은 있을 때만 싣는다(보관함은 읽기 규칙이다). `Content-Length` 와 다르면 `ClientError`
        — 잘린 파일을 쓰지 않는다. 리다이렉트는 이 클라이언트의 규칙을 따른다. `max_bytes` 를
        넘으면(선언이든 실제든) 그 자리에서 멈추고 본문 `{"too_big": true}` 의 `ClientError`."""
        headers = {"User-Agent": f"rcm/{__version__}"}
        nonce = self._auth(headers)  # mutcheck: pair-gate-skipped-in-download
        req = urllib.request.Request(self.server + path, method="GET", headers=headers)
        received = 0
        try:
            with self._open(req, timeout=timeout or max(self.timeout, 60.0)) as resp:
                raw = resp.headers.get("Content-Length")
                expected = int(raw) if raw else None
                if max_bytes is not None and expected is not None and expected > max_bytes:
                    raise ClientError(
                        0, f"download bigger than {max_bytes} bytes", {"too_big": True}
                    )
                with dest.open("wb") as fh:
                    while True:
                        chunk = resp.read(65536)
                        if not chunk:
                            break
                        received += len(chunk)
                        if max_bytes is not None and received > max_bytes:
                            raise ClientError(
                                0, f"download bigger than {max_bytes} bytes", {"too_big": True}
                            )
                        fh.write(chunk)
        except urllib.error.HTTPError as e:
            raise self._http_error(e, "GET", req, nonce, b"") from e
        except (TimeoutError, urllib.error.URLError, http.client.HTTPException, OSError) as e:
            raise self._unreachable(e) from e
        if expected is not None and received != expected:
            raise ClientError(0, f"download incomplete: {received} of {expected} bytes")
        return received

    def get_json(self, path: str, *, timeout: float | None = None) -> Any:
        _, _, body = self._request("GET", path, timeout=timeout)
        return json.loads(body) if body else None

    def post_json(self, path: str, obj: Any = None, *, timeout: float | None = None) -> Any:
        _, _, body = self._request(
            "POST", path, json_body=obj if obj is not None else {}, timeout=timeout
        )
        return json.loads(body) if body else None

    def delete_json(self, path: str, *, timeout: float | None = None) -> Any:
        _, _, body = self._request("DELETE", path, timeout=timeout)
        return json.loads(body) if body else None

    # ── API ──

    def health(self) -> dict[str, Any]:
        """`GET /api/health`. 503 은 「서버가 아프다」이지 문서가 없다는 뜻이 아니다 — janitor
        stale · worker down 에도 본문(`ok: false` · `error` · `version` · `client_wheel`)은
        그대로 오므로, 그 본문을 돌려준다(M5l L3). 다른 오류는 그대로 `ClientError`."""
        try:
            return self.get_json("/api/health")
        except ClientError as e:
            if e.status == 503 and "version" in e.body:
                return e.body
            raise

    def whoami(self) -> dict[str, Any]:
        return self.get_json("/api/whoami")

    # ── 메인 교체(M9 PR4) — 관리자 토큰으로 A 의 `/api/handover*` 를 부른다 ──

    def handover_get(self) -> dict[str, Any]:
        """`GET /api/handover` — `{handover, last}`."""
        return self.get_json("/api/handover") or {}

    def handover_offer(self, target: str) -> dict[str, Any]:
        """`POST /api/handover {target}` — 제안."""
        return self.post_json("/api/handover", {"target": target}) or {}

    def handover_start(self, hid: str) -> dict[str, Any]:
        """`POST /api/handover/start {id}` — 점검 답이 ready 인 제안을 시작한다."""
        return self.post_json("/api/handover/start", {"id": hid}) or {}

    def handover_cancel(self, hid: str | None = None) -> dict[str, Any]:
        """`DELETE /api/handover` — `retired` 전의 어느 때든 취소한다."""
        query = "?id=" + urllib.parse.quote(hid, safe="") if hid else ""
        return self.delete_json("/api/handover" + query) or {}

    def handover_live(self, hid: str) -> dict[str, Any]:
        """`POST /api/handover/live {id, old_main_gone: true}` — 대기 B 를 메인으로(H5)."""
        return self.post_json("/api/handover/live", {"id": hid, "old_main_gone": True}) or {}

    def status(self) -> dict[str, Any]:
        return self.get_json("/api/status")

    def preset_docs(self) -> list[dict[str, Any]]:
        """`/api/status.presets[]` 그대로. `Preset` 으로 옮기면 사라지는 칸(M5p 의 `has_artifacts` ·
        `keep`)을 `rcm run` 이 제출 전에 읽는다."""
        doc = self.status()
        return [p for p in doc.get("presets", []) if isinstance(p, dict)]

    def presets(self) -> dict[str, Preset]:
        return {p["name"]: preset_from_json(p) for p in self.preset_docs()}

    def submit(
        self,
        preset: str,
        inputs: dict[str, Any],
        source: dict[str, Any],
        *,
        requester_label: str | None,
        join: bool = True,
        priority: str | int | None = None,
        pool: str | None = None,
        link: str | None = None,
        link_label: str | None = None,
        machine: str | None = None,
        supersede: bool = True,
        keep: bool = False,
        start_at: str | None = None,
        start_in_seconds: int | None = None,
        reuse: bool = True,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"preset": preset, "inputs": inputs, "source": source, "join": join}
        # 끌 때만 싣는다(M11) — 옛 서버는 모르는 키를 무시하고, 새 서버는 키가 없으면 재사용을 본다
        if not reuse:
            body["reuse"] = False
        # 예약(M5s). 줄 때만 싣는다 — 옛 서버는 모르는 키를 **무시하고 바로 돌린다**. 그래서 부르는
        # 쪽이 먼저 health 의 `schedule` 키로 서버가 안다는 것을 확인한다(`cli.cmd_run`)
        if start_at is not None:
            body["start_at"] = start_at
        if start_in_seconds is not None:
            body["start_in_seconds"] = int(start_in_seconds)
        # 보관함(M5p 결정 126). 켤 때만 싣는다 — 옛 서버는 모르는 키를 **무시**하므로 부르는 쪽이
        # 먼저 health 의 `shelf` 키로 서버가 안다는 것을 확인한다(`cli.cmd_run`, 결정 143)
        if keep:
            body["keep"] = True
        # 끌 때만 싣는다(M5o 결정 116) — 켜는 길은 없고, 옛 서버는 모르는 키를 무시한다
        if not supersede:
            body["supersede"] = False
        if requester_label:
            body["requester_label"] = requester_label
        if priority is not None:
            body["priority"] = priority
        if pool is not None:
            body["pool"] = pool
        # 잡 링크(v22). 없으면 키도 없다 — 옛 서버는 모르는 키를 무시하므로 있어도 잡은 선다
        if link:
            body["link"] = {"url": link, **({"label": link_label} if link_label else {})}
        # 머신을 지정한 잡(M5n §4.5). 없으면 키도 없다
        if machine is not None:
            body["machine"] = machine
        resp = self.post_json("/jobs", body)
        # 서버가 캐시를 지원하는지 기억한다 — upload_cached 가 manifest 를 헛되이 보내지 않게
        if isinstance(resp, dict) and "cache" in resp:
            self.cache_supported = bool(resp.get("cache"))
        return resp

    def upload(
        self,
        job_id: int,
        tar_path: Path,
        *,
        progress: Callable[[int, int], None] | None = None,
    ) -> dict[str, Any]:
        size = tar_path.stat().st_size
        with tar_path.open("rb") as fh:
            reader = _Reader(fh, size, progress)
            _, _, body = self._request(
                "PUT",
                f"/jobs/{job_id}/tree",
                data=reader,
                content_length=size,
                timeout=max(self.timeout, 600),
                content_type="application/gzip",
            )
        return json.loads(body)

    # ── 내용 주소 캐시 업로드 (M5) ──

    def manifest(self, job_id: int, snapshot: Snapshot) -> dict[str, Any]:
        """manifest 를 보내고 `{missing, missing_bytes, state}` 를 받는다. 구버전 서버는 404."""
        return self.post_json(f"/jobs/{job_id}/tree/manifest", snapshot.manifest())

    def upload_blobs(
        self,
        job_id: int,
        snapshot: Snapshot,
        missing: Iterable[str],
        *,
        progress: Callable[[int, int], None] | None = None,
    ) -> dict[str, Any]:
        """빠진 해시의 파일만 tar.gz(멤버 이름 = sha256, 같은 해시는 한 번)로 PUT."""
        want = set(missing)
        by_hash: dict[str, Entry] = {}
        for e in snapshot.entries:
            if e.kind != "link" and e.sha256 in want and e.sha256 not in by_hash:
                by_hash[e.sha256] = e
        fd, tmp_name = tempfile.mkstemp(prefix="rcm-blobs-", suffix=".tar.gz")
        os.close(fd)
        tar_path = Path(tmp_name)
        try:
            with tarfile.open(tar_path, "w:gz", compresslevel=6) as tf:
                for sha in sorted(by_hash):
                    e = by_hash[sha]
                    info = tf.gettarinfo(str(snapshot.root / e.path), arcname=sha)
                    info = _tar_filter(info)
                    with (snapshot.root / e.path).open("rb") as fh:
                        tf.addfile(info, fh)
            size = tar_path.stat().st_size
            with tar_path.open("rb") as fh:
                reader = _Reader(fh, size, progress)
                _, _, body = self._request(
                    "PUT",
                    f"/jobs/{job_id}/tree",
                    data=reader,
                    content_length=size,
                    timeout=max(self.timeout, 600),
                    content_type="application/gzip",
                    extra_headers={"X-RCM-Tree": "blobs"},
                )
            return json.loads(body)
        finally:
            tar_path.unlink(missing_ok=True)

    def set_priority(self, job_id: int, priority: str | int) -> dict[str, Any]:
        return self.post_json(f"/jobs/{job_id}/priority", {"priority": priority})

    def job(self, job_id: int, *, tail: int = 0, timeout: float | None = None) -> dict[str, Any]:
        return self.get_json(f"/jobs/{job_id}?tail={tail}", timeout=timeout)

    def cancel(self, job_id: int, *, cancel_token: str | None = None) -> dict[str, Any]:
        """`POST /jobs/{id}/cancel`. `cancel_token` 은 제출 응답의 `submission.cancel_token`
        (M5j G5) — 있으면 본문에 싣고, 없으면 오늘처럼 빈 본문이다(옛 서버는 키를 무시한다)."""
        body = {"cancel_token": cancel_token} if cancel_token else {}
        return self.post_json(f"/jobs/{job_id}/cancel", body)

    def release_hold(self, job_id: int, *, reason: str | None = None) -> dict[str, Any]:
        """`POST /jobs/{id}/release-hold`(admin, M5t-b §4.12)."""
        body = {"reason": reason} if reason else {}
        return self.post_json(f"/jobs/{job_id}/release-hold", body)

    def gc(self, *, dry_run: bool = False, timeout: float | None = None) -> dict[str, Any]:
        """`POST /gc`(admin). 스캔이 오래 걸릴 수 있어 **자기 시한**을 쓴다 — 일반 요청의
        15초로는 데이터가 조금만 커도 못 기다린다."""
        return self.post_json("/gc", {"dry_run": dry_run}, timeout=timeout)

    def pause(self) -> dict[str, Any]:
        return self.post_json("/pause")

    def resume(self) -> dict[str, Any]:
        return self.post_json("/resume")

    def reload(self, *, dry_run: bool = False) -> dict[str, Any]:
        """`POST /reload`(admin). `dry_run` 은 옛 서버가 **무시하고 진짜 reload 를 하는** 본문이다 —
        부르는 쪽이 먼저 `health()["reload_dry_run"]` 을 확인한다(`cli.cmd_reload`)."""
        return (
            self.post_json("/reload", {"dry_run": True}) if dry_run else self.post_json("/reload")
        )

    def log(self, job_id: int, offset: int = 0) -> tuple[bytes, int, bool]:
        _, headers, body = self._request("GET", f"/jobs/{job_id}/log?offset={offset}")
        return body, int(headers.get("X-RCM-Next-Offset", offset)), headers.get("X-RCM-More") == "1"

    def log_follow(
        self,
        job_id: int,
        *,
        offset: int = 0,
        poll_seconds: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
    ) -> Iterator[bytes]:
        """로그를 증분으로 흘린다. 잡이 끝나고(`X-RCM-More: 0`) 남은 바이트가 없으면 멈춘다."""
        while True:
            data, offset, more = self.log(job_id, offset)
            if data:
                yield data
            if not more and not data:
                return
            if not data:
                sleep(poll_seconds)

    def eta(
        self,
        preset: str,
        inputs: dict[str, Any],
        *,
        priority: str | int | None = None,
        pool: str | None = None,
    ) -> dict[str, Any]:
        body: dict[str, Any] = {"preset": preset, "inputs": inputs}
        if priority is not None:
            body["priority"] = priority
        if pool is not None:
            body["pool"] = pool
        return self.post_json("/api/eta", body)

    def events(
        self,
        path: str = "/events",
        *,
        last_id: int | None = None,
        idle_timeout: float = SSE_IDLE_TIMEOUT_SECONDS,
    ) -> Iterator[SseEvent]:
        """SSE 스트림. 503(상한 초과)·연결 실패·`idle_timeout` 무응답이면 ClientError → 폴링."""
        url = self.server + path
        headers = {"User-Agent": f"rcm/{__version__}", "Accept": "text/event-stream"}
        nonce = self._auth(headers)  # mutcheck: pair-gate-skipped-in-events
        if last_id is not None:
            headers["Last-Event-ID"] = str(last_id)
        req = urllib.request.Request(url, method="GET", headers=headers)
        try:
            resp = self._open_always(req, timeout=idle_timeout)
        except urllib.error.HTTPError as e:
            raise self._http_error(e, "GET", req, nonce, b"") from e
        except (urllib.error.URLError, http.client.HTTPException, OSError) as e:
            if self.pair is not None:
                self.pair.invalidate()  # J11
            raise ClientError(0, f"cannot open event stream: {getattr(e, 'reason', e)}") from e
        with resp:
            ctype = resp.headers.get("Content-Type", "")
            if "text/event-stream" not in ctype:
                raise ClientError(0, f"not an event stream ({ctype or 'no content type'})")
            kind = "message"
            event_id: int | None = None
            data_lines: list[str] = []
            try:
                while True:
                    raw = resp.readline()
                    if not raw:
                        return
                    line = raw.decode("utf-8", errors="replace").rstrip("\r\n")
                    if line == "":
                        if data_lines:
                            text = "\n".join(data_lines)
                            try:
                                data = json.loads(text)
                            except json.JSONDecodeError:
                                data = {"raw": text}
                            yield SseEvent(kind=kind, id=event_id, data=data)
                        kind, event_id, data_lines = "message", None, []
                        continue
                    if line.startswith(":"):
                        continue  # keep-alive
                    field, _, value = line.partition(":")
                    value = value[1:] if value.startswith(" ") else value
                    if field == "event":
                        kind = value
                    elif field == "id":
                        try:
                            event_id = int(value)
                        except ValueError:
                            event_id = None
                    elif field == "data":
                        data_lines.append(value)
            except (TimeoutError, OSError, http.client.HTTPException) as e:
                raise ClientError(
                    0, f"event stream stalled: {type(e).__name__}", {"stalled": True}
                ) from e

    def job_events(
        self,
        job_id: int,
        *,
        last_id: int | None = None,
        idle_timeout: float = SSE_IDLE_TIMEOUT_SECONDS,
    ) -> Iterator[SseEvent]:
        return self.events(f"/jobs/{job_id}/events", last_id=last_id, idle_timeout=idle_timeout)


def upload_cached(
    client: Client,
    job_id: int,
    snapshot: Snapshot,
    *,
    progress: Callable[[int, int], None] | None = None,
) -> dict[str, Any]:
    """manifest → missing → blob tar. **404(구버전 서버)일 때만** 전체 tar 로 간다.

    400/401/403/413/5xx 는 그대로 올린다(조용한 폴백은 왜 느린지 숨긴다 — 잡은 cancelled 로 남는다).
    반환에는 서버 응답 + `cached_bytes` · `uploaded_files` 를 더한다.
    """
    if getattr(client, "cache_supported", None) is False:  # 서버가 캐시 없다고 했다
        return client.upload(job_id, snapshot.tar_path, progress=progress)
    try:
        resp = client.manifest(job_id, snapshot)
    except ClientError as e:
        if e.status == 404:
            return client.upload(job_id, snapshot.tar_path, progress=progress)
        raise
    missing = list(resp.get("missing") or [])
    sizes: dict[str, int] = {}
    for e in snapshot.entries:
        if e.kind != "link":
            sizes.setdefault(e.sha256, e.size)
    missing_bytes = sum(sizes.get(h, 0) for h in missing)
    total = snapshot.total_bytes
    if not missing:
        # 상태는 서버가 말한 것만 — 예약 잡은 `scheduled` 로 간다(M5s). 지어내지 않는다
        resp.setdefault("job_id", job_id)
        resp["cached_bytes"] = total
        resp["uploaded_files"] = 0
        return resp
    out = client.upload_blobs(job_id, snapshot, missing, progress=progress)
    out["cached_bytes"] = max(0, total - missing_bytes)
    out["uploaded_files"] = len(missing)
    return out


def _pos_int(value: Any) -> int | None:
    """양의 정수만 그대로, 그 밖(null · 키 없음 · 0 · 음수 · bool · 문자열)은 None.
    None 이면 `core/inputs.py` 가 옛 규칙(256 · 65536)을 쓴다 — 옛 서버의 문서도 그렇게 읽힌다."""
    if isinstance(value, int) and not isinstance(value, bool) and value > 0:
        return value
    return None


def preset_from_json(p: dict[str, Any]) -> Preset:
    """`/api/status.presets[]` 항목 → Preset(입력 스키마 검증용. argv 는 서버에만 있다)."""
    inputs = tuple(
        InputSpec(
            name=i["name"],
            type=i.get("type", "string"),
            choices=tuple(i.get("choices") or ()),
            default=i.get("default"),
            pattern=i.get("pattern"),
            description=i.get("description", ""),
            max_length=_pos_int(i.get("max_length")),  # mutcheck: m15-client-max-length-ignored
        )
        for i in p.get("inputs", [])
    )
    return Preset(
        name=p["name"],
        argv=("<server>",),
        description=p.get("description", ""),
        timeout_seconds=p.get("timeout_seconds") or 1200,
        source_modes=tuple(p.get("source_modes") or ("tree",)),
        repo=p.get("repo") or "",
        priority=int(p.get("priority") or 0),
        pool=p.get("pool") or "default",
        pools=tuple(p.get("pools") or ()),
        concurrency_group=p.get("concurrency_group"),
        expected_seconds=p.get("expected_seconds"),
        inputs=inputs,
    )


# ── wait ─────────────────────────────────────────────────────────────────────


def exit_code_for(job: dict[str, Any] | None) -> int:
    if not job:
        return EXIT_UNKNOWN
    return EXIT_CODE_BY_STATE.get(job.get("state", ""), EXIT_UNKNOWN)


class WaitReason(str):
    """대기가 「모른다」로 끝난 사유 — 사람용 문구(str)에 구조화된 원인 `cause` 를 얹는다(M5i I3).

    문구는 그대로 stderr 로 가고, `cause`(`core.render_text.CAUSE_*`)는 끝줄이 문자열을 뒤지지
    않고 「확정 404 였나」를 알게 한다. str 그대로라 옛 호출자(`"not found" in reason`)도 그대로
    읽는다.
    """

    cause: str

    def __new__(cls, cause: str, message: str) -> WaitReason:
        obj = super().__new__(cls, message)
        obj.cause = cause
        return obj


@contextlib.contextmanager
def _moves_need_a_job(client: Client, have_job: Callable[[], bool]) -> Iterator[None]:
    """기다리는 동안 「마지막으로 본 잡이 있을 때만」 서버를 옮긴다(§4.2 7) — 비교할 잡이 없으면
    옮긴 서버의 같은 번호가 같은 잡인지 알 수 없다."""
    try:
        prev = getattr(client, "move_guard", None)
        client.move_guard = have_job
    except AttributeError:  # 시험의 가짜 클라이언트(slots 등)
        yield
        return
    try:
        yield
    finally:
        client.move_guard = prev


def _other_job_after_move(
    client: Client,
    last_server: str | None,
    job: dict[str, Any],
    last: dict[str, Any] | None,
    job_id: int,
) -> WaitReason | None:
    """기다리는 도중 서버를 옮겼으면 옮긴 서버의 같은 번호 잡이 마지막으로 본 잡과 `preset` ·
    `created_at` 이 같을 때만 기다리기를 잇는다 — 다르면 종료 3 의 사유다."""
    if last is None or last_server is None or getattr(client, "server", last_server) == last_server:
        return None
    for key in ("preset", "created_at"):
        if job.get(key) != last.get(key):  # mutcheck: m9-wait-moved-job-not-compared
            return WaitReason(
                CAUSE_SERVER_ERROR,
                f"job {job_id} on {client.server} is not the job this command was waiting for",
            )
    return None


def wait_for_job(
    client: Client,
    job_id: int,
    *,
    timeout: float | None = None,
    poll_seconds: float = POLL_SECONDS,
    on_update: Callable[[dict[str, Any]], None] | None = None,
    sleep: Callable[[float], None] = time.sleep,
    clock: Callable[[], float] = time.monotonic,
    use_sse: bool = True,
    on_info: Callable[[str], None] | None = None,
    stop_when: Callable[[dict[str, Any]], int | None] | None = None,
) -> tuple[int, dict[str, Any] | None, str | None]:
    """잡이 끝날 때까지 기다린다. SSE 우선, 안 되면 폴링(명세 0-F). 3 은 「모른다」.

    `on_info` 는 잡 JSON 이 아닌 상황 문구(서버 연결 실패 → 재접속 중)를 받는다.
    `stop_when` 은 끝나지 않은 잡 문서마다 불린다. 종료 코드를 돌려주면 잡이 도는 채로 기다림을
    끝낸다(`rcm wait --return-on-action` 의 4, M5s 결정 234). 끝난 잡이 늘 먼저다.

    반환 (종료 코드, 마지막 잡 JSON, 사유).
    """
    started = clock()
    last: dict[str, Any] | None = None
    last_server: str | None = None  # `last` 를 읽은 서버 — 다른 서버에서 읽은 잡은 늘 견준다

    def check() -> tuple[int, dict[str, Any] | None, str | None] | None:
        nonlocal last, last_server
        with _moves_need_a_job(client, lambda: last is not None):
            job = client.job(job_id)
        problem = _other_job_after_move(client, last_server, job, last, job_id)
        if problem is not None:
            return EXIT_UNKNOWN, job, problem
        last = job
        last_server = client.server
        if on_update:
            on_update(job)
        if job.get("state") in TERMINAL_STATES:
            return exit_code_for(job), job, None
        early = stop_when(job) if stop_when is not None else None
        if early is not None:
            return early, job, None
        if timeout is not None and clock() - started > timeout:
            return (
                EXIT_UNKNOWN,
                job,
                WaitReason(
                    CAUSE_TIMEOUT,
                    f"--timeout {timeout:g}s elapsed; job {job_id} is still {job.get('state')}",
                ),
            )
        return None

    sse_ok = use_sse
    while sse_ok:
        try:
            done = check()
            if done is not None:
                return done
            remaining = None if timeout is None else max(0.1, timeout - (clock() - started))
            idle = SSE_TICK_SECONDS if remaining is None else min(SSE_TICK_SECONDS, remaining)
            last_check = clock()
            for ev in client.job_events(job_id, idle_timeout=idle):
                if ev.kind not in SSE_WAKE_KINDS:
                    continue
                if ev.kind != "job_finished" and clock() - last_check < REFETCH_MIN_SECONDS:
                    continue  # 마커가 몰려도 재조회는 초당 한 번(리뷰 F)
                last_check = clock()
                done = check()
                if done is not None:
                    return done
            done = check()  # 스트림이 닫혔다 — 마지막으로 한 번 더 본다
            if done is not None:
                return done
        except ClientError as e:
            # 짝지은 클라이언트의 J2 · J3 은 상태 0 이라 폴링으로 넘어가고, 폴링이 종료 3 으로
            # 끝낸다(`_poll_for_job` — 판정은 그 한 곳이다)
            if e.status == 404:
                return (
                    EXIT_UNKNOWN,
                    last,
                    WaitReason(CAUSE_NOT_FOUND, f"job {job_id} not found on the server"),
                )
            if e.status not in (0, 500, 503, 502, 504):
                return (
                    EXIT_UNKNOWN,
                    last,
                    WaitReason(CAUSE_SERVER_ERROR, f"server error: {e.message}"),
                )
            if e.status == 0 and e.body.get("stalled"):
                continue  # 조용한 스트림 — 다시 보고(check) 다시 연다
            sse_ok = False  # 상한 초과(503)·연결 실패 → 폴링으로
    return _poll_for_job(
        client,
        job_id,
        timeout=timeout,
        poll_seconds=poll_seconds,
        on_update=on_update,
        sleep=sleep,
        clock=clock,
        started=started,
        last=last,
        last_server=last_server,
        on_info=on_info,
        stop_when=stop_when,
    )


#: 사슬을 거슬러 올라가는 상한 — `max_attempts` 의 설정 상한(100)보다 넉넉하다. 고리를 막는다
MAX_CHAIN_STEPS = 200


def attempt_json(job: dict[str, Any]) -> dict[str, Any]:
    """`attempts[]` 의 한 칸 — 시도 id · 상태 · 종료코드(M5s 결정 211). 서버 문서에서 그대로."""
    return {
        "job_id": job.get("id", job.get("job_id")),
        "attempt": job.get("attempt"),
        "state": job.get("state"),
        "exit_code": job.get("exit_code"),
    }


def wait_for_chain(
    client: Client,
    job_id: int,
    *,
    timeout: float | None = None,
    clock: Callable[[], float] = time.monotonic,
    on_retry: Callable[[dict[str, Any]], None] | None = None,
    wait: Callable[..., tuple[int, dict[str, Any] | None, str | None]] | None = None,
    **kwargs: Any,
) -> tuple[int, dict[str, Any] | None, str | None, list[dict[str, Any]] | None]:
    """`wait_for_job` + 반복 사슬 따라가기(M5s 결정 211 · 228). 반환 끝에 `attempts` 가 붙는다.

    `retried` 는 끝이 아니다 — 그 문서의 `retried_as` 로 옮겨 계속 기다린다. 이것은 supersede 와
    다른 새 동작이다(supersede 는 따라가지 않는다, 결정 114). `--timeout` 은 **사슬 전체**에 건다.
    `retried_as` 가 없는 `retried` 는 서버가 지킨 불변식(결정 225)이 깨진 것이라 3(모른다)이다.

    `attempts` 는 사슬이 있는 잡에서만 목록이다 — 기다리기 전의 시도들도 `retry_of` 를 거슬러
    올라가 채운다(시도 순). 사슬이 없으면 None 이고 호출자는 키를 싣지 않는다. `wait` 는 한 시도를
    기다리는 함수다(기본 `wait_for_job` — 시험이 바꿔 끼운다).
    """
    wait = wait or wait_for_job
    started = clock()
    current = job_id
    followed: list[dict[str, Any]] = []
    seen = {job_id}
    while True:
        remaining = None if timeout is None else max(0.0, timeout - (clock() - started))
        code, job, reason = wait(client, current, timeout=remaining, clock=clock, **kwargs)
        if job is None or job.get("state") != RETRIED or reason is not None:
            break
        followed.append(job)
        nxt = job.get("retried_as")
        if not isinstance(nxt, int) or isinstance(nxt, bool) or nxt in seen:
            return (
                EXIT_UNKNOWN,
                job,
                WaitReason(
                    CAUSE_SERVER_ERROR,
                    f"job {current} was retried but the server names no next attempt",
                ),
                _attempts(client, followed),
            )
        if on_retry is not None:
            on_retry(job)
        seen.add(nxt)
        current = nxt
    if job is not None and job.get("chain_id") is not None:
        followed.append(job)
    return code, job, reason, _attempts(client, followed) if followed else None


def _attempts(client: Client, followed: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """따라온 시도들 앞에 그 전 시도들을 붙인다(`retry_of` 를 거슬러). 못 읽으면 거기서 멈춘다 —
    번호를 지어내지 않는다."""
    earlier: list[dict[str, Any]] = []
    prev = followed[0].get("retry_of") if followed else None
    for _ in range(MAX_CHAIN_STEPS):
        if not isinstance(prev, int) or isinstance(prev, bool):
            break
        try:
            doc = client.job(prev)
        except ClientError:
            break
        earlier.append(doc)
        prev = doc.get("retry_of")
    return [attempt_json(j) for j in [*reversed(earlier), *followed]]


def _poll_for_job(
    client: Client,
    job_id: int,
    *,
    timeout: float | None,
    poll_seconds: float,
    on_update: Callable[[dict[str, Any]], None] | None,
    sleep: Callable[[float], None],
    clock: Callable[[], float],
    started: float,
    last: dict[str, Any] | None,
    on_info: Callable[[str], None] | None = None,
    stop_when: Callable[[dict[str, Any]], int | None] | None = None,
    last_server: str | None = None,
) -> tuple[int, dict[str, Any] | None, str | None]:
    """2초 폴링. 서버 연결 실패(5xx 포함 — 바쁜 SQLite 의 500 도)가 60초 넘게 이어지면 3."""
    unreachable_since: float | None = None
    if last is not None and last_server is None:
        last_server = client.server
    while True:
        try:
            with _moves_need_a_job(client, lambda seen=last is not None: seen):
                job = client.job(job_id)
            problem = _other_job_after_move(client, last_server, job, last, job_id)
            if problem is not None:
                return EXIT_UNKNOWN, job, problem
            unreachable_since = None
        except ClientError as e:
            paired = pair_stops_wait(e)  # mutcheck: paired-wait-j2-reconnects
            if paired is not None:
                return EXIT_UNKNOWN, last, WaitReason(CAUSE_UNREACHABLE, paired)
            if e.status == 404:
                return (
                    EXIT_UNKNOWN,
                    last,
                    WaitReason(CAUSE_NOT_FOUND, f"job {job_id} not found on the server"),
                )
            if e.status not in (0, 500, 502, 503, 504):
                return (
                    EXIT_UNKNOWN,
                    last,
                    WaitReason(CAUSE_SERVER_ERROR, f"server error: {e.message}"),
                )
            now = clock()
            if unreachable_since is None:
                unreachable_since = now
                if on_info:  # 60초 동안 아무 말이 없으면 왜 기다리는지 모른다(사용자 검사 U2.9)
                    on_info(
                        f"server unreachable ({e.message}) — reconnecting for up to "
                        f"{CONNECTION_GRACE_SECONDS:.0f}s"
                    )
            if now - unreachable_since > CONNECTION_GRACE_SECONDS:
                return (
                    EXIT_UNKNOWN,
                    last,
                    WaitReason(CAUSE_UNREACHABLE, f"lost contact with the server: {e.message}"),
                )
            if timeout is not None and now - started > timeout:
                # 서버가 안 보여도 --timeout 은 지킨다
                return (
                    EXIT_UNKNOWN,
                    last,
                    WaitReason(
                        CAUSE_TIMEOUT, f"--timeout {timeout:g}s elapsed; server unreachable"
                    ),
                )
            sleep(poll_seconds)
            continue
        last = job
        last_server = client.server  # mutcheck: m9-wait-forgets-the-server-it-read-from
        if on_update:
            on_update(job)
        if job.get("state") in TERMINAL_STATES:
            return exit_code_for(job), job, None
        early = stop_when(job) if stop_when is not None else None
        if early is not None:
            return early, job, None
        if timeout is not None and clock() - started > timeout:
            return (
                EXIT_UNKNOWN,
                job,
                WaitReason(
                    CAUSE_TIMEOUT,
                    f"--timeout {timeout:g}s elapsed; job {job_id} is still {job.get('state')}",
                ),
            )
        sleep(poll_seconds)


def default_label(token_name: str | None) -> str:
    host = socket.gethostname().split(".")[0] or "host"
    user = os.environ.get("USER") or os.environ.get("USERNAME") or token_name or "session"
    return f"{user}@{host}"


__all__ = [
    "Client",
    "ClientError",
    "Snapshot",
    "make_snapshot",
    "wait_for_job",
    "wait_for_chain",
    "SseEvent",
    "exit_code_for",
    "preset_from_json",
    "default_label",
]
