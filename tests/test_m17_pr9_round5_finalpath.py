"""M17 PR9b 검증 2라운드(P2-5) MED-R2-5: 옮기기가 끝난 뒤의 설정 경로는 옮기는지의 진짜 결정과
런타임의 자리 고르기와 같아야 한다 — 요청이 옮기지 않으면 런타임이 읽을 자리를, 두 자리에 다
있으면 런타임처럼 새 자리를 싣는다."""

# ruff: noqa: F811, F401

from __future__ import annotations

from remote_ci_monitor import paths, win_move
from test_m17_pr9_round3_move import pc, real_world  # noqa: F401


def test_r3_med_r2_5_both_copies_present_name_the_new_one_like_the_runtime_wm118(pc):
    old = pc.home / ".config" / "rcm" / "worker.toml"
    new = pc.root / "config" / "worker.toml"
    new.parent.mkdir(parents=True, exist_ok=True)
    new.write_text('server = "http://m:8787"\n', encoding="utf-8")
    assert old.exists()
    assert win_move.final_path(pc.spec, "worker.toml") == new


def test_r3_med_r2_5_a_move_that_is_not_scheduled_names_the_runtime_choice_wm118(pc):
    old = pc.home / ".config" / "rcm" / "worker.toml"
    assert win_move.final_path(pc.spec, "worker.toml", scheduled=False) == old
    assert win_move.final_path(pc.spec, "worker.toml", scheduled=True) == (
        pc.root / "config" / "worker.toml"
    )


def test_r3_med_r2_5_an_unrelated_folder_in_the_new_root_does_not_schedule_a_move_wm118(real_world):
    (real_world.local / "rcm" / "logs").mkdir(parents=True)  # 설정은 아직 옛 자리에만 있다
    old = real_world.home / ".config" / "rcm" / "worker.toml"
    old.write_text('server = "http://m:8787"\n', encoding="utf-8")
    facts = real_world.world.facts("worker")
    assert facts.config == str(old)  # 요청은 옮기지 않으므로 런타임이 읽을 옛 자리다
