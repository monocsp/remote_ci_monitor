"use strict";
// M8 PR2 — 기계 절의 「코디네이터와 맞는가」 태그(docs/m8-workplan.md §4.4 · IN96 · IN97).
// 순수 함수 `probeTag` · `probeParts` · `probeSummary` · `machineRows` 를 본다. 화면은
// `tests/test_web_browser_tool_match_m8.py` 가 진짜 Chrome 으로 본다.
//
// 규칙: `same` 만 「일치」로 그린다. `differs` 는 「불일치」이고 제목에 두 값이 있다. `uncompared` 는
// 「견주지 못함」이다(이 컴퓨터에 없으면 지금 있는 「없음」 만). `not_needed` 와 키가 없는 문서(옛 서버)는
// 태그가 없다.

const { test, describe } = require("node:test");
const assert = require("node:assert/strict");
const { load } = require("./helpers");

const rcm = load();

const REF = "Flutter 3.47.8 • channel stable";
const probe = (state, value, match) => {
  const p = { state: state, value: value, previous: null };
  if (match !== undefined) p.coordinator_match = match;
  return p;
};
const machine = (id, kind, probes) => ({
  id: id, display_name: id, kind: kind, pool: "default", alive: true, lanes: 1, host_label: id,
  fingerprint: { hash: "x", probes: probes }, presets: {}, checks: [],
});

function doc(keyed) {
  const k = (m) => (keyed ? m : undefined);
  return {
    generation: "1:0",
    machines: [
      machine("@local", "local", { xc: probe("ok", REF) }),
      machine("a-same", "remote", { xc: probe("ok", REF, k("same")) }),
      machine("b-differs", "remote", { xc: probe("ok", "Flutter 3.41.9 • channel stable", k("differs")) }),
      machine("c-error", "remote", { xc: probe("error", "exit 1", k("uncompared")) }),
      machine("d-missing", "remote", { xc: probe("missing", null, k("missing")) }),
      machine("e-notneeded", "remote", { xc: probe("ok", "Flutter 3.0.0 • channel stable", k("not_needed")) }),
    ],
  };
}

const rows = (d, lang) => Object.fromEntries(rcm.machineRows(d, false, lang).map((r) => [r.id, r]));

describe("IN96 — the tag by coordinator_match", () => {
  test("same reads 일치, differs 불일치 with both values in the title, uncompared 견주지 못함", () => {
    const ko = rows(doc(true), "ko");
    assert.equal(ko["a-same"].fingerprint, "xc 3.47.8 (일치)");
    assert.equal(ko["b-differs"].fingerprint, "xc 3.41.9 (불일치)");
    assert.equal(ko["c-error"].fingerprint, "xc exit 1 (견주지 못함)");
    const tag = ko["b-differs"].fingerprintParts[0].tag;
    assert.equal(tag.kind, "differs");
    assert.equal(tag.text, "불일치");
    assert.equal(tag.title, "이 컴퓨터 Flutter 3.41.9 • channel stable, 메인 " + REF);
    assert.equal(ko["a-same"].fingerprintParts[0].tag.kind, "same");
    assert.equal(ko["c-error"].fingerprintParts[0].tag.kind, "uncompared");
  });

  test("English tags and titles", () => {
    const en = rows(doc(true), "en");
    assert.equal(en["a-same"].fingerprint, "xc 3.47.8 (same as coordinator)");
    assert.equal(en["b-differs"].fingerprint, "xc 3.41.9 (differs from coordinator)");
    assert.equal(en["c-error"].fingerprint, "xc exit 1 (not compared)");
    assert.equal(
      en["b-differs"].fingerprintParts[0].tag.title,
      "here Flutter 3.41.9 • channel stable, coordinator " + REF
    );
  });

  test("the title of 견주지 못함 says why: the coordinator has no value, or it failed here", () => {
    const none = machine("f-noref", "remote", { xc: probe("ok", "Flutter 3.41.9", "uncompared") });
    const d = doc(true);
    d.machines.push(none);
    // 아직 기준값이 없는 서버: 메인(@local)에 이 프로브의 값이 없다
    const noMain = structuredClone(d);
    noMain.machines[0].fingerprint.probes = {};
    const r = rows(noMain, "ko");
    assert.equal(r["f-noref"].fingerprintParts[0].tag.title.includes("메인에 기준값이 없습니다"), true);
    assert.equal(r["c-error"].fingerprintParts[0].tag.title.includes("이 컴퓨터에서 재지 못했습니다"), true);
  });

  test("a coordinator whose own value is carried over is not blamed on this computer", () => {
    // 메인의 프로브가 시한을 넘겨 앞 값을 이어 쓴다 — 서버는 기준값이 없다고(`uncompared`) 하고 이 컴퓨터는
    // 멀쩡하다. 제목은 「메인에 기준값이 없습니다」다(F3)
    const d = doc(true);
    d.machines[0].fingerprint.probes.xc.stale = true;
    d.machines.push(machine("h-fine", "remote", { xc: probe("ok", REF, "uncompared") }));
    const r = rows(d, "ko");
    assert.equal(r["h-fine"].fingerprintParts[0].tag.title.includes("메인에 기준값이 없습니다"), true);
    // 이 컴퓨터의 프로브가 이어 쓴 값이면(`stale`) 이 컴퓨터가 못 쟀다
    const held = doc(true);
    const mine = probe("ok", REF, "uncompared");
    mine.stale = true;
    held.machines.push(machine("i-held", "remote", { xc: mine }));
    assert.equal(
      rows(held, "ko")["i-held"].fingerprintParts[0].tag.title,
      "이 컴퓨터에서 재지 못했습니다."
    );
  });

  test("an ok value that is only carried over from before is a here-failure when the coordinator has one", () => {
    // 이번 측정이 시한을 넘기면 서버가 앞 값을 `ok` 로 이어 쓰고 `uncompared` 를 낸다 — 메인에 값이 있으니
    // 까닭은 「메인에 값이 없다」가 아니라 「이 컴퓨터에서 재지 못했다」이다
    const d = doc(true);
    const held = probe("ok", REF, "uncompared");
    held.stale = true;  // 서버가 이어 쓴 값에 붙이는 표시
    d.machines.push(machine("g-held", "remote", { xc: held }));
    // 값이 비어 있는 `ok` 도 이 컴퓨터가 못 잰 것이다
    d.machines.push(machine("j-empty", "remote", { xc: probe("ok", "", "uncompared") }));
    const r = rows(d, "ko");
    assert.equal(r["j-empty"].fingerprintParts[0].tag.title, "이 컴퓨터에서 재지 못했습니다.");
    assert.equal(r["g-held"].fingerprintParts[0].tag.title, "이 컴퓨터에서 재지 못했습니다.");
    assert.equal(rows(d, "en")["g-held"].fingerprintParts[0].tag.title, "This computer could not measure it.");
  });

  test("a missing probe keeps the old word 없음 and no tag; not_needed has no tag", () => {
    const ko = rows(doc(true), "ko");
    assert.equal(ko["d-missing"].fingerprint, "xc 없음");
    assert.equal(ko["d-missing"].fingerprintParts[0].tag, null);
    assert.equal(ko["e-notneeded"].fingerprint, "xc 3.0.0");
    assert.equal(ko["e-notneeded"].fingerprintParts[0].tag, null);
    // 레인 0 서버에서 없는 프로브가 견주지 못함으로 와도 「없음」 만 보인다
    const odd = doc(true);
    odd.machines[3].fingerprint.probes.xc.coordinator_match = "uncompared";
    assert.equal(rows(odd, "ko")["d-missing"].fingerprint, "xc 없음");
  });

  test("nothing but same is ever drawn as 일치", () => {
    const d = doc(true);
    for (const lang of ["ko", "en"]) {
      const word = lang === "ko" ? "일치" : "same as coordinator";
      const r = rows(d, lang);
      for (const id of Object.keys(r)) {
        const drawn = r[id].fingerprint.includes(word) && !r[id].fingerprint.includes("불일치");
        assert.equal(drawn, id === "a-same", `${lang}/${id}: ${r[id].fingerprint}`);
      }
    }
    // 모르는 낱말 · 엉뚱한 값도 태그가 없다
    for (const odd of ["true", null, 1, "Same", "constructor", "__proto__"]) {
      assert.equal(rcm.probeTag({ state: "ok", value: "x 1.0", coordinator_match: odd }, "ko", "x 1.0"), null, String(odd));
    }
  });

  test("the @local row never carries a tag", () => {
    const r = rows(doc(true), "ko");
    assert.equal(r["@local"].fingerprint, "xc 3.47.8");
    assert.equal(r["@local"].fingerprintParts[0].tag, null);
  });
});

describe("IN97 — an older server's document has no tags", () => {
  test("without coordinator_match nothing is drawn and the text is what it was", () => {
    const r = rows(doc(false), "ko");
    for (const id of ["a-same", "b-differs", "c-error", "e-notneeded"]) {
      assert.equal(r[id].fingerprintParts[0].tag, null, id);
      assert.equal(/일치|견주지/.test(r[id].fingerprint), false, r[id].fingerprint);
    }
    assert.equal(r["a-same"].fingerprint, "xc 3.47.8");
    assert.equal(r["b-differs"].fingerprint, "xc 3.41.9");
    assert.equal(rcm.probeSummary({ probes: { xc: { state: "ok", value: "x 1.0" } } }, "ko"), "xc 1.0");
  });
});
