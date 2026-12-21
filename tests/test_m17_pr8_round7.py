# ruff: noqa: F811  # 픽스처(`srv` · `win_world` · `tasks` …)를 가져와 인자로 받는다
"""M17 PR8 7라운드 — 인계가 쓰는 파일 이름의 예약(K1), 못 쓴 떠남 표시의 대비(K2), 확인 못 한
새 서버의 DB 는 되돌리지 않는다(K3), 취소 뒤 계정 이름 풀이(K4), 마지막 동기화의 옛 이름
삭제(K5)."""

from __future__ import annotations

import hashlib
import os
import threading
from pathlib import Path

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become, coordinators, install, worker_keeper
from test_coordinators_merge import empty, merge, srv  # noqa: F401
from test_e2e_handover import LOGS, seed_files
from test_m17_pr8_become import fake_private, iso, win_target, windows_bed  # noqa: F401
from test_m17_pr8_round1_prepare import SERVER, prepared_xml, tasks  # noqa: F401
from test_m17_pr8_round2_merge import prepare_worker_task, win_world  # noqa: F401
from test_m17_pr8_round3_merge import fail_the_first_run
from test_m17_pr8_round4_files import entry, listing_of
from test_m17_pr8_round4_merge import OLD, old_worker

# ── K1: 인계가 대상 data_dir 에 쓰는 파일의 이름은 복사 파일이 쓸 수 없다 ──────────────────

RESERVED = [
    "handover-in.json",
    "HANDOVER-IN.JSON",
    "Handed-Over.json",
    "handed-over.json.",
    "handed-over.json ",
    "rcm.sqlite3",
    "RCM.SQLITE3",
    "rcm.sqlite3-wal",
    "RCM.sqlite3-SHM",
    "rcm.sqlite3-journal",
    "pair.key",
    "Pair.Key.",
    "pair.key.tmp-12-abcd",
    ".handover-0123abcd",
    "rcm.sqlite3/inside",
]


@pytest.mark.parametrize("name", RESERVED)
def test_k1_a_copied_file_cannot_take_the_name_of_a_handover_control_file(name):
    found = become.windows_destination_problem({"files": [name]})
    assert found is not None
    assert found[0] == name


@pytest.mark.parametrize(
    "name", ["handover-in.json.bak", "shelf/rcm.sqlite3", "pair.keys", "x.key"]
)
def test_k1_a_look_alike_name_is_still_welcome(name):
    assert become.windows_destination_problem({"files": [name]}) is None


@pytest.mark.parametrize("name", ["HANDOVER-IN.JSON", "Rcm.Sqlite3-Wal", "pair.key"])
def test_k1_the_check_step_refuses_a_control_file_name_before_anything_is_received(
    win_target, srv, tmp_path, name
):
    seed_files(srv, LOGS)
    bed = windows_bed(tmp_path, srv, win_target)
    asked = listing_of(bed, name)
    assert bed.run() == "refused"
    assert asked == []
    assert bed.last()["code"] == become.CODE_FILE_NAMES
    assert bed.run_file() is None


def test_k1_the_boxed_names_are_not_reserved_at_the_data_root(win_target, srv, tmp_path):
    # `ssh/pair.key` 는 data_dir 바로 아래가 아니다 — 예약은 복사 파일의 뿌리 자리에만 건다
    assert become.windows_destination_problem({"ssh": ["pair.key"]}) is None


# ── K2: 떠남 표시를 못 써도 새 설정은 부팅 때 뜨지 않는다 ───────────────────────────────


def _locked_before(monkeypatch) -> None:
    real = coordinators.fsops.replace

    def cannot_put_back(src, dst, *a, **k):
        if ".before-" in str(src):
            raise OSError("the old config is locked")
        return real(src, dst, *a, **k)

    monkeypatch.setattr(coordinators.fsops, "replace", cannot_put_back)


def _mark_denied(monkeypatch) -> None:
    def denied(role, config, **kw):
        raise PermissionError(13, "access denied")

    monkeypatch.setattr(worker_keeper, "mark_left", denied)


def _sidelined(config: Path) -> list[Path]:
    return [
        p
        for p in config.parent.iterdir()
        if p.name.startswith(config.name + ".")
        and "before" not in p.name
        and not p.name.endswith(".lock")
    ]


def test_k2_when_the_mark_cannot_be_written_the_incoming_config_is_moved_aside(
    win_world, srv, monkeypatch
):
    config = old_worker(win_world, running=False)
    fail_the_first_run(win_world, monkeypatch)
    _locked_before(monkeypatch)
    _mark_denied(monkeypatch)
    merge(srv)
    srv.app.tick_merge()
    assert not config.exists()  # 새 설정이 부팅 때 뜰 자리에 없다
    aside = _sidelined(config)
    assert len(aside) == 1 and "192.0.2.5" not in aside[0].read_text(encoding="utf-8")
    assert not worker_keeper.is_active("worker", config)
    text = "\n".join(win_world.log)
    assert str(aside[0]) in text  # 어디로 옮겼는지 적는다


def test_k2_a_mark_that_was_written_keeps_the_incoming_config_in_place(win_world, srv, monkeypatch):
    config = old_worker(win_world, running=False)
    fail_the_first_run(win_world, monkeypatch)
    _locked_before(monkeypatch)
    merge(srv)
    srv.app.tick_merge()
    assert config.read_text(encoding="utf-8") != OLD  # 표시가 막아 주므로 옮기지 않는다
    assert worker_keeper.is_left("worker", config)
    assert _sidelined(config) == []


def test_k2_a_restore_that_works_leaves_no_moved_aside_file_behind(win_world, srv, monkeypatch):
    config = old_worker(win_world, running=True)
    fail_the_first_run(win_world, monkeypatch)
    _mark_denied(monkeypatch)
    merge(srv)
    srv.app.tick_merge()
    assert config.read_text(encoding="utf-8") == OLD
    assert _sidelined(config) == []  # 쓸모없는 새 설정(토큰이 들었다)을 남기지 않는다


def test_k2_the_log_says_the_incoming_config_may_start_at_the_next_boot(
    win_world, srv, monkeypatch
):
    config = old_worker(win_world, running=False)
    fail_the_first_run(win_world, monkeypatch)
    _mark_denied(monkeypatch)
    real = coordinators.fsops.replace

    def locked(src, dst, *a, **k):  # 옮겨 두기도 되돌리기도 안 된다
        if ".before-" in str(src) or (
            str(src).endswith("worker.toml") and ".before-" not in str(dst)
        ):
            raise OSError("locked")
        return real(src, dst, *a, **k)

    monkeypatch.setattr(coordinators.fsops, "replace", locked)
    merge(srv)
    srv.app.tick_merge()
    assert config.read_text(encoding="utf-8") != OLD
    assert "may start at the next boot" in "\n".join(win_world.log)


# ── K3: 새 서버의 DB 를 못 읽으면 모르는 것이다 — 되돌리지 않고 기록을 남긴다 ─────────────


def test_k3_a_database_that_cannot_be_inspected_stops_the_runner_without_a_rollback(
    srv, tmp_path, monkeypatch
):
    from test_e2e_handover import Bed
    from test_m17_pr8_round4_commit import finished_but_not_cleaned
    from test_m17_pr8_round6_commit import lose_the_proof_record

    bed = finished_but_not_cleaned(srv, tmp_path)
    lose_the_proof_record(bed)
    aborts: list[object] = []
    real_abort = bed.client.handover_abort
    bed.client.handover_abort = lambda body: (aborts.append(body), real_abort(body))[1]
    real_is_file = Path.is_file

    def is_file(self, *a, **k):
        if self.name == "rcm.sqlite3":
            raise PermissionError(13, "access denied")
        return real_is_file(self, *a, **k)

    monkeypatch.setattr(Path, "is_file", is_file)
    assert isinstance(bed, Bed)
    assert bed.resume() == "stopped"
    assert aborts == []
    assert bed.run_file() is not None  # 기록을 남긴다
    monkeypatch.undo()
    assert (bed.server_data / "rcm.sqlite3").exists()  # 데이터를 옮기지 않았다
    assert srv.marker() is not None


# ── K4: 이름으로 적힌 계정의 풀이도 취소를 본다(현재 SID 를 읽은 뒤) ─────────────────────


def test_k4_no_named_account_lookup_starts_when_the_cancel_came_during_the_sid_read(
    tasks, tmp_path, monkeypatch
):
    cfg = tmp_path / "server.toml"
    tasks.tasks[SERVER] = prepared_xml(cfg, user=r"DOMAIN\me")
    cancelled = threading.Event()
    lookups: list[str] = []
    real_sid = install.SYSTEM.sid

    def sid_then_cancel():
        out = real_sid()
        cancelled.set()  # 현재 SID 를 읽는 사이 되돌림이 취소를 걸었다
        return out

    def lookup(name):
        lookups.append(name)
        return real_sid()

    monkeypatch.setattr(install.SYSTEM, "sid", sid_then_cancel)
    monkeypatch.setattr(install.SYSTEM, "account_sid", lookup)
    with install.cancellable(cancelled.is_set):
        with pytest.raises(install.ServiceError, match="cancelled"):
            install._same_account(r"DOMAIN\me")
    assert lookups == []


def test_k4_no_sid_read_starts_when_the_cancel_was_already_set(tasks, monkeypatch):
    # 둘째 취소 점(이름 풀이 앞)이 생겨도 SID 를 읽기 앞의 첫 취소 점은 따로 지킨다
    reads: list[str] = []
    monkeypatch.setattr(install.SYSTEM, "sid", lambda: reads.append("sid") or "S-1-5-21-1")
    with install.cancellable(lambda: True):
        with pytest.raises(install.ServiceError, match="cancelled"):
            install._same_account("S-1-5-21-1")
    assert reads == []


# ── K5: 마지막 동기화는 같은 파일일 때만 옛 이름 삭제를 미룬다 ───────────────────────────


def _runner_with_listings(win_target, srv, tmp_path, phase_list, body=b"abc"):
    seed_files(srv, LOGS)
    bed = windows_bed(tmp_path, srv, win_target)
    runner = bed.make_runner()
    sha = hashlib.sha256(body).hexdigest()
    runner.client.handover_files = lambda hid, phase: [
        entry(n, len(body)) for n in phase_list[phase]
    ]
    runner.client.handover_sum = lambda hid, rel: {"sha256": sha}

    def fetch(what, hid, dest, *, path=None, on_bytes=None):
        Path(dest).parent.mkdir(parents=True, exist_ok=True)
        Path(dest).write_bytes(body)
        return len(body), sha, None

    runner.client.handover_fetch = fetch
    return runner


def test_k5_two_distinct_files_with_one_key_are_not_mistaken_for_a_rename(
    win_target, srv, tmp_path, monkeypatch
):
    # 키가 같아도 한 파일이 아니면(대소문자를 구분하는 폴더) 옛것은 지운다. 어느 폴더에서든 같은
    # 답이 나오게 `samefile` 은 「다른 파일」로, 삭제는 기록만 한다
    monkeypatch.setattr(os.path, "samefile", lambda a, b: False)
    runner = _runner_with_listings(
        win_target, srv, tmp_path, {"copy": ["shelf/Report.zip"], "final": ["shelf/report.zip"]}
    )
    runner._sync_files("copy")
    unlinked: list[str] = []
    monkeypatch.setattr(become.fsops, "unlink", lambda path, *a, **k: unlinked.append(str(path)))
    runner._sync_files("final")
    files = runner._staging() / "files"
    assert [Path(p) for p in unlinked] == [files / "shelf" / "Report.zip"]
    assert set(runner._read_manifest()) == {"shelf/report.zip"}


def test_k5_the_same_file_under_two_spellings_is_kept(win_target, srv, tmp_path, monkeypatch):
    monkeypatch.setattr(os.path, "samefile", lambda a, b: True)
    runner = _runner_with_listings(
        win_target, srv, tmp_path, {"copy": ["shelf/Report.zip"], "final": ["shelf/report.zip"]}
    )
    runner._sync_files("copy")
    unlinked: list[str] = []
    monkeypatch.setattr(become.fsops, "unlink", lambda path, *a, **k: unlinked.append(str(path)))
    runner._sync_files("final")
    assert unlinked == []
    assert set(runner._read_manifest()) == {"shelf/report.zip"}


def test_k5_the_windows_keys_ignore_case_and_trailing_dots():
    # 8라운드(P2): ß 와 ss 도 키가 맞는다(넓게 잡고 마지막 동기화가 samefile 로 거른다)
    keys = become._windows_keys
    assert set(keys("Shelf/A.ZIP.")) & set(keys("shelf/a.zip"))
    assert set(keys("shelf/straße.zip")) & set(keys("shelf/strasse.zip"))
    assert not set(keys("shelf/a.zip")) & set(keys("shelf/b.zip"))


def test_k5_a_rename_to_a_name_with_another_spelling_keeps_both_when_windows_keeps_them_apart(
    win_target, srv, tmp_path
):
    probe = tmp_path / "probe-straße"
    probe.write_bytes(b"")
    # macOS 의 APFS 는 ß 를 ss 로 접는다 — 둘이 한 이름이다
    if (tmp_path / "probe-strasse").exists():
        pytest.skip("this file system folds ß into ss; Windows keeps the two names apart")
    probe.unlink()
    runner = _runner_with_listings(
        win_target,
        srv,
        tmp_path,
        {"copy": ["shelf/straße.zip"], "final": ["shelf/strasse.zip"]},
    )
    runner._sync_files("copy")
    runner._sync_files("final")
    files = runner._staging() / "files"
    assert (files / "shelf" / "strasse.zip").is_file()
    assert not (files / "shelf" / "straße.zip").exists()  # 다른 파일이던 옛것은 지웠다
    assert set(runner._read_manifest()) == {"shelf/strasse.zip"}
