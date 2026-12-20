# ruff: noqa: F811  # 픽스처(`sec` · `pd`)를 가져와 인자로 받는다
"""M17 PR8 2라운드 — D1: 대기 작업은 메인 교체가 켜 주기 전에는 저절로 뜨지 않는다(R4).

대기 작업(`--standby`)은 등록할 때(`RegistrationTrigger`)도 부팅할 때도 낡은 설정을 읽어 서버나
워커를 띄우면 안 된다. 켜는 것은 같은 사용자의 비공개 활성 표시뿐이고, 교체가 `/Run` 하기 직전에
쓴다.
시간은 손으로 밀고 모든 자리는 임시 폴더다.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import pytest

from m17_pr7_support import Clock, Spawner
from remote_ci_monitor import elevated, worker_keeper
from remote_ci_monitor.core import setup as core
from test_m17_pr7_elevated import (  # noqa: F401 — `sec` · `pd` 는 픽스처
    PYTHONW,
    SERVER,
    WORKER,
    FakeWorld,
    go,
    pd,
    request,
    sec,
    spec,
)

WORKER_CFG = r"C:\cfg\worker.toml"
SERVER_CFG = r"C:\cfg\server.toml"


def standby_xml(role="serve", config=SERVER_CFG, standby=True) -> bytes:
    return core.task_xml(
        command=PYTHONW,
        arguments=core.keeper_arguments(config, role, standby=standby),
        user="S-1-5-21-1-2-3-1001",
        label=SERVER if role == "serve" else WORKER,
        role="server" if role == "serve" else "worker",
    )


# ── 등록할 때 시작하지 않는다 ───────────────────────────────────────────────────


def test_r4_a_standby_task_has_no_registration_trigger_and_a_plain_one_keeps_it():
    standby = core.task_facts(standby_xml(standby=True))
    plain = core.task_facts(standby_xml(standby=False))
    assert "RegistrationTrigger" not in standby.triggers
    assert standby.triggers == ("BootTrigger",)  # 부팅 때 뜨는 길은 활성 표시가 막는다
    assert plain.triggers == ("BootTrigger", "RegistrationTrigger")  # 보통 지킴이는 그대로다


@pytest.mark.parametrize("role", ["server", "worker"])
def test_r4_registering_a_standby_task_over_a_stale_config_starts_nothing(pd, sec, role):
    world = FakeWorld()
    if role == "server":
        prepared = spec(
            arguments=tuple(core.keeper_arguments(SERVER_CFG, "serve", standby=True)),
        )
    else:
        prepared = spec(
            label=WORKER,
            role="worker",
            arguments=tuple(core.keeper_arguments(WORKER_CFG, "worker", standby=True)),
        )
    out = go(pd, world, request(prepare=(prepared,)))
    assert out.code == 0, out.lines
    assert world.trigger_started == []  # 등록하는 순간 작업 스케줄러가 켜 버리면 낡은 설정이 돈다
    assert not any(c[0] == "task_run" for c in world.calls)


def test_r4_a_plain_task_is_still_started_by_its_registration_trigger(pd, sec):
    world = FakeWorld()
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 0, out.lines
    assert world.trigger_started == [SERVER]  # 시험의 가짜 스케줄러가 방아쇠를 흉내 낸다는 증거


# ── 활성 표시 ──────────────────────────────────────────────────────────────────


@pytest.fixture
def khome(tmp_path):
    folder = tmp_path / "home"
    folder.mkdir()
    return {"USERPROFILE": str(folder), "HOME": str(folder)}


def at(khome) -> dict:
    """활성 표시 함수에 넘길 자리 — 환경과 홈이 같은 임시 폴더를 가리킨다."""
    return {"environ": khome, "home": Path(khome["USERPROFILE"])}


def keep(tmp_path, spawner, config, khome, role="serve", **kw) -> int:
    return worker_keeper.run(
        config,
        role=role,
        environ=khome,
        spawn=spawner,
        clock=spawner.clock,
        sleep=spawner.clock.sleep,
        python="py",
        **kw,
    )


@pytest.mark.parametrize("role", ["worker", "serve"])
def test_r4_a_standby_keeper_whose_config_is_there_but_is_not_activated_starts_nothing(
    tmp_path, khome, role
):
    cfg = tmp_path / "server.toml"
    cfg.write_text("[server]\n", encoding="utf-8")  # 옛 설치가 남긴 낡은 설정
    spawner = Spawner(Clock(), [(0.0, 0)])
    assert keep(tmp_path, spawner, str(cfg), khome, role=role, standby=True) == 0
    assert spawner.started == []


def test_r4_an_activated_standby_keeper_runs_like_a_plain_one(tmp_path, khome):
    cfg = tmp_path / "server.toml"
    cfg.write_text("[server]\n", encoding="utf-8")
    worker_keeper.activate("serve", str(cfg), **at(khome))
    spawner = Spawner(Clock(), [(0.0, 0)])
    assert keep(tmp_path, spawner, str(cfg), khome, standby=True) == 0
    assert [a[3] for a in spawner.argv] == ["serve"]


def test_r4_an_activation_for_another_config_or_role_does_not_turn_this_one_on(tmp_path, khome):
    cfg = tmp_path / "server.toml"
    cfg.write_text("[server]\n", encoding="utf-8")
    worker_keeper.activate("serve", str(tmp_path / "other.toml"), **at(khome))
    worker_keeper.activate("worker", str(cfg), **at(khome))
    spawner = Spawner(Clock(), [(0.0, 0)])
    assert keep(tmp_path, spawner, str(cfg), khome, standby=True) == 0
    assert spawner.started == []


def test_r4_the_activation_is_written_private_and_removed_by_deactivate(tmp_path, khome):
    cfg = str(tmp_path / "worker.toml")
    path = worker_keeper.activation_file("worker", **at(khome))
    assert not path.exists()
    worker_keeper.activate("worker", cfg, **at(khome))
    assert path.is_file() and worker_keeper.is_active("worker", cfg, **at(khome))
    if sys.platform != "win32":
        assert os.stat(path).st_mode & 0o077 == 0
    assert not worker_keeper.is_active("serve", cfg, **at(khome))  # 역할마다 따로다
    worker_keeper.deactivate("worker", **at(khome))
    assert not path.exists() and not worker_keeper.is_active("worker", cfg, **at(khome))
    worker_keeper.deactivate("worker", **at(khome))  # 없어도 조용하다


def test_r4_an_activation_that_cannot_be_read_does_not_count(tmp_path, khome):
    cfg = str(tmp_path / "server.toml")
    path = worker_keeper.activation_file("serve", **at(khome))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.mkdir()  # 읽을 수 없는 꼴
    assert not worker_keeper.is_active("serve", cfg, **at(khome))


# ── 이미 등록된 대기 작업과 보통 작업은 서로의 쌍둥이다(R7) ──────────────────────────


def test_r7_a_standby_task_and_its_plain_twin_are_recognised_as_the_same_keeper():
    standby = core.task_facts(standby_xml(standby=True))
    plain = core.task_facts(standby_xml(standby=False))
    assert elevated.keeper_twins(standby, plain, lambda name: name)
    assert elevated.keeper_twins(plain, standby, lambda name: name)


def test_r7_a_task_of_another_config_or_role_is_not_a_twin():
    standby = core.task_facts(standby_xml(standby=True))
    other = core.task_facts(standby_xml(config=r"C:\cfg\elsewhere.toml", standby=False))
    worker = core.task_facts(standby_xml(role="worker", config=SERVER_CFG, standby=False))
    assert not elevated.keeper_twins(standby, other, lambda name: name)
    assert not elevated.keeper_twins(standby, worker, lambda name: name)
    assert not elevated.keeper_twins(
        standby, standby, lambda name: name
    )  # 같은 꼴은 쌍둥이가 아니다


def test_r1_a_plain_keeper_of_a_role_the_computer_left_starts_nothing(tmp_path, khome):
    cfg = tmp_path / "worker.toml"
    cfg.write_text("server = 'http://old'" + chr(10), encoding="utf-8")
    worker_keeper.leave("worker", str(cfg), **at(khome))
    spawner = Spawner(Clock(), [(0.0, 0)])
    assert keep(tmp_path, spawner, str(cfg), khome, role="worker") == 0
    assert spawner.started == []  # 새 메인이 된 컴퓨터의 옛 워커는 부팅 때 다시 뜨지 않는다


def test_r1_a_left_role_comes_back_only_by_an_explicit_role_change(tmp_path, khome):
    """3라운드 X4: 설정 파일이 바뀌었다는 것만으로는 돌아오지 않는다 — 설치가 역할을 새로 쓰거나
    교체가 켤 때만이다."""
    cfg = tmp_path / "worker.toml"
    cfg.write_text("server = 'http://old'" + chr(10), encoding="utf-8")
    worker_keeper.leave("worker", str(cfg), **at(khome))
    assert worker_keeper.is_left("worker", str(cfg), **at(khome))
    cfg.write_text("server = 'http://new-coordinator'" + chr(10), encoding="utf-8")
    assert worker_keeper.is_left("worker", str(cfg), **at(khome))  # 시각이 바뀐 것은 역할이 아니다
    spawner = Spawner(Clock(), [(0.0, 0)])
    assert keep(tmp_path, spawner, str(cfg), khome, role="worker") == 0
    assert spawner.started == []
    worker_keeper.clear_left("worker", **at(khome))  # 설치가 워커 역할을 새로 쓴다
    assert not worker_keeper.is_left("worker", str(cfg), **at(khome))
    assert keep(tmp_path, spawner, str(cfg), khome, role="worker") == 0
    assert len(spawner.started) == 1
    worker_keeper.leave("worker", str(cfg), **at(khome))
    worker_keeper.activate("worker", str(cfg), **at(khome))  # 켜면 떠났다는 표시를 거둔다
    assert not worker_keeper.is_left("worker", str(cfg), **at(khome))


def test_x4_an_unreadable_or_unknown_left_mark_counts_as_left(tmp_path, khome):
    cfg = str(tmp_path / "worker.toml")
    mark = worker_keeper._left_file("worker", **at(khome))
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.mkdir()  # 읽을 수 없는 꼴
    assert worker_keeper.is_left("worker", cfg, **at(khome))
    mark.rmdir()
    mark.write_text("not json", encoding="utf-8")
    assert worker_keeper.is_left("worker", cfg, **at(khome))
    mark.write_text("[1]", encoding="utf-8")
    assert worker_keeper.is_left("worker", cfg, **at(khome))
    mark.unlink()
    assert not worker_keeper.is_left("worker", cfg, **at(khome))  # 표시가 없으면 떠나지 않았다


def test_x4_a_keeper_checks_again_before_every_respawn(tmp_path, khome):
    cfg = tmp_path / "worker.toml"
    cfg.write_text("server = 'http://x'" + chr(10), encoding="utf-8")
    spawner = Spawner(Clock(), [(1.0, 1), (1.0, 1), (1.0, 1)])
    clock = spawner.clock
    real_sleep = clock.sleep

    def sleep_then_leave(seconds):
        real_sleep(seconds)
        worker_keeper.leave("worker", str(cfg), **at(khome))  # 기다리는 사이 이 컴퓨터가 떠났다

    assert (
        worker_keeper.run(
            str(cfg),
            role="worker",
            environ=khome,
            spawn=spawner,
            clock=clock,
            sleep=sleep_then_leave,
            python="py",
        )
        == 0
    )
    assert len(spawner.started) == 1  # 두 번째로 띄우지 않았다


def test_x4_a_standby_keeper_deactivated_during_the_wait_does_not_respawn(tmp_path, khome):
    cfg = tmp_path / "server.toml"
    cfg.write_text("[server]" + chr(10), encoding="utf-8")
    worker_keeper.activate("serve", str(cfg), **at(khome))
    spawner = Spawner(Clock(), [(1.0, 1), (1.0, 1)])
    real_sleep = spawner.clock.sleep

    def sleep_then_deactivate(seconds):
        real_sleep(seconds)
        worker_keeper.deactivate("serve", **at(khome))

    assert (
        worker_keeper.run(
            str(cfg),
            role="serve",
            environ=khome,
            spawn=spawner,
            clock=spawner.clock,
            sleep=sleep_then_deactivate,
            python="py",
            standby=True,
        )
        == 0
    )
    assert len(spawner.started) == 1


# ── R5: 준비됐다는 것은 PR7 의 비교가 같다고 본다는 뜻이다 ──────────────────────────────

from remote_ci_monitor import install  # noqa: E402
from test_m17_pr7_setup import SID  # noqa: E402
from test_m17_pr8_round1_prepare import FakeTasks, forbidden, prepared_xml  # noqa: E402,F401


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
            rcm_python=lambda command: (
                True
            ),  # 옆에 rcm.exe 가 있는 다른 파이썬도 「rcm 의」로 읽는다
            pythonw=lambda: PYTHONW,
            system_folder=lambda: r"C:\Windows\System32",
            sleep=lambda seconds: None,
            elevate=forbidden,
            run_elevated=forbidden,
        ),
    )
    return fake


def retell(raw: bytes, old: str, new: str) -> bytes:
    text = raw.decode("utf-16")
    assert old in text, old
    return b"\xff\xfe" + text.replace(old, new, 1).replace("\ufeff", "").encode("utf-16-le")


@pytest.mark.parametrize(
    ("change", "word"),
    [
        (lambda raw: retell(raw, PYTHONW, r"C:\Other\venv\Scripts\pythonw.exe"), "program"),
        (lambda raw: retell(raw, "</Settings>", "<Enabled>false</Enabled></Settings>"), "settings"),
        (
            lambda raw: retell(
                raw, "</Actions>", "<Exec><Command>calc.exe</Command></Exec></Actions>"
            ),
            "actions",
        ),
        (lambda raw: retell(raw, "LeastPrivilege", "HighestAvailable"), "rights"),
        (lambda raw: retell(raw, "S4U", "InteractiveToken"), "logon"),
        (
            lambda raw: retell(
                raw, "<Arguments>", r"<WorkingDirectory>C:\x</WorkingDirectory><Arguments>"
            ),
            "directory",
        ),
        (
            lambda raw: retell(
                raw,
                "<MultipleInstancesPolicy>IgnoreNew",
                "<AllowStartOnDemand>false</AllowStartOnDemand><MultipleInstancesPolicy>IgnoreNew",
            ),
            "settings",
        ),
        (
            lambda raw: retell(
                raw,
                "</Triggers>",
                "<LogonTrigger><Enabled>true</Enabled></LogonTrigger></Triggers>",
            ),
            "triggers",
        ),
    ],
)
def test_r5_a_task_that_is_not_what_rcm_registers_is_not_prepared(tasks, tmp_path, change, word):
    cfg = tmp_path / "server.toml"
    raw = prepared_xml(cfg)
    assert install.prepared_task_problem(SERVER, role="serve", config=cfg) is not None  # 등록 전
    tasks.tasks[SERVER] = raw
    assert install.prepared_task_problem(SERVER, role="serve", config=cfg) is None  # 대조
    tasks.tasks[SERVER] = change(raw)
    why = install.prepared_task_problem(SERVER, role="serve", config=cfg)
    assert why is not None and word in why, why


def test_r5_without_a_known_python_nothing_is_called_prepared(tasks, tmp_path, monkeypatch):
    cfg = tmp_path / "server.toml"
    tasks.tasks[SERVER] = prepared_xml(cfg)
    monkeypatch.setattr(install.SYSTEM, "pythonw", lambda: None)
    why = install.prepared_task_problem(SERVER, role="serve", config=cfg)
    assert why is not None and "pythonw" in why


# ── R6: 방화벽 규칙은 지금 있는 것을 읽어 본다 ─────────────────────────────────────────

from test_m17_pr7_elevated import expected_rule, seed  # noqa: E402


def two_rules(pd, sec, port=9100):
    seed(
        pd,
        sec,
        {
            "firewall": {
                "rules": [
                    {"name": f"rcm-tcp-{port}", "state": "created"},
                    {"name": "rcm-mdns", "state": "created"},
                ]
            }
        },
    )
    return {name: expected_rule(name) for name in (f"rcm-tcp-{port}", "rcm-mdns")}


def reader(rules):
    return lambda name: dict(rules[name]) if name in rules else None


def test_r6_a_port_whose_rules_are_there_as_rcm_made_them_is_prepared(pd, sec):
    rules = two_rules(pd, sec)
    assert install.prepared_ports_live(pd.env, read_rule=reader(rules)) == [9100]


@pytest.mark.parametrize(
    "spoil",
    [
        lambda rules: rules.pop("rcm-tcp-9100"),  # 규칙을 밖에서 지웠다
        lambda rules: rules.pop("rcm-mdns"),
        lambda rules: rules["rcm-tcp-9100"].update(enabled="False"),
        lambda rules: rules["rcm-tcp-9100"].update(profile="Public"),  # 허용 프로필이 바뀌었다
        lambda rules: rules["rcm-tcp-9100"].update(local_port="9101"),
        lambda rules: rules["rcm-mdns"].update(action="Block"),
    ],
)
def test_r6_a_rule_removed_or_changed_behind_rcms_back_makes_the_port_unprepared(pd, sec, spoil):
    rules = two_rules(pd, sec)
    spoil(rules)
    with pytest.raises(OSError, match="firewall rule"):
        install.prepared_ports_live(pd.env, read_rule=reader(rules))


def test_r6_a_rule_that_cannot_be_read_is_not_ready(pd, sec):
    two_rules(pd, sec)

    def broken(name):
        raise OSError("the firewall did not answer")

    with pytest.raises(OSError, match="did not answer"):
        install.prepared_ports_live(pd.env, read_rule=broken)


def test_r6_only_the_ports_with_live_rules_are_listed(pd, sec):
    seed(
        pd,
        sec,
        {
            "firewall": {
                "rules": [
                    {"name": "rcm-tcp-9100", "state": "created"},
                    {"name": "rcm-tcp-9101", "state": "created"},
                    {"name": "rcm-mdns", "state": "created"},
                ]
            }
        },
    )
    rules = {n: expected_rule(n) for n in ("rcm-tcp-9100", "rcm-tcp-9101", "rcm-mdns")}
    del rules["rcm-tcp-9100"]
    assert install.prepared_ports_live(pd.env, read_rule=reader(rules)) == [9101]


# ── R7: --prepare 도 설정 잠금을 쥐고, 준비한 뒤의 보통 설치가 그 작업을 거절하지 않는다 ─────────

from remote_ci_monitor import setup as rcm_setup  # noqa: E402
from test_m17_pr7_round6_setup import Locks, locks  # noqa: E402,F401
from test_m17_pr7_setup import LABEL, PORT, Win, home, no_commands  # noqa: E402,F401


def prepare_argv(win, which="main") -> list[str]:
    cfg = win.config if which == "main" else win.config.with_name("worker.toml")
    argv = ["--prepare", which, "--config", str(cfg), "--yes"]
    return [*argv, "--port", str(PORT)] if which == "main" else argv


def test_r7_prepare_holds_the_config_lock_through_the_administrator_wait(
    home, tmp_path, locks, no_commands
):
    seen: list[bool] = []

    def watching(req):
        seen.append(str(win.config) in locks.held)
        return elevated.Outcome(0, ["prepared"], ["prepared"])

    win = Win(tmp_path, outcome=watching)
    args = rcm_setup.build_parser().parse_args(prepare_argv(win))
    assert rcm_setup.run(args, win.world) == 0
    assert seen == [True], "the lock was not held while the administrator step ran"
    assert locks.log[0][:2] == ("take", True) and locks.log[-1] == ("release",)
    assert not locks.held


def test_r7_a_second_setup_that_finds_the_lock_taken_is_refused_not_queued(
    home, tmp_path, locks, no_commands
):
    win = Win(tmp_path)
    locks.held.add(str(win.config))
    args = rcm_setup.build_parser().parse_args(prepare_argv(win))
    assert rcm_setup.run(args, win.world) == 1
    assert "another setup is running" in win.text and win.requests == []


def test_r7_a_normal_server_setup_accepts_the_standby_task_prepare_left_behind(
    home, tmp_path, no_commands
):
    config = Win(tmp_path).config
    standby = core.task_xml(
        command=PYTHONW,
        arguments=core.keeper_arguments(config, "serve", standby=True),
        user=SID,
        label=LABEL,
        role="server",
    )
    win = Win(tmp_path, xml=standby)
    assert win.setup("coordinator") == 0, win.text
    assert "differ" not in win.text
    (req,) = win.requests
    assert [t.label for t in req.tasks] == [LABEL]  # 보통 작업으로 바꿔 등록하라고 요청한다


def test_r7_a_foreign_task_of_that_name_is_still_refused_by_the_precheck(
    home, tmp_path, no_commands
):
    config = Win(tmp_path).config
    foreign = core.task_xml(
        command=r"C:\Evil\pythonw.exe",
        arguments=core.keeper_arguments(config, "serve", standby=True),
        user=SID,
        label=LABEL,
        role="server",
    )
    win = Win(tmp_path, xml=foreign)
    assert win.setup("coordinator") == 1
    assert "differ" in win.text and win.requests == []


def test_r7_the_elevated_step_replaces_a_standby_server_task_with_the_plain_one(pd, sec):
    world = FakeWorld()
    world.tasks[SERVER] = standby_xml(standby=True)
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 0, out.lines
    facts = core.task_facts(world.tasks[SERVER])
    assert core.keeper_line(facts.arguments) == core.KeeperLine("serve", False, SERVER_CFG)
    assert [c[:2] for c in world.calls if c[0] == "task_create"] == [("task_create", SERVER)]


def test_r7_a_standby_task_of_another_account_is_not_replaced_by_the_elevated_step(pd, sec):
    world = FakeWorld()
    other = core.task_xml(
        command=PYTHONW,
        arguments=core.keeper_arguments(SERVER_CFG, "serve", standby=True),
        user="S-1-5-21-9-9-9-9",
        label=SERVER,
        role="server",
    )
    world.tasks[SERVER] = other
    out = go(pd, world, request(tasks=(spec(),)))
    assert out.code == 1 and world.tasks[SERVER] == other
    assert [c for c in world.calls if c[0] == "task_create"] == []


def test_x4_setup_writing_the_worker_role_clears_the_left_mark(tmp_path, khome, monkeypatch):
    """설치가 워커 역할을 새로 쓰면(승격된 단계가 0 으로 끝나면) 떠났다는 표시를 거둔다."""
    from types import SimpleNamespace

    from remote_ci_monitor import setup as rcm_setup

    cfg = str(tmp_path / "worker.toml")
    worker_keeper.leave("worker", cfg, **at(khome))
    monkeypatch.setenv("USERPROFILE", khome["USERPROFILE"])
    monkeypatch.setenv("HOME", khome["HOME"])
    for name in ("XDG_STATE_HOME", "XDG_CONFIG_HOME", "LOCALAPPDATA", "APPDATA"):
        monkeypatch.delenv(name, raising=False)
    outcome = SimpleNamespace(code=0, lines=[], networks=None)
    job = SimpleNamespace(request=SimpleNamespace(revert=False, keep_all=False), outcome=None)
    plan = SimpleNamespace(boot=job, role="worker", warnings=[], warn_after=[], warn_after_for={})
    world = SimpleNamespace(elevate=lambda request: outcome)
    rcm_setup._apply_boot(plan, world, [])
    assert not worker_keeper.is_left("worker", cfg, **at(khome))
    assert plan.warnings == []
