"""같은 망의 다른 메인 띠와 합치기 대화상자(M9 PR6, `docs/m9-workplan.md` §4.8 · HO134).

진짜 Chrome(CDP)으로 본다. `/api/status` 는 시험이 띄운 임시 서버가 답하고, 그 문서에 시험이
`coordinators_seen` 을 끼운다. `/api/merge` 는 대체 서버가 받아 요청을 `calls` 에 남긴다.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from test_server import Server
from test_web_browser import Chrome
from test_web_browser_nearby import _js_wait, _q, needs_chrome

OTHER = {
    "name": "build-02",
    "url": "http://192.0.2.20:8787",
    "version": "1.0.0",
    "same_identity": False,
}
SAME = dict(OTHER, name="build-03", url="http://192.0.2.21:8787", same_identity=True)

FAKE_JS = r"""
(() => {
  const F = window.rcmFake = Object.assign({ seen: null, merge: null, paused: null,
    handover: null, calls: [] }, __CONFIG__);
  const admin = "Bearer " + __ADMIN__;
  const answer = (status, body) => Promise.resolve(new Response(JSON.stringify(body),
    { status: status, headers: { "Content-Type": "application/json" } }));
  const real = window.fetch.bind(window);
  window.fetch = (path, opts) => {
    const o = opts || {}, method = o.method || "GET", p = String(path);
    if (p === "/api/status") {
      return real(path, opts).then((r) => r.json().then((doc) => {
        doc.coordinators_seen = F.seen;
        if (F.handover !== null) doc.handover = F.handover;
        if (F.paused !== null) doc.server.paused = F.paused;
        return new Response(JSON.stringify(doc),
          { status: r.status, headers: { "Content-Type": "application/json" } });
      }));
    }
    if (p === "/api/merge" || p === "/resume" || p.startsWith("/api/handover")) {
      F.calls.push([method, p, o.body ? JSON.parse(o.body) : null]);
      if ((o.headers || {}).Authorization !== admin) return answer(403, { error: "no" });
      if (method === "GET") {
        return answer(200, { merge: null, counts: { jobs: 0, scheduled: 0, paired: 1,
          latest_not_before: null } });
      }
      const reply = () => answer(F.merge_status || 200, F.merge_reply || { handover: {
        id: "m1", kind: "merge", state: "merging", to_url: "http://192.0.2.20:8787" } });
      if (F.merge_hold && method === "POST" && p === "/api/merge") {
        return new Promise((go) => { window.rcmRelease = () => go(reply()); });
      }
      return reply();
    }
    return real(path, opts);
  };
})();
"""

BANNER = "document.getElementById('coordinator-banner')"
BANNER_TEXT = f"({BANNER} ? {BANNER}.innerText : '')"
DLG = "document.getElementById('merge-dialog')"


def _seen(*servers: dict[str, Any]) -> dict[str, Any]:
    return {"checked_at": "2026-12-08T01:00:00Z", "error": None, "servers": list(servers)}


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    yield s
    s.close()


def _open(c: Chrome, srv: Server, config: dict[str, Any], *, lang: str = "ko") -> None:
    source = FAKE_JS.replace("__CONFIG__", json.dumps(config)).replace(
        "__ADMIN__", json.dumps(srv.tokens["admin"])
    )
    c.call("Page.addScriptToEvaluateOnNewDocument", {"source": source})
    tok = json.dumps(srv.tokens["admin"])
    c.call(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": f"localStorage.setItem('rcm.token', {tok});"},
    )
    c.open(
        f"http://127.0.0.1:{srv.port}/?poll=1&lang={lang}",
        ready_js="!!document.getElementById('summary') && !!document.querySelector('[data-yours]')",
    )
    c.frames(3)


@needs_chrome
@pytest.mark.parametrize("width", [320, 360, 390])
@pytest.mark.parametrize("lang", ["ko", "en"])
def test_ho134_the_band_offers_a_merge_into_another_identity_main(srv, tmp_path, width, lang):
    with Chrome(tmp_path / f"chrome-ho134-{width}-{lang}", window="500,900") as c:
        c.viewport(width, 800, mobile=True)
        _open(c, srv, {"seen": _seen(OTHER)}, lang=lang)
        _js_wait(c, f"{BANNER_TEXT}.includes('build-02')")
        assert (
            c.eval(_q("#coordinator-banner [data-merge-to]", ".getAttribute('data-merge-to')"))
            == (OTHER["url"])
        )
        assert c.eval("document.documentElement.scrollWidth - window.innerWidth") <= 0
        c.eval(_q("#coordinator-banner [data-merge-to]", ".click()"))
        _js_wait(c, f"{DLG} !== null && {DLG}.open")
        assert "build-02" in c.eval(f"{DLG}.innerText")
        c.eval(_q("#merge-dialog [data-merge-go]", ".click()"))
        _js_wait(c, "window.rcmFake.calls.some(x => x[0] === 'POST' && x[1] === '/api/merge')")
        posted = [
            x
            for x in json.loads(c.eval("JSON.stringify(window.rcmFake.calls)"))
            if x[0] == "POST" and x[1] == "/api/merge"
        ]
        assert posted[0][2] == {"url": OTHER["url"]}
        assert c.page_errors() == []


@needs_chrome
def test_ho134_the_same_identity_line_is_red_and_has_no_merge_button(srv, tmp_path):
    with Chrome(tmp_path / "chrome-ho134-same", window="1200,900") as c:
        _open(c, srv, {"seen": _seen(SAME)})
        _js_wait(c, f"{BANNER_TEXT}.includes('build-03')")
        assert c.eval(_q("#coordinator-banner [data-coordinator-line='same']", " !== null")) is True
        assert c.eval(_q("#coordinator-banner [data-merge-to]", " === null")) is True
        assert c.page_errors() == []


@needs_chrome
def test_ho134_a_blocked_search_says_unknown_and_a_gone_server_offers_resume(srv, tmp_path):
    blocked = {"checked_at": "2026-12-08T01:00:00Z", "error": "EPERM", "servers": None}
    with Chrome(tmp_path / "chrome-ho134-blocked", window="1200,900") as c:
        _open(c, srv, {"seen": blocked})
        _js_wait(c, _q("#coordinator-banner [data-coordinator-line='blocked']", " !== null"))
        assert c.page_errors() == []
    paused = {"by": "rcm", "at": "2026-12-08T01:00:00Z", "reason": "identity_conflict"}
    with Chrome(tmp_path / "chrome-ho134-gone", window="1200,900") as c:
        _open(c, srv, {"seen": _seen(), "paused": paused})
        _js_wait(c, _q("#coordinator-banner [data-coordinator-line='gone']", " !== null"))
        c.eval(_q("#coordinator-banner [data-merge-resume]", ".click()"))
        _js_wait(c, "window.rcmFake.calls.some(x => x[1] === '/resume')")
        assert c.page_errors() == []


@needs_chrome
def test_ho134_a_merging_main_shows_the_line_and_a_cancel_button(srv, tmp_path):
    merging = {"state": "merging", "target": None, "to_url": OTHER["url"]}
    with Chrome(tmp_path / "chrome-ho134-merging", window="1200,900") as c:
        _open(c, srv, {"seen": _seen(OTHER), "handover": merging})
        _js_wait(c, _q("#coordinator-banner [data-coordinator-line='merging']", " !== null"))
        c.eval(_q("#coordinator-banner [data-merge-cancel]", ".click()"))
        _js_wait(c, "window.rcmFake.calls.some(x => x[0] === 'DELETE')")
        assert c.page_errors() == []


def _press_merge(c: Chrome) -> None:
    c.eval(_q("#coordinator-banner [data-merge-to]", ".click()"))
    _js_wait(c, f"{DLG} !== null && {DLG}.open")
    c.eval(_q("#merge-dialog [data-merge-go]", ".click()"))


@needs_chrome
def test_review1_low4_a_scheduled_refusal_shows_the_count_the_server_sent(srv, tmp_path):
    reply = {"error": "scheduled", "code": "merge_has_scheduled", "scheduled": 2}
    config = {"seen": _seen(OTHER), "merge_status": 409, "merge_reply": reply}
    with Chrome(tmp_path / "chrome-r1-low4", window="1200,900") as c:
        _open(c, srv, config)
        _js_wait(c, _q("#coordinator-banner [data-merge-to]", " !== null"))
        _press_merge(c)
        _js_wait(c, f"{DLG}.querySelector('[data-merge-status]').innerText.includes('2')")
        assert c.page_errors() == []


@needs_chrome
def test_review1_unknown6_a_merge_answer_after_a_token_change_is_dropped(srv, tmp_path):
    with Chrome(tmp_path / "chrome-r1-late", window="1200,900") as c:
        _open(c, srv, {"seen": _seen(OTHER), "merge_hold": True})
        _js_wait(c, _q("#coordinator-banner [data-merge-to]", " !== null"))
        _press_merge(c)
        _js_wait(c, "typeof window.rcmRelease === 'function'")
        c.eval(
            "(() => { localStorage.setItem('rcm.token', 'tok-other-tab');"
            " window.dispatchEvent(new StorageEvent('storage',"
            " {key: 'rcm.token', newValue: 'tok-other-tab'})); })()"
        )
        c.frames(2)
        c.eval("window.rcmRelease()")
        c.frames(3)
        assert c.eval(f"{DLG}.open") is True  # 늦은 성공이 창을 닫지 않는다
        assert c.eval(_q("#merge-dialog [data-merge-go]", ".disabled")) is False
        assert c.page_errors() == []
