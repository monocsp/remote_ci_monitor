"""`rcm leave` 의 엔진(M10 §4.2 · §4.3 · §13).

서브가 자기 컴퓨터에서 메인과의 연결을 끊고 이 컴퓨터의 워커 설정 · 서비스 · 데이터를 치운다. 차례:
설정 → 표식 → 서버 → 줄 읽기(`GET /worker/device`) → 보이고 묻기 → 보내기(`POST /worker/leave`) →
기다림 → 치우기(`leave_cleanup.clean`). 메인이 닿지 않으면 이 컴퓨터만 먼저 끊고(7b) 알리미를
세운다.

바깥 세계(서버 · 시계 · 서비스 관리자 · 프로세스 띄우기)는 `Env` 로 주입한다. 시험은 진짜 sleep 도
벽시계 시한도 쓰지 않는다.
"""

from __future__ import annotations

import contextlib
import errno
import json
import os
import signal
import subprocess
import sys
import threading
import time
import tomllib
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from remote_ci_monitor import install, leave_cleanup, leave_marker, winapi
from remote_ci_monitor.client import (
    SERVER_MOVED_FILE,
    Client,
    ClientError,
    MoveFollower,
    PairClosed,
    PairGate,
    PairUnverified,
    apply_moved_to_config,
    redact_userinfo,
)
from remote_ci_monitor.config import ConfigError, user_config_dir
from remote_ci_monitor.core import setup as core_setup

JSON_KEYS = (
    "v",
    "name",
    "server",
    "state",
    "proven",
    "why",
    "code",
    "cancelled",
    "keeps",
    "notifier",
)
EXIT_CODES = {
    "removed": 0,
    "removed_earlier": 0,
    "refused": 1,
    "failed": 1,
    "declined": 2,
    "usage": 2,
    "leaving": 3,
}
#: 기다림에서 서버가 이 초를 넘겨 답하지 않으면 7b 로 간다
WAIT_FAIL_SECONDS = 60.0
WAIT_POLL_SECONDS = 5.0
#: 알리미를 보는 시간(§4.2 7b) — 처음 10초는 있는 워커의 박동을 기다리고, 그 뒤 15초 안에 박동 둘
NOTIFIER_QUIET_SECONDS = 10.0
NOTIFIER_WINDOW_SECONDS = 15.0
BEAT_GAP_SECONDS = 4.0
SIGNAL_EXIT = 130
#: 관리자 계정은 승격 없이 관리자 키 파일의 rcm 줄을 뺄 수 없다(`ssh-admin-wanted`, §4.4)
ADMIN_KEY_LINE = (
    "this account is an administrator: the rcm line in the administrators' SSH key file is "
    "removed at the next elevated run (run the installer again as administrator)"
)
#: 관리자인지 판정하지 못했다 — 관리자로 보고 표시를 남긴다(F72)
ADMIN_KEY_MAYBE_LINE = (
    "this account may be an administrator: if it is, the rcm line in the administrators' SSH key "
    "file is removed at the next elevated run (run the installer again as administrator)"
)


def admin_key_line(kind: str) -> str:
    return ADMIN_KEY_LINE if kind == "admin" else ADMIN_KEY_MAYBE_LINE


@dataclass
class Result:
    state: str
    name: str | None = None
    server: str | None = None
    proven: bool | None = None
    why: str | None = None
    code: str | None = None
    cancelled: list[int] = field(default_factory=list)
    keeps: list[str] = field(default_factory=list)
    notifier: str | None = None
    #: 치우기가 신호로 끊겼으면 그 종료 코드(JSON 에는 싣지 않는다)
    signal: int | None = None

    @property
    def exit(self) -> int:
        if self.signal is not None:
            return self.signal
        return EXIT_CODES.get(self.state, 1)

    def doc(self) -> dict[str, Any]:
        return {
            "v": 1,
            "name": self.name,
            "server": self.server,
            "state": self.state,
            "proven": self.proven,
            "why": self.why,
            "code": self.code,
            "cancelled": list(self.cancelled),
            "keeps": list(self.keeps),
            "notifier": self.notifier,
        }


def _err(line: str) -> None:
    print(line, file=sys.stderr)


def _out(line: str) -> None:
    print(line)


def _stat_mtime(path: Path) -> float | None:
    """`left.lock` 의 mtime. 없으면 None, 읽을 수 없으면 OSError."""
    try:
        return os.stat(path).st_mtime
    except FileNotFoundError:
        return None


#: 부모가 속한 Job 에서 떨어져 나가는 생성 플래그 — Job 이 허락하지 않으면 접근 거부다
CREATE_BREAKAWAY_FROM_JOB = 0x01000000


def _spawn(argv: list[str], log_path: Path) -> subprocess.Popen | None:
    """새 세션으로 띄운다 — stdin 은 /dev/null, 출력은 로그에 덧붙인다. 띄운 프로세스를 돌려준다.

    Windows 는 새 프로세스 그룹에 콘솔 없이 띄운다. `winproc.spawn` 의 Job Object 는
    `KILL_ON_JOB_CLOSE` 라서 `rcm leave` 가 끝나면 커널이 그 안의 알리미도 끝낸다 — 알리미는
    `rcm leave` 보다 오래 살아야 하므로 Job 에 넣지 않는다."""
    log_path.parent.mkdir(parents=True, exist_ok=True)
    if winapi.IS_WINDOWS:
        return _spawn_windows(argv, log_path)
    with open(log_path, "ab") as log:
        return subprocess.Popen(  # noqa: S603 — 이 설치의 rcm 을 같은 인자로 다시 띄운다
            argv,
            stdin=subprocess.DEVNULL,
            stdout=log,
            stderr=log,
            start_new_session=True,
            close_fds=True,
        )


def _spawn_windows(argv: list[str], log_path: Path) -> subprocess.Popen:
    """알리미를 Windows 에서 띄운다. 로그는 삭제를 나누어 연다 — 파이썬 `open()` 의 핸들은 삭제를
    나누지 않아서 알리미가 자기 로그(`leave-notifier.log`)를 쥔 채로는 치우기가 그 파일을 옮기지
    못한다. 부모가 Job 안에 있으면 먼저 Job 에서 떨어져 나가 보고, 허락하지 않으면 그냥 띄운다."""
    fd = winapi.open_shared(log_path)
    try:
        os.lseek(fd, 0, os.SEEK_END)
        flags = winapi.CREATE_NEW_PROCESS_GROUP | winapi.CREATE_NO_WINDOW
        for extra in (CREATE_BREAKAWAY_FROM_JOB, 0):
            try:
                return subprocess.Popen(  # noqa: S603 — 이 설치의 rcm 을 같은 인자로 다시 띄운다
                    argv,
                    stdin=subprocess.DEVNULL,
                    stdout=fd,
                    stderr=fd,
                    creationflags=flags | extra,
                    close_fds=True,
                )
            except OSError:
                if not extra:
                    raise
        raise AssertionError("unreachable")
    finally:
        os.close(fd)


def _worker_argv(config: Path) -> list[str]:
    """같은 설치의 `rcm worker --config <worker.toml>`."""
    first = sys.argv[0] if sys.argv else ""
    if first and os.path.basename(first).startswith("rcm") and os.access(first, os.X_OK):
        return [first, "worker", "--config", str(config)]
    code = "import sys; from remote_ci_monitor.cli import main; sys.exit(main())"
    return [sys.executable, "-c", code, "worker", "--config", str(config)]


def _default_worker_toml() -> Path:
    """`--config` 이 없을 때 워커가 읽는 설정 — 파일 이름을 줘서 그 파일이 있는 배치를 고른다."""
    return user_config_dir("worker.toml") / "worker.toml"


def _default_client_toml() -> Path | None:
    path = user_config_dir("client.toml") / "client.toml"
    return path if path.is_file() else None


@dataclass
class Env:
    """바깥 세계 — 시험이 통째로 바꿔 끼운다."""

    out: Callable[[str], None] = _out
    err: Callable[[str], None] = _err
    isatty: Callable[[], bool] = lambda: sys.stdin.isatty()
    ask: Callable[[str], str] = input
    clock: Callable[[], float] = time.monotonic
    sleep: Callable[[float], None] = time.sleep
    now: Callable[[], datetime] = lambda: datetime.now(UTC)
    #: 아래는 None 이면 진짜를 고른다
    load_config: Callable[[Any], Any] | None = None
    candidates: Callable[[], list[str]] | None = None
    pick: Callable[[list[str], str], tuple[str | None, str]] | None = None
    clean: Callable[..., Any] | None = None
    platform: str | None = None
    spawn: Callable[[list[str], Any], None] | None = None
    stat_mtime: Callable[[Any], float | None] | None = None
    worker_alive: Callable[[Any], bool] | None = None
    stop: Callable[[], bool] | None = None
    client_toml: Callable[[], Any] | None = None


class _Stopper:
    """치우기가 멈춤을 묻는 함수. 치우는 동안만 SIGINT · SIGTERM 을 받아 깃발로 바꾼다 — 묻거나
    보내는 동안의 Ctrl-C 는 평범한 `KeyboardInterrupt` 로 둔다(§4.2 6 · 7)."""

    def __init__(self, inner: Callable[[], bool] | None):
        self.inner = inner
        self.code: int | None = None

    def __call__(self) -> bool:
        return self.code is not None or bool(self.inner and self.inner())

    @contextlib.contextmanager
    def installed(self):
        if threading.current_thread() is not threading.main_thread():
            yield
            return

        def hit(signum: int, _frame: Any) -> None:
            self.code = 128 + signum

        # Windows 의 Ctrl-Break 는 SIGTERM 과 같은 멈춤이다(M5y)
        sigs = (signal.SIGINT, signal.SIGTERM, *_ctrl_break())
        old = {sig: signal.signal(sig, hit) for sig in sigs}
        try:
            yield
        finally:
            for sig, handler in old.items():
                signal.signal(sig, handler)


def _ctrl_break() -> tuple[int, ...]:
    return (signal.SIGBREAK,) if hasattr(signal, "SIGBREAK") else ()


def move_start(cfg: Any, data: Path) -> None:
    """시작할 때의 규칙(M9 PR2): `server-moved.json` 의 `from` 이 설정의 `server` 와 같으면 `to` 로
    시작한다. 짝지은 워커는 `to` 를 hello 로 다시 증명받고, 증명하지 못하면 설정의 주소다."""
    from remote_ci_monitor import cli

    prove = cli._prover(getattr(cfg, "pair_secret", "") or "")
    # mutcheck: notifier-ignores-moved-server
    apply_moved_to_config(cfg, data / SERVER_MOVED_FILE, prove=prove)


def move_follower(cfg: Any, data: Path, say: Callable[[str], None]) -> MoveFollower:
    """503 `handed_over` 를 따라가는 쪽(mDNS 로 다시 찾지는 않는다)."""
    return MoveFollower(
        configured=getattr(cfg, "configured_server", None) or cfg.server,
        moved_path=data / SERVER_MOVED_FILE,
        candidates=None,
        say=say,
    )


class _Done(Exception):
    """엔진의 중간에서 결과를 바로 내고 싶을 때."""

    def __init__(self, result: Result):
        super().__init__(result.state)
        self.result = result


def _minutes(seconds: int) -> str:
    return f"{seconds // 60} min" if seconds >= 60 else f"{seconds} s"


class _Leaver:
    def __init__(self, args: Any, env: Env):
        self.args = args
        self.env = env
        self.say = env.err
        self.cfg: Any = None
        self.config: Path = Path()
        self.data: Path = Path()
        self.sha = ""
        self.name: str | None = None
        self.server: str | None = None
        self.paired = False
        self.client: Client | None = None
        self.confirmed = False
        self.marker: dict[str, Any] | None = None
        self.platform = env.platform or sys.platform

    # ── 결과 만들기 ─────────────────────────────────────────────────────────

    def result(self, state: str, **kw: Any) -> Result:
        shown = None
        if self.server is not None:
            shown = self.server if self.server == "auto" else redact_userinfo(self.server)
        base: dict[str, Any] = {"name": self.name, "server": shown}
        base.update(kw)
        return Result(state, **base)

    def usage(self, message: str) -> Result:
        self.say(message)
        return self.result("usage")

    # ── 차례 ────────────────────────────────────────────────────────────────

    def run(self) -> Result:
        try:
            return self._run()
        except _Done as done:
            return done.result

    def _run(self) -> Result:
        env, args = self.env, self.args
        load = env.load_config or _default_load
        try:
            self.cfg = load(args)
        except ConfigError as e:
            return self.usage(str(e))
        cfg = self.cfg
        if not cfg.token:
            return self.usage(
                "no worker token: set RCM_WORKER_TOKEN (create one on the server with "
                "`rcm token add NAME --worker`)"
            )
        path = getattr(args, "config", None)
        self.config = Path(path).expanduser() if path else _default_worker_toml()
        self.data = Path(cfg.data_path)
        if winapi.IS_WINDOWS:  # mutcheck: win-leave-data-guard
            # 표식 · 알리미 로그 · 설정 쓰기보다 먼저: 서버 data 에는 아무것도 쓰지 않는다(R2-1)
            problem = leave_cleanup.data_problem(self.data, self.say)
            if problem is not None:
                self.say(f"rcm will not leave from {self.data}: {problem}")
                return self.result("failed", why="data_dir_refused")
        self.sha = leave_marker.token_sha256(cfg.token)
        self.name = (getattr(cfg, "name", "") or None) or None
        self.paired = bool(cfg.pair_secret)
        self.server = cfg.server

        doc = leave_marker.read_marker(self.data)
        if doc is not None and doc["token_sha256"] == self.sha:
            self.marker = doc
            self.name = doc["name"] or self.name
            self.server = doc["server"] or self.server
            if doc["state"] == "left":  # 이미 끊었다 — 치우기만 다시 해 본다(HTTP 없음)
                return self.finish("removed_earlier", proven=doc["proven"])
            self.confirmed = True  # leaving — 이미 확인을 받았다
        elif not getattr(args, "yes", False) and not env.isatty():
            return self.usage(
                "cannot ask without a terminal: run it in a terminal or pass --yes to confirm"
            )

        if not cfg.wants_discovery:
            move_start(cfg, self.data)
        server = self.pick_server()
        self.server = server
        gate = PairGate(server, cfg.pair_secret, clock=env.clock) if self.paired else None
        self.client = Client(server, cfg.token, pair=gate, judge_401=False)
        # mutcheck: leave-ignores-handed-over
        self.client.follower = move_follower(cfg, self.data, self.say)

        kind, payload = self.read_device()
        if kind == "ok":
            return self.after_read(payload)
        return self.after_failed_read(kind, payload)

    # ── 서버 ────────────────────────────────────────────────────────────────

    def pick_server(self) -> str:
        cfg, env = self.cfg, self.env
        if not cfg.wants_discovery:
            return cfg.server
        if not self.paired:
            raise _Done(self.usage('server = "auto" needs a paired worker'))
        pick, cands = env.pick, env.candidates
        if pick is None or cands is None:
            from remote_ci_monitor import cli

            pick = pick or cli._pick_proving
            cands = cands or cli._paired_candidates
        url, _how = pick(cands(), cfg.pair_secret)
        if url is None:
            self.server = "auto"
            raise _Done(self.leaving("not_found"))
        return url

    # ── 줄 읽기(5) ──────────────────────────────────────────────────────────

    def read_device(self) -> tuple[str, Any]:
        """(종류, 값). 종류: ok · gone · handing_over · handed_over · old · refused · unverified ·
        unreachable · server_error."""
        assert self.client is not None
        try:
            doc = self.client.get_json("/worker/device")
        except PairUnverified as e:
            return ("unreachable" if e.hello.status == 0 else "unverified"), e
        except PairClosed as e:  # 이 프로세스가 토큰 관문을 닫았다 — 읽지 못했다
            return "unreachable", e
        except ClientError as e:
            return self.classify(e), e
        row = doc.get("device") if isinstance(doc, dict) else None
        if not isinstance(row, dict):
            return "server_error", None
        return "ok", row

    def classify(self, e: ClientError) -> str:
        code = e.body.get("code") if isinstance(e.body, dict) else None
        if e.status == 0:
            return "unreachable"
        if e.status == 401:
            return "gone"
        if e.status == 503 and code == "handing_over":
            return "handing_over"
        if e.status == 503 and code == "handed_over":
            return "handed_over"
        if e.status == 404 and not code:
            return "old"
        if e.status >= 500:
            return "server_error"
        return "refused"

    def after_failed_read(self, kind: str, err: Any) -> Result:
        if kind == "gone":
            if self.paired and not getattr(err, "reject_verified", False):
                return self.leaving("unverified")
            if not self.paired and not self.confirmed and not self.args.yes:
                self.ask_or_decline(f"Leave {self.display()}? The jobs are unknown. [y/N] ")
            self.say("the coordinator had already removed this machine")
            return self.finish("removed_earlier", proven=True if self.paired else False)
        if kind == "handing_over":
            return self.refuse("handing_over")
        if kind == "refused":
            return self.refuse(err.body.get("code") if err is not None else None)
        why = {
            "old": "old_coordinator",
            "unverified": "unverified",
            "unreachable": "unreachable",
            "server_error": "server_error",
            # 따라가지 못한 알림이다 — 짝지은 워커는 새 주소를 증명받지 못한 것(LV142)
            "handed_over": "unverified" if self.paired else "server_error",
        }[kind]
        return self.leaving(why)

    def refuse(self, code: str | None) -> Result:
        if code == "handing_over":
            self.say(
                f"{self.display()} is handing the coordinator role over right now — "
                "leave after it finishes"
            )
        else:
            self.say(f"{self.display()} refused: {code or 'no code'}")
        return self.result("refused", code=code)

    def display(self) -> str:
        server = (self.client.server if self.client is not None else self.server) or ""
        return server if server == "auto" else redact_userinfo(server)

    # ── 보이고 묻기(6) · 보내기(7) ──────────────────────────────────────────

    def after_read(self, row: dict[str, Any]) -> Result:
        self.name = row.get("name") or self.name
        if row.get("removing"):
            who = row["removing"]
            self.say(
                f"this machine is already being removed (by {who.get('by')} since "
                f"{who.get('at')}) — waiting for it to finish; cancelled jobs do not come back"
            )
            return self.wait(proven_hint=None)
        while True:
            ids = self.show(row)
            if not self.args.yes and not self.confirmed:
                n = len(ids)
                prompt = (
                    f"Cancel these {n} jobs and leave {self.display()}? "
                    "Cancelled jobs do not come back. [y/N] "
                    if ids
                    else f"Leave {self.display()}? [y/N] "
                )
                self.ask_or_decline(prompt)
            row2 = self.send(ids)
            if row2 is None:
                return self.sent_result
            row = row2  # 409 + TTY — 새 줄을 보이고 다시 묻는다

    def show(self, row: dict[str, Any]) -> list[int]:
        say = self.say
        jobs, targeted = row.get("jobs") or [], row.get("targeted") or []
        say(f"{self.display()}: this computer is connected as {row.get('name')}")
        for j in jobs:
            mark = " · irreversible" if j.get("irreversible") else ""
            say(
                f"  running #{j['id']} · {j.get('preset')} · {j.get('state')} · "
                f"{j.get('requester')} · {j.get('joiners', 0)} joined{mark}"
            )
        for j in targeted:
            mark = " · irreversible" if j.get("irreversible") else ""
            say(f"  waiting for this computer #{j['id']} · {j.get('preset')}{mark}")
        for h in row.get("holds") or []:
            say(f"  open hold of #{h['job_id']} stays — `rcm release-hold {h['job_id']}` frees it")
        waiting = row.get("pool_waiting")
        if waiting:
            say(f"  {waiting} waiting jobs of pool {row.get('pool')} are not cancelled")
        closes = row.get("closes_in_seconds")
        if closes is not None:
            say(f"  the jobs that cannot be reached close in {_minutes(int(closes))}")
        say(
            "this computer's rcm worker settings and service are removed when the coordinator "
            "confirms"
        )
        return [j["id"] for j in (*jobs, *targeted)]

    def ask_or_decline(self, prompt: str) -> None:
        try:
            answer = self.env.ask(prompt)
        except (KeyboardInterrupt, EOFError):
            raise _Done(self.result("declined")) from None
        if answer.strip().lower() not in ("y", "yes"):
            raise _Done(self.result("declined"))

    sent_result: Result

    def send(self, ids: list[int]) -> dict[str, Any] | None:
        """`POST /worker/leave`. 409 + 터미널이면 새 줄을 돌려주고(다시 묻는다), 그 밖에는 None 이고
        `sent_result` 에 결과를 둔다."""
        assert self.client is not None
        client = self.client
        try:
            answer = client.post_json("/worker/leave", {"v": 1, "jobs": ids})
        except PairUnverified as e:
            self.sent_result = self.leaving("unverified" if e.hello.status else "unreachable")
            return None
        except KeyboardInterrupt:
            self.sent_result = self.leaving("no_answer_after_send")
            return None
        except ClientError as e:
            return self.after_post_error(e)
        state = answer.get("state") if isinstance(answer, dict) else None
        if self.paired and not client.pair.leave_verified(  # type: ignore[union-attr]
            200 if state == "removed" else 202,
            str(state),
            answer,
            client.last_nonce,
            client.last_sent_sha256,
        ):
            self.sent_result = self.leaving("unverified")
            return None
        cancelled = sorted({*answer.get("cancelled", []), *answer.get("cancelling", [])})
        if state == "removed":
            if not self.paired:
                self.say("(unpaired worker: the coordinator's answer is not signed)")
            self.sent_result = self.finish("removed", proven=self.paired, cancelled=cancelled)
        else:
            if not self.paired:
                self.say("(unpaired worker: the coordinator's answer is not signed)")
            self.sent_result = self.wait(proven_hint=self.paired, cancelled=cancelled)
        return None

    def after_post_error(self, e: ClientError) -> dict[str, Any] | None:
        assert self.client is not None
        code = e.body.get("code") if isinstance(e.body, dict) else None
        if e.status == 0:
            self.sent_result = self.leaving("no_answer_after_send")
        elif e.status == 409 and code == "device_changed":
            if self.paired and not self.client.pair.leave_verified(  # type: ignore[union-attr]
                409, "device_changed", e.body, self.client.last_nonce, self.client.last_sent_sha256
            ):
                self.sent_result = self.leaving("unverified")
                return None
            self.say(
                f"{self.display()} did not remove this connection; if this name was being removed "
                "and connected again, jobs of the earlier connection may already be cancelled "
                "(they do not come back)"
            )
            row = e.body.get("device")
            if (
                self.args.yes
                or self.confirmed
                or not self.env.isatty()
                or not isinstance(row, dict)
            ):
                self.sent_result = self.result("refused", code="device_changed")
                return None
            return row
        elif e.status == 503 and code == "handing_over":
            self.sent_result = self.refuse("handing_over")
        elif e.status == 503 and code == "handed_over":
            self.sent_result = self.leaving("unverified" if self.paired else "server_error")
        elif e.status == 404 and code == "no_such_device":
            self.sent_result = self.wait(proven_hint=self.paired)
        elif e.status == 401:
            if self.paired and not e.reject_verified:
                self.sent_result = self.leaving("unverified")
            else:
                self.sent_result = self.finish("removed", proven=self.paired)
        elif e.status >= 500:
            self.sent_result = self.leaving("server_error")
        else:
            self.sent_result = self.refuse(code)
        return None

    # ── 기다림(8) ───────────────────────────────────────────────────────────

    def wait(self, *, proven_hint: bool | None, cancelled: list[int] | None = None) -> Result:
        env = self.env
        failing_since: float | None = None
        try:
            while True:
                env.sleep(WAIT_POLL_SECONDS)
                kind, payload = self.read_device()
                if kind == "ok":
                    failing_since = None
                    closes = payload.get("closes_in_seconds")
                    if closes is not None:
                        self.say(
                            f"waiting for {self.display()} — closes in {_minutes(int(closes))}"
                        )
                    continue
                if kind == "gone":
                    if not self.paired:
                        return self.finish("removed", proven=False, cancelled=cancelled)
                    if getattr(payload, "reject_verified", False):
                        return self.finish("removed", proven=True, cancelled=cancelled)
                if failing_since is None:
                    failing_since = env.clock()
                elif env.clock() - failing_since > WAIT_FAIL_SECONDS:
                    return self.leaving("wait_timeout")
        except KeyboardInterrupt:
            return self.leaving("wait_detached")

    # ── 이 컴퓨터만 먼저 끊기(7b) ───────────────────────────────────────────

    def leaving(self, why: str) -> Result:
        env = self.env
        if not self.confirmed and not self.args.yes:
            self.ask_or_decline(
                f"the coordinator cannot be reached ({why}) — this computer stops now and "
                f"{self.display()} is told when it answers. Jobs it was running there end as lost "
                "after the disconnect grace; an irreversible one leaves its group on hold until "
                "`rcm release-hold <job>` on the coordinator. Continue? [y/N] "
            )
        at = self.marker["at"] if self.marker else env.now().strftime("%Y-%m-%dT%H:%M:%SZ")
        err = leave_marker.write_marker(
            self.data,
            server=self.display(),
            name=self.name or "",
            token_sha256=self.sha,
            at=at,
            state="leaving",
            proven=None,
        )
        if err is not None:
            self.say(f"cannot write {self.data / leave_marker.MARKER_NAME}: {err.strerror or err}")
            return self.result("failed", why="local_write_failed")
        self.confirmed = True
        notifier = self.start_notifier()
        keeps = [str(self.config), str(self.data), *self.service_files()]
        return self.result("leaving", why=why, notifier=notifier, keeps=keeps)

    def service_files(self) -> list[str]:
        try:
            plan = leave_cleanup._service_plan(self.config)
        except Exception:  # noqa: BLE001 — 서비스를 못 찾아도 끊기는 한다
            return []
        return [str(s.entry) for s in plan.mine if s.entry is not None]

    def start_notifier(self) -> str | None:
        env = self.env
        manager = core_setup.manager_of(self.platform)
        try:
            mine = leave_cleanup._service_plan(self.config).mine
        except Exception:  # noqa: BLE001
            mine = []
        svc = mine[0] if mine and manager is not None else None
        stat = env.stat_mtime or _stat_mtime
        lock = self.data / leave_marker.LOCK_NAME
        # Rust 도 같은 길이다(M13 PR4 · L9) — `rcmw` 는 표식을 보고 스스로 알리미가 되어
        # 박동한다. 박동이 있으면 그 프로세스가 알리미이고 없으면 서비스를 다시 시작하거나
        # 알리미 프로세스를 띄운다
        seen = self.watch(stat, lock, NOTIFIER_QUIET_SECONDS, need=1)
        if seen == "yes":
            seen = self.watch(stat, lock, NOTIFIER_WINDOW_SECONDS)
        elif seen == "no":
            if svc is not None:
                self.restart(svc, manager)
            elif not self.spawn_process():
                seen = "no"
                return self.report_notifier(seen, lock, None)
            seen = self.watch(stat, lock, NOTIFIER_WINDOW_SECONDS)
        return self.report_notifier(seen, lock, "service" if svc is not None else "process")

    def report_notifier(self, seen: str, lock: Path, kind: str | None) -> str | None:
        who, name = self.display(), self.name or "this computer"
        if seen == "yes" and kind is not None:
            self.say(
                f"the coordinator cannot be reached — this computer stops now and tells {who} "
                "when it answers. Jobs it was running there end as lost after the disconnect "
                "grace; an irreversible one leaves its group on hold until `rcm release-hold "
                "<job>` on the coordinator"
            )
            if kind == "process":
                self.say(
                    "this computer has no rcm service for this worker; the notifier runs in the "
                    f"background until {who} answers or this computer restarts — after a restart, "
                    "run `rcm leave` again"
                )
            return kind
        if seen.startswith("unreadable"):
            errname = seen.split(":", 1)[1] if ":" in seen else "EIO"
            self.say(
                f"rcm cannot tell whether a notifier runs here ({lock} cannot be read: {errname}) "
                f"— run `rcm leave` again later, or remove {name} on {who}'s screen once it is back"
            )
            return None
        self.say(
            f"nothing is running on this computer to tell {who} — run `rcm leave` again, or "
            f"remove {name} on {who}'s screen once it is back"
        )
        return None

    def watch(
        self, stat: Callable[[Any], float | None], lock: Path, window: float, *, need: int = 2
    ) -> str:
        """`left.lock` 의 박동을 본다 — 1초마다 stat. `need` 가 1 이면 어떤 바뀜이든 하나, 2 면
        첫 바뀜에서 4초 이상 뒤의 바뀜 하나가 더 있어야 한다. 읽지 못하면 `unreadable:<이름>`."""
        env = self.env
        try:
            last = stat(lock)
        except OSError as e:
            return f"unreadable:{errno.errorcode.get(e.errno or 0, 'EIO')}"
        started = env.clock()
        first: float | None = None
        while env.clock() - started < window:
            env.sleep(1.0)
            try:
                cur = stat(lock)
            except OSError as e:
                return f"unreadable:{errno.errorcode.get(e.errno or 0, 'EIO')}"
            if cur == last:
                continue
            last = cur
            if need == 1:
                return "yes"
            if first is None:
                first = env.clock()
            elif env.clock() - first >= BEAT_GAP_SECONDS:
                return "yes"
        return "no"

    def restart(self, svc: Any, manager: str | None) -> None:
        if manager is None:
            return
        try:
            if manager == core_setup.LAUNCHD:
                gui = f"{core_setup.gui_domain(install.SYSTEM.uid())}/{svc.name}"
                code, _ = install.SYSTEM.run(["launchctl", "print", gui])
                if code != 0:
                    domain = core_setup.gui_domain(install.SYSTEM.uid())
                    install.SYSTEM.run(["launchctl", "bootstrap", domain, str(svc.entry)])
            install.restart_service(svc.name, manager=manager)
        except install.ServiceError as e:
            self.say(f"cannot restart the service {svc.name}: {e}")

    def spawn_process(self) -> bool:
        spawn = self.env.spawn or _spawn
        log = self.data / leave_marker.NOTIFIER_LOG_NAME
        try:
            spawn(_worker_argv(self.config), log)
        except OSError as e:
            self.say(f"cannot start the notifier: {e.strerror or e}")
            return False
        return True

    # ── 치우기와 끝 ─────────────────────────────────────────────────────────

    def finish(
        self, state: str, *, proven: bool | None, cancelled: list[int] | None = None
    ) -> Result:
        env = self.env
        clean = env.clean or leave_cleanup.clean
        stopper = _Stopper(env.stop)
        with stopper.installed():
            cleaned = clean(
                _CleanArgs(self.config),
                token_sha256=self.sha,
                inside=False,
                own_session=None,
                stop=stopper,
                log=self.say,
                platform=self.platform,
                server=self.display(),
                name=self.name or "",
                proven=proven,
            )
        keeps = [*cleaned.blocked, *cleaned.kept, *cleaned.left]
        if cleaned.state == "blocked" and cleaned.blocked:
            self.say(
                "a service file in a system place needs an administrator to remove: "
                + ", ".join(cleaned.blocked)
            )
        if cleaned.state == "other_token":
            self.say("this computer was paired again — its new worker settings were left alone")
        if cleaned.state == "in_use" and cleaned.left and set(cleaned.left) <= set(cleaned.skipped):
            self.say(
                "rcm left part of this computer's worker data that it does not remove itself "
                "(another account's, or a link) — remove it yourself"
            )
        elif cleaned.state == "in_use":
            self.say(
                "rcm left part of this computer's worker data in use by another program — "
                "run `rcm leave` again after it ends, or restart the worker to finish"
            )
        if cleaned.admin_key:
            self.say(admin_key_line(cleaned.admin_key))
        signal_exit = (stopper.code or SIGNAL_EXIT) if cleaned.state == "stopped" else None
        if signal_exit is not None:
            self.say("rcm left part of this computer's worker data — run rcm leave again to finish")
        client = self.client_line()
        if client is not None:
            keeps.append(client)
        if state == "removed":
            self.say(f"removed {self.name or 'this computer'} from {self.display()}")
        return self.result(
            state, proven=proven, cancelled=list(cancelled or []), keeps=keeps, signal=signal_exit
        )

    def client_line(self) -> str | None:
        env = self.env
        path = (env.client_toml or _default_client_toml)()
        if path is None or not Path(path).is_file():
            return None
        name = "client"
        with contextlib.suppress(OSError, ValueError):
            with open(path, "rb") as fh:
                got = tomllib.load(fh).get("name")
            if isinstance(got, str) and got:
                name = got
        self.say(
            f"this computer's client {name} stays — `rcm run` keeps working; a browser signed in "
            "through this worker's link is signed out with it"
        )
        return str(path)


@dataclass
class _CleanArgs:
    """`leave_cleanup.clean` 이 설정을 다시 읽을 인자."""

    config: Any
    data: Any = None


def _default_load(args: Any) -> Any:
    from remote_ci_monitor import cli

    return cli._worker_config(args)


def run(args: Any, env: Env | None = None) -> Result:
    """`rcm leave` 를 한 번 한다. `--json` 이면 stdout 에 JSON 한 줄을 쓴다."""
    env = env or Env()
    result = _Leaver(args, env).run()
    if getattr(args, "json", False):
        env.out(json.dumps(result.doc()))
    return result


# ── 서브의 화면이 부르는 끊기의 증명(M10 §4.6 · 결정 629) — 서버가 쓴다 ──────────────────

#: 토큰이 어느 컴퓨터도 가리키지 못한다(관리자 · 짝짓지 않은 토큰 · 모호함)
WHY_NO_COMPUTER = "no_computer"
#: 토큰 길은 답했지만 요청 주소가 그 컴퓨터의 워커가 말한 주소와 맞지 않는다(`here` 의 낱말)
WHY_ADDRESS_MISMATCH = "address_mismatch"
#: 대상이 이 컴퓨터의 워커가 아니다(`POST` 의 403 코드)
WHY_NOT_THIS_COMPUTER = "not_this_computer"


def page_proof(
    by_token: dict[str, Any] | None, by_addr: dict[str, Any] | None, name: str | None = None
) -> str | None:
    """이 요청이 「이 컴퓨터」에서 온 것인가 — 증명이 맞으면 None, 아니면 까닭 낱말.

    둘 다 맞아야 한다. 토큰 길(`computer_of`)이 컴퓨터를 말하고, 주소 길(`computer_by_addr`)이 같은
    컴퓨터를 말한다. `name` 이 있으면 그 워커가 두 길의 `workers` 에 모두 있어야 한다(끊기). 없으면
    두 컴퓨터가 겹치기만 하면 된다(읽기). 이름표(`paired_host`)만으로는 정하지 않는다."""
    if by_token is None:
        return WHY_NO_COMPUTER
    if name is None:
        return None if _overlaps(by_token, by_addr) else WHY_ADDRESS_MISMATCH
    if name not in by_token.get("workers", ()):  # mutcheck: device-leave-any-client
        return WHY_NOT_THIS_COMPUTER
    if by_addr is None or name not in by_addr.get(
        "workers", ()
    ):  # mutcheck: device-leave-label-only
        return WHY_NOT_THIS_COMPUTER
    return None


def _overlaps(a: dict[str, Any], b: dict[str, Any] | None) -> bool:
    if b is None:
        return False
    if a.get("local") and b.get("local"):
        return True
    return bool(set(a.get("workers", ())) & set(b.get("workers", ())))
