"""M17 PR7 라운드 4 — 승격된 단계의 세 상태 결과(바뀌지 않음이 확인됨 · 됨이 확인됨 · 모름)와
기록의 정체(`docs/m17-workplan.md` §4.5, 리뷰 H1 ~ H12 · M1 · M5 ~ M13).

뿌리는 하나다: 「한 일(`done`)이 비었다」를 「아무것도 안 바뀌었다」로 읽던 것. 모든 단계는 셋
가운데 하나로 끝난다 — 바뀌지 않음(읽어서 확인), 됨(읽어서 확인), 모름. 모름은 기록도 파일도 그대로
두고 `result unknown` 과 단계 이름을 말한다. 바깥 세계는 `test_m17_pr7_elevated.FakeWorld` 의
가짜다.
"""

from __future__ import annotations

import json

import pytest

from m17_pr7_support import make_pd, make_sec
from remote_ci_monitor import elevated, installed, winapi, winnet
from test_m17_pr7_elevated import (
    GUID,
    ME,
    SERVER,
    SSID,
    FakeWorld,
    Launcher,
    change,
    expected_rule,
    go,
    profile,
    record,
    recorded_state,
    request,
    revert_request,
    seed,
    spec,
    store_for,
    the_task_xml,
)
from test_m17_pr7_setup import Win, home  # noqa: F401 — `home` is a fixture

OTHER_GUID = "{00000000-0000-0000-0000-000000000009}"
STEP_TASK = f"the task {SERVER}"
STEP_FIREWALL = "the firewall rules"
STEP_NETWORK = "the network category"


@pytest.fixture
def sec(monkeypatch):
    return make_sec(monkeypatch)


@pytest.fixture
def pd(tmp_path, sec):
    return make_pd(tmp_path)


class World4(FakeWorld):
    """`FakeWorld` 에 R4 가 가르는 실패의 모양을 더한다."""

    def __init__(self, *a, **k) -> None:
        super().__init__(*a, **k)
        self.created: set[str] = set()
        self.read_error_after_create: OSError | None = None
        self.set_noop = False
        self.profiles_error_after_set: OSError | None = None
        self.set_raises_after_change: OSError | None = None
        self._set_called = False
        self.new_noop = False
        self.new_result: tuple[bool, str] | None = None
        self.new_raises: BaseException | None = None

    def task_create(self, label, xml, replace=False):
        super().task_create(label, xml, replace)
        self.created.add(label)

    def task_xml(self, label):
        if label in self.created and self.read_error_after_create is not None:
            self.calls.append(("task_xml", label))
            raise self.read_error_after_create
        return super().task_xml(label)

    def set_category(self, index, category):
        self._set_called = True
        if self.set_noop:
            self.calls.append(("set_category", index, category))
            return
        super().set_category(index, category)
        if self.set_raises_after_change is not None:
            raise self.set_raises_after_change

    def profiles(self):
        if self._set_called and self.profiles_error_after_set is not None:
            self.calls.append(("profiles",))
            raise self.profiles_error_after_set
        return super().profiles()

    def firewall_new(self, name, display, protocol, port, program="Any"):
        if self.new_raises is not None:
            self.calls.append(("firewall_new", name, display, protocol, port, program))
            raise self.new_raises
        if self.new_result is not None:
            self.calls.append(("firewall_new", name, display, protocol, port, program))
            return self.new_result
        if self.new_noop:
            self.calls.append(("firewall_new", name, display, protocol, port, program))
            return True, ""
        return super().firewall_new(name, display, protocol, port, program)


def text_of(out: elevated.Outcome) -> str:
    return "\n".join(out.lines)


def rules_of(pd) -> list[dict]:
    return record(pd).get("firewall", {}).get("rules", [])


def profiles_of(pd) -> list[dict]:
    return record(pd).get("network", {}).get("profiles", [])


# ── H1: 등록이 끝났으면 읽기에 실패해도 기록한다 ──────────────────────────────────


def test_h1_a_task_registered_but_unreadable_afterwards_is_unknown_not_nothing(pd, sec):
    world = World4()
    world.read_error_after_create = OSError(0, "the scheduler did not answer", None, 5)
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and SERVER in world.tasks
    assert any("registered the task" in d for d in out.done)  # 만들기가 끝난 바로 뒤에 적었다
    assert out.unknown_steps == [STEP_TASK]
    assert "result unknown" in text_of(out) and SERVER in text_of(out)


def test_h1_a_registered_task_that_reads_back_wrong_is_unknown_too(pd, sec):
    world = World4()
    real = world.task_create

    def wrong(label, xml, replace=False):
        real(label, the_task_xml(command=r"C:\Evil\pythonw.exe"))

    world.task_create = wrong
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and out.unknown_steps == [STEP_TASK] and out.done


def test_h1_a_task_that_could_not_be_registered_is_confirmed_not_changed(pd, sec):
    world = World4()
    world.fail["task_create"] = OSError(0, "access denied", None, 5)
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and not out.unknown_steps and not out.done


def test_h1_a_scheduler_that_timed_out_while_registering_is_unknown(pd, sec):
    world = World4()
    world.fail["task_create"] = winapi.MayHaveHappened(0, "schtasks did not answer in 60 seconds")
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and out.unknown_steps == [STEP_TASK]


def test_h1_the_parent_keeps_its_files_when_the_task_may_exist(
    home,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    make_sec(monkeypatch)
    root = tmp_path / "pdroot"
    root.mkdir()
    pd = make_pd(root)
    world = World4()
    world.read_error_after_create = OSError(0, "the scheduler did not answer", None, 5)
    launcher = Launcher(world=world, pd=pd)

    def outcome(req):
        return elevated.launch(req, run_elevated=launcher, python="py", environ=pd.env)

    win = Win(tmp_path, outcome=outcome)
    assert win.setup() == 1
    assert win.config.exists() and win.service.exists()  # 되돌리지 않았다
    text = win.text
    assert "result unknown" in text and "the task" in text and "nothing was changed" not in text


# ── H2: 이미 뜬 프로세스를 보지 못한 것은 모름이다 ────────────────────────────────


class _Info:
    pass


def _fake_dlls(monkeypatch, *, wait=None, exit_code=None, handle=99):
    """`ShellExecuteExW` 는 되고 그 뒤가 틀어지는 Windows 를 흉내 낸다."""
    closed: list[int] = []

    def function(dll, name, restype=None, *argtypes):
        if name == "CoInitializeEx":
            return lambda *a: 0
        if name == "CoUninitialize":
            return lambda *a: None
        if name == "ShellExecuteExW":

            def shell(ref):
                ref._obj.hProcess = handle
                return 1

            return shell
        raise AssertionError(name)

    def kernel(name, restype=None, *argtypes):
        if name == "WaitForSingleObject":
            return wait or (lambda h, ms: 0)
        if name == "GetExitCodeProcess":
            return exit_code or (lambda h, ref: 1)
        raise AssertionError(name)

    monkeypatch.setattr(winapi, "_function", function)
    monkeypatch.setattr(winapi, "_kernel32", kernel)
    monkeypatch.setattr(
        winapi, "_error", lambda code, path=None: OSError(0, "no process", None, code)
    )
    monkeypatch.setattr(winapi, "close_handle", lambda h: closed.append(h))
    monkeypatch.setattr(winapi, "system_folder", lambda: r"C:\Windows\System32")
    return closed


def test_h2_a_wait_that_fails_after_the_launch_may_have_happened(monkeypatch):
    def broken(handle, ms):
        raise OSError(0, "the wait failed", None, 6)

    closed = _fake_dlls(monkeypatch, wait=broken)
    with pytest.raises(winapi.MayHaveHappened):
        winapi.run_elevated("py", "args")
    assert closed == [99]


def test_h2_an_exit_code_that_cannot_be_read_may_have_happened(monkeypatch):
    _fake_dlls(monkeypatch, exit_code=lambda h, ref: 0)  # GetExitCodeProcess 가 실패(0)를 답한다
    monkeypatch.setattr(
        winapi, "_last_error", lambda path=None: OSError(0, "no exit code", None, 6)
    )
    with pytest.raises(winapi.MayHaveHappened):
        winapi.run_elevated("py", "args")


def test_h2_a_launch_without_a_process_handle_may_have_happened(monkeypatch):
    _fake_dlls(monkeypatch, handle=0)
    with pytest.raises(winapi.MayHaveHappened):
        winapi.run_elevated("py", "args")


def test_h2_a_failed_launch_itself_is_not_a_may_have_happened(monkeypatch):
    _fake_dlls(monkeypatch)

    def function(dll, name, restype=None, *argtypes):
        if name == "ShellExecuteExW":
            return lambda ref: 0
        return lambda *a: 0

    monkeypatch.setattr(winapi, "_function", function)
    monkeypatch.setattr(winapi, "_last_error", lambda path=None: OSError(0, "no", None, 5))
    with pytest.raises(OSError) as raised:
        winapi.run_elevated("py", "args")
    assert not isinstance(raised.value, winapi.MayHaveHappened)


def test_h2_the_installer_calls_an_observation_failure_unknown_and_not_a_failed_start(pd, sec):
    launcher = Launcher(error=winapi.MayHaveHappened(0, "the wait failed", None, 6))
    out = elevated.launch(request(), run_elevated=launcher, python="py", environ=pd.env)
    assert out.code == 1 and out.unknown
    assert "result unknown" in text_of(out) and "could not be started" not in text_of(out)


# ── H3: 범주를 바꾼 뒤의 읽기가 틀어져도 의도 기록은 남는다 ───────────────────────


def one_public(world: World4) -> None:
    world.profile_list = [profile(name=SSID)]


def test_h3_a_change_that_succeeded_but_cannot_be_verified_keeps_its_intent_and_is_unknown(pd, sec):
    world = World4()
    one_public(world)
    world.profiles_error_after_set = OSError(0, "the network service did not answer", None, 5)
    out = go(pd, world, request(network=(change(),)))
    assert world.profile_list[0]["category"] == "Private"
    assert out.code == 1 and out.unknown_steps == [STEP_NETWORK]
    assert [e["state"] for e in profiles_of(pd)] == ["intent"]
    assert "result unknown" in text_of(out) and STEP_NETWORK in text_of(out)


def test_h3_a_setter_that_raised_with_an_unreadable_profile_is_unknown(pd, sec):
    world = World4()
    one_public(world)
    world.fail["set_category"] = OSError(0, "the call failed", None, 5)
    world.profiles_error_after_set = OSError(0, "no answer", None, 5)
    out = go(pd, world, request(network=(change(),)))
    assert out.unknown_steps == [STEP_NETWORK] and [e["state"] for e in profiles_of(pd)] == [
        "intent"
    ]


def test_h3_a_setter_that_raised_while_the_profile_is_still_public_drops_the_intent(pd, sec):
    world = World4()
    one_public(world)
    world.fail["set_category"] = OSError(0, "access denied", None, 5)
    out = go(pd, world, request(network=(change(),)))
    assert out.code == 1 and not out.unknown_steps and not profiles_of(pd)


def test_h3_a_setter_that_does_nothing_is_confirmed_not_changed(pd, sec):
    world = World4()
    one_public(world)
    world.set_noop = True
    out = go(pd, world, request(network=(change(),)))
    assert out.code == 1 and not out.unknown_steps and not profiles_of(pd)
    assert "did not change" in text_of(out)


def test_h3_a_setter_that_raised_after_it_changed_is_confirmed_by_the_read_back(pd, sec):
    world = World4()
    one_public(world)
    world.set_raises_after_change = OSError(0, "late error", None, 5)
    out = go(pd, world, request(network=(change(),)))
    assert world.profile_list[0]["category"] == "Private"
    assert [e["state"] for e in profiles_of(pd)] == ["changed"] and not out.unknown_steps


def test_h3_an_unsettled_intent_is_settled_by_the_next_setup(home, tmp_path, monkeypatch):  # noqa: F811
    # R5: 두 번째 실행의 요청은 손으로 짓지 않고 진짜 계획이 만든다 — 이미 Private 인 망은 바꾸자고
    # 하지 않으므로 승격된 쪽이 요청과 상관없이 의도를 읽어 매듭지어야 한다
    from test_m17_pr7_setup import CAFE
    from test_m17_pr7_setup import profile as win_profile

    sec = make_sec(monkeypatch)
    root = tmp_path / "pdroot"
    root.mkdir()
    pd = make_pd(root)
    world = World4()
    world.profile_list = [profile(name=CAFE)]
    world.profiles_error_after_set = OSError(0, "no answer", None, 5)
    first = go(pd, world, request(network=(elevated.NetworkChange(guid=GUID, name=CAFE),)))
    assert first.unknown_steps == [STEP_NETWORK] and [e["state"] for e in profiles_of(pd)] == [
        "intent"
    ]
    world.profiles_error_after_set = None
    launcher = Launcher(world=world, pd=pd)

    def outcome(req):
        return elevated.launch(req, run_elevated=launcher, python="py", environ=pd.env)

    win = Win(tmp_path, outcome=outcome, profiles=[win_profile("Private", name=CAFE)])
    assert win.setup() == 0, win.text
    assert win.requests[0].network == ()  # 계획은 이미 Private 인 망을 요청하지 않는다
    assert [e["state"] for e in profiles_of(pd)] == ["intent"]  # R8-1: 승격하지 않는다
    assert sec is not None


# ── H4 · H9: 되돌리기는 읽어 보고서야 되돌렸다고 말한다 ───────────────────────────


def test_h4_a_revert_whose_setter_does_nothing_keeps_the_record_and_says_so(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False)
    world = World4()
    world.profile_list = [profile(name=SSID, category="Private")]
    world.set_noop = True
    out = go(pd, world, revert_request())
    assert out.code == 1 and len(profiles_of(pd)) == 1
    assert "Public again" not in text_of(out) and "the revert" not in out.finished


def test_h4_a_revert_that_cannot_read_back_is_unknown_and_keeps_the_record(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False)
    world = World4()
    world.profile_list = [profile(name=SSID, category="Private")]
    world.profiles_error_after_set = OSError(0, "no answer", None, 5)
    out = go(pd, world, revert_request())
    assert out.unknown_steps == ["the revert"] and len(profiles_of(pd)) == 1


def test_h4_a_revert_confirmed_by_the_read_back_drops_the_record(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False)
    world = World4()
    world.profile_list = [profile(name=SSID, category="Private")]
    out = go(pd, world, revert_request())
    assert out.code == 0 and world.profile_list[0]["category"] == "Public"
    assert "network" not in record(pd) and "the revert" in out.finished


def test_h9_the_revert_is_finished_only_when_it_added_no_failure(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False)
    world = World4()
    world.profile_list = []  # 연결돼 있지 않다 — 소프트 실패
    out = go(pd, world, revert_request())
    assert out.code == 1 and "the revert" not in out.finished


# ── H5 · M1: 같은 어댑터의 두 망, 이름이 다른 망 ───────────────────────────────────


def test_h5_a_second_network_on_the_same_adapter_keeps_the_first_ones_record(pd, sec):
    world = World4()
    world.profile_list = [profile(name="Cafe A")]
    go(pd, world, request(network=(elevated.NetworkChange(guid=GUID, name="Cafe A"),)))
    world.profile_list = [profile(name="Cafe B")]
    go(
        pd,
        world,
        request(network=(elevated.NetworkChange(guid=GUID, name="Cafe B"),), run_id="b" * 32),
    )
    assert sorted(e["name"] for e in profiles_of(pd)) == ["Cafe A", "Cafe B"]


def test_h5_the_revert_restores_the_connected_one_and_keeps_the_other(pd, sec):
    entries = [
        {"guid": GUID, "name": name, "before": "Public", "after": "Private", "state": "changed"}
        for name in ("Cafe A", "Cafe B")
    ]
    recorded_state(pd, sec, ports=(), mdns=False, profiles=entries)
    world = World4()
    world.profile_list = [profile(name="Cafe B", category="Private")]
    out = go(pd, world, revert_request())
    assert world.profile_list[0]["category"] == "Public"
    assert [e["name"] for e in profiles_of(pd)] == ["Cafe A"] and out.code == 1
    assert "Cafe A" in text_of(out) and "not connected now" in text_of(out)


def test_h5_a_keep_names_the_network_not_just_the_adapter(pd, sec):
    entries = [
        {"guid": GUID, "name": name, "before": "Public", "after": "Private", "state": "changed"}
        for name in ("Cafe A", "Cafe B")
    ]
    recorded_state(pd, sec, ports=(), mdns=False, profiles=entries)
    world = World4()
    world.profile_list = [profile(name="Cafe B", category="Private")]
    keep = (elevated.NetworkChange(guid=GUID, name="Cafe A"),)
    go(pd, world, request(revert=True, keep=keep))
    assert world.profile_list[0]["category"] == "Public"  # 지키라고 한 것은 A 다. B 는 아니다


def test_m1_a_recorded_network_that_is_not_the_one_connected_now_keeps_its_record(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False)
    world = World4()
    world.profile_list = [profile(name="Home", category="Public")]
    out = go(pd, world, revert_request())
    assert not world.ops("set_category") and len(profiles_of(pd)) == 1
    assert (
        out.code == 1 and "not connected now" in text_of(out) and "record was kept" in text_of(out)
    )


def test_m1_evidence_about_the_same_network_drops_the_record(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False)
    world = World4()
    world.profile_list = [profile(name=SSID, category="Public")]  # 같은 망, 이미 Public
    out = go(pd, world, revert_request())
    assert out.code == 0 and "network" not in record(pd) and not world.ops("set_category")


# ── H6 · H7 · M10: 방화벽 규칙의 소유 ─────────────────────────────────────────────


def intent_only(pd, sec, name="rcm-mdns"):
    seed(pd, sec, {"worker_sid": ME, "firewall": {"rules": [{"name": name, "state": "intent"}]}})


def test_h6_an_intent_only_entry_is_never_removed_even_when_a_matching_rule_is_there(pd, sec):
    intent_only(pd, sec)
    world = World4()
    world.rules["rcm-mdns"] = expected_rule("rcm-mdns")
    out = go(pd, world, revert_request())
    assert not world.ops("firewall_remove") and "rcm-mdns" in world.rules
    assert out.code == 1  # 아직 지우지 못했다
    assert rules_of(pd) == [{"name": "rcm-mdns", "state": "created"}]  # 기록을 매듭지었다
    again = go(pd, world, revert_request(run_id="b" * 32))
    assert again.code == 0 and "rcm-mdns" not in world.rules and "firewall" not in record(pd)


def test_h6_an_intent_only_entry_with_a_different_rule_is_dropped_and_the_rule_left(pd, sec):
    intent_only(pd, sec)
    world = World4()
    world.rules["rcm-mdns"] = expected_rule("rcm-mdns", action="Block")
    out = go(pd, world, revert_request())
    assert not world.ops("firewall_remove") and "rcm-mdns" in world.rules
    assert out.code == 0 and "firewall" not in record(pd)


def test_h6_an_intent_only_entry_without_a_rule_is_dropped(pd, sec):
    intent_only(pd, sec)
    world = World4()
    out = go(pd, world, revert_request())
    assert out.code == 0 and not world.ops("firewall_remove") and "firewall" not in record(pd)


def test_h6_an_adopted_rule_is_removed_like_a_made_one(pd, sec):
    seed(
        pd,
        sec,
        {"worker_sid": ME, "firewall": {"rules": [{"name": "rcm-mdns", "state": "adopted"}]}},
    )
    world = World4()
    world.rules["rcm-mdns"] = expected_rule("rcm-mdns")
    out = go(pd, world, revert_request())
    assert out.code == 0 and "rcm-mdns" not in world.rules


def test_h7_only_a_confirmed_duplicate_is_adopted_and_recorded_as_adopted(pd, sec):
    world = World4()
    world.rules["rcm-tcp-8787"] = expected_rule("rcm-tcp-8787")
    out = go(pd, world, request(port=8787))
    assert out.code == 0, out.lines
    states = {r["name"]: r["state"] for r in rules_of(pd)}
    assert states == {"rcm-tcp-8787": "adopted", "rcm-mdns": "created"}
    assert "adopted" in text_of(out)


def test_h7_a_creation_error_that_is_not_a_duplicate_is_unknown_when_a_rule_is_there(pd, sec):
    world = World4()
    world.rules["rcm-tcp-8787"] = expected_rule("rcm-tcp-8787")
    world.new_result = (False, "the firewall service did not answer in 60 seconds")
    out = go(pd, world, request(port=8787))
    assert out.code == 1 and out.unknown_steps == [STEP_FIREWALL]
    assert {"name": "rcm-tcp-8787", "state": "intent"} in rules_of(pd)
    assert not any(r["state"] in ("created", "adopted") for r in rules_of(pd))


def test_h7_a_creation_error_without_a_rule_afterwards_is_confirmed_not_changed(pd, sec):
    world = World4()
    world.new_result = (False, "access denied")
    out = go(pd, world, request(port=8787))
    assert out.code == 1 and not out.unknown_steps and not rules_of(pd)


def test_h7_a_creation_that_may_have_happened_keeps_its_intent(pd, sec):
    world = World4()
    world.new_raises = winapi.MayHaveHappened(0, "PowerShell did not answer in 60 seconds")
    out = go(pd, world, request(port=8787))
    assert out.unknown_steps == [STEP_FIREWALL]
    assert rules_of(pd) == [{"name": "rcm-tcp-8787", "state": "intent"}]


@pytest.mark.parametrize("reads", ["absent", "different"])
def test_m10_a_new_rule_is_read_back_before_it_is_recorded_as_made(pd, sec, reads):
    world = World4()
    world.new_noop = reads == "absent"
    if reads == "different":
        real = world.firewall_new

        def odd(name, display, protocol, port, program="Any"):
            ok = real(name, display, protocol, port, program)
            world.rules[name]["action"] = "Block"
            return ok

        world.firewall_new = odd
    out = go(pd, world, request(port=8787))
    assert out.code == 1 and out.unknown_steps == [STEP_FIREWALL]
    assert {"name": "rcm-tcp-8787", "state": "intent"} in rules_of(pd)


# ── H10 · H11: 작업이 돌고 있는지 읽어 말한다 ─────────────────────────────────────


def test_h10_a_task_that_is_running_after_the_start_is_reported_running(pd, sec):
    world = World4()
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.tasks == {SERVER: "running"}


def test_h10_a_task_that_cannot_be_started_is_registered_only(pd, sec):
    world = World4()
    world.run_fails = True
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.tasks == {SERVER: "registered"} and out.code == 1  # R5: 확인된 시작 실패는 실패


def test_h10_a_start_that_was_requested_but_not_seen_running_is_not_running(pd, sec):
    world = World4()
    real = world.task_run

    def quiet(label):
        real(label)
        world.states[label] = "Ready"  # 곧 끝났다
        return True

    world.task_run = quiet
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.tasks == {SERVER: "start-requested"}


def test_h10_a_matching_task_that_is_stopped_is_started(pd, sec):
    world = World4()
    world.tasks[SERVER] = the_task_xml()
    world.states[SERVER] = "Ready"
    out = go(pd, world, request(tasks=(spec(),)))
    assert world.ops("task_run") and out.tasks == {SERVER: "running"} and out.code == 0


def test_h10_a_matching_task_that_is_running_is_left_alone(pd, sec):
    world = World4()
    world.tasks[SERVER] = the_task_xml()
    out = go(pd, world, request(tasks=(spec(),)))
    assert not world.ops("task_run") and not world.ops("task_end")
    assert out.tasks == {SERVER: "running"}


@pytest.mark.parametrize(
    ("state", "says"), [("running", True), ("start-requested", False), ("registered", False)]
)
def test_h10_the_installer_says_the_server_runs_only_when_it_was_read_as_running(
    home,  # noqa: F811
    tmp_path,
    state,
    says,
):
    def outcome(req):
        return elevated.Outcome(
            0, ["registered the task"], ["registered the task"], tasks={req.tasks[0].label: state}
        )

    win = Win(tmp_path, outcome=outcome)
    assert win.setup() == 0
    assert ("the server runs now" in win.text) is says, win.text
    if not says:
        assert (
            state in win.text
            or "not confirmed" in win.text
            or "starts at the next boot" in win.text
        )


def old_port_record(pd, sec):
    seed(
        pd,
        sec,
        {
            "worker_sid": ME,
            "firewall": {
                "rules": [
                    {"name": "rcm-tcp-8787", "state": "created"},
                    {"name": "rcm-mdns", "state": "created"},
                ]
            },
        },
    )


def old_port_world() -> World4:
    world = World4()
    world.tasks[SERVER] = the_task_xml()
    world.rules["rcm-tcp-8787"] = expected_rule("rcm-tcp-8787")
    world.rules["rcm-mdns"] = expected_rule("rcm-mdns")
    return world


def test_h11_a_new_port_restarts_the_running_task_and_then_removes_the_old_rule(pd, sec):
    old_port_record(pd, sec)
    world = old_port_world()
    out = go(pd, world, request(tasks=(spec(),), port=9000))
    kinds = [c[0] for c in world.calls if c[0] in ("task_end", "task_run", "firewall_new")]
    assert "task_end" in kinds and "task_run" in kinds
    assert kinds.index("task_end") < kinds.index("task_run")
    assert out.code == 0, out.lines
    assert set(world.rules) == {"rcm-tcp-9000", "rcm-mdns"}
    assert out.tasks == {SERVER: "running"}


def test_h11_an_unconfirmed_restart_keeps_both_rules_and_says_restart_required(pd, sec):
    old_port_record(pd, sec)
    world = old_port_world()
    world.run_fails = True
    out = go(pd, world, request(tasks=(spec(),), port=9000))
    assert out.code == 1 and "restart required" in text_of(out)
    assert {"rcm-tcp-8787", "rcm-tcp-9000"} <= set(world.rules)
    assert {r["name"] for r in rules_of(pd)} >= {"rcm-tcp-8787", "rcm-tcp-9000"}


def test_h11_the_same_port_does_not_restart_a_running_task(pd, sec):
    old_port_record(pd, sec)
    world = old_port_world()
    go(pd, world, request(tasks=(spec(),), port=8787))
    assert not world.ops("task_end") and not world.ops("task_run")


def test_h11_a_replaced_running_task_is_restarted_too(pd, sec):
    world = World4()
    world.tasks[SERVER] = the_task_xml(
        arguments=(
            "-m",
            "remote_ci_monitor.worker_keeper",
            "--role",
            "serve",
            "--config",
            r"C:\old\s.toml",
        )
    )
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert world.ops("task_end") and world.ops("task_run") and out.tasks == {SERVER: "running"}


# ── M5: 처음 설치가 실패하면 워커 계정을 잡아 두지 않는다 ──────────────────────────


def test_m5_a_first_setup_that_changed_nothing_leaves_no_worker_claim(pd, sec):
    world = World4()
    world.fail["task_create"] = OSError(0, "access denied", None, 5)
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and not out.done
    doc = record(pd) if pd.file.exists() else {}
    assert "worker_sid" not in doc


def test_m5_a_claim_stays_when_something_was_done_or_is_unknown(pd, sec):
    world = World4()
    world.read_error_after_create = OSError(0, "no answer", None, 5)
    go(pd, world, request(tasks=(spec(),)))
    assert record(pd)["worker_sid"] == ME


# ── M7: 요약의 꼴 ────────────────────────────────────────────────────────────────


def good_summary(run_id: str, **kw) -> dict:
    doc = {
        "run_id": run_id,
        "status": "done",
        "done": ["x"],
        "failed": [],
        "not_done": [],
        "finished": [],
        "unknown": [],
        "changed": ["x"],
        "networks": [],
        "lines": ["fine"],
        "tasks": {},
    }
    doc.update(kw)
    return doc


def test_m7_a_well_formed_summary_is_a_success(pd, sec):
    seed(pd, sec, {"worker_sid": ME})
    req = request()
    store_for(pd).write_result(good_summary(req.run_id))
    out = elevated.launch(req, run_elevated=Launcher(code=0), python="py", environ=pd.env)
    assert out.code == 0 and not out.unknown


@pytest.mark.parametrize(
    "bad",
    [
        {"not_done": ["the firewall rules"]},
        {"failed": ["it broke"]},
        {"unknown": ["the task x"]},
        {"status": "failed"},
        {"status": "weird"},
        {"lines": "text"},
        {"done": [1]},
        {"failed": None},
        {"not_done": "x"},
        {"tasks": []},
        {"tasks": {"x": 1}},
    ],
    ids=lambda b: next(iter(b)) + "=" + repr(next(iter(b.values())))[:12],
)
def test_m7_an_inconsistent_or_malformed_summary_is_result_unknown(pd, sec, bad):
    seed(pd, sec, {"worker_sid": ME})
    req = request()
    store_for(pd).write_result(good_summary(req.run_id, **bad))
    out = elevated.launch(req, run_elevated=Launcher(code=0), python="py", environ=pd.env)
    assert out.code == 1 and out.unknown and "result unknown" in text_of(out)


def test_m7_a_summary_without_a_required_key_is_result_unknown(pd, sec):
    seed(pd, sec, {"worker_sid": ME})
    req = request()
    doc = good_summary(req.run_id)
    del doc["not_done"]
    store_for(pd).write_result(doc)
    out = elevated.launch(req, run_elevated=Launcher(code=0), python="py", environ=pd.env)
    assert out.code == 1 and out.unknown


def test_m7_a_summary_names_the_unknown_steps_to_the_installer(pd, sec):
    world = World4()
    world.read_error_after_create = OSError(0, "no answer", None, 5)
    out = elevated.launch(
        request(tasks=(spec(),)),
        run_elevated=Launcher(world=world, pd=pd),
        python="py",
        environ=pd.env,
    )
    assert out.unknown and out.unknown_steps == [STEP_TASK]


# ── M8: 기록을 고치다 난 오류 ────────────────────────────────────────────────────


def test_m8_a_record_write_that_fails_is_part_of_the_outcome_not_an_exception(pd, sec, monkeypatch):
    world = World4()
    real = installed.Store._write
    seen = {"n": 0}

    def flaky(self, path, doc):
        if path.name == installed.FILE_NAME:
            seen["n"] += 1
            if seen["n"] == 3:  # 계정 · 의도 다음, 「만들었다」를 적을 때
                raise OSError(28, "No space left on device")
        return real(self, path, doc)

    monkeypatch.setattr(installed.Store, "_write", flaky)
    try:
        out = go(pd, world, request(port=8787))
    except OSError as e:
        pytest.fail(f"the record error escaped the outcome: {e}")
    assert out.code == 1 and "rcm-tcp-8787" in world.rules
    assert out.unknown_steps == [STEP_FIREWALL]
    assert "record" in text_of(out) and "No space" in text_of(out)
    assert installed.read_result(pd.env, out_run_id(out, pd)) is not None


def out_run_id(out, pd) -> str:
    return installed.read(pd.env, installed.RESULT_NAME, check=False)["run_id"]


def test_m8_a_record_write_that_fails_before_any_step_changes_nothing(pd, sec, monkeypatch):
    def broken(self, path, doc):
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(installed.Store, "_write", broken)
    try:
        out = go(pd, World4(), request(port=8787))
    except OSError as e:
        pytest.fail(f"the record error escaped the outcome: {e}")
    assert out.code == 1 and not out.unknown_steps and "No space" in text_of(out)


# ── M13: 거절한 뒤의 요약은 폴더를 옮기지 않는다 ──────────────────────────────────


def untrusted(pd, sec) -> None:
    pd.folder.mkdir()
    doc = json.dumps({"v": 1, "worker_sid": ME})
    (pd.folder / "installed.json").write_text(doc, encoding="utf-8")
    sec.sddls[str(pd.folder)] = f"O:{ME}D:P(A;OICI;FA;;;{ME})(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"
    sec.sddls[str(pd.folder / "installed.json")] = installed.file_sddl("BA")


def test_m13_a_refused_read_is_not_followed_by_a_quarantine_when_the_summary_is_written(pd, sec):
    untrusted(pd, sec)
    out = go(pd, World4(), revert_request())
    assert out.code == 1 and sec.moved == [] and out.unwritten
    assert (pd.folder / "installed.json").exists()


def test_m13_the_quarantine_notice_is_part_of_the_summary(pd, sec):
    untrusted(pd, sec)
    out = go(pd, World4(), request(port=8787))
    assert sec.moved and "cannot be trusted" in text_of(out) and "untrusted" in text_of(out)
    summary = installed.read(pd.env, installed.RESULT_NAME, check=False)
    assert "cannot be trusted" in "\n".join(summary["lines"])


# ── H12: 알려진 구역의 꼴 ────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "bad",
    [
        {"network": {"profiles": {}}},
        {"network": []},
        {"firewall": {"rules": "x"}},
        {"firewall": ["x"]},
        {"worker_sid": 5},
        {"ssh": []},
        {"ssh": {"admin_key": "x"}},
        {"ssh": {"admin_key": {"fingerprint": 5}}},
    ],
    ids=lambda b: json.dumps(b)[:40],
)
@pytest.mark.parametrize("kind", ["revert", "setup"])
def test_h12_a_malformed_known_section_refuses_and_leaves_the_file_untouched(pd, sec, bad, kind):
    doc = {"worker_sid": ME, "sshd": {"state": "installed"}}
    doc.update(bad)
    seed(pd, sec, doc)
    before = pd.file.read_bytes()
    world = World4()
    req = revert_request() if kind == "revert" else request(port=8787)
    out = go(pd, world, req)
    assert out.code == 1 and pd.file.read_bytes() == before
    assert not world.changed_anything()
    assert "installed.json" in text_of(out)


def test_h12_the_shape_check_names_the_section(pd, sec):
    assert installed.shape_problem({"v": 1, "network": {"profiles": {}}}) is not None
    assert "network" in installed.shape_problem({"v": 1, "network": {"profiles": {}}})
    full = {
        "fingerprint": "SHA256:x",
        "pair_id": "0" * 32,
        "inserted_at": "2026-12-16T01:00:00Z",
        "expires_at": "2027-01-15T01:00:00Z",
    }
    assert installed.shape_problem({"v": 1, "ssh": {"admin_key": full}}) is None
    assert installed.shape_problem({"v": 1, "sshd": {"anything": [1]}}) is None


# ── winnet: 쓰는 글 ──────────────────────────────────────────────────────────────


def test_m9_the_profile_script_does_not_skip_an_adapter_it_cannot_query():
    script = winnet.profiles_script()
    line = next(x for x in script.splitlines() if "Get-NetAdapter" in x)
    assert "-ErrorAction Stop" in line and "SilentlyContinue" not in line


def test_m11_the_rule_script_reads_the_remote_address_and_the_rule_wants_any():
    assert "Get-NetFirewallAddressFilter" in winnet.rule_script_get("rcm-tcp-8787")
    assert "remote_address" in winnet.rule_script_get("rcm-tcp-8787")
    assert elevated.rule_differences("rcm-tcp-8787", expected_rule("rcm-tcp-8787")) == []
    narrow = expected_rule("rcm-tcp-8787", remote_address="192.168.1.0/24")
    assert "remote_address" in elevated.rule_differences("rcm-tcp-8787", narrow)


def test_h7_the_new_rule_script_tells_a_duplicate_apart_from_other_errors():
    script = winnet.rule_script_new("rcm-tcp-8787", "rcm 8787", "TCP", 8787)
    assert winnet.DUPLICATE_MARK in script and "183" in script
    assert "try" in script and "catch" in script


def test_h7_the_real_world_reports_a_duplicate_only_for_the_mark(monkeypatch):
    real = winnet.Real()
    monkeypatch.setattr(real, "_ps", lambda script: winnet.DUPLICATE_MARK + "\n")
    assert real.firewall_new("rcm-mdns", "rcm mdns", "UDP", 5353) == (False, winnet.DUPLICATE)
    monkeypatch.setattr(real, "_ps", lambda script: "")
    assert real.firewall_new("rcm-mdns", "rcm mdns", "UDP", 5353) == (True, "")

    def broken(script):
        raise OSError("access denied")

    monkeypatch.setattr(real, "_ps", broken)
    ok, why = real.firewall_new("rcm-mdns", "rcm mdns", "UDP", 5353)
    assert not ok and why != winnet.DUPLICATE

    def timed_out(script):
        raise winapi.MayHaveHappened("PowerShell did not answer")

    monkeypatch.setattr(real, "_ps", timed_out)
    with pytest.raises(winapi.MayHaveHappened):
        real.firewall_new("rcm-mdns", "rcm mdns", "UDP", 5353)


def test_n2_the_children_get_a_small_allow_listed_environment(monkeypatch):
    monkeypatch.setattr(winapi, "system_folder", lambda: r"C:\Windows\System32")
    monkeypatch.setattr(winapi, "program_data_folder", lambda: r"C:\ProgramData")
    monkeypatch.setenv("PSModulePath", "evil")
    monkeypatch.setenv("TEMP", r"C:\Users\me\Temp")
    env = winapi.clean_environment()
    assert set(env) == {"SystemRoot", "windir", "ProgramData", "TEMP", "TMP", "PATH"}
    assert env["SystemRoot"] == env["windir"] == r"C:\Windows"
    assert env["TEMP"] == env["TMP"] == r"C:\Windows\Temp"
    assert env["PATH"] == r"C:\Windows\System32" and env["ProgramData"] == r"C:\ProgramData"


def test_n2_the_schtasks_and_powershell_calls_pass_that_environment(monkeypatch):
    seen: list[dict | None] = []

    class Done:
        returncode, stdout, stderr = 0, b"", b""

    def fake_run(argv, **kw):
        seen.append(kw.get("env"))
        return Done()

    monkeypatch.setattr(winapi, "system_folder", lambda: r"C:\Windows\System32")
    monkeypatch.setattr(winapi, "program_data_folder", lambda: r"C:\ProgramData")
    monkeypatch.setattr(winnet.subprocess, "run", fake_run)
    monkeypatch.setattr(elevated.subprocess, "run", fake_run)
    store = installed.Store({"ProgramData": "x"})
    winnet.Real()._ps(winnet.PREAMBLE + "1\n")
    elevated.RealWorld(store)._schtasks("/Query")
    assert len(seen) == 2 and all(env == winapi.clean_environment() for env in seen)


# ── WM138: 사용자가 쓸 수 있는 파일은 읽지도 않는다 ──────────────────────────────────


def test_wm138_no_file_of_the_user_state_is_read_during_a_run(pd, sec, tmp_path, monkeypatch):
    # R4 Group 5: 파일 내용이 그대로인 것은 읽지 않았다는 증거가 못 된다 — 읽기를 기록한다
    import builtins
    import io
    import os
    import pathlib

    recorded_state(pd, sec, ports=(8787,), mdns=False, profiles=[])
    local = tmp_path / "LocalAppData"
    state = local / "rcm" / "state"
    state.mkdir(parents=True)
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setenv("USERPROFILE", str(tmp_path))
    for name in ("revert-wanted", "firewall.json", "network.json"):
        (state / name).write_text('{"rules": ["*"]}', encoding="utf-8")
    reads: list[str] = []

    def spy(real):
        def wrapper(file, *a, **k):
            if isinstance(file, (str, bytes, os.PathLike)):
                reads.append(os.fsdecode(file))
            return real(file, *a, **k)

        return wrapper

    monkeypatch.setattr(builtins, "open", spy(builtins.open))
    monkeypatch.setattr(io, "open", spy(io.open))
    monkeypatch.setattr(os, "open", spy(os.open))
    real_open = pathlib.Path.open

    def path_open(self, *a, **k):
        reads.append(str(self))
        return real_open(self, *a, **k)

    monkeypatch.setattr(pathlib.Path, "open", path_open)
    world = FakeWorld()
    world.rules = {"rcm-tcp-8787": expected_rule("rcm-tcp-8787")}
    go(pd, world, request(revert=True))
    assert any(r.endswith("installed.json") for r in reads), reads  # 기록은 읽는다 — 장치가 산다
    user = str(local).casefold()
    assert not [r for r in reads if r.casefold().startswith(user)], reads


# ── RealWorld.task_create: 파일을 올려 두고 치우는 길 ───────────────────────────────


def test_the_real_task_create_stages_the_xml_in_the_admin_folder_and_cleans_up(
    pd, sec, monkeypatch
):
    seen: dict[str, object] = {}

    class Done:
        returncode, stdout, stderr = 0, b"", b""

    def fake_schtasks(argv, **kw):
        path = argv[argv.index("/XML") + 1]
        seen["argv"] = argv
        seen["path"] = path
        seen["bytes"] = open(path, "rb").read()
        return Done()

    monkeypatch.setattr(winapi, "system_folder", lambda: r"C:\Windows\System32")
    monkeypatch.setattr(winapi, "program_data_folder", lambda: r"C:\ProgramData")
    monkeypatch.setattr(elevated.subprocess, "run", fake_schtasks)
    store = store_for(pd)
    xml = the_task_xml()
    elevated.RealWorld(store).task_create(SERVER, xml, True)
    path = str(seen["path"])
    assert seen["bytes"] == xml and path.startswith(str(pd.folder)) and "/F" in seen["argv"]
    assert "/Create" in seen["argv"] and SERVER in seen["argv"]
    import os

    assert not os.path.exists(path)  # 치웠다


def test_the_real_task_create_cleans_up_when_schtasks_fails(pd, sec, monkeypatch):
    class Done:
        returncode, stdout, stderr = 1, b"", b"ERROR: Access is denied"

    staged: list[str] = []

    def fake_schtasks(argv, **kw):
        staged.append(argv[argv.index("/XML") + 1])
        return Done()

    monkeypatch.setattr(winapi, "system_folder", lambda: r"C:\Windows\System32")
    monkeypatch.setattr(winapi, "program_data_folder", lambda: r"C:\ProgramData")
    monkeypatch.setattr(elevated.subprocess, "run", fake_schtasks)
    with pytest.raises(OSError, match="denied"):
        elevated.RealWorld(store_for(pd)).task_create(SERVER, the_task_xml())
    import os

    assert staged and not os.path.exists(staged[0])


# ── 설치 쪽이 쓴 작업 파일을 doctor 가 읽는다 ───────────────────────────────────────


def test_the_task_file_a_coordinator_setup_writes_is_read_by_doctor(home, tmp_path):  # noqa: F811
    from remote_ci_monitor import doctor

    win = Win(tmp_path)
    assert win.setup() == 0
    service = doctor._read_task(win.service)
    assert service.argv[1:3] == ["-m", "remote_ci_monitor.worker_keeper"]
    assert "--role" in service.argv and "serve" in service.argv
