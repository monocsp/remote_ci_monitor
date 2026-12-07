"""한 줄 설치 프로그램의 Python 쪽 (M8 PR3, `docs/m8-workplan.md` §4.1 · §4.10).

서비스 함수 셋(`register_service` · `restart_service` · `remove_service`)은 M9 PR3 과 M10 PR1 이
그대로 부르는 이름이다. 서비스 관리자에 닿는 모든 호출은 `SYSTEM` 하나를 거친다 — 시험이 통째로
바꿔 끼운다.
"""

from __future__ import annotations

import argparse
import contextlib
import fcntl
import json
import os
import re
import shutil
import socket
import subprocess
import sys
import tempfile
import tomllib
from collections.abc import Callable, Iterator, Mapping, Sequence
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any, TextIO

from remote_ci_monitor import __version__
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.core import install as ci
from remote_ci_monitor.core import setup as core_setup


def _run_real(argv: Sequence[str]) -> tuple[int, str]:
    """서비스 관리자 · 사용자 도구를 돌린다 — (종료 코드, 출력). 못 찾으면 127."""
    try:
        done = subprocess.run(  # noqa: S603 — argv 는 이 모듈이 만든 목록이다
            list(argv), capture_output=True, text=True, timeout=60, stdin=subprocess.DEVNULL
        )
    except FileNotFoundError:
        return 127, f"{argv[0]}: not found"
    except subprocess.TimeoutExpired:
        return 124, f"{argv[0]}: timed out"
    return done.returncode, (done.stdout or "") + (done.stderr or "")


@dataclass
class System:
    """바깥 세계 — 서비스 함수가 쓰는 것. 시험이 통째로 바꿔 끼운다(실제 서비스 관리자 금지)."""

    run: Callable[[Sequence[str]], tuple[int, str]] = _run_real
    home: Callable[[], Path] = Path.home
    uid: Callable[[], int] = os.getuid
    scan: Callable[[], list[Any]] = rcm_setup.scan_services


SYSTEM = System()


class ServiceError(Exception):
    """서비스를 등록 · 내리기 · 지우지 못했다 — 글은 사람에게 보일 한 줄이다."""


def _gui(label: str) -> str:
    return f"{core_setup.gui_domain(SYSTEM.uid())}/{label}"


def _make_log_folder(data: bytes, manager: str) -> None:
    """서비스 파일이 로그를 쓸 폴더를 만든다 — 없으면 launchd · systemd 가 시작하지 못한다."""
    text = data.decode("utf-8", "replace")
    if manager == core_setup.LAUNCHD:
        found = re.search(r"<key>StandardOutPath</key>\s*<string>([^<]+)</string>", text)
    else:
        found = re.search(r"^StandardOutput=append:(.+)$", text, re.M)
    if found:
        Path(found.group(1).strip()).parent.mkdir(parents=True, exist_ok=True)


def _create_exclusive(path: Path, data: bytes) -> None:
    """`cp -n` — 없을 때만 만든다. 그 사이에 생겼으면 덮지 않는다."""
    try:
        fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o644)
    except FileExistsError:
        return
    with os.fdopen(fd, "wb") as fh:
        fh.write(data)
        fh.flush()
        os.fsync(fh.fileno())


def register_service(service_file: Path, *, label: str, manager: str) -> None:
    """서비스 파일을 바이트 그대로 사용자 자리에 두고 올린다(§4.10, 약속 D).

    파일은 `cp -n` + `cmp` 와 같다 — 있는 다른 파일은 덮지 않고 거절한다. launchd 는 올라간 같은
    라벨을 먼저 `bootout` 한다(IN137). 끊을 때 `disable` 했으므로 `enable` 을 먼저 부른 뒤
    `bootstrap` 한다(IN171). systemd 는 `enable --now` 가 아니라 `enable` + `restart` 다 — 도는 옛
    프로세스를 새것으로 바꾼다(IN172)."""
    data = Path(service_file).read_bytes()
    dest = core_setup.install_path(label, manager, SYSTEM.home())
    dest.parent.mkdir(parents=True, exist_ok=True)
    _make_log_folder(data, manager)
    if not os.path.lexists(dest):
        _create_exclusive(dest, data)
    if dest.read_bytes() != data:
        raise ServiceError(ci.service_differs_line(str(dest)))
    domain = core_setup.gui_domain(SYSTEM.uid())
    if manager == core_setup.LAUNCHD:
        loaded, _ = SYSTEM.run(["launchctl", "print", _gui(label)])
        if loaded == 0:
            SYSTEM.run(["launchctl", "bootout", _gui(label)])  # 올라간 옛 일은 먼저 내린다
        code, out = SYSTEM.run(["launchctl", "enable", _gui(label)])  # 끊을 때 `disable` 했다
        if code != 0:  # 켜지 않으면 다시 띄워도 재부팅 뒤에 돌아오지 않는다
            raise ServiceError(ci.enable_failed_line(label, out))
        code, _ = SYSTEM.run(["launchctl", "bootstrap", domain, str(dest)])
        if code != 0:
            raise ServiceError(ci.NO_LOGIN_SESSION)
        return
    unit = core_setup.unit_name(label)
    code, _ = SYSTEM.run(["systemctl", "--user", "daemon-reload"])
    if code != 0:
        raise ServiceError(ci.NO_USER_MANAGER)
    code, out = SYSTEM.run(["systemctl", "--user", "enable", unit])
    if code != 0:
        raise ServiceError(ci.enable_failed_line(label, out))
    code, out = SYSTEM.run(["systemctl", "--user", "restart", unit])  # 도는 옛 프로세스를 바꾼다
    if code != 0:
        raise ServiceError(ci.systemd_start_line(out))


def restart_service(label: str, *, manager: str) -> None:
    """서비스를 다시 띄운다 — launchd `kickstart -k`, systemd `restart`."""
    if manager == core_setup.LAUNCHD:
        code, out = SYSTEM.run(["launchctl", "kickstart", "-k", _gui(label)])
    else:
        code, out = SYSTEM.run(["systemctl", "--user", "restart", core_setup.unit_name(label)])
    if code != 0:
        raise ServiceError(ci.restart_failed_line(label, out))


def _in_system_place(entry: Path) -> Path | None:
    folder = rcm_setup.real_path(entry.parent)
    for place in rcm_setup.SYSTEM_SERVICE_PLACES:
        if rcm_setup.real_path(place) == folder:
            return place
    return None


def _is_ours(entry: Path, label: str, manager: str, config: Any, trusted: Sequence[Path]) -> bool:
    """이 서비스 항목이 설치 프로그램이 둔 것인가(review-m8pr3 #4). 바이트가 설정 폴더의 준비된
    사본과 같거나, 설치 표지가 그 경로를 적었거나, 부른 쪽이 넘겨받으려고 믿은 경로여야 한다.
    아무 라벨이나 지우면 M9 의 교체와 M10 의 끊기가 사람이 손으로 둔 서비스를 지울 수 있다."""
    if entry in trusted:
        return True
    try:
        data = entry.read_bytes()
    except OSError:
        return entry.is_symlink()  # 끊어진 링크는 읽을 것이 없고 링크만 없어진다
    if config is not None:
        prepared = core_setup.staged_service_dir(Path(config)) / core_setup.service_file_name(
            label, manager
        )
        with contextlib.suppress(OSError):
            if prepared.read_bytes() == data:
                return True
    marker = read_marker(SYSTEM.home() / ".local" / "share" / ci.ROOT_NAME)
    return marker is not None and any(
        f.get("kind") == "service" and f.get("path") == str(entry) for f in marker.files
    )


def remove_service(label: str, *, manager: str, from_inside: bool = False) -> None:
    """라벨의 사용자 자리 서비스를 내리고 그 항목을 지운다(§4.10, 약속 D ② · O).

    지우는 것은 서비스 자리의 항목이다 — 심링크면 링크만 없어진다(IN154). 시스템 자리의 서비스면
    아무것도 부르지 않고 거절한다(IN136). 설치 프로그램이 두지 않은 파일이면 거절한다(`_is_ours`).
    `from_inside=True` 는 그 서비스 자신의 프로세스가 부를 때라 `bootout` 도 정지도 하지 않고
    `disable` 만 한다(IN135) — 종료 0 은 다시 띄우지 않는다."""
    _remove_service(label, manager, from_inside, ())


def _remove_service(label: str, manager: str, from_inside: bool, trusted: Sequence[Path]) -> None:
    suffix = ".plist" if manager == core_setup.LAUNCHD else ".service"
    mine: list[Path] = []
    configs: dict[Path, Any] = {}
    system_place: Path | None = None
    for found in SYSTEM.scan():
        entry = getattr(found, "entry", None)
        if label not in found.names or entry is None or entry.suffix != suffix:
            continue
        place = _in_system_place(entry)
        if place is not None:
            system_place = place
        else:
            mine.append(entry)
            configs[entry] = getattr(found, "config", None)
    if system_place is not None and not mine:  # 시스템 자리는 건드리지 않는다
        raise ServiceError(ci.system_service_line(label, str(system_place)))
    if not mine:
        fallback = core_setup.install_path(label, manager, SYSTEM.home())
        if os.path.lexists(fallback):
            mine.append(fallback)
            configs[fallback] = None
    for entry in mine:  # 내리기 전에 — 남의 파일이면 아무것도 부르지 않는다
        if not _is_ours(entry, label, manager, configs.get(entry), trusted):
            raise ServiceError(ci.not_ours_line(str(entry)))
    unit = core_setup.unit_name(label)
    if not from_inside:  # 안에서 부르면 자기를 멈추지 않는다
        if manager == core_setup.LAUNCHD:
            SYSTEM.run(["launchctl", "bootout", _gui(label)])
        else:
            SYSTEM.run(["systemctl", "--user", "disable", "--now", unit])
    for entry in mine:
        try:
            os.unlink(entry)  # 항목만 — 링크면 링크만 없어진다
        except FileNotFoundError:
            pass
    if from_inside:
        if manager == core_setup.LAUNCHD:
            SYSTEM.run(["launchctl", "disable", _gui(label)])
        else:
            SYSTEM.run(["systemctl", "--user", "disable", unit])
    if manager == core_setup.SYSTEMD:
        SYSTEM.run(["systemctl", "--user", "daemon-reload"])


# ══════════════════════════════════════════════════════════════════════════════
# 설치 흐름 (§4.1 · §4.2)
# ══════════════════════════════════════════════════════════════════════════════

ROLES = ("client", "worker", "coordinator-worker", "coordinator")
SERVER_ROLES = ("coordinator", "coordinator-worker")
POLL_SECONDS = 2.0


class UsageError(Exception):
    """명령줄이 틀렸다 — 종료 2, 아무것도 만들지 않는다."""


class LinkError(Exception):
    """로그인 링크를 만들지 못했다 — 글은 사람에게 보일 까닭이다."""


class Busy(Exception):
    """다른 설치가 같은 컴퓨터에서 돌고 있다 — 종료 1."""


class _Parser(argparse.ArgumentParser):
    def error(self, message: str) -> Any:
        raise UsageError(message)

    def exit(self, status: int = 0, message: str | None = None) -> Any:
        raise UsageError(message or "usage")


def parse_args(argv: Sequence[str]) -> argparse.Namespace:
    """설치 프로그램의 일곱 플래그(§4.1). 줄인 옵션 · 코드 · 암호 · 토큰 플래그는 없다(IN29)."""
    p = _Parser(prog="rcm-install", add_help=False, allow_abbrev=False)
    p.add_argument("--role", choices=ROLES)
    p.add_argument("--server", metavar="URL")
    p.add_argument("--pair", action="store_true")
    p.add_argument("--pool", metavar="NAME")
    p.add_argument("--lanes", type=int, metavar="N")
    p.add_argument("--bind", metavar="ADDR")
    p.add_argument("--remove", action="store_true")
    return p.parse_args(list(argv))


def _real_venv_version(venv: Path) -> str | None:
    code, out = _run_real(
        [
            str(venv / "bin" / "python"),
            "-I",
            "-c",
            "import remote_ci_monitor as m; print(m.__version__)",
        ]
    )
    return out.strip() if code == 0 else None


def _real_build_venv(root: Path, version: str, wheel: Path | None, python: str) -> None:
    if wheel is None:
        raise ServiceError("no wheel to install")
    venv = root / "versions" / version / "venv"
    for argv in (
        [python, "-m", "venv", str(venv)],
        [
            str(venv / "bin" / "python"),
            "-m",
            "pip",
            "install",
            "--no-deps",
            "--no-index",
            "--disable-pip-version-check",
            str(wheel),
        ],
    ):
        code, out = _run_real(argv)
        if code != 0:
            raise ServiceError(f"could not build the virtual environment: {ci.one_line(out)}")


def _real_handover(env: Env, venv: Path, argv: Sequence[str]) -> int:
    python = str(venv / "bin" / "python")
    os.execv(python, [python, "-m", "remote_ci_monitor.install", *argv])  # noqa: S606
    return ci.EXIT_FAILED  # 닿지 않는다


def _real_registered(config: Path) -> bool:
    """짝지은 워커의 상태 파일이 registered 이고 새것인가 — 짝짓지 않은 설정은 알 수 없어 참이다."""
    from remote_ci_monitor import pair_state
    from remote_ci_monitor.config import load_worker_config

    try:
        cfg = load_worker_config(config, environ={})
    except Exception:  # noqa: BLE001
        return False
    if not cfg.pair_id:
        return True
    path = Path(cfg.data_dir).expanduser() / pair_state.PAIR_STATE_DIR / f"{cfg.pair_id}.json"
    try:
        doc = json.loads(path.read_text(encoding="utf-8"))
        at = pair_state._parse_iso(doc.get("updated_at"))
    except (OSError, ValueError):
        return False
    fresh = at is not None and (datetime.now(UTC) - at).total_seconds() < 180
    return bool(fresh and doc.get("registration") == "registered")


def _real_read_log(path: Path) -> str:
    try:
        with path.open("rb") as fh:
            fh.seek(0, os.SEEK_END)
            fh.seek(max(0, fh.tell() - 8192))
            return fh.read().decode("utf-8", "replace")
    except OSError:
        return ""


def _real_hello(config: Path) -> bool:
    from remote_ci_monitor import client as rcm_client
    from remote_ci_monitor.config import load_client_config, load_worker_config
    from remote_ci_monitor.core import pairing as cpair

    try:
        kind = ci.kinds_of(tomllib.loads(config.read_text(encoding="utf-8")))
        cfg = (
            load_worker_config(config, environ={})
            if kind == "worker"
            else load_client_config(config, environ={})
        )
        if not cfg.pair_secret:
            return True  # 짝지은 설정이 아니면 서버 확인이 없다 — 토큰이 그대로 쓰인다
        parsed = cpair.parse_pair_secret(cfg.pair_secret)
        if parsed is None:
            return False
        pair_id, key = parsed
        return rcm_client.pair_hello(cfg.server, pair_id, key).verdict == "ok"
    except Exception:  # noqa: BLE001
        return False


def _real_jobs_running(config: Path) -> bool | None:
    """도는 잡이 있는가. **모르면 None** 이다 — 데이터베이스가 없거나 읽을 수 없거나 깨졌거나 `jobs`
    표가 없을 때 「없다」 고 답하면 도는 잡 위에서 코디네이터를 내리게 된다(review-m8pr3 #1).
    업로드 중 · 실행 중 · 취소하는 중이 모두 도는 잡이다."""
    import sqlite3

    from remote_ci_monitor.config import load_server_config
    from remote_ci_monitor.core.model import BUSY_STATES, UPLOADING

    states = sorted(BUSY_STATES | {UPLOADING})
    try:
        cfg = load_server_config(config, environ={}, check_tools=False)
        db = cfg.data_dir / "rcm.sqlite3"
        if not db.is_file():
            return None
        con = sqlite3.connect(f"file:{db}?mode=ro", uri=True)
        try:
            marks = ",".join("?" * len(states))
            row = con.execute(
                f"SELECT COUNT(*) FROM jobs WHERE state IN ({marks})",  # noqa: S608
                states,
            ).fetchone()
        finally:
            con.close()
        return bool(row and row[0])
    except Exception:  # noqa: BLE001 — 모르면 모른다고 답한다
        return None


def _real_healthy(config: Path) -> bool:
    import urllib.request

    from remote_ci_monitor.config import load_server_config

    try:
        cfg = load_server_config(config, environ={})
        host = "127.0.0.1" if cfg.server.bind in ("0.0.0.0", "") else cfg.server.bind
        with urllib.request.urlopen(  # noqa: S310
            f"http://{host}:{cfg.server.port}/api/health", timeout=3
        ) as resp:
            return bool(resp.status == 200)
    except Exception:  # noqa: BLE001
        return False


@dataclass
class Env:
    """바깥 세계 — 시험이 칸마다 바꿔 끼운다. 기본값이 진짜 컴퓨터다."""

    home: Path = field(default_factory=Path.home)
    platform: str = sys.platform
    environ: dict[str, str] = field(default_factory=lambda: dict(os.environ))
    out: TextIO = field(default_factory=lambda: sys.stdout)
    err: TextIO = field(default_factory=lambda: sys.stderr)
    version: str = __version__
    python: str = sys.executable
    world: Callable[[], Any] = rcm_setup.World
    setup_run: Callable[[Any, Any], int] = rcm_setup.run
    scan: Callable[[], list[Any]] = lambda: SYSTEM.scan()  # noqa: E731
    build_venv: Callable[[Path, str, Path | None, str], None] = _real_build_venv
    venv_version: Callable[[Path], str | None] = _real_venv_version
    handover: Callable[[Any, Path, Sequence[str]], int] = _real_handover
    clock: Callable[[], float] = field(default=lambda: __import__("time").monotonic())
    sleep: Callable[[float], None] = field(default=lambda s: __import__("time").sleep(s))
    registered: Callable[[Path], bool] = _real_registered
    read_log: Callable[[Path], str] = _real_read_log
    hello: Callable[[Path], bool] = _real_hello
    ticket_link: Callable[[Path | None, Any], str] = lambda config, env: make_link(  # noqa: E731
        config, environ=env.environ
    )
    jobs_running: Callable[[Path], bool | None] = _real_jobs_running
    healthy: Callable[[Path], bool] = _real_healthy

    @property
    def root(self) -> Path:
        return self.home / ".local" / "share" / ci.ROOT_NAME

    @property
    def lock_path(self) -> Path:
        return self.home / ".local" / "share" / ci.LOCK_NAME

    @property
    def bin_link(self) -> Path:
        return self.home / ".local" / "bin" / "rcm"

    def say(self, line: str, *, stream: str = "err", log: str | None = None) -> None:
        """한 줄을 터미널에 내고 설치 로그에도 남긴다. 로그에 남길 글이 따로 있으면 `log` 다."""
        (self.out if stream == "out" else self.err).write(line + "\n")
        (self.out if stream == "out" else self.err).flush()
        self.log(line if log is None else log)

    def log(self, line: str) -> None:
        path = self.root / ci.LOG_NAME
        if not self.root.is_dir() or self.root.is_symlink():
            return
        with contextlib.suppress(OSError):
            fd = os.open(path, os.O_WRONLY | os.O_CREAT | os.O_APPEND, 0o600)
            with os.fdopen(fd, "a", encoding="utf-8") as fh:
                fh.write(line + "\n")


# ── 표지 · 설치 자리 ──────────────────────────────────────────────────────────


def read_marker(root: Path) -> ci.Marker | None:
    try:
        return ci.parse_marker((root / ci.MARKER_NAME).read_text(encoding="utf-8"))
    except OSError:
        return None


def write_marker(root: Path, marker: ci.Marker) -> None:
    """임시 파일에 쓰고 fsync 한 뒤 rename 한다 — 반쯤 쓴 표지가 남지 않는다."""
    fd, tmp = tempfile.mkstemp(prefix=".marker-", dir=root)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            fh.write(marker.text())
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, 0o600)
        os.replace(tmp, root / ci.MARKER_NAME)
    except BaseException:
        with contextlib.suppress(OSError):
            os.unlink(tmp)
        raise


def root_state(root: Path) -> str:
    """`none` · `empty` · `marked` · `unmarked` · `link`."""
    if root.is_symlink():
        return "link"
    if not root.exists():
        return "none"
    if not root.is_dir():
        return "unmarked"
    if read_marker(root) is not None:
        return "marked"
    return "empty" if not any(root.iterdir()) else "unmarked"


@contextlib.contextmanager
def locked(env: Env) -> Iterator[None]:
    """설치 자리 밖의 잠금 — 기다리지 않는다(§4.1). 다른 실행이 쥐고 있으면 `Busy`."""
    path = env.lock_path
    path.parent.mkdir(parents=True, exist_ok=True)
    fd = os.open(path, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        try:
            fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        except OSError:
            raise Busy(ci.ANOTHER_RUNNING) from None
        yield
    finally:
        os.close(fd)


def _inside(path: Path, root: Path) -> bool:
    real, base = Path(os.path.realpath(path)), Path(os.path.realpath(root))
    return real == base or base in real.parents


def prune_versions(root: Path, current: str | None, previous: str | None) -> None:
    """쓰고 있는 판과 그 앞 판을 뺀 `versions/` 의 나머지를 지운다. 자리 안의 폴더만 지우고 심링크는
    따라가지 않고 링크만 지운다(IN121)."""
    folder = root / "versions"
    if not folder.is_dir():
        return
    for name in ci.versions_to_prune([p.name for p in folder.iterdir()], current, previous):
        entry = folder / name
        if entry.is_symlink():
            entry.unlink()
        elif entry.is_dir() and _inside(entry, root):
            shutil.rmtree(entry)


def point_current(root: Path, version: str) -> None:
    """`current` 를 원자적으로 바꾼다 — 새 링크를 만들고 `rename` 으로 덮는다(IN120)."""
    tmp = root / f"current.tmp-{os.getpid()}"
    with contextlib.suppress(FileNotFoundError):
        tmp.unlink()
    tmp.symlink_to(Path("versions") / version)
    os.replace(tmp, root / "current")


def _points_into(link: Path, root: Path) -> bool:
    """심링크 `link` 의 대상이 `root` 폴더 **안**인가 — 글자 앞부분이 아니라 경로 마디로 본다
    (`…/rcm-install-other` 는 `…/rcm-install` 안이 아니다, review-m8pr3 #6)."""
    if not link.is_symlink():
        return False
    target = Path(os.path.normpath(link.parent / os.readlink(link)))
    return target.is_relative_to(Path(os.path.normpath(root)))


def _link_bin(env: Env) -> None:
    """`~/.local/bin/rcm` — 이 설치 자리의 링크일 때만 바꾼다. 다른 것은 그대로 두고 알린다."""
    link, target = env.bin_link, env.root / "current" / "bin" / "rcm"
    link.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(link):
        ours = _points_into(link, env.root)
        if not ours:
            env.say(ci.foreign_rcm_line(str(link), str(target)))
            return
        link.unlink()
    link.symlink_to(target)


def _path_line(env: Env, marker: ci.Marker) -> bool:
    """PATH 에 `~/.local/bin` 이 없으면 시작 파일에 표시한 줄을 한 번 더한다. 방금 썼으면 참."""
    if ci.on_path(env.home / ".local" / "bin", env.environ.get("PATH", "")):
        return False
    target = ci.rc_target(env.environ.get("SHELL"), env.platform, env.home)
    if target is None:
        env.say(ci.path_unknown_shell_line())
        return False
    rc, line = target
    existing = rc.read_text(encoding="utf-8") if rc.exists() else ""
    marker.add_file(rc, "rc", line=line)
    if ci.PATH_MARK in existing:
        return False
    rc.parent.mkdir(parents=True, exist_ok=True)
    glue = "" if not existing or existing.endswith("\n") else "\n"
    rc.write_text(existing + glue + line + "\n", encoding="utf-8")
    return True


# ── 서비스를 보고 갈린다 · 넘겨받기 ──────────────────────────────────────────


def _render_worker_service(
    manager: str, *, rcm: Path, config: Path, home: Path, label: str
) -> bytes:
    """넘겨받은 워커의 새 서비스 파일 — setup 이 그리는 워커 서비스와 같은 모양이다."""
    from remote_ci_monitor import cli

    log = core_setup.log_dir(manager, home) / core_setup.log_file_name(label)
    if manager == core_setup.LAUNCHD:
        import plistlib

        doc = plistlib.loads(cli.worker_plist(rcm, config, home))
        doc["Label"] = label
        doc["StandardOutPath"] = doc["StandardErrorPath"] = str(log)
        return plistlib.dumps(doc)
    return core_setup.worker_unit(
        rcm=rcm, config=config, home=home, label=label, log=log, path=cli.WORKER_SERVICE_PATH
    )


def _stage(config: Path, label: str, manager: str, data: bytes) -> Path:
    """준비된 사본 — 설정 폴더의 `service/` 에 먼저 쓰고 서비스 자리에는 같은 바이트다(M13-4)."""
    staged = core_setup.staged_service_dir(config) / core_setup.service_file_name(label, manager)
    staged.parent.mkdir(parents=True, exist_ok=True)
    staged.write_bytes(data)
    return staged


def _adopt(env: Env, marker: ci.Marker, old: Any, manager: str) -> None:
    """pipx 로 깐 옛 워커 서비스를 설치 프로그램의 것으로 바꾼다(§4.10). 짝짓지 않는다."""
    label = core_setup.STANDARD_LABELS["worker"]
    entry = Path(old.entry) if old.entry is not None else Path(old.file)
    config = Path(old.config) if old.config is not None else None
    if config is None:
        raise ServiceError("the old worker service names no config — nothing was changed")
    kept = env.root / "adopted-services" / entry.name
    kept.parent.mkdir(parents=True, exist_ok=True)
    kept.write_bytes(Path(old.file).read_bytes())
    _remove_service(label, manager, False, (entry,))  # 넘겨받는 서비스라서 이 항목은 믿는다
    marker.role, marker.label = "worker", label
    marker.add_file(config, "config", adopted=True)
    marker.add_file(kept, "adopted-service")
    write_marker(env.root, marker)
    data = _render_worker_service(
        manager, rcm=env.root / "current" / "bin" / "rcm", config=config, home=env.home, label=label
    )
    staged = _stage(config, label, manager, data)
    register_service(staged, label=label, manager=manager)
    marker.add_file(core_setup.install_path(label, manager, env.home), "service")
    env.say(f"took over the worker service {label}; the old one is kept at {kept}")
    if old.venv:
        env.say(f"the old install at {old.venv} was left as it was")


# ── 단계 하나 · 둘 ────────────────────────────────────────────────────────────


def bootstrap(argv: Sequence[str], *, wheel: Path | None = None, env: Env | None = None) -> int:
    """sh 가 받아 둔 wheel 위에서 도는 첫 단계(§4.1) — 임시 폴더 밖에 무엇을 쓰기 전에 거절할 것을
    거절하고, 잠금 · 표지 · venv 를 만든 뒤 venv 의 Python 에 넘긴다."""
    env = env or Env()
    try:
        args = parse_args(argv)
    except UsageError as e:
        env.err.write(f"rcm-install: {e}\n")
        return ci.EXIT_USAGE
    state = root_state(env.root)
    verdict = ci.judge_services(env.scan(), marked=state == "marked")
    if verdict.kind == "refuse":
        for line in verdict.lines:
            env.err.write(line + "\n")
        return verdict.code
    try:
        with locked(env):
            state = root_state(env.root)
            if state == "link":
                env.err.write(ci.root_is_a_link_line(str(env.root)) + "\n")
                return ci.EXIT_USAGE
            if state == "unmarked":
                env.err.write(ci.root_is_unmarked_line(str(env.root)) + "\n")
                return ci.EXIT_USAGE
            if args.remove:
                return remove(env)
            if state in ("none", "empty"):
                env.root.mkdir(parents=True, exist_ok=True)
                os.chmod(env.root, 0o700)
                write_marker(env.root, ci.Marker(root=str(env.root)))
            marker = read_marker(env.root) or ci.Marker(root=str(env.root))
            code = _build_version(env, marker, wheel)
            if code != ci.EXIT_OK:
                return code
    except Busy as e:
        env.err.write(f"rcm-install: {e}\n")
        return ci.EXIT_FAILED
    return env.handover(env, env.root / "versions" / env.version / "venv", list(argv))


def _build_version(env: Env, marker: ci.Marker, wheel: Path | None) -> int:
    vdir = env.root / "versions" / env.version
    if not (vdir / ci.OK_NAME).exists():
        if os.path.lexists(vdir):
            if vdir.is_symlink():
                vdir.unlink()
            elif _inside(vdir, env.root):
                shutil.rmtree(vdir)
        try:
            env.build_venv(env.root, env.version, wheel, env.python)
        except ServiceError as e:
            env.say(f"rcm-install: {e}")
            return ci.EXIT_FAILED
        if env.venv_version(vdir / "venv") != env.version:
            env.say(f"rcm-install: the new virtual environment is not rcm {env.version}")
            return ci.EXIT_FAILED
        with contextlib.suppress(FileExistsError):
            (vdir / "bin").symlink_to(Path("venv") / "bin")
        (vdir / ci.OK_NAME).write_text(env.version + "\n", encoding="utf-8")
    if env.version not in marker.versions:
        marker.versions.append(env.version)
        write_marker(env.root, marker)
    return ci.EXIT_OK


def main(argv: Sequence[str] | None = None, *, env: Env | None = None) -> int:
    """`python -m remote_ci_monitor.install` — venv 안에서 도는 둘째 단계와 `--remove`."""
    env = env or Env()
    args_in = list(sys.argv[1:] if argv is None else argv)
    try:
        args = parse_args(args_in)
    except UsageError as e:
        env.err.write(f"rcm-install: {e}\n")
        return ci.EXIT_USAGE
    try:
        with locked(env):
            state = root_state(env.root)
            if args.remove:
                return remove(env)
            if state != "marked":
                env.err.write("rcm-install: nothing is installed here — run the install line\n")
                return ci.EXIT_USAGE
            try:
                return _install(env, args)
            except ServiceError as e:
                env.say(f"rcm-install: {e}")
                return ci.EXIT_FAILED
    except Busy as e:
        env.err.write(f"rcm-install: {e}\n")
        return ci.EXIT_FAILED


def _setup_namespace(args: argparse.Namespace) -> argparse.Namespace:
    """setup 에 넘길 인자 — 사람이 주지 않으면 `--role` 을 넘기지 않는다(약속 C)."""
    parts: list[str] = []
    if args.role:
        parts += ["--role", args.role]
    if args.pair:
        parts.append("--pair")
    elif args.role not in SERVER_ROLES:
        parts.append("--knock")
    for flag, value in (
        ("--server", args.server),
        ("--pool", args.pool),
        ("--lanes", args.lanes),
        ("--bind", args.bind),
    ):
        if value is not None:
            parts += [flag, str(value)]
    if args.role in SERVER_ROLES:
        parts.append("--yes")
        if args.bind is None:
            parts += ["--bind", "0.0.0.0"]
    ns = rcm_setup.build_parser().parse_args(parts)
    ns._argv = parts
    return ns


def _config_of(marker: ci.Marker) -> Path | None:
    for f in marker.files:
        if f.get("kind") == "config":
            return Path(f["path"])
    return None


def _manager(env: Env) -> str:
    manager = core_setup.manager_of(env.platform)
    if manager is None:
        raise ServiceError(f"no service manager on {env.platform}")
    return manager


def _wait_registered(env: Env, config: Path, log: Path | None, label: str) -> bool:
    """워커가 코디네이터에 등록될 때까지(§4.2 13). 60 초, Local Network 에 막혀 있으면 5 분까지."""
    manager = _manager(env)
    start = env.clock()
    blocked_said = False
    next_restart = start
    while True:
        if env.registered(config):
            return True
        now = env.clock()
        tail = env.read_log(log) if log is not None else ""
        blocked = env.platform.startswith("darwin") and bool(ci.LOCAL_NETWORK_RE.search(tail))
        if blocked:
            if not blocked_said:
                env.say(ci.local_network_wait_line("the rcm worker"))
                blocked_said = True
            if now >= next_restart:
                with contextlib.suppress(ServiceError):
                    restart_service(label, manager=manager)
                next_restart = now + ci.LOCAL_NETWORK_RETRY_SECONDS
            if now - start >= ci.LOCAL_NETWORK_SECONDS - 1:
                env.say(ci.local_network_blocked_line("the rcm worker"))
                return False
        elif now - start >= ci.READY_SECONDS:
            env.say(ci.not_registered_line(str(log or "—"), ci.one_line(tail[-200:], 160)))
            return False
        env.sleep(POLL_SECONDS)


def _install(env: Env, args: argparse.Namespace) -> int:
    marker = read_marker(env.root)
    assert marker is not None
    manager = core_setup.manager_of(env.platform)
    config = _config_of(marker)
    have_service = bool(
        marker.label
        and manager
        and os.path.lexists(core_setup.install_path(marker.label, manager, env.home))
    )
    # 이미 설치된 워커 — 새 판은 지어 두되 `current` 와 서비스는 그대로다(568)
    if marker.role == "worker" and have_service:
        env.say(ci.FOLLOWS_COORDINATOR)
        return _finish(env, marker, config, None, announce=False)
    if marker.role in SERVER_ROLES and have_service:
        env.say("rcm-install: upgrading a coordinator is not part of this release of the installer")
        return ci.EXIT_FAILED
    # 첫 설치(또는 이어가기): `current` 를 놓고 `rcm` 링크를 건다
    previous = None
    if (env.root / "current").is_symlink():
        previous = os.path.basename(os.readlink(env.root / "current"))
    point_current(env.root, env.version)
    _link_bin(env)
    verdict = ci.judge_services(env.scan(), marked=marker.role is not None)
    log_path: Path | None = None
    label = marker.label
    if verdict.kind == "adopt" and manager:
        _adopt(env, marker, verdict.adopt, manager)
        config = _config_of(marker)
        label = marker.label
        return _ready_and_finish(env, marker, config, label, None, previous)
    paired = marker.role in SERVER_ROLES or (config is not None and env.hello(config))
    if config is None or not config.exists() or not paired:
        plan_box: list[Any] = []
        world = env.world()
        world.on_written = plan_box.append
        world.report = False
        world.find_rcm = lambda: (env.root / "current" / "bin" / "rcm", False)
        code = env.setup_run(_setup_namespace(args), world)
        if code != 0:
            return code
        if not plan_box:
            env.say("rcm-install: setup finished without writing a config")
            return ci.EXIT_FAILED
        plan = plan_box[0]
        marker.role, marker.label = plan.role, plan.label
        marker.add_file(plan.config, "config")
        write_marker(env.root, marker)
        config, label, log_path = plan.config, plan.label, plan.log
        if plan.service is not None and plan.manager:
            if plan.role == "worker" and not _is_python_worker(plan.config):
                env.say("rcm-install: this installer pairs Python workers only")
                return ci.EXIT_FAILED
            register_service(plan.service, label=plan.label or "", manager=plan.manager)
            marker.add_file(
                core_setup.install_path(plan.label or "", plan.manager, env.home), "service"
            )
    elif marker.role in ("worker", *SERVER_ROLES) and label and manager:
        staged = core_setup.staged_service_dir(config) / core_setup.service_file_name(
            label, manager
        )
        if staged.exists():
            register_service(staged, label=label, manager=manager)
    return _ready_and_finish(env, marker, config, label, log_path, previous)


def _is_python_worker(config: Path) -> bool:
    from remote_ci_monitor.config import load_worker_config

    try:
        return load_worker_config(config, environ={}).implementation == ci.WORKER_IMPLEMENTATION
    except Exception:  # noqa: BLE001
        return True  # 읽지 못하면 막지 않는다 — 서비스가 시작할 때 드러난다


def _ready_and_finish(
    env: Env,
    marker: ci.Marker,
    config: Path | None,
    label: str | None,
    log_path: Path | None,
    previous: str | None,
) -> int:
    write_marker(env.root, marker)
    if marker.role == "worker" and config is not None and label:
        if log_path is None:
            log_path = core_setup.log_dir(_manager(env), env.home) / core_setup.log_file_name(label)
        if not _wait_registered(env, config, log_path, label):
            return ci.EXIT_FAILED
    elif marker.role in SERVER_ROLES and config is not None:
        if not _wait_healthy(env, config):
            return ci.EXIT_FAILED
    return _finish(env, marker, config, previous, announce=True)


def _wait_healthy(env: Env, config: Path) -> bool:
    start = env.clock()
    while not env.healthy(config):
        if env.clock() - start >= ci.READY_SECONDS:
            env.say(f"the coordinator did not answer within {int(ci.READY_SECONDS)} seconds")
            return False
        env.sleep(POLL_SECONDS)
    return True


def _finish(
    env: Env, marker: ci.Marker, config: Path | None, previous: str | None, *, announce: bool
) -> int:
    """링크 · PATH 줄 · 옛 판 지우기 · 요약. 종료 코드는 건드리지 않는다."""
    try:
        link = env.ticket_link(config, env)
    except LinkError as e:
        env.say(ci.link_failed_line(str(e)))
    else:
        env.say(ci.link_line(link), stream="out", log=ci.LINK_LOGGED)
    wrote = _path_line(env, marker)  # 모든 역할에 넣는다 — 워커도 `rcm web` 을 칠 수 있어야 한다
    write_marker(env.root, marker)
    here = env.root / "current"
    current = os.path.basename(os.readlink(here)) if here.is_symlink() else None
    prune_versions(env.root, current, previous)
    env.say(f"rcm {env.version} is installed — the command is {env.bin_link}")
    if wrote:
        env.say(ci.OPEN_A_NEW_TERMINAL)
    return ci.EXIT_OK


# ── 지우기 ────────────────────────────────────────────────────────────────────


def remove(env: Env) -> int:
    """`--remove` — 서비스 · `rcm` 링크 · PATH 줄 · 설치 자리를 지운다. 설정과 데이터는 남긴다."""
    marker = read_marker(env.root) if root_state(env.root) == "marked" else None
    if marker is None:
        env.err.write(f"rcm-install: nothing to remove — {env.root} is not rcm-install's\n")
        return ci.EXIT_USAGE
    config = _config_of(marker)
    if marker.role in SERVER_ROLES:
        running = env.jobs_running(config) if config is not None else None
        if running is None:  # 모르면 내리지 않는다
            env.say(ci.jobs_unknown_line())
            return ci.EXIT_FAILED
        if running:
            env.say(ci.coordinator_busy_line())
            return ci.EXIT_FAILED
    kept = list(marker.kept)
    manager = core_setup.manager_of(env.platform)
    if marker.label and manager:
        try:
            remove_service(marker.label, manager=manager, from_inside=False)
        except ServiceError as e:
            env.say(f"rcm-install: {e}")
            return ci.EXIT_FAILED
    link = env.bin_link
    if _points_into(link, env.root):
        link.unlink()
    for f in marker.files:
        if f.get("kind") == "rc":
            rc = Path(f["path"])
            with contextlib.suppress(OSError):
                text = rc.read_text(encoding="utf-8")
                rc.write_text(ci.strip_marked_lines(text), encoding="utf-8")
    if env.root.is_dir() and not env.root.is_symlink():  # 심링크는 따라가지 않는다
        shutil.rmtree(env.root)
    for path in kept:
        env.say(ci.kept_line(path, path, removing=True))
    env.say("rcm-install: removed — the config and data folders were left as they were")
    return ci.EXIT_OK


# ── 이 컴퓨터에서 웹 열기(§4.16) ─────────────────────────────────────────────


def _host_label(environ: Mapping[str, str]) -> str:
    name = socket.gethostname().split(".")[0]
    return re.sub(r"[^A-Za-z0-9._-]", "-", name) or "this-computer"


def _default_config(environ: Mapping[str, str]) -> Path | None:
    from remote_ci_monitor.config import (
        ConfigError,
        find_client_config,
        find_server_config,
        user_config_dir,
    )

    try:
        found = find_server_config(None)
        if found is not None:
            return found
        worker = user_config_dir() / "worker.toml"
        if worker.is_file():
            return worker
        return find_client_config(None)
    except ConfigError:
        return None


def make_link(
    config: Path | None,
    *,
    environ: Mapping[str, str],
    now: datetime | None = None,
) -> str:
    """로그인 링크 한 줄의 주소 — 한 번 쓰는 표(`lt-…`)를 싣고 토큰은 싣지 않는다(약속 F).

    서버 설정이면 이 컴퓨터의 DB 에 표의 행을 직접 쓴다(루프백 · admin). 워커나 클라이언트 설정이면
    코디네이터에 표를 청한다 — 워커 토큰은 `/worker/login-ticket`, 그 밖은 `/api/login-tickets`."""
    from remote_ci_monitor.config import ConfigError

    path = config if config is not None else _default_config(environ)
    if path is None or not Path(path).is_file():
        raise LinkError(f"no rcm config {path or 'on this computer'}")
    try:
        raw = tomllib.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError) as e:
        raise LinkError(f"cannot read {path}: {e}") from None
    kind = ci.kinds_of(raw)
    try:
        if kind == "server":
            return _server_link(Path(path), environ, now)
        return _asked_link(Path(path), kind)
    except ConfigError as e:
        raise LinkError(str(e)) from None


def _server_link(path: Path, environ: Mapping[str, str], now: datetime | None) -> str:
    from remote_ci_monitor.config import load_server_config
    from remote_ci_monitor.store import Store, StoreError

    cfg = load_server_config(path, environ=dict(environ))
    label = _host_label(environ)
    ticket = Store.new_login_ticket()
    try:
        store = Store(cfg.data_dir / "rcm.sqlite3")
        try:
            store.put_login_ticket(
                ticket,
                kind="admin",
                name=f"{label}-web",
                paired_host=label,
                sources=["local"],
                parent=None,
                now=now or datetime.now(UTC),
            )
        finally:
            store.close()
    except (StoreError, OSError) as e:
        raise LinkError(f"cannot open the coordinator's database ({e})") from None
    bind = cfg.server.bind
    address = bind if bind not in ("0.0.0.0", "", "::") else "127.0.0.1"
    return ci.login_url(address, cfg.server.port, ticket)


def _asked_link(path: Path, kind: str) -> str:
    from remote_ci_monitor import cli
    from remote_ci_monitor.client import ClientError
    from remote_ci_monitor.config import load_client_config, load_worker_config

    if kind == "worker":
        cfg: Any = load_worker_config(path, environ={})
        route = "/worker/login-ticket"
    else:
        cfg = load_client_config(path, environ={})
        route = "/api/login-tickets"
    if not cfg.server or cfg.server.strip().lower() == "auto":
        raise LinkError("the config names no coordinator address")
    if not cfg.token:
        raise LinkError("the config holds no token")
    try:
        client = cli._client_for(cfg)
        status, _, body = client._request("POST", route, json_body={})
    except ClientError as e:
        raise LinkError(str(e)) from None
    if status != 200:
        raise LinkError(f"the coordinator answered {status}")
    try:
        ticket = json.loads(body)["ticket"]
    except (ValueError, KeyError, TypeError):
        raise LinkError("the coordinator's answer had no ticket") from None
    return f"{cfg.server.rstrip('/')}/#/token/{ticket}"


def cmd_web_link(config: str | None, environ: Mapping[str, str] | None = None) -> int:
    """`rcm web` — 로그인 링크 한 줄을 찍는다. 종료 0 · 1 · 2."""
    env = dict(os.environ if environ is None else environ)
    try:
        link = make_link(Path(config).expanduser() if config else None, environ=env)
    except LinkError as e:
        sys.stderr.write(f"rcm: could not make the sign-in link: {e}\n")
        return ci.EXIT_FAILED
    sys.stdout.write(ci.link_line(link) + "\n")
    return ci.EXIT_OK


if __name__ == "__main__":
    sys.exit(main())
