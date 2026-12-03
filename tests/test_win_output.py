"""Windows 의 출력 인코딩과 시간대 (docs/m5y-workplan.md §4.9, 결정 465 · 466).

한국어 Windows 의 파이프는 기본이 cp949 다. 그 코드 페이지에는 `—` 가 없어서 예전에는 명령이
`UnicodeEncodeError` 로 끝났다. 시험은 cp949 스트림을 끼워 어느 OS 에서나 돈다.
"""

from __future__ import annotations

import io
import json
import os
import subprocess
import sys
import zoneinfo
from datetime import timedelta, timezone, tzinfo
from pathlib import Path

import pytest

import remote_ci_monitor
from fake_rcm_http import FakeRcm
from remote_ci_monitor import __version__, cli, winapi
from remote_ci_monitor.core import render_text

SRC = Path(remote_ci_monitor.__file__).resolve().parents[1]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")

NAME = "빌드 — é ✓"
STATUS = {
    "schema_version": 1,
    "generated_at": "2026-12-03T00:30:00Z",
    "display_timezone": "Nowhere/Land",
    "server": {"version": __version__, "lanes": 1, "paused": {"by": NAME}},
    "workers": [],
    "lanes": [],
    "queue": [],
    "recent": [],
}


class Stream(io.TextIOWrapper):
    """cp949 파이프나 터미널."""

    def __init__(self, tty: bool) -> None:
        self.bytes = io.BytesIO()
        super().__init__(self.bytes, encoding="cp949", errors="strict", newline="\n")
        self.tty = tty

    def isatty(self) -> bool:
        return self.tty

    def written(self) -> bytes:
        self.flush()
        return self.bytes.getvalue()


@pytest.fixture
def server(monkeypatch, tmp_path):
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("HOME", str(tmp_path))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg"))
    for name in [n for n in os.environ if n.startswith("RCM_")]:
        monkeypatch.delenv(name)
    fake = FakeRcm()
    monkeypatch.setenv("RCM_SERVER", fake.url)
    fake.route("GET", "/api/status", STATUS)
    yield fake
    fake.close()


@pytest.fixture
def ansi(monkeypatch) -> list:
    """ANSI 를 켜 달라고 한 스트림. 진짜 콘솔은 건드리지 않는다."""
    asked: list = []
    monkeypatch.setattr(winapi, "enable_ansi", asked.append, raising=False)
    return asked


def streams(monkeypatch, tty: bool) -> tuple[Stream, Stream]:
    out, err = Stream(tty), Stream(tty)
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(sys, "stdout", out)
    monkeypatch.setattr(sys, "stderr", err)
    return out, err


def test_nw24_json_in_a_pipe_is_utf_8(server, monkeypatch, ansi):
    out, _ = streams(monkeypatch, tty=False)
    assert cli.main(["top", "--json"]) == 0
    assert json.loads(out.written().decode("utf-8")) == STATUS
    assert ansi == []


def test_nw24_json_on_a_terminal_is_utf_8_too(server, monkeypatch, ansi):
    out, _ = streams(monkeypatch, tty=True)
    assert cli.main(["top", "--json"]) == 0
    assert json.loads(out.written().decode("utf-8")) == STATUS


def test_the_json_of_doctor_on_a_terminal_is_utf_8_too(server, monkeypatch, ansi):
    """doctor 는 자기 문서를 스스로 찍는다. 코드 페이지로 나가면 `—` 가 말없이 `?` 가 된다."""
    from remote_ci_monitor import doctor

    out, _ = streams(monkeypatch, tty=True)

    def run(opts, ctx):
        doctor._emit(opts, ctx, {"detail": NAME})
        return 0, None

    monkeypatch.setattr(doctor, "run", run)
    cli.main(["doctor", "--role", "client", "--json"])
    assert json.loads(out.written().decode("utf-8")) == {"detail": NAME}


def test_nw66_a_pipe_gets_every_character(server, monkeypatch, ansi):
    out, err = streams(monkeypatch, tty=False)
    assert cli.main(["top"]) == 0
    assert NAME in out.written().decode("utf-8")
    assert err.written() == b""


def test_nw66_the_errors_of_a_pipe_are_utf_8_too(server, monkeypatch, ansi):
    _, err = streams(monkeypatch, tty=False)
    cli._windows_output()
    cli._err(NAME)
    assert err.written().decode("utf-8") == f"rcm: {NAME}\n"


def test_nw66_a_terminal_keeps_its_encoding_and_replaces_what_it_lacks(server, monkeypatch, ansi):
    out, _ = streams(monkeypatch, tty=True)
    monkeypatch.setattr(Stream, "fileno", lambda self: 7)
    assert cli.main(["top"]) == 0
    assert "빌드 ? ? ?" in out.written().decode("cp949")
    assert ansi == [7, 7]


def test_nw66_a_terminal_that_takes_no_ansi_still_prints(server, monkeypatch):
    def refuse(fd):
        raise OSError(6, "not a console")

    monkeypatch.setattr(winapi, "enable_ansi", refuse, raising=False)
    out, _ = streams(monkeypatch, tty=True)
    monkeypatch.setattr(Stream, "fileno", lambda self: 7)
    assert cli.main(["top"]) == 0
    assert out.written()


@pytest.mark.parametrize("stream", [None, io.StringIO()], ids=["no console", "replaced"])
def test_a_stream_that_cannot_change_is_left_alone(monkeypatch, stream):
    """`pythonw.exe` 의 stdout 은 None 이다."""
    monkeypatch.setattr(sys, "stdout", stream)
    monkeypatch.setattr(sys, "stderr", stream)
    cli._windows_output()


def test_other_systems_keep_their_streams(server, monkeypatch, ansi):
    out, _ = streams(monkeypatch, tty=False)
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    with pytest.raises(UnicodeEncodeError):
        cli.main(["top", "--json"])
    assert out.encoding == "cp949"


@windows_only
@pytest.mark.parametrize("flag", [[], ["--json"]], ids=["text", "json"])
def test_nw24_nw66_a_real_pipe_of_a_cp949_machine(server, flag):
    done = subprocess.run(
        [sys.executable, "-m", "remote_ci_monitor.cli", "top", *flag],
        env={**os.environ, "PYTHONPATH": str(SRC), "PYTHONIOENCODING": "cp949", "PYTHONUTF8": "0"},
        capture_output=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stderr
    assert NAME in done.stdout.decode("utf-8")


ANSI = """
import ctypes, msvcrt, os
from remote_ci_monitor import winapi
fd, mode = os.open("CONOUT$", os.O_RDWR), ctypes.c_uint32()
handle = ctypes.c_void_p(msvcrt.get_osfhandle(fd))
assert ctypes.windll.kernel32.SetConsoleMode(handle, 3)
winapi.enable_ansi(fd)
assert ctypes.windll.kernel32.GetConsoleMode(handle, ctypes.byref(mode))
print(mode.value)
"""


@windows_only
def test_a_real_console_follows_ansi_after_enable_ansi():
    """자기 콘솔(창 없음)에서 켠다. 시험을 도는 콘솔은 그대로다."""
    done = subprocess.run(
        [sys.executable, "-c", ANSI],
        env={**os.environ, "PYTHONPATH": str(SRC)},
        capture_output=True,
        text=True,
        timeout=60,
        creationflags=winapi.CREATE_NO_WINDOW,
    )
    assert done.stdout.strip() == "7", done.stderr


# ── NW26 시간대 ──────────────────────────────────────────────────────────────


@pytest.fixture
def local(monkeypatch):
    """이 컴퓨터의 시간대는 UTC+5 다. 어디서 돌려도 같다."""
    zone = timezone(timedelta(hours=5))
    monkeypatch.setattr(cli, "_local_tz", lambda: zone)
    return zone


def top(server, monkeypatch, zone: str | None) -> str:
    server.route("GET", "/api/status", {**STATUS, "display_timezone": zone})
    out, _ = streams(monkeypatch, tty=False)
    assert cli.main(["top"]) == 0
    return out.written().decode("utf-8").splitlines()[0]


def test_nw26_an_unknown_zone_is_the_local_time_and_says_so(server, monkeypatch, ansi, local):
    head = top(server, monkeypatch, "Nowhere/Land")
    assert "05:30" in head and " local" in head
    assert "Nowhere" not in head


def test_nw26_a_zone_this_pc_knows_keeps_its_name(server, monkeypatch, ansi, local):
    class Seoul(tzinfo):
        """tzdata 패키지를 깐 PC 의 `ZoneInfo("Asia/Seoul")`."""

        key = "Asia/Seoul"

        def utcoffset(self, when):
            return timedelta(hours=9)

        def dst(self, when):
            return timedelta(0)

    monkeypatch.setattr(zoneinfo, "ZoneInfo", lambda name: Seoul())
    head = top(server, monkeypatch, "Asia/Seoul")
    assert "09:30" in head and " Asia/Seoul" in head


def test_nw26_the_renderer_alone_does_not_fall_back_to_utc(monkeypatch):
    """`render` 를 시간대 없이 불러도 Windows 에서는 이 컴퓨터의 시각이다."""
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    assert render_text._tz_from({"display_timezone": "Nowhere/Land"}, None) is not None
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    assert render_text._tz_from({"display_timezone": "Nowhere/Land"}, None) is None


def test_nw26_other_systems_print_the_name_of_the_server(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    zone = timezone(timedelta(hours=5))
    assert "05:30 Nowhere/Land" in render_text.render(STATUS, tz=zone).splitlines()[0]
