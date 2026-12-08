"""M10 PR4 — `scripts/acceptance/m10_sshd_live.sh` 의 운영 거절(LV136)과 실기 행 목록(LV115).

실기는 시험용 기계에서 사람이 하므로 pytest 가 돌리지 않는다. 여기서는 시작 검사만 부른다: 가짜
운영 설치(tmp HOME 의 `~/.config/rcm/server.toml`)에서는 아무것도 하지 않고 거절하는지, 거절 전에
`sudo` · `sshd` · `ssh` 가 한 번도 실행되지 않는지다. 그 이름들은 부르면 기록을 남기는 가짜다.
"""

from __future__ import annotations

import os
import stat
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "acceptance" / "m10_sshd_live.sh"
NAMES = ("sudo", "sshd", "ssh", "ssh-keygen", "systemsetup", "launchctl", "systemctl", "rcm")


def shims(tmp_path: Path) -> tuple[Path, Path]:
    """PATH 에 둘 가짜 실행 파일 폴더와 그 호출 기록."""
    bin_dir = tmp_path / "shims"
    bin_dir.mkdir()
    log = tmp_path / "shim.log"
    for name in NAMES:
        path = bin_dir / name
        path.write_text(f'#!/bin/sh\necho "{name} $*" >> "{log}"\nexit 9\n')
        path.chmod(path.stat().st_mode | stat.S_IXUSR)
    return bin_dir, log


def run(
    tmp_path: Path, home: Path, *args: str, extra: dict[str, str] | None = None
) -> subprocess.CompletedProcess[str]:
    bin_dir = tmp_path / "shims"
    if not bin_dir.exists():
        shims(tmp_path)
    env = {
        "PATH": f"{bin_dir}:/usr/bin:/bin",
        "HOME": str(home),
        "M10_PY": sys.executable,
        "TMPDIR": str(tmp_path),
        **(extra or {}),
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


def test_lv136_a_production_machine_is_refused_with_no_sudo_sshd_or_ssh_run(tmp_path):
    home = fake_production(tmp_path)
    cfg = tmp_path / "config"
    cfg.write_text("")
    env = {"M10_SSH_CONFIG": str(cfg), "M10_DEVICE": "build-01"}
    for args in ((), ("--check-only",)):
        done = run(tmp_path, home, *args, extra=env)
        assert done.returncode != 0, (done.stdout, done.stderr)
        assert "production build machine" in done.stderr and "refusing" in done.stderr
    assert calls(tmp_path) == ""
    assert not (home / ".local" / "share").exists(), "nothing was created"
    assert not list(tmp_path.glob("m10-sshd-live.*")), "no evidence folder on a refused run"


def test_lv136_the_refusal_comes_before_the_input_check_and_exits_two(tmp_path):
    home = fake_production(tmp_path)
    done = run(tmp_path, home)
    assert done.returncode == 2
    assert "M10_SSH_CONFIG" not in done.stderr


def test_lv136_a_clean_machine_passes_the_check_without_running_anything(tmp_path):
    home = tmp_path / "clean-home"
    home.mkdir()
    done = run(tmp_path, home, "--check-only")
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert "nothing was started" in done.stdout
    assert calls(tmp_path) == ""


def test_lv115_the_list_names_the_live_row(tmp_path):
    done = run(tmp_path, tmp_path, "--list")
    assert done.returncode == 0
    assert [line.split("|", 1)[0] for line in done.stdout.splitlines()] == ["LV115"]


def test_lv115_a_clean_machine_without_inputs_stops_before_any_ssh(tmp_path):
    home = tmp_path / "clean-home"
    home.mkdir()
    done = run(tmp_path, home)
    assert done.returncode == 2 and "M10_SSH_CONFIG" in done.stderr
    bad = run(tmp_path, home, extra={"M10_SSH_CONFIG": "a b;c", "M10_DEVICE": "x"})
    assert bad.returncode == 2
    assert calls(tmp_path) == ""


def test_lv115_key_login_and_a_refused_password_login_pass_with_a_fake_ssh(tmp_path):
    """가짜 ssh: 비밀번호만 쓰도록 한 호출은 255 와 Permission denied, 그 밖에는 0."""
    home = tmp_path / "clean-home"
    home.mkdir()
    bin_dir = tmp_path / "shims"
    shims(tmp_path)
    ssh = bin_dir / "ssh"
    ssh.write_text(
        "#!/bin/sh\n"
        'case "$*" in *PreferredAuthentications=password*)\n'
        '  echo "Permission denied (publickey)." >&2; exit 255;; esac\n'
        "exit 0\n"
    )
    cfg = tmp_path / "config"
    cfg.write_text("")
    done = run(
        tmp_path,
        home,
        extra={"M10_SSH_CONFIG": str(cfg), "M10_DEVICE": "build-01"},
    )
    assert done.returncode == 0, (done.stdout, done.stderr)
    assert "LV115 key login PASS" in done.stdout and "password login PASS" in done.stdout


def test_lv115_an_accepted_password_login_is_a_failure(tmp_path):
    home = tmp_path / "clean-home"
    home.mkdir()
    shims(tmp_path)
    (tmp_path / "shims" / "ssh").write_text("#!/bin/sh\nexit 0\n")
    cfg = tmp_path / "config"
    cfg.write_text("")
    done = run(tmp_path, home, extra={"M10_SSH_CONFIG": str(cfg), "M10_DEVICE": "build-01"})
    assert done.returncode == 1
    assert "password login FAIL" in done.stdout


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
def test_the_script_is_bash_with_pipefail_and_never_calls_the_real_system_tools():
    text = SCRIPT.read_text(encoding="utf-8")
    assert text.startswith("#!/usr/bin/env bash") and "set -euo pipefail" in text
    code = [line for line in text.splitlines() if not line.lstrip().startswith("#")]
    for line in code:
        for word in ("launchctl", "systemctl", "sudo ", "systemsetup", "dseditgroup", "/etc/ssh"):
            assert word not in line, (word, line)
        assert "8787" not in line
