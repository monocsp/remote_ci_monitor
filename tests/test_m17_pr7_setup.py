"""M17 PR7 — `rcm setup --role coordinator|coordinator-worker` 가 Windows 에서 서비스를 올린다
(`docs/m17-workplan.md` §4.5, WM39 · WM42 · WM43 · WM44 · WM45 · WM90 · WM126 · WM138).

바깥 세계는 가짜다: 승격(`world.elevate`)은 요청을 모으고 정해 둔 결과를 돌려준다. 진짜 UAC ·
작업 스케줄러 · 방화벽 · 망 범주는 건드리지 않고, 모든 자리(HOME · USERPROFILE · LOCALAPPDATA ·
APPDATA · ProgramData · XDG)는 임시 폴더다.
"""

from __future__ import annotations

import io
import os
import re
import subprocess
import tomllib
from pathlib import Path

import pytest

from remote_ci_monitor import elevated, setup, winapi
from remote_ci_monitor.core import setup as core

SID = "S-1-5-21-1-2-3-1001"
OTHER = "S-1-5-21-9-9-9-2002"
PYTHONW = r"C:\Tools\rcm venv\Scripts\pythonw.exe"
LABEL = "com.example.rcm-server-test"
GUID = "{1A2B3C4D-5E6F-7081-92A3-B4C5D6E7F801}"
CAFE = "Cafe 한글"
PORT = 18790
KEPT = (elevated.NetworkChange(guid=GUID, name=CAFE),)


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    h = tmp_path / "home"
    h.mkdir()
    for name in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(name, str(h))
    for name, sub in (
        ("XDG_CONFIG_HOME", "xdg-config"),
        ("XDG_DATA_HOME", "xdg-data"),
        ("XDG_STATE_HOME", "xdg-state"),
        ("XDG_CACHE_HOME", "xdg-cache"),
        ("LOCALAPPDATA", "local"),
        ("APPDATA", "roaming"),
        ("ProgramData", "programdata"),
    ):
        monkeypatch.setenv(name, str(tmp_path / sub))
    for name in (
        "RCM_CONFIG",
        "RCM_SERVER",
        "RCM_TOKEN",
        "RCM_WORKER_TOKEN",
        "RCM_SERVER_DATA_DIR",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    # POSIX 호스트의 시험 경로(`/tmp/…`)도 절대 경로로 받는다 — 제품은 드라이브 글자만 받는다
    if os.name != "nt":
        monkeypatch.setattr(elevated, "_CONFIG", re.compile(r"[A-Za-z]:[\\/]|/"))
    return h


@pytest.fixture
def no_commands(monkeypatch) -> list:
    """setup 이 띄우려 한 프로그램. 하나도 띄우지 않는다."""
    ran: list = []

    def refuse(argv, *a, **k):
        ran.append(argv)
        raise AssertionError(f"setup started {argv}")

    monkeypatch.setattr(subprocess, "run", refuse)
    monkeypatch.setattr(subprocess, "Popen", refuse)
    return ran


def profile(category="Public", name=CAFE, guid=GUID, index=7) -> dict:
    return {"guid": guid, "name": name, "category": category, "index": index}


class Win:
    """Windows 인 척하는 바깥 세계. 승격 요청은 `requests` 에, 일어난 일의 차례는 `events` 에."""

    def __init__(
        self, tmp_path: Path, *, answers=None, profiles=None, xml=None, outcome=None, **kw
    ):
        self.out, self.err = io.StringIO(), io.StringIO()
        self.requests: list[elevated.Request] = []
        self.events: list[str] = []
        self.cleared = 0
        self.root = tmp_path
        self.config = tmp_path / "cfg" / "server.toml"
        self.service = tmp_path / "cfg" / "service" / f"{LABEL}.xml"
        self.marked = kw.pop("marked", False)
        self.recorded = kw.pop("recorded", [])
        self.carried = kw.pop("carried", 7)  # 서버의 bind 주소를 가진 인터페이스 색인
        self.bound: list[str] = []
        self.counted = kw.pop(
            "counted", []
        )  # §4.6 이 세는 인터페이스 색인(와일드카드 bind 의 마지막 길)
        self.profile_list = [] if profiles is None else profiles
        self.xml = xml
        self.outcome = outcome or (
            lambda req: elevated.Outcome(
                0,
                ["registered the task", "made the firewall rule rcm-tcp-18790"],
                ["registered the task", "made the firewall rule rcm-tcp-18790"],
            )
        )

        def elevate(req):
            self.events.append("elevate")
            self.err_at_elevate = self.err.getvalue()
            self.requests.append(req)
            return self.outcome(req)

        def read_profiles():
            self.events.append("profiles")
            return list(self.profile_list)

        def task_xml(label):
            self.events.append("task_xml")
            return self.xml

        def clear():
            self.cleared += 1

        def bind_index(host):
            self.bound.append(host)
            if isinstance(self.carried, BaseException):
                raise self.carried
            return self.carried

        fields = {
            "platform": "win32",
            "stdin": io.StringIO("" if answers is None else "\n".join(answers) + "\n"),
            "stdout": self.out,
            "stderr": self.err,
            "interactive": lambda: answers is not None,
            "addresses": lambda: ["192.0.2.5"],
            "is_local_address": lambda a: True,
            "port_in_use": lambda host, port: False,
            "service_loaded": lambda manager, label: False,
            "host_facts": lambda: {"os": "windows", "arch": "x86_64", "root": False},
            "find_rcm": lambda: (Path(r"C:\Tools\rcm venv\Scripts\rcm.exe"), False),
            "services": lambda: [],
            "base_prefix": r"C:\Program Files\Python312",
            "task_user": lambda: SID,
            "pythonw": lambda: PYTHONW,
            "elevate": elevate,
            "profiles": read_profiles,
            "task_xml": task_xml,
            "revert_wanted": lambda: self.marked,
            "clear_revert": clear,
            "bind_index": bind_index,
            "recorded_networks": lambda: list(self.recorded),
            "counted_indexes": lambda: list(self.counted),
            # 진짜 작업 스케줄러 · 인터페이스 목록을 읽지 않는다(PR8 라운드 1)
            "windows_tasks": lambda: [],
            "active_adapters": lambda: [],
        }
        fields.update(kw)
        self.world = setup.World(**fields)

    def argv(self, role="coordinator-worker", *extra: str) -> list[str]:
        return [
            "--role",
            role,
            "--bind",
            "127.0.0.1",
            "--port",
            str(PORT),
            "--data-dir",
            str(self.root / "data"),
            "--config",
            str(self.config),
            "--service-file",
            str(self.service),
            "--label",
            LABEL,
            "--no-advertise",
            *extra,
        ]

    def setup(self, role="coordinator-worker", *extra: str, yes=True) -> int:
        argv = self.argv(role, *extra)
        if yes:
            argv.append("--yes")
        return setup.run(setup.build_parser().parse_args(argv), self.world)

    @property
    def text(self) -> str:
        return self.out.getvalue() + self.err.getvalue()


def the_xml(**kw) -> bytes:
    args = dict(
        command=PYTHONW,
        arguments=core.keeper_arguments(r"C:\cfg\server.toml", "serve"),
        user=SID,
        label=LABEL,
        role="server",
    )
    args.update(kw)
    return core.task_xml(**args)


# ── 한 번의 승격 (WM39 · WM43) ───────────────────────────────────────────────


@pytest.mark.parametrize("role", ["coordinator", "coordinator-worker"])
def test_wm39_a_server_role_hands_one_request_to_one_administrator_step(
    home, tmp_path, no_commands, role
):
    win = Win(tmp_path)
    assert win.setup(role) == 0, win.err.getvalue()
    (req,) = win.requests
    assert req.mode == "setup" and re.fullmatch(r"[0-9a-f]{32}", req.run_id)
    assert req.user_sid == SID and req.port == PORT and req.revert is False
    (spec,) = req.tasks
    assert (spec.label, spec.role, spec.user, spec.command) == (LABEL, "server", SID, PYTHONW)
    assert spec.arguments == tuple(core.keeper_arguments(win.config, "serve"))
    assert elevated.problem(req) is None
    assert no_commands == []


def test_wm39_a_coordinator_worker_is_one_config_with_lanes_and_one_task(home, tmp_path):
    win = Win(tmp_path)
    assert win.setup("coordinator-worker") == 0
    lanes = tomllib.loads(win.config.read_text(encoding="utf-8"))["server"]["lanes"]
    assert lanes >= 1
    assert len(win.requests[0].tasks) == 1
    win = Win(tmp_path / "second")
    (tmp_path / "second").mkdir()
    assert win.setup("coordinator") == 0
    assert tomllib.loads(win.config.read_text(encoding="utf-8"))["server"]["lanes"] == 0


def test_wm39_the_staged_task_file_starts_the_keeper_as_a_server(home, tmp_path):
    win = Win(tmp_path)
    assert win.setup() == 0
    facts = core.task_facts(win.service.read_bytes())
    assert facts.command == PYTHONW and facts.user == SID
    assert facts.arguments == tuple(core.keeper_arguments(win.config, "serve"))
    assert (facts.logon, facts.run_level) == ("S4U", "LeastPrivilege")
    assert b"remote_ci_monitor server" in win.service.read_bytes().replace(b"\x00", b"")


def test_wm43_the_firewall_port_is_the_port_of_the_config(home, tmp_path):
    win = Win(tmp_path)
    assert win.setup("coordinator", "--port", "9001") == 0
    assert win.requests[0].port == 9001
    assert tomllib.loads(win.config.read_text(encoding="utf-8"))["server"]["port"] == 9001


def test_wm39_the_summary_names_what_the_step_did_and_the_next_steps(home, tmp_path):
    win = Win(tmp_path)
    assert win.setup() == 0
    text = win.text
    assert "registered the task" in text and "made the firewall rule rcm-tcp-18790" in text
    assert "token" in text and "doctor" in text
    assert "setup registers nothing" not in text  # 승격 단계가 등록했다
    assert f"schtasks /Query /TN '{LABEL}'" in text  # 나중에 보는 줄


def test_wm39_a_worker_role_never_asks_for_the_administrator_step(home, tmp_path, no_commands):
    win = Win(tmp_path)
    argv = ["--role", "worker", "--yes", "--server", "http://192.0.2.10:8790", "--pool", "win"]
    argv += ["--lanes", "1", "--label", LABEL, "--config", str(tmp_path / "w" / "worker.toml")]
    argv += ["--service-file", str(tmp_path / "w" / "task.xml")]
    assert setup.run(setup.build_parser().parse_args(argv), win.world) == 0
    assert win.requests == [] and "profiles" not in win.events


@pytest.mark.parametrize("platform", ["darwin", "linux"])
def test_wm39_other_platforms_are_unchanged(home, tmp_path, platform):
    win = Win(tmp_path, platform=platform, elevate=lambda req: pytest.fail("no elevation here"))
    assert win.setup() == 0
    assert win.requests == []
    # 서비스 파일은 그 플랫폼의 것이다 — 있어야 하고, 내용은 그 플랫폼이 읽는 글이다(R5)
    assert win.service.is_file(), "the service file was not written"
    data = win.service.read_bytes()
    assert b"<Task" not in data and b"RegistrationTrigger" not in data
    if platform == "darwin":
        import plistlib

        plist = plistlib.loads(data)
        assert plist["Label"] == LABEL and plist["RunAtLoad"] is True
        assert plist["ProgramArguments"][1:] == ["serve", "--config", str(win.config)]
    else:
        text = data.decode("utf-8")
        (start,) = [ln for ln in text.splitlines() if ln.startswith("ExecStart=")]
        assert "serve --config" in start and "server.toml" in start
        assert f"Description=remote_ci_monitor job server ({LABEL})" in text
        assert "[Service]" in text and "WantedBy=default.target" in text


def test_a_store_python_writes_nothing_for_a_server_either(home, tmp_path):
    win = Win(
        tmp_path, base_prefix=r"C:\Program Files\WindowsApps\PythonSoftwareFoundation.Python.3.12"
    )
    assert win.setup() == 1
    assert not win.config.exists() and win.requests == []


def test_without_pythonw_a_server_setup_writes_nothing(home, tmp_path):
    win = Win(tmp_path, pythonw=lambda: None)
    assert win.setup() == 1
    assert not win.config.exists() and win.requests == []


# ── 망 범주(WM44 · WM90) ─────────────────────────────────────────────────────


def test_wm44_a_public_network_is_asked_about_before_anything_is_changed(home, tmp_path):
    win = Win(tmp_path, answers=["y"], profiles=[profile()])
    assert win.setup(yes=False) == 0, win.err.getvalue()
    assert "Public" in win.err_at_elevate and CAFE in win.err_at_elevate  # 답한 뒤에야 승격
    (req,) = win.requests
    assert req.network == (elevated.NetworkChange(guid=GUID, name=CAFE),)


def test_wm90_no_leaves_the_category_and_warns_that_others_may_not_reach_the_server(home, tmp_path):
    win = Win(tmp_path, answers=["n"], profiles=[profile()])
    assert win.setup(yes=False) == 0
    assert win.requests[0].network == ()
    assert "may not reach" in win.text and CAFE in win.text


def test_wm44_the_default_answer_is_no(home, tmp_path):
    win = Win(tmp_path, answers=[""], profiles=[profile()])
    assert win.setup(yes=False) == 0
    assert win.requests[0].network == ()


def test_wm44_yes_flag_never_asks_and_says_the_network_stays_public(home, tmp_path):
    win = Win(tmp_path, profiles=[profile()])
    assert win.setup() == 0
    assert win.requests[0].network == ()
    assert "Public" in win.err.getvalue() and "not changed" in win.err.getvalue()
    assert win.world.stdin.read() == ""  # 아무것도 읽지 않았다


OTHER_GUID = "{00000000-0000-0000-0000-000000000009}"
HOTEL = profile(name="Hotel", guid=OTHER_GUID, index=9)


def test_s3_only_the_network_that_carries_the_server_is_asked_about(home, tmp_path):
    win = Win(tmp_path, answers=["y"], profiles=[profile(), HOTEL])
    assert win.setup(yes=False) == 0
    assert win.requests[0].network == (elevated.NetworkChange(guid=GUID, name=CAFE),)
    assert win.err.getvalue().count("(y/n)") == 1
    assert "Hotel" not in win.err_at_elevate  # 질문은 그 망 하나만 말한다
    assert "Hotel" in win.err.getvalue() and "left alone" in win.err.getvalue()


def test_s3_the_bind_address_picks_the_interface(home, tmp_path):
    win = Win(tmp_path, answers=["y"], profiles=[profile(), HOTEL], carried=9)
    assert win.setup(yes=False) == 0
    assert win.requests[0].network == (elevated.NetworkChange(guid=OTHER_GUID, name="Hotel"),)
    assert win.bound == ["127.0.0.1"]
    win = Win(tmp_path / "second", answers=["n"], profiles=[profile()])
    (tmp_path / "second").mkdir()
    assert win.setup("coordinator", "--bind", "0.0.0.0", yes=False) == 0
    assert win.bound == ["0.0.0.0"]


@pytest.mark.parametrize("carried", [None, OSError("GetAdaptersAddresses failed")])
def test_s3_when_the_carrying_network_cannot_be_told_nothing_is_asked_or_changed(
    home, tmp_path, carried
):
    win = Win(tmp_path, answers=[], profiles=[profile(), HOTEL], carried=carried)
    assert win.setup(yes=False) == 0
    assert win.requests[0].network == () and "(y/n)" not in win.err.getvalue()
    text = win.err.getvalue()
    assert "could not tell which network carries" in text and CAFE in text and "Hotel" in text


def test_s3_a_carrying_interface_without_a_public_network_asks_nothing(home, tmp_path):
    win = Win(tmp_path, answers=[], profiles=[profile("Private"), HOTEL], carried=7)
    assert win.setup(yes=False) == 0
    assert win.requests[0].network == () and "(y/n)" not in win.err.getvalue()
    assert "Hotel" in win.err.getvalue() and "left alone" in win.err.getvalue()


def test_s3_with_yes_the_other_public_networks_are_named_too(home, tmp_path):
    win = Win(tmp_path, profiles=[profile(), HOTEL])
    assert win.setup() == 0
    assert win.requests[0].network == ()
    assert CAFE in win.err.getvalue() and "Hotel" in win.err.getvalue()


def test_s3_the_default_hook_finds_the_adapter_that_holds_the_bind_address(monkeypatch):
    seen = [
        winapi.Adapter("Wi-Fi", 7, 71, "192.0.2.5", True),
        winapi.Adapter("Ethernet", 9, 6, "192.0.2.77", True),
        winapi.Adapter("Off", 11, 6, "192.0.2.99", False),
    ]
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "ipv4_adapters", lambda: seen)
    monkeypatch.setattr(setup, "_default_route_address", lambda: "192.0.2.77")
    assert setup._bind_index("192.0.2.5") == 7
    assert setup._bind_index("0.0.0.0") == 9  # 기본 경로의 인터페이스
    assert setup._bind_index("192.0.2.99") is None  # 꺼진 인터페이스
    assert setup._bind_index("192.0.2.1") is None
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    assert setup._bind_index("192.0.2.5") is None


def test_wm44_a_private_or_domain_network_is_not_asked_about(home, tmp_path):
    win = Win(tmp_path, answers=[], profiles=[profile("Private"), profile("DomainAuthenticated")])
    assert win.setup(yes=False) == 0
    assert win.requests[0].network == () and "(y/n)" not in win.err.getvalue()


def test_wm44_a_network_that_cannot_be_read_is_left_and_said(home, tmp_path):
    def broken():
        raise OSError("PowerShell did not answer")

    win = Win(tmp_path)
    win.world.profiles = broken
    assert win.setup() == 0
    assert win.requests[0].network == () and "PowerShell did not answer" in win.err.getvalue()


def test_wm44_a_network_name_with_control_characters_is_shown_clean(home, tmp_path):
    win = Win(tmp_path, answers=["n"], profiles=[profile(name="Evil\x1b[2J\nname")])
    assert win.setup(yes=False) == 0
    assert "\x1b" not in win.err.getvalue()


# ── 승격이 안 될 때(WM45 · WM154) ─────────────────────────────────────────────


def test_wm45_a_no_at_the_prompt_writes_nothing_and_exits_1(home, tmp_path):
    def refused(req):
        line = "the administrator rights were refused, so nothing was changed"
        return elevated.Outcome(1, [line], refused=True)

    win = Win(tmp_path, outcome=refused)
    assert win.setup() == 1
    assert not win.config.exists() and not win.service.exists()
    assert "refused" in win.err.getvalue() and "nothing was changed" in win.err.getvalue()


def test_wm45_a_step_that_changed_nothing_leaves_the_files_as_they_were(home, tmp_path):
    win = Win(tmp_path)
    win.config.parent.mkdir(parents=True)
    win.config.write_text("# mine\n", encoding="utf-8")

    def failed(req):
        return elevated.Outcome(1, ["cannot make the firewall rule"], failed=["x"])

    win.outcome = failed
    assert win.setup("coordinator-worker", "--force", "config") == 1
    assert win.config.read_text(encoding="utf-8") == "# mine\n"
    assert not win.service.exists()


def test_wm154_a_step_that_stopped_part_way_keeps_the_files_and_says_so(home, tmp_path):
    def part(req):
        stopped = "cannot make the firewall rule rcm-tcp-18790 (stopped)"
        return elevated.Outcome(
            1, ["registered the task", stopped], ["registered the task"], [stopped]
        )

    win = Win(tmp_path, outcome=part)
    assert win.setup() == 1
    assert win.config.exists() and win.service.exists()  # 등록된 작업이 이 설정을 가리킨다
    text = win.err.getvalue()
    assert "registered the task" in text and "stopped" in text and "--force" in text


# ── 같은 이름의 다른 작업(WM42) ───────────────────────────────────────────────


def test_wm42_a_task_of_that_name_with_another_program_stops_before_anything_is_written(
    home, tmp_path
):
    win = Win(tmp_path, xml=the_xml(command=r"C:\Evil\pythonw.exe"))
    assert win.setup() == 1
    assert win.requests == [] and not win.config.exists() and not win.service.exists()
    text = win.err.getvalue()
    assert f"schtasks /Delete /TN {LABEL}" in text and f"schtasks /End /TN {LABEL}" in text
    assert "program" in text


def test_wm42_a_task_of_another_account_stops_too(home, tmp_path):
    win = Win(tmp_path, xml=the_xml(user=OTHER))
    assert win.setup() == 1
    assert win.requests == [] and "account" in win.err.getvalue()


def test_wm42_the_same_task_is_not_a_conflict(home, tmp_path):
    win = Win(tmp_path)
    win.xml = core.task_xml(
        command=PYTHONW,
        arguments=core.keeper_arguments(win.config, "serve"),
        user=SID,
        label=LABEL,
        role="server",
    )
    assert win.setup() == 0
    assert len(win.requests) == 1


def test_wm42_a_task_that_cannot_be_read_is_left_to_the_administrator_step(home, tmp_path):
    def unreadable(label):
        raise OSError("access denied")

    win = Win(tmp_path, task_xml=unreadable)
    assert win.setup() == 0
    assert len(win.requests) == 1


# ── 되돌리기 표시(WM126 · WM138) ──────────────────────────────────────────────


def test_wm126_the_revert_mark_asks_the_step_to_revert_and_is_cleared_after_success(home, tmp_path):
    win = Win(tmp_path, marked=True)
    assert win.setup() == 0
    assert win.requests[0].revert is True and win.cleared == 1


def test_wm126_the_mark_stays_when_the_step_fails(home, tmp_path):
    win = Win(tmp_path, marked=True, outcome=lambda req: elevated.Outcome(1, ["no"], failed=["no"]))
    assert win.setup() == 1
    assert win.cleared == 0


def test_wm126_without_a_mark_nothing_is_reverted_or_cleared(home, tmp_path):
    win = Win(tmp_path)
    assert win.setup() == 0
    assert win.requests[0].revert is False and win.cleared == 0


def test_wm138_the_mark_is_a_yes_or_no_never_content(home, tmp_path, monkeypatch):
    state = Path(setup.paths.state_dir(xdg=False, name="revert-wanted"))
    assert setup.revert_wanted() is False
    state.mkdir(parents=True, exist_ok=True)
    (state / "revert-wanted").write_text(
        '{"rules": ["*"], "profile": {"guid": "x"}}', encoding="utf-8"
    )
    assert setup.revert_wanted() is True
    setup.clear_revert()
    assert not (state / "revert-wanted").exists()
    setup.clear_revert()  # 없어도 조용하다


def test_wm138_the_default_hooks_do_not_touch_this_machine_when_not_windows(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    assert setup._profiles() == []
    assert setup._task_xml("x") is None
    out = setup._elevate(elevated.Request(run_id="a" * 32, user_sid=SID))
    assert out.code == 1 and "Windows" in "\n".join(out.lines)


# ══ 라운드 1 검토 (F1 · S1 · S5) ═══════════════════════════════════════════════


def test_f1_a_missing_summary_keeps_the_files_and_says_the_result_is_unknown(home, tmp_path):
    def silent(req):  # 승격된 쪽이 돌았지만 이 실행의 요약을 남기지 않았다
        return elevated.launch(
            req,
            run_elevated=lambda program, arguments: 0,
            python="py",
            environ={"ProgramData": str(tmp_path / "pd")},
        )

    win = Win(tmp_path, elevate=silent)
    assert win.setup() == 1
    assert win.config.exists() and win.service.exists()  # 작업이 이미 있을 수 있다 — 지우지 않는다
    text = win.err.getvalue()
    assert "result unknown" in text and "rcm doctor" in text and "setup" in text
    assert "nothing was changed" not in text


def test_f1_a_refusal_still_gives_the_files_back_but_an_unknown_result_does_not(home, tmp_path):
    unknown = elevated.Outcome(1, ["result unknown: no summary"], unknown=True)
    win = Win(tmp_path, outcome=lambda req: unknown)
    assert win.setup() == 1
    assert win.config.exists() and win.service.exists()
    refused = elevated.Outcome(1, ["refused"], refused=True)
    other = Win(tmp_path / "other", outcome=lambda req: refused)
    (tmp_path / "other").mkdir()
    assert other.setup() == 1
    assert not other.config.exists() and not other.service.exists()


def test_s1_the_installer_reads_the_summary_where_windows_says_programdata_is(home, monkeypatch):
    seen: dict = {}
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "program_data_folder", lambda: r"C:\PD")
    monkeypatch.setenv("ProgramData", r"C:\Poison")
    monkeypatch.setattr(
        elevated, "launch", lambda req, **kw: seen.update(kw) or elevated.Outcome(0)
    )
    assert setup._elevate(elevated.Request(run_id="a" * 32, user_sid=SID)).code == 0
    assert seen["environ"] == {"ProgramData": r"C:\PD"}


def test_s1_when_windows_does_not_name_programdata_nothing_is_started(home, monkeypatch):
    def broken():
        raise OSError("no answer")

    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "program_data_folder", broken)
    monkeypatch.setattr(elevated, "launch", lambda *a, **k: pytest.fail("started"))
    out = setup._elevate(elevated.Request(run_id="a" * 32, user_sid=SID))
    assert out.code == 1 and elevated.NOT_RUN in " ".join(out.lines)


MADE = {"guid": GUID, "name": CAFE, "before": "Public", "after": "Private", "state": "changed"}


def test_s5_a_revert_that_would_make_the_server_network_public_is_asked_about_once(home, tmp_path):
    win = Win(tmp_path, marked=True, recorded=[MADE], answers=["y"], profiles=[profile("Private")])
    assert win.setup(yes=False) == 0
    (req,) = win.requests
    assert req.revert is True and req.keep == KEPT and req.network == ()
    assert win.err.getvalue().count("(y/n)") == 1
    assert "Private" in win.err_at_elevate and "Public" in win.err_at_elevate
    assert win.cleared == 1


def test_s5_no_lets_the_revert_run_and_warns_that_the_server_cannot_be_reached(home, tmp_path):
    win = Win(tmp_path, marked=True, recorded=[MADE], answers=["n"], profiles=[profile("Private")])
    assert win.setup(yes=False) == 0
    assert win.requests[0].keep == ()
    assert "Public" not in win.err_at_elevate.split("(y/n)")[-1]  # 답한 뒤에야 경고가 나온다
    text = win.err.getvalue()
    assert f"the network {CAFE} is Public" in text and "cannot be reached" in text


def test_s5_without_questions_the_network_stays_private_and_the_run_says_so(home, tmp_path):
    win = Win(tmp_path, marked=True, recorded=[MADE], profiles=[profile("Private")])
    assert win.setup() == 0
    assert win.requests[0].keep == KEPT
    assert "stays Private" in win.err.getvalue() and win.world.stdin.read() == ""


@pytest.mark.parametrize(
    "case",
    ["not marked", "other interface", "category changed since", "other name", "unreadable"],
)
def test_s5_nothing_is_asked_when_the_revert_would_not_make_the_server_network_public(
    home, tmp_path, case
):
    kw = dict(marked=True, recorded=[MADE], answers=[], profiles=[profile("Private")])
    if case == "not marked":
        kw["marked"] = False
    elif case == "other interface":
        kw["carried"] = 9
    elif case == "category changed since":
        kw["profiles"] = [profile("DomainAuthenticated")]
    elif case == "other name":
        kw["recorded"] = [{**MADE, "name": "Another"}]
    else:
        kw["recorded"] = ["not a record", {"guid": 7}]
    win = Win(tmp_path, **kw)
    assert win.setup(yes=False) == 0
    assert win.requests[0].keep == () and "(y/n)" not in win.err.getvalue()


def test_s5_an_unreadable_record_is_not_no_record(home, tmp_path):
    # R4 H8: 읽을 수 없는 기록으로는 어느 망을 둘지 모른다 — 이번에는 어느 망도 되돌리지 않는다
    def broken():
        raise OSError("not trusted")

    win = Win(tmp_path, marked=True, answers=[], profiles=[profile("Private")])
    win.world.recorded_networks = broken
    assert win.setup(yes=False) == 0
    assert win.requests[0].keep == () and win.requests[0].keep_all is True
    assert win.cleared == 0 and "rcm setup --revert-network" in win.err.getvalue()


def test_s5_the_default_record_hook_reads_the_trusted_record(home, monkeypatch):
    seen = []
    doc = {"network": {"profiles": [MADE, "x"]}}
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "program_data_folder", lambda: r"C:\PD")
    monkeypatch.setattr(
        setup.installed, "read_checked", lambda environ=None, **kw: seen.append(environ) or doc
    )
    assert setup._recorded_networks() == [MADE]
    assert seen == [{"ProgramData": r"C:\PD"}]
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    assert setup._recorded_networks() == []


# ── R2-3 · R2-4 · R2-6 ───────────────────────────────────────────────────────

UNKNOWN_SERVER_NETWORK = [
    pytest.param({"carried": None}, id="bind-index-none"),
    pytest.param({"carried": OSError("GetAdaptersAddresses failed")}, id="bind-index-oserror"),
    pytest.param({"profiles": []}, id="no-profiles"),
]


def unknown_win(tmp_path, case, **kw):
    given = {"marked": True, "recorded": [MADE], "profiles": [profile("Private")], **case, **kw}
    return Win(tmp_path, **given)


@pytest.mark.parametrize("case", UNKNOWN_SERVER_NETWORK)
def test_r23_a_revert_with_an_unknown_server_network_asks_once_and_keeps_private(
    home, tmp_path, case
):
    win = unknown_win(tmp_path, case, answers=[""])  # 그냥 엔터 — 기본은 「Private 로 둔다」
    assert win.setup(yes=False) == 0
    (req,) = win.requests
    assert req.revert is True and req.keep == KEPT
    assert win.err.getvalue().count("(y/n)") == 1
    assert "could not tell which network carries" in win.err_at_elevate


@pytest.mark.parametrize("case", UNKNOWN_SERVER_NETWORK)
def test_r23_with_yes_the_recorded_network_stays_private_and_a_line_says_so(home, tmp_path, case):
    win = unknown_win(tmp_path, case)
    assert win.setup() == 0
    assert win.requests[0].keep == KEPT
    text = win.err.getvalue()
    assert "stays Private" in text and CAFE in text and "(y/n)" not in text


@pytest.mark.parametrize("case", UNKNOWN_SERVER_NETWORK)
def test_r23_answering_no_lets_the_revert_run_and_warns_afterwards(home, tmp_path, case):
    win = unknown_win(tmp_path, case, answers=["n"])
    assert win.setup(yes=False) == 0
    assert win.requests[0].keep == ()
    assert "Public again" in win.err.getvalue()
    assert "Public again" not in win.err_at_elevate.split("(y/n)")[-1]


def test_r23_an_unreadable_profile_list_is_unknown_too(home, tmp_path):
    def broken():
        raise OSError("PowerShell did not answer")

    win = unknown_win(tmp_path, {}, answers=[""])
    win.world.profiles = broken
    assert win.setup(yes=False) == 0
    assert win.requests[0].keep == KEPT and win.err.getvalue().count("(y/n)") == 1


@pytest.mark.parametrize("case", UNKNOWN_SERVER_NETWORK)
@pytest.mark.parametrize(
    "kw",
    [
        pytest.param({"marked": False}, id="not-marked"),
        pytest.param({"recorded": []}, id="no-record"),
        pytest.param({"recorded": [{**MADE, "state": "intent"}]}, id="never-finished"),
    ],
)
def test_r23_nothing_is_asked_when_nothing_would_be_reverted(home, tmp_path, case, kw):
    win = unknown_win(tmp_path, case, answers=[], **kw)
    assert win.setup(yes=False) == 0
    assert win.requests[0].keep == () and "(y/n)" not in win.err.getvalue()


def adapters(*rows):
    return [winapi.Adapter(*row) for row in rows]


def test_r24_a_default_route_adapter_that_is_virtual_or_tunnel_counts_as_unknown(monkeypatch):
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(setup, "_default_route_address", lambda: "100.64.0.9")
    for kind in (53, 131, 24):
        seen = adapters(
            ("Tailscale", 5, kind, "100.64.0.9", True), ("Wi-Fi", 7, 71, "192.0.2.5", True)
        )
        monkeypatch.setattr(winapi, "ipv4_adapters", lambda seen=seen: seen)
        assert setup._bind_index("0.0.0.0") is None
        assert setup._bind_index("") is None
    seen = adapters(("Ethernet", 5, 6, "100.64.0.9", True))
    monkeypatch.setattr(winapi, "ipv4_adapters", lambda: seen)
    assert setup._bind_index("0.0.0.0") == 5


def test_r24_the_counted_adapters_are_up_and_neither_virtual_tunnel_loopback_nor_link_local(
    monkeypatch,
):
    seen = adapters(
        ("Wi-Fi", 7, 71, "192.0.2.5", True),
        ("Ethernet", 8, 6, "192.0.2.6", True),
        ("Ethernet", 8, 6, "192.0.2.7", True),
        ("Tailscale", 5, 53, "100.64.0.9", True),
        ("Tunnel", 6, 131, "198.51.100.2", True),
        ("Loopback", 1, 24, "127.0.0.1", True),
        ("Off", 11, 6, "192.0.2.99", False),
        ("Linklocal", 12, 6, "169.254.3.4", True),
    )
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "ipv4_adapters", lambda: seen)
    assert setup._counted_indexes() == [7, 8]
    monkeypatch.setattr(winapi, "IS_WINDOWS", False)
    assert setup._counted_indexes() == []


def test_r24_with_a_wildcard_bind_the_one_counted_adapter_on_a_public_network_is_used(
    home, tmp_path
):
    win = Win(tmp_path, answers=["y"], profiles=[profile(), HOTEL], carried=None, counted=[7])
    assert win.setup("coordinator", "--bind", "0.0.0.0", yes=False) == 0
    assert win.requests[0].network == (elevated.NetworkChange(guid=GUID, name=CAFE),)
    assert win.err.getvalue().count("(y/n)") == 1


@pytest.mark.parametrize(
    "kw",
    [
        pytest.param({"counted": [7, 9]}, id="two-counted-adapters-on-public-networks"),
        pytest.param({"counted": []}, id="none-counted"),
        pytest.param({"counted": [8]}, id="the-counted-adapter-has-no-public-network"),
    ],
)
def test_r24_without_exactly_one_counted_public_adapter_the_wildcard_stays_unknown(
    home, tmp_path, kw
):
    win = Win(tmp_path, answers=[], profiles=[profile(), HOTEL], carried=None, **kw)
    assert win.setup("coordinator", "--bind", "0.0.0.0", yes=False) == 0
    assert win.requests[0].network == () and "(y/n)" not in win.err.getvalue()
    assert "could not tell which network carries" in win.err.getvalue()


def test_r24_an_explicit_bind_address_never_falls_back_to_the_counted_adapters(home, tmp_path):
    win = Win(tmp_path, answers=[], profiles=[profile(), HOTEL], carried=None, counted=[7])
    assert win.setup(yes=False) == 0  # --bind 127.0.0.1
    assert win.requests[0].network == () and "(y/n)" not in win.err.getvalue()


def test_r27_the_default_route_address_is_none_when_the_socket_cannot_connect(monkeypatch):
    class Probe:
        closed = False

        def connect(self, target):
            raise OSError("Network is unreachable")

        def close(self):
            Probe.closed = True

    monkeypatch.setattr(setup.socket, "socket", lambda *a, **k: Probe())
    assert setup._default_route_address() is None and Probe.closed


def test_r27_an_ipv6_wildcard_or_a_host_name_names_no_interface(monkeypatch):
    seen = adapters(("Wi-Fi", 7, 71, "192.0.2.5", True))
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winapi, "ipv4_adapters", lambda: seen)
    monkeypatch.setattr(setup, "_default_route_address", lambda: pytest.fail("asked the route"))
    assert setup._bind_index("::") is None
    assert setup._bind_index("build-machine.example") is None


def test_r26_the_warning_for_a_declined_keep_is_said_when_a_later_step_fails(home, tmp_path):
    def failed_after_the_revert(req):
        return elevated.Outcome(
            1,
            ["network x is Private again", "the firewall service is stopped"],
            ["network x is Private again"],
            ["the firewall service is stopped"],
            not_done=["the network category"],
            finished=["the revert"],
        )

    win = Win(
        tmp_path,
        marked=True,
        recorded=[MADE],
        answers=["n"],
        profiles=[profile("Private")],
        outcome=failed_after_the_revert,
    )
    assert win.setup(yes=False) == 1
    text = win.err.getvalue()
    assert "the firewall service is stopped" in text and "Public again" in text


def test_r26_a_failed_revert_does_not_say_the_network_is_public_again(home, tmp_path):
    def failed_in_the_revert(req):
        return elevated.Outcome(
            1, ["cannot read the network profiles"], [], ["cannot read the network profiles"]
        )

    win = Win(
        tmp_path,
        marked=True,
        recorded=[MADE],
        answers=["n"],
        profiles=[profile("Private")],
        outcome=failed_in_the_revert,
    )
    assert win.setup(yes=False) == 1
    assert "Public again" not in win.err.getvalue()
