"""M17 PR9b 2라운드 E1 — `ssh/state.json` 의 모든 쓰는 쪽이 읽기와 쓰기를 한 잠금 안에서 한다.

진짜 `SshOffer` 를 돌리고 잠금의 자리만 기록하는 가짜로 바꾼다. 시계는 손으로 정한다.
"""

from __future__ import annotations

import base64
import contextlib
from datetime import UTC, datetime, timedelta

from remote_ci_monitor import ssh_offer
from remote_ci_monitor.core import sshfiles as sf

NOW = datetime(2026, 12, 21, 3, 0, 0, tzinfo=UTC)
_BLOB = bytes([0, 0, 0, 11]) + b"ssh-ed25519" + bytes([0, 0, 0, 32]) + bytes(range(32))
PUBLIC = "ssh-ed25519 " + base64.b64encode(_BLOB).decode("ascii")
PAIR = "0123456789abcdef" * 2


class Ledger:
    """잠금을 쥔 동안과 놓은 동안에 일어난 일을 한 줄로 적는다."""

    def __init__(self, monkeypatch) -> None:
        self.events: list[str] = []
        self.held = 0
        self.on_take = None
        real_write, real_read = ssh_offer.write_state, ssh_offer.read_state

        @contextlib.contextmanager
        def lock(data_path, **kw):
            assert self.held == 0, "the state lock was taken twice by one writer"
            self.held += 1
            self.events.append("take")
            if self.on_take is not None:
                self.on_take(data_path)  # 기다리는 사이 다른 쓰는 쪽이 고쳤다
            try:
                yield
            finally:
                self.held -= 1
                self.events.append("release")

        def write(data_path, doc):
            self.events.append("write:held" if self.held else "write:UNLOCKED")
            real_write(data_path, doc)

        def read(data_path):
            self.events.append("read:held" if self.held else "read:free")
            return real_read(data_path)

        monkeypatch.setattr(ssh_offer, "state_lock", lock)
        monkeypatch.setattr(ssh_offer, "write_state", write)
        monkeypatch.setattr(ssh_offer, "read_state", read)


def offer_with_a_line(tmp_path, *, days_left: float = 2.0):
    keys = tmp_path / "keys" / "administrators_authorized_keys"
    keys.parent.mkdir()
    line = sf.authorized_line(PUBLIC, PAIR, NOW + timedelta(days=days_left))
    keys.write_bytes((line + "\n").encode("utf-8"))
    env = ssh_offer.Env(now=lambda: NOW)
    offer = ssh_offer.SshOffer(
        data_path=tmp_path / "data",
        name="w",
        pair_secret="",
        ssh_port=22,
        ssh_authorized_keys=str(keys),
        post=lambda body: None,
        contact=lambda: NOW - timedelta(seconds=10),  # 바로 전에 연락이 있었다
        heartbeat_seconds=60.0,
        log=lambda text: None,
        env=env,
    )
    offer.pair_id = PAIR
    ssh_offer.write_state(
        offer.data_path,
        {"v": 1, "pair_id": PAIR, "state": "prepared", "line": line, "path": str(keys)},
    )
    return offer, keys, line


def test_r2_e1_renew_reads_decides_and_writes_inside_one_state_lock(tmp_path, monkeypatch):
    offer, keys, old = offer_with_a_line(tmp_path)
    ledger = Ledger(monkeypatch)
    assert offer.renew() is True
    assert old not in keys.read_bytes().decode("utf-8")  # 새 줄로 바뀌었다
    assert "write:UNLOCKED" not in ledger.events and "read:free" not in ledger.events
    assert ledger.events.count("take") == 1  # 한 번 쥐고 읽고 쓰고 놓는다
    assert ledger.events.index("take") < ledger.events.index("read:held")
    assert ledger.events[-1] == "release"


def test_r2_e1_renew_acts_on_what_it_reads_after_it_got_the_lock(tmp_path, monkeypatch):
    offer, keys, old = offer_with_a_line(tmp_path)
    before = keys.read_bytes()
    ledger = Ledger(monkeypatch)

    def another_writer_ended_the_offer(data_path):
        doc = ssh_offer.read_state(data_path)
        doc.update(state="not_prepared", line=None, why="device_ssh_off")
        ssh_offer.write_state(data_path, doc)

    ledger.on_take = another_writer_ended_the_offer
    assert offer.renew() is False  # 기다린 사이 바뀐 상태를 다시 읽어 그에 따른다
    assert keys.read_bytes() == before
    assert ssh_offer.read_state(offer.data_path)["state"] == "not_prepared"  # 낡은 줄로 되덮지 않음


def test_r2_e1_writing_the_line_is_one_locked_unit(tmp_path, monkeypatch):
    offer, keys, _old = offer_with_a_line(tmp_path, days_left=7.0)
    keys.write_bytes(b"")
    ssh_offer.write_state(offer.data_path, {"v": 1, "pair_id": PAIR, "state": "not_prepared"})
    ledger = Ledger(monkeypatch)
    plan = ssh_offer.Plan(path=keys, port=22, user="me", host_keys=[])
    offer._write_line(plan, PUBLIC)
    assert "write:UNLOCKED" not in ledger.events and "read:free" not in ledger.events
    assert ledger.events.count("take") == 1  # `pending` 과 `prepared` 가 한 잠금 안이다
    assert ssh_offer.read_state(offer.data_path)["state"] == "prepared"
    assert sf.find_line(keys.read_bytes().decode("utf-8"), PAIR) is not None
