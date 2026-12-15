#!/usr/bin/env python3
"""M8 PR5 실기 — 코디네이터 올리기를 진짜 서버 · 진짜 워커 · 진짜 `rcm run` 으로 돌린다.

pytest 가 부르지 않는다. 시험 서버만 쓴다(.claude/skills/_shared/test-server.md): 이 체크아웃의
`.venv/bin/rcm`, 8790~8899 의 빈 포트, `~/.local/share/rcm-devtest-m8-<이름>` 의 새 폴더. 운영
(8787 · ~/.config/rcm · ~/.local/share/rcm · launchd com.remote-ci-monitor.*)은 건드리지 않는다.
서비스 관리자는 부르지 않는다 — 올리기가 「내리기 · 띄우기」 를 청하면 이 하네스가 그 시험 서버
프로세스를 멈추고 다시 띄운다. 신호는 이 하네스가 띄운 프로세스(기록한 pid 와 시작 시각이 같은
것)에게만 보낸다.

  python3 scripts/acceptance/m8_live.py --list
  python3 scripts/acceptance/m8_live.py [--port 8791] [--name <새 이름>]

판정 줄(out/summary.txt): PASS · FAIL · UNKNOWN(모르면 PASS 가 아니다). 종료 코드: FAIL 하나라도 1,
시작 전 검사에서 멈추면 2, UNKNOWN 이 있으면 3, 모두 PASS 면 0.

이 하네스가 보는 행은 IN53 · IN54 · IN61 이다. IN49(macOS arm64 의 Rust 서브가 새 판을 따라간다)와
IN133(방화벽을 켠 Mac 에서 운영체제 창의 수)은 실물 기기가 필요해 오너 몫이다 — UNKNOWN 으로 남긴다.
"""

from __future__ import annotations

import argparse
import io
import json
import os
import signal
import socket
import subprocess
import sys
import threading
import time
import urllib.request
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
RCM = ROOT / ".venv" / "bin" / "rcm"
PY = ROOT / ".venv" / "bin" / "python"
PORT_LO, PORT_HI, FORBIDDEN_PORTS = 8790, 8899, (8787, 8788)
OLD, NEW = "1.0.0", "2.0.0"
LABEL = "com.example.rcm-m8-live"

ROWS = (
    (
        "IN53",
        "도는 잡과 기다리는 잡을 두고 올린다 → 도는 잡이 끝나기 전에는 서버 pid 가 그대로, lost 0",
    ),
    ("IN54", "되돌릴 수 없는 잡이 도는 동안 올린다 → 그 잡 밑에서 재시작하지 않고 홀드가 그대로"),
    ("IN61", "올리는 동안 Python 서브가 잡을 돌린다 → 그 잡이 자기 결과로 끝난다"),
    (
        "IN49",
        "(오너 실기) macOS arm64 Rust 서브가 새 판 줄 뒤에 rust 로 코디네이터와 같은 판이 된다",
    ),
    (
        "IN133",
        "(오너 실기) 방화벽을 켠 Mac 의 메인 설치 — 다른 컴퓨터에서 /api/health 가 답한다",
    ),
)

SERVER_TOML = """\
[server]
bind = "127.0.0.1"
port = {port}
data_dir = "{data}"
advertise = false
lanes = 1
worker_timeout_seconds = 10
worker_heartbeat_seconds = 1
disconnect_grace_seconds = 90

[[presets]]
name = "slow"
pool = "linux"
argv = ["sh", "-c", "echo ::rcm::step::work; sleep {slow}; echo ok"]
timeout_seconds = 120

[[presets]]
name = "quick"
pool = "linux"
argv = ["sh", "-c", "echo ::rcm::step::work; echo ok"]
timeout_seconds = 60

[[presets]]
name = "irrev"
pool = "linux"
concurrency_group = "store"
irreversible = true
argv = ["sh", "-c", "echo ::rcm::step::work; sleep {slow}; echo ok"]
timeout_seconds = 120
"""


def die(message: str) -> None:
    print(f"m8_live: {message}", file=sys.stderr)
    raise SystemExit(2)


class Harness:
    def __init__(self, port: int, name: str) -> None:
        if not (PORT_LO <= port <= PORT_HI) or port in FORBIDDEN_PORTS:
            die(f"port {port} is not a test port (8790-8899, never 8787 or 8788)")
        with socket.socket() as probe:
            if probe.connect_ex(("127.0.0.1", port)) == 0:
                die(f"port {port} already answers")
        if not RCM.exists():
            die(f"{RCM} is missing — run inside a worktree with its own .venv")
        self.port = port
        self.url = f"http://127.0.0.1:{port}"
        self.dir = Path.home() / ".local" / "share" / f"rcm-devtest-m8-{name}"
        if self.dir.exists():
            die(f"{self.dir} exists — pick a new --name (this script never deletes a folder)")
        self.home = self.dir / "home"
        self.data = self.dir / "server-data"
        self.out = self.dir / "out"
        for folder in (self.home, self.out):
            folder.mkdir(parents=True)
        os.chmod(self.dir, 0o700)
        self.config = self.dir / "server.toml"
        self.env = {
            k: v
            for k, v in os.environ.items()
            if not k.startswith("RCM_") and k not in ("XDG_CONFIG_HOME", "XDG_STATE_HOME")
        }
        self.env.update(HOME=str(self.home), PYTHONUNBUFFERED="1", GIT_TERMINAL_PROMPT="0")
        self.children: list[tuple[subprocess.Popen, str]] = []
        self.server: subprocess.Popen | None = None
        self.lines: list[tuple[str, str, str]] = []

    # ── 프로세스 ──
    def lstart(self, pid: int) -> str:
        done = subprocess.run(
            ["ps", "-o", "lstart=", "-p", str(pid)],
            capture_output=True,
            text=True,
            env={"LC_ALL": "C", "TZ": "UTC", "PATH": "/bin:/usr/bin"},
        )
        return done.stdout.strip()

    def spawn(self, argv: list[str], log: str, extra: dict[str, str] | None = None):
        out = (self.dir / log).open("ab")
        proc = subprocess.Popen(
            argv,
            env={**self.env, **(extra or {})},
            stdout=out,
            stderr=subprocess.STDOUT,
            start_new_session=True,
        )
        self.children.append((proc, self.lstart(proc.pid)))
        return proc

    def rcm(self, *args: str, extra: dict[str, str] | None = None) -> subprocess.CompletedProcess:
        return subprocess.run(
            [str(RCM), *args],
            env={**self.env, **(extra or {})},
            capture_output=True,
            text=True,
            timeout=120,
        )

    def token(self, name: str, *flags: str) -> str:
        done = self.rcm("token", "--config", str(self.config), "add", name, *flags)
        if done.returncode != 0:
            die(f"rcm token add {name} failed")
        return done.stdout.strip().splitlines()[0]

    def get(self, path: str, token: str | None = None):
        request = urllib.request.Request(self.url + path)
        if token:
            request.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(request, timeout=5) as resp:
            return json.loads(resp.read())

    def wait(self, check, seconds: float, what: str):
        end = time.monotonic() + seconds
        while time.monotonic() < end:
            try:
                got = check()
            except OSError:
                got = None
            if got:
                return got
            time.sleep(0.3)
        raise TimeoutError(what)

    def start_server(self) -> None:
        self.server = self.spawn([str(RCM), "serve", "--config", str(self.config)], "server.log")
        self.wait(lambda: self.get("/api/health"), 30, "the test server to answer")

    def stop_server(self) -> None:
        proc = self.server
        if proc is not None and proc.poll() is None:
            os.kill(proc.pid, signal.SIGTERM)
            try:
                proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                os.killpg(proc.pid, signal.SIGKILL)
                proc.wait(timeout=10)

    def cleanup(self) -> int:
        left = 0
        for proc, started in self.children:
            if proc.poll() is None and self.lstart(proc.pid) == started:  # 띄운 그 프로세스만
                try:
                    os.killpg(proc.pid, signal.SIGTERM)
                    proc.wait(timeout=10)
                except (ProcessLookupError, subprocess.TimeoutExpired):
                    with_kill = proc.poll() is None
                    if with_kill:
                        os.killpg(proc.pid, signal.SIGKILL)
                        proc.wait(timeout=10)
            left += proc.poll() is None
        return left

    def say(self, row: str, verdict: str, text: str) -> None:
        self.lines.append((row, verdict, text))
        print(f"{verdict} {row} {text}", flush=True)

    # ── 시험판 설치 자리: 진짜 installer 모듈이 올린다, 서비스 관리자만 이 하네스다 ──
    def build_root(self) -> None:
        from remote_ci_monitor import install
        from remote_ci_monitor.core import install as ci
        from remote_ci_monitor.core import setup as core_setup

        root = self.home / ".local" / "share" / ci.ROOT_NAME
        root.mkdir(parents=True)
        os.chmod(root, 0o700)
        for version in (OLD, NEW):
            venv = root / "versions" / version / "venv"
            (venv / "bin").mkdir(parents=True)
            (venv / "pyvenv.cfg").write_text("home = /usr/bin\n")
            (venv / "VERSION").write_text(version)
            wrapper = venv / "bin" / "rcm"
            wrapper.write_text(f'#!/bin/sh\nexec "{RCM}" "$@"\n')
            wrapper.chmod(0o755)
            (root / "versions" / version / "bin").symlink_to(Path("venv") / "bin")
            (root / "versions" / version / ci.OK_NAME).write_text(version + "\n")
        install.point_current(root, OLD)
        manager = core_setup.manager_of(sys.platform) or core_setup.LAUNCHD
        log = self.dir / "service.log"
        data = (
            core_setup.server_plist if manager == core_setup.LAUNCHD else core_setup.server_unit
        )(
            rcm=root / "current" / "bin" / "rcm",
            config=self.config,
            home=self.home,
            label=LABEL,
            log=log,
            path=self.env.get("PATH", "/usr/bin:/bin"),
        )
        service = core_setup.install_path(LABEL, manager, self.home)
        service.parent.mkdir(parents=True, exist_ok=True)
        service.write_bytes(data)
        marker = ci.Marker(root=str(root), role="coordinator", label=LABEL, versions=[OLD, NEW])
        marker.add_file(self.config, "config")
        marker.add_file(service, "service")
        install.write_marker(root, marker)
        self.root, self.manager, self.install, self.ci = root, manager, install, ci

    def upgrade(self) -> tuple[int, str]:
        """새 판(NEW)의 줄을 실행한 것과 같다 — 내리기 · 띄우기만 시험 서버 프로세스를 다룬다."""
        install = self.install
        harness = self
        sink = io.StringIO()

        def run(argv):
            words = list(argv)
            if "bootout" in words or (words[:2] == ["systemctl", "--user"] and "stop" in words):
                harness.stop_server()
            elif "bootstrap" in words or (
                words[:2] == ["systemctl", "--user"] and "restart" in words
            ):
                harness.start_server()
            elif words[:2] == ["launchctl", "print"]:
                return 113, "Could not find service"
            return 0, ""

        install.SYSTEM = install.System(
            run=run,
            home=lambda: self.home,
            uid=os.getuid,
            scan=lambda: install.rcm_setup.scan_services([self.home], {}),
        )

        def health(config: Path) -> str | None:
            try:
                self.get("/api/health")
            except OSError:
                return None
            return os.path.basename(os.readlink(self.root / "current"))

        def spawn(sp, on_line=None):
            if sp.argv[0].endswith("/venv/bin/rcm"):
                done = subprocess.run(
                    list(sp.argv), env=self.env, capture_output=True, text=True, timeout=60
                )
                return done.returncode, done.stdout + done.stderr
            return 127, f"{sp.argv[0]}: not found"

        env = install.Env(
            home=self.home,
            platform=sys.platform,
            environ={**self.env, "SHELL": "/bin/sh"},
            out=sink,
            err=sink,
            version=NEW,
            scan=lambda: install.rcm_setup.scan_services([self.home], {}),
            venv_version=lambda venv: (venv / "VERSION").read_text().strip(),
            health_version=health,
            spawn=spawn,
            ticket_link=lambda config, e: "http://127.0.0.1/#/token/lt-" + "A" * 43,
            release_asset=lambda version, name: None,
            interactive=lambda: False,
            user=lambda: "live",
        )
        code = install.main([], env=env)
        return code, sink.getvalue()


def run_row(h: Harness, row: str, preset: str, token_client: str, queued: bool) -> None:
    before = h.get("/api/status", token_client)
    pid = h.server.pid if h.server else 0
    out = h.rcm(
        "run",
        preset,
        "--no-wait",
        "--no-join",
        extra={"RCM_SERVER": h.url, "RCM_TOKEN": token_client},
    )
    if out.returncode != 0:
        h.say(row, "FAIL", f"could not submit {preset}")
        return
    job = int(json.loads(out.stdout.strip().splitlines()[-1])["job_id"])
    h.wait(lambda: h.get(f"/jobs/{job}", token_client)["state"] == "running", 30, "the job to run")
    waiting = None
    if queued:
        again = h.rcm(
            "run",
            "quick",
            "--no-wait",
            "--no-join",
            extra={"RCM_SERVER": h.url, "RCM_TOKEN": token_client},
        )
        waiting = int(json.loads(again.stdout.strip().splitlines()[-1])["job_id"])
    result: dict[str, object] = {}
    thread = threading.Thread(
        target=lambda: result.update(zip(("code", "text"), h.upgrade(), strict=True))
    )
    thread.start()
    moved_while_running = False
    while thread.is_alive():
        try:
            state = h.get(f"/jobs/{job}", token_client)["state"]
        except OSError:
            state = "unreachable"
        if state == "running" and (h.server is None or h.server.pid != pid):
            moved_while_running = True  # 도는 잡 밑에서 서버가 바뀌었다
        time.sleep(0.5)
    thread.join()
    final = h.get(f"/jobs/{job}", token_client)["state"]
    lost = [
        j
        for j in h.get("/api/status", token_client)["server"].get("jobs", [])
        if j.get("state") == "lost"
    ]
    holds_after = h.get("/api/status", token_client)["irreversible_holds"]
    ok = result.get("code") == 0 and not moved_while_running and final == "succeeded" and not lost
    if row == "IN54":
        ok = ok and holds_after == before["irreversible_holds"]
    if waiting is not None:
        done = h.wait(
            lambda: h.get(f"/jobs/{waiting}", token_client)["state"] in ("succeeded", "failed"),
            90,
            "the queued job",
        )
        ok = ok and done
        ok = ok and h.get(f"/jobs/{waiting}", token_client)["state"] == "succeeded"
    h.say(
        row,
        "PASS" if ok else "FAIL",
        f"upgrade exit {result.get('code')}, job #{job} {final}, "
        f"moved_under_job={moved_while_running}, lost={len(lost)}",
    )


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__.splitlines()[0])
    parser.add_argument("--list", action="store_true")
    parser.add_argument("--port", type=int, default=8791)
    parser.add_argument("--name", default=f"live-{os.getpid()}")
    args = parser.parse_args()
    if args.list:
        for row, text in ROWS:
            print(f"{row}|{text}")
        return 0
    h = Harness(args.port, args.name)
    code = 0
    try:
        h.config.write_text(SERVER_TOML.format(port=h.port, data=h.data, slow=12))
        client = h.token("m8-client")
        worker_token = h.token("m8-worker", "--worker")
        h.token("m8-admin", "--admin")
        h.build_root()
        h.start_server()
        h.spawn(
            [
                str(RCM),
                "worker",
                "--server",
                h.url,
                "--pool",
                "linux",
                "--lanes",
                "1",
                "--data",
                str(h.dir / "worker-data"),
            ],
            "worker.log",
            {"RCM_WORKER_TOKEN": worker_token},
        )
        h.wait(
            lambda: any(
                w["state"] in ("idle", "busy") and w["worker"]
                for w in h.get("/api/status", client)["server"]["workers"]
            ),
            30,
            "the worker to register",
        )
        run_row(h, "IN53", "slow", client, queued=True)
        h.install.point_current(h.root, OLD)  # 다음 행을 위해 판을 되돌린다 — 일지는 이미 지워졌다
        run_row(h, "IN54", "irrev", client, queued=False)
        h.install.point_current(h.root, OLD)
        run_row(h, "IN61", "slow", client, queued=False)
        h.say("IN49", "UNKNOWN", "owner run: needs a macOS arm64 Rust sub")
        h.say("IN133", "UNKNOWN", "owner run: needs a Mac with the firewall on")
    except (TimeoutError, KeyboardInterrupt) as e:
        h.say("HARNESS", "FAIL", f"{type(e).__name__}: {e}")
        code = 1
    finally:
        left = h.cleanup()
        h.say("CLEANUP", "PASS" if left == 0 else "FAIL", f"{left} process(es) left")
        (h.out / "summary.txt").write_text("".join(f"{v} {r} {t}\n" for r, v, t in h.lines))
        print(f"folder: {h.dir}  (evidence stays; remove it by hand when done)")
    verdicts = {v for _, v, _ in h.lines}
    if "FAIL" in verdicts or code:
        return 1
    return 3 if "UNKNOWN" in verdicts else 0


if __name__ == "__main__":
    sys.exit(main())
