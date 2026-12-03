# ruff: noqa: E501 — 페이지 안에서 도는 JS 조각이 문자열로 길게 들어 있다(한 줄이 한 식이다)
"""M12 PR2 — 요약이 이 브라우저의 컴퓨터를 따른다: 진짜 Chrome(CDP)으로 본다(docs/m12-workplan.md §4).

서버는 정적 파일만 내준다. `/api/status` · `/api/whoami` · `/api/here` 는 페이지 스크립트보다 먼저
심은 가짜 `fetch`(`STUB_JS`)가 시험이 정한 답으로 바꾼다 — 답을 붙잡거나 늦추고 호출 수를 세야
하기 때문이다. 진짜 서버의 heartbeat 경로를 타는 시험(WB1)만 가짜 없이 돈다.
시각을 보는 시험은 페이지의 `Date.now` 를 시험이 쥔 시계로 바꿔 손으로 민다(`stub.clock`).
Chrome 이 없으면 skip, `RCM_CHROME` 이 있으면 실패다(`test_web_browser.pytestmark`).
"""

from __future__ import annotations

import copy
import json
import os
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from test_server import Server
from test_server_m1 import status_until
from test_web_browser import Chrome, FreshStubSampler, pytestmark  # noqa: F401

#: 루프백이 아닌 화면 주소 — Chrome 이 이 이름을 127.0.0.1 로 풀게 한다. `127.0.0.1` 로 열면 「화면 주소가
#: 루프백」 길이 먼저 컴퓨터를 정해 버려 다른 길을 볼 수 없다
PAGE_HOST = "rcm-host.test"


class HostChrome(Chrome):
    FLAGS = (*Chrome.FLAGS, f"--host-resolver-rules=MAP {PAGE_HOST} 127.0.0.1")


ROOT = Path(__file__).resolve().parent
BASE = json.loads((ROOT / "web" / "fixtures" / "status-main.json").read_text(encoding="utf-8"))
FIXTURE = ROOT / "fixtures" / "m12_single_machine_dom.json"
CAPTURE = bool(os.environ.get("RCM_CAPTURE_M12_DOM"))
GEN = "2026-09-04T00:52:12Z"
GEN_MS = 1788483132000  # Date.UTC(2026, 8, 4, 0, 52, 12)
READY = (
    "!!window.__stub && !!document.querySelector('[data-queue-header]')"
    " && document.querySelector('[data-queue-header]').textContent.trim() !== '—'"
)
UNKNOWN_KO = "이 컴퓨터를 모릅니다 — 서버 main-01 기준으로 보입니다"
ASKING_KO = "이 컴퓨터를 찾는 중 — 서버 main-01 기준으로 보입니다"
TICKET = "lt-" + "AbC_-9" * 7 + "x"


# 페이지 스크립트보다 먼저 도는 가짜 서버 층. 시험은 `window.__stub` 를 읽고 고친다.
STUB_JS = r"""
(() => {
  const init = __INIT__;
  const stub = window.__stub = Object.assign({
    status: null, tokens: {}, whoamiDelay: {}, whoamiMode: "ok", here: null, hereByToken: {},
    hereMode: "ok", hereDelay: 0, pending: [], calls: { here: 0, whoami: 0, status: 0 },
    hereTokens: [], whoamiTokens: [], seenBasis: [], seenLab: [], toasts: [], clock: null,
  }, init.stub || {});
  try {
    if (init.seed && sessionStorage.getItem("__seed") !== init.seed) {
      sessionStorage.setItem("__seed", init.seed);
      Object.entries(init.storage || {}).forEach(([k, v]) => {
        if (v === null) localStorage.removeItem(k); else localStorage.setItem(k, v);
      });
    }
  } catch (e) { /* 저장소가 없다 */ }
  if (init.freeze != null) { stub.clock = init.freeze; Date.now = () => stub.clock; }
  const json = (obj, status) => new Response(JSON.stringify(obj), {
    status: status || 200, headers: { "Content-Type": "application/json" } });
  const real = window.fetch.bind(window);
  stub.releaseWhoami = (tok) => {
    const l = stub.heldWhoami || [], i = l.findIndex((h) => h.token === tok);
    if (i >= 0) l.splice(i, 1)[0].go();
  };
  stub.releaseStatus = () => { const f = (stub.heldStatus || []).shift(); if (f) f(); };
  stub.release = (answer) => { const f = stub.pending.shift(); if (f) f(answer); };
  window.fetch = function (input, opts) {
    const url = typeof input === "string" ? input : input.url;
    const path = url.split("?")[0].replace(/^https?:\/\/[^/]+/, "");
    const auth = (opts && opts.headers && opts.headers.Authorization) || "";
    const token = auth.replace(/^Bearer /, "");
    if (path === "/api/status") {
      stub.calls.status++;
      if (stub.statusMode === "neterr") return Promise.reject(new TypeError("network"));
      if (stub.statusRejectFor && token === stub.statusRejectFor) {
        return new Promise((res) => (stub.heldStatus = stub.heldStatus || []).push(() => {
          stub.statusRejected = (stub.statusRejected || 0) + 1;
          res(json({ error: "token" }, 401));
        }));
      }
      return Promise.resolve(json(stub.status));
    }
    if (path === "/api/whoami") {
      stub.calls.whoami++; stub.whoamiTokens.push(token);
      if ((stub.whoamiThrowFor || []).includes(token)) throw new Error("fetch threw");
      if (stub.whoamiMode === "neterr" || (stub.whoamiFailFor || []).includes(token)) {
        return Promise.reject(new TypeError("network"));
      }
      const me = stub.tokens[token];
      const reply = me ? json(me) : json({ error: "token" }, 401);
      if ((stub.whoamiHold || []).includes(token)) {
        return new Promise((res) => (stub.heldWhoami = stub.heldWhoami || []).push({ token, go: () => {
          (stub.delivered = stub.delivered || []).push(token); res(reply);
        } }));
      }
      const delay = stub.whoamiDelay[token];
      return delay ? new Promise((res) => setTimeout(() => { (stub.delivered = stub.delivered || []).push(token); res(reply); }, delay)) : Promise.resolve(reply);
    }
    if (path === "/api/here") {
      stub.calls.here++; stub.hereTokens.push(token);
      const mk = () => {
        const a = token && stub.hereByToken[token] !== undefined ? stub.hereByToken[token] : stub.here;
        return a ? a : { computer: null, how: null, guess: false };
      };
      if (stub.hereMode === "neterr") return Promise.reject(new TypeError("network"));
      if (stub.hereMode === "http500") return Promise.resolve(json({}, 500));
      if (stub.hereMode === "stallbody") {
        const sig = opts && opts.signal;
        const body = new ReadableStream({ start(ctl) {
          if (sig) sig.addEventListener("abort", () => { stub.aborted = (stub.aborted || 0) + 1; ctl.error(new DOMException("aborted", "AbortError")); });
        } });
        return Promise.resolve(new Response(body, { status: 200, headers: { "Content-Type": "application/json" } }));
      }
      if (stub.hereMode === "badjson") return Promise.resolve(new Response("not json", { status: 200 }));
      if (stub.hereMode === "hang") {
        return new Promise((res, rej) => {
          const sig = opts && opts.signal;
          if (sig) sig.addEventListener("abort", () => { stub.aborted = (stub.aborted || 0) + 1; rej(new DOMException("aborted", "AbortError")); });
          stub.pending.push((answer) => res(json(answer === undefined ? mk() : (answer || { computer: null, how: null, guess: false }))));
        });
      }
      if (stub.hereDelay) return new Promise((res) => setTimeout(() => res(json(mk())), stub.hereDelay));
      return Promise.resolve(json(mk()));
    }
    return real(input, opts);
  };
  if (init.exchange !== undefined) {
    window.rcmLoginApi = { exchange: (v) => {
      stub.exchanged = (stub.exchanged || []).concat([v]);
      if (stub.exchange === "throw") throw new Error("exchange failed");
      return Promise.resolve(stub.exchange);
    } };
    stub.exchange = init.exchange;
  }
  if (init.hereTimeoutMs) window.rcmHereTimeoutMs = init.hereTimeoutMs;
  if (init.noPoll) {
    // 10 초 폴링을 삼킨다 — 시계에 기대지 않고 「폴링 없이도 상태를 받는다」를 증명한다(`?poll=1` 은 SSE 도 끈다)
    const si = window.setInterval.bind(window);
    window.setInterval = (f, ms, ...a) => (ms === 10000 ? 0 : si(f, ms, ...a));
  }
  const push = (list, text) => { if (list[list.length - 1] !== text) list.push(text); };
  document.addEventListener("DOMContentLoaded", () => {
    new MutationObserver(() => {
      const b = document.querySelector("[data-here-basis]");
      if (b) push(stub.seenBasis, b.textContent);
      const l = document.querySelector("[data-host-lab]");
      if (l) push(stub.seenLab, l.textContent);
    }).observe(document.documentElement, { subtree: true, childList: true, characterData: true, attributes: true });
    const t = document.querySelector("#toast");
    if (t) new MutationObserver(() => { if (t.textContent) stub.toasts.push(t.textContent); })
      .observe(t, { childList: true, characterData: true, subtree: true });
  });
})();
"""


def sample(name: str, source: str, cpu: float, age: int = 3) -> dict[str, Any]:
    host = copy.deepcopy(BASE["pools"][0]["hosts"][0])
    sampled = datetime.fromtimestamp(GEN_MS / 1000 - age, UTC).strftime("%Y-%m-%dT%H:%M:%SZ")
    host.update(name=name, source=source, sampled_at=sampled, age_seconds=age, stale=False)
    host["cpu"] = {"user": cpu, "sys": 0, "idle": 100 - cpu, "busy": cpu}
    return host


def lane(worker: str | None, no: int, state: str, pool: str = "default", **kw: Any) -> dict:
    return {
        "lane": no,
        "state": state,
        "job_id": kw.pop("job_id", None),
        "error": None,
        "since": GEN,
        "worker": worker,
        "display_name": worker,
        "pool": pool,
        "host_key": "hk-" + worker if worker else "hk-main",
        **kw,
    }


def multi_doc(
    *,
    remote: bool = True,
    lanes: list | None = None,
    hosts: list | None = None,
    queue: list | None = None,
) -> dict[str, Any]:
    """메인 `main-01` + 원격 워커 `build-01`(기본 풀, 레인 2) · `linux-01`(풀 linux). `remote` 가
    거짓이면 단일 머신(오늘의 fixture)이다."""
    d = copy.deepcopy(BASE)
    d["generated_at"] = GEN
    pool = d["pools"][0]
    pool["hosts"] = hosts if hosts is not None else [sample("main-01", "local", 10)]
    if queue is not None:
        pool["queue"] = queue
    if not remote:
        return d
    local_lanes = [
        lane(None, w["lane"], w["state"], job_id=w.get("job_id")) for w in d["server"]["workers"]
    ]
    d["server"]["workers"] = (
        lanes
        if lanes is not None
        else local_lanes
        + [
            lane("build-01", 1, "idle"),
            lane("build-01", 2, "idle"),
            lane("linux-01", 1, "idle", "linux"),
        ]
    )
    if hosts is None:
        pool["hosts"].append(sample("build-01", "worker", 90))
    d["pools"].append(
        {
            "name": "linux",
            "lanes": 1,
            "queue": [],
            "queue_error": None,
            "recent": [],
            "recent_count": 0,
            "recent_error": None,
            "medians": {},
            "medians_error": None,
            "hosts": [sample("linux-01", "worker", 30)],
            "hosts_error": None,
        }
    )
    return d


def row_like(rid: int, **patch: Any) -> dict[str, Any]:
    row = copy.deepcopy(BASE["pools"][0]["queue"][-1])
    row.update(id=rid, **patch)
    return row


TOKENS = {
    "tok-alice": {"name": "alice-laptop", "admin": False, "kind": "client"},
    "tok-bc": {"name": "build-01-client", "admin": False, "kind": "client"},
    "tok-admin": {"name": "macmini-admin", "admin": True, "kind": "admin"},
}


def token_answer(workers: list[str], guess: bool = False) -> dict[str, Any]:
    return {
        "how": "token",
        "guess": guess,
        "computer": {
            "label": workers[0] if workers else "alice-mac",
            "local": False,
            "workers": workers,
        },
    }


def address_answer(workers: list[str]) -> dict[str, Any]:
    return {
        "how": "address",
        "guess": True,
        "computer": {"label": workers[0], "local": False, "workers": workers},
    }


_seeds = iter(range(10_000))


def load(
    c: Chrome,
    srv: Server,
    stub: dict[str, Any],
    *,
    storage: dict[str, Any] | None = None,
    query: str = "?poll=1&lang=ko",
    freeze: int | None = None,
    host: str = PAGE_HOST,
    timeout: float = 15.0,
    ready_js: str = READY,
    **extra: Any,
) -> None:
    """가짜 층을 심고 페이지를 연다. `stub` 은 `window.__stub` 의 처음 값, `storage` 는 처음 한 번
    localStorage 에 쓸 값이다."""
    init = {
        "stub": {"tokens": TOKENS, **stub},
        "storage": storage or {},
        "seed": f"s{next(_seeds)}",
        "freeze": freeze,
        **extra,
    }
    if getattr(c, "_stub_id", None):
        c.call("Page.removeScriptToEvaluateOnNewDocument", {"identifier": c._stub_id})
    got = c.call(
        "Page.addScriptToEvaluateOnNewDocument",
        {"source": STUB_JS.replace("__INIT__", json.dumps(init))},
    )
    c._stub_id = got["identifier"]
    # 같은 주소에 조각만 다르면 문서가 다시 열리지 않는다 — 빈 문서를 거쳐 새로 연다
    c.call("Page.navigate", {"url": "about:blank"})
    wait(c, "location.href === 'about:blank'")
    c.open(f"http://{host}:{srv.port}/{query}", ready_js=ready_js, timeout=timeout)
    c.frames(2)


def js(c: Chrome, expr: str) -> Any:
    return c.eval(expr)


def text(c: Chrome, sel: str) -> str:
    return c.eval(
        f"((e) => e ? e.textContent.replace(/\\s+/g, ' ').trim() : '')(document.querySelector({json.dumps(sel)}))"
    )


def wait(c: Chrome, expr: str, *, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = c.eval(expr)
        if last:
            return
        time.sleep(0.05)
    raise AssertionError(f"not true within {timeout}s: {expr} → {last!r}")


def aeval(c: Chrome, expr: str) -> Any:
    """약속(Promise)을 기다린 값."""
    r = c.call(
        "Runtime.evaluate", {"expression": expr, "awaitPromise": True, "returnByValue": True}
    )
    assert "exceptionDetails" not in r, r
    return r["result"].get("value")


def refetch(c: Chrome, doc: dict[str, Any]) -> None:
    """상태 문서를 바꿔 끼우고 새로 받게 한다 — 멈췄다 다시 시작하면 `fetchStatus` 가 돈다."""
    before = c.eval("window.__stub.calls.status")
    c.eval(f"window.__stub.status = {json.dumps(doc)}")
    c.eval("(() => { const b = document.querySelector('#live-btn'); b.click(); b.click(); })()")
    wait(c, f"window.__stub.calls.status > {before}")
    c.frames(2)


def pick(c: Chrome, value: str | None) -> None:
    c.eval(
        f"localStorage.setItem('rcm.computer', {json.dumps(value)})"
        if value
        else "localStorage.removeItem('rcm.computer')"
    )


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    try:
        yield s
    finally:
        s.close()


def same_dom(got: dict[str, Any], want: dict[str, Any]) -> bool:
    """찍은 DOM 과 같은가. `data-tick` · `data-from` 의 속성 순서는 다시 그린 횟수에 따라 갈리는 우연이라
    (렌더마다 `data-tick` 을 지우고 다시 단다) 같은 순서로 맞춘 뒤 비교한다."""

    def norm(v: Any) -> Any:
        if isinstance(v, str):
            return re.sub(r'(data-tick="pressure") (data-from="[^"]*")', r"\2 \1", v)
        if isinstance(v, list):
            return [norm(x) for x in v]
        return v

    return {k: norm(v) for k, v in got.items()} == {k: norm(v) for k, v in want.items()}


GRAB_JS = """(() => ({
  header: document.querySelector('#hdr').outerHTML,
  sums: [...document.querySelectorAll('.sum')].map((e) => e.outerHTML),
  queue: document.querySelector('#queue').outerHTML,
  host: document.querySelector('#host').outerHTML,
  recent: document.querySelector('#recent').outerHTML,
}))()"""


def test_wb29_a_single_machine_server_draws_exactly_what_it_drew_before(tmp_path, srv):
    # 이 파일의 `m12_single_machine_dom.json` 은 PR 의 base 에서 구현 전에 같은 상태로 찍었다.
    # 다시 찍으려면 RCM_CAPTURE_M12_DOM=1 (구현을 고칠 때가 아니라 base 가 바뀔 때만)
    st = multi_doc(remote=False)
    st["pools"][0]["hosts"][0]["name"] = "main-01"
    grabbed: dict[str, Any] = {}
    flags: dict[str, Any] = {}
    with HostChrome(tmp_path / "chrome-wb29", window="1240,1400") as c:
        for label, storage in (("unknown", {}), ("picked", {"rcm.computer": "main:main-01"})):
            load(
                c, srv, {"status": st}, storage={"rcm.token": "tok-alice", **storage}, freeze=GEN_MS
            )
            wait(c, "document.querySelector('[data-yours]').textContent.length > 2")
            grabbed[label] = c.eval(GRAB_JS)
            flags[label] = c.eval(
                "({line: (() => { const e = document.querySelector('[data-here-line]');"
                " return e ? e.hidden : null; })(),"
                " owner: document.querySelector('[data-host-lab]').hasAttribute('data-owner')})"
            )
            assert c.page_errors() == []
    if CAPTURE:
        FIXTURE.write_text(
            json.dumps(grabbed["unknown"], ensure_ascii=False, indent=1) + "\n", encoding="utf-8"
        )
        return
    for label, got in flags.items():
        assert got["line"] is True, (
            label,
            "the pick line exists and is hidden on a single machine",
        )
        assert got["owner"] is False, label
    want = json.loads(FIXTURE.read_text(encoding="utf-8"))
    assert same_dom(grabbed["unknown"], want)
    assert same_dom(grabbed["picked"], want)


def test_wb1_wb2_wb3_the_summary_follows_the_picked_computer(tmp_path, srv):
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-wb1", window="1240,1400") as c:
        load(c, srv, {"status": st}, storage={"rcm.token": "tok-alice"})
        # WB3 — 컴퓨터를 모른다: 서버 숫자에 주인 이름표, 고르기 줄은 사실만 말한다
        assert text(c, "[data-here-basis]") == UNKNOWN_KO
        assert "골라" not in text(c, "[data-here-line]") and "고르세요" not in text(
            c, "[data-here-line]"
        )
        assert "main-01(서버)" in text(c, "[data-host-lab]")
        assert "CPU 10%" in text(c, "[data-pressure]")
        # WB1 — 워커를 고른다: 90% 와 이름표 build-01, 메인 숫자는 없다
        pick(c, "worker:build-01")
        refetch(c, st)
        assert "CPU 90%" in text(c, "[data-pressure]") and "CPU 10%" not in text(
            c, "[data-pressure]"
        )
        assert "build-01" in text(c, "[data-host-lab]")
        assert c.eval("document.querySelector('[data-here-line]').dataset.hereHow") == "picked"
        # WB2 — 메인을 고른다
        pick(c, "main:main-01")
        refetch(c, st)
        assert "CPU 10%" in text(c, "[data-pressure]") and "90%" not in text(c, "[data-pressure]")
        assert "main-01" in text(c, "[data-host-lab]") and "(서버)" not in text(
            c, "[data-host-lab]"
        )
        assert c.page_errors() == []


def test_wb1_the_real_servers_heartbeat_sample_is_what_the_picked_worker_shows(tmp_path):
    from remote_ci_monitor import __version__
    from test_worker_api import SAMPLE

    srv = Server(tmp_path, workers=True)
    try:
        srv.app.sampler = FreshStubSampler()
        srv.tokens["build-02"] = srv.store.add_token(
            "build-02", admin=False, now=datetime.now(UTC), kind="worker"
        )
        session = "c" * 32
        reg = {
            "pool": "default",
            "lanes": 1,
            "host_name": "build-02.local",
            "version": __version__,
            "worker_session_id": session,
        }
        assert srv.req("POST", "/worker/register", token="build-02", json_body=reg)[0] == 200
        hot = {**SAMPLE, "cpu": {"user": 80.0, "sys": 10.0, "idle": 10.0, "busy": 90.0}}
        hb = {"host_sample": hot, "worker_session_id": session, "seq": 1, "claims_settled": 0}
        assert srv.req("POST", "/worker/heartbeat", token="build-02", json_body=hb)[0] == 200
        status_until(
            srv,
            lambda d: any(h["source"] == "worker" for h in (d["pools"][0]["hosts"] or [])),
            timeout=5.0,
        )
        with HostChrome(tmp_path / "chrome-wb1-real", window="1240,1400") as c:
            url = f"http://127.0.0.1:{srv.port}/?poll=1&lang=ko"
            lab = "document.querySelector('[data-host-lab]')"
            c.open(url, ready_js=f"!!{lab} && {lab}.textContent.length > 2")
            c.eval("localStorage.setItem('rcm.computer', 'worker:build-02')")
            c.open(url, ready_js=f"!!{lab} && {lab}.textContent.includes('build-02')")
            assert "CPU 90%" in text(c, "[data-pressure]")
            assert c.page_errors() == []
    finally:
        srv.close()


def test_wb12_two_browsers_each_show_only_their_own_computer(tmp_path, srv):
    st = multi_doc()
    seen = {}
    for who, picked, own, other in (
        ("a", "main:main-01", "main-01", "build-01"),
        ("b", "worker:build-01", "build-01", "main-01"),
    ):
        with HostChrome(tmp_path / f"chrome-wb12-{who}", window="1240,1400") as c:
            load(c, srv, {"status": st}, storage={"rcm.computer": picked})
            for n in range(5):
                doc = copy.deepcopy(st)
                doc["pools"][0]["hosts"][0]["cpu"]["busy"] = 10 + n
                doc["pools"][0]["hosts"][1]["cpu"]["busy"] = 90 - n
                refetch(c, doc)
            # 첫 렌더 전의 정적 글(「호스트 부하」)은 이름표가 아니다 — 그 뒤의 모든 글이 자기 컴퓨터의 것이어야 한다
            labels = [t for t in c.eval("window.__stub.seenLab") if t != "호스트 부하"]
            seen[who] = (labels, own, other)
            assert c.page_errors() == []
    for who, (labels, own, other) in seen.items():
        assert labels and all(own in t for t in labels), (who, labels)
        assert not any(other in t and own not in t for t in labels), (who, labels)


def test_wb35_wb41_the_dialog_picks_clears_and_follows_language_and_other_tabs(tmp_path, srv):
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-wb35", window="1240,1400") as c:
        load(c, srv, {"status": st}, storage={"rcm.token": "tok-alice"})
        c.eval("document.querySelector('#computer-btn').click()")
        assert c.eval("document.querySelector('#computer-dialog').open") is True
        radios = c.eval(
            "[...document.querySelectorAll('#computer-dialog [data-computer-value]')].map(r => r.dataset.computerValue)"
        )
        assert "worker:build-01" in radios and "none" in radios
        # 사람이 build-01 을 고른다 → 기억 · 새로 고친 뒤에도
        c.eval(
            "document.querySelector('#computer-dialog [data-computer-value=\"worker:build-01\"]').click()"
        )
        assert c.eval("localStorage.getItem('rcm.computer')") == "worker:build-01"
        load(c, srv, {"status": st}, storage={"rcm.token": "tok-alice"})
        assert "build-01" in text(c, "[data-host-lab]")
        # 「전체 보기」
        c.eval("document.querySelector('#computer-btn').click()")
        c.eval("document.querySelector('#computer-dialog [data-computer-value=\"none\"]').click()")
        assert c.eval("localStorage.getItem('rcm.computer')") == "none"
        assert text(c, "[data-here-basis]") == "전체 보기 — 서버 main-01 기준"
        # 「자동」 — 기억을 지운다
        c.eval("document.querySelector('#computer-btn').click()")
        c.eval("document.querySelector('#computer-dialog [data-computer-value=\"\"]').click()")
        assert c.eval("localStorage.getItem('rcm.computer')") is None
        assert text(c, "[data-here-basis]") == UNKNOWN_KO
        # 대화상자를 연 채 언어를 바꾼다 — 목록 · 「자동」 · 길 글이 새 언어
        c.eval("document.querySelector('#computer-btn').click()")
        ko = text(c, "#computer-dialog")
        c.eval("document.querySelector('#lang-btn').click()")
        en = text(c, "#computer-dialog")
        assert ko != en and "Automatic" in en and "Whole server" in en and "Not found" in en, en
        assert c.eval("document.querySelector('#computer-dialog').open") is True
        c.eval("document.querySelector('#computer-dialog').close()")
        # WB41 — 다른 탭이 컴퓨터를 바꾼다(저장소 이벤트): 다음 렌더에 이름표가 따라온다
        c.eval(
            "localStorage.setItem('rcm.computer', 'worker:build-01');"
            "window.dispatchEvent(new StorageEvent('storage', {key: 'rcm.computer',"
            " newValue: 'worker:build-01', storageArea: localStorage}))"
        )
        wait(c, "document.querySelector('[data-host-lab]').textContent.includes('build-01')")
        assert c.page_errors() == []


def test_wb38_nothing_secret_reaches_the_address_bar_or_the_page(tmp_path, srv):
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-wb38", window="1240,1400") as c:
        load(
            c,
            srv,
            {"status": st, "hereByToken": {"tok-bc": token_answer(["build-01"])}},
            storage={"rcm.token": "tok-bc"},
        )
        c.eval("document.querySelector('#computer-btn').click()")
        c.eval(
            "document.querySelector('#computer-dialog [data-computer-value=\"worker:build-01\"]').click()"
        )
        got = c.eval("""({
          computer: localStorage.getItem('rcm.computer'), href: location.href,
          html: document.documentElement.outerHTML,
          labels: [...document.querySelectorAll('[title], [aria-label]')].map(
            (e) => (e.title || '') + (e.getAttribute('aria-label') || '')).join('|') })""")
        assert got["computer"] in ("main:main-01", "none", "worker:build-01")
        assert "tok-bc" not in got["href"] and "worker:build-01" not in got["href"]
        assert "tok-bc" not in got["html"] and "tok-bc" not in got["labels"]
        assert "192.0.2." not in got["html"] and "127.0.0.1" not in got["labels"]


def test_wb39_the_new_controls_are_big_enough_on_a_phone_and_with_touch(tmp_path, srv):
    st = multi_doc(
        queue=[
            row_like(
                821,
                state="running",
                reason="stuck",
                ran_on="linux-01",
                lane=1,
                requester={"name": "bob-desk", "label": "bob"},
            )
        ]
    )
    st["pools"][0]["queue"][0]["estimate"].update(stuck=True, overdue=True)
    sizes = """(() => {
      const box = (e) => { const r = e.getBoundingClientRect(); return [r.width, r.height, r.left, r.top, r.bottom]; };
      const out = {};
      const btn = document.querySelector('#computer-btn');
      out.btn = box(btn); out.touch = getComputedStyle(btn).touchAction;
      out.face = parseFloat(getComputedStyle(btn, '::before').height);
      out.close = box(document.querySelector('[data-computer-close]'));
      const other = document.querySelector('[data-other-computers]');
      out.other = other ? box(other) : null;
      out.otherTouch = other ? getComputedStyle(other).touchAction : null;
      out.opts = [...document.querySelectorAll('#computer-dialog [data-computer-value]')].map(box);
      return out; })()"""
    with HostChrome(tmp_path / "chrome-wb39", window="500,900") as c:
        for mode in ("phone", "touch"):
            if mode == "phone":
                c.viewport(390, 844, mobile=True)
            else:
                c.viewport(1280, 900)
                c.call("Emulation.setTouchEmulationEnabled", {"enabled": True, "maxTouchPoints": 1})
                assert c.eval("matchMedia('(pointer: coarse)').matches") is True, (
                    "touch did not turn pointer: coarse on"
                )
            load(c, srv, {"status": st}, storage={"rcm.computer": "worker:build-01"})
            c.eval("document.querySelector('#computer-btn').click()")
            got = c.eval(sizes)
            for name in ("btn", "other", "close"):
                w, h = got[name][0], got[name][1]
                assert w >= 44 and h >= 44, (mode, name, got[name])
            # 누를 자리는 44px 이상이지만 모양은 다른 작은 버튼과 같다 — 보이는 면은 부풀지 않는다
            assert 20 <= got["face"] <= 32, (mode, got["face"])
            assert got["touch"] == "manipulation" and got["otherTouch"] == "manipulation", got
            assert got["opts"] and all(o[1] >= 44 for o in got["opts"]), got["opts"]
            ops = sorted(got["opts"], key=lambda o: o[3])
            gaps = [b[3] - a[4] for a, b in zip(ops, ops[1:], strict=False)]
            assert all(g >= 7.9 for g in gaps), gaps
            # Esc — 닫고, 기억은 그대로, 초점은 「바꾸기」 버튼
            c.call(
                "Input.dispatchKeyEvent",
                {"type": "keyDown", "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27},
            )
            c.call(
                "Input.dispatchKeyEvent",
                {"type": "keyUp", "key": "Escape", "code": "Escape", "windowsVirtualKeyCode": 27},
            )
            wait(c, "!document.querySelector('#computer-dialog').open")
            assert c.eval("localStorage.getItem('rcm.computer')") == "worker:build-01"
            wait(c, "document.activeElement && document.activeElement.id === 'computer-btn'")
        c.call("Emulation.setTouchEmulationEnabled", {"enabled": False})
        assert c.page_errors() == []


def test_wb13_wb37_wb44_the_summary_cells_follow_the_computer(tmp_path, srv):
    other = [
        row_like(
            821,
            state="running",
            reason="stuck",
            ran_on="linux-01",
            lane=1,
            requester={"name": "bob-desk", "label": "bob"},
        ),
        row_like(
            822,
            reason="check_failed",
            target_worker="linux-01",
            placement="capable",
            requester={"name": "bob-desk", "label": "bob"},
        ),
    ]
    for r in other:
        r["estimate"].update(stuck=True, overdue=True)
    mine_here = row_like(
        830,
        state="running",
        reason="running",
        ran_on="build-01",
        lane=1,
        requester={"name": "bob-desk", "label": "bob"},
    )
    st = multi_doc(queue=other)
    st["server"]["workers"][-3] = lane("build-01", 1, "busy", job_id=830)
    running_doc = multi_doc(queue=[mine_here])
    running_doc["server"]["workers"][-3] = lane("build-01", 1, "busy", job_id=830)
    unreadable = multi_doc()
    unreadable["pools"][0]["queue"] = None
    unreadable["pools"][0]["queue_error"] = "db"
    with HostChrome(tmp_path / "chrome-wb13", window="1240,1400") as c:
        # WB13 — 다른 컴퓨터의 일만 있다
        load(c, srv, {"status": st}, storage={"rcm.computer": "worker:build-01"})
        stuck = text(c, "[data-stuck]")
        assert "확인이 필요한 작업이 없습니다" not in stuck
        assert "이 컴퓨터는 확인할 작업이 없습니다" in stuck and "다른 컴퓨터 2건" in stuck, stuck
        assert c.eval("!!document.querySelector('[data-other-computers]')") is True
        # WB37 — 토큰 없이, 주소로 안 컴퓨터: 이 컴퓨터의 도는 일과 꼬리, 새 버튼은 없다
        load(c, srv, {"status": running_doc, "here": address_answer(["build-01"])})
        yours = text(c, "[data-yours]")
        assert "#830" in yours and "이 컴퓨터에서 도는 중" in yours, yours
        assert "위 「토큰 넣기」로 내가 낸 작업도 볼 수 있습니다" in yours
        assert "토큰을 넣으면 내 작업이 표시됩니다" not in yours
        assert c.eval("document.querySelectorAll('[data-yours] button:not(.jlink)').length") == 0
        # WB44 — 큐를 못 읽는다: 둘 다 알 수 없음, 꼬리 · 긍정 문구 없음
        for storage in (
            {"rcm.computer": "worker:build-01"},
            {"rcm.computer": "worker:build-01", "rcm.token": "tok-alice"},
        ):
            load(c, srv, {"status": unreadable}, storage=storage)
            for cell in ("[data-yours]", "[data-stuck]"):
                t = text(c, cell)
                assert "알 수 없음" in t or "읽지 못" in t or "알 수" in t, (cell, t)
                for bad in (
                    "위 「토큰 넣기」",
                    "이 컴퓨터는 확인할 작업이 없습니다",
                    "확인이 필요한 작업이 없습니다",
                ):
                    assert bad not in t, (cell, t)
        assert c.page_errors() == []


def advance(c: Chrome, ms: int, label_sel: str = "[data-host-lab]") -> str:
    """시험이 쥔 시계를 `ms` 밀고 1초 틱이 그 글을 다시 쓸 때까지 기다린다 — 실제 잠을 자지 않는다."""
    before = text(c, label_sel)
    c.eval(f"window.__stub.clock += {ms}")
    wait(
        c,
        f"document.querySelector({json.dumps(label_sel)}).textContent.replace(/\\s+/g, ' ').trim()"
        f" !== {json.dumps(before)}",
    )
    return text(c, label_sel)


def test_wb42_wb55_the_host_label_keeps_its_owner_every_second_and_a_long_name_is_cut(
    tmp_path, srv
):
    long_name = "w" * 55 + "-07"
    st = multi_doc()
    st["server"]["workers"].append(lane(long_name, 1, "idle"))
    st["pools"][0]["hosts"].append(sample(long_name, "worker", 40, age=2))
    with HostChrome(tmp_path / "chrome-wb42", window="500,900") as c:
        for lang in ("en", "ko"):
            # 워커를 골랐다: 갱신을 멈추고 틱 셋 — 이름이 남고 나이가 는다
            load(
                c,
                srv,
                {"status": st},
                storage={"rcm.computer": "worker:build-01"},
                query=f"?poll=1&lang={lang}",
                freeze=GEN_MS,
            )
            c.eval("document.querySelector('#live-btn').click()")
            assert "build-01" in text(c, "[data-host-lab]")
            for _ in range(3):
                assert "build-01" in advance(c, 1000)
            # 컴퓨터를 모른다: 「서버」 표지도 틱 뒤에 남는다
            load(
                c,
                srv,
                {"status": st},
                storage={"rcm.computer": None},
                query=f"?poll=1&lang={lang}",
                freeze=GEN_MS,
            )
            c.eval("document.querySelector('#live-btn').click()")
            marker = "main-01 (server)" if lang == "en" else "main-01(서버)"
            for _ in range(3):
                assert marker in advance(c, 1000)
        # WB55 — 64자 이름: 줄어 있고 전문은 title, 칸은 넘치지 않고, 틱이 title 을 안 건드린다
        for width in (320, 390):
            c.viewport(width, 900, mobile=True)
            load(
                c,
                srv,
                {"status": st},
                storage={"rcm.computer": f"worker:{long_name}"},
                freeze=GEN_MS,
            )
            c.eval("document.querySelector('#live-btn').click()")
            probe = """(() => { const e = document.querySelector('[data-host-lab]');
              return {text: e.textContent, title: e.title, h: e.getBoundingClientRect().height,
                      page: document.documentElement.scrollWidth, view: window.innerWidth}; })()"""
            lab = c.eval(probe)
            assert "…" in lab["text"] and "-07" in lab["text"] and long_name not in lab["text"], lab
            assert long_name in lab["title"], lab
            assert lab["page"] <= lab["view"], lab
            assert long_name in c.eval("document.querySelector('[data-here-basis]').title")
            for _ in range(3):
                advance(c, 1000)
            after = c.eval(probe)
            assert after["title"] == lab["title"] and abs(after["h"] - lab["h"]) <= 1, (lab, after)
        assert c.page_errors() == []


def test_wb46_wb54_losing_the_token_asks_again_and_never_says_unknown_while_asking(tmp_path, srv):
    st = multi_doc()
    answers = {"tok-bc": token_answer(["build-01"])}
    with HostChrome(tmp_path / "chrome-wb46", window="1240,1400") as c:
        # WB54 — 첫 답이 늦다: 첫 렌더 전에 「모릅니다」가 한 번도 나오지 않는다
        load(c, srv, {"status": st, "here": address_answer(["build-01"]), "hereDelay": 1500})
        seen = c.eval("window.__stub.seenBasis")
        assert not any("모릅니다" in s for s in seen), seen
        assert text(c, "[data-here-basis]") == "이 컴퓨터: build-01(추정)"
        assert "main-01(서버)" not in " ".join(c.eval("window.__stub.seenLab")), c.eval(
            "window.__stub.seenLab"
        )
        # WB46 (a) 「토큰 잊기」 → (1) 답이 없다 (2) 주소 답이 있다
        for outcome, expect in (
            (None, UNKNOWN_KO),
            (address_answer(["build-01"]), "이 컴퓨터: build-01(추정)"),
        ):
            load(c, srv, {"status": st, "hereByToken": answers}, storage={"rcm.token": "tok-bc"})
            assert text(c, "[data-here-basis]") == "이 컴퓨터: build-01"
            before = c.eval("window.__stub.calls.here")
            c.eval(
                "window.__stub.hereMode = 'hang'; window.__stub.hereByToken = {};"
                f"window.__stub.here = {json.dumps(outcome)}"
            )
            c.eval(
                "document.querySelector('#tok-btn').click(); document.querySelector('[data-tok-forget]').click()"
            )
            wait(c, f"window.__stub.calls.here > {before}")
            assert text(c, "[data-here-basis]") == ASKING_KO
            assert "build-01" not in text(c, "[data-host-lab]")
            assert "main-01(서버)" in text(c, "[data-host-lab]")
            c.eval("window.__stub.release()")
            wait(
                c,
                f"document.querySelector('[data-here-basis]').textContent === {json.dumps(expect)}",
            )
            seen = c.eval("window.__stub.seenBasis")
            assert UNKNOWN_KO not in seen[: seen.index(ASKING_KO)], seen
        # (d) 다른 탭이 토큰을 지운다 · (b) whoami 가 401 — 둘 다 토큰 답을 버리고 다시 묻는다
        for how in ("storage", "rejected"):
            load(c, srv, {"status": st, "hereByToken": answers}, storage={"rcm.token": "tok-bc"})
            before = c.eval("window.__stub.calls.here")
            c.eval("window.__stub.hereMode = 'hang'")
            if how == "storage":
                c.eval(
                    "localStorage.removeItem('rcm.token');"
                    "window.dispatchEvent(new StorageEvent('storage', {key: 'rcm.token', newValue: null}))"
                )
            else:
                c.eval("window.__stub.tokens = {}")
                c.eval(
                    "window.dispatchEvent(new StorageEvent('storage', {key: 'rcm.token', newValue: 'tok-bc'}))"
                )
            wait(c, f"window.__stub.calls.here > {before}")
            assert text(c, "[data-here-basis]") == ASKING_KO, how
            c.eval("window.__stub.release()")
        assert c.page_errors() == []


def test_wb48_wb58_the_answer_is_asked_again_only_when_the_workers_change(tmp_path, srv):
    base = multi_doc(remote=False)
    with_worker = multi_doc(lanes=[lane(None, 1, "idle"), lane("build-01", 1, "idle")])
    down = multi_doc(lanes=[lane(None, 1, "idle"), lane("build-01", 1, "down")])
    with HostChrome(tmp_path / "chrome-wb48", window="1240,1400") as c:
        # WB48 — 토큰 없이 연 화면에 워커가 새로 붙는다
        load(c, srv, {"status": base})
        assert c.eval("window.__stub.calls.here") == 1
        c.eval(f"window.__stub.here = {json.dumps(address_answer(['build-01']))}")
        refetch(c, with_worker)
        wait(c, "window.__stub.calls.here === 2")
        wait(
            c,
            "document.querySelector('[data-here-basis]').textContent === '이 컴퓨터: build-01(추정)'",
        )
        refetch(c, with_worker)
        refetch(c, with_worker)
        assert c.eval("window.__stub.calls.here") == 2
        # WB58 — 끊김과 돌아옴, 같은 문서, 그리고 whoami 의 네트워크 오류
        load(
            c,
            srv,
            {"status": multi_doc(lanes=[lane(None, 1, "idle"), lane("build-01", 1, "idle")])},
        )
        counts = [c.eval("window.__stub.calls.here")]
        refetch(c, down)
        wait(c, "window.__stub.calls.here === 2")
        refetch(c, with_worker)
        wait(c, "window.__stub.calls.here === 3")
        refetch(c, with_worker)
        counts.append(c.eval("window.__stub.calls.here"))
        c.eval("window.__stub.hereMode = 'neterr'")
        refetch(c, down)
        wait(c, "window.__stub.calls.here === 4")
        c.eval("window.__stub.hereMode = 'ok'")
        refetch(c, down)
        wait(c, "window.__stub.calls.here === 5")
        assert counts == [1, 3]
        load(
            c,
            srv,
            {"status": with_worker, "hereByToken": {"tok-alice": token_answer(["build-01"])}},
            storage={"rcm.token": "tok-alice"},
        )
        before = c.eval("window.__stub.calls.here")
        c.eval("window.__stub.whoamiMode = 'neterr'")
        c.eval(
            "window.dispatchEvent(new StorageEvent('storage', {key: 'rcm.token', newValue: 'tok-alice'}))"
        )
        wait(c, f"window.__stub.calls.here > {before}")
        assert c.page_errors() == []


def test_wb56_a_login_link_leaves_the_address_bar_and_keeps_the_stored_token(tmp_path, srv):
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-wb56", window="1240,1400") as c:
        load(
            c,
            srv,
            {"status": st},
            storage={"rcm.token": "tok-alice"},
            query=f"?poll=1&lang=ko#/token/{TICKET}",
        )
        got = c.eval(
            "({href: location.href, hash: location.hash, token: localStorage.getItem('rcm.token'),"
            " via: localStorage.getItem('rcm.token_via')})"
        )
        assert TICKET not in got["href"] and got["hash"] == "#/", got
        assert got["token"] == "tok-alice" and got["via"] is None, got
        assert TICKET not in c.eval("document.documentElement.outerHTML")
        assert c.page_errors() == []


def test_wb60_the_first_render_does_not_wait_for_ever_for_the_answer(tmp_path, srv):
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-wb60", window="1240,1400") as c:
        # (a) 첫 요청에 끝내 답하지 않는다: 3초(HERE_WAIT_MS) 안에는 그리지 않고, 그 뒤에는 「모름」
        started = time.monotonic()
        load(c, srv, {"status": st, "hereMode": "hang"})
        waited = time.monotonic() - started
        assert waited >= 2.5, waited  # 시한 전에는 그리지 않았다 — 위쪽 마감은 느린 기계의 몫이다
        assert text(c, "[data-here-basis]") == UNKNOWN_KO
        assert "main-01(서버)" in text(c, "[data-host-lab]")
        # (b) 답이 시한 뒤에 온다: 다음 렌더에 바뀐다(새로 고침 없음)
        c.eval(f"window.__stub.release({json.dumps(address_answer(['build-01']))})")
        wait(
            c,
            "document.querySelector('[data-here-basis]').textContent === '이 컴퓨터: build-01(추정)'",
        )
        # (c) 「토큰 잊기」 뒤 다시 묻는 요청에 답하지 않는다: 「찾는 중」이 끝없이 남지 않는다
        load(
            c,
            srv,
            {"status": st, "hereByToken": {"tok-bc": token_answer(["build-01"])}},
            storage={"rcm.token": "tok-bc"},
        )
        c.eval("window.__stub.hereMode = 'hang'")
        c.eval(
            "document.querySelector('#tok-btn').click(); document.querySelector('[data-tok-forget]').click()"
        )
        wait(
            c,
            f"document.querySelector('[data-here-basis]').textContent === {json.dumps(ASKING_KO)}",
        )
        wait(
            c,
            f"document.querySelector('[data-here-basis]').textContent === {json.dumps(UNKNOWN_KO)}",
        )
        assert c.page_errors() == []


def test_wb61_a_login_ticket_is_exchanged_and_the_token_is_switched_once(tmp_path, srv):
    st = multi_doc()
    tokens = {
        **TOKENS,
        "tok-T": {"name": "build-01-client", "admin": False, "kind": "client"},
        "tok-alice2": {"name": "alice-laptop", "admin": False, "kind": "client"},
    }
    here_t = {"tok-T": token_answer(["build-01"])}

    def case(c, **kw):
        stub = {
            "status": st,
            "tokens": {k: v for k, v in tokens.items() if k not in kw.get("without", ())},
            "hereByToken": here_t,
        }
        if kw.get("whoami_delay"):
            stub["whoamiDelay"] = kw["whoami_delay"]
        if kw.get("whoami_fail"):
            stub["whoamiFailFor"] = [kw["stored"]]
        load(
            c,
            srv,
            stub,
            storage={"rcm.token": kw.get("stored"), "rcm.token_via": kw.get("via")},
            exchange=kw["exchange"],
            query=f"?poll=1&lang={kw.get('lang', 'ko')}#/token/{TICKET}",
        )
        c.frames(3)
        wait(c, "window.__stub.exchanged !== undefined")
        c.frames(3)
        return c.eval("""({token: localStorage.getItem('rcm.token'), via: localStorage.getItem('rcm.token_via'),
          toasts: window.__stub.toasts, href: location.href, btn: document.querySelector('#tok-btn').textContent,
          how: document.querySelector('[data-here-line]').dataset.hereHow,
          guess: document.querySelector('[data-here-line]').dataset.hereGuess,
          html: document.documentElement.outerHTML, whoami: window.__stub.whoamiTokens})""")

    with HostChrome(tmp_path / "chrome-wb61", window="1240,1400") as c:
        # (a) 저장된 토큰이 없다 — 알림 없음
        got = case(c, stored=None, exchange="tok-T")
        assert got["token"] == "tok-T" and got["via"] == "link" and got["toasts"] == [], got
        assert "tok-T" in got["whoami"] and got["how"] == "token" and got["guess"] == "false", got
        # (b) 저장된 토큰 alice — 이름이 바뀌면 한 번 알린다
        for lang, want in (
            ("ko", "alice-laptop 대신 build-01-client로 바꿨습니다"),
            ("en", "Switched from alice-laptop to build-01-client"),
        ):
            got = case(c, stored="tok-alice", exchange="tok-T", lang=lang)
            assert got["token"] == "tok-T" and got["via"] == "link", got
            assert got["toasts"] == [want], got["toasts"]
            assert "→" not in "".join(got["toasts"])
        # (c) 교환이 실패한다 — 있던 토큰 그대로, 알림 없음, 주소창에 표 없음
        got = case(c, stored="tok-alice", exchange=None, via="link")
        assert got["token"] == "tok-alice" and got["via"] is None and got["toasts"] == [], got
        assert TICKET not in got["href"]
        # (d) 끼움 자리가 없다(M12 의 빈 구현) — (c) 와 같다
        load(
            c,
            srv,
            {"status": st, "tokens": tokens},
            storage={"rcm.token": "tok-alice", "rcm.token_via": "link"},
            query=f"?poll=1&lang=ko#/token/{TICKET}",
        )
        assert c.eval("localStorage.getItem('rcm.token')") == "tok-alice"
        assert c.eval("localStorage.getItem('rcm.token_via')") is None
        assert TICKET not in c.eval("location.href")
        # (e) 같은 이름의 다른 토큰 — 알림 없음
        got = case(c, stored="tok-alice", exchange="tok-alice2")
        assert got["token"] == "tok-alice2" and got["toasts"] == [], got
        # (f) 옛 토큰의 whoami 가 네트워크 오류 — 옛 이름을 모르니 다른 글
        for lang, want in (
            ("ko", "이 브라우저의 토큰을 build-01-client로 바꿨습니다"),
            ("en", "Switched this browser's token to build-01-client"),
        ):
            got = case(c, stored="tok-alice", exchange="tok-T", whoami_fail=True, lang=lang)
            assert got["token"] == "tok-T" and got["toasts"] == [want], got
        # (g) 옛 토큰이 거절되고 그 401 이 늦게 온다 — 방금 쓴 토큰을 지우지 못하고 알림도 없다(옛 토큰은 거절됐다)
        got = case(
            c,
            stored="tok-alice",
            exchange="tok-T",
            whoami_delay={"tok-alice": 300},
            without=["tok-alice"],
        )
        assert got["token"] == "tok-T" and "build-01-client" in got["btn"], got
        assert got["toasts"] == [], got["toasts"]
        for tok in ("tok-T",):
            assert tok not in got["html"] and TICKET not in got["html"]
        # (h) 이미 연 페이지의 해시를 바꿔 붙여 넣는다 — 같은 알림 한 번
        load(
            c,
            srv,
            {"status": st, "tokens": tokens, "hereByToken": here_t},
            storage={"rcm.token": "tok-alice"},
            exchange="tok-T",
        )
        c.eval(f"location.hash = {json.dumps('#/token/' + TICKET)}")
        wait(c, "window.__stub.toasts.length > 0")
        assert c.eval("window.__stub.toasts") == ["alice-laptop 대신 build-01-client로 바꿨습니다"]
        assert c.eval("localStorage.getItem('rcm.token')") == "tok-T"
        assert TICKET not in c.eval("location.href")
        # (i) `applyLoginTicket` 이 돌려주는 값: 토큰을 주면 true, 못 주면 false
        for exchange, want in (("tok-T", True), (None, False)):
            load(
                c,
                srv,
                {"status": st, "tokens": tokens, "hereByToken": here_t},
                storage={"rcm.token": "tok-alice"},
                exchange=exchange,
            )
            assert aeval(c, f"window.rcm.applyLoginTicket({json.dumps(TICKET)})") is want
        assert c.page_errors() == []


def test_wb61_a_late_whoami_for_the_old_token_does_not_undo_the_new_one(tmp_path, srv):
    # 이미 연 페이지에서 표를 붙여 넣는 동안 옛 토큰의 확인(거절)이 아직 날고 있다. 늦은 401 이
    # 방금 쓴 토큰을 지우면 안 된다. 그 확인을 시험이 붙잡았다가 풀어 순서를 시계 없이 정한다
    st = multi_doc()
    tokens = {"tok-T": {"name": "build-01-client", "admin": False, "kind": "client"}}
    with HostChrome(tmp_path / "chrome-wb61-late", window="1240,1400") as c:
        load(
            c,
            srv,
            {"status": st, "tokens": tokens, "whoamiHold": ["tok-alice"]},
            storage={"rcm.token": "tok-alice"},
            exchange="tok-T",
            ready_js="!!window.__stub",
        )
        wait(
            c, "window.__stub.calls.whoami >= 1"
        )  # 부팅이 옛 토큰을 확인하는 중이다(이벤트 줄은 이미 달렸다)
        c.eval(f"location.hash = {json.dumps('#/token/' + TICKET)}")
        wait(c, "localStorage.getItem('rcm.token') === 'tok-T'")
        wait(c, "document.querySelector('#tok-btn').textContent.includes('build-01-client')")
        c.eval("window.__stub.releaseWhoami('tok-alice')")  # 이제 옛 토큰의 401 이 늦게 온다
        wait(c, "(window.__stub.delivered || []).includes('tok-alice')")
        wait(c, READY)
        assert c.eval("localStorage.getItem('rcm.token')") == "tok-T"
        assert "build-01-client" in text(c, "#tok-btn")
        assert c.page_errors() == []


# ── 격리 검토 1라운드의 지적(batch-2) ─────────────────────────────────────────────


def tag_doc() -> dict[str, Any]:
    mine = {"name": "alice-laptop", "label": "alice@laptop"}
    bob = {"name": "bob-desk", "label": "bob"}
    q = [
        row_like(830, state="running", reason="running", ran_on="build-01", lane=1, requester=bob),
        row_like(831, state="running", reason="running", ran_on="linux-01", lane=2, requester=mine),
        row_like(832, reason="waiting_for_lane", target_worker="build-01", requester=bob),
    ]
    st = multi_doc(queue=q)
    st["server"]["workers"][-3] = lane("build-01", 1, "busy", job_id=830)
    return st


def test_wb14_wb37_the_row_tag_is_visible_at_every_width(tmp_path, srv):
    # 표지(내가 냄 · 이 컴퓨터에서 도는 중 · 이 컴퓨터를 지정)가 한 줄 말줄임에 잘려 안 보이던 것
    st = tag_doc()
    probe = """(() => [...document.querySelectorAll('[data-yours] [data-row-tag]')].map((t) => {
      const r = t.getBoundingClientRect(), l = t.closest('.sl').getBoundingClientRect();
      return {text: t.textContent.trim(), inside: r.left >= l.left - 0.5 && r.right <= l.right + 0.5,
              clipped: t.scrollWidth > t.clientWidth + 1, h: r.height};
    }))()"""
    with HostChrome(tmp_path / "chrome-tags", window="500,900") as c:
        for width in (320, 390, 800, 1280):
            c.viewport(width, 900, mobile=width < 500)
            for storage in ({"rcm.token": "tok-alice"}, {"rcm.token": None}):
                load(c, srv, {"status": st}, storage={"rcm.computer": "worker:build-01", **storage})
                tags = c.eval(probe)
                # 어느 표지가 붙는가: 도는 잡(bob) 하나, 내가 낸 잡(alice) 또는 이 컴퓨터를 지정한 대기
                names = [t["text"] for t in tags]
                want = (
                    ["이 컴퓨터에서 도는 중", "내가 냄"]
                    if storage["rcm.token"]
                    else ["이 컴퓨터에서 도는 중", "이 컴퓨터를 지정"]
                )
                assert names == want, (width, storage, names)
                assert tags, (width, storage)
                assert all(
                    t["text"] and t["inside"] and not t["clipped"] and t["h"] > 0 for t in tags
                ), (
                    width,
                    tags,
                )
        # 컴퓨터가 하나인 서버의 DOM 에는 표지가 없다
        load(c, srv, {"status": multi_doc(remote=False)}, storage={"rcm.token": "tok-alice"})
        assert c.eval("document.querySelectorAll('[data-row-tag]').length") == 0
        assert c.page_errors() == []


def test_wb46_a_token_changed_in_another_tab_drops_the_old_computer_at_once(tmp_path, srv):
    st = multi_doc()
    tokens = {**TOKENS}
    with HostChrome(tmp_path / "chrome-tabtoken", window="1240,1400") as c:
        load(
            c,
            srv,
            {"status": st, "tokens": tokens, "hereByToken": {"tok-bc": token_answer(["build-01"])}},
            storage={"rcm.token": "tok-bc"},
        )
        assert text(c, "[data-here-basis]") == "이 컴퓨터: build-01"
        # 새 토큰의 확인이 늦다 — 그 사이에도 옛 토큰의 컴퓨터는 이름표에 없다(사건을 받은 그 자리에서 버린다)
        before = c.eval("window.__stub.calls.here")
        c.eval("window.__stub.hereMode = 'hang'; window.__stub.whoamiHold = ['tok-alice']")
        c.eval(
            "localStorage.setItem('rcm.token', 'tok-alice');"
            "window.dispatchEvent(new StorageEvent('storage', {key: 'rcm.token', newValue: 'tok-alice'}))"
        )
        assert c.eval("(window.__stub.delivered || []).includes('tok-alice')") is False
        # 확인이 늦어도 새 토큰으로 바로 묻는다 — 「찾는 중」이 확인에 묶여 끝없이 남지 않는다
        assert c.eval("window.__stub.calls.here") == before + 1
        assert c.eval("window.__stub.hereTokens.slice(-1)[0]") == "tok-alice"
        assert text(c, "[data-here-basis]") == ASKING_KO
        assert "build-01" not in text(c, "[data-host-lab]")
        c.eval("window.__stub.releaseWhoami('tok-alice')")
        wait(c, "(window.__stub.delivered || []).includes('tok-alice')")
        c.eval("window.__stub.release()")
        assert c.page_errors() == []


def test_wb46_a_whoami_network_error_asks_again_for_every_kind_of_answer(tmp_path, srv):
    st = multi_doc(lanes=[lane(None, 1, "idle"), lane("build-01", 1, "idle")])
    with HostChrome(tmp_path / "chrome-whoami-net", window="1240,1400") as c:
        # (d) 토큰 답: 버리고 「찾는 중」
        load(
            c,
            srv,
            {"status": st, "hereByToken": {"tok-bc": token_answer(["build-01"])}},
            storage={"rcm.token": "tok-bc"},
        )
        before = c.eval("window.__stub.calls.here")
        c.eval("window.__stub.whoamiMode = 'neterr'; window.__stub.hereMode = 'hang'")
        c.eval(
            "window.dispatchEvent(new StorageEvent('storage', {key: 'rcm.token', newValue: 'tok-bc'}))"
        )
        wait(c, f"window.__stub.calls.here > {before}")
        assert text(c, "[data-here-basis]") == ASKING_KO
        # 주소 답이어도 같은 토큰으로 다시 묻는다
        load(
            c,
            srv,
            {"status": st, "here": address_answer(["build-01"])},
            storage={"rcm.token": "tok-alice"},
        )
        before = c.eval("window.__stub.calls.here")
        c.eval("window.__stub.whoamiMode = 'neterr'")
        c.eval(
            "window.dispatchEvent(new StorageEvent('storage', {key: 'rcm.token', newValue: 'tok-alice'}))"
        )
        wait(c, f"window.__stub.calls.here > {before}")
        assert c.page_errors() == []


def test_wb61_a_throwing_exchange_does_not_blank_the_page(tmp_path, srv):
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-throw", window="1240,1400") as c:
        load(
            c,
            srv,
            {"status": st},
            storage={"rcm.token": "tok-alice"},
            exchange="throw",
            query=f"?poll=1&lang=ko#/token/{TICKET}",
        )
        assert text(c, "[data-here-basis]") == UNKNOWN_KO
        assert c.eval("localStorage.getItem('rcm.token')") == "tok-alice"
        assert c.page_errors() == []
        # 시작 사슬 안에서 무엇이 던져도(여기서는 새 토큰의 확인이 그 자리에서 던진다) 화면은 나온다
        load(
            c,
            srv,
            {"status": st, "whoamiThrowFor": ["tok-T"]},
            exchange="tok-T",
            query=f"?poll=1&lang=ko#/token/{TICKET}",
        )
        assert text(c, "[data-here-basis]") == UNKNOWN_KO
        assert c.page_errors() == []


def test_wb13_the_all_clear_is_marked_last_known_after_the_connection_is_lost(tmp_path, srv):
    other = [
        row_like(
            822,
            reason="check_failed",
            target_worker="linux-01",
            placement="capable",
            requester={"name": "bob-desk", "label": "bob"},
        )
    ]
    st = multi_doc(queue=other)
    with HostChrome(tmp_path / "chrome-lost", window="1240,1400") as c:
        load(c, srv, {"status": st}, storage={"rcm.computer": "worker:build-01"}, freeze=GEN_MS)
        assert "이 컴퓨터는 확인할 작업이 없습니다" in text(c, "[data-stuck]")
        assert "마지막으로 알던 값" not in text(c, "[data-stuck]")
        c.eval("window.__stub.statusMode = 'neterr'; window.__stub.clock += 31000")
        c.eval("(() => { const b = document.querySelector('#live-btn'); b.click(); b.click(); })()")
        wait(
            c,
            "document.querySelector('#banner-lost') && !document.querySelector('#banner-lost').hidden",
        )
        stuck = text(c, "[data-stuck]")
        assert "마지막으로 알던 값" in stuck and "이 컴퓨터는 확인할 작업이 없습니다" in stuck, (
            stuck
        )
        assert c.page_errors() == []


def test_wb35_the_dialog_arrows_only_move_and_enter_saves(tmp_path, srv):
    st = multi_doc()
    key = lambda c, name, code, vk, text="": c.call(  # noqa: E731
        "Input.dispatchKeyEvent",
        {"type": "keyDown", "key": name, "code": code, "windowsVirtualKeyCode": vk, "text": text},
    )
    with HostChrome(tmp_path / "chrome-keys", window="1240,1400") as c:
        load(
            c,
            srv,
            {"status": st},
            storage={"rcm.token": "tok-alice", "rcm.computer": "main:main-01"},
        )
        c.eval("document.querySelector('#computer-btn').click()")
        assert c.eval("document.activeElement.dataset.computerValue") == "main:main-01"
        key(c, "ArrowDown", "ArrowDown", 40)
        key(c, "ArrowDown", "ArrowDown", 40)
        # 화살표는 초점만 옮긴다 — 저장도 닫기도 하지 않는다
        assert c.eval("localStorage.getItem('rcm.computer')") == "main:main-01"
        assert c.eval("document.querySelector('#computer-dialog').open") is True
        moved = c.eval("document.activeElement.dataset.computerValue")
        assert moved not in (None, "main:main-01"), moved
        # Esc 는 아무것도 바꾸지 않는다
        key(c, "Escape", "Escape", 27)
        wait(c, "!document.querySelector('#computer-dialog').open")
        assert c.eval("localStorage.getItem('rcm.computer')") == "main:main-01"
        # Enter 가 저장한다
        c.eval("document.querySelector('#computer-btn').click()")
        key(c, "ArrowDown", "ArrowDown", 40)
        want = c.eval("document.activeElement.dataset.computerValue")
        key(c, "Enter", "Enter", 13, "\r")
        wait(c, "!document.querySelector('#computer-dialog').open")
        assert c.eval("localStorage.getItem('rcm.computer')") == (want or None)
        assert c.page_errors() == []


def test_wb36_the_dialog_checks_the_chosen_computer_and_names_all_its_workers(tmp_path, srv):
    lanes = [
        lane(None, 1, "idle"),
        lane("build-01", 1, "held", host_key="hk-x"),
        lane("build-02", 1, "idle", host_key="hk-x"),
    ]
    st = multi_doc(lanes=lanes, hosts=[sample("main-01", "local", 10)])
    probe = """(() => ({
      checked: [...document.querySelectorAll('#computer-dialog [aria-checked="true"]')].map((e) => e.dataset.computerValue),
      text: document.querySelector('#computer-dialog').textContent.replace(/\\s+/g, ' ')}))()"""
    with HostChrome(tmp_path / "chrome-dialog", window="1240,1400") as c:
        # 같은 컴퓨터의 둘째 워커를 골랐다 — 그 컴퓨터가 체크된다. 레인이 보류면 「부하로 대기」
        load(c, srv, {"status": st}, storage={"rcm.computer": "worker:build-02"})
        assert text(c, "[data-here-basis]") == "이 컴퓨터: build-01 · build-02"
        c.eval("document.querySelector('#computer-btn').click()")
        got = c.eval(probe)
        assert got["checked"] == ["worker:build-01"], got
        assert "부하로 대기" in got["text"], got
        # 목록에 없는 것을 골랐다 — 「자동」이 체크된다
        load(c, srv, {"status": st}, storage={"rcm.computer": "worker:ghost"})
        c.eval("document.querySelector('#computer-btn').click()")
        assert c.eval(probe)["checked"] == [""]
        assert c.page_errors() == []


def test_wb5_wb6_the_host_cell_says_why_a_computer_has_no_numbers(tmp_path, srv):
    local = [sample("main-01", "local", 10)]
    down = multi_doc(
        lanes=[lane(None, 1, "idle"), lane("build-01", 1, "down")], hosts=copy.deepcopy(local)
    )
    nosample = multi_doc(
        lanes=[lane(None, 1, "idle"), lane("build-01", 1, "idle")], hosts=copy.deepcopy(local)
    )
    stale = multi_doc(lanes=[lane(None, 1, "idle"), lane("build-01", 1, "idle")])
    stale["pools"][0]["hosts"][1]["stale"] = True
    unreadable = multi_doc(lanes=[lane(None, 1, "idle"), lane("build-01", 1, "idle")])
    unreadable["pools"][0]["hosts"] = None
    unreadable["pools"][0]["hosts_error"] = "sampler: boom"
    with HostChrome(tmp_path / "chrome-wb5", window="1240,1400") as c:
        seen = {}
        for name, doc in (
            ("down", down),
            ("nosample", nosample),
            ("stale", stale),
            ("unreadable", unreadable),
        ):
            load(c, srv, {"status": doc}, storage={"rcm.computer": "worker:build-01"})
            seen[name] = (
                text(c, "[data-pressure]"),
                text(c, "[data-host-lab]"),
                c.eval("!!document.querySelector('[data-pressure] .stale-badge')"),
            )
        assert "연결 끊김 — 다시 연결되면 채워집니다" in seen["down"][0]
        assert seen["down"][1] == "호스트 부하 · build-01"
        assert (
            "호스트: 아직 측정값이 없습니다" in seen["nosample"][0]
            and "CPU" not in seen["nosample"][0]
        )
        assert seen["stale"][2] is True and "CPU 90%" in seen["stale"][0]
        assert "호스트: 읽지 못함" in seen["unreadable"][0]
        assert all("CPU 10%" not in v[0] for v in seen.values()), seen
        assert c.page_errors() == []


def test_wb60_a_hung_ask_is_abandoned_and_a_bad_body_is_an_http_failure(tmp_path, srv):
    st = multi_doc(lanes=[lane(None, 1, "idle"), lane("build-01", 1, "idle")])
    with HostChrome(tmp_path / "chrome-abort", window="1240,1400") as c:
        # 멈춘 요청은 시한 뒤에 끊긴다 — 그 뒤의 다시 묻기가 막히지 않는다
        load(c, srv, {"status": st, "hereMode": "hang"}, hereTimeoutMs=400)
        wait(c, "(window.__stub.aborted || 0) >= 1")
        c.eval(
            f"window.__stub.hereMode = 'ok'; window.__stub.here = {json.dumps(address_answer(['build-01']))}"
        )
        refetch(c, st)
        wait(
            c,
            "document.querySelector('[data-here-basis]').textContent === '이 컴퓨터: build-01(추정)'",
        )
        # 200 인데 JSON 이 아니면 HTTP 실패와 같다 — 다음 문서마다 다시 묻지 않는다
        load(c, srv, {"status": st, "hereMode": "badjson"})
        assert text(c, "[data-here-basis]") == UNKNOWN_KO
        calls = c.eval("window.__stub.calls.here")
        refetch(c, st)
        refetch(c, st)
        assert c.eval("window.__stub.calls.here") == calls
        assert c.page_errors() == []


def test_wb55_the_host_label_keeps_one_line_as_the_sample_ages(tmp_path, srv):
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-age", window="500,900") as c:
        for width in (320, 360):
            c.viewport(width, 900, mobile=True)
            # 모름: 주인은 「main-01(서버)」 — 영어가 더 길다
            load(c, srv, {"status": st}, freeze=GEN_MS, query="?poll=1&lang=en")
            c.eval("document.querySelector('#live-btn').click()")
            heights = []
            for secs in (30, 700, 3700, 90000):
                before = text(c, "[data-host-lab]")
                c.eval(f"window.__stub.clock = {GEN_MS} + {secs} * 1000")
                wait(
                    c,
                    "document.querySelector('[data-host-lab]').textContent"
                    f".replace(/\\s+/g, ' ').trim() !== {json.dumps(before)}",
                )
                heights.append(
                    c.eval(
                        "document.querySelector('[data-host-lab]').getBoundingClientRect().height"
                    )
                )
            assert max(heights) - min(heights) <= 1, (width, heights)
        assert c.page_errors() == []


# ── 격리 검토 2라운드의 지적(batch-3) ─────────────────────────────────────────────


def test_wb46_a_late_whoami_does_not_bring_back_a_forgotten_token(tmp_path, srv):
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-forget", window="1240,1400") as c:
        # (a) 이 탭: 토큰 대화상자로 넣은 토큰의 확인이 늦다 — 그 사이에 「토큰 잊기」
        load(c, srv, {"status": st, "whoamiHold": ["tok-alice"]})
        c.eval(
            "document.querySelector('#tok-btn').click();"
            "document.querySelector('#tok-input').value = 'tok-alice';"
            "document.querySelector('#tok-dialog form').requestSubmit()"
        )
        c.eval(
            "document.querySelector('#tok-btn').click(); document.querySelector('[data-tok-forget]').click()"
        )
        c.eval("window.__stub.releaseWhoami('tok-alice')")
        wait(c, "(window.__stub.delivered || []).includes('tok-alice')")
        c.frames(3)
        assert c.eval("localStorage.getItem('rcm.token')") is None
        assert "alice" not in text(c, "#tok-btn")
        # (b) 다른 탭이 토큰을 잊었다(저장소 이벤트) — 이 탭의 늦은 확인이 저장소에 되돌려 쓰지 않는다
        load(c, srv, {"status": st, "whoamiHold": ["tok-alice"]})
        c.eval(
            "localStorage.setItem('rcm.token', 'tok-alice');"
            "window.dispatchEvent(new StorageEvent('storage', {key: 'rcm.token', newValue: 'tok-alice'}))"
        )
        c.eval(
            "localStorage.removeItem('rcm.token');"
            "window.dispatchEvent(new StorageEvent('storage', {key: 'rcm.token', newValue: null}))"
        )
        c.eval("window.__stub.releaseWhoami('tok-alice')")
        wait(c, "(window.__stub.delivered || []).includes('tok-alice')")
        c.frames(3)
        assert c.eval("localStorage.getItem('rcm.token')") is None
        assert "alice" not in text(c, "#tok-btn")
        assert c.page_errors() == []


def test_wb60_a_stalled_body_is_a_network_error_and_keeps_the_known_computer(tmp_path, srv):
    up = multi_doc(lanes=[lane(None, 1, "idle"), lane("build-01", 1, "idle")])
    down = multi_doc(lanes=[lane(None, 1, "idle"), lane("build-01", 1, "down")])
    with HostChrome(tmp_path / "chrome-stall", window="1240,1400") as c:
        load(c, srv, {"status": up, "here": address_answer(["build-01"])}, hereTimeoutMs=400)
        assert text(c, "[data-here-basis]") == "이 컴퓨터: build-01(추정)"
        # 워커가 끊겨 다시 묻는데 서버가 머리글만 보내고 본문에서 멈춘다
        c.eval("window.__stub.hereMode = 'stallbody'")
        before = c.eval("window.__stub.calls.here")
        refetch(c, down)
        wait(c, f"window.__stub.calls.here > {before} && (window.__stub.aborted || 0) >= 1")
        c.frames(3)
        # 알던 컴퓨터를 지우지 않는다
        assert text(c, "[data-here-basis]") == "이 컴퓨터: build-01(추정)"
        # 다음 상태 문서에서 다시 묻는다(같은 워커 집합이어도)
        c.eval("window.__stub.hereMode = 'ok'")
        calls = c.eval("window.__stub.calls.here")
        refetch(c, down)
        wait(c, f"window.__stub.calls.here > {calls}")
        assert c.page_errors() == []


def test_wb61_a_ticket_drops_the_old_answer_and_asks_at_once(tmp_path, srv):
    st = multi_doc()
    tokens = {**TOKENS, "tok-T": {"name": "build-01-client", "admin": False, "kind": "client"}}
    with HostChrome(tmp_path / "chrome-ticket-gap", window="1240,1400") as c:
        # 로그인 링크를 받은 탭: 새 토큰의 확인이 끝나기 전에 옛 토큰의 컴퓨터를 이름표에 쓰지 않는다
        load(
            c,
            srv,
            {
                "status": st,
                "tokens": tokens,
                "hereByToken": {"tok-alice": token_answer(["build-01"], guess=True)},
                "whoamiDelay": {},
            },
            storage={"rcm.token": "tok-alice"},
            exchange="tok-T",
        )
        assert text(c, "[data-here-basis]") == "이 컴퓨터: build-01(추정)"
        c.eval("window.__stub.hereMode = 'hang'; window.__stub.whoamiHold = ['tok-T']")
        before = c.eval("window.__stub.calls.here")
        c.eval(f"window.rcm.applyLoginTicket({json.dumps(TICKET)})")
        assert text(c, "[data-here-basis]") == ASKING_KO
        # 확인(시한 없음)이 끝나기를 기다리지 않고 새 토큰으로 바로 묻는다. 옛 이름도 머리에 남지 않는다
        assert c.eval("window.__stub.calls.here") == before + 1
        assert c.eval("window.__stub.hereTokens.slice(-1)[0]") == "tok-T"
        assert "alice" not in text(c, "#tok-btn")
        c.eval("window.__stub.releaseWhoami('tok-T')")
        wait(c, "(window.__stub.delivered || []).includes('tok-T')")
        c.eval("window.__stub.release()")
        assert c.page_errors() == []


def test_wb61_a_rejected_start_still_gets_status_without_the_ten_second_poll(tmp_path, srv):
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-start-reject", window="1240,1400") as c:
        # 10 초 폴링을 삼킨 페이지: 시작 사슬이 거절돼도 복구 길이 직접 상태를 받아야 화면이 나온다
        load(
            c,
            srv,
            {"status": st, "whoamiThrowFor": ["tok-T"]},
            storage={"rcm.token": None},
            exchange="tok-T",
            query=f"?poll=1&lang=ko#/token/{TICKET}",
            noPoll=True,
        )
        assert text(c, "[data-here-basis]") == UNKNOWN_KO
        assert c.page_errors() == []


def test_wb35_space_picks_and_the_options_have_a_group_name_and_full_titles(tmp_path, srv):
    lanes = [lane(None, 1, "idle"), lane("w" * 40, 1, "idle")]
    st = multi_doc(lanes=lanes, hosts=[sample("main-01", "local", 10)])
    with HostChrome(tmp_path / "chrome-space", window="1240,1400") as c:
        load(c, srv, {"status": st}, storage={"rcm.computer": "main:main-01"})
        c.eval("document.querySelector('#computer-btn').click()")
        # 묶음의 이름은 대화상자의 제목이고, 꾸미는 기호는 읽기에 들어가지 않는다
        got = c.eval(
            """(() => { const g = document.querySelector('[data-computer-list]');
              const o = document.querySelector('[data-computer-value]');
              return {labelled: g.getAttribute('aria-labelledby'),
                content: getComputedStyle(o, '::before').content,
                titles: [...document.querySelectorAll('[data-computer-value]')].map((e) => e.title)}; })()"""
        )
        assert got["labelled"] == "computer-dialog-title", got
        assert '/ ""' in got["content"], got
        assert "w" * 40 in got["titles"], got["titles"]
        # Space 도 고른다(키를 뗄 때)
        c.call(
            "Input.dispatchKeyEvent",
            {
                "type": "keyDown",
                "key": "ArrowDown",
                "code": "ArrowDown",
                "windowsVirtualKeyCode": 40,
            },
        )
        want = c.eval("document.activeElement.dataset.computerValue")
        for kind in ("keyDown", "keyUp"):
            c.call(
                "Input.dispatchKeyEvent",
                {
                    "type": kind,
                    "key": " ",
                    "code": "Space",
                    "windowsVirtualKeyCode": 32,
                    "text": " ",
                },
            )
        wait(c, "!document.querySelector('#computer-dialog').open")
        assert c.eval("localStorage.getItem('rcm.computer')") == want
        assert c.page_errors() == []


def test_wb46_an_old_tokens_late_401_does_not_cancel_the_check_of_a_new_one(tmp_path, srv):
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-late-401", window="1240,1400") as c:
        load(c, srv, {"status": st}, storage={"rcm.token": "tok-alice"})
        # 옛 토큰으로 보낸 상태 요청이 날고 있다(거절될 것이다). 그 사이 다른 탭이 새 토큰을 쓴다.
        # 이 탭이 토큰을 지우면(`removeItem`) 새 토큰을 쓴 탭이 저장소 이벤트로 그 확인을 접는다 — 지우면 안 된다
        c.eval(
            "window.__removed = []; const rm = Storage.prototype.removeItem;"
            "Storage.prototype.removeItem = function (k) {"
            " if (k === 'rcm.token') window.__removed.push(k); return rm.call(this, k); };"
        )
        c.eval(
            "window.__stub.statusRejectFor = 'tok-alice';"
            "(() => { const b = document.querySelector('#live-btn'); b.click(); b.click(); })()"
        )
        c.eval(
            "localStorage.setItem('rcm.token', 'tok-bc');"
            "window.dispatchEvent(new StorageEvent('storage', {key: 'rcm.token', newValue: 'tok-bc'}))"
        )
        wait(c, "(window.__stub.heldStatus || []).length >= 1")
        # 거절을 시험이 풀어 준다 — 새 토큰이 이미 들어온 뒤의 옛 토큰의 401
        c.eval("window.__stub.releaseStatus()")
        wait(c, "(window.__stub.statusRejected || 0) >= 1")
        wait(c, "window.__stub.whoamiTokens.includes('tok-bc')")
        c.frames(3)
        assert c.eval("window.__removed") == []
        assert c.eval("localStorage.getItem('rcm.token')") == "tok-bc"
        assert "build-01-client" in text(c, "#tok-btn")
        assert c.page_errors() == []


def test_wb46_two_token_changes_in_a_row_still_ask_for_the_last_one(tmp_path, srv):
    st = multi_doc()
    with HostChrome(tmp_path / "chrome-two-changes", window="1240,1400") as c:
        load(
            c,
            srv,
            {"status": st, "hereByToken": {"tok-bc": token_answer(["build-01"])}},
            storage={"rcm.token": "tok-bc"},
        )
        before = c.eval("window.__stub.calls.here")
        # 확인이 둘 다 늦고 첫 물음에는 답이 안 온다 — 마지막 토큰은 그래도 물어야 한다
        c.eval(
            "window.__stub.hereMode = 'hang';window.__stub.whoamiHold = ['tok-alice', 'tok-admin'];"
        )
        for tok in ("tok-alice", "tok-admin"):
            c.eval(
                f"localStorage.setItem('rcm.token', '{tok}');"
                f"window.dispatchEvent(new StorageEvent('storage', {{key: 'rcm.token', newValue: '{tok}'}}))"
            )
        assert c.eval("window.__stub.calls.here") == before + 2
        assert c.eval("window.__stub.hereTokens.slice(-1)[0]") == "tok-admin"
        c.eval(
            "window.__stub.releaseWhoami('tok-alice'); window.__stub.releaseWhoami('tok-admin');"
            "window.__stub.release(); window.__stub.release()"
        )
        assert c.page_errors() == []


def test_wb35_the_marks_have_a_fallback_for_browsers_without_alt_text_content():
    css = (ROOT.parent / "src" / "remote_ci_monitor" / "web" / "style.css").read_text(
        encoding="utf-8"
    )
    assert 'content: "○"; content: "○" / "";' in css
    assert 'content: "●"; content: "●" / "";' in css


def test_wb61_a_ticket_clears_the_rejected_mark_while_the_new_token_is_checked(tmp_path, srv):
    st = multi_doc()
    tokens = {k: v for k, v in TOKENS.items() if k != "tok-alice"}  # 옛 토큰은 거절된다
    with HostChrome(tmp_path / "chrome-bad-mark", window="1240,1400") as c:
        for outcome in ("401", "network"):
            stub = {"status": st, "tokens": tokens, "whoamiDelay": {}}
            if outcome == "network":
                stub["whoamiFailFor"] = ["tok-T"]
            load(c, srv, stub, storage={"rcm.token": "tok-alice"}, exchange="tok-T")
            rejected = c.eval("window.rcmI18n.t('ko', 'token.bad_button')")
            unverified = c.eval("window.rcmI18n.t('ko', 'token.unverified')")
            assert rejected in text(c, "#tok-btn"), outcome
            if outcome == "401":
                c.eval("window.__stub.whoamiHold = ['tok-T']")
            c.eval(f"window.rcm.applyLoginTicket({json.dumps(TICKET)})")
            if outcome == "401":
                # 새 토큰을 확인하는 동안: 거절됐다고 하지 않고 「확인 전」이라 한다
                assert rejected not in text(c, "#tok-btn")
                assert unverified in text(c, "#tok-btn")
                c.eval("window.__stub.releaseWhoami('tok-T')")
                wait(c, "(window.__stub.delivered || []).includes('tok-T')")
                c.frames(3)
                assert rejected in text(c, "#tok-btn")  # 확인이 401 로 끝났다
                assert c.eval("localStorage.getItem('rcm.token')") is None
            else:
                wait(c, "window.__stub.whoamiTokens.includes('tok-T')")
                c.frames(3)
                # 네트워크로 끝난 확인: 토큰은 남고 「확인 전」이다
                assert unverified in text(c, "#tok-btn")
                assert rejected not in text(c, "#tok-btn")
                assert c.eval("localStorage.getItem('rcm.token')") == "tok-T"
        assert c.page_errors() == []
