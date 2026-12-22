"""M17 PR7 라운드 5 — 바뀐 것의 장부 · 작업 멈춤 확인 · 망 의도 · 기록의 꼴 · 잠금
(`docs/m17-workplan.md` §4.5, 리뷰 HIGH-1 ~ HIGH-12 · MED).

뿌리는 하나다: 「되돌려도 되나」를 사람이 읽는 `done` 글에서 끌어냈다. 작업 시작 · 멈춤 · 재시작,
규칙을 받아들임, 지운 뒤 읽기 실패는 거기에 닿지 않아 파일 · 워커 계정이 바뀐 세계와 따로 놀았다.
이제 모든 바꾸는 일이 `Outcome.changed` 장부에 한 줄을 남기고, 되돌리기는 그 장부가 비었고
모르는 단계도 없을 때만 한다. 바깥 세계는 `test_m17_pr7_elevated.FakeWorld` 의 가짜다.
"""

from __future__ import annotations

import json
import sys

import pytest

from m17_pr7_support import make_pd, make_sec
from remote_ci_monitor import elevated, installed, winapi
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
from test_m17_pr7_round4 import World4, good_summary, profiles_of, rules_of, text_of
from test_m17_pr7_setup import Win, home  # noqa: F401 — `home` is a fixture

STEP_TASK = f"the task {SERVER}"
STEP_FIREWALL = "the firewall rules"
STEP_NETWORK = "the network category"


@pytest.fixture
def sec(monkeypatch):
    return make_sec(monkeypatch)


@pytest.fixture
def pd(tmp_path, sec):
    return make_pd(tmp_path)


class World5(World4):
    """`World4` 에 라운드 5 가 가르는 실패의 모양을 더한다."""

    def __init__(self, *a, **k) -> None:
        super().__init__(*a, **k)
        self.rule_read_error_after_remove: OSError | None = None
        self.run_raises: BaseException | None = None
        self.end_raises: BaseException | None = None
        self.unreadable_from: int | None = None  # 이 번째 읽기부터 늘 읽지 못한다
        self.unreadable_states: set[int] = set()
        self.state_reads = 0
        self.end_lag = 0
        self.run_fails_but_running = False
        self._lag_left = 0
        self._removed = False

    def firewall_remove(self, name=None, *, display=None):
        super().firewall_remove(name, display=display)
        self._removed = True

    def firewall_rule(self, name):
        if self._removed and self.rule_read_error_after_remove is not None:
            self.calls.append(("firewall_rule", name))
            raise self.rule_read_error_after_remove
        return super().firewall_rule(name)

    def task_run(self, label):
        if self.run_fails_but_running:
            self.calls.append(("task_run", label))
            self.states[label] = "Running"
            return False
        if self.run_raises is not None:
            self.calls.append(("task_run", label))
            raise self.run_raises
        return super().task_run(label)

    def task_end(self, label):
        if self.end_raises is not None:
            self.calls.append(("task_end", label))
            raise self.end_raises
        ok = super().task_end(label)
        if ok and self.end_lag:
            self._lag_left = self.end_lag
        return ok

    def task_state(self, label):
        self.state_reads += 1
        if self._lag_left > 0:  # `/End` 가 받아들여졌지만 작업은 잠깐 더 돈다
            self._lag_left -= 1
            self.calls.append(("task_state", label))
            return "Running"
        if self.state_reads in self.unreadable_states or (
            self.unreadable_from is not None and self.state_reads >= self.unreadable_from
        ):
            self.calls.append(("task_state", label))
            raise OSError(0, "the scheduler did not answer", None, 5)
        return super().task_state(label)


def matching_task(world: FakeWorld, state: str = "Ready", **kw) -> None:
    world.tasks[SERVER] = the_task_xml(**kw)
    world.states[SERVER] = state


# ── 장부(HIGH-1 · HIGH-10 · M5): 모든 바꾸는 일이 한 줄을 남긴다 ─────────────────────


def test_r5a_a_task_that_was_started_is_a_change_even_when_the_next_step_fails(pd, sec):
    world = World5()
    matching_task(world, "Ready")
    seed(
        pd,
        sec,
        {"worker_sid": ME, "firewall": {"rules": [{"name": "rcm-tcp-8787", "state": "created"}]}},
    )
    world.rules["rcm-tcp-8787"] = expected_rule("rcm-tcp-8787", action="Block")
    out = go(pd, world, request(tasks=(spec(),), port=8787))
    assert out.code == 1 and out.tasks == {SERVER: "running"} and not out.done
    assert out.changed, "a started task is a change"
    assert any("started" in c for c in out.changed)


def test_r5a_the_parent_keeps_its_files_when_a_task_was_started_and_a_later_step_failed(
    home,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    from remote_ci_monitor import setup
    from remote_ci_monitor.core import setup as core
    from test_m17_pr7_setup import LABEL, PORT, PYTHONW, SID

    state = make_sec(monkeypatch)
    root = tmp_path / "pdroot"
    root.mkdir()
    pd = make_pd(root)
    probe = Win(tmp_path)
    world = World5()
    world.tasks[LABEL] = core.task_xml(
        command=PYTHONW,
        arguments=core.keeper_arguments(probe.config, "serve"),
        user=SID,
        label=LABEL,
        role="server",
    )
    world.states[LABEL] = "Ready"
    # 대기 워커 작업(PR8 이 이 요청에 더한다)이 이미 있어야 그 등록이 `done` 에 한 줄을 남기지
    # 않는다. 그 줄이 있으면 장부가 `changed` 만이라는 이 시험의 전제가 사라져, 「장부에 바뀐 것이
    # 있어도 되돌린다」는 변이가 초록으로 살아남는다
    standby = setup._prepared_spec(
        "worker", probe.config.with_name("worker.toml"), user=SID, pythonw=PYTHONW
    )
    world.tasks[standby.label] = core.task_xml(
        command=PYTHONW,
        arguments=list(standby.arguments),
        user=SID,
        label=standby.label,
        role="worker",
    )
    world.states[standby.label] = "Ready"
    seed(
        pd,
        state,
        {
            "worker_sid": ME,
            "firewall": {"rules": [{"name": f"rcm-tcp-{PORT}", "state": "created"}]},
        },
    )
    world.rules[f"rcm-tcp-{PORT}"] = expected_rule(f"rcm-tcp-{PORT}", action="Block")
    launcher = Launcher(world=world, pd=pd)

    def outcome(req):
        return elevated.launch(req, run_elevated=launcher, python="py", environ=pd.env)

    win = Win(tmp_path, outcome=outcome)
    assert win.setup() == 1
    assert win.config.exists() and win.service.exists(), win.text
    assert "nothing was changed" not in win.text, win.text


def test_r5a_an_adopted_rule_is_a_change_and_the_claim_stays(pd, sec):
    world = World5()
    world.rules["rcm-tcp-8787"] = expected_rule("rcm-tcp-8787")
    world.rules["rcm-mdns"] = expected_rule("rcm-mdns", action="Block")  # 남의 규칙
    out = go(pd, world, request(port=8787))
    assert out.code == 1
    assert {"name": "rcm-tcp-8787", "state": "adopted"} in rules_of(pd)
    assert out.changed
    assert record(pd)["worker_sid"] == ME  # 받아들인 규칙은 기록에 남았다 — 계정도 남는다


def test_r5a_a_claim_with_nothing_else_changed_is_still_undone(pd, sec):
    world = World5()
    world.fail["task_create"] = OSError(0, "access denied", None, 5)
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and not out.changed
    assert "worker_sid" not in (record(pd) if pd.file.exists() else {})


# ── 장부(HIGH-3): 지운 뒤의 읽기 실패는 모름이다 ──────────────────────────────────


def test_r5a_a_removal_followed_by_an_unreadable_rule_is_unknown_not_a_plain_failure(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=True, profiles=[])
    world = World5()
    world.rules["rcm-mdns"] = expected_rule("rcm-mdns")
    world.rule_read_error_after_remove = OSError(0, "the firewall did not answer", None, 5)
    out = go(pd, world, revert_request())
    assert "rcm-mdns" not in world.rules  # 지워졌다
    assert out.code == 1 and out.unknown_steps == ["the revert"] and out.unknown
    assert "result unknown" in text_of(out)


def test_r5a_the_same_during_a_coordinator_setup_that_reverts_first(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=True, profiles=[])
    world = World5()
    world.rules["rcm-mdns"] = expected_rule("rcm-mdns")
    world.rule_read_error_after_remove = OSError(0, "the firewall did not answer", None, 5)
    out = go(pd, world, request(revert=True, tasks=(spec(),), port=8787))
    assert out.unknown_steps == ["the revert"] and out.unknown
    assert not world.ops("task_create")  # 멈췄다 — 작업은 아직


# ── 장부(HIGH-6): 시작이 시간 안에 답하지 않으면 모름 · 확인된 시작 실패는 실패 ───────────


def test_r5a_a_start_that_timed_out_is_unknown_not_a_success(pd, sec):
    world = World5()
    world.run_raises = winapi.MayHaveHappened(0, "schtasks did not answer within 60 seconds")
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and out.unknown_steps == [STEP_TASK] and out.unknown
    assert out.changed  # 등록은 됐다


def test_r5a_a_confirmed_start_failure_of_a_new_task_is_a_failure_that_keeps_the_registration(
    pd, sec
):
    world = World5()
    world.run_fails = True
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and not out.unknown_steps
    assert out.tasks == {SERVER: "registered"} and out.changed
    assert "starts at the next boot" in text_of(out)


def test_r5a_a_confirmed_start_failure_of_an_existing_task_is_a_failure_too(pd, sec):
    world = World5()
    matching_task(world, "Ready")
    world.run_fails = True
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and out.tasks == {SERVER: "registered"} and not out.changed


def test_r5a_the_real_world_does_not_turn_a_timed_out_start_or_stop_into_false(
    pd, sec, monkeypatch
):
    world = elevated.RealWorld(store_for(pd))

    def timed_out(*arguments):
        raise winapi.MayHaveHappened("schtasks did not answer within 60 seconds")

    monkeypatch.setattr(world, "_schtasks", timed_out)
    with pytest.raises(winapi.MayHaveHappened):
        world.task_run(SERVER)
    with pytest.raises(winapi.MayHaveHappened):
        world.task_end(SERVER)

    def refused(*arguments):
        raise OSError(0, "schtasks could not be run", None, 5)

    monkeypatch.setattr(world, "_schtasks", refused)
    assert world.task_run(SERVER) is False and world.task_end(SERVER) is False


# ── 장부(MED): 모름은 한 곳에서 뽑는다 ────────────────────────────────────────────


def test_r5a_unknown_follows_the_unknown_steps_on_the_direct_path_too(pd, sec):
    world = World5()
    world.read_error_after_create = OSError(0, "the scheduler did not answer", None, 5)
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.unknown_steps == [STEP_TASK] and out.unknown is True


def test_r5a_the_launched_outcome_carries_the_ledger_and_the_unknown(pd, sec):
    world = World5()
    out = elevated.launch(
        request(tasks=(spec(),), port=8787),
        run_elevated=Launcher(world=world, pd=pd),
        python="py",
        environ=pd.env,
    )
    assert out.code == 0 and out.changed and out.unknown is False


def test_r5a_a_summary_that_lists_work_but_no_change_is_not_believed(pd, sec):
    seed(pd, sec, {"worker_sid": ME})
    req = request()
    store_for(pd).write_result(good_summary(req.run_id, done=["made a rule"], changed=[]))
    out = elevated.launch(req, run_elevated=Launcher(code=0), python="py", environ=pd.env)
    assert out.code == 1 and out.unknown and "result unknown" in text_of(out)


def test_r5a_the_ledger_is_in_the_summary(pd, sec):
    world = World5()
    go(pd, world, request(tasks=(spec(),)))
    summary = installed.read(pd.env, installed.RESULT_NAME, check=False)
    assert summary["changed"] and all(isinstance(c, str) for c in summary["changed"])
    assert json.dumps(summary)


# ── 장부(MED UAC): 「아무것도 안 바뀌었다」는 되돌린 뒤에 설치 쪽이 한 번만 말한다 ────────


def test_r5a_a_refused_prompt_does_not_say_nothing_was_changed_by_itself(pd, sec):
    no = OSError(0, "canceled")
    no.winerror = winapi.ERROR_CANCELLED  # type: ignore[attr-defined]
    out = elevated.launch(
        request(tasks=(spec(),)), run_elevated=Launcher(error=no), python="py", environ=pd.env
    )
    assert out.refused and "refused" in text_of(out)
    assert "nothing was changed" not in text_of(out)


def test_r5a_the_parent_says_it_once_after_a_complete_rollback(home, tmp_path):  # noqa: F811
    no = OSError(0, "canceled")
    no.winerror = winapi.ERROR_CANCELLED  # type: ignore[attr-defined]

    def outcome(req):
        return elevated.launch(
            req,
            run_elevated=Launcher(error=no),
            python="py",
            environ={"ProgramData": str(tmp_path)},
        )

    win = Win(tmp_path, outcome=outcome)
    assert win.setup() == 1
    assert win.text.count("nothing was changed") == 1 and not win.config.exists()


def test_r5a_a_refusal_with_a_failed_rollback_does_not_contradict_itself(
    home,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    no = OSError(0, "canceled")
    no.winerror = winapi.ERROR_CANCELLED  # type: ignore[attr-defined]

    def outcome(req):
        return elevated.launch(
            req,
            run_elevated=Launcher(error=no),
            python="py",
            environ={"ProgramData": str(tmp_path)},
        )

    win = Win(tmp_path, outcome=outcome)
    from pathlib import Path

    real = Path.unlink

    def stubborn(self, missing_ok=False):
        if self.name == "server.toml":
            raise PermissionError(13, "in use", None, 32)
        return real(self, missing_ok=missing_ok)

    monkeypatch.setattr(Path, "unlink", stubborn)
    assert win.setup() == 1
    assert "nothing was changed" not in win.text and "could not restore" in win.text, win.text


def test_r5a_the_parent_rolls_back_only_when_the_ledger_is_empty(home, tmp_path):  # noqa: F811
    def failed_but_changed(req):
        return elevated.Outcome(1, ["it broke"], failed=["it broke"], changed=["started a task"])

    win = Win(tmp_path, outcome=failed_but_changed)
    assert win.setup() == 1
    assert win.config.exists() and "nothing was changed" not in win.text
    assert "were kept" in win.text, win.text


def test_r5a_a_failure_with_an_empty_ledger_is_rolled_back(home, tmp_path):  # noqa: F811
    def failed_and_unchanged(req):
        return elevated.Outcome(1, ["it broke"], failed=["it broke"])

    win = Win(tmp_path, outcome=failed_and_unchanged)
    assert win.setup() == 1 and not win.config.exists()


# ── 재시작(HIGH-5 · M3 · M4): 멈췄음을 읽어야 다시 띄웠다고 센다 ──────────────────────


def old_port_record(pd, sec, port=8787):
    seed(
        pd,
        sec,
        {
            "worker_sid": ME,
            "firewall": {
                "rules": [
                    {"name": f"rcm-tcp-{port}", "state": "created"},
                    {"name": "rcm-mdns", "state": "created"},
                ]
            },
        },
    )


def old_port_world(port=8787) -> World5:
    world = World5()
    matching_task(world, "Running")
    world.rules[f"rcm-tcp-{port}"] = expected_rule(f"rcm-tcp-{port}")
    world.rules["rcm-mdns"] = expected_rule("rcm-mdns")
    return world


def test_r5b_an_unreadable_state_before_the_restart_keeps_both_rules_and_never_runs(pd, sec):
    old_port_record(pd, sec)
    world = old_port_world()
    world.unreadable_states = {1}
    out = go(pd, world, request(tasks=(spec(),), port=9000))
    assert out.code == 1 and "restart required" in text_of(out)
    assert not world.ops("task_run") and not world.ops("task_end")
    assert {"rcm-tcp-8787", "rcm-tcp-9000"} <= set(world.rules)


def test_r5b_an_unreadable_state_after_the_stop_is_not_a_confirmed_restart(pd, sec):
    old_port_record(pd, sec)
    world = old_port_world()
    world.unreadable_from = 2  # 처음 읽기는 Running, 멈춘 뒤로는 읽지 못한다
    out = go(pd, world, request(tasks=(spec(),), port=9000))
    assert out.code == 1 and "restart required" in text_of(out)
    assert world.ops("task_end") and not world.ops("task_run")
    assert {"rcm-tcp-8787", "rcm-tcp-9000"} <= set(world.rules)


def test_r5b_a_failed_run_after_an_unobserved_stop_never_counts_as_a_restart(pd, sec):
    old_port_record(pd, sec)
    world = old_port_world()
    world.unreadable_states = {2}  # 멈춘 바로 뒤의 읽기 하나만 틀어진다
    world.run_fails_but_running = True  # `/Run` 은 실패로 답했는데 뒤에 읽으니 Running 이다
    out = go(pd, world, request(tasks=(spec(),), port=9000))
    assert out.code == 1 and "rcm-tcp-8787" in world.rules
    assert {r["name"] for r in rules_of(pd)} >= {"rcm-tcp-8787", "rcm-tcp-9000"}


def test_r5b_a_stop_that_takes_a_moment_is_waited_for(pd, sec):
    old_port_record(pd, sec)
    world = old_port_world()
    world.end_lag = 2  # `/End` 뒤 두 번은 아직 Running 으로 읽힌다
    out = go(pd, world, request(tasks=(spec(),), port=9000))
    assert out.code == 0, text_of(out)
    assert set(world.rules) == {"rcm-tcp-9000", "rcm-mdns"} and out.tasks == {SERVER: "running"}


def test_r5b_a_stop_that_never_shows_is_not_a_restart(pd, sec):
    old_port_record(pd, sec)
    world = old_port_world()
    world.end_lag = 99
    out = go(pd, world, request(tasks=(spec(),), port=9000))
    assert out.code == 1 and not world.ops("task_run") and "rcm-tcp-8787" in world.rules


def test_r5b_a_confirmed_restart_is_a_stop_seen_and_then_a_running_seen(pd, sec):
    old_port_record(pd, sec)
    world = old_port_world()
    out = go(pd, world, request(tasks=(spec(),), port=9000))
    kinds = [c[0] for c in world.calls if c[0] in ("task_end", "task_run")]
    assert kinds == ["task_end", "task_run"] and out.code == 0
    assert any("stopped" in c for c in out.changed) and any("started" in c for c in out.changed)


# ── 되돌리기 표시가 있는 채로 코디네이터를 다시 설정할 때(HIGH-4) ────────────────────────


def test_r5b_the_first_revert_does_not_delete_the_old_tcp_rule_of_a_server_that_still_runs(pd, sec):
    old_port_record(pd, sec, 8881)
    world = old_port_world(8881)
    world.end_fails = True  # 돌고 있는 서버를 멈추지 못한다
    out = go(pd, world, request(revert=True, tasks=(spec(),), port=8882))
    assert out.code == 1 and "restart required" in text_of(out)
    assert "rcm-tcp-8881" in world.rules, "the old server still listens on 8881"
    assert "rcm-tcp-8882" in world.rules
    assert "rcm-tcp-8881" in {r["name"] for r in rules_of(pd)}


def test_r5b_after_a_confirmed_restart_the_old_rule_goes_and_the_revert_is_done(pd, sec):
    old_port_record(pd, sec, 8881)
    world = old_port_world(8881)
    out = go(pd, world, request(revert=True, tasks=(spec(),), port=8882))
    assert out.code == 0, text_of(out)
    assert set(world.rules) == {"rcm-tcp-8882", "rcm-mdns"} and "the revert" in out.finished
    assert {r["name"] for r in rules_of(pd)} == {"rcm-tcp-8882", "rcm-mdns"}


def test_r5b_a_revert_without_a_new_port_still_removes_every_recorded_rule(pd, sec):
    old_port_record(pd, sec, 8881)
    world = old_port_world(8881)
    out = go(pd, world, revert_request())
    assert out.code == 0 and not world.rules


# ── 새 규칙을 만들어 확인한 뒤에 옛 규칙을 지운다(MED) ────────────────────────────────


def test_r5b_the_new_rule_is_made_before_the_old_one_is_removed(pd, sec):
    old_port_record(pd, sec)
    world = old_port_world()
    go(pd, world, request(tasks=(spec(),), port=9000))
    order = [
        c[0] + ":" + str(c[1]) for c in world.calls if c[0] in ("firewall_new", "firewall_remove")
    ]
    assert order.index("firewall_new:rcm-tcp-9000") < order.index("firewall_remove:rcm-tcp-8787")


def test_r5b_when_the_new_rule_cannot_be_made_the_old_one_stays(pd, sec):
    old_port_record(pd, sec)
    world = old_port_world()
    world.new_result = (False, "access denied")
    out = go(pd, world, request(tasks=(spec(),), port=9000))
    assert out.code == 1 and "rcm-tcp-8787" in world.rules
    assert "rcm-tcp-8787" in {r["name"] for r in rules_of(pd)}


# ── 옛 설정과 새 설정이 다르면 방화벽 기록이 없어도 다시 띄운다(MED) ───────────────────────


def test_r5b_the_installer_says_restart_and_the_running_task_is_restarted_without_a_record(pd, sec):
    world = World5()
    matching_task(world, "Running")
    out = go(pd, world, request(tasks=(spec(),), port=9000, restart=True))
    kinds = [c[0] for c in world.calls if c[0] in ("task_end", "task_run")]
    assert kinds == ["task_end", "task_run"] and out.code == 0 and out.tasks == {SERVER: "running"}


def test_r5b_without_that_word_and_without_a_record_a_running_task_is_left_alone(pd, sec):
    world = World5()
    matching_task(world, "Running")
    go(pd, world, request(tasks=(spec(),), port=9000))
    assert not world.ops("task_end") and not world.ops("task_run")


def test_r5b_the_restart_word_travels_and_must_be_true_or_false():
    req = request(tasks=(spec(),), port=9000, restart=True)
    assert elevated.decode(elevated.encode(req)) == req
    assert elevated.problem(request(restart="yes")) is not None
    assert elevated.problem(request(restart=True)) is None


def test_r5b_a_revert_asks_for_no_restart(pd, sec):
    assert elevated.problem(revert_request(restart=True)) is not None


# ── 망 의도(HIGH-2 · R5-3 · N1): 되돌리기도 읽어서 매듭짓고, 풀지 못한 의도는 지우지 않는다 ───────


def intent_entry(**kw) -> dict:
    entry = {"guid": GUID, "name": SSID, "before": "Public", "after": "Private", "state": "intent"}
    entry.update(kw)
    return entry


def test_r5c_a_revert_that_reads_private_for_an_intent_keeps_it_as_an_intent_and_fails(pd, sec):
    # R7 N6: 풀지 못한 의도는 「지금 Private」만으로 바꾼 것이 되지 않는다 — 두 번째도 같다
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[intent_entry()])
    world = World5()
    world.profile_list = [profile(name=SSID, category="Private")]
    out = go(pd, world, revert_request())
    assert out.code == 1 and not world.ops("set_category")
    assert [e["state"] for e in profiles_of(pd)] == ["intent"]
    assert "revert-network" in text_of(out) and "the revert" not in out.finished
    again = go(pd, world, revert_request(run_id="b" * 32))
    assert again.code == 1 and not world.ops("set_category"), text_of(again)
    assert world.profile_list[0]["category"] == "Private" and profiles_of(pd)


def test_r5c_a_revert_that_reads_public_for_an_intent_drops_it(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[intent_entry()])
    world = World5()
    world.profile_list = [profile(name=SSID, category="Public")]
    out = go(pd, world, revert_request())
    assert out.code == 0 and not world.ops("set_category") and "network" not in record(pd)
    assert sum("never finished" in line for line in out.lines) == 1


def test_r5c_an_intent_for_a_network_that_is_not_connected_is_kept_and_fails(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[intent_entry()])
    world = World5()
    out = go(pd, world, revert_request())
    assert out.code == 1 and [e["state"] for e in profiles_of(pd)] == ["intent"]
    assert "not connected" in text_of(out)


def test_r5c_an_intent_whose_profiles_cannot_be_read_is_kept_and_fails(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[intent_entry()])
    world = World5()
    world.fail["profiles"] = OSError(0, "the network service did not answer", None, 5)
    out = go(pd, world, revert_request())
    assert out.code == 1 and [e["state"] for e in profiles_of(pd)] == ["intent"]


def test_r5c_an_intent_for_a_network_that_became_another_category_is_dropped(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[intent_entry()])
    world = World5()
    world.profile_list = [profile(name=SSID, category="DomainAuthenticated")]
    out = go(pd, world, revert_request())
    assert out.code == 0 and "network" not in record(pd) and not world.ops("set_category")


def test_r5c_the_failed_verification_then_the_revert_never_forgets_the_network(pd, sec):
    world = World5()
    world.profile_list = [profile(name=SSID)]
    world.profiles_error_after_set = OSError(0, "no answer", None, 5)
    first = go(pd, world, request(network=(change(),)))
    assert first.unknown_steps == [STEP_NETWORK] and world.profile_list[0]["category"] == "Private"
    world.profiles_error_after_set = None
    out = go(pd, world, revert_request(run_id="b" * 32))
    assert out.code == 1, "the revert said all was well while the network is still Private"
    assert profiles_of(pd), "the recovery record was dropped"


def test_r5c_an_ordinary_setup_keeps_an_intent_it_reads_as_private_without_a_request(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[intent_entry()])
    world = World5()
    world.profile_list = [profile(name=SSID, category="Private")]
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 0, text_of(out)
    # R8-1: 풀지 못한 의도는 Private 으로 읽어도 바꿈으로 오르지 않는다 — 두고 말한다
    assert [e["state"] for e in profiles_of(pd)] == ["intent"]
    assert "was kept" in text_of(out), text_of(out)
    assert not any("network" in c for c in out.changed), out.changed


def test_r5c_an_ordinary_setup_drops_an_intent_that_never_took_effect(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[intent_entry()])
    world = World5()
    world.profile_list = [profile(name=SSID, category="Public")]
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 0 and "network" not in record(pd)


def test_r5c_an_ordinary_setup_keeps_an_intent_whose_network_is_not_connected(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False, profiles=[intent_entry()])
    world = World5()
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 0 and [e["state"] for e in profiles_of(pd)] == ["intent"]


def test_r5c_the_next_setup_through_the_real_planner_keeps_the_intent_it_reads_as_private(
    home,  # noqa: F811
    tmp_path,
    monkeypatch,
):
    from test_m17_pr7_setup import CAFE
    from test_m17_pr7_setup import profile as win_profile

    state = make_sec(monkeypatch)
    root = tmp_path / "pdroot"
    root.mkdir()
    pd = make_pd(root)
    seed(pd, state, {"worker_sid": ME, "network": {"profiles": [intent_entry(name=CAFE)]}})
    world = World5()
    world.profile_list = [profile(name=CAFE, category="Private")]
    launcher = Launcher(world=world, pd=pd)

    def outcome(req):
        return elevated.launch(req, run_elevated=launcher, python="py", environ=pd.env)

    win = Win(tmp_path, outcome=outcome, profiles=[win_profile("Private", name=CAFE)])
    assert win.setup() == 0, win.text
    assert win.requests[0].network == ()  # 이미 Private 인 망은 바꾸자고 하지 않는다
    assert [e["state"] for e in profiles_of(pd)] == ["intent"]  # R8-1: 승격하지 않는다


# ── 되돌린 결과를 망마다 읽은 대로 말한다(MED DomainAuthenticated) ─────────────────────────


@pytest.mark.parametrize(("category", "says"), [("Private", True), ("DomainAuthenticated", False)])
def test_r5c_the_public_again_warning_follows_what_the_revert_observed(
    home,  # noqa: F811
    tmp_path,
    monkeypatch,
    category,
    says,
):
    from test_m17_pr7_setup import CAFE, MADE, unknown_win

    state = make_sec(monkeypatch)
    root = tmp_path / "pdroot"
    root.mkdir()
    pd = make_pd(root)
    seed(pd, state, {"worker_sid": ME, "network": {"profiles": [dict(MADE)]}})
    world = World5()
    world.profile_list = [profile(name=CAFE, category=category)]
    launcher = Launcher(world=world, pd=pd)

    def outcome(req):
        return elevated.launch(req, run_elevated=launcher, python="py", environ=pd.env)

    win = unknown_win(tmp_path, {"carried": None}, answers=["n"], outcome=outcome)
    assert win.setup(yes=False) == 0, win.text
    assert ("Public again" in win.err.getvalue()) is says, win.err.getvalue()


def test_r5c_the_summary_names_each_networks_result(pd, sec):
    recorded_state(pd, sec, ports=(), mdns=False)
    world = World5()
    world.profile_list = [profile(name=SSID, category="Private")]
    out = elevated.launch(
        revert_request(),
        run_elevated=Launcher(world=world, pd=pd),
        python="py",
        environ=pd.env,
    )
    assert out.networks == [{"guid": GUID, "name": SSID, "result": "restored"}]


# ── 기록의 꼴(HIGH-8 · HIGH-12 · H7 · M9): 항목 하나하나를 계약대로 본다 ─────────────────────────

GOOD_ADMIN_KEY = {
    "fingerprint": "SHA256:abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQ",
    "pair_id": "0123456789abcdef0123456789abcdef",
    "inserted_at": "2026-12-16T01:00:00Z",
    "expires_at": "2027-01-15T01:00:00Z",
}


def good_profile(**kw) -> dict:
    entry = {
        "guid": GUID,
        "name": "Cafe",
        "before": "Public",
        "after": "Private",
        "state": "changed",
    }
    entry.update(kw)
    return entry


MALFORMED = [
    pytest.param({"network": {"profiles": [5]}}, id="profile-not-an-object"),
    pytest.param(
        {"network": {"profiles": [good_profile(before="Private", after="Public")]}},
        id="transition-private-to-public",
    ),
    pytest.param(
        {"network": {"profiles": [good_profile(before="Public", after="Public")]}},
        id="transition-public-to-public",
    ),
    pytest.param({"network": {"profiles": [good_profile(guid="{x}")]}}, id="profile-bad-guid"),
    pytest.param({"network": {"profiles": [good_profile(name=5)]}}, id="profile-name-not-text"),
    pytest.param({"network": {"profiles": [good_profile(name="")]}}, id="profile-name-empty"),
    pytest.param({"network": {"profiles": [good_profile(state="weird")]}}, id="profile-state"),
    pytest.param(
        {"network": {"profiles": [{k: v for k, v in good_profile().items() if k != "state"}]}},
        id="profile-no-state",
    ),
    pytest.param({"firewall": {"rules": [5]}}, id="rule-not-an-object"),
    pytest.param(
        {"firewall": {"rules": [{"name": "rcm-*", "state": "created"}]}}, id="rule-wildcard-name"
    ),
    pytest.param(
        {"firewall": {"rules": [{"name": "rcm-tcp-8787", "state": "weird"}]}}, id="rule-state"
    ),
    pytest.param({"firewall": {"rules": [{"name": "rcm-tcp-8787"}]}}, id="rule-no-state"),
    pytest.param({"firewall": {"rules": None}}, id="rules-null"),
    pytest.param({"firewall": None}, id="firewall-null"),
    pytest.param({"network": None}, id="network-null"),
    pytest.param({"network": {"profiles": None}}, id="profiles-null"),
    pytest.param({"ssh": None}, id="ssh-null"),
    pytest.param({"ssh": {"admin_key": None}}, id="admin-key-null"),
    pytest.param({"ssh": {"admin_key": {"fingerprint": "SHA256:x"}}}, id="admin-key-partial"),
    pytest.param(
        {"ssh": {"admin_key": {**GOOD_ADMIN_KEY, "expires_at": 5}}}, id="admin-key-expiry-not-text"
    ),
    pytest.param({"worker_sid": "someone"}, id="worker-sid-not-a-sid"),
]


@pytest.mark.parametrize("bad", MALFORMED)
def test_r5d_the_shape_check_refuses_a_malformed_entry(bad):
    assert installed.shape_problem({"v": 1, **bad}) is not None


@pytest.mark.parametrize("bad", MALFORMED)
@pytest.mark.parametrize("kind", ["revert", "setup"])
def test_r5d_a_malformed_entry_refuses_the_run_and_leaves_the_file_untouched(pd, sec, bad, kind):
    seed(pd, sec, {"worker_sid": ME, **bad})
    before = pd.file.read_bytes()
    world = World5()
    req = revert_request() if kind == "revert" else request(port=8787)
    out = go(pd, world, req)
    assert out.code == 1 and pd.file.read_bytes() == before
    assert not world.changed_anything()


def test_r5d_a_well_formed_record_passes():
    doc = {
        "v": 1,
        "worker_sid": ME,
        "firewall": {
            "rules": [
                {"name": "rcm-tcp-8787", "state": "created"},
                {"name": "rcm-mdns", "state": "adopted"},
                {"name": "rcm-tcp-9000", "state": "intent"},
            ]
        },
        "network": {"profiles": [good_profile(), good_profile(state="intent", name="Hotel")]},
        "ssh": {"admin_key": GOOD_ADMIN_KEY},
        "sshd": {"state": "installed", "anything": [1]},
        "somethingnew": {"x": 1},
    }
    assert installed.shape_problem(doc) is None


# ── 요약이 요청과 맞는지(HIGH-11) ─────────────────────────────────────────────────


def summary_for(req, **kw) -> dict:
    """요청이 시킨 일을 다 한 요약."""
    finished = [f"the task {t.label}" for t in req.tasks]
    if req.port is not None:
        finished.append("the firewall rules")
    if req.network:
        finished.append("the network category")
    if req.revert or req.mode == "revert":
        finished.insert(0, "the revert")
    doc = good_summary(
        req.run_id,
        finished=finished,
        tasks={t.label: "running" for t in req.tasks},
        changed=["x"],
    )
    doc.update(kw)
    return doc


def launch_with(pd, sec, req, **kw) -> elevated.Outcome:
    seed(pd, sec, {"worker_sid": ME})
    store_for(pd).write_result(summary_for(req, **kw))
    return elevated.launch(req, run_elevated=Launcher(code=0), python="py", environ=pd.env)


REQUESTS = {
    "task+port": lambda: request(tasks=(spec(),), port=8787),
    "revert": lambda: revert_request(),
    "network": lambda: request(network=(change(),)),
}


@pytest.mark.parametrize("name", REQUESTS)
def test_r5d_a_summary_that_did_all_it_was_asked_is_a_success(pd, sec, name):
    out = launch_with(pd, sec, REQUESTS[name]())
    assert out.code == 0 and not out.unknown, text_of(out)


@pytest.mark.parametrize(
    ("name", "bad"),
    [
        ("task+port", {"finished": []}),
        ("task+port", {"finished": [f"the task {SERVER}"]}),
        ("task+port", {"finished": ["the firewall rules"]}),
        ("task+port", {"tasks": {}}),
        ("task+port", {"tasks": {"another.task": "running"}}),
        ("revert", {"finished": []}),
        ("network", {"finished": []}),
    ],
    ids=lambda p: (
        p if isinstance(p, str) else next(iter(p)) + "=" + repr(next(iter(p.values())))[:30]
    ),
)
def test_r5d_a_done_summary_that_misses_what_was_asked_is_unknown(pd, sec, name, bad):
    out = launch_with(pd, sec, REQUESTS[name](), **bad)
    assert out.code == 1 and out.unknown and "result unknown" in text_of(out)


def test_r5d_a_failed_summary_need_not_list_every_step(pd, sec):
    req = request(tasks=(spec(),), port=8787)
    out = launch_with(pd, sec, req, status="failed", failed=["it broke"], finished=[], tasks={})
    assert out.code == 1 and not out.unknown


# ── 작업 견주기(HIGH-12) ──────────────────────────────────────────────────────────


def edited_task(old: str, new: str) -> bytes:
    text = the_task_xml().decode("utf-16")
    assert old in text, old
    return b"\xff\xfe" + text.replace(old, new).encode("utf-16-le")


def facts_of(raw: bytes):
    from remote_ci_monitor.core import setup as core

    return core.task_facts(raw)


def differences_of(raw: bytes) -> list[str]:
    return elevated.task_differences(facts_of(raw), facts_of(the_task_xml()), lambda name: ME)


@pytest.mark.parametrize(
    ("old", "new"),
    [
        ("<Count>255</Count>", "<Count>1</Count>"),
        ("<Interval>PT1M</Interval>", "<Interval>PT1H</Interval>"),
        ("<Priority>5</Priority>", "<Priority>9</Priority>"),
        ("</Exec>", "<WorkingDirectory>C:\\somewhere</WorkingDirectory></Exec>"),
        ("<BootTrigger>", "<BootTrigger><Delay>PT5M</Delay>"),
    ],
    ids=["restart-count", "restart-interval", "priority", "working-directory", "trigger-delay"],
)
def test_r5d_a_task_that_differs_in_a_property_rcm_writes_is_not_the_same(old, new):
    assert differences_of(edited_task(old, new)) != []


def test_r5d_the_task_rcm_writes_has_no_differences_from_itself():
    assert differences_of(the_task_xml()) == []


def test_r5d_the_program_path_ignores_case_but_the_arguments_do_not():
    assert differences_of(edited_task("pythonw.exe", "PYTHONW.EXE")) == []
    assert differences_of(edited_task("--role serve", "--role SERVE")) == ["program"]
    assert differences_of(edited_task("server.toml", "SERVER.TOML")) == ["program"]


def test_r5d_the_keeper_replace_needs_every_other_property_to_match(pd, sec):
    world = World5()
    world.tasks[SERVER] = edited_task("<Count>255</Count>", "<Count>1</Count>").replace(
        "server.toml".encode("utf-16-le"), "other.toml".encode("utf-16-le")
    )
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert out.code == 1 and not world.ops("task_create"), text_of(out)


# ── 규칙이 이미 있다는 오류는 구조로만(MED) · 어댑터 없는 프로필은 오류(MED) ───────────────


def test_r5d_the_new_rule_script_does_not_read_the_error_message_text():
    from remote_ci_monitor import winnet

    script = winnet.rule_script_new("rcm-tcp-8787", "rcm 8787", "TCP", 8787)
    assert "already exists" not in script and "Exception.Message" not in script
    assert "183" in script and winnet.DUPLICATE_MARK in script


def test_r5d_the_profile_script_stops_on_a_profile_without_an_adapter():
    from remote_ci_monitor import winnet

    assert "throw" in winnet.profiles_script()


@pytest.mark.skipif(sys.platform != "win32", reason="real PowerShell")
def test_r5d_a_connection_profile_without_an_adapter_is_an_error_not_a_shorter_list():
    from remote_ci_monitor import winnet

    def run(adapter: str) -> list[dict]:
        shadow = (
            "function Get-NetConnectionProfile { [pscustomobject]@{ InterfaceIndex = 7;"
            " Name = 'Cafe'; NetworkCategory = 'Public' } }\n"
            f"function Get-NetAdapter {{ param($InterfaceIndex, $ErrorAction) {adapter} }}\n"
        )
        script = winnet.profiles_script()
        script = winnet.PREAMBLE + shadow + script[len(winnet.PREAMBLE) :]
        return winnet.parse_profiles(winnet.Real()._ps(script))

    found = run("[pscustomobject]@{ InterfaceGuid = '" + GUID + "' }")
    assert [p["name"] for p in found] == ["Cafe"]
    with pytest.raises(OSError):
        run("$null")


# ── 잠금과 오류 길(HIGH-9 · R5-2 · MED): 잠금 거절 · 놓기 실패 · 알림 · 요약 못 씀 ──────────


def test_r5e_a_lock_refusal_is_flagged_so_it_gets_a_code_of_its_own(pd, sec):
    sec.wait_results[installed.OPERATION_MUTEX_NAME] = "timeout"
    out = go(pd, FakeWorld(), request(tasks=(spec(),), port=8787))
    assert out.code == 1 and out.lock_refused and out.unwritten and not out.done


def test_r5e_a_record_that_cannot_be_trusted_is_not_a_lock_refusal(pd, sec):
    from test_m17_pr7_round4 import untrusted

    untrusted(pd, sec)
    out = go(pd, FakeWorld(), revert_request())
    assert out.code == 1 and out.unwritten and not out.lock_refused


@pytest.mark.parametrize(
    ("outcome", "code"),
    [
        (dict(lock_refused=True, refused=True, unwritten=True), 4),
        (dict(refused=True, unwritten=True), 3),
        (dict(unwritten=True), 1),
        (dict(unwritten=True, done=["did something"], changed=["x"]), 1),
    ],
    ids=["lock", "untrusted record", "summary lost, record fine", "work done but no summary"],
)
def test_r5e_main_exits_with_the_code_that_says_why(monkeypatch, outcome, code):
    out = elevated.Outcome(1, ["x"], failed=["x"], **outcome)
    monkeypatch.setattr(elevated, "decode", lambda text: type("R", (), {"digest": ""})())
    monkeypatch.setattr(elevated, "files_problem", lambda digest: None)
    monkeypatch.setattr(elevated, "run", lambda req, world, store: out)
    monkeypatch.setattr(elevated, "RealWorld", lambda store: None)
    monkeypatch.setattr(installed, "Store", lambda: None)
    monkeypatch.setattr(elevated, "_pause", lambda: None)
    assert elevated.main(["x"]) == code


def test_r5e_launch_says_another_step_holds_the_lock_not_that_the_record_is_untrusted(pd, sec):
    seed(pd, sec, {"worker_sid": ME})
    req = request(tasks=(spec(),), port=8787)
    out = elevated.launch(req, run_elevated=Launcher(code=4), python="py", environ=pd.env)
    text = text_of(out)
    assert out.code == 1 and out.refused and not out.unknown
    assert "lock" in text and "cannot trust" not in text
    assert "the administrator step changed nothing" in text and "nothing was changed" not in text


def test_r5e_a_failed_release_of_the_operation_lock_does_not_lose_the_outcome(pd, sec, monkeypatch):
    fake_release = winapi.release_mutex

    def release(handle):
        fake_release(handle)
        if sec.handles.get(handle) == installed.OPERATION_MUTEX_NAME:
            raise OSError(6, "the handle is invalid")

    monkeypatch.setattr(winapi, "release_mutex", release)
    world = FakeWorld()
    try:
        out = go(pd, world, request(tasks=(spec(),), port=8787))
    except OSError as e:
        pytest.fail(f"the release error escaped the outcome: {e}")
    assert out.code == 1 and out.done and out.changed, text_of(out)
    assert "lock" in text_of(out) and "handle is invalid" in text_of(out)
    assert not out.unwritten  # 요약은 놓기 전에 썼다


def test_r5e_the_quarantine_notice_is_kept_when_the_folder_cannot_be_made_again(
    pd, sec, monkeypatch
):
    pd.folder.mkdir()
    (pd.folder / "installed.json").write_text(json.dumps({"v": 1}), encoding="utf-8")
    sec.sddls[str(pd.folder)] = f"O:{ME}D:P(A;OICI;FA;;;{ME})(A;OICI;FA;;;SY)(A;OICI;FA;;;BA)"

    def refused(path, sddl):
        raise OSError(5, "access is denied")

    monkeypatch.setattr(winapi, "make_folder", refused)
    out = go(pd, FakeWorld(), request(port=8787))
    assert sec.moved, "the untrusted folder was not moved aside"
    assert out.code == 1 and "moved to" in text_of(out), text_of(out)


def test_r5e_a_summary_that_cannot_be_written_is_not_a_success(pd, sec, monkeypatch):
    def broken(self, summary, wait=None):
        raise OSError(28, "no space left on device")

    monkeypatch.setattr(installed.Store, "write_result", broken)
    world = FakeWorld()
    out = go(pd, world, request(tasks=(spec(),), port=8787))
    assert out.unwritten and out.code == 1 and out.done, text_of(out)
    assert "summary could not be written" in text_of(out)


def test_r5e_a_revert_with_an_unwritten_summary_is_not_a_success(pd, sec, monkeypatch):
    def broken(self, summary, wait=None):
        raise OSError(28, "no space left on device")

    monkeypatch.setattr(installed.Store, "write_result", broken)
    recorded_state(pd, sec)
    world = FakeWorld()
    world.rules = {
        "rcm-tcp-8787": expected_rule("rcm-tcp-8787"),
        "rcm-mdns": expected_rule("rcm-mdns"),
    }
    world.profile_list = [profile(name=SSID, category="Private")]
    out = go(pd, world, revert_request())
    assert out.unwritten and out.code == 1
