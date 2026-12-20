# ruff: noqa: F811  # 픽스처(`srv` · `win_world` · `tasks` …)를 가져와 인자로 받는다
"""M17 PR8 8라운드 — 떠남 표시를 못 쓴 뒤 새 설정을 옮겨 둘 수 있는지 보다 실패해도 되돌림이
이어진다(P1), Windows 가 같게 보는 이름은 casefold 키나 글자별 대문자 키 어느 쪽이든 같은 이름으로
본다(P2), 같은 파일인지 확인하지 못하면 마지막 동기화를 멈춘다(P3)."""

from __future__ import annotations

import hashlib
import os
from pathlib import Path

import pytest

from handover_support import fake_services  # noqa: F401
from remote_ci_monitor import become, worker_keeper
from test_coordinators_merge import merge, srv  # noqa: F401
from test_e2e_handover import LOGS, seed_files
from test_m17_pr8_become import fake_private, iso, win_target, windows_bed  # noqa: F401
from test_m17_pr8_round1_prepare import tasks  # noqa: F401
from test_m17_pr8_round2_merge import win_world  # noqa: F401
from test_m17_pr8_round3_merge import fail_the_first_run
from test_m17_pr8_round4_files import entry
from test_m17_pr8_round4_merge import OLD, old_worker
from test_m17_pr8_round7 import _locked_before

# ── P1: 새 설정이 있는지 보다 실패해도 나머지 되돌림(등록 해제 · 복원 · 경고)은 이어진다 ──────


def _exists_fails_once_after_the_mark(monkeypatch) -> list[str]:
    """떠남 표시 쓰기가 거부된 **뒤** 첫 `worker.toml` 의 `exists()` 가 PermissionError 를 낸다."""
    armed: list[str] = []
    hits: list[str] = []
    real_exists = Path.exists

    def exists(self, *a, **k):
        if armed and self.name == "worker.toml" and not hits:
            hits.append(str(self))
            raise PermissionError(13, "access denied")
        return real_exists(self, *a, **k)

    def denied(role, config, **kw):
        armed.append("x")
        raise PermissionError(13, "access denied")

    monkeypatch.setattr(Path, "exists", exists)
    monkeypatch.setattr(worker_keeper, "mark_left", denied)
    return hits


def test_p1_an_exists_error_on_the_incoming_config_still_restores_the_old_one(
    win_world, srv, monkeypatch
):
    config = old_worker(win_world, running=True)
    fail_the_first_run(win_world, monkeypatch)
    hits = _exists_fails_once_after_the_mark(monkeypatch)
    merge(srv)
    srv.app.tick_merge()
    assert hits  # 그 호출이 실제로 났다
    assert config.read_text(encoding="utf-8") == OLD  # 옛 설정이 돌아왔다


def test_p1_an_exists_error_still_warns_that_the_new_config_may_start_at_the_next_boot(
    win_world, srv, monkeypatch
):
    old_worker(win_world, running=False)
    fail_the_first_run(win_world, monkeypatch)
    _locked_before(monkeypatch)
    hits = _exists_fails_once_after_the_mark(monkeypatch)
    merge(srv)
    srv.app.tick_merge()
    assert hits
    assert "may start at the next boot" in "\n".join(win_world.log)


# ── P2: 같은 이름은 casefold 키나 글자별 대문자 키 어느 쪽이든 맞으면 같다 ─────────────────

# (이름, 다른 철자, 어느 키로 맞는가) — 맞는 키가 하나뿐인 짝으로 둘 다를 지킨다
TWINS = [
    ("shelf/\u1f80.zip", "shelf/\u1f88.zip", "casefold"),  # ᾀ / ᾈ — 글자별 대문자는 둘이 다르다
    ("shelf/stra\u00dfe.zip", "shelf/strasse.zip", "casefold"),  # ß / ss
    ("shelf/\u0131.zip", "shelf/I.zip", "upper"),  # ı / I — casefold 로는 다르다
]


@pytest.mark.parametrize("a,b,how", TWINS)
def test_p2_validation_refuses_two_names_one_key_matches(a, b, how):
    assert become.windows_name_clash([a, b]) == (a, b)
    found = become.windows_destination_problem({"files": [a, b]})
    assert found is not None


def test_p2_validation_sees_a_file_and_a_folder_through_either_key():
    assert become.windows_name_clash(["shelf/\u1f80", "shelf/\u1f88/x.zip"]) is not None
    assert become.windows_name_clash(["shelf/\u0131", "shelf/I/x.zip"]) is not None


def test_p2_unrelated_names_still_pass():
    assert become.windows_name_clash(["shelf/a.zip", "shelf/b.zip", "shelf/straße.zip"]) is None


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


@pytest.mark.parametrize("a,b,how", TWINS)
def test_p2_the_final_sync_asks_samefile_for_a_twin_found_by_either_key(
    win_target, srv, tmp_path, monkeypatch, a, b, how
):
    asked: list[tuple[str, str]] = []

    def same(x, y):
        asked.append((str(x), str(y)))
        return True  # 대소문자를 가리지 않는 폴더 — 한 파일이다

    monkeypatch.setattr(os.path, "samefile", same)
    runner = _runner_with_listings(win_target, srv, tmp_path, {"copy": [a], "final": [b]})
    runner._sync_files("copy")
    unlinked: list[str] = []
    monkeypatch.setattr(become.fsops, "unlink", lambda path, *x, **k: unlinked.append(str(path)))
    runner._sync_files("final")
    assert len(asked) == 1  # 키가 맞았으므로 한 파일인지 물었다
    assert unlinked == []  # 한 파일이라 옛 철자로 지우지 않는다
    assert set(runner._read_manifest()) == {b}


def test_p2_sharp_s_and_ss_are_distinct_files_when_samefile_says_so(
    win_target, srv, tmp_path, monkeypatch
):
    monkeypatch.setattr(os.path, "samefile", lambda x, y: False)
    runner = _runner_with_listings(
        win_target,
        srv,
        tmp_path,
        {"copy": ["shelf/straße.zip"], "final": ["shelf/strasse.zip"]},
    )
    runner._sync_files("copy")
    unlinked: list[str] = []
    monkeypatch.setattr(become.fsops, "unlink", lambda path, *x, **k: unlinked.append(str(path)))
    runner._sync_files("final")
    files = runner._staging() / "files"
    assert [Path(p) for p in unlinked] == [files / "shelf" / "straße.zip"]
    assert set(runner._read_manifest()) == {"shelf/strasse.zip"}


# ── P3: 같은 파일인지 확인하지 못하면 옛 항목과 파일을 두고 마지막 동기화를 멈춘다 ─────────


@pytest.mark.parametrize("error", [PermissionError(13, "denied"), OSError(5, "io error")])
def test_p3_an_unverifiable_identity_stops_the_final_sync_and_keeps_the_old_entry(
    win_target, srv, tmp_path, monkeypatch, error
):
    runner = _runner_with_listings(
        win_target, srv, tmp_path, {"copy": ["shelf/Report.zip"], "final": ["shelf/report.zip"]}
    )
    runner._sync_files("copy")
    files = runner._staging() / "files"

    def cannot_tell(a, b):
        raise error

    monkeypatch.setattr(os.path, "samefile", cannot_tell)
    unlinked: list[str] = []
    monkeypatch.setattr(become.fsops, "unlink", lambda path, *a, **k: unlinked.append(str(path)))
    with pytest.raises(become._Rollback) as stopped:
        runner._sync_files("final")
    assert stopped.value.code == become.CODE_FETCH
    assert unlinked == []
    assert "shelf/Report.zip" in runner._read_manifest()  # 옛 항목을 지우지 않았다
    assert (files / "shelf" / "Report.zip").exists()  # 파일도 두었다


def test_p3_a_missing_file_is_still_not_a_stop(win_target, srv, tmp_path, monkeypatch):
    # 옛 파일이 이미 없으면 지울 것이 없다 — 멈추지 않는다
    def gone(a, b):
        raise FileNotFoundError(2, "gone")

    monkeypatch.setattr(os.path, "samefile", gone)
    runner = _runner_with_listings(
        win_target, srv, tmp_path, {"copy": ["shelf/Report.zip"], "final": ["shelf/report.zip"]}
    )
    runner._sync_files("copy")
    runner._sync_files("final")
    assert set(runner._read_manifest()) == {"shelf/report.zip"}
