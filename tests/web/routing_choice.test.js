"use strict";
// M7 PR5 — 큐 행 안의 「어디로 가나」 이유 한 줄 · 펼친 곳의 컴퓨터별 표 · 시운전 꼬리표
// (docs/m7-workplan.md §4.5). 서버는 코드와 숫자만 보내고 글은 화면이 짓는다(결정 37).
//
// 순수 함수만 본다. 시나리오: PK50(숫자가 JSON 과 같다) · PK88(시운전 꼬리표) · PK89(옛 서버의 문서).
// 브라우저에서만 보이는 것(390 px 넘침 · 두 언어 화면)은 tests/test_web_browser_routing.py 가 본다.

const { test } = require("node:test");
const assert = require("node:assert/strict");
const { load } = require("./helpers");

const rcm = load();

function fn(name) {
  assert.equal(typeof rcm[name], "function", "rcm." + name + " is exported");
  return rcm[name];
}

const plain = (h) => h.replace(/<[^>]*>/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/\s+/g, " ").trim();

// 명세 §4.5 의 예: linux-01 은 480 초, @local 은 2460 초(=41 분)
function choice(code, over) {
  return Object.assign({
    mode: code === "would_yield" ? "first-free" : "fastest", code: code, machine: "linux-01", until: "2026-12-20T03:10:00Z",
    options: [
      { machine: "linux-01", finish_in_seconds: 480, source: "measured", cpu: "ok", cpu_pct: 4.0 },
      { machine: "build-01", finish_in_seconds: 2460, source: "measured", cpu: "busy", cpu_pct: 91.5 },
    ],
  }, over || {});
}

test("PK50 a yielded job names the chosen machine and both minutes, in both languages", () => {
  const f = fn("routingChoiceText");
  assert.equal(f(choice("yielded"), "ko"), "linux-01 선택: 8분 뒤 완료 예상, build-01 은 41분");
  assert.equal(f(choice("yielded"), "en"), "going to linux-01 — done in ~8m, build-01 ~41m");
});

test("PK50 a first-free job says 'not applied' and never 'going to'", () => {
  const f = fn("routingChoiceText");
  assert.equal(f(choice("would_yield"), "ko"), "linux-01 이 더 빠를 것으로 보임(적용 안 함): 8분, build-01 은 41분");
  const en = f(choice("would_yield"), "en");
  assert.equal(en, "would go to linux-01 (not applied) — ~8m, build-01 ~41m");
  assert.ok(!/going to/.test(en));
});

test("PK50 no history says the first free machine takes it and names who lacks the record", () => {
  const f = fn("routingChoiceText");
  const c = choice("no_history", {
    machine: null,
    options: [
      { machine: "linux-01", finish_in_seconds: null, source: "preset", cpu: "ok", cpu_pct: 4 },
      { machine: "build-01", finish_in_seconds: 100, source: "measured", cpu: "ok", cpu_pct: 1 },
    ],
  });
  assert.equal(f(c, "ko"), "먼저 비는 머신이 맡음 — linux-01 에서 돈 기록 없음");
  assert.equal(f(c, "en"), "first free machine — no history on linux-01");
});

test("PK50 the minutes are the JSON's seconds, rounded the way the CLI does, and an unknown is a dash", () => {
  const f = fn("routingChoiceText");
  const c = choice("yielded", { options: [
    { machine: "linux-01", finish_in_seconds: 45, source: "measured", cpu: "ok", cpu_pct: 4 },
    { machine: "build-01", finish_in_seconds: 3900, source: "measured", cpu: "ok", cpu_pct: 4 },
    { machine: "mac2", finish_in_seconds: null, source: "measured", cpu: "unknown", cpu_pct: null },
  ] });
  assert.equal(f(c, "en"), "going to linux-01 — done in ~45s, build-01 ~1h 05m");
  assert.equal(f(c, "ko"), "linux-01 선택: 45초 뒤 완료 예상, build-01 은 1시간 5분");
  assert.ok(!/NaN|undefined|null/.test(f(c, "en") + f(c, "ko")));
});

test("PK50 a choice with nothing to say gives no line", () => {
  const f = fn("routingChoiceText");
  for (const code of ["best_here", "one_machine", "small_gain", "cpu_unknown", "not_planned"]) {
    assert.equal(f(choice(code), "ko"), null, code);
  }
  for (const bad of [null, undefined, 3, "x", [], {}]) assert.equal(f(bad, "en"), null);
});

test("PK50 the expanded table has one line per machine and the numbers are the JSON's", () => {
  const f = fn("routingChoiceModel");
  const m = f({ state: "queued", routing_choice: choice("yielded") }, "en");
  assert.equal(m.lines.length, 2);
  assert.match(m.lines[0], /^linux-01 — done in ~8m · measured · CPU 4%/);
  assert.match(m.lines[1], /^build-01 — done in ~41m · measured · CPU busy 92%/);
  const ko = f({ state: "queued", routing_choice: choice("yielded") }, "ko");
  assert.match(ko.lines[0], /linux-01 — 8분 뒤 완료/);
  const unk = f({ state: "queued", routing_choice: choice("yielded", { options: [
    { machine: "a", finish_in_seconds: null, source: null, cpu: "unknown", cpu_pct: null }] }) }, "en");
  assert.match(unk.lines[0], /^a — done in — · — · CPU —/);
});

test("PK50 the reason line is html only for a waiting row and the machine names are escaped", () => {
  const f = fn("routingReasonHtml");
  const h = f({ state: "queued", routing_choice: choice("yielded", { machine: "<b>x</b>", options: [
    { machine: "<b>x</b>", finish_in_seconds: 60, source: "measured", cpu: "ok", cpu_pct: 1 }] }) }, "en");
  assert.ok(h.includes("data-routing-why") && !h.includes("<b>x</b>") && h.includes("&lt;b&gt;x&lt;/b&gt;"), h);
  assert.equal(f({ state: "running", routing_choice: choice("yielded") }, "en"), "", "도는 행은 말하지 않는다");
  assert.equal(f({ state: "succeeded", routing_choice: choice("yielded") }, "en"), "");
});

test("PK88 a trial job carries the trial tag and the base job number, in both languages", () => {
  const f = fn("trialTag");
  assert.equal(f({ trial_of: 812 }, "ko"), "시운전 · #812 와 견줌");
  assert.equal(f({ trial_of: 812 }, "en"), "trial · compared with #812");
});

test("PK88 only a real base job number makes the tag", () => {
  const f = fn("trialTag");
  for (const bad of [null, undefined, 0, -3, 1.5, "812", true, NaN, {}, []]) assert.equal(f({ trial_of: bad }, "ko"), null, String(bad));
  assert.equal(f({}, "ko"), null);
  assert.equal(f(null, "ko"), null);
});

test("PK88 the tag button jumps to the base job with the ordinary job handle", () => {
  const h = fn("trialTagHtml")({ trial_of: 812 }, "ko");
  assert.ok(h.includes('data-trial-tag') && h.includes('data-goto="812"') && plain(h).includes("시운전"), h);
  assert.equal(fn("trialTagHtml")({ trial_of: null }, "ko"), "");
});

test("PK89 a document from an older server draws exactly what it drew before", () => {
  const row = { id: 5, state: "queued", reason: "waiting_for_lane", placement: "capable", estimate: {}, placement_detail: [] };
  assert.equal(fn("routingReasonHtml")(row, "ko"), "");
  assert.equal(fn("trialTagHtml")(row, "ko"), "");
  assert.equal(fn("routingChoiceText")(row.routing_choice, "ko"), null);
  const m = fn("routingChoiceModel")(row, "ko");
  assert.deepEqual(m.lines, []);
  // 이유 글은 그대로다
  assert.equal(rcm.reasonText(row, null, 0, "en").text, rcm.reasonText(Object.assign({}, row, { routing_choice: null, trial_of: null, expected_lane: null }), null, 0, "en").text);
});

test("PK89 a choice with broken options never throws and never prints undefined", () => {
  const f = fn("routingChoiceText");
  const weird = [
    choice("yielded", { options: null }),
    choice("yielded", { options: [null, 3, "x", {}] }),
    choice("yielded", { machine: 7 }),
    choice("would_yield", { options: [{ machine: "linux-01", finish_in_seconds: "soon" }] }),
  ];
  for (const c of weird) {
    for (const lang of ["ko", "en"]) {
      const t = f(c, lang);
      assert.ok(t === null || !/undefined|NaN|\[object/.test(t), String(t));
    }
    assert.doesNotThrow(() => fn("routingChoiceModel")({ state: "queued", routing_choice: c }, "ko"));
  }
});
