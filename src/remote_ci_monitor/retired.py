"""은퇴 모드 — 교체로 은퇴한 옛 메인이 옛 주소에서 새 주소를 안내하며 도는 상태(M9 §4.6 ⑧).

`serve_retired` 는 App 을 만들지 않고 DB 를 열지 않고 응답기도 켜지 않는다. 옛 `bind` · `port` 를
그대로 잡고 관문 표의 「은퇴 모드」 칸(`core.handover.retired_mode_gate`) 하나를 따른다. API 와
`/worker/*` 는 503 `handed_over`(+ `to_url`), 웹 경로의 GET 은 안내 쪽,
`POST /worker/handover/confirm`
은 `pair.key` 가 남아 있는 동안 증명을 확인하고 같은 R 로 답한다. 이 컴퓨터의 `worker.toml` 이
없어지면(M10 의 끊기) 종료 0 이다 — 서비스 관리자가 다시 띄우지 않는다.
"""

from __future__ import annotations

import html
import json
import threading
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any
from urllib.parse import urlsplit

from remote_ci_monitor import winapi
from remote_ci_monitor.config import ServerConfig
from remote_ci_monitor.core import handover as ch

#: 은퇴 모드가 안내 주소를 다시 읽는 간격(초) — 새 메인이 또 바뀌어도 지금의 메인을 가리킨다
REFRESH_SECONDS = 60.0
#: confirm 본문의 상한 — 우리가 보내는 것은 100바이트쯤이다
MAX_BODY = 8 * 1024


def current_to_url(config: ServerConfig, marker: dict[str, Any]) -> str | None:
    """이 컴퓨터의 워커가 지금 쓰는 서버 — 설정의 `server` 와 `server-moved.json`(§4.2 2 의 「시작할
    때」와 같은 함수). 워커 설정이 없으면 None(끊겼다). 읽지 못하면 표식의 주소다."""
    from remote_ci_monitor import client
    from remote_ci_monitor.config import ConfigError, load_worker_config
    from remote_ci_monitor.handover import worker_config_path

    path = worker_config_path(config)
    if not path.exists():
        return None
    fallback = str(marker.get("to_url") or "")
    try:
        cfg = load_worker_config(path, environ={})
    except (ConfigError, OSError, ValueError):
        return fallback
    server = (cfg.server or fallback).rstrip("/")
    doc = client.read_server_moved(cfg.data_path / client.SERVER_MOVED_FILE)
    if doc is not None and client.same_server(doc["from"], server):
        return str(doc["to"]).rstrip("/")
    return server or fallback


CSP = "default-src 'none'; script-src 'self'"


def _http_url(to_url: str) -> bool:
    return urlsplit(to_url).scheme in ("http", "https")


def moved_page(to_url: str) -> bytes:
    """안내 쪽 — 인라인 스크립트 없이(CSP `script-src 'self'`, F75) 링크만 둔다."""
    safe = html.escape(to_url, quote=True)
    # http(s) 가 아니면 링크로 만들지 않고 글자로만 보인다(review-1 LOW 4)
    line = (
        # mutcheck: m9-retired-page-without-link
        f'<p>The coordinator moved to <a href="{safe}">{safe}</a>.</p>'
        if _http_url(to_url)  # mutcheck: m9-retired-links-any-scheme
        else f"<p>The coordinator moved to {safe} (not a web address).</p>"
    )
    return (
        '<!doctype html><html lang="en"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        "<title>rcm moved</title></head><body>"
        "<h1>This computer is no longer the rcm coordinator</h1>"
        + line
        + '<script src="/moved.js"></script>'
        "</body></html>"
    ).encode()


def moved_script() -> bytes:
    """안내 쪽이 싣는 `web/moved.js` — 앱은 싣지 않는다(CSP `script-src 'self'`, F75)."""
    import importlib.resources

    return (importlib.resources.files("remote_ci_monitor") / "web" / "moved.js").read_bytes()


class _State:
    """요청 스레드가 읽는 값 — `to_url` 은 주기 고리가 바꾼다."""

    def __init__(self, config: ServerConfig, marker: dict[str, Any]):
        self.config = config
        self.marker = marker
        self.lock = threading.Lock()
        self.to_url = str(marker.get("to_url") or "")


def _make_handler(state: _State, log: Callable[[str], None]) -> type[BaseHTTPRequestHandler]:
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"
        server_version = "rcm-retired"

        def log_message(self, fmt: str, *args: Any) -> None:  # 요청마다 로그를 쏟지 않는다
            return

        def _send(self, status: int, body: bytes, ctype: str = "application/json") -> None:
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Cache-Control", "no-store")
            # 안내 쪽은 같은 출처의 스크립트(`/moved.js`)만 싣는다 — 인라인 스크립트는 막힌다
            # mutcheck: m9-retired-without-csp
            self.send_header("Content-Security-Policy", CSP)
            self.end_headers()
            if self.command != "HEAD":
                self.wfile.write(body)

        def _json(self, status: int, doc: dict[str, Any]) -> None:
            self._send(status, json.dumps(doc).encode())

        def _refuse(self, status: int = 503) -> None:
            with state.lock:
                to_url = state.to_url
            self._json(
                status,
                {
                    "error": f"this coordinator handed over to {to_url}",
                    "code": ch.HANDED_OVER,
                    "to_url": to_url,
                },
            )

        def _handle(self) -> None:
            method = self.command
            path = urlsplit(self.path).path.rstrip("/") or "/"
            # 본문은 읽고 버린다 — 안 읽은 바이트가 다음 요청으로 파싱되지 않게
            try:
                length = int(self.headers.get("Content-Length") or 0) if method == "POST" else 0
            except ValueError:
                length = -1
            if length < 0:  # 읽을 수 없는 길이 — 답하고 연결을 닫는다
                self.close_connection = True
                self._json(400, {"error": "bad Content-Length", "code": "bad_request"})
                return
            raw = self.rfile.read(min(length, MAX_BODY)) if length > 0 else b""
            if length > MAX_BODY:
                self.close_connection = True
            verdict = ch.retired_mode_gate(method, path)
            if verdict.kind != ch.PASS:
                self._refuse(verdict.status)
                return
            if path == "/moved.js" and method in ("GET", "HEAD"):  # 안내 쪽의 스크립트(§4.7 5)
                self._send(200, moved_script(), "text/javascript; charset=utf-8")
                return
            # mutcheck: m9-retired-confirm-not-answered
            if path == "/worker/handover/confirm":
                self._confirm(method, raw)
                return
            with state.lock:
                to_url = state.to_url
            self._send(200, moved_page(to_url), "text/html; charset=utf-8")

        def _confirm(self, method: str, raw: bytes) -> None:
            from remote_ci_monitor.handover import (
                RETIRE_SECRET_FILE,
                handover_dir,
            )
            from remote_ci_monitor.pairing import PAIR_KEY_FILE, read_pair_key

            if method != "POST":
                self._refuse(503)
                return
            data_dir = state.config.data_dir
            hid = str(state.marker.get("id"))
            try:
                pair_key = read_pair_key(data_dir / PAIR_KEY_FILE)
                secret = (handover_dir(data_dir, hid) / RETIRE_SECRET_FILE).read_bytes()
            except Exception:  # noqa: BLE001 — ⑦ 이 지웠다(A-7): 증명할 것이 없다
                self._refuse(503)
                return
            try:
                body = json.loads(raw.decode("utf-8"))
            except ValueError:
                body = None
            proof = body.get("proof") if isinstance(body, dict) else None
            ok = isinstance(body, dict) and body.get("id") == hid
            to_url = str(state.marker.get("to_url") or "")
            # mutcheck: m9-retired-confirm-skips-proof
            ok = ok and ch.confirm_proof_ok(pair_key, hid, to_url, proof)
            if not ok:
                self._json(
                    403, {"error": "the confirm proof is wrong", "code": "handover_bad_proof"}
                )
                return
            self._json(200, {"state": ch.RETIRED, "retired_proof": secret.hex()})

        do_GET = do_POST = do_PUT = do_HEAD = do_DELETE = do_PATCH = do_OPTIONS = _handle

    return Handler


class _Server(ThreadingHTTPServer):
    daemon_threads = True
    request_queue_size = 64

    @property
    def allow_reuse_address(self) -> bool:  # type: ignore[override]
        """`server.RcmHTTPServer` 와 같다: POSIX 는 `SO_REUSEADDR`, Windows 는 쓰지 않고
        `server_bind` 가 독점으로 묶는다(결정 763) — 은퇴한 옛 메인이 남아 있는 포트에 둘째 서버가
        떠선 안 된다."""
        return not winapi.IS_WINDOWS

    def server_bind(self) -> None:
        import socketserver

        if winapi.IS_WINDOWS:
            # 독점으로 묶지 못하면 뜨지 않는다 — 일반 바인드로 물러서지 않는다
            winapi.exclusive_bind(self.socket)  # mutcheck: win-retired-bind-not-exclusive
        socketserver.TCPServer.server_bind(self)  # 역방향 DNS 조회를 건너뛴다
        self.server_name = str(self.server_address[0])
        self.server_port = int(self.server_address[1])

    def handle_error(self, request: Any, client_address: Any) -> None:
        return


def serve_retired(
    config: ServerConfig,
    marker: dict[str, Any],
    *,
    log: Callable[[str], None] | None = None,
    ready: Callable[[int], None] | None = None,
    stop: threading.Event | None = None,
    wait_fn: Callable[[float], bool] | None = None,
    refresh_seconds: float = REFRESH_SECONDS,
    httpd: _Server | None = None,
) -> int:
    """은퇴 모드를 돈다. `stop` 이 서면 0 으로, 워커 설정이 없어졌어도 0 으로 끝난다. 포트를 못
    잡으면 `OSError` 가 그대로 올라가 `rcm serve` 가 종료 2 로 끝난다.

    시험 이음매: `ready(port)` 는 포트를 잡은 뒤에, `wait_fn(초) -> bool`(참이면 멈춤)은 주기 고리의
    기다림을 대신한다 — 시험이 시계를 손으로 민다."""
    from remote_ci_monitor.server import log_line

    log = log or log_line
    stop = stop or threading.Event()
    wait = wait_fn or stop.wait
    state = _State(config, marker)
    server = httpd or _Server((config.server.bind, config.server.port), _make_handler(state, log))
    if httpd is not None:
        server.RequestHandlerClass = _make_handler(state, log)  # type: ignore[assignment]
    thread = threading.Thread(
        target=server.serve_forever, kwargs={"poll_interval": 0.2}, name="rcm-retired", daemon=True
    )
    thread.start()
    log(
        f"retired coordinator listening on http://{server.server_address[0]}:"
        f"{server.server_address[1]} · moved to {state.to_url}"
    )
    if ready is not None:
        ready(int(server.server_address[1]))
    code = 0
    try:
        while True:
            if stop.is_set():
                break
            to_url = current_to_url(config, marker)
            # mutcheck: m9-retired-mode-never-exits
            if to_url is None:  # M10 의 끊기가 `worker.toml` 을 치웠다 — 메인으로 뜨지 않는다
                log("retired coordinator: this computer left the coordinator — exiting")
                break
            if to_url:
                with state.lock:
                    state.to_url = to_url
            if wait(refresh_seconds):
                break
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=5)
    return code
