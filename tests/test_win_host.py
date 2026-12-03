"""Windows 의 호스트 사실 · 표본 · 프로브 (`hostsample.py`, docs/m5y-workplan.md §4.7).

위쪽은 어느 OS 에서나 돈다 — Windows 를 읽는 함수와 `winproc.spawn` 자리에 가짜를 넣는다.
`windows_only` 가 붙은 시험은 진짜 Windows API 를 쓰고 Windows 에서만 돈다. 자기가 띄운 프로세스와
`tmp_path` 만 건드린다. 이 컴퓨터의 id 원문은 어디에도 찍지 않는다.
"""

from __future__ import annotations

import errno
import io
import json
import os
import platform
import subprocess
import sys
import threading
import time
from types import SimpleNamespace

import pytest

from remote_ci_monitor import hostsample, winapi, winproc
from remote_ci_monitor.config import HostSection
from remote_ci_monitor.core.capability import host_key_from
from remote_ci_monitor.core.hostparse import sample_from_json
from remote_ci_monitor.core.status import host_json
from test_win_primitives import Watched, child_env, windows_only

GIB = 2**30
GUID = "00000000-1111-2222-3333-444444444444"


IMPORT_PROBE = """
import ctypes, sys  # 스스로 여는 것은 세지 않는다
opened = []
sys.addaudithook(lambda event, args: opened.append(args) if event == "ctypes.dlopen" else None)
import remote_ci_monitor.hostsample
print("opened", len(opened))
"""


def test_importing_the_sampler_opens_no_dll():
    done = subprocess.run(
        [sys.executable, "-c", IMPORT_PROBE],
        env=child_env(),
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert (done.returncode, done.stdout.strip()) == (0, "opened 0"), done.stderr


# ── 표본: 가짜 api ───────────────────────────────────────────────────────────


@pytest.fixture
def readings(monkeypatch):
    """`times` 는 차례로 줄 (유휴, 커널, 사용자), `memory` 는 (총량, 남은 양)."""
    fake = SimpleNamespace(times=[], memory=(16 * GIB, 10 * GIB))
    monkeypatch.setattr(hostsample, "_system_times", lambda: fake.times.pop(0), raising=False)
    monkeypatch.setattr(hostsample, "_memory_status", lambda: fake.memory, raising=False)
    return fake


def sampler(**changes) -> hostsample.HostSampler:
    section = HostSection(**changes.pop("section", {}))
    wanted = {
        "name": "pc",
        "platform": "win32",
        "cpu_count": 16,
        "runner": lambda argv: None,
        "loadavg": lambda: (0.0, 0.0, 0.0),
        **changes,
    }
    return hostsample.HostSampler(section, **wanted)


def busy(readings, first, second):
    readings.times[:] = [first, second]
    s = sampler()
    s.sample_once()
    sample = s.sample_once()
    assert sample is not None, s.error
    return sample.cpu


def test_nw23_two_samples_read_cpu_and_memory_and_leave_load_unknown(readings):
    readings.times[:] = [(1000, 1500, 500), (1600, 2300, 700)]
    s = sampler()
    first = s.sample_once()
    assert first is not None, s.error
    assert (first.os, first.cores) == ("windows", 16)
    assert first.load is None  # 0 이 아니다 — Windows 에는 부하 평균이 없다
    assert first.cpu is None  # 견줄 앞 값이 없다
    assert first.memory == {
        "total_bytes": 16 * GIB,
        "used_bytes": 6 * GIB,
        "compressed_bytes": None,
    }
    assert first.top == ()
    second = s.sample_once()
    # 커널 시간에 유휴가 들어 있다(M8): 전체 800 + 200, 유휴 600
    assert second.cpu == {"user": 20.0, "sys": 20.0, "idle": 60.0, "busy": 40.0}
    assert second.load is None
    assert [h["cpu_busy"] for h in second.history] == [None, 40.0]
    assert [h["mem_used_bytes"] for h in second.history] == [6 * GIB, 6 * GIB]


def test_nw23_the_server_takes_the_sample_and_keeps_load_null(readings):
    """워커가 heartbeat 으로 보내는 글을 서버의 검사가 받고 상태 JSON 의 `load` 는 null 이다."""
    readings.times[:] = [(0, 0, 0)]
    s = sampler()
    sample = s.sample_once()
    assert sample is not None, s.error
    sent = json.loads(json.dumps(host_json(sample, now=sample.sampled_at)))
    assert sent["os"] == "windows"
    assert "load" in sent and sent["load"] is None
    got = sample_from_json(sent, name="pc", source="pc", sampled_at=sample.sampled_at)
    assert (got.os, got.load, got.cpu) == ("windows", None, None)


@pytest.mark.parametrize(
    "second",
    [
        (1000, 1500, 500),  # 하나도 안 움직였다
        (900, 1600, 600),  # 줄었다
        None,  # 못 읽었다
    ],
)
def test_a_cpu_reading_that_says_nothing_is_unknown_not_idle(readings, second):
    assert busy(readings, (1000, 1500, 500), second) is None


def test_a_cpu_reading_after_an_unread_one_waits_for_the_next_pair(readings):
    readings.times[:] = [None, (0, 100, 0), (50, 200, 0)]
    s = sampler()
    got = [s.sample_once() for _ in range(3)]
    assert all(got), s.error
    assert [g.cpu and g.cpu["busy"] for g in got] == [None, None, 50.0]


def test_idle_a_little_over_the_kernel_time_stays_within_bounds(readings):
    """세 값을 한 순간에 읽는다는 보장이 없다 — 유휴가 커널 시간을 조금 넘어도 0 ~ 100 이다."""
    got = busy(readings, (0, 0, 0), (101, 100, 0))
    assert got == {"user": 0.0, "sys": 0.0, "idle": 100.0, "busy": 0.0}


def test_unread_memory_is_unknown_and_the_cpu_still_shows(readings):
    readings.memory = None
    readings.times[:] = [(0, 0, 0), (50, 100, 0)]
    s = sampler()
    assert s.sample_once() is None  # 첫 표본에는 CPU 도 없어 아는 것이 없다
    assert s.error is not None and "all collectors failed" in s.error
    sample = s.sample_once()
    assert sample.cpu["busy"] == 50.0
    assert set(sample.memory.values()) == {None}


@pytest.mark.parametrize(
    ("section", "output", "gpu", "code"),
    [
        (
            {},
            "13, 594, 8192\n",
            {
                "util_pct": 13,
                "mem_used_bytes": 594 * 2**20,
                "mem_total_bytes": 8192 * 2**20,
                "source": "nvidia-smi",
            },
            None,
        ),
        ({}, None, None, hostsample.GPU_NO_SAMPLER),
        ({}, "[N/A], [N/A], [N/A]\n", None, hostsample.GPU_SAMPLER_FAILED),
        ({"gpu": "off"}, "13, 594, 8192\n", None, hostsample.GPU_NO_GPU),
    ],
)
def test_the_gpu_comes_from_nvidia_smi(readings, section, output, gpu, code):
    readings.times[:] = [(0, 0, 0)]
    asked = []
    s = sampler(section=section, runner=lambda argv: asked.append(argv[0]) or output)
    sample = s.sample_once()
    assert sample is not None, s.error
    assert (sample.gpu, sample.gpu_note_code) == (gpu, code)
    assert asked == ([] if section else ["nvidia-smi"])  # `ps` 도 부르지 않는다


# ── 호스트 사실과 id: 가짜 api ────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("machine", "arch"),
    [("AMD64", "x86_64"), ("ARM64", "arm64"), ("x86", "x86"), ("", None)],
)
@pytest.mark.parametrize("elevated", [True, False, None])
def test_nw53_the_host_facts_of_windows(monkeypatch, machine, arch, elevated):
    monkeypatch.setattr(platform, "machine", lambda: machine)
    monkeypatch.setattr(platform, "release", lambda: "11")
    monkeypatch.setattr(hostsample, "_elevated", lambda: elevated, raising=False)
    ran = []
    got = hostsample.host_facts(
        platform="win32", runner=lambda argv, env: ran.append(argv), euid=0, python="3.12.10"
    )
    assert got == {
        "os": "windows",
        "os_release": "11",
        "os_like": None,
        "arch": arch,
        "machine": machine or None,
        "rosetta": None,
        "container": None,
        "root": elevated,
        "package_manager": None,
        "python": "3.12.10",
    }
    assert ran == []


def test_nw54_the_host_id_is_stable_and_leaves_as_a_hash(monkeypatch):
    monkeypatch.setattr(hostsample.sys, "platform", "win32")
    monkeypatch.setattr(hostsample, "_machine_guid", lambda: GUID, raising=False)
    sent = [host_key_from(hostsample.hardware_id(), "pc") for _ in range(2)]
    assert sent[0] == sent[1]
    assert not sent[0].startswith("worker:")  # 못 읽었을 때의 대체값이 아니다
    assert GUID not in sent[0] and GUID.replace("-", "") not in sent[0]


# ── 프로브: 가짜 트리 ─────────────────────────────────────────────────────────


class FakeTree:
    """`winproc.Tree` 자리. 리더는 `ends` 면 바로 끝나고 아니면 끝내야 끝난다."""

    def __init__(
        self,
        calls: list,
        *,
        ends: bool,
        output: bytes = b"",
        terminates: bool = True,
        closes: bool = True,
    ):
        self.calls, self.terminates, self.closes = calls, terminates, closes
        self.proc = SimpleNamespace(
            stdout=io.BytesIO(output),
            stderr=io.BytesIO(),
            returncode=0 if ends else None,
            wait=self.wait,
            kill=lambda: self.end("kill-leader"),
        )

    def wait(self, timeout=None):
        if self.proc.returncode is None:
            assert timeout is not None, "waiting for a process nobody ended"
            raise subprocess.TimeoutExpired("probe", timeout)
        return self.proc.returncode

    def end(self, what: str) -> None:
        self.calls.append(what)
        self.proc.returncode = 1

    def terminate(self, code: int = 1) -> bool:
        if self.terminates:
            self.end("terminate")
        else:
            self.calls.append("terminate")
        return self.terminates

    def close(self) -> None:
        if self.closes:
            self.end("close")  # 핸들이 닫히면 커널이 트리를 끝낸다
        else:
            self.calls.append("close")

    def __enter__(self):
        return self

    def __exit__(self, *exc: object) -> None:
        self.terminate()
        self.close()


@pytest.fixture
def tools(monkeypatch, tmp_path):
    """Windows 의 PATH 폴더 하나와 그 안의 `tool.exe`. POSIX 에서는 그 경로를 이름으로 쓴 파일."""
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.chdir(tmp_path)
    folder = str(tmp_path) if sys.platform == "win32" else "C:\\tools"
    made = folder + "\\tool.exe"
    with open(made, "w"):
        pass
    return SimpleNamespace(env={"Path": folder, "PATHEXT": ".EXE;.CMD"}, tool=made)


@pytest.fixture
def spawned(monkeypatch):
    """`winproc.spawn` 이 줄 트리와, 부른 인자."""
    fake = SimpleNamespace(tree=None, asked=[])

    def spawn(argv, **popen):
        fake.asked.append((list(argv), popen))
        if isinstance(fake.tree, BaseException):
            raise fake.tree
        return fake.tree

    monkeypatch.setattr(winproc, "spawn", spawn)
    return fake


def run_probe(*argv: str, env, seconds: float = 3):
    probe = SimpleNamespace(name="p", argv=argv, timeout_seconds=seconds)
    result = hostsample.run_probes([probe], env)["p"]
    return result.state, result.value


def test_nw55_a_probe_past_its_time_ends_the_whole_tree_once(tools, spawned):
    calls: list[str] = []
    spawned.tree = FakeTree(calls, ends=False)
    assert run_probe("tool", "--version", env=tools.env) == ("timeout", None)
    assert calls == ["terminate", "close"]


def test_nw55_a_tree_that_cannot_be_ended_is_closed_before_waiting(tools, spawned):
    """끝내기가 실패해도 기다리다 멈추지 않는다 — 핸들을 닫으면 커널이 트리를 끝낸다."""
    calls: list[str] = []
    spawned.tree = FakeTree(calls, ends=False, terminates=False)
    assert run_probe("tool", env=tools.env) == ("timeout", None)
    assert calls[:2] == ["terminate", "close"]


def test_a_probe_nothing_can_end_is_not_waited_for_without_a_limit(tools, spawned):
    """끝내기와 닫기가 둘 다 실패하면 리더는 살아 있다. `run_probes` 가 거기서 멈추면 안 된다."""
    tree = spawned.tree = FakeTree([], ends=False, terminates=False, closes=False)
    waits: list[float | None] = []

    def wait(timeout=None):
        waits.append(timeout)
        if timeout is None:
            return 1  # 진짜라면 돌아오지 않는다
        raise subprocess.TimeoutExpired("probe", timeout)

    tree.proc.wait = wait
    assert run_probe("tool", env=tools.env) == ("timeout", None)
    assert len(waits) == 2 and None not in waits


def test_a_probe_runs_the_found_file_in_a_tree_and_its_leftovers_end(tools, spawned):
    calls: list[str] = []
    spawned.tree = FakeTree(calls, ends=True, output=b"tool 1.2\r\n")
    assert run_probe("tool", "--version", env=tools.env) == ("ok", "tool 1.2")
    assert calls == ["close"]
    [(argv, popen)] = spawned.asked
    assert argv == [tools.tool, "--version"]
    assert popen["env"] == tools.env
    # 프로브가 코드 페이지나 콘솔 모드를 바꿔도 워커의 콘솔은 그대로다
    assert popen["creationflags"] == winapi.CREATE_NO_WINDOW


def test_a_tool_outside_the_path_is_missing_and_nothing_starts(tools, spawned, tmp_path):
    (tmp_path / "here.exe").write_bytes(b"")  # 현재 폴더에만 있다
    empty = {**tools.env, "Path": "C:\\nowhere;."}
    assert run_probe("here", env=empty) == ("missing", None)
    assert run_probe("other", env=tools.env) == ("missing", None)
    assert run_probe("tool", env={}) == ("missing", None)
    assert spawned.asked == []


def test_a_file_windows_cannot_start_is_missing(tools, spawned):
    spawned.tree = OSError(8, "not a Windows program")
    assert run_probe("tool", env=tools.env) == ("missing", None)


def test_a_file_gone_before_it_starts_is_missing(tools, spawned):
    spawned.tree = FileNotFoundError(2, "no such file")
    assert run_probe("tool", env=tools.env) == ("missing", None)


@pytest.mark.parametrize("code", [errno.EACCES, errno.EINVAL, errno.ENOMEM])
def test_a_tool_that_is_there_but_did_not_start_is_not_missing(tools, spawned, code):
    """`timeout` 은 「이번에 못 쟀다」이다: 앞 값을 잇고 지문을 바꾸지 않는다(결정 90)."""
    spawned.tree = OSError(code, "the tree could not be made")
    assert run_probe("tool", env=tools.env) == ("timeout", None)


def test_a_sampler_command_past_its_time_ends_as_a_tree(tools, spawned, monkeypatch):
    monkeypatch.setenv("PATH", tools.env["Path"])
    monkeypatch.setenv("PATHEXT", tools.env["PATHEXT"])
    calls: list[str] = []
    tree = spawned.tree = FakeTree(calls, ends=False)
    waits: list[float | None] = []

    def communicate(timeout=None):
        waits.append(timeout)
        raise subprocess.TimeoutExpired("tool", timeout)

    tree.proc.communicate = communicate
    assert hostsample._run_command(["tool", "-q"]) is None
    assert calls == ["terminate", "close"]
    assert waits == [hostsample.COMMAND_TIMEOUT]
    assert spawned.asked[0][0] == [tools.tool, "-q"]


def test_ending_the_probes_ends_their_trees_and_starts_no_more(tools, spawned):
    calls: list[str] = []
    tree = spawned.tree = FakeTree(calls, ends=False)
    waiting, ended = threading.Event(), threading.Event()

    def wait(timeout=None):
        waiting.set()
        assert ended.wait(10), "nobody ended the tree"
        return 1

    tree.proc.wait = wait
    real = tree.terminate
    tree.terminate = lambda code=1: (real(code), ended.set())[0]
    runner = threading.Thread(target=run_probe, args=("tool",), kwargs={"env": tools.env})
    runner.start()
    assert waiting.wait(10), "the probe did not start as a tree"
    assert hostsample.kill_probes() == 1
    runner.join(10)
    assert not runner.is_alive()
    assert calls == ["terminate", "close"]
    assert run_probe("tool", env=tools.env) == ("timeout", None)
    assert len(spawned.asked) == 1


# ── 진짜 Windows ─────────────────────────────────────────────────────────────


@windows_only
def test_nw23_this_computer_has_a_sample(tmp_path):
    s = hostsample.HostSampler(HostSection(gpu="off"), name="pc", disk_path=str(tmp_path))
    first = s.sample_once()
    assert first is not None, s.error
    assert (first.os, first.load, first.cpu) == ("windows", None, None)
    assert first.cores == os.cpu_count()
    assert first.memory["total_bytes"] > 0
    assert 0 < first.memory["used_bytes"] < first.memory["total_bytes"]
    assert first.disk["total_bytes"] > 0
    before = hostsample._system_times()
    for _ in range(500):  # 커널이 세는 시간이 움직일 때까지
        if hostsample._system_times() != before:
            break
        time.sleep(0.01)
    second = s.sample_once()
    assert 0 <= second.cpu["busy"] <= 100
    assert second.load is None


@windows_only
def test_nw53_this_computer_has_host_facts():
    got = hostsample.host_facts()
    assert got["os"] == "windows"
    assert got["os_release"]
    assert got["arch"] in ("x86_64", "arm64")
    assert got["root"] in (True, False)
    assert (got["rosetta"], got["container"]) == (None, None)


@windows_only
def test_nw53_root_is_what_windows_says_about_this_process():
    """`IsUserAnAdmin` 은 다른 길로 묻는다: 이 토큰에 Administrators 가 켜져 있나."""
    import ctypes

    assert hostsample._elevated() is bool(ctypes.windll.shell32.IsUserAnAdmin())


@windows_only
def test_nw54_this_computer_has_an_id_and_it_leaves_as_a_hash():
    raw = hostsample.hardware_id()
    again = hostsample.hardware_id()
    ok = bool(raw) and raw == again and len(raw) == 36
    assert ok, "MachineGuid was not read twice alike"  # 원문을 찍지 않는다
    key = host_key_from(raw, "pc")
    leaked = raw in key or key in raw
    assert not leaked and len(key) == 16


@pytest.fixture
def watched():
    group = Watched()
    yield group
    group.close()


#: 손자를 띄우고 두 pid 를 파일에 적는다. `{tail}` 은 그 뒤에 할 일
FAMILY = """
import os, subprocess, sys, time
kid = subprocess.Popen([sys.executable, "-c", "import time; time.sleep(60)"], {kid})
open("pids.tmp", "w").write(f"{{os.getpid()}} {{kid.pid}}")
os.rename("pids.tmp", "pids")
{tail}
"""


def family(tmp_path, monkeypatch, watched, *, kid: str, tail: str, seconds: float):
    """`FAMILY` 를 프로브로 돌린다 → (결과, 리더, 손자, 걸린 시간). 둘이 살아 있을 때 핸들을
    잡는다."""
    monkeypatch.chdir(tmp_path)
    got: list = []
    script = FAMILY.format(kid=kid, tail=tail)
    args = {"env": child_env(), "seconds": seconds}
    started = time.monotonic()
    runner = threading.Thread(
        target=lambda: got.append(run_probe(sys.executable, "-c", script, **args))
    )
    runner.start()
    while runner.is_alive() and not (tmp_path / "pids").exists():
        time.sleep(0.01)
    leader, grandchild = map(int, (tmp_path / "pids").read_text().split())
    watched.add(leader, grandchild)
    (tmp_path / "go").touch()
    runner.join(seconds + 15)
    assert got, "the probe did not come back"
    return got[0], leader, grandchild, time.monotonic() - started


@windows_only
def test_nw55_a_real_probe_past_its_time_takes_its_child_with_it(tmp_path, monkeypatch, watched):
    result, leader, kid, took = family(
        tmp_path, monkeypatch, watched, kid="", tail="time.sleep(60)", seconds=5
    )
    assert result == ("timeout", None)
    assert watched.left_after(max(0.0, 10.0 - took), leader, kid) == []


@windows_only
def test_a_real_probe_that_ends_leaves_no_child_behind(tmp_path, monkeypatch, watched):
    quiet = "stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL, stdin=subprocess.DEVNULL"
    tail = "while not os.path.exists('go'): time.sleep(0.01)\nprint('tool 1.2')"
    result, leader, kid, _ = family(
        tmp_path, monkeypatch, watched, kid=quiet, tail=tail, seconds=15
    )
    assert result == ("ok", "tool 1.2")
    assert watched.left_after(5.0, leader, kid) == []


@windows_only
def test_a_real_cmd_probe_keeps_its_output_and_exit_code(tmp_path):
    (tmp_path / "good.cmd").write_text("@echo good %1\n")
    (tmp_path / "bad.cmd").write_text("@exit /b 7\n")
    env = {**os.environ, "PATH": str(tmp_path)}
    assert run_probe("good", "x", env=env, seconds=15) == ("ok", "good x")
    assert run_probe("bad", env=env, seconds=15) == ("error", "exit 7")


@windows_only
@pytest.mark.parametrize("step", ["assign_process", "resume_process"])
@pytest.mark.parametrize("code", [5, 87, 1168])  # 접근 거부 · 잘못된 인자 · 찾지 못함
def test_a_real_probe_that_cannot_be_tracked_is_not_missing(monkeypatch, step, code):
    def fail(*args):
        raise winapi._error(code)

    monkeypatch.setattr(winapi, step, fail)
    got = run_probe(sys.executable, "--version", env=child_env(), seconds=15)
    assert got == ("timeout", None)


@windows_only
def test_a_real_file_that_is_no_program_is_missing(tmp_path):
    (tmp_path / "text.exe").write_text("not a program")
    env = {**os.environ, "PATH": str(tmp_path)}
    assert run_probe("text", env=env, seconds=15) == ("missing", None)


#: 자기 pid 를 파일에 적고 물려받은 출력 파이프를 쥔 채 잔다
PIPE_HOLDER = """
import os, time
open("pid.tmp", "w").write(str(os.getpid()))
os.rename("pid.tmp", "pid")
time.sleep(60)
"""


@windows_only
def test_a_real_sampler_command_past_its_time_takes_its_child_with_it(
    tmp_path, monkeypatch, watched
):
    """`.cmd` 의 자식이 출력 파이프를 쥔다 — `cmd` 만 끝내면 표본 스레드가 자식을 기다린다."""
    (tmp_path / "kid.py").write_text(PIPE_HOLDER)
    (tmp_path / "meter.cmd").write_text(f'@"{sys.executable}" kid.py')
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("PATH", str(tmp_path))
    monkeypatch.setattr(hostsample, "COMMAND_TIMEOUT", 5.0)
    got: list = []
    runner = threading.Thread(target=lambda: got.append(hostsample._run_command(["meter"])))
    runner.start()
    while runner.is_alive() and not (tmp_path / "pid").exists():
        time.sleep(0.01)
    kid = int((tmp_path / "pid").read_text())
    watched.add(kid)
    runner.join(15)
    came_back = not runner.is_alive()
    left = watched.left_after(5.0, kid)
    if left:
        watched.kill(kid)  # 시험이 실패해도 스레드를 남기지 않는다
        runner.join(10)
    assert came_back, "the sampler waited for the child"
    assert (got, left) == ([None], [])


@windows_only
def test_a_sampler_command_is_read_as_utf8_and_not_from_the_current_folder(tmp_path, monkeypatch):
    """출력이 UTF-8 이 아니어도 표본 전체가 실패하지 않고, 현재 폴더의 같은 이름은 안 돈다."""
    here, tools = tmp_path / "here", tmp_path / "tools"
    here.mkdir()
    tools.mkdir()
    (here / "only-here.cmd").write_text("@echo no\n")
    (tools / "meter.cmd").write_bytes(b"@echo 13 \xb0\xa1\r\n")
    (tools / "broken.cmd").write_text("@exit /b 1\n")
    monkeypatch.chdir(here)
    monkeypatch.setenv("PATH", str(tools))
    assert hostsample._run_command(["meter"]).startswith("13 ")
    assert hostsample._run_command(["broken"]) is None
    assert hostsample._run_command(["only-here"]) is None
