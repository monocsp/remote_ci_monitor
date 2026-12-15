"""M13 PR5 — 짝지은 Rust 서브가 메인이 된다(`docs/m13-workplan.md` §4.10, RP142 ~ RP158 · RP210).

세 층으로 본다.

- 같은 프로세스: 도우미 `handover` · `retired` 의 Python 쪽, 러너의 잠금과 거절, 서버가 짝지은 Rust
  워커를 대상으로 고르는지. 시계는 주입한다 — 진짜 sleep 이 없다.
- 진짜 `rcmw` + 진짜 Python 도우미 + 옛 메인 A 의 대역(`FakeA`, `Recorder` 위): 제안이 오고
  러너가 점검 · 복사를 하고 `rcmw` 가 새 claim 을 멈추고 진행을 싣고 되돌림에서 다시 실행한다.
- 앞단: 교체 도중에 다시 뜬 짝지은 Rust 설정은 `rcmw` 를 받지 않고 Python 워커로 돈다.

(live) 행 RP158 은 시험용 컴퓨터 두 대가 필요해 여기서 짓지 않는다 — `scripts/acceptance` 의 몫이다.
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import subprocess
import sys
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

import rust_tool
from handover_support import HandoverServer, fake_services  # noqa: F401  (픽스처)
from home_isolation import isolated_home_env
from m10_system_guard import refuse_real_system  # noqa: F401  (픽스처)
from remote_ci_monitor import __version__, become, worker_helper, worker_launch
from remote_ci_monitor.client import WorkerClient
from remote_ci_monitor.config import WorkerConfig
from remote_ci_monitor.core import handover as ch
from remote_ci_monitor.handover import MARKER_FILE, RETIRED_SERVER_FILE
from test_e2e_pair_move_rust_m13 import make_config, seen, serve
from test_e2e_pair_rust_m13 import settle, stop, wait_until
from test_pairing_client import Coordinator, Recorder, jbody

HID = "h1"
NAME = "build-02"
RUN = "handover-run.json"
FIFTEEN = pytest.mark.slow

needs_rust = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)


# ── 같은 프로세스: 서버 · 잠금 · 거절 ────────────────────────────────────────────────────────────


@pytest.fixture
def srv(tmp_path, fake_services):  # noqa: F811
    s = HandoverServer(tmp_path)
    s.paired(NAME)
    yield s
    s.close()


def test_rp142_only_the_paired_rust_worker_is_an_eligible_target(srv):
    # RP142 — 짝지은 Rust 워커(등록에 `worker_impl: "rust"`)와 손으로 만든 토큰의 워커
    srv.registered(NAME, worker_impl="rust")
    srv.registered("build-03")  # 손으로 만든 토큰 — 짝이 아니다
    status, body = srv.api("GET", "/api/handover/targets")
    assert status == 200, body
    eligible = {t["name"]: t["eligible"] for t in body}
    assert eligible[NAME] is True and eligible["build-03"] is False, eligible


def test_rp155_a_rust_target_that_is_cut_off_on_screen_while_offered_ends_target_left(srv):
    # RP155 — 대상이 Rust 워커여도 화면의 끊기는 교체를 `target_left` 로 닫는다
    srv.registered(NAME, worker_impl="rust")
    srv.offer(NAME)
    assert srv.state() == ch.OFFERED
    status, body = srv.req(
        "POST", "/worker/leave", token=NAME, json_body={"v": 1, "jobs": []}, legacy=True
    )
    assert status in (200, 202), (status, body)
    assert srv.row() is None
    assert srv.store.handover_last()["code"] == ch.CODE_TARGET_LEFT


def worker_toml(tmp_path: Path, server: str, coord: Coordinator) -> Path:
    path = tmp_path / "worker.toml"
    path.write_text(
        f'server = "{server}"\ntoken = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n'
        f'implementation = "rust"\ndata_dir = "{tmp_path / "wd"}"\nname = "w1"\n',
        encoding="utf-8",
    )
    path.chmod(0o600)
    (tmp_path / "wd").mkdir(exist_ok=True)
    return path


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


class FakeA:
    """옛 메인 A 의 대역 — heartbeat 로 제안을 주고 점검 · 복사 길을 답한다."""

    def __init__(self, rec: Recorder, coord: Coordinator, *, files: dict[str, bytes] | None = None):
        self.rec, self.coord = rec, coord
        self.state = "offered"
        self.armed = False
        self.cancelled = False
        self.beats: list[dict[str, Any]] = []
        self.answers: list[dict[str, Any]] = []
        self.aborts: list[dict[str, Any]] = []
        self.files = files or {}
        self.files_bytes = 0
        self.k = bytes.fromhex(coord.pair_secret.split(":", 1)[1])
        rec.routes[("POST", "/worker/heartbeat")] = self.heartbeat
        rec.routes[("GET", "/worker/handover/plan")] = self.plan
        rec.routes[("POST", "/worker/handover/answer")] = self.answer
        rec.routes[("POST", "/worker/handover/abort")] = self.abort
        rec.routes[("GET", "/worker/handover/files")] = lambda r, s: jbody(
            200, [{"path": p, "size": len(b), "mtime_ns": 1} for p, b in self.files.items()]
        )
        rec.routes[("GET", "/worker/handover/sum")] = self.sum
        rec.routes[("GET", "/worker/handover/file")] = self.file

    def section(self) -> dict[str, Any] | None:
        if not self.armed or self.cancelled:
            return None
        return {"id": HID, "role": "target", "state": self.state, "seen_addr": "127.0.0.1"}

    def heartbeat(self, r, s):
        self.beats.append(json.loads(s.body or b"{}"))
        out: dict[str, Any] = {"timeout_seconds": 60}
        if (sec := self.section()) is not None:
            out["handover"] = sec
        return jbody(200, out)

    def plan(self, r, s):
        secret = ch.new_dh_secret(0x1234567890ABCDEF1234567890ABCDEF)
        dh_a = ch.dh_public(secret)
        return jbody(
            200,
            {
                "version": __version__,
                "now": datetime.now(UTC).isoformat(),
                "sizes": {"files_bytes": self.files_bytes, "db_bytes": 0},
                "dh_a": dh_a,
                "dh_a_mac": ch.dh_mac(self.k, "a", HID, dh_a),
                "port": 8787,
                "paths": [],
            },
        )

    def answer(self, r, s):
        body = json.loads(s.body)
        self.answers.append(body)
        if body.get("ready"):
            self.state = "copying"
        return jbody(200, {})

    def abort(self, r, s):
        self.aborts.append(json.loads(s.body))
        return jbody(200, {})

    def sum(self, r, s):
        rel = s.path.split("path=")[1].split("&")[0].replace("%2F", "/")
        return jbody(200, {"sha256": hashlib.sha256(self.files[rel]).hexdigest()})

    def file(self, r, s):
        rel = s.path.split("path=")[1].split("&")[0].replace("%2F", "/")
        return 200, {"Content-Type": "application/octet-stream"}, self.files[rel]


def test_rp151_a_second_runner_waits_thirty_seconds_for_the_lock_and_leaves_the_run_file(tmp_path):
    # RP151 — 러너의 잠금을 다른 프로세스가 쥔 채 도우미 handover 를 부른다. 주입 시계로 30초를 민다
    import fcntl

    rec = Recorder()
    coord = Coordinator()
    cfg = worker_toml(tmp_path, rec.url, coord)
    wd = tmp_path / "wd"
    (wd / RUN).write_bytes(b'{"keep": "me"}')
    held = os.open(wd / become.LOCK_FILE, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(held, fcntl.LOCK_EX)
    clock = [0.0]
    deps = become.RunnerDeps(
        mono_fn=lambda: clock[0],
        wait=lambda s: clock.__setitem__(0, clock[0] + s) or False,
    )
    out: list[dict] = []
    try:
        worker_helper.run_helper(
            "handover",
            {
                "v": 1,
                "kind": "handover",
                "session_id": "0" * 32,
                "server": rec.url,
                "token_sha256": sha(coord.token),
                "handover": {"id": HID, "role": "target", "state": "offered"},
            },
            ["worker", "--config", str(cfg)],
            out.append,
            handover_deps=deps,
            handover_config_dir=tmp_path / "cfg",
            handover_server_data=tmp_path / "data",
        )
    finally:
        os.close(held)
        rec.close()
    assert out[-1]["type"] == "done" and out[-1]["ok"] is False, out
    assert (wd / RUN).read_bytes() == b'{"keep": "me"}'
    assert clock[0] >= 30.0
    assert rec.seen == [] or all("handover" not in s.path for s in rec.seen)


def run_check_helper(tmp_path: Path, rec: Recorder, coord: Coordinator, *, sizes: int = 0):
    """점검만 하는 도우미 한 번 — 점검이 거절하면(`sizes` 가 크다) 끝난다."""
    fake = FakeA(rec, coord)
    fake.armed = True
    fake.files_bytes = sizes
    serve(rec, coord)
    fake.__init__(rec, coord)  # serve 가 덮은 길을 되돌린다
    fake.armed = True
    fake.files_bytes = sizes
    cfg = worker_toml(tmp_path, rec.url, coord)
    out: list[dict] = []
    worker_helper.run_helper(
        "handover",
        {
            "v": 1,
            "kind": "handover",
            "session_id": "0" * 32,
            "server": rec.url,
            "token_sha256": sha(coord.token),
            "handover": fake.section(),
        },
        ["worker", "--config", str(cfg)],
        out.append,
        handover_deps=become.RunnerDeps(
            platform="linux",
            wait=lambda s: False,
            disk_free=lambda path: 10**13,
            scan_services=lambda: [],
            port_free=lambda port: True,
        ),
        handover_config_dir=tmp_path / "cfg",
        handover_server_data=tmp_path / "data",
    )
    return fake, out


def test_rp210_a_refusing_runner_leaves_no_run_file_in_the_helper_or_in_the_python_worker(
    tmp_path,
):
    # RP210 — 대상의 점검이 target_disk_short 로 거절한 뒤의 워커 data_dir. 도우미로 도는 러너
    rec = Recorder()
    coord = Coordinator()
    try:
        fake, out = run_check_helper(tmp_path, rec, coord, sizes=10**15)
        assert [m["type"] for m in out if m["type"] == "end"] == ["end"], out
        assert {"v": 1, "type": "end", "how": "stay"} in out
        assert fake.answers and fake.answers[-1]["code"] == "target_disk_short", fake.answers
        assert not (tmp_path / "wd" / RUN).exists()
        # Python 워커 안의 러너
        py = tmp_path / "py"
        py.mkdir()
        client = WorkerClient(rec.url, coord.token, pair_secret=coord.pair_secret)
        runner = become.HandoverRunner(
            client,
            pair_secret=coord.pair_secret,
            worker_data=py,
            config_dir=py / "cfg",
            server_data_dir=py / "data",
            handover=fake.section(),
            deps=become.RunnerDeps(
                platform="linux", wait=lambda s: False, disk_free=lambda path: 10**13
            ),
        )
        assert runner.run() == "refused"
        assert not (py / RUN).exists()
    finally:
        rec.close()


def test_rp153_a_rollback_after_the_jobs_were_told_to_finish_ends_with_restart(tmp_path):
    # RP153 — 복사 중에 A 의 관리자가 교체를 취소한다. 도우미는 `restart` 로 끝낸다
    import queue

    rec = Recorder()
    coord = Coordinator()
    try:
        fake = FakeA(rec, coord)
        serve(rec, coord)
        FakeA.__init__(fake, rec, coord)
        fake.armed = True
        fake.state = "copying"
        cfg = worker_toml(tmp_path, rec.url, coord)
        feed: queue.Queue = queue.Queue()
        sent = []

        def beats():
            while True:
                item = feed.get()
                if item is None:
                    return
                yield item

        waits = [0]

        def wait(seconds: float) -> bool:
            waits[0] += 1
            assert waits[0] < 400, "the runner never ended"
            if waits[0] == 2:  # 두 번째 기다림에 A 가 교체를 취소한다
                feed.put({"v": 1, "type": "heartbeat", "handover": None, "running": 0})
            time.sleep(0.005)
            return False

        out: list[dict] = []
        worker_helper.run_helper(
            "handover",
            {
                "v": 1,
                "kind": "handover",
                "session_id": "0" * 32,
                "server": rec.url,
                "token_sha256": sha(coord.token),
                "handover": fake.section(),
            },
            ["worker", "--config", str(cfg)],
            lambda m: (out.append(m), sent.append(m["type"])),
            beats=beats(),
            handover_deps=become.RunnerDeps(
                platform="linux",
                wait=wait,
                disk_free=lambda path: 10**13,
                scan_services=lambda: [],
                port_free=lambda port: True,
                manager=lambda: None,
            ),
            handover_config_dir=tmp_path / "cfg",
            handover_server_data=tmp_path / "data",
        )
        feed.put(None)
    finally:
        rec.close()
    assert "finish_jobs" in sent, sent
    assert {"v": 1, "type": "end", "how": "restart"} in out, out
    assert fake.aborts, "the old coordinator was told about the rollback"
    assert not (tmp_path / "wd" / RUN).exists()


def test_rp154_the_private_exponent_is_in_no_argument_no_environment_and_no_line(tmp_path, capsys):
    # RP154 — 교체 도중 러너의 비밀(`dh_b_secret`)이 도우미의 인자 · env · 로그 · 말에 없다
    rec = Recorder()
    coord = Coordinator()
    try:
        fake = FakeA(rec, coord)
        serve(rec, coord)
        FakeA.__init__(fake, rec, coord)
        fake.armed = True
        cfg = worker_toml(tmp_path, rec.url, coord)
        out: list[dict] = []
        worker_helper.run_helper(
            "handover",
            {
                "v": 1,
                "kind": "handover",
                "session_id": "0" * 32,
                "server": rec.url,
                "token_sha256": sha(coord.token),
                "handover": fake.section(),
            },
            ["worker", "--config", str(cfg)],
            out.append,
            handover_deps=become.RunnerDeps(
                platform="linux",
                wait=lambda s: True,  # 점검이 끝나고 복사에서 멈춘다
                disk_free=lambda path: 10**13,
                scan_services=lambda: [],
                port_free=lambda port: True,
            ),
            handover_config_dir=tmp_path / "cfg",
            handover_server_data=tmp_path / "data",
        )
    finally:
        rec.close()
    state = json.loads((tmp_path / "wd" / RUN).read_text())
    secret = state["dh_b_secret"]
    assert secret
    text = json.dumps(out) + " ".join(worker_helper.helper_argv()) + json.dumps(dict(os.environ))
    text += capsys.readouterr().err  # 도우미의 로그
    text += "".join(s.body.decode("utf-8", "replace") for s in rec.seen)
    assert secret not in text


# ── 앞단: 교체 도중의 재시작 ────────────────────────────────────────────────────────────────────


def front_environment(tmp_path: Path):
    return isolated_home_env(tmp_path)


def test_rp150_a_paired_rust_config_with_a_run_file_runs_the_python_worker(tmp_path):
    # RP150 — 교체 도중에 죽었다 다시 뜬 워커: 줄이 있고 `/worker/binary/` 요청이 0건이다
    rec = Recorder()
    coord = Coordinator()
    try:
        serve(rec, coord)
        FakeA(rec, coord).armed = False
        cfg = worker_toml(tmp_path, rec.url, coord)
        (tmp_path / "wd" / RUN).write_text(
            json.dumps({"v": 1, "id": HID, "step": "check", "server_data_dir": str(tmp_path / "d")})
        )
        env = front_environment(tmp_path)
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")  # 이 체크아웃의 코드
        proc = subprocess.Popen(
            [
                sys.executable,
                "-c",
                "import sys; from remote_ci_monitor.cli import main; sys.exit(main(sys.argv[1:]))",
                "worker",
                "--config",
                str(cfg),
            ],
            env=env,
            cwd=tmp_path,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        try:
            wait_until(
                lambda: any(s.path.startswith("/worker/register") for s in rec.seen), "registration"
            )
        finally:
            out = stop(proc)
    finally:
        rec.close()
    assert "running the Python worker until it ends" in out, out
    assert not [s for s in rec.seen if s.path.startswith("/worker/binary")], rec.paths()


# ── 진짜 rcmw + 진짜 도우미 ─────────────────────────────────────────────────────────────────────


#: 시험용 도우미 — 진짜 도우미 앞에서 이 컴퓨터의 서비스 목록과 디스크를 시험의 것으로 바꾼다
WRAPPED = (
    "import sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "from remote_ci_monitor import become, worker_helper\n"
    "init = become.HandoverRunner.__init__\n"
    "def patched(self, *a, **k):\n"
    "    init(self, *a, **k)\n"
    "    self.deps.scan_services = lambda: []\n"
    "    self.deps.disk_free = lambda path: 10**13\n"
    "    self.deps.port_free = lambda port: True\n"
    "become.HandoverRunner.__init__ = patched\n"
    "raise SystemExit(worker_helper.main())\n"
)


def launch(
    binary: Path,
    tmp_path: Path,
    rec: Recorder,
    coord: Coordinator,
    *,
    helper_argv: list[str] | None = None,
    restart_argv: list[str] | None = None,
) -> subprocess.Popen:
    cfg = worker_toml(tmp_path, rec.url, coord)
    wc: WorkerConfig = make_config(tmp_path, coord, rec.url, rec.url, impl="rust")
    doc = worker_launch.handoff(
        wc,
        once=False,
        following=False,
        follow_tail=None,
        follow_argv=["worker", "--config", str(cfg)],
    )
    doc["helper"]["argv"] = [*doc["helper"]["argv"][:3], WRAPPED, doc["helper"]["argv"][4]]
    if helper_argv is not None:
        doc["helper"]["argv"] = helper_argv
    if restart_argv is not None:
        doc["restart"]["argv"] = restart_argv
    fd = worker_launch.handoff_fd(doc)
    env = isolated_home_env(tmp_path)
    env["PATH"] = os.environ.get("PATH", "")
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


@pytest.fixture
def binary(request):
    return rust_tool.release_binary(request)


@pytest.fixture
def bed(tmp_path):
    rec = Recorder()
    coord = Coordinator()
    fake = FakeA(rec, coord)
    yield rec, coord, fake
    rec.released.set()
    rec.close()


def long_job(rec: Recorder, coord: Coordinator, fake: FakeA, seconds: int = 4) -> None:
    from test_e2e_pair_move_rust_m13 import claim_doc

    serve(rec, coord, job=claim_doc({}), script=f"sleep {seconds}\n")
    FakeA.__init__(fake, rec, coord, files=fake.files)


def finished(rec: Recorder) -> str | None:
    got = seen(rec, "POST", "/worker/jobs/1/finish")
    return json.loads(got[-1].body).get("outcome") if got else None


def claims(rec: Recorder) -> int:
    return len(seen(rec, "POST", "/worker/claim"))


@needs_rust
@FIFTEEN
def test_rp143_rp145_a_running_job_finishes_unsignalled_and_then_no_job_is_claimed(
    binary, tmp_path, bed
):
    # RP143 — 점검 답이 ready 이고 그 잡이 신호를 받지 않는다. RP145 — 그 잡이 끝난 뒤 claim 0건
    rec, coord, fake = bed
    long_job(rec, coord, fake)
    proc = launch(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: seen(rec, "POST", "/worker/jobs/1/phase"), "the job to start")
        fake.armed = True
        try:
            wait_until(
                lambda: any(a.get("ready") is True for a in fake.answers), "the ready answer"
            )
        except AssertionError:
            raise AssertionError(
                f"answers={fake.answers} beats={fake.beats[-2:]} log={stop(proc)}"
            ) from None
        wait_until(lambda: finished(rec) is not None, "the job to end")
        assert finished(rec) == "succeeded"
        settled = claims(rec)
        time.sleep(3)  # 도우미가 finish_jobs 를 말한 뒤다 — 새 claim 이 없다
        assert claims(rec) == settled
    finally:
        out = stop(proc)
    assert "handover: no new jobs" in out, out


@needs_rust
@FIFTEEN
def test_rp144_a_refused_check_keeps_the_pid_and_the_next_job_is_taken(binary, tmp_path, bed):
    # RP144 — 점검이 target_disk_short 로 거절한다. 워커는 pid 를 바꾸지 않고 다음 잡을 집는다
    rec, coord, fake = bed
    serve(rec, coord)
    FakeA.__init__(fake, rec, coord)
    fake.files_bytes = 10**15
    fake.armed = True
    proc = launch(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: fake.answers, "the refusal")
        assert fake.answers[-1]["code"] == "target_disk_short"
        before = claims(rec)
        wait_until(lambda: claims(rec) > before, "another claim after the refusal")
        assert proc.poll() is None
    finally:
        out = stop(proc)
    assert "restarting" not in out, out
    assert not (tmp_path / "wd" / RUN).exists()


@needs_rust
@FIFTEEN
def test_rp146_the_heartbeat_carries_the_progress_and_it_never_shrinks(binary, tmp_path, bed):
    # RP146 — 복사 중인 대상 워커의 heartbeat 본문에 handover 의 phase · done_bytes · total_bytes
    rec, coord, fake = bed
    fake.files = {"a.bin": b"x" * 5000}
    serve(rec, coord)
    FakeA.__init__(fake, rec, coord, files=fake.files)
    fake.armed = True
    proc = launch(binary, tmp_path, rec, coord)
    try:
        wait_until(
            lambda: any((b.get("handover") or {}).get("phase") == "copied" for b in fake.beats),
            "the copy to end",
        )
    finally:
        stop(proc)
    carried = [b["handover"] for b in fake.beats if "handover" in b]
    assert all({"id", "phase", "done_bytes", "total_bytes"} <= set(c) for c in carried), carried
    done = [c["done_bytes"] for c in carried if c["phase"] in ("copying", "copied")]
    assert done == sorted(done) and done[-1] == 5000 and carried[-1]["total_bytes"] == 5000


@needs_rust
@FIFTEEN
def test_rp147_rp148_a_killed_helper_stops_the_key_and_a_new_one_resumes_the_run(
    binary, tmp_path, bed
):
    # RP147 — 도우미가 죽은 뒤 다시 뜨기 전의 heartbeat 에는 handover 키가 없다.
    # RP148 — 새 도우미가 `handover-run.json` 에서 이어 간다
    rec, coord, fake = bed
    serve(rec, coord)
    FakeA.__init__(fake, rec, coord)
    fake.armed = True
    proc = launch(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: any("handover" in b for b in fake.beats), "the first progress")
        helper = next(
            p for p in rust_tool._processes() if p[1] == proc.pid and "worker_helper" in p[4]
        )[0]
        os.kill(helper, signal.SIGKILL)
        mark = len(fake.beats)

        # 워커가 도우미의 죽음을 거두는 때는 부하에 달렸다 —
        # 「죽인 뒤 두 번째 박동」처럼 자리를 정하지 않고, 다시 띄우기(5초 뒤) 전에
        # 키 없는 박동이 오는지를 본다. 키가 남는 결함이면 오지 않는다
        def keyless() -> int | None:
            return next(
                (i for i, b in enumerate(fake.beats[mark:], mark) if "handover" not in b), None
            )

        try:
            wait_until(lambda: keyless() is not None, "a heartbeat without the key")
        except AssertionError:
            raise AssertionError(fake.beats[mark:]) from None
        gap = keyless()
        wait_until(
            lambda: any("handover" in b for b in fake.beats[gap + 1 :]),
            "the new helper's progress",
            timeout=40,
        )
        assert json.loads((tmp_path / "wd" / RUN).read_text())["id"] == HID
    finally:
        out = stop(proc)
    assert "starting it again" in out, out


@needs_rust
@FIFTEEN
def test_rp153_a_cancelled_handover_execs_the_restart_in_the_same_pid(binary, tmp_path, bed):
    # RP153 — 복사 중에 A 의 관리자가 교체를 취소한다. 대상 워커가 같은 pid 로 다시 실행한다
    rec, coord, fake = bed
    serve(rec, coord)
    FakeA.__init__(fake, rec, coord)
    fake.armed = True
    marker = tmp_path / "restarted"
    script = f"echo $$ > {marker}; exec sleep 30"
    proc = launch(
        binary, tmp_path, rec, coord, restart_argv=["/bin/sh", "-c", script, "restart-double"]
    )
    try:
        wait_until(lambda: fake.state == "copying", "the copy to begin")
        wait_until(
            lambda: any(b.get("handover", {}).get("phase") == "copied" for b in fake.beats),
            "copied",
        )
        fake.cancelled = True
        wait_until(marker.exists, "the restart")
        assert int(marker.read_text()) == proc.pid
    finally:
        out = stop(proc)
    assert "rolled back" in out, out


@needs_rust
@FIFTEEN
def test_rp152_a_placed_helper_keeps_the_worker_idle_until_it_is_stopped(binary, tmp_path, bed):
    # RP152 — `placed` 뒤 워커는 새 claim 없이 heartbeat 만 하고 SIGTERM 에 종료 0 한다
    rec, coord, fake = bed
    serve(rec, coord)
    FakeA.__init__(fake, rec, coord)
    fake.armed = True
    script = (
        'read first; echo \'{"v":1,"type":"finish_jobs"}\'; '
        'echo \'{"v":1,"type":"end","how":"placed"}\'; sleep 300'
    )
    proc = launch(
        binary, tmp_path, rec, coord, helper_argv=["/bin/sh", "-c", script, "placed-double"]
    )
    try:
        wait_until(lambda: "handover" in str(fake.beats) or fake.beats, "a heartbeat")
        # 박동이 보였다고 `placed` 를 이미 처리한 것은 아니다 — claim 이 2초 멎은 뒤에 센다
        settled = settle(lambda: claims(rec), "the claims", quiet=2.0)
        time.sleep(2)
        assert claims(rec) == settled and proc.poll() is None
    finally:
        proc.send_signal(signal.SIGTERM)
        out, _ = proc.communicate(timeout=30)
    assert proc.returncode == 0, out
    assert "waiting for this service to be stopped" in out, out


@needs_rust
@FIFTEEN
def test_rp154_b_the_running_processes_carry_no_private_exponent(binary, tmp_path, bed):
    # RP154 — rcmw 와 도우미의 인자 · 환경 · 로그에 dh_b_secret 과 pair.key 의 값이 없다
    rec, coord, fake = bed
    serve(rec, coord)
    FakeA.__init__(fake, rec, coord)
    fake.armed = True
    proc = launch(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: (tmp_path / "wd" / RUN).exists(), "the run file")
        wait_until(lambda: fake.answers, "the answer")
        secret = json.loads((tmp_path / "wd" / RUN).read_text())["dh_b_secret"]
        seen_text = " ".join(p[4] for p in rust_tool._processes() if proc.pid in (p[0], p[1]))
        assert secret not in seen_text
        assert all(secret not in s.body.decode("utf-8", "replace") for s in rec.seen)
    finally:
        out = stop(proc)
    assert secret not in out


def retire_files(tmp_path: Path, to_url: str) -> Path:
    old = tmp_path / "old-main"
    old.mkdir()
    (old / "pair.key").write_bytes(b"k" * 32)
    (old / MARKER_FILE).write_text(json.dumps({"id": HID, "became_sub_at": "2026-12-08T00:00:00Z"}))
    (tmp_path / "wd").mkdir(exist_ok=True)
    (tmp_path / "wd" / RETIRED_SERVER_FILE).write_text(
        json.dumps({"v": 1, "to_url": to_url, "server_data_dir": str(old)})
    )
    return old


@needs_rust
@FIFTEEN
def test_rp156_a_registered_old_main_worker_removes_the_old_servers_key(binary, tmp_path, bed):
    # RP156 — 옛 메인 컴퓨터의 워커가 새 메인에 짝지은 등록을 성공하면 옛 서버의 pair.key 가 없다
    rec, coord, fake = bed
    serve(rec, coord)
    FakeA.__init__(fake, rec, coord)
    old = retire_files(tmp_path, rec.url)
    proc = launch(binary, tmp_path, rec, coord)
    try:
        wait_until(lambda: not (old / "pair.key").exists(), "the old key to go", timeout=40)
    finally:
        stop(proc)
    assert seen(rec, "POST", "/worker/register")


@needs_rust
@FIFTEEN
def test_rp157_a_server_that_cannot_prove_its_identity_keeps_the_old_key(binary, tmp_path, bed):
    # RP157 — to_url 의 서버가 신원을 증명하지 못한다 → 등록이 없고 pair.key 의 바이트가 그대로다
    from test_pairing_client import impostor_hello

    rec, coord, fake = bed
    serve(rec, coord)
    FakeA.__init__(fake, rec, coord)
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    old = retire_files(tmp_path, rec.url)
    proc = launch(binary, tmp_path, rec, coord)
    try:
        time.sleep(6)
    finally:
        stop(proc)
    assert (old / "pair.key").read_bytes() == b"k" * 32
    assert not seen(rec, "POST", "/worker/register")


def test_rp156_b_the_retired_helper_cleans_only_for_the_coordinator_it_was_moved_to(tmp_path):
    # RP156 — 도우미 `retired` 는 옮긴 주소(`to_url`)가 지금 붙은 서버일 때만 지운다
    rec = Recorder()
    coord = Coordinator()
    try:
        cfg = worker_toml(tmp_path, rec.url, coord)
        old = retire_files(tmp_path, "http://192.0.2.77:8787")
        start = {
            "v": 1,
            "kind": "retired",
            "session_id": "0" * 32,
            "server": rec.url,
            "token_sha256": sha(coord.token),
        }
        out: list[dict] = []
        worker_helper.run_helper("retired", start, ["worker", "--config", str(cfg)], out.append)
        assert out[-1]["ok"] is True and (old / "pair.key").exists(), out
        (tmp_path / "wd" / RETIRED_SERVER_FILE).write_text(
            json.dumps({"v": 1, "to_url": rec.url, "server_data_dir": str(old)})
        )
        worker_helper.run_helper("retired", start, ["worker", "--config", str(cfg)], out.append)
        assert not (old / "pair.key").exists(), out
    finally:
        rec.close()


# ── 라운드 2: 리뷰 1 의 MED 1 · MED 2 · LOW 3 · LOW 7 · LOW 8 ───────────────────────────────────


def drive_helper(tmp_path, rec, coord, fake, feeder, *, limit=400):
    """진짜 러너를 도우미로 돈다. `feeder(n, put)` 이 기다림마다 stdin 줄을 넣는다."""
    import queue

    cfg = worker_toml(tmp_path, rec.url, coord)
    feed: queue.Queue = queue.Queue()
    sent: list[dict] = []

    def beats():
        while True:
            item = feed.get()
            if item is None:
                return
            yield item

    waits = [0]

    def wait(seconds: float) -> bool:
        waits[0] += 1
        assert waits[0] < limit, "the runner never ended"
        feeder(waits[0], feed.put)
        time.sleep(0.005)
        return False

    worker_helper.run_helper(
        "handover",
        {
            "v": 1,
            "kind": "handover",
            "session_id": "0" * 32,
            "server": rec.url,
            "token_sha256": sha(coord.token),
            "handover": fake.section(),
        },
        ["worker", "--config", str(cfg)],
        sent.append,
        beats=beats(),
        handover_deps=become.RunnerDeps(
            platform="linux",
            wait=wait,
            disk_free=lambda path: 10**13,
            scan_services=lambda: [],
            port_free=lambda port: True,
            manager=lambda: None,
        ),
        handover_config_dir=tmp_path / "cfg",
        handover_server_data=tmp_path / "data",
    )
    feed.put(None)
    return sent


def armed_copying(rec, coord):
    fake = FakeA(rec, coord)
    serve(rec, coord)
    FakeA.__init__(fake, rec, coord)
    fake.armed = True
    fake.state = "copying"
    return fake


def test_r2_med1_a_touch_line_calls_runner_touch_and_a_last_seen_moves(tmp_path, monkeypatch):
    # MED 1 — A 가 503 으로 답해도 `rcmw` 가 `touch` 줄을 넘기면 러너의 `a_last_seen` 이 움직인다
    moved: list[tuple[Any, Any]] = []
    orig = become.HandoverRunner.touch

    def touch(self):
        before = self.state.get("a_last_seen")
        orig(self)
        moved.append((before, self.state.get("a_last_seen")))

    monkeypatch.setattr(become.HandoverRunner, "touch", touch)
    rec = Recorder()
    coord = Coordinator()
    try:
        fake = armed_copying(rec, coord)

        def feeder(n, put):
            if n in (2, 3):
                put({"v": 1, "type": "touch"})
            if n == 6:
                put({"v": 1, "type": "heartbeat", "handover": None, "running": 0})

        sent = drive_helper(tmp_path, rec, coord, fake, feeder)
    finally:
        rec.close()
    assert len(moved) == 2, moved
    assert moved[1][1] != moved[1][0] and moved[1][1] is not None, moved
    assert {"v": 1, "type": "end", "how": "restart"} in sent, sent


def test_r2_low7_an_exception_in_the_reader_does_not_end_the_reader(tmp_path, monkeypatch, capsys):
    # LOW 7 — `heard` 가 한 번 터져도 다음 줄(`touch`)을 읽는다. 로그 한 줄이 남는다
    calls = {"heard": 0, "touch": 0}
    heard = become.HandoverRunner.heard
    touch = become.HandoverRunner.touch

    def boom(self, got):
        calls["heard"] += 1
        if calls["heard"] == 1:
            raise RuntimeError("bad beat")
        heard(self, got)

    def counted(self):
        calls["touch"] += 1
        touch(self)

    monkeypatch.setattr(become.HandoverRunner, "heard", boom)
    monkeypatch.setattr(become.HandoverRunner, "touch", counted)
    rec = Recorder()
    coord = Coordinator()
    try:
        fake = armed_copying(rec, coord)

        def feeder(n, put):
            if n == 2:
                put({"v": 1, "type": "heartbeat", "handover": fake.section(), "running": 0})
                put({"v": 1, "type": "touch"})
            if n == 6:
                put({"v": 1, "type": "heartbeat", "handover": None, "running": 0})

        drive_helper(tmp_path, rec, coord, fake, feeder)
    finally:
        rec.close()
    assert calls["touch"] >= 1, calls
    assert "bad beat" in capsys.readouterr().err


def test_r2_low8_a_failed_cleanup_answers_not_ok_so_the_worker_tries_again(tmp_path):
    # LOW 8 — 옛 서버의 `handed-over.json` 이 없어 아무것도 지우지 못하면 `ok: false` 다
    rec = Recorder()
    coord = Coordinator()
    try:
        cfg = worker_toml(tmp_path, rec.url, coord)
        old = tmp_path / "old-main"
        old.mkdir()
        (old / "pair.key").write_bytes(b"k" * 32)  # 표식(`handed-over.json`)이 없다
        (tmp_path / "wd" / RETIRED_SERVER_FILE).write_text(
            json.dumps({"v": 1, "to_url": rec.url, "server_data_dir": str(old)})
        )
        out: list[dict] = []
        start = {
            "v": 1,
            "kind": "retired",
            "session_id": "0" * 32,
            "server": rec.url,
            "token_sha256": sha(coord.token),
        }
        worker_helper.run_helper("retired", start, ["worker", "--config", str(cfg)], out.append)
    finally:
        rec.close()
    assert out[-1]["type"] == "done" and out[-1]["ok"] is False, out
    assert (old / "pair.key").exists()


FRONT_BOOT = (
    "import sys\n"
    "from remote_ci_monitor import become\n"
    "init = become.HandoverRunner.__init__\n"
    "def patched(self, *a, **k):\n"
    "    init(self, *a, **k)\n"
    "    self.deps.scan_services = lambda: []\n"
    "    self.deps.disk_free = lambda path: 10**13\n"
    "    self.deps.port_free = lambda port: True\n"
    "become.HandoverRunner.__init__ = patched\n"
    "from remote_ci_monitor.cli import main\n"
    "sys.exit(main(sys.argv[1:]))\n"
)


@needs_rust
@FIFTEEN
def test_rp149_a_killed_rcmw_leaves_the_handover_to_the_python_worker_that_finishes_it(
    binary, tmp_path, bed
):
    # RP149 — 복사 중에 rcmw 를 SIGKILL 하고 같은 설정으로 `rcm worker` 를 다시 띄운다. 새 것은
    # 같은 교체(id)를 `handover-run.json` 에서 이어 가 끝까지(여기서는 A 의 취소로 되돌림까지) 가고,
    # 러너는 하나뿐이다. `rcmw` 의 도우미는 부모를 잃고 사라진다
    rec, coord, fake = bed
    serve(rec, coord)
    FakeA.__init__(fake, rec, coord)
    fake.armed = True
    proc = launch(binary, tmp_path, rec, coord)
    front = None
    try:
        wait_until(
            lambda: any(b.get("handover", {}).get("phase") == "copied" for b in fake.beats),
            "copied",
        )
        helper = next(
            p for p in rust_tool._processes() if p[1] == proc.pid and "worker_helper" in p[4]
        )
        proc.kill()
        proc.communicate(timeout=15)
        wait_until(
            lambda: not any(p[0] == helper[0] for p in rust_tool._processes()),
            "the orphan helper to go",
            timeout=20,
        )
        run_before = json.loads((tmp_path / "wd" / RUN).read_text())
        assert run_before["id"] == HID
        cfg = worker_toml(tmp_path, rec.url, coord)
        env = front_environment(tmp_path)
        env["PYTHONPATH"] = str(Path(__file__).resolve().parents[1] / "src")
        mark = len(fake.beats)
        binaries = len([s for s in rec.seen if s.path.startswith("/worker/binary")])
        front = subprocess.Popen(
            [sys.executable, "-c", FRONT_BOOT, "worker", "--config", str(cfg)],
            env=env,
            cwd=tmp_path,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        wait_until(
            lambda: any(b.get("handover", {}).get("id") == HID for b in fake.beats[mark:]),
            "the Python worker's progress for the same id",
            timeout=40,
        )
        # 러너는 하나뿐이다 — 앞단의 러너가 잠금을 쥐고 있어 두 번째 러너는 기다리다 「locked」 다
        assert (tmp_path / "wd" / become.LOCK_FILE).exists()
        clock = [0.0]
        second = become.HandoverRunner(
            WorkerClient(rec.url, coord.token, pair_secret=coord.pair_secret),
            pair_secret=coord.pair_secret,
            worker_data=tmp_path / "wd",
            config_dir=tmp_path / "cfg2",
            server_data_dir=tmp_path / "data2",
            handover=None,
            deps=become.RunnerDeps(
                mono_fn=lambda: clock[0],
                wait=lambda sec: clock.__setitem__(0, clock[0] + sec) or False,
            ),
        )
        assert second.run() == "locked" and clock[0] >= 30.0
        assert json.loads((tmp_path / "wd" / RUN).read_text())["id"] == HID
        fake.cancelled = True
        try:
            wait_until(lambda: fake.aborts, "the runner to end the handover", timeout=40)
            wait_until(
                lambda: not (tmp_path / "wd" / RUN).exists(), "the run file to go", timeout=40
            )
        except AssertionError as e:
            raise AssertionError(
                f"{e}\nexit={front.poll()} paths={[x.path for x in rec.seen[-8:]]}\n{stop(front)}"
            ) from None
    finally:
        if proc.poll() is None:
            proc.kill()
        out = stop(front) if front is not None else ""
    assert "running the Python worker until it ends" in out, out
    assert len([s for s in rec.seen if s.path.startswith("/worker/binary")]) == binaries


# ── 라운드 3: 리뷰 2 의 MED 1 · MED 2 · LOW 3 · LOW 4 ────────────────────────────────────────────


def paired_worker(tmp_path):
    """가짜 서버 없이(요청을 보내지 않는다) 짝지은 `RemoteWorker` 하나."""
    from test_pairing_worker_e2e import Harness

    rec = Recorder()
    coord = Coordinator()
    h = Harness(tmp_path, rec, coord)
    h.w._registered = True
    return h.w, rec


def handover_finishing(w):
    runner = w._make_handover_runner(None)
    runner.deps.begin_finishing("handover")
    assert w.finishing == "handover" and w.pair.closed is None
    return runner


def test_r3_med1_a_verified_401_while_finishing_for_a_handover_closes_the_token(tmp_path):
    # MED 1 · J6 — 교체 중에 검증된 401 을 받으면 토큰을 닫고 `token_rejected` 를 적는다
    from remote_ci_monitor.client import ClientError

    w, rec = paired_worker(tmp_path)
    try:
        handover_finishing(w)
        e = ClientError(401, "unauthorized")
        e.reject_verified = True
        assert w._pair_refused_running(e, "heartbeat") is True
        assert w.pair.closed is not None
        assert w.terminal_reason == "token_rejected" and w.finishing == "token_rejected"
    finally:
        rec.close()


@pytest.mark.parametrize("reason", ["proof_bad_mac", "pool_mismatch"])
def test_r3_med1_a_terminal_verdict_while_finishing_for_a_handover_closes_the_token(
    tmp_path, reason
):
    # MED 1 · J7 · J9 — 교체 중에도 종료 증거는 토큰을 닫고 이유를 적는다
    from remote_ci_monitor.remote_worker import PairFinishing

    w, rec = paired_worker(tmp_path)
    try:
        handover_finishing(w)
        with pytest.raises(PairFinishing):
            w._pair_end(reason, "terminal")
        assert w.pair.closed is not None
        assert w.terminal_reason == reason and w.finishing == reason
    finally:
        rec.close()


def test_r3_med1_token_rejected_and_leaving_close_the_token_after_a_handover_began(tmp_path):
    w, rec = paired_worker(tmp_path)
    try:
        handover_finishing(w)
        w._begin_finishing("token_rejected")
        assert w.pair.closed is not None and w.finishing == "token_rejected"
    finally:
        rec.close()


def test_r3_the_handover_runner_does_not_close_the_pair_token_by_itself(tmp_path):
    # RP149 의 Python 쪽 — 러너의 「끝내는 중」은 새 claim 만 멈추고 토큰은 열어 둔다
    w, rec = paired_worker(tmp_path)
    try:
        handover_finishing(w)
    finally:
        rec.close()


def test_r3_the_worker_stays_up_while_the_runner_thread_lives(tmp_path):
    # RP149 의 Python 쪽 — 레인이 다 빠져도 러너가 돌면 워커의 바깥 고리는 끝나지 않는다
    w, rec = paired_worker(tmp_path)
    try:
        assert w._busy() is False
        gate = __import__("threading").Event()
        w._handover_thread = __import__("threading").Thread(target=gate.wait, daemon=True)
        w._handover_thread.start()
        assert w._busy() is True
        gate.set()
        w._handover_thread.join(timeout=5)
        assert w._busy() is False
    finally:
        rec.close()


class SlowFiles:
    """복사만 흉내 내는 A — 파일 하나를 조각조각 준다."""

    def __init__(self, names, chunks, on_chunk=None):
        self.names, self.chunks, self.on_chunk = names, chunks, on_chunk
        self.fetched: list[str] = []
        self.delivered = 0

    def handover_files(self, hid, phase):
        return [{"path": n, "size": self.chunks * 10, "mtime_ns": 1} for n in self.names]

    def handover_sum(self, hid, rel):
        return {"sha256": ""}

    def handover_fetch(self, what, hid, dest, *, path=None, on_bytes=None):
        self.fetched.append(path)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(b"x" * self.chunks * 10)
        if on_bytes is not None:
            for _ in range(self.chunks):
                self.delivered += 1
                on_bytes(10)
                if self.on_chunk is not None:
                    self.on_chunk(self.delivered)
        return self.chunks * 10, "", None


def copy_runner(tmp_path, client, stopped):
    deps = become.RunnerDeps(wait=lambda s: False)
    deps.stopped = stopped  # 멈춤을 묻는 이음매(아직 없으면 그냥 붙는다)
    return become.HandoverRunner(
        client,
        pair_secret="p:" + "00" * 32,
        worker_data=tmp_path / "wd",
        config_dir=tmp_path / "cfg",
        server_data_dir=tmp_path / "data",
        handover={"id": HID, "role": "target", "state": "copying"},
        deps=deps,
    )


def test_r3_med2_a_stop_during_a_file_ends_the_copy_within_a_chunk(tmp_path):
    # MED 2 — 조각 하나를 받을 때마다 멈춤을 본다. SIGTERM 은 파일 하나가 끝나기를 기다리지 않는다
    stop = [False]
    a = SlowFiles(["big"], chunks=50, on_chunk=lambda n: stop.__setitem__(0, n >= 3))
    runner = copy_runner(tmp_path, a, lambda: stop[0])
    with pytest.raises(become._Stopped):
        runner._sync_files("copy")
    assert a.delivered <= 4, a.delivered


def test_r3_med2_a_stop_between_files_ends_the_copy_before_the_next_file(tmp_path):
    # MED 2 — 조각 콜백이 없는 응답(받은 것을 건너뜀 · 한 번에 받음)에서도 파일마다 멈춤을 본다
    stop = [False]
    a = SlowFiles(["a", "b", "c"], chunks=0)
    orig = a.handover_fetch

    def fetch(*args, **kw):
        out = orig(*args, **kw)
        stop[0] = True  # 첫 파일이 끝난 순간 멈춤이 온다
        return out

    a.handover_fetch = fetch
    runner = copy_runner(tmp_path, a, lambda: stop[0])
    with pytest.raises(become._Stopped):
        runner._sync_files("copy")
    assert a.fetched == ["a"], a.fetched


def test_r3_med2_a_sigterm_in_the_middle_of_a_real_copy_leaves_a_resumable_run_file(srv, tmp_path):
    # MED 2 — 진짜 A 에서 복사 중에 멈추면 `stopped` 로 끝나고 `handover-run.json` 이 남는다
    from test_e2e_handover import Bed, seed_files

    seed_files(srv, {"jobs/1/log.txt": b"y" * (64 * 1024 * 8)})
    bed = Bed(tmp_path, srv)
    stop = [False]
    bed.deps.stopped = lambda: stop[0]
    bed.make_runner()
    inner = bed.client.inner
    orig = inner.handover_fetch
    seen = [0]

    def fetch(what, hid, dest, *, path=None, on_bytes=None):
        def count(n):
            seen[0] += 1
            if seen[0] == 2:
                stop[0] = True
            if on_bytes is not None:
                on_bytes(n)

        return orig(what, hid, dest, path=path, on_bytes=count)

    inner.handover_fetch = fetch
    assert bed.runner.run() == "stopped"
    assert seen[0] <= 3, seen[0]
    doc = bed.run_file()
    assert doc is not None and doc["step"] in ("copy", "wait_copy", "check"), doc
