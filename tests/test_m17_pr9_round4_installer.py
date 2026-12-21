"""M17 PR9b 4라운드 F3 F4 — 워커 등록을 마지막에 읽는다 · 은퇴한 망의 물음이 올리기 길에도 있다.

앞 절반은 `test_m17_pr9_installer.Fake` 위에서 진짜 `win_installer.run` 이 돈다. 뒤 절반은 진짜
`InstallerWorld`(어댑터)가 진짜 설정 파일과 진짜 작업 XML 을 읽고 바깥 세계(망 조회 · 승격)만
가짜다.
"""

from __future__ import annotations

from types import SimpleNamespace

from m17_pr7_support import ME
from remote_ci_monitor import elevated
from remote_ci_monitor import win_installer_real as real
from test_m17_pr9_installer import Fake
from test_m17_pr9_installer import go as install_go

NET = elevated.NetworkChange("{1A2B3C4D-5E6F-7081-92A3-B4C5D6E7F801}", "Cafe")
SERVER = "http://192.0.2.10:8787"


# ── F3: 승격 한 번이 끝난 뒤 워커가 코디네이터에 등록된 것을 읽는다 ──


def test_r4_f3_a_worker_install_ends_only_when_the_worker_is_seen_registered_wm181():
    world = Fake()
    assert install_go(world, role="worker", server=SERVER) == 0, world.text
    assert world.count("registered") == 1
    assert world.events.index("elevate") < world.events.index("registered")
    assert world.events.index("registered") < world.events.index("tools")


def test_r4_f3_a_worker_that_never_registers_is_not_a_finished_install_wm181():
    world = Fake()
    world.registers = False
    assert install_go(world, role="worker", server=SERVER) == 1
    assert world.count("tools") == 0
    assert "did not register" in world.text


def test_r4_f3_the_registration_is_not_asked_when_the_uac_was_refused_wm181():
    world = Fake()
    world.outcome = elevated.Outcome(1, ["no"], refused=True)
    assert install_go(world, role="worker", server=SERVER) == 1
    assert world.count("registered") == 0


def test_r4_f3_a_coordinator_has_no_worker_to_wait_for_wm181():
    world = Fake()
    assert install_go(world, role="coordinator") == 0, world.text
    assert world.count("registered") == 0


def test_r4_f3_the_real_check_waits_for_the_worker_the_install_just_made_wm181(
    monkeypatch, tmp_path
):
    from remote_ci_monitor import worker_install

    world = object.__new__(real.InstallerWorld)
    world.wi = SimpleNamespace(tag="wi")
    world.said = []
    world.say = world.said.append
    config = tmp_path / "cfg" / "worker.toml"
    config.parent.mkdir()
    config.write_text("x")
    monkeypatch.setattr(real.paths, "config_dir", lambda name=None, **kw: config.parent)
    seen: list[object] = []
    monkeypatch.setattr(worker_install, "load", lambda path: ("cfg", path))
    monkeypatch.setattr(worker_install, "wait_registered", lambda w, cfg: seen.append(cfg))
    assert world.registered() is True
    assert seen == [("cfg", config)]

    def late(w, cfg):
        raise worker_install.Stop("the worker did not register within 60 seconds: x", "its log")

    monkeypatch.setattr(worker_install, "wait_registered", late)
    assert world.registered() is False
    assert any("did not register" in line for line in world.said)


# ── F4: 은퇴한 망의 물음은 올리기 길에서도 UAC 앞에 있다 ──


def upgrading(world: Fake) -> Fake:
    world.lay.installed_version = "1.1.0"
    world.lay.version = "1.2.0"
    world.revert = True
    world.network = NET
    return world


def test_r4_f4_the_retired_network_is_asked_before_the_upgrade_and_rides_in_its_request_wm181():
    world = upgrading(Fake())
    assert install_go(world, role="coordinator-worker") == 0, world.text
    assert world.count("drain") == 1
    assert any("Cafe" in q for q in world.asked)
    assert world.requests[0].network == (NET,) and world.requests[0].revert is True


def test_r4_f4_a_no_on_the_upgrade_path_leaves_the_network_public_and_says_so_wm181():
    world = upgrading(Fake())
    world.answers["Private"] = False
    assert install_go(world, role="coordinator-worker") == 0, world.text
    assert world.requests[0].network == ()
    assert "may not be able to reach this one" in world.text


def test_r4_f4_a_record_that_cannot_be_read_never_sets_a_network_back_to_public_wm181():
    world = Fake()
    world.revert = True
    world.net_unreadable = True
    assert install_go(world, role="coordinator-worker") == 0, world.text
    assert world.requests[0].keep_all is True


def test_r4_f4_a_readable_record_does_not_keep_everything_wm181():
    world = Fake()
    world.revert = True
    assert install_go(world, role="coordinator-worker") == 0, world.text
    assert world.requests[0].keep_all is False


# ── F4: 진짜 어댑터 — 기록 · 망 프로필 · 서버 bind 에서 그 망을 찾는다 ──


class Net:
    """`rcm setup` 의 세계에서 망을 묻는 네 손잡이."""

    def __init__(self, recorded, profiles, bind_index=7):
        self._recorded, self._profiles, self._bind = recorded, profiles, bind_index
        self.bound: list[str] = []

    def recorded_networks(self):
        if isinstance(self._recorded, OSError):
            raise self._recorded
        return self._recorded

    def profiles(self):
        return self._profiles

    def bind_index(self, bind):
        self.bound.append(bind)
        return self._bind

    def counted_indexes(self):
        return []


RECORD = [
    {"guid": NET.guid, "name": "Cafe", "state": "changed", "before": "Public", "after": "Private"}
]
PROFILE = {"guid": NET.guid, "name": "Cafe", "category": "Private", "index": 7}


def retiring_world(monkeypatch, tmp_path, net: Net, *, installed: bool = True):
    from remote_ci_monitor.core import setup as core

    root = tmp_path / "Programs" / "rcm"
    xml = core.task_xml(
        command=str(real.version_python(root, "1.1.0")),
        arguments=core.keeper_arguments(str(tmp_path / "server.toml"), "serve"),
        user=ME,
        label="com.remote-ci-monitor.server",
        role="server",
    )
    (tmp_path / "server.toml").write_text('[server]\nbind = "192.0.2.5"\nport = 8787\n')
    world = object.__new__(real.InstallerWorld)
    world.root = root
    world.net = SimpleNamespace(task_xml=lambda label: xml if installed else None)
    monkeypatch.setattr(real.paths, "config_dir", lambda name=None, **kw: tmp_path)
    monkeypatch.setattr(real.rcm_setup, "World", lambda: net)
    return world


def test_r4_f4_the_real_adapter_finds_the_network_rcm_set_to_private_wm181(monkeypatch, tmp_path):
    net = Net(RECORD, [PROFILE])
    world = retiring_world(monkeypatch, tmp_path, net)
    assert world.retired_network() == NET
    assert net.bound == ["192.0.2.5"]  # 서버 설정의 bind 가 인터페이스를 가린다
    assert world.network_unreadable() is False


def test_r4_f4_a_network_on_another_interface_is_not_asked_about_wm181(monkeypatch, tmp_path):
    net = Net(RECORD, [{**PROFILE, "index": 99}])
    world = retiring_world(monkeypatch, tmp_path, net)
    assert world.retired_network() is None


def test_r4_f4_a_category_that_is_no_longer_the_recorded_one_is_not_asked_about_wm181(
    monkeypatch, tmp_path
):
    net = Net(RECORD, [{**PROFILE, "category": "Public"}])
    world = retiring_world(monkeypatch, tmp_path, net)
    assert world.retired_network() is None


def test_r4_f4_an_unreadable_record_asks_nothing_and_says_it_could_not_read_wm181(
    monkeypatch, tmp_path
):
    net = Net(OSError("broken record"), [PROFILE])
    world = retiring_world(monkeypatch, tmp_path, net)
    assert world.retired_network() is None
    assert world.network_unreadable() is True


def test_r4_f4_a_first_install_leaves_the_question_to_rcm_setup_wm181(monkeypatch, tmp_path):
    net = Net(RECORD, [PROFILE])
    world = retiring_world(monkeypatch, tmp_path, net, installed=False)
    assert world.retired_network() is None  # `rcm setup` 이 같은 물음을 한다 — 두 번 묻지 않는다
