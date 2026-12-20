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
        self.state_after_end: str | None | type(...) = ...  # ... 이면 `FakeWorld` 의 값
        self.unreadable_states: set[int] = set()
        self.state_reads = 0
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
        if self.run_raises is not None:
            self.calls.append(("task_run", label))
            raise self.run_raises
        return super().task_run(label)

    def task_end(self, label):
        if self.end_raises is not None:
            self.calls.append(("task_end", label))
            raise self.end_raises
        ok = super().task_end(label)
        if self.state_after_end is not ...:
            self.states[label] = self.state_after_end  # type: ignore[assignment]
        return ok

    def task_state(self, label):
        self.state_reads += 1
        if self.state_reads in self.unreadable_states:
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
