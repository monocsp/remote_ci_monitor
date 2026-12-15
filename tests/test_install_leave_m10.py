"""M10 PR1 — 설치 줄이 끊은 설정을 만났을 때(docs/m10-workplan.md §13 16 행 · LV165 · LV180).

M8 의 설치 프로그램 대역(`test_install_m8.Rig`)을 그대로 쓴다. 진짜 서비스 · 홈에는 닿지 않는다.
"""

from __future__ import annotations

import pytest

from remote_ci_monitor.core import setup as core
from test_install_m8 import SECRETS, Rig
from test_install_service_m8 import LABEL


@pytest.fixture
def rig(tmp_path, monkeypatch) -> Rig:
    return Rig(tmp_path, monkeypatch)


# ══════════════════════════════════════════════════════════════════════════════
# 설치 줄과 끊은 설정(§13 16 행 · LV165 · LV180)
# ══════════════════════════════════════════════════════════════════════════════


def leave_the_worker(rig, *, state: str = "left") -> None:
    """설치가 만든 워커(설정 · 서비스)를 끊어 치우는 도중으로 만든다 — 표식이 `left` 로 남았다."""
    from remote_ci_monitor import leave_marker

    config = rig.cfg / "worker.toml"
    data = rig.home / "worker-data"
    data.mkdir(exist_ok=True)
    text = config.read_text()
    if "data_dir" not in text:
        config.write_text(text + f'data_dir = "{data}"\n')
        config.chmod(0o600)
    token = SECRETS[0]
    err = leave_marker.write_marker(
        data,
        server="http://c:1",
        name="build-01",
        token_sha256=leave_marker.token_sha256(token),
        at="2026-12-08T09:00:00Z",
        state=state,
        proven=None,
    )
    assert err is None


def test_lv165_a_left_config_is_paired_again_and_the_old_service_goes_before_the_new_one(rig):
    assert rig.run() == 0, rig.text()
    leave_the_worker(rig)
    before = len(rig.setup_calls)
    old = core.install_path(LABEL, core.LAUNCHD, rig.home).read_bytes()
    # 옛 서비스 파일을 이번에 지을 것과 다른 바이트로 만든다(`PATH` 가 다르다)
    core.install_path(LABEL, core.LAUNCHD, rig.home).write_bytes(old + b"<!-- old -->")
    rig.manager.calls.clear()
    assert rig.run() == 0, rig.text()
    assert len(rig.setup_calls) == before + 1  # 짝짓기 — 끊은 설정은 「짝지었음」이 아니다
    words = rig.manager.names()
    down = next(i for i, c in enumerate(words) if "bootout" in c)
    up = next(i for i, c in enumerate(words) if "bootstrap" in c)
    assert down < up  # 옛 서비스를 내린 뒤에 새 것을 올린다
    assert core.install_path(LABEL, core.LAUNCHD, rig.home).read_bytes() == old
    assert len(rig.manager.loaded) == 1


def test_lv165_a_config_that_has_not_left_still_counts_as_paired(rig):
    assert rig.run() == 0, rig.text()
    leave_the_worker(rig, state="leaving")
    before = len(rig.setup_calls)
    assert rig.run() == 0, rig.text()
    assert len(rig.setup_calls) == before  # `leaving` 은 아직 메인에 알리는 중이다


def test_lv180_an_install_cut_before_registering_is_picked_up_by_the_next_run(rig):
    assert rig.run() == 0, rig.text()
    service = core.install_path(LABEL, core.LAUNCHD, rig.home)
    staged = core.staged_service_dir(rig.cfg / "worker.toml") / core.service_file_name(
        LABEL, core.LAUNCHD
    )
    service.write_bytes(b"an old service file")  # 옛 서비스가 그대로고 새 사본이 준비됐다
    rig.manager.calls.clear()
    before = len(rig.setup_calls)
    assert rig.run() == 0, rig.text()
    assert len(rig.setup_calls) == before  # 짝짓기는 건너뛴다
    assert service.read_bytes() == staged.read_bytes()
    assert len(rig.manager.loaded) == 1
