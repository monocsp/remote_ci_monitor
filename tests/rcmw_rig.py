"""진짜 서버 하나와 진짜 워커(Python 또는 `rcmw`)를 한 PC 에서 따로 띄우는 시험 장치(M17 R3).

`docs/m17-workplan.md` §4.10 · §7 의 WM74 · WM75 · WM77 · WM80 · WM81 · WM83 · WM96 · WM123 이 쓴다.
`tests/test_e2e_win_coordinator_m17.py` 의 `Stack` 과 같은 모양이고, 둘이 다른 점은 이것이다.

- 환경은 홈 · `USERPROFILE` · `LOCALAPPDATA` · `APPDATA` · `ProgramData` · `TEMP` · XDG 를 모두
  이 시험의 `tmp_path` 아래로 옮긴다(`isolated_env`). `RCM_*` 는 걸러 낸다. 운영 서비스 · 8787 ·
  진짜 `%LOCALAPPDATA%\\rcm` 에 닿지 않는다.
- 포트는 비어 있는 것을 받아 쓴다. 데이터 · 설정 · 로그가 모두 `tmp_path` 안이다.
- 서버 앞에 요청 녹화기(`RequestRecorder`)를 두면 워커가 서버에 보낸 줄을 골든과 견줄 수 있다.
- 띄운 프로세스는 `Rig.close()` 가 모두 끝낸다. 시험은 `finally` 나 fixture 의 뒷정리에서 부른다.
  앞단을 먼저 끝내면 Job Object 가 `rcmw` 와 잡을 끝내고, 그래도 남은 `rcmw` 는 세션 파일의 pid 로
  찾아 끝낸다.
- 기다림은 마감 있는 폴링이다. 실제 잠은 0.05 ~ 0.1 초 단위로만 쉰다.
"""

from __future__ import annotations

import contextlib
import json
import os
import shutil
import socket
import subprocess
import sys
import time
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

from request_recorder import RequestRecorder

ROOT = Path(__file__).resolve().parents[1]
RCM = [sys.executable, "-m", "remote_ci_monitor.cli"]
POLL = 0.1
IS_WINDOWS = sys.platform == "win32"

#: 시험이 만든 환경이 가리키는 곳이 `root` 밖이 아닌지 볼 변수들(홈 · 앱 데이터 · 임시 · XDG)
ISOLATED_VARS = (
    "HOME",
    "USERPROFILE",
    "LOCALAPPDATA",
    "APPDATA",
    "ProgramData",
    "ALLUSERSPROFILE",
    "TEMP",
    "TMP",
    "XDG_CONFIG_HOME",
    "XDG_DATA_HOME",
    "XDG_CACHE_HOME",
    "XDG_STATE_HOME",
)


def isolated_env(tmp: Path, base: dict[str, str] | None = None) -> dict[str, str]:
    """진짜 사용자 자리를 모두 `tmp` 아래로 돌린 환경. `RCM_*` 는 지운다."""
    home = tmp / "home"
    env = {
        k: v for k, v in (os.environ if base is None else base).items() if not k.startswith("RCM_")
    }
    spots = {
        "HOME": home,
        "USERPROFILE": home,
        "LOCALAPPDATA": home / "AppData" / "Local",
        "APPDATA": home / "AppData" / "Roaming",
        "ProgramData": home / "ProgramData",
        "ALLUSERSPROFILE": home / "ProgramData",
        "TEMP": tmp / "temp",
        "TMP": tmp / "temp",
        "XDG_CONFIG_HOME": home / ".config",
        "XDG_DATA_HOME": home / ".local" / "share",
        "XDG_CACHE_HOME": home / ".cache",
        "XDG_STATE_HOME": home / "state",
    }
    for name, path in spots.items():
        path.mkdir(parents=True, exist_ok=True)
        env[name] = str(path)
    env["PYTHONPATH"] = str(ROOT / "src")
    env["PYTHONUTF8"] = "1"
    env["PYTHONUNBUFFERED"] = "1"
    return env


def points_outside(env: dict[str, str], root: Path) -> list[str]:
    """`root` 밖을 가리키는 격리 변수의 이름들 — 비어 있어야 한다."""
    real = root.resolve()
    return [n for n in ISOLATED_VARS if not Path(env.get(n, os.sep)).resolve().is_relative_to(real)]


def free_port() -> int:
    with socket.socket() as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def wait_until(
    pred: Callable[[], Any], timeout: float, what: str, *, fail: Callable[[], str] | None = None
) -> Any:
    """`pred` 가 참인 값을 줄 때까지 마감 안에서 본다. 못 보면 `AssertionError`."""
    deadline = time.monotonic() + timeout
    while True:
        got = pred()
        if got:
            return got
        if time.monotonic() >= deadline:
            extra = f"\n{fail()}" if fail else ""
            raise AssertionError(f"timed out after {timeout:g}s waiting for {what}{extra}")
        time.sleep(0.05)


def rcm(
    *args: str, env: dict[str, str], cwd: Path | None = None, timeout: float = 90
) -> subprocess.CompletedProcess[str]:
    return subprocess.run(
        [*RCM, *args],
        cwd=cwd,
        env=env,
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=timeout,
        check=False,
    )


def last_json(out: str) -> dict[str, Any]:
    lines = [ln for ln in out.strip().splitlines() if ln.startswith("{")]
    assert lines, f"no JSON line in stdout: {out!r}"
    return json.loads(lines[-1])


def toml_str(value: str | Path) -> str:
    """TOML 문자열. 작은따옴표가 없으면 글자 그대로의 문자열(Windows 경로의 역슬래시를 이스케이프
    하지 않는다), 있으면 JSON 이스케이프의 큰따옴표 문자열(JSON 문자열은 TOML 기본 문자열이다)."""
    text = str(value)
    if "'" in text or "\n" in text:
        return json.dumps(text, ensure_ascii=False)
    return f"'{text}'"


def python_preset(
    name: str, code: str, *, pool: str = "win", timeout: int = 60, extra: str = ""
) -> str:
    """이 시험을 돌리는 파이썬으로 `code` 를 도는 프리셋 한 개(`sh` 가 없는 PC 에서도 돈다)."""
    return (
        "\n[[presets]]\n"
        f'name = "{name}"\n'
        f'pool = "{pool}"\n'
        f"argv = [{toml_str(sys.executable)}, '-c', {toml_str(code)}]\n"
        f"timeout_seconds = {timeout}\n"
        f"{extra}"
    )


def script_preset(
    name: str,
    script: Path,
    *,
    env: dict[str, str] | None = None,
    pool: str = "win",
    timeout: int = 120,
    extra: str = "",
) -> str:
    """파일로 둔 파이썬 스크립트를 도는 프리셋. `env` 는 잡 환경에 더해진다(`[presets.env]`)."""
    lines = [
        "",
        "[[presets]]",
        f'name = "{name}"',
        f'pool = "{pool}"',
        f"argv = [{toml_str(sys.executable)}, {toml_str(script)}]",
        f"timeout_seconds = {timeout}",
        extra.rstrip(),
    ]
    if env:
        lines.append("[presets.env]")
        lines += [f"{k} = {toml_str(v)}" for k, v in env.items()]
    return "\n".join(lines) + "\n"


class Proc:
    """스스로 띄운 자식 하나. 로그는 파일에 둔다. `stop()` 은 공손히 끝내고 늦으면 죽인다."""

    def __init__(self, argv: list[str], env: dict[str, str], log: Path, *, group: bool = False):
        self.log = log
        self._out = log.open("ab")
        flags = 0
        if IS_WINDOWS and group:
            flags = subprocess.CREATE_NEW_PROCESS_GROUP  # type: ignore[attr-defined]
        self.proc = subprocess.Popen(
            argv,
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=self._out,
            stderr=subprocess.STDOUT,
            creationflags=flags,
        )

    @property
    def pid(self) -> int:
        return int(self.proc.pid)

    def alive(self) -> bool:
        return self.proc.poll() is None

    def text(self) -> str:
        with contextlib.suppress(OSError):
            return self.log.read_text(encoding="utf-8", errors="replace")
        return ""

    def kill(self) -> None:
        """프로세스를 바로 끝낸다(Windows 는 `TerminateProcess` — 앞단이면 Job 이 자식을 끝낸다)."""
        if self.proc.poll() is None:
            with contextlib.suppress(OSError):
                self.proc.kill()
            with contextlib.suppress(subprocess.TimeoutExpired):
                self.proc.wait(timeout=30)

    def stop(self, timeout: float = 20) -> None:
        if self.proc.poll() is None:
            with contextlib.suppress(OSError):
                self.proc.terminate()
            try:
                self.proc.wait(timeout=timeout)
            except subprocess.TimeoutExpired:
                self.kill()
        self._out.close()


class Worker(Proc):
    """`rcm worker` 앞단 하나. `rcmw` 를 쓰면 앞단 폴더의 세션 파일에서 `rcmw` 의 pid 를 읽는다."""

    def __init__(self, argv: list[str], env: dict[str, str], log: Path, data: Path, name: str):
        super().__init__(argv, env, log, group=True)
        self.data = data
        self.name = name

    def front_state(self) -> dict[str, Any] | None:
        """앞단이 `<data>/worker-sessions/<이름>/rcmw.json` 에 적은 `{pid, start}`."""
        base = self.data / "worker-sessions"
        with contextlib.suppress(OSError, ValueError):
            for entry in base.iterdir():
                state = entry / "rcmw.json"
                if state.is_file():
                    doc = json.loads(state.read_text(encoding="utf-8"))
                    if isinstance(doc, dict):
                        return doc
        return None

    def front_folder(self) -> Path | None:
        base = self.data / "worker-sessions"
        with contextlib.suppress(OSError):
            for entry in base.iterdir():
                if (entry / "lock").is_file() and not (entry / "owner.json").exists():
                    return entry
        return None

    def rcmw_pid(self) -> int | None:
        state = self.front_state()
        pid = state.get("pid") if state else None
        return pid if isinstance(pid, int) else None


def pid_alive(pid: int) -> bool:
    """pid 가 지금 살아 있나(Windows 는 열어서 본다 — `os.kill(pid, 0)` 은 거기서 끝낸다)."""
    if IS_WINDOWS:
        from remote_ci_monitor import winproc

        return bool(winproc.look_up(pid).state != winproc.GONE)
    try:
        os.kill(pid, 0)
    except ProcessLookupError:
        return False
    except PermissionError:
        return True
    return True


def image_name(pid: int) -> str | None:
    """pid 의 실행 파일 이름(Windows 의 `tasklist`). 없으면 None."""
    if not IS_WINDOWS:
        return None
    done = subprocess.run(
        ["tasklist", "/FI", f"PID eq {pid}", "/FO", "CSV", "/NH"],
        capture_output=True,
        text=True,
        encoding="utf-8",
        errors="replace",
        timeout=30,
        check=False,
    )
    for line in done.stdout.splitlines():
        parts = [p.strip('"') for p in line.split('","')]
        if len(parts) > 1 and parts[1].strip('"') == str(pid):
            return parts[0].strip('"')
    return None


def kill_pid(pid: int) -> None:
    """남은 프로세스를 트리째 끝낸다(Windows `taskkill /T /F`). 뒷정리 전용이다."""
    if IS_WINDOWS:
        subprocess.run(
            ["taskkill", "/PID", str(pid), "/T", "/F"],
            capture_output=True,
            timeout=30,
            check=False,
        )
    else:
        with contextlib.suppress(OSError):
            os.kill(pid, 9)


class Rig:
    """서버 하나 · (선택) 녹화기 · 워커들과 그 설정 · 격리된 환경."""

    def __init__(self, tmp: Path, *, record: bool = False):
        self.tmp = tmp
        self.env = isolated_env(tmp)
        assert points_outside(self.env, tmp) == [], points_outside(self.env, tmp)
        self.port = free_port()
        self.url = f"http://127.0.0.1:{self.port}"
        self.data_dir = tmp / "server-data"
        self.config = tmp / "server.toml"
        self.record = record
        self.recorder: RequestRecorder | None = None
        self.procs: list[Proc] = []
        self.workers: list[Worker] = []
        self.client = ""
        self.tree = tmp / "tree"
        self.tree.mkdir()
        (self.tree / "README.md").write_text("rcmw rig\n")
        subprocess.run(["git", "-C", str(self.tree), "init", "-q"], check=True, env=self.env)
        self.extra_server = ""

    # ── 서버 ──

    def write_config(self, presets: str, extra: str = "") -> None:
        self.config.write_text(
            f'[server]\nbind = "127.0.0.1"\nport = {self.port}\n'
            f"data_dir = {toml_str(self.data_dir)}\n"
            "grace_seconds = 1\nmin_free_bytes = 0\nlanes = 1\n"
            "worker_timeout_seconds = 10\nworker_heartbeat_seconds = 1\n"
            f"worker_claim_wait_seconds = 2\n{extra}{self.extra_server}\n{presets}",
            encoding="utf-8",
        )

    def token(self, name: str, *flags: str) -> str:
        out = rcm("token", "--config", str(self.config), "add", name, *flags, env=self.env)
        assert out.returncode == 0, out.stderr
        return out.stdout.strip()

    def start_server(self, timeout: float = 40) -> Proc:
        argv = [*RCM, "serve", "--config", str(self.config)]
        proc = Proc(argv, self.env, self.tmp / "server.log")
        self.procs.append(proc)

        def up() -> bool:
            assert proc.alive(), f"serve exited:\n{proc.text()}"
            try:
                return bool(self.get("/api/health")["ok"])
            except (OSError, ValueError):
                return False

        wait_until(up, timeout, "the server to answer /api/health", fail=proc.text)
        if self.record and self.recorder is None:
            self.recorder = RequestRecorder(self.port)
        return proc

    @property
    def worker_url(self) -> str:
        """워커가 보는 주소 — 녹화기가 있으면 그 앞이다."""
        return self.recorder.url if self.recorder is not None else self.url

    def get(self, path: str, token: str | None = None) -> Any:
        req = urllib.request.Request(self.url + path)
        if token:
            req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310
            return json.loads(resp.read())

    def lanes(self) -> list[dict[str, Any]]:
        """서버가 아는 원격 워커 레인(`/api/status` 의 `server.workers`)."""
        doc = self.get("/api/status", self.client)
        return [w for w in doc["server"]["workers"] if w.get("worker")]

    def job(self, job_id: int) -> dict[str, Any]:
        return self.get(f"/jobs/{job_id}", self.client)  # type: ignore[no-any-return]

    def client_env(self) -> dict[str, str]:
        return {**self.env, "RCM_SERVER": self.url, "RCM_TOKEN": self.client}

    # ── 워커 ──

    def start_worker(
        self,
        name: str,
        token: str,
        *,
        rust: Path | None = None,
        pool: str = "win",
        extra_args: tuple[str, ...] = (),
        extra_env: dict[str, str] | None = None,
        register_timeout: float = 60,
    ) -> Worker:
        """`rcm worker` 앞단을 띄우고 서버에 등록될 때까지 기다린다. `rust` 는 쓸 `rcmw.exe`."""
        data = self.tmp / f"worker-{name}"
        env = {**self.env, "RCM_WORKER_TOKEN": token, **(extra_env or {})}
        if rust is not None:
            env["RCM_WORKER_IMPLEMENTATION"] = "rust"
            env["RCM_WORKER_RUST_BINARY"] = str(rust)
        argv = [
            *RCM,
            "worker",
            "--server",
            self.worker_url,
            "--pool",
            pool,
            "--lanes",
            "1",
            "--data",
            str(data),
            *extra_args,
        ]
        proc = Worker(argv, env, self.tmp / f"worker-{name}.log", data, name)
        self.procs.append(proc)
        self.workers.append(proc)

        def registered() -> bool:
            assert proc.alive(), f"worker {name} exited {proc.proc.returncode}:\n{proc.text()}"
            return any(w["worker"] == name for w in self.lanes())

        wait_until(registered, register_timeout, f"worker {name} to register", fail=proc.text)
        return proc

    # ── 잡 ──

    def submit(self, preset: str, *extra: str) -> int:
        out = rcm(
            "run", preset, "--no-wait", "--no-join", *extra, env=self.client_env(), cwd=self.tree
        )
        assert out.returncode == 0, out.stdout + out.stderr
        return int(last_json(out.stdout)["job_id"])

    def wait_state(
        self, job_id: int, states: tuple[str, ...], timeout: float = 60
    ) -> dict[str, Any]:
        def seen() -> dict[str, Any] | None:
            doc = self.job(job_id)
            return doc if doc["state"] in states else None

        return wait_until(  # type: ignore[no-any-return]
            seen, timeout, f"job #{job_id} to reach {states}", fail=self.logs
        )

    def logs(self) -> str:
        parts = []
        for proc in self.procs:
            parts.append(f"--- {proc.log.name}\n{proc.text()[-3000:]}")
        return "\n".join(parts)

    # ── 끝 ──

    def close(self) -> None:
        """띄운 모든 프로세스를 끝낸다. 앞단 → 남은 `rcmw` → 서버 순서다."""
        leftovers = [w.rcmw_pid() for w in self.workers]
        for proc in reversed(self.procs):
            with contextlib.suppress(Exception):
                proc.stop()
        for pid in leftovers:
            if pid is not None and pid_alive(pid):
                kill_pid(pid)
        if self.recorder is not None:
            self.recorder.close()


def copy_rcmw(built: Path, to: Path) -> Path:
    """`built` 의 사본(워커가 쓰는 이름) — 빌드 폴더의 파일을 워커가 쥐지 않게 한다."""
    to.parent.mkdir(parents=True, exist_ok=True)
    shutil.copy2(built, to)
    return to


def http_status(url: str, token: str | None = None) -> int:
    req = urllib.request.Request(url)
    if token:
        req.add_header("Authorization", f"Bearer {token}")
    try:
        with urllib.request.urlopen(req, timeout=5) as resp:  # noqa: S310
            return int(resp.status)
    except urllib.error.HTTPError as e:
        return int(e.code)
