"""M13 PR4 — SSH 제안의 Python 쪽(RP138 와 L1).

도우미 `ssh` 의 Rust 연결은 이 파일에 이어서 더한다. 여기 시험은 같은 프로세스에서 부르고
시계는 주입한다(진짜 sleep 없음).
"""

from __future__ import annotations

from datetime import timedelta

from m10_system_guard import refuse_real_system  # noqa: F401  (픽스처)
from remote_ci_monitor import worker_launch
from remote_ci_monitor.client import ClientError
from test_ssh_offer_m10 import home, sub  # noqa: F401  (픽스처)


def test_rp138_a_code_less_404_is_not_asked_again_within_an_hour(sub):  # noqa: F811
    # RP138 — 옛 메인의 코드 없는 404 는 not_prepared 와 같은 1시간 간격이다
    def old_coordinator(body):
        raise ClientError(404, "not found", {})

    sub.respond = old_coordinator
    sub.offer.prepare()
    assert len(sub.posts) == 1
    sub.clock.t += timedelta(minutes=59)
    sub.offer.periodic()
    assert len(sub.posts) == 1, "no second request before the hour"
    sub.clock.t += timedelta(minutes=2)
    sub.offer.periodic()
    assert len(sub.posts) == 2


def test_l1_the_two_ssh_keys_belong_to_the_front_end_not_to_the_refusal():
    # L1 — PR4: FRONT_KEYS 는 다섯, RUST_REFUSED_KEYS 는 비었다
    assert {"ssh_port", "ssh_authorized_keys"} <= set(worker_launch.FRONT_KEYS)
    assert len(worker_launch.FRONT_KEYS) == 5
    assert not worker_launch.RUST_REFUSED_KEYS
