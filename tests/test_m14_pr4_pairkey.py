"""M14 PR4 — 서버 신원 키 `pair.key` 가 Windows 에서 접근 목록(ACL)으로 비공개다
(`docs/m14-workplan.md` §4.1, F13, 결정 714). WM12 · WM13 · WM14.

`pc` 픽스처는 `winapi.IS_WINDOWS` 를 켜고 `winfiles` 의 진짜 API 부름 셋(`create_private` ·
`private_problem` · `private_fix`)을 가짜로 바꾼다. 어느 OS 에서나 돈다. `windows_only` 가 붙은
시험은 진짜 접근 목록 · 정션을 쓴다. 건드리는 것은 `tmp_path` 뿐이다.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from remote_ci_monitor import pairing, winapi, winfiles
from remote_ci_monitor.pairing import PAIR_KEY_BYTES, PAIR_KEY_FILE, PairKeyError

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
BINARY = getattr(os, "O_BINARY", 0)
ICACLS = 'icacls "{path}" /inheritance:r /grant:r "*S-1-5-21-1-2-3-1001:F"'


class Store:
    """짝지은 토큰이 없는 저장소 — `load_or_create_pair_key` 가 묻는 것만 있다."""

    def __init__(self, active: int = 0) -> None:
        self.active = active

    def active_paired_tokens(self) -> int:
        return self.active


@pytest.fixture
def pc(monkeypatch) -> SimpleNamespace:
    """Windows 로 보이는 PC. `problems` 에 까닭을 넣으면 `private_problem` 이 그것을 말한다."""
    seen = SimpleNamespace(created=[], looked_at=[], problem=None)
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)

    def create(path):
        seen.created.append(Path(path).name)
        return os.open(path, os.O_RDWR | os.O_CREAT | os.O_EXCL | BINARY, 0o600)

    def problem(target):
        seen.looked_at.append(type(target).__name__)
        return seen.problem

    monkeypatch.setattr(winfiles, "create_private", create)
    monkeypatch.setattr(winfiles, "private_problem", problem)
    monkeypatch.setattr(winfiles, "private_fix", lambda path: ICACLS.format(path=path))
    return seen


# ── WM12 처음 뜬 서버의 키 ────────────────────────────────────────────────────


def test_wm12_the_first_start_makes_the_key_with_the_private_acl_and_32_bytes(pc, tmp_path):
    key = pairing.load_or_create_pair_key(tmp_path, Store())
    assert len(key) == PAIR_KEY_BYTES
    assert (tmp_path / PAIR_KEY_FILE).read_bytes() == key
    # 키도 임시 파일도 `winfiles.create_private` 로 만들어졌다 — 모드 비트가 아니다
    assert len(pc.created) == 1 and pc.created[0].startswith(PAIR_KEY_FILE + ".tmp-")
    assert sorted(p.name for p in tmp_path.iterdir()) == [PAIR_KEY_FILE]


def test_wm12_the_key_is_looked_at_by_its_open_handle_before_it_is_read(pc, tmp_path):
    key = pairing.load_or_create_pair_key(tmp_path, Store())
    pc.looked_at.clear()
    assert pairing.read_pair_key(tmp_path / PAIR_KEY_FILE) == key
    assert pc.looked_at == ["int"]  # 연 파일의 fd 로 본다: 검사한 파일과 읽은 파일이 같다


@windows_only
def test_wm12_a_real_first_start_leaves_a_key_only_the_owner_system_and_admins_read(tmp_path):
    key = pairing.load_or_create_pair_key(tmp_path, Store())  # `pc` 없이: 진짜 API
    path = tmp_path / PAIR_KEY_FILE
    assert len(key) == PAIR_KEY_BYTES and path.stat().st_size == PAIR_KEY_BYTES
    assert winfiles.private_problem(path) is None
    assert pairing.read_pair_key(path) == key


# ── WM13 남에게 열린 키 ──────────────────────────────────────────────────────


def test_wm13_a_key_other_accounts_can_read_stops_serve_with_the_icacls_line(pc, tmp_path):
    key = pairing.load_or_create_pair_key(tmp_path, Store())
    path = tmp_path / PAIR_KEY_FILE
    pc.problem = "other accounts can open it or own it: S-1-1-0"
    with pytest.raises(PairKeyError) as stopped:
        pairing.load_or_create_pair_key(tmp_path, Store())
    said = str(stopped.value)
    assert "S-1-1-0" in said and ICACLS.format(path=path) in said
    assert path.read_bytes() == key  # 키를 쓰지 않았다
    assert sorted(p.name for p in tmp_path.iterdir()) == [PAIR_KEY_FILE]


def test_wm13_the_key_is_judged_even_when_its_mode_bits_look_private(pc, tmp_path):
    # WM13 의 단위 짝 — 변이 win-pair-key-acl-unchecked: 접근 목록을 안 보면 열린 키로 뜬다
    pairing.load_or_create_pair_key(tmp_path, Store())
    pc.problem = "its access list cannot be read (WinError 5)"
    with pytest.raises(PairKeyError, match="access list cannot be read"):
        pairing.read_pair_key(tmp_path / PAIR_KEY_FILE)


def test_wm13_a_wide_open_mode_is_not_a_windows_problem(pc, tmp_path):
    """Windows 의 모드 비트는 말이 없다: 접근 목록이 비공개면 0666 으로 보여도 읽는다."""
    key = pairing.load_or_create_pair_key(tmp_path, Store())
    path = tmp_path / PAIR_KEY_FILE
    path.chmod(0o666)
    assert pairing.read_pair_key(path) == key


def test_wm13_posix_still_checks_the_mode_bits_and_never_asks_the_access_list(
    monkeypatch, tmp_path
):
    """Windows 갈래가 POSIX 의 동작을 바꾸지 않는다(WM24)."""
    if sys.platform == "win32":
        pytest.skip("POSIX mode bits")
    called: list[object] = []
    monkeypatch.setattr(winfiles, "private_problem", lambda target: called.append(target))
    key = pairing.load_or_create_pair_key(tmp_path, Store())
    path = tmp_path / PAIR_KEY_FILE
    assert stat_mode(path) == 0o600 and pairing.read_pair_key(path) == key
    path.chmod(0o644)
    with pytest.raises(PairKeyError, match="mode is 0644"):
        pairing.read_pair_key(path)
    assert called == []


def stat_mode(path: Path) -> int:
    return os.stat(path).st_mode & 0o777


@windows_only
def test_wm13_a_real_key_everyone_can_read_stops_with_a_fix_line_and_is_not_rewritten(tmp_path):
    key = pairing.load_or_create_pair_key(tmp_path, Store())
    path = tmp_path / PAIR_KEY_FILE
    done = subprocess.run(
        ["icacls", str(path), "/grant", "*S-1-1-0:R"], capture_output=True, timeout=30
    )
    assert done.returncode == 0, done.stdout
    with pytest.raises(PairKeyError) as stopped:
        pairing.load_or_create_pair_key(tmp_path, Store())
    said = str(stopped.value)
    assert "S-1-1-0" in said and "icacls" in said, said
    assert path.read_bytes() == key
    assert sorted(p.name for p in tmp_path.iterdir()) == [PAIR_KEY_FILE]


# ── WM14 링크 · 정션 ─────────────────────────────────────────────────────────


def test_wm14_a_key_that_is_a_link_is_refused_and_not_followed(pc, monkeypatch, tmp_path):
    key = pairing.load_or_create_pair_key(tmp_path, Store())
    path = tmp_path / PAIR_KEY_FILE
    monkeypatch.setattr(winfiles, "is_reparse", lambda target: Path(target) == path)
    pc.looked_at.clear()
    with pytest.raises(PairKeyError, match="symbolic link or junction"):
        pairing.read_pair_key(path)
    with pytest.raises(PairKeyError, match="symbolic link or junction"):
        pairing.load_or_create_pair_key(tmp_path, Store())
    assert pc.looked_at == []  # 열지도 않았다
    assert path.read_bytes() == key


def test_wm14_a_missing_key_is_still_missing_and_not_a_link(pc, monkeypatch, tmp_path):
    # `winfiles.is_reparse` 는 볼 수 없는 경로를 링크로 센다 — 없는 키는 그 전에 걸러야 한다
    monkeypatch.setattr(winfiles, "is_reparse", lambda target: True)
    with pytest.raises(FileNotFoundError):
        pairing.read_pair_key(tmp_path / PAIR_KEY_FILE)


@windows_only
def test_wm14_a_real_junction_in_the_place_of_the_key_is_refused(tmp_path):
    target = tmp_path / "elsewhere"
    target.mkdir()
    place = tmp_path / PAIR_KEY_FILE
    done = subprocess.run(
        ["cmd", "/c", "mklink", "/J", str(place), str(target)], capture_output=True, timeout=30
    )
    assert done.returncode == 0, done.stdout
    with pytest.raises(PairKeyError, match="symbolic link or junction"):
        pairing.read_pair_key(place)
    with pytest.raises(PairKeyError, match="symbolic link or junction"):
        pairing.load_or_create_pair_key(tmp_path, Store())
    assert not any(tmp_path.glob(f"{PAIR_KEY_FILE}.tmp-*"))


def test_a_filesystem_without_hard_links_gets_a_windows_hint_not_a_posix_command(
    pc, tmp_path, monkeypatch
):
    # 1 차 검토 (b): `umask 077; head -c 32 /dev/urandom` 는 Windows 에서 돌지 않는다
    def no_links(src, dst):
        raise OSError(1, "Function not supported")

    monkeypatch.setattr(os, "link", no_links)
    with pytest.raises(PairKeyError) as refused:
        pairing.load_or_create_pair_key(tmp_path, Store())
    text = str(refused.value)
    assert "umask" not in text and "/dev/urandom" not in text and "head -c" not in text
    assert "NTFS" in text and "does not support hard links" in text


@pytest.mark.skipif(sys.platform == "win32", reason="POSIX file calls")
def test_a_posix_filesystem_without_hard_links_keeps_the_shell_hint(monkeypatch, tmp_path):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)

    def no_links(src, dst):
        raise OSError(1, "Function not supported")

    monkeypatch.setattr(os, "link", no_links)
    with pytest.raises(PairKeyError) as refused:
        pairing.load_or_create_pair_key(tmp_path, Store())
    assert "umask 077; head -c 32 /dev/urandom" in str(refused.value)
