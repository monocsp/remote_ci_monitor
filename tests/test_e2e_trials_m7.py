"""e2e(M7 PR3 · 시운전) — 진짜 `rcm serve` + 진짜 `rcm worker`.

명세 `docs/m7-workplan.md` §7.1 의 PK6 과 PK17 이다.

서버와 워커는 같은 맥이라 하드웨어 id 가 같고, 그러면 워커가 「분배기 컴퓨터」라서 증명할 것이
없다. 그래서 두 프로세스에 서로 다른 가짜 `ioreg`(PATH 맨 앞)를 줘 컴퓨터 둘로 만든다 — Python
워커도 Rust 워커도 컴퓨터의 신원을 `ioreg` 로 읽는다(macOS). 다른 OS 에서는 이 파일을 건너뛴다.

- 소스는 전부 `git_ref`(tmp bare 레포 · `gitrepo.build_remote`)이고 40 hex 로 낸다 — 서버가
  원격을 안 부른다. 분배기의 로컬 레인이 `trialme` 잡 둘(c2 다음 c3)을 돌려 기준을 만든다.
  맨 끝이 아닌 c2 가 기준이 된다.
- `trial_runs = 1` 로 한 번이면 증명된다(적을 키 없음의 기본 10 을 e2e 가 기다리지 않게). 서버의
  `cpu_max_percent = 100` · `admission_samples = 1` 은 이 컴퓨터가 바쁜 때(병렬 시험)에도
  시운전의 「CPU 가 비었나」가 흔들리지 않게 한다 — 그 문턱은 단위 시험(PK16)이 잠근다.
- 모든 기다림은 마감 있는 폴링이다. 서버의 고리 주기(`check_sweep_seconds = 1`)와 5초 janitor 만큼은
  실제로 흐른다.
"""

from __future__ import annotations

import json
import os
import shutil
import subprocess
import sys
import urllib.error
import urllib.request
from datetime import datetime
from pathlib import Path
from typing import Any

import pytest

from gitrepo import build_remote
from remote_ci_monitor.store import Store
from test_e2e_worker import (
    RCM,
    TERMINAL,
    E2EServer,
    SessionProc,
    check_real_worker,
    clean_env,
    kill_group,
    wait_until,
)

pytestmark = [
    pytest.mark.skipif(shutil.which("git") is None, reason="git is not on PATH"),
    pytest.mark.skipif(
        sys.platform != "darwin", reason="the fake ioreg gives each process its own computer"
    ),
]

WORKER = "w-lin"
SERVER_UUID = "11111111-AAAA-4000-8000-000000000001"
WORKER_UUID = "22222222-BBBB-4000-8000-000000000002"

SERVER_TOML = """\
[server]
bind = "127.0.0.1"
port = {port}
data_dir = "{data_dir}"
lanes = 1
grace_seconds = 2
admission = "always"
cpu_max_percent = 100
admission_samples = 1
worker_timeout_seconds = 10
worker_heartbeat_seconds = 1
worker_claim_wait_seconds = 2
probe_interval_seconds = 60
check_sweep_seconds = 1

[host]
interval_seconds = 2

[[repos]]
name = "app"
url = "{url}"

[[repos]]
name = "other"
url = "{url}"

[[presets]]
name = "trialme"
placement = "any-capable"
source_modes = ["git_ref"]
repo = "app"
argv = ["sh", "{scripts}/trialme.sh"]
trial_runs = 1
timeout_seconds = 60

[[presets]]
name = "linuxonly"
pool = "lin"
source_modes = ["git_ref"]
repo = "app"
argv = ["sh", "{scripts}/linuxonly.sh"]
timeout_seconds = 60

[[presets]]
name = "otherci"
pool = "elsewhere"
source_modes = ["git_ref"]
repo = "other"
argv = ["sh", "{scripts}/linuxonly.sh"]
timeout_seconds = 60
"""

WORKER_TOML = """\
[[repos]]
name = "app"
url = "{url}"

[[repos]]
name = "other"
url = "{url}"
"""


def fake_ioreg(folder: Path, uuid: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / "ioreg"
    path.write_text(f'#!/bin/sh\necho \'    | |   "IOPlatformUUID" = "{uuid}"\'\n')
    path.chmod(0o755)
    return folder


class TrialServer(E2EServer):
    """`E2EServer` 의 수명 · HTTP 도우미는 그대로, 설정과 PATH 만 이 파일의 것."""

    def __init__(self, tmp_path: Path, *, url: str, scripts: Path):
        self.port = _free_port()
        self.data_dir = tmp_path / "server-data"
        self.config = tmp_path / "server.toml"
        self.log = tmp_path / "server.log"
        home = tmp_path / "home"
        home.mkdir(exist_ok=True)
        self.env = clean_env(home)
        self.env["PATH"] = (
            f"{fake_ioreg(tmp_path / 'bin-server', SERVER_UUID)}{os.pathsep}" + (self.env["PATH"])
        )
        self.config.write_text(
            SERVER_TOML.format(port=self.port, data_dir=self.data_dir, url=url, scripts=scripts)
        )
        self.proc = None
        self._out = None

    def request(self, method: str, path: str, token: str, body: Any = None) -> tuple[int, Any]:
        data = None if body is None else json.dumps(body).encode()
        headers = {"Authorization": f"Bearer {token}"}
        if data is not None:
            headers["Content-Type"] = "application/json"
        req = urllib.request.Request(self.url + path, data=data, headers=headers, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                return resp.status, json.loads(raw) if raw else {}
        except urllib.error.HTTPError as e:
            raw = e.read()
            return e.code, json.loads(raw) if raw else {}


def _free_port() -> int:
    from test_e2e_worker import free_port

    return free_port()


class TrialWorker:
    """`rcm worker` 하나 — 풀 `lin`, 레인 하나. 컴퓨터의 신원은 가짜 `ioreg` 가 정한다."""

    def __init__(self, server: TrialServer, token: str, tmp: Path):
        self.server = server
        self.log = tmp / f"{WORKER}.log"
        self.argv = [
            *RCM,
            "worker",
            "--server",
            server.url,
            "--pool",
            "lin",
            "--lanes",
            "1",
            "--data",
            str(tmp / f"{WORKER}-data"),
            "--config",
            str(tmp / "worker.toml"),
        ]
        path = f"{fake_ioreg(tmp / 'bin-worker', WORKER_UUID)}{os.pathsep}{server.env['PATH']}"
        # 서버의 가짜 `ioreg` 가 앞서면 안 된다 — 워커 PATH 에서는 워커의 것이 맨 앞이다
        path = path.replace(f"{tmp / 'bin-server'}{os.pathsep}", "")
        self.env = {**server.env, "RCM_WORKER_TOKEN": token, "PATH": path}
        self.proc: subprocess.Popen | None = None
        self._out = None

    def start(self) -> None:
        self._out = self.log.open("ab")
        self.proc = SessionProc(self.argv, env=self.env, stdout=self._out, stderr=subprocess.STDOUT)

    def log_text(self) -> str:
        return self.log.read_text(errors="replace") if self.log.exists() else ""

    def kill(self) -> None:
        if self.proc is not None and self.proc.poll() is None:
            check_real_worker(self.proc.pid, self.env)
            kill_group(self.proc.pid)
            self.proc.wait(timeout=10)
        if self._out is not None:
            self._out.close()
            self._out = None


class Stack:
    def __init__(self, tmp_path: Path):
        self.tmp = tmp_path
        root = tmp_path / "remote"
        root.mkdir()
        self.remote = build_remote(root)
        self.state = tmp_path / "state"
        self.state.mkdir()
        scripts = tmp_path / "scripts"
        scripts.mkdir()
        # 시운전(RCM_TRIAL=1)만 오래 잔다 — 표식 파일이 있을 때. 기준 잡은 바로 끝난다
        (scripts / "trialme.sh").write_text(
            f'if [ "$RCM_TRIAL" = 1 ] && [ -f "{self.state}/slow" ]; then sleep 60; fi\n'
            f'echo "$RCM_TRIAL" >> "{self.state}/runs"\n'
        )
        (scripts / "linuxonly.sh").write_text(
            f'echo linux >> "{self.state}/linux-runs"\nsleep 0.5\n'
        )
        (tmp_path / "worker.toml").write_text(WORKER_TOML.format(url=self.remote.url))
        self.server = TrialServer(tmp_path, url=self.remote.url, scripts=scripts)
        self.client = self.server.token("laptop")
        self.worker: TrialWorker | None = None

    def start(self) -> None:
        self.server.start()
        token = self.server.token(WORKER, worker=True)
        self.worker = TrialWorker(self.server, token, self.tmp)
        self.worker.start()
        wait_until(self.worker_reported, 40, f"{WORKER} to report")

    def worker_reported(self) -> bool:
        assert self.worker is not None and self.worker.proc is not None
        if self.worker.proc.poll() is not None:
            raise AssertionError(f"{WORKER} exited:\n{self.worker.log_text()}")
        try:
            status, doc = self.server.request("GET", "/api/machines", self.client)
        except OSError:
            return False
        if status != 200:
            return False
        m = {x["id"]: x for x in doc["machines"]}.get(WORKER)
        return bool(m and m["alive"] and m["fingerprint"]["hash"] is not None)

    def host_keys(self) -> tuple[str, str]:
        _, doc = self.server.request("GET", "/api/machines", self.client)
        m = {x["id"]: x for x in doc["machines"]}
        return m["@local"]["host_key"], m[WORKER]["host_key"]

    def submit(self, preset: str, sha: str, *, pool: str | None = None) -> int:
        body: dict[str, Any] = {
            "preset": preset,
            "inputs": {},
            "source": {"mode": "git_ref", "ref": sha},
            "requester_label": "laptop@e2e",
            "join": False,
        }
        if pool is not None:
            body["pool"] = pool
        status, resp = self.server.request("POST", "/jobs", self.client, body)
        assert status == 201, resp
        return int(resp["job_id"])

    def job(self, jid: int) -> dict[str, Any]:
        status, doc = self.server.request("GET", f"/jobs/{jid}", self.client)
        assert status == 200, doc
        return doc

    def wait_terminal(self, jid: int, timeout: float = 40) -> dict[str, Any]:
        last: dict[str, Any] = {}

        def done() -> bool:
            nonlocal last
            last = self.job(jid)
            return last["state"] in TERMINAL

        try:
            wait_until(done, timeout, f"job #{jid} to finish")
        except AssertionError:
            logs = self.worker.log_text() if self.worker else ""
            raise AssertionError(
                f"job #{jid} is {last.get('state')}:\n{logs}\n{self.server.log_text()}"
            ) from None
        return last

    def jobs_of(self, preset: str) -> list[Any]:
        store = Store(self.server.data_dir / "rcm.sqlite3")
        try:
            return list(store.list_jobs_by_preset([preset], 100))
        finally:
            store.close()

    def trials(self, preset: str = "trialme") -> list[Any]:
        return [j for j in self.jobs_of(preset) if j.requester.name == "rcm:trial"]

    def make_the_base(self) -> int:
        """분배기의 로컬 레인이 `trialme` 를 c2, c3 차례로 돌린다. c2 는 맨 끝이 아닌 기준이다."""
        first = self.submit("trialme", self.remote.lw)
        second = self.submit("trialme", self.remote.main)
        for jid in (first, second):
            done = self.wait_terminal(jid)
            assert done["state"] == "succeeded", done
        return first

    def teardown(self) -> None:
        if self.worker is not None:
            self.worker.kill()
        self.server.kill()


@pytest.fixture
def stack(tmp_path: Path):
    st = Stack(tmp_path)
    yield st
    st.teardown()


def when(text: str) -> datetime:
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


@pytest.mark.slow
def test_pk6_a_pool_preset_of_another_repo_stays_in_its_pool_while_the_any_capable_one_is_proven(
    stack,
):
    """PK6 — 다른 저장소의 `pool` 프리셋(`pool` 을 적음)이 있고, 다른 컴퓨터가 그 저장소 항목을
    갖고 있고, 다른 풀에서 논다. 이 저장소의 `any-capable` 프리셋은 기본값(시운전 · `auto`)으로
    돈다. 그 `pool` 프리셋의 잡은 자기 풀에서만 집히고 그 프리셋의 시운전은 0개다(추천 B)."""
    stack.start()
    coordinator, other = stack.host_keys()
    assert coordinator != other, "the fake ioreg must make two computers"
    elsewhere = stack.submit("otherci", stack.remote.main)  # 풀 `elsewhere` — 아무 워커도 없다
    stack.make_the_base()
    # `any-capable` 쪽은 증명한다 — 다른 컴퓨터에 시운전이 하나 생겨 기준과 같게 끝난다
    wait_until(lambda: stack.trials(), 40, "a trial of trialme on the other computer")
    (trial,) = stack.trials()
    assert stack.wait_terminal(trial.id)["state"] == "succeeded"
    assert trial.target_worker == WORKER and trial.requester.label.startswith("rcm (trial of #")

    def proven() -> bool:
        _, doc = stack.server.request("GET", "/api/machines", stack.client)
        m = {x["id"]: x for x in doc["machines"]}[WORKER]
        return m["presets"]["trialme"]["code"] == "ok"

    wait_until(proven, 30, "the other computer to be proven for trialme")
    # 증명된 컴퓨터는 이제 진짜 `trialme` 도 받는다 — 같은 워커가 묻는 동안에도 `otherci` 는 안
    # 집힌다
    real = stack.submit("trialme", stack.remote.dev)
    assert stack.wait_terminal(real)["state"] == "succeeded"
    assert stack.job(elsewhere)["state"] == "queued"
    assert stack.trials("otherci") == []
    assert [j.worker_name for j in stack.jobs_of("otherci")] == [None]
    assert not (stack.state / "linux-runs").exists(), "no job of the other pool ran anywhere"


@pytest.mark.slow
def test_pk17_a_real_job_for_the_only_lane_cancels_the_trial_and_never_overlaps_it(stack):
    """PK17 — 다른 컴퓨터의 하나뿐인 레인에서 시운전이 도는데 그 워커만 집을 수 있는 진짜 잡이
    들어온다. 시운전이 `cancelled` 가 된 뒤에 진짜 잡이 시작한다. 두 잡의 실행 구간이 겹치지
    않는다."""
    (stack.state / "slow").write_text("trial runs sleep\n")
    stack.start()
    stack.make_the_base()
    wait_until(lambda: stack.trials(), 40, "a trial of trialme on the other computer")
    (trial,) = stack.trials()
    wait_until(lambda: stack.job(trial.id)["state"] == "running", 40, "the trial to run")
    # 그 워커만 집을 수 있는 진짜 잡 — 풀 `lin` 에는 이 워커뿐이다
    real = stack.submit("linuxonly", stack.remote.main)
    done_real = stack.wait_terminal(real, timeout=60)
    assert done_real["state"] == "succeeded", done_real
    done_trial = stack.wait_terminal(trial.id)
    assert done_trial["state"] == "cancelled", done_trial
    assert done_trial["cancelled_by"] == "rcm:trial"
    assert when(done_trial["finished_at"]) <= when(done_real["started_at"]), (
        done_trial["finished_at"],
        done_real["started_at"],
    )
    assert done_real["ran_on"] == done_trial["ran_on"]  # 같은 워커의 하나뿐인 레인
