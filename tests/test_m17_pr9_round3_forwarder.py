"""M17 PR9b 2라운드 F5 — 옛 `rcm-native-worker.cmd` 가 혼자 내려받혀 있어도 말없이 죽지 않는다.

새 `.cmd` 가 옆에 있으면 모든 인자를 넘기고, 없으면 어디서 받을지 한 줄로 말하고 1 로 끝난다.
(받아서 바로 돌리는 길은 두지 않는다: 그 길이 막으려던 것이 TEMP 에 남은 파일 · 반쯤 받은 파일이다.)
"""

from __future__ import annotations

import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
OLD = ROOT / "examples" / "windows" / "rcm-native-worker.cmd"
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="runs cmd.exe")


def run_cmd(folder: Path, *args: str):
    return subprocess.run(
        ["cmd.exe", "/d", "/c", str(folder / OLD.name), *args],
        capture_output=True,
        text=True,
        timeout=60,
        check=False,
        stdin=subprocess.DEVNULL,
    )


def test_r2_f5_the_old_cmd_stays_short_and_names_the_new_one():
    lines = [ln for ln in OLD.read_text("ascii").splitlines() if ln.strip()]
    assert len(lines) <= 4  # the doc lock of test_docs_m17_pr9
    text = "\n".join(lines)
    assert 'if exist "%~dp0rcm-install-windows.cmd" call' in text
    assert "github.com/monocsp/remote_ci_monitor/releases" in text  # 어디서 받는지 말한다


def test_r2_f5_the_old_cmd_text_hands_every_argument_to_the_new_one():
    # 아래 cmd.exe 시험은 Windows 에서만 돈다. 글이 `%*` 로 인자를 넘기는지는 어디서나 본다 —
    # 맥의 변이 시험이 `%*` 를 지운 변이를 이 줄로 잡는다
    text = OLD.read_text("ascii")
    assert 'call "%~dp0rcm-install-windows.cmd" %* & call exit /b' in text


@windows_only
def test_r2_f5_the_old_cmd_forwards_every_argument_to_the_new_one_beside_it(tmp_path):
    (tmp_path / OLD.name).write_bytes(OLD.read_bytes())
    (tmp_path / "rcm-install-windows.cmd").write_text(
        "@echo off\r\necho got:%*\r\nexit /b 7\r\n", encoding="ascii"
    )
    done = run_cmd(tmp_path, "-Role", "worker", "-Server", "http://192.0.2.10:8787")
    assert "got:-Role worker -Server http://192.0.2.10:8787" in done.stdout
    assert done.returncode == 7


@windows_only
def test_r2_f5_the_old_cmd_alone_says_where_the_new_one_is_and_runs_nothing(tmp_path):
    (tmp_path / OLD.name).write_bytes(OLD.read_bytes())
    done = run_cmd(tmp_path, "-Role", "worker")
    assert done.returncode == 1
    assert "rcm-install-windows.cmd" in done.stdout and "releases" in done.stdout
    assert sorted(p.name for p in tmp_path.iterdir()) == [OLD.name]  # 아무것도 받지 않았다
