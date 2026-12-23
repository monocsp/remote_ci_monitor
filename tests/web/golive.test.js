"use strict";
// 출시 예약(M5s §4.5 · 결정 215 · 216 · 218) — 버전 페이지의 「출시 예약」 영역이 그리는 판단.
// 잠그는 것: status 가 그 플랫폼을 approved 라고 말할 때만 열린다 · both 는 둘 다 승인됐을 때만 ·
// 보내기는 admin · 신선한 plan · 고른 플랫폼 승인 · 사람이 친 번호가 승인 빌드와 같을 때만 ·
// 살아 있는 사슬이 있으면 닫힌다 · 시도하지 않은 플랫폼은 실패가 아니라 「시도 안 함」.
// M19(결정 809 · 824) — 보내기는 admin 이거나 이 저장소의 출시 권한(whoami `release`)이 있을 때만이고,
// 거절이 403 이면 토큰을 지우지 않고 권한을 다시 읽는다(`goliveRefusalAction`, 변이 m19-web-403-drops-token).

const { test, describe } = require("node:test");
const assert = require("node:assert/strict");
const { load } = require("./helpers");

const rcm = load();
const S = rcm.store;

const VERSION = { id: 7, ios_version: "1.2.0", android_version: "1.2.0", build_name: "1.2.0", state: "submitted" };
const PROFILE = { presets: { golive: "release-golive" }, plan_max_age_minutes: 30 };

function status(ios, android) {
  return { job_id: 90, state: "succeeded", stale: false,
    doc: { schema: 1, checked_at: "2026-11-23T01:00:00Z",
      ios: ios && { version: "1.2.0", build: 185, state: ios, raw_state: "X" },
      android: android && { version: "1.2.0", version_code: 185, state: android, raw_state: "Y" } } };
}
function plan(ios, android, extra) {
  return Object.assign({ job_id: 91, state: "succeeded", stale: false, build_name: "1.2.0",
    doc: { schema: 1, build_name: "1.2.0", plan_verdict: "blocked", reasons: [],
      platforms: { ios: ios, android: android } } }, extra || {});
}
const OK185 = { approved: true, approved_build: 185, raw_state: "PENDING_DEVELOPER_RELEASE" };
const NOT = { approved: false, approved_build: null, raw_state: "IN_REVIEW" };

function model(release, form, extra) {
  return S.goliveModel(Object.assign({ version: VERSION, release: release, profile: PROFILE,
    form: Object.assign({ open: true, when: "now", typed: "" }, form || {}), admin: true, token: true, maxAge: 30, repo: "app" }, extra || {}), "en");
}

describe("opening — only on a store's approved word for this version", () => {
  test("no golive role, no status, nothing approved → closed with a reason", () => {
    assert.match(model({}, {}, { profile: { presets: {} } }).openWhy, /golive role/);
    assert.match(model({}).openWhy, /No store status yet/);
    const m = model({ status: status("in_review", "in_review") });
    assert.equal(m.canOpen, false);
    assert.match(m.openWhy, /approved/);
  });
  test("one approved platform opens, and only that platform can be chosen; both needs both", () => {
    const m = model({ status: status("approved", "in_review") });
    assert.equal(m.canOpen, true);
    assert.deepEqual(m.choices, [{ value: "ios", enabled: true }, { value: "android", enabled: false }, { value: "both", enabled: false }]);
    assert.equal(m.platform, "ios");
    const both = model({ status: status("approved", "approved") });
    assert.deepEqual(both.choices.map((c) => c.enabled), [true, true, true]);
    // 고를 수 없는 것을 골라 두었으면 고를 수 있는 첫 것으로 돌아간다
    assert.equal(model({ status: status("approved", "in_review") }, { platform: "both" }).platform, "ios");
  });
  test("a status for another version name does not open it", () => {
    const st = status("approved", "approved");
    st.doc.ios.version = "1.1.9"; st.doc.android.version = "1.1.9";
    assert.equal(model({ status: st }).canOpen, false);
  });
  test("the plan it runs first reads every platform the version has", () => {
    assert.deepEqual(model({ status: status("approved", "in_review") }).planBody, { version_id: 7, mode: "plan", platform: "both" });
  });
});

describe("going live — the server's gate, drawn before sending", () => {
  const rel = (p, live) => ({ status: status("approved", "approved"), golive: { plan: p, result: null, live: live || [] }, jobs: [] });
  test("ready: admin, fresh plan, approved, the typed number equals the approved build", () => {
    const m = model(rel(plan(OK185, NOT)), { platform: "ios", typed: "185" });
    assert.equal(m.why, null);
    assert.deepEqual(m.body, { version_id: 7, mode: "release", platform: "ios", confirm_build_number: "185" });
    const at = model(rel(plan(OK185, NOT)), { platform: "ios", typed: "185", when: "at", at: "2026-11-23T15:00" });
    assert.equal(at.body.start_at, "2026-11-23T15:00");
    assert.equal(at.goLabel, "Book go-live");
  });
  test("each gate closes the button with its own reason; the number is never filled in", () => {
    // M19 — 권한이 없는 토큰의 이유는 admin 이 아니라 이 저장소의 출시 권한이다(GL25)
    const denied = model(rel(plan(OK185, NOT)), { platform: "ios", typed: "185" }, { admin: false });
    assert.equal(denied.why, "This token cannot go live for app — ask for a release grant on the server.");
    assert.equal(denied.can, false);
    assert.match(model(rel(plan(OK185, NOT)), { platform: "ios", typed: "" }).why, /Type the approved build number/);
    assert.match(model(rel(plan(OK185, NOT)), { platform: "ios", typed: "auto" }).why, /Type the approved build number/);
    assert.match(model(rel(plan(OK185, NOT)), { platform: "ios", typed: "184" }).why, /not the approved build/);
    assert.match(model(rel(plan(OK185, NOT)), { platform: "both", typed: "185" }).why, /Android is not approved/);
    assert.match(model(rel(plan(OK185, NOT, { stale: true })), { platform: "ios", typed: "185" }).why, /stale/);
    assert.match(model(rel(plan(OK185, Object.assign({}, OK185, { approved_build: 186 }))), { platform: "both", typed: "185" }).why, /different builds/);
    assert.match(model(rel(plan(OK185, NOT)), { platform: "ios", typed: "185", when: "at", at: "" }).why, /Pick a time/);
    assert.equal(model(rel(plan(OK185, NOT)), { platform: "ios", typed: "185" }).body.confirm_build_number, "185");
  });
  test("a booked or running go-live for this version closes it; another version's does not", () => {
    const live = [{ job_id: 12, state: "scheduled", build_name: "1.2.0", platform: "ios", not_before: "2026-11-23T06:00:00Z" }];
    const m = model(rel(plan(OK185, NOT), live), { platform: "ios", typed: "185" });
    assert.match(m.why, /#12 is already booked/);
    assert.equal(m.live.length, 1);
    const other = model(rel(plan(OK185, NOT), [Object.assign({}, live[0], { build_name: "1.1.9" })]), { platform: "ios", typed: "185" });
    assert.equal(other.why, null);
    assert.deepEqual(other.live, []);
  });
  test("a plan still being read, and one that ended without a file", () => {
    const r = rel(plan(OK185, NOT, { job_id: 91 }));
    const running = model(r, { platform: "ios", typed: "185", planJob: 95 });
    assert.equal(running.plan.state, "running");
    assert.match(running.why, /Wait for the plan/);
    r.jobs = [{ id: 95, state: "failed" }];
    assert.equal(model(r, { planJob: 95 }).plan.state, "failed");
  });
});

describe("M19 — a release grant opens the button; a 403 keeps the token (결정 809 · 824)", () => {
  const rel = () => ({ status: status("approved", "approved"), golive: { plan: plan(OK185, NOT), result: null, live: [] }, jobs: [] });
  test("GL24: a client token granted release for this repository can send, like an admin", () => {
    const m = model(rel(), { platform: "ios", typed: "185" }, { admin: false, canRelease: true });
    assert.equal(m.why, null);
    assert.equal(m.can, true);
    assert.deepEqual(m.body, { version_id: 7, mode: "release", platform: "ios", confirm_build_number: "185" });
  });
  test("GL25: without the grant the reason names the repository and never asks for an admin token", () => {
    ["en", "ko"].forEach((lang) => {
      const m = S.goliveModel({ version: VERSION, release: rel(), profile: PROFILE, repo: "app",
        form: { open: true, when: "now", typed: "185", platform: "ios" }, admin: false, canRelease: false, token: true, maxAge: 30 }, lang);
      assert.equal(m.can, false, lang);
      assert.match(m.why, /app/, lang);
      assert.doesNotMatch(m.why, /admin/, lang);
    });
    // 모름(확인 전 · 옛 서버)은 닫힌 쪽이다 — 키가 없으면 권한 없음으로 그린다
    assert.equal(model(rel(), { platform: "ios", typed: "185" }, { admin: false }).can, false);
  });
  test("GL25: the grant reason comes before the plan and the number, as the admin reason did", () => {
    const m = model({ status: status("approved", "approved"), golive: { plan: null, result: null, live: [] }, jobs: [] },
      { platform: "ios", typed: "" }, { admin: false, canRelease: false });
    assert.match(m.why, /cannot go live for app/);
  });
  test("GL40: 401 forgets the token, 403 keeps it and reads the right again, anything else does neither", () => {
    assert.equal(typeof S.goliveRefusalAction, "function");
    assert.equal(S.goliveRefusalAction(401), "forget");
    assert.equal(S.goliveRefusalAction(403), "reread");
    [409, 400, 404, 500, 0, undefined, null, "403"].forEach((status) =>
      assert.equal(S.goliveRefusalAction(status), "none", String(status)));
  });
});

// M19 가장자리 점검(batch-4 §3.2) — whoami `release` 를 읽는 한 줄은 닫힌 쪽이다. 브라우저 시험의 진짜 서버는
// 늘 목록을 주므로 그 밖의 꼴은 여기서만 잠근다(변이 m19-web-whoami-release-opens).
describe("M19 — whoami `release` is read closed: only a list of names opens (결정 796 · 799 · 809)", () => {
  test("no key (an older server), null, a string, an object or no answer is unknown, and unknown is closed", () => {
    assert.equal(typeof S.goliveReleaseOf, "function");
    assert.equal(typeof S.goliveCanRelease, "function");
    [["no key", { name: "macbook", admin: false }], ["null", { release: null }], ["a string", { release: "app" }],
      ["an object", { release: { app: true } }], ["no answer", null]].forEach(([label, me]) => {
      assert.equal(S.goliveReleaseOf(me), null, label);
      assert.equal(S.goliveCanRelease(false, S.goliveReleaseOf(me), "app"), false, label);
    });
  });
  test("only the names in the list count; other items are dropped", () => {
    const mixed = S.goliveReleaseOf({ release: [1, "app", null] });
    assert.deepEqual(mixed, ["app"]);
    assert.equal(S.goliveCanRelease(false, mixed, "app"), true);
    assert.deepEqual(S.goliveReleaseOf({ release: [] }), []);
  });
  test("names are compared as written — App is not app", () => {
    assert.equal(S.goliveCanRelease(false, S.goliveReleaseOf({ release: ["App"] }), "app"), false);
  });
  test("a grant for another repository leaves app's button off, with app's reason", () => {
    const canRelease = S.goliveCanRelease(false, S.goliveReleaseOf({ release: ["other-repo"] }), "app");
    assert.equal(canRelease, false);
    const rel = { status: status("approved", "approved"), golive: { plan: plan(OK185, NOT), result: null, live: [] }, jobs: [] };
    const m = model(rel, { platform: "ios", typed: "185" }, { admin: false, canRelease: canRelease });
    assert.equal(m.can, false);
    assert.match(m.why, /cannot go live for app/);
  });
  test("an admin token can send whatever the list says", () => {
    [null, [], ["other-repo"]].forEach((release) => assert.equal(S.goliveCanRelease(true, release, "app"), true, String(release)));
  });
});

describe("the last result — not_attempted is not a failure", () => {
  test("golive.json words become tones; reason not_attempted is drawn as «not attempted»", () => {
    const result = { job_id: 30, state: "failed",
      doc: { schema: 1, build_name: "1.2.0", platforms: {
        ios: { result: "failed", raw_state: null, reason: "not_attempted" },
        android: { result: "failed", raw_state: "IN_REVIEW", reason: "not_approved" } } } };
    const m = model({ status: status("approved", "in_review"), golive: { plan: null, result: result, live: [] } });
    assert.deepEqual(m.result.rows.map((r) => [r.platform, r.word, r.tone, r.text]), [
      ["ios", "not_attempted", "na", "iOS not attempted"],
      ["android", "failed", "bad", "Android failed"],
    ]);
    assert.equal(m.result.login, false);
  });
  test("needs_login raises the sign-in note; another version's result is not shown", () => {
    const result = { job_id: 31, state: "failed",
      doc: { schema: 1, build_name: "1.2.0", platforms: { android: { result: "needs_login", raw_state: "X" } } } };
    const m = model({ status: status("approved", "approved"), golive: { plan: null, result: result, live: [] } });
    assert.equal(m.result.login, true);
    assert.equal(m.result.rows[0].tone, "stale");
    result.doc.build_name = "1.1.9";
    assert.equal(model({ status: status("approved", "approved"), golive: { plan: null, result: result, live: [] } }).result, null);
  });
});

describe("Korean — particles follow the name, sentences end in 합쇼체 (#255 검증 P2)", () => {
  const I18N = require("../../src/remote_ci_monitor/web/i18n.js");
  test("the blocked reason picks 가 after iOS and Android, never a fixed 이", () => {
    assert.equal(I18N.t("ko", "golive.why.blocked", { names: "iOS" }), "iOS가 계획에서 승인 상태가 아닙니다.");
    assert.equal(I18N.t("ko", "golive.why.blocked", { names: "Android" }), "Android가 계획에서 승인 상태가 아닙니다.");
  });
  test("the cancel toast is a sentence; the result pills are all short state words", () => {
    assert.match(I18N.t("ko", "golive.cancelled", { id: 12 }), /니다\.$/);
    assert.equal(I18N.t("ko", "golive.result.requested"), "출시 요청됨");
    ["requested", "released", "published", "pending", "needs_login", "failed", "not_attempted"].forEach((w) =>
      assert.ok(!/니다\.?$/.test(I18N.t("ko", "golive.result." + w)), w));
  });
  test("the grant reason is one 합쇼체 sentence that names the repository (M19)", () => {
    const text = I18N.t("ko", "golive.why.grant", { repo: "app" });
    assert.match(text, /app/);
    assert.match(text, /니다\.$/);
    assert.doesNotMatch(text, /admin/);
  });
  test("the 409 role_not_configured toast is in the page's language and names the role (M19 P3 r1)", () => {
    // 서버 본문의 인자는 `role` 하나다(server.py `_role_preset` · `_golive_refusal`)
    assert.ok(I18N.has("error.role_not_configured"));
    const ko = I18N.t("ko", "error.role_not_configured", { role: "golive" });
    assert.match(ko, /golive 역할/);
    assert.match(ko, /profile\.presets\.golive/);
    assert.match(ko, /니다\.$/);
    assert.doesNotMatch(ko, /names a preset|is empty/);
    assert.match(I18N.t("en", "error.role_not_configured", { role: "golive" }), /golive role/);
    // 본문에 role 이 없어도 빈 자리를 말하지 않는다
    ["en", "ko"].forEach((lang) =>
      assert.doesNotMatch(I18N.t(lang, "error.role_not_configured", {}), /undefined|null/, lang));
  });
  test("#N takes 가 after the number, never a fixed 이 (#255 재검증 P3)", () => {
    const a = { id: 12, n: 30, state: "failed", detail: "iOS" };
    assert.match(I18N.t("ko", "golive.plan.no_doc", a), /작업 #12가 /);
    assert.match(I18N.t("ko", "golive.plan.stale", a), /계획 #12가 /);
    assert.match(I18N.t("ko", "golive.plan.failed", a), /계획 #12가 /);
    assert.match(I18N.t("ko", "golive.why.running", a), /#12가 이미/);
    ["golive.plan.no_doc", "golive.plan.stale", "golive.plan.failed", "golive.why.running"].forEach((k) =>
      assert.ok(!/#12 이/.test(I18N.t("ko", k, a)), k));
  });
});

