// M12 PR2 — 이 브라우저는 어느 컴퓨터인가(docs/m12-workplan.md §4.1 · §4.3 ~ §4.5).
//
// 순수 함수만 본다: `computerList` · `hereComputer` · `hereSample` · `hostLabText` · `nameCap` ·
// `hereYours` · `hereNeedsLook` · `adoptHashToken` · `raceDeadline`. 이름 · 주소는 명세 §1.2 의
// 것이다(메인 main-01 · 워커 build-01 · linux-01 · 문서용 대역). 모든 시험 이름에 시나리오 ID 를 단다.

const { test } = require("node:test");
const assert = require("node:assert/strict");
const { load } = require("./helpers");

const rcm = load();
const GEN = "2026-12-03T00:00:00Z";
const SAMPLE_AT = "2026-12-03T00:00:00Z";

// 함수가 없으면 ReferenceError 가 아니라 단언으로 빨개지게 한다
function fn(name) {
  assert.equal(typeof rcm[name], "function", "rcm." + name + " is exported");
  return rcm[name];
}

function sample(name, source, cpu, extra) {
  return Object.assign({
    name: name, source: source, sampled_at: SAMPLE_AT, age_seconds: 1, stale: false, interval_seconds: 5,
    os: "linux", cores: 8, load: [1, 1, 1], cpu: { busy: cpu }, memory: { total_bytes: 100, used_bytes: 10 },
    gpu: { util_pct: 5 }, disk: { used_bytes: 10, total_bytes: 100, free_bytes: 100 * 1024 ** 3 },
  }, extra || {});
}
function lane(worker, laneNo, state, extra) {
  return Object.assign({
    lane: laneNo, state: state, job_id: null, error: null, since: GEN, worker: worker,
    display_name: worker ? worker : null, pool: "default", host_key: worker ? "hk-" + worker : "hk-main",
  }, extra || {});
}
// 기본: 메인(레인 1) + 원격 워커 build-01(기본 풀, 레인 2) · linux-01(풀 linux, 레인 1)
function status(over) {
  const o = Object.assign({ remoteHosts: true }, over || {});
  const lanes = o.lanes || [
    lane(null, 1, "idle"),
    lane("build-01", 1, "idle"), lane("build-01", 2, "idle"),
    lane("linux-01", 1, "idle", { pool: "linux" }),
  ];
  const defHosts = o.defHosts !== undefined ? o.defHosts : [sample("main-01", "local", 10)]
    .concat(o.remoteHosts ? [sample("build-01", "worker", 90)] : []);
  return {
    schema_version: 1, generated_at: GEN, display_timezone: "Asia/Seoul",
    server: { lanes: 1, workers: lanes, machines: [] },
    presets: [],
    pools: [
      { name: "default", lanes: 1, queue: o.queue === undefined ? [] : o.queue, hosts: defHosts, hosts_error: null },
      { name: "linux", lanes: 1, queue: o.queue === undefined ? [] : [], hosts: o.linuxHosts !== undefined ? o.linuxHosts : [sample("linux-01", "worker", 30)] },
    ],
  };
}
function row(id, over) {
  return Object.assign({
    id: id, state: "queued", reason: "waiting_for_lane", position: id, lane: null, requester: { name: "bob" },
    joiners: [], estimate: {}, ran_on: null, target_worker: null, placement: "pool", created_at: GEN,
  }, over || {});
}
const TOKEN = (workers, extra) => Object.assign({
  how: "token", guess: false, computer: { label: workers[0] || "alice-mac", local: false, workers: workers },
}, extra || {});
const ADDRESS = (workers) => ({ how: "address", guess: true, computer: { label: workers[0], local: false, workers: workers } });
const here = (st, picked, answer, page, viaLink) => fn("hereComputer")(st, picked, answer, page || "example.test", !!viaLink);

test("WB1 the host column follows the picked remote computer, in the default pool and in a named pool", () => {
  for (const pool of ["default", "mac"]) {
    const lanes = [lane(null, 1, "idle"), lane("build-01", 1, "idle", { pool: pool })];
    const st = status({ lanes: lanes, remoteHosts: pool === "default" });
    if (pool !== "default") { st.pools.push({ name: "mac", lanes: 1, queue: [], hosts: [sample("build-01", "worker", 90)] }); }
    const hc = here(st, "worker:build-01", undefined);
    const s = fn("hereSample")(st, hc);
    assert.equal(s.state, "ok", pool);
    assert.equal(s.host.cpu.busy, 90, pool);
    assert.equal(s.name, "build-01", pool);
    assert.equal(s.server, false, pool);
    assert.equal(fn("hostPressure")(s.host).cpu, 90);
  }
});

test("WB2 the host column follows the local computer when it is picked", () => {
  const st = status();
  const s = fn("hereSample")(st, here(st, "main:main-01", undefined));
  assert.equal(s.state, "ok");
  assert.equal(s.host.cpu.busy, 10);
  assert.equal(s.name, "main-01");
  assert.equal(s.server, false);
});

test("WB3 an unknown computer shows the server's own numbers and says whose they are", () => {
  const st = status();
  const hc = here(st, null, null);
  assert.equal(hc.key, null);
  assert.equal(hc.asking, false);
  const s = fn("hereSample")(st, hc);
  assert.equal(s.state, "ok");
  assert.equal(s.host.cpu.busy, 10);
  assert.equal(s.server, true);
  assert.equal(s.name, "main-01");
  assert.equal(fn("hostOwnerText")(s, "ko"), "main-01(서버)");
  assert.equal(fn("hostOwnerText")(s, "en"), "main-01 (server)");
  const line = fn("hereLine")(st, hc, "ko");
  assert.equal(line.basis, "이 컴퓨터를 모릅니다 — 서버 main-01 기준으로 보입니다");
  assert.ok(!/골라|고르세요/.test(line.basis));
});

test("WB4 the order is picked, token, page address, request address, unknown", () => {
  const st = status();
  const tok = TOKEN(["linux-01"]);
  assert.equal(here(st, "worker:build-01", tok, "127.0.0.1").key, "worker:build-01");
  const byToken = here(st, null, tok, "127.0.0.1");
  assert.equal(byToken.key, "worker:linux-01");
  assert.equal(byToken.how, "token");
  const byPage = here(st, null, ADDRESS(["build-01"]), "127.0.0.1");
  assert.equal(byPage.key, "local");
  assert.equal(byPage.how, "page");
  const byAddr = here(st, null, ADDRESS(["build-01"]), "example.test");
  assert.equal(byAddr.key, "worker:build-01");
  assert.equal(byAddr.how, "address");
  assert.equal(byAddr.guess, true);
  const none = here(st, null, null, "example.test");
  assert.equal(none.key, null);
  assert.equal(none.how, null);
  const owner = fn("hostOwnerText")(fn("hereSample")(st, none), "ko");
  assert.equal(owner, "main-01(서버)");
});

test("WB5 a computer without a sample says disconnected or not measured, never the main numbers", () => {
  const down = status({ lanes: [lane(null, 1, "idle"), lane("build-01", 1, "down"), lane("build-01", 2, "down")], remoteHosts: false });
  const a = fn("hereSample")(down, here(down, "worker:build-01", undefined));
  assert.equal(a.state, "down");
  assert.equal(a.host, null);
  assert.equal(a.name, "build-01");
  const idle = status({ remoteHosts: false });
  const b = fn("hereSample")(idle, here(idle, "worker:build-01", undefined));
  assert.equal(b.state, "none");
  assert.equal(b.host, null);
  // (b) 낡은 표본은 숫자와 함께 그대로 — 판정은 오늘의 `hostPressure`
  const stale = status();
  stale.pools[0].hosts[1].stale = true;
  const c = fn("hereSample")(stale, here(stale, "worker:build-01", undefined));
  assert.equal(c.state, "ok");
  assert.equal(c.host.stale, true);
  // (c) cpu 만 null
  const part = status();
  part.pools[0].hosts[1].cpu = null;
  const d = fn("hereSample")(part, here(part, "worker:build-01", undefined));
  assert.equal(d.state, "ok");
  assert.equal(fn("hostPressure")(d.host).verdict, "partial");
});

test("WB6 a pool whose host list could not be read is unavailable, not no-sample", () => {
  const st = status({ defHosts: null });
  const s = fn("hereSample")(st, here(st, "worker:build-01", undefined));
  assert.equal(s.state, "unavailable");
  assert.equal(s.host, null);
  assert.equal(s.name, "build-01");
});

test("WB10 a worker on the main computer is the same computer and one sample is drawn", () => {
  const lanes = [lane(null, 1, "idle", { host_key: "hk-main" }), lane("main-01-w", 1, "idle", { host_key: "hk-main" })];
  const st = status({ lanes: lanes, defHosts: [sample("main-01", "local", 12), sample("main-01-w", "worker", 14)] });
  const list = fn("computerList")(st);
  assert.equal(list.computers.length, 1, "one computer: the main one");
  assert.deepEqual(list.local.workers, ["main-01-w"]);
  const s = fn("hereSample")(st, here(st, "main:main-01", undefined));
  assert.equal(s.host.cpu.busy, 12);
  assert.equal(s.name, "main-01");
});

test("WB11 the pressure memory is keyed by source and name", () => {
  const memo = {};
  const local = sample("main-01", "local", 85);
  const worker = sample("main-01", "worker", 85);
  assert.equal(fn("pressureMemo")(memo, local).verdict, "busy");
  const down = (s) => Object.assign({}, s, { cpu: { busy: 82 } });
  assert.equal(fn("pressureMemo")(memo, down(worker)).verdict, "fine");
  assert.equal(fn("pressureMemo")(memo, down(local)).verdict, "busy");
  assert.notEqual(fn("hostKey")(local), fn("hostKey")(worker));
});

function waitingStuck() {
  return [
    row(821, { state: "running", reason: "stuck", lane: 1, ran_on: "linux-01", requester: { name: "bob" } }),
    row(822, { reason: "check_failed", target_worker: "linux-01", placement: "capable" }),
  ];
}

test("WB13 with only other computers' trouble the positive sentence is not used", () => {
  const st = status({ queue: waitingStuck() });
  st.pools[0].queue[0].estimate = { overdue: true, stuck: true, elapsed_seconds: 100 };
  const hc = here(st, "worker:build-01", undefined);
  const nm = rcm.notMoving(st, null, "ko");
  assert.equal(nm.kind, "list");
  const out = fn("hereNeedsLook")(nm, st, hc, null);
  assert.equal(out.kind, "clear_here");
  assert.equal(out.others, 2);
  // 큐를 못 읽음 → 알 수 없음 그대로
  const unreadable = status({ queue: null });
  unreadable.pools.forEach((p) => { p.queue = null; });
  const unk = fn("hereNeedsLook")(rcm.notMoving(unreadable, null, "ko"), unreadable, here(unreadable, "worker:build-01", undefined), null);
  assert.equal(unk.kind, "unknown");
  // 이 컴퓨터의 일이 있으면 그 줄은 그대로 그리고 다른 컴퓨터는 접는다
  const mixed = status({ queue: waitingStuck().concat([row(823, { reason: "check_failed", target_worker: "build-01", placement: "capable" })]) });
  const two = fn("hereNeedsLook")(rcm.notMoving(mixed, null, "ko"), mixed, here(mixed, "worker:build-01", undefined), null);
  assert.equal(two.kind, "list");
  assert.deepEqual(two.lines.map((l) => l.jobId), [823]);
  assert.equal(two.others, 2);
});

test("WB14 my jobs are the token's jobs plus this computer's, each once, with a tag", () => {
  const q = [
    row(801, { requester: { name: "alice" }, target_worker: "linux-01", placement: "capable" }),
    row(812, { state: "running", reason: "running", lane: 1, ran_on: "build-01", requester: { name: "bob" } }),
    row(813, { state: "running", reason: "running", lane: 2, ran_on: "build-01", requester: { name: "alice" } }),
  ];
  const st = status({ queue: q });
  st.server.workers[1] = lane("build-01", 1, "busy", { job_id: 812 });
  st.server.workers[2] = lane("build-01", 2, "busy", { job_id: 813 });
  const out = fn("hereYours")(st, "alice", here(st, "worker:build-01", undefined), "ko");
  assert.equal(out.kind, "list");
  const ids = out.lines.map((l) => l.jobId);
  assert.equal(new Set(ids).size, ids.length);
  const l812 = out.lines.find((l) => l.jobId === 812);
  assert.equal(l812.tag, "running");
  assert.equal(l812.tagText, "이 컴퓨터에서 도는 중");
  assert.equal(out.lines.find((l) => l.jobId === 813).tag, "mine");
  assert.equal(out.more, 1);
});

test("WB36 a picked computer that is gone falls back to the automatic answer and keeps the pick", () => {
  const st = status();
  const hc = here(st, "worker:old-01", TOKEN(["linux-01"]));
  assert.equal(hc.key, "worker:linux-01");
  assert.equal(hc.missing, "old-01");
  const line = fn("hereLine")(st, hc, "ko");
  assert.ok(line.basis.includes("고른 컴퓨터(old-01)가 지금 목록에 없어 자동으로 찾은 컴퓨터로 보입니다"), line.basis);
  assert.ok(line.basis.includes("linux-01"));
  const back = status({ lanes: [lane(null, 1, "idle"), lane("old-01", 1, "idle")] });
  const again = here(back, "worker:old-01", TOKEN(["linux-01"]));
  assert.equal(again.key, "worker:old-01");
  assert.equal(again.missing, null);
});

test("WB37 no token but a known computer: this computer's running job and the add-token tail", () => {
  const q = [row(812, { state: "running", reason: "running", lane: 1, ran_on: "build-01" })];
  const st = status({ queue: q });
  st.server.workers[1] = lane("build-01", 1, "busy", { job_id: 812 });
  const hc = here(st, null, ADDRESS(["build-01"]));
  const out = fn("hereYours")(st, null, hc, "ko");
  assert.equal(out.kind, "list");
  assert.equal(out.lines[0].jobId, 812);
  assert.equal(out.lines[0].tagText, "이 컴퓨터에서 도는 중");
  assert.equal(out.addToken, true);
  assert.equal(rcm.yourJobs(st, null, "ko").kind, "no_token", "an unknown computer keeps today's wording");
});

test("WB42 and WB55 the host label is built by one function and keeps the owner", () => {
  const text = fn("hostLabText");
  assert.equal(text("3s ago", "build-01", "en"), "Host pressure · build-01 · sampled 3s ago");
  assert.equal(text("3초 전", "main-01(서버)", "ko"), "호스트 부하 · main-01(서버) · 3초 전 측정");
  assert.equal(text(null, "build-01", "ko"), "호스트 부하 · build-01");
  assert.equal(text("3s ago", null, "en"), "Host pressure · sampled 3s ago");
  assert.equal(text(null, null, "ko"), "호스트 부하");
  const long = "a".repeat(55) + "-07";
  const capped = fn("nameCap")(long, 24);
  assert.ok(capped.length < long.length);
  assert.ok(capped.includes("…") && capped.endsWith("-07"), capped);
  assert.ok(rcm.midSplit(long)[1].length > 0);
  assert.equal(fn("nameCap")("build-01", 24), "build-01");
  assert.ok(text("3s ago", long, "en").includes("-07"));
  assert.ok(!text("3s ago", long, "en").includes(long));
});

test("WB44 an unreadable queue is unknown for both token states", () => {
  const st = status();
  st.pools.forEach((p) => { p.queue = null; });
  const hc = here(st, "worker:build-01", undefined);
  assert.equal(fn("hereYours")(st, null, hc, "ko").kind, "unknown");
  assert.equal(fn("hereYours")(st, "alice", hc, "ko").kind, "unknown");
  assert.ok(!fn("hereYours")(st, null, hc, "ko").addToken);
  assert.equal(fn("hereNeedsLook")(rcm.notMoving(st, null, "ko"), st, hc, null).kind, "unknown");
});

test("WB47 a token answer naming a worker that is not in the list is no answer", () => {
  const st = status();
  const answer = TOKEN(["old-01"], { computer: { label: "old-pc", local: false, workers: ["old-01"] } });
  const far = here(st, null, answer, "example.test");
  assert.equal(far.key, null);
  assert.equal(fn("hostOwnerText")(fn("hereSample")(st, far), "ko"), "main-01(서버)");
  const loop = here(st, null, answer, "127.0.0.1");
  assert.equal(loop.key, "local");
  assert.equal(loop.how, "page");
  const s = fn("hereSample")(st, loop);
  assert.equal(s.server, false);
  assert.equal(fn("hostOwnerText")(s, "ko"), "main-01");
});

test("WB50 an address guess says guess, and picking the computer removes the mark", () => {
  const st = status();
  const hc = here(st, null, ADDRESS(["build-01"]));
  assert.equal(hc.how, "address");
  assert.equal(fn("hereLine")(st, hc, "ko").basis, "이 컴퓨터: build-01(추정)");
  assert.equal(fn("hereLine")(st, hc, "ko").how, "address");
  const picked = here(st, "worker:build-01", ADDRESS(["build-01"]));
  assert.equal(picked.how, "picked");
  assert.equal(fn("hereLine")(st, picked, "ko").basis, "이 컴퓨터: build-01");
  assert.equal(fn("hereLine")(st, picked, "ko").how, "picked");
});

test("WB53 a picked main follows its name when the main computer was replaced", () => {
  const lanes = [lane(null, 1, "idle", { host_key: "hk-new" }), lane("main-01", 1, "idle", { host_key: "hk-old" })];
  const st = status({ lanes: lanes, defHosts: [sample("build-01", "local", 20), sample("main-01", "worker", 55)] });
  const hc = here(st, "main:main-01", undefined);
  assert.equal(hc.key, "worker:main-01");
  assert.equal(hc.missing, null);
  const s = fn("hereSample")(st, hc);
  assert.equal(s.host.cpu.busy, 55);
  assert.equal(s.name, "main-01");
  const gone = status({ lanes: [lane(null, 1, "idle", { host_key: "hk-new" })], defHosts: [sample("build-01", "local", 20)] });
  const miss = here(gone, "main:main-01", undefined);
  assert.equal(miss.missing, "main-01");
  assert.equal(miss.key, null);
  assert.equal(here(status(), "main:main-01", undefined).key, "local");
});

test("WB54 not asked yet and no answer are different states", () => {
  const st = status();
  const asking = here(st, null, undefined);
  assert.equal(asking.asking, true);
  assert.equal(asking.key, null);
  const none = here(st, null, null);
  assert.equal(none.asking, false);
  const ko = (hc) => fn("hereLine")(st, hc, "ko").basis;
  assert.equal(ko(asking), "이 컴퓨터를 찾는 중 — 서버 main-01 기준으로 보입니다");
  assert.equal(ko(none), "이 컴퓨터를 모릅니다 — 서버 main-01 기준으로 보입니다");
});

test("WB56 the hash value is returned as written, the address bar is cleaned, nothing is stored", () => {
  const ticket = "lt-" + "AbC_-9".repeat(7) + "x"; // 3 + 43
  assert.equal(ticket.length, 3 + 43);
  const token43 = "T".repeat(43);
  function run(hash) {
    const loc = { hash: hash, pathname: "/", search: "" };
    const calls = [];
    const hist = { replaceState: (a, b, url) => { calls.push(url); loc.hash = "#/"; } };
    const out = fn("adoptHashToken")(hash.startsWith("#/moved/") ? "#/moved/" : "#/token/", loc, hist);
    return { out: out, calls: calls, hash: loc.hash };
  }
  const a = run("#/token/" + ticket);
  assert.equal(a.out, ticket);
  assert.deepEqual(a.calls, ["/#/"]);
  for (const bad of ["#/token/" + Buffer.from(ticket).toString("base64url"), "#/token/lt-" + "a".repeat(42), "#/token/" + token43]) {
    const r = run(bad);
    assert.equal(r.out, null, bad);
    assert.equal(r.hash, "#/", bad);
  }
  assert.equal(run("#/moved/" + token43).out, token43);
  assert.equal(run("#/moved/" + token43 + "x").out, null);
  const other = { hash: "#/jobs/812", pathname: "/", search: "" };
  assert.equal(fn("adoptHashToken")("#/token/", other, { replaceState() { throw new Error("must not touch"); } }), null);
  assert.equal(other.hash, "#/jobs/812");
});

test("WB57 the token guess follows the server, not the person's pick", () => {
  const st = status();
  const guess = TOKEN(["build-01"], { guess: true });
  const d = here(st, null, guess);
  assert.equal(d.how, "token");
  assert.equal(d.guess, true);
  assert.equal(d.tokenGuess, true);
  assert.equal(fn("hereLine")(st, d, "ko").basis, "이 컴퓨터: build-01(추정)");
  const e = here(st, null, guess, "example.test", true);
  assert.equal(e.guess, false);
  assert.equal(e.tokenGuess, false);
  const f = here(st, "worker:build-01", guess);
  assert.equal(f.how, "token");
  assert.equal(f.guess, false);
  assert.equal(f.tokenGuess, true);
  const g = here(st, "worker:linux-01", guess);
  assert.equal(g.how, "picked");
  assert.equal(g.tokenGuess, true);
  assert.equal(fn("hostOwnerText")(fn("hereSample")(st, g), "ko"), "linux-01");
  // 화면 주소가 루프백이고 토큰 답이 로컬이면 확실
  const local = here(st, null, { how: "token", guess: true, computer: { label: "main-01", local: true, workers: [] } }, "localhost");
  assert.equal(local.key, "local");
  assert.equal(local.guess, false);
});

test("WB58 the answer is asked again when a worker joins, leaves or returns, and after a network error", () => {
  const plan = fn("hereRefreshPlan");
  const up = (idle) => status({ lanes: [lane(null, 1, "idle"), lane("build-01", 1, idle ? "idle" : "down")] });
  let prev = { sig: null, errored: false };
  let calls = 0;
  const step = (st, errored) => {
    const r = plan(prev, st);
    if (r.refresh) calls += 1;
    prev = { sig: r.sig, errored: !!errored };
    return r.refresh;
  };
  assert.equal(step(up(true)), false, "the first document was already asked for at boot");
  assert.equal(step(up(false)), true, "the worker went down");
  assert.equal(step(up(true)), true, "the worker returned");
  assert.equal(step(up(true)), false, "the same set again");
  assert.equal(step(up(true), true), false, "this ask failed with a network error");
  assert.equal(step(up(true)), true, "the next document asks again");
  assert.equal(step(up(true)), false);
  assert.equal(calls, 3);
  assert.notEqual(plan({ sig: null }, status()).sig, plan({ sig: null }, status({ lanes: [lane(null, 1, "idle")] })).sig);
});

test("WB59 a computer that runs no jobs keeps today's summary and says so", () => {
  const st = status({ queue: [row(901, { requester: { name: "alice" } })] });
  const answer = { how: "token", guess: true, computer: { label: "alice-mac", local: false, workers: [] } };
  const hc = here(st, null, answer);
  assert.equal(hc.key, "client");
  assert.equal(hc.client, true);
  const server = fn("hereSample")(st, hc);
  assert.equal(server.server, true);
  assert.equal(fn("hostOwnerText")(server, "ko"), "main-01(서버)");
  assert.deepEqual(fn("hereYours")(st, "alice", hc, "ko"), rcm.yourJobs(st, "alice", "ko"));
  const nm = rcm.notMoving(st, "alice", "ko");
  assert.deepEqual(fn("hereNeedsLook")(nm, st, hc, "alice"), nm);
  assert.equal(fn("hereLine")(st, hc, "ko").basis, "이 컴퓨터: alice-mac(추정 · 작업을 돌리지 않는 컴퓨터)");
  const sure = here(st, null, Object.assign({}, answer, { guess: false }));
  assert.equal(fn("hereLine")(st, sure, "ko").basis, "이 컴퓨터: alice-mac(작업을 돌리지 않는 컴퓨터)");
});

test("WB60 the wait for the first answer ends at the deadline, whichever comes first", async () => {
  assert.equal(rcm.HERE_WAIT_MS, 3000);
  const race = fn("raceDeadline");
  const timers = [];
  const fake = (cb, ms) => { timers.push({ cb: cb, ms: ms }); return timers.length; };
  let resolve;
  const answer = new Promise((r) => { resolve = r; });
  const first = race(answer, rcm.HERE_WAIT_MS, fake);
  assert.equal(timers[0].ms, 3000);
  resolve("here");
  assert.deepEqual(await first, { timedOut: false, value: "here" });
  const second = race(new Promise(() => {}), rcm.HERE_WAIT_MS, fake);
  timers[1].cb();
  assert.equal((await second).timedOut, true);
});

test("WB13 the all-clear tail is not said beside the other computers' lines", () => {
  const ok = "그 밖에 확인할 작업은 없습니다";
  const line = { jobId: 823, reason: "check_failed", text: "x" };
  assert.ok(!rcm.stuckBand({ kind: "list", lines: [line], others: 2 }, "ko").tail.includes(ok));
  assert.ok(rcm.stuckBand({ kind: "list", lines: [line] }, "ko").tail.includes(ok), "alone it is still said");
});

test("WB3 a worker's sample is never labelled as the server's", () => {
  // 서버의 로컬 표본이 아직 없고 기본 풀 목록에 워커 표본만 있다. 컴퓨터를 모른다
  const st = status({ defHosts: [sample("build-01", "worker", 90)] });
  const s = fn("hereSample")(st, here(st, null, null));
  assert.equal(s.state, "none");
  assert.equal(s.host, null);
  assert.equal(s.server, true);
  // 컴퓨터가 하나인 서버는 오늘 그대로 첫 표본이다(D2)
  const one = status({ lanes: [lane(null, 1, "idle")], defHosts: [sample("build-01", "worker", 90)] });
  assert.equal(fn("hereSample")(one, { key: null }).state, "ok");
});

test("WB10 a computer with several workers is named by all of them", () => {
  const lanes = [lane(null, 1, "idle"), lane("build-01", 1, "idle", { host_key: "hk-x" }), lane("build-02", 1, "idle", { host_key: "hk-x" })];
  const st = status({ lanes: lanes, remoteHosts: false });
  const list = fn("computerList")(st);
  assert.equal(list.remotes.length, 1);
  assert.equal(list.remotes[0].key, "worker:build-01");
  assert.equal(list.remotes[0].label, "build-01 · build-02");
  const hc = here(st, "worker:build-02", undefined);
  assert.equal(hc.key, "worker:build-01");
  assert.equal(fn("hereLine")(st, hc, "ko").basis, "이 컴퓨터: build-01 · build-02");
  assert.equal(fn("hereSample")(st, hc).name, "build-01 · build-02");
});
