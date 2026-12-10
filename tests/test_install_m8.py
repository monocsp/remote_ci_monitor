"""M8 PR3 — 설치 프로그램의 Python 쪽(docs/m8-workplan.md §4.1 · §4.2 · §4.10 · §4.16 · §4.17).

바깥 세계는 모두 `install.Env` 로 갈아 끼운다: 서비스 관리자(`install.SYSTEM`), 가짜 `rcm setup`,
가짜 venv 짓기, 손으로 미는 시계. 진짜 서비스 · 홈 · 망에 닿지 않는다.
"""

from __future__ import annotations

import fcntl
import io
import os
import stat
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import install
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.core import setup as core
from test_install_service_m8 import LABEL, planted, worker_service_bytes
from test_install_service_m8 import Fake as Manager
from test_worker_api import WorkerServer

VERSION = "9.9.9"
SECRETS = ("SECRET-TOKEN-VALUE", "SECRET-PAIR-VALUE", "ABCDE-FGHJK")


def need(name: str) -> Any:
    fn = getattr(install, name, None)
    assert fn is not None, f"install.{name} is missing"
    return fn


class Crash(BaseException):
    """단계 사이에서 프로세스가 죽는 것을 흉내 낸다."""


class Rig:
    def __init__(self, tmp_path: Path, monkeypatch) -> None:
        self.tmp = tmp_path
        self.home = tmp_path / "home"
        self.home.mkdir()
        self.root = self.home / ".local" / "share" / "rcm-install"
        self.lock = self.home / ".local" / "share" / "rcm-install.lock"
        self.cfg = self.home / ".config" / "rcm"
        self.manager = Manager(self.home)
        monkeypatch.setattr(install, "SYSTEM", self.manager.system())
        monkeypatch.setattr(rcm_setup, "SYSTEM_SERVICE_PLACES", (tmp_path / "system",))
        monkeypatch.setattr(rcm_setup, "account_home", lambda: None)
        self.t = 0.0
        self.out, self.err = io.StringIO(), io.StringIO()
        self.setup_calls: list[list[str]] = []
        self.role = "worker"
        self.setup_code = 0
        self.registered_at: float | None = 5.0
        self.log_text = ""
        self.hello_ok = True
        self.hello_calls = 0
        self.crash_at: str | None = None
        self.link_error: str | None = None
        self.jobs = False
        # PR4: 프로세스 · 사용자 도구 · doctor 의 대역 — 진짜 sudo · 방화벽 도구에 닿지 않는다
        self.spawned: list[Any] = []
        self.doctor_doc: dict[str, Any] | None = {
            "exit": 0,
            "probes": {},
            "to_install": [],
            "versions_unknown": [],
        }
        self.wheel = tmp_path / f"remote_ci_monitor-{VERSION}-py3-none-any.whl"
        self.wheel.write_bytes(b"not really a wheel")
        self.env = need("Env")(
            home=self.home,
            platform="darwin",
            environ={"HOME": str(self.home), "SHELL": "/bin/zsh", "PATH": "/usr/bin:/bin"},
            out=self.out,
            err=self.err,
            version=VERSION,
            world=lambda: rcm_setup.World(),
            setup_run=self.fake_setup,
            scan=lambda: rcm_setup.scan_services([self.home], {}),
            build_venv=self.fake_build,
            venv_version=self.venv_version,
            handover=lambda env, venv, argv: install.main(argv, env=env),
            clock=lambda: self.t,
            sleep=self.sleep,
            registered=self.registered,
            read_log=lambda path: self.log_text,
            hello=self.hello,
            ticket_link=self.ticket_link,
            jobs_running=lambda config: self.jobs,
            healthy=lambda config: True,
            spawn=self.spawn,
            doctor=lambda env, config: (0, self.doctor_doc),
            interactive=lambda: False,
            ask=lambda prompt: None,
            lexists=os.path.lexists,
            read_file=lambda path: None,
            trusted=lambda path: False,
            user=lambda: "tester",
            uid=lambda: 501,
        )

    # ── 대역 ──
    def spawn(self, spawn: Any, on_line: Any = None) -> tuple[int, str]:
        """읽기 전용 확인 · 관리자 · 사용자 도구 어느 것도 이 컴퓨터에서 돌지 않는다."""
        self.spawned.append(spawn)
        return 127, f"{spawn.argv[0]}: not found"

    def sleep(self, seconds: float) -> None:
        self.t += seconds

    def registered(self, config: Path) -> bool:
        return self.registered_at is not None and self.t >= self.registered_at

    def hello(self, config: Path) -> bool:
        self.hello_calls += 1
        return self.hello_ok

    def ticket_link(self, config: Path | None, env: Any) -> str:
        if self.link_error:
            raise install.LinkError(self.link_error)
        return "http://127.0.0.1:8787/#/token/lt-" + "A" * 43

    def venv_version(self, venv: Path) -> str | None:
        marker = venv / "VERSION"
        return marker.read_text().strip() if marker.exists() else None

    def fake_build(self, root: Path, version: str, wheel: Path | None, python: str) -> None:
        if self.crash_at == "venv":
            self.crash_at = None
            raise Crash("venv")
        venv = root / "versions" / version / "venv"
        (venv / "bin").mkdir(parents=True)
        (venv / "VERSION").write_text(version)
        for name in ("python", "rcm"):
            (venv / "bin" / name).write_text("#!/bin/sh\n")
            (venv / "bin" / name).chmod(0o755)

    def fake_setup(self, args: Any, world: Any) -> int:
        self.setup_calls.append(list(getattr(args, "_argv", [])))
        if self.crash_at == "setup":
            self.crash_at = None
            raise Crash("setup")
        if self.setup_code:
            return self.setup_code
        self.cfg.mkdir(parents=True, exist_ok=True)
        name = {"client": "client.toml", "worker": "worker.toml"}.get(self.role, "server.toml")
        config = self.cfg / name
        config.write_text(
            f'server = "http://c:1"\ntoken = "{SECRETS[0]}"\npair_secret = "{SECRETS[1]}"\n'
        )
        config.chmod(0o600)
        plan = rcm_setup.Plan(role=self.role, config=config)
        plan.files = [rcm_setup.Planned(config, b"", 0o600, "config")]
        if self.role != "client":
            kind = core.SYSTEMD if self.env.platform.startswith("linux") else core.LAUNCHD
            staged = core.staged_service_dir(config) / core.service_file_name(LABEL, kind)
            staged.parent.mkdir(parents=True, exist_ok=True)
            staged.write_bytes(worker_service_bytes(self.home, kind))
            plan.service, plan.manager, plan.label = staged, kind, LABEL
            plan.log = self.home / "Library" / "Logs" / "rcm" / "worker.log"
        world.on_written(plan)
        return 0

    # ── 부르기 ──
    def run(self, *argv: str, wheel: bool = True) -> int:
        return need("bootstrap")(list(argv), wheel=self.wheel if wheel else None, env=self.env)

    def text(self) -> str:
        return self.out.getvalue() + self.err.getvalue()

    def files(self, under: Path) -> list[str]:
        if not under.exists():
            return []
        return sorted(str(p.relative_to(under)) for p in under.rglob("*") if p.is_file())

    def log_file(self) -> str:
        path = self.root / "install.log"
        return path.read_text() if path.exists() else ""


@pytest.fixture
def rig(tmp_path, monkeypatch) -> Rig:
    return Rig(tmp_path, monkeypatch)


# ── 첫 설치 · 다시 실행 ───────────────────────────────────────────────────────


def test_a_worker_install_leaves_marker_current_service_and_link(rig):
    # IN26 의 단위 몫 — 표지 · current · 서비스 · ~/.local/bin/rcm
    assert rig.run() == 0, rig.text()
    marker = need("read_marker")(rig.root)
    assert marker is not None and marker.role == "worker" and marker.label == LABEL
    assert (rig.root / "current").is_symlink()
    assert (rig.root / "current" / "bin" / "rcm").exists()
    assert (rig.home / ".local" / "bin" / "rcm").is_symlink()
    assert core.install_path(LABEL, core.LAUNCHD, rig.home).exists()
    assert rig.manager.words("launchctl", "bootstrap")


def test_in27_the_worker_must_register_within_sixty_seconds(rig):
    # IN27
    rig.registered_at = None
    assert rig.run() == 1
    assert "did not register within 60 seconds" in rig.text()
    assert 59 <= rig.t <= 75


def test_in27_registering_in_time_exits_zero(rig):
    rig.registered_at = 20.0
    assert rig.run() == 0, rig.text()


def test_in37_a_local_network_block_that_never_clears_ends_with_the_settings_path(rig):
    # IN37 — 5 분 동안 허용이 없으면 일반 시간 초과 문장이 아니라 허용할 프로그램을 댄다
    rig.registered_at = None
    rig.log_text = "connect: No route to host"
    assert rig.run() == 1
    assert "System Settings > Privacy & Security > Local Network" in rig.text()
    assert "did not register within 60 seconds" not in rig.text()


def test_in105_a_blocked_worker_is_restarted_until_the_allow_arrives(rig):
    # IN105
    rig.registered_at = 75.0
    rig.log_text = "connect: No route to host"
    assert rig.run() == 0, rig.text()
    assert rig.manager.words("launchctl", "kickstart", "-k")


def test_in28_no_secret_reaches_the_terminal_the_log_or_a_command_line(rig):
    # IN28
    assert rig.run() == 0
    everything = rig.text() + rig.log_file() + " ".join(rig.manager.names())
    for secret in SECRETS:
        assert secret not in everything, secret


def test_in29_a_code_or_password_flag_is_a_usage_error_that_writes_nothing(rig):
    # IN29
    for flag in (["--code", "ABCDE-FGHJK"], ["--password", "x"], ["--token", "t"]):
        assert rig.run(*flag) == 2
    assert not rig.root.exists() and not rig.lock.exists()
    assert not rig.manager.calls


def test_in29_abbreviations_are_not_accepted(rig):
    assert rig.run("--rem") == 2
    assert not rig.root.exists()


def test_in38_a_client_writes_only_its_config_and_registers_nothing(rig):
    # IN38
    rig.role = "client"
    assert rig.run() == 0, rig.text()
    assert (rig.cfg / "client.toml").exists()
    assert not core.install_path(LABEL, core.LAUNCHD, rig.home).exists()
    assert not rig.manager.calls


def test_in143_a_new_worker_is_a_python_worker(rig):
    # IN143
    assert rig.run() == 0, rig.text()
    assert "implementation" not in (rig.cfg / "worker.toml").read_text()
    assert need("ci").WORKER_IMPLEMENTATION == "python"
    assert b"worker" in core.install_path(LABEL, core.LAUNCHD, rig.home).read_bytes()


def test_in33_running_the_line_again_changes_nothing_and_pairs_nothing(rig):
    # IN33
    assert rig.run() == 0, rig.text()
    before = {p: (rig.cfg / p).read_bytes() for p in rig.files(rig.cfg)}
    service = core.install_path(LABEL, core.LAUNCHD, rig.home).read_bytes()
    calls = len(rig.setup_calls)
    assert rig.run() == 0, rig.text()
    assert len(rig.setup_calls) == calls
    assert {p: (rig.cfg / p).read_bytes() for p in rig.files(rig.cfg)} == before
    assert core.install_path(LABEL, core.LAUNCHD, rig.home).read_bytes() == service


def test_in45_a_newer_line_on_an_installed_worker_leaves_current_and_the_service(rig):
    # IN45
    assert rig.run() == 0, rig.text()
    current = os.readlink(rig.root / "current")
    service = core.install_path(LABEL, core.LAUNCHD, rig.home).read_bytes()
    rig.env.version = "9.9.10"
    rig.wheel = rig.tmp / "remote_ci_monitor-9.9.10-py3-none-any.whl"
    rig.wheel.write_bytes(b"x")
    rig.manager.calls.clear()
    assert rig.run() == 0, rig.text()
    assert os.readlink(rig.root / "current") == current
    assert core.install_path(LABEL, core.LAUNCHD, rig.home).read_bytes() == service
    assert "follows the coordinator's version by itself" in rig.text()
    assert not rig.manager.words("launchctl", "bootstrap")


# ── 끊김 · 반쯤 지은 것 · 동시에 둘 ─────────────────────────────────────────


@pytest.mark.parametrize("where", ["venv", "setup"])
def test_in34_a_crash_between_steps_is_picked_up_by_running_the_line_again(rig, where):
    # IN34
    rig.crash_at = where
    with pytest.raises(Crash):
        rig.run()
    assert rig.run() == 0, rig.text()
    marker = need("read_marker")(rig.root)
    assert marker is not None and marker.role == "worker"
    assert not any(
        "pair_secret" in (rig.cfg / p).read_text() and "token" not in (rig.cfg / p).read_text()
        for p in rig.files(rig.cfg)
        if p.endswith(".toml")
    )


def test_in34_a_crash_after_mkdir_before_the_marker_leaves_an_empty_root_that_counts_as_none(rig):
    rig.root.mkdir(parents=True)
    assert rig.run() == 0, rig.text()


def test_in69_a_half_built_version_is_rebuilt(rig):
    # IN69
    half = rig.root / "versions" / VERSION
    half.mkdir(parents=True)
    (half / "junk").write_text("half")
    need("write_marker")(rig.root, need("ci").Marker(root=str(rig.root)))
    assert rig.run() == 0, rig.text()
    assert (half / ".rcm-install-ok").exists()
    assert not (half / "junk").exists()
    assert rig.venv_version(half / "venv") == VERSION


def test_in70_a_folder_without_a_marker_is_not_ours_and_stays_as_it_was(rig):
    # IN70
    rig.root.mkdir(parents=True)
    (rig.root / "mine.txt").write_text("keep me")
    assert rig.run() == 2
    assert rig.files(rig.root) == ["mine.txt"]
    assert (rig.root / "mine.txt").read_text() == "keep me"


def test_in119_a_root_that_is_a_symlink_is_refused_untouched(rig):
    # IN119
    target = rig.tmp / "elsewhere"
    target.mkdir()
    (target / "f").write_text("x")
    rig.root.parent.mkdir(parents=True)
    rig.root.symlink_to(target)
    assert rig.run() == 2
    assert rig.files(target) == ["f"]


def test_in118_the_lock_lives_next_to_the_root_not_inside_it(rig):
    # IN118
    assert rig.run() == 0, rig.text()
    assert rig.lock.exists()
    assert not (rig.root / "rcm-install.lock").exists()


def test_in118_a_crash_with_the_lock_taken_and_no_root_does_not_block_the_next_run(rig):
    rig.crash_at = "venv"
    with pytest.raises(Crash):
        rig.run()
    assert not (rig.root / "current").exists()  # 죽은 실행은 current 를 놓지 않았다
    assert rig.run() == 0, rig.text()
    assert (rig.root / "current").is_symlink()


def test_in78_a_second_install_while_one_holds_the_lock_stops_and_writes_nothing(rig):
    # IN78
    rig.lock.parent.mkdir(parents=True)
    fd = os.open(rig.lock, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        assert rig.run() == 1
    finally:
        os.close(fd)
    assert "another rcm-install is running here" in rig.text()
    assert not rig.root.exists()


# ── `current` · 옛 판 지우기 · ~/.local/bin/rcm ───────────────────────────────


def test_in120_current_is_swapped_atomically(rig, monkeypatch):
    # IN120 — current 를 지운 순간이 없다: rename 직전에 current 는 옛 판을 가리킨다
    assert rig.run() == 0, rig.text()
    seen: list[str | None] = []
    real = os.replace

    def spy(src, dst, *a, **k):
        if str(dst).endswith("/current"):
            seen.append(os.readlink(dst) if os.path.islink(dst) else None)
        return real(src, dst, *a, **k)

    monkeypatch.setattr(os, "replace", spy)
    rig.env.version = "9.9.10"
    rig.role = "worker"
    marker = need("read_marker")(rig.root)
    marker.role = None  # 새 판으로 다시 놓는 길을 타게 한다
    need("write_marker")(rig.root, marker)
    core.install_path(LABEL, core.LAUNCHD, rig.home).unlink()
    rig.wheel = rig.tmp / "remote_ci_monitor-9.9.10-py3-none-any.whl"
    rig.wheel.write_bytes(b"x")
    assert rig.run() == 0, rig.text()
    assert seen and all(s is not None for s in seen)


def test_in121_pruning_only_unlinks_a_version_that_is_a_link_to_outside(rig):
    # IN121
    assert rig.run() == 0, rig.text()
    outside = rig.tmp / "outside"
    outside.mkdir()
    (outside / "keep").write_text("k")
    (rig.root / "versions" / "0.0.1").symlink_to(outside)
    (rig.root / "versions" / "0.0.2").mkdir()
    need("prune_versions")(rig.root, VERSION, None)
    assert not (rig.root / "versions" / "0.0.1").exists()
    assert not (rig.root / "versions" / "0.0.1").is_symlink()
    assert (outside / "keep").read_text() == "k"
    assert not (rig.root / "versions" / "0.0.2").exists()
    assert (rig.root / "versions" / VERSION).exists()


def test_in72_a_foreign_rcm_link_is_left_alone_and_both_paths_are_named(rig):
    # IN72
    pipx = rig.tmp / "pipx" / "rcm"
    pipx.parent.mkdir()
    pipx.write_text("x")
    link = rig.home / ".local" / "bin" / "rcm"
    link.parent.mkdir(parents=True)
    link.symlink_to(pipx)
    assert rig.run() == 0, rig.text()
    assert os.readlink(link) == str(pipx)
    assert str(link) in rig.text() and str(rig.root) in rig.text()


# ── 넘겨받기 · 거절 ───────────────────────────────────────────────────────────


def test_in71_an_old_standard_worker_service_is_adopted_without_pairing(rig):
    # IN71 · IN175
    label = core.STANDARD_LABELS["worker"]
    old = planted(rig.home, core.LAUNCHD, label)
    old_bytes = old.read_bytes()
    assert rig.run() == 0, rig.text()
    assert rig.setup_calls == []
    kept = rig.root / "adopted-services" / old.name
    assert kept.read_bytes() == old_bytes
    new = core.install_path(label, core.LAUNCHD, rig.home)
    assert new.exists() and str(rig.root / "current" / "bin" / "rcm") in new.read_text()
    assert rig.manager.words("launchctl", "bootout")
    staged = core.staged_service_dir(rig.cfg / "worker.toml") / new.name
    assert staged.read_bytes() == new.read_bytes()


def test_in31_another_coordinator_service_is_refused_untouched(rig):
    # IN31
    rig.home.joinpath("Library", "LaunchAgents").mkdir(parents=True)
    path = rig.home / "Library" / "LaunchAgents" / "test.rcm.server.plist"
    config = rig.cfg / "server.toml"
    config.parent.mkdir(parents=True)
    config.write_text('[server]\ndata_dir = "' + str(rig.tmp / "data") + '"\n')
    path.write_bytes(
        core.server_plist(
            rcm=rig.home / "bin" / "rcm",
            config=config,
            home=rig.home,
            label="test.rcm.server",
            log=rig.tmp / "l.log",
            path="/bin",
        )
    )
    before = path.read_bytes()
    assert rig.run() == 1
    assert path.read_bytes() == before
    assert not rig.root.exists()


@pytest.mark.parametrize("which", ["server", "worker"])
def test_in98_a_standard_label_coordinator_is_not_adopted(rig, which):
    # 서버 서비스는 어느 표준 라벨을 달았든 워커로 읽히지 않는다
    label = core.STANDARD_LABELS[which]
    rig.home.joinpath("Library", "LaunchAgents").mkdir(parents=True)
    config = rig.cfg / "server.toml"
    config.parent.mkdir(parents=True)
    config.write_text('[server]\ndata_dir = "' + str(rig.tmp / "data") + '"\n')
    path = rig.home / "Library" / "LaunchAgents" / f"{label}.plist"
    path.write_bytes(
        core.server_plist(
            rcm=rig.home / "bin" / "rcm",
            config=config,
            home=rig.home,
            label=label,
            log=rig.tmp / "l.log",
            path="/bin",
        )
    )
    before = path.read_bytes()
    assert rig.run() == 1
    assert path.read_bytes() == before and not rig.root.exists()
    assert not rig.manager.calls


def test_in60_an_editable_service_is_refused_with_exit_two_and_no_restart(rig):
    # IN60
    checkout = rig.tmp / "checkout"
    (checkout / "src").mkdir(parents=True)
    venv = rig.tmp / "svc-venv"
    (venv / "bin").mkdir(parents=True)
    (venv / "bin" / "rcm").write_text("x")
    path = planted(rig.home, core.LAUNCHD, core.STANDARD_LABELS["worker"])
    real = rcm_setup.scan_services

    def scan():
        found = real([rig.home], {})
        import dataclasses

        return [dataclasses.replace(s, checkout=checkout, venv=venv) for s in found]

    rig.env.scan = scan
    before = path.read_bytes()
    assert rig.run() == 2
    assert path.read_bytes() == before
    assert not rig.manager.calls and not rig.root.exists()


# ── 막힘과 찾기(M9 의 판정을 진짜로 돌린다) ───────────────────────────────────


def test_in80_in81_the_role_is_never_passed_by_the_installer(rig):
    # IN81 — 설치 프로그램은 사람이 주지 않으면 `--role` 을 setup 에 넘기지 않는다
    captured: list[Any] = []

    def spy(args: Any, world: Any) -> int:
        captured.append(args)
        return 2

    rig.env.setup_run = spy
    assert rig.run() == 2
    assert captured[0].role is None
    assert captured[0].knock is True
    assert len(captured) == 1


def test_in80_a_blocked_search_that_clears_knocks_the_one_coordinator_without_reading_stdin(
    rig, monkeypatch, tmp_path
):
    # IN80 — 설치 프로그램이 부른 진짜 setup 이 M9 의 판정을 그대로 돈다
    from test_setup_first_install import BLOCKED
    from test_setup_knock import Fake as WorldFake
    from test_setup_knock import KnockServer
    from test_setup_pick_m8 import Search, Stdin, found, tty

    monkeypatch.setenv("HOME", str(rig.home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    monkeypatch.setattr(rcm_setup, "account_home", lambda: rig.home)
    stdin = Stdin()
    fake = tty(stdin=stdin)
    assert isinstance(fake, WorldFake)
    server = KnockServer(fake)
    try:
        fake.world.search = Search(BLOCKED, BLOCKED, found(server.url))
        rig.env.world = lambda: fake.world
        rig.env.setup_run = rcm_setup.run
        rig.role = "worker"
        assert rig.run() == 0, rig.text() + fake.text
        assert stdin.reads == 0
        assert server.knocks
        assert not (tmp_path / "xdg-config" / "rcm" / "server.toml").exists()
    finally:
        server.close()


def test_in81_a_search_that_stays_blocked_with_no_terminal_is_exit_two_and_never_a_coordinator(
    rig, monkeypatch, tmp_path
):
    # IN81
    from test_setup_first_install import BLOCKED
    from test_setup_knock import Fake as WorldFake
    from test_setup_pick_m8 import Search

    monkeypatch.setenv("HOME", str(rig.home))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    monkeypatch.setattr(rcm_setup, "account_home", lambda: rig.home)
    fake = WorldFake()
    fake.world.search = Search(BLOCKED)
    calls: list[Any] = []

    def run(args, world):
        calls.append(args)
        return rcm_setup.run(args, world)

    rig.env.world = lambda: fake.world
    rig.env.setup_run = run
    assert rig.run() == 2, rig.text() + fake.text
    assert len(calls) == 1 and calls[0].role is None
    assert not (tmp_path / "xdg-config" / "rcm" / "server.toml").exists()
    assert not core.install_path(LABEL, core.LAUNCHD, rig.home).exists()


def test_in36_a_launchd_that_cannot_load_the_service_ends_with_one_and_keeps_the_files(rig):
    # IN36
    rig.manager.fail["launchctl bootstrap gui/501"] = (5, "Bootstrap failed: 5")
    assert rig.run() == 1
    assert "log in on this Mac's screen and run this line again" in rig.text()
    assert (rig.cfg / "worker.toml").exists()
    assert core.install_path(LABEL, core.LAUNCHD, rig.home).exists()


def test_in35_a_setup_that_issued_a_token_but_could_not_save_it_ends_with_one(rig):
    # IN35 — setup 자신의 문구와 종료 코드가 그대로 나간다. 설치 프로그램은 서비스를 올리지 않는다
    rig.setup_code = 1
    assert rig.run() == 1
    assert not rig.manager.calls
    assert not (rig.cfg / "worker.toml").exists()


def test_a_given_role_and_server_are_passed_through_to_setup(rig):
    captured: list[Any] = []
    rig.env.setup_run = lambda args, world: captured.append(args) or 2
    rig.run("--role", "worker", "--server", "http://c:1", "--pool", "p", "--lanes", "2")
    args = captured[0]
    assert (args.role, args.server, args.pool, args.lanes) == ("worker", "http://c:1", "p", 2)


# ── 지우기 ────────────────────────────────────────────────────────────────────


def test_in99_remove_takes_down_the_service_and_the_root_but_keeps_the_config(rig):
    # IN99
    assert rig.run() == 0, rig.text()
    rig.manager.calls.clear()
    assert rig.run("--remove") == 0, rig.text()
    assert rig.manager.words("launchctl", "bootout")
    assert not core.install_path(LABEL, core.LAUNCHD, rig.home).exists()
    assert not rig.root.exists()
    assert not (rig.home / ".local" / "bin" / "rcm").is_symlink()
    assert (rig.cfg / "worker.toml").exists()


def test_in100_remove_without_a_marker_does_nothing_and_exits_two(rig):
    # IN100
    rig.root.mkdir(parents=True)
    (rig.root / "mine").write_text("x")
    assert rig.run("--remove") == 2
    assert rig.files(rig.root) == ["mine"]
    assert not rig.manager.calls


def test_in100_remove_run_from_the_venv_without_a_marker_does_nothing_either(rig):
    # IN100 — `python -m remote_ci_monitor.install --remove` 로 곧바로 부른 길도 표지를 본다
    rig.root.mkdir(parents=True)
    (rig.root / "mine").write_text("x")
    assert need("main")(["--remove"], env=rig.env) == 2
    assert rig.files(rig.root) == ["mine"]
    assert not rig.manager.calls


def test_in149_a_coordinator_with_running_jobs_is_not_removed(rig):
    # IN149
    rig.role = "coordinator-worker"
    assert rig.run() == 0, rig.text()
    rig.jobs = True
    rig.manager.calls.clear()
    assert rig.run("--remove") == 1
    assert "pause it and run --remove again" in rig.text()
    assert not rig.manager.calls
    assert rig.root.exists() and core.install_path(LABEL, core.LAUNCHD, rig.home).exists()


# ── PATH 줄 ───────────────────────────────────────────────────────────────────


def test_in131_the_path_line_is_written_once_and_removed_with_the_rest_untouched(rig):
    # IN131
    rig.role = "client"
    rc = rig.home / ".zshrc"
    rc.write_text("alias a=b\n")
    assert rig.run() == 0, rig.text()
    assert rc.read_text().count("# added by rcm-install") == 1
    assert rig.run() == 0
    assert rc.read_text().count("# added by rcm-install") == 1
    assert "~/.local/bin/rcm" in rig.text().replace(str(rig.home), "~")
    assert "open a new terminal to use rcm" in rig.text()
    assert rig.run("--remove") == 0
    assert rc.read_text() == "alias a=b\n"


def test_in131_a_worker_on_linux_with_bash_gets_the_same_line(rig):
    rig.env.platform = "linux"
    rig.env.environ["SHELL"] = "/bin/bash"
    assert rig.run() == 0, rig.text()
    assert (rig.home / ".bashrc").read_text().count("# added by rcm-install") == 1


def test_a_path_that_already_has_the_folder_gets_no_line(rig):
    rig.env.environ["PATH"] = f"{rig.home}/.local/bin:/usr/bin"
    assert rig.run() == 0, rig.text()
    assert not (rig.home / ".zshrc").exists()


# ── 웹 링크 ───────────────────────────────────────────────────────────────────


def test_the_link_goes_to_stdout_and_the_log_says_only_that_it_was_printed(rig):
    # IN125 의 몫
    assert rig.run() == 0, rig.text()
    assert "/#/token/lt-" in rig.out.getvalue()
    assert "lt-" not in rig.log_file()
    assert "sign-in link printed (ticket not logged)" in rig.log_file()


def test_a_link_that_cannot_be_made_says_why_and_keeps_the_exit_code(rig):
    rig.link_error = "the coordinator did not answer"
    assert rig.run() == 0, rig.text()
    assert "could not make the sign-in link (the coordinator did not answer)" in rig.text()
    assert "run rcm web on this computer later" in rig.text()


# ── `rcm web`(IN129 · IN130) ─────────────────────────────────────────────────


@pytest.fixture
def server(tmp_path):
    s = WorkerServer(tmp_path)
    yield s
    s.close()


def worker_config(server: WorkerServer, tmp_path: Path, name: str = "build-02") -> Path:
    path = tmp_path / "cfg" / "worker.toml"
    path.parent.mkdir(exist_ok=True)
    path.write_text(
        f'server = "http://127.0.0.1:{server.port}"\ntoken = "{server.tokens[name]}"\n'
        'pool = "default"\nlanes = 1\n'
    )
    path.chmod(0o600)
    return path


def ticket_of(link: str) -> str:
    assert "#/token/" in link, link
    return link.split("#/token/", 1)[1]


def test_in129_a_worker_gets_a_client_token_named_after_itself(server, tmp_path):
    # IN129
    config = worker_config(server, tmp_path)
    link = need("make_link")(config, environ={})
    assert link.startswith(f"http://127.0.0.1:{server.port}/#/token/lt-")
    status, body = server.req("POST", "/api/login", json_body={"ticket": ticket_of(link)})
    assert status == 200 and body["name"] == "build-02-web"
    status, who = server.req("GET", "/api/whoami", token=body["token"])
    assert status == 200
    assert body["token"] not in link and server.tokens["build-02"] not in link


def test_in130_a_second_link_replaces_the_first_browser_token(server, tmp_path):
    # IN130
    config = worker_config(server, tmp_path)
    first = ticket_of(need("make_link")(config, environ={}))
    _, one = server.req("POST", "/api/login", json_body={"ticket": first})
    second = ticket_of(need("make_link")(config, environ={}))
    _, two = server.req("POST", "/api/login", json_body={"ticket": second})
    assert one["name"] == two["name"]
    assert server.req("GET", "/api/whoami", token=one["token"])[0] == 401
    assert server.req("GET", "/api/whoami", token=two["token"])[0] == 200


def test_in130_a_server_config_makes_a_loopback_admin_link(tmp_path):
    # IN130
    data = tmp_path / "data"
    config = tmp_path / "cfg" / "server.toml"
    config.parent.mkdir()
    config.write_text(f'[server]\nport = 8799\ndata_dir = "{data}"\n')
    link = need("make_link")(config, environ={})
    assert link.startswith("http://127.0.0.1:8799/#/token/lt-")


def test_a_config_that_does_not_exist_is_a_link_error(tmp_path):
    with pytest.raises(need("LinkError")):
        need("make_link")(tmp_path / "nope.toml", environ={})


def test_rcm_web_prints_the_link_and_exits_zero(server, tmp_path, capsys):
    from remote_ci_monitor import cli

    config = worker_config(server, tmp_path)
    assert cli.main(["web", "--config", str(config)]) == 0
    out = capsys.readouterr().out
    assert out.startswith("open this computer's web page (one use, 10 minutes): http://127.0.0.1:")
    assert "/#/token/lt-" in out and server.tokens["build-02"] not in out


def test_rcm_web_without_any_config_says_why_and_exits_one(tmp_path, capsys, monkeypatch):
    from remote_ci_monitor import cli

    monkeypatch.setenv("HOME", str(tmp_path / "empty"))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "empty" / "xdg"))
    assert cli.main(["web"]) == 1
    assert "could not make the sign-in link" in capsys.readouterr().err


def test_the_real_venv_builder_installs_a_wheel_and_reports_its_version(tmp_path):
    # IN69 의 진짜 몫 — 가짜가 아닌 `python -m venv` 와 `pip install --no-index` 가 한 번 돈다
    import sys
    import zipfile

    wheel = tmp_path / "remote_ci_monitor-9.9.9-py3-none-any.whl"
    dist = "remote_ci_monitor-9.9.9.dist-info"
    with zipfile.ZipFile(wheel, "w") as z:
        z.writestr("remote_ci_monitor/__init__.py", '__version__ = "9.9.9"\n')
        z.writestr(
            f"{dist}/METADATA", "Metadata-Version: 2.1\nName: remote-ci-monitor\nVersion: 9.9.9\n"
        )
        z.writestr(
            f"{dist}/WHEEL",
            "Wheel-Version: 1.0\nGenerator: test\nRoot-Is-Purelib: true\nTag: py3-none-any\n",
        )
        z.writestr(
            f"{dist}/RECORD",
            f"remote_ci_monitor/__init__.py,,\n{dist}/METADATA,,\n{dist}/WHEEL,,\n{dist}/RECORD,,\n",
        )
    root = tmp_path / "root"
    (root / "versions" / "9.9.9").mkdir(parents=True)
    need("_real_build_venv")(root, "9.9.9", wheel, sys.executable)
    assert need("_real_venv_version")(root / "versions" / "9.9.9" / "venv") == "9.9.9"


def test_in167_the_exchange_deadline_is_proved_by_the_node_suite(tmp_path):
    # IN167 — 끝나지 않는 가짜 fetch 와 손으로 미는 시계는 node 단위 시험이 본다. 여기서는 그 시험을
    # 이름으로 골라 돌려 pytest 쪽 추적표에도 서게 한다. node 가 없으면 건너뛴다
    import shutil
    import subprocess

    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    suite = Path(__file__).parent / "web" / "login_exchange_m8.test.js"
    done = subprocess.run(
        [node, "--test", "--test-name-pattern=IN167", str(suite)],
        capture_output=True,
        text=True,
        timeout=60,
    )
    assert done.returncode == 0, done.stdout + done.stderr
    assert "# pass 1" in done.stdout, done.stdout


def test_the_private_mode_of_the_marker_and_the_log(rig):
    assert rig.run() == 0, rig.text()
    for name in ("rcm-install.json", "install.log"):
        mode = stat.S_IMODE((rig.root / name).stat().st_mode)
        assert mode & 0o077 == 0, name
