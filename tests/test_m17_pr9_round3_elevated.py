"""M17 PR9b — 검증 1라운드 고침 이어서(P2-3): 승격된 단계의 옮기기. 진짜 `_Run` · 진짜
`task_differences` · 진짜 폴더 위에서 돌고, 작업 스케줄러만 PR7 의 가짜다.
"""

# ruff: noqa: F811, F401

from __future__ import annotations

import contextlib
import os
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from m17_pr7_support import ME
from m17_pr9_support import make_link
from remote_ci_monitor import config_lock, elevated, win_real
from remote_ci_monitor.core import setup as core
from test_m17_pr7_elevated import go, request
from test_m17_pr9_elevated import (
    RCM_PYTHONW,
    WORKER,
    World,
    home,
    move_request,
    pd,
    sec,
    worker_xml,
)

NEW_PYTHONW = r"C:\Users\me\AppData\Local\Programs\rcm\versions\1.1.0\venv\Scripts\pythonw.exe"


# ── A3: 뿌리는 요청한 계정의 프로필이다 ──────────────────────────────────────


def test_r2_h3_a_move_whose_home_is_not_the_requesters_profile_stops_first_wm159(
    pd,
    home,
    tmp_path,
):
    base, local = home
    other = tmp_path / "Users" / "other"
    other.mkdir(parents=True)
    world = World()
    req = request(move=elevated.MoveSpec(str(other), str(other / "AppData" / "Local")))
    out = go(pd, world, req)
    assert out.code == 1 and any("profile" in line for line in out.lines)
    assert (base / ".config" / "rcm" / "worker.toml").exists()
    assert not world.ops("task_create")


def test_r2_h3_a_local_folder_that_is_not_under_that_profile_stops_first_wm159(
    pd,
    home,
    tmp_path,
):
    base, local = home
    elsewhere = tmp_path / "redirected"
    elsewhere.mkdir()
    out = go(pd, World(), request(move=elevated.MoveSpec(str(base), str(elsewhere))))
    assert out.code == 1 and any("AppData" in line for line in out.lines)
    assert not (elsewhere / "rcm").exists()


# ── A4: 진짜 `task_differences` 로 견준다 ────────────────────────────────────


def test_r2_h15_a_task_with_a_program_outside_rcms_tree_stops_the_move_untouched_wm118(
    pd,
    home,
):
    base, local = home
    world = World()
    other = worker_xml(base / ".config" / "rcm" / "worker.toml", command=r"C:\Windows\cmd.exe")
    world.tasks[WORKER] = other
    out = go(pd, world, move_request(home))
    assert out.code == 1 and any("not what rcm registered" in line for line in out.lines)
    assert world.tasks[WORKER] == other
    assert (base / ".config" / "rcm" / "worker.toml").exists()


def test_r2_h15_a_task_for_another_account_stops_the_move_untouched_wm118(pd, home):
    base, local = home
    world = World()
    other = worker_xml(base / ".config" / "rcm" / "worker.toml", user="S-1-5-21-9-9-9-2002")
    world.tasks[WORKER] = other
    out = go(pd, world, move_request(home))
    assert out.code == 1 and world.tasks[WORKER] == other and not world.ops("task_end")


def test_r2_h15_a_task_with_an_extra_action_stops_the_move_untouched_wm118(pd, home):
    base, local = home
    world = World()
    xml = worker_xml(base / ".config" / "rcm" / "worker.toml").decode("utf-16")
    marker = "</Actions>"
    assert marker in xml
    xml = xml.replace(
        marker, "<Exec><Command>C:\\Windows\\System32\\calc.exe</Command></Exec></Actions>"
    )
    world.tasks[WORKER] = xml.encode("utf-16")
    out = go(pd, world, move_request(home))
    assert out.code == 1, out.lines
    assert world.tasks[WORKER] == xml.encode("utf-16") and not world.ops("task_end")


def test_r2_h15_the_expected_task_passes_the_check_and_is_enabled_again_wm118(pd, home):
    base, local = home
    world = World()
    world.tasks[WORKER] = worker_xml(base / ".config" / "rcm" / "worker.toml")
    world.states[WORKER] = "Running"
    out = go(pd, world, move_request(home))
    assert out.code == 0, out.lines
    assert "the move's end" in out.finished


# ── C1: 옮기기와 같은 요청의 작업 바꾸기가 새 설정을 가리킨다 ────────────────


def test_r2_med4_a_move_and_a_task_replace_in_one_request_end_on_the_new_config_wm118(
    pd,
    home,
):
    base, local = home
    new_config = local / "rcm" / "config" / "worker.toml"
    world = World()
    world.tasks[WORKER] = worker_xml(base / ".config" / "rcm" / "worker.toml")
    world.states[WORKER] = "Running"
    spec = elevated.TaskSpec(
        label=WORKER,
        role="worker",
        user=ME,
        command=NEW_PYTHONW,
        arguments=tuple(core.keeper_arguments(str(new_config), "worker")),
        replace=True,
    )
    out = go(pd, world, move_request(home, tasks=(spec,)))
    assert out.code == 0, out.lines
    facts = core.task_facts(world.tasks[WORKER])
    assert facts.command == NEW_PYTHONW and facts.arguments[-1] == str(new_config)
    assert dict(facts.settings).get("Enabled") != "false"  # 최종 등록이 켠다
    assert world.states[WORKER] == "Running"
    assert (new_config).exists()
    marker = local / "rcm" / ".moving.json"
    assert not marker.exists()
    calls = [c[0] for c in world.calls]
    last_create = max(i for i, c in enumerate(calls) if c == "task_create")
    first_run = min(i for i, c in enumerate(calls) if c == "task_run")
    assert first_run > last_create  # 옛 프로그램으로는 한 번도 시작하지 않았다


def test_r2_med4_a_failed_task_step_leaves_the_marker_and_the_task_off_wm118(pd, home):
    base, local = home
    new_config = local / "rcm" / "config" / "worker.toml"
    world = World()
    world.tasks[WORKER] = worker_xml(base / ".config" / "rcm" / "worker.toml")
    world.states[WORKER] = "Running"
    spec = elevated.TaskSpec(
        label=WORKER,
        role="worker",
        user=ME,
        command=NEW_PYTHONW,
        arguments=tuple(core.keeper_arguments(str(new_config), "worker")),
        replace=True,
    )
    world.fail["task_create"] = OSError(5, "denied")  # 다시 등록이 막혔다
    out = go(pd, world, move_request(home, tasks=(spec,)))
    assert out.code == 1
    assert (local / "rcm" / ".moving.json").exists()
    assert not world.ops("task_run")


# ── C3: 코디네이터만 있는 PC ─────────────────────────────────────────────────


def test_r2_f6_a_coordinator_only_pc_has_no_worker_lanes_and_is_idle_from_the_tree_wm172(
    tmp_path, monkeypatch
):
    base = tmp_path / "Users" / "me"
    (base / ".config" / "rcm").mkdir(parents=True)
    (base / ".config" / "rcm" / "server.toml").write_text(
        "[server]\nport = 1\n"
    )  # worker.toml 이 없다
    seen = []
    monkeypatch.setattr(win_real, "tree_idle", lambda world, label: seen.append(label) or "idle")
    monkeypatch.setattr(
        win_real, "main_idle", lambda *a, **k: pytest.fail("no worker config, nothing to ask")
    )

    class Tasks:
        def task_state(self, label):
            return "Running" if label.endswith(".server") else None

    run = SimpleNamespace(req=SimpleNamespace(move=elevated.MoveSpec(str(base), str(base))))
    world = elevated._MoveWorld(run, Tasks())
    assert world.idle() == ("idle", "idle")
    assert seen == ["com.remote-ci-monitor.server"]


def test_r2_f6_a_busy_tree_still_says_busy_on_a_coordinator_only_pc_wm172(tmp_path, monkeypatch):
    base = tmp_path / "me"
    base.mkdir()
    monkeypatch.setattr(win_real, "tree_idle", lambda world, label: "busy")

    class Tasks:
        def task_state(self, label):
            return "Running"

    run = SimpleNamespace(req=SimpleNamespace(move=elevated.MoveSpec(str(base), str(base))))
    assert elevated._MoveWorld(run, Tasks()).idle()[1] == "busy"


# ── C2 · C5: 진짜 잠금 어댑터 ────────────────────────────────────────────────


class Held:
    """잠금을 쥔 쪽의 대역 — 이 경로들은 이미 쥐고 있다. 나머지는 쥘 수 있다."""

    def __init__(self, *held: Path) -> None:
        self.held = {os.path.normcase(str(h)) for h in held}
        self.taken: list[Path] = []
        self.mine: set[str] = set()
        self.next = 100

    def try_lock(self, path):
        key = os.path.normcase(str(path))
        if key in self.held:
            return None
        if key in self.mine:  # 쥔 잠금을 다시 쥐려는 두 번째 손잡이는 실패한다(MED-R2-3)
            return None
        self.mine.add(key)
        self.taken.append(Path(path))
        self.next += 1
        return self.next

    def unlock(self, fd):
        self.taken.append(Path(f"unlocked-{fd}"))


def worker_tree(base: Path, *sessions: str) -> Path:
    cfg = base / ".config" / "rcm"
    cfg.mkdir(parents=True)
    (cfg / "worker.toml").write_text('server = "http://m:8787"\n')
    data = base / ".local" / "share" / "rcm-worker"
    for name in sessions:
        (data / "worker-sessions" / name).mkdir(parents=True)
        (data / "worker-sessions" / name / "lock").write_text("")
    data.mkdir(parents=True, exist_ok=True)
    return data


def test_r2_h13_a_live_python_session_lock_means_no_exclusion_wm131(tmp_path):
    data = worker_tree(tmp_path, "abc123")
    held = Held(data / "worker-sessions" / "abc123" / "lock")
    got = win_real.take_locks(
        tmp_path, tmp_path / "AppData" / "Local" / "rcm", try_lock=held.try_lock, unlock=held.unlock
    )
    assert got is None


def test_r2_h13_a_free_session_lock_is_taken_and_the_front_lock_too_wm131(tmp_path):
    worker_tree(tmp_path, "abc123")
    held = Held()
    got = win_real.take_locks(
        tmp_path, tmp_path / "AppData" / "Local" / "rcm", try_lock=held.try_lock, unlock=held.unlock
    )
    assert got is not None
    names = {p.name for p in held.taken} | {p.parent.name for p in held.taken}
    assert "lock" in names and "abc123" in names and "helper-handover.lock" in names
    got.release_data()
    got()


def test_r2_h14_a_handover_runner_holding_its_lock_means_no_exclusion_wm69(tmp_path):
    data = worker_tree(tmp_path)
    held = Held(data / "helper-handover.lock")
    got = win_real.take_locks(
        tmp_path, tmp_path / "AppData" / "Local" / "rcm", try_lock=held.try_lock, unlock=held.unlock
    )
    assert got is None


def test_r2_med3_the_data_folder_is_found_without_the_runtime_picker_wm188(tmp_path, monkeypatch):
    """옮기는 중(`moving` 표지)에는 런타임의 자리 고르기가 `Moving` 을 낸다 — 잠금은 그것을 지나지
    않고 설정의 `data_dir` 이나 기본 자리에서 데이터 폴더를 찾는다."""
    from remote_ci_monitor import paths

    monkeypatch.setattr(paths.winapi, "IS_WINDOWS", True)
    if sys.platform != "win32":
        # 이 시험이 보는 것은 데이터 폴더를 찾는 길이다. 가짜 `IS_WINDOWS` 아래의 설정 잠금은
        # Windows 의 `msvcrt` 를 부르는데 POSIX 에는 그 모듈이 없다 — 잠금은 건너뛰는 것으로 바꾼다
        @contextlib.contextmanager
        def no_config_lock(config, **kw):
            yield

        monkeypatch.setattr(config_lock, "hold", no_config_lock)
    local = tmp_path / "AppData" / "Local"
    (local / "rcm").mkdir(parents=True)
    (local / "rcm" / ".moving.json").write_text(
        '{"v":1,"phase":"moving","tasks":{},"names":["worker.toml"]}'
    )
    monkeypatch.setenv("LOCALAPPDATA", str(local))
    data = worker_tree(tmp_path, "s1")
    held = Held(data / "worker-sessions" / "s1" / "lock")
    got = win_real.take_locks(tmp_path, local / "rcm", try_lock=held.try_lock, unlock=held.unlock)
    assert got is None  # `Moving` 이 새어 나오지 않았고, 살아 있는 세션을 보았다


def test_r2_h13_the_config_lock_is_bounded_wm131(tmp_path, monkeypatch):
    worker_tree(tmp_path)
    clock = SimpleNamespace(t=0.0)

    def monotonic() -> float:
        clock.t += 20.0  # 부를 때마다 20 초가 간다 — 기다림이 한없지 않다
        return clock.t

    def always_held(config, *, stop, sleep, monotonic, **kw):
        looks = 0
        while not stop():  # 쥔 쪽이 놓지 않는다 — 부른 쪽의 시한이 기다림을 끊어야 한다
            looks += 1
            if looks > 20:
                pytest.fail("the wait for the configuration lock has no end")
        raise config_lock.Interrupted

    monkeypatch.setattr(config_lock, "hold", always_held)
    held = Held()
    assert (
        win_real.take_locks(
            tmp_path,
            tmp_path / "AppData" / "Local" / "rcm",
            try_lock=held.try_lock,
            unlock=held.unlock,
            monotonic=monotonic,
        )
        is None
    )


@pytest.mark.skipif(sys.platform != "win32", reason="real Windows lock")
def test_r2_h13_the_real_windows_lock_blocks_a_folder_rename_so_it_is_dropped_before_it_wm131(
    tmp_path,
):
    """Windows 는 안에 열린 파일이 있는 폴더를 옮기지 못한다(진짜 잠금으로 확인한다) — 그래서
    데이터 쪽 잠금은 폴더를 옮기기 직전에 놓는다."""
    from remote_ci_monitor import winfiles

    data = tmp_path / "data"
    (data / "inner").mkdir(parents=True)
    fd = winfiles.try_lock(data / "inner" / "lock")
    assert fd is not None
    with pytest.raises(OSError):
        os.rename(data, tmp_path / "moved")
    winfiles.unlock(fd)
    os.rename(data, tmp_path / "moved")
    assert (tmp_path / "moved" / "inner" / "lock").exists()
    assert make_link  # (링크 보조는 다른 시험이 쓴다)


# ── A13: 키를 받아 올 설정은 요청한 계정의 프로필 안의 worker.toml 이다 ──


@pytest.mark.parametrize("which", ["other-profile", "not-worker-toml", "dotdot"])
def test_r2_a13_the_elevated_fetch_reads_no_config_outside_the_requesters_profile_wm159(
    pd, home, which
):
    base, _local = home
    config = {
        "other-profile": str(base.parent / "other" / "AppData" / "Local" / "rcm" / "worker.toml"),
        "not-worker-toml": str(base / "AppData" / "Local" / "rcm" / "config" / "server.toml"),
        "dotdot": str(base / ".." / "other" / "worker.toml"),
    }[which]
    world = World()
    seen: list[str] = []
    world.fetch_main_key = lambda spec, profile=None: seen.append(spec.config)
    req = request(
        sshd=elevated.SshdSpec(user="me"),
        admin_key=elevated.AdminKeySpec(action="fetch", config=config),
    )
    out = go(pd, world, req)
    assert seen == []  # 사용자가 쓸 수 있는 설정을 열지 않았다
    assert any("--apply-ssh-key" in line for line in out.lines)
    assert world.keys.text is None


def test_r2_a13_a_config_inside_the_profile_is_read_with_the_profile_wm159(pd, home):
    base, local = home
    world = World()
    seen: list = []
    world.fetch_main_key = lambda spec, profile=None: seen.append((spec.config, profile))
    cfg = str(local / "rcm" / "config" / "worker.toml")
    req = request(
        sshd=elevated.SshdSpec(user="me"),
        admin_key=elevated.AdminKeySpec(action="fetch", config=cfg),
    )
    go(pd, world, req)
    assert seen == [(cfg, str(base))]


# ── G2: 방화벽 규칙은 포트에 묶이고, 올리기가 Python 경로를 바꿔도 그대로다 ──


def test_r2_g2_a_rule_made_for_the_old_python_survives_an_upgrade_to_a_new_one_wm108(pd, sec):
    from test_m17_pr7_elevated import FakeWorld, record, spec

    world = FakeWorld()
    old = r"C:\Users\me\AppData\Local\Programs\rcm\versions\1.1.0\venv\Scripts\pythonw.exe"
    new = r"C:\Users\me\AppData\Local\Programs\rcm\versions\1.2.0\venv\Scripts\pythonw.exe"
    first = go(pd, world, request(port=8787, tasks=(spec(command=old),)))
    assert first.code == 0, first.lines
    made = len(world.ops("firewall_new"))
    second = go(
        pd,
        world,
        request(
            port=8787,
            run_id="f" * 32,
            tasks=(spec(command=new, replace=True),),
        ),
    )
    assert second.code == 0, second.lines
    assert len(world.ops("firewall_new")) == made == 2  # 새로 만들지 않는다
    assert not world.ops("firewall_remove")  # 지우지도 않는다
    assert {r["program"] for r in world.rules.values()} == {
        "Any"
    }  # 어떤 프로그램에도 묶이지 않는다
    assert [r["state"] for r in record(pd)["firewall"]["rules"]] == ["created", "created"]
