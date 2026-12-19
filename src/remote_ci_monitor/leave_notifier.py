"""알리미 — 메인이 꺼져 있을 때 끊기를 알리는 Python 워커(M10 §4.3 · §4.5 · §13).

`rcm leave` 의 7b 가 `left.json`(`leaving`)을 쓰고 이 컴퓨터의 일을 멈춘다. 그 뒤 `rcm worker` 는
기동에서 표식을 보고 이 모듈의 `run` 으로 간다. 알리미는 60초마다 메인에 묻는다. 메인이 답하면
사람에게 묻지 않고 `POST /worker/leave` 를 보내고, 끝났다는 401 을 보면 안에서 치우고 종료 0 이다.

알리미는 사는 동안 `left.lock` 을 쥐고 5초마다 그 파일의 mtime 을 고친다(박동). `rcm leave` 는
잠금이 아니라 이 박동으로 알리미를 본다. 토큰은 `Client.token_closed = "leaving"` 이라 두 라우트
말고는 어디에도 실리지 않는다.

바깥 세계(시계 · 기다림 · 서버 고르기 · 클라이언트 · 치우기)는 `Env` 로 주입한다. 시험은 진짜
sleep 도 벽시계 시한도 쓰지 않는다.
"""

from __future__ import annotations

import contextlib
import signal
import sys
import threading
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

from remote_ci_monitor import leave_cleanup, leave_marker
from remote_ci_monitor.client import (
    Client,
    ClientError,
    PairClosed,
    PairGate,
    PairUnverified,
    redact_userinfo,
)

#: 알리미의 한 바퀴 — 메인에 묻는 간격(초)
CYCLE_SECONDS = 60.0
#: 박동 간격(초)
BEAT_SECONDS = 5.0
#: 이 기간이 지나도 메인이 답하지 않으면 치우고 끝낸다
GIVE_UP = timedelta(days=30)
#: 한 바퀴에 보내는 POST 상한(409 뒤 다시 보내기 포함)
POSTS_PER_TURN = 3
#: 곧바로 다시 읽는 바퀴가 이어지는 상한 — 거짓 답이 뜨거운 고리를 만들지 않게
AGAIN_LIMIT = 3
TIME_FORMAT = "%Y-%m-%dT%H:%M:%SZ"

GAVE_UP_LINE = (
    "the coordinator never answered; this computer removed its worker settings — the "
    "coordinator still lists it until someone removes it there"
)


def _stderr(line: str) -> None:
    print(line, file=sys.stderr, flush=True)


def leaving_sentence(marker: dict[str, Any]) -> str:
    return f"this computer is leaving {marker['server']}; it tells it when it answers"


def left_sentence(marker: dict[str, Any], blocked: list[str] | None = None) -> str:
    """`left` 표식의 말 — 시스템 자리의 서비스가 남았으면 그 파일을 대고, 아니면 일반 문장."""
    left = blocked if blocked is not None else list(marker.get("blocked") or [])
    what = ", ".join(left) if left else "this computer's worker settings"
    return (
        f"this worker left {marker['server']} at {marker['at']}; rcm could not remove {what} "
        "(needs an administrator) — it exits 0 at every start until that file is gone"
    )


def marker_sentence(marker: dict[str, Any]) -> str:
    return leaving_sentence(marker) if marker["state"] == "leaving" else left_sentence(marker)


@dataclass
class Env:
    """바깥 세계 — 시험이 바꿔 끼운다. None 이면 진짜를 쓴다."""

    now: Callable[[], datetime] | None = None
    wait: Callable[[float], bool] | None = None
    clock: Callable[[], float] | None = None
    log: Callable[[str], None] | None = None
    platform: str | None = None
    lock: Callable[[Path], tuple[str, int | None]] | None = None
    beat: Callable[[Path], OSError | None] | None = None
    clean: Callable[..., Any] | None = None
    #: 서버를 고른다(짝지은 `auto` 는 hello 를 통과한 하나). None 이면 이번 차례를 건너뛴다
    server: Callable[[Any], str | None] | None = None
    #: 서버 주소로 클라이언트를 만든다
    client: Callable[[str, Any], Client] | None = None


class Beater:
    """박동 — `left.lock` 의 mtime 을 지금으로 고친다. 고치지 못해도 알리미는 그대로 돈다."""

    def __init__(
        self, path: Path, *, log: Callable[[str], None], beat: Callable[[Path], OSError | None]
    ):
        self.path = path
        self.log = log
        self.beat = beat
        self.failed = False

    def tick(self) -> None:
        err = self.beat(self.path)
        if err is None:
            self.failed = False
        elif not self.failed:
            self.failed = True
            self.log(f"cannot update {self.path}: {err.strerror or err}")

    def run(self, stop: Any) -> None:
        """처음 한 번 박동하고 그 뒤 5초마다 한다. `stop.wait(초)` 가 참이면 끝난다."""
        while True:
            self.tick()
            if stop.wait(BEAT_SECONDS):
                return


def _default_server(cfg: Any) -> str | None:
    if not cfg.wants_discovery:
        # `server-moved.json` 의 서버로 시작한다(M9 PR2) — 두 번째 부름부터는 같은 결과다
        from remote_ci_monitor import leave

        leave.move_start(cfg, Path(cfg.data_path))
        return cfg.server
    if not cfg.pair_secret:
        return None
    from remote_ci_monitor import cli

    url, _how = cli._pick_proving(cli._paired_candidates(), cfg.pair_secret)
    return url


def _default_client(server: str, cfg: Any) -> Client:
    gate = PairGate(server, cfg.pair_secret) if cfg.pair_secret else None
    made = Client(server, cfg.token, pair=gate, judge_401=False)
    from remote_ci_monitor import leave

    # mutcheck: leave-notifier-ignores-handed-over
    made.follower = leave.move_follower(cfg, Path(cfg.data_path), _stderr)
    return made


def _parse(at: str) -> datetime | None:
    try:
        return datetime.strptime(at, TIME_FORMAT).replace(tzinfo=UTC)
    except (TypeError, ValueError):
        return None


class _Stop:
    """SIGINT · SIGTERM 으로 켜지는 멈춤 깃발 — 기다림이 깃발을 보고 끝난다."""

    def __init__(self) -> None:
        self.event = threading.Event()

    def wait(self, seconds: float) -> bool:
        return self.event.wait(seconds)

    @contextlib.contextmanager
    def installed(self):
        if threading.current_thread() is not threading.main_thread():
            yield
            return

        def hit(_signum: int, _frame: Any) -> None:
            self.event.set()

        # Windows 의 Ctrl-Break 는 SIGTERM 과 같은 멈춤이다(M5y)
        extra = (signal.SIGBREAK,) if hasattr(signal, "SIGBREAK") else ()
        old = {sig: signal.signal(sig, hit) for sig in (signal.SIGINT, signal.SIGTERM, *extra)}
        try:
            yield
        finally:
            for sig, handler in old.items():
                signal.signal(sig, handler)


class Notifier:
    def __init__(self, args: Any, cfg: Any, env: Env, stop: _Stop, own_session: str | None = None):
        self.args = args
        self.own_session = own_session
        self.cfg = cfg
        self.env = env
        self.stop = stop
        self.now = env.now or (lambda: datetime.now(UTC))
        self.log = env.log or _stderr
        self.sha = leave_marker.token_sha256(cfg.token)
        self.data = Path(cfg.data_path)
        self.marker: dict[str, Any] | None = None
        self.spoken: dict[str, str] = {}
        self.again = 0

    def say(self, key: str, line: str) -> None:
        """상태가 바뀔 때만 한 줄 — 같은 키의 같은 줄은 되풀이하지 않는다."""
        if self.spoken.get(key) != line:
            self.spoken[key] = line
            self.log(line)

    # ── 한 바퀴 ─────────────────────────────────────────────────────────────

    def turn(self) -> str:
        """`wait`(다음 바퀴까지 쉰다) · `again`(곧바로 다시) · `done`(끝났다)."""
        self.marker = leave_marker.marker_for(self.data, self.cfg.token)
        if self.marker is None:  # 표식이 없어졌거나 다른 토큰이다 — 다시 짝지었다
            self.log("the leave marker is gone or belongs to another token — stopping")
            return "gone"
        if self.expired():
            return "expired"
        server = (self.env.server or _default_server)(self.cfg)
        if server is None:
            self.say("server", "no coordinator that proves itself was found; asking again later")
            return "wait"
        client = (self.env.client or _default_client)(server, self.cfg)
        client.token_closed = "leaving"
        try:
            return self._turn_at(client, server)
        finally:
            # 따라가 옮겼으면 다음 바퀴도 새 서버에서 시작한다(파일이 없는 짝짓지 않은 워커도)
            moved = getattr(client, "server", server)
            if moved != server and not self.cfg.wants_discovery:
                self.cfg.server = moved  # mutcheck: leave-notifier-forgets-the-move

    def _turn_at(self, client: Client, server: str) -> str:
        kind, row = self.read(client, server)
        if kind == "done":
            return "done"
        if kind != "ok":
            return "wait"
        for _ in range(POSTS_PER_TURN):
            if row.get("removing"):
                self.say("state", f"{server} is removing this computer; reading again")
                return "wait"
            ids = [j["id"] for j in (*(row.get("jobs") or []), *(row.get("targeted") or []))]
            outcome, payload = self.post(client, server, ids)
            if outcome == "changed":
                row = payload
                continue
            if outcome == "removed":
                self.again += 1
                return "again" if self.again <= AGAIN_LIMIT else "wait"
            return outcome
        return "wait"

    def expired(self) -> bool:
        assert self.marker is not None
        at = _parse(self.marker["at"])
        return at is not None and self.now() - at >= GIVE_UP

    # ── 읽기 ────────────────────────────────────────────────────────────────

    def read(self, client: Client, server: str) -> tuple[str, Any]:
        """(`ok` · `done` · `wait`, 줄). 401 은 짝지은 워커면 거절 MAC 이 맞아야 끝이다."""
        try:
            doc = client.get_json("/worker/device")
        except PairUnverified as e:
            self.say(
                "state", f"{redact_userinfo(server)} could not prove itself; asking again later"
            )
            return "wait", e
        except PairClosed:
            return "wait", None
        except ClientError as e:
            return self.after_error(e, server), e
        row = doc.get("device") if isinstance(doc, dict) else None
        if not isinstance(row, dict):
            self.say("state", f"{redact_userinfo(server)} sent an unexpected answer; asking again")
            return "wait", None
        self.say("state", f"{redact_userinfo(server)} answered")
        return "ok", row

    def after_error(self, e: ClientError, server: str) -> str:
        code = e.body.get("code") if isinstance(e.body, dict) else None
        shown = redact_userinfo(server)
        if e.status == 401:
            if self.cfg.pair_secret and not getattr(e, "reject_verified", False):
                self.say("state", f"{shown} refused the token without proof; asking again later")
                return "wait"
            return "done"
        if e.status == 0:
            self.say("state", f"cannot reach {shown}; asking again later")
        elif e.status == 503 and code in ("handing_over", "handed_over"):
            self.say("state", f"{shown} is handing over; asking again later")
        elif e.status >= 500 or e.status == 404:
            self.say("state", f"{shown} answered {e.status}; asking again later")
        else:
            self.say("state", f"{shown} answered {e.status} {code or ''}; asking again later")
        return "wait"

    # ── 보내기 ──────────────────────────────────────────────────────────────

    def post(self, client: Client, server: str, ids: list[int]) -> tuple[str, Any]:
        shown = redact_userinfo(server)
        try:
            answer = client.post_json("/worker/leave", {"v": 1, "jobs": ids})
        except PairUnverified:
            self.say("state", f"{shown} could not prove its answer; asking again later")
            return "wait", None
        except PairClosed:
            return "wait", None
        except ClientError as e:
            return self.after_post_error(client, shown, e)
        state = answer.get("state") if isinstance(answer, dict) else None
        if self.cfg.pair_secret and not client.pair.leave_verified(  # type: ignore[union-attr]
            200 if state == "removed" else 202,
            str(state),
            answer,
            client.last_nonce,
            client.last_sent_sha256,
        ):
            self.say("state", f"{shown} answered without a valid proof; asking again later")
            return "wait", None
        self.say("state", f"{shown} accepted the leave ({state})")
        return ("removed" if state == "removed" else "wait"), None

    def after_post_error(self, client: Client, shown: str, e: ClientError) -> tuple[str, Any]:
        code = e.body.get("code") if isinstance(e.body, dict) else None
        if e.status == 409 and code == "device_changed":
            row = e.body.get("device")
            if self.cfg.pair_secret and not client.pair.leave_verified(  # type: ignore[union-attr]
                409, "device_changed", e.body, client.last_nonce, client.last_sent_sha256
            ):
                self.say("state", f"{shown} answered 409 without a valid proof; asking again")
                return "wait", None
            if isinstance(row, dict):
                return "changed", row
            return "wait", None
        if e.status == 401:
            if self.cfg.pair_secret and not getattr(e, "reject_verified", False):
                return "wait", None
            return "done", None
        if e.status == 404 and code == "no_such_device":
            return "removed", None  # 이미 지워졌다 — 곧 401 이 온다
        self.say("state", f"{shown} answered {e.status or 'nothing'}; asking again later")
        return "wait", None

    # ── 끝 ──────────────────────────────────────────────────────────────────

    def finish(self, *, expired: bool = False) -> int:
        marker = self.marker
        assert marker is not None
        if expired:
            self.log(GAVE_UP_LINE)
            leave_marker.write_marker(
                self.data,
                server=marker["server"],
                name=marker["name"],
                token_sha256=self.sha,
                at=marker["at"],
                state="leaving",
                proven=marker["proven"],
                blocked=marker.get("blocked") or [],
                notify_expired=True,
            )
        clean = self.env.clean or leave_cleanup.clean
        from remote_ci_monitor.leave import _CleanArgs

        config = getattr(self.args, "config", None) or getattr(self.cfg, "path", None)
        result = clean(
            _CleanArgs(config, getattr(self.args, "data", None)),
            token_sha256=self.sha,
            inside=True,
            # mutcheck: leave-notifier-forgets-own-session
            own_session=self.own_session,
            stop=self.stop.event.is_set,
            log=self.log,
            platform=self.env.platform,
            server=redact_userinfo(marker["server"]),
            name=marker["name"],
            proven=marker["proven"],
        )
        report_clean(result, marker, self.log)
        return 0


def report_clean(result: Any, marker: dict[str, Any], log: Callable[[str], None]) -> None:
    """치우기가 다 하지 못했으면 한 줄로 말한다."""
    if getattr(result, "admin_key", ""):
        from remote_ci_monitor.leave import admin_key_line

        log(admin_key_line(result.admin_key))
    if result.state == "done" or result.state == "other_token":
        return
    left = [*result.blocked, *result.kept, *result.left]
    if result.blocked:
        log(left_sentence(marker, list(result.blocked)))
    elif result.state == "live_worker":
        log("a worker is still running on this computer; it removes its settings when its jobs end")
    elif left:
        log(f"rcm left part of this computer's worker data in place: {', '.join(left)}")


def run(
    args: Any,
    cfg: Any,
    env: Env | None = None,
    *,
    lock: tuple[str, int | None] | None = None,
    own_session: str | None = None,
) -> int:
    """알리미로 돈다. 끝나거나 멈춤 신호를 받으면 0 이다. `lock` 은 도는 워커가 잡은 잠금이다."""
    env = env or Env()
    stop = _Stop()
    notifier = Notifier(args, cfg, env, stop, own_session)
    log = notifier.log
    data = notifier.data
    lock_path = data / leave_marker.LOCK_NAME
    kind, fd = lock if lock is not None else (env.lock or leave_marker.notifier_lock)(lock_path)
    if kind == "held":
        log("another notifier is already telling the coordinator — exiting")
        return 0
    if kind == "unknown":
        log(
            f"cannot lock {lock_path} ({leave_marker.last_lock_errno or 'unknown error'}) — "
            "notifying without the lock; a second notifier would only repeat the same request"
        )
    wait = env.wait or stop.wait
    beater = Beater(lock_path, log=log, beat=env.beat or leave_marker.beat)
    halt = threading.Event()
    thread = threading.Thread(target=beater.run, args=(halt,), name="rcm-leave-beat", daemon=True)
    thread.start()
    try:
        with stop.installed():
            while True:
                outcome = notifier.turn()
                if outcome in ("done", "expired"):
                    halt.set()
                    thread.join(2)
                    return notifier.finish(expired=outcome == "expired")
                if outcome == "gone":
                    return 0
                if outcome == "again":
                    continue
                if wait(CYCLE_SECONDS):
                    return 0
                notifier.again = 0
    finally:
        halt.set()
        if fd is not None:
            leave_marker.release_lock(fd)


# ── `rcm worker` 의 기동 ─────────────────────────────────────────────────────


def left_start(args: Any, cfg: Any, marker: dict[str, Any], env: Env | None = None) -> int:
    """`left` 표식이 맞는 기동 — HTTP 없이 치우기를 다시 해 보고 종료 0 이다(LV33 · LV78)."""
    env = env or Env()
    log = env.log or _stderr
    from remote_ci_monitor.leave import _CleanArgs

    config = getattr(args, "config", None) or getattr(cfg, "path", None)
    clean = env.clean or leave_cleanup.clean
    result = clean(
        _CleanArgs(config, getattr(args, "data", None)),
        token_sha256=leave_marker.token_sha256(cfg.token),
        inside=True,
        own_session=None,
        stop=lambda: False,
        log=log,
        platform=env.platform,
        server=redact_userinfo(marker["server"]),
        name=marker["name"],
        proven=marker["proven"],
    )
    if result.state in ("done", "other_token"):
        return 0
    if result.blocked:
        log(left_sentence(marker, list(result.blocked)))
    else:
        report_clean(result, marker, log)
        if result.state not in ("live_worker", "in_use"):
            log(left_sentence(marker, list(result.kept or result.left or [])))
    return 0


def clean_inside(args: Any, cfg: Any, worker: Any, env: Env | None = None) -> int:
    """도는 워커가 끝난 뒤(`run()` 이 돌아온 뒤)의 치우기 — 검증된 401(J6)이나 `left` 표식이 끝낸
    워커가 부른다(§4.4 · §13 12). 도는 잡의 프로세스가 모두 끝난 다음이다. 부르기 앞에 죽은 세션의
    잠금을 놓고 박동을 멈춘다. 이 프로세스 자신의 세션만 3b 에서 뺀다. 표식을 쓰지 못해도 계속한다
    (13 행). 종료 코드는 늘 0 이다."""
    env = env or Env()
    log = env.log or _stderr
    worker.release_session_locks()
    worker.release_leave()
    own = getattr(worker, "release_own_session", None)
    if own is not None:  # mutcheck: leave-inside-keeps-the-own-session-lock
        own()
    from remote_ci_monitor.leave import _CleanArgs

    sha = leave_marker.token_sha256(cfg.token)
    marker = leave_marker.read_marker(Path(cfg.data_path))
    server = redact_userinfo(marker["server"] if marker else cfg.server)
    config = getattr(args, "config", None) or getattr(cfg, "path", None)
    clean = env.clean or leave_cleanup.clean
    result = clean(
        _CleanArgs(config, getattr(args, "data", None)),
        token_sha256=sha,
        inside=True,
        own_session=getattr(worker, "session_id", None),
        stop=lambda: bool(getattr(worker, "signalled", False)),
        log=log,
        platform=env.platform,
        server=server,
        name=(marker["name"] if marker else None) or getattr(cfg, "name", "") or "",
        proven=True if getattr(worker, "terminal_reason", None) == "token_rejected" else None,
        marker_optional=True,
    )
    report_clean(
        result,
        marker or {"server": server, "at": "", "blocked": [], "state": "left", "proven": None},
        log,
    )
    return 0


def hand_over(args: Any, cfg: Any, worker: Any) -> int:
    """`leaving` 을 본 도는 워커가 멈춘 뒤 그 프로세스가 그대로 알리미가 된다(§4.3 의 2번)."""
    worker.release_session_locks()
    halt, lock = worker._leave_halt, worker.leave_lock
    worker.leave_lock = None
    if halt is not None:
        halt.set()  # 워커의 박동은 알리미의 박동이 이어받는다
    # `run()` 은 레인을 기다리다 시간이 지나면 돌아온다. 아직 도는 레인이 있으면 자기 세션도
    # 「남」으로 읽게 해 치우기가 `live_worker` 로 멈추게 한다(`left` 기동이 나중에 끝낸다. LV128)
    own = getattr(worker, "session_id", None)
    lanes = getattr(worker, "_threads", ())
    # mutcheck: leave-hand-over-ignores-live-lanes
    if any(t.is_alive() for t in lanes):
        own = None
    return run(args, cfg, lock=lock, own_session=own)


def startup(args: Any, cfg: Any, marker: dict[str, Any]) -> int:
    """`cmd_worker` 가 표식이 맞는 기동에서 부른다. `leaving` 은 알리미로, `left` 는 치우기만."""
    if marker["state"] == "leaving":
        return run(args, cfg)
    return left_start(args, cfg, marker)


__all__ = [
    "Beater",
    "Env",
    "GAVE_UP_LINE",
    "Notifier",
    "left_sentence",
    "clean_inside",
    "hand_over",
    "left_start",
    "leaving_sentence",
    "marker_sentence",
    "run",
    "startup",
]
