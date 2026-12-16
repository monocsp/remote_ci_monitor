"""M17 PR7 — 실기 대본(`scripts/acceptance/m17_pr7_live.sh`)의 시작 전 검사 (S4).

대본은 거두는 단계에서 되돌리기를 하므로, 시작할 때 이 컴퓨터에 rcm 의 규칙 · 기록 · 서버 작업이
하나라도 있으면 아무것도 만들지 않고 종료 2 로 멈춰야 한다. 진짜 PowerShell · 작업 스케줄러 ·
방화벽은 건드리지 않는다: PATH 맨 앞에 가짜 `powershell.exe` · `schtasks` 를 두고, ProgramData 는
임시 폴더다. 시작 전 검사까지만 돈다(`M17_DRY=1`) — 승인 창도 서버도 없다.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
SCRIPT = ROOT / "scripts" / "acceptance" / "m17_pr7_live.sh"


def _git_bash() -> str | None:
    """Git for Windows 의 bash(`System32` 의 `bash.exe` 는 WSL 의 것이라 쓰지 않는다). POSIX 는
    PATH 의 bash 다 — 대본은 가짜 `powershell.exe` · `schtasks` · `.venv/Scripts/python.exe` 로만
    돌므로 어디서나 같은 시험이 돈다."""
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


BASH = _git_bash()
needs_bash = pytest.mark.skipif(BASH is None, reason="the live script needs bash")

FAKE_POWERSHELL = (
    "#!/usr/bin/env bash\n"
    '[ -z "${FAKE_PS_LOG:-}" ] || printf \'%s\\n\' "$*" >>"$FAKE_PS_LOG"\n'
    "printf '%s' \"${FAKE_RULES:-}\"\n"
    'exit "${FAKE_PS_EXIT:-0}"\n'
)
#: `/Query /FO CSV /NH` 의 목록은 `FAKE_TASKS` 이름마다 한 줄이고, 못 읽으면 `FAKE_SCHTASKS_EXIT`
FAKE_SCHTASKS = (
    "#!/usr/bin/env bash\n"
    'if [ -n "${FAKE_SCHTASKS_EXIT:-}" ]; then\n'
    '  echo "ERROR: Access is denied." >&2\n'
    '  exit "$FAKE_SCHTASKS_EXIT"\n'
    "fi\n"
    'case "$*" in *"/TN"*) exit 1 ;; esac\n'
    "for t in ${FAKE_TASKS:-}; do\n"
    '  printf \'"\\\\%s","N/A","Ready"\\r\\n\' "$t"\n'
    "done\n"
    "exit 0\n"
)


@pytest.fixture
def machine(tmp_path):
    """가짜 컴퓨터. `run(**env)` 가 시작 전 검사까지 돌려 (종료 코드, 글)을 준다."""
    shim = tmp_path / "shim"
    shim.mkdir()
    for name, text in (("powershell.exe", FAKE_POWERSHELL), ("schtasks", FAKE_SCHTASKS)):
        (shim / name).write_bytes(text.encode("utf-8"))
        (shim / name).chmod(0o755)
    # 대본은 자기 위치에서 `.venv/Scripts/python.exe` 를 찾는다 — 작은 나무에 대본의 사본과
    # 이 시험을 돌리는 파이썬으로 가는 껍데기를 둔다(그래서 변이 시험의 사본 위에서도 돈다)
    tree = tmp_path / "tree"
    (tree / "scripts" / "acceptance").mkdir(parents=True)
    script = tree / "scripts" / "acceptance" / SCRIPT.name
    script.write_bytes(SCRIPT.read_bytes())
    launcher = tree / ".venv" / "Scripts"
    launcher.mkdir(parents=True)
    exe = Path(sys.executable).as_posix()
    shell = f'#!/usr/bin/env bash\nexec "{exe}" "$@"\n'
    (launcher / "python.exe").write_bytes(shell.encode("utf-8"))
    (launcher / "python.exe").chmod(0o755)
    home = tmp_path / "home"
    home.mkdir()
    data = tmp_path / "ProgramData"
    (data / "rcm").mkdir(parents=True)

    class Machine:
        programdata = data
        home_dir = home
        python_shim = launcher / "python.exe"
        log = tmp_path / "calls.log"
        folder = tmp_path / "after"

        def log_calls(self) -> None:
            """파이썬 껍데기를 바꾼다: JSON 을 읽는 `-c` 만 진짜로 돌리고, 나머지(`rcm` 명령 ·
            작업 지우기)는 부르는 줄만 적고 아무것도 하지 않는다 — 진짜 승인 창이 뜨지 않는다."""
            text = (
                "#!/usr/bin/env bash\n"
                f'case "$2" in *"import json"*) exec "{exe}" "$@" ;; esac\n'
                'echo "$@" >>"$FAKE_LOG"\n'
                'case "$2" in *urlopen*) exit 1 ;; esac\n'
                "exit 0\n"
            )
            self.python_shim.write_bytes(text.encode("utf-8"))

        def after_reboot(self, **env: str) -> tuple[int, str]:
            """`--after-reboot` 로 거두기까지 돌린다(서버는 없고, 승격 쪽은 껍데기다)."""
            self.log_calls()
            (self.folder / "out").mkdir(parents=True)
            state = "PORT=8899\nLABEL=com.example.rcm-test-m17pr7-x\nNAME=x\nBIND=0.0.0.0\n"
            (self.folder / "state.env").write_bytes(state.encode("utf-8"))
            done = subprocess.run(
                [BASH, str(script), "--after-reboot", str(self.folder)],
                env=self.env(FAKE_LOG=str(self.log), **env),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=120,
                stdin=subprocess.DEVNULL,
                check=False,
            )
            return done.returncode, done.stdout + done.stderr

        def calls(self) -> str:
            return self.log.read_text(encoding="utf-8") if self.log.exists() else ""

        def env(self, **env: str) -> dict[str, str]:
            return {
                **os.environ,
                "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}",
                "HOME": str(home),
                "PROGRAMDATA": str(data),
                **env,
            }

        def record(self, doc: dict) -> None:
            (data / "rcm" / "installed.json").write_text(json.dumps(doc), encoding="utf-8")

        def run(self, **env: str) -> tuple[int, str]:
            full = self.env(M17_DRY="1", M17_PORT="8851", M17_NAME="preflight", **env)
            done = subprocess.run(
                [BASH, str(script)],
                env=full,
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=60,
                stdin=subprocess.DEVNULL,
                check=False,
            )
            return done.returncode, done.stdout + done.stderr

    return Machine()


@needs_bash
def test_s4_a_machine_without_rcm_state_passes_the_preflight_and_makes_nothing(machine):
    code, text = machine.run()
    assert code == 0, text
    assert "dry run" in text and "nothing was made" in text
    assert not (machine.home_dir / ".local").exists()


@needs_bash
def test_s4_a_recorded_firewall_rule_stops_the_run_with_exit_2(machine):
    machine.record({"v": 1, "firewall": {"rules": [{"name": "rcm-mdns", "state": "created"}]}})
    code, text = machine.run()
    assert code == 2 and "installed.json lists rule rcm-mdns" in text, text
    assert "nothing was made" in text


@needs_bash
def test_s4_a_recorded_network_profile_stops_the_run_with_exit_2(machine):
    entry = {"guid": "{1A2B3C4D-5E6F-7081-92A3-B4C5D6E7F801}", "name": "Cafe"}
    machine.record({"v": 1, "network": {"profiles": [entry]}})
    code, text = machine.run()
    assert code == 2 and "installed.json lists network Cafe" in text, text


@needs_bash
def test_s4_an_installed_json_that_cannot_be_read_stops_the_run_too(machine):
    (machine.programdata / "rcm" / "installed.json").write_text("{not json", encoding="utf-8")
    code, text = machine.run()
    assert code == 2 and "installed.json lists ?" in text, text


@needs_bash
def test_s4_an_rcm_firewall_rule_stops_the_run_with_exit_2(machine):
    code, text = machine.run(FAKE_RULES="rcm-tcp-8787\n")
    assert code == 2 and "rcm-* firewall rules exist (rcm-tcp-8787)" in text, text


@needs_bash
def test_s4_the_production_server_task_stops_the_run_with_exit_2(machine):
    code, text = machine.run(FAKE_TASKS="other.task com.remote-ci-monitor.server")
    assert code == 2 and "com.remote-ci-monitor.server exists" in text, text
    assert not (machine.home_dir / ".local").exists()


@needs_bash
def test_s4_the_cleanup_does_not_revert_entries_this_run_did_not_make(machine):
    machine.record({"v": 1, "firewall": {"rules": [{"name": "Other-Rule", "state": "created"}]}})
    code, text = machine.after_reboot()
    assert "did not make" in text and "[rule Other-Rule]" in text, text
    assert "--revert-network" not in machine.calls()  # 되돌리기를 부르지 않았다
    assert code == 1


@needs_bash
def test_s4_the_cleanup_reverts_the_rules_this_run_made(machine):
    rules = [{"name": "rcm-tcp-8899"}, {"name": "rcm-mdns"}]
    machine.record({"v": 1, "firewall": {"rules": rules}})
    code, text = machine.after_reboot()
    assert "--revert-network" in machine.calls(), text
    assert "did not make" not in text


# ── R2-5 — 시작 전 검사가 읽지 못했을 때 열려 있으면 안 된다 ──────────────────────


@needs_bash
def test_r25_the_preflight_reads_the_firewall_so_that_only_not_found_means_none(machine, tmp_path):
    log = tmp_path / "ps.log"
    code, text = machine.run(FAKE_PS_LOG=str(log))
    assert code == 0, text
    command = log.read_text(encoding="utf-8")
    assert "-ErrorAction Stop" in command and "ObjectNotFound" in command, command
    assert "SilentlyContinue" not in command  # 읽기 실패를 「없다」로 삼키지 않는다


@needs_bash
def test_r25_a_firewall_read_that_fails_stops_the_run(machine):
    code, text = machine.run(FAKE_PS_EXIT="3")
    assert code == 2 and "cannot read the firewall rules" in text, text
    assert "nothing was made" in text


@needs_bash
def test_r25_a_scheduler_that_cannot_be_read_stops_the_run(machine):
    code, text = machine.run(FAKE_SCHTASKS_EXIT="1")
    assert code == 2 and "cannot read the scheduled tasks" in text, text
    assert not (machine.home_dir / ".local").exists()


@needs_bash
def test_r25_a_task_list_without_the_production_task_lets_the_run_go_on(machine):
    code, text = machine.run(FAKE_TASKS="com.remote-ci-monitor.server-two other.task")
    assert code == 0, text  # 이름이 한 글자라도 다르면 그 작업이 아니다


@needs_bash
@pytest.mark.parametrize(
    "doc",
    [
        pytest.param([], id="a-list"),
        pytest.param("text", id="a-string"),
        pytest.param({"v": 1, "firewall": []}, id="firewall-is-a-list"),
        pytest.param({"v": 1, "firewall": {"rules": {}}}, id="rules-is-a-dict"),
        pytest.param({"v": 1, "firewall": {"rules": ["rcm-mdns"]}}, id="a-rule-is-a-string"),
        pytest.param({"v": 1, "network": "x"}, id="network-is-a-string"),
        pytest.param({"v": 1, "network": {"profiles": None}}, id="profiles-is-null"),
    ],
)
def test_r25_an_installed_json_of_an_unexpected_shape_stops_the_run(machine, doc):
    machine.record(doc)
    code, text = machine.run()
    assert code == 2 and "installed.json lists ?" in text, text


@needs_bash
def test_r25_an_installed_json_with_no_entries_passes(machine):
    machine.record({"v": 1, "firewall": {"rules": []}, "network": {"profiles": []}})
    assert machine.run()[0] == 0
    machine.record({"v": 1})
    assert machine.run()[0] == 0


@needs_bash
@pytest.mark.parametrize("env", [{"FAKE_PS_EXIT": "3"}, {"FAKE_SCHTASKS_EXIT": "1"}])
def test_r25_a_cleanup_that_cannot_read_the_firewall_or_the_scheduler_does_not_pass(machine, env):
    machine.record({"v": 1, "firewall": {"rules": [{"name": "rcm-mdns"}]}})
    code, text = machine.after_reboot(**env)
    assert "PASS CLEANUP" not in text and "FAIL CLEANUP" in text, text
    assert code == 1
