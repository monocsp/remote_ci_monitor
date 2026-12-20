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
    assert f"schtasks /Run /TN {WORKER}" in text and core.PREPARE_WORKER_COMMAND in text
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
