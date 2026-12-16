"""크레이트 허용 목록 잠금(M5u §4.6 · 결정 368 · Q6 (a) · RW27).

`rust/Cargo.lock` 의 패키지는 `rcmw` 와 허용 목록 다섯(`libc` · `serde` · `serde_json` · `sha2` ·
`miniz_oxide`), 그리고 그 다섯에서 lock 의 의존 관계로 닿는 전이 의존성뿐이다. `rcmw` 가 직접 쓰는
크레이트는 다섯 안에 있다. 모두 crates.io 에서 오고 checksum 이 있다. Python 감독자의 「표준
라이브러리만 import」 잠금(`test_job_supervisor_m5tb.py:101`, RL52)의 Rust 쪽 짝이다.
"""

from __future__ import annotations

import json
import re
import sys
import tomllib

import pytest

import rust_tool

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

# `windows-sys` 는 Windows 에서만 들어온다(`[target.'cfg(windows)'.dependencies]`, M14 결정 733)
ALLOWED = frozenset({"libc", "serde", "serde_json", "sha2", "miniz_oxide", "windows-sys"})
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
    for table in manifest.get("target", {}).values():  # `[target.'cfg(…)'.dependencies]`
        for kind in ("dependencies", "build-dependencies", "dev-dependencies"):
            declared |= set(table.get(kind, {}))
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
    lock = LOCK.read_text(encoding="utf-8")
    manifest = CRATE_MANIFEST.read_text(encoding="utf-8")
    assert lock_problems(lock, manifest) == []


def test_rw27_a_crate_outside_the_allow_list_is_named():
    # rcmw 의 의존 목록 첫 줄(`libc`) 뒤에 끼운다 — 목록 끝 모양(`miniz_oxide` 가 더 있음)에 기대지
    # 않는다(M5u PR4 가 miniz_oxide 를 더했다)
    lock = LOCK.read_text(encoding="utf-8").replace(
        'dependencies = [\n "libc",\n', 'dependencies = [\n "libc",\n "tar",\n', 1
    )
    lock += (
        f'\n[[package]]\nname = "tar"\nversion = "0.4.0"\nsource = "{CRATES_IO}"\nchecksum = "00"\n'
    )
    manifest = CRATE_MANIFEST.read_text(encoding="utf-8") + '\n[dev-dependencies]\nflate2 = "1"\n'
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
    locked = {p["name"] for p in tomllib.loads(LOCK.read_text(encoding="utf-8"))["package"]}
    assert resolved == locked


#: 의존성 원칙의 새 문장(결정 371 · Q10 (a)) — PLAN 은 명세 §5 PR0 편집 표의 E2 · E3 · E5, 규칙
#: 문서 둘은 §4.6 의 추천 문장(E6 · E7)
_DEPENDENCY_RULE = {
    "PLAN.md": (
        # E2 — 「의존성 원칙」
        "Python 패키지(wheel)는 런타임 의존성 0 그대로다",
        "원격 워커의 Rust 바이너리 `rcmw` 는 별도 산출물이고 `rust/Cargo.lock` 에 고정한"
        " 허용 목록의 크레이트만 정적으로 넣는다(M5u 결정 368 · 371)",
        # E3 — 이식성 줄
        "런타임 의존성 0(wheel 기준 — 워커 바이너리는 PLAN 「의존성 원칙」).",
        # E5 — 결정 8 행
        "| Python 3.11+, 런타임 의존성 0, TOML 설정, 내부 UTC"
        " — 원격 워커 바이너리는 Rust(M5u 결정 371) |",
    ),
    "AGENTS.md": ("**Zero runtime dependencies in the Python package.**", "`rust/Cargo.lock`"),
    "CONTRIBUTING.md": (
        "**Zero runtime dependencies in the Python package.**",
        "`rust/Cargo.lock`",
    ),
}


def test_rw27_the_dependency_rule_names_the_worker_binary_everywhere():
    """PLAN 의 「런타임 의존성 0」 문장 셋(E2 · E3 · E5)이 AGENTS.md · CONTRIBUTING.md(E6 · E7)와
    같은 뜻이다: wheel 은 의존성 0, 워커 바이너리 `rcmw` 는 lock 에 고정한 허용 목록 크레이트만.
    옛 문장 「**의존성 원칙**: 런타임 의존성 0(」 는 남지 않는다."""
    root = rust_tool.ROOT
    missing = [
        (name, phrase)
        for name, phrases in _DEPENDENCY_RULE.items()
        for phrase in phrases
        if phrase not in " ".join((root / name).read_text(encoding="utf-8").split("\n"))
    ]
    assert missing == []
    assert "**의존성 원칙**: 런타임 의존성 0(" not in (root / "PLAN.md").read_text(encoding="utf-8")


# ── M14 R1: Windows 용 플랫폼 층(`rcmw::os`, 결정 733 · 738) ──────────────────────────────────

SRC = rust_tool.RUST_DIR / "rcmw" / "src"
OS_DIR = SRC / "os"
windows_only = pytest.mark.skipif(sys.platform != "win32", reason="Windows 에서만 돈다")


def _windows_sys_features_used() -> set[str]:
    """소스가 `windows_sys::Win32::A::B` 로 쓰는 모듈마다의 기능 이름(`Win32_A_B`)."""
    used: set[str] = set()
    for path in SRC.rglob("*.rs"):
        text = path.read_text(encoding="utf-8")
        # `use windows_sys::Win32::A::B::{…};` 나 `…::B::이름;` 만 쓴다 — 경로를 인라인으로 쓰면
        # 이 시험이 못 읽으므로 그 모양을 거절한다
        found = list(re.finditer(r"windows_sys::Win32::((?:\w+::)+)(?:\{|\w+;)", text))
        inline = f"{path.name}: write windows_sys paths as `use windows_sys::Win32::A::B::…;`"
        assert len(found) == text.count("windows_sys::"), inline
        for m in found:
            used.add("Win32_" + "_".join(m.group(1).split("::")[:-1]))
    return used


def test_wm72_windows_sys_enables_only_the_features_the_code_uses():
    """`windows-sys` 의 기능은 쓰는 모듈에 필요한 것뿐이다 — 안 쓰는 기능을 켜 두지 않는다.
    모듈 `A::B` 는 기능 `Win32_A_B` 가 켜고, 그 기능은 부모 `Win32_A` 도 함께 켠다."""
    manifest = tomllib.loads(CRATE_MANIFEST.read_text(encoding="utf-8"))
    dep = manifest["target"]["cfg(windows)"]["dependencies"]["windows-sys"]
    assert dep.get("default-features") is False
    declared = set(dep["features"])
    used = _windows_sys_features_used()
    assert used, "no windows_sys path found in rust/rcmw/src"
    wanted = {"_".join(f.split("_")[:i]) for f in used for i in range(2, len(f.split("_")) + 1)}
    unused = sorted(f for f in declared if f not in wanted)
    assert unused == []
    missing = sorted(f for f in used if f not in declared)
    assert missing == []


@windows_only
@pytest.mark.slow
def test_wm72_cargo_build_on_windows_has_no_errors():
    """Windows 의 기본 대상(`x86_64-pc-windows-msvc`)에서 `cargo build --locked` 가 오류 0 이다.
    R2 에서 모든 모듈을 옮겼다 — `not_yet` 자리표시는 없다(WM106)."""
    done = rust_tool.cargo("build", "--locked", "--message-format", "short")
    errors = [line for line in (done.stdout + done.stderr).splitlines() if ": error" in line]
    assert errors == [] and done.returncode == 0, "; ".join(errors[:10]) or done.stderr[-1500:]


@pytest.mark.slow
def test_wm72_wm73_the_platform_layer_unit_tests_pass_on_this_os(request):
    """`cargo test os::` — 이 OS 의 플랫폼 층 단위 시험이 모두 초록이다. macOS · Linux 에서는 같은
    이름의 `os::unix` 시험이 도는 것이 WM73(POSIX 동작 그대로)의 한 조각이다."""
    passed, output = rust_tool.cargo_test("os::", request)
    assert passed >= 8, output[-1500:]


@pytest.mark.slow
def test_wm78_the_session_lock_byte_is_shared_by_both_directions(request):
    """Python 워커와 rcmw 가 같은 잠금 바이트를 다툰다: Rust 쪽 짝 시험(상수 자리 · 쥔 쪽이 있으면
    다른 쪽은 「쥠」 · 풀면 잡힘)이 돈다. 상수는 시험 도구의 Python 쪽 값과 같다(결정 738)."""
    text = (OS_DIR / "mod.rs").read_text(encoding="utf-8")
    m = re.search(r"pub const LOCK_BYTE_OFFSET: u64 = 1 << (\d+);", text)
    assert m is not None
    assert 1 << int(m.group(1)) == rust_tool.WINDOWS_LOCK_OFFSET == 2**40
    passed, output = rust_tool.cargo_test("os::tests::wm78", request)
    assert passed >= 3, output[-1500:]
    py = rust_tool.RUST_DIR.parent / ".venv" / "Scripts" / "python.exe"
    if sys.platform == "win32" and not py.is_file():
        # Rust 쪽 짝 시험은 이 파이썬이 없으면 말만 하고 넘어간다 — 초록으로 세지 않고 까닭을 남긴다
        pytest.skip("the Python/rcmw lock pair test was not run: no .venv/Scripts/python.exe here")


@windows_only
def test_wm72_the_windows_build_lock_retries_only_a_busy_lock(monkeypatch):
    """`_windows_lock` 은 잠금이 차 있을 때(EACCES · EDEADLK)만 다시 해 본다. 그 밖의 오류(잘못된
    fd 등)를 삼키고 영원히 돌면 빌드 잠금이 조용히 멈춘다."""
    import errno

    calls: list[int] = []
    sleeps: list[float] = []
    plan = [OSError(errno.EACCES, "busy"), OSError(errno.EDEADLK, "busy"), None]

    def locking(fd, mode, size):
        calls.append(mode)
        if mode == rust_tool.msvcrt.LK_NBLCK and plan:
            step = plan.pop(0)
            if step is not None:
                raise step

    monkeypatch.setattr(rust_tool.msvcrt, "locking", locking)
    monkeypatch.setattr(rust_tool.os, "lseek", lambda fd, pos, how: pos)
    monkeypatch.setattr(rust_tool.time, "sleep", sleeps.append)
    with rust_tool._windows_lock(0):
        pass
    assert len(sleeps) == 2, "a busy lock is retried"

    calls.clear()
    sleeps.clear()

    def broken(fd, mode, size):
        calls.append(mode)
        raise OSError(errno.EBADF, "bad file descriptor")

    def no_retry(seconds):
        raise AssertionError("a lock error that is not 'busy' was retried")

    monkeypatch.setattr(rust_tool.msvcrt, "locking", broken)
    monkeypatch.setattr(rust_tool.time, "sleep", no_retry)
    with pytest.raises(OSError) as raised, rust_tool._windows_lock(0):
        pass
    assert raised.value.errno == errno.EBADF
    assert len(calls) == 1
