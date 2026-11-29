"""공유 벡터 `tests/vectors/worker/*.json` 를 Python 함수로 먹는다(M5u §4.1 의 3 · §7.2).

벡터는 순수 판정의 입력과 기대 출력을 적은 표다. 이 시험이 「벡터가 Python 의 실제 동작이다」의
보증이다 — Rust 의 cargo 시험(PR3 · PR4)이 같은 파일을 먹는다. 벡터 파일마다 `cases` 가 있고 한
칸은 `id` · `input` · `expect` 다. 아래의 `run_<벡터>` 가 한 칸의 입력으로 Python 을 불러 실제 값을
낸다. 파일 경로가 드는 입력은 `<root>` 를 이 시험의 임시 폴더로 바꿔 읽는다.

`log_contract` 는 e2e 가 단언하는 워커 로그 줄(F54 · 결정 392)마다 id · 글 틀 · Python 출처
`file::이름` 을 적는다. 이 시험은 출처 함수를 불러 그 틀대로 찍는지 본다. 그리고 F54 의 e2e
파일을 읽어(`e2e_log_sites`) 워커 로그 단언마다 그 시험 함수를 적은 계약 항목이나 계약 밖 항목
(`not_in_contract`)이 있는지, 벡터가 적은 시험 함수에 지금도 그 단언이 있는지 본다. 출처와
인용은 줄 번호가 아니라 이름이다 — 2026-11-29 에 `cli.py` 위쪽 편집이 줄 번호 핀을 밀어 RW34 가
빨갰다(#4437, dev-lite 카드 MZ3).
"""

from __future__ import annotations

import ast
import errno
import http.server
import io
import json
import os
import re
import signal
import subprocess
import sys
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


#: 링크를 지난 `..` 가 있는 링크 이름, `/` 로 끝나는 심볼릭 링크 이름, 대상이 없는 하드 링크,
#: 자기 경로가 목적지 폴더인 링크(M5u PR4 P3 1라운드 #4). Python 3.11 의 tarfile 은 거르기에서
#: 이름을 그대로 realpath 하고(심볼릭 링크는 끝 `/` 를 둔 채 그 디렉터리를 잡고) 만들 때는
#: normpath 한 이름을 써서, 거르기를 지난 링크가 바깥을 가리킨다. 목적지 자리의 링크도 거르지
#: 않는다. Python 3.14.6 의 tarfile 은 그 넷을 거절한다. 대상이 없는 하드 링크는 두 판 모두
#: `materialize` 가 KeyError 로 샌다(tarfile 이 아니라 이 레포의 결함). 벡터의 기대는 거절이고
#: Rust 는 그것을 지킨다. 행 이름 · 기대는 Python 쪽 수정 브랜치
#: (fix/materialize-hardlink-through-symlink)와 같다.
#:
#: 값은 그 행을 맞게 거절하는 첫 Python 판이다(None 은 아직 없음). 그보다 낮은 판에서만 xfail 이고
#: strict 다 — Python 쪽 수정이 머지되어 행이 지나가면 XPASS 가 빨강이 되어 이 목록을 지우게 된다
#: (P6 L3, 2026-11-29 에 3.11.15 · 3.14.6 으로 잼)
PY_TARFILE_LINK_DEFECT: dict[str, tuple[int, int] | None] = {
    "hardlink_through_symlink_outside": (3, 14),
    "symlink_through_symlink_outside": (3, 14),
    "hardlink_missing_target": None,
    "symlink_at_destination": (3, 14),
    "symlink_with_a_trailing_slash": (3, 14),
}


@pytest.mark.parametrize("case", cases("tar_filter"))
def test_the_snapshot_tar_filter_matches_the_vector(case, tmp_path, monkeypatch, request):
    if case is not None and case["id"] in PY_TARFILE_LINK_DEFECT:
        fixed_in = PY_TARFILE_LINK_DEFECT[case["id"]]
        if fixed_in is None or sys.version_info[:2] < fixed_in:
            request.applymarker(
                pytest.mark.xfail(
                    # 하드 링크 행은 KeyError(앞 멤버를 다시 찾다가)로 죽고, 나머지는 풀리거나 다른
                    # 까닭으로 거절된다
                    raises=(AssertionError, KeyError),
                    strict=True,
                    reason="this Python's tarfile or materialize lets the link row through",
                )
            )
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


def _defines(node: ast.stmt, name: str) -> bool:
    """`node` 가 `name` 을 정의하는가 — 클래스 · 함수, 또는 그 이름에 값을 대는 대입."""
    if isinstance(node, (ast.FunctionDef, ast.AsyncFunctionDef, ast.ClassDef)):
        return node.name == name
    if isinstance(node, ast.Assign):
        return any(isinstance(t, ast.Name) and t.id == name for t in node.targets)
    if isinstance(node, ast.AnnAssign):
        return isinstance(node.target, ast.Name) and node.target.id == name
    return False


def _definition(text: str, qualname: str) -> tuple[str, str | None]:
    """(정의의 글, 문제). `qualname` 은 점으로 잇는 이름(`RemoteWorker._run`)이고, 이름마다 바로
    위 몸(모듈 · 클래스 · 함수)에서 정확히 하나여야 한다. 글은 `def` · `class` · 대입 줄부터 그
    정의의 끝 줄까지다."""
    body: list[ast.stmt] = ast.parse(text).body
    node: ast.stmt | None = None
    for name in qualname.split("."):
        hits = [n for n in body if _defines(n, name)]
        if len(hits) != 1:
            return "", f"{len(hits)} definitions of {name!r} where {qualname!r} looks"
        node = hits[0]
        body = getattr(node, "body", [])
    assert node is not None and node.end_lineno is not None
    lines = text.splitlines()[node.lineno - 1 : node.end_lineno]
    return "\n".join(lines), None


def _literal_problem(inp: dict[str, Any], root: Path = ROOT) -> str | None:
    """계약 항목의 출처에 `source_literal` 이 맞게 있지 않으면 그 까닭, 맞으면 None.

    출처는 줄 번호가 아니라 `file::이름` 이다(MZ3) — 위쪽 편집에 밀리지 않는다. 조각은 그 정의
    안에서 `source_count`(없으면 1) 번 나와야 한다. 파일 전체가 아니라 정의 안을 세므로 같은
    글이 파일의 다른 함수에도 있어도 가린다. 수를 정확히 맞추므로 그 줄을 찍는 자리가 여럿이면
    모두가 핀이다 — 하나를 바꾸거나 빼도 빨갛다(MZ4)."""
    ref = inp["source"]
    file, sep, qualname = ref.partition("::")
    if not sep or not qualname:
        return f"{ref}: not `file::name`"
    text = (root / file).read_text(encoding="utf-8")
    body, problem = _definition(text, qualname)
    if problem is not None:
        return f"{ref}: {problem}"
    want = inp.get("source_count", 1)
    found = body.count(inp["source_literal"])  # mutcheck: mz4-log-source-body
    if found != want:  # mutcheck: mz4-log-source-count
        return f"{ref}: {inp['source_literal']!r} found {found} times in it, not {want}"
    return None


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


def _emit_follow_409(tmp_path: Path, monkeypatch) -> list[str]:
    # 기동 등록의 버전 409 를 따라간다(M5q ②) — 따라가기 설정 · 부트로더 밖 · 경고 없음
    from remote_ci_monitor import cli, follow

    logs: list[str] = []
    state = SimpleNamespace(
        setting=SimpleNamespace(mode=follow.MODE_FOLLOW, pin=None),
        warn=None,
        server_version="9.9.9",
        install="wheel",
    )
    monkeypatch.setattr(follow, "current_state", lambda: state)
    monkeypatch.setattr(follow, "booted", lambda: None)
    monkeypatch.setattr(follow, "maybe_follow", lambda *a, **k: SimpleNamespace(warn=None))
    args = SimpleNamespace(once=False, follow_argv=["worker"], follow_execve=None)
    cfg = SimpleNamespace(server="http://127.0.0.1:9", token="t", discovered_server=False)
    worker = SimpleNamespace(log=logs.append)
    cli._worker_follow_409(args, cfg, worker, rw.WorkerFollow("9.9.9", "version mismatch"))
    return logs


def _emit_drained(tmp_path: Path, monkeypatch) -> list[str]:
    # 드레인이 끝나 설치본으로 다시 실행한다(M5q ③) — `cmd_worker` 의 run() 뒤 갈래
    from remote_ci_monitor import cli, follow

    logs: list[str] = []

    class Drained:
        def __init__(self, cfg: Any, **kw: Any) -> None:
            self.restart_for = "9.9.9"
            self.signalled = False
            self.pair = None

        def log(self, message: str) -> None:
            logs.append(message)

        def run(self) -> int:
            return 0

        def release_probes(self) -> None:
            pass

    cfg = SimpleNamespace(
        token="t",
        pair_secret="",
        discovered_server=False,
        wants_discovery=False,
        server="http://127.0.0.1:9",
        pool="linux",
    )
    monkeypatch.setattr(rw, "RemoteWorker", Drained)
    monkeypatch.setattr(cli, "_worker_config", lambda args: cfg)
    monkeypatch.setattr(cli, "_worker_client", lambda cfg: None)
    monkeypatch.setattr(cli, "_worker_follow_start", lambda args, cfg: None)
    monkeypatch.setattr(cli, "_worker_follow_policy", lambda state: (True, None))
    monkeypatch.setattr(cli, "_worker_exec_installed", lambda args, worker, code: code)
    monkeypatch.setattr(follow, "set_pair_gate", lambda gate: None)
    monkeypatch.setattr(signal, "signal", lambda *a: None)
    cli.cmd_worker(SimpleNamespace(check=False, follow_enabled=True, once=False))
    return logs


def _emit_not_draining(tmp_path: Path, monkeypatch) -> list[str]:
    # 다시 실행한 지 300초 안에 heartbeat 이 새 서버 버전을 말한다(M5q ③ 의 창)
    logs: list[str] = []
    w = _worker(logs)
    w.follows = True
    monkeypatch.setattr(w, "_restarted_ago", lambda: 5.0)
    w._heard_server_version({"server_version": "9.9.9"})
    return logs


class _StopHere(Exception):
    pass


def _emit_banner(tmp_path: Path, monkeypatch) -> list[str]:
    # 등록 뒤 첫 줄 — 등록 앞 단계는 비우고 표본기를 띄우기 직전에 멈춘다
    logs: list[str] = []
    cfg = WorkerConfig(server="http://127.0.0.1:9", token="t", data_dir=str(tmp_path / "w"))
    w = rw.RemoteWorker(cfg, log=logs.append)
    for name in ("_sweep_workspaces", "check_protocol", "prepare_sessions", "send_dead_queues"):
        monkeypatch.setattr(w, name, lambda: None)
    monkeypatch.setattr(w, "schedule_rechecks", lambda: None)
    monkeypatch.setattr(w, "register", lambda: {"pool": "linux", "lanes": 1})
    monkeypatch.setattr(rw, "sweep_sessions", lambda path: None)

    def stop(*a: Any, **k: Any) -> Any:
        raise _StopHere

    monkeypatch.setattr(rw, "HostSampler", stop)
    with pytest.raises(_StopHere):
        w._run()
    return logs


EMITTERS = {
    "orphan_stopped": _emit_orphan,
    "self_stop_no_answer": _emit_no_answer,
    "draining": _emit_draining,
    "drain_restart_anyway": _emit_restart_anyway,
    "log_retrying": _emit_log_retrying,
    "fenced": _emit_fenced,
    "follow_409": _emit_follow_409,
    "drained_restart": _emit_drained,
    "not_draining_restarted": _emit_not_draining,
    "start_banner": _emit_banner,
}


@pytest.mark.parametrize("case", cases("log_contract"))
def test_rw34_worker_log_lines_follow_the_contract(case, tmp_path, monkeypatch):
    # RW34: e2e 가 단언하는 워커 로그 줄이 벡터에 있고, 출처 함수가 그 틀대로 찍는다
    assert case is not None, "tests/vectors/worker/log_contract.json is missing"
    c = case
    inp = c["input"]
    assert _literal_problem(inp) is None
    emit = EMITTERS[c["id"]]
    if c["id"] == "orphan_stopped":
        lines = emit(tmp_path)
    else:
        lines = emit(tmp_path, monkeypatch)
    assert any(_matches(c["expect"], ln) for ln in lines), (c["expect"], lines)


#: F54 의 다섯 e2e 파일 — 워커 로그를 읽는 단언이 여기 있다
E2E_FILES = (
    "tests/test_e2e_worker.py",
    "tests/test_e2e_worker_grace_m5tb.py",
    "tests/test_e2e_worker_m5q.py",
    "tests/test_e2e_worker_outbox_m5tb.py",
    "tests/test_e2e_m5n.py",
)
WORKER_PREFIX = "[rcm worker] "


def _is_log_read(node: ast.AST, bound: set[str]) -> bool:
    """워커 로그 글을 읽는 식인가 — `<워커>.log_text()`(서버 것은 빼고), `log.read_text()`, 그 값을
    받은 이름(`text = log.read_text()`)."""
    if isinstance(node, ast.Name):
        return node.id in bound
    if not (isinstance(node, ast.Call) and isinstance(node.func, ast.Attribute)):
        return False
    recv = node.func.value
    if node.func.attr == "log_text":
        server = (isinstance(recv, ast.Attribute) and recv.attr == "server") or (
            isinstance(recv, ast.Name) and recv.id == "server"
        )
        return not server
    return node.func.attr == "read_text" and isinstance(recv, ast.Name) and recv.id == "log"


def _fragments(node: ast.AST, env: dict[str, ast.AST], module: Any) -> list[list[str]] | None:
    """단언이 찾는 글 → 글 조각 목록들(하나가 찾는 글 하나). 이름은 함수 안의 대입 · 컴프리헨션의
    목록 · 모듈 상수로 푼다. f-문자열의 못 푸는 자리는 조각을 나눈다(아무 글). 못 풀면 None."""
    if isinstance(node, ast.Constant) and isinstance(node.value, str):
        return [[node.value]]
    if isinstance(node, (ast.List, ast.Tuple)):
        out: list[list[str]] = []
        for elt in node.elts:
            got = _fragments(elt, env, module)
            if got is None:
                return None
            out += got
        return out
    if isinstance(node, ast.Name):
        if node.id in env:
            return _fragments(env[node.id], env, module)
        value = getattr(module, node.id, None)
        return [[value]] if isinstance(value, str) else None
    if isinstance(node, ast.JoinedStr):
        pieces: list[str] = [""]
        for part in node.values:
            if isinstance(part, ast.Constant):
                pieces[-1] += str(part.value)
                continue
            assert isinstance(part, ast.FormattedValue)
            got = _fragments(part.value, env, module)
            if got is not None and len(got) == 1 and len(got[0]) == 1:
                pieces[-1] += got[0][0]
            else:
                pieces.append("")  # 아무 글이 들어가는 자리
        return [pieces]
    return None


def e2e_log_sites(
    files: tuple[str, ...] = E2E_FILES, root: Path = ROOT
) -> dict[str, list[tuple[bool, list[str]]]]:
    """F54 의 e2e 파일에서 워커 로그 단언을 찾는다. `file:line` → [(있어야 하나, 글 조각)].
    `assert` 의 메시지 · `raise` 안은 단언이 아니라 빼고, `x in <로그>` · `x not in <로그>` ·
    `<로그>.count(x)` · `<로그>.index(x)` 를 센다. 조각의 맨 앞 `[rcm worker] ` 는 뗀다."""
    import importlib

    sites: dict[str, list[tuple[bool, list[str]]]] = {}
    for rel in files:
        tree = ast.parse((root / rel).read_text(encoding="utf-8"))
        module = importlib.import_module(Path(rel).stem)
        for fn in ast.walk(tree):
            if not isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                continue
            skip: set[int] = set()
            env: dict[str, ast.AST] = {}
            bound: set[str] = set()
            for node in ast.walk(fn):
                if isinstance(node, ast.Assert) and node.msg is not None:
                    skip |= {id(n) for n in ast.walk(node.msg)}  # mutcheck: m5u-log-scan-msg
                if isinstance(node, ast.Raise):
                    skip |= {id(n) for n in ast.walk(node)}
                if isinstance(node, ast.Assign) and len(node.targets) == 1:
                    target = node.targets[0]
                    if isinstance(target, ast.Name):
                        env[target.id] = node.value
                        if _is_log_read(node.value, set()):
                            bound.add(target.id)
                if isinstance(node, ast.comprehension) and isinstance(node.target, ast.Name):
                    env[node.target.id] = node.iter
            for name in bound:
                env.pop(name, None)
            for node in ast.walk(fn):
                if id(node) in skip:
                    continue
                found: list[tuple[bool, ast.AST]] = []
                if isinstance(node, ast.Compare) and len(node.ops) == 1:
                    if isinstance(node.ops[0], (ast.In, ast.NotIn)) and _is_log_read(
                        node.comparators[0], bound
                    ):
                        found.append((isinstance(node.ops[0], ast.In), node.left))
                if (
                    isinstance(node, ast.Call)
                    and isinstance(node.func, ast.Attribute)
                    and node.func.attr in ("count", "index")
                    and _is_log_read(node.func.value, bound)
                    and node.args
                ):
                    found.append((True, node.args[0]))
                for present, needle in found:
                    ref = f"{rel}:{node.lineno}"
                    got = _fragments(needle, env, module)
                    assert got is not None, f"{ref}: cannot read the text this assertion looks for"
                    for frags in got:
                        if frags and frags[0].startswith(WORKER_PREFIX):
                            frags = [frags[0][len(WORKER_PREFIX) :], *frags[1:]]
                        frags = [f for f in frags if f]
                        sites.setdefault(ref, []).append((present, frags))
    return sites


def _factor_of(fragment: str, template: str) -> bool:
    """`fragment` 가 `template` 을 채운 어떤 글의 한 조각일 수 있는가. 틀의 `<…>` 자리는 e2e 가
    넣은 값(`build-02` · `99.0.1` · `linux`)만 받는다 — 빈칸 없는 글이다. 그리고 조각은 틀의 고정
    글자를 하나 이상 맞혀야 한다(자리 하나가 조각을 통째로 삼켜 아무 틀이나 맞는 일이 없게)."""
    units: list[str | None] = []  # None 은 자리
    for part in re.split(r"(<[a-z_]+>)", template):
        if re.fullmatch(r"<[a-z_]+>", part):
            units.append(None)
        else:
            units.extend(part)

    def close(states: set[tuple[int, bool]]) -> set[tuple[int, bool]]:
        out = set(states)
        for k, hit in states:
            j = k
            while j < len(units) and units[j] is None:
                j += 1
                out.add((j, hit))
        return out

    # (틀의 자리, 고정 글자를 맞혔나). 어디서든 시작한다
    states = close({(k, False) for k in range(len(units) + 1)})
    for ch in fragment:
        nxt: set[tuple[int, bool]] = set()
        for k, hit in states:
            if k < len(units):
                if units[k] is None:
                    if not ch.isspace():
                        nxt.add((k, hit))  # 자리가 값의 글자를 먹는다
                elif units[k] == ch:
                    nxt.add((k + 1, True))
        states = close(nxt)
        if not states:
            return False
    return any(hit for _, hit in states)


def test_rw34_every_e2e_log_assertion_is_in_the_contract():
    # RW34 · F54 · P3 MED4: e2e 파일을 읽어 워커 로그 단언을 모두 찾는다. 단언마다 그 줄을 `e2e` 로
    # 적은 계약 항목(글 틀 `expect`) 또는 계약 밖 항목(`not_in_contract` 의 `text` · `why`)이 있고,
    # 단언이 찾는 글 조각이 그 틀 안에 든다. 거꾸로 벡터가 적은 시험 함수(`file::name`)마다 그
    # 항목의 틀이 덮는 단언이 지금 그 함수 안에 있다. 줄 번호가 아니라 함수 이름이라 위쪽 편집에
    # 밀리지 않는다(MZ3)
    sites = e2e_log_sites()
    for rel in E2E_FILES[:4]:  # 워커 e2e 넷에는 단언이 있다(e2e_m5n 은 메시지에서만 읽는다)
        assert any(ref.startswith(rel + ":") for ref in sites), rel
    assert _contract_problems(load("log_contract")) == []


def _test_function_spans(rel: str, root: Path) -> list[tuple[str, int, int]]:
    """모듈 맨 위의 함수와 클래스의 메서드 → (이름, 첫 줄, 끝 줄).
    이름은 `test_x` · `Cls.test_x`."""
    tree = ast.parse((root / rel).read_text(encoding="utf-8"))
    spans: list[tuple[str, int, int]] = []
    for node in tree.body:
        members = [("", node)]
        if isinstance(node, ast.ClassDef):
            members = [(node.name + ".", sub) for sub in node.body]
        for prefix, fn in members:
            if isinstance(fn, (ast.FunctionDef, ast.AsyncFunctionDef)):
                assert fn.end_lineno is not None
                spans.append((prefix + fn.name, fn.lineno, fn.end_lineno))
    return spans


def e2e_log_sites_by_function(
    files: tuple[str, ...] = E2E_FILES, root: Path = ROOT
) -> dict[str, list[tuple[bool, list[str]]]]:
    """`e2e_log_sites` 의 `file:line` 을 그 줄을 품은 시험 함수 `file::name` 으로 묶는다."""
    spans = {rel: _test_function_spans(rel, root) for rel in files}
    out: dict[str, list[tuple[bool, list[str]]]] = {}
    for ref, needles in e2e_log_sites(files, root).items():
        rel, _, line = ref.rpartition(":")
        names = [name for name, first, last in spans[rel] if first <= int(line) <= last]
        assert len(names) == 1, f"{ref}: a worker log assertion outside one test function"
        out.setdefault(f"{rel}::{names[0]}", []).extend(needles)
    return out


def _contract_problems(
    doc: dict[str, Any], files: tuple[str, ...] = E2E_FILES, root: Path = ROOT
) -> list[str]:
    """계약(`cases` · `not_in_contract`)과 e2e 파일의 워커 로그 단언이 어긋나는 곳마다 한 줄.

    앞으로: 함수 안의 단언마다 그 함수를 적은 항목의 틀이 그 글을 덮는다. 뒤로: 항목이 적은
    함수마다 그 항목의 틀이 덮는 단언이 하나 이상 있다 — 단언의 글을 바꾸거나 그 함수에서 빼면
    빨갛다(MZ4). 한 항목이 같은 함수를 두 번 적지 않는다."""
    sites = e2e_log_sites_by_function(files, root)
    entries: list[tuple[str, str, list[str]]] = []
    for c in doc["cases"]:
        entries.append((c["id"], c["expect"], c["input"]["e2e"]))
    for x in doc.get("not_in_contract", []):
        assert x["why"].strip(), x
        entries.append((f"not_in_contract {x['text']!r}", x["text"], x["e2e"]))
    problems = []
    for name, template, refs in entries:
        if len(refs) != len(set(refs)):
            problems.append(f"{name}: cites a test function twice")
        for ref in refs:
            if ref not in sites:
                problems.append(f"{name}: {ref} holds no worker log assertion")
                continue
            reads = [all(_factor_of(f, template) for f in frags) for _, frags in sites[ref]]
            if not any(reads):  # mutcheck: mz4-e2e-citation-covers
                problems.append(f"{name}: no worker log assertion in {ref} reads it")
    for ref, needles in sorted(sites.items()):
        citing = [(name, template) for name, template, refs in entries if ref in refs]
        for present, frags in needles:
            if not any(all(_factor_of(f, t) for f in frags) for _, t in citing):
                what = "asserts" if present else "asserts the absence of"
                problems.append(f"{ref} {what} {frags!r}: no entry covers it ({citing})")
    return problems


def _shifted_copy(base: Path, rels: set[str]) -> Path:
    """`rels` 를 `base` 에 복사하면서 맨 위에 주석 한 줄을 더한다 — 위쪽 편집으로 모든 줄이 하나씩
    밀린 파일이다(2026-11-29 #4437: PR4 가 `cli.py` 위쪽에 코드를 더해 RW34 둘이 빨갰다)."""
    for rel in rels:
        target = base / rel
        target.parent.mkdir(parents=True, exist_ok=True)
        text = (ROOT / rel).read_text(encoding="utf-8")
        target.write_text("# one line added above everything (MZ3)\n" + text, encoding="utf-8")
    return base


def test_mz3_log_contract_sources_survive_an_edit_above_them(tmp_path):
    # MZ3: 출처는 줄 번호가 아니라 파일 안의 위치로 찾는다 — 위쪽에 한 줄이 늘어도 같은 줄을 찾는다
    doc = load("log_contract")
    cases_ = doc["cases"]
    root = _shifted_copy(tmp_path, {c["input"]["source"].split(":")[0] for c in cases_})
    assert [_literal_problem(c["input"], root) for c in cases_] == [None] * len(cases_)
    # 맨 위 `source` 목록은 항목들이 적은 출처 그대로다(목록만 낡지 않게)
    assert doc["source"] == sorted({c["input"]["source"] for c in cases_})


def test_mz3_e2e_citations_survive_an_edit_above_them(tmp_path, monkeypatch):
    # MZ3: e2e 단언의 인용도 줄 번호에 묶이지 않는다 — e2e 파일 위쪽에 한 줄이 늘어도 초록이다
    root = _shifted_copy(tmp_path, set(E2E_FILES))
    assert _contract_problems(load("log_contract"), E2E_FILES, root) == []


FAKE_SOURCE = """\
X = "replaced by a newer one — stopping"


def a(log):
    log("register: server runs v1 — following")


class K:
    def m(self, log):
        log("drained — restarting")
        if log:
            log("drained — restarting")


def b():
    pass
"""


@pytest.mark.parametrize(
    ("inp", "want"),
    [
        ({"source": "fake.py::a", "source_literal": "— following"}, None),
        ({"source": "fake.py::X", "source_literal": "newer one — stopping"}, None),
        (
            {"source": "fake.py::K.m", "source_literal": "drained — restarting", "source_count": 2},
            None,
        ),
        # 같은 함수에 두 번인데 하나로 적음 — 어느 자리인지 모른다
        (
            {"source": "fake.py::K.m", "source_literal": "drained — restarting"},
            "fake.py::K.m: 'drained — restarting' found 2 times in it, not 1",
        ),
        # 파일에는 있지만 적은 함수에는 없다
        (
            {"source": "fake.py::b", "source_literal": "— following"},
            "fake.py::b: '— following' found 0 times in it, not 1",
        ),
        # 리터럴이 바뀌었다
        (
            {"source": "fake.py::a", "source_literal": "— follows the server"},
            "fake.py::a: '— follows the server' found 0 times in it, not 1",
        ),
        (
            {"source": "fake.py::c", "source_literal": "x"},
            "fake.py::c: 0 definitions of 'c' where 'c' looks",
        ),
        (
            {"source": "fake.py::K.n", "source_literal": "x"},
            "fake.py::K.n: 0 definitions of 'n' where 'K.n' looks",
        ),
        ({"source": "fake.py:5", "source_literal": "x"}, "fake.py:5: not `file::name`"),
    ],
    ids=["once", "assign", "counted", "twice", "elsewhere", "changed", "gone", "method", "line"],
)
def test_mz4_the_source_check_still_goes_red(tmp_path, inp, want):
    # MZ4: 함수 이름 출처가 시험을 약하게 하지 않는다 — 리터럴을 바꾸거나 함수에서 빼면 빨갛다
    (tmp_path / "fake.py").write_text(FAKE_SOURCE, encoding="utf-8")
    assert _literal_problem(inp, tmp_path) == want


def test_mz4_the_e2e_check_still_goes_red(tmp_path, monkeypatch):
    # MZ4: e2e 인용이 함수 이름이어도 단언의 글을 바꾸거나 그 함수에서 빼면 빨갛다
    monkeypatch.syspath_prepend(str(tmp_path))
    body = {
        "a": "    assert 'orphan #7: stopped process group 9' in w.log_text()\n",
        "b": "    assert 'job #7 still not reported — restarting anyway' in w.log_text()\n",
    }

    def write(name: str, a: str, b: str) -> tuple[str, ...]:
        text = f"def test_a(w):\n{a}\n\ndef test_b(w):\n{b}"
        (tmp_path / name).write_text(text, encoding="utf-8")
        return (name,)

    def doc(rel: str, orphan: list[str]) -> dict[str, Any]:
        return {
            "cases": [
                {"id": "orphan", "expect": "orphan #<id>: stopped process group <pgid>",
                 "input": {"e2e": [f"{rel}::{n}" for n in orphan]}},
                {"id": "anyway", "expect": "job #<id> still not reported — restarting anyway",
                 "input": {"e2e": [f"{rel}::test_b"]}},
            ]
        }  # fmt: skip

    good = write("test_fake_mz4_good.py", body["a"], body["b"])
    assert _contract_problems(doc(good[0], ["test_a"]), good, tmp_path) == []
    # 항목이 그 글을 읽지 않는 함수를 적었다
    assert _contract_problems(doc(good[0], ["test_a", "test_b"]), good, tmp_path) == [
        "orphan: no worker log assertion in test_fake_mz4_good.py::test_b reads it"
    ]
    assert _contract_problems(doc(good[0], ["test_a", "test_a"]), good, tmp_path) == [
        "orphan: cites a test function twice"
    ]
    # 단언의 글이 바뀌었다 — 어느 항목도 덮지 않는다
    changed = write("test_fake_mz4_changed.py", body["a"].replace("stopped", "killed"), body["b"])
    got = _contract_problems(doc(changed[0], ["test_a"]), changed, tmp_path)
    assert got[0] == "orphan: no worker log assertion in test_fake_mz4_changed.py::test_a reads it"
    assert got[1].startswith(
        "test_fake_mz4_changed.py::test_a asserts ['orphan #7: killed process group 9']: "
        "no entry covers it"
    ), got
    assert len(got) == 2, got
    # 단언을 그 함수에서 뺐다
    gone = write("test_fake_mz4_gone.py", "    pass\n", body["b"])
    assert _contract_problems(doc(gone[0], ["test_a"]), gone, tmp_path) == [
        "orphan: test_fake_mz4_gone.py::test_a holds no worker log assertion"
    ]


def test_rw34_the_scanner_finds_what_a_new_assertion_adds(tmp_path, monkeypatch):
    # 시험의 시험: 새 단언 · 메시지 안의 읽기 · 서버 로그를 가른다
    src = tmp_path / "test_fake_e2e_m5u.py"
    src.write_text(
        "X = 'draining: no new claims'\n"
        "def test_a(w, log, server):\n"
        "    assert 'brand new line' in w.log_text(), w.log_text()\n"
        "    text = log.read_text()\n"
        "    assert f'[rcm worker] #{1}: odd' in text and X not in text\n"
        "    assert 'srv' in server.log_text()\n"
        "    assert 'x' in server.thing(), 'y' in w.log_text()\n"
    )
    monkeypatch.syspath_prepend(str(tmp_path))
    name = src.name
    got = e2e_log_sites((name,), tmp_path)
    assert got == {
        f"{name}:3": [(True, ["brand new line"])],
        f"{name}:5": [(True, ["#", ": odd"]), (False, ["draining: no new claims"])],
    }


def test_rw34_the_template_factor_check():
    t = "#<id> log: <message> — retrying (<n>)"
    assert _factor_of("#", t) and _factor_of(" log: ", t) and _factor_of("retrying", t)
    assert _factor_of("7 log: x — retrying (3", t)  # 자리를 채운 글
    assert not _factor_of("— retrying [1]", t)  # 자리 밖의 글자는 그대로여야 한다
    assert not _factor_of("log - ", t)
    assert _factor_of(" · pool linux", "rcm worker <name> · pool <pool> · lanes <lanes>")
    assert not _factor_of("install the same release", t)  # 자리는 빈칸 있는 글을 안 삼킨다
    assert not _factor_of("Traceback", t)  # 고정 글자를 하나도 못 맞혔다


def test_rw34_the_template_matcher_is_exact_outside_the_slots():
    assert _matches(
        "orphan #<id>: stopped process group <pgid>", "orphan #7: stopped process group 9"
    )
    assert not _matches("orphan #<id>: stopped", "orphan #7: stopped process group 9")
    assert not _matches("#<id> log: <message> — retrying (<n>)", "#7 log: x - retrying (1)")
