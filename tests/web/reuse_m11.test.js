"use strict";
// M11 PR3 — 최근 완료의 「재사용 · #A」 배지, 「다시 돌리기」 버튼, 로그 서랍의 안내(docs/m11-workplan.md §4.4 · §4.9).
//
// 서버가 문장을 내려보내지 않는다 — 페이지가 `summary_code` 와 `summary_args` 로 그린다(결정 37).
// 순수 함수라 DOM 없이 부른다. 같은 행의 진짜 브라우저 시험은 tests/test_web_browser_reuse_m11.py 다.

const { test, describe } = require("node:test");
const assert = require("node:assert/strict");
const { load } = require("./helpers");

const rcm = load();

function reusedJob(over) {
  return Object.assign({
    id: 412, state: "succeeded", preset: "gate", key: "gate", inputs: { scope: "full" },
    source: { mode: "tree" }, requester: { name: "bob-desk", label: "bob@desk" },
    summary_code: "reused_result", summary_args: { job_id: 409, requester: "alice@laptop", ran_on: "build-01", finished_at: "2026-12-03T10:00:00Z" },
    reused_from: { job_id: 409, requester: "alice@laptop", ran_on: "build-01", finished_at: "2026-12-03T10:00:00Z" },
  }, over || {});
}
const BOB = { me: "bob-desk", admin: false };

describe("reusedFromHtml (the badge)", () => {
  test("is exported", () => {
    for (const name of ["reusedFromHtml", "runAgainButtonHtml", "runAgainGoneHtml", "reusedLogNoteHtml", "runAgainCommand"]) {
      assert.equal(typeof rcm[name], "function", name);
    }
  });

  test("a reused job draws one badge that jumps to the original", () => {
    const html = rcm.reusedFromHtml(reusedJob(), "en");
    assert.match(html, /data-goto="409"/);
    assert.ok(html.includes(">reused · #409<"), html);
    assert.equal((html.match(/<button/g) || []).length, 1, html);
    assert.ok(rcm.reusedFromHtml(reusedJob(), "ko").includes(">재사용 · #409<"));
  });

  test("the origin comes from reused_from, and from summary_args when the key is missing", () => {
    const old = reusedJob({ reused_from: undefined });
    assert.match(rcm.reusedFromHtml(old, "en"), /data-goto="409"/);
    const both = reusedJob({ reused_from: { job_id: 7 }, summary_args: { job_id: 409 } });
    assert.match(rcm.reusedFromHtml(both, "en"), /data-goto="7"/);
  });

  test("a code without an integer origin draws nothing (no link to nowhere)", () => {
    assert.equal(rcm.reusedFromHtml(reusedJob({ reused_from: null, summary_args: {} }), "en"), "");
    assert.equal(rcm.reusedFromHtml(reusedJob({ reused_from: { job_id: "409" }, summary_args: null }), "en"), "");
    assert.equal(rcm.reusedFromHtml(reusedJob({ reused_from: { job_id: '409"><b>' }, summary_args: {} }), "en"), "");
  });
});

describe("SH43 jobs that did not reuse draw nothing", () => {
  const plain = [
    { id: 1, state: "succeeded", summary_code: null, summary_args: null },
    { id: 2, state: "failed", summary_code: "exit_code", summary_args: { code: 1 } },
    { id: 3, state: "cancelled", summary_code: "superseded", summary_args: { by: 9 } },
    // 코드가 달라도 `reused_from` 만 있는 문서는 재사용 잡이 아니다
    { id: 4, state: "succeeded", summary_code: "exit_code", reused_from: { job_id: 409 }, summary_args: { job_id: 409 } },
    null, undefined, {},
  ];
  test("badge and button are empty strings", () => {
    for (const job of plain) {
      for (const lang of ["ko", "en"]) {
        assert.equal(rcm.reusedFromHtml(job, lang), "", JSON.stringify(job));
        const owner = job && job.requester ? job.requester.name : "bob-desk";
        assert.equal(rcm.runAgainButtonHtml(job, { me: owner, admin: true }, lang), "", JSON.stringify(job));
        assert.equal(rcm.runAgainGoneHtml(job, lang), "", JSON.stringify(job));
      }
    }
  });
});

describe("runAgainButtonHtml (who sees it)", () => {
  test("the requester sees a button for the reused job", () => {
    const html = rcm.runAgainButtonHtml(reusedJob(), BOB, "en");
    assert.match(html, /data-run-again="412"/);
    assert.ok(html.includes(">Run again<"), html);
    assert.ok(rcm.runAgainButtonHtml(reusedJob(), BOB, "ko").includes(">다시 돌리기<"));
    assert.ok(!/disabled/.test(html), html);
  });

  test("an admin sees it on someone else's reused job", () => {
    assert.match(rcm.runAgainButtonHtml(reusedJob(), { me: "macmini-admin", admin: true }, "en"), /data-run-again="412"/);
  });

  test("another token, no token and an unverified token do not", () => {
    assert.equal(rcm.runAgainButtonHtml(reusedJob(), { me: "alice-laptop", admin: false }, "en"), "");
    assert.equal(rcm.runAgainButtonHtml(reusedJob(), { me: null, admin: false }, "en"), "");
    assert.equal(rcm.runAgainButtonHtml(reusedJob(), null, "en"), "");
    assert.equal(rcm.runAgainButtonHtml(reusedJob(), {}, "en"), "");
  });

  test("a joiner of the job is not its requester", () => {
    const job = reusedJob({ joiners: [{ name: "carol-mbp" }] });
    assert.equal(rcm.runAgainButtonHtml(job, { me: "carol-mbp", admin: false }, "en"), "");
  });

  test("after the press it is disabled until the answer comes", () => {
    const html = rcm.runAgainButtonHtml(reusedJob(), Object.assign({ busy: true }, BOB), "en");
    assert.match(html, /disabled/);
    assert.match(html, /data-run-again="412"/);
  });
});

describe("source_gone line", () => {
  test("says the files are gone and offers the --no-reuse command", () => {
    const html = rcm.runAgainGoneHtml(reusedJob(), "ko");
    assert.ok(html.includes("원본 파일이 서버에 더 없습니다 — 작업 폴더에서 다시 내 주세요"), html);
    assert.ok(html.includes('data-copy="rcm run gate -f scope=full --no-reuse"'), html);
    assert.ok(rcm.runAgainGoneHtml(reusedJob(), "en").includes("no longer on the server"));
  });

  test("a pool other than the default goes into the command; the default and any-capable do not", () => {
    const linux = reusedJob({ pool: "linux" });
    assert.equal(rcm.runAgainCommand(linux), "rcm run gate -f scope=full --pool linux --no-reuse");
    assert.equal(rcm.runAgainCommand(reusedJob({ pool: "default" })), "rcm run gate -f scope=full --no-reuse");
    assert.equal(rcm.runAgainCommand(reusedJob({})), "rcm run gate -f scope=full --no-reuse");
    // 요청한 풀은 `display_pool` 이 있으면 그것이다(서버의 후보 질의와 같은 규칙)
    assert.match(rcm.runAgainCommand(reusedJob({ pool: "default", display_pool: "linux" })), /--pool linux --no-reuse$/);
    // any-capable 잡은 풀에 묶이지 않았다 — 명령에도 풀을 넣지 않는다
    assert.equal(
      rcm.runAgainCommand(reusedJob({ pool: "linux", placement: "capable" })),
      "rcm run gate -f scope=full --no-reuse"
    );
  });

  test("a git_ref job keeps its --ref in the command", () => {
    const job = reusedJob({ source: { mode: "git_ref", ref: "main" }, inputs: {} });
    assert.equal(rcm.runAgainCommand(job), "rcm run gate --ref main --no-reuse");
  });
});

describe("reusedLogNoteHtml (the drawer)", () => {
  test("says the result was reused, links the original log and says who may read it", () => {
    const html = rcm.reusedLogNoteHtml(409, reusedJob(), BOB, "ko");
    assert.ok(html.includes("#409 의 결과를 썼습니다"), html);
    assert.match(html, /data-log="409"/);
    assert.ok(html.includes("#409 로그 열기"), html);
    assert.ok(html.includes("그 작업을 낸 사람과 admin 만"), html);
    assert.match(html, /data-run-again="412"/);
    const en = rcm.reusedLogNoteHtml(409, reusedJob(), BOB, "en");
    assert.ok(en.includes("Open job #409&#39;s log"), en);  // escape 한 아포스트로피
  });

  test("the button is for the requester only; the rest of the note stays", () => {
    const html = rcm.reusedLogNoteHtml(409, reusedJob(), { me: "alice-laptop", admin: false }, "en");
    assert.doesNotMatch(html, /data-run-again/);
    assert.match(html, /data-log="409"/);
  });

  test("an origin that is not a number draws nothing", () => {
    assert.equal(rcm.reusedLogNoteHtml("409", reusedJob(), BOB, "en"), "");
    assert.equal(rcm.reusedLogNoteHtml(null, reusedJob(), BOB, "en"), "");
  });
});
