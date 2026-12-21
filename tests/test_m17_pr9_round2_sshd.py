"""M17 PR9b 1라운드 — 새로 깐 sshd 는 확인 전에 뜨지 않는다(D1, Codex H17, WM104 WM164 WM179)."""

from __future__ import annotations

import pytest

from m17_pr9_support import SshdWorld
from remote_ci_monitor import win_sshd

USER = "fm_"


class Rec:
    def __init__(self, doc=None):
        self.doc = doc

    def handle(self) -> win_sshd.Record:
        return win_sshd.Record(get=lambda: self.doc, put=self._put)

    def _put(self, doc):
        self.doc = dict(doc)


def test_r2_h17_nothing_is_restarted_or_made_automatic_before_the_policy_is_verified_wm164():
    world = SshdWorld()
    assert win_sshd.run(world, Rec().handle(), USER).ok
    calls = world.calls
    assert calls.index("effective") < calls.index("service_restart") < calls.index("service_auto")
    assert calls.index("narrow_firewall") < calls.index("service_restart")  # 어떤 시작보다 앞(R6)
    assert "service_start" not in calls  # 정책이 놓이기 전에 한 번 띄워 보지 않는다


def test_r2_h17_a_password_policy_stops_sshd_and_never_makes_it_automatic_wm164():
    world = SshdWorld()
    world.effective_map["passwordauthentication"] = "yes"
    out = win_sshd.run(world, Rec().handle(), USER)
    assert not out.ok
    assert "service_restart" not in world.calls and "service_auto" not in world.calls
    assert world.calls[-1] == "service_stop"


def test_r2_h17_an_error_while_reading_the_effective_policy_puts_the_files_back_wm164():
    config = b"Port 22\n"
    world = SshdWorld(feature="present", config=config)
    world.effective_error = OSError("sshd -T failed")
    out = win_sshd.run(world, Rec({"state": "installing", "before": "absent"}).handle(), USER)
    assert not out.ok
    assert world.files["sshd_config"] == config and "rcm.conf" not in world.files
    assert "service_auto" not in world.calls and world.calls[-1] == "service_stop"


@pytest.mark.parametrize(
    "profile", ["Any", "Public", "Private", None], ids=["any", "public", "private", "unread"]
)
def test_r2_h17_a_firewall_rule_that_is_not_private_and_domain_stops_the_install_wm104(profile):
    world = SshdWorld()
    world.profile = profile
    out = win_sshd.run(world, Rec().handle(), USER)
    assert not out.ok and any("firewall" in line for line in out.lines)
    assert "service_restart" not in world.calls and "service_auto" not in world.calls
    assert world.calls[-1] == "service_stop"


# ── D2: Include 는 전역 구역에 · 지울 때는 서비스를 먼저 멈추고 rcm 이 만든 것만 ─────────────


def test_r2_med13_an_include_inside_a_match_block_does_not_count_as_the_global_one_wm115():
    text = "Port 22\nMatch User x\n  Include rcm.conf\n  X11Forwarding no\n"
    out = win_sshd.with_include(text)
    assert out.startswith("Include rcm.conf\n") and out.endswith(text)
    assert win_sshd.with_include(out) == out


def test_r2_med13_the_uninstall_takes_out_only_the_global_include_wm100():
    text = "Include rcm.conf\nPort 22\nMatch User x\n  Include rcm.conf\n"
    assert win_sshd.without_include(text) == "Port 22\nMatch User x\n  Include rcm.conf\n"


def test_r2_med13_the_uninstall_stops_sshd_before_it_takes_the_policy_away_wm100():
    world = SshdWorld(feature="present", config=b"Include rcm.conf\nPort 22\n")
    world.files["rcm.conf"] = win_sshd.CONF_TEXT.encode()
    out = win_sshd.remove(world, Rec({"state": "installed", "before": "absent"}).handle())
    assert out.ok and out.removed
    stop = world.calls.index("service_stop")
    assert stop < world.calls.index("write:sshd_config") < world.calls.index("delete:rcm.conf")


def test_r2_med13_a_conf_that_someone_changed_is_left_in_place_wm100():
    world = SshdWorld(feature="present", config=b"Include rcm.conf\nPort 22\n")
    world.files["rcm.conf"] = b"PasswordAuthentication no\nX11Forwarding yes\n"
    out = win_sshd.remove(world, Rec({"state": "installed", "before": "absent"}).handle())
    assert "delete:rcm.conf" not in world.calls and "rcm.conf" in world.files
    assert any("rcm.conf" in line and "changed" in line for line in out.lines)
