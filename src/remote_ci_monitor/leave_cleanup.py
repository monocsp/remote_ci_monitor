"""끊은 뒤의 치우기 (M10 §4.4 · §13 2 ~ 17 행).

**원칙.** 살아 있는 데이터를 제자리에서 지우지 않는다. 워커 `data_path` 의 이름들은 그때
`worker.toml` 에 있는 토큰의 것이고, 주인이 바뀌는 순간은 `worker.toml` 을 쓰는 순간 하나다. 그래서
설정 잠금(`config_lock`) 안에서 이름들을 옆 폴더 `.rcm-left-<hex 32자>/` 로 옮기고(이름 바꾸기는
크기와 상관없이 한 번의 호출이다), 잠금 없이 옮긴 것만 지운다. 서비스와 `worker.toml` 은 마지막이다.
서비스가 남아 있는 동안은 어디서 꺼져도 다음 기동이 이어 간다.

차례(안): ① 표식 `left` → ② 살아 있는 워커 · 남은 잡 확인(3b) → ③ 옮기기(잠금 안) → ④ 지우기(잠금
없음) → ⑤ 마무리(잠금 안: 서비스 → 준비된 서비스 파일 → `worker.toml` → 표식). 밖(`rcm leave`)은
① 뒤에 잠금을 쥐고 토큰을 견준 다음 서비스를 먼저 멈추고 해제한 뒤 같은 차례를 따른다.

토큰 대조는 세 번이다(시작 · 옮기기 · 마무리, 마무리는 `worker.toml` 을 옆으로 옮긴 뒤 한 번 더).
모두 `_still_ours` 가 설정을 새로 읽어 판정한다.
"""

from __future__ import annotations

import contextlib
import errno
import os
import re
import secrets
import stat
import sys
import time
import tomllib
from collections.abc import Callable, Collection
from dataclasses import dataclass, field
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from remote_ci_monitor import (
    config_lock,
    install,
    leave_marker,
    leave_ssh_flag,
    paths,
    ssh_offer,
    winapi,
    winfiles,
)
from remote_ci_monitor import setup as rcm_setup
from remote_ci_monitor.core import setup as core_setup
from remote_ci_monitor.core import winrules

#: 옮기는 이름들 — 열둘(§13 14 행). M13 이 같은 목록을 쓴다. 없는 이름은 건너뛴다
TAKEN_NAMES: tuple[str, ...] = (
    "workspaces",
    "jobs",
    "artifacts",
    "mirrors",
    "worker-sessions",
    "pair-state",
    "ssh",
    "tree-cache",
    "server-moved.json",
    "leave-notifier.log",
    "helper-retired.lock",
    "helper-handover.lock",
)
ASIDE_RE = re.compile(r"^\.rcm-left-[0-9a-f]{32}$")
SESSION_RE = re.compile(r"^[0-9a-f]{32}$")
DEFAULT_GRACE_SECONDS = 10.0
#: 조각 폴더를 지우기 앞에 두는 쉼(초) — 시험이 늦춘다. 0.2초마다 멈춤을 본다
SWEEP_DELAY = 0.0
NAP_SECONDS = 0.2
ADMINS_SID = "S-1-5-32-544"


@dataclass
class CleanResult:
    """치우기의 결과.

    `state` 는 `done` · `other_token` · `live_worker` · `unknown_job` · `blocked` · `stopped` ·
    `cannot_lock` · `in_use` 이다. `left` 는 지우지 못해 남은 조각 폴더(`in_use` 에서는 Windows 에서
    누가 쥐고 있어 옮기지 못한 이름도), `blocked` 는 rcm 이 지울 수 없는 서비스 파일(시스템 자리),
    `kept` 는 멈추면서 그대로 둔 `worker.toml` 과 `data_path` 다. `in_use` 는 Windows 에서만 난다
    (결정 754): 표식 `left` 를 남기고 다음 기동이나 다음 `rcm leave` 가 이어서 치운다.
    `admin_key` 는 관리자 계정이라 관리자 키 파일의 rcm 줄이 다음 승격 실행 때까지 남는다는
    뜻이다: `admin`(관리자다) · `unknown`(판정하지 못해 관리자로 본다) · 빈 글자."""

    state: str
    left: list[str] = field(default_factory=list)
    blocked: list[str] = field(default_factory=list)
    kept: list[str] = field(default_factory=list)
    admin_key: str = ""
    #: `left` 가운데 rcm 이 스스로 지우지 않는 것(남의 계정 소유 · 링크) — 사용자가 직접 치운다
    skipped: list[str] = field(default_factory=list)


def _rename(src: Any, dst: Any) -> None:
    """이름 바꾸기. Windows 는 누가 잠깐 쥔 것을 2초까지 다시 해 본다(결정 754)."""
    if winapi.IS_WINDOWS:
        winfiles.rename(src, dst)
    else:
        os.rename(src, dst)


class Hooks:
    """시험이 바꿔 끼우는 자리. `at(point)` 는 차례의 이름 있는 지점에서 불린다."""

    rename: Callable[[Any, Any], None] = staticmethod(_rename)
    unlink: Callable[[Any], None] = staticmethod(os.unlink)
    mkdir: Callable[..., None] = staticmethod(os.mkdir)

    @staticmethod
    def at(point: str) -> None:
        return None


HOOKS = Hooks()


def _say(line: str) -> None:
    print(line, file=sys.stderr)


def _never() -> bool:
    return False


def _now() -> str:
    return datetime.now(UTC).strftime("%Y-%m-%dT%H:%M:%SZ")


# ── 대조 ─────────────────────────────────────────────────────────────────────


def _still_ours(config: Path, token_sha256: str) -> Path | None:
    """설정을 새로 읽어 토큰이 아직 이 토큰이면 워커 `data_path`, 아니면 None(§13 7 행).

    견주는 값은 파일의 `token` 이고, 파일에 없을 때만 env `RCM_WORKER_TOKEN` 이다."""
    got = leave_marker.worker_file(config)
    if got is None:
        return None
    token = got[0] or os.environ.get("RCM_WORKER_TOKEN") or None
    if token is None or leave_marker.token_sha256(token) != token_sha256:
        return None
    return got[1]


# ── 지우기(8 행) ─────────────────────────────────────────────────────────────


def _fail(path: Path, e: OSError, failed: list[str], log: Callable[[str], None]) -> None:
    failed.append(str(path))
    log(f"cannot remove {path}: {e.strerror or type(e).__name__}")


def _in_piece(path: Path) -> bool:
    """`path` 가 조각 폴더(`.rcm-left-<hex 32자>`)이거나 그 안인가 — 모드는 거기서만 바꾼다."""
    return any(ASIDE_RE.match(part) for part in path.parts)


def _mine(path: Path, st: os.stat_result) -> bool:
    """이 사용자의 것인가(POSIX: `st_uid`). Windows 는 `st_uid` 가 늘 0 이라 `_foreign` 이 본다."""
    return st.st_uid == os.getuid()


def _owner_is_admins(path: Path) -> bool:
    """폴더의 소유자가 Administrators 그룹(`S-1-5-32-544`)인가. 읽지 못하면 아니다."""
    try:
        owner = winrules.parse_sddl(winapi.read_sddl(path)).owner
        with contextlib.suppress(OSError):  # 소유자도 줄임말(`BA`)로 적힐 수 있다
            owner = winapi.full_sid(owner)
    except Exception:  # noqa: BLE001 — 읽지 못한 소유자는 Administrators 가 아니다
        return False
    return owner == ADMINS_SID


def _foreign(path: Path, trusted: Collection[Path]) -> str | None:
    """Windows 에서 쓸어 내면 안 되는 조각이면 그 까닭, 아니면 None. 정션 · 심링크는 따라가지 않고
    남의 계정 소유도 건드리지 않는다(F10, WM28). 소유자를 읽지 못하면 남의 것이다 — 거짓은
    건너뜀이지 지움이 아니다. 이번 실행이 만든 조각(`trusted`)은 소유자를 보지 않는다: 승격된 셸이
    만든 폴더의 소유자는 Administrators 라서 rcm 자신의 조각이 남의 것으로 보인다(F2). 앞 실행이
    승격된 채 만들어 남긴 조각도 그렇다: 소유자가 Administrators 이고 이 계정이 관리자 그룹이면
    (판정하지 못해도 관리자로 본다) 우리 것이다(R2-2). 링크인지는 어느 경우에나 먼저 본다."""
    if winfiles.is_reparse(path):
        return "a link or junction"
    owned = path in trusted or winfiles.owned_by_me(path)  # mutcheck: win-leave-owner-unchecked
    if owned:
        return None
    if _owner_is_admins(path):
        # UNKNOWN 도 우리 것이다: 이 검사는 이 사용자 자기 데이터 폴더 안의 `.rcm-left-<hex32>`
        # 폴더에만 닿는다. 판정하지 못했을 때의 한계는 docs/operating.md 에 적혀 있다
        if leave_ssh_flag.admin_kind() != leave_ssh_flag.NOT_ADMIN:
            return None
        return "owned by the Administrators group, and this account is not one of them"
    return "owned by another account"


def _remove_link(path: Path, failed: list[str], log: Callable[[str], None]) -> None:
    """Windows 의 정션 · 심링크는 링크 자신만 지운다. 가리키는 곳은 건드리지 않는다. 읽기 전용은
    풀고 지운다(`winfiles` 가 폴더 링크를 어느 쪽이 지우는지도 가린다). 남았으면 알린다."""
    winfiles._remove_link(path)
    if os.path.lexists(path):
        _fail(path, PermissionError(errno.EACCES, "the link could not be removed"), failed, log)


def _remove(
    path: Path, stop: Callable[[], bool], log: Callable[[str], None], failed: list[str]
) -> bool:
    """`path` 를 지운다. 링크는 링크만, 폴더는 링크를 따라가지 않고 안을 지운다.

    모드 때문에 못 지우면 그 폴더에 소유자 권한을 켜고 다시 지운다. 멈춤을 보면 지우던 파일까지만
    하고 참을 돌려준다."""
    if stop():
        return True
    try:
        st = os.lstat(path)
    except FileNotFoundError:
        return False
    except OSError as e:
        _fail(path, e, failed, log)
        return False
    if winapi.IS_WINDOWS and winfiles.is_reparse(path):  # mutcheck: win-leave-reparse-followed
        _remove_link(path, failed, log)  # 정션 안으로 들어가지 않는다(WM28)
        return False
    if stat.S_ISDIR(st.st_mode):
        if (
            not winapi.IS_WINDOWS
            and (st.st_mode & 0o700) != 0o700
            and st.st_uid == os.getuid()
            and _in_piece(path)
        ):
            with contextlib.suppress(OSError):
                os.chmod(path, st.st_mode | 0o700)
        try:
            names = os.listdir(path)
        except FileNotFoundError:
            return False
        except OSError as e:
            _fail(path, e, failed, log)
            return False
        inner = len(failed)
        for name in names:
            if _remove(path / name, stop, log, failed):
                return True
        if len(failed) != inner:
            return False  # 안의 것이 남았다 — 폴더는 그대로 둔다
        try:
            os.rmdir(path)
        except FileNotFoundError:
            pass
        except OSError as e:
            if e.errno != errno.ENOTEMPTY:
                _fail(path, e, failed, log)
        return False
    try:
        HOOKS.unlink(path)
    except FileNotFoundError:
        pass
    except PermissionError as e:
        # 위 폴더가 쓸 수 없는 모드면 소유자 권한을 켜고 한 번 더 — 조각 폴더 안의 이 사용자 것만.
        # Windows 는 읽기 전용 속성을 풀고 한 번 더 한다
        try:
            if winapi.IS_WINDOWS:
                os.chmod(path, stat.S_IWRITE | stat.S_IREAD)
            else:
                if not _in_piece(path.parent) or os.lstat(path.parent).st_uid != os.getuid():
                    raise e
                os.chmod(path.parent, 0o700)
            HOOKS.unlink(path)
        except FileNotFoundError:
            pass
        except OSError:
            _fail(path, e, failed, log)
    except OSError as e:
        _fail(path, e, failed, log)
    return False


def _nap(seconds: float, stop: Callable[[], bool], sleep: Callable[[float], None]) -> bool:
    """`seconds` 를 0.2초마다 멈춤을 보며 기다린다. 멈춤이면 참."""
    waited = 0.0
    while waited < seconds:
        if stop():
            return True
        sleep(NAP_SECONDS)
        waited += NAP_SECONDS
    return False


def _pieces(
    data_path: Path,
    trusted: Collection[Path] = (),
    skipped: list[tuple[Path, str]] | None = None,
) -> list[Path]:
    """`data_path` 바로 아래에서 이름이 맞고 링크가 아닌 폴더이고 주인이 이 사용자인 것(8 행).
    Windows 에서 건너뛴 조각은 `(경로, 까닭)` 으로 `skipped` 에 담는다."""
    out: list[Path] = []
    try:
        names = sorted(os.listdir(data_path))
    except OSError:
        return out
    for name in names:
        # mutcheck: leave-sweep-removes-any-folder
        if not ASIDE_RE.match(name):
            continue
        path = data_path / name
        try:
            st = os.lstat(path)
        except OSError:
            continue
        if winapi.IS_WINDOWS and not stat.S_ISREG(st.st_mode):
            # 폴더는 `_foreign` 이 본다. 심링크나 그 밖의 것(R2-3)은 말없이 넘기지 않고 알린다 —
            # 일반 파일은 조각이 아니므로 POSIX 처럼 그냥 둔다
            if stat.S_ISLNK(st.st_mode):
                why = "a link or junction"
            elif stat.S_ISDIR(st.st_mode):
                why = _foreign(path, trusted)
            else:
                why = "not a folder"
            if why is not None:
                if skipped is not None:
                    skipped.append((path, why))
                continue
            out.append(path)
            continue
        if not stat.S_ISDIR(st.st_mode) or not _mine(path, st):
            continue
        out.append(path)
    return out


def sweep_leftovers(
    data_path: Path,
    *,
    stop: Callable[[], bool] = _never,
    log: Callable[[str], None] = _say,
    sleep: Callable[[float], None] = time.sleep,
    trusted: Collection[Path] = (),
    skipped_into: list[str] | None = None,
) -> tuple[bool, list[str]]:
    """남은 조각 폴더를 지운다(8 행 · 11 행). 한 바퀴를 끝까지 돌았으면 `(True, 못 지운 폴더들)`,
    멈춤 신호로 끊겼으면 `(False, …)`. 표식과 토큰은 보지 않는다 — 옮긴 것은 아무도 다시 쓰지
    않으므로 누가 언제 지워도 되고 중간에 끊어도 된다. Windows 에서 남의 계정 소유이거나 링크라서
    건너뛴 조각은 못 지운 폴더로 센다(그래서 결과가 `done` 이 되지 않는다). `trusted` 는 이번
    실행이 만든 조각이라 소유자를 보지 않는다. `skipped_into` 를 주면 건너뛴 경로를 거기 담는다."""
    skipped: list[tuple[Path, str]] = []
    pieces = _pieces(Path(data_path), trusted, skipped)
    for path, why in skipped:
        log(f"{path} is {why} — rcm left it alone; remove it yourself if it is not needed")
    kept = [str(p) for p, _why in skipped]
    if skipped_into is not None:
        skipped_into.extend(kept)
    if not pieces:
        return True, kept
    if SWEEP_DELAY > 0 and _nap(SWEEP_DELAY, stop, sleep):
        return False, [str(p) for p in pieces] + kept
    failed: list[str] = []
    for piece in pieces:
        if _remove(piece, stop, log, failed):
            return False, [str(p) for p in _pieces(Path(data_path), trusted)] + kept
    return True, [str(p) for p in _pieces(Path(data_path), trusted)] + kept


# ── 옮기기(7 행) ─────────────────────────────────────────────────────────────


def _fsync_dir(folder: Path) -> None:
    if winapi.IS_WINDOWS:  # Windows 는 폴더를 fsync 할 수 없다
        return
    with contextlib.suppress(OSError):
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def _new_aside(data: Path) -> Path | None:
    aside = data / f".rcm-left-{secrets.token_hex(16)}"
    try:
        HOOKS.mkdir(aside, 0o700)
        with contextlib.suppress(OSError):
            os.chmod(aside, 0o700)
    except OSError:
        return None
    return aside


def _note_admin_key(log: Callable[[str], None], note: list[str]) -> None:
    """관리자(일 수 있는) 계정이면 `ssh-admin-wanted` 표시를 남기고 `note` 에 `admin` 이나
    `unknown` 을 담는다(§4.4, 결정 784). 승격 없이는 관리자 키 파일의 rcm 줄을 뺄 수 없다 — 다음
    승격 실행이 뺀다. 표시를 쓰지 못하거나 설치기가 옮기는 중이어도 떠나기는 계속한다."""
    try:
        kind = leave_ssh_flag.write_flag()
    except OSError as e:
        log(f"cannot write the ssh-admin-wanted flag: {e.strerror or type(e).__name__}")
        return
    except paths.Moving as e:
        log(f"cannot write the ssh-admin-wanted flag: {e.line}")
        return
    if kind:
        note.append(kind)


def _take(
    data: Path,
    stop: Callable[[], bool],
    log: Callable[[str], None],
    made: list[Path] | None = None,
) -> list[tuple[Path, str]]:
    """이름들을 옆 폴더로 옮긴다(설정 잠금 안). 옮길 수 없는 이름은 POSIX 에서는 잠금을 쥔 채
    제자리에서 지운다. Windows 에서는 지우지 않고 `(이름, 까닭)` 으로 돌려준다(결정 754) — 옮기기가
    막혔다는 것은 누가 핸들을 쥐고 있다는 뜻이고, 그 상태의 제자리 삭제도 반쯤 실패한다. 이번에 만든
    조각 폴더는 `made` 에 담는다."""
    # M10 §4.4 의 2번 — `ssh/` 를 옮기기 전에 서브 `authorized_keys` 의 rcm 줄을 뺀다
    with contextlib.suppress(OSError):
        ssh_offer.remove_line(data)  # mutcheck: ssh-line-kept-after-leave
    stuck: list[tuple[Path, str]] = []
    aside: Path | None = None
    for name in TAKEN_NAMES:
        src = data / name
        if not os.path.lexists(src):
            continue
        moved = False
        reason = "no place to move it to"
        for _ in range(3):
            if aside is None:
                aside = _new_aside(data)
                if aside is not None and made is not None:
                    made.append(aside)
            if aside is None:
                break
            try:
                HOOKS.rename(src, aside / name)
                moved = True
                break
            except FileNotFoundError:
                if not os.path.lexists(src):
                    moved = True  # 다른 쪽이 가져갔다
                    break
                aside = None  # 조각 폴더가 없어졌다 — 새 이름으로 다시 만들고 이어 간다
            except OSError as e:
                reason = e.strerror or type(e).__name__
                break
        if not moved:
            if winapi.IS_WINDOWS:  # mutcheck: win-leave-deletes-in-place
                stuck.append((src, reason))
                log(
                    f"cannot move {src} aside: {reason} — rcm left it in place; the next start of "
                    "the worker or the next `rcm leave` removes it"
                )
                continue
            HOOKS.at("in-place-delete")
            failed: list[str] = []
            _remove(src, stop, log, failed)
    if aside is not None:
        _fsync_dir(aside)
    _fsync_dir(data)
    return stuck


# ── 표식(6 행 ①) ─────────────────────────────────────────────────────────────


def _mark_left(
    data: Path, token_sha256: str, *, server: str, name: str, proven: bool | None
) -> OSError | None:
    """표식 `left` 를 쓴다 — 이 토큰의 `left` 가 이미 있으면 그대로 둔다. 다른 토큰의 것이거나 읽을
    수 없는 것이면 이 토큰의 것으로 바꿔 쓰고, 이 토큰의 `leaving` 이면 `left` 로 바꿔 쓴다."""
    doc = leave_marker.read_marker(data)
    if doc is not None and doc["token_sha256"] == token_sha256:
        if doc["state"] == "left":
            return None
        server, name = doc["server"] or server, doc["name"] or name
        at = doc["at"]
        proven = doc["proven"] if doc["proven"] is not None else proven
    else:
        at = _now()
    with contextlib.suppress(OSError):
        data.mkdir(parents=True, exist_ok=True)
    return leave_marker.write_marker(
        data,
        server=server,
        name=name,
        token_sha256=token_sha256,
        at=at,
        state="left",
        proven=proven,
    )


def _set_blocked(data: Path, token_sha256: str, paths: list[str]) -> None:
    doc = leave_marker.read_marker(data)
    if doc is None or doc["token_sha256"] != token_sha256:
        return
    leave_marker.write_marker(
        data,
        server=doc["server"],
        name=doc["name"],
        token_sha256=token_sha256,
        at=doc["at"],
        state=doc["state"],
        proven=doc["proven"],
        blocked=paths,
    )


# ── 서비스(3번 · 9 행) ───────────────────────────────────────────────────────


@dataclass
class _Plan:
    mine: list[Any] = field(default_factory=list)  # 이 `worker.toml` 을 쓰는 사용자 자리 서비스
    retired: list[Any] = field(default_factory=list)  # 은퇴 모드 서버 서비스(사용자 자리)
    system: list[str] = field(default_factory=list)  # 시스템 자리 — 건드리지 않는다


def _service_plan(config: Path) -> _Plan:
    plan = _Plan()
    want = rcm_setup.real_path(config)
    for svc in install.SYSTEM.scan():
        if svc.problem is not None:
            continue
        reads_this = svc.config is not None and rcm_setup.real_path(svc.config) == want
        retired = svc.data_dir is not None and (svc.data_dir / "handed-over.json").is_file()
        if not (reads_this or retired):
            continue
        entry = svc.entry
        if entry is not None and install._in_system_place(entry) is not None:
            plan.system.append(str(entry))
        elif reads_this:
            plan.mine.append(svc)
        else:
            plan.retired.append(svc)
    return plan


def _remove_services(
    plan: _Plan, *, inside: bool, platform: str, log: Callable[[str], None]
) -> list[str]:
    """서비스를 해제한다. 못 지운 것(시스템 자리 · 해제 실패 · 관리자 없음)의 경로를 돌려준다."""
    stuck = list(plan.system)
    manager = core_setup.manager_of(platform)
    done: set[str] = set()
    for svc in (*plan.mine, *plan.retired):
        if svc.name in done:
            continue
        done.add(svc.name)
        if manager is None:
            stuck.append(str(svc.entry))
            continue
        try:
            install.remove_service(
                svc.name, manager=manager, from_inside=inside and svc in plan.mine
            )
        except install.ServiceError as e:
            log(f"cannot remove the service {svc.name}: {e}")
            stuck.append(str(svc.entry))
    return stuck


def _remove_staged(config: Path, log: Callable[[str], None]) -> None:
    """`rcm setup` 이 설정 폴더의 `service/` 에 써 둔 사본 가운데 이 설정을 읽는 것만 지운다."""
    folder = core_setup.staged_service_dir(config)
    want = rcm_setup.real_path(config)
    try:
        entries = sorted(folder.iterdir())
    except OSError:
        return
    for path in entries:
        if path.suffix not in (".plist", ".service") or path.is_symlink():
            continue
        try:
            svc = rcm_setup._rcm_service(path, home=install.SYSTEM.home(), root=False)
        except Exception:  # noqa: BLE001 — 읽지 못하는 파일은 둔다
            continue
        if svc is None or svc.config is None or rcm_setup.real_path(svc.config) != want:
            continue
        try:
            os.unlink(path)
        except FileNotFoundError:
            pass
        except OSError as e:
            log(f"cannot remove {path}: {e.strerror or type(e).__name__}")


# ── 살아 있는 워커 · 남은 잡(3b) ─────────────────────────────────────────────


def _check_workers(
    data: Path, own_session: str | None, log: Callable[[str], None]
) -> tuple[str | None, list[int]]:
    """다른 세션의 잠금을 모두 잡고 죽은 세션의 잡을 판정한다. 멈출 까닭이 있으면 그 state, 아니면
    None 이다. 잡은 잠금(fd)은 호출자가 ③ 이 끝날 때까지 쥔다."""
    from remote_ci_monitor import remote_worker as rw

    fds: list[int] = []
    folder = data / rw.SESSIONS_DIR
    try:
        sessions = sorted(e for e in os.listdir(folder) if SESSION_RE.match(e) and e != own_session)
    except OSError:
        return None, fds
    from remote_ci_monitor import worker_launch

    for session in sessions:
        path = folder / session
        if not path.is_dir():
            continue
        fd = rw.try_lock(path / "lock")
        busy = fd is None
        if fd is not None:
            # Windows rcmw 앞단이 따라가기 재시작에서 잠금을 놓은 틈 — 앞단은 표식을 쓴 뒤에
            # 잠금을 놓는다. 잠금을 잡은 다음에 표식을 보면 그 사이에 넘어간 앞단도 놓치지
            # 않는다. 새 앞단이 쥘 때까지 60초 안이면 살아 있는 워커다
            gap = worker_launch.restart_in_progress(path, time.time())
            if gap:  # mutcheck: rcmw-win-restart-gap-ignored
                os.close(fd)
                busy = True
        if busy:
            for held in fds:
                os.close(held)
            log(
                "a worker is still running on this computer; it removes its settings when "
                "its jobs end"
            )
            return "live_worker", []
        fds.append(fd)
    for session in sessions:
        jobs = folder / session / "jobs"
        try:
            names = sorted(os.listdir(jobs))
        except OSError:
            continue
        for job in names:
            if not job.isdigit():
                continue
            verdict = rw.judge_orphan(jobs / job, DEFAULT_GRACE_SECONDS, log)
            if verdict != rw.CONFIRMED:
                for held in fds:
                    os.close(held)
                log(
                    f"job #{job}'s process could not be confirmed gone — rcm left this "
                    "computer's worker data in place; run `rcm leave` again after it ends"
                )
                return "unknown_job", []
    return None, fds


# ── 마무리(9 행) ─────────────────────────────────────────────────────────────


def _put_config_aside_and_remove(
    config: Path, token_sha256: str, log: Callable[[str], None], kept: list[str]
) -> bool:
    """`worker.toml` 을 같은 폴더의 `.worker.toml.rcm-left-<hex>` 로 옮긴 뒤 옮긴 것의 토큰을 보고
    지운다. 다르면 하드 링크로 제자리에 되돌린다(그 자리에 이미 다른 파일이 있으면 그것을 두고 옮긴
    것만 지운다). Windows 에서 옮기지 못하면(누가 쥐었다) 거짓이다 — 설정과 표식을 그대로 둔다.
    Windows 에서 옮겨 둔 사본을 지우지 못하면 `kept` 에 담는다."""
    aside = config.parent / f".{config.name}.rcm-left-{secrets.token_hex(16)}"
    HOOKS.at("before-config-aside")
    try:
        if winapi.IS_WINDOWS:
            winfiles.rename(config, aside)
        else:
            os.rename(config, aside)
    except FileNotFoundError:
        return True
    except OSError:
        if not winapi.IS_WINDOWS:
            raise
        return False
    got = leave_marker.worker_file(aside)
    token = None if got is None else (got[0] or os.environ.get("RCM_WORKER_TOKEN") or None)
    if token is not None and leave_marker.token_sha256(token) == token_sha256:
        _unlink_aside(aside, log, kept)
        return True
    with contextlib.suppress(FileExistsError):
        os.link(aside, config, follow_symlinks=False)
    _unlink_aside(aside, log, kept)
    return True


def _unlink_aside(aside: Path, log: Callable[[str], None], kept: list[str]) -> None:
    """옮겨 둔 설정을 지운다. Windows 에서 지우지 못해도(백신이 읽는 중) 이어 간다. 옮겨 둔 사본은
    이전 토큰이 든 파일이라 남았으면 알리고 `kept` 에 담는다(아무도 읽지 않는 이름이지만 지워야
    한다)."""
    try:
        os.unlink(aside)
    except FileNotFoundError:
        pass
    except OSError as e:
        if not winapi.IS_WINDOWS:
            raise
        log(
            f"cannot remove {aside}: {e.strerror or type(e).__name__} — it holds the old token; "
            "remove it yourself"
        )
        kept.append(str(aside))


def _default_data_dir() -> Path | None:
    home = rcm_setup.account_home()
    return None if home is None else paths.worker_data_dir(home=home)


def _finish(
    config: Path,
    data: Path,
    token_sha256: str,
    *,
    inside: bool,
    platform: str,
    stop: Callable[[], bool],
    log: Callable[[str], None],
) -> CleanResult | None:
    """마무리를 한다(설정 잠금 안). 끝났으면 None, 멈췄으면 그 결과."""
    if _still_ours(config, token_sha256) is None:
        return CleanResult("other_token")
    plan = _service_plan(config)
    if inside:
        stuck = _remove_services(plan, inside=True, platform=platform, log=log)
    else:  # 밖은 앞에서 이미 내렸다 — 시스템 자리에 남은 것만 막는다
        stuck = list(plan.system)
    if stuck:
        _set_blocked(data, token_sha256, stuck)
        return CleanResult("blocked", blocked=stuck)
    _remove_staged(config, log)
    leftovers: list[str] = []
    if not _put_config_aside_and_remove(config, token_sha256, log, leftovers):
        log(f"cannot move {config} aside — rcm left it in place; run `rcm leave` again")
        return CleanResult("in_use", kept=[str(config), str(data)])
    leave_marker.remove_marker(data)
    default = _default_data_dir()
    if (
        default is not None
        and not data.is_symlink()
        and rcm_setup.real_path(data) == rcm_setup.real_path(default)
    ):
        with contextlib.suppress(OSError):
            os.rmdir(data)
    return CleanResult("done", kept=leftovers) if leftovers else None


# ── 진입 ─────────────────────────────────────────────────────────────────────


def coordinator_data_dirs(log: Callable[[str], None] = _say) -> list[Path]:
    """이 컴퓨터의 서버(coordinator)가 쓸 수 있는 `data_dir` 들: 기본 자리, `RCM_SERVER_DATA_DIR`,
    이 컴퓨터에 `server.toml` 이 있으면 그 `[server].data_dir`. 읽지 못하는 설정은 건너뛴다(그
    줄이 없으면 기본 자리다). 있는 파일을 읽거나 해석하지 못하면 `log` 로 알리고 이어 간다.
    설치기가 옮기는 중이면 `paths.Moving`."""
    out = [paths.server_data_dir()]
    given = os.environ.get("RCM_SERVER_DATA_DIR")
    if given:
        out.append(Path(given).expanduser())
    path = paths.config_dir(name="server.toml") / "server.toml"
    try:
        with open(path, "rb") as fh:
            doc = tomllib.load(fh)
    except FileNotFoundError:
        return out
    except (OSError, ValueError) as e:
        log(
            f"the server config {path} could not be read ({getattr(e, 'strerror', None) or e}), "
            "so its data_dir was not compared with this worker data folder"
        )
        return out
    table = doc.get("server")
    raw = table.get("data_dir") if isinstance(table, dict) else None
    if isinstance(raw, str) and raw:
        out.append(Path(raw).expanduser())
    return out


def data_problem(data: Path, log: Callable[[str], None] = _say) -> str | None:
    """Windows 에서 이 폴더를 워커 데이터로 치우거나 떠나기로 쓰면 안 되는 까닭, 아니면 None.
    워커 데이터 폴더 안만 다룬다 — 서버 `data\\` 는 절대 건드리지 않고(coordinator-worker 역할이
    같은 부모를 나눠 쓴다), 링크로 바뀐 폴더 안으로도 들어가지 않는다(§4.3). 서버 자리는 기본
    자리 · `RCM_SERVER_DATA_DIR` · 이 컴퓨터 `server.toml` 의 `data_dir` 모두와 견준다(같거나 그
    안이면 거절). 떠나기(`Leaver`)가 표식을 쓰기 전에 먼저 부른다(R2-1)."""
    try:
        servers = coordinator_data_dirs(log)
    except paths.Moving:
        return "rcm is moving its files"
    here = rcm_setup.real_path(data)
    for server in servers:
        there = rcm_setup.real_path(server)
        if here == there or there in here.parents:
            return "it is the coordinator's data folder"
    if os.path.lexists(data) and winfiles.is_reparse(data):
        return "it is a link or a junction"
    return None


def clean(
    args: Any,
    *,
    token_sha256: str,
    inside: bool,
    own_session: str | None = None,
    stop: Callable[[], bool] = _never,
    log: Callable[[str], None] = _say,
    platform: str | None = None,
    server: str = "",
    name: str = "",
    proven: bool | None = None,
    marker_optional: bool = False,
) -> CleanResult:
    """이 컴퓨터의 워커 설정 · 서비스 · 데이터를 치운다.

    `inside` 는 지울 서비스 자신이 부르는 경우다. `own_session` 은 3b 에서 뺄 세션 id 다.
    `marker_optional` 은 검증된 401(J6)로 부른 치우기가 표식을 쓰지 못해도 계속하게 한다(13 행).
    관리자 표시(`ssh-admin-wanted`)를 남겼으면 어떤 결과에든 `admin_key` 가 실린다."""
    note: list[str] = []
    result = _clean(
        args,
        token_sha256=token_sha256,
        inside=inside,
        own_session=own_session,
        stop=stop,
        log=log,
        platform=platform,
        server=server,
        name=name,
        proven=proven,
        marker_optional=marker_optional,
        note=note,
    )
    if note:
        result.admin_key = note[0]
    return result


def _clean(
    args: Any,
    *,
    token_sha256: str,
    inside: bool,
    own_session: str | None,
    stop: Callable[[], bool],
    log: Callable[[str], None],
    platform: str | None,
    server: str,
    name: str,
    proven: bool | None,
    marker_optional: bool,
    note: list[str],
) -> CleanResult:
    platform = platform or sys.platform
    config = Path(args.config).expanduser()
    data = _still_ours(config, token_sha256)
    if data is None:
        return CleanResult("other_token")
    override = getattr(args, "data", None)
    if override:
        data = Path(override).expanduser()
    if winapi.IS_WINDOWS:
        problem = data_problem(data, log)
        if problem is not None:
            log(f"rcm will not clean {data}: {problem}")
            return CleanResult("blocked", kept=[str(config), str(data)])
    err = _mark_left(data, token_sha256, server=server, name=name, proven=proven)
    HOOKS.at("marker")
    if err is not None and not marker_optional:
        log(f"cannot write {data / leave_marker.MARKER_NAME}: {err.strerror or err}")
        return CleanResult("blocked", kept=[str(config), str(data)])
    unmoved: list[tuple[Path, str]] = []
    made: list[Path] = []
    try:
        if not inside:
            with config_lock.hold(config, say=log, stop=stop):
                if _still_ours(config, token_sha256) is None:
                    return CleanResult("other_token")
                plan = _service_plan(config)
                stuck = _remove_services(plan, inside=False, platform=platform, log=log)
                if stuck:
                    _set_blocked(data, token_sha256, stuck)
                    return CleanResult("blocked", blocked=stuck)
        state, fds = _check_workers(data, own_session, log)
        if state is not None:
            return CleanResult(state, kept=[str(config), str(data)])
        if winapi.IS_WINDOWS:  # mutcheck: win-leave-keeps-session-locks-while-moving
            # 폴더 안에 열린 핸들이 있으면 Windows 는 그 폴더를 옮기지 못한다(액세스 거부).
            # 죽은 세션의 잠금을 쥔 채로는 `worker-sessions` 를 못 옮기므로 놓고 옮긴다.
            # 그 틈에 누가 열면 옮기기가 막혀 `in_use` 로 남는다(결정 754 — 제자리 삭제는 없다)
            for fd in fds:
                os.close(fd)
            fds.clear()
        try:
            with config_lock.hold(config, say=log, stop=stop):
                if _still_ours(config, token_sha256) is None:
                    return CleanResult("other_token")
                unmoved = _take(data, stop, log, made)
                _note_admin_key(log, note)
        finally:
            for fd in fds:
                os.close(fd)
    except config_lock.CannotLock as e:
        log(f"cannot lock {e.path} ({e.errname}) — rcm left this computer's worker data in place")
        return CleanResult("cannot_lock", kept=[str(config), str(data)])
    except config_lock.Interrupted:
        return CleanResult("stopped", kept=[str(config), str(data)])
    HOOKS.at("taken")
    skipped: list[str] = []
    done, left = sweep_leftovers(data, stop=stop, log=log, trusted=made, skipped_into=skipped)
    if not done:
        return CleanResult("stopped", left=left, kept=[str(config), str(data)])
    if winapi.IS_WINDOWS and (unmoved or left):
        # 옮기지 못한 이름이나 지우지 못한 조각이 있으면 설정과 표식 `left` 를 남긴다 — 핸들을 놓은
        # 뒤 다음 기동이나 다음 `rcm leave` 가 이어서 치운다(결정 754, WM27)
        held = [*(str(p) for p, _why in unmoved), *left]
        return CleanResult("in_use", left=held, kept=[str(config), str(data)], skipped=skipped)
    try:
        with config_lock.hold(config, say=log, stop=stop):
            stopped = _finish(
                config, data, token_sha256, inside=inside, platform=platform, stop=stop, log=log
            )
    except config_lock.CannotLock as e:
        log(f"cannot lock {e.path} ({e.errname}) — rcm left this computer's worker data in place")
        return CleanResult("cannot_lock", left=left, kept=[str(config), str(data)])
    except config_lock.Interrupted:
        return CleanResult("stopped", left=left, kept=[str(config), str(data)])
    if stopped is not None:
        if stopped.state != "in_use":
            stopped.left = left
        return stopped
    return CleanResult("done", left=left)
