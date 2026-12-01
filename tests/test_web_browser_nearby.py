"""근처 기기 탭(M5w PR4) — 순수 함수는 node 로, 화면은 진짜 Chrome(CDP)으로 본다.

명세는 `docs/m5w-workplan.md` §4.6 · §4.7 이다(이 라운드의 정본은 핸드오프 폴더의 사본). 서버
라우트(`GET /pair/nearby` · `POST /pair/nearby/search` · `POST /pair` 의 `knock_id` · `code`)는
PR3 이 따로 만들므로, 화면 시험은 app.js 의 서버 호출 층 `window.rcmNearbyApi` 를 페이지
스크립트보다 먼저 심어 명세가 얼린 꼴의 문서를 준다(F43, `rcmStoreApi` 와 같은 방법). 서버는
시험이 띄운 임시 서버(`test_server.Server`, 127.0.0.1 · 임의 포트 · 임시 data_dir)이고 운영
8787 에는 붙지 않는다.

앞쪽 시험(LF13 · LF19 · LF38 · LF41 · LF51 · LF77 · LF106 · LF121)은 node 로 app.js 의 순수
함수를 직접 부른다. `tests/web/nearby.test.js` 가 같은 함수를 더 넓게 잠그고, 여기서는 행마다
명세의 「확인할 결과」 하나씩을 파이썬 쪽에서 다시 단언한다(scenario_trace 는 파이썬 시험만 읽는다).
node 가 없으면 그 시험만 skip 이다.

뒤쪽 시험(LF5 · LF11 · LF29 · LF30 · LF35 · LF49 · LF52)은 Chrome 이 없으면 skip, `RCM_CHROME`
이 있는데 못 찾으면 실패다(`test_web_browser` 의 규칙). 진짜 서버 라우트로 다시 보는 일은 PR3
머지 뒤 P4 실기가 한다.
"""

from __future__ import annotations

import json
import re
import shutil
import subprocess
import time
from datetime import UTC, datetime, timedelta
from pathlib import Path
from typing import Any

import pytest

from test_server import Server
from test_web_browser import CHROME, CHROME_REQUIRED, Chrome

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "src" / "remote_ci_monitor" / "web" / "app.js"
KNOCK = "0123456789abcdef0123456789abcdef"
DASH = "—"

needs_chrome = pytest.mark.skipif(
    CHROME is None and not CHROME_REQUIRED, reason="no Chrome binary found (set RCM_CHROME)"
)


# ── node 로 순수 함수 부르기 ──────────────────────────────────────────────────

#: app.js 를 require 하고 사례마다 결과(또는 던진 글)를 JSON 으로 돌려준다. `rcm.nearby` 가 없으면
#: 사례가 TypeError 를 남기고, 시험은 그 글을 보며 단언에서 빨개진다.
_NODE_DRIVER = r"""
globalThis.window = globalThis;
const rcm = require(process.argv[1]);
const cases = JSON.parse(process.argv[2]);
const NOW = Date.UTC(2026, 8, 4, 0, 52, 12);
const TZ = "Asia/Seoul";
const out = {};
for (const [key, fn, args] of cases) {
  try {
    const target = fn === "navModel" ? rcm.navModel : rcm.nearby[fn];
    const a = args.map((x) => (x === "@NOW" ? NOW : x === "@TZ" ? TZ : x));
    out[key] = { value: target.apply(null, a) };
  } catch (e) {
    out[key] = { error: String(e && e.message ? e.message : e) };
  }
}
process.stdout.write(JSON.stringify(out));
"""

#: helpers.js 의 NOW — Asia/Seoul 로 2026-09-04 09:52:12
NOW = datetime(2026, 9, 4, 0, 52, 12, tzinfo=UTC)


def _iso(sec: int) -> str:
    """NOW 에서 sec 초 뒤(음수면 앞)의 ISO."""
    return (NOW + timedelta(seconds=sec)).strftime("%Y-%m-%dT%H:%M:%SZ")


def _dev(**patch: Any) -> dict[str, Any]:
    d: dict[str, Any] = {
        "id": KNOCK,
        "short": "012345",
        "name": "mbp-kim",
        "os": "macOS 15.2",
        "version": "0.15.0",
        "role": "worker",
        "addrs": ["192.0.2.20"],
        "via": ["mdns", "direct"],
        "first_seen": _iso(-300),
        "last_seen": _iso(-2),
        "stale": False,
        "name_taken": False,
        "changed_since_first": [],
        "window": None,
    }
    d.update(patch)
    return d


def _doc(**patch: Any) -> dict[str, Any]:
    d: dict[str, Any] = {
        "v": 1,
        "advertise": {"on": True, "name": "macmini", "error": None},
        "search": {
            "running": False,
            "started_at": _iso(-10),
            "finished_at": _iso(-7),
            "ok": True,
            "error": None,
            "hint": None,
            "found": 0,
        },
        "devices": [],
        "devices_truncated": 0,
        "viewers": {"recorded": True, "since": _iso(-3600), "rows": [], "evicted": 0},
    }
    d.update(patch)
    return d


def node_eval(cases: list[tuple[str, str, list[Any]]]) -> dict[str, Any]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed — the web half runs in tests/web (node --test)")
    out = subprocess.run(
        [node, "-e", _NODE_DRIVER, str(APP), json.dumps(cases)],
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    return json.loads(out.stdout)


def value(results: dict[str, Any], key: str) -> Any:
    got = results[key]
    assert "error" not in got, f"{key}: {got['error']}"
    return got["value"]


URL = "http://192.0.2.10:8787"
FAILED_SEARCH = {
    "running": False,
    "started_at": _iso(-10),
    "finished_at": _iso(-7),
    "ok": False,
    "error": "EHOSTUNREACH",
    "hint": "allow Local Network for rcm",
    "found": None,
}


def test_lf13_a_failed_search_is_the_failure_sentence_not_zero_machines():
    ok_empty = _doc()
    failed = _doc(search=FAILED_SEARCH)
    r = node_eval(
        [
            ("ok_en", "searchLine", [ok_empty, "en", "@TZ", "@NOW"]),
            ("ok_ko", "searchLine", [ok_empty, "ko", "@TZ", "@NOW"]),
            ("bad_en", "searchLine", [failed, "en", "@TZ", "@NOW"]),
            ("bad_ko", "searchLine", [failed, "ko", "@TZ", "@NOW"]),
            ("empty_en", "emptyHints", [ok_empty, "en", URL]),
        ]
    )
    ok_en, ok_ko = value(r, "ok_en"), value(r, "ok_ko")
    assert ok_en["state"] == "done" and ok_en["text"].startswith("0 machines"), ok_en
    assert ok_ko["text"].startswith("0대"), ok_ko
    # 성공 + 빈 목록에는 이유 힌트(꼬리말)가 붙는다
    assert any("--knock" in s for s in value(r, "empty_en"))
    for key, head in (
        ("bad_en", "Search failed: EHOSTUNREACH"),
        ("bad_ko", "검색 실패: EHOSTUNREACH"),
    ):
        line = value(r, key)
        assert line["state"] == "failed", line
        assert line["text"].startswith(head), line
        assert line["hint"] == "allow Local Network for rcm", line
        assert not re.search(r"\b0\b|0대|machines?\b", line["text"]), line


def test_lf19_the_empty_list_footer_names_wsl2_nat_and_the_server_flag_in_both_languages():
    r = node_eval(
        [
            ("en", "emptyHints", [_doc(), "en", URL]),
            ("ko", "emptyHints", [_doc(), "ko", URL]),
        ]
    )
    want = f"rcm setup --role <worker|client> --knock --server {URL}"
    for lang, words in (
        ("en", ("WSL2", "NAT", "multicast")),
        ("ko", ("WSL2", "NAT", "멀티캐스트")),
    ):
        text = "\n".join(value(r, lang))
        for w in words:
            assert w in text, (lang, w, text)
        assert want in text, (lang, text)


def test_lf38_the_plain_text_warning_follows_the_address_of_the_page():
    urls = {
        "lan": "http://192.0.2.10:8787",
        "loop": "http://127.0.0.1:8790",
        "ts": "http://100.64.0.5:8787",
        "tls": "https://192.0.2.10:8787",
    }
    r = node_eval([(k, "plainWarning", [u]) for k, u in urls.items()])
    assert value(r, "lan") is True
    assert value(r, "loop") is False
    assert value(r, "ts") is False
    assert value(r, "tls") is False


def test_lf41_null_os_version_and_role_are_a_dash_and_nothing_says_undefined():
    row = _dev(os=None, version=None, role=None)
    r = node_eval(
        [
            ("en", "rowModel", [row, "en", "@TZ", "@NOW"]),
            ("ko", "rowModel", [row, "ko", "@TZ", "@NOW"]),
        ]
    )
    for lang in ("en", "ko"):
        m = value(r, lang)
        facts = {f["key"]: f["value"] for f in m["facts"]}
        assert facts["os"] == DASH and facts["version"] == DASH and facts["role"] == DASH, facts
        # 그리는 글만 — 모형의 플래그 칸(없으면 null)은 화면 글이 아니다
        parts = [m["name"], m["title"], m["short"], m["changed"] or "", m["nameTaken"] or ""]
        parts += [f"{f['label']} {f['value']}" for f in m["facts"]]
        text = "\n".join(parts)
        assert not re.search(r"undefined|null|NaN", text), text


def test_lf51_nav_model_shows_the_nearby_link_to_an_admin_without_repos_or_shelf():
    ctx = {"status": {"server": {}}, "repos": [], "view": "queue", "lang": "en"}
    r = node_eval(
        [
            ("admin", "navModel", [{**ctx, "admin": True}]),
            ("plain", "navModel", [{**ctx, "admin": False}]),
        ]
    )
    admin = value(r, "admin")
    assert admin["hidden"] is False
    nb = [link for link in admin["links"] if link["key"] == "nearby"]
    assert nb and nb[0]["href"] == "#/nearby", admin
    assert value(r, "plain") == {"hidden": True, "links": []}


def test_lf77_advertising_off_is_not_recorded_rather_than_zero_and_the_footer_says_server():
    off = _doc(
        advertise={"on": False, "name": None, "error": None},
        viewers={"recorded": False, "since": _iso(-3600), "rows": [], "evicted": 0},
    )
    r = node_eval(
        [
            ("v_en", "viewersModel", [off["viewers"], "en", "@TZ", "@NOW"]),
            ("v_ko", "viewersModel", [off["viewers"], "ko", "@TZ", "@NOW"]),
            ("f_en", "emptyHints", [off, "en", URL]),
        ]
    )
    v_en, v_ko = value(r, "v_en"), value(r, "v_ko")
    assert v_en["recorded"] is False and v_en["rows"] == []
    assert v_en["lines"][0].startswith("Not recorded"), v_en
    assert "기록하지 않는" in v_ko["lines"][0], v_ko
    for v in (v_en, v_ko):
        assert not re.search(r"\b0\b", " ".join(v["lines"])), v
    footer = value(r, "f_en")
    assert "not advertising" in footer[0] and f"--server {URL}" in footer[0], footer


def test_lf106_an_unasked_window_on_a_server_not_advertising_says_server_not_thirty_seconds():
    win = {"id": "a1b2c3d4e5f60718", "kind": "worker", "state": "open", "reason": None}
    win["expires_at"] = _iso(600)
    mdns_only = _dev(via=["mdns"])
    r = node_eval(
        [
            ("off", "windowLine", [win, mdns_only, False, "en", "@TZ", "@NOW", URL]),
            ("off_ko", "windowLine", [win, mdns_only, False, "ko", "@TZ", "@NOW", URL]),
            ("on", "windowLine", [win, mdns_only, True, "en", "@TZ", "@NOW", URL]),
        ]
    )
    for key in ("off", "off_ko"):
        hint = value(r, key)["hint"]
        assert f"--server {URL}" in hint, hint
        assert "30" not in hint, hint
    assert "not advertising" in value(r, "off")["hint"]
    assert value(r, "on")["hint"] == "The machine has not asked this server yet (up to 30 s)"


def test_lf121_a_changed_row_has_the_badge_and_the_dialog_warning_an_unchanged_one_neither():
    changed = _dev(changed_since_first=["name", "addr"], via=["direct"])
    plain = _dev()
    r = node_eval(
        [
            ("row", "rowModel", [changed, "ko", "@TZ", "@NOW"]),
            ("plain", "rowModel", [plain, "ko", "@TZ", "@NOW"]),
            ("warn", "changedWarning", [changed, "ko", "@TZ", "@NOW"]),
            ("nowarn", "changedWarning", [plain, "ko", "@TZ", "@NOW"]),
        ]
    )
    row = value(r, "row")
    assert row["changed"] and "처음 신청 뒤 바뀜" in row["changed"], row
    assert "이름" in row["changed"] and "주소" in row["changed"], row
    facts = {f["key"]: f["value"] for f in row["facts"]}
    assert facts["first"] == "09:47", facts  # 처음 본 때
    warn = value(r, "warn")
    assert warn and "이름" in warn and "주소" in warn and "012345" in warn, warn
    assert value(r, "plain")["changed"] is None
    assert value(r, "nowarn") is None


# ── 진짜 Chrome ────────────────────────────────────────────────────────────────

#: `window.rcmNearbyApi` 스텁. 주소의 `nb=` 로 장면을 고른다: `hostile`(낯선 이름) · `many`(줄 여럿
#: + 바뀜 표지). 검색은 두 번의 목록 읽기 동안 `running` 이고 그 뒤 끝난다. 창은 201 뒤 첫 `GET
#: /pair` 에서 열림, 그다음 `used`. 기록은 `window.rcmNearbyCalls` — 코드는 남기지 않고 「맞는
#: 꼴로 왔는가」만 적는다(LF5 가 페이지의 모든 곳에서 코드를 찾는다).
NEARBY_STUB_JS = r"""
(() => {
  const scene = (/[?&]nb=([a-z]+)/.exec(location.search) || [])[1] || "one";
  const fresh = /[?&]fresh=1/.test(location.search);
  const iso = (s) => new Date(Date.now() + s * 1000).toISOString().replace(/\.\d{3}Z$/, "Z");
  const K = (c) => c.repeat(32);
  const row = (id, name, patch) => Object.assign({
    id: id, short: id.slice(0, 6), name: name, os: "macOS 15.2", version: "0.15.0",
    role: "worker", addrs: ["192.0.2.20"], via: ["mdns", "direct"],
    first_seen: iso(-300), last_seen: iso(-2), stale: false, name_taken: false,
    changed_since_first: [], window: null }, patch || {});
  const hostile = '<img src=x onerror="window.__pwned=1">\u001b[31m\nline2‮evil'
    + "W".repeat(5000);
  let devices = [row(K("a"), "mbp-kim")];
  if (scene === "hostile") {
    devices = [row(K("b"), hostile, { os: "<script>window.__pwned=2</script>", role: "client" })];
  }
  if (scene === "none") devices = [];
  if (scene === "mdns") devices = [row(K("a"), "mbp-kim", { via: ["mdns"] })];
  if (scene === "many") {
    devices = [
      row(K("a"), "mbp-kim-with-a-rather-long-host-name-for-a-phone",
        { changed_since_first: ["name", "addr"] }),
      row(K("c"), "linux-build",
        { os: null, version: null, role: null, via: ["mdns"], name_taken: true }),
      row(K("d"), "wsl-box",
        { stale: true, addrs: ["192.0.2.31", "192.0.2.32", "192.0.2.33", "192.0.2.34"] }),
    ];
  }
  // 그 밖의 손잡이: adv=off(광고 꺼짐 · 조회자 기록 안 함) · search=failed(실패한 검색) ·
  // running=1(열 때 이미 검색 중) · trunc=N(`devices_truncated`) · open=409|503(보내기 거절) ·
  // win=gone|fail|expired|closed|open(`GET /pair` 가 창을 빼먹음 · 읽기 실패 · 이미 지난
  // 만료 · 닫힘 · 계속 열림)
  const arg = (k) => (new RegExp("[?&]" + k + "=([a-z0-9]+)").exec(location.search) || [])[1] || "";
  const advOff = arg("adv") === "off";
  const failedSearch = arg("search") === "failed";
  const trunc = parseInt(arg("trunc") || "0", 10);
  const openFail = arg("open");
  const winScene = arg("win");
  const calls = window.rcmNearbyCalls = [];
  // 부른 시각(페이지 시계) — 간격을 본다. 코드 칸이 보내는 동안 비었는지 — 코드 자체는 적지 않는다
  const times = window.rcmNearbyTimes = [];
  const codeField = window.rcmNearbyCodeField = [];
  const runningAtLoad = arg("running") === "1";
  let searchLeft = runningAtLoad ? 2 : 0, searched = failedSearch || runningAtLoad;
  let win = null, winPolls = 0;
  const search = () => {
    if (searchLeft > 0) {
      return { running: true, started_at: iso(-1), finished_at: null, ok: null, error: null,
        hint: null, found: null };
    }
    if (!searched) return null;
    if (failedSearch) {
      return { running: false, started_at: iso(-3), finished_at: iso(0), ok: false,
        error: "EHOSTUNREACH", hint: "allow Local Network for rcm", found: null };
    }
    return { running: false, started_at: iso(-3), finished_at: iso(0), ok: true, error: null,
      hint: null, found: devices.length };
  };
  const doc = () => ({
    v: 1, advertise: { on: !advOff, name: advOff ? null : "macmini", error: null },
    search: search(),
    devices: searched || !fresh ? devices : [], devices_truncated: trunc,
    viewers: advOff ? { recorded: false, since: iso(-3600), evicted: 0, rows: [] }
      : { recorded: true, since: iso(-3600), evicted: 0,
        rows: [{ addr: "192.0.2.50", count: 2, first_seen: iso(-600), last_seen: iso(-60) }] } });
  const res = (status, body) => Promise.resolve(
    { ok: status >= 200 && status < 300, status: status, body: body });
  window.rcmNearbyApi = {
    nearby: () => {
      calls.push(["nearby"]);
      times.push(["nearby", performance.now()]);
      const d = doc();
      if (searchLeft > 0) searchLeft -= 1;
      return res(200, d);
    },
    search: () => {
      calls.push(["search"]);
      times.push(["search", performance.now()]);
      searched = true;
      searchLeft = 2;
      return res(202, { v: 1, search: search() });
    },
    open: (body) => {
      calls.push(["open", body.kind, body.knock_id, body.code === "KMNPQRS2TV",
        Object.keys(body).sort().join(",")]);
      codeField.push(document.getElementById("nearby-code").value === "");
      if (openFail === "409") {
        return new Promise((done) => setTimeout(() => done({ ok: false, status: 409,
          body: { error: "device_gone: the machine left the list" } }), 300));
      }
      if (openFail === "503") {
        return new Promise((done) => setTimeout(
          () => done({ ok: false, status: 503, body: null }), 300));
      }
      win = { id: "a1b2c3d4e5f60718", kind: body.kind, pool: body.pool || null,
        name: body.name || null, opened_by: "macmini-admin", opened_at: iso(0),
        expires_at: iso(winScene === "expired" ? -5 : 600), closed_at: null, state: "open",
        reason: null, paired: null, knock_id: body.knock_id };
      const doc201 = { id: win.id, kind: win.kind, pool: win.pool, name: win.name,
        replace: false, code: null, knock_id: body.knock_id, urls: [],
        opened_at: win.opened_at, expires_at: win.expires_at, presets_count: 1, warnings: [] };
      return new Promise((done) => setTimeout(
        () => done({ ok: true, status: 201, body: doc201 }), 400));
    },
    windows: () => {
      calls.push(["windows"]);
      if (winScene === "gone") return res(200, { windows: [] });
      if (winScene === "fail") return res(503, { error: "server busy" });
      if (winScene === "expired" || winScene === "open") {
        return res(200, { windows: win ? [win] : [] });
      }
      if (win && winScene === "closed") {
        win.state = "closed"; win.reason = "expired"; win.closed_at = iso(0);
        return res(200, { windows: [win] });
      }
      if (win) {
        winPolls += 1;
        if (winPolls >= 2) {
          win.state = "used";
          win.paired = { name: win.name || "mbp-kim", at: iso(0) };
        }
      }
      return res(200, { windows: win ? [win] : [] });
    },
    cancel: (kind, id) => {
      calls.push(["cancel", kind, id]);
      if (win) { win.state = "closed"; win.reason = "cancelled"; }
      return res(200, { id: id, kind: kind, state: "closed", reason: "cancelled" });
    },
  };
})();
"""

CODE = "kmnpq-rs2tv"  # 자리표시자(ABCDE-FGHJK)와 다른 코드 — 찾을 때 헷갈리지 않게


def _js_wait(c: Chrome, js: str, timeout: float = 8.0) -> Any:
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        try:
            last = c.eval(js)
        except (AssertionError, RuntimeError):
            last = None
        if last:
            return last
        time.sleep(0.05)
    raise AssertionError(f"{js!r} never became truthy (last {last!r})")


def _q(selector: str, prop: str = "") -> str:
    return f"document.querySelector({json.dumps(selector)}){prop}"


def _open(
    c: Chrome,
    srv: Server,
    query: str,
    *,
    admin: bool = True,
    ready: str | None = None,
    host: str = "127.0.0.1",
) -> str:
    c.call("Page.addScriptToEvaluateOnNewDocument", {"source": NEARBY_STUB_JS})
    if admin:
        tok = json.dumps(srv.tokens["admin"])
        c.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": f"localStorage.setItem('rcm.token', {tok});"},
        )
    base = f"http://{host}:{srv.port}/?poll=1{query}"
    ready_js = ready or (_q("#nearby [data-nearby-search]") + " !== null")
    c.open(base + "#/nearby", ready_js=ready_js)
    return base


def _goto(c: Chrome, srv: Server, query: str, *, ready: str | None = None) -> str:
    """스텁 · 토큰 스크립트를 이미 심은 Chrome 으로 다른 장면을 연다(새 문서마다 다시 돈다)."""
    base = f"http://127.0.0.1:{srv.port}/?poll=1{query}"
    c.open(base + "#/nearby", ready_js=ready or (_q("#nearby [data-nearby-search]") + " !== null"))
    return base


class LanChrome(Chrome):
    """LAN 이름으로 연 페이지 — `rcm-lan.test` 를 시험 서버(127.0.0.1)로 돌린다. 페이지의 주소는
    루프백이 아니어서 평문 경고 판정이 진짜 배선으로 켜진다(LF38). 시험용 훅은 없다."""

    FLAGS = (*Chrome.FLAGS, "--host-resolver-rules=MAP rcm-lan.test 127.0.0.1")


def _page_wait(c: Chrome, ms: int) -> None:
    """페이지의 타이머로 ms 를 기다린다. 그 전에 걸린 `setInterval` 은 마감이 더 이르면 이
    타이머보다 먼저 돈다 — 벽시계 마감이 아니라 같은 시계 위의 순서다(부하에도 거짓 빨강이 없다)."""
    r = c.call(
        "Runtime.evaluate",
        {
            "expression": f"new Promise((done) => setTimeout(() => done(true), {int(ms)}))",
            "awaitPromise": True,
            "returnByValue": True,
        },
        timeout=60.0,
    )
    assert "exceptionDetails" not in r, r


def _code_nowhere(c: Chrome, when: str) -> None:
    """DOM · 입력값 · 주소 · 두 저장소 어디에도 코드가 없다(LF5)."""
    seen = c.eval(
        "(() => { const out = [document.documentElement.outerHTML, location.href];"
        " document.querySelectorAll('input, textarea, select')"
        ".forEach((i) => out.push(i.value));"
        " for (const s of [localStorage, sessionStorage])"
        " for (let k = 0; k < s.length; k++)"
        " { out.push(s.key(k)); out.push(s.getItem(s.key(k))); }"
        " return out.join('\\n'); })()"
    )
    flat = seen.upper().replace("-", "")
    assert "KMNPQRS2TV" not in flat, f"the code is still on the page {when}"


def _connect_with_code(c: Chrome, knock: str = "a" * 32) -> None:
    """그 줄의 「연결」 → 코드를 치고 → 보낸다."""
    c.eval(_q(f'#nearby [data-nearby-connect="{knock}"]', ".click()"))
    _js_wait(c, "document.getElementById('nearby-dialog').open")
    _type_code(c)
    c.eval(_q("#nearby-dialog [data-nearby-go]", ".click()"))


def _type_code(c: Chrome) -> None:
    c.eval(
        "(() => { const i = document.getElementById('nearby-code'); i.value = "
        + json.dumps(CODE)
        + "; i.dispatchEvent(new Event('input', { bubbles: true })); return true; })()"
    )


def _calls(c: Chrome) -> list[Any]:
    return json.loads(c.eval("JSON.stringify(window.rcmNearbyCalls || [])"))


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    yield s
    s.close()


@needs_chrome
def test_lf29_without_an_admin_token_the_tab_is_a_reason_and_no_call_then_the_token_adds_buttons(
    srv, tmp_path
):
    with Chrome(tmp_path / "chrome-nb-29", window="1200,900") as c:
        reason = _q("#nearby [data-nearby-admin-only]") + " !== null"
        base = _open(c, srv, "&lang=en", admin=False, ready=reason)
        assert c.eval("document.getElementById('nearby').hidden") is False
        assert c.eval("document.getElementById('queue').hidden") is True
        text = c.eval(_q("#nearby [data-nearby-admin-only]", ".textContent"))
        assert "admin token" in text, text
        assert c.eval(_q("#nearby [data-nearby-search]")) is None
        assert c.eval("document.querySelectorAll('#nearby [data-nearby-connect]').length") == 0
        assert _calls(c) == [], "no server call without an admin token"
        # 관리자 아닌 토큰도 같다 — nav 링크도 없다
        c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['alice'])})")
        c.open(base + "#/nearby", ready_js=reason)
        time.sleep(0.3)
        assert _calls(c) == []
        assert c.eval(_q('#view-nav a[data-nav="nearby"]')) is None
        # admin 토큰을 대화상자로 넣는다 → 단추가 생기고 목록을 받는다
        c.eval(_q("#nearby [data-nearby-token]", ".click()"))
        c.eval(
            "(() => { const i = document.getElementById('tok-input'); i.value = "
            + json.dumps(srv.tokens["admin"])
            + "; document.querySelector('#tok-dialog form').requestSubmit(); return true; })()"
        )
        _js_wait(c, _q("#nearby [data-nearby-search]") + " !== null")
        _js_wait(c, "document.querySelectorAll('#nearby [data-nearby-connect]').length === 1")
        assert ["nearby"] in _calls(c)
        assert c.eval(_q('#view-nav a[data-nav="nearby"]') + " !== null")
        assert c.page_errors() == []


@needs_chrome
def test_lf49_search_shows_searching_on_the_next_frame_and_draws_the_result_within_four_seconds(
    srv, tmp_path
):
    with Chrome(tmp_path / "chrome-nb-49", window="1200,900") as c:
        _open(c, srv, "&lang=en&fresh=1")
        _js_wait(c, _q("#nearby [data-nearby-empty]") + " !== null")
        c.eval(_q("#nearby [data-nearby-search]", ".click()"))
        c.frames(1)
        status = c.eval(_q("#nearby [data-nearby-status-line]", ".textContent"))
        assert "Searching" in status, status
        assert c.eval(_q("#nearby [data-nearby-search]", ".disabled")) is True
        # 4초 마감은 벽시계로 재지 않는다(부하 걸린 rcm-ci 에서 거짓 빨강). 순서로 본다:
        # 스텁의 검색은 목록 읽기 두 번 동안 running 이고, 페이지는 1초
        # (NEARBY_SEARCH_POLL_MS)마다 읽어 셋째 읽기에서 결과를 그린다. 서버의 3초 검색
        # + 1초 주기 = 4초. 진짜 서버의 4초는 P4 실기가 잰다.
        _js_wait(c, "document.querySelectorAll('#nearby [data-nearby-connect]').length === 1", 15)
        _js_wait(c, _q("#nearby [data-nearby-search]", ".disabled") + " === false")
        status = c.eval(_q("#nearby [data-nearby-status-line]", ".textContent"))
        assert "1 machine" in status, status
        calls = [x[0] for x in _calls(c)]
        assert calls.count("search") == 1, calls
        after = calls[calls.index("search") + 1 :]
        # 1초 주기 읽기 셋 + 5초 갱신 하나가 끼어들 수 있다
        assert 3 <= after.count("nearby") <= 4, f"reads to see the search end: {calls}"
        # 간격은 행동으로 본다(상수 단언 대신): 검색 뒤 첫 읽기는 1초 주기를 기다린 뒤다 — 페이지
        # 시계의 아래 한계라 부하에도 거짓 빨강이 없다(타이머는 일찍 돌지 않는다)
        times = json.loads(c.eval("JSON.stringify(window.rcmNearbyTimes)"))
        t_search = next(t for name, t in times if name == "search")
        reads = [t for name, t in times if name == "nearby" and t > t_search]
        assert reads[0] - t_search >= 900, (reads[0] - t_search, times)
        # 끝난 뒤에는 1초 주기가 멈춘다: 페이지 시계로 2.5초 동안 읽기는 많아야 5초 갱신 하나
        done_at = len(reads)
        _page_wait(c, 2500)
        times = json.loads(c.eval("JSON.stringify(window.rcmNearbyTimes)"))
        later = [t for name, t in times if name == "nearby" and t > t_search][done_at:]
        assert len(later) <= 1, f"kept polling after the search ended: {later}"
        assert c.page_errors() == []


@needs_chrome
def test_lf11_a_hostile_name_draws_as_text_on_one_line_with_the_whole_name_in_the_title(
    srv, tmp_path
):
    with Chrome(tmp_path / "chrome-nb-11", window="1200,900") as c:
        _open(c, srv, "&lang=en&nb=hostile")
        _js_wait(c, _q("#nearby [data-nearby-connect]") + " !== null")
        found = c.eval(
            "(() => { const s = document.getElementById('nearby');"
            " const on = [...s.querySelectorAll('*')].filter((el) => [...el.attributes]"
            ".some((a) => /^on/i.test(a.name))).length;"
            " return { img: s.querySelectorAll('img').length,"
            " script: s.querySelectorAll('script').length, on: on,"
            " pwned: window.__pwned || 0 }; })()"
        )
        assert found == {"img": 0, "script": 0, "on": 0, "pwned": 0}, found
        name = c.eval(
            "(() => { const el = document.querySelector('#nearby .nb-name');"
            " const cs = getComputedStyle(el);"
            " return { title: el.getAttribute('title'), ws: cs.whiteSpace, to: cs.textOverflow,"
            " h: el.getBoundingClientRect().height, lh: parseFloat(cs.lineHeight) || 20,"
            " text: el.textContent }; })()"
        )
        assert name["title"].startswith('<img src=x onerror="window.__pwned=1">'), name["title"][
            :80
        ]
        assert len(name["title"]) > 5000
        assert name["ws"] == "nowrap" and name["to"] == "ellipsis", name
        assert name["h"] <= name["lh"] * 1.6, name
        assert "<script>" in c.eval(_q("#nearby .nb-facts", ".textContent"))
        assert c.page_errors() == []


@needs_chrome
def test_lf35_lf5_connect_goes_once_and_the_code_is_nowhere_on_the_page(srv, tmp_path):
    with Chrome(tmp_path / "chrome-nb-35", window="1200,900") as c:
        base = _open(c, srv, "&lang=en")
        _js_wait(c, _q("#nearby [data-nearby-connect]") + " !== null")
        c.eval(_q("#nearby [data-nearby-connect]", ".click()"))
        _js_wait(c, "document.getElementById('nearby-dialog').open")
        c.eval(
            "(() => { const i = document.getElementById('nearby-code'); i.value = "
            + json.dumps(CODE)
            + "; i.dispatchEvent(new Event('input', { bubbles: true })); return true; })()"
        )
        # 두 번 빨리 — 같은 틱에 두 번 누른다
        c.eval(
            "(() => { const b = document.querySelector('#nearby-dialog [data-nearby-go]');"
            " b.click(); b.click(); return true; })()"
        )
        _js_wait(c, "!document.getElementById('nearby-dialog').open", 5.0)
        opens = [x for x in _calls(c) if x[0] == "open"]
        assert len(opens) == 1, opens
        assert opens[0][1:] == ["worker", "a" * 32, True, "code,kind,knock_id,name,pool"], opens

        # 보내는 동안(스텁 `open()` 안에서) 코드 칸은 이미 비어 있다 — 닫힘 처리기가 아니라
        # 보내는 줄이 비운다
        assert json.loads(c.eval("JSON.stringify(window.rcmNearbyCodeField)")) == [True]
        _code_nowhere(c, "right after sending")
        _js_wait(c, _q("#nearby [data-nearby-window]", ".textContent") + ".includes('Connected')")
        _code_nowhere(c, "after the window was used")
        c.open(base + "#/nearby", ready_js=_q("#nearby [data-nearby-search]") + " !== null")
        _code_nowhere(c, "after a reload")
        assert c.page_errors() == []


@needs_chrome
def test_lf30_phone_width_keeps_the_list_and_dialog_inside_390_korean_first_english_clean(
    srv, tmp_path
):
    with Chrome(tmp_path / "chrome-nb-30", window="900,844") as c:
        c.viewport(390, 844, mobile=True)
        _open(c, srv, "&nb=many")
        _js_wait(c, "document.querySelectorAll('#nearby [data-nearby-connect]').length === 3")
        assert c.eval("window.innerWidth") == 390
        assert c.eval("document.documentElement.lang") == "ko"
        assert "근처 기기" in c.eval(_q("#nearby", ".textContent"))
        assert c.eval("document.documentElement.scrollWidth") <= 390
        c.eval(_q("#nearby [data-nearby-connect]", ".click()"))
        _js_wait(c, "document.getElementById('nearby-dialog').open")
        assert c.eval("document.documentElement.scrollWidth") <= 390
        dlg = c.eval(
            "(() => { const r = document.getElementById('nearby-dialog').getBoundingClientRect();"
            " return [r.left, r.right]; })()"
        )
        assert dlg[0] >= 0 and dlg[1] <= 390, dlg
        c.eval("document.getElementById('nearby-dialog').close()")
        c.eval("document.getElementById('lang-btn').click()")
        _js_wait(c, "document.documentElement.lang === 'en'")
        c.eval(_q("#nearby [data-nearby-connect]", ".click()"))
        _js_wait(c, "document.getElementById('nearby-dialog').open")
        # 언어 단추는 일부러 다른 언어의 이름(「한국어」)을 쓴다 — 그것 말고는 한글이 없어야 한다
        body = c.eval(
            "['#view-nav', '#nearby', '#nearby-dialog']"
            ".map((s) => document.querySelector(s).innerText).join('\\n')"
        )
        assert "Nearby" in body and "Connect" in body, body[:400]
        assert not re.search(r"[가-힣]", body), re.findall(r".{0,20}[가-힣].{0,20}", body)
        assert c.eval("document.documentElement.scrollWidth") <= 390
        assert c.page_errors() == []


@needs_chrome
def test_lf52_the_nearby_address_opens_directly_survives_a_reload_and_back_goes_to_the_queue(
    srv, tmp_path
):
    with Chrome(tmp_path / "chrome-nb-52", window="1200,900") as c:
        c.call("Page.addScriptToEvaluateOnNewDocument", {"source": NEARBY_STUB_JS})
        tok = json.dumps(srv.tokens["admin"])
        c.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": f"localStorage.setItem('rcm.token', {tok});"},
        )
        base = f"http://127.0.0.1:{srv.port}/?poll=1&lang=en"
        tab = _q("#nearby [data-nearby-search]") + " !== null"
        c.open(base + "#/nearby", ready_js=tab)
        assert c.eval("document.getElementById('nearby').hidden") is False
        c.call("Page.reload")
        _js_wait(c, tab)
        assert c.eval("document.getElementById('nearby').hidden") is False
        assert c.eval("document.getElementById('queue').hidden") is True
        # 큐에서 링크로 들어간 뒤 뒤로가기
        c.open(base + "#/", ready_js=_q('#view-nav a[data-nav="nearby"]') + " !== null")
        c.eval(_q('#view-nav a[data-nav="nearby"]', ".click()"))
        _js_wait(c, "document.getElementById('nearby').hidden === false")
        c.eval("history.back()")
        _js_wait(c, "document.getElementById('queue').hidden === false")
        assert c.eval("document.getElementById('nearby').hidden") is True
        assert c.page_errors() == []


# ── 2라운드(P3 1라운드 MED 1 · 2 · 3 · 4 · 5) ────────────────────────────────────

STATUS = _q("#nearby-dialog [data-nearby-status]", ".textContent")


def _code_field(c: Chrome) -> list[bool]:
    return json.loads(c.eval("JSON.stringify(window.rcmNearbyCodeField)"))


def _window_calls(c: Chrome) -> int:
    return [x[0] for x in _calls(c)].count("windows")


@needs_chrome
@pytest.mark.parametrize(
    ("refusal", "said"),
    [("409", "device_gone: the machine left the list"), ("503", "http 503")],
)
def test_lf5_the_code_field_is_empty_while_sending_and_stays_empty_after_a_refused_send(
    srv, tmp_path, refusal, said
):
    with Chrome(tmp_path / f"chrome-nb-5-{refusal}", window="1200,900") as c:
        _open(c, srv, f"&lang=en&open={refusal}")
        _js_wait(c, _q("#nearby [data-nearby-connect]") + " !== null")
        _connect_with_code(c)
        _js_wait(c, STATUS + ".startsWith('Not connected')")
        assert said in c.eval(STATUS)
        # 거절되면 대화상자는 열린 채다 — 닫힘 처리기가 지워 줄 수 없는 길
        assert c.eval("document.getElementById('nearby-dialog').open") is True
        assert _code_field(c) == [True], "the code field was not empty while the request was out"
        assert c.eval("document.getElementById('nearby-code').value") == ""
        assert c.eval(_q("#nearby-dialog [data-nearby-go]", ".disabled")) is False
        _code_nowhere(c, f"after a {refusal} with the dialog still open")
        # 다시 보내려면 코드를 다시 친다 — 빈 칸으로는 아무것도 나가지 않는다
        c.eval(_q("#nearby-dialog [data-nearby-go]", ".click()"))
        _js_wait(c, STATUS + ".includes('10 characters')")
        assert [x[0] for x in _calls(c)].count("open") == 1
        _type_code(c)
        c.eval(_q("#nearby-dialog [data-nearby-go]", ".click()"))
        _js_wait(c, "window.rcmNearbyCodeField.length === 2")
        assert _code_field(c) == [True, True]
        _js_wait(c, STATUS + ".startsWith('Not connected')")
        _code_nowhere(c, f"after the second {refusal}")
        assert c.page_errors() == []


@needs_chrome
@pytest.mark.parametrize(
    ("scene", "state", "words"),
    [
        ("gone", "gone", "no longer lists"),
        ("expired", "expired", "expiry"),
        ("closed", "closed", "expired"),
        ("fail", "unknown", "unknown"),
    ],
)
def test_lf5_a_gone_expired_closed_or_unread_window_is_not_drawn_as_waiting(
    srv, tmp_path, scene, state, words
):
    with Chrome(tmp_path / f"chrome-nb-w-{scene}", window="1200,900") as c:
        _open(c, srv, f"&lang=en&win={scene}")
        _js_wait(c, _q("#nearby [data-nearby-connect]") + " !== null")
        _connect_with_code(c)
        _js_wait(c, "!document.getElementById('nearby-dialog').open", 5.0)
        line = _q("#nearby [data-nearby-window]")
        _js_wait(c, line + f"?.getAttribute('data-state') === {json.dumps(state)}")
        text = c.eval(line + ".textContent")
        assert words in text.lower(), text
        assert "Waiting" not in text, text
        assert c.eval(_q("#nearby [data-nearby-window-cancel]")) is None, "no cancel"
        _code_nowhere(c, f"after the window became {state}")
        n = _window_calls(c)
        if state == "unknown":
            assert "server busy" in text, text
            # 잠깐의 읽기 실패는 다시 읽는다 — 「상태 모름」 그대로, 취소 단추 없이
            _js_wait(
                c, f"window.rcmNearbyCalls.filter((x) => x[0] === 'windows').length >= {n + 2}", 10
            )
            assert c.eval(line + ".getAttribute('data-state')") == "unknown"
            assert c.eval(_q("#nearby [data-nearby-window-cancel]")) is None
        else:
            # 폴링이 멈췄다: 2초 주기가 살아 있으면 페이지 시계로 2.5초 안에 한 번은 돈다
            _page_wait(c, 2500)
            assert _window_calls(c) == n, f"kept polling GET /pair: {_calls(c)}"
        assert c.page_errors() == []


@needs_chrome
def test_lf121_the_dialog_draws_the_changed_warning_on_top_and_no_plain_warning_on_loopback(
    srv, tmp_path
):
    changed, other = "a" * 32, "c" * 32
    with Chrome(tmp_path / "chrome-nb-121", window="1200,900") as c:
        _open(c, srv, "&lang=en&nb=many")
        _js_wait(c, "document.querySelectorAll('#nearby [data-nearby-connect]').length === 3")
        # 다시 그려도 초점은 그 「연결」 단추에 남는다
        c.eval(_q(f'#nearby [data-nearby-connect="{other}"]', ".focus()"))
        c.eval("document.getElementById('lang-btn').click()")
        _js_wait(c, "document.documentElement.lang === 'ko'")
        assert c.eval("document.activeElement.getAttribute('data-nearby-connect')") == other
        c.eval("document.getElementById('lang-btn').click()")
        _js_wait(c, "document.documentElement.lang === 'en'")
        c.eval(_q(f'#nearby [data-nearby-connect="{changed}"]', ".click()"))
        _js_wait(c, "document.getElementById('nearby-dialog').open")
        got = c.eval(
            "(() => { const f = document.querySelector('#nearby-dialog form');"
            " const vis = (el) => !el.hidden && el.getBoundingClientRect().height > 0;"
            " const ch = f.querySelector('[data-nearby-changed]');"
            " const bottom = ch.getBoundingClientRect().bottom;"
            " const rest = [...f.children]"
            ".filter((el) => el !== ch && el.tagName !== 'H2' && vis(el));"
            " return { shown: vis(ch), text: ch.textContent, n: rest.length,"
            " below: rest.every((el) => el.getBoundingClientRect().top >= bottom - 1),"
            " plain: f.querySelector('[data-nearby-plain]').hidden }; })()"
        )
        assert got["shown"] is True and got["n"] > 3, got
        assert got["below"] is True, f"the changed warning is not at the top: {got}"
        assert "name, address" in got["text"] and "aaaaaa" in got["text"], got
        assert got["plain"] is True, "a loopback page does not cross the network in plain text"
        # 열린 대화상자도 언어를 따른다
        c.eval("document.getElementById('lang-btn').click()")
        _js_wait(c, "document.documentElement.lang === 'ko'")
        assert "처음 직접 신청" in c.eval(
            _q("#nearby-dialog [data-nearby-changed]", ".textContent")
        )
        assert "연결" in c.eval(_q("#nearby-dialog [data-nearby-dialog-title]", ".textContent"))
        assert "기기 화면" in c.eval(_q("#nearby-dialog [data-nearby-device]", ".textContent"))
        c.eval("document.getElementById('nearby-dialog').close()")
        # 바뀌지 않은 줄 — 경고가 없다
        c.eval(_q(f'#nearby [data-nearby-connect="{other}"]', ".click()"))
        _js_wait(c, "document.getElementById('nearby-dialog').open")
        assert c.eval(_q("#nearby-dialog [data-nearby-changed]", ".hidden")) is True
        assert c.page_errors() == []


@needs_chrome
def test_lf38_a_page_opened_on_a_lan_name_shows_the_plain_text_warning_in_the_dialog(srv, tmp_path):
    with LanChrome(tmp_path / "chrome-nb-38", window="1200,900") as c:
        _open(c, srv, "&lang=en", host="rcm-lan.test")
        assert c.eval("location.hostname") == "rcm-lan.test"
        _js_wait(c, _q("#nearby [data-nearby-connect]") + " !== null")
        c.eval(_q("#nearby [data-nearby-connect]", ".click()"))
        _js_wait(c, "document.getElementById('nearby-dialog').open")
        plain = c.eval(
            "(() => { const p = document.querySelector('#nearby-dialog [data-nearby-plain]');"
            " return { hidden: p.hidden, h: p.getBoundingClientRect().height,"
            " text: p.textContent }; })()"
        )
        assert plain["hidden"] is False and plain["h"] > 0, plain
        assert "plain text" in plain["text"] and "Tailscale" in plain["text"], plain
        assert c.page_errors() == []


@needs_chrome
def test_lf77_lf13_lf106_the_viewers_the_failed_search_and_the_window_hint_as_drawn(srv, tmp_path):
    with Chrome(tmp_path / "chrome-nb-77", window="1200,900") as c:
        # LF77 — 광고가 꺼진 서버: 조회자 절은 「기록하지 않는 중」, 꼬리말 맨 앞은 --server
        _open(
            c,
            srv,
            "&lang=en&nb=none&adv=off",
            ready=_q("#nearby [data-nearby-viewers]") + " !== null",
        )
        viewers = _q("#nearby [data-nearby-viewers]")
        assert c.eval(viewers + ".getAttribute('data-recorded')") == "false"
        vt = c.eval(viewers + ".textContent")
        assert "Not recorded" in vt and "No computer has looked" not in vt, vt
        assert not re.search(r"\b0\b", vt), vt
        first = c.eval(_q("#nearby [data-nearby-empty] li", ".textContent"))
        assert "not advertising" in first and "--server <URL>" in first, first
        # LF13 — 실패한 검색 + 빈 목록: 실패 머리줄과 힌트만, 「기기 없음」 · 망 힌트 없음.
        # devices_truncated 는 상태 줄 옆에
        failed = (
            _q("#nearby [data-nearby-status-line]") + "?.getAttribute('data-state') === 'failed'"
        )
        _goto(c, srv, "&lang=en&nb=none&search=failed&trunc=3", ready=failed)
        line = c.eval(_q("#nearby [data-nearby-status-line]", ".textContent"))
        assert line.startswith("Search failed: EHOSTUNREACH"), line
        hint = c.eval(_q("#nearby [data-nearby-search-hint]", ".textContent"))
        assert hint == "allow Local Network for rcm", hint
        assert c.eval(_q("#nearby [data-nearby-empty]")) is None
        body = c.eval(_q("#nearby", ".textContent"))
        assert "No machine is waiting" not in body and "same network" not in body, body
        assert not re.search(r"\b0 machines\b", body), body
        trunc = c.eval(_q("#nearby [data-nearby-truncated]", ".textContent"))
        assert re.search(r"\b3\b", trunc) and "machine" not in trunc, trunc
        # 열 때 이미 검색 중이면 단추는 꺼져 있고, 끝나면 켜진다
        running = (
            _q("#nearby [data-nearby-status-line]") + "?.getAttribute('data-state') === 'running'"
        )
        _goto(c, srv, "&lang=en&running=1", ready=running)
        assert c.eval(_q("#nearby [data-nearby-search]", ".disabled")) is True
        _js_wait(
            c,
            _q("#nearby [data-nearby-status-line]", ".getAttribute('data-state')") + " === 'done'",
            15,
        )
        _js_wait(c, _q("#nearby [data-nearby-search]", ".disabled") + " === false")
        # LF106 — 광고가 꺼진 서버에서 mDNS 로만 본 기기의 창: --server 안내, 「최대 30초」 아님
        _goto(c, srv, "&lang=en&nb=mdns&adv=off&win=open")
        _js_wait(c, _q("#nearby [data-nearby-connect]") + " !== null")
        _connect_with_code(c)
        whint = _q("#nearby [data-nearby-window] .nb-whint")
        _js_wait(c, whint + " !== null", 8)
        wtext = c.eval(whint + ".textContent")
        assert "not advertising" in wtext and "--server <URL>" in wtext, wtext
        assert "30" not in wtext, wtext
        assert c.page_errors() == []
