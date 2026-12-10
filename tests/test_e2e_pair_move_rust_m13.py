"""M13 PR3: 짝지은 워커(진짜 `rcmw` · 진짜 Python 워커)가 메인이 옮겨 간 뒤에도 제 잡을 닫는다.

서버는 같은 신원(`Coordinator`)으로 hello 에 답하는 루프백 서버 둘(A · B)이다. 잡은 `tree` 잡이고
스크립트는 시험이 정한다. 결과를 보내지 못하는 상황은 A 가 finish 에 연결을 끊어(`"drop"`) 만든다.
SIGKILL 은 프로세스 하나에만 보낸다. 세션 폴더의 주인이 지금 붙은 주소가 아니라 설정의 글이어야
다시 뜬 워커가 앞 프로세스가 남긴 결과를 찾는다(RP192 ~ RP195).
"""

from __future__ import annotations

import io
import json
import os
import signal
import subprocess
import sys
import tarfile
from pathlib import Path

import pytest

import rust_tool
from remote_ci_monitor import cli, worker_launch
from remote_ci_monitor.config import WorkerConfig
from test_e2e_pair_rust_m13 import stop, wait_until
from test_pairing_client import Coordinator, Recorder, Seen, jbody

pytestmark = [
    pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON),
    pytest.mark.slow,
]

ROOT = Path(__file__).resolve().parents[1]
REGISTERED = {
    "name": "w1",
    "pool": "default",
    "lanes": 1,
    "heartbeat_seconds": 1,
    "claim_wait_seconds": 0,
    "worker_timeout_seconds": 60,
}
FINISH = ("POST", "/worker/jobs/1/finish")


@pytest.fixture
def binary(request):
    return rust_tool.release_binary(request)


# ── 대역 서버 둘 ────────────────────────────────────────────────────────────────────────────────


def tarball(script: str) -> bytes:
    raw = io.BytesIO()
    with tarfile.open(fileobj=raw, mode="w:gz") as tar:
        data = script.encode()
        info = tarfile.TarInfo("run.sh")
        info.size = len(data)
        info.mode = 0o755
        tar.addfile(info, io.BytesIO(data))
    return raw.getvalue()


def claim_doc(env: dict[str, str]) -> dict:
    return {
        "job": {
            "id": 1,
            "preset": "lin",
            "state": "running",
            "source": {"mode": "tree"},
            "requester": {"name": "ci", "label": "ci"},
            "inputs": {},
        },
        "preset": {
            "name": "lin",
            "argv": ["/bin/sh", "run.sh"],
            "env": env,
            "env_passthrough": ["PATH"],
        },
    }


def serve(rec: Recorder, coord: Coordinator, *, job: dict | None = None, script: str = "") -> None:
    """등록 · heartbeat · claim · 잡 보고를 받는 코디네이터. `job` 이 있으면 첫 claim 이 준다."""
    given: list[int] = []

    def claim(r, s):
        if job is not None and not given:
            given.append(1)
            return jbody(200, job)
        return 204, {}, b""

    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    rec.routes[("GET", "/worker/spec")] = lambda r, s: jbody(
        200, {"worker_protocol": 2, "presets": [], "probes": [], "generation": "g1"}
    )
    rec.routes[("GET", "/api/whoami")] = lambda r, s: jbody(200, {"name": "w1", "kind": "worker"})
    rec.routes[("POST", "/worker/register")] = lambda r, s: jbody(200, REGISTERED)
    rec.routes[("POST", "/worker/heartbeat")] = lambda r, s: jbody(200, {"timeout_seconds": 60})
    rec.routes[("POST", "/worker/claim")] = claim
    rec.routes[("GET", "/worker/jobs/1/tree")] = lambda r, s: (
        200,
        {"Content-Type": "application/gzip"},
        tarball(script),
    )
    for tail in ("phase", "log"):
        rec.routes[("POST", f"/worker/jobs/1/{tail}")] = lambda r, s: jbody(200, {})
    rec.routes[FINISH] = lambda r, s: jbody(200, {})


def seen(rec: Recorder, method: str, path: str) -> list[Seen]:
    return [s for s in rec.seen if s.method == method and s.path.split("?")[0] == path]


def finish_outcome(rec: Recorder) -> str | None:
    got = seen(rec, *FINISH)
    return json.loads(got[-1].body).get("outcome") if got else None


def authorized(rec: Recorder) -> int:
    return sum(1 for s in rec.seen if any(k.lower() == "authorization" for k in s.headers))


@pytest.fixture
def duo():
    coord = Coordinator()
    a, b = Recorder(), Recorder()
    yield coord, a, b
    a.released.set()
    b.released.set()
    a.close()
    b.close()


# ── 워커를 띄우는 두 길 ─────────────────────────────────────────────────────────────────────────


def make_config(
    tmp_path: Path, coord: Coordinator, url: str, configured: str, *, impl: str
) -> WorkerConfig:
    """앞단이 `cmd_worker` 뒤의 설정. `configured` 가 `auto` 면 찾은 서버, 아니면 고정 주소로
    시작하고 `server-moved.json` 을 앞단처럼 한 번 적용한다."""
    cfg = WorkerConfig(
        server=url if configured == "auto" else configured,
        token=coord.token,
        pair_secret=coord.pair_secret,
        data_dir=str(tmp_path / "wd"),
        name="w1",
        implementation=impl,
    )
    if configured == "auto":
        cfg.configured_server = "auto"  # type: ignore[attr-defined]
        cfg.discovered_server = True  # type: ignore[attr-defined]
        cfg.moved_applied = True  # type: ignore[attr-defined]
        cfg.moved_skipped = False  # type: ignore[attr-defined]
    else:
        cli.apply_moved_to_config(
            cfg, cfg.data_path / "server-moved.json", prove=cli._prover(cfg.pair_secret)
        )
    return cfg


def start_rust(
    binary: Path,
    tmp_path: Path,
    coord: Coordinator,
    url: str,
    configured: str,
    *,
    helper_argv: list[str] | None = None,
    helper_tail: list[str] | None = None,
    env_extra: dict[str, str] | None = None,
) -> subprocess.Popen:
    cfg = make_config(tmp_path, coord, url, configured, impl="rust")
    doc = worker_launch.handoff(
        cfg, once=False, following=False, follow_tail=None, follow_argv=["worker"]
    )
    if helper_argv is not None:
        doc["helper"]["argv"] = helper_argv
    if helper_tail is not None:
        doc["helper"]["tail"] = helper_tail
    fd = worker_launch.handoff_fd(doc)
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path), **(env_extra or {})}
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


PY_DRIVER = """
import json, sys
from remote_ci_monitor import cli, remote_worker as rw
from remote_ci_monitor.client import WorkerClient
from remote_ci_monitor.config import WorkerConfig
spec = json.loads(sys.argv[1])
cfg = WorkerConfig(server=spec["server"], token=spec["token"], pair_secret=spec["pair_secret"],
                   data_dir=spec["data"], name="w1")
if spec["configured"] == "auto":
    cfg.configured_server = "auto"
    cfg.discovered_server = True
else:
    cfg.server = spec["configured"]
    cli.apply_moved_to_config(cfg, cfg.data_path / "server-moved.json",
                              prove=cli._prover(cfg.pair_secret))
client = WorkerClient(cfg.server, cfg.token, pair_secret=cfg.pair_secret, pool=cfg.pool)
w = rw.RemoteWorker(cfg, client=client, log=lambda m: print(m, flush=True))
sys.exit(w.run())
"""


def start_python(tmp_path: Path, coord: Coordinator, url: str, configured: str) -> subprocess.Popen:
    driver = tmp_path / "py_driver.py"
    driver.write_text(PY_DRIVER)
    spec = {
        "server": url,
        "configured": configured,
        "token": coord.token,
        "pair_secret": coord.pair_secret,
        "data": str(tmp_path / "wd"),
    }
    env = {
        "PATH": os.environ.get("PATH", ""),
        "HOME": str(tmp_path),
        "PYTHONPATH": str(ROOT / "src"),
    }
    return subprocess.Popen(
        [sys.executable, str(driver), json.dumps(spec)],
        env=env,
        cwd=tmp_path,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )


def start_any(kind: str, binary, tmp_path, coord, url, configured) -> subprocess.Popen:
    if kind == "rust":
        return start_rust(binary, tmp_path, coord, url, configured)
    return start_python(tmp_path, coord, url, configured)


def hard_kill(proc: subprocess.Popen) -> None:
    proc.send_signal(signal.SIGKILL)
    proc.communicate(timeout=15)


QUICK = "echo ok\n"


def leave_unsent_result(kind: str, binary, tmp_path, coord, a: Recorder, configured: str) -> None:
    """A 에서 잡을 끝내고 finish 를 보내지 못한 채 SIGKILL 당하게 한다."""
    a.routes[FINISH] = lambda r, s: "drop"
    proc = start_any(kind, binary, tmp_path, coord, a.url, configured)
    wait_until(lambda: seen(a, *FINISH), "the first finish attempt", timeout=60)
    hard_kill(proc)


# ── RP103 ───────────────────────────────────────────────────────────────────────────────────────


def test_rp103_a_running_jobs_finish_goes_to_the_new_coordinator_after_the_move(
    binary, tmp_path, duo
):
    """RP103 — 잡이 돌 때 A 가 503 `handed_over`(`to_url` B)를 보낸다. B 도 같은 신원이다. 워커는
    프로세스 안에서 B 로 옮기고, 그 잡의 finish 는 B 로 간다(A 로는 가지 않는다)."""
    coord, a, b = duo
    mark = tmp_path / "go"
    script = f'while [ ! -f "{mark}" ]; do sleep 0.1; done\n'
    serve(a, coord, job=claim_doc({}), script=script)
    serve(b, coord, script=script)
    handing = {"over": False}

    def heartbeat(r, s):
        if handing["over"]:
            return jbody(503, {"error": "handed over", "code": "handed_over", "to_url": b.url})
        return jbody(200, {"timeout_seconds": 60})

    a.routes[("POST", "/worker/heartbeat")] = heartbeat
    proc = start_rust(binary, tmp_path, coord, a.url, a.url)
    try:
        wait_until(lambda: seen(a, "POST", "/worker/jobs/1/phase"), "the job running", timeout=60)
        handing["over"] = True
        wait_until(lambda: seen(b, "POST", "/worker/heartbeat"), "the move to B", timeout=60)
        mark.write_text("go")
        wait_until(lambda: seen(b, *FINISH), "finish at B", timeout=60)
    finally:
        out = stop(proc)
    assert not seen(a, *FINISH), "the finish went to the old coordinator"
    assert finish_outcome(b) == "succeeded", out
    first = b.seen[0]
    assert first.method == "POST" and first.path == "/pair/hello", [s.path for s in b.seen]
    assert authorized(b) >= 1


# ── RP192 · RP193 ───────────────────────────────────────────────────────────────────────────────


def test_rp192_an_auto_rust_worker_closes_its_own_unsent_result_at_the_new_address(
    binary, tmp_path, duo
):
    """RP192 — `auto` 인 Rust 워커가 결과를 보내지 못한 채 SIGKILL 당하고 메인의 주소가 바뀐 뒤 같은
    설정으로 다시 뜬다. 그 잡은 앞 워커가 남긴 제 결과로 닫힌다(`lost` 가 아니다)."""
    coord, a, b = duo
    serve(a, coord, job=claim_doc({}), script=QUICK)
    serve(b, coord, script=QUICK)
    leave_unsent_result("rust", binary, tmp_path, coord, a, "auto")
    proc = start_rust(binary, tmp_path, coord, b.url, "auto")
    try:
        wait_until(lambda: seen(b, *FINISH), "the left result at B", timeout=60)
    finally:
        stop(proc)
    assert finish_outcome(b) == "succeeded"


def test_rp193_a_restart_names_the_old_session_and_leaves_no_job_group_behind(
    binary, tmp_path, duo
):
    """RP193 — 같은데 잡이 아직 돈다. 다시 뜬 워커의 등록 본문 `previous_sessions` 에
    앞 세션이 있고, 남은 잡의 프로세스 그룹은 없다."""
    coord, a, b = duo
    pidfile = tmp_path / "job.pid"
    script = f'echo $$ > "{pidfile}"\nwhile :; do sleep 1; done\n'
    serve(a, coord, job=claim_doc({}), script=script)
    serve(b, coord, script=script)
    proc = start_rust(binary, tmp_path, coord, a.url, "auto")
    wait_until(lambda: pidfile.exists() and pidfile.read_text().strip(), "the job pid", timeout=60)
    # 잡 스크립트가 pid 파일을 쓰는 순간은 워커가 `proc.json` 에 그룹을 적기 전일 수 있다.
    # 그때 죽이면 앞 세션은 「띄우는 순간 죽음」(pgid null, 결정 333)이라 확인되지 않아
    # unverified_sessions 로 간다 —
    # 제품의 안전한 판정이다. 이 시험은 그룹이 적힌 뒤의 죽음을 본다
    wait_until(lambda: _recorded_group(tmp_path), "the job's group in proc.json", timeout=60)
    old_session = json.loads(seen(a, "POST", "/worker/register")[0].body)["worker_session_id"]
    hard_kill(proc)
    pid = int(pidfile.read_text())
    assert _alive(pid), "the job should outlive its worker for this case"
    proc = start_rust(binary, tmp_path, coord, b.url, "auto")
    try:
        wait_until(lambda: seen(b, "POST", "/worker/register"), "the second registration")
        body = json.loads(seen(b, "POST", "/worker/register")[0].body)
        assert old_session in body.get("previous_sessions", []), body
        wait_until(lambda: not _alive(pid), "the old job's group to be gone", timeout=60)
    finally:
        stop(proc)
        _reap(pid)


def _recorded_group(root: Path) -> bool:
    """어느 세션 폴더든 `proc.json` 에 pgid 가 적혔으면 참."""
    for f in root.rglob("proc.json"):
        try:
            if json.loads(f.read_text()).get("pgid"):
                return True
        except (OSError, ValueError):
            pass
    return False


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    return True


def _reap(pid: int) -> None:
    try:
        os.killpg(pid, signal.SIGKILL)
    except (ProcessLookupError, PermissionError):
        pass


# ── RP194 ───────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("first,second", [("python", "rust"), ("rust", "python")])
def test_rp194_the_other_implementation_closes_the_result_the_first_one_left(
    binary, tmp_path, duo, first, second
):
    """RP194 — `auto` 인 짝지은 워커 하나가 보내지 못한 결과를 남기고 SIGKILL 당한 뒤 메인의 주소가
    바뀐다. 같은 `data_dir` 로 다른 구현이 뜨면 두 방향 모두 그 잡이 제 결과로 닫힌다."""
    coord, a, b = duo
    serve(a, coord, job=claim_doc({}), script=QUICK)
    serve(b, coord, script=QUICK)
    leave_unsent_result(first, binary, tmp_path, coord, a, "auto")
    proc = start_any(second, binary, tmp_path, coord, b.url, "auto")
    try:
        wait_until(lambda: seen(b, *FINISH), "the left result at B", timeout=60)
    finally:
        stop(proc)
    assert finish_outcome(b) == "succeeded"


# ── RP195 ───────────────────────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize("kind", ["python", "rust"])
def test_rp195_a_fixed_address_worker_that_restarts_on_the_moved_file_still_finds_its_result(
    binary, tmp_path, duo, kind
):
    """RP195 — 고정 주소 A 로 짝지은 워커가 결과를 못 보내고 SIGKILL 당해 `server-moved.json` 이
    B 를 가리키는 채로 다시 뜬다. 그 잡의 finish 가 B 로 간다."""
    coord, a, b = duo
    serve(a, coord, job=claim_doc({}), script=QUICK)
    serve(b, coord, script=QUICK)
    leave_unsent_result(kind, binary, tmp_path, coord, a, a.url)
    from remote_ci_monitor.client import write_server_moved

    write_server_moved(
        tmp_path / "wd" / "server-moved.json",
        frm=a.url,
        to=b.url,
        pair_id=coord.pair_id,
        at=_now_text(),
    )
    proc = start_any(kind, binary, tmp_path, coord, a.url, a.url)
    try:
        wait_until(lambda: seen(b, *FINISH), "the left result at B", timeout=60)
    finally:
        stop(proc)
    assert finish_outcome(b) == "succeeded"
    assert len(seen(a, *FINISH)) >= 1 and authorized(b) >= 1


def _now_text() -> str:
    import time

    return time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())


# ── RP101 · RP107 · RP111 ───────────────────────────────────────────────────────────────────────


def test_rp101_the_process_and_the_session_header_are_the_same_before_and_after_a_move(
    binary, tmp_path, duo
):
    """RP101 — 옮기기 앞뒤에 `rcmw` 의 pid 가 그대로이고(다시 뜨지 않았다) 요청의
    `X-RCM-Worker-Session` 머리 값이 A 에서 B 까지 하나다."""
    coord, a, b = duo
    mark = tmp_path / "go"
    script = f'while [ ! -f "{mark}" ]; do sleep 0.1; done\necho after-the-move\n'
    serve(a, coord, job=claim_doc({}), script=script)
    serve(b, coord, script=script)
    handing = {"over": False}

    def heartbeat(r, s):
        if handing["over"]:
            return jbody(503, {"error": "handed over", "code": "handed_over", "to_url": b.url})
        return jbody(200, {"timeout_seconds": 60})

    a.routes[("POST", "/worker/heartbeat")] = heartbeat
    proc = start_rust(binary, tmp_path, coord, a.url, a.url)
    pid = proc.pid
    try:
        wait_until(lambda: seen(a, "POST", "/worker/jobs/1/phase"), "the job running", timeout=60)
        handing["over"] = True
        wait_until(lambda: seen(b, "POST", "/worker/heartbeat"), "the move to B", timeout=40)
        assert proc.poll() is None and proc.pid == pid
        mark.write_text("go")
        wait_until(lambda: seen(b, *FINISH), "finish at B", timeout=60)
    finally:
        stop(proc)

    def sessions(rec: Recorder) -> set[str]:
        return {
            s.headers.get("X-RCM-Worker-Session", "")
            for s in rec.seen
            if any(k.lower() == "authorization" for k in s.headers)
        }

    # 세션 머리는 잡 로그 · 트리 같은 잡 길에 실린다 — 옮기기 앞(A)과 뒤(B)에 모두 있고 값은 하나다
    assert sessions(a) - {""} and sessions(b) - {""}, (sessions(a), sessions(b))
    assert len((sessions(a) | sessions(b)) - {""}) == 1, (sessions(a), sessions(b))


def alive(pid: int) -> bool:
    return _alive(pid)


def test_rp111_a_killed_rcmw_leaves_no_helper_behind_and_the_helper_carries_no_secret(
    binary, tmp_path, duo
):
    """RP111 · RP107 — 진짜 `rcmw` 가 도우미를 띄운 채 SIGKILL 을 맞는다. 도우미의 부모 지킴이가
    10초 안에 도우미를 끝내고, 도는 도우미의 명령줄에는 토큰도 비밀도 없다."""
    coord, a, b = duo
    pidfile = tmp_path / "helper.pid"
    code = (
        "import os, sys, time\n"
        "sys.path.insert(0, sys.argv[1])\n"
        f"open({str(pidfile)!r}, 'w').write(str(os.getpid()))\n"
        "from remote_ci_monitor import worker_helper\n"
        "worker_helper.run_helper = lambda *a, **k: time.sleep(600) or 0\n"
        "raise SystemExit(worker_helper.main())\n"
    )
    argv = [sys.executable, "-P", "-c", code, str(ROOT / "src")]
    serve(a, coord)
    proc = start_rust(binary, tmp_path, coord, a.url, "auto", helper_argv=argv)
    helper_pid = 0
    try:
        wait_until(lambda: seen(a, "POST", "/worker/register"), "the registration", timeout=60)
        for tail in ("heartbeat", "claim"):
            a.routes[("POST", f"/worker/{tail}")] = lambda r, s: "drop"
        wait_until(
            lambda: pidfile.exists() and pidfile.read_text().strip(), "the helper", timeout=60
        )
        helper_pid = int(pidfile.read_text())
        assert alive(helper_pid)
        listing = subprocess.run(
            ["/bin/ps", "-o", "command=", "-p", str(helper_pid)],
            capture_output=True,
            text=True,
            check=False,
        ).stdout
        assert coord.token not in listing and coord.pair_secret not in listing, listing
        hard_kill(proc)
        wait_until(
            lambda: not alive(helper_pid),
            "the helper to end after its parent was killed",
            timeout=15,
        )
    finally:
        if proc.poll() is None:
            hard_kill(proc)
        if helper_pid:
            _reap(helper_pid)


SLOW_DISCOVERY = (
    "import time\n"
    "from remote_ci_monitor import cli\n"
    "cli._paired_candidates = lambda timeout=1.5: time.sleep(60) or []\n"
)


def test_rp107_the_real_helper_command_line_holds_no_token_and_no_secret(binary, tmp_path, duo):
    """RP107 — 명령을 바꾸지 않은 진짜 `helper_argv()` 도우미의 `ps` 줄에 토큰도 비밀도 없다.
    도우미가 오래 살도록 후보 찾기만 `sitecustomize` 로 느리게 한다(망에 묻지 않는다)."""
    coord, a, b = duo
    site = tmp_path / "site"
    site.mkdir()
    (site / "sitecustomize.py").write_text(SLOW_DISCOVERY)
    worker_toml = tmp_path / "worker.toml"
    worker_toml.write_text(
        f'server = "{a.url}"\ntoken = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n'
        f'implementation = "rust"\ndata_dir = "{tmp_path / "wd"}"\n'
    )
    worker_toml.chmod(0o600)
    serve(a, coord)
    proc = start_rust(
        binary,
        tmp_path,
        coord,
        a.url,
        "auto",
        helper_tail=["worker", "--config", str(worker_toml)],
        env_extra={"PYTHONPATH": f"{site}:{ROOT / 'src'}"},
    )
    helper_pid = 0
    try:
        wait_until(lambda: seen(a, "POST", "/worker/register"), "the registration", timeout=60)
        for tail in ("heartbeat", "claim"):
            a.routes[("POST", f"/worker/{tail}")] = lambda r, s: "drop"

        def child_line() -> str:
            out = subprocess.run(
                ["/bin/ps", "-axo", "pid=,ppid=,command="], capture_output=True, text=True
            ).stdout
            for row in out.splitlines():
                parts = row.split(None, 2)
                # 다른 자식(이미 끝나 거둬지기 전의 <defunct>)이 먼저 나올 수 있다(rcm-ci 4952)
                if len(parts) == 3 and parts[1] == str(proc.pid) and "worker_helper" in row:
                    return row
            return ""

        found: list[str] = []
        wait_until(
            lambda: bool(found.append(child_line()) or found[-1]), "the real helper", timeout=60
        )
        row = found[-1]
        helper_pid = int(row.split()[0])
        assert str(ROOT / "src") in row, row  # 진짜 helper_argv 의 폴더
        assert coord.token not in row and coord.pair_secret not in row, row
        assert coord.pair_secret.split(":")[-1] not in row
    finally:
        if proc.poll() is None:
            hard_kill(proc)
        if helper_pid:
            _reap(helper_pid)
