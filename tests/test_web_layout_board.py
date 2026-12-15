# ruff: noqa: E501 — 페이지 안에서 도는 JS 조각이 문자열로 길게 들어 있다(한 줄이 한 식이다)
"""M12 PR3 — 워커 절을 글이 아니라 **상자로 잰다**(docs/m12-workplan.md §4.6 · §4.10 · §4.11).

폭 · 색 · 움직임 · 표적 크기 · 흔들림을 진짜 Chrome 의 계산된 스타일과 `getBoundingClientRect` 로 본다.
잘림 · 겹침 · 부푼 단추는 글에 나타나지 않는다. 가짜 서버 층은 `tests/test_web_browser_computer.py` 의 것이다.
화면 사진은 `RCM_UI_SHOTS=<폴더>` 를 주면 장면마다 남긴다(판정에는 영향이 없다).
Chrome 이 없으면 skip, `RCM_CHROME` 이 있으면 실패다.
"""

from __future__ import annotations

import base64
import json
import os
import re
from pathlib import Path
from typing import Any

import pytest

from test_server import Server
from test_web_browser import Chrome, pytestmark  # noqa: F401  (Chrome 묶음에 들어간다)
from test_web_browser_board import running_row, waiting_row
from test_web_browser_computer import (
    GEN_MS,
    HostChrome,
    address_answer,
    lane,
    load,
    multi_doc,
    refetch,
    wait,
)
from test_web_layout import OVERFLOW_JS

LONG = "build-farm-mac-studio-rack-04-slot-alpha-long-prefix-xxxxxxxx-07"
LONG2 = LONG.replace("07", "08")
KO_LONG = "한글워커-일번-이번-삼번-사번-오번-육번-칠번-팔번"
HUGE = "very-long-worker-name-" + "x" * 150 + "-tail-0195"  # 195 자
WIDTHS = (
    (320, 640),
    (360, 780),
    (390, 844),
    (720, 900),
    (721, 900),
    (960, 900),
    (1280, 900),
    (1920, 1000),
    (844, 390),
    (640, 900),
)
SHOTS = os.environ.get("RCM_UI_SHOTS")


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    try:
        yield s
    finally:
        s.close()


BIG_CARDS = 12


def big_doc() -> dict[str, Any]:
    """워커 11대(메인 포함 12장) · 도는 잡 6 · 대기 55 · 긴 이름 · 끊긴 워커 2 · 레인 하나가 바빠서 기다리는 워커 1."""
    workers = [f"w-{i}" for i in range(6)]
    lanes = [lane(None, 1, "idle")]
    queue: list[dict] = []
    for i, w in enumerate(workers):
        lanes.append(lane(w, 1, "busy", job_id=801 + i))
        queue.append(running_row(801 + i, ran_on=w, lane=1))
    lanes.append(lane(LONG, 1, "idle"))
    lanes.append(lane("w-down", 1, "down", since="2026-09-04T00:49:12Z"))
    # 레인 셋에 하나가 바빠서 기다린다 — 레인 꼬리표가 붙은 안내 줄과 「바빠서 기다림」 머리를 함께 잰다
    lanes += [
        lane("w-held", 1, "idle"),
        lane("w-held", 2, "held", hold_code="cpu_busy", hold_detail={"cpu_busy": 93}),
        lane("w-held", 3, "idle"),
    ]
    # 레인이 하나이고 그 레인이 바빠서 기다린다 — 카드 상태가 「바빠서 기다림」이라 머리 줄 · 접힌 줄을 잴 수 있다
    lanes.append(
        lane("w-held1", 1, "held", hold_code="cpu_busy", hold_detail={"cpu_busy": 96}),
    )
    # 끊기기 전 작업이 있고 그 워커를 기다리는 작업도 있는 끊긴 워커 — 접힌 줄이 가장 길어지는 경우
    lanes.append(lane("w-down2", 1, "down", since="2026-09-04T00:49:12Z"))
    queue.append(
        running_row(
            790, ran_on="w-down2", lane=1, reason="worker_unreachable_grace", state="running"
        )
    )
    queue += [waiting_row(3000 + i, target_worker="w-down2", position=60 + i) for i in range(5)]
    queue += [waiting_row(3100 + i, target_worker="w-down", position=70 + i) for i in range(2)]
    detail = [{"worker": "w-0", "state": "eligible", "code": "ok"}]
    for i in range(50):
        if i < 30:
            queue.append(waiting_row(1000 + i, target_worker=workers[i % 6], position=i + 1))
        elif i < 40:
            queue.append(waiting_row(1000 + i, position=i + 1))
        elif i < 45:
            queue.append(
                waiting_row(1000 + i, position=i + 1, placement="capable", placement_detail=detail)
            )
        else:
            queue.append(waiting_row(1000 + i, position=i + 1, target_worker=LONG))
    return multi_doc(lanes=lanes, queue=queue)


def twelve_lanes_doc() -> dict[str, Any]:
    """레인 12 인 워커 하나가 모두 바쁘고 그 워커를 지정한 대기 34."""
    lanes = [lane(None, 1, "idle")] + [
        lane("w-big", n, "busy", job_id=700 + n) for n in range(1, 13)
    ]
    queue = [running_row(700 + n, ran_on="w-big", lane=n) for n in range(1, 13)]
    queue += [waiting_row(1000 + i, target_worker="w-big", position=i + 1) for i in range(34)]
    return multi_doc(lanes=lanes, queue=queue)


def shot(c: HostChrome, name: str) -> None:
    if not SHOTS:
        return
    Path(SHOTS).mkdir(parents=True, exist_ok=True)
    got = c.call("Page.captureScreenshot", {"format": "png", "captureBeyondViewport": True})
    (Path(SHOTS) / f"{name}.png").write_bytes(base64.b64decode(got["data"]))


MEASURE = """(() => {
  const r = (e) => e.getBoundingClientRect();
  const cards = [...document.querySelectorAll('#board .board-card')];
  const rects = cards.map((e) => { const b = r(e); return [b.left, b.top, b.right, b.bottom]; });
  const overlaps = [];
  for (let i = 0; i < rects.length; i++) for (let j = i + 1; j < rects.length; j++) {
    const a = rects[i], b = rects[j];
    const w = Math.min(a[2], b[2]) - Math.max(a[0], b[0]), h = Math.min(a[3], b[3]) - Math.max(a[1], b[1]);
    if (w > 1 && h > 1) overlaps.push([i, j]);
  }
  const folded = [...document.querySelectorAll('#board [data-board-folded]')].map((e) => [e.scrollWidth, e.clientWidth, e.textContent.replace(/\\s+/g, ' ').trim()]);
  const cy = (x) => { const b = r(x); return b.top + b.height / 2; };
  const headRows = cards.filter((e) => e.querySelector('[data-board-toggle]')).map((e) => {
    const ys = [cy(e.querySelector('.board-name')), cy(e.querySelector('.board-state')), cy(e.querySelector('[data-board-toggle]'))];
    return [Math.max(...ys) - Math.min(...ys), e.dataset.state, e.querySelector('.board-name').title];
  });
  const notes = [...document.querySelectorAll('#board .board-note')].filter((e) => r(e).width > 0).map((e) => {
    const line = e.closest('.board-line') || e;
    return [e.scrollWidth, e.clientWidth, e.textContent.replace(/\\s+/g, ' ').trim(), r(e).right - r(line).right];
  });
  const names = cards.map((e) => { const n = e.querySelector('.board-name'); const h = n.querySelector('.mx-h'), t = n.querySelector('.mx-t'); return { name: n.title, headCut: h ? h.scrollWidth > h.clientWidth + 1 : null, tailCut: t ? t.scrollWidth > t.clientWidth + 1 : null, tail: t ? t.textContent : null, wide: n.scrollWidth > n.clientWidth + 1 && !h }; });
  return {
    cards: cards.length, overlaps, folded, names, headRows, notes,
    expanded: cards.filter((e) => e.querySelector('[data-board-lane]')).length,
    toggles: document.querySelectorAll('#board [data-board-toggle]').length,
    sums: [...document.querySelectorAll('.sum')].map((e) => r(e).height),
    boardHeight: r(document.querySelector('#board')).height,
  };
})()"""


def problems(m: dict[str, Any], width: int, lang: str, label: str) -> list[str]:
    out: list[str] = []
    page = m["page"]
    if page["scrollWidth"] > page["clientWidth"] + 1:
        out.append(
            f"{label} {lang}@{width}: page scrolls sideways {page['scrollWidth']}>{page['clientWidth']}"
        )
    if page["wide"]:
        out.append(f"{label} {lang}@{width}: wide {page['wide']}")
    if m["overlaps"]:
        out.append(f"{label} {lang}@{width}: cards overlap {m['overlaps']}")
    if not all(h > 0 for h in m["sums"]):
        out.append(f"{label} {lang}@{width}: a summary cell has no height {m['sums']}")
    narrow = width <= 720
    if narrow:
        if m["expanded"] or m["toggles"] != m["cards"]:
            out.append(
                f"{label} {lang}@{width}: cards must be folded with one toggle each: {m['expanded']}/{m['toggles']}/{m['cards']}"
            )
        for sw, cw, t in m["folded"]:
            if sw > cw:
                out.append(f"{label} {lang}@{width}: folded line is cut {sw}>{cw}: {t}")
        # 접힌 카드의 첫 줄은 상태가 무엇이든 한 줄이다 — 이름 · 상태 · 단추가 같은 줄에 있다
        for dy, st, nm in m["headRows"]:
            if dy > 6:
                out.append(
                    f"{label} {lang}@{width}: head of {nm} ({st}) wraps, centres differ by {dy:.0f}px"
                )
    elif m["toggles"] or m["expanded"] != m["cards"]:
        out.append(
            f"{label} {lang}@{width}: cards must be open without toggles: {m['expanded']}/{m['toggles']}/{m['cards']}"
        )
    # 안내 문장은 어느 폭에서도 뜻이 잘리지 않는다 — 말줄임도, 칸 밖으로 나감도 없다
    if not m["notes"]:
        out.append(f"{label} {lang}@{width}: no guidance sentence was measured")
    for sw, cw, t, over in m["notes"]:
        if sw > cw or over > 0.5:
            out.append(f"{label} {lang}@{width}: guidance is cut {sw}>{cw} (+{over:.1f}px): {t}")
    return out


def test_wb22_no_overflow_overlap_or_cut_line_at_every_width_in_both_languages(tmp_path, srv):
    bad: list[str] = []
    seen_states: dict[int, set[str]] = {}
    with HostChrome(tmp_path / "chrome-wb22", window="1300,1000") as c:
        for label, doc in (("big", big_doc()), ("lanes12", twelve_lanes_doc())):
            load(
                c, srv, {"status": doc}, storage={"rcm.token": "tok-alice"}, query="?poll=1&lang=ko"
            )
            wait(c, "document.querySelectorAll('#board .board-card').length >= 2")
            for lang in ("ko", "en"):
                if c.eval("document.documentElement.lang") != lang:
                    c.eval("document.querySelector('#lang-btn').click()")
                for width, height in WIDTHS:
                    c.viewport(width, height, mobile=width <= 500)
                    c.frames(2)
                    wait(c, f"document.documentElement.clientWidth === {width}")
                    wait(
                        c,
                        f"document.querySelectorAll('#board [data-board-toggle]').length {'>' if width <= 720 else '=='} 0",
                    )
                    m = c.eval(MEASURE)
                    m["page"] = c.eval(OVERFLOW_JS)
                    bad += problems(m, width, lang, label)
                    if label == "big":
                        seen_states.setdefault(width, set()).update(
                            st for _, st, _ in m["headRows"]
                        )
                    if width == 390 and label == "big":
                        # 긴 이름은 첫 줄에서 가운데가 줄어 있다 — 앞 토막은 말줄임, 뒤 토막은 온전하다
                        long = [n for n in m["names"] if n["name"] == LONG]
                        assert (
                            long and long[0]["headCut"] is True and long[0]["tailCut"] is False
                        ), long
                        assert long[0]["tail"].endswith("07"), long
                    if width == 390:
                        shot(c, f"board-{label}-390-{lang}")
        # 레인 12 변형의 접힌 줄 글 — 잘리지 않는다
        load(
            c,
            srv,
            {"status": twelve_lanes_doc()},
            storage={"rcm.token": "tok-alice"},
            query="?poll=1&lang=ko",
        )
        c.viewport(320, 640, mobile=True)
        big = "document.querySelector('#board [data-board-card=w-big] [data-board-folded]')"
        wait(c, f"{big} !== null")
        assert "대기 34개" in c.eval(f"{big}.textContent") and "+11" in c.eval(f"{big}.textContent")
        c.eval("document.querySelector('#lang-btn').click()")
        wait(c, f"{big}.textContent.includes('34 queued')")
        assert c.page_errors() == []
    # 머리 줄 검사가 「바빠서 기다림」 카드를 실제로 잰다 — 320 · 360 · 390 모두
    for width in (320, 360, 390):
        assert {"held", "down", "busy", "idle"} <= seen_states[width], (width, seen_states[width])
    assert not bad, "\n".join(bad)


def test_wb22_the_one_hundred_ninety_five_character_name_and_one_two_ten_workers_do_not_break_the_board(
    tmp_path, srv
):
    def doc(n: int, name_of: Any) -> dict[str, Any]:
        lanes = [lane(None, 1, "idle")] + [lane(name_of(i), 1, "idle") for i in range(n)]
        return multi_doc(lanes=lanes, queue=[])

    bad: list[str] = []
    with HostChrome(tmp_path / "chrome-huge", window="1300,1000") as c:
        for count in (1, 2, 10):
            for width, height in ((320, 640), (390, 844), (1280, 900)):
                c.viewport(width, height, mobile=width <= 500)
                load(
                    c,
                    srv,
                    {"status": doc(count, lambda i: HUGE if i == 0 else f"w-{i}")},
                    storage={"rcm.token": "tok-alice"},
                )
                wait(c, f"document.querySelectorAll('#board .board-card').length === {count + 1}")
                m = c.eval(MEASURE)
                m["page"] = c.eval(OVERFLOW_JS)
                bad += problems(m, width, "ko", f"huge-{count}")
                head = [n for n in m["names"] if n["name"] == HUGE]
                assert head and head[0]["tail"] and head[0]["tail"].endswith("0195"), head
                shot(c, f"board-workers{count}-{width}-ko")
    assert not bad, "\n".join(bad)


def test_wb23_the_board_controls_are_big_enough_for_a_finger_and_a_mouse(tmp_path, srv):
    doc = big_doc()
    targets = """(() => {
      const out = [];
      document.querySelectorAll('#board button, #board a').forEach((e) => {
        const b = e.getBoundingClientRect();
        if (b.width > 0) out.push({ kind: e.matches('[data-board-toggle]') ? 'toggle' : e.matches('a') ? 'manage' : 'id', w: b.width, h: b.height, l: b.left, t: b.top, r: b.right, b: b.bottom, touch: getComputedStyle(e).touchAction });
      });
      return out; })()"""

    def gap(a: dict, b: dict) -> float:
        dx = max(0.0, a["l"] - b["r"], b["l"] - a["r"])
        dy = max(0.0, a["t"] - b["b"], b["t"] - a["b"])
        overlap = (a["l"] < b["r"] and b["l"] < a["r"]) and (a["t"] < b["b"] and b["t"] < a["b"])
        return -1.0 if overlap else max(dx, dy)

    def separation(ts: list[dict]) -> float:
        return min((gap(a, b) for i, a in enumerate(ts) for b in ts[i + 1 :]), default=99.0)

    with HostChrome(tmp_path / "chrome-wb23", window="1300,1000") as c:
        # (a) 390 폰
        c.viewport(390, 844, mobile=True)
        load(
            c,
            srv,
            {"status": doc},
            storage={"rcm.token": "tok-admin", "rcm.board": json.dumps({"w-0": True, LONG: True})},
        )
        wait(c, f"document.querySelectorAll('#board [data-board-card]').length === {BIG_CARDS}")
        folded = c.eval(
            "(() => { const cards = [...document.querySelectorAll('#board [data-board-card]')].filter((e) => e.querySelector('[data-board-toggle]').getAttribute('aria-expanded') === 'false'); return cards.map((e) => [e.querySelectorAll('[data-board-goto]').length, e.querySelectorAll('[data-board-actions]').length, e.querySelectorAll('[data-board-expect]').length]); })()"
        )
        assert folded and all(x == [0, 0, 0] for x in folded), folded
        ts = c.eval(targets)
        assert {t["kind"] for t in ts} >= {"toggle", "id", "manage"}, ts
        for t in ts:
            assert t["w"] >= 43.9 and t["h"] >= 43.9, ("phone", t)
            assert t["touch"] == "manipulation", t
        assert separation(ts) >= 7.9, ("phone", separation(ts))
        # (b) 1280 + 터치 — 먼저 coarse 가 켜졌는지
        c.viewport(1280, 900)
        c.call("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 1})
        assert c.eval("matchMedia('(pointer: coarse)').matches") is True, (
            "touch did not turn pointer: coarse on"
        )
        load(c, srv, {"status": doc}, storage={"rcm.token": "tok-admin"})
        wait(c, f"document.querySelectorAll('#board [data-board-card]').length === {BIG_CARDS}")
        ts = c.eval(targets)
        assert {t["kind"] for t in ts} >= {"id", "manage"}, ts
        for t in ts:
            assert t["w"] >= 43.9 and t["h"] >= 43.9, ("touch", t)
        assert separation(ts) >= 7.9, ("touch", separation(ts))
        c.call("Emulation.setTouchEmulationEnabled", {"enabled": False})
        # (c) 1280 마우스 — 24×24 이상, 접힌 카드가 없다
        load(c, srv, {"status": doc}, storage={"rcm.token": "tok-admin"})
        wait(c, f"document.querySelectorAll('#board [data-board-card]').length === {BIG_CARDS}")
        assert c.eval("matchMedia('(pointer: fine)').matches") is True
        ts = c.eval(targets)
        assert ts and all(t["w"] >= 23.9 and t["h"] >= 23.9 for t in ts), ts
        # hover 로만 되는 기능이 없다 — hover 안의 규칙은 밑줄뿐이다
        only = c.eval("""(() => { const out = []; for (const sh of document.styleSheets) for (const r of sh.cssRules) {
          if (r.media && /hover:\\s*hover/.test(r.media.mediaText)) for (const x of r.cssRules) if (/board/.test(x.selectorText)) out.push([x.selectorText, [...x.style].join(',')]); }
          return out; })()""")
        assert only and all(
            props
            == "text-decoration-line,text-decoration-thickness,text-decoration-style,text-decoration-color,text-decoration-skip-ink"
            or props.startswith("text-decoration")
            for _, props in only
        ), only
        assert c.page_errors() == []


LUM = """(() => {
  const lum = (c) => { const v = c.map((x) => { x /= 255; return x <= 0.03928 ? x / 12.92 : ((x + 0.055) / 1.055) ** 2.4; }); return 0.2126 * v[0] + 0.7152 * v[1] + 0.0722 * v[2]; };
  const rgb = (s) => { const m = s.match(/rgba?\\(([^)]+)\\)/); const p = m[1].split(',').map((x) => parseFloat(x)); return { c: p.slice(0, 3), a: p.length > 3 ? p[3] : 1 }; };
  const bgOf = (e) => { for (let p = e; p; p = p.parentElement) { const b = rgb(getComputedStyle(p).backgroundColor); if (b.a > 0.99) return b.c; } return [255, 255, 255]; };
  const ratio = (a, b) => { const x = lum(a), y = lum(b); return (Math.max(x, y) + 0.05) / (Math.min(x, y) + 0.05); };
  const texts = [], glyphs = [], weights = {}, multiples = [], touch = [], borders = [];
  const probe = document.createElement('i'); probe.style.borderColor = 'var(--line)'; probe.style.borderStyle = 'solid'; document.body.appendChild(probe);
  const line = getComputedStyle(probe).borderTopColor; probe.remove();
  const scope = [...document.querySelectorAll('#board, #board *, .here-line, .here-line *')];
  scope.forEach((e) => {
    const cs = getComputedStyle(e);
    const own = [...e.childNodes].some((n) => n.nodeType === 3 && n.textContent.trim());
    if (own && e.getBoundingClientRect().width > 0) texts.push([e.className || e.tagName, ratio(rgb(cs.color).c, bgOf(e))]);
    if (e.matches('.board-glyph')) glyphs.push([e.closest('[data-board-card]').dataset.state, ratio(rgb(cs.color).c, bgOf(e.parentElement))]);
    if (e.closest('#board')) {
      ['gap', 'rowGap', 'columnGap', 'paddingTop', 'paddingRight', 'paddingBottom', 'paddingLeft'].forEach((k) => {
        const v = cs[k]; if (v && v !== 'normal') { const n = parseFloat(v); if (n % 4 !== 0) multiples.push([e.className || e.tagName, k, v]); }
      });
      if (e.matches('button, a')) touch.push([e.tagName, cs.touchAction]);
    }
    if (e.matches('.board-name')) (weights.name = weights.name || new Set()).add(cs.fontWeight);
    if (e.matches('.board-k')) (weights.label = weights.label || new Set()).add(cs.fontWeight);
    if (e.matches('.board-line')) (weights.meta = weights.meta || new Set()).add(cs.fontWeight);
    if (e.matches('.board-card')) borders.push([cs.borderTopColor, line]);
  });
  return { scheme: matchMedia('(prefers-color-scheme: dark)').matches ? 'dark' : 'light', texts, glyphs, multiples, touch,
    weights: Object.fromEntries(Object.entries(weights).map(([k, v]) => [k, [...v]])), borders };
})()"""


def test_wb25_contrast_touch_action_spacing_weights_and_borders_in_both_colour_schemes(
    tmp_path, srv
):
    doc = big_doc()
    with HostChrome(tmp_path / "chrome-wb25", window="1300,1200") as c:
        for scheme in ("light", "dark"):
            c.emulate_media({"prefers-color-scheme": scheme})
            load(
                c,
                srv,
                {"status": doc, "here": address_answer(["w-0"])},
                storage={"rcm.token": "tok-admin", "rcm.board": None},
                freeze=GEN_MS,
            )
            wait(c, f"document.querySelectorAll('#board [data-board-card]').length === {BIG_CARDS}")
            got = c.eval(LUM)
            assert got["scheme"] == scheme, got["scheme"]
            low = [t for t in got["texts"] if t[1] < 4.5]
            assert not low, (scheme, low[:6])
            assert got["glyphs"] and all(g[1] >= 3.0 for g in got["glyphs"]), (
                scheme,
                got["glyphs"],
            )
            assert {g[0] for g in got["glyphs"]} >= {"busy", "idle", "down", "held"}
            assert all(t[1] == "manipulation" for t in got["touch"]) and got["touch"], got["touch"]
            assert not got["multiples"], (scheme, got["multiples"][:8])
            assert got["weights"] == {"name": ["600"], "label": ["500"], "meta": ["400"]}, got[
                "weights"
            ]
            assert got["borders"] and all(b[0] == b[1] for b in got["borders"]), got["borders"][:2]
            shot(c, f"board-big-1300-ko-{scheme}")
        assert c.page_errors() == []


def test_wb26_nothing_in_the_board_moves_and_reduced_motion_stops_everything(tmp_path, srv):
    doc = big_doc()
    probe = """(() => {
      const anim = document.getAnimations().filter((a) => a.effect && a.effect.target && a.effect.target.closest && a.effect.target.closest('#board, #summary')).length;
      const trans = [...document.querySelectorAll('#board, #board *, #summary, #summary *')].map((e) => {
        const cs = getComputedStyle(e);
        const durs = cs.transitionDuration.split(',').map((x) => parseFloat(x) * (x.includes('ms') ? 0.001 : 1));
        const props = cs.transitionProperty.split(',').map((x) => x.trim());
        return props.map((p, i) => [p, durs[i % durs.length]]);
      }).flat().filter((x) => x[1] > 0);
      return { reduce: matchMedia('(prefers-reduced-motion: reduce)').matches, anim, trans }; })()"""
    with HostChrome(tmp_path / "chrome-wb26", window="1300,1000") as c:
        for mode in ("reduce", "no-preference"):
            c.emulate_media({"prefers-reduced-motion": mode})
            load(c, srv, {"status": doc}, storage={"rcm.token": "tok-alice"})
            wait(c, f"document.querySelectorAll('#board [data-board-card]').length === {BIG_CARDS}")
            got = c.eval(probe)
            assert got["reduce"] is (mode == "reduce")
            assert got["anim"] == 0, got
            if mode == "reduce":
                assert got["trans"] == [], got["trans"]
            else:
                # 움직이는 것이 있다면 transform · opacity 만, 150ms 이하, `all` 은 없다
                assert all(p in ("transform", "opacity") and d <= 0.15 for p, d in got["trans"]), (
                    got["trans"]
                )
        assert c.page_errors() == []


SHIFT_JS = """(() => {
  window.__shift = 0;
  new PerformanceObserver((l) => { for (const e of l.getEntries()) if (!e.hadRecentInput) window.__shift += e.value; }).observe({ type: 'layout-shift', buffered: false });
  const box = (e) => { const b = e.getBoundingClientRect(); return [Math.round(b.top * 10) / 10, Math.round(b.height * 10) / 10]; };
  window.__boxes = () => ({ sums: [...document.querySelectorAll('.sum')].map(box), cards: [...document.querySelectorAll('#board .board-card')].map(box), head: box(document.querySelector('[data-queue-header]')), queue: box(document.querySelector('#queue')) });
})()"""


def test_wb27_changing_values_move_no_box_and_shift_no_layout(tmp_path, srv):
    def doc(
        busy: bool,
        cpu: float,
        long_text: bool,
        assigned: int = 3,
        shared: int = 0,
        mode: str = "",
    ) -> dict[str, Any]:
        lanes = [
            lane(None, 1, "idle"),
            lane("build-01", 1, "busy" if busy else "idle", job_id=812 if busy else None),
            lane("build-01", 2, "idle"),
            lane("linux-01", 1, "idle", "linux"),
        ]
        if mode == "held":  # 레인 둘 모두 바빠서 기다린다 — 카드 상태가 「바빠서 기다림」
            hold = {"hold_code": "cpu_busy", "hold_detail": {"cpu_busy": 93}}
            lanes[1] = lane("build-01", 1, "held", **hold)
            lanes[2] = lane("build-01", 2, "held", **hold)
        if mode == "down":  # 두 레인 모두 끊겼다 — 카드 상태가 「연결 끊김」
            lanes[1] = lane("build-01", 1, "down", since="2026-09-04T00:49:12Z")
            lanes[2] = lane("build-01", 2, "down", since="2026-09-04T00:49:12Z")
        queue = [
            waiting_row(
                31 + i,
                target_worker="build-01",
                position=i + 1,
                preset="p" * (60 if long_text else 3),
            )
            for i in range(assigned)
        ]
        # 기다리는 작업의 합은 늘 같다(큐 표의 높이가 그대로여야 아래 절이 움직이지 않는다) — 나뉨만 바뀐다
        queue += [
            waiting_row(900 + i, position=50 + i, preset="p" * (60 if long_text else 3))
            for i in range(shared)
        ]
        if busy:
            queue.insert(
                0,
                running_row(
                    812,
                    ran_on="build-01",
                    lane=1,
                    preset="gate-full" + ("-x" * 30 if long_text else ""),
                ),
            )
        st = multi_doc(lanes=lanes, queue=queue)
        st["pools"][0]["hosts"][1]["cpu"]["busy"] = cpu
        return st

    states = [
        doc(True, 20, False, 12, 0),
        doc(False, 92, False, 0, 12),
        doc(True, 40, True, 6, 6),
        doc(False, 10, True, 1, 11),
        doc(True, 20, False, 12, 0),
    ]
    # 워커가 바빠서 기다리거나 끊기는 것은 사건이다 — 위의 요약 칸이 말을 보탤 수 있다. 그래서 이 상태들은
    # 워커 절 안의 상자(카드 높이 · 절 안에서의 자리)만 같은 것을 본다
    events = [
        doc(False, 93, False, 3, 9, "held"),
        doc(False, 40, True, 3, 9, "down"),
        doc(False, 10, False, 3, 9, "held"),
        doc(True, 20, False, 12, 0),
    ]
    with HostChrome(tmp_path / "chrome-wb27", window="1300,1100") as c:
        load(
            c,
            srv,
            {"status": states[0]},
            storage={"rcm.token": "tok-alice", "rcm.computer": "main:main-01"},
            freeze=GEN_MS,
        )
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 3")
        c.eval(SHIFT_JS)
        base = c.eval("window.__boxes()")
        for st in states[1:] + states[:1]:
            refetch(c, st)
            c.eval("window.__stub.clock += 2000")
            c.frames(3)
            now = c.eval("window.__boxes()")
            for key in ("sums", "cards"):
                for a, b in zip(base[key], now[key], strict=True):
                    assert abs(a[0] - b[0]) <= 1 and abs(a[1] - b[1]) <= 1, (
                        key,
                        base[key],
                        now[key],
                    )
            assert (
                abs(base["head"][0] - now["head"][0]) <= 1
                and abs(base["queue"][0] - now["queue"][0]) <= 1
            ), (base, now)
        assert c.eval("window.__shift") <= 0.001, c.eval("window.__shift")
        inside = "(() => { const b = document.querySelector('#board').getBoundingClientRect().top; return [...document.querySelectorAll('#board .board-card')].map((e) => { const r = e.getBoundingClientRect(); return [Math.round((r.top - b) * 10) / 10, Math.round(r.height * 10) / 10]; }); })()"
        base_inside = c.eval(inside)
        for st in events:
            refetch(c, st)
            c.eval("window.__stub.clock += 2000")
            c.frames(3)
            now_inside = c.eval(inside)
            assert len(now_inside) == len(base_inside)
            for a, b in zip(base_inside, now_inside, strict=True):
                assert abs(a[0] - b[0]) <= 1 and abs(a[1] - b[1]) <= 1, (base_inside, now_inside)
        assert c.page_errors() == []


def test_wb28_names_and_ids_survive_a_language_switch_and_no_forbidden_phrase_shows(tmp_path, srv):
    lanes = [
        lane(None, 1, "idle"),
        lane(LONG, 1, "idle"),
        lane(LONG2, 1, "busy", job_id=812),
        lane(KO_LONG, 1, "idle"),
    ]
    st = multi_doc(
        lanes=lanes,
        queue=[
            running_row(812, ran_on=LONG2, lane=1, requester={"name": "r" * 45, "label": "r" * 45})
        ],
    )
    grab = "[...document.querySelectorAll('#board [data-board-card]')].map((e) => [e.querySelector('.board-name').title, e.querySelector('.board-name').textContent])"
    with HostChrome(tmp_path / "chrome-wb28", window="1300,1000") as c:
        load(c, srv, {"status": st}, storage={"rcm.token": "tok-alice"})
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 4")
        ko = c.eval(grab)
        assert {t for t, _ in ko} == {"main-01", LONG, LONG2, KO_LONG}
        tails = {n for t, n in ko if t in (LONG, LONG2)}
        assert len(tails) == 2, tails  # 두 이름의 끝 토막이 달라 둘이 구별된다
        c.eval("document.querySelector('#lang-btn').click()")
        wait(c, "document.querySelector('#board').textContent.includes('working')")
        assert c.eval(grab) == ko
        assert (
            c.eval("document.querySelector('#board [data-board-goto=\"812\"]').textContent")
            == "#812"
        )
        stripped = c.eval(
            "(() => { const e = document.querySelector('#board').cloneNode(true); e.querySelectorAll('.board-name').forEach((n) => n.remove()); return e.textContent; })()"
        )
        assert not re.search(r"[가-힣]", stripped), stripped
        upper = c.eval("document.body.innerText").upper()
        assert "NO HOST SAMPLE" not in upper and "NO WORKERS" not in upper
        assert c.page_errors() == []


def test_wb22_ten_workers_fit_a_phone_in_about_one_screen_and_one_worker_pools_sit_side_by_side(
    tmp_path, srv
):
    def ten() -> dict[str, Any]:
        lanes = [lane(None, 1, "idle")]
        queue: list[dict] = []
        for i in range(10):
            busy = i % 2 == 0
            name = f"build-{i:02d}"
            lanes.append(
                lane(name, 1, "busy" if busy else "idle", job_id=500 + i if busy else None)
            )
            if busy:
                queue.append(running_row(500 + i, ran_on=name, lane=1))
        queue.append(waiting_row(600, target_worker="build-00", position=1))
        return multi_doc(lanes=lanes, queue=queue)

    def three_pools() -> dict[str, Any]:
        lanes = [
            lane(None, 1, "idle"),
            lane("mac-a", 1, "idle", "mac"),
            lane("lin-a", 1, "idle", "linux"),
        ]
        st = multi_doc(lanes=lanes, queue=[])
        st["pools"][1]["name"] = "linux"
        st["pools"].append({**st["pools"][1], "name": "mac", "hosts": []})
        return st

    with HostChrome(tmp_path / "chrome-height", window="1300,1000") as c:
        c.viewport(390, 844, mobile=True)
        load(c, srv, {"status": ten()}, storage={"rcm.token": "tok-alice"})
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 11")
        h = c.eval("document.querySelector('#board').getBoundingClientRect().height")
        assert h <= 844 * 1.3, f"11 folded cards take {h / 844:.2f} screens"
        shot(c, "board-w10-390-height")
        c.viewport(1280, 900)
        load(c, srv, {"status": three_pools()}, storage={"rcm.token": "tok-alice"})
        wait(c, "document.querySelectorAll('#board [data-board-card]').length === 3")
        tops = c.eval(
            "[...document.querySelectorAll('#board .board-group')].map((e) => Math.round(e.getBoundingClientRect().top))"
        )
        assert len(tops) == 3 and max(tops) - min(tops) <= 1, (
            f"one-worker pools should share a row: {tops}"
        )
        assert c.page_errors() == []


def test_wb43_wb22_guidance_is_whole_when_the_queue_is_unreadable_and_a_pool_has_no_worker(
    tmp_path, srv
):
    bad: list[str] = []
    unreadable = big_doc()
    for p in unreadable["pools"]:
        p["queue"] = None
        p["queue_error"] = "boom"
    noworker = big_doc()
    # 세 자리 숫자와 가득 찬 값도 한 줄에 든다 — 부하 줄은 판정 낱말 없이 숫자 셋이다
    for h in noworker["pools"][0]["hosts"]:
        h["cpu"]["busy"] = 100
        h["memory"]["used_bytes"] = h["memory"]["total_bytes"]
        h["gpu"] = {"util_pct": 100}
    # 띄어쓰기 없는 긴 풀 이름도 풀 머리 줄 안에서 줄어든다(폰 폭을 밀지 않는다)
    noworker["pools"].append(
        {
            "name": "pool-" + "p" * 60,
            "lanes": 1,
            "queue": [waiting_row(2003, position=1)],
            "queue_error": None,
            "recent": [],
            "recent_count": 0,
            "recent_error": None,
            "medians": {},
            "medians_error": None,
            "hosts": [],
            "hosts_error": None,
        }
    )
    noworker["pools"].append(
        {
            "name": "ios",
            "lanes": 1,
            "queue": [waiting_row(2001, position=1), waiting_row(2002, position=2)],
            "queue_error": None,
            "recent": [],
            "recent_count": 0,
            "recent_error": None,
            "medians": {},
            "medians_error": None,
            "hosts": [],
            "hosts_error": None,
        }
    )
    with HostChrome(tmp_path / "chrome-notes", window="1300,1000") as c:
        for label, doc in (("unreadable", unreadable), ("noworker", noworker)):
            load(c, srv, {"status": doc}, storage={"rcm.token": "tok-alice"})
            wait(c, "document.querySelectorAll('#board .board-card').length >= 2")
            for lang in ("ko", "en"):
                if c.eval("document.documentElement.lang") != lang:
                    c.eval("document.querySelector('#lang-btn').click()")
                for width, height in WIDTHS:
                    c.viewport(width, height, mobile=width <= 500)
                    c.frames(2)
                    wait(c, f"document.documentElement.clientWidth === {width}")
                    # 펼친 카드의 안내를 재려고 모두 펼친다(폰 폭에서도)
                    c.eval(
                        "document.querySelectorAll('#board [data-board-toggle][aria-expanded=false]').forEach((b) => b.click())"
                    )
                    c.frames(2)
                    m = c.eval(MEASURE)
                    m["page"] = c.eval(OVERFLOW_JS)
                    assert m["notes"], (label, lang, width)
                    for sw, cw, t, over in m["notes"]:
                        if sw > cw or over > 0.5:
                            bad.append(f"{label} {lang}@{width}: cut {sw}>{cw}: {t}")
                    page = m["page"]
                    if page["scrollWidth"] > page["clientWidth"] + 1 or page["wide"]:
                        bad.append(
                            f"{label} {lang}@{width}: page overflows {page['scrollWidth']}>{page['clientWidth']}"
                        )
            if label == "noworker":
                assert "ios" in c.eval("document.querySelector('#board').textContent")
        assert c.page_errors() == []
    assert not bad, "\n".join(bad)
