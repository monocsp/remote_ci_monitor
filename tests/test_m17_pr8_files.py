"""M17 PR8 (F22) — 옛 메인 쪽 `handover.py` 의 비공개 쓰기는 Windows 에서 `chmod` 가 아니라
`winfiles` 로 한다. POSIX 의 0600 · 0700 은 Windows 에서 아무것도 지키지 않는다
(`docs/m17-workplan.md` §4.1 · §4.6, WM50 · WM51 의 파일 쪽).

가짜 Windows 는 `winapi.IS_WINDOWS` 를 켜고 `winfiles` 의 비공개 쓰기를 기록하는 대역으로 바꾼다
(어느 OS 에서나 돈다). `windows_only` 는 진짜 접근 목록을 읽는다. 모든 파일은 임시 폴더다.
"""

from __future__ import annotations

import os
import sys
from types import SimpleNamespace

import pytest

from remote_ci_monitor import handover, winapi, winfiles

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")


@pytest.fixture
def pc(monkeypatch) -> SimpleNamespace:
    """Windows 로 보이는 PC — 비공개 쓰기 · 폴더 · 바꾸기를 기록하고 보통 파일로 대신한다."""
    seen = SimpleNamespace(private=[], folders=[], chmods=[])
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    if sys.platform != "win32":
        # 다른 OS 의 호스트: 서버가 독점 바인드를 부르면 `OSError` 이므로 보통 바인드로 대신한다
        monkeypatch.setattr(winapi, "exclusive_bind", lambda sock: None)
        # 잠금도 `msvcrt` 가 없다 — 파일을 열고 fd 만 돌려주는 가짜(이 시험들은 러너 하나만 돈다)
        monkeypatch.setattr(
            winfiles, "try_lock", lambda path: os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        )
        monkeypatch.setattr(winfiles, "unlock", os.close)
        # 설정 잠금(`config_lock`)이 쓰는 `lock_attempt` 도 `_lock` 을 거쳐 `msvcrt` 를 부른다
        monkeypatch.setattr(
            winfiles, "_lock", lambda path: os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
        )

    def write_private(path, data, **kw):
        seen.private.append(str(path))
        with open(path, "wb") as f:
            f.write(data)

    def create_private(path):
        seen.private.append(str(path))
        return os.open(path, os.O_CREAT | os.O_EXCL | os.O_RDWR | getattr(os, "O_BINARY", 0))

    def make_private_folder(path):
        seen.folders.append(str(path))
        os.mkdir(path, 0o700)

    monkeypatch.setattr(winfiles, "write_private", write_private)
    monkeypatch.setattr(winfiles, "create_private", create_private)
    monkeypatch.setattr(winfiles, "make_private_folder", make_private_folder)
    if sys.platform != "win32":
        # 이미 있는 폴더가 비공개인지 읽는 길(B3)도 접근 목록 대신 모드로 대신한다
        def private_problem(target):
            mode = os.stat(target).st_mode & 0o777
            return None if mode & 0o077 == 0 else "other accounts can open it or own it: mode"

        monkeypatch.setattr(winfiles, "private_problem", private_problem)
    real_chmod = os.chmod

    def chmod(path, mode, **kw):
        seen.chmods.append((str(path), mode))
        real_chmod(path, mode, **kw)

    monkeypatch.setattr(os, "chmod", chmod)
    return seen


def test_wm50_a_private_write_on_windows_goes_through_winfiles(pc, tmp_path):  # F22
    target = tmp_path / "data" / "x.json"
    handover.write_private(target, b"{}")
    assert target.read_bytes() == b"{}"
    assert pc.private and pc.private[0].startswith(str(tmp_path))
    assert pc.chmods == []  # chmod 는 Windows 에서 아무것도 지키지 않는다


def test_wm50_the_json_write_and_an_overwrite_use_the_same_path(pc, tmp_path):
    target = tmp_path / "m.json"
    handover.write_json_private(target, {"a": 1})
    handover.write_json_private(target, {"a": 2})
    assert handover.read_json_file(target) == {"a": 2}
    assert len(pc.private) == 2 and pc.chmods == []


def test_wm50_the_marker_is_created_once_through_winfiles_and_the_second_write_loses(pc, tmp_path):
    assert handover.write_marker_new(tmp_path, {"id": "a1"}) is True
    assert handover.write_marker_new(tmp_path, {"id": "b2"}) is False
    assert handover.read_marker(tmp_path) == {"id": "a1"}  # 먼저 쓴 쪽이 이긴다
    assert pc.private and pc.chmods == []
    assert [p.name for p in tmp_path.iterdir()] == [handover.MARKER_FILE]  # 임시 파일 없음


def test_wm50_a_handover_folder_is_made_private_without_chmod(pc, tmp_path):
    folder = tmp_path / "handover" / "h1"
    handover.private_folder(folder)
    assert folder.is_dir() and pc.folders == [str(folder)] and pc.chmods == []
    handover.private_folder(folder)  # 다시 불러도 같은 결과다
    assert folder.is_dir()


def test_wm50_posix_keeps_chmod_and_the_link(monkeypatch, tmp_path):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    monkeypatch.setattr(winfiles, "write_private", lambda *a, **k: pytest.fail("winfiles"))
    monkeypatch.setattr(winfiles, "create_private", lambda *a, **k: pytest.fail("winfiles"))
    handover.write_private(tmp_path / "a", b"1")
    assert handover.write_marker_new(tmp_path, {"id": "z"}) is True
    handover.private_folder(tmp_path / "f")
    assert (tmp_path / "f").is_dir()


@windows_only
def test_wm50_real_the_files_are_private_to_this_account(tmp_path):
    handover.private_folder(tmp_path / "h")
    assert winfiles.private_problem(tmp_path / "h") is None
    handover.write_private(tmp_path / "h" / "secret", b"s")
    assert winfiles.private_problem(tmp_path / "h" / "secret") is None
    assert handover.write_marker_new(tmp_path / "h", {"id": "k"}) is True
    assert winfiles.private_problem(handover.marker_path(tmp_path / "h")) is None
    assert handover.write_marker_new(tmp_path / "h", {"id": "l"}) is False
    handover.update_marker(tmp_path / "h", became_sub_at=1)
    assert handover.read_marker(tmp_path / "h")["became_sub_at"] == 1
    assert winfiles.private_problem(handover.marker_path(tmp_path / "h")) is None


def test_wm53_the_target_port_check_on_windows_binds_exclusively(monkeypatch):
    """대상 점검이 고르는 포트가 비었는지는 독점으로 묶어 본다 — 다른 주소(127.0.0.1)에 묶인 서버도
    그 포트를 쥐고 있다(WM49 와 같은 규칙)."""
    import socket

    from remote_ci_monitor import become

    calls: list[str] = []

    class Probe:
        def setsockopt(self, *a):
            calls.append("exclusive")

        def bind(self, address):
            calls.append("bind")

        def close(self):
            calls.append("close")

    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "exclusive_bind", lambda s: s.setsockopt("x"))
    monkeypatch.setattr(socket, "socket", lambda *a, **k: Probe())
    assert become.port_is_free(8788) is True
    assert calls == ["exclusive", "bind", "close"]


@windows_only
def test_wm53_real_a_loopback_holder_makes_the_port_not_free():
    import socket

    from remote_ci_monitor import become

    holder = socket.socket()
    try:
        holder.bind(("127.0.0.1", 0))
        holder.listen()
        assert become.port_is_free(holder.getsockname()[1]) is False
    finally:
        holder.close()
