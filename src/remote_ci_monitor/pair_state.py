"""짝지은 워커의 상태 파일(M5t-c · docs/m5tc-workplan.md §4.3 「상태 파일」, 결정 314 · 340 · 341).

짝지은 워커(설정에 `pair_secret` 이 있음)만 `<워커 data_dir>/pair-state/<pair_id>.json` 을 쓴다.
쓰는 것은 데몬 스레드 `pair-state`(`PairStateWriter`) 하나다 — 레인 · heartbeat 스레드는 값을 바꾸고
그 스레드를 깨울 뿐이다. 판정이 바뀌면 바로, 바뀌지 않아도 60초마다 쓴다. 검증된 종료 증거
(`last_terminal`)는 받은 그 순간 그 자리에서 쓴다 — 그 뒤 SIGKILL 로 죽어도 남는다.

읽는 쪽은 `rcm worker --check` 의 `worker state` 행과 `rcm doctor` 의 `pairing.worker_state` 다.
판정은 `judge_pair_state(doc, now, alive)` 하나가 읽는 표(1~13행)를 위에서 아래로 본다.

비밀은 싣지 않는다 — 토큰 · `pair_secret` · K · 코드 · 세션 id · nonce · `pair_reject_mac` 값은
없다. 세션은 sha256 앞 12자(`session_tag`)만 싣는다. `pair_id` 는 hello 가 평문으로 보내는 값이다.

Windows 에는 uid 와 0600 이 없어 접근 목록을 본다(`winfiles`, docs/m5y-workplan.md §4.6).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import secrets
import stat
import threading
import time
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from remote_ci_monitor import fsops, winapi, winfiles
from remote_ci_monitor.config import read_private

PAIR_STATE_DIR = "pair-state"
#: 판정이 바뀌지 않아도 다시 쓰는 간격 — 끝내는 중에도 돈다
PAIR_STATE_REFRESH_SECONDS = 60.0
#: 읽는 쪽의 「새로움」: 이보다 오래되면 「오래됨」(모름)
PAIR_STATE_STALE_SECONDS = 180
#: 이보다 더 미래인 `updated_at` 도 「오래됨」
PAIR_STATE_FUTURE_SECONDS = 60
#: 쓰기 실패 로그 줄을 되풀이하는 간격
PAIR_STATE_WARN_SECONDS = 600.0
#: 읽는 파일의 상한 — 정상 파일은 1 KiB 안팎이다
PAIR_STATE_MAX_BYTES = 65536

STATE_KEYS = (
    "v",
    "pair_id",
    "dialed",
    "server_identity",
    "registration",
    "reason",
    "reject_verified",
    "since",
    "updated_at",
    "pid",
    "process_start",
    "session_tag",
    "exited",
    "last_terminal",
)
IDENTITIES = ("verified", "failing", "unknown")
REGISTRATIONS = ("none", "registered", "retrying", "failed")
REASONS = (
    "hello_bad_mac",
    "hello_wrong_address",
    "hello_no_answer",
    "hello_unrecognized",
    "discovery_none",
    "discovery_ambiguous",
    "proof_expired",
    "proof_reused",
    "proof_bad_mac",
    "token_rejected",
    "pool_mismatch",
    "fenced",
    "registration_refused",
)
#: `reject_verified` 가 값을 가지는 reason(그 거절의 `pair_reject_mac` 이 검증됐나)
REJECT_REASONS = ("token_rejected", "proof_bad_mac", "pool_mismatch", "fenced")
#: `last_terminal.reason` — 검증된 J6 · J7(3번째) · J9 · J12(펜싱)
TERMINAL_REASONS = ("token_rejected", "proof_bad_mac", "pool_mismatch", "fenced")
#: 끝내는 중이 생기는 종료(J12 펜싱은 잡을 바로 멈추므로 끝내는 중이 없다)
FINISHING_REASONS = ("token_rejected", "proof_bad_mac", "pool_mismatch")
EXIT_REASONS = (
    "stopped",
    "fenced",
    "protocol",
    "token_rejected",
    "proof_bad_mac",
    "pool_mismatch",
)

#: reason 마다 사람에게 보일 요지 — 값은 싣지 않는다. 주소는 `{dialed}`
REASON_TEXT = {
    "hello_bad_mac": "server at {dialed} could not prove it is the coordinator this worker was"
    " paired with",
    "hello_wrong_address": "the coordinator does not answer to {dialed}",
    "hello_no_answer": "cannot verify the server at {dialed} yet (no answer)",
    "hello_unrecognized": "cannot verify the server at {dialed} yet (unrecognized answer)",
    "discovery_none": "no server on this network proves this worker's identity",
    "discovery_ambiguous": "several servers prove this worker's identity — a copied data_dir is"
    " not supported (decision 289)",
    "proof_expired": "the coordinator rejected the pairing proof (expired) — registering again",
    "proof_reused": "the coordinator rejected the pairing proof (reused) — registering again",
    "proof_bad_mac": "the coordinator rejected this worker's pairing proof — the token and"
    " pair_secret may not belong together; pair again",
    "token_rejected": "the coordinator rejected this worker's token (revoked or replaced) —"
    " pair again",
    "pool_mismatch": "this worker's token is bound to another pool — set pool in worker.toml or"
    " pair again",
    "fenced": "replaced by a newer worker process with the same token",
    "registration_refused": "the coordinator refused registration",
}


def reason_text(reason: Any, dialed: Any = None) -> str:
    text = REASON_TEXT.get(reason) if isinstance(reason, str) else None
    if text is None:
        return "pairing state unknown"
    where = dialed if isinstance(dialed, str) and dialed else "the configured server"
    return text.format(dialed=where)


def session_tag(session_id: str) -> str:
    """세션 id 의 sha256 소문자 hex 앞 12자 — 원값은 싣지 않는다."""
    digest = hashlib.sha256(session_id.encode()).hexdigest()
    return digest[:12]


def _iso(at: datetime) -> str:
    return at.astimezone(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


def _parse_iso(text: Any) -> datetime | None:
    if not isinstance(text, str):
        return None
    try:
        at = datetime.fromisoformat(text.replace("Z", "+00:00"))
    except ValueError:
        return None
    return at if at.tzinfo else at.replace(tzinfo=UTC)


def _utcnow() -> datetime:
    return datetime.now(UTC)


def _geteuid() -> int:
    """유효 uid. Windows 에는 없어 0 이고 아무도 견주지 않는다 — 접근 목록을 본다."""
    return os.geteuid() if hasattr(os, "geteuid") else 0


def state_path(data_path: Path, pair_id: str) -> Path:
    return Path(data_path) / PAIR_STATE_DIR / f"{pair_id}.json"


# ── 읽기 ────────────────────────────────────────────────────────────────────


def _read_windows(folder: Path, pair_id: str) -> tuple[str, dict[str, Any] | None]:
    """Windows 의 `read_pair_state`. uid 와 0600 대신 폴더와 파일의 접근 목록을 본다."""
    path = folder / f"{pair_id}.json"
    try:
        for target, is_kind in ((folder, stat.S_ISDIR), (path, stat.S_ISREG)):
            if not is_kind(os.lstat(target).st_mode) or winfiles.is_reparse(target):
                return "unreadable", None
        if winfiles.private_problem(folder) is not None:
            return "unreadable", None
        raw = read_private(path, PAIR_STATE_MAX_BYTES + 1)
        doc = json.loads(raw.decode("utf-8")) if len(raw) <= PAIR_STATE_MAX_BYTES else None
    except FileNotFoundError:
        return "missing", None
    except (OSError, ValueError, RecursionError):
        return "unreadable", None
    if not isinstance(doc, dict) or doc.get("v") != 1 or doc.get("pair_id") != pair_id:
        return "unreadable", None
    return "ok", doc


def read_pair_state(
    data_path: Path, pair_id: str, *, euid: int | None = None
) -> tuple[str, dict[str, Any] | None]:
    """(`missing` · `unreadable` · `ok`, 문서). 링크 · 보통 파일 아님 · 0600 아님 · 소유 uid 가 읽는
    사람의 유효 uid 가 아님(폴더도) · JSON 아님 · `v` ≠ 1 · `pair_id` 가 다름은 모두 `unreadable`
    이다(읽는 표 2번 행). `euid` 는 시험이 다른 소유자를 흉내 낼 때 준다."""
    if winapi.IS_WINDOWS:
        return _read_windows(Path(data_path) / PAIR_STATE_DIR, pair_id)
    me = os.geteuid() if euid is None else euid
    folder = Path(data_path) / PAIR_STATE_DIR
    path = folder / f"{pair_id}.json"
    try:
        fst = os.lstat(folder)
    except FileNotFoundError:
        return "missing", None
    except OSError:
        return "unreadable", None
    if not stat.S_ISDIR(fst.st_mode) or fst.st_uid != me:  # mutcheck: pair-state-uid-not-checked
        return "unreadable", None
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return "missing", None
    except OSError:
        return "unreadable", None
    if not stat.S_ISREG(st.st_mode) or st.st_uid != me or stat.S_IMODE(st.st_mode) != 0o600:
        return "unreadable", None
    try:
        fd = os.open(path, os.O_RDONLY | getattr(os, "O_NOFOLLOW", 0))
        with os.fdopen(fd, "rb") as fh:
            raw = fh.read(PAIR_STATE_MAX_BYTES + 1)
        if len(raw) > PAIR_STATE_MAX_BYTES:
            return "unreadable", None
        doc = json.loads(raw.decode("utf-8"))
    except (OSError, ValueError, RecursionError):
        return "unreadable", None
    if not isinstance(doc, dict) or doc.get("v") != 1 or doc.get("pair_id") != pair_id:
        return "unreadable", None
    return "ok", doc


def writer_alive(doc: dict[str, Any]) -> bool:
    """파일을 쓴 프로세스가 살아 있나 — `pid` 가 살아 있고 그 시작 시각이 `process_start` 와
    같다. 시작 시각을 적지 못한 파일(null)은 pid 만 본다."""
    from remote_ci_monitor.remote_worker import _pid_alive, _same_start

    pid = doc.get("pid")
    if not isinstance(pid, int) or isinstance(pid, bool) or pid <= 0:
        return False
    if not _pid_alive(pid):
        return False
    want = doc.get("process_start")
    if not isinstance(want, str) or not want:
        return True
    return _same_start(pid, want)


@dataclass(frozen=True)
class Judgement:
    """읽는 표 한 행의 판정. `state`: `ok` · `warn` · `fail`(`rcm worker --check` 의 칸).
    `bucket`: `rcm doctor` 의 자리 — None(문제 없음) · `warnings` · `undecided` · `problems`.
    `json_state`: `rcm doctor --json` 의 `pairing.worker_state.state`."""

    state: str
    text: str
    bucket: str | None
    json_state: str
    updated_at: str | None = None


def _j(state: str, text: str, bucket: str | None, doc: dict[str, Any] | None) -> Judgement:
    json_state = {"ok": "ok", "fail": "fail"}.get(state, "unknown")
    updated = doc.get("updated_at") if isinstance(doc, dict) else None
    return Judgement(state, text, bucket, json_state, updated if isinstance(updated, str) else None)


def judge_read(status: str, doc: dict[str, Any] | None, now: datetime, *, alive: bool) -> Judgement:
    """`read_pair_state` 의 결과까지 함께 판정한다(1 · 2번 행 + `judge_pair_state`)."""
    if status == "missing":
        return Judgement(
            "warn", "no paired worker has run with this config yet", "warnings", "none"
        )
    if status != "ok" or doc is None:
        return Judgement("warn", "cannot read the worker's state file", "undecided", "unknown")
    return judge_pair_state(doc, now, alive=alive)


def judge_now(data_path: Path, pair_id: str) -> Judgement:
    """도는 워커가 남긴 파일을 지금 읽은 판정. `worker --check` · doctor · 설치가 같이 쓴다."""
    status, doc = read_pair_state(data_path, pair_id)
    alive = writer_alive(doc) if doc is not None else False
    return judge_read(status, doc, _utcnow(), alive=alive)


def _now_phrase(doc: dict[str, Any]) -> str:
    """4번 행의 「지금 판정의 문장」."""
    if doc.get("registration") == "registered":
        return "registered"
    reason = doc.get("reason")
    if reason in REASON_TEXT:
        return f"retrying — {reason_text(reason, doc.get('dialed'))}"
    return "retrying"


def judge_pair_state(doc: dict[str, Any], now: datetime, *, alive: bool) -> Judgement:
    """읽는 표 3~13행(§4.3). 위에서 아래로 보고 처음 맞는 행 하나로 판정한다(4라운드 V2-4).
    `alive` 는 그 파일을 쓴 프로세스가 살아 있나(`writer_alive`)다."""
    updated = _parse_iso(doc.get("updated_at"))
    fresh = (
        updated is not None
        and (now - updated).total_seconds() <= PAIR_STATE_STALE_SECONDS
        and (updated - now).total_seconds() <= PAIR_STATE_FUTURE_SECONDS
    )
    dialed = doc.get("dialed")
    term = doc.get("last_terminal") if isinstance(doc.get("last_terminal"), dict) else None
    exited = doc.get("exited") if isinstance(doc.get("exited"), dict) else None
    identity, registration, reason = (
        doc.get("server_identity"),
        doc.get("registration"),
        doc.get("reason"),
    )
    live = alive and fresh
    if term is not None:
        what = reason_text(term.get("reason"), dialed)
        at = term.get("at") if isinstance(term.get("at"), str) else "—"
        if live and term.get("reason") in FINISHING_REASONS and registration == "failed":
            return _j("fail", f"stopping: {what} — waiting for running jobs", "problems", doc)
        if live:
            pid = doc.get("pid")
            return _j(
                "fail",
                f"the worker stopped at {at}: {what}; a new process (pid {pid}) is"
                f" {_now_phrase(doc)}",
                "problems",
                doc,
            )
        return _j("fail", f"the worker stopped at {at}: {what}", "problems", doc)
    if not alive:
        if exited is not None:
            at = exited.get("at") if isinstance(exited.get("at"), str) else "—"
            return _j("warn", f"the worker is not running (stopped at {at})", "warnings", doc)
        when = doc.get("updated_at") if isinstance(doc.get("updated_at"), str) else "—"
        return _j("warn", f"the worker that wrote this at {when} is not running", "undecided", doc)
    if not fresh:  # mutcheck: pair-state-stale-read-as-ok
        if updated is None:
            minutes = "—"
        else:
            minutes = str(int(abs((now - updated).total_seconds()) // 60))
        return _j("warn", f"not updated for {minutes} min", "undecided", doc)
    if identity == "verified" and registration == "registered":
        return _j("ok", "the worker is registered with the verified coordinator", None, doc)
    if registration == "retrying" and reason in (*REJECT_REASONS, "registration_refused"):
        text = reason_text(reason, dialed)
        if doc.get("reject_verified") is False:
            text += " (not proved by the coordinator)"
        return _j("fail", text, "problems", doc)
    if (identity == "verified" and registration == "none") or (
        registration == "retrying" and reason in ("proof_expired", "proof_reused")
    ):
        text = reason_text(reason, dialed) if reason else "verified — not registered yet"
        return _j("warn", text, "undecided", doc)
    if identity == "failing":
        return _j("fail", reason_text(reason, dialed), "problems", doc)
    return _j("warn", reason_text(reason, dialed), "undecided", doc)


# ── 쓰기 ────────────────────────────────────────────────────────────────────


class _NotOurs(OSError):
    """상태 폴더가 쓸 자리가 아니다(링크 · 남의 것 · 그룹/기타 비트)."""


class PairStateWriter:
    """상태 파일을 쓰는 데몬 스레드 하나(§4.3 「누가 · 언제」). 다른 스레드는 `update` · `terminal`
    · `registered` 로 값을 바꾸고 이 스레드를 깨울 뿐이다. 끝낼 때는 주 스레드가 `close` 로 이
    스레드를 멈추고(join) `exited` 를 한 번 쓴다."""

    def __init__(
        self,
        data_path: Path,
        pair_id: str,
        *,
        now_fn: Callable[[], datetime] = _utcnow,
        mono_fn: Callable[[], float] = time.monotonic,
        euid_fn: Callable[[], int] = _geteuid,
        log: Callable[[str], None] | None = None,
        pid: int | None = None,
        process_start: str | None = None,
        refresh_seconds: float = PAIR_STATE_REFRESH_SECONDS,
    ):
        self.data_path = Path(data_path)
        self.pair_id = pair_id
        self.now_fn = now_fn
        self.mono_fn = mono_fn
        self.euid_fn = euid_fn
        self.log = log or (lambda msg: None)
        self.refresh_seconds = refresh_seconds
        self._lock = threading.Lock()
        self._write_lock = threading.Lock()
        self._wake = threading.Event()
        self._stop = threading.Event()
        self._thread: threading.Thread | None = None
        self._fail_said_at: float | None = None
        now = _iso(now_fn())
        self._doc: dict[str, Any] = {
            "v": 1,
            "pair_id": pair_id,
            "dialed": None,
            "server_identity": "unknown",
            "registration": "none",
            "reason": None,
            "reject_verified": None,
            "since": now,
            "updated_at": now,
            "pid": os.getpid() if pid is None else pid,
            "process_start": process_start,
            "session_tag": None,
            "exited": None,
            "last_terminal": None,
        }

    @property
    def folder(self) -> Path:
        return self.data_path / PAIR_STATE_DIR

    @property
    def path(self) -> Path:
        return state_path(self.data_path, self.pair_id)

    def snapshot(self) -> dict[str, Any]:
        with self._lock:
            return dict(self._doc)

    def start(self, *, thread: bool = True) -> None:
        """첫 쓰기 전에 자기 파일을 읽는다 — 읽히면 `last_terminal` 을 그대로 옮기고 `exited` 는
        null 로 시작한다(340 · 4라운드 V2-2). 읽히지 않으면 새로 쓰고 로그 한 줄."""
        status, prev = read_pair_state(self.data_path, self.pair_id, euid=self.euid_fn())
        if status == "ok" and prev is not None:
            term = prev.get("last_terminal")
            if isinstance(term, dict) and term.get("reason") in TERMINAL_REASONS:
                with self._lock:
                    self._doc["last_terminal"] = {
                        "reason": term.get("reason"),
                        "at": term.get("at"),
                        "pid": term.get("pid"),
                    }
        elif status == "unreadable":
            self.log("the previous pairing state file could not be read — starting a new one")
        self.write()
        if thread:
            self._thread = threading.Thread(target=self._loop, name="pair-state", daemon=True)
            self._thread.start()

    def _loop(self) -> None:
        while not self._stop.is_set():
            self._wake.wait(self.refresh_seconds)
            self._wake.clear()
            if self._stop.is_set():
                break
            self.tick()

    def tick(self) -> None:
        """한 번 쓴다(`updated_at` 을 새로) — 스레드의 한 바퀴."""
        self.write()

    def set_session(self, session_id: str | None) -> None:
        with self._lock:
            self._doc["session_tag"] = session_tag(session_id) if session_id else None
        self._wake.set()

    def update(self, **fields: Any) -> None:
        """값을 바꾸고 스레드를 깨운다. 판정 조합(신원 · 등록 · reason)이 바뀌면 `since` 를 새로."""
        with self._lock:
            before = (
                self._doc["server_identity"],
                self._doc["registration"],
                self._doc["reason"],
            )
            for key, value in fields.items():
                if key not in STATE_KEYS or key in ("v", "pair_id", "last_terminal", "exited"):
                    raise KeyError(key)
                self._doc[key] = value
            if self._doc["reason"] not in REJECT_REASONS:
                self._doc["reject_verified"] = None
            after = (
                self._doc["server_identity"],
                self._doc["registration"],
                self._doc["reason"],
            )
            if after != before:
                self._doc["since"] = _iso(self.now_fn())
        self._wake.set()

    def registered(self) -> None:
        """등록이 성공했다 — `last_terminal` 이 null 이 되는 유일한 때다."""
        with self._lock:
            self._doc["last_terminal"] = None
        self.update(registration="registered", reason=None, reject_verified=None)

    def terminal(self, reason: str) -> None:
        """검증된 종료 증거(J6 · J7 3번째 · J9 · J12 펜싱). 그 순간 그 자리에서 쓴다."""
        with self._lock:
            self._doc["last_terminal"] = {
                "reason": reason,
                "at": _iso(self.now_fn()),
                "pid": self._doc["pid"],
            }
        self.update(registration="failed", reason=reason, reject_verified=True)
        self.write()

    def release(self) -> None:
        """exec 로 `rcmw` 에 넘기기 직전(M13 PR2) — 스레드를 멈추고 기다린 뒤 파일을 한 번 쓴다.
        `exited` 는 쓰지 않는다. `rcmw` 는 pid 와 시작 시각이 같아 그 파일을 이어 쓴다."""
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        self.write()

    def close(self, code: int, reason: str) -> None:
        """스레드를 멈추고(join) `exited` 를 한 번 쓴다. `last_terminal` 은 건드리지 않는다 —
        멈춤 · 프로토콜 종료가 검증된 종료 증거를 덮지 않는다(340)."""
        self._stop.set()
        self._wake.set()
        if self._thread is not None:
            self._thread.join(timeout=5)
        with self._lock:
            self._doc["exited"] = {  # mutcheck: pair-state-terminal-overwritten-by-stop
                "code": code,
                "reason": reason,
                "at": _iso(self.now_fn()),
                "pid": self._doc["pid"],
            }
        self.write()

    def write(self) -> None:
        """원자 쓰기: 임시 파일(`O_CREAT` · `O_EXCL` · 0600) → `fsync` → `os.replace` → 폴더
        `fsync`. 폴더가 링크 · 남의 것 · 그룹/기타 비트면 쓰지 않는다. 실패는 로그 한 줄(10분
        되풀이)이고 일은 멈추지 않는다."""
        with self._lock:
            self._doc["updated_at"] = _iso(self.now_fn())
            data = json.dumps(self._doc, separators=(",", ":"), sort_keys=True).encode()
        with self._write_lock:
            try:
                self._write_atomic(data)
            except OSError as e:
                now = self.mono_fn()
                if (
                    self._fail_said_at is None
                    or now - self._fail_said_at >= PAIR_STATE_WARN_SECONDS
                ):
                    self._fail_said_at = now
                    why = str(e) if isinstance(e, _NotOurs) else (e.strerror or type(e).__name__)
                    self.log(f"cannot write the pairing state file in {self.folder}: {why}")

    def _write_atomic(self, data: bytes) -> None:
        folder = self.folder
        self.data_path.mkdir(parents=True, exist_ok=True)
        if winapi.IS_WINDOWS:
            with contextlib.suppress(FileExistsError):
                winfiles.make_private_folder(folder)
            if winfiles.is_reparse(folder) or not folder.is_dir():
                raise _NotOurs("the folder is a link or not a folder")
            problem = winfiles.private_problem(folder)
            if problem is not None:
                raise _NotOurs(
                    f"the folder is not private: {problem} — run {winfiles.private_fix(folder)}"
                )
            winfiles.write_private(folder / f"{self.pair_id}.json", data)
            return
        with contextlib.suppress(FileExistsError):
            os.mkdir(folder, 0o700)
        st = os.lstat(folder)
        if stat.S_ISLNK(st.st_mode) or not stat.S_ISDIR(st.st_mode):
            raise _NotOurs("the folder is a link or not a folder")
        if st.st_uid != self.euid_fn():
            raise _NotOurs("the folder belongs to another user")
        if stat.S_IMODE(st.st_mode) & 0o077:
            raise _NotOurs("the folder is readable by others — chmod 700 it")
        name = f"{self.pair_id}.json"
        tmp = folder / f".{name}.tmp-{os.getpid()}-{secrets.token_hex(4)}"
        flags = os.O_CREAT | os.O_EXCL | os.O_WRONLY | getattr(os, "O_NOFOLLOW", 0)
        fd = os.open(tmp, flags, 0o600)
        try:
            try:
                view = memoryview(data)
                while view:
                    n = os.write(fd, view)
                    view = view[n:]
                os.fsync(fd)
            finally:
                os.close(fd)
            fsops.replace(tmp, folder / name)  # mutcheck: pair-state-written-in-place
        except BaseException:
            with contextlib.suppress(OSError):
                fsops.unlink(tmp)
            raise
        with contextlib.suppress(OSError):
            dfd = os.open(folder, os.O_RDONLY)
            try:
                os.fsync(dfd)
            finally:
                os.close(dfd)


__all__ = [
    "EXIT_REASONS",
    "PAIR_STATE_DIR",
    "PAIR_STATE_REFRESH_SECONDS",
    "PAIR_STATE_STALE_SECONDS",
    "REASONS",
    "TERMINAL_REASONS",
    "Judgement",
    "PairStateWriter",
    "judge_now",
    "judge_pair_state",
    "judge_read",
    "read_pair_state",
    "reason_text",
    "session_tag",
    "state_path",
    "writer_alive",
]
