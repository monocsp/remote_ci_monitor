"""M17 PR9b — 검증 3라운드 고침(P2-6): `--apply-ssh-key` 도 새 `admin_pending` 을 적고(Codex MED 2),
적을 때 이어받을 상태가 없으면 설정이 아는 메인 주소를 쓴다(S-MED-3)."""

# ruff: noqa: F811, F401

from __future__ import annotations

from datetime import UTC, datetime

from remote_ci_monitor import elevated, ssh_offer
from test_m17_pr7_setup import home
from test_m17_pr9_apply_key import run, win


def test_r4_med_2_apply_ssh_key_commits_the_new_pending_fingerprint(win, tmp_path):
    seen = []
    win.world.commit_admin_pending = lambda config: seen.append(config)
    win.outcome = lambda req: elevated.Outcome(0, ["put the key into the administrators' key file"])
    assert run(win) == 0
    assert seen == [tmp_path / "cfg" / "worker.toml"]


def test_r4_med_2_a_step_that_wrote_no_key_commits_nothing(win):
    seen = []
    win.world.commit_admin_pending = lambda config: seen.append(config)
    win.outcome = lambda req: elevated.Outcome(0, [])
    assert run(win) == 0 and seen == []


def test_r4_s_med_3_the_pending_state_without_a_prior_one_carries_the_known_server(tmp_path):
    ssh_offer.commit_admin_pending(
        tmp_path,
        "ab" * 16,
        "SHA256:" + "A" * 43,
        now=lambda: datetime(2026, 12, 21, tzinfo=UTC),
        server="http://main:8787",
        port=22,
    )
    st = ssh_offer.read_state(tmp_path)
    assert st["server"] == "http://main:8787" and st["port"] == 22
