"""원격 워커의 파일 캐시(M11 PR2, `docs/m11-workplan.md` §4.7).

워커는 잡의 manifest 를 받고 자기 캐시에 없는 파일(blob)만 서버에서 받는다. 캐시는
`<data_dir>/tree-cache/aa/<sha256>` 이고 표는 없다 — 파일이 정본이다(폴더 이름 `tree-cache` 는
계약이다: M10 의 치우기가 이 이름을 지운다). 같은 곳 · 같은 모양 · 같은 검증 · 같은 바닥 · 같은
권한을 Rust 워커(PR4)도 쓰므로 순수 규칙(`usable_limit` · `chunked` · `eviction_plan` ·
`idle_plan` · `stale_parts` · `manifest_verdict`)은 공용 벡터
`tests/vectors/worker/tree_cache.json` 이 잠근다.

서버가 보낸 것은 모두 믿지 않는다. manifest 는 서버와 같은 `validate_manifest` 로 다시 검증하고
(경로 · 중복 · 파일이면서 디렉터리 · 링크 target), 링크 사슬이 워크스페이스 밖으로 나가는지는 만들기
전에 가상으로, 만든 뒤에 실제 경로로 한 번 더 본다. tar 멤버는 이름이 sha256 이고 크기가 manifest 가
말한 크기이며 내용의 sha256 이 이름과 같을 때만 캐시에 들인다. 캐시에서 워크스페이스로 복사할 때도
sha256 을 다시 본다. 어긋나면 `CacheFallback` 이고 워커는 워크스페이스를 지우고 지금의 `GET …/tree`
로 전체를 받는다 — 잡은 캐시 때문에 실패하지 않는다. 503(서버의 전송 자리가 찼다)은 0.5 · 1 · 2초 뒤
다시 묻고 그래도 안 되면 같은 되돌아가기다. 끊김(`ClientError` 상태 0)만은 되돌아가지 않고 그대로
올라간다(결정 259 — 서버와 끊긴 잡은 `lost`).
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import os
import posixpath
import re
import shutil
import stat
import tarfile
import threading
import time
import zlib
from collections.abc import Callable, Iterable, Sequence
from pathlib import Path
from typing import Any, BinaryIO

from remote_ci_monitor import fsops, winapi, winfiles
from remote_ci_monitor.client import ClientError
from remote_ci_monitor.config import TREE_CACHE_MIN_BYTES
from remote_ci_monitor.core.manifest import (
    Manifest,
    ManifestError,
    assemble_plan,
    validate_manifest,
)

#: 워커 데이터 폴더 아래 캐시 폴더의 이름 — 계약이다(§4.8)
TREE_CACHE_DIR = "tree-cache"
TREE_CACHE_DEFAULT_BYTES = 4 * 1024**3
TREE_CACHE_MIN_FREE_BYTES = 10 * 1024**3  # 서버의 `min_free_bytes` 기본값과 같다(F52)
TREE_CACHE_MAX_IDLE_DAYS = 7
TREE_CACHE_PART_MAX_AGE_SECONDS = 3600
TREE_CACHE_SHRINK_TO = 0.9
#: 서버 · Python 워커 · Rust 워커가 같은 값을 쓴다(공용 벡터 `chunks`)
WORKER_BLOBS_PER_REQUEST = 512
#: 폴더 0700, 파일 0600 — 같은 머신의 다른 사용자가 소스를 읽지 못하게
FILE_MODE = 0o600
DIR_MODE = 0o700
#: 링크 사슬을 따라가는 횟수의 상한 — 넘으면 고리나 밖으로 나가는 사슬로 본다
MAX_LINK_STEPS = 40
#: 서버의 전송 자리가 차서 503 일 때 같은 요청을 다시 하기까지 기다리는 초(다 합쳐 3.5초)
BUSY_RETRY_SECONDS = (0.5, 1.0, 2.0)
_CHUNK = 65536
_SHA_RE = re.compile(r"[0-9a-f]{64}")
_NOFOLLOW = getattr(os, "O_NOFOLLOW", 0)
# Windows 에는 둘 다 없고 바이트 그대로 열려면 `O_BINARY` 가 있어야 한다. POSIX 에서는 0 이다
_NONBLOCK = getattr(os, "O_NONBLOCK", 0)
_BINARY = getattr(os, "O_BINARY", 0)


class CacheFallback(Exception):
    """캐시 길을 버리고 `GET …/tree` 로 되돌아간다. `reason` 은 워커 로그에 한 줄로 남긴다."""

    def __init__(self, reason: str) -> None:
        super().__init__(reason)
        self.reason = reason


# ── 순수 규칙(공용 벡터) ──────────────────────────────────────────────────────


def blob_relpath(sha: str) -> str:
    """캐시 안의 상대 경로 `aa/<sha256>`."""
    return f"{sha[:2]}/{sha}"


def usable_limit(max_bytes: int, cache_bytes: int, free_bytes: int) -> tuple[str, int]:
    """이 잡에서 쓸 한도. `("cache" | "skip", 한도)` — 한도는 0 이상으로 자른 값이고, 64 MiB 보다
    작으면 `skip`(캐시 길을 건너뛰고 `GET …/tree`, 그래도 이 한도까지 캐시를 줄인다)."""
    raw = min(max_bytes, cache_bytes + free_bytes - TREE_CACHE_MIN_FREE_BYTES)
    mode = "cache" if raw >= TREE_CACHE_MIN_BYTES else "skip"
    return mode, max(0, raw)


def chunked(hashes: Sequence[str], size: int = WORKER_BLOBS_PER_REQUEST) -> list[list[str]]:
    """해시를 한 요청에 512개까지로 나눈다. 순서를 지킨다."""
    return [list(hashes[i : i + size]) for i in range(0, len(hashes), size)]


def eviction_plan(entries: Iterable[tuple[str, int, float]], limit: int) -> list[str]:
    """합계가 한도를 넘으면 mtime 이 오래된 것부터(같으면 이름 순) 한도의 90% 이하가 될 때까지 지울
    이름. 한도 안이면 비어 있다. 항목은 (이름, 크기, mtime)."""
    rows = list(entries)
    total = sum(size for _name, size, _mtime in rows)
    if total <= limit:
        return []
    target = int(limit * TREE_CACHE_SHRINK_TO)
    out: list[str] = []
    oldest_first = sorted(rows, key=lambda e: (e[2], e[0]))
    for name, size, _mtime in oldest_first:
        if total <= target:
            break
        out.append(name)
        total -= size
    return out


def idle_plan(entries: Iterable[tuple[str, float]], now: float) -> list[str]:
    """mtime 이 7일보다 오래된(엄격히) 이름. 오래된 순."""
    limit = TREE_CACHE_MAX_IDLE_DAYS * 86400
    idle = [(mtime, name) for name, mtime in entries if now - mtime > limit]
    return [name for _mtime, name in sorted(idle)]


def stale_parts(entries: Iterable[tuple[str, float]], now: float) -> list[str]:
    """mtime 이 1시간보다 오래된(엄격히) `.part`. 다른 프로세스가 지금 쓰는 것은 남긴다."""
    old = [
        (mtime, name) for name, mtime in entries if now - mtime > TREE_CACHE_PART_MAX_AGE_SECONDS
    ]
    return [name for _mtime, name in sorted(old)]


def links_escape(manifest: Manifest) -> bool:
    """링크 사슬이 워크스페이스 밖으로 나가는가 — 가상 판정(디스크를 보지 않는다).

    `d/l -> ..` 다음의 `e -> d/l/..` 는 글자로는 안이지만 링크를 따라가면 밖이다(F41). 고리와 너무
    긴 사슬(`MAX_LINK_STEPS`)도 밖으로 본다."""
    links = {link.path: link.target for link in manifest.links}
    return any(_escapes(links, path, target) for path, target in links.items())


def _escapes(links: dict[str, str], path: str, target: str) -> bool:
    here = path.split("/")[:-1]  # 링크가 사는 디렉터리
    rest = target.split("/")
    steps = 0
    while rest:
        part = rest.pop(0)
        if part in ("", "."):
            continue
        if part == "..":
            if not here:
                return True
            here.pop()
            continue
        here.append(part)
        hop = links.get("/".join(here))
        if hop is not None:
            steps += 1
            if steps > MAX_LINK_STEPS:
                return True
            here.pop()  # 링크 자리를 그 target 으로 바꿔 이어서 푼다
            rest = hop.split("/") + rest
    return False


def checked_manifest(doc: Any) -> Manifest:
    """서버가 준 manifest 를 믿지 않고 다시 검증한다. 틀리면 `CacheFallback`."""
    manifest = _validated(doc)
    if links_escape(manifest):
        raise CacheFallback("a link points outside the workspace")
    for link in manifest.links:
        # tar 길(`tarfile` 데이터 필터)은 `./a/f` · `a/b/` · `a/b/../f` 를 정리해서 쓴다. 캐시 길이
        # 글자를 그대로 두면 같은 잡이 길에 따라 다른 나무를 보므로, 정리되지 않은 링크가 하나라도
        # 있으면 지금까지 하던 대로 tar 로 간다
        if posixpath.normpath(link.target) != link.target:
            raise CacheFallback("a link target is not in normal form")
    return manifest


def _validated(doc: Any) -> Manifest:
    try:
        return validate_manifest(doc, max_bytes=1 << 62)
    except ManifestError as e:
        raise CacheFallback(f"manifest refused ({e})") from None


def manifest_verdict(doc: Any) -> str:
    """공용 벡터의 판정: `ok`(캐시 길) 또는 `fallback`(되돌아가기)."""
    try:
        checked_manifest(doc)
    except CacheFallback:
        return "fallback"
    return "ok"


# ── 캐시 ─────────────────────────────────────────────────────────────────────


def _is_blob_name(shard: str, name: str) -> bool:
    return bool(_SHA_RE.fullmatch(name)) and name.startswith(shard)


class TreeCache:
    """`<data_dir>/tree-cache/` 하나. 같은 프로세스의 레인끼리는 잠금 하나로 지우기와 이름 바꾸기가
    겹치지 않게 하고, 다른 프로세스와는 잠그지 않는다(F44 — 열린 파일은 지워져도 연 쪽이 끝까지
    읽고, 열기 전에 사라지면 `ENOENT` 라서 되돌아간다).

    `now` · `disk_free` · `hook` 은 시험이 주입한다. `hook(event, sha)` 의 event 는 `missing`(캐시에
    없어 받으려는 blob) · `write`(캐시에 쓰기 시작) · `part_written`(다 써서 검증했고 이름을 바꾸기
    직전) · `copy`(캐시에서 복사하려고 열기 직전)다."""

    def __init__(
        self,
        data_dir: Path | str,
        max_bytes: int,
        *,
        now: Callable[[], float] = time.time,
        disk_free: Callable[[], int] | None = None,
        hook: Callable[[str, str], None] | None = None,
        wait: Callable[[float], None] = time.sleep,
    ) -> None:
        self._wait = wait
        self.data_dir = Path(data_dir)
        self.root = self.data_dir / TREE_CACHE_DIR
        self.max_bytes = int(max_bytes)
        self._now = now
        self._disk_free = disk_free
        self._hook = hook
        self._lock = threading.Lock()

    # ── 자리 ──

    def blob_path(self, sha: str) -> Path:
        return self.root / blob_relpath(sha)

    def _free(self) -> int:
        if self._disk_free is not None:
            return int(self._disk_free())
        return shutil.disk_usage(self.data_dir).free

    def _note(self, event: str, sha: str = "") -> None:
        if self._hook is not None:
            self._hook(event, sha)

    def _private_dir(self, path: Path) -> None:
        """0700 인 폴더를 만든다(이미 있으면 모드만 맞춘다). 파일이 있으면 OSError.

        Windows 는 모드가 아니라 접근 목록이다: 나 · SYSTEM · Administrators 만 적힌 폴더로 만들고,
        이미 있는 폴더가 남에게 열려 있으면 고치지 않고 쓰지 않는다(이유 한 줄, F18 · WM21)."""
        if winapi.IS_WINDOWS:
            self._private_dir_windows(path)
            return
        if path.is_symlink():
            # 링크를 따라가 다른 폴더의 권한을 바꾸지 않는다(캐시는 이 폴더 자신이어야 한다)
            raise CacheFallback("the cache folder is a link")
        try:
            path.mkdir(mode=DIR_MODE)
        except FileExistsError:
            if not path.is_dir():
                raise
        if (path.stat().st_mode & 0o777) != DIR_MODE:
            os.chmod(path, DIR_MODE)

    @staticmethod
    def _private_dir_windows(path: Path) -> None:
        if os.path.lexists(path) and winfiles.is_reparse(path):
            raise CacheFallback("the cache folder is a link")
        try:
            winfiles.make_private_folder(path)
        except FileExistsError:
            if not path.is_dir():
                raise
            problem = winfiles.private_problem(path)
            if problem is not None:
                raise CacheFallback(f"the cache folder is not private ({problem})") from None

    def _scan(self) -> tuple[list[tuple[str, int, float]], list[tuple[str, float]]]:
        """(blob 의 (이름, 크기, mtime), `.part` 의 (상대 경로, mtime)). 폴더가 없으면 비었다."""
        blobs: list[tuple[str, int, float]] = []
        parts: list[tuple[str, float]] = []
        try:
            shards = list(os.scandir(self.root))
        except FileNotFoundError:
            return blobs, parts
        for shard in shards:
            if not shard.is_dir(follow_symlinks=False):
                continue
            try:
                entries = list(os.scandir(shard.path))
            except FileNotFoundError:
                continue
            for entry in entries:
                try:
                    if not entry.is_file(follow_symlinks=False):
                        continue
                    st = entry.stat(follow_symlinks=False)
                except FileNotFoundError:
                    continue  # 다른 레인이 방금 지웠다
                if entry.name.endswith(".part"):
                    parts.append((f"{shard.name}/{entry.name}", st.st_mtime))
                elif _is_blob_name(shard.name, entry.name):
                    blobs.append((entry.name, st.st_size, st.st_mtime))
        return blobs, parts

    def _unlink_blob(self, sha: str) -> None:
        self._shard_not_link(sha)
        self._clear(self.blob_path(sha))

    def _shard_not_link(self, sha: str) -> None:
        """`tree-cache/aa` 가 링크(또는 폴더가 아닌 것)면 따라가지 않는다 — 링크 너머의 파일이
        blob 으로 읽히거나 지워지지 않게 되돌아간다. 아직 없으면 괜찮다(쓸 때 만든다)."""
        try:
            mode = os.lstat(self.root / sha[:2]).st_mode
        except FileNotFoundError:
            return
        if not stat.S_ISDIR(mode):
            raise CacheFallback("a cache shard folder is a link")

    @staticmethod
    def _clear(path: Path) -> None:
        """그 자리에 있는 것을 치운다 — 폴더면 통째로(링크는 따라가지 않는다). 없으면 그대로."""
        if path.is_dir() and not path.is_symlink():
            fsops.rmtree(path)
        else:
            fsops.unlink(path, missing_ok=True)

    def _present(self, sha: str) -> bool:
        """그 blob 이 보통 파일로 있나. 있는 것이 FIFO · 링크 · 폴더 · 장치면 치우고 없다고 답한다 —
        캐시 폴더에 쓸 수 있는 누구(잡 자신 포함)든 자리를 막아 레인을 세울 수 없게."""
        self._shard_not_link(sha)
        path = self.blob_path(sha)
        try:
            mode = os.lstat(path).st_mode
        except FileNotFoundError:
            return False
        if stat.S_ISREG(mode):
            return True
        self._clear(path)
        return False

    def _retry_busy(self, call: Callable[[], Any]) -> Any:
        """503(서버의 전송 자리가 찼다)이면 짧게 기다렸다 같은 요청을 다시 한다. 끝내 안 되면 그
        503 을 올리고, 부르는 쪽이 `GET …/tree` 로 간다."""
        for delay in (*BUSY_RETRY_SECONDS, None):
            try:
                return call()
            except ClientError as e:
                if e.status != 503 or delay is None:
                    raise
                self._wait(delay)

    # ── 시작 · 한도 ──

    def startup(self) -> None:
        """워커가 시작할 때: 1시간보다 오래된 `.part` 와 7일 넘게 안 쓴 blob 을 지운다."""
        try:
            with self._lock:
                blobs, parts = self._scan()
                now = self._now()
                for rel in stale_parts(parts, now):
                    fsops.unlink(self.root / rel, missing_ok=True)
                for sha in idle_plan([(n, m) for n, _s, m in blobs], now):
                    self._unlink_blob(sha)
        except (OSError, CacheFallback):
            return  # 치우지 못해도 워커는 뜬다

    def plan(self) -> int | None:
        """이 잡에서 쓸 한도. 캐시 길을 쓰면 그 한도, 건너뛰면 None(캐시는 그 한도까지 줄여 둔다).

        캐시 폴더나 디스크 여유를 읽지 못하면 None 이다 — 모르면 캐시를 쓰지 않는다."""
        try:
            blobs, _parts = self._scan()
            free = self._free()
        except OSError:
            return None
        mode, limit = usable_limit(self.max_bytes, sum(s for _n, s, _m in blobs), free)
        if mode == "skip":
            self.settle(limit)
            return None
        return limit

    def settle(self, limit: int) -> None:
        """자재화가 끝날 때마다: 7일 넘게 안 쓴 blob 을 지우고 합계가 `limit` 을 넘으면 오래된
        것부터 `limit` 의 90% 로 줄인다. 지우지 못해도 잡은 그대로다."""
        try:
            with self._lock:
                blobs, _parts = self._scan()
                idle = set(idle_plan([(n, m) for n, _s, m in blobs], self._now()))
                for sha in idle:
                    self._unlink_blob(sha)
                keep = [e for e in blobs if e[0] not in idle]
                for sha in eviction_plan(keep, limit):
                    self._unlink_blob(sha)
        except (OSError, CacheFallback):
            return

    # ── 자재화 ──

    def materialize(self, client: Any, job_id: int, workspace: Path, limit: int) -> None:
        """manifest → 검증 → 모자란 blob 받기 → 워크스페이스 만들기. 되돌아가야 하면 워크스페이스를
        지우고 `CacheFallback`(503 도 다시 물은 뒤에 이것이다). 끊김(상태 0)은 `ClientError` 그대로
        올린다. 끝나면(실패해도) 한도를 본다."""
        try:
            self._materialize(client, job_id, workspace, limit)
        except BaseException as e:
            fsops.rmtree(workspace, ignore_errors=True)
            if isinstance(e, CacheFallback):
                raise
            if isinstance(e, ClientError):
                if e.status == 0:  # 끊김은 되돌아가기보다 먼저 본다(lost, 결정 259)
                    raise
                # 503 은 이 두 길의 전송 자리가 찼다는 뜻이다 — 짧게 다시 물은 뒤에도 안 풀리면 tar
                raise CacheFallback(f"the server answered {e.status}") from None
            if isinstance(e, OSError):
                name = errno.errorcode.get(e.errno or 0, type(e).__name__)
                raise CacheFallback(f"{name} in the cache path") from None
            raise
        finally:
            self.settle(limit)

    def _materialize(self, client: Any, job_id: int, workspace: Path, limit: int) -> None:
        manifest = checked_manifest(self._retry_busy(lambda: client.manifest(job_id)))
        declared: dict[str, int] = {}
        for f in manifest.files:
            if declared.setdefault(f.sha256, f.size) != f.size:
                raise CacheFallback("the manifest gives two sizes for one blob")
        self.data_dir.mkdir(parents=True, exist_ok=True)
        self._private_dir(self.root)
        missing = []
        for sha in sorted(declared):
            if not self._present(sha):
                self._note("missing", sha)
                missing.append(sha)
        if sum(declared[sha] for sha in missing) > limit:
            # 서버가 말한 크기를 믿지 않는다 — 쓸 한도(바닥을 뺀 값)보다 많이 쓰게 하지 않는다
            raise CacheFallback("the missing blobs do not fit in the usable cache limit")
        for part in chunked(missing):
            self._fetch(client, job_id, part, declared)
        self._assemble(client, job_id, manifest, workspace, declared)

    def _fetch(self, client: Any, job_id: int, hashes: list[str], declared: dict[str, int]) -> None:
        """`POST …/blobs` 한 번. 멤버는 이름이 요청한 해시이고 크기가 manifest 의 크기여야 한다."""
        want = set(hashes)
        got: set[str] = set()
        # 서버가 말한 `Content-Length` 도 믿지 않는다 — manifest 가 말한 내용 크기의 두 배에
        # 멤버마다 머리와 끝 블록의 몫을 더한 값까지만 읽는다(압축으로 줄어들 뿐 늘지 않는다)
        bound = 2 * sum(declared[h] for h in hashes) + 2048 * len(hashes) + 65536
        with contextlib.ExitStack() as stack:
            stream = self._retry_busy(
                lambda: stack.enter_context(client.blobs(job_id, hashes, max_bytes=bound))
            )
            try:
                with tarfile.open(fileobj=stream, mode="r|gz") as tf:
                    for member in tf:
                        name = member.name
                        if not member.isreg() or name not in want or name in got:
                            raise CacheFallback("the answer holds a member that was not asked for")
                        if member.size != declared[name]:
                            raise CacheFallback("a blob is not the size the manifest says")
                        src = tf.extractfile(member)
                        if src is None:
                            raise CacheFallback("a blob member cannot be read")
                        self._store(name, src, member.size)
                        got.add(name)
            except (tarfile.TarError, EOFError, zlib.error) as e:
                raise CacheFallback(
                    f"the blob answer is not a readable archive ({type(e).__name__})"
                ) from None
        if got != want:
            raise CacheFallback("the answer leaves out a blob that was asked for")

    def _store(self, sha: str, src: BinaryIO, size: int) -> None:
        """한 blob 을 `.part` 에 쓰면서 sha256 을 계산해 맞으면 이름을 바꾼다. 다르면 버린다."""
        self._note("write", sha)
        dest = self.blob_path(sha)
        self._private_dir(dest.parent)
        part_name = f".{sha}.{os.getpid()}.{threading.get_ident()}.part"  # 쓰는 쪽마다 다르다
        part = dest.parent / part_name
        if winapi.IS_WINDOWS:
            fd = winfiles.create_private(part)  # 첫 바이트 전부터 나 · SYSTEM · Administrators 만
        else:
            fd = os.open(part, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW, FILE_MODE)
        try:
            if not winapi.IS_WINDOWS:
                os.fchmod(fd, FILE_MODE)
            digest = hashlib.sha256()
            written = 0
            with os.fdopen(fd, "wb") as out:
                while chunk := src.read(_CHUNK):
                    written += len(chunk)
                    if written > size:
                        raise CacheFallback("a blob is longer than the manifest says")
                    digest.update(chunk)
                    out.write(chunk)
            intact = written == size and digest.hexdigest() == sha
            if not intact:
                raise CacheFallback("a blob's content is not its hash")
            self._note("part_written", sha)
            with self._lock:
                if self._present(sha):
                    fsops.unlink(part, missing_ok=True)  # 다른 레인이 먼저 놓았다 — 내용은 같다
                else:
                    fsops.replace(part, dest)  # 보통 파일이 아닌 것이 있었다면 `_present` 가 치웠다
        except BaseException:
            fsops.unlink(part, missing_ok=True)
            raise

    def _assemble(
        self,
        client: Any,
        job_id: int,
        manifest: Manifest,
        workspace: Path,
        declared: dict[str, int],
    ) -> None:
        """`assemble_plan` 의 순서로: 디렉터리, 파일(캐시에서 복사하며 sha256), 링크. 하드링크는
        쓰지 않는다 — 잡이 파일을 고치면 캐시가 깨진다."""
        if winapi.IS_WINDOWS and manifest.links:
            # Windows 의 링크는 파일용과 폴더용이 다르고 만들 권한이 계정마다 다르다 — 캐시 길로
            # 만들지 않는다. 링크를 만드는 규칙은 전체 tar 길(`materialize`)이 한 곳에 있다(WM22)
            raise CacheFallback(
                f"the snapshot has symbolic links ({manifest.links[0].path}) — "
                "Windows unpacks them from the whole tar"
            )
        if workspace.exists():
            fsops.rmtree(workspace)
        workspace.mkdir(parents=True)
        for op in assemble_plan(manifest):
            target = workspace / op.path
            if op.kind == "mkdir":
                target.mkdir(exist_ok=True)
            elif op.kind == "copy":
                self._copy(client, job_id, op.sha256 or "", op.mode or 0o644, target, declared)
            else:
                os.symlink(op.target or "", target)
        self.check_links_on_disk(workspace, [(link.path, link.target) for link in manifest.links])

    def _copy(
        self,
        client: Any,
        job_id: int,
        sha: str,
        mode: int,
        target: Path,
        declared: dict[str, int],
    ) -> None:
        """캐시에서 워크스페이스로 복사하며 sha256 을 다시 본다. 다르면 그 blob 을 지우고 한 번만
        다시 받는다(둘째도 다르면 되돌아간다)."""
        for attempt in (1, 2):
            self._note("copy", sha)
            if self._copy_checked(sha, mode, target, declared[sha]):
                return
            fsops.unlink(target, missing_ok=True)
            self._unlink_blob(sha)
            if attempt == 2:
                raise CacheFallback("a cached blob keeps failing its hash")
            self._fetch(client, job_id, [sha], declared)

    def _copy_checked(self, sha: str, mode: int, target: Path, size: int) -> bool:
        src = self.blob_path(sha)
        digest = hashlib.sha256()
        copied = 0
        # O_NONBLOCK: 그 자리가 FIFO 로 바뀌었어도 열기에서 막히지 않는다. 보통 파일이 아니면 지우고
        # 한 번 다시 받는다
        if winapi.IS_WINDOWS and winfiles.is_reparse(src):
            return False  # 링크 · 정션이 blob 자리에 있다 — 따라가지 않고 지우고 다시 받는다
        flags = os.O_RDONLY | _NONBLOCK | _NOFOLLOW | _BINARY
        with os.fdopen(os.open(src, flags), "rb") as fin:
            if not stat.S_ISREG(os.fstat(fin.fileno()).st_mode):
                return False
            fd = os.open(target, os.O_WRONLY | os.O_CREAT | os.O_EXCL | _NOFOLLOW | _BINARY, 0o600)
            with os.fdopen(fd, "wb") as out:
                while chunk := fin.read(_CHUNK):
                    copied += len(chunk)
                    if copied > size:
                        return False  # 매니페스트가 말한 것보다 길다
                    digest.update(chunk)
                    out.write(chunk)
        intact = copied == size and digest.hexdigest() == sha
        if not intact:
            return False
        os.chmod(target, mode)
        now = self._now()
        os.utime(src, (now, now))  # 쓴 blob 은 늦게 지워진다
        return True

    def check_links_on_disk(self, workspace: Path, links: Iterable[tuple[str, str]]) -> None:
        """만든 링크마다 실제 경로(`realpath`)가 워크스페이스 안인지 본다. 밖이면 되돌아간다."""
        root = os.path.realpath(workspace)
        for path, _target in links:
            real = os.path.realpath(workspace / path)
            if real != root and not real.startswith(root + os.sep):
                raise CacheFallback("a link leaves the workspace")
