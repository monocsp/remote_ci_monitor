# ruff: noqa: F811  # 픽스처(`srv` · `win_world`)를 가져와 인자로 받는다
"""M17 PR8 6라운드 — 합치기가 틀어지고 옛 설정도 못 되돌렸을 때 새 설정이 부팅 때 뜨지 않는다(G2),
알 수 없는 작업 상태는 멈춘 것으로 읽지 않는다(G7)."""

from __future__ import annotations

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import coordinators, install, worker_keeper
from remote_ci_monitor.handover import snapshot_worker_state
from test_coordinators_merge import empty, merge, srv  # noqa: F401
from test_m17_pr8_become import fake_private, iso  # noqa: F401
from test_m17_pr8_round2_merge import WORKER, prepare_worker_task, win_world  # noqa: F401
from test_m17_pr8_round3_merge import fail_the_first_run
from test_m17_pr8_round4_merge import OLD, old_worker


def _locked_before(monkeypatch) -> None:
    real = coordinators.fsops.replace

    def cannot_put_back(src, dst, *a, **k):
        if ".before-" in str(src):
            raise OSError("the old config is locked")
        return real(src, dst, *a, **k)

    monkeypatch.setattr(coordinators.fsops, "replace", cannot_put_back)


def test_g2_a_merge_that_cannot_put_the_old_config_back_marks_the_worker_left(
    win_world, srv, monkeypatch
):
    config = old_worker(win_world, running=False)
    fail_the_first_run(win_world, monkeypatch)
    _locked_before(monkeypatch)
    merge(srv)
    srv.app.tick_merge()
    assert config.read_text(encoding="utf-8") != OLD  # 새 설정이 아직 자리에 있다
    # 그 설정을 일반 지킴이가 부팅 때 띄우지 못한다
    assert worker_keeper.is_left("worker", config)
    assert not worker_keeper.is_active("worker", config)
    assert "marked as having left" in "\n".join(win_world.log)


def test_g2_a_merge_that_put_the_old_config_back_leaves_no_mark_it_wrote(
    win_world, srv, monkeypatch
):
    config = old_worker(win_world, running=True)
    fail_the_first_run(win_world, monkeypatch)
    merge(srv)
    srv.app.tick_merge()
    assert config.read_text(encoding="utf-8") == OLD
    assert not worker_keeper.is_left("worker", config)
    assert worker_keeper.is_active("worker", config)


def test_g2_a_mark_that_was_there_before_the_merge_is_back_after_the_restore(
    win_world, srv, monkeypatch
):
    config = old_worker(win_world, running=False)
    other = str(config.parent / "elsewhere" / "worker.toml")
    worker_keeper.leave("worker", other)  # 다른 설정을 위해 쓴 표시
    fail_the_first_run(win_world, monkeypatch)
    merge(srv)
    srv.app.tick_merge()
    assert config.read_text(encoding="utf-8") == OLD
    assert worker_keeper.is_left("worker", other)  # 합치기가 쓴 표시를 걷고 있던 것을 되돌렸다
    assert not worker_keeper.is_left("worker", config)


# ── G7: 알 수 없는 작업 상태는 멈춘 것이 아니다 ──────────────────────────────────────────────


def test_g7_only_running_and_the_confirmed_stopped_states_are_read(win_world, monkeypatch):
    prepare_worker_task(win_world)
    config = win_world.config
    for seen, want in (
        ("Running", True),
        ("Ready", False),
        ("Disabled", False),
        ("Unknown", None),
        ("Queued", None),
        (None, None),
    ):
        monkeypatch.setattr(install.SYSTEM, "task_state", lambda label, seen=seen: seen)
        assert snapshot_worker_state(WORKER, config)["running"] is want, seen
