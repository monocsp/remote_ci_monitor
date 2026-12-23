"""`mutcheck=only` 판의 마지막 상태 올리기가 실패하면 0 으로 끝나지 않는다 (M16 · E19).

토큰은 읽혔는데(그래서 시작할 때 75 로 끝나지 않았는데) 마지막 `rcm/mutcheck` 상태가 안 올라가면,
잡이 0 으로 끝나고 `rcm/mutcheck` 에는 pending 만 남았다. 이 판의 일은 그 상태를 올리는 것이므로
못 올린 것은 코드가 아니라 기기 · 망의 문제다 — 시작할 때 토큰이 없을 때와 같이 75 로 끝난다.
틀(대역 · 스크립트 실행)은 `tests/test_rcm_ci_linux_m16.py` 의 것을 가져다 쓴다.
"""

from __future__ import annotations

import pytest

from test_rcm_ci_linux_m16 import MUTCHECK, mac_path, status_only
from test_rcm_ci_linux_m16 import ci as ci  # noqa: F401 — 픽스처
from test_rcm_ci_linux_m16 import template as template  # noqa: F401 — 픽스처
from test_rcm_ci_script import Checkout

LOST = "cannot post rcm/mutcheck: the final status was not posted"


@pytest.mark.parametrize("path", ["linux", "mac"])
def test_e19_a_status_only_run_whose_final_post_is_lost_ends_75(ci: Checkout, path):  # E19
    status_only(ci, path)
    result = ci.run(gh="first-success-lost")  # 첫 success 올리기만 실패 — 이 판에서는 마지막 것이다
    assert result.code == 75, result.output
    assert MUTCHECK in result.steps
    assert [s["state"] for s in result.statuses] == ["pending"]
    assert len([s for s in result.summaries if LOST in s]) == 1


@pytest.mark.parametrize("path", ["linux", "mac"])
def test_e19_a_red_mutcheck_still_ends_1_when_its_post_is_lost(ci: Checkout, path):  # E19
    status_only(ci, path)
    result = ci.run(gh="post-fails", fail=MUTCHECK)
    assert result.code == 1, result.output
    assert not [s for s in result.summaries if LOST in s]


@pytest.mark.parametrize("path", ["linux", "mac"])
def test_e19_a_trial_status_only_run_with_a_failing_post_is_still_0(ci: Checkout, path):  # E19
    status_only(ci, path)
    ci.env["RCM_TRIAL"] = "1"
    result = ci.run(gh="post-fails")
    assert result.code == 0, result.output
    assert not [s for s in result.summaries if LOST in s]


@pytest.mark.parametrize("path", ["linux", "mac"])
def test_e19_a_status_only_run_that_posts_is_still_0(ci: Checkout, path):  # E19
    status_only(ci, path)
    result = ci.run()
    assert result.code == 0, result.output
    assert result.statuses[-1]["state"] == "success"
    assert not [s for s in result.summaries if LOST in s]


def test_e19_the_normal_run_keeps_ending_0_when_its_final_post_is_lost(ci: Checkout):  # E19
    mac_path(ci)
    ci.say("full")
    result = ci.run(gh="first-success-lost")
    assert result.code == 0, result.output
    assert not [s for s in result.summaries if LOST in s]
