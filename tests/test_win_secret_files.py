"""Windows 의 비밀 파일: 설정의 토큰, 취소 토큰, 짝짓기 상태 (docs/m5y-workplan.md §4.6).

`windows` 픽스처를 쓰는 시험은 어느 OS 에서나 돈다. Windows 가 아니면 접근 목록과 잠금 자리에 가짜를
넣는다. `windows_only` 가 붙은 시험은 진짜 접근 목록과 프로세스를 쓰고 Windows 에서만 돈다. 건드리는
것은 `tmp_path` 와 스스로 띄운 프로세스뿐이다.
"""

from __future__ import annotations

import os
import subprocess
import sys
from pathlib import Path

import pytest

import remote_ci_monitor

SRC = Path(remote_ci_monitor.__file__).resolve().parents[1]
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")


def run_python(code: str, *args: str) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [sys.executable, "-c", code, *args],
        env={**os.environ, "PYTHONPATH": str(SRC)},
        capture_output=True,
        text=True,
        timeout=60,
    )


# ── 들여오기 ────────────────────────────────────────────────────────────────

IMPORT_PROBE = """
import ctypes, ctypes.wintypes, sys  # 이들이 스스로 여는 것은 세지 않는다
opened = []
sys.addaudithook(lambda event, args: opened.append(args) if event == "ctypes.dlopen" else None)
import remote_ci_monitor.config
import remote_ci_monitor.pair_state
import remote_ci_monitor.submissions
print("opened", len(opened))
"""


def test_the_modules_import_on_every_platform_and_open_no_dll():
    """Windows 에는 `fcntl` 도 `os.geteuid` 도 없다(F1)."""
    done = run_python(IMPORT_PROBE)
    assert (done.returncode, done.stdout.strip()) == (0, "opened 0"), done.stderr
