"""M19 PR A — golive 출시 권한(grant)을 admin 과 나눈다: store · 서버 · DB v28.

명세: docs/m19-workplan.md §4 · §7(GL 행 가운데 PR 칸이 A 인 것) · 결정 790~829.

이름은 명세 §7 머리의 일반 낱말이다. `macbook` 은 `app` 의 grant 를 가진 client 토큰, `alice` 는
grant 가 없는 client 토큰, `boss` 는 admin 토큰이다. `app` 과 `other` 는 설정에 있는 저장소이고
`ghost` 는 설정에 없는 저장소다. 이 파일은 문서를 읽지 않는다(문서 잠금은 tests/test_docs_m19.py).
"""

from __future__ import annotations

import hashlib
import json
import sqlite3
from datetime import UTC, datetime
from pathlib import Path

import pytest

from remote_ci_monitor.store import DB_VERSION, LOGIN_PARENT_PREFIX, Store

FIXTURE = Path(__file__).parent / "fixtures" / "db_v0_16_0_schema.sql"
T0 = datetime(2026, 12, 23, 9, 0, tzinfo=UTC)
#: 권한이 거둬져 닫힌 잡의 `cancelled_by` 표지(§4.4) — 새 이름을 가져오지 않고 글자로 둔다.
#: 고치기 전의 빌드에서도 이 모듈이 모여 빨강이 단언에서 난다
WITHDRAWN = "release-right-withdrawn"


def box(job_id: int) -> str:
    """우편함 행의 키(결정 806)."""
    return f"closed_by_cli:{job_id}"


def sha(name: str) -> str:
    """시험 토큰의 저장된 sha256 — 비밀 글자를 레포에 두지 않으려고 이름에서 만든다."""
    return hashlib.sha256(f"secret-of-{name}".encode()).hexdigest()


# ── v27 픽스처 DB(GL20 · GL35) ────────────────────────────────────────────────


def v27_db(path: Path) -> sqlite3.Connection:
    """`tests/fixtures/db_v0_16_0_schema.sql`(v27 스키마, `release_auth` · `token_grants` 없음)로
    만든 DB 의 연결. 부르는 쪽이 행을 넣고 닫는다. 픽스처 파일은 읽기만 한다."""
    con = sqlite3.connect(path)
    con.executescript(FIXTURE.read_text())
    con.execute("PRAGMA user_version=27")
    con.commit()
    return con


def put_token(
    con: sqlite3.Connection,
    name: str,
    kind: str,
    *,
    revoked: bool = False,
    parent: str | None = None,
    pair_id: str | None = None,
) -> None:
    con.execute(
        "INSERT INTO tokens (name, sha256, admin, created_at, revoked_at, kind, pair_id) "
        "VALUES (?, ?, ?, ?, ?, ?, ?)",
        (
            name,
            sha(name),
            1 if kind == "admin" else 0,
            T0.timestamp(),
            T0.timestamp() + 60 if revoked else None,
            kind,
            pair_id,
        ),
    )
    if parent is not None:
        con.execute(
            "INSERT INTO server_state (key, value) VALUES (?, ?)",
            (LOGIN_PARENT_PREFIX + name, json.dumps({"name": parent, "sha256": sha(parent)})),
        )


def golive_inputs(**over) -> dict:
    return {
        "build_name": "1.0.1",
        "build_name_android": "",
        "confirm_build_number": "185",
        "mode": "release",
        "platform": "ios",
        **over,
    }


def put_job(
    con: sqlite3.Connection,
    requester: str,
    *,
    state: str = "scheduled",
    inputs: dict | None = None,
    label: str | None = None,
    source: dict | None = None,
    preset: str = "release-golive",
) -> int:
    src = source or {"mode": "git_ref", "repo": "app", "ref": "main", "sha": "ab" * 20}
    cur = con.execute(
        "INSERT INTO jobs (preset, inputs_json, key, source_json, requester_name, "
        "requester_label, state, created_at, not_before) VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)",
        (
            preset,
            json.dumps(inputs if inputs is not None else golive_inputs(), sort_keys=True),
            preset,
            json.dumps(src),
            requester,
            label if label is not None else f"store:{requester}",
            state,
            T0.timestamp(),
            T0.timestamp() + 3600 if state == "scheduled" else None,
        ),
    )
    return int(cur.lastrowid)


def auth_of(s: Store, job_id: int) -> dict | None:
    raw = s._conn().execute("SELECT release_auth FROM jobs WHERE id=?", (job_id,)).fetchone()[0]
    return None if raw is None else json.loads(raw)


def row_of(s: Store, job_id: int) -> sqlite3.Row:
    return s._conn().execute("SELECT * FROM jobs WHERE id=?", (job_id,)).fetchone()


def mailbox(s: Store) -> set[str]:
    rows = s._conn().execute("SELECT key FROM server_state WHERE key LIKE 'closed_by_cli:%'")
    return {r[0] for r in rows}


def test_gl20_a_v27_database_opens_as_v28_and_keeps_every_token(tmp_path):
    """GL20 — 판 올림은 표 · 열을 더하기만 한다. 토큰의 열은 그대로이고 grant 는 0 행이다."""
    path = tmp_path / "data" / "rcm.sqlite3"
    path.parent.mkdir()
    con = v27_db(path)
    put_token(con, "boss", "admin")
    put_token(con, "alice", "client")
    put_token(con, "build-01", "worker")
    put_token(con, "macbook", "client", pair_id="pair-mac")
    put_token(con, "boss-web", "admin", parent="boss")
    put_token(con, "old", "admin", revoked=True)
    booking = put_job(con, "boss")
    con.commit()
    before = [tuple(r) for r in con.execute("SELECT * FROM tokens ORDER BY name")]
    con.close()

    s = Store(path)
    try:
        assert DB_VERSION == 28
        assert s.user_version() == 28
        after = [tuple(r) for r in s._conn().execute("SELECT * FROM tokens ORDER BY name")]
        assert after == before
        assert s._conn().execute("SELECT count(*) FROM token_grants").fetchone()[0] == 0
        assert row_of(s, booking)["state"] == "scheduled"
        upgraded = {
            "grants": [tuple(r) for r in s._conn().execute("PRAGMA table_info(token_grants)")],
            "auth": [
                tuple(r)
                for r in s._conn().execute("PRAGMA table_info(jobs)")
                if r[1] == "release_auth"
            ],
        }
    finally:
        s.close()
    bak = path.parent / "backup" / "rcm.sqlite3.v27.bak"
    raw = sqlite3.connect(bak)
    try:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 27
        assert [tuple(r) for r in raw.execute("SELECT * FROM tokens ORDER BY name")] == before
    finally:
        raw.close()

    fresh = Store(tmp_path / "fresh" / "rcm.sqlite3")
    try:
        made = {
            "grants": [tuple(r) for r in fresh._conn().execute("PRAGMA table_info(token_grants)")],
            "auth": [
                tuple(r)
                for r in fresh._conn().execute("PRAGMA table_info(jobs)")
                if r[1] == "release_auth"
            ],
        }
    finally:
        fresh.close()
    # 열의 자리(cid)는 표마다 다를 수 있어 이름 · 형 · NOT NULL · 기본값 · PK 만 견준다
    assert [r[1:] for r in made["grants"]] == [r[1:] for r in upgraded["grants"]]
    assert [r[1:] for r in made["auth"]] == [r[1:] for r in upgraded["auth"]] != []


def test_gl20_a_number_27_database_that_already_has_the_v28_structure_still_opens(tmp_path):
    """GL20 마지막 갈래(F53) — 판 28 의 문장은 이미 v28 구조가 있는 DB 에서도 멱등이다."""
    path = tmp_path / "rcm.sqlite3"
    Store(path).close()
    con = sqlite3.connect(path)
    con.execute("PRAGMA user_version=27")
    con.commit()
    con.close()
    s = Store(path)
    try:
        assert s.user_version() == 28
    finally:
        s.close()


# ── 옛 잡 채우기(GL35 · 결정 807 · 817 · 823) ─────────────────────────────────


def gl35_db(path: Path) -> dict[str, int]:
    """GL35 의 v27 DB — 갈래마다 잡 번호를 돌려준다."""
    con = v27_db(path)
    put_token(con, "boss", "admin")
    put_token(con, "boss-web", "admin", parent="boss")
    put_token(con, "old", "admin", revoked=True)
    put_token(con, "old2", "admin", revoked=True)
    put_token(con, "old2-web", "admin", parent="old2")
    put_token(con, "old3", "admin", revoked=True)
    put_token(con, "alice", "client")
    ids = {
        "a": put_job(con, "boss"),
        "b": put_job(con, "boss-web"),
        "c_revoked": put_job(con, "old"),
        "c_dead_parent": put_job(con, "old2-web"),
        "d": put_job(con, "old3", state="running"),
        "e_plan": put_job(con, "boss", inputs=golive_inputs(mode="plan", confirm_build_number="")),
        "e_client": put_job(con, "alice"),
        "f_tree": put_job(
            con,
            "boss",
            preset="other-script",
            source={"mode": "tree", "tree_hash": "cd" * 32},
        ),
        "f_shape": put_job(
            con,
            "boss",
            inputs={"build_name": "1.0.1", "mode": "release"},
        ),
    }
    con.commit()
    con.close()
    return ids


def test_gl35_opening_fills_the_release_auth_of_old_bookings(tmp_path):
    path = tmp_path / "rcm.sqlite3"
    ids = gl35_db(path)
    s = Store(path)
    try:
        boss = {"repo": "app", "url_sha256": None, "via": "admin", "holder": "boss"}
        # (a)(b) — 브라우저 토큰이 건 예약도 뿌리(boss)를 holder 로 적는다
        assert auth_of(s, ids["a"]) == boss
        assert auth_of(s, ids["b"]) == boss
        # (c) 주인을 모르는 예약은 같은 트랜잭션에서 닫고 우편함에 적는다(결정 817)
        for key in ("c_revoked", "c_dead_parent"):
            row = row_of(s, ids[key])
            assert (row["state"], row["cancelled_by"]) == ("cancelled", WITHDRAWN)
            assert row["summary_code"] == "cancelled_before_start"
        assert mailbox(s) == {box(ids["c_revoked"]), box(ids["c_dead_parent"])}
        # (d) 도는 잡은 요청자 이름을 holder 로 적는다
        assert auth_of(s, ids["d"]) == {**boss, "holder": "old3"}
        assert row_of(s, ids["d"])["state"] == "running"
        # (e)(f) golive 출시의 모양이 아니거나 admin 이 건 것이 아니면 NULL 그대로다
        for key in ("e_plan", "e_client", "f_tree", "f_shape"):
            assert auth_of(s, ids[key]) is None, key
            assert row_of(s, ids[key])["state"] == "scheduled", key
    finally:
        s.close()


def test_gl35_the_fill_and_the_version_bump_are_one_commit(tmp_path, monkeypatch):
    """채우기가 실패하면 판도 오르지 않는다 — 판 28 인데 채우지 않은 DB 는 생기지 않는다."""
    path = tmp_path / "rcm.sqlite3"
    gl35_db(path)

    def boom(self, conn, now):
        raise sqlite3.OperationalError("fill failed")

    monkeypatch.setattr(Store, "_backfill_release_auth_tx", boom)
    with pytest.raises(sqlite3.OperationalError):
        Store(path)
    raw = sqlite3.connect(path)
    try:
        assert raw.execute("PRAGMA user_version").fetchone()[0] == 27
        cols = [r[1] for r in raw.execute("PRAGMA table_info(jobs)")]
        assert "release_auth" not in cols
    finally:
        raw.close()


def test_gl35_the_fill_runs_once(tmp_path):
    """멱등 — 채운 뒤 다시 불러도 바뀌는 것이 없다."""
    path = tmp_path / "rcm.sqlite3"
    ids = gl35_db(path)
    s = Store(path)
    try:
        before = [tuple(r) for r in s._conn().execute("SELECT * FROM jobs ORDER BY id")]
        conn = s._conn()
        conn.execute("BEGIN IMMEDIATE")
        assert s._backfill_release_auth_tx(conn, T0) == []
        conn.execute("COMMIT")
        assert [tuple(r) for r in s._conn().execute("SELECT * FROM jobs ORDER BY id")] == before
        assert auth_of(s, ids["a"])["holder"] == "boss"
    finally:
        s.close()
