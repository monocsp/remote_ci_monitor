"""메인 교체 — 옛 메인 A 와 대기 B 의 서버 쪽 (M9 PR3, `docs/m9-workplan.md` §4.3 · §4.4 · §4.6).

순수한 규칙(상태 · 관문 표 · 상자 · 키 교환)은 `core/handover.py` 에 있고, 여기에는 DB · 파일 ·
서비스 관리자 · HTTP 가 닿는 일이 있다. `HandoverMixin` 은 `App` 에 섞이고 `HandoverHandlerMixin` 은
`Handler` 에 섞인다. 서비스는 M8 PR3 의 `install.register_service` · `install.remove_service` 로만
올리고 내린다 — 서버 서비스는 끄지도 멈추지도 않는다(약속 O).
"""

from __future__ import annotations

import contextlib
import hashlib
import json
import os
import re
import secrets
import socket
import sys
import tempfile
import threading
import time
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from pathlib import Path
from types import SimpleNamespace
from typing import TYPE_CHECKING, Any

from remote_ci_monitor import fsops, winapi, winfiles
from remote_ci_monitor.core import handover as ch
from remote_ci_monitor.core.model import DEFAULT_POOL, TOKEN_WORKER, UPLOADING
from remote_ci_monitor.core.pairing import derive_pair_secret
from remote_ci_monitor.core.status import iso
from remote_ci_monitor.store import StoreError

if TYPE_CHECKING:
    from remote_ci_monitor.config import ServerConfig
    from remote_ci_monitor.store import Store, TokenInfo

# ── 파일 이름 ────────────────────────────────────────────────────────────────

HANDOVER_DIR = "handover"
MARKER_FILE = "handed-over.json"
IN_FILE = "handover-in.json"
SELF_WORKER_FILE = "self-worker.json"
RETIRE_SECRET_FILE = "retire.secret"
DH_SECRET_FILE = "dh.secret"
DB_COPY_FILE = "rcm.sqlite3"
RETIRED_SERVER_FILE = "retired-server.json"
STALE_SUFFIX = ".stale-"
BEFORE_SUFFIX = ".before-"

#: 옛 메인이 새 메인의 서브로 도는 동안 대기 B 가 A 를 「닿는다」고 보는 시간(§4.6)
OLD_MAIN_SEEN_SECONDS = 60.0
CHUNK = 1 << 20


class Crash(BaseException):
    """시험이 단계 사이에서 프로세스가 죽은 것을 흉내 낸다(`handover_stage_hook` 이 던진다).
    `Exception` 이 아니라서 어떤 되돌림도 지나가며 잡지 못한다."""


class HandoverStartupError(StoreError):
    """`handover-in.json` 이 이 DB 와 맞지 않는다 — `StoreError` 라 `rcm serve` 가
    `cannot start server: …` 종료 2 로 끝난다(§4.6 S-5)."""


def _api_error(status: int, message: str, **extra: Any) -> Exception:
    from remote_ci_monitor.server import ApiError  # 순환 import 를 피한다

    return ApiError(status, message, **extra)


# ── 파일 도우미 ───────────────────────────────────────────────────────────────


def handover_dir(data_dir: Path, handover_id: str) -> Path:
    return Path(data_dir) / HANDOVER_DIR / handover_id


def _fsync_dir(folder: Path) -> None:
    with contextlib.suppress(OSError):
        fd = os.open(folder, os.O_RDONLY)
        try:
            os.fsync(fd)
        finally:
            os.close(fd)


def private_folder(folder: Path) -> None:
    """비공개 폴더 — POSIX 는 0700, Windows 는 이 계정 · SYSTEM · Administrators 만 여는 접근 목록
    (`chmod` 는 Windows 에서 아무것도 지키지 않는다, F22). 새로 만든 폴더는 첫 바이트부터 비공개고
    안에 만드는 파일이 그 목록을 물려받는다. Windows 에서 이미 있는 폴더는 비공개인지 읽어 보고
    아니면 `OSError` 다(B3)."""
    folder.parent.mkdir(parents=True, exist_ok=True)
    if winapi.IS_WINDOWS:
        try:
            winfiles.make_private_folder(folder)
        except FileExistsError:  # 이미 있는 폴더를 믿지 않는다 — 남이 열 수 있으면 거절한다(B3)
            problem = winfiles.private_problem(folder)
            if problem is not None:
                raise OSError(f"{folder.name} exists and is not private ({problem})") from None
        return
    folder.mkdir(parents=True, exist_ok=True)
    os.chmod(folder, 0o700)


def write_private(path: Path, data: bytes, mode: int = 0o600) -> None:
    """임시 파일 → `fsync` → `os.replace` → 폴더 `fsync`. 0600 으로 만든다. Windows 는 `winfiles` 가
    비공개 접근 목록으로 쓴다."""
    path.parent.mkdir(parents=True, exist_ok=True)
    if winapi.IS_WINDOWS:
        winfiles.write_private(path, data)
        return
    fd, tmp_name = tempfile.mkstemp(prefix=path.name + ".", suffix=".tmp", dir=path.parent)
    tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(data)
            fh.flush()
            os.fsync(fh.fileno())
        os.chmod(tmp, mode)
        fsops.replace(tmp, path)
    except BaseException:
        fsops.unlink(tmp, missing_ok=True)
        raise
    _fsync_dir(path.parent)


def write_json_private(path: Path, doc: dict[str, Any]) -> None:
    write_private(path, json.dumps(doc, sort_keys=True).encode("utf-8"))


def read_json_file(path: Path) -> dict[str, Any] | None:
    try:
        doc = json.loads(Path(path).read_text(encoding="utf-8"))
    except (OSError, ValueError):
        return None
    return doc if isinstance(doc, dict) else None


def marker_path(data_dir: Path) -> Path:
    return Path(data_dir) / MARKER_FILE


def read_marker(data_dir: Path) -> dict[str, Any] | None:
    doc = read_json_file(marker_path(data_dir))
    if doc is None or not isinstance(doc.get("id"), str):
        return None
    return doc


def write_marker_new(data_dir: Path, doc: dict[str, Any]) -> bool:
    """`handed-over.json` 을 **처음** 쓴다 — 임시 파일 → `fsync` → `os.link` → 폴더 `fsync`.
    이 파일이 커밋 지점이다(§4.6 ①). 이미 있으면 쓰지 않고 False."""
    final = marker_path(data_dir)
    final.parent.mkdir(parents=True, exist_ok=True)
    if (
        winapi.IS_WINDOWS
    ):  # 처음부터 비공개인 임시 파일(F22) — 링크는 같은 파일이라 접근 목록도 같다
        tmp = final.with_name(f"{MARKER_FILE}.{secrets.token_hex(4)}.tmp")
        fd = winfiles.create_private(tmp)
    else:
        fd, tmp_name = tempfile.mkstemp(prefix=MARKER_FILE + ".", suffix=".tmp", dir=final.parent)
        tmp = Path(tmp_name)
    try:
        with os.fdopen(fd, "wb") as fh:
            fh.write(json.dumps(doc, sort_keys=True).encode("utf-8"))
            fh.flush()
            os.fsync(fh.fileno())
        if not winapi.IS_WINDOWS:
            os.chmod(tmp, 0o600)
        try:
            os.link(tmp, final)
        except FileExistsError:
            return False
    finally:
        fsops.unlink(tmp, missing_ok=True)
    _fsync_dir(final.parent)
    return True


def update_marker(data_dir: Path, **changes: Any) -> dict[str, Any] | None:
    """표식에 키를 더한다(`became_sub_at`) — 같은 폴더의 임시 파일에 쓰고 `os.replace` 한다."""
    doc = read_marker(data_dir)
    if doc is None:
        return None
    doc.update(changes)
    write_json_private(marker_path(data_dir), doc)
    return doc


def move_marker_stale(data_dir: Path, marker: dict[str, Any], log: Callable[[str], None]) -> None:
    """낡은 표식을 `handed-over.json.stale-<id>` 로 옮기고 로그 한 줄을 남긴다(§4.6)."""
    hid = str(marker["id"])
    target = Path(str(marker_path(data_dir)) + STALE_SUFFIX + hid)
    with contextlib.suppress(OSError):
        fsops.replace(marker_path(data_dir), target)
    log(
        f"handover {hid}: handed-over.json has no handover row and no sealed worker token — "
        f"moved it to handed-over.json.stale-{hid}; this server is the coordinator"
    )


# ── 옮길 파일 목록 — 디스크를 읽으므로 순수 계층 밖이다(검토 1라운드 MED 1) ──


def _inside(path: Path, root: Path) -> bool:
    try:
        path.resolve().relative_to(root.resolve())
    except (OSError, ValueError):
        return False
    return True


def _walk(root: Path) -> Iterable[tuple[str, Path]]:
    """`root` 아래의 보통 파일 `(상대 경로, 절대 경로)` — 심링크는 따르지 않는다."""
    if not root.is_dir():
        return
    for base, dirs, files in os.walk(root, followlinks=False):
        dirs.sort()
        for name in sorted(files):
            full = Path(base) / name
            if full.is_symlink() or not full.is_file():
                continue
            yield full.relative_to(root).as_posix(), full


def box_names(cfg: ServerConfig) -> dict[str, list[str]]:
    """상자(`handover_boxes`)에 들어갈 이름 — 내용은 읽지 않는다. 새 메인이 Windows 면 이 이름들이
    모두 같은 대상 폴더에 놓이므로 받기 전에 겹치거나 못 놓는 이름을 알아야 한다(G1).
    `ssh` 는 `ssh/` 아래 상대 경로, `secrets` 는 `<저장소>/<상대 경로>`, `creds` 는 저장소 이름,
    `includes` 는 `<번호>/<이름>` 이다."""
    from remote_ci_monitor.release_secrets import secrets_dir

    out: dict[str, list[str]] = {"ssh": [], "secrets": [], "creds": [], "includes": []}
    out["ssh"] = [rel for rel, _ in _walk(cfg.data_dir / "ssh")]
    for repo in cfg.repos:
        folder = secrets_dir(cfg.path, repo.name)
        if folder is not None:
            out["secrets"] += [f"{repo.name}/{rel}" for rel, _ in _walk(folder)]
        tf = repo.credential
        if tf is not None and Path(tf).is_file():
            out["creds"].append(repo.name)
    for i, inc in enumerate(cfg.includes):
        if Path(inc).is_file():
            out["includes"].append(f"{i}/{inc.name}")
    return out


def plain_file_index(
    data_dir: Path,
    *,
    shelf_dir: Path | None = None,
    worker_binaries_dir: Path | None = None,
) -> dict[str, Path]:
    """B 로 평문으로 옮길 파일 전부 — `상대 경로 → A 의 절대 경로`(§4.4 2 · 3 · 4).

    `data_dir` 의 모든 파일에서 `HANDOVER_SKIP` 과 `SEALED_DATA_PATHS` 를 뺀 것이다. 보관함과 워커
    바이너리 폴더가 `data_dir` 밖이면 그 폴더 전체를 `shelf/…` · `worker-binaries/…` 로 싣는다.
    받기 라우트는 이 함수의 결과만 쓴다 — 목록에 없는 경로는 어떤 이름으로도 나가지 않는다."""
    out: dict[str, Path] = {}
    outside: dict[str, Path] = {}
    if shelf_dir is not None and not _inside(shelf_dir, data_dir):
        outside[ch.SHELF_TOP] = shelf_dir
    if worker_binaries_dir is not None and not _inside(worker_binaries_dir, data_dir):
        outside[ch.BINARIES_TOP] = worker_binaries_dir
    for rel, full in _walk(data_dir):
        # mutcheck: m9-secrets-in-plain
        if ch.is_sealed_path(rel) or ch.is_skipped(rel) or rel.split("/")[0] in outside:
            continue
        out[rel] = full
    for top, folder in outside.items():
        for rel, full in _walk(folder):
            if ch.is_skipped(rel) or ch.is_sealed_path(rel):
                continue
            out[f"{top}/{rel}"] = full
    return dict(sorted(out.items()))


def plain_file_list(
    data_dir: Path,
    *,
    shelf_dir: Path | None = None,
    worker_binaries_dir: Path | None = None,
) -> list[dict[str, Any]]:
    """`plain_file_index` 의 `[{path, size, mtime_ns}]` — `files?phase=` 가 주는 모양이다."""
    out: list[dict[str, Any]] = []
    for rel, full in plain_file_index(
        data_dir, shelf_dir=shelf_dir, worker_binaries_dir=worker_binaries_dir
    ).items():
        try:
            st = full.stat()
        except OSError:  # 목록을 만드는 사이에 사라졌다 — 없는 파일이다
            continue
        out.append({"path": rel, "size": st.st_size, "mtime_ns": st.st_mtime_ns})
    return out


def _fresh_dh_secret() -> int:
    """키 교환의 비밀 지수 — 난수는 여기서 뽑아 순수 계층에 넘긴다(결정 311)."""
    while True:
        try:
            return ch.new_dh_secret(secrets.randbits(256))
        except ValueError:  # 0 이나 1 — 다시 뽑는다
            continue


#: 교체 행을 못 읽었다는 표 — `null`(교체 없음)과 다르다(PLAN 「fail-open 금지」)
UNREADABLE: dict[str, Any] = {"state": None, "error": "unreadable"}


def in_file_path(data_dir: Path) -> Path:
    return Path(data_dir) / IN_FILE


def read_in_file(data_dir: Path) -> dict[str, Any] | None:
    return read_json_file(in_file_path(data_dir))


def update_in_file(data_dir: Path, **changes: Any) -> dict[str, Any] | None:
    doc = read_in_file(data_dir)
    if doc is None:
        return None
    doc.update(changes)
    write_json_private(in_file_path(data_dir), doc)
    return doc


def config_folder(config: ServerConfig) -> Path:
    """서버 설정 파일이 든 폴더 — 설정 파일이 없는(메모리) 설정은 `data_dir` 옆의 형제 폴더다.
    사용자 홈의 설정 폴더로 떨어지지 않는다."""
    if config.path is not None:
        return Path(config.path).parent
    data = config.data_dir
    return data.with_name(data.name + "-config")


def worker_config_path(config: ServerConfig) -> Path:
    return config_folder(config) / "worker.toml"


def ensure_revert_mark(data_dir: Path, log: Callable[[str], None]) -> bool:
    """Windows 의 옛 메인이 은퇴를 확정했으면 「되돌릴 것이 있다」 표시(`revert-wanted`)를 둔다 —
    은퇴가 확정되는 모든 길(확인 · 시작할 때 이어 하기 · 은퇴 모드로 다시 뜸 · 정리)이 부른다.

    `handed-over.json` 의 `revert_noted` 가 이미 있으면 다시 쓰지 않는다 — 사용자가
    `rcm setup --revert-network` 으로 되돌려 표시를 지운 뒤에 되살리지 않는다(C1). 표시를 못 쓰면
    `revert_noted` 를 적지 않고 거짓을 돌려준다 — 다음 길이 다시 해 본다. Windows 가 아니면 할 일이
    없다."""
    if not winapi.IS_WINDOWS:
        return True
    marker = read_marker(data_dir)
    if marker is None or marker.get("revert_noted") is True:
        return marker is not None
    from remote_ci_monitor import paths
    from remote_ci_monitor import setup as rcm_setup

    # 은퇴한 뒤 `rcm setup --revert-network` 가 끝났다면 되돌린 일을 다시 표시하지 않는다 — 마커에
    # `revert_noted` 를 못 적었어도 되돌린 기록이 따로 남는다(R14)
    if rcm_setup.reverted_since(marker.get("at")):  # mutcheck: win-reverted-network-marked-again
        with contextlib.suppress(OSError):
            update_marker(data_dir, revert_noted=True)
        return True

    try:  # mutcheck: win-retirement-skips-revert-mark
        rcm_setup.mark_revert()
    except (OSError, paths.Moving) as e:
        log(f"retirement: could not write the revert-wanted mark ({e})")
        return False
    try:
        update_marker(data_dir, revert_noted=True)
    except OSError as e:
        log(f"retirement: the mark is written, but handed-over.json does not say so ({e})")
    return True


def drop_stale_revert(log: Callable[[str], None]) -> None:
    """Windows: 이 컴퓨터가 다시 메인이다 — 옛 은퇴가 남긴 「규칙을 걷어라」 표시를 거둔다. 지금
    쓰는 규칙을 걷으라고 하면 안 된다. 되돌린 것이 아니므로 되돌린 기록은 쓰지 않는다. 표시가 없으면
    조용하고 못 지우면 로그만 남긴다(D3r)."""
    if not winapi.IS_WINDOWS:
        return
    from remote_ci_monitor import paths
    from remote_ci_monitor import setup as rcm_setup

    try:  # mutcheck: win-remain-main-keeps-revert-reminder
        rcm_setup.clear_revert()
    except (OSError, paths.Moving) as e:
        log(f"could not remove the old revert reminder — {e}")


def note_network_unchanged(log: Callable[[str], None], data_dir: Path) -> None:
    """Windows 의 옛 메인이 은퇴를 마쳤을 때(WM99): 방화벽 규칙과 망 범주는 그대로다 — 승격 없이는
    못 바꾼다. 표시를 두고, 은퇴 결과에 「바뀌지 않았다」와 되돌리는 명령을 **늘** 싣는다 — 표시를
    못 썼어도 명령은 말한다(C3). 「되돌렸다」고는 말하지 않는다. Windows 가 아니면 아무것도 하지
    않는다."""
    if not winapi.IS_WINDOWS:
        return
    from remote_ci_monitor.core import setup as core_setup

    marked = ensure_revert_mark(data_dir, log)
    for line in core_setup.network_unchanged_lines(marked=marked):
        log(f"retirement: {line}")


def retirement_unprepared(config: ServerConfig) -> str | None:
    """Windows 의 메인이 승인 없이 은퇴할 수 없는 까닭 — 서브가 될 때 띄울 워커 작업이 미리 등록돼
    있지 않다. 준비됐으면(또는 Windows 가 아니면) None. 읽지 못하면 준비됐다고 하지 않는다."""
    if not winapi.IS_WINDOWS:
        return None
    from remote_ci_monitor import install

    return install.prepared_task_problem(
        worker_service_label(), role="worker", config=worker_config_path(config)
    )


def worker_prepare_command(worker_config: Path | str) -> str:
    """`rcm setup --prepare worker` — 이 워커 설정 자리를 준비하는 명령(D2r). 기본 자리가 아니면
    `--config` 를 싣는다."""
    from remote_ci_monitor import paths
    from remote_ci_monitor.core import setup as core_setup

    try:
        default: Path | None = paths.config_dir(name="worker.toml") / "worker.toml"
    except (OSError, paths.Moving):
        default = None
    return core_setup.prepare_command("worker", config=worker_config, default_config=default)


def _not_prepared(why: str, config: ServerConfig) -> Exception:
    command = worker_prepare_command(worker_config_path(config))
    return _api_error(
        409,
        f"this computer cannot retire as the coordinator without administrator rights: {why}; "
        f"run `{command}` once (it asks for administrator permission), "
        "then offer the handover again",
        code="handover_not_prepared",
        reason=why,
    )


def _manager() -> str | None:
    from remote_ci_monitor.core import setup as core_setup

    return core_setup.manager_of(sys.platform)


def worker_service_label() -> str:
    from remote_ci_monitor.core import setup as core_setup

    return core_setup.default_label("worker") or "com.remote-ci-monitor.worker"


# ── ⑥ 서브가 된다 ─────────────────────────────────────────────────────────────


def _toml(value: str) -> str:
    return json.dumps(value, ensure_ascii=False)


def worker_toml_text(
    *, to_url: str, token: str, pair_secret: str, lanes: int, name: str, data_dir: str
) -> str:
    return (
        "# rcm worker — written when this computer handed the coordinator over (M9)\n"
        f"server = {_toml(to_url)}\n"
        f"token = {_toml(token)}\n"
        f"pair_secret = {_toml(pair_secret)}\n"
        f"pool = {_toml(DEFAULT_POOL)}\n"
        f"lanes = {int(lanes)}\n"
        f"name = {_toml(name)}\n"
        f"data_dir = {_toml(data_dir)}\n"
    )


def _config_guard(target: Path, log: Callable[[str], None]):
    """`worker.toml` 을 쓰는 동안 쥐는 설정 잠금. 잠금을 못 쥐는 폴더면 잠금 없이 한 줄을 쓴다."""
    from remote_ci_monitor import config_lock

    # mutcheck: m9-old-main-writes-without-the-lock
    return config_lock.hold(target, say=log, required=False)


def become_sub(
    config: ServerConfig,
    marker: dict[str, Any],
    pair_key: bytes,
    log: Callable[[str], None],
) -> bool:
    """은퇴 ⑥ — `self-worker.json` 으로 `worker.toml` 을 쓰고 워커 서비스를 올린다(결정 592).

    여러 번 해도 결과가 같다: 이미 같은 `worker.toml` 이 있으면 다시 쓰지 않고, 다른 것이면
    `worker.toml.before-<id>` 로 옮겨 둔다. 서비스는 M8 PR3 의 `register_service` 다 — 이미 있으면
    시작만 한다. 하나라도 실패하면 예외 — `rcm serve` 가 1 로 끝나 서비스 관리자가 다시 띄운다."""
    from remote_ci_monitor import install
    from remote_ci_monitor import setup as rcm_setup
    from remote_ci_monitor.core import setup as core_setup

    hid = str(marker["id"])
    data_dir = config.data_dir
    sealed = read_json_file(handover_dir(data_dir, hid) / SELF_WORKER_FILE)
    if sealed is None or not all(
        isinstance(sealed.get(k), str) for k in ("name", "token", "pair_id")
    ):
        raise OSError(
            f"handover {hid}: self-worker.json is missing — nothing to become a worker with"
        )
    to_url = str(marker["to_url"]).rstrip("/")
    secret = f"{sealed['pair_id']}:{derive_pair_secret(pair_key, sealed['pair_id']).hex()}"
    worker_data = data_dir.with_name(data_dir.name + "-worker")
    text = worker_toml_text(
        to_url=to_url,
        token=sealed["token"],
        pair_secret=secret,
        lanes=max(1, int(config.server.lanes)),  # 서버만 돌던 컴퓨터는 0 이다 — 워커는 1 이상(B4)
        name=sealed["name"],
        data_dir=str(worker_data),
    )
    target = worker_config_path(config)
    target.parent.mkdir(parents=True, exist_ok=True)
    # 주인이 바뀌는 순간(`worker.toml` 을 쓰는 순간)은 설정 잠금 안에서 하나다(M10 §13, HO189)
    with _config_guard(target, log):
        existing = None
        with contextlib.suppress(OSError):
            existing = target.read_text(encoding="utf-8")
        if existing != text:
            if existing is not None:
                aside = Path(str(target) + BEFORE_SUFFIX + hid)
                n = 2
                while aside.exists():
                    aside = Path(f"{target}{BEFORE_SUFFIX}{hid}-{n}")
                    n += 1
                fsops.replace(target, aside)
            # mutcheck: m9-old-main-no-worker
            write_private(target, text.encode("utf-8"))
    secrets_dir = config_folder(config) / "secrets"
    write_json_private(
        worker_data / RETIRED_SERVER_FILE,
        {
            "v": 1,
            "id": hid,
            "to_url": to_url,
            "pair_id": sealed["pair_id"],
            "server_config": str(config.path) if config.path is not None else None,
            "server_data_dir": str(data_dir),
            "secrets_dir": str(secrets_dir),
            "done": False,
        },
    )
    manager = _manager()
    if manager is None:
        raise OSError("no service manager on this computer — cannot start the worker service")
    label = worker_service_label()
    if manager == core_setup.TASK:
        return _activate_worker_task(hid, label, target, to_url, data_dir, log)
    rcm, _ = rcm_setup.find_rcm()
    home = install.SYSTEM.home()
    log_file = rcm_setup.service_log_dir(manager, home) / core_setup.log_file_name(label)
    plan = SimpleNamespace(role="worker", config=target)
    data = rcm_setup._render_service(
        plan,
        manager,
        rcm=rcm or Path(sys.executable).with_name("rcm"),
        home=home,
        label=label,
        log=log_file,
    )
    staged = target.parent / "service" / core_setup.service_file_name(label, manager)
    staged.parent.mkdir(parents=True, exist_ok=True)
    staged.write_bytes(data)
    install.register_service(staged, label=label, manager=manager)
    # mutcheck: m9-retired-server-service-disabled
    update_marker(data_dir, became_sub_at=iso(datetime.now().astimezone()))
    log(f"handover {hid}: this computer is now a worker of {to_url}")
    return True


def activate_worker_task(label: str, target: Path) -> None:
    """Windows: 미리 등록된 워커 작업을 켜고 승인 없이 띄운다(D1). 교체의 은퇴 · 시작할 때 이어
    하기 · 합치기가 모두 이 하나를 쓴다. 준비가 맞지 않으면 `ServiceError` 다. 활성 표시는 `/Run`
    직전에 쓴다 — 쓴 뒤 `/Run` 이 안 돼도 설정은 놓였으므로 다음 부팅에 뜬다(R4)."""
    from remote_ci_monitor import install

    why = install.prepared_task_problem(label, role="worker", config=target)
    if why is not None:
        raise install.ServiceError(why)
    install.start_prepared_task(label, role="worker", config=target)  # 켜고 `/Run` 한다


def _activate_worker_task(
    hid: str, label: str, target: Path, to_url: str, data_dir: Path, log: Callable[[str], None]
) -> bool:
    """Windows: 미리 등록된 워커 작업을 승인 없이 띄운다(D1). 못 띄우면 복구 방법을 로그에 남기고
    거짓이다 — 예외로 서버를 끝내지 않는다. 스케줄러가 권한 오류 같은 `OSError` 로 답해도 같다(R3):
    1 로 끝나 지킴이가 되풀이해 띄우는 길이 아니다."""
    from remote_ci_monitor import install, paths, worker_keeper

    why = None
    try:  # mutcheck: win-retirement-activation-raises
        activate_worker_task(label, target)
    except (install.ServiceError, OSError) as e:
        why = str(e) or type(e).__name__
    if why is not None:
        # 활성화가 됐는지가 복구를 가른다 — 켜지 않은 대기 작업은 부팅 · `/Run` 으로 안 뜬다(D1r)
        try:
            turned_on = worker_keeper.is_active("worker", target)
            left = turned_on and worker_keeper.is_left("worker", target)
        except (OSError, paths.Moving):
            turned_on, left = False, False
        if turned_on and left:  # mutcheck: win-advice-promises-boot-while-marked-left
            # 켰는데 떠났다는 표시가 남았다 — 지킴이는 이 표시가 있는 동안 워커를 띄우지 않는다
            mark = worker_keeper.left_mark_path("worker")
            log(
                f"handover {hid}: the worker task is turned on but could not be started ({why}); "
                f"the mark that this computer left the worker role is still there ({mark}) — "
                "the keeper will not start the worker, after a restart or when the task is run by "
                "hand, until that file is deleted"
            )
        elif turned_on:
            log(
                f"handover {hid}: the worker task is turned on but could not be started ({why}); "
                f"the worker config is written, so it starts at the next boot — start it now "
                f"with `schtasks /Run /TN {label}`"
            )
        else:
            log(
                f"handover {hid}: the worker task could not be turned on ({why}); nothing starts "
                f"the worker yet — run `{worker_prepare_command(target)}` once if the task is "
                "missing or differs (it asks for administrator permission); it is tried again "
                "the next time this coordinator starts"
            )
        return False
    update_marker(data_dir, became_sub_at=iso(datetime.now().astimezone()))
    log(f"handover {hid}: this computer is now a worker of {to_url}")
    return True


# ── 서버가 뜨기 전(⓪)과 DB 를 연 뒤(③) ─────────────────────────────────────────


@dataclass
class PreServe:
    """`serve()` ⓪ 의 결과 — `exit` 가 있으면 그 코드로, `retired` 가 있으면 은퇴 모드로 간다."""

    exit: int | None = None
    retired: dict[str, Any] | None = None


def pre_serve(
    config: ServerConfig, pair_key_loader: Callable[[], bytes], log: Callable[[str], None]
) -> PreServe:
    """⓪ `handed-over.json` — 포트를 잡기 전에 본다(§4.6 「serve() 의 순서」)."""
    from remote_ci_monitor.store import Store

    data_dir = config.data_dir
    marker = read_marker(data_dir)
    if marker is None:
        return PreServe()
    # mutcheck: m9-stale-marker-ignores-sub-mark
    if marker.get("became_sub_at"):  # ⑥ 이 끝났다 — 지워지지 않는 증거다(A-9)
        note_network_unchanged(log, data_dir)  # 앞서 못 쓴 표시를 다시 써 보고 다시 말한다
        return _retired_or_gone(config, marker)
    hid = str(marker["id"])
    row: dict[str, Any] | None = None
    db = data_dir / "rcm.sqlite3"
    if db.exists():
        store = Store(db)
        try:
            row = store.handover_row()
            if row is not None and row.get("id") == hid and row.get("state") == ch.SEALED:
                with store.handover_tx() as tx:  # A-4 — ① 뒤 ② 전에 꺼졌다. 행을 닫고 이어 간다
                    cur = tx.row
                    if cur is not None and cur.get("id") == hid and cur.get("state") == ch.SEALED:
                        cur["state"] = ch.RETIRED
                        tx.put(cur)
        finally:
            store.close()
    has_sealed_worker = (handover_dir(data_dir, hid) / SELF_WORKER_FILE).exists()
    # mutcheck: m9-stale-marker-not-undone
    if row is None and not has_sealed_worker:  # 낡은 표식(A-8) — 메인으로 뜬다
        move_marker_stale(data_dir, marker, log)
        return PreServe()
    note_network_unchanged(log, data_dir)  # 은퇴가 확정됐다 — 워커를 띄우기 전에(C1 · R14)
    try:
        # mutcheck: m9-retired-restart-skips-sub
        become_sub(config, marker, pair_key_loader(), log)
    except Exception as e:  # noqa: BLE001 — 1 로 끝나 서비스 관리자가 다시 띄운다(A-5)
        log(f"handover {hid}: could not become a worker — {type(e).__name__}: {e}")
        return PreServe(exit=1)
    return _retired_or_gone(config, read_marker(data_dir) or marker)


def _retired_or_gone(config: ServerConfig, marker: dict[str, Any]) -> PreServe:
    if not worker_config_path(config).exists():  # M10 의 끊기가 치웠다 — 메인으로 뜨지 않는다(A-9)
        return PreServe(exit=0)
    # mutcheck: m9-retired-start-opens-app
    return PreServe(retired=marker)


@dataclass
class Startup:
    """③ 의 결과 — B 가 대기로 뜨는가, live 를 끝내야 하는가."""

    pending: bool = False
    #: S-3 · S-4 — `live: true` 가 디스크에 있다. `App.start` 가 live 의 ② 부터 끝낸다
    finish_live: bool = False


def startup_check(store: Store, config: ServerConfig, log: Callable[[str], None]) -> Startup:
    """③ `handover-in.json` 과 DB 행의 판정(§4.6 S-1~S-5)과 되돌아가는 길(H10).

    `HandoverStartupError` 는 S-5 다. 이 함수는 live 의 ③ · ④ 를 `finish_live` 로 끝내지 않는다 —
    그것은 App 이 있어야 하므로 `Startup` 이 알리고 `App.start` 가 한다."""
    data_dir = config.data_dir
    row = store.handover_row()
    infile = read_in_file(data_dir)
    if infile is None:
        marker = read_marker(data_dir)
        if row is not None and row.get("state") == ch.RETIRED and marker is None:
            _undo(store, config, row, log)
        return Startup()
    hid = infile.get("id")
    live = infile.get("live") is True
    state = row.get("state") if row is not None else None
    same = row is not None and row.get("id") == hid
    if same and state == ch.SEALED and not live:  # S-1
        with store.handover_tx() as tx:
            cur = tx.row
            if cur is not None and cur.get("id") == hid and cur.get("state") == ch.SEALED:
                cur["state"] = ch.PENDING
                tx.put(cur)
        return Startup(pending=True)
    # mutcheck: m9-live-file-pending-exits
    if same and state == ch.PENDING:  # S-2 · S-3
        finish = live  # mutcheck: m9-pending-restart-goes-live
        return Startup(pending=not finish, finish_live=finish)
    if row is None and live:  # S-4
        return Startup(pending=False, finish_live=True)
    raise HandoverStartupError(
        f"handover-in.json (handover {hid}) does not match this database"
    )  # S-5


def _undo(
    store: Store, config: ServerConfig, row: dict[str, Any], log: Callable[[str], None]
) -> None:
    """H10 — 사람이 `handed-over.json` 을 지웠다. 행 · 자기 토큰 행을 지우고 정지를 되돌린다."""
    hid = row.get("id")
    with store.handover_tx() as tx:
        cur = tx.row
        if cur is None or cur.get("id") != hid:
            return
        tx.put_paused_raw(cur.get("prior_paused"))
        if cur.get("self_token_name"):
            store.delete_token_row(str(cur["self_token_name"]))
        # mutcheck: m9-undo-keeps-retired-row
        tx.clear()
        tx.put_last(
            {
                "id": hid,
                "outcome": "undone",
                "code": "marker_removed",
                "at": iso(datetime.now().astimezone()),
            }
        )
    log(
        f"handover {hid} to {row.get('to_url')} was undone (handed-over.json removed) — "
        "this server is the coordinator again"
    )
    drop_stale_revert(log)  # 이 서버는 다시 메인이다 — 은퇴가 남긴 되돌리기 알림은 낡았다(D3r)
    manager = _manager()
    if manager is not None:
        from remote_ci_monitor import install
        from remote_ci_monitor.core import setup as core_setup

        if manager == core_setup.TASK:  # 작업은 지우지 않는다 — 멈추기만 한다(R1)
            leave_worker_role(worker_service_label(), worker_config_path(config), log)
            return
        with contextlib.suppress(Exception):  # 옛 워커 서비스가 없을 수도 있다
            install.remove_service(worker_service_label(), manager=manager)


def leave_worker_role(label: str, worker_config: Path, log: Callable[[str], None]) -> None:
    """Windows: 이 컴퓨터가 서브(워커)를 그만둔다 — 작업은 **지우지 않는다**. 다음 은퇴 때 쓸 대기
    작업이기 때문이다(D1). 작업이 다시 워커로 뜨지 않게 하는 것이 먼저고(활성 표시를 지우고 떠났다는
    표시를 쓴다) 그다음에 rcm 의 작업이면 사용자 권한으로 `/End` 하고 멈췄다고 읽는다. 승인은 부르지
    않는다 — 멈추지 못하면 손으로 하는 법을 로그에 남긴다. 여러 번 해도 같다(R1)."""
    from remote_ci_monitor import install, paths, worker_keeper

    try:
        worker_keeper.leave("worker", worker_config)
    except (OSError, paths.Moving) as e:
        log(f"could not mark the worker role as left ({e}) — it may start again at the next boot")
    try:
        install.end_owned_task(label, role="worker", config=worker_config)
    except Exception as e:  # noqa: BLE001 — 서버가 live 가 되는 것을 막지 않는다
        log(
            f"could not stop the old worker task ({e}); stop it with `schtasks /End /TN {label}` — "
            "it is not deleted, it is the standby for the next handover"
        )


def snapshot_worker_state(label: str, worker_config: Path) -> dict[str, bool | None]:
    """Windows: 이 컴퓨터의 워커가 지금 켜져 있나 · 떠났나 · 돌고 있나(M3). 합치기가 실패하면 이대로
    돌려놓는다. **읽지 못한 것은 None** 이다 — 거짓(멈춰 있었다)으로 읽고 돌려놓으면 돌던 워커를 못
    돌려놓는다(M-g). Windows 가 아니면 모두 거짓이다(돌려놓을 것이 없다)."""
    from remote_ci_monitor import install, paths, worker_keeper

    state: dict[str, bool | None] = {"active": False, "left": False, "running": False}
    if not winapi.IS_WINDOWS:
        return state
    try:
        state["active"] = worker_keeper.is_active("worker", worker_config)
        state["left"] = worker_keeper.is_left("worker", worker_config)
    except (OSError, paths.Moving):
        state["active"] = state["left"] = None
    try:
        seen = install.SYSTEM.task_state(label)
    except (OSError, ValueError):
        seen = None
    # mutcheck: win-unknown-running-state-reads-as-stopped
    if seen == "Running":
        state["running"] = True
    # mutcheck: win-unknown-task-state-reads-as-stopped
    elif seen in install._STOPPED_STATES:  # 멈췄다고 읽는 상태는 한 곳에서 정한다
        state["running"] = False
    else:  # 없다 · "Unknown" · 그 밖의 상태 — 멈췄다고 읽지 못한다(G7)
        # mutcheck: win-unknown-running-state-reads-as-stopped
        state["running"] = None
    return state


def restore_worker_state(
    label: str, worker_config: Path, before: dict[str, bool], log: Callable[[str], None]
) -> None:
    """Windows: 합치기가 실패했다 — 워커를 **있던 대로** 돌려놓는다(M3). 켜져 있었으면 다시 켜고,
    돌고 있었으면 다시 띄우며, 떠났었으면 떠난 채로 둔다. 아무것도 아니었으면(워커가 없었다)
    표시를 남기지 않는다. 승인은 부르지 않는다. 못 돌려놓은 것은 손으로 하는 법을 로그에 남긴다."""
    from remote_ci_monitor import install, paths, worker_keeper

    try:
        if before.get("active") or before.get("running"):
            worker_keeper.activate("worker", worker_config)
        elif before.get("left"):
            worker_keeper.leave("worker", worker_config)
        else:
            worker_keeper.deactivate("worker")
            worker_keeper.clear_left("worker", config=worker_config)
    except (OSError, paths.Moving) as e:
        log(f"could not put the old worker's marks back as they were ({e})")
    if before.get("running"):
        try:
            install.start_prepared_task(label, role="worker", config=worker_config)
        except (install.ServiceError, OSError) as e:
            log(
                f"could not start the old worker task again ({e}); start it with "
                f"`schtasks /Run /TN {label}`"
            )


def finish_live_services(
    infile: dict[str, Any], log: Callable[[str], None], worker_config: Path | None = None
) -> None:
    """live ③ — B 의 옛 워커 서비스를 내린다(결정 595, 약속 O). 여러 번 해도 같다. Windows 는 작업을
    지우지 않고 멈추기만 한다(D1, `leave_worker_role`)."""
    label = infile.get("worker_service")
    manager = _manager()
    if not isinstance(label, str) or not label or manager is None:
        return
    from remote_ci_monitor.core import setup as core_setup

    task_here = manager == core_setup.TASK
    if task_here and worker_config is not None:  # mutcheck: win-live-removes-the-task
        leave_worker_role(label, worker_config, log)
        return
    from remote_ci_monitor import install

    try:
        install.remove_service(label, manager=manager)
    except Exception as e:  # noqa: BLE001 — 서버가 live 가 되는 것을 막지 않는다
        log(f"handover {infile.get('id')}: could not remove the old worker service — {e}")


def token_refusal(data_dir: Path, store: Store | None) -> str | None:
    """`rcm token` 이 교체 중이면 거절하는 글(§4.3 14) — 아니면 None."""
    if marker_path(data_dir).exists():
        return "this computer handed the coordinator over — manage tokens on the new coordinator"
    if store is not None:
        row = store.handover_row()
        if row is not None and row.get("state") in (ch.DRAINING, ch.SEALED, ch.PENDING, ch.RETIRED):
            return "the coordinator is being handed over — manage tokens on the new coordinator"
    return None


# ── App 에 섞이는 부분 ─────────────────────────────────────────────────────────

_NAME_CLEAN = re.compile(r"[^A-Za-z0-9._-]")


def _clean_text(value: Any, limit: int = 64) -> str:
    return re.sub(r"[^a-z0-9_]", "", str(value).lower())[:limit] or "unknown"


class HandoverMixin:
    """`App` 의 메인 교체 동작. `App.__init__` 이 `_handover_init()` 를 부른다."""

    config: ServerConfig
    store: Store
    pair_key: bytes
    now_fn: Callable[[], datetime]
    mono_fn: Callable[[], float]
    stop: threading.Event
    wake: threading.Event
    version: str

    def log(self, msg: str) -> None:  # pragma: no cover — App 이 덮는다
        raise NotImplementedError

    # ── 초기화 ───────────────────────────────────────────────────────────────

    def _handover_init(self) -> None:
        #: 은퇴의 ① · ② 와 `DELETE` · abort 가 잡는 프로세스 잠금(§4.3 머리). 안에서 네트워크를
        #: 부르지 않는다
        self._handover_lock = threading.Lock()
        self._handover_live_lock = threading.Lock()
        self._handover_progress: dict[str, Any] = {}
        self._handover_sums: dict[tuple[str, str], tuple[int, int, str]] = {}
        self._handover_polled_at: float | None = None
        self._handover_proof_logged = False
        #: 이 프로세스가 은퇴했다 — `POST /pair/hello` 가 DB 를 열지 않고 알아보는 표(PI5)
        self._handover_retired_here = False
        #: 시험 이음매 — 단계 이름을 받는다. 시험이 막거나 `Crash` 를 던진다
        self.handover_stage_hook: Callable[[str], None] = lambda name: None
        #: 시험 이음매 — `to_url` 에 토큰 없는 hello 를 보낸다(`client.pair_hello` 와 같은 모양)
        self.hello_fn: Callable[..., Any] = self._real_hello
        #: 시험 이음매 — 봉인 사본을 뜬다
        self.handover_copy_fn: Callable[..., None] | None = None
        #: 은퇴 뒤 30초 유예와 ⑥ 을 스레드가 이어서 한다(시험은 끄고 손으로 부른다)
        self.handover_autoretire = True
        self.handover_grace_seconds = ch.GRACE_SECONDS
        #: `serve()` 가 채운다 — 은퇴가 끝나면 서버 루프를 멈추라고 알린다
        self.handover_on_retired: Callable[[str, int | None], None] | None = None
        #: Windows 의 메인이 승인 없이 서브가 될 수 없는 까닭(없으면 None) — `serve()` 가 채운다
        self.handover_windows_problem: Callable[[], str | None] = lambda: None
        self.handover_result: tuple[str, int | None] | None = None
        self.handover_self_name_fn: Callable[[], str] = self._default_self_name
        #: ③ 의 판정 — `serve()` 가 DB 를 연 뒤 채운다. 비어 있으면(직접 만든 App) `start` 가 채운다
        self.handover_startup: Startup | None = None

    def _stage(self, name: str) -> None:
        self.handover_stage_hook(name)

    @staticmethod
    def _real_hello(to_url: str, pair_id: str, k: bytes, **kw: Any) -> Any:
        from remote_ci_monitor.client import pair_hello

        return pair_hello(to_url, pair_id, k, **kw)

    def _default_self_name(self) -> str:
        base = self.config.server.advertise_name or (socket.gethostname().split(".")[0] or "main")
        return _NAME_CLEAN.sub("-", base).strip("-.").lower() or "main"

    # ── 읽기 ─────────────────────────────────────────────────────────────────

    def _row(self) -> dict[str, Any] | None:
        return self.store.handover_row()

    def handover_pending(self) -> bool:
        row = self._row()
        return row is not None and row.get("state") == ch.PENDING

    def _target_status(self, name: str, now: datetime) -> tuple[bool, str | None, Any]:
        """`(eligible, reason, token)` — 대상 자격(§4.3 2)."""
        tok = self.store.token_row(name)
        if tok is None or tok.kind != TOKEN_WORKER or tok.revoked_at is not None or not tok.pair_id:
            return False, ch.REASON_UNPAIRED, tok
        row = self.store.get_worker(name)
        if row is None or not self.worker_alive(row, now):  # type: ignore[attr-defined]
            return False, ch.REASON_DOWN, tok
        return True, None, tok

    def handover_targets(self) -> list[dict[str, Any]]:
        now = self.now_fn()
        busy = self._row() is not None
        out: list[dict[str, Any]] = []
        for tok in self.store.list_tokens():
            if tok.kind != TOKEN_WORKER or tok.revoked_at is not None:
                continue
            ok, reason, _ = self._target_status(tok.name, now)
            if busy:
                ok, reason = False, ch.REASON_BUSY
            out.append({"name": tok.name, "eligible": ok, "reason": reason})
        return out

    def _view(self, row: dict[str, Any], now: datetime) -> dict[str, Any]:
        prog = self._handover_progress if self._handover_progress.get("id") == row.get("id") else {}
        busy = self.store.handover_busy()
        state = row.get("state")
        silent = bool(
            state == ch.SEALED
            and row.get("db_served_at")
            and ch.lease_expired(row, now.timestamp())
        )
        lease = row.get("lease_until")
        return {
            "id": row.get("id"),
            "kind": row.get("kind"),
            "state": state,
            "target": row.get("target_name"),
            "to_url": row.get("to_url"),
            "phase": prog.get("phase"),
            "done_bytes": prog.get("done_bytes"),
            "total_bytes": prog.get("total_bytes"),
            "running": busy["running"],
            "uploading": busy["uploading"],
            "bundles_busy": busy["bundles"],
            "preflight": row.get("preflight"),
            "lease_until": iso(datetime.fromtimestamp(lease).astimezone()) if lease else None,
            "target_silent": silent,
            "target_unreachable": bool(row.get("target_unreachable")),
        }

    def handover_get(self) -> dict[str, Any]:
        row = self._row()
        return {
            "handover": self._view(row, self.now_fn()) if row else None,
            "last": self.store.handover_last(),
        }

    def handover_summary(self) -> dict[str, Any] | None:
        """`/api/status` 의 최상위 `handover` — 누구나 읽는 요약이다. 비밀은 없다."""
        row = self._row()
        if row is None:
            return None
        now = self.now_fn()
        prog = self._handover_progress if self._handover_progress.get("id") == row.get("id") else {}
        state = row.get("state")
        silent = bool(
            state == ch.SEALED
            and row.get("db_served_at")
            and ch.lease_expired(row, now.timestamp())
        )
        out = {
            "state": state,
            "target": row.get("target_name"),
            "to_url": row.get("to_url"),
            "phase": prog.get("phase"),
            "done_bytes": prog.get("done_bytes"),
            "total_bytes": prog.get("total_bytes"),
            "target_silent": silent,
            "target_unreachable": bool(row.get("target_unreachable")),
        }
        if state == ch.PENDING:
            infile = read_in_file(self.config.data_dir) or {}
            seen = infile.get("old_main_last_seen")
            out["old_main_reachable"] = bool(
                isinstance(seen, int | float) and now.timestamp() - seen <= OLD_MAIN_SEEN_SECONDS
            )
        return out

    def handover_health(self) -> dict[str, Any] | None:
        row = self._row()
        if row is None:
            return None
        return {"state": row.get("state"), "id": row.get("id")}

    def _status_handover(self) -> dict[str, Any] | None:
        """상태 문서의 `handover` — 못 읽어도 상태 문서는 나간다(정보 칸이다)."""
        try:
            return self.handover_summary()
        except Exception:  # noqa: BLE001
            return dict(UNREADABLE)  # 못 읽은 것을 「교체 없음」(null)으로 보이지 않는다

    def _health_handover(self) -> dict[str, Any] | None:
        try:
            return self.handover_health()
        except Exception:  # noqa: BLE001
            return dict(UNREADABLE)

    # ── 관문 ─────────────────────────────────────────────────────────────────

    def _job_is_uploading(self, job_id: int) -> bool:
        job = self.store.get_job(job_id)
        return job is not None and job.state == UPLOADING

    def handover_gate(
        self, method: str, path: str, authorization: str | None
    ) -> tuple[int, dict[str, Any]] | None:
        """모든 요청이 지나는 관문(§4.3 7). 교체 상태가 없으면 DB 한 줄만 읽고 지나간다.
        막으면 `ApiError`, 이 관문이 직접 답하면 `(status, body)`, 그 밖은 None."""
        if method == "POST" and path == "/pair/hello" and not self._handover_retired_here:
            return None  # hello 는 Store 를 부르지 않는다 — 은퇴 유예만 503 이다(§4.3 7)
        row = self._row()
        if row is None:
            return None
        state = row.get("state")
        is_target = is_self = False
        if ch.is_worker_path(path):
            tok = self.authenticate(authorization)  # type: ignore[attr-defined]
            if tok is not None and tok.kind == TOKEN_WORKER:
                is_target = tok.name == row.get("target_name")
                # mutcheck: m9-self-token-not-evidence
                is_self = state == ch.PENDING and tok.name == row.get("self_token_name")
        verdict = ch.gate(
            state,
            method,
            path,
            is_target=is_target,
            is_self_token=is_self,
            job_uploading=self._job_is_uploading,
        )
        if verdict.kind == ch.PASS:
            return None
        if verdict.kind == ch.TARGET_RETIRED_HEARTBEAT:
            return 200, {
                "handover": {
                    "id": row.get("id"),
                    "state": ch.RETIRED,
                    "retired_proof": self._retired_proof(row),
                }
            }
        if verdict.kind == ch.SELF_TOKEN_LIVE:
            try:
                self.handover_go_live(via="self_token")
            except Exception as e:  # noqa: BLE001
                self.record_error(f"handover live: {type(e).__name__}")  # type: ignore[attr-defined]
            raise _api_error(503, "this coordinator is handing over", code=ch.HANDING_OVER)
        extra: dict[str, Any] = {"code": verdict.code}
        if verdict.code == ch.HANDED_OVER:
            extra["to_url"] = row.get("to_url")
            raise _api_error(
                verdict.status, f"this coordinator handed over to {row.get('to_url')}", **extra
            )
        if verdict.status == 404:
            raise _api_error(404, "not found")
        raise _api_error(
            verdict.status, "this coordinator is handing over — try again later", **extra
        )

    def _retired_proof(self, row: dict[str, Any]) -> str | None:
        """은퇴한 뒤에만 R 을 내준다 — 표식이 있을 때(커밋 지점 뒤)다."""
        if read_marker(self.config.data_dir) is None:
            return None
        return self._read_secret(str(row["id"]), RETIRE_SECRET_FILE)

    def _read_secret(self, hid: str, name: str) -> str | None:
        try:
            return (handover_dir(self.config.data_dir, hid) / name).read_bytes().hex()
        except OSError:
            return None

    # ── 관리자 API ───────────────────────────────────────────────────────────

    def handover_offer(self, admin: TokenInfo, body: Any) -> dict[str, Any]:
        """`POST /api/handover {target}` — 제안(§4.3 1)."""
        if (
            not isinstance(body, dict)
            or not isinstance(body.get("target"), str)
            or not body["target"]
        ):
            raise _api_error(400, 'body must be {"target": <token name>}')
        target = body["target"]
        if self._row() is not None:
            raise _api_error(409, "a handover is already in progress", code="handover_active")
        now = self.now_fn()
        ok, reason, tok = self._target_status(target, now)
        if not ok:
            raise _api_error(
                409,
                f"{target} cannot be the coordinator ({reason})",
                code="handover_bad_target",
                reason=reason,
            )
        why = self.handover_windows_problem()  # mutcheck: win-offer-skips-preparation-check
        if why is not None:  # Windows 의 메인은 승인 없이 서브가 될 준비가 돼 있어야 한다(D1)
            raise _not_prepared(why, self.config)
        hid = secrets.token_hex(8)
        folder = handover_dir(self.config.data_dir, hid)
        retire = secrets.token_bytes(32)
        dh_secret = _fresh_dh_secret()
        row = ch.new_row(
            handover_id=hid,
            target_name=target,
            target_pair_id=tok.pair_id,
            by=admin.name,
            now=now.timestamp(),
            retire_hash_hex=ch.retire_hash(retire),
        )
        private_folder(folder)
        write_private(folder / RETIRE_SECRET_FILE, retire)
        write_private(folder / DH_SECRET_FILE, format(dh_secret, "x").encode())
        try:
            with self.store.handover_tx() as tx:
                if tx.row is not None:
                    raise _api_error(
                        409, "a handover is already in progress", code="handover_active"
                    )
                # mutcheck: m9-retire-secret-in-db
                tx.put(row)
        except BaseException:
            fsops.rmtree(folder, ignore_errors=True)
            raise
        self._changed()
        self.log(f"handover {hid}: offered to {target}")
        return {"handover": self._view(row, now), "last": self.store.handover_last()}

    def handover_start(self, body: Any) -> dict[str, Any]:
        """`POST /api/handover/start {id}` — 답이 `ready` 인 `offered` 만 `copying` 으로(§4.3 5)."""
        hid = body.get("id") if isinstance(body, dict) else None
        now = self.now_fn()
        with self.store.handover_tx() as tx:
            row = tx.row
            if row is None or row.get("id") != hid or row.get("kind") != ch.KIND_HANDOVER:
                raise _api_error(409, "no such handover", code=ch.CODE_NO_HANDOVER)
            if row.get("state") != ch.OFFERED:
                raise _api_error(409, "the handover already started", code="handover_active")
            pre = row.get("preflight")
            if not isinstance(pre, dict) or pre.get("ready") is not True:
                raise _api_error(409, "the target has not answered yet", code="handover_bad_target")
            row["state"] = ch.COPYING
            row["lease_until"] = now.timestamp() + ch.LEASE_SECONDS
            tx.put(row)
        self._changed()
        self.log(f"handover {hid}: copying")
        return {"handover": self._view(row, now), "last": self.store.handover_last()}

    def handover_delete(self, hid: str | None) -> dict[str, Any]:
        """`DELETE /api/handover` — `retired` 전의 어느 상태에서든 취소(§4.3 9)."""
        self._stage("lock_wait:delete")
        with self._handover_lock:  # mutcheck: m9-delete-skips-handover-lock
            if read_marker(self.config.data_dir) is not None:
                raise _api_error(
                    409, "the handover already retired this coordinator", code="handover_retired"
                )
            row = self._row()
            if (
                row is None
                or (hid is not None and row.get("id") != hid)
                or row.get("kind") != ch.KIND_HANDOVER
            ):
                raise _api_error(409, "no such handover", code=ch.CODE_NO_HANDOVER)
            if row.get("state") == ch.RETIRED:
                raise _api_error(
                    409, "the handover already retired this coordinator", code="handover_retired"
                )
            self._cancel(str(row["id"]), code=ch.CODE_ADMIN_CANCELLED)
        return {"handover": None, "last": self.store.handover_last()}

    def handover_cancel_for_leave(self, name: str) -> bool:
        """대상의 끊기(M10 의 LV118) — `offered` · `copying` 일 때만 취소하고 참을 돌려준다."""
        row = self._row()
        if (
            row is None
            or row.get("kind") != ch.KIND_HANDOVER
            or row.get("target_name") != name
            or row.get("state") not in (ch.OFFERED, ch.COPYING)
        ):
            return False
        # mutcheck: m9-leave-keeps-handover
        return self._cancel(
            str(row["id"]), code=ch.CODE_TARGET_LEFT, only_states=(ch.OFFERED, ch.COPYING)
        )

    def handover_live_route(self, body: Any) -> dict[str, Any]:
        """`POST /api/handover/live {id, old_main_gone: true}`(대기 B, H5)."""
        if not isinstance(body, dict) or body.get("old_main_gone") is not True:
            raise _api_error(400, 'body must be {"id": …, "old_main_gone": true}')
        row = self._row()
        if row is None or row.get("state") != ch.PENDING or row.get("id") != body.get("id"):
            raise _api_error(409, "no such handover", code=ch.CODE_NO_HANDOVER)
        summary = self.handover_summary() or {}
        if summary.get("old_main_reachable"):
            raise _api_error(
                409, "the old coordinator still answers", code="handover_old_main_alive"
            )
        self.handover_go_live(via="admin")
        return {"handover": None, "live": True}

    # ── 취소 · 봉인 ──────────────────────────────────────────────────────────

    def _changed(self) -> None:
        """상태 문서를 다시 만들게 하고 레인을 깨운다(정지가 풀렸을 수 있다)."""
        self._mark_dirty()  # type: ignore[attr-defined]
        with contextlib.suppress(Exception):
            self._publish_server()  # type: ignore[attr-defined]
        self.wake.set()

    def _cancel(
        self,
        hid: str,
        *,
        code: str,
        outcome: str = "cancelled",
        only_states: tuple[str, ...] | None = None,
        extra: dict[str, Any] | None = None,
        skip_closing: bool = False,
    ) -> bool:
        """한 트랜잭션에서 행 · 자기 토큰 행을 지우고 `prior_paused` 를 되돌린다(`retired` 전만).
        `skip_closing` 이면 서브가 되는 중인 합치기가 닫아 둔 행(`closing`)은 건드리지 않는다."""
        now = self.now_fn()
        with self.store.handover_tx() as tx:
            row = tx.row
            if row is None or row.get("id") != hid or row.get("state") == ch.RETIRED:
                return False
            # mutcheck: win-knock-failure-cancels-closing-row
            if skip_closing and row.get("closing"):
                return False
            if only_states is not None and row.get("state") not in only_states:
                return False
            if row.get("state") in (ch.DRAINING, ch.SEALED):
                tx.put_paused_raw(row.get("prior_paused"))
            if row.get("self_token_name"):  # mutcheck: m9-cancel-keeps-self-token
                self.store.delete_token_row(str(row["self_token_name"]))
            tx.clear()
            last = {
                "id": hid,
                "outcome": outcome,
                "code": code,
                "at": iso(now),
                "target": row.get("target_name"),
            }
            last.update(extra or {})
            tx.put_last(last)
        fsops.rmtree(handover_dir(self.config.data_dir, hid), ignore_errors=True)
        if self._handover_progress.get("id") == hid:
            self._handover_progress = {}
        self._handover_sums = {k: v for k, v in self._handover_sums.items() if k[0] != hid}
        self._changed()
        self.log(f"handover {hid}: cancelled ({code})")
        return True

    def _begin_draining(self, tx: Any, row: dict[str, Any], now: datetime) -> None:
        """`copying` → `draining` — 지금의 정지를 `prior_paused` 에 담고 없으면 건다(§4.3 8)."""
        row["prior_paused"] = tx.paused_raw()
        row["state"] = ch.DRAINING
        if row["prior_paused"] is None:  # mutcheck: m9-handover-no-pause
            tx.put_paused_raw({"by": "rcm", "at": now.timestamp(), "reason": "handover"})
        tx.put(row)

    def _unique_self_name(self) -> str:
        base = self.handover_self_name_fn()
        name, n = base, 2
        while self.store.token_row(name) is not None:
            name = f"{base}-{n}"
            n += 1
        return name

    def _try_seal(self, hid: str, now: datetime) -> bool:
        """봉인(§4.3 8) — ① `sealed` 와 자기 토큰(한 트랜잭션), ② 사본, ④ `self-worker.json`."""
        busy = self.store.handover_busy()
        # mutcheck: m9-seal-with-uploading-bundle
        working = busy["running"] or busy["uploading"] or busy["bundles"]
        if working:  # mutcheck: m9-handover-seal-with-running
            return False
        folder = handover_dir(self.config.data_dir, hid)
        with self.store.handover_tx() as tx:
            row = tx.row
            if row is None or row.get("id") != hid or row.get("state") != ch.DRAINING:
                return False
            name = self._unique_self_name()
            pair_id = secrets.token_hex(16)
            token = self.store.add_paired_token(
                name,
                kind="worker",
                pool=DEFAULT_POOL,
                pair_id=pair_id,
                paired_host=None,
                paired_addr=None,
                now=now,
            )
            row["state"] = ch.SEALED
            row["self_token_name"] = name
            row["db_served_at"] = None
            tx.put(row)
        self._stage("seal_committed")
        try:
            from remote_ci_monitor import store as store_mod

            private_folder(folder)
            copy = self.handover_copy_fn or store_mod._copy_database
            dst = folder / DB_COPY_FILE
            copy(self.config.data_dir / "rcm.sqlite3", dst)
            store_mod._verify_copy(dst, store_mod.DB_VERSION)
            self._stage("seal_copied")
            write_json_private(
                folder / SELF_WORKER_FILE, {"name": name, "token": token, "pair_id": pair_id}
            )
        except Exception as e:  # noqa: BLE001 — ②~④ 가 실패하면 A 는 그대로 메인이다(HO49)
            self.log(f"handover {hid}: sealing failed ({type(e).__name__}) — cancelled")
            self._cancel(hid, code="seal_failed")
            return False
        self._changed()
        self.log(f"handover {hid}: sealed")
        return True

    # ── 주기 ─────────────────────────────────────────────────────────────────

    def tick_handover(self, now: datetime | None = None) -> None:
        """5초 고리가 부른다 — 제안 · 리스 만료, 드레인 → 봉인, 살아난 B 를 봄(§4.3 · §4.6)."""
        row = self._row()
        if row is None or row.get("kind") != ch.KIND_HANDOVER:
            return
        now = now or self.now_fn()
        state = row.get("state")
        hid = str(row.get("id"))
        ts = now.timestamp()
        if state in (ch.OFFERED, ch.COPYING, ch.DRAINING) or (
            state == ch.SEALED and not row.get("db_served_at")
        ):
            if ch.offer_expired(row, ts):
                self._cancel(hid, code=ch.CODE_OFFER_EXPIRED, only_states=(ch.OFFERED,))
                return
            if ch.lease_expired(row, ts):
                self._expire_lease(hid, ts)
                return
        if state == ch.DRAINING:
            self._try_seal(hid, now)
            return
        if state == ch.SEALED and row.get("db_served_at") and ch.lease_expired(row, ts):
            self._poll_target(row)

    def _expire_lease(self, hid: str, ts: float) -> None:
        """리스 만료 = 취소 — 단 `db_served_at` 이 없을 때만이다(같은 트랜잭션 규칙, §4.3 6)."""
        now = self.now_fn()
        with self.store.handover_tx() as tx:
            row = tx.row
            if row is None or row.get("id") != hid or row.get("state") == ch.RETIRED:
                return
            if row.get("db_served_at"):  # mutcheck: m9-sealed-lease-cancels
                return
            if not ch.lease_expired(row, ts):
                return
            if row.get("state") in (
                ch.DRAINING,
                ch.SEALED,
            ):  # mutcheck: m9-handover-lease-not-restoring-pause
                tx.put_paused_raw(row.get("prior_paused"))
            if row.get("self_token_name"):
                self.store.delete_token_row(str(row["self_token_name"]))
            tx.clear()
            tx.put_last(
                {
                    "id": hid,
                    "outcome": "cancelled",
                    "code": ch.CODE_LEASE_EXPIRED,
                    "at": iso(now),
                    "target": row.get("target_name"),
                }
            )
        fsops.rmtree(handover_dir(self.config.data_dir, hid), ignore_errors=True)
        self._handover_progress = {}
        self._changed()
        self.log(f"handover {hid}: the target went silent — cancelled")

    def _hello(self, row: dict[str, Any]) -> Any:
        """`to_url` 에 토큰 없는 hello 하나(§4.3 12) — 잠금 · 트랜잭션 밖에서 부른다."""
        sealed = read_json_file(
            handover_dir(self.config.data_dir, str(row["id"])) / SELF_WORKER_FILE
        )
        if sealed is None:
            return None
        k = derive_pair_secret(self.pair_key, sealed["pair_id"])  # type: ignore[attr-defined]
        return self.hello_fn(
            str(row["to_url"]), sealed["pair_id"], k, deadline_seconds=ch.CONFIRM_HELLO_SECONDS
        )

    def _poll_target(self, row: dict[str, Any]) -> None:
        """살아난 B 를 봄(§4.6) — 30초마다 `to_url` 에 hello 를 보내고 증명되면 은퇴한다."""
        mono = self.mono_fn()
        if (
            self._handover_polled_at is not None
            and mono - self._handover_polled_at < ch.HELLO_POLL_SECONDS
        ):
            return
        self._handover_polled_at = mono
        if not row.get("to_url"):
            return
        verdict = self._hello(row)
        proven = verdict is not None and getattr(verdict, "verdict", None) == "ok"
        if not proven:  # mutcheck: m9-sealed-ignores-live-target
            return
        try:
            self._retire(str(row["id"]), via="seen_target")
        except Exception as e:  # noqa: BLE001 — 다음 회차에 다시 본다
            self.log(
                f"handover {row['id']}: could not retire after seeing the target "
                f"({type(e).__name__})"
            )

    # ── 은퇴 ─────────────────────────────────────────────────────────────────

    def _retired_secret_locked(self, hid: str, row: dict[str, Any] | None) -> str | None:
        """같은 교체가 이미 은퇴했으면(행이 `retired` 이고 표식이 같은 id 다) 그 증명 R.
        `_handover_lock` 안에서만 부른다. 아니면 None."""
        if row is None or row.get("id") != hid or row.get("state") != ch.RETIRED:
            return None
        marker = read_marker(self.config.data_dir)
        if marker is None or marker.get("id") != hid:
            return None
        return self._read_secret(hid, RETIRE_SECRET_FILE)

    def _retire(self, hid: str, *, via: str) -> str:
        """은퇴 ① · ② 를 `_handover_lock` 안에서 하고 R(16진)을 돌려준다(§4.6)."""
        with self._handover_lock:
            row = self._row()
            # 겹친 확인 — 먼저 온 쪽이 이미 은퇴시켰다. 같은 증명이 답이다(C1)
            again = self._retired_secret_locked(hid, row)
            if again is not None:  # mutcheck: win-second-confirm-no-handover
                return again
            gone = (
                row is None
                or row.get("id") != hid
                or row.get("state") != ch.SEALED
                or not row.get("db_served_at")
            )
            if gone:  # mutcheck: m9-delete-during-retire-keeps-marker
                raise _api_error(409, "no such handover", code=ch.CODE_NO_HANDOVER)
            self._stage("retire_locked")
            secret = self._read_secret(hid, RETIRE_SECRET_FILE)
            if secret is None:
                raise _api_error(409, "no such handover", code=ch.CODE_NO_HANDOVER)
            why = self.handover_windows_problem()  # mutcheck: win-retire-skips-preparation-check
            if why is not None:  # 승인 없이 서브가 될 수 없으면 은퇴를 확정하지 않는다(C2)
                if via == "confirm":
                    # 확정 전의 확실한 거절이다 — 대상의 러너가 되돌리므로 이 교체도 여기서 접는다.
                    # 그냥 두면 대상은 모호한 거절로 읽어 봉인된 옛 메인과 대기 대상만 남는다(R8)
                    refusal = "handover_not_prepared"
                    self._cancel(hid, code=refusal)  # mutcheck: win-late-refusal-keeps-the-seal
                raise _not_prepared(why, self.config)
            marker = {
                "v": 1,
                "kind": ch.KIND_HANDOVER,
                "id": hid,
                "to_url": row.get("to_url"),
                "at": iso(self.now_fn()),
                "via": via,
            }
            if not write_marker_new(self.config.data_dir, marker):
                existing = read_marker(self.config.data_dir)
                if existing is None or existing.get("id") != hid:
                    raise _api_error(
                        409,
                        "another handover already retired this coordinator",
                        code="handover_retired",
                    )
            self._stage("retire_marker_written")
            changed = False
            with self.store.handover_tx() as tx:
                cur = tx.row
                if cur is not None and cur.get("id") == hid and cur.get("state") == ch.SEALED:
                    cur["state"] = ch.RETIRED
                    tx.put(cur)
                    changed = True
            if not changed:  # 잠금 밖에서 DB 를 바꿨다 — 표식을 낡은 것으로 치우고 메인으로 남는다
                move_marker_stale(self.config.data_dir, marker, self.log)
                raise _api_error(409, "no such handover", code=ch.CODE_NO_HANDOVER)
        self._handover_retired_here = True
        self.log(f"handover {hid}: retired ({via})")
        # 확정됐다 — 유예 중에 죽어도 남도록 표시를 두고, 그 자리에서 말한다(C1 · R14)
        note_network_unchanged(  # mutcheck: win-confirm-says-nothing-about-the-network
            self.log, self.config.data_dir
        )
        self._after_retire(hid)
        return secret

    def _after_retire(self, hid: str) -> None:
        """④ goodbye 와 ⑤ 유예 · ⑥ 서브가 된다(스레드). 서버 서비스는 끄지도 멈추지도 않는다."""
        responder = getattr(self, "responder", None)
        if responder is not None:
            with contextlib.suppress(Exception):
                responder.stop()
        self._changed()
        if self.handover_autoretire:
            threading.Thread(
                target=self._retire_followup, args=(hid,), name="rcm-handover-retire", daemon=True
            ).start()

    def _retire_followup(self, hid: str) -> None:
        if self.stop.wait(self.handover_grace_seconds):
            return
        self.finish_retirement(hid)

    def finish_retirement(self, hid: str) -> bool:
        """⑥ 과 은퇴 모드로 넘기기 — 실패하면 `rcm serve` 가 1 로 끝나 다시 뜬다."""
        marker = read_marker(self.config.data_dir)
        if marker is None or marker.get("id") != hid:
            return False
        try:
            become_sub(self.config, marker, self.pair_key, self.log)  # type: ignore[attr-defined]
        except Exception as e:  # noqa: BLE001
            self.log(f"handover {hid}: could not become a worker — {type(e).__name__}: {e}")
            self._finished("exit", 1)  # mutcheck: m9-sub-service-failure-exits-0
            return False
        note_network_unchanged(self.log, self.config.data_dir)  # type: ignore[attr-defined]
        self._finished("retired", None)
        return True

    def _finished(self, kind: str, code: int | None) -> None:
        self.handover_result = (kind, code)
        if self.handover_on_retired is not None:
            self.handover_on_retired(kind, code)

    # ── 대상의 라우트 ────────────────────────────────────────────────────────

    def _target_row(self, token: TokenInfo, hid: Any) -> dict[str, Any]:
        row = self._row()
        if row is None or row.get("kind") != ch.KIND_HANDOVER or row.get("id") != hid:
            raise _api_error(409, "no such handover", code=ch.CODE_NO_HANDOVER)
        if token.name != row.get("target_name"):  # mutcheck: m9-file-route-any-token
            raise _api_error(
                403, "this handover is not for this worker", code="handover_not_target"
            )
        return row

    def _file_index(self) -> dict[str, Path]:
        cfg = self.config
        return plain_file_index(
            cfg.data_dir, shelf_dir=cfg.shelf_dir, worker_binaries_dir=self._binaries_dir()
        )

    def _binaries_dir(self) -> Path | None:
        raw = self.config.server.worker_binaries_dir
        return Path(raw).expanduser() if raw else None

    def _paths(self) -> list[dict[str, Any]]:
        """B 에서 돌 수 있는지 점검할 절대 경로(프리셋 · 알림 · 프로브의 argv[0], §4.4)."""
        out: list[dict[str, Any]] = []

        def add(kind: str, name: str, argv: Any) -> None:
            if argv and isinstance(argv[0], str) and argv[0].startswith("/"):
                out.append({"kind": kind, "name": name, "path": argv[0]})

        for p in self.config.presets:
            add("preset", p.name, getattr(p, "argv", None))
        for n in self.config.notify:
            add("notify", n.name, getattr(n, "argv", None))
        for pr in self.config.probes:
            add("probe", pr.name, getattr(pr, "argv", None))
        return out

    def handover_plan(self, token: TokenInfo, hid: Any) -> dict[str, Any]:
        from remote_ci_monitor import store as store_mod

        row = self._target_row(token, hid)
        a = int(
            (handover_dir(self.config.data_dir, str(row["id"])) / DH_SECRET_FILE).read_text(), 16
        )
        k = derive_pair_secret(self.pair_key, str(row["target_pair_id"]))  # type: ignore[attr-defined]
        dh_a = ch.dh_public(a)
        index = self._file_index()
        total = 0
        for full in index.values():
            with contextlib.suppress(OSError):
                total += full.stat().st_size
        db_bytes = 0
        with contextlib.suppress(OSError):
            db_bytes = (self.config.data_dir / "rcm.sqlite3").stat().st_size
        now = self.now_fn()
        return {
            "version": self.version,
            "db_version": store_mod.DB_VERSION,
            "now": iso(now),
            "port": self.config.server.port,
            "dh_a": dh_a,
            "dh_a_mac": ch.dh_mac(k, "a", str(row["id"]), dh_a),
            "sizes": {"db_bytes": db_bytes, "files_bytes": total, "files": len(index)},
            "scheduled_soon": self.store.scheduled_within(now, 3600),
            "paths": self._paths(),
            "names": box_names(self.config),
        }

    def handover_files(self, token: TokenInfo, hid: Any, phase: str) -> list[dict[str, Any]]:
        self._target_row(token, hid)
        if phase not in ("copy", "final"):
            raise _api_error(400, "phase must be copy or final")
        cfg = self.config
        return plain_file_list(
            cfg.data_dir, shelf_dir=cfg.shelf_dir, worker_binaries_dir=self._binaries_dir()
        )

    def handover_file(self, token: TokenInfo, hid: Any, rel: Any) -> Path:
        """목록에 있는 경로만 — 아니면 404(경로 조작 · `pair.key` · `ssh/` 는 늘 404)."""
        self._target_row(token, hid)
        index = self._file_index()
        # mutcheck: m9-file-route-any-path
        full = index.get(rel) if isinstance(rel, str) else None
        if full is None:
            raise _api_error(404, "not found")
        return full

    def note_file_sum(self, hid: str, rel: str, full: Path, sha: str) -> None:
        with contextlib.suppress(OSError):
            st = full.stat()
            self._handover_sums[(hid, rel)] = (st.st_size, st.st_mtime_ns, sha)

    def handover_sum(self, token: TokenInfo, hid: Any, rel: Any) -> dict[str, Any]:
        full = self.handover_file(token, hid, rel)
        st = full.stat()
        cached = self._handover_sums.get((str(hid), str(rel)))
        if cached is not None and cached[0] == st.st_size and cached[1] == st.st_mtime_ns:
            return {"path": rel, "sha256": cached[2]}
        h = hashlib.sha256()
        with full.open("rb") as fh:
            for chunk in iter(lambda: fh.read(CHUNK), b""):
                h.update(chunk)
        return {"path": rel, "sha256": h.hexdigest()}

    def handover_db(self, token: TokenInfo, hid: Any) -> tuple[Path, str]:
        """`sealed` 에서만 — 응답 직전에 한 트랜잭션에서 `db_served_at` 을 쓴다(§4.3 10)."""
        row = self._target_row(token, hid)
        if row.get("state") != ch.SEALED:
            raise _api_error(409, "the coordinator is not sealed yet", code="handover_not_sealed")
        folder = handover_dir(self.config.data_dir, str(hid))
        path = folder / DB_COPY_FILE
        if not (folder / SELF_WORKER_FILE).exists() or not path.exists():
            raise _api_error(409, "the coordinator is not sealed yet", code="handover_not_sealed")
        now = self.now_fn()
        with self.store.handover_tx() as tx:
            cur = tx.row
            if cur is None or cur.get("id") != hid:
                raise _api_error(409, "no such handover", code=ch.CODE_NO_HANDOVER)
            if cur.get("state") != ch.SEALED:
                raise _api_error(
                    409, "the coordinator is not sealed yet", code="handover_not_sealed"
                )
            if not cur.get("db_served_at"):
                cur["db_served_at"] = now.timestamp()
                tx.put(cur)
        h = hashlib.sha256()
        with path.open("rb") as fh:
            for chunk in iter(lambda: fh.read(CHUNK), b""):
                h.update(chunk)
        return path, h.hexdigest()

    def _box_key(self, row: dict[str, Any]) -> bytes:
        folder = handover_dir(self.config.data_dir, str(row["id"]))
        a = int((folder / DH_SECRET_FILE).read_text(), 16)
        pre = row.get("preflight") or {}
        dh_b = pre.get("dh_b")
        b = int(dh_b, 16) if isinstance(dh_b, str) else dh_b
        if not ch.dh_public_ok(b):
            raise _api_error(409, "the target sent no usable key", code="handover_bad_target")
        k = derive_pair_secret(self.pair_key, str(row["target_pair_id"]))  # type: ignore[attr-defined]
        # mutcheck: m9-box-key-without-dh
        return ch.box_key(k, str(row["id"]), ch.dh_shared(b, a))

    def handover_boxes(self, token: TokenInfo, hid: Any) -> dict[str, Any]:
        row = self._target_row(token, hid)
        if row.get("state") != ch.SEALED:
            raise _api_error(409, "the coordinator is not sealed yet", code="handover_not_sealed")
        key = self._box_key(row)
        cfg = self.config
        data = cfg.data_dir
        ssh: dict[str, bytes] = {}
        for rel, full in _walk(data / "ssh"):
            with contextlib.suppress(OSError):
                ssh[rel] = full.read_bytes()
        conf: dict[str, bytes] = {}
        manifest: dict[str, Any] = {"includes": []}
        if cfg.path is not None and Path(cfg.path).is_file():
            conf["server.toml"] = Path(cfg.path).read_bytes()
            manifest["config_path"] = str(cfg.path)
        for i, inc in enumerate(cfg.includes):
            with contextlib.suppress(OSError):
                conf[f"include/{i}/{inc.name}"] = Path(inc).read_bytes()
                manifest["includes"].append({"index": i, "path": str(inc), "name": inc.name})
        conf["manifest.json"] = json.dumps(manifest, sort_keys=True).encode()
        secret_files: dict[str, bytes] = {}
        creds: dict[str, bytes] = {}
        from remote_ci_monitor.release_secrets import secrets_dir

        for repo in cfg.repos:
            folder = secrets_dir(cfg.path, repo.name)
            if folder is not None:
                for rel, full in _walk(folder):
                    with contextlib.suppress(OSError):
                        secret_files[f"{repo.name}/{rel}"] = full.read_bytes()
            tf = repo.credential
            if tf is not None:
                with contextlib.suppress(OSError):
                    creds[repo.name] = tf.read_bytes()
        pair_key = self.pair_key  # type: ignore[attr-defined]
        plain = {
            ch.BOX_KEY: pair_key,
            ch.BOX_SSH: ch.pack_files(ssh),
            ch.BOX_CONFIG: ch.pack_files(conf),
            ch.BOX_SECRETS: ch.pack_files(secret_files),
            ch.BOX_CREDS: ch.pack_files(creds),
        }
        hid_s = str(row["id"])
        return {
            "boxes": {
                name: ch.seal_box(key, name, hid_s, secrets.token_bytes(16), plain[name])
                for name in ch.BOX_NAMES
            }
        }

    def handover_answer(self, token: TokenInfo, body: Any) -> dict[str, Any]:
        """`POST /worker/handover/answer` — 대상의 점검 답(§4.3 4)."""
        if not isinstance(body, dict):
            raise _api_error(400, "body must be a JSON object")
        row = self._target_row(token, body.get("id"))
        if row.get("state") != ch.OFFERED:
            raise _api_error(409, "the handover already started", code="handover_active")
        hid = str(row["id"])
        if body.get("ready") is not True:
            code = _clean_text(body.get("code") or "target_refused")
            missing = body.get("missing") if isinstance(body.get("missing"), list) else []
            self._cancel(hid, code=code, outcome="refused", extra={"missing": missing[:50]})
            return {"state": None, "ready": False}
        dh_b = body.get("dh_b")
        if isinstance(dh_b, str):
            try:
                dh_b = int(dh_b, 16)
            except ValueError:
                dh_b = None
        if not ch.dh_public_ok(dh_b):
            raise _api_error(409, "the target key is not acceptable", code="handover_bad_target")
        k = derive_pair_secret(self.pair_key, str(row["target_pair_id"]))  # type: ignore[attr-defined]
        dh_ok = ch.dh_mac_ok(k, "b", hid, dh_b, body.get("dh_b_mac"))
        if not dh_ok:  # mutcheck: m9-dh-b-mac-not-checked
            raise _api_error(403, "the key exchange value is not signed", code="handover_bad_dh")
        to_url = body.get("to_url")
        from remote_ci_monitor.client import _server_url_ok

        if not _server_url_ok(to_url):
            raise _api_error(400, "to_url must be an http(s) address")
        missing = body.get("missing") if isinstance(body.get("missing"), list) else []
        with self.store.handover_tx() as tx:
            cur = tx.row
            if cur is None or cur.get("id") != hid or cur.get("state") != ch.OFFERED:
                raise _api_error(409, "no such handover", code=ch.CODE_NO_HANDOVER)
            cur["to_url"] = str(to_url).rstrip("/")
            cur["preflight"] = {
                "ready": True,
                "code": None,
                "missing": missing[:50],
                "free_bytes": body.get("free_bytes"),
                "need_bytes": body.get("need_bytes"),
                "dh_b": format(dh_b, "x"),
            }
            tx.put(cur)
        self._changed()
        return {"state": ch.OFFERED, "ready": True}

    def handover_confirm(self, token: TokenInfo | None, body: Any) -> dict[str, Any]:
        """`POST /worker/handover/confirm` — 증명이 맞고 `to_url` 이 닿을 때만 은퇴한다(§4.3 12)."""
        if not isinstance(body, dict):
            raise _api_error(400, "body must be a JSON object")
        hid = body.get("id")
        row = self._row()
        # mutcheck: m9-confirm-after-expiry
        if row is None or row.get("kind") != ch.KIND_HANDOVER or row.get("id") != hid:
            raise _api_error(409, "no such handover", code=ch.CODE_NO_HANDOVER)
        if token is not None and token.name != row.get("target_name"):
            raise _api_error(
                403, "this handover is not for this worker", code="handover_not_target"
            )
        state = row.get("state")
        if state not in (ch.SEALED, ch.RETIRED):
            raise _api_error(409, "the coordinator is not sealed yet", code="handover_not_sealed")
        to_url = str(row.get("to_url") or "")
        proof_ok = ch.confirm_proof_ok(self.pair_key, str(hid), to_url, body.get("proof"))
        if not proof_ok:  # mutcheck: m9-confirm-proof-not-checked
            raise _api_error(403, "the confirm proof is wrong", code="handover_bad_proof")
        if state == ch.RETIRED:  # 유예 중 — 같은 답이다
            return {"state": ch.RETIRED, "retired_proof": self._retired_proof(row)}
        if not row.get("db_served_at"):
            raise _api_error(409, "the coordinator is not sealed yet", code="handover_not_sealed")
        verdict = self._hello(row)  # 잠금 · 트랜잭션 밖 — 5초 시한
        self._stage("hello_returned")
        reached = verdict is not None and getattr(verdict, "verdict", None) == "ok"
        if not reached:  # mutcheck: m9-confirm-skips-reach-check
            with self._handover_lock:  # 겹친 확인이 이미 은퇴시켰으면 그 증명이 답이다(C1)
                again = self._retired_secret_locked(str(hid), self._row())
                if again is not None:  # mutcheck: win-unreached-confirm-no-handover
                    return {"state": ch.RETIRED, "retired_proof": again}
                with self.store.handover_tx() as tx:
                    cur = tx.row
                    if cur is None or cur.get("id") != hid or cur.get("state") != ch.SEALED:
                        raise _api_error(409, "no such handover", code=ch.CODE_NO_HANDOVER)
                    cur["target_unreachable"] = True
                    tx.put(cur)
            raise _api_error(
                409,
                "the old coordinator cannot reach the new one",
                code="handover_target_unreachable",
                to_url=to_url,
            )
        secret = self._retire(str(hid), via="confirm")
        return {"state": ch.RETIRED, "retired_proof": secret}

    def handover_abort(self, token: TokenInfo, body: Any) -> dict[str, Any]:
        """`POST /worker/handover/abort {id, code}` — 대상 러너의 되돌림(§4.3 9 · §4.5 9 ⑤)."""
        if not isinstance(body, dict):
            raise _api_error(400, "body must be a JSON object")
        self._target_row(token, body.get("id"))
        code = _clean_text(body.get("code") or "runner_aborted")
        self._stage("lock_wait:abort")
        with self._handover_lock:  # mutcheck: m9-abort-skips-handover-lock
            if read_marker(self.config.data_dir) is not None:
                raise _api_error(
                    409, "the handover already retired this coordinator", code="handover_retired"
                )
            row = self._row()
            if row is None or row.get("id") != body.get("id") or row.get("state") == ch.RETIRED:
                raise _api_error(409, "no such handover", code=ch.CODE_NO_HANDOVER)
            self._cancel(str(row["id"]), code=code)
        return {"state": None}

    # ── heartbeat ────────────────────────────────────────────────────────────

    def handover_heartbeat(
        self, token: TokenInfo, body: Any, answer: dict[str, Any], addr: str
    ) -> None:
        """heartbeat 응답에 `handover` 를 더하고 대상의 진행으로 리스를 잇는다(§4.3 3 · 6 · 8).
        교체가 없으면 응답은 그대로다(F82)."""
        row = self._row()
        if row is None or row.get("kind") != ch.KIND_HANDOVER:
            return
        state = row.get("state")
        if token.name != row.get("target_name"):  # mutcheck: m9-handover-not-target-only
            if state == ch.SEALED:
                answer["handover"] = {
                    "id": row.get("id"),
                    "state": ch.SEALED,
                    "to_url": row.get("to_url"),
                }
            return
        hb = body.get("handover") if isinstance(body, dict) else None
        hid = str(row["id"])
        if (
            isinstance(hb, dict)
            and hb.get("id") == hid
            and state in (ch.OFFERED, ch.COPYING, ch.DRAINING, ch.SEALED)
        ):
            now = self.now_fn()
            phase = hb.get("phase") if isinstance(hb.get("phase"), str) else None
            self._handover_progress = {
                "id": hid,
                "phase": phase,
                "done_bytes": _nonneg(hb.get("done_bytes")),
                "total_bytes": _nonneg(hb.get("total_bytes")),
            }
            with self.store.handover_tx() as tx:
                cur = tx.row
                if cur is not None and cur.get("id") == hid and cur.get("state") != ch.RETIRED:
                    new_lease = now.timestamp() + ch.LEASE_SECONDS
                    cur["lease_until"] = new_lease  # mutcheck: m9-lease-not-from-heartbeat
                    if cur.get("state") == ch.COPYING and phase == "copied":
                        self._begin_draining(tx, cur, now)
                        state = ch.DRAINING
                    else:
                        tx.put(cur)
            if state == ch.DRAINING:
                self._changed()
                self._try_seal(hid, now)
                row = self._row() or row
                state = row.get("state")
        out: dict[str, Any] = {
            "id": hid,
            "state": state,
            "role": "target",
            "seen_addr": addr,
        }
        if row.get("to_url"):
            out["to_url"] = row["to_url"]
        answer["handover"] = out

    # ── 대기 B ───────────────────────────────────────────────────────────────

    def handover_go_live(self, *, via: str) -> bool:
        """B 가 live 가 된다(§4.6) — ① 파일에 `live: true` ② 행 삭제 · 정지 복원 · `handover_done`
        ③ 옛 워커 서비스 내림 ④ 파일 삭제 · 응답기 · 레인. 어디서 끊겨도 같은 파일에서 이어 간다."""
        with self._handover_live_lock:
            data_dir = self.config.data_dir
            infile = read_in_file(data_dir)
            if infile is None:
                return False
            hid = infile.get("id")
            if infile.get("live") is not True:
                update_in_file(data_dir, live=True)  # ① — 이 뒤로 live 결정은 디스크에 있다
                infile = read_in_file(data_dir) or infile
            self._stage("live_marked")
            now = self.now_fn()
            with self.store.handover_tx() as tx:  # ②
                row = tx.row
                if row is not None and row.get("id") == hid and row.get("state") == ch.PENDING:
                    tx.put_paused_raw(row.get("prior_paused"))
                    tx.put_done({"id": hid, "from_url": infile.get("from_url"), "at": iso(now)})
                    # B 의 옛 원격 워커 행(HO28)
                    if row.get("target_name"):  # mutcheck: m9-live-keeps-old-worker-row
                        tx.forget_target_worker(str(row["target_name"]))
                    tx.clear()
            self._stage("live_row_cleared")
            # mutcheck: m9-live-resume-skips-old-worker
            finish_live_services(infile, self.log, worker_config_path(self.config))  # ③
            if infile.get("retired_main"):  # 다시 메인이 된 옛 메인 — 어느 live 길이든 거둔다
                drop_stale_revert(self.log)
            with contextlib.suppress(OSError):  # ④
                fsops.unlink(in_file_path(data_dir))
            self._changed()
            self._start_responder_after_live()
            self.log(f"handover {hid}: this server is the coordinator now ({via})")
            return True

    def _start_responder_after_live(self) -> None:
        from remote_ci_monitor.config import advertise_enabled

        if getattr(self, "responder", None) is not None or not advertise_enabled(
            self.config.server
        ):
            return
        host = socket.gethostname().split(".")[0] or "host"
        name = self.config.server.advertise_name or host
        try:
            self.responder = self._make_responder(name, host)  # type: ignore[attr-defined]
            self.responder.start()
        except Exception as e:  # noqa: BLE001 — 응답기가 못 떠도 서버는 메인이다
            self.log(f"handover: discovery did not start ({type(e).__name__})")

    def tick_pending(self, now: datetime | None = None) -> None:
        """대기 B 가 1초마다 `handover-in.json` 을 본다(§4.6 (a)) — 증명이 맞으면 live."""
        row = self._row()
        if row is None or row.get("state") != ch.PENDING:
            return
        infile = read_in_file(self.config.data_dir)
        if infile is None:
            return
        if infile.get("live") is True:
            self.handover_go_live(via="resume")
            return
        proof = infile.get("retired_proof")
        if proof is None:
            return
        proof_ok = ch.retired_proof_ok(proof, str(row.get("retire_hash")))
        if proof_ok:  # mutcheck: m9-pending-ignores-proof-hash
            self.handover_go_live(via="retired_proof")
        elif not self._handover_proof_logged:
            self._handover_proof_logged = True
            self.log(f"handover {row.get('id')}: retired_proof does not match — still waiting")

    def start_handover_watch(self) -> None:
        threading.Thread(target=self._pending_loop, name="rcm-handover-watch", daemon=True).start()

    def _pending_loop(self) -> None:
        while not self.stop.wait(1.0):
            try:
                self.tick_pending()
            except Exception as e:  # noqa: BLE001
                self.record_error(f"handover watch: {type(e).__name__}")  # type: ignore[attr-defined]
            if not self.handover_pending():
                return

    # ── 다시 켠 A ────────────────────────────────────────────────────────────

    def handover_recover(self) -> None:
        """`App.start` 앞머리 — 봉인 ②~④ 사이에 꺼졌으면 취소한다(A-2). 그 밖은 행이 DB 에 있으므로
        그대로 이어 간다(A-1)."""
        if self.handover_startup is None:
            self.handover_startup = startup_check(self.store, self.config, self.log)
        row = self._row()
        if row is None or row.get("kind") != ch.KIND_HANDOVER:
            return
        hid = str(row.get("id"))  # mutcheck: m9-restart-loses-state
        folder = handover_dir(self.config.data_dir, hid)
        has_worker_file = (folder / SELF_WORKER_FILE).exists()
        interrupted = not has_worker_file  # mutcheck: m9-seal-copy-incomplete-kept
        if row.get("state") == ch.SEALED and not row.get("db_served_at") and interrupted:
            self.log(f"handover {hid}: sealing was interrupted — cancelled")
            self._cancel(hid, code="seal_interrupted")


def _nonneg(v: Any) -> int:
    return int(v) if isinstance(v, int) and not isinstance(v, bool) and v >= 0 else 0


# ── Handler 에 섞이는 부분 ──────────────────────────────────────────────────────


class HandoverHandlerMixin:
    """`/api/handover*` 와 `/worker/handover/*` 의 HTTP 층 — 인증 → 메서드 → 본문 차례다."""

    app: Any

    def _handover_api_route(self, method: str, path: str, query: dict[str, list[str]]) -> None:
        h: Any = self
        if path == "/api/handover":
            if method not in ("GET", "POST", "DELETE"):
                raise _api_error(405, "method not allowed; use GET, POST or DELETE")
            t = h.app.require_admin(h._token())  # mutcheck: m9-handover-admin-check-skipped
            if method == "GET":
                h._send_json(200, h.app.handover_get())
            elif method == "POST":
                h._send_json(200, h.app.handover_offer(t, h._json_body()))
            else:
                h._send_json(200, h.app.handover_delete((query.get("id") or [None])[0]))
            return
        routes = {
            "/api/handover/targets": "GET",
            "/api/handover/start": "POST",
            "/api/handover/live": "POST",
        }
        if path not in routes:
            raise _api_error(404, "not found")
        h._only(method, routes[path])
        h.app.require_admin(h._token())
        if path == "/api/handover/targets":
            h._send_json(200, h.app.handover_targets())
        elif path == "/api/handover/start":
            h._send_json(200, h.app.handover_start(h._json_body()))
        else:
            h._send_json(200, h.app.handover_live_route(h._json_body()))

    def _handover_worker_route(self, method: str, path: str, query: dict[str, list[str]]) -> None:
        h: Any = self
        t = h.app.require_worker_token(h._token())
        name = path[len("/worker/handover/") :]
        qid = (query.get("id") or [None])[0]
        if name in ("plan", "files", "file", "sum", "db", "boxes"):
            h._only(method, "GET")
            if name == "plan":
                h._send_json(200, h.app.handover_plan(t, qid))
            elif name == "files":
                h._send_json(200, h.app.handover_files(t, qid, (query.get("phase") or ["copy"])[0]))
            elif name == "file":
                self._handover_send_file(t, qid, (query.get("path") or [None])[0])
            elif name == "sum":
                h._send_json(200, h.app.handover_sum(t, qid, (query.get("path") or [None])[0]))
            elif name == "db":
                db_path, sha = h.app.handover_db(t, qid)
                self._handover_stream(db_path, sha)
            else:
                h._send_json(200, h.app.handover_boxes(t, qid))
            return
        if name in ("answer", "confirm", "abort"):
            h._only(method, "POST")
            body = h._json_body()
            if name == "answer":
                h._send_json(200, h.app.handover_answer(t, body))
            elif name == "confirm":
                h._send_json(200, h.app.handover_confirm(t, body))
            else:
                h._send_json(200, h.app.handover_abort(t, body))
            return
        raise _api_error(404, "not found")

    def _handover_send_file(self, token: Any, hid: Any, rel: Any) -> None:
        h: Any = self
        full = h.app.handover_file(token, hid, rel)
        sha = self._handover_stream(full, None)
        if sha is not None:
            h.app.note_file_sum(str(hid), str(rel), full, sha)

    def _handover_stream(self, path: Path, known_sha: str | None) -> str | None:
        """파일 하나를 보내며 sha256 을 재서 돌려준다(`known_sha` 가 있으면 헤더에도 싣는다)."""
        h: Any = self
        size = path.stat().st_size
        h.send_response(200)
        h.send_header("Content-Type", "application/octet-stream")
        h.send_header("Content-Length", str(size))
        h.send_header("Cache-Control", "no-store")
        if known_sha is not None:
            h.send_header("X-RCM-Sha256", known_sha)
        h.end_headers()
        if h.command == "HEAD":
            return None
        digest = hashlib.sha256()
        sent = 0
        with path.open("rb") as fh:
            while sent < size:
                chunk = fh.read(min(CHUNK, size - sent))
                if not chunk:
                    break
                h.wfile.write(chunk)
                digest.update(chunk)
                sent += len(chunk)
        return digest.hexdigest() if sent == size else None


__all__ = ["HandoverMixin", "HandoverHandlerMixin", "HandoverStartupError", "Crash"]
_ = (time,)  # `time` 은 시험이 단조 시계를 바꿔 끼울 때 쓰는 자리다
