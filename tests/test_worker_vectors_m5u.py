"""공유 벡터 `tests/vectors/worker/*.json` 를 Python 함수로 먹는다(M5u §4.1 의 3 · §7.2).

벡터는 순수 판정의 입력과 기대 출력을 적은 표다. 이 시험이 「벡터가 Python 의 실제 동작이다」의
보증이다 — Rust 의 cargo 시험(PR3 · PR4)이 같은 파일을 먹는다. 벡터 파일마다 `cases` 가 있고 한
칸은 `id` · `input` · `expect` 다. 아래의 `run_<벡터>` 가 한 칸의 입력으로 Python 을 불러 실제 값을
낸다. 파일 경로가 드는 입력은 `<root>` 를 이 시험의 임시 폴더로 바꿔 읽는다.

`log_contract` 는 e2e 가 단언하는 워커 로그 줄(F54 · 결정 392)마다 id · 글 틀 · Python 출처
`file:line` 을 적는다. 이 시험은 출처 함수를 불러 그 틀대로 찍는지 본다.
"""

from __future__ import annotations

import errno
import http.server
import io
import json
import os
import re
import signal
import subprocess
import tarfile
import threading
import time
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from remote_ci_monitor import client as client_mod
from remote_ci_monitor import materialize, runner
from remote_ci_monitor import remote_worker as rw
from remote_ci_monitor.client import ClientError, WorkerClient
from remote_ci_monitor.config import WorkerConfig
from remote_ci_monitor.core.model import Source

ROOT = Path(__file__).resolve().parents[1]
VECTORS = ROOT / "tests" / "vectors" / "worker"
#: §4.1 의 벡터 이름(파일 이름 = 이름 + `.json`)
NAMES = (
    "build_env",
    "find_tool",
    "missing_tools",
    "clt_shim",
    "ident",
    "owner_sha",
    "chunk",
    "tar_filter",
    "exit_rules",
    "refused",
    "constants",
    "error_class",
    "log_contract",
)


def load(name: str) -> dict[str, Any]:
    return json.loads((VECTORS / f"{name}.json").read_text(encoding="utf-8"))


def cases(name: str) -> list[Any]:
    try:
        doc = load(name)
    except OSError:
        return [pytest.param(None, id="no-vector-file")]
    return [pytest.param(c, id=c["id"]) for c in doc["cases"]]


def _root(value: Any, root: Path) -> Any:
    if isinstance(value, str):
        return value.replace("<root>", str(root))
    if isinstance(value, list):
        return [_root(v, root) for v in value]
    if isinstance(value, dict):
        return {k: _root(v, root) for k, v in value.items()}
    return value


def _unroot(value: Any, root: Path) -> Any:
    if isinstance(value, str):
        return value.replace(str(root), "<root>")
    if isinstance(value, list):
        return [_unroot(v, root) for v in value]
    if isinstance(value, dict):
        return {k: _unroot(v, root) for k, v in value.items()}
    return value


def _make_files(root: Path, files: list[dict[str, Any]]) -> None:
    """`{path, mode, bytes}` 목록을 `root` 아래에 만든다(`bytes` 는 글)."""
    for f in files:
        p = root / f["path"]
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(f.get("bytes", "#!/bin/sh\n").encode("latin-1"))
        os.chmod(p, int(f.get("mode", "755"), 8))


def _clt(monkeypatch, root: Path, inp: dict[str, Any]) -> None:
    """shim 판별의 자리 · 플랫폼 · CLT 설치 여부를 벡터대로 둔다
    (`/usr/bin` 대신 `<root>/usr/bin`)."""
    monkeypatch.setattr(runner, "SHIM_DIR", str(root / "usr" / "bin") + "/")
    monkeypatch.setattr(runner, "SHIM_PLATFORM", inp.get("platform", "darwin"))
    monkeypatch.setattr(runner, "clt_installed", lambda: bool(inp.get("clt_installed", False)))


# ── 실행기(벡터 한 칸 → Python 의 실제 값) ───────────────────────────────────


def run_build_env(inp: dict[str, Any], root: Path, monkeypatch) -> Any:
    src = inp["source"]
    spec = runner.RunSpec(
        job_id=inp["job_id"],
        preset_name=inp["preset_name"],
        argv=("true",),
        env=inp["env"],
        env_passthrough=tuple(inp["env_passthrough"]),
        timeout_seconds=None,
        inputs=inp["inputs"],
        requester_label=inp["requester_label"],
        source=Source(
            mode=src["mode"],
            ref=src.get("ref"),
            base_sha=src.get("base_sha"),
            dirty=src.get("dirty"),
        ),
        workspace=Path(inp["workspace"]),
        log_path=Path(inp["log_path"]),
    )
    return runner.build_env(spec, inp["environ"])


def run_find_tool(inp: dict[str, Any], root: Path, monkeypatch) -> Any:
    _make_files(root, inp.get("files", []))
    _clt(monkeypatch, root, inp)
    path = os.pathsep.join(_root(inp["path_entries"], root))
    return _unroot(runner.find_tool(_root(inp["name"], root), path), root)


def run_missing_tools(inp: dict[str, Any], root: Path, monkeypatch) -> Any:
    _make_files(root, inp.get("files", []))
    _clt(monkeypatch, root, inp)
    env = {} if inp["path"] is None else {"PATH": _root(inp["path"], root)}
    monkeypatch.setenv("PATH", str(root / "process-path"))  # 이 프로세스의 PATH 로 물러나지 않는다
    return _unroot(
        runner.missing_tools(tuple(_root(inp["requires"], root)), env, _root(inp["cwd"], root)),
        root,
    )


def run_clt_shim(inp: dict[str, Any], root: Path, monkeypatch) -> Any:
    if inp.get("kind") == "cache":
        # `xcode-select -p` 답을 60초 다시 쓴다 — 시계는 손으로 민다
        now = [1000.0]
        calls: list[int] = []
        monkeypatch.setattr(runner.time, "monotonic", lambda: now[0])
        monkeypatch.setattr(runner, "_CLT_CACHE", {})

        def fake_run(*a, **kw):
            calls.append(1)
            return SimpleNamespace(returncode=0, stdout=b"/Library/Developer/CommandLineTools\n")

        monkeypatch.setattr(runner.subprocess, "run", fake_run)
        out = []
        for step in inp["steps"]:
            now[0] += step
            runner.clt_installed()
            out.append(len(calls))
        return out
    _make_files(root, inp.get("files", []))
    _clt(monkeypatch, root, inp)
    target = _root(inp["path"], root)
    return {"is_clt_shim": runner.is_clt_shim(target), "tool_blocked": runner.tool_blocked(target)}


def run_ident(inp: dict[str, Any], root: Path, monkeypatch) -> Any:
    if inp["kind"] == "stat":
        (root / "proc" / "42").mkdir(parents=True)
        (root / "proc" / "42" / "stat").write_text(inp["stat"], encoding="ascii")
        return rw.linux_start(42, proc_root=root / "proc")
    if inp["kind"] == "lstart":
        return bool(rw.LSTART_RE.match(inp["lstart"].strip()))
    return rw._start_valid(inp["value"])


def run_owner_sha(inp: dict[str, Any], root: Path, monkeypatch) -> Any:
    cfg = WorkerConfig(server=inp["server"], server_name=inp["server_name"])
    return rw.owner_of(cfg, inp["token_name"])


def run_chunk(inp: dict[str, Any], root: Path, monkeypatch) -> Any:
    monkeypatch.setattr(rw, "LOG_BATCH_BYTES", inp["batch"])
    monkeypatch.setattr(rw, "LOG_PIECE_MAX_BYTES", inp["piece_max"])
    ob = rw.JobOutbox(None)
    ob.append(inp["stream"].encode())
    ob.acked = inp["acked"]
    if inp["final"]:
        ob.finish = {"outcome": "succeeded"}
    got = rw._JobSender._chunk(SimpleNamespace(ob=ob, dead=None))
    return None if got is None else got.decode()


def run_tar_filter(inp: dict[str, Any], root: Path, monkeypatch) -> Any:
    tar = root / "t.tar.gz"
    with tarfile.open(tar, "w:gz") as tf:
        for m in inp["members"]:
            info = tarfile.TarInfo(m["name"])
            info.type = {
                "file": tarfile.REGTYPE,
                "dir": tarfile.DIRTYPE,
                "symlink": tarfile.SYMTYPE,
                "hardlink": tarfile.LNKTYPE,
                "fifo": tarfile.FIFOTYPE,
                "chr": tarfile.CHRTYPE,
            }[m["type"]]
            info.mode = int(m.get("mode", "644"), 8)
            info.linkname = m.get("link", "")
            data = m.get("data", "").encode()
            info.size = len(data) if m["type"] == "file" else 0
            tf.addfile(info, io.BytesIO(data) if m["type"] == "file" else None)
    try:
        count = materialize.extract_tree(tar, root / "ws")
    except materialize.MaterializeError as e:
        return {"code": e.code, **e.args_public}
    return {"code": "ok", "members": count}


def run_exit_rules(inp: dict[str, Any], root: Path, monkeypatch) -> Any:
    w = rw.RemoteWorker(WorkerConfig(server="http://127.0.0.1:9", token="t"), log=lambda m: None)
    result = SimpleNamespace(
        rc=inp["rc"], cancelled=inp["cancelled"], timed_out=inp["timed_out"], lost=inp["lost"]
    )
    stop = threading.Event()
    if inp.get("self_stop_seconds") is not None:
        stop.set()
    observer = SimpleNamespace(self_stop=stop, self_stop_seconds=inp.get("self_stop_seconds"))
    spec = SimpleNamespace(timeout_seconds=inp["timeout_seconds"])
    outcome, summary, code, args = w._result_outcome(spec, observer, result)
    return {"outcome": outcome, "summary": summary, "summary_code": code, "summary_args": args}


class _FakeProc:
    """`_JobSender._refused` 가 부르는 워커 쪽 — 부른 것을 적는다."""

    def __init__(self) -> None:
        self.calls: list[str] = []
        self.lines: list[str] = []
        self.fenced = threading.Event()
        # 짝짓지 않은 워커다. Rust 가 대조하는 쪽은 이쪽뿐이다(M5u 결정 379 · 390).
        # M5t-c PR3 의 짝짓기 판정(`_pair_refused_running` · `_is_fenced`)은
        # `pair` 가 None 이면 오늘의 표 그대로다
        self.pair = None

    _is_fenced = rw.RemoteWorker._is_fenced
    _pair_refused_running = rw.RemoteWorker._pair_refused_running

    def _on_fenced(self, what: str) -> None:
        self.calls.append("on_fenced")

    def _reregister(self, what: str) -> None:
        self.calls.append("reregister")

    def _drop_dead_queue(self, dead: Any, message: str) -> None:
        self.calls.append("drop_dead_queue")

    def _closed_by_409(self, jid: int, e: ClientError) -> None:
        self.calls.append("closed_by_409")

    def log(self, line: str) -> None:
        self.lines.append(line)


def _redirect_follow(inp: dict[str, Any]) -> Any:
    """3xx 행의 Python 쪽: `WorkerClient` 가 다른 호스트의 `Location` 으로 따라가는가(F55)."""
    seen: list[dict[str, Any]] = []

    class Target(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            seen.append({"path": self.path, "auth": self.headers.get("Authorization")})
            body = b"{}"
            self.send_response(200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST  # noqa: N815

        def log_message(self, *a):
            pass

    target = http.server.HTTPServer(("127.0.0.1", 0), Target)
    # 다른 주소(포트가 다른 authority) — `localhost` 는 IPv6 를 먼저 두드려 느리다
    loc = f"http://127.0.0.1:{target.server_port}/moved"

    class Origin(http.server.BaseHTTPRequestHandler):
        def do_POST(self):  # noqa: N802
            self.send_response(inp["status"])
            self.send_header("Location", loc)
            self.send_header("Content-Length", "0")
            self.end_headers()

        do_GET = do_POST  # noqa: N815

        def log_message(self, *a):
            pass

    origin = http.server.HTTPServer(("127.0.0.1", 0), Origin)
    for srv in (target, origin):
        threading.Thread(target=srv.serve_forever, args=(0.05,), daemon=True).start()
    try:
        c = WorkerClient(f"http://127.0.0.1:{origin.server_port}", "tok-vector", timeout=5)
        try:
            if inp["method"] == "GET":
                c.spec()  # GET /worker/spec
            else:
                c.heartbeat([])  # POST /worker/heartbeat
            error = None
        except ClientError as e:
            error = e.status
    finally:
        for srv in (target, origin):
            srv.shutdown()
            srv.server_close()
    return {
        "followed": bool(seen),
        "auth_sent_to_location": bool(seen) and seen[0]["auth"] == "Bearer tok-vector",
        "error_status": error,
    }


def run_refused(inp: dict[str, Any], root: Path, monkeypatch) -> Any:
    if inp["kind"] == "redirect":
        return _redirect_follow(inp)
    if inp["kind"] == "register":
        fake = SimpleNamespace(register=lambda **kw: (_ for _ in ()).throw(_error(inp)))
        w = rw.RemoteWorker(
            WorkerConfig(server="http://127.0.0.1:9", token="t"), client=fake, log=lambda m: None
        )
        monkeypatch.setattr(w, "host_facts", lambda: None)
        try:
            w.register()
        except rw.WorkerExit as e:
            return {"exit": e.code, "message": str(e.message) if hasattr(e, "message") else str(e)}
        return {"exit": None}
    proc = _FakeProc()
    ob = rw.JobOutbox(None)
    ob.append(b"line\n")
    ob.phase = "executing"
    if inp.get("finish"):
        ob.finish = {"outcome": "succeeded"}
    dead = SimpleNamespace(session_id="d" * 32, verdicts={7: rw.CONFIRMED}) if inp["dead"] else None
    s = rw._JobSender(proc, 7, ob, dead=dead)
    s._drop_reports = lambda: proc.calls.append("drop_reports")
    s._late_answer = lambda body: proc.calls.append("late_answer")
    proceed = s._refused(inp["step"], _error(inp))
    return {
        "proceed": proceed,
        "calls": proc.calls,
        "halt": s.halt.is_set(),
        "done": ob.done,
        "log_stopped": ob.log_stopped,
        "acked": ob.acked,
        "lines": proc.lines,
    }


def _error(inp: dict[str, Any]) -> ClientError:
    body = dict(inp.get("body", {}))
    return ClientError(inp["status"], inp.get("message", f"HTTP {inp['status']}"), body)


def run_constants(inp: dict[str, Any], root: Path, monkeypatch) -> Any:
    module = {"remote_worker": rw, "runner": runner, "client": client_mod}[inp["module"]]
    value = getattr(module, inp["name"])
    return list(value) if isinstance(value, tuple) else value


def run_error_class(inp: dict[str, Any], root: Path, monkeypatch) -> Any:
    code = getattr(errno, inp["errno"])
    e = OSError(code, os.strerror(code))
    launched = runner._launch_error(e, "tool")
    return {
        "class": type(e).__name__,
        "launch_code": launched.code,
        "launch_args": launched.args_public,
    }


RUNNERS = {name: globals()[f"run_{name}"] for name in NAMES if name != "log_contract"}


def actual(name: str, case: dict[str, Any], root: Path, monkeypatch) -> Any:
    return RUNNERS[name](case["input"], root, monkeypatch)


# ── 시험 ────────────────────────────────────────────────────────────────────


def test_rw28_every_vector_named_in_the_plan_exists_with_cases():
    for name in NAMES:
        doc = load(name)
        assert doc["cases"], name
        assert doc["about"] and doc["source"], name
        ids = [c["id"] for c in doc["cases"]]
        assert len(ids) == len(set(ids)), name


def _check(name: str, case: Any, tmp_path: Path, monkeypatch) -> None:
    assert case is not None, f"tests/vectors/worker/{name}.json is missing"
    assert actual(name, case, tmp_path, monkeypatch) == case["expect"]


@pytest.mark.parametrize("case", cases("build_env"))
def test_rw28_build_env_matches_the_vector(case, tmp_path, monkeypatch):
    # RW28: 러너의 env 는 passthrough → preset.env → RCM_* → 입력 순(두 구현이 같은 표)
    _check("build_env", case, tmp_path, monkeypatch)


@pytest.mark.parametrize("case", cases("find_tool"))
def test_rw28_find_tool_matches_the_vector(case, tmp_path, monkeypatch):
    # RW28: 절대 경로 · PATH 순서 · 실행 비트 · 막힌 shim 은 없음
    _check("find_tool", case, tmp_path, monkeypatch)


@pytest.mark.parametrize("case", cases("missing_tools"))
def test_rw28_missing_tools_matches_the_vector(case, tmp_path, monkeypatch):
    # RW28: PATH 의 상대 항목은 워크스페이스 기준, 빈 PATH 는 빈 PATH(이 프로세스의 PATH 로 안 감)
    _check("missing_tools", case, tmp_path, monkeypatch)


@pytest.mark.parametrize("case", cases("clt_shim"))
def test_rw28_the_clt_shim_rule_matches_the_vector(case, tmp_path, monkeypatch):
    # RW28: shim 은 「없음(CLT 필요)」, `libxcselect` 바이트로 판별, `xcode-select -p` 1분 캐시
    _check("clt_shim", case, tmp_path, monkeypatch)


@pytest.mark.parametrize("case", cases("ident"))
def test_process_identity_matches_the_vector(case, tmp_path, monkeypatch):
    _check("ident", case, tmp_path, monkeypatch)


@pytest.mark.parametrize("case", cases("owner_sha"))
def test_owner_sha_matches_the_vector(case, tmp_path, monkeypatch):
    _check("owner_sha", case, tmp_path, monkeypatch)


@pytest.mark.parametrize("case", cases("chunk"))
def test_log_chunks_match_the_vector(case, tmp_path, monkeypatch):
    _check("chunk", case, tmp_path, monkeypatch)


@pytest.mark.parametrize("case", cases("tar_filter"))
def test_the_snapshot_tar_filter_matches_the_vector(case, tmp_path, monkeypatch):
    _check("tar_filter", case, tmp_path, monkeypatch)


@pytest.mark.parametrize("case", cases("exit_rules"))
def test_exit_rules_match_the_vector(case, tmp_path, monkeypatch):
    _check("exit_rules", case, tmp_path, monkeypatch)


@pytest.mark.parametrize("case", cases("refused"))
def test_the_answer_table_matches_the_python_side_of_the_vector(case, tmp_path, monkeypatch):
    # 3xx 행은 구현별 기대가 따로다(Q11) — Python 은 `expect`(= python 칸), Rust 는 `expect_rust`
    _check("refused", case, tmp_path, monkeypatch)
    if case["input"]["kind"] == "redirect":
        assert case["expect_rust"]["followed"] is False


@pytest.mark.parametrize("case", cases("constants"))
def test_constants_match_the_vector(case, tmp_path, monkeypatch):
    _check("constants", case, tmp_path, monkeypatch)


@pytest.mark.parametrize("case", cases("error_class"))
def test_error_class_names_match_the_vector(case, tmp_path, monkeypatch):
    # 결정 376: 공개 요약의 `error` 는 Python 예외 클래스 이름 — errno 대응표
    _check("error_class", case, tmp_path, monkeypatch)


# ── log_contract (RW34 · 결정 392) ──────────────────────────────────────────


def _source_line(ref: str) -> str:
    file, _, line = ref.rpartition(":")
    return (ROOT / file).read_text(encoding="utf-8").splitlines()[int(line) - 1]


def _matches(template: str, line: str) -> bool:
    """글 틀의 `<…>` 자리는 아무 글이나 받는다. 나머지는 바이트 그대로다."""
    parts = re.split(r"<[a-z_]+>", template)
    pattern = ".+?".join(re.escape(p) for p in parts)
    return re.fullmatch(pattern, line) is not None


def _emit_orphan(tmp_path: Path) -> list[str]:
    job = tmp_path / "sessions" / "jobs" / "7"
    job.mkdir(parents=True)
    p = subprocess.Popen(["sleep", "30"], start_new_session=True)
    # 죽은 자식을 곧바로 거둔다 — 좀비가 남으면 그룹이 살아 있는 것으로 보여 판정이 기다린다
    threading.Thread(target=p.wait, daemon=True).start()
    try:
        start = None
        for _ in range(100):
            start = rw.process_start(p.pid)
            if start:
                break
            time.sleep(0.02)
        (job / "proc.json").write_text(json.dumps({"pgid": p.pid, "start": start}))
        lines: list[str] = []
        rw.judge_orphan(job, 2.0, lines.append)
        return lines
    finally:
        try:
            os.killpg(p.pid, signal.SIGKILL)
        except OSError:
            pass
        for _ in range(100):
            if p.returncode is not None:
                break
            time.sleep(0.05)


def _emit_no_answer(tmp_path: Path, monkeypatch) -> list[str]:
    from test_worker_selfstop_m5tb import claimed, make_worker, start_job

    w, _fake, clocks, logs = make_worker(tmp_path)
    w.mark_ok(clocks.now().timestamp(), clocks.mono)
    runner_, _t = start_job(w, monkeypatch, claimed(irreversible=True))
    clocks.advance(600)
    w.watchdog_tick()
    runner_.release.set()
    return logs


def _worker(logs: list[str]) -> rw.RemoteWorker:
    return rw.RemoteWorker(WorkerConfig(server="http://127.0.0.1:9", token="t"), log=logs.append)


def _emit_draining(tmp_path: Path, monkeypatch) -> list[str]:
    logs: list[str] = []
    _worker(logs)._begin_drain("9.9.9", None)
    return logs


def _emit_restart_anyway(tmp_path: Path, monkeypatch) -> list[str]:
    logs: list[str] = []
    w = _worker(logs)
    w.draining.set()
    monkeypatch.setattr(rw, "DRAIN_REPORT_SECONDS", 0)
    ob = rw.JobOutbox(None)
    sender = SimpleNamespace(alive=lambda: True, thread=SimpleNamespace(join=lambda t: None), ob=ob)
    w._await_queue(7, sender)
    return logs


def _emit_log_retrying(tmp_path: Path, monkeypatch) -> list[str]:
    proc = _FakeProc()
    ob = rw.JobOutbox(None)
    rw._JobSender(proc, 7, ob)._refused("log", ClientError(503, "HTTP 503"))
    return proc.lines


def _emit_fenced(tmp_path: Path, monkeypatch) -> list[str]:
    fake = SimpleNamespace(
        register=lambda **kw: (_ for _ in ()).throw(
            ClientError(409, "session fenced", {"code": "session_fenced"})
        )
    )
    w = rw.RemoteWorker(WorkerConfig(server="http://127.0.0.1:9", token="t"), client=fake)
    monkeypatch.setattr(w, "host_facts", lambda: None)
    with pytest.raises(rw.WorkerExit) as got:
        w.register()
    return [str(got.value)]


EMITTERS = {
    "orphan_stopped": _emit_orphan,
    "self_stop_no_answer": _emit_no_answer,
    "draining": _emit_draining,
    "drain_restart_anyway": _emit_restart_anyway,
    "log_retrying": _emit_log_retrying,
    "fenced": _emit_fenced,
}


@pytest.mark.parametrize("case", cases("log_contract"))
def test_rw34_worker_log_lines_follow_the_contract(case, tmp_path, monkeypatch):
    # RW34: e2e 가 단언하는 워커 로그 줄이 벡터에 있고, 출처 함수가 그 틀대로 찍는다
    assert case is not None, "tests/vectors/worker/log_contract.json is missing"
    c = case
    inp = c["input"]
    line = _source_line(inp["source"])
    literal = inp["source_literal"]
    assert literal in line, (inp["source"], line)
    emit = EMITTERS[c["id"]]
    if c["id"] == "orphan_stopped":
        lines = emit(tmp_path)
    else:
        lines = emit(tmp_path, monkeypatch)
    assert any(_matches(c["expect"], ln) for ln in lines), (c["expect"], lines)


def test_rw34_every_e2e_log_assertion_is_in_the_contract():
    # F54 의 예 네 줄과 펜싱 문장이 모두 계약에 있다
    ids = {c["id"] for c in load("log_contract")["cases"]}
    assert {
        "orphan_stopped",
        "self_stop_no_answer",
        "draining",
        "drain_restart_anyway",
        "log_retrying",
        "fenced",
    } <= ids


def test_rw34_the_template_matcher_is_exact_outside_the_slots():
    assert _matches(
        "orphan #<id>: stopped process group <pgid>", "orphan #7: stopped process group 9"
    )
    assert not _matches("orphan #<id>: stopped", "orphan #7: stopped process group 9")
    assert not _matches("#<id> log: <message> — retrying (<n>)", "#7 log: x - retrying (1)")
