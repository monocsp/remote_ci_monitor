/* rcm moved.js — 은퇴한 옛 메인의 안내 쪽(M9 §4.7 5)이 싣는 스크립트 하나.
   은퇴 모드(retired.py)는 앱(app.js)을 싣지 않는다. CSP `script-src 'self'` 라서 인라인 스크립트도 못 쓰고,
   같은 출처의 이 파일만 싣는다. 이 출처의 `localStorage` 에 `rcm.token` 이 있으면 `<새 주소>/#/moved/<토큰>` 으로,
   없으면 `<새 주소>/` 로 옮긴다. 받는 쪽은 app.js 의 `adoptMovedToken` 이다. 스크립트가 꺼져 있어도 쪽의 링크가
   남는다. 글은 `navigator.language` 로 둘 가운데 하나를 고른다. */
(function () {
  "use strict";

  var TOKEN_RE = /^[A-Za-z0-9_-]{43}$/;   // `secrets.token_urlsafe(32)` — 조각에 그대로 들어간다
  var TEXT = {
    en: { moving: "Moving to the new coordinator…", title: "rcm moved" },
    ko: { moving: "새 메인으로 이동하는 중…", title: "rcm 메인이 옮겨졌습니다" }
  };

  function pickLang(language) {
    return typeof language === "string" && /^ko(-|_|$)/i.test(language) ? "ko" : "en";
  }

  /** 옮겨 갈 주소. 토큰은 형식이 맞을 때만 조각에 싣고(변환 없음), 주소가 http(s) 가 아니면 null. */
  function target(toUrl, token) {
    var u;
    try { u = new URL(String(toUrl)); } catch (e) { return null; }
    if (u.protocol !== "http:" && u.protocol !== "https:") return null;
    var base = u.origin + u.pathname.replace(/\/+$/, "");
    return base + "/" + (typeof token === "string" && TOKEN_RE.test(token) ? "#/moved/" + token : "");
  }

  function run(doc, win) {
    var link = doc.querySelector("a[href]");
    if (!link) return null;
    var token = null;
    try { token = win.localStorage.getItem("rcm.token"); } catch (e) { token = null; }   // mutcheck: m9-web-bookmark-token-dropped
    var url = target(link.getAttribute("href"), token);
    if (!url) return null;
    var text = TEXT[pickLang(win.navigator && win.navigator.language)];
    doc.title = text.title;
    var note = doc.createElement("p");
    note.textContent = text.moving;
    if (doc.body) doc.body.appendChild(note);
    win.location.replace(url);
    return url;
  }

  var api = { target: target, pickLang: pickLang, run: run };
  if (typeof module !== "undefined" && module.exports) module.exports = api;
  if (typeof document !== "undefined" && typeof window !== "undefined") run(document, window);
})();
