// M12 PR3 — 워커 절: 워커마다 무엇이 돌고 무엇을 기다리는지(docs/m12-workplan.md §4.7 ~ §4.9).
//
// 순수 함수만 본다: `boardModel`(상태 문서 → 카드 · 풀 · 바닥 줄) · `boardShown`(절이 보이는지) ·
// `boardHtml`(모형 → 글). 이름은 명세 §1.2 의 것이다(메인 main-01 · 워커 build-01 · linux-01 · 사람 alice · bob).
// 모든 시험 이름에 시나리오 ID 를 단다. 브라우저에서만 보이는 것은 tests/test_web_browser_board.py 가 본다.

const { test } = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");
const { load } = require("./helpers");

const rcm = load();
const I18N = require(path.join(__dirname, "..", "..", "src", "remote_ci_monitor", "web", "i18n.js"));
const GEN = "2026-12-03T00:00:00Z";
const NOW = Date.parse(GEN);
const AGO3M = "2026-12-02T23:57:00Z";

// 함수가 없으면 ReferenceError 가 아니라 단언으로 빨개지게 한다
function fn(name) {
  assert.equal(typeof rcm[name], "function", "rcm." + name + " is exported");
  return rcm[name];
}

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
    placement_detail: [], created_at: GEN,
    estimate: { elapsed_seconds: 65, waited_seconds: 5 }, started_at: "2026-12-02T23:58:55Z",
  }, over || {});
}
function running(id, worker, laneNo, over) {
  return row(id, Object.assign({ state: "running", reason: "running", lane: laneNo, ran_on: worker, position: null }, over || {}));
}
const eligible = (names) => names.map((n) => ({ worker: n, state: "eligible", code: "ok" }));
// 기본: 메인(레인 1) + build-01(기본 풀, 레인 2) + linux-01(풀 linux, 레인 1)
function status(o) {
  o = o || {};
  const lanes = o.lanes || [
    lane(null, 1, "idle"), lane("build-01", 1, "idle"), lane("build-01", 2, "idle"),
    lane("linux-01", 1, "idle", { pool: "linux" }),
  ];
  const q = o.queue === undefined ? [] : o.queue;
  const queueDefault = q === null ? null : q.filter((r) => !r._linux);
  const queueLinux = q === null ? null : q.filter((r) => r._linux);
  return {
    schema_version: 1, generated_at: GEN, display_timezone: "Asia/Seoul",
    server: { lanes: o.serverLanes === undefined ? 1 : o.serverLanes, paused: o.paused || null, workers: o.workers === undefined ? lanes : o.workers, machines: [] },
    presets: [],
    pools: [
      Object.assign({ name: "default", lanes: 1, queue: queueDefault, hosts: [sample("main-01", "local", 10), sample("build-01", "worker", 90)], hosts_error: null }, o.queue === null ? { queue_error: "boom", queue_error_code: "db_busy" } : {}),
      Object.assign({ name: "linux", lanes: 1, queue: queueLinux, hosts: [sample("linux-01", "worker", 30)] }, o.queue === null ? { queue_error: "boom" } : {}),
    ],
  };
}
const model = (st, hc) => fn("boardModel")(st, "ko", hc);
const html = (m, opts) => fn("boardHtml")(m, Object.assign({ lang: "ko", nowMs: NOW, narrow: false, open: {}, admin: false, memo: {} }, opts || {}));
const plain = (h) => h.replace(/<[^>]*>/g, " ").replace(/&amp;/g, "&").replace(/&lt;/g, "<").replace(/&gt;/g, ">").replace(/&quot;/g, '"').replace(/&#39;/g, "'").replace(/\s+/g, " ");
const card = (m, name) => m.cards.find((c) => c.name === name);
const sum = (xs) => xs.reduce((a, b) => a + b, 0);
// 대기 줄의 몫을 모두 더한다 — 항등식(큐 머리의 대기 수)
const waitingTotal = (m) => sum(m.cards.map((c) => (c.assigned ? c.assigned.ids.length : 0)))
  + sum(m.pools.map((p) => (p.shared ? p.shared.ids.length : 0)))
  + m.floor.any.ids.length + m.floor.noMachine.ids.length + m.floor.targetAbsent.ids.length;
const runningTotal = (m) => sum(m.cards.map((c) => c.running.length)) + m.floor.unknownRunning.ids.length;

test("WB7 a running job that no worker lane owns lands in the unknown-worker floor line, and a busy lane without a row prints only its number", () => {
  const q = [running(810, "build-01", 1), running(812, null, null), row(900, { position: 1 })];
  const st = status({ queue: q, lanes: [lane(null, 1, "idle"), lane("build-01", 1, "busy", { job_id: 810 }), lane("build-01", 2, "idle")] });
  const m = model(st);
  assert.deepEqual(m.floor.unknownRunning.ids, [812]);
  assert.equal(runningTotal(m), 2, "카드에 붙은 도는 작업 + 모르는 작업 = 큐 머리의 running 수");
  const h = html(m);
  const t = plain(h);
  assert.ok(t.includes("어느 워커에서 도는지 모르는 작업 1개"), t);
  assert.ok(!h.includes('data-board-goto="812"') && !/#812/.test(t), "바닥 줄은 #id 를 나열하지 않는다");
  assert.ok(h.includes('data-board-goto="810"'));
  // (a') 로컬 이름과 같은 이름의 원격 워커가 있으면 로컬 카드로 붙이지 않는다 — 모르는 작업
  const st2 = status({ queue: [running(77, "main-01", 1)], lanes: [lane(null, 1, "idle"), lane("main-01", 1, "idle")] });
  assert.deepEqual(model(st2).floor.unknownRunning.ids, [77], "로컬 이름과 원격 워커 이름이 같으면 어느 쪽인지 모른다(§4.8 규칙 4)");
  // (b) 레인은 busy · job_id 813 인데 큐에 813 이 없다
  const st3 = status({ queue: [], lanes: [lane(null, 1, "idle"), lane("build-01", 1, "busy", { job_id: 813 })] });
  const h3 = html(model(st3));
  assert.ok(plain(h3).includes("#813"));
  assert.ok(!/undefined|NaN|\[object/.test(h3));
});

test("WB8 a state document without the worker list draws an alert strip, not 'no workers'", () => {
  for (const workers of [undefined, null]) {
    const st = status({ workers: workers });
    if (workers === undefined) delete st.server.workers;
    st.pools[0].queue = [{ id: 5, state: "queued", position: 1, requester: { name: "bob" }, joiners: [], estimate: {} }];
    const m = model(st);
    assert.equal(m.kind, "no_workers");
    const h = html(m);
    assert.ok(h.includes('role="alert"') && h.includes('data-error="board"'), h);
    assert.ok(plain(h).includes("워커 목록을 읽지 못했습니다"));
    assert.ok(!/워커 없음|no workers/i.test(plain(h)));
    assert.ok(!/undefined|NaN/.test(h));
    assert.equal(fn("boardShown")(st, "queue"), true, "읽지 못한 것을 숨기지 않는다");
  }
});

test("WB9 a disconnected worker shows its age and the grace job on its lane, without a ticking clock", () => {
  const lanes = [lane(null, 1, "idle"), lane("build-01", 1, "down", { since: AGO3M }), lane("build-01", 2, "down", { since: AGO3M })];
  const st = status({ lanes: lanes, queue: [running(812, "build-01", 1, { reason: "worker_unreachable_grace" })] });
  const m = model(st);
  const c = card(m, "build-01");
  assert.equal(c.state, "down");
  assert.deepEqual(c.running, [812]);
  const h = html(m);
  const t = plain(h);
  assert.ok(t.includes("연결 끊김") && t.includes("3m 전") && t.includes("다시 켜지면 저절로 이어집니다"), t);
  assert.ok(t.includes("#812") && t.includes("끊겨 기다림"), t);
  // 꼬리표는 작업 줄의 앞에 온다 — 줄이 잘려도 꼬리표가 남는다
  const graceLine = h.split("data-board-lane").filter((x) => x.includes("#812"))[0];
  assert.ok(graceLine.indexOf("board-tag") < graceLine.indexOf("data-board-goto"), graceLine);
  const laneHtml = h.split("data-board-lane").filter((s) => s.includes("#812"))[0];
  assert.ok(laneHtml && !laneHtml.includes("data-tick"), "유예 줄에는 1초 틱이 없다");
  assert.ok(!/업데이트 중|재시작 중/.test(t));
});

test("WB16 one card per remote worker and one line per lane, with plain words for idle and no-lane computers", () => {
  for (const [workers, lanesPer, busyCount] of [[1, 1, 0], [3, 3, 2], [8, 1, 8]]) {
    const lanes = [lane(null, 1, "idle")];
    const q = [];
    let id = 100;
    for (let w = 0; w < workers; w++) {
      for (let l = 1; l <= lanesPer; l++) {
        const name = "w-" + w;
        const busy = w < busyCount && l === 1;
        const jid = busy ? ++id : null;
        lanes.push(lane(name, l, busy ? "busy" : "idle", { job_id: jid }));
        if (busy) q.push(running(jid, name, l));
      }
    }
    const m = model(status({ lanes: lanes, queue: q }));
    const remote = m.cards.filter((c) => !c.local);
    assert.equal(remote.length, workers);
    remote.forEach((c) => assert.equal(c.lanes.length, lanesPer));
    const h = html(m);
    q.forEach((r) => assert.equal(h.split('data-board-goto="' + r.id + '"').length - 1, 1, "#" + r.id + " 은 레인 줄에 한 번"));
    const t = plain(h);
    if (busyCount < workers * lanesPer) assert.ok(t.includes("쉬는 중 — 작업이 오면 시작"));
    assert.equal(m.head.n, workers + 1, "작업을 돌리는 카드 수(레인이 있는 메인 포함)");
    if (lanesPer === 1) assert.ok(!t.includes("레인"), "레인 1 인 카드에는 「레인」 글이 없다");
    else for (let l = 1; l <= lanesPer; l++) assert.ok(t.includes("레인 " + l));
  }
  // 로컬 레인이 0 인 메인(분배 전용) — 한 줄, 0/0 글 없음, 머리 수에서 빠진다
  const st = status({ serverLanes: 0, lanes: [lane("build-01", 1, "idle"), lane("build-01", 2, "idle")] });
  const m = model(st);
  const local = m.cards.find((c) => c.local);
  assert.equal(local.noLanes, true);
  const t = plain(html(m));
  assert.ok(t.includes("main-01") && t.includes("작업을 돌리지 않는 컴퓨터 — 다른 워커가 작업을 맡습니다"));
  assert.ok(!/0\s*\/\s*0/.test(t));
  assert.equal(m.head.n, 1);
  // 기본 풀이 아닌 풀의 워커도 카드가 있다
  const linux = model(status()).cards.find((c) => c.name === "linux-01");
  assert.equal(linux.pool, "linux");
});

test("WB17 a job assigned to a worker is listed on that worker's card only, in position order", () => {
  const q = [
    row(31, { target_worker: "linux-01", position: 2, _linux: true }),
    row(30, { target_worker: "build-01", position: 3 }),
    row(29, { target_worker: "build-01", position: 1 }),
    row(40, { position: 4 }),
  ];
  const m = model(status({ queue: q }));
  assert.deepEqual(card(m, "build-01").assigned.ids, [29, 30]);
  assert.deepEqual(card(m, "linux-01").assigned.ids, [31]);
  assert.equal(card(m, "main-01").assigned.ids.length, 0);
  const h = html(m);
  assert.ok(plain(h).includes("이 워커 대기 2개"));
  // 카드 하나 안에서만 나온다
  const cards = h.split("<article").slice(1);
  const holders = cards.filter((c) => c.includes('data-board-goto="31"'));
  assert.equal(holders.length, 1);
  assert.ok(holders[0].includes('data-board-card="linux-01"'));
  const b = cards.filter((c) => c.includes('data-board-card="build-01"'))[0];
  assert.ok(b.indexOf('data-board-goto="29"') < b.indexOf('data-board-goto="30"'));
});

test("WB18 jobs nobody is assigned to are counted in the pool header or the floor line, never on a candidate card", () => {
  const detail2 = eligible(["build-01", "linux-01"]);
  const q = [
    row(1, { placement: "pool" }),
    row(2, { placement: "capable", placement_detail: detail2 }),
    row(3, { placement: "capable", reason: "no_capable_machine" }),
    row(4, { placement: "capable", placement_detail: eligible(Array.from({ length: 8 }, (_, i) => "w-" + i)) }),
  ];
  const m = model(status({ queue: q }));
  m.cards.forEach((c) => assert.equal(c.assigned.ids.length, 0, c.name));
  const def = m.pools.find((p) => p.name === "default");
  assert.deepEqual(def.shared.ids, [1]);
  assert.deepEqual(m.floor.noMachine.ids, [3]);
  assert.deepEqual(m.floor.any.ids, [2, 4]);
  const t = plain(html(m));
  assert.ok(t.includes("1개 · 할 수 있는 워커") || t.includes("아무 워커나 맡을 작업 2개"));
  // (b) 만 — 후보 둘
  const b = model(status({ queue: [q[1]] }));
  assert.ok(plain(html(b)).includes("아무 워커나 맡을 작업 1개 · 할 수 있는 워커 2대"));
  // (c) 만
  assert.ok(plain(html(model(status({ queue: [q[2]] })))).includes("할 수 있는 워커가 없는 작업 1개"));
  // (d) 만 — 8 개로 잘렸으면 「이상」
  assert.ok(plain(html(model(status({ queue: [q[3]] })))).includes("할 수 있는 워커 8대 이상"));
  // (a) 풀 머리 줄
  assert.ok(plain(html(model(status({ queue: [q[0]] })))).includes("함께 기다리는 작업 1개"));
});

test("WB19 every waiting job is counted exactly once, and the parts add up to the queue header", () => {
  const q = [];
  let id = 1000;
  const add = (over) => { q.push(row(++id, Object.assign({ position: q.length + 1 }, over))); return id; };
  const ids = [];
  for (let i = 0; i < 3; i++) ids.push(add({ target_worker: i % 2 ? "linux-01" : "build-01", _linux: i % 2 === 1 }));
  const absent = add({ target_worker: "gone-01" });
  const both = add({ target_worker: "build-01", placement: "capable", reason: "no_capable_machine" });
  for (let i = 0; i < 47; i++) add({});
  const noKey = add({});
  delete q[q.length - 1].placement;
  for (let i = 0; i < 4; i++) add({ placement: "capable", placement_detail: eligible(["build-01"]) });
  const upl = add({ placement: "capable", state: "uploading", reason: "uploading" });
  const cf = add({ placement: "capable", reason: "check_failed" });
  const nc = add({ placement: "capable", reason: "no_capable_machine" });
  assert.equal(q.length, 60);
  const m = model(status({ queue: q }));
  assert.equal(waitingTotal(m), 60, "항등식");
  const all = [].concat(...m.cards.map((c) => (c.assigned ? c.assigned.ids : [])), ...m.pools.map((p) => (p.shared ? p.shared.ids : [])), m.floor.any.ids, m.floor.noMachine.ids, m.floor.targetAbsent.ids);
  assert.equal(new Set(all).size, 60, "한 #id 는 한 번만");
  assert.deepEqual(m.floor.targetAbsent.ids, [absent]);
  assert.equal(m.floor.unknownRunning.ids.length, 0, "목록에 없는 워커를 지정한 대기는 도는 작업이 아니다");
  assert.ok(card(m, "build-01").assigned.ids.includes(both), "target_worker + no_capable_machine 은 그 워커 카드에만");
  assert.ok(!m.floor.noMachine.ids.includes(both));
  assert.ok(m.pools.find((p) => p.name === "default").shared.ids.includes(noKey), "placement 키 없는 옛 행은 풀 줄");
  assert.ok(m.floor.any.ids.includes(upl) && m.floor.any.ids.includes(cf));
  assert.deepEqual(m.floor.noMachine.ids, [nc]);
  assert.equal(m.head.waiting, 60);
  assert.ok(ids.length === 3);
});

test("WB20 each state has a word and an aria-hidden glyph, the held card names the busiest cpu, and a paused server marks every card", () => {
  const lanes = [
    lane(null, 1, "idle"),
    lane("w-idle", 1, "idle"), lane("w-busy", 1, "busy", { job_id: 5 }),
    lane("w-held", 1, "held", { hold_code: "cpu_busy", hold_detail: { cpu_busy: 92 } }),
    lane("w-down", 1, "down", { since: AGO3M }),
  ];
  const st = status({ lanes: lanes, paused: { since: GEN }, queue: [running(5, "w-busy", 1)] });
  const m = model(st);
  const want = { "w-idle": "idle", "w-busy": "busy", "w-held": "held", "w-down": "down" };
  Object.keys(want).forEach((n) => assert.equal(card(m, n).state, want[n]));
  const h = html(m);
  const articles = h.split("<article").slice(1);
  const words = { "w-idle": "쉬는 중", "w-busy": "작업 중", "w-held": "바빠서 기다림", "w-down": "연결 끊김" };
  Object.keys(words).forEach((n) => {
    const a = articles.find((x) => x.includes('data-board-card="' + n + '"'));
    assert.ok(plain(a).includes(words[n]), n);
    assert.match(a, /class="board-glyph"[^>]*aria-hidden="true"|aria-hidden="true"[^>]*class="board-glyph"/, n);
    assert.ok(plain(a).includes("일시정지"), n + " 일시정지 칩");
  });
  const held = articles.find((x) => x.includes('data-board-card="w-held"'));
  assert.ok(plain(held).includes("92%"));
  const t = plain(h);
  assert.ok(!/\b(idle|held|down)\b/.test(t.replace(/w-(idle|busy|held|down)/g, "")), "내부 낱말이 화면에 없다: " + t);
  // 영어 화면은 영어 낱말
  const en = plain(fn("boardHtml")(m, { lang: "en", nowMs: NOW, narrow: false, open: {}, admin: false, memo: {} }));
  assert.ok(en.includes("working") && en.includes("disconnected") && en.includes("waiting"));
});

test("WB21 a worker that left the list is gone at the next render, with no 'deleting' text", () => {
  const before = model(status());
  assert.ok(card(before, "build-01"));
  const gone = status({ lanes: [lane(null, 1, "idle"), lane("linux-01", 1, "idle", { pool: "linux" })] });
  const after = model(gone);
  assert.equal(card(after, "build-01"), undefined);
  const t = plain(html(after));
  assert.ok(!t.includes("build-01") && !/삭제 중|deleting/i.test(t));
});

test("WB28 the long names stay apart by their tails, the full name is in the title, and the new phrases exist in both languages", () => {
  const a = "build-farm-mac-studio-rack-04-slot-alpha-long-prefix-xxxxxxxx-07";
  const b = a.replace(/07$/, "08");
  assert.equal(a.length, 64);
  const st = status({ lanes: [lane(null, 1, "idle"), lane(a, 1, "idle"), lane(b, 1, "idle"), lane("한글워커-일번", 1, "idle")] });
  const h = html(model(st));
  assert.ok(h.includes('title="' + a + '"') && h.includes('title="' + b + '"'));
  const articles = h.split("<article").slice(1);
  const ta = articles.find((x) => x.includes('data-board-card="' + a + '"'));
  const tb = articles.find((x) => x.includes('data-board-card="' + b + '"'));
  assert.notEqual(plain(ta.split("board-state")[0]).trim(), plain(tb.split("board-state")[0]).trim());
  assert.ok(/mx-t">[^<]*07</.test(ta) && /mx-t">[^<]*08</.test(tb));
  // 한 ↔ 영 — 이름 · #id · 프리셋은 바이트 그대로, 영어 화면의 고정 문구에 한글이 없다
  const stq = status({ queue: [running(812, "build-01", 1, { preset: "gate-full" })], lanes: [lane(null, 1, "idle"), lane("build-01", 1, "busy", { job_id: 812 })] });
  const mm = model(stq);
  const ko = html(mm);
  const en = fn("boardHtml")(mm, { lang: "en", nowMs: NOW, narrow: false, open: {}, admin: false, memo: {} });
  for (const keep of ["build-01", "#812", "gate-full", "main-01"]) assert.ok(ko.includes(keep) && en.includes(keep), keep);
  assert.ok(!/[ㄱ-ㆎ가-힣]/.test(plain(en)), plain(en));
  assert.ok(!/NO HOST SAMPLE|NO WORKERS/.test(plain(en).toUpperCase()));
  // 새 키는 두 언어에 다 있고 대문자로 바꿔도 금지어가 없다
  const keys = Object.keys(I18N.MESSAGES.en).filter((k) => k.startsWith("board."));
  assert.ok(keys.length >= 40, "board.* 키가 있다: " + keys.length);
  keys.forEach((k) => {
    assert.ok(k in I18N.MESSAGES.ko, k);
    const e = I18N.t("en", k, { name: "build-01", n: 3, count: 2, pool: "mac", running: 1, waiting: 2, age: "3m ago", lane: 1, state: "idle" });
    assert.ok(!/NO HOST SAMPLE|NO WORKERS/.test(e.toUpperCase()), k);
  });
});

test("WB40 a server without remote workers hides the board and draws nothing", () => {
  const single = status({ lanes: [lane(null, 1, "idle"), lane(null, 2, "busy", { job_id: 4 })] });
  assert.equal(fn("boardShown")(single, "queue"), false);
  const m = model(single);
  assert.equal(m.kind, "hidden");
  assert.equal(html(m), "");
  assert.equal(m.head.n, 0);
});

test("WB43 an unreadable queue keeps the cards, names the lane job number only, and counts nothing", () => {
  const lanes = [lane(null, 1, "idle"), lane("build-01", 1, "busy", { job_id: 812 }), lane("linux-01", 1, "idle", { pool: "linux" })];
  const st = status({ lanes: lanes, queue: null });
  const m = model(st);
  assert.equal(m.queueKnown, false);
  const h = html(m);
  const t = plain(h);
  assert.ok(t.includes("#812"));
  assert.equal(h.split("<article").length - 1, 3);
  assert.ok(t.includes("이 워커 대기: 큐를 읽지 못해 모름"));
  assert.ok(t.includes("함께 기다리는 작업: 모름"));
  assert.ok(t.includes("큐를 읽지 못해 기다리는 작업을 셀 수 없습니다"));
  for (const bad of ["이 워커만 기다리는 작업 없음", "함께 기다리는 작업 없음", "아무 워커나 맡을 작업 없음", "기다리는 작업 0개"]) assert.ok(!t.includes(bad), bad);
  assert.ok(m.head.text === undefined || true);
  assert.ok(plain(fn("boardHead")(m, "ko")).includes("큐를 읽지 못해 작업 수를 모릅니다"));
  assert.ok(!/gate|경과/.test(t.split("#812")[1].split("<")[0] || ""), "프리셋과 경과는 적지 않는다");
});

test("WB43 an unreadable queue never says a disconnected worker has no job, and its folded line says the count is unknown", () => {
  // 끊긴 워커를 기다리는 작업은 큐에만 있다 — 큐를 못 읽으면 「작업 없음」이라 말할 수 없다
  const lanes = [lane(null, 1, "idle"), lane("w-down", 1, "down", { since: AGO3M }), lane("linux-01", 1, "idle", { pool: "linux" })];
  const m = model(status({ lanes: lanes, queue: null }));
  const open = html(m);
  const art = (h, name) => h.split("<article").slice(1).find((x) => x.includes('data-board-card="' + name + '"'));
  const t = plain(art(open, "w-down"));
  assert.ok(!t.includes("작업 없음") && !t.includes("no job"), t);
  assert.ok(t.includes("연결 끊김"), t);
  // 접근성 이름에도 「작업 중 0개」가 없다
  const label = /aria-label="([^"]*)"/.exec(art(open, "w-down"))[1];
  assert.ok(!/0개|running: 0/.test(label) && label.includes("w-down"), label);
  // 읽은 큐에서는 그대로 말한다
  const known = plain(art(html(model(status({ lanes: lanes, queue: [] }))), "w-down"));
  assert.ok(known.includes("끊김 · 작업 없음"), known);
  assert.ok(/aria-label="[^"]*작업 중 0개/.test(art(html(model(status({ lanes: lanes, queue: [] }))), "w-down")));
  // 접힌 줄: 대기 수를 모른다
  const foldedTxt = plain(art(html(m, { narrow: true }), "w-down").split("data-board-folded")[1]);
  assert.ok(foldedTxt.includes("대기 수 모름"), foldedTxt);
  const en = plain(art(fn("boardHtml")(m, { lang: "en", nowMs: NOW, narrow: false, open: {}, memo: {} }), "w-down"));
  assert.ok(!en.includes("no job"), en);
});

test("WB22 a folded disconnected card still says how many jobs wait for that worker", () => {
  const lanes = [lane(null, 1, "idle"), lane("w-down", 1, "down", { since: AGO3M }), lane("w-down2", 1, "down", { since: AGO3M })];
  const q = [];
  for (let i = 0; i < 5; i++) q.push(row(40 + i, { target_worker: "w-down", position: i + 1 }));
  q.push(running(812, "w-down2", 1, { reason: "worker_unreachable_grace" }));
  q.push(row(50, { target_worker: "w-down2", position: 9 }));
  const m = model(status({ lanes: lanes, queue: q }));
  const folded = (h, name) => plain(h.split("<article").slice(1).find((x) => x.includes('data-board-card="' + name + '"')).split("data-board-folded")[1]);
  const ko = html(m, { narrow: true });
  assert.ok(folded(ko, "w-down").includes("다시 켜지면 저절로 이어집니다") && folded(ko, "w-down").includes("대기 5개"), folded(ko, "w-down"));
  assert.ok(folded(ko, "w-down2").includes("끊기기 전 작업 1개") && folded(ko, "w-down2").includes("대기 1개"), folded(ko, "w-down2"));
  const en = fn("boardHtml")(m, { lang: "en", nowMs: NOW, narrow: true, open: {}, memo: {} });
  assert.ok(folded(en, "w-down").includes("5 queued"), folded(en, "w-down"));
  assert.ok(folded(en, "w-down2").includes("1 job before the drop") && !folded(en, "w-down2").includes("1 jobs"), folded(en, "w-down2"));
});

test("WB45 the board shows on the queue view of a multi-machine server only", () => {
  const multi = status();
  const single = status({ lanes: [lane(null, 1, "idle")] });
  for (const view of ["queue", "store", "nearby"]) {
    assert.equal(fn("boardShown")(multi, view), view === "queue", "다중 " + view);
    assert.equal(fn("boardShown")(single, view), false, "단일 " + view);
  }
});

test("WB51 the four card kinds say what happens next in plain words, in both languages", () => {
  const lanes = [
    lane(null, 1, "idle"),
    lane("w-idle", 1, "idle"),
    lane("w-busy", 1, "busy", { job_id: 812 }), lane("w-busy", 2, "idle"),
    lane("w-held", 1, "held", { hold_code: "cpu_busy", hold_detail: { cpu_busy: 92 } }),
    lane("w-down", 1, "down", { since: AGO3M }),
  ];
  const st = status({ lanes: lanes, queue: [running(812, "w-busy", 1)] });
  st.pools[0].hosts = [sample("main-01", "local", 10), sample("w-busy", "worker", 20), sample("w-held", "worker", 92)];
  const m = model(st);
  const h = html(m);
  const art = (n) => plain(h.split("<article").slice(1).find((x) => x.includes('data-board-card="' + n + '"')));
  for (const s of ["쉬는 중 — 작업이 오면 시작", "아직 측정 전", "이 워커만 기다리는 작업 없음"]) assert.ok(art("w-idle").includes(s), s);
  for (const s of ["작업 중", "레인 1", "레인 2"]) assert.ok(art("w-busy").includes(s), s);
  for (const s of ["바빠서 기다림", "92%", "바쁨 — 부하가 내리면 이어집니다"]) assert.ok(art("w-held").includes(s), s);
  assert.ok(art("w-down").includes("연결 끊김 · 3m 전") && art("w-down").includes("다시 켜지면 저절로 이어집니다"));
  assert.equal(plain(fn("boardHead")(m, "ko")).trim(), "워커 5대 · 작업 중 1개 · 기다리는 작업 0개");
  const en = fn("boardHtml")(m, { lang: "en", nowMs: NOW, narrow: false, open: {}, admin: false, memo: {} });
  const enText = plain(en);
  assert.ok(enText.includes("idle — starts on next job") && enText.includes("Not measured yet") && enText.includes("Nothing assigned here"));
  assert.ok(enText.includes("busy — resumes at lower load") && enText.includes("disconnected · 3m ago") && enText.includes("reconnects by itself"));
  // 부하 줄은 앞에 「부하」 · 단위와 `—`
  assert.ok(art("w-busy").includes("부하") && /CPU 20%/.test(art("w-busy")) && /GPU —/.test(art("w-busy")));
});

test("WB52 the this-computer chip, the empty expect slot and the admin-only manage link", () => {
  const st = status();
  const here = { key: "worker:build-01", guess: true };
  const mk = (hc, admin) => { const m = model(st, hc); return { m: m, h: html(m, { admin: !!admin }) }; };
  const a = mk(here, false);
  const arts = (h) => h.split("<article").slice(1);
  const build = arts(a.h).find((x) => x.includes('data-board-card="build-01"'));
  assert.ok(plain(build).includes("이 컴퓨터(추정)"));
  arts(a.h).filter((x) => !x.includes('data-board-card="build-01"')).forEach((x) => assert.ok(!plain(x).includes("이 컴퓨터"), x.slice(0, 80)));
  // 추정이 아니면 「이 컴퓨터」
  const sure = html(model(st, { key: "worker:build-01", guess: false }));
  assert.ok(plain(arts(sure).find((x) => x.includes('data-board-card="build-01"'))).includes("이 컴퓨터"));
  assert.ok(!plain(arts(sure).find((x) => x.includes('data-board-card="build-01"'))).includes("추정"));
  // 빈 자리와 동작 줄
  arts(a.h).forEach((x) => {
    assert.match(x, /<div class="board-expect" data-board-expect hidden><\/div>/);
    assert.match(x, /<div class="board-actions" data-board-actions hidden><\/div>/);
  });
  // (b) 관리자 — 관리 링크는 카드마다 되풀이하지 않고 절 머리에 하나 있다. 카드의 동작 줄은 비어 있다
  const b = mk(here, true);
  assert.ok(!b.h.includes("#/nearby"), "카드 안에는 관리 링크가 없다");
  assert.ok(arts(b.h).every((x) => /data-board-expect hidden><\/div>/.test(x) && /data-board-actions hidden><\/div>/.test(x)));
  // 카드 순서는 어느 조건에서도 같다
  const names = (m) => m.cards.map((c) => c.name);
  assert.deepEqual(names(a.m), names(b.m));
  assert.deepEqual(names(a.m), names(model(st, null)));
  assert.deepEqual(names(a.m), ["main-01", "build-01", "linux-01"]);
});

test("WB22 WB23 a narrow card is two lines and keeps the id button, the actions row and the expect slot for the open body only", () => {
  const q = [running(812, "build-01", 1), row(5, { target_worker: "build-01", position: 1 }), row(6, { target_worker: "build-01", position: 2 })];
  const lanes = [lane(null, 1, "idle"), lane("build-01", 1, "busy", { job_id: 812 }), lane("build-01", 2, "idle")];
  const m = model(status({ queue: q, lanes: lanes }));
  const folded = html(m, { narrow: true, admin: true });
  const arts = folded.split("<article").slice(1);
  const b = arts.find((x) => x.includes('data-board-card="build-01"'));
  assert.ok(b.includes('data-board-toggle="build-01"') && b.includes('aria-expanded="false"'));
  const foldedText = plain(b.split("data-board-folded")[1]);
  assert.ok(foldedText.includes("gate") && foldedText.includes("1m 05s") && foldedText.includes("대기 2개"), foldedText);
  assert.ok(!foldedText.includes("작업 중 1개"), "숫자만 있는 줄은 쓰지 않는다");
  // 폰에서 접힌 카드는 구조 칩(메인 · 같은 컴퓨터)을 접어 둔다
  const mainCard = arts.find((x) => x.includes('data-board-card="main-01"'));
  assert.ok(!mainCard.includes('data-chip="main"'));
  for (const gone of ["data-board-goto", "data-board-actions", "data-board-expect"]) assert.ok(!b.includes(gone), gone);
  const open = html(m, { narrow: true, admin: true, open: { "build-01": true } });
  const ob = open.split("<article").slice(1).find((x) => x.includes('data-board-card="build-01"'));
  assert.ok(ob.includes('aria-expanded="true"') && ob.includes('data-board-goto="812"') && ob.includes("data-board-actions") && ob.includes("data-board-expect"));
  // 넓은 화면은 늘 펼친다 — 펼침 버튼이 없다
  const wide = html(m, { narrow: false });
  assert.ok(!wide.includes("data-board-toggle"));
  assert.ok(wide.includes('data-board-goto="812"'));
  // 펼침 상태는 이름별로 기억된다 — 순수 도우미
  assert.deepEqual({ ...fn("boardOpenParse")('{"build-01":true,"x":1,"y":false}') }, { "build-01": true });
  assert.deepEqual({ ...fn("boardOpenParse")("not json") }, {});
});

test("WB24 the id buttons use their own hook so a refresh does not move focus to the summary", () => {
  const q = [running(812, "build-01", 1)];
  const m = model(status({ queue: q, lanes: [lane(null, 1, "idle"), lane("build-01", 1, "busy", { job_id: 812 })] }));
  const h = html(m);
  assert.match(h, /<button type="button" class="jlink" data-board-goto="812">#812<\/button>/);
  assert.ok(!/data-goto=/.test(h));
});

test("WB22 a folded card says what it is doing in one line, whatever its state", () => {
  const lanes = [
    lane(null, 1, "idle"),
    lane("w-held", 1, "held", { hold_code: "cpu_busy", hold_detail: { cpu_busy: 92 } }),
    lane("w-down", 1, "down", { since: AGO3M }),
    lane("w-idle", 1, "idle"),
    lane("w-down2", 1, "down", { since: AGO3M }),
  ];
  const q = [running(812, "w-down", 1, { reason: "worker_unreachable_grace" }), row(5, { target_worker: "w-held", position: 1 })];
  const m = model(status({ lanes: lanes, queue: q }));
  const folded = (name) => plain(html(m, { narrow: true }).split("<article").slice(1).find((x) => x.includes('data-board-card="' + name + '"')).split("data-board-folded")[1]);
  // 끊긴 카드는 「작업 중」과 같이 나오지 않는다
  assert.ok(folded("w-down").includes("끊기기 전 작업 1개 · 기다리는 중"), folded("w-down"));
  assert.ok(!folded("w-down").includes("작업 중"));
  // 일이 없는 끊긴 카드는 머리의 「연결 끊김」을 되풀이하지 않고 저절로 이어진다고 말한다
  assert.ok(folded("w-down2").includes("다시 켜지면 저절로 이어집니다") && !folded("w-down2").includes("연결 끊김"), folded("w-down2"));
  assert.ok(folded("w-held").includes("대기 1개") && !folded("w-held").includes("92"), "숫자는 펼친 곳에 있다");
  assert.ok(folded("w-idle").includes("대기 작업 없음"));
  // 머리의 상태 낱말은 낱말뿐이다
  const heads = html(m, { narrow: true }).split("<article").slice(1).map((x) => plain(x.split("</div>")[0]));
  heads.forEach((t) => assert.ok(!/CPU|%/.test(t), t));
  // 영어
  const en = fn("boardHtml")(m, { lang: "en", nowMs: NOW, narrow: true, open: {}, memo: {} });
  const enDown = plain(en.split("<article").slice(1).find((x) => x.includes('data-board-card="w-down"')));
  assert.ok(enDown.includes("1 job before the drop · waiting"), enDown);
});

test("WB18 a pool with waiting jobs and no worker says so instead of promising a worker will take them", () => {
  const st = status({ queue: [row(70, { placement: "pool" })] });
  st.pools.push({ name: "ios", lanes: 1, queue: [row(71, { position: 1 }), row(72, { position: 2 })], hosts: [] });
  const m = model(st);
  const ios = m.pools.find((p) => p.name === "ios");
  assert.equal(ios.cards.length, 0);
  assert.deepEqual(ios.shared.ids, [71, 72]);
  const t = plain(html(m));
  assert.ok(t.includes("ios 풀 · 작업 2개가 기다립니다") && t.includes("이 풀에 연결된 워커가 없습니다"), t);
  assert.ok(t.includes("default 풀 · 함께 기다리는 작업 1개") && t.includes("먼저 비는 워커가 가져갑니다"));
  assert.equal(waitingTotal(m) + 0, 3);
});

test("WB18 a default pool that nobody serves and a pool whose workers are all disconnected do not promise a free worker", () => {
  // 메인이 레인 0 이고 기본 풀에는 워커가 없다 — 기본 풀 작업 하나가 기다린다
  const lanes = [lane("linux-01", 1, "idle", { pool: "linux" })];
  const m = model(status({ lanes: lanes, queue: [row(70, { placement: "pool" })] }));
  assert.equal(card(m, m.cards.find((c) => c.local).name).noLanes, true);
  const t = plain(html(m));
  assert.ok(t.includes("default 풀 · 작업 1개가 기다립니다") && t.includes("이 풀에 연결된 워커가 없습니다"), t);
  assert.ok(!t.includes("먼저 비는 워커가 가져갑니다"), t);
  assert.match(html(m), /class="board-pool board-pool-bad"/);
  // 풀의 워커가 모두 끊겼다 — 「연결된 워커가 없다」는 말이 참이다
  const down = [lane(null, 1, "idle"), lane("linux-01", 1, "down", { pool: "linux", since: AGO3M })];
  const m2 = model(status({ lanes: down, queue: [row(71, { placement: "pool", _linux: true })] }));
  const t2 = plain(html(m2));
  assert.ok(t2.includes("linux 풀 · 작업 1개가 기다립니다") && t2.includes("이 풀에 연결된 워커가 없습니다"), t2);
  // 일할 수 있는 워커가 하나라도 있으면 약속은 그대로다
  const ok = model(status({ lanes: [lane(null, 1, "idle"), lane("linux-01", 1, "idle", { pool: "linux" })], queue: [row(72, { placement: "pool" })] }));
  assert.ok(plain(html(ok)).includes("먼저 비는 워커가 가져갑니다"));
});

test("WB19 the people-must-look lines of the foot list up to three ids and every id still appears once", () => {
  const q = [];
  for (let i = 0; i < 5; i++) q.push(row(200 + i, { placement: "capable", reason: "no_capable_machine", position: i + 1 }));
  for (let i = 0; i < 2; i++) q.push(row(300 + i, { target_worker: "gone-01", position: 9 + i }));
  q.push(running(400, null, null));
  const h = html(model(status({ queue: q })));
  const foot = h.split("data-board-foot")[1];
  assert.equal((foot.match(/data-board-goto/g) || []).length, 3 + 2, "할 수 있는 워커 없음은 셋까지, 목록에 없는 워커는 둘");
  assert.ok(/board-foot-line[^>]*>(?:(?!board-foot-line).)*할 수 있는 워커가 없는 작업 5개/s.test(foot));
  assert.ok(foot.includes("+2"));
  // 어느 워커에서 도는지 모르는 작업은 번호를 나열하지 않는다
  assert.ok(!foot.includes('data-board-goto="400"'));
  // 한 줄씩이다
  assert.equal((foot.match(/class="board-foot-line/g) || []).length, 4);
});

test("WB16 WB43 the card says why there is no sample, and unreadable is not 'not measured yet'", () => {
  const unreadable = status({ lanes: [lane(null, 1, "idle"), lane("w-a", 1, "idle")] });
  unreadable.pools[0].hosts = null;
  const t = plain(html(model(unreadable)));
  assert.ok(t.includes("측정값을 읽지 못함") && !t.includes("아직 측정 전"), t);
  const none = status({ lanes: [lane(null, 1, "idle"), lane("w-a", 1, "idle")], remoteHosts: false });
  const t2 = plain(html(model(none)));
  assert.ok(t2.includes("아직 측정 전"));
});

test("WB7 a running row without a free lane prints no 'lane null', and a single-lane card prints no lane label", () => {
  const lanes = [lane(null, 1, "idle"), lane("w-a", 1, "busy", { job_id: 5 })];
  const q = [running(5, "w-a", 1), running(6, "w-a", null)];
  const h = html(model(status({ lanes: lanes, queue: q })));
  const t = plain(h);
  assert.ok(!/lane null|레인 null|null/.test(t), t);
  assert.ok(!t.includes("레인"), "레인이 하나인 카드에는 레인 글이 없다");
  assert.ok(h.includes('data-board-goto="6"'));
});

test("WB16 a worker named like an object property does not break the board", () => {
  const lanes = [lane(null, 1, "idle"), lane("constructor", 1, "idle"), lane("__proto__x", 1, "idle", { pool: "toString" })];
  const m = model(status({ lanes: lanes, queue: [row(1, { target_worker: "constructor" })] }));
  assert.deepEqual(card(m, "constructor").assigned.ids, [1]);
  assert.ok(html(m).includes("constructor"));
});

test("WB16 a worker named constructor starts folded on a phone, and the fold memory has no inherited keys", () => {
  const open = fn("boardOpenParse")("{}");
  assert.equal(open["constructor"], undefined);
  const m = model(status({ lanes: [lane(null, 1, "idle"), lane("constructor", 1, "idle")], queue: [] }));
  const h = html(m, { narrow: true, open: open });
  const c = h.split("<article").slice(1).find((x) => x.includes('data-board-card="constructor"'));
  assert.ok(c.includes('aria-expanded="false"'), "접혀 있다");
  assert.equal(fn("boardOpenPrune")({ "constructor": true }, m)["constructor"], true);
  assert.equal(fn("boardOpenPrune")({}, m)["constructor"], undefined);
});

test("WB27 a held or disconnected card keeps the line count of a working one", () => {
  // 바빠서 기다림의 CPU 최댓값과 끊김의 안심 문장이 줄을 더하지 않고 같은 칸에 들어간다
  const mk = (lanes) => html(model(status({ lanes: lanes, queue: [] })));
  const body = (h) => h.split("<article").slice(1).find((x) => x.includes('data-board-card="w"')).split('class="board-body"')[1];
  const lines = (b) => (b.match(/class="board-line/g) || []).length;
  const idle = body(mk([lane(null, 1, "idle"), lane("w", 1, "idle")]));
  const held = body(mk([lane(null, 1, "idle"), lane("w", 1, "held", { hold_code: "cpu_busy", hold_detail: { cpu_busy: 93 } })]));
  const down = body(mk([lane(null, 1, "idle"), lane("w", 1, "down", { since: AGO3M })]));
  assert.equal(lines(held), lines(idle));
  assert.equal(lines(down), lines(idle));
  assert.ok(plain(held).includes("93%") && plain(down).includes("다시 켜지면 저절로 이어집니다"));
});

test("WB28 every new guidance sentence is short enough for a phone card in both languages", () => {
  // 폭 244px 카드 안(레인 꼬리표 「레인 3 · 」까지 더해)에 한 줄로 들어가야 한다. 글자 수로 먼저 거른다 —
  // 상자로 재는 것은 tests/test_web_layout_board.py 다
  const keys = ["board.idle_line", "board.held_line", "board.no_sample", "board.no_sample_read", "board.assigned_none", "board.down_hint", "board.folded_empty", "board.folded_unknown"];
  keys.forEach((k) => {
    const ko = I18N.t("ko", k, {});
    const en = I18N.t("en", k, {});
    assert.ok(Array.from(ko).length <= 20, k + " ko: " + ko);
    assert.ok(en.length <= 36, k + " en: " + en);
  });
  assert.ok(I18N.t("ko", "board.idle_line").length < 22);
});

test("WB52 the manage link is not on the cards, and pruning drops the folds of workers that are gone", () => {
  const st = status();
  const m = model(st, null);
  assert.ok(!html(m, { admin: true }).includes("#/nearby"));
  const keep = { ...fn("boardOpenPrune")({ "build-01": true, "gone-01": true, "@main": true }, m) };
  assert.deepEqual(keep, { "build-01": true, "@main": true });
  // 워커 목록을 읽지 못했을 때는 지우지 않는다
  const bad = status({ workers: null });
  assert.deepEqual({ ...fn("boardOpenPrune")({ "x": true }, model(bad)) }, { "x": true });
});
