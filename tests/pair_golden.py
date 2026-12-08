"""짝지은 워커의 와이어 골든(M13 PR2, RP28 · RP29 · 결정 696).

정본은 짝지은 **Python** 워커가 실제로 하는 일이다. 진짜 `PairServer`(주입 시계) 바로 앞에
`Tap` 을 두고, `rcm worker --config` 를 시나리오마다 돌려 요청을 받아 적는다. 같은 시나리오를
`implementation = "rust"` 로 돌리면 앞단이 `rcmw` 로 exec 하고, 골든과 같아야 한다 — 허용
차이는 등록 본문의 `worker_impl` 하나다.

**한 줄.** 요청 하나를 `method` · `path`(숫자 잡 번호는 `<id>`, 질의는 키만) · 정렬한
`header_names` · 순서를 지킨 `body_keys` · 값을 타입 이름으로 바꾼 `body`(등록 본문의
`worker_impl` 만 값 그대로) · 서버의 `status` · 거절이면 그 `code` · `reason` 으로 바꾼다.
같은 줄은 처음 나온 한 번만 남는다(heartbeat 처럼 되풀이되는 요청이 시간에 따라 몇 번 오든
같은 골든이 되게). 골든 파일 `tests/golden/worker_pair/<시나리오>.jsonl` 의 마지막 줄은
`{"exit": <워커의 종료 코드>}` 다.

**대조**(`compare`)는 둘을 본다. (1) 줄의 집합이 같다. (2) 첫 등록까지의 줄이 같은 순서다
(hello 가 토큰 요청보다 앞이라는 것을 이 순서가 잠근다).

녹화: `./.venv/bin/python tests/pair_golden.py --record` (Python 워커만 쓴다).
"""

from __future__ import annotations

import http.client
import json
import os
import re
import signal
import subprocess
import sys
import threading
import time
from collections.abc import Callable
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
GOLDEN_DIR = ROOT / "tests" / "golden" / "worker_pair"

SCENARIOS = (
    "start",
    "job",
    "partition",
    "fencing_proved",
    "fencing_forged",
    "token_rejected",
    "bad_mac_three",
    "pool_mismatch",
)
#: 앞단이 요청마다 다르게 보내는 머리 — 이름만 본다
VALUE_FREE_HEADERS = {
    "authorization",
    "x-rcm-pair-nonce",
    "x-rcm-worker-session",
    "user-agent",
    "x-rcm-log-offset",
    "x-rcm-tree",
}
DROPPED_HEADERS = {"host", "content-length", "connection", "accept-encoding"}
HEX_RE = re.compile(r"^[0-9a-f]{16,}$")
RESPONSE_KEYS = ("code", "reason")

Script = Callable[["Tap", dict[str, Any]], "tuple[int, dict[str, Any]] | None"]


class Tap:
    """진짜 서버로 그대로 넘기면서 요청을 적는 루프백 중계. `script` 가 답을 만들면 서버에
    보내지 않고 그 답을 준다(위조·증명된 거절). `cut` 이 켜지면 답 없이 연결을 끊는다."""

    def __init__(self) -> None:
        self.target_port = 0
        self.records: list[dict[str, Any]] = []
        self.script: Script | None = None
        self.cut = False
        self.cut_hits = 0
        #: 닿은 차례(method, path, 토큰이 실렸나) — 답을 기다리는 동안 끼는 요청도 순서가 보인다
        self.arrivals: list[tuple[str, str, bool]] = []
        self.lock = threading.Lock()
        tap = self

        class H(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"

            def log_message(self, *a: Any) -> None:
                pass

            def _any(self) -> None:
                n = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(n) if n else b""
                rec: dict[str, Any] = {
                    "method": self.command,
                    "path": self.path,
                    "headers": {k.lower(): v for k, v in self.headers.items()},
                    "body": body,
                    "status": 0,
                    "reply": b"",
                }
                if tap.cut:
                    with tap.lock:
                        tap.cut_hits += 1
                    self.close_connection = True
                    return
                with tap.lock:
                    tap.arrivals.append(
                        (self.command, self.path.split("?")[0], "authorization" in rec["headers"])
                    )
                fake = tap.script(tap, rec) if tap.script else None
                if fake is not None:
                    status, doc = fake
                    data = json.dumps(doc).encode()
                    headers = {"Content-Type": "application/json"}
                else:
                    drop = {"host", "content-length", "connection"}
                    fwd = {k: v for k, v in self.headers.items() if k.lower() not in drop}
                    conn = http.client.HTTPConnection("127.0.0.1", tap.target_port, timeout=30)
                    conn.request(self.command, self.path, body=body or None, headers=fwd)
                    resp = conn.getresponse()
                    data = resp.read()
                    status = resp.status
                    skip = drop | {"transfer-encoding", "date", "server"}
                    headers = {k: v for k, v in resp.getheaders() if k.lower() not in skip}
                    conn.close()
                rec["status"], rec["reply"] = status, data
                with tap.lock:
                    tap.records.append(rec)
                self.send_response(status)
                for k, v in headers.items():
                    self.send_header(k, v)
                self.send_header("Content-Length", str(len(data)))
                self.end_headers()
                try:
                    self.wfile.write(data)
                except OSError:
                    pass

            do_GET = do_POST = do_PUT = do_DELETE = _any

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), H)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def snapshot(self) -> list[dict[str, Any]]:
        with self.lock:
            return list(self.records)

    def count(self, path: str, since: int = 0) -> int:
        return sum(1 for r in self.snapshot()[since:] if r["path"].split("?")[0] == path)

    def close(self) -> None:
        self.httpd.shutdown()
        self.httpd.server_close()


# ── 정규화 ──────────────────────────────────────────────────────────────────────────────────────


def type_name(v: Any) -> str:
    if v is None:
        return "<null>"
    if isinstance(v, bool):
        return "<bool>"
    if isinstance(v, int):
        return "<int>"
    if isinstance(v, float):
        return "<float>"
    if isinstance(v, str):
        return "<str>"
    if isinstance(v, list):
        return "<list>"
    return "<obj>"


def typed(v: Any) -> Any:
    if isinstance(v, dict):
        return {k: typed(x) for k, x in v.items()}
    return type_name(v)


def line_of(rec: dict[str, Any]) -> dict[str, Any]:
    parts = urlsplit(rec["path"])
    path = re.sub(r"/jobs/\d+", "/jobs/<id>", parts.path)
    query = sorted(q.split("=")[0] for q in parts.query.split("&") if q)
    names = sorted(k for k in rec["headers"] if k not in DROPPED_HEADERS)
    line: dict[str, Any] = {
        "method": rec["method"],
        "path": path + (("?" + "&".join(query)) if query else ""),
        "header_names": names,
        "headers": {
            k: rec["headers"][k]
            for k in names
            if k not in VALUE_FREE_HEADERS and k in ("content-type",)
        },
    }
    raw = rec["body"]
    try:
        doc = json.loads(raw) if raw else None
    except ValueError:
        doc = None
    if isinstance(doc, dict):
        line["body_keys"] = list(doc)
        body = typed(doc)
        if "worker_impl" in doc:
            body["worker_impl"] = doc["worker_impl"]
        line["body"] = body
    else:
        line["body"] = "<empty>" if not raw else "<bytes>"
    line["status"] = rec["status"]
    try:
        reply = json.loads(rec["reply"])
    except ValueError:
        reply = None
    if isinstance(reply, dict) and rec["status"] >= 400:
        line["reply"] = {k: reply[k] for k in RESPONSE_KEYS if k in reply}
    return line


def normalize(records: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for rec in records:
        line = line_of(rec)
        key = json.dumps(line, sort_keys=True)
        if key not in seen:
            seen.add(key)
            out.append(line)
    return out


def _until_first_register(lines: list[dict[str, Any]]) -> list[str]:
    ids: list[str] = []
    for line in lines:
        ids.append(f"{line['method']} {line['path']} {line['status']}")
        if line["path"] == "/worker/register":
            break
    return ids


def as_python(lines: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """허용 차이: Rust 만 등록 본문에 싣는 `worker_impl` — 빼고 읽는다."""
    out = []
    for line in lines:
        body = line.get("body")
        if isinstance(body, dict) and "worker_impl" in body:
            line = {
                **line,
                "body": {k: v for k, v in body.items() if k != "worker_impl"},
                "body_keys": [k for k in line["body_keys"] if k != "worker_impl"],
            }
        out.append(line)
    return out


#: 이름 붙은 허용: 「Rust 워커는 M13 PR4 의 도우미 `ssh` 가 들어오기 전까지 POST /worker/ssh 를
#: 보내지 않는다」. Rust 사례에만 쓴다. rcmw 가 보내기 시작하면 `compare` 가 이 이름을 대며
#: 실패하므로 M13 PR4 가 이 상수와 `Stack.rust_skips_ssh` 를 함께 걷는다.
RUST_NO_SSH_OFFER = True
SSH_PATH = "/worker/ssh"


def compare(
    golden: list[dict[str, Any]], actual: list[dict[str, Any]], impl: str = "python"
) -> list[str]:
    """차이 목록 — 비면 같다."""
    problems: list[str] = []
    if impl == "rust" and RUST_NO_SSH_OFFER:
        if any(x.get("path") == SSH_PATH for x in actual):
            problems.append(
                "rcmw now sends POST /worker/ssh — remove RUST_NO_SSH_OFFER (M13 PR4 allowance)"
            )
        golden = [x for x in golden if x.get("path") != SSH_PATH]
    want = {json.dumps(x, sort_keys=True) for x in golden}
    got = {json.dumps(x, sort_keys=True) for x in as_python(actual)}
    for text in sorted(want - got):
        problems.append(f"missing: {text}")
    for text in sorted(got - want):
        problems.append(f"unexpected: {text}")
    if _until_first_register(golden) != _until_first_register(as_python(actual)):
        problems.append(
            f"order before the first registration: {_until_first_register(actual)} "
            f"!= {_until_first_register(golden)}"
        )
    return problems


def golden_path(scenario: str) -> Path:
    return GOLDEN_DIR / f"{scenario}.jsonl"


def read_golden(scenario: str) -> tuple[list[dict[str, Any]], int]:
    rows = [json.loads(x) for x in golden_path(scenario).read_text().splitlines() if x]
    return rows[:-1], int(rows[-1]["exit"])


def dump(lines: list[dict[str, Any]], exit_code: int) -> str:
    rows = [*lines, {"exit": exit_code}]
    return "".join(json.dumps(r, sort_keys=False, ensure_ascii=False) + "\n" for r in rows)


# ── 시나리오 ────────────────────────────────────────────────────────────────────────────────────


def wait(pred: Callable[[], Any], what: str, timeout: float = 40.0) -> Any:
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        got = pred()
        if got:
            return got
        time.sleep(0.05)
    raise AssertionError(f"timed out waiting for {what}")


class Stack:
    """진짜 서버 · `Tap` · 짝지은 토큰. `impl` 은 `python` 또는 `rust`."""

    def __init__(
        self,
        tmp: Path,
        impl: str,
        binary: Path | None,
        *,
        presets: list | None = None,
        **server_kw: Any,
    ):
        from test_pairing_server import PairServer
        from test_server import sh

        self.tmp = tmp
        self.impl = impl
        self.binary = binary
        self.tap = Tap()
        server_kw.setdefault("worker_claim_wait_seconds", 1)
        self.srv = PairServer(
            tmp / "srv",
            presets=presets or [sh("ok", "echo ok"), sh("hold", "sleep 30")],
            public_url=self.tap.url,
            **server_kw,
        )
        self.tap.target_port = self.srv.port
        self.out = self.srv.paired_by_exchange("worker")
        self.procs: list[subprocess.Popen] = []

    def k(self) -> bytes:
        from remote_ci_monitor.core import pairing as cp

        pair_id, _ = cp.parse_pair_secret(self.out["pair_secret"])
        return cp.derive_pair_secret(self.srv.key, pair_id)

    def proved(self, rec: dict[str, Any], status: int, code: str, reason: str = "") -> tuple:
        """이 요청에 대한 MAC 이 맞는 거절 — 워커가 받은 본문 · nonce 로 만든다."""
        from remote_ci_monitor.core import pairing as cp

        path = rec["path"].split("?")[0]
        mac = cp.pair_reject_mac(
            self.k(),
            rec["method"],
            path,
            status,
            code,
            reason,
            rec["headers"].get("x-rcm-pair-nonce", ""),
            cp.body_sha256(rec["body"]),
        )
        doc: dict[str, Any] = {"error": code, "code": code, "pair_reject_mac": mac}
        if reason:
            doc["reason"] = reason
        return status, doc

    def toml(self, data: str = "wd") -> Path:
        cfg = self.tmp / f"worker-{data}.toml"
        cfg.write_text(
            f'server = "{self.tap.url}"\ntoken = "{self.out["token"]}"\n'
            f'pair_secret = "{self.out["pair_secret"]}"\n'
        )
        cfg.chmod(0o600)
        return cfg

    def worker(self, data: str = "wd", impl: str | None = None) -> subprocess.Popen:
        impl = impl or self.impl
        cfg = self.toml(data)
        env = {
            "PATH": os.environ.get("PATH", ""),
            "HOME": str(self.tmp),
            "XDG_CONFIG_HOME": str(self.tmp / "xdg"),
        }
        if impl == "rust":
            env["RCM_WORKER_IMPLEMENTATION"] = "rust"
            env["RCM_WORKER_RUST_BINARY"] = str(self.binary)
        rcm = Path(sys.executable).parent / "rcm"
        proc = subprocess.Popen(
            [str(rcm), "worker", "--config", str(cfg), "--data", str(self.tmp / data)],
            env=env,
            cwd=self.tmp,
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
            text=True,
        )
        self.procs.append(proc)
        return proc

    def rust_skips_ssh(self) -> bool:
        """`RUST_NO_SSH_OFFER` 허용 아래서 Rust 는 SSH 제안을 기다리지 않는다."""
        return self.impl == "rust" and RUST_NO_SSH_OFFER

    def settle(self, since: int = 0) -> None:
        wait(
            lambda: (
                self.tap.count("/worker/capabilities", since) >= 1
                and self.tap.count("/worker/heartbeat", since) >= 1
                and (self.rust_skips_ssh() or self.tap.count("/worker/ssh", since) >= 1)
            ),
            "the first capabilities report, a heartbeat and the ssh offer",
        )

    def stop(self, proc: subprocess.Popen) -> int:
        if proc.poll() is None:
            proc.send_signal(signal.SIGTERM)
        try:
            proc.communicate(timeout=30)
        except subprocess.TimeoutExpired:
            proc.kill()
            proc.communicate(timeout=10)
        return proc.returncode

    def close(self) -> None:
        for p in self.procs:
            if p.poll() is None:
                p.kill()
                p.communicate(timeout=10)
        self.tap.close()
        self.srv.close()


def _start(st: Stack) -> int:
    p = st.worker()
    st.settle()
    return st.stop(p)


def _job(st: Stack) -> int:
    p = st.worker()
    st.settle()
    jid = st.srv.queued_job(preset="ok")
    wait(lambda: st.srv.store.get_job(jid).state == "succeeded", "the job to succeed")
    return st.stop(p)


def _partition(st: Stack) -> int:
    p = st.worker()
    st.settle()
    mark = len(st.tap.snapshot())
    st.tap.cut = True
    wait(lambda: st.tap.cut_hits >= 3, "three refused connections")
    st.tap.cut = False
    wait(lambda: st.tap.count("/pair/hello", mark) >= 1, "the hello after the cut")
    wait(lambda: st.tap.count("/worker/heartbeat", mark) >= 1, "a heartbeat after the cut")
    return st.stop(p)


def _fencing_proved(st: Stack) -> int:
    first = st.worker("wd1")
    st.settle()
    second = st.worker("wd2")
    wait(lambda: first.poll() is not None, "the fenced worker to end", 60)
    code = first.returncode
    st.stop(second)
    return code


def _fencing_forged(st: Stack) -> int:
    p = st.worker()
    st.settle()
    state = {"n": 0}

    def forge(tap: Tap, rec: dict[str, Any]):
        if rec["path"].split("?")[0] == "/worker/heartbeat" and state["n"] < 2:
            state["n"] += 1
            return 409, {"error": "fenced", "code": "session_fenced"}
        return None

    st.tap.script = forge
    wait(lambda: state["n"] >= 2, "two forged fences")
    mark = len(st.tap.snapshot())
    wait(lambda: st.tap.count("/worker/heartbeat", mark) >= 1, "a heartbeat after the forgery")
    alive = p.poll() is None
    code = st.stop(p)
    assert alive, "a forged fence ended the worker"
    return code


def _token_rejected(st: Stack) -> int:
    p = st.worker()
    st.settle()
    st.srv.store.revoke_token(st.out["name"], st.srv.clock())
    wait(lambda: p.poll() is not None, "the worker to end after a proved 401", 60)
    return p.returncode


def _register_refused(st: Stack, status: int, code: str, reason: str, times: int) -> int:
    state = {"n": 0}

    def refuse(tap: Tap, rec: dict[str, Any]):
        if rec["path"] == "/worker/register" and state["n"] < times:
            state["n"] += 1
            return st.proved(rec, status, code, reason)
        return None

    st.tap.script = refuse
    p = st.worker()
    wait(lambda: p.poll() is not None, "the worker to end", 90)
    return p.returncode


def _bad_mac_three(st: Stack) -> int:
    return _register_refused(st, 403, "pair_proof_invalid", "bad_mac", 3)


def _pool_mismatch(st: Stack) -> int:
    return _register_refused(st, 409, "pool_mismatch", "mac2", 1)


DRIVERS: dict[str, Callable[[Stack], int]] = {
    "start": _start,
    "job": _job,
    "partition": _partition,
    "fencing_proved": _fencing_proved,
    "fencing_forged": _fencing_forged,
    "token_rejected": _token_rejected,
    "bad_mac_three": _bad_mac_three,
    "pool_mismatch": _pool_mismatch,
}


def run_scenario(
    scenario: str, tmp: Path, impl: str, binary: Path | None = None
) -> tuple[list[dict[str, Any]], int]:
    tmp.mkdir(parents=True, exist_ok=True)
    st = Stack(tmp, impl, binary)
    try:
        code = DRIVERS[scenario](st)
        lines = normalize(st.tap.snapshot())
    finally:
        st.close()
    return lines, code


def record() -> None:
    import tempfile

    sys.path.insert(0, str(ROOT / "tests"))
    GOLDEN_DIR.mkdir(parents=True, exist_ok=True)
    for scenario in SCENARIOS:
        with tempfile.TemporaryDirectory(prefix="rcm-pg-") as tmp:
            lines, code = run_scenario(scenario, Path(tmp), "python")
        golden_path(scenario).write_text(dump(lines, code))
        print(f"{scenario}: {len(lines)} lines, exit {code}")


if __name__ == "__main__":
    sys.path.insert(0, str(ROOT / "tests"))
    if "--record" in sys.argv:
        record()
    else:
        print(__doc__)
