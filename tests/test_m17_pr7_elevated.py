"""M17 PR7 — 승격된 단계: 작업 등록 · 방화벽 · 망 범주 · 되돌리기 (`docs/m17-workplan.md` §4.5).

승격된 쪽(`remote_ci_monitor.elevated`)은 가짜 바깥 세계(`FakeWorld`)와 가짜 접근 목록 ·
뮤텍스(`sec`) 위에서 어느 OS 에서나 돈다. 진짜 작업 스케줄러 · 방화벽 · 망 범주는 건드리지
않는다. 진짜 PowerShell 은
읽기만 하는 시험(`windows_only`)에서 쓴다. 건드리는 것은 `tmp_path` 뿐이다.
"""

from __future__ import annotations

import base64
import dataclasses
import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from m17_pr7_support import ME, Clock, make_pd, make_sec
from remote_ci_monitor import elevated, installed, winapi, winnet
from remote_ci_monitor.core import setup as core

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")

OTHER = "S-1-5-21-9-9-9-2002"
PYTHONW = r"C:\Tools\rcm venv\Scripts\pythonw.exe"
GUID = "{1A2B3C4D-5E6F-7081-92A3-B4C5D6E7F801}"
SSID = "x';$(calc);'한글 카페"
SERVER = "com.remote-ci-monitor.server"
WORKER = "com.remote-ci-monitor.worker"


@pytest.fixture
def sec(monkeypatch):
    return make_sec(monkeypatch)


@pytest.fixture
def pd(tmp_path, sec):
    return make_pd(tmp_path)


def win_error(code: int, text: str) -> OSError:
    """`winerror` 가 있는 오류 — POSIX 에서는 네 번째 값이 winerror 가 아니므로 직접 단다."""
    error = OSError(0, text)
    error.winerror = code  # type: ignore[attr-defined]
    return error


def expected_rule(name: str, /, **kw) -> dict:
    """rcm 이 만드는 규칙을 PowerShell 이 읽어 주는 모양으로."""
    port = installed.tcp_port(name)
    rule = {
        "name": name,
        "display": f"rcm {port}" if port else "rcm mdns",
        "direction": "Inbound",
        "action": "Allow",
        "enabled": "True",
        "profile": "Private, Domain",
        "protocol": "TCP" if port else "UDP",
        "local_port": str(port or 5353),
        "program": "Any",
        "remote_address": "Any",
        "local_address": "Any",
    }
    rule.update(kw)
    return rule


class FakeWorld:
    """승격된 쪽이 부르는 모든 바깥 일을 기록한다. 아무것도 진짜로 하지 않는다."""

    def __init__(self, sid: str = ME) -> None:
        self.sid = sid
        self.tasks: dict[str, bytes] = {}
        self.rules: dict[str, dict] = {}
        self.profile_list: list[dict] = []
        self.calls: list[tuple] = []
        self.fail: dict[str, BaseException] = {}
        self.sids = {"PC\\me": ME}
        self.run_fails = False
        self.states: dict[str, str] = {}
        self.end_fails = False
        #: 등록하는 순간 `RegistrationTrigger` 가 시작시킨 작업 — 스케줄러가 하는 일(M17 PR8 R4)
        self.trigger_started: list[str] = []

    def program_roots(self, sid: str) -> tuple[str, ...]:
        """rcm 이 자기 파이썬을 두는 `Programs\\rcm` — 요청한 사용자의 프로필 아래(M17 PR9b R2)"""
        return (r"C:\Users\me\AppData\Local\Programs\rcm",)

    def _maybe(self, op: str) -> None:
        if op in self.fail:
            raise self.fail[op]

    def token_sid(self) -> str:
        return self.sid

    def account_sid(self, name: str) -> str:
        try:
            return self.sids[name]
        except KeyError:
            raise OSError(0, "no such account", None, 1332) from None

    def task_xml(self, label: str) -> bytes | None:
        self.calls.append(("task_xml", label))
        self._maybe("task_xml")
        return self.tasks.get(label)

    def task_create(self, label: str, xml: bytes, replace: bool = False) -> None:
        self.calls.append(("task_create", label, replace))
        self._maybe("task_create")
        existed = label in self.tasks
        self.tasks[label] = xml
        if "RegistrationTrigger" in core.task_facts(xml).triggers:
            self.trigger_started.append(label)
        if not (replace and existed):  # 바꿔 등록해도 돌고 있던 프로세스는 그대로 돈다
            self.states[label] = "Ready"

    def task_run(self, label: str) -> bool:
        self.calls.append(("task_run", label))
        if not self.run_fails:
            self.states[label] = "Running"
        return not self.run_fails

    def task_state(self, label: str) -> str | None:
        """작업 스케줄러가 답하는 상태. 미리 놓은 작업은 돌고 있다."""
        self.calls.append(("task_state", label))
        self._maybe("task_state")
        return self.states.get(label, "Running" if label in self.tasks else None)

    def task_end(self, label: str) -> bool:
        self.calls.append(("task_end", label))
        if self.end_fails:
            return False
        if label in self.tasks:
            self.states[label] = "Ready"
        return True

    def sleep(self, seconds: float) -> None:
        self.calls.append(("sleep", seconds))

    def firewall_rule(self, name: str) -> dict | None:
        self.calls.append(("firewall_rule", name))
        self._maybe("firewall_rule")
        found = self.rules.get(name)
        return dict(found) if found else None

    def firewall_new(self, name, display, protocol, port, program="Any") -> tuple[bool, str]:
        self.calls.append(("firewall_new", name, display, protocol, port, program))
        if "firewall_new" in self.fail:
            return False, str(self.fail["firewall_new"])
        if name in self.rules:
            return False, winnet.DUPLICATE
        self.rules[name] = {
            "name": name,
            "display": display,
            "direction": "Inbound",
            "action": "Allow",
            "enabled": "True",
            "profile": "Private, Domain",
            "protocol": protocol,
            "local_port": str(port),
            "program": program,
            "remote_address": "Any",
            "local_address": "Any",  # PowerShell 이 읽어 주는 모양에는 로컬 주소가 늘 있다(G8)
        }
        return True, ""

    def firewall_remove(self, name: str | None = None, *, display: str | None = None) -> None:
        self.calls.append(("firewall_remove", name, display))
        self._maybe("firewall_remove")
        for key in list(self.rules):
            rule = self.rules[key]
            if (name is not None and key == name) or (
                display is not None and rule["display"] == display
            ):
                del self.rules[key]

    def profiles(self) -> list[dict]:
        self.calls.append(("profiles",))
        self._maybe("profiles")
        return [dict(p) for p in self.profile_list]

    def set_category(self, index, category: str) -> None:
        self.calls.append(("set_category", index, category))
        self._maybe("set_category")
        for p in self.profile_list:
            if p["index"] == index:
                p["category"] = category

    # 시험이 보는 것

    def ops(self, kind: str) -> list[tuple]:
        return [c for c in self.calls if c[0] == kind]

    def changed_anything(self) -> bool:
        return any(
            c[0] in ("task_create", "firewall_new", "firewall_remove", "set_category")
            for c in self.calls
        )


def profile(guid=GUID, name="Cafe", category="Public", index=7) -> dict:
    return {"guid": guid, "name": name, "category": category, "index": index}


def spec(label=SERVER, role="server", user=ME, **kw) -> elevated.TaskSpec:
    kw.setdefault("command", PYTHONW)
    kw.setdefault(
        "arguments",
        (
            "-m",
            "remote_ci_monitor.worker_keeper",
            "--role",
            "serve",
            "--config",
            r"C:\cfg\server.toml",
        ),
    )
    return elevated.TaskSpec(label=label, role=role, user=user, **kw)


def request(**kw) -> elevated.Request:
    kw.setdefault("run_id", "ab12cd34ef56ab12cd34ef56ab12cd34")
    kw.setdefault("user_sid", ME)
    return elevated.Request(**kw)


def store_for(pd, **kw) -> installed.Store:
    clock = Clock()
    kw.setdefault("clock", clock)
    kw.setdefault("sleep", clock.sleep)
    kw.setdefault("stamp", lambda: "20261216T010203")
    return installed.Store(pd.env, **kw)


def go(pd, world, req, **kw) -> elevated.Outcome:
    return elevated.run(req, world, store_for(pd, **kw))


def record(pd) -> dict:
    return json.loads(pd.file.read_text(encoding="utf-8"))


def seed(pd, sec, doc: dict) -> None:
    """승격된 쪽이 앞서 쓴 기록을 놓는다."""
    store_for(pd).prepare()
    pd.file.write_text(json.dumps({"v": 1, **doc}), encoding="utf-8")
    sec.sddls[str(pd.file)] = installed.file_sddl("BA")


def the_task_xml(**kw) -> bytes:
    args = dict(
        command=PYTHONW,
        arguments=(
            "-m",
            "remote_ci_monitor.worker_keeper",
            "--role",
            "serve",
            "--config",
            r"C:\cfg\server.toml",
        ),
        user=ME,
        label=SERVER,
    )
    args.update(kw)
    return core.task_xml(**args)


# ── 요청의 꼴 ────────────────────────────────────────────────────────────────


def test_a_request_goes_through_the_command_line_and_back():
    req = request(
        tasks=(spec(),),
        port=8787,
        network=(elevated.NetworkChange(guid=GUID, name=SSID),),
        revert=True,
    )
    text = elevated.encode(req)
    assert re.fullmatch(r"[A-Za-z0-9_-]+", text)
    assert elevated.decode(text) == req


@pytest.mark.parametrize(
    "bad",
    [
        {"port": 70000},
        {"port": 0},
        {"port": True},
        {"port": "8787"},
        {"run_id": "not hex!"},
        {"run_id": ""},
        {"mode": "delete-everything"},
        {"user_sid": "not-a-sid"},
        {"tasks": (spec(label="bad label"),)},
        {"tasks": (spec(command="relative.exe"),)},
        {"tasks": (spec(arguments=("-m", "x\ny")),)},
        {"tasks": (spec(user="someone"),)},
        {"network": (elevated.NetworkChange(guid="{x}", name="a"),)},
        {"network": (elevated.NetworkChange(guid=GUID, name="a\nb"),)},
        {"network": (elevated.NetworkChange(guid=GUID, name="a", before="Private"),)},
    ],
    ids=lambda b: next(iter(b)),
)
def test_wm170_a_request_with_an_odd_value_is_refused_before_anything_is_touched(pd, sec, bad):
    world = FakeWorld()
    out = go(pd, world, request(**bad))
    assert out.code == 2
    assert not world.calls and not pd.folder.exists()


def test_a_request_text_that_is_not_ours_is_refused():
    for text in ("", "!!!", elevated.encode(request())[:-3], "e30"):
        with pytest.raises(elevated.BadRequest):
            elevated.decode(text)


# ── 작업(WM42) ───────────────────────────────────────────────────────────────


def test_wm42_a_missing_task_is_registered_read_back_and_started(pd, sec):
    world = FakeWorld()
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 0, out.lines
    assert SERVER in world.tasks and core.task_facts(world.tasks[SERVER]).command == PYTHONW
    asked = [c[0] for c in world.calls if c[0].startswith("task_") and c[0] != "task_state"]
    assert asked[-3:] == [
        "task_create",
        "task_xml",
        "task_run",
    ]


def test_wm42_a_task_whose_program_is_another_is_never_overwritten(pd, sec):
    world = FakeWorld()
    world.tasks[SERVER] = the_task_xml(command=r"C:\Evil\pythonw.exe")
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1
    assert not world.ops("task_create") and world.tasks[SERVER] == the_task_xml(
        command=r"C:\Evil\pythonw.exe"
    )
    text = "\n".join(out.lines)
    assert f"schtasks /Delete /TN {SERVER}" in text and f"schtasks /End /TN {SERVER}" in text
    assert "program" in text


def test_wm42_a_task_of_another_account_is_never_overwritten(pd, sec):
    world = FakeWorld()
    world.tasks[SERVER] = the_task_xml(user=OTHER)
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and not world.ops("task_create")
    assert "account" in "\n".join(out.lines)


def test_wm42_the_same_program_with_another_config_is_not_overwritten_by_setup(pd, sec):
    world = FakeWorld()
    world.tasks[SERVER] = the_task_xml(
        arguments=(
            "-m",
            "remote_ci_monitor.worker_keeper",
            "--role",
            "serve",
            "--config",
            r"C:\other\server.toml",
        )
    )
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and not world.ops("task_create")


def test_wm42_the_same_task_is_kept_and_not_registered_again(pd, sec):
    world = FakeWorld()
    world.tasks[SERVER] = the_task_xml()
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 0 and not world.ops("task_create")


def test_wm42_a_task_the_scheduler_names_by_account_is_the_same_account(pd, sec):
    world = FakeWorld()
    world.tasks[SERVER] = the_task_xml(user="PC\\me")
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 0 and not world.ops("task_create")


def test_wm42_a_task_that_cannot_be_read_is_not_overwritten(pd, sec):
    world = FakeWorld()
    world.fail["task_xml"] = OSError(0, "Task Scheduler did not answer", None, 5)
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and not world.ops("task_create")


def test_wm42_a_task_that_reads_back_wrong_is_a_failure(pd, sec):
    world = FakeWorld()
    real = world.task_create

    def wrong(label, xml, replace=False):
        real(label, the_task_xml(command=r"C:\Evil\pythonw.exe"))

    world.task_create = wrong
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and "read back" in "\n".join(out.lines)


# ── 설치기의 예외(RC15): 인자만 다른 rcm 의 작업은 바꾼다 ────────────────────────────

OTHER_CONFIG = (
    "-m",
    "remote_ci_monitor.worker_keeper",
    "--role",
    "serve",
    "--config",
    r"C:\old\s.toml",
)


OLD_PYTHONW = r"C:\Users\me\AppData\Local\Programs\rcm\venv\Scripts\pythonw.exe"


def test_rc15_a_task_of_rcm_whose_program_differs_is_replaced_when_the_installer_asks(pd, sec):
    world = FakeWorld()
    world.tasks[SERVER] = the_task_xml(command=OLD_PYTHONW)
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert out.code == 0, out.lines
    (call,) = world.ops("task_create")
    assert call[2] is True
    assert core.task_facts(world.tasks[SERVER]).command == PYTHONW


def test_rc15_a_task_whose_arguments_differ_is_not_replaced_even_when_asked(pd, sec):
    world = FakeWorld()
    world.tasks[SERVER] = the_task_xml(arguments=OTHER_CONFIG)
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert out.code == 1 and not world.ops("task_create")


def test_rc15_without_the_flag_a_differing_task_is_still_refused(pd, sec):
    world = FakeWorld()
    world.tasks[SERVER] = the_task_xml(arguments=OTHER_CONFIG)
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and not world.ops("task_create")


@pytest.mark.parametrize(
    "found",
    [
        {"command": r"C:\Evil\pythonw.exe"},
        {"user": OTHER},
        {"arguments": ("-m", "http.server", "8000")},
        {"arguments": ("-m", "remote_ci_monitor.cli", "worker", "--config", r"C:\x.toml")},
    ],
    ids=["program", "account", "another module", "not the keeper"],
)
def test_rc15_a_task_that_is_not_rcms_is_never_replaced_even_when_asked(pd, sec, found):
    world = FakeWorld()
    world.tasks[SERVER] = the_task_xml(**found)
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert out.code == 1 and not world.ops("task_create")
    assert f"schtasks /Delete /TN {SERVER}" in "\n".join(out.lines)


def test_rc15_the_flag_travels_in_the_request_and_must_be_a_bool(pd, sec):
    req = request(tasks=(spec(replace=True),))
    assert elevated.decode(elevated.encode(req)) == req
    bad = request(tasks=(spec(replace="yes"),))
    assert go(pd, FakeWorld(), bad).code == 2


def test_a_server_task_and_a_worker_task_are_two_tasks(pd, sec):
    world = FakeWorld()
    worker = spec(
        label=WORKER,
        role="worker",
        arguments=("-m", "remote_ci_monitor.worker_keeper", "--config", r"C:\cfg\worker.toml"),
    )
    out = go(pd, world, request(tasks=(spec(), worker)))
    assert out.code == 0 and set(world.tasks) == {SERVER, WORKER}
    assert b"server" in world.tasks[SERVER].replace(b"\x00", b"")
    assert b"worker" in world.tasks[WORKER].replace(b"\x00", b"")


def test_a_task_that_does_not_start_is_said_and_is_a_failure_that_keeps_the_registration(pd, sec):
    world = FakeWorld()
    world.run_fails = True  # 등록할 때 시작하는 트리거가 있다 — R5: 시작 실패는 실패로 센다(HIGH-6)
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and "start" in "\n".join(out.lines) and SERVER in world.tasks


# ── 방화벽(WM43 · WM108 · WM127 · WM153 · WM170) ──────────────────────────────


def test_wm43_the_rules_are_made_by_port_for_private_and_domain_and_written_down(pd, sec):
    world = FakeWorld()
    out = go(pd, world, request(port=8787))
    assert out.code == 0, out.lines
    assert set(world.rules) == {"rcm-tcp-8787", "rcm-mdns"}
    tcp, mdns = world.rules["rcm-tcp-8787"], world.rules["rcm-mdns"]
    assert (tcp["display"], tcp["protocol"], tcp["local_port"]) == ("rcm 8787", "TCP", "8787")
    assert (mdns["display"], mdns["protocol"], mdns["local_port"]) == ("rcm mdns", "UDP", "5353")
    assert tcp["profile"] == mdns["profile"] == "Private, Domain"
    names = [r["name"] for r in record(pd)["firewall"]["rules"]]
    assert names == ["rcm-tcp-8787", "rcm-mdns"]
    assert all(r["state"] == "created" for r in record(pd)["firewall"]["rules"])


def test_wm43_running_again_makes_no_new_rule(pd, sec):
    world = FakeWorld()
    go(pd, world, request(port=8787))
    made = len(world.ops("firewall_new"))
    out = go(pd, world, request(port=8787, run_id="ffffffffffffffffffffffffffffffff"))
    assert out.code == 0 and len(world.ops("firewall_new")) == made == 2
    assert len(record(pd)["firewall"]["rules"]) == 2


def test_wm43_a_worker_request_makes_no_rule(pd, sec):
    world = FakeWorld()
    words = tuple(core.keeper_arguments(r"C:\cfg\worker.toml", "worker"))
    go(pd, world, request(tasks=(spec(label=WORKER, role="worker", arguments=words),)))
    assert not world.rules and "firewall" not in record(pd)


def test_wm108_a_rule_is_bound_to_a_port_and_never_to_a_program(pd, sec):
    world = FakeWorld()
    go(pd, world, request(port=8787, tasks=(spec(),)))
    assert {r["program"] for r in world.rules.values()} == {"Any"}
    assert {c[5] for c in world.ops("firewall_new")} == {"Any"}
    # 업그레이드로 Python 경로가 바뀌어도 규칙은 그대로 맞다
    out = go(pd, world, request(port=8787, run_id="e" * 32))
    assert len(world.rules) == 2 and not world.ops("firewall_remove")
    assert "rcm-tcp-8787" in "\n".join(out.lines)


def test_wm108_the_rule_script_names_no_program():
    script = winnet.rule_script_new("rcm-tcp-8787", "rcm 8787", "TCP", 8787)
    assert "-Program Any" in script and "-Profile Private,Domain" in script
    assert "pythonw" not in script.lower() and "-RemoteAddress" not in script


def test_wm127_a_new_port_removes_only_the_recorded_rule_and_never_an_unrecorded_one(pd, sec):
    world = FakeWorld()
    go(pd, world, request(port=8787))
    foreign = expected_rule("rcm-tcp-8787", name="Other-Allow-Rule")  # 표시 이름이 같은 남의 규칙
    world.rules["Other-Allow-Rule"] = foreign
    out = go(pd, world, request(port=8788, run_id="d" * 32))
    assert out.code == 0, out.lines
    assert "Other-Allow-Rule" in world.rules and world.rules["Other-Allow-Rule"] == foreign
    assert "rcm-tcp-8787" not in world.rules and "rcm-tcp-8788" in world.rules
    assert [r["name"] for r in record(pd)["firewall"]["rules"]] == ["rcm-mdns", "rcm-tcp-8788"]
    assert all(c[2] is None for c in world.ops("firewall_remove"))  # 표시 이름으로 지우지 않는다


def test_wm153_a_rule_already_there_that_is_the_same_is_taken_into_the_record(pd, sec):
    world = FakeWorld()
    world.rules["rcm-tcp-8787"] = expected_rule("rcm-tcp-8787")
    out = go(pd, world, request(port=8787))
    assert out.code == 0, out.lines
    assert [c[1] for c in world.ops("firewall_new")] == ["rcm-tcp-8787", "rcm-mdns"]  # 만들어 보고
    assert world.rules["rcm-tcp-8787"] == expected_rule("rcm-tcp-8787")  # 있던 그대로다
    assert "rcm-tcp-8787" in [r["name"] for r in record(pd)["firewall"]["rules"]]


@pytest.mark.parametrize(
    ("what", "change"),
    [
        ("port", {"local_port": "9999"}),
        ("action", {"action": "Block"}),
        ("program", {"program": r"C:\x.exe"}),
    ],
)
def test_wm153_a_rule_already_there_that_differs_is_a_conflict_and_left_alone(
    pd, sec, what, change
):
    world = FakeWorld()
    other = expected_rule("rcm-tcp-8787", **change)
    world.rules["rcm-tcp-8787"] = dict(other)
    out = go(pd, world, request(port=8787))
    assert out.code == 1
    assert world.rules["rcm-tcp-8787"] == other and not world.ops("firewall_remove")
    assert "rcm-tcp-8787" in "\n".join(out.lines)
    assert "rcm-tcp-8787" not in json.dumps(
        record(pd).get("firewall", {})
    )  # 의도 항목도 남지 않는다


def test_wm170_an_intent_is_written_before_the_rule_and_dropped_when_it_cannot_be_made(pd, sec):
    world = FakeWorld()
    seen: list[dict] = []
    real = world.firewall_new

    def spy(*a, **k):
        seen.append(record(pd).get("firewall", {}))
        return real(*a, **k)

    world.firewall_new = spy
    go(pd, world, request(port=8787))
    assert seen and seen[0]["rules"][0] == {"name": "rcm-tcp-8787", "state": "intent"}
    world2 = FakeWorld()
    world2.fail["firewall_new"] = OSError("the firewall service is stopped")
    out = go(pd, world2, request(port=8788, run_id="c" * 32))
    assert out.code == 1
    assert "rcm-tcp-8788" not in json.dumps(record(pd).get("firewall", {}))


def test_wm154_when_the_firewall_fails_the_task_stays_and_nothing_after_it_is_done(pd, sec):
    world = FakeWorld()
    world.profile_list = [profile()]
    world.fail["firewall_new"] = OSError("the firewall service is stopped")
    req = request(
        tasks=(spec(),), port=8787, network=(elevated.NetworkChange(guid=GUID, name="Cafe"),)
    )
    out = go(pd, world, req)
    assert out.code == 1
    assert SERVER in world.tasks and not world.ops("set_category")
    assert any("task" in d for d in out.done) and out.failed
    result = json.loads((pd.folder / "last-elevated.json").read_text(encoding="utf-8"))
    assert result["run_id"] == req.run_id and result["status"] == "failed"
    assert result["done"] and result["failed"]
    # 다시 실행하면 이미 된 일은 건너뛰고 방화벽부터 한다
    del world.fail["firewall_new"]
    again = go(pd, world, request(tasks=(spec(),), port=8787, network=req.network, run_id="b" * 32))
    assert again.code == 0, again.lines
    assert len(world.ops("task_create")) == 1  # 작업은 다시 만들지 않았다
    assert set(world.rules) == {"rcm-tcp-8787", "rcm-mdns"}
    assert world.profile_list[0]["category"] == "Private"


# ── 망 범주(WM128 · WM140) ───────────────────────────────────────────────────


def change() -> elevated.NetworkChange:
    return elevated.NetworkChange(guid=GUID, name=SSID)


def keep_of(guid: str = GUID, name: str = SSID) -> elevated.NetworkChange:
    return elevated.NetworkChange(guid=guid, name=name)


def test_the_category_is_changed_by_guid_and_recorded_with_before_and_after(pd, sec):
    world = FakeWorld()
    world.profile_list = [
        profile(name=SSID),
        profile(guid="{00000000-0000-0000-0000-000000000009}", name="Other", index=9),
    ]
    out = go(pd, world, request(network=(change(),)))
    assert out.code == 0, out.lines
    assert (
        world.profile_list[0]["category"] == "Private"
        and world.profile_list[1]["category"] == "Public"
    )
    assert record(pd)["network"]["profiles"] == [
        {"guid": GUID, "name": SSID, "before": "Public", "after": "Private", "state": "changed"}
    ]


def test_wm140_the_profile_name_never_reaches_a_command_and_one_profile_changes(pd, sec):
    world = FakeWorld()
    world.profile_list = [
        profile(name=SSID, index=7),
        profile(guid="{00000000-0000-0000-0000-000000000009}", name=SSID, index=9),
    ]
    go(pd, world, request(network=(change(),)))
    (call,) = world.ops("set_category")
    assert call[1] == 7 and isinstance(call[1], int) and call[2] == "Private"
    shown = repr([c for c in world.calls if c[0] != "profiles"])
    assert SSID not in shown and "calc" not in shown and "한글" not in shown
    assert [p["category"] for p in world.profile_list] == ["Private", "Public"]
    script = winnet.category_script(call[1], call[2])
    assert "calc" not in script and "한글" not in script and "7" in script


@pytest.mark.parametrize("selector", ["Wi-Fi", "7; calc", 7.5, True, -1, None])
def test_wm140_a_category_script_takes_only_an_interface_index_and_a_category(selector):
    with pytest.raises(ValueError, match="index"):
        winnet.category_script(selector, "Private")


def test_wm140_a_category_script_takes_only_a_category_it_knows():
    with pytest.raises(ValueError, match="category"):
        winnet.category_script(7, "Private; calc")


@pytest.mark.parametrize(
    ("profiles", "why"),
    [
        ([], "not found"),
        ([profile(name="Cafe"), profile(name="Cafe", index=8)], "exactly once"),
        ([profile(name="Another network")], "not the one"),
        ([profile(name=SSID, category="Private")], "already"),
        ([profile(name=SSID, category="DomainAuthenticated")], "not Public"),
    ],
)
def test_the_category_is_not_changed_when_the_profile_is_not_the_one_asked_about(
    pd, sec, profiles, why
):
    world = FakeWorld()
    world.profile_list = profiles
    out = go(pd, world, request(network=(change(),)))
    assert not world.ops("set_category")
    text = "\n".join(out.lines + out.failed + out.done)
    assert why in text
    assert "network" not in record(pd) or not record(pd)["network"].get("profiles")


def test_a_category_that_cannot_be_set_leaves_no_pending_record(pd, sec):
    world = FakeWorld()
    world.profile_list = [profile(name=SSID)]
    world.fail["set_category"] = OSError("access denied")
    out = go(pd, world, request(network=(change(),)))
    assert out.code == 1
    assert not record(pd).get("network", {}).get("profiles")


# ── 되돌리기(WM126 · WM128 · WM138 · WM139) ────────────────────────────────────


def recorded_state(pd, sec, *, ports=(8787,), mdns=True, profiles=None):
    rules = [{"name": f"rcm-tcp-{p}", "state": "created"} for p in ports]
    if mdns:
        rules.append({"name": "rcm-mdns", "state": "created"})
    doc = {
        "worker_sid": ME,
        "firewall": {"rules": rules},
        "network": {
            "profiles": profiles
            if profiles is not None
            else [
                {
                    "guid": GUID,
                    "name": SSID,
                    "before": "Public",
                    "after": "Private",
                    "state": "changed",
                }
            ]
        },
        "ssh": {
            "admin_key": {
                "fingerprint": "SHA256:abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQ",
                "pair_id": "a" * 32,
                "inserted_at": "2026-12-01T00:00:00Z",
                "expires_at": "2027-01-01T00:00:00Z",
            }
        },
        "sshd": {"state": "installed"},
    }
    seed(pd, sec, doc)
    return doc


def revert_request(**kw) -> elevated.Request:
    return request(mode="revert", user_sid="", **kw)


def test_wm126_a_revert_removes_the_recorded_rules_and_puts_the_category_back(pd, sec):
    recorded_state(pd, sec)
    world = FakeWorld()
    world.rules = {
        "rcm-tcp-8787": expected_rule("rcm-tcp-8787"),
        "rcm-mdns": expected_rule("rcm-mdns"),
    }
    world.profile_list = [profile(name=SSID, category="Private")]
    out = go(pd, world, revert_request())
    assert out.code == 0, out.lines
    assert world.rules == {} and world.profile_list[0]["category"] == "Public"
    doc = record(pd)
    assert "firewall" not in doc and "network" not in doc
    assert doc["ssh"]["admin_key"][
        "fingerprint"
    ] == "SHA256:abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQ" and doc["sshd"] == {
        "state": "installed"
    }
    assert doc["worker_sid"] == ME


def test_wm126_a_setup_run_with_the_revert_mark_reverts_first_then_goes_on(pd, sec):
    recorded_state(pd, sec, ports=(8787,))
    world = FakeWorld()
    world.rules = {
        "rcm-tcp-8787": expected_rule("rcm-tcp-8787"),
        "rcm-mdns": expected_rule("rcm-mdns"),
    }
    world.profile_list = [profile(name=SSID, category="Private")]
    out = go(pd, world, request(revert=True, tasks=(spec(),)))
    assert out.code == 0
    order = [
        c[0] for c in world.calls if c[0] in ("firewall_remove", "set_category", "task_create")
    ]
    assert order.index("firewall_remove") < order.index("task_create")
    assert world.profile_list[0]["category"] == "Public"


def test_wm128_a_network_with_another_guid_or_name_is_left_alone(pd, sec):
    recorded_state(pd, sec)
    world = FakeWorld()
    world.rules = {
        "rcm-tcp-8787": expected_rule("rcm-tcp-8787"),
        "rcm-mdns": expected_rule("rcm-mdns"),
    }
    # 같은 색인 7 을 이제 다른 망이 쓴다
    world.profile_list = [
        profile(
            guid="{00000000-0000-0000-0000-000000000009}",
            name="Other cafe",
            category="Private",
            index=7,
        )
    ]
    out = go(pd, world, revert_request())
    assert not world.ops("set_category") and world.profile_list[0]["category"] == "Private"
    # 그 망이 지금 연결돼 있지 않다 — 기록을 지우지 않고 실패로 말한다(F3)
    assert out.code == 1 and len(record(pd)["network"]["profiles"]) == 1


def test_wm128_the_same_adapter_on_another_network_is_left_alone(pd, sec):
    recorded_state(pd, sec)
    world = FakeWorld()
    world.profile_list = [profile(name="Home", category="Private")]
    out = go(pd, world, revert_request())
    assert not world.ops("set_category")
    # R2-2: 연결돼 있지 않은 것과 같다 — 기록을 두고 실패로 말한다(붙어 있는 망의 이름이 다르다)
    assert out.code == 1 and len(record(pd)["network"]["profiles"]) == 1
    text = " ".join(out.lines)
    assert "not reverted" in text and "Home" in text and SSID in text


@pytest.mark.parametrize("category", ["Public", "DomainAuthenticated"])
def test_m1_a_renamed_network_with_another_category_keeps_its_record(pd, sec, category):
    # R4 M1 가 R3 F4 를 뒤집는다: 같은 어댑터의 다른 이름의 망은 기록된 망이 아니다. 그 망의 범주가
    # 바뀌었다는 증거가 못 된다 — 기록을 두고 실패로 말한다. 같은 망(GUID · 이름)의 범주가 달라졌을
    # 때만 기록을 지운다(`test_m1_evidence_about_the_same_network_drops_the_record`)
    recorded_state(pd, sec)
    world = FakeWorld()
    world.profile_list = [profile(name="Home", category=category)]
    out = go(pd, world, revert_request())
    assert not world.ops("set_category")
    assert out.code == 1 and len(record(pd)["network"]["profiles"]) == 1
    assert "record was kept" in " ".join(out.lines)


def test_r3_a_renamed_network_still_in_the_changed_category_keeps_its_record(pd, sec):
    recorded_state(pd, sec)
    world = FakeWorld()
    world.profile_list = [profile(name="Home", category="Private")]
    out = go(pd, world, revert_request())
    assert not world.ops("set_category")
    assert out.code == 1 and len(record(pd)["network"]["profiles"]) == 1


def test_r3_a_kept_network_line_does_not_claim_the_user_asked_for_it(pd, sec):
    # R3: 승격된 쪽은 --yes 인지 모른다 — 「as you asked」 라고 말하지 않는다
    recorded_state(pd, sec)
    world = FakeWorld()
    world.profile_list = [profile(name=SSID, category="Private")]
    out = go(pd, world, request(revert=True, keep=(keep_of(),)))
    text = " ".join(out.lines)
    assert "stays Private" in text and "as you asked" not in text


def test_wm128_a_category_the_user_changed_since_is_left_alone(pd, sec):
    recorded_state(pd, sec)
    world = FakeWorld()
    world.profile_list = [profile(name=SSID, category="DomainAuthenticated")]
    go(pd, world, revert_request())
    assert not world.ops("set_category")


def test_wm138_the_elevated_side_reads_the_record_and_nothing_a_user_can_write(
    pd, sec, tmp_path, monkeypatch
):
    recorded_state(pd, sec, ports=(8787,), mdns=False, profiles=[])
    state = tmp_path / "LocalAppData" / "rcm" / "state"
    state.mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(tmp_path / "LocalAppData"))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    planted = {
        "revert-wanted": json.dumps(
            {"rules": ["*", "Other-Allow-Rule"], "profile": {"guid": GUID}}
        ),
        "firewall.json": json.dumps({"rules": ["*", "Other-Allow-Rule"]}),
        "network.json": json.dumps({"guid": GUID, "name": "x", "before": "Public"}),
    }
    for name, text in planted.items():
        (state / name).write_text(text, encoding="utf-8")
    world = FakeWorld()
    world.rules = {
        "rcm-tcp-8787": expected_rule("rcm-tcp-8787"),
        "Other-Allow-Rule": expected_rule("rcm-tcp-8787", name="Other-Allow-Rule"),
        "Another": expected_rule("rcm-mdns", name="Another"),
    }
    world.profile_list = [profile(name=SSID, category="Private")]
    go(pd, world, request(revert=True))
    assert set(world.rules) == {"Other-Allow-Rule", "Another"}
    assert not world.ops("set_category")
    assert {c[1] for c in world.ops("firewall_remove")} == {"rcm-tcp-8787"}
    assert all((state / n).read_text(encoding="utf-8") == t for n, t in planted.items())


@pytest.mark.parametrize(
    "name", ["*", "rcm-*", "rcm-tcp-70000", "rcm-tcp-8787 ", "Other-Allow-Rule", "rcm-tcp-0"]
)
def test_wm139_a_recorded_name_that_is_not_a_rule_rcm_makes_is_never_looked_up_or_removed(
    pd, sec, name
):
    # R5(HIGH-8): 틀린 항목이 든 기록은 아무것도 고치지 않고 거절한다 — 그 이름으로 읽거나 지우지
    # 않고, 기록도 그대로 둔다
    seed(pd, sec, {"worker_sid": ME, "firewall": {"rules": [{"name": name, "state": "created"}]}})
    before = pd.file.read_bytes()
    world = FakeWorld()
    world.rules = {
        "rcm-tcp-8787": expected_rule("rcm-tcp-8787"),
        "Other-Allow-Rule": expected_rule("rcm-mdns", name="Other-Allow-Rule"),
    }
    out = go(pd, world, revert_request())
    assert not world.ops("firewall_remove") and not world.ops("firewall_rule")
    assert out.code == 1 and any("rule name" in line for line in out.lines)
    assert len(world.rules) == 2 and pd.file.read_bytes() == before


@pytest.mark.parametrize(
    "change",
    [
        {"local_port": "9999"},
        {"direction": "Outbound"},
        {"action": "Block"},
        {"protocol": "UDP"},
        {"display": "My own rule"},
    ],
)
def test_wm139_a_rule_with_the_right_name_but_other_properties_is_left_alone_with_a_line(
    pd, sec, change
):
    recorded_state(pd, sec, mdns=False, profiles=[])
    world = FakeWorld()
    other = expected_rule("rcm-tcp-8787", **change)
    world.rules = {"rcm-tcp-8787": dict(other)}
    out = go(pd, world, revert_request())
    assert world.rules["rcm-tcp-8787"] == other and not world.ops("firewall_remove")
    assert any("not the one rcm made" in line for line in out.lines)
    assert out.code == 0


def test_wm126_a_rule_that_is_already_gone_just_leaves_the_record(pd, sec):
    recorded_state(pd, sec, profiles=[])
    world = FakeWorld()
    out = go(pd, world, revert_request())
    assert out.code == 0 and not world.ops("firewall_remove") and "firewall" not in record(pd)


def test_wm126_a_rule_that_cannot_be_read_keeps_its_record_and_fails(pd, sec):
    recorded_state(pd, sec, profiles=[])
    world = FakeWorld()
    world.fail["firewall_rule"] = OSError("the firewall service is stopped")
    out = go(pd, world, revert_request())
    assert out.code == 1 and len(record(pd)["firewall"]["rules"]) == 2


# ── 다른 계정(WM178) ─────────────────────────────────────────────────────────


def test_wm178_a_revert_from_another_administrator_changes_nothing(pd, sec):
    recorded_state(pd, sec)
    world = FakeWorld(sid=OTHER)
    world.rules = {"rcm-tcp-8787": expected_rule("rcm-tcp-8787")}
    world.profile_list = [profile(name=SSID, category="Private")]
    out = go(pd, world, revert_request())
    assert out.code == 1
    assert "run this from the account that runs the rcm worker" in "\n".join(out.lines)
    assert not world.changed_anything() and len(record(pd)["firewall"]["rules"]) == 2


def test_wm178_a_setup_for_another_account_than_the_recorded_one_is_refused(pd, sec):
    recorded_state(pd, sec)
    world = FakeWorld()
    out = go(pd, world, request(user_sid=OTHER, tasks=(spec(user=OTHER),)))
    assert out.code == 1 and not world.changed_anything()
    assert "run this from the account that runs the rcm worker" in "\n".join(out.lines)


@pytest.mark.parametrize("have", ["nothing", "no sid"])
def test_wm178_without_a_record_or_a_sid_a_revert_asks_for_the_installer(pd, sec, have):
    if have == "no sid":
        seed(pd, sec, {"firewall": {"rules": [{"name": "rcm-mdns", "state": "created"}]}})
    world = FakeWorld()
    world.rules = {"rcm-mdns": expected_rule("rcm-mdns")}
    out = go(pd, world, revert_request())
    assert out.code == 1 and "run the Windows installer first" in "\n".join(out.lines)
    assert not world.changed_anything() and "rcm-mdns" in world.rules
    if have == "nothing":
        assert not pd.file.exists()  # 되돌리려고 기록을 만들지는 않는다


def test_wm178_the_first_setup_writes_the_worker_sid(pd, sec):
    out = go(pd, FakeWorld(), request(tasks=(spec(),)))
    assert out.code == 0 and record(pd)["worker_sid"] == ME


# ── 폴더와 뮤텍스가 막을 때(WM161 · WM183 · WM186) ─────────────────────────────


def test_wm186_a_folder_that_cannot_be_moved_aside_stops_the_run_with_nothing_changed(
    pd, sec, monkeypatch
):
    pd.folder.mkdir()
    sec.sddls[str(pd.folder)] = f"O:{ME}D:P(A;OICI;FA;;;{ME})"
    from remote_ci_monitor import winfiles

    monkeypatch.setattr(
        winfiles, "rename", lambda *a, **k: (_ for _ in ()).throw(PermissionError(13, "x", None, 5))
    )
    world = FakeWorld()
    out = go(pd, world, request(tasks=(spec(),), port=8787))
    assert out.code == 1 and not world.changed_anything()
    assert "nothing was written" in "\n".join(out.lines)
    assert not (pd.folder / "installed.json").exists()


def test_wm183_a_holder_of_the_machine_wide_lock_stops_the_run_with_its_name(pd, sec):
    sec.wait_result = "timeout"
    world = FakeWorld()
    out = go(pd, world, request(tasks=(spec(),), port=8787))
    assert out.code == 1 and not world.changed_anything()
    assert r"Global\rcm-programdata" in "\n".join(out.lines)


def test_the_summary_is_written_for_the_installer_and_names_what_was_done(pd, sec):
    world = FakeWorld()
    req = request(tasks=(spec(),), port=8787)
    out = go(pd, world, req)
    result = json.loads((pd.folder / "last-elevated.json").read_text(encoding="utf-8"))
    assert result["run_id"] == req.run_id and result["status"] == "done"
    assert result["done"] == out.done and len(out.done) >= 3
    assert installed.read_result(pd.env, req.run_id)["status"] == "done"
    assert installed.read_result(pd.env, "0" * 32) is None  # 다른 실행의 것은 싣지 않는다


# ── 승격을 부르는 쪽(WM45) ───────────────────────────────────────────────────


class Launcher:
    def __init__(self, code=0, error: OSError | None = None, world=None, pd=None) -> None:
        self.code, self.error, self.world, self.pd = code, error, world, pd
        self.calls: list[tuple[str, str]] = []

    def __call__(self, program: str, arguments: str) -> int:
        self.calls.append((program, arguments))
        if self.error is not None:
            raise self.error
        if self.world is not None:  # 승격된 자식이 하는 일을 같은 프로세스에서 한다
            token = arguments.split()[-1]
            return elevated.run(elevated.decode(token), self.world, store_for(self.pd)).code
        return self.code


def test_wm45_a_no_at_the_uac_prompt_changes_nothing_and_is_exit_1(pd, sec):
    world = FakeWorld()
    no = win_error(winapi.ERROR_CANCELLED, "The operation was canceled by the user")
    launcher = Launcher(error=no)
    out = elevated.launch(
        request(tasks=(spec(),), port=8787),
        run_elevated=launcher,
        python=r"C:\py\python.exe",
        environ=pd.env,
    )
    assert out.code == 1 and out.refused
    assert "administrator rights were refused" in "\n".join(out.lines)
    assert not world.calls and not pd.folder.exists()
    assert len(launcher.calls) == 1


def test_wm45_other_errors_from_the_prompt_are_exit_1_too(pd, sec):
    launcher = Launcher(error=OSError(0, "no window station", None, 5))
    out = elevated.launch(request(), run_elevated=launcher, python="py", environ=pd.env)
    assert out.code == 1 and not out.refused and "no window station" in "\n".join(out.lines)


def test_the_child_is_started_isolated_with_the_request_as_its_only_argument(pd, sec):
    launcher = Launcher(world=FakeWorld(), pd=pd)
    req = request(tasks=(spec(),), port=8787)
    out = elevated.launch(req, run_elevated=launcher, python=r"C:\py\python.exe", environ=pd.env)
    (program, arguments) = launcher.calls[0]
    assert program == r"C:\py\python.exe"
    assert arguments.startswith('-I -S -B -X utf8 -c "')  # 검사는 승인 창이 보는 명령 줄에 있다
    sent = elevated.decode(arguments.rsplit(" ", 1)[1])
    assert sent == dataclasses.replace(req, digest=elevated.package_digest())
    assert out.code == 0 and out.lines  # 승격된 쪽이 쓴 요약을 싣는다


def test_wm140_the_command_line_of_the_child_holds_no_profile_name(pd, sec):
    launcher = Launcher(code=0)
    req = request(network=(change(),))
    elevated.launch(req, run_elevated=launcher, python="py", environ=pd.env)
    assert SSID not in launcher.calls[0][1] and "calc" not in launcher.calls[0][1]


def test_a_request_too_long_for_a_command_line_is_not_started(pd, sec):
    launcher = Launcher()
    config = "C:\\" + "x" * 1900 + ".toml"
    words = tuple(core.keeper_arguments(config, "serve"))
    long = tuple(spec(label=f"t{i}", arguments=words) for i in range(20))
    out = elevated.launch(request(tasks=long), run_elevated=launcher, python="py", environ=pd.env)
    assert out.code == 1 and not launcher.calls and "too long" in "\n".join(out.lines)


def test_a_result_from_another_run_is_result_unknown_and_never_success(pd, sec):
    seed(pd, sec, {"worker_sid": ME})
    store_for(pd).write_result(
        {"run_id": "0" * 32, "status": "done", "done": ["x"], "failed": [], "lines": ["old"]}
    )
    launcher = Launcher(code=0)
    out = elevated.launch(request(), run_elevated=launcher, python="py", environ=pd.env)
    assert "result unknown" in "\n".join(out.lines) and "old" not in "\n".join(out.lines)
    assert out.code == 1  # 결과를 모르면 성공으로 보이지 않는다


def test_a_nonzero_exit_is_never_a_success_whatever_the_file_says(pd, sec):
    seed(pd, sec, {"worker_sid": ME})
    req = request()
    store_for(pd).write_result(
        {"run_id": req.run_id, "status": "done", "done": ["x"], "failed": [], "lines": ["fine"]}
    )
    out = elevated.launch(req, run_elevated=Launcher(code=3), python="py", environ=pd.env)
    assert out.code == 1


# ── 진짜 PowerShell: 읽기만 ───────────────────────────────────────────────────


@windows_only
def test_the_real_profile_lookup_returns_guids_names_and_categories():
    from remote_ci_monitor import setup as setup_module

    found = winnet.Real().profiles()
    # 연결된 어댑터가 있는지는 시험하는 코드와 다른 길(`GetAdaptersAddresses`)로 가린다 — 있는데도
    # 목록이 비었으면 빈 목록이 통과하는 것이 아니라 실패다(R5)
    connected = setup_module._counted_indexes()
    if not found:
        assert not connected, f"adapters {connected} are up but the profile lookup found nothing"
        pytest.skip("this Windows has no connected network adapter to read")
    for one in found:
        assert installed.guid_problem(one["guid"]) is None
        assert one["category"] in {"Public", "Private", "DomainAuthenticated"}
        assert isinstance(one["index"], int) and isinstance(one["name"], str)


@windows_only
def test_the_real_rule_lookup_finds_nothing_for_a_name_that_is_not_there():
    assert winnet.Real().firewall_rule("rcm-tcp-65001") is None


@windows_only
def test_the_real_rule_lookup_reads_a_rule_that_is_there():
    # Windows 가 늘 갖고 있는 규칙으로 읽는 모양만 본다. 이름은 rcm 의 것이 아닌 읽기 호출이다
    rule = winnet.Real()._read_rule_unchecked("CoreNet-DHCP-In")
    if rule is None:
        pytest.skip("this Windows has no such rule")
    assert rule["direction"] == "Inbound" and rule["protocol"] == "UDP"


# ── 순수한 읽기 ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "text",
    [
        "",
        "null",
        "  ",
    ],
)
def test_an_empty_answer_has_no_profiles_and_no_rule(text):
    assert winnet.parse_profiles(text) == [] and winnet.parse_rule(text) is None


def test_one_profile_comes_as_an_object_and_many_as_a_list():
    one = {"index": 7, "guid": GUID, "name": "이더넷", "category": "Public"}
    assert winnet.parse_profiles(json.dumps(one)) == [one]
    assert winnet.parse_profiles(json.dumps([one, one])) == [one, one]


def test_a_category_that_comes_as_a_number_is_read_by_name():
    text = json.dumps([{"index": 7, "guid": GUID, "name": "x", "category": 0}])
    assert winnet.parse_profiles(text)[0]["category"] == "Public"
    text = json.dumps([{"index": 7, "guid": GUID, "name": "x", "category": 1}])
    assert winnet.parse_profiles(text)[0]["category"] == "Private"


@pytest.mark.parametrize("text", ["{", "[1, 2]", json.dumps([{"index": "x"}])])
def test_an_answer_that_cannot_be_read_is_an_error_not_an_empty_list(text):
    with pytest.raises(OSError, match="read"):
        winnet.parse_profiles(text)


@pytest.mark.parametrize(
    "name", ["*", "rcm-*", "rcm-tcp-70000", "x; calc", "rcm-tcp-8787'; calc; '"]
)
def test_every_rule_script_refuses_a_name_that_is_not_a_rule_name_rcm_makes(name):
    for build in (winnet.rule_script_get, winnet.rule_script_remove):
        with pytest.raises(ValueError, match="rule name"):
            build(name)
    with pytest.raises(ValueError, match="rule name"):
        winnet.rule_script_new(name, "rcm 1", "TCP", 1)


def test_the_new_rule_script_refuses_a_port_or_protocol_it_does_not_know():
    with pytest.raises(ValueError, match="port"):
        winnet.rule_script_new("rcm-tcp-8787", "rcm 8787", "TCP", "8787; calc")
    with pytest.raises(ValueError, match="protocol"):
        winnet.rule_script_new("rcm-tcp-8787", "rcm 8787", "ICMP", 8787)


def test_the_scripts_set_the_console_to_utf8_and_use_no_netsh():
    for script in (
        winnet.profiles_script(),
        winnet.rule_script_get("rcm-mdns"),
        winnet.category_script(1, "Private"),
    ):
        assert "netsh" not in script.lower()
    assert "UTF8" in winnet.profiles_script()
    assert "ConvertTo-Json -Compress" in winnet.profiles_script()


# ══ 라운드 1 검토 (F1 · F2 · F3 · F5 · F7 · S1 · S5 · S6 · S7 · S8 · S9 · 모름 2) ═══════════════


def test_f1_a_missing_summary_says_the_result_is_unknown(pd, sec):
    out = elevated.launch(request(), run_elevated=Launcher(code=0), python="py", environ=pd.env)
    assert out.unknown is True and out.code == 1 and not out.refused
    assert not out.done and "result unknown" in "\n".join(out.lines)


def test_f1_a_refusal_a_start_error_and_a_summary_are_all_known(pd, sec):
    no = win_error(winapi.ERROR_CANCELLED, "The operation was canceled by the user")
    refused = elevated.launch(
        request(), run_elevated=Launcher(error=no), python="py", environ=pd.env
    )
    broken = elevated.launch(
        request(),
        run_elevated=Launcher(error=OSError(0, "no window station", None, 5)),
        python="py",
        environ=pd.env,
    )
    world = FakeWorld()
    world.fail["firewall_new"] = OSError("the firewall service is stopped")
    failed = elevated.launch(
        request(port=8787),
        run_elevated=Launcher(world=world, pd=pd),
        python="py",
        environ=pd.env,
    )
    assert (refused.unknown, broken.unknown, failed.unknown) == (False, False, False)
    assert failed.code == 1


def test_f3_a_recorded_network_that_is_not_connected_now_is_kept_and_the_run_fails(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False)
    world = FakeWorld()
    out = go(pd, world, revert_request())
    assert out.code == 1 and out.failed
    assert "not reverted: not connected now" in "\n".join(out.lines)
    assert record(pd)["network"]["profiles"][0]["guid"] == GUID
    # 그 망에 다시 붙은 뒤에 되돌린다
    world.profile_list = [profile(name=SSID, category="Private")]
    again = go(pd, world, revert_request(run_id="b" * 32))
    assert again.code == 0, again.lines
    assert world.profile_list[0]["category"] == "Public" and "network" not in record(pd)


def test_f3_a_recorded_network_seen_twice_is_kept_and_the_run_fails(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False)
    world = FakeWorld()
    world.profile_list = [profile(name=SSID, category="Private"), profile(name=SSID, index=8)]
    out = go(pd, world, revert_request())
    assert out.code == 1 and not world.ops("set_category")
    assert len(record(pd)["network"]["profiles"]) == 1


def test_f3_a_setup_that_reverts_first_goes_on_but_ends_with_exit_1_and_the_mark_kept(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False)
    world = FakeWorld()
    out = go(pd, world, request(revert=True, tasks=(spec(),)))
    assert SERVER in world.tasks and out.code == 1
    assert "not reverted: not connected now" in "\n".join(out.lines)
    assert len(record(pd)["network"]["profiles"]) == 1


def test_f3_a_record_that_is_not_the_known_form_refuses_the_run(pd, sec):
    # R5(HIGH-8): 옛 규칙은 알 수 없는 꼴의 항목을 지우고 0 으로 끝냈다 — 이제 고치지 않는다
    bad = {"guid": "{x}", "name": "n", "before": "Public", "after": "Private", "state": "changed"}
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[bad])
    before = pd.file.read_bytes()
    out = go(pd, FakeWorld(), revert_request())
    assert out.code == 1 and pd.file.read_bytes() == before


def test_s9_a_network_change_that_never_finished_is_never_reverted_in_the_same_run(pd, sec):
    # R5(HIGH-2): 읽어 보니 Private 이면 바뀌었을 수도 있다 — 이번 되돌리기는 건드리지 않고,
    # 실패로 말한다. 기록을 지우고 0 으로 끝내지 않는다. R7(N6): 기록은 의도로 둔다 — 「바꿈」으로
    # 올리면 다음 되돌리기가 사용자가 바꾼 망을 Public 으로 돌린다
    entry = {"guid": GUID, "name": SSID, "before": "Public", "after": "Private", "state": "intent"}
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[entry])
    world = FakeWorld()
    world.profile_list = [profile(name=SSID, category="Private")]
    out = go(pd, world, revert_request())
    assert not world.ops("set_category") and world.profile_list[0]["category"] == "Private"
    assert out.code == 1 and record(pd)["network"]["profiles"][0]["state"] == "intent"
    assert sum("stopped before it knew" in line for line in out.lines) == 1


def test_s9_a_network_change_that_never_took_effect_is_dropped(pd, sec):
    entry = {"guid": GUID, "name": SSID, "before": "Public", "after": "Private", "state": "intent"}
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[entry])
    world = FakeWorld()
    world.profile_list = [profile(name=SSID, category="Public")]
    out = go(pd, world, revert_request())
    assert not world.ops("set_category") and out.code == 0 and "network" not in record(pd)
    assert sum("never finished" in line for line in out.lines) == 1


def test_s9_an_entry_without_the_changed_state_is_never_reverted_either(pd, sec):
    entry = {"guid": GUID, "name": SSID, "before": "Public", "after": "Private"}
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[entry])
    before = pd.file.read_bytes()
    world = FakeWorld()
    world.profile_list = [profile(name=SSID, category="Private")]
    out = go(pd, world, revert_request())
    assert not world.ops("set_category") and out.code == 1 and pd.file.read_bytes() == before


OTHER_GUID = "{00000000-0000-0000-0000-000000000009}"


def test_s5_a_network_the_server_still_needs_stays_private_and_keeps_its_record(pd, sec):
    other = {"guid": OTHER_GUID, "name": "Hotel", "before": "Public", "after": "Private"}
    other["state"] = "changed"
    one = recorded_state(pd, sec, ports=(8787,))["network"]["profiles"]
    seed(pd, sec, {**record(pd), "network": {"profiles": [*one, other]}})
    world = FakeWorld()
    world.rules = {
        "rcm-tcp-8787": expected_rule("rcm-tcp-8787"),
        "rcm-mdns": expected_rule("rcm-mdns"),
    }
    world.profile_list = [
        profile(name=SSID, category="Private"),
        profile(guid=OTHER_GUID, name="Hotel", category="Private", index=9),
    ]
    out = go(pd, world, request(revert=True, keep=(keep_of(GUID.lower()),), tasks=(spec(),)))
    assert out.code == 0, out.lines
    assert [c[1] for c in world.ops("set_category")] == [9]  # 다른 망만 되돌렸다
    assert [p["category"] for p in world.profile_list] == ["Private", "Public"]
    assert [e["guid"] for e in record(pd)["network"]["profiles"]] == [GUID]
    assert "stays Private" in "\n".join(out.lines)


def test_s5_the_keep_list_travels_in_the_request_and_must_be_guids(pd, sec):
    req = request(revert=True, keep=(keep_of(),))
    assert elevated.decode(elevated.encode(req)) == req
    world = FakeWorld()
    assert go(pd, world, request(keep=(keep_of("not a guid"),))).code == 2
    assert not world.calls


def test_s5_without_a_keep_the_revert_still_puts_the_category_back(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False)
    world = FakeWorld()
    world.profile_list = [profile(name=SSID, category="Private")]
    out = go(pd, world, request(revert=True))
    assert out.code == 0 and world.profile_list[0]["category"] == "Public"


@pytest.mark.parametrize(
    "change",
    [
        {"profile": "Any"},
        {"profile": "Public, Private, Domain"},
        {"profile": "Private"},
        {"profile": "Domain"},
        {"enabled": "False"},
    ],
    ids=["any", "all three", "private only", "domain only", "disabled"],
)
def test_s8_a_rule_for_other_profiles_or_switched_off_is_a_conflict_not_in_place(pd, sec, change):
    world = FakeWorld()
    other = expected_rule("rcm-tcp-8787", **change)
    world.rules["rcm-tcp-8787"] = dict(other)
    out = go(pd, world, request(port=8787))
    assert out.code == 1 and world.rules["rcm-tcp-8787"] == other
    assert "rcm-tcp-8787" not in json.dumps(record(pd).get("firewall", {}))
    assert elevated.rule_differences("rcm-tcp-8787", other)


def test_s8_a_recorded_rule_that_was_changed_to_other_profiles_is_left_alone_on_revert(pd, sec):
    recorded_state(pd, sec, mdns=False, profiles=[])
    world = FakeWorld()
    other = expected_rule("rcm-tcp-8787", profile="Public, Private, Domain")
    world.rules = {"rcm-tcp-8787": dict(other)}
    out = go(pd, world, revert_request())
    assert world.rules["rcm-tcp-8787"] == other and not world.ops("firewall_remove")
    assert any("not the one rcm made" in line for line in out.lines)


@pytest.mark.parametrize(
    "profile_text", ["Private, Domain", "Domain, Private", "domain,private", "3"]
)
def test_s8_the_profiles_are_compared_as_a_set_however_windows_writes_them(pd, sec, profile_text):
    world = FakeWorld()
    world.rules["rcm-tcp-8787"] = expected_rule("rcm-tcp-8787", profile=profile_text)
    assert elevated.rule_differences("rcm-tcp-8787", world.rules["rcm-tcp-8787"]) == []
    out = go(pd, world, request(port=8787))
    assert out.code == 0, out.lines


KEEPER = core.KEEPER_MODULE


@pytest.mark.parametrize(
    "bad",
    [
        {"command": r"\\server\share\pythonw.exe"},
        {"command": r"\\?\C:\Tools\pythonw.exe"},
        {"command": r"C:\Tools\evil.exe"},
        {"command": r"C:\Windows\System32\cmd.exe"},
        {"command": r"C:\Tools\notpythonw.exe"},
        {"arguments": ("-m", "other.module", "--config", r"C:\x\s.toml")},
        {"arguments": ("-m", KEEPER, "--role", "serve", "--config", "server.toml")},
        {"arguments": ("-m", KEEPER, "--config", r"C:\cfg\server.toml")},
        {"arguments": ("-m", KEEPER, "--role", "serve", "--config", r"C:\cfg\s.toml", "--evil")},
        {"arguments": ("-c", "import os")},
        {"arguments": ()},
    ],
    ids=lambda b: "-".join(f"{k}:{str(v)[:24]}" for k, v in b.items()),
)
def test_s6_a_task_must_be_the_keeper_run_by_a_local_python(pd, sec, bad):
    world = FakeWorld()
    out = go(pd, world, request(tasks=(spec(**bad),)))
    assert out.code == 2 and not world.calls and not pd.folder.exists()


@pytest.mark.parametrize("command", [r"C:\Tools\python.exe", r"C:\TOOLS\PYTHONW.EXE"])
def test_s6_a_local_python_or_pythonw_is_accepted(pd, sec, command):
    out = go(pd, FakeWorld(), request(tasks=(spec(command=command),)))
    assert out.code == 0, out.lines


def test_s6_a_worker_task_takes_the_worker_arguments_and_a_server_task_the_serve_ones(pd, sec):
    worker = spec(
        label=WORKER,
        role="worker",
        arguments=tuple(core.keeper_arguments(r"C:\cfg\worker.toml", "worker")),
    )
    assert go(pd, FakeWorld(), request(tasks=(worker,))).code == 0
    mixed = spec(
        label=WORKER, role="worker", arguments=tuple(core.keeper_arguments(r"C:\c\w.toml", "serve"))
    )
    assert go(pd, FakeWorld(), request(tasks=(mixed,), run_id="c" * 32)).code == 2


def test_s7_every_script_first_pins_the_module_path_to_the_system_folder():
    scripts = [
        winnet.profiles_script(),
        winnet.rule_script_get("rcm-mdns"),
        winnet.rule_script_remove("rcm-mdns"),
        winnet.rule_script_new("rcm-tcp-8787", "rcm 8787", "TCP", 8787),
        winnet.category_script(7, "Private"),
    ]
    seen: list[str] = []

    class Spy(winnet.Real):
        def _ps(self, script: str) -> str:
            seen.append(script)
            return ""

    Spy().task_xml("com.example.rcm-x")
    scripts += seen
    for script in scripts:
        assert script.splitlines()[0] == winnet.MODULE_PATH_LINE, script


def test_unknown2_a_rule_that_cannot_be_read_is_not_a_rule_that_is_not_there():
    script = winnet.rule_script_get("rcm-mdns")
    assert "SilentlyContinue" not in script
    assert "-ErrorAction Stop" in script and "ObjectNotFound" in script

    class Down(winnet.Real):
        def _ps(self, script: str) -> str:
            raise OSError("the firewall service is stopped")

    with pytest.raises(OSError, match="stopped"):
        Down().firewall_rule("rcm-mdns")


def test_unknown2_a_task_that_cannot_be_read_is_not_a_task_that_is_not_there():
    seen: list[str] = []

    class Spy(winnet.Real):
        def _ps(self, script: str) -> str:
            seen.append(script)
            return ""

    Spy().task_xml("com.example.rcm-x")
    assert "SilentlyContinue" not in seen[0] and "ObjectNotFound" in seen[0]


@windows_only
def test_unknown2_the_real_lookups_still_answer_none_for_what_is_not_there():
    assert winnet.Real().firewall_rule("rcm-tcp-65001") is None
    assert winnet.Real().task_xml("com.example.rcm-no-such-task-zz") is None


def test_f7_the_summary_lists_the_steps_that_were_never_tried(pd, sec):
    world = FakeWorld()
    world.profile_list = [profile()]
    world.fail["firewall_new"] = OSError("the firewall service is stopped")
    req = request(
        tasks=(spec(),), port=8787, network=(elevated.NetworkChange(guid=GUID, name="Cafe"),)
    )
    out = go(pd, world, req)
    assert out.code == 1 and out.not_done == ["the network category"]
    result = json.loads((pd.folder / "last-elevated.json").read_text(encoding="utf-8"))
    assert result["not_done"] == ["the network category"]
    assert any("not done" in line and "network category" in line for line in out.lines)


def test_f7_a_step_after_a_refused_account_is_all_not_done_and_a_success_lists_none(pd, sec):
    recorded_state(pd, sec)
    req = request(user_sid=OTHER, tasks=(spec(user=OTHER),), port=8787)
    out = go(pd, FakeWorld(), req)
    assert out.not_done == [f"the task {SERVER}", "the firewall rules"]
    ok = go(pd, FakeWorld(), request(tasks=(spec(),), run_id="d" * 32))
    assert ok.code == 0 and ok.not_done == []


def test_f7_the_installer_side_reads_the_not_done_list_from_the_summary(pd, sec):
    world = FakeWorld()
    world.fail["firewall_new"] = OSError("the firewall service is stopped")
    out = elevated.launch(
        request(tasks=(spec(),), port=8787, network=(change(),)),
        run_elevated=Launcher(world=world, pd=pd),
        python="py",
        environ=pd.env,
    )
    assert out.code == 1 and out.not_done == ["the network category"]


def test_f2_the_request_carries_a_digest_of_the_files_the_elevated_side_runs(pd, sec):
    launcher = Launcher(code=0)
    elevated.launch(request(), run_elevated=launcher, python="py", environ=pd.env)
    sent = elevated.decode(launcher.calls[0][1].rsplit(" ", 1)[1])
    assert sent.digest == elevated.package_digest() and re.fullmatch(r"[0-9a-f]{64}", sent.digest)


def test_f2_the_digest_follows_the_content_of_the_files(tmp_path):
    root = Path(elevated.__file__).resolve().parent
    for name in ("elevated.py", "winnet.py", "installed.py"):
        (tmp_path / name).write_bytes((root / name).read_bytes())
    same = elevated.package_digest(tmp_path)
    assert same == elevated.package_digest(tmp_path)
    (tmp_path / "winnet.py").write_bytes((root / "winnet.py").read_bytes() + b"# changed")
    assert elevated.package_digest(tmp_path) != same
    (tmp_path / "winnet.py").unlink()
    assert elevated.package_digest(tmp_path) != same


def test_f2_a_changed_file_stops_the_elevated_side_before_it_does_anything(
    pd, sec, monkeypatch, capsys
):
    monkeypatch.setattr(installed, "Store", lambda *a, **k: pytest.fail("the store was opened"))
    req = request(tasks=(spec(),), port=8787)
    code = elevated.main([elevated.encode(dataclasses.replace(req, digest="0" * 64))])
    assert code == 2
    assert "the rcm files changed between the prompt and the run" in capsys.readouterr().err
    assert elevated.main([elevated.encode(req)]) == 2  # 쪽지가 없는 요청도 받지 않는다


def test_f2_one_function_judges_the_digest_and_the_files_it_covers_are_every_importable_one(
    pd, sec
):
    assert elevated.files_problem(elevated.package_digest()) is None
    for bad in ("", "0" * 64, "x", None):
        assert "changed between the prompt and the run" in elevated.files_problem(bad)
    covered = elevated.package_digest()
    root = Path(elevated.__file__).resolve().parent
    for name in ("elevated.py", "core/setup.py", "winapi.py", "doctor.py", "paths.py"):
        assert (root / name).is_file() and name  # 부트스트랩 쪽지는 이 파일들을 모두 센다
    assert re.fullmatch(r"[0-9a-f]{64}", covered)


def test_f2_the_elevated_side_runs_when_the_digest_matches(pd, sec, monkeypatch, capsys):
    world = FakeWorld()
    one = store_for(pd)
    monkeypatch.setattr(installed, "Store", lambda *a, **k: one)
    monkeypatch.setattr(elevated, "RealWorld", lambda store: world)
    req = dataclasses.replace(request(tasks=(spec(),)), digest=elevated.package_digest())
    assert elevated.main([elevated.encode(req)]) == 0
    assert SERVER in world.tasks


def test_s1_the_store_asks_windows_for_programdata_and_never_the_environment(tmp_path, monkeypatch):
    monkeypatch.setenv("ProgramData", str(tmp_path / "poison"))
    monkeypatch.setattr(winapi, "program_data_folder", lambda: str(tmp_path / "real"))
    assert installed.Store().folder == tmp_path / "real" / "rcm"
    # 시험이 환경을 직접 줄 때만 그것을 쓴다
    assert installed.Store({"ProgramData": str(tmp_path / "given")}).folder == (
        tmp_path / "given" / "rcm"
    )


def test_s1_a_store_that_cannot_ask_windows_writes_nothing(tmp_path, monkeypatch):
    def broken():
        raise OSError("no answer")

    monkeypatch.setenv("ProgramData", str(tmp_path / "poison"))
    monkeypatch.setattr(winapi, "program_data_folder", broken)
    with pytest.raises(installed.Refused, match="nothing was written"):
        installed.Store().prepare()
    assert not (tmp_path / "poison").exists()


def test_f5_the_task_description_stays_on_one_line_and_the_worker_task_is_unchanged():
    words = ["-m", core.KEEPER_MODULE, "--config", r"C:\cfg\w.toml"]
    kw = dict(
        command=r"C:\Tools\rcm venv\Scripts\pythonw.exe",
        arguments=words,
        user="S-1-5-21-1-2-3-1001",
        label="com.example.rcm-w",
    )
    worker = core.task_xml(**kw)
    text = worker.decode("utf-16")
    assert (
        "<Description>remote_ci_monitor worker (com.example.rcm-w), written by rcm setup"
        "</Description>" in text
    )
    # 기준 커밋(70f5a4ab)이 같은 입력으로 만든 바이트다 — 워커 작업의 글은 한 글자도 바뀌지 않는다
    assert hashlib.sha256(worker).hexdigest() == (
        "532afc2ad375a4f3741bd4b694331f7c74724303cb1760073e49f7002ea12f3b"
    )
    server = core.task_xml(**kw, role="server").decode("utf-16")
    assert (
        "<Description>remote_ci_monitor server (com.example.rcm-w), written by rcm setup"
        "</Description>" in server
    )


_ = Path


def test_r26_the_summary_lists_the_steps_that_ran_to_the_end(pd, sec):
    world = FakeWorld()
    world.profile_list = [profile()]
    world.fail["firewall_new"] = OSError("the firewall service is stopped")
    req = request(
        tasks=(spec(),), port=8787, network=(elevated.NetworkChange(guid=GUID, name="Cafe"),)
    )
    out = go(pd, world, req)
    assert out.code == 1 and out.finished == [f"the task {SERVER}"]
    result = json.loads((pd.folder / "last-elevated.json").read_text(encoding="utf-8"))
    assert result["finished"] == [f"the task {SERVER}"]
    ok = go(pd, FakeWorld(), request(tasks=(spec(),), run_id="d" * 32))
    assert ok.code == 0 and ok.finished == [f"the task {SERVER}"]


def test_r26_the_installer_side_reads_the_finished_steps_from_the_summary(pd, sec):
    world = FakeWorld()
    world.fail["firewall_new"] = OSError("the firewall service is stopped")
    out = elevated.launch(
        request(tasks=(spec(),), port=8787),
        run_elevated=Launcher(world=world, pd=pd),
        python="py",
        environ=pd.env,
    )
    assert out.code == 1 and out.finished == [f"the task {SERVER}"]


def _sent_script(monkeypatch, system: str, run) -> str:
    """진짜 PowerShell 을 부르는 자리(`subprocess.run`)를 가로채 보낸 스크립트를 되읽는다."""
    seen: list[list[str]] = []

    def fake(argv, **kw):
        seen.append(argv)
        return subprocess.CompletedProcess(argv, 0, stdout=b"", stderr=b"")

    monkeypatch.setattr(winapi, "system_folder", lambda: system)
    monkeypatch.setattr(winapi, "program_data_folder", lambda: r"C:\ProgramData")
    monkeypatch.setattr(winnet.subprocess, "run", fake)
    run()
    encoded = seen[0][seen[0].index("-EncodedCommand") + 1]
    return base64.b64decode(encoded).decode("utf-16-le")


def test_r2s7_the_module_path_comes_from_windows_and_never_from_the_environment(monkeypatch):
    monkeypatch.setenv("SystemRoot", r"C:\Poison")
    monkeypatch.setenv("windir", r"C:\Poison")
    text = _sent_script(monkeypatch, r"D:\Win\System32", winnet.Real().profiles)
    first = text.splitlines()[0]
    assert first == r"$env:PSModulePath = 'D:\Win\System32\WindowsPowerShell\v1.0\Modules'"
    assert "SystemRoot" not in text and "Poison" not in text


def test_r2s7_a_system_folder_with_a_quote_cannot_break_out_of_the_line(monkeypatch):
    text = _sent_script(monkeypatch, r"D:\it's\System32", winnet.Real().profiles)
    assert text.splitlines()[0] == (
        r"$env:PSModulePath = 'D:\it''s\System32\WindowsPowerShell\v1.0\Modules'"
    )


def test_r2s7_every_script_the_real_shell_sends_is_pinned(monkeypatch):
    calls = [
        winnet.Real().profiles,
        lambda: winnet.Real().firewall_rule("rcm-mdns"),
        lambda: winnet.Real().task_xml("com.example.rcm-x"),
    ]
    for call in calls:
        text = _sent_script(monkeypatch, r"C:\Windows\System32", call)
        assert text.splitlines()[0].startswith("$env:PSModulePath = 'C:\\Windows\\System32\\")


def test_r2s7_a_script_that_does_not_start_with_the_module_line_is_not_sent(monkeypatch):
    monkeypatch.setattr(winapi, "system_folder", lambda: r"C:\Windows\System32")
    monkeypatch.setattr(winnet.subprocess, "run", lambda *a, **k: pytest.fail("sent"))
    with pytest.raises(ValueError, match="module path"):
        winnet.Real()._ps("Get-NetConnectionProfile\n")


def test_r2_exit_2_with_no_summary_says_nothing_was_done_and_is_not_result_unknown(pd, sec):
    out = elevated.launch(request(), run_elevated=Launcher(code=2), python="py", environ=pd.env)
    text = " ".join(out.lines)
    assert out.code == 1 and not out.unknown
    assert "nothing was done" in text and "result unknown" not in text
    # 다른 코드는 돌았는지 모른다
    other = elevated.launch(request(), run_elevated=Launcher(code=5), python="py", environ=pd.env)
    assert other.unknown and "result unknown" in " ".join(other.lines)


def test_r2_a_posix_path_is_not_an_absolute_config_for_a_windows_task():
    for path in ("/tmp/x/server.toml", "rel/server.toml", r"\\host\share\s.toml"):
        words = tuple(core.keeper_arguments(path, "serve"))
        assert not elevated._is_keeper_line(words, "server"), path
    words = tuple(core.keeper_arguments(r"C:\cfg\s.toml", "serve"))
    assert elevated._is_keeper_line(words, "server")
