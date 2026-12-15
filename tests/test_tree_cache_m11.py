"""M11 PR2 — 원격 워커의 파일 캐시(`docs/m11-workplan.md` §4.7). 서버 없이 가짜 클라이언트로 돈다.

캐시는 `<data_dir>/tree-cache/aa/<sha256>` 이고 파일이 정본이다. 서버가 보낸 manifest · tar 멤버 ·
캐시 파일은 모두 믿지 않는다 — 경로 · 크기 · 해시를 다시 보고, 어긋나면 지금의 `GET …/tree` 로
되돌아간다(캐시 때문에 실패하는 잡은 없다).

- SH25 비트 하나 바뀐 캐시 blob · SH47 한도 지우기 순서 · SH48 쓰기 OSError · SH50 캐시 끔
- SH51 받은 멤버의 이름과 내용이 다름 · SH66 잘못된 manifest 여섯(벡터)
- SH67 같은 blob 을 쓰는 두 레인
- SH68 복사 OSError · SH69 오래된 `.part` · SH77 권한 0700/0600 · 7일 지우기 · SH78 디스크 바닥
- 공용 벡터 `tests/vectors/worker/tree_cache.json`(Rust 가 PR4 에서 같은 답을 내야 한다)
"""

from __future__ import annotations

import contextlib
import errno
import hashlib
import io
import json
import os
import stat
import tarfile
import threading
import time
import unicodedata
from collections.abc import Callable, Iterator
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

from remote_ci_monitor import tree_cache as tc
from remote_ci_monitor import worker_launch
from remote_ci_monitor.client import ClientError
from remote_ci_monitor.config import ConfigError, WorkerConfig, load_worker_config
from remote_ci_monitor.materialize import MaterializeError
from remote_ci_monitor.remote_worker import RemoteWorker
from test_server import make_tar
from test_server_m5 import blob_tar, manifest_of

ROOT = Path(__file__).resolve().parents[1]
VECTOR = ROOT / "tests" / "vectors" / "worker" / "tree_cache.json"
GiB = 1024**3
MiB = 1024**2
DAY = 86400.0
PLENTY = 100 * GiB

FILES: dict[str, bytes] = {
    "README.md": b"hello from the tree\n",
    "src/main.py": b"print('main')\n",
    "bin/run.sh": b"#!/bin/sh\necho run\n",
}
LINKS = {"latest": "src/main.py"}


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


class FakeTreeClient:
    """워커가 서버에 하는 말(manifest · blobs · tree)을 적는 가짜. 서버 규칙은 다른 시험의 몫."""

    def __init__(self, files: dict[str, bytes] = FILES, links: dict[str, str] | None = LINKS):
        self.files = dict(files)
        self.manifest_doc: Any = manifest_of(self.files, links, exec_paths=("bin/run.sh",))
        self.by_sha = {sha(d): d for d in self.files.values()}
        self.serve: dict[str, bytes] = {}  # 이 해시를 일부러 다른 내용으로 내보낸다
        self.calls: list[tuple[Any, ...]] = []
        self.blobs_error: ClientError | None = None
        #: 앞의 이만큼의 요청에는 503(서버의 전송 자리가 찼다)으로 답한다
        self.manifest_busy = 0
        self.blobs_busy = 0
        self.tar = make_tar(self.files)
        self._lock = threading.Lock()

    def note(self, *call: Any) -> None:
        with self._lock:
            self.calls.append(call)

    def kinds(self) -> list[str]:
        return [str(c[0]) for c in self.calls]

    def requested(self) -> list[list[str]]:
        return [list(c[1]) for c in self.calls if c[0] == "blobs"]

    def manifest(self, job_id: int) -> Any:
        self.note("manifest", job_id)
        if self.manifest_busy > 0:
            self.manifest_busy -= 1
            raise ClientError(503, "too many concurrent blob transfers")
        return self.manifest_doc

    @contextlib.contextmanager
    def blobs(
        self, job_id: int, hashes: list[str], *, max_bytes: int | None = None
    ) -> Iterator[io.BytesIO]:
        self.note("blobs", list(hashes))
        if self.blobs_busy > 0:
            self.blobs_busy -= 1
            raise ClientError(503, "too many concurrent blob transfers")
        if self.blobs_error is not None:
            raise self.blobs_error
        members = {h: self.serve.get(h, self.by_sha.get(h, b"")) for h in hashes}
        yield io.BytesIO(blob_tar(members))

    def download_tree(self, job_id: int, dest: Path) -> int:
        self.note("download_tree", job_id)
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(self.tar)
        return len(self.tar)


def cache_for(
    tmp_path: Path,
    *,
    max_bytes: int = 4 * GiB,
    free: int = PLENTY,
    hook: Callable[[str, str], None] | None = None,
    now: float | None = None,
    waits: list[float] | None = None,
) -> tc.TreeCache:
    """디스크 여유를 주입한다 — 이 기계의 실제 여유에 시험이 기대지 않게. 시계는 만든 때의 시각에
    세워 둔다(방금 쓴 blob 이 「오래 안 쓴 것」으로 지워지지 않게). 503 뒤의 기다림은 진짜로
    자지 않고 `waits` 에 적는다."""
    stamp = time.time() if now is None else now
    record = waits if waits is not None else []
    return tc.TreeCache(
        tmp_path / "wdata",
        max_bytes,
        now=lambda: stamp,
        disk_free=lambda: free,
        hook=hook,
        wait=record.append,
    )


def tree_of(workspace: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(workspace)): p.read_bytes()
        for p in sorted(workspace.rglob("*"))
        if p.is_file() and not p.is_symlink()
    }


def blob_files(cache: tc.TreeCache) -> list[Path]:
    return sorted(p for p in cache.root.rglob("*") if p.is_file() and not p.name.endswith(".part"))


def part_files(cache: tc.TreeCache) -> list[Path]:
    return sorted(p for p in cache.root.rglob("*.part"))


def set_mtime(path: Path, seconds_ago: float) -> None:
    stamp = time.time() - seconds_ago
    os.utime(path, (stamp, stamp))


def worker_with(
    tmp_path: Path,
    client: FakeTreeClient,
    *,
    max_bytes: int | None = None,
    cache: tc.TreeCache | None = None,
    tree_blobs: bool = True,
) -> RemoteWorker:
    cfg = WorkerConfig(
        server="http://fake", token="t", data_dir=str(tmp_path / "wdata"), grace_seconds=1
    )
    if max_bytes is not None:
        cfg.tree_cache_max_bytes = max_bytes
    worker = RemoteWorker(cfg, client=client, log=lambda msg: None, environ=dict(os.environ))
    worker.tree_blobs = tree_blobs
    if cache is not None:
        worker._tree_cache = cache
    return worker


def materialize(worker: RemoteWorker, tmp_path: Path, job_id: int = 7) -> Path:
    """워커의 `_materialize` 를 직접 부른다. 워크스페이스는 `tmp_path/w/ws`."""
    ws = tmp_path / "w" / "ws"
    spec = SimpleNamespace(workspace=ws, log_path=tmp_path / "w" / "log.txt")
    job = SimpleNamespace(id=job_id, source=SimpleNamespace(mode="tree", repo=None))
    worker._materialize(spec, job)
    return ws


# ── SH24 의 단위 쪽 · 정상 길 ────────────────────────────────────────────────


def test_sh25_the_cache_path_builds_the_workspace_and_a_second_job_downloads_nothing(tmp_path):
    # SH25 — 정상 길의 바탕: 처음엔 모자란 blob 만(고유한 내용 셋) 받고 둘째는 받지 않는다
    client = FakeTreeClient()
    cache = cache_for(tmp_path)
    ws = tmp_path / "ws1"
    cache.materialize(client, 7, ws, cache.plan())
    assert tree_of(ws) == FILES
    assert (ws / "latest").is_symlink() and os.readlink(ws / "latest") == "src/main.py"
    assert os.access(ws / "bin/run.sh", os.X_OK) and not os.access(ws / "README.md", os.X_OK)
    assert sorted(h for req in client.requested() for h in req) == sorted(client.by_sha)
    client.calls.clear()
    cache.materialize(client, 8, tmp_path / "ws2", cache.plan())
    assert client.kinds() == ["manifest"]  # 가진 것은 다시 받지 않는다
    assert tree_of(tmp_path / "ws2") == FILES


def test_sh25_a_cache_blob_with_one_bit_flipped_is_downloaded_again(tmp_path):
    # SH25 — 캐시에서 복사하면서 sha256 을 다시 본다. 다르면 지우고 한 번 다시 받는다
    client = FakeTreeClient()
    cache = cache_for(tmp_path)
    cache.materialize(client, 7, tmp_path / "ws1", cache.plan())
    victim = sha(FILES["src/main.py"])
    path = cache.blob_path(victim)
    raw = bytearray(path.read_bytes())
    raw[0] ^= 0x01
    path.write_bytes(bytes(raw))
    client.calls.clear()
    ws = tmp_path / "ws2"
    cache.materialize(client, 8, ws, cache.plan())
    assert tree_of(ws) == FILES  # 깨진 내용이 워크스페이스에 들어가지 않았다
    assert client.requested() == [[victim]]
    assert sha(path.read_bytes()) == victim  # 캐시도 고쳐졌다


# ── 한도 지우기 · 오래된 것 (SH47 · SH69 · SH77) ─────────────────────────────


def test_sh47_eviction_removes_the_oldest_first_down_to_ninety_percent(tmp_path):
    # SH47
    cache = cache_for(tmp_path)
    cache.root.mkdir(parents=True)
    made: list[str] = []
    for i in range(5):
        data = bytes([i]) * 1000
        h = sha(data)
        p = cache.blob_path(h)
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        set_mtime(p, (5 - i) * 100)  # i=0 이 가장 오래됐다
        made.append(h)
    cache.settle(3000)  # 합계 5000 > 3000 → 2700 이하가 될 때까지
    left = {p.name for p in blob_files(cache)}
    assert left == set(made[3:])  # 가장 오래된 셋이 갔고 새 둘이 남았다
    assert sum(p.stat().st_size for p in blob_files(cache)) <= 2700


def test_sh69_startup_removes_only_the_part_files_older_than_an_hour(tmp_path):
    # SH69
    cache = cache_for(tmp_path)
    shard = cache.root / "ab"
    shard.mkdir(parents=True)
    old = shard / f".{'a' * 64}.111.1.part"
    new = shard / f".{'b' * 64}.222.2.part"
    for p in (old, new):
        p.write_bytes(b"partial")
    set_mtime(old, 2 * 3600)
    set_mtime(new, 10)
    cache.startup()
    assert not old.exists() and new.exists()


def test_sh77_the_cache_is_private_to_the_worker_user(tmp_path):
    # SH77 — 폴더 0700, 파일 0600. 같은 머신의 다른 사용자가 소스를 읽지 못한다
    old = os.umask(0o022)  # 기본 umask 로 만들면 755 · 644 가 된다
    try:
        client = FakeTreeClient()
        cache = cache_for(tmp_path)
        cache.materialize(client, 7, tmp_path / "ws", cache.plan())
    finally:
        os.umask(old)
    assert stat.S_IMODE(cache.root.stat().st_mode) == 0o700
    dirs = [p for p in cache.root.rglob("*") if p.is_dir()]
    assert dirs and all(stat.S_IMODE(p.stat().st_mode) == 0o700 for p in dirs)
    files = blob_files(cache)
    assert len(files) == len(client.by_sha)
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in files)


def test_sh77_blobs_idle_for_more_than_seven_days_are_removed_at_start(tmp_path):
    # SH77 — 8일 전 blob 은 지워지고 1일 전 blob 은 남는다
    cache = cache_for(tmp_path)
    keep, drop = b"fresh blob\n", b"stale blob\n"
    for data, ago in ((keep, 1 * DAY), (drop, 8 * DAY)):
        p = cache.blob_path(sha(data))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        set_mtime(p, ago)
    cache.startup()
    assert cache.blob_path(sha(keep)).exists() and not cache.blob_path(sha(drop)).exists()


def test_sh77_blobs_idle_for_more_than_seven_days_are_removed_after_a_job_too(tmp_path):
    # SH77 — 자재화가 끝날 때도 지운다(오래 도는 워커는 시작 때만으로는 부족하다)
    client = FakeTreeClient()
    cache = cache_for(tmp_path)
    drop = b"stale blob\n"
    p = cache.blob_path(sha(drop))
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_bytes(drop)
    set_mtime(p, 8 * DAY)
    limit = cache.plan()
    cache.materialize(client, 7, tmp_path / "ws", limit)
    cache.settle(limit)
    assert not p.exists()
    assert all(cache.blob_path(h).exists() for h in client.by_sha)


# ── 디스크 바닥 (SH78) ───────────────────────────────────────────────────────


def test_sh78_less_than_64_mib_of_room_skips_the_cache_and_downloads_the_whole_tar(tmp_path):
    # SH78 ① — 여유 10 GiB + 32 MiB, 캐시 비어 있음 → 쓸 한도 32 MiB < 64 MiB
    client = FakeTreeClient()
    cache = cache_for(tmp_path, free=10 * GiB + 32 * MiB)
    ws = materialize(worker_with(tmp_path, client, cache=cache), tmp_path)
    assert client.kinds() == ["download_tree"]  # `…/manifest` 요청 0 번
    assert tree_of(ws) == FILES
    assert blob_files(cache) == []


def test_sh78_a_cache_that_the_floor_squeezes_is_trimmed_to_ninety_percent_of_the_room(tmp_path):
    # SH78 ② — 캐시 2 GiB(희소 파일), 여유 9 GiB → 쓸 한도 1 GiB: 캐시 길로 받고 끝나면 줄인다
    client = FakeTreeClient()
    cache = cache_for(tmp_path, free=9 * GiB)
    for i in range(2):
        h = sha(f"big {i}".encode())
        p = cache.blob_path(h)
        p.parent.mkdir(parents=True, exist_ok=True)
        with p.open("wb") as fh:
            fh.truncate(1 * GiB)
        set_mtime(p, (2 - i) * 1000)
    ws = materialize(worker_with(tmp_path, client, cache=cache), tmp_path)
    assert "manifest" in client.kinds() and "download_tree" not in client.kinds()
    assert tree_of(ws) == FILES
    total = sum(p.stat().st_size for p in blob_files(cache))
    assert total <= 0.9 * GiB


def test_sh78_blobs_bigger_than_the_usable_limit_are_not_downloaded(tmp_path):
    # SH78 — 서버가 말한 크기도 믿지 않는다: 모자란 blob 의 합이 쓸 한도(여기서는 100 MiB)보다
    # 크면 하나도 받지 않고 되돌아간다. 디스크 바닥 아래로 쓰게 하지 않는다
    client = FakeTreeClient()
    for entry in client.manifest_doc["files"]:
        entry["size"] = 200 * MiB
    cache = cache_for(tmp_path, free=10 * GiB + 100 * MiB)
    ws = materialize(worker_with(tmp_path, client, cache=cache), tmp_path)
    assert client.kinds() == ["manifest", "download_tree"]
    assert tree_of(ws) == FILES and blob_files(cache) == []


def test_sh78_one_blob_with_two_sizes_in_a_manifest_falls_back(tmp_path):
    # SH78 — 같은 해시에 크기가 둘이면 어느 쪽도 믿지 않는다
    client = FakeTreeClient({"a.txt": b"same\n", "b.txt": b"same\n"}, {})
    client.manifest_doc["files"][1]["size"] = 99
    ws = materialize(worker_with(tmp_path, client, cache=cache_for(tmp_path)), tmp_path)
    assert client.kinds().count("download_tree") == 1 and client.requested() == []
    assert tree_of(ws) == {"a.txt": b"same\n", "b.txt": b"same\n"}


def test_sh78_a_free_space_that_cannot_be_read_uses_the_whole_tar(tmp_path):
    # SH78 ③ — 모르면 캐시를 쓰지 않는다
    def unreadable() -> int:
        raise OSError(errno.EIO, "no statvfs")

    client = FakeTreeClient()
    cache = tc.TreeCache(tmp_path / "wdata", 4 * GiB, disk_free=unreadable)
    ws = materialize(worker_with(tmp_path, client, cache=cache), tmp_path)
    assert client.kinds() == ["download_tree"]
    assert tree_of(ws) == FILES


# ── 캐시 끔 · 되돌아가기 (SH48 · SH50 · SH51 · SH68) ─────────────────────────


def test_sh50_a_worker_with_the_cache_off_never_asks_for_a_manifest(tmp_path):
    # SH50 — `tree_cache_max_bytes = 0`
    client = FakeTreeClient()
    ws = materialize(worker_with(tmp_path, client, max_bytes=0), tmp_path)
    assert client.kinds() == ["download_tree"]
    assert tree_of(ws) == FILES
    assert not (tmp_path / "wdata" / "tree-cache").exists()


def test_sh50_a_server_that_does_not_offer_blobs_is_never_asked_for_a_manifest(tmp_path):
    # SH50 · SH49 의 단위 쪽 — 등록 응답에 `tree_blobs` 가 없으면 캐시를 켠 워커도 `/tree` 다
    client = FakeTreeClient()
    ws = materialize(worker_with(tmp_path, client, tree_blobs=False), tmp_path)
    assert client.kinds() == ["download_tree"]
    assert tree_of(ws) == FILES
    assert not (tmp_path / "wdata" / "tree-cache").exists()


def raising(event: str, error: OSError) -> Callable[[str, str], None]:
    def hook(name: str, _sha: str) -> None:
        if name == event:
            raise error

    return hook


def test_sh48_a_full_disk_while_writing_the_cache_falls_back_to_the_whole_tar(tmp_path):
    # SH48 — 쓰다 ENOSPC: 되돌아가 `GET …/tree` 전체로 받고 워크스페이스는 manifest 와 같다
    client = FakeTreeClient()
    cache = cache_for(tmp_path, hook=raising("write", OSError(errno.ENOSPC, "no space")))
    ws = materialize(worker_with(tmp_path, client, cache=cache), tmp_path)
    assert client.kinds().count("download_tree") == 1
    assert tree_of(ws) == FILES
    assert part_files(cache) == []  # 쓰다 만 파일이 남지 않는다


def test_sh51_a_blob_whose_content_is_not_its_name_is_never_cached(tmp_path):
    # SH51 — 멤버 이름(sha256)과 내용이 다르다
    client = FakeTreeClient()
    bad = sha(FILES["README.md"])
    client.serve[bad] = b"c" * len(FILES["README.md"])  # 크기는 맞고 내용만 다르다
    cache = cache_for(tmp_path)
    ws = materialize(worker_with(tmp_path, client, cache=cache), tmp_path)
    assert client.kinds().count("download_tree") == 1 and tree_of(ws) == FILES
    assert not cache.blob_path(bad).exists()
    assert part_files(cache) == []
    # 받는 자리에서 걸렀다 — 캐시에 넣었다 복사할 때 걸러 다시 받는 길이 아니다(요청이 한 번뿐)
    assert len(client.requested()) == 1


def test_sh51_the_blob_request_carries_a_read_bound_made_from_the_manifest_sizes(tmp_path):
    # SH51 — 서버가 말한 `Content-Length` 도 믿지 않는다: 읽을 바이트에 manifest 크기로 상한을 건다
    class Spy(FakeTreeClient):
        bounds: list[Any] = []

        @contextlib.contextmanager
        def blobs(
            self, job_id: int, hashes: list[str], *, max_bytes: int | None = None
        ) -> Iterator[io.BytesIO]:
            self.bounds.append(max_bytes)
            with super().blobs(job_id, hashes) as stream:
                yield stream

    client = Spy()
    Spy.bounds = []
    ws = materialize(worker_with(tmp_path, client, cache=cache_for(tmp_path)), tmp_path)
    total = sum(len(d) for d in FILES.values())
    assert tree_of(ws) == FILES and len(client.bounds) == 1
    assert total <= client.bounds[0] <= 4 * total + 200_000


def test_sh51_a_blob_member_bigger_than_the_manifest_says_is_refused(tmp_path):
    # SH51 — 크기도 믿지 않는다: manifest 가 말한 크기보다 큰 멤버는 끝까지 읽지 않고 되돌아간다
    client = FakeTreeClient()
    victim = sha(FILES["README.md"])
    client.serve[victim] = FILES["README.md"] + b"x" * 50_000
    cache = cache_for(tmp_path)
    ws = materialize(worker_with(tmp_path, client, cache=cache), tmp_path)
    assert client.kinds().count("download_tree") == 1 and tree_of(ws) == FILES
    assert not cache.blob_path(victim).exists() and part_files(cache) == []


def test_sh51_a_member_that_is_not_a_plain_file_is_refused(tmp_path):
    # SH51 — 링크 · 이름이 해시가 아닌 멤버는 캐시에 들이지 않는다
    client = FakeTreeClient()
    buf = io.BytesIO()
    with tarfile.open(fileobj=buf, mode="w:gz") as tf:
        info = tarfile.TarInfo(sha(FILES["README.md"]))
        info.type = tarfile.SYMTYPE
        info.linkname = "/etc/passwd"
        tf.addfile(info)
    raw = buf.getvalue()

    @contextlib.contextmanager
    def odd(
        job_id: int, hashes: list[str], *, max_bytes: int | None = None
    ) -> Iterator[io.BytesIO]:
        client.note("blobs", list(hashes))
        yield io.BytesIO(raw)

    client.blobs = odd  # type: ignore[method-assign]
    cache = cache_for(tmp_path)
    ws = materialize(worker_with(tmp_path, client, cache=cache), tmp_path)
    assert client.kinds().count("download_tree") == 1 and tree_of(ws) == FILES
    assert blob_files(cache) == []


@pytest.mark.parametrize("status", [400, 404, 409, 413, 500])
def test_sh51_a_refused_or_failed_blob_request_falls_back(tmp_path, status):
    # SH51 — `…/blobs` 가 4xx(409 `blob_missing` · 400 · 413 포함)면 되돌아간다. 5xx 도 같다
    client = FakeTreeClient()
    client.blobs_error = ClientError(status, "no")
    ws = materialize(worker_with(tmp_path, client, cache=cache_for(tmp_path)), tmp_path)
    assert client.kinds().count("download_tree") == 1 and tree_of(ws) == FILES


def test_sh51_a_dropped_connection_is_not_a_fallback_it_is_unreachable(tmp_path):
    # SH51 — 끊김(상태 0)은 되돌아가기보다 먼저 본다: 지금처럼 `snapshot_download_failed`
    # + `status 0`(lost 로 가는 길, 결정 259)
    client = FakeTreeClient()
    client.blobs_error = ClientError(0, "no route")
    worker = worker_with(tmp_path, client, cache=cache_for(tmp_path))
    with pytest.raises(MaterializeError) as e:
        materialize(worker, tmp_path)
    assert e.value.code == "snapshot_download_failed"
    assert "download_tree" not in client.kinds()


def test_sh51_a_busy_server_is_asked_again_shortly_and_the_cache_path_goes_on(tmp_path):
    # SH51 — 서버의 전송 자리가 차서 503 이면 짧게 다시 묻는다(다른 워커의 잡이 lost 가 되지 않게
    # 503 을 끊김으로 보지 않는다). 목록 둘 · blob 하나가 바쁘고 그 뒤 풀린다
    client = FakeTreeClient()
    client.manifest_busy, client.blobs_busy = 2, 1
    waits: list[float] = []
    ws = materialize(
        worker_with(tmp_path, client, cache=cache_for(tmp_path, waits=waits)), tmp_path
    )
    assert "download_tree" not in client.kinds() and tree_of(ws) == FILES
    assert client.kinds().count("manifest") == 3 and len(client.requested()) == 2
    assert len(waits) == 3 and all(0 < w <= 4 for w in waits) and sum(waits) <= 10


@pytest.mark.parametrize("busy", ["manifest", "blobs"])
def test_sh51_a_server_that_stays_busy_ends_in_the_whole_tar_not_in_lost(tmp_path, busy):
    # SH51 — 끝내 안 풀리면 지금의 `GET …/tree` 로 간다. 503 이 이 잡을 lost 로 만들지 않는다
    client = FakeTreeClient()
    setattr(client, f"{busy}_busy", 99)
    waits: list[float] = []
    ws = materialize(
        worker_with(tmp_path, client, cache=cache_for(tmp_path, waits=waits)), tmp_path
    )
    assert client.kinds().count("download_tree") == 1 and tree_of(ws) == FILES
    assert 1 <= len(waits) <= 4 and sum(waits) <= 10


def test_sh51_a_blob_body_cut_off_by_the_server_is_a_dropped_connection(tmp_path):
    # SH51 — 서버가 `Content-Length` 보다 적게 보내고 닫으면 tarfile 이 「읽을 수 없는 묶음」으로
    # 먼저 보지 않고 끊김이다: 되돌아가지 않고 lost 로 가는 길(`snapshot_download_failed`, 결정 259)
    from test_worker_tree_routes_m11 import Canned, head

    full = blob_tar({sha(d): d for d in FILES.values()})
    fake = Canned(head(len(full), "Content-Type: application/gzip\r\n") + full[: len(full) // 2])
    try:
        client = FakeTreeClient()
        client.blobs = fake.client().blobs  # type: ignore[method-assign]
        worker = worker_with(tmp_path, client, cache=cache_for(tmp_path))
        with pytest.raises(MaterializeError) as e:
            materialize(worker, tmp_path)
        assert e.value.code == "snapshot_download_failed"
        assert "download_tree" not in client.kinds()
    finally:
        fake.close()


def test_sh51_a_missing_manifest_falls_back(tmp_path):
    # SH51 — manifest 요청이 404 면 되돌아간다(서버가 옛 판이거나 tar 로 올린 잡)
    class NoManifest(FakeTreeClient):
        def manifest(self, job_id: int) -> Any:
            self.note("manifest", job_id)
            raise ClientError(404, "no manifest", {"code": "no_manifest"})

    client = NoManifest()
    ws = materialize(worker_with(tmp_path, client, cache=cache_for(tmp_path)), tmp_path)
    assert client.kinds() == ["manifest", "download_tree"]
    assert tree_of(ws) == FILES


def test_sh68_a_full_disk_while_copying_falls_back_and_the_whole_tar_is_used(tmp_path):
    # SH68 — 캐시에서 워크스페이스로 복사하다 ENOSPC. 되돌아간 `GET …/tree` 는 성공한다
    client = FakeTreeClient()
    cache = cache_for(tmp_path, hook=raising("copy", OSError(errno.ENOSPC, "no space")))
    ws = materialize(worker_with(tmp_path, client, cache=cache), tmp_path)
    assert client.kinds().count("download_tree") == 1
    assert tree_of(ws) == FILES


def test_sh68_when_the_whole_tar_fails_the_same_way_the_summary_is_the_cache_off_one(
    tmp_path, monkeypatch
):
    # SH68 — 되돌아간 `GET …/tree` 도 같은 오류로 실패하면 잡의 요약 코드는 캐시를 끈 워커에 같은
    # 주입을 했을 때와 같다(`snapshot_rejected`)
    def full(*_a: Any, **_k: Any) -> None:
        raise OSError(errno.ENOSPC, "no space")

    monkeypatch.setattr(tarfile.TarFile, "extract", full)
    off_dir = tmp_path / "off"
    off_dir.mkdir()
    with pytest.raises(MaterializeError) as off:
        materialize(worker_with(off_dir, FakeTreeClient(), max_bytes=0), off_dir)
    on_dir = tmp_path / "on"
    on_dir.mkdir()
    cache = cache_for(on_dir, hook=raising("copy", OSError(errno.ENOSPC, "no space")))
    with pytest.raises(MaterializeError) as on:
        materialize(worker_with(on_dir, FakeTreeClient(), cache=cache), on_dir)
    assert off.value.code == on.value.code == "snapshot_rejected"


# ── 같은 blob 을 쓰는 두 레인 (SH67) ─────────────────────────────────────────


def test_sh67_two_lanes_writing_the_same_blob_both_succeed_with_one_file_and_no_part(tmp_path):
    # SH67 — 순서 주입: 두 레인 모두 「캐시에 없음」을 보고 같은 blob 을 쓴 다음 이름을 바꾼다
    barrier = threading.Barrier(2, timeout=10)

    def hook(name: str, _sha: str) -> None:
        if name == "part_written":
            with contextlib.suppress(threading.BrokenBarrierError):
                barrier.wait()

    shared = {"shared.txt": b"the same bytes in both trees\n"}
    clients = [FakeTreeClient(shared, {}), FakeTreeClient(shared, {})]
    cache = cache_for(tmp_path, hook=hook)
    results: list[BaseException | None] = [None, None]

    def lane(i: int) -> None:
        try:
            cache.materialize(clients[i], 10 + i, tmp_path / f"ws{i}", cache.plan())
        except BaseException as e:  # noqa: BLE001 — 시험이 결과로 본다
            results[i] = e

    threads = [threading.Thread(target=lane, args=(i,)) for i in range(2)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert results == [None, None], results  # 어느 쪽도 되돌아가지 않았다
    for i in range(2):
        assert tree_of(tmp_path / f"ws{i}") == shared
    assert [p.name for p in blob_files(cache)] == [sha(shared["shared.txt"])]
    assert part_files(cache) == []


def test_sh67_a_blob_that_vanishes_before_it_is_opened_falls_back(tmp_path):
    # SH67 — 다른 레인의 지우기가 열기 직전에 그 blob 을 지운다(ENOENT): 잡이 아니라 캐시가 물러난다
    client = FakeTreeClient()
    cache_ref: list[tc.TreeCache] = []

    def hook(name: str, h: str) -> None:
        if name == "copy":
            cache_ref[0].blob_path(h).unlink(missing_ok=True)

    cache = cache_for(tmp_path, hook=hook)
    cache_ref.append(cache)
    with pytest.raises(tc.CacheFallback):
        cache.materialize(client, 7, tmp_path / "ws", cache.plan())
    # 워커 위에서는 같은 일이 `GET …/tree` 로 끝난다
    worker = worker_with(
        tmp_path / "w2", FakeTreeClient(), cache=cache_for(tmp_path / "w2", hook=hook)
    )
    cache_ref[0] = worker._tree_cache
    ws = materialize(worker, tmp_path / "w2")
    assert tree_of(ws) == FILES


# ── 잘못된 manifest (SH66) · 벡터 ────────────────────────────────────────────


def vector() -> dict[str, Any]:
    return json.loads(VECTOR.read_text(encoding="utf-8"))


def vector_cases(fn: str) -> list[Any]:
    return [c for c in vector()["cases"] if c["input"]["fn"] == fn]


def test_the_vector_has_unique_case_ids_and_every_kind(tmp_path):
    doc = vector()
    assert doc["about"] and doc["source"]
    ids = [c["id"] for c in doc["cases"]]
    assert len(ids) == len(set(ids))
    assert {c["input"]["fn"] for c in doc["cases"]} == {
        "cache_path",
        "usable_limit",
        "chunks",
        "evict",
        "idle",
        "parts",
        "manifest",
    }


@pytest.mark.parametrize("case", vector_cases("cache_path"), ids=lambda c: c["id"])
def test_vector_cache_path(case):
    rel = tc.blob_relpath(case["input"]["sha"])
    assert f"{tc.TREE_CACHE_DIR}/{rel}" == case["expect"]["path"]


@pytest.mark.parametrize("case", vector_cases("usable_limit"), ids=lambda c: c["id"])
def test_vector_usable_limit(case):
    i = case["input"]
    mode, limit = tc.usable_limit(i["max_bytes"], i["cache_bytes"], i["free_bytes"])
    assert {"mode": mode, "limit": limit} == case["expect"]


@pytest.mark.parametrize("case", vector_cases("chunks"), ids=lambda c: c["id"])
def test_vector_chunks(case):
    # SH65 의 단위 쪽 — 한 요청은 해시 512개까지
    hashes = [f"{n:064x}" for n in range(case["input"]["count"])]
    parts = tc.chunked(hashes)
    assert [len(p) for p in parts] == case["expect"]["sizes"]
    assert [h for p in parts for h in p] == hashes


@pytest.mark.parametrize("case", vector_cases("evict"), ids=lambda c: c["id"])
def test_vector_evict(case):
    entries = [(e["sha"], e["size"], e["mtime"]) for e in case["input"]["entries"]]
    assert tc.eviction_plan(entries, case["input"]["limit"]) == case["expect"]["delete"]


@pytest.mark.parametrize("case", vector_cases("idle"), ids=lambda c: c["id"])
def test_vector_idle(case):
    entries = [(e["sha"], e["mtime"]) for e in case["input"]["entries"]]
    assert tc.idle_plan(entries, case["input"]["now"]) == case["expect"]["delete"]


@pytest.mark.parametrize("case", vector_cases("parts"), ids=lambda c: c["id"])
def test_vector_parts(case):
    entries = [(e["name"], e["mtime"]) for e in case["input"]["entries"]]
    assert tc.stale_parts(entries, case["input"]["now"]) == case["expect"]["delete"]


@pytest.mark.parametrize("case", vector_cases("manifest"), ids=lambda c: c["id"])
def test_vector_manifest_verdict(case):
    assert tc.manifest_verdict(case["input"]["manifest"]) == case["expect"]["verdict"]


SIX = (
    "manifest_dot_dot_component",
    "manifest_absolute_path",
    "manifest_link_chain_out_of_the_workspace",
    "manifest_duplicate_path",
    "manifest_file_and_directory",
    "manifest_dot_git",
)


@pytest.mark.parametrize("case_id", SIX)
def test_sh66_a_bad_manifest_falls_back_and_writes_nothing_outside_the_workspace(tmp_path, case_id):
    # SH66 — 여섯 모두 캐시 길을 버리고 `GET …/tree` 로 되돌아간다. 워크스페이스 밖에 만들어진
    # 파일 · 링크가 0 개이고 `tree-cache/` 에 그 manifest 의 blob 이 쓰이지 않는다
    case = next(c for c in vector()["cases"] if c["id"] == case_id)
    doc = json.loads(json.dumps(case["input"]["manifest"]))
    client = FakeTreeClient()
    client.manifest_doc = doc
    client.by_sha = {sha(b"x\n"): b"x\n", sha(b"y\n"): b"y\n"}
    cache = cache_for(tmp_path)
    before = {p for p in tmp_path.rglob("*")}
    ws = materialize(worker_with(tmp_path, client, cache=cache), tmp_path)
    assert client.kinds().count("download_tree") == 1
    assert tree_of(ws) == FILES  # 되돌아간 전체 tar 의 내용이다
    assert client.requested() == []  # 검증이 blob 을 받기 전에 거절했다
    assert blob_files(cache) == []
    made = {p for p in tmp_path.rglob("*")} - before
    inside = {p for p in made if p in (ws, ws.parent) or ws in p.parents or "wdata" in p.parts}
    assert made - inside == set(), made - inside


def test_sh66_an_absolute_path_is_not_written_where_it_points(tmp_path):
    # SH66 — 벡터의 절대 경로는 가짜 위치다. 시험이 진짜 위치(이 폴더 안)로 바꿔 검증을 빼도 걸린다
    target = tmp_path / "pwned" / "abs.txt"
    doc = {
        "files": [{"path": str(target), "mode": 420, "size": 2, "sha256": sha(b"x\n")}],
        "links": [],
    }
    client = FakeTreeClient()
    client.manifest_doc = doc
    client.by_sha = {sha(b"x\n"): b"x\n"}
    ws = materialize(worker_with(tmp_path, client, cache=cache_for(tmp_path)), tmp_path)
    assert not target.exists() and not target.parent.exists()
    assert client.kinds().count("download_tree") == 1 and tree_of(ws) == FILES


def test_sh66_a_link_chain_leaves_no_link_and_no_workspace_behind_when_checked_after_the_fact(
    tmp_path,
):
    # SH66 — 글자 검사가 놓치는 링크 사슬은 만든 뒤 실제 경로(realpath)로도 본다: 가상 판정을
    # 지나친 경우에도 밖을 가리키는 링크가 남지 않는다
    cache = cache_for(tmp_path)
    ws = tmp_path / "ws"
    ws.mkdir()
    (ws / "d").mkdir()
    (ws / "d" / "l").symlink_to("..")
    (ws / "e").symlink_to("d/l/..")
    with pytest.raises(tc.CacheFallback):
        cache.check_links_on_disk(ws, [("d/l", ".."), ("e", "d/l/..")])
    cache.check_links_on_disk(ws, [("d/l", "..")])  # 루트 자신을 가리키는 링크는 안이다


# ── 설정 키 · 넘기기 키 · 템플릿 ─────────────────────────────────────────────


def load_cfg(tmp_path: Path, text: str) -> WorkerConfig:
    path = tmp_path / "worker.toml"
    path.write_text(text, encoding="utf-8")
    return load_worker_config(path, environ={})


def test_the_cache_is_on_by_default_with_four_gib(tmp_path):
    assert WorkerConfig().tree_cache_max_bytes == 4 * GiB
    assert load_cfg(tmp_path, 'server = "http://x"\n').tree_cache_max_bytes == 4 * GiB


def test_zero_turns_the_cache_off_and_a_value_under_64_mib_names_the_key(tmp_path):
    assert load_cfg(tmp_path, "tree_cache_max_bytes = 0\n").tree_cache_max_bytes == 0
    assert (
        load_cfg(tmp_path, f"tree_cache_max_bytes = {64 * MiB}\n").tree_cache_max_bytes == 64 * MiB
    )
    for bad in (64 * MiB - 1, 1, -5):
        with pytest.raises(ConfigError, match="tree_cache_max_bytes"):
            load_cfg(tmp_path, f"tree_cache_max_bytes = {bad}\n")
    with pytest.raises(ConfigError, match="tree_cache_max_bytes"):
        load_cfg(tmp_path, 'tree_cache_max_bytes = "lots"\n')


def test_there_is_no_env_key_for_the_cache_setting(tmp_path):
    path = tmp_path / "worker.toml"
    path.write_text('server = "http://x"\n', encoding="utf-8")
    cfg = load_worker_config(path, environ={"RCM_WORKER_TREE_CACHE_MAX_BYTES": "0"})
    assert cfg.tree_cache_max_bytes == 4 * GiB


def test_sh52_the_handoff_to_the_rust_worker_carries_the_key(tmp_path):
    # SH52 — Python 앞단이 넘기기 문서에 싣고 세 키 집합이 빈틈없이 맞는다
    assert "tree_cache_max_bytes" in worker_launch.HANDOFF_KEYS
    assert "tree_cache_max_bytes" not in worker_launch.RUST_REFUSED_KEYS
    assert "tree_cache_max_bytes" not in worker_launch.FRONT_KEYS
    assert worker_launch.key_set_problems() == []
    cfg = WorkerConfig(server="http://x", token="t", tree_cache_max_bytes=123 * MiB)
    doc = worker_launch.handoff(
        cfg, once=False, following=False, follow_tail=None, follow_argv=["worker"]
    )
    assert doc["tree_cache_max_bytes"] == 123 * MiB
    keys = json.loads((ROOT / "tests/vectors/worker/handoff_keys.json").read_text())["keys"]
    assert "tree_cache_max_bytes" in keys and set(doc) == set(keys)


def test_the_two_worker_templates_show_the_default_with_the_same_comment_line():
    line = (
        "# tree_cache_max_bytes = 4294967296   # files kept to skip re-downloads; 0 turns it off\n"
    )
    example = (ROOT / "examples/worker.toml").read_text(encoding="utf-8")
    packaged = (ROOT / "src/remote_ci_monitor/templates/worker.toml").read_text(encoding="utf-8")
    assert example == packaged
    assert example.count(line) == 1


# ── 검토 1라운드 ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize("target", ["./a/f", "a/b/", "a/b/../f", "a//f"])
def test_sh66_a_link_target_not_in_normal_form_uses_the_tar_path(tmp_path, target):
    # SH66 — tar 길(`tarfile` 데이터 필터)은 `./a/f` 를 `a/f` 로 고쳐 쓴다. 캐시 길이 글자를 두면
    # 같은 잡이 길에 따라 다른 나무를 본다. 그래서 정리되지 않은 링크가 하나라도 있으면 tar 로 간다
    client = FakeTreeClient({"a/f": b"x\n", "a/b/g": b"y\n"}, {"lk": target})
    ws = materialize(worker_with(tmp_path, client, cache=cache_for(tmp_path)), tmp_path)
    assert client.kinds().count("download_tree") == 1 and client.requested() == []
    assert tree_of(ws) == {"a/f": b"x\n", "a/b/g": b"y\n"}


def test_sh66_links_in_normal_form_keep_the_cache_path(tmp_path):
    client = FakeTreeClient({"a/f": b"x\n", "a/b/g": b"y\n"}, {"lk": "a/f", "a/up": "../a/f"})
    materialize(worker_with(tmp_path, client, cache=cache_for(tmp_path)), tmp_path)
    assert "download_tree" not in client.kinds()


def snapshot(ws: Path) -> dict[str, tuple]:
    """모든 항목: 종류 · 권한 · 내용(링크는 대상). 수정 시각은 두 길이 다르다(tar 는 blob
    의 시각, 캐시 길은 복사한 때)."""
    out: dict[str, tuple] = {}
    for root, dirs, files in os.walk(ws, followlinks=False):
        for name in dirs + files:
            p = Path(root) / name
            rel = str(p.relative_to(ws))
            st = p.lstat()
            if stat.S_ISLNK(st.st_mode):
                out[rel] = ("link", os.readlink(p))
            elif stat.S_ISDIR(st.st_mode):
                out[rel] = ("dir", stat.S_IMODE(st.st_mode))
            else:
                out[rel] = ("file", stat.S_IMODE(st.st_mode), p.read_bytes())
    return out


def server_tar(tmp: Path, client: FakeTreeClient) -> bytes:
    """서버가 워커에게 주는 tar 를 진짜 서버 코드로 만든다(`assemble_tar_from_manifest`)."""
    from remote_ci_monitor.materialize import assemble_tar_from_manifest, blob_path

    blobs = tmp / "server-blobs"
    for data in client.by_sha.values():
        p = blob_path(blobs, sha(data))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
    manifest = tmp / "manifest.json"
    manifest.write_text(json.dumps({**client.manifest_doc, "blob_prefix": ""}))
    out = tmp / "server.tar.gz"
    assemble_tar_from_manifest(manifest, blobs, out)
    return out.read_bytes()


PLAIN_TREE = {
    "empty.txt": b"",
    "with space.txt": b"s\n",
    "quo'te\"d.txt": b"q\n",
    "line\nbreak.txt": b"n\n",
    "-rf": b"dash\n",
    ".hidden/.x": b"h\n",
    "bin/run.sh": b"#!/bin/sh\n",
    "bin/second.sh": b"#!/bin/sh\necho 2\n",
    "deep/a/b/c/d.txt": b"d\n",
    "README.md": b"a\n",
}
COLLIDING_TREE = {
    "Readme.md": b"upper\n",
    "readme.md": b"lower\n",
    unicodedata.normalize("NFC", "ünï") + "/f.txt": b"nfc\n",
    unicodedata.normalize("NFD", "ünï") + "/g.txt": b"nfd\n",
}


@pytest.mark.parametrize("name", ["plain", "colliding"])
def test_sh24_the_cache_path_and_the_tar_path_build_the_same_workspace(tmp_path, name):
    # SH24 — 두 길의 결과를 견준다: 권한 · 빈 파일 · 이상한 이름 · 대소문자 · NFC 와 NFD · 링크.
    # 이 볼륨이 이름을 합치면(대소문자 · 정규화) 캐시 길은 tar 로 되돌아가고 결과는 그대로 같다
    files = PLAIN_TREE if name == "plain" else COLLIDING_TREE
    links = {"latest": "README.md" if name == "plain" else "Readme.md", "ghost": "no/where"}
    exec_paths = ("bin/run.sh", "bin/second.sh")
    on_dir, off_dir = tmp_path / "on", tmp_path / "off"
    on_dir.mkdir()
    off_dir.mkdir()
    clients = []
    for _ in range(2):
        client = FakeTreeClient(files, links)
        client.manifest_doc = manifest_of(files, links, exec_paths=exec_paths)
        client.tar = server_tar(tmp_path, client)
        clients.append(client)
    ws_on = materialize(worker_with(on_dir, clients[0], cache=cache_for(on_dir)), on_dir)
    ws_off = materialize(worker_with(off_dir, clients[1], max_bytes=0), off_dir)
    assert snapshot(ws_on) == snapshot(ws_off)
    assert (ws_on / "latest").is_symlink()
    if name == "plain":
        assert "download_tree" not in clients[0].kinds()  # 실제로 캐시 길이었다
        assert snapshot(ws_on)["bin/run.sh"][1] == 0o755
        assert snapshot(ws_on)["empty.txt"] == ("file", 0o644, b"")


@pytest.mark.parametrize("kind", ["fifo", "dir", "symlink"])
def test_sh25_a_blob_place_taken_by_something_else_is_cleared_and_fetched_again(tmp_path, kind):
    # SH25 — 캐시 자리에 보통 파일이 아닌 것(FIFO · 폴더 · 링크)이 있어도 치우고 새로 받는다.
    # FIFO 를 열면 읽는 쪽이 오기 전까지 막혀 레인이 영영 멈춘다
    client = FakeTreeClient()
    cache = cache_for(tmp_path)
    cache.materialize(client, 7, tmp_path / "ws1", cache.plan())
    victim = cache.blob_path(sha(FILES["README.md"]))
    other = cache.blob_path(sha(FILES["bin/run.sh"]))
    victim.unlink()
    if kind == "fifo":
        os.mkfifo(victim)
    elif kind == "dir":
        victim.mkdir()
        (victim / "inside").write_bytes(b"junk")
    else:
        victim.symlink_to(other)
    client.calls.clear()
    errors: list[BaseException] = []

    def run() -> None:
        try:
            cache.materialize(client, 8, tmp_path / "ws2", cache.plan())
        except BaseException as e:  # noqa: BLE001 — 시험이 결과로 본다
            errors.append(e)

    t = threading.Thread(target=run, daemon=True)
    t.start()
    t.join(20)
    assert not t.is_alive(), "the lane is stuck on a non-regular cache entry"
    assert errors == [] and tree_of(tmp_path / "ws2") == FILES
    assert (
        victim.is_file()
        and not victim.is_symlink()
        and sha(victim.read_bytes()) == sha(FILES["README.md"])
    )
    assert "download_tree" not in client.kinds()


def test_turning_the_cache_off_removes_the_folder_it_left_behind(tmp_path):
    # 캐시를 끄면 남은 폴더(소스 조각이 든다)를 치운다. 심볼릭 링크면 링크만 지우고 따라가지 않는다
    cache = cache_for(tmp_path)
    cache.materialize(FakeTreeClient(), 7, tmp_path / "ws", cache.plan())
    assert blob_files(cache)
    worker_with(tmp_path, FakeTreeClient(), max_bytes=0)._tree_cache_tidy()
    assert not cache.root.exists()
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    (elsewhere / "keep.txt").write_text("keep")
    cache.root.symlink_to(elsewhere)
    worker_with(tmp_path, FakeTreeClient(), max_bytes=0)._tree_cache_tidy()
    assert not cache.root.exists() and (elsewhere / "keep.txt").read_text() == "keep"


def test_sh77_a_cache_folder_that_is_a_link_is_not_followed_or_changed(tmp_path):
    # SH77 — `tree-cache` 가 다른 폴더로 가는 링크면 따라가서 그 폴더를 0700 으로 바꾸지 않는다.
    # 캐시를 안 쓰고 `GET …/tree` 로 받는다
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    elsewhere.chmod(0o755)
    (tmp_path / "wdata").mkdir()
    (tmp_path / "wdata" / "tree-cache").symlink_to(elsewhere)
    client = FakeTreeClient()
    ws = materialize(worker_with(tmp_path, client, cache=cache_for(tmp_path)), tmp_path)
    assert client.kinds().count("download_tree") == 1 and tree_of(ws) == FILES
    assert stat.S_IMODE(elsewhere.stat().st_mode) == 0o755 and list(elsewhere.iterdir()) == []


def test_a_server_that_does_not_offer_blobs_still_gets_the_idle_sweep(tmp_path):
    # 서버를 token 범위로 바꾸면 캐시를 안 쓰지만 7일 넘은 blob 은 그래도 치운다
    cache = cache_for(tmp_path)
    keep, drop = b"fresh\n", b"stale\n"
    for data, ago in ((keep, 1 * DAY), (drop, 8 * DAY)):
        p = cache.blob_path(sha(data))
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(data)
        set_mtime(p, ago)
    worker_with(tmp_path, FakeTreeClient(), tree_blobs=False)._tree_cache_tidy()
    assert cache.blob_path(sha(keep)).exists() and not cache.blob_path(sha(drop)).exists()


def test_registering_tidies_the_cache_folder(tmp_path):
    # 등록 응답을 읽을 때 `tree_blobs` 를 다시 읽고 캐시 폴더를 정리한다
    cache = cache_for(tmp_path)
    cache.materialize(FakeTreeClient(), 7, tmp_path / "ws", cache.plan())
    client = FakeTreeClient()

    def register(**_kw: Any) -> dict[str, Any]:
        return {"name": "build-02", "tree_blobs": False}

    client.register = register  # type: ignore[attr-defined]
    worker = worker_with(tmp_path, client, max_bytes=0)
    worker.register()
    assert not cache.root.exists() and worker.tree_blobs is False


def test_sh77_a_shard_folder_that_is_a_link_is_not_followed_read_or_cleared(tmp_path):
    # 검토 2라운드 LOW 5 — `tree-cache` 만이 아니라 `tree-cache/aa` 도 링크면 따라가지 않는다.
    # 링크 너머의 파일이 이름이 맞는 blob 으로 보여 읽히거나(복사) 해시가 안 맞아 지워지면 안 된다
    client = FakeTreeClient()
    cache = cache_for(tmp_path)
    cache.root.mkdir(parents=True, mode=0o700)
    victim = sha(FILES["README.md"])
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    outside = elsewhere / victim
    outside.write_bytes(b"not the content of that hash")
    (cache.root / victim[:2]).symlink_to(elsewhere)
    with pytest.raises(tc.CacheFallback):
        cache.materialize(client, 7, tmp_path / "ws", cache.plan() or 0)
    assert outside.read_bytes() == b"not the content of that hash"
    assert [p.name for p in elsewhere.iterdir()] == [victim]


def test_the_docstrings_say_a_busy_503_ends_in_the_tar_and_only_status_zero_is_lost():
    # 검토 2라운드 LOW 4 — 503 은 다시 묻고 그래도 안 되면 tar 로 간다. 끊김(`lost`)은 상태 0 뿐이다
    text = (tc.__doc__ or "") + (tc.TreeCache.materialize.__doc__ or "")
    assert "0 · 503" not in text
    assert "503" in text  # 503 이 어떻게 되는지는 적혀 있어야 한다
