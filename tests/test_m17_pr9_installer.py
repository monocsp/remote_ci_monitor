"""M17 PR9 — 설치기의 순서와 판단(`docs/m17-workplan.md` §4.7).

바깥 세계는 `Fake` 하나다 — 뮤텍스 · 작업 스케줄러 · 네트워크 · UAC 에 닿지 않고, 부른 일을 차례대로
`events` 에 적는다. 어느 OS 에서나 돈다.
"""

from __future__ import annotations

import sys

import pytest

from m17_pr7_support import ME
from remote_ci_monitor import elevated, win_installer
from remote_ci_monitor.win_installer import Args, Facts, Layout, Rcmw

PY = r"C:\Users\me\AppData\Local\Programs\rcm\versions\1.2.0\venv\Scripts\pythonw.exe"
CFG = r"C:\Users\me\AppData\Local\rcm\config\worker.toml"


def spec(label: str, role: str) -> elevated.TaskSpec:
    args = ("-m", "remote_ci_monitor.worker_keeper", "--role", "serve", "--config", CFG)
    return elevated.TaskSpec(label, role, ME, PY, args)


class Fake:
    committed = 0

    def __init__(self) -> None:
        self.events: list[str] = []
        self.said: list[str] = []
        self.admin = False
        self.lock_free = True
        self.found: list[str] = []
        self.cleared_revert = 0
        self.complete = True
        self.existing: list[str] = []
        self.lay = Layout(version="1.2.0")
        self.migrates = True
        self.rcmw = Rcmw(True)
        self.conflict: dict[str, str] = {}
        self.revert = False
        self.network: elevated.NetworkChange | None = None
        self.answers: dict[str, bool] = {}
        self.asked: list[str] = []
        self.pairs = True
        self.upgrade_code = 0
        self.outcome = elevated.Outcome(0)
        self.is_healthy = True
        self.requests: list[elevated.Request] = []
        self.sshd_by_rcm = False
        self.key_recorded = False
        self.wanted = False
        self.cleared = 0
        self.key_done = True
        self.run = 0
        self.registers = True
        self.net_unreadable = False
        self.verdict: tuple[bool, tuple[str, ...]] = (True, ())
        self.chosen = ""

    # 이 컴퓨터
    def is_admin(self) -> bool:
        return self.admin

    def take_lock(self) -> bool:
        self.events.append("lock")
        return self.lock_free

    def release_lock(self) -> None:
        self.events.append("unlock")

    def discover(self) -> list[str]:
        self.events.append("discover")
        return self.found

    def clear_revert(self) -> None:
        self.cleared_revert += 1

    def search_complete(self) -> bool:
        return self.complete

    def existing_roles(self) -> list[str]:
        return self.existing

    def layout(self) -> Layout:
        return self.lay

    def migrate_legacy_venv(self) -> bool:
        self.events.append("migrate-venv")
        return self.migrates

    def install_version_folder(self) -> None:
        self.events.append("version-folder")

    def fetch_rcmw(self) -> Rcmw:
        self.events.append("rcmw")
        return self.rcmw

    def task_conflict(self, label: str):
        return self.conflict.get(label)

    def revert_wanted(self) -> bool:
        return self.revert

    def retired_network(self):
        return self.network

    def network_unreadable(self) -> bool:
        return self.net_unreadable

    def main_verdict(self) -> tuple[bool, tuple[str, ...]]:
        self.events.append("verdict")
        return self.verdict

    def facts(self, role: str) -> Facts:
        self.chosen = role
        # 코디네이터 역할은 서버 작업 하나다 — coordinator-worker 의 워커는 그 서버의 레인이다
        if role in win_installer.COORDINATOR_ROLES:
            tasks = (spec("com.remote-ci-monitor.server", "server"),)
        else:
            tasks = (spec("com.remote-ci-monitor.worker", "worker"),)
        return Facts(
            tasks=tasks,
            prepare=(spec("com.remote-ci-monitor.worker", "worker"),),
            port=8787,
            move=elevated.MoveSpec(r"C:\Users\me", r"C:\Users\me\AppData\Local"),
            user="me",
            config=CFG,
            user_sid=ME,
        )

    def recovery_request(self) -> elevated.Request:
        self.events.append("recovery")
        return elevated.Request(
            run_id=self.new_run_id(),
            user_sid=ME,
            move=elevated.MoveSpec(r"C:\Users\me", r"C:\Users\me\AppData\Local"),
        )

    def pair(self, args, role) -> bool:
        self.events.append("pair")
        return self.pairs

    def upgrade(self, request, previous: str, current: str) -> int:
        self.events.append("drain")  # 큐 멈춤 · 잡 기다림 · 작업 멈춤
        self.requests.append(request)
        self.events.append("elevate")  # 그 한 번의 UAC
        return self.upgrade_code

    def elevate(self, request):
        self.events.append("elevate")
        self.requests.append(request)
        return self.outcome

    def healthy(self, role: str) -> bool:
        self.events.append("health")
        return self.is_healthy

    def registered(self) -> bool:
        self.events.append("registered")
        return self.registers

    def web_link(self) -> str:
        return "http://127.0.0.1:8787/"

    def tools(self, role: str) -> None:
        self.events.append("tools")

    def sshd_installed_by_rcm(self) -> bool:
        return self.sshd_by_rcm

    def admin_key_recorded(self) -> bool:
        return self.key_recorded

    def key_written(self) -> bool:
        return self.key_done

    def commit_admin_pending(self) -> None:
        self.committed += 1

    def admin_wanted(self) -> bool:
        return self.wanted

    def clear_admin_wanted(self) -> None:
        self.cleared += 1

    def removal_hints(self) -> list[str]:
        return ["delete the folder yourself"]

    def ask(self, prompt: str, default: bool) -> bool:
        self.asked.append(prompt)
        for needle, answer in self.answers.items():
            if needle in prompt:
                return answer
        return default

    def say(self, line: str) -> None:
        self.said.append(line)

    def new_run_id(self) -> str:
        self.run += 1
        return f"{self.run:032x}"

    @property
    def text(self) -> str:
        return "\n".join(self.said)

    def count(self, name: str) -> int:
        return sum(1 for e in self.events if e == name)


def go(world: Fake, **kw) -> int:
    return win_installer.run(Args(**kw), world)


def test_wm54_a_new_computer_with_no_main_nearby_becomes_main_and_worker_with_one_uac():
    world = Fake()
    assert go(world) == 0, world.text
    req = world.requests[0]
    assert world.count("elevate") == 1 and world.count("pair") == 0
    assert {t.role for t in req.tasks} == {"server"} and req.port == 8787
    assert req.prepare == ()  # 워커 레인이 있는 메인은 대기 작업을 두지 않는다
    assert world.events.index("health") > world.events.index("elevate")
    assert world.events.index("tools") > world.events.index("health")
    assert "http://127.0.0.1:8787/" in world.text


def test_wm55_a_new_computer_with_a_main_nearby_becomes_a_worker_and_pairs_first():
    world = Fake()
    world.found = ["http://192.0.2.10:8787"]
    assert go(world) == 0, world.text
    req = world.requests[0]
    # 오너 결정 D3(2026-12-21): 워커 설치도 메인이 될 준비(서버 포트의 방화벽 규칙)를 싣는다
    assert {t.role for t in req.tasks} == {"worker"} and req.port is not None
    assert world.events.index("pair") < world.events.index("elevate")
    assert world.count("health") == 0  # 워커는 메인의 health 를 보지 않는다


@pytest.mark.parametrize("role", ["coordinator", "coordinator-worker", "worker"])
def test_the_role_can_be_chosen_by_hand_and_then_nothing_is_searched(role):
    world = Fake()
    world.found = ["http://192.0.2.10:8787"]
    assert go(world, role=role) == 0, world.text
    assert world.count("discover") == 0
    assert ({"server"} <= {t.role for t in world.requests[0].tasks}) == (role != "worker")


def test_d1_a_main_without_a_worker_prepares_the_standby_worker_task():
    world = Fake()
    go(world, role="coordinator")
    assert [t.role for t in world.requests[0].prepare] == ["worker"]  # 은퇴할 때 쓸 대기 작업


def test_a_version_folder_that_cannot_be_made_stops_the_install():
    world = Fake()

    def broken():
        raise win_installer.UserStop("the new version of rcm is not in its folder")

    world.install_version_folder = broken
    assert go(world) == 1 and world.count("elevate") == 0
    assert "not in its folder" in world.text


def test_a_role_that_is_not_one_of_the_three_is_a_usage_error():
    world = Fake()
    assert go(world, role="boss") == 2 and world.count("lock") == 0


def test_wm61_an_administrator_window_stops_with_2_before_anything_is_taken_or_written():
    world = Fake()
    world.admin = True
    assert go(world) == 2
    assert "ordinary window" in world.text
    assert world.events == []


def test_wm149_a_second_installer_stops_with_1_and_touches_nothing():
    world = Fake()
    world.lock_free = False
    assert go(world) == 1
    assert win_installer.BUSY_LINE in world.text
    assert world.events == ["lock"]  # 잠금을 쥐려 했을 뿐 — 풀 것도 없다


def test_the_lock_is_given_back_when_the_install_fails():
    world = Fake()
    world.outcome = elevated.Outcome(1, ["it failed"], failed=["it failed"])
    assert go(world) == 1
    assert world.events[-1] == "unlock"


def test_wm60_an_old_single_venv_is_moved_to_a_version_folder_before_anything_is_installed():
    world = Fake()
    world.lay.legacy_venv = True
    assert go(world) == 0, world.text
    assert world.events.index("migrate-venv") < world.events.index("version-folder")


def test_wm60_a_venv_that_cannot_be_moved_stops_the_install_with_1():
    world = Fake()
    world.lay.legacy_venv = True
    world.migrates = False
    assert go(world) == 1 and world.count("elevate") == 0


def test_wm62_a_bad_rust_worker_checksum_is_not_placed_and_the_install_goes_on():
    world = Fake()
    world.rcmw = Rcmw(False, "the checksum of rcmw does not match SHA256SUMS")
    assert go(world) == 0, world.text
    assert "checksum" in world.text and win_installer.RCMW_MISSING_LINE in world.text
    assert world.count("elevate") == 1


def test_wm62_a_worker_does_not_fetch_the_rust_worker_for_macs():
    world = Fake()
    go(world, role="worker")
    assert world.count("rcmw") == 0


def test_wm135_a_task_of_the_same_name_that_is_not_rcms_is_not_overwritten():
    world = Fake()
    world.conflict["com.remote-ci-monitor.server"] = "it runs C:\\other.exe"
    assert go(world) == 1
    assert world.count("elevate") == 0
    assert "schtasks /Delete /TN com.remote-ci-monitor.server" in world.text


def test_wm136_a_no_at_the_uac_changes_nothing_and_ends_with_1():
    world = Fake()
    world.outcome = elevated.Outcome(1, ["the administrator rights were refused"], refused=True)
    assert go(world) == 1
    assert world.count("health") == 0 and world.count("tools") == 0
    assert "run the installer again to start from the top" in world.text
    world.outcome = elevated.Outcome(0)
    assert go(world) == 0  # 다시 실행하면 처음부터


def test_wm142_a_revert_wanted_mark_is_reverted_in_the_same_elevated_step():
    world = Fake()
    world.revert = True
    assert go(world) == 0, world.text
    assert world.count("elevate") == 1 and world.requests[0].revert is True


def test_wm181_the_question_about_the_retired_network_comes_before_the_uac_and_yes_keeps_it():
    world = Fake()
    world.revert = True
    world.network = elevated.NetworkChange("{1A2B3C4D-5E6F-7081-92A3-B4C5D6E7F801}", "Cafe")
    assert go(world) == 0, world.text
    assert any("Cafe" in q for q in world.asked)
    assert world.requests[0].network == (world.network,)


def test_wm181_a_no_leaves_the_network_public_and_the_summary_says_it_may_not_be_reachable():
    world = Fake()
    world.revert = True
    world.network = elevated.NetworkChange("{1A2B3C4D-5E6F-7081-92A3-B4C5D6E7F801}", "Cafe")
    world.answers["Private"] = False
    assert go(world) == 0, world.text
    assert world.requests[0].network == ()
    assert "may not be able to reach this one" in world.text


def test_wm181_no_question_when_there_is_no_network_to_ask_about():
    world = Fake()
    world.revert = True
    go(world)
    assert not any("Private" in q for q in world.asked)


def test_wm182_a_half_moved_pc_pairs_only_after_the_move_has_finished():
    world = Fake()
    world.found = ["http://192.0.2.10:8787"]
    world.lay.moving_phase = "moving"
    world.lay.old_places = world.lay.new_places = True
    assert go(world) == 0, world.text
    assert world.events.index("pair") > world.events.index("elevate")
    assert world.requests[0].move is not None  # 멈춘 옮기기를 같은 요청으로 잇는다


def test_wm182_a_pc_that_is_not_half_moved_pairs_before_the_elevated_step():
    world = Fake()
    world.found = ["http://192.0.2.10:8787"]
    go(world)
    assert world.events.index("pair") < world.events.index("elevate")


def test_wm67_an_old_layout_puts_a_move_into_the_one_request():
    world = Fake()
    world.lay.old_places = True
    go(world)
    assert world.requests[0].move == elevated.MoveSpec(r"C:\Users\me", r"C:\Users\me\AppData\Local")
    fresh = Fake()
    go(fresh)
    assert fresh.requests[0].move is None  # 옛 자리가 없는 새 PC 는 옮길 것이 없다


def test_wm92_a_new_install_with_sshd_and_a_key_shows_one_uac():
    world = Fake()
    world.lay.admin_account = True
    assert go(world) == 0, world.text
    assert world.count("elevate") == 1
    req = world.requests[0]
    assert req.sshd is not None and req.admin_key is not None
    assert req.admin_key.action == "fetch"


def test_wm92_an_upgrade_with_a_move_drains_first_and_shows_one_uac():
    world = Fake()
    world.lay.installed_version, world.lay.old_places = "1.1.0", True
    assert go(world) == 0, world.text
    assert world.count("elevate") == 1
    assert world.events.index("drain") < world.events.index("elevate")
    assert world.requests[0].move is not None


def test_a_failed_upgrade_stops_the_install_with_its_code():
    world = Fake()
    world.lay.installed_version = "1.1.0"
    world.upgrade_code = 1
    assert go(world) == 1 and world.count("tools") == 0


def test_the_sshd_question_no_leaves_sshd_and_the_key_out_of_the_request():
    world = Fake()
    world.lay.admin_account = True
    world.answers["OpenSSH"] = False
    go(world)
    req = world.requests[0]
    assert req.sshd is None and req.admin_key is None


def test_a_coordinator_that_does_not_answer_health_is_not_a_success():
    world = Fake()
    world.is_healthy = False
    assert go(world) == 1 and world.count("tools") == 0


def test_wm100_the_uninstall_asks_before_removing_an_rcm_sshd_and_no_is_the_default():
    world = Fake()
    world.sshd_by_rcm, world.key_recorded = True, True
    assert go(world, uninstall=True) == 0, world.text
    req = world.requests[0]
    assert req.mode == "revert" and req.sshd is None  # 기본은 아니오
    assert req.admin_key == elevated.AdminKeySpec(action="remove")
    assert any("OpenSSH" in q for q in world.asked)


def test_wm100_a_yes_removes_the_sshd_in_the_same_step():
    world = Fake()
    world.sshd_by_rcm = True
    world.answers["OpenSSH"] = True
    go(world, uninstall=True)
    assert world.requests[0].sshd == elevated.SshdSpec(user="me", action="remove")


def test_wm100_an_sshd_that_rcm_did_not_install_is_not_asked_about():
    world = Fake()
    go(world, uninstall=True)
    assert not world.asked and world.requests[0].sshd is None


def test_wm137_the_uninstall_is_a_revert_of_the_record_and_ends_with_the_removal_hints():
    world = Fake()
    assert go(world, uninstall=True) == 0
    assert world.requests[0].mode == "revert" and world.requests[0].tasks == ()
    assert "delete the folder yourself" in world.text


def test_wm137_a_failed_uninstall_step_is_a_failure():
    world = Fake()
    world.outcome = elevated.Outcome(1, ["no record"], failed=["no record"])
    assert go(world, uninstall=True) == 1


# ── 진짜 세계 가운데 어느 OS 에서나 도는 줄 ───────────────────────────────────


def test_the_arguments_of_the_script_are_plain_words():
    ok = win_installer.parse_args(["--role", "worker", "--server", "http://192.0.2.10:8787"])
    assert ok.role == "worker" and ok.server == "http://192.0.2.10:8787"
    for bad in (
        ["--role", "boss"],
        ["--server", "http://x;calc"],
        ["--pool", "a b"],
        ["--pair"],
        ["--lanes", "65"],
    ):
        with pytest.raises(SystemExit):
            win_installer.parse_args(bad)


def test_the_installed_version_is_read_from_the_folder_the_task_points_into(tmp_path):
    from pathlib import PureWindowsPath

    from remote_ci_monitor import win_installer_real as real
    from remote_ci_monitor.core import setup as core

    root = tmp_path / "Programs" / "rcm"
    inside = str(
        PureWindowsPath(str(root)) / "versions" / "1.1.0" / "venv" / "Scripts" / "pythonw.exe"
    )
    xml = core.task_xml(
        command=inside,
        arguments=core.keeper_arguments(CFG, "serve"),
        user=ME,
        label="x",
        role="server",
    )
    if sys.platform == "win32":  # 경로 꼴은 OS 마다 다르다
        assert real.installed_version_of(xml, root) == "1.1.0"
    outside = core.task_xml(
        command=r"C:\Tools\venv\Scripts\pythonw.exe",
        arguments=core.keeper_arguments(CFG, "serve"),
        user=ME,
        label="x",
        role="server",
    )
    assert real.installed_version_of(outside, root) is None
    assert real.installed_version_of(None, root) is None


def test_wm62_a_release_whose_checksum_does_not_match_places_nothing_and_says_why(tmp_path):
    from remote_ci_monitor import win_installer_real as real

    binaries = tmp_path / "bins"
    config = tmp_path / "server.toml"
    config.write_text(
        f'[server]\nworker_binaries_dir = "{binaries.as_posix()}"\n', encoding="utf-8"
    )
    sums = ("0" * 64 + "  aarch64-apple-darwin/rcmw\n").encode()

    def asset(version, name):
        return sums if name == "SHA256SUMS" else b"not the binary the sums describe"

    said: list[str] = []
    out = real.place_rcmw(config, "1.2.0", said.append, asset)
    assert out.ok is False and "checksum" in out.reason
    assert not [p for p in binaries.rglob("*") if p.is_file()]


def test_wm62_without_a_place_for_the_binaries_nothing_is_tried(tmp_path):
    from remote_ci_monitor import win_installer_real as real

    out = real.place_rcmw(tmp_path / "missing.toml", "1.2.0", lambda line: None, lambda v, n: None)
    assert out.ok is True and "no place" in out.reason


# ── 관리자 키 표시(WM157 · WM167) ────────────────────────────────────────────


def test_wm157_a_rerun_with_the_mark_and_no_new_key_takes_the_rcm_line_out():
    world = Fake()
    world.lay = Layout(version="1.2.0", admin_account=True)
    world.key_recorded, world.wanted = True, True
    world.answers["OpenSSH"] = False  # 이번에는 sshd 를 만들지 않는다
    assert go(world, role="worker", server="http://192.0.2.10:8787") == 0, world.text
    key = world.requests[0].admin_key
    assert key is not None and key.action == "remove"


def test_wm157_without_the_mark_a_recorded_key_is_left_alone():
    world = Fake()
    world.lay = Layout(version="1.2.0", admin_account=True)
    world.key_recorded, world.wanted = True, False
    world.answers["OpenSSH"] = False
    go(world, role="worker", server="http://192.0.2.10:8787")
    assert world.requests[0].admin_key is None


def test_wm167_the_mark_is_cleared_once_the_step_that_wrote_the_key_succeeded():
    world = Fake()
    world.lay = Layout(version="1.2.0", admin_account=True)
    world.wanted = True
    assert go(world, role="worker", server="http://192.0.2.10:8787") == 0, world.text
    assert world.requests[0].admin_key.action == "fetch" and world.cleared == 1


def test_wm167_the_mark_stays_when_the_step_failed():
    world = Fake()
    world.lay = Layout(version="1.2.0", admin_account=True)
    world.wanted = True
    world.outcome = elevated.Outcome(1, ["the administrator key was not written"])
    assert go(world, role="worker", server="http://192.0.2.10:8787") == 1 and world.cleared == 0


def test_wm105_a_no_to_the_openssh_question_asks_for_no_server_and_no_key():
    world = Fake()
    world.lay = Layout(version="1.2.0", admin_account=True)
    world.answers["OpenSSH"] = False
    assert go(world, role="worker", server="http://192.0.2.10:8787") == 0, world.text
    req = world.requests[0]
    assert req.sshd is None and req.admin_key is None


def test_wm105_a_yes_asks_for_the_server_and_for_the_key_on_an_administrator_account():
    world = Fake()
    world.lay = Layout(version="1.2.0", admin_account=True)
    assert go(world, role="worker", server="http://192.0.2.10:8787") == 0, world.text
    req = world.requests[0]
    assert req.sshd is not None and req.admin_key.action == "fetch"
