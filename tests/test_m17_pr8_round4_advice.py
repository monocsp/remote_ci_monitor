# ruff: noqa: F811  # 픽스처(`srv` · `win_main`)를 가져와 인자로 받는다
"""M17 PR8 4라운드 — 복구 안내는 켜져 있고 떠나지 않았을 때만 부팅 · `/Run` 을 약속한다(L-a).

활성화는 됐는데 떠났다는 표시를 못 거뒀으면 지킴이는 워커를 띄우지 않는다. 안내는 남은 표시를
말한다.
"""

from __future__ import annotations

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import install, worker_keeper
from test_e2e_handover import srv  # noqa: F401
from test_handover_retire import retire
from test_m17_pr8_become import fake_private, iso  # noqa: F401
from test_m17_pr8_round1_handover import WORKER, logged, win_main  # noqa: F401


def activated_but_still_marked_left(monkeypatch) -> None:
    def start(label, *, role, config):
        worker_keeper.activate(role, config)
        raise install.ServiceError("the task was not started")

    monkeypatch.setattr(install, "start_prepared_task", start)
    # 켜는 일은 됐는데 떠났다는 표시를 지우지 못했다
    monkeypatch.setattr(worker_keeper, "is_left", lambda role, config, **kw: True)


def test_la_a_turned_on_task_that_is_still_marked_left_is_not_promised_to_start(
    win_main, srv, monkeypatch
):
    said = logged(srv)
    activated_but_still_marked_left(monkeypatch)
    hid, _ = retire(srv)
    assert srv.app.finish_retirement(hid) is True
    text = "\n".join(said)
    assert "at the next boot" not in text
    assert f"schtasks /Run /TN {WORKER}" not in text
    assert "standby-left-worker" in text  # 남은 표시를 말한다
    assert "until that file is deleted" in text
