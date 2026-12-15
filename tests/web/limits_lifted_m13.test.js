"use strict";
// M13 PR8 (RP159): 짝짓지 않은 기기의 까닭 · 끊기 창 · SSH 칸의 글에 「Rust」 가 없다.
// 화면 문구는 두 언어를 같이 본다(docs/M13-workplan.md §4.10).

const test = require("node:test");
const assert = require("node:assert/strict");
const path = require("node:path");

const I18N = require(path.join(__dirname, "..", "..", "src", "remote_ci_monitor", "web", "i18n.js"));

const KEYS = ["devices.leave.status.unpaired", "devices.ssh.unpaired", "handover.reason.unpaired"];

test("RP159 the three unpaired texts name only the hand-made token", () => {
  for (const lang of I18N.LANGS) {
    for (const key of KEYS) {
      const text = I18N.t(lang, key, {});
      assert.doesNotMatch(text, /rust/i, `${lang}/${key}: ${text}`);
      assert.match(text, lang === "ko" ? /손으로 만든 토큰/ : /hand-made token/, `${lang}/${key}`);
    }
  }
});

test("RP159 no text of the catalogue mentions Rust in either language", () => {
  for (const lang of I18N.LANGS) {
    for (const key of Object.keys(I18N.MESSAGES[lang])) {
      const text = I18N.t(lang, key, { detail: "x", kind: "x", name: "x" });
      assert.doesNotMatch(String(text), /rust/i, `${lang}/${key}: ${text}`);
    }
  }
});

test("RP159 the main-device reason keeps the wording the spec gives", () => {
  assert.equal(
    I18N.t("ko", "handover.reason.unpaired", {}),
    "짝짓기 코드로 붙지 않은 기기입니다(손으로 만든 토큰으로 붙었습니다). 메인이 되려면 서버 신원 키를 봉해 받을 짝짓기 비밀이 있어야 합니다"
  );
  assert.equal(
    I18N.t("en", "handover.reason.unpaired", {}),
    "it was not paired with a code (it uses a hand-made token), so it cannot receive the server's identity key"
  );
});
