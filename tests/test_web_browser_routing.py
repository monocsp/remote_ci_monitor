# ruff: noqa: E501 — 페이지 안에서 도는 JS 조각이 문자열로 길게 들어 있다(한 줄이 한 식이다)
"""M7 PR5 — 웹이 고른 이유를 진짜 Chrome(CDP)으로 본다(docs/m7-workplan.md §4.5).

세 갈래다. 큐 행의 이유 줄 · 시운전 꼬리표(PK50 · PK88), 머신 절의 「어디로 보내나」 블록과 머신 줄의
시운전 진행(PK119), 워커 카드의 「예상 대기」 한 줄과 갱신 뒤의 초점(PK130 · PK137). 옛 서버의 문서(PK89)는
세 곳 모두에서 오늘과 같은 화면이다.

앞의 둘은 `fake_rcm_http.FakeRcm` 이 패키지의 web/ 파일과 손으로 쓴 `/api/status` · `/api/machines` ·
`/api/routing` 을 내준다. 서버에 아직 없는 PR4 의 칸(`mode` · `since` · `reason`)은 이 문서가 대신한다. 셋째는
`tests/test_web_browser_computer.py` 의 가짜 서버 층(`window.__stub`)을 쓴다. 시계는 쓰지 않는다 —
조건이 참이 될 때까지 짧게 훑어 본다. Chrome 이 없으면 skip, `RCM_CHROME` 이 있으면 실패다.

이 시험 파일의 이름은 `tests/test_conftest_hygiene.py` 의 Chrome 파일 목록에 있다.
"""

from __future__ import annotations

import copy
import json
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import pytest

from fake_rcm_http import FakeRcm
from test_server import Server
from test_web_browser import Chrome, pytestmark  # noqa: F401  (Chrome 이 없으면 skip)
from test_web_browser_computer import (
    GEN,
    GEN_MS,
    HostChrome,
    lane,
    load,
    multi_doc,
    refetch,
    row_like,
    text,
    wait,
)
from test_web_layout import OVERFLOW_JS, describe

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "src" / "remote_ci_monitor" / "web"
PHONE_MAX = 720
# 폰 너비 셋(320 · 360 · 390)을 두 언어로, 넓은 화면 하나
WIDTHS = [(w, lang) for w in (320, 360, 390) for lang in ("ko", "en")] + [(1240, "en")]
OPEN_JS = (
    "(() => { const d = document.querySelector('#machines'); d.open = true; return d.open; })()"
)


def waiting(rid: int, **patch: Any) -> dict[str, Any]:
    est = {"elapsed_seconds": None, "waited_seconds": 7, "stuck": False, "overdue": False}
    base = {"state": "queued", "reason": "waiting_for_lane", "position": rid % 100, "estimate": est}
    return row_like(rid, **{**base, **patch})


def any_row(rid: int, **patch: Any) -> dict[str, Any]:
    base = {
        "placement": "capable",
        "target_worker": None,
        "placement_detail": [],
        "expected_lane": None,
        "routing_choice": None,
        "trial_of": None,
    }
    return waiting(rid, **{**base, **patch})


CHOICE = {
    "mode": "fastest",
    "code": "yielded",
    "machine": "linux-01",
    "until": None,
    "options": [
        {
            "machine": "linux-01",
            "finish_in_seconds": 480,
            "source": "measured",
            "cpu": "ok",
            "cpu_pct": 4.0,
        },
        {
            "machine": "build-01",
            "finish_in_seconds": 2460,
            "source": "measured",
            "cpu": "busy",
            "cpu_pct": 91.5,
        },
    ],
}


# ── 큐 행과 최근 목록 ────────────────────────────────────────────────────────────


@pytest.fixture
def page(tmp_path) -> Iterator[FakeRcm]:
    doc = multi_doc(remote=False)
    pool = doc["pools"][0]
    pool["queue"] = [
        any_row(900, routing_choice=CHOICE, expected_lane={"worker": "linux-01", "lane": 1}),
        any_row(901, trial_of=812),
        any_row(902),
    ]
    pool["recent"][0]["trial_of"] = 700
    srv = FakeRcm(static_dir=WEB)
    srv.route("GET", "/api/status", doc)
    srv.route("GET", "/api/machines", {"error": "not found"}, status=404)
    srv.route("GET", "/api/whoami", {"error": "no token"}, status=401)
    yield srv
    srv.close()


def url(srv: FakeRcm, lang: str) -> str:
    return f"{srv.url}/?poll=1&lang={lang}"


def ready(lang: str) -> str:
    return (
        "document.querySelector('#queue [data-job=\"900\"]') !== null && "
        f"document.documentElement.lang === {json.dumps(lang)}"
    )


def no_overflow(c: Chrome, width: int, label: str) -> None:
    m = c.eval(OVERFLOW_JS)
    assert m["innerWidth"] == width, f"{label}: viewport {m['innerWidth']}px"
    assert m["scrollWidth"] <= m["clientWidth"] + 1 and not m["wide"], f"{label}: {describe(m)}"


WHY = {
    "ko": "linux-01 선택: 8분 뒤 완료 예상, build-01 은 41분",
    "en": "going to linux-01 — done in ~8m, build-01 ~41m",
}
TAG = {"ko": "시운전 · #812 와 견줌", "en": "trial · compared with #812"}
RECENT_TAG = {"ko": "시운전 · #700 와 견줌", "en": "trial · compared with #700"}


@pytest.mark.parametrize(("width", "lang"), WIDTHS)
def test_pk50_pk88_the_queue_row_names_the_machine_and_the_trial(page, tmp_path, width, lang):
    with Chrome(tmp_path / f"chrome-pk50-{width}-{lang}", window="1280,900") as c:
        c.viewport(width, 900, mobile=width <= PHONE_MAX)
        c.open(url(page, lang), ready_js=ready(lang))
        c.frames(2)
        why = text(c, '#queue [data-job="900"] [data-routing-why]')
        assert why == WHY[lang], why  # JSON 의 480 · 2460 초가 8 · 41 분이다
        assert text(c, '#queue [data-job="901"] [data-trial-tag]') == TAG[lang]
        assert (
            c.eval(
                "document.querySelectorAll('#queue [data-job=\"902\"] [data-routing-why]').length"
            )
            == 0
        )
        assert (
            c.eval("document.querySelectorAll('#queue [data-job=\"902\"] [data-trial-tag]').length")
            == 0
        )
        # 최근 목록의 시운전 잡도 같은 꼬리표다
        assert text(c, '#recent .rrow[data-job="411"] [data-trial-tag]') == RECENT_TAG[lang]
        no_overflow(c, width, f"{lang}@{width} collapsed")
        # 펼친 곳: 컴퓨터마다 한 줄, 숫자는 JSON 과 같다
        c.eval("document.querySelector('#queue [data-toggle=\"900\"]').click()")
        wait(c, "document.querySelectorAll('#queue [data-routing-options] li').length === 2")
        lines = c.eval(
            "[...document.querySelectorAll('#queue [data-routing-options] li')].map((e) => e.textContent.replace(/\\s+/g, ' ').trim())"
        )
        assert "linux-01" in lines[0] and "build-01" in lines[1], lines
        assert ("8분" if lang == "ko" else "~8m") in lines[0], lines
        assert ("41분" if lang == "ko" else "~41m") in lines[1], lines
        assert "undefined" not in " ".join(lines) and "NaN" not in " ".join(lines)
        no_overflow(c, width, f"{lang}@{width} expanded")
        assert c.page_errors() == []


def test_pk89_an_older_servers_document_draws_the_same_queue(page, tmp_path):
    doc = copy.deepcopy(page.routes[("GET", "/api/status")][1])
    for r in doc["pools"][0]["queue"]:
        for k in ("routing_choice", "expected_lane", "trial_of"):
            r.pop(k, None)
    page.route("GET", "/api/status", doc)
    with Chrome(tmp_path / "chrome-pk89-queue", window="1240,900") as c:
        c.open(url(page, "ko"), ready_js=ready("ko"))
        c.frames(2)
        assert (
            c.eval(
                "document.querySelectorAll('#queue [data-routing-why], #queue [data-trial-tag]').length"
            )
            == 0
        )
        assert c.eval("document.querySelectorAll('#queue [data-job=\"900\"]').length") >= 1
        assert "undefined" not in c.eval("document.body.innerText")
        assert c.page_errors() == []


# ── 머신 절의 블록 ───────────────────────────────────────────────────────────────


def routing_line(preset: str, **over: Any) -> dict[str, Any]:
    return {
        "preset": preset,
        "mode": "first-free",
        "decided": 31,
        "moved": 8,
        "other": 2,
        "error": 40,
        "saved": 900,
        "net": 300,
        "ready": "not enough runs",
        **over,
    }


ROUTING_DOC = {
    "days": 14,
    "since": "2026-12-01T00:00:00Z",
    "presets": [
        routing_line("gate"),
        routing_line(
            "build",
            mode="fastest",
            since="2026-12-20T03:10:00Z",
            reason="auto_on",
            numbers={"decided": 52, "moved": 21, "error": 40, "saved": 3100, "net": 2220},
        ),
        routing_line(
            "lint",
            since="2026-12-24T03:10:00Z",
            reason="auto_off",
            numbers={"decided": 20, "moved": 9, "error": 40, "saved": 0, "net": -540},
        ),
        routing_line("deploy", mode="fastest", override="fastest"),
        routing_line("unknowns", decided=None, moved=None, net=None, saved=None, error=None),
    ],
}

LAST = {
    "trial": 904,
    "base": 821,
    "result": "different",
    "base_got": {"state": "succeeded", "exit": 0, "step": None},
    "trial_got": {"state": "failed", "exit": 1, "step": "pytest"},
}


def machine(mid: str, kind: str, presets: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": mid,
        "display_name": mid,
        "kind": kind,
        "pool": "default",
        "lanes": 1,
        "alive": True,
        "host_label": mid,
        "host_key": "hk-" + mid,
        "accept_any": True,
        "fingerprint": {
            "hash": "1111aaaa2222bbbb",
            "measured_at": GEN,
            "stale": False,
            "changed_at": None,
            "probes": {},
        },
        "presets": presets,
        "checks": [],
    }


MACHINES_DOC = {
    "generation": "1:1",
    "machines": [
        machine("@local", "local", {"gate": {"state": "eligible", "code": "ok", "detail": {}}}),
        machine(
            "linux-01",
            "remote",
            {
                "gate": {
                    "state": "unknown",
                    "code": "trial_needed",
                    "detail": {"equal": 4, "need": 10, "last": LAST},
                },
                "deploy": {
                    "state": "eligible",
                    "code": "ok",
                    "detail": {"unproven": "irreversible"},
                },
            },
        ),
    ],
}


@pytest.fixture
def block_page(tmp_path) -> Iterator[FakeRcm]:
    doc = multi_doc(remote=False)
    doc["server"]["generation"] = "1:1"
    doc["server"]["machines"] = [
        {
            "id": m["id"],
            "display_name": m["display_name"],
            "kind": m["kind"],
            "pool": m["pool"],
            "host_label": m["host_label"],
            "alive": True,
            "fingerprint_hash": "1111aaaa2222bbbb",
            "fingerprint_changed_at": None,
            "eligible_count": 1,
            "preset_count": len(m["presets"]),
            "problems": [],
        }
        for m in MACHINES_DOC["machines"]
    ]
    srv = FakeRcm(static_dir=WEB)
    srv.route("GET", "/api/status", doc)
    srv.route("GET", "/api/machines", MACHINES_DOC)
    srv.route("GET", "/api/routing", ROUTING_DOC)
    srv.route("GET", "/api/whoami", {"error": "no token"}, status=401)
    yield srv
    srv.close()


def block_ready(lang: str) -> str:
    return (
        "document.querySelectorAll('#machines tr[data-machine]').length === 2 && "
        "document.querySelector('#machines [data-routing-block]') !== null && "
        f"document.documentElement.lang === {json.dumps(lang)}"
    )


BLOCK = {
    "ko": {
        "gate": "기록 중 — 50건 가운데 31건, 옮겼을 작업 20건 가운데 8건",
        "build": "먼저 끝날 곳으로 보내는 중 — 12월 20일 스스로 켬: 52건 가운데 21건을 옮겼다면 37분 덜 걸림",
        "lint": "먼저 비는 머신이 맡음 — 12월 24일 스스로 끔: 켠 뒤 20건에서 9분 더 걸림",
        "deploy": "먼저 끝날 곳으로 보내는 중 — 설정에 사람이 적음",
        "unknowns": "기록 중 — 50건 가운데 —건, 옮겼을 작업 20건 가운데 —건",
        "trial": "시운전 4/10 · 마지막 차이: #821 성공 → #904 pytest 에서 실패",
    },
    "en": {
        "gate": "recording — 31 of 50 runs, 8 of 20 moves",
        "build": "sending to the fastest machine — turned on by itself on Dec 20: 21 of 52 runs would have saved ~37m",
        "lint": "first free machine — turned off by itself on Dec 24: 20 runs took ~9m longer",
        "deploy": "sending to the fastest machine — set by hand in the config",
        "unknowns": "recording — — of 50 runs, — of 20 moves",
        "trial": "trial 4/10 · last difference: #821 succeeded → #904 failed at pytest",
    },
}


@pytest.mark.parametrize(("width", "lang"), WIDTHS)
def test_pk119_the_block_says_mode_reason_and_numbers_and_never_a_zero_for_unknown(
    block_page, tmp_path, width, lang
):
    with Chrome(tmp_path / f"chrome-pk119-{width}-{lang}", window="1280,900") as c:
        c.viewport(width, 900, mobile=width <= PHONE_MAX)
        c.open(url(block_page, lang), ready_js=block_ready(lang))
        assert c.eval(OPEN_JS) is True
        c.frames(2)
        got = c.eval(
            "Object.fromEntries([...document.querySelectorAll('#machines [data-routing-line]')].map((e) => [e.dataset.routingLine, e.textContent.replace(/\\s+/g, ' ').trim()]))"
        )
        for preset in ("gate", "build", "lint", "deploy", "unknowns"):
            assert BLOCK[lang][preset] in got[preset], (preset, got[preset])
        # 머신 줄: 시운전 4/10 과 마지막 차이
        trial = text(c, '#machines [data-machine-trial="linux-01"]')
        assert BLOCK[lang]["trial"] in trial, trial
        assert (
            c.eval("document.querySelectorAll('#machines [data-machine-trial=\"@local\"]').length")
            == 0
        )
        # 관리자가 아니면(토큰 없음) 블록 안에 버튼이 없다 — PR5 는 누구에게도 버튼이 없다
        assert (
            c.eval(
                "document.querySelectorAll('#machines [data-routing-block] button, #machines [data-routing-block] a').length"
            )
            == 0
        )
        body = c.eval("document.querySelector('#machines [data-routing-block]').innerText")
        assert "undefined" not in body and "NaN" not in body and "null" not in body
        no_overflow(c, width, f"{lang}@{width}")
        assert c.page_errors() == []


CLOSE_JS = (
    "(() => { const d = document.querySelector('#machines'); d.open = false; return d.open; })()"
)
BLOCKS_JS = "document.querySelectorAll('#machines [data-routing-block]').length"


def reopen(c: Chrome) -> None:
    """접었다 펼친다 — toggle 이벤트가 머신 문서를 다시 받는다."""
    assert c.eval(CLOSE_JS) is False
    c.frames(2)
    assert c.eval(OPEN_JS) is True


def test_pk119_a_failed_read_after_a_good_document_removes_the_block(block_page, tmp_path):
    """MED 1 — 못 읽은 것을 마지막 문서로 보이지 않는다(fail-open 금지)."""
    with Chrome(tmp_path / "chrome-pk119-500", window="1240,900") as c:
        c.open(url(block_page, "ko"), ready_js=block_ready("ko"))
        assert c.eval(OPEN_JS) is True
        assert c.eval(BLOCKS_JS) == 1
        before = len(block_page.calls("GET", "/api/routing"))
        block_page.route("GET", "/api/routing", {"error": "boom"}, status=500)
        reopen(c)
        wait(c, BLOCKS_JS + " === 0")
        assert len(block_page.calls("GET", "/api/routing")) > before
        assert c.eval("document.querySelectorAll('#machines tr[data-machine]').length") == 2
        assert c.page_errors() == []


def test_pk119_a_late_answer_for_an_old_token_is_not_shown(block_page, tmp_path):
    """MED 1 — 토큰이 바뀐 뒤에 닿은 옛 토큰의 답은 버린다."""
    with Chrome(tmp_path / "chrome-pk119-late", window="1240,900") as c:
        c.open(url(block_page, "ko"), ready_js=block_ready("ko"))
        assert c.eval(OPEN_JS) is True
        assert c.eval(BLOCKS_JS) == 1
        # /api/routing 의 답을 손으로 풀어 줄 때까지 붙든다
        c.eval(
            "(() => { const real = window.fetch.bind(window); window.__held = []; "
            "window.fetch = (p, o) => String(p).startsWith('/api/routing') "
            "? new Promise((ok) => window.__held.push(() => ok(real(p, o)))) : real(p, o); })()"
        )
        reopen(c)
        wait(c, "window.__held.length === 1")
        # 다른 탭이 토큰을 바꿨고 서버는 새 토큰을 받아 준다(거절하면 토큰이 도로 비어 옛 답과 같아진다)
        block_page.route("GET", "/api/whoami", {"name": "bob", "admin": False})
        c.eval(
            "window.dispatchEvent(new StorageEvent('storage', {key: 'rcm.token', newValue: 'tok-b'}))"
        )
        c.eval("window.__held.forEach((f) => f())")
        wait(c, BLOCKS_JS + " === 0")
        c.frames(3)
        assert c.eval(BLOCKS_JS) == 0
        assert c.page_errors() == []


def test_pk89_a_server_without_the_routing_route_has_no_block_and_the_same_table(tmp_path):
    srv = FakeRcm(static_dir=WEB)
    doc = multi_doc(remote=False)
    doc["server"]["generation"] = "1:1"
    srv.route("GET", "/api/status", doc)
    srv.route("GET", "/api/machines", MACHINES_DOC)
    srv.route("GET", "/api/routing", {"error": "not found"}, status=404)
    srv.route("GET", "/api/whoami", {"error": "no token"}, status=401)
    try:
        with Chrome(tmp_path / "chrome-pk89-block", window="1240,900") as c:
            c.open(
                url(srv, "ko"),
                ready_js="document.querySelectorAll('#machines tr[data-machine]').length === 2",
            )
            assert c.eval(OPEN_JS) is True
            wait(c, "window.fetch !== undefined")
            c.frames(2)
            assert c.eval("document.querySelectorAll('#machines [data-routing-block]').length") == 0
            assert c.eval("document.querySelectorAll('#machines tr[data-machine]').length") == 2
            assert c.page_errors() == []
        assert srv.calls("GET", "/api/routing"), "블록을 그리려고 한 번은 물었다"
    finally:
        srv.close()


# ── 워커 카드의 「예상 대기」 한 줄 ───────────────────────────────────────────────


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    try:
        yield s
    finally:
        s.close()


def board_doc(queue: list[dict[str, Any]]) -> dict[str, Any]:
    lanes = [
        lane(None, 1, "idle"),
        lane("build-01", 1, "idle"),
        lane("build-01", 2, "idle"),
        lane("linux-01", 1, "idle"),
    ]
    return multi_doc(lanes=lanes, queue=queue)


def pk130_queue(n_extra: int = 0) -> list[dict[str, Any]]:
    q = [
        waiting(810, target_worker="linux-01", position=1),
        any_row(812, position=2, expected_lane={"worker": "linux-01", "lane": 1}),
        any_row(
            815,
            position=3,
            expected_lane={"worker": "linux-01", "lane": 1},
            routing_choice={**CHOICE, "machine": "build-01"},
        ),
        waiting(820, position=4, expected_lane={"worker": "linux-01", "lane": 1}),
        any_row(830, position=5),
    ]
    q += [
        any_row(840 + i, position=6 + i, expected_lane={"worker": "linux-01", "lane": 1})
        for i in range(n_extra)
    ]
    return q


EXPECT_JS = (
    "(name) => { const e = document.querySelector(`#board [data-board-card=${name}] [data-board-expect]`);"
    " return e ? {hidden: e.hidden, lines: e.querySelectorAll('.board-line').length,"
    " goto: [...e.querySelectorAll('[data-board-goto]')].map((b) => b.dataset.boardGoto),"
    " plainGoto: e.querySelectorAll('[data-goto]').length, text: e.textContent.replace(/\\s+/g, ' ').trim(),"
    " h: Math.round(e.getBoundingClientRect().height)} : null; }"
)


def expect_of(c: Chrome, name: str) -> Any:
    return c.eval(f"({EXPECT_JS})({json.dumps(name)})")


def test_pk130_each_wide_card_shows_its_own_expected_jobs_and_the_counts_stay(tmp_path, srv):
    st = board_doc(pk130_queue())
    with HostChrome(tmp_path / "chrome-pk130", window="1280,1400") as c:
        load(c, srv, {"status": st}, storage={"rcm.token": "tok-alice"}, freeze=GEN_MS)
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 3")
        wait(
            c,
            "!document.querySelector('#board [data-board-card=linux-01] [data-board-expect]').hidden",
        )
        linux, build, main = (expect_of(c, n) for n in ("linux-01", "build-01", "main-01"))
        assert linux["goto"] == ["812"] and build["goto"] == ["815"], (linux, build)
        assert linux["hidden"] is False and build["hidden"] is False and main["hidden"] is False
        assert linux["lines"] == build["lines"] == main["lines"] == 1
        assert linux["plainGoto"] == build["plainGoto"] == 0
        assert "예상 대기 1개" in linux["text"] and "예상" in linux["text"], linux
        assert "예상으로 이 워커에 갈 작업은 없습니다" in main["text"], main
        # 풀 잡(820) · 예상 없는 잡(830) 은 어느 카드의 자리에도 없다
        assert (
            c.eval(
                'document.querySelectorAll(\'#board [data-board-expect] [data-board-goto="820"], #board [data-board-expect] [data-board-goto="830"]\').length'
            )
            == 0
        )
        # M12 의 셈 — 지정 대기 줄은 지정 잡만, 바닥 줄은 아무 워커나 맡을 작업 셋
        assert "이 워커 대기 1개" in text(
            c, "#board [data-board-card=linux-01] [data-board-assigned]"
        )
        assert "아무 워커나 맡을 작업 3개" in text(c, "#board [data-board-foot]")
        # 대기 잡이 다섯일 때와 같은 줄 수·높이
        h0 = expect_of(c, "main-01")["h"]
        busy = board_doc(pk130_queue(5))
        refetch(c, busy)
        wait(
            c,
            "document.querySelector('#board [data-board-card=linux-01] [data-board-expect]').textContent.includes('예상 대기 6개')",
        )
        again = expect_of(c, "linux-01")
        assert again["lines"] == 1 and again["h"] == linux["h"] == h0, (again, linux, h0)
        assert again["goto"] == ["812", "840"], again  # 앞 둘만 단추다
        assert c.page_errors() == []


@pytest.mark.parametrize(("width", "lang"), [w for w in WIDTHS if w[0] <= PHONE_MAX])
def test_pk130_a_narrow_folded_card_has_no_expected_slot(tmp_path, srv, width, lang):
    st = board_doc(pk130_queue())
    with HostChrome(tmp_path / f"chrome-pk130-narrow-{width}-{lang}", window="500,1400") as c:
        c.viewport(width, 844, mobile=True)
        load(
            c,
            srv,
            {"status": st},
            storage={"rcm.token": "tok-alice", "rcm.board": None},
            query=f"?poll=1&lang={lang}",
            freeze=GEN_MS,
        )
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 3")
        assert c.eval("document.querySelectorAll('#board [data-board-expect]').length") == 0
        m = c.eval(OVERFLOW_JS)
        assert m["scrollWidth"] <= m["clientWidth"] + 1 and not m["wide"], describe(m)
        # 펼치면 자리가 생기고 채워진다
        c.eval(
            "document.querySelector('#board [data-board-card=linux-01] [data-board-toggle]').click()"
        )
        wait(c, "!!document.querySelector('#board [data-board-card=linux-01] [data-board-expect]')")
        wait(
            c,
            "!document.querySelector('#board [data-board-card=linux-01] [data-board-expect]').hidden",
        )
        got = expect_of(c, "linux-01")
        assert got["goto"] == ["812"]
        # 고정 자리 규칙 — 좁아도 한 줄이고 가로로 넘치지 않는다
        assert got["lines"] == 1 and got["hidden"] is False, got
        c.frames(2)
        m = c.eval(OVERFLOW_JS)
        assert m["scrollWidth"] <= m["clientWidth"] + 1 and not m["wide"], describe(m)
        assert c.page_errors() == []


def test_pk137_the_focus_stays_on_the_expected_jobs_button_after_every_refresh(tmp_path, srv):
    # #812 는 「내 작업」 요약 · 큐 행 · 보드의 예상 줄에 모두 있다
    q = pk130_queue()
    q[1]["requester"] = {"name": "alice-laptop", "label": "alice@laptop"}
    q[2]["ahead_job_id"] = 812  # 큐 이유의 「#812 뒤」도 같은 번호의 손잡이(`data-goto`)다
    st = board_doc(q)
    sel = '#board [data-board-card=linux-01] [data-board-expect] [data-board-goto="812"]'
    with HostChrome(tmp_path / "chrome-pk137", window="1280,1400") as c:
        load(
            c,
            srv,
            {"status": st},
            storage={"rcm.token": "tok-alice", "rcm.computer": "main:main-01"},
            freeze=GEN_MS,
        )
        wait(c, f"!!document.querySelector({json.dumps(sel)})")
        assert c.eval("document.querySelectorAll('[data-goto=\"812\"]').length") >= 2
        assert c.eval("document.querySelectorAll('[data-board-goto=\"812\"]').length") == 1
        c.eval(f"document.querySelector({json.dumps(sel)}).focus()")
        for tick in range(3):
            changed = copy.deepcopy(st)
            changed["pools"][0]["hosts"][0]["cpu"]["busy"] = 10 + tick  # 보드가 다시 그려진다
            refetch(c, changed)
            assert c.eval(
                "[document.activeElement.getAttribute('data-board-goto'), !!document.activeElement.closest('[data-board-expect]')]"
            ) == ["812", True], tick
        # Enter 는 큐의 #812 행을 짚는다
        c.call(
            "Input.dispatchKeyEvent",
            {
                "type": "keyDown",
                "key": "Enter",
                "code": "Enter",
                "windowsVirtualKeyCode": 13,
                "text": "\r",
            },
        )
        c.call(
            "Input.dispatchKeyEvent",
            {"type": "keyUp", "key": "Enter", "code": "Enter", "windowsVirtualKeyCode": 13},
        )
        wait(c, "!!document.querySelector('tr[data-job=\"812\"].hl')")
        assert c.page_errors() == []
