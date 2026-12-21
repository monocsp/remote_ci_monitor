"""M17 PR9b — 검증 2라운드 고침(P2-5): 관리자 키 줄을 CRLF 에서도 빼고, 줄이 남아 있으면 기록을
지우지 않는다(R4, HIGH-R2-6). 진짜 `admin_key.remove` 와 PR9 의 키 파일 가짜 세계."""

from __future__ import annotations

from datetime import UTC, datetime

import pytest

from m17_pr9_support import KEY, PAIR, KeyWorld
from remote_ci_monitor import admin_key
from remote_ci_monitor.core import sshfiles as sf

WHEN = datetime(2027, 1, 1, tzinfo=UTC)
FP = sf.key_fingerprint(KEY)
MINE = sf.authorized_line(KEY, PAIR, WHEN)
OTHER_PAIR = "b" * 32


@pytest.mark.parametrize("eol", ["\n", "\r\n"], ids=["lf", "crlf"])
def test_r3_high_r2_6_the_managed_line_is_removed_with_either_line_ending_wm157(eol):
    keep = f"# mine{eol}ssh-ed25519 AAAAother me@laptop{eol}"
    world = KeyWorld(f"{keep}{MINE}{eol}")
    res = admin_key.remove(world, pair_id=PAIR, fingerprint=FP)
    assert res.ok, res.lines
    assert world.text == keep  # 다른 줄은 바이트 그대로, 줄바꿈도 그대로


def test_r3_high_r2_6_a_crlf_line_that_is_not_removed_is_a_failure_not_a_success_wm157():
    # 줄을 알아보지 못하면 「rcm 줄이 없다」 로 끝나 기록이 지워진다 — 줄이 남으면 안 된다
    world = KeyWorld(f"{MINE}\r\n")
    res = admin_key.remove(world, pair_id=PAIR, fingerprint=FP)
    assert res.ok and MINE not in world.text


def test_r3_high_r2_6_only_the_recorded_pair_and_fingerprint_are_removed_wm157():
    theirs = sf.authorized_line(KEY, OTHER_PAIR, WHEN)
    world = KeyWorld(f"{theirs}\r\n{MINE}\r\n")
    res = admin_key.remove(world, pair_id=PAIR, fingerprint=FP)
    assert res.ok, res.lines
    assert world.text == f"{theirs}\r\n"


def test_r3_high_r2_6_a_line_of_the_pair_with_another_fingerprint_is_left_alone_wm157():
    key2 = KEY.replace("AAAAC3NzaC1lZDI1NTE5AAAAIO9C", "AAAAC3NzaC1lZDI1NTE5AAAAIO8C")
    other_key = sf.authorized_line(key2, PAIR, WHEN)
    world = KeyWorld(f"{other_key}\r\n")
    res = admin_key.remove(world, pair_id=PAIR, fingerprint=FP)
    # 같은 짝의 줄이 다른 키로 남아 있다 — 「줄이 없다」 가 아니다(P2-6 S-MED-2)
    assert not res.ok and world.text == f"{other_key}\r\n"
    assert any("another key" in line for line in res.lines)


def test_r3_high_r2_6_a_line_still_there_after_the_write_keeps_the_record_wm157():
    class Stuck(KeyWorld):
        def write(self, text: str) -> None:  # 쓰기가 받아들여졌지만 줄이 그대로다
            return None

    world = Stuck(f"{MINE}\r\n")
    res = admin_key.remove(world, pair_id=PAIR, fingerprint=FP)
    assert not res.ok
