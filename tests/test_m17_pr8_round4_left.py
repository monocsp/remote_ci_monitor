# ruff: noqa: F811  # 픽스처(`home` · `no_commands`)를 가져와 인자로 받는다
"""M17 PR8 4라운드 — 워커 역할을 다시 맡으면 떠났다는 표시가 어느 길로든 거두어진다(M-c).

`rcm setup` 의 공통 길(승격 없는 워커 설정)과 `worker_install` 이 그 표시를 거두지 않으면, 떠난
역할의 지킴이는 새로 설정된 워커를 띄우지 않고 0 으로 끝난다. 모든 자리는 임시 폴더다.
"""

from __future__ import annotations

from pathlib import Path

from m17_pr7_support import Clock, Spawner
from remote_ci_monitor import paths, worker_keeper
from test_m17_pr7_setup import Win, home, no_commands  # noqa: F401
from test_m17_pr8_round2_standby import at, keep, khome  # noqa: F401


def test_mc_setup_run_writing_a_worker_clears_the_left_mark(
    home, tmp_path, no_commands, monkeypatch
):
    win = Win(tmp_path)
    worker_keeper.leave("worker", str(win.config))
    assert worker_keeper.is_left("worker", str(win.config))
    code = win.setup(
        "worker", "--server", "http://192.0.2.9:8787", "--pool", "default", "--lanes", "2"
    )
    assert code == 0, win.text
    assert not worker_keeper.is_left("worker", str(win.config))


# ── 설치기(worker_install)가 워커 설정을 쓰고 작업을 등록할 때도 거둔다 ───────────────────────


def test_mc_the_worker_installer_clears_the_left_mark(tmp_path, monkeypatch):
    from test_win_install import Computer

    pc = Computer(tmp_path, monkeypatch)
    keep = {"environ": pc.world.environ, "home": pc.profile}
    worker_keeper.leave("worker", str(pc.config), **keep)
    assert worker_keeper.is_left("worker", str(pc.config), **keep)
    assert pc.install("--server", "http://192.0.2.9:8787") == 0, pc.said
    assert not worker_keeper.is_left("worker", str(pc.config), **keep)


def test_mc_a_mark_the_installer_cannot_remove_is_said(tmp_path, monkeypatch):
    from test_win_install import Computer

    pc = Computer(tmp_path, monkeypatch)

    def refuse(role, **kw):
        raise PermissionError(13, "in use")

    monkeypatch.setattr(worker_keeper, "clear_left", refuse)
    assert pc.install("--server", "http://192.0.2.9:8787") == 0, pc.said
    assert "could not be removed" in pc.said and "keeper will not start the worker" in pc.said


# ── 지킴이는 떠난 역할이라서 띄우지 않는다고 로그에 남긴다 ─────────────────────────────────────


def test_mc_the_keeper_says_in_its_log_that_it_left_the_role(tmp_path, khome):
    cfg = tmp_path / "worker.toml"
    cfg.write_text("[worker]\n", encoding="utf-8")
    worker_keeper.leave("worker", str(cfg), **at(khome))
    spawner = Spawner(Clock(), [(0.0, 0)])
    assert keep(tmp_path, spawner, str(cfg), khome, role="worker") == 0
    assert spawner.started == []
    log = paths.keeper_log(environ=khome, home=Path(khome["USERPROFILE"]))
    assert "left the worker role" in log.read_text(encoding="utf-8")


def test_mc_an_idle_standby_keeper_stays_silent(tmp_path, khome):
    cfg = tmp_path / "server.toml"
    cfg.write_text("[server]\n", encoding="utf-8")
    spawner = Spawner(Clock(), [(0.0, 0)])
    assert keep(tmp_path, spawner, str(cfg), khome, role="serve", standby=True) == 0
    log = paths.logs_dir(environ=khome, home=Path(khome["USERPROFILE"])) / "server.log"
    assert not log.exists()  # 켜지지 않은 대기 작업은 부팅마다 로그를 만들지 않는다
