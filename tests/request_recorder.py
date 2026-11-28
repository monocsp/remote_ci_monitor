"""시험용 요청 녹화기(M5u §4.1 · F65) — 표준 라이브러리만 쓴다.

워커의 와이어 골든(`tests/golden/worker/`)을 만들고 대조할 때 서버 **바로 앞**에 둔다. 고장
중계가 필요한 시나리오는 워커 → `TcpRelay` → `RequestRecorder` → 서버 순으로 잇는다. 그래서 워커가
보는 분단 · 거절 · 붙잡기 · 늦추기는 `TcpRelay` 가 내는 그대로이고, 기록에는 요청이 서버에 닿는
순서가 남는다. `tests/tcp_relay.py` 는 바꾸지 않는다 — 기록을 그 옵션으로 두면 모든 요청이 붙잡기
길처럼 통째로 읽혀 큰 PUT 이 메모리에 오르고 서버 연결이 요청 끝까지 늦는다(3라운드 V1-2).

- **넘기기.** 연결을 받자마자 위(서버)로 연결하고 받는 조각을 받는 대로 위로 넘긴다. 요청 전체를
  읽은 뒤에 연결하지 않는다. 응답도 받는 대로 아래로 넘긴다. 위로 연결하지 못하면(서버가 멈춤)
  아래 연결을 닫는다 — `TcpRelay._serve` 가 연결 실패에서 하는 것과 같다
  (`tests/tcp_relay.py:108-112`).
- **기록.** 넘기는 바이트를 옆에서 읽는다. 머리는 `\\r\\n\\r\\n` 까지 `HEAD_MAX`(64 KiB) 안에서 다
  둔다. 본문은 `Content-Length` 가 `BODY_KEEP_MAX`(65,536 — 서버의 JSON 상한) 이하일 때만 그
  바이트를 둔다. 넘으면 본문을 들지 않고 `body_len` 과 흘려 가며 센 `body_sha256` 만 둔다. 한 연결에
  요청 하나다(F8 · 결정 387). 본문 뒤에 더 온 바이트 수는 `trailing_bytes` 로 남는다.
- **상한 관찰.** `peak_body_buffer` 는 녹화기가 어느 순간이든 들고 있던 본문 바이트의 최댓값이다
  (RW12 b). 기록이 끝난 작은 본문은 `requests` 의 항목으로 남으므로 세지 않는다 — 넘기는 중에 든
  것만 센다.

`requests` 의 항목은 요청 머리를 다 읽은 순간에 목록에 오른다(그래서 순서는 서버에 닿은 순서다).
본문이 다 흐르면 `complete` 가 참이 된다.
"""

from __future__ import annotations

import hashlib
import re
import socket
import threading
from typing import Any

_CHUNK = 65536
#: ASCII 숫자만 — `str.isdigit()` 는 `²` 도 참이고 `int()` 는 그것에 예외를 내 넘기기가 멈춘다
_DIGITS = re.compile(r"[0-9]+")
#: 요청 머리의 상한 — 넘으면 그 연결은 기록하지 않고 넘기기만 한다
HEAD_MAX = 64 * 1024
#: 본문을 바이트로 두는 상한(서버의 JSON 본문 상한과 같다). 넘는 본문은 길이와 sha256 만 남긴다
BODY_KEEP_MAX = 65536


class _Request:
    """한 연결의 요청 하나를 옆에서 읽는다. 넘기기는 부르는 쪽이 한다."""

    def __init__(self, recorder: RequestRecorder):
        self.recorder = recorder
        self.head = b""
        self.record: dict[str, Any] | None = None
        self.length = 0
        self.keep = False
        self.body = bytearray()
        self.sha = hashlib.sha256()
        self.seen = 0  # 본문으로 센 바이트
        self.given_up = False

    def feed(self, data: bytes) -> None:
        if self.given_up:
            return
        if self.record is None:
            self.head += data
            end = self.head.find(b"\r\n\r\n")
            if end < 0:
                if len(self.head) > HEAD_MAX:
                    self.given_up = True
                    self.head = b""
                return
            rest = self.head[end + 4 :]
            self._start(self.head[:end])
            self.head = b""
            data = rest
        assert self.record is not None
        if not data:
            self._maybe_done()
            return
        want = self.length - self.seen
        part, extra = data[:want], data[want:]
        if part:
            self.seen += len(part)
            self.sha.update(part)
            if self.keep:
                self.body += part
                self.recorder._note_buffer(len(self.body))
        if extra:
            self.record["trailing_bytes"] += len(extra)
        self._maybe_done()

    def _start(self, head: bytes) -> None:
        lines = head.split(b"\r\n")
        method, target, version = (lines[0].decode("latin-1").split(" ", 2) + ["", ""])[:3]
        headers: list[tuple[str, str]] = []
        for raw in lines[1:]:
            name, _, value = raw.decode("latin-1").partition(":")
            headers.append((name.strip(), value.strip()))
            if name.strip().lower() == "content-length" and _DIGITS.fullmatch(value.strip()):
                self.length = int(value.strip())
        if self.length <= BODY_KEEP_MAX:  # mutcheck: m5u-recorder-keeps-large-body
            self.keep = True
        self.record = {
            "method": method,
            "target": target,
            "http_version": version,
            "headers": headers,
            "body": None,
            "body_len": self.length,
            "body_sha256": None,
            "trailing_bytes": 0,
            "complete": False,
            "status": None,
        }
        self.recorder._append(self.record)

    def _maybe_done(self) -> None:
        if self.record is None or self.record["complete"] or self.seen < self.length:
            return
        self.record["body_sha256"] = self.sha.hexdigest()
        if self.keep:
            self.record["body"] = bytes(self.body)
        self.body = bytearray()
        self.record["complete"] = True


class RequestRecorder:
    """서버 바로 앞에서 요청을 적는 TCP 중계. `url` 을 워커(또는 `TcpRelay`)에 준다."""

    def __init__(self, upstream_port: int, upstream_host: str = "127.0.0.1"):
        self.upstream = (upstream_host, upstream_port)
        self._lock = threading.Lock()
        self.requests: list[dict[str, Any]] = []
        self.peak_body_buffer = 0
        self.accepted = 0
        self._conns: list[socket.socket] = []
        self._closed = False
        s = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        s.bind(("127.0.0.1", 0))
        s.listen(64)
        self.port = s.getsockname()[1]
        self._listener = s
        threading.Thread(target=self._accept_loop, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def snapshot(self) -> list[dict[str, Any]]:
        """지금까지 적은 요청의 얕은 사본(넘기는 중인 항목은 `complete` 가 거짓이다)."""
        with self._lock:
            return [dict(r) for r in self.requests]

    def clear(self) -> None:
        with self._lock:
            self.requests = []
            self.peak_body_buffer = 0

    def close(self) -> None:
        with self._lock:
            self._closed = True
            conns = list(self._conns)
            self._conns = []
        try:
            self._listener.close()
        except OSError:
            pass
        for c in conns:
            _close(c)

    # ── 안쪽 ──

    def _append(self, record: dict[str, Any]) -> None:
        with self._lock:
            self.requests.append(record)

    def _note_buffer(self, held: int) -> None:
        with self._lock:
            if held > self.peak_body_buffer:
                self.peak_body_buffer = held

    def _accept_loop(self) -> None:
        while True:
            try:
                client, _ = self._listener.accept()
            except OSError:
                return
            with self._lock:
                if self._closed:
                    _close(client)
                    return
                self.accepted += 1
                self._conns.append(client)
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _serve(self, client: socket.socket) -> None:
        try:
            upstream = socket.create_connection(self.upstream, timeout=30)
        except OSError:
            _close(client)
            return
        upstream.settimeout(None)
        with self._lock:
            self._conns.append(upstream)
        req = _Request(self)
        threading.Thread(target=self._back, args=(upstream, client, req), daemon=True).start()
        while True:
            try:
                data = client.recv(_CHUNK)
            except OSError:
                break
            if not data:
                break
            req.feed(data)
            try:
                upstream.sendall(data)  # mutcheck: m5u-recorder-rewrites-request
            except OSError:
                break
        try:
            upstream.shutdown(socket.SHUT_WR)
        except OSError:
            pass

    def _back(self, upstream: socket.socket, client: socket.socket, req: _Request) -> None:
        first = True
        while True:
            try:
                data = upstream.recv(_CHUNK)
            except OSError:
                break
            if not data:
                break
            if first and req.record is not None:
                line = data.split(b"\r\n", 1)[0].decode("latin-1", "replace").split(" ")
                if len(line) > 1 and _DIGITS.fullmatch(line[1]):
                    req.record["status"] = int(line[1])
                first = False
            try:
                client.sendall(data)
            except OSError:
                break
        _close(client)
        _close(upstream)


def _close(s: socket.socket) -> None:
    try:
        s.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        s.close()
    except OSError:
        pass
