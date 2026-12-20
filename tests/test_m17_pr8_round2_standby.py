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
def home(tmp_path):
    folder = tmp_path / "home"
    folder.mkdir()
    return {"USERPROFILE": str(folder), "HOME": str(folder)}


def at(home) -> dict:
    """활성 표시 함수에 넘길 자리 — 환경과 홈이 같은 임시 폴더를 가리킨다."""
    return {"environ": home, "home": Path(home["USERPROFILE"])}


def keep(tmp_path, spawner, config, home, role="serve", **kw) -> int:
    return worker_keeper.run(
        config,
        role=role,
        environ=home,
        spawn=spawner,
        clock=spawner.clock,
        sleep=spawner.clock.sleep,
        python="py",
        **kw,
    )


@pytest.mark.parametrize("role", ["worker", "serve"])
def test_r4_a_standby_keeper_whose_config_is_there_but_is_not_activated_starts_nothing(
    tmp_path, home, role
):
    cfg = tmp_path / "server.toml"
    cfg.write_text("[server]\n", encoding="utf-8")  # 옛 설치가 남긴 낡은 설정
    spawner = Spawner(Clock(), [(0.0, 0)])
    assert keep(tmp_path, spawner, str(cfg), home, role=role, standby=True) == 0
    assert spawner.started == []


def test_r4_an_activated_standby_keeper_runs_like_a_plain_one(tmp_path, home):
    cfg = tmp_path / "server.toml"
    cfg.write_text("[server]\n", encoding="utf-8")
    worker_keeper.activate("serve", str(cfg), **at(home))
    spawner = Spawner(Clock(), [(0.0, 0)])
    assert keep(tmp_path, spawner, str(cfg), home, standby=True) == 0
    assert [a[3] for a in spawner.argv] == ["serve"]


def test_r4_an_activation_for_another_config_or_role_does_not_turn_this_one_on(tmp_path, home):
    cfg = tmp_path / "server.toml"
    cfg.write_text("[server]\n", encoding="utf-8")
    worker_keeper.activate("serve", str(tmp_path / "other.toml"), **at(home))
    worker_keeper.activate("worker", str(cfg), **at(home))
    spawner = Spawner(Clock(), [(0.0, 0)])
    assert keep(tmp_path, spawner, str(cfg), home, standby=True) == 0
    assert spawner.started == []


def test_r4_the_activation_is_written_private_and_removed_by_deactivate(tmp_path, home):
    cfg = str(tmp_path / "worker.toml")
    path = worker_keeper.activation_file("worker", **at(home))
    assert not path.exists()
    worker_keeper.activate("worker", cfg, **at(home))
    assert path.is_file() and worker_keeper.is_active("worker", cfg, **at(home))
    if sys.platform != "win32":
        assert os.stat(path).st_mode & 0o077 == 0
    assert not worker_keeper.is_active("serve", cfg, **at(home))  # 역할마다 따로다
    worker_keeper.deactivate("worker", **at(home))
    assert not path.exists() and not worker_keeper.is_active("worker", cfg, **at(home))
    worker_keeper.deactivate("worker", **at(home))  # 없어도 조용하다


def test_r4_an_activation_that_cannot_be_read_does_not_count(tmp_path, home):
    cfg = str(tmp_path / "server.toml")
    path = worker_keeper.activation_file("serve", **at(home))
    path.parent.mkdir(parents=True, exist_ok=True)
    path.mkdir()  # 읽을 수 없는 꼴
    assert not worker_keeper.is_active("serve", cfg, **at(home))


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
