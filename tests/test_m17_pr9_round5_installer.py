"""M17 PR9b — 검증 2라운드 고침(P2-5): 설치기의 자동 역할(R5, HIGH-R2-7 · MED-R2-6 · N1).
`test_m17_pr9_installer.Fake` 위에서 진짜 `win_installer.run` 이 돈다."""

# ruff: noqa: F811, F401

from __future__ import annotations

from remote_ci_monitor import elevated
from test_m17_pr9_installer import Fake
from test_m17_pr9_installer import go as install_go


def decided(world: Fake) -> str:
    roles = {t.role for t in world.requests[0].tasks}
    return "worker" if roles == {"worker"} else "coordinator"


# ── N1 · MED-R2-6: 진짜 역할 이름 ────────────────────────────────────────────


def test_r3_n1_the_real_combined_role_keeps_this_computer_a_coordinator_med10():
    world = Fake()
    world.existing = ["coordinator-worker"]  # `doctor.infer_roles` 가 내는 이름이다
    world.found = ["http://192.0.2.10:8787"]  # 찾은 것이 이 컴퓨터 자신일 수 있다
    assert install_go(world) == 0, world.text
    assert decided(world) == "coordinator" and world.count("discover") == 0
    assert world.chosen == "coordinator-worker"  # 워커 레인도 지킨다


def test_r3_n1_the_real_coordinator_role_keeps_this_computer_a_coordinator_med10():
    world = Fake()
    world.existing = ["coordinator"]
    world.found = ["http://192.0.2.10:8787"]
    assert install_go(world) == 0, world.text
    assert decided(world) == "coordinator" and world.chosen == "coordinator"


# ── MED-R2-6: 대기 중인 올리기 일지는 역할을 고르기 전에 올리기로 간다 ───────────


def test_r3_med_r2_6_a_pending_upgrade_journal_is_recovered_before_the_role_is_chosen_med10():
    world = Fake()
    world.lay.upgrade_journal = "pending"
    world.lay.installed_version = "1.1.0"
    world.existing = []  # 설정을 읽지 못해도
    world.found = ["http://192.0.2.10:8787"]  # 망에 메인이 보여도
    assert install_go(world) == 0, world.text
    assert world.count("discover") == 0  # 역할을 찾아 고르지 않았다
    assert world.count("drain") == 1  # 올리기가 이어졌다


# ── HIGH-R2-7: Windows 의 「메인 없음」 판정을 믿어도 되나 ───────────────────────


def test_r3_high_r2_7_an_unreliable_windows_verdict_does_not_make_a_first_main_med10():
    world = Fake()
    world.found = []
    world.verdict = (False, ("the firewall blocks discovery replies",))
    assert install_go(world) == 1
    assert world.count("elevate") == 0 and world.count("drain") == 0
    assert "firewall blocks discovery" in world.text and "-Role" in world.text


def test_r3_high_r2_7_a_reliable_verdict_still_makes_the_first_main_med10():
    world = Fake()
    world.found = []
    world.verdict = (True, ())
    assert install_go(world) == 0, world.text
    assert decided(world) == "coordinator"


def test_r3_high_r2_7_the_verdict_is_read_after_the_second_search_med10():
    world = Fake()
    world.found = []
    world.verdict = (True, ())
    assert install_go(world) == 0
    assert world.events.index("verdict") > max(
        i for i, e in enumerate(world.events) if e == "discover"
    )


# ── 진짜 어댑터: 판정은 PR8 의 것이고 마지막 찾기 결과로 낸다 ─────────────────────


def test_r3_high_r2_7_the_real_world_asks_the_pr8_verdict_with_the_last_search_med10(monkeypatch):
    from remote_ci_monitor import setup
    from remote_ci_monitor import win_installer_real as real
    from remote_ci_monitor.core import setup as core

    seen = {}

    def fake(world, search=None):
        seen["search"] = search
        return core.WindowsVerdict(False, ("an adapter was not queried",))

    monkeypatch.setattr(setup, "_windows_verdict", fake)
    world = object.__new__(real.InstallerWorld)
    world._search = object()
    assert world.main_verdict() == (False, ("an adapter was not queried",))
    assert seen["search"] is world._search


def test_r3_high_r2_7_a_verdict_that_cannot_be_made_is_not_reliable_med10(monkeypatch):
    from remote_ci_monitor import setup
    from remote_ci_monitor import win_installer_real as real

    def broken(world, search=None):
        raise OSError("no")

    monkeypatch.setattr(setup, "_windows_verdict", broken)
    world = object.__new__(real.InstallerWorld)
    reliable, reasons = world.main_verdict()
    assert reliable is False and reasons
