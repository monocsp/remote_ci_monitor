"""M17 PR9b — 검증 3라운드 고침(P2-6): 첫 sshd 설정과 키 만들기도 믿을 수 있는 `ssh` 폴더에서만
하고(HIGH-R3-6), 안전하지 않은 관리자 키 파일은 읽어 복사하지 않는다(HIGH-5)."""

# ruff: noqa: F811, F401

from __future__ import annotations

import subprocess

import pytest

from remote_ci_monitor import admin_key, win_real
from test_m17_pr9_round2_key import SimpleWorld, sec, ssh, the_key

USER_WRITES = "O:BAD:PAI(A;;FA;;;SY)(A;;FA;;;BA)(A;OICI;0x1301bf;;;BU)"


def sshd(monkeypatch):
    class Sys:
        def _ps(self, script):
            return ""

    monkeypatch.setattr(win_real.winapi, "system_folder", lambda: "C:/Windows")
    runs = []
    monkeypatch.setattr(subprocess, "run", lambda *a, **k: runs.append(a) or None)
    return win_real.Sshd(Sys()), runs


def test_r4_high_r3_6_the_default_config_is_not_written_into_a_folder_users_can_write(
    ssh, sec, monkeypatch
):
    sec.sddls[str(ssh)] = USER_WRITES
    world, _runs = sshd(monkeypatch)
    with pytest.raises(OSError):
        world.write("sshd_config", b"Port 22\n")
    assert not (ssh / "sshd_config").exists()


def test_r4_high_r3_6_host_keys_are_not_made_in_an_unsafe_folder(ssh, sec, monkeypatch):
    sec.sddls[str(ssh)] = USER_WRITES
    world, runs = sshd(monkeypatch)
    with pytest.raises(OSError):
        world.generate_host_keys()
    assert not runs  # ssh-keygen 을 부르지 않았다


def test_r4_high_r3_6_a_folder_that_is_a_link_gets_no_config_and_no_keys(ssh, sec, monkeypatch):
    monkeypatch.setattr(win_real, "_is_reparse", lambda path: path == ssh)
    world, runs = sshd(monkeypatch)
    with pytest.raises(OSError):
        world.write("sshd_config", b"x")
    with pytest.raises(OSError):
        world.generate_host_keys()
    assert not runs and not (ssh / "sshd_config").exists()


def test_r4_high_r3_6_a_trusted_folder_still_takes_the_default_config(ssh, sec, monkeypatch):
    world, _runs = sshd(monkeypatch)
    world.write("sshd_config", b"Port 22\n")
    assert (ssh / "sshd_config").read_bytes() == b"Port 22\n"


def test_r4_high_5_an_unsafe_existing_key_file_is_not_read_into_the_new_one(ssh, sec):
    path = ssh / "administrators_authorized_keys"
    path.write_bytes(b"ssh-ed25519 planted someone\n")
    sec.sddls[str(path)] = "O:S-1-5-21-1-2-3-1001D:(A;;FA;;;WD)"  # 사용자가 소유한 파일
    res = admin_key.apply(win_real.Keys(SimpleWorld()), the_key())
    assert not res.ok and not res.changed, res.lines
    assert path.read_bytes() == b"ssh-ed25519 planted someone\n"
