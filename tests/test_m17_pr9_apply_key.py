"""`rcm setup --apply-ssh-key` (M17 §4.4, RE2 · WM167 · WM178).

승격된 단계에 「메인에서 지금 키를 받아 관리자 키 파일의 rcm 줄을 바꿔라」 하나만 맡기고,
되면 `ssh-admin-wanted` 표시를 지운다."""

from __future__ import annotations

import pytest

from remote_ci_monitor import elevated, paths, setup
from test_m17_pr7_setup import Win, home  # noqa: F401 — home 은 시험 틀이다


def run(win: Win, *extra: str) -> int:
    args = setup.build_parser().parse_args(["--apply-ssh-key", *extra])
    return setup.run(args, win.world)


@pytest.fixture
def win(home, tmp_path):  # noqa: F811
    w = Win(tmp_path)
    w.flag_cleared = 0
    w.world.clear_admin_wanted = lambda: setattr(w, "flag_cleared", w.flag_cleared + 1)
    w.world.worker_config = lambda: tmp_path / "cfg" / "worker.toml"
    (tmp_path / "cfg").mkdir(exist_ok=True)
    (tmp_path / "cfg" / "worker.toml").write_text("x", encoding="utf-8")
    return w


def test_wm167_apply_ssh_key_hands_one_key_request_to_one_administrator_step(win):
    assert run(win) == 0
    (req,) = win.requests
    assert req.mode == "key" and req.admin_key.action == "fetch"
    assert req.admin_key.config.endswith("worker.toml")
    assert req.tasks == () and req.port is None and req.sshd is None and req.move is None


def test_wm167_the_mark_is_cleared_only_when_the_step_succeeded(win):
    win.outcome = lambda req: elevated.Outcome(1, ["the main computer's key was not received"])
    assert run(win) == 1 and win.flag_cleared == 0
    assert "key was not received" in win.text
    win.outcome = lambda req: elevated.Outcome(0, ["put the key into the administrators' key file"])
    assert run(win) == 0 and win.flag_cleared == 1


def test_wm167_a_window_that_is_already_elevated_does_the_step_here(win):
    seen = []
    win.world.is_elevated = lambda: True
    win.world.run_here = lambda req: seen.append(req) or elevated.Outcome(0, [])
    assert run(win) == 0 and len(seen) == 1 and win.requests == []


def test_wm178_nothing_is_asked_without_a_worker_config(win):
    win.world.worker_config = lambda: None
    assert run(win) == 1 and win.requests == []
    assert "no worker configuration" in win.text


def test_wm178_the_answer_of_a_different_account_is_shown_and_the_mark_stays(win):
    line = elevated.WORKER_ACCOUNT_LINE
    win.outcome = lambda req: elevated.Outcome(1, [line])
    assert run(win) == 1 and line in win.text and win.flag_cleared == 0


def test_apply_ssh_key_takes_no_other_option_and_only_on_windows(win):
    assert run(win, "--role", "worker") == 2 and win.requests == []
    win.world.platform = "linux"
    assert run(win) == 2 and "Windows" in win.text


def test_wm167_a_mark_that_cannot_be_deleted_is_said(win):
    def broken():
        raise OSError("denied")

    win.world.clear_admin_wanted = broken
    assert run(win) == 1 and "ssh-admin-wanted" in win.text


def test_one_name_for_the_mark_in_every_place_that_writes_reads_or_deletes_it():
    from remote_ci_monitor import doctor, leave_ssh_flag, ssh_offer

    assert ssh_offer.ADMIN_WANTED == leave_ssh_flag.FLAG_NAME == "ssh-admin-wanted"
    assert doctor.ADMIN_WANTED == leave_ssh_flag.FLAG_NAME


def test_wm167_the_mark_that_the_worker_wrote_is_the_one_that_is_deleted(home):  # noqa: F811
    from remote_ci_monitor import ssh_offer

    ssh_offer.default_mark_admin_wanted()
    mark = paths.state_dir() / ssh_offer.ADMIN_WANTED
    assert mark.is_file()
    setup.clear_admin_wanted()
    assert not mark.exists()
