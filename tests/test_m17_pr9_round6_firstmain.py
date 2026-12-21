"""M17 PR9b — 검증 3라운드 고침(P2-6): 자동으로 고른 첫 메인도 쓰기 앞에 다시 찾는다."""

# ruff: noqa: F811, F401

from __future__ import annotations

from remote_ci_monitor import setup, win_installer
from test_m17_pr9_round2 import iw
from test_setup_first_install import NOBODY, became_main, cfg, servers
from test_setup_knock import Fake, home
from test_setup_pick_m8 import Search, found


def test_r4_high_r3_5_a_main_that_appears_before_the_write_stops_the_installers_setup(servers, cfg):
    fake = Fake()
    srv = servers(fake)
    looks = []
    one = Search(found(srv.url))  # 준비하는 사이 다른 메인이 떴다
    fake.world.search = lambda: looks.append(1) or one()
    args = setup._main_args(setup.build_parser().parse_args([]))
    args.installer_auto = True  # 설치기가 역할을 자동으로 골랐다
    code = setup.run(args, fake.world)
    assert code != 0, fake.text
    assert not became_main(cfg) and not srv.knocks  # 아무것도 쓰지 않고 붙지도 않는다
    assert len(looks) == 1, looks  # 계획을 버리고 되풀이하지 않는다


def test_r4_high_r3_5_the_installer_marks_an_automatic_first_main(iw, monkeypatch):
    seen = []
    monkeypatch.setattr(setup, "run", lambda args, world: seen.append(args) or 0)
    iw.args = win_installer.Args()  # 역할 · 주소 · 짝을 주지 않았다
    iw.role = "coordinator-worker"
    monkeypatch.setattr(iw, "existing_roles", lambda: [])
    iw._through_setup(
        __import__("remote_ci_monitor.elevated", fromlist=["x"]).Request(
            run_id="a" * 32, user_sid="S-1-5-21-1"
        )
    )
    assert seen and getattr(seen[0], "installer_auto", False) is True


def test_r4_high_r3_5_an_explicit_role_is_not_marked(iw, monkeypatch):
    seen = []
    monkeypatch.setattr(setup, "run", lambda args, world: seen.append(args) or 0)
    iw.args = win_installer.Args(role="coordinator-worker")
    iw.role = "coordinator-worker"
    monkeypatch.setattr(iw, "existing_roles", lambda: [])
    iw._through_setup(
        __import__("remote_ci_monitor.elevated", fromlist=["x"]).Request(
            run_id="a" * 32, user_sid="S-1-5-21-1"
        )
    )
    assert seen and not getattr(seen[0], "installer_auto", False)


def test_r4_s_med_4_a_pending_upgrade_journal_refuses_a_conflicting_explicit_role():
    from test_m17_pr9_installer import Fake
    from test_m17_pr9_installer import go as install_go

    for kw in ({"role": "worker"}, {"server": "http://m:8787"}, {"pair": "ABCD"}):
        world = Fake()
        world.lay.upgrade_journal = "pending"
        world.lay.installed_version = "1.1.0"
        assert install_go(world, **kw) == 1, world.text
        assert world.count("drain") == 0 and world.count("elevate") == 0
        assert "unfinished upgrade" in world.text
