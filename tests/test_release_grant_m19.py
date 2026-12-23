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

from remote_ci_monitor.client import exit_code_for
from remote_ci_monitor.config import RepoConfig, parse_preset, parse_release_profile
from remote_ci_monitor.store import (
    DB_VERSION,
    LOGIN_PARENT_DEPTH,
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


#: `token_grants` 표를 만든 문장 그대로(GL20)
GRANTS_DDL = "SELECT sql FROM sqlite_master WHERE type='table' AND name='token_grants'"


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
        upgraded_sql = s._conn().execute(GRANTS_DDL).fetchone()[0]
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
        made_sql = fresh._conn().execute(GRANTS_DDL).fetchone()[0]
    finally:
        fresh.close()
    # 열의 자리(cid)는 표마다 다를 수 있어 이름 · 형 · NOT NULL · 기본값 · PK 만 견준다
    assert [r[1:] for r in made["grants"]] == [r[1:] for r in upgraded["grants"]]
    assert [r[1:] for r in made["auth"]] == [r[1:] for r in upgraded["auth"]] != []
    # P3 2라운드 — 새 DB 와 올린 DB 가 같은 문장 하나로 표를 만든다(`_SHELF_ITEMS_SQL` 선례).
    # `sqlite_master` 의 글자까지 같아야 두 DB 가 같다
    assert made_sql == upgraded_sql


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


def test_gl46_revoking_a_grant_leaves_the_same_holders_admin_booked_job(st):
    """GL46 의 `via` 거르기(P3 2라운드) — 한 holder 가 admin 출처 잡과 grant 출처 잡을 함께 가져도
    grant 를 거두면 grant 출처 잡만 닫는다. admin 출처 잡은 그 토큰의 폐기가 닫는다(결정 794)."""
    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    by_grant = make_job(st, "macbook", auth=grant_auth("macbook"))
    by_admin = make_job(st, "macbook", auth=grant_auth("macbook", via="admin"), build_name="1.0.2")

    done = st.revoke_release_grant("macbook", "app", T0)

    assert done.cancelled == (by_grant,) and done.running == ()
    assert (row_of(st, by_admin)["state"], row_of(st, by_admin)["cancelled_by"]) == (
        "scheduled",
        None,
    )
    assert mailbox(st) == {box(by_grant)}


def browser_of(s: Store, root: str, name: str) -> str:
    """`root` 에서 나온 브라우저 토큰 `name` 을 만든다(로그인 표가 부르는 `add_browser_token`)."""
    kind = s.token_row(root).kind
    _secret, made = s.add_browser_token(
        name, kind, None, root, T0, parent_sha=s.token_row(root).sha256
    )
    assert made == name
    return made


@pytest.mark.parametrize(
    ("root", "via"), [("macbook", "grant"), ("boss", "admin")], ids=["client", "admin"]
)
def test_revoking_a_browser_token_cancels_the_bookings_it_made_itself(st, root, via):
    """batch-4 §3.1 (a)(b)(c) · 결정 794 — 브라우저 토큰 하나를 폐기하면 **그 토큰이 건** 시작 전
    출시 잡을 취소한다. `release_auth.holder` 는 뿌리라서 holder 만 보면 아무것도 닫히지 않는다.
    뿌리가 직접 건 잡과 형제 브라우저 토큰이 건 잡은 그대로다(권한은 뿌리에 살아 있다). 그 토큰이
    건 도는 잡은 두고 `running` 으로 알린다. 뒤이어 뿌리를 폐기하면 남은 것이 닫힌다."""
    st.add_token(root, admin=root == "boss", now=T0)
    if via == "grant":
        st.grant_release(root, "app", url_hash(APP_URL), T0)
    web = browser_of(st, root, f"{root}-web")
    sibling = browser_of(st, root, f"{root}-web2")
    auth = grant_auth(root, via=via)
    mine = make_job(st, web, auth=auth, build_name="1.0.1")
    running = make_job(st, web, auth=auth, state="running", build_name="1.0.2")
    by_root = make_job(st, root, auth=auth, build_name="1.0.3")
    by_sibling = make_job(st, sibling, auth=auth, build_name="1.0.4")

    done = st.revoke_token_report(web, T0)

    assert (done.cancelled, done.running) == ((mine,), (running,))
    row = row_of(st, mine)
    assert (row["state"], row["cancelled_by"], row["summary_code"]) == (
        "cancelled",
        WITHDRAWN,
        "cancelled_before_start",
    )
    assert row_of(st, running)["state"] == "running"
    assert row_of(st, running)["cancel_requested_at"] is None
    for jid in (by_root, by_sibling):
        assert (row_of(st, jid)["state"], row_of(st, jid)["cancelled_by"]) == ("scheduled", None)
    assert mailbox(st) == {box(mine)}
    assert grants_of(st) == ({(root, "app")} if via == "grant" else set())

    after = st.revoke_token_report(root, T0)  # 결정 794 — 뿌리의 폐기는 후손이 건 것까지 닫는다
    assert (after.cancelled, after.running) == ((by_root, by_sibling), (running,))


def test_removing_a_browser_device_cancels_the_bookings_it_made_itself(st):
    """batch-4 §3.1 (d) — 기기 목록에 나오는 client 브라우저 토큰을 기기 삭제로 폐기하는 길도
    그 토큰이 건 시작 전 출시 잡을 같은 커밋에서 취소한다. 뿌리의 예약은 그대로다."""
    from remote_ci_monitor.core import devices as device_rules

    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    web = browser_of(st, "macbook", "macbook-web")
    mine = make_job(st, web, auth=grant_auth("macbook"), build_name="1.0.1")
    by_root = make_job(st, "macbook", auth=grant_auth("macbook"), build_name="1.0.2")
    token = st.token_row(web)
    step = st.begin_device_removal(
        web,
        connected_at=device_rules.connected_at_text(token.created_at),
        shown=(),
        by="boss",
        now=T0,
        grace_seconds=5,
    )
    assert step.outcome == "revoked", step
    assert (row_of(st, mine)["state"], row_of(st, mine)["cancelled_by"]) == (
        "cancelled",
        WITHDRAWN,
    )
    assert row_of(st, by_root)["state"] == "scheduled"
    assert mailbox(st) == {box(mine)}
    assert grants_of(st) == {("macbook", "app")}


@pytest.mark.parametrize(
    ("root", "via"), [("macbook", "grant"), ("boss", "admin")], ids=["client", "admin"]
)
def test_revoking_a_middle_browser_token_cancels_what_its_descendants_booked(st, root, via):
    """batch-5 §4.1 · 결정 794 「그 토큰(과 브라우저 후손)」 — 뿌리 → `web1` → `web2` 사슬에서
    가운데 `web1` 만 폐기하면 `web1` 과 그 후손 `web2` 가 건 시작 전 출시 잡을 닫는다. `web2` 의
    잡은 요청자가 `web2`, holder 가 뿌리라서 「요청자 == 폐기하는 토큰」 만 보면 남는다. 뿌리가
    직접 건 잡과 형제 `web1b` 가 건 잡은 그대로이고, `web2` 의 도는 잡은 `running` 으로 알린다."""
    st.add_token(root, admin=root == "boss", now=T0)
    if via == "grant":
        st.grant_release(root, "app", url_hash(APP_URL), T0)
    web1 = browser_of(st, root, f"{root}-web1")
    web2 = browser_of(st, web1, f"{root}-web2")
    sibling = browser_of(st, root, f"{root}-web1b")
    auth = grant_auth(root, via=via)
    by_web1 = make_job(st, web1, auth=auth, build_name="1.0.1")
    by_web2 = make_job(st, web2, auth=auth, build_name="1.0.2")
    running = make_job(st, web2, auth=auth, state="running", build_name="1.0.3")
    by_root = make_job(st, root, auth=auth, build_name="1.0.4")
    by_sibling = make_job(st, sibling, auth=auth, build_name="1.0.5")

    done = st.revoke_token_report(web1, T0)

    assert (done.cancelled, done.running) == ((by_web1, by_web2), (running,))
    for jid in (by_web1, by_web2):
        assert (row_of(st, jid)["state"], row_of(st, jid)["cancelled_by"]) == (
            "cancelled",
            WITHDRAWN,
        )
    assert row_of(st, running)["state"] == "running"
    for jid in (by_root, by_sibling):
        assert (row_of(st, jid)["state"], row_of(st, jid)["cancelled_by"]) == ("scheduled", None)
    assert mailbox(st) == {box(by_web1), box(by_web2)}
    assert grants_of(st) == ({(root, "app")} if via == "grant" else set())


def test_revoking_a_browser_token_follows_an_already_revoked_middle_token(st):
    """batch-5 §4.1 — 사슬 가운데에 이미 폐기된 토큰이 끼어 있어도 따라간다. `web2` 가 먼저
    폐기된 뒤 `web1` 을 폐기하면 `web2` 아래 `web3` 이 건 예약도 닫힌다(`web1` 의 후손이다)."""
    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    web1 = browser_of(st, "macbook", "macbook-web1")
    web2 = browser_of(st, web1, "macbook-web2")
    web3 = browser_of(st, web2, "macbook-web3")
    assert st.revoke_token(web2, T0) is True
    by_web3 = make_job(st, web3, auth=grant_auth("macbook"), build_name="1.0.1")
    by_root = make_job(st, "macbook", auth=grant_auth("macbook"), build_name="1.0.2")

    done = st.revoke_token_report(web1, T0)

    assert (done.cancelled, done.running) == ((by_web3,), ())
    assert row_of(st, by_root)["state"] == "scheduled"


def test_a_token_revoke_closes_a_booking_whose_login_chain_cannot_be_followed(st):
    """batch-5 §4.1 — 사슬을 따라가다 끊기면(표시를 읽을 수 없다) 판 28 채우기와 같은 닫힌 쪽이다:
    뿌리를 정하지 못한 시작 전 출시 잡은 토큰 하나를 폐기하는 훑기에서 닫힌다. grant 하나를
    거두는 훑기(GL46)는 남의 그 잡을 보지 않는다."""
    st.add_token("macbook", now=T0)
    st.add_token("alice", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    st.grant_release("alice", "app", url_hash(APP_URL), T0)
    web = browser_of(st, "macbook", "macbook-web")
    broken = make_job(st, web, auth=grant_auth("macbook"), build_name="1.0.1")
    st._conn().execute(
        "UPDATE server_state SET value='{not json' WHERE key=?", (LOGIN_PARENT_PREFIX + web,)
    )

    withdrawn = st.revoke_release_grant("alice", "app", T0)
    assert withdrawn.cancelled == ()  # GL46 의 범위는 넓어지지 않는다
    assert row_of(st, broken)["state"] == "scheduled"

    done = st.revoke_token_report("alice", T0)
    assert (done.cancelled, done.running) == ((broken,), ())


def break_the_chain(s: Store, case: str) -> str:
    """`_requested_under_tx` 의 닫힌 갈래 하나를 만든다 — 그 갈래에 든 요청 토큰 이름을 돌려준다."""
    if case == "requester_row_missing":
        return "ghost"
    web = browser_of(s, "macbook", "macbook-web")
    if case == "parent_row_missing":
        s._conn().execute(
            "UPDATE server_state SET value=? WHERE key=?",
            (json.dumps({"name": "ghost", "sha256": sha("ghost")}), LOGIN_PARENT_PREFIX + web),
        )
        return web
    if case == "too_deep":
        current = web
        for n in range(2, LOGIN_PARENT_DEPTH + 2):  # 뿌리 아래 브라우저가 깊이 + 1 개
            current = browser_of(s, current, f"macbook-web{n}")
        return current
    assert case == "cycle"
    loop = browser_of(s, web, "macbook-loop")
    s._conn().execute(
        "UPDATE server_state SET value=? WHERE key=?",
        (json.dumps({"name": loop, "sha256": s.token_row(loop).sha256}), LOGIN_PARENT_PREFIX + web),
    )
    return web


@pytest.mark.parametrize(
    "case", ["requester_row_missing", "parent_row_missing", "too_deep", "cycle"]
)
def test_a_token_revoke_closes_a_booking_whose_requester_chain_ends_nowhere(st, case):
    """batch-6 §4.3 — `_requested_under_tx` 의 닫힌 갈래(요청 토큰의 행이 없다 · 부모의 행이
    없다 · `LOGIN_PARENT_DEPTH` 를 넘는다 · 사슬이 돈다)마다: 뿌리를 정하지 못한 시작 전 출시
    잡은 상관없는 토큰 하나의 폐기에서도 닫힌다. grant 하나를 거두는 훑기는 그 잡을 남긴다(GL46)."""
    st.add_token("macbook", now=T0)
    st.add_token("alice", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    st.grant_release("alice", "app", url_hash(APP_URL), T0)
    requester = break_the_chain(st, case)
    lost = make_job(st, requester, auth=grant_auth("macbook"), build_name="1.0.1")
    by_root = make_job(st, "macbook", auth=grant_auth("macbook"), build_name="1.0.2")

    withdrawn = st.revoke_release_grant("alice", "app", T0)
    assert withdrawn.cancelled == ()  # GL46 의 범위는 넓어지지 않는다
    assert row_of(st, lost)["state"] == "scheduled"

    done = st.revoke_token_report("alice", T0)
    assert (done.cancelled, done.running) == ((lost,), ())
    assert (row_of(st, lost)["state"], row_of(st, lost)["cancelled_by"]) == ("cancelled", WITHDRAWN)
    assert row_of(st, by_root)["state"] == "scheduled"


#: 거두기 훑기가 만난 읽을 수 없는 출처 — `json.loads` 가 `TypeError` 를 내는 값은 표지 글자로 둔다
UNREADABLE_AUTHS = {
    "not_json": "{not json",
    "not_a_dict": json.dumps(["macbook"]),
    "no_holder": json.dumps({"repo": "app", "url_sha256": None, "via": "grant"}),
    "holder_not_text": json.dumps({"repo": "app", "url_sha256": None, "via": "grant", "holder": 7}),
    "type_error": "type-error-on-read",
}


def test_the_sweep_closes_a_booking_whose_release_auth_cannot_be_read(st, monkeypatch):
    """P3 2라운드 — 읽을 수 없는 출처는 무효다(닫힌 쪽). 누구의 권한인지 알 수 없는 시작 전 출시
    잡이 남아 출시되면 안 되므로, 거두기 훑기가 만나면 닫고 우편함에 적는다. `TypeError` 도 폐기
    전체를 되돌리지 않는다. 읽을 수 있는 남의 잡과 도는 잡은 그대로다."""
    real_loads = json.loads

    def loads(raw, *a, **k):
        if raw == UNREADABLE_AUTHS["type_error"]:
            raise TypeError("the JSON object must be str, bytes or bytearray")
        return real_loads(raw, *a, **k)

    st.add_token("macbook", now=T0)
    st.add_token("alice", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    mine = make_job(st, "macbook", auth=grant_auth("macbook"))
    unreadable = {}
    for n, (key, raw) in enumerate(UNREADABLE_AUTHS.items(), start=2):
        jid = make_job(st, "alice", auth=None, build_name=f"1.0.{n}")
        st._conn().execute("UPDATE jobs SET release_auth=? WHERE id=?", (raw, jid))
        unreadable[key] = jid
    running = make_job(st, "alice", auth=None, state="running", build_name="1.1.0")
    st._conn().execute("UPDATE jobs SET release_auth='{not json' WHERE id=?", (running,))
    readable = make_job(st, "alice", auth=grant_auth("alice"), build_name="1.1.1")
    monkeypatch.setattr(json, "loads", loads)

    try:
        done = st.revoke_release_grant("macbook", "app", T0)
    except TypeError as e:  # 한 행의 TypeError 가 폐기 전체를 되돌리면 여기로 온다
        done = f"raised: {e}"

    closed = tuple(sorted([mine, *unreadable.values()]))
    assert (getattr(done, "cancelled", done), getattr(done, "running", None)) == (closed, ())
    for key, jid in unreadable.items():
        row = row_of(st, jid)
        assert (row["state"], row["cancelled_by"]) == ("cancelled", WITHDRAWN), key
        assert row["summary_code"] == "cancelled_before_start", key
    assert row_of(st, running)["state"] == "running"  # 도는 잡은 75 뒤의 판정이 닫는다
    assert row_of(st, readable)["state"] == "scheduled"  # 읽을 수 있는 남의 잡은 거르기대로 둔다
    assert grants_of(st) == set()  # 폐기는 되돌려지지 않았다
    assert mailbox(st) == {box(j) for j in closed}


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


@pytest.mark.parametrize("step", ["begin", "finish"])
def test_gl45_a_failing_sweep_in_a_device_removal_leaves_the_token_alive(st, monkeypatch, step):
    """GL45 (a)(b) 의 「같은 커밋」 — 기기 삭제의 두 길에서 훑기가 실패하면 폐기도 없던 일이 된다.
    토큰 · 예약 · grant · 우편함이 그대로이고, 마무리 길은 다음 차례가 다시 하도록 표시가 남는다."""
    from remote_ci_monitor.core import devices as device_rules

    st.add_paired_token(
        "macbook", kind="client", pool=None, pair_id="pair-mac", paired_host="macbook",
        paired_addr="192.0.2.5", now=T0,
    )  # fmt: skip
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    booking = make_job(st, "macbook", auth=grant_auth("macbook"))
    token = st.token_row("macbook")
    mark_key = device_rules.removal_key("macbook")
    if step == "finish":
        mark = {"by": "boss", "at": "2026-12-23T09:00:00Z"}
        mark["created_at"] = device_rules.connected_at_text(token.created_at)
        st._conn().execute(
            "INSERT INTO server_state (key, value) VALUES (?, ?)", (mark_key, json.dumps(mark))
        )

    def boom(*a, **k):
        raise RuntimeError("sweep failed")

    monkeypatch.setattr(Store, "_withdraw_release_rights_tx", boom)
    with pytest.raises(RuntimeError):
        if step == "begin":
            st.begin_device_removal(
                "macbook",
                connected_at=device_rules.connected_at_text(token.created_at),
                shown=(),
                by="boss",
                now=T0,
                grace_seconds=5,
            )
        else:
            st.finish_device_removal("macbook", lambda: T0)
    assert st.token_row("macbook").revoked_at is None
    assert (row_of(st, booking)["state"], row_of(st, booking)["cancelled_by"]) == (
        "scheduled",
        None,
    )
    assert grants_of(st) == {("macbook", "app")}
    assert mailbox(st) == set()
    left = st._conn().execute("SELECT count(*) FROM server_state WHERE key=?", (mark_key,))
    assert left.fetchone()[0] == (1 if step == "finish" else 0)
    assert not st._conn().in_transaction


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
    with pytest.raises(StoreError) as e:
        st.add_token("macbook2", now=T0, grants=[("app", url_hash(APP_URL)), ("ghost", "x")])
    assert st.token_row("macbook2") is None
    assert grants_of(st) == {("macbook", "app")}
    # P3 2라운드 — grant 가 실패했는데 「이미 있다」고 말하지 않는다. 이름 충돌만 그 문구다
    assert str(e.value) == "token 'macbook2': could not add the release grant for 'ghost'"
    with pytest.raises(StoreError) as e:
        st.add_token("macbook", now=T0, grants=[("other", url_hash(OTHER_URL))])
    assert str(e.value) == "token 'macbook' already exists"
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


def reload_config(gl, monkeypatch, **changes) -> dict:
    """설정을 다시 읽는 길(`POST /reload` → `App.reload_config`)로 저장소 · 프리셋을 바꾼다. 파일
    대신 `load_server_config` 가 고친 사본을 돌려준다(선례 tests/test_pairing_server.py 의
    `test_pi11_reload_keeps_the_window_and_its_expiry`). 로컬 워커의 설정도 같이 바뀐다."""
    import dataclasses

    from remote_ci_monitor import server as server_mod

    fresh = dataclasses.replace(gl.app.config, **changes)
    monkeypatch.setattr(server_mod, "load_server_config", lambda path: fresh)
    status, body = gl.req("POST", "/reload", token="admin", json_body={})
    assert status == 200, body
    assert gl.app.config is fresh  # 정말 다시 읽었다
    gl.cfg = fresh
    return body


def test_gl4_a_grant_is_for_one_repository_by_its_exact_name(gl, monkeypatch):
    app = next(r for r in gl.cfg.repos if r.name == "app")
    presets = (
        parse_preset(golive_preset("other-golive", "other")),
        parse_preset(golive_preset("app2-golive", "app2")),
        *gl.cfg.presets,
    )
    # 설정에 있는 `other` 와, 이름이 `app` 으로 시작하는 다른 저장소 `app2`(다른 url)
    reload_config(
        gl,
        monkeypatch,
        presets=presets,
        repos=(
            app,
            repo_with_golive("other", gl.url, "other-golive"),
            repo_with_golive("app2", gl.url + ".two", "app2-golive"),
        ),
    )
    open_gate_for(gl, "other", monkeypatch)
    open_gate_for(gl, "app2", monkeypatch)
    for name in ("other", "app2"):
        status, body = gl.req(
            "POST", f"/api/repos/{name}/release/golive", token="macbook", json_body=release_body()
        )
        assert (status, body.get("code")) == (403, "release_grant_required"), (name, body)
        assert body["repo"] == name
    # 설정에서 `app` 을 `app2` 로 바꾸고(url 은 grant 의 url 그대로) reload 한다 — grant 의 이름은
    # `app` 그대로라 `app2` 는 열리지 않는다
    body = reload_config(
        gl,
        monkeypatch,
        repos=(
            repo_with_golive("other", gl.url, "other-golive"),
            repo_with_golive("app2", gl.url, "app2-golive"),
        ),
    )
    assert body["repos_removed"] == ["app"] and body["repos_changed"] == ["app2"], body
    status, body = gl.req(
        "POST", "/api/repos/app2/release/golive", token="macbook", json_body=release_body()
    )
    assert (status, body.get("code")) == (403, "release_grant_required"), body
    assert body["repo"] == "app2"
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


def test_revoking_the_browser_token_cancels_the_booking_it_made_through_the_route(gl):
    """batch-4 §3.1 (a) 의 진짜 길 — 로그인 표(`POST /api/login-tickets` → `POST /api/login`)로
    받은 `macbook-web` 이 출시 문으로 예약을 건다. 문은 그 잡의 요청자를 브라우저 토큰 이름으로
    적고 holder 는 뿌리(`macbook`)로 적는다. 그 브라우저 토큰을 폐기하면 그 예약만 닫힌다."""
    status, doc = gl.req("POST", "/api/login-tickets", token="macbook", json_body={})
    assert status == 200, doc
    status, got = gl.req("POST", "/api/login", json_body={"ticket": doc["ticket"]})
    assert status == 200, got
    web = got["name"]
    gl.tokens[web] = got["token"]
    booked = {}
    for n, who in enumerate((web, "macbook"), start=1):
        gl.plan_for(f"1.0.{n}")
        status, body = gl.release(who, build_name=f"1.0.{n}", start_in_seconds=600)
        assert status == 201, body
        booked[who] = body["job_id"]
    assert row_of(gl.store, booked[web])["requester_name"] == web
    assert auth_of(gl.store, booked[web])["holder"] == "macbook"

    done = gl.store.revoke_token_report(web, NOW)

    assert (done.cancelled, done.running) == ((booked[web],), ())
    assert gl.store.get_job(booked[web]).state == "cancelled"
    assert gl.before_start("macbook") == [booked["macbook"]]
    assert mailbox(gl.store) == {box(booked[web])}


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
    gl.plan_for("1.0.1")  # plan 이 있어도 역할이 먼저다
    before = len(golive_jobs(gl))
    for who in ("boss", "macbook"):
        status, body = gl.release(who)
        assert (status, body.get("code"), body.get("role")) == (
            409,
            "role_not_configured",
            "golive",
        ), (who, body)
    assert gl.store.list_jobs_by_preset(["other-golive"], 50) == []
    assert len(golive_jobs(gl)) == before  # 원래 golive 프리셋에도 잡이 없다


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
    # GL31 — `rcm wait` 는 이 잡에서 2 로 끝난다(`client.exit_code_for`, `rcm wait` 가 쓰는 사상).
    # 사상 자체의 잠금은 tests/test_client.py 의 exit_code_for 시험과
    # tests/test_nowait_resilience.py 의
    # `test_rcm_wait_still_maps_cancelled_to_2_and_a_waiting_job_to_3` 이다
    assert exit_code_for({"state": s.get_job(job_id).state}) == 2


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


def test_gl31_c_a_changed_url_does_not_stop_the_next_attempt(gl, monkeypatch):
    """GL31 (c) — grant 는 그대로 두고 설정의 `app` url 을 바꿔 reload 한 뒤, 로컬 레인의 그 시도가
    75 로 끝난다. 재시도는 url 을 보지 않는다(결정 818). reload 가 정말 들어갔는지는 같은 url 로
    문이 닫힌 것(GL32)으로 본다."""
    import dataclasses

    from remote_ci_monitor import worker as worker_mod
    from remote_ci_monitor.runner import RunResult

    auth = {"repo": "app", "url_sha256": url_hash(gl.url), "via": "grant", "holder": "macbook"}
    jid = retry_job(gl.store, auth, "macbook")
    w = worker_mod.Worker(1, gl.store, gl.app.config, now_fn=lambda: T0 + timedelta(minutes=5))
    app = next(r for r in gl.cfg.repos if r.name == "app")
    gl.app.workers.append(w)  # reload 가 레인의 설정도 갈아 끼운다
    try:
        moved = dataclasses.replace(app, url=gl.url + ".moved")
        body = reload_config(gl, monkeypatch, repos=(moved,))
    finally:
        gl.app.workers.remove(w)  # 스레드를 띄우지 않은 레인 — 서버를 닫을 때 기다리지 않게
    assert body["repos_changed"] == ["app"], body
    assert w.config is gl.app.config
    gl.plan_for("1.0.1")
    assert code_of(gl.release("macbook")) == (403, "release_grant_required")  # 새 url 이 들어갔다

    monkeypatch.setattr(
        worker_mod,
        "run_job",
        lambda spec, observer, **kw: RunResult(
            rc=75, started=T0, finished=T0 + timedelta(minutes=5)
        ),
    )
    w.execute(gl.store.get_job(jid))
    row = row_of(gl.store, jid)
    assert (row["state"], row["cancelled_by"]) == ("retried", None), tuple(row)
    (nxt,) = gl.store._conn().execute("SELECT id FROM jobs WHERE retry_of=?", (jid,)).fetchone()
    assert row_of(gl.store, nxt)["state"] == "scheduled"
    assert json.loads(row_of(gl.store, nxt)["release_auth"]) == auth
    assert grants_of(gl.store) == {("macbook", "app")}  # grant 는 그대로다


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


def auth_text(holder, via: str = "grant", *, drop: str = "") -> str:
    doc = {"repo": "app", "url_sha256": url_hash(APP_URL), "via": via, "holder": holder}
    return json.dumps({k: v for k, v in doc.items() if k != drop})


#: `_release_auth_valid_tx` 의 닫힌 갈래(§4.4 「판정」 · P3 2라운드) — 출처 글자 그대로
CLOSED_AUTHS = {
    "not_json": "{not json",
    "not_a_dict": json.dumps(["macbook"]),
    "no_holder": auth_text("macbook", drop="holder"),
    "holder_not_text": auth_text(7),
    "unknown_via": auth_text("macbook", via="owner"),
    "admin_via_but_not_an_admin": auth_text("macbook", via="admin"),
}


@pytest.mark.parametrize("case", sorted(CLOSED_AUTHS))
def test_gl31_an_unreadable_or_invalid_release_auth_ends_a_75_without_a_next_attempt(st, case):
    """읽을 수 없는 출처는 무효다(닫힌 쪽) — 갈래마다 75 뒤에 다음 시도가 없고 `cancelled` +
    `release_right_withdrawn` 이다. `macbook` 과 `7` 은 살아 있고 `app` 의 grant 를 가져, 지운 것은
    그 갈래의 규칙 하나뿐이다(`7` 은 정수 holder 가 글자 열과 같게 견줘지는 자리를 막는다)."""
    for name in ("macbook", "7"):
        st.add_token(name, now=T0)
        st.grant_release(name, "app", url_hash(APP_URL), T0)
    jid = retry_job(st, grant_auth("macbook"), "macbook")
    st._conn().execute("UPDATE jobs SET release_auth=? WHERE id=?", (CLOSED_AUTHS[case], jid))
    assert finish_75(st, jid) is True
    assert_closed_by_withdrawal(st, jid)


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
        # `rcm wait` 가 읽는 잡 문서(GET /jobs/N)로 셈한 종료 코드도 2 다
        status, doc = s.req("GET", f"/jobs/{job.id}", token="admin")
        assert status == 200 and doc["state"] == "cancelled", doc
        assert exit_code_for(doc) == 2
    finally:
        s.close()


# ── 75 뒤 판정이 요청 토큰도 본다(batch-5 §4.2 · 결정 794) ────────────────────────────


def run_local_75(st: Store, tmp_path: Path, monkeypatch, job_id: int) -> None:
    """GL31 (a) 의 수단 — 로컬 레인이 그 시도를 돌리고 75 로 끝낸다."""
    from remote_ci_monitor import worker as worker_mod
    from remote_ci_monitor.config import ServerConfig
    from remote_ci_monitor.runner import RunResult

    cfg = ServerConfig()
    cfg.server.data_dir = str(tmp_path / "data")
    retry = {"on_exit": 75, "interval_seconds": 60, "max_attempts": 3}
    cfg.presets = (parse_preset({**golive_preset("release-golive", "app"), "retry": retry}),)
    w = worker_mod.Worker(1, st, cfg, now_fn=lambda: T0 + timedelta(minutes=5))
    monkeypatch.setattr(
        worker_mod,
        "run_job",
        lambda spec, observer, **kw: RunResult(
            rc=75, started=T0, finished=T0 + timedelta(minutes=5)
        ),
    )
    w.execute(st.get_job(job_id))


def test_a_revoked_browser_token_gets_no_next_attempt_on_the_local_lane(st, tmp_path, monkeypatch):
    """batch-5 §4.2 (a) — `macbook` 의 브라우저 토큰 `macbook-web` 이 건 출시가 도는 중에 그
    브라우저 토큰만 폐기한다. 뿌리의 grant 는 살아 있지만 요청 토큰이 죽었으니 75 뒤 다음 시도가
    없고 GL31 과 같은 끝이다."""
    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    web = browser_of(st, "macbook", "macbook-web")
    jid = retry_job(st, grant_auth("macbook"), web)
    assert st.revoke_token_report(web, T0).running == (jid,)
    assert grants_of(st) == {("macbook", "app")}  # 권한 주인의 권한은 그대로다

    run_local_75(st, tmp_path, monkeypatch, jid)
    assert_closed_by_withdrawal(st, jid)


def test_a_revoked_browser_token_gets_no_next_attempt_from_a_remote_worker(tmp_path):
    """batch-5 §4.2 (a) — 원격 워커의 finish 도 같다: 답은 `state: cancelled` 이다(GL31 (b))."""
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
        web = browser_of(s.store, "macbook", "macbook-web")
        src = Source(mode="git_ref", repo="app", ref="main", sha=GIT_SHA, base_sha=GIT_SHA)
        job = s.store.create_job(
            preset="golive",
            inputs={},
            key="golive",
            concurrency_group=None,
            source=src,
            requester=Requester(name=web, label=f"store:{web}"),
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
        assert s.store.revoke_token_report(web, T0).running == (job.id,)
        status, body = s.finish("build-02", job.id, "failed", exit_code=75)
        assert status == 200, body
        assert body == {"job_id": job.id, "state": "cancelled"}
        assert_closed_by_withdrawal(s.store, job.id)
    finally:
        s.close()


def test_a_live_browser_token_still_gets_its_next_attempt(st):
    """batch-5 §4.2 (b) — 회귀: 요청한 브라우저 토큰과 그 뿌리가 살아 있으면 75 뒤 다음
    시도가 있고, 다음 시도의 요청자는 그 브라우저 토큰 그대로다."""
    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    web = browser_of(st, "macbook", "macbook-web")
    jid = retry_job(st, grant_auth("macbook"), web)
    assert finish_75(st, jid) is True
    assert row_of(st, jid)["state"] == "retried"
    (nxt,) = st._conn().execute("SELECT id FROM jobs WHERE retry_of=?", (jid,)).fetchone()
    assert row_of(st, nxt)["state"] == "scheduled"
    assert row_of(st, nxt)["requester_name"] == web


def test_a_running_job_of_a_descendant_gets_no_next_attempt_after_its_middle_token_is_revoked(st):
    """batch-5 §4.2 (c) — `macbook` → `web1` → `web2` 에서 `web1` 을 폐기하면 `web2` 의 로그인
    사슬이 죽는다. `web2` 가 건 도는 잡은 75 뒤 다음 시도가 없다."""
    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    web1 = browser_of(st, "macbook", "macbook-web1")
    web2 = browser_of(st, web1, "macbook-web2")
    jid = retry_job(st, grant_auth("macbook"), web2)
    assert st.revoke_token_report(web1, T0).running == (jid,)
    assert finish_75(st, jid) is True
    assert_closed_by_withdrawal(st, jid)


def test_a_running_job_of_a_descendant_gets_no_next_attempt_after_its_parent_signs_in_again(st):
    """batch-7 §4 — `macbook` → `web1` → `web2` 에서 `web1` 이 다시 로그인해 비밀이 바뀌면 `web2`
    의 로그인 사슬이 죽는다(그 표시는 `web1` 의 옛 sha256 을 든다). 다시 로그인은 폐기 훑기를
    지나지 않아 `web2` 가 건 도는 잡의 출처에 「거둠」 표시가 없고, 뿌리의 grant 도 살아 있다.
    75 뒤 다음 시도를 막는 것은 요청 토큰을 보는 판정 하나다."""
    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    web1 = browser_of(st, "macbook", "macbook-web1")
    web2 = browser_of(st, web1, "macbook-web2")
    jid = retry_job(st, grant_auth("macbook"), web2)

    browser_of(st, "macbook", web1)  # web1 이 다시 로그인한다 — 같은 이름에 새 비밀
    assert st.token_row(web1).revoked_at is None and st.token_row(web2).revoked_at is None
    assert st.release_right(web2, repo="app", url_sha256=url_hash(APP_URL)) is None
    assert json.loads(row_of(st, jid)["release_auth"]) == grant_auth("macbook")  # 표시가 없다
    assert grants_of(st) == {("macbook", "app")}
    assert finish_75(st, jid) is True
    assert_closed_by_withdrawal(st, jid)


@pytest.mark.parametrize("requester", ["ghost", ""], ids=["no_row", "empty"])
def test_a_75_whose_requesting_token_cannot_be_read_gets_no_next_attempt(st, requester):
    """batch-5 §4.2 — 요청 토큰을 읽을 수 없으면(그 이름의 행이 없다 · 이름이 비었다) 닫힌 쪽이다.
    `requester_name` 은 NOT NULL 이라 NULL 갈래는 없다."""
    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    jid = retry_job(st, grant_auth("macbook"), "macbook")
    st._conn().execute("UPDATE jobs SET requester_name=? WHERE id=?", (requester, jid))
    assert finish_75(st, jid) is True
    assert_closed_by_withdrawal(st, jid)


# ── 거둔 순간 도는 잡에 「거둠」을 남긴다(batch-6 §4.1 · 결정 794 · 2026-12-23 오너 답) ─────────


def withdrawn_auth(auth: dict) -> dict:
    """거두기 훑기가 도는 잡에 남기는 권한 출처 — 키 넷 그대로, `via` 만 `withdrawn` 이다."""
    return {**auth, "via": "withdrawn"}


def revoke_by(s: Store, name: str, path: str) -> None:
    """토큰 하나를 폐기하는 세 길(`rcm token revoke`, 기기 삭제의 시작 · 마무리)."""
    from remote_ci_monitor.core import devices as device_rules

    token = s.token_row(name)
    if path == "revoke":
        assert s.revoke_token(name, T0) is True
    elif path == "device_begin":
        step = s.begin_device_removal(
            name,
            connected_at=device_rules.connected_at_text(token.created_at),
            shown=(),
            by="boss",
            now=T0,
            grace_seconds=5,
        )
        assert step.outcome == "revoked", step
    else:
        assert path == "device_finish"
        mark = {"by": "boss", "at": "2026-12-23T09:00:00Z"}
        mark["created_at"] = device_rules.connected_at_text(token.created_at)
        s._conn().execute(
            "INSERT INTO server_state (key, value) VALUES (?, ?)",
            (device_rules.removal_key(name), json.dumps(mark)),
        )
        assert s.finish_device_removal(name, lambda: T0).outcome == "done"
    assert s.token_row(name).revoked_at is not None


#: admin 브라우저 토큰은 기기 목록에 나오지 않으니(기기 삭제가 `gone`) 폐기 길은 `revoke` 하나다
SIGN_IN_AGAIN = [
    ("macbook", "grant", "revoke"),
    ("macbook", "grant", "device_begin"),
    ("macbook", "grant", "device_finish"),
    ("boss", "admin", "revoke"),
]


@pytest.mark.parametrize(("root", "via", "path"), SIGN_IN_AGAIN)
def test_a_browser_that_signs_in_again_after_its_revoke_gets_no_next_attempt(st, root, via, path):
    """batch-6 §4.1 (a) — `root` 의 브라우저 토큰 `<root>-web` 이 건 출시가 도는 중에 그 브라우저
    토큰을 폐기하고, 같은 브라우저가 다시 로그인해 같은 이름의 행이 되살아난 뒤 그 시도가 75 로
    끝난다. 거둔 순간 남긴 표시 때문에 다음 시도가 없다(새로 예약해야 한다)."""
    st.add_token(root, admin=root == "boss", now=T0)
    if via == "grant":
        st.grant_release(root, "app", url_hash(APP_URL), T0)
    web = browser_of(st, root, f"{root}-web")
    auth = grant_auth(root, via=via)
    jid = retry_job(st, auth, web)

    revoke_by(st, web, path)
    assert row_of(st, jid)["state"] == "running"  # 도는 시도는 건드리지 않는다

    browser_of(st, root, web)  # 같은 브라우저가 다시 로그인한다 — 같은 이름의 행이 살아난다
    assert st.token_row(web).revoked_at is None
    assert st.release_right(web, repo="app", url_sha256=url_hash(APP_URL)) is not None
    assert finish_75(st, jid) is True
    assert_closed_by_withdrawal(st, jid)
    assert json.loads(row_of(st, jid)["release_auth"]) == withdrawn_auth(auth)


@pytest.mark.parametrize("revoked_first", [True, False], ids=["revoked_first", "replaced_only"])
def test_a_browser_name_replaced_by_a_pairing_gets_no_next_attempt(st, revoked_first):
    """batch-6 §4.1 (b) — 같은 자리에서 `pair --replace` 가 그 브라우저 이름을 짝지은 뿌리로
    바꾼다. 새 짝은 살아 있는 뿌리지만 그 잡을 건 토큰은 거둬졌으니 75 뒤 다음 시도가 없다."""
    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    web = browser_of(st, "macbook", "macbook-web")
    jid = retry_job(st, grant_auth("macbook"), web)
    if revoked_first:
        assert st.revoke_token_report(web, T0).running == (jid,)
    st.add_paired_token(
        web, kind="client", pool=None, pair_id="pair-web", paired_host="macbook",
        paired_addr="192.0.2.5", now=T0, replace=True,
    )  # fmt: skip
    assert st.token_row(web).revoked_at is None
    assert row_of(st, jid)["state"] == "running"
    assert finish_75(st, jid) is True
    assert_closed_by_withdrawal(st, jid)
    assert json.loads(row_of(st, jid)["release_auth"]) == withdrawn_auth(grant_auth("macbook"))


def test_a_grant_given_again_after_its_withdrawal_gives_no_next_attempt(st):
    """batch-6 §4.1 (c) — 저장소 권한을 거둔 뒤 그 시도가 75 로 끝나기 전에 같은 권한을 다시
    준다. 거둔 순간 걸린 도는 잡은 다음 시도가 없고, 다시 준 뒤 새로 건 잡은 다음 시도를 받는다."""
    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    jid = retry_job(st, grant_auth("macbook"), "macbook")
    assert st.revoke_release_grant("macbook", "app", T0).running == (jid,)
    assert st.grant_release("macbook", "app", url_hash(APP_URL), T0) == "granted"
    assert finish_75(st, jid) is True
    assert_closed_by_withdrawal(st, jid)

    fresh = retry_job(st, grant_auth("macbook"), "macbook")
    assert finish_75(st, fresh) is True
    assert row_of(st, fresh)["state"] == "retried"


def test_the_withdrawal_mark_stays_on_the_running_jobs_the_withdrawal_reached(st):
    """batch-6 §4.1 — 표시는 그 거두기에 걸린 도는 잡에만 남는다. 형제 브라우저 · 뿌리가 직접 건
    잡(브라우저 폐기에서), 다른 저장소 · 다른 holder · admin 출처 · 출시가 아닌 잡은 출처가
    그대로이고 75 뒤 다음 시도를 받는다. 표시된 잡을 뒤의 다른 훑기가 다시 만나도 탈이 없다."""
    for name in ("macbook", "alice"):
        st.add_token(name, now=T0)
        st.grant_release(name, "app", url_hash(APP_URL), T0)
    st.add_token("boss", admin=True, now=T0)
    st.grant_release("macbook", "other", url_hash(OTHER_URL), T0)
    web = browser_of(st, "macbook", "macbook-web")
    sibling = browser_of(st, "macbook", "macbook-web2")
    auths = {
        "web": (grant_auth("macbook"), web),
        "sibling": (grant_auth("macbook"), sibling),
        "root": (grant_auth("macbook"), "macbook"),
        "other_repo": (grant_auth("macbook", "other"), "macbook"),
        "alice": (grant_auth("alice"), "alice"),
        "boss": (grant_auth("boss", via="admin"), "boss"),
        "not_release": (grant_auth("ghost"), "alice"),
    }
    jobs = {k: retry_job(st, auth, who) for k, (auth, who) in auths.items()}
    st._conn().execute("UPDATE jobs SET release_auth=NULL WHERE id=?", (jobs["not_release"],))

    def auth_now(key: str) -> dict | None:
        raw = row_of(st, jobs[key])["release_auth"]
        return None if raw is None else json.loads(raw)

    assert st.revoke_token_report(web, T0).running == (jobs["web"],)
    assert auth_now("web") == withdrawn_auth(auths["web"][0])
    assert set(auth_now("web")) == {"repo", "url_sha256", "via", "holder"}  # 얼린 키 집합
    for key in ("sibling", "root", "other_repo", "alice", "boss"):
        assert auth_now(key) == auths[key][0], key

    grant = st.revoke_release_grant("macbook", "app", T0)
    assert grant.running == (jobs["sibling"], jobs["root"])  # 표시된 잡은 grant 출처가 아니다
    whole = st.revoke_token_report("alice", T0)  # 상관없는 폐기도 표시된 잡을 그대로 둔다
    assert whole.running == (jobs["alice"],) and whole.cancelled == ()
    for key in ("web", "sibling", "root", "alice"):
        assert auth_now(key) == withdrawn_auth(auths[key][0]), key
        assert row_of(st, jobs[key])["state"] == "running", key
    for key in ("other_repo", "boss"):
        assert auth_now(key) == auths[key][0], key
    assert auth_now("not_release") is None

    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    for key in ("web", "sibling", "root", "alice"):
        assert finish_75(st, jobs[key]) is True
        assert_closed_by_withdrawal(st, jobs[key])
    for key in ("other_repo", "boss", "not_release"):
        assert finish_75(st, jobs[key]) is True
        assert row_of(st, jobs[key])["state"] == "retried", key


def test_a_second_withdrawal_leaves_the_mark_as_it_is(st):
    """batch-6 §4.1 멱등 — grant 를 거둬 표시된 도는 잡을 그 holder 토큰의 폐기가 다시 만난다.
    표시는 같은 값이고 잡은 `running` 으로 알려지며 75 뒤 다음 시도가 없다."""
    st.add_token("macbook", now=T0)
    st.grant_release("macbook", "app", url_hash(APP_URL), T0)
    jid = retry_job(st, grant_auth("macbook"), "macbook")
    assert st.revoke_release_grant("macbook", "app", T0).running == (jid,)
    first = row_of(st, jid)["release_auth"]
    done = st.revoke_token_report("macbook", T0)
    assert (done.cancelled, done.running) == ((), (jid,))
    assert row_of(st, jid)["release_auth"] == first
    assert json.loads(first) == withdrawn_auth(grant_auth("macbook"))
    assert finish_75(st, jid) is True
    assert_closed_by_withdrawal(st, jid)


# ── 미리 알기 · 우편함(§4.5 · §4.7 · GL15 · GL30 · GL33 · 결정 799 ~ 802 · 806 · 821 · 829) ──


def whoami(srv, token: str) -> dict:
    status, body = srv.req("GET", "/api/whoami", token=token)
    assert status == 200, body
    return body


def test_gl15_whoami_names_the_repositories_each_token_can_go_live_for(gl, monkeypatch):
    gl.cfg.presets = (parse_preset(golive_preset("other-golive", "other")), *gl.cfg.presets)
    gl.cfg.repos = (*gl.cfg.repos, repo_with_golive("other", gl.url, "other-golive"))
    both = gl.cfg.repos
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

    # `list_tokens` 를 읽지 않는다(결정 821). 답이 `[]` 가 아닌 설정으로 되돌려 둬야 이 단언이
    # 빨개질 수 있다 — 읽으면 그 예외가 `release` 를 빈 배열로 만들고 `last_error` 를 채운다
    gl.cfg.repos = both
    gl.app._last_error = None

    def boom(*a, **k):
        raise RuntimeError("list_tokens must not be read")

    monkeypatch.setattr(Store, "list_tokens", boom)
    assert whoami(gl, "macbook")["release"] == ["app"]
    assert gl.app._last_error is None


def test_gl15_whoami_answers_200_with_an_empty_release_when_the_rights_cannot_be_read(
    gl, monkeypatch
):
    """P3 1라운드 — 권한을 읽다 예외가 나도 로그인 확인은 500 이 아니다. `release` 는 그래도 있는
    배열이고 비어 있다(닫힌 쪽, 명세 §4.7 「배열은 언제나 있다」). 나머지 키는 그대로다."""
    log: list[str] = []
    gl.app.log = log.append

    def boom(*a, **k):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(Store, "release_right", boom)
    for token, (name, admin, kind) in {
        "macbook": ("macbook", False, "client"),
        "boss": ("boss", True, "admin"),
    }.items():
        status, body = gl.req("GET", "/api/whoami", token=token)
        assert (status, body) == (
            200,
            {"name": name, "admin": admin, "kind": kind, "release": []},
        ), token
    assert any("whoami" in line and "OperationalError" in line for line in log), log
    assert all("database is locked" not in line for line in log)  # `/api/here` 처럼 종류만 적는다
    # P3 2라운드 — 운영자가 `last_error` 로도 본다. 공개면이라 예외 종류만이다
    assert gl.app._last_error == "api/whoami: could not read the release rights (OperationalError)"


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


def test_gl33_the_plan_answer_says_unknown_when_the_right_cannot_be_read(gl, monkeypatch):
    """batch-4 §3.2 — plan 잡은 권한을 읽기 전에 들어간다. 그 읽기가 실패해도 잡이 생긴 요청은
    500 이 아니라 정상 코드이고, `can_release` · `can_release_why` 는 키가 있되 `null`(모름)이다.
    whoami 처럼 예외 종류만 `last_error` 에 남기고 예외 문구는 본문에 싣지 않는다."""
    log: list[str] = []
    gl.app.log = log.append

    def boom(*a, **k):
        raise sqlite3.OperationalError("database is locked")

    monkeypatch.setattr(Store, "release_right", boom)
    before = len(golive_jobs(gl))
    status, body = gl.golive({"build_name": "1.0.1"}, token="macbook")
    assert status == 202, body
    assert isinstance(body.get("job_id"), int)
    assert {"job_id", "joined", "state", "sha", "submission"} <= set(body)
    assert "can_release" in body and "can_release_why" in body
    assert (body["can_release"], body["can_release_why"]) == (None, None)
    assert "database is locked" not in json.dumps(body)
    assert len(golive_jobs(gl)) == before + 1
    assert gl.app._last_error == (
        "release/golive: could not read the release rights (OperationalError)"
    )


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


def test_the_mailbox_drain_keeps_going_past_a_job_whose_announcement_fails(gl):
    """결정 806 · P3 1라운드 — 잡마다 알리고 그 잡의 행만 지운다. 한 잡의 알림이 예외를 내도 다른
    잡은 알려지고 지워지며, 알린 잡을 다음 바퀴에 다시 알리지 않는다. 실패한 잡의 행은 남아 다음
    바퀴가 다시 해 본다(빠지지 않는다)."""
    ids = []
    for n in (1, 2, 3):
        gl.plan_for(f"1.0.{n}")
        status, body = gl.release("macbook", build_name=f"1.0.{n}", start_in_seconds=600)
        assert status == 201, body
        ids.append(body["job_id"])
    other = Store(gl.cfg.data_dir / "rcm.sqlite3")
    try:
        assert other.revoke_release_grant("macbook", "app", NOW).cancelled == tuple(ids)
    finally:
        other.close()
    assert mailbox(gl.store) == {box(j) for j in ids}
    bad = ids[0]
    announced: list[int] = []
    real = gl.app._publish_job

    def publish(job, job_id):
        if job_id == bad:
            raise RuntimeError("notify hook exploded")
        announced.append(job_id)
        real(job, job_id)

    gl.app._publish_job = publish
    try:
        got = gl.app._drain_closed_by_cli()
    except RuntimeError as e:  # 한 잡의 예외가 바퀴 전체를 멈추면 여기로 온다
        got = f"raised: {e}"
    assert got == ids[1:]
    assert announced == ids[1:]
    assert mailbox(gl.store) == {box(bad)}  # 실패한 잡의 행만 남는다
    assert "closed jobs" in (gl.app._last_error or "")  # 조용히 빠지지 않는다
    gl.app._publish_job = real
    announced.clear()
    gl.app._publish_job = lambda job, job_id: (announced.append(job_id), real(job, job_id))
    assert gl.app._drain_closed_by_cli() == [bad]
    assert announced == [bad]  # 이미 알린 잡은 다시 알리지 않는다
    assert mailbox(gl.store) == set()


def test_the_mailbox_drain_keeps_the_row_of_a_job_it_could_not_read(gl, monkeypatch):
    """P3 2라운드 — 잡을 읽지 못한 바퀴는 알리지 못했으므로 행을 남기고, 다음 바퀴가 알린 뒤 지운다.
    행만 남은 잡(잡 행이 없다)은 알릴 것이 없으니 행을 지우고 알렸다고 세지 않는다."""
    gl.plan_for("1.0.1")
    status, body = gl.release("macbook", start_in_seconds=600)
    assert status == 201, body
    jid = body["job_id"]
    other = Store(gl.cfg.data_dir / "rcm.sqlite3")
    try:
        other.revoke_release_grant("macbook", "app", NOW)
    finally:
        other.close()
    gone = jid + 100
    gl.store._conn().execute(
        "INSERT INTO server_state (key, value) VALUES (?, ?)", (box(gone), "{}")
    )
    events: list = []
    gl.app.publish = lambda kind, payload: events.append((kind, payload))
    real = gl.store.get_job
    fail = [jid]

    def get_job(job_id, *a, **k):
        if job_id in fail:
            fail.remove(job_id)
            raise sqlite3.OperationalError("database is locked")
        return real(job_id, *a, **k)

    monkeypatch.setattr(gl.store, "get_job", get_job)
    assert gl.app._drain_closed_by_cli() == []
    assert [p for k, p in events if k == "job_finished"] == []
    assert mailbox(gl.store) == {box(jid)}  # 알리지 못한 잡의 행은 남는다
    assert gl.app._last_error == f"closed jobs: #{jid}: OperationalError"
    assert gl.app._drain_closed_by_cli() == [jid]
    finished = [p for k, p in events if k == "job_finished"]
    assert finished == [{"job_id": jid, "state": "cancelled", "exit_code": None}]
    assert mailbox(gl.store) == set()


def test_gl30_pairing_makes_no_grant_row_and_a_replace_drops_one(tmp_path):
    """GL30 짝짓기 갈래 — 진짜 교환 길(`POST /pair` → `POST /pair/exchange`)이다. 처음 짝지을 때
    grant 행이 생기지 않고, `--replace` 교환은 그 이름의 grant 행을 지운다(결정 795). 회귀 잠금
    (grant 행 단언 말고는 고치기 전에도 초록, 영수증 밖)."""
    from test_pairing_server import PairServer

    ps = PairServer(tmp_path)
    try:
        first = ps.paired_by_exchange("client", "laptop")
        name = first["name"]
        ps.tokens["first"] = first["token"]
        assert grants_of(ps.store) == set()  # 처음 짝짓기는 grant 행을 만들지 않는다
        assert whoami(ps, "first")["name"] == name
        ps.store.grant_release(name, "app", url_hash(APP_URL), T0)  # `rcm token grant` 의 store 쪽
        assert grants_of(ps.store) == {(name, "app")}
        second = ps.paired_by_exchange("client", "laptop", name=name, replace=True)
        assert second["name"] == name
        ps.tokens["second"] = second["token"]
        assert grants_of(ps.store) == set()  # 교체가 grant 행을 지운다(결정 795)
        assert whoami(ps, "second")["name"] == name
        assert ps.req("GET", "/api/whoami", token="first")[0] == 401
    finally:
        ps.close()


def test_gl30_a_login_ticket_makes_a_browser_token_of_its_parents_kind(gl, monkeypatch):
    """GL30 `<이름>-web` 갈래 — 진짜 로그인 길(`POST /api/login-tickets` → `POST /api/login`,
    `Store.redeem_login_ticket`)로 표를 바꾸고, 생긴 토큰의 종류와 whoami 를 읽는다."""
    redeemed: list = []
    real = Store.redeem_login_ticket

    def spy(self, *a, **k):
        got = real(self, *a, **k)
        redeemed.append(got)
        return got

    monkeypatch.setattr(Store, "redeem_login_ticket", spy)
    seen = {}
    for parent in ("boss", "alice", "macbook"):
        status, doc = gl.req("POST", "/api/login-tickets", token=parent, json_body={})
        assert status == 200, doc
        status, got = gl.req("POST", "/api/login", json_body={"ticket": doc["ticket"]})
        assert status == 200, got
        gl.tokens[got["name"]] = got["token"]
        me = whoami(gl, got["name"])
        seen[parent] = (
            got["name"],
            gl.store.token_row(got["name"]).kind,
            me["kind"],
            me["release"],
        )
    assert len(redeemed) == 3 and all(redeemed)
    assert seen == {
        "boss": ("boss-web", "admin", "admin", ["app"]),
        "alice": ("alice-laptop-web", "client", "client", []),
        "macbook": ("macbook-web", "client", "client", ["app"]),
    }
    assert grants_of(gl.store) == {("macbook", "app")}  # 로그인 표는 grant 행을 만들지 않는다


def test_gl30_the_python_remote_worker_reads_its_name_from_the_whoami_with_release(gl):
    """GL30 Python 원격 워커 갈래 — 기동 때 지나는 `RemoteWorker._token_name()` 을 진짜 서버에
    대고 부른다. whoami 에 `release` 가 더해져도 이름을 읽는다."""
    from remote_ci_monitor import remote_worker as rw
    from remote_ci_monitor.client import WorkerClient
    from remote_ci_monitor.config import WorkerConfig

    url = f"http://127.0.0.1:{gl.port}"
    cfg = WorkerConfig(server=url, token=gl.tokens["build-01"], pool="default", lanes=1)
    client = WorkerClient(url, cfg.token)
    assert client.whoami() == {"name": "build-01", "admin": False, "kind": "worker", "release": []}
    w = rw.RemoteWorker(cfg, client=client, log=lambda _m: None)
    assert w._token_name() == "build-01"


# ── 변이(GL29 · docs/m19-workplan.md §7 「더할 변이」의 A 행) ────────────────────────────


SERVER_PY = "src/remote_ci_monitor/server.py"
STORE_PY = "src/remote_ci_monitor/store.py"
#: 변이 → (대상 파일, 명세 §7 「더할 변이」 표의 「죽이는 시험(행)」). `glN` 은 이 파일의 그 GL 행
#: 시험(`test_glN_…`)이고, `::` 가 든 것은 그 시험 하나다
GL29_MUTANTS = {
    "m19-golive-release-without-right": (SERVER_PY, ("gl1", "gl4")),
    "m19-grant-any-repo": (STORE_PY, ("gl4",)),
    "m19-create-skips-right-recheck": (STORE_PY, ("gl13",)),
    "m19-withdraw-ignores-holder": (STORE_PY, ("gl46",)),
    "m19-retry-ignores-right": (STORE_PY, ("gl31_a",)),
    "m19-grant-ignores-url": (STORE_PY, ("gl32",)),
    "m19-migration-skips-backfill": (STORE_PY, ("gl35",)),
    # 명세 표 밖 — P3 2라운드가 더한 75 뒤 읽을 수 없는 출처의 변이
    "m19-retry-trusts-unreadable-auth": (
        STORE_PY,
        (
            "tests/test_release_grant_m19.py::"
            "test_gl31_an_unreadable_or_invalid_release_auth_ends_a_75_without_a_next_attempt",
        ),
    ),
    # 명세 표 밖 — P5 가장자리 점검이 더한 둘: 폐기 훑기가 그 토큰이 직접 건 잡을 보는지,
    # plan 답이 권한 읽기의 실패를 감싸는지
    "m19-revoke-skips-own-bookings": (
        STORE_PY,
        (
            "tests/test_release_grant_m19.py::"
            "test_revoking_a_browser_token_cancels_the_bookings_it_made_itself",
            "tests/test_release_grant_m19.py::"
            "test_removing_a_browser_device_cancels_the_bookings_it_made_itself",
        ),
    ),
    # 명세 표 밖 — 빈틈 재확인이 더한 것: 폐기 훑기가 로그인 사슬의 후손을 따라가는지
    "m19-revoke-skips-descendants": (
        STORE_PY,
        (
            "tests/test_release_grant_m19.py::"
            "test_revoking_a_middle_browser_token_cancels_what_its_descendants_booked",
            "tests/test_release_grant_m19.py::"
            "test_revoking_a_browser_token_follows_an_already_revoked_middle_token",
        ),
    ),
    # 명세 표 밖 — 빈틈 재확인이 더한 것: 75 뒤 판정이 요청 토큰과 그 로그인 사슬을 보는지.
    # 폐기 훑기가 표시를 남기는 길(batch-6)은 표시가 먼저 막으므로, 죽이는 시험은 훑기를
    # 지나지 않는 둘이다 — 부모의 다시 로그인과 읽을 수 없는 요청 토큰(batch-7)
    "m19-retry-ignores-requester": (
        STORE_PY,
        (
            "tests/test_release_grant_m19.py::"
            "test_a_running_job_of_a_descendant_gets_no_next_attempt_after_its_parent_signs_in_again",
            "tests/test_release_grant_m19.py::"
            "test_a_75_whose_requesting_token_cannot_be_read_gets_no_next_attempt",
        ),
    ),
    # 명세 표 밖 — 빈틈 재확인이 더한 것: 거두는 순간 도는 출시 잡에 표시를 남기는지
    "m19-withdraw-no-mark": (
        STORE_PY,
        (
            "tests/test_release_grant_m19.py::"
            "test_a_browser_that_signs_in_again_after_its_revoke_gets_no_next_attempt",
            "tests/test_release_grant_m19.py::"
            "test_a_browser_name_replaced_by_a_pairing_gets_no_next_attempt",
            "tests/test_release_grant_m19.py::"
            "test_a_grant_given_again_after_its_withdrawal_gives_no_next_attempt",
        ),
    ),
    "m19-plan-unknown-right-raises": (
        SERVER_PY,
        (
            "tests/test_release_grant_m19.py::"
            "test_gl33_the_plan_answer_says_unknown_when_the_right_cannot_be_read",
        ),
    ),
    "m5s-golive-release-without-admin": (
        SERVER_PY,
        ("tests/test_release_golive.py::test_release_needs_an_admin_token", "gl1"),
    ),
    "pair-replace-two-statements": (
        STORE_PY,
        ("tests/test_pairing_server.py::test_pi19_b_replace_rewrites_the_row_in_one_update",),
    ),
}


def killed_by(target: str, row: str) -> bool:
    """변이의 `tests=` 한 줄이 명세 표의 한 행(`glN` 이나 시험 하나)에 드는가."""
    if "::" in row:
        return target == row
    file, _, func = target.partition("::")
    return file == "tests/test_release_grant_m19.py" and func.startswith(f"test_{row}_")


def test_gl29_each_pr_a_mutant_has_one_anchor_and_the_killing_tests_of_the_plan():
    """GL29 — 열다섯 변이(명세 표의 아홉 + P3 2라운드의 하나 + P5 의 둘 + 빈틈 재확인의 셋)가
    `scripts/mutcheck.py` 에 있고, 앵커가 대상 파일에 한 번 있으며, `tests=` 가 명세 §7 변이
    표의 「죽이는 시험」과 짝이 맞는다: 표의 행마다 그 행의 시험이 하나 이상 있고, 표에 없는
    시험은 없으며, 모두 실제로 있는 함수다. 변이가 정말 빨강을 내는지는
    `scripts/mutcheck.py --only <이름>` 이 본다(`rcm-ci` 의 변이 단계)."""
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
    for name, (path, rows) in GL29_MUTANTS.items():
        mutant = by_name[name]
        assert mutant.path == path, name
        assert (root / path).read_text().count(mutant.old) == 1, name
        targets = tuple(mutant.tests)
        for row in rows:
            assert any(killed_by(t, row) for t in targets), (name, row, targets)
        for target in targets:
            assert any(killed_by(target, row) for row in rows), (name, target, rows)
            file, _, func = target.partition("::")
            tree = ast.parse((root / file).read_text())
            names = {n.name for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)}
            assert func in names, (name, target)
    m19 = {n for n in by_name if n.startswith("m19-")}
    assert m19 >= {n for n in GL29_MUTANTS if n.startswith("m19-")}
