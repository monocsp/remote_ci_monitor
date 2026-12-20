"""M17 PR7 라운드 5 — 바뀐 것의 장부 · 작업 멈춤 확인 · 망 의도 · 기록의 꼴 · 잠금
(`docs/m17-workplan.md` §4.5, 리뷰 HIGH-1 ~ HIGH-12 · MED).

뿌리는 하나다: 「되돌려도 되나」를 사람이 읽는 `done` 글에서 끌어냈다. 작업 시작 · 멈춤 · 재시작,
규칙을 받아들임, 지운 뒤 읽기 실패는 거기에 닿지 않아 파일 · 워커 계정이 바뀐 세계와 따로 놀았다.
이제 모든 바꾸는 일이 `Outcome.changed` 장부에 한 줄을 남기고, 되돌리기는 그 장부가 비었고
모르는 단계도 없을 때만 한다. 바깥 세계는 `test_m17_pr7_elevated.FakeWorld` 의 가짜다.
"""

from __future__ import annotations

import json

import pytest

from m17_pr7_support import make_pd, make_sec
from remote_ci_monitor import elevated, installed, winapi
from test_m17_pr7_elevated import (
    ME,
    SERVER,
    FakeWorld,
    Launcher,
    expected_rule,
    go,
    record,
    recorded_state,
    request,
    revert_request,
    seed,
    spec,
    store_for,
    the_task_xml,
)
from test_m17_pr7_round4 import World4, good_summary, rules_of, text_of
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
