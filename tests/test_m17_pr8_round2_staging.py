# ruff: noqa: F811  # 픽스처(`srv` · `win_target` …)를 가져와 인자로 받는다
"""M17 PR8 2라운드 — 받는 중인 평문 폴더는 이어 받을 때도 믿지 않는다(R12).

옛 메인은 진짜 HTTP 서버 + 주입 시계, 대상의 러너는 진짜 `WorkerClient` 다. 모든 자리는 임시
폴더고 시간은 손으로 민다.
"""

from __future__ import annotations

import os
import sys

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become
from test_e2e_handover import LOGS, Bed, seed_files, srv  # noqa: F401
from test_m17_pr8_become import fake_private, iso, win_target, windows_bed  # noqa: F401


def link_dir(link, target) -> None:
    """`link` 를 `target` 으로 가는 링크(POSIX 는 심볼릭 링크, Windows 는 정션)로 만든다."""
    try:
        os.symlink(target, link, target_is_directory=True)
    except OSError:
        if sys.platform != "win32":
            pytest.skip("this host cannot make a symbolic link")
        import _winapi

        _winapi.CreateJunction(str(target), str(link))


def test_r12_the_staging_folder_is_checked_again_before_the_sealed_fetch(
    srv, tmp_path, monkeypatch
):
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    events: list[str] = []
    real_private = become.private_folder
    real_fetch = bed.client.inner.handover_fetch

    def private(folder):
        events.append("private")
        real_private(folder)

    def fetch(what, hid, dest, *, path=None, on_bytes=None):
        events.append(what)
        return real_fetch(what, hid, dest, path=path, on_bytes=on_bytes)

    monkeypatch.setattr(become, "private_folder", private)
    bed.client.handover_fetch = fetch
    assert bed.run() == "committed"
    privates = [i for i, e in enumerate(events) if e == "private"]
    assert len(privates) >= 3  # 만들 때 · 복사로 들어갈 때 · 봉인 뒤 받기로 들어갈 때
    assert privates[-1] < events.index("db")  # 마지막 점검이 DB 를 받기 전이다


def test_r12_a_staging_folder_that_is_a_link_is_refused_and_nothing_is_written_through_it(
    srv, tmp_path
):
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    bed.make_runner()  # 이름을 알아야 한다
    outside = tmp_path / "elsewhere"
    outside.mkdir()
    staging = bed.runner._staging()
    bed.server_data.mkdir(parents=True, exist_ok=True)
    link_dir(staging, outside)
    assert bed.runner.run() == "rolled_back"
    assert list(outside.iterdir()) == []  # 링크를 따라 무엇도 쓰지 않았다
    assert bed.last()["code"] == become.CODE_FETCH


def test_r12_a_download_never_reuses_or_truncates_an_existing_part_name(srv, tmp_path):
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    real = bed.client.inner.handover_fetch
    planted: list[str] = []

    def fetch(what, hid, dest, *, path=None, on_bytes=None):
        part = dest.with_name(dest.name + ".part")
        if not part.exists():  # 남이 미리 놓은 이름이다 — 따라 쓰거나 비우면 안 된다
            part.mkdir(parents=True)
            planted.append(str(part))
        return real(what, hid, dest, path=path, on_bytes=on_bytes)

    bed.client.handover_fetch = fetch
    assert bed.run() == "committed"
    assert planted


def test_r12_a_part_name_that_is_already_taken_is_never_written_into(srv, tmp_path, monkeypatch):
    import types

    from remote_ci_monitor import client as client_module

    real_hex = client_module.secrets.token_hex
    monkeypatch.setattr(  # 이름이 겹치는 경우를 만든다 — 임시 이름의 무작위 부분만 고정한다
        client_module,
        "secrets",
        types.SimpleNamespace(token_hex=lambda n=32: "0123456789ab" if n == 6 else real_hex(n)),
    )
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    real = bed.client.inner.handover_fetch
    refused: list[bool] = []

    def fetch(what, hid, dest, *, path=None, on_bytes=None):
        part = dest.parent / ".rcm-part" / "0123456789ab.part"  # 3라운드 O3: 전용 폴더의 이름이다
        if refused:
            return real(what, hid, dest, path=path, on_bytes=on_bytes)
        part.parent.mkdir(parents=True, exist_ok=True)
        part.write_bytes(b"SOMEONE ELSE")  # 첫 받기 직전에 남이 그 이름을 먼저 차지했다
        try:
            return real(what, hid, dest, path=path, on_bytes=on_bytes)
        except FileExistsError:
            refused.append(True)  # 있는 이름 위에는 쓰지 않고 실패한다
            raise

    bed.client.handover_fetch = fetch
    bed.run()
    assert refused == [True]  # 잘라 쓰고 받았다면 이 받기는 성공했을 것이다


def private_now(path) -> bool:
    """지금 이 폴더를 이 계정만 여나 — Windows 는 접근 목록, POSIX 는 모드."""
    if sys.platform == "win32":
        from remote_ci_monitor import winfiles

        return winfiles.private_problem(path) is None
    return (path.stat().st_mode & 0o077) == 0


def test_r12_the_folder_is_private_at_the_moment_of_every_download_including_a_resume(
    srv, tmp_path
):
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)
    real = bed.client.inner.handover_fetch
    seen: list[tuple[str, bool]] = []

    def fetch(what, hid, dest, *, path=None, on_bytes=None):
        staging = bed.runner._staging()
        seen.append((what, private_now(staging)))  # 받기가 시작되는 순간의 상태다
        return real(what, hid, dest, path=path, on_bytes=on_bytes)

    bed.client.handover_fetch = fetch
    # 복사 도중 멈췄다가(받다 만 `.part` 가 남는다) 새 러너가 이어 받는다
    bed.stop_when = lambda: len(seen) >= 1
    assert bed.run() == "stopped"
    bed.stop_when = None
    assert bed.resume() == "committed"
    assert len(seen) >= 3 and all(ok for _, ok in seen), seen
