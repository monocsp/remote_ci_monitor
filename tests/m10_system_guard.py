"""M10 의 모든 시험 모듈이 쓰는 가드 `refuse_real_system`(`docs/m10-workplan.md` §7.1 머리).

시험이 이 컴퓨터의 진짜 서비스 관리자 · sudo · sshd · `~/.ssh` 에 닿지 못하게 한다.

1. `subprocess` 와 `os.exec*` 에 넘어간 argv 의 실행 파일 이름이 서비스 관리자 · 관리자 도구
   · 패키지 관리자이거나 `-G` 없는 `ssh` 면 시험을 실패시킨다. 시험이 주입한 실행기를 거치지
   않은 호출만 여기에 닿는다.
2. `127.0.0.1:22` · `::1:22` 연결을 실패로 만든다.
3. `HOME` · `XDG_*` · `Path.home()` 을 tmp 로 돌린다.
4. 시험 전에 진짜 홈의 `.ssh` 항목의 (mtime_ns, size, inode)를 적어 두고 시험 뒤 같은지 본다.
"""

from __future__ import annotations

import os
import pwd
import socket
import subprocess
from pathlib import Path

import pytest

FORBIDDEN = frozenset(
    {
        "launchctl",
        "systemctl",
        "sudo",
        "sshd",
        "systemsetup",
        "dseditgroup",
        "ufw",
        "firewall-cmd",
        "apt-get",
        "dnf",
        "zypper",
        "pacman",
    }
)


def refused(argv) -> str | None:
    """이 argv 가 진짜 시스템에 닿을 것이면 그 이름, 아니면 None."""
    if isinstance(argv, (str, bytes)):
        words = str(argv).split()
    else:
        words = [str(w) for w in argv]
    if not words:
        return None
    exe = os.path.basename(words[0])
    if exe in FORBIDDEN:
        return exe
    if exe == "ssh" and "-G" not in words:
        return exe
    return None


def _real_home() -> Path | None:
    try:
        return Path(pwd.getpwuid(os.getuid()).pw_dir)
    except (KeyError, OSError):
        return None


def _snapshot(folder: Path | None) -> dict[str, tuple[int, int, int]]:
    out: dict[str, tuple[int, int, int]] = {}
    if folder is None or not folder.is_dir():
        return out
    for entry in sorted(folder.iterdir()):
        try:
            st = entry.lstat()
        except OSError:
            continue
        out[entry.name] = (st.st_mtime_ns, st.st_size, st.st_ino)
    return out


@pytest.fixture(autouse=True)
def refuse_real_system(monkeypatch, tmp_path):
    real = _real_home()
    ssh_folder = None if real is None else real / ".ssh"
    before = _snapshot(ssh_folder)
    home = tmp_path / "_m10_home"
    home.mkdir()
    for key in ("XDG_CONFIG_HOME", "XDG_DATA_HOME", "XDG_STATE_HOME", "XDG_CACHE_HOME"):
        monkeypatch.setenv(key, str(home / ".xdg" / key.lower()))
    monkeypatch.setenv("HOME", str(home))
    monkeypatch.setattr(Path, "home", classmethod(lambda cls: home))
    from remote_ci_monitor import setup as account_setup

    monkeypatch.setattr(account_setup, "account_home", lambda: home)

    real_run, real_popen, real_exec = subprocess.run, subprocess.Popen, os.execvpe

    def check(argv) -> None:
        bad = refused(argv)
        if bad is not None:
            raise AssertionError(f"the test reached the real system: {bad} {argv!r}")

    def run(argv, *a, **kw):
        check(argv)
        return real_run(argv, *a, **kw)

    class Popen(real_popen):  # type: ignore[misc, valid-type]
        def __init__(self, argv, *a, **kw):
            check(argv)
            super().__init__(argv, *a, **kw)

    def execvpe(file, args, env):
        check(args)
        return real_exec(file, args, env)

    monkeypatch.setattr(subprocess, "run", run)
    monkeypatch.setattr(subprocess, "Popen", Popen)
    monkeypatch.setattr(os, "execvpe", execvpe)

    real_connect = socket.socket.connect

    def connect(self, address):
        if isinstance(address, tuple) and address[:2] in (("127.0.0.1", 22), ("::1", 22)):
            raise ConnectionRefusedError("the test reached port 22")
        return real_connect(self, address)

    monkeypatch.setattr(socket.socket, "connect", connect)
    yield home
    assert _snapshot(ssh_folder) == before, "the test changed the real ~/.ssh"
