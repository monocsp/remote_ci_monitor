"""M17 PR9b 검증 2라운드(P2-5) MED-R2-7: 되돌린 망을 Private 로 두겠다는 답은 `Request.keep` 으로
실려 되돌리기가 Public 으로 돌리지 않고, 올리는 요청은 이 메인의 진짜 포트를 싣는다."""

# ruff: noqa: F811, F401

from __future__ import annotations

from remote_ci_monitor import elevated
from test_m17_pr9_installer import Fake
from test_m17_pr9_installer import go as install_go
from test_m17_pr9_round2 import iw  # noqa: F401


def test_r3_med_r2_7_the_kept_network_goes_through_request_keep_wm142():
    world = Fake()
    world.revert = True
    world.network = elevated.NetworkChange("{1A2B3C4D-5E6F-7081-92A3-B4C5D6E7F801}", "Cafe")
    assert install_go(world) == 0, world.text
    (req,) = world.requests
    assert req.network == (world.network,)
    assert req.keep == (world.network,)  # 되돌리기가 이 망을 Public 으로 돌리지 않는다


def test_r3_med_r2_7_a_refused_network_is_not_kept_wm142():
    world = Fake()
    world.revert = True
    world.network = elevated.NetworkChange("{1A2B3C4D-5E6F-7081-92A3-B4C5D6E7F801}", "Cafe")
    world.answers["Private"] = False
    assert install_go(world) == 0, world.text
    (req,) = world.requests
    assert req.network == () and req.keep == ()


def test_r3_med_r2_7_the_coordinator_request_carries_the_servers_real_port_wm142(iw, tmp_path):
    (tmp_path / "cfg" / "server.toml").write_text("[server]\nport = 9123\n", encoding="utf-8")
    assert iw.facts("coordinator").port == 9123


def test_r3_med_r2_7_the_revert_is_recorded_before_the_mark_is_deleted_wm142(iw, monkeypatch):
    from remote_ci_monitor import setup

    order: list[str] = []
    monkeypatch.setattr(setup, "record_reverted", lambda: order.append("record"))
    monkeypatch.setattr(setup, "clear_revert", lambda: order.append("clear"))
    iw.clear_revert()
    assert order == ["record", "clear"]


def test_r3_med_r2_7_a_revert_that_cannot_be_recorded_keeps_the_mark_wm142(iw, monkeypatch):
    import pytest

    from remote_ci_monitor import setup

    order: list[str] = []

    def broken() -> None:
        raise OSError("disk")

    monkeypatch.setattr(setup, "record_reverted", broken)
    monkeypatch.setattr(setup, "clear_revert", lambda: order.append("clear"))
    with pytest.raises(OSError):
        iw.clear_revert()
    assert order == []  # 기록 없이 표시만 지우지 않는다
