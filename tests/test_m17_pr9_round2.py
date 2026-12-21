"""M17 PR9b — 검증 1라운드 고침(P2-2). 시험 이름은 검토 항목 번호와 WM 행을 단다
(`test_r2_h16_…_wm56`). 진짜 `task_differences` · 진짜 승격 단계 위에서 도는 시험만 둔다 —
바깥(작업 스케줄러 · 방화벽)만 PR7 의 가짜다.
"""

from __future__ import annotations

import os

import pytest

from m17_pr7_support import make_pd, make_sec
from remote_ci_monitor.core import setup as core
from test_m17_pr7_elevated import FakeWorld, go, request, spec, the_task_xml

SERVER = "com.remote-ci-monitor.server"
ROOT = r"C:\Users\me\AppData\Local\Programs\rcm"
OLD_VENV = ROOT + r"\venv\Scripts\pythonw.exe"
OLD_VERSIONED = ROOT + r"\versions\1.0.0\venv\Scripts\pythonw.exe"
ARGS = (
    "-m",
    "remote_ci_monitor.worker_keeper",
    "--role",
    "serve",
    "--config",
    r"C:\cfg\server.toml",
)


@pytest.fixture
def sec(monkeypatch):
    return make_sec(monkeypatch)


@pytest.fixture
def pd(tmp_path, sec):
    return make_pd(tmp_path)


@pytest.mark.parametrize("command", [OLD_VENV, OLD_VERSIONED], ids=["flat venv", "versioned venv"])
def test_r2_h16_a_task_that_differs_only_in_the_program_under_rcms_tree_is_replaced_wm56(
    pd, command
):
    world = FakeWorld()
    world.tasks[SERVER] = the_task_xml(command=command)
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert out.code == 0, out.lines
    assert core.task_facts(world.tasks[SERVER]).command == spec().command


def test_r2_h16_a_task_that_differs_only_in_the_arguments_is_not_replaced_wm56(pd):
    world = FakeWorld()
    other = (*ARGS[:5], r"C:\old\s.toml")
    world.tasks[SERVER] = the_task_xml(command=OLD_VENV, arguments=other)
    out = go(pd, world, request(tasks=(spec(command=OLD_VENV, replace=True),)))
    assert out.code == 1 and not world.ops("task_create"), out.lines


def test_r2_h16_a_program_outside_rcms_tree_is_not_replaced_wm56(pd):
    world = FakeWorld()
    world.tasks[SERVER] = the_task_xml(command=r"C:\Users\me\AppData\Local\Temp\rcm\pythonw.exe")
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert out.code == 1 and not world.ops("task_create"), out.lines


def test_r2_h16_both_changed_program_and_arguments_is_not_replaced_wm56(pd):
    world = FakeWorld()
    other = (*ARGS[:5], r"C:\old\s.toml")
    world.tasks[SERVER] = the_task_xml(command=OLD_VENV, arguments=other)
    out = go(pd, world, request(tasks=(spec(replace=True),)))
    assert out.code == 1 and not world.ops("task_create"), out.lines


# ── 업그레이드(B3 H10 · B4 H11) ──────────────────────────────────────────────

from m17_pr9_support import Crash  # noqa: E402
from remote_ci_monitor import win_upgrade  # noqa: E402
from remote_ci_monitor.core import install as ci  # noqa: E402
from test_m17_pr9_upgrade import NEW, OLD, Fake  # noqa: E402


def pool(queue, **extra):
    """코디네이터가 `pool_json` 으로 내는 풀 한 칸의 꼴(`core/status.py`)."""
    row = {"queue": queue, "queue_error": None, "scheduled": [], "scheduled_error": None}
    row.update(extra)
    return row


class Real(Fake):
    """`status()` 가 진짜 문서 꼴을 돌려준다 — 시험이 `docs` 에 차례로 놓는다."""

    def __init__(self) -> None:
        super().__init__()
        self.docs: list[dict] = []

    def sleep(self, seconds: float) -> None:
        super().sleep(seconds)
        assert self.count("sleep") < 40, "waited for ever on a status that never changes"

    def status(self, secret: str):
        self.hit("status")
        doc = self.docs.pop(0) if len(self.docs) > 1 else self.docs[0]
        self.note("status")
        doc.setdefault("server", {})["paused"] = (
            None if self.paused_by is None else {"by": self.paused_by}
        )
        return doc


@pytest.mark.parametrize(
    "doc",
    [
        {"pools": [pool(None, queue_error="database is locked")]},
        {"pools": [pool(None)]},
        {"pools": [pool([{"state": "running"}], queue_error="partial")]},
        {"pools": [{"scheduled": []}]},
        {"pools": None},
        {},
        {"pools": [pool([{"id": 4}])]},
        {"pools": [pool("running")]},
        {"pools": ["x"]},
    ],
    ids=[
        "null queue with error",
        "null queue",
        "error beside a queue",
        "no queue key",
        "pools null",
        "no pools",
        "row without a state",
        "queue is a string",
        "pool is a string",
    ],
)
def test_r2_h10_a_status_that_does_not_show_the_whole_queue_never_ends_the_task_wm187(doc):
    world = Real()
    world.docs = [doc]
    res = win_upgrade.run(world, from_=OLD, to=NEW)
    assert res.code == ci.EXIT_FAILED, res.lines
    assert world.count("end") == 0 and world.count("switch") == 0
    assert world.paused_by is None  # 큐는 돌려주었다


def test_r2_h10_a_running_irreversible_job_and_a_null_queue_are_both_waited_for_wm187():
    world = Real()
    running = {"id": 9, "state": "running", "irreversible": True, "reason": "running"}
    world.docs = [
        {"pools": [pool([running])]},  # 멈출 때
        {"pools": [pool([running])]},
        {"pools": [pool([running])]},
        {"pools": [pool([])]},
    ]
    res = win_upgrade.run(world, from_=OLD, to=NEW)
    assert res.code == 0, res.lines
    assert world.count("sleep") == 2 and world.index("end") > world.index("sleep")


# ── H11: 멈추는 걸음에서 죽은 뒤 다시 실행 ───────────────────────────────────


def test_r2_h11_a_stopping_resume_with_the_old_service_still_up_drains_again_wm57():
    world = Real()
    world.docs = [{"pools": [pool([])]}]
    world.crash_at = "before-end"
    with pytest.raises(Crash):
        win_upgrade.run(world, from_=OLD, to=NEW)
    assert world.journal is not None and world.journal.stage == "stopping" and world.up
    world.paused_by = None  # 운영자가 큐를 풀었고
    running = {"id": 3, "state": "running"}
    world.docs = [  # 새 잡이 돈다
        {"pools": [pool([running])]},
        {"pools": [pool([running])]},
        {"pools": [pool([])]},
    ]
    world.events.clear()
    res = win_upgrade.run(world, from_=OLD, to=NEW)
    assert res.code == 0, res.lines
    assert world.count("pause") >= 1, world.events
    assert world.index("pause") < world.index("end")
    assert world.count("sleep") >= 1 and world.index("end") > world.index("sleep")


def test_r2_h11_a_stopping_resume_that_cannot_tell_if_the_service_runs_refuses_wm57():
    world = Real()
    world.docs = [{"pools": [pool([])]}]
    world.crash_at = "before-end"
    with pytest.raises(Crash):
        win_upgrade.run(world, from_=OLD, to=NEW)
    world.service_unknown = True
    world.events.clear()
    res = win_upgrade.run(world, from_=OLD, to=NEW)
    assert res.code == ci.EXIT_FAILED
    assert world.count("end") == 0 and world.count("switch") == 0
    assert world.journal is not None and world.journal.stage == "stopping"


# ── B2 H9: 메인의 업그레이드가 진짜 어댑터로 새 판을 띄운다 ────────────────────


from m17_pr7_support import ME  # noqa: E402
from remote_ci_monitor import elevated, paths, win_installer, win_installer_real, winapi  # noqa: E402


@pytest.fixture
def iw(tmp_path, monkeypatch):
    """진짜 `InstallerWorld` — 바깥(UAC · 사용자 SID)만 가짜다. 승격 요청은 `launched` 에 쌓인다"""
    local = tmp_path / "local"
    (local / "Programs" / "rcm").mkdir(parents=True)
    cfg = tmp_path / "cfg"
    cfg.mkdir()
    (cfg / "server.toml").write_text("[server]\nport = 8787\nbind = '0.0.0.0'\n", encoding="utf-8")
    for key in ("HOME", "USERPROFILE"):
        monkeypatch.setenv(key, str(tmp_path / "home"))
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    monkeypatch.setattr(winapi, "user_sid", lambda: ME)
    monkeypatch.setattr(paths, "config_dir", lambda **kw: cfg)
    world = win_installer_real.InstallerWorld(win_installer.Args(role="coordinator"))
    world.role = "coordinator"
    world.launched = []

    def launch(req):
        world.launched.append(req)
        return elevated.Outcome(0, ["done"])

    monkeypatch.setattr(world, "_launch", launch)
    world.said = []
    monkeypatch.setattr(world, "say", world.said.append)
    return world


def _plan_request(world):
    facts = world.facts("coordinator")
    return elevated.Request(run_id="a" * 32, user_sid=ME, tasks=facts.tasks, move=facts.move)


def test_r2_h9_the_coordinator_upgrade_starts_the_new_version_through_one_direct_request_wm56(iw):
    up = win_installer_real.UpgradeWorld(iw, _plan_request(iw), "1.0.0", "1.1.0")
    assert up.start_version("1.1.0") is True
    (req,) = iw.launched
    (task,) = req.tasks
    assert task.label == win_installer_real.LABELS["server"] and task.replace is True
    assert task.command.endswith(r"versions\1.1.0\venv\Scripts\pythonw.exe".replace("\\", os_sep()))
    assert task.arguments[:4] == ("-m", "remote_ci_monitor.worker_keeper", "--role", "serve")
    if os.name == "nt":  # 경로의 꼴 검사는 Windows 경로에서만 뜻이 있다
        assert elevated.problem(req) is None


def os_sep() -> str:
    import os

    return os.sep


def test_r2_h9_the_rollback_request_carries_the_old_task_wm58(iw):
    up = win_installer_real.UpgradeWorld(iw, _plan_request(iw), "1.0.0", "1.1.0")
    assert up.start_version("1.0.0") is True
    (req,) = iw.launched
    (task,) = req.tasks
    assert os_sep().join(("versions", "1.0.0", "venv")) in task.command and task.replace


def test_r2_h9_an_elevation_that_fails_is_reported_even_after_an_earlier_child_succeeded_wm56(iw):
    outcomes = iter([elevated.Outcome(0, ["first"]), elevated.Outcome(1, ["refused"])])
    iw.launched = []
    iw._launch = lambda req: next(outcomes)  # noqa: SLF001
    up = win_installer_real.UpgradeWorld(iw, _plan_request(iw), "1.0.0", "1.1.0")
    assert up.start_version("1.1.0") is True
    assert up.start_version("1.0.0") is False


def test_r2_h9_a_fresh_coordinator_install_still_goes_through_rcm_setup_wm54(iw, monkeypatch):
    seen = {}

    def fake_run(args, world):
        seen["argv"] = (args.role, args.yes, args.bind)
        return 0

    monkeypatch.setattr(win_installer_real.rcm_setup, "run", fake_run)
    out = iw.elevate(elevated.Request(run_id="a" * 32, user_sid=ME))
    assert seen["argv"][0] == "coordinator" and seen["argv"][1] is False
    assert out.code == 0


def test_r2_h9_a_setup_that_fails_before_the_elevated_step_is_a_failure_wm54(iw, monkeypatch):
    monkeypatch.setattr(win_installer_real.rcm_setup, "run", lambda args, world: 2)
    out = iw.elevate(elevated.Request(run_id="a" * 32, user_sid=ME))
    assert out.code == 2 and iw.launched == []


# ── D3 (owner 2026-12-21): 워커 설치는 메인이 될 준비도 같은 승격에 싣는다 ──────────────


def _worker_request(world):
    facts = world.facts("worker")
    layout = win_installer.Layout(version="1.1.0")
    summary = win_installer.Summary()
    world.ask = lambda prompt, default: False  # sshd 는 이 시험의 일이 아니다
    return win_installer._request(
        win_installer.Args(role="worker"), world, "worker", layout, facts, summary
    )


def test_r2_d3_a_worker_install_carries_the_standby_server_task_and_the_port_wm54(iw):
    from remote_ci_monitor import setup as rcm_setup

    iw.role = "worker"
    req = _worker_request(iw)
    if os.name == "nt":  # 경로의 꼴 검사는 Windows 경로에서만 뜻이 있다
        assert elevated.problem(req) is None
    (task,) = req.tasks
    assert task.label == win_installer_real.LABELS["worker"] and task.role == "worker"
    (standby,) = req.prepare
    assert standby.label == win_installer_real.LABELS["server"] and standby.role == "server"
    assert "--standby" in standby.arguments
    assert standby.replace is True  # 다시 깔면 프로그램만 바뀐 대기 작업을 바꾼다(R3 MED-R2-2)
    assert req.port == rcm_setup._default_port()


def test_r2_d3_a_worker_install_is_one_launch_wm54(iw):
    iw.role = "worker"
    req = _worker_request(iw)
    iw.elevate(req)
    assert len(iw.launched) == 1 and iw.launched[0] == req
