# ruff: noqa: F811  # 픽스처(`srv` · `fake_services`)를 가져와 인자로 받는다
"""M17 PR8 4라운드 — 받는 중인 임시 파일은 옮기는 이름 공간 밖의 전용 폴더에만 둔다(M-e).

받는 폴더 `<staging>/files/` 안에는 옛 메인이 준 이름만 있다. 임시 파일은 `<staging>/.rcm-part/` 에
무작위 이름으로 두므로 `.rcm-part` 라는 이름의 원본 파일이나 폴더와 부딪히지 않는다.
옛 메인은 진짜 HTTP 서버 + 주입 시계, 대상의 러너는 진짜 `WorkerClient` 다.
"""

from __future__ import annotations

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become
from test_e2e_handover import LOGS, Bed, seed_files, srv  # noqa: F401

CLASH = {
    "jobs/3/.rcm-part": b"a file that carries the name of the temporary folder\n" * 9,
    "jobs/4/.rcm-part/inner.txt": b"a folder that carries it too\n" * 7,
}


def test_me_files_named_like_the_temporary_folder_arrive(srv, tmp_path):
    seed_files(srv, {**LOGS, **CLASH})
    bed = Bed(tmp_path, srv)
    assert bed.run() == "committed"
    for rel, data in CLASH.items():
        assert (bed.server_data / rel).read_bytes() == data


def test_me_every_download_is_written_under_the_dedicated_folder_outside_files(srv, tmp_path):
    seed_files(srv, {**LOGS, **CLASH})
    bed = Bed(tmp_path, srv)
    real = bed.client.inner.handover_fetch
    seen: list[tuple[str, str]] = []

    def fetch(what, hid, dest, *, path=None, on_bytes=None):
        staging = bed.runner._staging()
        if what == "file":
            seen.append((path, "inside-files" if (staging / "files") in dest.parents else "out"))
            assert dest.parent == staging / become.PART_FOLDER, dest
        return real(what, hid, dest, path=path, on_bytes=on_bytes)

    bed.client.handover_fetch = fetch
    assert bed.run() == "committed"
    assert seen and all(where == "out" for _, where in seen), seen


def test_me_a_resume_sweeps_the_temporary_folder_and_leaves_source_names_alone(srv, tmp_path):
    seed_files(srv, {**LOGS, **CLASH})
    bed = Bed(tmp_path, srv)
    real = bed.client.inner.handover_fetch
    seen: list[str] = []

    def fetch(what, hid, dest, *, path=None, on_bytes=None):
        seen.append(what)
        return real(what, hid, dest, path=path, on_bytes=on_bytes)

    bed.client.handover_fetch = fetch
    bed.stop_when = lambda: len(seen) >= 2  # 복사 도중에 멈춘다
    assert bed.run() == "stopped"
    bed.stop_when = None
    staging = bed.runner._staging()
    stale = staging / become.PART_FOLDER / "deadbeef0000.dl"
    stale.parent.mkdir(exist_ok=True)
    stale.write_bytes(b"left by the runner that was stopped")
    assert bed.resume() == "committed"
    assert not stale.exists()
    for rel, data in CLASH.items():
        assert (bed.server_data / rel).read_bytes() == data
