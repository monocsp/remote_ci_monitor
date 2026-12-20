"""M17 PR7 라운드 7 — 다시 띄움 쪽지를 일 앞에 적는다 · 거두지 못한 의도는 바꾼 일이다 · 말의 정리
(`docs/m17-workplan.md` §4.5, 라운드 7 리뷰 N4 · N6 와 MED 둘).

뿌리는 둘이다.
(1) 다시 띄워야 한다는 쪽지를 작업 단계 안에서야 적어서, 그 앞 단계(되돌리기)가 기계를 바꾸고
    실패하면 다음 실행이 이유를 잃었다.
(2) 풀지 못한 망 의도는 「지금 Private 이다」만으로는 rcm 이 바꾼 것인지 알 수 없는데, 되돌리기가
    그것을 바꾼 것으로 올려 사용자가 바꾼 망까지 되돌렸다.
바깥 세계는 `FakeWorld` 의 가짜다.
"""

from __future__ import annotations

import pytest

from m17_pr7_support import Clock, make_pd, make_sec
from remote_ci_monitor import elevated, installed
from test_m17_pr7_elevated import (
    ME,
    SERVER,
    SSID,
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
)
from test_m17_pr7_round4 import World4, profiles_of, text_of
from test_m17_pr7_round5 import World5, intent_entry, matching_task, old_port_record
from test_m17_pr7_setup import Win, home  # noqa: F401 — `home` is a fixture

STEP_NETWORK = "the network category"


@pytest.fixture
def sec(monkeypatch):
    return make_sec(monkeypatch)


@pytest.fixture
def pd(tmp_path, sec):
    return make_pd(tmp_path)


def pending_of(pd) -> object:
    return record(pd).get("restart_pending") if pd.file.exists() else None


# ── N4: 다시 띄워야 한다는 쪽지는 첫 변경 앞에 적는다 ─────────────────────────────────


def test_r7a_a_failure_before_the_task_step_does_not_lose_the_requested_restart(pd, sec):
    recorded_state(pd, sec, ports=(8881,), mdns=True, profiles=[])
    world = World5()
    matching_task(world, "Running")  # 옛 서버는 지금 돈다
    world.rules = {
        "rcm-tcp-8881": expected_rule("rcm-tcp-8881"),
        "rcm-mdns": expected_rule("rcm-mdns"),
    }
    world.fail["task_xml"] = OSError(0, "the scheduler did not answer", None, 5)
    first = go(pd, world, request(revert=True, tasks=(spec(),), port=8881, restart=True))
    assert first.code == 1 and not world.rules, "the revert removed both rules"
    assert not world.ops("task_end") and not world.ops("task_run")
    assert pending_of(pd) == [SERVER], "the restart the first run asked for was not kept"
    # 설치 쪽은 이번에 설정이 이미 같다고 보고 `restart=False` 로 다시 묻는다
    world.fail.clear()
    again = go(pd, world, request(run_id="b" * 32, tasks=(spec(),), port=8881))
    assert again.code == 0, text_of(again)
    assert len(world.ops("task_end")) == 1 and world.ops("task_run"), "the old server still runs"
    assert pending_of(pd) is None


def test_r7a_a_restart_the_step_decides_for_itself_is_noted_too(pd, sec):
    old_port_record(pd, sec, 8881)  # 옛 포트로 도는 서버 — 요청은 다시 띄우라고 하지 않았다
    world = World5()
    matching_task(world, "Running")
    world.end_lag = 99  # `/End` 는 받아들여지지만 작업은 계속 Running 으로 읽힌다
    out = go(pd, world, request(tasks=(spec(),), port=8882))
    assert out.code == 1 and "restart required" in text_of(out), text_of(out)
    assert pending_of(pd) == [SERVER]


def test_r7a_a_run_that_changed_nothing_leaves_no_restart_mark_behind(pd, sec):
    world = World5()
    matching_task(world, "Running", command=r"C:\Evil\pythonw.exe")  # 남의 작업 — 건드리지 않는다
    out = go(pd, world, request(tasks=(spec(),), port=8787, restart=True))
    assert out.code == 1 and not out.changed, out.changed
    assert pending_of(pd) is None, "the parent rolls the config back; the mark must not outlive it"


def test_r7a_a_new_task_that_runs_leaves_no_restart_mark(pd, sec):
    world = World5()
    out = go(pd, world, request(tasks=(spec(),), port=8787, restart=True))
    assert out.code == 0 and out.tasks == {SERVER: "running"}, text_of(out)
    assert pending_of(pd) is None


def test_r7a_a_mark_that_cannot_be_taken_back_is_a_change(pd, sec):
    class Stubborn(installed.Store):
        def update(self, change_it):
            doc = self.snapshot()
            if "restart_pending" in doc and "worker_sid" in doc:  # 쪽지를 거두는 고침만 막는다
                raise OSError(28, "no space left on device")
            return super().update(change_it)

    world = World5()
    matching_task(world, "Running", command=r"C:\Evil\pythonw.exe")
    clock = Clock()
    store = Stubborn(pd.env, stamp=lambda: "20261216T010203", clock=clock, sleep=clock.sleep)
    out = elevated.run(request(tasks=(spec(),), restart=True), world, store)
    assert out.code == 1 and any("restart" in c for c in out.changed), out.changed
    assert pending_of(pd) == [SERVER]


# ── N6: 거두지 못한 의도는 바뀌었는지 모르는 일이다 ───────────────────────────────────────


class DeniesAfterTheCall(installed.Store):
    """망 범주를 바꾸는 호출이 지나간 뒤의 기록 고침은 모두 거절한다."""

    armed = False

    def update(self, change_it):
        if self.armed:
            raise OSError(5, "access is denied")
        return super().update(change_it)


class ArmingWorld(World4):
    store: DeniesAfterTheCall | None = None

    def set_category(self, index, category):
        super().set_category(index, category)
        assert self.store is not None
        self.store.armed = True


def withdrawal_that_fails(pd):
    world = ArmingWorld()
    world.profile_list = [profile(name=SSID)]
    world.set_noop = True  # 호출은 갔지만 아무 일도 하지 못했다 — 다시 읽으면 아직 Public
    clock = Clock()
    world.store = DeniesAfterTheCall(
        pd.env, stamp=lambda: "20261216T010203", clock=clock, sleep=clock.sleep
    )
    out = elevated.run(request(network=(change(),)), world, world.store)
    return world, out


def test_r7b_a_withdrawal_of_an_intent_that_fails_is_not_nothing_changed(pd, sec):
    world, out = withdrawal_that_fails(pd)
    assert out.code == 1
    assert out.unknown_steps == [STEP_NETWORK], (out.unknown_steps, text_of(out))
    assert "result unknown" in text_of(out)
    assert [e["state"] for e in profiles_of(pd)] == ["intent"]


def test_r7b_the_whole_sequence_never_turns_a_private_network_public(pd, sec):
    world, first = withdrawal_that_fails(pd)
    assert first.code == 1
    world.profile_list[0]["category"] = "Private"  # 사용자가 따로 Private 으로 바꿨다
    before = len(world.ops("set_category"))
    for n in (1, 2):
        out = go(pd, world, revert_request(run_id=f"{n}" * 32))
        assert out.code == 1, (n, text_of(out))
        assert world.profile_list[0]["category"] == "Private", f"revert {n} changed the network"
        assert [e["state"] for e in profiles_of(pd)] == ["intent"], n
    assert len(world.ops("set_category")) == before


def test_r7b_an_unresolved_intent_read_as_private_is_reported_and_kept(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[intent_entry()])
    world = World5()
    world.profile_list = [profile(name=SSID, category="Private")]
    for n in (1, 2):
        out = go(pd, world, revert_request(run_id=f"{n}" * 32))
        assert out.code == 1 and not world.ops("set_category"), (n, text_of(out))
        assert [e["state"] for e in profiles_of(pd)] == ["intent"], n
        assert "the revert" not in out.finished
        assert "left as it is" in text_of(out) and "Public" in text_of(out), text_of(out)
        assert not out.changed and not out.unknown_steps


def test_r7b_after_the_user_sets_it_back_the_intent_is_dropped(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[intent_entry()])
    world = World5()
    world.profile_list = [profile(name=SSID, category="Private")]
    assert go(pd, world, revert_request()).code == 1
    world.profile_list[0]["category"] = "Public"
    out = go(pd, world, revert_request(run_id="b" * 32))
    assert out.code == 0 and "network" not in record(pd), text_of(out)


class DeniesRuleWithdrawal(installed.Store):
    armed = False

    def update(self, change_it):
        if self.armed:
            raise OSError(5, "access is denied")
        return super().update(change_it)


class RuleWorld(World5):
    store: DeniesRuleWithdrawal | None = None

    def firewall_new(self, *args, **kwargs):
        assert self.store is not None
        self.store.armed = True  # 만들기가 실패했다고 답한 뒤의 기록 고침은 거절한다
        return super().firewall_new(*args, **kwargs)


def rule_withdrawal_that_fails(pd, world) -> elevated.Outcome:
    clock = Clock()
    world.store = DeniesRuleWithdrawal(
        pd.env, stamp=lambda: "20261216T010203", clock=clock, sleep=clock.sleep
    )
    return elevated.run(request(port=8787), world, world.store)


def test_r7b_a_withdrawal_of_a_rule_intent_that_fails_is_not_nothing_changed(pd, sec):
    world = RuleWorld()
    world.fail["firewall_new"] = OSError(0, "access denied", None, 5)
    out = rule_withdrawal_that_fails(pd, world)
    assert out.code == 1 and out.unknown_steps == ["the firewall rules"], text_of(out)


def test_r7b_a_withdrawal_after_a_different_rule_of_that_name_is_not_nothing_changed(pd, sec):
    world = RuleWorld()
    world.rules["rcm-tcp-8787"] = expected_rule("rcm-tcp-8787", action="Block")  # 남의 규칙
    out = rule_withdrawal_that_fails(pd, world)
    assert out.code == 1 and out.unknown_steps == ["the firewall rules"], text_of(out)
    assert world.rules["rcm-tcp-8787"]["action"] == "Block", "the other rule was left alone"


# ── MED: 종료 4 의 줄은 「아무것도 안 바뀌었다」고 하지 않는다 ───────────────────────────────


def test_r7c_the_exit_4_line_leaves_the_last_word_on_the_files_to_the_parent(pd, sec):
    seed(pd, sec, {"worker_sid": ME})
    out = elevated.launch(
        request(tasks=(spec(),), port=8787),
        run_elevated=Launcher(code=4),
        python="py",
        environ=pd.env,
    )
    text = text_of(out)
    assert "nothing was changed" not in text, text
    assert "the administrator step changed nothing" in text, text
    assert "holds" in text and "could not be opened" in text


def test_r7c_a_failed_restore_after_exit_4_does_not_say_nothing_was_changed(
    home,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    from pathlib import Path

    def outcome(req):
        return elevated.launch(
            req,
            run_elevated=Launcher(code=4),
            python="py",
            environ={"ProgramData": str(tmp_path)},
        )

    win = Win(tmp_path, outcome=outcome)
    real = Path.unlink

    def stubborn(self, missing_ok=False):
        if self.name == "server.toml":
            raise PermissionError(13, "in use", None, 32)
        return real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", stubborn)
    assert win.setup() == 1
    assert "nothing was changed" not in win.text and "could not restore" in win.text, win.text


def test_r7c_a_complete_restore_after_exit_4_says_it_once(home, tmp_path):  # noqa: F811
    def outcome(req):
        return elevated.launch(
            req,
            run_elevated=Launcher(code=4),
            python="py",
            environ={"ProgramData": str(tmp_path)},
        )

    win = Win(tmp_path, outcome=outcome)
    assert win.setup() == 1
    assert win.text.count("nothing was changed") == 1 and not win.config.exists(), win.text


# ── MED: 받아들인 /End 만으로는 「멈췄다」고 적지 않는다 ───────────────────────────────────


def test_r7d_an_accepted_stop_is_not_recorded_as_stopped_until_it_is_seen(pd, sec):
    world = World5()
    matching_task(world, "Running")
    world.unreadable_from = 2  # `/End` 뒤로는 상태를 읽지 못한다
    out = go(pd, world, request(tasks=(spec(),), restart=True))
    assert out.code == 1 and world.ops("task_end")
    assert out.changed, "the attempt to stop it is a change"
    assert not any("stopped the task" in c for c in out.changed), out.changed


def test_r7d_a_stop_that_is_seen_is_recorded_as_stopped(pd, sec):
    world = World5()
    matching_task(world, "Running")
    out = go(pd, world, request(tasks=(spec(),), restart=True))
    assert out.code == 0, text_of(out)
    assert any("stopped the task" in c for c in out.changed), out.changed
