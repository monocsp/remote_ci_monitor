# ruff: noqa: F811  # 픽스처(`srv` · `win_target` …)를 가져와 인자로 받는다
"""M17 PR8 4라운드 — Windows 대상은 받기 전에 파일 이름의 도착 자리 전체를 본다(H4).

옛 메인은 진짜 HTTP 서버 + 주입 시계, 대상의 러너는 진짜 `WorkerClient` 다. 목록은 시험이
바꿔 끼운다.
"""

from __future__ import annotations

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become
from test_e2e_handover import LOGS, Bed, seed_files, srv  # noqa: F401
from test_m17_pr8_become import fake_private, iso, win_target, windows_bed  # noqa: F401


def entry(path: str, size: int = 3, mtime: int = 1) -> dict:
    return {"path": path, "size": size, "mtime_ns": mtime}


def listing_of(bed, *names: str) -> list[str]:
    """A 가 이 이름들을 준다고 한다. 받으려 든 파일 이름을 모은다."""
    asked: list[str] = []
    bed.client.handover_files = lambda hid, phase: [entry(n) for n in names]
    real = bed.client.handover_fetch

    def fetch(what, hid, dest, *, path=None, on_bytes=None):
        asked.append(str(path))
        return real(what, hid, dest, path=path, on_bytes=on_bytes)

    bed.client.handover_fetch = fetch
    return asked


@pytest.mark.parametrize(
    "bad",
    [
        "C:/Windows/system.ini",
        "c:evil.txt",
        "shelf/C:evil",
        "shelf/a.txt:stream",
        "//server/share/x",
    ],
)
def test_h4_a_windows_target_refuses_drive_qualified_and_absolute_names_before_downloading(
    win_target, srv, tmp_path, bad
):
    seed_files(srv, LOGS)
    bed = windows_bed(tmp_path, srv, win_target)
    asked = listing_of(bed, "shelf/ok.txt", bad)
    assert bed.run() == "refused"
    assert asked == []  # 받기 전에, 봉인 전에 거절했다
    assert bed.last()["code"] == become.CODE_FILE_NAMES
    assert bed.run_file() is None  # 이 기기에는 아무것도 남지 않는다


@pytest.mark.parametrize(
    "names",
    [
        ("shelf/Report.zip", "shelf/report.zip"),
        ("shelf/ÄB.txt", "shelf/äb.txt"),
        ("jobs/x/a.txt", "jobs/x/a.txt."),
        ("jobs/Dir", "jobs/dir/inner.txt"),
    ],
)
def test_h4_two_source_names_that_share_a_windows_destination_are_refused(
    win_target, srv, tmp_path, names
):
    seed_files(srv, LOGS)
    bed = windows_bed(tmp_path, srv, win_target)
    asked = listing_of(bed, *names)
    assert bed.run() == "refused"
    assert asked == []
    assert bed.last()["code"] == become.CODE_FILE_NAMES
    assert bed.last().get("missing")  # 어느 이름이 겹치는지 싣는다


def test_h4_the_same_names_are_fine_on_a_case_sensitive_target(srv, tmp_path):
    seed_files(srv, LOGS)
    bed = Bed(tmp_path, srv)  # POSIX 대상 — 이 점검은 Windows 대상의 것이다
    asked = listing_of(bed, "shelf/Report.zip", "shelf/report.zip")
    # 점검은 통과한다(받기는 시험 목록의 파일이 A 에 없어 실패할 수 있다)
    bed.run()
    assert bed.last().get("code") != become.CODE_FILE_NAMES
    assert asked is not None


@pytest.mark.parametrize("bad", ["C:/x", "a:b", "x/../../y", "a" + chr(92) + "b"])
def test_h4_safe_rel_refuses_windows_destinations_that_leave_the_staging_folder(bad):
    with pytest.raises(become._Rollback):
        become._safe_rel(bad, windows=True)


def test_h4_safe_rel_keeps_a_colon_name_on_a_posix_target():
    assert become._safe_rel("shelf/a:b", windows=False) == "shelf/a:b"
