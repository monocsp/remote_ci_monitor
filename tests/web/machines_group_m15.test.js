// M15 PR5 — 웹 머신 절이 컴퓨터를 센다(RQ35, docs/m15-workplan.md §4.7).
//
// 잠그는 것: 순수 함수 `groupMachineRows(rows, machines)` 가 같은 host_key 줄을 붙이고 둘째 줄부터
// `sameComputer` 를 달며, 컴퓨터 수와 워커 수를 센다. null 열쇠는 서로 묶이지 않는다.

const test = require("node:test");
const assert = require("node:assert");
const { load } = require("./helpers.js");

const rcm = load();

function rowsOf(machines) {
  return machines.map((m) => ({ id: m.id, name: m.id }));
}

test("RQ35 two machines on one host_key sit together and only the second is sameComputer", () => {
  const machines = [
    { id: "@local", host_key: "aaaa" },
    { id: "w-other", host_key: "bbbb" },
    { id: "w-same", host_key: "aaaa" },
    { id: "w-null", host_key: null },
  ];
  const rows = rowsOf(machines);
  const g = rcm.groupMachineRows(rows, machines);
  assert.deepStrictEqual(g.rows.map((r) => r.id), ["@local", "w-same", "w-other", "w-null"]);
  assert.deepStrictEqual(g.rows.map((r) => r.sameComputer), [false, true, false, false]);
  assert.strictEqual(g.computers, 3);
  assert.strictEqual(g.workers, 4);
});

test("RQ35 one machine is one computer and one worker", () => {
  const machines = [{ id: "@local", host_key: "aaaa" }];
  const g = rcm.groupMachineRows(rowsOf(machines), machines);
  assert.strictEqual(g.computers, 1);
  assert.strictEqual(g.workers, 1);
  assert.strictEqual(g.rows[0].sameComputer, false);
});

test("RQ35 no machines is zero computers and zero workers", () => {
  const g = rcm.groupMachineRows([], []);
  assert.strictEqual(g.computers, 0);
  assert.strictEqual(g.workers, 0);
  assert.deepStrictEqual(g.rows, []);
});

test("RQ35 two machines with a null host_key are never grouped together", () => {
  const machines = [
    { id: "a", host_key: null },
    { id: "b", host_key: null },
  ];
  const g = rcm.groupMachineRows(rowsOf(machines), machines);
  assert.deepStrictEqual(g.rows.map((r) => r.sameComputer), [false, false]);
  assert.strictEqual(g.computers, 2);
  assert.strictEqual(g.workers, 2);
});

test("RQ35 the input rows are not changed", () => {
  const machines = [
    { id: "a", host_key: "k" },
    { id: "b", host_key: "k" },
  ];
  const rows = rowsOf(machines);
  const before = JSON.stringify(rows);
  const g = rcm.groupMachineRows(rows, machines);
  assert.strictEqual(JSON.stringify(rows), before);
  assert.ok(!("sameComputer" in rows[0]) && !("sameComputer" in rows[1]));
  assert.notStrictEqual(g.rows, rows);
});

// ── 보강(batch-2): 망가진 입력과 문서가 없을 때의 머리 글 ──────────────────────────────────────

test("RQ35 a non-string or empty host_key counts as no key — each such row is its own computer", () => {
  const machines = [
    { id: "n1", host_key: 7 },
    { id: "n2", host_key: 7 },
    { id: "e1", host_key: "" },
    { id: "e2", host_key: "" },
    { id: "o1", host_key: {} },
    { id: "o2", host_key: {} },
  ];
  const g = rcm.groupMachineRows(rowsOf(machines), machines);
  assert.deepStrictEqual(g.rows.map((r) => r.sameComputer), [false, false, false, false, false, false]);
  assert.strictEqual(g.computers, 6);
  assert.strictEqual(g.workers, 6);
});

test("RQ35 a row whose id is missing from machines is its own computer", () => {
  const machines = [{ id: "a", host_key: "k" }];
  const rows = [{ id: "a" }, { id: "ghost" }, { id: "ghost2" }, { id: "a2" }];
  const g = rcm.groupMachineRows(rows, machines);
  assert.deepStrictEqual(g.rows.map((r) => r.sameComputer), [false, false, false, false]);
  assert.strictEqual(g.computers, 4);
  assert.strictEqual(g.workers, 4);
});

test("RQ35 a duplicate id in machines keeps the first host_key", () => {
  const machines = [
    { id: "a", host_key: "k1" },
    { id: "a", host_key: "k2" },
    { id: "b", host_key: "k2" },
    { id: "c", host_key: "k1" },
  ];
  const rows = [{ id: "a" }, { id: "b" }, { id: "c" }];
  const g = rcm.groupMachineRows(rows, machines);
  assert.deepStrictEqual(g.rows.map((r) => r.id), ["a", "c", "b"]);
  assert.deepStrictEqual(g.rows.map((r) => r.sameComputer), [false, true, false]);
  assert.strictEqual(g.computers, 2);
});

test("RQ35 a host_key named like an Object.prototype member still groups", () => {
  const machines = [
    { id: "a", host_key: "__proto__" },
    { id: "b", host_key: "constructor" },
    { id: "c", host_key: "__proto__" },
    { id: "d", host_key: "constructor" },
    { id: "e", host_key: "hasOwnProperty" },
  ];
  const g = rcm.groupMachineRows(rowsOf(machines), machines);
  assert.deepStrictEqual(g.rows.map((r) => r.id), ["a", "c", "b", "d", "e"]);
  assert.deepStrictEqual(g.rows.map((r) => r.sameComputer), [false, true, false, true, false]);
  assert.strictEqual(g.computers, 3);
  assert.strictEqual(g.workers, 5);
});

test("RQ35 garbage input does not throw", () => {
  for (const [rows, machines] of [
    [null, null],
    [undefined, undefined],
    ["x", 5],
    [[null, 3, "s", undefined, {}], [null, 3, "s", undefined, { id: "a", host_key: "k" }]],
    [[{ id: "a" }], { id: "a", host_key: "k" }],
  ]) {
    const g = rcm.groupMachineRows(rows, machines);
    assert.ok(Array.isArray(g.rows));
    assert.ok(Number.isInteger(g.computers) && Number.isInteger(g.workers));
  }
  const g = rcm.groupMachineRows([null, 3, { id: "a" }], [{ id: "a", host_key: "k" }]);
  assert.strictEqual(g.workers, 3);
  assert.strictEqual(g.computers, 3);
});

// 문서(`/api/machines`)가 아직 없거나 못 받았을 때는 컴퓨터 수를 모른다 — 요약 수를 「컴퓨터」로
// 말하지 않고 옛 「N machines」를 그대로 둔다(`host_key` 는 문서에만 있다).
test("RQ35 the digest says machines, not computers, while there is no machines document", () => {
  assert.strictEqual(rcm.machinesDigest(null, 3, 0, "en"), "3 machines");
  assert.strictEqual(rcm.machinesDigest(null, 3, 2, "en"), "3 machines · 2 check failed");
  assert.strictEqual(rcm.machinesDigest(null, 3, 0, "ko"), "머신 3대");
  assert.strictEqual(rcm.machinesDigest(null, 0, 0, "en"), "");
});

test("RQ35 the digest counts computers once the machines document has host_key", () => {
  const machines = [
    { id: "a", host_key: "k" },
    { id: "b", host_key: "k" },
    { id: "c", host_key: "z" },
  ];
  const g = rcm.groupMachineRows(rowsOf(machines), machines);
  assert.strictEqual(rcm.machinesDigest(g, 3, 0, "en"), "2 computers · 3 workers");
  assert.strictEqual(rcm.machinesDigest(g, 3, 1, "en"), "2 computers · 3 workers · 1 check failed");
  assert.strictEqual(rcm.machinesDigest(g, 3, 0, "ko"), "컴퓨터 2대 · 워커 3개");
});
