"""Windows 의 비밀 파일: 설정의 토큰, 취소 토큰, 짝짓기 상태 (docs/m5y-workplan.md §4.6).

`windows` 픽스처를 쓰는 시험은 어느 OS 에서나 돈다. Windows 가 아니면 접근 목록과 잠금 자리에 가짜를
넣는다. `windows_only` 가 붙은 시험은 진짜 접근 목록과 프로세스를 쓰고 Windows 에서만 돈다. 건드리는
것은 `tmp_path` 와 스스로 띄운 프로세스뿐이다.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import threading
from pathlib import Path

import pytest

import remote_ci_monitor
from remote_ci_monitor import config, submissions, winapi, winfiles
from remote_ci_monitor.config import ConfigError, load_client_config, load_worker_config
from remote_ci_monitor.core import winrules
from remote_ci_monitor.pair_state import PairStateWriter, read_pair_state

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
        assert not self.locks, "진짜 잠금이면 여기서 끝없이 기다린다"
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


# ── 취소 토큰 ───────────────────────────────────────────────────────────────

SERVER = "http://192.0.2.10:8787"


def save(path: Path, job: int, **kw) -> None:
    submissions.remember(
        SERVER, job, f"s{job}", f"secret-{job}", role="cancel_job", path=path, **kw
    )


def saved(path: Path) -> list[int]:
    return [e["job_id"] for e in json.loads(path.read_text())]


def test_a_cancel_token_is_saved_found_and_forgotten(windows, tmp_path):
    path = tmp_path / "state" / "rcm" / "submissions.json"
    save(path, 1)
    save(path, 2)
    assert submissions.lookup(SERVER, 1, path=path) == "secret-1"
    assert submissions.refusal(path) is None
    assert submissions.forget(SERVER, "s1", path=path) is True
    assert submissions.lookup(SERVER, 1, path=path) is None and saved(path) == [2]
    assert {p.name for p in path.parent.iterdir()} == {path.name, path.name + ".lock"}
    assert winfiles.private_problem(path) is None
    assert winfiles.private_problem(path.parent) is None


def test_the_lock_is_held_from_the_read_to_the_write(windows, tmp_path, monkeypatch):
    path = tmp_path / "submissions.json"
    seen: list = []
    real_lock, real_unlock = winfiles.wait_lock, winfiles.unlock
    real_read, real_write = config.read_private, winfiles.write_private
    for module, name, real in (
        (winfiles, "wait_lock", real_lock),
        (winfiles, "unlock", real_unlock),
        (submissions, "read_private", real_read),
        (winfiles, "write_private", real_write),
    ):

        def call(*args, _name=name, _real=real):
            seen.append(_name)
            return _real(*args)

        monkeypatch.setattr(module, name, call)
    save(path, 1)
    assert seen == ["wait_lock", "read_private", "write_private", "unlock"]
    seen.clear()
    assert submissions.forget(SERVER, "s1", path=path) is True
    assert seen == ["wait_lock", "read_private", "write_private", "unlock"]


def test_the_lock_is_released_when_the_write_fails(windows, tmp_path, monkeypatch):
    path = tmp_path / "submissions.json"

    def full(*args):
        raise OSError(28, "No space left on device")

    with monkeypatch.context() as patch:
        patch.setattr(winfiles, "write_private", full)
        with pytest.raises(OSError, match="No space"):
            save(path, 1)
    save(path, 2)  # 잠금이 남았으면 여기서 멈춘다
    assert saved(path) == [2]


def refused_everywhere(path: Path, before: bytes) -> str:
    """읽기도 쓰기도 거절하고 저장된 항목은 그대로다. 안내한 문구를 준다."""
    assert submissions.lookup(SERVER, 1, path=path) is None
    assert submissions.find(SERVER, 1, path=path) is None
    assert submissions.forget(SERVER, "s1", path=path) is False
    with pytest.raises(OSError) as refused:
        save(path, 2)
    assert path.read_bytes() == before
    said = submissions.refusal(path)
    # `rcm run` 의 경고는 `strerror` 를 찍는다(`cli.py` 의 `remember` 를 부르는 곳)
    assert said is not None and said == refused.value.strerror
    assert "icacls" in said and "secret-1" not in said
    return said


def test_nw43_cancel_tokens_others_can_open_are_refused_and_kept(windows, tmp_path):
    path = tmp_path / "submissions.json"
    save(path, 1)
    windows.open_to_users(path)
    assert USERS in refused_everywhere(path, path.read_bytes())


def test_nw44_cancel_tokens_whose_access_list_cannot_be_read_are_refused(
    windows, tmp_path, monkeypatch
):
    path = tmp_path / "submissions.json"
    save(path, 1)
    unreadable(monkeypatch)
    assert "access list cannot be read" in refused_everywhere(path, path.read_bytes())


def test_a_state_file_that_is_missing_or_broken_is_started_again(windows, tmp_path):
    path = tmp_path / "submissions.json"
    assert submissions.lookup(SERVER, 1, path=path) is None and submissions.refusal(path) is None
    for broken in (b"{not json", b"\xff\xfe", b'{"a": 1}'):
        path.write_bytes(broken)
        assert submissions.lookup(SERVER, 1, path=path) is None
        save(path, 1)
        assert saved(path) == [1]


# ── 짝짓기 상태 ─────────────────────────────────────────────────────────────


def state_writer(data: Path, **kw) -> tuple[PairStateWriter, list[str]]:
    logs: list[str] = []
    return PairStateWriter(data, PAIR_ID, log=logs.append, pid=4242, **kw), logs


def state_file(data: Path) -> Path:
    return data / "pair-state" / f"{PAIR_ID}.json"


def test_nw46_the_pair_state_is_read_back_as_it_was_written(windows, tmp_path):
    data = tmp_path / "data"
    writer, logs = state_writer(data, process_start="win:133")
    writer.start(thread=False)
    writer.update(dialed="192.0.2.10:8787", registration="retrying", reason="hello_no_answer")
    writer.terminal("token_rejected")
    path = state_file(data)
    assert read_pair_state(data, PAIR_ID) == ("ok", writer.snapshot())
    assert b"\r" not in path.read_bytes() and logs == []
    assert [p.name for p in path.parent.iterdir()] == [path.name]
    # 다음 프로세스가 앞 프로세스의 종료 증거를 이어받는다
    after, logs = state_writer(data)
    after.start(thread=False)
    assert after.snapshot()["last_terminal"]["reason"] == "token_rejected" and logs == []


def test_nw46_line_ends_are_written_as_they_are(windows, tmp_path):
    """`O_BINARY` 없이 쓰면 Windows 가 줄 끝을 바꾼다(F10). 지금의 문서는 한 줄이라 따로 본다."""
    writer, _ = state_writer(tmp_path)
    writer._write_atomic(b"one\ntwo\n")
    assert state_file(tmp_path).read_bytes() == b"one\ntwo\n"


def test_nw12_the_pair_state_is_made_private(windows, tmp_path):
    writer, _ = state_writer(tmp_path)
    writer.write()
    for target in (state_file(tmp_path), state_file(tmp_path).parent):
        assert winapi.read_sddl(target).startswith(f"O:{winapi.user_sid()}D:P")
        assert winfiles.private_problem(target) is None


def test_a_pair_state_that_was_never_written_is_missing(windows, tmp_path):
    assert read_pair_state(tmp_path / "data", PAIR_ID) == ("missing", None)
    winfiles.make_private_folder(tmp_path / "pair-state")
    assert read_pair_state(tmp_path, PAIR_ID) == ("missing", None)


@pytest.mark.parametrize("which", ["file", "folder"])
def test_nw43_a_pair_state_others_can_open_is_not_read(windows, tmp_path, which):
    writer, logs = state_writer(tmp_path)
    writer.start(thread=False)
    assert read_pair_state(tmp_path, PAIR_ID)[0] == "ok"
    path = state_file(tmp_path)
    windows.open_to_users(path if which == "file" else path.parent)
    assert read_pair_state(tmp_path, PAIR_ID) == ("unreadable", None)


def test_nw44_a_pair_state_whose_access_list_cannot_be_read_is_not_read(
    windows, tmp_path, monkeypatch
):
    writer, logs = state_writer(tmp_path)
    writer.start(thread=False)
    before = state_file(tmp_path).read_bytes()
    unreadable(monkeypatch)
    assert read_pair_state(tmp_path, PAIR_ID) == ("unreadable", None)
    writer.write()
    assert state_file(tmp_path).read_bytes() == before
    assert len(logs) == 1 and "access list cannot be read (WinError 5)" in logs[0]


def test_an_open_state_folder_is_not_written_to_and_the_log_says_how_to_fix_it(windows, tmp_path):
    folder = tmp_path / "pair-state"
    winfiles.make_private_folder(folder)
    windows.open_to_users(folder)
    writer, logs = state_writer(tmp_path)
    writer.write()
    assert list(folder.iterdir()) == []
    assert len(logs) == 1 and USERS in logs[0] and f'icacls "{folder}"' in logs[0]


@pytest.mark.parametrize(
    "content", [b"{not json", b"[]", b'{"v": 1, "pair_id": "x"}', b" " * 65537]
)
def test_a_private_file_that_is_not_a_pair_state_is_not_read(windows, tmp_path, content):
    winfiles.make_private_folder(tmp_path / "pair-state")
    winfiles.write_private(state_file(tmp_path), content)
    assert read_pair_state(tmp_path, PAIR_ID) == ("unreadable", None)


def test_a_folder_in_the_place_of_the_pair_state_is_not_read(windows, tmp_path):
    winfiles.make_private_folder(tmp_path / "pair-state")
    winfiles.make_private_folder(state_file(tmp_path))
    assert read_pair_state(tmp_path, PAIR_ID) == ("unreadable", None)


@pytest.mark.parametrize("which", ["file", "folder"])
def test_a_pair_state_behind_a_link_is_neither_read_nor_written(
    windows, tmp_path, monkeypatch, which
):
    """정션은 `stat` 으로 보면 폴더라 `is_reparse` 에 묻는다. 진짜 정션은 아래에서 본다."""
    writer, logs = state_writer(tmp_path)
    writer.start(thread=False)
    path = state_file(tmp_path)
    link = path if which == "file" else path.parent
    real = winfiles.is_reparse
    monkeypatch.setattr(winfiles, "is_reparse", lambda p: Path(p) == link or real(p))
    assert read_pair_state(tmp_path, PAIR_ID) == ("unreadable", None)
    if which == "folder":
        before = path.read_bytes()
        writer.write()
        assert path.read_bytes() == before and "a link or not a folder" in logs[0]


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


def assert_only_me_and_the_system(target: Path) -> None:
    """나 · SYSTEM · Administrators 말고 허용 항목이 없고 물려받기가 끊겨 있다."""
    acl = winrules.parse_sddl(winapi.read_sddl(target))
    me = winapi.user_sid()
    assert acl.protected and acl.owner == me
    assert {winapi.full_sid(who) for who in acl.allowed} == {me, "S-1-5-18", "S-1-5-32-544"}


def open_folder(path: Path) -> Path:
    """Users 가 읽을 수 있고 안에 만드는 파일에도 물려주는 폴더."""
    path.mkdir(parents=True)
    grant = ["icacls", str(path), "/grant", f"*{USERS}:(OI)(CI)R"]
    subprocess.run(grant, check=True, capture_output=True)
    return path


@windows_only
def test_nw12_the_cancel_token_file_is_private_even_in_an_open_folder(tmp_path):
    path = open_folder(tmp_path / "open") / "submissions.json"
    save(path, 1)
    assert_only_me_and_the_system(path)
    save(path, 2)  # 바꾼 뒤에도
    assert_only_me_and_the_system(path)
    fresh = tmp_path / "state" / "rcm" / "submissions.json"
    save(fresh, 1)
    assert_only_me_and_the_system(fresh.parent)


@windows_only
def test_nw43_the_printed_line_lets_the_cancel_tokens_be_read_again(windows, tmp_path):
    path = tmp_path / "submissions.json"
    save(path, 1)
    windows.open_to_users(path)
    run_fix(refused_everywhere(path, path.read_bytes()))
    assert submissions.lookup(SERVER, 1, path=path) == "secret-1"
    save(path, 2)
    assert saved(path) == [1, 2]


SAVER = """
import sys
from pathlib import Path
from remote_ci_monitor import submissions
path, first = Path(sys.argv[1]), int(sys.argv[2])
print("ready", flush=True)
sys.stdin.readline()  # 둘이 함께 시작한다
for job in range(first, first + 25):
    submissions.remember("http://192.0.2.10:8787", job, f"s{job}", f"t{job}", role="r", path=path)
"""


@windows_only
def test_nw45_two_processes_saving_at_once_keep_every_entry(tmp_path):
    path = tmp_path / "submissions.json"
    savers = [
        subprocess.Popen(
            [sys.executable, "-c", SAVER, str(path), first],
            env={**os.environ, "PYTHONPATH": str(SRC)},
            stdin=subprocess.PIPE,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        for first in ("100", "200")
    ]
    try:
        for saver in savers:
            assert saver.stdout.readline() == "ready\n"
        for saver in savers:
            saver.stdin.write("go\n")
            saver.stdin.flush()
        for saver in savers:
            _, err = saver.communicate(timeout=60)
            assert saver.returncode == 0, err
    finally:
        for saver in savers:
            if saver.poll() is None:
                saver.kill()
                saver.communicate()
    assert sorted(saved(path)) == [*range(100, 125), *range(200, 225)]


@windows_only
def test_nw12_the_pair_state_lets_only_me_and_the_system_in(tmp_path):
    data = open_folder(tmp_path / "open")
    writer, logs = state_writer(data)
    writer.start(thread=False)
    writer.write()
    assert_only_me_and_the_system(state_file(data))
    assert_only_me_and_the_system(state_file(data).parent)
    assert logs == []


@windows_only
def test_nw43_the_icacls_line_lets_the_pair_state_be_read_again(windows, tmp_path):
    writer, logs = state_writer(tmp_path)
    writer.start(thread=False)
    path = state_file(tmp_path)
    windows.open_to_users(path)
    assert read_pair_state(tmp_path, PAIR_ID) == ("unreadable", None)
    run_fix(winfiles.private_fix(path))
    assert read_pair_state(tmp_path, PAIR_ID)[0] == "ok"
    windows.open_to_users(path.parent)
    writer.write()
    run_fix(logs[0])  # 워커의 로그가 안내한 줄
    assert read_pair_state(tmp_path, PAIR_ID)[0] == "ok"


@windows_only
def test_a_state_folder_that_is_a_junction_is_neither_read_nor_written(tmp_path):
    elsewhere, data = tmp_path / "elsewhere", tmp_path / "data"
    writer, _ = state_writer(elsewhere)
    writer.start(thread=False)
    before = state_file(elsewhere).read_bytes()
    data.mkdir()
    subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(data / "pair-state"), str(elsewhere / "pair-state")],
        check=True,
        capture_output=True,
    )
    assert read_pair_state(data, PAIR_ID) == ("unreadable", None)
    writer, logs = state_writer(data)
    writer.write()
    assert state_file(elsewhere).read_bytes() == before and "a link" in logs[0]


@windows_only
def test_a_reader_always_sees_a_whole_pair_state(tmp_path):
    """바꾸는 순간에는 열기가 막힌다. 그것을 「못 읽음」으로 답하면 멀쩡한 워커가 이상해 보인다."""
    writer, logs = state_writer(tmp_path)
    writer.start(thread=False)
    done = threading.Event()

    def write() -> None:
        try:
            for _ in range(100):
                writer.write()
        finally:
            done.set()

    thread = threading.Thread(target=write)
    thread.start()
    seen: set[str] = set()
    while not done.is_set():
        seen.add(read_pair_state(tmp_path, PAIR_ID)[0])
    thread.join()
    assert seen == {"ok"} and logs == []
