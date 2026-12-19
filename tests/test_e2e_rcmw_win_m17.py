"""M17 R3 — 진짜 `rcmw.exe` 가 Windows 에서 서버와 일한다 (`docs/m17-workplan.md` §4.10, §7).

WM74 (잡을 받아 끝낸다) · WM75 (취소가 잡 트리를 끝낸다) · WM77 (Ctrl-Break) · WM80 · WM96 (서버
판이 오르면 따라가고, 그 틈에 치우기가 살아 있다고 본다) · WM81 (서버가 `rcmw.exe` 를 내준다) ·
WM83 · WM123 (떠나기가 Python 워커와 같다).

모두 windows_only 이고 느리다(`@pytest.mark.slow`). 진짜 `cargo build --release -p rcmw` 가 지은
`rcmw.exe`(`rust_tool.release_binary`)를 쓴다. 서버 · 워커 · 설정 · 데이터는 시험마다 `tmp_path`
아래의 하나뿐이다(`tests/rcmw_rig.py` — 홈 · LOCALAPPDATA · APPDATA · TEMP 를 모두 그 아래로 옮기고
빈 포트를 받아 쓴다). 띄운 프로세스는 모두 fixture 의 뒷정리가 끝낸다. 운영 서비스 · 8787 · 진짜
사용자 폴더에 닿지 않는다.

앞단(`rcm worker`)은 진짜다. 따라가기 재시작만 `tests/rcmw_front_driver.py` 가 `execve` 를 기록하는
것으로 바꾼다(이 설치는 editable 이라 서버 판이 올라도 따라가지 않는다).

WM 이름이 아닌 시험 둘은 R3 의 e2e 가 처음 드러낸 틈을 고친 뒤의 것이다. D1: `rcmw` 가 Windows 에서
Python 워커와 같은 호스트 사실(`os_release` · `arch` · null 인 칸)과 `host_sample` 을
보낸다. D2: 떠나기의 치우기가 `worker-sessions` 를 옮긴다 — 치우기 자신이 폴더 안의 잠금 파일을
열어 둔 채 옮기려 해서 액세스가 거부되던 것이다(`tests/test_m17_r3_leave_handles.py`).
"""

from __future__ import annotations

import hashlib
import json
import shutil
import signal
import sys
import time
from collections.abc import Callable, Iterator
from pathlib import Path

import pytest

import rust_tool
import worker_golden as wg
from rcmw_rig import (
    RCM,
    Proc,
    Rig,
    Worker,
    copy_rcmw,
    pid_alive,
    python_preset,
    rcm,
    script_preset,
    wait_until,
)
from remote_ci_monitor import __version__
from remote_ci_monitor import worker_binaries as wb

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="the Windows rcmw.exe worker")
pytestmark = [
    windows_only,
    pytest.mark.slow,
    pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON),
]

DRIVER = Path(__file__).with_name("rcmw_front_driver.py")
WIN = "x86_64-pc-windows-msvc"
ENDED = ("succeeded", "failed", "cancelled", "lost")


# ── 장치 ────────────────────────────────────────────────────────────────────


@pytest.fixture(scope="module")
def built(request: pytest.FixtureRequest) -> Path:
    path = rust_tool.release_binary(request)
    assert path.name == "rcmw.exe", path
    return path


@pytest.fixture
def make_rig(tmp_path: Path) -> Iterator[Callable[..., Rig]]:
    """`Rig` 를 만들어 주고, 시험이 끝나면(실패해도) 띄운 프로세스를 모두 끝낸다."""
    rigs: list[Rig] = []

    def make(name: str = "rig", *, record: bool = False) -> Rig:
        folder = tmp_path / name
        folder.mkdir()
        rig = Rig(folder, record=record)
        rigs.append(rig)
        return rig

    try:
        yield make
    finally:
        for rig in reversed(rigs):
            rig.close()


def boot(rig: Rig, presets: str, *, extra: str = "") -> str:
    """서버 설정을 쓰고 클라이언트 · 워커 토큰을 받아 서버를 띄운다. 워커 토큰을 돌려준다."""
    rig.write_config(presets, extra)
    rig.client = rig.token("laptop")
    token = rig.token("w1", "--worker")
    rig.start_server()
    return token


def exe_copy(rig: Rig, built: Path) -> Path:
    return copy_rcmw(built, rig.tmp / "bin" / "rcmw.exe")


def front_env(rig: Rig, token: str, exe: Path | None) -> dict[str, str]:
    env = {**rig.env, "RCM_WORKER_TOKEN": token}
    if exe is not None:
        env["RCM_WORKER_IMPLEMENTATION"] = "rust"
        env["RCM_WORKER_RUST_BINARY"] = str(exe)
    return env


def worker_args(rig: Rig, data: Path, *, pool: str = "win") -> list[str]:
    return [
        "worker",
        "--server",
        rig.worker_url,
        "--pool",
        pool,
        "--lanes",
        "1",
        "--data",
        str(data),
    ]


def launch(rig: Rig, argv: list[str], env: dict[str, str], data: Path, name: str = "w1") -> Worker:
    """앞단을 직접 띄운다(`Rig.start_worker` 가 못 하는 인자 · 환경을 줄 때)."""
    worker = Worker(argv, env, rig.tmp / f"front-{len(rig.workers)}.log", data, name)
    rig.procs.append(worker)
    rig.workers.append(worker)
    return worker


def registered(rig: Rig, name: str = "w1") -> bool:
    return any(w["worker"] == name for w in rig.lanes())


def wait_registered(rig: Rig, worker: Worker, name: str = "w1", timeout: float = 60) -> None:
    def seen() -> bool:
        assert worker.alive(), f"front exited {worker.proc.returncode}:\n{worker.text()}"
        return registered(rig, name)

    wait_until(seen, timeout, f"{name} to register", fail=worker.text)


def pid_is(pid: int | None, image: str = "rcmw.exe") -> bool:
    from rcmw_rig import image_name

    return pid is not None and image_name(pid) == image


# ── WM74 ─────────────────────────────────────────────────────────────────────

DEMO = python_preset("demo", "import time; time.sleep(2); print('::rcm::summary::built ok')")


def run_demo(make_rig: Callable[..., Rig], name: str, exe: Path | None) -> tuple[Rig, list[dict]]:
    """서버와 워커(Python 또는 `rcmw`) 하나로 `demo` 잡을 돌리고 녹화기의 정규화한 줄을 준다."""
    rig = make_rig(name, record=True)
    token = boot(rig, DEMO)
    worker = rig.start_worker("w1", token, rust=exe)
    jid = rig.submit("demo")
    doc = rig.wait_state(jid, ENDED, 90)
    assert doc["state"] == "succeeded", (doc, rig.logs())
    worker.stop()
    assert rig.recorder is not None
    records = [r for r in rig.recorder.snapshot() if r["complete"]]
    return rig, wg.normalize(records, wg.load_allowed())


def test_wm74_a_windows_rcmw_worker_runs_the_demo_job_and_talks_the_python_workers_protocol(
    make_rig, built, tmp_path
):
    _, python_lines = run_demo(make_rig, "python", None)
    rig, rust_lines = run_demo(make_rig, "rust", copy_rcmw(built, tmp_path / "rcmw.exe"))
    registers = [x for x in rust_lines if x["path"] == "/worker/register"]
    assert registers and all(x["body"]["worker_impl"] == "rust" for x in registers)
    # 같은 길이다 — 어느 길이 있는지와 시작 순서를 본다. 잡 안의 순서는 Python 워커도 실행마다
    # 바뀌므로(manifest 와 phase 가 서로 앞선다) 보지 않는다. 값은 아래 D1 시험이 본다
    problems = wg.compare(
        python_lines, rust_lines, wg.load_allowed(), impl="rust", platform="win32"
    )
    structural = [p for p in problems if p.startswith(("missing route", "unexpected route"))]
    structural += [p for p in problems if p.startswith("start order")]
    assert structural == [], problems
    assert rig.recorder is not None


def raw_bodies(rig: Rig, target: str, needle: bytes = b"") -> list[dict]:
    """녹화기에서 `target` 으로 간 요청의 본문(정규화하지 않은 JSON)."""
    assert rig.recorder is not None
    return [
        json.loads(r["body"])
        for r in rig.recorder.snapshot()
        if r["complete"] and r["target"] == target and r["body"] and needle in r["body"]
    ]


def test_b_f2_rcmw_on_windows_reports_the_same_host_values_as_the_python_worker(
    make_rig, built, tmp_path
):
    # 같은 PC 에서 두 워커가 서버에 알린 값 자체를 견준다(형태가 아니라 값). 다르면 결함이다
    py_rig, _ = run_demo(make_rig, "python", None)
    rs_rig, _ = run_demo(make_rig, "rust", copy_rcmw(built, tmp_path / "rcmw.exe"))
    py = raw_bodies(py_rig, "/worker/register")[0]
    rs = raw_bodies(rs_rig, "/worker/register")[0]
    assert rs["host"] == py["host"], (py["host"], rs["host"])
    assert {k: rs["host"][k] for k in ("os_like", "rosetta", "container", "package_manager")} == {
        k: None for k in ("os_like", "rosetta", "container", "package_manager")
    }
    assert rs["host"]["os"] == "windows" and isinstance(rs["host"]["root"], bool | None)
    assert rs["host"]["os_release"] and rs["host"]["arch"] in ("x86_64", "arm64")
    py_cap = raw_bodies(py_rig, "/worker/capabilities")
    rs_cap = raw_bodies(rs_rig, "/worker/capabilities")
    assert py_cap and rs_cap and rs_cap[0]["host"] == py_cap[0]["host"]
    # 같은 머신의 신원(레지스트리 MachineGuid 를 해시한 16 hex)이 두 워커에서 같다
    key = py_cap[0].get("host_key")
    assert key and len(key) == 16 and not key.startswith("worker:"), py_cap[0]
    assert rs_cap[0].get("host_key") == key, (key, rs_cap[0].get("host_key"))
    # 첫 host_sample — 메모리 총량은 같은 PC 라 거의 같다(허용 1 %), cpu 는 첫 표본이라 null 이다
    py_sample = raw_bodies(py_rig, "/worker/heartbeat", b'"host_sample"')[0]["host_sample"]
    rs_sample = raw_bodies(rs_rig, "/worker/heartbeat", b'"host_sample"')[0]["host_sample"]
    py_total, rs_total = py_sample["memory"]["total_bytes"], rs_sample["memory"]["total_bytes"]
    assert abs(rs_total - py_total) <= py_total * 0.01, (py_total, rs_total)
    for key in ("os", "cores", "load", "top"):
        assert (rs_sample[key] is None) == (py_sample[key] is None), (key, py_sample, rs_sample)
    assert rs_sample["os"] == py_sample["os"] == "windows"
    assert rs_sample["load"] is None and rs_sample["top"] == py_sample["top"] == []
    assert rs_sample["cores"] == py_sample["cores"]


def test_d1_rcmw_on_windows_matches_the_python_worker_wire(make_rig, built, tmp_path):
    _, python_lines = run_demo(make_rig, "python", None)
    _, rust_lines = run_demo(make_rig, "rust", copy_rcmw(built, tmp_path / "rcmw.exe"))
    # 하나만 다르게 본다(D4, Windows 만의 일이 아니다): manifest 를 청할 때 Python 은
    # `Accept-Encoding: gzip` 을, `rcmw` 는 `identity` 를 보낸다(`client.rs` — 압축 없는 답을
    # 읽는다). 맥 골든은 manifest 가 없는 길(`/tree`)이라 지금까지 드러나지 않았다. 다른 모든 줄 ·
    # 헤더 · 본문은 그대로 견준다
    for lines in (python_lines, rust_lines):
        for line in lines:
            if line["path"].endswith("/manifest"):
                line["headers"]["accept-encoding"] = "<gzip-or-identity>"
    problems = wg.compare(
        python_lines, rust_lines, wg.load_allowed(), impl="rust", platform="win32"
    )
    # 잡 안의 순서(manifest 와 phase 가 서로 앞선다)는 Python 워커도 실행마다 바뀐다 —
    # WM74 시험과 같다. 줄 · 값 · 머리 · 본문과 시작 순서는 그대로 견준다
    problems = [p for p in problems if not (p.startswith("job ") and " order differs" in p)]
    assert problems == []


# ── WM75 · WM77 ──────────────────────────────────────────────────────────────

TREE = """\
import os, pathlib, subprocess, sys, time
marks = pathlib.Path(os.environ['RCM_MARK_DIR'])
child = (
    "import os, pathlib, sys, time\\n"
    "pathlib.Path(sys.argv[1], 'grandchild.pid').write_text(str(os.getpid()))\\n"
    "time.sleep(300)\\n"
)
subprocess.Popen([sys.executable, '-c', child, str(marks)])
pathlib.Path(marks, 'leader.pid').write_text(str(os.getpid()))
time.sleep(300)
"""


def tree_rig(make_rig: Callable[..., Rig], built: Path) -> tuple[Rig, Worker, Path, int]:
    rig = make_rig("tree")
    marks = rig.tmp / "marks"
    marks.mkdir()
    script = rig.tmp / "tree_job.py"
    script.write_text(TREE, encoding="utf-8")
    token = boot(rig, script_preset("tree", script, env={"RCM_MARK_DIR": str(marks)}))
    worker = rig.start_worker("w1", token, rust=exe_copy(rig, built))
    rcmw = worker.rcmw_pid()
    assert rcmw is not None and pid_is(rcmw)
    return rig, worker, marks, rcmw


def wait_tree(marks: Path) -> tuple[int, int]:
    wait_until(
        lambda: (marks / "leader.pid").exists() and (marks / "grandchild.pid").exists(),
        60,
        "the job to start its grandchild",
    )
    return int((marks / "leader.pid").read_text()), int((marks / "grandchild.pid").read_text())


def test_wm75_a_cancel_ends_the_whole_job_tree_and_never_the_worker(make_rig, built):
    rig, worker, marks, rcmw = tree_rig(make_rig, built)
    jid = rig.submit("tree")
    leader, grandchild = wait_tree(marks)
    assert pid_alive(leader) and pid_alive(grandchild)
    out = rcm("cancel", str(jid), env=rig.client_env())
    assert out.returncode == 0, out.stdout + out.stderr
    assert rig.wait_state(jid, ENDED, 60)["state"] == "cancelled"
    wait_until(
        lambda: not pid_alive(leader) and not pid_alive(grandchild), 30, "the job tree to be gone"
    )
    # 취소의 Ctrl-Break 는 잡 트리로만 간다 — 워커(앞단과 rcmw)는 그대로다
    assert worker.alive() and pid_is(rcmw)
    follow_up = rig.submit("tree")
    wait_until(lambda: rig.job(follow_up)["state"] == "running", 60, "the next job to run")


def running_slow_job(make_rig: Callable[..., Rig], built: Path) -> tuple[Rig, Worker, int, int]:
    rig = make_rig("slow")
    token = boot(rig, python_preset("slow", "import time; time.sleep(60)"))
    worker = rig.start_worker("w1", token, rust=exe_copy(rig, built))
    rcmw = worker.rcmw_pid()
    assert rcmw is not None
    jid = rig.submit("slow")
    rig.wait_state(jid, ("running",), 60)
    time.sleep(1)
    return rig, worker, rcmw, jid


def test_wm77_one_ctrl_break_reports_the_running_job_lost_and_exits_zero(make_rig, built):
    rig, worker, rcmw, jid = running_slow_job(make_rig, built)
    worker.proc.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined]
    wait_until(lambda: not worker.alive(), 30, "the front to end", fail=worker.text)
    assert worker.proc.returncode == 0, worker.text()
    assert not pid_is(rcmw), "rcmw is gone with the front's job"
    assert rig.job(jid)["state"] == "lost"


def test_wm77_a_second_ctrl_break_ends_it_at_once(make_rig, built):
    rig, worker, rcmw, jid = running_slow_job(make_rig, built)
    worker.proc.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined]
    worker.proc.send_signal(signal.CTRL_BREAK_EVENT)  # type: ignore[attr-defined]
    # 「바로」다 — 첫 Ctrl-Break 가 잡을 잃은 것으로 알리고 나가는 길을 기다리지 않는다
    began = time.monotonic()
    wait_until(lambda: not worker.alive(), 10, "the front to end at once", fail=worker.text)
    wait_until(lambda: not pid_is(rcmw), 10, "rcmw to end")
    assert time.monotonic() - began < 10
    # 둘째가 와도 첫째가 시작한 「잃음 보고」는 끝까지 간다 — 서버가 그 잡을 도는 채로 두지 않는다
    assert "stopped" in worker.text(), worker.text()
    assert rig.job(jid)["state"] == "lost", (rig.job(jid), worker.text())


# ── WM80 · WM96 ──────────────────────────────────────────────────────────────

NEWER_SERVER = (
    "import sys, remote_ci_monitor as m\n"
    "m.__version__ = '1.0.1'\n"
    "from remote_ci_monitor import cli\n"
    "sys.exit(cli.main(['serve', '--config', sys.argv[1]]))\n"
)


def test_wm80_wm96_a_newer_server_drains_the_worker_and_it_comes_back_as_the_same_worker(
    make_rig, built
):
    rig = make_rig("follow")
    token = boot(
        rig, python_preset("slow", "import time; time.sleep(5); print('::rcm::summary::ok')")
    )
    exe = exe_copy(rig, built)
    data = rig.tmp / "worker-w1"
    record = rig.tmp / "restart.json"
    env = front_env(rig, token, exe)
    argv = [sys.executable, str(DRIVER), str(record), "--", *worker_args(rig, data)]
    first = launch(rig, argv, env, data)
    wait_registered(rig, first)
    old_rcmw = first.rcmw_pid()
    old_folder = first.front_folder()
    assert old_rcmw is not None and old_folder is not None
    jid = rig.submit("slow")
    rig.wait_state(jid, ("running",), 60)

    # 서버를 다음 판으로 바꾼다 — 같은 설정 · 데이터 · 포트
    older = rig.procs[0]
    older.stop()
    rig.procs.remove(older)
    newer = Proc(
        [sys.executable, "-c", NEWER_SERVER, str(rig.config)], rig.env, rig.tmp / "newer.log"
    )
    rig.procs.append(newer)
    wait_until(lambda: rig.get("/api/health"), 60, "the newer server", fail=newer.text)

    # 드레인: 도는 잡은 끝까지 두고, 끝난 뒤 앞단이 다시 실행하러 나간다. 종료 코드는 0 이다
    wait_until(lambda: not first.alive(), 90, "the front to restart", fail=first.text)
    assert first.proc.returncode == 0, first.text()
    assert rig.wait_state(jid, ENDED, 30)["state"] == "succeeded"
    assert "restarting through the installed rcm for v1.0.1" in first.text()
    assert not pid_alive(old_rcmw), "the old rcmw ended with its job object"
    mark = json.loads(record.read_text(encoding="utf-8"))
    # WM96 — 잠금을 놓은 틈에도 `restarting` 표식이 있어 치우기는 살아 있는 워커로 본다
    assert mark["cleanup_state"] == "live_worker", mark
    assert any(mark["markers"]), mark
    assert "a worker is still running on this computer" in " ".join(mark["cleanup_lines"])
    assert mark["argv"][1:4] == [
        "-P",
        "-c",
        "import sys\nfrom remote_ci_monitor.cli import main\nsys.exit(main())\n",
    ]
    assert mark["argv"][4:] == worker_args(rig, data)
    assert mark["stamp"]

    # 새 판이 돈다(서버를 원래 판으로 돌려 둔다) — 다시 실행하는 명령을 그대로 실행한다
    newer.stop()
    rig.procs.remove(newer)
    rig.start_server()
    again = launch(rig, mark["argv"], {**env, "RCM_WORKER_RESTARTED_AT": mark["stamp"]}, data)
    # 서버는 옛 등록을 기억하므로 「새 rcmw 가 떴다」 로 기다린다(세션 파일의 pid 가 바뀐다)
    new_rcmw = wait_until(
        lambda: (p := again.rcmw_pid()) not in (None, old_rcmw) and p,
        60,
        "the restarted front to start a new rcmw",
        fail=again.text,
    )
    assert pid_is(new_rcmw)
    assert again.front_folder() == old_folder, "the same session folder, one worker per data_dir"
    assert [w["worker"] for w in rig.lanes()].count("w1") >= 1
    second = rig.submit("slow")
    assert rig.wait_state(second, ENDED, 90)["state"] == "succeeded"


# ── WM81 ─────────────────────────────────────────────────────────────────────


def stage_binary(rig: Rig, built: Path, *, digest: str | None, key: str) -> None:
    folder = rig.tmp / "binaries"
    leaf = folder / __version__ / WIN
    leaf.mkdir(parents=True)
    shutil.copy2(built, leaf / "rcmw.exe")
    sha = digest or hashlib.sha256(built.read_bytes()).hexdigest()
    (folder / __version__ / wb.SUMS_NAME).write_text(f"{sha}  {key}\n")
    rig.extra_server = f"worker_binaries_dir = '{folder}'\n"


def serve_and_connect(rig: Rig, *, wait: float = 12) -> tuple[Worker, list[dict]]:
    token = boot(rig, DEMO)
    data = rig.tmp / "worker-w1"
    env = {**rig.env, "RCM_WORKER_TOKEN": token, "RCM_WORKER_IMPLEMENTATION": "rust"}
    worker = launch(rig, [*RCM, *worker_args(rig, data)], env, data)
    deadline = time.monotonic() + wait
    while time.monotonic() < deadline and worker.alive() and not registered(rig):
        time.sleep(0.1)
    assert rig.recorder is not None
    sent = [
        json.loads(r["body"])
        for r in rig.recorder.snapshot()
        if r["target"] == "/worker/register" and r["body"]
    ]
    return worker, sent


def test_wm81_a_matching_sums_line_makes_the_windows_worker_fetch_and_run_the_served_rcmw(
    make_rig, built
):
    rig = make_rig("serve-ok", record=True)
    stage_binary(rig, built, digest=None, key=f"{WIN}/rcmw.exe")
    worker, registers = serve_and_connect(rig)
    assert worker.alive(), worker.text()
    assert registers and registers[-1].get("worker_impl") == "rust", registers
    assert pid_is(worker.rcmw_pid()), "the served file is what runs"
    jid = rig.submit("demo")
    assert rig.wait_state(jid, ENDED, 90)["state"] == "succeeded"


def test_wm81_a_sums_line_that_does_not_match_is_refused_and_nothing_runs(make_rig, built):
    rig = make_rig("serve-bad", record=True)
    stage_binary(rig, built, digest="0" * 64, key=f"{WIN}/rcmw.exe")
    worker, registers = serve_and_connect(rig, wait=8)
    # 1.0.0 의 규칙 그대로다: 지문이 서버의 줄과 다르면 종료 2 이고 Python 으로 물러나지 않는다
    wait_until(lambda: not worker.alive(), 30, "the front to refuse", fail=worker.text)
    assert worker.proc.returncode == 2, worker.text()
    assert "does not match the server's" in worker.text()
    assert registers == [] and not registered(rig)


def test_wm81_a_sums_line_for_another_file_name_serves_nothing_and_the_worker_runs_python(
    make_rig, built
):
    rig = make_rig("serve-none", record=True)
    stage_binary(rig, built, digest=None, key=f"{WIN}/rcmw")  # `.exe` 가 빠진 줄
    worker, registers = serve_and_connect(rig)
    assert worker.alive(), worker.text()
    assert registers and registers[-1].get("worker_impl") is None, registers
    assert (
        f"no rcmw {__version__} for {WIN} on the server — running the Python worker"
        in worker.text()
    )
    assert worker.rcmw_pid() is None
    jid = rig.submit("demo")
    assert rig.wait_state(jid, ENDED, 90)["state"] == "succeeded"


# ── WM83 · WM123 ─────────────────────────────────────────────────────────────


def pair_worker(rig: Rig, admin: str, host_name: str) -> dict:
    """진짜 서버의 `POST /pair` · `/pair/exchange` 로 짝지어 `{token, pair_secret}` 를 받는다."""
    import secrets
    import urllib.error
    import urllib.request

    from remote_ci_monitor.core import pairing as cp

    def post(path: str, body: dict, token: str | None = None) -> dict:
        req = urllib.request.Request(
            rig.url + path,
            data=json.dumps(body).encode(),
            headers={"Content-Type": "application/json"},
            method="POST",
        )
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        try:
            with urllib.request.urlopen(req, timeout=20) as resp:
                return json.loads(resp.read())
        except urllib.error.HTTPError as e:
            raise AssertionError(f"{path}: {e.code} {e.read().decode(errors='replace')}") from e

    opened = post("/pair", {"kind": "worker", "pool": "win"}, admin)
    code_key = cp.pair_code_key(cp.normalize_pair_code(opened["code"]))
    nonce = secrets.token_hex(32)
    out = post(
        "/pair/exchange",
        {
            "v": 1,
            "kind": "worker",
            "host_name": host_name,
            "worker_nonce": nonce,
            "proof": cp.exchange_proof(code_key, "worker", host_name, nonce),
        },
    )
    assert cp.verify_exchange_response(code_key, "worker", host_name, nonce, out), out
    return out


def leave_run(
    make_rig: Callable[..., Rig], name: str, built: Path | None, *, paired: bool = False
) -> dict:
    """워커 하나를 띄우고 `rcm leave --yes --json` 을 돌려, 보이는 결과를 모아 돌려준다.
    `paired` 면 서버와 짝지은 워커(`pair_secret`)다 — 떠나기의 답이 서명돼 와서 `proven` 이 된다."""
    rig = make_rig(name)
    if paired:
        rig.write_config(DEMO, f"public_url = {json.dumps(rig.url)}\n")
        rig.client = rig.token("laptop")
        admin = rig.token("root", "--admin")
        rig.start_server()
        paired_out = pair_worker(rig, admin, "w1")  # 토큰 이름이 워커 이름이다
        token = paired_out["token"]
    else:
        token = boot(rig, DEMO)
    data = rig.tmp / "worker-w1"
    config = rig.tmp / "worker.toml"
    lines = [
        f"server = {json.dumps(rig.url)}",
        f"token = {json.dumps(token)}",
        'name = "w1"',
        'pool = "win"',
        "lanes = 1",
        f"data_dir = {json.dumps(str(data))}",
    ]
    if paired:
        lines.append(f"pair_secret = {json.dumps(paired_out['pair_secret'])}")
    if built is not None:
        lines += [
            'implementation = "rust"',
            f"rust_binary = {json.dumps(str(exe_copy(rig, built)))}",
        ]
    config.write_text("\n".join(lines) + "\n", encoding="utf-8")
    worker = launch(rig, [*RCM, "worker", "--config", str(config)], dict(rig.env), data)
    wait_registered(rig, worker)
    rcmw = worker.rcmw_pid()
    assert (rcmw is not None) == (built is not None)
    done = rcm("leave", "--config", str(config), "--yes", "--json", env=rig.env, timeout=180)
    wait_until(lambda: not worker.alive(), 60, "the front to end", fail=worker.text)
    assert not pid_is(rcmw), "no rcmw is left running"
    doc = json.loads(done.stdout.strip().splitlines()[0])
    return {
        "exit": done.returncode,
        "front_exit": worker.proc.returncode,
        "state": doc["state"],
        "proven": doc.get("proven"),
        "cancelled": doc["cancelled"],
        "still_listed": registered(rig),
        "left_marker": (data / "left.json").is_file(),
        "config_kept": config.is_file(),
        "text": worker.text(),
        "data": data,
    }


def test_wm83_wm123_the_windows_rcmw_worker_leaves_like_the_python_worker(make_rig, built):
    python = leave_run(make_rig, "py", None)
    rust = leave_run(make_rig, "rs", built)
    keys = (
        "exit",
        "front_exit",
        "state",
        "proven",
        "cancelled",
        "still_listed",
        "left_marker",
        "config_kept",
    )
    assert {k: rust[k] for k in keys} == {k: python[k] for k in keys}
    assert python["exit"] == 0 and python["state"] == "removed" and not python["still_listed"]
    # WM123 — rcmw 가 떠나기 코드로 끝났고, 앞단은 Job 이 빈 뒤 잠금을 놓고 치우기를 부른다
    assert "this worker left its coordinator" in rust["text"]
    assert "the installed rcm removes its worker data" in rust["text"]


def test_wm83_b_f4_a_paired_windows_worker_leaves_the_same_with_a_proven_answer(make_rig, built):
    # 짝지은 워커의 떠나기는 서버의 서명한 답을 확인한다(`proven`). Python 과 rcmw 가 같다
    python = leave_run(make_rig, "py", None, paired=True)
    rust = leave_run(make_rig, "rs", built, paired=True)
    keys = ("exit", "front_exit", "state", "proven", "cancelled", "still_listed", "left_marker")
    assert {k: rust[k] for k in keys} == {k: python[k] for k in keys}, (python, rust)
    assert python["exit"] == 0 and python["state"] == "removed" and python["proven"] is True
    assert not python["still_listed"] and not (python["data"] / "worker-sessions").exists()
    assert not (rust["data"] / "worker-sessions").exists(), rust["text"]


@pytest.mark.parametrize("impl", ["python", "rust"])
def test_wm123_the_leave_cleanup_removes_the_worker_session_folder(make_rig, built, impl):
    out = leave_run(make_rig, impl, built if impl == "rust" else None)
    assert not (out["data"] / "worker-sessions").exists(), out["text"]
