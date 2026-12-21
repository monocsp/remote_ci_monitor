"""M17 PR9b — 검증 2라운드 고침(P2-5): 승격된 키 받기는 워커 상태를 쓰지 않는다(R3, HIGH-R2-5).
승격 없는 설치기가 요청이 돌아온 뒤 그 상태를 적는다."""

# ruff: noqa: F811, F401

from __future__ import annotations

import json
from pathlib import Path

from remote_ci_monitor import ssh_offer, win_real
from test_m17_pr6_ssh import PUB, PUB_FP, box  # noqa: F401
from test_m17_pr9_round2_fetch import FakeClient, make_env, system, worker_toml  # noqa: F401


def test_r3_high_r2_5_the_elevated_fetch_asks_for_no_worker_state_to_be_written_wm167(
    system, tmp_path, monkeypatch
):
    profile, cfg = worker_toml(tmp_path, monkeypatch)
    seen: dict = {}

    def fake(self, *, cleanup=True, **kw):
        seen["cleanup"], seen["kw"] = cleanup, kw
        return None

    monkeypatch.setattr(ssh_offer.SshOffer, "fetch_main_key", fake)
    client = FakeClient(lambda body: {})
    win_real.fetch_main_key(
        str(cfg), make_client=lambda cfg_: client, env=make_env(system), profile=str(profile)
    )
    assert seen["cleanup"] is False and seen["kw"].get("record") is False


def test_r3_high_r2_5_a_fetch_that_records_nothing_leaves_the_state_file_alone_wm167(box, tmp_path):
    box.admin = True
    box.offer.server = "http://main.local:8787"
    state = ssh_offer.state_path(box.data)
    state.parent.mkdir(parents=True, exist_ok=True)
    state.write_text(json.dumps({"v": 1, "state": "prepared"}), encoding="utf-8")
    before = state.read_bytes()
    key = box.offer.fetch_main_key(cleanup=False, record=False)
    assert key is not None and (key.public_key, key.fingerprint) == (PUB, PUB_FP)
    assert state.read_bytes() == before  # 승격된 쪽은 워커의 상태 파일을 쓰지 않는다


def test_r3_high_r2_5_the_unelevated_commit_writes_the_pending_state_wm167(box):
    ssh_offer.commit_admin_pending(box.data, box.offer.pair_id, PUB_FP, now=box.offer.env.now)
    st = ssh_offer.read_state(box.data)
    assert st is not None
    assert (st["state"], st["fingerprint"], st["pair_id"]) == (
        "admin_pending",
        PUB_FP,
        box.offer.pair_id,
    )


# ── 설치기가 요청이 돌아온 뒤 승격 없이 상태를 적는다 ─────────────────────────────

from test_m17_pr9_installer import Fake as InstallerFake  # noqa: E402
from test_m17_pr9_installer import go as install_go  # noqa: E402


def test_r3_high_r2_5_the_installer_commits_the_pending_state_after_the_key_was_written_wm167():
    world = InstallerFake()
    world.lay.admin_account = True
    world.key_done = True
    assert install_go(world, role="worker", server="http://192.0.2.10:8787") == 0, world.text
    assert world.committed == 1


def test_r3_high_r2_5_nothing_is_committed_when_no_key_was_written_wm167():
    world = InstallerFake()
    world.lay.admin_account = True
    world.key_done = False
    assert install_go(world, role="worker", server="http://192.0.2.10:8787") == 0, world.text
    assert world.committed == 0
