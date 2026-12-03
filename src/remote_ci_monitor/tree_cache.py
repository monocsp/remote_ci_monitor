"""원격 워커의 파일 캐시(M11 PR2, `docs/m11-workplan.md` §4.7) — 뼈대. 구현은 다음 커밤에 온다."""

from __future__ import annotations

TREE_CACHE_DIR = "tree-cache"
TREE_CACHE_DEFAULT_BYTES = 4 * 1024**3
TREE_CACHE_MIN_BYTES = 64 * 1024**2
TREE_CACHE_MIN_FREE_BYTES = 10 * 1024**3
TREE_CACHE_MAX_IDLE_DAYS = 7
TREE_CACHE_PART_MAX_AGE_SECONDS = 3600
TREE_CACHE_SHRINK_TO = 0.9
WORKER_BLOBS_PER_REQUEST = 512


class CacheFallback(Exception):
    """캐시 길을 버리고 `GET …/tree` 로 되돌아간다."""


def blob_relpath(sha: str) -> str:
    raise NotImplementedError


def usable_limit(max_bytes: int, cache_bytes: int, free_bytes: int) -> tuple[str, int]:
    raise NotImplementedError


def chunked(hashes, size=WORKER_BLOBS_PER_REQUEST):
    raise NotImplementedError


def eviction_plan(entries, limit):
    raise NotImplementedError


def idle_plan(entries, now):
    raise NotImplementedError


def stale_parts(entries, now):
    raise NotImplementedError


def manifest_verdict(doc):
    raise NotImplementedError


class TreeCache:
    def __init__(self, data_dir, max_bytes, *, now=None, disk_free=None, hook=None):
        raise NotImplementedError
