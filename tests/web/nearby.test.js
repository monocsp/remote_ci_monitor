"use strict";
// 근처 기기 탭(M5w PR4) — 순수 함수. docs/m5w-workplan.md §4.6 · §4.7 의 얼린 계약(`GET /pair/nearby` ·
// `POST /pair/nearby/search` · `POST /pair` 의 `knock_id` · `code`)대로 그린다. 서버 라우트(PR3)는
// 아직 없어서 문서 꼴은 명세가 정한 그대로 손으로 만든다.
//
// 잠그는 것:
// - admin 이면 저장소 · 보관함이 없어도 nav 가 보이고 「근처 기기」 링크가 있다(LF51, 결정 413).
// - 검색 실패는 실패 문장과 error · hint 이고 「0대」가 아니다(LF13, PLAN fail-open).
// - 빈 목록 꼬리말은 WSL2 기본 NAT 과 `--server` 길을 두 언어로 말한다(LF19).
// - 평문 경고 판정은 F38 과 같은 규칙이다(LF38).
// - null 칸은 `—` 이고 화면 글에 undefined · null · NaN 이 없다(LF41).
// - 광고가 꺼진 서버에서는 조회자 절이 「기록 안 함」이고 0 이 아니다(LF77).
// - 광고가 꺼졌는데 기기가 직접 묻지 않은 창은 `--server` 안내다(LF106).
// - `changed_since_first` 가 있으면 줄의 표지와 대화상자 경고가 있다(LF121, 결정 427).

const { test, describe } = require("node:test");
const assert = require("node:assert/strict");
const { load, NOW, TZ, fromNow } = require("./helpers");

const rcm = load();
const DASH = "—";
const KNOCK = "0123456789abcdef0123456789abcdef";

// 모듈이 아직 없으면 TypeError 가 아니라 단언으로 빨개지게 한다
function N() {
  assert.equal(typeof rcm.nearby, "object", "rcm.nearby is missing");
  return rcm.nearby;
}

function dev(patch) {
  return Object.assign({
    id: KNOCK, short: "012345", name: "mbp-kim", os: "macOS 15.2", version: "0.15.0", role: "worker",
    addrs: ["192.0.2.20"], via: ["mdns", "direct"], first_seen: fromNow(-300), last_seen: fromNow(-2),
    stale: false, name_taken: false, changed_since_first: [], window: null,
  }, patch || {});
}
function doc(patch) {
  return Object.assign({
    v: 1, advertise: { on: true, name: "macmini", error: null },
    search: { running: false, started_at: fromNow(-10), finished_at: fromNow(-7), ok: true, error: null, hint: null, found: 1 },
    devices: [dev()], devices_truncated: 0,
    viewers: { recorded: true, since: fromNow(-3600), rows: [], evicted: 0 },
  }, patch || {});
}

describe("module contract", () => {
  test("rcm.nearby exposes the pure functions and the frozen constants", () => {
    const M = N();
    ["plainWarning", "normalizeCode", "codeOk", "cleanLabel", "searchLine", "emptyHints", "rowModel",
      "viewersModel", "windowLine", "changedWarning", "openBody", "pruneHidden", "serverUrlHint",
      "makeNearbyApi"].forEach((k) => assert.equal(typeof M[k], "function", k));
    assert.equal(M.NEARBY_REFRESH_MS, 5000);
    assert.equal(M.NEARBY_WINDOW_POLL_MS, 2000);
    assert.equal(M.NEARBY_HIDDEN_KEY, "rcm.nearby.hidden");
    assert.equal(M.NEARBY_HIDDEN_MAX, 32);
    assert.equal(M.NEARBY_SEARCH_POLL_MS, 1000, "§4.6 「머리」: 1초마다 읽는다");
  });
  test("#/nearby is its own route; other hashes stay where they were", () => {
    assert.equal(rcm.store.parseRoute("#/nearby").view, "nearby");
    assert.equal(rcm.store.parseRoute("#/nearby/").view, "nearby");
    assert.equal(rcm.store.parseRoute("#/nearbyx").view, "queue");
    assert.equal(rcm.store.parseRoute("#/store/app").view, "store");
  });
});

describe("LF51 navModel — admin shows the Nearby link even with no repos and no shelf", () => {
  const bare = { status: { server: {} }, repos: [], view: "queue", lang: "en" };
  test("admin: nav is visible and carries the nearby link", () => {
    const m = rcm.navModel(Object.assign({ admin: true }, bare));
    assert.equal(m.hidden, false);
    const keys = m.links.map((l) => l.key);
    assert.deepEqual(keys, ["queue", "nearby"]);
    const nb = m.links.find((l) => l.key === "nearby");
    assert.equal(nb.href, "#/nearby");
    assert.equal(nb.text, "Nearby");
    assert.equal(nb.external, false);
    assert.equal(rcm.navModel(Object.assign({ admin: true }, bare, { lang: "ko" })).links[1].text, "근처 기기");
  });
  test("not admin: hidden as before, no nearby link anywhere", () => {
    assert.deepEqual(rcm.navModel(Object.assign({ admin: false }, bare)), { hidden: true, links: [] });
    assert.deepEqual(rcm.navModel(bare), { hidden: true, links: [] });
    const withRepo = rcm.navModel({ status: { server: {} }, repos: [{ name: "app" }], view: "queue", lang: "en", admin: false });
    assert.ok(!withRepo.links.some((l) => l.key === "nearby"));
  });
  test("the current link follows the view", () => {
    const m = rcm.navModel(Object.assign({}, bare, { admin: true, view: "nearby" }));
    assert.deepEqual(m.links.map((l) => [l.key, l.current]), [["queue", false], ["nearby", true]]);
    const q = rcm.navModel(Object.assign({}, bare, { admin: true }));
    assert.deepEqual(q.links.map((l) => [l.key, l.current]), [["queue", true], ["nearby", false]]);
  });
});

describe("LF38 plainWarning — same rule as cli._pair_host_kind (F38)", () => {
  test("a LAN address or a name over http warns", () => {
    const M = N();
    ["http://192.0.2.10:8787/", "http://192.0.2.10:8787/#/nearby", "http://macmini.local:8787/",
      "http://10.0.0.5/", "http://100.128.0.1:8787/", "http://100.63.255.255:8787/", "http://[fe80::1]:8787/"]
      .forEach((u) => assert.equal(M.plainWarning(u), true, u));
  });
  test("loopback, Tailscale 100.64.0.0/10 and https do not", () => {
    const M = N();
    ["http://127.0.0.1:8790/", "http://127.9.9.9:8790/", "http://localhost:8790/", "http://a.localhost/",
      "http://[::1]:8790/", "http://[::ffff:127.0.0.1]:8790/", "http://100.64.0.5:8787/",
      "http://100.127.255.254:8787/", "https://192.0.2.10:8787/", "https://macmini.example/"]
      .forEach((u) => assert.equal(M.plainWarning(u), false, u));
  });
  test("an unreadable address is treated as a name (warns)", () => {
    assert.equal(N().plainWarning("not a url"), true);
  });
});

describe("code — the same normalisation and shape as core/pairing (307)", () => {
  test("normalise: upper case, no hyphen, no space; no 0→O mapping", () => {
    const M = N();
    assert.equal(M.normalizeCode(" abcde-fghjk "), "ABCDEFGHJK");
    assert.equal(M.normalizeCode("ab cd\tef-gh-jk"), "ABCDEFGHJK");
    assert.equal(M.normalizeCode("0OOOO-OOOOO"), "0OOOOOOOOO");
  });
  test("shape: 10 characters of the base32 alphabet", () => {
    const M = N();
    assert.equal(M.codeOk("ABCDEFGHJK"), true);
    assert.equal(M.codeOk("ABCDE23456"), true);
    ["ABCDEFGHJ", "ABCDEFGHJKL", "ABCDEFGH1K", "ABCDEFGH0K", "ABCDEFGH8K", "abcdefghjk", ""]
      .forEach((c) => assert.equal(M.codeOk(c), false, c));
  });
});

describe("openBody — what POST /pair gets (§4.3 「열기」)", () => {
  const base = { knockId: KNOCK, role: "worker", pool: "", name: "mbp-kim", replace: false, code: "abcde-fghjk" };
  test("a worker window carries knock_id, the normalised code, pool default and the name", () => {
    const r = N().openBody(base);
    assert.equal(r.ok, true);
    assert.deepEqual(r.body, { kind: "worker", pool: "default", name: "mbp-kim", knock_id: KNOCK, code: "ABCDEFGHJK" });
  });
  test("a client window has no pool; replace only with a name", () => {
    const M = N();
    assert.deepEqual(M.openBody(Object.assign({}, base, { role: "client", pool: "linux", replace: true })).body,
      { kind: "client", name: "mbp-kim", replace: true, knock_id: KNOCK, code: "ABCDEFGHJK" });
    assert.deepEqual(M.openBody(Object.assign({}, base, { name: " ", replace: true })).body,
      { kind: "worker", pool: "default", knock_id: KNOCK, code: "ABCDEFGHJK" });
  });
  test("a bad code, name or pool is refused here — nothing is sent", () => {
    const M = N();
    assert.deepEqual(M.openBody(Object.assign({}, base, { code: "ABCDE-FGHJ" })), { ok: false, error: "code" });
    assert.deepEqual(M.openBody(Object.assign({}, base, { code: "ABCDE-FGH1K" })), { ok: false, error: "code" });
    assert.deepEqual(M.openBody(Object.assign({}, base, { name: "-bad" })), { ok: false, error: "name" });
    assert.deepEqual(M.openBody(Object.assign({}, base, { pool: "a b" })), { ok: false, error: "pool" });
    assert.deepEqual(M.openBody(Object.assign({}, base, { role: "admin" })), { ok: false, error: "role" });
    assert.deepEqual(M.openBody(Object.assign({}, base, { knockId: "XYZ" })), { ok: false, error: "knock" });
  });
  test("cleanLabel follows clean_pair_label", () => {
    const M = N();
    assert.equal(M.cleanLabel("Kim's MacBook Pro"), "Kim-s-MacBook-Pro");
    assert.equal(M.cleanLabel("._-a.b"), "a.b");
    assert.equal(M.cleanLabel("한글"), "");
    assert.equal(M.cleanLabel("x".repeat(80)).length, 64);
    assert.equal(M.cleanLabel(null), "");
  });
});

describe("LF13 searchLine — a failed search is not 0 machines", () => {
  test("success with an empty list says 0 and is not a failure", () => {
    const M = N();
    const d = doc({ devices: [], search: { running: false, started_at: fromNow(-10), finished_at: fromNow(-7), ok: true, error: null, hint: null, found: 0 } });
    const en = M.searchLine(d, "en", TZ, NOW);
    assert.equal(en.state, "done");
    assert.match(en.text, /^0 machines\b/);
    assert.equal(en.hint, null);
    assert.match(M.searchLine(d, "ko", TZ, NOW).text, /^0대/);
  });
  test("failure is the failure sentence with error and hint, never 0", () => {
    const M = N();
    const hint = "macOS blocked local network access — allow it in System Settings";
    const d = doc({ devices: [], search: { running: false, started_at: fromNow(-10), finished_at: fromNow(-7), ok: false, error: "EHOSTUNREACH", hint: hint, found: null } });
    ["en", "ko"].forEach((lang) => {
      const l = M.searchLine(d, lang, TZ, NOW);
      assert.equal(l.state, "failed", lang);
      assert.match(l.text, /EHOSTUNREACH/, lang);
      assert.equal(l.hint, hint, lang);
      assert.doesNotMatch(l.text, /\b0\b|0대|machines?\b/, lang);
    });
    assert.match(M.searchLine(d, "en", TZ, NOW).text, /^Search failed: EHOSTUNREACH/);
    assert.match(M.searchLine(d, "ko", TZ, NOW).text, /^검색 실패: EHOSTUNREACH/);
  });
  test("running, never searched, and not loaded are their own states", () => {
    const M = N();
    const running = doc({ search: { running: true, started_at: fromNow(-1), finished_at: null, ok: null, error: null, hint: null, found: null } });
    assert.equal(M.searchLine(running, "en", TZ, NOW).state, "running");
    assert.equal(M.searchLine(running, "ko", TZ, NOW).text, "검색 중…");
    const never = doc({ search: null });
    assert.equal(M.searchLine(never, "en", TZ, NOW).state, "never");
    assert.doesNotMatch(M.searchLine(never, "en", TZ, NOW).text, /\b0\b/);
    assert.deepEqual(M.searchLine(null, "en", TZ, NOW), { state: "unknown", text: DASH, hint: null, at: null });
  });
  test("the count is the list the page draws, and the search time is shown", () => {
    const M = N();
    const two = doc({ devices: [dev(), dev({ id: "f".repeat(32), short: "ffffff" })] });
    const l = M.searchLine(two, "en", TZ, NOW);
    assert.match(l.text, /^2 machines/);
    assert.equal(l.at, "09:52");
  });
});

describe("LF19 emptyHints — the footer under an empty list", () => {
  const url = "http://192.0.2.10:8787";
  test("both languages name WSL2's default NAT and the --server command", () => {
    const M = N();
    const en = M.emptyHints(doc({ devices: [] }), "en", url).join("\n");
    assert.match(en, /WSL2/);
    assert.match(en, /NAT/);
    assert.match(en, /multicast/);
    assert.ok(en.includes("rcm setup --role <worker|client> --knock --server " + url), en);
    assert.match(en, /same network/);
    const ko = M.emptyHints(doc({ devices: [] }), "ko", url).join("\n");
    assert.match(ko, /WSL2/);
    assert.match(ko, /NAT/);
    assert.match(ko, /멀티캐스트/);
    assert.ok(ko.includes("rcm setup --role <worker|client> --knock --server " + url), ko);
    assert.match(ko, /같은 망/);
  });
  test("the plain --knock command is there too", () => {
    const M = N();
    ["en", "ko"].forEach((lang) => {
      assert.ok(M.emptyHints(doc({ devices: [] }), lang, url).some((s) => s.includes("rcm setup --role <worker|client> --knock") && !s.includes("--server")), lang);
    });
  });
});

describe("LF77 advertising off — viewers are not recorded, the footer says --server", () => {
  const url = "http://192.0.2.10:8787";
  const off = doc({ devices: [], advertise: { on: false, name: null, error: null },
    viewers: { recorded: false, since: fromNow(-3600), rows: [], evicted: 0 } });
  test("viewers: not recorded, not zero", () => {
    const M = N();
    ["en", "ko"].forEach((lang) => {
      const v = M.viewersModel(off.viewers, lang, TZ, NOW);
      assert.equal(v.recorded, false, lang);
      assert.deepEqual(v.rows, [], lang);
      const text = v.lines.join("\n");
      assert.doesNotMatch(text, /\b0\b/, lang);
    });
    assert.match(M.viewersModel(off.viewers, "en", TZ, NOW).lines[0], /^Not recorded/);
    assert.match(M.viewersModel(off.viewers, "ko", TZ, NOW).lines[0], /기록하지 않는/);
    assert.doesNotMatch(M.viewersModel(off.viewers, "en", TZ, NOW).lines.join(" "), /No computer has looked/);
  });
  test("footer: the advertising-off line with --server comes first", () => {
    const M = N();
    const en = M.emptyHints(off, "en", url);
    assert.match(en[0], /not advertising/);
    assert.ok(en[0].includes("--server " + url), en[0]);
    const ko = M.emptyHints(off, "ko", url);
    assert.match(ko[0], /광고/);
    assert.ok(ko[0].includes("--server " + url), ko[0]);
    // 광고가 켜져 있으면 그 줄이 없다
    assert.ok(!M.emptyHints(doc({ devices: [] }), "en", url).some((s) => /not advertising/.test(s)));
  });
  test("recorded viewers: rows, the evicted note and the forgeable note", () => {
    const M = N();
    const v = M.viewersModel({ recorded: true, since: fromNow(-3600),
      rows: [{ addr: "192.0.2.50", count: 3, first_seen: fromNow(-600), last_seen: fromNow(-60) }], evicted: 4 }, "en", TZ, NOW);
    assert.equal(v.recorded, true);
    assert.deepEqual(v.rows, [{ addr: "192.0.2.50", count: "3 times", last: "1m ago" }]);
    assert.ok(v.lines.some((s) => /oldest 4/.test(s)), v.lines.join("|"));
    assert.ok(v.lines.some((s) => /forged/.test(s)), v.lines.join("|"));
    const none = M.viewersModel({ recorded: true, since: fromNow(-3600), rows: [], evicted: 0 }, "en", TZ, NOW);
    assert.match(none.lines[0], /No computer has looked/);
  });
  test("an unread viewers block is unknown, not recorded-and-empty", () => {
    const v = N().viewersModel(null, "en", TZ, NOW);
    assert.equal(v.recorded, null);
    assert.deepEqual(v.lines, [DASH]);
  });
});
// 그리는 글만 모은다 — 모형의 플래그 칸(nameTaken · changed 가 없으면 null)은 화면 글이 아니다
function drawn(r) {
  return [r.name, r.title, r.short, r.changed || "", r.nameTaken || ""]
    .concat(r.facts.map((f) => f.label + " " + f.value)).join("\n");
}


describe("LF41 rowModel — null cells are a dash", () => {
  test("os, version and role null draw — and no undefined/null/NaN", () => {
    const M = N();
    ["en", "ko"].forEach((lang) => {
      const r = M.rowModel(dev({ os: null, version: null, role: null }), lang, TZ, NOW);
      const facts = Object.fromEntries(r.facts.map((f) => [f.key, f.value]));
      assert.equal(facts.os, DASH, lang);
      assert.equal(facts.version, DASH, lang);
      assert.equal(facts.role, DASH, lang);
      const text = drawn(r);
      assert.doesNotMatch(text, /undefined|null|NaN/, lang + ": " + text);
    });
  });
  test("every missing field is a dash, the name too", () => {
    const M = N();
    const r = M.rowModel({ id: KNOCK }, "en", TZ, NaN);
    assert.equal(r.name, DASH);
    assert.equal(r.title, "");
    assert.equal(r.short, DASH);
    r.facts.forEach((f) => assert.equal(f.value, DASH, f.key));
    assert.doesNotMatch(drawn(r), /undefined|null|NaN/);
  });
  test("a full row: values, via, first seen, last seen", () => {
    const M = N();
    const r = M.rowModel(dev(), "en", TZ, NOW);
    assert.equal(r.id, KNOCK);
    assert.equal(r.name, "mbp-kim");
    assert.equal(r.title, "mbp-kim");
    assert.equal(r.short, "012345");
    const facts = Object.fromEntries(r.facts.map((f) => [f.key, f.value]));
    assert.equal(facts.addr, "192.0.2.20");
    assert.equal(facts.os, "macOS 15.2");
    assert.equal(facts.version, "0.15.0");
    assert.equal(facts.role, "worker");
    assert.equal(facts.via, "mDNS · direct");
    assert.equal(facts.first, "09:47");
    assert.equal(facts.last, "2s ago");
    assert.equal(r.confirmed, true);
    const mdnsOnly = M.rowModel(dev({ via: ["mdns"] }), "en", TZ, NOW);
    assert.equal(Object.fromEntries(mdnsOnly.facts.map((f) => [f.key, f.value])).via, "mDNS only (not confirmed)");
    assert.equal(mdnsOnly.confirmed, false);
  });
  test("name_taken and stale are flags with words", () => {
    const M = N();
    const r = M.rowModel(dev({ name_taken: true, stale: true }), "ko", TZ, NOW);
    assert.equal(r.nameTaken, "같은 이름의 토큰이 있음");
    assert.equal(r.stale, true);
    assert.equal(M.rowModel(dev(), "ko", TZ, NOW).nameTaken, null);
  });
});

describe("LF121 changed_since_first — the row badge and the dialog warning", () => {
  test("[name, addr] draws the badge with both field names and the first-seen time", () => {
    const M = N();
    const r = M.rowModel(dev({ changed_since_first: ["name", "addr"] }), "ko", TZ, NOW);
    assert.ok(r.changed, "no badge");
    assert.match(r.changed, /처음 신청 뒤 바뀜/);
    assert.match(r.changed, /이름/);
    assert.match(r.changed, /주소/);
    assert.equal(Object.fromEntries(r.facts.map((f) => [f.key, f.value])).first, "09:47");
    const en = M.rowModel(dev({ changed_since_first: ["name", "addr"] }), "en", TZ, NOW);
    assert.equal(en.changed, "changed since its first request: name, address");
  });
  test("[] draws no badge", () => {
    const M = N();
    assert.equal(M.rowModel(dev({ changed_since_first: [] }), "ko", TZ, NOW).changed, null);
    assert.equal(M.rowModel(dev({ changed_since_first: undefined }), "en", TZ, NOW).changed, null);
  });
  test("the dialog warns at the top for the changed row only", () => {
    const M = N();
    const w = M.changedWarning(dev({ changed_since_first: ["name", "addr"], via: ["direct"] }), "ko", TZ, NOW);
    assert.ok(w, "no warning");
    assert.match(w, /이름/);
    assert.match(w, /주소/);
    assert.match(w, /012345/, "the warning names the tag to check on the machine's screen");
    assert.match(w, /09:47/, "a direct-only row's first_seen is its first direct request");
    assert.equal(M.changedWarning(dev(), "ko", TZ, NOW), null);
  });
  test("a row first seen by mDNS does not pass first_seen off as the first request", () => {
    const M = N();
    const w = M.changedWarning(dev({ changed_since_first: ["os"], via: ["mdns", "direct"] }), "en", TZ, NOW);
    assert.match(w, /OS/);
    assert.doesNotMatch(w, /09:47/);
  });
  test("an unknown field name is shown as it came", () => {
    const r = N().rowModel(dev({ changed_since_first: ["colour"] }), "en", TZ, NOW);
    assert.equal(r.changed, "changed since its first request: colour");
  });
});

describe("LF106 windowLine — advertising off and the machine has not asked directly", () => {
  const url = "http://192.0.2.10:8787";
  const win = { id: "a1b2c3d4e5f60718", kind: "worker", state: "open", reason: null, expires_at: fromNow(600) };
  test("advertising off: the --server sentence, not the 30 s one", () => {
    const M = N();
    ["en", "ko"].forEach((lang) => {
      const l = M.windowLine(win, dev({ via: ["mdns"] }), false, lang, TZ, NOW, url);
      assert.ok(l.hint.includes("--server " + url), lang + ": " + l.hint);
      assert.doesNotMatch(l.hint, /30/, lang);
    });
    assert.match(M.windowLine(win, dev({ via: ["mdns"] }), false, "en", TZ, NOW, url).hint, /not advertising/);
  });
  test("advertising on: up to 30 s", () => {
    const l = N().windowLine(win, dev({ via: ["mdns"] }), true, "en", TZ, NOW, url);
    assert.equal(l.hint, "The machine has not asked this server yet (up to 30 s)");
  });
  test("a machine that asked directly needs no hint", () => {
    assert.equal(N().windowLine(win, dev(), false, "en", TZ, NOW, url).hint, null);
  });
  test("open, used and every closed reason have their own sentence", () => {
    const M = N();
    const open = M.windowLine(win, dev(), true, "en", TZ, NOW, url);
    assert.equal(open.state, "open");
    assert.equal(open.cancellable, true);
    assert.equal(open.text, "Waiting for the machine to pick it up · until 10:02");
    const used = M.windowLine(Object.assign({}, win, { state: "used", paired: { name: "mbp-kim" } }), dev(), true, "en", TZ, NOW, url);
    assert.equal(used.text, "Connected: mbp-kim");
    assert.equal(used.cancellable, false);
    const seen = new Set();
    ["cancelled", "expired", "too_many_wrong_codes", "code_mismatch", "pair_failed"].forEach((reason) => {
      const c = M.windowLine(Object.assign({}, win, { state: "closed", reason: reason }), dev(), true, "ko", TZ, NOW, url);
      assert.equal(c.state, "closed");
      assert.doesNotMatch(c.text, new RegExp(reason), "the raw code is not the sentence");
      seen.add(c.text);
    });
    assert.equal(seen.size, 5);
    assert.match(M.windowLine(Object.assign({}, win, { state: "closed", reason: "code_mismatch" }), dev(), true, "ko", TZ, NOW, url).text, /코드/);
    assert.equal(M.windowLine(null, dev(), true, "en", TZ, NOW, url), null);
  });
});

describe("pruneHidden and serverUrlHint", () => {
  test("hidden ids drop when the machine leaves the list; at most 32 are kept", () => {
    const M = N();
    const devices = [dev(), dev({ id: "b".repeat(32) })];
    assert.deepEqual(M.pruneHidden([KNOCK, "c".repeat(32)], devices), [KNOCK]);
    const many = Array.from({ length: 40 }, (_, i) => i.toString(16).padStart(32, "0"));
    const kept = M.pruneHidden(many, many.map((id) => ({ id })));
    assert.equal(kept.length, 32);
    assert.equal(kept[31], many[39], "the newest stay");
    assert.deepEqual(M.pruneHidden("junk", devices), []);
  });
  test("the URL in hints is the page's origin, or <URL> on loopback", () => {
    const M = N();
    assert.equal(M.serverUrlHint("http://192.0.2.10:8787/#/nearby"), "http://192.0.2.10:8787");
    assert.equal(M.serverUrlHint("http://127.0.0.1:8790/?poll=1#/nearby"), "<URL>");
    assert.equal(M.serverUrlHint("http://localhost:8790/"), "<URL>");
  });
});

describe("makeNearbyApi — the frozen admin wire (§4.7)", () => {
  test("paths, methods, bodies and the bearer token", async () => {
    const calls = [];
    const fetchFn = (path, opts) => {
      calls.push([opts.method, path, opts.body || null, opts.headers.Authorization || null]);
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve('{"v":1}') });
    };
    const api = N().makeNearbyApi(fetchFn, () => "tok");
    const r = await api.nearby();
    assert.deepEqual(r, { ok: true, status: 200, body: { v: 1 } });
    await api.search();
    await api.open({ kind: "client", knock_id: KNOCK, code: "ABCDEFGHJK" });
    await api.windows();
    await api.cancel("worker", "a1b2c3d4e5f60718");
    assert.deepEqual(calls, [
      ["GET", "/pair/nearby", null, "Bearer tok"],
      ["POST", "/pair/nearby/search", "{}", "Bearer tok"],
      ["POST", "/pair", JSON.stringify({ kind: "client", knock_id: KNOCK, code: "ABCDEFGHJK" }), "Bearer tok"],
      ["GET", "/pair", null, "Bearer tok"],
      ["POST", "/pair/cancel", JSON.stringify({ kind: "worker", id: "a1b2c3d4e5f60718" }), "Bearer tok"],
    ]);
  });
});

// ── 2라운드(P3 1라운드 MED 2 · 4 · 5, LOW) ──
const WIN = { id: "a1b2c3d4e5f60718", kind: "worker", state: "open", reason: null, expires_at: fromNow(600) };
const URL_HINT = "http://192.0.2.10:8787";

describe("a window the page cannot vouch for is not drawn as waiting", () => {
  test("GET /pair answered without this window: gone — no cancel, no more polling", () => {
    const M = N();
    assert.equal(typeof M.windowNext, "function", "rcm.nearby.windowNext is missing");
    const next = M.windowNext(WIN, { ok: true, status: 200, body: { windows: [] } }, "en");
    assert.equal(next.state, "gone");
    assert.equal(next.id, WIN.id);
    ["en", "ko"].forEach((lang) => {
      const l = M.windowLine(next, dev(), true, lang, TZ, NOW, URL_HINT);
      assert.equal(l.state, "gone", lang);
      assert.equal(l.cancellable, false, lang);
      assert.equal(l.poll, false, lang);
      assert.doesNotMatch(l.text, /Waiting|기다리는 중/, lang);
    });
  });
  test("GET /pair with this window: the server's row wins", () => {
    const M = N();
    const used = Object.assign({}, WIN, { state: "used", paired: { name: "mbp-kim" } });
    assert.deepEqual(M.windowNext(WIN, { ok: true, status: 200, body: { windows: [used] } }, "en"), used);
  });
  test("a failed read: state unknown with the reason, no cancel, keep polling", () => {
    const M = N();
    const next = M.windowNext(WIN, { ok: false, status: 503, body: { error: "server busy" } }, "en");
    assert.equal(next.state, "unknown");
    assert.equal(next.expires_at, WIN.expires_at, "the expiry stays known");
    const l = M.windowLine(next, dev(), true, "en", TZ, NOW, URL_HINT);
    assert.equal(l.state, "unknown");
    assert.equal(l.cancellable, false);
    assert.equal(l.poll, true, "a short outage is read again");
    assert.match(l.text, /unknown/i);
    assert.ok(l.text.includes("server busy"), l.text);
    assert.doesNotMatch(l.text, /Waiting/);
    assert.match(M.windowLine(next, dev(), true, "ko", TZ, NOW, URL_HINT).text, /모릅니다/);
  });
  test("past expires_at by the page's clock: expired, even if the server still says open", () => {
    const M = N();
    const late = Object.assign({}, WIN, { expires_at: fromNow(-1) });
    ["en", "ko"].forEach((lang) => {
      const l = M.windowLine(late, dev(), true, lang, TZ, NOW, URL_HINT);
      assert.equal(l.state, "expired", lang);
      assert.equal(l.cancellable, false, lang);
      assert.equal(l.poll, false, lang);
      assert.doesNotMatch(l.text, /Waiting|기다리는 중/, lang);
    });
    // 읽기에 실패한 채로 만료 시각이 지나도 만료다 — 더 읽지 않는다
    const unk = M.windowNext(late, { ok: false, status: 0, body: null }, "en");
    assert.equal(M.windowLine(unk, dev(), true, "en", TZ, NOW, URL_HINT).state, "expired");
    // 시계를 모르면(NaN) 만료를 지어내지 않는다
    assert.equal(M.windowLine(late, dev(), true, "en", TZ, NaN, URL_HINT).state, "open");
  });
  test("open polls and offers cancel; used and closed stop", () => {
    const M = N();
    const open = M.windowLine(WIN, dev(), true, "en", TZ, NOW, URL_HINT);
    assert.equal(open.poll, true);
    assert.equal(open.cancellable, true);
    assert.equal(M.windowLine(Object.assign({}, WIN, { state: "used" }), dev(), true, "en", TZ, NOW, URL_HINT).poll, false);
    assert.equal(M.windowLine(Object.assign({}, WIN, { state: "closed", reason: "cancelled" }), dev(), true, "en", TZ, NOW, URL_HINT).poll, false);
  });
});

describe("a failed search over an empty list draws only the failure", () => {
  const failed = { running: false, started_at: fromNow(-10), finished_at: fromNow(-7), ok: false,
    error: "EHOSTUNREACH", hint: "allow Local Network for rcm", found: null };
  test("search.ok false: no 'no machine' sentence and no 'check the network' hints", () => {
    const M = N();
    assert.equal(typeof M.emptyBlock, "function", "rcm.nearby.emptyBlock is missing");
    assert.equal(M.emptyBlock(doc({ devices: [], search: failed }), "en", URL_HINT, false), null);
    assert.equal(M.emptyBlock(doc({ devices: [], search: failed }), "ko", URL_HINT, false), null);
  });
  test("the search request itself failed: the same", () => {
    assert.equal(N().emptyBlock(doc({ devices: [] }), "en", URL_HINT, true), null);
  });
  test("a good search over an empty list: the sentence and the hints", () => {
    const b = N().emptyBlock(doc({ devices: [] }), "en", URL_HINT, false);
    assert.equal(b.text, "No machine is waiting to be connected.");
    assert.ok(b.hints.some((s) => /same network/.test(s)), b.hints.join("|"));
    const never = N().emptyBlock(doc({ devices: [], search: null }), "en", URL_HINT, false);
    assert.ok(never && never.text, "never searched is still an empty list");
  });
});

describe("devices_truncated — the list is not the whole picture", () => {
  test("above 0: a short sentence in both languages that does not call them machines", () => {
    const M = N();
    assert.equal(typeof M.truncatedText, "function", "rcm.nearby.truncatedText is missing");
    const en = M.truncatedText(doc({ devices_truncated: 7 }), "en");
    const ko = M.truncatedText(doc({ devices_truncated: 7 }), "ko");
    assert.match(en, /\b7\b/);
    assert.match(en, /not listed|did not fit/);
    assert.match(ko, /7/);
    assert.match(ko, /넣지 못한/);
    assert.doesNotMatch(en, /machine/, "one knock id can count more than once (§4.4)");
    assert.doesNotMatch(ko, /7대/);
  });
  test("0, missing or junk: nothing", () => {
    const M = N();
    assert.equal(M.truncatedText(doc({ devices_truncated: 0 }), "en"), null);
    assert.equal(M.truncatedText(doc({ devices_truncated: undefined }), "en"), null);
    assert.equal(M.truncatedText(doc({ devices_truncated: "9" }), "en"), null);
    assert.equal(M.truncatedText(null, "en"), null);
  });
});

describe("errorDetail — the server's error, at most 200 characters", () => {
  test("a long body is cut; short ones and status codes pass", () => {
    const M = N();
    assert.equal(typeof M.errorDetail, "function", "rcm.nearby.errorDetail is missing");
    const long = M.errorDetail({ ok: false, status: 409, body: { error: "x".repeat(5000) } }, "en");
    assert.ok(long.length <= 201, String(long.length));
    assert.ok(long.startsWith("xxxx"));
    assert.equal(M.errorDetail({ ok: false, status: 409, body: { error: "device_gone: the machine left" } }, "en"),
      "device_gone: the machine left");
    assert.equal(M.errorDetail({ ok: false, status: 503, body: null }, "en"), "http 503");
    assert.ok(M.errorDetail({ ok: false, status: 0, body: null }, "ko").length > 0);
  });
});

describe("viewers off does not claim one cause", () => {
  test("advertising off or no responder — both are named", () => {
    const M = N();
    const off = { recorded: false, since: fromNow(-3600), rows: [], evicted: 0 };
    assert.match(M.viewersModel(off, "en", TZ, NOW).lines[0], /advertising is off or the responder is not running/);
    assert.match(M.viewersModel(off, "ko", TZ, NOW).lines[0], /광고가 꺼졌거나 응답기가 없/);
  });
});

// ── 3라운드(P5 엣지 감사 GAP 1 · 2 · 5 · 8) ──

describe("GAP1 a refused token on any nearby call", () => {
  test("401 and 403 are a lost token; other failures are not", () => {
    const M = N();
    assert.equal(typeof M.tokenLost, "function", "rcm.nearby.tokenLost is missing");
    assert.equal(M.tokenLost({ ok: false, status: 401, body: null }), true);
    assert.equal(M.tokenLost({ ok: false, status: 403, body: { error: "admin only" } }), true);
    [200, 202, 0, 404, 409, 429, 500, 503].forEach((s) =>
      assert.equal(M.tokenLost({ ok: s < 300, status: s, body: null }), false, String(s)));
    assert.equal(M.tokenLost(null), false);
  });
});

describe("GAP2 a finished window stays finished", () => {
  const open = Object.assign({}, WIN);
  const read = (row) => ({ ok: true, status: 200, body: { windows: [row] } });
  test("a late 'open' answer does not reopen a used, closed or gone window", () => {
    const M = N();
    const used = Object.assign({}, WIN, { state: "used", paired: { name: "mbp-kim" } });
    const closed = Object.assign({}, WIN, { state: "closed", reason: "cancelled" });
    const gone = M.windowNext(WIN, { ok: true, status: 200, body: { windows: [] } }, "en");
    [used, closed, gone].forEach((prev) => {
      const next = M.windowNext(prev, read(open), "en");
      assert.equal(next.state, prev.state, prev.state);
      const l = M.windowLine(next, dev(), true, "en", TZ, NOW, URL_HINT);
      assert.equal(l.poll, false, prev.state);
      assert.equal(l.cancellable, false, prev.state);
      assert.doesNotMatch(l.text, /Waiting/, prev.state);
    });
  });
  test("an unread window comes back to open when the server says so", () => {
    const M = N();
    const unk = M.windowNext(WIN, { ok: false, status: 503, body: null }, "en");
    assert.equal(M.windowNext(unk, read(open), "en").state, "open");
  });
});

describe("GAP5 a window state the page does not know", () => {
  test("anything but open, used and closed is unknown and read again — not closed", () => {
    const M = N();
    [{ state: "paused" }, { state: "gone" }, { state: null }, {}].forEach((patch) => {
      const row = Object.assign({}, WIN, { state: undefined }, patch);
      const next = M.windowNext(WIN, { ok: true, status: 200, body: { windows: [row] } }, "en");
      assert.equal(next.state, "unknown", JSON.stringify(patch));
      ["en", "ko"].forEach((lang) => {
        const l = M.windowLine(next, dev(), true, lang, TZ, NOW, URL_HINT);
        assert.equal(l.state, "unknown", lang + JSON.stringify(patch));
        assert.equal(l.poll, true, "keeps reading");
        assert.equal(l.cancellable, false);
        assert.doesNotMatch(l.text, /Closed|닫힘|Waiting|기다리는 중/, l.text);
      });
    });
    const odd = M.windowNext(WIN, { ok: true, status: 200, body: { windows: [Object.assign({}, WIN, { state: "paused" })] } }, "en");
    assert.ok(M.windowLine(odd, dev(), true, "en", TZ, NOW, URL_HINT).text.includes("paused"));
  });
  test("windowLine on its own: a strange state is unknown, not closed", () => {
    const l = N().windowLine(Object.assign({}, WIN, { state: "suspended" }), dev(), true, "en", TZ, NOW, URL_HINT);
    assert.equal(l.state, "unknown");
    assert.equal(l.poll, true);
  });
});

describe("GAP8 time limits and slower reads after failures", () => {
  // 가짜 시계 — 타이머를 받아 두고 시험이 손으로 돌린다(벽시계를 기다리지 않는다)
  function fakeClock() {
    const timers = new Map();
    let next = 1;
    return {
      timers,
      setTimeout: (fn, ms) => { const id = next++; timers.set(id, { fn, ms }); return id; },
      clearTimeout: (id) => { timers.delete(id); },
      fire(ms) {
        for (const [id, t] of [...timers]) if (t.ms === ms) { timers.delete(id); t.fn(); }
      },
    };
  }
  test("a read that never answers ends after 10 s, a write after 30 s; the request is aborted", async () => {
    const M = N();
    const clock = fakeClock();
    const signals = [];
    const hang = (path, opts) => { signals.push([opts.method, path, opts.signal]); return new Promise(() => {}); };
    const api = M.makeNearbyApi(hang, () => "tok", clock);
    const reads = [api.nearby(), api.windows()];
    const writes = [api.search(), api.open({ kind: "worker" }), api.cancel("worker", "a1b2c3d4e5f60718")];
    assert.deepEqual([...clock.timers.values()].map((t) => t.ms).sort((a, b) => a - b),
      [10000, 10000, 30000, 30000, 30000]);
    clock.fire(10000);
    for (const r of reads) {
      const got = await r;
      assert.equal(got.ok, false);
      assert.equal(got.status, 0);
      assert.equal(got.timeout, 10000);
    }
    const readSignals = signals.filter(([m]) => m === "GET").map(([, , s]) => s);
    assert.equal(readSignals.length, 2);
    assert.ok(readSignals.every((s) => s && s.aborted), "the timed-out reads are aborted");
    clock.fire(30000);
    for (const w of writes) assert.equal((await w).timeout, 30000);
    assert.match(M.errorDetail({ ok: false, status: 0, body: null, timeout: 10000 }, "en"), /10 s/);
    assert.match(M.errorDetail({ ok: false, status: 0, body: null, timeout: 10000 }, "ko"), /10초/);
  });
  test("an answer in time clears its timer", async () => {
    const clock = fakeClock();
    const ok = () => Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve("{}") });
    const r = await N().makeNearbyApi(ok, () => "tok", clock).nearby();
    assert.equal(r.status, 200);
    assert.equal(clock.timers.size, 0);
  });
  test("two failures in a row keep the pace, then the wait doubles up to a cap", () => {
    const M = N();
    assert.equal(typeof M.backoffMs, "function", "rcm.nearby.backoffMs is missing");
    const list = [0, 1, 2, 3, 4, 5, 6, 9].map((n) => M.backoffMs(M.NEARBY_REFRESH_MS, n, M.NEARBY_REFRESH_MAX_MS));
    assert.deepEqual(list, [5000, 5000, 5000, 10000, 20000, 40000, 60000, 60000]);
    const win = [0, 2, 3, 4, 5, 40].map((n) => M.backoffMs(M.NEARBY_WINDOW_POLL_MS, n, M.NEARBY_WINDOW_POLL_MAX_MS));
    assert.deepEqual(win, [2000, 2000, 4000, 8000, 16000, 30000]);
  });
});

// ── 4라운드(P6 확인 지적 1) ──

// 연결을 보낸 때(서버 시계) — 30초 전. 그 뒤에 연 창만 이 보내기가 연 것이다(5라운드)
const SENT = NOW - 30000;

describe("round 4 · a connect whose outcome the page does not know", () => {
  test("no answer, a network error and a 5xx without a server code are unsure; an answer the server chose is not", () => {
    const M = N();
    assert.equal(typeof M.openUnsure, "function", "rcm.nearby.openUnsure is missing");
    [
      { ok: false, status: 0, body: null, timeout: 30000 },
      { ok: false, status: 0, body: null },
      { ok: false, status: 502, body: null },
      { ok: false, status: 504, body: { error: "gateway timeout" } },
      { ok: false, status: 500, body: { error: "internal" } },
      null,
    ].forEach((r) => assert.equal(M.openUnsure(r), true, JSON.stringify(r)));
    [
      { ok: true, status: 201, body: { id: "a1b2c3d4e5f60718" } },
      { ok: false, status: 409, body: { error: "a worker pairing window is already open", code: "pair_window_open" } },
      { ok: false, status: 409, body: { error: "gone", code: "device_gone" } },
      { ok: false, status: 400, body: { error: "bad", code: "bad_pair_admin_request" } },
      { ok: false, status: 400, body: null },
      { ok: false, status: 503, body: { error: "could not save", code: "pair_failed" } },
      { ok: false, status: 501, body: { error: "pairing is not available", code: "pairing_unavailable" } },
    ].forEach((r) => assert.equal(M.openUnsure(r), false, JSON.stringify(r)));
  });
  test("the windows read finds the open window of that machine and kind, says none, or does not know", () => {
    const M = N();
    assert.equal(typeof M.openFound, "function", "rcm.nearby.openFound is missing");
    const mine = Object.assign({}, WIN, { knock_id: KNOCK, opened_at: fromNow(-20) });
    const read = (rows) => ({ ok: true, status: 200, body: { windows: rows } });
    const got = M.openFound(read([mine]), KNOCK, "worker", SENT);
    assert.equal(got.state, "found");
    assert.equal(got.row.id, WIN.id);
    // 그 사이 기기가 받아 간 창도 이 기기 · 이 kind 의 것이면 찾은 것이다
    const used = Object.assign({}, mine, { state: "used", paired: { name: "mbp-kim" } });
    assert.equal(M.openFound(read([used]), KNOCK, "worker", SENT).state, "found");
    // 둘이면 나중에 연 것
    const older = Object.assign({}, mine, { id: "0000000000000001", opened_at: fromNow(-900), state: "used" });
    assert.equal(M.openFound(read([older, mine]), KNOCK, "worker", SENT).row.id, WIN.id);
    const other = "f".repeat(32);
    [
      [],
      [Object.assign({}, mine, { knock_id: other })],
      [Object.assign({}, mine, { kind: "client" })],
      [Object.assign({}, mine, { state: "closed", reason: "cancelled" })],
      [Object.assign({}, mine, { knock_id: undefined })],
    ].forEach((rows) => assert.equal(M.openFound(read(rows), KNOCK, "worker", SENT).state, "none", JSON.stringify(rows)));
    [
      { ok: false, status: 503, body: { error: "server busy" } },
      { ok: false, status: 0, body: null, timeout: 10000 },
      { ok: true, status: 200, body: {} },
      { ok: true, status: 200, body: null },
      null,
    ].forEach((r) => assert.equal(M.openFound(r, KNOCK, "worker", SENT).state, "unknown", JSON.stringify(r)));
  });
  test("the three outcomes read differently in both languages, and none of them says failed for a window that opened", () => {
    const M = N();
    ["en", "ko"].forEach((lang) => {
      const late = M.openOutcomeText("found", "worker", "no answer within 30 s", lang);
      const none = M.openOutcomeText("none", "worker", "no answer within 30 s", lang);
      const unknown = M.openOutcomeText("unknown", "worker", "no answer within 30 s", lang);
      assert.equal(new Set([late, none, unknown]).size, 3, lang);
      [late, none, unknown].forEach((t) => assert.ok(t.includes("no answer within 30 s"), t));
      assert.doesNotMatch(late, /Not connected|연결하지 못했습니다/, late);
      assert.doesNotMatch(unknown, /Not connected|연결하지 못했습니다|did not open|열리지 않았습니다/, unknown);
      assert.ok(unknown.includes("rcm pair --cancel --worker"), unknown);
    });
    assert.match(M.openOutcomeText("none", "worker", "x", "en"), /^Not connected: x\b.*\byet\b/);
    assert.match(M.openOutcomeText("unknown", "client", "x", "en"), /^Not known whether the window opened/);
  });
});

describe("round 5 · only a window opened after this send counts as the one it opened", () => {
  const read = (rows) => ({ ok: true, status: 200, body: { windows: rows } });
  const mine = (patch) => Object.assign({}, WIN, { knock_id: KNOCK, opened_at: fromNow(-20) }, patch);
  test("a used window of that machine from minutes ago is not taken for the one just asked", () => {
    const M = N();
    const old = mine({ id: "0000000000000001", state: "used", opened_at: fromNow(-300), paired: { name: "mbp-kim" } });
    assert.equal(M.openFound(read([old]), KNOCK, "worker", SENT).state, "none");
    const oldOpen = mine({ id: "0000000000000002", opened_at: fromNow(-600) });
    assert.equal(M.openFound(read([oldOpen]), KNOCK, "worker", SENT).state, "none");
    // 새로 연 창은 찾은 것이다 — 옛 행과 같이 있어도
    const got = M.openFound(read([old, mine()]), KNOCK, "worker", SENT);
    assert.equal(got.state, "found");
    assert.equal(got.row.id, WIN.id);
    // 보낸 뒤에 연 창이 둘이면 나중에 연 것
    const a = mine({ id: "0000000000000003", opened_at: fromNow(-25) });
    const b = mine({ id: "0000000000000004", opened_at: fromNow(-10) });
    assert.equal(M.openFound(read([b, a]), KNOCK, "worker", SENT).row.id, "0000000000000004");
    assert.equal(M.openFound(read([a, b]), KNOCK, "worker", SENT).row.id, "0000000000000004");
    // 시계 차이를 재는 오차 몇 초는 봐준다 — 보낸 때보다 2초 앞선 창도 찾은 것이다
    assert.equal(M.openFound(read([mine({ opened_at: fromNow(-32) })]), KNOCK, "worker", SENT).state, "found");
  });
  test("when the send time or the window's opened_at is not known, a matching row is not known either", () => {
    const M = N();
    [null, undefined, NaN].forEach((since) => {
      assert.equal(M.openFound(read([mine()]), KNOCK, "worker", since).state, "unknown", String(since));
      // 그 기기 · 그 kind 의 행이 아예 없으면 시각을 몰라도 「없다」
      assert.equal(M.openFound(read([]), KNOCK, "worker", since).state, "none", String(since));
    });
    [null, "", "yesterday"].forEach((at) => {
      assert.equal(M.openFound(read([mine({ opened_at: at })]), KNOCK, "worker", SENT).state, "unknown", String(at));
    });
  });
  test("a 2xx without a string window id is an unsure answer too", () => {
    const M = N();
    [
      { ok: true, status: 200, body: { error: "<html>proxy login</html>" } },
      { ok: true, status: 200, body: null },
      { ok: true, status: 201, body: {} },
      { ok: true, status: 201, body: { id: 5 } },
      { ok: true, status: 204, body: null },
    ].forEach((r) => assert.equal(M.openUnsure(r), true, JSON.stringify(r)));
    assert.equal(M.openUnsure({ ok: true, status: 201, body: { id: "a1b2c3d4e5f60718" } }), false);
  });
  test("none says the server lists no new window yet, without claiming it never opens", () => {
    const M = N();
    const en = M.openOutcomeText("none", "worker", "no answer within 30 s", "en");
    const ko = M.openOutcomeText("none", "worker", "no answer within 30 s", "ko");
    assert.doesNotMatch(en, /did not open|so the window/, en);
    assert.doesNotMatch(ko, /열리지 않았습니다|없어서/, ko);
    assert.match(en, /\byet\b/, en);
    assert.match(ko, /아직/, ko);
    [en, ko].forEach((t) => assert.ok(t.includes("rcm pair --cancel --worker"), t));
  });
  test("the notice for an unknown outcome after the dialog closed names the machine and how to cancel", () => {
    const M = N();
    ["en", "ko"].forEach((lang) => {
      const t = M.openOutcomeText("notice", "client", "no answer within 30 s", lang, "mbp-kim");
      assert.ok(t.includes("mbp-kim") && t.includes("no answer within 30 s"), t);
      assert.ok(t.includes("rcm pair --cancel --client"), t);
      assert.notEqual(t, M.openOutcomeText("unknown", "client", "no answer within 30 s", lang), t);
    });
  });
});
