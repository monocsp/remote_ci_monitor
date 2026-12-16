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
