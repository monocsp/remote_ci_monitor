# ruff: noqa: E501 — 페이지 안에서 도는 JS 조각이 문자열로 길게 들어 있다(한 줄이 한 식이다)
"""M12 PR3 — 워커 절: 진짜 Chrome(CDP)으로 본다(docs/m12-workplan.md §4.7 ~ §4.9).

가짜 서버 층(`/api/status` · `/api/whoami` · `/api/here`)은 `tests/test_web_browser_computer.py` 의 것을 그대로
쓴다 — 답을 붙잡았다 놓는 손잡이(`whoamiHold`)도 거기 있다. 시각은 페이지의 `Date.now` 를 시험이 쥔 시계로
바꿔 손으로 민다. 짧은 고정 지연에 기대지 않는다. Chrome 이 없으면 skip, `RCM_CHROME` 이 있으면 실패다.

폭 · 색 · 움직임 · 표적 크기를 상자로 재는 시험은 `tests/test_web_layout_board.py` 에 있다.
"""

from __future__ import annotations

import copy
import json
from typing import Any

import pytest

from test_server import Server
from test_web_browser import Chrome, pytestmark  # noqa: F401  (Chrome 묶음에 들어간다)
from test_web_browser_computer import (
    GEN,
    GEN_MS,
    HostChrome,
    address_answer,
    lane,
    load,
    multi_doc,
    refetch,
    row_like,
    sample,
    text,
    wait,
)


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    try:
        yield s
    finally:
        s.close()


def running_row(rid: int, **patch: Any) -> dict[str, Any]:
    est = {"elapsed_seconds": 65, "waited_seconds": 0, "stuck": False, "overdue": False}
    base = {
        "state": "running",
        "reason": "running",
        "position": None,
        "estimate": est,
        "started_at": "2026-09-04T00:51:07Z",
    }
    return row_like(rid, **{**base, **patch})


def waiting_row(rid: int, **patch: Any) -> dict[str, Any]:
    est = {"elapsed_seconds": None, "waited_seconds": 7, "stuck": False, "overdue": False}
    base = {"state": "queued", "reason": "waiting_for_lane", "estimate": est}
    return row_like(rid, **{**base, **patch})


def doc_with(lanes: list[dict], queue: list[dict] | None = None, **kw: Any) -> dict[str, Any]:
    st = multi_doc(lanes=lanes, queue=queue or [], **kw)
    return st


def board_text(c: HostChrome) -> str:
    return text(c, "#board")


def lane_lines(c: HostChrome, card: str) -> list[str]:
    return c.eval(
        f"[...document.querySelectorAll('[data-board-card={json.dumps(card)}] [data-board-lane]')].map((e) => e.textContent.replace(/\\s+/g, ' ').trim())"
    )


def test_wb40_wb45_the_board_shows_on_the_queue_view_of_a_multi_machine_server_only(tmp_path, srv):
    single = multi_doc(remote=False)
    multi = multi_doc()
    probe = "(() => { const b = document.querySelector('#board'); if (!b) return null; return {hidden: b.hidden, h: Math.round(b.getBoundingClientRect().height), body: b.querySelector('[data-board-body]').children.length, head: b.querySelector('[data-board-head]').textContent.trim()}; })()"
    with HostChrome(tmp_path / "chrome-wb40", window="1240,1200") as c:
        load(c, srv, {"status": single}, storage={"rcm.token": "tok-alice"})
        got = c.eval(probe)
        assert got == {"hidden": True, "h": 0, "body": 0, "head": ""}, got  # WB40
        # 단일 머신은 세 탭 모두에서 숨어 있다(WB45)
        for h in ("#/store/app", "#/nearby", "#/"):
            c.eval(f"location.hash = {json.dumps(h)}")
            c.frames(2)
            assert c.eval("document.querySelector('#board').hidden") is True, h
        load(c, srv, {"status": multi}, storage={"rcm.token": "tok-alice"})
        assert c.eval("document.querySelector('#board').hidden") is False
        assert c.eval("document.querySelectorAll('#board [data-board-card]').length") == 3
        for h, shown in (("#/store/app", False), ("#/nearby", False), ("#/", True)):
            c.eval(f"location.hash = {json.dumps(h)}")
            c.frames(2)
            wait(c, f"document.querySelector('#board').hidden === {str(not shown).lower()}")
        assert c.page_errors() == []


def test_wb7_wb8_wb43_the_page_keeps_counting_honest_when_the_documents_disagree(tmp_path, srv):
    with HostChrome(tmp_path / "chrome-wb7", window="1240,1200") as c:
        # (a) 어느 레인도 모르는 도는 잡 + (b) 큐에 없는 레인 잡
        lanes = [
            lane(None, 1, "idle"),
            lane("build-01", 1, "busy", job_id=813),
            lane("build-01", 2, "busy", job_id=810),
        ]
        q = [running_row(810, ran_on="build-01", lane=2), running_row(812, ran_on=None)]
        load(
            c,
            srv,
            {"status": doc_with(lanes, q)},
            storage={"rcm.token": "tok-alice"},
            freeze=GEN_MS,
        )
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 2")
        t = board_text(c)
        assert "어느 워커에서 도는지 모르는 작업 1개" in t, t
        assert "#812" not in t and c.eval(
            "!document.querySelector('#board [data-board-goto=\"812\"]')"
        )
        assert any("#813" in x for x in lane_lines(c, "build-01")), lane_lines(c, "build-01")
        assert "undefined" not in t and "NaN" not in t
        head = text(c, "[data-queue-header]")
        assert "2 running" in head or "도는 중 2" in head or " 2 " in head, head
        assert "작업 중 2개" in text(c, "[data-board-head]"), text(c, "[data-board-head]")
        # WB8 — 워커 목록이 null
        bad = copy.deepcopy(doc_with(lanes, q))
        bad["server"]["workers"] = None
        c.eval(f"window.__stub.status = {json.dumps(bad)}")
        refetch(c, bad)
        wait(c, "!!document.querySelector('#board [role=alert][data-error=board]')")
        t = board_text(c)
        assert "워커 목록을 읽지 못했습니다" in t and "워커 없음" not in t, t
        assert c.eval("document.querySelector('#board').hidden") is False
        # WB43 — 큐 조회 실패
        broken = doc_with(
            [
                lane(None, 1, "idle"),
                lane("build-01", 1, "busy", job_id=812),
                lane("linux-01", 1, "idle", "linux"),
            ],
            [],
        )
        for p in broken["pools"]:
            p["queue"] = None
            p["queue_error"] = "boom"
        refetch(c, broken)
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 3")
        t = board_text(c)
        for ok in (
            "큐를 읽지 못해 작업 수를 모릅니다",
            "#812",
            "이 워커 대기: 큐를 읽지 못해 모름",
            "큐를 읽지 못해 기다리는 작업을 셀 수 없습니다",
            "함께 기다리는 작업: 모름",
        ):
            assert ok in t, (ok, t)
        for bad_text in (
            "이 워커만 기다리는 작업 없음",
            "함께 기다리는 작업 없음",
            "아무 워커나 맡을 작업 없음",
            "기다리는 작업 0개",
        ):
            assert bad_text not in t, bad_text
        assert c.page_errors() == []


def test_wb9_a_grace_job_on_a_disconnected_worker_does_not_tick_while_a_live_one_does(
    tmp_path, srv
):
    lanes = [
        lane(None, 1, "idle"),
        lane("build-01", 1, "down", since="2026-09-04T00:49:12Z"),
        lane("linux-01", 1, "busy", "linux", job_id=900),
    ]
    q = [
        running_row(812, ran_on="build-01", lane=1, reason="worker_unreachable_grace"),
        running_row(900, ran_on="linux-01", lane=1),
    ]
    q[1]["pool"] = "linux"
    st = doc_with(lanes, q)
    st["pools"][1]["queue"] = [q[1]]
    st["pools"][0]["queue"] = [q[0]]
    with HostChrome(tmp_path / "chrome-wb9", window="1240,1200") as c:
        load(c, srv, {"status": st}, storage={"rcm.token": "tok-alice"}, freeze=GEN_MS)
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 3")
        t = board_text(c)
        assert "연결 끊김" in t and "다시 켜지면 저절로 이어집니다" in t and "끊겨 기다림" in t, t
        assert "업데이트 중" not in t and "재시작 중" not in t
        grace = "document.querySelector('[data-board-card=build-01] [data-board-lane=\"1\"]')"
        live = "document.querySelector('[data-board-card=linux-01] [data-board-lane=\"1\"]')"
        assert c.eval(f"!{grace}.querySelector('[data-tick]')") is True
        assert c.eval(f"!!{live}.querySelector('[data-tick]')") is True
        before_grace, before_live = c.eval(f"{grace}.textContent"), c.eval(f"{live}.textContent")
        c.eval("window.__stub.clock += 3000")
        wait(c, f"{live}.textContent !== {json.dumps(before_live)}")  # 대조군: 도는 줄은 센다
        assert c.eval(f"{grace}.textContent") == before_grace
        assert c.page_errors() == []


def test_wb20_wb51_wb52_the_cards_read_plainly_and_the_chips_and_links_follow_who_is_looking(
    tmp_path, srv
):
    lanes = [
        lane(None, 1, "idle"),
        lane("build-01", 1, "idle"),
        lane("build-01", 2, "busy", job_id=812),
        lane("linux-01", 1, "held", "linux", hold_code="cpu_busy", hold_detail={"cpu_busy": 92}),
        lane("down-01", 1, "down", since="2026-09-04T00:49:12Z"),
    ]
    st = doc_with(lanes, [running_row(812, ran_on="build-01", lane=2)])
    st["server"]["paused"] = {"since": GEN}
    with HostChrome(tmp_path / "chrome-wb51", window="1240,1400") as c:
        load(
            c,
            srv,
            {"status": st, "here": address_answer(["build-01"])},
            storage={"rcm.token": None},
            freeze=GEN_MS,
        )
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 4")
        cards = c.eval(
            "[...document.querySelectorAll('#board [data-board-card]')].map((e) => [e.dataset.boardCard, e.dataset.state, e.textContent.replace(/\\s+/g, ' ')])"
        )
        by = {n: (s, t) for n, s, t in cards}
        assert (
            by["build-01"][0] == "busy"
            and "작업 중" in by["build-01"][1]
            and "레인 1" in by["build-01"][1]
            and "레인 2" in by["build-01"][1]
        )
        assert (
            by["linux-01"][0] == "held"
            and "바빠서 기다림" in by["linux-01"][1]
            and "92%" in by["linux-01"][1]
        )
        assert by["down-01"][0] == "down" and "다시 켜지면 저절로 이어집니다" in by["down-01"][1]
        assert all("일시정지" in t for _, t in by.values()), "paused server marks every card"
        # WB52 — 「이 컴퓨터(추정)」 는 build-01 카드에만, 예상 대기 자리는 한 줄(M7 PR5 가 채운다)이고 동작 줄은 비어 있다
        chips = c.eval(
            "[...document.querySelectorAll('#board [data-board-card]')].filter((e) => e.textContent.includes('이 컴퓨터')).map((e) => e.dataset.boardCard)"
        )
        assert chips == ["build-01"], chips
        assert "이 컴퓨터(추정)" in by["build-01"][1]
        # M7 PR5 — 펼친 카드마다 `[data-board-expect]` 가 하나이고 `hidden` 이 아니며 줄이 정확히 하나다
        # (대기 잡이 없으면 「예상으로 이 워커에 갈 작업은 없습니다」). 앞 판은 「hidden · 자식 0 · 높이 0」이었다
        slots = c.eval(
            "[...document.querySelectorAll('#board [data-board-card]')].map((card) => { const s = card.querySelectorAll('[data-board-expect]'); const e = s[0]; return [s.length, e.hidden, e.querySelectorAll('.board-line').length, e.getBoundingClientRect().height > 0]; })"
        )
        assert slots and all(s == [1, False, 1, True] for s in slots), slots
        acts = c.eval(
            "[...document.querySelectorAll('#board [data-board-actions]')].map((e) => [e.hidden, e.children.length, e.getBoundingClientRect().height])"
        )
        assert acts and all(a == [True, 0, 0] for a in acts), acts
        assert c.eval("document.querySelector('[data-here-actions]').hidden") is True
        # 토큰이 없으면 관리 링크는 숨어 있다
        assert c.eval("document.querySelector('[data-board-manage]').hidden") is True
        # (b) 관리자 토큰 — 관리 링크는 카드마다 되풀이하지 않고 절 머리에 하나다
        load(
            c,
            srv,
            {"status": st, "here": address_answer(["build-01"])},
            storage={"rcm.token": "tok-admin"},
            freeze=GEN_MS,
        )
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 4")
        wait(c, "!document.querySelector('[data-board-manage]').hidden")
        link = c.eval(
            "((a) => [a.getAttribute('href'), a.textContent.trim(), !!a.closest('.s-h')])(document.querySelector('[data-board-manage]'))"
        )
        assert link == ["#/nearby", "연결된 기기에서 관리", True], link
        assert c.eval("document.querySelectorAll('#board [data-board-card] a').length") == 0
        assert (
            c.eval("document.querySelectorAll('#board [data-board-actions]:not([hidden])').length")
            == 0
        )
        # 영어 화면 — 같은 자리에 비지 않은 문구
        c.eval("document.querySelector('#lang-btn').click()")
        wait(c, "document.querySelector('#board').textContent.includes('disconnected')")
        t = board_text(c)
        assert "working" in t and "waiting (busy)" in t and "Manage in connected devices" in t, t
        assert c.page_errors() == []


def test_wb24_focus_stays_on_the_boards_id_button_after_a_refresh_and_tab_walks_the_page_in_order(
    tmp_path, srv
):
    lanes = [
        lane(None, 1, "idle"),
        lane("build-01", 1, "busy", job_id=812),
        lane("linux-01", 1, "idle", "linux"),
    ]
    q = [
        running_row(812, ran_on="build-01", lane=1, requester={"name": "alice-laptop"}),
        waiting_row(31, target_worker="linux-01"),
    ]
    st = doc_with(lanes, [q[0], q[1]])
    with HostChrome(tmp_path / "chrome-wb24", window="1240,1400") as c:
        load(
            c,
            srv,
            {"status": st},
            storage={"rcm.token": "tok-alice", "rcm.computer": "main:main-01"},
            freeze=GEN_MS,
        )
        wait(c, "!!document.querySelector('#board [data-board-goto=\"812\"]')")
        # 「내 작업」과 보드에 #812 가 함께 있다 — 보드의 것에 초점을 둔다
        c.eval("document.querySelector('#board [data-board-goto=\"812\"]').focus()")
        assert c.eval("document.activeElement.getAttribute('data-board-goto')") == "812"
        refetch(c, st)
        refetch(c, st)
        assert c.eval("document.activeElement.getAttribute('data-board-goto')") == "812"
        assert c.eval("document.activeElement.closest('#board') !== null") is True
        # 조작은 모두 button · a, 양의 tabindex 는 없다
        bad = c.eval(
            "[...document.querySelectorAll('#board *')].filter((e) => (e.matches('[tabindex]') && e.tabIndex > 0) || (e.matches('[onclick],[role=button]') && !e.matches('button,a'))).length"
        )
        assert bad == 0
        # Tab 으로 고르기 줄 → 요약 → 보드 → 큐 를 문서 순서대로 지난다
        c.eval("document.querySelector('#computer-btn').focus()")
        seen = []
        for _ in range(40):
            c.call(
                "Input.dispatchKeyEvent",
                {"type": "keyDown", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9},
            )
            c.call(
                "Input.dispatchKeyEvent",
                {"type": "keyUp", "key": "Tab", "code": "Tab", "windowsVirtualKeyCode": 9},
            )
            where = c.eval(
                "(() => { const a = document.activeElement; const all = [...document.querySelectorAll('*')]; return [all.indexOf(a), a.closest('#board') ? 'board' : a.closest('#queue') ? 'queue' : a.closest('#summary') ? 'summary' : 'other']; })()"
            )
            seen.append(where)
            if where[1] == "queue":
                break
        idx = [w[0] for w in seen]
        assert idx == sorted(idx), seen
        order = [w[1] for w in seen]
        assert "board" in order and order.index("board") < order.index("queue"), order
        # 카드의 접근 이름 — 이름 · 상태 낱말 · 작업 중 수
        tree = c.call("Accessibility.getFullAXTree")["nodes"]
        names = [
            n["name"]["value"]
            for n in tree
            if n.get("role", {}).get("value") == "article" and n.get("name")
        ]
        assert any("build-01" in n and "작업 중" in n and "1개" in n for n in names), names
        # aria-live 는 보드 안에 한 곳뿐
        assert c.eval("document.querySelectorAll('#board [aria-live]').length") == 1
        assert c.eval("document.querySelectorAll('#board [data-tick][aria-live]').length") == 0
        # #id 를 누르면 큐의 그 행이 짚인다
        c.eval("document.querySelector('#board [data-board-goto=\"812\"]').click()")
        wait(c, "!!document.querySelector('tr[data-job=\"812\"].hl')")
        assert c.page_errors() == []


def test_the_live_region_announces_a_worker_dropping_and_coming_back(tmp_path, srv):
    up = doc_with([lane(None, 1, "idle"), lane("build-01", 1, "idle")])
    down = doc_with([lane(None, 1, "idle"), lane("build-01", 1, "down", since=GEN)])
    with HostChrome(tmp_path / "chrome-live", window="1240,1200") as c:
        load(c, srv, {"status": up}, storage={"rcm.token": "tok-alice"})
        assert text(c, "[data-board-live]") == ""
        refetch(c, down)
        wait(
            c,
            "document.querySelector('[data-board-live]').textContent.includes('build-01 연결 끊김')",
        )
        refetch(c, up)
        wait(
            c,
            "document.querySelector('[data-board-live]').textContent.includes('build-01 다시 연결됨')",
        )
        assert (
            c.eval("document.querySelector('[data-board-live]').getAttribute('aria-live')")
            == "polite"
        )
        assert c.page_errors() == []


def test_wb23_a_narrow_card_opens_remembers_and_hides_nothing_when_wide(tmp_path, srv):
    lanes = [lane(None, 1, "idle"), lane("build-01", 1, "busy", job_id=812)]
    st = doc_with(
        lanes,
        [running_row(812, ran_on="build-01", lane=1), waiting_row(5, target_worker="build-01")],
    )
    with HostChrome(tmp_path / "chrome-fold", window="500,1200") as c:
        c.viewport(390, 844, mobile=True)
        load(c, srv, {"status": st}, storage={"rcm.token": "tok-admin", "rcm.board": None})
        card = "document.querySelector('#board [data-board-card=build-01]')"
        wait(c, f"!!{card}")
        assert c.eval(
            f"[{card}.querySelectorAll('[data-board-goto]').length, {card}.querySelectorAll('[data-board-actions]').length, {card}.querySelectorAll('[data-board-expect]').length]"
        ) == [0, 0, 0]
        folded = c.eval(
            f"{card}.querySelector('[data-board-folded]').textContent.replace(/\\s+/g, ' ')"
        )
        assert "gate" in folded and "대기 1개" in folded and "작업 중 1개" not in folded, folded
        c.eval(
            f"(() => {{ const b = {card}.querySelector('[data-board-toggle]'); b.focus(); b.click(); }})()"
        )
        wait(
            c,
            f"{card}.querySelector('[data-board-toggle]').getAttribute('aria-expanded') === 'true'",
        )
        assert c.eval(f"{card}.querySelectorAll('[data-board-goto]').length") >= 1
        assert json.loads(c.eval("localStorage.getItem('rcm.board')")) == {"build-01": True}
        assert c.eval("document.activeElement.getAttribute('data-board-toggle')") == "build-01"
        # 다시 열어도 펼쳐 있다
        load(c, srv, {"status": st}, storage={"rcm.token": "tok-admin"})
        wait(
            c,
            f"!!{card} && {card}.querySelector('[data-board-toggle]').getAttribute('aria-expanded') === 'true'",
        )
        # 넓어지면 모두 펼쳐지고 펼침 단추가 없다
        c.viewport(1280, 900)
        wait(c, "document.querySelectorAll('#board [data-board-toggle]').length === 0")
        assert c.eval("document.querySelectorAll('#board [data-board-expect]').length") == 2
        assert c.page_errors() == []


def test_the_board_hides_nothing_in_the_summary_and_shares_the_pressure_memory(tmp_path, srv):
    st = doc_with([lane(None, 1, "idle"), lane("build-01", 1, "idle")])
    with HostChrome(tmp_path / "chrome-mem", window="1240,1200") as c:
        load(
            c,
            srv,
            {"status": st},
            storage={"rcm.token": "tok-alice", "rcm.computer": "worker:build-01"},
        )
        wait(c, "!!document.querySelector('#board [data-board-card=build-01] [data-board-load]')")
        board_load = text(c, "#board [data-board-card=build-01] [data-board-load]")
        assert "부하" in board_load and "CPU 90%" in board_load, board_load
        assert (
            c.eval(
                "document.querySelector('#board [data-board-card=build-01] [data-board-load]').dataset.verdict"
            )
            == "busy"
        )
        assert c.eval(
            "!!document.querySelector('#board [data-board-card=build-01] [data-board-load] b.warn')"
        )
        assert "CPU 10%" not in board_load
        assert "CPU 90%" in text(c, "[data-pressure]")
        # 로컬 카드는 로컬 표본
        assert "CPU 10%" in text(c, "#board [data-board-card=main-01] [data-board-load]")
        assert sample("x", "worker", 1)["name"] == "x"
        assert c.page_errors() == []


# ── 앞 묶음의 검토가 남긴 것: 늦은 401 이 다른 탭이 방금 넣은 토큰을 지우지 못한다 ──

NEARBY_STUB_JS = r"""
(() => {
  const ok = (body) => Promise.resolve({ ok: true, status: 200, body });
  window.__held = [];
  window.rcmNearbyApi = {
    nearby: () => new Promise((res) => window.__held.push(res)),
    windows: () => ok({ windows: [] }), devices: () => ok({ devices: [] }),
    search: () => ok({}), open: () => ok({}), cancel: () => ok({}), removeDevice: () => ok({}),
  };
})();
"""

STORE_HOLD_JS = r"""
(() => {
  const ok = (body) => Promise.resolve({ ok: true, status: 200, body });
  const setup = { required: 1, present: 1, verified: 1, complete: true, missing: [] };
  const doc = { name: "app", url: "git@example.invalid:app.git",
    profile: { default_branch: "main", tag: "prod/{version}-{build}", build_number_policy: "manual",
      plan_max_age_minutes: 30, driver: null, listing: null, secrets_dir_env: "APP_SECRETS",
      presets: { plan: "release-plan", upload: "release-upload", review: "release-review", gate: null, qa: null, dev: null } },
    setup, mirror: { path: "/srv/m", age_seconds: 5, fetched_at: new Date().toISOString() },
    branches: { main: "a".repeat(40), dev: "b".repeat(40), main_in_dev: true } };
  const secrets = { dir_env: "APP_SECRETS", items: [{ name: "GH_TOKEN", kind: "value", optional: false, verify: "github",
    present: true, size: null, fingerprint: "ghp", verified_at: "2026-09-17T12:03:00Z", verify_error: null }] };
  window.__held = [];
  window.rcmStoreApi = {
    repos: () => ok({ repos: [{ name: "app", release: true, setup }] }),
    repo: () => ok(doc), secrets: () => ok(secrets),
    verify: () => ok(secrets),
    fetchRemote: () => new Promise((res) => window.__held.push(res)),
    versions: () => ok({ live: { ios: null, android: null, from_plan_job: null }, hints: { ios: null, android: null }, ttl_hours: 24, drafts: [], history: [] }),
  };
})();
"""

OTHER_TAB = "(() => { localStorage.setItem('rcm.token', 'tok-bc'); window.dispatchEvent(new StorageEvent('storage', {key: 'rcm.token', newValue: 'tok-bc'})); })()"


def token_state(c: HostChrome) -> tuple[str | None, str]:
    return c.eval("localStorage.getItem('rcm.token')"), text(c, "#tok-btn")


def test_a_late_401_from_the_nearby_tab_does_not_erase_the_token_another_tab_just_stored(
    tmp_path, srv
):
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-late-nearby", window="1240,1000") as c:
        c.call("Page.addScriptToEvaluateOnNewDocument", {"source": NEARBY_STUB_JS})
        load(c, srv, {"status": st}, storage={"rcm.token": "tok-admin"})
        wait(c, "document.querySelector('#tok-btn').textContent.includes('macmini-admin')")
        c.eval("location.hash = '#/nearby'")
        wait(c, "window.__held.length >= 1")
        c.eval(OTHER_TAB)
        wait(c, "document.querySelector('#tok-btn').textContent.includes('build-01-client')")
        c.eval(
            "window.__held.splice(0).forEach((res) => res({ ok: false, status: 401, body: null }))"
        )
        c.frames(3)
        tok, label = token_state(c)
        assert tok == "tok-bc" and "build-01-client" in label, (tok, label)
        assert c.page_errors() == []


def test_a_late_401_from_a_store_action_does_not_erase_the_token_another_tab_just_stored(
    tmp_path, srv
):
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-late-store", window="1240,1000") as c:
        c.call("Page.addScriptToEvaluateOnNewDocument", {"source": STORE_HOLD_JS})
        load(c, srv, {"status": st}, storage={"rcm.token": "tok-admin"})
        wait(c, "document.querySelector('#tok-btn').textContent.includes('macmini-admin')")
        c.eval("location.hash = '#/store/app/status'")
        wait(
            c,
            "!!document.querySelector('[data-fetch-remote]') && !document.querySelector('[data-fetch-remote]').disabled",
        )
        c.eval("document.querySelector('[data-fetch-remote]').click()")
        wait(c, "window.__held.length === 1")
        c.eval(OTHER_TAB)
        wait(c, "document.querySelector('#tok-btn').textContent.includes('build-01-client')")
        c.eval(
            "window.__held.splice(0).forEach((res) => res({ ok: false, status: 401, body: { error: 'token' } }))"
        )
        c.frames(3)
        tok, label = token_state(c)
        assert tok == "tok-bc" and "build-01-client" in label, (tok, label)
        assert c.page_errors() == []


def test_a_late_401_from_a_shelf_delete_does_not_erase_the_token_another_tab_just_stored(
    tmp_path, srv
):
    st = multi_doc()
    recent = st["pools"][0]["recent"][0]
    recent.update(keep=True, shelf={"state": "active"})
    with HostChrome(tmp_path / "chrome-late-shelf", window="1240,1400") as c:
        load(c, srv, {"status": st}, storage={"rcm.token": "tok-admin"})
        wait(c, "document.querySelector('#tok-btn').textContent.includes('macmini-admin')")
        c.eval("window.confirm = () => true")
        if not c.eval("!!document.querySelector('[data-shelf-delete]')"):
            c.eval(f"document.querySelector('[data-rtoggle=\"{recent['id']}\"]').click()")
        wait(c, "!!document.querySelector('[data-shelf-delete]')")
        c.eval(
            "(() => { const f = window.fetch; window.fetch = (u, o) => (String(u).includes('/shelf/') && o && o.method === 'DELETE')"
            " ? new Promise((res) => { window.__heldShelf = () => res(new Response('{}', { status: 401 })); }) : f(u, o); })()"
        )
        c.eval("document.querySelector('[data-shelf-delete]').click()")
        wait(c, "!!window.__heldShelf")
        c.eval(OTHER_TAB)
        wait(c, "document.querySelector('#tok-btn').textContent.includes('build-01-client')")
        c.eval("window.__heldShelf()")
        c.frames(3)
        tok, label = token_state(c)
        assert tok == "tok-bc" and "build-01-client" in label, (tok, label)
        assert c.page_errors() == []


def test_the_header_drops_the_old_name_the_moment_another_tab_changes_the_token(tmp_path, srv):
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-old-name", window="1240,1000") as c:
        load(c, srv, {"status": st, "whoamiHold": ["tok-bc"]}, storage={"rcm.token": "tok-alice"})
        wait(c, "document.querySelector('#tok-btn').textContent.includes('alice-laptop')")
        c.eval(OTHER_TAB)
        wait(c, "window.__stub.whoamiTokens.includes('tok-bc')")  # 확인이 시작됐고 아직 붙잡혀 있다
        label = text(c, "#tok-btn")
        assert "alice-laptop" not in label, label
        c.eval("window.__stub.releaseWhoami('tok-bc')")
        wait(c, "document.querySelector('#tok-btn').textContent.includes('build-01-client')")
        assert c.page_errors() == []


def test_wb18_wb21_waiting_jobs_nobody_owns_stay_off_the_cards_and_a_deleted_worker_just_disappears(
    tmp_path, srv
):
    eligible = [{"worker": w, "state": "eligible", "code": "ok"} for w in ("build-01", "linux-01")]
    eight = [{"worker": f"w-{i}", "state": "eligible", "code": "ok"} for i in range(8)]
    q = [
        waiting_row(1, position=1, placement="pool"),
        waiting_row(2, position=2, placement="capable", placement_detail=eligible),
        waiting_row(3, position=3, placement="capable", reason="no_capable_machine"),
        waiting_row(4, position=4, placement="capable", placement_detail=eight),
    ]
    st = doc_with(
        [lane(None, 1, "idle"), lane("build-01", 1, "idle"), lane("linux-01", 1, "idle", "linux")],
        q,
    )
    gone = doc_with([lane(None, 1, "idle"), lane("linux-01", 1, "idle", "linux")], [])
    with HostChrome(tmp_path / "chrome-wb18", window="1240,1200") as c:
        load(c, srv, {"status": st}, storage={"rcm.token": "tok-alice"})
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 3")
        t = board_text(c)
        assert "default 풀 · 함께 기다리는 작업 1개" in t, t  # (a)
        assert "아무 워커나 맡을 작업 2개 · 할 수 있는 워커 10대 이상" in t, t  # (b) · (d)
        assert "할 수 있는 워커가 없는 작업 1개" in t, t  # (c)
        on_cards = c.eval(
            "[...document.querySelectorAll('#board [data-board-card] [data-board-goto]')].map((e) => e.dataset.boardGoto)"
        )
        assert on_cards == [], on_cards  # 어느 것도 후보 카드의 「이 워커를 기다리는 작업」에 없다
        # WB21 — 다음 읽기에서 build-01 이 목록에서 빠진다
        refetch(c, gone)
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 2")
        t = board_text(c)
        assert "build-01" not in t and "삭제 중" not in t and "deleting" not in t.lower(), t
        assert c.page_errors() == []


def test_wb24_a_late_401_from_cancelling_a_job_does_not_erase_the_token_another_tab_just_stored(
    tmp_path, srv
):
    st = multi_doc(
        queue=[running_row(812, ran_on="build-01", lane=1, requester={"name": "alice-laptop"})]
    )
    st["server"]["workers"][0].update(state="busy", job_id=812)
    with HostChrome(tmp_path / "chrome-late-cancel", window="1240,1400") as c:
        load(c, srv, {"status": st}, storage={"rcm.token": "tok-alice"})
        wait(c, "document.querySelector('#tok-btn').textContent.includes('alice-laptop')")
        wait(c, "!!document.querySelector('[data-cancel=\"812\"]')")
        c.eval(
            "(() => { const f = window.fetch; window.fetch = (u, o) => (String(u).includes('/cancel') && o && o.method === 'POST')"
            " ? new Promise((res) => { window.__heldCancel = () => res(new Response('{}', { status: 401 })); }) : f(u, o); })()"
        )
        c.eval("document.querySelector('[data-cancel=\"812\"]').click()")
        wait(c, "document.querySelector('#cancel-dialog').open")
        c.eval("document.querySelector('[data-cancel-go]').click()")
        wait(c, "!!window.__heldCancel")
        c.eval(OTHER_TAB)
        wait(c, "document.querySelector('#tok-btn').textContent.includes('build-01-client')")
        c.eval("window.__heldCancel()")
        c.frames(3)
        tok, label = token_state(c)
        assert tok == "tok-bc" and "build-01-client" in label, (tok, label)
        assert c.page_errors() == []


NEARBY_SEARCH_JS = r"""
(() => {
  const ok = (body) => Promise.resolve({ ok: true, status: 200, body });
  window.__held = [];
  window.rcmNearbyApi = {
    nearby: () => ok({ devices: [], search: null, advertise: { on: true } }),
    windows: () => ok({ windows: [] }), devices: () => ok({ devices: [] }),
    search: () => new Promise((res) => window.__held.push(res)),
    open: () => ok({}), cancel: () => ok({}), removeDevice: () => ok({}),
  };
})();
"""


def test_a_late_401_on_the_nearby_search_does_not_leave_the_search_button_stuck(tmp_path, srv):
    tokens = {
        "tok-admin": {"name": "macmini-admin", "admin": True, "kind": "admin"},
        "tok-bc": {"name": "other-admin", "admin": True, "kind": "admin"},
    }
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-late-search", window="1240,1000") as c:
        c.call("Page.addScriptToEvaluateOnNewDocument", {"source": NEARBY_SEARCH_JS})
        load(c, srv, {"status": st, "tokens": tokens}, storage={"rcm.token": "tok-admin"})
        wait(c, "document.querySelector('#tok-btn').textContent.includes('macmini-admin')")
        c.eval("location.hash = '#/nearby'")
        wait(
            c,
            "!!document.querySelector('[data-nearby-search]') && !document.querySelector('[data-nearby-search]').disabled",
        )
        c.eval("document.querySelector('[data-nearby-search]').click()")
        wait(
            c,
            "window.__held.length === 1 && document.querySelector('[data-nearby-search]').disabled",
        )
        c.eval(OTHER_TAB)
        wait(c, "document.querySelector('#tok-btn').textContent.includes('other-admin')")
        c.eval(
            "window.__held.splice(0).forEach((res) => res({ ok: false, status: 401, body: null }))"
        )
        wait(
            c,
            "!!document.querySelector('[data-nearby-search]') && !document.querySelector('[data-nearby-search]').disabled",
        )
        tok, label = token_state(c)
        assert tok == "tok-bc" and "other-admin" in label, (tok, label)
        assert c.page_errors() == []


# 근처 기기의 늦은 401(2라운드 확인 3 · 7): 멈춘 것은 풀고, 새 토큰이 연 대화상자는 건드리지 않는다.
# 스텁 모드: window(첫 `GET /pair` 를 붙잡는다) · send(`POST /pair` 를 붙잡는다) · list(첫 목록 읽기를 붙잡는다)
NEARBY_LATE_JS = r"""
(() => {
  const mode = "__MODE__";
  const iso = (s) => new Date(Date.now() + s * 1000).toISOString().replace(/\.\d{3}Z$/, "Z");
  const ok = (body) => Promise.resolve({ ok: true, status: 200, body });
  const K = "a".repeat(32);
  const dev = { id: K, short: "aaaaaa", name: "mbp-kim", os: "macOS 15.2", version: "0.15.0", role: "worker",
    addrs: ["192.0.2.20"], via: ["direct"], first_seen: iso(-300), last_seen: iso(-2), stale: false,
    name_taken: false, changed_since_first: [], window: null };
  const win = (state) => ({ id: "a1b2c3d4e5f60718", kind: "worker", pool: null, name: "mbp-kim", opened_by: "x",
    opened_at: iso(0), expires_at: iso(600), closed_at: null, state: state, reason: null,
    paired: state === "used" ? { name: "mbp-kim", at: iso(0) } : null, knock_id: K });
  window.__held = []; window.__calls = [];
  const count = (n) => window.__calls.filter((x) => x === n).length;
  window.rcmNearbyApi = {
    nearby: () => {
      window.__calls.push("nearby");
      if (mode === "list" && count("nearby") === 1) return new Promise((res) => window.__held.push(res));
      return ok({ v: 1, advertise: { on: true, name: "m", error: null }, search: null, devices: [dev], devices_truncated: 0,
        viewers: { recorded: false, since: iso(-60), evicted: 0, rows: [] } });
    },
    windows: () => {
      window.__calls.push("windows");
      if (mode === "window" && count("windows") === 1) return new Promise((res) => window.__held.push(res));
      return ok({ windows: [win(mode === "window" ? "used" : "open")] });
    },
    devices: () => ok({ v: 1, generated_at: iso(0), devices: [] }),
    open: () => {
      window.__calls.push("open");
      if (mode === "send" && count("open") === 1) return new Promise((res) => window.__held.push(res));
      return ok({ id: "a1b2c3d4e5f60718", kind: "worker", pool: null, name: "mbp-kim", replace: false, code: null,
        knock_id: K, urls: [], opened_at: iso(0), expires_at: iso(600), presets_count: 1, warnings: [] });
    },
    search: () => ok({}), cancel: () => ok({}), removeDevice: () => ok({}),
  };
})();
"""
LATE_TOKENS = {
    "tok-admin": {"name": "macmini-admin", "admin": True, "kind": "admin"},
    "tok-bc": {"name": "other-admin", "admin": True, "kind": "admin"},
}
LATE_CODE = "kmnpq-rs2tv"
LATE_DIALOG = "document.getElementById('nearby-dialog')"


def late_nearby_page(c: HostChrome, srv: Server, mode: str) -> None:
    c.call(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": NEARBY_LATE_JS.replace("__MODE__", mode)},
    )
    load(
        c,
        srv,
        {"status": multi_doc(), "tokens": LATE_TOKENS},
        storage={"rcm.token": "tok-admin"},
    )
    wait(c, "document.querySelector('#tok-btn').textContent.includes('macmini-admin')")
    c.eval("location.hash = '#/nearby'")


def type_code(c: HostChrome, code: str) -> None:
    c.eval(
        "(() => { const i = document.getElementById('nearby-code'); i.value = "
        + json.dumps(code)
        + "; i.dispatchEvent(new Event('input', { bubbles: true })); return true; })()"
    )


def open_late_dialog(c: HostChrome) -> None:
    wait(c, "!!document.querySelector('[data-nearby-connect]')")
    c.eval("document.querySelector('[data-nearby-connect]').click()")
    wait(c, f"{LATE_DIALOG}.open")


def test_a_late_401_on_the_open_window_read_does_not_stop_the_window_poll(tmp_path, srv):
    with HostChrome(tmp_path / "chrome-late-window", window="1240,1000") as c:
        late_nearby_page(c, srv, "window")
        open_late_dialog(c)
        type_code(c, LATE_CODE)
        c.eval("document.querySelector('[data-nearby-go]').click()")
        # 창을 연 뒤의 첫 `GET /pair` 가 붙잡혀 있다
        wait(c, "window.__held.length === 1")
        c.eval(OTHER_TAB)
        wait(c, "document.querySelector('#tok-btn').textContent.includes('other-admin')")
        c.eval(
            "window.__held.splice(0).forEach((res) => res({ ok: false, status: 401, body: null }))"
        )
        # 새 토큰으로 창을 다시 읽고(둘째 읽기) 그 답이 창 줄을 「쓰임」으로 바꾼다
        wait(c, "window.__calls.filter((x) => x === 'windows').length >= 2")
        wait(c, "document.querySelector('[data-nearby-window]')?.dataset.state === 'used'")
        tok, label = token_state(c)
        assert tok == "tok-bc" and "other-admin" in label, (tok, label)
        assert c.page_errors() == []


def test_a_late_401_while_sending_closes_that_dialog_and_lets_the_next_send_go_out(tmp_path, srv):
    with HostChrome(tmp_path / "chrome-late-send", window="1240,1000") as c:
        late_nearby_page(c, srv, "send")
        open_late_dialog(c)
        type_code(c, LATE_CODE)
        c.eval("document.querySelector('[data-nearby-go]').click()")
        wait(c, "window.__held.length === 1 && document.querySelector('[data-nearby-go]').disabled")
        before = c.eval("window.__calls.filter((x) => x === 'nearby').length")
        c.eval(OTHER_TAB)
        wait(c, f"window.__calls.filter((x) => x === 'nearby').length > {before}")
        # 닫힘 처리기(`close` 이벤트)는 닫은 다음 차례에 돈다 — 그것까지 기다린 뒤 다시 연다
        c.eval(
            f"(() => {{ window.__closed = 0; {LATE_DIALOG}.addEventListener('close', () => {{ window.__closed += 1; }}); }})()"
        )
        c.eval(
            "window.__held.splice(0).forEach((res) => res({ ok: false, status: 401, body: null }))"
        )
        wait(c, f"!{LATE_DIALOG}.open && window.__closed === 1")
        assert c.eval("document.getElementById('nearby-code').value") == ""
        # 새 토큰으로 다시 연결한다 — 「보내는 중」이 남아 있지 않다
        open_late_dialog(c)
        type_code(c, LATE_CODE)
        c.eval("document.querySelector('[data-nearby-go]').click()")
        wait(c, "window.__calls.filter((x) => x === 'open').length === 2")
        tok, _ = token_state(c)
        assert tok == "tok-bc"
        assert c.page_errors() == []


def test_a_late_401_from_an_old_list_read_leaves_the_dialog_the_new_token_opened(tmp_path, srv):
    with HostChrome(tmp_path / "chrome-late-dialog", window="1240,1000") as c:
        late_nearby_page(c, srv, "list")
        wait(c, "window.__held.length === 1")
        c.eval(OTHER_TAB)
        wait(c, "document.querySelector('#tok-btn').textContent.includes('other-admin')")
        open_late_dialog(c)
        type_code(c, "kmnpq")
        c.eval(
            "window.__held.splice(0).forEach((res) => res({ ok: false, status: 401, body: null }))"
        )
        c.frames(4)
        assert c.eval(f"{LATE_DIALOG}.open") is True
        assert c.eval("document.getElementById('nearby-code').value") == "kmnpq"
        tok, _ = token_state(c)
        assert tok == "tok-bc"
        assert c.page_errors() == []


def test_wb52_the_manage_link_is_one_link_in_the_head_and_a_gone_worker_loses_its_fold(
    tmp_path, srv
):
    st = doc_with(
        [lane(None, 1, "idle"), lane("build-01", 1, "idle"), lane("linux-01", 1, "idle", "linux")]
    )
    gone = doc_with([lane(None, 1, "idle"), lane("linux-01", 1, "idle", "linux")])
    with HostChrome(tmp_path / "chrome-prune", window="500,1200") as c:
        c.viewport(390, 844, mobile=True)
        storage = {
            "rcm.token": "tok-admin",
            "rcm.board": json.dumps({"build-01": True, "linux-01": True}),
        }
        load(c, srv, {"status": st}, storage=storage)
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 3")
        assert c.eval("document.querySelectorAll('[data-board-manage]').length") == 1
        refetch(c, gone)
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 2")
        wait(c, "!JSON.parse(localStorage.getItem('rcm.board') || '{}')['build-01']")
        assert json.loads(c.eval("localStorage.getItem('rcm.board')")) == {"linux-01": True}
        assert c.page_errors() == []
