# ruff: noqa: F811  # 픽스처(`home` · `no_commands`)를 가져와 인자로 받는다
"""M17 PR8 6라운드 — 떠났다는 표시는 같은 설정을 새로 쓸 때만 거두어진다(G3 · G9).

다른 설정(B)을 새로 써도 옛 설정(A)의 작업을 막는 표시는 남아야 한다. 모든 자리는 임시 폴더다.
"""

from __future__ import annotations

import os
from pathlib import Path

from m17_pr7_support import Clock, Spawner
from remote_ci_monitor import paths, worker_keeper
from test_m17_pr7_setup import Win, home, no_commands  # noqa: F401
from test_m17_pr8_round2_standby import at, keep, khome  # noqa: F401


def test_g3_setup_of_another_worker_config_keeps_the_mark_of_the_old_one(
    home, tmp_path, no_commands
):
    win = Win(tmp_path)
    old = str(tmp_path / "other" / "worker.toml")
    worker_keeper.leave("worker", old)
    code = win.setup(
        "worker", "--server", "http://192.0.2.9:8787", "--pool", "default", "--lanes", "2"
    )
    assert code == 0, win.text
    assert worker_keeper.is_left("worker", old)  # A 의 작업은 부팅 때 여전히 뜨지 않는다
    assert not worker_keeper.is_left("worker", str(win.config))


def test_g3_the_worker_installer_keeps_the_mark_of_another_config(tmp_path, monkeypatch):
    from test_win_install import Computer

    pc = Computer(tmp_path, monkeypatch)
    keep_ = {"environ": pc.world.environ, "home": pc.profile}
    old = str(tmp_path / "other" / "worker.toml")
    worker_keeper.leave("worker", old, **keep_)
    assert pc.install("--server", "http://192.0.2.9:8787") == 0, pc.said
    assert worker_keeper.is_left("worker", old, **keep_)


def test_g3_clear_left_removes_an_unreadable_mark_and_the_same_configs_mark(khome):
    mark = worker_keeper.left_mark_path("worker", **at(khome))
    mark.parent.mkdir(parents=True, exist_ok=True)
    mark.write_text("not json", encoding="utf-8")
    worker_keeper.clear_left("worker", config="C:/x/worker.toml", **at(khome))
    assert not mark.exists()
    worker_keeper.leave("worker", "C:/x/worker.toml", **at(khome))
    # 같은 설정이다 — Windows 에서는 대소문자만 다른 경로도 같다
    same = "C:/X/WORKER.toml" if os.name == "nt" else "C:/x/worker.toml"
    worker_keeper.clear_left("worker", config=same, **at(khome))
    assert not mark.exists()


def test_g3_activating_another_config_leaves_the_mark_of_the_old_one(khome):
    worker_keeper.leave("worker", "C:/a/worker.toml", **at(khome))
    worker_keeper.activate("worker", "C:/b/worker.toml", **at(khome))
    assert worker_keeper.is_left("worker", "C:/a/worker.toml", **at(khome))
    worker_keeper.activate("worker", "C:/a/worker.toml", **at(khome))
    assert not worker_keeper.is_left("worker", "C:/a/worker.toml", **at(khome))


# ── G9: 떠났고 꺼져 있기도 하면 지킴이는 떠난 까닭을 로그에 적는다 ────────────────────────────────


def test_g9_a_standby_keeper_that_left_and_is_off_logs_the_left_reason(tmp_path, khome):
    cfg = tmp_path / "worker.toml"
    cfg.write_text("[worker]\n", encoding="utf-8")
    worker_keeper.leave("worker", str(cfg), **at(khome))  # 떠나면서 활성 표시도 지워진다
    spawner = Spawner(Clock(), [(0.0, 0)])
    assert keep(tmp_path, spawner, str(cfg), khome, role="worker", standby=True) == 0
    assert spawner.started == []
    log = paths.keeper_log(environ=khome, home=Path(khome["USERPROFILE"]))
    assert "left the worker role" in log.read_text(encoding="utf-8")
