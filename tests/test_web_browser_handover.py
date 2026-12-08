"""메인 바꾸기 화면(M9 PR5) — 명세는 `docs/M9-workplan.md` §4.7 이고 서버 라우트는 PR3 이 만든다.

화면 시험은 진짜 Chrome(CDP)으로 본다. 서버의 교체 라우트(`/api/handover*`)와 기기 목록은
명세가 얼린 모양으로 답하는 대체 서버를 페이지에 심는다(`fetch` 를 가로챈다 — app.js 의 진짜
배선이 그대로 지난다). 나머지 요청은 시험이 띄운 임시 서버로 간다(127.0.0.1 · 임의 포트 · 임시
data_dir). 두 출처가 필요한 행(HO127 · HO160 · HO175 · HO176)은 서버를 둘 띄운다.

시간은 벽시계로 기다리지 않는다. 2초 · 5초 · 10초 타이머(대화상자의 2초 읽기, 기기 목록과 상태
갱신)는 대체 서버가 붙잡아 두고 시험이 `rcmTick(<ms>)` 로 손수 푼다. 옮겨 가는 이동만 짧은 진짜
타이머를 쓰며, 시험은 그 결과를 마감 있는 폴링으로 본다.
"""

from __future__ import annotations

import http.client
import json
import threading
from typing import Any

import pytest

from remote_ci_monitor.config import ServerConfig
from remote_ci_monitor.handover import worker_config_path
from remote_ci_monitor.retired import moved_page, serve_retired
from test_server import Server
from test_web_browser import Chrome
from test_web_browser_devices import _worker
from test_web_browser_nearby import _js_wait, _q, needs_chrome

TO_URL = "http://192.0.2.20:8787"
JUNK = "J" * 43  # 서버가 모르는 형식 맞는 토큰

#: `fetch` 와 타이머를 가로채는 대체 서버. `window.rcmFake` 를 시험이 고친다.
#: - `devices` · `targets`: 기기 줄과 대상 자격(`GET /api/handover/targets` 는 목록을 바로 준다).
#: - `handover`: `GET /api/handover` 의 답 문서. `POST /api/handover` 도 같은 문서로 답한다.
#: - `status_handover`: `/api/status` 의 최상위 `handover` 에 끼울 값. `moved` 가 주소면
#:   `/api/status` 는 503 `handed_over`(+ `to_url`)로 답한다.
#: - `whoami`: 토큰 → HTTP 상태(숫자) 또는 200 본문.
#: - `calls`: 받은 요청 `[메서드, 경로, 본문]`. 관리자 아닌 토큰은 403, 토큰이 없으면 401.
FAKE_JS = r"""
(() => {
  if (__ONLY_PORT__ && String(location.port) !== __ONLY_PORT__) return;
  const F = window.rcmFake = Object.assign({ devices: [], targets: [],
    handover: { handover: null, last: null }, status_handover: null, moved: null, whoami: {},
    calls: [] }, __CONFIG__);
  const admin = "Bearer " + __ADMIN__;
  const alice = "Bearer " + __ALICE__;
  // 2초 · 4초 넘는 타이머는 잡아 둔다 — rcmTick(ms) 가 그 길이로 건 것을 한 번 돌린다
  const later = window.setTimeout.bind(window), drop = window.clearTimeout.bind(window);
  const laterI = window.setInterval.bind(window), dropI = window.clearInterval.bind(window);
  const held = new Map();
  let next = 1e9;
  const holds = (ms) => ms === 2000 || ms >= 4000;
  window.setTimeout = (fn, ms, ...rest) => {
    if (!holds(ms)) return later(fn, ms, ...rest);
    next += 1;
    held.set(next, { fn: fn, ms: ms, every: false });
    return next;
  };
  window.clearTimeout = (id) => { if (!held.delete(id)) drop(id); };
  window.setInterval = (fn, ms, ...rest) => {
    if (!holds(ms)) return laterI(fn, ms, ...rest);
    next += 1;
    held.set(next, { fn: fn, ms: ms, every: true });
    return next;
  };
  window.clearInterval = (id) => { if (!held.delete(id)) dropI(id); };
  window.rcmTick = (ms) => {
    const due = [...held].filter(([, t]) => t.ms === ms);
    due.forEach(([id, t]) => { if (!t.every) held.delete(id); });
    due.forEach(([, t]) => t.fn());
    return due.length;
  };
  const iso = () => new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
  const answer = (status, body) => Promise.resolve(new Response(JSON.stringify(body),
    { status: status, headers: { "Content-Type": "application/json" } }));
  const real = window.fetch.bind(window);
  window.fetch = (path, opts) => {
    const o = opts || {}, method = o.method || "GET", p = String(path);
    const auth = (o.headers || {}).Authorization;
    if (p === "/api/whoami" && auth && F.whoami[auth.slice(7)] !== undefined) {
      const w = F.whoami[auth.slice(7)];
      return typeof w === "number" ? answer(w, { error: "fake" }) : answer(200, w);
    }
    if (p === "/api/status") {
      if (F.moved) {
        return answer(503, { error: "handed over", code: "handed_over", to_url: F.moved });
      }
      return real(path, opts).then((r) => r.json().then((doc) => {
        if (F.status_handover !== null) doc.handover = F.status_handover;
        return new Response(JSON.stringify(doc),
          { status: r.status, headers: { "Content-Type": "application/json" } });
      }));
    }
    const ours = /^\/api\/(devices|handover)|^\/pair/.test(p);
    if (!ours) return real(path, opts);
    const body = o.body ? JSON.parse(o.body) : null;
    F.calls.push([method, p, body]);
    if (auth === alice) return answer(403, { error: "not an admin token" });
    if (auth !== admin) return answer(401, { error: "no token" });
    if (method === "GET" && p === "/api/devices") {
      return answer(200, { v: 1, generated_at: iso(), devices: F.devices });
    }
    if (method === "GET" && p === "/api/handover/targets") return answer(200, F.targets);
    if (p === "/api/handover" || p.startsWith("/api/handover?")) {
      if (method === "GET" && F.handover_status) {
        return answer(F.handover_status, { error: "fake" });
      }
      if (method === "DELETE") {
        return answer(200, { handover: null,
          last: { id: "h1", outcome: "cancelled", code: "admin_cancelled", at: iso() } });
      }
      return answer(200, F.handover);
    }
    if (method === "POST" && p === "/api/handover/start") return answer(200, F.handover);
    if (method === "POST" && p === "/api/handover/live") return answer(200, { state: "live" });
    if (method === "GET" && p === "/pair/nearby") {
      return answer(200, { v: 1, search: null, devices_truncated: 0,
        advertise: { on: true, name: "main", error: null }, devices: [],
        viewers: { recorded: true, since: iso(), rows: [], evicted: 0 } });
    }
    return answer(404, { error: "not in the fake server: " + method + " " + p });
  };
})();
"""


def _fake_source(config: dict[str, Any], srv: Server, only_port: int | None = None) -> str:
    return (
        FAKE_JS.replace("__CONFIG__", json.dumps(config))
        .replace("__ADMIN__", json.dumps(srv.tokens["admin"]))
        .replace("__ALICE__", json.dumps(srv.tokens["alice"]))
        .replace("__ONLY_PORT__", json.dumps(str(only_port)) if only_port else "null")
    )


def _view(state: str = "offered", **patch: Any) -> dict[str, Any]:
    """`GET /api/handover` 의 `handover`(§4.3 · `_view`) — 점검 답이 아직 없는 제안."""
    d: dict[str, Any] = {
        "id": "h1",
        "kind": "handover",
        "state": state,
        "target": "build-01",
        "to_url": None,
        "phase": None,
        "done_bytes": None,
        "total_bytes": None,
        "running": 0,
        "uploading": 0,
        "bundles_busy": 0,
        "preflight": None,
        "lease_until": None,
        "target_silent": False,
        "target_unreachable": False,
    }
    d.update(patch)
    return d


def _doc(h: dict[str, Any] | None, last: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"handover": h, "last": last}


def _summary(state: str, **patch: Any) -> dict[str, Any]:
    """`/api/status` 최상위 `handover`(`handover_summary`)."""
    d: dict[str, Any] = {
        "state": state,
        "target": "build-02",
        "to_url": TO_URL,
        "phase": None,
        "done_bytes": None,
        "total_bytes": None,
        "target_silent": False,
        "target_unreachable": False,
    }
    d.update(patch)
    return d


TARGETS = [
    {"name": "build-01", "eligible": True, "reason": None},
    {"name": "build-02", "eligible": False, "reason": "unpaired"},
    {"name": "build-03", "eligible": False, "reason": "down"},
]
MISSING = [
    {"kind": "preset", "name": "gate", "path": "/opt/build/gate/tools/very/long/path/to/wrap"}
]
READY = {
    "ready": True,
    "code": None,
    "missing": MISSING,
    "free_bytes": 340_000_000_000,
    "need_bytes": 2_000_000_000,
    "dh_b": "ab",
}

DLG = "document.getElementById('handover-dialog')"
OPEN = f"({DLG} !== null && {DLG}.open)"
DTEXT = f"{DLG}.innerText"
START_SHOWN = (
    f"(({DLG}.querySelector('[data-handover-start]') || {{hidden: true}}).hidden === false)"
)
BANNER = "document.getElementById('coordinator-banner')"
BANNER_TEXT = f"({BANNER} ? {BANNER}.innerText : '')"
TO_BUTTONS = "document.querySelectorAll('#nearby [data-handover-to]').length"


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    yield s
    s.close()


@pytest.fixture
def srv_b(tmp_path):
    s = Server(tmp_path / "b", workers=False)
    yield s
    s.close()


def _fake(c: Chrome, **patch: Any) -> None:
    c.eval(f"(() => {{ Object.assign(window.rcmFake, {json.dumps(patch)}); return true; }})()")


def _calls(c: Chrome, method: str, path: str) -> list[Any]:
    calls = json.loads(c.eval("JSON.stringify(window.rcmFake.calls)"))
    return [body for m, p, body in calls if (m, p.split("?")[0]) == (method, path)]


def _tick(c: Chrome, ms: int) -> None:
    assert c.eval(f"window.rcmTick({ms})") >= 1, f"no {ms} ms timer is armed"
    c.frames(3)


def _open_nearby(
    c: Chrome,
    srv: Server,
    config: dict[str, Any],
    *,
    token: str | None = "admin",
    lang: str = "ko",
    ready: str | None = None,
) -> str:
    c.call("Page.addScriptToEvaluateOnNewDocument", {"source": _fake_source(config, srv)})
    if token is not None:
        tok = json.dumps(srv.tokens[token])
        c.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": f"localStorage.setItem('rcm.token', {tok});"},
        )
    base = f"http://127.0.0.1:{srv.port}/?poll=1&lang={lang}"
    tab = "document.getElementById('nearby') && !document.getElementById('nearby').hidden"
    c.open(base + "#/nearby", ready_js=ready or tab)
    return base


def _open_queue(
    c: Chrome, srv: Server, config: dict[str, Any], *, token: str | None = "admin", lang: str = "ko"
) -> None:
    c.call("Page.addScriptToEvaluateOnNewDocument", {"source": _fake_source(config, srv)})
    if token is not None:
        tok = json.dumps(srv.tokens[token])
        c.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": f"localStorage.setItem('rcm.token', {tok});"},
        )
    c.open(
        f"http://127.0.0.1:{srv.port}/?poll=1&lang={lang}",
        ready_js="!!document.getElementById('summary') && !!document.querySelector('[data-yours]')",
    )
    c.frames(3)


def _press(c: Chrome, name: str = "build-01") -> None:
    c.eval(_q(f'#nearby [data-handover-to="{name}"]', ".click()"))
    _js_wait(c, OPEN)


# ── 기기 줄 ───────────────────────────────────────────────────────────────────


@needs_chrome
def test_ho122_the_button_is_on_the_paired_live_row_only_and_the_others_say_why(srv, tmp_path):
    devices = [_worker("build-01"), _worker("build-02"), _worker("build-03", state="down")]
    with Chrome(tmp_path / "chrome-ho122", window="1200,900") as c:
        _open_nearby(c, srv, {"devices": devices, "targets": TARGETS})
        _js_wait(c, f"{TO_BUTTONS} === 1")
        assert (
            c.eval(_q("#nearby [data-handover-to]", ".getAttribute('data-handover-to')"))
            == "build-01"
        )
        rows = c.eval(
            "JSON.stringify([...document.querySelectorAll('#nearby [data-device]')]"
            ".map(r => [r.getAttribute('data-device'), r.innerText]))"
        )
        by_name = dict(json.loads(rows))
        assert "메인으로 바꾸기" in by_name["build-01"]
        assert "메인이 될 수 없습니다" in by_name["build-02"]
        assert "짝짓기 코드" in by_name["build-02"]
        assert "메인으로 바꾸기" not in by_name["build-02"]
        assert "연결이 끊겼" in by_name["build-03"]
        assert "메인으로 바꾸기" not in by_name["build-03"]
        assert c.page_errors() == []


@needs_chrome
def test_ho123_a_read_only_token_never_asks_for_targets_and_has_no_button(srv, tmp_path):
    reason = _q("#nearby [data-nearby-admin-only]") + " !== null"
    with Chrome(tmp_path / "chrome-ho123", window="1200,900") as c:
        _open_nearby(
            c,
            srv,
            {"devices": [_worker("build-01")], "targets": TARGETS},
            token="alice",
            ready=reason,
        )
        c.frames(3)
        assert _calls(c, "GET", "/api/handover/targets") == []
        assert (
            c.eval(
                "JSON.stringify(window.rcmFake.calls.filter(x => x[1].startsWith('/api/handover')))"
            )
            == "[]"
        )
        assert c.eval(TO_BUTTONS) == 0
        assert c.page_errors() == []


# ── 대화상자 ──────────────────────────────────────────────────────────────────


@needs_chrome
def test_ho124_the_dialog_shows_what_cannot_run_before_the_start_button_appears(srv, tmp_path):
    devices = [_worker("build-01")]
    offered = _doc(_view("offered"))
    ready = _doc(_view("offered", preflight=READY, to_url=TO_URL))
    with Chrome(tmp_path / "chrome-ho124", window="1200,900") as c:
        _open_nearby(c, srv, {"devices": devices, "targets": TARGETS[:1], "handover": offered})
        _js_wait(c, f"{TO_BUTTONS} === 1")
        _press(c)
        _js_wait(c, "/확인하는 중/.test(" + DTEXT + ")")
        assert _calls(c, "POST", "/api/handover") == [{"target": "build-01"}]
        assert c.eval(START_SHOWN) is False
        _fake(c, handover=ready)
        _tick(c, 2000)
        # 시작 단추가 보이는 순간 점검의 「못 도는 것」이 같이 있다
        _js_wait(c, START_SHOWN)
        text = c.eval(DTEXT)
        assert "gate" in text and "/opt/build/gate/tools" in text, text
        assert "옛 메인은 새 메인의 서브가 됩니다" in text
        assert c.page_errors() == []


@needs_chrome
def test_ho125_start_is_sent_exactly_once_even_when_pressed_twice(srv, tmp_path):
    ready = _doc(_view("offered", preflight=READY, to_url=TO_URL))
    with Chrome(tmp_path / "chrome-ho125", window="1200,900") as c:
        _open_nearby(
            c, srv, {"devices": [_worker("build-01")], "targets": TARGETS[:1], "handover": ready}
        )
        _js_wait(c, f"{TO_BUTTONS} === 1")
        _press(c)
        _js_wait(c, START_SHOWN)
        # 한 번에 두 번 누른다 — 첫 답이 오기 전이다
        c.eval(
            f"(() => {{ const b = {DLG}.querySelector('[data-handover-start]');"
            " b.click(); b.click(); return true; })()"
        )
        c.frames(3)
        assert _calls(c, "POST", "/api/handover/start") == [{"id": "h1"}]
        assert c.page_errors() == []


@needs_chrome
def test_ho126_the_progress_bar_follows_done_over_total(srv, tmp_path):
    ready = _doc(_view("offered", preflight=READY, to_url=TO_URL))
    bar = _q("#handover-dialog [data-handover-progress]")
    with Chrome(tmp_path / "chrome-ho126", window="1200,900") as c:
        _open_nearby(
            c, srv, {"devices": [_worker("build-01")], "targets": TARGETS[:1], "handover": ready}
        )
        _js_wait(c, f"{TO_BUTTONS} === 1")
        _press(c)
        _js_wait(c, START_SHOWN)
        c.eval(_q("#handover-dialog [data-handover-start]", ".click()"))
        copying = _doc(
            _view("copying", phase="copy", done_bytes=100, total_bytes=400, to_url=TO_URL)
        )
        _fake(c, handover=copying)
        _tick(c, 2000)
        _js_wait(c, f"{bar}.value === 25")
        _fake(
            c,
            handover=_doc(
                _view("copying", phase="copy", done_bytes=300, total_bytes=400, to_url=TO_URL)
            ),
        )
        _tick(c, 2000)
        _js_wait(c, f"{bar}.value === 75")
        assert c.page_errors() == []


@needs_chrome
@pytest.mark.parametrize("width", [320, 360, 375, 390])
@pytest.mark.parametrize("lang", ["en", "ko"])
def test_ho130_the_result_step_has_no_sideways_scroll_at_phone_widths(srv, tmp_path, width, lang):
    ready = _doc(_view("offered", preflight=READY, to_url=TO_URL))
    with Chrome(tmp_path / f"chrome-ho130-{width}-{lang}", window="500,900") as c:
        c.viewport(width, 800, mobile=True)
        _open_nearby(
            c,
            srv,
            {"devices": [_worker("build-01")], "targets": TARGETS[:1], "handover": ready},
            lang=lang,
        )
        _js_wait(c, f"{TO_BUTTONS} === 1")
        _press(c)
        _js_wait(c, START_SHOWN)
        wide = c.eval("document.documentElement.scrollWidth - window.innerWidth")
        assert wide <= 0, wide
        assert c.eval(f"{DLG}.scrollWidth - {DLG}.clientWidth") <= 0
        assert c.page_errors() == []


# ── 띠 ────────────────────────────────────────────────────────────────────────


@needs_chrome
def test_ho128_a_reader_sees_the_band_while_the_main_is_being_moved(srv, tmp_path):
    with Chrome(tmp_path / "chrome-ho128", window="1200,900") as c:
        _open_queue(c, srv, {"status_handover": _summary("draining")}, token="alice")
        _js_wait(c, "/옮기는 중/.test(" + BANNER_TEXT + ")")
        assert "build-02" in c.eval(BANNER_TEXT)
        assert c.eval(f"{BANNER}.querySelectorAll('button').length") == 0
        # 띠는 요약 앞의 형제다
        assert c.eval(f"{BANNER}.nextElementSibling.id") == "summary"
        assert c.page_errors() == []


@needs_chrome
def test_ho129_start_without_the_old_main_only_when_it_is_out_of_reach(srv, tmp_path):
    live = f"{BANNER} && {BANNER}.querySelector('[data-handover-live]') !== null"
    with Chrome(tmp_path / "chrome-ho129", window="1200,900") as c:
        _open_queue(c, srv, {"status_handover": _summary("pending", old_main_reachable=True)})
        _js_wait(c, "/바뀌는 중/.test(" + BANNER_TEXT + ")")
        assert c.eval(live) is False
        _fake(c, status_handover=_summary("pending", old_main_reachable=False))
        _tick(c, 10000)
        _js_wait(c, live)
        assert c.page_errors() == []


@needs_chrome
def test_ho161_cancel_shows_only_when_the_new_main_is_silent(srv, tmp_path):
    cancel = f"{BANNER} && {BANNER}.querySelector('[data-handover-cancel]') !== null"
    with Chrome(tmp_path / "chrome-ho161", window="1200,900") as c:
        _open_queue(c, srv, {"status_handover": _summary("sealed", target_silent=True)})
        _js_wait(c, cancel)
        _fake(c, status_handover=_summary("sealed", target_silent=False, target_unreachable=False))
        _tick(c, 10000)
        _js_wait(c, "/옮기는 중/.test(" + BANNER_TEXT + ") && !(" + cancel + ")")
        assert c.page_errors() == []


@needs_chrome
def test_ho170_cancel_shows_when_the_new_main_is_unreachable(srv, tmp_path):
    cancel = f"{BANNER} && {BANNER}.querySelector('[data-handover-cancel]') !== null"
    with Chrome(tmp_path / "chrome-ho170", window="1200,900") as c:
        _open_queue(
            c,
            srv,
            {"status_handover": _summary("sealed", target_silent=False, target_unreachable=True)},
        )
        _js_wait(c, cancel)
        assert "방화벽" in c.eval(BANNER_TEXT)
        assert c.page_errors() == []


# ── 옮겨 감 ───────────────────────────────────────────────────────────────────


def _arrived(port: int, token: str) -> str:
    """새 출처에 와서 그 출처의 저장소에 토큰이 있다."""
    return (
        f"location.port === '{port}' && localStorage.getItem('rcm.token') === {json.dumps(token)}"
    )


def _tok_btn(name: str) -> str:
    return (
        "!!document.getElementById('tok-btn') && "
        f"/{name}/.test(document.getElementById('tok-btn').innerText)"
    )


def _stored(c: Chrome) -> Any:
    return c.eval("localStorage.getItem('rcm.token')")


@needs_chrome
def test_ho127_a_handed_over_main_sends_the_token_in_the_fragment_not_the_address_bar(
    srv, srv_b, tmp_path
):
    token = srv_b.tokens["admin"]
    b_base = f"http://127.0.0.1:{srv_b.port}"
    config = {"moved": b_base, "whoami": {token: {"name": "macmini-admin", "admin": True}}}
    with Chrome(tmp_path / "chrome-ho127", window="1200,900") as c:
        c.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": _fake_source(config, srv, only_port=srv.port)},
        )
        c.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {
                "source": f"if (String(location.port) === '{srv.port}') "
                f"localStorage.setItem('rcm.token', {json.dumps(token)});"
            },
        )
        c.call("Page.navigate", {"url": f"http://127.0.0.1:{srv.port}/?poll=1&lang=ko"})
        _js_wait(c, _arrived(srv_b.port, token), 15)
        assert token not in c.eval("location.href")
        assert c.page_errors() == []


class RetiredA:
    """은퇴 모드로 돈 옛 메인 — 진짜 `serve_retired`(임의 포트)."""

    def __init__(self, tmp_path, to_url: str):
        cfg = ServerConfig()
        cfg.server.data_dir = str(tmp_path / "a" / "data")
        cfg.server.bind = "127.0.0.1"
        cfg.server.port = 0
        cfg.data_dir.mkdir(parents=True)
        conf = worker_config_path(cfg)
        conf.parent.mkdir(parents=True, exist_ok=True)
        conf.write_text("# the worker config of the retired main\n")
        self.stop = threading.Event()
        self.ready = threading.Event()
        self.port = 0

        def on_ready(port: int) -> None:
            self.port = port
            self.ready.set()

        marker = {"v": 1, "kind": "handover", "id": "h1", "to_url": to_url}
        self.thread = threading.Thread(
            target=lambda: serve_retired(
                cfg, marker, ready=on_ready, stop=self.stop, refresh_seconds=3600
            ),
            daemon=True,
        )
        self.thread.start()
        assert self.ready.wait(20)

    def close(self) -> None:
        self.stop.set()
        self.thread.join(10)


@needs_chrome
def test_ho160_the_retired_page_carries_the_stored_token_to_the_new_main(srv_b, tmp_path):
    token = srv_b.tokens["admin"]
    b_base = f"http://127.0.0.1:{srv_b.port}"
    a = RetiredA(tmp_path, b_base)
    try:
        with Chrome(tmp_path / "chrome-ho160", window="1200,900") as c:
            c.call(
                "Page.addScriptToEvaluateOnNewDocument",
                {
                    "source": f"if (String(location.port) === '{a.port}') "
                    f"localStorage.setItem('rcm.token', {json.dumps(token)});"
                },
            )
            c.call("Page.navigate", {"url": f"http://127.0.0.1:{a.port}/"})
            _js_wait(c, _arrived(srv_b.port, token), 15)
            assert token not in c.eval("location.href")
            assert c.page_errors() == []
    finally:
        a.close()


@needs_chrome
def test_ho175_a_token_the_new_main_still_accepts_is_not_overwritten(srv_b, tmp_path):
    mine = srv_b.tokens["alice"]  # 이 출처에서 이미 쓰던, 아직 받아들여지는 토큰
    moved = srv_b.tokens["admin"]
    with Chrome(tmp_path / "chrome-ho175", window="1200,900") as c:
        c.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": f"localStorage.setItem('rcm.token', {json.dumps(mine)});"},
        )
        c.call(
            "Page.navigate",
            {"url": f"http://127.0.0.1:{srv_b.port}/?poll=1&lang=ko#/moved/{moved}"},
        )
        _js_wait(c, _tok_btn("alice-laptop"))
        assert _stored(c) == mine
        assert moved not in c.eval("location.href")
        assert c.page_errors() == []


@needs_chrome
def test_ho176_a_token_the_new_main_rejects_is_replaced_by_the_moved_one(srv_b, tmp_path):
    moved = srv_b.tokens["admin"]
    with Chrome(tmp_path / "chrome-ho176", window="1200,900") as c:
        c.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": f"localStorage.setItem('rcm.token', {json.dumps(JUNK)});"},
        )
        c.call(
            "Page.navigate",
            {"url": f"http://127.0.0.1:{srv_b.port}/?poll=1&lang=ko#/moved/{moved}"},
        )
        _js_wait(c, _tok_btn("macmini-admin"))
        assert _stored(c) == moved
        assert moved not in c.eval("location.href")
        assert c.page_errors() == []


# ── 두 번째 검토(review-1) ────────────────────────────────────────────────────


@needs_chrome
def test_ho124_start_is_hidden_while_the_last_read_of_the_result_step_failed(srv, tmp_path):
    ready = _doc(_view("offered", preflight=READY, to_url=TO_URL))
    with Chrome(tmp_path / "chrome-ho124-stale", window="1200,900") as c:
        config = {"devices": [_worker("build-01")], "targets": TARGETS[:1], "handover": ready}
        _open_nearby(c, srv, config)
        _js_wait(c, f"{TO_BUTTONS} === 1")
        _press(c)
        _js_wait(c, START_SHOWN)
        _fake(c, handover_status=500)
        _tick(c, 2000)
        _js_wait(c, f"!({START_SHOWN})")
        # 다시 읽히면 돌아온다
        _fake(c, handover_status=0)
        _tick(c, 2000)
        _js_wait(c, START_SHOWN)
        assert c.page_errors() == []


def test_ho123_the_retired_page_links_only_http_addresses_and_sends_a_csp(tmp_path):
    ok = moved_page("http://192.0.2.20:8787").decode()
    assert 'href="http://192.0.2.20:8787"' in ok
    bad = moved_page("javascript:alert(1)").decode()
    assert "href=" not in bad.split("<script")[0]
    assert "javascript:alert(1)" in bad  # 글자로는 보인다
    a = RetiredA(tmp_path, "http://192.0.2.20:8787")
    try:
        for path in ("/", "/moved.js"):
            conn = http.client.HTTPConnection("127.0.0.1", a.port, timeout=10)
            conn.request("GET", path)
            resp = conn.getresponse()
            resp.read()
            csp = resp.getheader("Content-Security-Policy")
            conn.close()
            assert csp == "default-src 'none'; script-src 'self'", (path, csp)
    finally:
        a.close()
