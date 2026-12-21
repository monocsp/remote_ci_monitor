"""M17 PR9b 2라운드 F2 F4 — 설치기의 자동 역할 판정과 되돌린 망의 선택.

`test_m17_pr9_installer.Fake` 위에서 진짜 `win_installer.run` 이 돈다.
"""

from __future__ import annotations

from test_m17_pr9_installer import Fake
from test_m17_pr9_installer import go as install_go


def decided(world: Fake) -> str:
    """요청이 만든 작업 역할로 정한 역할을 알아낸다."""
    roles = {t.role for t in world.requests[0].tasks}
    return "worker" if roles == {"worker"} else "coordinator"


def test_r2_f2_a_server_or_pair_without_a_role_means_worker_med10():
    world = Fake()
    world.found = []  # 찾아도 아무도 없다 — 그래도 주소를 받았으니 워커다
    assert install_go(world, server="http://192.0.2.10:8787") == 0, world.text
    assert decided(world) == "worker" and world.count("discover") == 0


def test_r2_f2_a_computer_that_is_already_a_worker_stays_a_worker_med10():
    world = Fake()
    world.existing = ["worker"]
    assert install_go(world) == 0, world.text
    assert decided(world) == "worker" and world.count("discover") == 0


def test_r2_f2_a_computer_that_is_already_a_coordinator_does_not_become_a_worker_med10():
    world = Fake()
    world.existing = ["server"]
    world.found = ["http://192.0.2.10:8787"]  # 다른 메인이 보이지만 이 컴퓨터가 메인이다
    assert install_go(world) == 0, world.text
    assert decided(world) == "coordinator"


def test_r2_f2_a_search_that_failed_is_not_an_empty_network_med10():
    world = Fake()
    world.found = []
    world.complete = False  # 찾기가 막혔다 — 아무도 없다는 뜻이 아니다
    assert install_go(world) == 1
    assert world.count("elevate") == 0 and world.count("drain") == 0
    assert world.count("discover") == 1  # 막힌 첫 찾기에서 멈춘다
    assert "-Role" in world.text


def test_r2_f2_nobody_twice_makes_a_coordinator_and_a_late_one_makes_a_worker_med10():
    world = Fake()
    world.found = []
    assert install_go(world) == 0, world.text
    assert world.count("discover") == 2  # 쓰기 바로 앞에서 한 번 더 찾는다
    assert world.events.index("discover") < world.events.index("elevate")

    late = Fake()
    answers = iter([[], ["http://192.0.2.10:8787"]])
    late.discover = lambda: (late.events.append("discover"), next(answers))[1]
    assert install_go(late) == 0, late.text
    assert decided(late) == "worker"  # 둘째 찾기에서 나타났다


# ── 진짜 어댑터: 막힌 찾기는 「아무도 없다」가 아니다(G1) ──


def real_world():
    from remote_ci_monitor import win_installer_real as real

    return object.__new__(real.InstallerWorld)


def test_r2_f2_the_real_discovery_tells_a_blocked_search_from_an_empty_network_med10(monkeypatch):
    from types import SimpleNamespace

    from remote_ci_monitor import mdns

    world = real_world()
    answer = SimpleNamespace(found=(), error=None, dropped=0)
    monkeypatch.setattr(mdns, "search_servers", lambda: answer)
    assert world.discover() == [] and world.search_complete() is True  # 정말 아무도 없다
    answer.error = "ENETUNREACH"
    assert world.discover() == [] and world.search_complete() is False  # 막혔다
    answer.error, answer.dropped = None, 3
    assert world.discover() == [] and world.search_complete() is False  # 잘렸다 — 전부가 아니다

    def broken():
        raise OSError("no socket")

    monkeypatch.setattr(mdns, "search_servers", broken)
    assert world.discover() == [] and world.search_complete() is False


# ── F4: 되돌리기 표시는 되돌리기가 끝난 뒤에 지운다 ──


def test_r2_f4_the_revert_mark_is_cleared_once_the_revert_ran_wm142():
    world = Fake()
    world.revert = True
    assert install_go(world, role="worker", server="http://192.0.2.10:8787") == 0, world.text
    assert world.requests[0].revert is True and world.cleared_revert == 1


def test_r2_f4_a_failed_step_leaves_the_revert_mark_wm142():
    world = Fake()
    world.revert = True
    world.outcome = world.outcome.__class__(1, ["the revert did not finish"])
    assert install_go(world, role="worker", server="http://192.0.2.10:8787") == 1
    assert world.cleared_revert == 0


def test_r2_f4_no_mark_means_nothing_to_clear_wm142():
    world = Fake()
    assert install_go(world, role="worker", server="http://192.0.2.10:8787") == 0
    assert world.cleared_revert == 0


# ── F3: 워커 설치는 `worker_install` 의 승격 없는 준비를 같이 한다 ──


def worker_world(monkeypatch, tmp_path):
    from types import SimpleNamespace

    from remote_ci_monitor import win_installer_real as real
    from remote_ci_monitor import worker_install

    world = real_world()
    world.wi = SimpleNamespace(tag="wi")
    world.home = tmp_path / "home"
    world.root = tmp_path / "Programs" / "rcm"
    world.role = "worker"
    world.said = []
    world.say = world.said.append
    calls: list[str] = []
    monkeypatch.setattr(real.paths, "config_dir", lambda name=None, **kw: tmp_path / "cfg")
    monkeypatch.setattr(worker_install, "find_git", lambda w: calls.append("git"))
    monkeypatch.setattr(worker_install, "connect", lambda *a: calls.append("connect"))
    monkeypatch.setattr(worker_install, "check_pairing", lambda *a: calls.append("check"))
    monkeypatch.setattr(worker_install, "clear_left_mark", lambda w, c: calls.append("left-mark"))
    monkeypatch.setattr(worker_install, "offer_rcm", lambda w, r: calls.append("cli"))
    return world, calls


def test_r2_f3_a_new_worker_gets_git_the_cli_and_the_left_mark_cleared_wm181(monkeypatch, tmp_path):
    from remote_ci_monitor.win_installer import Args

    world, calls = worker_world(monkeypatch, tmp_path)
    assert world.pair(Args(server="http://192.0.2.10:8787"), "worker") is True
    assert calls == ["git", "connect", "left-mark", "cli"]


def test_r2_f3_an_existing_config_clears_the_left_mark_too_wm181(monkeypatch, tmp_path):
    from remote_ci_monitor.win_installer import Args

    world, calls = worker_world(monkeypatch, tmp_path)
    (tmp_path / "cfg").mkdir()
    (tmp_path / "cfg" / "worker.toml").write_text("x")
    assert world.pair(Args(), "worker") is True
    assert calls == ["git", "check", "left-mark", "cli"]


def test_r2_f3_the_doctor_runs_with_the_actual_role_wm181(monkeypatch, tmp_path):

    from remote_ci_monitor import win_installer_real as real
    from remote_ci_monitor import worker_install

    world = real_world()
    seen: list[str] = []

    def install_tools(wi, file, own_config=False):
        wi.doctor("python", file)
        return []

    monkeypatch.setattr(worker_install, "install_tools", install_tools)
    monkeypatch.setattr(
        worker_install, "_doctor", lambda python, config, role="worker": seen.append(role)
    )
    monkeypatch.setattr(real.paths, "config_dir", lambda name=None, **kw: tmp_path)
    world.wi = worker_install.World()
    world.tools("coordinator-worker")
    world.tools("worker")
    assert seen == ["coordinator-worker", "worker"]
