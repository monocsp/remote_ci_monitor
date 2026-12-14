"""설정 다시 읽기가 겹쳐도 먼저 읽은 옛 설정이 나중에 쓰이지 않는다.

신호가 겹치면 안쪽 reload 가 `_config_settling` 을 먼저 풀고, 바깥쪽이 파일을 읽은 뒤 꽂는 옛 설정이
나중에 쓰였다. 잠금은 설정 파일을 읽기 **앞**에서 쥐어야 한다 — 읽은 것과 꽂는 것 사이에 다른
reload 가 끼지 못한다. 시계는 쓰지 않는다: 첫 reload 를 파일을 읽는 자리에서 붙잡고, 둘째가 읽기
자리나 잠금에 닿으면 알려 받아 그 순간의 상태를 본다.
"""

from __future__ import annotations

import errno
import os
import signal
import socket
import tempfile
import threading
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import config, server, store

ONE = '[[presets]]\nname = "a"\nargv = ["true"]\n'


class WatchedLock:
    """`RLock` 대역 — 다른 스레드가 쥐려고 닿으면 `arrived` 를 켠다."""

    def __init__(self, arrived: threading.Event, first: list[int]):
        self._lock = threading.RLock()
        self._arrived = arrived
        self._first = first

    def __enter__(self):
        if threading.get_ident() not in self._first:
            self._arrived.set()
        self._lock.acquire()
        return self

    def __exit__(self, *exc):
        self._lock.release()


@pytest.fixture
def live():
    with tempfile.TemporaryDirectory() as d:
        tmp = Path(d)
        path = tmp / "rcm.toml"
        path.write_text(f'[server]\ndata_dir = "{tmp}"\n' + ONE, encoding="utf-8")
        cfg = config.load_server_config(path)
        app = server.App(cfg, store.Store(cfg.data_dir / "db.sqlite3"))
        yield app
        for t in threading.enumerate():
            if t.name == "rcm-measure":
                t.join(timeout=30)


def test_reload_overlap_a_second_reload_waits_for_the_first_before_it_reads_the_file(
    live, monkeypatch
):
    app = live
    arrived = threading.Event()  # 둘째가 읽기 자리나 잠금에 닿았다
    in_first_read = threading.Event()
    release = threading.Event()
    first: list[int] = []
    reads: list[int] = []
    real_load = config.load_server_config

    def load(path):
        reads.append(threading.get_ident())
        if len(reads) == 1:
            in_first_read.set()
            assert release.wait(30)  # 첫 reload 를 파일을 읽는 자리에서 붙잡는다
        else:
            arrived.set()
        return real_load(path)

    monkeypatch.setattr(server, "load_server_config", load)
    app._reload_lock = WatchedLock(arrived, first)  # type: ignore[assignment]
    results: list[object] = []

    def run(mark_first: bool) -> None:
        if mark_first:
            first.append(threading.get_ident())
        results.append(app.reload_config())

    t1 = threading.Thread(target=run, args=(True,))
    t1.start()
    assert in_first_read.wait(10)
    t2 = threading.Thread(target=run, args=(False,))
    t2.start()
    assert arrived.wait(10)
    entered_while_first_reads = len(reads)  # 첫 reload 가 아직 읽는 중일 때 읽은 reload 수
    release.set()
    t1.join(30)
    t2.join(30)
    assert entered_while_first_reads == 1, (
        "a second reload read the config file while the first was still reading it"
    )
    assert len(results) == 2


# ── 진짜 `serve()` 에 SIGHUP 을 보낸다 ───────────────────────────────────────────


class Served:
    """`serve()` 한 번의 결과 — 반환 코드, 밖으로 새어 나온 예외, 찍힌 줄."""

    def __init__(self) -> None:
        self.rc: int | None = None
        self.exc: BaseException | None = None
        self.logs: list[str] = []


def run_serve(tmp_path, monkeypatch, drive) -> Served:
    """진짜 `serve()` 를 주 스레드에서 돌리고(신호 처리기는 주 스레드에만 걸린다) 도우미 스레드가
    `drive(app)` 로 신호를 보낸다. 끝은 신호가 아니라 `httpd.shutdown()` 이다 — 시험이 끝난 뒤에
    도우미가 xdist 일꾼에게 신호를 보내는 일이 없다."""
    out = Served()
    path = tmp_path / "rcm.toml"
    cur: dict[str, Any] = {}  # 지금 시도의 상태 — 고친 대역이 이것을 본다
    real_start, real_forever = server.App.start, server.RcmHTTPServer.serve_forever

    def start(self, *a, **k):
        cur["app"] = self
        return real_start(self, *a, **k)

    def forever(self, *a, **k):
        cur["httpd"] = self
        cur["ready"].set()  # 신호 처리기는 이 직전에 다 걸렸다
        return real_forever(self, *a, **k)

    monkeypatch.setattr(server.App, "start", start)
    monkeypatch.setattr(server.RcmHTTPServer, "serve_forever", forever)
    monkeypatch.setattr(server, "log_line", out.logs.append)
    old = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}

    def driver(ready: threading.Event, done: threading.Event) -> None:
        try:
            ready.wait(60)
            if not done.is_set():  # 기동이 실패했으면 보낼 곳이 없다
                drive(cur["app"])
        finally:
            if "httpd" in cur:
                cur["httpd"].shutdown()  # 이미 끝났으면 바로 돌아온다

    try:
        for attempt in (1, 2):
            # 고른 포트를 서버가 잡기 전에 남이 잡을 수 있다 — 한 번은 다른 포트로 다시 시도한다.
            # 포트는 DB 를 열기 전에 잡으므로 다시 해도 남는 것이 없다
            with socket.socket() as probe:
                probe.bind(("127.0.0.1", 0))
                port = probe.getsockname()[1]
            # 설정 파일이 곧 실행 중인 설정이어야 reload 가 `[server]` 가 달라졌다고 거절하지 않는다
            head = (
                f'[server]\nbind = "127.0.0.1"\nport = {port}\nadvertise = false\n'
                f'data_dir = "{tmp_path}"\n'
            )
            path.write_text(head + ONE, encoding="utf-8")
            cfg = config.load_server_config(path)
            cur.clear()
            ready, done = threading.Event(), threading.Event()
            cur["ready"] = ready
            out.rc, out.exc = None, None
            t = threading.Thread(target=driver, args=(ready, done), daemon=True)
            t.start()
            try:
                out.rc = server.serve(cfg)
            except BaseException as e:  # noqa: BLE001 — 시험이 새어 나온 것을 본다
                out.exc = e
            finally:
                done.set()
                ready.set()  # 기동이 실패했으면 도우미를 깨운다
                t.join(30)
            taken = isinstance(out.exc, OSError) and out.exc.errno == errno.EADDRINUSE
            if not (taken and "httpd" not in cur and attempt == 1):
                break
    finally:
        for s, h in old.items():
            signal.signal(s, h)
    return out


def hup_and_wait(app, reloaded: threading.Event) -> None:
    reloaded.clear()
    os.kill(os.getpid(), signal.SIGHUP)
    assert reloaded.wait(30), "the SIGHUP never reached reload_config"


def join_background(names: tuple[str, ...]) -> None:
    for t in threading.enumerate():
        if t.name in names:
            t.join(30)


def test_reload_overlap_the_sighup_handler_hands_the_reload_to_a_short_thread(
    tmp_path, monkeypatch
):
    # 처리기는 주 스레드를 가로채 돈다. 거기서 reload 를 바로 돌면 겹친 신호의 안쪽이 끼어든다
    ran_on: list[threading.Thread] = []
    reloaded = threading.Event()

    def fake_reload(self, *, dry_run=False):
        ran_on.append(threading.current_thread())
        reloaded.set()
        return {}

    monkeypatch.setattr(server.App, "reload_config", fake_reload)
    out = run_serve(tmp_path, monkeypatch, lambda app: hup_and_wait(app, reloaded))
    assert (out.exc, out.rc) == (None, 0)
    assert ran_on, "the SIGHUP never reached reload_config"
    assert ran_on[0] is not threading.main_thread()


def test_reload_overlap_sighup_reloads_do_not_leave_database_connections_open(
    tmp_path, monkeypatch
):
    # 신호마다 새 스레드가 reload 하고, 그 스레드가 연 연결은 스스로 닫히지 않는다 — 닫지 않으면
    # 신호마다 파일 핸들이 하나씩 쌓인다(Store.close 의 설명). 서버 전체의 연결 수는 보지 않는다:
    # 청소기 · 점검 스레드가 그 사이에 첫 연결을 열 수 있다. 두 스레드가 연 것과 닫은 것만 센다
    names = ("rcm-sighup-reload", "rcm-measure")
    opened: dict[str, int] = dict.fromkeys(names, 0)
    closed: dict[str, int] = dict.fromkeys(names, 0)
    real_conn, real_close = store.Store._conn, store.Store.close

    def conn(self):
        fresh = getattr(self._local, "conn", None) is None
        got = real_conn(self)
        name = threading.current_thread().name
        if fresh and name in opened:
            opened[name] += 1
        return got

    def close(self):
        had = getattr(self._local, "conn", None) is not None
        real_close(self)
        name = threading.current_thread().name
        if had and name in closed:
            closed[name] += 1

    reloaded = threading.Event()
    real_reload = server.App.reload_config

    def reload_then_signal(self, *, dry_run=False):
        try:
            return real_reload(self, dry_run=dry_run)
        finally:
            reloaded.set()

    def drive(app) -> None:
        for _ in range(3):
            hup_and_wait(app, reloaded)
            join_background(names)

    monkeypatch.setattr(store.Store, "_conn", conn)
    monkeypatch.setattr(store.Store, "close", close)
    monkeypatch.setattr(server.App, "reload_config", reload_then_signal)
    out = run_serve(tmp_path, monkeypatch, drive)
    assert (out.exc, out.rc) == (None, 0)
    # 둘 다 실제로 연결을 열었어야 시험이 뜻이 있다
    assert all(opened[n] >= 1 for n in names), opened
    assert opened == closed, {"opened": opened, "closed": closed}


def test_reload_overlap_run_serve_retries_once_when_the_port_was_taken(tmp_path, monkeypatch):
    # 고른 포트를 서버가 잡기 전에 남이 잡은 경우 — 시험이 이 이유로 빨개지지 않게 한 번 더 한다
    real_init = server.RcmHTTPServer.__init__
    calls: list[int] = []

    def init(self, *a, **k):
        calls.append(1)
        if len(calls) == 1:
            raise OSError(errno.EADDRINUSE, "Address already in use")
        return real_init(self, *a, **k)

    monkeypatch.setattr(server.RcmHTTPServer, "__init__", init)
    out = run_serve(tmp_path, monkeypatch, lambda app: None)
    assert (out.exc, out.rc) == (None, 0)
    assert len(calls) == 2


def test_reload_overlap_a_failed_thread_start_in_the_sighup_handler_does_not_stop_the_server(
    tmp_path, monkeypatch
):
    # 스레드를 못 만들어도(`RuntimeError`) 처리기가 그 오류를 주 스레드 밖으로 내보내면
    # `serve_forever` 가 끝난다 — 거절도 사고도 서버를 멈추지 않는다는 처리기의 약속이다
    attempted = threading.Event()
    armed = threading.Event()
    real_start = threading.Thread.start

    def start(self):
        if armed.is_set() and self.name == "rcm-sighup-reload":
            attempted.set()
            raise RuntimeError("can't start new thread")
        return real_start(self)

    def drive(app) -> None:
        armed.set()
        os.kill(os.getpid(), signal.SIGHUP)
        assert attempted.wait(30), "the SIGHUP never reached the handler"

    monkeypatch.setattr(threading.Thread, "start", start)
    out = run_serve(tmp_path, monkeypatch, drive)
    assert out.exc is None, repr(out.exc)
    assert out.rc == 0
    assert any("reload not started" in line for line in out.logs), out.logs
