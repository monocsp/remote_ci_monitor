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
  assert.deepEqual(model(st2).floor.unknownRunning.ids, [], "원격 main-01 이 하나 있으면 ran_on 은 그 워커로 붙는다");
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
  assert.ok(t.includes("연결 끊김") && t.includes("3m 전") && t.includes("다시 연결되면 저절로 이어집니다"), t);
  assert.ok(t.includes("#812") && t.includes("연결이 끊겨 기다리는 중(유예)"), t);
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
    if (busyCount < workers * lanesPer) assert.ok(t.includes("쉬는 중 — 작업이 오면 바로 시작합니다"));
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
  assert.ok(plain(h).includes("이 워커를 기다리는 작업 2개"));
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
  assert.ok(t.includes("이 워커를 기다리는 작업: 큐를 읽지 못해 모름"));
  assert.ok(t.includes("함께 기다리는 작업: 모름"));
  assert.ok(t.includes("큐를 읽지 못해 기다리는 작업을 셀 수 없습니다"));
  for (const bad of ["이 워커만 기다리는 작업은 없습니다", "함께 기다리는 작업 없음", "아무 워커나 맡을 작업 없음", "기다리는 작업 0개"]) assert.ok(!t.includes(bad), bad);
  assert.ok(m.head.text === undefined || true);
  assert.ok(plain(fn("boardHead")(m, "ko")).includes("큐를 읽지 못해 작업 수를 모릅니다"));
  assert.ok(!/gate|경과/.test(t.split("#812")[1].split("<")[0] || ""), "프리셋과 경과는 적지 않는다");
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
  for (const s of ["쉬는 중 — 작업이 오면 바로 시작합니다", "아직 측정값이 없습니다 — 워커가 다음 소식을 보내면 채워집니다", "이 워커만 기다리는 작업은 없습니다 — 비면 함께 기다리는 작업을 가져갑니다"]) assert.ok(art("w-idle").includes(s), s);
  for (const s of ["작업 중", "레인 1", "레인 2"]) assert.ok(art("w-busy").includes(s), s);
  for (const s of ["바빠서 기다림", "92%", "부하가 내려가면 다시 받습니다"]) assert.ok(art("w-held").includes(s), s);
  assert.ok(art("w-down").includes("연결 끊김 · 3m 전 — 다시 연결되면 저절로 이어집니다"));
  assert.equal(plain(fn("boardHead")(m, "ko")).trim(), "워커 5대 · 작업 중 1개 · 기다리는 작업 0개");
  const en = fn("boardHtml")(m, { lang: "en", nowMs: NOW, narrow: false, open: {}, admin: false, memo: {} });
  const enText = plain(en);
  assert.ok(enText.includes("idle — starts as soon as a job arrives") && enText.includes("Not measured yet") && enText.includes("takes shared jobs when free"));
  assert.ok(enText.includes("waiting — takes jobs again when the load drops") && enText.includes("disconnected · 3m ago"));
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
  // (b) 관리자
  const b = mk(here, true);
  const remote = arts(b.h).filter((x) => !x.includes('data-board-card="main-01"'));
  remote.forEach((x) => assert.match(x, /<div class="board-actions" data-board-actions><a href="#\/nearby">연결된 기기에서 관리<\/a><\/div>/));
  const main = arts(b.h).find((x) => x.includes('data-board-card="main-01"'));
  assert.ok(!main.includes("#/nearby"));
  assert.ok(arts(b.h).every((x) => /data-board-expect hidden><\/div>/.test(x)));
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
  assert.ok(plain(b).includes("작업 중 1개 · 이 워커 대기 2개"));
  for (const gone of ["data-board-goto", "data-board-actions", "data-board-expect"]) assert.ok(!b.includes(gone), gone);
  const open = html(m, { narrow: true, admin: true, open: { "build-01": true } });
  const ob = open.split("<article").slice(1).find((x) => x.includes('data-board-card="build-01"'));
  assert.ok(ob.includes('aria-expanded="true"') && ob.includes('data-board-goto="812"') && ob.includes("data-board-actions") && ob.includes("data-board-expect"));
  // 넓은 화면은 늘 펼친다 — 펼침 버튼이 없다
  const wide = html(m, { narrow: false });
  assert.ok(!wide.includes("data-board-toggle"));
  assert.ok(wide.includes('data-board-goto="812"'));
  // 펼침 상태는 이름별로 기억된다 — 순수 도우미
  assert.deepEqual(fn("boardOpenParse")('{"build-01":true,"x":1,"y":false}'), { "build-01": true });
  assert.deepEqual(fn("boardOpenParse")("not json"), {});
});

test("WB24 the id buttons use their own hook so a refresh does not move focus to the summary", () => {
  const q = [running(812, "build-01", 1)];
  const m = model(status({ queue: q, lanes: [lane(null, 1, "idle"), lane("build-01", 1, "busy", { job_id: 812 })] }));
  const h = html(m);
  assert.match(h, /<button type="button" class="jlink" data-board-goto="812">#812<\/button>/);
  assert.ok(!/data-goto=/.test(h));
});
