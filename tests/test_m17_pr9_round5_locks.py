"""M17 PR9b — 검증 2라운드 고침(P2-5): 승격된 잠금은 검증한 뿌리 안에서만 만들고 같은 잠금은 한 번만
쥔다(R3 HIGH-R2-4, MED-R2-3). 진짜 `win_real.take_locks`, 잠금 손잡이만 가짜다."""

# ruff: noqa: F811, F401

from __future__ import annotations

import os
from pathlib import Path

from remote_ci_monitor import win_real
from remote_ci_monitor.worker_launch import front_folder
from test_m17_pr9_round3_elevated import Held, worker_tree


def locks(tmp_path: Path, held: Held):
    return win_real.take_locks(
        tmp_path, tmp_path / "AppData" / "Local" / "rcm", try_lock=held.try_lock, unlock=held.unlock
    )


def outside(tmp_path: Path) -> Path:
    elsewhere = tmp_path.parent / (tmp_path.name + "-elsewhere")
    elsewhere.mkdir()
    cfg = tmp_path / ".config" / "rcm"
    cfg.mkdir(parents=True)
    (cfg / "worker.toml").write_text(
        f'server = "http://m:8787"\ndata_dir = "{elsewhere.as_posix()}"\n'
    )
    return elsewhere


def test_r3_high_r2_4_a_data_folder_outside_the_profile_gets_no_lock_and_no_folder_wm131(tmp_path):
    elsewhere = outside(tmp_path)
    held = Held()
    assert locks(tmp_path, held) is None
    assert not any(str(p).startswith(str(elsewhere)) for p in held.taken)
    assert not (elsewhere / "worker-sessions").exists()  # 세션 폴더도 만들지 않는다
    assert not (elsewhere / "helper-handover.lock").exists()


def test_r3_high_r2_4_the_problem_is_a_line_for_the_move_wm131(tmp_path):
    outside(tmp_path)
    why = win_real.data_dir_problem(tmp_path, tmp_path / "AppData" / "Local" / "rcm")
    assert why is not None and "profile" in why


def test_r3_high_r2_4_a_session_folder_that_is_a_link_is_not_entered_wm131(tmp_path, monkeypatch):
    data = worker_tree(tmp_path, "abc123")
    real = win_real._is_reparse
    monkeypatch.setattr(
        win_real, "_is_reparse", lambda p: Path(p) == data / "worker-sessions" / "abc123" or real(p)
    )
    held = Held()
    assert locks(tmp_path, held) is None
    assert not any("abc123" in str(p) for p in held.taken)


def test_r3_high_r2_4_a_data_folder_inside_the_profile_is_still_locked_wm131(tmp_path):
    worker_tree(tmp_path, "abc123")
    assert locks(tmp_path, Held()) is not None


# ── MED-R2-3: 앞단 잠금은 한 번만 쥔다 ─────────────────────────────────────────


def test_r3_med_r2_3_an_existing_front_lock_is_taken_once_not_twice_wm131(tmp_path):
    data = worker_tree(tmp_path)
    front = front_folder(data)
    front.mkdir(parents=True)
    (front / "lock").write_text("")  # 이전의 Rust 워커가 남긴 잠금 파일
    held = Held()
    got = locks(tmp_path, held)
    assert got is not None, "the same lock was taken through two handles"
    fronts = [
        p for p in held.taken if os.path.normcase(str(p)) == os.path.normcase(str(front / "lock"))
    ]
    assert len(fronts) == 1
    got.release_data()
    got()


# ── 승격된 옮기기: 줄 하나를 말하고 옮기지 않는다 ─────────────────────────────

from test_m17_pr7_elevated import go  # noqa: E402
from test_m17_pr9_elevated import World, home, move_request, pd, sec  # noqa: E402


def test_r3_high_r2_4_a_move_with_a_data_folder_outside_the_profile_is_refused_with_a_line_wm131(
    pd, home, tmp_path
):
    base, local = home
    elsewhere = tmp_path / "elsewhere"
    elsewhere.mkdir()
    config = base / ".config" / "rcm" / "worker.toml"
    config.write_text(config.read_text() + f'\ndata_dir = "{elsewhere.as_posix()}"\n')
    out = go(pd, World(), move_request(home))
    assert out.code == 1 and any("not in this account's profile" in line for line in out.lines)
    assert config.exists()  # 아무것도 옮기지 않았다
    assert not (elsewhere / "worker-sessions").exists()
