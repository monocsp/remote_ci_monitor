"""M17 PR9b — 검증 3라운드 고침(P2-6): 옮기기의 뿌리는 프로필 아래 모든 마디를 본다(HIGH-3)."""

# ruff: noqa: F811, F401

from __future__ import annotations

from m17_pr9_support import MoveWorld, make_link
from remote_ci_monitor import win_move
from test_m17_pr9_move import marker, old_layout, pc


def test_r4_high_3_an_appdata_link_between_the_profile_and_local_stops_the_move(tmp_path):
    home = tmp_path / "home"
    home.mkdir()
    old_layout(home)
    victim = tmp_path / "victim"
    (victim / "Local").mkdir(parents=True)
    make_link(home / "AppData", victim)
    spec = win_move.Spec(home=home, local=home / "AppData" / "Local")
    world = MoveWorld()
    out = win_move.run(spec, world)
    assert out.code == 1 and out.moved == []
    assert any("link" in line for line in out.lines)
    assert not (victim / "Local" / "rcm").exists()  # 링크 너머에 표지도 폴더도 만들지 않았다
    assert not world.renames


def test_r4_high_14_a_held_handover_lock_stops_the_move_before_any_task_is_touched(pc):
    world = MoveWorld()
    taken = []

    def take_handover_lock():
        taken.append(len(world.calls))
        return None  # 넘김 러너가 쥐고 있다

    world.take_handover_lock = take_handover_lock
    out = win_move.run(pc.spec, world)
    assert out.code == 1 and out.moved == [] and taken
    assert not [n for n in world.names() if n.split(":")[0] in ("disable", "end")]
    assert any("handover" in line for line in out.lines)


def test_r4_high_14_the_early_handover_lock_is_given_back_before_the_full_locks(pc):
    world = MoveWorld()
    order = []
    world.take_handover_lock = lambda: order.append("early") or (lambda: order.append("give"))
    real = world.take_locks
    world.take_locks = lambda: order.append("full") or real()
    out = win_move.run(pc.spec, world)
    assert out.code == 0, out.lines
    assert order[:3] == ["early", "give", "full"]


def test_r4_high_14_the_quiesce_path_takes_the_handover_lock_first():
    world = MoveWorld()
    world.take_handover_lock = lambda: None
    world.states = {"com.remote-ci-monitor.worker": "Running"}
    res = win_move.quiesce(world, "com.remote-ci-monitor.worker", "Running")
    assert res.code == 1
    assert not [n for n in world.names() if n.split(":")[0] in ("disable", "end")]
