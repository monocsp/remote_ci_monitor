"""M17 R3 — 서버가 내주는 `rcmw` 의 target 목록 (`docs/m17-workplan.md` §4.10, WM81).

R2 는 `SERVED_TARGETS` 에 Windows 를 더했지만 `rcm check --config` 의 `local rcmw` 행이 보는
`CHECK_TARGETS` 는 POSIX 하나로 두어 POSIX 출력을 바이트 단위로 지켰다. R3 가 릴리스에 Windows 판을
싣는다(`release.yml`) — 그래서 점검 대상도 내주는 target 전부다. 이 파일은 어느 OS 에서나 돈다
(파일 시스템 · 환경만 쓰고 Windows API 를 부르지 않는다).
"""

from __future__ import annotations

import hashlib
from pathlib import Path

import pytest

from remote_ci_monitor import __version__, worker_launch
from remote_ci_monitor import worker_binaries as wb
from remote_ci_monitor.config import ServerConfig
from remote_ci_monitor.core import install as ci

WIN = "x86_64-pc-windows-msvc"
MAC = "aarch64-apple-darwin"


def stage_all(
    folder: Path, data: bytes = b"MZ" + b"\0" * 512, *, only: tuple[str, ...] = ()
) -> str:
    """내주는 target 의 바이너리와 `SHA256SUMS` 를 운영자처럼 `worker_binaries_dir` 에 둔다."""
    lines = []
    sha = hashlib.sha256(data).hexdigest()
    for target in only or wb.SERVED_TARGETS:
        name = wb.binary_name(target)
        leaf = folder / __version__ / target
        leaf.mkdir(parents=True, exist_ok=True)
        (leaf / name).write_bytes(data)
        (leaf / name).chmod(0o755)
        lines.append(f"{sha}  {target}/{name}\n")
    (folder / __version__ / wb.SUMS_NAME).write_text("".join(lines))
    return sha


def test_wm81_the_check_targets_are_the_served_targets():
    # R2 가 POSIX 출력을 지키려고 둔 갈라짐을 R3 가 닫는다 — 내주는 target 은 점검도 한다
    assert wb.CHECK_TARGETS == wb.SERVED_TARGETS == (MAC, WIN)


def test_wm81_the_check_row_warns_for_a_windows_binary_the_release_did_not_place(tmp_path):
    cfg = ServerConfig()
    folder = tmp_path / "binaries"
    cfg.server.worker_binaries_dir = str(folder)
    stage_all(folder, only=(MAC,))  # macOS 판만 둔 서버 — 옛 릴리스 · 아직 옮기지 않은 서버
    row = wb.local_rcmw_row(cfg)
    assert row == (
        "local rcmw",
        None,
        f"no rcmw {__version__} for {WIN} in {folder} — Rust workers will run the Python worker",
    )


def test_wm81_the_check_row_is_ok_only_when_every_served_target_is_there(tmp_path):
    cfg = ServerConfig()
    folder = tmp_path / "binaries"
    cfg.server.worker_binaries_dir = str(folder)
    stage_all(folder)
    assert wb.local_rcmw_row(cfg) == (
        "local rcmw",
        True,
        f"{__version__} · {MAC} · {WIN} · {folder}",
    )


def test_wm81_a_windows_binary_whose_sums_line_names_another_file_is_not_served(tmp_path):
    # `SHA256SUMS` 의 줄 이름은 `<target>/rcmw.exe` 다. `rcmw`(POSIX 이름)로 적힌 줄은 줄이 아니다
    folder = tmp_path / "binaries"
    stage_all(folder)
    sums = folder / __version__ / wb.SUMS_NAME
    sums.write_text(sums.read_text().replace(f"{WIN}/rcmw.exe", f"{WIN}/rcmw"))
    assert wb.served_binary(folder, __version__, WIN) is None
    assert wb.served_binary(folder, __version__, MAC) is not None


def test_s_f7_a_binary_that_is_there_without_its_sums_line_names_the_missing_line(tmp_path):
    # 파일은 있는데 `SHA256SUMS` 에 그 줄이 없다 — 운영자가 고칠 것은 줄이다. 파일이 없는
    # 것(위 시험)과 같은 글이면 어디를 봐야 할지 모른다
    cfg = ServerConfig()
    folder = tmp_path / "binaries"
    cfg.server.worker_binaries_dir = str(folder)
    stage_all(folder)
    sums = folder / __version__ / wb.SUMS_NAME
    sums.write_text("".join(ln for ln in sums.read_text().splitlines(True) if WIN not in ln))
    served, why = wb.judge(folder, __version__, WIN)
    assert served is None
    assert why is not None and f"{WIN}/rcmw.exe" in why and wb.SUMS_NAME in why, why
    assert "has no line" in why
    row = wb.local_rcmw_row(cfg)
    assert row is not None and row[0] == "local rcmw" and row[1] is None
    assert f"{WIN}/rcmw.exe" in row[2] and "has no line" in row[2], row
    assert wb.judge(folder, __version__, MAC)[0] is not None, "the other target is unaffected"
    logged: list[str] = []
    wb.note_refusal(folder, __version__, WIN, why, logged.append)
    assert logged and "has no line" in logged[0], logged
    wb.note_refusal(folder, __version__, WIN, None, logged.append)  # 뒷정리 — 기억을 지운다


def test_wm81_the_published_message_on_posix_lists_both_served_targets(monkeypatch):
    # R2 → R3 인계 2: Windows 가 목록에 든 뒤 POSIX 의 「no rcmw is published」 글을 못 박는다
    monkeypatch.setattr(wb, "host_target", lambda: "x86_64-unknown-linux-gnu")
    with pytest.raises(worker_launch.LaunchError) as caught:
        worker_launch.served_target()
    assert str(caught.value) == (
        'implementation = "rust" needs rust_binary (or RCM_WORKER_RUST_BINARY) or the rcmw the '
        "server hands out — no rcmw is published for x86_64-unknown-linux-gnu (only "
        "aarch64-apple-darwin, x86_64-pc-windows-msvc); "
        'set rust_binary or use implementation = "python"'
    )


def test_wm81_an_unknown_platform_is_named_this_platform(monkeypatch):
    monkeypatch.setattr(wb, "host_target", lambda: None)
    with pytest.raises(worker_launch.LaunchError, match=r"no rcmw is published for this platform"):
        worker_launch.served_target()


# ── 설치기의 대상 목록 (core/install.py) ─────────────────────────────────────────────


def test_wm81_the_installer_places_exactly_what_the_server_serves():
    # 설치기가 받는 target 과 서버가 내주는 target 이 어긋나면 `rcm check` 의 행이 늘 warn 이다
    assert tuple(t.target for t in ci.RUST_TARGETS) == wb.SERVED_TARGETS


def test_wm81_each_installer_target_names_its_asset_and_its_sums_line_like_the_server_reads_it():
    for t in ci.RUST_TARGETS:
        name = wb.binary_name(t.target)
        assert t.sums_key == f"{t.target}/{name}"  # `judge` 가 `SHA256SUMS` 에서 찾는 줄 이름
        assert t.file == name  # 서버의 폴더 안 파일 이름
        assert t.asset.startswith(f"rcmw-{t.target}")  # 릴리스 자산 이름
    assert ci.RUST_TARGETS[0].asset == "rcmw-aarch64-apple-darwin"
    assert ci.RUST_TARGETS[1].asset == "rcmw-x86_64-pc-windows-msvc.exe"


def test_wm81_the_old_single_target_names_still_mean_the_macos_binary():
    # 다른 PR 이 쓰는 이름이다(`install.py`, 시험의 가짜 릴리스) — 뜻이 바뀌지 않는다
    assert (ci.RUST_TARGET, ci.RUST_ASSET, ci.SUMS_KEY) == (
        MAC,
        "rcmw-aarch64-apple-darwin",
        "aarch64-apple-darwin/rcmw",
    )


def test_wm81_the_sums_file_the_release_writes_has_a_line_per_target_and_parses():
    mac, win = "a" * 64, "b" * 64
    text = f"{mac}  {MAC}/rcmw\n{win}  {WIN}/rcmw.exe\n"
    got = ci.parse_sums(text)
    assert got == {f"{MAC}/rcmw": mac, f"{WIN}/rcmw.exe": win}
    assert {t.sums_key for t in ci.RUST_TARGETS} == set(got)
