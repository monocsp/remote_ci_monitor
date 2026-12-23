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
from datetime import UTC, datetime, timedelta
from pathlib import Path

import pytest

from remote_ci_monitor.config import RepoConfig, parse_preset, parse_release_profile
from remote_ci_monitor.store import (
    DB_VERSION,
    LOGIN_PARENT_PREFIX,
    Store,
)
from test_release_golive import (
    BOTH_APPROVED,
    GOLIVE,
    GOLIVE_INPUTS,
    GOLIVE_PLAN,
    GoliveServer,
    code_of,
    golive_jobs,
    release_body,
)
from test_server_release_routes import NOW, PROFILE, preset
from test_server_release_routes import remote as _remote

remote = _remote  # 픽스처를 이 모듈의 이름공간에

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


# ── store 의 판정 · grant · 거두기 · 훑기(§4.2 · §4.5 · 결정 792 · 794 · 795 · 819) ──

APP_URL = "https://git.example.invalid/team/app.git"
OTHER_URL = "https://git.example.invalid/team/other.git"


def url_hash(url: str) -> str:
    return hashlib.sha256(url.encode()).hexdigest()


def make_job(
    s: Store, requester: str, *, auth: dict | None, state: str = "scheduled", **inp
) -> int:
    """잡 하나를 만들고 권한 출처를 적는다 — 서버 없이 store 만으로(GL46)."""
    from remote_ci_monitor.core.model import Requester, Source

    src = Source(mode="git_ref", repo=(auth or {}).get("repo") or "app", ref="main", sha="ab" * 20)
    job = s.create_job(
        preset="release-golive",
        inputs=golive_inputs(**inp),
        key="release-golive",
        concurrency_group=None,
        source=src,
        requester=Requester(name=requester, label=f"store:{requester}"),
        timeout_seconds=600,
        join_key=None,
        now=T0,
        state="scheduled" if state == "scheduled" else "queued",
        not_before=T0 + timedelta(hours=1) if state == "scheduled" else None,
    )
    if auth is not None:
        s._conn().execute("UPDATE jobs SET release_auth=? WHERE id=?", (json.dumps(auth), job.id))
    if state == "running":
        s._conn().execute(
            "UPDATE jobs SET state='running', started_at=? WHERE id=?", (T0.timestamp(), job.id)
        )
    return job.id


def grant_auth(holder: str, repo: str = "app", via: str = "grant") -> dict:
    url = APP_URL if repo == "app" else OTHER_URL
    return {"repo": repo, "url_sha256": url_hash(url), "via": via, "holder": holder}


def grants_of(s: Store) -> set[tuple[str, str]]:
    rows = s._conn().execute("SELECT token_name, repo FROM token_grants")
    return {(r[0], r[1]) for r in rows}


@pytest.fixture
def st(tmp_path):
    s = Store(tmp_path / "rcm.sqlite3")
    try:
        yield s
    finally:
        s.close()


def test_gl46_revoking_one_grant_cancels_only_that_holders_bookings_for_that_repo(st):
    """GL46 — 다른 저장소 · 다른 holder · plan 잡 · admin 잡은 그대로다(변이 GL29 (d))."""
    st.add_token("macbook", now=T0)
    st.add_token("macbook2", now=T0)
    st.add_token("boss", admin=True, now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    st.grant_release("macbook", "other", url_hash(OTHER_URL), T0)
    st.grant_release("macbook2", "app", url_hash(APP_URL), T0)
    mine = make_job(st, "macbook", auth=grant_auth("macbook"))
    others = {
        "other": make_job(st, "macbook", auth=grant_auth("macbook", "other"), build_name="1.0.2"),
        "plan": make_job(st, "macbook", auth=None, mode="plan", confirm_build_number=""),
        "macbook2": make_job(st, "macbook2", auth=grant_auth("macbook2"), build_name="1.0.3"),
        "boss": make_job(st, "boss", auth=grant_auth("boss", via="admin"), build_name="1.0.4"),
    }
    before = {k: (row_of(st, j)["state"], row_of(st, j)["cancelled_by"]) for k, j in others.items()}

    done = st.revoke_release_grant("macbook", "app", T0)

    assert done.cancelled == (mine,) and done.running == ()
    row = row_of(st, mine)
    assert (row["state"], row["cancelled_by"]) == ("cancelled", WITHDRAWN)
    assert row["summary_code"] == "cancelled_before_start"
    after = {k: (row_of(st, j)["state"], row_of(st, j)["cancelled_by"]) for k, j in others.items()}
    assert after == before
    assert grants_of(st) == {("macbook", "other"), ("macbook2", "app")}
    assert mailbox(st) == {box(mine)}


def test_gl46_a_running_job_is_left_and_named(st):
    """GL11 의 store 쪽 — 도는 잡은 건드리지 않고 번호를 돌려준다(결정 792)."""
    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    running = make_job(st, "macbook", auth=grant_auth("macbook"), state="running")
    done = st.revoke_release_grant("macbook", "app", T0)
    assert done == type(done)(cancelled=(), running=(running,))
    assert row_of(st, running)["state"] == "running"
    assert row_of(st, running)["cancel_requested_at"] is None


def test_revoke_grant_of_a_grant_that_is_not_there_writes_nothing(st):
    from remote_ci_monitor.store import GrantNotFound

    st.add_token("alice", now=T0)
    with pytest.raises(GrantNotFound):
        st.revoke_release_grant("alice", "app", T0)
    assert grants_of(st) == set()


def test_gl35_revoking_the_admin_cancels_the_filled_bookings_and_leaves_the_lookalikes(tmp_path):
    """GL35 (a)(b)(f) — 채운 예약은 `boss` 의 폐기가 닫고(결정 794) 흉내만 낸 잡은 그대로다."""
    path = tmp_path / "rcm.sqlite3"
    ids = gl35_db(path)
    s = Store(path)
    try:
        assert s.revoke_token("boss", T0) is True
        for key in ("a", "b"):
            row = row_of(s, ids[key])
            assert (row["state"], row["cancelled_by"]) == ("cancelled", WITHDRAWN), key
        for key in ("f_tree", "f_shape", "e_plan"):
            assert row_of(s, ids[key])["state"] == "scheduled", key
        assert {box(ids["a"]), box(ids["b"])} <= mailbox(s)
    finally:
        s.close()


def test_gl45_device_removal_revokes_and_cancels_in_one_commit(st):
    """GL45 (a) — 기기 삭제의 client 갈래가 폐기와 취소를 같은 커밋에서 한다(결정 819)."""
    from remote_ci_monitor.core import devices as device_rules

    st.add_paired_token(
        "macbook", kind="client", pool=None, pair_id="pair-mac", paired_host="macbook",
        paired_addr="192.0.2.5", now=T0,
    )  # fmt: skip
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    booking = make_job(st, "macbook", auth=grant_auth("macbook"))
    token = st.token_row("macbook")
    step = st.begin_device_removal(
        "macbook",
        connected_at=device_rules.connected_at_text(token.created_at),
        shown=(),
        by="boss",
        now=T0,
        grace_seconds=5,
    )
    assert step.outcome == "revoked", step
    assert st.token_row("macbook").revoked_at is not None
    row = row_of(st, booking)
    assert (row["state"], row["cancelled_by"]) == ("cancelled", WITHDRAWN)
    assert grants_of(st) == set()
    assert mailbox(st) == {box(booking)}


def test_gl45_finishing_a_device_removal_revokes_and_cancels(st):
    """GL45 (b) — 마무리(`finish_device_removal`)의 폐기도 같은 트랜잭션에서 훑는다."""
    from remote_ci_monitor.core import devices as device_rules

    st.add_paired_token(
        "macbook", kind="client", pool=None, pair_id="pair-mac", paired_host="macbook",
        paired_addr="192.0.2.5", now=T0,
    )  # fmt: skip
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    booking = make_job(st, "macbook", auth=grant_auth("macbook"))
    token = st.token_row("macbook")
    mark = {"by": "boss", "at": "2026-12-23T09:00:00Z"}
    mark["created_at"] = device_rules.connected_at_text(token.created_at)
    st._conn().execute(
        "INSERT INTO server_state (key, value) VALUES (?, ?)",
        (device_rules.removal_key("macbook"), json.dumps(mark)),
    )
    step = st.finish_device_removal("macbook", lambda: T0)
    assert step.outcome == "done", step
    assert st.token_row("macbook").revoked_at is not None
    row = row_of(st, booking)
    assert (row["state"], row["cancelled_by"]) == ("cancelled", WITHDRAWN)
    assert mailbox(st) == {box(booking)}


def test_gl45_a_failing_sweep_leaves_the_token_alive(st, monkeypatch):
    """GL45 (c) — 바깥 트랜잭션 없이 부른 폐기에서 훑기가 실패하면 토큰도 폐기되지 않는다."""
    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    booking = make_job(st, "macbook", auth=grant_auth("macbook"))

    def boom(*a, **k):
        raise RuntimeError("sweep failed")

    monkeypatch.setattr(Store, "_withdraw_release_rights_tx", boom)
    with pytest.raises(RuntimeError):
        st.revoke_token("macbook", T0)
    assert st.token_row("macbook").revoked_at is None
    assert row_of(st, booking)["state"] == "scheduled"
    assert grants_of(st) == {("macbook", "app")}


def test_a_replaced_paired_client_loses_its_grant_and_its_bookings(st):
    """GL23 (e)(f) 의 store 쪽 — 교체는 grant 를 지우고 시작 전 출시 예약을 취소한다(결정 795)."""
    st.add_paired_token(
        "macbook", kind="client", pool=None, pair_id="pair-mac", paired_host="macbook",
        paired_addr="192.0.2.5", now=T0,
    )  # fmt: skip
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    booking = make_job(st, "macbook", auth=grant_auth("macbook"))
    st.add_paired_token(
        "macbook", kind="client", pool=None, pair_id="pair-mac2", paired_host="macbook",
        paired_addr="192.0.2.5", now=T0, replace=True,
    )  # fmt: skip
    assert grants_of(st) == set()
    assert (row_of(st, booking)["state"], row_of(st, booking)["cancelled_by"]) == (
        "cancelled",
        WITHDRAWN,
    )


def test_deleting_a_token_row_deletes_its_grants(st):
    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    assert st.delete_token_row("macbook") is True
    assert grants_of(st) == set()


def test_release_right_follows_the_root_and_the_url(st):
    """§4.2 — admin(브라우저 admin 포함)은 admin, client 는 뿌리의 grant 와 지금 url 해시."""
    st.add_token("boss", admin=True, now=T0)
    st.add_token("macbook", now=T0)
    st.add_token("alice", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    now_hash = url_hash(APP_URL)
    assert st.release_right("boss", repo="app", url_sha256=now_hash).via == "admin"
    right = st.release_right("macbook", repo="app", url_sha256=now_hash)
    assert (right.via, right.holder) == ("grant", "macbook")
    assert st.release_right("macbook", repo="other", url_sha256=url_hash(OTHER_URL)) is None
    assert st.release_right("macbook", repo="app", url_sha256=url_hash("ssh://moved/app")) is None
    assert st.release_right("alice", repo="app", url_sha256=now_hash) is None
    # 브라우저 토큰은 자기 grant 없이 뿌리를 따른다(결정 791)
    parent = st.token_row("macbook")
    st._conn().execute(
        "INSERT INTO server_state (key, value) VALUES (?, ?)",
        (
            LOGIN_PARENT_PREFIX + "macbook-web",
            json.dumps({"name": "macbook", "sha256": parent.sha256}),
        ),
    )
    st.add_token("macbook-web", now=T0)
    right = st.release_right("macbook-web", repo="app", url_sha256=now_hash)
    assert (right.via, right.holder) == ("grant", "macbook")
    st.revoke_release_grant("macbook", "app", T0)
    assert st.release_right("macbook-web", repo="app", url_sha256=now_hash) is None


def test_grant_release_refuses_what_cannot_hold_a_grant(st):
    """결정 795 · 814 — 없는 · 폐기된 · admin · worker · 브라우저 토큰은 거절하고 행이 그대로다."""
    from remote_ci_monitor.store import GrantRefused

    st.add_token("boss", admin=True, now=T0)
    st.add_token("build-01", kind="worker", now=T0)
    st.add_token("old", now=T0)
    st.revoke_token("old", T0)
    st.add_token("macbook", now=T0)
    parent = st.token_row("macbook")
    st._conn().execute(
        "INSERT INTO server_state (key, value) VALUES (?, ?)",
        (
            LOGIN_PARENT_PREFIX + "macbook-web",
            json.dumps({"name": "macbook", "sha256": parent.sha256}),
        ),
    )
    st.add_token("macbook-web", now=T0)
    want = {
        "ghost": "no_token",
        "old": "revoked",
        "boss": "admin",
        "build-01": "worker",
        "macbook-web": "browser",
    }
    for name, reason in want.items():
        with pytest.raises(GrantRefused) as e:
            st.grant_release(name, "app", url_hash(APP_URL), T0)
        assert e.value.reason == reason, name
    with pytest.raises(GrantRefused) as e:
        st.grant_release("macbook-web", "app", url_hash(APP_URL), T0)
    assert e.value.parent == "macbook"
    assert grants_of(st) == set()
    assert st.grant_release("macbook", "app", url_hash(APP_URL), T0) == "granted"
    assert st.grant_release("macbook", "app", url_hash(APP_URL), T0) == "already"
    assert st.grant_release("macbook", "app", url_hash("ssh://moved/app"), T0) == "renewed"
    assert [(g.token_name, g.repo) for g in st.list_release_grants()] == [("macbook", "app")]


def test_add_token_with_grants_is_one_write(st):
    """§4.5 표 — 토큰과 grant 가 쓰기 하나다. 하나라도 실패하면 토큰 행도 없다."""
    from remote_ci_monitor.store import StoreError

    st.add_token("macbook", now=T0, kind="client", grants=[("app", url_hash(APP_URL))])
    assert grants_of(st) == {("macbook", "app")}
    with pytest.raises(ValueError):
        st.add_token("boss", admin=True, now=T0, grants=[("app", url_hash(APP_URL))])
    assert st.token_row("boss") is None

    # grant INSERT 하나가 실패하게 만든다 — 토큰 INSERT 는 그 앞에 이미 지났다
    st._conn().execute(
        "CREATE TRIGGER no_ghost BEFORE INSERT ON token_grants WHEN NEW.repo = 'ghost' "
        "BEGIN SELECT RAISE(ABORT, 'ghost refused'); END"
    )
    with pytest.raises(StoreError):
        st.add_token("macbook2", now=T0, grants=[("app", url_hash(APP_URL)), ("ghost", "x")])
    assert st.token_row("macbook2") is None
    assert grants_of(st) == {("macbook", "app")}


def test_the_sweep_refuses_to_run_outside_a_transaction(st):
    from remote_ci_monitor.store import StoreError

    with pytest.raises(StoreError):
        st._withdraw_release_rights_tx(st._conn(), "macbook", now=T0)


# ── 서버의 출시 문(§4.3 · §4.4 · GL1 ~ GL5 · GL7 ~ GL9 · GL13 · GL14 · GL31 ~ GL33 · GL38) ──


def golive_preset(name: str, repo: str) -> dict:
    return {**preset(name, GOLIVE_INPUTS), "repo": repo}


def repo_with_golive(name: str, url: str, golive: str) -> RepoConfig:
    profile = {**PROFILE, "presets": {**PROFILE["presets"], "golive": golive}}
    return RepoConfig(name=name, url=url, release=parse_release_profile(name, profile))


def open_gate_for(srv: GoliveServer, name: str, monkeypatch) -> None:
    """`ReleaseServer.open_gate` 와 같되 `app` 이 아닌 저장소의 비밀 폴더에 쓴다."""
    from remote_ci_monitor import release_verify
    from remote_ci_monitor.release_verify import VerifyResult
    from test_release_secrets import TOKEN

    for kind, detail in (("github", "login: x"), ("keystore", "1 entry"), ("asc", "app")):
        monkeypatch.setitem(
            release_verify.VERIFIERS, kind, lambda ctx, d=detail: VerifyResult(None, d)
        )
    octet = {"Content-Type": "application/octet-stream"}
    text = {"Content-Type": "text/plain"}
    for secret, data, headers in (
        ("GH_TOKEN", TOKEN.encode(), text),
        ("AuthKey.p8", b"-----KEY-----", octet),
        ("upload-keystore.jks", b"\xfe\xed", octet),
        ("review_information/demo_user.txt", b"demo", text),
        ("review_information/demo_password.txt", b"pw", text),
    ):
        path = f"/api/repos/{name}/secrets/{secret}"
        assert srv.req("PUT", path, token="admin", body=data, headers=headers)[0] == 200
    status, _ = srv.req("POST", f"/api/repos/{name}/verify", token="admin", json_body={})
    assert status == 200
    assert srv.req("GET", f"/api/repos/{name}")[1]["setup"]["complete"] is True


class GrantServer(GoliveServer):
    """`macbook`(app grant) · `boss`(admin) · `build-01`(worker) 토큰이 더 있는 golive 서버."""

    def __init__(self, tmp_path, remote, **overrides):
        super().__init__(tmp_path, remote, **overrides)
        self.url = remote.url
        add = self.store.add_token
        self.tokens["macbook"] = add("macbook", now=NOW, kind="client")
        self.tokens["boss"] = add("boss", now=NOW, kind="admin")
        self.tokens["build-01"] = add("build-01", now=NOW, kind="worker")
        self.store.grant_release("macbook", "app", url_hash(remote.url), NOW)

    def plan_for(self, build: str, doc: dict = GOLIVE_PLAN) -> int:
        return self.golive_plan_job({**doc, "build_name": build})

    def release(self, token: str, **body):
        return self.golive(release_body(**body), token=token)

    def releases(self) -> list:
        return [j for j in golive_jobs(self) if j.inputs.get("mode") == "release"]

    def before_start(self, holder: str) -> list:
        rows = self.store._conn().execute(
            "SELECT id FROM jobs WHERE state IN ('uploading','queued','scheduled') "
            "AND json_extract(release_auth, '$.holder')=? "
            "AND json_extract(release_auth, '$.repo')='app'",
            (holder,),
        )
        return [r[0] for r in rows]


@pytest.fixture
def gl(tmp_path, remote, monkeypatch):
    s = GrantServer(tmp_path, remote)
    try:
        s.open_gate(monkeypatch)
        yield s
    finally:
        s.close()


def keys_deep(value) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in keys_deep(v)}
    if isinstance(value, list):
        return {k for v in value for k in keys_deep(v)}
    return set()


def test_gl1_a_token_without_the_right_gets_403_with_or_without_a_plan(gl):
    """GL1 — 본문이 모두 맞아도 403 `release_grant_required` 이고, plan 이 없어도 409 가 아니다."""
    before = len(golive_jobs(gl))
    status, body = gl.release("alice")
    assert (status, body.get("code")) == (403, "release_grant_required"), body
    assert body["repo"] == "app" and body["token"] == "alice-laptop"
    assert body["error"] == "this token (alice-laptop) cannot go live for app"
    gl.plan_for("1.0.1", BOTH_APPROVED)
    assert code_of(gl.release("alice")) == (403, "release_grant_required")
    assert len(golive_jobs(gl)) == before + 1  # 늘어난 것은 위의 plan 잡 하나다


def test_gl2_a_granted_client_and_an_admin_go_live_the_same_way(gl):
    gl.plan_for("1.0.1")
    status, mine = gl.release("macbook")
    assert status == 202, mine
    assert set(mine) == {"job_id", "joined", "state", "sha", "submission"}
    gl.plan_for("1.0.2")
    status, boss = gl.release("boss", build_name="1.0.2")
    assert status == 202, boss
    assert set(boss) == set(mine)
    _, doc = gl.req("GET", f"/jobs/{mine['job_id']}", token="alice")
    _, bdoc = gl.req("GET", f"/jobs/{boss['job_id']}", token="alice")
    assert doc["requester"]["name"] == "macbook"
    assert doc["requester"]["label"] == "store:macbook"
    assert doc["preset"] == GOLIVE and doc["inputs"]["mode"] == "release"
    assert set(doc) == set(bdoc)
    assert "release_auth" not in keys_deep(doc) | keys_deep(bdoc)  # 결정 820
    auth = json.loads(
        gl.store._conn()
        .execute("SELECT release_auth FROM jobs WHERE id=?", (mine["job_id"],))
        .fetchone()[0]
    )
    assert auth == {
        "repo": "app",
        "url_sha256": url_hash(gl.url),
        "via": "grant",
        "holder": "macbook",
    }


def test_gl3_a_granted_client_books_a_release_like_an_admin(gl):
    shapes = []
    for n, (who, when) in enumerate(
        (
            ("macbook", {"start_in_seconds": 600}),
            ("macbook", {"start_at": "2026-09-17T15:00:00Z"}),
            ("boss", {"start_in_seconds": 600}),
        )
    ):
        build = f"1.0.{n + 1}"
        gl.plan_for(build)
        status, body = gl.release(who, build_name=build, **when)
        assert status == 201, body
        assert body["state"] == "scheduled" and body["submission"]
        want = NOW + timedelta(seconds=600) if "start_in_seconds" in when else None
        if want is not None:
            assert datetime.fromisoformat(body["not_before"].replace("Z", "+00:00")) == want
        else:
            assert body["not_before"].startswith("2026-09-17T15:00:00")
        shapes.append(set(body))
    assert shapes[0] == shapes[1] == shapes[2]


def test_gl4_a_grant_is_for_one_repository_by_its_exact_name(gl, monkeypatch):
    gl.cfg.presets = (
        parse_preset(golive_preset("other-golive", "other")),
        parse_preset(golive_preset("app2-golive", "app2")),
        *gl.cfg.presets,
    )
    gl.cfg.repos = (
        *gl.cfg.repos,
        repo_with_golive("other", gl.url, "other-golive"),
        repo_with_golive("app2", gl.url, "app2-golive"),
    )
    open_gate_for(gl, "other", monkeypatch)
    open_gate_for(gl, "app2", monkeypatch)
    for name in ("other", "app2"):
        status, body = gl.req(
            "POST", f"/api/repos/{name}/release/golive", token="macbook", json_body=release_body()
        )
        assert (status, body.get("code")) == (403, "release_grant_required"), (name, body)
        assert body["repo"] == name
    # 설정에서 `app` 을 `app2` 로 바꾼 뒤(같은 url) — grant 의 이름은 `app` 그대로다
    gl.cfg.repos = tuple(r for r in gl.cfg.repos if r.name != "app")
    status, body = gl.req(
        "POST", "/api/repos/app2/release/golive", token="macbook", json_body=release_body()
    )
    assert (status, body.get("code")) == (403, "release_grant_required"), body
    assert [j for j in gl.store.list_jobs_by_preset(["other-golive", "app2-golive"], 50)] == []
    # plan 은 어느 저장소든 지금처럼 받는다
    status, body = gl.req(
        "POST",
        "/api/repos/other/release/golive",
        token="macbook",
        json_body={"build_name": "1.0.1"},
    )
    assert status == 202, body
    assert gl.store.get_job(body["job_id"]).inputs["mode"] == "plan"


#: 갈래 → (plan 문서, 본문, 명세 GL5 가 적은 `code`)
GL5_CASES = {
    "no_plan": (None, {}, "golive_plan_required"),
    "plan_failed": ("failed", {}, "golive_plan_required"),
    "plan_stale": ({**GOLIVE_PLAN, "measured_at": "2026-09-17T11:00:00Z"}, {}, "golive_plan_stale"),
    "not_approved": (GOLIVE_PLAN, {"platform": "android"}, "golive_plan_blocked"),
    "two_builds": (
        {
            **BOTH_APPROVED,
            "platforms": {
                **BOTH_APPROVED["platforms"],
                "android": {**BOTH_APPROVED["platforms"]["android"], "approved_build": 186},
            },
        },
        {"platform": "both"},
        "build_number_mismatch",
    ),
    "number_differs": (GOLIVE_PLAN, {"confirm_build_number": "999"}, "build_number_mismatch"),
    "auto": (GOLIVE_PLAN, {"confirm_build_number": "auto"}, "build_number_mismatch"),
    "running": (GOLIVE_PLAN, {}, "golive_running"),
}


@pytest.mark.parametrize("case", sorted(GL5_CASES))
def test_gl5_a_granted_client_meets_the_same_409s_as_an_admin(gl, case):
    """GL5 — 갈래마다 명세가 적은 409 `code` 를 글자로 보고, `macbook` 과 `boss` 가 같은 답이다.
    `running` 은 두 답 모두 이미 있는 잡의 번호를 싣는다."""
    doc, body, code = GL5_CASES[case]
    if doc == "failed":
        gl.golive_plan_job(state="failed")
    elif doc is not None:
        gl.golive_plan_job(doc)
    existing = None
    if case == "running":
        status, first = gl.release("boss", start_in_seconds=600)
        assert status == 201, first
        existing = first["job_id"]
    before = len(golive_jobs(gl))
    answers = {}
    for who in ("macbook", "boss"):
        status, out = gl.release(who, **body)
        answers[who] = (status, out.get("code"), out.get("job_id"))
    assert answers["macbook"] == (409, code, existing), answers
    assert answers["boss"] == (409, code, existing), answers
    if existing is not None:
        assert isinstance(existing, int)
    assert len(golive_jobs(gl)) == before


def test_gl7_post_jobs_and_basic_auth_stay_closed(tmp_path, remote, monkeypatch):
    """GL7 — 회귀 잠금(고치기 전에도 초록, 영수증에 넣지 않는다)."""
    import base64

    s = GrantServer(tmp_path, remote, read_auth="basic")
    try:
        # 게이트를 열지 않는다 — 두 거절 모두 게이트보다 앞에서 난다
        s.plan_for("1.0.1")
        inputs = {"build_name": "1.0.1", "confirm_build_number": "185", "mode": "release"}
        for who in ("macbook", "alice", "boss"):
            status, body = s.post_jobs(GOLIVE, inputs, token=who)
            assert (status, body.get("code")) == (409, "release_route_required"), (who, body)
        basic = base64.b64encode(f"macbook:{s.tokens['macbook']}".encode()).decode()
        status, _ = s.req(
            "POST",
            "/api/repos/app/release/golive",
            json_body=release_body(),
            headers={"Authorization": f"Basic {basic}"},
        )
        assert status == 401
        assert s.releases() == []
    finally:
        s.close()


GL8_REQUESTS = [
    ("POST", "/pause", {}),
    ("POST", "/resume", {}),
    ("POST", "/reload", {}),
    ("POST", "/gc", {}),
    ("POST", "/jobs/1/release-hold", {}),
    ("POST", "/jobs/1/priority", {"priority": 9}),
    ("POST", "/api/repos/app/share", {"on": True}),
    ("GET", "/pair", None),
    ("POST", "/pair", {}),
    ("GET", "/pair/nearby", None),
    ("GET", "/api/devices/ssh", None),
    ("POST", "/api/merge", {}),
    ("PUT", "/api/repos/app/secrets/GH_TOKEN", b"x"),
    ("DELETE", "/api/repos/app/secrets/GH_TOKEN", None),
    ("POST", "/api/repos/app/release/versions", {"build_name": "1.0.9"}),
    ("DELETE", "/api/repos/app/release/versions/1", None),
    ("PUT", "/api/repos/app/release/versions/1/listing", {}),
    ("POST", "/api/repos/app/release/review", {"build_name": "1.0.1", "mode": "submit"}),
    ("POST", "/api/repos/app/release/upload", {"build_name": "1.0.1", "mode": "upload"}),
    ("POST", "/api/repos/app/release/start", {}),
    ("POST", "/api/repos/app/release/confirm", {}),
    ("POST", "/api/repos/app/release/abort", {}),
    ("POST", "/api/repos/app/release/retry", {}),
    # golive 아닌 프리셋의 `--machine`(admin 만, 결정 96) · recheck · handover
    (
        "POST",
        "/jobs",
        {
            "preset": "gate-smoke",
            "inputs": {},
            "source": {"mode": "git_ref", "ref": "main"},
            "machine": "@local",
        },
    ),
    ("POST", "/machines/@local/recheck", {}),
    ("GET", "/api/handover/targets", None),
    ("POST", "/api/handover", {"target": "build-01"}),
    ("POST", "/api/handover/start", {}),
]


def gl8_state(gl) -> dict:
    """GL8 「확인할 결과」의 상태 — DB 전체(큐 · 잡 · 홀드 · 우선순위 · 초안 행 · 일시정지 표지 ·
    토큰 · grant), 설정 객체, 비밀 폴더와 데이터 폴더의 파일(DB 파일 제외)."""

    def files(root: Path) -> dict[str, bytes]:
        if not root.is_dir():
            return {}
        return {
            str(p.relative_to(root)): p.read_bytes()
            for p in sorted(root.rglob("*"))
            if p.is_file() and not p.name.startswith("rcm.sqlite3")
        }

    conn = gl.store._conn()
    return {
        "db": list(conn.iterdump()),
        "paused": gl.store.get_paused(),
        "queued": conn.execute("SELECT count(*) FROM jobs WHERE state='queued'").fetchone()[0],
        "config": id(gl.app.config),
        "repos": gl.app.config.repos,
        "presets": gl.app.config.presets,
        "secrets": files(gl.cfg.path.parent),
        "data": files(gl.cfg.data_dir),
    }


def test_gl8_a_grant_opens_nothing_but_the_go_live(gl):
    """GL8 — grant 를 가진 `macbook` 은 admin 만 하는 일에서 `alice` 와 같은 답을 받고, 요청 묶음
    전후로 상태가 그대로다. 회귀 잠금이다(고치기 전에도 초록, 영수증에 넣지 않는다)."""
    gl.plan_for("1.0.1")
    jid = gl.release("boss")[1]["job_id"]
    # 지우기 · 목록 쓰기가 겨눌 초안 행 — 요청 뒤에도 그대로여야 한다
    draft = gl.store.create_version(
        repo="app",
        ios_version="1.0.9",
        android_version=None,
        state="editing",
        created_by="boss",
        now=NOW,
        expires_at=NOW + timedelta(days=30),
    )
    extra = [
        ("DELETE", f"/api/repos/app/release/versions/{draft}", None),
        ("PUT", f"/api/repos/app/release/versions/{draft}/listing", {}),
        ("POST", f"/jobs/{jid}/priority", {"priority": 9}),
        ("POST", f"/jobs/{jid}/release-hold", {}),
        (
            "POST",
            "/jobs",
            {
                "preset": GOLIVE,
                "inputs": {"build_name": "1.0.1"},
                "source": {"mode": "git_ref", "ref": "main"},
                "priority": "high",
            },
        ),
    ]
    before = gl8_state(gl)
    assert before["queued"] == 1 and before["paused"] is None  # 큐에 boss 의 출시 잡 하나
    assert any(name.startswith("secrets/app/") for name in before["secrets"])  # 게이트의 비밀
    assert any('INSERT INTO "versions"' in line for line in before["db"])  # 초안 행
    for method, path, body in [*GL8_REQUESTS, *extra]:
        answers = {}
        for who in ("macbook", "alice"):
            kw = {"json_body": body} if isinstance(body, dict) else {}
            if isinstance(body, bytes):
                kw = {"body": body, "headers": {"Content-Type": "text/plain"}}
            status, out = gl.req(method, path, token=who, **kw)
            out = out if isinstance(out, dict) else {}
            answers[who] = (status, out.get("error"), out.get("code"))
        assert answers["macbook"] == answers["alice"], (method, path, answers)
        assert answers["macbook"][0] == 403, (method, path, answers)
    after = gl8_state(gl)
    for key in before:
        assert after[key] == before[key], key
    assert len(gl.releases()) == 1


def test_gl9_worker_and_revoked_tokens_cannot_go_live(gl):
    """GL9 — 회귀 잠금(고치기 전에도 초록, 영수증에 넣지 않는다)."""
    gl.plan_for("1.0.1")
    status, body = gl.release("build-01")
    assert (status, body["error"]) == (403, "worker tokens cannot use the client API")
    gl.store.revoke_token("macbook", NOW)
    assert gl.release("macbook")[0] == 401
    assert gl.releases() == []


def test_gl13_a_grant_withdrawn_between_the_gate_and_the_insert_leaves_no_job(gl, monkeypatch):
    """GL13 앞 순서 — 문을 지난 직후 · 잡 삽입 직전에 다른 Store 연결의 거두기가 커밋된다."""
    gl.plan_for("1.0.1")
    other = Store(gl.cfg.data_dir / "rcm.sqlite3")
    real = Store.create_job_with_submission

    def late(self, **kwargs):
        if kwargs.get("release_auth") is not None:
            other.revoke_release_grant("macbook", "app", NOW)
        return real(self, **kwargs)

    monkeypatch.setattr(Store, "create_job_with_submission", late)
    try:
        status, body = gl.release("macbook")
    finally:
        other.close()
    assert (status, body.get("code")) == (403, "release_grant_required"), body
    assert body["error"] == "this token (macbook) cannot go live for app"
    assert gl.releases() == []
    assert gl.before_start("macbook") == []


def test_gl13_a_grant_withdrawn_after_the_insert_cancels_the_job(gl):
    """GL13 뒤 순서 — 삽입이 커밋된 뒤의 거두기는 그 잡을 취소한다."""
    gl.plan_for("1.0.1")
    status, body = gl.release("macbook", start_in_seconds=600)
    assert status == 201, body
    other = Store(gl.cfg.data_dir / "rcm.sqlite3")
    try:
        done = other.revoke_release_grant("macbook", "app", NOW)
    finally:
        other.close()
    assert done.cancelled == (body["job_id"],)
    job = gl.store.get_job(body["job_id"])
    assert job.state == "cancelled"
    assert gl.before_start("macbook") == []


def test_gl14_a_browser_token_follows_its_parents_grant(gl):
    parent_sha = gl.store.token_row("macbook").sha256
    secret, name = gl.store.add_browser_token(
        "macbook-web", "client", None, "macbook", NOW, parent_sha=parent_sha
    )
    gl.tokens["macbook-web"] = secret
    gl.plan_for("1.0.1")
    status, body = gl.release("macbook-web")
    assert status == 202, body
    grants = gl.store._conn().execute("SELECT token_name FROM token_grants").fetchall()
    assert [r[0] for r in grants] == ["macbook"]
    gl.store.revoke_release_grant("macbook", "app", NOW)
    assert code_of(gl.release("macbook-web")) == (403, "release_grant_required")
    assert gl.req("GET", "/api/whoami", token="macbook-web")[0] == 200


def test_gl32_a_grant_for_an_old_url_does_not_open_the_gate(gl):
    """GL32 — grant 뒤에 설정의 url 이 바뀌면(reload) 그 grant 로는 출시하지 못한다(결정 796)."""
    gl.plan_for("1.0.1")
    moved = repo_with_golive("app", gl.url + ".moved", GOLIVE)
    gl.cfg.repos = (moved,)
    assert code_of(gl.release("macbook")) == (403, "release_grant_required")
    assert gl.releases() == []


def test_gl33_a_golive_role_of_another_repository_is_409_for_everyone(gl):
    """GL33(출시 갈래) — 역할 프리셋이 다른 저장소의 것이면 admin 도 409 `role_not_configured`."""
    gl.cfg.presets = (parse_preset(golive_preset("other-golive", "other")), *gl.cfg.presets)
    gl.cfg.repos = (repo_with_golive("app", gl.url, "other-golive"),)
    for who in ("boss", "macbook"):
        status, body = gl.release(who)
        assert (status, body.get("code"), body.get("role")) == (
            409,
            "role_not_configured",
            "golive",
        ), (who, body)
    assert gl.store.list_jobs_by_preset(["other-golive"], 50) == []


def test_gl38_a_granted_client_and_an_admin_racing_make_one_job(gl):
    import threading

    gl.plan_for("1.0.1")
    barrier = threading.Barrier(2)
    results: list = []
    lock = threading.Lock()

    def send(who: str) -> None:
        barrier.wait()
        resp = gl.release(who)
        with lock:
            results.append(code_of(resp))

    threads = [threading.Thread(target=send, args=(who,)) for who in ("macbook", "boss")]
    for t in threads:
        t.start()
    for t in threads:
        t.join(30)
    assert sorted(results) == [(202, None), (409, "golive_running")], results
    assert len(gl.releases()) == 1


# ── 75 뒤의 다음 시도(§4.4 · 결정 810 · 816 · 818 · GL31 · GL35 (d)) ──────────────────


def retry_job(s: Store, auth: dict, requester: str) -> int:
    """권한 출처를 단 golive 출시 잡 하나를 `running` 으로 둔다(반복 정책 75 · 최대 3번)."""
    from remote_ci_monitor.core.model import Requester, RetryPolicy, Source

    src = Source(mode="git_ref", repo="app", ref="main", sha="ab" * 20, base_sha="ab" * 20)
    job = s.create_job(
        preset="release-golive",
        inputs=golive_inputs(),
        key="release-golive",
        concurrency_group=None,
        source=src,
        requester=Requester(name=requester, label=f"store:{requester}"),
        timeout_seconds=600,
        join_key=None,
        now=T0,
        state="queued",
        retry=RetryPolicy(on_exit=75, interval_seconds=60, max_attempts=3),
    )
    s._conn().execute(
        "UPDATE jobs SET state='running', started_at=?, lane=1, release_auth=? WHERE id=?",
        (T0.timestamp(), json.dumps(auth), job.id),
    )
    return job.id


def finish_75(s: Store, job_id: int) -> bool:
    return s.finish(job_id, "retried", now=T0 + timedelta(minutes=5), exit_code=75)


def assert_closed_by_withdrawal(s: Store, job_id: int) -> None:
    row = row_of(s, job_id)
    assert (row["state"], row["cancelled_by"]) == ("cancelled", WITHDRAWN), tuple(row)
    assert (row["summary_code"], row["exit_code"]) == ("release_right_withdrawn", 75)
    assert row["summary"] == (
        "exit 75 on attempt 1 of 3; no retry: the release right was withdrawn"
    )
    nxt = s._conn().execute("SELECT count(*) FROM jobs WHERE retry_of=?", (job_id,)).fetchone()
    assert nxt[0] == 0


def test_gl31_a_a_withdrawn_grant_ends_a_local_75_without_a_next_attempt(st, tmp_path, monkeypatch):
    """GL31 (a) — 로컬 레인. 다음 시도가 없고 보존은 `cancelled` 잡의 규칙이며 묶음이 없다."""
    from remote_ci_monitor import worker as worker_mod
    from remote_ci_monitor.config import ServerConfig
    from remote_ci_monitor.runner import RunResult

    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    jid = retry_job(st, grant_auth("macbook"), "macbook")
    st.revoke_release_grant("macbook", "app", T0)
    assert row_of(st, jid)["state"] == "running"  # 도는 잡은 거두기가 건드리지 않는다

    cfg = ServerConfig()
    cfg.server.data_dir = str(tmp_path / "data")
    cfg.presets = (
        parse_preset(
            {
                **golive_preset("release-golive", "app"),
                "retry": {"on_exit": 75, "interval_seconds": 60, "max_attempts": 3},
                "artifacts": ["out/*"],
            }
        ),
    )
    w = worker_mod.Worker(1, st, cfg, now_fn=lambda: T0 + timedelta(minutes=5))
    _, workspace, _ = w._paths(st.get_job(jid))

    def fake_run(spec, observer, **kw):
        spec.workspace.mkdir(parents=True, exist_ok=True)
        (spec.workspace / "out").mkdir()
        (spec.workspace / "out" / "result.txt").write_text("x")
        return RunResult(rc=75, started=T0, finished=T0 + timedelta(minutes=5))

    monkeypatch.setattr(worker_mod, "run_job", fake_run)
    w.execute(st.get_job(jid))
    assert_closed_by_withdrawal(st, jid)
    assert workspace.is_dir()  # `cancelled` 잡의 규칙(keep_workspace_on_failure 기본 참)
    assert st.get_bundle(jid) is None  # 결정 828 — 그 시도의 묶음은 없다


def test_gl31_c_a_changed_url_does_not_stop_the_next_attempt(st):
    """GL31 (c) — grant 는 그대로이고 url 만 바뀌었다. 재시도는 url 을 보지 않는다(결정 818)."""
    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    jid = retry_job(st, grant_auth("macbook"), "macbook")
    assert st.grant_release("macbook", "app", url_hash("ssh://moved/app"), T0) == "renewed"
    assert finish_75(st, jid) is True
    row = row_of(st, jid)
    assert row["state"] == "retried"
    (nxt,) = st._conn().execute("SELECT id FROM jobs WHERE retry_of=?", (jid,)).fetchone()
    assert row_of(st, nxt)["state"] == "scheduled"
    assert json.loads(row_of(st, nxt)["release_auth"]) == grant_auth("macbook")


def test_gl31_d_a_revoked_admin_ends_its_75_without_a_next_attempt(st):
    st.add_token("boss", admin=True, now=T0)
    jid = retry_job(st, grant_auth("boss", via="admin"), "boss")
    st.revoke_token("boss", T0)
    assert finish_75(st, jid) is True
    assert_closed_by_withdrawal(st, jid)


def test_gl31_e_a_replaced_paired_client_ends_its_75_without_a_next_attempt(st):
    st.add_paired_token(
        "macbook", kind="client", pool=None, pair_id="pair-mac", paired_host="macbook",
        paired_addr="192.0.2.5", now=T0,
    )  # fmt: skip
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    jid = retry_job(st, grant_auth("macbook"), "macbook")
    st.add_paired_token(
        "macbook", kind="client", pool=None, pair_id="pair-mac2", paired_host="macbook",
        paired_addr="192.0.2.5", now=T0, replace=True,
    )  # fmt: skip
    assert finish_75(st, jid) is True
    assert_closed_by_withdrawal(st, jid)


def test_gl31_a_job_without_a_release_auth_retries_as_before(st):
    """NULL 은 판정하지 않는다 — 출시가 아닌 잡 · `POST /jobs` 로 건 잡의 반복은 지금과 같다."""
    jid = retry_job(st, grant_auth("ghost"), "alice")
    st._conn().execute("UPDATE jobs SET release_auth=NULL WHERE id=?", (jid,))
    assert finish_75(st, jid) is True
    assert row_of(st, jid)["state"] == "retried"


def test_gl35_a_running_old_job_of_a_revoked_admin_has_no_next_attempt(tmp_path):
    """GL35 (d) — 채우기가 holder 로 적은 폐기된 `old3` 의 도는 잡은 75 뒤에 다음 시도가 없다."""
    path = tmp_path / "rcm.sqlite3"
    ids = gl35_db(path)
    s = Store(path)
    try:
        s._conn().execute(
            "UPDATE jobs SET chain_id=id, retry_on_exit=75, retry_interval_seconds=60, "
            "retry_max_attempts=3, attempt=1 WHERE id=?",
            (ids["d"],),
        )
        assert finish_75(s, ids["d"]) is True
        assert_closed_by_withdrawal(s, ids["d"])
    finally:
        s.close()


def test_gl31_b_a_remote_75_after_a_withdrawn_grant_answers_cancelled(tmp_path):
    """GL31 (b) — 원격 워커의 finish 답은 키 둘(`job_id` · `state`)이고 `state` 가 `cancelled`."""
    from remote_ci_monitor.core.model import Requester, RetryPolicy, Source
    from test_server import sh
    from test_worker_api import GIT_SHA, WorkerServer

    s = WorkerServer(tmp_path)
    try:
        retry = {"on_exit": 75, "interval_seconds": 60, "max_attempts": 3}
        s.cfg.presets = (
            *s.cfg.presets,
            parse_preset(
                sh("golive", "exit 75", source_modes=["git_ref"], repo="app", retry=retry)
            ),
        )
        s.store.add_token("macbook", now=T0)
        s.store.grant_release("macbook", "app", url_hash(APP_URL), T0)
        src = Source(mode="git_ref", repo="app", ref="main", sha=GIT_SHA, base_sha=GIT_SHA)
        job = s.store.create_job(
            preset="golive",
            inputs={},
            key="golive",
            concurrency_group=None,
            source=src,
            requester=Requester(name="macbook", label="store:macbook"),
            timeout_seconds=600,
            join_key=None,
            now=s.app.now_fn(),
            state="queued",
            retry=RetryPolicy(on_exit=75, interval_seconds=60, max_attempts=3),
        )
        s.store._conn().execute(
            "UPDATE jobs SET release_auth=? WHERE id=?", (json.dumps(grant_auth("macbook")), job.id)
        )
        s.registered("build-02")
        assert s.claimed("build-02") == job.id
        s.store.revoke_release_grant("macbook", "app", T0)
        status, body = s.finish("build-02", job.id, "failed", exit_code=75)
        assert status == 200, body
        assert body == {"job_id": job.id, "state": "cancelled"}
        assert_closed_by_withdrawal(s.store, job.id)
    finally:
        s.close()


# ── 미리 알기 · 우편함(§4.5 · §4.7 · GL15 · GL30 · GL33 · 결정 799 ~ 802 · 806 · 821 · 829) ──


def whoami(srv, token: str) -> dict:
    status, body = srv.req("GET", "/api/whoami", token=token)
    assert status == 200, body
    return body


def test_gl15_whoami_names_the_repositories_each_token_can_go_live_for(gl, monkeypatch):
    gl.cfg.presets = (parse_preset(golive_preset("other-golive", "other")), *gl.cfg.presets)
    gl.cfg.repos = (*gl.cfg.repos, repo_with_golive("other", gl.url, "other-golive"))
    gl.tokens["macbook2"] = gl.store.add_token("macbook2", now=NOW, kind="client")
    gl.store.grant_release("macbook2", "ghost", url_hash(gl.url), NOW)
    parent_sha = gl.store.token_row("boss").sha256
    secret, _ = gl.store.add_browser_token(
        "boss-web", "admin", None, "boss", NOW, parent_sha=parent_sha
    )
    gl.tokens["boss-web"] = secret
    want = {
        "macbook": ("macbook", False, "client", ["app"]),
        "alice": ("alice-laptop", False, "client", []),
        "boss": ("boss", True, "admin", ["app", "other"]),
        "build-01": ("build-01", False, "worker", []),
        "macbook2": ("macbook2", False, "client", []),
        "boss-web": ("boss-web", True, "admin", ["app", "other"]),
    }
    for token, (name, admin, kind, release) in want.items():
        doc = whoami(gl, token)
        assert doc == {"name": name, "admin": admin, "kind": kind, "release": release}, token
    # (g) `app` 의 golive 역할이 `other` 의 프리셋을 가리키면 admin 에게도 `app` 이 없다
    gl.cfg.repos = (
        repo_with_golive("app", gl.url, "other-golive"),
        repo_with_golive("other", gl.url, "other-golive"),
    )
    assert whoami(gl, "boss")["release"] == ["other"]
    assert whoami(gl, "macbook")["release"] == []

    def boom(*a, **k):
        raise RuntimeError("list_tokens must not be read")

    monkeypatch.setattr(Store, "list_tokens", boom)
    assert whoami(gl, "macbook")["release"] == []


def test_gl33_the_plan_answer_says_whether_this_token_can_go_live(gl):
    """GL33(plan 갈래) — `can_release` 와 `can_release_why` 가 문과 같은 판정을 옮긴다."""
    answers = {}
    for who in ("alice", "macbook", "boss"):
        status, body = gl.golive({"build_name": "1.0.1"}, token=who)
        assert status == 202, body
        answers[who] = (body["can_release"], body["can_release_why"])
        assert {"job_id", "joined", "state", "sha", "submission"} <= set(body)
    assert answers == {
        "alice": (False, "release_grant_required"),
        "macbook": (True, None),
        "boss": (True, None),
    }
    gl.cfg.presets = (parse_preset(golive_preset("other-golive", "other")), *gl.cfg.presets)
    gl.cfg.repos = (
        repo_with_golive("app", gl.url, "other-golive"),
        repo_with_golive("other", gl.url, "other-golive"),
    )
    for who in ("boss", "macbook"):
        status, body = gl.golive({"build_name": "1.0.2"}, token=who)
        assert status == 202, body
        assert (body["can_release"], body["can_release_why"]) == (False, "role_not_configured")


def test_the_mailbox_drain_announces_jobs_closed_outside_the_server_once(gl):
    """결정 806 — 다른 프로세스의 거두기가 닫은 잡을 janitor 의 한 바퀴가 알리고 행을 지운다.
    실제 루프와 알림 훅은 PR B 의 e2e 행이 본다. 여기는 그 메서드를 직접 부른다."""
    gl.plan_for("1.0.1")
    status, body = gl.release("macbook", start_in_seconds=600)
    assert status == 201, body
    events: list = []
    gl.app.publish = lambda kind, payload: events.append((kind, payload))
    other = Store(gl.cfg.data_dir / "rcm.sqlite3")
    try:
        other.revoke_release_grant("macbook", "app", NOW)
    finally:
        other.close()
    assert mailbox(gl.store) == {box(body["job_id"])}
    assert gl.app._drain_closed_by_cli() == [body["job_id"]]
    finished = [p for k, p in events if k == "job_finished"]
    assert finished == [{"job_id": body["job_id"], "state": "cancelled", "exit_code": None}]
    assert mailbox(gl.store) == set()
    assert gl.app._drain_closed_by_cli() == []  # 한 번만 알린다


def test_gl30_pairing_and_browser_tokens_make_no_grant_rows(gl):
    """GL30 — 회귀 잠금(grant 행 0 개라는 단언 말고는 고치기 전에도 초록, 영수증 밖)."""
    from remote_ci_monitor.client import Client

    gl.store.add_paired_token(
        "laptop", kind="client", pool=None, pair_id="pair-lap", paired_host="laptop",
        paired_addr="192.0.2.7", now=NOW,
    )  # fmt: skip
    gl.store.add_paired_token(
        "laptop", kind="client", pool=None, pair_id="pair-lap2", paired_host="laptop",
        paired_addr="192.0.2.7", now=NOW, replace=True,
    )  # fmt: skip
    kinds = {}
    for parent in ("boss", "alice-laptop"):
        sha = gl.store.token_row(parent).sha256
        kind = "admin" if gl.store.token_row(parent).admin else "client"
        _, name = gl.store.add_browser_token(
            f"{parent}-web", kind, None, parent, NOW, parent_sha=sha
        )
        kinds[parent] = gl.store.token_row(name).kind
    assert kinds == {"boss": "admin", "alice-laptop": "client"}
    rows = gl.store._conn().execute("SELECT token_name FROM token_grants ORDER BY 1").fetchall()
    assert [r[0] for r in rows] == ["macbook"]  # 픽스처가 준 것 하나뿐이다
    # Python 원격 워커가 기동할 때 읽는 whoami — `release` 가 들어도 이름을 읽는다
    me = Client(f"http://127.0.0.1:{gl.port}", gl.tokens["build-01"]).whoami()
    assert me["name"] == "build-01" and me["release"] == []


# ── 변이(GL29 · docs/m19-workplan.md §7 「더할 변이」의 A 행) ────────────────────────────


GL29_MUTANTS = {
    "m19-golive-release-without-right": "src/remote_ci_monitor/server.py",
    "m19-grant-any-repo": "src/remote_ci_monitor/store.py",
    "m19-create-skips-right-recheck": "src/remote_ci_monitor/store.py",
    "m19-withdraw-ignores-holder": "src/remote_ci_monitor/store.py",
    "m19-retry-ignores-right": "src/remote_ci_monitor/store.py",
    "m19-grant-ignores-url": "src/remote_ci_monitor/store.py",
    "m19-migration-skips-backfill": "src/remote_ci_monitor/store.py",
    "m5s-golive-release-without-admin": "src/remote_ci_monitor/server.py",
    "pair-replace-two-statements": "src/remote_ci_monitor/store.py",
}


def test_gl29_each_pr_a_mutant_has_one_anchor_and_a_killing_test_that_exists():
    """GL29 — 아홉 변이가 `scripts/mutcheck.py` 에 있고, 앵커가 대상 파일에 한 번 있으며, 죽이는
    시험이 실제로 있는 함수다. 변이가 정말 빨강을 내는지는 `scripts/mutcheck.py --only <이름>` 이
    본다(`rcm-ci` 의 변이 단계)."""
    import ast
    import importlib.util
    import sys

    root = Path(__file__).resolve().parents[1]
    spec = importlib.util.spec_from_file_location("mutcheck_m19", root / "scripts" / "mutcheck.py")
    assert spec is not None and spec.loader is not None
    module = importlib.util.module_from_spec(spec)
    sys.modules[spec.name] = module
    spec.loader.exec_module(module)
    by_name = {m.name: m for m in module.MUTANTS}
    for name, path in GL29_MUTANTS.items():
        mutant = by_name[name]
        assert mutant.path == path, name
        assert (root / path).read_text().count(mutant.old) == 1, name
        assert mutant.tests, name
        for target in mutant.tests:
            file, _, func = target.partition("::")
            tree = ast.parse((root / file).read_text())
            names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
            assert func in names, (name, target)
    m19 = {n for n in by_name if n.startswith("m19-")}
    assert m19 >= {n for n in GL29_MUTANTS if n.startswith("m19-")}
