"""M17 PR7 — `install.register_service` · `restart_service` · `remove_service` 의 작업 스케줄러 갈래
(`docs/m17-workplan.md` §4.5 · F23 · RC15).

바깥 세계는 가짜다: 작업 스케줄러 호출(`SYSTEM.run`), 승격 한 번(`SYSTEM.elevate`), 승격된
`cmd`(`SYSTEM.run_elevated`), 등록된 작업 읽기(`SYSTEM.task_xml`)가 모두 이 파일의 기록기다.
진짜 `schtasks` · UAC 는 부르지 않는다.
"""

from __future__ import annotations

import ntpath
from pathlib import Path

import pytest

from remote_ci_monitor import elevated, install
from remote_ci_monitor.core import setup as core

ME = "S-1-5-21-1-2-3-1001"
OTHER = "S-1-5-21-1-2-3-2002"
PYTHONW = r"C:\Tools\rcm venv\Scripts\pythonw.exe"
SERVER = "com.remote-ci-monitor.server"
WORKER = "com.remote-ci-monitor.worker"
SERVE_ARGS = (
    "-m",
    "remote_ci_monitor.worker_keeper",
    "--role",
    "serve",
    "--config",
    r"C:\c\s.toml",
)
WORKER_ARGS = ("-m", "remote_ci_monitor.worker_keeper", "--config", r"C:\c\w.toml")


def task_bytes(label=SERVER, arguments=SERVE_ARGS, command=PYTHONW, user=ME) -> bytes:
    role = "server" if "--role" in arguments else "worker"
    return core.task_xml(command=command, arguments=arguments, user=user, label=label, role=role)


class Wire:
    """`install.System` 의 가짜 — 부른 것을 모두 적는다."""

    def __init__(self) -> None:
        self.runs: list[list[str]] = []
        self.requests: list[elevated.Request] = []
        self.elevated_cmds: list[tuple[str, str]] = []
        self.tasks: dict[str, bytes] = {}
        self.codes: dict[str, int] = {}  # "/Run" → 종료 코드
        self.outcome = elevated.Outcome(0, ["registered the task"], done=["registered"])
        self.cmd_code = 0
        self.read_error: OSError | None = None
        self.states: dict[str, str | None] = {}  # 작업 이름 → 읽히는 상태. 없으면 Ready
        self.elevated_ends = False  # 승격된 /End 가 작업을 멈추나
        self.lag = 0  # 이 번은 /End 가 받아들여졌는데도 아직 Running 으로 읽힌다
        self.slept: list[float] = []

    def run(self, argv):
        self.runs.append(list(argv))
        return self.codes.get(argv[1], 0), ""

    def task_state(self, label):
        if self.lag > 0:
            self.lag -= 1
            return "Running"
        return self.states.get(label, "Ready")

    def sleep(self, seconds):
        self.slept.append(seconds)

    def elevate(self, req):
        self.requests.append(req)
        return self.outcome

    def run_elevated(self, program, arguments):
        self.elevated_cmds.append((program, arguments))
        if self.elevated_ends and "/End" in arguments:
            for label in list(self.states):
                self.states[label] = "Ready"
        return self.cmd_code

    def task_xml(self, label):
        if self.read_error:
            raise self.read_error
        return self.tasks.get(label)

    def verbs(self) -> list[str]:
        return [argv[1] for argv in self.runs]


@pytest.fixture
def wire(monkeypatch, tmp_path):
    w = Wire()
    monkeypatch.setattr(
        install,
        "SYSTEM",
        install.System(
            run=w.run,
            home=lambda: tmp_path,
            elevate=w.elevate,
            run_elevated=w.run_elevated,
            task_xml=w.task_xml,
            task_state=w.task_state,
            sleep=w.sleep,
            sid=lambda: ME,
            rcm_python=lambda command: command == PYTHONW,
            system_folder=lambda: r"C:\Windows\System32",
            account_sid=lambda name: ME if name.lower().endswith("me") else OTHER,
        ),
    )
    return w


def staged(tmp_path: Path, data: bytes, label=SERVER) -> Path:
    path = tmp_path / "service" / f"{label}.xml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


# ── 등록 ─────────────────────────────────────────────────────────────────────


def test_f23_register_asks_for_one_elevated_step_with_the_task_the_file_holds(wire, tmp_path):
    path = staged(tmp_path, task_bytes())
    install.register_service(path, label=SERVER, manager=core.TASK)
    (req,) = wire.requests
    (spec,) = req.tasks
    assert (spec.label, spec.role, spec.user, spec.command) == (SERVER, "server", ME, PYTHONW)
    assert spec.arguments == SERVE_ARGS
    assert req.user_sid == ME and req.mode == "setup" and elevated.problem(req) is None
    assert wire.runs == [] and wire.elevated_cmds == []  # 승격 한 번이 전부다


def test_rc15_register_lets_the_elevated_step_replace_a_task_of_rcm_that_differs_in_arguments(
    wire, tmp_path
):
    path = staged(tmp_path, task_bytes())
    install.register_service(path, label=SERVER, manager=core.TASK)
    assert wire.requests[0].tasks[0].replace is True


def test_f23_a_worker_file_is_a_worker_task(wire, tmp_path):
    path = staged(tmp_path, task_bytes(WORKER, WORKER_ARGS), WORKER)
    install.register_service(path, label=WORKER, manager=core.TASK)
    assert wire.requests[0].tasks[0].role == "worker"


@pytest.mark.parametrize(
    "tamper",
    [
        lambda raw: raw.replace(b"<\x00/\x00T\x00a\x00s\x00k\x00>\x00", b""),
        lambda raw: raw + b"<\x00!\x00-\x00-\x00 \x00-\x00-\x00>\x00",
    ],
    ids=["cut", "extra"],
)
def test_f23_a_file_that_is_not_what_rcm_writes_is_not_registered(wire, tmp_path, tamper):
    path = staged(tmp_path, tamper(task_bytes()))
    with pytest.raises(install.ServiceError):
        install.register_service(path, label=SERVER, manager=core.TASK)
    assert wire.requests == []


@pytest.mark.parametrize(
    "found",
    [
        {"arguments": ("-m", "http.server", "8000")},
        {"arguments": ("-m", "remote_ci_monitor.cli", "worker", "--config", r"C:\c\w.toml")},
    ],
    ids=["another module", "not the keeper"],
)
def test_f23_only_a_keeper_task_is_registered(wire, tmp_path, found):
    path = staged(tmp_path, task_bytes(**found))
    with pytest.raises(install.ServiceError, match="keeper"):
        install.register_service(path, label=SERVER, manager=core.TASK)
    assert wire.requests == []


def test_f23_a_declined_prompt_is_a_service_error_that_says_so(wire, tmp_path):
    wire.outcome = elevated.Outcome(1, ["the administrator prompt was declined"], refused=True)
    path = staged(tmp_path, task_bytes())
    with pytest.raises(install.ServiceError, match="declined"):
        install.register_service(path, label=SERVER, manager=core.TASK)


def test_f23_a_failed_step_carries_its_reason(wire, tmp_path):
    wire.outcome = elevated.Outcome(
        1, ["the task X is not the one this setup registers"], failed=["the task X is not it"]
    )
    path = staged(tmp_path, task_bytes())
    with pytest.raises(install.ServiceError, match="not it"):
        install.register_service(path, label=SERVER, manager=core.TASK)


def test_f23_register_puts_no_file_under_the_unix_service_folders(wire, tmp_path):
    install.register_service(staged(tmp_path, task_bytes()), label=SERVER, manager=core.TASK)
    assert not (tmp_path / ".config").exists() and not (tmp_path / "Library").exists()


# ── 다시 띄우기 ──────────────────────────────────────────────────────────────


def test_f23_restart_ends_then_runs_without_a_prompt(wire):
    install.restart_service(SERVER, manager=core.TASK)
    assert [(a[1], a[3]) for a in wire.runs] == [("/End", SERVER), ("/Run", SERVER)]
    assert wire.runs[0][0].lower().endswith("schtasks.exe")
    assert wire.requests == [] and wire.elevated_cmds == []


def test_f23_restart_does_not_mind_a_task_that_was_not_running(wire):
    wire.codes["/End"] = 1
    install.restart_service(SERVER, manager=core.TASK)
    assert wire.verbs() == ["/End", "/Run"] and wire.elevated_cmds == []


def test_f23_restart_asks_once_when_the_plain_try_is_refused(wire):
    wire.codes["/Run"] = 1
    install.restart_service(SERVER, manager=core.TASK)
    ((program, arguments),) = wire.elevated_cmds
    assert program.lower().endswith("cmd.exe")
    # R5: 멈춤은 평범한 /End 뒤에 읽어 확인했다 — 승격된 쪽은 /Run 하나만 한다
    assert arguments.count("/End") == 0 and arguments.count("/Run") == 1
    assert SERVER in arguments


def test_f23_restart_fails_when_the_prompt_is_declined(wire):
    wire.codes["/Run"] = 1
    wire.cmd_code = 1
    with pytest.raises(install.ServiceError, match=SERVER):
        install.restart_service(SERVER, manager=core.TASK)


def test_f23_restart_fails_when_the_prompt_cannot_be_shown(wire, monkeypatch):
    def declined(program, arguments):
        raise OSError("declined")

    wire.codes["/Run"] = 1
    monkeypatch.setattr(install.SYSTEM, "run_elevated", declined)
    with pytest.raises(install.ServiceError, match=SERVER):
        install.restart_service(SERVER, manager=core.TASK)


@pytest.mark.parametrize("label", ["a b", "x&calc", 'q"', "", "a" * 81])
def test_f23_a_label_that_is_not_a_plain_name_reaches_no_command(wire, label):
    with pytest.raises(install.ServiceError):
        install.restart_service(label, manager=core.TASK)
    with pytest.raises(install.ServiceError):
        install.remove_service(label, manager=core.TASK)
    assert wire.runs == [] and wire.elevated_cmds == []


# ── 지우기 ───────────────────────────────────────────────────────────────────


def test_f23_remove_ends_and_deletes_our_task_without_a_prompt(wire):
    wire.tasks[SERVER] = task_bytes()
    install.remove_service(SERVER, manager=core.TASK)
    assert [(a[1], a[3]) for a in wire.runs] == [("/End", SERVER), ("/Delete", SERVER)]
    assert "/F" in wire.runs[1] and wire.elevated_cmds == []


def test_f23_remove_from_inside_does_not_end_itself(wire):
    wire.tasks[SERVER] = task_bytes()
    install.remove_service(SERVER, manager=core.TASK, from_inside=True)
    assert wire.verbs() == ["/Delete"]


def test_f23_remove_of_a_task_that_is_not_there_does_nothing(wire):
    install.remove_service(SERVER, manager=core.TASK)
    assert wire.runs == [] and wire.elevated_cmds == []


@pytest.mark.parametrize(
    "found",
    [
        {"command": r"C:\Evil\pythonw.exe"},
        {"user": OTHER},
        {"arguments": ("-m", "http.server", "8000")},
        {"arguments": ("-m", "remote_ci_monitor.cli", "worker", "--config", r"C:\c\w.toml")},
    ],
    ids=["program", "account", "another module", "not the keeper"],
)
def test_f23_remove_never_deletes_a_task_that_is_not_rcms_keeper_of_this_account(wire, found):
    wire.tasks[SERVER] = task_bytes(**found)
    with pytest.raises(install.ServiceError, match="not"):
        install.remove_service(SERVER, manager=core.TASK)
    assert wire.runs == [] and wire.elevated_cmds == []


def test_f23_remove_of_a_task_that_cannot_be_read_stops(wire):
    wire.read_error = OSError("no answer")
    with pytest.raises(install.ServiceError, match=SERVER):
        install.remove_service(SERVER, manager=core.TASK)
    assert wire.runs == []


def test_f23_remove_asks_once_when_the_plain_delete_is_refused(wire):
    wire.tasks[SERVER] = task_bytes()
    wire.codes["/Delete"] = 1
    install.remove_service(SERVER, manager=core.TASK)
    ((program, arguments),) = wire.elevated_cmds
    assert program.lower().endswith("cmd.exe") and "/Delete" in arguments and SERVER in arguments


def test_f23_remove_fails_when_the_prompt_is_declined(wire):
    wire.tasks[SERVER] = task_bytes()
    wire.codes["/Delete"] = 1
    wire.cmd_code = 1
    with pytest.raises(install.ServiceError, match=SERVER):
        install.remove_service(SERVER, manager=core.TASK)


# ── 어떤 파이썬이 rcm 의 것인가 ──────────────────────────────────────────────


def test_f23_a_python_is_rcms_when_rcm_exe_sits_beside_it(monkeypatch):
    # 가짜 파일 시스템: 어느 OS 에서나 Windows 경로로 묻는다
    beside = ntpath.join(r"C:\venv\Scripts", "rcm.exe")
    monkeypatch.setattr(install.os.path, "exists", lambda path: path == beside)
    assert install._is_rcm_python(r"C:\venv\Scripts\pythonw.exe") is True
    assert install._is_rcm_python(r"C:\other\Scripts\pythonw.exe") is False


def test_f23_the_python_this_process_runs_is_rcms():
    import sys

    assert install._is_rcm_python(str(Path(sys.executable).with_name("pythonw.exe"))) is True
