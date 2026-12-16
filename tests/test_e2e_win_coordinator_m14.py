"""e2e(win) — M14 PR4: 진짜 `rcm serve` 가 Windows 에서 뜨고 잡을 돌린다 (`docs/m14-workplan.md`
§4.1, WM11 · WM16 · WM17).

- WM11: `rcm init server` → `rcm token add` → `rcm serve` → 같은 PC 의 `rcm run demo`. 잡은
  `succeeded`, `/api/health` 는 `ok: true`.
- WM16: 한 서버에 `rcm worker` 가 셋 붙어(풀 셋) 모두 `/api/status` 와 `rcm top --json` 에 보이고
  풀별 잡을 받는다. 셋 가운데 WSL 워커는 이 시험이 띄울 수 없다 — 그 칸은 실기(WM15 · WM20)가 본다.
- WM17: HTTP `POST /reload` 는 재시작 없이 프리셋을 더한다. 드라이런은 아무것도 바꾸지 않는다.

진짜 Windows 에서만 돈다(`windows_only`). 건드리는 것은 `tmp_path` 와 스스로 띄운 프로세스뿐이다 —
홈 · XDG 는 모두 tmp 아래, `RCM_*` 는 걸러 낸다. 프리셋은 `sh` 대신 이 시험을 돌리는 파이썬을 쓴다.
기다림은 마감 있는 폴링이다. 한 시험 < 60 초.
"""

from __future__ import annotations

import json
import socket
import subprocess
import sys
import time
import urllib.request
from pathlib import Path

import pytest

from home_isolation import isolated_home_env

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows")
ROOT = Path(__file__).resolve().parents[1]
RCM = [sys.executable, "-m", "remote_ci_monitor.cli"]
POLL = 0.1

PRESET = """
[[presets]]
name = "{name}"
{pool}argv = ['{python}', '-c', 'print("::rcm::summary::{name} ok")']
timeout_seconds = 60
"""


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return s.getsockname()[1]


def rcm(*args: str, env: dict, cwd: Path | None = None, timeout: float = 60):
    return subprocess.run(
        [*RCM, *args], cwd=cwd, env=env, capture_output=True, text=True, timeout=timeout
    )


def last_json(out: str) -> dict:
    lines = [ln for ln in out.strip().splitlines() if ln.startswith("{")]
    assert lines, f"no JSON line in stdout: {out!r}"
    return json.loads(lines[-1])


def preset(name: str, pool: str | None = None) -> str:
    return PRESET.format(
        name=name, python=sys.executable, pool=f'pool = "{pool}"\n' if pool else ""
    )


class Proc:
    """스스로 띄운 자식. 끝낼 때 terminate, 늦으면 kill — 로그는 파일에 둔다."""

    def __init__(self, argv: list[str], env: dict, log: Path):
        self.log = log
        self._out = log.open("ab")
        self.proc = subprocess.Popen(argv, env=env, stdout=self._out, stderr=subprocess.STDOUT)

    def text(self) -> str:
        return self.log.read_text(encoding="utf-8", errors="replace")

    def stop(self) -> None:
        if self.proc.poll() is None:
            self.proc.terminate()
            try:
                self.proc.wait(timeout=20)
            except subprocess.TimeoutExpired:
                self.proc.kill()
                self.proc.wait()
        self._out.close()


class Stack:
    """서버 하나(+ 워커들)와 그 설정 · 환경."""

    def __init__(self, tmp_path: Path):
        self.tmp = tmp_path
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.data_dir = tmp_path / "data"
        self.config = tmp_path / "server.toml"
        self.env = {
            **isolated_home_env(tmp_path),
            "PYTHONPATH": str(ROOT / "src"),
            "PYTHONUNBUFFERED": "1",
            "PYTHONUTF8": "1",
        }
        self.procs: list[Proc] = []
        self.client = ""
        self.tree = tmp_path / "tree"
        self.tree.mkdir()
        (self.tree / "README.md").write_text("win\n")
        subprocess.run(["git", "-C", str(self.tree), "init", "-q"], check=True)

    def write_config(self, presets: str, extra: str = "") -> None:
        self.config.write_text(
            f'[server]\nbind = "127.0.0.1"\nport = {self.port}\n'
            f"data_dir = '{self.data_dir}'\n"
            "grace_seconds = 1\nmin_free_bytes = 0\nlanes = 1\n"
            "worker_timeout_seconds = 10\nworker_heartbeat_seconds = 1\n"
            f"worker_claim_wait_seconds = 2\n{extra}\n{presets}",
            encoding="utf-8",
        )

    def token(self, name: str, *flags: str) -> str:
        out = rcm("token", "--config", str(self.config), "add", name, *flags, env=self.env)
        assert out.returncode == 0, out.stderr
        return out.stdout.strip()

    def start_server(self, timeout: float = 40) -> None:
        proc = Proc(
            [*RCM, "serve", "--config", str(self.config)], self.env, self.tmp / "server.log"
        )
        self.procs.append(proc)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            assert proc.proc.poll() is None, f"serve exited:\n{proc.text()}"
            try:
                if self.get("/api/health")["ok"]:
                    return
            except OSError:
                pass
            time.sleep(POLL)
        raise AssertionError(f"server did not start:\n{proc.text()}")

    def start_worker(self, name: str, pool: str, token: str, timeout: float = 40) -> Proc:
        proc = Proc(
            [
                *RCM,
                "worker",
                "--server",
                self.url,
                "--pool",
                pool,
                "--lanes",
                "1",
                "--data",
                str(self.tmp / f"worker-{name}"),
            ],
            {**self.env, "RCM_WORKER_TOKEN": token},
            self.tmp / f"worker-{name}.log",
        )
        self.procs.append(proc)
        deadline = time.monotonic() + timeout
        while time.monotonic() < deadline:
            assert proc.proc.poll() is None, f"worker {name} exited:\n{proc.text()}"
            if any(w["worker"] == name for w in self.lanes()):
                return proc
            time.sleep(POLL)
        raise AssertionError(f"worker {name} did not register:\n{proc.text()}")

    def get(self, path: str, token: str | None = None) -> dict:
        req = urllib.request.Request(self.url + path)
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310
            return json.loads(resp.read())

    def lanes(self) -> list[dict]:
        """서버가 아는 원격 워커 레인(`/api/status` 의 `server.workers`)."""
        doc = self.get("/api/status", self.client)
        return [w for w in doc["server"]["workers"] if w.get("worker")]

    def client_env(self, token: str) -> dict:
        return {**self.env, "RCM_SERVER": self.url, "RCM_TOKEN": token}

    def stop(self) -> None:
        for proc in reversed(self.procs):
            proc.stop()


@pytest.fixture
def stack(tmp_path):
    s = Stack(tmp_path)
    yield s
    s.stop()


@windows_only
def test_wm11_init_server_serve_token_and_run_demo_succeeds(stack):
    # WM11: 처음부터 — init server 가 쓴 파일에서 시작해 한 바퀴
    written = stack.tmp / "from-init.toml"
    out = rcm("init", "server", "--path", str(written), env=stack.env)
    assert out.returncode == 0, out.stderr
    assert written.is_file() and "[server]" in written.read_text(encoding="utf-8")
    # 시험이 쓸 설정은 포트 · 데이터 · 프리셋을 정한 것(init 의 템플릿은 8787 이다)
    stack.write_config(preset("demo"))

    token = stack.token("laptop")
    assert token  # `rcm token` 이 토큰을 찍는다
    stack.start_server()
    health = stack.get("/api/health")
    assert health["ok"] is True

    out = rcm("run", "demo", "--by", "e2e@win", env=stack.client_env(token), cwd=stack.tree)
    assert out.returncode == 0, out.stdout + out.stderr
    body = last_json(out.stdout)
    assert body["state"] == "succeeded" and body["summary"] == "demo ok", body
    log = stack.data_dir / "jobs" / str(body["id"]) / "log.txt"
    assert "::rcm::summary::demo ok" in log.read_text(encoding="utf-8")


@windows_only
def test_wm16_three_workers_show_and_each_takes_its_pools_job(stack):
    pools = {"w-a": "pa", "w-b": "pb", "w-c": "pc"}
    stack.write_config("".join(preset(f"job-{p}", p) for p in pools.values()))
    client = stack.client = stack.token("laptop")
    tokens = {name: stack.token(name, "--worker") for name in pools}
    stack.start_server()
    for name, pool in pools.items():
        stack.start_worker(name, pool, tokens[name])
    env = stack.client_env(client)

    assert {w["worker"] for w in stack.lanes()} == set(pools), stack.lanes()
    top = json.loads(rcm("top", "--json", env=env).stdout)
    assert {w["worker"] for w in top["server"]["workers"] if w.get("worker")} == set(pools)
    assert {p["name"] for p in top["pools"]} >= set(pools.values())
    machines = rcm("machines", "--json", env=env)
    assert machines.returncode == 0, machines.stdout + machines.stderr
    # `rcm workers` 는 이 저장소에 없다 — 워커를 한 줄씩 보이는 명령은 `rcm machines` 다
    # (명세 WM16 의 「rcm workers」). 셋 모두 원격이고 자기 풀의 프리셋만 돌릴 수 있다
    remote = {m["id"]: m for m in json.loads(machines.stdout)["machines"] if m["kind"] == "remote"}
    assert {i: m["pool"] for i, m in remote.items()} == pools, remote
    for name, pool in pools.items():
        eligible = {p for p, v in remote[name]["presets"].items() if v["state"] == "eligible"}
        assert eligible == {f"job-{pool}"}, (name, remote[name]["presets"])
        assert remote[name]["alive"] is True and remote[name]["host"]["os"] == "windows"

    for pool in pools.values():
        out = rcm("run", f"job-{pool}", "--timeout", "40", env=env, cwd=stack.tree, timeout=90)
        assert out.returncode == 0, out.stdout + out.stderr + stack.procs[0].text()
        body = last_json(out.stdout)
        assert body["state"] == "succeeded" and body["pool"] == pool, body
        assert body["summary"] == f"job-{pool} ok", body


@windows_only
def test_wm17_http_reload_applies_without_restart_and_dry_run_changes_nothing(stack):
    stack.write_config(preset("demo"))
    token = stack.token("laptop")
    admin = stack.token("admin", "--admin")
    stack.start_server()
    env = stack.client_env(admin)
    pid_before = stack.procs[0].proc.pid

    def names() -> list[str]:
        out = rcm("presets", "--json", env=stack.client_env(token))
        assert out.returncode == 0, out.stderr
        doc = json.loads(out.stdout)
        rows = doc["presets"] if isinstance(doc, dict) else doc
        return sorted(p["name"] for p in rows)

    assert names() == ["demo"]
    stack.write_config(preset("demo") + preset("extra"))

    out = rcm("reload", "--dry-run", env=env)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "extra" in out.stdout and "nothing applied" in out.stdout
    assert names() == ["demo"]  # 드라이런은 바꾸지 않는다

    out = rcm("reload", env=env)
    assert out.returncode == 0, out.stdout + out.stderr
    assert names() == ["demo", "extra"]  # 재시작 없이 반영
    assert stack.procs[0].proc.poll() is None and stack.procs[0].proc.pid == pid_before
    run = rcm("run", "extra", env=stack.client_env(token), cwd=stack.tree)
    assert run.returncode == 0, run.stdout + run.stderr
    assert last_json(run.stdout)["summary"] == "extra ok"
