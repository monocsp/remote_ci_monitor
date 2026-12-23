"""M17 PR7 — 실기 대본(`scripts/acceptance/m17_pr7_live.sh`)의 시작 전 검사 (S4).

대본은 거두는 단계에서 되돌리기를 하므로, 시작할 때 이 컴퓨터에 rcm 의 규칙 · 기록 · 서버 작업이
하나라도 있으면 아무것도 만들지 않고 종료 2 로 멈춰야 한다. 진짜 PowerShell · 작업 스케줄러 ·
방화벽은 건드리지 않는다: PATH 맨 앞에 가짜 `powershell.exe` · `schtasks` 를 두고, ProgramData 는
임시 폴더다. 시작 전 검사까지만 돈다(`M17_DRY=1`) — 승인 창도 서버도 없다.
"""

from __future__ import annotations

import json
import os
import re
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
GUID = "{1A2B3C4D-5E6F-7081-92A3-B4C5D6E7F801}"
#: 대본이 GUID 를 비교하려고 쓰는 꼴 — 중괄호 없이 소문자
NORM_GUID = "1a2b3c4d-5e6f-7081-92a3-b4c5d6e7f801"
#: 이 실행의 설정 경로(`state.env` 의 CONFIG)와 그 경로를 가리키는 진짜 작업 정의(R6 N8)
CONFIG = "C:\\x\\after\\server.toml"


def task_definition(config: str, *, user: str = "S-1-5-21-1-2-3-1001") -> str:
    from remote_ci_monitor.core import setup as core

    return core.task_xml(
        command="C:\\Py\\pythonw.exe",
        arguments=core.keeper_arguments(config, "serve"),
        user=user,
        label="com.example.rcm-test-m17pr7-x",
        role="server",
    ).decode("utf-16")


#: 등록 때 저장한 작업 정의 — 이 실행의 설정 파일을 정확히 가리킨다
OURS = task_definition(CONFIG)
#: 등록한 작업이 있다고 state.env 에 남은 것
REGISTERED = f"REGISTERED=1\nCONFIG='{CONFIG}'\n"
needs_bash = pytest.mark.skipif(BASH is None, reason="the live script needs bash")

FAKE_POWERSHELL = (
    "#!/usr/bin/env bash\n"
    'case "$*" in *LastBootUpTime*)\n'
    '  [ -z "${FAKE_BOOT_EXIT:-}" ] || exit "$FAKE_BOOT_EXIT"\n'
    "  printf '%s\\n' \"${FAKE_BOOT:-}\"; exit 0 ;; esac\n"
    '[ -z "${FAKE_PS_LOG:-}" ] || printf \'%s\\n\' "$*" >>"$FAKE_PS_LOG"\n'
    # `-File rules.ps1` 은 규칙 JSON 줄들(설정이 돈 뒤에만), `-File profiles.ps1` 은 망 프로필들
    'case "$*" in *rules.ps1*)\n'
    '  [ -f "$FAKE_STATE/setup-ran" ] || exit "${FAKE_PS_EXIT:-0}"\n'
    '  [ ! -f "$FAKE_STATE/reverted" ] || exit 0\n'
    '  n=$(cat "$FAKE_STATE/setups" 2>/dev/null || echo 0)\n'
    '  if [ "$n" -ge 2 ] && [ -n "${FAKE_RULES_JSON_2:-}" ];'
    " then printf '%s' \"$FAKE_RULES_JSON_2\"\n"
    "  else printf '%s' \"${FAKE_RULES_JSON:-}\"; fi\n"
    '  exit "${FAKE_PS_EXIT:-0}" ;; esac\n'
    'case "$*" in *profiles.ps1*)\n'
    # 셋째 setup(물음을 거친 것) 뒤부터 되돌리기 전까지는 FAKE_PROFILES_ANSWERED 가 있으면 그것이다
    '  n=$(cat "$FAKE_STATE/setups" 2>/dev/null || echo 0)\n'
    '  if [ "$n" -ge 3 ] && [ ! -f "$FAKE_STATE/reverted" ]'
    ' && [ -n "${FAKE_PROFILES_ANSWERED:-}" ];'
    " then printf '%s' \"$FAKE_PROFILES_ANSWERED\"\n"
    "  else printf '%s' \"${FAKE_PROFILES:-}\"; fi\n"
    '  exit "${FAKE_PROFILES_EXIT:-${FAKE_PS_EXIT:-0}}" ;; esac\n'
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
    # `/Query /TN <라벨> /XML`: 첫 질의는 FAKE_TASK_XML, 다음부터는 FAKE_TASK_XML_2(없으면 같은 것).
    # FAKE_TASK_QUERY_EXIT 가 있으면 읽지 못한다
    # 대기 워커 작업의 정의는 FAKE_WORKER_XML 이고 FAKE_WORKER_QUERY_EXIT 면 읽지 못한다
    'case "$*" in *"/TN com.remote-ci-monitor.worker /XML"*)\n'
    '  [ -z "${FAKE_WORKER_QUERY_EXIT:-}" ] || exit "$FAKE_WORKER_QUERY_EXIT"\n'
    "  printf '%s' \"${FAKE_WORKER_XML:-}\"; exit 0 ;; esac\n"
    'case "$*" in *"/XML"*)\n'
    '  [ -z "${FAKE_TASK_QUERY_EXIT:-}" ]'
    ' || { echo "ERROR: cannot read" >&2; exit "$FAKE_TASK_QUERY_EXIT"; }\n'
    '  n=$(cat "$FAKE_STATE/xml-count" 2>/dev/null || echo 0)\n'
    '  echo $((n + 1)) >"$FAKE_STATE/xml-count"\n'
    '  [ "$n" = 0 ] || [ -z "${FAKE_TASK_QUERY_EXIT_2:-}" ] || exit "$FAKE_TASK_QUERY_EXIT_2"\n'
    '  if [ "$n" = 0 ]; then printf \'%s\' "${FAKE_TASK_XML:-}"\n'
    "  else printf '%s' \"${FAKE_TASK_XML_2:-${FAKE_TASK_XML:-}}\"; fi\n"
    "  exit 0 ;; esac\n"
    'case "$*" in *"/TN"*) exit 1 ;; esac\n'
    # 목록: FAKE_TASKS 는 늘 있고, FAKE_TASKS_AFTER 는 setup 이 돈 뒤에 생긴다. 지우기가 불린 이름은
    # 빠진다(FAKE_KEEP_TASKS 에 든 이름은 지워도 남는다)
    "row() {\n"
    '  case " ${FAKE_KEEP_TASKS:-} " in *" $1 "*) ;;\n'
    '  *) ! grep -qF "\'$1\'" "$FAKE_STATE/removed" 2>/dev/null || return 0 ;; esac\n'
    '  printf \'"\\\\%s","N/A","Ready"\\r\\n\' "$1"\n'
    "}\n"
    'for t in ${FAKE_TASKS:-}; do row "$t"; done\n'
    'if [ -f "$FAKE_STATE/setup-ran" ]; then\n'
    '  for t in ${FAKE_TASKS_AFTER:-}; do row "$t"; done\n'
    "fi\n"
    "exit 0\n"
)


#: 맥에서 부른 `curl` 이 받는 상태 — FAKE_SSH_CODE 가 없으면 200
FAKE_SSH = '#!/usr/bin/env bash\necho "${FAKE_SSH_CODE:-200}"\n'


@pytest.fixture
def machine(tmp_path):
    """가짜 컴퓨터. `run(**env)` 가 시작 전 검사까지 돌려 (종료 코드, 글)을 준다."""
    shim = tmp_path / "shim"
    shim.mkdir()
    for name, text in (
        ("powershell.exe", FAKE_POWERSHELL),
        ("schtasks", FAKE_SCHTASKS),
        ("ssh", FAKE_SSH),
    ):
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
    fake_state = tmp_path / "fakestate"
    fake_state.mkdir()
    # 어댑터 · 기본 경로를 읽는 rcm 의 바닥 두 함수만 시험이 정한다 — 그 위의 고르는 길은 진짜다
    fake_py = tmp_path / "fakepy"
    fake_py.mkdir()
    (fake_py / "sitecustomize.py").write_text(
        "import os\n"
        "from remote_ci_monitor import setup\n"
        "setup._bind_index = lambda host: int(os.environ['FAKE_BIND_INDEX']) "
        "if os.environ.get('FAKE_BIND_INDEX') else None\n"
        "setup._counted_indexes = lambda: "
        "[int(i) for i in os.environ.get('FAKE_COUNTED', '').split()]\n",
        encoding="utf-8",
    )
    source = str(ROOT / "src")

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
                # rcm 의 진짜 코드를 부르는 `-c`(인터페이스 고르기 · 작업 정의 견주기)는
                # 진짜로 돌리되, 바깥 세계(어댑터 · 기본 경로)는 시험이 정한다(sitecustomize)
                f'pyenv="PYTHONPATH=$FAKE_PYPATH"; py="{exe}"\n'
                'case "$2" in *server_interface*) exec env "$pyenv" "$py" "$@" ;; esac\n'
                'case "$2" in *task_facts*) exec env "$pyenv" "$py" "$@" ;; esac\n'
                f'case "$2" in *"import json"*) exec "{exe}" "$@" ;; esac\n'
                # 두 부팅 시각을 견주는 `-c`(same_boot)도 진짜로 돌린다
                f'case "$2" in *total_seconds*) exec "{exe}" "$@" ;; esac\n'
                'echo "$@" >>"$FAKE_LOG"\n'
                'case "$*" in *--revert-network*)\n'
                '  [ "${FAKE_REVERT_EXIT:-0}" != 0 ] || touch "$FAKE_STATE/reverted"\n'
                '  exit "${FAKE_REVERT_EXIT:-0}" ;; esac\n'
                'case "$2" in *remove_service*) echo "$2" >>"$FAKE_STATE/removed" ;; esac\n'
                # `rcm setup`: 처음은 FAKE_SETUP_EXIT, 다시 실행은 FAKE_RERUN_EXIT 로 끝난다
                'case "$3" in setup) touch "$FAKE_STATE/setup-ran"\n'
                '  n=$(cat "$FAKE_STATE/setups" 2>/dev/null || echo 0)\n'
                '  echo $((n + 1)) >"$FAKE_STATE/setups"\n'
                '  [ "$n" = 0 ] && exit "${FAKE_SETUP_EXIT:-0}"\n'
                '  exit "${FAKE_RERUN_EXIT:-0}" ;; esac\n'
                'case "$2" in *remove_service*) [ -z "${FAKE_REMOVE_OUT:-}" ]'
                ' || echo "$FAKE_REMOVE_OUT" ;; esac\n'
                'case "$2" in *urlopen*)\n'
                '  n=$(cat "$FAKE_COUNT" 2>/dev/null || echo 0); echo $((n + 1)) >"$FAKE_COUNT"\n'
                '  [ "$n" -lt "${FAKE_HEALTH_UP:-0}" ] && exit 0; exit 1 ;;\n'
                "esac\n"
                "exit 0\n"
            )
            self.python_shim.write_bytes(text.encode("utf-8"))

        def after_reboot(
            self,
            state_extra: str = "",
            summary: str = "",
            baseline: str | None = None,
            task_xml: str | None = None,
            **env: str,
        ) -> tuple[int, str]:
            """`--after-reboot` 로 거두기까지 돌린다(서버는 없고, 승격 쪽은 껍데기다).
            `summary` 는 첫 실행이 남긴 판정 줄, `baseline` 은 시작 때의 망 범주 목록, `task_xml`
            은 등록 때 저장한 작업 정의다."""
            self.log_calls()
            (self.folder / "out").mkdir(parents=True)
            if task_xml is not None:
                (self.folder / "out" / "task.xml").write_text(task_xml, encoding="utf-8")
            if summary:
                (self.folder / "out" / "summary.txt").write_text(summary, encoding="utf-8")
            if baseline is not None:
                (self.folder / "out" / "profiles0.jsonl").write_text(baseline, encoding="utf-8")
            state = "PORT=8899\nLABEL=com.example.rcm-test-m17pr7-x\nNAME=x\nBIND=0.0.0.0\n"
            state += state_extra
            (self.folder / "state.env").write_bytes(state.encode("utf-8"))
            done = subprocess.run(
                [BASH, str(script), "--after-reboot", str(self.folder)],
                env=self.env(FAKE_LOG=str(self.log), FAKE_COUNT=str(self.log) + ".n", **env),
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

        label = "com.example.rcm-test-m17pr7-fullrun"

        def config_path(self) -> str:
            """대본이 이 실행의 설정 파일로 정하는 경로 — 대본과 같은 `cygpath -w` 로 센다."""
            done = subprocess.run(
                [
                    BASH,
                    "-c",
                    'p="$HOME/.local/share/rcm-devtest-m17pr7-fullrun/server.toml"; '
                    'if command -v cygpath >/dev/null 2>&1; then cygpath -w "$p";'
                    ' else echo "$p"; fi',
                ],
                env=self.env(),
                capture_output=True,
                text=True,
                encoding="utf-8",
                timeout=30,
                check=True,
            )
            return done.stdout.strip()

        def answer_at_a_terminal(self) -> None:
            """시험에는 터미널이 없다 — 대본 사본의 터미널 검사 하나만 지운다. 답은 `full_run` 의
            `answers` 가 표준 입력으로 준다."""
            copy = script.read_bytes()
            check = b"[ ! -t 0 ] || [ ! -t 1 ]"
            assert copy.count(check) == 1
            script.write_bytes(copy.replace(check, b"false"))

        def removed(self) -> list[str]:
            """지우기가 불린 작업 라벨 — 부른 순서대로."""
            found = fake_state / "removed"
            logged = found.read_text(encoding="utf-8") if found.exists() else ""
            return re.findall(r"remove_service\('([^']*)'", logged)

        def full_run(self, answers: str = "", **env: str) -> tuple[int, str]:
            """정상 길(시작 전 검사 · 등록 · 다시 실행 · 거두기)을 끝까지 돌린다. 승격 쪽은 껍데기고
            터미널이 없어 WM44 · WM90 은 UNKNOWN 이다. 어댑터 · 작업 · 규칙은 시험이 정한 가짜다."""
            self.log_calls()
            defaults = {
                "FAKE_LOG": str(self.log),
                "FAKE_COUNT": str(self.log) + ".n",
                "M17_PORT": "8851",
                "M17_NAME": "fullrun",
                "FAKE_BOOT": "2026-12-01T00:00:00Z",
                "FAKE_TASKS_AFTER": self.label,
                "FAKE_HEALTH_UP": "1",
            }
            typed = tmp_path / "answers.txt"
            typed.write_bytes(answers.encode("utf-8"))  # 줄 끝은 LF 그대로 — `read` 가 읽는다
            with typed.open("rb") as keyboard:
                done = subprocess.run(
                    [BASH, str(script)],
                    env=self.env(**{**defaults, **env}),
                    capture_output=True,
                    text=True,
                    encoding="utf-8",
                    timeout=120,
                    stdin=keyboard,
                    check=False,
                )
            return done.returncode, done.stdout + done.stderr

        def env(self, **env: str) -> dict[str, str]:
            return {
                **os.environ,
                "PATH": f"{shim}{os.pathsep}{os.environ['PATH']}",
                "HOME": str(home),
                "PROGRAMDATA": str(data),
                "M17_SSH_CMD": str(shim / "ssh"),
                "FAKE_STATE": str(fake_state),
                "FAKE_PYPATH": os.pathsep.join([source, str(fake_py)]),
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
    entry = {"guid": GUID, "name": "Cafe"}
    machine.record({"v": 1, "network": {"profiles": [entry]}})
    code, text = machine.run()
    assert code == 2 and f"installed.json lists network {NORM_GUID} Cafe" in text, text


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
    # 운영 작업을 찾는 사전 검사가 먼저 멈춘다 — 시험 라벨을 찾는 뒤의 검사가 아니다
    assert "to look for the production task" in text, text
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
@pytest.mark.parametrize(
    ("env", "word"),
    [
        ({"FAKE_PS_EXIT": "3"}, "rules(unreadable)"),
        ({"FAKE_SCHTASKS_EXIT": "1"}, "task(unreadable)"),
    ],
)
def test_r25_a_cleanup_that_cannot_read_the_firewall_or_the_scheduler_does_not_pass(
    machine, env, word
):
    # 기록은 비었고 망의 범주도 그대로다 — 남는 것이 없는 컴퓨터에서 못 읽은 것만 이유로 실패한다
    code, text = machine.after_reboot(baseline="", **env)
    assert "PASS CLEANUP" not in text and "FAIL CLEANUP" in text, text
    assert word in text.split("FAIL CLEANUP", 1)[1].splitlines()[0], text
    assert code == 1


# ── R4 Group 4 — 실기 대본이 틀린 초록을 내지 않는다(A1 ~ A6) ───────────────────────


@needs_bash
def test_a6_a_test_label_that_is_already_registered_stops_the_run_with_exit_2(machine):
    code, text = machine.run(FAKE_TASKS="com.example.rcm-test-m17pr7-preflight")
    assert code == 2 and "already exists" in text and "nothing was made" in text, text
    assert not (machine.home_dir / ".local").exists()


@needs_bash
def test_a6_the_cleanup_deletes_only_a_task_this_run_registered(machine):
    # 작업 정의는 이 실행의 것이 맞다 — 그래도 등록했다는 표시(REGISTERED)가 없으면 지우지 않는다
    code, text = machine.after_reboot(
        state_extra=f"CONFIG='{CONFIG}'\n", baseline="", task_xml=OURS, FAKE_TASK_XML=OURS
    )
    assert "remove_service" not in machine.calls(), text


@needs_bash
def test_a6_the_cleanup_deletes_the_task_it_registered(machine):
    code, text = machine.after_reboot(
        state_extra=REGISTERED, baseline="", task_xml=OURS, FAKE_TASK_XML=OURS
    )
    assert "remove_service" in machine.calls(), text


@needs_bash
def test_a2_a_revert_that_fails_makes_the_cleanup_fail(machine):
    code, text = machine.after_reboot(baseline="", FAKE_REVERT_EXIT="1")
    assert "FAIL CLEANUP" in text and "revert(exit 1)" in text, text
    assert code == 1


@needs_bash
def test_a2_a_network_category_that_was_not_put_back_makes_the_cleanup_fail(machine):
    before = '{"name":"Cafe","index":7,"category":"Public"}\n'
    code, text = machine.after_reboot(baseline=before)  # 가짜 PowerShell 은 빈 목록을 읽는다
    assert "FAIL CLEANUP" in text and "network-categories" in text, text
    assert code == 1


@needs_bash
def test_a2_a_cleanup_with_no_baseline_cannot_vouch_for_the_networks(machine):
    code, text = machine.after_reboot()
    assert "FAIL CLEANUP" in text and "network-baseline(missing)" in text, text


@needs_bash
def test_a2_a_clean_cleanup_passes(machine):
    code, text = machine.after_reboot(baseline="")
    assert "PASS CLEANUP" in text, text


@needs_bash
def test_a3_a_network_entry_this_run_did_not_make_is_not_reverted(machine):
    machine.record({"v": 1, "network": {"profiles": [{"name": "Cafe", "guid": GUID}]}})
    code, text = machine.after_reboot(baseline="")
    assert "did not make" in text and f"[network {NORM_GUID} Cafe]" in text, text
    assert "--revert-network" not in machine.calls() and code == 1


@needs_bash
def test_a3_the_network_this_run_changed_is_reverted(machine):
    machine.record({"v": 1, "network": {"profiles": [{"name": "Cafe", "guid": GUID}]}})
    code, text = machine.after_reboot(state_extra=f"MADE_NET={NORM_GUID}\\ Cafe\n", baseline="")
    assert "--revert-network" in machine.calls(), text
    assert "did not make" not in text


@needs_bash
def test_a4_a_pending_unknown_is_replaced_by_the_pass_after_the_reboot(machine):
    first = "PASS WM39 up\nUNKNOWN WM40 waiting for the reboot\n"
    state = "M17_LAN_IP=192.0.2.9\nM17_MAC_SSH=me@mac\nBOOT0=2026-12-01T00:00:00Z\n"
    code, text = machine.after_reboot(
        state_extra=state,
        summary=first,
        baseline="",
        FAKE_HEALTH_UP="1",
        FAKE_BOOT="2026-12-20T00:00:00Z",
    )
    assert "PASS WM40" in text and "PASS CLEANUP" in text, text
    assert code == 0, text  # 같은 항목의 마지막 판정이 이긴다


@needs_bash
def test_a4_a_fail_that_is_the_latest_verdict_still_fails(machine):
    code, text = machine.after_reboot(summary="FAIL WM43 rules differ\n", baseline="")
    assert code == 1, text


def _script_text() -> str:
    return SCRIPT.read_text(encoding="utf-8")


def test_a5_the_interactive_part_checks_both_rules_and_the_warning():
    """터미널이 있어야 도는 줄들 — 대본을 터미널 없이 돌리는 시험은 닿지 못한다. 고르는 길은
    `test_m17_pr7_round6_live.py` 가 대본을 돌려 본다(R6 N13)."""
    text = _script_text()
    assert "scode=$?" in text and "rules-changed" in text and "missing($need)" in text
    assert "no-reachability-warning" in text
    assert '| sed -n 1p)\nif [ -z "$pub" ]' not in text  # 첫 Public 망을 고르지 않는다


# ── R5 Group F — 실기 대본의 소유 증거 · 읽기 실패 · 재부팅 ────────────────────────────────────


def _section(start: str, end: str) -> str:
    text = _script_text()
    head = text.index(start)
    return text[head : text.index(end, head)]


def test_r5f_the_profile_query_stops_on_an_error_and_reads_the_adapter_guid():
    section = _section('cat >"$OUT/profiles.ps1"', "\nEOF\n")
    assert "$ErrorActionPreference = 'Stop'" in section and "SilentlyContinue" not in section
    assert "InterfaceGuid" in section and "guid" in section


@needs_bash
def test_r5f_a_profile_read_that_fails_does_not_pass_the_cleanup(machine):
    code, text = machine.after_reboot(baseline="", FAKE_PS_EXIT="3")
    assert "PASS CLEANUP" not in text and "networks(unreadable)" in text, text


@needs_bash
def test_r5f_the_network_is_owned_by_its_guid_and_name_not_by_the_name_alone(machine):
    other = "{00000000-0000-0000-0000-000000000009}"
    machine.record({"v": 1, "network": {"profiles": [{"name": "Cafe", "guid": other}]}})
    code, text = machine.after_reboot(state_extra=f"MADE_NET={NORM_GUID}\\ Cafe\n", baseline="")
    assert "did not make" in text and "--revert-network" not in machine.calls(), text


@needs_bash
def test_r5f_an_ambiguous_ownership_refuses_the_cleanup(machine):
    machine.record({"v": 1, "network": {"profiles": [{"name": "Cafe", "guid": GUID}]}})
    code, text = machine.after_reboot(state_extra="MADE_NET=?\n", baseline="")
    assert "which one this run changed is ambiguous" in text, text
    assert "--revert-network" not in machine.calls(), text
    assert "FAIL CLEANUP" in text and code == 1


def test_r5f_the_ownership_is_taken_from_the_record_before_and_after_the_question():
    text = _script_text()
    assert "record-before.txt" in text and "record-after.txt" in text
    assert "comm -13" in text and "MADE_NET=$netname" not in text


@needs_bash
def test_r5f_a_task_without_saved_evidence_of_this_run_is_not_deleted(machine):
    code, text = machine.after_reboot(state_extra="REGISTERED=1\n", baseline="")
    assert "remove_service" not in machine.calls(), text
    assert "FAIL CLEANUP" in text and "registration-evidence" in text, text


@needs_bash
def test_r5f_a_saved_definition_of_another_folder_is_not_evidence(machine):
    elsewhere = task_definition("C:\\other\\place\\server.toml")
    code, text = machine.after_reboot(
        state_extra=REGISTERED, baseline="", task_xml=elsewhere, FAKE_TASK_XML=elsewhere
    )
    assert "remove_service" not in machine.calls(), text
    assert "registration-evidence" in text


@needs_bash
def test_r5f_an_error_while_removing_the_task_is_part_of_the_verdict(machine):
    code, text = machine.after_reboot(
        state_extra=REGISTERED,
        baseline="",
        task_xml=OURS,
        FAKE_TASK_XML=OURS,
        FAKE_REMOVE_OUT="cannot delete the task: access is denied",
    )
    assert "FAIL CLEANUP" in text and "task-removal" in text and "access is denied" in text, text
    assert code == 1


def test_r5f_the_registration_is_saved_when_it_happens():
    text = _script_text()
    assert 'schtasks /Query /TN "$LABEL" /XML' in text and "task.xml" in text
    assert "setup-exit" in text


def _reboot(machine, **kw):
    state = "M17_LAN_IP=192.0.2.9\nM17_MAC_SSH=me@mac\n" + kw.pop("state", "")
    return machine.after_reboot(
        state_extra=state, summary="UNKNOWN WM40 waiting\n", baseline="", FAKE_HEALTH_UP="1", **kw
    )


@needs_bash
def test_r5f_a_server_that_answers_on_the_same_boot_is_not_a_reboot_pass(machine):
    code, text = _reboot(
        machine, state="BOOT0=2026-12-20T00:00:00Z\n", FAKE_BOOT="2026-12-20T00:00:00Z"
    )
    assert "PASS WM40" not in text and "UNKNOWN WM40" in text and "재부팅되지 않았다" in text, text
    assert code == 3


@needs_bash
def test_r5f_a_boot_time_that_differs_by_a_fraction_of_a_second_is_the_same_boot(machine):
    """Windows 는 LastBootUpTime 을 읽을 때마다 계산해서 같은 부팅에서도 소수점 아래가 달라진다.
    2026-12-23 실기에서 재부팅하지 않은 PC 가 이 차이로 WM40 PASS 를 받았다 — 그 두 값이다."""
    code, text = _reboot(
        machine,
        state="BOOT0=2026-12-11T15:14:36.9559180Z\n",
        FAKE_BOOT="2026-12-11T15:14:36.9564970Z",
    )
    assert "PASS WM40" not in text and "UNKNOWN WM40" in text and "재부팅되지 않았다" in text, text
    assert code == 3


@needs_bash
def test_r5f_a_boot_time_days_later_is_another_boot(machine):
    code, text = _reboot(
        machine,
        state="BOOT0=2026-12-11T15:14:36.9559180Z\n",
        FAKE_BOOT="2026-12-23T00:20:00.1234567Z",
    )
    assert "UNKNOWN WM40 waiting" in text and "재부팅되지 않았다" not in text, text


@needs_bash
def test_r5f_a_run_without_a_saved_boot_time_cannot_pass_the_reboot_check(machine):
    code, text = _reboot(machine, FAKE_BOOT="2026-12-20T00:00:00Z")
    assert "PASS WM40" not in text and "UNKNOWN WM40" in text and code == 3, text


@needs_bash
def test_r5f_a_boot_time_that_cannot_be_read_cannot_pass_the_reboot_check(machine):
    code, text = _reboot(machine, state="BOOT0=2026-12-01T00:00:00Z\n", FAKE_BOOT_EXIT="1")
    assert "PASS WM40" not in text and "UNKNOWN WM40" in text, text


def test_r5f_the_boot_time_is_saved_when_the_run_starts():
    text = _script_text()
    assert "LastBootUpTime" in text and "BOOT0=" in text


# ── R9 — 대기 워커 작업(PR9b D3)과 Private 으로 바꾼 뒤의 WM108 ─────────────────────────────

WORKER_LABEL = "com.remote-ci-monitor.worker"
WORKER_CONFIG = "C:\\x\\after\\worker.toml"
#: 첫 실행이 시작 전 검사에서 대기 워커 작업이 없음을 보았다고 적은 것
REGISTERED_AND_FREE = REGISTERED + "WORKER_FREE=1\n"


def worker_definition(config: str) -> str:
    """setup 이 등록만 해 두는 대기 워커 작업의 정의."""
    from remote_ci_monitor.core import setup as core

    return core.task_xml(
        command="C:\\Py\\pythonw.exe",
        arguments=core.keeper_arguments(config, "worker", standby=True),
        user="S-1-5-21-1-2-3-1001",
        label=WORKER_LABEL,
        role="worker",
    ).decode("utf-16")


def _cleanup_line(text: str) -> str:
    return next(line for line in text.splitlines() if line.startswith(("PASS CLEANUP", "FAIL CL")))


def _run_with_both_tasks(machine, worker_xml: str | None = None, **env: str) -> tuple[int, str]:
    config = machine.config_path()
    if worker_xml is None:
        worker_xml = worker_definition(config.replace("server.toml", "worker.toml"))
    return machine.full_run(
        FAKE_TASKS_AFTER=f"{machine.label} {WORKER_LABEL}",
        FAKE_TASK_XML=task_definition(config),
        FAKE_WORKER_XML=worker_xml,
        **env,
    )


@needs_bash
def test_r9_the_preflight_refuses_a_standby_worker_task_that_is_already_there(machine):
    code, text = machine.run(FAKE_TASKS=f"other.task {WORKER_LABEL}")
    assert code == 2 and f"the task {WORKER_LABEL} exists" in text, text
    assert "nothing was made" in text
    assert not (machine.home_dir / ".local").exists()


@needs_bash
def test_r9_a_run_that_made_both_tasks_removes_both_and_passes_the_cleanup(machine):
    code, text = _run_with_both_tasks(machine)
    assert machine.removed() == [machine.label, WORKER_LABEL], text
    assert _cleanup_line(text).startswith("PASS CLEANUP"), text
    state = machine.home_dir / ".local/share/rcm-devtest-m17pr7-fullrun/state.env"
    assert "WORKER_FREE=1" in state.read_text(encoding="utf-8").splitlines()


@needs_bash
def test_r9_a_run_that_made_no_worker_task_still_passes_the_cleanup(machine):
    code, text = machine.full_run(FAKE_TASK_XML=task_definition(machine.config_path()))
    assert machine.removed() == [machine.label], text
    assert _cleanup_line(text).startswith("PASS CLEANUP"), text


@needs_bash
def test_r9_a_worker_task_of_another_folder_is_left_and_fails_the_cleanup(machine):
    other = worker_definition("C:\\other\\place\\worker.toml")
    code, text = _run_with_both_tasks(machine, other)
    assert machine.removed() == [machine.label], text
    assert "worker-task-evidence(elsewhere)" in _cleanup_line(text), text
    assert _cleanup_line(text).startswith("FAIL CLEANUP") and code == 1


@needs_bash
def test_r9_a_worker_task_definition_that_cannot_be_read_is_left_and_fails(machine):
    code, text = _run_with_both_tasks(machine, FAKE_WORKER_QUERY_EXIT="1")
    assert machine.removed() == [machine.label], text
    assert "worker-task-evidence(unreadable)" in _cleanup_line(text), text
    assert _cleanup_line(text).startswith("FAIL CLEANUP")


@needs_bash
def test_r9_a_worker_task_still_listed_after_the_removal_fails_the_cleanup(machine):
    code, text = _run_with_both_tasks(machine, FAKE_KEEP_TASKS=WORKER_LABEL)
    assert machine.removed() == [machine.label, WORKER_LABEL], text
    line = _cleanup_line(text)
    assert line.startswith("FAIL CLEANUP") and re.search(r" worker-task(?=[ (])", line), line
    assert code == 1


@needs_bash
def test_r9_an_error_while_removing_the_worker_task_is_part_of_the_verdict(machine):
    code, text = machine.after_reboot(
        state_extra=REGISTERED_AND_FREE,
        baseline="",
        task_xml=OURS,
        FAKE_TASK_XML=OURS,
        FAKE_TASKS=WORKER_LABEL,
        FAKE_WORKER_XML=worker_definition(WORKER_CONFIG),
        FAKE_REMOVE_OUT="cannot delete the task: access is denied",
    )
    line = _cleanup_line(text)
    assert "worker-task-removal(cannot delete the task: access is denied" in line, line


@needs_bash
def test_r9_the_cleanup_after_a_reboot_removes_the_worker_task_on_the_same_evidence(machine):
    code, text = machine.after_reboot(
        state_extra=REGISTERED_AND_FREE,
        baseline="",
        task_xml=OURS,
        FAKE_TASK_XML=OURS,
        FAKE_TASKS=f"com.example.rcm-test-m17pr7-x {WORKER_LABEL}",
        FAKE_WORKER_XML=worker_definition(WORKER_CONFIG),
    )
    assert machine.removed() == ["com.example.rcm-test-m17pr7-x", WORKER_LABEL], text
    assert _cleanup_line(text).startswith("PASS CLEANUP"), text


@needs_bash
def test_r9_a_first_run_that_did_not_look_for_the_worker_task_gives_no_evidence(machine):
    """옛 하네스가 남긴 state.env — 셸에 남은 값도 증거가 아니다."""
    code, text = machine.after_reboot(
        state_extra=REGISTERED,
        baseline="",
        task_xml=OURS,
        FAKE_TASK_XML=OURS,
        FAKE_TASKS=WORKER_LABEL,
        FAKE_WORKER_XML=worker_definition(WORKER_CONFIG),
        WORKER_FREE="1",
    )
    assert WORKER_LABEL not in machine.removed(), text
    assert "worker-task-evidence(none)" in _cleanup_line(text), text


@needs_bash
def test_r9_a_task_list_that_cannot_be_read_does_not_vouch_for_the_worker_task(machine):
    code, text = machine.after_reboot(baseline="", FAKE_SCHTASKS_EXIT="1")
    assert "worker-task-list(unreadable)" in _cleanup_line(text), text


def _answered_run(
    machine, answer: str, *, typed: str, after: str = "Private", **env: str
) -> tuple[int, str]:
    """Public 망에서 시작해 물음에 `answer` 로 답하는 전체 실행. 물음 뒤의 범주는 `after` 다."""
    public = f'{{"name":"Cafe","index":7,"guid":"{GUID}","category":"Public"}}\n'
    rules = "".join(
        json.dumps(
            {"name": name, "program": "Any", "profile": "Domain, Private"}, separators=(",", ":")
        )
        + "\n"
        for name in ("rcm-tcp-8851", "rcm-mdns")
    )
    machine.answer_at_a_terminal()
    return machine.full_run(
        answers=typed,
        FAKE_TASK_XML=task_definition(machine.config_path()),
        FAKE_PROFILES=public,
        FAKE_PROFILES_ANSWERED=public.replace("Public", after),
        FAKE_COUNTED="7",
        FAKE_RULES_JSON=rules,
        M17_ANSWER=answer,
        M17_LAN_IP="192.0.2.9",
        M17_MAC_SSH="me@mac",
        **env,
    )


def _verdicts(text: str, item: str) -> list[str]:
    """`item` 의 판정 줄들 — 화면에 한 번, 끝의 요약에 한 번 더 나온다. 요약만 센다."""
    summary = text.split("summary.txt\n", 1)[1]
    return [
        line.split()[0]
        for line in summary.splitlines()
        if line.split()[1:2] == [item] and line.split()[0] in ("PASS", "FAIL", "UNKNOWN")
    ]


@needs_bash
def test_r9_wm108_is_asked_again_once_the_network_became_private(machine):
    code, text = _answered_run(machine, "y", typed="y\n")
    assert _verdicts(text, "WM90") == ["PASS"], text
    assert _verdicts(text, "WM108") == ["UNKNOWN", "PASS"], text
    assert _cleanup_line(text).startswith("PASS CLEANUP"), text


@needs_bash
def test_r9_wm108_fails_when_the_mac_gets_no_200_after_the_change(machine):
    code, text = _answered_run(machine, "y", typed="y\n", FAKE_SSH_CODE="000")
    assert _verdicts(text, "WM108") == ["UNKNOWN", "FAIL"], text
    assert "HTTP 000" in text, text


@needs_bash
def test_r9_wm108_stays_unknown_when_the_answer_was_no(machine):
    code, text = _answered_run(machine, "n", typed="y\ny\n", after="Public")
    assert _verdicts(text, "WM90") == ["PASS"], text
    assert _verdicts(text, "WM108") == ["UNKNOWN"], text


@needs_bash
def test_r9_wm108_stays_unknown_when_wm90_did_not_pass(machine):
    code, text = _answered_run(machine, "y", typed="y\n", after="Public")
    assert _verdicts(text, "WM90") == ["FAIL"], text
    assert _verdicts(text, "WM108") == ["UNKNOWN"], text
