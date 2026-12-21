"""MAC1 — 운영 설정이 있는 컴퓨터(맥미니 빌드 머신)에서도 시험이 실제 `~/.config/rcm` 을 열지
않는다.

`rcm-ci` #5363 이 맥미니에서 이 다섯 시험을 「the test reached production」 으로 빨갛게 했다.
시험이 `HOME` 을 임시 폴더로 돌리지 않아, 설정 탐색의 옛 자리(`~/.config/rcm`)가 실제 홈의 운영
설정을 열었다. 운영 설정이 없는 머신(Windows · WSL)에서는 열 파일이 없어 초록이었다.

이 시험은 가짜 홈에 운영 설정 두 파일을 두고 그 시험들을 하위 pytest 로 돌린다. 가드가 「실제
홈」으로 읽는 폴더가 그 가짜 홈이라, 시험이 그것을 열면 가드가 빨갛게 한다. 임시 폴더는 가짜 홈
밖이다(허용 뿌리가 가짜 홈을 덮지 않게).
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent

#: 맥미니에서 운영 설정을 열던 시험 — `rcm-ci` #5363
VICTIMS = (
    "tests/test_m17_pr8_round2_live_script.py::test_t5_a_clean_computer_is_not_a_coordinator",
    "tests/test_m17_pr8_round2_live_script.py::test_t5_an_unknown_bind_result_stays_unknown_not_free",
    "tests/test_m17_pr9_notice.py::test_wm174_a_command_says_to_run_the_installer_again_when_the_task_is_still_off",
    "tests/test_m17_pr9_notice.py::test_wm174_nothing_is_said_when_the_task_is_on_or_the_phase_is_another",
    "tests/test_m17_pr9_notice.py::test_wm174_a_task_that_cannot_be_read_says_nothing_and_the_command_goes_on",
)


def run_with_production_config(tmp_path: Path, nodeids: tuple[str, ...]) -> str:
    home = tmp_path / "fakehome"
    config = home / ".config" / "rcm"
    config.mkdir(parents=True)
    (config / "server.toml").write_text("[server]\n", encoding="utf-8")
    (config / "client.toml").write_text("[client]\n", encoding="utf-8")
    tmp = tmp_path / "innertmp"
    tmp.mkdir()
    env = {
        k: v for k, v in os.environ.items() if not k.startswith(("RCM_", "XDG_", "PYTEST_", "M17_"))
    }
    env.update(HOME=str(home), USERPROFILE=str(home), TMPDIR=str(tmp), TEMP=str(tmp), TMP=str(tmp))
    proc = subprocess.run(  # noqa: S603
        [
            sys.executable,
            "-m",
            "pytest",
            "-p",
            "no:cacheprovider",
            "-p",
            "no:randomly",
            "-q",
            *nodeids,
        ],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        cwd=ROOT,
        env=env,
        stdin=subprocess.DEVNULL,
        timeout=120,
    )
    return proc.stdout + proc.stderr


@pytest.mark.slow
def test_mac1_the_tests_that_read_config_do_not_open_the_real_home(tmp_path):  # MAC1
    out = run_with_production_config(tmp_path, VICTIMS)
    assert "the test reached production" not in out, out[-3000:]
    assert " failed" not in out and " error" not in out, out[-3000:]
