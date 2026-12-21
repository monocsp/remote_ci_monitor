"""M17 PR9b 4라운드 B5 B7 B8 B9 — 되돌리기의 이름 · 설정 한 곳과 깨끗한 환경 · 거꾸로 올리기 ·
승격 한 번.

앞 절반은 `test_m17_pr9_upgrade.Fake` 위에서 진짜 `win_upgrade` 가 돈다. 뒤 절반은 진짜
`win_installer_real.UpgradeWorld`(어댑터)가 진짜 파일 · 진짜 sqlite 머리글 위에서 돈다 — 바깥
세계(HTTP · 작업 스케줄러 · UAC)만 가짜다. 죽음은 보이는 일이 하나 일어난 **바로 뒤**, 일지를
고치기 전에 `Crash` 를 올려 흉내 낸다(P-e).
"""

from __future__ import annotations

import json
import os
import sqlite3
from types import SimpleNamespace

import pytest

from m17_pr9_support import Crash
from remote_ci_monitor import elevated, win_upgrade
from remote_ci_monitor import win_installer_real as real
from remote_ci_monitor.core import install as ci
from test_m17_pr9_upgrade import HEADER, NEW, OLD, Fake, go

KEPT = "rcm.sqlite3.failed-1.2.0-20261221T030000Z"
BUMPED = 9


# ── B5: 이름과 걸음이 일지에 있다 ──


def test_r4_b5_the_journal_text_carries_the_restore_names_and_stage_wm59():
    j = ci.Journal(OLD, NEW, "rolling-back", [], 5, restore=ci.Restore(KEPT, "staged"))
    again = ci.parse_journal(j.text())
    assert again is not None and again.restore == ci.Restore(KEPT, "staged")
    plain = ci.Journal(OLD, NEW, "started", [], 5)
    assert "restore" not in plain.text()  # 되돌리지 않는 올리기의 일지는 그대로다


@pytest.mark.parametrize(
    "restore",
    [
        {"kept": "..\\..\\evil", "stage": "begin"},
        {"kept": "backup/x", "stage": "begin"},
        {"kept": "rcm.sqlite3.failed-1.2.0-x", "stage": "unheard-of"},
        {"kept": 5, "stage": "begin"},
        "begin",
    ],
)
def test_r4_b5_a_journal_is_input_and_its_names_are_checked_wm59(restore):
    text = json.dumps(
        {
            "v": 1,
            "from": OLD,
            "to": NEW,
            "stage": "rolling-back",
            "upgrade_tokens": [],
            "db_user_version": 5,
            "restore": restore,
        }
    )
    assert ci.parse_journal(text) is None  # 믿을 수 없는 일지는 일지가 아니다 — 읽는 쪽이 멈춘다


def test_r4_b5_the_names_are_written_before_the_database_is_touched_wm59():
    world = Fake()
    world.fail_start = {NEW}
    world.bump = {NEW: BUMPED}
    world.answer = "y"
    seen: list[ci.Restore | None] = []
    real_restore = world.restore_db

    def restore(restore_, mark):
        seen.append(ci.Restore(restore_.kept, restore_.stage))
        return real_restore(restore_, mark)

    world.restore_db = restore
    assert go(world).code == 1
    assert seen == [ci.Restore(KEPT, "begin")]
    assert world.restored == [KEPT]


def test_r4_b5_a_resume_restores_from_the_names_in_the_journal_wm59():
    world = Fake()
    world.fail_start = {NEW}
    world.bump = {NEW: BUMPED}
    world.answer = "y"

    def dies(restore_, mark):
        mark("staged")  # 사본을 만들고 일지에 적은 뒤 죽는다
        raise Crash("restore")

    world.restore_db = dies
    with pytest.raises(Crash):
        go(world)
    assert world.journal is not None and world.journal.restore == ci.Restore(
        KEPT, "staged", held=True
    )
    # 다시 실행 — 이름은 일지에서 온다(묻지 않고, 새 이름을 짓지 않는다)
    world.asked.clear()
    seen: list[ci.Restore] = []

    def finish(restore_, mark):
        seen.append(ci.Restore(restore_.kept, restore_.stage))
        mark("restored")
        world.header = HEADER
        return True

    world.restore_db = finish
    res = go(world)
    assert res.code == 1 and seen == [ci.Restore(KEPT, "staged")] and world.asked == []


# ── B5: 진짜 어댑터 — 보이는 걸음마다 죽여 본다 ──


class Harness(real.UpgradeWorld):
    """진짜 파일 · 일지 · DB 머리글 읽기는 어댑터 그대로, 코디네이터와 작업 스케줄러만 가짜다."""

    def __init__(self, root, data) -> None:
        self.outer = SimpleNamespace(
            root=root, say=lambda line: None, sid="S-1", new_run_id=lambda: "r" * 32
        )
        self.config = root / "server.toml"
        self.previous, self.current = OLD, NEW
        self._data = data
        self.events: list[str] = []

    def _db(self):
        return self._data / "rcm.sqlite3"

    def stop_task(self) -> bool:
        self.events.append("stop")
        return True

    def hold_task(self) -> bool:  # 작업을 끄는 바깥 일 — P2-5 R3
        self.events.append("hold")
        return True

    def release_task(self) -> bool:
        self.events.append("release")
        return True

    def mint(self, build, name):
        return "s" * 20

    def revoke(self, build, name):
        return True

    def status(self, secret):
        return {"server": {"paused": None}}

    def resume(self, secret):
        pass

    def start_version(self, version):
        self.events.append(f"start:{version}")
        return True

    def wait_healthy(self, version):
        return True

    def log_tail(self):
        return ""


def sqlite_file(path, version: int, rows: int = 0) -> bytes:
    conn = sqlite3.connect(path)
    try:
        conn.execute("create table t (x)")
        for i in range(rows):
            conn.execute("insert into t values (?)", (i,))
        conn.execute(f"pragma user_version={version}")
        conn.commit()
    finally:
        conn.close()
    return path.read_bytes()


def tree_for_restore(tmp_path):
    data = tmp_path / "data"
    (data / "backup").mkdir(parents=True)
    root = tmp_path / "prog"
    root.mkdir()
    old = sqlite_file(data / "backup" / "rcm.sqlite3.v5.bak", 5, rows=3)
    new = sqlite_file(data / "rcm.sqlite3", BUMPED, rows=1)
    (data / "rcm.sqlite3-wal").write_bytes(b"")  # 빈 `-wal` 이라 머리글을 읽을 수 있다
    (data / "rcm.sqlite3-shm").write_bytes(b"shm of the new database")
    return root, data, old, new


def start_journal(world: Harness, stage: str = "begin") -> None:
    world.write_journal(
        ci.Journal(OLD, NEW, "rolling-back", [], 5, restore=ci.Restore(KEPT, stage))
    )


def counted_replaces(monkeypatch, *, crash_after: int | None):
    """`upgrade.json` 이 아닌 곳으로 가는 `os.replace` 를 센다 — `crash_after` 번째가 **끝난 바로
    뒤**(일지를 고치기 전에) 죽는다."""
    done = {"n": 0}
    real_replace = os.replace

    def counting(src, dst, *a, **kw):
        out = real_replace(src, dst, *a, **kw)
        if os.path.basename(str(dst)) != ci.UPGRADE_NAME:
            done["n"] += 1
            if crash_after is not None and done["n"] == crash_after:
                raise Crash(f"after replace {done['n']}")
        return out

    monkeypatch.setattr(os, "replace", counting)
    return done


def test_r4_b5_every_visible_step_of_the_restore_can_be_cut_and_resumed_wm59(tmp_path, monkeypatch):
    # 한 번 끝까지 돌려 보이는 걸음이 몇인지 센다
    root, data, old, new = tree_for_restore(tmp_path / "count")
    world = Harness(root, data)
    start_journal(world)
    done = counted_replaces(monkeypatch, crash_after=None)
    assert win_upgrade.run(world, from_=OLD, to=NEW).code == 1  # 옛 판으로 돌아갔다(종료 1)
    total = done["n"]
    assert total >= 5  # 사본 · 쓰던 DB · -wal · -shm · 자리에 놓기
    monkeypatch.undo()

    for k in range(1, total + 1):
        root, data, old, new = tree_for_restore(tmp_path / f"cut{k}")
        counted_replaces(monkeypatch, crash_after=k)
        first = Harness(root, data)
        start_journal(first)
        with pytest.raises(Crash):
            win_upgrade.run(first, from_=OLD, to=NEW)
        monkeypatch.undo()
        # 새 프로세스 — 일지와 파일만 남아 있다
        second = Harness(root, data)
        res = win_upgrade.run(second, from_=OLD, to=NEW)
        label = f"cut after step {k}: {res.lines}"
        assert res.code == 1, label
        assert (data / "rcm.sqlite3").read_bytes() == old, label  # 옛 DB 가 자리에 있다
        kept = data / "backup" / KEPT
        assert kept.read_bytes() == new, label  # 쓰던 DB 는 지우지 않고 옆에 있다
        assert (data / "backup" / (KEPT + "-shm")).read_bytes() == b"shm of the new database", label
        assert not (data / "rcm.sqlite3-shm").exists(), label  # 새 DB 의 곁파일이 옛 DB 옆에 없다
        assert not (data / "rcm.sqlite3-wal").exists(), label
        assert "start:1.1.0" in second.events, label
        assert second.read_journal() is None, label


def test_r4_b5_the_backup_is_checked_before_the_active_database_moves_wm59(tmp_path):
    root, data, old, new = tree_for_restore(tmp_path)
    (data / "backup" / "rcm.sqlite3.v5.bak").write_bytes(b"this is not a database at all")
    world = Harness(root, data)
    start_journal(world)
    res = win_upgrade.run(world, from_=OLD, to=NEW)
    assert res.code == 1
    assert (data / "rcm.sqlite3").read_bytes() == new  # 쓰던 DB 는 그 자리에 그대로다
    assert not (data / "backup" / KEPT).exists()
    assert "start:1.1.0" not in world.events  # 옛 빌드를 띄우지 않았다
    assert world.read_journal() is not None


def test_r4_b5_a_torn_copy_of_the_backup_is_found_before_the_active_database_moves_wm59(
    tmp_path, monkeypatch
):
    root, data, old, new = tree_for_restore(tmp_path)
    real_write = real.install._write_new

    def torn(path, content, mode):
        real_write(path, content, mode)
        with path.open("r+b") as fh:  # 쓴 사본이 끝에서 잘려 나갔다
            fh.truncate(len(content) - 1)

    monkeypatch.setattr(real.install, "_write_new", torn)
    world = Harness(root, data)
    start_journal(world)
    res = win_upgrade.run(world, from_=OLD, to=NEW)
    assert res.code == 1
    assert (data / "rcm.sqlite3").read_bytes() == new
    assert not (data / "backup" / KEPT).exists() and "start:1.1.0" not in world.events


def test_r4_b5_a_backup_of_another_version_is_not_put_back_wm59(tmp_path):
    root, data, old, new = tree_for_restore(tmp_path)
    sqlite_file(data / "backup" / "rcm.sqlite3.v5.bak.other", 7)
    (data / "backup" / "rcm.sqlite3.v5.bak").unlink()
    os.replace(data / "backup" / "rcm.sqlite3.v5.bak.other", data / "backup" / "rcm.sqlite3.v5.bak")
    world = Harness(root, data)
    start_journal(world)
    assert win_upgrade.run(world, from_=OLD, to=NEW).code == 1
    assert (data / "rcm.sqlite3").read_bytes() == new and "start:1.1.0" not in world.events


def test_r4_b5_an_existing_kept_copy_is_never_overwritten_on_a_resume_too_wm59(tmp_path):
    root, data, old, new = tree_for_restore(tmp_path)
    (data / "backup" / KEPT).write_bytes(b"an earlier kept copy")
    world = Harness(root, data)
    start_journal(world, "staged")
    res = win_upgrade.run(world, from_=OLD, to=NEW)
    assert res.code == 1
    assert (data / "backup" / KEPT).read_bytes() == b"an earlier kept copy"
    assert (data / "rcm.sqlite3").read_bytes() == new
    assert "start:1.1.0" not in world.events


# ── B7: 설정은 한 곳에서 풀고 환경은 깨끗하다 ──


def token_world(tmp_path):
    world = Harness(tmp_path / "prog", tmp_path / "data")
    world.outer.root.mkdir(exist_ok=True)
    world.config = tmp_path / "server.toml"
    return world


def test_r4_b7_the_token_command_gets_no_rcm_server_variables_wm56(tmp_path, monkeypatch):
    monkeypatch.setenv("RCM_SERVER_DATA_DIR", str(tmp_path / "somewhere-else"))
    monkeypatch.setenv("RCM_SERVER_PORT", "9")
    monkeypatch.setenv("PYTHONPATH", str(tmp_path / "evil"))
    world = token_world(tmp_path)
    world.outer.final_config = lambda name: tmp_path / "nowhere" / name
    captured: dict[str, object] = {}

    def run(argv, **kw):
        captured.update(kw)
        return SimpleNamespace(returncode=0, stdout="x" * 24 + "\n", stderr="")

    monkeypatch.setattr(real.subprocess, "run", run)
    code, _out = real.UpgradeWorld._token(world, OLD, "add", "n", "--admin")
    assert code == 0
    env = captured.get("env")
    assert isinstance(env, dict), "the token command must be given its own environment"
    assert not [k for k in env if k.upper().startswith("RCM_")]
    assert "PYTHONPATH" not in {k.upper() for k in env}


def test_r4_b7_the_server_task_follows_the_config_of_the_place_after_the_move_wm56(tmp_path):
    world = Harness(tmp_path / "prog", tmp_path / "data")
    sent: list[elevated.Request] = []
    final = tmp_path / "local" / "rcm" / "config" / "server.toml"
    world.outer.elevate = lambda request: sent.append(request) or elevated.Outcome(0)
    world.outer.final_config = lambda name: final
    world.request = elevated.Request(
        run_id="a" * 32, user_sid="S-1-5-21-1-2-3-1001", move=elevated.MoveSpec("C:\\h", "C:\\l")
    )
    world.config = tmp_path / "home" / ".config" / "rcm" / "server.toml"  # 옮기기 전의 자리
    assert real.UpgradeWorld.start_version(world, NEW) is True
    (spec,) = sent[0].tasks
    assert str(final) in spec.arguments and str(world.config) not in spec.arguments
    assert sent[0].move is not None  # 옮기기와 작업 바꾸기는 같은 요청이다


def test_r4_b7_the_rollback_registers_the_old_version_once_through_the_installer_wm58(tmp_path):
    world = Harness(tmp_path / "prog", tmp_path / "data")
    sent: list[elevated.Request] = []
    world.outer.elevate = lambda request: sent.append(request) or elevated.Outcome(0)
    world.outer.final_config = lambda name: world.config
    world.request = elevated.Request(run_id="a" * 32, user_sid="S-1-5-21-1-2-3-1001")
    assert real.UpgradeWorld.start_version(world, OLD) is True
    (spec,) = sent[0].tasks
    assert f"versions\\{OLD}" in spec.command.replace("/", "\\") and len(sent) == 1


# ── B8: 거꾸로 올리지 않는다 ──


def test_r4_b8_a_database_newer_than_the_target_is_never_migrated_backward_wm56():
    world = Fake()
    world.header = 12
    world.schema = 9  # 이 설치기의 판이 아는 DB 판
    res = go(world)
    assert res.code == 1, res.lines
    assert world.events == [] and world.journal is None  # 아무것도 하지 않았다
    assert any("newer" in line and "12" in line for line in res.lines)


def test_r4_b8_a_database_the_target_knows_goes_on_wm56():
    world = Fake()
    world.header = 9
    world.schema = 9
    assert go(world).code == 0


def test_r4_b8_an_unreadable_header_does_not_stop_a_running_server_upgrade_wm56():
    world = Fake()
    world.header = None  # 도는 서버의 -wal 때문에 머리글을 못 읽는다 — 새 판이 스스로 거절한다
    assert go(world).code == 0


def test_r4_b8_the_real_task_xml_names_the_installed_version_and_an_older_installer_refuses_wm56(
    tmp_path,
):
    from m17_pr7_support import ME
    from remote_ci_monitor import win_installer
    from remote_ci_monitor.core import setup as core
    from test_m17_pr9_installer import Fake as InstallerFake
    from test_m17_pr9_installer import go as install_go

    root = tmp_path / "Programs" / "rcm"
    python = real.version_python(root, "1.2.0")
    xml = core.task_xml(
        command=str(python),
        arguments=core.keeper_arguments(str(tmp_path / "server.toml"), "serve"),
        user=ME,
        label="com.remote-ci-monitor.server",
        role="server",
    )
    installed = real.installed_version_of(xml, root)
    assert installed == "1.2.0"
    world = InstallerFake()
    world.lay = win_installer.Layout(version="1.1.0", installed_version=installed)
    assert install_go(world) == 1
    assert world.count("elevate") == 0 and world.count("drain") == 0


# ── B9: 승격은 설치기의 한 번뿐이다 ──


class ElevatedStub:
    """`install.SYSTEM` 자리에 끼우는 가짜 — 승격 호출을 센다."""

    def __init__(self, states: list[str]) -> None:
        self.states, self.elevated, self.ran = list(states), 0, []

    def system_folder(self) -> str:
        return "C:\\Windows\\System32"

    def run(self, argv):
        self.ran.append(list(argv))
        return 0, ""

    def task_state(self, label):
        return self.states.pop(0) if len(self.states) > 1 else self.states[0]

    def sleep(self, seconds):
        pass

    def run_elevated(self, *a, **kw):
        self.elevated += 1
        return 0

    def elevate(self, *a, **kw):
        self.elevated += 1
        return elevated.Outcome(0)


def test_r4_b9_stopping_the_task_never_opens_a_second_administrator_prompt_wm92(monkeypatch):
    stub = ElevatedStub(["Running"])  # `/End` 뒤에도 돈다 — 승격이 필요한 작업
    monkeypatch.setattr(real.install, "SYSTEM", stub)
    world = object.__new__(real.UpgradeWorld)
    assert world.stop_task() is False  # 멈춘 것을 보지 못했다고 말한다
    assert stub.elevated == 0


def test_r4_b9_a_task_seen_stopped_is_a_yes_without_any_prompt_wm92(monkeypatch):
    stub = ElevatedStub(["Running", "Ready"])
    monkeypatch.setattr(real.install, "SYSTEM", stub)
    world = object.__new__(real.UpgradeWorld)
    assert world.stop_task() is True and stub.elevated == 0


def test_r4_b9_a_stop_that_was_not_seen_leaves_the_end_to_the_one_request_wm92():
    world = Fake()
    world.stop_ok = False
    res = go(world)
    assert res.code == 0, res.lines
    assert world.count("switch:1.2.0") == 1 and world.count("start:1.2.0") == 1
    assert any("administrator" in line for line in res.lines)


def test_r4_b9_a_new_version_that_fails_while_the_task_cannot_be_stopped_changes_no_database_wm59():
    world = Fake()
    world.fail_start = {NEW}
    world.bump = {NEW: BUMPED}
    world.answer = "y"
    stops = iter([True, False])  # 올리기 전의 멈춤은 됐고, 실패한 뒤의 멈춤은 안 된다
    real_stop = world.stop_task
    world.stop_task = lambda: next(stops) and real_stop()
    res = go(world)
    assert res.code == 1 and world.restored == [] and world.journal is not None
    assert any("schtasks /End" in line for line in res.lines)


def test_r4_b9_the_real_restore_asks_for_nothing_when_the_task_cannot_be_stopped_wm59(tmp_path):
    root, data, old, new = tree_for_restore(tmp_path)
    world = Harness(root, data)
    world.stop_task = lambda: False
    start_journal(world)
    res = win_upgrade.run(world, from_=OLD, to=NEW)
    assert res.code == 1
    assert (data / "rcm.sqlite3").read_bytes() == new and not (data / "backup" / KEPT).exists()


# ── B7: HTTP 는 프록시를 거치지 않고 리디렉트를 따르지 않는다 ──


def test_r4_b7_the_admin_token_goes_to_the_coordinator_without_a_proxy_or_a_redirect_wm56(
    monkeypatch,
):
    import remote_ci_monitor.client as client_module

    monkeypatch.setenv("http_proxy", "http://127.0.0.1:1")
    monkeypatch.delenv("NO_PROXY", raising=False)
    monkeypatch.delenv("no_proxy", raising=False)
    seen: dict[str, object] = {}

    class FakeClient:
        def __init__(self, url, secret, *, timeout, follow_redirects=True):
            seen["follow"] = follow_redirects

        def status(self):
            seen["no_proxy"] = os.environ.get("NO_PROXY")
            return {"server": {}}

    monkeypatch.setattr(client_module, "Client", FakeClient)
    api = object.__new__(real.LocalApi)
    api.url = "http://127.0.0.1:8787"
    assert api.status("secret") == {"server": {}}
    assert seen == {"follow": False, "no_proxy": "*"}
    assert "NO_PROXY" not in os.environ  # 부른 뒤에는 원래대로다


def test_r4_b7_the_database_is_read_without_the_server_variables_of_this_window_wm56(
    tmp_path, monkeypatch
):
    config = tmp_path / "server.toml"
    config.write_text(
        '[server]\nbind = "127.0.0.1"\nport = 8787\n'
        'data_dir = "' + str(tmp_path / "real-data").replace("\\", "/") + '"\n',
        encoding="utf-8",
    )
    monkeypatch.setenv("RCM_SERVER_DATA_DIR", str(tmp_path / "other-data"))
    world = object.__new__(real.UpgradeWorld)
    world.config = config
    world.outer = SimpleNamespace(final_config=lambda name: tmp_path / "nowhere" / name)
    assert world._db() == tmp_path / "real-data" / "rcm.sqlite3"


def test_r4_b8_the_real_layout_reads_the_newer_task_and_the_older_installer_stops_wm56(
    tmp_path, monkeypatch
):
    """진짜 `InstallerWorld.layout()` 가 진짜 작업 XML 에서 깔린 판을 읽고, 옛 설치기는 아무것도
    하지 않고 멈춘다."""
    from m17_pr7_support import ME
    from remote_ci_monitor import win_installer
    from remote_ci_monitor.core import setup as core

    root = tmp_path / "Programs" / "rcm"
    xml = core.task_xml(
        command=str(real.version_python(root, "1.2.0")),
        arguments=core.keeper_arguments(str(tmp_path / "server.toml"), "serve"),
        user=ME,
        label="com.remote-ci-monitor.server",
        role="server",
    )

    class Boundary(real.InstallerWorld):
        def __init__(self):  # 진짜 `layout` 만 쓴다 — 바깥 세계는 부르지 않는다
            self.root = root
            self.home = tmp_path / "home"
            self.environ = {"LOCALAPPDATA": str(tmp_path / "local")}
            self.net = SimpleNamespace(task_xml=lambda label: xml)
            self.said: list[str] = []
            self.elevations = 0

        def is_admin(self):
            return False

        def take_lock(self):
            return True

        def release_lock(self):
            pass

        def say(self, line):
            self.said.append(line)

        def elevate(self, request):
            self.elevations += 1
            return elevated.Outcome(0)

        def upgrade(self, request, previous, current):
            self.elevations += 1
            return 0

    monkeypatch.setattr(real, "__version__", "1.1.0")
    monkeypatch.setattr(real.paths, "moving_state", lambda environ=None: "none")
    monkeypatch.setattr(real.paths, "new_root", lambda environ=None: None)
    monkeypatch.setattr(real.winapi, "is_admin_member", lambda: False)
    world = Boundary()
    layout = world.layout()
    assert layout.installed_version == "1.2.0" and layout.version == "1.1.0"
    assert win_installer.run(win_installer.Args(role="coordinator"), world) == 1
    assert world.elevations == 0 and any("older" in line for line in world.said)
