# ruff: noqa: F811  # 픽스처(`sec` · `pd`)를 가져와 인자로 받는다
"""M17 PR8 4라운드 — 취소가 걸리면 남은 바깥 호출을 하나도 더 시작하지 않는다(M-b).

launchd 의 `bootout` · `enable` · `bootstrap`, 방화벽 규칙을 읽는 고리의 매 바퀴, 멈췄는지 읽는
`_stopped()` 의 매 조회가 호출 앞에서 취소 표시를 본다. 실제 서비스 관리자에 닿지 않는다.
"""

from __future__ import annotations

import threading
from pathlib import Path

import pytest

from remote_ci_monitor import install
from remote_ci_monitor.core import setup as core
from test_install_service_m8 import LABEL, UID, Fake, staged
from test_m17_pr7_elevated import expected_rule, pd, request, sec, seed  # noqa: F401


class Cancelling(Fake):
    """`after` 로 시작하는 줄이 끝난 순간 취소 표시를 거는 launchctl 대역."""

    def __init__(self, home: Path, after: str) -> None:
        super().__init__(home, loaded=True)
        self.after = after
        self.cancelled = threading.Event()

    def run(self, argv):
        out = super().run(argv)
        if list(argv)[1] == self.after:
            self.cancelled.set()
        return out


@pytest.mark.parametrize(
    ("after", "expected"),
    [
        ("print", ["print"]),
        ("bootout", ["print", "bootout"]),
        ("enable", ["print", "bootout", "enable"]),
    ],
)
def test_mb_a_cancelled_launchd_registration_starts_no_further_call(
    tmp_path, monkeypatch, after, expected
):
    home = tmp_path / "home"
    home.mkdir()
    fake = Cancelling(home, after)
    monkeypatch.setattr(install, "SYSTEM", fake.system())
    service = staged(tmp_path, home, core.LAUNCHD)
    with install.cancellable(fake.cancelled.is_set):
        with pytest.raises(install.ServiceError, match="cancelled"):
            install.register_service(service, label=LABEL, manager=core.LAUNCHD)
    assert [c[1] for c in fake.calls if c[0] == "launchctl"] == expected


def test_mb_every_firewall_rule_read_checks_the_cancel_flag_first(pd, sec):
    seed(
        pd,
        sec,
        {
            "firewall": {
                "rules": [
                    {"name": "rcm-tcp-9100", "state": "created"},
                    {"name": "rcm-tcp-9101", "state": "created"},
                    {"name": "rcm-mdns", "state": "created"},
                ]
            }
        },
    )
    cancelled = threading.Event()
    reads: list[str] = []

    def read(name):
        reads.append(name)
        cancelled.set()  # 첫 규칙을 읽은 순간 되돌림이 취소를 걸었다
        return expected_rule(name)

    with install.cancellable(cancelled.is_set):
        with pytest.raises(install.ServiceError, match="cancelled"):
            install.prepared_ports_live(pd.env, read_rule=read)
    assert len(reads) == 1  # 다음 규칙 · 다음 포트를 더 읽지 않았다


def test_mb_every_scheduler_state_query_checks_the_cancel_flag_first(monkeypatch):
    cancelled = threading.Event()
    asked: list[str] = []

    def state(label):
        asked.append(label)
        cancelled.set()
        return "Running"  # 아직 돌고 있다 — 취소만 없었다면 더 읽는다

    sleeps: list[float] = []
    monkeypatch.setattr(
        install,
        "SYSTEM",
        install.System(
            run=lambda argv: (0, ""),
            home=lambda: Path("."),
            uid=lambda: UID,
            scan=lambda: [],
            task_state=state,
            sleep=sleeps.append,
        ),
    )
    with install.cancellable(cancelled.is_set):
        with pytest.raises(install.ServiceError, match="cancelled"):
            install._stopped("com.example.rcm-test")
    assert len(asked) == 1
