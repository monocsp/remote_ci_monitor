"""M17 PR9 — 설치기의 파일 옮기기(`docs/m17-workplan.md` §4.9 의 0~8, 결정 770 · 782).

옮기기는 가짜 세계(`MoveWorld`) 위에서 어느 OS 에서나 돈다. 파일 옮기기만 진짜(`tmp_path`)다.
죽는 것(`Crash`)은 `BaseException` 이라 아무도 삼키지 못한다.
"""

from __future__ import annotations

import json

import pytest

from m17_pr9_support import Crash, MoveWorld, S, W, old_layout, tree
from remote_ci_monitor import paths, win_move


@pytest.fixture
def pc(tmp_path):
    home, local = tmp_path / "home", tmp_path / "local"
    home.mkdir()
    local.mkdir()
    old_layout(home)
    spec = win_move.Spec(home=home, local=local)
    root = local / "rcm"
    return type("PC", (), {"home": home, "local": local, "spec": spec, "root": root})


def marker(pc) -> dict | None:
    path = pc.root / ".moving.json"
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else None


def everything(pc) -> dict[str, bytes]:
    return {**tree(pc.home), **tree(pc.local)}


def payload(pc) -> dict[str, bytes]:
    """옮기기가 지키는 파일의 내용 — 안내 파일과 표지는 뺀다."""
    return {
        k: v
        for k, v in everything(pc).items()
        if not k.endswith((win_move.MOVED_NOTE, ".moving.json"))
    }


def contents(pc) -> set[bytes]:
    return set(payload(pc).values())


NEW = {
    "config/worker.toml",
    "worker/jobs/a.txt",
    "worker/token",
    "state/submissions.json",
    "cache/follow.json",
    "logs/worker.log",
}


def new_files(pc) -> set[str]:
    return set(tree(pc.root))


# ── 한 번에 끝까지 ───────────────────────────────────────────────────────────


def test_wm67_every_name_moves_to_the_new_place_and_the_old_place_keeps_only_a_note(pc):
    world = MoveWorld()
    before = contents(pc)
    out = win_move.run(pc.spec, world)
    assert out.code == 0, out.lines
    assert NEW <= new_files(pc)
    assert "worker/worker.log" not in new_files(pc)  # 로그는 로그 자리로 간다
    assert contents(pc) == before  # 잃은 파일 0, 바이트 그대로
    assert tree(pc.home) == {
        ".config/rcm/" + win_move.MOVED_NOTE: tree(pc.home)[".config/rcm/" + win_move.MOVED_NOTE]
    }
    assert marker(pc) is None
    assert world.tasks[W] == "Running"  # 1 에 적은 상태(돌고 있었다)로 돌아왔다
    assert world.retargeted[W].endswith("config\\worker.toml") or world.retargeted[W].endswith(
        "config/worker.toml"
    )


def test_wm131_the_marker_is_there_before_the_first_rename(pc):
    world = MoveWorld()
    seen = []
    world.at_rename.append(lambda: seen.append(marker(pc)))
    win_move.run(pc.spec, world)
    assert seen and all(m is not None and m["phase"] == "moving" for m in seen)
    assert seen[0]["tasks"] == {W: True}  # 1 에서 적은 켜짐 · 꺼짐


def test_wm118_the_task_is_registered_while_disabled_and_nothing_starts_it_before_the_end(pc):
    world = MoveWorld()
    win_move.run(pc.spec, world)
    names = world.names()
    first_start = min(i for i, n in enumerate(names) if n.startswith(("run:", "enable:")))
    assert names.index(f"retarget:{W}") < first_start
    assert names.index(f"disable:{W}") < names.index(f"end:{W}") < names.index("locks")


def test_wm150_a_name_only_in_the_new_place_is_taken_as_moved_one_in_neither_is_none(pc):
    (pc.root / "config").mkdir(parents=True)
    (pc.home / ".cache" / "rcm" / "follow.json").rename(pc.root / "follow-new.json")
    (pc.root / "cache").mkdir()
    (pc.root / "follow-new.json").rename(pc.root / "cache" / "follow.json")
    world = MoveWorld()
    out = win_move.run(pc.spec, world)
    assert out.code == 0, out.lines
    assert "follow.json" not in out.moved
    assert (pc.root / "cache" / "follow.json").exists()


def test_wm150_a_name_in_both_places_stops_the_run_and_names_them(pc):
    world = MoveWorld()
    win_move.run(pc.spec, world)  # 한 번 끝까지
    old_layout_again = pc.home / ".config" / "rcm"
    old_layout_again.mkdir(parents=True, exist_ok=True)
    (old_layout_again / "worker.toml").write_text("again")
    world = MoveWorld()
    # 표지가 있는 이어 하기에서 둘 다 있다 — 멈추고 둘을 말한다
    pc.root.mkdir(parents=True, exist_ok=True)
    (pc.root / ".moving.json").write_text(
        json.dumps({"v": 1, "phase": "moving", "tasks": {W: True}, "names": ["worker.toml"]})
    )
    out = win_move.run(pc.spec, world)
    assert out.code == 1
    text = " ".join(out.lines)
    assert "worker.toml" in text and str(old_layout_again) in text
    assert (pc.root / "config" / "worker.toml").exists() and old_layout_again.joinpath(
        "worker.toml"
    ).read_text() == "again"
    assert marker(pc) is not None and world.tasks[W] == "Disabled"


# ── 미리 보기(0) ─────────────────────────────────────────────────────────────


def test_wm120_other_volumes_move_nothing_and_leave_the_task_as_it_is(pc):
    world = MoveWorld()
    world.volumes_same = False
    before = everything(pc)
    out = win_move.run(pc.spec, world)
    assert out.code == 0 and out.skipped and out.moved == []
    assert any("volume" in line for line in out.lines)
    assert everything(pc) == before and marker(pc) is None
    assert world.tasks[W] == "Running"
    assert not [n for n in world.names() if n.split(":")[0] in ("disable", "end", "run")]


def test_wm121_a_path_in_the_config_that_points_into_the_old_root_stays_and_is_named(pc):
    old_data = pc.home / ".local" / "share" / "rcm-worker"
    text = f'server = "http://m:8787"\ndata_dir = "{old_data.as_posix()}"\n'
    (pc.home / ".config" / "rcm" / "worker.toml").write_bytes(text.encode())
    world = MoveWorld()
    out = win_move.run(pc.spec, world)
    assert out.code == 0, out.lines
    assert (old_data / "token").exists() and "rcm-worker" not in out.moved
    assert any("data_dir" in line and "rcm-worker" in line for line in out.lines)
    assert (pc.root / "config" / "worker.toml").read_bytes() == text.encode()  # 설정은 그대로
    assert (pc.root / "config" / "worker.toml").exists() and (pc.root / "cache").exists()


# ── 쉼을 기다린다(2) ─────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "answers",
    [[("busy", "idle")], [("idle", "busy")], [("unknown", "idle")], [("idle", "unknown")]],
)
def test_wm172_one_side_that_does_not_say_idle_means_not_idle_and_nothing_is_stopped(pc, answers):
    world = MoveWorld()
    world.idles = answers
    out = win_move.run(pc.spec, world)
    assert out.code == 1
    assert any("running a job" in line and "later" in line for line in out.lines)
    names = world.names()
    assert not [n for n in names if n.split(":")[0] in ("disable", "end")]
    assert out.moved == [] and marker(pc) is None  # 이번에 만든 표지는 지웠다
    assert world.clock() - 1000.0 >= 1800  # 30분을 기다렸다(손으로 민 시계)
    assert world.tasks[W] == "Running"


def test_wm172_the_job_ends_while_waiting_then_the_task_is_stopped_and_the_move_goes_on(pc):
    world = MoveWorld()
    world.idles = [("busy", "busy"), ("idle", "busy"), ("idle", "idle")]
    out = win_move.run(pc.spec, world)
    assert out.code == 0
    names = world.names()
    # 끄는 것은 세 번째 물음(쉼)이 있은 뒤다. 끈 뒤에 한 번 더 묻는다(P2-3 C2)
    idles = [i for i, n in enumerate(names) if n == "idle"]
    assert names.index("disable:" + W) > idles[2] and len(idles) == 4


def test_wm172_a_task_that_is_not_running_needs_no_wait(pc):
    world = MoveWorld()
    world.tasks[W] = "Ready"
    world.idles = [("unknown", "unknown")]
    out = win_move.run(pc.spec, world)
    assert out.code == 0 and ("idle",) not in world.calls
    assert world.tasks[W] == "Running"  # 7: 켜져 있던 작업은 돌고 있지 않으면 시작한다


def test_wm101_a_running_worker_is_disabled_and_ended_first_and_is_back_afterwards(pc):
    world = MoveWorld()
    win_move.run(pc.spec, world)
    names = world.names()
    assert names.index(f"disable:{W}") < names.index(f"end:{W}") < names.index("rename:worker.toml")
    assert world.tasks[W] == "Running" and marker(pc) is None


# ── 잠금(3) ──────────────────────────────────────────────────────────────────


def test_wm117_a_lock_that_cannot_be_taken_on_a_first_run_removes_its_marker_and_enables(pc):
    world = MoveWorld()
    world.lock_ok = False
    before = everything(pc)
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and out.moved == []
    assert marker(pc) is None and everything(pc) == before
    assert world.tasks[W] == "Running"  # 켜짐으로 돌아왔다
    assert not world.renames


def test_wm117_a_lock_that_cannot_be_taken_on_a_resumed_run_leaves_the_marker_and_the_task(pc):
    first = MoveWorld()
    first.crash_at = "rename:worker.toml"
    with pytest.raises(Crash):
        win_move.run(pc.spec, first)
    kept = marker(pc)
    world = MoveWorld()
    world.tasks[W] = "Disabled"
    world.lock_ok = False
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and marker(pc) == kept
    assert world.tasks[W] == "Disabled" and not world.renames


# ── 죽었다가 다시(WM69 · WM116 · WM174 · WM188) ──────────────────────────────


@pytest.mark.parametrize(
    "crash",
    [
        f"end:{W}",
        "locks",
        "rename:worker.toml",
        "rename:rcm-worker",
        "rename:follow.json",
        f"retarget:{W}",
    ],
)
def test_wm69_a_kill_anywhere_in_the_move_then_a_rerun_loses_nothing(pc, crash):
    before = contents(pc)
    first = MoveWorld()
    first.crash_at = crash
    with pytest.raises(Crash):
        win_move.run(pc.spec, first)
    assert first.tasks[W] != "Running" or crash.startswith("end")  # 재부팅 동안 워커는 뜨지 않는다
    assert marker(pc) is not None
    second = MoveWorld()
    second.tasks[W] = first.tasks[W]
    out = win_move.run(pc.spec, second)
    assert out.code == 0, out.lines
    assert contents(pc) == before
    assert NEW <= new_files(pc) and marker(pc) is None
    assert second.tasks[W] == "Running"  # 1 에 적은 상태로 돌아왔다


@pytest.mark.parametrize("name", [f"enable:{W}", f"run:{W}"])
def test_wm116_a_kill_between_the_seventh_and_the_eighth_step_leaves_the_enabling_phase(pc, name):
    first = MoveWorld()
    first.crash_at = name
    with pytest.raises(Crash):
        win_move.run(pc.spec, first)
    assert marker(pc)["phase"] == "enabling"
    second = MoveWorld()
    second.tasks[W] = "Running" if name.startswith("run") else first.tasks[W]
    out = win_move.run(pc.spec, second)
    assert out.code == 0 and marker(pc) is None
    assert not second.renames  # 7 과 8 만 한다


def test_wm174_enabling_with_the_task_still_off_enables_it_and_runs_it_once(pc):
    first = MoveWorld()
    first.crash_at = f"enable:{W}"
    with pytest.raises(Crash):
        win_move.run(pc.spec, first)
    assert win_move.unfinished_line(pc.local, {W: "Disabled"}) == win_move.FINISH_LINE
    assert "run the Windows installer again to finish" in win_move.FINISH_LINE
    world = MoveWorld()
    world.tasks[W] = "Disabled"
    out = win_move.run(pc.spec, world)
    assert out.code == 0
    assert world.names().count(f"run:{W}") == 1 and not world.renames


def test_wm174_a_task_already_running_is_not_run_again(pc):
    first = MoveWorld()
    first.crash_at = f"run:{W}"
    with pytest.raises(Crash):
        win_move.run(pc.spec, first)
    world = MoveWorld()
    world.tasks[W] = "Running"
    win_move.run(pc.spec, world)
    assert f"run:{W}" not in world.names()


def test_wm174_the_line_is_for_an_unfinished_enabling_only(pc):
    assert win_move.unfinished_line(pc.local, {W: "Disabled"}) is None  # 표지가 없다
    pc.root.mkdir(parents=True)
    (pc.root / ".moving.json").write_text(
        json.dumps({"v": 1, "phase": "enabling", "tasks": {W: True}, "names": []})
    )
    assert win_move.unfinished_line(pc.local, {W: "Ready"}) is None  # 켜져 있다
    assert win_move.unfinished_line(pc.local, {W: "Disabled"}) == win_move.FINISH_LINE


def test_wm188_a_waiting_marker_resumes_at_the_wait_and_the_runtime_does_not_block(pc, monkeypatch):
    pc.root.mkdir(parents=True)
    (pc.root / ".moving.json").write_text(
        json.dumps({"v": 1, "phase": "waiting", "tasks": {W: True}, "names": ["worker.toml"]})
    )
    monkeypatch.setattr(paths.winapi, "IS_WINDOWS", True)
    env = {"LOCALAPPDATA": str(pc.local)}
    assert paths.moving_state(env) == "waiting"
    paths.check_moving(env)  # 막지 않는다
    world = MoveWorld()
    world.idles = [("busy", "idle"), ("idle", "idle")]
    out = win_move.run(pc.spec, world)
    assert out.code == 0 and ("idle",) in world.calls  # 2 부터 다시 한다
    assert (pc.root / "config" / "worker.toml").exists()


# ── 믿을 수 없는 표지(WM141 · WM151) ─────────────────────────────────────────


@pytest.mark.parametrize(
    "doc",
    [
        {"v": 1, "phase": "moving", "tasks": {W: True}, "names": ["..\\..\\x"]},
        {"v": 1, "phase": "moving", "tasks": {"evil-task": True}, "names": []},
        {"v": 1, "phase": "moving", "tasks": {W: "yes"}, "names": []},
        {"v": 1, "phase": "later", "tasks": {W: True}, "names": []},
    ],
)
def test_wm141_a_marker_with_a_foreign_name_or_task_moves_nothing_and_starts_nothing(pc, doc):
    pc.root.mkdir(parents=True)
    (pc.root / ".moving.json").write_text(json.dumps(doc))
    world = MoveWorld()
    before = everything(pc)
    out = win_move.run(pc.spec, world)
    assert out.code == 1
    text = " ".join(out.lines)
    assert str(pc.root / ".moving.json") in text and "delete" in text
    assert everything(pc) == before and not world.renames
    assert not [n for n in world.names() if n.split(":")[0] in ("enable", "run")]


@pytest.mark.parametrize("raw", [b'{"phase": "mov', b"", b"[]", b"\xff\xfe"])
def test_wm151_an_unreadable_marker_means_no_move_and_the_runtime_calls_it_moving(
    pc, raw, monkeypatch
):
    pc.root.mkdir(parents=True)
    (pc.root / ".moving.json").write_bytes(raw)
    monkeypatch.setattr(paths.winapi, "IS_WINDOWS", True)
    assert paths.moving_state({"LOCALAPPDATA": str(pc.local)}) == "moving"
    world = MoveWorld()
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and not world.renames
    assert str(pc.root / ".moving.json") in " ".join(out.lines)
    assert (pc.root / ".moving.json").read_bytes() == raw


def test_wm131_a_rename_that_fails_stops_with_the_task_off_and_the_marker_kept(pc):
    world = MoveWorld()
    world.fail_rename = "worker.toml"
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and marker(pc) is not None
    assert world.tasks[W] == "Disabled"
    assert any("run the installer again" in line.lower() for line in out.lines)


def test_the_server_task_is_a_task_of_the_moving_too(pc):
    world = MoveWorld()
    world.on[S] = True
    out = win_move.run(pc.spec, world)
    assert out.code == 0 and f"retarget:{S}" in world.names()
    assert marker(pc) is None


def test_nothing_to_move_is_not_a_move(tmp_path):
    spec = win_move.Spec(home=tmp_path / "h", local=tmp_path / "l")
    (tmp_path / "h").mkdir()
    (tmp_path / "l").mkdir()
    world = MoveWorld()
    out = win_move.run(spec, world)
    assert out.code == 0 and out.moved == [] and not world.calls
    assert not (tmp_path / "l" / "rcm" / ".moving.json").exists()


def test_wm118_a_task_xml_written_off_says_enabled_false_and_reads_back_off():
    from remote_ci_monitor.core import setup as core

    args = ("-m", core.KEEPER_MODULE, "--config", r"C:\cfg\worker.toml")
    kwargs = {"command": r"C:\p\pythonw.exe", "arguments": args, "user": "S-1-5-21-1-2-3-4"}
    off = core.task_xml(**kwargs, label=W, enabled=False)
    assert "<Enabled>false</Enabled>" in off.decode("utf-16")
    assert dict(core.task_facts(off).settings)["Enabled"] == "false"
    on = core.task_xml(**kwargs, label=W)
    assert dict(core.task_facts(on).settings)["Enabled"] == "true"
    assert core.task_xml(**kwargs, label=W, enabled=True) == on  # 켠 채는 바이트가 그대로다


def test_the_names_the_installer_moves_are_exactly_the_runtime_closed_list():
    assert {i.name for i in win_move.ITEMS} == set(paths.MOVE_NAMES)
    assert set(win_move.TASK_CONFIG) == set(paths.TASK_NAMES)


# ── 넘김이 데이터 폴더 곁에 남기는 이름(13.9) ─────────────────────────────────


def test_wm69_a_handover_still_in_flight_beside_the_data_folder_stops_the_move(pc):
    share = pc.home / ".local" / "share"
    (share / "rcm-worker.before-h1").mkdir()  # 넘김이 돌려놓을 수 있게 둔 옛 데이터
    before = everything(pc)
    out = win_move.run(pc.spec, MoveWorld())
    assert out.code == 1 and any("rcm-worker.before-h1" in line for line in out.lines)
    assert everything(pc) == before and marker(pc) is None


def test_wm69_a_failed_handover_leftover_does_not_stop_the_move_and_stays_where_it_is(pc):
    share = pc.home / ".local" / "share"
    (share / "rcm-worker.failed-h1").mkdir()
    out = win_move.run(pc.spec, MoveWorld())
    assert out.code == 0 and (share / "rcm-worker.failed-h1").is_dir()
