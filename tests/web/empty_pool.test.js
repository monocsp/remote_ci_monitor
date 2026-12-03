"use strict";
// M5z PR2 — 큐 화면의 작업 없는 풀 한 줄(명세 docs/m5z-workplan.md §4.9 · 결정 513).
// 서버가 실제로 주는 문서로 같은 것을 보는 쪽은 tests/test_empty_pool_m5z.py 이고, 화면에 놓이는 자리와
// 「다른 그룹에서 작업이 기다립니다」는 tests/test_web_browser_empty_pool.py 다.
//
// 대상 순수 함수:
//   rcm.emptyPoolsHtml(status, tz, nowMs, lang) → HTML. 줄이 없으면 "".
//     `pools[0]`(기본 풀) 뒤의 풀 가운데 `queue` 가 빈 배열이고 `server.workers[]` 에 그 풀의 원격
//     워커가 있는 풀마다 `data-empty-pool="<풀>"` 줄 하나:
//     `<풀> · <워커> <상태> … [· +N] [· 일시정지] · 작업 없음 [· 이 풀로 갈 프리셋이 없습니다]`
//   rcm.otherPoolsHaveJobs(status) → 기본 풀 밖의 어느 풀에 작업이 하나라도 있나. 못 읽은 풀은 아니다.

const { test, describe } = require("node:test");
const assert = require("node:assert/strict");
const { load, fixture, job, fromNow, NOW, TZ } = require("./helpers");

const rcm = load();
const NO_PRESETS = "이 풀로 갈 프리셋이 없습니다";

// 원격 레인 하나 — 서버의 `server.workers[]` 모양 그대로.
function lane(name, state, patch) {
  return Object.assign({ lane: 1, state: state, job_id: null, error: null, since: fromNow(-600),
    worker: name, display_name: name + "/1", pool: "linux", host_key: null,
    hold_code: null, hold_detail: null, held_since: null }, patch || {});
}
// 빈 기본 풀 + 빈 linux 풀 + 주어진 레인들.
function status(lanes, poolPatch) {
  const s = fixture("empty");
  s.server.workers.forEach(function (w) { w.worker = null; w.pool = "default"; });
  s.server.workers = s.server.workers.concat(lanes);
  const linux = structuredClone(s.pools[0]);
  s.pools.push(Object.assign(linux, { name: "linux", lanes: lanes.length, hosts: [], queue: [], presets_count: 2 }, poolPatch || {}));
  return s;
}
function html(s, lang) {
  assert.equal(typeof rcm.emptyPoolsHtml, "function", "rcm.emptyPoolsHtml is missing");
  return rcm.emptyPoolsHtml(s, TZ, NOW, lang || "ko");
}
// 화면에 보이는 글 — 태그를 떼고 빈칸을 하나로.
function text(s, lang) { return html(s, lang).replace(/<[^>]*>/g, "").replace(/\s+/g, " ").trim(); }
function rows(s) { return html(s).match(/data-empty-pool="[^"]*"/g) || []; }

describe("DV56 an idle worker in a pool without jobs", () => {
  test("one line with the pool, the worker, its state and 「작업 없음」", () => {
    const s = status([lane("build-01", "idle")]);
    assert.deepEqual(rows(s), ['data-empty-pool="linux"']);
    assert.equal(text(s), "linux · build-01 대기 · 작업 없음");
    assert.equal(text(s, "en"), "linux · build-01 idle · no jobs");
  });

  test("two lanes of one worker are one name, not two", () => {
    const s = status([lane("build-01", "idle"), lane("build-01", "idle", { lane: 2, display_name: "build-01/2" })]);
    assert.equal(text(s), "linux · build-01 대기 · 작업 없음");
  });

  test("a lane at work wins over the idle one and names its job", () => {
    const s = status([lane("build-01", "idle"), lane("build-01", "busy", { lane: 2, job_id: 812 })]);
    assert.equal(text(s), "linux · build-01 진행 중 #812");
    assert.equal(text(s, "en"), "linux · build-01 busy #812");
  });

  // 큐는 최대 0.2초 전의 것이고 워커의 상태는 지금 것이다. 막 집은 작업이 큐에 아직 없을 수 있다.
  test("no 「작업 없음」 while any worker of the pool holds a job, a folded one too", () => {
    const two = [lane("build-01", "idle"), lane("build-02", "busy", { job_id: 812 })];
    assert.equal(text(status(two)), "linux · build-01 대기 · build-02 진행 중 #812");
    const many = ["1", "2", "3", "4", "5", "6"].map(function (n) {
      return lane("build-0" + n, n === "6" ? "busy" : "idle", { job_id: n === "6" ? 812 : null });
    });
    assert.ok(text(status(many)).endsWith("build-05 대기 · +1"), text(status(many)));
    // 번호를 모르는 작업도 작업이다
    assert.equal(text(status([lane("build-01", "busy")])), "linux · build-01 진행 중");
    // 다른 풀의 워커가 든 작업은 이 풀의 것이 아니다
    const other = [lane("build-01", "idle"), lane("build-02", "busy", { pool: "gpu", job_id: 812 })];
    assert.equal(text(status(other)), "linux · build-01 대기 · 작업 없음");
  });

  test("a worker of another pool is not in the line", () => {
    const s = status([lane("build-01", "idle"), lane("build-02", "idle", { pool: "gpu" })]);
    assert.equal(text(s), "linux · build-01 대기 · 작업 없음");
  });

  test("names are escaped", () => {
    const s = status([lane("<b>x</b>", "idle")]);
    assert.ok(!html(s).includes("<b>x</b>"), html(s));
    assert.ok(html(s).includes("&lt;b&gt;x&lt;/b&gt;"), html(s));
  });

  test("a pool with jobs, a failed queue and the default pool get no line", () => {
    const row = structuredClone(job(fixture("main"), 414));
    assert.equal(html(status([lane("build-01", "idle")], { queue: [row] })), "");
    assert.equal(html(status([lane("build-01", "idle")], { queue: null, queue_error: "database locked" })), "");
    const one = fixture("empty");
    one.server.workers.push(lane("build-01", "idle", { pool: "default" }));
    assert.equal(html(one), "");
  });
});

describe("DV57 the worker is down", () => {
  test("「끊김」 and the time it was last heard, never 「대기」", () => {
    const s = status([lane("build-01", "down", { error: "no heartbeat", since: fromNow(-720) })]);
    assert.equal(text(s), "linux · build-01 끊김, 마지막 소식 09:40 · 작업 없음");
    assert.equal(text(s, "en"), "linux · build-01 down, last heard 09:40 · no jobs");
    assert.ok(!text(s).includes("대기"));
  });

  test("a time the server did not give is a dash", () => {
    const s = status([lane("build-01", "down", { since: null })]);
    assert.equal(text(s), "linux · build-01 끊김, 마지막 소식 — · 작업 없음");
  });
});

describe("DV58 every lane is held by load", () => {
  test("「부하로 대기」 when all lanes are held", () => {
    const s = status([lane("build-01", "held"), lane("build-01", "held", { lane: 2 })]);
    assert.equal(text(s), "linux · build-01 부하로 대기 · 작업 없음");
  });

  test("one free lane is not held", () => {
    const s = status([lane("build-01", "held"), lane("build-01", "idle", { lane: 2 })]);
    assert.equal(text(s), "linux · build-01 대기 · 작업 없음");
  });
});

describe("DV59 the server is paused", () => {
  test("「일시정지」 is in the line", () => {
    const s = status([lane("build-01", "idle")]);
    s.server.paused = { by: "admin", at: fromNow(-60) };
    assert.equal(text(s), "linux · build-01 대기 · 일시정지 · 작업 없음");
    assert.equal(text(s, "en"), "linux · build-01 idle · paused · no jobs");
  });

  test("a running server does not say it", () => {
    assert.equal(text(status([lane("build-01", "idle")])), "linux · build-01 대기 · 작업 없음");
  });
});

describe("DV60 more than five workers fold, a down one never does", () => {
  const names = ["build-01", "build-02", "build-03", "build-04", "build-05", "build-06", "build-07"];

  test("seven workers, the last one down → five, the down one by name, +1", () => {
    const s = status(names.map(function (n, i) { return lane(n, i === 6 ? "down" : "idle", { since: fromNow(-720) }); }));
    assert.equal(text(s), "linux · build-01 대기 · build-02 대기 · build-03 대기 · build-04 대기 · build-05 대기"
      + " · build-07 끊김, 마지막 소식 09:40 · +1 · 작업 없음");
  });

  test("five workers do not fold", () => {
    const s = status(names.slice(0, 5).map(function (n) { return lane(n, "idle"); }));
    assert.equal(text(s), "linux · build-01 대기 · build-02 대기 · build-03 대기 · build-04 대기 · build-05 대기 · 작업 없음");
  });
});

describe("DV61 only a counted zero says that no preset goes there", () => {
  test("0 says it; 2, null and a missing key do not", () => {
    const zero = status([lane("build-01", "idle")], { presets_count: 0 });
    assert.equal(text(zero), "linux · build-01 대기 · 작업 없음 · " + NO_PRESETS);
    assert.equal(text(zero, "en"), "linux · build-01 idle · no jobs · no preset goes to this pool");
    const two = status([lane("build-01", "idle")], { presets_count: 2 });
    const unknown = status([lane("build-01", "idle")], { presets_count: null });
    const old = status([lane("build-01", "idle")]);
    delete old.pools[1].presets_count;
    [two, unknown, old].forEach(function (s) { assert.equal(text(s), "linux · build-01 대기 · 작업 없음"); });
  });
});

describe("DV63 a pool that only has history", () => {
  test("no registered worker, no line", () => {
    const history = { recent: structuredClone(fixture("main").pools[0].recent) };
    assert.equal(html(status([], history)), "");
    assert.deepEqual(rows(status([lane("build-01", "idle")], history)), ['data-empty-pool="linux"']);
  });
});

describe("DV64 otherPoolsHaveJobs — an empty pool with a worker has no job", () => {
  test("only a pool that holds a job counts", () => {
    assert.equal(typeof rcm.otherPoolsHaveJobs, "function", "rcm.otherPoolsHaveJobs is missing");
    const row = structuredClone(job(fixture("main"), 414));
    assert.equal(rcm.otherPoolsHaveJobs(status([lane("build-01", "idle")])), false);
    assert.equal(rcm.otherPoolsHaveJobs(status([lane("build-01", "idle")], { queue: [row] })), true);
    assert.equal(rcm.otherPoolsHaveJobs(status([lane("build-01", "idle")], { queue: null })), false);
    assert.equal(rcm.otherPoolsHaveJobs(fixture("main")), false);   // 기본 풀의 작업은 「다른 그룹」이 아니다
  });
});

describe("a document without the parts is no line and no throw", () => {
  test("null, no pools, no workers", () => {
    assert.equal(html(null), "");
    assert.equal(html({ pools: [] }), "");
    const s = status([lane("build-01", "idle")]);
    delete s.server.workers;
    assert.equal(html(s), "");
  });
});
