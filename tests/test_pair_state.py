"""M5t-c PR3: 짝지은 워커의 상태 파일(docs/m5tc-workplan.md §4.3 「상태 파일」, 결정 314 ·
340 · 341).

쓰는 쪽 `PairStateWriter` 와 읽는 쪽 `read_pair_state` · `judge_pair_state`(읽는 표 1~13행)를 PI39
의 경우마다 본다. 시계는 주입하고(진짜 대기 없음) 다른 소유자는 `euid` 를 주입해 흉내 낸다.
"""

from __future__ import annotations

import json
import os
import secrets
import stat
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from remote_ci_monitor import pair_state as ps

T0 = datetime(2026, 11, 27, 9, 0, 0, tzinfo=UTC)


class Wall:
    def __init__(self, t: datetime = T0) -> None:
        self.t = t

    def __call__(self) -> datetime:
        return self.t

    def advance(self, seconds: float) -> None:
        self.t += timedelta(seconds=seconds)


def new_pair_id() -> str:
    return os.urandom(16).hex()


def writer(tmp_path: Path, pair_id: str, wall: Wall, logs: list[str], **kw) -> ps.PairStateWriter:
    return ps.PairStateWriter(
        tmp_path / "data",
        pair_id,
        now_fn=wall,
        log=logs.append,
        pid=kw.pop("pid", 4242),
        process_start=kw.pop("process_start", "ps:Fri Nov 27 09:00:00 2026"),
        **kw,
    )


def doc_of(tmp_path: Path, pair_id: str) -> dict:
    return json.loads((tmp_path / "data" / "pair-state" / f"{pair_id}.json").read_text())


# ── 쓰기 ────────────────────────────────────────────────────────────────────


def test_pi39_a_the_file_is_0600_in_a_0700_folder_and_holds_no_secret(tmp_path):
    """변이 `pair-state-secret-written` — 세션 id 원값 대신 sha256 앞 12자만 싣는다."""
    pid, logs, wall = new_pair_id(), [], Wall()
    session = secrets.token_hex(16)
    w = writer(tmp_path, pid, wall, logs)
    w.start(thread=False)
    w.set_session(session)
    w.update(dialed="http://127.0.0.1:9", server_identity="verified")
    w.registered()
    w.tick()
    path = tmp_path / "data" / "pair-state" / f"{pid}.json"
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    raw = path.read_text()
    assert session not in raw
    doc = json.loads(raw)
    assert doc["session_tag"] == ps.session_tag(session) and len(doc["session_tag"]) == 12
    assert set(doc) == set(ps.STATE_KEYS)
    assert (doc["server_identity"], doc["registration"], doc["reason"]) == (
        "verified",
        "registered",
        None,
    )
    assert ps.judge_pair_state(doc, wall(), alive=True).state == "ok"


def test_pi39_the_write_goes_through_a_temp_file_and_os_replace(tmp_path, monkeypatch):
    """변이 `pair-state-written-in-place` — 쓰는 도중을 읽는 순간이 없다."""
    pid, logs, wall = new_pair_id(), [], Wall()
    calls: list[tuple[str, str]] = []
    real = os.replace

    def spy(a, b):
        calls.append((Path(a).name, Path(b).name))
        return real(a, b)

    monkeypatch.setattr(ps.os, "replace", spy)
    w = writer(tmp_path, pid, wall, logs)
    w.start(thread=False)
    assert calls and calls[-1][1] == f"{pid}.json"
    assert calls[-1][0].startswith(f".{pid}.json.tmp-")
    assert [p.name for p in (tmp_path / "data" / "pair-state").iterdir()] == [f"{pid}.json"]


@pytest.mark.parametrize("trap", ["symlink", "other_uid", "loose"])
def test_pi39_a_folder_that_is_not_ours_is_not_written(tmp_path, trap):
    pid, logs, wall = new_pair_id(), [], Wall()
    data = tmp_path / "data"
    data.mkdir()
    if trap == "symlink":
        (tmp_path / "elsewhere").mkdir(mode=0o700)
        (data / "pair-state").symlink_to(tmp_path / "elsewhere")
    else:
        (data / "pair-state").mkdir(mode=0o700)
        if trap == "loose":
            (data / "pair-state").chmod(0o755)
    euid = os.geteuid() + (1 if trap == "other_uid" else 0)
    w = writer(tmp_path, pid, wall, logs, euid_fn=lambda: euid)
    w.start(thread=False)
    assert not (tmp_path / "elsewhere" / f"{pid}.json").exists()
    assert not (data / "pair-state" / f"{pid}.json").exists() or trap == "symlink"
    assert any("pairing state" in line for line in logs)


def test_pi39_h_two_paired_configs_share_a_data_dir_without_touching_each_other(tmp_path):
    a, b, wall = new_pair_id(), new_pair_id(), Wall()
    wa, wb = writer(tmp_path, a, wall, []), writer(tmp_path, b, wall, [])
    wa.start(thread=False)
    wb.start(thread=False)
    wa.update(server_identity="failing", reason="hello_bad_mac")
    wa.tick()
    wb.update(server_identity="verified")
    wb.registered()
    wb.tick()
    assert doc_of(tmp_path, a)["server_identity"] == "failing"
    assert doc_of(tmp_path, b)["registration"] == "registered"


def test_pi39_j_while_finishing_the_file_is_refreshed_every_tick(tmp_path):
    pid, logs, wall = new_pair_id(), [], Wall()
    w = writer(tmp_path, pid, wall, logs)
    w.start(thread=False)
    w.terminal("token_rejected")
    for _ in range(10):
        wall.advance(60)
        w.tick()
        doc = doc_of(tmp_path, pid)
        j = ps.judge_pair_state(doc, wall(), alive=True)
        assert j.state == "fail" and j.text.startswith("stopping:")


# ── 재시작 · 종료(340, 4라운드 V2-2) ─────────────────────────────────────────


def test_pi39_i_a_new_process_carries_last_terminal_until_a_registration(tmp_path):
    """변이 `pair-state-terminal-cleared-on-restart`."""
    pid, wall = new_pair_id(), Wall()
    old = writer(tmp_path, pid, wall, [], pid=100)
    old.start(thread=False)
    old.terminal("proof_bad_mac")
    old.close(0, "proof_bad_mac")
    first = doc_of(tmp_path, pid)
    assert first["last_terminal"]["reason"] == "proof_bad_mac"
    assert first["exited"]["code"] == 0 and first["exited"]["pid"] == 100
    wall.advance(30)
    logs: list[str] = []
    new = writer(tmp_path, pid, wall, logs, pid=200)
    new.start(thread=False)
    new.update(server_identity="unknown", registration="retrying", reason="hello_no_answer")
    new.tick()
    doc = doc_of(tmp_path, pid)
    assert doc["last_terminal"] == first["last_terminal"]
    assert doc["exited"] is None and doc["pid"] == 200
    j = ps.judge_pair_state(doc, wall(), alive=True)
    assert j.state == "fail" and "a new process (pid 200) is retrying" in j.text
    new.update(server_identity="verified")
    new.registered()
    new.tick()
    doc = doc_of(tmp_path, pid)
    assert doc["last_terminal"] is None
    assert ps.judge_pair_state(doc, wall(), alive=True).state == "ok"


def test_pi39_l_a_stop_does_not_overwrite_last_terminal(tmp_path):
    """변이 `pair-state-terminal-overwritten-by-stop` — 읽는 표 5번 행."""
    pid, wall = new_pair_id(), Wall()
    old = writer(tmp_path, pid, wall, [], pid=100)
    old.start(thread=False)
    old.terminal("token_rejected")
    old.close(0, "token_rejected")
    new = writer(tmp_path, pid, wall, [], pid=200)
    new.start(thread=False)
    new.close(0, "stopped")
    doc = doc_of(tmp_path, pid)
    assert doc["exited"]["reason"] == "stopped"
    assert doc["last_terminal"]["reason"] == "token_rejected"
    j = ps.judge_pair_state(doc, wall(), alive=False)
    assert j.state == "fail" and j.bucket == "problems"
    assert j.text.startswith("the worker stopped at ")


def test_pi39_a_protocol_exit_does_not_touch_last_terminal(tmp_path):
    pid, wall = new_pair_id(), Wall()
    w = writer(tmp_path, pid, wall, [])
    w.start(thread=False)
    w.close(3, "protocol")
    doc = doc_of(tmp_path, pid)
    assert doc["last_terminal"] is None and doc["exited"]["reason"] == "protocol"


def test_pi39_an_unreadable_previous_file_starts_a_new_one_with_a_log_line(tmp_path):
    pid, wall, logs = new_pair_id(), Wall(), []
    folder = tmp_path / "data" / "pair-state"
    folder.mkdir(parents=True, mode=0o700)
    (folder / f"{pid}.json").write_text("{not json")
    (folder / f"{pid}.json").chmod(0o600)
    w = writer(tmp_path, pid, wall, logs)
    w.start(thread=False)
    assert "the previous pairing state file could not be read — starting a new one" in logs
    assert doc_of(tmp_path, pid)["last_terminal"] is None


# ── 읽기 ────────────────────────────────────────────────────────────────────


def written(tmp_path: Path, pair_id: str, **fields) -> Path:
    w = writer(tmp_path, pair_id, Wall(), [])
    w.start(thread=False)
    if fields:
        w.update(**fields)
        w.tick()
    return tmp_path / "data"


def test_pi39_g_a_missing_file_is_row_1(tmp_path):
    status, doc = ps.read_pair_state(tmp_path / "data", new_pair_id())
    assert (status, doc) == ("missing", None)
    j = ps.judge_read(status, doc, T0, alive=False)
    assert (j.state, j.bucket) == ("warn", "warnings")
    assert j.text == "no paired worker has run with this config yet"


@pytest.mark.parametrize("damage", ["0644", "symlink", "json", "pair_id", "v", "owner"])
def test_pi39_g_a_damaged_file_is_not_read(tmp_path, damage):
    """변이 `pair-state-uid-not-checked` — `sudo` 로 남의 워커를 보면 이 행이다."""
    pid = new_pair_id()
    data = written(tmp_path, pid, server_identity="verified")
    path = data / "pair-state" / f"{pid}.json"
    euid = os.geteuid()
    if damage == "0644":
        path.chmod(0o644)
    elif damage == "symlink":
        real = tmp_path / "real.json"
        real.write_text(path.read_text())
        real.chmod(0o600)
        path.unlink()
        path.symlink_to(real)
    elif damage == "json":
        path.write_text("[" * 5000)
    elif damage == "pair_id":
        doc = json.loads(path.read_text())
        doc["pair_id"] = new_pair_id()
        path.write_text(json.dumps(doc))
    elif damage == "v":
        doc = json.loads(path.read_text())
        doc["v"] = 2
        path.write_text(json.dumps(doc))
    else:
        euid += 1
    status, doc = ps.read_pair_state(data, pid, euid=euid)
    assert (status, doc) == ("unreadable", None)
    j = ps.judge_read(status, doc, T0, alive=True)
    assert (j.state, j.bucket) == ("warn", "undecided")
    assert j.text == "cannot read the worker's state file"


def base_doc(**kw) -> dict:
    doc = {
        "v": 1,
        "pair_id": new_pair_id(),
        "dialed": "http://127.0.0.1:9",
        "server_identity": "verified",
        "registration": "registered",
        "reason": None,
        "reject_verified": None,
        "since": "2026-11-27T09:00:00Z",
        "updated_at": "2026-11-27T09:00:00Z",
        "pid": 77,
        "process_start": None,
        "session_tag": None,
        "exited": None,
        "last_terminal": None,
    }
    doc.update(kw)
    return doc


TERM = {"reason": "proof_bad_mac", "at": "2026-11-27T08:50:00Z", "pid": 5}


@pytest.mark.parametrize(
    "name, doc, alive, now_plus, state, bucket, starts",
    [
        (
            "3 stopping",
            base_doc(registration="failed", reason="proof_bad_mac", last_terminal=TERM),
            True,
            10,
            "fail",
            "problems",
            "stopping:",
        ),
        (
            "4 a new process",
            base_doc(registration="retrying", server_identity="unknown", last_terminal=TERM),
            True,
            10,
            "fail",
            "problems",
            "the worker stopped at 2026-11-27T08:50:00Z",
        ),
        (
            "5 stopped",
            base_doc(last_terminal=TERM, exited={"code": 0, "reason": "stopped"}),
            False,
            10,
            "fail",
            "problems",
            "the worker stopped at 2026-11-27T08:50:00Z",
        ),
        (
            "5 alive but stale",
            base_doc(last_terminal=TERM),
            True,
            400,
            "fail",
            "problems",
            "the worker stopped at",
        ),
        (
            "6 exited",
            base_doc(exited={"code": 0, "reason": "stopped", "at": "2026-11-27T09:00:00Z"}),
            False,
            10,
            "warn",
            "warnings",
            "the worker is not running (stopped at 2026-11-27T09:00:00Z)",
        ),
        ("7 killed", base_doc(), False, 10, "warn", "undecided", "the worker that wrote this"),
        ("8 stale", base_doc(), True, 400, "warn", "undecided", "not updated for 6 min"),
        ("8 future", base_doc(), True, -120, "warn", "undecided", "not updated for"),
        ("9 ok", base_doc(), True, 10, "ok", None, ""),
        (
            "10 retrying unverified",
            base_doc(registration="retrying", reason="token_rejected", reject_verified=False),
            True,
            10,
            "fail",
            "problems",
            "",
        ),
        (
            "11 verified none",
            base_doc(registration="none"),
            True,
            10,
            "warn",
            "undecided",
            "",
        ),
        (
            "11 expired",
            base_doc(registration="retrying", reason="proof_expired"),
            True,
            10,
            "warn",
            "undecided",
            "",
        ),
        (
            "12 failing",
            base_doc(server_identity="failing", registration="none", reason="hello_bad_mac"),
            True,
            10,
            "fail",
            "problems",
            "",
        ),
        (
            "13 unknown",
            base_doc(server_identity="unknown", registration="none", reason="discovery_none"),
            True,
            10,
            "warn",
            "undecided",
            "",
        ),
    ],
)
def test_pi39_the_reading_table(name, doc, alive, now_plus, state, bucket, starts):
    """변이 `pair-state-stale-read-as-ok` — 오래됨 · 죽은 프로세스를 보지 않으면 빨갛다."""
    now = T0 + timedelta(seconds=now_plus)
    j = ps.judge_pair_state(doc, now, alive=alive)
    assert (j.state, j.bucket) == (state, bucket), name
    assert j.text.startswith(starts), (name, j.text)


def test_pi45_a_retrying_reject_that_was_not_proved_says_so():
    doc = base_doc(registration="retrying", reason="pool_mismatch", reject_verified=False)
    j = ps.judge_pair_state(doc, T0, alive=True)
    assert j.text.endswith("(not proved by the coordinator)")
    doc["reject_verified"] = True
    assert not ps.judge_pair_state(doc, T0, alive=True).text.endswith(
        "(not proved by the coordinator)"
    )


def test_pi39_the_json_state_names_for_doctor():
    assert ps.judge_pair_state(base_doc(), T0, alive=True).json_state == "ok"
    assert (
        ps.judge_pair_state(base_doc(server_identity="failing"), T0, alive=True).json_state
        == "fail"
    )
    assert ps.judge_pair_state(base_doc(), T0, alive=False).json_state == "unknown"
    assert ps.judge_read("missing", None, T0, alive=False).json_state == "none"
