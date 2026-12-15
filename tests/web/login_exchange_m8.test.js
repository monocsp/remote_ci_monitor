"use strict";
// M8 PR3 — 설치 링크의 로그인 표를 토큰과 바꾸는 본체(`makeLoginExchange`, docs/m8-workplan.md §4.16).
//
// 잠그는 것:
// - 값이 `^lt-[A-Za-z0-9_-]{43}$` 가 아니면 요청을 보내지 않고 null 이다(IN128 셋째).
// - `POST /api/login` 에 `{ticket}` 만 싣고 `Authorization` 은 싣지 않으며 저장된 토큰을 건드리지
//   않는다. 200 `{token, name}` 이면 토큰만 돌려준다(IN128 · IN156).
// - 403 · 네트워크 오류 · 토큰 없는 200 은 null 이고 실패 갈래(토큰 칸 · `login.used`)가 한 번 불린다.
// - 시한은 8초 하나이고 넘으면 요청을 끊는다(IN167). 시험은 가짜 시계를 손으로 민다.
// - `window.rcmLoginApi` 가 있으면 요청 없이 그것이 답한다(IN156 d, M12 의 끼움 자리).

const { test, describe, afterEach } = require("node:test");
const assert = require("node:assert/strict");
const { load } = require("./helpers");

const rcm = load();
const GOOD = "lt-" + "A".repeat(43);
const TOKEN = "T".repeat(43);

function make(fetchFn, clock, fail) {
  assert.equal(typeof rcm.makeLoginExchange, "function", "rcm.makeLoginExchange is missing");
  return rcm.makeLoginExchange(fetchFn, clock, fail);
}

// 손으로 미는 시계 — 걸린 타이머를 모아 두었다가 시험이 돌린다
function fakeClock() {
  const timers = [];
  return {
    timers,
    set(fn, ms) { const h = { fn, ms, cleared: false }; timers.push(h); return h; },
    clear(h) { h.cleared = true; },
    fire() { timers.filter((t) => !t.cleared).forEach((t) => { t.cleared = true; t.fn(); }); },
  };
}

function reply(status, body) {
  return Promise.resolve({ ok: status >= 200 && status < 300, status, json: () => Promise.resolve(body) });
}

afterEach(() => { delete globalThis.rcmLoginApi; });

describe("makeLoginExchange", () => {
  test("a value that is not a login ticket sends nothing and gives null (IN128)", async () => {
    let calls = 0;
    const ex = make(() => { calls += 1; return reply(200, { token: TOKEN, name: "x" }); }, fakeClock());
    for (const bad of ["", "lt-short", TOKEN, "LT-" + "A".repeat(43), GOOD + "x", "lt-" + "A".repeat(42) + "!", null]) {
      assert.equal(await ex(bad), null, String(bad));
    }
    assert.equal(calls, 0);
  });

  test("a good ticket posts {ticket} without Authorization and returns only the token (IN128)", async () => {
    const seen = [];
    const clock = fakeClock();
    const ex = make((url, opts) => { seen.push([url, opts]); return reply(200, { token: TOKEN, name: "w-web" }); }, clock);
    assert.equal(await ex(GOOD), TOKEN);
    assert.equal(seen.length, 1);
    const [url, opts] = seen[0];
    assert.equal(url, "/api/login");
    assert.equal(opts.method, "POST");
    assert.deepEqual(JSON.parse(opts.body), { ticket: GOOD });
    const headers = Object.fromEntries(Object.entries(opts.headers || {}).map(([k, v]) => [k.toLowerCase(), v]));
    assert.equal(headers.authorization, undefined);
    assert.equal(clock.timers.length, 1);
    assert.equal(clock.timers[0].ms, 8000);
    assert.equal(clock.timers[0].cleared, true, "the deadline timer is cleared once the answer came");
  });

  test("a refusal gives null, calls the failure branch once and never touches the stored token (IN156 b)", async () => {
    const stored = { "rcm.token": "alice-token" };
    const writes = [];
    globalThis.localStorage = {
      getItem: (k) => (k in stored ? stored[k] : null),
      setItem: (k, v) => { writes.push(["set", k]); stored[k] = v; },
      removeItem: (k) => { writes.push(["remove", k]); delete stored[k]; },
    };
    try {
      let failed = 0;
      const ex = make(() => reply(403, { code: "ticket_bad" }), fakeClock(), () => { failed += 1; });
      assert.equal(await ex(GOOD), null);
      assert.equal(failed, 1);
      assert.equal(stored["rcm.token"], "alice-token");
      assert.deepEqual(writes, []);
      assert.equal(rcm.LOGIN_EXCHANGE_MS, 8000);
    } finally {
      delete globalThis.localStorage;
    }
  });

  test("a network error gives null and calls the failure branch once", async () => {
    let failed = 0;
    const ex = make(() => Promise.reject(new TypeError("network down")), fakeClock(), () => { failed += 1; });
    assert.equal(await ex(GOOD), null);
    assert.equal(failed, 1);
  });

  test("a 200 without a token is a refusal too", async () => {
    let failed = 0;
    const ex = make(() => reply(200, { name: "x" }), fakeClock(), () => { failed += 1; });
    assert.equal(await ex(GOOD), null);
    assert.equal(failed, 1);
  });

  test("the answer is not an object: still null, not a crash", async () => {
    let failed = 0;
    const ex = make(() => reply(200, null), fakeClock(), () => { failed += 1; });
    assert.equal(await ex(GOOD), null);
    assert.equal(failed, 1);
  });

  test("a fetch that never answers ends at one 8000 ms timer and aborts the request (IN167)", async () => {
    const clock = fakeClock();
    let signal = null;
    let failed = 0;
    const ex = make((url, opts) => { signal = opts.signal; return new Promise(() => {}); }, clock, () => { failed += 1; });
    let done = false;
    const result = ex(GOOD).then((v) => { done = true; return v; });
    await new Promise((r) => setImmediate(r));
    assert.equal(clock.timers.length, 1);
    assert.equal(clock.timers[0].ms, 8000);
    assert.equal(done, false, "not finished before the timer runs");
    assert.equal(signal.aborted, false);
    clock.fire();
    assert.equal(await result, null);
    assert.equal(signal.aborted, true);
    assert.equal(failed, 1);
  });

  test("an answer after the deadline changes nothing", async () => {
    const clock = fakeClock();
    let release = null;
    let failed = 0;
    const ex = make(() => new Promise((res) => { release = res; }), clock, () => { failed += 1; });
    const result = ex(GOOD);
    await new Promise((r) => setImmediate(r));
    clock.fire();
    assert.equal(await result, null);
    release({ ok: true, status: 200, json: () => Promise.resolve({ token: TOKEN, name: "x" }) });
    await new Promise((r) => setImmediate(r));
    assert.equal(failed, 1, "the failure branch ran once, not twice");
  });

  test("window.rcmLoginApi answers first and no request is sent (IN156 d)", async () => {
    let calls = 0;
    const asked = [];
    globalThis.rcmLoginApi = { exchange: (v) => { asked.push(v); return Promise.resolve(TOKEN); } };
    const ex = make(() => { calls += 1; return reply(200, { token: "other", name: "x" }); }, fakeClock());
    assert.equal(await ex(GOOD), TOKEN);
    assert.deepEqual(asked, [GOOD]);
    assert.equal(calls, 0);
  });
});
