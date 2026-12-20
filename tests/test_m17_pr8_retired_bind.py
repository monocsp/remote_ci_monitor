"""M17 PR8 — 은퇴 모드의 작은 서버도 Windows 에서 독점으로 묶는다(PR4 가 넘긴 일,
`docs/m17-workplan.md` §13.5, WM10 의 짝). 은퇴한 옛 메인이 같은 포트에 남아 있어도 둘째 서버가
같은 포트에 뜨지 못해야 한다. `server.RcmHTTPServer` 와 같은 규칙이다.

소켓은 로컬 루프백의 임시 포트에 묶고, 독점 바인드의 진짜 옵션은 기록만 한다.
"""

from __future__ import annotations

import socket
import sys
from types import SimpleNamespace

import pytest

from remote_ci_monitor import retired, winapi

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")


@pytest.fixture
def pc(monkeypatch) -> SimpleNamespace:
    seen = SimpleNamespace(exclusive=[], bound_before=[])
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)

    def exclusive(sock) -> None:
        seen.exclusive.append(sock)
        try:
            seen.bound_before.append(sock.getsockname()[1] != 0)
        except OSError:
            seen.bound_before.append(False)

    monkeypatch.setattr(winapi, "exclusive_bind", exclusive)
    return seen


def make() -> retired._Server:
    return retired._Server(("127.0.0.1", 0), retired.BaseHTTPRequestHandler)


def test_wm10_the_retired_server_on_windows_binds_exclusively_before_the_bind(pc):
    # 변이 win-retired-bind-not-exclusive 의 단위 짝
    httpd = make()
    try:
        assert len(pc.exclusive) == 1 and pc.bound_before == [False]
        assert httpd.allow_reuse_address is False
        assert httpd.socket.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) == 0
    finally:
        httpd.server_close()


def test_wm10_the_retired_server_off_windows_binds_as_before(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(winapi, "exclusive_bind", lambda sock: pytest.fail("exclusive"))
    httpd = make()
    try:
        assert httpd.allow_reuse_address is True
        assert httpd.socket.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) != 0
        assert httpd.server_name == "127.0.0.1"  # 역방향 DNS 조회를 건너뛴다
    finally:
        httpd.server_close()


@windows_only
def test_wm10_real_a_second_retired_server_cannot_take_the_same_port():
    first = retired._Server(("127.0.0.1", 0), retired.BaseHTTPRequestHandler)
    try:
        port = first.server_address[1]
        with pytest.raises(OSError):
            retired._Server(("127.0.0.1", port), retired.BaseHTTPRequestHandler)
    finally:
        first.server_close()
