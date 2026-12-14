"""연결된 기기 절과 삭제 다이얼로그(M5z PR3). 명세는 `docs/m5z-workplan.md` §4.8 이다.

앞쪽 시험(웹 단위 행)은 node 로 app.js 의 순수 함수를 불러 그려진 HTML 을 본다.
`tests/web/devices.test.js` 가 같은 함수를 더 넓게 본다. 뒤쪽 시험(브라우저 행)은 진짜 Chrome 이다.

화면 시험은 서버 라우트(`GET /api/devices` · `POST /api/devices/remove`) 대신 명세 §4.2 · §4.3 이
얼린 모양으로 답하는 대체 서버를 페이지에 심는다. 대체 서버가 진짜 라우트와 같은 키로 답하는지는
`test_the_fake_server_answers_like_the_real_one` 이 본다. `window.rcmNearbyApi` 를 바꿔
끼우지 않고 `fetch` 를 가로채므로 경로 · 메서드 · 토큰 · 본문 · 시간 제한이 app.js 의 진짜 배선을
지난다. 나머지 요청은 시험이 띄운 임시 서버로 간다(127.0.0.1 · 임의 포트 · 임시 data_dir).

시간은 벽시계로 기다리지 않는다. 4초가 넘는 페이지 타이머(5초 갱신 · 10초와 30초 시간 제한)는
잡아 두고 시험이 `rcmTick(<ms>)` 로 손수 돌린다.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
from datetime import UTC, datetime, timedelta
from html import unescape
from pathlib import Path
from typing import Any

import pytest

from test_devices_m5z import BUILD, LINUX, MBP, DeviceServer
from test_server import Server
from test_web_browser import Chrome
from test_web_browser_nearby import DASH, _js_wait, _q, needs_chrome, node_eval, value

CONNECTED = "2026-12-01T09:00:00.123456Z"
RECONNECTED = "2026-12-03T10:20:30.654321Z"


def _ago(sec: int) -> str:
    return (datetime.now(UTC) - timedelta(seconds=sec)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _job(job_id: int, **patch: Any) -> dict[str, Any]:
    d: dict[str, Any] = {
        "id": job_id,
        "preset": "gate",
        "state": "running",
        "requester": "mbp",
        "joiners": 0,
        "irreversible": False,
    }
    d.update(patch)
    return d


def _worker(name: str = "build-01", **patch: Any) -> dict[str, Any]:
    """§4.2 의 줄 하나 — 놀고 있는 워커."""
    d: dict[str, Any] = {
        "name": name,
        "kind": "worker",
        "state": "idle",
        "pool": "linux",
        "bound_pool": "linux",
        "paired": True,
        "paired_host": name,
        "connected_at": CONNECTED,
        "last_seen_at": _ago(2),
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


def _client(name: str = "mbp", **patch: Any) -> dict[str, Any]:
    return _worker(
        name,
        **{
            "kind": "client",
            "state": None,
            "pool": None,
            "bound_pool": None,
            "last_seen_at": None,
            "lanes": None,
            **patch,
        },
    )


def _doc(*devices: dict[str, Any]) -> dict[str, Any]:
    return {"v": 1, "generated_at": _ago(0), "devices": list(devices)}


# ── node: 그려진 HTML 을 본다 ──────────────────────────────────────────────────


def _text(html: str) -> str:
    """화면에 보이는 글 — 태그를 빼고 공백을 하나로."""
    return re.sub(r"\s+", " ", unescape(re.sub(r"<[^>]*>", " ", html))).strip()


def _facts(row: str) -> dict[str, str]:
    """줄의 칸 이름 → 값."""
    found = re.findall(r'data-fact="(\w+)"><span class="lab">[^<]*</span>(.*?)</span>', row, re.S)
    return {k: _text(v) for k, v in found}


def _draw(fn: str, device: dict[str, Any], lang: str = "ko") -> str:
    return value(node_eval([("html", fn, [device, lang, "@TZ", "@NOW"])]), "html")


def test_dv67_each_row_has_the_seven_facts_and_a_dash_for_what_is_not_known():
    busy = _worker(
        state="busy",
        jobs=[_job(812), _job(815)],
        connected_at="2026-09-01T09:00:00.123456Z",
        last_seen_at="2026-09-04T00:52:10Z",  # node_eval 의 지금보다 2초 앞
    )
    doc = _doc(busy, _client(connected_at="2026-09-04T00:30:00.000000Z"))
    html = value(node_eval([("l", "devicesHtml", [doc, None, "ko", "@TZ", "@NOW"])]), "l")
    rows = re.split(r"(?=<div class=\"nb-row)", html)[1:]
    assert len(rows) == 2, html
    worker, client = rows
    assert "build-01" in _text(worker) and "mbp" in _text(client)
    assert re.search(r'data-device-state="busy"[^>]*>진행 중<', worker), worker
    assert re.search(rf'data-device-state=""[^>]*>{DASH}<', client), client
    facts = _facts(worker)
    assert facts == {
        "role": "worker",
        "pool": "linux",
        "jobs": "#812 · #815",
        "connected": "Sep 1 · 18:00",
        "last": "2s 전",
    }, facts
    facts = _facts(client)
    assert facts == {
        "role": "client",
        "pool": DASH,
        "jobs": "없음",
        "connected": "09:30",
        "last": DASH,
    }, facts
    # 모르는 값이 글자로 새지 않는다
    holes = _worker(
        pool=None, bound_pool=None, connected_at=None, last_seen_at=None, jobs=None, state=None
    )
    row = _draw("deviceRowHtml", holes)
    assert set(_facts(row).values()) == {"worker", DASH}, row
    assert not re.search(r"undefined|null|NaN", _text(html) + _text(row))


def test_dv68_an_unregistered_row_says_no_registered_service_and_not_idle_or_down():
    row = _worker(state="unregistered", last_seen_at=None, lanes=None)
    ko, en = _text(_draw("deviceRowHtml", row)), _text(_draw("deviceRowHtml", row, "en"))
    assert "등록된 서비스 없음" in ko
    assert "대기" not in ko and "끊김" not in ko
    assert "no registered service" in en
    assert not re.search(r"\b(idle|down)\b", en)


def test_dv79_the_dialog_of_a_silent_machine_says_the_cancel_cannot_reach_it_and_how_long():
    dev = _worker(state="down", jobs=[_job(812)], closes_in_seconds=240)
    ko = _text(_draw("deviceDialogHtml", dev))
    assert "취소를 전할 수 없는 작업이 있습니다" in ko
    assert "4m 00s" in ko
    assert "프로세스가 남을 수 있습니다" in ko
    assert "결과를 잃음" in ko
    # 취소가 닿는 기기에는 이 글이 없다
    reached = _text(_draw("deviceDialogHtml", _worker(state="busy", jobs=[_job(812)])))
    assert "취소를 전할 수 없는" not in reached and "프로세스가 남을" not in reached


def test_dv80_the_dialog_says_an_open_group_hold_stays_and_names_the_command():
    dev = _worker(holds=[{"job_id": 790, "group": "devices"}])
    ko = _text(_draw("deviceDialogHtml", dev))
    assert "그룹 홀드는 남습니다" in ko
    assert "rcm release-hold 790" in ko and "devices" in ko
    assert "release-hold" not in _text(_draw("deviceDialogHtml", _worker()))


def test_dv81_the_last_worker_of_a_pool_says_so_and_does_not_list_the_waiting_jobs_to_cancel():
    dev = _worker(state="busy", jobs=[_job(812)], pool_waiting=3)
    html = _draw("deviceDialogHtml", dev)
    assert "이 풀의 마지막 워커입니다" in _text(html)
    assert "작업 3개는 취소하지 않" in _text(html)
    assert re.findall(r'data-device-job="(\d+)"', html) == ["812"]
    for none in (None, 0):
        other = _text(_draw("deviceDialogHtml", _worker(pool_waiting=none)))
        assert "마지막 워커" not in other


def test_dv82_a_removing_row_waits_for_the_cancel_and_has_no_remove_button():
    dev = _worker(
        state="removing", jobs=[_job(812)], removing={"by": "admin", "at": "2026-12-03T09:00:00Z"}
    )
    html = _draw("deviceRowHtml", dev)
    assert "삭제 중" in _text(html)
    assert "취소 확인을 기다립니다" in _text(html)
    assert "data-device-remove" not in html and "<button" not in html
    # 같은 줄이 지우는 중이 아니면 단추가 있다
    assert "data-device-remove" in _draw("deviceRowHtml", _worker(state="busy", jobs=[_job(812)]))


def test_dv109_a_removing_row_that_waits_for_the_grace_says_that_and_the_time_left():
    dev = _worker(
        state="removing",
        jobs=[_job(812)],
        closes_in_seconds=240,
        removing={"by": "admin", "at": "2026-12-03T09:00:00Z"},
    )
    ko = _text(_draw("deviceRowHtml", dev))
    assert "취소를 전할 수 없는 작업이 닫히기를 기다립니다" in ko
    assert "4m 00s" in ko
    assert "취소 확인을 기다립니다" not in ko


def test_dv110_a_machine_that_answers_can_still_hold_a_job_the_cancel_does_not_reach():
    """앞 프로세스가 맡은 작업 — 상태는 `busy` 이고 기준은 `closes_in_seconds` 하나다."""
    dev = _worker(state="busy", jobs=[_job(812)], closes_in_seconds=240)
    ko = _text(_draw("deviceDialogHtml", dev))
    assert "취소를 전할 수 없는 작업이 있습니다" in ko
    assert "4m 00s" in ko


# ── 진짜 Chrome + 대체 서버 ───────────────────────────────────────────────────

#: `fetch` 를 가로채는 대체 서버. `window.rcmFake` 를 시험이 고친다.
#: - `devices`: §4.2 의 줄들. 삭제 요청은 §4.3 의 순서대로 이 줄들을 본다.
#: - `list`: "ok" 거나 HTTP 상태(숫자)거나 "net"(망 오류). `nearby` 도 같다.
#: - `remove`: "ok" · HTTP 상태 · "net" · "hang"(답이 오지 않는다). `applies` 가 true 면 답을 잃은
#:   요청도 서버에서는 처리된다.
#: - `hold`: true 면 삭제 요청을 붙들어 둔다. `rcmRelease()` 를 부르면 그때의 상태로 답한다.
#: - `calls`: 받은 요청 `[메서드, 경로, 본문]`. 관리자가 아닌 토큰은 403,
#:   토큰이 없거나 모르는 것이면 401 이다.
FAKE_SERVER_JS = r"""
(() => {
  const F = window.rcmFake = Object.assign({ devices: [], list: "ok", nearby: "ok", remove: "ok",
    applies: false, hold: false, calls: [] }, __CONFIG__);
  const admin = "Bearer " + __ADMIN__;
  const alice = "Bearer " + __ALICE__;
  // 긴 타이머는 잡아 둔다 — rcmTick(ms) 가 그 길이로 건 것을 한 번 돌린다
  const later = window.setTimeout.bind(window), drop = window.clearTimeout.bind(window);
  const held = new Map();
  let next = 1e9;
  window.setTimeout = (fn, ms, ...rest) => {
    if (!(ms >= 4000)) return later(fn, ms, ...rest);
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
  // §4.3: 본문 → 대상 → connected_at → 이미 지우는 중 → 보여 주지 않은 작업 → 지운다
  const remove = (b) => {
    if (!b || Object.keys(b).sort().join() !== "connected_at,jobs,name"
      || !shape.test(b.connected_at) || !Array.isArray(b.jobs)
      || !b.jobs.every(Number.isInteger)) {
      return [400, { error: "bad body", code: "bad_device_request" }];
    }
    const d = F.devices.find((x) => x.name === b.name);
    if (!d) return [404, { error: "no such device", code: "no_such_device" }];
    const mine = d.jobs.concat(d.targeted);
    const changed = d.connected_at !== b.connected_at
      || (!d.removing && mine.some((j) => !b.jobs.includes(j.id)));
    if (changed) return [409, { error: "the device changed", code: "device_changed", device: d }];
    const cancelled = d.targeted.map((j) => j.id);
    if (d.kind === "client" || !d.jobs.length) {
      F.devices = F.devices.filter((x) => x !== d);
      return [200, { v: 1, name: b.name, state: "removed", cancelled: cancelled }];
    }
    d.targeted = [];
    d.jobs.forEach((j) => { j.state = "cancelling"; });
    d.state = "removing";
    d.removing = { by: "admin", at: iso() };
    return [202, { v: 1, name: b.name, state: "removing", cancelling: d.jobs.map((j) => j.id),
      cancelled: cancelled }];
  };
  const real = window.fetch.bind(window);
  window.fetch = (path, opts) => {
    const o = opts || {}, method = o.method || "GET", p = String(path);
    const ours = /^\/api\/devices|^\/pair/.test(p);
    if (!ours) return real(path, opts);
    const body = o.body ? JSON.parse(o.body) : null;
    F.calls.push([method, p, body]);
    const auth = (o.headers || {}).Authorization;
    if (auth === alice) return answer(403, { error: "not an admin token" });
    if (auth !== admin) return answer(401, { error: "no token" });
    if (method === "GET" && p === "/api/devices") {
      return mode(F.list, () => answer(200, { v: 1, generated_at: iso(), devices: F.devices }));
    }
    if (method === "POST" && p === "/api/devices/remove") {
      const reply = () => {
        if (F.remove === "ok" || F.applies) {
          const r = remove(body);
          if (F.remove === "ok") return answer(r[0], r[1]);
        }
        if (F.remove === "hang") return new Promise(() => {});
        return mode(F.remove, null);
      };
      if (!F.hold) return reply();
      return new Promise((resolve) => { window.rcmRelease = resolve; }).then(reply);
    }
    if (method === "GET" && p === "/pair/nearby") {
      return mode(F.nearby, () => answer(200, { v: 1, search: null, devices_truncated: 0,
        advertise: { on: true, name: "build-02", error: null },
        devices: [{ id: "a".repeat(32), short: "aaaaaa", name: "new-box", os: null, version: null,
          role: "worker", addrs: ["192.0.2.20"], via: ["direct"], first_seen: iso(),
          last_seen: iso(), stale: false, name_taken: false, changed_since_first: [],
          window: null }],
        viewers: { recorded: true, since: iso(), rows: [], evicted: 0 } }));
    }
    return answer(404, { error: "not in the fake server: " + method + " " + p });
  };
})();
"""


def _fake_source(config: str, tokens: dict[str, str]) -> str:
    return (
        FAKE_SERVER_JS.replace("__CONFIG__", config)
        .replace("__ADMIN__", json.dumps(tokens["admin"]))
        .replace("__ALICE__", json.dumps(tokens["alice"]))
    )


#: 대체 서버를 node 에서 띄워 요청들을 차례로 넣는다. 입력은 `[줄들, 메서드, 경로, 본문, 토큰]` 이고
#: 출력은 `[상태, 본문]` 이다. 줄들이 null 이면 앞 요청이 남긴 것을 그대로 쓴다.
_FAKE_IN_NODE = """
const steps = JSON.parse(require("fs").readFileSync(0, "utf8"));
global.window = { fetch: () => Promise.reject(new Error("not ours")), setTimeout, clearTimeout };
eval(process.argv[1]);
(async () => {
  const out = [];
  for (const [devices, method, path, body, token] of steps) {
    if (devices) window.rcmFake.devices = devices;
    const headers = token ? { Authorization: "Bearer " + token } : {};
    const r = await window.fetch(path, { method, headers, body: body && JSON.stringify(body) });
    out.push([r.status, await r.json()]);
  }
  process.stdout.write(JSON.stringify(out));
})();
"""


def _same_shape(real: Any, fake: Any, at: str) -> None:
    """키와 JSON 형이 같은가. 한쪽이 null 이면 형은 견주지 않는다."""
    if real is None or fake is None:
        return
    assert type(real) is type(fake), (at, real, fake)
    if isinstance(real, dict):
        assert set(real) == set(fake), (at, sorted(set(real) ^ set(fake)))
        for key in real:
            _same_shape(real[key], fake[key], f"{at}.{key}")
    elif isinstance(real, list):
        assert len(real) == len(fake), (at, real, fake)
        for n, (a, b) in enumerate(zip(real, fake, strict=True)):
            _same_shape(a, b, f"{at}[{n}]")


def test_the_fake_server_answers_like_the_real_one(tmp_path: Path):
    """대체 서버와 진짜 서버는 따로 만들었다. 같은 요청에 같은 상태 · 같은 키 · 같은 코드로 답하는지
    진짜 라우트에 견준다. 이 시험이 빨가면 아래 화면 시험들은 없는 서버를 보고 있는 것이다."""
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed")
    remove = "/api/devices/remove"
    steps: list[list[Any]] = []
    real: list[tuple[int, Any]] = []
    s = DeviceServer(tmp_path)
    try:

        def rows() -> list[dict[str, Any]]:
            return list(s.devices().values())

        def both(
            method: str,
            path: str,
            body: Any = None,
            *,
            token: str | None = "admin",
            carry: bool = False,
        ) -> None:
            """진짜 서버의 지금 줄들을 대체 서버에 주고 같은 요청을 두 쪽에 보낸다. `carry` 면 대체
            서버가 앞 요청에서 스스로 바꾼 줄을 견준다."""
            mine = None if carry else rows()
            steps.append([mine, method, path, body, token and s.tokens.get(token, token)])
            real.append(s.req(method, path, token=token, json_body=body))

        # 줄의 모든 목록이 차 있는 순간 — 시험이 손으로 만드는 줄을 진짜 줄에 견준다
        s.registered(BUILD, pool=LINUX, lanes=2)
        s.held_job(BUILD, "ship")
        s.running_on(BUILD)
        s.put(target=BUILD)
        s.put(by=MBP)
        by_hand = [
            _worker(
                state="busy",
                jobs=[_job(812)],
                targeted=[_job(813, state="queued")],
                holds=[{"job_id": 790, "group": "devices"}],
            ),
            _client(requested=[_job(814, state="queued")]),
        ]
        for hand in by_hand:
            _same_shape(s.device(hand["name"]), hand, f"the row of {hand['name']} made by hand")
        both("GET", "/api/devices")
        both("GET", "/api/devices", token=None)
        good = s.body_for(s.device())
        both("POST", remove, good, token=None)
        both("POST", remove, {"name": BUILD})
        both("POST", remove, {**good, "name": "no-such"})
        both("POST", remove, {**good, "jobs": []})
        both("POST", remove, {**good, "connected_at": CONNECTED})
        both("POST", remove, good)
        both("GET", "/api/devices", carry=True)  # 이제 삭제 중인 줄이다
        both("POST", remove, good)
        both("POST", remove, s.body_for(s.device(MBP)))
        s.registered("build-02", pool=LINUX)
        both("POST", remove, s.body_for(s.device("build-02")))
        both("GET", "/api/devices", token="alice")
        both("POST", remove, good, token="alice")
        both("GET", "/api/devices", token="unknown")  # 서버에 없는 토큰
        both("POST", remove, good, token="unknown")
    finally:
        s.close()
    source = _fake_source("{}", s.tokens)
    out = subprocess.run(
        [node, "-e", _FAKE_IN_NODE, source],
        input=json.dumps(steps),
        capture_output=True,
        text=True,
        timeout=20,
    )
    assert out.returncode == 0, out.stderr[-800:]
    fake = json.loads(out.stdout)
    assert [status for status, _ in real] == [
        *(200, 401, 401, 400, 404, 409, 409, 202, 200, 202, 200, 200, 403, 403, 401, 401)
    ]
    # 대체 서버는 지운 기기의 줄만 바꾼다(맡긴 사람의 줄은 그대로 둔다) — 그 줄만 견준다
    for answers in (real, fake):
        doc = answers[8][1]
        doc["devices"] = [d for d in doc["devices"] if d["name"] == BUILD]
    listed = [answers[8][1]["devices"][0] for answers in (real, fake)]
    for key in ("state", "targeted"):
        assert listed[0][key] == listed[1][key], key
    assert all(d["state"] == "removing" and d["removing"] for d in listed)
    assert [[j["state"] for j in d["jobs"]] for d in listed] == [["cancelling"]] * 2
    for (status, body), (fake_status, fake_body), step in zip(real, fake, steps, strict=True):
        at = f"{step[1]} {step[2]} {step[3]}"
        assert status == fake_status, (at, body, fake_body)
        _same_shape(body, fake_body, at)
        for key in ("v", "code", "name", "state", "cancelling", "cancelled"):
            assert body.get(key) == fake_body.get(key), (at, key, body, fake_body)


DLG = "document.getElementById('device-dialog')"
OPEN = f"({DLG} !== null && {DLG}.open)"
GO = _q("#device-dialog [data-device-go]")
STATUS = _q("#device-dialog [data-device-status]", ".textContent")
DLG_TEXT = f"{DLG}.innerText"
LIST_TEXT = _q("#nearby [data-devices]", ".innerText")
REMOVE_BUTTONS = "document.querySelectorAll('#nearby [data-device-remove]').length"
ROWS = "document.querySelectorAll('#nearby [data-device]').length"
CHANGED = _q("#device-dialog [data-device-changed]")
#: 보이는 토스트의 글. 없으면 빈 글
TOAST = "(((t) => t.hidden ? '' : t.textContent)(document.getElementById('toast')))"
FAILED = _q("#nearby [data-devices-failed]") + " !== null"
#: 「지우는 중」의 글 — 답을 잃은 시험이 이 말이 없는지 본다
REMOVING_WORDS = "삭제 중"


def _fake(c: Chrome, **patch: Any) -> None:
    """대체 서버의 상태를 고친다."""
    c.eval(f"(() => {{ Object.assign(window.rcmFake, {json.dumps(patch)}); return true; }})()")


def _open(
    c: Chrome,
    srv: Server,
    devices: list[dict[str, Any]],
    *,
    token: str | None = "admin",
    lang: str = "ko",
    ready: str | None = None,
    **config: Any,
) -> str:
    source = _fake_source(json.dumps({"devices": devices, **config}), srv.tokens)
    c.call("Page.addScriptToEvaluateOnNewDocument", {"source": source})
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


def _rows(c: Chrome, n: int) -> None:
    _js_wait(c, f"{ROWS} === {n}")


def _calls(c: Chrome, method: str, path: str) -> list[Any]:
    """그 요청들의 본문."""
    calls = json.loads(c.eval("JSON.stringify(window.rcmFake.calls)"))
    return [body for m, p, body in calls if (m, p) == (method, path)]


def _lists(c: Chrome) -> int:
    return len(_calls(c, "GET", "/api/devices"))


def _removals(c: Chrome) -> list[Any]:
    return _calls(c, "POST", "/api/devices/remove")


def _tick(c: Chrome, ms: int = 5000) -> None:
    """그 길이의 타이머를 돌리고, 나간 목록 읽기의 답이 그려질 때까지 기다린다."""
    assert c.eval(f"window.rcmTick({ms})") >= 1, f"no {ms} ms timer is armed"
    _settle(c)


def _settle(c: Chrome) -> None:
    """이미 나간 대체 서버의 답(바로 이행되는 약속)이 화면까지 간 뒤로."""
    c.frames(3)


def _press(c: Chrome, name: str = "build-01") -> None:
    """그 기기의 「삭제」를 누르고 다이얼로그가 열릴 때까지."""
    c.eval(_q(f'#nearby [data-device-remove="{name}"]', ".focus()"))
    c.eval(_q(f'#nearby [data-device-remove="{name}"]', ".click()"))
    _js_wait(c, OPEN)


def _ask(c: Chrome, name: str = "build-01") -> None:
    """다이얼로그를 열고 확인을 누를 수 있을 때까지."""
    _press(c, name)
    _js_wait(c, GO + ".disabled === false")


def _confirm(c: Chrome) -> None:
    c.eval(_q("#device-dialog [data-device-go]", ".click()"))


def _escape(c: Chrome) -> None:
    for kind in ("keyDown", "keyUp"):
        c.call(
            "Input.dispatchKeyEvent",
            {"type": kind, "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27},
        )


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    yield s
    s.close()


@needs_chrome
def test_dv69_an_unread_list_is_one_failure_line_without_rows_or_an_empty_list(srv, tmp_path):
    with Chrome(tmp_path / "chrome-dv-69", window="1200,900") as c:
        _open(c, srv, [_worker(), _client()])
        for mode in (500, 404, "net"):
            # 먼저 읽힌 목록이 있다 — 실패하면 지난 목록도 사라져야 한다
            _rows(c, 2)
            assert c.eval(REMOVE_BUTTONS) == 2
            _fake(c, list=mode)
            _tick(c)
            _js_wait(c, FAILED)
            assert "연결된 기기 목록을 읽지 못했습니다" in c.eval(LIST_TEXT), mode
            assert c.eval(ROWS) == 0, mode
            assert c.eval(REMOVE_BUTTONS) == 0, mode
            assert c.eval(_q("#nearby [data-devices-empty]")) is None, mode
            assert "연결된 기기가 없습니다" not in c.eval(LIST_TEXT), mode
            _fake(c, list="ok")
            _tick(c)
        # 읽혔는데 비었으면 그때만 「없습니다」라고 한다
        _fake(c, devices=[])
        _tick(c)
        _js_wait(c, _q("#nearby [data-devices-empty]") + " !== null")
        assert "연결된 기기가 없습니다" in c.eval(LIST_TEXT)
        assert c.eval(FAILED) is False
        assert c.page_errors() == []


@needs_chrome
def test_dv70_one_side_failing_leaves_the_other_list_on_the_page(srv, tmp_path):
    nearby = "document.querySelectorAll('#nearby [data-nearby-connect]').length"
    with Chrome(tmp_path / "chrome-dv-70", window="1200,900") as c:
        _open(c, srv, [_worker()], list=500)
        _js_wait(c, FAILED)
        _js_wait(c, f"{nearby} === 1")
        assert "new-box" in c.eval(_q("#nearby [data-nearby-list]", ".innerText"))
        assert c.eval(_q("#nearby [data-nearby-load-failed]")) is None
        # 거꾸로도 같다
        _fake(c, list="ok", nearby=500)
        _tick(c)
        _rows(c, 1)
        _js_wait(c, _q("#nearby [data-nearby-load-failed]") + " !== null")
        assert c.eval(nearby) == 0 and c.eval(ROWS) == 1
        assert c.page_errors() == []


@needs_chrome
def test_dv71_without_an_admin_token_the_device_list_is_never_asked_for(srv, tmp_path):
    reason = _q("#nearby [data-nearby-admin-only]") + " !== null"
    with Chrome(tmp_path / "chrome-dv-71", window="1200,900") as c:
        base = _open(c, srv, [_worker()], token=None, ready=reason)
        _settle(c)
        assert _lists(c) == 0
        assert c.eval(ROWS) == 0 and c.eval(REMOVE_BUTTONS) == 0
        c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['alice'])})")
        c.open(base + "&as=client#/nearby", ready_js=reason)
        _settle(c)
        assert c.eval("localStorage.getItem('rcm.token')") == srv.tokens["alice"]
        assert _lists(c) == 0
        # 기록이 살아 있다는 확인: 관리자 토큰이면 묻고 그린다
        c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['admin'])})")
        c.open(base + "&as=admin#/nearby", ready_js=f"{ROWS} === 1")
        assert _lists(c) >= 1
        assert c.page_errors() == []


@needs_chrome
def test_dv72_the_dialog_lists_both_running_jobs_and_offers_to_cancel_them_all(srv, tmp_path):
    jobs = [_job(812, requester="mbp"), _job(815, preset="nightly", requester="build-02")]
    with Chrome(tmp_path / "chrome-dv-72", window="1200,900") as c:
        _open(c, srv, [_worker(state="busy", jobs=jobs)])
        _rows(c, 1)
        _ask(c)
        items = c.eval(
            "[...document.querySelectorAll('#device-dialog [data-device-job]')]"
            ".map((el) => el.innerText)"
        )
        assert len(items) == 2, items
        for item, words in zip(
            items, (("#812", "gate", "mbp"), ("#815", "nightly", "build-02")), strict=True
        ):
            assert all(w in item for w in words), item
        assert c.eval(GO + ".textContent") == "모두 취소하고 삭제"
        assert "build-01" in c.eval(DLG_TEXT)
        assert "같은 이름의 토큰을 바꿉니다" in c.eval(DLG_TEXT)
        # 확인하면 두 작업과 그 연결한 때가 나가고, 다이얼로그가 닫히고 줄이 「삭제 중」이 된다
        _confirm(c)
        _js_wait(c, f"!{OPEN}")
        assert _removals(c) == [{"name": "build-01", "connected_at": CONNECTED, "jobs": [812, 815]}]
        _js_wait(c, f"{LIST_TEXT}.includes('{REMOVING_WORDS}')")
        assert c.eval(REMOVE_BUTTONS) == 0
        assert c.page_errors() == []


@needs_chrome
def test_dv73_closing_or_escape_sends_no_removal(srv, tmp_path):
    with Chrome(tmp_path / "chrome-dv-73", window="1200,900") as c:
        _open(c, srv, [_worker(state="busy", jobs=[_job(812)])])
        _rows(c, 1)
        _ask(c)
        c.eval(_q("#device-dialog [data-device-cancel]", ".click()"))
        _js_wait(c, f"!{OPEN}")
        _settle(c)
        assert _removals(c) == []
        _ask(c)
        _escape(c)
        _js_wait(c, f"!{OPEN}")
        _settle(c)
        assert _removals(c) == []
        assert c.eval(REMOVE_BUTTONS) == 1
        assert c.page_errors() == []


@needs_chrome
def test_dv74_when_the_list_cannot_be_read_on_open_the_confirm_stays_off(srv, tmp_path):
    with Chrome(tmp_path / "chrome-dv-74", window="1200,900") as c:
        _open(c, srv, [_worker()])
        _rows(c, 1)
        _fake(c, list=500)
        _press(c)
        _js_wait(c, f"{STATUS}.includes('읽지 못했습니다')")
        assert c.eval(GO + ".disabled") is True
        assert "맡긴 작업이 없습니다" not in c.eval(DLG_TEXT)
        # 꺼진 단추를 비켜 가는 제출도 나가지 않는다
        c.eval(_q("#device-dialog form", ".requestSubmit()"))
        _settle(c)
        assert _removals(c) == []
        assert c.eval(GO + ".disabled") is True
        # 대조: 읽히는 목록이면 같은 기기에 그 글이 있고 단추가 켜진다
        _fake(c, list="ok")
        _tick(c)
        _js_wait(c, GO + ".disabled === false")
        assert "맡긴 작업이 없습니다" in c.eval(DLG_TEXT)
        assert c.eval(GO + ".textContent") == "삭제"
        assert c.page_errors() == []


@needs_chrome
def test_dv75_two_fast_confirms_send_one_removal(srv, tmp_path):
    with Chrome(tmp_path / "chrome-dv-75", window="1200,900") as c:
        _open(c, srv, [_worker()], remove="hang")
        _rows(c, 1)
        _ask(c)
        # 같은 틱에 두 번 누르고, 꺼진 단추를 비켜 가는 제출도 한 번 더 한다
        c.eval(
            "(() => { const b = document.querySelector('#device-dialog [data-device-go]');"
            " b.click(); b.click(); b.form.requestSubmit(); return true; })()"
        )
        _settle(c)
        assert len(_removals(c)) == 1
        assert c.eval(GO + ".disabled") is True
        assert c.page_errors() == []


@needs_chrome
def test_dv76_a_new_job_makes_the_dialog_ask_again_and_nothing_is_sent_by_itself(srv, tmp_path):
    with Chrome(tmp_path / "chrome-dv-76", window="1200,900") as c:
        _open(c, srv, [_worker(state="busy", jobs=[_job(812)])])
        _rows(c, 1)
        _ask(c)
        _fake(c, devices=[_worker(state="busy", jobs=[_job(812), _job(820, requester="mbp")])])
        _confirm(c)
        _js_wait(c, _q('#device-dialog [data-device-job="820"]') + " !== null")
        assert c.eval(OPEN) is True
        assert c.eval(GO + ".disabled") is False
        assert "다시 연결됐습니다" not in c.eval(DLG_TEXT)  # 작업만 늘었다
        _tick(c)
        assert [b["jobs"] for b in _removals(c)] == [[812]]
        # 다시 확인하면 새 목록이 나간다
        _confirm(c)
        _js_wait(c, f"!{OPEN}")
        assert [b["jobs"] for b in _removals(c)] == [[812], [812, 820]]
        assert c.page_errors() == []


@needs_chrome
def test_dv77_a_machine_that_leaves_the_list_under_the_open_dialog_is_already_gone(srv, tmp_path):
    with Chrome(tmp_path / "chrome-dv-77", window="1200,900") as c:
        _open(c, srv, [_worker(), _client()])
        _rows(c, 2)
        _ask(c)
        assert "이미 목록에 없습니다" not in c.eval(DLG_TEXT)
        _fake(c, devices=[_client()])
        _tick(c)
        _js_wait(c, f"{STATUS}.includes('이미 목록에 없습니다')")
        assert c.eval(OPEN) is True
        assert c.eval(GO + ".disabled") is True
        assert c.page_errors() == []


@needs_chrome
def test_a_404_says_the_machine_is_already_gone_and_turns_the_confirm_off(srv, tmp_path):
    """§4.8: 누른 뒤에야 서버가 없다고 답한 경우."""
    with Chrome(tmp_path / "chrome-dv-404", window="1200,900") as c:
        _open(c, srv, [_worker()])
        _rows(c, 1)
        _ask(c)
        _fake(c, devices=[])
        _confirm(c)
        _js_wait(c, f"{STATUS}.includes('이미 목록에 없습니다')")
        assert len(_removals(c)) == 1
        assert c.eval(OPEN) is True and c.eval(GO + ".disabled") is True
        _js_wait(c, _q("#nearby [data-devices-empty]") + " !== null")
        assert c.page_errors() == []


def _lose_the_answer(c: Chrome, how: Any, **patch: Any) -> None:
    """확인을 누르고 그 답을 잃는다 — 시간 초과면 30초 제한을 손으로 돌린다."""
    _fake(c, remove=how, **patch)
    _confirm(c)
    _js_wait(c, "window.rcmFake.calls.some((x) => x[1] === '/api/devices/remove')")
    if how == "hang":
        _tick(c, 30000)


@needs_chrome
@pytest.mark.parametrize("how", ["hang", "net", 503])
def test_dv78_a_lost_answer_with_a_removing_row_says_removing_not_failed(srv, tmp_path, how):
    with Chrome(tmp_path / f"chrome-dv-78-{how}", window="1200,900") as c:
        _open(c, srv, [_worker(state="busy", jobs=[_job(812)])], applies=True)
        _rows(c, 1)
        _ask(c)
        before = _lists(c)
        _lose_the_answer(c, how)
        _js_wait(c, f"{STATUS}.includes('{REMOVING_WORDS}')")
        assert _lists(c) == before + 1, "the page has to read the list again before it speaks"
        assert not re.search(r"실패|못했|알 수 없", c.eval(DLG_TEXT)), c.eval(DLG_TEXT)
        assert c.eval(GO + ".disabled") is True
        assert len(_removals(c)) == 1
        # 줄이 목록에서 빠지면 지워졌다고 바뀐다
        _fake(c, devices=[])
        _tick(c)
        _js_wait(c, f"{STATUS}.includes('지워졌습니다')")
        assert c.page_errors() == []


@needs_chrome
def test_a_lost_answer_with_the_row_gone_says_removed(srv, tmp_path):
    """§4.8: 답을 못 받았는데 다시 읽은 목록에 그 줄이 없다."""
    with Chrome(tmp_path / "chrome-dv-gone", window="1200,900") as c:
        _open(c, srv, [_worker()], applies=True)
        _rows(c, 1)
        _ask(c)
        _lose_the_answer(c, "net")
        _js_wait(c, f"{STATUS}.includes('지워졌습니다')")
        assert c.eval(GO + ".disabled") is True
        assert c.page_errors() == []


@needs_chrome
def test_dv122_a_lost_answer_with_the_same_row_says_not_removed_yet_and_can_be_pressed_again(
    srv, tmp_path
):
    with Chrome(tmp_path / "chrome-dv-122", window="1200,900") as c:
        _open(c, srv, [_worker(state="busy", jobs=[_job(812)])])
        _rows(c, 1)
        _ask(c)
        _lose_the_answer(c, "hang")
        _js_wait(c, f"{STATUS}.includes('아직 삭제되지 않았습니다')")
        assert c.eval(GO + ".disabled") is False
        assert REMOVING_WORDS not in c.eval(DLG_TEXT)
        assert REMOVING_WORDS not in c.eval(LIST_TEXT)
        # 늦은 요청이 그 뒤에 서버에 왔다 — 5초 갱신이 따라가 말을 바꾼다
        _fake(
            c,
            devices=[
                _worker(state="removing", jobs=[_job(812)], removing={"by": "a", "at": _ago(0)})
            ],
        )
        _tick(c)
        _js_wait(c, f"{STATUS}.includes('{REMOVING_WORDS}')")
        assert c.eval(GO + ".disabled") is True
        assert len(_removals(c)) == 1
        assert c.page_errors() == []


@needs_chrome
def test_dv123_when_the_answer_and_the_list_are_both_lost_the_page_says_it_does_not_know(
    srv, tmp_path
):
    with Chrome(tmp_path / "chrome-dv-123", window="1200,900") as c:
        _open(c, srv, [_worker(state="busy", jobs=[_job(812)])])
        _rows(c, 1)
        _ask(c)
        _lose_the_answer(c, "hang", list=500)
        _js_wait(c, f"{STATUS}.includes('삭제됐는지 알 수 없습니다')")
        said = c.eval(DLG_TEXT) + c.eval(LIST_TEXT)
        assert "지워졌" not in said and "삭제했습니다" not in said, said
        assert REMOVING_WORDS not in said, said
        # 목록이 다시 읽히면 그때 본 대로 말한다
        _fake(c, list="ok")
        _tick(c)
        _js_wait(c, f"{STATUS}.includes('아직 삭제되지 않았습니다')")
        assert c.page_errors() == []


@needs_chrome
def test_dv120_a_machine_connected_again_under_the_name_is_asked_about_again(srv, tmp_path):
    with Chrome(tmp_path / "chrome-dv-120", window="1200,900") as c:
        _open(c, srv, [_worker()])
        _rows(c, 1)
        _ask(c)
        _fake(c, devices=[_worker(connected_at=RECONNECTED, paired_host="build-02")])
        _confirm(c)
        _js_wait(c, f"{DLG_TEXT}.includes('그사이 이 이름으로 다시 연결됐습니다')")
        assert c.eval(OPEN) is True
        again = c.eval(_q("#device-dialog [data-device-changed]", ".innerText"))
        # 새 연결 시각은 초까지 — 시간대는 페이지가 쓰는 것이라 분과 초만 본다
        assert re.search(r"\d{2}:20:30\b", again), again
        assert "build-02" in again, again
        _tick(c)
        assert [b["connected_at"] for b in _removals(c)] == [CONNECTED]
        # 다시 확인하면 새 값이 나간다
        _confirm(c)
        _js_wait(c, f"!{OPEN}")
        assert [b["connected_at"] for b in _removals(c)] == [CONNECTED, RECONNECTED]
        assert c.page_errors() == []


@needs_chrome
def test_a_409_without_the_new_row_reads_the_list_and_asks_about_what_is_there(srv, tmp_path):
    """409 의 `device` 가 빠졌거나 못 읽는 꼴이어도 옛 값을 다시 보내게 두지 않는다."""
    with Chrome(tmp_path / "chrome-dv-409", window="1200,900") as c:
        _open(c, srv, [_worker()], code="device_changed")
        _rows(c, 1)
        _ask(c)
        _fake(c, devices=[_worker(connected_at=RECONNECTED)], remove=409)
        _confirm(c)
        _js_wait(c, f"{DLG_TEXT}.includes('그사이 이 이름으로 다시 연결됐습니다')")
        assert c.eval(GO + ".disabled") is False
        _fake(c, remove="ok")
        _confirm(c)
        _js_wait(c, f"!{OPEN}")
        assert [b["connected_at"] for b in _removals(c)] == [CONNECTED, RECONNECTED]
        assert c.page_errors() == []


@needs_chrome
def test_dv121_the_confirm_sends_the_row_it_drew_and_not_the_one_read_later(srv, tmp_path):
    with Chrome(tmp_path / "chrome-dv-121", window="1200,900") as c:
        _open(c, srv, [_worker(state="busy", jobs=[_job(812)])])
        _rows(c, 1)
        _ask(c)
        _fake(c, devices=[_worker(state="down", connected_at=RECONNECTED)])
        _tick(c)
        _js_wait(c, f"{LIST_TEXT}.includes('끊김')")  # 목록은 새 줄을 그렸다
        assert _removals(c) == []
        _confirm(c)
        _js_wait(c, f"{DLG_TEXT}.includes('다시 연결됐습니다')")
        assert _removals(c) == [{"name": "build-01", "connected_at": CONNECTED, "jobs": [812]}]
        assert c.page_errors() == []


@needs_chrome
def test_dv83_a_hostile_name_is_text_inside_bdi_in_the_list_and_the_dialog(srv, tmp_path):
    name = '<img src=x onerror="window.__pwned=1">\u202eevil\\"]'
    dev = _worker(
        name,
        state="busy",
        pool="<b id=p>\u202e",
        jobs=[_job(812, preset=name, requester=name)],
        holds=[{"job_id": 790, "group": name}],
    )
    with Chrome(tmp_path / "chrome-dv-83", window="1200,900") as c:
        _open(c, srv, [dev])
        _rows(c, 1)
        c.eval(_q("#nearby [data-device-remove]", ".click()"))
        _js_wait(c, f"{OPEN} && {GO}.disabled === false")
        for where in ("#nearby [data-devices]", "#device-dialog"):
            seen = c.eval(
                "((s) => ({ img: s.querySelectorAll('img, b#p').length,"
                " on: [...s.querySelectorAll('*')].filter((el) => [...el.attributes]"
                ".some((a) => /^on/i.test(a.name))).length,"
                " bdi: [...s.querySelectorAll('bdi')].map((el) => el.textContent),"
                # 이름이 든 글자 마디는 모두 <bdi> 안이다
                " loose: (() => { const w = document.createTreeWalker(s, NodeFilter.SHOW_TEXT);"
                " let n = 0; while (w.nextNode()) if (w.currentNode.data.includes('evil')"
                " && !w.currentNode.parentElement.closest('bdi')) n += 1; return n; })() }))"
                f"({_q(where)})"
            )
            assert seen["img"] == 0 and seen["on"] == 0, (where, seen)
            assert name in seen["bdi"], (where, seen)
            assert seen["loose"] == 0, (where, seen)
        assert c.eval("window.__pwned || 0") == 0
        # 낯선 글자가 든 이름도 닫으면 초점이 그 줄로 돌아오고, 확인은 이름을 글자 그대로 보낸다
        _escape(c)
        _js_wait(c, f"!{OPEN}")
        _js_wait(c, "document.activeElement.hasAttribute('data-device-remove')")
        c.eval(_q("#nearby [data-device-remove]", ".click()"))
        _js_wait(c, f"{OPEN} && {GO}.disabled === false")
        _confirm(c)
        _js_wait(c, "window.rcmFake.calls.some((x) => x[1] === '/api/devices/remove')")
        assert _removals(c)[0]["name"] == name
        assert c.page_errors() == []


@needs_chrome
@pytest.mark.parametrize("lang", ["ko", "en"])
def test_dv84_long_names_stay_inside_390_px_in_the_list_and_the_dialog(srv, tmp_path, lang):
    long = "W" * 64
    dev = _worker(
        long,
        state="removing",
        pool=long,
        bound_pool="V" * 64,
        paired_host=long,
        closes_in_seconds=240,
        removing={"by": long, "at": _ago(5)},
        jobs=[_job(812)],
    )
    asked = _worker(
        "X" * 64,
        state="down",
        pool=long,
        bound_pool="V" * 64,
        closes_in_seconds=240,
        pool_waiting=3,
        jobs=[_job(i, preset=long, requester=long, irreversible=True) for i in range(812, 820)],
        targeted=[_job(830, state="queued", joiners=2)],
        holds=[{"job_id": 790, "group": long}],
    )
    client = _client("Y" * 64, requested=[_job(i, preset=long) for i in range(900, 909)])
    with Chrome(tmp_path / f"chrome-dv-84-{lang}", window="900,844") as c:
        c.viewport(390, 844, mobile=True)
        _open(c, srv, [dev, asked, client], lang=lang)
        _rows(c, 3)
        assert c.eval("window.innerWidth") == 390
        assert c.eval("document.documentElement.lang") == lang
        assert c.eval("document.documentElement.scrollWidth") <= 390
        for name in ("X" * 64, "Y" * 64):
            _ask(c, name)
            assert c.eval("document.documentElement.scrollWidth") <= 390, name
            box = c.eval(
                f"(() => {{ const d = {DLG}, r = d.getBoundingClientRect();"
                " const wide = [...d.querySelectorAll('*')]"
                ".filter((el) => el.getBoundingClientRect().right > r.right + 0.5)"
                ".map((el) => el.outerHTML.slice(0, 80));"
                " return { left: r.left, right: r.right, over: d.scrollWidth - d.clientWidth,"
                " wide: wide }; })()"
            )
            assert box["left"] >= 0 and box["right"] <= 390, box
            assert box["over"] <= 0 and box["wide"] == [], box
            text = c.eval(DLG_TEXT) + c.eval(LIST_TEXT)
            if lang == "en":
                assert not re.search(r"[가-힣]", text), re.findall(r".{0,20}[가-힣].{0,20}", text)
            _escape(c)
            _js_wait(c, f"!{OPEN}")
        assert c.page_errors() == []


@needs_chrome
def test_dv85_two_refreshes_keep_the_focus_on_the_same_machine_s_remove_button(srv, tmp_path):
    with Chrome(tmp_path / "chrome-dv-85", window="1200,900") as c:
        _open(c, srv, [_worker(), _worker("build-02"), _client()])
        _rows(c, 3)
        c.eval(_q('#nearby [data-device-remove="build-02"]', ".focus()"))
        for state, word in (("down", "끊김"), ("held", "부하로 대기")):
            c.eval("(() => { window.rcmOld = document.activeElement; return true; })()")
            before = _lists(c)
            # 순서도 바꾼다 — 몇 번째 줄인지가 아니라 그 기기를 따라간다
            _fake(c, devices=[_worker("build-02", state=state), _worker(), _client()])
            _tick(c)
            _js_wait(c, f"{LIST_TEXT}.includes('{word}')")
            assert _lists(c) == before + 1
            assert c.eval("window.rcmOld.isConnected") is False, "the row was not redrawn"
            assert c.eval("document.activeElement.getAttribute('data-device-remove')") == "build-02"
        assert c.page_errors() == []


@needs_chrome
def test_dv87_the_focus_starts_on_close_and_escape_returns_it_to_that_row(srv, tmp_path):
    with Chrome(tmp_path / "chrome-dv-87", window="1200,900") as c:
        _open(c, srv, [_worker(), _worker("build-02")])
        _rows(c, 2)
        _ask(c, "build-02")
        assert c.eval("document.activeElement.hasAttribute('data-device-cancel')") is True
        # 열려 있는 동안 줄이 다시 그려져 눌렀던 단추는 이제 문서에 없다
        _tick(c)
        assert c.eval("document.activeElement.hasAttribute('data-device-cancel')") is True
        _escape(c)
        _js_wait(c, f"!{OPEN}")
        _js_wait(c, "document.activeElement.getAttribute('data-device-remove') === 'build-02'")
        assert c.page_errors() == []


@needs_chrome
def test_leaving_the_tab_or_losing_the_token_closes_the_dialog_and_stops_the_list(srv, tmp_path):
    with Chrome(tmp_path / "chrome-dv-leave", window="1200,900") as c:
        _open(c, srv, [_worker()])
        _rows(c, 1)
        _ask(c)
        c.eval("location.hash = '#/'")
        _js_wait(c, f"!{OPEN}")
        _settle(c)
        before = _lists(c)
        c.eval("window.rcmTick(5000)")
        _settle(c)
        assert _lists(c) == before, "the list is read while another view is on the screen"
        c.eval("location.hash = '#/nearby'")
        _rows(c, 1)
        _ask(c)
        # 서버가 토큰을 거절하면 다른 탭처럼 이유 화면으로 돌아간다
        _fake(c, remove=401)
        _confirm(c)
        _js_wait(c, _q("#nearby [data-nearby-admin-only]") + " !== null")
        _js_wait(c, f"!{OPEN}")
        assert c.eval(ROWS) == 0
        assert c.page_errors() == []


@needs_chrome
def test_a_stand_in_without_the_devices_call_is_an_unread_list_not_a_crash(srv, tmp_path):
    """§4.8: 시험 대역처럼 `devices()` 가 없는 호출 층이면 목록을 못 읽은 것으로 그린다."""
    with Chrome(tmp_path / "chrome-dv-old", window="1200,900") as c:
        c.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": "window.rcmNearbyApi = { nearby: () => new Promise(() => {}) };"},
        )
        _open(c, srv, [_worker()])
        _js_wait(c, FAILED)
        assert c.eval(ROWS) == 0
        assert c.eval(_q("#nearby [data-devices-empty]")) is None
        assert c.page_errors() == []


@needs_chrome
def test_changing_the_language_redraws_the_open_dialog_and_keeps_what_it_asks(srv, tmp_path):
    """다이얼로그를 연 채 언어를 바꾼다. 글만 바뀌고 물은 줄은 그대로다."""
    with Chrome(tmp_path / "chrome-dv-lang", window="1200,900") as c:
        _open(c, srv, [_worker(state="busy", jobs=[_job(812)])])
        _rows(c, 1)
        _ask(c)
        again = _worker(state="busy", jobs=[_job(820)], connected_at=RECONNECTED)
        _fake(c, devices=[again])
        _confirm(c)
        _js_wait(c, f"{DLG_TEXT}.includes('다시 연결됐습니다')")
        c.eval(_q("#lang-btn", ".click()"))
        _js_wait(c, "document.documentElement.lang === 'en'")
        said = c.eval(DLG_TEXT)
        for words in (
            "Remove build-01",
            "connected again under this name",
            "Its 1 job is cancelled first",
            "Cancel them all and remove",
        ):
            assert words in said, said
        left = c.eval(DLG_TEXT) + c.eval(LIST_TEXT)
        assert not re.search(r"[가-힣]", left), re.findall(r".{0,20}[가-힣].{0,20}", left)
        assert c.eval(GO + ".disabled") is False
        _confirm(c)
        _js_wait(c, f"!{OPEN}")
        assert [(b["connected_at"], b["jobs"]) for b in _removals(c)] == [
            (CONNECTED, [812]),
            (RECONNECTED, [820]),
        ]
        assert c.page_errors() == []


_BUSY = _worker(state="busy", jobs=[_job(812)])
#: 보내는 중에 닫은 뒤의 토스트: 이름 → (답하기 전에 서버에서 바뀐 것, 한국어, 영어)
AFTER_CLOSING: dict[str, tuple[dict[str, Any], str, str]] = {
    "removing": ({}, "이 기기는 삭제 중입니다", "This machine is being removed"),
    "removed": ({"devices": [_worker()]}, "이 기기는 지워졌습니다", "This machine was removed"),
    "a new job": (
        {"devices": [_worker(state="busy", jobs=[_job(812), _job(820)])]},
        "그사이 바뀐 것이 있어 삭제하지 않았습니다",
        "It changed meanwhile, so nothing was removed",
    ),
    "connected again": (
        {"devices": [_worker(connected_at=RECONNECTED)]},
        "앞 연결의 작업은 이미 취소됐을 수 있습니다",
        "jobs of the earlier connection may already be cancelled",
    ),
    "a 409 without the row": (
        {"remove": 409},
        "그사이 바뀐 것이 있어 삭제하지 않았습니다",
        "It changed meanwhile, so nothing was removed",
    ),
    "lost, still there": (
        {"remove": 503},
        "아직 삭제되지 않았습니다",
        "It has not been removed yet",
    ),
    "lost, connected again": (
        {"remove": 503, "devices": [_worker(connected_at=RECONNECTED)]},
        "지금 연결은 삭제되지 않았습니다",
        "that one was not removed",
    ),
    "lost, no list": (
        {"remove": 503, "list": 500},
        "삭제됐는지 알 수 없습니다",
        "Whether it was removed is not known",
    ),
}
#: 닫힌 다이얼로그의 단추를 누르라거나 그 다이얼로그가 목록을 읽는 중이라는 말
ONLY_IN_THE_DIALOG = r"다시 눌러|읽는 중|다시 읽습니다|계속 읽습니다|press again|Reading"


@needs_chrome
@pytest.mark.parametrize("lang", ["ko", "en"])
def test_closing_while_the_removal_is_sent_says_the_result_in_words_for_a_closed_dialog(
    srv, tmp_path, lang
):
    """ko 는 닫은 바로 그때 답이 온다. `close` 이벤트는 아직 나지 않았다. en 은 닫고 나서 온다."""
    with Chrome(tmp_path / f"chrome-dv-toast-{lang}", window="1200,900") as c:
        _open(c, srv, [_BUSY], lang=lang, hold=True, code="device_changed")
        _rows(c, 1)
        for name, (patch, ko, en) in AFTER_CLOSING.items():
            _fake(c, devices=[_BUSY], list="ok", remove="ok")
            _tick(c)
            _js_wait(c, f"{REMOVE_BUTTONS} === 1")
            c.eval("document.getElementById('toast').hidden = true")
            _ask(c)
            _confirm(c)
            _fake(c, **patch)
            close = _q("#device-dialog [data-device-cancel]", ".click()")
            if lang == "ko":
                c.eval(f"(() => {{ {close}; window.rcmRelease(); return true; }})()")
            else:
                c.eval(close)
                _settle(c)
                assert c.eval(TOAST) == "", name
                c.eval("window.rcmRelease()")
            _js_wait(c, f"{TOAST} !== ''")
            said = c.eval(TOAST)
            assert said.startswith("build-01 · "), (name, said)
            assert (ko if lang == "ko" else en) in said, (name, said)
            assert not re.search(ONLY_IN_THE_DIALOG, said), (name, said)
            assert c.eval(OPEN) is False, name
            _settle(c)
        assert len(_removals(c)) == len(AFTER_CLOSING)
        assert c.page_errors() == []


@needs_chrome
def test_the_focus_goes_to_the_section_title_when_its_row_leaves_the_list(srv, tmp_path):
    running = _worker("build-02", state="busy", jobs=[_job(812)])
    with Chrome(tmp_path / "chrome-dv-focus", window="1200,900") as c:
        _open(c, srv, [_worker(), running])
        _rows(c, 2)
        # 줄이 사라진다
        c.eval(_q('#nearby [data-device-remove="build-01"]', ".focus()"))
        _fake(c, devices=[running])
        _tick(c)
        _rows(c, 1)
        assert c.eval("document.activeElement.id") == "devices-title"
        # 줄은 있는데 단추가 사라진다. 다른 관리자가 지우기 시작했다
        c.eval(_q('#nearby [data-device-remove="build-02"]', ".focus()"))
        _fake(c, devices=[{**running, "state": "removing", "removing": {"by": "a", "at": _ago(1)}}])
        _tick(c)
        _js_wait(c, f"{REMOVE_BUTTONS} === 0")
        assert c.eval("document.activeElement.id") == "devices-title"
        assert c.page_errors() == []


@needs_chrome
def test_a_401_for_the_list_under_the_open_dialog_closes_it_and_sends_nothing(srv, tmp_path):
    with Chrome(tmp_path / "chrome-dv-401", window="1200,900") as c:
        _open(c, srv, [_worker()])
        _rows(c, 1)
        _ask(c)
        _fake(c, list=401)
        _tick(c)
        _js_wait(c, _q("#nearby [data-nearby-admin-only]") + " !== null")
        _js_wait(c, f"!{OPEN}")
        assert c.eval(ROWS) == 0 and c.eval(REMOVE_BUTTONS) == 0
        before = _lists(c)
        c.eval("window.rcmTick(5000)")
        c.eval(_q("#device-dialog form", ".requestSubmit()"))
        _settle(c)
        assert _lists(c) == before
        assert _removals(c) == []
        assert c.page_errors() == []


@needs_chrome
def test_a_machine_that_comes_back_connected_again_is_asked_about_as_the_new_one(srv, tmp_path):
    """「이미 목록에 없습니다」 뒤에 같은 이름이 다른 `connected_at` 으로 돌아온다."""
    back = _worker(state="busy", jobs=[_job(820)], connected_at=RECONNECTED, paired_host="build-02")
    with Chrome(tmp_path / "chrome-dv-back", window="1200,900") as c:
        _open(c, srv, [_worker(state="busy", jobs=[_job(812)])])
        _rows(c, 1)
        _ask(c)
        _fake(c, devices=[])
        _tick(c)
        _js_wait(c, f"{STATUS}.includes('이미 목록에 없습니다')")
        # 돌아온 줄이 모자라면 아직 묻지 않는다
        _fake(c, devices=[{**back, "holds": None}])
        _tick(c)
        _rows(c, 1)
        assert c.eval(GO + ".disabled") is True, c.eval(DLG_TEXT)
        _fake(c, devices=[back])
        _tick(c)
        _js_wait(c, f"{DLG_TEXT}.includes('그사이 이 이름으로 다시 연결됐습니다')")
        again = c.eval(CHANGED + ".innerText")
        assert re.search(r"\d{2}:20:30\b", again) and "build-02" in again, again
        assert "취소됐을 수" not in again, again  # 요청을 보내지 않았다
        assert "#820" in c.eval(DLG_TEXT) and "#812" not in c.eval(DLG_TEXT)
        assert c.eval(GO + ".disabled") is False
        assert _removals(c) == []
        _confirm(c)
        _js_wait(c, f"!{OPEN}")
        assert _removals(c) == [{"name": "build-01", "connected_at": RECONNECTED, "jobs": [820]}]
        assert c.page_errors() == []


@needs_chrome
def test_a_machine_that_comes_back_unchanged_is_asked_about_as_before(srv, tmp_path):
    dev = _worker(state="busy", jobs=[_job(812)])
    with Chrome(tmp_path / "chrome-dv-same", window="1200,900") as c:
        _open(c, srv, [dev])
        _rows(c, 1)
        _ask(c)
        _fake(c, devices=[])
        _tick(c)
        _js_wait(c, f"{STATUS}.includes('이미 목록에 없습니다')")
        _fake(c, devices=[dev])
        _tick(c)
        _js_wait(c, GO + ".disabled === false")
        assert c.eval(CHANGED + ".hidden") is True
        assert c.eval(STATUS) == "" and "#812" in c.eval(DLG_TEXT)
        _confirm(c)
        _js_wait(c, f"!{OPEN}")
        assert _removals(c) == [{"name": "build-01", "connected_at": CONNECTED, "jobs": [812]}]
        assert c.page_errors() == []


@needs_chrome
def test_a_row_that_lacks_a_key_is_not_called_an_unread_list(srv, tmp_path):
    with Chrome(tmp_path / "chrome-dv-partial", window="1200,900") as c:
        _open(c, srv, [_worker(holds=None)])
        _rows(c, 1)
        _press(c)
        _js_wait(c, f"!/^$|읽는 중/.test({STATUS})")
        assert "이 기기의 정보를 다 받지 못했습니다" in c.eval(STATUS)
        assert "목록을 읽지 못했습니다" not in c.eval(DLG_TEXT)
        assert c.eval(GO + ".disabled") is True
        # 다음 읽기에 줄이 다 오면 그때 묻는다
        _fake(c, devices=[_worker()])
        _tick(c)
        _js_wait(c, GO + ".disabled === false")
        assert c.eval(STATUS) == "" and c.eval(CHANGED + ".hidden") is True
        assert c.page_errors() == []


@needs_chrome
@pytest.mark.parametrize("how", ["list", "other-tab"])
def test_a_lost_answer_after_the_admin_token_is_gone_still_says_it_does_not_know(
    srv, tmp_path, how
):
    """답을 잃었는데 토큰이 관리자 것이 아니게 돼 목록도 다시 읽을 수 없다."""
    with Chrome(tmp_path / f"chrome-dv-lost-{how}", window="1200,900") as c:
        _open(c, srv, [_worker()], hold=True)
        _rows(c, 1)
        _ask(c)
        _confirm(c)
        _js_wait(c, "typeof window.rcmRelease === 'function'")
        if how == "list":
            _fake(c, remove=503, list=401)
        else:
            _fake(c, remove=503)
            tok = json.dumps(srv.tokens["alice"])
            c.eval(
                f"(() => {{ localStorage.setItem('rcm.token', {tok});"
                " window.dispatchEvent(new StorageEvent('storage',"
                f" {{ key: 'rcm.token', newValue: {tok} }})); return true; }})()"
            )
            _js_wait(c, f"!{OPEN}")
        c.eval("window.rcmRelease()")
        _js_wait(c, _q("#nearby [data-nearby-admin-only]") + " !== null")
        _js_wait(c, f"{TOAST}.includes('삭제됐는지 알 수 없습니다')")
        assert c.eval(TOAST).startswith("build-01 · ")
        assert c.eval(OPEN) is False
        assert len(_removals(c)) == 1
        assert c.page_errors() == []


@needs_chrome
def test_twelve_machines_with_long_names_stay_inside_390_px(srv, tmp_path):
    names = [f"{i:02d}" + "W" * 62 for i in range(12)]
    devs = [
        _worker(n, state="busy", pool="P" * 64, bound_pool="V" * 64, jobs=[_job(812 + i)])
        for i, n in enumerate(names)
    ]
    with Chrome(tmp_path / "chrome-dv-12", window="900,844") as c:
        c.viewport(390, 844, mobile=True)
        _open(c, srv, devs)
        _rows(c, 12)
        assert c.eval("window.innerWidth") == 390
        assert c.eval("document.documentElement.scrollWidth") <= 390
        out = c.eval(
            "[...document.querySelectorAll('#nearby [data-device], #nearby [data-device] .nb-name,"
            " #nearby [data-device] .nb-chip, #nearby [data-device] .nb-fact,"
            " #nearby [data-device-remove]')].filter((el) => {"
            " const r = el.getBoundingClientRect();"
            " return !r.width || r.left < 0 || r.right > 390; }).map((el) => el.outerHTML)"
        )
        assert out == []
        # 마지막 줄의 단추로도 열린다. 다이얼로그는 화면 안에 있고 닫으면 그 줄로 돌아온다
        _ask(c, names[-1])
        box = c.eval(
            "((r) => [r.left, r.right, r.top, r.bottom])" + f"({DLG}.getBoundingClientRect())"
        )
        assert 0 <= box[0] and box[1] <= 390 and 0 <= box[2] and box[3] <= 844, box
        _escape(c)
        _js_wait(c, f"!{OPEN}")
        _js_wait(c, f"document.activeElement.getAttribute('data-device-remove') === '{names[-1]}'")
        assert c.page_errors() == []


#: 열린 다이얼로그에서 확인한 뒤 다시 연결된 것을 알았다: 이름 → (서버에서 바뀐 것, 앞 연결의 작업을
#: 말하는가). 서버가 409 로 거절했을 때만 말한다
CONNECTED_AGAIN: dict[str, tuple[dict[str, Any], bool]] = {
    "409": ({}, True),
    "409 without the row": ({"remove": 409}, True),
    "lost": ({"remove": 503}, False),
}


@needs_chrome
@pytest.mark.parametrize("lang", ["ko", "en"])
def test_a_409_for_a_machine_connected_again_says_the_earlier_jobs_may_be_cancelled(
    srv, tmp_path, lang
):
    ko = lang == "ko"
    again = "다시 연결됐습니다" if ko else "connected again under this name"
    jobs = (
        "지금 연결은 삭제되지 않았고 앞 연결의 작업은 이미 취소됐을 수 있습니다"
        if ko
        else "The jobs of the earlier connection may already be cancelled"
    )
    new = _worker(connected_at=RECONNECTED, paired_host="build-02")
    with Chrome(tmp_path / f"chrome-dv-again-{lang}", window="1200,900") as c:
        _open(c, srv, [_BUSY], lang=lang, code="device_changed")
        _rows(c, 1)
        for name, (patch, says) in CONNECTED_AGAIN.items():
            _fake(c, devices=[_BUSY], remove="ok")
            _tick(c)
            _ask(c)
            _fake(c, devices=[new], **patch)
            _confirm(c)
            _js_wait(c, f"!{CHANGED}.hidden")
            said = c.eval(CHANGED + ".innerText")
            assert again in said, (name, said)
            assert (jobs in said) is says, (name, said)
            # 새 연결의 때와 기기 이름은 어느 경우에나 있다
            assert re.search(r"\d{2}:20:30\b", said) and "build-02" in said, (name, said)
            assert c.eval(GO + ".disabled") is False, name
            _escape(c)
            _js_wait(c, f"!{OPEN}")
        # 작업만 늘어 거절됐으면 취소된 것이 없다
        _fake(c, devices=[_BUSY], remove="ok")
        _tick(c)
        _ask(c)
        _fake(c, devices=[_worker(state="busy", jobs=[_job(812), _job(820)])])
        _confirm(c)
        _js_wait(c, f"!{CHANGED}.hidden")
        said = c.eval(CHANGED + ".innerText")
        assert again not in said and jobs not in said, said
        assert c.page_errors() == []


def _later(c: Chrome, ms: int) -> None:
    """페이지의 시계를 앞으로 민다."""
    c.eval(
        "(() => { const was = Date.now.bind(Date);"
        f" Date.now = () => was() + {ms}; return true; }})()"
    )


@needs_chrome
@pytest.mark.parametrize(("turn", "lang"), [("read", "ko"), ("failed", "en"), ("rest", "ko")])
def test_a_dialog_drawn_over_a_minute_ago_says_when_it_was_read_and_still_sends_that_row(
    srv, tmp_path, turn, lang
):
    """노트북이 잠들었다 깼다. 물은 줄은 그대로 두고(DV121) 언제 읽은 것인지 적는다. 5초 차례에
    목록을 읽었든, 읽지 못했든, 쉬었든 같다."""
    said = (
        r"^이 내용은 (?:\w+ \d+ · )?(\d\d):(\d\d):(\d\d) 에 읽은 것입니다\. "
        r"닫고 다시 열면 지금 상태를 보여"
        if lang == "ko"
        else r"^This was read at (?:\w+ \d+ · )?(\d\d):(\d\d):(\d\d)\. "
        r"Close it and open it again to see"
    )
    # 90초 뒤가 자정을 넘으면 읽은 날짜가 앞에 붙는다(rcm-ci 4950 이 23:59 에 돌았다)
    with Chrome(tmp_path / f"chrome-dv-old-{turn}", window="1200,900") as c:
        _open(c, srv, [_BUSY], lang=lang)
        _rows(c, 1)
        t0 = c.eval("Date.now()")
        _ask(c)
        t1 = c.eval("Date.now()")
        _tick(c)
        assert c.eval(STATUS) == ""
        _later(c, 90_000)
        _fake(c, devices=[_worker(state="down")], list=500 if turn == "failed" else "ok")
        if turn == "rest":
            c.eval("Object.defineProperty(document, 'hidden', { get: () => true }) && true")
        before = _lists(c)
        _tick(c)
        assert _lists(c) == before + (turn != "rest")
        m = re.search(said, c.eval(STATUS))
        assert m, c.eval(STATUS)
        # 적은 때는 지금(90초 뒤)이 아니라 그 줄을 읽은 때다. 시간대마다 시와 분이 달라 초만 본다
        assert (int(m[3]) - int(t0 / 1000) + 2) % 60 <= (t1 - t0) / 1000 + 4, (m[0], t0, t1)
        # 묻는 것과 보내는 것은 그대로다
        assert "#812" in c.eval(DLG_TEXT)
        assert c.eval(GO + ".disabled") is False
        _fake(c, devices=[_worker(connected_at=RECONNECTED)], list="ok")
        _confirm(c)
        _js_wait(c, f"!{CHANGED}.hidden")
        assert _removals(c) == [{"name": "build-01", "connected_at": CONNECTED, "jobs": [812]}]
        assert c.eval(STATUS) == ""  # 방금 온 줄로 다시 묻는다
        assert c.page_errors() == []


@needs_chrome
def test_a_toast_with_a_64_character_name_stays_inside_its_box_at_390_px(srv, tmp_path):
    long = "W" * 64
    with Chrome(tmp_path / "chrome-dv-toast-390", window="900,844") as c:
        c.viewport(390, 844, mobile=True)
        _open(c, srv, [_client(long)])
        _rows(c, 1)
        _ask(c, long)
        _confirm(c)
        _js_wait(c, f"{TOAST} !== ''")
        assert c.eval(TOAST).startswith(long + " · ")
        box = c.eval(
            "((t) => { const r = t.getBoundingClientRect();"
            " return { left: r.left, right: r.right, over: t.scrollWidth - t.clientWidth }; })"
            "(document.getElementById('toast'))"
        )
        assert c.eval("window.innerWidth") == 390
        assert box["left"] >= 0 and box["right"] <= 390 and box["over"] <= 0, box
        assert c.page_errors() == []


@needs_chrome
def test_the_removing_toast_follows_the_machine_out_of_the_list(srv, tmp_path):
    removing = "build-01 · 이 기기는 삭제 중입니다. 끝나면 목록에서 빠집니다."

    def start(c: Chrome) -> None:
        c.eval("window.rcmTick(4000)")  # 앞 토스트를 거둔다
        _fake(c, devices=[_BUSY, _client()])
        _tick(c)
        _rows(c, 2)
        _ask(c)
        _confirm(c)
        _js_wait(c, f"{TOAST} === {json.dumps(removing)}")

    with Chrome(tmp_path / "chrome-dv-toast-gone", window="1200,900") as c:
        _open(c, srv, [_BUSY, _client()])
        _rows(c, 2)
        # 줄이 아직 있거나 목록을 읽지 못한 동안은 그대로다
        start(c)
        _tick(c)
        assert c.eval(TOAST) == removing
        _fake(c, list=500)
        _tick(c)
        assert c.eval(TOAST) == removing
        _fake(c, devices=[_client()], list="ok")
        _tick(c)
        assert c.eval(TOAST) == "build-01 · 이 기기는 지워졌습니다."
        # 그사이 다른 화면의 토스트가 그 자리에 떴으면 건드리지 않는다. toast() 처럼 글만 바꾼다
        start(c)
        c.eval("(document.getElementById('toast').textContent = '다른 화면의 말') && true")
        _fake(c, devices=[_client()])
        _tick(c)
        _rows(c, 1)
        assert c.eval(TOAST) == "다른 화면의 말"
        # 다른 기기의 토스트로 바뀌었을 때도 같다
        start(c)
        _ask(c, "mbp")
        _confirm(c)
        _js_wait(c, f"{TOAST}.startsWith('mbp')")
        other = c.eval(TOAST)
        _fake(c, devices=[])
        _tick(c)
        _rows(c, 0)
        assert c.eval(TOAST) == other
        # 이미 거둔 토스트를 다시 띄우지 않는다
        start(c)
        c.eval("window.rcmTick(4000)")
        assert c.eval(TOAST) == ""
        _fake(c, devices=[_client()])
        _tick(c)
        _rows(c, 1)
        assert c.eval(TOAST) == ""
        assert c.page_errors() == []
