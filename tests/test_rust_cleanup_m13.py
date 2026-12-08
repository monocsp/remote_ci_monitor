# ruff: noqa: F811
"""M13 PR4 — 검증된 401(J6) 뒤의 치우기와 남은 조각의 쓸기(§4.8).

e2e 는 진짜 `rcmw` 와 진짜 도우미 `cleanup` 을 격리한 홈에서 돌리고, 코디네이터는 대역이다.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
from pathlib import Path

import pytest

import rust_tool
from home_isolation import isolated_home_env
from m10_system_guard import refuse_real_system  # noqa: F401  (픽스처)
from remote_ci_monitor import worker_helper
from test_e2e_pair_move_rust_m13 import claim_doc, seen, serve
from test_e2e_pair_rust_m13 import stop, wait_until
from test_launch_paired_m13 import front  # noqa: F401
from test_rust_leave_m13 import (  # noqa: F401
    _authorized,
    _config,
    _launch,
    _mark,
    binary,
    box,
)
from test_worker_launch_m5u import flow, version_ok  # noqa: F401


def _reject_after_start(rec, coord, started) -> None:
    """잡이 돈 뒤의 heartbeat 부터 검증된 401 — 메인이 이 토큰을 폐기했다."""
    ok = rec.routes[("POST", "/worker/heartbeat")]

    def heartbeat(r, s):
        if started():
            return coord.reject(s, 401, {"error": "a valid worker token is required"})
        return ok(r, s)

    rec.routes[("POST", "/worker/heartbeat")] = heartbeat


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp122_rp123_rp206_a_verified_401_waits_for_the_job_then_cleans_everything(
    binary,
    tmp_path,
    box,  # noqa: F811
):
    # RP122 — 도는 잡이 사는 동안 workspaces/N 과 worker.toml 이 그대로다
    # RP123 · RP206 — 잡이 끝나면 종료 0, worker.toml · workspaces/ · pair-state/ 가 없고 data_dir 이 비었다  # noqa: E501
    coord, rec = box
    go = tmp_path / "go"
    config = _config(tmp_path, coord, rec.url)
    script = f'while [ ! -f "{go}" ]; do sleep 0.1; done\n'
    serve(rec, coord, job=claim_doc({}), script=script)
    _reject_after_start(rec, coord, lambda: bool(seen(rec, "POST", "/worker/jobs/1/phase")))
    proc = _launch(binary, tmp_path, coord, rec.url, config=config)
    data = tmp_path / "wd"
    try:
        wait_until(lambda: seen(rec, "POST", "/worker/jobs/1/phase"), "the job", timeout=60)
        time.sleep(8)  # 검증된 401 이 와도 잡은 끝나기를 기다린다
        assert proc.poll() is None and config.exists(), "cleaned up under a running job"
        assert (data / "workspaces").exists()
        go.write_text("go")
        try:
            code = proc.wait(timeout=60)
        except subprocess.TimeoutExpired:
            code = None
    finally:
        out = stop(proc)
    assert code == 0, out
    assert not config.exists(), out
    assert not (data / "workspaces").exists() and not (data / "pair-state").exists(), out
    assert not list(data.iterdir()), [p.name for p in data.iterdir()]
    assert _authorized(rec) >= 1


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp227_rp228_rp229_the_leftover_sweep_units(request):
    # RP227 · RP228 · RP229 — leftovers.rs 의 시험을 감싼다
    passed, output = rust_tool.cargo_test("leftovers::tests::", request)
    assert passed >= 3, output[-3000:]


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp227_a_started_worker_sweeps_the_moved_folder_and_nothing_else(
    binary,
    tmp_path,
    box,  # noqa: F811
):
    # RP227 (e2e) — 시작한 진짜 `rcmw` 가 옮겨진 폴더만 지우고 사용자 폴더와 링크 바깥은 건드리지 않는다  # noqa: E501
    coord, rec = box
    data = tmp_path / "wd"
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_bytes(b"mine\n")
    moved = data / (".rcm-left-" + "ab" * 16)
    (moved / "inner").mkdir(parents=True)
    (moved / "inner" / "out").symlink_to(outside)
    notes = data / ".rcm-left-notes"
    notes.mkdir()
    serve(rec, coord)
    proc = _launch(binary, tmp_path, coord, rec.url)
    try:
        wait_until(lambda: seen(rec, "POST", "/worker/register"), "the registration", timeout=60)
        wait_until(lambda: not moved.exists(), "the sweep", timeout=30)
    finally:
        stop(proc)
    assert notes.exists()
    assert (outside / "keep.txt").read_bytes() == b"mine\n"


STUB = """kind="$1"
read start
echo "$kind" >> "{log}"
case "$kind" in
  ssh)
    {trap}
    echo $$ > "{sshpid}"
    sleep 60
    ;;
  cleanup)
    if [ -f "{sshpid}" ] && kill -0 "$(cat "{sshpid}")" 2>/dev/null; then
      echo alive > "{sshstate}"
    else
      echo gone > "{sshstate}"
    fi
    printf '{{"v":1,"type":"done","ok":false,"line":"stub: nothing removed"}}\\n'
    exit 1
    ;;
  *)
    printf '{{"v":1,"type":"done","ok":true,"line":"stub"}}\\n'
    ;;
esac
"""


def _stub(tmp_path, *, deaf=False):
    """도우미 대역 — 부른 종류를 적고, `cleanup` 이 뜬 때에 `ssh` 가 살아 있었는지 적고,
    아무것도 지우지 않은 채 종료 1 로 끝난다."""
    script = tmp_path / "stub.sh"
    log, sshpid, sshstate = tmp_path / "stub.log", tmp_path / "ssh.pid", tmp_path / "ssh.state"
    trap = "trap '' TERM" if deaf else ":"
    script.write_text(STUB.format(log=log, sshpid=sshpid, sshstate=sshstate, trap=trap))
    return ["/bin/sh", str(script)], log, sshstate


def _kinds(log) -> list[str]:
    return log.read_text().split() if log.exists() else []


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp202_rp230_a_helper_that_removes_nothing_leaves_the_left_marker_and_ssh_is_gone_first(
    binary,
    tmp_path,
    box,  # noqa: F811
):
    # RP202 — 도우미 cleanup 이 아무것도 지우지 않고 종료 1: rcmw 는 종료 0, left.json 이 `left` 로 남는다  # noqa: E501
    # RP230 — 도우미 ssh 가 60초 멈춰 있는 동안 검증된 401: cleanup 이 뜬 때에 ssh 프로세스가 없다
    coord, rec = box
    helper, log, sshstate = _stub(tmp_path)
    config = _config(tmp_path, coord, rec.url)
    serve(rec, coord)
    _reject_after_start(rec, coord, lambda: "ssh" in _kinds(log))
    proc = _launch(binary, tmp_path, coord, rec.url, config=config, helper=helper)
    try:
        code = _ended(proc, 90)
    finally:
        out = stop(proc)
    assert code == 0, out
    assert _kinds(log) == ["ssh", "cleanup"], _kinds(log)
    assert sshstate.read_text().strip() == "gone", "the ssh helper was still running"
    marker = json.loads((tmp_path / "wd" / "left.json").read_text())
    assert marker["state"] == "left" and marker["proven"] is True
    assert config.exists(), "the stub removed nothing, so the configuration stays"


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp230_b_a_left_marker_stops_the_running_ssh_helper_before_the_cleanup_helper(
    binary,
    tmp_path,
    box,  # noqa: F811
):
    # RP230 — 신호를 무시하는 ssh 도우미가 도는 채 `left` 표식을 본다: 치우기 도우미가 뜰 때
    # ssh 가 없으려면 거두고 기다려야 한다(스스로 멈추는 도우미는 이 순서를 가리지 못한다)
    coord, rec = box
    helper, log, sshstate = _stub(tmp_path, deaf=True)
    config = _config(tmp_path, coord, rec.url)
    serve(rec, coord)
    proc = _launch(binary, tmp_path, coord, rec.url, config=config, helper=helper)
    try:
        wait_until(lambda: "ssh" in _kinds(log), "the ssh helper", timeout=60)
        _mark(tmp_path / "wd", coord.token, "left")
        code = _ended(proc, 90)
    finally:
        out = stop(proc)
    assert code == 0, out
    assert _kinds(log) == ["ssh", "cleanup"], _kinds(log)
    assert sshstate.read_text().strip() == "gone", "the ssh helper was still running"


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp131_a_left_marker_and_configuration_are_cleaned_by_the_next_start_with_no_request(
    binary,
    tmp_path,
    box,  # noqa: F811
):
    # RP131 — 도우미가 아무것도 지우지 못해 표식 left 와 설정이 남은 컴퓨터(RP202 의 끝)에서
    # 같은 설정으로 rcm worker 를 다시 띄운다: 요청 0건으로 남은 것을 치우고 종료 0 이다
    coord, rec = box
    helper, _log, _ = _stub(tmp_path)
    config = _config(tmp_path, coord, rec.url)
    serve(rec, coord)
    rec.routes[("GET", "/worker/spec")] = lambda r, s: coord.reject(
        s, 401, {"error": "a valid worker token is required"}
    )
    proc = _launch(binary, tmp_path, coord, rec.url, config=config, helper=helper)
    try:
        assert _ended(proc, 60) == 0
    finally:
        stop(proc)
    assert config.exists() and (tmp_path / "wd" / "left.json").exists()
    before = len(rec.seen)
    env = isolated_home_env(tmp_path, {"PATH": os.environ.get("PATH", "")})
    rcm = Path(sys.executable).parent / "rcm"
    again = subprocess.run(
        [str(rcm), "worker", "--config", str(config)],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert again.returncode == 0, again.stdout + again.stderr
    assert len(rec.seen) == before, "the next start sent a request"
    assert not config.exists()


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
@pytest.mark.parametrize("state", ["leaving", "left"])
def test_rp231_a_marker_of_another_token_is_left_alone_by_rcmw_and_cleanup_starts_once(
    binary,
    tmp_path,
    box,
    state,  # noqa: F811
):
    # RP231 — 다른 토큰의 left.json 은 rcmw 가 건드리지 않는다(바꿔 쓰는 쪽은 도우미다). cleanup 이 1번 뜬다  # noqa: E501
    coord, rec = box
    helper, log, _ = _stub(tmp_path)
    config = _config(tmp_path, coord, rec.url)
    _mark(tmp_path / "wd", "another-token", state)
    path = tmp_path / "wd" / "left.json"
    before = path.read_bytes()
    serve(rec, coord)
    rec.routes[("GET", "/worker/spec")] = lambda r, s: coord.reject(
        s, 401, {"error": "a valid worker token is required"}
    )
    proc = _launch(binary, tmp_path, coord, rec.url, config=config, helper=helper)
    try:
        code = _ended(proc, 60)
    finally:
        out = stop(proc)
    assert code == 0, out
    assert _kinds(log) == ["cleanup"], _kinds(log)
    assert path.read_bytes() == before


def test_rp124_a_verified_401_before_the_download_cleans_the_computer_from_the_front_end(
    front, monkeypatch, tmp_path, refuse_real_system, capsys
):
    # RP124 — 앞단이 바이너리를 받기 전에 검증된 401(주입 홈): 종료 0 이고 worker.toml 이 없다
    from remote_ci_monitor import follow
    from test_launch_paired_m13 import paired_toml, serve
    from test_pairing_client import Coordinator, Recorder
    from test_worker_launch_m5u import FakeExec, run_main

    rec, coord = Recorder(), Coordinator()
    try:
        serve(rec, coord)
        rec.routes[("GET", "/worker/spec")] = lambda r, s: coord.reject(
            s, 401, {"error": "invalid or revoked token"}
        )
        cfg = paired_toml(tmp_path, rec, coord)
        fake = FakeExec()
        code = run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
    finally:
        rec.close()
        follow.set_pair_gate(None)
    assert code == 0, capsys.readouterr().err
    assert fake.calls == []
    assert not cfg.exists(), "the front end ended without cleaning up"


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp198_a_once_worker_runs_its_job_and_starts_no_helper(binary, tmp_path, box):
    # RP198 — `--once` 로 잡 하나를 돌린다(도우미 대역): 종료 0 이고 도우미를 띄운 횟수가 0 이다
    coord, rec = box
    helper, log, _ = _stub(tmp_path)
    serve(rec, coord, job=claim_doc({}), script="echo once\n")
    proc = _launch(binary, tmp_path, coord, rec.url, helper=helper, once=True)
    try:
        code = _ended(proc, 90)
    finally:
        out = stop(proc)
    assert code == 0, out
    assert seen(rec, "POST", "/worker/jobs/1/finish"), out
    assert _kinds(log) == []


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp140_a_stalled_ssh_helper_does_not_stretch_the_gap_between_heartbeats(
    binary, tmp_path, box
):
    # RP140 — 도우미 ssh 가 60초 멈춘다: 등록한 때부터 70초 동안 heartbeat 사이가 10초를 넘지 않는다
    coord, rec = box
    helper, log, _ = _stub(tmp_path)
    serve(rec, coord)
    stamps: list[float] = []
    for key in (("POST", "/worker/register"), ("POST", "/worker/heartbeat")):
        inner = rec.routes[key]

        def timed(r, s, inner=inner):
            stamps.append(time.monotonic())
            return inner(r, s)

        rec.routes[key] = timed
    proc = _launch(binary, tmp_path, coord, rec.url, helper=helper)
    try:
        wait_until(lambda: stamps, "the registration", timeout=60)
        start = stamps[0]
        wait_until(lambda: time.monotonic() - start >= 70, "70 seconds", timeout=90)
        assert "ssh" in _kinds(log), "the ssh helper never started"
        window = [t for t in stamps if t - start <= 70]
    finally:
        stop(proc)
    gaps = [b - a for a, b in zip(window, window[1:], strict=False)]
    assert max(gaps) <= 10, gaps


SLOW_HELPER = """import os, pathlib, sys, time
sys.path.insert(0, {folder!r})
from remote_ci_monitor import leave_cleanup, worker_helper
MARK = pathlib.Path({mark!r})
real = leave_cleanup.HOOKS.unlink
slept = []
def unlink(path):
    if not slept and ".rcm-left-" in str(path):
        slept.append(1)
        MARK.write_text(str(os.getpid()))
        time.sleep(60)
    return real(path)
leave_cleanup.HOOKS.unlink = unlink
if {no_watch}:
    worker_helper.start_parent_watch = lambda **kw: None
raise SystemExit(worker_helper.main(sys.argv[1:]))
"""


def _alive(pid: int) -> bool:
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
@pytest.mark.parametrize("how", ["term_rcmw", "kill_rcmw", "term_helper"])
def test_rp203_rp204_rp205_a_cleanup_cut_in_the_middle_is_finished_by_the_next_start(
    binary,
    tmp_path,
    box,
    how,  # noqa: F811
):
    # RP203 · RP204 · RP205 — 옮긴 폴더를 지우는 중(앞에 60초)에 rcmw 에 SIGTERM · SIGKILL,
    # 또는 도우미에 SIGTERM: 도우미는 15초 안에 없어지고 worker.toml 과 left.json 이 남으며,
    # 같은 설정으로 rcm worker 를 다시 띄우면 이름도 조각 폴더도 하나 남지 않고 종료 0 이다
    coord, rec = box
    config = _config(tmp_path, coord, rec.url)
    data = tmp_path / "wd"
    (data / "workspaces" / "9").mkdir(parents=True)
    (data / "workspaces" / "9" / "f.txt").write_text("x")
    mark = tmp_path / "removing.pid"
    script = tmp_path / "slow_helper.py"
    script.write_text(
        SLOW_HELPER.format(
            mark=str(mark),
            folder=worker_helper.package_folder(),
            no_watch=how == "term_rcmw",
        )
    )
    serve(rec, coord)
    rec.routes[("GET", "/worker/spec")] = lambda r, s: coord.reject(
        s, 401, {"error": "a valid worker token is required"}
    )
    proc = _launch(
        binary, tmp_path, coord, rec.url, config=config, helper=[sys.executable, "-P", str(script)]
    )
    code = None
    try:
        try:
            wait_until(mark.exists, "the helper removing", timeout=40)
        except AssertionError:
            proc.kill()
            raise AssertionError(proc.communicate()[0]) from None
        pid = int(mark.read_text())
        if how == "term_rcmw":
            proc.send_signal(signal.SIGTERM)
        elif how == "kill_rcmw":
            proc.kill()
        else:
            os.kill(pid, signal.SIGTERM)
        if how != "kill_rcmw":
            code = _ended(proc, 30)
        wait_until(lambda: not _alive(pid), "the helper gone", timeout=15)
    finally:
        stop(proc)
    if how != "kill_rcmw":
        assert code == 0
    assert config.exists() and (data / "left.json").exists()
    env = isolated_home_env(tmp_path, {"PATH": os.environ.get("PATH", "")})
    rcm = Path(sys.executable).parent / "rcm"
    again = subprocess.run(
        [str(rcm), "worker", "--config", str(config)],
        env=env,
        cwd=tmp_path,
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert again.returncode == 0, again.stdout + again.stderr
    names = sorted(p.name for p in data.iterdir()) if data.exists() else []
    assert not [n for n in names if n.startswith(".rcm-left-") or n == "workspaces"], names
    assert not config.exists()


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp130_a_cleanup_helper_has_no_deadline_and_is_never_signalled(request):
    # RP130 — helper.rs 의 시험을 감싼다
    passed, output = rust_tool.cargo_test("helper::tests::rp130_", request)
    assert passed >= 1, output[-3000:]


def _ended(proc, timeout: float = 60) -> int | None:
    try:
        return proc.wait(timeout=timeout)
    except subprocess.TimeoutExpired:
        return None


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp200_a_verified_401_at_the_first_request_cleans_the_computer(
    binary,
    tmp_path,
    box,  # noqa: F811
):
    # RP200 — 메인이 토큰을 폐기한 뒤 다시 켠 서브: 첫 거절(프로토콜 확인)이 검증된 401 이다
    coord, rec = box
    config = _config(tmp_path, coord, rec.url)
    serve(rec, coord)
    rec.routes[("GET", "/worker/spec")] = lambda r, s: coord.reject(
        s, 401, {"error": "a valid worker token is required"}
    )
    proc = _launch(binary, tmp_path, coord, rec.url, config=config)
    try:
        code = _ended(proc)
    finally:
        out = stop(proc)
    assert code == 0, out
    assert not config.exists(), out
    assert not (tmp_path / "wd" / "workspaces").exists()


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp201_a_verified_401_while_sending_a_dead_queue_cleans_the_computer(
    binary,
    tmp_path,  # noqa: F811
):
    # RP201 — 죽은 세션의 큐를 보내다 검증된 401. worker.toml 의 토큰은 그대로다 → 종료 0, 설정과
    # worker-sessions/ 가 없다(죽은 세션의 잠금을 쥔 채라면 치우기가 멈춘다)
    import pair_golden as pg
    from test_e2e_pair_rust_m13 import _leave_a_dead_queue, _stack, gate_preset

    st = _stack(tmp_path, binary, presets=[gate_preset(tmp_path)])
    plain = st.toml

    def with_data(data: str = "wd"):
        path = plain(data)  # 치우는 도우미는 `--data` 가 아니라 설정의 data_dir 을 읽는다
        path.write_text(path.read_text() + f'data_dir = "{tmp_path / data}"\n')
        return path

    st.toml = with_data
    try:
        jid, _queue = _leave_a_dead_queue(st, "rust")
        cfg = st.toml("wd")

        def proved_401(tap, rec):
            if rec["path"] == f"/worker/jobs/{jid}/finish":
                return st.proved(rec, 401, "token_rejected")
            return None

        st.tap.script = proved_401
        p = st.worker("wd", impl="rust")
        pg.wait(lambda: p.poll() is not None, "the worker to end", 90)
        code = p.returncode
        out = p.communicate()[0]
    finally:
        st.close()
    assert code == 0, out
    assert not cfg.exists(), out
    left = sorted(str(p.relative_to(tmp_path / "wd")) for p in (tmp_path / "wd").rglob("*"))
    assert not (tmp_path / "wd" / "worker-sessions").exists(), left


BAD_MAC = {"error": "bad proof", "code": "pair_proof_invalid", "reason": "bad_mac"}
POOL = {"error": "pool", "code": "pool_mismatch", "reason": "ci-mac"}


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
@pytest.mark.parametrize(("status", "doc"), [(403, BAD_MAC), (409, POOL)], ids=["bad_mac", "pool"])
def test_rp128_a_proof_failure_or_pool_mismatch_leaves_the_configuration_alone(
    binary,
    tmp_path,
    box,
    status,
    doc,  # noqa: F811
):
    # RP128 — J7 · J9 는 치우지 않는다: worker.toml 의 바이트가 그대로이고 종료 0 이다
    coord, rec = box
    config = _config(tmp_path, coord, rec.url)
    before = config.read_bytes()
    serve(rec, coord)
    rec.routes[("POST", "/worker/register")] = lambda r, s: coord.reject(s, status, doc)
    proc = _launch(binary, tmp_path, coord, rec.url, config=config)
    try:
        code = _ended(proc, 90)
    finally:
        out = stop(proc)
    assert code == 0, out
    assert config.read_bytes() == before, out


OFF = ("POST", "/pair/hello"), ("GET", "/worker/spec"), ("GET", "/worker/device")


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp119_rp120_a_hand_started_worker_that_is_still_registering_becomes_the_notifier(
    binary,
    tmp_path,
    box,  # noqa: F811
):
    # RP119 — 서버가 꺼진 채(등록 재시도 중) 끊기 명령을 친다: 손으로 띄운 rcmw 가 표식을 보고
    #         박동해 notifier 가 process 이고 손으로 멈추라는 줄이 없다
    # RP120 — 그 뒤 서버가 켜져 검증된 401 을 주면 워커 프로세스가 종료 0 이고 worker.toml 이 없다
    from e2e_leave_support import Iso

    coord, rec = box
    config = _config(tmp_path, coord, rec.url)
    serve(rec, coord)
    on = dict(rec.routes)
    rec.routes = {key: (lambda r, s: "drop") for key in (*on, *OFF)}
    proc = _launch(binary, tmp_path, coord, rec.url, config=config)
    try:
        wait_until(lambda: rec.seen, "the first request", timeout=60)
        iso = Iso(tmp_path, isolated_home_env(tmp_path, {"PATH": os.environ.get("PATH", "")}))
        res = iso.leave(config)
        shown = json.loads(res.stdout)
        assert (shown["state"], shown["notifier"], res.returncode) == ("leaving", "process", 3), (
            res.stdout,
            res.stderr,
        )
        assert "stop the rcmw" not in res.stdout + res.stderr
        assert proc.poll() is None, "the process ended instead of becoming the notifier"

        # 같은 pid 가 앞단으로 다시 실행되어 알리미가 되었다 — 따로 띄운 알리미가 아니다
        def command() -> str:
            ps = subprocess.run(
                ["ps", "-o", "command=", "-p", str(proc.pid)], capture_output=True, text=True
            )
            return ps.stdout

        wait_until(lambda: "rcmw" not in command(), "the exec to finish", timeout=5)
        rec.routes = {
            **on,
            ("GET", "/worker/device"): lambda r, s: coord.reject(
                s, 401, {"error": "a valid worker token is required"}
            ),
        }
        try:
            code = proc.wait(timeout=120)
        except subprocess.TimeoutExpired:
            code = None
    finally:
        out = stop(proc)
    assert code == 0, out
    assert not config.exists(), out


CLEANUP_LAUNCHER = (
    "import sys\n"
    "sys.path.insert(0, sys.argv[1])\n"
    "from pathlib import Path\n"
    "import os\n"
    "from remote_ci_monitor import install, leave_cleanup, worker_helper\n"
    "from remote_ci_monitor import setup as rcm_setup\n"
    "rcm_setup.account_home = lambda: Path(os.environ['HOME'])\n"
    "install.SYSTEM.scan = lambda *a, **k: []\n"
    "leave_cleanup.SWEEP_DELAY = {delay}\n"
    "code = worker_helper.main()\n"
    "open({done!r}, 'a').write('done\\n')\n"
    "raise SystemExit(code)\n"
)


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp226_a_computer_paired_again_while_the_old_cleanup_deletes_runs_its_job(
    binary,
    tmp_path,
):
    # RP226 — 옛 워커의 치우기 도우미가 옮긴 폴더를 지우려 기다리는 동안(시험은 40초) 같은 컴퓨터를
    # 다시 짝짓는다: 새 토큰의 설정을 쓰고 같은 data_dir 로 새 Rust 워커를 띄워 잡 하나를 낸다.
    # 새 워커는 옛 도우미가 끝나기 전에 등록하고 잡이 succeeded 이며, 옛 도우미가 끝난 뒤에도 새
    # 설정의 바이트가 그대로다
    from test_pairing_client import Coordinator, Recorder

    coord_a, rec_a = Coordinator(), Recorder()
    coord_b, rec_b = Coordinator(), Recorder()
    done = tmp_path / "old-helper.done"
    launcher = CLEANUP_LAUNCHER.format(delay=40, done=str(done))
    helper = [sys.executable, "-P", "-c", launcher, worker_helper.package_folder()]
    data = tmp_path / "wd"
    config = _config(tmp_path, coord_a, rec_a.url)
    serve(rec_a, coord_a)
    rec_a.routes[("GET", "/worker/spec")] = lambda r, s: coord_a.reject(
        s, 401, {"error": "a valid worker token is required"}
    )
    serve(rec_b, coord_b, job=claim_doc({}), script="echo ok\n")
    old = _launch(binary, tmp_path, coord_a, rec_a.url, config=config, helper=helper)
    new = None
    try:
        wait_until(lambda: list(data.glob(".rcm-left-*")), "the moved folder", timeout=90)
        assert not done.exists(), "the old cleanup helper had ended already"
        _config(tmp_path, coord_b, rec_b.url)  # 다시 짝짓기의 쓰기 — 같은 경로의 새 토큰
        fresh = config.read_bytes()
        new = _launch(binary, tmp_path, coord_b, rec_b.url, config=config)
        wait_until(lambda: seen(rec_b, "POST", "/worker/register"), "the new worker", timeout=90)
        assert not done.exists(), "the new worker registered only after the old helper ended"
        wait_until(lambda: seen(rec_b, "POST", "/worker/jobs/1/finish"), "its job", timeout=90)
        assert b"succeeded" in seen(rec_b, "POST", "/worker/jobs/1/finish")[0].body
        wait_until(lambda: done.exists(), "the old cleanup helper to end", timeout=90)
        code = _ended(old, 60)
        assert code == 0
        assert config.read_bytes() == fresh, "the old cleanup touched the new configuration"
        assert new.poll() is None, "the new worker ended"
    finally:
        out = stop(old)
        if new is not None:
            stop(new)
        for rec in (rec_a, rec_b):
            rec.released.set()
            rec.close()
    assert code == 0, out


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp129_b_a_left_marker_found_while_registering_cleans_the_computer(
    binary,
    tmp_path,
    box,  # noqa: F811
):
    # 서버가 꺼져 등록을 되풀이하는 워커가 `left` 표식을 본다: 토큰 요청 없이 치우기 도우미를 한 번
    # 불러 종료 0 이다(감시 스레드의 LEFT 갈래 → `run` 의 치우기)
    coord, rec = box
    helper, log, _ = _stub(tmp_path)
    config = _config(tmp_path, coord, rec.url)
    serve(rec, coord)
    rec.routes = {key: (lambda r, s: "drop") for key in (*rec.routes, *OFF)}
    proc = _launch(binary, tmp_path, coord, rec.url, config=config, helper=helper)
    try:
        wait_until(lambda: rec.seen, "the first request", timeout=60)
        _mark(tmp_path / "wd", coord.token, "left")
        code = _ended(proc, 60)
    finally:
        out = stop(proc)
    assert code == 0, out
    assert _kinds(log) == ["cleanup"], _kinds(log)
    assert _authorized(rec) == 0
