"""e2e 등록 대기 도우미 둘이 200 이 아닌 `/api/status` 를 바로 실패로 알린다(M5x XR29 · 결정 437).

`WorkerProc.wait_registered`(`tests/test_e2e_worker.py`)와 `GWorker.wait_registered`
(`tests/test_e2e_worker_grace_m5tb.py`)는 상태 코드를 보지 않고 본문을 상태 문서로 읽었다. 서버가
동시 요청 상한(32)을 넘겨 503 `{"error": "too many concurrent requests"}` 를 주면 `remote_lanes` 가
`doc["server"]` 에서 `KeyError: 'server'` 를 냈다(rcm-ci 잡 4613 · 4617) — 원인이 503 이라는 것이
보이지 않았다. 이제 200 이 아니면 그 자리에서 상태 코드와 본문을 담은 `AssertionError` 다. 연결
실패(`OSError`)는 지금처럼 「아직」이다.

가짜 서버는 표준 라이브러리 HTTP 서버다. 워커 프로세스는 띄우지 않는다 — 도우미가 보는 `proc` 는
살아 있는 척하는 대역이다.
"""

from __future__ import annotations

import json
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any

import pytest

from test_e2e_worker import E2EServer, WorkerProc
from test_e2e_worker_grace_m5tb import GWorker

BUSY = {"error": "too many concurrent requests"}
REGISTERED = {"server": {"workers": [{"worker": "build-02", "state": "idle"}]}}


class _Alive:
    """`proc` 대역 — 워커가 살아 있다."""

    returncode = None

    def poll(self) -> None:
        return None


class _Busy503:
    """`/api/status` 에 늘 503 을 주는 서버. 받은 요청 수를 센다."""

    def __init__(self) -> None:
        self.hits = 0
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def do_GET(self) -> None:  # noqa: N802 — BaseHTTPRequestHandler 의 이름
                outer.hits += 1
                body = json.dumps(BUSY).encode()
                self.send_response(503)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(body)))
                self.end_headers()
                self.wfile.write(body)

            def log_message(self, *args: Any) -> None:
                pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        self.env: dict[str, str] = {}

    get = E2EServer.get  # 도우미가 쓰는 그 HTTP 읽기 그대로

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


class _NotYetThenRegistered:
    """처음 두 번은 연결 실패(`OSError`), 그다음은 레인이 idle 인 200."""

    url = "http://127.0.0.1:9"
    env: dict[str, str] = {}

    def __init__(self) -> None:
        self.calls = 0

    def get(self, path: str, token: str | None = None) -> tuple[int, Any]:
        self.calls += 1
        if self.calls <= 2:
            raise ConnectionRefusedError("not listening yet")
        return 200, REGISTERED


def _plain(server: Any, tmp: Path) -> WorkerProc:
    w = WorkerProc(server, "tok", tmp / "wdata", tmp / "worker.log")
    w.proc = _Alive()  # type: ignore[assignment]
    return w


def _named(server: Any, tmp: Path) -> GWorker:
    w = GWorker(server, "build-02", "tok", tmp, server.url, 0)
    w.proc = _Alive()  # type: ignore[assignment]
    return w


HELPERS = [pytest.param(_plain, id="WorkerProc"), pytest.param(_named, id="GWorker")]


def _raised(fn) -> BaseException | None:
    try:
        fn()
    except Exception as e:  # noqa: BLE001 — 어떤 예외인지가 단언 대상이다
        return e
    return None


@pytest.mark.parametrize("make", HELPERS)
def test_xr29_a_503_status_fails_at_once_with_the_code_and_the_body(tmp_path, make):
    """XR29 — `/api/status` 가 503 이면 첫 답에서 바로 `AssertionError` 이고, 메시지에 `503` 과
    본문이 있다. `KeyError: 'server'` 가 아니고, 다시 묻지 않는다."""
    srv = _Busy503()
    try:
        w = make(srv, tmp_path)
        err = _raised(lambda: w.wait_registered("client-token", 5))
    finally:
        srv.close()
    assert isinstance(err, AssertionError), repr(err)
    assert "503" in str(err), str(err)
    assert "too many concurrent requests" in str(err), str(err)
    assert srv.hits == 1, srv.hits


@pytest.mark.parametrize("make", HELPERS)
def test_xr29_a_connection_failure_is_still_not_yet(tmp_path, make):
    """XR29 — 연결 실패(`OSError`)는 지금처럼 「아직」이다: 다시 묻고, 레인이 idle 로 보이면
    돌아온다."""
    srv = _NotYetThenRegistered()
    w = make(srv, tmp_path)
    w.wait_registered("client-token", 5)
    assert srv.calls == 3
