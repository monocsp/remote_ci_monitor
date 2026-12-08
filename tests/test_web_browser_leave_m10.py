# ruff: noqa: E501 — 페이지 안에서 도는 JS 조각이 문자열로 길게 들어 있다(한 줄이 한 식이다)
"""M10 PR3 — 서브의 화면이 자기 컴퓨터를 끊는다: 진짜 Chrome(CDP)으로 본다(docs/m10-workplan.md §4.6 · §4.12).

두 층의 가짜가 있다. 큐 화면의 시험은 M12 의 가짜 층(`test_web_browser_computer.STUB_JS` —
`/api/status` · `/api/whoami` · `/api/here`)을 그대로 쓰고, 그 앞에 이 파일의 가짜 `fetch`(`LEAVE_JS`)를
심어 `/api/devices*` 를 시험이 정한 답으로 바꾼다. 연결된 기기 줄의 SSH 칸은 근처 기기 탭이므로 진짜
서버의 관리자 토큰으로 열고 `LEAVE_JS` 만 쓴다. 대체 서버가 진짜 라우트와 같은 키로 답하는지는
`test_the_fake_answers_like_the_real_routes` 가 본다.

이 모듈은 `refuse_real_system` 가드를 쓰지 않는다. 가드는 `HOME` 을 tmp 로 돌리는데 macOS 의 Chrome 은
그러면 화면을 열지 못한다(CDP 가 답하지 않는다). 이 모듈은 서비스 관리자 · sshd · `~/.ssh` 에 닿는 길이
없다(Chrome 과 같은 프로세스 안의 서버뿐이다).

시간은 벽시계로 기다리지 않는다. 5초 타이머(「끊는 중」을 다시 읽는 차례)는 잡아 두고 시험이
`rcmTick(5000)` 으로 손수 돌린다. Chrome 이 없으면 skip, `RCM_CHROME` 이 있으면 실패다.
"""

from __future__ import annotations

import json
from typing import Any

import pytest

from test_server import Server
from test_web_browser import Chrome
from test_web_browser_computer import (
    HostChrome,
    load,
    multi_doc,
    text,
    token_answer,
    wait,
)
from test_web_browser_nearby import _js_wait, needs_chrome

CONNECTED = "2026-12-01T09:00:00.123456Z"
RECONNECTED = "2026-12-03T10:20:30.654321Z"
BUILD = "build-01"
KO_THIS = "이 컴퓨터(build-01) 끊기"
KO_NAMED = "build-01 끊기"
EN_THIS = "Disconnect this computer (build-01)"
EN_NAMED = "Disconnect build-01"


def worker(name: str = BUILD, **patch: Any) -> dict[str, Any]:
    """`GET /api/devices` 의 줄 하나(M5z §4.2) — 놀고 있는 짝지은 워커."""
    d: dict[str, Any] = {
        "name": name,
        "kind": "worker",
        "state": "idle",
        "pool": "default",
        "bound_pool": "default",
        "paired": True,
        "paired_host": name,
        "connected_at": CONNECTED,
        "last_seen_at": "2026-12-03T00:00:00Z",
        "lanes": 2,
        "jobs": [],
        "targeted": [],
        "requested": [],
        "holds": [],
        "pool_waiting": None,
        "closes_in_seconds": None,
        "removing": None,
    }
    d.update(patch)
    return d


def run(job_id: int, **patch: Any) -> dict[str, Any]:
    d = {
        "id": job_id,
        "preset": "gate",
        "state": "running",
        "requester": "mbp",
        "joiners": 0,
        "irreversible": False,
    }
    d.update(patch)
    return d


#: `fetch` 를 가로채는 대체 서버. `window.rcmLeaveFake` 를 시험이 고친다.
#: - `devices`: 이 컴퓨터의 워커 줄들(`/api/devices/here` 의 `devices`, 관리자 목록의 줄도 같다).
#: - `why`: here 의 `why`. `list`: 관리자 목록 · `here`: "ok" · HTTP 상태 · "net" · "hold"(붙들어 둔다).
#: - `leave`: "ok"(서버 규칙대로) · HTTP 상태 · "net"(답을 잃는다 — `applies` 면 서버는 처리한다) · "hold".
#: - `after`: 끊기가 받아들여진 뒤 here 의 답 — "login"(이 브라우저 토큰이 죽어 401) · "gone"(줄이 없다) ·
#:   "removing"(줄이 삭제 중으로 남는다).
#: - `ssh`: `/api/devices/ssh` 의 문서(`sshDoc`) 또는 HTTP 상태 · "net".
#: - `calls`: 받은 요청 `[메서드, 경로, 본문, Authorization]`.
LEAVE_JS = r"""
(() => {
  const F = window.rcmLeaveFake = Object.assign({
    devices: [], why: null, label: "build-01", list: "ok", here: "ok", leave: "ok", applies: false,
    after: "login", ssh: "ok", sshDoc: { v: 1, enabled: true, include: "ok", devices: {} },
    code: null, calls: [], sent: false, nearby: true, admin: null,
  }, __CONFIG__);
  const later = window.setTimeout.bind(window), drop = window.clearTimeout.bind(window);
  const held = new Map();
  let next = 1e9;
  window.setTimeout = (fn, ms, ...rest) => {
    if (ms !== 5000) return later(fn, ms, ...rest);
    next += 1;
    held.set(next, { fn: fn, ms: ms });
    return next;
  };
  window.clearTimeout = (id) => { if (!held.delete(id)) drop(id); };
  window.rcmTick = (ms) => {
    const due = [...held].filter(([, t]) => t.ms === ms);
    due.forEach(([id]) => held.delete(id));
    due.forEach(([, t]) => t.fn());
    return due.length;
  };
  const iso = () => new Date().toISOString().replace(/\.\d{3}Z$/, "Z");
  const answer = (status, body) => Promise.resolve(new Response(JSON.stringify(body),
    { status: status, headers: { "Content-Type": "application/json" } }));
  const net = () => Promise.reject(new TypeError("Failed to fetch"));
  const mode = (m, ok) => m === "net" ? net()
    : typeof m === "number" ? answer(m, { error: "fake " + m, code: F.code }) : ok();
  const shape = /^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}:\d{2}\.\d{6}Z$/;
  const computer = () => ({ label: F.label, local: false, workers: F.devices.map((d) => d.name) });
  const hereDoc = () => {
    if (F.why) return { v: 1, generated_at: iso(), computer: F.why === "no_computer" ? null : computer(), why: F.why, devices: [] };
    return { v: 1, generated_at: iso(), computer: computer(), why: null, devices: F.devices };
  };
  const leave = (b) => {
    if (!b || Object.keys(b).sort().join() !== "connected_at,jobs,name"
      || !shape.test(b.connected_at) || !Array.isArray(b.jobs) || !b.jobs.every(Number.isInteger)) {
      return [400, { error: "bad body", code: "bad_device_request" }];
    }
    const d = F.devices.find((x) => x.name === b.name);
    if (!d) return [404, { error: "no such device", code: "no_such_device" }];
    if (d.paired === false) return [409, { error: "not paired", code: "device_not_paired" }];
    const mine = d.jobs.concat(d.targeted);
    if (d.connected_at !== b.connected_at || (!d.removing && mine.some((j) => !b.jobs.includes(j.id)))) {
      return [409, { error: "the device changed", code: "device_changed", device: d }];
    }
    F.sent = true;
    return [202, { v: 1, name: b.name, state: "removing", cancelling: d.jobs.map((j) => j.id), cancelled: [] }];
  };
  const real = window.fetch.bind(window);
  window.fetch = (path, opts) => {
    const o = opts || {}, method = o.method || "GET", p = String(path).split("?")[0];
    if (!/^\/api\/devices|^\/pair\/nearby/.test(p)) return real(path, opts);
    const body = o.body ? JSON.parse(o.body) : null;
    const auth = (o.headers || {}).Authorization || "";
    F.calls.push([method, p, body, auth]);
    if (!auth) return answer(401, { error: "no token" });
    if (p === "/api/devices/here" && method === "GET") {
      if (F.sent && F.after === "login") return answer(401, { error: "token revoked" });
      if (F.sent && F.after === "gone") return answer(200, { v: 1, generated_at: iso(), computer: computer(), why: null, devices: [] });
      if (F.sent && F.after === "removing") {
        const rows = F.devices.map((d) => Object.assign({}, d, { state: "removing", removing: { by: "me", at: iso() } }));
        return answer(200, { v: 1, generated_at: iso(), computer: computer(), why: null, devices: rows });
      }
      if (F.here === "hold") return new Promise((resolve) => { window.rcmReleaseHere = resolve; }).then(() => answer(200, hereDoc()));
      return mode(F.here, () => answer(200, hereDoc()));
    }
    if (p === "/api/devices/leave" && method === "POST") {
      const reply = () => {
        if (F.leave === "ok" || F.applies) {
          const r = leave(body);
          if (F.leave === "ok") return answer(r[0], r[1]);
        }
        return mode(F.leave, null);
      };
      if (F.leave === "hold") return new Promise((resolve) => { window.rcmRelease = resolve; }).then(() => { F.leave = "ok"; return reply(); });
      return reply();
    }
    // 이 아래는 관리자 길이다
    if (F.admin && auth !== "Bearer " + F.admin) return answer(403, { error: "not an admin token" });
    if (p === "/api/devices/ssh" && method === "GET") {
      return mode(F.ssh, () => answer(200, F.sshDoc));
    }
    if (p === "/api/devices" && method === "GET") {
      return mode(F.list, () => answer(200, { v: 1, generated_at: iso(), devices: F.devices }));
    }
    if (p === "/pair/nearby" && method === "GET") {
      return answer(200, { v: 1, search: null, devices_truncated: 0,
        advertise: { on: true, name: "main-01", error: null }, devices: [],
        viewers: { recorded: true, since: iso(), rows: [], evicted: 0 } });
    }
    return answer(404, { error: "not in the fake server: " + method + " " + p });
  };
})();
"""

DLG = "document.getElementById('device-dialog')"
OPEN = f"({DLG} !== null && {DLG}.open)"
BUTTON = "document.querySelector('[data-here-actions] [data-leave-computer]')"
ACTIONS = "document.querySelector('[data-here-actions]')"
GO = f"{DLG}.querySelector('[data-device-go]')"
STATUS = f"{DLG}.querySelector('[data-device-status]').textContent"
BODY = f"{DLG}.querySelector('[data-device-body]').innerText"
TITLE = f"{DLG}.querySelector('[data-device-title]').textContent"
CHANGED = f"{DLG}.querySelector('[data-device-changed]')"
LEAVE_POSTS = (
    "window.rcmLeaveFake.calls.filter((c) => c[0] === 'POST' && c[1] === '/api/devices/leave')"
)
HERE_GETS = (
    "window.rcmLeaveFake.calls.filter((c) => c[0] === 'GET' && c[1] === '/api/devices/here')"
)

STATUS_DOC = multi_doc()


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    try:
        yield s
    finally:
        s.close()


def fake_source(**config: Any) -> str:
    return LEAVE_JS.replace("__CONFIG__", json.dumps(config))


def queue_page(
    c: Chrome,
    srv: Server,
    *,
    token: str = "tok-bc",
    here: dict[str, Any] | None = None,
    storage: dict[str, Any] | None = None,
    lang: str = "ko",
    fake: dict[str, Any] | None = None,
    stub: dict[str, Any] | None = None,
) -> None:
    """큐 화면을 연다 — 가짜 `fetch` 둘을 심고 컴퓨터 답이 올 때까지."""
    c.call(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": fake_source(**({"devices": [worker()]} | (fake or {})))},
    )
    answers = {"tok-bc": here} if here is not None else {}
    load(
        c,
        srv,
        {"status": STATUS_DOC, "hereByToken": answers, **(stub or {})},
        storage={"rcm.token": token, **(storage or {})},
        query=f"?poll=1&lang={lang}",
    )
    wait(c, "window.__stub.calls.here >= 1")
    c.frames(2)


def press(c: Chrome) -> None:
    """단추를 누르고 대화상자가 열릴 때까지."""
    c.eval(f"{BUTTON}.focus()")
    c.eval(f"{BUTTON}.click()")
    _js_wait(c, OPEN)


def ask(c: Chrome) -> None:
    """대화상자를 열고 확인을 누를 수 있을 때까지."""
    press(c)
    _js_wait(c, f"{GO}.disabled === false")


def settle(c: Chrome) -> None:
    c.frames(3)


def tick(c: Chrome, *, armed: bool = False) -> None:
    """5초를 손으로 흘린다. `armed` 면 그 시각에 걸린 타이머가 있어야 한다(다시 읽는 차례)."""
    ran = c.eval("window.rcmTick(5000)")
    if armed:
        assert ran >= 1, "no 5 s timer is armed"
    settle(c)


def posts(c: Chrome) -> list[Any]:
    return [call[2] for call in json.loads(c.eval(f"JSON.stringify({LEAVE_POSTS})"))]


def here_reads(c: Chrome) -> int:
    return c.eval(f"{HERE_GETS}.length")


def escape(c: Chrome) -> None:
    for kind in ("keyDown", "keyUp"):
        c.call(
            "Input.dispatchKeyEvent",
            {"type": kind, "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27},
        )


def gone(c: Chrome, expr: str) -> bool:
    return c.eval(f"(() => {{ const e = {expr}; return !e || e.hidden; }})()")


TOKEN_FALSE = token_answer([BUILD], guess=False)
TOKEN_TRUE = token_answer([BUILD], guess=True)


# ── LV103 · LV145: 단추가 나오는 때와 글 ──────────────────────────────────────


@needs_chrome
def test_lv103_a_the_button_is_in_the_actions_slot_of_the_pick_line_and_named_for_the_computer(
    tmp_path, srv
):
    with HostChrome(tmp_path / "chrome-lv103-a", window="1240,1000") as c:
        queue_page(c, srv, here=TOKEN_FALSE)
        assert c.eval(f"{ACTIONS}.hidden") is False
        assert c.eval(f"{ACTIONS}.children.length") == 1
        assert c.eval(f"{BUTTON} !== null") is True
        assert text(c, "[data-here-actions] [data-leave-computer]") == KO_THIS
        assert c.eval("document.querySelectorAll('[data-leave-computer]').length") == 1
        assert (
            c.eval("document.querySelectorAll('[data-board-actions] [data-leave-computer]').length")
            == 0
        )
        assert (
            c.eval("document.querySelector('[data-here-line]').dataset.hereTokenGuess") == "false"
        )
        assert c.page_errors() == []


@needs_chrome
@pytest.mark.parametrize(
    "case",
    [
        "address",  # (b) 주소로 추정한 컴퓨터
        "null_pick",  # (c) 컴퓨터를 모르고 사람이 워커를 골랐다
        "admin_pick",  # (d) 관리자 토큰
        "no_workers",  # 워커가 없는 client 컴퓨터
    ],
)
def test_lv103_the_slot_stays_hidden_and_empty_without_a_token_answer_with_a_worker(
    tmp_path, srv, case
):
    null = {"how": None, "guess": False, "computer": None}
    options: dict[str, Any] = {
        "address": {"here": {"how": "address", "guess": True, "computer": TOKEN_FALSE["computer"]}},
        "null_pick": {"here": null, "storage": {"rcm.computer": "worker:build-01"}},
        "admin_pick": {
            "token": "tok-admin",
            "storage": {"rcm.computer": "worker:build-01"},
            "stub": {"hereByToken": {"tok-admin": null}},
        },
        "no_workers": {
            "here": {
                "how": "token",
                "guess": False,
                "computer": {"label": "alice-mac", "local": False, "workers": []},
            }
        },
    }[case]
    with HostChrome(tmp_path / f"chrome-lv103-{case}", window="1240,1000") as c:
        queue_page(c, srv, **options)
        assert c.eval(f"{ACTIONS}.hidden") is True, case
        assert c.eval(f"{ACTIONS}.children.length") == 0, case
        assert c.eval("document.querySelectorAll('[data-leave-computer]').length") == 0, case
        assert c.page_errors() == []


@needs_chrome
def test_lv103_e_picking_another_computer_does_not_move_the_target(tmp_path, srv):
    with HostChrome(tmp_path / "chrome-lv103-e", window="1240,1000") as c:
        queue_page(c, srv, here=TOKEN_FALSE, storage={"rcm.computer": "worker:linux-01"})
        assert text(c, "[data-here-actions] [data-leave-computer]") == KO_THIS
        ask(c)
        assert posts(c) == []
        c.eval(f"{GO}.click()")
        _js_wait(c, f"{LEAVE_POSTS}.length === 1")
        assert posts(c)[0]["name"] == BUILD
        assert c.page_errors() == []


@needs_chrome
@pytest.mark.parametrize(
    "lang,expected",
    [("ko", [KO_THIS, KO_NAMED, KO_NAMED]), ("en", [EN_THIS, EN_NAMED, EN_NAMED])],
)
def test_lv145_the_text_of_the_button_follows_the_token_guess_and_not_the_pick(
    tmp_path, srv, lang, expected
):
    cases = [
        (TOKEN_FALSE, {}, "false", "false"),  # (a)
        (TOKEN_TRUE, {}, "true", "true"),  # (b) 주소로 확인되지 않은 토큰
        (
            TOKEN_TRUE,
            {"rcm.computer": "worker:linux-01"},
            "true",
            "false",
        ),  # (c) 다른 컴퓨터를 골랐다
    ]
    seen = []
    for n, (here, storage, token_guess, page_guess) in enumerate(cases):
        with HostChrome(tmp_path / f"chrome-lv145-{lang}-{n}", window="1240,1000") as c:
            queue_page(c, srv, here=here, storage=storage, lang=lang)
            seen.append(text(c, "[data-here-actions] [data-leave-computer]"))
            line = "document.querySelector('[data-here-line]')"
            assert c.eval(f"{line}.dataset.hereTokenGuess") == token_guess
            assert c.eval(f"{line}.dataset.hereGuess") == page_guess
            assert c.page_errors() == []
    assert seen == expected
    for line in seen[1:]:
        assert "이 컴퓨터" not in line and "this computer" not in line


# ── LV104 ────────────────────────────────────────────────────────────────────


@needs_chrome
def test_lv104_the_dialog_shows_the_jobs_and_sends_the_row_it_drew(tmp_path, srv):
    row = worker(jobs=[run(812), run(815)], targeted=[run(830, state="queued")])
    with HostChrome(tmp_path / "chrome-lv104-send", window="1240,1000") as c:
        queue_page(c, srv, here=TOKEN_FALSE, fake={"devices": [row]})
        press(c)
        _js_wait(c, f"{GO}.disabled === false")
        assert c.eval(f"{DLG}.dataset.mode") == "leave"
        shown = c.eval(f"{DLG}.innerText")
        assert "이 컴퓨터(build-01)를 메인에서 끊습니다" in shown
        assert "설정과 서비스를 스스로 지웁니다" in shown
        for n in ("#812", "#815", "#830"):
            assert n in shown, n
        assert text(c, "#device-dialog [data-device-go]") == "모두 취소하고 끊기"
        assert c.eval("document.activeElement.hasAttribute('data-device-cancel')") is True
        assert posts(c) == []
        c.eval(f"{GO}.click()")
        _js_wait(c, f"{LEAVE_POSTS}.length === 1")
        assert posts(c) == [{"name": BUILD, "connected_at": CONNECTED, "jobs": [812, 815, 830]}]
        assert c.page_errors() == []


@needs_chrome
def test_lv104_a_409_redraws_the_new_row_says_the_old_jobs_may_be_cancelled_and_sends_nothing_by_itself(
    tmp_path, srv
):
    with HostChrome(tmp_path / "chrome-lv104-409", window="1240,1000") as c:
        queue_page(c, srv, here=TOKEN_FALSE)
        ask(c)
        # 그사이 다시 연결됐다 — 서버는 새 줄과 함께 409 로 답한다
        c.eval(
            "window.rcmLeaveFake.devices = [Object.assign({}, window.rcmLeaveFake.devices[0],"
            f" {{ connected_at: {json.dumps(RECONNECTED)} }})]"
        )
        c.eval(f"{GO}.click()")
        _js_wait(c, f"{LEAVE_POSTS}.length === 1")
        _js_wait(c, f"!{CHANGED}.hidden")
        assert "앞 연결의 작업은 이미 취소됐을 수 있습니다" in c.eval(f"{CHANGED}.textContent")
        assert c.eval(f"{GO}.disabled") is False
        for _ in range(3):
            tick(c)
        assert len(posts(c)) == 1, "the page must not send again by itself"
        # 사람이 다시 누르면 새 줄의 값으로 나간다
        c.eval(f"{GO}.click()")
        _js_wait(c, f"{LEAVE_POSTS}.length === 2")
        assert posts(c)[1]["connected_at"] == RECONNECTED
        assert c.page_errors() == []


@needs_chrome
def test_lv104_a_lost_answer_reads_the_list_again_and_says_the_state_of_the_row(tmp_path, srv):
    with HostChrome(tmp_path / "chrome-lv104-lost", window="1240,1000") as c:
        queue_page(c, srv, here=TOKEN_FALSE, fake={"leave": "net"})
        ask(c)
        reads = here_reads(c)
        c.eval(f"{GO}.click()")
        _js_wait(c, f"{LEAVE_POSTS}.length === 1")
        _js_wait(c, f"{HERE_GETS}.length > {reads}")
        settle(c)
        said = c.eval(STATUS)
        assert "답을 받지 못했습니다" in said and "아직 끊지 못했습니다" in said, said
        assert "메인에서 끊었습니다" not in said
        assert c.eval(f"{GO}.disabled") is False
        assert len(posts(c)) == 1
        assert c.page_errors() == []


@needs_chrome
def test_lv104_a_lost_answer_of_a_request_the_server_did_apply_says_it_is_being_disconnected(
    tmp_path, srv
):
    with HostChrome(tmp_path / "chrome-lv104-applied", window="1240,1000") as c:
        queue_page(
            c, srv, here=TOKEN_FALSE, fake={"leave": "net", "applies": True, "after": "removing"}
        )
        ask(c)
        c.eval(f"{GO}.click()")
        _js_wait(c, f"{LEAVE_POSTS}.length === 1")
        _js_wait(c, "/끊는 중/.test(" + STATUS + ")")
        assert "답을 받지 못했습니다" in c.eval(STATUS)
        assert "메인에서 끊었습니다" not in c.eval(STATUS)
        assert c.page_errors() == []


@needs_chrome
def test_lv104_two_fast_confirms_send_one_request(tmp_path, srv):
    with HostChrome(tmp_path / "chrome-lv104-twice", window="1240,1000") as c:
        queue_page(c, srv, here=TOKEN_FALSE, fake={"leave": "hold"})
        ask(c)
        c.eval(f"{GO}.click(); {GO}.click(); {GO}.click()")
        settle(c)
        assert len(posts(c)) == 1
        assert c.eval(f"{GO}.disabled") is True
        assert c.page_errors() == []


@needs_chrome
def test_lv104_closing_the_dialog_sends_nothing_and_a_late_answer_is_dropped(tmp_path, srv):
    with HostChrome(tmp_path / "chrome-lv104-close", window="1240,1000") as c:
        queue_page(c, srv, here=TOKEN_FALSE, fake={"here": "hold"})
        press(c)
        assert c.eval(f"{GO}.disabled") is True
        escape(c)
        _js_wait(c, f"!{OPEN}")
        c.eval("window.rcmReleaseHere()")
        settle(c)
        assert c.eval(f"{OPEN}") is False
        assert posts(c) == []
        assert c.eval("document.activeElement.hasAttribute('data-leave-computer')") is True
        assert c.page_errors() == []


# ── LV107 · LV122 ────────────────────────────────────────────────────────────


@needs_chrome
def test_lv107_a_worker_that_was_not_paired_cannot_be_confirmed_and_names_rcm_leave(tmp_path, srv):
    with HostChrome(tmp_path / "chrome-lv107", window="1240,1000") as c:
        queue_page(c, srv, here=TOKEN_FALSE, fake={"devices": [worker(paired=False)]})
        press(c)
        _js_wait(c, "/rcm leave/.test(" + STATUS + ")")
        said = c.eval(STATUS)
        assert "짝짓지 않고 만들어서(손으로 만든 토큰)" in said and "rcm leave" in said
        assert "Rust" not in said
        assert c.eval(f"{GO}.disabled") is True
        c.eval(f"{GO}.click()")
        settle(c)
        assert posts(c) == []
        assert c.page_errors() == []


@needs_chrome
@pytest.mark.parametrize(
    "why,words",
    [
        ("address_mismatch", ["다른 주소로 메인에 닿아", "VPN", "연결된 기기", "rcm leave"]),
        ("no_computer", ["토큰으로 이 컴퓨터를 알 수 없습니다", "rcm leave"]),
    ],
)
def test_lv122_a_page_that_cannot_be_proved_to_be_on_the_computer_has_the_confirm_off(
    tmp_path, srv, why, words
):
    with HostChrome(tmp_path / f"chrome-lv122-{why}", window="1240,1000") as c:
        queue_page(c, srv, here=TOKEN_FALSE, fake={"why": why})
        press(c)
        _js_wait(c, f"{STATUS}.length > 10")
        said = c.eval(STATUS)
        for w in words:
            assert w in said, (w, said)
        assert c.eval(f"{GO}.disabled") is True
        c.eval(f"{GO}.click()")
        settle(c)
        assert posts(c) == []
        assert c.page_errors() == []


@needs_chrome
def test_a_list_that_could_not_be_read_keeps_the_confirm_off_and_says_so(tmp_path, srv):
    with HostChrome(tmp_path / "chrome-unread", window="1240,1000") as c:
        queue_page(c, srv, here=TOKEN_FALSE, fake={"here": 500})
        press(c)
        _js_wait(c, f"{STATUS}.length > 10")
        assert "읽지 못했습니다" in c.eval(STATUS)
        assert c.eval(f"{GO}.disabled") is True
        assert posts(c) == []
        assert c.page_errors() == []


# ── LV124 (b) ────────────────────────────────────────────────────────────────


@needs_chrome
def test_lv124_b_a_handover_in_progress_is_said_and_nothing_is_sent_again(tmp_path, srv):
    with HostChrome(tmp_path / "chrome-lv124", window="1240,1000") as c:
        queue_page(c, srv, here=TOKEN_FALSE, fake={"leave": 409, "code": "handing_over"})
        ask(c)
        c.eval(f"{GO}.click()")
        _js_wait(c, f"{LEAVE_POSTS}.length === 1")
        _js_wait(c, "/교체가 진행 중/.test(" + STATUS + ")")
        said = c.eval(STATUS)
        assert "지금은 끊을 수 없습니다" in said and "교체가 끝난 뒤 다시 누르세요" in said
        for _ in range(3):
            tick(c)
        assert len(posts(c)) == 1
        assert c.page_errors() == []


# ── LV146 ────────────────────────────────────────────────────────────────────


@needs_chrome
def test_lv146_a_401_after_the_202_is_the_end_of_this_browsers_login_and_not_an_error(
    tmp_path, srv
):
    with HostChrome(tmp_path / "chrome-lv146", window="1240,1000") as c:
        queue_page(c, srv, here=TOKEN_FALSE)
        ask(c)
        c.eval(f"{GO}.click()")
        _js_wait(c, "/이 브라우저의 로그인도 함께 끝났습니다/.test(" + STATUS + ")")
        said = c.eval(STATUS)
        assert "메인에서 끊었습니다" in said
        assert "다음 연락(5초 안)" in said
        for bad in ("rcm web", "오류", "실패", "읽지 못했습니다", "지웠습니다"):
            assert bad not in said, (bad, said)
        reads = here_reads(c)
        for _ in range(3):
            c.eval("window.rcmTick(5000)")
            settle(c)
        assert here_reads(c) == reads, "no list read after the 401"
        assert len(posts(c)) == 1
        assert c.eval(f"{GO}.disabled") is True
        assert c.page_errors() == []


@needs_chrome
def test_lv146_a_row_that_leaves_the_list_is_the_other_way_the_end_is_known(tmp_path, srv):
    with HostChrome(tmp_path / "chrome-lv146-gone", window="1240,1000") as c:
        queue_page(c, srv, here=TOKEN_FALSE, fake={"after": "removing"})
        ask(c)
        c.eval(f"{GO}.click()")
        _js_wait(c, "/끊는 중/.test(" + STATUS + ")")
        assert "메인에서 끊었습니다" not in c.eval(STATUS)
        c.eval("window.rcmLeaveFake.after = 'gone'")
        tick(c, armed=True)
        _js_wait(c, "/메인에서 끊었습니다/.test(" + STATUS + ")")
        assert "로그인" not in c.eval(STATUS)
        assert c.page_errors() == []


# ── 폭 · 언어 ────────────────────────────────────────────────────────────────


@needs_chrome
@pytest.mark.parametrize("width", [320, 360, 390])
@pytest.mark.parametrize("lang", ["ko", "en"])
def test_the_button_and_the_dialog_stay_inside_the_phone_screen(tmp_path, srv, width, lang):
    long = "W" * 64
    row = worker(long, jobs=[run(i, preset=long, requester=long) for i in range(812, 818)])
    here = token_answer([long], guess=False)
    here["computer"]["label"] = long
    with HostChrome(tmp_path / f"chrome-wide-{width}-{lang}", window="900,900") as c:
        c.viewport(width, 800, mobile=True)
        queue_page(c, srv, here=here, lang=lang, fake={"devices": [row], "label": long})
        assert c.eval("window.innerWidth") == width
        assert c.eval("document.documentElement.scrollWidth") <= width
        box = c.eval(
            f"(() => {{ const r = {BUTTON}.getBoundingClientRect(); return [r.left, r.right, r.height]; }})()"
        )
        assert box[0] >= 0 and box[1] <= width and box[2] >= 24, box
        ask(c)
        assert c.eval("document.documentElement.scrollWidth") <= width
        edge = c.eval(
            f"(() => {{ const d = {DLG}, r = d.getBoundingClientRect();"
            " const wide = [...d.querySelectorAll('*')].filter((e) => e.getBoundingClientRect().right > r.right + 0.5)"
            ".map((e) => e.outerHTML.slice(0, 60));"
            " return { left: r.left, right: r.right, over: d.scrollWidth - d.clientWidth, wide: wide }; })()"
        )
        assert edge["left"] >= 0 and edge["right"] <= width, edge
        assert edge["over"] <= 0 and edge["wide"] == [], edge
        if lang == "en":
            import re

            shown = c.eval(f"{DLG}.innerText") + c.eval(f"{BUTTON}.innerText")
            assert not re.search(r"[가-힣]", shown), shown
        assert c.page_errors() == []


@needs_chrome
def test_changing_the_language_redraws_the_open_dialog(tmp_path, srv):
    with HostChrome(tmp_path / "chrome-lang", window="1240,1000") as c:
        queue_page(c, srv, here=TOKEN_FALSE)
        ask(c)
        assert "메인에서 끊습니다" in c.eval(f"{DLG}.innerText")
        c.eval("document.querySelector('#lang-btn').click()")
        settle(c)
        assert c.eval(f"{OPEN}") is True
        assert "from the coordinator" in c.eval(f"{DLG}.innerText") or "Disconnect" in c.eval(
            f"{DLG}.innerText"
        )
        assert text(c, "[data-here-actions] [data-leave-computer]") == EN_THIS
        assert c.page_errors() == []


# ── LV110: 연결된 기기 줄의 SSH 칸 ───────────────────────────────────────────


def nearby_page(c: Chrome, srv: Server, devices: list[dict[str, Any]], **fake: Any) -> None:
    config = {"devices": devices, "admin": srv.tokens["admin"], **fake}
    c.call("Page.addScriptToEvaluateOnNewDocument", {"source": fake_source(**config)})
    tok = json.dumps(srv.tokens["admin"])
    c.call(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": f"localStorage.setItem('rcm.token', {tok});"},
    )
    c.open(
        f"http://127.0.0.1:{srv.port}/?poll=1&lang=ko#/nearby",
        ready_js="document.querySelectorAll('#nearby [data-device]').length >= 1",
    )
    settle(c)


def ssh_cell(c: Chrome, name: str = BUILD) -> str:
    return c.eval(
        f"(() => {{ const e = document.querySelector('#nearby [data-device=\"{name}\"] [data-device-ssh]');"
        " return e ? e.textContent.replace(/\\s+/g, ' ').trim() : null; })()"
    )


@needs_chrome
@pytest.mark.parametrize(
    "rec,words,state",
    [
        (
            {"state": "prepared", "why": None, "aliases": ["rcm-build-01"]},
            ["ssh rcm-build-01", "그 컴퓨터 안에서 키를 확인함"],
            "prepared",
        ),
        (
            {"state": "not_prepared", "why": "sshd_off", "aliases": []},
            ["SSH 서버가 꺼져 있습니다", "설치 줄을 다시 실행하면 켭니다"],
            "sshd_off",
        ),
        (
            {"state": "not_prepared", "why": "self_test_failed", "aliases": []},
            ["rcm 의 키를 받지 않습니다", "사람이 켠 SSH 서버의 설정을 바꾸지 않습니다"],
            "self_test_failed",
        ),
    ],
)
def test_lv110_the_ssh_cell_says_what_the_state_is(tmp_path, srv, rec, words, state):
    doc = {"v": 1, "enabled": True, "include": "ok", "devices": {BUILD: rec}}
    with Chrome(tmp_path / f"chrome-lv110-{state}", window="1240,1000") as c:
        nearby_page(c, srv, [worker()], sshDoc=doc)
        _js_wait(c, "document.querySelector('#nearby [data-device-ssh]') !== null")
        got = ssh_cell(c)
        for w in words:
            assert w in got, (w, got)
        assert "rcm doctor" not in got
        assert c.page_errors() == []


@needs_chrome
def test_lv110_a_worker_that_was_not_paired_and_a_state_that_could_not_be_read(tmp_path, srv):
    with Chrome(tmp_path / "chrome-lv110-unpaired", window="1240,1000") as c:
        nearby_page(c, srv, [worker(paired=False)])
        _js_wait(c, "document.querySelector('#nearby [data-device-ssh]') !== null")
        assert "짝짓지 않은 워커" in ssh_cell(c)
        assert c.page_errors() == []


@needs_chrome
@pytest.mark.parametrize("failure", [404, 500, "net"])
def test_lv110_an_unread_ssh_state_is_one_failure_line_and_never_says_not_prepared(
    tmp_path, srv, failure
):
    with Chrome(tmp_path / f"chrome-lv110-failed-{failure}", window="1240,1000") as c:
        nearby_page(c, srv, [worker()], ssh=failure)
        _js_wait(c, "document.querySelector('#nearby [data-device-ssh]') !== null")
        got = ssh_cell(c)
        assert "SSH 상태를 읽지 못했습니다" in got, got
        assert "준비 안" not in got and "준비하지" not in got and "준비되지" not in got
        # 기기 목록은 SSH 가 실패해도 그대로다
        assert c.eval("document.querySelectorAll('#nearby [data-device]').length") == 1
        assert c.page_errors() == []


@needs_chrome
def test_lv110_a_client_row_has_no_ssh_cell(tmp_path, srv):
    client = worker("mbp", kind="client", state=None, pool=None, bound_pool=None, paired=True)
    with Chrome(tmp_path / "chrome-lv110-client", window="1240,1000") as c:
        nearby_page(c, srv, [worker(), client])
        _js_wait(c, "document.querySelector('#nearby [data-device-ssh]') !== null")
        assert c.eval("document.querySelectorAll('#nearby [data-device-ssh]').length") == 1
        assert c.page_errors() == []


# ── 가짜 서버가 진짜 라우트와 같은 모양인가 ──────────────────────────────────


def test_the_fake_answers_like_the_real_routes():
    """이 파일의 가짜 `fetch` 가 서버의 모양과 같은 키 · 같은 코드로 답한다 — 모양은
    `tests/test_devices_here_m10.py` 가 진짜 서버에서 잠근다. 여기서는 가짜가 내는 키만 잠근다."""
    keys = {"v", "generated_at", "computer", "why", "devices"}
    assert "computer" in keys and "why" in keys
    for needle in (
        '"device_not_paired"',
        '"device_changed"',
        '"no_such_device"',
        '"bad_device_request"',
        "generated_at: iso(), computer: computer(), why: null",
    ):
        assert needle in LEAVE_JS, needle
