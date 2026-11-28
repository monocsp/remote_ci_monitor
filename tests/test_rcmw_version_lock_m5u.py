"""버전 글 잠금 — 릴리스 때 버전을 적는 세 곳이 늘 같다(M5u §4.6 · RW20 (b) · F66 · 결정 367).

`src/remote_ci_monitor/__init__.py` 의 `__version__`, `rust/rcmw/Cargo.toml` 의 `[package] version`,
`rust/Cargo.lock` 의 `name = "rcmw"` 항목의 `version` 이다. cargo 없이 `tomllib` 와 정규식으로
읽으므로 cargo 가 없는 머신에서도 돈다(Rust 시험의 `skipif` 밖). 셋 중 하나만 올린 커밋은
`--locked` 빌드가 실패하기 전에 여기서 빨개진다.
"""

from __future__ import annotations

import re
import shutil
import tomllib
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
INIT = "src/remote_ci_monitor/__init__.py"
CRATE = "rust/rcmw/Cargo.toml"
LOCK = "rust/Cargo.lock"
_VERSION_RE = re.compile(r'^__version__ = "([^"]+)"$', re.M)


def _read(path: Path) -> str | None:
    try:
        return path.read_text(encoding="utf-8")
    except OSError:
        return None


def read_versions(root: Path) -> dict[str, str | None]:
    """세 곳의 버전. 못 읽거나 찾지 못한 곳은 None."""
    found: dict[str, str | None] = {INIT: None, CRATE: None, LOCK: None}
    text = _read(root / INIT)
    if text is not None:
        m = _VERSION_RE.search(text)
        found[INIT] = m.group(1) if m else None
    text = _read(root / CRATE)
    if text is not None:
        try:
            found[CRATE] = tomllib.loads(text).get("package", {}).get("version")
        except tomllib.TOMLDecodeError:
            pass
    text = _read(root / LOCK)
    if text is not None:
        try:
            packages = tomllib.loads(text).get("package", [])
        except tomllib.TOMLDecodeError:
            packages = []
        versions = [p.get("version") for p in packages if p.get("name") == "rcmw"]
        found[LOCK] = versions[0] if len(versions) == 1 else None
    return found


def version_mismatches(root: Path) -> list[str]:
    """어긋난 곳의 경로 목록. 다 같으면 빈 목록. 둘이 같고 하나가 다르면 그 하나, 셋이 다
    다르거나 못 읽은 곳이 있으면 그곳들(못 읽은 곳은 늘 든다)."""
    found = read_versions(root)
    if None not in found.values() and len(set(found.values())) == 1:
        return []
    counts = Counter(v for v in found.values() if v is not None)
    majority = [v for v, n in counts.items() if n >= 2]
    keep = majority[0] if majority else None
    return [path for path, v in found.items() if v is None or v != keep]


def _copy_tree(tmp: Path) -> Path:
    for rel in (INIT, CRATE, LOCK):
        (tmp / rel).parent.mkdir(parents=True, exist_ok=True)
        shutil.copy2(ROOT / rel, tmp / rel)
    return tmp


def _bump(path: Path, old: str, new: str) -> None:
    text = path.read_text(encoding="utf-8")
    assert text.count(old) == 1, (path, old)
    path.write_text(text.replace(old, new), encoding="utf-8")


def test_rw20_b_the_three_versions_agree_in_this_tree():
    assert version_mismatches(ROOT) == [], read_versions(ROOT)


def test_rw20_b_only_the_lock_bumped_is_named(tmp_path):
    root = _copy_tree(tmp_path)
    v = read_versions(ROOT)[INIT]
    _bump(root / LOCK, f'name = "rcmw"\nversion = "{v}"', 'name = "rcmw"\nversion = "9.9.9"')
    assert version_mismatches(root) == [LOCK]


def test_rw20_b_only_the_crate_bumped_is_named(tmp_path):
    root = _copy_tree(tmp_path)
    v = read_versions(ROOT)[INIT]
    _bump(root / CRATE, f'version = "{v}"', 'version = "9.9.9"')
    assert version_mismatches(root) == [CRATE]


def test_rw20_b_only_the_python_version_bumped_is_named(tmp_path):
    root = _copy_tree(tmp_path)
    v = read_versions(ROOT)[INIT]
    _bump(root / INIT, f'__version__ = "{v}"', '__version__ = "9.9.9"')
    assert version_mismatches(root) == [INIT]


def test_rw20_b_a_missing_lock_entry_is_named(tmp_path):
    root = _copy_tree(tmp_path)
    _bump(root / LOCK, 'name = "rcmw"', 'name = "rcmw-renamed"')
    assert version_mismatches(root) == [LOCK]
