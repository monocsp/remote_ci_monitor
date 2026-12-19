"""M17 R3 — 설치기가 Rust 워커 바이너리를 둘 다 둔다 (`docs/m17-workplan.md` §4.7 · §4.10, WM81).

`install.place_binaries` 는 릴리스의 macOS arm64 판과 Windows x64 판(`rcmw.exe`)을 `SHA256SUMS` 의
줄과 맞춰 서버의 `worker_binaries_dir` 에 둔다. 가짜 릴리스와 가짜 서비스 관리자를 쓰는 M8 의
`CoordRig` 를 빌려 쓰므로 그 모듈이 쓰는 `fcntl` 이 있는 OS(macOS · Linux)에서 돈다.
"""

from __future__ import annotations

import pytest

pytest.importorskip("fcntl")

from m8_release_fixture import WIN_ASSET  # noqa: E402
from remote_ci_monitor import worker_binaries as wb  # noqa: E402
from remote_ci_monitor.core import install as ci  # noqa: E402
from test_install_coordinator_m8 import CoordRig  # noqa: E402
from test_install_m8 import VERSION  # noqa: E402

MAC = "aarch64-apple-darwin"
WIN = "x86_64-pc-windows-msvc"


@pytest.fixture
def rig(tmp_path, monkeypatch) -> CoordRig:
    return CoordRig(tmp_path, monkeypatch)


def test_wm81_the_installer_places_the_macos_and_the_windows_binary_with_one_sums_file(rig):
    body = rig.release.publish(VERSION, b"the real rcmw bytes")
    assert rig.run() == 0, rig.text()
    base = rig.binaries_folder() / VERSION
    assert (base / MAC / "rcmw").read_bytes() == body
    assert (base / WIN / "rcmw.exe").read_bytes() == body + b"-windows"
    sums = ci.parse_sums((base / "SHA256SUMS").read_text())
    assert set(sums) == {f"{MAC}/rcmw", f"{WIN}/rcmw.exe"}
    # 서버가 내준다: 두 target 모두 `judge` 가 연다
    for target in (MAC, WIN):
        served, why = wb.judge(rig.binaries_folder(), VERSION, target)
        assert served is not None and why is None, (target, why)
    assert (VERSION, WIN_ASSET) in rig.release.requests


def test_wm81_a_windows_binary_that_does_not_match_its_line_is_not_placed_and_macos_is(rig):
    rig.release.publish(VERSION)
    rig.release.assets[(VERSION, WIN_ASSET)] = b"changed after the sums were written"
    assert rig.run() == 0, rig.text()  # 설치의 종료 코드는 그대로다(IN48)
    base = rig.binaries_folder() / VERSION
    assert (base / MAC / "rcmw").is_file()
    assert not (base / WIN).exists() or not (base / WIN / "rcmw.exe").exists()
    assert "its checksum does not match SHA256SUMS" in rig.text()


def test_wm81_a_release_from_before_the_windows_binary_places_macos_and_says_nothing_more(rig):
    rig.release.publish(VERSION, windows=False)
    assert rig.run() == 0, rig.text()
    base = rig.binaries_folder() / VERSION
    assert (base / MAC / "rcmw").is_file() and not (base / WIN).exists()
    assert "Rust workers will run the Python worker" not in rig.text()


def test_wm81_a_folder_with_both_binaries_is_already_placed_and_one_without_the_windows_one_is_not(
    rig,
):
    from remote_ci_monitor import install

    rig.release.publish(VERSION)
    assert rig.run() == 0, rig.text()
    base = rig.binaries_folder() / VERSION
    assert all(install._already_placed(base, t) for t in ci.RUST_TARGETS)  # 다시 받지 않는다
    (base / WIN / "rcmw.exe").unlink()
    assert install._already_placed(base, ci.RUST_TARGETS[0])
    assert not install._already_placed(base, ci.RUST_TARGETS[1])  # 줄이 있는데 파일이 없다


def test_wm81_a_sums_file_without_the_windows_line_counts_as_a_release_without_it(rig):
    from remote_ci_monitor import install

    rig.release.publish(VERSION, windows=False)
    assert rig.run() == 0, rig.text()
    base = rig.binaries_folder() / VERSION
    assert install._already_placed(base, ci.RUST_TARGETS[0])
    assert install._already_placed(base, ci.RUST_TARGETS[1])  # 그 릴리스가 싣지 않은 것이다
