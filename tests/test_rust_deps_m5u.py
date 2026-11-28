"""크레이트 허용 목록 잠금(M5u §4.6 · 결정 368 · Q6 (a) · RW27).

`rust/Cargo.lock` 의 패키지는 `rcmw` 와 허용 목록 다섯(`libc` · `serde` · `serde_json` · `sha2` ·
`miniz_oxide`), 그리고 그 다섯에서 lock 의 의존 관계로 닿는 전이 의존성뿐이다. `rcmw` 가 직접 쓰는
크레이트는 다섯 안에 있다. 모두 crates.io 에서 오고 checksum 이 있다. Python 감독자의 「표준
라이브러리만 import」 잠금(`test_job_supervisor_m5tb.py:101`, RL52)의 Rust 쪽 짝이다.
"""

from __future__ import annotations

import json
import tomllib

import pytest

import rust_tool

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

ALLOWED = frozenset({"libc", "serde", "serde_json", "sha2", "miniz_oxide"})
CRATES_IO = "registry+https://github.com/rust-lang/crates.io-index"
LOCK = rust_tool.RUST_DIR / "Cargo.lock"
CRATE_MANIFEST = rust_tool.RUST_DIR / "rcmw" / "Cargo.toml"


def _dep_name(entry: str) -> str:
    """lock 의 의존 항목 `"name"` · `"name version"` · `"name version (source)"` 의 이름."""
    return entry.split(" ", 1)[0]


def lock_problems(lock_text: str, manifest_text: str) -> list[str]:
    """허용 목록을 벗어난 곳. 없으면 빈 목록."""
    packages = tomllib.loads(lock_text).get("package", [])
    by_name: dict[str, list[dict]] = {}
    for p in packages:
        by_name.setdefault(p["name"], []).append(p)
    problems: list[str] = []
    manifest = tomllib.loads(manifest_text)
    declared = set(manifest.get("dependencies", {})) | set(manifest.get("build-dependencies", {}))
    declared |= set(manifest.get("dev-dependencies", {}))
    problems += [f"rcmw/Cargo.toml declares {n}" for n in sorted(declared - ALLOWED)]
    roots = by_name.get("rcmw", [])
    if len(roots) != 1:
        return [*problems, f"Cargo.lock has {len(roots)} rcmw entries"]
    direct = {_dep_name(d) for d in roots[0].get("dependencies", [])}
    problems += [f"rcmw depends on {n}" for n in sorted(direct - ALLOWED)]
    reach: set[str] = set()
    todo = [n for n in direct if n in ALLOWED]
    while todo:
        name = todo.pop()
        if name in reach:
            continue
        reach.add(name)
        for p in by_name.get(name, []):
            todo.extend(_dep_name(d) for d in p.get("dependencies", []))
    for p in packages:
        name = p["name"]
        if name == "rcmw":
            continue
        if name not in reach:
            problems.append(f"{name} is not reached from the allow-list")
        if p.get("source") != CRATES_IO or not p.get("checksum"):
            problems.append(f"{name} is not a checksummed crates.io package")
    return problems


def test_rw27_rl52_the_lock_holds_only_allow_listed_crates():
    assert lock_problems(LOCK.read_text(), CRATE_MANIFEST.read_text()) == []


def test_rw27_a_crate_outside_the_allow_list_is_named():
    lock = LOCK.read_text().replace(
        'dependencies = [\n "libc",\n]', 'dependencies = [\n "libc",\n "tar",\n]'
    )
    lock += (
        f'\n[[package]]\nname = "tar"\nversion = "0.4.0"\nsource = "{CRATES_IO}"\nchecksum = "00"\n'
    )
    manifest = CRATE_MANIFEST.read_text() + '\n[dev-dependencies]\nflate2 = "1"\n'
    assert lock_problems(lock, manifest) == [
        "rcmw/Cargo.toml declares flate2",
        "rcmw depends on tar",
        "tar is not reached from the allow-list",
    ]


@pytest.mark.slow
def test_rw27_the_lock_is_what_cargo_resolves():
    """lock 이 `Cargo.toml` 과 맞는다 — `--locked` 가 lock 을 고치려 하면 실패한다."""
    done = rust_tool.cargo("metadata", "--locked", "--format-version", "1")
    assert done.returncode == 0, done.stderr[-2000:]
    meta = json.loads(done.stdout)
    resolved = {p["name"] for p in meta["packages"]}
    locked = {p["name"] for p in tomllib.loads(LOCK.read_text())["package"]}
    assert resolved == locked
