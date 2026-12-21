"""M17 PR9b — 검증 3라운드 고침(P2-6): 승격된 잠금은 설정 잠금 아래에서 한 번 읽은 폴더만 쓴다."""

# ruff: noqa: F811, F401

from __future__ import annotations

from pathlib import Path

from remote_ci_monitor import win_real
from test_m17_pr9_round3_elevated import Held, worker_tree
from test_m17_pr9_round5_locks import locks


def test_r4_high_r3_3_the_data_folders_are_read_once_and_that_list_is_the_one_locked(
    tmp_path, monkeypatch
):
    data = worker_tree(tmp_path, "abc123")
    cfg = tmp_path / ".config" / "rcm"
    cfg.mkdir(parents=True, exist_ok=True)
    (cfg / "worker.toml").write_text('server = "http://m:8787"\n')
    elsewhere = tmp_path.parent / (tmp_path.name + "-elsewhere")
    (elsewhere / "worker-sessions").mkdir(parents=True)
    calls: list[int] = []

    def reads(home, root, config):
        calls.append(1)
        return [data] if len(calls) == 1 else [elsewhere]  # 기다리는 사이 설정이 바뀌었다

    monkeypatch.setattr(win_real, "_data_dirs", reads)
    held = Held()
    got = locks(tmp_path, held)
    assert not any(str(p).startswith(str(elsewhere)) for p in held.taken), held.taken
    assert not (elsewhere / "helper-handover.lock").exists()
    assert got is not None and len(calls) == 1


def test_r4_high_r3_3_a_handover_lock_that_is_a_link_is_not_taken(tmp_path, monkeypatch):
    data = worker_tree(tmp_path, "abc123")
    real = win_real._is_reparse
    monkeypatch.setattr(
        win_real, "_is_reparse", lambda p: Path(p) == data / "helper-handover.lock" or real(p)
    )
    held = Held()
    assert locks(tmp_path, held) is None
    assert not any("helper-handover" in str(p) for p in held.taken)


def test_r4_high_r3_3_a_lock_file_outside_the_profile_is_not_taken(tmp_path, monkeypatch):
    data = worker_tree(tmp_path, "abc123")
    real = win_real._under
    monkeypatch.setattr(
        win_real,
        "_under",
        lambda c, p: (
            False if Path(c) == data / "worker-sessions" / "abc123" / "lock" else real(c, p)
        ),
    )
    held = Held()
    assert locks(tmp_path, held) is None
    assert not any("abc123" in str(p) for p in held.taken)


def test_r4_high_r3_3_a_data_folder_behind_a_link_inside_the_profile_gets_no_lock(tmp_path):
    from m17_pr9_support import make_link

    real = tmp_path / "real-data"
    (real / "worker-sessions").mkdir(parents=True)
    link = tmp_path / "data-link"
    make_link(link, real)
    cfg = tmp_path / ".config" / "rcm"
    cfg.mkdir(parents=True)
    (cfg / "worker.toml").write_text(f'server = "http://m:8787"\ndata_dir = "{link.as_posix()}"\n')
    held = Held()
    assert locks(tmp_path, held) is None
    assert not held.taken
