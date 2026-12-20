"""M17 PR7 라운드 6 — 장부의 빈틈 · 재시작과 옛 규칙 · 비교와 결과 통로 (승격된 쪽).

뿌리는 하나다: 라운드 5 의 장부(`Outcome.changed`)가 모든 바꾸는 일에 닿지 않았다. 망 기록을
매듭지은 일은 장부에 오르지 않아 성공한 요약을 스스로 거절했고, 방금 적은 의도를 거두는 일은
장부에 올라 되돌려도 되는 실행을 되돌리지 못하게 했다. 바깥 세계는 `FakeWorld` 의 가짜다.
"""

from __future__ import annotations

import pytest

from m17_pr7_support import Clock, make_pd, make_sec
from remote_ci_monitor import elevated, installed, winapi, winnet
from remote_ci_monitor.core import setup as core
from test_m17_pr7_elevated import (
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
    the_task_xml,
)
from test_m17_pr7_round4 import World4, text_of
from test_m17_pr7_round5 import World5, intent_entry, matching_task, old_port_record

OTHER_GUID = "{00000000-0000-0000-0000-000000000009}"
STEP_NETWORK = "the network category"
RUN = "ab12cd34ef56ab12cd34ef56ab12cd34"


@pytest.fixture
def sec(monkeypatch):
    return make_sec(monkeypatch)


@pytest.fixture
def pd(tmp_path, sec):
    return make_pd(tmp_path)


def steady(pd, sec, *, profiles=None) -> World5:
    """서버 작업은 이미 돌고, 두 방화벽 규칙은 기록되어 맞게 있다 — 바꿀 것은 망 범주뿐이다."""
    world = World5()
    matching_task(world, "Running")
    recorded_state(pd, sec, ports=(8787,), mdns=True, profiles=profiles or [])
    world.rules = {
        "rcm-tcp-8787": expected_rule("rcm-tcp-8787"),
        "rcm-mdns": expected_rule("rcm-mdns"),
    }
    world.profile_list = [profile(name=SSID)]
    return world


def launched(pd, world, req):
    return elevated.launch(
        req, run_elevated=Launcher(world=world, pd=pd), python="py", environ=pd.env
    )


# ── 장부(N1 · R6-1): 망 기록을 매듭지은 일은 바꾼 일이다 ─────────────────────────────


def test_r6a_a_network_only_change_is_a_valid_summary_for_the_parent(pd, sec):
    world = steady(pd, sec)
    out = launched(pd, world, request(tasks=(spec(),), port=8787, network=(change(),)))
    assert out.code == 0 and not out.unknown, text_of(out)
    assert world.profile_list[0]["category"] == "Private"
    assert any("network" in c for c in out.changed)


def test_r6a_an_intent_read_as_private_is_kept_and_adds_nothing_to_the_ledger(pd, sec):
    world = steady(pd, sec, profiles=[intent_entry()])
    world.profile_list = [profile(name=SSID, category="Private")]
    out = launched(pd, world, request(tasks=(spec(),), port=8787))
    assert out.code == 0 and not out.unknown, text_of(out)
    # R8-1: 풀지 못한 의도는 Private 으로 읽어도 바꿈으로 오르지 않는다 — 장부에도 없다
    assert [e["state"] for e in record(pd)["network"]["profiles"]] == ["intent"]
    assert not any("network" in c for c in out.changed), out.changed


def test_r6a_unclaim_does_not_run_after_a_network_change(pd, sec):
    class Second(World4):
        def set_category(self, index, category):
            if index == 9:  # 두 번째 망은 바뀌지 않는다
                self._set_called = True
                self.calls.append(("set_category", index, category))
                return
            super().set_category(index, category)

    world = Second()
    world.profile_list = [
        profile(name=SSID),
        profile(guid=OTHER_GUID, name="Other", index=9),
    ]
    other = elevated.NetworkChange(guid=OTHER_GUID, name="Other")
    out = go(pd, world, request(network=(change(), other)))
    assert out.code == 1 and out.changed
    assert world.profile_list[0]["category"] == "Private"
    assert record(pd)["worker_sid"] == ME, "the claim was undone after a network change"
    assert [e["state"] for e in record(pd)["network"]["profiles"]] == ["changed"]


# ── 장부(N6): 방금 적은 의도를 거두는 일은 바꾼 일이 아니다 ───────────────────────────


def test_r6a_withdrawing_an_intent_this_run_just_wrote_is_not_a_change_for_a_network(pd, sec):
    world = World4()
    world.profile_list = [profile(name=SSID)]
    world.set_noop = True  # 바꾸는 호출이 아무 일도 하지 못했다 — 다시 읽으면 아직 Public
    out = go(pd, world, request(network=(change(),)))
    assert out.code == 1 and "cannot set the network" in text_of(out)
    assert not out.changed, out.changed
    assert "worker_sid" not in (record(pd) if pd.file.exists() else {})
    assert "network" not in (record(pd) if pd.file.exists() else {})


def test_r6a_withdrawing_an_intent_this_run_just_wrote_is_not_a_change_for_a_rule(pd, sec):
    world = World5()
    world.fail["firewall_new"] = OSError(0, "access denied", None, 5)
    out = go(pd, world, request(port=8787))
    assert out.code == 1 and "cannot make the firewall rule" in text_of(out)
    assert not out.changed, out.changed
    assert "worker_sid" not in (record(pd) if pd.file.exists() else {})


def test_r6a_withdrawing_a_record_that_was_there_before_is_a_change(pd, sec):
    seed(pd, sec, {"worker_sid": ME, "network": {"profiles": [intent_entry()]}})
    world = World4()
    world.profile_list = [profile(name=SSID)]
    world.set_noop = True
    out = go(pd, world, request(network=(change(),)))
    assert out.code == 1 and out.changed, "an earlier record was rewritten"
    assert record(pd)["worker_sid"] == ME


# ── 장부(R6-2): 풀지 못한 계정 표시는 「바뀐 것 없음」이 아니다 ───────────────────────


class FailsToUnclaim(installed.Store):
    def update(self, change_it):
        if getattr(change_it, "__name__", "") == "drop":  # `unclaim` 의 고침
            raise OSError(28, "no space left on device")
        return super().update(change_it)


def test_r6a_a_worker_claim_that_cannot_be_undone_is_an_outstanding_change(pd, sec):
    world = World5()
    world.fail["task_create"] = OSError(0, "access denied", None, 5)
    clock = Clock()
    store = FailsToUnclaim(pd.env, stamp=lambda: "20261216T010203", clock=clock, sleep=clock.sleep)
    out = elevated.run(request(run_id=RUN, tasks=(spec(),)), world, store)
    assert out.code == 1 and out.changed, "the claim stayed in the record but nothing says so"
    assert "worker account" in text_of(out)
    assert record(pd)["worker_sid"] == ME
    saved = installed.read_result(pd.env, RUN)
    assert saved is not None and saved["changed"], saved
    again = elevated.launch(
        request(run_id=RUN, tasks=(spec(),)),
        run_elevated=Launcher(code=1),
        python="py",
        environ=pd.env,
    )
    assert again.changed or again.unknown


# ── 장부(N12): 종료 3 은 기록을 믿지 못했고 아무것도 바꾸지 않았을 때만 ───────────────────


@pytest.mark.parametrize(
    ("outcome", "code"),
    [
        (dict(refused=True, unwritten=True, changed=["started the task x"]), 1),
        (dict(refused=True, unwritten=True), 3),
    ],
    ids=["a change was made", "nothing was changed"],
)
def test_r6a_main_exits_3_only_when_the_ledger_is_empty(monkeypatch, outcome, code):
    out = elevated.Outcome(1, ["x"], failed=["x"], **outcome)
    monkeypatch.setattr(elevated, "decode", lambda text: type("R", (), {"digest": ""})())
    monkeypatch.setattr(elevated, "files_problem", lambda digest: None)
    monkeypatch.setattr(elevated, "run", lambda req, world, store: out)
    monkeypatch.setattr(elevated, "RealWorld", lambda store: None)
    monkeypatch.setattr(installed, "Store", lambda: None)
    monkeypatch.setattr(elevated, "_pause", lambda: None)
    assert elevated.main(["x"]) == code


# ── 옛 TCP 규칙(N3): 요청한 서버 작업이 돈다고 읽은 뒤에만 거둔다 ───────────────────────

NEW_LABEL = "com.remote-ci-monitor.server-b"


def two_servers(pd, sec) -> World5:
    old_port_record(pd, sec, 8881)
    world = World5()
    matching_task(world, "Running")  # 옛 서버: 8881 로 돈다
    world.rules["rcm-tcp-8881"] = expected_rule("rcm-tcp-8881")
    world.rules["rcm-mdns"] = expected_rule("rcm-mdns")
    return world


def test_r6b_a_new_task_that_cannot_start_does_not_retire_the_running_servers_rule(pd, sec):
    world = two_servers(pd, sec)
    world.run_fails = True
    req = request(revert=True, tasks=(spec(label=NEW_LABEL),), port=8882)
    out = go(pd, world, req)
    assert out.code == 1 and out.tasks == {NEW_LABEL: "registered"}
    assert "rcm-tcp-8881" in world.rules, "the old server still listens on 8881"
    assert "rcm-tcp-8881" in {e["name"] for e in record(pd)["firewall"]["rules"]}
    assert "rcm-tcp-8882" in world.rules


def test_r6b_a_new_task_that_runs_retires_the_old_rule(pd, sec):
    world = two_servers(pd, sec)
    req = request(revert=True, tasks=(spec(label=NEW_LABEL),), port=8882)
    out = go(pd, world, req)
    assert out.code == 0, text_of(out)
    assert out.tasks == {NEW_LABEL: "running"}
    assert set(world.rules) == {"rcm-tcp-8882", "rcm-mdns"}


# ── 재시작(N4): 확인하지 못한 재시작은 다음 실행이 이어 한다 ─────────────────────────────


def test_r6b_a_restart_that_was_not_seen_through_is_asked_for_again_on_a_retry(pd, sec):
    world = World5()
    matching_task(world, "Running")
    world.end_lag = 99  # `/End` 는 받아들여지지만 작업은 계속 Running 으로 읽힌다
    first = go(pd, world, request(tasks=(spec(),), port=8787, restart=True))
    assert first.code == 1 and "restart required" in text_of(first)
    assert record(pd)["restart_pending"] == [SERVER]
    # 설치 쪽은 이번에 설정이 같다고 보고 `restart=False` 로 다시 묻는다. 작업은 아직 돈다
    world.end_lag, world._lag_left = 0, 0
    world.states[SERVER] = "Running"
    before = len(world.ops("task_end"))
    again = go(pd, world, request(run_id="b" * 32, tasks=(spec(),), port=8787))
    assert again.code == 0, text_of(again)
    assert len(world.ops("task_end")) == before + 1 and world.ops("task_run")
    assert "restart_pending" not in record(pd)


def test_r6b_a_restart_that_is_confirmed_leaves_no_pending_mark(pd, sec):
    world = World5()
    matching_task(world, "Running")
    out = go(pd, world, request(tasks=(spec(),), port=8787, restart=True))
    assert out.code == 0 and "restart_pending" not in record(pd)


def test_r6b_an_accepted_stop_that_was_never_seen_is_not_a_confirmed_stop(pd, sec):
    world = World5()
    matching_task(world, "Running")
    world.unreadable_from = 2  # `/End` 뒤로는 상태를 읽지 못한다
    out = go(pd, world, request(tasks=(spec(),), restart=True))
    assert out.code == 1 and not world.ops("task_run")
    assert record(pd)["restart_pending"] == [SERVER]


def test_r6b_the_pending_mark_must_be_a_list_of_task_names(pd, sec):
    for bad in ("x", [1], ["a b"], {"a": 1}, None):
        seed(pd, sec, {"worker_sid": ME, "restart_pending": bad})
        world = World5()
        out = go(pd, world, request(tasks=(spec(),)))
        assert out.code == 1 and "restart_pending" in text_of(out), (bad, text_of(out))
        assert not world.calls  # 기록을 믿지 못해 아무것도 하지 않았다


# ── 비교(N9): 인자는 있는 그대로, 시작을 막는 설정도 본다 ────────────────────────────────


def facts_with(replace=(), add_setting=""):
    text = the_task_xml().decode("utf-16")
    for old, new in replace:
        assert old in text
        text = text.replace(old, new)
    if add_setting:
        text = text.replace("</Settings>", add_setting + "</Settings>")
    return core.task_facts(text.encode("utf-16"))


def differences(found):
    wanted = core.task_facts(the_task_xml())
    return elevated.task_differences(found, wanted, lambda user: ME)


@pytest.mark.parametrize(
    "old_new",
    [("--role serve ", '--role "serve " '), ("--role serve ", '--role " serve" ')],
    ids=["trailing space", "leading space"],
)
def test_r6d_an_argument_with_a_space_is_not_the_same_argument(old_new):
    found = facts_with(replace=[old_new])
    assert [a for a in found.arguments if a.strip() == "serve" and a != "serve"]
    assert differences(found) == ["program"]


def test_r6d_the_program_path_is_compared_without_case():
    found = facts_with(replace=[(r"C:\Tools\rcm venv", r"c:\tools\RCM VENV")])
    assert differences(found) == []


@pytest.mark.parametrize(
    "setting",
    [
        "<RunOnlyIfIdle>true</RunOnlyIfIdle>",
        "<RunOnlyIfNetworkAvailable>true</RunOnlyIfNetworkAvailable>",
        "<StartWhenAvailable>true</StartWhenAvailable>",
        "<AllowStartOnDemand>false</AllowStartOnDemand>",
    ],
)
def test_r6d_a_setting_that_can_stop_a_start_is_a_difference(setting):
    assert differences(facts_with(add_setting=setting)) == ["settings"]


def test_r6d_the_defaults_of_those_settings_are_what_rcm_writes():
    written = core.task_facts(the_task_xml())
    spelled = facts_with(
        add_setting=(
            "<RunOnlyIfIdle>false</RunOnlyIfIdle><StartWhenAvailable>false</StartWhenAvailable>"
            "<AllowStartOnDemand>true</AllowStartOnDemand>"
            "<RunOnlyIfNetworkAvailable>false</RunOnlyIfNetworkAvailable>"
        )
    )
    assert written.settings == spelled.settings and differences(spelled) == []


# ── 구조 있는 중복 결과(N10): 글이 같다고 중복이 아니다 ──────────────────────────────────


def test_r6d_an_ordinary_error_with_the_duplicate_text_is_not_a_duplicate(monkeypatch):
    real = winnet.Real()

    def broken(script):
        raise OSError(winnet.DUPLICATE)

    monkeypatch.setattr(real, "_ps", broken)
    ok, why = real.firewall_new("rcm-mdns", "rcm mdns", "UDP", 5353)
    assert not ok and why == winnet.DUPLICATE
    assert not isinstance(why, getattr(winnet, "Duplicate", ()))


def test_r6d_the_duplicate_mark_of_the_script_is_a_duplicate(monkeypatch):
    real = winnet.Real()
    monkeypatch.setattr(real, "_ps", lambda script: winnet.DUPLICATE_MARK + "\n")
    ok, why = real.firewall_new("rcm-mdns", "rcm mdns", "UDP", 5353)
    assert not ok and isinstance(why, getattr(winnet, "Duplicate", ()))


def test_r6d_a_failure_whose_text_equals_the_duplicate_text_does_not_adopt_a_matching_rule(pd, sec):
    world = World4()
    world.rules["rcm-tcp-8787"] = expected_rule("rcm-tcp-8787")
    world.rules["rcm-mdns"] = expected_rule("rcm-mdns")
    world.new_result = (False, str(winnet.DUPLICATE))  # 같은 글, 구조는 없다
    out = go(pd, world, request(port=8787))
    assert out.code == 1 and out.unknown_steps == ["the firewall rules"], text_of(out)
    adopted = [e for e in record(pd)["firewall"]["rules"] if e["state"] == "adopted"]
    assert not adopted


def test_r6d_a_structured_duplicate_of_the_same_rule_is_adopted(pd, sec):
    world = World4()
    world.rules["rcm-tcp-8787"] = expected_rule("rcm-tcp-8787")
    world.rules["rcm-mdns"] = expected_rule("rcm-mdns")
    world.new_result = (False, winnet.DUPLICATE)
    out = go(pd, world, request(port=8787))
    assert {"name": "rcm-mdns", "state": "adopted"} in record(pd)["firewall"]["rules"], text_of(out)


# ── 정리 실패가 설치 쪽에 닿는다(N12) ─────────────────────────────────────────────────────


def test_r6d_a_lock_release_failure_after_the_summary_reaches_the_parent(pd, sec, monkeypatch):
    fake_release = winapi.release_mutex

    def release(handle):
        fake_release(handle)
        if sec.handles.get(handle) == installed.OPERATION_MUTEX_NAME:
            raise OSError(6, "the handle is invalid")

    monkeypatch.setattr(winapi, "release_mutex", release)
    out = launched(pd, World5(), request(tasks=(spec(),), port=8787))
    assert out.code == 1 and out.changed, text_of(out)
    assert "handle is invalid" in text_of(out), text_of(out)
    assert any("lock" in f for f in out.failed), out.failed
    saved = installed.read_result(pd.env, RUN)
    assert saved is not None and saved["status"] == "failed" and saved["failed"]


# ── 말하는 쪽(R6-3 · R6-4) ──────────────────────────────────────────────────────────────


def test_r6c_the_administrator_step_does_not_say_nothing_was_changed(pd, sec):
    sec.open_error = OSError(5, "access is denied")
    out = go(pd, FakeWorld(), request(tasks=(spec(),)))
    text = text_of(out)
    assert "nothing was changed" not in text, text
    assert "the administrator step changed nothing" in text, text


def test_r6c_a_record_that_cannot_be_trusted_says_the_step_changed_nothing_too(pd, sec):
    from test_m17_pr7_round4 import untrusted

    untrusted(pd, sec)
    out = go(pd, FakeWorld(), revert_request())
    assert "nothing was changed" not in text_of(out), text_of(out)
    assert "the administrator step changed nothing" in text_of(out)


def test_r6c_a_lock_that_is_busy_and_a_lock_that_cannot_be_opened_read_differently(pd, sec):
    sec.wait_results[installed.OPERATION_MUTEX_NAME] = "timeout"
    busy = go(pd, FakeWorld(), request(tasks=(spec(),)))
    sec.wait_results.clear()
    sec.open_error = OSError(5, "access is denied")
    broken = go(pd, FakeWorld(), request(run_id="b" * 32, tasks=(spec(),)))
    assert busy.lock_refused and broken.lock_refused
    assert "another program holds" in text_of(busy) and "cannot open" not in text_of(busy)
    assert "cannot open" in text_of(broken) and "another program holds" not in text_of(broken)


def test_r6c_the_parent_words_exit_4_so_that_it_covers_a_busy_and_an_unopenable_lock(pd, sec):
    seed(pd, sec, {"worker_sid": ME})
    out = elevated.launch(
        request(tasks=(spec(),), port=8787),
        run_elevated=Launcher(code=4),
        python="py",
        environ=pd.env,
    )
    text = text_of(out)
    assert "holds" in text and "could not be opened" in text
    assert "the administrator step changed nothing" in text and "nothing was changed" not in text


# ── N15: 이름 검사의 두 겹을 따로 겨눈다 ─────────────────────────────────────────────


def test_r6f_the_name_check_before_removal_holds_when_the_record_check_is_skipped(
    pd, sec, monkeypatch
):
    """기록의 꼴 검사가 이름을 놓쳐도(여기서는 그 검사를 끈다) 지우는 쪽이 이름을 다시 본다 —
    와일드카드 이름으로 규칙을 찾거나 지우지 않고 기록에서만 뺀다."""
    monkeypatch.setattr(installed, "_rule_entry_problem", lambda item: None)
    seed(pd, sec, {"worker_sid": ME, "firewall": {"rules": [{"name": "*", "state": "created"}]}})
    world = FakeWorld()
    world.rules = {"rcm-tcp-8787": expected_rule("rcm-tcp-8787")}
    out = go(pd, world, revert_request())
    assert not world.ops("firewall_remove") and not world.ops("firewall_rule"), out.lines
    assert "left alone and dropped" in text_of(out), out.lines
    assert set(world.rules) == {"rcm-tcp-8787"}


def test_r6c_a_record_file_that_cannot_be_trusted_says_the_step_changed_nothing_too(pd, sec):
    seed(pd, sec, {"worker_sid": ME})
    sec.sddls[str(pd.file)] = "O:S-1-5-21-9-9-9-9D:P(A;;FA;;;S-1-5-21-9-9-9-9)(A;;FA;;;BA)"
    out = go(pd, FakeWorld(), revert_request())
    text = text_of(out)
    assert out.code == 1 and "cannot be trusted" in text, text
    assert "nothing was changed" not in text, text
    assert "the administrator step changed nothing" in text, text
