"use strict";
// 서브의 화면이 자기 컴퓨터를 끊는 순수 함수(M10 PR3). docs/m10-workplan.md §4.6 · §4.12.
// 화면 배선은 tests/test_web_browser_leave_m10.py 가 진짜 Chrome 으로 본다.
//
// 잠그는 것(LV103 · LV104 · LV105~LV107 · LV110 · LV124 · LV145 · LV146):
// - 단추의 대상은 `how: "token"` 이고 워커가 있는 컴퓨터뿐이다.
// - 단추의 글은 토큰 길의 추정 여부(`data-here-token-guess`)를 따른다 — 거짓이면 「이 컴퓨터」다.
// - 읽은 답을 어떻게 가르는가: 물을 수 있는 줄 · 짝짓지 않은 줄 · 컴퓨터를 모름 · 주소가 안 맞음.
// - 끊기 요청의 답을 어떻게 읽는가 — 모르는 것을 끊었다고 하지 않는다.
// - 연결된 기기 줄의 SSH 칸: 모르면 「읽지 못했습니다」이고 「준비 안 됨」이 아니다.
// - 새 서버 호출의 경로 · 메서드 · 본문 · Bearer.

const { test, describe } = require("node:test");
const assert = require("node:assert/strict");
const { load, NOW, TZ, fromNow } = require("./helpers");

const rcm = load();
const CONNECTED = "2026-09-01T09:00:00.123456Z";

// 함수가 아직 없으면 TypeError 가 아니라 단언으로 빨개지게 한다
function N(name) {
  assert.equal(typeof rcm.nearby[name], "function", "rcm.nearby." + name + " is missing");
  return rcm.nearby[name];
}
function job(id, patch) {
  return Object.assign({ id: id, preset: "gate", state: "running", requester: "mbp", joiners: 1, irreversible: false }, patch || {});
}
function dev(patch) {
  return Object.assign({
    name: "build-01", kind: "worker", state: "idle", pool: "linux", bound_pool: "linux", paired: true,
    paired_host: "build-01", connected_at: CONNECTED, last_seen_at: fromNow(-2), lanes: 2, jobs: [], targeted: [],
    requested: [], holds: [], pool_waiting: null, closes_in_seconds: null, removing: null,
  }, patch || {});
}
function here(devices, patch) {
  return Object.assign({
    v: 1, generated_at: fromNow(0), why: null,
    computer: { label: "build-01", local: false, workers: devices.map((d) => d.name) }, devices: devices,
  }, patch || {});
}
function ok(body) { return { ok: true, status: 200, body: body }; }
// 눈에 보이는 글 — 줄 안의 태그(`bdi` · `code`)는 글을 끊지 않는다. 엔티티는 글자로 되돌린다
function text(html) {
  return html.replace(/<\/?(bdi|code)[^>]*>/g, "").replace(/<[^>]*>/g, " ").replace(/&lt;/g, "<").replace(/&gt;/g, ">")
    .replace(/&#39;/g, "'").replace(/&quot;/g, '"').replace(/&amp;/g, "&").replace(/\s+/g, " ").trim();
}

describe("the button", () => {
  test("LV103 only a token answer with a worker on the computer has a target", () => {
    const target = N("leaveTarget");
    const answer = (how, workers) => ({ how: how, guess: false, computer: { label: "build-01", local: false, workers: workers } });
    assert.deepEqual(target(answer("token", ["build-01"])), { label: "build-01", workers: ["build-01"] });
    assert.equal(target(answer("address", ["build-01"])), null);
    assert.equal(target({ how: null, guess: false, computer: null }), null);
    assert.equal(target(answer("token", [])), null);
    assert.equal(target(null), null);
    assert.equal(target(undefined), null);
    assert.equal(target({ how: "token", guess: false, computer: { label: "x", workers: "build-01" } }), null);
  });
  test("LV145 the text follows the token-guess of the line, not the pick", () => {
    const text = N("leaveButtonText");
    const t = { label: "build-01", workers: ["build-01"] };
    assert.equal(text(t, false, "ko"), "이 컴퓨터(build-01) 끊기");
    assert.equal(text(t, false, "en"), "Disconnect this computer (build-01)");
    assert.equal(text(t, true, "ko"), "build-01 끊기");
    assert.equal(text(t, true, "en"), "Disconnect build-01");
    // 모르면(문서에 없는 워커) 이 컴퓨터라고 말하지 않는다
    assert.doesNotMatch(text(t, null, "ko"), /이 컴퓨터/);
    assert.doesNotMatch(text(t, "", "en"), /this computer/);
    assert.doesNotMatch(text(t, true, "ko"), /이 컴퓨터/);
    assert.doesNotMatch(text(t, true, "en"), /this computer/);
  });
});

describe("what the dialog read", () => {
  test("LV104 a proven answer with usable rows asks", () => {
    const read = N("leaveRead")(ok(here([dev()])));
    assert.equal(read.kind, "ask");
    assert.deepEqual(read.rows.map((d) => d.name), ["build-01"]);
  });
  test("LV122 the two reasons that make the confirm off say so and keep no row", () => {
    const read = N("leaveRead");
    assert.equal(read(ok(here([], { why: "address_mismatch" }))).kind, "mismatch");
    assert.equal(read(ok(here([], { why: "no_computer", computer: null }))).kind, "no_computer");
    // 까닭이 있으면 줄이 와도 묻지 않는다
    assert.equal(read(ok(here([dev()], { why: "address_mismatch" }))).kind, "mismatch");
  });
  test("LV107 a worker that was not paired turns the confirm off", () => {
    const read = N("leaveRead")(ok(here([dev({ paired: false })])));
    assert.equal(read.kind, "unpaired");
    assert.deepEqual(read.rows.map((d) => d.name), ["build-01"]);
  });
  test("a failed, odd or empty answer is never an ask", () => {
    const read = N("leaveRead");
    assert.equal(read({ ok: false, status: 500, body: { error: "x" } }).kind, "unread");
    assert.equal(read({ ok: false, status: 0, body: null }).kind, "unread");
    assert.equal(read({ ok: false, status: 401, body: null }).kind, "unread");
    assert.equal(read(null).kind, "unread");
    assert.equal(read(ok({ v: 1 })).kind, "unread");
    assert.equal(read(ok({ v: 1, why: null, devices: "no" })).kind, "unread");
    assert.equal(read(ok(here([]))).kind, "empty");
    assert.equal(read(ok(here([dev({ jobs: undefined })]))).kind, "partial");
  });
  test("LV146 a 401 is told apart from a failure", () => {
    assert.equal(N("leaveRead")({ ok: false, status: 401, body: null }).login, true);
    assert.notEqual(N("leaveRead")({ ok: false, status: 500, body: null }).login, true);
  });
});

describe("the dialog text", () => {
  const rows = [dev({ jobs: [job(812), job(815)] })];
  test("LV104 the top line and the jobs it cancels, the button says cancel them all", () => {
    const html = N("leaveDialogHtml")(rows, "build-01", "ko");
    const t = text(html);
    assert.match(t, /이 컴퓨터\(build-01\)를 메인에서 끊습니다/);
    assert.match(t, /설정과 서비스를 스스로 지웁니다/);
    assert.match(t, /#812/);
    assert.match(t, /#815/);
    assert.equal(N("leaveGoText")(rows, "ko"), "모두 취소하고 끊기");
    assert.equal(N("leaveGoText")([dev()], "ko"), "끊기");
    assert.equal(N("leaveGoText")(rows, "en"), "Cancel them all and disconnect");
    assert.doesNotMatch(html, /지우려면|삭제/);
  });
  test("the hostile name stays text inside bdi", () => {
    const html = N("leaveDialogHtml")([dev({ name: "<img src=x onerror=1>" })], "<b>x</b>", "ko");
    assert.doesNotMatch(html, /<img|<b>x/);
    assert.match(html, /<bdi>/);
  });
  test("LV107 the unpaired text names rcm leave, no confirm text without a reason", () => {
    const t = text(N("leaveStatusText")("unpaired", null, "ko"));
    assert.match(t, /짝짓지 않고 만들어서\(손으로 만든 토큰\)/);
    assert.doesNotMatch(t, /Rust/);
    assert.match(t, /rcm leave/);
    assert.match(text(N("leaveStatusText")("unpaired", null, "en")), /rcm leave/);
  });
  test("LV122 the mismatch text and the no-computer text", () => {
    const mismatch = text(N("leaveStatusText")("mismatch", null, "ko"));
    assert.match(mismatch, /다른 주소로 메인에 닿아 이 컴퓨터임을 확인하지 못했습니다/);
    assert.match(mismatch, /연결된 기기/);
    assert.match(mismatch, /rcm leave/);
    const none = text(N("leaveStatusText")("no_computer", null, "ko"));
    assert.match(none, /토큰으로 이 컴퓨터를 알 수 없습니다/);
    assert.doesNotMatch(none, /VPN/);
  });
  test("LV124 the handover text says to press again later", () => {
    const t = text(N("leaveStatusText")("handing_over", null, "ko"));
    assert.match(t, /메인 교체가 진행 중이라 지금은 끊을 수 없습니다/);
    assert.match(t, /교체가 끝난 뒤 다시 누르세요/);
  });
  test("LV146 the end says disconnected, never deleted, never rcm web, never an error", () => {
    const done = text(N("leaveStatusText")("ended", null, "ko"));
    assert.match(done, /메인에서 끊었습니다/);
    assert.match(done, /다음 연락\(5초 안\)/);
    assert.match(done, /설정과 서비스를 지웁니다/);
    assert.doesNotMatch(done, /지웠습니다|rcm web|오류|실패/);
    const login = text(N("leaveStatusText")("ended_login", null, "ko"));
    assert.match(login, /메인에서 끊었습니다/);
    assert.match(login, /이 브라우저의 로그인도 함께 끝났습니다/);
    assert.doesNotMatch(login, /rcm web|오류|실패/);
    assert.match(text(N("leaveStatusText")("ended_login", null, "en")), /login .*ended/i);
  });
});

describe("the answer of the leave request", () => {
  const answer = N("leaveAnswer");
  const r = (status, body) => ({ ok: status >= 200 && status < 300, status: status, body: body });
  test("LV104 what the server said is what the page says", () => {
    assert.equal(answer(r(200, { state: "removed" })), "removed");
    assert.equal(answer(r(202, { state: "removing" })), "removing");
    assert.equal(answer(r(409, { code: "device_changed", device: dev() })), "changed");
    assert.equal(answer(r(404, { code: "no_such_device" })), "missing");
  });
  test("LV124 LV107 LV105 the refusals have their own words", () => {
    assert.equal(answer(r(409, { code: "handing_over" })), "handing_over");
    assert.equal(answer(r(409, { code: "device_not_paired" })), "unpaired");
    assert.equal(answer(r(403, { code: "not_this_computer" })), "mismatch");
    assert.equal(answer(r(403, { code: "no_computer" })), "no_computer");
    assert.equal(answer(r(400, { code: "bad_device_request" })), "refused");
  });
  test("a lost or odd answer is lost, never removed", () => {
    assert.equal(answer(null), "lost");
    assert.equal(answer(r(0, null)), "lost");
    assert.equal(answer(r(502, null)), "lost");
    assert.equal(answer(r(200, { state: "maybe" })), "lost");
    assert.equal(answer(r(200, null)), "lost");
  });
  test("LV146 a 401 is the end of this browser's login, not a failure", () => {
    assert.equal(answer(r(401, null)), "login");
  });
});

describe("the SSH cell of a connected machine", () => {
  const cell = (d, ssh, lang) => text(N("deviceRowHtml")(d, lang || "ko", TZ, NOW, null, ssh));
  const doc = (devices, patch) => ({ doc: Object.assign({ v: 1, enabled: true, include: "ok", devices: devices }, patch || {}), err: null });
  const rec = (patch) => Object.assign({ state: "prepared", why: null, aliases: ["rcm-build-01"], user: "ci", port: 22, expires_at: "2027-01-01T00:00:00Z" }, patch || {});
  test("LV110 prepared shows the command and says what was checked, no more", () => {
    const t = cell(dev(), doc({ "build-01": rec() }));
    assert.match(t, /ssh rcm-build-01/);
    assert.match(t, /그 컴퓨터 안에서 키를 확인함/);
    assert.match(t, /처음 접속할 때 알 수 있습니다/);
    const two = cell(dev(), doc({ "build-01": rec({ aliases: ["rcm-build-01", "rcm-build-01-2"] }) }));
    assert.match(two, /ssh rcm-build-01\b/);
    assert.match(two, /ssh rcm-build-01-2/);
  });
  test("LV110 sshd_off says to run the install line again", () => {
    const t = cell(dev(), doc({ "build-01": rec({ state: "not_prepared", why: "sshd_off", aliases: [] }) }));
    assert.match(t, /SSH 서버가 꺼져 있습니다/);
    assert.match(t, /설치 줄을 다시 실행하면 켭니다/);
  });
  test("LV110 a failed self test names the settings of the SSH server and not rcm doctor", () => {
    const t = cell(dev(), doc({ "build-01": rec({ state: "not_prepared", why: "self_test_failed", aliases: [] }) }));
    assert.match(t, /SSH 서버가 rcm 의 키를 받지 않습니다/);
    assert.match(t, /사람이 켠 SSH 서버의 설정을 바꾸지 않습니다/);
    assert.doesNotMatch(t, /rcm doctor/);
  });
  test("LV110 the other reasons each have a sentence", () => {
    const why = (w) => cell(dev(), doc({ "build-01": rec({ state: "not_prepared", why: w, aliases: [] }) }));
    assert.match(why("wsl"), /WSL/);
    assert.doesNotMatch(why("wsl"), /Windows/);
    // 1.0.x 서브의 옛 낱말은 새 서브의 `sshd_off` 와 같은 말이다(M17 PR6)
    assert.equal(why("windows"), why("sshd_off"));
    assert.match(why("windows"), /SSH 서버가 꺼져 있습니다/);
    assert.match(why("admin_keys_need_elevation"), /관리자라서 SSH 키는 승격한 창에서만/);
    assert.match(why("admin_keys_need_elevation"), /rcm setup --apply-ssh-key/);
    assert.match(why("keys_file_shared"), /다른 계정이 쓸 수 있어서/);
    assert.match(why("custom_data_dir"), /기본이 아닌 데이터 폴더/);
    assert.match(why("home_mismatch"), /홈 폴더를 확인하지 못해/);
    assert.match(why("unsafe_ssh_path"), /쓸 수 없는 글자/);
    assert.match(why("no_ssh_keygen"), /ssh 도구가 없습니다/);
    assert.match(why("unheard_of"), /unheard_of/);
  });
  test("LV110 alias_taken names the config file to use", () => {
    const t = cell(dev(), doc({ "build-01": rec({ state: "prepared", why: "alias_taken", aliases: [] }) }));
    assert.match(t, /이름이 이미 쓰여 있어 별칭을 만들지 않았습니다/);
    assert.match(t, /ssh -F <data_dir>\/ssh\/config rcm-build-01/);
  });
  test("LV110 a worker that was not paired says so and the dash is for no record", () => {
    assert.match(cell(dev({ paired: false }), doc({})), /짝짓지 않은 워커/);
    assert.match(cell(dev(), doc({})), /—/);
    assert.doesNotMatch(cell(dev(), doc({})), /SSH 상태를 읽지 못했습니다|준비/);
    assert.match(cell(dev(), doc({ "build-01": rec() }, { enabled: false })), /—/);
  });
  test("LV110 an unread state is one failure line and never says not prepared", () => {
    const t = cell(dev(), { doc: null, err: { ok: false, status: 404, body: null } });
    assert.match(t, /SSH 상태를 읽지 못했습니다/);
    assert.doesNotMatch(t, /준비 안|준비하지 않|준비되지/);
    const en = cell(dev(), { doc: null, err: { ok: false, status: 500, body: null } }, "en");
    assert.match(en, /Could not read the SSH state/);
    assert.doesNotMatch(en, /not prepared/i);
  });
  test("no cell for a client row, none when SSH was not asked, and none on a removing row", () => {
    assert.doesNotMatch(N("deviceRowHtml")(dev({ kind: "client" }), "ko", TZ, NOW, null, doc({})), /data-device-ssh/);
    assert.doesNotMatch(N("deviceRowHtml")(dev(), "ko", TZ, NOW, null, undefined), /data-device-ssh/);
    assert.doesNotMatch(N("deviceRowHtml")(dev({ state: "removing" }), "ko", TZ, NOW, null, doc({})), /data-device-ssh/);
  });
  test("the names in the cell are text", () => {
    const html = N("deviceRowHtml")(dev(), "ko", TZ, NOW, null, doc({ "build-01": rec({ aliases: ["<i>x</i>"] }) }));
    assert.doesNotMatch(html, /<i>x/);
  });
});

describe("wire", () => {
  test("K12 the three new calls: path, method, body and the bearer token", async () => {
    const calls = [];
    const fetchFn = (path, opts) => {
      calls.push([opts.method, path, opts.body || null, opts.headers.Authorization || null]);
      return Promise.resolve({ ok: true, status: 200, text: () => Promise.resolve('{"v":1}') });
    };
    const api = rcm.nearby.makeNearbyApi(fetchFn, () => "tok");
    assert.equal(typeof api.devicesHere, "function");
    assert.equal(typeof api.leaveDevice, "function");
    assert.equal(typeof api.deviceSsh, "function");
    const body = { name: "build-01", connected_at: CONNECTED, jobs: [812] };
    await api.devicesHere();
    await api.leaveDevice(body);
    await api.deviceSsh();
    assert.deepEqual(calls, [
      ["GET", "/api/devices/here", null, "Bearer tok"],
      ["POST", "/api/devices/leave", JSON.stringify(body), "Bearer tok"],
      ["GET", "/api/devices/ssh", null, "Bearer tok"],
    ]);
  });
  test("a token that changed since the dialog read its rows is a stale dialog", () => {
    // 이 창이 읽은 줄은 옛 토큰의 것이다 — 새 토큰으로 보내거나 그 401 을 「로그인도 끝남」으로 말하지 않는다
    const stale = N("leaveTokenChanged");
    assert.equal(stale("tok-a", "tok-b"), true);
    assert.equal(stale("tok-a", null), true);
    assert.equal(stale(null, "tok-b"), true);
    assert.equal(stale("tok-a", "tok-a"), false);
    assert.equal(stale(null, undefined), false);
    assert.equal(stale(null, ""), false);
  });
  test("the body of a leave is the row as it was drawn", () => {
    const rows = [dev({ jobs: [job(812)], targeted: [job(813, { state: "queued" })] }), dev({ name: "build-02" })];
    assert.deepEqual(N("leaveBodies")(rows), [
      { name: "build-01", connected_at: CONNECTED, jobs: [812, 813] },
      { name: "build-02", connected_at: CONNECTED, jobs: [] },
    ]);
  });
});
