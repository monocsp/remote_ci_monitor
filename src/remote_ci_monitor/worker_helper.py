"""워커 도우미(M13 PR3, `docs/m13-workplan.md` §4.6 · 결정 681 · 690).

짝지은 Rust 워커(`rcmw`)가 도는 동안 앞단은 같은 pid 로 `rcmw` 로 바뀌어 남아 있지 않다. 그런데
관리 일 가운데 Python 이 이미 가진 것(망에서 서버 다시 찾기, 뒤의 PR 의 SSH · 치우기 등)을
Rust 로 다시 짓지 않는다 — `rcmw` 가 이 모듈을 **자식 프로세스**로 띄워 한 가지 일을 시킨다.

- 띄우는 법: `[sys.executable, "-P", "-c", HELPER, <패키지가 든 폴더>] + [<종류>, "--", *꼬리]`.
  꼬리는 원래 `rcm worker` 의 인자다. 토큰과 비밀은 인자에 없다 — 설정을 같은 파서로 다시 읽는다.
- 말: stdin 의 첫 줄(JSON)이 시작 메시지이고 stdout 에 한 줄짜리 JSON 으로 답한다. 한 줄은 64 KiB
  까지다. 이 PR 의 종류는 `discover` 하나다(다른 종류는 뒤의 PR 이 더한다).
- 도우미는 등록하지 않는다. 모든 종류가 일하기 앞서 설정을 다시 읽어 토큰의 sha256 을 시작 메시지의
  `token_sha256` 과 견준다 — 다르면 요청도 쓰기도 없이 `ok: false` 로 끝난다(그사이 다시 짝지은
  컴퓨터에서 옛 워커의 도우미가 새 신원으로 일하지 않게).
- 부모가 죽으면 스스로 끝난다: stdin 이 닫히거나 부모 pid 가 시작할 때와 달라지면 10초 안에.
"""

from __future__ import annotations

import hashlib
import json
import os
import select
import socket
import sys
import threading
import time
from collections.abc import Callable, Iterable, Sequence
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

import remote_ci_monitor
from remote_ci_monitor import paths, winapi, winfiles

try:
    import fcntl
except ImportError:  # Windows — 잠금은 `winfiles` 가 한다(docs/m17-workplan.md §4.2)
    fcntl = None  # type: ignore[assignment]

#: 도우미를 띄우는 `-c` 코드 — 네 줄. 앞단이 돈 패키지가 든 폴더를 `sys.path` 앞에 넣고 `main()` 을
#: 부른다. `RESTART` 는 쓰지 않는다: 그 코드는 설치본을 부르고 따라가기를 다시 하는데 도우미는 도는
#: 워커와 같은 판이어야 한다
HELPER = (
    "import sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "from remote_ci_monitor import worker_helper\n"
    "raise SystemExit(worker_helper.main())\n"
)
#: 시작 메시지 한 줄 · 답 한 줄의 상한(바이트)
LINE_MAX = 64 * 1024
#: 부모를 살피는 간격(초) — 10초 안에 끝나려면 이보다 훨씬 작아야 한다
PARENT_POLL_SECONDS = 1.0
#: 이 PR 이 아는 종류
KINDS = ("discover", "cleanup", "ssh", "handover", "retired")
#: `retired` 의 잠금 파일(워커 `data_dir`, 0600, 비어 있음)과 기다리는 한도(초)
RETIRED_LOCK = "helper-retired.lock"
LOCK_WAIT_SECONDS = 30.0
#: 시작 메시지가 하트비트 간격을 싣지 않았을 때의 간격(초) — 서버의 기본값이다
DEFAULT_HEARTBEAT_SECONDS = 5

Emit = Callable[[dict[str, Any]], None]


def package_folder() -> str:
    """이 모듈이 든 패키지가 놓인 폴더 — 앞단이 돈 코드의 폴더다(따라간 앞단이면 캐시 폴더)."""
    return str(Path(remote_ci_monitor.__file__).resolve().parent.parent)


def helper_argv(folder: str | None = None) -> list[str]:
    """`rcmw` 가 `+ [종류, "--", *꼬리]` 를 붙여 띄울 명령. 토큰도 비밀도 없다."""
    return [sys.executable, "-P", "-c", HELPER, folder if folder is not None else package_folder()]


def sha256_text(text: str) -> str:
    return hashlib.sha256(text.encode("utf-8")).hexdigest()


# ── 일 ────────────────────────────────────────────────────────────────────────────────────────────


def _done(emit: Emit, ok: bool, line: str) -> int:
    emit({"v": 1, "type": "done", "ok": ok, "line": line})
    return 0


def _load_config(tail: Sequence[str]) -> Any:
    """원래 `rcm worker` 의 인자 꼬리로 설정을 다시 읽는다(앞단과 같은 파서 · 같은 규칙)."""
    from remote_ci_monitor import cli

    args = cli.build_parser().parse_args(list(tail))
    return cli._worker_config(args)


def _comparable_token(cfg: Any) -> str:
    """`worker.toml` 에 적힌 토큰. 파일에 없으면(또는 파일이 없으면) 설정이 푼 토큰(env)이다."""
    from remote_ci_monitor.config import ConfigError, load_worker_config

    path = getattr(cfg, "path", None)
    if path is not None:
        try:
            filed = load_worker_config(path, overrides={}, environ={}).token
        except (ConfigError, OSError):
            filed = ""
        if filed:
            return str(filed)
    return str(cfg.token or "")


def run_helper(
    kind: str,
    start: dict[str, Any],
    tail: Sequence[str],
    emit: Emit,
    *,
    ssh_env: Any = None,
    ssh_post: Callable[[dict[str, Any]], Any] | None = None,
    beats: Iterable[dict[str, Any]] | None = None,
    stop: threading.Event | None = None,
    parent_eof: bool = False,
    handover_client: Any = None,
    handover_deps: Any = None,
    handover_config_dir: Path | None = None,
    handover_server_data: Path | None = None,
    lock_clock: Callable[[], float] = time.monotonic,
    lock_wait: Callable[[float], Any] = time.sleep,
) -> int:
    """한 종류의 일을 하고 `emit` 으로 답한다. 종료 코드를 돌려준다 — 실패는 코드가 아니라 `done` 의
    `ok: false` 로 말한다(부르는 `rcmw` 는 코드를 보지 않는다). `ssh_env` · `ssh_post` 는 시험이
    sshd · 서버 자리를 갈아 끼우는 곳이다."""
    if kind not in KINDS:
        return _done(emit, False, f"unknown helper kind {kind!r}")
    try:
        cfg = _load_config(tail)
    except (SystemExit, Exception) as e:  # noqa: BLE001 — 설정을 못 읽으면 일하지 않는다
        return _done(emit, False, f"cannot read the worker config: {type(e).__name__}")
    wanted = start.get("token_sha256")
    # discover · ssh 는 돌고 있는 워커의 신원과 견준다 — `rcmw` 가 보낸 해시는 설정이 푼 토큰
    # (config.py 의 풀이: env 가 먼저)의 것이다(M13 PR4, LOW 10). `cleanup` 은 지우는 쪽이라
    # `worker.toml` 에 적힌 토큰과 견준다(파일에 없을 때만 env, M10 §13 7)
    token = _comparable_token(cfg) if kind == "cleanup" else str(cfg.token or "")
    # mutcheck: m13-helper-other-token
    same = sha256_text(token) == wanted
    if not isinstance(wanted, str) or not same:
        return _done(emit, False, "the worker token changed since this helper was started")
    if kind == "discover":
        return _discover(emit)
    if kind == "cleanup":
        return _cleanup(emit, cfg, tail, start)
    if kind == "ssh":
        return _ssh(emit, cfg, start, env=ssh_env, post=ssh_post)
    if kind == "retired":
        return _retired(emit, cfg, start, clock=lock_clock, wait=lock_wait)
    if kind == "handover":
        return _handover(
            emit,
            cfg,
            start,
            beats if beats is not None else (),
            stop if stop is not None else threading.Event(),
            parent_eof=parent_eof,
            client=handover_client,
            deps=handover_deps,
            config_dir=handover_config_dir,
            server_data=handover_server_data,
        )
    return _done(emit, False, f"unknown helper kind {kind!r}")  # pragma: no cover


def _ssh(
    emit: Emit,
    cfg: Any,
    start: dict[str, Any],
    *,
    env: Any = None,
    post: Callable[[dict[str, Any]], Any] | None = None,
) -> int:
    """SSH 준비(M10 PR2)를 한 번 한다 — 제안할 때면 제안하고 아니면 기한을 늘린다(`periodic`).
    무엇을 보낼지 · 다시 보낼 때인지는 모두 `ssh_offer` 가 `ssh/state.json` 을 보고 정한다.
    도우미는 등록하지 않는다 — 토큰 요청은 시작 메시지의 세션 id 로 하고 자기 hello 를 먼저
    한다(F24). `last_ok` 는 메인이 2xx 로 받아 준 마지막 heartbeat 의 시각이다
    (기한을 늘려도 되는 근거)."""
    from remote_ci_monitor import ssh_offer

    if not (cfg.pair_secret and cfg.pair_id):
        return _done(emit, False, "ssh: this worker is not paired")
    if post is None:
        from remote_ci_monitor.client import WorkerClient

        client = WorkerClient(
            str(start.get("server") or cfg.server),
            cfg.token,
            pair_secret=cfg.pair_secret,
            pool=cfg.pool,
        )
        sid = start.get("session_id")
        if isinstance(sid, str) and sid:
            client.session_id = sid  # 부모의 세션이다 — 서버가 같은 워커로 읽는다
        post = lambda body: client._post("/worker/ssh", body)  # noqa: E731
    last_ok = start.get("last_ok")
    heard = (
        datetime.fromtimestamp(last_ok, UTC)
        if isinstance(last_ok, int) and not isinstance(last_ok, bool) and last_ok > 0
        else None
    )
    beat = start.get("heartbeat_seconds")
    seconds = beat if isinstance(beat, int) and not isinstance(beat, bool) and beat > 0 else None
    offer = ssh_offer.SshOffer(
        data_path=cfg.data_path,
        # 서명의 이름은 부모가 등록한 이름이다(메인이 매긴 것일 수 있다) — 없으면 설정 · 호스트 이름
        name=str(start.get("name") or "") or cfg.name or socket.gethostname().split(".")[0],
        pair_secret=cfg.pair_secret,
        ssh_port=cfg.ssh_port,
        ssh_authorized_keys=cfg.ssh_authorized_keys,
        post=post,
        contact=lambda: heard,
        heartbeat_seconds=float(seconds or DEFAULT_HEARTBEAT_SECONDS),
        log=lambda line: print(line, file=sys.stderr),
        env=env,
        server=str(start.get("server") or cfg.server),
    )
    try:
        offer.periodic()
    except Exception as e:  # noqa: BLE001 — SSH 준비가 워커를 멈추지 않는다
        return _done(emit, False, f"ssh: {type(e).__name__} — will try again later")
    return _done(emit, True, "ssh: done")


def _cleanup(emit: Emit, cfg: Any, tail: Sequence[str], start: dict[str, Any]) -> int:
    """검증된 401 · `left` 표식 뒤의 치우기 — M10 의 안에서 부르는 갈래(`clean(inside=True)`).
    부모의 세션 폴더는 「자기 세션」으로 뺀다. 표식이 없거나 다른 토큰의 것이면 먼저 `left` 를
    쓴다(`rcmw` 가 쓰지 못했거나 `worker.toml` 을 읽어야 아는 경우, RP231)."""
    from remote_ci_monitor import leave_cleanup, leave_marker
    from remote_ci_monitor.leave import _CleanArgs

    data = Path(cfg.data_path)
    sha = leave_marker.token_sha256(_comparable_token(cfg))
    reason = start.get("reason")
    proven = True if reason == "token_rejected" else None
    marker = leave_marker.read_marker(data)
    if marker is None or marker["token_sha256"] != sha:
        at = datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
        leave_marker.write_marker(
            data,
            server=str(start.get("server") or cfg.server),
            name=str(getattr(cfg, "name", "") or ""),
            token_sha256=sha,
            at=at,
            state="left",
            proven=proven,
        )
        marker = leave_marker.read_marker(data)
    config = getattr(cfg, "path", None)
    session = start.get("session_id")
    try:
        result = leave_cleanup.clean(
            _CleanArgs(config, None),
            token_sha256=sha,
            inside=True,
            own_session=session if isinstance(session, str) else None,
            stop=lambda: False,
            log=lambda line: print(line, file=sys.stderr),
            platform=sys.platform,
            server=str((marker or {}).get("server") or cfg.server),
            name=str((marker or {}).get("name") or getattr(cfg, "name", "") or ""),
            proven=proven,
            marker_optional=True,
        )
    except Exception as e:  # noqa: BLE001 — 남은 것은 다음 기동이 이어 치운다(§4.8)
        return _done(emit, False, f"the cleanup stopped: {type(e).__name__}")
    return _done(emit, result.state == "done", f"cleanup {result.state}")


def _flock(
    path: Path, *, clock: Callable[[], float], wait: Callable[[float], Any], seconds: float
) -> int | None:
    """`path` 에 배타 잠금을 건다. 쥔 쪽이 있으면 `seconds` 까지 기다리고 안 되면 None."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if winapi.IS_WINDOWS:
        began = clock()
        while True:
            held = winfiles.try_lock(path)
            if held is not None:
                return held
            if clock() - began >= seconds:
                return None
            wait(1.0)
    fd = os.open(path, os.O_RDWR | os.O_CREAT | getattr(os, "O_CLOEXEC", 0), 0o600)
    began = clock()
    while True:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return fd
        except OSError:
            if clock() - began >= seconds:
                os.close(fd)
                return None
            wait(1.0)


def _release(fd: int) -> None:
    """`_flock` 의 잠금을 놓고 닫는다."""
    if winapi.IS_WINDOWS:
        winfiles.unlock(fd)
    else:
        os.close(fd)


def _retired(
    emit: Emit, cfg: Any, start: dict[str, Any], *, clock: Callable[[], float], wait: Any
) -> int:
    """옛 메인 컴퓨터의 워커가 새 메인에 짝지은 등록을 마쳤다 — 옛 서버의 비밀과 옮긴 파일을 지운다
    (M9 PR4 의 `clean_retired_server`). 등록 성공이 증명이라 그 앞에서는 부르지 않는다."""
    from remote_ci_monitor import become
    from remote_ci_monitor.client import same_server
    from remote_ci_monitor.handover import RETIRED_SERVER_FILE, read_json_file

    data = Path(cfg.data_path)
    fd = _flock(data / RETIRED_LOCK, clock=clock, wait=wait, seconds=LOCK_WAIT_SECONDS)
    if fd is None:
        return _done(emit, False, "retired: another cleanup holds the lock")
    try:
        path = data / RETIRED_SERVER_FILE
        doc = read_json_file(path)
        if doc is None or doc.get("done") is True:
            return _done(emit, True, "retired: nothing to clean")
        # mutcheck: m13-retired-cleans-before-the-new-coordinator
        if not same_server(str(doc.get("to_url") or ""), str(start.get("server") or cfg.server)):
            return _done(emit, True, "retired: not registered at the new coordinator")
        try:
            cleaned = become.clean_retired_server(path, lambda line: print(line, file=sys.stderr))
        except Exception as e:  # noqa: BLE001 — 잠시 뒤 다시 한다
            return _done(emit, False, f"retired: {type(e).__name__} — will try again")
        if not cleaned:  # mutcheck: m13-retired-failure-reads-ok
            return _done(emit, False, "retired: the cleanup did not finish — will try again")
        return _done(emit, True, "retired: cleaned")
    finally:
        _release(fd)


def _handover(
    emit: Emit,
    cfg: Any,
    start: dict[str, Any],
    beats: Iterable[dict[str, Any]],
    stop: threading.Event,
    *,
    parent_eof: bool,
    client: Any = None,
    deps: Any = None,
    config_dir: Path | None = None,
    server_data: Path | None = None,
) -> int:
    """짝지은 서브가 메인이 될 때의 러너(M9 PR4 의 `HandoverRunner`)를 도우미로 돈다(M13 §4.10).

    `rcmw` 는 heartbeat 답을 `heartbeat` 줄(`handover` · `running`)로 stdin 에 넘기고
    이쪽은 진행(`progress`) · 새 claim 멈춤(`finish_jobs`) · 끝(`end`)을 stdout 으로 말한다. 끝은
    `stay`(멈춘 것 없음) · `restart`(되돌림 — 잡이 0 이면 다시 실행) · `placed`(B 가 live)다."""
    from remote_ci_monitor import become
    from remote_ci_monitor.config import user_config_dir

    if not cfg.pair_secret:
        return _done(emit, False, "handover: this worker is not paired")
    if client is None:
        from remote_ci_monitor.client import WorkerClient

        client = WorkerClient(
            str(start.get("server") or cfg.server),
            cfg.token,
            pair_secret=cfg.pair_secret,
            pool=cfg.pool,
        )
        sid = start.get("session_id")
        if isinstance(sid, str) and sid:
            client.session_id = sid  # 부모의 세션이다 — 도우미는 등록하지 않는다
    restarts: list[int] = []
    running = [int(start["running"]) if isinstance(start.get("running"), int) else 0]
    host = become.RunnerHost(
        begin_finishing=lambda reason: emit({"v": 1, "type": "finish_jobs"}),
        running_jobs=lambda: running[0],
        progress=lambda doc: emit({"v": 1, "type": "progress", "handover": doc}),
        restart=lambda: restarts.append(1),
        stopped=stop.is_set,
    )
    own_deps = deps is None
    deps = host.bind(become.RunnerDeps() if own_deps else deps)
    deps.log = lambda line: print(line, file=sys.stderr)
    if own_deps:  # 시험이 준 이음매는 그대로 둔다(시계 · 기다림)
        deps.wait = lambda seconds: stop.wait(seconds)
    section = start.get("handover")
    runner = become.HandoverRunner(
        client,
        pair_secret=cfg.pair_secret,
        worker_data=Path(cfg.data_path),
        config_dir=config_dir
        or (
            Path(cfg.path).parent if getattr(cfg, "path", None) else user_config_dir("worker.toml")
        ),
        server_data_dir=server_data or paths.server_data_dir(),
        lanes=int(cfg.lanes),
        handover=section if isinstance(section, dict) else None,
        deps=deps,
    )

    def apply(doc: Any) -> None:
        if not isinstance(doc, dict):
            return
        if doc.get("type") == "touch":  # A 가 HTTP 로 답했다(503 도) — 닿는다는 뜻이다(M9 §4.5 10)
            runner.touch()  # mutcheck: m13-helper-ignores-touch
            return
        if doc.get("type") != "heartbeat":
            return
        n = doc.get("running")
        if isinstance(n, int) and not isinstance(n, bool):
            running[0] = n
        got = doc.get("handover")
        runner.heard(got if isinstance(got, dict) else None)

    def listen() -> None:
        for doc in beats:
            try:
                apply(doc)
            except Exception as e:  # noqa: BLE001 — mutcheck: m13-reader-dies-on-a-bad-line
                print(
                    f"handover: a heartbeat line failed ({type(e).__name__}: {e})", file=sys.stderr
                )
        if parent_eof:
            stop.set()  # stdin 이 닫혔다 — 부모가 죽었다

    threading.Thread(target=listen, name="rcm-helper-beats", daemon=True).start()
    result = runner.run()
    if result == "stopped":
        return _done(emit, False, "handover: stopped")
    if result == "locked":
        return _done(emit, False, "handover: another runner holds the lock")
    if result == "committed":
        emit({"v": 1, "type": "end", "how": "placed"})
        runner.keep_fresh()
        return _done(emit, True, "handover: placed")
    how = "restart" if restarts and result == "rolled_back" else "stay"
    emit({"v": 1, "type": "end", "how": how})
    return _done(emit, True, f"handover: {result}")


def _discover(emit: Emit) -> int:
    """망에서 서버 후보를 찾아 준다 — 주소만. hello 와 판정은 `rcmw` 가 한다."""
    from remote_ci_monitor import cli

    try:
        urls = [str(u) for u in cli._paired_candidates()]
    except Exception:  # noqa: BLE001 — 찾기 실패는 「0개」다
        urls = []
    emit({"v": 1, "type": "found", "urls": urls})
    return 0


# ── 부모 보기(F21) ────────────────────────────────────────────────────────────────────────────────


class ParentWatch:
    """부모가 죽었나 — stdin 이 닫혔거나 부모 pid 가 시작할 때와 달라졌다. 시험이 세 자리를 쥔다."""

    def __init__(
        self,
        *,
        start_ppid: int,
        getppid: Callable[[], int],
        stdin_closed: Callable[[], bool],
        on_dead: Callable[[int], Any],
    ) -> None:
        self.start_ppid = start_ppid
        self.getppid = getppid
        self.stdin_closed = stdin_closed
        self.on_dead = on_dead

    def poll(self) -> bool:
        """한 번 본다. 죽었으면 `on_dead(1)` 을 부르고 참을 돌려준다."""
        # mutcheck: m13-helper-ignores-its-parent
        gone = self.getppid() != self.start_ppid or self.stdin_closed()
        if gone:
            self.on_dead(1)
            return True
        return False


def _stdin_closed(fd: int) -> bool:
    """stdin 이 닫혔나(EOF). 읽을 것이 있으면 버린다 — 첫 줄 뒤에는 stdin 을 쓰지 않는다."""
    try:
        ready, _, _ = select.select([fd], [], [], 0)
        if not ready:
            return False
        return os.read(fd, 65536) == b""
    except (OSError, ValueError):
        return True


def start_parent_watch(
    *, poll_seconds: float = PARENT_POLL_SECONDS, poll_stdin: bool = True
) -> threading.Thread:
    """부모를 살피는 스레드를 띄운다. 죽었으면 `os._exit(1)` — 일이 어디서 막혀 있어도 끝난다.
    `poll_stdin` 이 거짓이면 stdin 은 보지 않는다(`handover` 는 줄을 읽는 쪽이 EOF 를 본다)."""
    watch = ParentWatch(
        start_ppid=os.getppid(),
        getppid=os.getppid,
        stdin_closed=(lambda: _stdin_closed(0)) if poll_stdin else (lambda: False),
        on_dead=os._exit,
    )

    def loop() -> None:
        while not watch.poll():
            threading.Event().wait(poll_seconds)

    t = threading.Thread(target=loop, name="rcm-helper-parent", daemon=True)
    t.start()
    return t


# ── 입구 ──────────────────────────────────────────────────────────────────────────────────────────


def _read_start(stdin: TextIO) -> dict[str, Any] | None:
    """stdin 의 첫 줄(상한 `LINE_MAX`). JSON 객체에 `v: 1` 이어야 한다."""
    line = stdin.readline(LINE_MAX + 1)
    if not line or len(line) > LINE_MAX:
        return None
    try:
        doc = json.loads(line)
    except ValueError:
        return None
    if not isinstance(doc, dict) or doc.get("v") != 1 or isinstance(doc.get("v"), bool):
        return None
    return doc


def main(
    argv: Sequence[str] | None = None,
    *,
    stdin: TextIO | None = None,
    stdout: TextIO | None = None,
    watch: bool = True,
) -> int:
    """`[종류, "--", *꼬리]` 를 받아 한 가지 일을 한다. 기본 argv 는 `sys.argv[2:]` 다."""
    args = list(sys.argv[2:] if argv is None else argv)
    inp = stdin if stdin is not None else sys.stdin
    out = stdout if stdout is not None else sys.stdout
    if stdout is None:
        sys.stdout = sys.stderr  # 라이브러리의 print 가 답 줄에 섞이지 않게

    write_lock = threading.Lock()

    def emit(doc: dict[str, Any]) -> None:
        with write_lock:
            out.write(json.dumps(doc, separators=(",", ":")) + "\n")
            out.flush()

    kind = args[0] if args else ""
    tail = args[2:] if len(args) >= 2 and args[1] == "--" else []
    # 시작 줄을 먼저 읽는다 — 부모 보기는 stdin 에 읽을 것이 있으면 버리므로 그 스레드가 먼저 돌면
    # 시작 메시지를 삼킨다(M13 PR4). 부모가 죽었으면 stdin 이 닫혀 이 읽기가 돌아온다
    start = _read_start(inp)
    if watch:
        start_parent_watch(**({"poll_stdin": False} if kind == "handover" else {}))
    if start is None:
        return _done(emit, False, "the start message is missing or not a JSON object")
    if kind == "handover":
        return run_helper(
            kind, start, tail, emit, beats=_beats(inp), stop=threading.Event(), parent_eof=watch
        )
    return run_helper(kind, start, tail, emit)


def _beats(stdin: TextIO) -> Iterable[dict[str, Any]]:
    """시작 줄 뒤의 stdin 줄들 — 워커가 heartbeat 마다 한 줄을 쓴다. 상한을 넘거나 JSON 이 아닌 줄은
    버린다. 스트림이 끝나면(부모가 죽으면) 끝난다."""
    while True:
        line = stdin.readline(LINE_MAX + 1)
        if not line:
            return
        if len(line) > LINE_MAX:
            continue
        try:
            doc = json.loads(line)
        except ValueError:
            continue
        if isinstance(doc, dict) and doc.get("v") == 1:
            yield doc
