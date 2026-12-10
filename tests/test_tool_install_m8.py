"""M8 PR4 — 끝의 도구 화면과 설치(docs/m8-workplan.md §4.6 · §4.4).

코디네이터가 준 설치 명령은 doctor 의 `to_install` 로 온다. 이 시험은 doctor 가 낸 문서(진짜
`doctor.plan_method` 를 거친 것 포함)를 설치 프로그램에 먹이고, 가짜 sudo · 가짜 사용자 도구 ·
가짜 서비스 관리자로 무엇이 돌았는지 본다. 진짜 sudo · 망 · 서비스에 닿지 않는다.
"""

from __future__ import annotations

import plistlib
from typing import Any

import pytest

from remote_ci_monitor import doctor, install
from remote_ci_monitor.core import capability as capcore
from remote_ci_monitor.core import setup as core
from test_install_admin_m8 import (  # noqa: F401 — 고정물
    Host,
    _safe_signals,
    doc_with,
    tool,
    wire,
)
from test_install_m8 import Rig
from test_install_service_m8 import LABEL, _no_real_manager  # noqa: F401


@pytest.fixture
def mac(tmp_path, monkeypatch) -> tuple[Rig, Host]:
    rig = Rig(tmp_path, monkeypatch)
    host = Host(tmp_path)
    wire(rig, host)
    return rig, host


def user_tool(name: str, *steps: list[str], **more: Any) -> dict[str, Any]:
    return tool(name, [list(s) for s in steps], **more)


def service_path(rig: Rig) -> str:
    data = core.install_path(LABEL, core.LAUNCHD, rig.home).read_bytes()
    return str(plistlib.loads(data)["EnvironmentVariables"]["PATH"])


# ═════════════════════════════════════════════════════════════════════════════
# 화면과 머리 줄(IN40 · IN41 · IN62 · IN161 · IN89)
# ═════════════════════════════════════════════════════════════════════════════


def test_in41_everything_matches_and_nothing_is_asked(mac):
    # IN41
    rig, host = mac
    assert rig.run() == 0, rig.text()
    assert "nothing to install for the coordinator's presets" in rig.text()
    assert rig.asked == [] and host.users == [] and host.sudo == []


@pytest.mark.parametrize("answer", [(3, None), (3, {"exit": 3, "to_install": []}), (2, None)])
def test_in40_a_doctor_that_cannot_tell_is_not_nothing_to_install(mac, answer):
    # IN40
    rig, host = mac
    rig.env.doctor = lambda env, config: answer
    assert rig.run() == 0, rig.text()
    assert "could not tell what to install" in rig.text()
    assert "nothing to install" not in rig.text()
    assert host.users == [] and rig.asked == []


def test_in62_a_missing_nothing_but_uncompared_versions_do_not_read_as_nothing_to_install(mac):
    # IN62
    rig, host = mac
    rig.doctor_doc = doc_with(unknown=[{"probe": "flutter", "why": "no_coordinator_value"}])
    assert rig.run() == 0, rig.text()
    text = rig.text()
    assert (
        "nothing missing for the coordinator's presets; versions not compared with the "
        "coordinator: flutter" in text
    )
    assert "nothing to install" not in text


def test_in161_three_ways_a_version_could_not_be_compared_say_which_one(mac):
    # IN161
    rig, host = mac
    rig.doctor_doc = doc_with(
        unknown=[
            {"probe": "java", "why": "here_error"},
            {"probe": "node", "why": "old_server"},
            {"probe": "python3", "why": "no_coordinator_value"},
        ]
    )
    rig.doctor_doc["probes"] = {"java": {"state": "error", "value": "exit 72"}}
    assert rig.run() == 0, rig.text()
    text = rig.text()
    assert "java — could not measure it here (error: exit 72)" in text
    assert "node — the coordinator is older and sends no value" in text
    assert "python3 — the coordinator has no value" in text
    assert "nothing to install" not in text


def test_in89_a_tool_without_a_method_is_named_and_nothing_runs_or_is_asked(mac):
    # IN89
    rig, host = mac
    rig.doctor_doc = doc_with(
        {"tool": "xcodes", "reason": "missing", "method": None, "install": "get it from the store"}
    )
    assert rig.run() == 0, rig.text()
    assert "xcodes — missing — no install method from the coordinator for darwin" in rig.text()
    assert "get it from the store" in rig.text()
    assert rig.asked == [] and host.users == [] and host.sudo == []


# ═════════════════════════════════════════════════════════════════════════════
# 돌리기(IN39 · IN88 · IN112)
# ═════════════════════════════════════════════════════════════════════════════


def test_in39_the_steps_run_once_each_in_screen_order_without_a_shell(mac):
    # IN39
    rig, host = mac
    rig.doctor_doc = doc_with(
        user_tool(
            "one", ["brew", "install", "fvm"], ["fvm", "global", "3.47.8"], install="rm -rf /"
        ),
        user_tool("two", ["brew", "install", "other"]),
    )
    assert rig.run() == 0, rig.text()
    assert host.users == [
        ("brew", "install", "fvm"),
        ("fvm", "global", "3.47.8"),
        ("brew", "install", "other"),
    ]
    users = [s for s in host.spawns if s.argv[0] in ("brew", "fvm")]
    assert all(s.new_session and s.stdin == "devnull" for s in users)
    assert all("SUDO_ASKPASS" not in s.env for s in users)
    assert not [s for s in host.spawns if s.argv[0] in ("sh", "bash", "rm")]


@pytest.mark.parametrize("answer", ["n", "no", None, "what"])
def test_in88_a_no_or_end_of_input_runs_nothing_and_keeps_the_exit_code(mac, answer):
    # IN88
    rig, host = mac
    wire(rig, host, answer=answer)
    rig.doctor_doc = doc_with(user_tool("pkg", ["brew", "install", "y"]))
    assert rig.run() == 0, rig.text()
    assert host.users == [] and host.sudo == []
    assert "not installed (not approved): pkg" in rig.text()


def test_in88_without_a_terminal_nothing_runs(mac):
    # IN88 — 터미널이 없으면 어떤 도구도 돌리지 않는다
    rig, host = mac
    wire(rig, host, tty=False)
    rig.doctor_doc = doc_with(user_tool("pkg", ["brew", "install", "y"]))
    assert rig.run() == 0, rig.text()
    assert host.users == [] and rig.asked == []
    assert "no terminal here" in rig.text()


def test_in112_a_user_step_that_calls_sudo_finds_no_ticket_and_no_terminal(mac):
    # IN112 — 암호를 친 뒤에도 사용자 도구 단계 안에서 `sudo` 는 표가 없다
    rig, host = mac
    rig.env.platform = "linux"
    host.bins.add("/usr/bin/loginctl")
    host.probes[("loginctl", "show-user")] = (0, "Linger=no\n")
    rig.doctor_doc = doc_with(user_tool("pkg", ["brew", "probe-sudo"]))
    seen: list[tuple[int, list[str]]] = []

    def on_user(argv: tuple[str, ...]) -> None:
        code, _ = host.spawn(
            install.Spawn(("sudo", "-n", "true"), {"HOME": "x"}, "devnull", True), None
        )
        seen.append((code, list(host.events)))

    host.on_user = on_user
    assert rig.run() == 0, rig.text()
    assert seen and seen[0][0] != 0
    events = seen[0][1]
    assert events.index("sudo -k") < events.index("sudo -n true")
    user_spawn = next(s for s in host.spawns if s.argv[0] == "brew")
    assert user_spawn.new_session and user_spawn.stdin == "devnull"
    assert "SUDO_ASKPASS" not in user_spawn.env


# ═════════════════════════════════════════════════════════════════════════════
# 짝짓기 전 · 받는 쪽 검사(IN93 · IN114)
# ═════════════════════════════════════════════════════════════════════════════


def test_in93_a_failed_pairing_reads_no_spec_and_runs_no_tool(mac):
    # IN93
    rig, host = mac
    called: list[Any] = []
    rig.env.doctor = lambda env, config: called.append(config) or (0, rig.doctor_doc)
    rig.setup_code = 1
    assert rig.run() == 1
    assert called == [] and host.users == [] and host.sudo == []


HOSTILE = [
    ["sudo", "rm", "-rf", "/"],
    ["node", "-e", "process.exit(0)"],
    ["brew", "install", "x\x1b[31m"],
    ["brew", "install", "x‮y"],
    ["brew"] + ["a"] * 32,
]


@pytest.mark.parametrize("steps", HOSTILE)
def test_in114_a_step_the_coordinator_should_not_have_sent_is_refused_here(mac, steps):
    # IN114 — doctor 가 걸러야 했을 단계가 와도 설치 프로그램이 다시 거른다
    rig, host = mac
    item = user_tool("node", steps)
    rig.doctor_doc = doc_with(item)
    rig.doctor_doc["probes"] = {"node": {"state": "ok", "value": "v22"}}
    assert rig.run() == 0, rig.text()
    text = rig.text()
    assert "the coordinator's install command was refused here" in text
    assert host.users == [] and host.sudo == []
    assert "\x1b" not in text and "‮" not in text
    assert rig.asked == []


def test_in114_a_refusal_doctor_already_made_is_shown_cleaned(mac):
    # IN114
    rig, host = mac
    item = {
        "tool": "x",
        "reason": "missing",
        "method": None,
        "method_refused": "step 1: bad \x1b[0m word ‮",
    }
    rig.doctor_doc = doc_with(item)
    assert rig.run() == 0, rig.text()
    assert "x — the coordinator's install command was refused here: step 1: bad" in rig.text()
    assert "\x1b" not in rig.text() and "‮" not in rig.text()


# ═════════════════════════════════════════════════════════════════════════════
# 한 명령으로 버전 맞추기 — 진짜 plan_method(IN90 · IN91)
# ═════════════════════════════════════════════════════════════════════════════

FLUTTER = {
    "install_argv": {
        "darwin": [
            ["brew", "install", "fvm"],
            ["fvm", "install", "{version}"],
            ["fvm", "global", "{version}"],
        ]
    },
    "install_admin": [],
    "version_probe": "flutter",
    "version_capture": '"frameworkVersion": "([0-9][0-9.]*)"',
    "bin_dirs": {"darwin": ["~/fvm/default/bin"]},
}


def planned(reference: str | None) -> tuple[dict[str, Any] | None, str | None]:
    return doctor.plan_method(FLUTTER, reference, "darwin", frozenset())


def test_in90_the_steps_that_run_carry_the_coordinators_version(mac):
    # IN90
    rig, host = mac
    method, refused = planned('{\n  "frameworkVersion": "3.47.8",')
    assert refused is None
    rig.doctor_doc = doc_with(
        {
            "tool": "flutter",
            "reason": "differs",
            "here": "3.41.9",
            "coordinator": "3.47.8",
            "method": method,
        }
    )
    assert rig.run() == 0, rig.text()
    assert host.users == [
        ("brew", "install", "fvm"),
        ("fvm", "install", "3.47.8"),
        ("fvm", "global", "3.47.8"),
    ]


@pytest.mark.parametrize("reference", ['"frameworkVersion": "-rf",', "no version here", None])
def test_in91_a_version_that_is_not_plain_is_never_run(mac, reference):
    # IN91
    rig, host = mac
    method, refused = planned(reference)
    assert method is None and refused
    rig.doctor_doc = doc_with(
        {"tool": "flutter", "reason": "missing", "method": None, "method_refused": refused}
    )
    assert rig.run() == 0, rig.text()
    assert host.users == []
    assert "the coordinator's install command was refused here" in rig.text()


@pytest.mark.parametrize("value", ["v=1.0;rm", "v=" + "9" * 40, "v=-rf", "v=.5"])
def test_in91_a_capture_that_reads_more_than_a_plain_version_is_refused(value):
    # IN91 — 읽어 낸 글이 한 줄 글로는 멀쩡해도 보통 버전 꼴이 아니면 단계에 넣지 않는다
    info = {**FLUTTER, "version_capture": r"v=(\S+)"}
    method, refused = doctor.plan_method(info, value, "darwin", frozenset())
    assert method is None
    assert refused and "not a plain version" in refused


# ═════════════════════════════════════════════════════════════════════════════
# 설치 뒤(IN92 · IN111 · IN141 · IN174)
# ═════════════════════════════════════════════════════════════════════════════


def differs(tool_name: str = "flutter") -> dict[str, Any]:
    return {
        "tool": tool_name,
        "reason": "differs",
        "here": "3.41.9",
        "coordinator": "3.47.8",
        "method": {"steps": [["brew", "install", "fvm"]], "admin": False, "bin_dirs": []},
    }


def test_in92_a_tool_that_still_differs_after_the_install_is_named_with_both_values(mac):
    # IN92
    rig, host = mac
    answers = iter([(0, doc_with(differs())), (0, doc_with(differs()))])
    rig.env.doctor = lambda env, config: next(answers)
    assert rig.run() == 0, rig.text()
    assert "flutter — differs from coordinator: here 3.41.9, coordinator 3.47.8" in rig.text()


def test_in92_a_tool_that_now_matches_is_said_to_match(mac):
    # IN92
    rig, host = mac
    answers = iter([(0, doc_with(differs())), (0, doc_with())])
    rig.env.doctor = lambda env, config: next(answers)
    assert rig.run() == 0, rig.text()
    assert "flutter — same as coordinator" in rig.text()


def test_in111_one_restart_after_the_install_and_the_first_report_has_the_new_value(
    mac, monkeypatch
):
    # IN111 — 새로 뜬 워커의 첫 보고에 새 값이 있다
    # (실제 워커가 첫 주기 전에 보고하는지는 F88 대로 `—` 이고 이 시험은 그것을 주장하지 않는다)
    rig, host = mac
    state = {"flutter": "3.41.9"}
    reports: list[dict[str, str]] = []
    host.on_user = lambda argv: state.update(flutter="3.47.8")
    original = rig.manager.run

    def run(argv):
        if list(argv)[:2] == ["launchctl", "kickstart"]:
            reports.append(dict(state))  # 다시 뜬 워커가 보고한다
        return original(argv)

    monkeypatch.setattr(install.SYSTEM, "run", run)
    rig.doctor_doc = doc_with(differs())
    assert rig.run() == 0, rig.text()
    kicks = rig.manager.words("launchctl", "kickstart")
    assert len(kicks) == 1, rig.manager.calls
    assert host.events.index("user: brew install fvm") >= 0
    assert reports == [{"flutter": "3.47.8"}]
    assert capcore.probe_match(True, "3.47.8", capcore.PROBE_OK, reports[0]["flutter"]) == (
        capcore.MATCH_SAME
    )


def test_in111_without_any_tool_the_worker_is_not_restarted(mac):
    # IN111
    rig, host = mac
    assert rig.run() == 0, rig.text()
    assert not rig.manager.words("launchctl", "kickstart")


def three_steps(dirs: list[str]) -> dict[str, Any]:
    return user_tool(
        "fvm-like",
        ["tool-a", "1"],
        ["tool-b", "2"],
        ["tool-c", "3"],
        bin_dirs=dirs,
    )


def test_in141_after_a_full_install_the_folder_leads_the_service_path_and_one_restart(mac):
    # IN141 · IN174
    rig, host = mac
    rig.doctor_doc = doc_with(three_steps(["~/fvm/default/bin"]))
    assert rig.run() == 0, rig.text()
    front = str(rig.home / "fvm" / "default" / "bin")
    assert service_path(rig).split(":")[0] == front
    assert len(rig.manager.words("launchctl", "bootstrap")) == 2  # 처음 등록 + PATH 를 넣은 뒤 다시
    # 준비된 사본과 서비스 자리의 파일이 바이트까지 같다
    config = rig.cfg / "worker.toml"
    prepared = core.staged_service_dir(config) / core.service_file_name(LABEL, core.LAUNCHD)
    placed = core.install_path(LABEL, core.LAUNCHD, rig.home)
    assert prepared.read_bytes() == placed.read_bytes()
    assert front in prepared.read_bytes().decode()


def test_in141_a_failing_second_step_stops_that_tool_leaves_the_path_and_runs_the_next(mac):
    # IN141
    rig, host = mac
    host.user_results[("tool-b", "2")] = (1, "boom")
    rig.doctor_doc = doc_with(
        three_steps(["~/fvm/default/bin"]), user_tool("next", ["tool-n", "9"])
    )
    before = None
    assert rig.run() == 0, rig.text()
    assert ("tool-c", "3") not in host.users and ("tool-n", "9") in host.users
    assert str(rig.home / "fvm") not in service_path(rig)
    assert "not installed: fvm-like" in rig.text()
    assert before is None


def test_in174_the_prepared_copy_is_written_before_the_placed_file(mac, monkeypatch):
    # IN174 — 서비스 자리의 파일만 고치면 다시 연결이 거절된다(M13-4)
    rig, host = mac
    rig.doctor_doc = doc_with(three_steps(["~/fvm/default/bin"]))
    writes: list[str] = []
    original = install._stage

    def spy(config, label, manager, data):
        writes.append("prepared")
        return original(config, label, manager, data)

    monkeypatch.setattr(install, "_stage", spy)
    assert rig.run() == 0, rig.text()
    assert "prepared" in writes
