"""M10 PR1 — `tools/guard_production.py` 가 `leave` 를 막는 규칙(LV102).

`leave` 는 그 컴퓨터의 워커 설정 · 서비스 · 데이터를 **지운다.** 운영 설치가 있는 컴퓨터에서 운영
`worker.toml` 을 읽는 `leave` 는 운영 워커를 없앤다. 판정 함수 `decide` 를 훅 입력 그대로 부른다.
"""

from __future__ import annotations

import importlib.util
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]


def _load_guard():
    path = ROOT / "tools" / "guard_production.py"
    spec = importlib.util.spec_from_file_location("guard_production_leave", path)
    assert spec is not None and spec.loader is not None, path
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    return module


guard = _load_guard()

HOME = Path("/home/op")
PROD = guard.Production(
    checkout=Path("/srv/rcm/checkout"),
    venv=Path("/srv/rcm/venv"),
    config_dir=HOME / ".config" / "rcm",
    data_dir=HOME / ".local" / "share" / "rcm",
)
SESSION = {"HOME": str(HOME), "PATH": "/usr/bin:/bin"}
TEST_XDG = {**SESSION, "XDG_CONFIG_HOME": "/home/op/rcm-devtest/config"}
WORKTREE = Path("/home/op/src/remote_ci_monitor-x")


def judge(command: str, environ=SESSION, prod=PROD):
    return guard.decide("Bash", {"command": command}, prod, WORKTREE, environ=environ)


def denied(command: str, **kw) -> bool:
    verdict = judge(command, **kw)
    return verdict is not None and verdict.decision == "deny"


def test_lv102_leave_with_no_config_reads_the_production_worker_toml_and_is_denied():
    assert denied("rcm leave --yes")
    verdict = judge("rcm leave --yes")
    assert "leave" in verdict.reason and "production" in verdict.reason


@pytest.mark.parametrize(
    "command",
    [
        "rcm leave --config /home/op/.config/rcm/worker.toml --yes",
        "rcm leave --config=/home/op/.config/rcm/worker.toml",
        "rcm leave --config ../../.config/rcm/worker.toml",
    ],
)
def test_lv102_leave_with_the_production_worker_toml_is_denied(command):
    assert denied(command)


def test_lv102_leave_with_a_test_worker_toml_is_free():
    assert not denied("rcm leave --config /home/op/rcm-devtest/worker.toml --yes")
    assert not denied("rcm leave --config /home/op/rcm-devtest/worker.toml --yes --json")


def test_lv102_leave_in_a_test_config_home_is_free():
    assert not denied("rcm leave --yes", environ=TEST_XDG)


def test_lv102_leave_help_and_machines_without_a_production_install_are_free():
    assert not denied("rcm leave --help")
    assert not denied("rcm leave --yes", prod=guard.Production())


def test_lv102_a_config_the_hook_cannot_resolve_is_denied():
    assert denied("rcm leave --config $SOMEWHERE/worker.toml --yes")


def test_lv102_a_tilde_config_in_the_production_folder_is_denied():
    home = Path.home()
    prod = guard.Production(config_dir=home / ".config" / "rcm")
    assert denied("rcm leave --config ~/.config/rcm/worker.toml --yes", prod=prod)
    assert not denied("rcm leave --config ~/rcm-devtest/worker.toml --yes", prod=prod)
