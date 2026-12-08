"""M8 PR3 — 서비스 함수 셋(`register_service` · `restart_service` · `remove_service`).

실제 `launchctl` · `systemctl` 에 닿지 않는다: 모든 시험이 `install.SYSTEM` 을 대역으로 바꾼다.
대역을 끼우지 않은 시험이 실제 서비스 관리자를 부르면 곧바로 실패한다(`_no_real_manager`).
"""

from __future__ import annotations

import plistlib
from pathlib import Path

import pytest

from remote_ci_monitor import cli, install
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.core import setup as core

LABEL = "test.rcm.worker"
UID = 501
GUI = f"gui/{UID}"


class Fake:
    """`launchctl` · `systemctl` 대역 — 부른 줄을 기록하고 올라간 라벨을 흉내 낸다."""

    def __init__(self, home: Path, *, loaded: bool = False) -> None:
        self.home = home
        self.calls: list[list[str]] = []
        self.loaded: set[str] = {LABEL} if loaded else set()
        self.fail: dict[str, tuple[int, str]] = {}

    def run(self, argv):
        argv = list(argv)
        self.calls.append(argv)
        key = " ".join(argv[:3])
        if key in self.fail:
            return self.fail[key]
        if argv[:2] == ["launchctl", "print"]:
            label = argv[2].rsplit("/", 1)[1]
            if label in self.loaded:
                return 0, ""
            return 113, "Could not find service"
        if argv[:2] == ["launchctl", "bootout"]:
            self.loaded.discard(argv[2].rsplit("/", 1)[1])
            return 0, ""
        if argv[:2] == ["launchctl", "bootstrap"]:
            label = LABEL
            if label in self.loaded:
                return 5, "Bootstrap failed: 5: Input/output error"
            self.loaded.add(label)
            return 0, ""
        return 0, ""

    def system(self) -> install.System:
        return install.System(
            run=self.run,
            home=lambda: self.home,
            uid=lambda: UID,
            scan=lambda: rcm_setup.scan_services([self.home], {}),
        )

    def names(self) -> list[str]:
        return [" ".join(c) for c in self.calls]

    def words(self, *needles: str) -> list[list[str]]:
        return [c for c in self.calls if all(n in c for n in needles)]


class Refusing:
    def run(self, argv):
        raise AssertionError(f"the test reached a real service manager: {list(argv)}")


@pytest.fixture(autouse=True)
def _no_real_manager(monkeypatch, tmp_path):
    monkeypatch.setattr(
        install,
        "SYSTEM",
        install.System(
            run=Refusing().run, home=lambda: tmp_path / "nohome", uid=lambda: UID, scan=lambda: []
        ),
    )
    monkeypatch.setattr(rcm_setup, "SYSTEM_SERVICE_PLACES", (tmp_path / "system" / "agents",))
    monkeypatch.setattr(rcm_setup, "account_home", lambda: None)


@pytest.fixture
def home(tmp_path) -> Path:
    h = tmp_path / "home"
    h.mkdir()
    return h


@pytest.fixture
def fake(home, monkeypatch) -> Fake:
    f = Fake(home)
    monkeypatch.setattr(install, "SYSTEM", f.system())
    return f


def worker_service_bytes(home: Path, manager: str, label: str = LABEL) -> bytes:
    config = home / ".config" / "rcm" / "worker.toml"
    config.parent.mkdir(parents=True, exist_ok=True)
    if not config.exists():
        config.write_text('[worker]\nserver = "http://127.0.0.1:9"\n', encoding="utf-8")
    rcm = home / ".local" / "bin" / "rcm"
    log = home / "log" / "worker.log"
    if manager == core.LAUNCHD:
        doc = plistlib.loads(cli.worker_plist(rcm, config, home))
        doc["Label"] = label
        doc["StandardOutPath"] = doc["StandardErrorPath"] = str(log)
        return plistlib.dumps(doc)
    return core.worker_unit(rcm=rcm, config=config, home=home, label=label, log=log, path="/bin")


def prepared_copy(home: Path, manager: str, label: str = LABEL) -> Path:
    """설정 폴더의 준비된 사본 — setup 이 서비스 자리 파일과 같은 바이트로 먼저 쓰는 것이다.
    `remove_service` 는 이 사본과 같은 파일(또는 표지가 적은 경로)만 지운다."""
    data = worker_service_bytes(home, manager, label)
    config = home / ".config" / "rcm" / "worker.toml"
    path = core.staged_service_dir(config) / core.service_file_name(label, manager)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(data)
    return path


def planted(home: Path, manager: str, label: str = LABEL) -> Path:
    path = core.install_path(label, manager, home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(worker_service_bytes(home, manager, label))
    prepared_copy(home, manager, label)  # 설치 프로그램이 둔 서비스에는 준비된 사본이 있다
    return path


def hand_placed(home: Path, manager: str, label: str = LABEL) -> Path:
    """사람이 손으로 둔 서비스 — 준비된 사본도 표지도 없다."""
    path = core.install_path(label, manager, home)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(worker_service_bytes(home, manager, label))
    return path


def staged(tmp_path: Path, home: Path, manager: str) -> Path:
    path = tmp_path / "staged" / core.service_file_name(LABEL, manager)
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_bytes(worker_service_bytes(home, manager))
    return path


# ── IN135 · 안에서 지우기 ─────────────────────────────────────────────────────


@pytest.mark.parametrize("manager", [core.LAUNCHD, core.SYSTEMD])
def test_in135_removing_from_inside_never_stops_the_caller(home, fake, manager):
    # IN135
    path = planted(home, manager)
    install.remove_service(LABEL, manager=manager, from_inside=True)
    assert not path.exists()
    if manager == core.LAUNCHD:
        assert fake.words("launchctl", "disable")
    else:
        assert fake.words("systemctl", "disable") and fake.words("systemctl", "daemon-reload")
    for call in fake.calls:
        assert "bootout" not in call and "stop" not in call and "--now" not in call, call
        assert "kickstart" not in call and "restart" not in call, call


@pytest.mark.parametrize("manager", [core.LAUNCHD, core.SYSTEMD])
def test_in99_removing_from_outside_brings_the_service_down_first(home, fake, manager):
    # IN99
    path = planted(home, manager)
    install.remove_service(LABEL, manager=manager)
    assert not path.exists()
    if manager == core.LAUNCHD:
        assert fake.words("launchctl", "bootout", f"{GUI}/{LABEL}")
    else:
        assert fake.words("systemctl", "disable", "--now")
        assert fake.words("systemctl", "daemon-reload")


@pytest.mark.parametrize("manager", [core.LAUNCHD, core.SYSTEMD])
def test_in99_nothing_to_delete_still_brings_it_down_and_is_repeatable(home, fake, manager):
    # IN99 — 파일이 이미 없어도 내리는 호출은 하고 여러 번 불러도 같다
    install.remove_service(LABEL, manager=manager)
    install.remove_service(LABEL, manager=manager)
    assert len(fake.calls) >= 2


# ── IN136 · 손으로 둔 서비스 · 시스템 자리 ───────────────────────────────────


def test_in136_a_user_service_setup_prepared_is_taken_down_and_deleted(home, fake):
    # IN136 — 설치 프로그램이 등록한 적 없어도 setup 이 준비한 사용자 자리의 서비스는 받는다.
    # 준비된 사본과 같은 바이트여야 한다(검증 review-m8pr3 #4: 사람이 손으로 둔 파일은 거절한다)
    path = planted(home, core.LAUNCHD)
    assert [s.name for s in install.SYSTEM.scan()] == [LABEL]
    install.remove_service(LABEL, manager=core.LAUNCHD)
    assert not path.exists()
    assert fake.words("launchctl", "bootout")


def test_in136_a_hand_placed_user_service_is_refused_untouched(home, fake):
    # IN136 의 뒷면 — 사람이 손으로 둔 서비스는 내리지도 지우지도 않는다
    path = hand_placed(home, core.LAUNCHD)
    before = path.read_bytes()
    with pytest.raises(install.ServiceError, match="not written by rcm-install"):
        install.remove_service(LABEL, manager=core.LAUNCHD)
    assert path.read_bytes() == before
    assert not fake.words("launchctl", "bootout")


def test_in136_a_service_in_the_system_place_is_refused_untouched(home, fake, tmp_path):
    # IN136
    place = tmp_path / "system" / "agents"
    place.mkdir(parents=True)
    path = place / f"{LABEL}.plist"
    path.write_bytes(worker_service_bytes(home, core.LAUNCHD))
    before = path.read_bytes()
    with pytest.raises(install.ServiceError, match="system service"):
        install.remove_service(LABEL, manager=core.LAUNCHD)
    assert fake.calls == []
    assert path.read_bytes() == before


# ── IN137 · 올라간 라벨은 먼저 내린다 ────────────────────────────────────────


def test_in137_register_boots_out_a_loaded_label_before_bootstrap(home, tmp_path, monkeypatch):
    # IN137 — 서비스 파일은 없는데 launchd 에 같은 라벨이 올라가 있다
    f = Fake(home, loaded=True)
    monkeypatch.setattr(install, "SYSTEM", f.system())
    install.register_service(
        staged(tmp_path, home, core.LAUNCHD), label=LABEL, manager=core.LAUNCHD
    )
    names = f.names()
    out = next(i for i, n in enumerate(names) if "bootout" in n)
    boot = next(i for i, n in enumerate(names) if "bootstrap" in n)
    assert out < boot
    assert f.loaded == {LABEL}


def test_in137_register_does_not_bootout_a_label_that_is_not_loaded(home, tmp_path, monkeypatch):
    f = Fake(home)
    monkeypatch.setattr(install, "SYSTEM", f.system())
    install.register_service(
        staged(tmp_path, home, core.LAUNCHD), label=LABEL, manager=core.LAUNCHD
    )
    assert not f.words("launchctl", "bootout")
    assert f.loaded == {LABEL}


# ── IN138 · 종료 0 은 다시 띄우지 않는다 ─────────────────────────────────────


@pytest.mark.parametrize("manager", [core.LAUNCHD, core.SYSTEMD])
def test_in138_the_registered_bytes_are_the_ones_setup_wrote(home, fake, tmp_path, manager):
    # IN138 — setup 이 그린 바이트가 그대로 놓이고 「종료 0 은 다시 띄우지 않는다」 가 들어 있다
    src = staged(tmp_path, home, manager)
    install.register_service(src, label=LABEL, manager=manager)
    dest = core.install_path(LABEL, manager, home)
    assert dest.read_bytes() == src.read_bytes()
    if manager == core.LAUNCHD:
        assert plistlib.loads(dest.read_bytes())["KeepAlive"] == {"SuccessfulExit": False}
    else:
        text = dest.read_text(encoding="utf-8")
        assert "Restart=on-failure" in text and "Restart=always" not in text


def test_in138_the_service_files_setup_draws_do_not_restart_after_exit_zero(home):
    # IN138 — 서버 서비스도 같은 규칙이다(setup 이 그리는 바이트 자체를 본다)
    rcm = home / "bin" / "rcm"
    cfg = home / "server.toml"
    common = dict(rcm=rcm, config=cfg, home=home, label=LABEL, log=home / "l.log", path="/bin")
    assert plistlib.loads(core.server_plist(**common))["KeepAlive"] == {"SuccessfulExit": False}
    assert "Restart=on-failure" in core.server_unit(**common).decode()
    assert "Restart=on-failure" in core.worker_unit(**common).decode()


def test_register_leaves_a_differing_installed_file_alone(home, fake, tmp_path):
    # cp -n + cmp: 다른 바이트가 이미 있으면 덮지 않고 거절한다
    dest = core.install_path(LABEL, core.LAUNCHD, home)
    dest.parent.mkdir(parents=True)
    dest.write_bytes(b"somebody else's file")
    with pytest.raises(install.ServiceError, match="differs"):
        install.register_service(
            staged(tmp_path, home, core.LAUNCHD), label=LABEL, manager=core.LAUNCHD
        )
    assert dest.read_bytes() == b"somebody else's file"
    assert not fake.words("launchctl", "bootstrap")


# ── IN154 · 링크인 항목은 링크만 지운다 ──────────────────────────────────────


@pytest.mark.parametrize("from_inside", [False, True])
@pytest.mark.parametrize("manager", [core.LAUNCHD, core.SYSTEMD])
def test_in154_a_linked_service_entry_loses_only_the_link(
    home, fake, tmp_path, manager, from_inside
):
    # IN154 — dotfiles 폴더를 가리키는 심링크
    dotfiles = tmp_path / "dotfiles"
    dotfiles.mkdir()
    target = dotfiles / core.service_file_name(LABEL, manager)
    data = worker_service_bytes(home, manager)
    target.write_bytes(data)
    prepared_copy(home, manager)
    entry = core.install_path(LABEL, manager, home)
    entry.parent.mkdir(parents=True, exist_ok=True)
    entry.symlink_to(target)
    install.remove_service(LABEL, manager=manager, from_inside=from_inside)
    assert not entry.is_symlink() and not entry.exists()
    assert target.read_bytes() == data


# ── IN171 · launchd 는 enable 을 먼저 ────────────────────────────────────────


def test_in171_launchd_enables_the_label_before_bootstrap(home, fake, tmp_path):
    # IN171 — 끊을 때 `disable` 했으므로 `bootstrap` 앞에 `enable` 이 있어야 한다
    install.register_service(
        staged(tmp_path, home, core.LAUNCHD), label=LABEL, manager=core.LAUNCHD
    )
    names = fake.names()
    enable = next(i for i, n in enumerate(names) if n.startswith("launchctl enable"))
    boot = next(i for i, n in enumerate(names) if n.startswith("launchctl bootstrap"))
    assert enable < boot
    assert f"{GUI}/{LABEL}" in names[enable]


# ── IN172 · systemd 는 enable + restart ──────────────────────────────────────


def test_in172_systemd_enables_then_restarts_instead_of_enable_now(home, fake, tmp_path):
    # IN172 — 도는 옛 프로세스를 새것으로 바꾸려면 `enable --now` 로는 모자란다
    install.register_service(
        staged(tmp_path, home, core.SYSTEMD), label=LABEL, manager=core.SYSTEMD
    )
    names = fake.names()
    unit = core.unit_name(LABEL)
    assert not any("--now" in n for n in names)
    order = [
        next(i for i, n in enumerate(names) if n == f"systemctl --user {word}")
        if word == "daemon-reload"
        else next(i for i, n in enumerate(names) if n == f"systemctl --user {word} {unit}")
        for word in ("daemon-reload", "enable", "restart")
    ]
    assert order == sorted(order)


# ── 등록 실패의 줄 ───────────────────────────────────────────────────────────


def test_in36_launchd_without_a_login_session_says_what_to_do(home, fake, tmp_path):
    # IN36
    fake.fail[f"launchctl bootstrap {GUI}"] = (5, "Bootstrap failed: 5: Input/output error")
    with pytest.raises(install.ServiceError) as caught:
        install.register_service(
            staged(tmp_path, home, core.LAUNCHD), label=LABEL, manager=core.LAUNCHD
        )
    assert "log in on this Mac's screen and run this line again" in str(caught.value)


def test_systemd_without_a_user_bus_says_the_linger_step_was_not_done(home, fake, tmp_path):
    fake.fail["systemctl --user daemon-reload"] = (1, "Failed to connect to bus: No medium found")
    with pytest.raises(install.ServiceError) as caught:
        install.register_service(
            staged(tmp_path, home, core.SYSTEMD), label=LABEL, manager=core.SYSTEMD
        )
    assert "no user service manager here" in str(caught.value)


def test_restart_service_kicks_launchd_and_restarts_systemd(home, fake):
    install.restart_service(LABEL, manager=core.LAUNCHD)
    assert fake.words("launchctl", "kickstart", "-k", f"{GUI}/{LABEL}")
    install.restart_service(LABEL, manager=core.SYSTEMD)
    assert fake.words("systemctl", "--user", "restart", core.unit_name(LABEL))
