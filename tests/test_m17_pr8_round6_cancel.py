# ruff: noqa: F811  # 픽스처(`tasks`)를 가져와 인자로 받는다
"""M17 PR8 6라운드 — 취소가 걸리면 계정 이름 풀이(account_sid)도 시작하지 않는다(G5)."""

from __future__ import annotations

import threading

import pytest

from remote_ci_monitor import install
from test_m17_pr8_round1_prepare import SERVER, prepared_xml, tasks  # noqa: F401


def test_g5_no_account_lookup_starts_after_the_task_xml_was_read_and_cancel_was_set(
    tasks, tmp_path, monkeypatch
):
    cfg = tmp_path / "server.toml"
    tasks.tasks[SERVER] = prepared_xml(
        cfg, user=r"DOMAIN\me"
    )  # 이름으로 적힌 계정 — 풀이가 필요하다
    cancelled = threading.Event()
    lookups: list[str] = []
    real_xml = install.SYSTEM.task_xml

    def xml_then_cancel(label):
        raw = real_xml(label)
        cancelled.set()  # XML 을 읽는 사이 되돌림이 취소를 걸었다
        return raw

    def lookup(name):
        lookups.append(name)
        return install.SYSTEM.sid()

    monkeypatch.setattr(install.SYSTEM, "task_xml", xml_then_cancel)
    monkeypatch.setattr(install.SYSTEM, "account_sid", lookup)
    with install.cancellable(cancelled.is_set):
        with pytest.raises(install.ServiceError, match="cancelled"):
            install.prepared_task_problem(SERVER, role="serve", config=cfg)
    assert lookups == []


def test_g5_the_comparison_callback_checks_the_cancel_flag_before_each_lookup(
    tasks, tmp_path, monkeypatch
):
    cfg = tmp_path / "server.toml"
    tasks.tasks[SERVER] = prepared_xml(cfg, user=r"DOMAIN\me")
    cancelled = threading.Event()
    lookups: list[str] = []

    def lookup(name):
        lookups.append(name)
        cancelled.set()  # 첫 풀이가 끝난 순간 취소가 걸렸다
        return install.SYSTEM.sid()

    monkeypatch.setattr(install.SYSTEM, "account_sid", lookup)
    with install.cancellable(cancelled.is_set):
        with pytest.raises(install.ServiceError, match="cancelled"):
            install.prepared_task_problem(SERVER, role="serve", config=cfg)
    assert len(lookups) == 1  # 비교의 되부름이 두 번째 풀이를 시작하지 않았다
