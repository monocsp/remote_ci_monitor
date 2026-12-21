"""M17 PR9b — 검증 1라운드 고침 이어서(P2-3): 옮기기. 시험 이름은 검토 항목 번호와 WM 행을 단다
(`test_r2_h3_…_wm67`). 파일 옮기기 · 링크는 진짜 폴더이고, 바깥(작업 스케줄러 · 잠금 · 쉼)만 가짜다.
"""

# ruff: noqa: F811, F401

from __future__ import annotations

import json

import pytest

from m17_pr9_support import Crash, MoveWorld, W, make_link, tree
from remote_ci_monitor import paths, win_move
from test_m17_pr9_move import everything, marker, pc


def kinds(world: MoveWorld) -> list[str]:
    return [n.split(":")[0] for n in world.names()]


def touched_tasks(world: MoveWorld) -> bool:
    return any(k in ("disable", "end", "enable", "run", "retarget") for k in kinds(world))


# ── A3: 링크를 따라 쓰지 않는다 ──────────────────────────────────────────────


def test_r2_h3_a_link_in_the_old_tree_stops_the_move_before_anything_wm67(pc, tmp_path):
    victim = tmp_path / "victim"
    (pc.home / ".cache" / "rcm" / "follow.json").rename(tmp_path / "keep.json")
    (pc.home / ".cache" / "rcm").rmdir()
    (pc.home / ".cache").rmdir()
    make_link(pc.home / ".cache", victim)
    (victim / "rcm").mkdir()
    (victim / "rcm" / "follow.json").write_text("{}")
    world = MoveWorld()
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and out.moved == []
    assert any("link" in line for line in out.lines)
    assert marker(pc) is None and not world.renames and not touched_tasks(world)
    assert (victim / "rcm" / "follow.json").read_text() == "{}"


def test_r2_h3_a_link_under_the_new_root_is_never_moved_into_wm67(pc, tmp_path):
    victim = tmp_path / "victim"
    pc.root.mkdir(parents=True)
    make_link(pc.root / "config", victim)
    world = MoveWorld()
    out = win_move.run(pc.spec, world)
    assert out.code == 1
    assert tree(victim) == {} and not any(r[1].startswith(str(victim)) for r in world.renames)
    assert not touched_tasks(world) and marker(pc) is None


def test_r2_h3_the_root_itself_a_link_means_no_move_wm67(pc, tmp_path):
    victim = tmp_path / "victim"
    make_link(pc.root, victim)
    out = win_move.run(pc.spec, MoveWorld())
    assert out.code == 1 and any("link" in line for line in out.lines)
    assert tree(victim) == {}


def test_r2_h3_a_planted_temp_file_is_not_written_through_wm131(pc, tmp_path):
    pc.root.mkdir(parents=True)
    victim = tmp_path / "victim.txt"
    victim.write_text("keep")
    for name in (".moving.json.tmp", "..moving.json.tmp"):  # 옛 이름과 정해진 이름
        try:
            (pc.root / name).symlink_to(victim)
        except (OSError, NotImplementedError):
            pytest.skip("cannot plant a symlink here")
    out = win_move.run(pc.spec, MoveWorld())
    assert out.code == 0, out.lines
    assert victim.read_text() == "keep"


def test_r2_h3_the_finishing_note_is_not_written_through_a_planted_link_wm67(pc, tmp_path):
    victim = tmp_path / "victim.txt"
    victim.write_text("keep")
    try:
        (pc.home / ".config" / "rcm" / win_move.MOVED_NOTE).symlink_to(victim)
    except (OSError, NotImplementedError):
        pytest.skip("cannot plant a symlink here")
    out = win_move.run(pc.spec, MoveWorld())
    assert out.code == 0, out.lines
    assert victim.read_text() == "keep"
    assert (pc.home / ".config" / "rcm" / win_move.MOVED_NOTE).read_text().startswith("rcm moved")


# ── A4: 표지는 입력일 뿐이다 ─────────────────────────────────────────────────


def write_marker(pc, **doc):
    pc.root.mkdir(parents=True, exist_ok=True)
    base = {"v": 1, "phase": "moving", "tasks": {W: True}, "names": []}
    (pc.root / ".moving.json").write_text(json.dumps({**base, **doc}))


def test_r2_h4_a_marker_of_an_unknown_version_moves_nothing_wm141(pc):
    write_marker(pc, v=2, phase="waiting", names=["worker.toml"])
    world = MoveWorld()
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and not world.renames and not touched_tasks(world)
    assert paths._read_marker(pc.root) == "moving"  # 런타임도 믿지 않는다(막는다)


def test_r2_h4_a_marker_without_a_version_moves_nothing_wm141(pc):
    write_marker(pc, names=["worker.toml"])
    doc = json.loads((pc.root / ".moving.json").read_text())
    del doc["v"]
    (pc.root / ".moving.json").write_text(json.dumps(doc))
    world = MoveWorld()
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and not world.renames and not touched_tasks(world)


def test_r2_h4_an_enabling_marker_with_names_left_enables_nothing_wm116(pc):
    write_marker(pc, phase="enabling", names=["worker.toml"])
    world = MoveWorld()
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and not touched_tasks(world)


def test_r2_h4_enabling_while_a_planned_name_is_still_in_the_old_place_enables_nothing_wm116(
    pc,
):
    write_marker(pc, phase="enabling", names=[], planned=["worker.toml"])
    world = MoveWorld()
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and any("old place" in line for line in out.lines)
    assert not touched_tasks(world)
    assert (pc.home / ".config" / "rcm" / "worker.toml").exists()


@pytest.mark.parametrize("kind", ["problem", "standby"])
def test_r2_h15_a_task_that_is_not_rcms_is_not_touched_on_a_fresh_run_wm118(pc, kind):
    world = MoveWorld()
    world.checks[W] = (kind, "its program is cmd.exe")
    before = everything(pc)
    out = win_move.run(pc.spec, world)
    if kind == "problem":
        assert out.code == 1 and any("not what rcm registered" in line for line in out.lines)
        assert everything(pc) == before and marker(pc) is None
    else:  # 대기 작업은 이름만 같은 rcm 의 것이다 — 건드리지 않고 파일은 옮긴다
        assert out.code == 0
    assert not touched_tasks(world)
    assert world.tasks[W] == "Running"


def test_r2_h15_a_resumed_move_checks_the_task_before_it_enables_anything_wm116(pc):
    first = MoveWorld()
    first.crash_at = f"enable:{W}"
    with pytest.raises(Crash):
        win_move.run(pc.spec, first)
    assert marker(pc)["phase"] == "enabling"
    world = MoveWorld()
    world.tasks[W] = "Disabled"
    world.checks[W] = ("problem", "its arguments are not rcm's")
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and not touched_tasks(world) and marker(pc) is not None
    # 켜는 단계는 새 설정 경로만 읽어도 된다
    assert world.check_configs[W] == (pc.root / "config" / "worker.toml",)


def test_r2_h15_each_phase_may_read_only_its_own_config_paths_wm118(pc):
    old = pc.home / ".config" / "rcm" / "worker.toml"
    new = pc.root / "config" / "worker.toml"
    first = MoveWorld()
    first.crash_at = "locks"
    with pytest.raises(Crash):
        win_move.run(pc.spec, first)
    assert first.check_configs[W] == (old,)  # 기다리는 단계는 옛 자리만
    second = MoveWorld()
    second.tasks[W] = "Disabled"
    out = win_move.run(pc.spec, second)
    assert out.code == 0
    assert second.check_configs[W] == (old, new)  # 옮기는 단계는 다시 등록한 뒤 죽었을 수도 있다


# ── C1: 작업 단계가 최종 등록으로 켠다 ───────────────────────────────────────


def test_r2_med4_a_deferred_task_stays_off_until_the_task_step_and_finish_wm118(pc):
    world = MoveWorld()
    out = win_move.run(pc.spec, world, defer=(W,))
    assert out.code == 0 and out.deferred == [W]
    assert world.tasks[W] == "Disabled" and not [n for n in world.names() if n.startswith("run:")]
    assert marker(pc)["phase"] == "enabling"
    # 작업 단계가 최종 등록으로 켜고 시작한다
    world.tasks[W] = "Running"
    done = win_move.finish(pc.spec, world)
    assert done.code == 0 and marker(pc) is None


def test_r2_med4_finish_enables_and_starts_what_the_task_step_did_not_wm118(pc):
    world = MoveWorld()
    win_move.run(pc.spec, world, defer=(W,))
    done = win_move.finish(pc.spec, world)
    assert done.code == 0 and marker(pc) is None and world.tasks[W] == "Running"


def test_r2_med4_final_path_names_the_new_place_for_a_planned_name_wm118(pc):
    new = pc.root / "config" / "worker.toml"
    assert win_move.final_path(pc.spec, "worker.toml") == new
    assert win_move.final_path(pc.spec, "worker.toml", same_volume=False) == (
        pc.home / ".config" / "rcm" / "worker.toml"
    )
    win_move.run(pc.spec, MoveWorld())
    assert win_move.final_path(pc.spec, "worker.toml") == new  # 이미 옮겼다


# ── C2: 끄고 다시 보고 끝내고 읽는다 ─────────────────────────────────────────


def test_r2_h13_a_job_that_comes_in_while_the_task_is_disabled_is_waited_for_wm172(pc):
    world = MoveWorld()
    # 첫 확인은 쉼 · 끈 뒤 다시 보니 일이 들어왔다 · 기다린 뒤 쉼
    world.idles = [("idle", "idle"), ("busy", "idle"), ("idle", "idle")]
    out = win_move.run(pc.spec, world)
    assert out.code == 0, out.lines
    names = world.names()
    assert names.count(f"disable:{W}") == 2 and f"enable:{W}" in names
    first_disable = names.index(f"disable:{W}")
    assert names.index(f"enable:{W}") > first_disable
    assert names.index(f"end:{W}") > max(i for i, n in enumerate(names) if n == "idle")
    # 끝내기 앞의 마지막 일은 끈 뒤의 쉼 확인이다
    last_disable = len(names) - 1 - names[::-1].index(f"disable:{W}")
    assert "idle" in names[last_disable : names.index(f"end:{W}")]


def test_r2_h13_an_end_that_does_not_stop_the_task_stops_the_move_wm101(pc):
    world = MoveWorld()
    world.end_ignored = True
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and not world.renames
    assert any("still runs" in line for line in out.lines)
    assert marker(pc) is None  # 이번에 만든 표지는 되돌렸다


def test_r2_h13_a_task_that_starts_after_the_first_look_is_checked_before_it_is_ended_wm172(pc):
    first = MoveWorld()
    first.crash_at = "locks"  # 쉼 확인 · 끄기 · 끝내기를 마치고 잠금에서 죽는다
    with pytest.raises(Crash):
        win_move.run(pc.spec, first)
    world = MoveWorld()  # 다시 실행 사이에 스케줄러가 작업을 띄웠다(표지는 `moving`)
    world.idles = [("busy", "idle"), ("idle", "idle")]
    out = win_move.run(pc.spec, world)
    assert out.code == 0
    names = world.names()
    assert "idle" in names[: names.index(f"end:{W}")]  # 끝내기 전에 쉼을 물었다


# ── C3 · C4: 넘김 ────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("where", "name"),
    [
        (".local/share/rcm-worker", "handover-run.json"),
        (".local/share/rcm", "handover-in.json"),
        (".local/share/rcm", "handed-over.json"),
    ],
)
def test_r2_h14_a_handover_record_stops_the_move_before_the_task_is_touched_wm69(pc, where, name):
    folder = pc.home / where
    folder.mkdir(parents=True, exist_ok=True)
    (folder / name).write_text("{}")
    world = MoveWorld()
    before = everything(pc)
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and any(name in line for line in out.lines)
    assert everything(pc) == before and not touched_tasks(world) and marker(pc) is None


def test_r2_h14_a_handover_that_starts_while_waiting_for_the_locks_stops_the_move_wm69(pc):
    folder = pc.home / ".local" / "share" / "rcm-worker"

    def appears() -> None:
        (folder / "handover-run.json").write_text("{}")

    world = MoveWorld()
    world.at_locks.append(appears)
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and not world.renames
    assert world.tasks[W] == "Running" and marker(pc) is None  # 처음 실행이라 되돌렸다


def test_r2_h14_a_resumed_move_looks_for_a_handover_again_wm69(pc):
    first = MoveWorld()
    first.crash_at = "rename:worker.toml"
    with pytest.raises(Crash):
        win_move.run(pc.spec, first)
    (pc.home / ".local" / "share" / "rcm-worker" / "handover-run.json").write_text("{}")
    world = MoveWorld()
    world.tasks[W] = "Running"  # 다시 부팅한 스케줄러가 작업을 띄웠다 — 넘김 앞에서 끝내지 않는다
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and not world.renames and marker(pc) is not None
    assert not touched_tasks(world)


def test_r2_h14_the_record_names_are_the_ones_the_handover_code_writes():
    from remote_ci_monitor import become, handover

    assert win_move._WORKER_RECORDS == (become.RUN_FILE,)
    assert set(win_move._SERVER_RECORDS) == {handover.IN_FILE, handover.MARKER_FILE}


# ── C6: 켜고 시작한 것을 읽어 확인한다 ───────────────────────────────────────


def test_r2_med5_a_start_that_does_not_take_keeps_the_marker_and_says_so_wm174(pc):
    world = MoveWorld()
    world.run_refused = True
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and out.unfinished
    assert any("not running" in line for line in out.lines)
    assert marker(pc)["phase"] == "enabling"
    again = MoveWorld()
    again.tasks[W] = "Ready"
    done = win_move.run(pc.spec, again)
    assert done.code == 0 and marker(pc) is None and again.tasks[W] == "Running"


def test_r2_med5_a_give_back_that_fails_keeps_the_first_run_marker_wm117(pc):
    world = MoveWorld()
    world.lock_ok = False
    world.enable_fails = True
    out = win_move.run(pc.spec, world)
    assert out.code == 1
    assert marker(pc) is not None and out.unfinished
    assert any("could not be put back" in line or "marker stays" in line for line in out.lines)


def test_r2_med5_a_task_turned_on_but_still_off_is_not_success_wm174(pc):
    first = MoveWorld()
    first.crash_at = f"enable:{W}"
    with pytest.raises(Crash):
        win_move.run(pc.spec, first)

    class Stubborn(MoveWorld):
        def task_set_enabled(self, label, enabled):
            self.calls.append((f"enable:{label}" if enabled else f"disable:{label}",))

    world = Stubborn()
    world.tasks[W] = "Disabled"
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and marker(pc) is not None


# ── C1 · C5: 진짜 `InstallerWorld` 와 설치기의 순서 ──────────────────────────


@pytest.fixture
def real_world(tmp_path, monkeypatch):
    """진짜 `InstallerWorld` — 바깥(사용자 SID)만 가짜다. 폴더는 진짜 옛 배치다."""
    from m17_pr7_support import ME
    from m17_pr9_support import old_layout
    from remote_ci_monitor import win_installer, win_installer_real, winapi

    home = tmp_path / "Users" / "me"
    old_layout(home)
    local = home / "AppData" / "Local"
    local.mkdir(parents=True)
    (local / "Programs" / "rcm").mkdir(parents=True)
    for key in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(key, str(home))
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.delenv("XDG_CONFIG_HOME", raising=False)
    monkeypatch.setattr(winapi, "user_sid", lambda: ME)
    world = win_installer_real.InstallerWorld(win_installer.Args(role="worker"))
    return type("RW", (), {"world": world, "home": home, "local": local})


def test_r2_med4_the_requests_carry_the_config_path_after_the_move_wm118(real_world):
    facts = real_world.world.facts("worker")
    new = real_world.local / "rcm" / "config"
    assert facts.config == str(new / "worker.toml")
    (task,) = facts.tasks
    assert task.arguments[-1] == str(new / "worker.toml")
    (standby,) = facts.prepare
    assert standby.arguments[-1] == str(new / "server.toml")
    assert facts.move is not None and facts.move.local == str(real_world.local)


def test_r2_med4_a_name_that_stays_in_the_old_place_keeps_its_old_path_wm121(real_world):
    old_data = real_world.home / ".local" / "share" / "rcm-worker"
    text = f'server = "http://m:8787"\ndata_dir = "{old_data.as_posix()}"\n'
    (real_world.home / ".config" / "rcm" / "worker.toml").write_bytes(text.encode())
    facts = real_world.world.facts("worker")
    assert facts.config.endswith("worker.toml") and "rcm" in facts.config
    assert facts.config == str(real_world.local / "rcm" / "config" / "worker.toml")  # 설정은 옮긴다
    assert win_move.final_path(win_move.Spec(real_world.home, real_world.local), "rcm-worker") == (
        old_data
    )  # 설정이 가리키는 데이터 폴더는 그대로다


def test_r2_med3_the_recovery_request_is_a_move_and_nothing_else_wm182(real_world):
    from m17_pr7_support import ME

    req = real_world.world.recovery_request()
    assert req.move is not None and req.user_sid == ME
    assert not req.tasks and not req.sshd and not req.admin_key and req.port is None


def test_r2_med3_a_half_moved_pc_recovers_before_it_looks_for_a_main_or_pairs_wm182():
    from test_m17_pr9_installer import Fake, go

    world = Fake()
    world.found = ["http://192.0.2.10:8787"]
    world.lay.moving_phase = "moving"
    assert go(world) == 0, world.text
    first = world.events.index("recovery")
    for later in ("discover", "pair", "rcmw", "version-folder", "migrate-venv"):
        if later in world.events:
            assert first < world.events.index(later), later
    assert world.requests[0].move is not None and not world.requests[0].tasks


def test_r2_med3_a_recovery_that_fails_stops_the_installer_before_anything_else_wm182():
    from remote_ci_monitor import elevated
    from test_m17_pr9_installer import Fake, go

    world = Fake()
    world.lay.moving_phase = "moving"
    world.outcome = elevated.Outcome(1, ["the task is not rcm's"])
    assert go(world) == 1
    assert "discover" not in world.events and "pair" not in world.events
    assert "the task is not rcm's" in world.text and "run the Windows installer again" in world.text
