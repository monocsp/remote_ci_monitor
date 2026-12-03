"use strict";
// 연결된 기기 절과 삭제 다이얼로그(M5z PR3) — 순수 함수. docs/m5z-workplan.md §4.2 · §4.3 · §4.8.
// 화면 배선은 tests/test_web_browser_devices.py 가 진짜 Chrome 으로 본다.
//
// 잠그는 것:
// - 못 읽은 목록은 실패 줄 하나이고 빈 목록이 아니다.
// - 상태 낱말은 이미 쓰는 것을 그대로 쓰고 새것은 셋이다. 모르는 상태는 받은 글자 그대로다.
// - 「삭제 중」 줄의 글은 `closes_in_seconds` 하나로 정한다.
// - 확인이 보내는 본문은 그린 줄의 값이다.
// - 삭제 요청의 답과 다시 읽은 목록을 어떻게 읽는지 — 모르는 것을 지워졌다거나 지우는 중이라고 하지 않는다.
// - 확인을 누를 수 있는 때.

const { test, describe } = require("node:test");
const assert = require("node:assert/strict");
const { load, NOW, TZ, fromNow } = require("./helpers");

const rcm = load();
const CONNECTED = "2026-09-01T09:00:00.123456Z";
const LATER = "2026-09-04T00:20:30.654321Z";

// 함수가 아직 없으면 TypeError 가 아니라 단언으로 빨개지게 한다
function N(name) {
  assert.equal(typeof rcm.nearby[name], "function", "rcm.nearby." + name + " is missing");
  return rcm.nearby[name];
}
function job(id, patch) {
  return Object.assign({ id: id, preset: "gate", state: "running", requester: "mbp", joiners: 1, irreversible: false }, patch || {});
}
function dev(patch) {
  return Object.assign({
    name: "build-01", kind: "worker", state: "idle", pool: "linux", bound_pool: "linux", paired: true,
    paired_host: "build-01", connected_at: CONNECTED, last_seen_at: fromNow(-2), lanes: 2, jobs: [], targeted: [],
    requested: [], holds: [], pool_waiting: null, closes_in_seconds: null, removing: null,
  }, patch || {});
}
function doc() { return { v: 1, generated_at: fromNow(0), devices: Array.prototype.slice.call(arguments) }; }
function text(html) { return html.replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/\s+/g, " ").trim(); }
function row(d, lang) { return N("deviceRowHtml")(d, lang || "ko", TZ, NOW); }
function dialog(d, lang) { return N("deviceDialogHtml")(d, lang || "ko", TZ, NOW); }
function list(d, err, lang) { return N("devicesHtml")(d, err, lang || "ko", TZ, NOW); }

describe("the list", () => {
  test("a failure is one line with the reason; unread, empty and failed are three different things", () => {
    const failed = list(null, { ok: false, status: 500, body: { error: "database is locked" } });
    assert.match(text(failed), /^연결된 기기 목록을 읽지 못했습니다: database is locked$/);
    assert.doesNotMatch(failed, /data-devices-empty|data-device=|<button/);
    const loading = list(null, null);
    assert.match(loading, /data-devices-loading/);
    assert.doesNotMatch(loading, /data-devices-empty|data-devices-failed/);
    const empty = list(doc(), null);
    assert.match(empty, /data-devices-empty/);
    assert.match(text(empty), /연결된 기기가 없습니다/);
  });
  test("the states use the words of the page, three new ones, and an unknown state as it came", () => {
    const words = { idle: "대기", busy: "진행 중", down: "끊김", held: "부하로 대기", unregistered: "등록된 서비스 없음",
      revoked: "토큰 폐기됨", removing: "삭제 중", hibernating: "hibernating" };
    Object.keys(words).forEach((s) => {
      const m = /data-device-state="([^"]*)"[^>]*>([^<]*)</.exec(row(dev({ state: s })));
      assert.ok(m, s);
      assert.deepEqual([m[1], m[2]], [s, words[s]]);
    });
  });
  test("a pool that differs from the token's is said with both names", () => {
    const both = text(row(dev({ pool: "default", bound_pool: "linux" })));
    assert.match(both, /default \(토큰은 linux\)/);
    assert.doesNotMatch(text(row(dev())), /토큰은/);
    assert.doesNotMatch(text(row(dev({ bound_pool: null }))), /토큰은/);
  });
  test("a client row shows the jobs it asked for; a long list is folded", () => {
    const ids = [900, 901, 902, 903, 904, 905, 906].map((i) => job(i));
    const t = text(row(dev({ kind: "client", state: null, pool: null, bound_pool: null, last_seen_at: null, requested: ids })));
    assert.match(t, /맡긴 작업 #900 · #901 · #902 · #903 · #904 \+2/);
  });
  test("with the page's clock unknown the age is counted from the answer's own time", () => {
    const h = N("devicesHtml")(doc(dev()), null, "ko", TZ, NaN);
    assert.match(text(h), /마지막 소식 2s 전/);
    assert.match(text(h), /연결한 때 Sep 1 · 18:00/);
  });
  test("a row without a name draws and offers no button", () => {
    const h = row({ kind: "worker" });
    assert.doesNotMatch(h, /<button/);
    assert.doesNotMatch(text(h), /undefined|null|NaN/);
  });
});

describe("a row being removed", () => {
  const removing = { by: "admin", at: fromNow(-5) };
  test("closes_in_seconds alone picks the sentence", () => {
    const wait = text(row(dev({ state: "removing", removing: removing, jobs: [job(812)] })));
    assert.match(wait, /취소 확인을 기다립니다/);
    assert.doesNotMatch(wait, /닫히기를/);
    [240, 0].forEach((s) => {
      const t = text(row(dev({ state: "removing", removing: removing, jobs: [job(812)], closes_in_seconds: s })));
      assert.match(t, /취소를 전할 수 없는 작업이 닫히기를 기다립니다/);
      assert.match(t, s ? /4m 00s/ : /\b0s/);
      assert.doesNotMatch(t, /취소 확인을/);
    });
  });
  test("either the state or the mark means removing — no button", () => {
    assert.doesNotMatch(row(dev({ state: "removing" })), /<button/);
    assert.doesNotMatch(row(dev({ removing: removing })), /<button/);
  });
});

describe("the dialog", () => {
  test("one job: number, preset, state, requester, joiners, irreversible", () => {
    const h = dialog(dev({ state: "busy", jobs: [job(812, { irreversible: true })], targeted: [job(830, { state: "queued", joiners: 0 })] }));
    const items = h.match(/<li data-device-job="\d+">.*?<\/li>/g).map(text);
    assert.deepEqual(items, ["#812 gate · 진행 중 · mbp · 합류 1명 · 되돌릴 수 없음", "#830 gate · 대기 · mbp · 합류 0명"]);
    assert.match(text(h), /작업 2개를 모두 취소/);
    assert.doesNotMatch(text(h), /맡긴 작업이 없습니다/);
  });
  test("what the server did not count is a dash, not 0", () => {
    const h = dialog(dev({ jobs: [job(812, { joiners: null, requester: null, preset: null })] }));
    assert.match(text(h), /#812 — · 진행 중 · — · 합류 —/);
  });
  test("no job: the sentence and the plain button", () => {
    assert.match(text(dialog(dev())), /맡긴 작업이 없습니다/);
    assert.equal(N("deviceGoText")(dev(), "ko"), "삭제");
    assert.equal(N("deviceGoText")(dev({ jobs: [job(1)] }), "ko"), "모두 취소하고 삭제");
    assert.equal(N("deviceGoText")(dev({ targeted: [job(1)] }), "ko"), "모두 취소하고 삭제");
  });
  test("a client's own jobs are listed as going on and are not in the body", () => {
    const c = dev({ kind: "client", state: null, requested: [job(900)] });
    const h = dialog(c);
    assert.match(text(h), /맡긴 작업은 그대로 돕니다/);
    assert.match(h, /data-device-requested="900"/);
    assert.doesNotMatch(h, /data-device-job=/);
    assert.doesNotMatch(text(h), /맡긴 작업이 없습니다/);
    assert.equal(N("deviceGoText")(c, "ko"), "삭제");
    assert.deepEqual(N("deviceRemoveBody")(c).jobs, []);
  });
  test("how to connect the name again is always there, with the words of the connect dialog", () => {
    [dev(), dev({ jobs: [job(812)] }), dev({ kind: "client", state: null })].forEach((d) => {
      assert.match(text(dialog(d)), /「같은 이름의 토큰을 바꿉니다」/);
      assert.match(text(dialog(d, "en")), /Replace the token with this name/);
    });
  });
});

describe("what the confirm sends", () => {
  test("the three keys of the drawn row, running and targeted jobs once each", () => {
    const b = N("deviceRemoveBody")(dev({ jobs: [job(812), job(815)], targeted: [job(815), job(830)], requested: [job(900)] }));
    assert.deepEqual(b, { name: "build-01", connected_at: CONNECTED, jobs: [812, 815, 830] });
  });
  test("a row that lost a key of the contract cannot be asked about", () => {
    const ok = N("deviceUsable");
    assert.equal(ok(dev()), true);
    [null, {}, dev({ name: null }), dev({ connected_at: null }), dev({ jobs: null }), dev({ targeted: undefined }),
      dev({ holds: null }), dev({ requested: null }), dev({ jobs: [{ preset: "gate" }] })]
      .forEach((d, i) => assert.equal(ok(d), false, "case " + i));
  });
  test("the confirm is on only while there is something drawn to confirm", () => {
    const can = N("deviceCanConfirm");
    const on = ["ask", "notyet", "refused"], off = ["loading", "unread", "partial", "sending", "checking", "gone", "missing", "removing", "removed", "unknown"];
    on.forEach((p) => assert.equal(can(p), true, p));
    off.forEach((p) => assert.equal(can(p), false, p));
  });
});

describe("the answer of the removal", () => {
  const answer = (ok, status, body) => N("deviceRemoveAnswer")({ ok: ok, status: status, body: body });
  test("only the documented answers are taken as done", () => {
    assert.equal(answer(true, 200, { state: "removed" }), "removed");
    assert.equal(answer(true, 202, { state: "removing" }), "removing");
    assert.equal(answer(false, 409, { code: "device_changed" }), "changed");
    assert.equal(answer(false, 404, { code: "no_such_device" }), "missing");
    assert.equal(answer(false, 400, { code: "bad_device_request" }), "refused");
  });
  test("no answer, a 5xx and a 2xx that is not the server's are unknown, not a failure", () => {
    [[false, 0, null], [false, 500, { error: "x" }], [false, 503, { error: "x", code: "busy" }], [true, 200, { error: "<html>" }], [true, 200, null]]
      .forEach((a) => assert.equal(answer(a[0], a[1], a[2]), "lost", JSON.stringify(a)));
  });
  test("after a lost answer the list that was read again decides", () => {
    const after = N("deviceLostOutcome");
    const sent = { name: "build-01", connected_at: CONNECTED, jobs: [] };
    assert.equal(after(null, sent), "unknown");
    assert.equal(after(doc(dev({ name: "build-02" })), sent), "removed");
    assert.equal(after(doc(dev({ state: "removing", removing: { by: "a", at: fromNow(0) } })), sent), "removing");
    assert.equal(after(doc(dev()), sent), "notyet");
    assert.equal(after(doc(dev({ connected_at: LATER })), sent), "changed");
    assert.equal(after(doc(dev({ connected_at: null })), sent), "unknown");
  });
});

describe("the line after the dialog was closed", () => {
  const FAIL = { ok: false, status: 503, body: { error: "busy" } };
  const say = (phase, lost, lang) => N("deviceToastText")(phase, lost, FAIL, lang || "ko");
  test("each result has its own sentence, in both languages", () => {
    const all = [["ask", false], ["partial", false], ["ask", true], ["partial", true], ["removing", true], ["removed", true],
      ["missing", false], ["refused", false], ["notyet", true], ["unknown", true]];
    all.forEach((a) => ["ko", "en"].forEach((lang) => {
      const t = say(a[0], a[1], lang);
      assert.ok(t.length > 10 && !/devices\.|undefined|null/.test(t), a + " " + lang + ": " + t);
      assert.equal(/[가-힣]/.test(t), lang === "ko", t);
      // 닫힌 다이얼로그의 단추나 그 다이얼로그가 하던 읽기를 말하지 않는다
      assert.doesNotMatch(t, /다시 눌러|읽는 중|다시 읽습니다|계속 읽습니다|press again|Reading/);
    }));
  });
  test("a refused change says nothing was removed; a lost answer does not claim that", () => {
    ["ask", "partial"].forEach((p) => {
      assert.match(say(p, false), /그사이 바뀐 것이 있어 삭제하지 않았습니다/);
      assert.doesNotMatch(say(p, true), /그사이 바뀐 것이 있어/);
      assert.match(say(p, true), /답을 받지 못했습니다\(busy\).*다시 연결됐/);
    });
    // 다시 연결돼 거절됐으면 앞 연결의 작업까지 그대로라고 하지 않는다 — 이미 취소됐을 수 있다
    ["ask", "partial"].forEach((p) => {
      const ko = N("deviceToastText")(p, false, FAIL, "ko", true), en = N("deviceToastText")(p, false, FAIL, "en", true);
      assert.match(ko, /다시 연결됐.*지금 연결은 삭제되지 않았고.*이미 취소됐을 수 있습니다/);
      assert.match(en, /connected again.*was not removed.*may already be cancelled/);
      assert.doesNotMatch(en, /nothing/);
    });
    assert.match(say("unknown", true), /답을 받지 못했습니다\(busy\).*삭제됐는지 알 수 없습니다/);
    assert.match(say("notyet", true), /답을 받지 못했습니다\(busy\).*아직 삭제되지 않았습니다/);
  });
});

describe("keys and wire", () => {
  test("a name becomes a selector-safe key and two names never share one", () => {
    const key = N("deviceKey");
    assert.equal(key("build-01"), "build-01");
    const names = ['a"b', "a\\b", "a]b", "a b", "a%0022b", "\u202eevil", "기기", "\ud800", "\u00012", "\u0012"];
    const keys = names.map(key);
    keys.forEach((k) => assert.match(k, /^[A-Za-z0-9._%-]*$/));
    assert.equal(new Set(keys).size, names.length);
  });
  test("makeNearbyApi: the two routes, the method, the body and the bearer token", async () => {
    const calls = [];
    const fetchFn = (path, opts) => {
      calls.push([opts.method, path, opts.body || null, opts.headers.Authorization || null]);
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve('{"v":1}') });
    };
    const api = rcm.nearby.makeNearbyApi(fetchFn, () => "tok");
    assert.equal(typeof api.devices, "function");
    assert.equal(typeof api.removeDevice, "function");
    const body = { name: "build-01", connected_at: CONNECTED, jobs: [812] };
    await api.devices();
    await api.removeDevice(body);
    assert.deepEqual(calls, [
      ["GET", "/api/devices", null, "Bearer tok"],
      ["POST", "/api/devices/remove", JSON.stringify(body), "Bearer tok"],
    ]);
  });
});
