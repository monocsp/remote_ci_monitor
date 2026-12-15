"""M10 PR1 e2e 의 도우미 — 진짜 서버 · 진짜 워커 · 진짜 끊기 프로세스를 격리해서 띄운다.

자식 프로세스가 이 컴퓨터의 진짜 서비스 관리자 · 진짜 홈에 닿지 않게 두 가지를 한다.

1. PATH 앞에 가짜 `launchctl` · `systemctl` · `sudo` · `ssh` 폴더를 둔다. 부른 줄만 적는다.
2. 자식은 이 폴더의 발사기(`rcm_iso.py`)로 뜬다. 발사기는 `account_home` 을 `HOME`(tmp)으로
   돌리고(서비스 훑기가 계정의 진짜 홈을 읽지 않게), 환경 변수로 치우기의 멈춤 자리 · 지우기 늦춤을
   건다. 시험이 건 자리는 `leave_cleanup.HOOKS` 와 `SWEEP_DELAY` 이고 둘 다 시험용 이음매다.
   그 밖의 코드는 바꾸지 않는다.
"""

from __future__ import annotations

import http.client
import http.server
import os
import signal
import socket
import subprocess
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit

from test_e2e_worker import (
    POLL,
    WORKER,
    Stack,
    WorkerProc,
    kill_group,
    wait_until,
)

LAUNCHER = '''\
"""e2e 발사기 — `rcm` 과 같은 일을 하되 계정의 진짜 홈을 읽지 않고 시험이 건 멈춤 자리를 단다."""
import os
import sys
import time
from pathlib import Path

from remote_ci_monitor import cli, leave_cleanup, leave_notifier
from remote_ci_monitor import setup as rcm_setup

home = Path(os.environ["HOME"])
rcm_setup.account_home = lambda: home
delay = os.environ.get("RCM_E2E_SWEEP_DELAY")
if delay:
    leave_cleanup.SWEEP_DELAY = float(delay)
cycle = os.environ.get("RCM_E2E_NOTIFIER_CYCLE")
if cycle:
    leave_notifier.CYCLE_SECONDS = float(cycle)
stop_at = os.environ.get("RCM_E2E_STOP_AT")
reached = os.environ.get("RCM_E2E_REACHED")


def park(point):
    if reached:
        Path(reached).write_text(point)
    time.sleep(3600)


if stop_at:
    hooks = leave_cleanup.HOOKS
    if stop_at in ("marker", "taken", "before-config-aside"):
        hooks.at = lambda point: park(point) if point == stop_at else None
    elif stop_at == "rename":
        real_rename = hooks.rename

        def rename(src, dst):
            real_rename(src, dst)
            park("rename")

        hooks.rename = rename
    elif stop_at == "unlink":
        real_unlink = hooks.unlink

        def unlink(path):
            real_unlink(path)
            park("unlink")

        hooks.unlink = unlink
sys.exit(cli.main(sys.argv[1:]))
'''

FAKE_MANAGER = """#!/bin/sh
echo "$(basename "$0") $*" >> "$RCM_E2E_MANAGER_LOG"
case "$*" in
  "print "*) exit 113 ;;
esac
exit 0
"""


class Iso:
    """격리한 자식 프로세스의 환경과 발사기."""

    def __init__(self, tmp: Path, base_env: dict[str, str]):
        self.tmp = tmp
        folder = tmp / "iso"
        folder.mkdir(exist_ok=True)
        self.bin = folder / "bin"
        self.bin.mkdir(exist_ok=True)
        self.manager_log = folder / "manager.log"
        self.manager_log.touch()
        for name in ("launchctl", "systemctl", "sudo", "ssh"):
            path = self.bin / name
            path.write_text(FAKE_MANAGER)
            path.chmod(0o755)
        self.launcher = folder / "rcm_iso.py"
        self.launcher.write_text(LAUNCHER)
        self.base = dict(base_env)

    def env(self, **extra: str) -> dict[str, str]:
        env = dict(self.base)
        env["PATH"] = f"{self.bin}{os.pathsep}{env.get('PATH', os.environ.get('PATH', ''))}"
        env["RCM_E2E_MANAGER_LOG"] = str(self.manager_log)
        env.update(extra)
        return env

    def argv(self, *args: str) -> list[str]:
        return [sys.executable, str(self.launcher), *args]

    def leave(
        self, config: Path, *, timeout: float = 120, **extra: str
    ) -> subprocess.CompletedProcess:
        return subprocess.run(
            self.argv("leave", "--yes", "--json", "--config", str(config)),
            env=self.env(**extra),
            capture_output=True,
            text=True,
            timeout=timeout,
        )

    def manager_calls(self) -> list[str]:
        return self.manager_log.read_text().splitlines()


def write_worker_toml(
    path: Path, *, server_url: str, token: str, data_dir: Path, lanes: int = 1, name: str = WORKER
) -> Path:
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'server = "{server_url}"\ntoken = "{token}"\npool = "linux"\nlanes = {lanes}\n'
        f'name = "{name}"\ndata_dir = "{data_dir}"\n'
    )
    path.chmod(0o600)
    return path


def spawn_worker(
    stack: Stack,
    iso: Iso,
    config: Path,
    *,
    lanes: int = 1,
    token: str | None = None,
    server_url: str | None = None,
    register: bool = True,
    **extra: str,
) -> WorkerProc:
    """발사기로 뜨는 `rcm worker` — 설정 파일의 서버 · 풀 · 레인 · 데이터를 읽는다."""
    n = len(stack.workers) + 1
    w = WorkerProc(
        stack.server,
        token or stack.worker_token,
        stack.worker_data,
        stack.tmp / f"worker-{n}.log",
        config=config,
    )
    argv = list(w.argv)
    argv[argv.index("--lanes") + 1] = str(lanes)
    if server_url is not None:
        argv[argv.index("--server") + 1] = server_url
    w.argv = iso.argv(*argv[3:])  # [python, -m, remote_ci_monitor.cli] 세 칸을 발사기로 바꾼다
    w.env = iso.env(**{**w.env, **extra})
    stack.workers.append(w)
    if register:
        w.start(stack.client_token)
    else:
        w._out = w.log.open("ab")
        w.proc = subprocess.Popen(  # noqa: S603 — 이 시험이 띄우는 워커
            w.argv, env=w.env, stdout=w._out, stderr=subprocess.STDOUT, start_new_session=True
        )
    return w


def shown_ids(stderr: str) -> set[int]:
    """`rcm leave` 가 stderr 에 보인 작업 번호들(도는 것 · 지정 대기)."""
    ids: set[int] = set()
    for line in stderr.splitlines():
        line = line.strip()
        if line.startswith(("running #", "waiting for this computer #")):
            ids.add(int(line.split("#", 1)[1].split()[0]))
    return ids


def sigterm_and_wait(w: WorkerProc, timeout: float) -> int:
    w.signal(signal.SIGTERM)
    return w.wait_exit(timeout)


class Counter:
    """연결만 세는 가짜 서버 — 받은 연결 수가 곧 HTTP 시도 수다(응답은 하지 않는다)."""

    def __init__(self) -> None:
        self.sock = socket.socket()
        self.sock.bind(("127.0.0.1", 0))
        self.sock.listen(16)
        self.count = 0
        self._halt = threading.Event()
        self._thread = threading.Thread(target=self._run, name="counter", daemon=True)
        self._thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.sock.getsockname()[1]}"

    def _run(self) -> None:
        self.sock.settimeout(0.1)
        while not self._halt.is_set():
            try:
                conn, _ = self.sock.accept()
            except TimeoutError:
                continue
            except OSError:
                return
            self.count += 1
            conn.close()

    def close(self) -> None:
        self._halt.set()
        self._thread.join(timeout=2)
        self.sock.close()


class Relay:
    """진짜 서버 앞의 기록하는 중계 — 요청마다 (메서드, 길, 토큰을 실었나)를 적는다.
    위쪽 서버가 꺼져 있으면 502 로 답한다. 시험은 이 기록으로 어떤 요청이 언제 왔는지 센다."""

    def __init__(self, upstream: str):
        parts = urlsplit(upstream)
        self.host, self.port = parts.hostname or "127.0.0.1", parts.port or 80
        self.log: list[tuple[str, str, bool]] = []
        relay = self

        class Handler(http.server.BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *_a: object) -> None:
                return None

            def handle_any(self) -> None:
                length = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(length) if length else None
                path = self.path.split("?", 1)[0]
                relay.log.append((self.command, path, "Authorization" in self.headers))
                try:
                    conn = http.client.HTTPConnection(relay.host, relay.port, timeout=30)
                    headers = {k: v for k, v in self.headers.items() if k.lower() != "host"}
                    conn.request(self.command, self.path, body=body, headers=headers)
                    resp = conn.getresponse()
                    data = resp.read()
                    self.send_response(resp.status)
                    for k, v in resp.getheaders():
                        if k.lower() not in ("transfer-encoding", "connection", "content-length"):
                            self.send_header(k, v)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)
                    conn.close()
                except OSError:
                    data = b'{"error": "upstream down"}'
                    self.send_response(502)
                    self.send_header("Content-Length", str(len(data)))
                    self.end_headers()
                    self.wfile.write(data)

            do_GET = do_POST = do_PUT = do_DELETE = do_HEAD = handle_any  # noqa: N815

        self.httpd = http.server.ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.thread = threading.Thread(target=self.httpd.serve_forever, name="relay", daemon=True)
        self.thread.start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.httpd.server_address[1]}"

    def since(self, mark: int) -> list[tuple[str, str]]:
        """`mark` 번째 뒤의 기록에서 토큰을 실은 요청의 (메서드, 길)."""
        return [(m, p) for m, p, authed in self.log[mark:] if authed]

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()
        self.thread.join(timeout=5)


def wait_gone(path: Path, timeout: float, what: str) -> None:
    wait_until(lambda: not os.path.lexists(path), timeout, what)


def reap(pid_dir: Path) -> None:
    """남은 잡 프로세스를 정리한다(시험이 끝난 뒤)."""
    for pidfile in pid_dir.glob("*.pid"):
        text = pidfile.read_text().strip()
        if text.isdigit():
            kill_group(int(text))


__all__ = [
    "POLL",
    "Counter",
    "Iso",
    "Relay",
    "reap",
    "shown_ids",
    "sigterm_and_wait",
    "spawn_worker",
    "wait_gone",
    "write_worker_toml",
]
