"""M17 R3 — 릴리스 워크플로가 Windows 용 `rcmw.exe` 를 짓고 시험하고 올린다 (`docs/m17-workplan.md`
§4.10, WM84 · WM81).

워크플로 글을 읽는 시험이다(YAML 파서는 없다 — `tests/test_ci_release_workflow.py` 와 같은 줄 스캔).
`release.yml` 에는 `rcmw-build-windows` 와 `rcmw-smoke-windows` 가 있고, `github-release` 와
`pypi` 는 둘의 스모크를 기다리며, `SHA256SUMS` 는 두 줄이다. `ci.yml` 에는 손으로만 도는
Windows 짓기 잡이 있다(릴리스 때 처음 지어 보는 일이 없게). 스크립트 조각은 진짜 bash 로 돌려 본다.
"""

from __future__ import annotations

import hashlib
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

from remote_ci_monitor import worker_binaries as wb
from remote_ci_monitor.core import install as ci
from test_ci_release_workflow import (
    RELEASE,
    WORKFLOWS,
    _artifact_names,
    has,
    job_block,
    needs_bash,
    needs_of,
    read,
    run_scripts,
    top_block,
)

WIN = "x86_64-pc-windows-msvc"
MAC = "aarch64-apple-darwin"
CI_YML = WORKFLOWS / "ci.yml"
WIN_JOBS = ("rcmw-build-windows", "rcmw-smoke-windows")


def bash() -> str:
    """시험이 돌리는 bash. Windows 에서 PATH 의 `usr/bin/bash.exe` 는 명령 치환 `$(…)` 이 비어
    나온다 — Git 의 `bin/bash.exe`(같은 설치의 짝)가 정상이라 그것을 쓴다."""
    found = shutil.which("bash") or "bash"
    if sys.platform == "win32":
        twin = Path(found).parents[2] / "bin" / "bash.exe"
        if twin.is_file():
            return str(twin)
    return found


def head_of(block: str) -> str:
    return block.split("steps:", 1)[0]


# ── 짓기 ────────────────────────────────────────────────────────────────────


def test_wm84_the_release_workflow_has_a_windows_build_and_a_windows_smoke_job():
    text = read(RELEASE)
    for job in WIN_JOBS:
        head = head_of(job_block(text, job))
        assert has(head, r"^\s*runs-on:\s*windows-latest\s*$"), job
        # 모든 잡처럼 그 태그를 받는다 — 불려 왔을 때 기본 ref 는 호출한 쪽의 sha 다
        assert has(head, r"^\s*TAG:\s*\$\{\{\s*inputs\.tag \|\| github\.ref_name\s*\}\}"), job
        assert has(job_block(text, job), r"^\s*ref:\s*refs/tags/\$\{\{\s*env\.TAG\s*\}\}"), job
        assert has(head, r"^\s*shell:\s*bash\s*$"), f"{job}: the scripts are bash on every runner"


def test_wm84_the_windows_build_uses_the_pinned_toolchain_locked_and_remapped():
    build = job_block(read(RELEASE), "rcmw-build-windows")
    assert has(build, r"^\s*working-directory:\s*rust\s*$"), "cargo runs in rust/"
    assert "rustup" in build and "rustup default" not in build  # rust-toolchain.toml 의 판
    assert has(build, r"cargo build --release --locked\b")
    # 빌드 머신 경로(패닉 메시지의 소스 경로)를 지운다 — 스모크 시험이 같은 플래그의 바이트를 본다.
    # Windows 러너의 경로는 cygpath 로 Windows 꼴로 바꿔야 rustc 가 그 접두사를 알아본다
    from test_rust_smoke_m5u import REMAP

    for flag in REMAP:
        assert "--remap-path-prefix=" + flag.format(workspace="$WS", home="$HM") in build, flag
    assert has(build, r'WS=\$\(cygpath -w "\$GITHUB_WORKSPACE"\)')
    assert has(build, r'HM=\$\(cygpath -w "\$HOME"\)')
    assert has(build, r"cp target/release/rcmw\.exe \.\./rcmw-out/x86_64-pc-windows-msvc/rcmw\.exe")
    assert has(build, rf"sha256sum [^\n]*{WIN}/rcmw\.exe")
    assert "name: rcmw-windows" in build


def test_wm84_the_windows_build_runs_a_check_on_the_runner_arch_before_cargo():
    build = job_block(read(RELEASE), "rcmw-build-windows")
    lines = [ln.strip() for ln in build.splitlines() if "uname -m" in ln]
    assert len(lines) == 1, lines
    assert build.index(lines[0]) < build.index("cargo build"), "the check runs before the build"
    assert "x86_64" in lines[0] and "::error::" in lines[0]


@needs_bash
def test_wm84_the_windows_build_refuses_a_runner_that_is_not_x86_64(tmp_path: Path):
    # 그 줄을 진짜 bash 로, 가짜 `uname` 을 PATH 앞에 두고 돌린다(macOS 잡의 같은 시험과 같은 방식)
    build = job_block(read(RELEASE), "rcmw-build-windows")
    (line,) = [ln.strip() for ln in build.splitlines() if "uname -m" in ln]
    fake = tmp_path / "bin"
    fake.mkdir()
    # Windows 의 Git bash 는 `C:/x` 꼴 경로를 `/c/x` 로 받는다
    posix = fake.as_posix()
    if posix[1:3] == ":/":
        posix = f"/{posix[0].lower()}{posix[2:]}"
    for arch, want in (("x86_64", 0), ("aarch64", 1)):
        (fake / "uname").write_bytes(f"#!/bin/sh\necho {arch}\n".encode())
        (fake / "uname").chmod(0o755)
        done = subprocess.run(
            [bash(), "-c", f'PATH="{posix}:$PATH"; {line}'],
            capture_output=True,
            text=True,
            timeout=30,
            check=False,
        )
        assert done.returncode == want, (arch, done.stdout, done.stderr)
        if want:
            assert "::error::" in done.stdout + done.stderr, done


# ── 연기 시험 ────────────────────────────────────────────────────────────────


def test_wm84_the_windows_smoke_runs_the_smoke_tests_on_the_built_file_and_does_not_build():
    smoke = job_block(read(RELEASE), "rcmw-smoke-windows")
    assert needs_of(head_of(smoke)) == {"rcmw-build-windows"}
    assert "name: rcmw-windows" in smoke and "actions/download-artifact@v4" in smoke
    assert has(
        smoke,
        rf"RCMW_SMOKE_BINARY=[^\n]*{WIN}/rcmw\.exe[^\n]*tests/test_rust_smoke_win_m17\.py",
    )
    assert has(smoke, rf"sha256sum [^\n]*{WIN}/rcmw\.exe"), "the sha256 of the same file"
    assert "cargo build" not in smoke, "the smoke must not build its own binary"


def test_wm84_the_release_and_pypi_wait_for_both_smokes():
    # 스모크가 하나라도 빨가면 Release 도 wheel 도 나가지 않는다(fail-open 금지)
    text = read(RELEASE)
    for job in ("github-release", "pypi"):
        needs = needs_of(head_of(job_block(text, job)))
        assert {"smoke", "rcmw-smoke", "rcmw-smoke-windows"} <= needs, (job, needs)


def test_wm84_the_publishing_jobs_do_not_build_the_windows_binary_either():
    text = read(RELEASE)
    for job in ("github-release", "pypi"):
        block = job_block(text, job)
        for word in ("cargo", "rustup", "rustc", "windows-latest"):
            assert word not in block, (job, word)


# ── 올리기 · SHA256SUMS ──────────────────────────────────────────────────────


def sums_script() -> str:
    (script,) = [s for s in run_scripts(read(RELEASE)) if "SHA256SUMS" in s and "sha256sum" in s]
    return script


def test_wm84_the_release_downloads_both_artifacts_into_the_same_folder():
    gh = job_block(read(RELEASE), "github-release")
    assert _artifact_names(gh, "download-artifact") == {"dist", "rcmw", "rcmw-windows"}
    paths = re.findall(r"name:\s*rcmw(?:-windows)?\n\s+path:\s*(\S+)", gh)
    assert paths == ["rcmw-out", "rcmw-out"], paths


def test_wm84_the_release_uploads_the_exe_asset_named_like_the_installer_asks_for_it():
    gh = job_block(read(RELEASE), "github-release")
    uploads = re.findall(r"^\s*gh release (?:upload|create) [^\n]*$", gh, re.M)
    assert uploads and all(ci.RUST_TARGETS[1].asset in line for line in uploads), uploads
    assert all(ci.RUST_TARGETS[0].asset in line and "SHA256SUMS" in line for line in uploads)


@needs_bash
def test_wm84_the_sums_step_writes_one_line_per_target_that_the_server_and_installer_read(
    tmp_path: Path,
):
    out = tmp_path / "rcmw-out"
    for t in ci.RUST_TARGETS:
        (out / t.target).mkdir(parents=True)
        (out / t.target / t.file).write_bytes(f"binary of {t.target}".encode())
    done = subprocess.run(
        [bash(), "-e", "-o", "pipefail"],
        input=sums_script().encode(),  # 바이트로 — 글 모드는 Windows 에서 줄 끝을 CRLF 로 바꾼다
        cwd=tmp_path,
        capture_output=True,
        timeout=60,
        check=False,
    )
    assert done.returncode == 0, done.stderr.decode()
    lines = (out / "SHA256SUMS").read_text().splitlines()
    assert len(lines) == 2, lines  # 한 줄이던 것이 두 줄이 된다
    got = ci.parse_sums("\n".join(lines))
    for t in ci.RUST_TARGETS:
        want = hashlib.sha256(f"binary of {t.target}".encode()).hexdigest()
        assert got[t.sums_key] == want, t  # 설치기가 읽는 이름
        assert got[f"{t.target}/{wb.binary_name(t.target)}"] == want  # 서버가 읽는 이름
        assert (out / t.asset).read_bytes() == f"binary of {t.target}".encode()  # 올리는 자산


# ── ci.yml — 손으로 돌리는 Windows 짓기 ────────────────────────────────────────


def test_wm84_ci_yml_has_a_manual_windows_build_job_that_runs_the_cargo_tests():
    text = read(CI_YML)
    on = top_block(text, "on")
    assert set(re.findall(r"^[ \t]+([A-Za-z_]+):", on, re.M)) == {"workflow_dispatch"}
    job = job_block(text, "rcmw-windows")
    head = head_of(job)
    assert has(head, r"^\s*runs-on:\s*windows-latest\s*$")
    assert has(head, r"^\s*shell:\s*bash\s*$")
    assert has(job, r"^\s*working-directory:\s*rust\s*$")
    assert has(job, r"cargo build --release --locked -p rcmw\b")
    assert has(job, r"cargo test --locked\b")
    assert "rustup" in job and "rustup default" not in job  # rust-toolchain.toml 의 판
    # 릴리스 잡과 같은 시험을 이 바이너리에 돌린다 — 릴리스 때 처음 보는 일이 없다
    assert has(job, r"RCMW_SMOKE_BINARY=[^\n]*rcmw\.exe[^\n]*tests/test_rust_smoke_win_m17\.py")


def test_b_f3_the_windows_ci_build_remaps_the_build_machine_paths_like_the_release_build():
    # 스모크가 그 플래그의 바이트(패닉 메시지에 소스 경로가 없다)를 본다 —
    # 같은 종류의 빌드에 돌려야 한다
    job = job_block(read(CI_YML), "rcmw-windows")
    from test_rust_smoke_m5u import REMAP

    for flag in REMAP:
        assert "--remap-path-prefix=" + flag.format(workspace="$WS", home="$HM") in job, flag
    assert has(job, r'WS=\$\(cygpath -w "\$GITHUB_WORKSPACE"\)')
    assert has(job, r'HM=\$\(cygpath -w "\$HOME"\)')
    build = job.index("cargo build --release --locked -p rcmw")
    assert job.index("export RUSTFLAGS=") < build, "the flags are set in the step that builds"
    assert job.index("RCMW_SMOKE_BINARY=") > build


def test_s_f4_the_smoke_on_a_ci_runner_never_builds_a_binary_of_its_own(tmp_path: Path):
    # `RCMW_SMOKE_BINARY` 가 비어 오는 잡(경로를 만드는 줄이 깨졌을 때)이 새로 지은 파일로
    # 통과하면 그 잡이 올릴 파일은 시험 받지 않은 것이다
    from test_rust_smoke_win_m17 import given_binary

    exe = tmp_path / "rcmw.exe"
    exe.write_bytes(b"MZ")
    assert given_binary(str(exe), True) == exe
    assert given_binary("", False) is None, "a developer PC builds its own checkout"
    with pytest.raises(AssertionError, match="RCMW_SMOKE_BINARY"):
        given_binary("", True)
    with pytest.raises(AssertionError, match="not an .exe file"):
        given_binary(str(tmp_path / "missing.exe"), True)


def test_wm84_the_windows_ci_job_is_not_part_of_the_aggregate_the_ruleset_names():
    # 집계 잡 `test` 의 needs 는 그대로다 — 손으로 도는 보조 잡이 필수 체크를 늘리지 않는다
    test = job_block(read(CI_YML), "test")
    assert "rcmw-windows" not in head_of(test)
