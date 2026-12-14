"""M8 PR5 e2e — 진짜 서버 위에서 코디네이터를 올린다(§4.8, IN53 IN54 IN56 IN109 IN125).

서버는 진짜 `rcm serve` 프로세스고 토큰은 진짜 `rcm token` 이 만들며 상태는 진짜 `/api/status` 가
말한다. 서비스 관리자(`launchctl`)만 대역이다: 내리기는 그 서버 프로세스를 멈추고 올리기는 다시
띄운다. 릴리스는 `m8_release_fixture` 의 가짜다. 판 번호(`OLD` · `NEW`)는 시험용 가짜라 health 는
`current` 가 가리키는 판으로 답하게 갈아 끼웠다.
"""

from __future__ import annotations

import json
import os
import signal
import subprocess
import sys
import time
import urllib.request
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import install
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.store import Store
from test_e2e_worker import (  # noqa: F401 — 픽스처도 들여온다
    SLOWL_SCRIPT,
    Stack,
    clean_env,
    free_port,
    kill_group,
    make_stack,  # noqa: F401
    rcm,
    stack,
    tree,
    wait_until,
)
from test_install_coordinator_m8 import CoordRig
from test_install_m8 import VERSION

OLD, NEW = "1.0.0", "2.0.0"

IRREVERSIBLE = """
[[presets]]
name = "irrl"
pool = "linux"
concurrency_group = "store"
irreversible = true
argv = ["sh", "-c", '{script}']
timeout_seconds = 120
[presets.env]
RCM_MARK_DIR = "{marks}"
"""


class LiveRig(CoordRig):
    """진짜 서버 하나 위에서 코디네이터가 이미 깔려 있고 새 판의 줄을 실행하는 컴퓨터."""

    def __init__(self, tmp_path: Path, monkeypatch, st: Stack) -> None:
        super().__init__(tmp_path, monkeypatch)
        self.stack = st
        self.data_dir = st.server.data_dir
        self.port = st.server.port
        self.secrets: list[str] = []
        self.stopped_with: list[str] = []
        self.job_id: int | None = None
        monkeypatch.setattr(
            install,
            "SYSTEM",
            install.System(
                run=self.system_run,
                home=lambda: self.home,
                uid=lambda: 501,
                scan=lambda: rcm_setup.scan_services([self.home], {}),
            ),
        )
        self.env.version = OLD
        self.env.spawn = self.spawn_live
        self.env.health_version = self.health_version

    # ── 서비스 관리자 대역: 진짜 서버 프로세스를 멈추고 띄운다 ──
    def system_run(self, argv: Any) -> tuple[int, str]:
        words = list(argv)
        if words[:2] == ["launchctl", "bootout"]:
            if self.job_id is not None:
                self.stopped_with.append(self.stack.job(self.job_id)["state"])
            self.stack.server.stop()
        elif words[:2] == ["launchctl", "bootstrap"]:
            self.stack.server.start()
        elif words[:2] == ["launchctl", "print"]:
            return 113, "Could not find service"
        return 0, ""

    def health_version(self, config: Path) -> str | None:
        try:
            status, _ = self.stack.server.health()
        except OSError:
            return None
        link = self.root / "current"
        return os.path.basename(os.readlink(link)) if status == 200 and link.is_symlink() else None

    # ── 프로세스: `rcm token …` 만 진짜로 돈다. 나머지는 읽기도 대역이다 ──
    def spawn_live(self, sp: Any, on_line: Any = None) -> tuple[int, str]:
        argv = list(sp.argv)
        if argv[0].endswith("/venv/bin/rcm") and argv[1:2] == ["token"]:
            done = subprocess.run(
                argv,
                env={**self.stack.server.env},
                capture_output=True,
                text=True,
                timeout=60,
                stdin=subprocess.DEVNULL,
            )
            if argv[4] == "add" and done.returncode == 0:
                self.secrets.append(done.stdout.strip().splitlines()[0])
            return done.returncode, done.stdout + done.stderr
        return self.spawn(sp, on_line)

    def fake_build(self, root: Path, version: str, wheel: Path | None, python: str) -> None:
        super().fake_build(root, version, wheel, python)
        venv = root / "versions" / version / "venv"
        (venv / "pyvenv.cfg").write_text("home = /usr/bin\n")
        wrapper = venv / "bin" / "rcm"
        wrapper.write_text(f'#!/bin/sh\nexec "{sys.executable}" -m remote_ci_monitor.cli "$@"\n')
        wrapper.chmod(0o755)

    def everything_said(self) -> str:
        return self.text() + self.log_file()


@pytest.fixture
def live(tmp_path, monkeypatch, stack) -> LiveRig:  # noqa: F811
    folder = tmp_path / "rig"
    folder.mkdir()
    rig = LiveRig(folder, monkeypatch, stack)
    rig.release.publish(OLD)
    assert rig.run() == 0, rig.text()  # 첫 설치 — 진짜 서버가 올라간다
    rig.env.version = NEW
    rig.release.publish(NEW, b"the new rcmw")
    for stream in (rig.out, rig.err):
        stream.seek(0)
        stream.truncate()
    return rig


def add_irreversible(st: Stack) -> None:
    text = IRREVERSIBLE.format(script=SLOWL_SCRIPT, marks=st.marks)
    st.server.config.write_text(st.server.config.read_text() + text)


def upgrade_while_a_job_runs(live: LiveRig, tree: Path, preset: str) -> tuple[int, int]:  # noqa: F811
    """도는 잡 하나를 두고 올린다. 잡은 두 번째 기다림에서 취소한다 — 그 전에는 서버가 그대로다."""
    st = live.stack
    st.spawn_worker()
    jid = st.submit(tree, preset)
    live.job_id = jid
    st.wait_state(jid, ("running",), 20)
    st.wait_pid(jid)
    server_pid = st.server.proc.pid
    waited: list[int] = []

    def sleep(seconds: float) -> None:
        live.t += seconds
        assert st.server.proc.pid == server_pid and st.server.proc.poll() is None
        assert st.job(jid)["state"] in ("running", "cancelling", "cancelled")
        waited.append(1)
        if len(waited) == 2:
            done = rcm("cancel", str(jid), env=st.env)
            assert done.returncode == 0, done.stderr
        assert len(waited) < 600, "the job never left the queue"
        time.sleep(0.1)

    live.env.sleep = sleep
    assert live.run() == 0, live.text()
    assert len(waited) >= 2
    return jid, server_pid


def active_upgrade_tokens(live: LiveRig) -> tuple[list[str], list[str]]:
    store = Store(live.data_dir / "rcm.sqlite3")
    try:
        rows = [t for t in store.list_tokens() if t.name.startswith("rcm-install-upgrade-")]
    finally:
        store.close()
    return [t.name for t in rows if t.revoked_at is None], [t.name for t in rows]


@pytest.mark.slow
def test_in53_in56_a_running_job_is_never_restarted_under_and_the_token_leaves_no_trace(
    live,
    tree,  # noqa: F811
):
    # IN53 — 도는 잡이 끝나기 전에는 서버 pid 가 그대로다 · lost 가 0 이다
    # IN56 — 스스로 만든 토큰은 끝나면 활성 0, 출력 · 로그 · 일지에 값이 0 번이다
    jid, server_pid = upgrade_while_a_job_runs(live, tree, "slowl")
    st = live.stack
    assert live.stopped_with and live.stopped_with[0] != "running"
    assert st.server.proc.pid != server_pid  # 서비스는 잡이 끝난 뒤에야 다시 떴다
    assert st.wait_terminal(jid, 30)["state"] == "cancelled"
    assert not [j for j in st.status()["server"].get("jobs", []) if j.get("state") == "lost"]
    active, every = active_upgrade_tokens(live)
    assert active == [] and len(every) == 1
    assert len(live.secrets) == 1
    assert live.secrets[0] not in live.everything_said()
    assert not (live.root / "upgrade.json").exists()
    assert live.stack.server.health()[0] == 200
    assert os.path.basename(os.readlink(live.root / "current")) == NEW


@pytest.mark.slow
def test_in54_an_irreversible_job_is_waited_for_and_the_holds_stay(live, tree):  # noqa: F811
    # IN54 — 되돌릴 수 없는 잡이 돌면 그 밑에서 재시작하지 않고, 홀드는 올리기 뒤에도 그대로다
    st = live.stack
    st.server.stop()
    add_irreversible(st)
    st.server.start()
    holds_before = st.status()["irreversible_holds"]
    jid, server_pid = upgrade_while_a_job_runs(live, tree, "irrl")
    assert live.stopped_with and live.stopped_with[0] != "running"
    assert st.server.proc.pid != server_pid
    assert st.status()["irreversible_holds"] == holds_before
    assert st.wait_terminal(jid, 30)["state"] in ("cancelled", "failed")


@pytest.mark.slow
def test_in125_the_link_the_install_prints_opens_the_real_servers_web_page_once(live):  # noqa: F811
    # IN125 — 링크의 표를 진짜 서버가 한 번 받아 토큰으로 바꾸고 두 번째는 거절한다
    live.env.ticket_link = install.Env.ticket_link
    live.env.version = OLD
    assert live.run() == 0, live.text()
    out = live.out.getvalue()
    ticket = out.split("#/token/")[1].split()[0]
    url = live.stack.server.url + "/api/login"

    def post() -> int:
        req = urllib.request.Request(url, data=json.dumps({"ticket": ticket}).encode())
        req.add_header("Content-Type", "application/json")
        try:
            with urllib.request.urlopen(req, timeout=10) as resp:
                return resp.status
        except urllib.error.HTTPError as e:
            return e.code

    assert post() == 200
    assert post() == 403
    assert ticket not in live.err.getvalue() and ticket not in live.log_file()


@pytest.mark.slow
def test_in109_a_server_started_on_the_written_config_lists_the_found_programs(
    tmp_path, monkeypatch
):
    # IN109 — 설치가 쓴 server.toml 로 진짜 서버를 띄우면 `/worker/spec` 의 probes 에 둘이 있다
    folder = tmp_path / "rig"
    folder.mkdir()
    rig = CoordRig(folder, monkeypatch)
    rig.port = free_port()
    rig.make_tool("flutter")
    rig.make_tool("java")
    rig.release.publish(VERSION)
    assert rig.run() == 0, rig.text()
    home = tmp_path / "serve-home"
    home.mkdir()
    env = clean_env(home)
    config = str(rig.config)
    token = rcm("token", "--config", config, "add", "spec", "--worker", env=env).stdout.strip()
    log = (tmp_path / "serve.log").open("ab")
    proc = subprocess.Popen(
        [sys.executable, "-m", "remote_ci_monitor.cli", "serve", "--config", config],
        env=env,
        stdout=log,
        stderr=subprocess.STDOUT,
        start_new_session=True,
    )
    try:
        base = f"http://127.0.0.1:{rig.port}"

        def up() -> bool:
            try:
                with urllib.request.urlopen(base + "/api/health", timeout=2) as resp:
                    return resp.status == 200
            except OSError:
                return False

        wait_until(up, 30, "the server on the installer's config")
        req = urllib.request.Request(base + "/worker/spec")
        req.add_header("Authorization", f"Bearer {token}")
        with urllib.request.urlopen(req, timeout=10) as resp:
            doc: dict[str, Any] = json.loads(resp.read())
        names = {p["name"] for p in doc["probes"]}
        assert {"flutter", "java"} <= names and "node" not in names
    finally:
        proc.send_signal(signal.SIGTERM)
        try:
            proc.wait(timeout=15)
        except subprocess.TimeoutExpired:
            kill_group(proc.pid)
        log.close()
