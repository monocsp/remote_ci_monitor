# ruff: noqa: F811  # 픽스처(`srv` · `win_world`)를 가져와 인자로 받는다
"""M17 PR8 4라운드 — 고칠 명령은 어디서 만들어도 같은 설정 자리를 가리킨다(M-f).

러너의 `--config` 비교와 `rcm setup --prepare` 가 같은 이름 조회(`paths.config_dir(name=...)`)로
기본 자리를 정한다. 합치는 중 활성화가 실패해도 그 명령이 로그에 남는다.
"""

from __future__ import annotations

from pathlib import Path

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import paths
from test_coordinators_merge import merge, srv  # noqa: F401
from test_e2e_handover import Bed
from test_e2e_handover import srv as handover_srv  # noqa: F401
from test_m17_pr8_become import fake_private, iso  # noqa: F401
from test_m17_pr8_round2_merge import prepare_worker_task, win_world  # noqa: F401
from test_m17_pr8_round3_merge import fail_the_first_run


def test_mf_a_legacy_server_config_is_not_reported_as_a_custom_place(
    handover_srv, tmp_path, monkeypatch
):
    legacy = tmp_path / "old-layout"
    new = tmp_path / "new-layout"
    legacy.mkdir()
    new.mkdir()

    def config_dir(*args, name=None, **kw):
        # 옛 배치에 `server.toml` 만 있다 — 이름을 주고 물으면 옛 자리, 이름 없이 물으면 새 자리다
        return legacy if name == "server.toml" else new

    monkeypatch.setattr(paths, "config_dir", config_dir)
    bed = Bed(tmp_path, handover_srv)
    bed.config_dir = legacy
    runner = bed.make_runner()
    command = runner._prepare_command()
    assert "--config" not in command  # 이 자리가 기본이다 — `--prepare main` 이 고르는 자리다
    assert Path(runner.config_dir) == legacy


def test_mf_a_failed_activation_carries_the_command_that_fixes_it(win_world, srv, monkeypatch):
    prepare_worker_task(win_world)
    fail_the_first_run(win_world, monkeypatch)  # 점검은 통과하고 작업을 켜는 `/Run` 이 거절된다
    merge(srv)
    srv.app.tick_merge()
    text = "\n".join(win_world.log)
    assert "could not become a worker" in text
    assert "rcm setup --prepare worker" in text
    assert f'--config "{win_world.config}"' in text
