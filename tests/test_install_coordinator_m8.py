"""M8 PR5 — 코디네이터 역할 설치(docs/m8-workplan.md §4.7 · §4.16).

바깥 세계는 모두 `install.Env` 로 갈아 끼운다: 서비스 관리자, 가짜 `rcm setup`, 가짜 릴리스(
`m8_release_fixture.Release`), 손으로 미는 시계. 진짜 서비스 · 방화벽 도구 · 망에 닿지 않는다.
"""

from __future__ import annotations

import hashlib
import json
import os
import re
import sqlite3
import stat
import tomllib
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

import remote_ci_monitor
from m8_release_fixture import RCMW_ASSET, SUMS_ASSET, TARGET, Release
from remote_ci_monitor import cli, install, worker_binaries, worker_launch
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.config import load_server_config
from remote_ci_monitor.core import install as ci
from remote_ci_monitor.core import setup as core
from test_install_admin_m8 import FW, Host, wire
from test_install_m8 import VERSION, Rig
from test_setup import Fake as SetupFake
from test_setup import coordinator_args, go, read_toml

SERVER_LABEL = core.STANDARD_LABELS["server"]
TEMPLATE = cli.read_template("server.toml").decode("utf-8")
LINK_RE = re.compile(r"lt-[A-Za-z0-9_-]{43}")


class CoordRig(Rig):
    """코디네이터 역할로 설치하는 `Rig` — 가짜 setup 이 진짜 템플릿으로 `server.toml` 을 쓴다."""

    def __init__(self, tmp_path: Path, monkeypatch, *, platform: str = "darwin") -> None:
        self.release = Release()
        self.tools = tmp_path / "tools"
        self.tools.mkdir()
        self.data_dir = tmp_path / "rcm-data"
        self.binaries: Path | None = None  # None 이면 설치 프로그램이 World 로 준 폴더다
        self.port = 8787
        self.health_ok = True
        self.asked: list[str] = []
        super().__init__(tmp_path, monkeypatch)
        self.role = "coordinator-worker"
        self.env.platform = platform
        self.env.release_asset = self.release.fetch
        self.env.healthy = lambda config: self.health_ok
        self.env.ask = self._ask

    def _ask(self, prompt: str) -> str | None:
        self.asked.append(prompt)
        return None

    @property
    def manager_kind(self) -> str:
        return core.SYSTEMD if self.env.platform.startswith("linux") else core.LAUNCHD

    def make_tool(self, name: str) -> None:
        path = self.tools / name
        path.write_text("#!/bin/sh\n")
        path.chmod(0o755)

    def fake_setup(self, args: Any, world: Any) -> int:
        self.setup_calls.append(list(getattr(args, "_argv", [])))
        self.world = world
        if self.setup_code:
            return self.setup_code
        self.cfg.mkdir(parents=True, exist_ok=True)
        folder = self.binaries if self.binaries is not None else world.worker_binaries_dir
        text = core.server_toml(
            TEMPLATE,
            bind="0.0.0.0",
            port=self.port,
            data_dir=str(self.data_dir),
            lanes=1,
            advertise=True,
            worker_binaries_dir=None if folder is None else str(folder),
        )
        config = self.cfg / "server.toml"
        config.write_text(text, encoding="utf-8")
        kind = self.manager_kind
        rcm = self.root / "current" / "bin" / "rcm"
        log = core.log_dir(kind, self.home) / core.log_file_name(SERVER_LABEL)
        make = core.server_plist if kind == core.LAUNCHD else core.server_unit
        data = make(
            rcm=rcm,
            config=config,
            home=self.home,
            label=SERVER_LABEL,
            log=log,
            path=str(self.tools),
        )
        staged = core.staged_service_dir(config) / core.service_file_name(SERVER_LABEL, kind)
        staged.parent.mkdir(parents=True, exist_ok=True)
        staged.write_bytes(data)
        plan = rcm_setup.Plan(role=self.role, config=config, label=SERVER_LABEL)
        plan.data_dir = self.data_dir
        plan.service, plan.manager, plan.log = staged, kind, log
        world.on_written(plan)
        return 0

    @property
    def config(self) -> Path:
        return self.cfg / "server.toml"

    def binaries_folder(self) -> Path:
        return self.root / "worker-binaries"


@pytest.fixture
def rig(tmp_path, monkeypatch) -> CoordRig:
    return CoordRig(tmp_path, monkeypatch)


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


# ── IN101 · 메인 없음 → 메인 ──────────────────────────────────────────────────


def test_in101_no_coordinator_seen_makes_this_computer_the_coordinator(rig):
    # IN101 — 역할 없이 돌고, 묻지 않고, 서버 서비스가 올라가고, 끝에 로그인 링크 한 줄이다
    rig.release.publish(VERSION)
    assert rig.run() == 0, rig.text()
    assert all("--role" not in call for call in rig.setup_calls)
    marker = install.read_marker(rig.root)
    assert marker is not None and marker.role == "coordinator-worker"
    assert marker.label == SERVER_LABEL
    cfg = read_toml(rig.config)
    assert cfg["server"]["bind"] == "0.0.0.0"
    assert rig.manager.words("bootstrap"), rig.manager.names()
    assert rig.asked == []
    last = rig.out.getvalue().strip().splitlines()[-1]
    assert last.startswith("open this computer's web page (one use, 10 minutes): http://127.0.0.1:")
    assert "/#/token/lt-" in last


# ── IN66 · 「됐다」 는 이 판의 health 다 ──────────────────────────────────────


def test_in66_a_coordinator_that_never_answers_on_health_is_exit_one_with_a_line(rig):
    # IN66 — 서비스가 올라갔어도 60 초 동안 health 가 안 답하면 종료 1 과 코디네이터 진단 줄이다
    rig.health_ok = False
    rig.log_text = "Traceback: the server could not start"
    assert rig.run() == 1
    text = rig.text()
    assert "the coordinator did not answer on http://127.0.0.1:8787 within 60 seconds" in text
    assert "log:" in text and "the server could not start" in text
    assert rig.t >= 60


def test_in66_a_health_that_answers_with_another_version_is_not_done(rig):
    # IN66 — 이 판으로 답하는 경우에만 종료 0 이다
    rig.env.health_version = lambda config: "0.0.1"
    assert rig.run() == 1
    assert "did not answer" in rig.text()


def test_in66_a_health_that_answers_with_this_version_is_done(rig):
    rig.env.health_version = lambda config: VERSION
    assert rig.run() == 0, rig.text()


# ── IN51 · 뒷길: 묻지 못하면 --bind 가 필요하다 ──────────────────────────────


def test_in51_a_coordinator_role_without_a_bind_and_without_a_terminal_is_exit_two(
    rig, tmp_path, monkeypatch
):
    # IN51 — TTY 가 없고 --role coordinator 에 --bind 가 없으면 종료 2, 만든 설정 0
    xdg = tmp_path / "xdg-config"
    monkeypatch.setenv("HOME", str(rig.home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(xdg))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    for name in ("RCM_CONFIG", "RCM_SERVER", "RCM_TOKEN", "RCM_WORKER_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(rcm_setup, "account_home", lambda: tmp_path / "account-home")
    fake = SetupFake(services=lambda: [])
    rig.env.world = lambda: fake.world
    rig.env.setup_run = rcm_setup.run
    assert rig.run("--role", "coordinator") == 2, rig.text()
    assert not xdg.exists() or [p for p in xdg.rglob("*") if p.is_file()] == []
    assert rig.manager.words("bootstrap") == []


# ── IN47 · rcmw 두기 ─────────────────────────────────────────────────────────


def test_in47_setup_writes_worker_binaries_dir_when_the_world_names_one(rig, tmp_path, monkeypatch):
    # IN47 — `World.worker_binaries_dir` 가 새 server.toml 의 키가 된다(core.server_toml 의 인자)
    monkeypatch.setenv("HOME", str(rig.home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    monkeypatch.chdir(tmp_path)
    monkeypatch.setattr(rcm_setup, "account_home", lambda: tmp_path / "account-home")
    fake = SetupFake(services=lambda: [])
    fake.world.worker_binaries_dir = str(tmp_path / "wb")
    assert go(fake, *coordinator_args(tmp_path / "data")) == 0, fake.text
    written = read_toml(tmp_path / "xdg-config" / "rcm" / "server.toml")
    assert written["server"]["worker_binaries_dir"] == str(tmp_path / "wb")


def test_in47_the_matching_rcmw_and_its_sums_are_placed_and_the_check_row_is_ok(rig, monkeypatch):
    # IN47 — `<폴더>/<판>/aarch64-apple-darwin/rcmw` 와 `SHA256SUMS` 가 생기고 local rcmw 가 ok
    body = rig.release.publish(VERSION, b"the real rcmw bytes")
    assert rig.run() == 0, rig.text()
    folder = rig.binaries_folder()
    binary = folder / VERSION / TARGET / "rcmw"
    assert binary.read_bytes() == body
    assert stat.S_IMODE(binary.stat().st_mode) == 0o755
    assert (folder / VERSION / SUMS_ASSET).is_file()
    served, why = worker_binaries.judge(folder, VERSION, TARGET)
    assert served is not None and why is None
    assert read_toml(rig.config)["server"]["worker_binaries_dir"] == str(folder)
    monkeypatch.setattr(remote_ci_monitor, "__version__", VERSION)
    row = worker_binaries.local_rcmw_row(load_server_config(rig.config, environ={}))
    assert row is not None and row[1] is True, row
    assert (VERSION, RCMW_ASSET) in rig.release.requests


# ── IN48 · rcmw 지문 ─────────────────────────────────────────────────────────


def test_in48_an_rcmw_that_does_not_match_its_sums_line_is_not_placed(rig):
    # IN48 — 파일을 두지 않고 줄이 나오며 설치의 종료 코드는 그대로다
    rig.release.publish(VERSION, bad_sum=True)
    assert rig.run() == 0, rig.text()
    assert "Rust workers will run the Python worker" in rig.text()
    assert not (rig.binaries_folder() / VERSION).exists()


def test_in48_a_release_without_rcmw_leaves_the_python_worker_line_and_exit_zero(rig):
    # IN48 — 받지 못해도 같다(자산이 없다)
    assert rig.run() == 0, rig.text()
    assert "Rust workers will run the Python worker" in rig.text()
    assert not (rig.binaries_folder() / VERSION).exists()


# ── IN52 · 설치가 쓴 옛 server.toml ──────────────────────────────────────────


def test_in52_an_old_server_toml_without_the_key_gets_only_that_key(rig):
    # IN52 — 키가 `set_value` 로 들어가고 다른 바이트는 그대로다
    rig.cfg.mkdir(parents=True)
    old = core.server_toml(
        TEMPLATE,
        bind="0.0.0.0",
        port=8787,
        data_dir=str(rig.data_dir),
        lanes=1,
        advertise=True,
    )
    rig.config.write_text(old, encoding="utf-8")
    folder = rig.binaries_folder()
    notes = install.refresh_server_toml(rig.env, rig.config, service_path=str(rig.tools))
    assert notes == []
    new = rig.config.read_text(encoding="utf-8")
    before, after = old.splitlines(), new.splitlines()
    assert len(before) == len(after)
    changed = [(a, b) for a, b in zip(before, after, strict=True) if a != b]
    assert len(changed) == 1 and changed[0][1].startswith("worker_binaries_dir = ")
    assert read_toml(rig.config)["server"]["worker_binaries_dir"] == str(folder)


# ── IN122 · rcmw 자리 안전 ───────────────────────────────────────────────────


def test_in122_a_symlinked_binaries_folder_is_refused_with_no_write_behind_it(rig, tmp_path):
    # IN122 — 심링크 밑에는 쓰지 않고 까닭을 대며 설치의 종료 코드는 그대로다
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    link = tmp_path / "link"
    link.symlink_to(elsewhere)
    rig.binaries = link
    rig.release.publish(VERSION)
    assert rig.run() == 0, rig.text()
    assert list(elsewhere.rglob("*")) == []
    text = rig.text()
    assert "is a symbolic link" in text and "Rust workers will run the Python worker" in text


def test_in122_a_symlinked_version_folder_is_refused_too(rig, tmp_path):
    # IN122 — `<판>/` 이 심링크여도 같다
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    folder = tmp_path / "wb"
    folder.mkdir()
    (folder / VERSION).symlink_to(elsewhere)
    rig.binaries = folder
    rig.release.publish(VERSION)
    assert rig.run() == 0, rig.text()
    assert list(elsewhere.rglob("*")) == []
    assert "is a symbolic link" in rig.text()


def test_review1_low8_a_folder_swapped_for_a_link_after_the_mkdir_is_not_written_through(
    rig, monkeypatch
):
    # 만든 뒤 다시 본다 — mkdir 와 쓰기 사이에 심링크로 바뀐 자리에는 쓰지 않는다
    rig.release.publish(VERSION)
    elsewhere = rig.tmp / "elsewhere"
    elsewhere.mkdir()
    real_mkdir = Path.mkdir

    def swapping(self, *args, **kwargs):
        real_mkdir(self, *args, **kwargs)
        if self.name == TARGET and not self.is_symlink():
            self.rmdir()
            self.symlink_to(elsewhere)

    monkeypatch.setattr(Path, "mkdir", swapping)
    assert rig.run() == 0, rig.text()
    assert list(elsewhere.rglob("*")) == []
    assert "Rust workers will run the Python worker" in rig.text()


def test_in122_a_folder_owned_by_someone_else_is_refused(rig, monkeypatch, tmp_path):
    # IN122 — 다른 사용자 소유면 거절한다
    monkeypatch.setattr(install, "_mine", lambda st: False)
    folder = tmp_path / "wb"
    folder.mkdir()
    rig.binaries = folder
    rig.release.publish(VERSION)
    assert rig.run() == 0, rig.text()
    assert not (folder / VERSION).exists()
    assert "not yours" in rig.text()


# ── IN50 · 공개 target 없음 · 비회귀 ─────────────────────────────────────────


def test_in50_a_rust_worker_on_an_unpublished_target_still_stops_with_the_same_line(monkeypatch):
    # IN50 — Linux x86_64 에는 공개한 rcmw 가 없다: 지금의 한 줄 그대로다
    monkeypatch.setattr(worker_binaries, "host_target", lambda: "x86_64-unknown-linux-gnu")
    with pytest.raises(worker_launch.LaunchError) as caught:
        worker_launch.served_target()
    assert "no rcmw is published for x86_64-unknown-linux-gnu" in str(caught.value)


# ── IN109 · IN110 · 버전 프로브 ──────────────────────────────────────────────


def test_in109_probes_and_tools_of_the_found_programs_are_turned_on_and_the_rest_stay(rig):
    # IN109 — 서비스 PATH 에 있는 flutter · java 만 주석이 풀리고 node 는 주석 그대로다
    rig.make_tool("flutter")
    rig.make_tool("java")
    assert rig.run() == 0, rig.text()
    text = rig.config.read_text(encoding="utf-8")
    cfg = load_server_config(rig.config, environ={}, check_tools=False)
    assert {p.name for p in cfg.probes} == {"flutter", "java"}
    assert {"flutter", "java"} <= {t.name for t in cfg.tools}
    assert '# name = "node"' in text and '\nname = "node"' not in text
    assert [ln for ln in text.splitlines() if ln.startswith("##")] == [
        ln for ln in TEMPLATE.splitlines() if ln.startswith("##")
    ]
    assert "flutter, java" in rig.text() or "flutter" in rig.text()


def test_in109_enable_probes_unit_leaves_the_notes_and_the_unfound_blocks_alone():
    # IN109 — `core.setup.enable_probes` 한 함수: `#` 하나짜리 줄만 풀고 `##` 줄은 그대로
    out, enabled = core.enable_probes(TEMPLATE, lambda program: program in ("flutter", "java"))
    assert enabled == ["flutter", "java"]
    assert len(out.splitlines()) == len(TEMPLATE.splitlines())
    doc = tomllib.loads(out)
    assert [p["name"] for p in doc["probes"]] == ["flutter", "java"]
    assert any(t["name"] == "java" for t in doc["tools"])
    assert not any(t["name"] == "node" for t in doc.get("tools", []))


def test_in110_a_server_toml_with_a_probe_the_admin_wrote_is_left_as_it_is(rig):
    # IN110 — `[[probes]]` 가 이미 하나라도 있으면 바이트 그대로다
    rig.cfg.mkdir(parents=True)
    base = core.server_toml(
        TEMPLATE,
        bind="0.0.0.0",
        port=8787,
        data_dir=str(rig.data_dir),
        lanes=1,
        advertise=True,
        worker_binaries_dir=str(rig.binaries_folder()),
    )
    mine = base + '\n[[probes]]\nname = "mine"\nargv = ["true"]\n'
    rig.config.write_text(mine, encoding="utf-8")
    rig.make_tool("flutter")
    notes = install.refresh_server_toml(rig.env, rig.config, service_path=str(rig.tools))
    assert notes == []
    assert rig.config.read_text(encoding="utf-8") == mine


# ── IN132 · 방화벽 단계: 계획 때 읽고 되돌림이 없다 ──────────────────────────


def firewall_rig(tmp_path, monkeypatch, *, platform: str) -> tuple[CoordRig, Host]:
    rig = CoordRig(tmp_path, monkeypatch, platform=platform)
    host = Host(tmp_path)
    host.bins.update({FW, "/usr/sbin/ufw", "/usr/bin/loginctl"})
    host.probes[("loginctl", "show-user")] = (0, "Linger=yes\n")
    wire(rig, host)
    return rig, host


def test_in132_a_a_mac_with_the_firewall_on_gets_add_and_unblock_without_undo(
    tmp_path, monkeypatch
):
    # IN132 (a) — 서비스 python 의 실제 경로, 되돌림 없음, 상태 읽기가 sudo -v 보다 먼저
    rig, host = firewall_rig(tmp_path, monkeypatch, platform="darwin")
    host.probes[(FW, "--getglobalstate")] = (0, "Firewall is enabled. (State = 1)\n")
    assert rig.run() == 0, rig.text()
    real = os.path.realpath(rig.root / "current" / "bin" / "python")
    assert (FW, "--add", real) in host.cmds and (FW, "--unblockapp", real) in host.cmds
    assert not [c for c in host.cmds if c[0] == ci.RM_BIN]
    read = host.events.index(f"probe: {FW} --getglobalstate")
    assert read < host.events.index("sudo -v")


def test_in132_e_a_failed_firewall_step_removes_nothing_it_did_not_add(tmp_path, monkeypatch):
    # IN132 (e) — 허용이 끝까지 가지 못해도 방화벽에서 무엇을 지우는 되돌림은 돌지 않는다
    rig, host = firewall_rig(tmp_path, monkeypatch, platform="darwin")
    host.probes[(FW, "--getglobalstate")] = (0, "Firewall is enabled. (State = 1)\n")
    host.fail((FW, "--unblockapp"))
    rig.run()
    assert (FW, "--unblockapp") in [c[:2] for c in host.cmds]
    assert not [c for c in host.cmds if "--remove" in c or "delete" in c or ci.RM_BIN in c[0]]


def test_in132_b_a_mac_with_the_firewall_off_has_no_firewall_step(tmp_path, monkeypatch):
    # IN132 (b)
    rig, host = firewall_rig(tmp_path, monkeypatch, platform="darwin")
    host.probes[(FW, "--getglobalstate")] = (0, "Firewall is disabled. (State = 0)\n")
    assert rig.run() == 0, rig.text()
    assert host.cmds == [] and "sudo -v" not in host.events


def test_in132_c_ufw_enabled_in_the_injected_root_opens_the_port(tmp_path, monkeypatch):
    # IN132 (c) — Linux, `ENABLED=yes` 이면 `ufw allow <port>/tcp`
    rig, host = firewall_rig(tmp_path, monkeypatch, platform="linux")
    host.files["/etc/ufw/ufw.conf"] = "ENABLED=yes\n"
    assert rig.run() == 0, rig.text()
    assert ("/usr/sbin/ufw", "allow", "8787/tcp") in host.cmds


def test_in132_d_a_firewall_nobody_can_read_says_so_and_has_no_step(tmp_path, monkeypatch):
    # IN132 (d) — 읽을 수 없고 firewall-cmd 가 실패하면 단계가 없고 줄이 있다
    rig, host = firewall_rig(tmp_path, monkeypatch, platform="linux")
    host.probes[("firewall-cmd", "--state")] = (1, "FirewallD is not running\n")
    assert rig.run() == 0, rig.text()
    assert not [c for c in host.cmds if "ufw" in c[0] or "firewall-cmd" in c[0]]
    assert "could not tell whether a firewall is on" in rig.text()
    assert "8787/tcp" in rig.text()


# ── IN125 · IN158 · 코디네이터의 로그인 링크 ─────────────────────────────────


def login_rows(db: Path) -> list[tuple[str, dict[str, Any]]]:
    con = sqlite3.connect(db)
    try:
        rows = con.execute(
            "SELECT key, value FROM server_state WHERE key LIKE 'login_ticket:%'"
        ).fetchall()
    finally:
        con.close()
    return [(k, json.loads(v)) for k, v in rows]


def real_link(rig: CoordRig) -> None:
    rig.env.ticket_link = install.Env.ticket_link  # 진짜 표를 DB 에 쓰는 기본 함수


def test_in125_the_main_link_carries_a_ticket_never_a_token(rig):
    # IN125 — 루프백 링크 한 번, DB 에 admin 표 하나, 어디에도 표 값이 새지 않는다
    real_link(rig)
    assert rig.run() == 0, rig.text()
    out = rig.out.getvalue()
    found = LINK_RE.findall(out)
    assert len(found) == 1 and found[0] in out.strip().splitlines()[-1]
    ticket = found[0]
    assert ticket not in rig.err.getvalue()
    assert ticket not in rig.log_file()
    assert "sign-in link printed (ticket not logged)" in rig.log_file()
    assert all(ticket not in " ".join(sp.argv) for sp in rig.spawned)
    rows = login_rows(rig.data_dir / "rcm.sqlite3")
    assert [k for k, _ in rows] == ["login_ticket:" + sha(ticket.encode())]
    row = rows[0][1]
    assert row["kind"] == "admin" and row["from"] == ["local"] and row["parent"] is None
    assert f"http://127.0.0.1:8787/#/token/{ticket}" in out


def test_in158_a_headless_main_installed_over_ssh_gets_a_link_for_the_ssh_client(rig):
    # IN158 — 서버 IP 가 이 컴퓨터의 것이면 링크는 그 주소이고 표는 SSH 클라이언트 주소에도 열린다
    from remote_ci_monitor.server import _login_source_matches
    from remote_ci_monitor.store import Store

    real_link(rig)
    rig.env.environ["SSH_CONNECTION"] = "198.51.100.7 52000 192.0.2.20 22"
    rig.env.is_local = lambda address: address in ("192.0.2.20", "127.0.0.1")
    assert rig.run() == 0, rig.text()
    out = rig.out.getvalue()
    ticket = LINK_RE.findall(out)[0]
    assert f"http://192.0.2.20:8787/#/token/{ticket}" in out
    ((_, row),) = login_rows(rig.data_dir / "rcm.sqlite3")
    assert row["from"] == ["local", "198.51.100.7"]
    store = Store(rig.data_dir / "rcm.sqlite3")
    try:
        got = store.redeem_login_ticket(
            ticket, "198.51.100.7", _login_source_matches, datetime.now(UTC)
        )
    finally:
        store.close()
    assert got is not None


def test_in158_a_ssh_address_that_is_not_this_computers_falls_back_to_loopback_with_a_line(rig):
    # IN158 대조 — 서버 IP 가 이 컴퓨터의 것이 아니면 루프백 링크와 한 줄이다
    real_link(rig)
    rig.env.environ["SSH_CONNECTION"] = "198.51.100.7 52000 203.0.113.9 22"
    rig.env.is_local = lambda address: address == "127.0.0.1"
    assert rig.run() == 0, rig.text()
    out = rig.out.getvalue()
    ticket = LINK_RE.findall(out)[0]
    assert f"http://127.0.0.1:8787/#/token/{ticket}" in out
    assert "this link opens only on this computer" in rig.text()
    ((_, row),) = login_rows(rig.data_dir / "rcm.sqlite3")
    assert row["from"] == ["local"]


# ── 진짜 받기(`_real_release_asset`)는 urlopen 만 바꿔 끼워 본다 — 망에 닿지 않는다 ──────────────


class _Resp:
    def __init__(self, body: bytes) -> None:
        self.body = body

    def __enter__(self):
        return self

    def __exit__(self, *exc) -> None:
        return None

    def read(self, limit: int = -1) -> bytes:
        return self.body if limit < 0 else self.body[:limit]


def _fake_net(monkeypatch, assets: list[dict], files: dict[str, bytes]) -> list[str]:
    import urllib.request

    asked: list[str] = []

    def urlopen(request, timeout=0):
        url = getattr(request, "full_url", request)
        asked.append(url)
        if "api.github.com" in url:
            return _Resp(json.dumps({"assets": assets}).encode())
        return _Resp(files[url])

    monkeypatch.setattr(urllib.request, "urlopen", urlopen)
    return asked


def _asset(name: str, body: bytes, *, digest: bool = True, host: str | None = None) -> dict:
    prefix = host or install.RELEASE_PREFIX.format(version="9.9.9")
    row = {"name": name, "browser_download_url": prefix + name}
    if digest:
        row["digest"] = "sha256:" + sha(body)
    return row


def test_in48_the_real_fetch_takes_an_asset_only_when_the_api_digest_matches(monkeypatch):
    # IN48 — 받은 바이트의 지문이 릴리스 API 의 digest 와 맞아야 준다
    body = b"the worker"
    row = _asset(RCMW_ASSET, body)
    _fake_net(monkeypatch, [row], {row["browser_download_url"]: body})
    assert install._real_release_asset("9.9.9", RCMW_ASSET) == body
    _fake_net(monkeypatch, [row], {row["browser_download_url"]: b"swapped"})
    assert install._real_release_asset("9.9.9", RCMW_ASSET) is None


def test_in48_the_real_fetch_refuses_sums_without_a_digest_and_foreign_addresses(monkeypatch):
    # IN48 — SHA256SUMS 는 digest 가 없으면 못 믿는다 · 다른 주소의 자산은 받지 않는다
    body = b"sums"
    bare = _asset(SUMS_ASSET, body, digest=False)
    _fake_net(monkeypatch, [bare], {bare["browser_download_url"]: body})
    assert install._real_release_asset("9.9.9", SUMS_ASSET) is None
    foreign = _asset(RCMW_ASSET, body, host="https://evil.example/")
    asked = _fake_net(monkeypatch, [foreign], {foreign["browser_download_url"]: body})
    assert install._real_release_asset("9.9.9", RCMW_ASSET) is None
    assert foreign["browser_download_url"] not in asked
