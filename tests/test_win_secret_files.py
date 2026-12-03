"""Windows 의 비밀 파일: 설정의 토큰, 취소 토큰, 짝짓기 상태 (docs/m5y-workplan.md §4.6).

`windows` 픽스처를 쓰는 시험은 어느 OS 에서나 돈다. Windows 가 아니면 접근 목록과 잠금 자리에 가짜를
넣는다. `windows_only` 가 붙은 시험은 진짜 접근 목록과 프로세스를 쓰고 Windows 에서만 돈다. 건드리는
것은 `tmp_path` 와 스스로 띄운 프로세스뿐이다.
"""

from __future__ import annotations

import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import remote_ci_monitor
from remote_ci_monitor import config, winapi, winfiles
from remote_ci_monitor.config import ConfigError, load_client_config, load_worker_config
from remote_ci_monitor.core import winrules

SRC = Path(remote_ci_monitor.__file__).resolve().parents[1]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")

USERS = "S-1-5-32-545"
ME = "S-1-5-21-1-2-3-1001"
#: 짝짓기 비밀의 꼴만 맞춘 값. 앞 32 자가 짝짓기 상태 파일의 이름이다
PAIR_ID = "ab" * 16
PAIR_SECRET = PAIR_ID + ":" + "cd" * 32


def api_error(code: int) -> OSError:
    """Windows 가 내는 것과 같은 꼴의 오류. POSIX 의 `OSError` 에는 `winerror` 가 없어 붙인다."""
    error = PermissionError(13, "fake")
    error.winerror = code
    return error


class Clock:
    """손으로 미는 시계. `sleep` 이 시간을 민다."""

    def __init__(self) -> None:
        self.now = 100.0
        self.slept: list[float] = []

    def __call__(self) -> float:
        return self.now

    def sleep(self, seconds: float) -> None:
        self.slept.append(seconds)
        self.now += seconds


class RealWindows:
    """진짜 접근 목록."""

    def open_to_users(self, path: Path) -> None:
        subprocess.run(
            ["icacls", str(path), "/grant", f"*{USERS}:R"], check=True, capture_output=True
        )


class FakeWindows:
    """Windows 가 아닌 곳에서 Windows 가지를 돌린다. 파일마다 SDDL 글자를 들고 있다."""

    def __init__(self, monkeypatch: pytest.MonkeyPatch) -> None:
        self.sddl: dict[int, str] = {}
        self.locks: list[int] = []
        for name, value in {
            "IS_WINDOWS": True,
            "user_sid": lambda: ME,
            "full_sid": lambda text: {"BU": USERS}.get(text, text),
            "read_sddl": lambda target: self.sddl.get(
                os.stat(target).st_ino, winrules.private_sddl(ME)
            ),
            "create_file": self._create,
            "make_folder": lambda path, sddl: self._remember(path, sddl, os.mkdir(path)),
            "open_shared": lambda path: os.open(path, os.O_RDWR | os.O_CREAT),
        }.items():
            monkeypatch.setattr(winapi, name, value)
        monkeypatch.setattr(winfiles, "wait_lock", self._lock)
        monkeypatch.setattr(winfiles, "unlock", self._unlock)

    def open_to_users(self, path: Path) -> None:
        self.sddl[os.stat(path).st_ino] = f"O:{ME}D:(A;;FA;;;{ME})(A;;FR;;;BU)"

    def _remember(self, path, sddl: str, result):
        self.sddl[os.stat(path).st_ino] = sddl
        return result

    def _create(self, path, sddl: str) -> int:
        return self._remember(path, sddl, os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL))

    def _lock(self, path, *args, **kwargs) -> int:
        fd = winapi.open_shared(path)
        self.locks.append(fd)
        return fd

    def _unlock(self, fd: int) -> None:
        self.locks.remove(fd)
        os.close(fd)


@pytest.fixture
def windows(monkeypatch) -> RealWindows | FakeWindows:
    return RealWindows() if sys.platform == "win32" else FakeWindows(monkeypatch)


def unreadable(monkeypatch) -> None:
    """접근 목록을 물으면 거부된다."""

    def refuse(target):
        raise api_error(5)

    monkeypatch.setattr(winapi, "read_sddl", refuse)


def run_fix(text: str) -> None:
    """오류 문구가 안내한 `icacls` 줄을 그대로 돌린다."""
    line = re.search(r"icacls .*", text)
    assert line is not None, text
    subprocess.run(line[0], check=True, capture_output=True)


def run_python(code: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", code, *args],
        env={**os.environ, "PYTHONPATH": str(SRC)},
        capture_output=True,
        text=True,
        timeout=60,
    )


# ── 들여오기 ────────────────────────────────────────────────────────────────

IMPORT_PROBE = """
import ctypes, ctypes.wintypes, sys  # 이들이 스스로 여는 것은 세지 않는다
opened = []
sys.addaudithook(lambda event, args: opened.append(args) if event == "ctypes.dlopen" else None)
import remote_ci_monitor.config
import remote_ci_monitor.pair_state
import remote_ci_monitor.submissions
print("opened", len(opened))
"""


def test_the_modules_import_on_every_platform_and_open_no_dll():
    """Windows 에는 `fcntl` 도 `os.geteuid` 도 없다(F1)."""
    done = run_python(IMPORT_PROBE)
    assert (done.returncode, done.stdout.strip()) == (0, "opened 0"), done.stderr


# ── 설정 파일 ───────────────────────────────────────────────────────────────

SECRETS = [
    (load_worker_config, 'server = "http://192.0.2.10:8787"\ntoken = "a token"\n'),
    (load_worker_config, f'server = "http://192.0.2.10:8787"\npair_secret = "{PAIR_SECRET}"\n'),
    (load_client_config, 'server = "http://192.0.2.10:8787"\ntoken = "a token"\n'),
    (load_client_config, f'server = "http://192.0.2.10:8787"\npair_secret = "{PAIR_SECRET}"\n'),
]
secrets = pytest.mark.parametrize(
    ("load", "text"), SECRETS, ids=["worker-token", "worker-pair", "client-token", "client-pair"]
)


def config_file(folder: Path, text: str) -> Path:
    path = folder / "설정 파일.toml"
    path.write_text(text, encoding="utf-8")
    return path


@secrets
def test_a_private_config_with_a_secret_is_read(windows, tmp_path, load, text):
    """Windows 의 모드 비트는 늘 0666 이라 예전에는 늘 거절했다(F9)."""
    path = config_file(tmp_path, text)
    os.chmod(path, 0o644)
    cfg = load(path, environ={})
    assert cfg.token == "a token" or cfg.pair_secret == PAIR_SECRET


@secrets
def test_nw43_a_config_others_can_open_is_refused(windows, tmp_path, load, text):
    path = config_file(tmp_path, text)
    os.chmod(path, 0o600)
    windows.open_to_users(path)
    with pytest.raises(ConfigError) as refused:
        load(path, environ={})
    said = str(refused.value)
    assert said.startswith(f"{path}: contains a token but ") and USERS in said
    assert 'icacls "' in said and "chmod" not in said
    assert "a token" not in said.replace("contains a token", "") and PAIR_SECRET not in said


@secrets
def test_nw44_a_config_whose_access_list_cannot_be_read_is_refused(
    windows, tmp_path, monkeypatch, load, text
):
    path = config_file(tmp_path, text)
    os.chmod(path, 0o600)
    unreadable(monkeypatch)
    with pytest.raises(ConfigError, match=r"access list cannot be read \(WinError 5\).*icacls"):
        load(path, environ={})


def test_a_config_without_a_secret_may_be_open(windows, tmp_path):
    path = config_file(tmp_path, 'server = "http://192.0.2.10:8787"\n')
    windows.open_to_users(path)
    assert load_client_config(path, environ={}).server == "http://192.0.2.10:8787"
    assert load_worker_config(path, environ={}).server == "http://192.0.2.10:8787"


def refuse_opens(monkeypatch, times: int) -> list:
    """처음 `times` 번의 열기를 막는다. 누가 그 파일을 바꾸는 순간에 나는 오류다(winerror 없음)."""
    calls: list = []

    def opener(*args, **kwargs):
        calls.append(args)
        if len(calls) <= times:
            raise PermissionError(13, "Permission denied")
        return open(*args, **kwargs)

    monkeypatch.setattr(config, "open", opener, raising=False)
    return calls


def test_a_file_that_is_being_replaced_is_opened_again(windows, tmp_path, monkeypatch):
    path = tmp_path / "secret"
    path.write_bytes(b"one\r\ntwo\n")
    calls, clock = refuse_opens(monkeypatch, 3), Clock()
    assert config.read_private(path, clock=clock, sleep=clock.sleep) == b"one\r\ntwo\n"
    assert len(calls) == 4 and clock.slept == [winfiles.RETRY_STEP_SECONDS] * 3


def test_a_file_that_stays_closed_is_given_up_after_two_seconds(windows, tmp_path, monkeypatch):
    path = tmp_path / "secret"
    path.write_bytes(b"x")
    refuse_opens(monkeypatch, 10**6)
    clock = Clock()
    with pytest.raises(PermissionError):
        config.read_private(path, clock=clock, sleep=clock.sleep)
    assert 2.0 <= clock.now - 100.0 < 2.1


def test_an_open_secret_is_refused_at_once(windows, tmp_path):
    path = tmp_path / "secret"
    path.write_bytes(b"x")
    windows.open_to_users(path)
    clock = Clock()
    with pytest.raises(config.NotPrivateError) as refused:
        config.read_private(path, clock=clock, sleep=clock.sleep)
    assert clock.slept == [] and "icacls" in (refused.value.strerror or "")


# ── 여기부터 진짜 Windows ────────────────────────────────────────────────────


@windows_only
@secrets
def test_nw43_the_printed_line_lets_the_next_read_through(windows, tmp_path, load, text):
    path = config_file(tmp_path, text)
    windows.open_to_users(path)
    with pytest.raises(ConfigError) as refused:
        load(path, environ={})
    run_fix(str(refused.value))
    cfg = load(path, environ={})
    assert cfg.token == "a token" or cfg.pair_secret == PAIR_SECRET


@windows_only
def test_a_link_to_an_open_config_is_refused(windows, tmp_path):
    """링크와 가리키는 파일은 접근 목록이 따로다. 읽는 것은 가리키는 파일이다."""
    path = config_file(tmp_path, 'token = "a token"\n')
    windows.open_to_users(path)
    link = tmp_path / "client.toml"
    try:
        os.symlink(path, link)
    except OSError as e:
        pytest.skip(f"this account cannot make symbolic links ({e.winerror})")
    assert winfiles.private_problem(link) is None  # 링크 자신은 비공개다
    with pytest.raises(ConfigError, match=USERS) as refused:
        load_client_config(link, environ={})
    run_fix(str(refused.value))
    assert load_client_config(link, environ={}).token == "a token"
