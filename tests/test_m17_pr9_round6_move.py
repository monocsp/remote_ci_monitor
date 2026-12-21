"""M17 PR9b — 검증 3라운드 고침(P2-6): 옮기기의 뿌리는 프로필 아래 모든 마디를 본다(HIGH-3)."""

# ruff: noqa: F811, F401

from __future__ import annotations

from m17_pr9_support import MoveWorld, make_link
from remote_ci_monitor import win_move
from test_m17_pr9_move import marker, old_layout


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
