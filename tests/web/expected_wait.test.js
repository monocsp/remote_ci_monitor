"use strict";
// M7 PR5 — 워커 카드의 「예상 대기」 한 줄(docs/m7-workplan.md §4.5, 묶음 사이 약속 A · P, 요구 14).
//
// M12 PR3 이 펼친 카드에 비워 둔 자리 `[data-board-expect]` 를 M7 이 채운다. 순수 층은 둘이다:
// `expectedWaitModel`(상태 문서 + 카드 모형 → 카드마다 예상 잡 번호) · `expectedWaitHtml`(그 한 줄).
// 이 줄은 덧붙인 예상이라 M12 의 셈(`assigned` · 바닥 줄)을 바꾸지 않는다 — 시험이 모형을 얼려 본다.
// 시나리오: PK130(노드 몫). 브라우저 몫과 초점(PK137)은 tests/test_web_browser_routing.py.

const { test } = require("node:test");
const assert = require("node:assert/strict");
const { load } = require("./helpers");

const rcm = load();
const GEN = "2026-12-03T00:00:00Z";

function fn(name) {
  assert.equal(typeof rcm[name], "function", "rcm." + name + " is exported");
  return rcm[name];
}

const plain = (h) => h.replace(/<[^>]*>/g, " ").replace(/&amp;/g, "&").replace(/\s+/g, " ").trim();

function sample(name, source, cpu) {
  return {
    name: name, source: source, sampled_at: GEN, age_seconds: 1, stale: false, interval_seconds: 5,
    os: "linux", cores: 8, load: [1, 1, 1], cpu: { busy: cpu }, memory: { total_bytes: 100, used_bytes: 40 },
    gpu: { util_pct: null }, disk: { used_bytes: 10, total_bytes: 100, free_bytes: 100 * 1024 ** 3 },
  };
}
function lane(worker, no, state, extra) {
  return Object.assign({
    lane: no, state: state, job_id: null, error: null, since: GEN, worker: worker,
    display_name: worker || null, pool: "default", host_key: worker ? "hk-" + worker : "hk-main",
  }, extra || {});
}
function row(id, over) {
  return Object.assign({
    id: id, state: "queued", reason: "waiting_for_lane", position: id, lane: null, preset: "gate",
    requester: { name: "bob" }, joiners: [], ran_on: null, target_worker: null, placement: "pool",
    placement_detail: [], created_at: GEN, expected_lane: null, routing_choice: null,
    estimate: { elapsed_seconds: null, waited_seconds: 5 },
  }, over || {});
}
const anyRow = (id, over) => row(id, Object.assign({ placement: "capable" }, over || {}));
const yielded = (machine) => ({ mode: "fastest", code: "yielded", machine: machine, until: null, options: [] });

function status(queue, o) {
  o = o || {};
  const lanes = o.lanes || [lane(null, 1, "idle"), lane("build-01", 1, "idle"), lane("linux-01", 1, "idle", { pool: "default" })];
  return {
    schema_version: 1, generated_at: GEN, display_timezone: "Asia/Seoul",
    server: { lanes: 1, paused: null, workers: lanes, machines: [] },
    presets: [],
    pools: [{ name: "default", lanes: 1, queue: queue, hosts: [sample("main-01", "local", 10)], hosts_error: null,
      ...(queue === null ? { queue_error: "boom", queue_error_code: "db_busy" } : {}) }],
  };
}
const model = (st) => fn("boardModel")(st, "ko", null);
const wait = (st, m) => fn("expectedWaitModel")(st, m || model(st));
const cardKey = (m, name) => m.cards.find((c) => c.name === name).key;

// PK130 의 재료: linux-01 지정 잡 · J(예상 linux-01) · K(양보 중, build-01) · 풀 잡 · 예상 없는 잡
function pk130() {
  return [
    row(810, { target_worker: "linux-01", position: 1 }),
    anyRow(812, { position: 2, expected_lane: { worker: "linux-01", lane: 1 } }),
    anyRow(815, { position: 3, expected_lane: { worker: "linux-01", lane: 1 }, routing_choice: yielded("build-01") }),
    row(820, { position: 4, expected_lane: { worker: "linux-01", lane: 1 } }),
    anyRow(830, { position: 5, expected_lane: null }),
  ];
}

test("PK130 J goes to its expected worker, K to the machine it yielded to, the rest to none", () => {
  const st = status(pk130());
  const m = model(st);
  const w = wait(st, m);
  assert.deepEqual(w[cardKey(m, "linux-01")].ids, [812], "linux-01 에는 J 만");
  assert.deepEqual(w[cardKey(m, "build-01")].ids, [815], "build-01 에는 K 만(양보한 곳이 이긴다)");
  assert.deepEqual(w[cardKey(m, "main-01")].ids, [], "풀 잡 · 지정 잡 · 예상 없는 잡은 어느 카드에도 없다");
});

test("PK130 the M12 counts are the same with and without the expected line", () => {
  const st = status(pk130());
  const m = model(st);
  const before = JSON.stringify(m);
  wait(st, m);
  assert.equal(JSON.stringify(m), before, "예상 줄은 카드 모형을 건드리지 않는다");
  const linux = m.cards.find((c) => c.name === "linux-01");
  assert.deepEqual(linux.assigned.ids, [810], "지정 대기 줄은 지정 잡만 센다");
  assert.deepEqual(m.floor.any.ids.slice().sort(), [812, 815, 830], "아무 워커나 맡을 작업은 바닥 줄에서 그대로 한 번씩 센다");
  assert.equal(m.head.waiting, 5);
});

test("PK130 a yielded choice with no card, or an unknown lane, puts the job on no card", () => {
  const st = status([
    anyRow(1, { position: 1, routing_choice: yielded("gone-01"), expected_lane: { worker: "build-01", lane: 1 } }),
    anyRow(2, { position: 2, expected_lane: { worker: "gone-01", lane: 1 } }),
    anyRow(3, { position: 3, routing_choice: yielded(null), expected_lane: { worker: "build-01", lane: 1 } }),
  ]);
  const m = model(st);
  const w = wait(st, m);
  assert.deepEqual(w[cardKey(m, "build-01")].ids, [3], "양보한 컴퓨터를 모르면 예상 레인의 카드를 쓴다");
  assert.deepEqual(w[cardKey(m, "linux-01")].ids, []);
  assert.deepEqual(m.floor.any.ids.slice().sort(), [1, 2, 3], "카드에 없는 잡은 바닥 줄에만 남는다");
});

test("PK130 the main computer's lane is @local", () => {
  const st = status([anyRow(7, { position: 1, expected_lane: { worker: "@local", lane: 1 } })]);
  const m = model(st);
  assert.deepEqual(wait(st, m)[cardKey(m, "main-01")].ids, [7]);
  // 같은 이름의 원격 워커가 있어도 `@local` 은 로컬 카드다
  const st2 = status([anyRow(7, { position: 1, expected_lane: { worker: "@local", lane: 1 } })],
    { lanes: [lane(null, 1, "idle"), lane("main-01", 1, "idle")] });
  const m2 = model(st2);
  const w2 = wait(st2, m2);
  assert.deepEqual(w2["@main"].ids, [7]);
  assert.deepEqual(w2["main-01"].ids, []);
});

test("PK130 only waiting any-worker rows count: running, targeted and uploading-less rows do not", () => {
  const st = status([
    anyRow(1, { state: "running", reason: "running", position: null, lane: 1, ran_on: "linux-01", expected_lane: { worker: "linux-01", lane: 1 } }),
    anyRow(2, { position: 1, target_worker: "linux-01", expected_lane: { worker: "linux-01", lane: 1 } }),
    anyRow(3, { position: 2, expected_lane: { worker: "linux-01", lane: 1 } }),
  ]);
  const m = model(st);
  assert.deepEqual(wait(st, m)[cardKey(m, "linux-01")].ids, [3]);
});

test("PK130 ids come in queue order and a malformed row never throws", () => {
  const st = status([
    anyRow(9, { position: 3, expected_lane: { worker: "linux-01", lane: 1 } }),
    anyRow(4, { position: 1, expected_lane: { worker: "linux-01", lane: 1 } }),
    anyRow(6, { position: 2, expected_lane: "linux-01" }),
    anyRow(8, { position: 4, expected_lane: { worker: 5 }, routing_choice: [] }),
    anyRow(10, { position: 5, routing_choice: { code: "yielded", machine: {} } }),
  ]);
  const m = model(st);
  let w;
  assert.doesNotThrow(() => { w = wait(st, m); });
  assert.deepEqual(w[cardKey(m, "linux-01")].ids, [4, 9]);
});

test("PK130 a document from an older server (no keys) puts nothing on any card", () => {
  const rows = pk130().map((r) => { const o = Object.assign({}, r); delete o.expected_lane; delete o.routing_choice; return o; });
  const st = status(rows);
  const m = model(st);
  const w = wait(st, m);
  Object.keys(w).forEach((k) => assert.deepEqual(w[k].ids, [], k));
});

test("PK130 the line has the same shape for zero and for five jobs, and the ids are board-goto buttons", () => {
  const html = fn("expectedWaitHtml");
  const zero = html({ ids: [] }, true, "ko");
  const five = html({ ids: [812, 815, 816, 817, 818] }, true, "ko");
  const lines = (h) => (h.match(/class="board-line/g) || []).length;
  assert.equal(lines(zero), 1);
  assert.equal(lines(five), 1, "대기 잡이 다섯이어도 줄은 하나다");
  assert.equal(plain(zero), "예상으로 이 워커에 갈 작업은 없습니다");
  assert.equal(plain(five), "예상 대기 5개 · 예상 #812 예상 #815 +3");
  assert.ok(five.includes('data-board-goto="812"') && five.includes('data-board-goto="815"'));
  assert.ok(!/data-goto=/.test(five), "잡 번호의 손잡이는 data-board-goto 다(약속 P)");
  assert.ok(!five.includes('data-board-goto="816"'), "앞 둘만 단추다");
  assert.ok(five.includes('class="board-tag board-etag"') || /board-etag/.test(five), "잡 번호마다 「예상」 표지");
});

test("PK130 English text and the unknown queue", () => {
  const html = fn("expectedWaitHtml");
  assert.equal(plain(html({ ids: [812, 815, 816] }, true, "en")), "expected here: 3 · expected #812 expected #815 +1");
  assert.equal(plain(html({ ids: [] }, true, "en")), "nothing expected here");
  assert.equal(plain(html({ ids: [] }, false, "ko")), "예상 대기: 큐를 읽지 못해 모름");
  assert.equal(plain(html({ ids: [] }, false, "en")), "expected here: unknown (queue)");
  assert.ok(!/undefined|NaN/.test(html(undefined, true, "ko")), "카드 항목이 없어도 던지지 않는다");
});

test("PK130 an unreadable queue gives every card the unknown line, not zero", () => {
  const st = status(null);
  const m = model(st);
  assert.equal(m.queueKnown, false);
  const w = wait(st, m);
  Object.keys(w).forEach((k) => assert.deepEqual(w[k].ids, []));
  assert.equal(fn("expectedWaitModel")(st, m).known, undefined, "열쇠 `known` 은 카드 키와 섞이지 않는다");
});

test("PK130 a document that is not a multi-machine board gives an empty model", () => {
  assert.deepEqual(Object.keys(fn("expectedWaitModel")(null, null)), []);
  assert.deepEqual(Object.keys(fn("expectedWaitModel")({}, { kind: "hidden" })), []);
});

test("PK137 the id button uses the board handle and the page-wide job handle appears nowhere in the line", () => {
  const h = fn("expectedWaitHtml")({ ids: [812] }, true, "ko");
  assert.equal((h.match(/data-board-goto="812"/g) || []).length, 1);
  assert.ok(!h.includes("data-goto"));
  assert.ok(/<button type="button" class="jlink" data-board-goto="812">#812<\/button>/.test(h), h);
});
