"""M17 PR9b — 검증 3라운드 고침(P2-6): 관리자 키를 바꿀 때 옛 줄이 남지 않는다(R3-4)."""

# ruff: noqa: F811, F401

from __future__ import annotations

from datetime import UTC, datetime

from m17_pr9_support import KEY, PAIR, KeyWorld
from remote_ci_monitor import admin_key, elevated
from remote_ci_monitor.core import sshfiles as sf
from test_m17_pr7_elevated import go, record, request, seed
from test_m17_pr9_elevated import World, good_spec, pd, sec

WHEN = datetime(2027, 1, 1, tzinfo=UTC)
KEY2 = KEY.replace("AAAAC3NzaC1lZDI1NTE5AAAAIO9C", "AAAAC3NzaC1lZDI1NTE5AAAAIO8C")
FP, FP2 = sf.key_fingerprint(KEY), sf.key_fingerprint(KEY2)
OLD_LINE = sf.authorized_line(KEY, PAIR, WHEN)


def key_b() -> admin_key.Key:
    return admin_key.Key(KEY2, FP2, "http://m:8787", "me", PAIR)


def test_r4_high_r3_4_a_rotation_replaces_the_crlf_line_of_the_same_pair():
    world = KeyWorld(f"# keep\r\n{OLD_LINE}\r\nssh-rsa AAAAother\r\n")
    res = admin_key.apply(world, key_b(), PAIR, FP)
    assert res.ok, res.lines
    assert KEY not in world.text and KEY2 in world.text
    assert sum(1 for t in world.text.split("\n") if sf.parse_line(t.rstrip("\r"))) == 1
    assert world.text.startswith("# keep\r\n") and world.text.endswith("ssh-rsa AAAAother\r\n")


def test_r4_high_r3_4_the_record_is_not_updated_while_the_old_key_is_still_authorized():
    class Stuck(KeyWorld):
        def write(self, text: str) -> None:  # 새 줄은 들어갔는데 옛 줄이 남는 쓰기
            super().write(text if KEY2 in text else self.text)

    world = KeyWorld(f"{OLD_LINE}\r\n")
    res = admin_key.apply(world, key_b(), PAIR, FP)
    assert res.ok and res.record is not None
    # 옛 줄이 남으면 성공이 아니다
    stuck = KeyWorld(f"{OLD_LINE}\r\n")
    stuck.write = lambda text: (
        stuck.calls.append("write") or setattr(stuck, "text", text + f"{OLD_LINE}\r\n")
    )
    res = admin_key.apply(stuck, key_b(), PAIR, FP)
    assert not res.ok and res.record is None


def test_r4_high_r3_4_the_elevated_rotation_leaves_one_line_and_removal_leaves_none(pd, sec):
    seed(
        pd,
        sec,
        {
            "worker_sid": elevated_me(),
            "ssh": {
                "admin_key": {
                    "fingerprint": FP,
                    "pair_id": PAIR,
                    "inserted_at": "2026-12-01T00:00:00Z",
                    "expires_at": "2026-12-31T00:00:00Z",
                }
            },
        },
    )
    world = World()
    world.keys.text = f"{OLD_LINE}\r\n"
    spec = good_spec(public_key=KEY2, fingerprint=FP2)
    out = go(pd, world, request(mode="key", admin_key=spec))
    assert out.code == 0, out.lines
    out = go(pd, world, request(mode="key", admin_key=elevated.AdminKeySpec(action="remove")))
    assert out.code == 0, out.lines
    assert KEY not in world.keys.text and KEY2 not in world.keys.text


def test_r4_s_med_2_a_line_of_the_pair_with_another_fingerprint_is_a_failure_not_absence():
    world = KeyWorld(f"{sf.authorized_line(KEY2, PAIR, WHEN)}\r\n")
    res = admin_key.remove(world, pair_id=PAIR, fingerprint=FP)
    assert not res.ok and "write" not in world.calls
    assert any("another key" in line for line in res.lines)


def elevated_me() -> str:
    from m17_pr7_support import ME

    return ME
