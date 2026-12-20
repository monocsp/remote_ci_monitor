"""M17 PR4 — Windows 의 HTTP 서버는 포트를 독점해서 바인드한다 (`docs/m17-workplan.md` §4.1,
F15, 결정 763). WM10 · WM97.

Windows 의 `SO_REUSEADDR` 는 두 번째 프로세스가 같은 포트에 바인드하게 둔다. 그래서 Windows 는
`SO_EXCLUSIVEADDRUSE` 를 쓰고 `SO_REUSEADDR` 는 쓰지 않는다. 바인드가 「주소 사용 중」으로
실패하면 그 포트의 `/api/health` 가 답하는지 본다: 답하면 바로 「port in use」, 답하지 않을
때만 15 초까지 0.5 초 간격으로 다시 바인드한다.

시간은 주입한 시계로 민다(진짜 sleep 없음). `pc` 는 `winapi.IS_WINDOWS` 만 켜서 어느 OS 에서나
돈다. `windows_only` 가 붙은 시험은 진짜 소켓 · 프로세스를 쓴다. 건드리는 것은 `tmp_path` 와
스스로 띄운 프로세스뿐이다.
"""

from __future__ import annotations

import errno
import os
import socket
import subprocess
import sys
import threading
import time
import urllib.request
import uuid
from pathlib import Path
from types import SimpleNamespace

import pytest

import remote_ci_monitor
from remote_ci_monitor import server, winapi

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
SRC = Path(remote_ci_monitor.__file__).resolve().parents[1]
IN_USE_LINE = "cannot start server: Address already in use"


@pytest.fixture
def pc(monkeypatch) -> SimpleNamespace:
    """Windows 로 보이는 PC. 독점 바인드의 진짜 소켓 옵션은 부르지 않고 기록한다."""
    seen = SimpleNamespace(exclusive=[], bound_before=[])
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)

    def exclusive(sock) -> None:
        seen.exclusive.append(sock)
        try:
            seen.bound_before.append(sock.getsockname()[1] != 0)
        except OSError:  # Windows 는 묶기 전의 소켓에 이름을 묻는 것을 거절한다 — 묶지 않았다
            seen.bound_before.append(False)

    monkeypatch.setattr(winapi, "exclusive_bind", exclusive)
    # 진짜 Windows 의 소켓 모듈에는 이 옵션이 있다 — 다른 OS 에서도 있는 것으로 둔다
    monkeypatch.setattr(socket, "SO_EXCLUSIVEADDRUSE", -5, raising=False)
    return seen


class Clock:
    """손으로 미는 시계 — `sleep` 이 시간을 보낸다."""

    def __init__(self) -> None:
        self.now = 1000.0
        self.slept: list[float] = []

    def clock(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


def in_use() -> OSError:
    return OSError(errno.EADDRINUSE, "Only one usage of each socket address", None, 10048)


# ── WM10 독점 바인드 ─────────────────────────────────────────────────────────


def test_wm10_windows_binds_exclusively_before_the_bind_and_never_reuses_the_address(pc):
    # WM10 의 단위 짝 — 변이 win-http-bind-not-exclusive: 소켓 옵션 기록
    httpd = server.RcmHTTPServer(("127.0.0.1", 0))
    try:
        assert len(pc.exclusive) == 1 and pc.bound_before == [False]
        assert httpd.allow_reuse_address is False
        assert httpd.socket.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) == 0
    finally:
        httpd.server_close()


def test_wm10_posix_binds_as_before(monkeypatch):
    """갈래가 POSIX 동작을 바꾸지 않는다(WM24): `SO_REUSEADDR` 를 켜고 독점 바인드는 안 부른다."""
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(winapi, "exclusive_bind", lambda sock: pytest.fail("exclusive"))
    httpd = server.RcmHTTPServer(("127.0.0.1", 0))
    try:
        assert httpd.allow_reuse_address is True
        assert httpd.socket.getsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR) != 0
    finally:
        httpd.server_close()


def test_wm10_a_windows_server_that_cannot_bind_exclusively_does_not_start(
    monkeypatch, tmp_path, capsys
):
    # 독점으로 묶을 수 없으면 일반 바인드로 물러서지 않고 뜨지 않는다(fail-open 금지) — 물러서면
    # 둘째 서버가 같은 포트에 뜬다. `rcm serve` 는 한 줄과 종료 2 로 끝난다
    from remote_ci_monitor import cli, winfiles

    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.delattr(socket, "SO_EXCLUSIVEADDRUSE", raising=False)
    with pytest.raises(OSError, match="only on Windows"):
        server.RcmHTTPServer(("127.0.0.1", 0))

    def folder(path):
        os.mkdir(path)

    def private_file(path):
        return os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL | getattr(os, "O_BINARY", 0))

    monkeypatch.setattr(winfiles, "make_private_folder", folder)
    monkeypatch.setattr(winfiles, "create_private", private_file)
    monkeypatch.setattr(winfiles, "private_problem", lambda target: None)
    for name in [n for n in os.environ if n.startswith("RCM_")]:
        monkeypatch.delenv(name)
    with socket.socket() as probe:
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    config = tmp_path / "server.toml"
    config.write_text(
        "\n".join(
            [
                "[server]",
                'bind = "127.0.0.1"',
                f"port = {port}",
                f"data_dir = '{tmp_path / 'data'}'",
                "",
            ]
        ),
        encoding="utf-8",
    )
    assert cli.main(["serve", "--config", str(config)]) == 2
    assert "cannot start server:" in capsys.readouterr().err


def test_wm10_exclusive_bind_sets_exclusiveaddruse(monkeypatch):
    monkeypatch.setattr(socket, "SO_EXCLUSIVEADDRUSE", -5, raising=False)
    calls: list[tuple[int, int, int]] = []
    sock = SimpleNamespace(setsockopt=lambda *args: calls.append(args))
    winapi.exclusive_bind(sock)
    assert calls == [(socket.SOL_SOCKET, -5, 1)]


def test_wm10_exclusive_bind_is_a_windows_thing(monkeypatch):
    monkeypatch.delattr(socket, "SO_EXCLUSIVEADDRUSE", raising=False)
    with pytest.raises(OSError, match="only on Windows"):
        winapi.exclusive_bind(SimpleNamespace(setsockopt=lambda *args: None))


def test_wm10_a_second_server_on_the_same_port_says_port_in_use_at_once_when_one_answers(pc):
    first = server.RcmHTTPServer(("127.0.0.1", 0))
    first.listen = None  # type: ignore[attr-defined]
    try:
        port = first.server_address[1]
        clock, asked = Clock(), []
        with pytest.raises(OSError) as refused:
            server.bind_server(
                ("127.0.0.1", port),
                answers=lambda address: asked.append(address) or True,
                clock=clock.clock,
                sleep=clock.sleep,
            )
        assert refused.value.errno == errno.EADDRINUSE
        assert refused.value.strerror == "Address already in use"
        assert asked == [("127.0.0.1", port)] and clock.slept == []
    finally:
        first.server_close()


@windows_only
def test_wm10_two_real_servers_on_one_port_the_second_is_refused_and_the_first_goes_on(
    tmp_path,
):
    cfg, port = real_config(tmp_path)
    started: list[subprocess.Popen] = []
    try:
        first = start(cfg, tmp_path, "first")
        started.append(first)
        wait_health(port, first)
        second = start(cfg, tmp_path, "second")
        started.append(second)
        out, err = second.communicate(timeout=60)
        assert second.returncode == 2, (out, err)
        assert IN_USE_LINE in err.decode("utf-8", "replace"), err
        assert health(port) is not None  # 첫째는 계속 응답한다
        assert first.poll() is None
    finally:
        for proc in reversed(started):
            stop(proc)
        left = pids_with(str(cfg))  # 이 시험이 띄운 서버는 하나도 남지 않는다
        kill_pids(left)
    assert not left, f"a server of this test outlived it: {left}"
    assert health(port) is None


@windows_only
def test_wm10_stop_takes_down_a_process_and_everything_it_started(tmp_path):
    # 가상환경의 python.exe 는 진짜 파이썬을 자식으로 띄운다 — `terminate()` 만 하면 자식이 남는다
    marker = f"rcm-tree-{uuid.uuid4().hex}"
    child = f"import time; time.sleep(120)  # {marker}"
    parent = (
        f"import subprocess, sys, time; subprocess.Popen([sys.executable, '-c', {child!r}]); "
        f"time.sleep(120)  # {marker}"
    )
    proc = subprocess.Popen([sys.executable, "-c", parent])
    try:
        deadline = time.monotonic() + 30
        while time.monotonic() < deadline and len(pids_with(marker)) < 2:
            time.sleep(0.3)
        assert len(pids_with(marker)) >= 2  # 부모와 자식이 다 떴다
        stop(proc)
        left = pids_with(marker)
    finally:
        kill_pids(pids_with(marker))
        stop(proc)
    assert not left, f"stop() left processes behind: {left}"


# ── WM97 다시 바인드 ─────────────────────────────────────────────────────────


def test_wm97_a_port_that_frees_up_is_bound_again_within_fifteen_seconds(pc):
    tries = {"n": 0}

    def make(address):
        tries["n"] += 1
        if tries["n"] <= 3:
            raise in_use()
        return "bound"

    clock = Clock()
    got = server.bind_server(
        ("127.0.0.1", 8787),
        make=make,
        answers=lambda a: False,
        clock=clock.clock,
        sleep=clock.sleep,
    )
    assert got == "bound" and tries["n"] == 4
    assert clock.slept == [0.5, 0.5, 0.5]


def test_wm97_a_port_that_stays_taken_with_no_answer_gives_up_after_fifteen_seconds(pc):
    clock, asked = Clock(), []

    def make(address):
        raise in_use()

    with pytest.raises(OSError) as refused:
        server.bind_server(
            ("127.0.0.1", 8787),
            make=make,
            answers=lambda a: asked.append(a) or False,
            clock=clock.clock,
            sleep=clock.sleep,
        )
    assert refused.value.errno == errno.EADDRINUSE
    assert refused.value.strerror == "Address already in use"
    assert clock.slept == [0.5] * 30 and 15.0 <= clock.now - 1000.0 <= 15.5
    assert len(asked) == 31  # 실패할 때마다 그 포트가 답하는지 본다


def test_wm97_another_server_answering_on_the_port_ends_it_at_once(pc):
    clock = Clock()

    def make(address):
        raise in_use()

    with pytest.raises(OSError, match="Address already in use"):
        server.bind_server(
            ("127.0.0.1", 8787),
            make=make,
            answers=lambda a: True,
            clock=clock.clock,
            sleep=clock.sleep,
        )
    assert clock.slept == []


@pytest.mark.parametrize("code", [errno.EADDRNOTAVAIL, errno.ENOENT])
def test_wm97_other_bind_errors_are_not_retried(pc, code):
    clock = Clock()

    def make(address):
        raise OSError(code, "nope")

    with pytest.raises(OSError) as refused:
        server.bind_server(
            ("127.0.0.1", 8787),
            make=make,
            answers=lambda a: False,
            clock=clock.clock,
            sleep=clock.sleep,
        )
    assert refused.value.errno == code and clock.slept == []


def test_wm97_the_access_error_an_exclusive_port_gives_counts_as_taken(pc):
    """다른 프로세스가 `SO_REUSEADDR` 로 잡은 포트에 독점으로 묶으면 WSAEACCES(10013)가 난다."""
    clock = Clock()
    taken = OSError(errno.EACCES, "access", None, 10013)
    tries = {"n": 0}

    def make(address):
        tries["n"] += 1
        if tries["n"] == 1:
            raise taken
        return "bound"

    got = server.bind_server(
        ("127.0.0.1", 8787),
        make=make,
        answers=lambda a: False,
        clock=clock.clock,
        sleep=clock.sleep,
    )
    assert got == "bound" and clock.slept == [0.5]


def test_wm97_posix_binds_once_and_raises_what_it_got(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    clock, tries = Clock(), {"n": 0}

    def make(address):
        tries["n"] += 1
        raise OSError(errno.EADDRINUSE, "Address already in use")

    with pytest.raises(OSError, match="Address already in use"):
        server.bind_server(
            ("127.0.0.1", 8787),
            make=make,
            answers=lambda a: pytest.fail("asked"),
            clock=clock.clock,
            sleep=clock.sleep,
        )
    assert tries["n"] == 1 and clock.slept == []


def test_wm97_the_health_probe_asks_loopback_when_the_bind_is_every_address(monkeypatch):
    seen: list[tuple[str, int]] = []

    class Conn:
        def __init__(self, host, port, timeout):
            seen.append((host, port))

        def request(self, method, path):
            seen.append((method, path))

        def getresponse(self):
            raise OSError("nobody home")

        def close(self):
            pass

    monkeypatch.setattr(server.http.client, "HTTPConnection", Conn)
    assert server.health_answers(("0.0.0.0", 8787)) is False
    assert seen == [("127.0.0.1", 8787), ("GET", "/api/health")]


@windows_only
def test_wm97_a_real_port_held_by_a_connected_client_is_bound_again_once_it_lets_go(
    pc, monkeypatch
):
    # 진짜 소켓과 진짜 `SO_EXCLUSIVEADDRUSE` — `pc` 의 가짜 독점 바인드는 되돌린다
    monkeypatch.undo()
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    first = server.RcmHTTPServer(("127.0.0.1", 0))
    port = first.server_address[1]
    first.socket.listen(5)
    client = socket.create_connection(("127.0.0.1", port))
    conn, _ = first.socket.accept()
    first.server_close()  # 서버는 죽었지만 연결된 쪽이 소켓을 쥐고 있다
    threading.Timer(1.0, lambda: (conn.close(), client.close())).start()
    began = time.monotonic()
    again = server.bind_server(("127.0.0.1", port), answers=lambda address: False)
    try:
        assert time.monotonic() - began < 15
        assert again.server_address[1] == port
    finally:
        again.server_close()


# ── 진짜 프로세스 ────────────────────────────────────────────────────────────


def real_config(tmp_path: Path) -> tuple[Path, int]:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        port = int(s.getsockname()[1])
    cfg = tmp_path / "server.toml"
    data = (tmp_path / "data").as_posix()
    cfg.write_text(
        f'[server]\nbind = "127.0.0.1"\nport = {port}\nadvertise = false\ndata_dir = "{data}"\n'
        '[[presets]]\nname = "ok"\nargv = ["cmd", "/c", "echo", "hi"]\n',
        encoding="utf-8",
    )
    return cfg, port


def start(cfg: Path, tmp_path: Path, name: str) -> subprocess.Popen:
    home = tmp_path / f"home-{name}"
    (home / "local").mkdir(parents=True, exist_ok=True)
    env = {
        **{k: v for k, v in os.environ.items() if not k.startswith("RCM_")},
        "PYTHONPATH": str(SRC),
        "PYTHONUTF8": "1",
        "HOME": str(home),
        "USERPROFILE": str(home),
        "LOCALAPPDATA": str(home / "local"),
    }
    return subprocess.Popen(
        [sys.executable, "-m", "remote_ci_monitor.cli", "serve", "--config", str(cfg)],
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
    )


def health(port: int) -> bytes | None:
    try:
        url = f"http://127.0.0.1:{port}/api/health"
        with urllib.request.urlopen(url, timeout=2) as reply:  # noqa: S310
            return bytes(reply.read())
    except OSError:
        return None


def wait_health(port: int, proc: subprocess.Popen, seconds: float = 40.0) -> None:
    deadline = time.monotonic() + seconds
    while time.monotonic() < deadline:
        if health(port) is not None:
            return
        assert proc.poll() is None, proc.communicate()
        time.sleep(0.2)
    raise AssertionError("the server did not come up")


def pids_with(marker: str) -> list[int]:
    """명령 줄에 `marker` 가 든 프로세스(Windows). 묻는 PowerShell 자신은 뺀다."""
    quoted = marker.replace("'", "''")
    script = (
        "Get-CimInstance Win32_Process | Where-Object { $_.CommandLine -and "
        f"$_.CommandLine.Contains('{quoted}') -and $_.ProcessId -ne $PID }} | "
        "ForEach-Object { $_.ProcessId }"
    )
    done = subprocess.run(
        ["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", script],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
    )
    return [int(word) for word in done.stdout.split() if word.isdigit()]


def kill_pids(pids: list[int]) -> None:
    for pid in pids:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"], capture_output=True, check=False, timeout=30
        )


def stop(proc: subprocess.Popen) -> None:
    """프로세스와 그것이 띄운 것을 모두 내린다 — 가상환경의 `python.exe` 는 진짜 파이썬을 자식으로
    띄우므로 `terminate()` 만으로는 자식이 남는다."""
    if proc.poll() is None:
        if sys.platform == "win32":
            subprocess.run(
                ["taskkill", "/PID", str(proc.pid), "/T", "/F"],
                capture_output=True,
                check=False,
                timeout=30,
            )
        else:
            proc.terminate()
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.wait(timeout=15)
    for pipe in (proc.stdout, proc.stderr):
        if pipe:
            pipe.close()


def refused_access() -> OSError:
    return OSError(
        errno.EACCES, "An attempt was made to access a socket in a way forbidden", None, 10013
    )


def test_wm97_a_port_that_stays_access_denied_keeps_the_real_reason(pc):
    # F8: WSAEACCES 가 끝까지 가면 「이미 사용 중」 이 아니다 — Windows 가 따로 잡아 둔 포트 범위일
    # 수 있다. 사람이 다음에 할 일(명령)을 말해 준다
    clock = Clock()

    def make(address):
        raise refused_access()

    with pytest.raises(OSError) as refused:
        server.bind_server(
            ("127.0.0.1", 8787),
            make=make,
            answers=lambda a: False,
            clock=clock.clock,
            sleep=clock.sleep,
        )
    text = str(refused.value)
    assert "already in use" not in text
    assert refused.value.errno == errno.EACCES
    assert "8787" in text and "netsh int ipv4 show excludedportrange protocol=tcp" in text
    assert 15.0 <= clock.now - 1000.0 <= 15.5  # 놓일 때까지 기다리는 것은 그대로다


def test_wm97_access_denied_with_an_rcm_answering_on_the_port_is_in_use(pc):
    clock = Clock()

    def make(address):
        raise refused_access()

    with pytest.raises(OSError, match="Address already in use"):
        server.bind_server(
            ("127.0.0.1", 8787),
            make=make,
            answers=lambda a: True,
            clock=clock.clock,
            sleep=clock.sleep,
        )
    assert clock.slept == []
