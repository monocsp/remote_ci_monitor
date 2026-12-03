"""설정 다시 읽기가 겹쳐도 먼저 읽은 옛 설정이 나중에 쓰이지 않는다.

신호가 겹치면 안쪽 reload 가 `_config_settling` 을 먼저 풀고, 바깥쪽이 파일을 읽은 뒤 꽂는 옛 설정이
나중에 쓰였다. 잠금은 설정 파일을 읽기 **앞**에서 쥐어야 한다 — 읽은 것과 꽂는 것 사이에 다른
reload 가 끼지 못한다. 시계는 쓰지 않는다: 첫 reload 를 파일을 읽는 자리에서 붙잡고, 둘째가 읽기
자리나 잠금에 닿으면 알려 받아 그 순간의 상태를 본다.
"""

from __future__ import annotations

import os
import signal
import tempfile
import threading
from pathlib import Path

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


def test_reload_overlap_the_sighup_handler_hands_the_reload_to_a_short_thread(
    tmp_path, monkeypatch
):
    # 처리기는 주 스레드를 가로채 돈다. 거기서 reload 를 바로 돌면 겹친 신호의 안쪽이 끼어든다
    path = tmp_path / "rcm.toml"
    path.write_text(f'[server]\ndata_dir = "{tmp_path}"\n' + ONE, encoding="utf-8")
    cfg = config.load_server_config(path)
    cfg.server.bind, cfg.server.port, cfg.server.advertise = "127.0.0.1", 0, False
    ran_on: list[threading.Thread] = []
    reloaded = threading.Event()

    def fake_reload(self, *, dry_run=False):
        ran_on.append(threading.current_thread())
        reloaded.set()
        return {}

    ready = threading.Event()
    real_forever = server.RcmHTTPServer.serve_forever

    def forever(self, *a, **k):
        ready.set()  # 신호 처리기는 이 직전에 다 걸렸다
        return real_forever(self, *a, **k)

    monkeypatch.setattr(server.App, "reload_config", fake_reload)
    monkeypatch.setattr(server.RcmHTTPServer, "serve_forever", forever)
    monkeypatch.setattr(server, "log_line", lambda *a, **k: None)
    old = {s: signal.getsignal(s) for s in (signal.SIGINT, signal.SIGTERM, signal.SIGHUP)}

    def driver() -> None:
        try:
            if ready.wait(60):
                os.kill(os.getpid(), signal.SIGHUP)
                reloaded.wait(60)
        finally:
            os.kill(os.getpid(), signal.SIGTERM)

    t = threading.Thread(target=driver, daemon=True)
    t.start()
    try:
        assert server.serve(cfg) == 0
    finally:
        t.join(30)
        for s, h in old.items():
            signal.signal(s, h)
    assert ran_on, "the SIGHUP never reached reload_config"
    assert ran_on[0] is not threading.main_thread()
