"""M17 PR8 — the live script `scripts/acceptance/m17_pr8_live.sh` lists exactly the live rows of the PR."""

from __future__ import annotations

import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "acceptance" / "m17_pr8_live.sh"


def _bash() -> str | None:
    if sys.platform != "win32":
        return shutil.which("bash")
    git = shutil.which("git")
    if not git:
        return None
    for rel in ("../bin/bash.exe", "../../bin/bash.exe"):
        found = (Path(git).resolve().parent / rel).resolve()
        if found.is_file():
            return str(found)
    return None


BASH = _bash()


@pytest.mark.skipif(BASH is None, reason="no bash to run the script with")
def test_wm46_the_list_names_the_live_rows_of_pr8_and_touches_nothing():
    done = subprocess.run(  # noqa: S603
        [BASH, SCRIPT.as_posix(), "--list"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        timeout=15,
    )
    assert done.returncode == 0
    ids = [line.split("|", 1)[0] for line in done.stdout.splitlines()]
    assert ids == ["WM46", "WM50", "WM51", "WM52", "WM53", "CLEANUP"]
