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
    # 켜진 대기 작업이어야 한다. 켜지 않았으면 활성 표시 검사(R4)가 같은 일을 하므로 설정 파일을
    # 먼저 보는 줄을 지워도 시험이 초록으로 남는다
    home = tmp_path / "home"
    worker_keeper.activate(role, str(gone), environ={"USERPROFILE": str(home)}, home=home)
    assert keep(tmp_path, spawner, str(gone), role=role, standby=True, python="py") == 0
    assert spawner.started == []


def test_d1_a_standby_keeper_with_its_config_keeps_the_program_like_a_plain_one(tmp_path):
    spawner = Spawner(Clock(), [(0.0, 0)])
    cfg = tmp_path / "server.toml"
    cfg.write_text("[server]\n", encoding="utf-8")
    home = tmp_path / "home"
    worker_keeper.activate("serve", str(cfg), environ={"USERPROFILE": str(home)}, home=home)  # R4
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


# ── 승인 없이 쓰는 쪽: 준비된 작업을 읽고 /Run · /End 한다 ──────────────────────────

from pathlib import Path  # noqa: E402

from remote_ci_monitor import install, installed  # noqa: E402
from test_m17_pr7_setup import PYTHONW, SID  # noqa: E402


class FakeTasks:
    """작업 스케줄러 한 대 — `schtasks` 를 받아 상태를 바꾼다. 승인(UAC)을 부르면 시험이 깨진다."""

    def __init__(self) -> None:
        self.tasks: dict[str, bytes] = {}
        self.state: dict[str, str] = {}
        self.argv: list[list[str]] = []
        self.run_code = 0
        self.end_stops = True
        self.run_starts = True

    def xml(self, label: str) -> bytes | None:
        return self.tasks.get(label)

    def run(self, argv):
        self.argv.append(list(argv))
        word, label = argv[1], argv[argv.index("/TN") + 1]
        if word == "/End":
            if self.end_stops and self.state.get(label) == "Running":
                self.state[label] = "Ready"
            return 0, ""
        if word == "/Run":
            if self.run_code == 0 and self.run_starts:
                self.state[label] = "Running"
            return self.run_code, "ERROR: denied" if self.run_code else ""
        raise AssertionError(f"unexpected schtasks {word}")

    def words(self) -> list[str]:
        return [a[1] for a in self.argv]


def forbidden(*_a, **_k):
    raise AssertionError("an administrator step was asked for at handover time")


@pytest.fixture
def tasks(monkeypatch):
    fake = FakeTasks()
    monkeypatch.setattr(
        install,
        "SYSTEM",
        install.System(
            run=fake.run,
            task_xml=fake.xml,
            task_state=lambda label: fake.state.get(
                label, "Ready" if label in fake.tasks else None
            ),
            sid=lambda: SID,
            account_sid=lambda name: SID,
            rcm_python=lambda command: True,
            pythonw=lambda: PYTHONW,
            system_folder=lambda: r"C:\Windows\System32",
            sleep=lambda seconds: None,
            elevate=forbidden,
            run_elevated=forbidden,
        ),
    )
    return fake


def prepared_xml(cfg: Path | str, role="serve", standby=True, label=SERVER, user=SID) -> bytes:
    return core.task_xml(
        command=PYTHONW,
        arguments=core.keeper_arguments(cfg, role, standby=standby),
        user=user,
        label=label,
        role="server" if role == "serve" else "worker",
    )


def test_d1_a_prepared_task_that_matches_has_no_problem(tasks, tmp_path):
    cfg = tmp_path / "server.toml"
    tasks.tasks[SERVER] = prepared_xml(cfg)
    assert install.prepared_task_problem(SERVER, role="serve", config=cfg) is None
    tasks.tasks[SERVER] = prepared_xml(cfg, standby=False)  # 보통 지킴이도 같은 일을 한다
    assert install.prepared_task_problem(SERVER, role="serve", config=cfg) is None


@pytest.mark.parametrize(
    ("make", "word"),
    [
        (lambda cfg: None, "no task"),
        (lambda cfg: prepared_xml(cfg.with_name("other.toml")), "points at"),
        (lambda cfg: prepared_xml(cfg, role="worker"), "does not run the server"),
        (lambda cfg: prepared_xml(cfg, user="S-1-5-21-9-9-9-9"), "of this account"),
        (lambda cfg: b"<Task/>", "not an rcm keeper"),
    ],
)
def test_d1_a_task_that_is_missing_or_not_the_one_is_a_problem_with_a_reason(
    tasks, tmp_path, make, word, monkeypatch
):
    cfg = tmp_path / "server.toml"
    xml = make(cfg)
    if xml is not None:
        tasks.tasks[SERVER] = xml
    monkeypatch.setattr(install.SYSTEM, "account_sid", lambda name: name)
    why = install.prepared_task_problem(SERVER, role="serve", config=cfg)
    assert why is not None and word in why


def test_d1_a_task_that_cannot_be_read_is_a_problem_and_never_ready(tasks, tmp_path, monkeypatch):
    def broken(label):
        raise OSError("the scheduler did not answer")

    monkeypatch.setattr(install.SYSTEM, "task_xml", broken)
    why = install.prepared_task_problem(SERVER, role="serve", config=tmp_path / "server.toml")
    assert why is not None and "cannot read" in why


def test_d1_start_ends_a_running_one_then_runs_it_and_reads_it_running_without_asking_for_uac(
    tasks, tmp_path
):
    cfg = tmp_path / "server.toml"
    tasks.tasks[SERVER] = prepared_xml(cfg)
    tasks.state[SERVER] = "Running"  # 은퇴 모드로 돌던 옛 서버
    install.start_prepared_task(SERVER, role="serve", config=cfg)
    assert tasks.words() == ["/End", "/Run"] and tasks.state[SERVER] == "Running"


def test_d1_start_of_a_task_that_is_not_prepared_runs_nothing(tasks, tmp_path):
    with pytest.raises(install.ServiceError, match="no task"):
        install.start_prepared_task(SERVER, role="serve", config=tmp_path / "server.toml")
    assert tasks.argv == []


def test_d1_a_run_the_scheduler_denies_is_an_error_that_says_what_to_do_and_never_asks_for_uac(
    tasks, tmp_path
):
    cfg = tmp_path / "server.toml"
    tasks.tasks[SERVER] = prepared_xml(cfg)
    tasks.run_code = 1
    with pytest.raises(install.ServiceError, match="denied"):
        install.start_prepared_task(SERVER, role="serve", config=cfg)


def test_d1_a_task_that_is_never_read_running_after_run_is_an_error(tasks, tmp_path):
    cfg = tmp_path / "server.toml"
    tasks.tasks[SERVER] = prepared_xml(cfg)
    tasks.run_starts = False
    with pytest.raises(install.ServiceError, match="not seen running"):
        install.start_prepared_task(SERVER, role="serve", config=cfg)


def test_d1_end_stops_a_running_task_and_reads_it_stopped(tasks):
    tasks.tasks[SERVER] = b"x"
    tasks.state[SERVER] = "Running"
    install.end_prepared_task(SERVER)
    assert tasks.state[SERVER] == "Ready" and tasks.words() == ["/End"]


def test_d1_end_that_does_not_stop_the_task_is_an_error_not_a_uac_prompt(tasks):
    tasks.tasks[SERVER] = b"x"
    tasks.state[SERVER] = "Running"
    tasks.end_stops = False
    with pytest.raises(install.ServiceError, match="stop"):
        install.end_prepared_task(SERVER)


# ── 준비된 방화벽 규칙(installed.json) ──────────────────────────────────────────


def test_d1_the_prepared_ports_are_those_with_both_rules_in_the_record(pd, sec):
    seed(
        pd,
        sec,
        {
            "firewall": {
                "rules": [
                    {"name": "rcm-tcp-8787", "state": "created"},
                    {"name": "rcm-tcp-9000", "state": "intent"},
                    {"name": "rcm-tcp-8788", "state": "adopted"},
                    {"name": "rcm-mdns", "state": "created"},
                ]
            }
        },
    )
    assert installed.prepared_ports(pd.env) == [8787, 8788]


def test_d1_without_the_mdns_rule_no_port_is_prepared(pd, sec):
    seed(pd, sec, {"firewall": {"rules": [{"name": "rcm-tcp-8787", "state": "created"}]}})
    assert installed.prepared_ports(pd.env) == []


def test_d1_no_record_means_nothing_is_prepared_and_a_broken_one_cannot_be_read(pd, sec):
    assert installed.prepared_ports(pd.env) == []
    seed(pd, sec, {"firewall": {"rules": [{"name": "nope", "state": "created"}]}})
    with pytest.raises(OSError, match="not usable"):
        installed.prepared_ports(pd.env)


# ── rcm setup: 설치가 준비를 한 번의 승인에 싣는다 ───────────────────────────────

from remote_ci_monitor import setup as rcm_setup  # noqa: E402
from test_m17_pr7_setup import LABEL, PORT, Win, home, no_commands  # noqa: E402,F401


def test_d1_a_server_setup_prepares_the_worker_standby_task_in_the_same_request(
    home, tmp_path, no_commands
):
    win = Win(tmp_path)
    assert win.setup("coordinator") == 0, win.err.getvalue()
    (req,) = win.requests
    assert [t.label for t in req.tasks] == [LABEL]  # 서버 작업은 그대로 하나다
    (prep,) = req.prepare
    assert (prep.label, prep.role) == (core.default_label("worker"), "worker")
    worker_cfg = win.config.with_name("worker.toml")
    assert prep.arguments == tuple(core.keeper_arguments(worker_cfg, "worker", standby=True))
    assert elevated.problem(req) is None


def test_d1_prepare_main_asks_once_for_the_server_standby_task_and_the_rules(
    home, tmp_path, no_commands
):
    win = Win(tmp_path)
    argv = ["--prepare", "main", "--port", str(PORT), "--config", str(win.config), "--yes"]
    assert rcm_setup.run(rcm_setup.build_parser().parse_args(argv), win.world) == 0
    (req,) = win.requests
    assert req.tasks == () and req.port == PORT and req.network == ()
    (prep,) = req.prepare
    assert (prep.label, prep.role) == (core.default_label("coordinator"), "server")
    assert prep.arguments == tuple(core.keeper_arguments(win.config, "serve", standby=True))
    assert not win.config.exists()  # 설정도 서비스 파일도 쓰지 않는다 — 준비만 한다
    assert "prepared" in win.text and no_commands == []


def test_d1_prepare_worker_asks_once_for_the_worker_standby_task_and_no_rules(
    home, tmp_path, no_commands
):
    win = Win(tmp_path)
    cfg = win.config.with_name("worker.toml")
    argv = ["--prepare", "worker", "--config", str(cfg), "--yes"]
    assert rcm_setup.run(rcm_setup.build_parser().parse_args(argv), win.world) == 0
    (req,) = win.requests
    assert req.port is None and req.tasks == ()
    (prep,) = req.prepare
    assert prep.arguments == tuple(core.keeper_arguments(cfg, "worker", standby=True))


def test_d1_prepare_takes_no_other_option_and_asks_for_nothing_then(home, tmp_path):
    win = Win(tmp_path)
    argv = ["--prepare", "main", "--role", "worker", "--yes"]
    assert rcm_setup.run(rcm_setup.build_parser().parse_args(argv), win.world) == 2
    assert win.requests == [] and "--role" in win.err.getvalue()


def test_d1_prepare_is_for_windows_only(home, tmp_path):
    win = Win(tmp_path, platform="linux")
    argv = ["--prepare", "main", "--yes"]
    assert rcm_setup.run(rcm_setup.build_parser().parse_args(argv), win.world) == 2
    assert win.requests == []


def test_d1_a_failed_administrator_step_is_reported_and_the_exit_code_is_1(home, tmp_path):
    win = Win(tmp_path, outcome=lambda req: elevated.Outcome(1, ["the rules failed"], failed=["x"]))
    argv = ["--prepare", "main", "--config", str(win.config), "--yes"]
    assert rcm_setup.run(rcm_setup.build_parser().parse_args(argv), win.world) == 1
    assert "the rules failed" in win.err.getvalue()
