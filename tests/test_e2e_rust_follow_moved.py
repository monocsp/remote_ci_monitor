"""M9 PR2: Rust 워커(rcmw)가 옮겨 간 메인을 따라간다(docs/m9-workplan.md §4.2 의 8 · HO92).

rcmw 는 짝짓기를 하지 않는다 — 짝짓지 않은 기기의 규칙대로 A 의 알림을 믿는다. 어느 요청에서든 503
`handed_over` 의 `to_url` 을 읽으면 `<worker data_dir>/server-moved.json` 을 쓰고 지금의 다시 실행
길 (넘기기 문서의 `restart`)로 앞단 Python 을 다시 부른다. 앞단(`worker_launch.handoff`)은 다음
시작에서 그 파일을 풀어 `server` 를 B 로 넘긴다(`tests/test_follow_moved_coordinator.py` HO93).

서버는 루프백 기록 서버(`Recorder`)이고 진짜 `rcmw` 를 넘기기 문서로 띄운다. 다시 실행은
`restart.argv` 를 시험의 짧은 셸 스크립트로 바꿔 받는다 — 스크립트가 받은 인자를 적는다."""

from __future__ import annotations

import json
import os
import subprocess
import time
from pathlib import Path

import pytest

import rust_tool
from remote_ci_monitor import worker_launch
from remote_ci_monitor.config import WorkerConfig
from test_pairing_client import Recorder, jbody

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

REGISTERED = {
    "name": "rs1",
    "pool": "default",
    "lanes": 1,
    "heartbeat_seconds": 5,
    "claim_wait_seconds": 0,
    "worker_timeout_seconds": 60,
}


def serve_a_worker(r: Recorder, *, heartbeat_seconds: int = 5) -> None:
    r.routes[("GET", "/worker/spec")] = lambda rr, s: jbody(
        200, {"worker_protocol": 2, "presets": [], "probes": [], "generation": "g1"}
    )
    r.routes[("GET", "/api/whoami")] = lambda rr, s: jbody(200, {"name": "rs1", "kind": "worker"})
    r.routes[("POST", "/worker/register")] = lambda rr, s: jbody(
        200, {**REGISTERED, "heartbeat_seconds": heartbeat_seconds}
    )
    r.routes[("POST", "/worker/heartbeat")] = lambda rr, s: jbody(200, {"timeout_seconds": 60})
    r.routes[("POST", "/worker/claim")] = lambda rr, s: (204, {}, b"")


def start_rcmw(
    binary: Path, tmp_path: Path, server: str, *, env_extra: dict[str, str] | None = None
):
    """넘기기 문서로 `rcmw run` 을 띄운다. 다시 실행은 인자를 `restarted.txt` 에 적는 스크립트다."""
    mark = tmp_path / "restarted.txt"
    script = tmp_path / "restart.sh"
    script.write_text(f'#!/bin/sh\nprintf "%s\\n" "$@" > "{mark}"\n')
    cfg = WorkerConfig(
        server=server,
        token="tok-rs",
        data_dir=str(tmp_path / "wd"),
        name="rs1",
        implementation="rust",
    )
    doc = worker_launch.handoff(
        cfg, once=False, following=False, follow_tail=None, follow_argv=["worker"]
    )
    doc["restart"]["argv"] = ["/bin/sh", str(script), "restarted"]
    fd = worker_launch.handoff_fd(doc)
    env = {"PATH": os.environ.get("PATH", ""), "HOME": str(tmp_path), **(env_extra or {})}
    try:
        proc = subprocess.Popen(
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
    return proc, mark


def wait_until(cond, what: str, *, timeout: float = 30.0) -> None:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if cond():
            return
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


def stop(proc: subprocess.Popen) -> str:
    if proc.poll() is None:
        proc.terminate()
    try:
        out, _ = proc.communicate(timeout=15)
    except subprocess.TimeoutExpired:
        proc.kill()
        out, _ = proc.communicate(timeout=10)
    return out or ""


def test_ho92_rcmw_writes_the_move_and_restarts_through_the_front_end_on_a_503_handed_over(
    tmp_path, request
):
    """HO92: rcmw 의 heartbeat 가 503 `{"code": "handed_over", "to_url"}` 를 받으면 `<worker
    data_dir>/server-moved.json` 이 생기고 rcmw 가 넘기기 문서의 `restart` argv 로 다시
    실행한다."""
    binary = rust_tool.release_binary(request)
    a, b = Recorder(), Recorder()
    try:
        serve_a_worker(a)
        a.routes[("POST", "/worker/heartbeat")] = lambda rr, s: jbody(
            503, {"error": "moved", "code": "handed_over", "to_url": b.url}
        )
        proc, mark = start_rcmw(binary, tmp_path, a.url)
        try:
            wait_until(mark.exists, "the restart script to run")
        finally:
            out = stop(proc)
        assert mark.read_text().split() == ["restarted"], out
        doc = json.loads((tmp_path / "wd" / "server-moved.json").read_text())
        assert (doc["v"], doc["from"], doc["to"], doc["pair_id"]) == (1, a.url, b.url, None), out
        assert isinstance(doc["at"], str) and doc["at"]
        assert (tmp_path / "wd" / "server-moved.json").stat().st_mode & 0o777 == 0o600
        assert "server moved" in out and "panicked" not in out
        assert b.paths() == []  # rcmw 는 B 에 직접 말하지 않는다 — 앞단이 다시 시작해 B 로 간다
    finally:
        a.close()
        b.close()


def test_ho92_c_a_503_handed_over_at_the_start_restarts_without_registering(tmp_path, request):
    """HO92(기동): 기동 등록이 503 `handed_over` 를 받아도(heartbeat 까지 가지 못했다) 옮긴 곳을
    적고 앞단으로 다시 실행한다 — 옛 메인에는 등록하지 않는다."""
    binary = rust_tool.release_binary(request)
    a, b = Recorder(), Recorder()
    try:
        serve_a_worker(a)
        a.routes[("POST", "/worker/register")] = lambda rr, s: jbody(
            503, {"error": "moved", "code": "handed_over", "to_url": b.url}
        )
        proc, mark = start_rcmw(binary, tmp_path, a.url)
        try:
            wait_until(mark.exists, "the restart script to run")
        finally:
            out = stop(proc)
        assert mark.read_text().split() == ["restarted"], out
        doc = json.loads((tmp_path / "wd" / "server-moved.json").read_text())
        assert (doc["from"], doc["to"]) == (a.url, b.url), out
        assert a.paths().count("POST /worker/register") == 1 and "panicked" not in out
    finally:
        a.close()
        b.close()


def test_ho92_b_a_503_with_a_bad_to_url_moves_nothing(tmp_path, request):
    """알림의 `to_url` 이 http(s) 주소가 아니면 옮기지 않는다 — 파일도 다시 실행도 없다."""
    binary = rust_tool.release_binary(request)
    a = Recorder()
    try:
        serve_a_worker(a, heartbeat_seconds=1)
        a.routes[("POST", "/worker/heartbeat")] = lambda rr, s: jbody(
            503, {"error": "moved", "code": "handed_over", "to_url": "file:///etc/passwd"}
        )
        proc, mark = start_rcmw(binary, tmp_path, a.url)
        try:
            wait_until(
                lambda: a.paths().count("POST /worker/heartbeat") >= 2, "two heartbeats", timeout=30
            )
        finally:
            stop(proc)
        assert not mark.exists()
        assert not (tmp_path / "wd" / "server-moved.json").exists()
    finally:
        a.close()


def test_ho92_d_a_one_time_server_follows_but_does_not_write_the_move(tmp_path, request):
    """검토 2 MED 1: 앞단이 `RCM_WORKER_SERVER_ONE_TIME=1` 로 한 번 준 주소를 알리면 바이너리는
    옮김을 따라 다시 실행하되 `server-moved.json` 은 쓰지 않는다 — 기억해 둔 옮김을 덮지 않게."""
    binary = rust_tool.release_binary(request)
    a, b = Recorder(), Recorder()
    try:
        serve_a_worker(a)
        a.routes[("POST", "/worker/heartbeat")] = lambda rr, s: jbody(
            503, {"error": "moved", "code": "handed_over", "to_url": b.url}
        )
        proc, mark = start_rcmw(
            binary, tmp_path, a.url, env_extra={"RCM_WORKER_SERVER_ONE_TIME": "1"}
        )
        try:
            wait_until(mark.exists, "the restart script to run")
        finally:
            out = stop(proc)
        assert mark.read_text().split() == ["restarted"], out
        assert not (tmp_path / "wd" / "server-moved.json").exists(), out
    finally:
        a.close()
        b.close()


def test_ho92_e_a_full_chain_in_the_file_is_not_followed_again(tmp_path, request):
    """검토 2 LOW 2 · 4: 600초 안에 세 번 옮긴 파일이 있으면 바이너리는 네 번째 알림을 따르지
    않는다 — 다시 실행 없이 줄 하나를 남기고 파일은 그대로다. 두 서버가 서로를 가리켜도
    앞단과 번갈아 영영 다시 뜨지 않는다. 시각은 방금이라 600초 창에 넉넉히 든다. 시작 규칙이
    파일을 풀어 C 로 넘기고, C 가 B 로 옮기라고 알린다."""
    binary = rust_tool.release_binary(request)
    a, b, c = Recorder(), Recorder(), Recorder()
    try:
        serve_a_worker(c, heartbeat_seconds=1)
        c.routes[("POST", "/worker/heartbeat")] = lambda rr, s: jbody(
            503, {"error": "moved", "code": "handed_over", "to_url": b.url}
        )
        wd = tmp_path / "wd"
        wd.mkdir()
        at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime())
        doc = json.dumps(
            {"v": 1, "from": a.url, "to": c.url, "pair_id": None, "at": at, "chain": 3}
        )
        (wd / "server-moved.json").write_text(doc)
        proc, mark = start_rcmw(binary, tmp_path, a.url)
        try:
            wait_until(
                lambda: c.paths().count("POST /worker/heartbeat") >= 3,
                "three heartbeats",
                timeout=30,
            )
        finally:
            out = stop(proc)
        assert not mark.exists(), out
        assert (wd / "server-moved.json").read_text() == doc
        assert out.count("not following") == 1, out
    finally:
        a.close()
        b.close()
        c.close()
