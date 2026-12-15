"""M10 PR2 — `scripts/acceptance/m10_ssh_live.sh` 의 운영 거절(LV135 · LV136).

하네스는 시험 sshd · 서버 · 워커를 띄우므로 pytest 가 돌리지 않는다. 여기서는 시작 검사만 부른다:
가짜 운영 설치(tmp HOME 의 `~/.config/rcm/server.toml`)에서는 아무것도 띄우지 않고 거절하는지,
거절 전에 `sshd` · `ssh-keygen` 이 한 번도 실행되지 않는지다. `sshd` · `ssh-keygen` 은 부르면
기록을 남기는 가짜다 — 진짜는 PATH 에 없다.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "acceptance" / "m10_ssh_live.sh"


def shims(tmp_path: Path) -> tuple[Path, Path]:
    """PATH 에 둘 가짜 실행 파일 폴더와 그 호출 기록."""
    bin_dir = tmp_path / "shims"
    bin_dir.mkdir()
    log = tmp_path / "shim.log"
    for name in ("sshd", "ssh-keygen", "ssh", "rcm", "curl"):
        path = bin_dir / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\nexit 9\n')
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return bin_dir, log


def run(tmp_path: Path, home: Path, *args: str) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "shims"
    if not bin_dir.exists():
        shims(tmp_path)
    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "HOME": str(home),
        "M10_PY": sys.executable,
    }
    return subprocess.run(
        ["bash", str(SCRIPT), *args],
        capture_output=True,
        text=True,
        env=env,
        timeout=30,
        check=False,
        cwd=str(tmp_path),
    )


def fake_production(tmp_path: Path) -> Path:
    home = tmp_path / "prod-home"
    (home / ".config" / "rcm").mkdir(parents=True)
    (home / ".config" / "rcm" / "server.toml").write_text("[server]\nport = 8787\n")
    return home


def calls(tmp_path: Path) -> str:
    log = tmp_path / "shim.log"
    return log.read_text() if log.exists() else ""


def test_lv135_a_production_machine_is_refused_with_no_sshd_or_keygen_run(tmp_path):
    home = fake_production(tmp_path)
    for args in ((), ("--check-only",)):
        done = run(tmp_path, home, *args)
        assert done.returncode != 0, (done.stdout, done.stderr)
        assert "production build machine" in done.stderr and "refusing" in done.stderr
    assert calls(tmp_path) == ""
    assert not (home / ".local" / "share").exists(), "nothing was created"


def test_lv135_a_clean_machine_passes_the_check_without_starting_anything(tmp_path):
    home = tmp_path / "clean-home"
    home.mkdir()
    done = run(tmp_path, home, "--check-only")
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert "nothing was started" in done.stdout
    assert calls(tmp_path) == ""


def test_lv135_the_refusal_comes_before_any_folder_or_port_check(tmp_path):
    home = fake_production(tmp_path)
    done = run(tmp_path, home)
    assert done.returncode == 2
    assert "M10_PORT" not in done.stderr


def test_the_list_names_the_three_live_rows(tmp_path):
    done = run(tmp_path, tmp_path, "--list")
    assert done.returncode == 0
    ids = [line.split("|", 1)[0] for line in done.stdout.splitlines()]
    assert ids == ["LV66", "LV67", "LV68"]


def test_the_script_only_runs_main_when_executed_not_when_sourced(tmp_path):
    bin_dir, log = shims(tmp_path)
    done = subprocess.run(
        ["bash", "-c", 'source "$1" && echo sourced', "bash", str(SCRIPT)],
        capture_output=True,
        text=True,
        env={"PATH": f"{bin_dir}:/usr/bin:/bin", "HOME": str(tmp_path), "M10_PY": sys.executable},
        timeout=15,
        check=False,
    )
    assert done.returncode == 0 and done.stdout.strip() == "sourced"
    assert not log.exists()


@pytest.mark.skipif(os.name != "posix", reason="bash")
def test_the_script_is_executable_bash_with_pipefail_and_no_real_system_calls():
    text = SCRIPT.read_text(encoding="utf-8")
    assert text.startswith("#!/usr/bin/env bash") and "set -euo pipefail" in text
    code = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
    for line in code:
        assert "launchctl" not in line and "systemctl" not in line and "sudo " not in line
        assert "/etc/ssh" not in line and "8787" not in line
