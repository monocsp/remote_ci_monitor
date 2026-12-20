# ruff: noqa: F811  # 픽스처(`sec` · `pd`)를 가져와 인자로 받는다
"""M17 PR8 1라운드 — D1: 메인 교체에 Windows 가 낀 컴퓨터는 교체할 때 승인(UAC)을 받지 않는다.

승격된 설치 단계(`rcm setup`)가 미리 두 가지를 준비한다: 다른 역할의 대기 작업(등록만 하고 시작하지
않는다 — `--standby`)과 서버 포트의 방화벽 규칙(`installed.json` 에 적힌다). 교체는 사용자가
`/Run` · `/End` 할 수 있는 그 작업만 쓴다. 시계는 손으로 밀고 모든 자리는 임시 폴더다.
"""

from __future__ import annotations

import json

import pytest

from m17_pr7_support import Clock, Spawner
from remote_ci_monitor import elevated, worker_keeper
from remote_ci_monitor.core import setup as core
from test_m17_pr7_elevated import (  # noqa: F401 — `sec` · `pd` 는 픽스처
    GUID,
    SERVER,
    WORKER,
    FakeWorld,
    expected_rule,
    go,
    pd,
    record,
    request,
    sec,
    seed,
    spec,
    the_task_xml,
)

CONFIG = r"C:\cfg\server.toml"


# ── 대기 지킴이(--standby) ─────────────────────────────────────────────────────


def test_d1_the_standby_line_adds_the_flag_before_the_config_and_the_plain_line_is_unchanged():
    assert core.keeper_arguments(CONFIG) == ["-m", core.KEEPER_MODULE, "--config", CONFIG]
    assert core.keeper_arguments(CONFIG, "serve") == [
        "-m",
        core.KEEPER_MODULE,
        "--role",
        "serve",
        "--config",
        CONFIG,
    ]
    assert core.keeper_arguments(CONFIG, "worker", standby=True) == [
        "-m",
        core.KEEPER_MODULE,
        "--standby",
        "--config",
        CONFIG,
    ]
    assert core.keeper_arguments(CONFIG, "serve", standby=True) == [
        "-m",
        core.KEEPER_MODULE,
        "--role",
        "serve",
        "--standby",
        "--config",
        CONFIG,
    ]


@pytest.mark.parametrize("role", ["worker", "serve"])
@pytest.mark.parametrize("standby", [False, True])
def test_d1_a_keeper_line_is_read_back_to_its_role_and_standby(role, standby):
    words = core.keeper_arguments(CONFIG, role, standby=standby)
    assert core.keeper_line(words) == core.KeeperLine(role, standby, CONFIG)


@pytest.mark.parametrize(
    "words",
    [
        [],
        ["-m", core.KEEPER_MODULE],
        ["-m", core.KEEPER_MODULE, "--config", CONFIG, "--standby"],  # 순서가 다르다
        ["-m", core.KEEPER_MODULE, "--role", "both", "--config", CONFIG],
        ["-m", "other", "--config", CONFIG],
        ["-m", core.KEEPER_MODULE, "--config", CONFIG, "extra"],
    ],
)
def test_d1_a_line_that_is_not_the_keepers_is_not_read(words):
    assert core.keeper_line(words) is None


def keep(tmp_path, spawner, config, role="serve", **kw) -> int:
    kw.setdefault("environ", {"USERPROFILE": str(tmp_path / "home")})
    return worker_keeper.run(
        config, role=role, spawn=spawner, clock=spawner.clock, sleep=spawner.clock.sleep, **kw
    )


@pytest.mark.parametrize("role", ["worker", "serve"])
def test_d1_a_standby_keeper_without_its_config_starts_nothing_and_ends_with_0(tmp_path, role):
    spawner = Spawner(Clock(), [])
    gone = tmp_path / "cfg" / "none.toml"
    assert keep(tmp_path, spawner, str(gone), role=role, standby=True, python="py") == 0
    assert spawner.started == []


def test_d1_a_standby_keeper_with_its_config_keeps_the_program_like_a_plain_one(tmp_path):
    spawner = Spawner(Clock(), [(0.0, 0)])
    cfg = tmp_path / "server.toml"
    cfg.write_text("[server]\n", encoding="utf-8")
    assert keep(tmp_path, spawner, str(cfg), standby=True, python="py") == 0
    assert [a[3] for a in spawner.argv] == ["serve"]


def test_d1_a_plain_keeper_without_its_config_still_tries_to_start_it(tmp_path):
    spawner = Spawner(Clock(), [(0.0, 0)])
    gone = tmp_path / "cfg" / "none.toml"
    assert keep(tmp_path, spawner, str(gone), python="py") == 0
    assert len(spawner.started) == 1  # 대기 표시가 없으면 설정이 없어도 띄운다 — 지금까지의 길


def test_d1_the_command_line_takes_the_standby_flag(monkeypatch):
    seen = []
    monkeypatch.setattr(worker_keeper, "run", lambda config, **kw: seen.append((config, kw)) or 0)
    assert worker_keeper.main(["--role", "serve", "--standby", "--config", CONFIG]) == 0
    assert worker_keeper.main(["--config", CONFIG]) == 0
    assert seen == [
        (CONFIG, {"role": "serve", "standby": True}),
        (CONFIG, {"role": "worker"}),  # 표시가 없으면 지금까지와 같은 호출이다
    ]


# ── 승격된 단계: 대기 작업을 등록만 한다 ────────────────────────────────────────

WORKER_CFG = r"C:\cfg\worker.toml"
SERVER_CFG = r"C:\cfg\server.toml"


def standby_worker(**kw) -> elevated.TaskSpec:
    kw.setdefault("label", WORKER)
    kw.setdefault("role", "worker")
    kw.setdefault("arguments", tuple(core.keeper_arguments(WORKER_CFG, "worker", standby=True)))
    return spec(**kw)


def standby_server(**kw) -> elevated.TaskSpec:
    kw.setdefault("arguments", tuple(core.keeper_arguments(SERVER_CFG, "serve", standby=True)))
    return spec(**kw)


def calls(world: FakeWorld, name: str) -> list[tuple]:
    return [c for c in world.calls if c[0] == name]


def test_d1_a_prepared_task_is_registered_read_back_and_never_started(pd, sec):
    world = FakeWorld()
    out = go(pd, world, request(prepare=(standby_worker(),)))
    assert out.code == 0, out.lines
    assert WORKER in world.tasks and calls(world, "task_run") == []
    assert out.tasks == {WORKER: "registered"}
    assert f"registered the task {WORKER}" in out.changed
    assert f"the prepared task {WORKER}" in out.finished
    assert any("prepared" in line and "not started" in line for line in out.lines)
    facts = core.task_facts(world.tasks[WORKER])
    assert core.keeper_line(facts.arguments) == core.KeeperLine("worker", True, WORKER_CFG)


def test_d1_the_request_with_a_prepared_task_goes_through_the_command_line_and_back():
    req = request(
        tasks=(spec(),), prepare=(standby_worker(),), port=8787, digest="ab" * 32, restart=False
    )
    assert elevated.problem(req) is None
    assert elevated.decode(elevated.encode(req)) == req


def test_d1_an_old_request_without_the_field_reads_as_none_prepared():
    req = request(tasks=(spec(),))
    doc = json.loads(
        __import__("base64").urlsafe_b64decode(elevated.encode(req) + "==").decode("utf-8")
    )
    doc.pop("prepare")
    text = __import__("base64").urlsafe_b64encode(json.dumps(doc).encode()).decode().rstrip("=")
    assert elevated.decode(text).prepare == ()


@pytest.mark.parametrize(
    ("change", "word"),
    [
        (lambda: dict(prepare=[standby_worker()]), "lists"),
        (lambda: dict(prepare=("x",)), "task"),
        (lambda: dict(prepare=(standby_worker(), standby_worker())), "twice"),
        (lambda: dict(tasks=(standby_worker(),), prepare=(standby_worker(),)), "twice"),
        (
            lambda: dict(
                prepare=(standby_worker(arguments=tuple(core.keeper_arguments(WORKER_CFG))),)
            ),
            "keeper",
        ),
        (lambda: dict(tasks=(standby_server(),)), "keeper"),
        (lambda: dict(mode="revert", user_sid="", prepare=(standby_worker(),)), "nothing else"),
    ],
)
def test_d1_a_request_with_a_wrong_prepared_task_is_refused_before_anything_is_touched(
    pd, sec, change, word
):
    world = FakeWorld()
    out = go(pd, world, request(**change()))
    assert out.code == 2 and word in out.lines[0], out.lines
    assert world.calls == []


def test_d1_a_prepared_task_that_is_already_the_plain_keeper_of_that_config_is_kept(pd, sec):
    world = FakeWorld()
    plain = the_task_xml(
        label=WORKER,
        role="worker",
        arguments=tuple(core.keeper_arguments(WORKER_CFG, "worker")),
    )
    world.tasks[WORKER] = plain
    out = go(pd, world, request(prepare=(standby_worker(),)))
    assert out.code == 0, out.lines
    assert world.tasks[WORKER] == plain and calls(world, "task_create") == []
    assert calls(world, "task_run") == []
    assert out.tasks == {WORKER: "registered"}


def test_d1_a_foreign_task_of_that_name_is_never_overwritten_by_a_prepared_task(pd, sec):
    world = FakeWorld()
    foreign = the_task_xml(label=WORKER, role="worker", command=r"C:\Evil\pythonw.exe")
    world.tasks[WORKER] = foreign
    out = go(pd, world, request(prepare=(standby_worker(),)))
    assert out.code == 1 and world.tasks[WORKER] == foreign
    assert calls(world, "task_create") == [] and calls(world, "task_run") == []


def test_d1_the_prepared_server_task_and_the_rules_are_made_and_recorded_together(pd, sec):
    world = FakeWorld()
    out = go(pd, world, request(prepare=(standby_server(),), port=8787))
    assert out.code == 0, out.lines
    assert set(world.rules) == {"rcm-tcp-8787", "rcm-mdns"}
    assert calls(world, "task_run") == []
    names = {e["name"]: e["state"] for e in record(pd)["firewall"]["rules"]}
    assert names == {"rcm-tcp-8787": "created", "rcm-mdns": "created"}


def test_d1_a_new_port_keeps_the_old_rule_while_the_only_server_task_was_never_started(pd, sec):
    world = FakeWorld()
    seed(
        pd,
        sec,
        {"firewall": {"rules": [{"name": "rcm-tcp-8787", "state": "created"}]}},
    )
    world.rules["rcm-tcp-8787"] = expected_rule("rcm-tcp-8787")
    out = go(pd, world, request(prepare=(standby_server(),), port=9000))
    assert out.code == 0, out.lines
    assert "rcm-tcp-8787" in world.rules and "rcm-tcp-9000" in world.rules
    assert any("was kept" in line for line in out.lines)


def test_d1_a_prepared_task_without_its_state_in_the_summary_is_not_a_done_summary():
    req = request(prepare=(standby_worker(),))
    summary = {
        "run_id": req.run_id,
        "status": "done",
        "done": [],
        "failed": [],
        "not_done": [],
        "finished": [f"the prepared task {WORKER}"],
        "unknown": [],
        "changed": [],
        "networks": [],
        "tasks": {},
        "lines": [],
    }
    assert "no state" in elevated._summary_problem(summary, req)
    summary["tasks"] = {WORKER: "registered"}
    assert elevated._summary_problem(summary, req) is None
    assert elevated.step_names(req) == [f"the prepared task {WORKER}"]


_ = GUID
