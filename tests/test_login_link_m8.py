"""M8 PR2 — 「이 컴퓨터에서 웹 열기」 로그인 표의 서버 쪽(docs/m8-workplan.md §4.16 · IN126 ·
IN127 · IN150 · IN155).

서버는 in-process HTTP(`test_worker_api.WorkerServer`)이고 시계는 손으로 민다(진짜 sleep 도 벽시계
시한도 없다). HTTP 시험은 루프백에서 온다. 다른 출발 주소는 `App.login_exchange(body, addr)` 에
주소를 직접 넘겨 흉내 낸다(이 컴퓨터의 인터페이스에 없는 문서용 주소 `192.0.2.0/24` ·
`198.51.100.0/24` 를 쓴다 — 어느 컴퓨터에도 묶이지 않는다). 토큰은 실행 중에 만든다.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from remote_ci_monitor.server import ApiError
from test_worker_api import T0, WorkerServer

OTHER = "192.0.2.50"  # 이 컴퓨터가 아닌 주소
SECOND = "198.51.100.7"
THIRD = "198.51.100.8"
BAD = (403, {"code": "ticket_bad"})


@pytest.fixture
def ls(tmp_path):
    s = WorkerServer(tmp_path)
    yield s
    s.close()


def paired_client(s: WorkerServer, name: str = "mbp-kim", host: str = "mbp-host") -> str:
    """짝지은 client 토큰(`paired_host` 가 있다) — 비밀을 돌려주고 `s.tokens` 에 둔다."""
    secret = s.store.add_paired_token(
        name,
        kind="client",
        pool=None,
        pair_id="p-" + name,
        paired_host=host,
        paired_addr=None,
        now=T0,
    )
    s.tokens[name] = secret
    return secret


def ticket_rows(s: WorkerServer) -> dict[str, dict[str, Any]]:
    rows = s.store._conn().execute(
        "SELECT key, value FROM server_state WHERE key LIKE 'login_ticket:%'"
    )
    return {r["key"]: json.loads(r["value"]) for r in rows}


def put(s: WorkerServer, *, kind: str = "admin", name: str = "macmini-web", **kw: Any) -> str:
    """코디네이터 쪽 설치 프로그램처럼 표의 행을 DB 에 직접 쓴다(`from` 기본은 `["local"]`)."""
    ticket = s.store.new_login_ticket()
    s.store.put_login_ticket(
        ticket,
        kind=kind,
        name=name,
        paired_host=kw.get("paired_host", "macmini"),
        sources=kw.get("sources", ["local"]),
        parent=kw.get("parent"),
        now=s.clock.now,
    )
    return ticket


def exchange(s: WorkerServer, ticket: Any) -> tuple[int, Any]:
    """토큰 없이 `POST /api/login` — 루프백에서 온다."""
    return s.req("POST", "/api/login", json_body={"ticket": ticket})


def exchange_from(s: WorkerServer, ticket: Any, addr: str) -> dict[str, Any] | None:
    return s.app.login_exchange({"ticket": ticket}, addr)


def whoami(s: WorkerServer, secret: str) -> tuple[int, Any]:
    return s.req("GET", "/api/whoami", token=secret)


def ask(s: WorkerServer, token: str) -> tuple[int, Any]:
    if token in s.worker_names:
        return s.req("POST", "/worker/login-ticket", token=token, json_body={}, legacy=True)
    return s.req("POST", "/api/login-tickets", token=token, json_body={})


# ── IN126 ────────────────────────────────────────────────────────────────────


def test_in126_a_ticket_is_worth_one_token_and_only_once(ls):
    # (a) 루프백에서 admin 표 → 토큰, whoami 는 admin
    t = put(ls)
    status, doc = exchange(ls, t)
    assert status == 200 and set(doc) == {"token", "name"}, doc
    assert doc["name"] == "macmini-web"
    # M19 — admin 의 `release` 는 설정에서 golive 역할이 있는 저장소들이다. 이 시험 서버의 `app` 은
    # 출시 프로파일이 없으므로 빈 배열이다
    assert [r.name for r in ls.cfg.repos if r.release is not None] == []
    assert whoami(ls, doc["token"])[1] == {
        "name": "macmini-web",
        "admin": True,
        "kind": "admin",
        "release": [],
    }
    # (b) 같은 표를 다시 — 403 이고 답은 하나뿐이다
    assert exchange(ls, t) == BAD
    # 받은 토큰은 43 글자의 토큰이고 표는 아니다
    assert len(doc["token"]) == 43 and not doc["token"].startswith("lt-")
    assert ticket_rows(ls) == {}


def test_in126_the_ticket_value_is_46_characters_and_the_row_holds_a_digest(ls):
    status, doc = ask(ls, "alice")
    assert status == 200, doc
    assert set(doc) == {"ticket", "expires_in"} and doc["expires_in"] == 600
    assert len(doc["ticket"]) == 46 and doc["ticket"].startswith("lt-")
    ((key, row),) = ticket_rows(ls).items()
    assert doc["ticket"] not in key and doc["ticket"] not in json.dumps(row)  # 표 원문은 DB 에 없다
    assert len(key.removeprefix("login_ticket:")) == 64
    assert row["exp"] == T0.timestamp() + 600 and row["parent"] == "alice-laptop"


def test_in126_a_local_only_ticket_is_refused_from_another_address_and_stays_valid(ls):
    # (c) 이 컴퓨터 주소가 아닌 곳에서는 거절되지만 표를 쓴 것으로 치지 않는다
    t = put(ls)
    assert exchange_from(ls, t, OTHER) is None
    assert len(ticket_rows(ls)) == 1
    status, doc = exchange(ls, t)  # 루프백은 이 컴퓨터다
    assert status == 200 and doc["name"] == "macmini-web", doc


def test_in126_a_ticket_dies_after_ten_minutes_and_not_before(ls):
    # (d) 599 초 뒤에는 되고 601 초 뒤에는 안 된다(주입 시계)
    early, late = put(ls, name="a-web"), put(ls, name="b-web")
    ls.clock.advance(599)
    assert exchange(ls, early)[0] == 200
    ls.clock.advance(2)
    assert exchange(ls, late) == BAD
    assert ticket_rows(ls) == {}  # 시한이 지난 행은 만날 때 지운다


def test_in126_a_client_ticket_is_for_the_address_that_asked(ls):
    # (e) 청한 주소에서는 200 이고 토큰의 paired_host 는 청한 토큰의 것이다
    paired_client(ls, "mbp-kim", "mbp-host")
    status, doc = ask(ls, "mbp-kim")
    assert status == 200, doc
    ((_, row),) = ticket_rows(ls).items()
    assert row["kind"] == "client" and row["from"] == ["127.0.0.1"]
    assert row["name"] == "mbp-kim-web" and row["paired_host"] == "mbp-host"
    status, got = exchange(ls, doc["ticket"])
    assert status == 200 and got["name"] == "mbp-kim-web", got
    assert ls.store.token_row("mbp-kim-web").paired_host == "mbp-host"
    assert whoami(ls, got["token"])[1] == {
        "name": "mbp-kim-web",
        "admin": False,
        "kind": "client",
        "release": [],  # M19 — grant 없는 client
    }
    # (f) 다른 주소에서 온 시도는 403 이고 표는 그대로 있다
    status, doc = ask(ls, "mbp-kim")
    assert exchange_from(ls, doc["ticket"], SECOND) is None
    assert len(ticket_rows(ls)) == 1
    assert exchange(ls, doc["ticket"])[0] == 200


def test_in126_a_body_without_a_good_ticket_gets_the_same_403_as_any_other_refusal(ls):
    # (g) 본문 `{}` · 꼴이 틀린 표 · 모양이 틀린 JSON 도 같은 답이다(익명 쓰기 표가 안 바뀐다)
    for body in ({}, {"ticket": "x"}, {"ticket": 5}, {"ticket": None}, [1], "ticket", None):
        raw = json.dumps(body).encode()
        status, _headers, payload = ls.req(
            "POST", "/api/login", body=raw, headers={"Content-Type": "application/json"}, raw=True
        )
        assert (status, json.loads(payload)) == BAD, (body, status, payload)
    status, _headers, payload = ls.req("POST", "/api/login", body=b"", raw=True)
    assert (status, json.loads(payload)) == BAD  # 본문이 아예 없어도 같다
    # 시도가 많아도 표는 늘지 않고 줄지 않는다
    t = put(ls)
    assert exchange(ls, "lt-" + "A" * 43) == BAD
    assert len(ticket_rows(ls)) == 1
    assert exchange(ls, t)[0] == 200


def test_in126_h_every_entry_of_from_counts_not_only_the_first(ls):
    # (h) from: ["local", 둘째 주소] — 둘째 주소는 되고 셋째 주소는 안 된다
    t1 = put(ls, name="one-web", sources=["local", SECOND])
    t2 = put(ls, name="two-web", sources=["local", SECOND])
    got = exchange_from(ls, t1, SECOND)
    assert got is not None and got["name"] == "one-web"
    assert exchange_from(ls, t2, THIRD) is None
    assert exchange_from(ls, t2, OTHER) is None
    assert len(ticket_rows(ls)) == 1  # 틀린 주소의 시도는 표를 쓴 것이 아니다
    assert exchange(ls, t2)[0] == 200  # 루프백은 local 이다


# ── IN127 ────────────────────────────────────────────────────────────────────


def count(s: WorkerServer) -> int:
    return len(ticket_rows(s))


def test_in127_who_may_ask_for_a_ticket(ls):
    # /api/login-tickets: client · admin 200, worker 403, 토큰 없음 401
    assert ask(ls, "alice")[0] == 200
    status, doc = ask(ls, "admin")
    assert status == 200, doc
    kinds = sorted(r["kind"] for r in ticket_rows(ls).values())
    assert kinds == ["admin", "client"]  # 청한 토큰을 따른다
    status, doc = ls.req("POST", "/api/login-tickets", token="build-02", json_body={})
    assert (status, doc["error"]) == (403, "worker tokens cannot use the client API")
    assert count(ls) == 2  # 거절은 표를 만들지 않는다
    assert ls.req("POST", "/api/login-tickets", json_body={})[0] == 401
    assert ls.req("POST", "/api/login-tickets", token="not-a-token", json_body={})[0] == 401
    # /worker/login-ticket: worker 200, client · admin 403, 토큰 없음 401
    status, doc = ask(ls, "build-02")
    assert status == 200 and len(doc["ticket"]) == 46, doc
    kinds = sorted(r["kind"] for r in ticket_rows(ls).values())
    assert kinds == ["admin", "client", "client"]  # 워커가 청한 표도 client 다
    before = count(ls)
    for who in ("alice", "admin"):
        status, doc = ls.req("POST", "/worker/login-ticket", token=who, json_body={}, legacy=True)
        assert (status, doc["error"]) == (403, "worker token required"), who
    assert ls.req("POST", "/worker/login-ticket", json_body={}, legacy=True)[0] == 401
    assert count(ls) == before  # 거절은 표를 만들지 않는다


def test_in127_a_worker_ticket_names_the_worker_and_is_a_client_ticket(ls):
    status, doc = ask(ls, "build-02")
    assert status == 200, doc
    ((_, row),) = ticket_rows(ls).items()
    assert (row["kind"], row["name"], row["parent"]) == ("client", "build-02-web", "build-02")
    assert row["from"] == ["127.0.0.1"] and row["exp"] == T0.timestamp() + 600
    # 워커 토큰은 `/api/*` 를 못 부르고 그 표로 얻은 토큰은 `/worker/*` 를 못 부른다
    status, got = exchange(ls, doc["ticket"])
    assert status == 200, got
    assert (
        ls.req("POST", "/worker/login-ticket", token=got["token"], json_body={}, legacy=True)[0]
        == 403
    )


def test_in127_a_token_has_at_most_five_live_tickets(ls):
    tickets = [ask(ls, "alice")[1]["ticket"] for _ in range(6)]
    rows = ticket_rows(ls)
    assert len(rows) == 5 and all(r["parent"] == "alice-laptop" for r in rows.values())
    assert exchange(ls, tickets[0]) == BAD  # 가장 오래된 표가 밀려났다
    assert exchange(ls, tickets[5])[0] == 200
    # 다른 토큰의 표는 세지 않는다
    for _ in range(5):
        ask(ls, "bob")
    ask(ls, "alice")
    assert sorted({r["parent"] for r in ticket_rows(ls).values()}) == ["alice-laptop", "bob-desk"]
    assert len([r for r in ticket_rows(ls).values() if r["parent"] == "bob-desk"]) == 5
    # 시한이 지난 표는 새 표를 만들 때 지워진다
    ls.clock.advance(601)
    ask(ls, "alice")
    assert count(ls) == 1


# ── IN150 ────────────────────────────────────────────────────────────────────


def test_in150_one_browser_token_per_computer_the_second_exchange_replaces_the_first(ls):
    paired_client(ls, "mbp-kim", "mbp-host")
    first = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]
    second = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]
    rows = [t for t in ls.store.list_tokens() if t.name.startswith("mbp-kim-web")]
    assert [t.name for t in rows] == ["mbp-kim-web"]
    assert whoami(ls, first["token"])[0] == 401
    assert whoami(ls, second["token"])[0] == 200


def test_in150_a_revoked_browser_token_is_taken_back_by_its_own_computer(ls):
    paired_client(ls, "mbp-kim", "mbp-host")
    first = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]
    ls.store.revoke_token("mbp-kim-web", ls.clock.now)  # 이름은 폐기된 뒤에도 못 쓴다 — 자기 행이다
    again = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]
    assert again["name"] == "mbp-kim-web"
    assert ls.store.token_row("mbp-kim-web").revoked_at is None
    assert whoami(ls, first["token"])[0] == 401 and whoami(ls, again["token"])[0] == 200


def test_in150_a_hand_made_token_with_the_same_name_is_never_touched(ls):
    # (b) 운영자가 손으로 만든 client 토큰 `<이름>-web`(paired_host 없음)
    paired_client(ls, "mbp-kim", "mbp-host")
    hand = ls.store.add_token("mbp-kim-web", now=T0)
    before = ls.store.token_row("mbp-kim-web")
    got = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]
    assert got["name"] == "mbp-kim-web-2"
    assert whoami(ls, hand)[0] == 200  # 손으로 만든 토큰은 여전히 산다
    assert ls.store.token_row("mbp-kim-web") == before  # 행도 그대로다(sha256 포함)
    assert whoami(ls, got["token"])[0] == 200
    # 다시 교환하면 `-2` 가 자기 행이라 새 비밀을 받는다 — `-3` 이 생기지 않는다
    again = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]
    assert again["name"] == "mbp-kim-web-2" and whoami(ls, got["token"])[0] == 401
    assert [t.name for t in ls.store.list_tokens() if t.name.startswith("mbp-kim-web")] == [
        "mbp-kim-web",
        "mbp-kim-web-2",
    ]


def test_in150_a_hand_made_token_of_another_kind_is_not_ours_either(ls):
    # 같은 이름의 admin 토큰(kind 가 다르다)도 건드리지 않는다
    paired_client(ls, "mbp-kim", "mbp-host")
    ls.store.add_token("mbp-kim-web", admin=True, now=T0)
    got = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]
    assert got["name"] == "mbp-kim-web-2"
    assert ls.store.token_row("mbp-kim-web").admin is True


def test_in150_a_worker_without_a_paired_host_still_keeps_one_browser_token(ls):
    first = exchange(ls, ask(ls, "build-02")[1]["ticket"])[1]
    second = exchange(ls, ask(ls, "build-02")[1]["ticket"])[1]
    assert first["name"] == second["name"] == "build-02-web"
    assert whoami(ls, first["token"])[0] == 401 and whoami(ls, second["token"])[0] == 200
    assert [t.name for t in ls.store.list_tokens() if t.name.startswith("build-02-web")] == [
        "build-02-web"
    ]


# ── IN155 ────────────────────────────────────────────────────────────────────


def test_in155_a_browser_token_dies_with_the_token_that_asked(ls):
    # (a) 부모를 폐기하면 브라우저 토큰도 401 이고 그 행의 revoked_at 은 손대지 않았다
    got = exchange(ls, ask(ls, "build-02")[1]["ticket"])[1]
    assert whoami(ls, got["token"])[0] == 200
    assert ls.store.revoke_token("build-02", ls.clock.now) is True
    assert whoami(ls, got["token"])[0] == 401
    assert ls.store.token_row("build-02-web").revoked_at is None


def test_in155_a_browser_token_whose_parent_row_is_gone_is_dead(ls):
    # (b) 부모의 행이 없는 DB
    got = exchange(ls, ask(ls, "build-03")[1]["ticket"])[1]
    assert whoami(ls, got["token"])[0] == 200
    ls.store._conn().execute("DELETE FROM tokens WHERE name = ?", ("build-03",))
    assert whoami(ls, got["token"])[0] == 401


def test_in155_a_coordinators_own_admin_browser_token_has_no_parent_and_lives(ls):
    # (c) 부모가 없는 admin 브라우저 토큰
    got = exchange(ls, put(ls))[1]
    assert whoami(ls, got["token"])[0] == 200
    ls.store.revoke_token("macmini-admin", ls.clock.now)  # 다른 토큰의 폐기는 상관없다
    assert whoami(ls, got["token"])[0] == 200


def test_in155_the_parent_check_follows_a_chain_of_browser_tokens(ls):
    paired_client(ls, "mbp-kim", "mbp-host")
    child = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]  # mbp-kim-web
    grand = exchange(ls, ask(ls, child["token"])[1]["ticket"])[1]  # mbp-kim-web-web
    assert grand["name"] == "mbp-kim-web-web"
    assert whoami(ls, grand["token"])[0] == 200
    ls.store.revoke_token("mbp-kim", ls.clock.now)
    assert whoami(ls, child["token"])[0] == 401
    assert whoami(ls, grand["token"])[0] == 401


# ══ 격리 검토 1라운드(batch-2): 부모는 이름이 아니라 그 토큰 자체다 ═══════════════════════════


def repair(s: WorkerServer, name: str = "mbp-kim", host: str = "new-host", *, replace: bool = True):
    """같은 이름으로 다시 짝짓는다(`rcm pair --replace`). 새 비밀과 `pair_id` 가 같은 행에 든다."""
    return s.store.add_paired_token(
        name,
        kind="client",
        pool=None,
        pair_id="p2-" + name,
        paired_host=host,
        paired_addr=None,
        now=s.clock.now,
        replace=replace,
    )


def test_in155_a_browser_token_does_not_come_back_when_its_parents_name_is_paired_again(ls):
    # Opus #1 · Sonnet L23: 폐기 → 같은 이름 `--replace` — 새 토큰은 앞 토큰이 아니다
    paired_client(ls, "mbp-kim", "mbp-host")
    got = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]
    assert whoami(ls, got["token"])[0] == 200
    ls.store.revoke_token("mbp-kim", ls.clock.now)
    assert whoami(ls, got["token"])[0] == 401
    repair(ls)
    assert whoami(ls, got["token"])[0] == 401  # 잃어버린 노트북의 브라우저 토큰이 되살아나지 않는다


def test_in155_replacing_the_parent_kills_the_browser_token_even_without_a_revoke(ls):
    paired_client(ls, "mbp-kim", "mbp-host")
    got = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]
    repair(ls)
    assert whoami(ls, got["token"])[0] == 401


def test_in155_a_child_dies_when_its_browser_parent_is_issued_again(ls):
    paired_client(ls, "mbp-kim", "mbp-host")
    parent = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]
    child = exchange(ls, ask(ls, parent["token"])[1]["ticket"])[1]
    assert whoami(ls, child["token"])[0] == 200
    again = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]  # 같은 이름에 새 비밀
    assert again["name"] == parent["name"] and whoami(ls, again["token"])[0] == 200
    assert whoami(ls, parent["token"])[0] == 401
    assert whoami(ls, child["token"])[0] == 401  # 부모 이름의 행은 살아 있지만 그 토큰이 아니다


def test_in155_a_ticket_made_before_the_parent_was_replaced_makes_no_token(ls):
    # Opus #8 · Sonnet L16: 옛 표는 새 행을 만들지도 되살리지도 못한다
    paired_client(ls, "mbp-kim", "mbp-host")
    old = ask(ls, "mbp-kim")[1]["ticket"]
    repair(ls)
    assert exchange(ls, old) == BAD
    assert ls.store.token_row("mbp-kim-web") is None
    # 폐기한 부모의 표도 같다
    paired_client(ls, "other-kim", "other-host")
    late = ask(ls, "other-kim")[1]["ticket"]
    ls.store.revoke_token("other-kim", ls.clock.now)
    assert exchange(ls, late) == BAD
    assert ls.store.token_row("other-kim-web") is None


def test_in155_a_ticket_past_the_depth_limit_is_refused_not_given_dead(ls):
    # Sonnet L28: 깊이 상한을 넘는 사슬의 표 교환은 403 이다 — 나자마자 죽은 토큰을 주지 않는다
    current = paired_client(ls, "mbp-kim", "mbp-host")
    accepted = 0
    for _ in range(12):
        status, doc = ask(ls, current)
        assert status == 200, doc
        status, got = exchange(ls, doc["ticket"])
        if status != 200:
            assert (status, got) == BAD
            break
        assert whoami(ls, got["token"])[0] == 200, "교환이 죽은 토큰을 돌려줬다"
        current = got["token"]
        accepted += 1
    else:
        pytest.fail("사슬이 끝없이 이어진다")
    assert 1 <= accepted <= 9


def test_in155_the_parents_digest_never_leaves_the_database(ls):
    seen: list[str] = []
    ls.app.log = seen.append  # type: ignore[method-assign]
    paired_client(ls, "mbp-kim", "mbp-host")
    sha = ls.store._conn().execute("SELECT sha256 FROM tokens WHERE name='mbp-kim'").fetchone()[0]
    status, issued = ask(ls, "mbp-kim")
    status2, got = exchange(ls, issued["ticket"])
    assert status == status2 == 200
    for text in (json.dumps(issued), json.dumps(got), "\n".join(seen)):
        assert sha not in text
    assert sha not in json.dumps(ls.req("GET", "/api/status")[1])


def test_in150_a_paired_clients_own_token_is_never_taken_as_a_browser_row(ls):
    # Opus #6: 같은 컴퓨터에서 짝지은 client `mini-web`(pair_id 가 있다)은 우리 행이 아니다
    paired_client(ls, "mini", "one-host")
    mine = paired_client(ls, "mini-web", "one-host")
    got = exchange(ls, ask(ls, "mini")[1]["ticket"])[1]
    assert got["name"] == "mini-web-2"
    assert whoami(ls, mine)[0] == 200


def test_in126_two_threads_exchanging_one_ticket_get_one_token(ls):
    import threading

    ticket = ask(ls, "alice")[1]["ticket"]
    results: list[int] = []
    gate = threading.Barrier(6)

    def go() -> None:
        gate.wait()
        results.append(exchange(ls, ticket)[0])

    threads = [threading.Thread(target=go) for _ in range(6)]
    for t in threads:
        t.start()
    for t in threads:
        t.join(timeout=30)
    assert sorted(results) == [200, 403, 403, 403, 403, 403]


def test_in126_a_deeply_nested_body_is_the_same_403_and_leaves_no_error(ls):
    # Opus #5 · Sonnet L13: 500 이 아니고 `last_error` 도 남지 않는다
    nested = b"[" * 1024
    status, _h, payload = ls.req(
        "POST", "/api/login", body=nested, headers={"Content-Type": "application/json"}, raw=True
    )
    assert (status, json.loads(payload)) == BAD
    for junk in (b"{", b"\xff\xfe", b"not json"):
        status, _h, payload = ls.req("POST", "/api/login", body=junk, raw=True)
        assert (status, json.loads(payload)) == BAD, junk
    assert ls.app.last_error is None
    # 표를 내는 두 라우트는 500 이 아니라 400 이다
    for path, who in (("/api/login-tickets", "alice"), ("/worker/login-ticket", "build-02")):
        status, _h, payload = ls.req(
            "POST",
            path,
            token=who,
            body=nested,
            headers={"Content-Type": "application/json"},
            raw=True,
        )
        assert status == 400, (path, status, payload)
    assert ls.app.last_error is None
    # 크기 초과 413 은 그대로다
    status, _h, _p = ls.req("POST", "/api/login", body=b"[" * 1025, raw=True)
    assert status == 413


# ══ 격리 검토 2라운드(batch-3): 인증한 토큰과 이름으로 다시 찾은 토큰은 다를 수 있다 ══


def authenticated(s: WorkerServer, secret: str):
    """요청이 인증한 순간의 토큰 행 — 라우트가 `TokenInfo` 로 들고 있는 그것."""
    info = s.store.verify_token(secret)
    assert info is not None
    return info


def no_ticket_row(s: WorkerServer) -> None:
    assert ticket_rows(s) == {}


def test_in155_a_ticket_is_refused_when_the_asking_token_was_replaced_after_it_authenticated(ls):
    # Opus F1 · Sonnet N3: 인증한 낡은 비밀로 본문을 늦게 보내는 사이 `--replace` 가 끝났다
    secret = paired_client(ls, "mbp-kim", "mbp-host")
    old = authenticated(ls, secret)
    repair(ls)
    with pytest.raises(ApiError) as e:
        ls.app.login_ticket_issue(old, "127.0.0.1")
    assert e.value.status == 401
    no_ticket_row(ls)


def test_in155_a_ticket_is_refused_when_a_browser_token_was_issued_again_meanwhile(ls):
    paired_client(ls, "mbp-kim", "mbp-host")
    browser = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]
    old = authenticated(ls, browser["token"])
    exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])  # 같은 이름에 새 비밀
    with pytest.raises(ApiError) as e:
        ls.app.login_ticket_issue(old, "127.0.0.1")
    assert e.value.status == 401
    assert [r["parent"] for r in ticket_rows(ls).values()] == []


def test_in155_a_worker_ticket_is_refused_when_the_worker_token_was_replaced_meanwhile(ls):
    paired = ls.store.add_paired_token(
        "mac-w",
        kind="worker",
        pool=None,
        pair_id="p-w1",
        paired_host="mac-w-host",
        paired_addr=None,
        now=T0,
    )
    ls.tokens["mac-w"] = paired
    old = authenticated(ls, paired)
    ls.store.add_paired_token(
        "mac-w",
        kind="worker",
        pool=None,
        pair_id="p-w2",
        paired_host="mac-w-host",
        paired_addr=None,
        now=ls.clock.now,
        replace=True,
    )
    with pytest.raises(ApiError) as e:
        ls.app.login_ticket_issue(old, "127.0.0.1")
    assert e.value.status == 401
    no_ticket_row(ls)


def test_in155_a_ticket_is_refused_when_the_asking_token_was_revoked_meanwhile(ls):
    secret = paired_client(ls, "mbp-kim", "mbp-host")
    old = authenticated(ls, secret)
    ls.store.revoke_token("mbp-kim", ls.clock.now)
    with pytest.raises(ApiError) as e:
        ls.app.login_ticket_issue(old, "127.0.0.1")
    assert e.value.status == 401
    no_ticket_row(ls)


def test_in155_a_slow_body_cannot_outlive_the_replace_over_real_http(ls):
    # 같은 일을 진짜 HTTP 로: 헤더를 보낸 뒤 본문을 늦게 보내는 사이에 `--replace`
    import http.client
    import threading

    secret = paired_client(ls, "mbp-kim", "mbp-host")
    authed = threading.Event()
    real = ls.app.require_client_token

    def signalling(token):
        got = real(token)
        authed.set()  # 서버가 이 토큰을 인증했다 — 이제 본문을 기다린다
        return got

    ls.app.require_client_token = signalling  # type: ignore[method-assign]
    conn = http.client.HTTPConnection("127.0.0.1", ls.port, timeout=15)
    conn.putrequest("POST", "/api/login-tickets")
    conn.putheader("Authorization", f"Bearer {secret}")
    conn.putheader("Content-Type", "application/json")
    conn.putheader("Content-Length", "2")
    conn.endheaders()
    assert authed.wait(10), "the server never authenticated the request"
    repair(ls)  # 인증은 끝났고 본문은 아직이다 — 그 사이 낡은 토큰이 바뀐다
    conn.send(b"{}")
    resp = conn.getresponse()
    payload = resp.read()
    conn.close()
    assert resp.status == 401, payload
    no_ticket_row(ls)


def test_in155_the_ticket_row_binds_the_authenticated_hash_not_whatever_the_name_holds_now(ls):
    secret = paired_client(ls, "mbp-kim", "mbp-host")
    info = authenticated(ls, secret)
    status, doc = ask(ls, "mbp-kim")
    assert status == 200
    ((_, row),) = ticket_rows(ls).items()
    assert row["parent_sha"] == info.sha256


def test_in150_pairing_over_a_browser_row_name_does_not_inherit_its_parent_mark(ls):
    # Opus F2 · Sonnet N4: 짝지은 토큰이 브라우저 행의 이름을 넘겨받으면 옛 표시가 사라진다
    paired_client(ls, "mbp-kim", "mbp-host")
    got = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]
    assert got["name"] == "mbp-kim-web"
    ls.store.revoke_token("mbp-kim", ls.clock.now)
    new = ls.store.add_paired_token(
        "mbp-kim-web",
        kind="client",
        pool=None,
        pair_id="p-other",
        paired_host="other-host",
        paired_addr=None,
        now=ls.clock.now,
        replace=True,
    )
    assert whoami(ls, new)[0] == 200  # 낡은 `login_parent:` 때문에 나자마자 죽지 않는다
    assert whoami(ls, got["token"])[0] == 401


def test_in155_a_browser_token_with_a_dead_parent_is_not_in_the_device_list(ls):
    # Opus 1라운드 #10: 부모가 죽은 브라우저 토큰은 목록에 살아 있는 것처럼 나오지 않는다
    paired_client(ls, "mbp-kim", "mbp-host")
    got = exchange(ls, ask(ls, "mbp-kim")[1]["ticket"])[1]
    names = lambda: [d["name"] for d in ls.req("GET", "/api/devices", token="admin")[1]["devices"]]  # noqa: E731
    assert "mbp-kim-web" in names()
    ls.store.revoke_token("mbp-kim", ls.clock.now)
    assert whoami(ls, got["token"])[0] == 401
    assert "mbp-kim-web" not in names()
    assert ls.store.token_row("mbp-kim-web").revoked_at is None  # 행은 건드리지 않았다(IN155)
