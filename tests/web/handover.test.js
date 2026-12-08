"use strict";
// 메인 바꾸기 화면(M9 PR5, docs/M9-workplan.md §4.7) — 순수 함수. 화면 배선은
// tests/test_web_browser_handover.py 가 진짜 Chrome 으로 본다.
//
// 잠그는 것:
// - 기기 줄의 버튼과 「이 기기는 메인이 될 수 없다」 줄(HO122).
// - 띠: 누구에게나 보이는 줄과 관리자에게만 있는 단추(HO128 · HO129 · HO161 · HO170).
// - 진행 막대의 값(HO126).
// - 옮겨 감: 조각에 토큰을 싣는 때와 받은 토큰을 쓰는 때(HO127 · HO160 · HO175 · HO176).
// - 은퇴 모드 안내 쪽 스크립트 `moved.js` 가 가는 주소를 정하는 법(HO160).

const { test, describe } = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { load } = require("./helpers");

const rcm = load();
const MOVED = require(path.join(__dirname, "..", "..", "src", "remote_ci_monitor", "web", "moved.js"));
const TOKEN = "A".repeat(43);
function M(name) {
  assert.equal(typeof MOVED[name], "function", "moved.js " + name + " is missing");
  return MOVED[name];
}

function H() {
  assert.equal(typeof rcm.handover, "object", "rcm.handover is missing");
  return rcm.handover;
}
function fn(name) {
  assert.equal(typeof H()[name], "function", "rcm.handover." + name + " is missing");
  return H()[name];
}
function text(html) { return html.replace(/<[^>]*>/g, " ").replace(/&#39;/g, "'").replace(/\s+/g, " ").trim(); }
function dev(name, patch) {
  return Object.assign({ name: name, kind: "worker", state: "idle", connected_at: "2026-12-01T09:00:00.123456Z", jobs: [], targeted: [], requested: [], holds: [] }, patch || {});
}
const TARGETS = [
  { name: "build-01", eligible: true, reason: null },
  { name: "build-02", eligible: false, reason: "unpaired" },
  { name: "build-03", eligible: false, reason: "down" },
  { name: "build-04", eligible: false, reason: "busy" },
];

describe("HO122 기기 줄의 버튼", () => {
  test("HO122 자격이 있는 줄에만 버튼이 있고 나머지는 까닭 한 줄이다", () => {
    const map = fn("targetsMap")(TARGETS);
    const ok = fn("controlHtml")(dev("build-01"), map, "ko");
    assert.match(ok, /data-handover-to="build-01"/);
    assert.match(text(ok), /메인으로 바꾸기/);
    const unpaired = fn("controlHtml")(dev("build-02"), map, "ko");
    assert.doesNotMatch(unpaired, /<button/);
    assert.match(text(unpaired), /이 기기는 메인이 될 수 없습니다/);
    assert.match(text(unpaired), /짝짓기 코드/);
    const down = fn("controlHtml")(dev("build-03"), map, "ko");
    assert.doesNotMatch(down, /<button/);
    assert.match(text(down), /연결이 끊겼/);
    const busy = fn("controlHtml")(dev("build-04"), map, "en");
    assert.doesNotMatch(busy, /<button/);
    assert.match(text(busy), /cannot become the main/);
    assert.match(text(busy), /another handover or merge/i);
  });
  test("HO122 목록을 못 읽었거나 목록에 없는 기기는 아무것도 그리지 않는다", () => {
    assert.equal(fn("targetsMap")(null), null);
    assert.equal(fn("targetsMap")({ error: "x" }), null);
    assert.equal(fn("controlHtml")(dev("build-01"), null, "ko"), "");
    assert.equal(fn("controlHtml")(dev("nobody"), fn("targetsMap")(TARGETS), "ko"), "");
    assert.equal(fn("controlHtml")(dev("mbp", { kind: "client" }), fn("targetsMap")([{ name: "mbp", eligible: true }]), "ko"), "");
  });
  test("HO122 기기 줄 안에 들어간다", () => {
    const map = fn("targetsMap")(TARGETS);
    const doc = { v: 1, generated_at: "2026-12-01T09:00:00Z", devices: [dev("build-01"), dev("build-02")] };
    const html = rcm.nearby.devicesHtml(doc, null, "ko", "Asia/Seoul", Date.UTC(2026, 11, 1, 9, 0, 5), map);
    assert.equal((html.match(/data-handover-to=/g) || []).length, 1);
    assert.equal((html.match(/data-handover-cannot/g) || []).length, 1);
    const none = rcm.nearby.devicesHtml(doc, null, "ko", "Asia/Seoul", Date.UTC(2026, 11, 1, 9, 0, 5));
    assert.doesNotMatch(none, /data-handover/);
  });
});

describe("띠", () => {
  test("HO128 draining · sealed 는 누구에게나 옮기는 중이라고 말한다", () => {
    for (const state of ["draining", "sealed"]) {
      const h = { state: state, target: "build-02", to_url: "http://192.0.2.9:8787", target_silent: false, target_unreachable: false };
      const html = fn("bannerHtml")(h, false, "ko");
      assert.match(text(html), /메인을 build-02 .*옮기는 중/);
      assert.doesNotMatch(html, /<button/);
    }
  });
  test("HO128 교체가 없으면 띠가 없다", () => {
    assert.equal(fn("bannerHtml")(null, true, "ko"), "");
    assert.equal(fn("bannerHtml")(undefined, true, "ko"), "");
    assert.equal(fn("bannerHtml")({ state: null, error: "unreadable" }, true, "ko"), "");
    assert.equal(fn("bannerHtml")({ state: "copying", target: "b" }, true, "ko"), "");
  });
  test("HO129 옛 메인 없이 시작은 닿지 않을 때 관리자에게만 있다", () => {
    const base = { state: "pending", target: "build-02", to_url: null };
    const yes = fn("bannerHtml")(Object.assign({ old_main_reachable: false }, base), true, "ko");
    assert.match(yes, /data-handover-live/);
    assert.match(text(yes), /새 메인으로 바뀌는 중/);
    assert.doesNotMatch(fn("bannerHtml")(Object.assign({ old_main_reachable: true }, base), true, "ko"), /data-handover-live/);
    assert.doesNotMatch(fn("bannerHtml")(Object.assign({ old_main_reachable: false }, base), false, "ko"), /data-handover-live/);
    assert.match(text(fn("bannerHtml")(Object.assign({ old_main_reachable: true }, base), false, "ko")), /새 메인으로 바뀌는 중/);
  });
  test("HO161 교체 취소는 봉인 뒤 target_silent 일 때만 있다", () => {
    const base = { state: "sealed", target: "build-02", target_unreachable: false };
    assert.match(fn("bannerHtml")(Object.assign({ target_silent: true }, base), true, "ko"), /data-handover-cancel/);
    assert.doesNotMatch(fn("bannerHtml")(Object.assign({ target_silent: false }, base), true, "ko"), /data-handover-cancel/);
    assert.doesNotMatch(fn("bannerHtml")(Object.assign({ target_silent: true }, base), false, "ko"), /data-handover-cancel/);
  });
  test("HO170 닿지 않는 새 메인도 교체 취소를 보인다", () => {
    const h = { state: "sealed", target: "build-02", target_silent: false, target_unreachable: true };
    const html = fn("bannerHtml")(h, true, "ko");
    assert.match(html, /data-handover-cancel/);
    assert.match(text(html), /build-02 에 닿지 않습니다/);
    assert.match(text(html), /방화벽/);
    assert.doesNotMatch(fn("bannerHtml")(h, false, "ko"), /data-handover-cancel/);
  });
});

describe("진행 막대", () => {
  test("HO126 done/total 을 퍼센트로 — 모르면 null", () => {
    assert.equal(fn("progressValue")(1, 4), 25);
    assert.equal(fn("progressValue")(3, 4), 75);
    assert.equal(fn("progressValue")(0, 0), null);
    assert.equal(fn("progressValue")(null, 4), null);
    assert.equal(fn("progressValue")(5, 4), 100);
  });
});

describe("옮겨 감", () => {
  test("HO127 토큰이 있으면 조각에 그대로 싣고 없거나 형식이 틀리면 싣지 않는다", () => {
    assert.equal(fn("movedUrl")("http://192.0.2.9:8787", TOKEN), "http://192.0.2.9:8787/#/moved/" + TOKEN);
    assert.equal(fn("movedUrl")("http://192.0.2.9:8787/", TOKEN), "http://192.0.2.9:8787/#/moved/" + TOKEN);
    assert.equal(fn("movedUrl")("http://192.0.2.9:8787", null), "http://192.0.2.9:8787/");
    assert.equal(fn("movedUrl")("http://192.0.2.9:8787", "short"), "http://192.0.2.9:8787/");
    assert.equal(fn("movedUrl")("javascript:alert(1)", TOKEN), null);
    assert.equal(fn("movedUrl")("", TOKEN), null);
  });
  test("HO175 · HO176 받은 토큰은 저장값이 없거나 거절될 때만 쓴다", () => {
    const d = fn("movedDecision");
    assert.equal(d(null, null), "use");
    assert.equal(d("X", 200), "keep");
    assert.equal(d("X", 401), "use");
    assert.equal(d("X", 403), "use");
    assert.equal(d("X", 0), "keep");     // 망 오류 — 모름을 거절로 읽지 않는다
    assert.equal(d("X", 500), "keep");
  });
});

describe("HO160 은퇴 모드 안내 쪽 moved.js", () => {
  test("HO160 저장된 토큰이 있으면 조각에 싣고 없으면 주소만", () => {
    assert.equal(M("target")("http://192.0.2.9:8787", TOKEN), "http://192.0.2.9:8787/#/moved/" + TOKEN);
    assert.equal(M("target")("http://192.0.2.9:8787", null), "http://192.0.2.9:8787/");
    assert.equal(M("target")("http://192.0.2.9:8787", "no spaces allowed or short"), "http://192.0.2.9:8787/");
    assert.equal(M("target")("ftp://x", TOKEN), null);
  });
  test("HO160 언어는 navigator.language 로 둘 가운데 하나", () => {
    assert.equal(M("pickLang")("ko-KR"), "ko");
    assert.equal(M("pickLang")("en-US"), "en");
    assert.equal(M("pickLang")("fr"), "en");
    assert.equal(M("pickLang")(undefined), "en");
  });
});

describe("두 번째 검토", () => {
  test("모르는 running 은 0 이 아니라 —", () => {
    const res = fn("resultHtml")({ state: "offered", preflight: { ready: true, missing: [] } }, "ko");
    assert.match(text(res), /도는 작업\(—\)/);
    assert.doesNotMatch(text(res), /도는 작업 0/);
    const known = fn("resultHtml")({ state: "offered", running: 2, preflight: { ready: true, missing: [] } }, "en");
    assert.match(text(known), /running jobs \(2\)/);
    assert.match(fn("phaseText")({ state: "draining" }, "ko"), /—/);
    assert.match(fn("phaseText")({ state: "draining", running: 3 }, "ko"), /3개/);
  });
  test("목록이 아닌 missing 은 알 수 없다는 줄이 있다", () => {
    const bad = fn("resultHtml")({ state: "offered", preflight: { ready: true, missing: "x" } }, "ko");
    assert.match(bad, /data-handover-missing-unknown/);
    const none = fn("resultHtml")({ state: "offered", preflight: { ready: true } }, "ko");
    assert.match(none, /data-handover-missing-unknown/);
    const empty = fn("resultHtml")({ state: "offered", preflight: { ready: true, missing: [] } }, "ko");
    assert.doesNotMatch(empty, /data-handover-missing/);
  });
});
