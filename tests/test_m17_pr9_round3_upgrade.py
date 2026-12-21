"""M17 PR9b 2라운드 B5 B6 B7 B8 B9 C4 — 올리기의 되돌리기 · 일지 · 토큰 · 큐 풀기 · 넘김.

`test_m17_pr9_upgrade.Fake` 를 쓴다. 바깥 세계만 가짜이고 `win_upgrade` 는 진짜다.
"""

from __future__ import annotations

import pytest

from m17_pr9_support import Crash
from remote_ci_monitor import win_upgrade
from remote_ci_monitor.core import install as ci
from test_m17_pr9_upgrade import NEW, OLD, Fake, go


def test_r2_c4_a_handover_in_flight_gives_the_queue_back_and_stops_wm69():
    world = Fake()
    world.handover = {"state": "draining"}
    res = go(world)
    assert res.code == 1, res.lines
    assert "end" not in world.events and "switch:1.2.0" not in world.events
    assert world.paused_by is None and world.journal is None and world.tokens == set()
    assert any("handover" in line for line in res.lines)


def test_r2_c4_a_server_without_the_handover_key_is_taken_as_none_wm69():
    world = Fake()  # 1.0.x 의 서버는 칸이 없다
    assert go(world).code == 0


def test_r2_c4_an_empty_handover_is_none_wm69():
    world = Fake()
    world.handover = None
    assert go(world).code == 0


def test_r2_c4_an_unreadable_handover_is_in_flight_wm69():
    world = Fake()
    world.handover = {"state": None, "error": "unreadable"}
    assert go(world).code == 1 and "end" not in world.events


def test_r2_b6_an_unreadable_journal_is_not_an_absent_one():
    world = Fake()
    world.journal_problem = "it is not a journal this rcm knows"
    res = go(world)
    assert res.code == 1 and world.events == []  # 아무것도 하지 않았다
    assert any("upgrade.json" in line for line in res.lines)


def test_r2_b7_a_queue_that_stays_paused_after_resume_keeps_the_journal():
    world = Fake()
    world.stuck_pause = True
    res = go(world)
    assert res.code == 1
    assert world.journal is not None  # 정리가 끝났다고 말하지 않는다
    assert any("paused" in line for line in res.lines)
    assert world.tokens == set()  # 토큰은 폐기했다


def test_r2_b7_a_token_that_cannot_be_revoked_stays_named_in_the_journal():
    world = Fake()
    failing = {"on": True}
    real_mint = world.mint

    def mint(build, name):
        if failing["on"]:
            world.revoke_fails.add(name)
        return real_mint(build, name)

    world.mint = mint
    res = go(world)
    assert res.code == 1
    assert world.journal is not None and world.journal.upgrade_tokens  # 다음 실행이 폐기한다
    world.revoke_fails.clear()
    failing["on"] = False
    assert go(world).code == 0
    assert world.journal is None and world.tokens == set()


def test_r2_b7_a_stop_asked_by_ctrl_c_with_a_stuck_queue_says_what_is_left():
    world = Fake()
    world.stuck_pause = True
    world.busy = [1]
    calls = {"n": 0}

    def sleep(seconds):
        calls["n"] += 1
        raise KeyboardInterrupt

    world.sleep = sleep
    res = go(world)
    assert res.code == 130 and world.journal is not None
    assert any("run this line again" in line for line in res.lines)


def test_r2_b9_a_refused_administrator_step_puts_the_old_service_back_wm58():
    world = Fake()
    world.fail_start = {NEW}
    world.refused = True
    real_start = world.start_version

    def start(version):
        if version == NEW:
            world.hit("before-start")
            world.note("start-refused")
            return False
        return real_start(version)

    world.start_version = start
    res = go(world)
    assert res.code == 1, res.lines
    assert "restart-old" in world.events and world.paused_by is None
    assert world.version == OLD and world.up
    assert "restore-db" not in world.events and world.restored == []
    assert any("not allowed" in line for line in res.lines)


def test_r2_b9_a_refusal_that_cannot_bring_the_old_service_back_says_how_wm58():
    world = Fake()
    world.refused = True
    world.old_back = False
    world.start_version = lambda version: False
    res = go(world)
    assert res.code == 1 and world.journal is not None
    assert any("schtasks /Run" in line for line in res.lines)


def test_r2_b5_a_restore_that_was_cut_off_is_finished_before_the_old_build_starts_wm59():
    world = Fake()
    world.fail_start = {NEW}
    world.bump = {NEW: HEADER_NEW}
    world.answer = "y"
    world.crash_at = None
    # 되돌리다 죽는다 — 머리글을 옛 판으로 쓰지 못한 채
    real = world.restore_db

    def broken(restore, mark):
        world.restored.append(restore.kept)
        raise Crash("restore")

    world.restore_db = broken
    with pytest.raises(Crash):
        go(world)
    assert world.journal is not None and world.journal.stage == "rolling-back"
    assert world.journal.restore is not None and world.journal.restore.stage != "restored"
    world.restore_db = real  # 일지가 되돌리던 것을 말한다 — 이어서 끝낸다
    res = go(world)
    assert res.code == 1 and "restore-db" in world.events
    assert world.events.index("restore-db") < world.events.index("start:1.1.0")


def test_r2_b5_the_old_build_is_not_started_on_a_database_that_is_not_the_old_version_wm59():
    world = Fake()
    world.fail_start = {NEW}
    world.bump = {NEW: HEADER_NEW}
    world.answer = "y"

    def restore(restore_, mark):
        world.restored.append(restore_.kept)
        return True  # 되돌렸다고 말하지만 머리글은 그대로다 — 믿지 않고 읽는다

    world.restore_db = restore
    res = go(world)
    assert res.code == 1
    assert "start:1.1.0" not in world.events
    assert any("old build is not started" in line for line in res.lines)


HEADER_NEW = 9


# ── 설치기 쪽: 일지가 있으면 복구로, 더 새 판이 깔려 있으면 거절(B6 B8) ──

from test_m17_pr9_installer import Fake as InstallerFake  # noqa: E402
from test_m17_pr9_installer import go as install_go  # noqa: E402


def test_r2_b6_a_pending_journal_dispatches_recovery_even_when_the_task_is_on_the_new_version():
    world = InstallerFake()
    world.lay.installed_version = "1.2.0"  # 일지가 `started` 에서 멈췄다 — 작업은 이미 새 판이다
    world.lay.upgrade_journal = "pending"
    world.upgrade_code = 0
    assert install_go(world) == 0, world.text
    assert world.count("drain") == 1  # 같은 판이어도 복구가 돈다


def test_r2_b6_an_unreadable_journal_goes_to_the_upgrade_which_refuses_it():
    world = InstallerFake()
    world.lay.installed_version = "1.2.0"
    world.lay.upgrade_journal = "unreadable"
    world.upgrade_code = 1
    assert install_go(world) == 1 and world.count("drain") == 1
    assert world.count("tools") == 0


def test_r2_b8_an_older_installer_does_not_redirect_a_newer_task_med20():
    world = InstallerFake()
    world.lay.version = "1.1.0"
    world.lay.installed_version = "1.2.0"
    assert install_go(world) == 1
    assert world.count("elevate") == 0 and world.count("drain") == 0
    assert world.count("migrate-venv") == 0 and world.count("version-folder") == 0
    assert "1.2.0" in world.text and "1.1.0" in world.text


def test_r2_b8_versions_are_compared_as_numbers_not_as_text_med20():
    world = InstallerFake()
    world.lay.version = "1.10.0"
    world.lay.installed_version = "1.9.0"
    assert install_go(world) == 0, world.text  # 1.10 은 1.9 보다 새 판이다


# ── 진짜 어댑터(`UpgradeWorld`)의 DB 되돌리기 · 일지 읽기 · 토큰 폐기(G1) ──

import os  # noqa: E402
from types import SimpleNamespace  # noqa: E402

from remote_ci_monitor import win_installer_real as real  # noqa: E402


def adapter(tmp_path, monkeypatch) -> real.UpgradeWorld:
    world = object.__new__(real.UpgradeWorld)
    world.outer = SimpleNamespace(root=tmp_path / "prog", say=lambda line: None)
    world.outer.root.mkdir()
    data = tmp_path / "data"
    (data / "backup").mkdir(parents=True)
    (data / "rcm.sqlite3").write_bytes(b"new database")
    (data / "backup" / "rcm.sqlite3.v5.bak").write_bytes(b"old database")
    world._db = lambda: data / "rcm.sqlite3"
    world.stop_task = lambda: None
    world.write_journal(ci.Journal(OLD, NEW, "rolling-back", [], 5))
    return world


def sqlite_bytes(path, version):
    import sqlite3

    conn = sqlite3.connect(path)
    try:
        conn.execute("create table t (x)")
        conn.execute(f"pragma user_version={version}")
        conn.commit()
    finally:
        conn.close()
    return path.read_bytes()


def real_adapter(tmp_path):
    world = adapter(tmp_path, None)
    data = tmp_path / "data"
    (data / "rcm.sqlite3").unlink()
    (data / "backup" / "rcm.sqlite3.v5.bak").unlink()
    old = sqlite_bytes(data / "backup" / "rcm.sqlite3.v5.bak", 5)
    new = sqlite_bytes(data / "rcm.sqlite3", 9)
    world.stop_task = lambda: True
    return world, data, old, new


def test_r2_b5_the_real_restore_is_staged_and_a_cut_off_one_is_finished_wm59(tmp_path, monkeypatch):
    world, data, old, new = real_adapter(tmp_path)
    db = data / "rcm.sqlite3"
    kept_name = "rcm.sqlite3.failed-1.2.0-x"
    marks: list[str] = []
    real_replace = os.replace
    calls = {"n": 0}

    def cut(src, dst):
        calls["n"] += 1
        if calls["n"] == 3:  # 사본을 만들고 쓰던 DB 를 옆으로 치운 뒤, 자리에 놓기 직전에 죽는다
            raise OSError("cut off")
        return real_replace(src, dst)

    monkeypatch.setattr(real.os, "replace", cut)
    restore = ci.Restore(kept_name, "begin")
    assert world.restore_db(restore, marks.append) is False
    monkeypatch.setattr(real.os, "replace", real_replace)
    kept = data / "backup" / kept_name
    assert kept.read_bytes() == new  # 쓰던 것은 지우지 않고 옆에 있다
    assert marks == ["staged", "displaced"]
    restore.stage = marks[-1]
    assert (
        world.restore_db(restore, marks.append) is True
    )  # 이어서 끝낸다 — 옆으로 치우기는 다시 하지 않는다
    assert db.read_bytes() == old and kept.read_bytes() == new
    assert marks[-1] == "restored"


def test_r2_b5_a_restore_never_overwrites_an_existing_kept_copy_wm59(tmp_path, monkeypatch):
    world, data, old, new = real_adapter(tmp_path)
    kept = data / "backup" / "rcm.sqlite3.failed-1.2.0-x"
    kept.write_bytes(b"an earlier kept copy")
    restore = ci.Restore("rcm.sqlite3.failed-1.2.0-x", "staged")
    assert world.restore_db(restore, lambda stage: None) is False
    assert kept.read_bytes() == b"an earlier kept copy"
    assert (data / "rcm.sqlite3").read_bytes() == new


def test_r2_b6_the_real_journal_reader_tells_absent_from_broken(tmp_path, monkeypatch):
    world = adapter(tmp_path, monkeypatch)
    path = world.outer.root / real.install.UPGRADE_JOURNAL
    assert world.read_journal() is not None
    path.write_text("{not json", encoding="utf-8")
    with pytest.raises(win_upgrade.JournalProblem):
        world.read_journal()
    path.unlink()
    assert world.read_journal() is None


def test_r2_b7_a_revoke_that_failed_is_reported_and_an_absent_name_is_done(tmp_path, monkeypatch):
    world = adapter(tmp_path, monkeypatch)
    outcomes = iter([(1, ""), (1, "")])
    errs = iter(["something broke", "no active token named 'x'"])

    def token(build, *words):
        world._token_err = next(errs)
        return next(outcomes)

    world._token = token
    assert world.revoke(OLD, "x") is False  # 못 폐기했다
    assert world.revoke(OLD, "x") is True  # 이미 없다 — 끝난 일이다


# ── A12 — 표시는 키가 실제로 쓰였을 때만 지운다 ──


def test_r2_a12_the_mark_stays_when_the_key_was_not_received_but_the_step_exited_0_wm167():
    world = InstallerFake()
    world.lay.admin_account = True
    world.wanted = True
    world.key_done = False  # 「받지 못했다 — 설치는 이어 간다」 로 끝난 승격
    assert install_go(world, role="worker", server="http://192.0.2.10:8787") == 0, world.text
    assert world.cleared == 0
    assert "ssh-admin-wanted" in world.text and "--apply-ssh-key" in world.text


def test_r2_a12_the_real_reader_sees_both_state_folders_wm167(tmp_path, monkeypatch):
    from remote_ci_monitor import leave_ssh_flag, paths

    for var in ("LOCALAPPDATA", "APPDATA", "HOME", "USERPROFILE", "XDG_STATE_HOME"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "local"))
    monkeypatch.setenv("HOME", str(tmp_path / "home"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path / "home"))
    monkeypatch.setenv("XDG_STATE_HOME", str(tmp_path / "xdg"))
    world = object.__new__(real.InstallerWorld)
    assert world.admin_wanted() is False
    other = paths.state_dir() / leave_ssh_flag.FLAG_NAME  # XDG 가 가리키는 다른 폴더의 표시
    other.parent.mkdir(parents=True, exist_ok=True)
    other.write_text("", encoding="utf-8")
    if other != leave_ssh_flag.flag_path():
        assert world.admin_wanted() is True
