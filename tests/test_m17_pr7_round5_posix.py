"""M17 PR7 라운드 5 — 리눅스 · macOS 에서도 도는 항목 (`docs/m17-workplan.md` §4.5).

`setup` 의 「같은 파일 거절」은 Windows 만의 것이 아니다. 오너가 모든 플랫폼에 두기로 했다
(2026-12-20): 설정과 서비스 파일을 같은 경로로 주면 나중에 쓴 파일이 앞의 것을 덮는다.
`test_setup.py` 는 Windows 에서 읽히지 않으므로(`os.geteuid`) 이 파일이 따로 본다.
"""

from __future__ import annotations

import sys

import pytest

if sys.platform == "win32":
    pytest.skip("POSIX-only setup harness", allow_module_level=True)

from remote_ci_monitor import setup  # noqa: E402
from test_setup import Fake, cfg, coordinator_args, go, home  # noqa: E402, F401 — fixtures


@pytest.fixture(autouse=True)
def _no_real_account_home(tmp_path, monkeypatch):
    """passwd 의 홈에 이 사람의 진짜 서비스가 있어도 시험이 읽지 않는다."""
    monkeypatch.setattr(setup, "account_home", lambda: tmp_path / "account-home")


@pytest.mark.parametrize("platform", ["linux", "darwin"])
def test_r5e_two_files_for_one_destination_are_refused_before_anything_is_written(
    cfg,  # noqa: F811
    home,  # noqa: F811
    tmp_path,
    platform,
):
    target = tmp_path / "one" / "file.toml"
    fake = Fake(platform=platform)
    argv = coordinator_args(
        tmp_path / "data", "--config", str(target), "--service-file", str(target)
    )
    assert go(fake, *argv) == 2
    assert not target.exists() and "same file" in fake.err.getvalue()


def test_r5e_two_distinct_files_are_not_refused(cfg, home, tmp_path):  # noqa: F811
    fake = Fake(platform="linux")
    argv = coordinator_args(
        tmp_path / "data",
        "--config",
        str(tmp_path / "a" / "server.toml"),
        "--service-file",
        str(tmp_path / "b" / "svc.service"),
    )
    assert go(fake, *argv) == 0, fake.err.getvalue()
