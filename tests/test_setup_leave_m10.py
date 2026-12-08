"""M10 PR1 — `rcm setup` 이 끊은 설정과 만나는 길(docs/m10-workplan.md §13 4 · 15 · 24 · 25 행).

설정 잠금 · 끊은 설정은 다시 짝지을 때 `--force` 없이 바꾸고 · 서비스 하나에만 예외를 둔 거절 ·
macOS 시작 줄의 `launchctl enable`. 바깥 세계는 가짜 `World`(`test_setup.Fake`)다 — 진짜
`launchctl` · `systemctl` 은 부르지 않는다.
"""

from __future__ import annotations

import contextlib
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import config_lock, leave_marker, setup
from remote_ci_monitor.core import setup as core
from test_setup import Fake, go, read_toml

TOKEN = "tok-old-aaaaaaaa"
ARGV = [
    "--role",
    "worker",
    "--pool",
    "p1",
    "--lanes",
    "2",
    "--label",
    "test.rcm.worker",
    "--server",
    "http://10.0.0.5:18790",
    "--yes",
]


@pytest.fixture
def home(tmp_path, monkeypatch) -> Path:
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    for name in ("RCM_CONFIG", "RCM_SERVER", "RCM_TOKEN", "RCM_WORKER_TOKEN"):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    places = tuple(tmp_path / "sys" / n for n in ("LaunchAgents", "LaunchDaemons", "system"))
    monkeypatch.setattr(setup, "SYSTEM_SERVICE_PLACES", places)
    monkeypatch.setattr(setup, "account_home", lambda: tmp_path / "account-home")
    return h


@pytest.fixture
def cfg(home, tmp_path) -> Path:
    return tmp_path / "xdg-config" / "rcm"


def put_old_worker(cfg: Path, tmp_path: Path, *, state: str | None, token: str = TOKEN) -> Path:
    """이미 있는 `worker.toml` 과 그 `data_dir` 의 끊기 표식."""
    data = tmp_path / "worker-data"
    data.mkdir(parents=True, exist_ok=True)
    cfg.mkdir(parents=True, exist_ok=True)
    path = cfg / "worker.toml"
    path.write_text(
        f'server = "http://old:8787"\ndata_dir = "{data}"\ntoken = "{token}"\n', encoding="utf-8"
    )
    path.chmod(0o600)
    if state is not None:
        err = leave_marker.write_marker(
            data,
            server="http://old:8787",
            name="build-01",
            token_sha256=leave_marker.token_sha256(TOKEN),
            at="2026-12-08T09:00:00Z",
            state=state,
            proven=None,
        )
        assert err is None
    return path


# ── 15 행 — 끊은 설정은 `--force` 없이 바꾼다 ───────────────────────────────────


def test_lv164_a_left_worker_toml_is_replaced_without_force(cfg, tmp_path):
    path = put_old_worker(cfg, tmp_path, state="left")
    fake = Fake()
    assert go(fake, *ARGV) == 0
    doc = read_toml(path)
    assert doc["server"] == "http://10.0.0.5:18790" and "token" not in doc


@pytest.mark.parametrize("state", ["leaving", None])
def test_lv164_a_worker_toml_that_has_not_left_still_needs_force(cfg, tmp_path, state):
    path = put_old_worker(cfg, tmp_path, state=state)
    before = path.read_bytes()
    fake = Fake()
    assert go(fake, *ARGV) == 1
    assert "exists — pass --force config" in fake.err.getvalue()
    assert path.read_bytes() == before


def test_lv172_the_knock_check_before_the_claim_does_not_count_a_left_config_as_appeared(
    cfg, tmp_path
):
    """`--knock` 은 claim 직전에 「그 사이 생긴 파일」을 다시 본다 — 끊은 설정은 새로 생긴 것이
    아니다(§13 15 행). 끊은 설정이 아니면 그 파일이 막는다."""
    import argparse

    path = put_old_worker(cfg, tmp_path, state="left")
    plan = setup.Plan(role="worker", config=path)
    plan.files.append(setup.Planned(path, b"", 0o600, "config"))
    args = argparse.Namespace(force=None)
    assert setup._appeared(args, plan) == []
    leave_marker.remove_marker(tmp_path / "worker-data")  # 표식이 없으면 막는다
    assert [f.path for f in setup._appeared(args, plan)] == [path]


def test_lv164_a_marker_of_another_token_does_not_make_the_config_free(cfg, tmp_path):
    path = put_old_worker(cfg, tmp_path, state="left", token="tok-new-bbbbbbbb")
    fake = Fake()
    assert go(fake, *ARGV) == 1
    assert "exists" in fake.err.getvalue() and path.exists()


def test_lv164_a_staged_service_copy_of_the_left_config_is_replaced_too(cfg, tmp_path):
    put_old_worker(cfg, tmp_path, state="left")
    assert go(Fake(), *ARGV) == 0
    staged = cfg / "service" / "test.rcm.worker.plist"
    first = staged.read_bytes()
    # 또 끊은 설정이 되었다 — 준비된 사본도 `--force service` 없이 바뀐다
    put_old_worker(cfg, tmp_path, state="left")
    fake = Fake()
    assert go(fake, *ARGV, "--lanes", "3") == 0, fake.err.getvalue()
    assert "exists" not in fake.err.getvalue()
    assert staged.read_bytes() == first  # 같은 바이트를 다시 썼다 — `--force service` 는 없었다


# ── 24 행 — 서비스 하나에만 예외를 둔 거절 ──────────────────────────────────────


def service_of(config: Path, **kw: Any) -> core.RcmService:
    base = dict(
        name="lbl",
        file=Path("/s/lbl.plist"),
        names=("lbl",),
        config=config,
        data_dir=Path("/d"),
        venv=Path("/v"),
        checkout=Path("/k"),
        data=b"x",
    )
    base.update(kw)
    return core.RcmService(**base)


def refusal(svc, targets, **kw: Any):
    args: dict[str, Any] = dict(
        label="lbl",
        written=(b"x",),
        force_service=False,
        fold_case=False,
        installed=svc.file,
    )
    args.update(kw)
    return core.production_refusal([svc], targets, **args)


def test_lv165_the_service_that_reads_a_left_config_is_free_of_the_config_and_label_checks():
    cfg = Path("/c/worker.toml")
    svc = service_of(cfg)
    assert refusal(svc, {"--config": cfg}) is not None  # 지금까지의 규칙
    assert refusal(svc, {"--config": cfg}, left_config=cfg) is None


def test_lv165_the_exception_needs_all_five_conditions():
    cfg = Path("/c/worker.toml")
    other = Path("/c/other.toml")
    # (1) 그 서비스가 읽는 설정이 이번에 쓸 설정이 아니다
    assert refusal(service_of(other), {"--config": cfg}, left_config=cfg) is not None
    assert refusal(service_of(cfg), {"--config": cfg}, left_config=other) is not None
    # (3) 사용자 자리가 아니다(설치 자리가 다르다)
    assert (
        refusal(service_of(cfg), {"--config": cfg}, left_config=cfg, installed=Path("/x"))
        is not None
    )
    # (4) 이름표가 이번 실행의 것이 아니다
    assert refusal(service_of(cfg), {"--config": cfg}, left_config=cfg, label="zzz") is not None
    # (5) 서비스 파일의 바이트가 setup 이 쓴 것이 아니다
    assert refusal(service_of(cfg), {"--config": cfg}, left_config=cfg, written=(b"y",)) is not None


def test_lv165_the_exception_does_not_free_the_services_other_pieces():
    cfg = Path("/c/worker.toml")
    svc = service_of(cfg)
    for flag, target in (
        ("--service-file", svc.file),
        ("--data-dir", Path("/d/inner")),
        ("--config", Path("/v/x")),
        ("--service-file", Path("/k/y")),
    ):
        assert refusal(svc, {flag: target}, left_config=cfg) is not None, (flag, target)


def test_lv165_a_service_that_cannot_be_read_still_refuses():
    cfg = Path("/c/worker.toml")
    broken = service_of(cfg, problem="cannot read it")
    assert refusal(broken, {"--config": cfg}, left_config=cfg) is not None


# ── 25 행 — macOS 시작 줄의 enable ───────────────────────────────────────────────


def lines(worker: bool, manager: str = core.LAUNCHD, **kw: Any) -> list[str]:
    return core.install_commands(
        manager,
        staged=Path("/c/service/lbl.plist"),
        installed=Path("/h/LaunchAgents/lbl.plist"),
        label="lbl",
        log=Path("/l/lbl.log"),
        uid=501,
        worker=worker,
    )


def test_lv166_a_worker_start_line_enables_the_label_before_it_bootstraps():
    # LV179
    start = lines(True)[-1]
    assert "launchctl enable gui/501/lbl && launchctl bootstrap gui/501" in start
    assert start.index("launchctl enable") < start.index("launchctl bootstrap")


def test_lv166_the_other_roles_and_systemd_lines_are_the_same_bytes_as_before():
    assert lines(False) == core.install_commands(
        core.LAUNCHD,
        staged=Path("/c/service/lbl.plist"),
        installed=Path("/h/LaunchAgents/lbl.plist"),
        label="lbl",
        log=Path("/l/lbl.log"),
        uid=501,
    )
    assert "enable gui" not in " ".join(lines(False))
    assert lines(True, core.SYSTEMD) == lines(False, core.SYSTEMD)


def test_lv166_the_replace_sequence_gets_its_own_enable_line():
    # LV179
    base = dict(
        staged=Path("/c/service/lbl.plist"),
        installed=Path("/h/LaunchAgents/lbl.plist"),
        label="lbl",
        uid=501,
    )
    plain = core.replace_commands(core.LAUNCHD, **base)
    worker = core.replace_commands(core.LAUNCHD, worker=True, **base)
    assert len(worker) == len(plain) + 1
    at = [i for i, line in enumerate(worker) if line.startswith("launchctl enable")]
    assert at == [len(worker) - 2] and worker[-1].startswith("launchctl bootstrap")
    assert core.replace_commands(core.SYSTEMD, worker=True, **base) == core.replace_commands(
        core.SYSTEMD, **base
    )


def test_lv166_a_worker_setup_prints_the_enable_line_and_a_server_setup_does_not(cfg, tmp_path):
    # LV179
    fake = Fake()
    assert go(fake, *ARGV) == 0
    assert "launchctl enable" in fake.text


# ── 4 행 — 설정 잠금 ─────────────────────────────────────────────────────────────


class Spy:
    def __init__(self, monkeypatch):
        self.log: list[str] = []
        spy = self

        @contextlib.contextmanager
        def hold(config, **kw):
            spy.log.append(f"lock {config.name}")
            try:
                yield
            finally:
                spy.log.append("unlock")

        monkeypatch.setattr(config_lock, "hold", hold)
        for name in ("_check_production", "_check_free", "_write"):
            real = getattr(setup, name)

            def wrap(*a, _real=real, _name=name, **k):
                spy.log.append(_name)
                return _real(*a, **k)

            monkeypatch.setattr(setup, name, wrap)


def test_lv153_a_worker_setup_holds_the_config_lock_from_the_last_check_to_the_end_of_the_write(
    cfg, tmp_path, monkeypatch
):
    spy = Spy(monkeypatch)
    assert go(Fake(), *ARGV) == 0
    log = spy.log
    at = log.index("lock worker.toml")
    # 첫 `_check_free`(교환 앞)는 잠금 앞이고, 잠금 안의 차례는 검사 → 검사 → 쓰기다
    assert log[at:] == ["lock worker.toml", "_check_production", "_check_free", "_write", "unlock"]


def test_lv153_a_client_setup_never_takes_the_lock(cfg, tmp_path, monkeypatch):
    spy = Spy(monkeypatch)
    argv = ["--role", "client", "--server", "http://10.0.0.5:18790", "--yes"]
    assert go(Fake(), *argv) == 0
    assert not any(line.startswith("lock") for line in spy.log)


def test_lv153_a_failed_check_inside_the_lock_still_unlocks(cfg, tmp_path, monkeypatch):
    spy = Spy(monkeypatch)
    put_old_worker(cfg, tmp_path, state=None)
    spy.log.clear()
    assert go(Fake(), *ARGV) == 1
    assert spy.log.count("lock worker.toml") == spy.log.count("unlock")


def test_lv153_init_worker_writes_under_the_same_config_lock(cfg, tmp_path, monkeypatch):
    # LV154
    from remote_ci_monitor import cli

    log: list[str] = []

    @contextlib.contextmanager
    def hold(config, **kw):
        log.append(f"lock {config.name}")
        try:
            yield
        finally:
            log.append("unlock")

    real = cli.write_private

    def write(path, data, mode):
        log.append("write")
        return real(path, data, mode)

    monkeypatch.setattr(config_lock, "hold", hold)
    monkeypatch.setattr(cli, "write_private", write)
    target = cfg / "worker.toml"
    code = cli.main(["init", "worker", "--path", str(target), "--server", "http://10.0.0.5:1"])
    assert code == 0 and target.exists()
    assert log == ["lock worker.toml", "write", "unlock"]


# ══════════════════════════════════════════════════════════════════════════════
# 설치된 서비스가 있는 컴퓨터에서 끝까지(LV172 · LV173 · LV174)
# ══════════════════════════════════════════════════════════════════════════════


def installed_service(cfg: Path, tmp_path: Path, home: Path, *, left: bool = True) -> Path:
    """한 번 짝지어 setup 이 쓴 서비스 파일을 사용자 자리에 놓고, 설정을 끊은 설정으로 되돌린다."""
    put_old_worker(cfg, tmp_path, state="left")
    assert go(Fake(), *ARGV) == 0
    staged = cfg / "service" / "test.rcm.worker.plist"
    installed = home / "Library" / "LaunchAgents" / "test.rcm.worker.plist"
    installed.parent.mkdir(parents=True, exist_ok=True)
    installed.write_bytes(staged.read_bytes())
    put_old_worker(cfg, tmp_path, state="left" if left else None)
    return installed


def test_lv172_a_plain_setup_replaces_a_left_config_that_a_service_still_reads(cfg, home, tmp_path):
    installed = installed_service(cfg, tmp_path, home)
    before = installed.read_bytes()
    fake = Fake()
    assert go(fake, *ARGV) == 0, fake.err.getvalue()
    doc = read_toml(cfg / "worker.toml")
    assert doc["server"] == "http://10.0.0.5:18790" and "token" not in doc
    assert installed.read_bytes() == before  # 서비스 파일은 setup 이 쓴 그대로다


@pytest.mark.parametrize(
    "breaks", ["other-service", "other-bytes", "system-place", "leaving", "other-token"]
)
def test_lv173_one_missing_condition_keeps_the_refusal_even_with_force_all(
    cfg, home, tmp_path, breaks
):
    installed = installed_service(cfg, tmp_path, home)
    if breaks == "other-service":  # 이름표가 다른 사용자 서비스 하나가 같은 설정을 더 읽는다
        twin = installed.with_name("test.rcm.twin.plist")
        twin.write_bytes(installed.read_bytes().replace(b"test.rcm.worker", b"test.rcm.twin"))
    elif breaks == "other-bytes":
        installed.write_bytes(installed.read_bytes() + b"<!-- hand edit -->")
    elif breaks == "system-place":
        place = tmp_path / "sys" / "LaunchAgents"
        place.mkdir(parents=True)
        (place / installed.name).write_bytes(installed.read_bytes())
        installed.unlink()
        installed = place / installed.name
    elif breaks == "leaving":
        put_old_worker(cfg, tmp_path, state="leaving")
    else:
        put_old_worker(cfg, tmp_path, state="left", token="tok-new-bbbbbbbb")
    worker = cfg / "worker.toml"
    bytes_before = worker.read_bytes()
    service_before = installed.read_bytes()
    fake = Fake()
    assert go(fake, *ARGV, "--force", "all") == 1, fake.err.getvalue()
    assert "config" in fake.err.getvalue() and "refusing" in fake.err.getvalue()
    assert worker.read_bytes() == bytes_before and installed.read_bytes() == service_before


def test_lv174_a_config_that_changes_after_the_claim_is_not_replaced(
    cfg, home, tmp_path, monkeypatch
):
    installed_service(cfg, tmp_path, home)
    worker = cfg / "worker.toml"
    other = worker.read_text().replace(TOKEN, "tok-other-cccccccc")
    real = setup._config_held

    @contextlib.contextmanager
    def tamper(plan, world):
        worker.write_text(other)  # 다른 실행이 claim 이 끝난 뒤 잠금 앞에서 바꾼다
        worker.chmod(0o600)
        with real(plan, world):
            yield

    monkeypatch.setattr(setup, "_config_held", tamper)
    fake = Fake()
    assert go(fake, *ARGV) == 1, fake.err.getvalue()
    assert worker.read_text() == other
    assert "worker.toml" in fake.err.getvalue()


def test_lv174_a_cleanup_that_finishes_between_the_scan_and_the_write_leaves_a_fresh_config(
    cfg, home, tmp_path
):
    installed = installed_service(cfg, tmp_path, home)
    worker = cfg / "worker.toml"
    staged = cfg / "service" / "test.rcm.worker.plist"
    calls: list[int] = []

    def services():
        found = setup.scan_services()
        calls.append(1)
        if len(calls) == 1:  # 첫 훑기가 목록을 낸 직후 마무리가 모두 지운다
            for path in (installed, staged, worker):
                path.unlink(missing_ok=True)
            for marker in tmp_path.rglob("left.json"):
                marker.unlink()
        return found

    fake = Fake(services=services)
    assert go(fake, *ARGV) == 0, fake.err.getvalue()
    doc = read_toml(worker)
    assert doc["server"] == "http://10.0.0.5:18790" and "token" not in doc
