"""M10 PR1 — 끊은 뒤의 치우기(`leave_cleanup`, §4.4 · §13 2 ~ 17 행 · 24 행).

치우기는 살아 있는 데이터를 제자리에서 지우지 않는다. 설정 잠금 안에서 이름들을 옆 폴더로 옮기고
(주인이 바뀌는 순간은 `worker.toml` 을 쓰는 순간 하나다), 잠금 없이 옮긴 것만 지운다. 서비스와
`worker.toml` 은 마지막에 지운다.

진짜 `launchctl` · `systemctl` · 홈에는 닿지 않는다: 서비스 관리자는 `install.SYSTEM` 대역이고 홈은
가드(`refuse_real_system`)가 tmp 로 돌린 것이다.
"""

from __future__ import annotations

import argparse
import errno
import fcntl
import os
import stat
from pathlib import Path

import pytest

from m10_system_guard import refuse_real_system  # noqa: F401
from remote_ci_monitor import config_lock, install, leave_cleanup, leave_marker
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.core import setup as core
from test_install_service_m8 import GUI, LABEL, Fake, planted

T1, T2 = "tok-one-aaaaaaaa", "tok-two-bbbbbbbb"
SHA1 = leave_marker.token_sha256(T1)
HEX = "0123456789abcdef0123456789abcdef"


@pytest.fixture
def home(refuse_real_system) -> Path:  # noqa: F811
    return refuse_real_system


@pytest.fixture(autouse=True)
def _places(tmp_path, monkeypatch):
    monkeypatch.setattr(rcm_setup, "SYSTEM_SERVICE_PLACES", (tmp_path / "system" / "agents",))


class Computer:
    """이 컴퓨터의 워커 설정 · 데이터 · 서비스 대역."""

    def __init__(self, home: Path, monkeypatch, *, token: str | None = T1, services: bool = True):
        self.home = home
        self.config = home / ".config" / "rcm" / "worker.toml"
        self.data = home / ".local" / "share" / "rcm-worker"
        self.data.mkdir(parents=True)
        self.write_config(token)
        self.fake = Fake(home)
        monkeypatch.setattr(install, "SYSTEM", self.fake.system())
        self.service = planted(home, core.LAUNCHD) if services else None
        self.fake.loaded = {LABEL} if services else set()
        self.logs: list[str] = []

    def write_config(self, token: str | None, *, data: Path | None = None) -> None:
        self.config.parent.mkdir(parents=True, exist_ok=True)
        lines = ['server = "http://127.0.0.1:9"', f'data_dir = "{data or self.data}"']
        if token is not None:
            lines.append(f'token = "{token}"')
        tmp = self.config.with_name("tmp.toml")
        tmp.write_text("\n".join(lines) + "\n", encoding="utf-8")
        tmp.chmod(0o600)
        os.replace(tmp, self.config)

    def fill(self, names=leave_cleanup.TAKEN_NAMES) -> None:
        for name in names:
            path = self.data / name
            if name.endswith((".json", ".log", ".lock")):
                path.write_text("x")
            else:
                (path / "inner").mkdir(parents=True)
                (path / "inner" / "file.txt").write_text("source")

    def present(self) -> list[str]:
        return sorted(n for n in leave_cleanup.TAKEN_NAMES if os.path.lexists(self.data / n))

    def pieces(self) -> list[str]:
        return sorted(p.name for p in self.data.glob(".rcm-left-*"))

    def clean(self, *, inside: bool, token: str = T1, **kw) -> leave_cleanup.CleanResult:
        args = argparse.Namespace(config=str(self.config), data=None)
        kw.setdefault("platform", "darwin")
        kw.setdefault("log", self.logs.append)
        return leave_cleanup.clean(
            args, token_sha256=leave_marker.token_sha256(token), inside=inside, **kw
        )

    def marker(self) -> dict | None:
        return leave_marker.read_marker(self.data)


@pytest.fixture
def pc(home, monkeypatch) -> Computer:
    return Computer(home, monkeypatch)


def test_lv97_twelve_names_are_taken_and_user_files_stay(pc):
    pc.fill()
    (pc.data / "notes.txt").write_text("mine")
    cache = pc.home / ".cache" / "rcm" / "clients"
    cache.mkdir(parents=True)
    (cache / "wheel").write_text("w")
    assert len(leave_cleanup.TAKEN_NAMES) == 12
    assert {"helper-retired.lock", "helper-handover.lock", "tree-cache"} <= set(
        leave_cleanup.TAKEN_NAMES
    )
    out = pc.clean(inside=True)
    assert out.state == "done"
    assert pc.present() == [] and pc.pieces() == []
    assert (pc.data / "notes.txt").read_text() == "mine"
    assert (cache / "wheel").read_text() == "w"
    assert not pc.config.exists()


def test_lv97_without_user_files_the_default_data_folder_goes_too(pc):
    pc.fill()
    assert pc.clean(inside=True).state == "done"
    assert not pc.data.exists()


def test_lv119_a_tree_cache_goes_and_a_missing_one_is_no_error(pc):
    pc.fill(("tree-cache",))
    assert pc.clean(inside=True).state == "done"
    assert not (pc.data / "tree-cache").exists()


def test_lv119_no_tree_cache_is_no_error(pc):
    assert pc.clean(inside=True).state == "done"


def test_lv132_a_data_dir_the_user_chose_keeps_its_folder_and_links_are_not_followed(
    home, monkeypatch
):
    pc = Computer(home, monkeypatch)
    work = home / "work"
    work.mkdir()
    outside = home / "outside"
    outside.mkdir()
    (outside / "keep.txt").write_text("bytes")
    (work / "jobs").symlink_to(outside)
    (work / "draft.txt").write_text("draft")
    pc.write_config(T1, data=work)
    pc.data = work
    assert pc.clean(inside=True).state == "done"
    assert not os.path.lexists(work / "jobs")
    assert (outside / "keep.txt").read_text() == "bytes"
    assert (work / "draft.txt").read_text() == "draft"


def test_lv99_a_config_with_another_token_changes_nothing(pc):
    pc.fill()
    pc.write_config(T2)
    before = pc.config.read_bytes()
    out = pc.clean(inside=True)
    assert out.state == "other_token"
    assert pc.config.read_bytes() == before
    assert len(pc.present()) == 12 and pc.pieces() == []
    assert pc.service.exists() and pc.fake.calls == []


def test_lv96_leaving_the_cleanup_after_the_marker_with_a_new_token_changes_nothing(pc):
    pc.fill()
    pc.write_config(T2)
    out = pc.clean(inside=False)
    assert out.state == "other_token"
    assert pc.service.exists() and pc.fake.calls == []
    assert len(pc.present()) == 12


def test_lv176_the_token_compared_is_the_files_then_the_env(pc, monkeypatch):
    pc.fill()
    monkeypatch.setenv("RCM_WORKER_TOKEN", T1)
    pc.write_config(T2)  # 다시 짝지어 파일에 T2 가 있다. T1 은 도는 워커의 env 다
    assert pc.clean(inside=True, token=T1).state == "other_token"
    assert len(pc.present()) == 12 and pc.pieces() == []
    pc.write_config(None)  # (b) 파일에 토큰이 없고 env 만 T1
    assert pc.clean(inside=True, token=T1).state == "done"
    assert pc.present() == [] and not pc.config.exists()


def test_lv177_a_stale_marker_is_replaced_by_this_tokens_left(pc):
    leave_marker.write_marker(
        pc.data,
        server="s",
        name="n",
        token_sha256=leave_marker.token_sha256("old-token-xxxxxxxx"),
        at="x",
        state="left",
        proven=True,
    )
    pc.write_config(T2)

    def after_marker(point: str) -> None:
        if point == "marker":
            doc = pc.marker()
            assert doc["token_sha256"] == leave_marker.token_sha256(T2)
            assert doc["state"] == "left"
            raise KeyboardInterrupt  # ① 을 마친 직후 멈춘다

    leave_cleanup.HOOKS.at = staticmethod(after_marker)
    try:
        with pytest.raises(KeyboardInterrupt):
            pc.clean(inside=True, token=T2)
    finally:
        leave_cleanup.HOOKS.at = staticmethod(lambda point: None)
    doc = pc.marker()
    assert doc["token_sha256"] == leave_marker.token_sha256(T2) and doc["state"] == "left"


def test_lv177_a_leaving_marker_of_this_token_becomes_left(pc):
    leave_marker.write_marker(
        pc.data, server="s", name="n", token_sha256=SHA1, at="x", state="leaving", proven=None
    )
    seen: list[str] = []
    leave_cleanup.HOOKS.at = staticmethod(
        lambda point: seen.append(pc.marker()["state"]) if point == "marker" else None
    )
    try:
        pc.clean(inside=True)
    finally:
        leave_cleanup.HOOKS.at = staticmethod(lambda point: None)
    assert seen == ["left"]


def test_lv162_inside_a_marker_that_cannot_be_written_the_cleanup_still_goes_on(pc, monkeypatch):
    pc.fill()
    monkeypatch.setattr(
        leave_marker,
        "write_marker",
        lambda *a, **k: OSError(errno.ENOSPC, "full"),
    )
    out = pc.clean(inside=True, marker_optional=True)
    assert out.state == "done"
    assert pc.present() == [] and not pc.config.exists()


def test_lv162_outside_a_marker_that_cannot_be_written_stops_before_any_change(pc, monkeypatch):
    pc.fill()
    monkeypatch.setattr(leave_marker, "write_marker", lambda *a, **k: OSError(errno.ENOSPC, "full"))
    out = pc.clean(inside=True, marker_optional=False)
    assert out.state == "blocked"
    assert len(pc.present()) == 12 and pc.config.exists()


def test_lv151_a_config_changed_while_waiting_for_the_lock_changes_nothing(pc):
    pc.fill()
    lock = pc.config.with_name("worker.toml.lock")
    fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)

    def log(line: str) -> None:
        pc.logs.append(line)
        if "waiting for another rcm process" in line and fd >= 0:
            pc.write_config(T2)  # 다시 짝지었다
            fcntl.flock(fd, fcntl.LOCK_UN)

    out = pc.clean(inside=True, log=log)
    os.close(fd)
    assert out.state == "other_token"
    assert len(pc.present()) == 12 and pc.pieces() == []
    assert pc.service.exists()


def test_lv152_a_config_replaced_between_the_take_and_the_finish_stays(pc):
    pc.fill()

    def swap(point: str) -> None:
        if point == "taken":
            pc.write_config(T2)

    leave_cleanup.HOOKS.at = staticmethod(swap)
    try:
        out = pc.clean(inside=True)
    finally:
        leave_cleanup.HOOKS.at = staticmethod(lambda point: None)
    assert out.state == "other_token"
    assert pc.present() == []  # 옮긴 데이터는 지웠다 — 옛 주인의 것이다
    assert 'token = "tok-two-bbbbbbbb"' in pc.config.read_text()
    assert pc.service.exists() and pc.fake.calls == []
    assert pc.marker() is not None


def test_lv155_a_config_replaced_just_before_it_is_unlinked_is_put_back(pc):
    new = 'server = "x"\ntoken = "tok-two-bbbbbbbb"\n'

    def swap(point: str) -> None:
        if point == "before-config-aside":
            tmp = pc.config.with_name("racing.toml")
            tmp.write_text(new)
            os.replace(tmp, pc.config)

    leave_cleanup.HOOKS.at = staticmethod(swap)
    try:
        pc.clean(inside=True)
    finally:
        leave_cleanup.HOOKS.at = staticmethod(lambda point: None)
    assert pc.config.read_text() == new
    assert [p.name for p in pc.config.parent.glob(".worker.toml.rcm-left-*")] == []


def test_lv157_only_a_real_piece_folder_is_swept(pc, tmp_path):
    outside = tmp_path / "outside"
    outside.mkdir()
    (outside / "file").write_text("outside bytes")
    piece = pc.data / f".rcm-left-{HEX}"
    (piece / "tree").mkdir(parents=True)
    (piece / "tree" / "link").symlink_to(outside)
    (pc.data / ".rcm-left-notes").mkdir()
    (pc.data / ".rcm-left-notes" / "mine.txt").write_text("user")
    (pc.data / (".rcm-left-" + HEX[:31])).mkdir()
    (pc.data / (".rcm-left-" + "AB" * 16)).mkdir()
    (pc.data / (".rcm-left-" + "cd" * 16)).symlink_to(outside)
    pc.write_config(T2)  # 표식도 토큰도 상관없다
    done, left = leave_cleanup.sweep_leftovers(pc.data, stop=lambda: False, log=pc.logs.append)
    assert done and left == []
    assert not piece.exists()
    assert (outside / "file").read_text() == "outside bytes"
    assert (pc.data / ".rcm-left-notes" / "mine.txt").read_text() == "user"
    assert (pc.data / (".rcm-left-" + HEX[:31])).is_dir()
    assert (pc.data / (".rcm-left-" + "AB" * 16)).is_dir()
    assert os.path.islink(pc.data / (".rcm-left-" + "cd" * 16))


def test_lv158_a_piece_folder_that_vanishes_while_moving_is_no_error(pc):
    pc.fill()
    state = {"n": 0}
    real = os.rename

    def vanishing(src, dst):
        state["n"] += 1
        if state["n"] == 3:  # 다른 쪽의 지우기가 조각 폴더를 가져갔다
            import shutil

            shutil.rmtree(Path(dst).parent)
        return real(src, dst)

    leave_cleanup.HOOKS.rename = staticmethod(vanishing)
    try:
        out = pc.clean(inside=True)
    finally:
        leave_cleanup.HOOKS.rename = staticmethod(os.rename)
    assert out.state == "done"
    assert pc.present() == [] and pc.pieces() == []


def test_lv159_a_name_that_cannot_be_moved_is_deleted_in_place_under_the_lock(pc):
    pc.fill()
    real = os.rename
    probes: list[bool] = []
    lock = pc.config.with_name("worker.toml.lock")

    def can_take() -> bool:
        fd = os.open(lock, os.O_RDWR | os.O_CREAT, 0o600)
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
            return True
        except OSError:
            return False
        finally:
            os.close(fd)

    def failing(src, dst):
        name = Path(src).name
        if name in ("mirrors", "tree-cache"):
            code = errno.EXDEV if name == "mirrors" else errno.EBUSY
            raise OSError(code, "no move")
        return real(src, dst)

    def probe(point: str) -> None:
        if point == "in-place-delete":
            probes.append(can_take())

    leave_cleanup.HOOKS.rename = staticmethod(failing)
    leave_cleanup.HOOKS.at = staticmethod(probe)
    try:
        out = pc.clean(inside=True)
    finally:
        leave_cleanup.HOOKS.rename = staticmethod(os.rename)
        leave_cleanup.HOOKS.at = staticmethod(lambda point: None)
    assert out.state == "done"
    assert pc.present() == []
    assert probes == [False, False]


def test_lv159_a_piece_folder_that_cannot_be_made_once_is_tried_again_for_the_next_name(pc):
    pc.fill()
    state = {"n": 0}
    real = os.mkdir

    def full(path, *a, **k):
        if ".rcm-left-" in str(path):
            state["n"] += 1
            if state["n"] == 1:
                raise OSError(errno.ENOSPC, "full")
        return real(path, *a, **k)

    leave_cleanup.HOOKS.mkdir = staticmethod(full)
    try:
        out = pc.clean(inside=True)
    finally:
        leave_cleanup.HOOKS.mkdir = staticmethod(os.mkdir)
    assert out.state == "done" and pc.present() == []
    assert state["n"] >= 2


def test_lv160_read_only_folders_go_and_a_file_that_cannot_go_keeps_its_piece(pc):
    pc.fill()
    deep = pc.data / "workspaces" / "ro"
    deep.mkdir(parents=True)
    (deep / "f").write_text("x")
    deep.chmod(0o500)
    (pc.data / "jobs" / "inner" / "stuck.bin").write_text("stuck")
    real = os.unlink

    def eperm(path):
        if str(path).endswith("stuck.bin"):
            raise OSError(errno.EPERM, "not permitted")
        return real(path)

    leave_cleanup.HOOKS.unlink = staticmethod(eperm)
    try:
        out = pc.clean(inside=True)
    finally:
        leave_cleanup.HOOKS.unlink = staticmethod(os.unlink)
    pieces = list(pc.data.glob(".rcm-left-*"))
    assert out.state == "done"
    assert len(pieces) == 1 and out.left == [str(pieces[0])]
    assert not (pieces[0] / "workspaces").exists(), "the read-only folder went"
    assert (pieces[0] / "jobs" / "inner" / "stuck.bin").exists()
    assert any("stuck.bin" in line and "not permitted" in line.lower() for line in pc.logs)
    assert not pc.config.exists() and not pc.service.exists()
    # 지울 수 없는 것이 남아도 마무리는 했다 — 조각 폴더는 모드를 되돌려 사람이 지울 수 있다
    assert stat.S_IMODE(pieces[0].stat().st_mode) & 0o700 == 0o700


def _locked_tree(base: Path) -> tuple[Path, Path]:
    folder = base / "sub"
    folder.mkdir(parents=True)
    victim = folder / "f"
    victim.write_text("x")
    folder.chmod(0o500)
    return folder, victim


def test_lv160_a_mode_is_changed_only_inside_a_piece_folder(tmp_path):
    """폴더의 모드는 `.rcm-left-*` 조각 안에서만 바꾼다 — 지우던 것이 사용자 폴더(제자리 지우기의
    윗 폴더)에 있으면 그 폴더의 모드는 그대로이고 그 파일은 남은 채 실패로 적힌다."""
    outside, victim = _locked_tree(tmp_path / "data")
    piece, inner = _locked_tree(tmp_path / "data2" / (".rcm-left-" + HEX))
    try:
        failed: list[str] = []
        leave_cleanup._remove(victim, lambda: False, lambda line: None, failed)
        assert victim.exists() and failed == [str(victim)]
        assert stat.S_IMODE(outside.stat().st_mode) == 0o500
        failed = []
        leave_cleanup._remove(inner, lambda: False, lambda line: None, failed)
        assert not inner.exists() and failed == []
    finally:
        for path in (outside, piece):
            path.chmod(0o700)


def test_lv160_a_folder_without_any_rights_is_opened_before_it_is_deleted(pc):
    pc.fill()
    locked = pc.data / "workspaces" / "locked"
    locked.mkdir(parents=True)
    (locked / "f").write_text("x")
    locked.chmod(0o000)
    try:
        out = pc.clean(inside=True)
    finally:
        for path in pc.data.rglob("locked"):  # 못 지웠으면 시험 폴더가 치워지게 되돌려 둔다
            path.chmod(0o700)
    assert out.state == "done" and out.left == []
    assert not list(pc.data.glob(".rcm-left-*"))


def test_lv161_a_stop_signal_ends_the_sweep_and_the_next_run_finishes(pc):
    pc.fill()
    calls = {"n": 0}

    def stop() -> bool:
        calls["n"] += 1
        return calls["n"] > 3

    out = pc.clean(inside=True, stop=stop)
    assert out.state == "stopped"
    assert pc.config.exists() and pc.marker() is not None and pc.service.exists()
    again = pc.clean(inside=True)
    assert again.state == "done"
    assert pc.present() == [] and pc.pieces() == [] and not pc.config.exists()


def test_lv95_a_service_that_cannot_be_removed_stops_the_finish(pc, monkeypatch):
    pc.fill()

    def broken(label, *, manager, from_inside=False):
        raise install.ServiceError("launchd said no")

    monkeypatch.setattr(install, "remove_service", broken)
    out = pc.clean(inside=True)
    assert out.state == "blocked"
    assert pc.config.exists() and pc.marker()["state"] == "left"
    assert pc.present() == [] and pc.pieces() == []


def test_lv95_outside_a_system_service_blocks_before_any_name_goes(home, monkeypatch, tmp_path):
    pc = Computer(home, monkeypatch, services=False)
    place = tmp_path / "system" / "agents"
    place.mkdir(parents=True)
    pc.fill()
    sys_file = place / f"{LABEL}.plist"
    sys_file.write_bytes(
        __import__("test_install_service_m8").worker_service_bytes(home, core.LAUNCHD)
    )
    monkeypatch.setattr(
        install.SYSTEM,
        "scan",
        lambda: [
            core.RcmService(
                LABEL, sys_file, (LABEL,), config=pc.config, entry=sys_file, data_dir=pc.data
            )
        ],
    )
    out = pc.clean(inside=False)
    assert out.state == "blocked"
    assert str(sys_file) in out.blocked
    assert len(pc.present()) == 12 and pc.config.exists()


def test_lv98_inside_the_service_is_disabled_but_never_booted_out(pc):
    pc.fill()
    out = pc.clean(inside=True)
    assert out.state == "done"
    words = pc.fake.names()
    assert not any("bootout" in w or " stop" in w for w in words)
    assert sum(1 for w in words if w.startswith("launchctl disable")) == 1
    assert not pc.service.exists() and not pc.config.exists() and pc.marker() is None


def test_lv100_outside_the_service_is_stopped_before_its_file_goes(pc):
    pc.fill()
    seen: list[bool] = []
    real = pc.fake.run

    def run(argv):
        if list(argv)[:2] == ["launchctl", "bootout"]:
            seen.append(pc.service.exists())
        return real(argv)

    pc.fake.run = run
    install.SYSTEM.run = run
    out = pc.clean(inside=False)
    assert out.state == "done"
    assert seen == [True]
    assert not pc.service.exists()


def test_lv37_only_the_service_that_reads_this_config_is_removed(pc, home):
    other_config = home / ".config" / "rcm" / "other.toml"
    other_config.write_text('server = "http://127.0.0.1:9"\ntoken = "zzzzzzzzzzzz"\n')
    other_file = home / "Library" / "LaunchAgents" / "acme.other.plist"
    other_file.write_bytes(
        pc.service.read_bytes()
        .replace(b"worker.toml", b"other.toml")
        .replace(b"test.rcm.worker", b"acme.other")
    )
    pc.fill()
    pc.clean(inside=False)
    assert not pc.service.exists()
    assert other_file.exists()
    assert not any("acme.other" in " ".join(c) for c in pc.fake.calls)
    assert [c for c in pc.fake.calls if c[:2] == ["launchctl", "bootout"]] == [
        ["launchctl", "bootout", f"{GUI}/{LABEL}"]
    ]


def test_lv131_a_service_file_that_is_a_link_loses_only_the_link(pc, home):
    dotfiles = home / "dotfiles"
    dotfiles.mkdir()
    target = dotfiles / "svc.plist"
    target.write_bytes(pc.service.read_bytes())
    pc.service.unlink()
    pc.service.symlink_to(target)
    before = target.read_bytes()
    pc.fill()
    assert pc.clean(inside=False).state == "done"
    assert not os.path.lexists(pc.service)
    assert target.read_bytes() == before


def test_lv143_a_retired_servers_service_goes_and_its_files_stay(pc, home, monkeypatch):
    retired_dir = home / "server-data"
    retired_dir.mkdir()
    (retired_dir / "handed-over.json").write_text("{}")
    (retired_dir / "server.toml").write_text("[server]\n")
    srv_file = home / "Library" / "LaunchAgents" / "acme.server.plist"
    srv_file.write_bytes(b"x")
    plain = home / "Library" / "LaunchAgents" / "acme.plain.plist"
    plain.write_bytes(b"x")
    plain_data = home / "plain-data"
    plain_data.mkdir()
    real_scan = install.SYSTEM.scan

    def scan():
        found = list(real_scan())
        found.append(
            core.RcmService(
                "acme.server",
                srv_file,
                ("acme.server",),
                config=retired_dir / "server.toml",
                data_dir=retired_dir,
                entry=srv_file,
            )
        )
        found.append(
            core.RcmService(
                "acme.plain",
                plain,
                ("acme.plain",),
                config=plain_data / "server.toml",
                data_dir=plain_data,
                entry=plain,
            )
        )
        return found

    monkeypatch.setattr(install.SYSTEM, "scan", scan)
    pc.fill()
    assert pc.clean(inside=False).state == "done"
    assert not srv_file.exists() and plain.exists()
    assert (retired_dir / "handed-over.json").exists() and (retired_dir / "server.toml").exists()
    outs = [c for c in pc.fake.calls if c[:2] == ["launchctl", "bootout"]]
    assert len(outs) == 2


def test_lv175_only_this_workers_prepared_service_file_goes(pc, home):
    staged = pc.config.parent / "service"
    staged.mkdir()
    mine = staged / f"{LABEL}.plist"
    mine.write_bytes(pc.service.read_bytes())
    server_conf = pc.config.parent / "server.toml"
    server_conf.write_text("[server]\n")
    theirs = staged / "test.rcm.server.plist"
    theirs.write_bytes(pc.service.read_bytes().replace(b"worker.toml", b"server.toml"))
    pc.fill()
    assert pc.clean(inside=True).state == "done"
    assert not mine.exists()
    assert theirs.read_bytes() == pc.service.read_bytes() if pc.service.exists() else True
    assert theirs.exists() and staged.is_dir()


def test_lv128_other_sessions_with_a_live_worker_stop_the_cleanup(pc):
    pc.fill()
    other = pc.data / "worker-sessions" / ("a" * 32)
    other.mkdir(parents=True)
    fd = os.open(other / "lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        out = pc.clean(inside=False)
    finally:
        os.close(fd)
    assert out.state == "live_worker"
    assert str(pc.config) in out.kept and str(pc.data) in out.kept
    assert len(pc.present()) == 12 and pc.config.exists()
    assert any("a worker is still running on this computer" in line for line in pc.logs)


def test_lv163_inside_the_own_session_is_left_out_of_the_check(pc):
    pc.fill()
    own = pc.data / "worker-sessions" / ("b" * 32)
    own.mkdir(parents=True)
    fd = os.open(own / "lock", os.O_RDWR | os.O_CREAT, 0o600)
    fcntl.flock(fd, fcntl.LOCK_EX)
    try:
        out = pc.clean(inside=True, own_session="b" * 32)
    finally:
        os.close(fd)
    assert out.state == "done"
    assert not (pc.data / "worker-sessions").exists()


def test_lv140_an_orphan_that_cannot_be_confirmed_leaves_the_names_and_the_next_run_goes_on(
    pc, monkeypatch
):
    from remote_ci_monitor import remote_worker

    pc.fill()
    dead = pc.data / "worker-sessions" / ("c" * 32)
    (dead / "jobs" / "7").mkdir(parents=True)
    (dead / "jobs" / "7" / "proc.json").write_text("{}")
    verdict = {"v": remote_worker.UNKNOWN}
    monkeypatch.setattr(
        remote_worker, "judge_orphan", lambda job_dir, grace, log, budget=None: verdict["v"]
    )
    out = pc.clean(inside=False)
    assert out.state == "unknown_job"
    assert str(pc.data) in out.kept
    assert len(pc.present()) == 12 and pc.config.exists()
    assert pc.marker()["state"] == "left"
    assert any("#7" in line for line in pc.logs)
    verdict["v"] = remote_worker.CONFIRMED
    again = pc.clean(inside=False)
    assert again.state == "done"
    assert pc.present() == [] and not pc.config.exists()


def test_lv171_a_config_moved_aside_by_a_dead_finish_is_restored_by_the_next_holder(pc):
    pc.fill()
    aside = pc.config.parent / (".worker.toml.rcm-left-" + HEX)
    os.replace(pc.config, aside)  # 마무리가 옮기고 죽었다
    with config_lock.hold(pc.config):  # 설정 잠금을 쥔 쪽은 누구든 먼저 되돌려 놓는다
        assert pc.config.exists() and not aside.exists()
    out = pc.clean(inside=True)
    assert out.state == "done"
    assert not aside.exists() and not pc.config.exists()


def test_lv169_after_a_cleanup_only_the_empty_lock_file_is_left_in_the_config_folder(pc):
    pc.fill()
    pc.clean(inside=True)
    left = sorted(p.name for p in pc.config.parent.iterdir())
    assert left == ["worker.toml.lock"]
    lock = pc.config.parent / "worker.toml.lock"
    assert lock.stat().st_size == 0 and stat.S_IMODE(lock.stat().st_mode) == 0o600


def test_lv166_a_lock_that_cannot_be_judged_changes_nothing_and_says_so(pc, monkeypatch):
    pc.fill()
    real = fcntl.flock

    def flock(fd, op):
        # 세션 폴더의 잠금은 잡히고 설정 잠금만 ENOLCK 다
        lock = pc.config.with_name("worker.toml.lock")
        if lock.exists() and os.fstat(fd).st_ino == lock.stat().st_ino:
            raise OSError(errno.ENOLCK, "no locks")
        return real(fd, op)

    monkeypatch.setattr(fcntl, "flock", flock)
    out = pc.clean(inside=True)
    assert out.state == "cannot_lock"
    assert len(pc.present()) == 12 and pc.config.exists() and pc.service.exists()
    assert pc.marker()["state"] == "left"
    assert any(
        line.startswith("cannot lock")
        and "ENOLCK" in line
        and "rcm left this computer's worker data in place" in line
        for line in pc.logs
    )


def test_lv167_a_config_that_is_a_link_loses_only_the_link(pc, home):
    target = home / "dotfiles" / "worker.toml"
    target.parent.mkdir()
    os.replace(pc.config, target)
    pc.config.symlink_to(target)
    before = target.read_bytes()
    pc.fill()
    out = pc.clean(inside=True)
    assert out.state == "done"
    assert not os.path.lexists(pc.config)
    assert target.read_bytes() == before


def test_lv170_a_piece_left_over_is_swept_at_every_start_and_the_delay_can_be_stopped(pc):
    piece = pc.data / f".rcm-left-{HEX}"
    (piece / "x").mkdir(parents=True)
    (piece / "x" / "f").write_text("s")
    waited: list[float] = []
    done, left = leave_cleanup.sweep_leftovers(
        pc.data, stop=lambda: False, log=pc.logs.append, sleep=waited.append
    )
    assert done and left == [] and not piece.exists()
    piece.mkdir()
    ticks = {"n": 0}

    def stop() -> bool:
        ticks["n"] += 1
        return ticks["n"] > 1

    leave_cleanup.SWEEP_DELAY = 20.0
    try:
        done, left = leave_cleanup.sweep_leftovers(
            pc.data, stop=stop, log=pc.logs.append, sleep=waited.append
        )
    finally:
        leave_cleanup.SWEEP_DELAY = 0.0
    assert not done and piece.exists(), "a stop during the delay ends the sweep before deleting"
    assert waited and set(waited) == {0.2}


def _front_folder_with_marker(pc, age: float) -> Path:
    """Windows 앞단이 따라가기 재시작에서 잠금을 놓은 뒤 남긴 폴더(잠금은 비었고
    `restarting` 만 있다)."""
    import json
    import time

    folder = pc.data / "worker-sessions" / ("c" * 32)
    folder.mkdir(parents=True)
    (folder / "restarting").write_text(json.dumps({"pid": 7, "at": time.time() - age}))
    return folder


def test_wm96_a_front_folder_in_its_restart_gap_counts_as_a_live_worker(pc):
    # WM96 — 잠금이 풀린 틈에도 `restarting` 표식이 60초 안이면 치우기는 돌지 않는다
    pc.fill()
    folder = _front_folder_with_marker(pc, 5.0)
    out = pc.clean(inside=False)
    assert out.state == "live_worker"
    assert len(pc.present()) == 12 and pc.config.exists()
    assert (folder / "restarting").exists()
    assert any("a worker is still running on this computer" in line for line in pc.logs)


def test_wm96_a_marker_older_than_sixty_seconds_is_ignored_and_removed_by_the_cleanup(pc):
    pc.fill()
    folder = _front_folder_with_marker(pc, 120.0)
    out = pc.clean(inside=False)
    assert out.state == "done"
    assert not (folder / "restarting").exists()


def test_wm96_a_front_that_hands_over_between_the_two_checks_is_still_seen(pc, monkeypatch):
    # 틈은 「표식을 쓴다 → 잠금을 놓는다」 순서로 열린다. 치우기가 표식을 먼저 보고 잠금을
    # 나중에 잡으면 그 사이에 앞단이 둘 다 해 버린 것을 놓친다 — 잠금을 먼저 잡고 본다
    import json
    import time

    from remote_ci_monitor import remote_worker as rw

    pc.fill()
    folder = pc.data / "worker-sessions" / ("c" * 32)
    folder.mkdir(parents=True)
    real = rw.try_lock
    taken: list[int] = []

    def hands_over(path):
        # 이 순간 앞단이 표식을 쓰고 잠금을 놓는다
        (folder / "restarting").write_text(json.dumps({"pid": os.getpid(), "at": time.time()}))
        fd = real(path)
        taken.append(fd)
        return fd

    monkeypatch.setattr(rw, "try_lock", hands_over)
    out = pc.clean(inside=False)
    assert out.state == "live_worker"
    assert len(pc.present()) == 12 and pc.config.exists()
    assert taken and taken[0] is not None
    with pytest.raises(OSError):  # 잡았던 잠금은 닫혔다
        os.fstat(taken[0])
