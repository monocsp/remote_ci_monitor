#!/usr/bin/env bash
# M5z PR1 실기 — docs/m5z-workplan.md §7.1 의 DV48 · DV49 · DV50. 진짜 `rcm serve` · `rcm worker`
# (Python 과 Rust) · `rcm pair` 프로세스를 띄우고 `POST /api/devices/remove` 로 지운다. pytest 가 부르지
# 않는다. 세션 교체(DV51)와 브라우저(DV52)는 P5 의 live lane 이 본다.
#
#   bash scripts/acceptance/m5z_devices_live.sh --list     # 판정 표(ID → 확인하는 것)
#   bash scripts/acceptance/m5z_devices_live.sh            # 전부(약 2분 · Rust 를 처음 빌드하면 더 걸린다)
#   M5Z_PORT=8811 bash scripts/acceptance/m5z_devices_live.sh
#   M5Z_NAME=<새 이름> …   # 시험 폴더 ~/.local/share/rcm-devtest-m5z-<새 이름>
#   M5Z_RCMW=<rcmw 경로> … # 이미 빌드한 같은 판의 rcmw. 없으면 이 체크아웃의 rust/ 를 빌드한다
#
# 지키는 것(.claude/skills/_shared/test-server.md):
#   - 이 체크아웃의 .venv 만 쓴다. 운영(8787 · ~/.config/rcm · ~/.local/share/rcm)은 읽지도 쓰지도 않는다.
#     짝짓는 워커의 설정은 같은 라벨의 서비스가 있는지 launchctl 에 읽기로 한 번 묻고 진짜 홈의 서비스
#     파일 자리를 읽는다(라벨은 이 실행의 무작위 이름, 서비스 파일은 시험 HOME 안에만 쓴다).
#   - 서버를 띄우기 전에 server.toml 을 다시 읽어 port · bind · advertise · data_dir · public_url 과 알림 훅
#     0 · include 0 을 본다. 하나라도 다르면 멈춘다.
#   - 시험 폴더는 새로 만든다. 있는 폴더는 받지 않고 어떤 폴더도 지우지 않는다. 끝나면 경로를 찍는다.
#   - 신호는 이 실행이 띄우고 아직 거두지 않은 자식에게만 보낸다(거두지 않은 자식의 pid 는 다시 쓰이지
#     않는다). 남은 작업 프로세스는 적어 둔 시작 시각이 같을 때만 멈춘다. 이름으로 찾지 않는다.
#   - 비밀(코드 · 토큰 · pair_secret)은 찍지 않는다. 코드는 run/ 의 0600 파일에만 있고, 마지막에 out/ 에
#     비밀이 없는지 본다(OUT-CLEAN).
#
# 짝짓지 않은 워커 둘은 하네스의 중계(루프백의 빈 포트)를 거쳐 시험 서버에 붙는다. 중계는 요청의 시작
# 시각과 서버가 준 상태 코드를 적는다. 「요청은 모두 401」을 워커의 말이 아니라 이 기록으로 본다.
#
# 판정 줄(out/summary.txt): PASS · FAIL · UNKNOWN(모르면 PASS 가 아니다, PLAN.md 「fail-open 금지」).
# 종료 코드: FAIL 하나라도 1, 시작 전 검사에서 멈추면 2, UNKNOWN 이 있으면 3, 모두 PASS 면 0. Ctrl-C 는 130.
set -euo pipefail

ROOT=$(cd "$(dirname "${BASH_SOURCE[0]}")/../.." && pwd)
PY="$ROOT/.venv/bin/python"

steps_table() {
  cat <<'EOF'
DV48-python|DV48|Python 워커에서 sleep 작업이 도는 중에 지운다 → 202 · 작업은 cancelled · 워커 로그에서 작업이 멈춘 줄이 첫 401 보다 앞 · 그 작업의 프로세스 그룹이 비었다
DV48-rust|DV48|같은 것을 Rust 워커로
DV49|DV49|짝지은 Python 워커를 지운다 → 200 · 로그에 the token was revoked 가 있는 문장 · 종료 코드 0
DV50-python|DV50|지운 짝짓지 않은 Python 워커를 60초 동안 본다 → 중계가 적은 요청이 하나 이상이고 모두 401 · 기기 목록에 다시 나타나지 않는다
DV50-rust|DV50|같은 것을 Rust 워커로
CLEANUP|하네스|띄운 프로세스와 작업 프로세스가 모두 사라짐
OUT-CLEAN|하네스|out/ 의 모든 파일에 토큰 · pair_secret · 코드가 0건
EOF
}

case "${1:-}" in
  "") ;;
  --list)
    steps_table
    exit 0
    ;;
  *)
    echo "usage: m5z_devices_live.sh [--list]" >&2
    exit 2
    ;;
esac
[ -x "$PY" ] || {
  echo "m5z_devices_live: no $PY — make the worktree's .venv first" >&2
  exit 2
}

IDS=$(steps_table | cut -d'|' -f1 | tr '\n' ' ')
export IDS ROOT
umask 077
exec "$PY" - <<'PYEOF'
from __future__ import annotations

import http.client
import json
import os
import pwd
import re
import secrets
import shutil
import signal
import socket
import subprocess
import sys
import threading
import time
import tomllib
import urllib.error
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

ROOT = Path(os.environ["ROOT"])
IDS = os.environ["IDS"].split()
RCM = str(ROOT / ".venv" / "bin" / "rcm")
REAL_HOME = Path(pwd.getpwuid(os.getuid()).pw_dir)
PREFIX = "rcm-devtest-m5z-"
PORTS = range(8790, 8900)  # 8787 은 운영, 8788 은 다른 세션의 개발 서버다
ADMIN = "boss"
WATCH_SECONDS = 60  # DV50
HEARTBEAT = 1
OPENER = urllib.request.build_opener(urllib.request.ProxyHandler({}))
CODE_RE = re.compile(r"^pairing code: ([A-Z2-7]{5}-[A-Z2-7]{5})$", re.M)


def die(text: str) -> None:
    print(f"m5z_devices_live: {text}", file=sys.stderr)
    raise SystemExit(2)


def shown(text: object) -> str:
    return str(text).replace(str(REAL_HOME), "<HOME>")


def port_free(port: int) -> bool:
    with socket.socket() as c:
        c.settimeout(1)
        if c.connect_ex(("127.0.0.1", port)) == 0:
            return False
    with socket.socket() as s:
        # 서버와 같은 선택지로 묶어 본다 — 앞 실행이 남긴 TIME_WAIT 는 쓰는 중이 아니다
        s.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
        try:
            s.bind(("127.0.0.1", port))
        except OSError:
            return False
    return True


def pick_port() -> int:
    asked = os.environ.get("M5Z_PORT", "")
    if asked:
        if not asked.isdigit() or int(asked) not in PORTS:
            die(f"M5Z_PORT {asked} is not a test port ({PORTS[0]}-{PORTS[-1]})")
        if not port_free(int(asked)):
            die(f"port {asked} is in use")
        return int(asked)
    for port in PORTS:
        if port_free(port):
            return port
    die("no free test port")
    raise AssertionError


def new_base() -> Path:
    name = os.environ.get("M5Z_NAME") or f"live-{secrets.token_hex(4)}"
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9._-]*", name):
        die(f"M5Z_NAME {name!r} is not a plain folder name")
    base = REAL_HOME / ".local" / "share" / (PREFIX + name)
    if os.path.lexists(base):
        die(f"{shown(base)} exists — pick a new name (this script never reuses or removes a folder)")
    real = Path(os.path.realpath(base))
    if real.is_relative_to("/tmp") or real.is_relative_to("/private/tmp"):
        die("the test folder would be under /tmp")
    base.parent.mkdir(parents=True, exist_ok=True)
    base.mkdir()
    return base


B: Path
OUT: Path
RUN: Path
URL = ""
PORT = 0
CHILDREN: list[tuple[str, subprocess.Popen]] = []
JOB_GROUPS: list[tuple[int, str]] = []  # (pgid, 시작 시각)
JOBS: list[int] = []
SECRETS: list[str] = []
VERDICTS: dict[str, str] = {}
LOCK = threading.Lock()


def log(text: str) -> None:
    line = f"{time.strftime('%H:%M:%S')} {shown(text)}"
    print(line, flush=True)


def verdict(step: str, word: str, text: str) -> None:
    if step in VERDICTS:
        return
    VERDICTS[step] = word
    line = f"{step} {word} {shown(text)}"
    with (OUT / "summary.txt").open("a", encoding="utf-8") as f:
        f.write(line + "\n")
    print(line, flush=True)


class Facts:
    """한 판정의 사실들 — 틀린 것(bad)이 하나라도 있으면 FAIL, 모르는 것(unk)이 있으면 UNKNOWN."""

    def __init__(self) -> None:
        self.bad: list[str] = []
        self.unk: list[str] = []
        self.good: list[str] = []

    def want(self, ok: bool, text: str, seen: object = "") -> None:
        if ok:
            self.good.append(text)
        else:
            self.bad.append(f"not so: {text}" + (f" (saw {seen})" if seen != "" else ""))

    def judge(self, step: str) -> None:
        if self.bad:
            verdict(step, "FAIL", " ; ".join(self.bad))
        elif self.unk or not self.good:
            verdict(step, "UNKNOWN", " ; ".join(self.unk) or "nothing was observed")
        else:
            verdict(step, "PASS", " · ".join(self.good))


# ── 프로세스 ─────────────────────────────────────────────────────────────────


def env_of(role: str, **extra: str) -> dict[str, str]:
    """역할마다 시험 폴더 안의 HOME · XDG. 셸의 RCM_* 는 버린다."""
    home = B / "home" / role
    env = {k: v for k, v in os.environ.items() if not k.startswith(("RCM_", "XDG_", "M5Z_"))}
    env["HOME"] = str(home)
    for var, part in (("CONFIG", "config"), ("DATA", "data"), ("STATE", "state"), ("CACHE", "cache")):
        folder = home / "xdg" / part
        folder.mkdir(parents=True, exist_ok=True)
        env[f"XDG_{var}_HOME"] = str(folder)
    return env | extra


def spawn(name: str, role: str, argv: list[str], out: Path, **extra: str) -> subprocess.Popen:
    with out.open("ab") as f:
        p = subprocess.Popen(
            argv,
            env=env_of(role, **extra),
            cwd=B,
            stdin=subprocess.DEVNULL,
            stdout=f,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
    CHILDREN.append((name, p))
    return p


def run(role: str, argv: list[str], *, stdin: str = "", timeout: float = 60, cwd: Path | None = None, **extra: str):
    return subprocess.run(
        argv,
        env=env_of(role, **extra),
        cwd=cwd or B,
        input=stdin,
        capture_output=True,
        text=True,
        timeout=timeout,
        check=False,
    )


def ps_start(pid: int) -> str:
    got = subprocess.run(
        ["ps", "-o", "lstart=", "-p", str(pid)],
        capture_output=True,
        text=True,
        env={**os.environ, "LC_ALL": "C", "TZ": "UTC"},
        check=False,
    )
    return got.stdout.strip()


def group_members(pgid: int) -> list[int] | None:
    """그룹에 남은 산 프로세스(좀비 제외). ps 를 못 읽으면 None(모름)."""
    got = subprocess.run(
        ["ps", "-A", "-o", "pid=,pgid=,stat="], capture_output=True, text=True, check=False
    )
    if got.returncode != 0 or not got.stdout:
        return None
    rows = [line.split() for line in got.stdout.splitlines()]
    return [int(r[0]) for r in rows if len(r) == 3 and r[1] == str(pgid) and r[2][0] != "Z"]


def stop_all() -> None:
    for sig, seconds in ((signal.SIGTERM, 20), (signal.SIGKILL, 5)):
        for _name, p in reversed(CHILDREN):
            if p.poll() is None:
                p.send_signal(sig)
        until = time.monotonic() + seconds
        while time.monotonic() < until and any(p.poll() is None for _n, p in CHILDREN):
            time.sleep(0.2)
    for pgid, start in JOB_GROUPS:
        if start and ps_start(pgid) == start:  # 같은 프로세스일 때만
            try:
                os.killpg(pgid, signal.SIGKILL)
            except ProcessLookupError:
                pass


def wait_for(what, seconds: float, step: float = 0.2):
    """참인 값이 나올 때까지 본다. 안 나오면 마지막 값(거짓)을 준다."""
    until = time.monotonic() + seconds
    while True:
        got = what()
        if got or time.monotonic() >= until:
            return got
        time.sleep(step)


# ── 서버에 묻기 ──────────────────────────────────────────────────────────────


def call(method: str, path: str, token: str, body: object = None) -> tuple[int, dict]:
    data = None if body is None else json.dumps(body).encode()
    req = urllib.request.Request(URL + path, data=data, method=method)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    if data is not None:
        req.add_header("Content-Type", "application/json")
    try:
        with OPENER.open(req, timeout=15) as r:
            return r.status, json.loads(r.read() or b"{}")
    except urllib.error.HTTPError as e:
        raw = e.read()
        try:
            return e.code, json.loads(raw)
        except ValueError:
            return e.code, {}
    except (OSError, ValueError, http.client.HTTPException):
        return 0, {}


def device(token: str, name: str) -> tuple[bool, dict | None]:
    """(읽었나, 그 기기의 줄). 못 읽은 것을 「없다」로 읽지 않는다."""
    status, doc = call("GET", "/api/devices", token)
    if status != 200 or not isinstance(doc.get("devices"), list):
        return False, None
    return True, next((d for d in doc["devices"] if d.get("name") == name), None)


def gone(token: str, name: str) -> bool:
    read, row = device(token, name)
    return read and row is None


def remove(token: str, row: dict) -> tuple[int, dict]:
    jobs = [j["id"] for j in (*row["jobs"], *row["targeted"])]
    body = {"name": row["name"], "connected_at": row["connected_at"], "jobs": jobs}
    return call("POST", "/api/devices/remove", token, body)


def new_token(name: str, *flags: str) -> str:
    conf = str(B / "server.toml")
    got = run("server", [RCM, "token", "--config", conf, "add", name, *flags])
    lines = got.stdout.split()
    if got.returncode != 0 or not lines:
        raise RuntimeError(f"no token for {name} (exit {got.returncode})")
    SECRETS.append(lines[-1])
    return lines[-1]


# ── 중계 ─────────────────────────────────────────────────────────────────────


class Relay:
    """워커와 시험 서버 사이. 요청마다 (시작 시각, 메서드, 경로, 서버의 상태 코드)를 적는다."""

    def __init__(self, tag: str) -> None:
        self.rows: list[tuple[float, str, str, int]] = []
        self.file = OUT / f"relay-{tag}.tsv"
        relay = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *_a) -> None: ...

            def _pass(self) -> None:
                began = time.monotonic()
                size = int(self.headers.get("Content-Length") or 0)
                body = self.rfile.read(size) if size else None
                skip = ("host", "connection")
                head = {k: v for k, v in self.headers.items() if k.lower() not in skip}
                conn = http.client.HTTPConnection("127.0.0.1", PORT, timeout=60)
                status = 0
                try:
                    conn.request(self.command, self.path, body=body, headers=head)
                    resp = conn.getresponse()
                    data, status = resp.read(), resp.status
                    self.send_response_only(status)
                    for k, v in resp.getheaders():
                        if k.lower() not in ("connection", "content-length", "transfer-encoding"):
                            self.send_header(k, v)
                    if status != 204:
                        self.send_header("Content-Length", str(len(data)))
                    self.send_header("Connection", "close")
                    self.end_headers()
                    self.wfile.write(data)
                except (OSError, http.client.HTTPException):
                    pass  # 연결을 그냥 닫는다 — 워커는 연결 실패로 본다
                finally:
                    conn.close()
                    relay.note(began, self.command, self.path.split("?")[0], status)

            do_GET = do_POST = do_PUT = do_DELETE = _pass

        self.httpd = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.httpd.daemon_threads = True
        self.url = f"http://127.0.0.1:{self.httpd.server_address[1]}"
        threading.Thread(target=self.httpd.serve_forever, daemon=True).start()

    def note(self, began: float, method: str, path: str, status: int) -> None:
        with LOCK:
            self.rows.append((began, method, path, status))
            with self.file.open("a", encoding="utf-8") as f:
                f.write(f"{began - T0:.3f}\t{method}\t{path}\t{status}\n")

    def since(self, at: float) -> list[tuple[float, str, str, int]]:
        with LOCK:
            return [r for r in self.rows if r[0] >= at]


# ── 시험 서버 ────────────────────────────────────────────────────────────────


def write_server_toml() -> Path:
    data = B / "srv"
    data.mkdir()
    text = f"""[server]
bind = "127.0.0.1"
port = {PORT}
data_dir = "{data}"
advertise = false
public_url = "{URL}"
lanes = 0
admission = "always"
grace_seconds = 3
worker_heartbeat_seconds = {HEARTBEAT}
worker_timeout_seconds = 30
worker_claim_wait_seconds = 2
"""
    for tag in ("python", "rust"):
        pidfile = B / "run" / f"job-{tag}.pid"
        text += f"""
[[presets]]
name = "sleep-{tag}"
description = "Fake preset: writes its process id and group and sleeps"
pool = "m5z-{tag}"
argv = ["sh", "-c", "ps -o pid=,pgid= -p $$ > '{pidfile}.new' && mv '{pidfile}.new' '{pidfile}'; echo ::rcm::step::sleep; sleep 300"]
timeout_seconds = 600
"""
    conf = B / "server.toml"
    conf.write_text(text, encoding="utf-8")
    with conf.open("rb") as f:
        doc = tomllib.load(f)
    s = doc["server"]
    want = {"bind": "127.0.0.1", "port": PORT, "data_dir": str(data), "advertise": False, "public_url": URL}
    for key, value in want.items():
        if type(s.get(key)) is not type(value) or s[key] != value:
            die(f"server.toml {key} is {s.get(key)!r}, not {value!r}")
    if s["port"] not in PORTS or not data.is_relative_to(B):
        die("server.toml does not hold the test port and folder")
    if doc.get("notify") or doc.get("include"):
        die("server.toml has a notify hook or an include")
    return conf


def worker_toml(tag: str, url: str, token: str, rcmw: Path | None) -> Path:
    conf = B / f"worker-{tag}.toml"
    text = f'server = "{url}"\npool = "m5z-{tag}"\nlanes = 1\n'
    text += f'data_dir = "{B / f"worker-{tag}"}"\ntoken = "{token}"\n'
    if rcmw is not None:
        text += f'implementation = "rust"\nrust_binary = "{rcmw}"\n'
    conf.write_text(text, encoding="utf-8")
    return conf


def build_rcmw() -> Path | None:
    """같은 판의 rcmw 를 시험 폴더에 둔다. 만들 수 없으면 None — Rust 행은 UNKNOWN 이다."""
    asked = os.environ.get("M5Z_RCMW", "")
    if asked:
        src = Path(asked)
    else:
        cargo = shutil.which("cargo") or str(REAL_HOME / ".cargo" / "bin" / "cargo")
        if not os.access(cargo, os.X_OK):
            log("no cargo — the Rust rows stay UNKNOWN")
            return None
        log("cargo build --release --locked (rust/)")
        with (OUT / "cargo-build.log").open("wb") as f:
            path = f"{Path(cargo).parent}{os.pathsep}{os.environ.get('PATH', '')}"
            done = subprocess.run(
                [cargo, "build", "--release", "--locked", "-p", "rcmw"],
                cwd=ROOT / "rust",
                env={**os.environ, "PATH": path},
                stdout=f,
                stderr=subprocess.STDOUT,
                check=False,
            )
        if done.returncode != 0:
            log("the Rust build failed (out/cargo-build.log)")
            return None
        src = ROOT / "rust" / "target" / "release" / "rcmw"
    if not src.is_file():
        log(f"no rcmw at {src}")
        return None
    (B / "bin").mkdir()
    return Path(shutil.copy(src, B / "bin" / "rcmw"))


# ── DV48 · DV50 ──────────────────────────────────────────────────────────────


class Unpaired:
    """짝짓지 않은 워커 하나 — 작업을 맡기고, 지우고, 그 뒤를 본다."""

    def __init__(self, tag: str, admin: str, client: str, rcmw: Path | None) -> None:
        self.tag, self.admin, self.client = tag, admin, client
        self.name = f"w-{tag}"
        self.relay = Relay(tag)
        self.log_file = OUT / f"worker-{tag}.log"
        conf = worker_toml(tag, self.relay.url, new_token(self.name, "--worker"), rcmw)
        self.proc = spawn(self.name, self.name, [RCM, "worker", "--config", str(conf)], self.log_file)
        self.gone_at = 0.0
        self.reads = self.misses = 0
        self.back = False
        self.watcher: threading.Thread | None = None

    def watch(self) -> None:
        """지운 때부터 60초 — 기기마다 따로 본다. 차례로 보면 뒤 기기의 시간이 앞 기기에 먹힌다."""
        while time.monotonic() < self.gone_at + WATCH_SECONDS:
            read, row = device(self.admin, self.name)
            self.reads += read
            self.misses += not read
            self.back = self.back or row is not None
            time.sleep(1)

    def job_process(self) -> tuple[int, int] | None:
        try:
            pid, pgid = (RUN / f"job-{self.tag}.pid").read_text().split()
        except (OSError, ValueError):
            return None
        return int(pid), int(pgid)

    def dv48(self) -> None:
        step, f = f"DV48-{self.tag}", Facts()
        try:
            self._dv48(f)
        except (OSError, RuntimeError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as e:
            f.unk.append(f"the step stopped: {type(e).__name__}: {e}")
        f.judge(step)

    def _dv48(self, f: Facts) -> None:
        row = wait_for(lambda: (device(self.admin, self.name)[1] or {}).get("state") == "idle", 40)
        if not row:
            f.unk.append(f"the worker did not register (out/{self.log_file.name})")
            return
        got = run(
            "client",
            [RCM, "run", f"sleep-{self.tag}", "--by", "acceptance", "--no-wait", "--no-join"],
            cwd=B / "tree",
            RCM_SERVER=URL,
            RCM_TOKEN=self.client,
        )
        if got.returncode != 0:
            f.unk.append(f"the submission exited {got.returncode}: {got.stderr.strip()[-200:]}")
            return
        job = int(json.loads(got.stdout.strip().splitlines()[-1])["job_id"])
        JOBS.append(job)
        ids = wait_for(self.job_process, 30)
        if not ids:
            f.unk.append(f"job #{job} wrote no process id within 30 s")
            return
        pid, pgid = ids
        JOB_GROUPS.append((pgid, ps_start(pgid)))
        alive = group_members(pgid)
        if not alive or pid not in alive:
            f.unk.append(f"process {pid} of job #{job} was not seen running before the removal")
            return
        _read, row = device(self.admin, self.name)
        f.want(bool(row) and row["state"] == "busy", "the list shows the worker busy", row and row["state"])
        f.want(bool(row) and [j["id"] for j in row["jobs"]] == [job], f"with job #{job}")
        if not row:
            return
        began = time.monotonic()
        status, doc = remove(self.admin, row)
        f.want((status, doc.get("cancelling")) == (202, [job]), "the removal answers 202 cancelling it", status)
        if not wait_for(lambda: gone(self.admin, self.name), 60):
            f.bad.append("the device was still in the list after 60 s")
            return
        self.gone_at = time.monotonic()
        self.watcher = threading.Thread(target=self.watch, daemon=True)
        self.watcher.start()
        f.good.append(f"gone after {self.gone_at - began:.1f} s")
        left = group_members(pgid)
        if left is None:
            f.unk.append("ps could not be read")
        else:
            f.want(left == [], "no process of the job's group is left", left)
        _s, doc = call("GET", f"/jobs/{job}", self.admin)
        doc = doc.get("job", doc)
        ended = (doc.get("state"), doc.get("cancelled_by"))
        f.want(ended == ("cancelled", ADMIN), f"job #{job} is cancelled by {ADMIN}", ended)
        # 첫 401 — 중계의 기록으로 때를, 워커 로그로 순서를 본다
        first = wait_for(lambda: next((r for r in self.relay.since(0) if r[3] == 401), None), 30)
        if not first:
            f.unk.append("the worker got no 401 within 30 s")
            return
        refused = re.compile(r"lane \d+: claim: |heartbeat: server unreachable")
        stopped = re.compile(rf"lane \d+: #{job} cancelled in ")

        def lines_of(pattern: re.Pattern) -> int | None:
            text = self.log_file.read_text(encoding="utf-8", errors="replace").splitlines()
            return next((i for i, line in enumerate(text, 1) if pattern.search(line)), None)

        at401 = wait_for(lambda: lines_of(refused), 30)
        at_stop = lines_of(stopped)
        if not at401:
            f.unk.append("the worker log has no line about the 401")
            return
        f.want(
            at_stop is not None and at_stop < at401,
            f"the log says the job stopped (line {at_stop}) before the first 401 (line {at401})",
        )
        finish = [r for r in self.relay.since(0) if r[2].endswith("/finish") and r[3] == 200]
        f.want(bool(finish) and finish[0][0] < first[0], "the finish report was taken before the first 401")

    def dv50(self) -> None:
        step, f = f"DV50-{self.tag}", Facts()
        if self.watcher is None:
            f.unk.append("the worker was not removed")
            f.judge(step)
            return
        self.watcher.join()
        rows = self.relay.since(self.gone_at)
        other = sorted({r[3] for r in rows if r[3] != 401})
        f.want(not self.back, f"not in the list in {self.reads} reads over {WATCH_SECONDS} s")
        if self.misses or self.reads < WATCH_SECONDS // 2:
            f.unk.append(f"the list was read {self.reads} times and {self.misses} reads failed")
        if rows:
            f.want(not other, f"{len(rows)} requests after the removal, all 401", other)
        else:
            f.unk.append("the worker sent no request after the removal")
        alive = self.proc.poll() is None
        f.good.append("the worker process " + ("still runs" if alive else f"ended {self.proc.poll()}"))
        f.judge(step)


# ── DV49 ─────────────────────────────────────────────────────────────────────


def dv49(admin: str) -> None:
    f = Facts()
    try:
        _dv49(admin, f)
    except (OSError, RuntimeError, KeyError, TypeError, ValueError, subprocess.SubprocessError) as e:
        f.unk.append(f"the step stopped: {type(e).__name__}: {e}")
    f.judge("DV49")


def _dv49(admin: str, f: Facts) -> None:
    name, screen = "w-paired", RUN / "pair.screen"
    argv = [RCM, "--no-follow", "pair", "--worker", "--name", name, "--ttl", "5"]
    spawn("pair", "admin", argv, screen, RCM_SERVER=URL, RCM_TOKEN=admin)
    code = wait_for(lambda: CODE_RE.search(screen.read_text(encoding="utf-8")), 30)
    if not code:
        f.unk.append("the pairing window printed no code")
        return
    SECRETS.extend([code.group(1), code.group(1).replace("-", "")])
    conf = B / "home" / name / "worker.toml"
    conf.parent.mkdir(parents=True, exist_ok=True)
    label = f"com.example.rcm-m5z-live-{secrets.token_hex(4)}"
    argv = [RCM, "setup", "--role", "worker", "--pair", "--server", URL, "--lanes", "1"]
    argv += ["--label", label, "--yes", "--config", str(conf)]
    got = run(name, argv, stdin=code.group(1) + "\n", timeout=90)
    (OUT / "paired-setup.err").write_text(got.stderr, encoding="utf-8")
    if got.returncode != 0:
        f.unk.append(f"the pairing exited {got.returncode} (out/paired-setup.err)")
        return
    with conf.open("rb") as fh:
        doc = tomllib.load(fh)
    SECRETS.append(doc["token"])
    SECRETS.extend([doc["pair_secret"], doc["pair_secret"].split(":")[1]])
    log_file = OUT / "worker-paired.log"
    proc = spawn(name, name, [RCM, "worker", "--config", str(conf)], log_file)
    if not wait_for(lambda: (device(admin, name)[1] or {}).get("state") == "idle", 40):
        f.unk.append("the paired worker did not register (out/worker-paired.log)")
        return
    _read, row = device(admin, name)
    if row is None or row["paired"] is not True:
        f.unk.append("the list does not show a paired worker")
        return
    status, doc = remove(admin, row)
    f.want((status, doc.get("state")) == (200, "removed"), "an idle worker is removed at once (200)", status)
    wait_for(lambda: proc.poll() is not None, 60)
    f.want(proc.poll() == 0, "the worker ended with exit 0", proc.poll())
    text = log_file.read_text(encoding="utf-8", errors="replace")
    f.want("the token was revoked" in text, "its log says the token was revoked")
    f.want(gone(admin, name), "not in the list")


# ── 끝 ───────────────────────────────────────────────────────────────────────


def cleanup_verdict() -> None:
    left = [name for name, p in CHILDREN if p.poll() is None]
    groups = [(pgid, group_members(pgid)) for pgid, _start in JOB_GROUPS]
    if any(members is None for _p, members in groups):
        verdict("CLEANUP", "UNKNOWN", "ps could not be read")
    elif left or any(members for _p, members in groups):
        verdict("CLEANUP", "FAIL", f"still running: {left} · job groups {groups}")
    else:
        verdict("CLEANUP", "PASS", f"{len(CHILDREN)} processes and {len(groups)} job groups are gone")


def scan_verdict() -> None:
    files = [p for p in sorted(OUT.rglob("*")) if p.is_file()]
    words = [s.encode() for s in SECRETS if s]
    hits = [p.name for p in files if any(w in p.read_bytes() for w in words)]
    if not words:
        verdict("OUT-CLEAN", "UNKNOWN", "no secret was made, so nothing could be looked for")
    elif hits:
        verdict("OUT-CLEAN", "FAIL", f"a secret is in {hits}")
    else:
        verdict("OUT-CLEAN", "PASS", f"{len(files)} files in out/, {len(words)} secrets, 0 hits")


def main() -> None:
    conf = write_server_toml()
    (B / "tree").mkdir()
    (B / "tree" / "readme.txt").write_text("m5z live\n", encoding="utf-8")
    version = run("server", [RCM, "--version"]).stdout.strip()
    log(f"base {B} · server {PORT} · {version} · {os.uname().sysname} {os.uname().release}")
    rcmw = build_rcmw()
    spawn("server", "server", [RCM, "serve", "--config", str(conf)], OUT / "server.log")
    if not wait_for(lambda: call("GET", "/api/health", "")[0] == 200, 30):
        log("the test server did not come up (out/server.log)")
        return
    admin, client = new_token(ADMIN, "--admin"), new_token("desk")
    workers = [Unpaired("python", admin, client, None)]
    if rcmw is not None:
        workers.append(Unpaired("rust", admin, client, rcmw))
    for w in workers:
        w.dv48()
    dv49(admin)
    for w in workers:
        w.dv50()
    rows = []
    for job in JOBS:
        _s, doc = call("GET", f"/jobs/{job}", admin)
        doc = doc.get("job", doc)
        keys = ("id", "preset", "state", "worker", "cancelled_by", "started_at", "finished_at")
        rows.append({k: doc.get(k) for k in keys})
    (OUT / "jobs.json").write_text(json.dumps(rows, indent=1) + "\n", encoding="utf-8")


def on_signal(_sig, _frame) -> None:
    raise KeyboardInterrupt


PORT = pick_port()
URL = f"http://127.0.0.1:{PORT}"
B = new_base()
OUT, RUN = B / "out", B / "run"
OUT.mkdir()
RUN.mkdir()
T0 = time.monotonic()
signal.signal(signal.SIGTERM, on_signal)
signal.signal(signal.SIGINT, on_signal)
code = None
try:
    main()
except KeyboardInterrupt:
    code = 130
except SystemExit as e:
    code = e.code if isinstance(e.code, int) else 2
except Exception as e:  # 하네스의 실패는 PASS 가 아니다 — 남은 ID 가 UNKNOWN 이 된다
    log(f"the script stopped: {type(e).__name__}: {e}")
finally:
    signal.signal(signal.SIGTERM, signal.SIG_IGN)
    signal.signal(signal.SIGINT, signal.SIG_IGN)
    stop_all()
    if code is None:
        cleanup_verdict()
        scan_verdict()
        for step in IDS:
            verdict(step, "UNKNOWN", "not reached")
    print(f"m5z_devices_live: the test folder is kept: {shown(B)} — remove it by that path", file=sys.stderr)
if code is None:
    words = set(VERDICTS.values())
    code = 1 if "FAIL" in words else 3 if "UNKNOWN" in words else 0
    log(f"done · exit {code} · results in <base>/out/summary.txt")
sys.exit(code)
PYEOF
