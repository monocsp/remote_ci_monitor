"""요청 녹화기 `tests/request_recorder.py` 의 단위 시험(M5u §4.1 · RW12 (b) 의 녹화기 상한).

가짜 위쪽(서버 자리)은 이 파일의 `_Upstream` 이다. 받은 바이트를 모두 적고, 시험이 정한 순간에
응답을 보낸다. 기다림은 모두 `threading.Event` 의 마감 있는 기다림이고 시간을 재지 않는다.
"""

from __future__ import annotations

import hashlib
import socket
import threading

import pytest

from request_recorder import BODY_KEEP_MAX, RequestRecorder

BIG = 8 * 1024 * 1024
WAIT = 10.0  # 실패를 알리는 마감일 뿐 — 시험의 판정은 사건의 순서다
RESPONSE = b"HTTP/1.1 200 OK\r\nContent-Length: 2\r\nConnection: close\r\n\r\n{}"


class _Upstream:
    """연결 하나를 받아 바이트를 모은다. `want` 바이트를 넘게 받으면 `got_enough` 를 세운다."""

    def __init__(self) -> None:
        self.listener = socket.socket()
        self.listener.bind(("127.0.0.1", 0))
        self.listener.listen(8)
        self.port = self.listener.getsockname()[1]
        self.data = bytearray()
        self.want = 0
        self.total = 0
        self.got_enough = threading.Event()
        self.got_all = threading.Event()
        self.connected = threading.Event()
        self.reply = RESPONSE
        threading.Thread(target=self._serve, daemon=True).start()

    def _serve(self) -> None:
        conn, _ = self.listener.accept()
        self.connected.set()
        with conn:
            while True:
                chunk = conn.recv(65536)
                if not chunk:
                    break
                self.data += chunk
                if len(self.data) > self.want:
                    self.got_enough.set()
                if self.total and len(self.data) >= self.total:
                    self.got_all.set()
                    conn.sendall(self.reply)
                    break
        self.listener.close()


def _recv_all(sock: socket.socket) -> bytes:
    out = b""
    sock.settimeout(WAIT)
    while True:
        try:
            chunk = sock.recv(65536)
        except OSError:
            break
        if not chunk:
            break
        out += chunk
    return out


def test_rw12_b_an_8_mib_put_is_streamed_and_only_its_length_and_hash_are_kept():
    # RW12 (b): Content-Length 가 65,536 을 넘는 8 MiB PUT 을 반씩 나눠 보낸다. 녹화기는 그 본문을
    # 0 바이트 들고(peak_body_buffer 0), 받는 대로 넘겨 위쪽이 뒤 절반이 오기 전에 본문 첫 조각을
    # 받는다. 기록에는 body_len · body_sha256 만 있고 그 sha256 은 위쪽이 받은 본문의 것과 같다.
    up = _Upstream()
    rec = RequestRecorder(up.port)
    body = (b"0123456789abcdef" * (BIG // 16))[:BIG]
    head = (
        b"PUT /worker/jobs/7/artifacts HTTP/1.1\r\nHost: x\r\nContent-Type: application/x-tar\r\n"
        b"Content-Length: " + str(BIG).encode() + b"\r\nConnection: close\r\n\r\n"
    )
    up.want = len(head)
    up.total = len(head) + BIG
    half = BIG // 2
    try:
        with socket.create_connection(("127.0.0.1", rec.port), timeout=WAIT) as c:
            c.sendall(head + body[:half])
            # 뒤 절반을 아직 안 보냈다 — 위쪽이 본문 첫 바이트를 이미 받았어야 한다
            assert up.got_enough.wait(WAIT), "the upstream saw no body byte before the second half"
            assert len(up.data) < len(head) + BIG
            c.sendall(body[half:])
            answer = _recv_all(c)
        assert up.got_all.wait(WAIT)
        # 녹화기는 옆에서 읽기만 한다 — 위쪽이 받은 바이트는 머리까지 클라이언트가 보낸 그대로이고,
        # 클라이언트가 받은 응답은 위쪽이 보낸 그대로다
        assert bytes(up.data) == head + body
        assert answer == RESPONSE
    finally:
        rec.close()
    (r,) = rec.requests
    assert (r["method"], r["target"]) == ("PUT", "/worker/jobs/7/artifacts")
    assert r["body"] is None
    assert r["body_len"] == BIG
    got_body = bytes(up.data[len(head) :])
    assert r["body_sha256"] == hashlib.sha256(got_body).hexdigest()
    assert r["complete"] is True and r["trailing_bytes"] == 0
    assert rec.peak_body_buffer == 0


def test_rw12_b_a_small_body_is_kept_and_the_peak_stays_under_the_json_limit():
    # RW12 (b): 64 KiB 이하의 본문은 바이트째 남고, 큰 요청이 함께 지나가도 peak ≤ 65,536 이다
    up = _Upstream()
    rec = RequestRecorder(up.port)
    body = b'{"lane": 1}' + b" " * 100
    head = (
        b"POST /worker/claim HTTP/1.1\r\nHost: x\r\nContent-Length: "
        + str(len(body)).encode()
        + b"\r\n\r\n"
    )
    up.total = len(head) + len(body)
    try:
        with socket.create_connection(("127.0.0.1", rec.port), timeout=WAIT) as c:
            c.sendall(head + body)
            answer = _recv_all(c)
    finally:
        rec.close()
    assert bytes(up.data) == head + body and answer == RESPONSE
    (r,) = rec.requests
    assert r["body"] == body and r["body_len"] == len(body)
    assert r["status"] == 200
    assert 0 < rec.peak_body_buffer <= BODY_KEEP_MAX


def test_rw12_b_bytes_after_the_body_are_counted_as_trailing():
    # 결정 387: 한 연결에 요청 하나. 본문 뒤에 더 온 바이트는 trailing_bytes 로 남는다
    up = _Upstream()
    rec = RequestRecorder(up.port)
    head = b"POST /worker/heartbeat HTTP/1.1\r\nContent-Length: 2\r\n\r\n"
    extra = b"GET /api/health HTTP/1.1\r\n\r\n"
    up.total = len(head) + 2 + len(extra)
    try:
        with socket.create_connection(("127.0.0.1", rec.port), timeout=WAIT) as c:
            c.sendall(head + b"{}" + extra)
            answer = _recv_all(c)
    finally:
        rec.close()
    assert bytes(up.data) == head + b"{}" + extra and answer == RESPONSE
    (r,) = rec.requests
    assert r["body"] == b"{}" and r["trailing_bytes"] == len(extra)


def test_rw12_b_an_unreachable_server_closes_the_worker_connection():
    # 서버가 멈춰 위로 연결하지 못하면 아래 연결을 닫는다(TcpRelay 와 같다)
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        dead_port = s.getsockname()[1]
    rec = RequestRecorder(dead_port)
    try:
        with socket.create_connection(("127.0.0.1", rec.port), timeout=WAIT) as c:
            c.settimeout(WAIT)
            try:
                c.sendall(b"GET /api/health HTTP/1.1\r\n\r\n")
                got = c.recv(10)
            except OSError:
                got = b""
        assert got == b""
    finally:
        rec.close()
    assert rec.requests == []


@pytest.mark.parametrize("cut", [1, 7, 30])
def test_rw12_b_a_head_split_across_chunks_is_still_one_request(cut):
    up = _Upstream()
    rec = RequestRecorder(up.port)
    raw = b"POST /worker/register HTTP/1.1\r\nContent-Length: 2\r\nX-A: b\r\n\r\n{}"
    up.total = len(raw)
    try:
        with socket.create_connection(("127.0.0.1", rec.port), timeout=WAIT) as c:
            c.setsockopt(socket.IPPROTO_TCP, socket.TCP_NODELAY, 1)
            c.sendall(raw[:cut])
            assert up.got_enough.wait(WAIT)  # 받는 대로 넘긴다 — 머리 끝을 기다리지 않는다
            c.sendall(raw[cut:])
            answer = _recv_all(c)
    finally:
        rec.close()
    assert bytes(up.data) == raw and answer == RESPONSE
    (r,) = rec.requests
    assert r["headers"] == [("Content-Length", "2"), ("X-A", "b")]
    assert r["body"] == b"{}"


def test_rw12_b_the_server_gets_the_bytes_the_client_sent_and_the_client_gets_the_answer():
    # RW12 (b) · §4.1: 녹화기는 넘기는 바이트를 바꾸지 않는다. 머리 이름의 대소문자 · 값의 빈칸 ·
    # 본문 · 응답 바이트가 그대로 간다(골든은 이름을 소문자로 적지만 그것은 기록 쪽의 일이다)
    up = _Upstream()
    up.reply = b"HTTP/1.1 409 Conflict\r\nX-Odd:  Keep  Me\r\nContent-Length: 4\r\n\r\nNOPE"
    rec = RequestRecorder(up.port)
    body = b'{"Lane": 1, "Note": "MiXeD"}'
    raw = (
        b"POST /worker/Claim?Pool=Linux HTTP/1.1\r\nHost: 127.0.0.1:9\r\n"
        b"X-RCM-Worker-Session:   AbC  \r\nContent-Type: application/json\r\n"
        b"Content-Length: " + str(len(body)).encode() + b"\r\nConnection: close\r\n\r\n" + body
    )
    up.total = len(raw)
    try:
        with socket.create_connection(("127.0.0.1", rec.port), timeout=WAIT) as c:
            c.sendall(raw)
            answer = _recv_all(c)
    finally:
        rec.close()
    assert bytes(up.data) == raw
    assert answer == up.reply
    (r,) = rec.requests
    assert r["status"] == 409 and r["body"] == body


def test_rw12_b_a_non_ascii_digit_length_does_not_stop_the_forwarding():
    # `str.isdigit()` 는 `²` 같은 글자도 숫자로 본다 — `int()` 가 예외를 내면 넘기기가 멈춘다.
    # 길이는 ASCII 숫자만 읽고, 못 읽으면 본문 없는 요청으로 적은 채 바이트는 계속 넘긴다
    up = _Upstream()
    rec = RequestRecorder(up.port)
    raw = b"POST /worker/heartbeat HTTP/1.1\r\nContent-Length: \xb2\r\n\r\n"
    up.total = len(raw)
    try:
        with socket.create_connection(("127.0.0.1", rec.port), timeout=WAIT) as c:
            c.sendall(raw)
            answer = _recv_all(c)
    finally:
        rec.close()
    assert bytes(up.data) == raw and answer == RESPONSE
    (r,) = rec.requests
    assert r["body_len"] == 0 and r["complete"] is True
