"""M13 PR4 — 끊기와 치우기(§4.8)의 시험. 이 조각은 표식(RP208)이다.

Rust 쪽은 `cargo test marker::tests::rp208_` 를 감싼다. 두 구현은 같은 벡터를 읽는다.
"""

from __future__ import annotations

import contextlib
import fcntl
import hashlib
import json
import os
import signal
import subprocess
import time
from pathlib import Path

import pytest

import rust_tool
from home_isolation import isolated_home_env
from m10_system_guard import refuse_real_system  # noqa: F401  (픽스처)
from remote_ci_monitor import leave_marker, worker_helper, worker_launch
from remote_ci_monitor.config import WorkerConfig
from test_e2e_pair_move_rust_m13 import claim_doc, seen, serve
from test_e2e_pair_rust_m13 import settle, stop, wait_until
from test_pairing_client import Coordinator, Recorder

VECTOR = Path(__file__).parent / "vectors" / "pairing" / "left_marker.json"


def rows() -> list[dict]:
    return json.loads(VECTOR.read_text(encoding="utf-8"))["rows"]


def test_rp208_python_answers_every_row_of_the_vector(tmp_path):
    # RP208 — M10 의 leave_marker 가 벡터의 표와 같은 답을 낸다
    assert len(rows()) >= 7
    for i, row in enumerate(rows()):
        folder = tmp_path / str(i)
        folder.mkdir()
        if "file" in row:
            (folder / leave_marker.MARKER_NAME).write_text(row["file"], encoding="utf-8")
        if "symlink_to" in row:
            (folder / "real.json").write_text(row["symlink_to"], encoding="utf-8")
            (folder / leave_marker.MARKER_NAME).symlink_to(folder / "real.json")
        got = leave_marker.read_marker(folder)
        sha = row["token_sha256"]
        state = got["state"] if got is not None and got["token_sha256"] == sha else None
        assert state == row["state"], row["id"]


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp208_marker_rs_answers_every_row_of_the_vector(request):
    # RP208 — marker.rs 가 같은 표에 같은 답을 낸다
    passed, output = rust_tool.cargo_test("marker::tests::rp208_", request)
    assert passed >= 2, output[-3000:]


# ── 도우미 `cleanup`(RP125 · RP127 · RP231) ─────────────────────────────────────────────────────

TOKEN = "tok-cleanup"
OWN = "1" * 32
DEAD = "2" * 32


def _box(home: Path) -> tuple[Path, Path]:
    config = home / ".config" / "rcm" / "worker.toml"
    config.parent.mkdir(parents=True)
    data = home / ".local" / "share" / "rcm-worker"
    data.mkdir(parents=True)
    config.write_text(
        f'server = "http://127.0.0.1:9"\ntoken = "{TOKEN}"\ndata_dir = "{data}"\nname = "w1"\n'
        'implementation = "rust"\n',
        encoding="utf-8",
    )
    config.chmod(0o600)
    return config, data


def _start(token: str = TOKEN, **extra) -> dict:
    return {
        "v": 1,
        "kind": "cleanup",
        "session_id": OWN,
        "server": "http://127.0.0.1:9",
        "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
        "last_ok": None,
        "reason": "token_rejected",
        **extra,
    }


def _session(data: Path, name: str) -> Path:
    folder = data / "worker-sessions" / name
    folder.mkdir(parents=True)
    (folder / "lock").write_bytes(b"")
    return folder


def _run(config: Path, start: dict) -> list[dict]:
    out: list[dict] = []
    worker_helper.run_helper("cleanup", start, ["worker", "--config", str(config)], out.append)
    return out


def test_rp125_a_cleanup_with_the_parents_session_lock_held_is_not_a_live_worker(
    refuse_real_system,  # noqa: F811
):
    # RP125 — 부모의 세션 잠금은 쥔 채로 두고 죽은 세션은 잠금이 놓여 있다 → worker.toml 이 지워진다
    config, data = _box(refuse_real_system)
    own = _session(data, OWN)
    _session(data, DEAD)
    fd = os.open(own / "lock", os.O_RDWR)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        out = _run(config, _start())
    finally:
        os.close(fd)
    assert out and out[-1]["type"] == "done", out
    assert not config.exists()


def test_rp127_files_outside_the_name_list_keep_their_bytes(refuse_real_system):  # noqa: F811
    # RP127 — 워커 data_dir 이 사용자 파일이 있는 다른 폴더다
    config, data = _box(refuse_real_system)
    (data / "notes.txt").write_bytes(b"mine\n")
    (data / "workspaces").mkdir()
    out = _run(config, _start())
    assert out and out[-1]["type"] == "done"
    assert (data / "notes.txt").read_bytes() == b"mine\n"
    assert not (data / "workspaces").exists()
    assert not config.exists()


def test_rp231_a_marker_of_another_token_is_rewritten_for_the_file_token(
    refuse_real_system,  # noqa: F811
):
    # RP231 — 다른 토큰의 표식이어도 worker.toml 의 토큰이 시작 메시지와 같으면 도우미가 바꿔 쓴다
    config, data = _box(refuse_real_system)
    leave_marker.write_marker(
        data,
        server="http://old",
        name="old",
        token_sha256="c" * 64,
        at="2026-12-01T00:00:00Z",
        state="left",
        proven=True,
    )
    out = _run(config, _start())
    assert out and out[-1]["type"] == "done"
    assert not config.exists()


# ── 도는 Rust 워커가 표식을 본다(RP114 ~ RP117 · RP129 · RP207) ─────────────────────────────────

CLAIM = ("POST", "/worker/claim")


@pytest.fixture
def binary(request):
    return rust_tool.release_binary(request)


@pytest.fixture
def box():
    coord, rec = Coordinator(), Recorder()
    yield coord, rec
    rec.released.set()
    rec.close()


def _mark(data: Path, token: str, state: str) -> None:
    data.mkdir(parents=True, exist_ok=True)
    err = leave_marker.write_marker(
        data,
        server="http://127.0.0.1:9",
        name="w1",
        token_sha256=hashlib.sha256(token.encode()).hexdigest(),
        at="2026-12-08T00:00:00Z",
        state=state,
        proven=True,
    )
    assert err is None


def _launch(
    binary,
    tmp_path,
    coord,
    url,
    *,
    grace=10,
    config=None,
    helper=None,
    once=False,
    lanes=1,
    path_front=None,
) -> subprocess.Popen:
    """짝지은 Rust 워커. `config` 가 있으면 다시 실행할 앞단이 그 파일을 읽는다.
    `helper` 는 도우미를 띄울 명령(`argv`)을 바꾼다 — 도우미 대역이다."""
    cfg = WorkerConfig(
        server=url,
        token=coord.token,
        pair_secret=coord.pair_secret,
        data_dir=str(tmp_path / "wd"),
        name="w1",
        grace_seconds=grace,
        lanes=lanes,
        implementation="rust",
    )
    argv = ["worker"] + (["--config", str(config)] if config else [])
    doc = worker_launch.handoff(cfg, once=once, following=False, follow_tail=None, follow_argv=argv)
    if helper:
        doc["helper"]["argv"] = list(helper)
    fd = worker_launch.handoff_fd(doc)
    path = os.environ.get("PATH", "")
    if path_front:
        path = f"{path_front}{os.pathsep}{path}"
    env = isolated_home_env(tmp_path, {"PATH": path})
    try:
        return subprocess.Popen(
            [str(binary), "run", "--handoff-fd", str(fd), "--", "worker"],
            pass_fds=(fd,),
            env=env,
            cwd=tmp_path,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
    finally:
        os.close(fd)


def _config(tmp_path: Path, coord, url: str, *, grace: int = 10, extra: str = "") -> Path:
    """앞단이 다시 실행되어 읽는 `worker.toml` — 진짜 홈이 아니라 시험의 홈 아래다."""
    path = tmp_path / "home" / ".config" / "rcm" / "worker.toml"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(
        f'server = "{url}"\ntoken = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n'
        f'data_dir = "{tmp_path / "wd"}"\nname = "w1"\nimplementation = "rust"\n'
        f"grace_seconds = {grace}\n{extra}",
        encoding="utf-8",
    )
    path.chmod(0o600)
    return path


def _authorized(rec) -> int:
    return sum(1 for s in rec.seen if any(k.lower() == "authorization" for k in s.headers))


def _gone(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


def _job_pid(path: Path) -> int:
    wait_until(lambda: path.exists() and path.read_text().strip(), "the job pid", timeout=30)
    return int(path.read_text().strip())


TERM_TRAP = "trap 'echo t > {term}; exit 0' TERM\necho $$ > {pid}\nwhile :; do sleep 0.1; done\n"
DEAF = "trap '' TERM\necho $$ > {pid}\nwhile :; do sleep 0.1; done\n"


def _running(binary, tmp_path, box, script, **kw):
    coord, rec = box
    serve(rec, coord, job=claim_doc({}), script=script)
    proc = _launch(binary, tmp_path, coord, rec.url, **kw)
    wait_until(lambda: seen(rec, "POST", "/worker/jobs/1/phase"), "the job running", timeout=60)
    return proc


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp114_rp115_a_leaving_marker_stops_the_claims_and_terms_the_running_job(
    binary, tmp_path, box
):
    # RP114 · RP115 — 표식 `leaving` 을 쓰면 새 claim 이 멎고 도는 잡의 그룹이 SIGTERM 을 받는다
    coord, rec = box
    pid_file, term = tmp_path / "pid", tmp_path / "term"
    proc = _running(binary, tmp_path, box, TERM_TRAP.format(term=term, pid=pid_file))
    try:
        pgid = _job_pid(pid_file)
        _mark(tmp_path / "wd", coord.token, "leaving")
        wait_until(term.exists, "SIGTERM at the job", timeout=10)
        wait_until(lambda: _gone(pgid), "the job group gone", timeout=20)
        settled = len(seen(rec, *CLAIM))
        time.sleep(3)
        assert len(seen(rec, *CLAIM)) == settled, "a claim after the marker"
    finally:
        stop(proc)


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp117_the_same_process_becomes_the_python_notifier_once_the_job_is_gone(
    binary, tmp_path, box
):
    # RP117 — 잡이 사라진 뒤 같은 pid 가 앞단으로 다시 실행되어 알리미가 되고
    # `GET /worker/device` 를 보낸다
    coord, rec = box
    pid_file, term = tmp_path / "pid", tmp_path / "term"
    config = _config(tmp_path, coord, rec.url)
    serve(rec, coord, job=claim_doc({}), script=TERM_TRAP.format(term=term, pid=pid_file))
    proc = _launch(binary, tmp_path, coord, rec.url, config=config)
    try:
        wait_until(lambda: seen(rec, "POST", "/worker/jobs/1/phase"), "the job", timeout=60)
        _job_pid(pid_file)
        _mark(tmp_path / "wd", coord.token, "leaving")
        wait_until(lambda: seen(rec, "GET", "/worker/device"), "the notifier's read", timeout=60)
        assert proc.poll() is None, "the process ended instead of becoming the notifier"
    finally:
        stop(proc)


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp129_a_left_marker_blocks_the_token_and_cleans_up_when_the_job_ends(
    binary, tmp_path, box
):
    # RP129 — 다른 프로세스가 표식을 `left` 로 바꾼다 → 토큰 요청이 멎고, 잡이 끝난 뒤
    # worker.toml 이 없다
    coord, rec = box
    go = tmp_path / "go"
    config = _config(tmp_path, coord, rec.url)
    script = f'while [ ! -f "{go}" ]; do sleep 0.1; done\n'
    serve(rec, coord, job=claim_doc({}), script=script)
    proc = _launch(binary, tmp_path, coord, rec.url, config=config)
    try:
        wait_until(lambda: seen(rec, "POST", "/worker/jobs/1/phase"), "the job", timeout=60)
        _mark(tmp_path / "wd", coord.token, "left")
        # 워커가 표식을 보는 때는 박동 간격과 부하에 달렸다 — 요청이 3초 멎을 때까지 기다린 뒤 센다
        settled = settle(lambda: _authorized(rec), "the token requests")
        time.sleep(3)
        assert _authorized(rec) == settled, "a request carried the token after the marker"
        assert proc.poll() is None and config.exists(), "the job was cut short"
        go.write_text("go")
        try:
            code = proc.wait(timeout=40)
        except subprocess.TimeoutExpired:
            code = None
    finally:
        out = stop(proc)
    assert code == 0, out
    assert not config.exists(), out
    assert _authorized(rec) == settled, "the finish report carried the token after the marker"


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp116_a_job_that_ignores_sigterm_does_not_stop_the_beat(binary, tmp_path, box):
    # RP116 — 표식 뒤 박동(`left.lock` 의 mtime)이 잡을 기다리는 동안에도 5초마다 이어진다
    coord, rec = box
    pid_file = tmp_path / "pid"
    proc = _running(binary, tmp_path, box, DEAF.format(pid=pid_file), grace=30)
    pgid = _job_pid(pid_file)
    try:
        _mark(tmp_path / "wd", coord.token, "leaving")
        lock = tmp_path / "wd" / leave_marker.LOCK_NAME
        stamps: list[tuple[float, float]] = []
        until = time.monotonic() + 15
        while time.monotonic() < until:
            if lock.exists():
                m = lock.stat().st_mtime
                if not stamps or m != stamps[-1][1]:
                    stamps.append((time.monotonic(), m))
            time.sleep(0.25)
        assert len(stamps) >= 3, stamps
        # 간격은 워커가 적은 mtime 으로 잰다 — 시험이 알아챈 때는 부하에서 폴링이 밀리면 줄어든다
        assert all(b[1] - a[1] >= 4.0 for a, b in zip(stamps, stamps[1:], strict=False)), stamps
    finally:
        stop(proc)
        with contextlib.suppress(ProcessLookupError):
            os.killpg(pgid, signal.SIGKILL)


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
@pytest.mark.parametrize("state", ["leaving", "left"])
def test_rp207_a_marker_of_another_token_changes_nothing(binary, tmp_path, box, state):
    # RP207 — 다른 토큰의 표식은 없는 것이다 — claim 이 이어지고 잡은 신호를 받지 않는다
    coord, rec = box
    pid_file, term = tmp_path / "pid", tmp_path / "term"
    proc = _running(binary, tmp_path, box, TERM_TRAP.format(term=term, pid=pid_file), lanes=2)
    try:
        _job_pid(pid_file)
        _mark(tmp_path / "wd", "somebody-else", state)
        before = len(seen(rec, "POST", "/worker/heartbeat"))
        claims = len(seen(rec, "POST", "/worker/claim"))
        wait_until(
            lambda: len(seen(rec, "POST", "/worker/heartbeat")) >= before + 4, "beats", timeout=20
        )
        # 둘째 레인이 표식 뒤에도 claim 을 이어 보낸다
        assert len(seen(rec, "POST", "/worker/claim")) > claims
        assert not term.exists() and proc.poll() is None
        assert not (tmp_path / "wd" / leave_marker.LOCK_NAME).exists()
    finally:
        stop(proc)
