"use strict";
// M7 PR5 — 머신 절의 「어디로 보내나」 블록과 머신 줄의 시운전 진행(docs/m7-workplan.md §4.5).
//
// 읽는 것은 `GET /api/routing` 과 `/api/machines` 뿐이다. `/api/routing` 의 프리셋 줄에 PR4 가 더하는
// `mode` · `since` · `reason` · `override` 는 아직 서버에 없을 수 있어 이 시험이 그 모양의 대역을 만든다.
// 시나리오: PK119(블록의 넷과 시운전 4/10 · `null` 은 「—」) · PK89(옛 서버).

const { test } = require("node:test");
const assert = require("node:assert/strict");
const { load } = require("./helpers");

const rcm = load();

function fn(name) {
  assert.equal(typeof rcm[name], "function", "rcm." + name + " is exported");
  return rcm[name];
}

const plain = (h) => h.replace(/<[^>]*>/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/\s+/g, " ").trim();
const TZ = "Asia/Seoul";

// 프리셋 줄 대역: 기본은 PR2 의 모양(기록만)
function line(preset, over) {
  return Object.assign({
    preset: preset, mode: "first-free", decided: 31, moved: 8, other: 2, error: 40, saved: 900, net: 300, ready: "not enough runs",
  }, over || {});
}
function doc(lines) { return { days: 14, since: "2026-12-01T00:00:00Z", presets: lines }; }

const RECORDING = line("gate");
const AUTO_ON = line("build", {
  mode: "fastest", since: "2026-12-20T03:10:00Z", reason: "auto_on", override: null,
  numbers: { decided: 52, moved: 21, error: 40, saved: 3100, net: 2220 },
});
const AUTO_OFF = line("lint", {
  mode: "first-free", since: "2026-12-24T03:10:00Z", reason: "auto_off", override: null,
  numbers: { decided: 20, moved: 9, error: 40, saved: 0, net: -540 },
});
const AUTO_OFF_NULL = line("docs", {
  mode: "first-free", since: "2026-12-24T03:10:00Z", reason: "auto_off", override: null,
  numbers: { decided: 20, moved: 9, error: null, saved: 0, net: null },
});
const HAND = line("deploy", { mode: "fastest", since: null, reason: null, override: "fastest" });
const HAND_FREE = line("sync", { mode: "first-free", since: null, reason: null, override: "first-free" });

const model = (d, lang, admin) => fn("routingBlockModel")(d, lang || "ko", { tz: TZ, admin: !!admin });

test("PK119 the four substitute documents say mode, reason and numbers in Korean", () => {
  const m = model(doc([RECORDING, AUTO_ON, AUTO_OFF, HAND]), "ko");
  assert.equal(m.kind, "ok");
  const by = Object.fromEntries(m.lines.map((l) => [l.preset, l.text]));
  assert.equal(by.gate, "기록 중 — 50건 가운데 31건, 옮겼을 작업 20건 가운데 8건");
  assert.equal(by.build, "먼저 끝날 곳으로 보내는 중 — 12월 20일 스스로 켬: 52건 가운데 21건을 옮겼다면 37분 덜 걸림");
  assert.equal(by.lint, "먼저 비는 머신이 맡음 — 12월 24일 스스로 끔: 켠 뒤 20건에서 9분 더 걸림");
  assert.equal(by.deploy, "먼저 끝날 곳으로 보내는 중 — 설정에 사람이 적음");
});

test("PK119 the same four in English", () => {
  const m = model(doc([RECORDING, AUTO_ON, AUTO_OFF, HAND, HAND_FREE]), "en");
  const by = Object.fromEntries(m.lines.map((l) => [l.preset, l.text]));
  assert.equal(by.gate, "recording — 31 of 50 runs, 8 of 20 moves");
  assert.equal(by.build, "sending to the fastest machine — turned on by itself on Dec 20: 21 of 52 runs would have saved ~37m");
  assert.equal(by.lint, "first free machine — turned off by itself on Dec 24: 20 runs took ~9m longer");
  assert.equal(by.deploy, "sending to the fastest machine — set by hand in the config");
  assert.equal(by.sync, "first free machine — set by hand in the config");
});

test("PK119 a switched-off preset whose net is unknown says it cannot tell", () => {
  const ko = model(doc([AUTO_OFF_NULL]), "ko").lines[0].text;
  assert.equal(ko, "먼저 비는 머신이 맡음 — 12월 24일 스스로 끔: 켠 뒤 20건에서 예상이 맞는지 잴 수 없음");
  const en = model(doc([AUTO_OFF_NULL]), "en").lines[0].text;
  assert.equal(en, "first free machine — turned off by itself on Dec 24: could not tell over 20 runs whether it helped");
});

test("PK119 a null number is a dash and never a zero", () => {
  const nulls = line("nulls", { decided: null, moved: null, error: null, saved: null, net: null });
  const ko = model(doc([nulls]), "ko").lines[0].text;
  assert.equal(ko, "기록 중 — 50건 가운데 —건, 옮겼을 작업 20건 가운데 —건");
  const en = model(doc([nulls]), "en").lines[0].text;
  assert.equal(en, "recording — — of 50 runs, — of 20 moves");
  const on = line("p", { mode: "fastest", since: "2026-12-20T03:10:00Z", reason: "auto_on", numbers: { decided: 52, moved: null, net: null } });
  const t = model(doc([on]), "en").lines[0].text;
  assert.ok(/— of 52 runs would have saved —$/.test(t), t);
  assert.ok(!/ 0 |~0/.test(t), t);
});

test("PK119 an estimate note is part of the block and no line makes a promise it cannot keep", () => {
  const m = model(doc([RECORDING, AUTO_ON]), "ko");
  assert.ok(m.note.includes("예상으로 한 셈"), m.note);
  assert.ok(model(doc([RECORDING]), "en").note.includes("estimate"));
});

test("PK119 a machine row shows the trial progress and the last difference", () => {
  const f = fn("machineTrialLines");
  const machine = {
    id: "linux-01", presets: {
      gate: { state: "unknown", code: "trial_needed", detail: { equal: 4, need: 10, last: {
        trial: 904, base: 821, result: "different",
        base_got: { state: "succeeded", exit: 0, step: null }, trial_got: { state: "failed", exit: 1, step: "pytest" } } } },
      docs: { state: "eligible", code: "ok", detail: { unproven: "irreversible" } },
      lint: { state: "eligible", code: "ok" },
    },
  };
  const ko = f(machine, "ko");
  assert.equal(ko.length, 2, "시운전도 증명 없이 받음도 아닌 프리셋은 줄이 없다");
  assert.equal(ko[0].preset, "gate");
  assert.equal(ko[0].text, "시운전 4/10 · 마지막 차이: #821 성공 → #904 pytest 에서 실패");
  assert.match(ko[1].text, /증명 없이 받음/);
  const en = f(machine, "en");
  assert.equal(en[0].text, "trial 4/10 · last difference: #821 succeeded → #904 failed at pytest");
});

test("PK119 a trial with no difference yet, a void one and unknown counts", () => {
  const f = fn("machineTrialLines");
  const one = (detail) => f({ id: "m", presets: { p: { state: "unknown", code: "trial_needed", detail: detail } } }, "en")[0].text;
  assert.equal(one({ equal: 0, need: 10, last: null }), "trial 0/10");
  assert.equal(one({ equal: 3, need: 10, last: { result: "void", why: "fingerprint" } }), "trial 3/10 · last run not counted (fingerprint)");
  assert.equal(one({ equal: null, need: null }), "trial —/—", "모르는 수를 0 으로 그리지 않는다");
  assert.equal(one(null), "trial —/—");
});

test("PK119 the block has no button for anyone (PR5) and escapes what the server sent", () => {
  const evil = line("<i>x</i>", {});
  for (const admin of [false, true]) {
    const h = fn("routingBlockHtml")(model(doc([RECORDING, AUTO_ON, evil]), "ko", admin), "ko");
    assert.ok(!/<button|<a /.test(h), "버튼 · 링크가 없다: " + h);
    assert.ok(!h.includes("<i>x</i>") && h.includes("&lt;i&gt;x&lt;/i&gt;"));
    assert.ok(h.includes("data-routing-block") && h.includes("어디로 보내나"));
  }
});

test("PK119 every preset line is one row and a model never prints undefined", () => {
  const m = model(doc([RECORDING, AUTO_ON, AUTO_OFF, AUTO_OFF_NULL, HAND, HAND_FREE, { preset: "bare" }, null, 7]), "ko");
  assert.equal(m.lines.length, 7, "null · 숫자 줄은 건너뛴다");
  const h = fn("routingBlockHtml")(m, "ko");
  assert.ok(!/undefined|NaN|\[object|null/.test(h), h);
  assert.equal((h.match(/data-routing-line/g) || []).length, 7);
});

test("PK119 PK89 an older server has no block, a failed read keeps nothing invented", () => {
  assert.equal(model(null).kind, "absent");
  assert.equal(model(undefined).kind, "absent");
  assert.equal(model({}).kind, "absent");
  assert.equal(model({ presets: "x" }).kind, "absent");
  assert.equal(fn("routingBlockHtml")(model(null), "ko"), "");
  const empty = model(doc([]), "ko");
  assert.equal(empty.kind, "empty");
  assert.ok(plain(fn("routingBlockHtml")(empty, "ko")).includes("아직 기록된 작업이 없습니다"));
});

test("PK119 two lines for one preset (recorded under each mode) show the current mode once", () => {
  const free = line("gate", { mode: "first-free", decided: 40, moved: 10 });
  const fast = line("gate", { mode: "fastest", since: "2026-12-20T03:10:00Z", reason: "auto_on", numbers: { decided: 52, moved: 21, net: 2220 } });
  const m = model(doc([free, fast]), "en");
  assert.equal(m.lines.length, 1);
  assert.ok(m.lines[0].text.startsWith("sending to the fastest machine"), m.lines[0].text);
});
