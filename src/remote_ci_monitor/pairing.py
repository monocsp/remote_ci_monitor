"""짝짓기 · 서버 신원의 I/O 계층(M5t-c · docs/m5tc-workplan.md §4.2 · §4.4, PR1).

순수 계산은 `core/pairing.py` 에 있고 여기는 그것을 부르는 쪽이다: `pair.key` 파일, `secrets` 로
만드는 nonce · 코드 · `pair_id` · 챌린지 난수, 서버 시계, 짝짓기 창(메모리)과 그 잠금, 쓴 챌린지
집합, 서버 믹스인(라우트 처리 · 등록 증명 검사 · 거절 MAC).

값(코드 · 코드 키 · 토큰 · `pair_secret` · `pair.key`)은 로그 · 오류 문장 · 응답 어디에도 싣지
않는다(PI17). 코드는 `POST /pair` 의 201 응답에만, 토큰과 `pair_secret` 은 교환 200 에만 있다.

M5w(docs/m5w-workplan.md §4.2 · §4.3)가 knock 창을 더한다. 관리자가 근처 기기의 knock id 와 그
기기 화면의 코드로 연 창이다. 같은 목록 · 같은 잠금 · kind 당 하나를 쓰고, 교환은 knock 창을 보지
않는다. 기기는 `POST /pair/knock` 으로 ready 를 받고 `POST /pair/knock/claim` 으로 토큰을 받는다.
knock 창의 코드는 서버가 만들지 않아 어떤 응답에도 없다. 기기 비밀은 받을 때 knock id 만 파생하고
두지도 찍지도 않는다(결정 420).
"""

from __future__ import annotations

import errno
import hmac
import os
import secrets
import socket
import sqlite3
import stat
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import datetime, timedelta
from pathlib import Path
from typing import Any

from remote_ci_monitor import fsops, winapi, winfiles
from remote_ci_monitor.config import ANY_BINDS, LOOPBACK_BINDS, advertise_enabled
from remote_ci_monitor.core import pairing as cp
from remote_ci_monitor.core.knock import (
    clean_knock_name,
    knock_claim_form,
    knock_claim_proof_ok,
    knock_id_of,
    knock_ready_proof,
    knock_request_ok,
    knock_response_mac,
    knock_short,
)
from remote_ci_monitor.core.model import DEFAULT_POOL
from remote_ci_monitor.core.status import iso
from remote_ci_monitor.nearby import (
    KNOCK_RATE_WINDOW_SECONDS,
    KnockRateLimiter,
    NearbyList,
    SearchRunner,
    ViewerLog,
)
from remote_ci_monitor.store import StoreError, TokenNameTaken

PAIR_KEY_FILE = "pair.key"
PAIR_KEY_BYTES = 32
#: 창 수명(분) — 기본 10, 상한 60(§4.4 「수명」)
PAIR_TTL_DEFAULT_MINUTES = 10
PAIR_TTL_MAX_MINUTES = 60
#: `GET /pair` 가 닫힌 창을 남기는 시간(닫힌 때부터)과 개수(319 f)
PAIR_LIST_KEEP_SECONDS = 3600
PAIR_LIST_KEEP = 20
#: 짝지은 머신이 토큰을 싣는 요청마다 새로 보내는 nonce 헤더와, 거절 MAC 을 싣는 본문 키(340)
NONCE_HEADER = "X-RCM-Pair-Nonce"
REJECT_MAC_KEY = "pair_reject_mac"
#: 관리 라우트 `POST /pair` 가 받는 본문 키(§4.4 「관리 라우트」). `knock_id` · `code` 는 M5w
#: knock 창이고 둘이 함께 와야 한다(m5w §4.3)
OPEN_KEYS = frozenset({"kind", "pool", "name", "replace", "ttl_minutes", "knock_id", "code"})
#: 두 익명 knock 라우트의 429(m5w 결정 421) — 본문을 읽기 전에 낸다
KNOCK_RATE_MESSAGE = "too many knock requests — try again in a few seconds"
KNOCK_RETRY_AFTER_SECONDS = 10
CANCEL_KEYS = frozenset({"kind", "id"})

_KEY_LOCK = threading.Lock()


class PairKeyError(StoreError):
    """`pair.key` 를 읽거나 만들 수 없다 — `rcm serve` 는 `cannot start server: …` 와 종료 2 로
    끝난다(F23: `StoreError` 의 하위 클래스라 `cli.py` 의 같은 줄이 받는다). 문장에는 무엇이
    틀렸는지와 고치는 법만 있고 값은 없다."""


def _reset_hint(path: Path) -> str:
    return (
        "or reset pairing: revoke the paired tokens (rcm token list shows them in "
        f'"paired from"; rcm token revoke <name>), then delete {path}, start again and pair again'
    )


def _open_windows(path: Path) -> int:
    """Windows 의 키 읽기(M17 §4.1): 링크 · 정션이면 따라가지 않고 거절하고, 연 파일의 접근 목록이
    나 · SYSTEM · Administrators 만 읽게 하는지 읽기 **전에** 본다. 고칠 `icacls` 줄도 말한다.
    없으면 `FileNotFoundError` 를 그대로 올린다."""
    try:
        os.lstat(path)  # `is_reparse` 는 볼 수 없는 경로도 링크로 세므로 없는 키는 여기서 걸린다
    except FileNotFoundError:
        raise
    except OSError as e:
        raise PairKeyError(
            f"{path}: cannot open it ({errno.errorcode.get(e.errno, e.errno)})"
        ) from e
    if winfiles.is_reparse(path):
        raise PairKeyError(
            f"{path}: is a symbolic link or junction — pair.key must be a regular file in "
            "data_dir; " + _reset_hint(path)
        )
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_BINARY", 0))
    except FileNotFoundError:
        raise
    except OSError as e:
        raise PairKeyError(
            f"{path}: cannot open it ({errno.errorcode.get(e.errno, e.errno)})"
        ) from e
    try:
        problem = winfiles.private_problem(fd)  # mutcheck: win-pair-key-acl-unchecked
        if problem is not None:
            raise PairKeyError(
                f"{path}: {problem} — the server identity must be readable by you, SYSTEM and "
                f"Administrators only; fix it with: {winfiles.private_fix(path)}"
            )
    except BaseException:
        os.close(fd)
        raise
    return fd


def read_pair_key(path: Path) -> bytes:
    """`O_RDONLY` · `O_NOFOLLOW` 로 열고 `fstat` 으로 본다: 보통 파일 · 그룹과 기타 비트 없음 ·
    32바이트(§4.2 「키 읽기」). 없으면 `FileNotFoundError` 를 그대로 올린다(부르는 쪽이 판단)."""
    if winapi.IS_WINDOWS:
        fd = _open_windows(path)
    else:
        flags = os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0)
        try:
            fd = os.open(path, flags)
        except FileNotFoundError:
            raise
        except OSError as e:
            if e.errno == errno.ELOOP:
                raise PairKeyError(
                    f"{path}: is a symbolic link — pair.key must be a regular file in data_dir; "
                    + _reset_hint(path)
                ) from e
            raise PairKeyError(
                f"{path}: cannot open it ({errno.errorcode.get(e.errno, e.errno)})"
            ) from e
    try:
        st = os.fstat(fd)
        if not stat.S_ISREG(st.st_mode):
            raise PairKeyError(f"{path}: is not a regular file; " + _reset_hint(path))
        # Windows 의 모드 비트는 누가 읽는지 말하지 않는다 — `_open_windows` 가 접근 목록으로 봤다
        mode = 0 if winapi.IS_WINDOWS else stat.S_IMODE(st.st_mode)
        if mode & 0o077:  # mutcheck: pair-key-mode-not-checked
            raise PairKeyError(
                f"{path}: mode is {mode:04o} — other users could read the server identity; "
                f"chmod 600 {path}"
            )
        if st.st_size != PAIR_KEY_BYTES:
            raise PairKeyError(
                f"{path}: must be {PAIR_KEY_BYTES} bytes, not {st.st_size}; " + _reset_hint(path)
            )
        data = b""
        while len(data) < PAIR_KEY_BYTES:
            chunk = os.read(fd, PAIR_KEY_BYTES - len(data))
            if not chunk:
                break
            data += chunk
    finally:
        os.close(fd)
    if len(data) != PAIR_KEY_BYTES:
        raise PairKeyError(f"{path}: must be {PAIR_KEY_BYTES} bytes; " + _reset_hint(path))
    return data


def _fsync_dir(folder: Path) -> None:
    try:
        fd = os.open(folder, os.O_RDONLY)
    except OSError:
        return
    try:
        os.fsync(fd)
    except OSError:
        pass
    finally:
        os.close(fd)


def load_or_create_pair_key(
    data_dir: Path, store: Any, *, stage: Callable[[str], None] | None = None
) -> bytes:
    """`serve()` 가 Store 를 연 뒤 부른다(§4.2 「키 읽기」 · 「키가 없을 때」 · 「키 만들기」).

    - 있으면 읽기 규칙대로 읽는다.
    - 없는데 폐기되지 않은 짝 토큰이 있으면 **기동 거절**(306). 조용히 새 키를 만들지 않는다 —
      fail-open 금지(PLAN.md).
    - 없고 짝 토큰도 없으면 만든다: 같은 폴더의 임시 파일(`O_CREAT|O_EXCL`, 0600) → 32바이트 ·
      `fsync` → `os.link(tmp, pair.key)` → 임시 파일을 지운다. `link` 가 `FileExistsError` 면 다른
      프로세스가 먼저 만든 키를 읽는다. 하드 링크를 못 하는 파일 시스템이면 거절한다 — 덮어쓰는
      rename 으로 물러서지 않는다(두 서버가 서로 다른 키를 쥔 채 뜰 수 있다, F59).

    `stage` 는 시험이 단계 사이에 멈춤을 넣는 자리다(`opened` · `written`)."""
    data_dir = Path(data_dir)
    final = data_dir / PAIR_KEY_FILE
    try:
        return read_pair_key(final)
    except FileNotFoundError:
        pass
    active = store.active_paired_tokens()
    if active:  # mutcheck: pair-key-silently-regenerated
        raise PairKeyError(
            f"{final} is missing but {active} paired tokens are still active — restore pair.key "
            "from the backup taken with this data_dir, or reset pairing: revoke the paired tokens "
            '(rcm token list shows them in "paired from"; rcm token revoke <name>), then start '
            "again and pair again"
        )
    tmp_name = f"{PAIR_KEY_FILE}.tmp-{os.getpid()}-{secrets.token_hex(4)}"
    tmp = data_dir / tmp_name  # mutcheck: pair-key-written-in-place
    if winapi.IS_WINDOWS:
        # 나 · SYSTEM · Administrators 만 적힌 접근 목록으로 첫 바이트 전부터 비공개다(F13)
        fd = winfiles.create_private(tmp)
    else:
        fd = os.open(tmp, os.O_CREAT | os.O_EXCL | os.O_WRONLY, 0o600)
    try:
        if not winapi.IS_WINDOWS:
            os.fchmod(fd, 0o600)  # umask 가 느슨해도 처음부터 0600(PI17)
        if stage is not None:
            stage("opened")
        os.write(fd, secrets.token_bytes(PAIR_KEY_BYTES))
        os.fsync(fd)
    except BaseException:
        # 디스크가 가득 차거나 멈춤이 와도 반쯤 쓴 임시 파일을 남기지 않는다(G5)
        os.close(fd)
        _unlink_quietly(tmp)  # mutcheck: pair-key-temp-left-on-write-error
        raise
    os.close(fd)
    if stage is not None:
        stage("written")
    try:
        os.link(tmp, final)
    except FileExistsError:
        _unlink_quietly(tmp)
        return read_pair_key(final)
    except OSError as e:
        _unlink_quietly(tmp)  # mutcheck: pair-key-link-falls-back-to-rename
        name = errno.errorcode.get(e.errno or 0, str(e.errno))
        if winapi.IS_WINDOWS:  # `umask` · `head` 는 Windows 에 없다 — 접근 목록은 직접 만들 수 없다
            fix = "put data_dir on a local NTFS disk (not a network share, FAT or exFAT)"
        else:
            fix = (
                "put data_dir on a local disk, or create the key yourself: "
                f"(umask 077; head -c 32 /dev/urandom > {final})"
            )
        raise PairKeyError(
            f"{final}: cannot create it here — this filesystem does not support hard links "
            f"({name}); {fix}"
        ) from e
    _unlink_quietly(tmp)
    _fsync_dir(data_dir)
    return read_pair_key(final)


def _unlink_quietly(path: Path) -> None:
    try:
        fsops.unlink(path)
    except FileNotFoundError:
        pass


# ── 난수 ────────────────────────────────────────────────────────────────────


def new_nonce() -> str:
    """요청마다 새 nonce(소문자 hex 64자) — `secrets.token_hex(32)`."""
    return secrets.token_hex(32)  # mutcheck: pair-hello-fixed-nonce


def new_code() -> str:
    """짝짓기 코드 10자(base32 알파벳, `secrets.choice`)."""
    return "".join(secrets.choice(cp.PAIR_CODE_ALPHABET) for _ in range(cp.PAIR_CODE_LENGTH))


# ── 거절 ────────────────────────────────────────────────────────────────────


class PairRefusal(Exception):
    """pair 라우트의 거절 — 서버 핸들러가 같은 상태 · 본문의 `ApiError` 로 바꿔 보낸다(본문을 먹고
    거절 MAC 을 다는 `_send_error` 한 곳을 지나게)."""

    def __init__(self, status: int, message: str, **extra: Any) -> None:
        super().__init__(message)
        self.status = status
        self.message = message
        self.extra = extra


def _no_window() -> PairRefusal:
    """틀린 증명 · 닫힌 창 · 연 적 없는 창 · 만료 · 이미 쓴 코드 · 모르는 kind 의 같은 404
    (고정 바이트, 경로 힌트 없음 — §4.4 「같은 404」)."""
    return PairRefusal(404, "no open pairing window for that code", code="no_pairing_window")


def _bad_admin(message: str) -> PairRefusal:
    return PairRefusal(400, message, code="bad_pair_admin_request")


def _bad_knock() -> PairRefusal:
    """knock 두 라우트의 꼴 오류 — 창을 찾기 **전의** 고정 400(m5w §4.2 ③). 창이 열렸든 없든
    같은 바이트이고 어느 창의 실패 수도 바꾸지 않는다."""
    return PairRefusal(400, "bad knock request", code="bad_knock_request")


def reject_target(status: int, extra: dict[str, Any]) -> tuple[str, str] | None:
    """거절 MAC 을 다는 거절이면 (`code`, `reason`), 아니면 None(§4.2 「거절 MAC」 (a)~(f)).

    모든 라우트의 401 · 403 `pair_proof_required` · 403 `pair_proof_invalid` 의 `bad_mac` ·
    409 `pool_mismatch` · M5t-b 의 409 `session_fenced` · `protocol_required`(343) · 메인 교체의
    409 `handover_not_prepared`(M17 PR8 C2 — 대상이 확정 전의 거절로 믿으려면 증명이 있어야
    한다). 없는 칸은 빈 문자열이다."""
    code = extra.get("code") if isinstance(extra.get("code"), str) else ""
    reason = extra.get("reason") if isinstance(extra.get("reason"), str) else ""
    if status == 401:
        return code, reason
    listed = (  # mutcheck: reject-mac-register-omitted
        (status == 403 and code == "pair_proof_required")
        or (status == 403 and code == "pair_proof_invalid" and reason == "bad_mac")
        or (
            status == 409
            and code
            in ("pool_mismatch", "session_fenced", "protocol_required", "handover_not_prepared")
        )
    )
    return (code, reason) if listed else None


def bearer_secret(header: str | None) -> str | None:
    if not header:
        return None
    scheme, _, value = header.partition(" ")
    if scheme.lower() != "bearer" or not value.strip():
        return None
    return value.strip()


# ── 짝짓기 창(메모리) ───────────────────────────────────────────────────────


@dataclass
class PairWindow:
    """한 번 쓰는 짧은 발급 기간(§4.4). 코드 자체는 두지 않는다 — 코드 키만."""

    id: str
    kind: str
    pool: str | None
    name: str | None
    replace: bool
    code_key: bytes
    opened_by: str
    opened_at: datetime
    expires_at: datetime
    state: str = "open"  # open · used · closed
    # closed 의 이유: expired · too_many_wrong_codes · cancelled · pair_failed · code_mismatch
    # (code_mismatch 는 m5w knock 창만)
    reason: str | None = None
    closed_at: datetime | None = None
    failures: int = 0
    paired: dict[str, Any] | None = None
    # m5w knock 창이면 그 기기의 knock id(공개 이름표)와 목록에 보인 이름(로그용). CLI 창은 None
    knock_id: str | None = None
    knock_name: str | None = None

    def close(self, reason: str, at: datetime) -> None:
        self.state, self.reason, self.closed_at = "closed", reason, at

    def doc(self) -> dict[str, Any]:
        paired = None
        if self.state == "used" and self.paired is not None:
            paired = {**self.paired, "at": iso(self.paired["at"])}
        return {
            "id": self.id,
            "kind": self.kind,
            "pool": self.pool,
            "name": self.name,
            "opened_by": self.opened_by,
            "opened_at": iso(self.opened_at),
            "expires_at": iso(self.expires_at),
            "closed_at": iso(self.closed_at),
            "state": self.state,
            "reason": self.reason,
            "paired": paired,
            "knock_id": self.knock_id,
        }


class PairWindows:
    """서버 프로세스 메모리의 창들 — DB 표가 없다(291). 재시작하면 열린 창은 사라진다. kind 마다
    열린 창은 하나다. 잠금 하나가 열기 · 교환 · 취소 · 목록을 차례로 세운다(같은 코드의 동시 교환
    N개 → 200 정확히 1)."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self.windows: list[PairWindow] = []

    def expire(self, now: datetime) -> None:
        for w in self.windows:
            if w.state == "open" and now >= w.expires_at:
                w.close("expired", w.expires_at)  # 닫힌 때는 만료 시각이다(서버 시계)

    def open_of(self, kind: str) -> PairWindow | None:
        return next((w for w in self.windows if w.state == "open" and w.kind == kind), None)

    def knock_window(self, knock_id: str) -> PairWindow | None:
        """기기 비밀에서 파생한 knock id 에 묶인 열린 창(m5w §4.3). 다른 id 의 창 · CLI 창은
        보지 않는다."""
        # mutcheck: knock-ready-any-window
        bound = [w for w in self.windows if w.state == "open" and w.knock_id == knock_id]
        return bound[0] if bound else None

    def by_id(self, window_id: str) -> PairWindow | None:
        return next((w for w in self.windows if w.id == window_id), None)

    def open_knock_ids(self) -> frozenset[str]:
        """열린 창에 묶인 knock id — 근처 목록이 그 행을 밀어내지 않는다(결정 419)."""
        return frozenset(w.knock_id for w in self.windows if w.state == "open" and w.knock_id)

    def listing(self, now: datetime) -> list[PairWindow]:
        """열린 창 전부 + 닫힌 지 `PAIR_LIST_KEEP_SECONDS` 안의 최근 `PAIR_LIST_KEEP` 개. 보존은
        닫힌 때(`closed_at`)로 잰다 — 60분 창이 59분에 쓰여도 그 뒤 한 시간 남는다(V2-10)."""
        self.expire(now)
        keep_from = now - timedelta(seconds=PAIR_LIST_KEEP_SECONDS)
        closed = [
            w
            for w in self.windows
            if w.state != "open"
            and w.closed_at is not None
            and w.closed_at >= keep_from  # mutcheck: pair-list-keeps-by-opened-at
        ]
        closed.sort(key=lambda w: w.closed_at or w.opened_at, reverse=True)
        kept = [w for w in self.windows if w.state == "open"] + closed[:PAIR_LIST_KEEP]
        self.windows = sorted(kept, key=lambda w: w.opened_at)
        return list(self.windows)


class ChallengeLedger:
    """쓴 챌린지 집합 — 만료(120초 + 미래 여유 5초)까지만 둔다.

    재시작하면 비지만 120초 창이 묶는다."""

    def __init__(self) -> None:
        self.lock = threading.Lock()
        self._seen: dict[str, int] = {}

    def burn(self, challenge: str, t: int, now: int) -> bool:
        """처음이면 넣고 True, 이미 쓴 것이면 False. 한 잠금 안에서 본다(⑤ · ⑥)."""
        with self.lock:
            floor = now - cp.PAIR_CHALLENGE_SECONDS - cp.PAIR_CHALLENGE_FUTURE_SECONDS
            for c in [c for c, seen_t in self._seen.items() if seen_t < floor]:
                del self._seen[c]
            if challenge in self._seen:
                return False
            self._seen[challenge] = t
            return True


# ── 서버 믹스인 ─────────────────────────────────────────────────────────────


class PairingMixin:
    """`App` 의 짝짓기 · 서버 신원 동작(§4.2 · §4.4). `App.__init__` 이 `_pair_key` ·
    `_pair_windows` · `_pair_challenges` · `pair_ips_fn` 을 채운다."""

    config: Any
    store: Any
    now_fn: Callable[[], datetime]
    _pair_key: bytes | None
    _pair_windows: PairWindows
    _pair_challenges: ChallengeLedger
    pair_ips_fn: Callable[[], list[str]]
    mono_fn: Callable[[], float]
    nearby: NearbyList
    knock_rate: KnockRateLimiter
    viewers: ViewerLog
    nearby_search: SearchRunner

    def log(self, msg: str) -> None:  # pragma: no cover — App 이 덮는다
        raise NotImplementedError

    @property
    def pair_key(self) -> bytes:
        """서버 신원 키. `serve()` 가 기동 때 넘긴 값이고, 없으면(직접 만든 App) 처음 쓸 때
        읽거나 만든다."""
        key = self._pair_key
        if key is None:
            with _KEY_LOCK:
                if self._pair_key is None:
                    self._pair_key = load_or_create_pair_key(self.config.data_dir, self.store)
                key = self._pair_key
        return key

    def _advertise_host(self) -> str | None:
        """광고가 켜져 있으면 `<짧은 호스트 이름>` — `App.start` 의 mDNS 이름과 같은 규칙(F12)."""
        if not advertise_enabled(self.config.server):
            return None
        return (socket.gethostname().split(".")[0] or "host").lower()

    # ── POST /pair/hello ──

    def pair_hello(self, body: Any, sock_ip: str, sock_port: int) -> dict[str, Any]:
        """익명 서버 신원 증명(§4.2). Store 를 부르지 않는다 — K 는 `pair_id` 로 매번 파생하므로
        없는 · 폐기된 · 옛 `pair_id` 도 같은 계산 · 같은 모양이다(PI5 · PI20)."""
        if not cp.hello_request_ok(body):
            raise PairRefusal(400, "bad hello request", code="bad_hello")
        s = self.config.server
        own = cp.own_dialed_set(sock_ip, sock_port, s.public_url or None, self._advertise_host())
        dialed = body["dialed"]
        if dialed not in own:  # mutcheck: pair-hello-dialed-check-skipped
            raise PairRefusal(
                421,
                "this server does not answer to that address — set public_url if it is reached "
                "through a name or a proxy",
                code="host_not_this_server",
            )
        key = self.pair_key
        pair_id = body["pair_id"]
        now = int(self.now_fn().timestamp())
        challenge = cp.make_challenge(key, pair_id, now, secrets.token_bytes(8))
        k = cp.derive_pair_secret(key, pair_id)
        mac = cp.hello_mac(k, pair_id, body["nonce"], dialed, challenge)
        return {"v": 1, "challenge": challenge, "mac": mac}

    # ── 관리 라우트 ──

    def _pair_urls(self, port: int) -> list[str]:
        """`POST /pair` 응답의 `urls[]`(§4.4 「화면 URL」).

        루프백 bind 에 `public_url` 이 없으면 다른 머신이 닿을 수 없으므로 창을 열지 않는다."""
        s = self.config.server
        if s.public_url:
            return [s.public_url.rstrip("/")]
        bind = (s.bind or "").strip()
        if bind in LOOPBACK_BINDS:
            raise PairRefusal(
                409,
                f"this server listens on {bind} only — other machines cannot reach it; "
                "set bind (and public_url) first",
                code="pair_unreachable",
            )
        if bind not in ANY_BINDS:
            host = f"[{bind}]" if ":" in bind and not bind.startswith("[") else bind
            return [f"http://{host}:{port}"]
        urls = [f"http://{ip}:{port}" for ip in self.pair_ips_fn()]
        host = self._advertise_host()
        if host:
            urls.append(f"http://{host}.local:{port}")
        return urls

    def pair_presets_count(self, pool: str) -> int:
        """그 풀로 갈 프리셋 수 — `/worker/spec` 과 같은 거르기 함수 하나(§4.5 「한 함수」)."""
        return len(self.spec_presets_for_pool(pool))  # type: ignore[attr-defined]

    def pair_open(
        self, body: Any, opened_by: str, port: int, *, opener_sha: str | None
    ) -> dict[str, Any]:
        """`POST /pair`(admin) — 창을 열고 코드를 한 번 돌려준다(§4.4 「관리 라우트」).

        `opener_sha` 는 요청이 인증한 순간의 그 토큰의 저장된 sha256 이다. 토큰을 본 뒤 본문을 읽는
        사이 그 토큰이 폐기되거나 같은 이름에 새 비밀이 들었으면, 창을 만드는 잠금 안에서 알아채
        401 로 거절한다(로그인 표와 같은 방식).

        본문에 `knock_id` 와 `code` 가 함께 있으면 m5w knock 창이다. 코드는 관리자가 기기 화면에서
        옮겨 친 값이고 서버가 만들지 않으므로 201 의 `code` 는 null 이다(m5w §4.3)."""
        if not isinstance(body, dict):
            raise _bad_admin("the pairing request must be a JSON object")
        unknown = sorted(set(body) - OPEN_KEYS)
        if unknown:  # mutcheck: pair-admin-unknown-key-accepted
            raise _bad_admin(f"unknown key(s): {', '.join(unknown)}")
        kind = body.get("kind")
        if kind not in cp.PAIR_KINDS:
            raise _bad_admin('kind must be "worker" or "client"')
        pool = body.get("pool")
        if kind == "client":
            if pool is not None:
                raise _bad_admin("a client window has no pool")
        elif pool is None:
            pool = DEFAULT_POOL
        elif not isinstance(pool, str) or not cp.PAIR_NAME_RE.fullmatch(pool):
            raise _bad_admin("pool must be a short name (letters, digits, . _ -)")
        name = body.get("name")
        if name is not None and (not isinstance(name, str) or not cp.PAIR_NAME_RE.fullmatch(name)):
            raise _bad_admin("name must be a short name (letters, digits, . _ -)")
        replace = body.get("replace", False)
        if not isinstance(replace, bool):
            raise _bad_admin("replace must be true or false")
        if replace and name is None:
            raise _bad_admin("replace needs a name")
        ttl = body.get("ttl_minutes", PAIR_TTL_DEFAULT_MINUTES)
        if (
            isinstance(ttl, bool)
            or not isinstance(ttl, int)
            or not 1 <= ttl <= PAIR_TTL_MAX_MINUTES
        ):
            raise _bad_admin(f"ttl_minutes must be a whole number from 1 to {PAIR_TTL_MAX_MINUTES}")
        knock_id, typed = body.get("knock_id"), body.get("code")
        if (knock_id is None) != (typed is None):
            raise _bad_admin("knock_id and code go together — both for a nearby machine")
        if knock_id is not None and (
            not isinstance(knock_id, str) or not cp.PAIR_ID_RE.fullmatch(knock_id)
        ):
            raise _bad_admin("knock_id must be the 32 hex characters of a nearby machine")
        # 보낸 코드를 문장에 싣지 않는다 — 틀린 코드도 코드다(LF95)
        typed_code = cp.normalize_pair_code(typed) if isinstance(typed, str) else ""
        if knock_id is not None and not cp.pair_code_shape_ok(typed_code):
            raise _bad_admin(
                "code must be the 10-character code shown on the machine (ABCDE-FGHJK)"
            )
        if not cp.scrypt_available():  # mutcheck: pair-unsupported-crashes
            raise PairRefusal(
                501,
                "this server's Python has no hashlib.scrypt (built without OpenSSL 1.1+) — "
                "pairing is not available on it; use rcm token add",
                code="pair_unsupported",
            )
        urls = self._pair_urls(port)
        knock_name: str | None = None
        if knock_id is not None:
            # 목록에 없는 기기(사라졌거나 120초 넘게 안 보인 기기)로는 창을 열지 않는다(m5w §4.3)
            waiting = self.nearby.contains(knock_id, self._nearby_mono(), self._open_knock_ids())
            if not waiting:  # mutcheck: knock-window-unknown-device-accepted
                raise PairRefusal(
                    409, "that machine is no longer waiting — search again", code="device_gone"
                )
            knock_name = self.nearby.name_of(knock_id) or "—"
        # 코드 키(scrypt)는 잠금 **밖에서** 만든다 — 그 사이 교환 · 취소 · 목록이 기다리지 않게.
        # 이미 열린 창(409)과 이름은 아래 잠금 안에서 본다. 버려지는 코드는 아무 데도 남지 않는다
        code = new_code() if knock_id is None else typed_code
        code_key = cp.pair_code_key(code)
        windows = self._pair_windows
        with windows.lock:
            now = self.now_fn()
            if not self.store.token_is_current(opened_by, opener_sha):
                # mutcheck: pair-open-skips-opener-recheck
                raise PairRefusal(401, "a valid bearer token is required")
            windows.expire(now)
            current = windows.open_of(kind)
            if current is not None:
                until = iso(current.expires_at)
                raise PairRefusal(
                    409,
                    f"a {kind} pairing window is already open until {until} — close it with "
                    f"rcm pair --cancel --{kind}",
                    code="pair_window_open",
                    expires_at=until,
                )
            # 한 기기(knock id)에 열린 창은 kind 와 상관없이 하나다. 둘이면 기기는 먼저 연 창을
            # ready 로 받고 근처 목록 행은 나중 창을 보여, 관리자가 본 kind 와 기기가 받는 토큰의
            # kind 가 달라진다(P5 GAP). 같은 409 `pair_window_open` 을 쓴다 — 웹은 그 문장을 그대로
            # 보인다(m5w §4.6 「오류」)
            bound = windows.knock_window(knock_id) if knock_id is not None else None
            if bound is not None:  # mutcheck: knock-window-second-kind-for-one-machine
                until = iso(bound.expires_at)
                raise PairRefusal(
                    409,
                    f"a {bound.kind} pairing window is already open for this machine until "
                    f"{until} — close it with rcm pair --cancel --{bound.kind}",
                    code="pair_window_open",
                    expires_at=until,
                )
            if name is not None:
                row = self.store.token_row(name)
                if replace and (row is None or row.kind != kind):
                    raise PairRefusal(
                        400,
                        f"replace needs an existing {kind} token named '{name}'",
                        code="replace_needs_same_kind",
                    )
                if not replace and row is not None:
                    raise PairRefusal(
                        409,
                        f"the coordinator already has a token named '{name}'",
                        code="name_taken",
                        name=name,
                    )
            win = PairWindow(
                id=secrets.token_hex(8),
                kind=kind,
                pool=pool,
                name=name,
                replace=replace,
                code_key=code_key,
                opened_by=opened_by,
                opened_at=now,
                expires_at=now + timedelta(minutes=ttl),
                knock_id=knock_id,
                knock_name=knock_name,
            )
            windows.windows.append(win)
        count = self.pair_presets_count(pool) if kind == "worker" else None
        warnings = [f"0 presets reach pool {pool}"] if count == 0 else []
        machine = (
            ""
            if knock_id is None
            else f" for nearby machine {knock_name} ({knock_short(knock_id)})"
        )
        self.log(
            f"pair: {kind} window opened by {opened_by}{machine} until {iso(win.expires_at)}"
            + (f" (pool {pool})" if pool else "")
        )
        # knock 창의 코드는 관리자가 친 값이다 — 서버가 만들지 않은 코드는 돌려주지 않는다(LF4)
        # mutcheck: knock-window-echoes-code
        shown_code = cp.format_pair_code(code) if knock_id is None else None
        doc = {
            "id": win.id,
            "kind": kind,
            "pool": pool,
            "name": name,
            "replace": replace,
            "code": shown_code,
            "urls": urls,
            "opened_at": iso(win.opened_at),
            "expires_at": iso(win.expires_at),
            "presets_count": count,
            "warnings": warnings,
        }
        if knock_id is not None:
            doc["knock_id"] = knock_id
        return doc

    def pair_list(self) -> dict[str, Any]:
        """`GET /pair`(admin) — 코드 · 코드 키는 싣지 않는다."""
        windows = self._pair_windows
        with windows.lock:
            rows = windows.listing(self.now_fn())
            return {"windows": [w.doc() for w in rows]}

    def pair_cancel(self, body: Any) -> dict[str, Any]:
        """`POST /pair/cancel`(admin) — 그 kind 의 열린 창을 닫는다. `id` 가 있으면 그 창일 때만."""
        if not isinstance(body, dict) or set(body) - CANCEL_KEYS:
            raise _bad_admin('the cancel request is {"kind": "worker" or "client", "id": <id>}')
        kind, wid = body.get("kind"), body.get("id")
        if kind not in cp.PAIR_KINDS:
            raise _bad_admin('kind must be "worker" or "client"')
        if wid is not None and (not isinstance(wid, str) or not cp.WINDOW_ID_RE.fullmatch(wid)):
            raise _bad_admin("id must be the window id rcm pair printed")
        windows = self._pair_windows
        # 교환과 같은 잠금 — 교환 200 → 취소 404, 또는 취소 200 → 교환 404 뿐이다(G3)
        with windows.lock:  # mutcheck: pair-cancel-without-lock
            now = self.now_fn()
            windows.expire(now)
            win = windows.open_of(kind)
            if win is None or (wid is not None and wid != win.id):
                raise PairRefusal(404, "no open pairing window of that kind", code="no_open_window")
            win.close("cancelled", now)
        self.log(f"pair: {kind} window cancelled")
        return {"id": win.id, "kind": kind, "state": "closed", "reason": "cancelled"}

    def pair_window_state(self, kind: str) -> dict[str, Any] | None:
        """그 kind 의 마지막 창 — 시험과 진단용(실패 수를 본다). 코드 키는 싣지 않는다."""
        with self._pair_windows.lock:
            rows = [w for w in self._pair_windows.windows if w.kind == kind]
            if not rows:
                return None
            w = rows[-1]
            return {"id": w.id, "state": w.state, "reason": w.reason, "failures": w.failures}

    # ── POST /pair/exchange ──

    def pair_exchange(self, body: Any, addr: str) -> dict[str, Any]:
        """익명 교환(§4.4 「교환 요청」 · 「교환 처리」). 코드는 오지 않는다 — 코드 키 증명만(301).
        형식이 틀리면 창을 찾기 **전에** 고정 400(세지 않는다). 익명 교환은 scrypt 를 부르지
        않는다."""
        if not cp.exchange_request_ok(body):  # mutcheck: pair-exchange-shape-not-checked
            raise PairRefusal(400, "bad pairing request", code="bad_pair_request")
        kind, host_name = body["kind"], body["host_name"]
        worker_nonce, proof = body["worker_nonce"], body["proof"]
        if kind not in cp.PAIR_KINDS:
            raise _no_window()
        windows = self._pair_windows
        with windows.lock:
            now = self.now_fn()
            windows.expire(now)
            win = windows.open_of(kind)  # mutcheck: pair-exchange-trusts-body-kind
            proof_kind = kind
            # 교환은 knock 에 묶이지 않은 창만 본다 — knock 창의 실패 수는 그대로(m5w §4.3, LF65)
            if win is None or win.knock_id is not None:  # mutcheck: exchange-sees-knock-window
                raise _no_window()
            want = cp.exchange_proof(win.code_key, proof_kind, host_name, worker_nonce)
            # 상수 시간 비교(PI9 spy) — mutcheck: pair-code-compare-not-constant-time
            matched = hmac.compare_digest(proof, want)
            if not matched:
                win.failures += 1  # mutcheck: pair-wrong-code-not-counted
                if win.failures >= cp.PAIR_WRONG_CODE_LIMIT:
                    win.close("too_many_wrong_codes", now)
                    self.log(
                        f"pair: {kind} window closed after {cp.PAIR_WRONG_CODE_LIMIT} wrong codes "
                        "— open a new one with rcm pair"
                    )
                raise _no_window()
            label = cp.clean_pair_label(host_name)
            name = win.name or label or f"{kind}-{secrets.token_hex(3)}"
            if not win.replace and self.store.token_row(name) is not None:
                # 증명이 맞은 뒤에만 나오는 답이라 코드를 가진 쪽에게만 보인다. 창은 열린 채
                raise PairRefusal(
                    409,
                    f"the coordinator already has a token named '{name}'",
                    code="name_taken",
                    name=name,
                )
            pool = win.pool if kind == "worker" else None
            # 답에 실을 값은 행을 쓰기 **전에** 만든다(G2). 여기서 실패하면 창은 열린 채이고
            # 토큰도 없다. 행을 쓴 뒤에는 실패할 수 있는 일이 남지 않는다(MAC 은 순수 계산)
            count = self.pair_presets_count(pool) if pool is not None else None
            pair_id = secrets.token_hex(16)
            pair_secret = cp.format_pair_secret(
                pair_id, cp.derive_pair_secret(self.pair_key, pair_id)
            )
            server_nonce = new_nonce()
            try:
                token = self.store.add_paired_token(
                    name,
                    kind=kind,
                    pool=pool,
                    pair_id=pair_id,
                    paired_host=label or None,
                    paired_addr=addr,
                    now=now,
                    replace=win.replace,
                )
            # 그 사이 rcm token add 가 이름을 가져갔다(G1) — 창은 건드리지 않아 같은 코드가 남는다
            except TokenNameTaken as e:  # mutcheck: pair-name-race-burns-code
                raise PairRefusal(
                    409,
                    f"the coordinator already has a token named '{name}'",
                    code="name_taken",
                    name=name,
                ) from e
            except (StoreError, sqlite3.Error) as e:
                win.close("pair_failed", now)
                self.log(
                    f"pair: {kind} window closed — the token could not be stored "
                    f"({type(e).__name__}); open a new one with rcm pair"
                )
                raise PairRefusal(
                    503,
                    "the coordinator could not store the token and closed the window — open a "
                    "new one (rcm pair) and run this again",
                    code="pair_failed",
                ) from e
            # 창은 토큰 행이 생긴 뒤에야 「쓰임」이다 — 잠금 안이라 다른 교환은 그 사이를 못 본다
            win.state, win.closed_at = "used", now  # mutcheck: pair-code-reusable
            win.paired = {
                "name": name,
                "kind": kind,
                "pool": pool,
                "host_name": label or None,
                "addr": addr,
                "at": now,
            }
            code_key = win.code_key
        mac = cp.exchange_response_mac(
            code_key,
            kind=kind,
            host_name=host_name,
            worker_nonce=worker_nonce,
            server_nonce=server_nonce,
            name=name,
            pool=pool,
            presets_count=count,
            token=token,
            pair_secret=pair_secret,
        )
        # 남기는 것(286): 누가 · 어디서 · 어느 풀로. 원문 host_name · 토큰 · pair_secret 은
        # 싣지 않는다
        shown = label or "—"  # mutcheck: pair-label-not-cleaned
        line = f"pair: {kind} '{name}' paired from {addr} (host {shown}, pool {pool or '—'})"
        self.log(line)  # mutcheck: pair-secret-logged
        return {
            "v": 1,
            "name": name,
            "kind": kind,
            "pool": pool,
            "presets_count": count,
            "token": token,
            "pair_secret": pair_secret,
            "server_nonce": server_nonce,
            "mac": mac,
        }

    # ── M5w knock · 근처 기기(docs/m5w-workplan.md §4.2 ~ §4.4) ──

    def _nearby_mono(self) -> float:
        """근처 목록 · 조회자의 나이를 재는 시계 — 속도 상한과 같은 단조 시계다(P5 GAP). 벽시계는
        화면 시각에만 쓴다. 창 만료는 m5tc 와 같은 벽시계 그대로다."""
        return self.mono_fn()  # mutcheck: nearby-ages-on-wall-clock

    def _open_knock_ids(self) -> frozenset[str]:
        windows = self._pair_windows
        with windows.lock:
            windows.expire(self.now_fn())
            return windows.open_knock_ids()

    def knock_admit(self, addr: str, *, route: str = "knock") -> bool:
        """두 익명 knock 라우트의 속도 상한(결정 421). 본문을 읽기 **전에** 부른다. 넘으면 False
        이고, 요약 줄을 쓸 때면 한 줄을 남긴다 — 60초에 많아야 한 줄(결정 426). 본문을 읽기 전이라
        줄에 기기 비밀이 들 수 없다."""
        now = self.mono_fn()
        if self.knock_rate.admit(addr, now, route=route):
            return True
        report = self.knock_rate.take_report(now)
        if report is not None:
            since = self.now_fn() - timedelta(seconds=max(0.0, now - report.since))
            if report.top_addr is None:
                most = "— (total limit full)"
            else:
                window = KNOCK_RATE_WINDOW_SECONDS
                most = f"{report.top_addr} ({report.top_refused} in the last {window} s)"
            self.log(
                f"pair: knock requests over the rate limit — refused {report.refused} "
                f"since {iso(since)}, most from {most}"
            )
        return False

    def pair_knock(self, body: Any, addr: str) -> dict[str, Any]:
        """`POST /pair/knock`(익명) — 기기의 직접 신청(§4.2). 목록 행을 갱신하고, 그 기기 비밀이
        파생한 knock id 에 열린 창이 있으면 ready, 아니면 `waiting`. `waiting` 바이트는 하나다 —
        창 없음 · 남의 창만 열림 · 그 창이 닫힘 · 목록 상한으로 행을 못 넣음이 모두 같다.
        scrypt 는 부르지 않는다(HMAC 하나, T5)."""
        if not knock_request_ok(body):
            raise _bad_knock()
        kid = knock_id_of(body["knock_secret"])
        self.nearby.direct(
            kid,
            name=clean_knock_name(body["host_name"]),
            os=body["os"],
            version=body["version"],
            role=body["role"],
            addr=addr,
            now=self.now_fn(),
            mono=self._nearby_mono(),
            pinned=self._open_knock_ids(),
        )
        windows = self._pair_windows
        with windows.lock:
            windows.expire(self.now_fn())
            win = windows.knock_window(kid)
            if win is None:
                return {"v": 1, "state": "waiting"}
            # 창을 열 때 만든 코드 키를 쓴다 — 신청마다 scrypt 를 부르지 않는다(T5, LF66)
            code_key = win.code_key  # mutcheck: knock-poll-runs-scrypt
            return {
                "v": 1,
                "state": "ready",
                "window_id": win.id,
                "kind": win.kind,
                "pool": win.pool,
                "proof": knock_ready_proof(
                    code_key, kid, body["nonce"], win.id, win.kind, win.pool
                ),
            }

    def pair_knock_claim(self, body: Any, addr: str) -> dict[str, Any]:
        """`POST /pair/knock/claim`(익명) — claim 이나 mismatch 보고(§4.2). `window_id` 의 창이
        열림 · 만료 전 · 그 knock id 의 창이 모두 참일 때만 그 창에 닿는다. 아니면 교환과 같은
        404 이고 어느 창의 실패 수 · 상태도 바뀌지 않는다(LF87 · LF88)."""
        form = knock_claim_form(body)
        if form is None:
            raise _bad_knock()
        kid = knock_id_of(body["knock_secret"])
        windows = self._pair_windows
        with windows.lock:  # mutcheck: knock-claim-without-lock
            now = self.now_fn()
            windows.expire(now)
            win = windows.by_id(body["window_id"])
            if win is None or win.state != "open":
                raise _no_window()
            kind, machine = win.kind, win.knock_name or "—"
            if form == "mismatch":
                if win.knock_id != kid:  # mutcheck: knock-mismatch-without-secret
                    raise _no_window()
                # 기기가 받은 ready proof 가 자기 코드와 맞지 않았다 — 관리자가 코드를 잘못 쳤다.
                # 기기 비밀이 맞는 보고 하나로 바로 닫는다(결정 416)
                win.close("code_mismatch", now)
                issued = None
            else:
                if win.knock_id != kid:  # mutcheck: knock-claim-other-window
                    raise _no_window()
                issued = self._knock_issue(win, kid, body, addr, now)
        short = knock_short(kid)
        if issued is None:
            self.log(
                f"pair: {kind} window for {machine} ({short}) closed — the machine reported a "
                "different code"
            )
            return {"v": 1, "state": "closed", "reason": "code_mismatch"}
        self.nearby.remove(kid)  # 연결된 기기는 목록에서 바로 뺀다(§4.4 「떠남」)
        doc, label = issued
        shown = label or "—"
        pool = doc["pool"]
        self.log(
            f"pair: {kind} '{doc['name']}' paired from {addr} (host {shown}, pool {pool or '—'})"
            + f" — knock {short}"  # mutcheck: knock-secret-logged
        )
        return doc

    def _knock_issue(
        self, win: PairWindow, kid: str, body: dict[str, Any], addr: str, now: datetime
    ) -> tuple[dict[str, Any], str]:
        """창 잠금 안에서 부른다. claim 증명을 보고 맞으면 교환과 같은 규칙으로 토큰을 낸다
        (이름 · `name_taken` · 행 쓰기 · `pair_failed` · `used`). 답의 MAC 은 knock 응답
        라벨이다."""
        kind, host_name = win.kind, body["host_name"]
        if not knock_claim_proof_ok(win.code_key, kid, kind, body):
            win.failures += 1  # mutcheck: knock-claim-wrong-proof-not-counted
            if win.failures >= cp.PAIR_WRONG_CODE_LIMIT:
                win.close("too_many_wrong_codes", now)
                self.log(
                    f"pair: {kind} window for {win.knock_name or '—'} ({knock_short(kid)}) closed "
                    f"after {cp.PAIR_WRONG_CODE_LIMIT} wrong codes — connect it again from the "
                    "Nearby tab"
                )
            raise _no_window()
        label = cp.clean_pair_label(host_name)
        name = win.name or label or f"{kind}-{secrets.token_hex(3)}"
        try:
            taken = not win.replace and self.store.token_row(name) is not None
        # 이름을 보는 읽기도 토큰 행 쓰기의 한 단계다 — 실패하면 쓰기 실패와 같은 503(P5 GAP)
        except (StoreError, sqlite3.Error) as e:  # mutcheck: knock-claim-name-read-unguarded
            raise self._knock_store_failed(win, kind, now, e) from e
        if taken:
            # 증명이 맞은 뒤에만 나오는 답이다. 창은 열린 채(LF6)
            raise PairRefusal(
                409,
                f"the coordinator already has a token named '{name}'",
                code="name_taken",
                name=name,
            )
        pool = win.pool if kind == "worker" else None
        # 답에 실을 값은 행을 쓰기 **전에** 만든다(m5tc G2) — 행을 쓴 뒤에는 실패할 일이 없다
        presets = None if pool is None else self.pair_presets_count(pool)
        pair_id = secrets.token_hex(16)
        k = cp.derive_pair_secret(self.pair_key, pair_id)
        pair_secret = cp.format_pair_secret(pair_id, k)
        server_nonce = new_nonce()
        try:
            token = self.store.add_paired_token(
                name,
                kind=kind,
                pool=pool,
                pair_id=pair_id,
                paired_host=label or None,
                paired_addr=addr,
                now=now,
                replace=win.replace,
            )
        except TokenNameTaken as e:
            # 그 사이 rcm token add 가 이름을 가져갔다 — 창은 건드리지 않는다(m5tc G1)
            raise PairRefusal(
                409,
                f"the coordinator already has a token named '{name}'",
                code="name_taken",
                name=name,
            ) from e
        except (StoreError, sqlite3.Error) as e:
            raise self._knock_store_failed(win, kind, now, e) from e
        win.state = "used"
        win.closed_at = now
        win.paired = {
            "name": name,
            "kind": kind,
            "pool": pool,
            "host_name": label or None,
            "addr": addr,
            "at": now,
        }
        mac = knock_response_mac(
            win.code_key,
            knock_id=kid,
            window_id=win.id,
            kind=kind,
            host_name=host_name,
            worker_nonce=body["worker_nonce"],
            server_nonce=server_nonce,
            name=name,
            pool=pool,
            presets_count=presets,
            token=token,
            pair_secret=pair_secret,
        )
        doc = {
            "v": 1,
            "name": name,
            "kind": kind,
            "pool": pool,
            "presets_count": presets,
            "token": token,
            "pair_secret": pair_secret,
            "server_nonce": server_nonce,
            "mac": mac,
        }
        return doc, label

    def _knock_store_failed(
        self, win: PairWindow, kind: str, now: datetime, e: Exception
    ) -> PairRefusal:
        """창 잠금 안에서 부른다. 토큰 행을 읽거나 쓰다 저장소가 실패했다 — 창을 `pair_failed` 로
        닫고 한 줄 남긴 뒤 503 을 돌려준다(교환과 같은 처리)."""
        win.close("pair_failed", now)
        self.log(
            f"pair: {kind} window for {win.knock_name or '—'} closed — the token could not "
            f"be stored ({type(e).__name__}); connect it again from the Nearby tab"
        )
        return PairRefusal(
            503,
            "the coordinator could not store the token and closed the window — connect "
            "this machine again from the Nearby tab",
            code="pair_failed",
        )

    def nearby_doc(self) -> dict[str, Any]:
        """`GET /pair/nearby`(admin) — 근처 목록 · 마지막 검색 · 조회자(§4.4 「목록 읽기」)."""
        now = self.now_fn()
        rows = self.nearby.rows(self._nearby_mono(), self._open_knock_ids())
        windows = self._pair_windows
        with windows.lock:
            windows.expire(now)
            latest: dict[str, PairWindow] = {}
            for w in sorted(windows.windows, key=lambda w: w.opened_at):
                if w.knock_id is not None:
                    latest[w.knock_id] = w
            bound = {
                k: {
                    "id": w.id,
                    "kind": w.kind,
                    "state": w.state,
                    "reason": w.reason,
                    "expires_at": iso(w.expires_at),
                }
                for k, w in latest.items()
            }
        for row in rows:
            label = cp.clean_pair_label(row["name"])
            row["name_taken"] = bool(label) and self.store.token_row(label) is not None
            row["window"] = bound.get(row["id"])
        responder = getattr(self, "responder", None)
        # 응답기가 없거나(광고 꺼짐) 소켓이 실패했으면 「기록 안 함」 — 0명으로 그리지 않는다(LF59)
        # mutcheck: viewer-off-reported-as-recorded
        recorded = responder is not None and responder.error is None
        return {
            "v": 1,
            "advertise": self._advertise_json(),  # type: ignore[attr-defined]
            "search": self.nearby_search.doc(),
            "devices": rows,
            "devices_truncated": self.nearby.truncated,
            "viewers": self.viewers.doc(recorded),
        }

    def nearby_search_start(self) -> dict[str, Any]:
        """`POST /pair/nearby/search`(admin) — 백그라운드 검색을 띄우거나 도는 검색을 함께 쓴다."""
        return {"v": 1, "search": self.nearby_search.start()}

    def record_viewer(self, addr: Any) -> None:
        """서버 응답기의 `on_query` 훅 — `_rcm._tcp` 를 PTR · ANY 로 물은 출발 주소(결정 394)."""
        self.viewers.record(addr, self.now_fn(), mono=self._nearby_mono())

    def _apply_nearby_search(self, result: Any) -> None:
        self.nearby.apply_search(
            result, self.now_fn(), mono=self._nearby_mono(), pinned=self._open_knock_ids()
        )

    # ── 등록 증명 · 거절 MAC ──

    def check_register_proof(
        self,
        token_pair_id: str,
        challenge: Any,
        mac: Any,
        worker_session_id: Any,
        now: datetime | None = None,
    ) -> str | None:
        """짝지은 토큰의 등록 증명(§4.2 「등록 증명」, 313 순서 · V2-6). 통과면 None, 아니면
        `bad_mac` · `expired` · `reused`. K 는 **토큰의** `pair_id` 로 만든다. ①~⑤ 에서 거절된
        요청은 쓴 챌린지 집합을 바꾸지 않는다 — 엿본 챌린지에 틀린 MAC 을 실어 정당한 워커의
        챌린지를 태우지 못한다. 부르는 자리는 M5t-b 등록 순서의 4(PR2)다."""
        at = int((now or self.now_fn()).timestamp())
        verdict = cp.register_proof_verdict(
            self.pair_key, token_pair_id, challenge, mac, worker_session_id, at
        )
        if verdict is not None:
            return verdict
        t = cp.challenge_time(challenge)
        assert t is not None  # 형식은 위에서 봤다
        if not self._pair_challenges.burn(challenge, t, at):
            return "reused"
        return None

    def pair_reject_mac_for(
        self,
        *,
        method: str,
        raw_path: str,
        status: int,
        code: str,
        reason: str,
        nonce: str | None,
        authorization: str | None,
        body_hash: str,
    ) -> str | None:
        """그 거절의 `pair_reject_mac`, 달 수 없으면 None(§4.2 「거절 MAC」). nonce 헤더가 꼴에 맞고
        Bearer 토큰의 행(폐기된 행 포함)에 `pair_id` 가 있을 때만. K 는 그 행의 `pair_id` 로 —
        본문의 어떤 값도 쓰지 않는다(313 과 같은 규칙)."""
        if not isinstance(nonce, str) or not cp.HEX64_RE.fullmatch(nonce):
            return None
        secret = bearer_secret(authorization)
        if secret is None:
            return None
        pair_id = self.store.token_pair_id(secret)  # mutcheck: reject-mac-missing-on-revoked
        if pair_id is None:
            return None
        k = cp.derive_pair_secret(self.pair_key, pair_id)
        bound = nonce  # mutcheck: reject-mac-unbound-nonce
        return cp.pair_reject_mac(k, method, raw_path, status, code, reason, bound, body_hash)


__all__ = [
    "NONCE_HEADER",
    "PAIR_KEY_FILE",
    "REJECT_MAC_KEY",
    "ChallengeLedger",
    "PairKeyError",
    "PairRefusal",
    "PairWindow",
    "PairWindows",
    "PairingMixin",
    "load_or_create_pair_key",
    "new_code",
    "new_nonce",
    "read_pair_key",
    "reject_target",
]
