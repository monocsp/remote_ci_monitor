# ruff: noqa: F811  # 픽스처(`srv` · `win_main` …)를 가져와 인자로 받는다
"""M17 PR8 2라운드 — 은퇴하는 Windows 메인의 실패 안전(R3 · R8 · R14).

옛 메인은 진짜 HTTP 서버 + 주입 시계(`test_handover_retire` 의 `srv`)다. 시간은 손으로 밀고 모든
자리는 임시 폴더다.
"""

from __future__ import annotations

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import install
from remote_ci_monitor.core import setup as core
from remote_ci_monitor.handover import read_marker
from test_handover_retire import retire, srv  # noqa: F401
from test_m17_pr7_setup import home  # noqa: F401
from test_m17_pr8_become import fake_private, iso  # noqa: F401
from test_m17_pr8_round1_handover import logged, win_main  # noqa: F401

WORKER = core.default_label("worker")


# ── R3: 스케줄러가 `OSError` 로 답해도 서버는 1 로 끝나 되풀이해 뜨지 않는다 ─────────────────────


@pytest.mark.parametrize("error", [PermissionError("access denied"), OSError("scheduler gone")])
def test_r3_an_oserror_from_the_scheduler_is_a_recoverable_activation_failure(
    win_main, srv, monkeypatch, error
):
    said = logged(srv)

    def broken(label, *, role, config):
        raise error

    monkeypatch.setattr(install, "start_prepared_task", broken)
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True  # 예외로 서버를 끝내지 않는다
    assert srv.app.handover_result == ("retired", None)
    text = "\n".join(said)
    # 3라운드 D1r: 켜지지 않은 작업은 부팅이나 `/Run` 으로 안 뜬다 — 약속하지 않고 준비 명령을 준다
    assert "could not be turned on" in text and core.PREPARE_WORKER_COMMAND in text
    assert f"schtasks /Run /TN {WORKER}" not in text
    marker = read_marker(srv.cfg.data_dir)
    assert marker is not None and not marker.get("became_sub_at")  # 다음에 다시 해 본다


def test_r3_a_startup_recovery_without_the_preparation_stays_retired_and_says_what_is_missing(
    win_main, srv
):
    """대상이 이미 살아 있는데 옛 메인이 다시 떴다: 은퇴는 확정하고(다시 메인이 되지 않는다), 준비가
    없으면 그 까닭과 명령을 로그에 남기며 다시 띄우기를 되풀이하지 않는다."""
    from remote_ci_monitor.coordinators import retire_on_start

    said = logged(srv)
    hid = srv.sealed_and_served()
    row = srv.row()
    assert row["id"] == hid
    win_main.problem = "no task com.remote-ci-monitor.worker is registered"
    marker = retire_on_start(srv.store, srv.cfg, srv.pair_key, row, said.append)
    assert marker["id"] == hid and read_marker(srv.cfg.data_dir) is not None
    assert srv.row()["state"] == "retired"  # 다시 메인으로 서지 않는다
    text = "\n".join(said)
    assert win_main.problem in text and core.PREPARE_WORKER_COMMAND in text
    assert win_main.started == []


# ── R14: 확정된 모든 길에서 「망은 그대로」와 명령을 말하고 되돌린 일은 남는다 ─────────────


def test_r14_the_confirm_itself_says_the_network_is_unchanged_before_any_later_step(win_main, srv):
    said = logged(srv)
    retire(srv)  # 확인까지만 — 유예 중에 서버가 멈춰 `finish_retirement` 가 안 돈다
    text = "\n".join(said)
    assert "unchanged" in text and core.REVERT_NETWORK_COMMAND in text


def test_r14_a_restart_that_recovers_the_retirement_says_it_too(win_main, srv):
    from remote_ci_monitor.handover import pre_serve

    win_main.fail_start = True
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
    win_main.fail_start = False
    said: list[str] = []
    pre = pre_serve(srv.cfg, lambda: srv.pair_key, said.append)
    assert pre.retired is not None
    text = "\n".join(said)
    assert "unchanged" in text and core.REVERT_NETWORK_COMMAND in text


def test_r14_a_reversion_that_was_done_is_not_marked_again_when_the_marker_update_failed(
    win_main, srv, monkeypatch
):
    from remote_ci_monitor import handover as handover_mod
    from remote_ci_monitor import setup as rcm_setup

    real = handover_mod.update_marker

    def fails(data_dir, **changes):
        if "revert_noted" in changes:
            raise OSError("handed-over.json is locked")
        return real(data_dir, **changes)

    monkeypatch.setattr(handover_mod, "update_marker", fails)
    retire(srv)
    assert rcm_setup.revert_wanted()  # 표시는 썼다 — 마커에 적지는 못했다
    rcm_setup.clear_revert()  # `rcm setup --revert-network` 가 끝났다
    rcm_setup.record_reverted()
    handover_mod.ensure_revert_mark(srv.cfg.data_dir, lambda m: None)
    assert not rcm_setup.revert_wanted()  # 되돌린 것을 다시 표시하지 않는다


def test_r14_the_revert_command_itself_records_that_it_finished(home):  # noqa: F811
    from remote_ci_monitor import setup as rcm_setup
    from test_m17_pr7_cli import Rev

    assert not rcm_setup.reverted_since("2000-01-01T00:00:00+00:00")
    rev = Rev()
    assert rev.run() == 0, rev.err.getvalue()
    assert rcm_setup.reverted_since("2000-01-01T00:00:00+00:00")
    assert not rcm_setup.reverted_since("2999-01-01T00:00:00+00:00")  # 그 뒤의 은퇴는 따로 센다
