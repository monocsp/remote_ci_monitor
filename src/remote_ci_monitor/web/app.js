/* rcm queue — app.js. 빌드 도구 없음. 정본: docs/wireframes/web-queue.html · docs/m2-workplan.md.
   앞부분은 순수 함수(window.rcm / module.exports — node --test 로 검사), 뒷부분은 DOM.
   규칙: 모르는 값은 "—", 절대 0·빈칸·긍정 문구로 그리지 않는다(fail-open 금지). */
(function (root) {
  "use strict";

  // 문자열 카탈로그(i18n.js). 브라우저는 앞서 실린 전역, node 테스트는 require.
  var I18N = (typeof require !== "undefined" && typeof module !== "undefined" && module.exports)
    ? require("./i18n.js")
    : ((typeof globalThis !== "undefined" && globalThis.rcmI18n) || (root && root.rcmI18n));
  var EN = "en";
  /** 키를 문장으로. `lang` 이 없으면 영어 — 순수 함수의 기존 계약을 지킨다. */
  function T(lang, key, args) { return I18N.t(lang || EN, key, args); }

  var DASH = "—";
  // M5n §7.3 — 「맞는 머신 없음」·「점검 실패」는 워커가 죽은 것 바로 다음으로 급하다.
  // `check_pending` 은 없다 — 점검이 끝나면 저절로 풀린다.
  // M5s — `needs_action` 이 맨 앞이다: 잡이 스스로 「사람이 이것을 해 달라」고 말했다. 모델의
  // `ACTIONABLE_REASONS` 와 같은 목록이다(tests/test_web_schedule_m5s.py 가 잠근다).
  // M5t-b §4.8 — `worker_unreachable_grace`(끊김 유예 중인 잡)는 `worker_down` 바로 뒤다.
  var ACTIONABLE = ["needs_action", "worker_down", "worker_unreachable_grace", "no_capable_machine", "check_failed", "stuck", "upload_stalled", "not_scheduled", "blocked_by_group", "overdue", "paused"];
  // `환경 바뀜` 칩이 사는 창(§8.3) — 지문이 이 안에서 바뀐 머신만
  var ENV_CHANGED_WINDOW_MS = 24 * 3600 * 1000;
  var TERMINAL = { succeeded: 1, failed: 1, timed_out: 1, cancelled: 1, lost: 1, expired: 1, retried: 1, exhausted: 1 };
  // 상태마다 모양이 하나씩. 채운 것은 도는 상태, 빈 것은 멈춘 상태다(§4.2) — `취소 중`(채운 사각)과
  // `취소됨`(빈 사각)이 색으로만 갈리면 색을 못 보는 사람에게 같은 것이 된다(WCAG 1.4.1).
  // `core/render_text._GLYPH` 와는 **일부러 다르다**: 터미널에는 색이 없어 상태 글자가 곧 채널이고,
  // 거기는 `✅`·`❌` 처럼 원래 다른 모양을 쓴다. 이 표는 색을 쓰는 화면의 것이다.
  // M5s — 예약(`scheduled` 시계), 시작 마감을 놓침(`expired` 빈 점선 원 — 돌지 않았다),
  // 다시 시도함(`retried` 도는 화살표), 시도를 다 씀(`exhausted` 막힌 원).
  var GLYPH = { running: "▶", queued: "○", uploading: "↑", cancelling: "■", succeeded: "✓",
    failed: "✗", timed_out: "⏱", cancelled: "□", lost: "?",
    scheduled: "◷", expired: "◌", retried: "↻", exhausted: "⊘" };
  /** 인라인 SVG 아이콘. 색은 `currentColor`, 크기는 1em — 문장 흐름에 붙어 산다.
      i18n 문자열에는 태그를 넣지 않는다(카탈로그는 글자만 담는다 — `token.help` 가 유일한 예외다).
      **위의 `GLYPH` 와는 다른 것이다**: 글리프는 상태 필의 모양 채널(WCAG 1.4.1)이라 글자로
      남아야 하고, 여기 아이콘은 장식이라 `aria-hidden` 으로 붙는다. */
  var ICON = {
    key: '<svg viewBox="0 0 16 16" width="1em" height="1em" fill="none" stroke="currentColor"'
      + ' stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
      + '<circle cx="5.5" cy="10.5" r="3.2"/><path d="M7.9 8.1 13.5 2.5"/>'
      + '<path d="M11 5l1.6 1.6"/></svg>',
    chain: '<svg viewBox="0 0 16 16" width="1em" height="1em" fill="none" stroke="currentColor"'
      + ' stroke-width="1.5" stroke-linecap="round" stroke-linejoin="round">'
      + '<path d="M6.4 9.6a2.6 2.6 0 0 1 0-3.7l2-2a2.6 2.6 0 0 1 3.7 3.7l-1 1"/>'
      + '<path d="M9.6 6.4a2.6 2.6 0 0 1 0 3.7l-2 2a2.6 2.6 0 0 1-3.7-3.7l1-1"/></svg>',
    chevronDown: '<svg viewBox="0 0 16 16" width="1em" height="1em" fill="none" stroke="currentColor"'
      + ' stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 6 8 10.5 12.5 6"/></svg>',
    chevronUp: '<svg viewBox="0 0 16 16" width="1em" height="1em" fill="none" stroke="currentColor"'
      + ' stroke-width="1.6" stroke-linecap="round" stroke-linejoin="round"><path d="M3.5 10 8 5.5 12.5 10"/></svg>'
  };
  function icon(name) { return '<span class="ic" aria-hidden="true">' + ICON[name] + "</span>"; }
  var BACKOFF = [2, 4, 8, 16, 30];
  var LOST_AFTER_MS = 30000;
  var POLL_MS = 10000;
  var TICK_MS = 1000;
  var REFETCH_COALESCE_MS = 300;
  var HIDDEN_PAUSE_MS = 60000;
  // 남은 저장 공간이 이 밑이면 사용률과 무관하게 경고한다 — 스냅샷 하나가 못 풀린다(§4.6-가)
  var DISK_LOW_FREE = 10 * 1024 * 1024 * 1024;
  // 「바쁨」은 85 에서 켜지고 **80 아래로 내려와야** 꺼진다. 빌드 머신의 CPU 는 일하는 동안
  // 85 를 계속 스쳐서, 경계가 하나면 판정이 표본마다 뒤집힌다. 푸는 값 80 은 새 숫자가 아니다 —
  // M5f 의 `cpu_max_percent` 기본값과 같은 「이 아래면 여유」다.
  var BUSY_ON = 85, BUSY_OFF = 80;

  function isNum(v) { return typeof v === "number" && isFinite(v); }
  function esc(s) {
    return String(s == null ? "" : s).replace(/[&<>"']/g, function (c) {
      return { "&": "&amp;", "<": "&lt;", ">": "&gt;", '"': "&quot;", "'": "&#39;" }[c];
    });
  }
  function pad2(n) { return (n < 10 ? "0" : "") + n; }

  // ── 표기 (목업 4절 · core/render_text 와 같은 규칙) ──
  function fmtDuration(seconds) {
    if (!isNum(seconds)) return DASH;
    var s = Math.max(0, Math.round(seconds));
    if (s < 60) return s + "s";
    var m = Math.floor(s / 60); s = s % 60;
    if (m < 60) return m + "m " + pad2(s) + "s";
    var h = Math.floor(m / 60); m = m % 60;
    return h + "h " + pad2(m) + "m";
  }
  function parseIso(iso) {
    if (!iso) return null;
    var t = Date.parse(iso);
    return isNaN(t) ? null : t;
  }
  function partsIn(ms, tz) {
    var opts = { year: "numeric", month: "short", day: "numeric", hour: "2-digit", minute: "2-digit", second: "2-digit", hour12: false };
    if (tz) opts.timeZone = tz;
    var out = {};
    try {
      new Intl.DateTimeFormat("en-US", opts).formatToParts(new Date(ms)).forEach(function (p) { out[p.type] = p.value; });
    } catch (e) {
      var d = new Date(ms);
      out = { year: String(d.getFullYear()), month: d.toLocaleString("en-US", { month: "short" }), day: String(d.getDate()),
        hour: pad2(d.getHours()), minute: pad2(d.getMinutes()), second: pad2(d.getSeconds()) };
    }
    if (out.hour === "24") out.hour = "00";
    return out;
  }
  function fmtClock(iso, tz, nowMs) {
    var t = parseIso(iso);
    if (t == null) return DASH;
    var p = partsIn(t, tz);
    var hm = p.hour + ":" + p.minute;
    if (isNum(nowMs)) {
      var q = partsIn(nowMs, tz);
      if (q.year !== p.year || q.month !== p.month || q.day !== p.day) return p.month + " " + p.day + " · " + hm;
    }
    return hm;
  }
  function fmtClockSeconds(iso, tz) {
    var t = parseIso(iso);
    if (t == null) return DASH;
    var p = partsIn(t, tz);
    return p.hour + ":" + p.minute + ":" + p.second;
  }
  // 나이·멈춘 시간은 거칠게(목업 4절): 60초 미만은 초, 그 위는 분·시를 내림. fmtAgo 와 Reason 의
  // 「upload stalled 2m」·「no output for 4m」이 같은 눈금을 쓴다.
  function fmtCoarse(seconds) {
    if (!isNum(seconds)) return DASH;
    var s = Math.max(0, Math.round(seconds));
    if (s < 60) return s + "s";
    if (s < 3600) return Math.floor(s / 60) + "m";
    return Math.floor(s / 3600) + "h";
  }
  function fmtAgo(seconds, lang) { return isNum(seconds) ? T(lang, "time.ago", { dur: fmtCoarse(seconds) }) : DASH; }
  function fmtCountdown(seconds, lang) {
    if (!isNum(seconds)) return DASH;
    if (seconds <= 0) return T(lang, "time.now");
    return T(lang, "time.in", { dur: fmtDuration(seconds) });
  }
  function fmtBytes(n) {
    if (!isNum(n)) return DASH;
    if (n >= 5e8) return (n / 1e9).toFixed(1) + " GB";  // 0.6 GB 부터 GB 한 자리(목업 「0.6 GB in use」)
    if (n >= 1e6) return Math.round(n / 1e6) + " MB";
    if (n >= 1e3) return Math.round(n / 1e3) + " KB";
    return Math.round(n) + " B";
  }
  function fmtMb(n) { return isNum(n) ? Math.round(n) + " MB" : DASH; }
  // 「30 / 48 MB」 — 단위는 한 번만(목업 11·31). 눈금은 total(없으면 received) 기준, 모르는 쪽은 —
  function fmtBytesPair(received, total) {
    var ref = isNum(total) ? total : received;
    if (!isNum(ref)) return DASH + " / " + DASH;
    var div = ref >= 5e8 ? 1e9 : ref >= 1e6 ? 1e6 : ref >= 1e3 ? 1e3 : 1;
    var unit = div === 1e9 ? "GB" : div === 1e6 ? "MB" : div === 1e3 ? "KB" : "B";
    var one = function (n) { return !isNum(n) ? DASH : div === 1e9 ? (n / div).toFixed(1) : String(Math.round(n / div)); };
    return one(received) + " / " + one(total) + " " + unit;
  }
  // 메모리·GPU 메모리는 GiB 로 세고 라벨은 GB (Activity Monitor · rcm top 과 같다). 업로드 크기는 fmtBytes(십진).
  function fmtMemory(n) {
    if (!isNum(n)) return DASH;
    var gib = n / 1073741824;
    if (gib >= 0.95) return gib.toFixed(1) + " GB";
    return Math.round(n / 1048576) + " MB";
  }
  // 디스크는 십진 GB 정수 — Finder·`df -H` 와 같은 눈금이고, 소수점을 빼야 미터 한 칸에 들어간다.
  // 1 TB 부터는 TB 한 자리 — 「7290 GB / 7995 GB」 보다 「7.3 TB / 8.0 TB」 가 짧고 바로 읽힌다.
  function fmtDisk(n) {
    if (!isNum(n)) return DASH;
    if (n >= 1e12) return (n / 1e12).toFixed(1) + " TB";
    if (n >= 1e9) return Math.round(n / 1e9) + " GB";
    if (n >= 1e6) return Math.round(n / 1e6) + " MB";
    return Math.round(n / 1e3) + " KB";
  }
  function fmtPct(v) { return isNum(v) ? Math.round(v) + "%" : DASH; }
  function ordinal(n, lang) {
    if (!isNum(n)) return DASH;
    return T(lang, "ordinal", { n: n });
  }
  function truncate(label, n) {
    if (label == null) return DASH;
    n = n || 40;
    var s = String(label);
    return s.length <= n ? s : s.slice(0, n - 1) + "…";
  }
  function stateWord(state, lang) {
    if (!state) return T(lang, "state.unknown");
    var key = "state." + state;
    return I18N.has(key) ? T(lang, key) : state;
  }
  function stateGlyph(state) { return GLYPH[state] || "·"; }

  // 로컬 레인만 센다 — server.lanes 가 로컬 수라 원격(worker 키) 항목을 섞으면 "3/2" 가 된다 (M5b-2)
  function busyCount(status) {
    var w = status && status.server && status.server.workers;
    if (!Array.isArray(w)) return null;
    return w.filter(function (x) { return !x.worker && x.state === "busy"; }).length;
  }
  function laneCount(status) {
    var s = status && status.server;
    if (!s) return null;
    if (isNum(s.lanes)) return s.lanes;
    return Array.isArray(s.workers) ? s.workers.filter(function (x) { return !x.worker; }).length : null;
  }
  function secondsSince(iso, nowMs) {
    var t = parseIso(iso);
    return t == null || !isNum(nowMs) ? null : (nowMs - t) / 1000;
  }
  function secondsUntil(iso, nowMs) {
    var t = parseIso(iso);
    return t == null || !isNum(nowMs) ? null : (t - nowMs) / 1000;
  }

  // 서버는 cancel.by · cancelled_by 에 토큰 이름을 쓴다. 요청자·합류자와 같으면 그 라벨을 보인다
  // (목업 30 「SIGTERM sent by alice@laptop」), 아니면 이름 그대로(macmini-admin · server).
  function personLabel(row, name) {
    if (!name) return DASH;
    var req = row && row.requester;
    if (req && req.name === name) return req.label || name;
    var js = row && Array.isArray(row.joiners) ? row.joiners : [];
    for (var i = 0; i < js.length; i++) if (js[i] && js[i].name === name) return js[i].label || name;
    return name;
  }

  // ── Reason 열 (항목 11) ──
  function reasonText(row, a, b, lang) {
    var nowMs = isNum(a) ? a : (isNum(b) ? b : null);
    var status = (a && typeof a === "object") ? a : ((b && typeof b === "object") ? b : null);
    var reason = row && row.reason;
    var est = (row && row.estimate) || {};
    var src = (row && row.source) || {};
    var links = [];
    var out = { text: T(lang, "reason.unknown"), actionable: false, links: links, cls: "" };
    if (!row || !reason) return out;
    // 조각을 모아 ` · ` 로 잇는다. 조각의 문구와 안쪽 어순은 언어마다 다르고, 잇는 방식은 같다.
    var parts = [];
    switch (reason) {
      case "running":
        out.text = isNum(row.lane)
          ? T(lang, "reason.running_lane", { lane: row.lane })
          : T(lang, "reason.running");
        break;
      case "waiting_for_lane": {
        parts.push(T(lang, "reason.waiting_for_lane"));
        var busy = busyCount(status), lanes = laneCount(status);
        // 로컬 레인이 없는 서버(lanes 0)는 원격 레인을 기다린다 — `0/0` 은 아무것도 말하지 않는다
        if (isNum(busy) && isNum(lanes) && lanes > 0) parts.push(T(lang, "reason.lanes_busy", { busy: busy, lanes: lanes }));
        if (isNum(row.ahead_job_id)) { parts.push(T(lang, "reason.behind", { id: row.ahead_job_id })); links.push({ jobId: row.ahead_job_id }); }
        if (isNum(est.wait_seconds)) parts.push(T(lang, "reason.frees_in", { dur: fmtDuration(est.wait_seconds) }));
        // any-capable · 지정 잡이면 어디서 돌지를 끝에 단다(M5n §8.3). pool 행은 오늘 그대로.
        var where = placementLabel(row, lang);
        if (where) parts.push(where);
        out.text = parts.join(" · "); break;
      }
      case "no_capable_machine": {
        // 머신마다 왜 안 되는지. 메모가 없으면 사유를 지어내지 않는다(§12) — 「알 수 없음」.
        var whyNot = placementNotes(row, lang);
        out.text = T(lang, "reason.no_capable_machine") + " · " + (whyNot.length ? whyNot.join(" · ") : T(lang, "reason.unknown"));
        out.actionable = true; out.cls = "stuck"; break;
      }
      case "check_failed": {
        var failedNotes = placementNotes(row, lang);
        out.text = T(lang, "reason.check_failed") + " · " + (failedNotes.length ? failedNotes.join(" · ") : T(lang, "reason.unknown"));
        // 실패한 점검 잡으로 바로 간다
        placementList(row).forEach(function (n) {
          var d = (n && n.detail) || {};
          if (n && n.code === "check_failed" && isNum(d.job_id)) links.push({ jobId: d.job_id });
        });
        out.actionable = true; out.cls = "stuck"; break;
      }
      case "check_pending": {
        // 점검이 끝나면 저절로 풀린다 — actionable 아님. 점검 이름은 처음 나온 차례로, 한 번씩.
        var checks = [];
        placementList(row).forEach(function (n) {
          var d = (n && n.detail) || {};
          if (n && n.state !== "eligible" && typeof d.check === "string" && d.check && checks.indexOf(d.check) < 0) checks.push(d.check);
        });
        out.text = checks.length ? T(lang, "reason.check_pending_named", { names: checks.join(", ") }) : T(lang, "reason.check_pending");
        break;
      }
      case "held_by_load": {
        // 숫자는 행이 아니라 `server.workers[]` 의 `hold_detail` 에서 온다 — 행 키를 안 늘린다
        parts.push(T(lang, "reason.held_by_load"));
        var why = holdWord(status, lang);
        if (why) parts.push(why);
        // 레인의 CPU 부하와 잡이 기다리는 컴퓨터의 까닭(메모리 · GPU)은 둘 다 보인다
        var loadNotes = placementNotes(row, lang);
        if (loadNotes.length) parts.push(loadNotes.join(" · "));
        out.text = parts.join(" · "); break;
      }
      case "waiting_for_machine":
        // 서버가 더 빠른 컴퓨터를 기다리게 한 잡(M7 §4.4) — 스스로 풀리는 이유라 actionable 아님
        out.text = T(lang, "reason.waiting_for_machine"); break;
      case "blocked_by_group": {
        var bb = row.blocked_by || {};
        // 조각은 남기고 모르는 숫자만 —(「frees in —」): 막는 잡이 있는 한 「언제 풀리나」는 늘 묻는 질문이다
        out.text = T(lang, "reason.blocked_by", {
          job: isNum(bb.job_id) ? "#" + bb.job_id : DASH,
          group: bb.group || row.concurrency_group || DASH
        }) + " · " + T(lang, "reason.frees_in", { dur: fmtDuration(bb.remaining_seconds) });
        if (isNum(bb.job_id)) links.push({ jobId: bb.job_id });
        out.actionable = true; out.cls = "blocked"; break;
      }
      case "uploading":
        out.text = T(lang, "reason.uploading", { bytes: fmtBytesPair(src.received_bytes, src.bytes) }); break;
      case "upload_stalled": {
        var since = secondsSince(src.last_received_at, nowMs);
        out.text = T(lang, "reason.upload_stalled", {
          since: fmtCoarse(since), bytes: fmtBytesPair(src.received_bytes, src.bytes)
        });
        out.actionable = true; out.cls = "stalled"; break;
      }
      case "materializing":
        // 목업 33: tree 는 「unpacking 48 MB」, git_ref 는 「fetching dev」, 둘 다 모르면 조각 없이
        parts.push(T(lang, "reason.preparing"));
        if (src.mode === "git_ref") { if (src.ref) parts.push(T(lang, "reason.fetching", { ref: src.ref })); }
        else if (isNum(src.bytes)) parts.push(T(lang, "reason.unpacking", { bytes: fmtBytes(src.bytes) }));
        out.text = parts.join(" · ");
        break;
      case "overdue": {
        var over = isNum(est.elapsed_seconds) && isNum(est.expected_seconds) ? est.elapsed_seconds - est.expected_seconds : null;
        out.text = T(lang, "reason.over_by", {
          over: fmtDuration(over), expected: fmtDuration(est.expected_seconds)
        });
        out.actionable = true; out.cls = "over"; break;
      }
      case "stuck": {
        // 근거(`estimate.stuck_code`)마다 다른 문장을 쓴다. 근거가 「현재 단계가 평소보다 오래」인데
        // 「지난 실행보다 n배 오래」를 함께 그리면 두 사실이 섞여 하나도 안 읽힌다.
        parts.push(T(lang, "reason.stuck"));
        var code = est.stuck_code;
        var prog = row.progress || null;
        if (code === "over_step") {
          var stepName = prog && prog.current_name;
          var stepSeconds = prog && isNum(prog.current_seconds) ? prog.current_seconds : null;
          var usual = isNum(est.step_expected_seconds) ? est.step_expected_seconds : null;
          // 배수 가드는 `over_elapsed` 쪽과 **같은 규칙**이다(아래 주석). 서버가 하한
          // (`max(배수 × 단계중앙값, no_output_seconds)`) 때문에 배수가 2 에 못 미치는
          // `over_step` 을 보낼 수 있고, 그러면 「평소보다 1배 오래」가 또 나온다.
          if (stepName && isNum(stepSeconds) && usual !== null && usual > 0) {
            var stepTimes = Math.floor(stepSeconds / usual);
            if (stepTimes >= 2) parts.push(T(lang, "reason.step_over", { step: stepName, n: stepTimes }));
            else parts.push(T(lang, "reason.step_slow", { step: stepName }));
          }
        } else if (code !== "no_output") {
          // `over_elapsed`, 그리고 `stuck_code` 를 안 보내는 **옛 서버 문서**가 여기로 온다.
          // 배수가 2 이상일 때만 붙인다 — 2026-09-15 화면의 「예상의 1배」가 바로 이 자리에서
          // 나왔다(`floor(1044 / 1020) === 1`). 1배는 사실이지만 아무것도 말하지 않는다.
          if (isNum(est.elapsed_seconds) && isNum(est.expected_seconds) && est.expected_seconds > 0) {
            var times = Math.floor(est.elapsed_seconds / est.expected_seconds);
            if (times >= 2) parts.push(T(lang, "reason.times_expected", { n: times }));
          }
        }
        var lo = row.progress && row.progress.last_output_at;
        var silentFor = secondsSince(lo, nowMs);
        if (isNum(silentFor)) parts.push(T(lang, "reason.no_output_for", { since: fmtCoarse(silentFor) }));
        out.text = parts.join(" · "); out.actionable = true; out.cls = "stuck"; break;
      }
      case "quiet": {
        // 조용함은 **관측**이지 경보가 아니다 — `actionable` 은 false 로 두고(`ACTIONABLE` 에도
        // 없다) 색은 회색이다. 이것을 「확인이 필요한 작업」에 올리면 오늘의 빨간 소음이 이름만
        // 바꿔 남는다.
        parts.push(T(lang, "reason.quiet"));
        var quietLo = row.progress && row.progress.last_output_at;
        var quietFor = secondsSince(quietLo, nowMs);
        if (isNum(quietFor)) parts.push(T(lang, "reason.no_output_for", { since: fmtCoarse(quietFor) }));
        out.text = parts.join(" · "); out.cls = "quiet"; break;
      }
      case "cancelling": {
        var c = row.cancel || {};
        var kill = secondsUntil(c.kill_at, nowMs);
        // 새 작업에 밀려 멈추는 중(M5o) — `superseded` 는 사람 이름이 아니다. 그 작업으로 가는 링크를 단다
        var succ = row.superseded_by;
        if (c.by === "superseded" && isNum(succ) && Math.floor(succ) === succ) {
          out.text = T(lang, "reason.superseded", { id: succ, kill: fmtCountdown(kill, lang) });
          links.push({ jobId: succ });
          break;
        }
        out.text = T(lang, "reason.sigterm", { by: personLabel(row, c.by), kill: fmtCountdown(kill, lang) }); break;
      }
      case "needs_action": {
        // 잡이 찍은 「사람이 할 일」(M5s 결정 213). code 와 note 는 잡이 쓴 것이라 번역하지 않는다 —
        // 서버가 note 의 제어문자를 지웠고, 화면은 그리는 자리에서 escape 한다
        var act = row.action && typeof row.action === "object" ? row.action : {};
        parts.push(T(lang, "reason.needs_action"));
        // 그룹 홀드(M5t-b §4.8)는 서버가 정한 코드다 — 원문 코드 대신 사람 말로, 홀드 잡으로 가는 링크
        var held = heldBy(row);
        if (held) {
          parts.push(T(lang, "reason.held_group", { group: held.group, id: held.id }));
          links.push({ jobId: held.id });
          out.text = parts.join(" · "); out.actionable = true; out.cls = "action"; break;
        }
        if (typeof act.code === "string" && act.code) parts.push(act.code);
        if (typeof act.note === "string" && act.note) parts.push(act.note);
        out.text = parts.join(" · "); out.actionable = true; out.cls = "action"; break;
      }
      case "paused": out.text = T(lang, "reason.paused"); out.actionable = true; break;
      case "not_scheduled": out.text = T(lang, "reason.not_scheduled"); out.actionable = true; break;
      case "worker_down": out.text = T(lang, "reason.no_worker"); out.actionable = true; break;
      case "worker_unreachable_grace":
        // 끊김 유예(M5t-b §4.8 · 결정 276) — 잡은 돈다. 워커가 유예 안에 돌아오면 이어 간다.
        // 취소 중인 잡은 이어지지 않는다 — 다시 붙은 워커가 멈춘다(결정 322, P6-1 G5)
        out.text = T(lang, row.state === "cancelling" ? "reason.unreachable_cancelling" : "reason.unreachable_grace", { worker: typeof row.ran_on === "string" && row.ran_on ? row.ran_on : null });   // mutcheck: web-grace-cancel-says-goes-on
        out.actionable = true; out.cls = "stalled"; break;
      default: out.text = T(lang, "reason.unknown");
    }
    return out;
  }

  function confidenceBadge(est, lang) {
    est = est || {};
    var n = isNum(est.sample_count) ? est.sample_count : null;
    var c = est.confidence;
    if (!c) {
      // 서버가 안 보냈을 때의 대체 계산 — 서버(core/queue.confidence)와 규칙이 같아야 한다.
      // 같이 도는 중이면 한 칸 내린다: 중앙값은 혼자 잰 것이다 (M5f).
      if (est.source === "measured") {
        var high = n != null && n >= 5;
        c = est.shared ? (high ? "med" : "low") : (high ? "high" : "med");
      }
      else if (est.source) c = "low";
      else return { cls: "low", text: T(lang, "conf.low_dash", { dash: DASH }) };
    }
    if (c === "overdue") return { cls: "over", text: T(lang, "conf.overdue") };
    // `group wait` 는 서버가 보내는 문구다(core/queue.py) — 화면에서만 자기 말로 바꾼다
    if (c === "group wait") return { cls: "low", text: T(lang, "conf.group_wait") };
    if (c === "high" || c === "med") {
      // 배지 글은 짧게, 원래 뜻(실측 n회의 중앙값)은 `title` 로 — 영어 `· measured n=12` 가 152px
      // 도착 칸을 넘겨 n 의 자릿수마다 표가 칸 폭을 다시 나눴다(오너 결정 2026-11-19).
      var word = T(lang, "conf." + c);
      if (n == null) {
        return { cls: c, text: T(lang, "conf.measured_no_n", { conf: word, dash: DASH }),
          title: T(lang, "conf.measured_no_n_title", { conf: word }) };
      }
      return { cls: c, text: T(lang, "conf.measured", { conf: word, n: n }),
        title: T(lang, "conf.measured_title", { conf: word, n: n }) };
    }
    return { cls: "low", text: T(lang, "conf.source", { source: est.source || DASH }) };
  }

  function etaText(row, tz, nowMs, lang) {
    var est = (row && row.estimate) || {};
    if (!est.finish_at) return { clock: DASH, rel: null };
    var busy = row.state === "running" || row.state === "cancelling";
    var total = busy ? est.remaining_seconds : (isNum(est.wait_seconds) && isNum(est.remaining_seconds) ? est.wait_seconds + est.remaining_seconds : null);
    if (row.reason === "blocked_by_group" && row.blocked_by && isNum(row.blocked_by.job_id)) {
      return { clock: T(lang, "eta.after", { id: row.blocked_by.job_id }), rel: "~" + fmtClock(est.finish_at, tz, nowMs) };
    }
    return { clock: fmtClock(est.finish_at, tz, nowMs), rel: isNum(total) ? T(lang, "eta.in", { dur: fmtDuration(total) }) : null };
  }

  function elapsedText(row, nowMs, lang) {
    var est = (row && row.estimate) || {};
    var st = row && row.state;
    if (st === "running" || st === "cancelling") {
      var sub = isNum(est.waited_seconds) && est.waited_seconds > 0 ? T(lang, "elapsed.waited", { dur: fmtDuration(est.waited_seconds) }) : null;
      return { main: fmtDuration(est.elapsed_seconds), sub: sub };
    }
    if (st === "queued") return { main: T(lang, "elapsed.waiting", { dur: fmtDuration(est.waited_seconds) }), sub: null };
    return { main: DASH, sub: null };
  }

  function pool0(status) { return status && Array.isArray(status.pools) && status.pools.length ? status.pools[0] : null; }
  function poolsOf(status) { return status && Array.isArray(status.pools) ? status.pools : []; }
  // 모든 풀의 큐를 이어 붙인다. 어느 풀이든 queue 가 null(조회 실패)이면 undefined — unknown 이지 ok 가 아니다
  function queueOf(status) {
    var pools = poolsOf(status);
    if (!pools.length) return undefined;
    var all = [];
    for (var i = 0; i < pools.length; i++) {
      if (!Array.isArray(pools[i].queue)) return undefined;
      all = all.concat(pools[i].queue);
    }
    return all;
  }
  // 모든 풀의 완료 잡을 끝난 시각 내림차순으로. 기본 풀 밖의 잡은 `_pool` 을 달아 Recent 가 칩을 그린다.
  // 어느 풀이든 recent 가 null(조회 실패)이면 undefined — 「완료 잡 없음」이 아니라 unknown 이다
  function recentOf(status) {
    var pools = poolsOf(status);
    if (!pools.length) return undefined;
    var all = [];
    for (var i = 0; i < pools.length; i++) {
      var r = pools[i] && pools[i].recent;
      if (!Array.isArray(r)) return undefined;
      for (var j = 0; j < r.length; j++) all.push(i === 0 ? r[j] : Object.assign({}, r[j], { _pool: pools[i].name }));
    }
    all.sort(function (a, b) { return (Date.parse(b.finished_at) || 0) - (Date.parse(a.finished_at) || 0); });
    return all;
  }
  // ── 풀 (M5b) ──
  // Host 절의 카드 목록(M5b-4): 기본 풀의 표본이 먼저(제목 = 이름, 오늘 그대로), 그 뒤 다른 풀의
  // 워커 표본(제목 `<이름> · pool <풀>`). 표본이 없거나 null 인 원격 풀은 카드를 만들지 않는다.
  /** 서버 자신의 표본(`source: "local"`)인데 서버에 로컬 레인이 없나(M5t-a §3 C11) — 샘플러는
   * 돌지만 그 머신은 잡을 돌리지 않는다. 원격 워커의 표본 · 레인이 있는 서버는 false. */
  function hostRunsNoJobs(status, host) {
    var s = status && status.server;
    return !!(host && host.source === "local" && s && s.lanes === 0);
  }
  /** 호스트 카드 이름 줄의 사실(`hostCardHtml`) — OS · 코어 · 부하, 서버 자신인데 로컬 레인이
   * 없으면 「잡을 돌리지 않는 머신」을 끝에 단다(M5t-a §3 C11). */
  function hostFacts(status, h, lang) {
    h = h || {};
    return (h.os || DASH) + " · " + T(lang, "host.cores_load", { cores: isNum(h.cores) ? h.cores : DASH, load: Array.isArray(h.load) && isNum(h.load[0]) ? h.load[0].toFixed(1) : DASH })
      + (hostRunsNoJobs(status, h) ? " · " + T(lang, "host.runs_no_jobs") : "");
  }
  function hostCards(status, lang) {
    var pools = poolsOf(status);
    var out = [];
    pools.forEach(function (pl, i) {
      if (!pl || !Array.isArray(pl.hosts)) return;
      pl.hosts.forEach(function (h) {
        if (!h) return;
        var title = i === 0 ? (h.name || DASH) : T(lang, "host.pool", { host: h.name || DASH, pool: pl.name || DASH });
        out.push({ title: title, pool: pl.name || "default", host: h });
      });
    });
    return out;
  }

  /**
   * 큐를 「지금 도는 것」과 「기다리는 것」으로 나눈다(§4.6-라). 빈 묶음도 남긴다 — 화면이
   * 「지금 도는 것 없음」을 그릴 수 있어야 한다. 행 순서는 `sortQueue` 가 정한 그대로.
   */
  function queueGroups(rows, lang) {
    var list = Array.isArray(rows) ? rows : [];
    var running = list.filter(function (r) { return r && (r.state === "running" || r.state === "cancelling"); });
    var waiting = list.filter(function (r) { return !r || (r.state !== "running" && r.state !== "cancelling"); });
    return [
      { key: "running", title: T(lang, "queue.group_running", { n: running.length }), rows: running },
      { key: "waiting", title: T(lang, "queue.group_waiting", { n: waiting.length }), rows: waiting }
    ];
  }

  function poolHeader(pool, lang) {
    if (!pool || pool.name === "default" || !pool.name) return "";
    var noWorkers = isNum(pool.lanes) && pool.lanes === 0;
    return T(lang, "pool.name", { name: pool.name }) + (noWorkers ? " · " + T(lang, "pool.no_workers") : "");
  }
  function poolSummary(pools) {
    if (!Array.isArray(pools)) return { running: null, waiting: null, pools: 0 };
    var running = 0, waiting = 0;
    for (var i = 0; i < pools.length; i++) {
      var q = pools[i] && pools[i].queue;
      if (!Array.isArray(q)) return { running: null, waiting: null, pools: pools.length };
      for (var j = 0; j < q.length; j++) {
        if (q[j].state === "running" || q[j].state === "cancelling") running++; else waiting++;
      }
    }
    return { running: running, waiting: waiting, pools: pools.length };
  }
  // ── 작업 없는 풀의 한 줄 (M5z §4.9 · 결정 513) ──
  /** 기본 풀 밖의 어느 풀에 작업이 하나라도 있나. 못 읽은 풀(`queue: null`)은 「있다」가 아니다. */
  function otherPoolsHaveJobs(status) {
    return poolsOf(status).slice(1).some(function (p) { return !!p && Array.isArray(p.queue) && p.queue.length > 0; });
  }
  /** 그 풀에 등록된 원격 워커를 머신마다 하나로(`server.workers[]` 는 레인마다 한 항목이다). 일하는
      레인이 하나라도 있으면 `busy`, 그다음으로 노는 레인이 하나라도 있으면 `idle` 이다. 둘 다 없으면
      첫 레인의 상태를 쓴다. */
  function poolMachines(status, pool) {
    var all = ((status || {}).server || {}).workers;
    var byName = {}, out = [];
    (Array.isArray(all) ? all : []).forEach(function (w) {
      if (!w || !w.worker || w.pool !== pool) return;
      var key = "w:" + w.worker;
      if (!byName[key]) { byName[key] = { name: w.worker, lanes: [] }; out.push(byName[key]); }
      byName[key].lanes.push(w);
    });
    return out.map(function (m) {
      var at = function (state) { return m.lanes.filter(function (w) { return w.state === state; }); };
      var lane = at("busy")[0] || at("idle")[0] || m.lanes[0];
      return { name: m.name, state: lane.state, since: lane.since, jobs: at("busy").map(function (w) { return w.job_id; }).filter(isNum) };
    });
  }
  /** 줄 하나에 쓰는 머신 수. 넘치면 `+N` 이고 끊긴 머신은 세지도 접지도 않는다 — `rcm top` 의 머리줄과
      같은 규칙이다(M5b-4, `core/render_text.py` 의 `MAX_REMOTE_PILLS`). */
  var EMPTY_POOL_MACHINES = 5;
  /**
   * 큐가 빈 풀마다 한 줄 — `linux · build-01 대기 · 작업 없음`. 기본 풀(`pools[0]`)과 등록된 워커가 없는
   * 풀(작업 이력만 남은 풀)은 줄이 없고, 큐를 못 읽은 풀은 빨간 띠가 말한다(`extraPoolsQueueHtml`).
   * 「프리셋이 없습니다」는 서버가 **센** 0 일 때만이다 — null(못 셈) · 키 없음(옛 서버)은 모르는 것이다.
   */
  function emptyPoolsHtml(status, tz, nowMs, lang) {
    var paused = !!((status || {}).server || {}).paused;
    return poolsOf(status).slice(1).map(function (p) {
      if (!p || !Array.isArray(p.queue) || p.queue.length) return "";
      var machines = poolMachines(status, p.name);
      if (!machines.length) return "";
      var parts = ["<b>" + esc(p.name) + "</b>"], live = 0, folded = [];
      machines.forEach(function (m) {
        var down = m.state === "down";
        if (!down && ++live > EMPTY_POOL_MACHINES) { folded.push(m.name); return; }
        var text = m.name + " " + workerState(m.state, lang) + m.jobs.map(function (id) { return " #" + id; }).join("")
          + (down ? ", " + T(lang, "queue.pool_last_heard", { clock: fmtClock(m.since, tz, nowMs) }) : "");
        parts.push('<span class="' + esc(m.state || "") + '">' + esc(text) + "</span>");
      });
      if (folded.length) parts.push('<span title="' + esc(folded.join(" · ")) + '">+' + folded.length + "</span>");
      if (paused) parts.push('<span class="paused">' + esc(T(lang, "worker.paused")) + "</span>");
      // 큐는 최대 0.2초 전의 것이고 워커의 상태는 지금 것이다 — 막 집은 작업이 큐에 아직 없을 수 있다
      if (!machines.some(function (m) { return m.state === "busy"; })) parts.push(esc(T(lang, "queue.pool_no_jobs")));   // mutcheck: web-empty-pool-busy-without-jobs
      if (p.presets_count === 0) parts.push('<span class="no-presets">' + esc(T(lang, "queue.pool_no_presets")) + "</span>");   // mutcheck: web-empty-pool-unknown-presets
      return '<div class="pool-empty" data-empty-pool="' + esc(p.name) + '">' + parts.join(" · ") + "</div>";
    }).join("");
  }

  /** 홀드에 막힌 대기 행이면 {group, id}(M5t-b §4.8). `action.code` 가 `irreversible_hold` 이고
      `blocked_by` 에 홀드 잡 번호와 그룹이 있을 때만 — 모르면 지어내지 않는다(오늘의 줄로). */
  function heldBy(row) {
    var act = row && row.action;
    var bb = row && row.blocked_by;
    if (!act || typeof act !== "object" || act.code !== "irreversible_hold") return null;
    if (!bb || typeof bb !== "object" || !isNum(bb.job_id) || typeof bb.group !== "string" || !bb.group) return null;
    return { group: bb.group, id: bb.job_id };
  }
  /** 상태 문서의 열린 그룹 홀드(M5t-b §4.8). 키가 없으면(옛 서버) `[]`, null 이면(서버가 못 읽음) null.
      읽을 수 없는 항목이 하나라도 있어도 null 이다: 빼고 보이면 짧은 목록이 「그게 전부」로 읽힌다.
      `rcm check` 의 `_hold_rows` · `rcm doctor` 의 `parse_holds` 와 같은 규칙이다. */
  function holdsOf(status) {
    if (!status || !("irreversible_holds" in status)) return [];
    var h = status.irreversible_holds;
    if (!Array.isArray(h)) return null;   // mutcheck: holds-null-read-as-none
    var ok = h.filter(function (x) {
      return x && typeof x === "object" && isNum(x.job_id) && Math.floor(x.job_id) === x.job_id && typeof x.group === "string" && x.group.trim() !== ""
        // `worker: null` 은 로컬 레인이다 — 키가 없거나 다른 꼴이면 로컬과 구별할 수 없다(P6-1 G7)
        && "worker" in x && (x.worker === null || typeof x.worker === "string");   // mutcheck: web-hold-missing-worker-read-as-local
    });
    return ok.length === h.length ? ok : null;   // mutcheck: holds-unreadable-entry-dropped
  }
  /** 빈 대기열의 문장 키(P6-2). null 이면 「rcm run <preset> 하면 바로 시작」이다. 열린 그룹 홀드가
   *  있으면 그 그룹의 프리셋은 풀기 전에는 시작하지 않으므로 그 약속을 하지 않는다. 홀드를 못
   *  읽었으면 모른다고 말한다(`rcm top` 과 같은 규칙, P6-1 G3). */
  function queueEmptyKey(status) {
    var server = (status && status.server) || {};
    var localOnly = Array.isArray(server.workers) ? server.workers.filter(function (w) { return !w.worker; }) : [];
    var allDown = localOnly.length && localOnly.every(function (w) { return w.state === "down"; });
    if (server.paused || allDown) return "queue.empty_paused";
    var holds = holdsOf(status);
    if (holds === null) return "queue.empty_holds_unknown";
    if (holds.length) return "queue.empty_held";   // mutcheck: web-held-empty-promises-start
    return null;
  }
  /** 홀드 하나의 사람 문장 — 원인 코드는 드러내지 않는다. */
  function holdText(hold, lang) {
    return T(lang, "hold.needs_look", {
      group: hold.group, id: hold.job_id, preset: hold.preset || DASH,
      worker: typeof hold.worker === "string" && hold.worker ? hold.worker : null
    });
  }
  /** 홀드 잡의 행에 다는 칩 하나(M5t-b §4.8). 그 잡에 열린 홀드가 없으면 null. */
  function holdChip(status, jobId, lang) {
    var holds = holdsOf(status) || [];
    for (var i = 0; i < holds.length; i++) {
      if (holds[i].job_id === jobId) return { text: T(lang, "hold.chip"), title: holdText(holds[i], lang) };
    }
    return null;
  }
  /** 로그 서랍의 머리 줄에 붙는 한 마디(M5t-b §4.6) — `log_complete` 가 **거짓**일 때만. */
  function logCompleteNote(job, lang) {
    return job && job.log_complete === false ? T(lang, "drawer.log_incomplete") : null;
  }
  // 서랍 머리 줄의 한 마디 — 목록 행이 있으면 그 행, 없으면 서랍이 읽은 잡 문서(P6-1 G8)
  function drawerLogNote(row, doc, lang) {
    return logCompleteNote(row || doc, lang);   // mutcheck: drawer-log-note-ignores-job-doc
  }
  /** 서랍 아랫줄의 글(P6-2 G8). 로그 답(`drawer.log`)이 아직 없으면 null 이다 — 쓰지 않는다. 로그
   *  답과 잡 문서 중 어느 쪽이 늦게 와도 같은 글이 된다. */
  function drawerSubText(drawer, row, lang) {
    var log = drawer && drawer.log;
    if (!log) return null;
    var gap = drawerLogNote(row, drawer.doc, lang);
    return T(lang, log.more ? "drawer.live" : "drawer.finished", { bytes: fmtBytes(log.next) }) + (gap ? " · " + gap : "");
  }
  /** 늦게 온 잡 문서를 서랍에 받는다. 그 사이 다른 잡의 서랍으로 바뀌었으면 받지 않는다(거짓). */
  function drawerTakeDoc(drawer, id, job) {
    if (!job || !drawer || drawer.jobId !== id) return false;
    drawer.doc = job;
    return true;
  }
  /** 워커에서 지금 소식이 오는 행인가(P6-1 G6). 끊김 유예 중이면 아는 것은 마지막으로 들은 값뿐이다 —
   *  단계 · 경과 초를 스스로 세지 않고, 막대도 세지 않는다. */
  function heardLive(row) {
    return !(row && row.reason === "worker_unreachable_grace");   // mutcheck: web-unreachable-row-ticks
  }
  /** 행 왼쪽 레인의 형편 한 칸. 우선순위 `stuck > overdue > quiet > running` — 한 행에 채운 칩은 상태
   *  필 하나뿐이고, 이상은 레인에서 한 번만 빨강으로 말한다. 끊긴 잡은 회색(`quiet`)이다: 도는지
   *  모르고, 초과 · 멈춤도 마지막으로 들은 값으로는 판정하지 않는다(G6). 서버가 그 둘을 내지 않지만
   *  옛 서버의 행도 같게 그린다. */
  function laneClass(row) {
    var est = (row && row.estimate) || {};
    var busy = row && (row.state === "running" || row.state === "cancelling");
    if (busy && !heardLive(row)) return "quiet";
    if (est.stuck) return "stuck";
    if (est.overdue) return "overdue";
    if (est.quiet) return "quiet";
    return busy ? "run" : null;
  }

  // ── 요약 (항목 23 · 24 · 25) ──
  function notMoving(status, me, lang) {
    var q = queueOf(status);
    if (!Array.isArray(q)) return { kind: "unknown", lines: [] };
    var lines = [];
    var unknown = false;
    // 열린 그룹 홀드마다 한 줄(M5t-b §4.8) — 그 그룹에 대기 잡이 없어도. 사람만 푼다: `needs_action` 자리
    var holds = holdsOf(status);
    (holds || []).forEach(function (h) {
      lines.push({ jobId: h.job_id, reason: "irreversible_hold", text: holdText(h, lang), rank: 0 });
    });
    q.forEach(function (row) {
      if (!("reason" in row)) { unknown = true; return; }
      if (row.reason === "running" || row.reason === "waiting_for_lane" || row.reason === "uploading" || row.reason === "materializing" || row.reason === "cancelling") return;
      if (ACTIONABLE.indexOf(row.reason) === -1) return;
      var r = reasonText(row, status, Date.parse(status.generated_at), lang);
      lines.push({ jobId: row.id, reason: row.reason, text: r.text, rank: ACTIONABLE.indexOf(row.reason) });
    });
    // 예약 행(M5s 결정 233) — 반복 사슬이 시도 사이를 기다리는 동안에도 표식이 남는다. 이유가 없는
    // 예약은 아무것도 아니다(「모른다」가 아니다).
    var sc = scheduledOf(status);
    sc.rows.forEach(function (row) {
      if (!row || ACTIONABLE.indexOf(row.reason) === -1) return;
      var r = reasonText(row, status, Date.parse(status.generated_at), lang);
      lines.push({ jobId: row.id, reason: row.reason, text: r.text, rank: ACTIONABLE.indexOf(row.reason) });
    });
    if (unknown && !lines.length) return { kind: "unknown", lines: [] };
    // 예약을 못 읽었으면 「확인할 것 없음」이라고 말할 수 없다(fail-open 금지, #257 검증 P1) — 거기
    // 표식이 있었을 수 있다. 줄이 없으면 「모른다」, 있으면 그 줄만 그리고 「나머지 없음」은 빼게 한다
    var schedUnknown = sc.kind === "error";
    if (schedUnknown && !lines.length) return { kind: "unknown", lines: [], why: "scheduled" };
    // 홀드를 못 읽었으면(null) 같은 규칙이다 — 거기 사람이 풀어야 할 그룹이 있었을 수 있다
    if (holds === null && !lines.length) return { kind: "unknown", lines: [], why: "holds" };
    lines.sort(function (a, b) { return a.rank - b.rank || (a.jobId || 0) - (b.jobId || 0); });
    if (lines.length && schedUnknown) return { kind: "list", lines: lines, partial: true };
    if (lines.length && holds === null) return { kind: "list", lines: lines, partial: true, why: "holds" };
    if (lines.length) return { kind: "list", lines: lines };
    return { kind: "ok", lines: [] };
  }
  /** 「확인이 필요한 작업」 띠가 그릴 줄(세 줄까지)과 꼬리 글. 넘치면 「그 밖에 N개 더」 —
   *  「그 밖에 없음」은 정말 다 그렸고 모르는 것도 없을 때만이다(P6-1 G1, fail-open 금지). */
  var STUCK_BAND_MAX = 3;
  function stuckBand(nm, lang) {
    var lines = (nm && nm.lines) || [];
    var shown = lines.slice(0, STUCK_BAND_MAX);
    var more = lines.length - shown.length;
    var tail = [];
    if (more > 0) tail.push(T(lang, "summary.and_more", { n: more }));
    // 예약 · 홀드를 못 읽었으면 「그 밖에 없다」고 말하지 않는다 — 모르는 것이 남아 있다
    if (nm && nm.partial) tail.push(T(lang, nm.why === "holds" ? "summary.holds_unknown" : "summary.scheduled_unknown"));
    else if (nm && nm.others > 0) { /* 다른 컴퓨터의 줄이 접혀 있다 — 「그 밖에 없음」이라고 말하지 않는다(M12) */ }
    else if (more <= 0) tail.push(T(lang, "summary.nothing_else_stuck"));   // mutcheck: stuck-band-overflow-all-clear
    return { lines: shown, tail: tail };
  }

  function isMine(row, me) {
    if (!me || !row) return false;
    if (row.requester && row.requester.name === me) return true;
    return Array.isArray(row.joiners) && row.joiners.some(function (j) { return j && j.name === me; });
  }

  // ── 예약 (M5s §4.1 「표시」) ──
  /**
   * 모든 풀의 `scheduled[]` 를 시각순으로(같으면 번호순). 큐 표와 따로 간다.
   * `kind`: `absent`(키가 없는 옛 서버 — 절을 그리지 않는다) · `error`(어느 풀이든 `scheduled` 가
   * null 이거나 `scheduled_error` 가 왔다 — 빈 목록과 다르다, fail-open 금지) · `empty` · `list`.
   * `rows` 는 상태 문서의 행 그대로다(취소 표시가 그 행에 붙는다). 기본 풀 밖이면 `pools[id]` 에 풀 이름.
   */
  function scheduledOf(status) {
    var pools = poolsOf(status);
    var rows = [], names = {}, seen = false;
    for (var i = 0; i < pools.length; i++) {
      var pl = pools[i];
      if (!pl || !("scheduled" in pl)) continue;
      seen = true;
      if (!Array.isArray(pl.scheduled) || pl.scheduled_error) {
        return { kind: "error", rows: [], pools: {}, error: pl.scheduled_error || null, code: pl.scheduled_error_code || null };
      }
      for (var j = 0; j < pl.scheduled.length; j++) {
        var r = pl.scheduled[j];
        if (!r) continue;
        rows.push(r);
        if (i > 0 && pl.name) names[r.id] = pl.name;
      }
    }
    if (!seen) return { kind: "absent", rows: [], pools: {} };
    var at = function (r) { var t = parseIso(r.not_before); return t == null ? Infinity : t; };
    rows.sort(function (a, b) { return (at(a) - at(b)) || ((a.id || 0) - (b.id || 0)); });
    return { kind: rows.length ? "list" : "empty", rows: rows, pools: names };
  }
  /** 예약 행 하나의 글. 시각은 표시 시간대로, 모르면 —. **ETA 는 없다** — 승격 전의 잡이 언제
      끝날지는 지어내지 않는다. 반복 사슬의 다음 시도면 몇 번째인지, 사슬의 표식이 있으면 이유. */
  function scheduledRowModel(row, tz, nowMs, lang, me) {
    row = row || {};
    var inputs = row.inputs && typeof row.inputs === "object" ? row.inputs : {};
    var req = row.requester || {};
    var attempt = null;
    if (isNum(row.attempt) && row.attempt > 1) {
      attempt = isNum(row.max_attempts)
        ? T(lang, "sched.attempt_of", { n: row.attempt, total: row.max_attempts })
        : T(lang, "sched.attempt", { n: row.attempt });
    }
    return {
      id: row.id,
      preset: row.preset || row.key || DASH,
      inputs: Object.keys(inputs).map(function (k) { return k + "=" + inputs[k]; }),
      requester: req.label || req.name || DASH,
      when: T(lang, "sched.at", { clock: fmtClock(row.not_before, tz, nowMs) }),
      deadline: T(lang, "sched.start_by", { clock: fmtClock(row.start_deadline, tz, nowMs) }),
      mine: isMine(row, me),
      attempt: attempt,
      reason: row.reason ? reasonText(row, nowMs, null, lang) : null
    };
  }

  /** 웹 머리의 알림 실패 배지(M5s §4.7). 서버 메모리의 수라 재시작하면 0 이 된다. 0 · 없음 ·
      숫자가 아니면 null — 그리지 않는다. */
  function notifyFailuresBadge(server, lang) {
    var n = server && server.notify_failures;
    if (!isNum(n) || n <= 0) return null;
    return { text: T(lang, "header.notify_failures", { n: n }), title: T(lang, "header.notify_failures_title", { n: n }) };
  }

  // 취소 버튼이 잠기는가(M5j G5). 서버가 취소에 제출 capability 를 요구하면(`server.cancel_requires_submission_token`)
  // 페이지는 그 비밀을 가질 수 없다 — 비밀은 `rcm run` 을 돌린 세션의 상태 파일에만 있다. admin 토큰만 연다.
  // 키가 없는 옛 서버·꺼진 서버는 오늘 그대로 열려 있다. `me` 는 `/api/whoami` 의 `{name, admin}` 또는 null.
  function cancelLocked(server, me) {
    if (!server || server.cancel_requires_submission_token !== true) return false;
    return !(me && me.admin === true);
  }

  // 시각은 status.display_timezone · generated_at 기준(§2 시그니처가 (status, me) 라 다른 데서 올 수 없다).
  // text 에 잡 id 는 넣지 않는다 — id 는 렌더 층이 버튼으로 따로 그린다(목업 23 「<b>#412</b> running …」).
  function yourJobs(status, me, lang) {
    if (!me) return { kind: "no_token", lines: [], more: 0 };
    var q = queueOf(status);
    if (!Array.isArray(q)) return { kind: "unknown", lines: [], more: 0 };
    var mine = sortQueue(q.filter(function (r) { return isMine(r, me); }));
    if (!mine.length) return { kind: "none", lines: [], more: 0 };
    var lines = mine.slice(0, 2).map(function (row) { return yourLine(row, status, lang); });
    return { kind: "list", lines: lines, more: Math.max(0, mine.length - 2) };
  }
  /** 「내 작업」 한 줄의 글 — `yourJobs` 와 `hereYours`(M12)가 같은 글을 쓴다. */
  function yourLine(row, status, lang) {
    var tz = status.display_timezone || undefined;
    var nowMs = parseIso(status.generated_at);
    var busy = row.state === "running" || row.state === "cancelling";
    var eta = etaText(row, tz, nowMs, lang);
    var t;
    if (busy) t = T(lang, "your.eta", { state: stateWord(row.state, lang), clock: eta.clock }) + (eta.rel ? " · " + eta.rel : "");
    else {
      // 대기 줄은 짧게: 순번 · ETA · 이유의 첫 조각(「2nd in line · ETA 09:58 · waiting for lane」). 그룹 대기는 ~시각
      // `after #N` 은 카탈로그가 만든 문구라 언어마다 다르다 — 조각 비교 대신 blocked 여부로 고른다
      var blocked = row.reason === "blocked_by_group";
      var clock = blocked && eta.rel ? eta.rel : eta.clock;
      var head = isNum(row.position)
        ? T(lang, "ordinal.in_line", { ordinal: ordinal(row.position, lang) })
        : stateWord(row.state, lang);
      t = T(lang, "your.in_line", { ordinal: head, clock: clock });
      // 이유의 첫 조각. 「알 수 없음」이면 붙이지 않는다(언어와 무관하게 같은 판정)
      var reason = reasonText(row, nowMs, status, lang);
      var brief = reason.text.replace(/^⛓ /, "").split(" · ")[0];
      if (brief && row.reason && row.reason !== "unknown" && reason.text !== T(lang, "reason.unknown")) t += " · " + brief;
    }
    var joined = Array.isArray(row.joiners) ? row.joiners.length : 0;
    if (joined) t += " · " + T(lang, "your.joined", { n: joined });
    return { jobId: row.id, text: t, state: row.state };
  }

  // {cpu, mem, gpu, disk, diskFree, load, verdict} — 퍼센트는 정수(목업 4절), load 는 「3.5 / 10」 문자열(§2).
  // 85% 이상이면 busy(아는 값이 이미 바쁘다고 말하므로 partial 보다 우선), 하나라도 모르면 partial, 넷 다 모르면 unknown.
  // 디스크는 기준이 둘이다(§4.6-가): 사용률 85% 이상, 또는 남은 공간 10 GiB 미만. 큰 디스크는 90%
  // 라도 넉넉하고 작은 디스크는 80% 라도 빌드가 안 돈다 — 하나만 보면 틀린다.
  // load·cores 는 판정에 안 들어간다 — 텍스트만 —.
  // `prev` 는 이 호스트의 **직전 판정**이다. 주면 이력이 붙는다: 한 번 busy 가 된 호스트는
  // 전부 80 아래로 내려와야 busy 를 놓는다(85 를 스칠 때마다 「바쁨↔여유」가 깜빡이지 않게).
  // 안 주면 오늘 규칙 그대로다 — 첫 렌더와 순수 호출부가 안 바뀐다.
  function hostPressure(host, prev) {
    if (!host) return { cpu: null, mem: null, gpu: null, disk: null, diskFree: null, load: DASH, verdict: "no_sample" };
    var pct = function (v) { return isNum(v) ? Math.round(v) : null; };
    var cpu = pct(host.cpu && host.cpu.busy);
    var mem = host.memory && isNum(host.memory.used_bytes) && isNum(host.memory.total_bytes) && host.memory.total_bytes > 0
      ? pct(host.memory.used_bytes / host.memory.total_bytes * 100) : null;
    var gpu = pct(host.gpu && host.gpu.util_pct);
    var d = host.disk || null;
    var disk = d && isNum(d.used_bytes) && isNum(d.total_bytes) && d.total_bytes > 0
      ? pct(d.used_bytes / d.total_bytes * 100) : null;
    var diskFree = d && isNum(d.free_bytes) ? d.free_bytes : null;
    var lowDisk = isNum(diskFree) && diskFree < DISK_LOW_FREE;
    var load1 = Array.isArray(host.load) && isNum(host.load[0]) ? host.load[0] : null;
    var load = isNum(load1) ? load1.toFixed(1) + " / " + (isNum(host.cores) ? host.cores : DASH) : DASH;
    var vals = [cpu, mem, gpu, disk];
    var known = vals.filter(isNum);
    var limit = prev === "busy" ? BUSY_OFF : BUSY_ON;
    var verdict;
    if (lowDisk) verdict = "busy";
    else if (!known.length) verdict = "unknown";
    else if (known.some(function (v) { return v >= limit; })) verdict = "busy";
    else if (known.length < vals.length) verdict = "partial";
    else verdict = "fine";
    return { cpu: cpu, mem: mem, gpu: gpu, disk: disk, diskFree: diskFree, load: load, verdict: verdict };
  }

  function queueHeader(status, nowMs, lang) {
    var q = queueOf(status);
    if (!Array.isArray(q)) return T(lang, "queue.unknown");
    var running = 0, waiting = 0, oldest = null;
    q.forEach(function (r) {
      if (r.state === "running" || r.state === "cancelling") running++;
      else {
        waiting++;
        var w = r.estimate && isNum(r.estimate.waited_seconds) ? r.estimate.waited_seconds : secondsSince(r.created_at, nowMs);
        if (isNum(w) && (oldest == null || w > oldest)) oldest = w;
      }
    });
    var t = T(lang, "queue.counts", { total: q.length, running: running, waiting: waiting });
    if (waiting) t += " · " + T(lang, "queue.oldest_waiting", { dur: fmtDuration(oldest) });
    var busy = busyCount(status), lanes = laneCount(status);
    // 분배 전용(M5t-a 결정 243) — `lanes 0/0 busy` 는 「다 놀고 있다」로 읽힌다
    if (lanes === 0) t += " · " + T(lang, "queue.no_local_lanes");
    else if (isNum(busy) && isNum(lanes)) t += " · " + T(lang, "queue.lanes_busy", { busy: busy, lanes: lanes });
    return t;
  }

  // running → cancelling → 대기. 실행 중은 레인 순(목업 표·머리 필이 lane 1 → 2), 대기는 position 순, 동률은 id.
  function sortQueue(rows) {
    if (!Array.isArray(rows)) return [];
    function rank(r) { return r.state === "running" ? 0 : r.state === "cancelling" ? 1 : 2; }
    return rows.slice().sort(function (a, b) {
      var d = rank(a) - rank(b);
      if (d) return d;
      var ka = rank(a) < 2 ? a.lane : a.position, kb = rank(b) < 2 ? b.lane : b.position;
      var pa = isNum(ka) ? ka : 1e9, pb = isNum(kb) ? kb : 1e9;
      if (pa !== pb) return pa - pb;
      return (a.id || 0) - (b.id || 0);
    });
  }

  // 원격 워커(M5b-2)의 표시 이름: 서버가 준 display_name, 없으면 `<worker>/<lane>`
  function workerName(w) {
    if (!w || !w.worker) return null;
    return w.display_name || (w.worker + "/" + w.lane);
  }

  /** 워커 상태 낱말. enum 값은 그대로 두고 표시만 바꾼다(CSS 클래스·정렬이 값을 쓴다). */
  /** 그 풀에서 막고 있는 이유를 사람 말로. cpu 로 막힌 레인이 있으면 **최댓값**을 쓴다 —
      창이 [85,70,70] 인데 「cpu 70%」라고 쓰면 거짓말이다. 이유를 모르면 null. */
  function holdWord(status, lang) {
    var workers = ((status || {}).server || {}).workers || [];
    var held = workers.filter(function (w) { return w && w.state === "held"; });
    if (!held.length) return null;
    var busy = [];
    held.forEach(function (w) {
      var v = w.hold_code === "cpu_busy" && w.hold_detail ? w.hold_detail.cpu_busy : null;
      if (isNum(v)) busy.push(v);
    });
    if (busy.length) return T(lang, "hold.cpu_busy", { cpu: Math.round(Math.max.apply(null, busy)) });
    var code = null;
    held.forEach(function (w) { if (!code && w.hold_code) code = w.hold_code; });
    return code && I18N.has("hold." + code) ? T(lang, "hold." + code) : null;
  }

  function workerState(state, lang) {
    if (!state) return DASH;
    var key = "state." + state;
    return I18N.has(key) ? T(lang, key) : state;
  }

  /** 서버가 코드로 말한 요약(결정 37)을 그 언어의 문장으로. 코드가 없으면 저장된 문장 그대로 —
      잡이 `::rcm::summary::` 로 찍은 것은 팀이 쓴 문장이라 번역하지 않는다. */
  function outcomeText(job, lang) {
    var code = job && job.summary_code;
    if (!code) return (job && job.summary) || "";
    var key = "outcome." + code;
    if (!I18N.has(key)) return (job && job.summary) || "";
    try { return T(lang, key, job.summary_args || {}); }
    catch (e) { return (job && job.summary) || ""; }
  }

  function workerPills(server, lang) {
    server = server || {};
    var all = Array.isArray(server.workers) ? server.workers : [];
    var workers = all.filter(function (w) { return !w.worker; });   // 로컬 레인은 오늘 그대로
    var remote = all.filter(function (w) { return !!w.worker; });   // 원격은 이름 필로 뒤에
    var lanes = isNum(server.lanes) ? server.lanes : workers.length;
    var pills = [];
    if (lanes === 1 && workers.length === 1) {
      var w = workers[0];
      pills.push({ text: T(lang, "worker.state", { state: workerState(w.state, lang) }) + (isNum(w.job_id) ? " #" + w.job_id : ""), cls: w.state || "", jobId: isNum(w.job_id) ? w.job_id : null, lane: w.lane });
    } else {
      workers.forEach(function (w) {
        if (w.state === "busy" && isNum(w.job_id)) pills.push({ text: "#" + w.job_id, cls: "busy", jobId: w.job_id, lane: w.lane });
        else pills.push({ text: T(lang, "worker.lane_state", { lane: w.lane, state: workerState(w.state, lang) }), cls: w.state || "", jobId: null, lane: w.lane });
      });
    }
    remote.forEach(function (w) {
      var name = workerName(w);
      var busy = w.state === "busy" && isNum(w.job_id);
      var rest = " " + workerState(w.state, lang) + (busy ? " #" + w.job_id : "");
      // `name` · `rest` 는 그리는 층이 이름만 말줄임하게 나눠 둔 것이다 — `text` 가 그 둘을 이은 전문
      pills.push({ text: name + rest, name: name, rest: rest, cls: w.state || "", jobId: busy ? w.job_id : null, lane: w.lane, worker: w.worker });
    });
    if (server.paused) pills.push({ text: T(lang, "worker.paused"), cls: "paused", jobId: null, lane: null });
    return pills;
  }
  // ── 식별자의 가운데 말줄임 (Codex 가독성 검토 6번) ──
  // 공통 접두사가 긴 이름(`build-farm-mac-studio-…-07`)은 **끝**이 서로를 가른다 — 끝 말줄임은 그 끝을
  // 지워 모든 행을 똑같아 보이게 했다. CSS 만으로는 가운데 말줄임이 안 되므로 이름을 앞 · 뒤 둘로
  // 나눠 그린다: 앞(`.mx-h`)은 줄고 뒤(`.mx-t`)는 그대로다. 나누는 규칙은 폭(한글 · 전각은 2)으로 —
  // 20 이하면 나누지 않고, 뒤는 구분자 바로 뒤에서 시작하는 가장 긴 6~16 폭 토막, 그런 자리가
  // 없으면 마지막 10 폭이다. 앞 + 뒤 = 원문(복사 · 선택이 그대로다).
  var MID_MIN = 20, MID_TAIL_MIN = 6, MID_TAIL_MAX = 16, MID_TAIL_FALLBACK = 10;
  var MID_SEP = /[-_:\/.@\s·]/;
  function charWidth(ch) { return ch.codePointAt(0) >= 0x1100 ? 2 : 1; }
  function textWidth(text) {
    var w = 0;
    Array.from(String(text == null ? "" : text)).forEach(function (ch) { w += charWidth(ch); });
    return w;
  }
  function midSplit(text) {
    var s = text == null ? "" : String(text);
    var chars = Array.from(s);
    var widths = chars.map(charWidth);
    var total = widths.reduce(function (a, b) { return a + b; }, 0);
    if (total <= MID_MIN) return [s, ""];
    var tail = 0, at = -1, i;
    for (i = chars.length - 1; i >= 1; i--) {
      tail += widths[i];
      if (tail > MID_TAIL_MAX) break;
      if (tail >= MID_TAIL_MIN && MID_SEP.test(chars[i - 1])) at = i;
    }
    if (at < 0) {
      tail = 0; at = chars.length;
      while (at > 1 && tail + widths[at - 1] <= MID_TAIL_FALLBACK) { at--; tail += widths[at]; }
    }
    return [chars.slice(0, at).join(""), chars.slice(at).join("")];
  }
  /** 이름 하나를 그린다 — 짧으면 글 그대로, 길면 `.mx` 안의 앞 · 뒤 두 토막(사이에 공백 없음). */
  function midHtml(text) {
    var parts = midSplit(text);
    if (!parts[1]) return esc(parts[0]);
    return '<span class="mx"><span class="mx-h">' + esc(parts[0]) + '</span><span class="mx-t">' + esc(parts[1]) + "</span></span>";
  }

  /**
   * 워커 띠에서 화면 밖에 있는 필(Codex 가독성 검토 5번). `items` 는 필마다 `{left, right, warn, label}`
   * (화면 좌표), `left` · `right` 는 띠가 보여 주는 구간. 조금이라도 잘린 필은 숨은 것으로 센다.
   * 숨은 필 중 끊김 · 보류(`warn`)가 있으면 표지가 경고색이다 — 「왜 안 움직이나」의 근거가 화면
   * 밖에 있으면 안 된다.
   */
  function bandMore(items, left, right) {
    var out = { n: 0, warn: false, labels: [] };
    if (!Array.isArray(items)) return out;
    items.forEach(function (it) {
      if (!it || !isNum(it.left) || !isNum(it.right)) return;
      if (it.left >= left - 1 && it.right <= right + 1) return;
      out.n++;
      if (it.warn) out.warn = true;
      out.labels.push(String(it.label == null ? "" : it.label));
    });
    return out;
  }

  /**
   * 원격 워커가 끊긴 띠(Codex 가독성 검토 7번) — 요약 한 문장. 이름 목록은 본문에 두지 않는다:
   * 긴 이름 둘이면 띠가 폰 첫 화면을 다섯 줄 먹었고 「끊겼다」보다 식별자가 먼저 읽혔다. 한 대이고
   * 이름이 짧을 때만 본문에 쓴다. `list` 는 펼침이 보여 줄 이름들(줄마다 하나).
   */
  var UNREACHABLE_INLINE = 20;
  function unreachableNote(names, lang) {
    var list = (Array.isArray(names) ? names : []).filter(function (n) { return n != null && n !== ""; }).map(String);
    var inline = list.length === 1 && textWidth(list[0]) <= UNREACHABLE_INLINE;
    return {
      text: inline ? T(lang, "header.workers_unreachable_one", { name: list[0] }) : T(lang, "header.workers_unreachable_many", { n: list.length }),
      list: list.join("\n"),
      inline: inline
    };
  }

  /** 필이 머리줄 아래 제 줄을 통째로 써야 하나 — 워커 필(정지 필 제외)이 넷을 넘으면. */
  var WORKERS_CROWDED = 4;
  function workersCrowded(pills) {
    var n = (Array.isArray(pills) ? pills : []).filter(function (p) { return p && p.cls !== "paused"; }).length;
    return n > WORKERS_CROWDED;
  }

  // ── 머신 배치 (M5n §7.3 · §8.3) ──
  // 서버가 보낸 이름(머신 · 프리셋 · 도구 · 프로브 값)은 두 언어 모두 그대로다. 사유 낱말만 카탈로그에서.

  /** `12.5` → `12.5 GB`. 숫자가 아니면 `—`. */
  function gbText(v) { return isNum(v) ? v + " GB" : DASH; }
  //: 시운전을 하지 않는 까닭 낱말(서버 `core/trial.UNTRIALABLE_WORDS` 와 `no_base`) — 모르는 낱말은 그대로
  var TRIAL_WHY = ["tree_only", "irreversible", "local_only", "artifacts", "keep", "retry", "sample",
    "check_target", "release_role", "no_base"];
  function trialWhy(why, lang) {
    if (typeof why !== "string" || !why) return DASH;
    return TRIAL_WHY.indexOf(why) >= 0 ? T(lang, "place.why." + why) : why;
  }
  /** 판정 하나의 짧은 사유(가정 C3). 모르는 코드는 코드 그대로 — 새 서버 + 옛 화면에서 빈칸보다 낫다. */
  function placementReason(state, code, detail, lang) {
    var d = detail && typeof detail === "object" ? detail : {};
    var tools = Array.isArray(d.tools) && d.tools.length ? d.tools.join(", ") : DASH;
    var check = typeof d.check === "string" && d.check ? d.check : DASH;
    if (state === "down" || code === "worker_down") return T(lang, "place.down");
    // M7 PR3 — 증명할 수 없어 오늘처럼 받는 머신은 그 까닭을 함께 말한다
    if (state === "eligible" || code === "ok") {
      return d.unproven ? T(lang, "place.unproven", { reason: trialWhy(d.unproven, lang) })
        : T(lang, "place.eligible");
    }
    switch (code) {
      case "tool_missing": return T(lang, "place.tool_missing", { tool: tools });
      case "workspace_tool": return T(lang, "place.workspace_tool", { tool: tools });
      case "check_failed": return T(lang, "place.check_failed", { preset: check }) + (isNum(d.job_id) ? " #" + d.job_id : "");
      case "check_running": return T(lang, "place.check_running", { preset: check });
      // 판정 없이 끝나 스스로 다시 안 걸리는 점검(`detail.recheck`) — 사람이 다시 건다
      case "check_needed": return d.recheck === true
        ? T(lang, "place.check_recheck", { preset: check }) + (isNum(d.job_id) ? " #" + d.job_id : "")
        : T(lang, "place.check_needed", { preset: check });
      case "report_missing": return T(lang, "place.report_missing");
      case "report_stale": return T(lang, "place.report_stale");
      case "fingerprint_unknown": return T(lang, "place.fingerprint_unknown");
      // 분배 전용 서버(`lanes = 0`)의 `@local` — 갈 곳 잃은 잡의 이유(M5t-a 결정 243)
      case "no_local_lanes": return T(lang, "place.no_local_lanes");
      // M7 — 돌 수 있나의 새 줄 여덟(결정 520~523). 숫자는 서버가 낸 그대로, 단위만 붙인다
      case "os_mismatch": return T(lang, "place.os_mismatch", {
        need: Array.isArray(d.need) && d.need.length ? d.need.join(", ") : DASH, os: d.have == null ? DASH : String(d.have) });
      case "script_missing": return T(lang, "place.script_missing", {
        names: Array.isArray(d.names) && d.names.length ? d.names.join(", ") : DASH });
      case "repo_not_on_machine": return T(lang, "place.repo_not_on_machine", { repo: d.repo == null ? DASH : String(d.repo) });
      case "needs_secrets": return T(lang, "place.needs_secrets");
      // M7 PR7 — 저장소 스위치가 꺼져 이 저장소의 코드를 그 머신에 보내지 않는다
      case "repo_not_shared": return T(lang, "place.repo_not_shared", { repo: d.repo == null ? DASH : String(d.repo) });
      case "disk_short": return T(lang, "place.disk_short", { free: gbText(d.free_gb), need: gbText(d.need_gb) });
      case "memory_short": return d.exceeds_total === true
        ? T(lang, "place.memory_exceeds", { need: gbText(d.need_gb) })
        : T(lang, "place.memory_short", { free: gbText(d.free_gb), need: gbText(d.need_gb) });
      case "gpu_busy": return d.note === "no_gpu" || d.util == null
        ? T(lang, "place.no_gpu")
        : T(lang, "place.gpu_busy", { pct: d.util + "%", max: d.max == null ? DASH : d.max });
      case "facts_missing": return T(lang, "place.facts_missing", {
        names: Array.isArray(d.facts) && d.facts.length ? d.facts.join(", ") : DASH });
      // M7 PR3 — 시운전. 횟수는 서버가 보낸 그대로이고 모르면 `—`(0 으로 그리지 않는다)
      case "trial_needed": return T(lang, "place.trial_needed", {
        done: isNum(d.equal) ? d.equal : DASH, total: isNum(d.need) ? d.need : DASH });
      case "trial_unavailable": return T(lang, "place.trial_unavailable", { reason: trialWhy(d.why, lang) });
      default: return code || state || DASH;
    }
  }
  /** `<이름>: <짧은 사유>`. 이름은 `display_name`, 없으면 워커 id(가정 C5). */
  function placementNoteText(note, lang) {
    note = note || {};
    var name = note.display_name || note.worker || DASH;
    return name + ": " + placementReason(note.state, note.code, note.detail, lang);
  }
  function placementList(row) { return row && Array.isArray(row.placement_detail) ? row.placement_detail : []; }
  /** 이유 줄에 싣는 메모 — eligible 이 **아닌** 것만(가정 C5). */
  function placementNotes(row, lang) {
    return placementList(row).filter(function (n) { return n && n.state !== "eligible"; })
      .map(function (n) { return placementNoteText(n, lang); });
  }
  /** 펼친 행 — 머신마다 한 줄, 서버 차례 그대로(eligible 포함). 없으면 []. */
  function placementDetailLines(row, lang) {
    return placementList(row).map(function (n) { return placementNoteText(n, lang); });
  }
  //: 펼친 배치 블록이 처음 보이는 머신 수(Codex 가독성 검토 2번). 나머지는 「나머지 N대 보기」 뒤에.
  var PLACE_SHOWN = 5;
  var PLACE_GROUPS = ["tool_missing", "workspace_tool", "check_failed", "check_running", "check_needed",
    "check_recheck", "report_missing", "report_stale", "fingerprint_unknown",
    "os_mismatch", "script_missing", "repo_not_on_machine", "needs_secrets", "disk_short", "memory_short",
    "gpu_busy", "facts_missing", "trial_needed", "trial_unavailable", "repo_not_shared"];
  /** 판정 하나의 묶음 열쇠 — 짧은 사유(`placementReason`)와 같은 갈래로 나눈다. */
  function placementGroupKey(n) {
    if (n.state === "down" || n.code === "worker_down") return "down";
    if (n.state === "eligible" || n.code === "ok") return "eligible";
    if (n.code === "check_needed" && n.detail && n.detail.recheck === true) return "check_recheck";
    return PLACE_GROUPS.indexOf(n.code) >= 0 ? n.code : "other:" + (n.code || n.state || DASH);
  }
  /**
   * 펼친 배치 블록의 모형(검토 2번). 머신이 많으면 30줄이 큐를 삼킨다 — 판정별 집계를 먼저
   * (`도구 없음 12대 · 점검 실패 9대 · 꺼짐 3대`, 많은 것부터 · 가능은 맨 끝), 그 아래 문제 머신을
   * 서버 차례로 `PLACE_SHOWN` 개, 가능한 머신은 그 뒤. `all` 이면 전부.
   * 머신이 `PLACE_SHOWN` 이하면 줄이 곧 집계라 집계를 비운다.
   */
  function placementDetailModel(row, lang, all) {
    var list = placementList(row).filter(function (n) { return n && typeof n === "object"; });
    var empty = { summary: "", lines: [], hidden: 0, total: 0 };
    if (!list.length) return empty;
    var items = list.map(function (n) {
      return { cls: n.state || "", text: placementNoteText(n, lang), key: placementGroupKey(n) };
    });
    var ordered = items.filter(function (it) { return it.key !== "eligible"; })
      .concat(items.filter(function (it) { return it.key === "eligible"; }));
    var total = ordered.length;
    var summary = "";
    if (total > PLACE_SHOWN) {
      var counts = {}, order = [];
      items.forEach(function (it) {
        if (!counts[it.key]) { counts[it.key] = 0; order.push(it.key); }
        counts[it.key]++;
      });
      var keys = order.filter(function (k) { return k !== "eligible"; });
      keys.sort(function (a, b) { return counts[b] - counts[a] || order.indexOf(a) - order.indexOf(b); });
      if (counts.eligible) keys.push("eligible");
      summary = keys.map(function (k) {
        return k.indexOf("other:") === 0
          ? T(lang, "place.n.other", { n: counts[k], code: k.slice(6) })
          : T(lang, "place.n." + k, { n: counts[k] });
      }).join(" · ");
    }
    var shown = all ? ordered : ordered.slice(0, PLACE_SHOWN);
    return {
      summary: summary,
      lines: shown.map(function (it) { return { cls: it.cls, text: it.text }; }),
      hidden: total - shown.length,
      total: total
    };
  }
  /** `어느 머신이든` · `<w> 지정` · "" (pool 이거나 옛 서버의 행). */
  function placementLabel(row, lang) {
    if (!row) return "";
    if (row.placement === "capable") return T(lang, "placement.any");
    if (typeof row.target_worker === "string" && row.target_worker) return T(lang, "placement.on", { name: row.target_worker });
    return "";
  }

  // ── M7 PR5 — 어디로 보내나(docs/m7-workplan.md §4.5) ──
  // 서버는 코드와 숫자만 보내고 글은 여기서 짓는다(결정 37). 모르는 수(`null`)는 「—」이고 0 이 아니다.
  // 옛 서버의 문서(`routing_choice` · `trial_of` · `/api/routing` 이 없다)는 오늘과 같은 화면이다(PK89).
  /** 예상 초 → `~8m` · `8분`. `core/render_text._approx` 와 같은 눈금이다. 모르면 `—`. */
  function approxDuration(seconds, lang) {
    if (!isNum(seconds)) return DASH;
    var s = Math.max(0, Math.round(seconds));
    var ko = lang === "ko";
    if (s < 60) return ko ? s + "초" : "~" + s + "s";
    var m = Math.round(s / 60);
    if (m < 60) return ko ? m + "분" : "~" + m + "m";
    var h = Math.floor(m / 60), mm = m % 60;
    return ko ? h + "시간 " + mm + "분" : "~" + h + "h " + pad2(mm) + "m";
  }
  function routingOptions(choice) {
    return choice && typeof choice === "object" && Array.isArray(choice.options)
      ? choice.options.filter(function (o) { return o && typeof o === "object"; }) : [];
  }
  /** 대기 행의 `routing_choice` → 한 줄. 말할 것이 없으면 null(`first-free` 는 「적용 안 함」이라 말한다). */
  function routingChoiceText(choice, lang) {
    if (!choice || typeof choice !== "object" || Array.isArray(choice)) return null;
    var code = choice.code, machine = choice.machine, options = routingOptions(choice);
    if ((code === "would_yield" || code === "yielded") && typeof machine === "string" && machine) {
      var target = null;
      options.forEach(function (o) { if (!target && o.machine === machine) target = o; });
      var rest = options.filter(function (o) { return o !== target && typeof o.machine === "string" && isNum(o.finish_in_seconds); })
        .map(function (o) { return T(lang, "routing.rest_item", { name: o.machine, dur: approxDuration(o.finish_in_seconds, lang) }); });
      return T(lang, code === "yielded" ? "routing.yielded" : "routing.would", {
        machine: machine, first: target ? approxDuration(target.finish_in_seconds, lang) : DASH, rest: rest.join(", ") });
    }
    if (code === "no_history") {
      var lacking = options.filter(function (o) { return typeof o.machine === "string" && o.source != null && o.source !== "measured"; })
        .map(function (o) { return o.machine; });
      var names = lacking.length ? lacking.join(", ") : (typeof machine === "string" && machine ? machine : DASH);
      return T(lang, "routing.no_history", { names: names });
    }
    return null;
  }
  function routingCpuText(o, lang) {
    var pct = isNum(o.cpu_pct) ? Math.round(o.cpu_pct) + "%" : null;
    if (o.cpu === "ok") return pct || "ok";
    if (o.cpu === "busy") return T(lang, "routing.cpu_busy", { pct: pct || DASH });
    return DASH;
  }
  /** 대기 행의 이유 줄 `line` 과 펼친 곳의 컴퓨터마다 한 줄 `lines`. 대기 행이 아니면 둘 다 비었다. */
  function routingChoiceModel(row, lang) {
    var out = { line: null, lines: [] };
    if (!row || typeof row !== "object" || (row.state !== "queued" && row.state !== "uploading")) return out;
    out.line = routingChoiceText(row.routing_choice, lang);
    if (out.line === null) return out;
    routingOptions(row.routing_choice).forEach(function (o) {
      if (typeof o.machine !== "string" || !o.machine) return;
      out.lines.push(T(lang, "routing.opt", {
        name: o.machine, dur: approxDuration(o.finish_in_seconds, lang),
        source: typeof o.source === "string" && o.source ? o.source : DASH, cpu: routingCpuText(o, lang) }));
    });
    return out;
  }
  function routingReasonHtml(row, lang) {
    var line = routingChoiceModel(row, lang).line;
    if (line === null) return "";
    return '<div class="sub routing-why" data-routing-why data-cut="rwhy" title="' + esc(line) + '">' + esc(line) + "</div>";
  }
  /** 시운전 잡의 기준 잡 번호. 양의 정수만 — 문자열 · 0 · 소수는 꼬리표를 만들지 않는다. */
  function trialBase(row) {
    var n = row && typeof row === "object" ? row.trial_of : null;
    return typeof n === "number" && isFinite(n) && n > 0 && Math.floor(n) === n ? n : null;
  }
  function trialTag(row, lang) {
    var base = trialBase(row);
    return base === null ? null : T(lang, "routing.trial_tag", { id: base });
  }
  /** 꼬리표. 큐 행에서는 번호가 보통의 잡 손잡이(`data-goto`)이고, 눌러 앉는 최근 행에서는 글자뿐이다(`plain`). */
  function trialTagHtml(row, lang, plain) {
    var text = trialTag(row, lang);
    if (text === null) return "";
    var base = trialBase(row), token = "#" + base, at = text.indexOf(token);
    var inner = plain || at < 0 ? esc(text)
      : esc(text.slice(0, at)) + '<button type="button" class="jlink" data-goto="' + base + '">' + token + "</button>" + esc(text.slice(at + token.length));
    return '<span class="chip trial-tag" data-trial-tag title="' + esc(text) + '">' + inner + "</span>";
  }
  //: 서버가 스스로 켜는 문턱(`core/routing.AUTO_ON_DECIDED` · `AUTO_ON_MOVED`) — 기록 중 줄의 「n 중 m」 분모
  var ROUTING_NEED_DECIDED = 50;
  var ROUTING_NEED_MOVED = 20;
  var MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
  /** `12월 20일` · `Dec 20` — 표시 시간대의 날짜. 모르면 `—`. */
  function routingDate(iso, tzName, lang) {
    var t = parseIso(iso);
    if (t == null) return DASH;
    var p = partsIn(t, tzName), mi = MONTHS.indexOf(p.month);
    if (mi < 0) return DASH;
    return lang === "ko" ? (mi + 1) + "월 " + Number(p.day) + "일" : p.month + " " + Number(p.day);
  }
  function routingNum(v) { return isNum(v) ? String(Math.round(v)) : DASH; }
  /** 한 프리셋의 지금 줄. 같은 프리셋의 줄이 모드마다 따로 올 수 있어 까닭 · 사람이 적음 · 바뀐 때가 있는 쪽이 이긴다. */
  function routingCurrent(list) {
    var best = null, bestScore = -1;
    list.forEach(function (l) {
      var score = (typeof l.reason === "string" && l.reason ? 3 : 0) + (typeof l.override === "string" && l.override ? 3 : 0)
        + (typeof l.since === "string" && l.since ? 2 : 0) + (l.mode === "fastest" ? 1 : 0);
      if (score > bestScore) { best = l; bestScore = score; }
    });
    return best;
  }
  function routingLineText(l, lang, tzName) {
    var nums = l.numbers && typeof l.numbers === "object" ? l.numbers : l;
    var decided = routingNum(nums.decided), moved = routingNum(nums.moved);
    if (l.override === "fastest") return T(lang, "routing.mode_hand_fast");
    if (l.override === "first-free") return T(lang, "routing.mode_hand_free");
    var net = isNum(nums.net) ? approxDuration(Math.abs(nums.net), lang) : DASH;
    if (l.reason === "auto_on") return T(lang, "routing.mode_on", { date: routingDate(l.since, tzName, lang), decided: decided, moved: moved, net: net });
    if (l.reason === "auto_off") {
      var args = { date: routingDate(l.since, tzName, lang), decided: decided, net: net };
      return T(lang, isNum(nums.net) ? "routing.mode_off" : "routing.mode_off_unknown", args);
    }
    if (l.mode === "fastest") return T(lang, "routing.mode_fast");
    return T(lang, "routing.mode_recording", { decided: decided, decidedNeed: ROUTING_NEED_DECIDED, moved: moved, movedNeed: ROUTING_NEED_MOVED });
  }
  /**
   * `/api/routing` → 머신 절의 블록 모형 `{kind, lines:[{preset, text}], note}`. `absent`(옛 서버 · 못 읽음)는
   * 블록이 없다, `empty` 는 줄이 없다. 프리셋마다 한 줄이다.
   */
  function routingBlockModel(doc, lang, opts) {
    var tzName = opts && opts.tz;
    if (!doc || typeof doc !== "object" || !Array.isArray(doc.presets)) return { kind: "absent", lines: [], note: "" };
    var by = Object.create(null), order = [];
    doc.presets.forEach(function (l) {
      if (!l || typeof l !== "object" || typeof l.preset !== "string" || !l.preset) return;
      if (!by[l.preset]) { by[l.preset] = []; order.push(l.preset); }
      by[l.preset].push(l);
    });
    var lines = order.map(function (name) { return { preset: name, text: routingLineText(routingCurrent(by[name]), lang, tzName) }; });
    return {
      kind: lines.length ? "ok" : "empty", lines: lines, note: lines.length ? T(lang, "routing.note") : "",
      repos: repoShareRows(doc, lang, opts), admin: !!(opts && opts.admin)
    };
  }
  /**
   * M7 PR7 — 저장소마다 스위치 한 줄. `/api/routing` 의 `repos[]` 가 없으면(옛 서버) 줄이 없다. 숫자는 이 화면이 이미
   * 가진 문서에서 센다: 증명된 머신 = 그 저장소의 `any-capable` 프리셋이 제 풀 밖의 원격 머신에서 `eligible` ·
   * `ok` 이고 증명 없이 받는 게 아닌 것, 시운전 중 = 아직 `trial_needed` 인 머신.
   */
  function repoShareRows(doc, lang, opts) {
    if (!doc || !Array.isArray(doc.repos)) return [];
    var presets = opts && Array.isArray(opts.presets) ? opts.presets : [];
    var machines = opts && Array.isArray(opts.machines) ? opts.machines : [];
    return doc.repos.filter(function (r) { return r && typeof r === "object" && typeof r.name === "string" && r.name; }).map(function (r) {
      // 서버가 낸 자동 프리셋 이름만 센다 — 손으로 `any-capable` 을 적은 프리셋은 스위치가 막지 않는다
      var auto = Array.isArray(r.auto) ? r.auto : [];
      var mine = presets.filter(function (p) { return p && p.repo === r.name && auto.indexOf(p.name) >= 0; });
      var proven = 0, trial = 0;
      machines.forEach(function (m) {
        if (!m || m.kind === "local" || m.alive === false) return;
        var ok = false, need = false;
        mine.forEach(function (p) {
          var v = m.presets && typeof m.presets === "object" ? m.presets[p.name] : null;
          if (!v || m.pool === p.pool) return;
          var d = v.detail && typeof v.detail === "object" ? v.detail : {};
          if (v.state === "eligible" && v.code === "ok" && !d.unproven) ok = true;
          else if (v.code === "trial_needed") need = true;
        });
        if (ok) proven++; else if (need) trial++;
      });
      var on = r.share === true;
      var key = on ? "routing.share_on" : (proven > 0 ? "routing.share_off_proven" : "routing.share_off_none");
      return { repo: r.name, share: on, proven: proven, trial: trial, text: T(lang, key, { repo: r.name, proven: proven, trial: trial }) };
    });
  }
  function routingBlockHtml(m, lang) {
    if (!m || m.kind === "absent") return "";
    var h = '<div class="routing-block" data-routing-block><div class="routing-title">' + esc(T(lang, "routing.title")) + "</div>";
    var repos = Array.isArray(m.repos) ? m.repos : [];
    var reposHtml = repos.length ? '<ul class="routing-list routing-repos">' + repos.map(function (r) {
      return '<li class="routing-line" data-repo-share="' + esc(r.repo) + '" data-share="' + (r.share ? "on" : "off") + '"><span class="routing-text">' + esc(r.text) + "</span>"
        + (m.admin ? ' <button type="button" class="btn share-toggle" data-share-toggle="' + esc(r.repo) + '" aria-pressed="' + (r.share ? "true" : "false") + '">' + esc(T(lang, "routing.share_toggle")) + "</button>" : "")
        + "</li>";
    }).join("") + "</ul>" : "";
    if (m.kind === "empty") return h + '<div class="sub" data-routing-empty>' + esc(T(lang, "routing.empty")) + "</div>" + reposHtml + "</div>";
    h += '<ul class="routing-list">' + m.lines.map(function (l) {
      return '<li class="routing-line" data-routing-line="' + esc(l.preset) + '"><b class="routing-preset">' + esc(l.preset) + '</b> <span class="routing-text">' + esc(l.text) + "</span></li>";
    }).join("") + "</ul>" + reposHtml;
    return h + '<div class="sub routing-note" data-routing-note>' + esc(m.note) + "</div></div>";
  }
  /** 머신 줄의 시운전 진행 — 「시운전 4/10 · 마지막 차이 …」와 증명 없이 받는 프리셋. 줄이 없는 프리셋은 건너뛴다. */
  function trialGot(job, got, lang) {
    var g = got && typeof got === "object" ? got : {};
    var word = typeof g.state === "string" && g.state ? stateWord(g.state, lang) : DASH;
    if (typeof g.step === "string" && g.step) word = T(lang, "routing.got_step", { state: word, step: g.step });
    return (isNum(job) ? "#" + job : DASH) + " " + word;
  }
  function trialLast(last, lang) {
    if (!last || typeof last !== "object") return "";
    // 화살표는 카탈로그가 아니라 여기서 단다 — 카탈로그에는 장식 기호가 없다(C-41)
    if (last.result === "different") return T(lang, "routing.last_diff", { arrow: "→", before: trialGot(last.base, last.base_got, lang), after: trialGot(last.trial, last.trial_got, lang) });
    if (last.result === "void") return T(lang, "routing.last_void", { reason: typeof last.why === "string" && last.why ? last.why : DASH });
    return "";
  }
  function machineTrialLines(machine, lang) {
    var presets = machine && typeof machine === "object" && machine.presets && typeof machine.presets === "object" ? machine.presets : {};
    var out = [];
    Object.keys(presets).forEach(function (name) {
      var v = presets[name];
      if (!v || typeof v !== "object") return;
      var d = v.detail && typeof v.detail === "object" ? v.detail : {};
      if (v.code === "trial_needed") {
        var tail = trialLast(d.last, lang);
        out.push({ preset: name, text: T(lang, "place.trial_needed", { done: isNum(d.equal) ? d.equal : DASH, total: isNum(d.need) ? d.need : DASH }) + (tail ? " · " + tail : "") });
      } else if ((v.state === "eligible" || v.code === "ok") && typeof d.unproven === "string" && d.unproven) {
        out.push({ preset: name, text: T(lang, "place.unproven", { reason: trialWhy(d.unproven, lang) }) });
      }
    });
    return out;
  }

  /** 프로브 하나의 짧은 값(가정 C2): ok → 첫 버전 토큰(없으면 첫 낱말) · error → 값 그대로 · missing → 없음. */
  function probeShort(p, lang) {
    if (!p || typeof p !== "object") return DASH;
    var v = typeof p.value === "string" ? p.value : null;
    if (p.state === "missing") return T(lang, "probe.missing");
    if (p.state === "ok") {
      if (!v) return DASH;
      var m = /\d+(\.\d+)+/.exec(v);
      return m ? m[0] : (v.trim().split(/\s+/)[0] || DASH);
    }
    if (p.state === "error") return v || p.state;
    return v || p.state || DASH;
  }
  /** 코디네이터와 맞는가(M8 §4.4)의 태그 낱말 — `same`·`differs`·`uncompared` 만 그린다. */
  var MATCH_WORDS = { same: "probe.match", differs: "probe.mismatch", uncompared: "probe.uncompared" };
  /**
   * 프로브 하나의 「코디네이터와 맞는가」 태그 `{kind, text, title}`, 없으면 null. `same` 만 「일치」다.
   * `differs` 의 제목은 이 컴퓨터의 값과 코디네이터의 값(`expected`) 둘이고, `uncompared` 의 제목은 까닭이다
   * (이 컴퓨터가 못 쟀나 · 코디네이터에 값이 없나). 이 컴퓨터에 없으면(`missing`) 지금 있는 「없음」 만
   * 남기고 태그는 없다. `not_needed` · 모르는 낱말 · 키가 없는 문서(옛 서버)도 태그가 없다.
   */
  function probeTag(p, lang, expected) {
    if (!p || typeof p !== "object") return null;
    var kind = p.coordinator_match;
    if (typeof kind !== "string" || !Object.prototype.hasOwnProperty.call(MATCH_WORDS, kind)) return null;
    if (kind === "uncompared" && p.state === "missing") return null;
    var title = "";
    if (kind === "differs") {
      title = T(lang, "probe.mismatch_title", {
        value: typeof p.value === "string" && p.value ? p.value : DASH,
        expected: typeof expected === "string" && expected ? expected : DASH
      });
    } else if (kind === "uncompared") {
      // 이 컴퓨터가 이번에 못 쟀다: 오류 · 시한 초과 · 빈 출력 · 이어 쓴 `ok`(서버가 `stale` 을 단다).
      // 그렇지 않으면 메인에 값이 없다(레인이 없거나 메인의 프로브가 이어 쓴 값이다)
      var here = p.state !== "ok" || p.stale === true || typeof p.value !== "string" || p.value === "";
      title = T(lang, here ? "probe.uncompared_here" : "probe.uncompared_none");
    }
    return { kind: kind, text: T(lang, MATCH_WORDS[kind]), title: title };
  }
  /** 지문의 프로브마다 `{name, short, tag}` — 서버 차례 그대로. `expected` 는 이름 → 코디네이터의 값. */
  function probeParts(fp, lang, expected) {
    var probes = fp && fp.probes && typeof fp.probes === "object" ? fp.probes : null;
    if (!probes) return [];
    return Object.keys(probes).map(function (k) {
      return { name: k, short: probeShort(probes[k], lang), tag: probeTag(probes[k], lang, expected ? expected[k] : null) };
    });
  }
  /** 지문 요약 — 프로브마다 `<이름> <값>`(태그가 있으면 ` (<태그>)`)을 ` · ` 로, 서버 차례 그대로. 없으면 —. */
  function probeSummary(fp, lang, expected) {
    var parts = probeParts(fp, lang, expected);
    if (!parts.length) return DASH;
    return parts.map(function (x) { return x.name + " " + x.short + (x.tag ? " (" + x.tag.text + ")" : ""); }).join(" · ");
  }
  function machineChecks(m) { return m && Array.isArray(m.checks) ? m.checks : []; }
  /**
   * `환경 바뀜` 칩 — 지문이 `nowMs` 기준 24시간 안에 바뀐 머신만. 점검이 실패했으면 red.
   * `lines` 는 바뀐 프로브를 이름 순으로 `<이름>: <앞> → <뒤>`. 칩이 없으면 null.
   * 서버는 모든 프로브에 `previous` 키를 싣는다(앞 지문이 없거나 같으면 null) — 그래서 「키가
   * 있다」가 아니라 「앞 값이 있고 지금 값과 다르다」를 바뀐 것으로 센다.
   */
  function envChangedChip(machine, nowMs, lang) {
    var fp = machine && machine.fingerprint;
    var at = parseIso(fp && fp.changed_at);
    if (at == null || !isNum(nowMs)) return null;
    if (nowMs - at > ENV_CHANGED_WINDOW_MS) return null;
    var probes = fp.probes && typeof fp.probes === "object" ? fp.probes : {};
    var missing = T(lang, "probe.missing");
    var word = function (v) { return v == null || v === "" ? missing : String(v); };
    var lines = Object.keys(probes).filter(function (k) {
      var p = probes[k];
      return p && typeof p === "object" && p.previous != null && p.previous !== p.value;
    }).sort().map(function (k) { return k + ": " + word(probes[k].previous) + " → " + word(probes[k].value); });
    var red = machineChecks(machine).some(function (c) { return c && (c.state === "failed" || (c.state === "needed" && c.recheck_needed === true)); });
    return { text: T(lang, "machine.env_changed"), red: red, lines: lines };
  }
  /** 점검 하나 — `sim-check 실패 #3620` · `sim-check 통과` · `sim-check 점검 중 #3651` · `sim-check 점검 필요`. */
  function checkText(c, lang) {
    var name = (c && c.preset) || DASH;
    var id = c && isNum(c.job_id) ? " #" + c.job_id : "";
    switch (c && c.state) {
      case "failed": return T(lang, "place.check_failed", { preset: name }) + id;
      case "passed": return T(lang, "machine.check_passed", { preset: name });
      case "running": return T(lang, "place.check_running", { preset: name }) + id;
      case "needed": return c.recheck_needed === true
        ? T(lang, "place.check_recheck", { preset: name }) + id
        : T(lang, "place.check_needed", { preset: name });
      default: return name + " " + ((c && c.state) || DASH);
    }
  }
  /** 점검 하나의 갈래 — 첫 줄에 올릴 차례(실패 > 다시 점검 필요 > 점검 중 > 점검 필요 > 통과). */
  function checkKind(c) {
    var st = c && c.state;
    if (st === "failed") return "failed";
    if (st === "needed" && c.recheck_needed === true) return "recheck";
    if (st === "running" || st === "needed" || st === "passed") return st;
    return null;
  }
  var CHECK_RANK = { failed: 0, recheck: 1, running: 2, needed: 3, passed: 4 };
  /**
   * 점검 칸을 결론 · 대상 · 진단으로(Codex 가독성 검토 9번). 첫 줄은 가장 급한 점검 하나 —
   * `실패 · sim-check · #3620`, 잡 번호는 실패 · 다시 점검 · 점검 중에만(통과한 잡을 열 일은 드물다).
   * 나머지 점검은 같은 차례로 `checkText` 를 ` · ` 로 이은 진단이다. 점검이 없으면 머리는 null.
   */
  function checkSummary(checks, lang) {
    var list = checks.map(function (c, i) {
      var kind = checkKind(c);
      return { c: c, i: i, kind: kind, rank: kind ? CHECK_RANK[kind] : 5 };
    }).sort(function (a, b) { return a.rank - b.rank || a.i - b.i; });
    if (!list.length) return { head: null, rest: "" };
    var top = list[0];
    var c = top.c || {};
    var word = top.kind ? T(lang, "machine.check_word." + top.kind) : String(c.state || DASH);
    var preset = c.preset || DASH;
    var withId = top.kind === "failed" || top.kind === "recheck" || top.kind === "running";
    var jobId = withId && isNum(c.job_id) ? c.job_id : null;
    return {
      head: { text: word + " · " + preset + (jobId !== null ? " · #" + jobId : ""), word: word, preset: preset, jobId: jobId, cls: top.kind || "" },
      rest: list.slice(1).map(function (x) { return checkText(x.c, lang); }).join(" · ")
    };
  }
  /**
   * 머신 표의 행들(§8.3) — 서버 차례 그대로. `admin` 이고 점검이 있는 머신에만 다시 점검.
   * 망가진 문서는 [] — 화면은 던지지 않는다. 모르는 숫자는 —.
   */
  function machineRows(doc, admin, lang) {
    var list = doc && Array.isArray(doc.machines) ? doc.machines : [];
    // 코디네이터 자신(`@local`)의 프로브 값 — `불일치` 태그의 제목에 「메인 <값>」 으로 들어간다
    var expected = {};
    list.forEach(function (m) {
      var probes = m && m.kind === "local" && m.fingerprint && m.fingerprint.probes;
      if (!probes || typeof probes !== "object") return;
      Object.keys(probes).forEach(function (k) {
        if (probes[k] && probes[k].state === "ok" && probes[k].stale !== true && typeof probes[k].value === "string") expected[k] = probes[k].value;
      });
    });
    return list.filter(function (m) { return m && typeof m === "object"; }).map(function (m) {
      var presets = m.presets && typeof m.presets === "object" ? m.presets : {};
      var names = Object.keys(presets);
      var ok = names.filter(function (k) { return presets[k] && presets[k].state === "eligible"; }).length;
      var checks = machineChecks(m);
      var sum = checkSummary(checks, lang);
      // 레인 0 인 로컬 머신(분배 전용 서버)은 꺼진 것이 아니라 잡을 돌리지 않는 머신이다. 재지
      // 않으므로 판정 수도 비운다(M5t-a §3 C10)
      var noJobs = m.kind === "local" && m.lanes === 0;
      return {
        id: m.id,
        name: m.display_name || m.id || DASH,
        alive: noJobs ? null : m.alive === true ? true : m.alive === false ? false : null,
        noJobs: noJobs,
        host: m.host_label || DASH,
        fingerprint: probeSummary(m.fingerprint, lang, expected),
        fingerprintParts: probeParts(m.fingerprint, lang, expected),
        presets: names.length && !noJobs ? T(lang, "machine.presets", { n: ok, total: names.length }) : DASH,
        checks: checks.length ? checks.map(function (c) { return checkText(c, lang); }).join(" · ") : DASH,
        checkHead: sum.head,
        checkRest: sum.rest,
        // 레인 없는 `@local` 을 다시 점검하면 409 「no local lanes」다 — 버튼을 그리지 않는다
        recheck: admin === true && checks.length > 0 && !noJobs
      };
    });
  }
  /**
   * 머신 절의 줄을 컴퓨터(`host_key`)별로 붙인다(M15 §4.7) — `machineRows` 의 출력은 그대로 두고
   * 그리는 쪽에서만 쓴다. 줄의 열쇠는 `machines` 에서 `id` 가 같은 항목의 `host_key` 다(`machineRows` 가
   * 객체 아닌 항목을 걸러 내므로 배열 위치가 아니라 id 로 찾는다). 열쇠가 없거나 문자열이 아니거나
   * 빈 문자열이면 그 줄은 혼자 한 컴퓨터다. 차례는 묶음이 처음 나온 차례, 묶음 안은 입력 차례.
   * 둘째 줄부터 `sameComputer` 가 참이다. 입력은 고치지 않는다. 망가진 입력도 던지지 않는다.
   * → {rows, computers, workers}
   */
  function groupMachineRows(rows, machines) {
    var list = Array.isArray(rows) ? rows : [];
    var src = Array.isArray(machines) ? machines : [];
    // Map 으로 둔다 — 일반 객체에 `__proto__` 같은 열쇠를 넣으면 own 속성이 아니라 프로토타입이 바뀐다
    var keyOf = new Map();
    src.forEach(function (m) {
      if (m && typeof m === "object" && typeof m.host_key === "string" && m.host_key && !keyOf.has(m.id)) keyOf.set(m.id, m.host_key);
    });
    var groups = [];
    var byKey = new Map();
    var nulls = 0;
    list.forEach(function (r) {
      var key = r && typeof r === "object" && keyOf.has(r.id) ? keyOf.get(r.id) : null;
      var copy = Object.assign({}, r);
      if (key === null) {
        nulls += 1;
        copy.sameComputer = false;
        groups.push([copy]);
      } else if (byKey.has(key)) {
        copy.sameComputer = true;
        byKey.get(key).push(copy);
      } else {
        copy.sameComputer = false;
        byKey.set(key, [copy]);
        groups.push(byKey.get(key));
      }
    });
    var computers = byKey.size + nulls;  // mutcheck: m15-web-machines-count-per-id
    return { rows: [].concat.apply([], groups), computers: computers, workers: list.length };
  }
  /**
   * 머신 절 머리 글. `grouped` 는 `groupMachineRows` 의 결과, 표 문서(`/api/machines`)가 아직 없거나
   * 못 받았으면 null — 컴퓨터 수는 문서의 `host_key` 에서만 나오므로 그때는 옛 「N machines」다(요약의
   * 줄 수를 「컴퓨터」라 하지 않는다). `count` 는 그리는 줄 수(없으면 요약 수), `failed` 는 점검 실패 머신 수.
   */
  function machinesDigest(grouped, count, failed, lang) {
    if (!count) return "";
    var head = grouped
      ? T(lang, "machines.computers", { n: grouped.computers }) + (grouped.workers > grouped.computers ? " · " + T(lang, "machines.workers", { n: grouped.workers }) : "")
      : T(lang, "machines.count", { n: count });
    return head + (failed ? " · " + T(lang, "machines.failed_count", { n: failed }) : "");
  }

  // {kind: "reload"|"restart", text} | null — DOM 은 kind 로 띠 색을 고르고, 공개 headerNote 는 §2 대로 문자열만 준다.
  // 버전·스키마 변화가 재시작보다 우선. uptime 이 어느 쪽이든 null 이면 재시작을 주장하지 않는다. prev 없으면(첫 조회) null.
  function headerNoteKind(status, nowMs, prev, lang) {
    if (!status || !prev || typeof prev !== "object") return null;
    if (status.schema_version !== prev.schema_version || (status.server && prev.server && status.server.version !== prev.server.version)) {
      return { kind: "reload", text: T(lang, "note.stale_ui") };
    }
    if (status.server && prev.server && isNum(status.server.uptime_seconds) && isNum(prev.server.uptime_seconds) && status.server.uptime_seconds < prev.server.uptime_seconds) {
      var startMs = parseIso(status.generated_at);
      var tz = status.display_timezone || undefined;
      var at = startMs != null ? fmtClock(new Date(startMs - status.server.uptime_seconds * 1000).toISOString(), tz, nowMs) : DASH;
      return { kind: "restart", text: T(lang, "note.restarted", { clock: at }) };
    }
    return null;
  }
  function headerNote(status, nowMs, prev, lang) {
    var note = headerNoteKind(status, nowMs, prev, lang);
    return note ? note.text : null;
  }

  // ── 진행 (항목 12) · 최근 (항목 14) ──
  function failedStepCount(prog) {
    return Array.isArray(prog && prog.steps) ? prog.steps.filter(function (s) { return s.ok === false; }).length : 0;
  }
  /**
   * 현재 스텝 안의 세부 진행(`::rcm::progress::` · `progress.sub`). 서버가 검증해 보내지만 화면도
   * 분모를 다시 본다 — `total ≥ 1`, `0 ≤ done ≤ total` 이 아니면 **없는 것**이다(분모를 지어내지
   * 않는다). 없으면 null.
   */
  function subProgress(prog) {
    var s = prog && prog.sub;
    if (!s || typeof s !== "object") return null;
    if (!isNum(s.done) || !isNum(s.total) || s.total < 1 || s.done < 0 || s.done > s.total) return null;
    if (typeof s.unit !== "string" || !s.unit) return null;
    return s;
  }
  /** 머리줄 꼬리 「now: <unit> · <state>[ · <note>]」 — 마지막 progress 마커 그대로. 없으면 null. */
  function subNowText(prog, lang) {
    var s = subProgress(prog);
    if (!s) return null;
    var t = T(lang, "progress.sub_now", { unit: s.unit, state: String(s.state || "") });
    if (typeof s.note === "string" && s.note) t += " · " + s.note;
    return t;
  }
  function progressHead(prog, lang) {
    if (!prog || prog.phase === "materializing") return null;
    var steps = Array.isArray(prog.steps) ? prog.steps : [];
    var now = subNowText(prog, lang);
    if (!steps.length) {
      var none = T(lang, "progress.no_markers", { dur: fmtDuration(prog.job_seconds) });
      return now ? none + " · " + now : none;
    }
    var cur = isNum(prog.current_index) ? prog.current_index : prog.steps_done;
    var total = isNum(prog.steps_total) ? prog.steps_total : "?";
    var t = T(lang, "progress.step", { cur: cur, total: total, soFar: !!prog.steps_total_partial });
    if (prog.current_name) t += " · " + prog.current_name + " · " + fmtDuration(prog.current_seconds);
    t += " · " + T(lang, "progress.job", { dur: fmtDuration(prog.job_seconds) });
    var f = failedStepCount(prog);
    if (f) t += " · " + T(lang, "progress.steps_failed", { n: f });
    if (now) t += " · " + now;
    return t;
  }
  /** 도는 스텝(끝나지 않은 마지막 스텝). 없으면 null — 끝난 잡의 초는 올라가면 안 된다. */
  function runningStep(prog) {
    var steps = Array.isArray(prog && prog.steps) ? prog.steps : [];
    var last = steps.length ? steps[steps.length - 1] : null;
    return last && last.state === "running" ? last : null;
  }
  /**
   * 진행 머리줄을 HTML 로. **태그를 벗기면 `progressHead(prog, lang)` 와 글자가 같다**(§4.6-다).
   *
   * `live` 는 「이 잡은 아직 도는 중이다」는 뜻이다(DOM 층이 `state` 로 판단해 넘긴다). 그러면 잡
   * 초가 기준점에서 스스로 오른다. 스텝 초는 **도는 스텝이 있을 때만** — 마지막 스텝이 끝나고
   * 잡이 정리 중일 때 끝난 스텝의 초가 계속 오르면 거짓말이 된다.
   * 서버는 상태 문서를 만든 순간의 초를 보내므로, 그것만 그리면 폴링 간격만큼 숫자가 튄다.
   * 시계 차이를 모르면 DOM 층이 `live=false` 로 부른다 — 조용히 브라우저 시계로 넘어가지 않는다.
   */
  function progressHeadHtml(prog, lang, live) {
    if (!prog || prog.phase === "materializing") return null;
    var steps = Array.isArray(prog.steps) ? prog.steps : [];
    var cur = live ? runningStep(prog) : null;
    // 기준점이 있는 자리만 틱으로 감싼다. 없으면(옛 서버) 서버가 준 숫자를 그대로 둔다.
    var span = function (from, dur) {
      return from ? '<span data-tick="elapsed" data-from="' + esc(from) + '">' + esc(dur) + "</span>" : esc(dur);
    };
    // 「job 1m 2s」의 소요만 틱으로 — 라벨은 언어마다 앞뒤가 달라 자리표시자로 갈아 끼운다
    var JOB = "\u0000job\u0000";
    var jobSpan = function (key) {
      return esc(T(lang, key, { dur: JOB })).replace(JOB, span(live && prog.job_started_at, fmtDuration(prog.job_seconds)));
    };
    // 스텝 안의 세부 진행은 마커가 올 때만 바뀐다 — 틱 없이 글자 그대로
    var now = subNowText(prog, lang);
    var nowHtml = now ? '<span class="sub-now">' + esc(now) + "</span>" : "";
    // 마커가 없는 잡은 머리줄에 잡 초 하나뿐이다 — 그것마저 얼면 도는 잡이 통째로 멈춰 보인다
    if (!steps.length) return jobSpan("progress.no_markers") + (now ? " · " + nowHtml : "");
    var i = isNum(prog.current_index) ? prog.current_index : prog.steps_done;
    var total = isNum(prog.steps_total) ? prog.steps_total : "?";
    // 세 토막(앞 · 스텝 이름 · 뒤)으로 감싼다 — 펼친 행의 머리줄은 한 줄이고 **이름만** 말줄임된다
    // (style.css `.prog .head .ph`). 이름 길이에 따라 머리줄이 1~3줄로 접히면 단계가 바뀔 때마다
    // 펼친 행이 출렁인다. 태그를 벗긴 글자는 그대로다. 앞 · 이름은 `.ph-l` 한 상자에 든다 — 층마다
    // 줄어드는 상자가 하나여야 시간 토막이 몇 분의 1px 를 떠안아 말줄임되지 않는다.
    var h = '<span class="ph-l"><span class="ph-a">' + esc(T(lang, "progress.step", { cur: i, total: total, soFar: !!prog.steps_total_partial }));
    var tail = "";
    if (prog.current_name) {
      h += " · </span>" + '<span class="ph-name">' + esc(prog.current_name) + "</span></span>";
      tail = " · " + span(cur && cur.started_at, fmtDuration(prog.current_seconds));
    } else h += "</span></span>";
    tail += " · " + jobSpan("progress.job");
    var f = failedStepCount(prog);
    if (f) tail += " · " + esc(T(lang, "progress.steps_failed", { n: f }));
    if (now) tail += " · " + nowHtml;
    return h + '<span class="ph-b">' + tail + "</span>";
  }
  /** 격자 칸의 글자 — 색만으로 말하지 않는다(§4.2). 모르는 state 는 빈 칸. */
  var UNIT_GLYPH = { ok: "✓", fail: "✗", run: "▶", skip: "—", wait: "…", blocked: "!", env: "!", review: "?" };
  var UNIT_STATES = ["run", "ok", "fail", "skip", "env", "review", "blocked", "wait"];
  /**
   * 현재 스텝 안의 단위 격자(`progress.units[]`) — 단위 하나가 칸 하나, 마지막 상태가 색·글자.
   * 단위가 둘 미만이면 격자가 아니라 빈 문자열이다(하나는 머리줄의 `now:` 가 이미 말했다).
   * 이름은 `title` 과 `aria-label` 에 있다 — 칸은 12px 라 글자를 못 담는다.
   */
  function unitsGridHtml(prog, lang) {
    var units = Array.isArray(prog && prog.units) ? prog.units.filter(function (u) {
      return u && typeof u.unit === "string" && u.unit;
    }) : [];
    if (units.length < 2) return "";
    var h = '<div class="ugrid" role="list" aria-label="' + esc(T(lang, "progress.units_aria", { n: units.length })) + '">';
    units.forEach(function (u) {
      var st = UNIT_STATES.indexOf(u.state) >= 0 ? u.state : "unknown";
      var label = u.unit + " · " + (st === "unknown" ? String(u.state || "?") : st) + (typeof u.note === "string" && u.note ? " · " + u.note : "");
      h += '<span class="u ' + st + '" role="listitem" title="' + esc(label) + '" aria-label="' + esc(label) + '">'
        + '<i aria-hidden="true">' + (UNIT_GLYPH[st] || "") + "</i></span>";
    });
    h += "</div>";
    if (prog.units_truncated) h += '<div class="sub ugrid-more">' + esc(T(lang, "progress.units_more")) + "</div>";
    return h;
  }
  function stepMark(step) {
    if (!step) return "·";
    if (step.state === "running") return "▶";
    if (step.ok === false) return "✘";
    if (step.state === "done") return "✔";
    return "·";
  }

  // ── 전체 진행 막대 (2026-09-09 오너 요청 · 같은 날 Codex 리뷰 반영) ──
  function pctOf(part, whole) { return Math.max(0, Math.min(100, Math.round(part / whole * 100))); }
  // 예측은 99% 를 넘지 않는다 — 100% 는 「끝났다」의 자리다. 반올림도 안 쓴다(59.7/60 이 100% 가 된다).
  function timePct(elapsed, expected) { return Math.max(0, Math.min(99, Math.floor(elapsed / expected * 100))); }
  /**
   * 도는 잡이 어디까지 왔나. **축이 둘이다**(Codex 리뷰 3 — 하나로 뭉치면 「stuck 인데 왜 파란
   * 막대가 절반 차 있나」 같은 규칙을 사람이 외워야 한다):
   *
   * - `basis` — 눈금의 근거. `steps`(잡이 `::rcm::steps::N` 으로 선언한 총계) · `time`(추정 소요
   *   대비 경과 — ETA 칸이 쓰는 그 추정) · `none`(눈금 없음).
   * - `condition` — 잡의 형편. `normal` · `preparing`(워크스페이스 준비) · `stuck` · `over`(추정
   *   초과) · `finalizing`(선언한 스텝을 다 끝냈는데 아직 안 끝남).
   *
   * 눈금을 주지 않는 자리(fail-open 금지):
   * - 「지금까지 본」 총계(`steps_total_partial`)는 분모가 아니다 — 그 8 로 62% 를 쓰면 거짓말이다.
   * - `estimate.source === "default"` 는 표본도 프리셋 값도 없는 설치 기본값(600초)이다. ETA 는
   *   `low · default` 로 스스로를 밝히지만 막대는 길이로만 말하므로, 아예 눈금을 안 준다.
   * - stuck 은 시간 눈금을 잃는다(도는 중인지부터 모른다). 끝난 스텝 수는 stuck 이어도 사실이라
   *   스텝 눈금은 지키되 형편을 라벨과 빗금으로 함께 말한다.
   * - 스텝을 다 끝냈거나 추정을 넘겼으면 퍼센트가 없다 — 파랗게 꽉 찬 막대는 「끝났다」로 읽힌다.
   *
   * 도는 잡이 아니면 null — 막대 자체를 그리지 않는다.
   */
  function overallProgress(row) {
    if (!row || (row.state !== "running" && row.state !== "cancelling")) return null;
    var out = { basis: "none", condition: "normal", pct: null, done: null, total: null,
      expected: null, startedAt: null, source: null };
    var prog = row.progress || null;
    var est = row.estimate || {};
    // 끊긴 잡(P6-2 G6)은 마지막으로 들은 값만 안다 — 그 경과 · 출력 시각으로 멈춤 · 조용함 · 초과를
    // 판정하지 않고 시간 눈금도 주지 않는다(지금의 경과를 모른다). 끝낸 단계 수는 사실이라 둔다.
    var heard = heardLive(row);
    var stuck = heard && !!est.stuck;
    // 형편의 우선순위: `preparing > stuck > over > finalizing > quiet > normal`.
    // `quiet`(조용함)은 관측이라 가장 약하다 — 「추정을 넘겼다」·「선언한 단계를 다 끝냈다」가
    // 더 행동 가능한 사실이다. 서버가 `stuck` 과 `quiet` 을 같이 보내면 **stuck 이 이긴다**:
    // 경보를 먹는 쪽(quiet 이 이기는 것)은 fail-open 이라 금지다.
    var quiet = heard && !!est.quiet && !stuck;
    if (prog && prog.phase === "materializing") { out.condition = "preparing"; return out; }
    // 스텝 안의 세부 진행이 있으면 그것이 눈금이다 — 스크립트가 **아는** 분모라 선언 스텝보다 곱다.
    // `done == total` 이어도 잡은 아직 돈다(그 스텝의 단위가 다 끝난 것뿐) — 99% 상한이 여기도
    // 적용된다. 100% 는 「끝났다」의 자리다.
    var sub = subProgress(prog);
    if (sub) {
      out.basis = "sub"; out.total = sub.total; out.done = sub.done; out.unit = sub.unit;
      out.pct = Math.min(99, pctOf(sub.done, sub.total));
      if (stuck) out.condition = "stuck";
      else if (quiet) out.condition = "quiet";
      return out;
    }
    var total = prog && isNum(prog.steps_total) ? prog.steps_total : null;
    var done = prog && isNum(prog.steps_done) ? prog.steps_done : null;
    if (isNum(total) && total > 0 && isNum(done) && !(prog && prog.steps_total_partial)) {
      out.basis = "steps"; out.total = total; out.done = Math.min(done, total);
      if (done >= total) { out.condition = stuck ? "stuck" : "finalizing"; return out; }
      out.pct = pctOf(done, total);
      if (stuck) out.condition = "stuck";
      else if (quiet) out.condition = "quiet";
      return out;
    }
    var expected = isNum(est.expected_seconds) && est.expected_seconds > 0 && est.source !== "default"
      ? est.expected_seconds : null;
    var elapsed = isNum(est.elapsed_seconds) ? est.elapsed_seconds : null;
    if (expected == null || elapsed == null || !heard) {   // mutcheck: web-unreachable-bar-over
      if (stuck) out.condition = "stuck";
      else if (quiet) out.condition = "quiet";
      return out;
    }
    out.expected = expected; out.source = est.source || null;
    if (stuck) { out.condition = "stuck"; return out; }
    if (est.overdue || elapsed >= expected) { out.condition = "over"; return out; }
    out.basis = "time"; out.pct = timePct(elapsed, expected); out.startedAt = row.started_at || null;
    // 조용한 것과 진행률을 모르는 것은 다른 일이다 — 눈금(`basis`·`pct`)은 그대로 둔다.
    if (quiet) out.condition = "quiet";
    return out;
  }
  /** 시간 눈금의 라벨 키 — 추정이 어디서 왔는지 문구가 밝힌다(Codex 리뷰 1). */
  function timeKey(source) {
    return source === "measured" ? "pbar.time_measured" : source === "preset" ? "pbar.time_preset" : "pbar.time";
  }
  /**
   * 행 아래에 붙는 전체 진행 막대. 태그를 벗기면 눈금과 근거가 글자로 남는다 — 길이와 색만으로
   * 말하지 않는다(§4.2). `live` 는 「시계 차이를 알고 이 잡은 아직 돈다」는 뜻이고, **평상시 시간
   * 눈금일 때만** 1초 틱의 기준점을 단다(스텝 눈금은 마커가 올 때 움직이지 저절로 자라지 않는다).
   */
  function progressBarHtml(row, lang, live) {
    var p = overallProgress(row);
    if (!p) return "";
    var head = null;
    if (p.basis === "sub") {
      head = T(lang, "pbar.sub", { percent: p.pct, done: p.done, total: p.total, unit: p.unit });
    } else if (p.basis === "steps") {
      head = isNum(p.pct)
        ? T(lang, "pbar.steps", { percent: p.pct, done: p.done, total: p.total })
        : T(lang, "pbar.steps_all", { done: p.done, total: p.total });
    } else if (p.basis === "time") {
      head = T(lang, timeKey(p.source), { percent: p.pct });
    }
    // 한 작업의 이상은 **한 곳에서만** 말한다. 형편(`조용함`·`응답 없음`…)은 이미 같은 행의 상태
    // 칩과 상태 칸이 두 번 말했다 — 라벨이 세 번째로 말하면서 84px 칸 안에서 두 줄로 접혀 행 높이를
    // 이웃보다 30% 키웠다(2026-09-15 실측: 응답 없음 행 78px vs 이웃 60px, 게다가 어구 한가운데서
    // 끊겼다). 그래서 **화면 글자는 눈금과 근거만** 말하고, 형편은 막대의 색·빗금(`data-cond`)이
    // 말한다. 뺀 것은 픽셀이지 사실이 아니다 — `aria-valuetext` 와 `title` 에는 그대로 남는다.
    var cond = p.condition === "normal" ? null : T(lang, "pbar." + p.condition);
    var none = T(lang, "pbar.none");
    var spoken = [head, cond].filter(Boolean).join(" · ") || none;
    var label = head || none;
    var full = p.condition === "over" || p.condition === "finalizing";
    var width = isNum(p.pct) ? p.pct : (full ? 100 : 0);
    // 근거·형편은 **data 속성**으로 싣는다. class 로 두면 `steps`·`stuck`·`over` 가 화면의 다른
    // 규칙(스텝 목록 격자 · 이유 칸 칩)에 걸려 막대가 엉뚱한 폭으로 그려진다 — 실제로 그랬다.
    // 조용해도 시간 눈금은 계속 자란다 — 「출력이 없다」와 「시계가 멈췄다」는 다른 말이다.
    var tick = live && p.basis === "time" && (p.condition === "normal" || p.condition === "quiet") && p.startedAt
      ? ' data-tick="progress" data-from="' + esc(p.startedAt) + '" data-expected="' + p.expected
        + '" data-source="' + esc(p.source || "") + '"'
      : "";
    return '<div class="pwrap"' + tick + '><div class="pbar" data-basis="' + p.basis + '" data-cond="'
      + p.condition + '" role="progressbar"'
      + ' aria-valuemin="0" aria-valuemax="100"' + (isNum(p.pct) ? ' aria-valuenow="' + p.pct + '"' : "")
      + ' aria-valuetext="' + esc(spoken) + '" aria-label="' + esc(T(lang, "pbar.aria", { id: row.id })) + '">'
      + '<i data-fill="' + width + '"></i></div><span class="plab" title="' + esc(spoken) + '">'
      + esc(label) + "</span></div>";
  }
  // 산출물 한 줄(M5e §13). 모르는 수는 —, `0` 은 「모았는데 없었다」일 때만이다. 파일 이름은
  // 공개 문서에 없으므로 여기서도 없다 — 받아 가는 명령만 준다.
  function artifactsLine(job, lang, nowMs) {
    var a = (job || {}).artifacts;
    if (!a || !a.state) return null;
    if (a.state === "disabled" || a.state === "pending") return null;
    var parts = [T(lang, "art.label"), T(lang, "art.state." + a.state) || a.state];
    if (a.state === "ready" || a.state === "empty") {
      parts.push(isNum(a.file_count) ? T(lang, "art.files", { n: a.file_count }) : DASH);
      parts.push(isNum(a.bundle_bytes) ? fmtBytes(a.bundle_bytes) : DASH);
    }
    if (a.reason_code) parts.push(T(lang, "art.reason." + a.reason_code) || a.reason_code);
    var left = parseIso(a.expires_at);
    if (a.state === "ready" && left !== null && isNum(nowMs)) {
      parts.push(T(lang, "art.left", { dur: fmtDuration(Math.max(0, (left - nowMs) / 1000)) }));
    }
    return {
      text: parts.join(" · "),
      cls: a.state,
      command: a.state === "ready" ? "rcm artifacts " + job.id + " --fetch --output ." : null
    };
  }

  // ── 보관함(M5p §4.7 · §15.6) ──
  /** 다시 읽기를 부르는 SSE 종류. `shelf_changed {job_id, state}`(M5p P2)는 보관이 끝나거나 지워질 때 와서
      최근 행의 보관함 줄을 바로 바꾼다. */
  var SSE_REFETCH_KINDS = ["job_changed", "job_finished", "marker", "host_sample", "server", "reset", "lag", "shelf_changed"];
  /** 보관함 페이지의 경로. **경로만** 쓴다 — 행의 `shelf.url` 은 public_url 로 만든 절대 주소라 브라우저가
      연 호스트와 다를 수 있다(CG30 · 결정 148 의 Host 허용 목록). 서버 페이지는 한국어가 기본이라 영어
      화면이면 `?lang=en` 을 붙인다. */
  function shelfHref(path, lang) { return path + (lang === "en" ? "?lang=en" : ""); }
  var SHELF_SHOWN = { active: 1, stale: 1 };
  var SHELF_COPYING = { waiting: 1, pending: 1, copying: 1 };
  function shelfReason(code, lang) {
    if (!code) return null;
    return I18N.has("shelf.reason." + code) ? T(lang, "shelf.reason." + code) : String(code);
  }
  /** 최근 행의 보관함 줄 — `art` 줄 바로 아래. keep 이 아니거나 옛 서버(키 없음)면 null. */
  function shelfLine(job, lang) {
    if (!job || job.keep !== true) return null;
    var s = job.shelf;
    if (!s || typeof s !== "object" || !s.state) return null;
    var id = job.id;
    if (SHELF_SHOWN[s.state]) {
      // 화살표는 모양이라 카탈로그가 아니라 여기서 붙인다(C-41 — 카탈로그는 글자만)
      var text = T(lang, "shelf.link") + " ↗" + (s.state === "stale" ? " · " + T(lang, "shelf.stale") : "");
      return { text: text, href: shelfHref("/shelf/" + id + "/", lang), cls: s.state };
    }
    if (SHELF_COPYING[s.state]) return { text: T(lang, "shelf.copying"), href: null, cls: "pending" };
    if (s.state === "failed") {
      return { text: T(lang, "shelf.failed", { reason: shelfReason(s.reason_code, lang) || T(lang, "shelf.reason.unknown") }), href: null, cls: "failed" };
    }
    if (s.state === "deleted") return { text: T(lang, "shelf.deleted"), href: null, cls: "deleted" };
    if (s.state === "none") {
      var why = shelfReason(s.reason_code, lang);
      return { text: T(lang, "shelf.none") + (why ? " · " + why : ""), href: null, cls: "none" };
    }
    return null;
  }
  /** 「보관함에서 지우기」 버튼을 그리나. 토큰이 있고 항목이 보관 중 · 정리 대기일 때(§15.6) — admin 이
      아니면 서버의 403 을 그대로 알린다. 보관하는 중인 항목은 서버가 409 로 거절하므로 그리지 않는다. */
  function shelfDeletable(job, ctx) {
    if (!job || job.keep !== true || !job.shelf || !SHELF_SHOWN[job.shelf.state]) return false;
    return !!(ctx && ctx.token && !ctx.tokenBad);
  }
  /** `DELETE /shelf/N` 의 응답 → {text, reload}. 404 · 410 은 이미 없는 것이라 말없이 다시 읽는다. */
  function shelfDeleteOutcome(status, id, lang) {
    if (status >= 200 && status < 300) return { text: T(lang, "shelf.delete.done", { id: id }), reload: true };
    if (status === 404 || status === 410) return { text: null, reload: true };
    if (status === 401 || status === 403) return { text: T(lang, "shelf.delete.denied"), reload: false };
    if (status === 409) return { text: T(lang, "shelf.delete.busy"), reload: false };
    return { text: T(lang, "shelf.delete.failed", { status: status }), reload: false };
  }
  /** 머리 nav 의 모형. 릴리스 저장소가 있으면 Queue · Store(오늘 그대로), 보관함이 켜져 있거나 남은 항목이
      있으면 「보관함」. 둘 다 없으면 숨는다 — 예전에는 저장소가 없으면 nav 를 통째로 숨겨서 보관함 링크가
      설 자리가 없었다(§15.6). ctx: {status, repos, view, repo, lang, admin}.
      admin 이면 「근처 기기」 링크가 붙고 저장소 · 보관함이 없어도 nav 가 보인다(M5w 결정 413, LF51) —
      admin 이 아닌 사람에게는 링크가 없다. */
  function navModel(ctx) {
    ctx = ctx || {};
    var lang = ctx.lang;
    var repos = Array.isArray(ctx.repos) ? ctx.repos : [];
    var st = ((ctx.status || {}).server || {}).shelf_storage;
    var items = (st && st.items) || {};
    var kept = (isNum(items.active) ? items.active : 0) + (isNum(items.stale) ? items.stale : 0);
    var shelf = !!st && (st.enabled === true || kept > 0);
    var nearby = ctx.admin === true;   // mutcheck: nearby-nav-admin-ignored
    if (!repos.length && !shelf && !nearby) return { hidden: true, links: [] };
    var store = ctx.view === "store";
    var queue = !store && ctx.view !== "nearby";
    var links = [{ key: "queue", href: "#/", text: T(lang, "nav.queue"), current: queue, external: false }];
    if (repos.length) {
      var current = ctx.repo && repos.some(function (r) { return r.name === ctx.repo; }) ? ctx.repo : repos[0].name;
      links.push({ key: "store", href: "#/store/" + encodeURIComponent(current), text: T(lang, "nav.store"), current: store, external: false, repo: current });
    }
    if (nearby) links.push({ key: "nearby", href: "#/nearby", text: T(lang, "nav.nearby"), current: ctx.view === "nearby", external: false });
    if (shelf) links.push({ key: "shelf", href: shelfHref("/shelf/", lang), text: T(lang, "nav.shelf"), current: false, external: true });
    return { hidden: false, links: links };
  }

  /** 서버가 코드로 그린 요약이 꼬리 라벨과 **같은 스텝**을 이미 말하는가(M5o §3.1). 그러면
      ` · step test` 를 다시 붙이지 않는다. 선언된 스텝이 있으면 그것이 꼬리이므로 `step` 과,
      없으면 「마지막 스텝」이 꼬리이므로 `last_step` 과 견준다 — 둘이 다르면 둘 다 보여 준다. */
  function summaryNamesStep(job) {
    var a = job.summary_args || {};
    if (!job.summary_code || !I18N.has("outcome." + job.summary_code)) return false;
    if (job.failed_step) return a.step === labelText(job.failed_step);
    var last = labelText(job.last_step);
    return last !== null && a.last_step === last;
  }

  /* 서버 `core/outcome._clean_label` 과 같은 모양 — 제어 · C1 · 보이지 않는 문자를 지우고 다듬어
     **코드 포인트** 80개에서 자른다. 인자는 그렇게 씻은 값이라, 행의 원문을 그대로 견주면 긴 이름 ·
     보이지 않는 문자가 든 이름이 「다르다」로 읽혀 같은 스텝이 두 번 찍힌다. 못 쓰면 null. */
  var LABEL_DROP = /[\u0000-\u001f\u007f-\u009f\u061c\u200b-\u200f\u2028-\u202e\u2060-\u2064\u2066-\u2069\ufeff]/g;
  function labelText(v) {
    if (v === null || v === undefined) return null;
    var s = String(v).replace(/[\ud800-\udbff](?![\udc00-\udfff])|(^|[^\ud800-\udbff])[\udc00-\udfff]/g, "$1");
    s = s.replace(LABEL_DROP, "").trim();
    s = Array.from(s).slice(0, 80).join("").trim();
    return s ? s : null;
  }

  function recentLine(job, tz, nowMs, lang) {
    job = job || {};
    var state = job.state;
    var pill;
    if (state === "succeeded") pill = T(lang, "recent.succeeded");
    else if (state === "failed") pill = isNum(job.exit_code) ? T(lang, "recent.failed_exit", { code: job.exit_code }) : T(lang, "recent.failed");
    else if (state === "cancelled") pill = T(lang, "recent.cancelled");
    else if (state === "timed_out") pill = T(lang, "recent.timed_out");
    else if (state === "lost") pill = T(lang, "recent.lost");
    else if (state === "expired") pill = T(lang, "recent.expired");
    else if (state === "exhausted") pill = T(lang, "recent.exhausted");
    else if (state === "retried") pill = T(lang, "recent.retried");
    else pill = stateWord(state, lang);
    var summary = job.summary || "";
    // 같은 브랜치의 새 잡에 밀려 치워졌다(M5o) — 시작 전이든 도는 중이었든 그 문장이 답이다.
    // 「시작 전 취소 · superseded 가」로 그리면 사람 이름 자리에 코드가 앉는다
    var by = job.superseded_by;
    var supersededBy = (typeof by === "number" && isFinite(by) && Math.floor(by) === by) ? by : null;
    if (job.summary_code === "superseded") {
      summary = outcomeText(job, lang) || summary;
    } else if (state === "cancelled" && !job.started_at) {
      var who = job.cancelled_by ? personLabel(job, job.cancelled_by) : null;
      summary = T(lang, "recent.before_start") + (who ? " · " + T(lang, "recent.by", { who: who }) : "");
    } else if (state === "lost") {
      summary = outcomeText(job, lang) || T(lang, "state.lost");
    } else if ((job.failed_step || job.last_step) && !summaryNamesStep(job)) {
      // 선언된 스텝만 「스텝」이다. 아니면 「마지막 스텝」 — 인과를 주장하지 않는다(M5h 결정 63).
      var stepKey = job.failed_step ? "recent.step" : "recent.last_step";
      var stepName = job.failed_step || job.last_step;
      summary = (outcomeText(job, lang) ? outcomeText(job, lang) + " · " : "") + T(lang, stepKey, { step: stepName });
    } else {
      summary = outcomeText(job, lang) || "";
    }
    return {
      pill: pill, glyph: stateGlyph(state), cls: state || "",
      duration: fmtDuration(job.job_seconds),
      when: fmtClock(job.finished_at, tz, nowMs),
      summary: summary,
      supersededBy: supersededBy,
      rerun: (state === "failed" || state === "timed_out" || state === "exhausted") ? rerunCommand(job) : null
    };
  }
  /** 요약 글에서 `#N`(그 번호 그대로, 뒤에 숫자가 더 붙지 않은 것) 하나를 그 잡으로 가는 버튼으로 —
      다른 잡 링크와 같은 `jlink` + `data-goto` 라 클릭 처리는 이미 있다. 나머지 글자는 escape. */
  function supersededHtml(text, by) {
    var t = String(text == null ? "" : text);
    if (typeof by !== "number" || !isFinite(by)) return esc(t);
    var re = new RegExp("#" + by + "(?![0-9])");
    var m = re.exec(t);
    if (!m) return esc(t);
    return esc(t.slice(0, m.index))
      + '<button type="button" class="jlink" data-goto="' + by + '">#' + by + "</button>"
      + esc(t.slice(m.index + m[0].length));
  }
  // 셸에 붙여 넣는 값이라 안전한 문자만 그대로, 나머지는 작은따옴표로 감싼다(다른 사용자의 입력값·ref 다)
  function shellQuote(v) {
    var s = String(v);
    if (/^[A-Za-z0-9_@%+=:,./-]+$/.test(s)) return s;
    return "'" + s.replace(/'/g, "'\\''") + "'";
  }
  // ── 우선순위 칩 · 캐시 요약 (M5) — 우선순위는 이유가 아니다, 칩만 ──
  function priorityChip(row, lang) {
    var p = row && row.priority;
    if (typeof p !== "number" || p === 0) return "";
    if (p > 0) return '<span class="chip prio high">' + esc(T(lang, "priority.high")) + '</span>';
    return '<span class="chip prio low">' + esc(T(lang, "priority.low")) + '</span>';
  }
  function cacheText(server, lang) {
    var c = server && server.snapshot_cache;
    if (!c || typeof c !== "object") return null;
    var blobs = isNum(c.blobs) ? String(c.blobs) : DASH;
    var mb = isNum(c.bytes) ? fmtBytes(c.bytes) : DASH;
    return T(lang, "cache.text", { blobs: blobs, size: mb });
  }
  function rerunCommand(job) {
    if (!job || !job.preset) return DASH;  // 빈 명령을 복사하게 두지 않는다
    var cmd = "rcm run " + job.preset;
    var inputs = job.inputs || {};
    Object.keys(inputs).forEach(function (k) {
      var v = inputs[k];
      cmd += " -f " + k + "=" + shellQuote(typeof v === "boolean" ? (v ? "true" : "false") : String(v));
    });
    var src = job.source || {};
    if (src.mode === "git_ref" && src.ref) cmd += " --ref " + shellQuote(src.ref);  // git_ref 잡은 --ref 없이는 usage 오류
    return cmd;
  }

  // ── 재사용으로 답한 잡(M11 §4.4 · §4.9) ──
  // 서버가 문장을 내려보내지 않는다 — 페이지가 `summary_code` 와 `summary_args` 로 그린다(결정 37).
  /** 재사용 잡이 가리키는 원본 잡 번호. `summary_code` 가 `reused_result` 이고 번호가 양의 정수일 때만 —
      아니면 null 이라 배지도 버튼도 그려지지 않는다(어디로도 안 가는 링크를 만들지 않는다). */
  function reusedOrigin(job) {
    if (!job || job.summary_code !== "reused_result") return null;
    var from = job.reused_from && job.reused_from.job_id;
    var arg = job.summary_args && job.summary_args.job_id;
    var id = Number.isInteger(from) && from > 0 ? from : (Number.isInteger(arg) && arg > 0 ? arg : null);
    return id;
  }
  /** 「재사용 · #A」 — 원본으로 가는 링크(다른 잡 링크와 같은 `jlink` + `data-goto`). 재사용 잡이 아니면 "". */
  function reusedFromHtml(job, lang) {
    var origin = reusedOrigin(job);
    if (origin == null) return "";
    return '<button type="button" class="jlink reused-badge" data-reused-badge data-goto="' + origin + '" title="' +
      esc(T(lang, "reused.badge_title", { id: origin })) + '">' + esc(T(lang, "reused.badge", { id: origin })) + "</button>";
  }
  /** 「다시 돌리기」를 그릴 수 있는 토큰인가 — 그 재사용 잡의 요청자이거나 admin 이고 토큰이 확인됐을 때만.
      `ctx` 는 `{me, admin, busy, gone}`; 합류자는 요청자가 아니다. */
  function canRunAgain(job, ctx) {
    if (reusedOrigin(job) == null || !Number.isInteger(job.id) || !ctx || !ctx.me) return false;
    return ctx.admin === true || (!!job.requester && job.requester.name === ctx.me);
  }
  /** 「다시 돌리기」 버튼. 누르면 답이 올 때까지 꺼진다(`ctx.busy`). 쓸 수 없는 토큰이면 "". */
  function runAgainButtonHtml(job, ctx, lang) {
    if (!canRunAgain(job, ctx)) return "";
    return '<button type="button" class="btn reused-again" data-run-again="' + job.id + '"' + (ctx.busy ? ' disabled aria-disabled="true"' : "") +
      ' title="' + esc(T(lang, "run_again.title")) + '">' + esc(T(lang, "run_again.button")) + "</button>";
  }
  /** 원본 파일이 서버에서 사라졌을 때(409 `source_gone`)의 한 줄 — 작업 폴더에서 내는 명령(`--no-reuse`)을 복사할 수 있게. */
  function runAgainCommand(job) {
    // 기본이 아닌 풀은 명령에 넣는다 — 안 넣으면 `linux` 로 낸 일이 기본 풀로 간다. 요청한 풀은 `display_pool` 이
    // 있으면 그것이고, any-capable 잡은 풀에 묶이지 않았으니 넣지 않는다
    var pool = job && (job.display_pool || job.pool);
    var where = pool && pool !== "default" && job.placement !== "capable" ? " --pool " + shellQuote(pool) : "";
    return rerunCommand(job) + where + " --no-reuse";
  }
  function runAgainGoneHtml(job, lang) {
    if (reusedOrigin(job) == null || !job.preset) return "";
    var cmd = runAgainCommand(job);
    return '<div class="reused-gone" data-run-again-gone="' + job.id + '" role="status"><span>' + esc(T(lang, "run_again.source_gone")) +
      '</span> <button type="button" class="rerun" data-copy="' + esc(cmd) + '" title="' + esc(T(lang, "row.copy") + " · " + cmd) + '">⧉ ' + esc(cmd) + "</button></div>";
  }
  /** 로그 서랍의 안내 — 서버가 404 `log_reused` 로 말한 원본(`origin`)을 가리킨다. 그 로그는 원본을 낸 사람과
      admin 만 읽는다는 사실과 할 일(직접 보려면 다시 돌린다)도 같이 말한다. 번호가 정수가 아니면 "". */
  function reusedLogNoteHtml(origin, job, ctx, lang) {
    if (!Number.isInteger(origin) || origin <= 0) return "";
    var a = { id: origin };
    var again = job ? runAgainButtonHtml(job, ctx, lang) : "";
    var gone = ctx && ctx.gone && job ? runAgainGoneHtml(job, lang) : "";
    return '<div class="reused-note" data-reused-note><p>' + esc(T(lang, "drawer.reused_note", a)) + "</p><p>" + esc(T(lang, "drawer.reused_who", a)) +
      '</p><p class="acts"><button type="button" class="btn" data-log="' + origin + '">' + esc(T(lang, "drawer.reused_open", a)) + "</button>" + again + "</p>" + gone + "</div>";
  }
  //: 상세에 그리는 이름 줄 수. 넘치면 `failures.more` 한 줄로 접는다(CLI 는 3줄이다).
  var RECENT_FAILURES_SHOWN = 8;

  /* 최근 행 상세의 줄들 — 순수(§2.6). 스텝 라벨은 **선언된 것만** 「실패한 스텝」이고,
     아니면 「마지막 스텝」이다(M5h 결정 63). 이름별 최근 이력은 서버가 코드로 준 판정을
     문장으로만 바꾼다(결정 37) — 여기서 다시 계산하지 않는다. */
  /**
   * 펼친 최근 행의 모형(Codex 가독성 검토 3번) — 전이 · 단계 · 이름별 실패 · 서버 요약을 **따로**
   * 준다. 그리는 층이 이름은 한 줄씩 말줄임하고 요약은 네 줄에서 자른다. 빈 칸은 "" 다.
   */
  function recentDetailModel(job, tz, lang) {
    job = job || {};
    var m = { transitions: transitionsLine(job, tz, lang), step: "", failuresTitle: "", failures: [], more: "", unnamed: "", summary: outcomeText(job, lang) };
    if (job.failed_step) m.step = T(lang, "recent.failed_step") + job.failed_step;
    else if (job.last_step) m.step = T(lang, "recent.last_step_label") + job.last_step;
    var items = Array.isArray(job.failures) ? job.failures.filter(function (f) {
      return f && typeof f === "object" && f.name;
    }) : [];
    if (!items.length) return m;
    m.failuresTitle = T(lang, "failures.title");
    // 이름은 100개까지 올 수 있다(§4.2) — 상세가 스크롤 한 화면을 먹지 않게 자른다
    m.failures = items.slice(0, RECENT_FAILURES_SHOWN).map(function (f) {
      var key = "failures." + f.verdict;
      var known = I18N.has(key) && isNum(f.window) && (f.verdict !== "intermittent" || isNum(f.seen));
      var text = known ? T(lang, key, { seen: f.seen, window: f.window }) : "";
      // 스텝인지 단위(테스트·파일)인지는 **여기서** 구분한다 — CLI 는 한 모양이다(§2.5)
      var name = f.step ? f.name + " (" + T(lang, "failures.step_kind") + ")" : f.name;
      return { name: name, verdict: text, title: text ? name + " — " + text : name };
    });
    if (items.length > m.failures.length) m.more = T(lang, "failures.more", { n: items.length - m.failures.length });
    // 분모의 품질은 어느 줄에 실려 와도 읽는다 — 서버는 줄마다 같은 값을 싣는다(결정 68)
    var unnamed = 0;
    items.forEach(function (f) { if (isNum(f.window_unnamed) && f.window_unnamed > unnamed) unnamed = f.window_unnamed; });
    if (unnamed) m.unnamed = T(lang, "failures.unnamed", { n: unnamed });
    return m;
  }
  /** 상세의 줄들(옛 모양) — `recentDetailModel` 에서 그대로 뽑는다. 두 갈래가 어긋나지 않게. */
  function recentDetail(job, lang) {
    var m = recentDetailModel(job, undefined, lang);
    var out = [];
    if (m.step) out.push(m.step);
    if (m.failuresTitle) out.push(m.failuresTitle);
    m.failures.forEach(function (f) { out.push(f.title); });
    if (m.more) out.push(m.more);
    if (m.unnamed) out.push(m.unnamed);
    return out;
  }

  function transitionsLine(job, tz, lang) {
    var tr = Array.isArray(job && job.transitions) ? job.transitions : [];
    if (!tr.length) return DASH;
    var parts = [];
    for (var i = 0; i < tr.length; i++) {
      var t = tr[i];
      var seg = stateWord(t.state, lang);
      if (t.state === "queued") {
        var next = tr[i + 1];
        if (next && next.state === "running") {
          var waited = secondsSince(t.at, parseIso(next.at));
          if (isNum(waited)) seg += " " + T(lang, "transitions.waited", { dur: fmtDuration(waited) });
        } else seg += " " + fmtClockSeconds(t.at, tz);
      } else seg += " " + fmtClockSeconds(t.at, tz);
      parts.push(seg);
    }
    var line = parts.join(" → ");
    if (isNum(job.exit_code)) line += " · exit " + job.exit_code;
    return line;
  }

  // ── 갱신 상태기계 (3절) ──
  function nextBackoff(attempt) { return BACKOFF[Math.min(Math.max(0, attempt | 0), BACKOFF.length - 1)]; }
  function connection(prev, event, nowMs) {
    var s = prev ? {
      mode: prev.mode, attempt: prev.attempt || 0, lastOkAt: prev.lastOkAt == null ? null : prev.lastOkAt,
      sseOpen: !!prev.sseOpen, before: prev.before || null, retryIn: prev.retryIn == null ? null : prev.retryIn
    } : { mode: "polling", attempt: 0, lastOkAt: null, sseOpen: false, before: null, retryIn: null };
    switch (event) {
      case "status_ok":
        s.lastOkAt = nowMs;
        if (s.mode === "lost") s.mode = s.sseOpen ? "live" : "polling";
        break;
      case "sse_open":
        s.sseOpen = true; s.attempt = 0; s.retryIn = null;
        if (s.mode !== "paused") s.mode = "live";
        break;
      case "sse_error":
        s.sseOpen = false;
        s.retryIn = nextBackoff(s.attempt);
        s.attempt += 1;
        if (s.mode === "live") s.mode = "polling";
        break;
      case "tick":
        if (s.mode !== "paused" && isNum(s.lastOkAt) && isNum(nowMs) && nowMs - s.lastOkAt > LOST_AFTER_MS) s.mode = "lost";
        break;
      case "manual_pause":
      case "hidden_60s":
        if (s.mode !== "paused") { s.before = s.mode; s.mode = "paused"; }
        break;
      case "manual_resume":
      case "visible":
        if (s.mode === "paused") { s.mode = s.before || (s.sseOpen ? "live" : "polling"); s.before = null; }
        break;
      default: break;
    }
    return s;
  }

  // ═══════════════════════════════════════════════════════════════════════════
  // 스토어 탭 — 순수 함수 (docs/wireframes/web-store.html 항목 1~6 · 25 · 29~35 · 42, 7절).
  // 서버 계약은 STORE-TAB-API(`/api/repos` · `/api/repos/<name>` · `…/secrets` · `…/verify` ·
  // `…/fetch`). 값(비밀)은 어디에도 오지 않는다 — 여기 오는 것은 present · fingerprint · verified_at 뿐.
  // ═══════════════════════════════════════════════════════════════════════════
  var ROW_GLYPH = { ok: "✓", bad: "✗", running: "▶", stale: "⏱", na: "·" };
  var STORE_STALE_SECONDS = 30 * 60;   // 미러 나이 30분 — 목업 항목 4·42 (황토, 빨강이 아니다)
  var VALUE_FP_CHARS = 4;              // 값 비밀의 지문은 앞 4자 + … 를 넘지 않는다(항목 31)

  /** 해시 → 화면. 스토어 탭은 셋으로 갈린다(워크플랜 §3.1):
      `#/store/<repo>` 버전 목록 · `#/store/<repo>/v/<id>` 버전 하나 · `#/store/<repo>/status` 상태.
      나머지(`#/` · `#/jobs/N` · 빈 값)는 큐다. `sub` 는 스토어일 때 언제나 있고 `id` 는 버전일 때만. */
  function parseRoute(hash) {
    // 근처 기기 탭(M5w §4.6) — 저장소가 없는 화면이다
    if (/^#\/nearby\/?$/.test(hash || "")) return { view: "nearby", repo: null, sub: null, id: null };
    var m = /^#\/store\/([^\/?#]+)(?:\/(?:(status)|v\/(\d+)))?\/?$/.exec(hash || "");
    if (!m) return { view: "queue", repo: null, sub: null, id: null };
    var repo;
    try { repo = decodeURIComponent(m[1]); } catch (e) { repo = m[1]; }
    if (m[2]) return { view: "store", repo: repo, sub: "status", id: null };
    if (m[3]) return { view: "store", repo: repo, sub: "version", id: parseInt(m[3], 10) };
    return { view: "store", repo: repo, sub: "versions", id: null };
  }
  /** 스토어 화면의 해시를 만드는 유일한 자리 — `parseRoute` 와 짝이다. */
  function storeHash(repo, sub, id) {
    var base = "#/store/" + encodeURIComponent(repo);
    if (sub === "status") return base + "/status";
    if (sub === "version") return base + "/v/" + encodeURIComponent(String(id));
    return base;
  }
  /** `GET /api/repos` 문서에서 릴리스 프로파일이 있는 저장소만. 문서가 이상하면 빈 배열(탭 없음). */
  function releaseRepos(doc) {
    var list = doc && Array.isArray(doc.repos) ? doc.repos : [];
    return list.filter(function (r) { return r && r.release === true && typeof r.name === "string" && r.name; });
  }
  /** 관문 띠(항목 29). `setup` 이 없으면 완료가 아니고 숫자는 — 다(모르는 값을 0 으로 안 그린다). */
  function setupSummary(setup, lang) {
    var s = setup || {};
    var complete = s.complete === true;
    var n = isNum(s.present) ? s.present : DASH, total = isNum(s.required) ? s.required : DASH, done = isNum(s.verified) ? s.verified : DASH;
    return { complete: complete, tone: complete ? "ok" : "bad", text: T(lang, "store.gate.counts", { n: n, total: total, done: done }) };
  }
  /** 지문 표시 규칙(항목 30·31): 없으면 —. 값은 앞 4자 + …(서버가 더 보내도 더 안 보인다).
      파일은 sha256 앞 8자 + 크기. 폴더는 「n of m files」. */
  function fingerprintText(item, lang) {
    if (!item) return DASH;
    // 폴더의 「n of m files」는 값이 아니라 개수다 — 다 안 찼어도(present=false) 어디까지 찼는지 보인다
    if (item.kind === "dir") {
      var c = dirFileCounts(item);
      return c.total > 0 ? T(lang, "secrets.files_count", { n: c.present, total: c.total }) : DASH;
    }
    if (item.present !== true) return DASH;
    var fp = typeof item.fingerprint === "string" ? item.fingerprint.replace(/…$/, "") : "";
    if (!fp) return DASH;
    if (item.kind === "value") return fp.slice(0, VALUE_FP_CHARS) + "…";
    var text = fp.slice(0, 8);
    if (isNum(item.size)) text += " · " + fmtBytes(item.size);
    return text;
  }
  /** 폴더 비밀의 파일 목록. 서버는 `files: [{name, present, size?, fingerprint?}]` 를 준다 — 문자열
      배열이 오면 이름만 알고 있음/없음은 모르는 것이라 present=false 로 둔다(fail-open 금지). */
  function dirFiles(item) {
    var list = item && Array.isArray(item.files) ? item.files : [];
    return list.map(function (f) {
      if (typeof f === "string") return { name: f, present: false, size: null, fingerprint: null };
      return { name: String(f && f.name || ""), present: !!(f && f.present === true), size: isNum(f && f.size) ? f.size : null, fingerprint: f && typeof f.fingerprint === "string" ? f.fingerprint : null };
    }).filter(function (f) { return f.name; });
  }
  function dirFileCounts(item) {
    var files = dirFiles(item);
    return { present: files.filter(function (f) { return f.present; }).length, total: files.length };
  }
  /** 검증 칸(항목 32): 검증 없음 / 아직 / ✓ 시각 / ✗ 이유. 없는 비밀은 검증할 것도 없다(—). */
  function verifiedCell(item, lang, tzName, nowMs) {
    if (!item || item.present !== true) return { tone: "none", text: DASH };
    if (item.verify === "none" || item.verify == null) return { tone: "none", text: T(lang, "secrets.no_verify") };
    if (item.verify_error) return { tone: "bad", text: T(lang, "secrets.verify_error", { detail: String(item.verify_error) }) };
    if (item.verified_at) return { tone: "ok", text: T(lang, "secrets.verified_at", { clock: fmtClock(item.verified_at, tzName, nowMs) }) };
    return { tone: "pending", text: T(lang, "secrets.not_verified") };
  }
  /** 비밀 표 한 행(항목 31). 값은 절대 안 들어온다 — 들어와도 여기서 흘리지 않는다. */
  function secretRowModel(item, lang, tzName, nowMs) {
    var kind = item && ["value", "file", "dir"].indexOf(item.kind) >= 0 ? item.kind : "value";
    var present = !!(item && item.present === true);
    var files = kind === "dir" ? dirFiles(item).map(function (f) {
      var sub = { kind: "file", present: f.present, fingerprint: f.fingerprint, size: f.size };
      return { name: f.name, present: f.present, fingerprint: fingerprintText(sub, lang) };
    }) : [];
    return {
      name: String(item && item.name || ""), kind: kind, kindWord: T(lang, "secrets.kind." + kind),
      optional: !!(item && item.optional === true), present: present,
      presentWord: T(lang, present ? "secrets.present" : "secrets.missing"), presentGlyph: present ? "✓" : "✗",
      fingerprint: fingerprintText(item, lang), verified: verifiedCell(item, lang, tzName, nowMs),
      // 값은 대화상자, 파일은 드롭존, 폴더는 파일마다 드롭존(자기 행에는 입력이 없다)
      input: kind, action: present ? "replace" : "add", files: files
    };
  }
  /** 드롭존 수용 규칙(항목 30): 하나만 · 비어 있지 않게 · `max_kb` 안. 이름은 자리가 정하므로 안 본다. */
  function dropAccept(item, files, isAdmin) {
    var list = files ? Array.prototype.slice.call(files) : [];
    if (isAdmin === false) return { ok: false, reason: "secrets.reject.admin", args: {} };
    if (list.length === 0) return { ok: false, reason: "secrets.reject.none", args: {} };
    if (list.length > 1) return { ok: false, reason: "secrets.reject.many", args: {} };
    var f = list[0];
    if (!isNum(f.size) || f.size <= 0) return { ok: false, reason: "secrets.reject.empty", args: {} };
    var maxKb = item && isNum(item.max_kb) ? item.max_kb : null;
    if (maxKb != null && f.size > maxKb * 1024) return { ok: false, reason: "secrets.reject.big", args: { limit: fmtBytes(maxKb * 1024) } };
    return { ok: true, reason: null, args: {} };
  }
  /** 미러 나이(초). `fetched_at` 이 있으면 지금 시각으로 세고, 없으면 서버의 `age_seconds`, 둘 다 없으면 null. */
  function mirrorAge(mirror, nowMs) {
    var m = mirror || {};
    var t = parseIso(m.fetched_at);
    if (t != null && isNum(nowMs)) return Math.max(0, (nowMs - t) / 1000);
    if (isNum(m.age_seconds)) return m.age_seconds;
    return null;
  }
  /** 행 색(7절): ok 초록 접힘 · bad 빨강 펼침 · running 파랑 펼침 · stale 황토 펼침 · na 회색 접힘.
      Source(항목 4·25·42): fetch 실패 > main ⊄ dev > 안 가져옴 > 30분 넘음 > 브랜치 모름 > ok.
      Build·Store 행은 이 빌드에 자료가 없어 늘 na 다(다음 PR). */
  function rowState(kind, ctx) {
    ctx = ctx || {};
    if (kind === "setup") return ctx.setup && ctx.setup.complete === true ? "ok" : "bad";
    if (kind === "source") {
      var doc = ctx.doc || {}, br = doc.branches || {};
      if (ctx.fetchError) return "bad";
      if (br.main_in_dev === false) return "bad";
      var age = mirrorAge(doc.mirror, ctx.nowMs);
      if (age == null) return "stale";
      if (age > STORE_STALE_SECONDS) return "stale";
      if (br.main_in_dev !== true) return "na";
      return "ok";
    }
    return "na";
  }
  /** 펼침: 사람이 여닫은 기억(`"open"`/`"closed"`)이 이기고, 없으면 색이 정한다. */
  function rowOpen(state, remembered) {
    if (remembered === "open") return true;
    if (remembered === "closed") return false;
    return state === "bad" || state === "running" || state === "stale";
  }
  /** Setup 행 머리(항목 3): n/m 있음 · 마지막 검증 시각 · 빌드번호 정책. */
  /** 검증 시각 — ISO 글자나 epoch 숫자(초·밀리초) 어느 쪽이든. 모르는 꼴은 null. */
  function verifiedMs(v) {
    if (isNum(v)) return v > 1e12 ? v : v * 1000;
    return parseIso(v);
  }
  /** 마지막 검증 시각 — 종류(value · file · dir)를 가리지 않고, 폴더는 파일마다의 시각도 본다. */
  function latestVerified(items) {
    var latest = null;
    var see = function (v) { var t = verifiedMs(v); if (t != null && (latest == null || t > latest)) latest = t; };
    (items || []).forEach(function (it) {
      if (!it) return;
      see(it.verified_at);
      if (it.verify_detail && typeof it.verify_detail === "object") see(it.verify_detail.verified_at);
      (Array.isArray(it.files) ? it.files : []).forEach(function (f) { if (f && typeof f === "object") see(f.verified_at); });
    });
    return latest;
  }
  /** «검사 안 함» 개수 — setup.not_checked 나 항목의 verify_detail.not_checked(숫자) 를 더한다. 없으면 0. */
  function notCheckedCount(setup, items) {
    var n = 0;
    if (setup && isNum(setup.not_checked)) n += setup.not_checked;
    (items || []).forEach(function (it) {
      var d = it && it.verify_detail;
      if (d && typeof d === "object" && isNum(d.not_checked)) n += d.not_checked;
    });
    return n;
  }
  function setupHead(setup, items, profile, lang, tzName, nowMs) {
    var s = setup || {};
    var latest = latestVerified(items);
    var head = T(lang, "row.setup_head", {
      n: isNum(s.present) ? s.present : DASH, total: isNum(s.required) ? s.required : DASH,
      clock: latest != null ? fmtClock(new Date(latest).toISOString(), tzName, nowMs) : DASH,
      kind: profile && profile.build_number_policy ? String(profile.build_number_policy) : DASH
    });
    var nc = notCheckedCount(setup, items);
    return nc > 0 ? head + " · " + T(lang, "row.setup_not_checked", { n: nc }) : head;
  }
  /** Source 행 머리(항목 4·25): main sha7 · main ⊂ dev · 미러 나이(· fetch 실패). 조각 배열로 준다. */
  function sourceHead(doc, ctx, lang) {
    ctx = ctx || {};
    var d = doc || {}, br = d.branches || {};
    var parts = [];
    parts.push("main " + (typeof br.main === "string" && br.main ? br.main.slice(0, 7) : DASH));
    if (br.main_in_dev === true) parts.push(T(lang, "source.main_in_dev"));
    else if (br.main_in_dev === false) parts.push(T(lang, "source.main_not_in_dev"));
    else parts.push(T(lang, "source.branches_unknown"));
    var age = mirrorAge(d.mirror, ctx.nowMs);
    if (age == null) parts.push(T(lang, "source.never_fetched"));
    else if (age > STORE_STALE_SECONDS) parts.push(T(lang, "source.stale", { age: fmtAgo(age, lang) }));
    else parts.push(T(lang, "source.fetched", { age: fmtAgo(age, lang) }));
    if (ctx.fetchError) parts.push(T(lang, "source.fetch_failed", { detail: String(ctx.fetchError).slice(0, 60) }));
    return parts;
  }
  /** Build·Store 행 머리: 프로파일에 역할 프리셋이 비었으면 「not configured — …」, 아니면 이 빌드에 없음. */
  function naRowText(kind, profile, lang) {
    var presets = profile && profile.presets ? profile.presets : {};
    var role = kind === "build" ? "upload" : "plan";
    if (!presets[role]) return T(lang, "row.not_configured", { name: "presets." + role });
    return T(lang, kind === "build" ? "row.na.build" : "row.na.store");
  }
  // ── 버전 목록 · 새 버전 · 상태 띠 (docs/version-page-workplan.md §3.1 · §11 · §12 · §15) ──
  // rcm 은 스토어를 모른다. 라이브 이름도 힌트도 막힘도 **프로젝트 스크립트가 쓴 `plan.json`** 에서
  // 오고, 여기서는 그 값을 그리기만 한다. 서버의 `release_state.py` 에 같은 규칙이 파이썬으로 한 벌
  // 더 있다(대화상자가 보내기 전에, 서버가 받고 나서 — 둘 다 같은 답을 내야 한다).
  var VERSION_POLL_MS = 5000;          // 버전 상세만, «만드는 중» 일 때만 (§15)
  var VERSION_NAME_RE = /^\d+\.\d+\.\d+$/;
  //: 행 상태 → 필 색. `new` 는 편집 중(청록), `run` 은 만드는 중·진행 중.
  var VERSION_TONE = { creating: "running", editing: "new", running: "running",
    submitted: "ok", discarded: "na", failed: "bad" };

  /** `1.1.0` → `1.1.1` · `2.0` → `2.1`. 끝이 정수가 아니면(`1.0.0-rc1`) null — 지어내지 않는다. */
  function bumpLastNumber(name) {
    if (typeof name !== "string") return null;
    var m = /^((?:\d+\.)*)(\d+)$/.exec(name.trim());
    return m ? m[1] + (parseInt(m[2], 10) + 1) : null;
  }
  /** 계획 문서가 말하는 라이브 이름 — iOS 는 `store.asc_live`, Android 는 `store.play.production_name`. */
  function liveVersions(planDoc) {
    var store = planDoc && typeof planDoc.store === "object" && planDoc.store ? planDoc.store : {};
    var play = store.play && typeof store.play === "object" ? store.play : {};
    var text = function (v) { return typeof v === "string" && v.trim() ? v : null; };
    return { ios: text(store.asc_live), android: text(play.production_name) };
  }
  /** 다음 버전 이름의 힌트. 서버가 이미 계산해 주지만(`GET …/release/versions` 의 `hints`) 화면도
      플랜 문서 하나로 같은 답을 낼 수 있어야 한다 — 문서의 `next_version_hint` 가 있으면 그대로,
      없으면 라이브 이름의 마지막 정수 +1. 모르면 null 이다. */
  function nextVersionHint(planDoc) {
    var given = planDoc && typeof planDoc.next_version_hint === "object" && planDoc.next_version_hint ? planDoc.next_version_hint : {};
    var live = liveVersions(planDoc);
    var pick = function (p) {
      var hint = typeof given[p] === "string" && given[p].trim() ? given[p] : null;
      return hint != null ? hint : bumpLastNumber(live[p]);
    };
    return { ios: pick("ios"), android: pick("android") };
  }
  /** 새 버전 이름 검사 — `{ok, reason}`. `empty` · `pattern`(major.minor.patch 정수 셋) ·
      `not_greater`(라이브를 아는 스토어에서만). 라이브가 숫자 꼴이 아니면 크기는 안 본다. */
  function versionNameCheck(name, live) {
    if (typeof name !== "string" || !name.trim()) return { ok: false, reason: "empty" };
    var value = name.trim();
    if (!VERSION_NAME_RE.test(value)) return { ok: false, reason: "pattern" };
    var parts = function (v) {
      var out = String(v).trim().split(".").map(function (p) { return /^\d+$/.test(p) ? parseInt(p, 10) : null; });
      return out.indexOf(null) >= 0 ? null : out;
    };
    var mine = parts(value), theirs = typeof live === "string" && live ? parts(live) : null;
    if (mine && theirs) {
      for (var i = 0; i < Math.max(mine.length, theirs.length); i++) {
        var a = mine[i] || 0, b = theirs[i] || 0;
        if (a > b) return { ok: true, reason: null };
        if (a < b) return { ok: false, reason: "not_greater" };
      }
      return { ok: false, reason: "not_greater" };
    }
    return { ok: true, reason: null };
  }
  /** 두 스토어 이름을 한 줄로(§11): 언제나 둘 다, 같으면 하나. 스토어 이름은 식별자라 번역하지 않는다. */
  function versionTitle(ios, android) {
    var a = typeof ios === "string" && ios ? ios : null;
    var b = typeof android === "string" && android ? android : null;
    if (a && b) return a === b ? a : "iOS " + a + " · Android " + b;
    if (a) return "iOS " + a;
    if (b) return "Android " + b;
    return DASH;
  }
  /** 이 버전을 붙잡고 있는 것들(§15) — 살아 있는 회차 · 올리는 작업 · 심사 작업. 행이 실어 준
      id 만 말한다: 무엇이 도는지는 **글자로** 보여야 한다(hover 의 title 뿐이면 키보드·스크린
      리더 쓰는 사람은 이유를 못 본다 — C 단계 격리 검증 1). 없으면 빈 배열이다. */
  function versionHolders(row, lang) {
    var r = row || {}, out = [];
    if (r.release_id != null) out.push(T(lang, "version.hold.round", { id: r.release_id }));
    if (r.upload_job_id != null) out.push(T(lang, "version.hold.upload", { id: r.upload_job_id }));
    if (r.review_job_id != null) out.push(T(lang, "version.hold.review", { id: r.review_job_id }));
    return out;
  }
  /** 드래프트 행 하나 — 필 · 만든 지 · 바뀐 칸 수 · 빌드 유무 · 만료(§14-5 · E13) · 실패 사유.
      버튼은 서버가 실제로 받아 주는 것만 연다: 도는 중이면 버리기가 409 `version_running` 이고
      (`discard_version`), 만들기가 실패한 행은 이름을 안 붙잡으므로 같은 이름으로 다시 만든다(§15).
      «지우는 중» 은 상태 열에 없다 — 서버는 `delete_job_id` 만 채우고 잡이 0 으로 끝나야 행을
      `discarded` 로 닫는다. 그 사이 화면이 «편집 중 · 열기 · 버리기» 로 남아 있으면 누른 사람은
      아무 일도 안 일어난 줄 안다(C 단계 격리 검증 2). 잡이 끝나면 저절로 풀린다: 성공하면 행이
      닫혀 목록에서 빠지고, 실패하면 `error` 가 채워져 그 줄이 사유를 말한다. */
  function versionRowModel(row, lang, nowMs) {
    var r = row || {};
    var st = typeof r.state === "string" ? r.state : "editing";
    var created = secondsSince(r.created_at, nowMs);
    var changed = isNum(r.changed) ? r.changed : 0;
    var hasBuild = r.upload_job_id != null || r.release_id != null;
    var expired = r.expired === true || r.expiry_warned === true || r.expiry_warned === 1;
    var deleting = r.delete_job_id != null && !r.error && st !== "submitted" && st !== "discarded";
    var notes = [];
    if (deleting) notes.push(T(lang, "version.row.deleting", { id: r.delete_job_id }));
    if (st === "creating") notes.push(T(lang, "version.row.creating", { id: r.create_job_id != null ? r.create_job_id : DASH }));
    // 최상단 막대가 사라졌으니(결정 Q6) 도는 회차는 **이 행**에서 보여야 한다. 무엇이 붙잡고
    // 있는지도 말한다 — 회차 · 올리는 작업 · 심사 작업 셋 중 마지막 하나가 끝나야 «편집 중» 이다.
    if (st === "running") {
      var holders = versionHolders(r, lang);
      notes.push(holders.length ? T(lang, "version.row.running", { what: holders.join(" · ") })
        : T(lang, "version.row.running_plain"));
    }
    if (created != null) notes.push(T(lang, "version.row.created", { age: fmtCoarse(created) }));
    notes.push(changed > 0 ? T(lang, "version.row.changed", { n: changed }) : T(lang, "version.row.unchanged"));
    notes.push(T(lang, hasBuild ? "version.row.build" : "version.row.no_build"));
    if (expired) notes.push(T(lang, "version.row.expired"));
    if (r.error) notes.push(T(lang, "version.row.error", { detail: String(r.error).slice(0, 120) }));
    return {
      id: r.id, state: st, deleting: deleting, title: versionTitle(r.ios_version, r.android_version),
      ios: r.ios_version || null, android: r.android_version || null,
      tone: deleting ? "running" : VERSION_TONE[st] || "na",
      pill: deleting ? T(lang, "version.state.deleting") : T(lang, "version.state." + (VERSION_TONE[st] ? st : "editing")),
      ageSeconds: created, changed: changed, hasBuild: hasBuild, expired: expired,
      error: r.error || null, createJobId: r.create_job_id != null ? r.create_job_id : null,
      deleteJobId: r.delete_job_id != null ? r.delete_job_id : null,
      holders: versionHolders(r, lang), notes: notes,
      // 왜 못 누르는지는 `notes` 가 이미 글자로 말한다 — 비활성 버튼의 title 에만 두지 않는다
      canDiscard: !deleting && st !== "submitted" && st !== "discarded" && st !== "running" && st !== "creating",
      discardWhy: deleting ? T(lang, "version.row.deleting", { id: r.delete_job_id })
        : st === "running" || st === "creating" ? T(lang, "version.row.busy") : null,
      canRetry: st === "failed"
    };
  }
  /** `GET …/release/versions` → W1 의 행들. 드래프트 · 라이브 · 지난 것, 그리고 «+ 새 버전 만들기»
      를 잠그는 `creating`. 시간은 `nowMs` 를 준 만큼만 말한다(안 주면 나이를 안 그린다). */
  function versionListModel(doc, lang, nowMs) {
    var d = doc && typeof doc === "object" ? doc : {};
    var live = d.live && typeof d.live === "object" ? d.live : {};
    var hints = d.hints && typeof d.hints === "object" ? d.hints : {};
    var drafts = (Array.isArray(d.drafts) ? d.drafts : []).map(function (r) { return versionRowModel(r, lang, nowMs); });
    var history = (Array.isArray(d.history) ? d.history : []).map(function (h) {
      var e = h || {};
      return { id: e.id, title: versionTitle(e.ios, e.android), submittedAt: e.submitted_at || null,
        reviewJobId: e.review_job_id != null ? e.review_job_id : null };
    });
    return {
      ttlHours: isNum(d.ttl_hours) ? d.ttl_hours : null,
      live: { ios: live.ios || null, android: live.android || null, title: versionTitle(live.ios, live.android),
        known: !!(live.ios || live.android), fromPlanJob: live.from_plan_job != null ? live.from_plan_job : null },
      hints: { ios: hints.ios || null, android: hints.android || null },
      // 대화상자에 칸을 둘 스토어(E2): 플랜이 이름이나 힌트를 아는 스토어만. 둘 다 모르면(E1)
      // 둘 다 둔다 — rcm 은 프로젝트가 어느 스토어에 내는지 모르고, 플랜만이 말해 준다.
      platforms: (function () {
        var known = ["ios", "android"].filter(function (p) { return !!(live[p] || hints[p]); });
        return known.length ? known : ["ios", "android"];
      })(),
      creating: drafts.some(function (r) { return r.state === "creating"; }),
      drafts: drafts, history: history
    };
  }
  /** 요약 띠(§12) — 칩 넷, 하나라도 빨가면 띠가 빨갛다. 버전을 고르기 전에 «이 앱을 지금 올릴 수
      있는가»만 답한다. 막힘·경고는 프로젝트가 플랜에 적어 보낸 것 그대로다(rcm 은 목록을 안 만든다).
      `ctx` = `{doc, items, release, profile, fetchError, nowMs, tzName}`. */
  function statusStripModel(ctx, lang) {
    var c = ctx || {}, doc = c.doc || {}, profile = c.profile || {}, setup = doc.setup || {};
    var chips = [];
    // 자격 증명 — 비밀이 다 있고 다 검증됐을 때만 초록
    var latest = latestVerified(c.items);
    var required = isNum(setup.required) ? setup.required : null, verified = isNum(setup.verified) ? setup.verified : null;
    chips.push({
      code: "credentials", label: T(lang, "vstrip.label.credentials"),
      tone: setup.complete === true && required != null && verified != null && verified >= required && latest != null ? "ok" : "bad",
      text: T(lang, "vstrip.creds", {
        n: isNum(setup.present) ? setup.present : DASH, total: required != null ? required : DASH,
        clock: latest != null ? fmtClock(new Date(latest).toISOString(), c.tzName, c.nowMs) : DASH
      })
    });
    // 소스 — 행 넷의 판정을 그대로 쓴다(ok 가 아니면 빨강: 모르는 것도 초록은 아니다)
    var srcCtx = { nowMs: c.nowMs, fetchError: c.fetchError };
    chips.push({
      code: "source", label: T(lang, "vstrip.label.source"),
      tone: rowState("source", { doc: doc, nowMs: c.nowMs, fetchError: c.fetchError }) === "ok" ? "ok" : "bad",
      text: sourceHead(doc, srcCtx, lang).join(" · ")
    });
    // 스토어 — 최신 플랜이 읽은 두 스토어와 다음 빌드 번호. 플랜이 없거나 낡으면 빨강
    var release = c.release || {}, plan = release.plan || null, pdoc = planEntryDoc(plan);
    var parts = [], storeTone = "bad";
    if (plan == null || pdoc == null) parts.push(T(lang, "vstrip.store_none"));
    else {
      var store = pdoc.store && typeof pdoc.store === "object" ? pdoc.store : {};
      var play = store.play && typeof store.play === "object" ? store.play : {};
      parts.push(T(lang, "vstrip.store_ios", { name: store.asc_live || DASH, build: isNum(store.asc_live_build) ? store.asc_live_build : DASH }));
      parts.push(T(lang, "vstrip.store_play", { name: play.production_name || DASH, build: isNum(play.production) ? play.production : DASH }));
      if (isNum(pdoc.n)) parts.push(T(lang, "vstrip.store_next", { n: pdoc.n }));
      var maxAge = isNum(profile.plan_max_age_minutes) ? profile.plan_max_age_minutes * 60 : null;
      var stale = plan.stale === true || (maxAge != null && isNum(plan.age_seconds) && plan.age_seconds > maxAge);
      if (stale) parts.push(T(lang, "vstrip.store_stale", { age: fmtAgo(plan.age_seconds, lang) }));
      else storeTone = "ok";
    }
    chips.push({ code: "store", label: T(lang, "vstrip.label.store"), tone: storeTone, text: parts.join(" · ") });
    // 막힘 — 막힘도 경고도 없으면 칩 자체가 없다
    var blockers = pdoc && Array.isArray(pdoc.blockers) ? pdoc.blockers.length : 0;
    var warnings = pdoc && Array.isArray(pdoc.warnings) ? pdoc.warnings.length : 0;
    if (blockers > 0 || warnings > 0) {
      chips.push({ code: "blockers", label: "", tone: blockers > 0 ? "bad" : "ok",
        text: T(lang, "vstrip.blockers", { n: blockers, count: warnings }) });
    }
    var bad = chips.filter(function (chip) { return chip.tone === "bad"; }).length;
    return { tone: bad > 0 ? "bad" : "ok", bad: bad, chips: chips };
  }

  // ── W3 버전 페이지 본문 — 이전 버전 값으로 채워진 편집 칸 (워크플랜 §3.1 · §3.2 · R6) ──
  // 키와 차례는 서버 `release_state.PREFILL_KEYS` 와 **같아야 한다** — 하나라도 어긋나면 자동
  // 저장이 400 `listing_key` 를 받는다. 스크린샷·그래픽은 이번 범위에서 보기만이다(결정 Q8).
  var PREFILL_KEYS = {
    ios: ["subtitle", "promotional_text", "description", "keywords", "support_url", "marketing_url", "whats_new"],
    android: ["title", "short_description", "full_description", "whats_new"]
  };
  // 절 안의 그룹과 그 차례 — 심사 패널과 같다(항목 15). 읽기 전용 그룹 둘은 같은 코드를 쓴다.
  var VERSION_GROUPS = {
    ios: [{ key: "version_info", fields: ["subtitle", "promotional_text", "description", "keywords", "support_url", "marketing_url"] },
      { key: "whats_new", fields: ["whats_new"] }],
    android: [{ key: "store_listing", fields: ["title", "short_description", "full_description"] },
      { key: "release_notes", fields: ["whats_new"] }]
  };
  var LONG_FIELDS = { description: 1, full_description: 1, whats_new: 1, promotional_text: 1, keywords: 1 };
  var VERSION_SAVE_DEBOUNCE_MS = 800;   // 한 칸을 고치고 800 ms 조용하면 그 키만 보낸다(§3.2)

  /** 이 칸의 스토어 상한. `whats_new` 만 스토어마다 다르다(App Store 4000 · Play 500 — §3.1). */
  function fieldLimit(platform, key) {
    if (key === "whats_new") return NOTES_LIMIT[platform] || null;
    return FIELD_LIMITS[key] || null;
  }
  /** 비교용 정규화 — 서버 `release_state._norm` 과 **같은 규칙**이다: 양끝 공백 · CRLF → LF.
      이것이 어긋나면 화면의 «바뀜» 과 서버의 diff 가 갈라진다(줄끝만 달라도 고친 것이 된다). */
  function listingNorm(text) {
    return typeof text === "string" ? text.replace(/\r\n/g, "\n").trim() : "";
  }
  function listingPart(doc, platform) {
    var part = doc && typeof doc === "object" ? doc[platform] : null;
    return part && typeof part === "object" ? part : {};
  }
  /** 서버 `release_state.listing_diff` 의 웹 쪽 짝. 편집본에 **있는** 키만 보고, 정규화해서 같으면
      안 센다 — 그래서 prefill 값으로 되돌리면 diff 가 빈다(E10). `screenshots` 는 이전 문안이 그
      스토어를 알면 `same`, 모르면 `n/a`(웹 업로드는 범위 밖이라 편집본에 스크린샷이 없다). */
  function listingDiff(prefill, edited) {
    var fields = [], shots = {}, unchanged = 0;
    Object.keys(PREFILL_KEYS).forEach(function (platform) {
      var before = listingPart(prefill, platform), after = listingPart(edited, platform);
      PREFILL_KEYS[platform].forEach(function (key) {
        if (!Object.prototype.hasOwnProperty.call(after, key)) return;
        var old = typeof before[key] === "string" ? before[key] : null;
        var fresh = typeof after[key] === "string" ? after[key] : null;
        if (listingNorm(old) === listingNorm(fresh)) { unchanged++; return; }
        fields.push({ platform: platform, key: key, old: old, new: fresh });
      });
      shots[platform] = Object.keys(before).length ? "same" : "n/a";
    });
    return { fields: fields, screenshots: shots, changed: fields.length, unchanged: unchanged };
  }
  /** 칸 이름 — 문안 키는 심사 패널과 같은 이름이고, 릴리스 노트만 스토어마다 부르는 말이 다르다. */
  function fieldLabelKey(platform, key) {
    if (key === "whats_new") return platform === "ios" ? "version.field.whats_new" : "version.field.release_notes";
    return "review.field." + key;
  }
  /**
   * 칸 하나의 값과 **출처**(R6). 값은 편집본 → 이전 버전(prefill) → 파일(소개 자료 미리보기) →
   * 빈 값 차례로 고르고, 화면은 그중 무엇을 보이는지 말한다. `changed` 는 이전 버전 값과
   * **정규화해서** 다를 때만이다 — 되돌리면 칩도 diff 도 사라진다(E10).
   * `ctx` = `{prefill, edited, typed, file, remote}` — `typed` 는 이 브라우저가 친 값(저장에
   * 실패해도 화면에 남는다 · E7), `file` 은 `listingFields(listing)` 의 플랫폼별 값이다.
   */
  function versionFieldModel(platform, key, ctx, lang) {
    var c = ctx || {};
    var prefill = listingPart(c.prefill, platform), edited = listingPart(c.edited, platform);
    var typed = listingPart(c.typed, platform), file = listingPart(c.file, platform);
    var has = function (o, k) { return typeof o[k] === "string"; };
    var base = has(prefill, key) ? prefill[key] : null;
    var value, origin;
    if (has(typed, key)) { value = typed[key]; origin = "edited"; }
    else if (has(edited, key)) { value = edited[key]; origin = "edited"; }
    else if (base != null) { value = base; origin = "prefill"; }
    else if (has(file, key)) { value = file[key]; origin = "file"; }
    else { value = ""; origin = "empty"; }
    var changed = origin === "edited" && listingNorm(value) !== listingNorm(base);
    // 고친 값이 이전 버전과 같아졌으면 그것은 «이전 버전 그대로» 다 — 이름이 사실을 따라간다
    var source = changed ? "edited"
      : base != null ? "prefill"
        : has(file, key) && listingNorm(value) === listingNorm(file[key]) ? "file"
          : listingNorm(value) ? "edited" : "empty";
    var limit = fieldLimit(platform, key);
    return {
      platform: platform, key: key, id: "f-" + platform + "-" + key,
      label: T(lang, fieldLabelKey(platform, key)),
      value: value, prefill: base, source: source, sourceText: T(lang, "version.edit.source." + source),
      changed: changed, canRevert: changed, remote: !!(c.remote || {})[platform + "." + key],
      limit: limit, counter: fieldCounter(value, limit), multiline: !!LONG_FIELDS[key]
    };
  }
  /**
   * W3 본문 하나 — 절 둘(App Store · Google Play, 심사 패널과 같은 그룹 차례) · 칸마다 값과 출처 ·
   * 바뀐 칸 수 · 읽기 전용 이유. `ctx` = `{version, file, typed, remote, admin}`.
   * 절은 이 버전이 **이름을 가진 스토어**만 둔다(§11 · E25) — 한쪽만 만든 드래프트에 남의 칸을
   * 그리지 않는다. 이름을 둘 다 모르면(있을 수 없지만) 둘 다 둔다.
   */
  function versionPageModel(ctx, lang) {
    var c = ctx || {}, v = c.version && typeof c.version === "object" ? c.version : {};
    var closed = v.state === "submitted" || v.state === "discarded";
    var fctx = { prefill: v.prefill, edited: v.edited, typed: c.typed, file: c.file, remote: c.remote || {} };
    var platforms = Object.keys(PREFILL_KEYS).filter(function (p) {
      return typeof v[p + "_version"] === "string" && v[p + "_version"];
    });
    if (!platforms.length) platforms = Object.keys(PREFILL_KEYS);
    var shots = v.diff && typeof v.diff === "object" && v.diff.screenshots && typeof v.diff.screenshots === "object" ? v.diff.screenshots : {};
    var changed = 0, remote = 0;
    var sections = platforms.map(function (platform) {
      var groups = VERSION_GROUPS[platform].map(function (g) {
        return {
          key: g.key, label: T(lang, "review.group." + g.key),
          fields: g.fields.map(function (key) {
            var f = versionFieldModel(platform, key, fctx, lang);
            if (f.changed) changed++;
            if (f.remote) remote++;
            return f;
          })
        };
      });
      var same = shots[platform] === "same";
      return {
        platform: platform, label: T(lang, "review.section." + platform),
        version: v[platform + "_version"] || null, groups: groups,
        screenshots: { state: same ? "same" : "unknown", text: T(lang, same ? "version.edit.screenshots.same" : "version.edit.screenshots.unknown") }
      };
    });
    var readOnly = c.admin !== true ? "admin" : closed ? "closed" : null;
    return {
      platforms: platforms, sections: sections, changed: changed, remote: remote,
      editable: readOnly == null, readOnly: readOnly,
      readOnlyText: readOnly == null ? null
        : readOnly === "admin" ? T(lang, "version.edit.readonly.admin")
          : T(lang, "version.edit.readonly.closed", { state: T(lang, "version.state." + v.state) }),
      hasPrefill: !!(v.prefill && typeof v.prefill === "object"),
      prefillSource: v.prefill && typeof v.prefill === "object" && typeof v.prefill.source === "string" && v.prefill.source ? v.prefill.source : null,
      headText: T(lang, changed > 0 ? "version.edit.head_changed" : "version.edit.head", { n: changed })
    };
  }
  /** 자동 저장이 보내는 본문 — **바뀐 키만** 싣는다(§3.2 · AC-C6). `dirty` 는 `"<플랫폼>.<키>"`
      집합이고 값은 이 브라우저가 친 것이다. 보낼 것이 없으면 null 이라 부르지도 않는다. */
  function listingPutBody(typed, dirty) {
    var body = {}, any = false;
    Object.keys(dirty || {}).forEach(function (id) {
      if (!dirty[id]) return;
      var at = id.indexOf("."), platform = id.slice(0, at), key = id.slice(at + 1);
      if (!PREFILL_KEYS[platform] || PREFILL_KEYS[platform].indexOf(key) < 0) return;
      var value = listingPart(typed, platform)[key];
      if (typeof value !== "string") return;
      if (!body[platform]) body[platform] = {};
      body[platform][key] = value;
      any = true;
    });
    return any ? body : null;
  }
  /** 두 브라우저가 같은 드래프트를 고칠 때(E8) — 5초 폴링이 가져온 편집본이 우리가 마지막으로 본
      것과 다르면 그 칸이 «다른 곳에서 바뀜» 이다. 화면 값을 조용히 덮어쓰지 않기 위한 표시이고,
      우리가 방금 보낸 값이 그대로 돌아온 것은 남의 편집이 아니다. */
  function remoteListingEdits(seen, incoming, typed) {
    var out = {};
    Object.keys(PREFILL_KEYS).forEach(function (platform) {
      var was = listingPart(seen, platform), got = listingPart(incoming, platform), mine = listingPart(typed, platform);
      PREFILL_KEYS[platform].forEach(function (key) {
        var a = typeof was[key] === "string" ? was[key] : null;
        var b = typeof got[key] === "string" ? got[key] : null;
        if (listingNorm(a) === listingNorm(b)) return;
        if (typeof mine[key] === "string" && listingNorm(mine[key]) === listingNorm(b)) return;
        out[platform + "." + key] = true;
      });
    });
    return out;
  }
  /** 자동 저장 배지 — «저장하는 중» · «자동 저장 · 12s 전» · «저장 실패: …»(+ 다시 저장).
      시간은 준 만큼만 말한다(`at` 이 없거나 `nowMs` 를 모르면 나이를 안 그린다). */
  function saveBadge(save, lang, nowMs) {
    var s = save && typeof save === "object" ? save : {};
    if (s.state === "failed") {
      return { state: "failed", tone: "bad", retry: true, at: null,
        text: T(lang, "version.edit.save.failed", { detail: s.detail || DASH }) };
    }
    if (s.state === "saving") return { state: "saving", tone: "run", retry: false, at: null, text: T(lang, "version.edit.save.saving") };
    if (s.state === "saved") {
      var age = secondsSince(s.at, nowMs);
      return { state: "saved", tone: "ok", retry: false, at: s.at || null,
        text: age == null ? T(lang, "version.edit.save.saved_now") : T(lang, "version.edit.save.saved", { age: fmtCoarse(age) }) };
    }
    return { state: "idle", tone: "none", retry: false, at: null, text: T(lang, "version.edit.save.idle") };
  }

  // ── 심사 패널 본체 · Store 행 · Build·upload 행 (항목 5~24 · 28 · 36 · 40 · 42 · 46~49) ──
  // 서버 계약은 STORE-TAB-API-2(`GET …/release` · `POST …/release/plan|review|upload` ·
  // `GET …/release/listing` · `POST …/release/listing/validate`). 웹은 판정하지 않는다 — N · 판정 ·
  // 위반은 소비 레포 스크립트의 JSON 그대로다. rcm 코드에 특정 앱의 이름·경로·필드는 없다.
  var RELEASE_STATUS_TONE = { submitted: "ok", partial: "stale", noop: "na", failed: "bad" };
  var IOS_FIELDS = ["promotional_text", "description", "keywords", "support_url", "marketing_url", "subtitle"];
  var PLAY_FIELDS = ["title", "short_description", "full_description", "keywords", "support_url", "marketing_url", "subtitle"];
  // 스토어가 정한 글자 상한 — 프로젝트가 아니라 App Store Connect · Play Console 의 것이다
  var FIELD_LIMITS = { promotional_text: 170, description: 4000, keywords: 100, support_url: 255, marketing_url: 255,
    subtitle: 30, title: 30, short_description: 80, full_description: 4000 };
  var NOTES_LIMIT = { ios: 4000, android: 500 };
  var PLAY_ONLY = { title: 1, short_description: 1, full_description: 1 };
  var IOS_ONLY = { promotional_text: 1, keywords: 1, support_url: 1, marketing_url: 1, subtitle: 1 };
  var FIELD_ALIAS = { promotionaltext: "promotional_text", promo: "promotional_text", supporturl: "support_url", marketingurl: "marketing_url",
    name: "title", app_name: "title", appname: "title", shortdescription: "short_description", short: "short_description",
    fulldescription: "full_description", full: "full_description", whatsnew: "whats_new", whats_new: "whats_new",
    release_notes: "whats_new", releasenotes: "whats_new", changelog: "whats_new" };

  /** 판정 낱말 → 색(계약 §2). rcm 이 아는 몇 개만 색이고 나머지는 빨강 — 낱말은 그대로 보인다. */
  function verdictTone(word) {
    if (word == null || word === "") return "none";
    var w = String(word);
    if (w === "ready") return "ok";
    if (w === "already_submitted") return "na";
    if (w === "processing") return "running";
    if (/_unreadable$/.test(w)) return "stale";
    return "bad";
  }
  function planEntryDoc(entry) { return entry && entry.doc && typeof entry.doc === "object" ? entry.doc : null; }
  /** 닫을 수 없는 빨간 띠(항목 36): 어느 판정이든 `unsafe_release_type`, 또는 관측 `auto_release === true`. */
  function bannerDecision(release) {
    var r = release || {}, rv = r.review || {};
    var docs = [planEntryDoc(rv.plan), planEntryDoc(rv.result)];
    var version = r.plan && r.plan.build_name ? String(r.plan.build_name) : null;
    for (var i = 0; i < docs.length; i++) {
      var d = docs[i];
      if (!d) continue;
      if (d.build_name && !version) version = String(d.build_name);
      if (d.ios === "unsafe_release_type" || d.android === "unsafe_release_type") return { show: true, reason: "unsafe_release_type", version: version || DASH };
      if ((d.observed && d.observed.auto_release === true) || d.auto_release === true) return { show: true, reason: "auto_release", version: version || DASH };
    }
    return { show: false, reason: null, version: version || DASH };
  }
  /** 심사 플랜 항목의 형편: `ok`(성공 · 안 낡음 · plan_verdict ok) 아니면 이유 키. */
  function reviewPlanVerdict(entry, buildName) {
    var d = planEntryDoc(entry);
    if (!entry || entry.state !== "succeeded" || !d) return "plan_required";
    if (buildName != null && d.build_name != null && String(d.build_name) !== String(buildName)) return "plan_required";
    if (entry.stale === true) return "plan_stale";
    if (d.plan_verdict !== "ok") return "plan_blocked";
    return "ok";
  }
  /** 사람이 친 N 과 플랜의 N. 숫자 그대로의 글자여야 한다 — `"0181"` 도 `" 181"` 도 아니다(항목 28). */
  function nMatches(typed, n) {
    if (!isNum(n) || Math.floor(n) !== n) return false;
    return typeof typed === "string" && typed === String(n);
  }
  /** 빌드 번호 모드 — «자동»(플랜이 스토어에서 읽은 다음 번호를 그대로) 또는 «직접 입력». 기본은
   * 프로파일의 build_number_policy (manual → typed, 그 밖은 auto); 사람이 토글로 이번 화면만 바꾼다. */
  function nModeDefault(profile) { return profile && profile.build_number_policy === "manual" ? "typed" : "auto"; }
  function nModeOf(mode, profile) { return mode === "auto" || mode === "typed" ? mode : nModeDefault(profile); }
  /** 자동이면 플랜의 n 이 있을 때 통과, 직접이면 친 값이 n 과 글자 그대로 같아야 한다. 이유: n_unknown · n_mismatch. */
  function nReason(mode, typed, n) {
    if (!isNum(n) || Math.floor(n) !== n) return "n_unknown";
    if (mode === "auto") return null;
    return nMatches(typed, n) ? null : "n_mismatch";
  }
  /** 서버로 보내는 확인 값 — 자동은 "auto"(서버가 플랜의 n 을 채운다), 직접은 친 그대로. */
  function nSendValue(mode, typed) { return mode === "auto" ? "auto" : (typeof typed === "string" ? typed : ""); }
  function platformParam(platforms) {
    var p = platforms || {};
    if (p.ios && p.android) return "both";
    if (p.ios) return "ios";
    if (p.android) return "android";
    return null;
  }
  /**
   * Submit 활성 조건(항목 22·23·28 · 계약 §6). 이유는 전부 모아 준다(비활성 버튼은 이유를 쓴다).
   * ctx: {release, typedN, platforms:{ios,android}, managed, admin, token, busy}
   * 관리형 게시 체크는 이 렌더의 것만 본다 — 저장하지 않는다(결정 3).
   */
  function submitDecision(ctx) {
    ctx = ctx || {};
    var r = ctx.release || {}, reasons = [];
    if (bannerDecision(r).show) reasons.push("unsafe");
    if (!ctx.token) reasons.push("no_token");
    else if (!ctx.admin) reasons.push("admin");
    if (!platformParam(ctx.platforms)) reasons.push("no_platform");
    var plan = r.plan || null, planDoc = planEntryDoc(plan);
    if (!planDoc) reasons.push("no_plan");
    var pv = reviewPlanVerdict(r.review && r.review.plan, plan && plan.build_name);
    if (pv !== "ok") reasons.push(pv);
    var nr = nReason(nModeOf(ctx.nMode, ctx.profile), ctx.typedN, planDoc ? planDoc.n : null);
    if (nr) reasons.push(nr);
    if (ctx.platforms && ctx.platforms.android && ctx.managed !== true) reasons.push("managed_unconfirmed");
    if (ctx.busy) reasons.push("busy");
    return { enabled: reasons.length === 0, reasons: reasons };
  }
  /** `POST …/release/review` 본문. `confirmed-on` 은 이번 제출에서 체크했고 Play 가 들어갈 때만이다. */
  function reviewBody(mode, ctx) {
    ctx = ctx || {};
    var r = ctx.release || {}, plan = r.plan || {}, doc = planEntryDoc(plan) || {}, profile = ctx.profile || {};
    var submit = mode === "submit";
    var platform = platformParam(ctx.platforms) || "both";
    var managed = submit && ctx.managed === true && (platform === "both" || platform === "android");
    return {
      build_name: plan.build_name != null ? String(plan.build_name) : (doc.build_name != null ? String(doc.build_name) : ""),
      ref: profile.default_branch || "main",
      mode: submit ? "submit" : "plan",
      platform: platform,
      confirm_build_number: submit ? nSendValue(nModeOf(ctx.nMode, profile), ctx.typedN) : "",
      play_managed_publishing: managed ? "confirmed-on" : "not-checked",
      listing: ctx.listingFull ? "full" : "notes-only",
      phased: ctx.phased === false ? "0" : "1"
    };
  }
  /** 제출 결과(항목 40)가 지금 회차의 것인가 — 문서에 build_name 이 있으면 그것으로, 없으면 잡 순서로. */
  function resultIsCurrent(release) {
    var r = release || {}, rv = r.review || {}, res = rv.result, d = planEntryDoc(res);
    if (!res || !d) return false;
    var plan = r.plan || null;
    if (d.build_name != null && plan && plan.build_name != null) return String(d.build_name) === String(plan.build_name);
    if (plan && isNum(plan.job_id) && isNum(res.job_id)) return res.job_id > plan.job_id;
    return true;
  }
  /** 본체 머리의 필(항목 7·27·40): 왜 못 여는지, 또는 결과. `rows` 는 {setup, source, store, build} 의 색. */
  function panelPill(release, rows, releaseStatus) {
    rows = rows || {};
    if (releaseStatus === 404) return { code: "not_available", tone: "na" };
    if (bannerDecision(release).show) return { code: "unsafe_release_type", tone: "bad" };
    var r = release || {};
    if (resultIsCurrent(r)) {
      var st = String(planEntryDoc(r.review.result).overall_status || "");
      if (RELEASE_STATUS_TONE[st]) return { code: st, tone: RELEASE_STATUS_TONE[st] };
      return { code: "failed", tone: "bad" };
    }
    if (rows.setup === "bad") return { code: "secrets_expired", tone: "bad" };
    if (rows.source === "bad") return { code: "source_not_ready", tone: "bad" };
    if (rows.store === "bad") return { code: "plan_blocked", tone: "bad" };
    var up = planEntryDoc(r.upload);
    if (!up || up.status !== "success") return { code: "waiting_upload", tone: "na" };
    return { code: "not_submitted", tone: "none" };
  }
  /** 본체 펼침: 기억이 이기고, 아니면 네 행이 초록이고 결과가 없을 때만 펼친다(항목 7). */
  function panelOpen(pill, remembered, hasError) {
    if (hasError) return true;   // 심사 호출이 거절되면 접힌 본체 안에 숨지 않는다 — 그 렌더는 연다
    if (remembered === "open") return true;
    if (remembered === "closed") return false;
    return !!pill && pill.code === "not_submitted";
  }
  /** 현재/상한 세기(항목 11): 90% 넘으면 황토, 넘치면 빨강. 글자 수는 코드포인트로 센다. */
  function fieldCounter(text, limit) {
    var n = typeof text === "string" ? Array.from(text).length : 0;
    if (!isNum(limit) || limit <= 0) return { n: n, limit: null, tone: "none", text: String(n) };
    var tone = n > limit ? "bad" : n >= limit * 0.9 ? "warn" : "ok";
    return { n: n, limit: limit, tone: tone, text: n + "/" + limit };
  }
  function normField(key) {
    var k = String(key || "").toLowerCase().replace(/-/g, "_");
    var last = k.split(/[./]/).pop();
    return FIELD_ALIAS[last] || last;
  }
  function isKnownField(key) {
    var k = normField(key);
    return !!(FIELD_LIMITS[k] || PLAY_ONLY[k] || IOS_ONLY[k] || k === "whats_new" || k === "privacy_url");
  }
  function platformOfKey(key, bracket) {
    var s = String(bracket || key || "").toLowerCase();
    if (/(^|[\[./_-])(android|play)([\]./_-]|$)/.test(s)) return "android";
    if (/(^|[\[./_-])(ios|asc|apple|iphone|ipad)([\]./_-]|$)/.test(s)) return "ios";
    return null;
  }
  /**
   * 소개 자료 미리보기(항목 10·11·16·17·21) — `listing.preview` 는 프로젝트 스크립트의 줄이다.
   * `key: value` 꼴만 필드로 읽고(키의 마지막 조각이 이름, `ios.`·`android.`·`[play]` 가 플랫폼),
   * 플랫폼 없는 키는 그 스토어에만 있는 필드면 그쪽으로, 아니면 양쪽으로. 나머지 줄은 `other` 다.
   * diff 줄에 필드 이름이 보이면 `changed`. 아무것도 지어내지 않는다 — 없는 필드는 —.
   */
  function listingFields(listing) {
    var out = { ios: {}, android: {}, other: [], changed: {}, screenshotsChanged: false };
    var lines = listing && Array.isArray(listing.preview) ? listing.preview : [];
    var last = null, section = null;   // section: 「iOS (ko)」·「Android (ko-KR)」 같은 절 머리가 정한 플랫폼
    lines.forEach(function (raw) {
      var line = String(raw == null ? "" : raw);
      var head = /^\s*(iOS|Android|App Store|Google Play|Play)\b/i.exec(line);
      if (head && !/[:=]/.test(line)) { section = platformOfKey(head[1].replace(/\s+/g, "_")); last = null; return; }
      var m = /^\s*(?:\[([A-Za-z]+)\]\s*)?([A-Za-z][A-Za-z0-9_.\/-]*)\s*[:=]\s?(.*)$/.exec(line);
      if (!m) {
        // 「key   12자   value」 · 「key   value」 — 두 칸 이상 띄운 표 꼴. 아는 필드 이름일 때만.
        var t = /^\s*([A-Za-z][A-Za-z0-9_.\/-]*)\s{2,}(?:\d+\s*(?:자|chars?)\s+)?(.*)$/.exec(line);
        if (t && isKnownField(t[1])) m = [t[0], null, t[1], t[2].replace(/^\((?:비어 있음|empty|none)\)$/i, "")];
        else if (t) { out.other.push(line.trim()); last = null; return; }   // 표의 다른 행 — 앞 필드의 이어짐이 아니다
      }
      if (!m) {
        if (last && /^\s+\S/.test(line)) { last.target.forEach(function (t) { out[t][last.key] += "\n" + line.trim(); }); return; }
        if (line.trim()) out.other.push(line.trim());
        return;
      }
      var key = normField(m[2]), plat = platformOfKey(m[2], m[1]) || section;
      var targets = plat ? [plat] : PLAY_ONLY[key] ? ["android"] : IOS_ONLY[key] ? ["ios"] : ["ios", "android"];
      targets.forEach(function (t) { out[t][key] = m[3]; });
      last = { key: key, target: targets };
    });
    var diff = listing && Array.isArray(listing.diff) ? listing.diff : [];
    diff.forEach(function (raw) {
      var line = String(raw == null ? "" : raw).toLowerCase();
      Object.keys(FIELD_LIMITS).forEach(function (k) {
        // 낱말 단위다 — `subtitle` 이 `title` 을 바꾼 것으로 읽히면 안 된다
        var re = new RegExp("(^|[^a-z0-9])(" + k + "|" + k.replace(/_/g, "") + ")([^a-z0-9]|$)");
        if (re.test(line)) out.changed[k] = true;
      });
      if (/screenshot|image|graphic/.test(line)) out.screenshotsChanged = true;
    });
    return out;
  }
  /** 스크린샷을 경로로 가른다 — 못 가리면 `other`(양쪽 절이 «n files not sorted» 로 말한다). */
  function screenshotGroups(listing) {
    var out = { ios: [], android: [], other: [] };
    var list = listing && Array.isArray(listing.screenshots) ? listing.screenshots : [];
    list.forEach(function (s) {
      if (!s || typeof s.path !== "string" || !s.path) return;
      var p = platformOfKey(s.path);
      out[p || "other"].push(s);
    });
    return out;
  }
  /** 리뷰 정보 폴더(항목 14): 프로파일이 `kind: dir` 로 선언한 비밀의 파일마다 있음/없음. 값은 없다. */
  function reviewInfoModel(items) {
    var dirs = (items || []).filter(function (it) { return it && it.kind === "dir"; });
    if (!dirs.length) return null;
    var files = [];
    dirs.forEach(function (d) { dirFiles(d).forEach(function (f) { files.push({ name: f.name, present: f.present }); }); });
    var missing = files.filter(function (f) { return !f.present; }).length;
    return { name: dirs.map(function (d) { return d.name; }).join(" · "), files: files, complete: files.length > 0 && missing === 0, missing: missing };
  }
  /** 버전 띠(항목 8). 값은 마지막 plan.json · upload.json · listing 에서만 온다. */
  function versionStrip(release, listing, profile, lang, tzName, nowMs) {
    var r = release || {}, plan = r.plan || null, doc = planEntryDoc(plan) || {}, up = planEntryDoc(r.upload);
    var version = plan && plan.build_name != null ? String(plan.build_name) : doc.build_name != null ? String(doc.build_name) : DASH;
    var n = isNum(doc.n) ? doc.n : DASH;
    var notes = listing && listing.release_notes && typeof listing.release_notes === "object" ? listing.release_notes : null;
    var notesText = notes && typeof notes.text === "string" ? notes.text : null;
    return {
      version: version, build: n,
      buildNote: up && isNum(up.n) ? T(lang, "review.build.by_job", { id: isNum(r.upload.job_id) ? r.upload.job_id : DASH }) : T(lang, "review.build.not_uploaded"),
      listing: T(lang, "review.strip.listing_from", { ref: (profile && profile.listing && profile.listing.ref) || (profile && profile.default_branch) || "main", sha: listing && typeof listing.sha === "string" && listing.sha ? listing.sha.slice(0, 7) : DASH }),
      notesPath: notes && notes.path ? String(notes.path) : null,
      notesCounter: notesText != null ? fieldCounter(notesText, NOTES_LIMIT.android) : null,
      notesText: notesText,
      tag: up && up.tag ? String(up.tag) : null
    };
  }
  /** 심사 결과(항목 40) — 색 + 낱말 + 플랫폼별 status/reason + observed. 모르는 status 는 빨강. */
  function resultModel(entry, lang) {
    var d = planEntryDoc(entry);
    if (!d) return null;
    var status = String(d.overall_status || DASH);
    var plats = d.platforms && typeof d.platforms === "object" ? d.platforms : {};
    var observed = d.observed && typeof d.observed === "object" ? d.observed : {};
    var lines = Object.keys(plats).map(function (name) {
      var p = plats[name] && typeof plats[name] === "object" ? plats[name] : { status: String(plats[name]) };
      var text = T(lang, "review.result.platform", { name: name, status: String(p.status || DASH) });
      if (p.reason) text += " · " + T(lang, "review.result.reason", { reason: String(p.reason) });
      if (observed[name] != null) text += " · " + T(lang, "review.observed", { value: String(observed[name]) });
      return { name: name, status: String(p.status || DASH), text: text };
    });
    var extras = [];
    if (d.phased_release === true) extras.push(T(lang, "review.result.phased"));
    if (d.play_managed_publishing === "confirmed-on" || d.managed_publishing_confirmed === true) extras.push(T(lang, "review.result.managed_confirmed"));
    return { status: status, tone: RELEASE_STATUS_TONE[status] || "bad", platforms: lines, extras: extras, autoRelease: observed.auto_release === true || d.auto_release === true };
  }
  // 거부 문구의 상한 — 배지 한 줄에 들어가는 만큼이고, 넘으면 `truncate` 가 … 로 자른다.
  var REFUSAL_MAX = 120;
  // JSON 이 아닌 본문(프록시·게이트웨이의 HTML 오류 페이지)을 알아보는 자국. `call` 은 파싱에
  // 실패한 본문을 `{error: <원문>}` 으로 싸므로, 이 검사가 없으면 페이지 전체가 배지에 깔린다.
  var HTML_BODY_RE = /^\s*<|<\/?(?:!doctype|html|head|body|title)\b/i;
  /**
   * 409 등 서버의 거부 — 코드를 그대로 버튼 옆에 쓴다. 클라이언트가 돌아가지 않는다.
   *
   * 본문이 JSON 이 아니면(§16-2 · §17-13: 401 이 keep-alive 를 어긋내면서 돌아온 HTML 오류
   * 페이지 500자쯤이 그대로 저장 배지에 깔렸다) **상태 코드만** 말한다 — 화면을 밀어내는
   * 쪽지를 옮기지 않는다. JSON 이어도 `error` 는 한 줄로 접고 `REFUSAL_MAX` 에서 자른다.
   */
  function refusalText(res, lang) {
    var b = res && res.body && typeof res.body === "object" ? res.body : {};
    var code = b.code || b.error_code;
    var status = "http " + (res ? res.status : "?");
    if (code) return T(lang, "review.server_code", { code: String(code) });
    if (b.error != null && b.error !== "") {
      var raw = String(b.error);
      if (HTML_BODY_RE.test(raw)) return status;
      var line = raw.replace(/\s+/g, " ").trim();
      return line ? truncate(line, REFUSAL_MAX) : status;
    }
    return status;
  }
  /**
   * plan.json 의 스토어 값을 글자로 — 숫자·글자는 그대로, 객체(`{name, status, codes:[…]}` 같은 Play 트랙)는
   * `codes` 를 잇고, 없으면 name/status, 그것도 없으면 짧은 JSON. 절대 `[object Object]` 가 아니다. 없으면 —.
   */
  function storeValueText(v) {
    if (v == null || v === "") return DASH;
    if (typeof v !== "object") return String(v);
    if (Array.isArray(v)) return v.length ? v.map(storeValueText).join(", ") : DASH;
    if (Array.isArray(v.codes) && v.codes.length) return v.codes.map(storeValueText).join(", ");
    var bits = [v.version, v.name, v.build, v.status].filter(function (x) { return x != null && x !== "" && typeof x !== "object"; }).map(String);
    if (bits.length) return bits.join(" · ");
    var json;
    try { json = JSON.stringify(v); } catch (e) { json = "{…}"; }
    return json.length > 60 ? json.slice(0, 59) + "…" : json;
  }
  /**
   * Store 행(항목 6·42) — 색과 머리 조각과 본문. plan.json 은 서버가 읽어 `plan.doc` 으로 준다.
   * `planError`(«Refresh (release-plan)» 가 거절된 글자)가 있으면 그 렌더는 `bad` 고 머리의 마지막
   * 조각이 그 오류다(`error` 에도 따로 준다) — 행이 접혀 있어도(플랜이 없으면 회색으로 접힌다) 보인다.
   */
  function storeRowModel(release, releaseStatus, profile, lang, tzName, nowMs, planError) {
    var m = storeRowBase(release, releaseStatus, profile, lang, tzName, nowMs);
    if (planError != null && planError !== "") {
      m.error = T(lang, "store.plan_failed", { detail: String(planError) });
      m.head = m.head.concat([m.error]);
      m.state = "bad";
    }
    return m;
  }
  function storeRowBase(release, releaseStatus, profile, lang, tzName, nowMs) {
    var presets = profile && profile.presets ? profile.presets : {};
    if (!presets.plan) return { state: "na", head: [naRowText("store", profile, lang)], body: null };
    if (releaseStatus === 404 || !release) return { state: "na", head: [T(lang, "row.na.store")], body: null };
    var plan = release.plan;
    if (!plan) return { state: "na", head: [T(lang, "store.no_plan")], body: null };
    var head = [], st = plan.state;
    if (st === "running" || st === "queued" || st === "uploading" || st === "cancelling") return { state: "running", head: [T(lang, "store.head.plan_job", { id: plan.job_id, state: stateWord(st, lang) })], body: null };
    var doc = planEntryDoc(plan);
    if (!doc) {
      var why = plan.doc_error ? T(lang, "store.head.plan_unreadable", { id: plan.job_id }) : T(lang, "store.head.plan_job", { id: plan.job_id, state: stateWord(st, lang) });
      return { state: "bad", head: [why], body: null };
    }
    var store = doc.store && typeof doc.store === "object" ? doc.store : {};
    var sv = storeValueText;
    head.push(T(lang, "store.head.live", { version: sv(store.asc_live), build: sv(store.asc_live_build) }));
    if (store.asc_editing != null) head.push(T(lang, "store.head.editing", { version: sv(store.asc_editing) }));
    var play = store.play && typeof store.play === "object" && !Array.isArray(store.play) ? store.play : {};
    var tracks = Object.keys(play);
    head.push(tracks.length ? T(lang, "store.head.play", { track: tracks[0], build: sv(play[tracks[0]]) }) : T(lang, "store.head.play", { track: DASH, build: DASH }));
    head.push(T(lang, "store.head.next", { n: isNum(doc.n) ? doc.n : DASH }));
    var blockers = Array.isArray(doc.blockers) ? doc.blockers : [], warnings = Array.isArray(doc.warnings) ? doc.warnings : [];
    var age = isNum(plan.age_seconds) ? plan.age_seconds : (parseIso(plan.measured_at) != null && isNum(nowMs) ? Math.max(0, (nowMs - parseIso(plan.measured_at)) / 1000) : null);
    var state = "ok";
    if (st !== "succeeded" && st !== "failed") state = "bad";
    if (blockers.length) state = "bad";
    else if (plan.stale === true) state = "stale";
    if (doc.first_release === true) { head.push(T(lang, "store.head.first_release")); if (state === "ok") state = "stale"; }
    if (blockers.length) head.push(T(lang, "store.head.blockers", { n: blockers.length }));
    if (warnings.length) head.push(T(lang, "store.head.warnings", { n: warnings.length }));
    head.push(plan.stale === true ? T(lang, "store.stale_badge", { age: fmtAgo(age, lang) }) : T(lang, "store.head.plan_age", { age: fmtAgo(age, lang) }));
    var item = function (x) { return x && typeof x === "object" ? [x.code, x.text].filter(Boolean).join(" · ") : String(x); };
    return {
      state: state, head: head,
      body: {
        builds: [store.asc_live != null ? "App Store live " + sv(store.asc_live) + " (" + sv(store.asc_live_build) + ")" : null,
          store.asc_editing != null ? "App Store editing " + sv(store.asc_editing) : null].filter(Boolean),
        tracks: tracks.map(function (t) { return "Play " + t + " " + sv(play[t]); }),
        next: isNum(doc.n) ? String(doc.n) : DASH,
        measured: doc.measured_at ? fmtClock(String(doc.measured_at), tzName, nowMs) : DASH,
        blockers: blockers.map(item), warnings: warnings.map(item), firstRelease: doc.first_release === true, jobId: plan.job_id
      }
    };
  }
  /** 큐·최근 행을 id 로 — `/api/status` 의 모든 풀에서. 진행·추정은 여기서만 온다. */
  function rowsById(status) {
    var map = {};
    var pools = status && Array.isArray(status.pools) ? status.pools : [];
    pools.forEach(function (p) {
      ["queue", "recent"].forEach(function (k) { (Array.isArray(p[k]) ? p[k] : []).forEach(function (r) { if (r && isNum(r.id)) map[r.id] = r; }); });
    });
    return map;
  }
  /** 막대의 근거를 글자로(항목 46 · 계약 §6): 선언 단위 · 선언 스텝 · 시간(중앙값) · 없음. */
  function basisText(p, lang) {
    if (!p || p.basis === "none") return T(lang, "build.basis.none");
    if (p.basis === "sub") return T(lang, "build.basis.sub", { unit: p.unit });
    if (p.basis === "steps") return T(lang, "build.basis.steps");
    return T(lang, p.source === "preset" ? "build.basis.time_preset" : "build.basis.time", { dur: fmtDuration(p.expected) });
  }
  function barHeadText(p, lang) {
    if (!p || p.basis === "none" || !isNum(p.pct)) return T(lang, "pbar.none");
    if (p.basis === "sub") return T(lang, "pbar.sub", { percent: p.pct, done: p.done, total: p.total, unit: p.unit });
    if (p.basis === "steps") return T(lang, "pbar.steps", { percent: p.pct, done: p.done, total: p.total });
    return T(lang, timeKey(p.source), { percent: p.pct });
  }
  var JOB_MARK = { succeeded: { mark: "✓", tone: "ok" }, running: { mark: "▶", tone: "running" }, cancelling: { mark: "▶", tone: "running" },
    queued: { mark: "○", tone: "wait" }, uploading: { mark: "○", tone: "wait" }, failed: { mark: "✗", tone: "bad" }, timed_out: { mark: "✗", tone: "bad" },
    lost: { mark: "?", tone: "bad" }, cancelled: { mark: "□", tone: "na" } };
  /**
   * Build·upload 행의 세 층(항목 46~48): 긴 막대(근거 글자와 예상 완료) → «지금 하는 일» 한 줄 →
   * 항목 목록(✓ 초록 · ▶ 파랑 · 회색 waiting) + 도는 잡의 카드. 분모는 도는 잡의 것을 그대로
   * 쓴다(progress.sub → steps → 시간 → 빗금). `rows` 는 `rowsById(status)`.
   */
  function buildLayers(jobs, rows, lang, tzName, nowMs) {
    rows = rows || {};
    // status 잡(M5s §4.4)은 스토어를 읽기만 하고 자주 돈다 — 「지금 하는 일」도 작업 목록도 아니다
    var list = (Array.isArray(jobs) ? jobs : []).filter(function (j) { return j && isNum(j.id) && j.role !== "status"; }).slice().sort(function (a, b) { return a.id - b.id; });
    var running = list.filter(function (j) { return j.state === "running" || j.state === "cancelling"; });
    var cur = running.length ? running[running.length - 1] : null;
    var row = cur ? rows[cur.id] || null : null;
    var p = row ? overallProgress(row) : null;
    var bar = null;
    if (cur) {
      var est = row && row.estimate ? row.estimate : {};
      bar = { jobId: cur.id, role: cur.role || null, preset: cur.preset || DASH, progress: p, head: barHeadText(p, lang), basis: basisText(p, lang),
        startedAt: (row && row.started_at) || cur.started_at || null,
        finishes: est.finish_at && !est.overdue && !est.stuck ? T(lang, "build.finishes", { clock: fmtClock(est.finish_at, tzName, nowMs) }) : null };
    }
    var nowLine = null;
    if (cur) {
      var ph = row ? progressHead(row.progress, lang) : null;
      nowLine = T(lang, "build.now", { id: cur.id, preset: cur.preset || DASH }) + (ph ? " · " + ph : "");
    }
    var items = list.map(function (j) {
      var mk = JOB_MARK[j.state] || { mark: "·", tone: "na" };
      var r = rows[j.id] || null;
      var dur = null;
      var s = parseIso(j.started_at), e = parseIso(j.finished_at);
      if (s != null && e != null) dur = fmtDuration((e - s) / 1000);
      else if (s != null && (j.state === "running" || j.state === "cancelling") && isNum(nowMs)) dur = fmtDuration(Math.max(0, (nowMs - s) / 1000));
      var parts = ["#" + j.id + " " + (j.preset || DASH)];
      if (j.role && I18N.has("review.role." + j.role)) parts.push(T(lang, "review.role." + j.role));
      parts.push(mk.tone === "wait" ? T(lang, "build.item.waiting") : stateWord(j.state, lang));
      if (dur) parts.push(dur);
      return { id: j.id, preset: j.preset || DASH, role: j.role || null, state: j.state, mark: mk.mark, tone: mk.tone, text: parts.join(" · "), row: r, running: mk.tone === "running" };
    });
    // 이번 회차 = 마지막 플랜 잡부터. 그 앞은 「이전 작업」으로 접는다(50개가 다 펼쳐지면 소음이다).
    var cut = 0;
    items.forEach(function (it, i) { if (it.role === "plan") cut = i; });
    return { bar: bar, now: nowLine, items: items.slice(cut), older: items.slice(0, cut), current: cur };
  }
  /**
   * 역할 항목(`plan` · `review.plan` · `review.result` · `upload`)이 가리키는 잡이 **끝난** 때.
   *
   * 그 시각은 `release.jobs[]` 의 행에만 있다 — 서버의 `release_state.role_entry` 는
   * `{job_id, state, doc}`(+ plan 계열의 나이)만 만들고 `finished_at` 은 넣지 않는다.
   * 항목에서 바로 읽으면 언제나 undefined 라 그 시각이 화면에서 조용히 사라진다(§17-9).
   * 모르면 null — 화면이 — 를 그린다.
   */
  function roleFinishedAt(release, entry) {
    var id = entry && entry.job_id != null ? entry.job_id : null;
    if (id == null) return null;
    var rows = release && Array.isArray(release.jobs) ? release.jobs : [];
    for (var i = 0; i < rows.length; i++) {
      if (rows[i] && rows[i].id === id && rows[i].finished_at) return rows[i].finished_at;
    }
    return null;
  }
  // ── 스토어 심사 상태(M5s §4.4) — status 역할의 `status.json`. rcm 은 그리기만 한다: 8값으로
  //    맞추는 일은 프로젝트 스크립트가 하고, 목록에 없는 값은 unknown 으로 그린다. ──
  var STORE_CHECK_STATES = ["preparing", "waiting_for_review", "in_review", "approved", "rejected", "releasing", "released", "unknown"];
  var STORE_CHECK_TONE = { preparing: "na", waiting_for_review: "running", in_review: "running", approved: "ok", rejected: "bad",
    releasing: "running", released: "ok", unknown: "none" };
  var STORE_CHECK_WAITING = { queued: 1, uploading: 1, running: 1, cancelling: 1 };
  // 결과를 못 낸 조회. `exhausted`(반복을 다 씀)와 `expired`(시작 마감을 놓침)도 그렇다(M5s)
  var STORE_CHECK_FAILED = { failed: 1, timed_out: 1, lost: 1, exhausted: 1, expired: 1 };
  // 결과가 아닌 조회 — 모델의 `SCHEDULED_STATES | CHAIN_LINK_STATES` 와 같다(시험이 잠근다)
  var STORE_CHECK_NOT_A_RESULT = { scheduled: 1, retried: 1 };
  function storeCheckText(v) { return typeof v === "string" && v ? v : isNum(v) ? String(v) : DASH; }
  /**
   * 검토 패널의 「스토어 심사 상태」 모형. 프로파일에 `presets.status` 가 없으면 null(절이 없다).
   * `stale` 은 서버의 판정이고(`plan_max_age_minutes`), 판정이 없으면 낡은 것으로 본다. 나이는 서버가
   * `checked_at` 으로 잰 `age_seconds` 다. `checking` 은 아직 끝나지 않은 가장 새 status 잡이다.
   * `lastFailed` 는 가장 새 status 잡이 실패 · 시간 초과 · 유실 · 반복을 다 씀 · 만료로 끝났고
   * 그 잡이 지금 그리는 문서보다 새것일 때다 — 「새로 조회」가 실패해도 화면이 예전 상태를 아무 말
   * 없이 그리지 않게 한다. 문서를 쓴 잡이 성공하지 않았으면 `jobStateOk` 가 거짓이고
   * `jobStateText` 가 그 상태 낱말이다.
   */
  function storeCheckModel(release, profile, lang) {
    var presets = profile && profile.presets ? profile.presets : {};
    if (!presets.status) return null;
    var e = release && release.status && typeof release.status === "object" ? release.status : null;
    var doc = planEntryDoc(e);
    var platforms = ["ios", "android"].map(function (p) {
      var d = doc && doc[p] && typeof doc[p] === "object" ? doc[p] : null;
      var st = d && STORE_CHECK_STATES.indexOf(d.state) >= 0 ? d.state : "unknown";
      return { platform: p, state: st, tone: STORE_CHECK_TONE[st], text: T(lang, "store_check.state." + st),
        raw: d && typeof d.raw_state === "string" && d.raw_state ? d.raw_state : null,
        version: storeCheckText(d && d.version), build: storeCheckText(d && (p === "ios" ? d.build : d.version_code)) };
    });
    var checking = null, newest = null;
    (release && Array.isArray(release.jobs) ? release.jobs : []).forEach(function (j) {
      if (!j || j.role !== "status" || !isNum(j.id)) return;
      // 예약된 조회와 반복 사슬의 중간 시도(M5s)는 결과가 아니다 — 「가장 새 조회」로 치면 앞선
      // 실패 줄이 사라진다
      if (!STORE_CHECK_NOT_A_RESULT[j.state] && (!newest || j.id > newest.id)) newest = j;
      if (STORE_CHECK_WAITING[j.state] && (!checking || j.id > checking.id)) checking = { id: j.id, state: j.state };
    });
    var docJob = e && isNum(e.job_id) ? e.job_id : null;
    var lastFailed = newest && STORE_CHECK_FAILED[newest.state] && (docJob == null || newest.id > docJob)
      ? { id: newest.id, state: newest.state, text: stateWord(newest.state, lang) } : null;
    var jobStateOk = !e || e.state === "succeeded";
    return { present: !!e, jobId: docJob, jobState: e && e.state ? e.state : null,
      jobStateOk: jobStateOk, jobStateText: jobStateOk ? null : stateWord(e.state, lang), lastFailed: lastFailed,
      checkedAt: e && e.measured_at ? e.measured_at : null, age: e && isNum(e.age_seconds) ? fmtAgo(e.age_seconds, lang) : DASH,
      stale: !e || e.stale !== false, docError: e && typeof e.doc_error === "string" ? e.doc_error : null,
      platforms: platforms, checking: checking };
  }
  /** Build·upload 행(항목 5 · 26 · 38 · 49) — 색 · 머리 조각 · 세 층. */
  function buildRowModel(release, releaseStatus, profile, rows, lang, tzName, nowMs) {
    var presets = profile && profile.presets ? profile.presets : {};
    if (!presets.upload) return { state: "na", head: [naRowText("build", profile, lang)], layers: null, note: null };
    if (releaseStatus === 404 || !release) return { state: "na", head: [T(lang, "row.na.build")], layers: null, note: null };
    var plan = release.plan || null, doc = planEntryDoc(plan) || {};
    var version = plan && plan.build_name != null ? String(plan.build_name) : DASH;
    var n = isNum(doc.n) ? doc.n : DASH;
    var layers = buildLayers(release.jobs, rows, lang, tzName, nowMs);
    var head = [];
    if (layers.current) {
      head.push(T(lang, "build.head.version", { version: version, build: n }));
      head.push(T(lang, "build.head.stage", { role: layers.current.role && I18N.has("review.role." + layers.current.role) ? T(lang, "review.role." + layers.current.role) : layers.current.preset || DASH, id: layers.current.id }));
      if (layers.bar && layers.bar.progress && isNum(layers.bar.progress.pct)) {
        var pr = layers.bar.progress;
        head.push(isNum(pr.done) && isNum(pr.total) ? pr.done + "/" + pr.total : pr.pct + "%");
      }
      if (layers.bar && layers.bar.finishes) head.push(layers.bar.finishes);
      return { state: "running", head: head, layers: layers, note: null };
    }
    var up = release.upload || null, upDoc = planEntryDoc(up);
    if (up && (up.state === "lost")) return { state: "bad", head: [T(lang, "build.status.lost", { id: up.job_id, n: upDoc && isNum(upDoc.n) ? upDoc.n : n })], layers: layers, note: "lost" };
    if (up && (up.state === "failed" || up.state === "timed_out" || up.state === "cancelled")) return { state: "bad", head: [T(lang, "build.status.failed", { id: up.job_id, state: stateWord(up.state, lang) })], layers: layers, note: null };
    if (upDoc) {
      var upN = isNum(upDoc.n) ? upDoc.n : n;
      head.push(T(lang, "build.head.version", { version: version, build: upN }));
      var status = String(upDoc.status || "");
      head.push(I18N.has("build.status." + status) ? T(lang, "build.status." + status) : status || DASH);
      if (Array.isArray(upDoc.platforms) && upDoc.platforms.length) head.push(T(lang, "build.item.platforms", { names: upDoc.platforms.join(" + ") }));
      var fin = roleFinishedAt(release, up);
      if (fin != null) head.push(T(lang, "build.head.uploaded", { clock: fmtClock(fin, tzName, nowMs) }));
      head.push("#" + up.job_id);
      if (upDoc.tag) head.push(String(upDoc.tag));
      var st = status === "success" ? "ok" : status === "partial" ? "bad" : "na";
      return { state: st, head: head, layers: layers, note: null };
    }
    head.push(T(lang, "build.head.none"));
    if (upDoc && upDoc.tag) head.push(T(lang, "build.head.last", { tag: upDoc.tag }));
    return { state: "na", head: head, layers: layers, note: null };
  }
  // ── 릴리스 드라이버 스테퍼 · GitHub 카드 (항목 25 · 26 · 28 · 37~39, STORE-TAB-API-2 「Driver」) ──
  //
  // 웹은 판정하지 않는다(규칙 4): 단계는 드라이버가 찍은 줄에서 읽고, 종료 코드는 드라이버의 것 그대로다.
  // S2 는 사람 단계 — 서버가 `plan_n` 을 주고 종료 코드가 2 면 사람이 그 숫자를 다시 타이핑해야
  // `POST …/release/confirm` 이 나간다(항목 28). `mode=upload` 버튼은 이 PR 에 **일부러 없다** —
  // 드라이버의 S7 이 업로드 길이고, 따로 두는 업로드 버튼은 자기 N 대화상자가 필요한 별개 결정이다.
  var DRIVER_STAGES = ["S0", "S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8"];
  var STAGE_LINE = /stage\s+(S\d|DONE|BLOCKED_PR_CLOSED)\b/;
  var NEXT_STAGE_LINE = /다음 단계 (S\d)\b/;
  var PLAN_N_LINE = /plan:\s*N\s*=\s*(\d+)/;
  var VERSION_RE = /^\d+\.\d+\.\d+$/;
  /**
   * 드라이버가 지금 어느 단계인가. 규칙: 종료 코드 0 → DONE · 2 → S2(사람 단계) · 그 밖에는
   * `--status` 줄에서 `stage S<n>|DONE|BLOCKED_PR_CLOSED` 또는 `다음 단계 S<n>` 에 맞는 **마지막** 줄,
   * 없으면 로그 꼬리에서 같은 규칙. `last` 는 마지막으로 보인 S 단계(BLOCKED 가 어디서 막혔는지).
   */
  function driverStage(status, exit, log) {
    function scan(lines) {
      var found = null, lastS = null;
      (Array.isArray(lines) ? lines : []).forEach(function (raw) {
        var line = String(raw == null ? "" : raw);
        var m = STAGE_LINE.exec(line) || NEXT_STAGE_LINE.exec(line);
        if (!m) return;
        found = m[1];
        if (/^S\d$/.test(m[1])) lastS = m[1];
      });
      return { stage: found, last: lastS };
    }
    var s = scan(status), l = scan(log);
    var last = s.last || l.last;
    if (exit === 0) return { stage: "DONE", last: last, source: "exit" };
    if (exit === 2) return { stage: "S2", last: last, source: "exit" };
    if (s.stage) return { stage: s.stage, last: last, source: "status" };
    if (l.stage) return { stage: l.stage, last: last, source: "log" };
    return { stage: null, last: last, source: null };
  }
  var EXIT_TONE = { 1: "bad", 2: "human", 3: "lost", 4: "warn" };
  /**
   * 스테퍼 아홉 칸(항목 26). `driver` 는 `GET …/release/driver` 본문(404 면 ctx.status), ctx 는
   * `{status, lang, tzName, nowMs}`. 앞 단계 ✓ 초록 · 지금 ▶ 파랑 · 뒤 · 회색; 사람 단계는 황토 점선,
   * 실패는 ✗ 빨강, exit 3 은 ? 보라(재시도 없음), exit 4 는 ! 황토, PR 닫힘은 ! 황토.
   */
  function stepperModel(driver, ctx) {
    ctx = ctx || {};
    var lang = ctx.lang, nowMs = ctx.nowMs;
    var base = { available: true, configured: false, running: false, exit: null, stage: null, planN: null, version: DASH, items: [], head: "", headParts: [], tone: "na", dialog: false, log: [], idle: true, done: false, blocked: false, statusError: null, knowsV: false };
    if (ctx.status === 404) return Object.assign(base, { available: false, head: T(lang, "driver.na") });
    if (!driver || typeof driver !== "object") return Object.assign(base, { loading: true, head: T(lang, "driver.loading") });
    if (driver.configured === false) return Object.assign(base, { head: T(lang, "driver.not_configured") });
    var running = driver.running === true;
    var exit = !running && isNum(driver.exit_code) ? driver.exit_code : null;
    var log = (Array.isArray(driver.log_tail) ? driver.log_tail : []).map(function (l) { return String(l == null ? "" : l); });
    var planN = isNum(driver.plan_n) && Math.floor(driver.plan_n) === driver.plan_n ? driver.plan_n : null;
    if (planN == null) log.forEach(function (l) { var m = PLAN_N_LINE.exec(l); if (m) planN = parseInt(m[1], 10); });
    var parsed = driverStage(driver.status, exit, log);
    var stage = parsed.stage;
    if (!stage && running) stage = "S0";
    var version = driver.build_name != null && driver.build_name !== "" ? String(driver.build_name) : DASH;
    var idle = !running && exit == null;
    var done = stage === "DONE", blocked = stage === "BLOCKED_PR_CLOSED";
    var cur = DRIVER_STAGES.indexOf(blocked ? parsed.last : stage);
    var tone = running ? "running" : idle ? "na" : done ? "ok" : blocked ? "warn" : EXIT_TONE[exit] || "bad";
    var items = DRIVER_STAGES.map(function (id, i) {
      var label = T(lang, "driver.stage." + id), st, glyph, note = [];
      if (idle) { st = "todo"; glyph = "·"; }
      else if (done || (cur >= 0 && i < cur)) { st = "done"; glyph = "✓"; }
      else if (cur === i) {
        if (running) { st = "current"; glyph = "▶"; note.push(T(lang, "driver.item.current")); }
        else if (blocked) { st = "blocked"; glyph = "!"; note.push(T(lang, "driver.item.blocked")); }
        else if (exit === 2) { st = "human"; glyph = "▶"; note.push(T(lang, "driver.item.human")); }
        else if (exit === 3) { st = "unknown"; glyph = "?"; note.push(T(lang, "driver.item.unknown")); }
        else if (exit === 4) { st = "drift"; glyph = "!"; note.push(T(lang, "driver.item.drift")); }
        else { st = "failed"; glyph = "✗"; note.push(T(lang, "driver.item.failed")); }
      } else { st = "todo"; glyph = "·"; note.push(T(lang, "driver.item.waiting")); }
      if (id === "S1" && planN != null && st !== "todo") note.push(T(lang, "driver.item.n", { n: planN }));
      if (id === "S2" && st === "done" && planN != null) note.push(T(lang, "driver.item.n_confirmed", { n: planN }));
      if (id === "S2" && st === "todo") note.push(T(lang, "driver.item.human_ahead"));
      if ((id === "S6" || id === "S7") && st === "todo") note.push(T(lang, "driver.item.irreversible"));
      return { id: id, label: label, state: st, glyph: glyph, text: note.join(" · ") };
    });
    var stageLabel = cur >= 0 ? DRIVER_STAGES[cur] + " " + T(lang, "driver.stage." + DRIVER_STAGES[cur]) : null;
    var parts = [];
    if (idle) parts.push(T(lang, "driver.head.none"));
    else if (running) {
      parts.push(version);
      parts.push(T(lang, "driver.head.stage", { stage: stageLabel || DASH }));
      var started = parseIso(driver.started_at);
      if (started != null && isNum(nowMs)) parts.push(fmtDuration(Math.max(0, (nowMs - started) / 1000)));
      if (driver.started_by) parts.push(T(lang, "driver.head.by", { name: String(driver.started_by) }));
    } else if (done) parts.push(T(lang, "driver.head.done", { version: version }));
    else if (blocked) { parts.push(version); parts.push(T(lang, "driver.blocked")); }
    else if (exit === 1) { parts.push(version); parts.push(stageLabel ? T(lang, "driver.exit.1", { stage: stageLabel }) : T(lang, "driver.exit.1_nostage")); }
    else if (exit === 2) { parts.push(version); parts.push(planN != null ? T(lang, "driver.exit.2", { n: planN }) : T(lang, "driver.exit.2_unknown_n")); }
    else if (exit === 3) { parts.push(version); parts.push(T(lang, "driver.exit.3")); }
    else if (exit === 4) { parts.push(version); parts.push(T(lang, "driver.exit.4")); }
    else { parts.push(version); parts.push(T(lang, "driver.exit.other", { code: exit })); }
    var confirmed = driver.confirmed_n != null;
    var autoN = driver.auto_n === true;
    if (exit === 2 && autoN && planN != null) { parts.length = 0; parts.push(version); parts.push(T(lang, "driver.exit.2_auto", { n: planN })); }
    return {
      autoN: autoN,
      available: true, configured: true, loading: false, running: running, exit: exit, stage: stage, stageSource: parsed.source, planN: planN, version: version,
      items: items, head: parts.join(" · "), headParts: parts, tone: tone, idle: idle, done: done, blocked: blocked, log: log,
      // S2 의 N 대화상자(항목 28): 종료 코드 2 · plan_n 있음 · 아직 확인한 N 없음
      // «자동» 회차는 서버가 스스로 confirm 을 띄우므로 대화상자를 열지 않는다
      dialog: !running && exit === 2 && planN != null && !confirmed && !autoN,
      statusError: driver.status_error ? String(driver.status_error) : null,
      // 이 드라이버가 `V` 단계를 아는가(계약 §5 · E16). 서버가 `--status` 의 `stages:` 줄로만
      // 판단해 실어 준다 — 모르면 회차는 옛 인자로 돌고 시트가 «스킬을 다시 돌려라» 고 말한다.
      knowsV: driver.knows_version_stage === true,
      startedBy: driver.started_by ? String(driver.started_by) : null, startedAt: driver.started_at || null
    };
  }
  /** Build·upload 행의 색과 머리를 드라이버가 가져가는가 — 도는 중이거나 실패·대기·모름·드리프트일 때만. 끝난 회차(exit 0)는 upload.json 이 말한다. */
  function driverRow(model) {
    if (!model || !model.available || !model.configured || model.idle || model.done) return null;
    var state = model.running ? "running" : model.exit === 2 || model.exit === 4 || model.blocked ? "stale" : "bad";
    return { state: state, head: model.headParts.slice() };
  }
  /**
   * 어느 버튼이 열리는가(항목 35 · 계약 「Driver」) — 이유는 전부 모아 준다. Start · Confirm · Abort ·
   * Retry 는 admin, Rehearsal 은 클라이언트 토큰. ctx: {token, admin, busy, version, typedN, release,
   * releaseStatus, uploadPreset}. Retry 는 exit 1 뿐이다 — exit 3 은 결과를 모르니 다시 올리지 않는다.
   */
  function driverActions(model, ctx) {
    model = model || {}; ctx = ctx || {};
    var live = model.available === true && model.configured === true;
    function gate(admin) {
      var r = [];
      if (!ctx.token) r.push("no_token"); else if (admin && !ctx.admin) r.push("admin");
      if (ctx.busy) r.push("busy");
      return r;
    }
    var r = gate(true);
    if (!model.available) r.push("na"); else if (!model.configured) r.push("not_configured");
    else if (model.running) r.push("running");
    else if (model.exit === 2) r.push("awaiting_n");
    else if (model.exit === 3) r.push("result_unknown");
    if (!VERSION_RE.test(String(ctx.version == null ? "" : ctx.version))) r.push("version_pattern");
    var start = { enabled: !r.length, reasons: r, show: live && !model.running && model.exit !== 2 };
    r = gate(true);
    if (!model.dialog) r.push("no_dialog");
    else { var nr = nReason(nModeOf(ctx.nMode, ctx.profile), ctx.typedN, model.planN); if (nr) r.push(nr); }
    var confirm = { enabled: !r.length, reasons: r, show: model.dialog === true };
    r = gate(true);
    if (!model.running) r.push("not_running");
    var abort = { enabled: !r.length, reasons: r, show: live && model.running === true };
    r = gate(true);
    if (model.running) r.push("running"); else if (model.exit === 3) r.push("result_unknown"); else if (model.exit !== 1) r.push("not_failed");
    var retry = { enabled: !r.length, reasons: r, show: live && !model.running && model.exit === 1 };
    // 예행(업로드 없음) — 플랜의 N 이 confirm_build_number 로 간다. mode=upload 버튼은 없다.
    r = gate(false);
    var doc = planEntryDoc(ctx.release && ctx.release.plan);
    if (!doc || !isNum(doc.n)) r.push("no_plan");
    if (model.running) r.push("running");
    var rehearsal = { enabled: !r.length, reasons: r, show: !!ctx.uploadPreset && ctx.releaseStatus !== 404 && !!ctx.release };
    return { start: start, confirm: confirm, abort: abort, retry: retry, rehearsal: rehearsal };
  }
  /** `POST …/release/upload` 예행 본문 — 플랜의 build_name 과 N 그대로. */
  function rehearsalBody(release) {
    var plan = release && release.plan ? release.plan : {}, doc = planEntryDoc(plan) || {};
    return { mode: "rehearsal", build_name: plan.build_name != null ? String(plan.build_name) : (doc.build_name != null ? String(doc.build_name) : ""),
      confirm_build_number: isNum(doc.n) ? String(doc.n) : "" };
  }
  // ── 바텀시트 — 진행 · 남은 것 · 심사 제출 (워크플랜 §4 · 기획 R8~R12) ────────────────────
  //
  // 0.3.3 의 «최상단 큰 막대» 는 사라지고 그 이야기가 여기로 들어왔다(결정 Q6). 시트는 **버전
  // 페이지에만** 있고(R10), 접힌 머리 한 줄이 «심사 전에 남은 것» 을 말하며(R11), 회차·빌드·제출이
  // 도는 동안에는 그 한 줄에도 막대와 진행 정도가 보인다(R8). 펼치면 단계 · 남은 것 · 이전 버전과
  // 달라진 것 · 제출 조건이다(R12).
  //
  // **판정을 새로 만들지 않는다**: 제출 조건은 `submitDecision`, 보내는 본문은 `reviewBody`,
  // 단계는 `stepperModel`, 잡 층은 `buildLayers`, 문안 차이는 `listingDiff`(또는 서버가 준
  // `version.diff`) 그대로다. 두 벌이 되면 버튼과 이유가 갈라진다.
  var SHEET_STAGES = ["V"].concat(DRIVER_STAGES);   // V S0…S8 — 분모 10 (§4.1)
  // «남은 것» 한 줄의 무게. `bad` 와 `run` 은 제출을 닫고, `todo` 는 사람이 이번 제출에서 해야
  // 하는 것(관리형 게시)이며, `warn` 은 알리기만 한다(Play 그래픽 없음 · 옛 드라이버).
  var SHEET_BLOCKING = { bad: 1, run: 1 };
  // 업로드 잡이 이렇게 끝났으면 **빌드는 올라가지 않았다** — 그 잡이 쓴 `upload.json` 이 무슨
  // 말을 하든. 「남은 것」과 막대가 같은 이 표를 본다(§17-1).
  var SHEET_UPLOAD_BAD = { lost: 1, failed: 1, timed_out: 1, cancelled: 1 };
  // `submitDecision` 의 이유 열쇠 → 같은 뜻의 «남은 것» 코드. 두 이름이 한 줄을 두 번 쓰지 않게 한다.
  var SHEET_REASON_ALIAS = { no_plan: "plan_missing", plan_required: "plan_missing" };

  /** 이 버전이 «진행 중» 인가(§15) — 살아 있는 심사 작업 · 살아 있는 업로드 작업 · 이 버전의
      드라이버 회차. 셋 중 마지막 하나가 끝나야 «편집 중» 으로 내려온다. */
  function versionRunning(version, dm, layers) {
    var v = version || {};
    if (v.state === "running" || v.state === "creating") return true;
    if (layers && layers.current) return true;
    return !!(dm && dm.running === true && v.release_id != null);
  }
  /**
   * 단계 목록이 **미리 선언된 것**인가. 드라이버가 있으면 `V S0…S8` 열 칸이라 분모가 처음부터
   * 정해져 있다. 없으면 목록은 「지금까지 돈 작업」이라 **분모가 자라난다** — 그런 분모로
   * 퍼센트를 내면 첫 작업 하나가 끝난 순간 1/1 = 100% 가 된다. 그래서 선언이 없으면 숫자를
   * 내지 않는다(§17-1 · 「번호를 지어내지 않는다」).
   */
  function sheetStagesDeclared(dm) {
    return !!(dm && dm.available !== false && dm.configured === true);
  }
  /** 시트가 그리는 단계 칩. 드라이버를 쓰는 저장소는 `V S0…S8` 열 칸(V 는 버전 행이 만들어진
      순간 끝난 것이다 — 행이 곧 그 단계의 산출물이다). 드라이버가 없으면 이번 회차의 잡이
      곧 단계다(`buildLayers.items`) — 없는 단계를 지어내지 않는다. */
  function sheetStages(dm, version, layers, lang) {
    var v = version || {};
    var driverKnown = sheetStagesDeclared(dm);
    if (driverKnown) {
      var vDone = v.state != null && v.state !== "creating";
      var out = [{ id: "V", label: T(lang, "sheet.stage.V"), state: vDone ? "done" : "todo", text: "" }];
      (dm.items || []).forEach(function (it) {
        out.push({ id: it.id, label: it.label, state: it.state, text: it.text || "" });
      });
      return out;
    }
    return (layers && Array.isArray(layers.items) ? layers.items : []).map(function (it) {
      var state = it.tone === "ok" ? "done" : it.tone === "running" ? "current" : it.tone === "bad" ? "failed" : "todo";
      return { id: "#" + it.id, label: it.preset, state: state, text: it.text };
    });
  }
  /**
   * «심사 전에 남은 것» — 차례가 곧 중요도다(§4.1): 빌드 → 도는 중 → 플랜 → 빌드 번호 →
   * 관리형 게시 → 문안 → 스킬/드라이버 → 안전. 첫 항목이 접힌 머리에 나온다. 각 항목은
   * **고치는 곳**을 들고 있다(`fix.anchor` 는 이 페이지의 칸, `fix.route` 는 다른 화면).
   */
  function sheetRemaining(ctx, dm, layers, lang) {
    var version = ctx.version || {}, release = ctx.release || {}, choices = ctx.choices || {};
    var platforms = choices.platforms || {}, out = [];
    var toStatus = ctx.repo ? { route: storeHash(ctx.repo, "status"), anchor: null } : null;
    var planLink = ctx.repo ? { route: storeHash(ctx.repo, "status"), anchor: "[data-plan-review]" } : null;
    var add = function (code, severity, text, fix) { out.push({ code: code, severity: severity, text: text, fix: fix || null }); };
    var running = versionRunning(version, dm, layers);
    // 1 빌드 — 스토어에 올라간 빌드가 있어야 심사에 보낼 것이 있다
    var up = release.upload || null, upDoc = planEntryDoc(up);
    if (up && up.state === "lost") add("upload_lost", "bad", T(lang, "sheet.left.upload_lost", { id: up.job_id }), toStatus);
    else if (up && SHEET_UPLOAD_BAD[up.state]) {
      add("upload_failed", "bad", T(lang, "sheet.left.upload_failed", { id: up.job_id, state: stateWord(up.state, lang) }), toStatus);
    } else if (!upDoc || upDoc.status !== "success") {
      // 2 도는 중이면 그것이 곧 «빌드가 아직 없는 이유» 다(W4) — 두 줄로 나누지 않는다
      var stage = dm && dm.stage ? dm.stage : null;
      add("build_missing", running ? "run" : "bad",
        running ? T(lang, "sheet.left.build_running", { stage: stage || DASH }) : T(lang, "sheet.left.build_missing"),
        running ? { route: null, anchor: "#sheet-stages" } : toStatus);
    } else if (running) {
      // 무엇이 돌고 있는지 이름을 댄다 — 도는 잡을 알면 그 잡, 아니면 행에 붙은 것들(§15)
      var cur = layers && layers.current ? layers.current : null;
      var what = cur ? "#" + cur.id + " " + (cur.preset || DASH) : versionHolders(version, lang).join(" · ");
      add("round_running", "run", what
        ? T(lang, "sheet.left.round_running", { what: what })
        : T(lang, "sheet.left.round_running_plain"), { route: null, anchor: "#sheet-stages" });
    }
    // 3 심사 플랜 — 있어야 하고, 안 낡았어야 하고, 스스로 ok 라고 해야 한다(E17)
    var plan = release.plan || null, planDoc = planEntryDoc(plan);
    var buildName = version.build_name != null ? String(version.build_name) : (plan && plan.build_name != null ? String(plan.build_name) : null);
    var pv = reviewPlanVerdict(release.review && release.review.plan, buildName);
    if (!planDoc || pv === "plan_required") add("plan_missing", "bad", T(lang, "sheet.left.plan_missing"), planLink);
    else if (pv === "plan_stale") add("plan_stale", "bad", T(lang, "sheet.left.plan_stale", { age: fmtAgo(release.review.plan.age_seconds, lang) }), planLink);
    else if (pv === "plan_blocked") add("plan_blocked", "bad", T(lang, "sheet.left.plan_blocked"), planLink);
    // 4 빌드 번호 — 플랜의 n 뿐이다. 자동이면 플랜이 알아야 하고, 직접이면 글자 그대로 맞아야 한다(E21)
    var nr = nReason(nModeOf(choices.nMode, ctx.profile), choices.typedN, planDoc ? planDoc.n : null);
    if (nr === "n_unknown") add("n_unknown", "bad", T(lang, "sheet.left.n_unknown"), planLink);
    else if (nr === "n_mismatch") add("n_mismatch", "bad", T(lang, "sheet.left.n_mismatch", { n: planDoc.n }), { route: null, anchor: "#sheet-n" });
    // 5 관리형 게시 — 제출마다 사람이(E18: Play 를 끄면 이 줄이 사라진다)
    if (platforms.android && choices.managed !== true) {
      add("managed_unconfirmed", "todo", T(lang, "sheet.left.managed"), { route: null, anchor: "#sheet-managed" });
    }
    // 6 문안 — 상한을 넘긴 칸마다 한 줄, 그 칸으로 간다(E9 · AC-D9)
    (ctx.page && Array.isArray(ctx.page.sections) ? ctx.page.sections : []).forEach(function (s) {
      s.groups.forEach(function (g) {
        g.fields.forEach(function (f) {
          if (!f.counter || f.counter.tone !== "bad") return;
          add("listing_bad", "bad", T(lang, "sheet.left.listing_bad", { field: f.label, count: f.counter.text }), { route: null, anchor: "#" + f.id });
        });
      });
    });
    // 7 스킬이 모르는 입력 — 서버가 거절한 코드를 그대로 되풀이한다(E11). 막는 것이라 경고보다 앞이다
    if (ctx.refusal === "listing_json_unsupported") add("listing_unsupported", "bad", T(lang, "sheet.left.listing_unsupported"), null);
    if (ctx.refusal === "split_version_unsupported") add("split_unsupported", "bad", T(lang, "sheet.left.split_unsupported"), null);
    // 8 경고 둘 — Play 그래픽이 하나도 없다(스토어가 최종 판정이고 rcm 은 규격을 모른다) · V 단계를
    //   모르는 드라이버(E16). 막는 줄보다 **뒤**다: 차례가 곧 중요도인데(§4.1) 경고가 막는 줄을
    //   앞질러 접힌 머리에 나오면, 사람은 경고만 고치고 다시 막힌다(§17-6).
    var graphics = ctx.graphics || {};
    if (platforms.android && graphics.android === 0) {
      add("graphics_missing", "warn", T(lang, "sheet.left.graphics"), { route: null, anchor: '[data-group="graphics"]' });
    }
    if (dm && dm.configured === true && dm.knowsV === false) add("driver_no_v", "warn", T(lang, "sheet.left.driver_no_v"), null);
    // 9 안전 — 빨간 띠는 무엇으로도 못 넘는다(E19)
    if (bannerDecision(release).show) add("unsafe", "bad", T(lang, "sheet.left.unsafe"), toStatus);
    return out;
  }
  /**
   * 바텀시트 하나(§4.1). ctx:
   * `{version, release, driver(stepperModel), layers(buildLayers), profile, page(versionPageModel),
   *   graphics:{ios,android}, choices:{platforms, managed, listingFull, phased, nMode, typedN},
   *   token, admin, busy, refusal, repo, lang, nowMs, tzName}`.
   *
   * 되돌려 주는 것은 접힌 머리 한 줄 · 막대와 그 근거 · 단계 칩 · 남은 것 · 이전 버전과 달라진 것 ·
   * 제출 가능 여부와 이유 · 보낼 본문이다. 심사 제출만 다룬다 — 출시는 「출시 예약」 영역의 일이다.
   */
  function sheetModel(ctx) {
    ctx = ctx || {};
    var lang = ctx.lang, nowMs = ctx.nowMs;
    var version = ctx.version && typeof ctx.version === "object" ? ctx.version : {};
    var release = ctx.release && typeof ctx.release === "object" ? ctx.release : {};
    var dm = ctx.driver || {}, layers = ctx.layers || {}, choices = ctx.choices || {};
    var bar = layers.bar || null, jobP = bar && bar.progress ? bar.progress : null;
    var plan = release.plan || null, planDoc = planEntryDoc(plan) || {};
    var closed = version.state === "submitted" || version.state === "discarded";
    var running = versionRunning(version, dm, layers);
    var remaining = sheetRemaining(ctx, dm, layers, lang);
    var blocking = remaining.filter(function (r) { return SHEET_BLOCKING[r.severity]; });
    var decision = submitDecision({
      release: release, profile: ctx.profile, typedN: choices.typedN, nMode: choices.nMode,
      platforms: choices.platforms, managed: choices.managed, admin: ctx.admin, token: ctx.token, busy: ctx.busy
    });
    var canSubmit = !closed && decision.enabled && blocking.length === 0;
    // ── 단계와 막대 ────────────────────────────────────────────────────────
    var stages = sheetStages(dm, version, layers, lang);
    var live = dm.configured === true && !dm.idle && !dm.done && (dm.running || dm.exit != null || dm.blocked);
    var total = stages.length, done = 0, curIdx = -1;
    stages.forEach(function (it, i) { if (it.state === "done") done++; else if (it.state !== "todo" && curIdx < 0) curIdx = i; });
    var curStage = curIdx >= 0 ? stages[curIdx] : null;
    var stageLabel = curStage ? curStage.id + " " + curStage.label : null;
    var frac = jobP && isNum(jobP.pct) ? jobP.pct / 100 : 0;
    var upDoc = planEntryDoc(release.upload);
    // 빌드가 **정말** 올라갔는가 — `upload.json` 한 장으로는 모자란다. 그 문서는 잡이 끝나기
    // 전에 쓰였을 수도 있어서, 잡이 실패·유실로 끝나도 `status: "success"` 가 남아 있다(§17-1).
    // 문서와 잡의 상태가 **둘 다** 그렇다고 할 때만 「올라갔다」 고 말한다.
    var uploadLanded = !!(upDoc && upDoc.status === "success")
      && !(release.upload && SHEET_UPLOAD_BAD[release.upload.state]);
    var declared = sheetStagesDeclared(dm);
    var pct, basis;
    if (live && total) {
      // 0.3.3 의 막대와 같은 수식 — 분모만 9 에서 10(V 포함)으로 늘었다(§4.1)
      pct = Math.min(99, Math.round((done + (curIdx >= 0 ? frac : 0)) / total * 100));
      basis = T(lang, jobP && isNum(jobP.pct) ? "sheet.basis.stages_job" : "sheet.basis.stages", { total: total });
    } else if (version.state === "submitted") { pct = 100; basis = T(lang, "sheet.basis.submitted"); }
    else if (dm.done === true) { pct = 100; basis = T(lang, "sheet.basis.round_done"); }
    else if (layers.current) { pct = jobP && isNum(jobP.pct) ? jobP.pct : null; basis = bar ? bar.basis : T(lang, "build.basis.none"); }
    // 셀 수 있는 숫자만 쓴다 — 분모는 **선언된** 단계 수이고, 근거가 그 분모를 댄다
    else if (declared && total) { pct = Math.round(done / total * 100); basis = T(lang, "sheet.basis.stages", { total: total }); }
    // 셀 분모가 없으면 숫자도 없다(막대는 빗금) — 문장만 남긴다. 예전에는 여기서 `upload.json`
    // 한 장만 보고 99 를 지어냈고, 그 사이 «남은 것» 은 «업로드 실패» 라고 말해 한 화면이
    // 서로를 부정했다(§17-1). 이제 문장도 **잡의 상태**가 허락할 때만 나온다.
    else if (uploadLanded) { pct = null; basis = T(lang, "sheet.basis.uploaded"); }
    else { pct = null; basis = T(lang, "build.basis.none"); }
    var nowLine = layers.now || (live && !dm.running ? dm.headParts.slice(1).join(" · ") : null) || null;
    var started = parseIso(live ? dm.startedAt : (bar && bar.startedAt) || null);
    var elapsed = isNum(started) && isNum(nowMs) ? T(lang, "sheet.elapsed", { dur: fmtDuration(Math.max(0, (nowMs - started) / 1000)) }) : null;
    var finishes = bar && bar.finishes ? bar.finishes : null;
    // ── 색 ─────────────────────────────────────────────────────────────────
    var expired = version.expired === true || version.expiry_warned === true || version.expiry_warned === 1;
    var result = resultIsCurrent(release) ? resultModel(release.review.result, lang) : null;
    // 행 **자신의** 끝난 형편이 먼저다 — 실패한 행과 만료된 행은 회차가 돌고 있다고 해서
    // 숨겨지지 않는다(§17-8). 그 둘이 없을 때에만 회차가 색을 정한다.
    var tone;
    if (version.state === "submitted") tone = "done";
    else if (version.state === "discarded") tone = "expired";
    else if (bannerDecision(release).show) tone = "bad";
    else if (version.state === "failed") tone = "bad";
    else if (release.upload && release.upload.state === "lost") tone = "lost";
    else if (expired) tone = "expired";
    else if (live) tone = dm.running ? "running" : dm.exit === 2 ? (dm.autoN ? "running" : "human") : dm.blocked || dm.exit === 4 ? "warn" : dm.exit === 3 ? "lost" : "bad";
    else if (running) tone = "running";
    else if (uploadLanded && blocking.length === 0) tone = "ok";
    else tone = "new";
    // ── 접힌 머리 한 줄 ────────────────────────────────────────────────────
    // 머리는 **막는 것**을 먼저 댄다(§17-6): 경고 한 줄이 막는 줄을 가리면 사람은 경고만 고치고
    // 다시 막힌다. 막는 것이 없을 때에만 첫 줄(경고 · 사람이 할 것)을 말한다.
    var first = blocking.length ? blocking[0] : (remaining.length ? remaining[0] : null);
    var submittedAt = _sheetSubmittedAt(release, version);
    var statusLine;
    if (tone === "done") statusLine = T(lang, "sheet.head.done", { clock: submittedAt ? fmtClock(submittedAt, ctx.tzName, nowMs) : DASH });
    else if (tone === "expired") statusLine = T(lang, version.state === "discarded" ? "sheet.head.discarded" : "sheet.head.expired");
    else if (version.state === "failed") {
      // 실패한 행은 «원인 한 줄» 이다(§4.3 · §17-7) — 남은 것의 첫 줄이 아니라 행이 든 사유다
      statusLine = version.error ? T(lang, "version.row.error", { detail: truncate(_sheetOneLine(version.error), 120) })
        : first ? first.text : T(lang, "sheet.head.bad");
    } else if (tone === "running" || tone === "human" || tone === "warn" || tone === "lost" || (tone === "bad" && live)) {
      statusLine = [stageLabel ? T(lang, "sheet.stage_of", { stage: stageLabel, done: done, total: total, percent: pct != null ? pct : DASH }) : null,
        nowLine, elapsed, finishes].filter(Boolean).join(" · ");
      if (!statusLine) statusLine = first ? first.text : T(lang, "sheet.head.running");
    } else if (tone === "bad") statusLine = first ? first.text : T(lang, "sheet.head.bad");
    else if (tone === "ok") {
      statusLine = [T(lang, "sheet.head.ready"),
        release.review && release.review.plan ? T(lang, "sheet.head.plan_age", { age: fmtAgo(release.review.plan.age_seconds, lang) }) : null,
        isNum(planDoc.n) ? T(lang, "sheet.head.n", { n: planDoc.n }) : null].filter(Boolean).join(" · ");
    } else statusLine = T(lang, "sheet.head.remaining", { n: remaining.length, first: first ? first.text : DASH });
    // ── 이전 버전과 달라진 것 ───────────────────────────────────────────────
    var raw = version.diff && typeof version.diff === "object" && Array.isArray(version.diff.fields)
      ? version.diff : listingDiff(version.prefill, version.edited);
    var shots = raw.screenshots && typeof raw.screenshots === "object" ? raw.screenshots : {};
    var diff = {
      changed: raw.fields.length,
      fields: raw.fields.map(function (f) {
        return { platform: f.platform, key: f.key, label: T(lang, fieldLabelKey(f.platform, f.key)),
          old: f.old, new: f["new"], id: "f-" + f.platform + "-" + f.key,
          oldText: "− " + f.key + ": " + truncate(_sheetOneLine(f.old), 70),
          newText: "+ " + f.key + ": " + truncate(_sheetOneLine(f["new"]), 70) };
      }),
      screenshots: Object.keys(shots).map(function (p) {
        return T(lang, shots[p] === "same" ? "sheet.diff.shots_same" : "sheet.diff.shots_unknown", { store: T(lang, "review.section." + p) });
      }),
      noneText: T(lang, "sheet.diff.none")
    };
    // ── 보내는 것 ──────────────────────────────────────────────────────────
    var body = reviewBody("submit", {
      release: release, profile: ctx.profile, typedN: choices.typedN, nMode: choices.nMode,
      platforms: choices.platforms, managed: choices.managed, listingFull: choices.listingFull, phased: choices.phased
    });
    // 이름은 버전 행의 것이다 — 서버가 행의 이름과 다른 본문을 400 `build_name_mismatch` 로 거절한다
    if (version.build_name != null) body.build_name = String(version.build_name);
    var submitBody = Object.assign({ version_id: version.id != null ? version.id : null }, body);
    var sending = [
      isNum(planDoc.n) ? T(lang, "sheet.send.build", { n: planDoc.n }) : T(lang, "sheet.send.build_unknown"),
      T(lang, "review.targets." + (platformParam(choices.platforms) || "both")),
      T(lang, choices.listingFull ? "review.payload.full" : "review.payload.notes_only"),
      diff.changed ? T(lang, "sheet.send.edits", { n: diff.changed }) : T(lang, "sheet.send.no_edits"),
      T(lang, choices.phased === false ? "sheet.send.phased_off" : "sheet.send.phased_on")
    ];
    // 닫힌 이유는 **한 번씩만** 말한다. 남은 것에 이미 그 줄이 있으면 그 문장을 쓰고(«고치는
    // 곳» 까지 말하므로 더 낫다), 없는 것만 `submitDecision` 의 짧은 이유로 채운다.
    var reasons = [], texts = [], seen = {};
    blocking.forEach(function (r) { if (seen[r.code]) return; seen[r.code] = 1; reasons.push(r.code); texts.push(r.text); });
    decision.reasons.forEach(function (k) {
      var alias = SHEET_REASON_ALIAS[k] || k;
      if (seen[k] || seen[alias]) return;
      seen[k] = 1; reasons.push(k); texts.push(T(lang, "review.reason." + k));
    });
    return {
      tone: tone, closed: closed, running: running, expired: expired,
      head: {
        ver: versionTitle(version.ios_version, version.android_version),
        pill: T(lang, "sheet.pill." + tone), statusLine: statusLine,
        remainingCount: remaining.length, firstRemaining: first ? first.text : null,
        // 회차·빌드·제출이 도는 동안에는 접힌 한 줄에도 막대가 보인다(R8 · 결정 Q6)
        live: running || live || tone === "running", pct: pct
      },
      pct: pct, basis: basis, stages: stages, now: nowLine, elapsed: elapsed, finishes: finishes,
      remaining: remaining, diff: diff, sending: sending, result: result,
      canSubmit: canSubmit, reasons: reasons, reasonText: texts.join(" · "),
      managedShown: !!choices.platforms && choices.platforms.android === true,
      planN: isNum(planDoc.n) ? planDoc.n : null, nMode: nModeOf(choices.nMode, ctx.profile),
      submitBody: submitBody, policy: T(lang, "review.policy")
    };
  }
  /** diff 한 줄은 한 줄이다 — 「이 버전의 새로운 기능」은 여러 줄이라 그대로 두면 열이 무너진다. */
  function _sheetOneLine(v) { return v == null ? "" : String(v).replace(/\s+/g, " ").trim(); }
  /**
   * 제출 시각 — 심사 잡이 **끝난** 때. 모르면 null 이고 화면은 — 를 그린다(지어내지 않는다).
   * §17-9: 예전에는 `release.review.result.finished_at` 을 먼저 봤는데 서버는 그 열쇠를 보내지
   * 않아(§role_entry) 늘 «마지막 편집» 으로 떨어졌다 — 22:35 에 끝난 심사가 «제출됨 01:47».
   */
  function _sheetSubmittedAt(release, version) {
    var rv = release && release.review ? release.review : {};
    return roleFinishedAt(release, rv.result);
  }
  /** 친 N 과 드라이버의 plan_n — 글자 그대로 같아야 한다(nMatches). state: empty · ok · mismatch · unknown. */
  function confirmNDecision(typed, planN, mode) {
    if (!isNum(planN) || Math.floor(planN) !== planN) return { enabled: false, state: "unknown" };
    if (mode === "auto") return { enabled: true, state: "auto" };
    if (typeof typed !== "string" || typed === "") return { enabled: false, state: "empty" };
    return nMatches(typed, planN) ? { enabled: true, state: "ok" } : { enabled: false, state: "mismatch" };
  }
  /**
   * 플랜 대화상자의 버전 초깃값 — 첫 사용엔 플랜이 없어 build_name 을 물어야 한다(서버는 빈 build_name 을
   * 400 으로 거절한다). 순서: GitHub 카드의 최신 릴리스 태그(`prod/1.0.0-180` → `1.0.0`; 날짜가 가장 늦은
   * 것, 날짜가 없으면 첫 것) → 지난 플랜의 build_name(항목 그대로, 없으면 문서의 것) → "". 지어내지 않는다.
   */
  function planVersionGuess(release, github) {
    var tags = github && Array.isArray(github.tags) ? github.tags.filter(function (t) { return t && typeof t === "object" && t.name; }) : [];
    var best = null;
    tags.forEach(function (t) { var ms = parseIso(t.at); if (!best || (ms != null && (best.ms == null || ms > best.ms))) best = { name: String(t.name), ms: ms }; });
    if (best) { var m = /(\d+\.\d+\.\d+)/.exec(best.name); if (m) return m[1]; }
    var plan = release && release.plan ? release.plan : null, doc = planEntryDoc(plan);
    if (plan && plan.build_name != null && plan.build_name !== "") return String(plan.build_name);
    if (doc && doc.build_name != null && doc.build_name !== "") return String(doc.build_name);
    return "";
  }
  var PLAN_VERSION_RE = /^\d+\.\d+\.\d+$/;
  /** Source 행의 GitHub 카드(항목 25): 미러의 최근 다섯 커밋 · 태그(최신 표시) · PR 은 null 이면 «다음». */
  function githubCardModel(gh, status, ref, lang, tzName, nowMs) {
    if (status === 404) return { state: "na", text: T(lang, "github.na"), log: [], tags: [], prs: null };
    if (!gh || typeof gh !== "object") return { state: "loading", text: T(lang, "github.loading"), log: [], tags: [], prs: null };
    var log = (Array.isArray(gh.log) ? gh.log : []).filter(function (c) { return c && typeof c === "object"; }).slice(0, 5).map(function (c) {
      return { sha: String(c.sha || "").slice(0, 7), subject: String(c.subject || ""), author: String(c.author || ""), at: c.at ? fmtClock(String(c.at), tzName, nowMs) : DASH };
    });
    var tags = (Array.isArray(gh.tags) ? gh.tags : []).filter(function (t) { return t && typeof t === "object" && t.name; }).map(function (t) {
      return { name: String(t.name), at: t.at ? fmtClock(String(t.at), tzName, nowMs) : DASH, ms: parseIso(t.at), latest: false };
    });
    var best = -1;
    tags.forEach(function (t, i) { if (t.ms != null && (best < 0 || t.ms > tags[best].ms)) best = i; });
    if (best < 0 && tags.length) best = 0;
    tags.forEach(function (t, i) { t.latest = i === best; delete t.ms; });
    var prs = gh.prs == null ? null : (Array.isArray(gh.prs) ? gh.prs : []).filter(function (p) { return p && typeof p === "object"; }).map(function (p) {
      return { number: p.number != null ? p.number : DASH, title: String(p.title || ""), state: String(p.state || "") };
    });
    return { state: "ok", ref: ref || "main", log: log, tags: tags, prs: prs,
      prsText: prs == null ? T(lang, "github.prs_next") : prs.length ? null : T(lang, "github.none") };
  }
  /**
   * 서버 호출 한 곳. `fetchFn` 은 window.fetch 모양, `tokenFn` 은 지금 토큰(없으면 null)을 준다.
   * 모든 메서드가 `{ok, status, body}` 로 풀린다 — 404 도 던지지 않는다(프로파일 PR 이 없는 서버는
   * `/api/repos` 가 404 고, 그러면 탭이 없을 뿐이다). node 테스트는 fetchFn 을 스텁으로 준다.
   */
  function makeStoreApi(fetchFn, tokenFn) {
    function call(method, path, body, contentType) {
      var headers = {};
      var tok = tokenFn ? tokenFn() : null;
      if (tok) headers.Authorization = "Bearer " + tok;
      if (contentType) headers["Content-Type"] = contentType;
      return fetchFn(path, { method: method, headers: headers, body: body, cache: "no-store" }).then(function (r) {
        return r.text().then(function (text) {
          var parsed = null;
          try { parsed = text ? JSON.parse(text) : null; } catch (e) { parsed = { error: text }; }
          return { ok: !!r.ok, status: r.status, body: parsed };
        });
      });
    }
    var enc = encodeURIComponent;
    function base(repo) { return "/api/repos/" + enc(repo); }
    return {
      repos: function () { return call("GET", "/api/repos"); },
      repo: function (name) { return call("GET", base(name)); },
      secrets: function (name) { return call("GET", base(name) + "/secrets"); },
      // 값은 text/plain, 파일은 octet-stream, 폴더 안 파일은 `/secrets/<secret>/<file>`
      putSecret: function (name, secret, body, contentType, fileName) {
        var path = base(name) + "/secrets/" + enc(secret) + (fileName ? "/" + enc(fileName) : "");
        return call("PUT", path, body, contentType || "application/octet-stream");
      },
      verify: function (name, names) {
        return call("POST", base(name) + "/verify", JSON.stringify(names && names.length ? { names: names } : {}), "application/json");
      },
      fetchRemote: function (name) { return call("POST", base(name) + "/fetch", "{}", "application/json"); },
      // ── STORE-TAB-API-2 — 릴리스 상태 · 플랜 · 심사 · 업로드 · 소개 자료 · 드라이버 ──
      release: function (name) { return call("GET", base(name) + "/release"); },
      plan: function (name, body) { return call("POST", base(name) + "/release/plan", JSON.stringify(body || {}), "application/json"); },
      review: function (name, body) { return call("POST", base(name) + "/release/review", JSON.stringify(body || {}), "application/json"); },
      upload: function (name, body) { return call("POST", base(name) + "/release/upload", JSON.stringify(body || {}), "application/json"); },
      // 스토어 심사 상태 조회(M5s §4.4) — status 역할의 잡 하나. 스토어를 읽기만 한다
      checkStatus: function (name, body) { return call("POST", base(name) + "/release/status", JSON.stringify(body || {}), "application/json"); },
      // `build_name` 은 **이 화면이 보고 있는 버전**의 이름이다 — 안 주면 서버가 플랜의 이름으로
      // 릴리스 노트를 찾아, 1.2.0 드래프트에 1.1.1 의 노트가 «파일에서» 라는 꼬리표를 달고 뜬다(§17-14).
      listing: function (name, buildName) {
        return call("GET", base(name) + "/release/listing"
          + (buildName ? "?build_name=" + enc(String(buildName)) : ""));
      },
      listingFileUrl: function (name, path) { return base(name) + "/release/listing/file?path=" + enc(path); },
      validateListing: function (name, body) { return call("POST", base(name) + "/release/listing/validate", JSON.stringify(body || {}), "application/json"); },
      github: function (name) { return call("GET", base(name) + "/release/github"); },
      driver: function (name) { return call("GET", base(name) + "/release/driver"); },
      driverStart: function (name, body) { return call("POST", base(name) + "/release/start", JSON.stringify(body || {}), "application/json"); },
      driverConfirm: function (name, body) { return call("POST", base(name) + "/release/confirm", JSON.stringify(body || {}), "application/json"); },
      driverAbort: function (name, body) { return call("POST", base(name) + "/release/abort", JSON.stringify(body || {}), "application/json"); },
      driverRetry: function (name, body) { return call("POST", base(name) + "/release/retry", JSON.stringify(body || {}), "application/json"); },
      // ── 버전 드래프트 (워크플랜 §2.2). 상세만 5초로 폴링한다 — 하위 프로세스가 없는 넷이다 ──
      versions: function (name) { return call("GET", base(name) + "/release/versions"); },
      versionCreate: function (name, body) { return call("POST", base(name) + "/release/versions", JSON.stringify(body || {}), "application/json"); },
      version: function (name, id) { return call("GET", base(name) + "/release/versions/" + enc(String(id))); },
      // 자동 저장 — 고친 키만 싣는다. 응답이 `edited` · `diff` · `last_edit_at` 을 도로 준다.
      versionListing: function (name, id, body) {
        return call("PUT", base(name) + "/release/versions/" + enc(String(id)) + "/listing", JSON.stringify(body || {}), "application/json");
      },
      versionDiscard: function (name, id) { return call("DELETE", base(name) + "/release/versions/" + enc(String(id))); },
      // ── 출시 예약(M5s §4.5) — 출시로 가는 **유일한** 호출이다. plan 은 읽기만, release 는 admin ·
      //    사람이 친 번호 · 지금이나 정한 시각. 문은 전부 서버가 지킨다 ──
      golive: function (name, body) { return call("POST", base(name) + "/release/golive", JSON.stringify(body || {}), "application/json"); },
      cancelJob: function (id) { return call("POST", "/jobs/" + enc(String(id)) + "/cancel", "{}", "application/json"); }
    };
  }
  // ── 출시 예약(M5s §4.5 · 결정 216 · 218) ─────────────────────────────────────
  // 버전 페이지의 한 영역(`[data-golive-sheet]`)이다. `status.json` 이 그 플랫폼을 `approved` 라고
  // 말할 때만 열리고, 열면 읽기 전용 plan 을 먼저 돌린다. 출시는 사람이 고른 플랫폼 · 지금이나
  // 시각 · 친 빌드 번호로만 요청한다 — 번호를 대신 채우지 않는다.
  var GOLIVE_PLATFORMS = ["ios", "android"];
  /** golive.json 의 결과 낱말 → 색. 시도하지 않은 플랫폼(`reason: not_attempted`)은 실패가 아니다. */
  var GOLIVE_RESULT_TONE = { requested: "running", released: "ok", published: "ok", pending: "running", needs_login: "stale", failed: "bad", not_attempted: "na" };
  function goliveNames(version) {
    var v = version || {}, out = {};
    GOLIVE_PLATFORMS.forEach(function (p) { var n = v[p + "_version"]; if (n) out[p] = String(n); });
    return out;
  }
  /** 이 버전의 이름으로 `status.json` 이 그 플랫폼을 승인했다고 말하나. 다른 버전의 상태는 세지
      않는다(실패 쪽으로 닫힌다 — 이름이 없거나 다르면 승인이 아니다). */
  function goliveStatusApproved(release, version) {
    var names = goliveNames(version), entry = release && release.status, doc = planEntryDoc(entry), out = {};
    Object.keys(names).forEach(function (p) {
      var part = doc && doc[p] && typeof doc[p] === "object" ? doc[p] : null;
      out[p] = { state: part && typeof part.state === "string" ? part.state : null,
        approved: !!part && part.state === "approved" && String(part.version || "") === names[p] };
    });
    return out;
  }
  function goliveJobState(release, id) {
    var rows = release && Array.isArray(release.jobs) ? release.jobs : [];
    for (var i = 0; i < rows.length; i++) if (rows[i] && rows[i].id === id) return rows[i].state;
    return null;
  }
  /**
   * 출시 예약 영역의 모든 것 — 열 수 있나 · plan 의 형편 · 고를 수 있는 플랫폼 · 보낼 수 있나와 그
   * 이유 · 보낼 본문 · 예약 목록 · 마지막 결과. `ctx` = `{version, release, profile, form, admin,
   * canRelease, repo, token, maxAge}`. `form` = `{open, planJob, platform, when, at, typed}`(이 브라우저의 state).
   * `canRelease` 는 이 토큰이 이 저장소의 출시를 걸 수 있는가다(whoami `release`, M19 결정 809). 모르면
   * 거짓으로 둔다 — 서버가 문에서 다시 판정하지만 화면도 닫힌 쪽이다.
   */
  function goliveModel(ctx, lang) {
    var c = ctx || {}, v = c.version || {}, rel = c.release || {}, form = c.form || {};
    var names = goliveNames(v), plats = Object.keys(names);
    var build = v.build_name || names.ios || names.android || null;
    var presets = (c.profile && c.profile.presets) || {};
    var status = goliveStatusApproved(rel, v);
    var approvedNow = plats.filter(function (p) { return status[p].approved; });
    var m = { configured: !!presets.golive, build: build, platforms: plats, status: status, canOpen: false, openWhy: null };
    m.stateText = plats.map(function (p) {
      return T(lang, "golive.platform." + p) + " " + (status[p].state ? T(lang, I18N.has("golive.status." + status[p].state) ? "golive.status." + status[p].state : "golive.status.unknown") : DASH);
    }).join(" · ");
    if (!m.configured) m.openWhy = T(lang, "golive.na.role");
    else if (!rel.status) m.openWhy = T(lang, "golive.na.status");
    else if (!approvedNow.length) m.openWhy = T(lang, "golive.na.approved");
    else if (!c.token) m.openWhy = T(lang, "store.gate.no_token");
    else if (v.state === "discarded") m.openWhy = T(lang, "golive.na.discarded");
    m.canOpen = m.openWhy == null;
    // 고를 수 있는 것 — 승인된 플랫폼 하나씩, 둘 다 승인됐을 때만 both
    m.choices = plats.map(function (p) { return { value: p, enabled: status[p].approved }; });
    if (plats.length === 2) m.choices.push({ value: "both", enabled: approvedNow.length === 2 });
    var firstOk = m.choices.filter(function (x) { return x.enabled; })[0];
    m.platform = form.platform && m.choices.some(function (x) { return x.value === form.platform && x.enabled; }) ? form.platform : (firstOk ? firstOk.value : null);
    m.planBody = { version_id: v.id, mode: "plan", platform: plats.length === 2 ? "both" : (plats[0] || "both") };
    // plan — 이 버전 이름의 가장 최근 golive-plan.json. 보낸 plan 이 아직 문서를 안 남겼으면 «읽는 중»
    var gl = rel.golive || {}, entry = gl.plan || null, pdoc = planEntryDoc(entry);
    var mine = entry && entry.build_name === build ? entry : null;
    var waiting = form.planJob != null && (!entry || entry.job_id < form.planJob);
    var planJobState = waiting ? goliveJobState(rel, form.planJob) : null;
    var plan = { state: "none", text: T(lang, "golive.plan.none"), approved: {}, builds: {} };
    if (waiting && planJobState && TERMINAL[planJobState]) plan = { state: "failed", text: T(lang, "golive.plan.no_doc", { id: form.planJob, state: planJobState }), approved: {}, builds: {} };
    else if (waiting) plan = { state: "running", text: T(lang, "golive.plan.running", { id: form.planJob }), approved: {}, builds: {} };
    else if (mine && pdoc) {
      var parts = pdoc.platforms && typeof pdoc.platforms === "object" ? pdoc.platforms : {};
      plats.forEach(function (p) {
        var part = parts[p] && typeof parts[p] === "object" ? parts[p] : null;
        plan.approved[p] = !!part && part.approved === true;
        plan.builds[p] = part && typeof part.approved_build === "number" ? part.approved_build : null;
      });
      var detail = plats.map(function (p) {
        return T(lang, "golive.platform." + p) + " " + T(lang, plan.approved[p] ? "golive.plan.approved" : "golive.plan.not_approved")
          + (plan.builds[p] != null ? " · " + T(lang, "golive.plan.build", { n: plan.builds[p] }) : "");
      }).join(" · ");
      if (mine.state !== "succeeded") plan.state = "failed";
      else plan.state = mine.stale ? "stale" : "ok";
      plan.text = T(lang, "golive.plan." + plan.state, { id: mine.job_id, detail: detail, n: c.maxAge != null ? c.maxAge : DASH, state: mine.state });
    }
    m.plan = plan;
    // 예약 목록 — 이 버전 이름의 살아 있는 출시 잡(서버의 `golive_running` 과 같은 규칙)
    m.live = (Array.isArray(gl.live) ? gl.live : []).filter(function (r) { return r && r.build_name === build; });
    // 마지막 결과 — 이 버전 이름의 golive.json
    var res = gl.result || null, rdoc = planEntryDoc(res);
    m.result = null;
    if (res && rdoc && rdoc.build_name === build) {
      var rp = rdoc.platforms && typeof rdoc.platforms === "object" ? rdoc.platforms : {};
      m.result = { jobId: res.job_id, rows: Object.keys(rp).filter(function (p) { return GOLIVE_PLATFORMS.indexOf(p) >= 0; }).map(function (p) {
        var part = rp[p] && typeof rp[p] === "object" ? rp[p] : {};
        // 시도하지 않은 플랫폼은 「실패」가 아니라 「시도 안 함」이다(#252 검증 P2)
        var word = part.reason === "not_attempted" ? "not_attempted" : String(part.result || "");
        return { platform: p, word: word, tone: GOLIVE_RESULT_TONE[word] || "bad", reason: part.reason || null, raw: part.raw_state || null,
          text: T(lang, "golive.platform." + p) + " " + (I18N.has("golive.result." + word) ? T(lang, "golive.result." + word) : word || DASH) };
      }) };
      m.result.login = m.result.rows.some(function (r) { return r.word === "needs_login"; });
    }
    // 보낼 수 있나 — 이유는 하나만, 먼저 막히는 것부터
    var chosen = m.platform === "both" ? plats.slice() : (m.platform ? [m.platform] : []);
    var typed = typeof form.typed === "string" ? form.typed.trim() : "";
    var builds = chosen.map(function (p) { return plan.builds[p]; });
    var why = null;
    if (!c.admin && !c.canRelease) why = T(lang, "golive.why.grant", { repo: c.repo != null ? c.repo : DASH });
    else if (!m.platform) why = T(lang, "golive.na.approved");
    else if (m.live.length) why = T(lang, "golive.why.running", { id: m.live[0].job_id });
    else if (plan.state !== "ok") why = T(lang, plan.state === "stale" ? "golive.why.stale" : "golive.why.plan");
    else if (chosen.some(function (p) { return !plan.approved[p]; })) why = T(lang, "golive.why.blocked", { names: chosen.filter(function (p) { return !plan.approved[p]; }).map(function (p) { return T(lang, "golive.platform." + p); }).join(", ") });
    else if (chosen.length > 1 && builds[0] !== builds[1]) why = T(lang, "golive.why.split");
    else if (!/^[0-9]+$/.test(typed)) why = T(lang, "golive.why.n");
    else if (builds[0] == null || parseInt(typed, 10) !== builds[0]) why = T(lang, "golive.why.n_mismatch");
    else if (form.when === "at" && !form.at) why = T(lang, "golive.why.at");
    m.why = why;
    m.can = why == null;
    m.body = null;
    if (m.can) {
      m.body = { version_id: v.id, mode: "release", platform: m.platform, confirm_build_number: typed };
      if (form.when === "at") m.body.start_at = String(form.at);
    }
    m.goLabel = T(lang, form.when === "at" ? "golive.go.at" : "golive.go.now");
    return m;
  }
  /**
   * 출시 요청이 거절됐을 때 저장한 토큰을 어떻게 하나(M19 결정 809 · 824). 401 은 토큰이 죽었다는
   * 답이라 잊는다(`"forget"`). 403 은 이 토큰에 이 저장소의 출시 권한이 없다는 답이라 토큰은 두고
   * 권한(whoami)만 다시 읽는다(`"reread"`). 그 밖(409 · 400 · 네트워크)은 토큰과 상관없다(`"none"`).
   */
  function goliveRefusalAction(status) {
    if (status === 401) return "forget";
    if (status === 403) return "reread";  // mutcheck: m19-web-403-drops-token
    return "none";
  }
  /**
   * whoami 답의 `release`(이 토큰이 출시를 걸 수 있는 저장소 이름들, M19 결정 799 · 809). 배열일 때만 그 안의
   * 문자열을 읽는다. 키가 없거나(옛 서버) 다른 꼴이면 모름(`null`)이고 모름은 닫힌 쪽이다.
   */
  function goliveReleaseOf(me) {
    return me && Array.isArray(me.release) ? me.release.filter(function (r) { return typeof r === "string"; }) : null;  // mutcheck: m19-web-whoami-release-opens
  }
  /** admin 이거나 `release` 에 이 저장소 이름이 글자 그대로 있으면 보낼 수 있다(결정 796 · 809). */
  function goliveCanRelease(admin, release, repo) {
    return admin === true || (release || []).indexOf(repo) >= 0;
  }

  // ═══════════════════════════════════════════════════════════════════════════
  // 근처 기기 탭 — 순수 함수 (docs/m5w-workplan.md §4.6 · §4.7). 서버 계약은 admin 라우트
  // `GET /pair/nearby` · `POST /pair/nearby/search` 와 `POST /pair` 의 `knock_id` · `code` 다.
  // 코드는 대화상자 입력칸에만 잠깐 있고 보내자마자 비운다 — state · 저장소 · URL 어디에도 없다(LF5).
  // ═══════════════════════════════════════════════════════════════════════════
  var NEARBY_REFRESH_MS = 5000;        // 탭이 보이는 동안 목록을 다시 읽는 간격(§4.6 「갱신」)
  var NEARBY_WINDOW_POLL_MS = 2000;    // 창을 연 뒤 `GET /pair` 를 읽는 간격(§4.6 「창 상태」)
  var NEARBY_SEARCH_POLL_MS = 1000;    // 검색이 끝날 때까지 목록을 읽는 간격(§4.6 「머리」)
  // 읽기가 연달아 실패하면 간격을 늘린다 — 둘까지는 보통 간격, 그 뒤 두 배씩, 상한까지
  var NEARBY_REFRESH_MAX_MS = 60000;
  var NEARBY_WINDOW_POLL_MAX_MS = 30000;
  var NEARBY_BACKOFF_FREE = 2;
  // 답이 오지 않는 요청을 끝내는 시간 — 읽기(목록 · 창)는 짧게, 쓰기(검색 · 연결 · 취소 · 삭제)는 넉넉히.
  // 연결은 서버가 코드 키를 만드느라(scrypt) 읽기보다 오래 걸릴 수 있다
  var NEARBY_READ_TIMEOUT_MS = 10000;
  var NEARBY_WRITE_TIMEOUT_MS = 30000;
  // 결과를 모르는 연결 뒤, 보낸 때(서버 시계)보다 이만큼 앞서 연 창까지 이 보내기의 창으로 본다 —
  // 시계 차이는 `/api/status` 한 번으로 재서 몇 초 어긋날 수 있다
  var NEARBY_OPEN_SLACK_MS = 5000;
  var NEARBY_HIDDEN_KEY = "rcm.nearby.hidden";   // 이 브라우저에서 숨긴 knock id(§4.7 「웹」)
  var NEARBY_HIDDEN_MAX = 32;
  var NEARBY_ERROR_MAX = 200;          // 화면에 보이는 서버 오류의 앞 글자 수
  var NEARBY_CHANGED_FIELDS = ["name", "os", "version", "role", "addr"];   // `changed_since_first` 의 순서
  // 창 줄이 아는 상태 — 서버의 open · used · closed 와 이 페이지가 붙이는 gone · unknown
  var NEARBY_WINDOW_STATES = ["open", "used", "closed", "gone", "unknown"];
  // `core/pairing.py` 와 같은 꼴 — 코드는 base32 알파벳 10자, 이름 · 풀은 `PAIR_NAME_RE`
  var PAIR_CODE_ALPHABET = "ABCDEFGHIJKLMNOPQRSTUVWXYZ234567";
  var PAIR_CODE_LENGTH = 10;
  var PAIR_NAME_RE = /^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$/;
  var KNOCK_ID_RE = /^[0-9a-f]{32}$/;

  /** 빈 칸은 `—` — null · 빈 글이 `null` · `undefined` 로 새지 않는다(LF41). */
  function nbCell(v) {
    return v == null || v === "" ? DASH : String(v);   // mutcheck: nearby-null-cell-not-dash
  }
  /** 사람이 친 코드 — 대문자로, `-` 와 공백을 뺀다. 0→O 같은 바꿈은 하지 않는다(`normalize_pair_code`). */
  function nearbyNormalizeCode(text) {
    return String(text == null ? "" : text).toUpperCase().replace(/[-\s]/g, "");
  }
  /** 정규화한 코드가 10자 base32 알파벳인가(`pair_code_shape_ok`). */
  function nearbyCodeOk(code) {
    if (typeof code !== "string" || code.length !== PAIR_CODE_LENGTH) return false;
    for (var i = 0; i < code.length; i++) if (PAIR_CODE_ALPHABET.indexOf(code.charAt(i)) < 0) return false;
    return true;
  }
  /** 기기 이름을 토큰 이름 꼴로 — `clean_pair_label` 과 같은 규칙. 남는 글자가 없으면 빈 글. */
  function nearbyCleanLabel(name) {
    return String(name == null ? "" : name).replace(/[^A-Za-z0-9._-]/g, "-").replace(/^[._-]+/, "").slice(0, 64);
  }
  /** 이 페이지의 주소에서 코드와 admin 토큰이 평문 망을 지나는가 — `cli._pair_host_kind` 와 같은 규칙
      (F38): https · 루프백 · Tailscale 100.64.0.0/10 은 아니고, 그 밖의 IP 와 이름은 그렇다. 못 읽는
      주소는 이름으로 본다(경고한다). */
  function nearbyPlainWarning(href) {
    var u;
    try { u = new URL(String(href)); } catch (e) { return true; }   // mutcheck: nearby-plain-warning-off
    if (u.protocol === "https:") return false;
    var host = u.hostname.toLowerCase().replace(/^\[|\]$/g, "").replace(/\.$/, "");
    if (host === "localhost" || /\.localhost$/.test(host)) return false;
    var v4 = host;
    var mapped = /^::ffff:(.+)$/.exec(host);
    if (mapped) {
      var hex = /^([0-9a-f]{1,4}):([0-9a-f]{1,4})$/.exec(mapped[1]);
      v4 = hex ? [parseInt(hex[1], 16) >> 8, parseInt(hex[1], 16) & 255, parseInt(hex[2], 16) >> 8, parseInt(hex[2], 16) & 255].join(".") : mapped[1];
    }
    if (host === "::1") return false;
    var o = /^(\d{1,3})\.(\d{1,3})\.(\d{1,3})\.(\d{1,3})$/.exec(v4);
    if (o) {
      var a = +o[1], b = +o[2];
      if (a === 127) return false;
      if (a === 100 && b >= 64 && b <= 127) return false;
    }
    return true;
  }
  /** 안내 문장에 넣을 이 서버의 URL — 페이지가 루프백으로 열렸으면 다른 기기가 쓸 수 없으니 `<URL>`. */
  function nearbyServerUrlHint(href) {
    var u;
    try { u = new URL(String(href)); } catch (e) { return "<URL>"; }
    var host = u.hostname.toLowerCase().replace(/^\[|\]$/g, "");
    if (host === "localhost" || /\.localhost$/.test(host) || /^127\./.test(host) || host === "::1") return "<URL>";
    return u.origin;
  }
  /** 머리의 검색 상태(§4.6 「머리」). 실패는 실패 문장과 error · hint 이고 「0대」가 아니다(LF13, PLAN
      fail-open). 성공이면 이 페이지가 그리는 줄 수. 문서를 못 읽었으면 모른다(`—`). */
  function nearbySearchLine(doc, lang, tzName, nowMs) {
    if (!doc || typeof doc !== "object") return { state: "unknown", text: DASH, hint: null, at: null };
    var s = doc.search;
    if (!s) return { state: "never", text: T(lang, "nearby.search.never"), hint: null, at: null };
    if (s.running === true) return { state: "running", text: T(lang, "nearby.searching"), hint: null, at: null };
    var at = s.finished_at ? fmtClock(s.finished_at, tzName, nowMs) : null;
    if (s.ok === false) {   // mutcheck: nearby-failed-drawn-as-empty
      return { state: "failed", text: T(lang, "nearby.search.failed", { error: nbCell(s.error) }), hint: s.hint || null, at: at };
    }
    if (s.ok !== true) return { state: "unknown", text: DASH, hint: null, at: at };
    var n = Array.isArray(doc.devices) ? doc.devices.length : null;
    if (n == null) return { state: "unknown", text: DASH, hint: null, at: at };
    return { state: "done", text: T(lang, "nearby.search.found", { n: n }), hint: null, at: at };
  }
  /** 빈 목록 꼬리말(§4.6, LF19 · LF77). 광고가 꺼져 있으면 그 줄이 맨 앞이다. */
  function nearbyEmptyHints(doc, lang, url) {
    var out = [];
    var adv = doc && doc.advertise;
    if (adv && adv.on === false) out.push(T(lang, "nearby.empty.advertise_off", { text: url }));
    out.push(T(lang, "nearby.empty.network"));
    out.push(T(lang, "nearby.empty.knock"));
    out.push(T(lang, "nearby.empty.wsl", { text: url }));
    return out;
  }
  /** 빈 목록 자리에 그릴 것 — 「기기 없음」 문장과 꼬리말. 검색이 실패했으면(문서의 `search.ok`
      false 거나 검색 요청 자체가 실패) null: 실패 머리줄만 남고 「기기 없음」 · 「망을 확인」 을
      말하지 않는다(실패를 빈 결과로 그리지 않는다, PLAN fail-open). */
  function nearbyEmptyBlock(doc, lang, url, searchFailed) {
    var s = doc && doc.search;
    if (searchFailed === true || (s && s.ok === false)) return null;   // mutcheck: nearby-failed-search-says-empty
    return { text: T(lang, "nearby.empty"), hints: nearbyEmptyHints(doc, lang, url) };
  }
  /** `devices_truncated` > 0 이면 상태 줄 옆의 짧은 문장. 그 수는 기기 수가 아니라 넣지 못한
      답 · 신청의 수다(§4.4 — 같은 knock id 가 여러 번 세질 수 있다). */
  function nearbyTruncatedText(doc, lang) {
    var n = doc && doc.devices_truncated;
    if (!(isNum(n) && n > 0)) return null;
    return T(lang, "nearby.truncated", { n: n });
  }
  /** 서버가 보낸 오류를 앞 200자만 — 긴 본문이 화면을 밀지 않게. 본문이 없으면 http 상태, 상태도
      없으면 망 오류 문장. 시간 제한으로 끝낸 요청은 그렇다고 말한다. */
  function nearbyErrorText(res, lang) {
    if (res && isNum(res.timeout)) return T(lang, "nearby.timed_out", { seconds: Math.round(res.timeout / 1000) });
    var b = res && res.body;
    if (b && typeof b === "object" && b.error) {
      var s = String(b.error);
      return s.length > NEARBY_ERROR_MAX ? s.slice(0, NEARBY_ERROR_MAX) + "…" : s;
    }
    return res && res.status ? "http " + res.status : T(lang, "version.edit.save.network");
  }
  function nbVia(via, lang) {
    var v = Array.isArray(via) ? via : [];
    if (!v.length) return DASH;
    if (v.indexOf("direct") < 0) return T(lang, "nearby.via.mdns_only");
    return v.map(function (x) { return I18N.has("nearby.via." + x) ? T(lang, "nearby.via." + x) : String(x); }).join(" · ");
  }
  function nbRole(role, lang) {
    if (role == null || role === "") return DASH;
    return I18N.has("nearby.role." + role) ? T(lang, "nearby.role." + role) : String(role);
  }
  /** `changed_since_first` 의 칸 이름을 그 언어로. 모르는 이름은 받은 그대로 둔다. */
  function nbChangedNames(list, lang) {
    if (!Array.isArray(list) || !list.length) return null;   // mutcheck: nearby-changed-not-shown
    return list.map(function (k) {
      return NEARBY_CHANGED_FIELDS.indexOf(k) >= 0 ? T(lang, "nearby.field." + k) : String(k);
    }).join(", ");
  }
  /** 목록의 한 줄(§4.6 「목록」). 서버가 보낸 글은 번역하지 않고 그대로 — 그리는 쪽이 `esc` 한다. */
  function nearbyRowModel(dev, lang, tzName, nowMs) {
    var d = dev || {};
    var last = parseIso(d.last_seen);
    var ago = last != null && isNum(nowMs) ? fmtAgo((nowMs - last) / 1000, lang) : DASH;
    var names = nbChangedNames(d.changed_since_first, lang);
    return {
      id: typeof d.id === "string" ? d.id : "",
      name: nbCell(d.name),
      title: d.name == null ? "" : String(d.name),
      short: nbCell(d.short),
      facts: [
        { key: "addr", label: T(lang, "nearby.col.addr"), value: Array.isArray(d.addrs) && d.addrs.length ? d.addrs.join(", ") : DASH },
        { key: "os", label: T(lang, "nearby.col.os"), value: nbCell(d.os) },
        { key: "version", label: T(lang, "nearby.col.version"), value: nbCell(d.version) },
        { key: "role", label: T(lang, "nearby.col.role"), value: nbRole(d.role, lang) },
        { key: "via", label: T(lang, "nearby.col.via"), value: nbVia(d.via, lang) },
        { key: "first", label: T(lang, "nearby.col.first"), value: d.first_seen ? fmtClock(d.first_seen, tzName, nowMs) : DASH },
        { key: "last", label: T(lang, "nearby.col.last"), value: ago }
      ],
      confirmed: Array.isArray(d.via) && d.via.indexOf("direct") >= 0,
      stale: d.stale === true,
      nameTaken: d.name_taken === true ? T(lang, "nearby.name_taken") : null,
      changed: names ? T(lang, "nearby.changed", { names: names }) : null
    };
  }
  /** 연결 대화상자 맨 위의 바뀜 경고(결정 427). 시각은 **처음 직접 신청**의 것이어야 하는데 와이어에 그
      칸이 없다 — `via` 가 `direct` 뿐인 줄만 `first_seen` 이 그 시각이고, mDNS 로도 본 줄은 시각 없이
      말한다(먼저 본 mDNS 시각을 처음 신청으로 꾸미지 않는다). 연결은 막지 않는다(Q6). */
  function nearbyChangedWarning(dev, lang, tzName, nowMs) {
    var d = dev || {};
    var names = nbChangedNames(d.changed_since_first, lang);
    if (!names) return null;
    var directOnly = Array.isArray(d.via) && d.via.length === 1 && d.via[0] === "direct";
    var args = { names: names, hash: nbCell(d.short) };
    if (directOnly && d.first_seen) {
      args.clock = fmtClock(d.first_seen, tzName, nowMs);
      return T(lang, "nearby.dialog.changed", args);
    }
    return T(lang, "nearby.dialog.changed_noclock", args);
  }
  /** 조회자 절(§4.6 「조회자 절」). `recorded: false` 는 「기록 안 함」이지 0명이 아니다(LF77). */
  function nearbyViewersModel(viewers, lang, tzName, nowMs) {
    if (!viewers || typeof viewers !== "object") return { recorded: null, rows: [], lines: [DASH] };
    if (viewers.recorded !== true) {   // mutcheck: nearby-viewers-off-as-zero
      return { recorded: false, rows: [], lines: [T(lang, "nearby.viewers.off")] };
    }
    var rows = (Array.isArray(viewers.rows) ? viewers.rows : []).map(function (r) {
      var last = parseIso(r && r.last_seen);
      return {
        addr: nbCell(r && r.addr),
        count: isNum(r && r.count) ? T(lang, "nearby.viewers.count", { n: r.count }) : DASH,
        last: last != null && isNum(nowMs) ? fmtAgo((nowMs - last) / 1000, lang) : DASH
      };
    });
    var lines = [];
    if (!rows.length) lines.push(T(lang, "nearby.viewers.none"));
    if (isNum(viewers.evicted) && viewers.evicted > 0) lines.push(T(lang, "nearby.viewers.evicted", { n: viewers.evicted }));
    lines.push(T(lang, "nearby.viewers.note"));
    return { recorded: true, rows: rows, lines: lines };
  }
  /** 연 창의 상태 줄(§4.6 「창 상태」). `dev` 는 그 knock id 의 목록 줄(없으면 null). 기기가 아직 직접
      묻지 않았을 때 광고가 꺼진 서버면 「최대 30초」 가 아니라 `--server` 안내다(LF106). */
  function nearbyWindowLine(win, dev, advertiseOn, lang, tzName, nowMs, url) {
    if (!win || typeof win !== "object") return null;
    // 이 페이지가 아는 상태가 아니면(서버가 새 상태를 보냈거나 칸이 없다) 「상태 모름」 이고 계속
    // 읽는다 — 닫힘으로 단정하지 않는다(P5 GAP 5)
    var st = win.state;
    var odd = win.odd != null ? String(win.odd) : null;
    if (NEARBY_WINDOW_STATES.indexOf(st) < 0) { odd = st == null ? "" : String(st); st = "unknown"; }
    // 페이지 시계로 만료가 지났으면 서버가 아직 열림이라 해도 기다리지 않는다. 시계를 모르면(NaN)
    // 만료를 지어내지 않는다
    var exp = parseIso(win.expires_at);
    var live = st === "open" || st === "unknown";
    if (live && exp != null && isNum(nowMs) && exp <= nowMs) {   // mutcheck: nearby-window-expired-still-waiting
      return { state: "expired", text: T(lang, "nearby.window.expired_clock"), hint: null, cancellable: false, poll: false };
    }
    if (st === "unknown") {
      var said = odd != null ? T(lang, "nearby.window.odd", { state: nbCell(odd) })
        : T(lang, "nearby.window.unknown", { detail: nbCell(win.error) });
      return { state: "unknown", text: said, hint: null, cancellable: false, poll: true };
    }
    if (win.state === "gone") {
      return { state: "gone", text: T(lang, "nearby.window.gone"), hint: null, cancellable: false, poll: false };
    }
    if (win.state === "open") {
      var hint = null;
      var asked = dev && Array.isArray(dev.via) && dev.via.indexOf("direct") >= 0;
      if (dev && !asked) {
        hint = advertiseOn === false   // mutcheck: nearby-via-hint-ignores-advertise
          ? T(lang, "nearby.window.advertise_off", { text: url }) : T(lang, "nearby.window.not_asked");
      }
      return { state: "open", text: T(lang, "nearby.window.open", { clock: fmtClock(win.expires_at, tzName, nowMs) }), hint: hint, cancellable: true, poll: true };
    }
    if (win.state === "used") {
      var who = (win.paired && win.paired.name) || win.name;
      return { state: "used", text: T(lang, "nearby.window.used", { name: nbCell(who) }), hint: null, cancellable: false, poll: false };
    }
    var key = "nearby.window.closed." + win.reason;
    var text = win.reason && I18N.has(key) ? T(lang, key) : T(lang, "nearby.window.closed.other", { reason: nbCell(win.reason) });
    return { state: "closed", text: text, hint: null, cancellable: false, poll: false };
  }
  /** 끝난 창인가 — 쓰임 · 닫힘 · 사라짐. 그 뒤로는 더 읽지 않고 어떤 답도 되돌리지 않는다. */
  function nearbyWindowDone(w) {
    return !!w && (w.state === "used" || w.state === "closed" || w.state === "gone");
  }
  /** `GET /pair` 를 읽은 뒤의 창 — 응답에 그 창이 있으면 서버의 행, 읽었는데 없으면 gone(서버가
      다시 시작했거나 목록에서 밀렸다), 못 읽었으면 unknown(만료 시각은 지난 값 그대로 두고 다시
      읽는다). 모르는 것을 「기다리는 중」 으로 그리지 않는다. 서버의 행이 open · used · closed 가
      아니면 unknown 에 받은 상태를 `odd` 로 붙인다. 이미 끝난 창은 그대로 돌려준다 — 늦게 온 옛
      「열림」 이 「쓰임」 을 덮지 않는다(P5 GAP 2). */
  function nearbyWindowNext(prev, res, lang) {
    var p = prev || {};
    if (nearbyWindowDone(p)) return p;   // mutcheck: nearby-window-finished-reopened
    var base = { id: p.id, kind: p.kind, name: p.name || null, reason: null, expires_at: p.expires_at || null };
    var rows = res && res.ok && res.body && Array.isArray(res.body.windows) ? res.body.windows : null;
    if (rows) {
      var found = rows.filter(function (x) { return x && x.id === p.id; })[0];
      if (found && (found.state === "open" || found.state === "used" || found.state === "closed")) return found;
      if (found) {
        var odd = Object.assign({}, found, { state: "unknown", odd: found.state == null ? "" : String(found.state) });
        if (!odd.expires_at) odd.expires_at = base.expires_at;
        return odd;
      }
      base.state = "gone";   // mutcheck: nearby-window-gone-kept-waiting
      return base;
    }
    base.state = "unknown";
    base.error = nearbyErrorText(res, lang);
    return base;
  }
  /** 대화상자 값 → `POST /pair` 본문(§4.3 「열기」 · §4.7). 틀리면 `{ok: false, error}` — 보내지 않는다.
      코드는 정규화한 꼴로 본문에만 있다. form: {knockId, role, pool, name, replace, code}. */
  function nearbyOpenBody(form) {
    var f = form || {};
    if (typeof f.knockId !== "string" || !KNOCK_ID_RE.test(f.knockId)) return { ok: false, error: "knock" };
    if (f.role !== "worker" && f.role !== "client") return { ok: false, error: "role" };
    var name = String(f.name == null ? "" : f.name).trim();
    if (name && !PAIR_NAME_RE.test(name)) return { ok: false, error: "name" };
    var pool = String(f.pool == null ? "" : f.pool).trim() || "default";
    if (f.role === "worker" && !PAIR_NAME_RE.test(pool)) return { ok: false, error: "pool" };
    var code = nearbyNormalizeCode(f.code);
    if (!nearbyCodeOk(code)) return { ok: false, error: "code" };
    var body = { kind: f.role };
    if (f.role === "worker") body.pool = pool;
    if (name) body.name = name;
    if (name && f.replace === true) body.replace = true;
    body.knock_id = f.knockId;
    body.code = code;
    return { ok: true, body: body };
  }
  /** 숨긴 knock id 를 목록에 있는 것만 남기고 최근 32개로. */
  function nearbyPruneHidden(list, devices) {
    if (!Array.isArray(list)) return [];
    var ids = {};
    (Array.isArray(devices) ? devices : []).forEach(function (d) { if (d && typeof d.id === "string") ids[d.id] = 1; });
    var kept = list.filter(function (id) { return typeof id === "string" && ids[id] === 1; });
    return kept.slice(Math.max(0, kept.length - NEARBY_HIDDEN_MAX));
  }
  /** 토큰이 거절된 답인가 — 다른 탭과 같이 401 · 403 이다. 근처 기기 라우트는 admin 만 받으므로
      403 도 이 토큰으로는 더 할 수 없다는 뜻이다(P5 GAP 1). */
  function nearbyTokenLost(res) {
    return !!res && (res.status === 401 || res.status === 403);   // mutcheck: nearby-token-loss-ignored
  }
  /** `POST /pair` 의 결과를 모르는가 — 답이 없거나(시간 제한 · 망 오류, status 0) 5xx 인데 서버가
      고른 `code` 가 없다(프록시 · 죽은 처리기). 서버는 창을 열었을 수도 있으니 실패로 단정하지
      않는다. 서버가 `code` 를 실어 거절한 답(409 · 400 · 501 · 503 pair_failed)은 아는 결과다.
      2xx 인데 문자열 `id` 가 없는 답(프록시 로그인 페이지 등)도 서버의 답이 아니니 모르는 쪽이다. */
  function nearbyOpenUnsure(res) {
    if (!res) return true;
    if (res.ok) return !(res.body && typeof res.body === "object" && typeof res.body.id === "string");
    var coded = !!(res.body && typeof res.body === "object" && typeof res.body.code === "string");
    return !res.ok && (res.status === 0 || (res.status >= 500 && !coded));   // mutcheck: nearby-open-unsure-called-failed
  }
  /** 결과를 모르는 연결 뒤 `GET /pair` 한 번 — 그 기기(knock id) · 그 kind 의 열린(또는 그 사이
      기기가 받아 간) 창 가운데 **이 보내기 뒤에 연 것**(`opened_at` 이 보낸 때 `sinceMs` — 서버
      시계 — 에서 몇 초 앞까지)이 있으면 `{state: "found", row}`(여럿이면 나중에 연 것). 같은 기기의
      옛 창(몇 분 전에 받아 간 창)은 이번 창이 아니다. 그런 행이 없으면 `{state: "none"}`, 못
      읽었거나 그 기기의 행은 있는데 보낸 때나 연 때를 몰라 가를 수 없으면 `{state: "unknown"}`. */
  function nearbyOpenFound(res, knockId, kind, sinceMs) {
    var rows = res && res.ok && res.body && Array.isArray(res.body.windows) ? res.body.windows : null;
    if (!rows) return { state: "unknown", row: null };
    var hits = rows.filter(function (x) {
      return !!x && typeof x.id === "string" && x.knock_id === knockId && x.kind === kind
        && (x.state === "open" || x.state === "used");
    });
    if (!hits.length) return { state: "none", row: null };
    if (!isNum(sinceMs)) return { state: "unknown", row: null };   // 시계 차이를 모른다 — 옛 창과 가를 수 없다
    var fresh = [], undated = false;
    hits.forEach(function (x) {
      var at = parseIso(x.opened_at);
      if (at == null) undated = true;
      else if (at >= sinceMs - NEARBY_OPEN_SLACK_MS) fresh.push({ row: x, at: at });   // mutcheck: nearby-open-found-takes-old-window
    });
    if (!fresh.length) return { state: undated ? "unknown" : "none", row: null };
    fresh.sort(function (a, b) { return b.at - a.at; });
    return { state: "found", row: fresh[0].row };
  }
  /** 결과를 모르는 연결의 끝 — found 는 창 줄의 알림, none · unknown 은 대화상자 상태 줄, notice 는
      대화상자를 닫은 뒤 unknown 으로 끝났을 때 창 영역의 한 줄(`label` 은 그 기기 이름). */
  function nearbyOpenOutcomeText(outcome, kind, detail, lang, label) {
    var args = { detail: detail, kind: kind };
    if (outcome === "found") return T(lang, "nearby.window.late", args);
    if (outcome === "none") return T(lang, "nearby.dialog.not_opened", args);
    if (outcome === "notice") return T(lang, "nearby.window.open_unknown", { detail: detail, kind: kind, name: label });
    return T(lang, "nearby.dialog.open_unknown", args);
  }
  /** 연달아 실패한 수에 따른 다음 읽기까지의 간격 — 둘까지는 base, 그 뒤 두 배씩, capMs 까지. */
  function nearbyBackoffMs(baseMs, failures, capMs) {
    var n = isNum(failures) && failures > NEARBY_BACKOFF_FREE ? Math.min(failures - NEARBY_BACKOFF_FREE, 16) : 0;
    return Math.min(capMs, baseMs * Math.pow(2, n));
  }
  // ── 연결된 기기(docs/m5z-workplan.md §4.2 · §4.3 · §4.8) — 순수 함수. 서버 계약은 admin 라우트
  // `GET /api/devices` 와 `POST /api/devices/remove` 다. 근처 기기 탭의 맨 위 절과 삭제 다이얼로그가 쓴다.
  var DEVICE_JOBS_SHOWN = 5;           // 줄에 적는 작업 번호의 수 — 나머지는 `+N`, 다이얼로그는 다 적는다
  var DEVICE_OLD_MS = 60000;           // 그린 지 이만큼 지난 다이얼로그는 언제 읽은 것인지 적는다
  var DEVICE_OWN_STATES = ["removing", "revoked", "unregistered"];   // 이 목록에만 있는 상태. 나머지는 레인의 낱말

  /** 기기 이름을 `data-device-remove` 값으로 — 초점을 되돌리는 선택자에 그대로 들어간다. 이름에는 따옴표나
      역슬래시도 들 수 있다. 다른 이름은 다른 값이 된다. */
  function deviceKey(name) {
    return String(name).replace(/[^A-Za-z0-9._-]/g, function (c) {
      return "%" + ("000" + c.charCodeAt(0).toString(16)).slice(-4);
    });
  }
  function deviceRemoving(d) { return d.state === "removing" || !!d.removing; }
  function deviceStateWord(st, lang) {
    if (st == null || st === "") return DASH;
    return DEVICE_OWN_STATES.indexOf(st) >= 0 ? T(lang, "devices.state." + st) : stateWord(st, lang);
  }
  /** 시계 — 지금을 모르면(NaN) 날짜를 늘 적는다. 몇 주 전에 연결한 기기가 오늘로 보이지 않게. */
  function deviceClock(iso, tzName, nowMs) { return fmtClock(iso, tzName, isNum(nowMs) ? nowMs : 0); }
  /** 다시 연결한 때는 초까지 — 같은 분에 다시 연결해도 앞의 시각과 다르게 보인다. */
  function deviceClockSeconds(iso, tzName, nowMs) {
    return parseIso(iso) == null ? DASH : deviceClock(iso, tzName, nowMs).slice(0, -5) + fmtClockSeconds(iso, tzName);
  }
  function deviceJobNumbers(jobs, lang) {
    if (!Array.isArray(jobs)) return DASH;
    if (!jobs.length) return T(lang, "devices.jobs_none");
    var more = jobs.length - DEVICE_JOBS_SHOWN;
    return jobs.slice(0, DEVICE_JOBS_SHOWN).map(function (j) { return "#" + nbCell(j && j.id); }).join(" · ") + (more > 0 ? " +" + more : "");
  }
  /** 「삭제 중」인 줄이 무엇을 기다리는지. 기준은 `closes_in_seconds` 하나다(§4.8) — 기기가 응답해도 앞
      프로세스의 작업에는 취소가 닿지 않을 수 있다. */
  function deviceWaitText(d, lang) {
    if (isNum(d.closes_in_seconds)) {   // mutcheck: web-device-removing-wrong-reason
      return T(lang, "devices.wait.unreachable", { dur: fmtDuration(d.closes_in_seconds) });
    }
    return T(lang, "devices.wait.cancel");
  }
  /** 목록의 한 줄. 값은 모두 `esc` 를 지나고, 이름은 `<bdi>` 안이다 — 방향 바꿈 문자가 옆 글을 뒤집지 않는다. */
  function deviceRowHtml(dev, lang, tzName, nowMs, handoverMap, ssh) {
    var d = dev || {};
    var last = parseIso(d.last_seen_at);
    var client = d.kind === "client";
    var pool = nbCell(d.pool);
    if (d.bound_pool && d.bound_pool !== d.pool) pool = T(lang, "devices.pool_bound", { pool: pool, value: d.bound_pool });
    var facts = [
      ["role", nbRole(d.kind, lang)],
      ["pool", pool],
      ["jobs", deviceJobNumbers(client ? d.requested : d.jobs, lang)],
      ["connected", deviceClock(d.connected_at, tzName, nowMs)],
      ["last", last != null && isNum(nowMs) ? fmtAgo((nowMs - last) / 1000, lang) : DASH]
    ].map(function (f) {
      var label = T(lang, "devices.col." + (f[0] === "jobs" && client ? "requested" : f[0]));
      return '<span class="nb-fact" data-fact="' + f[0] + '"><span class="lab">' + esc(label) + "</span> <bdi>" + esc(f[1]) + "</bdi></span>";
    }).join("");
    var named = typeof d.name === "string" && d.name !== "";
    var key = named ? deviceKey(d.name) : "";
    var act = "";
    if (deviceRemoving(d)) act = '<p class="sub dv-wait" data-device-wait>' + esc(deviceWaitText(d, lang)) + "</p>";
    else if (named) {
      var ho = handoverControlHtml(d, handoverMap, lang);   // 메인 바꾸기(M9 §4.7 1) — 단추는 줄 안, 까닭은 그 아래
      var hoButton = ho.indexOf("<button") === 0 ? ho : "";
      act = '<div class="nb-act">' + hoButton + '<button type="button" class="btn danger" data-device-remove="' + esc(key) + '" aria-label="'
        + esc(T(lang, "devices.dialog.title", { name: d.name })) + '">' + esc(T(lang, "devices.remove")) + "</button></div>"
        + (hoButton ? "" : ho);
    }
    var st = deviceRemoving(d) ? "removing" : d.state;
    return '<div class="nb-row" data-device="' + esc(key) + '">'
      + '<div class="nb-top"><span class="nb-name" data-cut="nb-name" title="' + esc(named ? d.name : "") + '"><bdi>' + esc(nbCell(d.name)) + "</bdi></span>"
      + '<span class="nb-chip dv-state" data-device-state="' + esc(st) + '">' + esc(deviceStateWord(st, lang)) + "</span></div>"
      + '<div class="nb-facts sub">' + facts + "</div>" + deviceSshHtml(d, ssh, lang) + act + "</div>";
  }
  /** 절의 본문. `doc` 은 읽은 응답, `err` 은 못 읽은 답이다. 못 읽은 것은 실패 줄 하나이고 「없습니다」가
      아니다(PLAN fail-open). 이 화면의 시계를 모르면 나이를 응답의 `generated_at` 에서 센다. */
  function devicesHtml(doc, err, lang, tzName, nowMs, handoverMap, ssh) {
    if (err) return '<p class="empty" data-devices-failed>' + esc(T(lang, "devices.load_failed", { detail: nearbyErrorText(err, lang) })) + "</p>";
    if (!doc) return '<p class="sub" data-devices-loading>' + esc(T(lang, "devices.loading")) + "</p>";
    if (!doc.devices.length) return '<p class="empty" data-devices-empty>' + esc(T(lang, "devices.empty")) + "</p>";
    var at = isNum(nowMs) ? nowMs : parseIso(doc.generated_at);
    return '<div class="nb-list" data-devices-list>' + doc.devices.map(function (d) { return deviceRowHtml(d, lang, tzName, at, handoverMap, ssh); }).join("") + "</div>";
  }
  /** 다이얼로그가 물을 수 있는 줄인가 — 지울 작업을 다 보였는지 모르면 묻지 않는다. 배열이 빠진 줄을 빈
      목록으로 읽으면 「맡긴 작업이 없습니다」라고 거짓을 말한다. */
  function deviceUsable(d) {
    if (!d || typeof d !== "object" || typeof d.name !== "string" || typeof d.connected_at !== "string") return false;
    return ["jobs", "targeted", "requested", "holds"].every(function (k) { return Array.isArray(d[k]); })
      && d.jobs.concat(d.targeted).every(function (j) { return !!j && isNum(j.id); });
  }
  /** 지우면 취소되는 작업 — 맡은 작업과 이 기기를 지정한 대기 작업. 한 번씩만. */
  function deviceCancels(d) {
    var seen = {};
    return d.jobs.concat(d.targeted).filter(function (j) {
      if (seen[j.id]) return false;
      seen[j.id] = true;
      return true;
    });
  }
  /** `POST /api/devices/remove` 의 본문(§4.3) — 그린 줄의 값 그대로. */
  function deviceRemoveBody(d) {
    return { name: d.name, connected_at: d.connected_at, jobs: deviceCancels(d).map(function (j) { return j.id; }) };
  }
  function deviceGoText(d, lang) { return T(lang, deviceCancels(d).length ? "devices.remove_all" : "devices.remove"); }
  function deviceJobsHtml(jobs, lang, mark) {
    return '<ul class="dv-jobs">' + jobs.map(function (job) {
      var j = job || {};
      return "<li " + mark + '="' + esc(j.id) + '"><span class="mono">#' + esc(nbCell(j.id)) + "</span> <bdi>" + esc(nbCell(j.preset)) + "</bdi> · "
        + esc(stateWord(j.state, lang)) + " · <bdi>" + esc(nbCell(j.requester)) + "</bdi> · "
        + esc(T(lang, "devices.joiners", { n: isNum(j.joiners) ? j.joiners : null }))
        + (j.irreversible === true ? ' · <span class="dv-warn">' + esc(T(lang, "devices.irreversible")) + "</span>" : "") + "</li>";
    }).join("") + "</ul>";
  }
  /** 다이얼로그의 본문(§4.8 표). `d` 는 `deviceUsable` 인 줄이다. */
  function deviceDialogHtml(d, lang) { return deviceDialogBody(d, lang, false); }
  /** 삭제와 끊기가 같이 쓰는 본문. `leave` 면 말이 끊기의 것이고 「이 이름으로 다시 연결」 줄은 없다. */
  function deviceDialogBody(d, lang, leave) {
    function p(key, args, cls) { return '<p class="' + (cls || "sub") + '">' + esc(T(lang, key, args)) + "</p>"; }
    var cancels = deviceCancels(d);
    var h = "";
    var prefix = leave ? "devices.leave." : "devices.dialog.";
    if (cancels.length) h += p(prefix + "ask", { n: cancels.length }, "dv-ask") + deviceJobsHtml(cancels, lang, "data-device-job");
    else if (!d.requested.length) h += p(prefix + "none", null, "dv-ask");
    if (d.requested.length) h += p("devices.dialog.requested", { n: d.requested.length }, "dv-ask") + deviceJobsHtml(d.requested, lang, "data-device-requested");
    if (isNum(d.closes_in_seconds)) h += p("devices.dialog.unreachable", { dur: fmtDuration(d.closes_in_seconds) }, "nb-warn");
    if (d.holds.length) {
      h += p("devices.dialog.holds") + '<ul class="dv-jobs">' + d.holds.map(function (x) {
        return "<li><code>rcm release-hold " + esc(nbCell(x && x.job_id)) + "</code> · <bdi>" + esc(nbCell(x && x.group)) + "</bdi></li>";
      }).join("") + "</ul>";
    }
    if (isNum(d.pool_waiting) && d.pool_waiting > 0) h += p("devices.dialog.last_worker", { n: d.pool_waiting }, "nb-warn");
    return leave ? h : h + p("devices.dialog.again", { value: T(lang, "nearby.dialog.replace") });
  }
  /** 확인을 누를 수 있는 때인가. 못 읽었거나 보내는 중이면 아니다. */
  function deviceCanConfirm(phase) {
    return phase === "ask" || phase === "notyet" || phase === "refused";   // mutcheck: web-device-dialog-blind-confirm
  }
  /** 삭제 요청의 답(§4.3). 시간 초과 · 망 오류 · 5xx 와 서버의 것이 아닌 2xx 는 결과를 모르는 것(lost)이다 —
      서버는 이미 지우기 시작했을 수 있다. */
  function deviceRemoveAnswer(res) {
    var b = res && res.body && typeof res.body === "object" ? res.body : {};
    if (res && res.ok) return b.state === "removed" || b.state === "removing" ? b.state : "lost";
    if (!res || !res.status || res.status >= 500) return "lost";
    if (res.status === 409 && b.code === "device_changed") return "changed";
    if (res.status === 404 && b.code === "no_such_device") return "missing";
    return "refused";
  }
  function deviceIn(doc, name) {
    return doc.devices.filter(function (d) { return !!d && d.name === name; })[0] || null;
  }
  /** 답을 잃은 뒤 다시 읽은 목록에서 본 것. `sent` 는 보낸 본문이다. 목록도 못 읽었으면 모른다. */
  function deviceLostOutcome(doc, sent) {
    if (!doc) return "unknown";   // mutcheck: web-device-lost-answer-says-removed
    var d = deviceIn(doc, sent.name);
    if (!d) return "removed";
    if (typeof d.connected_at !== "string") return "unknown";
    if (d.connected_at !== sent.connected_at) return "changed";
    return deviceRemoving(d) ? "removing" : "notyet";   // mutcheck: web-device-lost-answer-says-removing
  }
  /** 다이얼로그의 상태 줄. 물을 줄을 그린 때(ask)는 본문이 말하므로 비운다. */
  function deviceStatusText(phase, res, lang) {
    if (phase === "ask") return "";
    return T(lang, "devices.status." + (phase === "missing" ? "gone" : phase), { detail: res ? nearbyErrorText(res, lang) : DASH });
  }
  /** 보내는 중에 다이얼로그를 닫은 뒤의 토스트. 그 다이얼로그의 단추나 읽기를 말하지 않는다. `lost` 는 삭제
      요청의 답을 잃었는가다. 다시 물을 줄이 생겼을 때 서버가 거절한 것인지(아무것도 지우지 않았다) 답을
      모르는 것인지를 가른다. `again` 은 거절의 까닭이 다시 연결된 것인가다. 그때는 서버가 앞 연결의
      작업을 먼저 취소했을 수 있어 「삭제하지 않았다」로 끝내지 않는다. */
  function deviceToastText(phase, lost, res, lang, again) {
    var key = phase === "ask" || phase === "partial" ? (lost ? "repaired" : again ? "reconnected" : "changed") : phase;
    if (["changed", "reconnected", "repaired", "notyet", "unknown"].indexOf(key) < 0) return deviceStatusText(phase, res, lang);
    return T(lang, "devices.toast." + key, { detail: res ? nearbyErrorText(res, lang) : DASH });
  }
  // ── 서브의 화면이 자기 컴퓨터를 끊는다(docs/m10-workplan.md §4.6) · 연결된 기기 줄의 SSH 칸(§4.12) — 순수 함수.
  // 서버 계약은 `GET /api/devices/here` 와 `POST /api/devices/leave`(client · admin 토큰, 같은 증명)다.
  var LEAVE_BIDI_RE = /[‎‏‪-‮⁦-⁩]/g;
  var LEAVE_OPEN_PHASES = ["ask", "sending", "checking", "refused", "notyet", "unknown", "unpaired", "handing_over"];

  /** 단추의 대상 — 이 브라우저의 토큰이 말하는(`how: "token"`) 컴퓨터이고 워커가 있어야 한다. 추정(`address`) ·
      고름 · 워커 없는 컴퓨터는 대상이 아니다. 이름표는 한 줄 글이라 방향 바꿈 문자를 뺀다. */
  function leaveTarget(here) {
    if (!here || typeof here !== "object" || here.how !== "token") return null;   // mutcheck: web-leave-button-on-guess
    var c = here.computer;
    if (!c || typeof c !== "object" || !Array.isArray(c.workers) || !c.workers.length) return null;
    var label = typeof c.label === "string" && c.label !== "" ? c.label : String(c.workers[0]);
    return { label: label.replace(LEAVE_BIDI_RE, ""), workers: c.workers.slice() };
  }
  /** 단추의 글. `tokenGuess` 는 고르기 줄의 `data-here-token-guess` — 거짓일 때만 「이 컴퓨터」라고 말한다. */
  function leaveButtonText(target, tokenGuess, lang) {
    return T(lang, tokenGuess === false ? "devices.leave.button" : "devices.leave.button_named", { name: target.label });
  }
  /** 이름을 `<bdi>` 로 가른 글 — `nearbyIsolatedHtml` 과 같은 방식이지만 언어를 인자로 받는다. */
  function leaveIsolated(lang, key, args, keys) {
    var marked = {};
    Object.keys(args).forEach(function (k) {
      var i = keys.indexOf(k);
      marked[k] = i >= 0 ? "" + i + "" : args[k];
    });
    return esc(T(lang, key, marked)).replace(/(\d+)/g, function (all, i) {
      return "<bdi>" + esc(String(args[keys[+i]])) + "</bdi>";
    });
  }
  /** `GET /api/devices/here` 의 답을 가른다. `kind`: unread(못 읽었다 — `login` 이면 401) · mismatch · no_computer ·
      empty · partial(줄이 모자란다) · unpaired(짝짓지 않은 줄이 있다) · ask. 모르는 것을 물을 수 있다고 하지 않는다. */
  function leaveRead(res) {
    var b = res && res.ok && res.body && typeof res.body === "object" ? res.body : null;
    if (!b) return { kind: "unread", rows: [], login: !!res && res.status === 401, res: res || null };
    if (b.why === "address_mismatch") return { kind: "mismatch", rows: [], res: res };
    if (b.why === "no_computer") return { kind: "no_computer", rows: [], res: res };
    if (b.why != null || !Array.isArray(b.devices)) return { kind: "unread", rows: [], login: false, res: res };
    var rows = b.devices;
    if (!rows.length) return { kind: "empty", rows: [], res: res };
    if (!rows.every(deviceUsable)) return { kind: "partial", rows: rows, res: res };
    if (rows.some(function (d) { return d.paired !== true; })) return { kind: "unpaired", rows: rows, res: res };
    return { kind: "ask", rows: rows, res: res };
  }
  /** `POST /api/devices/leave` 의 본문들 — 그린 줄의 값 그대로(워커마다 하나). */
  function leaveBodies(rows) { return rows.map(deviceRemoveBody); }
  function leaveCancels(rows) {
    return rows.reduce(function (all, d) { return all.concat(deviceCancels(d)); }, []);
  }
  function leaveGoText(rows, lang) { return T(lang, leaveCancels(rows).length ? "devices.leave.go_all" : "devices.leave.go"); }
  /** 확인 창의 본문 — 맨 위 한 줄과 워커마다 M5z 와 같은 사실(작업 · 지정 대기 · 홀드 · 마지막 워커 · 닫힐 시간). */
  function leaveDialogHtml(rows, label, lang) {
    var h = '<p class="dv-ask">' + leaveIsolated(lang, "devices.leave.intro", { name: label }, ["name"]) + "</p>";
    rows.forEach(function (d) {
      h += '<div class="dv-leave-row" data-leave-worker="' + esc(deviceKey(d.name)) + '"><p class="sub"><bdi>' + esc(d.name) + "</bdi></p>"
        + deviceDialogBody(d, lang, true) + "</div>";
    });
    return h;
  }
  /** 대화상자 상태 줄의 글. `n` 은 요청하지 못한 워커의 수(`ended_rest`). */
  function leaveStatusText(phase, res, lang, n) {
    var detail = res ? nearbyErrorText(res, lang) : DASH;
    if (phase === "ask") return "";
    if (phase === "checking") return T(lang, "devices.status.checking", { detail: detail });
    if (phase === "ended_login") return T(lang, "devices.leave.status.ended", null) + " " + T(lang, "devices.leave.status.ended_login", null);
    if (phase === "ended_rest") {
      return T(lang, "devices.leave.status.ended", null) + " " + T(lang, "devices.leave.status.ended_login", null) + " "
        + T(lang, "devices.leave.status.ended_rest", { n: n });
    }
    return T(lang, "devices.leave.status." + phase, { detail: detail });
  }
  /** 끊기 요청의 답. 모르는 것(망 · 5xx · 서버의 것이 아닌 2xx)은 lost 다 — 끊었다고 하지 않는다. */
  function leaveAnswer(res) {
    var b = res && res.body && typeof res.body === "object" ? res.body : {};
    if (res && res.ok) return b.state === "removed" || b.state === "removing" ? b.state : "lost";
    if (!res || !res.status || res.status >= 500) return "lost";
    if (res.status === 401) return "login";
    if (res.status === 409 && b.code === "handing_over") return "handing_over";
    if (res.status === 409 && b.code === "device_changed") return "changed";
    if (res.status === 409 && b.code === "device_not_paired") return "unpaired";
    if (res.status === 404 && b.code === "no_such_device") return "missing";
    if (res.status === 403 && b.code === "not_this_computer") return "mismatch";
    if (res.status === 403 && b.code === "no_computer") return "no_computer";
    return "refused";
  }
  /** 창이 줄을 읽은 때의 토큰과 지금 토큰이 다른가(없음 · 빈 글은 같은 것이다). */
  function leaveTokenChanged(was, now) { return (was || null) !== (now || null); }   // mutcheck: web-leave-token-change-ignored
  function leaveCanConfirm(phase) { return phase === "ask" || phase === "notyet" || phase === "refused" || phase === "handing_over"; }

  var SSH_WHY_KEYS = {
    sshd_off: "sshd_off", self_test_failed: "self_test_failed", wsl: "not_supported", windows: "not_supported",
    custom_data_dir: "custom_data_dir", home_mismatch: "home_mismatch", unsafe_ssh_path: "unsafe_ssh_path", no_ssh_keygen: "no_ssh_keygen"
  };
  /** 기기 줄의 SSH 칸(§4.12). `ssh` 가 undefined 면 이 줄은 SSH 를 묻지 않는다(칸이 없다). `{doc, err}` 의 둘 다 null 이면
      아직 읽는 중이라 칸이 없다. 못 읽은 것은 「읽지 못했습니다」이고 「준비 안 됨」이 아니다. */
  function deviceSshHtml(d, ssh, lang) {
    if (ssh === undefined || !d || d.kind !== "worker" || deviceRemoving(d)) return "";
    function cell(code, html) { return '<p class="sub dv-ssh" data-device-ssh="' + esc(code) + '">' + html + "</p>"; }
    function say(code, key, args) { return cell(code, esc(T(lang, key, args))); }
    if (d.paired === false) return say("unpaired", "devices.ssh.unpaired");
    if (!ssh || (!ssh.doc && !ssh.err)) return "";
    if (!ssh.doc) return say("unread", "devices.ssh.unread");   // mutcheck: ssh-state-hidden-when-unknown
    var doc = ssh.doc;
    var rec = doc.enabled === false || !doc.devices || typeof doc.devices !== "object" ? null : doc.devices[d.name];
    if (!rec || typeof rec !== "object") return say("none", "devices.ssh.none");
    var aliases = Array.isArray(rec.aliases) ? rec.aliases.filter(function (a) { return typeof a === "string" && a !== ""; }) : [];
    var named = { name: d.name, path: "<data_dir>/ssh/config" };
    if (rec.why === "alias_taken") return say("alias_taken", "devices.ssh.alias_taken", named);
    if (rec.why === "device_ssh_off") return say("none", "devices.ssh.none");
    if (rec.state === "prepared") {
      var cmds = aliases.map(function (a) { return "<code>ssh " + esc(a) + "</code>"; }).join(" · ");
      return cell("prepared", cmds + (cmds ? " " : "") + '<span class="sub">' + esc(T(lang, "devices.ssh.prepared_note")) + "</span>");
    }
    if (rec.state === "not_prepared") {
      var key = SSH_WHY_KEYS[rec.why];
      return key ? say(String(rec.why), "devices.ssh." + key) : say("other", "devices.ssh.other", { detail: nbCell(rec.why) });
    }
    return say("other", "devices.ssh.other", { detail: nbCell(rec.state) });
  }

  /** 근처 기기 탭의 서버 호출 층 — `makeStoreApi` 와 같은 꼴(`{ok, status, body}`). 시험은
      `window.rcmNearbyApi` 로 통째로 바꿔 끼운다(F43). 답이 오지 않으면 읽기는 10초, 쓰기는 30초 뒤에
      요청을 끊고 `{ok: false, status: 0, timeout: ms}` 로 끝낸다. `clock` 은 시험이 넣는 가짜 시계
      (`setTimeout` · `clearTimeout`)다. */
  function makeNearbyApi(fetchFn, tokenFn, clock) {
    var c = clock || {};
    var later = c.setTimeout || function (fn, ms) { return setTimeout(fn, ms); };
    var cancelLater = c.clearTimeout || function (t) { clearTimeout(t); };
    function call(method, path, body, limitMs) {
      var headers = {};
      var tok = tokenFn ? tokenFn() : null;
      if (tok) headers.Authorization = "Bearer " + tok;
      if (body != null) headers["Content-Type"] = "application/json";
      var ctl = typeof AbortController === "function" ? new AbortController() : null;
      var timer = null;
      var expired = new Promise(function (done) {
        timer = later(function () {
          timer = null;
          if (ctl) ctl.abort();
          done({ ok: false, status: 0, body: null, timeout: limitMs });
        }, limitMs);
      });
      var opts = { method: method, headers: headers, body: body, cache: "no-store" };
      if (ctl) opts.signal = ctl.signal;
      var req = Promise.resolve().then(function () { return fetchFn(path, opts); }).then(function (r) {
        return r.text().then(function (text) {
          var parsed = null;
          try { parsed = text ? JSON.parse(text) : null; } catch (e) { parsed = { error: text }; }
          return { ok: !!r.ok, status: r.status, body: parsed };
        });
      });
      function settle() { if (timer != null) { cancelLater(timer); timer = null; } }
      return Promise.race([req, expired]).then(function (r) { settle(); return r; }, function (e) { settle(); throw e; });
    }
    var R = NEARBY_READ_TIMEOUT_MS, W = NEARBY_WRITE_TIMEOUT_MS;
    return {
      nearby: function () { return call("GET", "/pair/nearby", null, R); },
      search: function () { return call("POST", "/pair/nearby/search", "{}", W); },
      open: function (body) { return call("POST", "/pair", JSON.stringify(body), W); },
      windows: function () { return call("GET", "/pair", null, R); },
      cancel: function (kind, id) { return call("POST", "/pair/cancel", JSON.stringify({ kind: kind, id: id }), W); },
      devices: function () { return call("GET", "/api/devices", null, R); },
      removeDevice: function (body) { return call("POST", "/api/devices/remove", JSON.stringify(body), W); },
      // 서브의 화면이 자기 컴퓨터를 끊는다(M10 §4.6) — client · admin 길 · 연결된 기기 줄의 SSH 칸(§4.12)
      devicesHere: function () { return call("GET", "/api/devices/here", null, R); },
      leaveDevice: function (body) { return call("POST", "/api/devices/leave", JSON.stringify(body), W); },
      deviceSsh: function () { return call("GET", "/api/devices/ssh", null, R); },
      // 메인 바꾸기(M9 §4.3 · §4.7) — 관리자 길
      handoverTargets: function () { return call("GET", "/api/handover/targets", null, R); },
      handover: function () { return call("GET", "/api/handover", null, R); },
      handoverOffer: function (body) { return call("POST", "/api/handover", JSON.stringify(body), W); },
      handoverStart: function (body) { return call("POST", "/api/handover/start", JSON.stringify(body), W); },
      handoverCancel: function (id) { return call("DELETE", "/api/handover" + (id ? "?id=" + encodeURIComponent(id) : ""), null, W); },
      handoverLive: function (body) { return call("POST", "/api/handover/live", JSON.stringify(body), W); },
      // 같은 망의 다른 메인(M9 §4.8) — 합치기와 같은 신원 정지 풀기
      merge: function (body) { return call("POST", "/api/merge", JSON.stringify(body), W); },
      resume: function () { return call("POST", "/resume", "{}", W); }
    };
  }
  var nearbyPure = {
    NEARBY_REFRESH_MS: NEARBY_REFRESH_MS, NEARBY_WINDOW_POLL_MS: NEARBY_WINDOW_POLL_MS,
    NEARBY_SEARCH_POLL_MS: NEARBY_SEARCH_POLL_MS, NEARBY_HIDDEN_KEY: NEARBY_HIDDEN_KEY, NEARBY_HIDDEN_MAX: NEARBY_HIDDEN_MAX,
    plainWarning: nearbyPlainWarning, normalizeCode: nearbyNormalizeCode, codeOk: nearbyCodeOk,
    cleanLabel: nearbyCleanLabel, searchLine: nearbySearchLine, emptyHints: nearbyEmptyHints,
    rowModel: nearbyRowModel, viewersModel: nearbyViewersModel, windowLine: nearbyWindowLine,
    changedWarning: nearbyChangedWarning, openBody: nearbyOpenBody, pruneHidden: nearbyPruneHidden,
    serverUrlHint: nearbyServerUrlHint, makeNearbyApi: makeNearbyApi,
    windowNext: nearbyWindowNext, emptyBlock: nearbyEmptyBlock, truncatedText: nearbyTruncatedText,
    errorDetail: nearbyErrorText, tokenLost: nearbyTokenLost, backoffMs: nearbyBackoffMs,
    openUnsure: nearbyOpenUnsure, openFound: nearbyOpenFound, openOutcomeText: nearbyOpenOutcomeText,
    deviceKey: deviceKey, deviceRowHtml: deviceRowHtml, devicesHtml: devicesHtml, deviceUsable: deviceUsable,
    deviceDialogHtml: deviceDialogHtml, deviceGoText: deviceGoText, deviceRemoveBody: deviceRemoveBody,
    deviceCanConfirm: deviceCanConfirm, deviceRemoveAnswer: deviceRemoveAnswer, deviceLostOutcome: deviceLostOutcome,
    deviceToastText: deviceToastText,
    leaveTarget: leaveTarget, leaveButtonText: leaveButtonText, leaveRead: leaveRead, leaveBodies: leaveBodies,
    leaveGoText: leaveGoText, leaveDialogHtml: leaveDialogHtml, leaveStatusText: leaveStatusText,
    leaveAnswer: leaveAnswer, leaveCanConfirm: leaveCanConfirm, leaveTokenChanged: leaveTokenChanged, deviceSshHtml: deviceSshHtml,
    NEARBY_REFRESH_MAX_MS: NEARBY_REFRESH_MAX_MS, NEARBY_WINDOW_POLL_MAX_MS: NEARBY_WINDOW_POLL_MAX_MS
  };

  // ── 메인 바꾸기(docs/M9-workplan.md §4.7, PR5) — 순수 함수. DOM 은 아래 「메인 바꾸기 화면」 ──
  var HANDOVER_POLL_MS = 2000;                      // 대화상자가 `GET /api/handover` 를 읽는 간격(§4.7 2)
  var MOVED_GO_MS = 800;                            // 「이동합니다」를 보이고 옮겨 가기까지(§4.7 3)
  var MOVED_TOKEN_RE = /^[A-Za-z0-9_-]{43}$/;       // `secrets.token_urlsafe(32)` 의 글자와 길이 — 조각에 그대로 들어간다

  /** `GET /api/handover/targets` 의 목록 → 이름별 자격. 못 읽었으면(배열이 아니면) null — 버튼도 까닭도 그리지 않는다. */
  function handoverTargetsMap(body) {
    if (!Array.isArray(body)) return null;
    var map = {};
    body.forEach(function (t) {
      if (t && typeof t.name === "string") map[t.name] = { eligible: t.eligible === true, reason: typeof t.reason === "string" ? t.reason : null };
    });
    return map;
  }
  /** 기기 줄 안의 한 칸 — 자격이 있으면 단추, 없으면 까닭 한 줄, 워커가 아니거나 목록에 없으면 빈 글. */
  function handoverControlHtml(dev, map, lang) {
    if (!map || !dev || dev.kind !== "worker" || typeof dev.name !== "string" || dev.name === "") return "";
    if (!Object.prototype.hasOwnProperty.call(map, dev.name)) return "";
    var t = map[dev.name];
    if (t.eligible) {
      return '<button type="button" class="btn" data-handover-to="' + esc(deviceKey(dev.name)) + '">' + esc(T(lang, "handover.button")) + "</button>";
    }
    var key = "handover.reason." + t.reason;
    var why = t.reason && I18N.has(key) ? T(lang, key) : T(lang, "handover.reason.other", { detail: nbCell(t.reason) });
    return '<p class="sub dv-wait" data-handover-cannot>' + esc(T(lang, "handover.cannot", { detail: why })) + "</p>";
  }
  /** 띠(`#coordinator-banner`)의 안쪽. 교체가 없거나 못 읽었으면 빈 글. 누구에게나 줄이 보이고 단추는 관리자에게만 있다. */
  function handoverBannerHtml(h, admin, lang) {
    if (!h || typeof h !== "object" || typeof h.state !== "string") return "";
    var name = nbCell(h.target);
    var lines = [], buttons = "";
    var btn = function (attr, key) { return '<button type="button" class="btn" ' + attr + ">" + esc(T(lang, key)) + "</button>"; };
    if (h.state === "draining" || h.state === "sealed") {
      lines.push(["moving", T(lang, "handover.banner.moving", { name: name })]);
      if (h.state === "sealed" && h.target_unreachable === true) lines.push(["unreachable", T(lang, "handover.banner.unreachable", { name: name })]);
      else if (h.state === "sealed" && h.target_silent === true) lines.push(["silent", T(lang, "handover.banner.silent", { name: name })]);
      var silent = h.target_silent === true;
      var unreachable = h.target_unreachable === true;   // mutcheck: m9-web-cancel-hidden-when-unreachable
      if (admin && h.state === "sealed" && (silent || unreachable)) {   // mutcheck: m9-web-cancel-always-shown
        buttons = btn("data-handover-cancel", "handover.cancel");
      }
    } else if (h.state === "pending") {
      lines.push(["pending", T(lang, "handover.banner.pending")]);
      if (admin && h.old_main_reachable === false) buttons = btn("data-handover-live", "handover.live");
    } else return "";
    return lines.map(function (l) { return '<span class="ho-line" data-handover-line="' + l[0] + '">' + esc(l[1]) + "</span>"; }).join("")
      + (buttons ? '<span class="ho-act">' + buttons + "</span>" : "");
  }
  /** 다른 메인 띠(M9 §4.8) — `coordinators_seen` · 정지 · 교체 요약으로 줄과 단추를 만든다. 못 읽었으면 빈 글. */
  function coordinatorsBannerHtml(seen, paused, ho, admin, lang) {
    var lines = [], buttons = "";
    var btn = function (attr, label) { return '<button type="button" class="btn" ' + attr + ">" + esc(label) + "</button>"; };
    var host = function (u) { try { return new URL(String(u)).host; } catch (e) { return String(u); } };
    if (ho && ho.state === "merging") {
      lines.push(["merging", T(lang, "coordinators.merging", { name: host(ho.to_url) }), ""]);
      if (admin) buttons += btn("data-merge-cancel", T(lang, "coordinators.merge.cancel"));
    } else if (seen && typeof seen === "object") {
      var servers = Array.isArray(seen.servers) ? seen.servers : null;
      if (servers === null) {
        lines.push(["blocked", T(lang, "coordinators.blocked", { reason: nbCell(seen.error) }), ""]);
      } else {
        var sameSeen = false;
        servers.forEach(function (sv) {
          if (!sv || typeof sv.url !== "string") return;
          var name = nbCell(sv.name);
          if (sv.same_identity === true) {
            sameSeen = true;
            lines.push(["same", T(lang, "coordinators.same", { name: name }), " co-line-same"]);
          } else {
            lines.push(["other", T(lang, "coordinators.other", { name: name }), ""]);
            if (admin) buttons += '<button type="button" class="btn" data-merge-to="' + esc(sv.url) + '" data-merge-name="' + esc(name) + '">' + esc(T(lang, "coordinators.merge", { name: name })) + "</button>";
          }
        });
        if (!sameSeen && paused && paused.reason === "identity_conflict") {
          lines.push(["gone", T(lang, "coordinators.gone"), ""]);
          if (admin) buttons += btn("data-merge-resume", T(lang, "coordinators.resume"));
        }
      }
    }
    return lines.map(function (l) { return '<span class="ho-line' + l[2] + '" data-coordinator-line="' + l[0] + '">' + esc(l[1]) + "</span>"; }).join("")
      + (buttons ? '<span class="ho-act">' + buttons + "</span>" : "");
  }
  /** 진행 막대의 값(0~100) — 모르면 null(막대는 값 없이 돈다). */
  function handoverProgressValue(done, total) {
    if (!isNum(done) || !isNum(total) || total <= 0) return null;
    return Math.max(0, Math.min(100, Math.round(done * 100 / total)));
  }
  /** 옮겨 갈 주소. 토큰은 조각으로만 싣고 그대로 둔다(변환 없음, 서버로 가지 않는다). 토큰이 없거나 형식이 틀리면
      조각이 없다. http(s) 가 아니면 null. */
  function handoverMovedUrl(toUrl, token) {
    var u;
    try { u = new URL(String(toUrl)); } catch (e) { return null; }
    if (u.protocol !== "http:" && u.protocol !== "https:") return null;
    var base = u.origin + u.pathname.replace(/\/+$/, "");
    return base + "/" + (typeof token === "string" && MOVED_TOKEN_RE.test(token) ? "#/moved/" + token : "");   // mutcheck: m9-web-move-without-token
  }
  /** 받은 토큰을 쓸까. 저장값이 없거나 이 출처가 그 값을 거절(401 · 403)할 때만 쓴다. 망 오류 · 그 밖의 답은 모름이라 두다. */
  function handoverMovedDecision(stored, status) {
    if (!stored) return "use";
    if (status === 401 || status === 403) return "use";   // mutcheck: m9-web-moved-ignores-rejected-token
    return "keep";   // mutcheck: m9-web-moved-overwrites-valid-token
  }
  var handoverPure = {
    HANDOVER_POLL_MS: HANDOVER_POLL_MS, MOVED_GO_MS: MOVED_GO_MS,
    targetsMap: handoverTargetsMap, controlHtml: handoverControlHtml, bannerHtml: handoverBannerHtml,
    coordinatorsHtml: coordinatorsBannerHtml,
    resultHtml: function (v, lang) { return handoverResultHtml(v, lang); },
    phaseText: function (v, lang) { return handoverPhaseText(v, lang); },
    progressValue: handoverProgressValue, movedUrl: handoverMovedUrl, movedDecision: handoverMovedDecision
  };

  var storePure = {
    parseRoute: parseRoute, releaseRepos: releaseRepos, setupSummary: setupSummary, fingerprintText: fingerprintText,
    dirFiles: dirFiles, verifiedCell: verifiedCell, secretRowModel: secretRowModel, dropAccept: dropAccept,
    mirrorAge: mirrorAge, rowState: rowState, rowOpen: rowOpen, setupHead: setupHead, sourceHead: sourceHead,
    naRowText: naRowText, makeStoreApi: makeStoreApi, ROW_GLYPH: ROW_GLYPH, STORE_STALE_SECONDS: STORE_STALE_SECONDS,
    // 심사 패널 본체 · Store 행 · Build·upload 행
    verdictTone: verdictTone, bannerDecision: bannerDecision, reviewPlanVerdict: reviewPlanVerdict, nMatches: nMatches,
    platformParam: platformParam, submitDecision: submitDecision, reviewBody: reviewBody, resultIsCurrent: resultIsCurrent,
    panelPill: panelPill, panelOpen: panelOpen, fieldCounter: fieldCounter, listingFields: listingFields,
    screenshotGroups: screenshotGroups, reviewInfoModel: reviewInfoModel, versionStrip: versionStrip, resultModel: resultModel,
    refusalText: refusalText, storeRowModel: storeRowModel, rowsById: rowsById, basisText: basisText, buildLayers: buildLayers,
    roleFinishedAt: roleFinishedAt,
    storeCheckModel: storeCheckModel, STORE_CHECK_STATES: STORE_CHECK_STATES,
    buildRowModel: buildRowModel, FIELD_LIMITS: FIELD_LIMITS, NOTES_LIMIT: NOTES_LIMIT, IOS_FIELDS: IOS_FIELDS, PLAY_FIELDS: PLAY_FIELDS,
    // 릴리스 드라이버 스테퍼 · GitHub 카드
    driverStage: driverStage, stepperModel: stepperModel, driverRow: driverRow, driverActions: driverActions, rehearsalBody: rehearsalBody,
    confirmNDecision: confirmNDecision, githubCardModel: githubCardModel, DRIVER_STAGES: DRIVER_STAGES,
    nModeDefault: nModeDefault, nModeOf: nModeOf, nReason: nReason, nSendValue: nSendValue,
    planVersionGuess: planVersionGuess, PLAN_VERSION_RE: PLAN_VERSION_RE,
    // 바텀시트 (§4.1) — 최상단 막대(`releaseBarModel`)가 여기로 들어왔다(결정 Q6)
    sheetModel: sheetModel, sheetStages: sheetStages, sheetRemaining: sheetRemaining,
    sheetStagesDeclared: sheetStagesDeclared, SHEET_UPLOAD_BAD: SHEET_UPLOAD_BAD,
    versionRunning: versionRunning, SHEET_STAGES: SHEET_STAGES,
    storeValueText: storeValueText, latestVerified: latestVerified, notCheckedCount: notCheckedCount,
    // 버전 목록 · 새 버전 대화상자 · 상태 띠 (워크플랜 §3.1)
    storeHash: storeHash, bumpLastNumber: bumpLastNumber, liveVersions: liveVersions, nextVersionHint: nextVersionHint,
    versionNameCheck: versionNameCheck, versionTitle: versionTitle, versionRowModel: versionRowModel,
    versionListModel: versionListModel, statusStripModel: statusStripModel, VERSION_POLL_MS: VERSION_POLL_MS,
    // W3 버전 페이지 본문 — 값·출처 · diff · 자동 저장 본문 · 남의 편집 · 저장 배지 (§3.1)
    PREFILL_KEYS: PREFILL_KEYS, VERSION_GROUPS: VERSION_GROUPS, VERSION_SAVE_DEBOUNCE_MS: VERSION_SAVE_DEBOUNCE_MS,
    fieldLimit: fieldLimit, listingNorm: listingNorm, listingDiff: listingDiff, fieldLabelKey: fieldLabelKey,
    versionFieldModel: versionFieldModel, versionPageModel: versionPageModel, listingPutBody: listingPutBody,
    remoteListingEdits: remoteListingEdits, saveBadge: saveBadge,
    // 출시 예약(M5s §4.5)
    goliveModel: goliveModel, goliveStatusApproved: goliveStatusApproved, GOLIVE_RESULT_TONE: GOLIVE_RESULT_TONE,
    goliveRefusalAction: goliveRefusalAction, goliveReleaseOf: goliveReleaseOf, goliveCanRelease: goliveCanRelease
  };

  // ═══════════════════════════════════════════════════════════════════════════
  // M12 — 이 브라우저는 어느 컴퓨터인가(docs/m12-workplan.md §4.1 ~ §4.5). 순수 함수다.
  // 컴퓨터는 상태 문서에서 만든 페이지 안의 모형이다: 메인(`local`) 하나와, 워커를 호스트 열쇠로
  // 묶은 원격 컴퓨터들. 이 브라우저가 어느 컴퓨터인지는 사람이 고른 것 → 토큰 → 화면 주소 →
  // 접속한 주소(추정) 순으로 본다. 끝내 모르면 서버 기준이고 그 숫자에 주인 이름을 단다.
  // ═══════════════════════════════════════════════════════════════════════════
  /** 첫 `/api/here` 답을 기다리는 시한(ms). 넘으면 「모름」으로 그린다(약속 R④). */
  var HERE_WAIT_MS = 3000;
  /** `/api/here` 요청 하나가 끝나기를 기다리는 시한(ms). 넘으면 요청을 끊고 네트워크 오류처럼 다룬다. */
  var HERE_FETCH_MS = 10000;
  var HERE_OWNER_MAX = 24;
  var LOOPBACK_HOSTS = ["localhost", "127.0.0.1", "[::1]", "::1"];
  function isLoopbackHost(host) { return LOOPBACK_HOSTS.indexOf(host) !== -1; }
  function isRemoteLane(w) { return !!(w && typeof w.worker === "string" && w.worker); }
  function serverWorkers(status) { return status && status.server && Array.isArray(status.server.workers) ? status.server.workers : null; }

  /** 다중 머신: `server.workers[]` 에 원격 워커 레인이 하나라도 있는 서버. */
  function multiMachine(status) {
    var ws = serverWorkers(status);
    return !!ws && ws.some(isRemoteLane);
  }

  /** 이름이 너비 `max` 를 넘으면 앞 토막 + 「…」 + 뒤 토막(`midSplit`). 전문은 부르는 쪽이 `title` 에 둔다. */
  function nameCap(text, max) {
    var s = text == null ? "" : String(text);
    if (textWidth(s) <= max) return s;
    var tail = midSplit(s)[1] || Array.from(s).slice(-6).join("");
    var budget = max - 1 - textWidth(tail);
    var head = "", used = 0;
    Array.from(s).some(function (ch) {
      var w = charWidth(ch);
      if (used + w > budget) return true;
      head += ch; used += w;
      return false;
    });
    return head + "…" + tail;
  }

  /**
   * 상태 문서에서 컴퓨터 목록을 만든다. `local` 은 서버 자신(로컬 표본의 이름 → `server.machines[]` 의
   * `kind: "local"` → —), 원격 워커는 `host_key` 가 로컬과 같으면 `local` 에 붙고 같은 `host_key`
   * 끼리 한 컴퓨터다(`host_key` 가 null 인 워커는 혼자). 컴퓨터의 열쇠는 `local` 또는 그 컴퓨터의
   * 워커 가운데 이름순 첫째로 만든 `worker:<이름>` 이다.
   */
  function computerList(status) {
    var ws = serverWorkers(status) || [];
    var p0 = pool0(status);
    var localKey = null, localName = DASH;
    ws.forEach(function (w) { if (w && !isRemoteLane(w) && w.host_key && !localKey) localKey = w.host_key; });
    ((p0 && Array.isArray(p0.hosts)) ? p0.hosts : []).forEach(function (h) {
      if (h && h.source === "local" && h.name && localName === DASH) localName = h.name;
    });
    if (localName === DASH && status && status.server && Array.isArray(status.server.machines)) {
      status.server.machines.forEach(function (m) { if (m && m.kind === "local" && m.display_name && localName === DASH) localName = m.display_name; });
    }
    var local = { key: "local", name: localName, hostKey: localKey, workers: [], lanes: ws.filter(function (w) { return w && !isRemoteLane(w); }), remote: false };
    var byName = Object.create(null), names = [];
    ws.forEach(function (w) {
      if (!isRemoteLane(w)) return;
      var r = byName[w.worker];
      if (!r) { r = byName[w.worker] = { name: w.worker, hostKey: w.host_key || null, lanes: [] }; names.push(w.worker); }
      r.lanes.push(w);
    });
    names.sort();
    var groups = Object.create(null), remotes = [], byWorker = Object.create(null);
    names.forEach(function (n) {
      var r = byName[n];
      if (localKey && r.hostKey === localKey) { local.workers.push(n); byWorker[n] = "local"; return; }
      var g = r.hostKey ? groups[r.hostKey] : null;
      if (!g) {
        g = { key: "worker:" + n, name: n, hostKey: r.hostKey, workers: [], lanes: [], remote: true };
        remotes.push(g);
        if (r.hostKey) groups[r.hostKey] = g;
      }
      g.workers.push(n);
      g.lanes = g.lanes.concat(r.lanes);
      byWorker[n] = g.key;
    });
    // 이름표는 그 컴퓨터의 워커 이름을 ` · ` 로 이은 것이다. 열쇠는 이름순 첫째 워커로 그대로다
    remotes.forEach(function (g) { g.label = g.name = g.workers.join(" · "); });
    local.label = local.name;
    return { local: local, remotes: remotes, computers: [local].concat(remotes), byWorker: byWorker };
  }

  /** `GET /api/here` 의 컴퓨터 답을 이 상태 문서의 컴퓨터 열쇠로. 문서에 없는 워커뿐이면 null. */
  function answerComputer(list, ans) {
    var c = ans && ans.computer;
    if (!c || typeof c !== "object") return null;
    if (c.local === true) return { key: "local", name: list.local.name };
    var ws = Array.isArray(c.workers) ? c.workers : [];
    for (var i = 0; i < ws.length; i++) {
      var k = list.byWorker[ws[i]];
      if (k) return { key: k, name: computerName(list, k) };
    }
    if (!ws.length) return { key: "client", name: c.label ? String(c.label) : DASH };
    return null;
  }
  function computerName(list, key) {
    for (var i = 0; i < list.computers.length; i++) if (list.computers[i].key === key) return list.computers[i].name;
    return DASH;
  }
  /** 사람이 고른 값(`rcm.computer`)을 열쇠로. `{key}` · `{missing}` · null(알 수 없는 값). */
  function pickedKey(list, picked) {
    if (picked === "none") return { key: "none" };
    var m = /^(main|worker):(.+)$/.exec(picked || "");
    if (!m) return null;
    if (m[1] === "main") {
      if (m[2] === list.local.name) return { key: "local" };
      return list.byWorker[m[2]] ? { key: list.byWorker[m[2]] } : { missing: m[2] };
    }
    return list.byWorker[m[2]] ? { key: list.byWorker[m[2]] } : { missing: m[2] };
  }

  /**
   * 화면을 켠 컴퓨터. `here` 는 `/api/here` 의 답 — `undefined` 면 아직 안 물었고(찾는 중) `null` 이면
   * 물었는데 답이 없다(모름). 순서: ① 사람이 고른 것(토큰 답과 같은 컴퓨터를 골랐으면 토큰으로 본다)
   * ② 토큰 ③ 화면 주소가 루프백 ④ 접속한 주소(추정) ⑤ 모름. 고른 워커가 문서에 없으면 `missing` 을
   * 달고 ②~⑤ 로 자동으로 찾는다. 돌려주는 값: `{key, how, guess, missing, asking, tokenGuess, client,
   * name, serverOwned}`. `tokenGuess` 는 토큰 길이 답했을 때 그 길의 추정 여부이고 사람의 고름과 무관하다.
   */
  function hereComputer(status, picked, here, pageHost, viaLink) {
    var list = computerList(status);
    var tokenAns = here && here.how === "token" ? answerComputer(list, here) : null;
    var tokenGuess = null;
    if (tokenAns) {
      // 링크로 바꿔 받은 토큰이나 루프백 화면에서 로컬을 가리킨 토큰은 주소를 대조하지 않고도 확실이다
      tokenGuess = here.guess === true && !viaLink && !(isLoopbackHost(pageHost) && tokenAns.key === "local");   // mutcheck: here-token-guess-follows-pick
    }
    var out = function (key, how, guess, name, missing) {
      return {
        key: key, how: how, guess: guess, missing: missing || null, asking: false, tokenGuess: tokenGuess,
        client: key === "client", name: name, serverOwned: key === null || key === "none" || key === "client"
      };
    };
    var missing = null;
    var pk = typeof picked === "string" && picked ? pickedKey(list, picked) : null;
    if (pk && pk.key) {   // mutcheck: here-picked-loses-to-token
      var sameAsToken = tokenAns && tokenAns.key === pk.key;
      // 사람이 토큰 답과 같은 컴퓨터를 골랐으면 확인한 것으로 본다(guess 거짓) — `tokenGuess` 는 그대로다
      return out(pk.key, sameAsToken ? "token" : "picked", false,
        pk.key === "none" ? list.local.name : computerName(list, pk.key));
    }
    if (pk && pk.missing) missing = pk.missing;   // mutcheck: here-picked-missing-goes-server
    if (tokenAns) return out(tokenAns.key, "token", !!tokenGuess, tokenAns.name, missing);
    if (isLoopbackHost(pageHost)) return out("local", "page", false, list.local.name, missing);
    var addrAns = here && here.how === "address" ? answerComputer(list, here) : null;
    if (addrAns && addrAns.key !== "client") return out(addrAns.key, "address", true, addrAns.name, missing);
    var unknown = out(null, null, false, list.local.name, missing);
    unknown.asking = here === undefined;   // mutcheck: here-asking-reads-as-unknown
    return unknown;
  }

  /** 고르기 줄의 글 · 속성(`data-here-how` · `-guess` · `-token-guess`). 이름은 줄여 넣고 전문은 `full`. */
  function hereLine(status, hc, lang) {
    var list = computerList(status);
    var server = list.local.name;
    var make = function (cap) {
      var nm = function (n) { return cap ? nameCap(n, HERE_OWNER_MAX) : n; };
      var basis;
      if (hc.asking) basis = T(lang, "here.basis_asking", { name: nm(server) });
      else if (hc.key === null) basis = T(lang, "here.basis_server", { name: nm(server) });
      else if (hc.key === "none") basis = T(lang, "here.basis_all", { name: nm(server) });
      else if (hc.key === "client") basis = T(lang, hc.guess ? "here.basis_client_guess" : "here.basis_client", { name: nm(hc.name) });
      else basis = T(lang, hc.guess ? "here.basis_guess" : "here.basis", { name: nm(hc.name) });   // mutcheck: here-guess-label-dropped
      if (hc.missing) basis += " · " + T(lang, "here.picked_missing", { name: nm(hc.missing) });
      return basis;
    };
    return {
      basis: make(true), full: make(false), how: hc.how || "", guess: hc.guess ? "true" : "false",
      tokenGuess: hc.tokenGuess === null || hc.tokenGuess === undefined ? "" : String(hc.tokenGuess)
    };
  }

  /** 압력 판정의 이력 기억 열쇠 — 같은 이름의 로컬 표본과 워커 표본이 서로의 이력을 쓰지 않게(F20). */
  function hostKey(host) { return (host && host.source ? host.source : "") + ":" + (host && host.name ? host.name : ""); }
  function pressureMemo(memo, host) {
    if (!host) return hostPressure(host);
    var key = hostKey(host);   // mutcheck: here-verdict-key-name-only
    var hp = hostPressure(host, memo[key]);
    memo[key] = hp.verdict;
    return hp;
  }

  /**
   * 호스트 칸이 그릴 표본. `{state: ok|none|down|unavailable, host, name, server, pool}`. 로컬 컴퓨터는 기본
   * 풀의 로컬 표본, 원격 컴퓨터는 그 워커들의 표본 가운데 가장 새 것이다. 그 컴퓨터의 표본이 없으면 메인
   * 숫자로 채우지 않고 끊겼는지 · 아직 없는지 · 못 읽었는지를 말한다. 모름 · 전체 보기 · 워커 없는 컴퓨터는
   * 오늘처럼 서버 표본이고 `server: true`.
   */
  function hereSample(status, hc) {
    var list = computerList(status);
    var p0 = pool0(status);
    var key = hc ? hc.key : null;
    var comp = null;
    list.computers.forEach(function (c) { if (c.key === key) comp = c; });
    if (!comp) {
      if (p0 && p0.hosts === null) return { state: "unavailable", host: null, name: list.local.name, server: true, pool: p0 };
      var h0 = p0 && Array.isArray(p0.hosts) && p0.hosts.length ? p0.hosts[0] : null;
      // 컴퓨터가 여럿이면 기본 풀 목록의 앞에는 로컬 표본이 오지만 아직 없을 때는 워커 표본이 첫째일 수 있다 —
      // 서버의 이름을 달 수 있는 것은 로컬 표본뿐이다. 컴퓨터가 하나인 서버는 오늘처럼 첫 표본(D2)
      if (h0 && multiMachine(status) && h0.source !== "local") {   // mutcheck: here-worker-sample-labelled-server
        h0 = null;
        p0.hosts.forEach(function (h) { if (h && h.source === "local" && !h0) h0 = h; });
      }
      return h0 ? { state: "ok", host: h0, name: h0.name || list.local.name, server: true, pool: p0 }
        : { state: "none", host: null, name: list.local.name, server: true, pool: p0 };
    }
    if (comp.key === "local") {
      if (p0 && p0.hosts === null) return { state: "unavailable", host: null, name: list.local.name, server: false, pool: p0 };
      var lh = null;
      ((p0 && p0.hosts) || []).forEach(function (h) { if (h && h.source === "local" && !lh) lh = h; });
      return lh ? { state: "ok", host: lh, name: lh.name || list.local.name, server: false, pool: p0 }
        : { state: "none", host: null, name: list.local.name, server: false, pool: p0 };
    }
    var best = null;
    poolsOf(status).forEach(function (p) {
      ((p && Array.isArray(p.hosts)) ? p.hosts : []).forEach(function (h) {
        if (!h || h.source !== "worker" || comp.workers.indexOf(h.name) === -1) return;
        var at = parseIso(h.sampled_at) || 0, bat = best ? parseIso(best.sampled_at) || 0 : -1;
        if (!best || at > bat || (at === bat && String(h.name) < String(best.name))) best = h;
      });
    });
    if (best) return { state: "ok", host: best, name: best.name || comp.name, server: false, pool: null };
    var nullPool = null;
    comp.lanes.forEach(function (l) {
      poolsOf(status).forEach(function (p) { if (p && p.name === l.pool && p.hosts === null && !nullPool) nullPool = p; });
    });
    if (nullPool) return { state: "unavailable", host: null, name: comp.name, server: false, pool: nullPool };
    var allDown = comp.lanes.length > 0 && comp.lanes.every(function (l) { return l.state === "down"; });
    return { state: allDown ? "down" : "none", host: null, name: comp.name, server: false, pool: null };   // mutcheck: here-host-down-reads-as-no-sample
  }
  /** 호스트 칸 이름표의 주인 — 서버 표본이면 「이름(서버)」. */
  function hostOwnerText(sample, lang) {
    return sample.server ? T(lang, "here.server_owner", { name: sample.name }) : sample.name;
  }
  /** 호스트 칸 이름표 글 — 렌더와 1초 틱이 같은 함수를 쓴다(틱이 주인 이름을 지우지 않게, F38). */
  function hostLabText(ageText, owner, lang) {
    if (!owner) return ageText == null ? T(lang, "summary.host") : T(lang, "summary.host_sampled", { age: ageText });
    var name = nameCap(owner, HERE_OWNER_MAX);   // mutcheck: here-name-not-capped
    return ageText == null ? T(lang, "here.host_of", { name: name }) : T(lang, "here.host_sampled", { name: name, age: ageText });
  }

  /** 도는 잡이 붙는 컴퓨터 열쇠(§4.8): 레인의 `job_id` → `ran_on` 이 원격 워커 → `ran_on` 이 로컬 이름. */
  function runKey(status, list, row) {
    var ws = serverWorkers(status) || [];
    for (var i = 0; i < ws.length; i++) {
      if (ws[i] && ws[i].job_id === row.id) return ws[i].worker ? (list.byWorker[ws[i].worker] || null) : "local";
    }
    if (row.ran_on && list.byWorker[row.ran_on]) return list.byWorker[row.ran_on];
    if (row.ran_on && row.ran_on === list.local.name) return "local";
    return null;
  }
  function targetKey(list, row) { return row.target_worker && list.byWorker[row.target_worker] ? list.byWorker[row.target_worker] : null; }
  function isRunningRow(row) { return row.state === "running" || row.state === "cancelling"; }
  function knownComputer(hc) { return !!hc && hc.key !== null && hc.key !== "none" && hc.key !== "client"; }

  /**
   * 다중 머신에서 컴퓨터를 알면 「내 작업」은 토큰의 작업 + 이 컴퓨터에서 도는 작업 + 이 컴퓨터를 지정한
   * 대기 작업의 합집합이다(한 잡은 한 번). 줄마다 표지 하나(`tag`: mine · joined · running · targeted).
   * 큐를 못 읽으면 토큰이 있든 없든 unknown 이다. 단일 머신 · 모름 · 워커 없는 컴퓨터는 오늘의 `yourJobs`.
   */
  function hereYours(status, me, hc, lang) {
    if (!knownComputer(hc) || !multiMachine(status)) return yourJobs(status, me, lang);
    var q = queueOf(status);
    if (!Array.isArray(q)) return { kind: "unknown", lines: [], more: 0 };
    var list = computerList(status), rows = [], tags = {};
    q.forEach(function (row) {
      var tag = null;
      if (isMine(row, me)) tag = row.requester && row.requester.name === me ? "mine" : "joined";
      else if (isRunningRow(row) && runKey(status, list, row) === hc.key) tag = "running";
      else if (!isRunningRow(row) && targetKey(list, row) === hc.key) tag = "targeted";
      if (tag) { rows.push(row); tags[row.id] = tag; }
    });
    var sorted = sortQueue(rows);
    var lines = sorted.slice(0, 2).map(function (row) {
      var l = yourLine(row, status, lang);
      l.tag = tags[row.id];
      l.tagText = T(lang, "here.tag_" + l.tag);
      return l;
    });
    return { kind: sorted.length ? "list" : "none", lines: lines, more: Math.max(0, sorted.length - 2), addToken: !me };
  }

  /**
   * 「확인이 필요한 작업」의 줄을 이 컴퓨터 · 공통 · 다른 컴퓨터로 나눈다. 이 컴퓨터와 공통은 오늘처럼 그리고
   * 다른 컴퓨터의 줄은 `others` 로 접는다. 이 컴퓨터와 공통이 0 이고 다른 컴퓨터가 있으면 `clear_here` —
   * 서버 전체의 긍정 문구를 쓰지 않는다. 큐를 못 읽었거나 단일 머신이면 `nm` 그대로다.
   */
  function hereNeedsLook(nm, status, hc, me) {
    if (!knownComputer(hc) || !multiMachine(status) || !nm || nm.kind !== "list") return nm;
    var list = computerList(status), rows = {}, holds = {};
    (queueOf(status) || []).concat(scheduledOf(status).rows).forEach(function (r) { if (r) rows[r.id] = r; });
    (holdsOf(status) || []).forEach(function (h) { holds[h.job_id] = h; });
    var keep = [], others = [];
    nm.lines.forEach(function (l) {
      var keys = [];
      var row = rows[l.jobId], hold = l.reason === "irreversible_hold" ? holds[l.jobId] : null;
      if (hold) keys.push(hold.worker ? (list.byWorker[hold.worker] || null) : "local");
      else if (row) {
        if (isMine(row, me)) keys.push(hc.key);
        if (isRunningRow(row)) keys.push(runKey(status, list, row)); else keys.push(targetKey(list, row));
      }
      keys = keys.filter(function (k) { return k; });
      if (keys.length && keys.indexOf(hc.key) === -1) others.push(l); else keep.push(l);
    });
    if (!others.length) return nm;
    if (!keep.length && !nm.partial) return { kind: "clear_here", lines: [], others: others.length, otherLines: others };
    var out = {};
    Object.keys(nm).forEach(function (k) { out[k] = nm[k]; });
    out.lines = keep; out.others = others.length; out.otherLines = others;
    return out;
  }

  // ── 워커 절 (M12 PR3 §4.7 ~ §4.9) ──
  /** 카드의 지정 대기 줄과 풀 머리 줄이 `#id` 를 늘어놓는 수. 나머지는 「+n」. */
  var BOARD_IDS_SHOWN = 2;
  //: 큐 계산이 로컬 레인의 워커에 붙이는 이름(서버 `LOCAL_MACHINE_NAME`) — 로컬 카드의 예상 대기를 찾는다
  var LOCAL_NAME = "@local";
  /** 바닥 줄 가운데 사람이 봐야 하는 것(할 수 있는 워커 없음 · 목록에 없는 워커)이 붙이는 `#id` 의 수. */
  var BOARD_FOOT_IDS = 3;
  var BOARD_OPEN_KEY = "rcm.board";
  /** 폰 폭(720 이하)에서 카드가 두 줄로 접힌다. 시험 · 화면 둘 다 이 식을 쓴다. */
  var BOARD_NARROW_QUERY = "(max-width: 720px)";
  function boardEmptyFloor() {
    return { any: { ids: [], count: 0, plus: false }, noMachine: { ids: [] }, targetAbsent: { ids: [] }, unknownRunning: { ids: [] } };
  }
  function boardEmpty(kind) {
    return { kind: kind, queueKnown: true, queueError: null, queueCode: null, head: { n: 0, running: 0, waiting: 0 },
      pools: [], cards: [], floor: boardEmptyFloor() };
  }
  /** 워커 절이 보이는가 — 큐 화면이고, 원격 워커가 있거나 워커 목록을 읽지 못했을 때(읽지 못한 것을 숨기지 않는다). */
  function boardShown(status, view) {
    return view === "queue" && (multiMachine(status) || serverWorkers(status) === null);   // mutcheck: board-visible-on-other-views
  }
  function boardOpenParse(text) {
    var out = Object.create(null);   // 이름이 `constructor` 인 워커가 상속된 값을 「열림」으로 읽지 않도록
    try {
      var o = JSON.parse(text || "{}");
      if (o && typeof o === "object" && !Array.isArray(o)) Object.keys(o).forEach(function (k) { if (o[k] === true) out[k] = true; });
    } catch (e) { /* 깨진 기억은 비운 것과 같다 */ }
    return out;
  }
  function boardPosKey(r) { return isNum(r.position) ? r.position : 1e9; }
  function boardWorkerLane(w) {
    return { lane: w.lane, state: w.state || "idle", jobId: isNum(w.job_id) ? w.job_id : null, row: null, grace: false, since: w.since || null,
      holdCpu: w.hold_code === "cpu_busy" && w.hold_detail && isNum(w.hold_detail.cpu_busy) ? w.hold_detail.cpu_busy : null, holdCode: w.hold_code || null };
  }
  /** 카드 한 장의 상태 낱말(내부 값): 모든 레인이 down 이면 down, 하나라도 busy 면 busy, 남은 레인이 모두 held 면 held. */
  function boardCardState(lanes) {
    if (!lanes.length) return "none";
    if (lanes.every(function (l) { return l.state === "down"; })) return "down";
    if (lanes.some(function (l) { return l.state === "busy"; })) return "busy";
    var alive = lanes.filter(function (l) { return l.state !== "down"; });
    if (alive.length && alive.every(function (l) { return l.state === "held"; })) return "held";
    return "idle";
  }
  /** 그 워커(또는 로컬)의 표본: 로컬은 기본 풀의 로컬 표본, 원격은 그 이름의 워커 표본 가운데 가장 새 것. */
  function boardSample(status, worker) {
    var best = null;
    if (!worker) {
      var p0 = pool0(status);
      ((p0 && Array.isArray(p0.hosts)) ? p0.hosts : []).forEach(function (h) { if (h && h.source === "local" && !best) best = h; });
      return best;
    }
    poolsOf(status).forEach(function (p) {
      ((p && Array.isArray(p.hosts)) ? p.hosts : []).forEach(function (h) {
        if (!h || h.source !== "worker" || h.name !== worker) return;
        var at = parseIso(h.sampled_at) || 0, bat = best ? parseIso(best.sampled_at) || 0 : -1;
        if (!best || at > bat) best = h;
      });
    });
    return best;
  }
  /**
   * 워커 절의 모형. 돌려주는 값의 `kind`: `hidden`(원격 워커 없음 — 아무것도 그리지 않는다) · `no_workers`(워커
   * 목록을 읽지 못함 — 알림 띠) · `ok`. 카드는 워커 하나(로컬 레인은 카드 하나)이고 풀별로 묶는다. 도는 잡은
   * 레인의 `job_id` → `ran_on` → 로컬 이름 차례로 붙이고(§4.8), 기다리는 잡은 표(§4.9)의 첫 줄에만 센다. 큐를
   * 못 읽으면(`queueKnown` 거짓) 카드만 그리고 아무것도 세지 않는다 — 0 을 지어내지 않는다.
   */
  function boardModel(status, lang, hc) {
    if (!status) return boardEmpty("hidden");
    var ws = serverWorkers(status);
    if (ws === null) return boardEmpty("no_workers");
    if (!multiMachine(status)) return boardEmpty("hidden");
    var list = computerList(status);
    var pools = poolsOf(status);
    var defName = pools.length ? pools[0].name : "default";
    var paused = !!(status.server && status.server.paused);
    var byKey = Object.create(null), order = [];
    var cardFor = function (worker, pool) {
      var key = worker || "@main";
      if (!byKey[key]) {
        byKey[key] = {
          key: key, name: worker || list.local.name, worker: worker || null, local: !worker, pool: pool || defName, lanes: [], extraRows: [],
          running: [], assigned: { ids: [], known: true }, paused: paused, sameAs: null, here: "", sample: null, noLanes: false
        };
        order.push(key);
      }
      return byKey[key];
    };
    var localCard = cardFor(null, null);
    ws.forEach(function (w) {
      if (!w) return;
      var c = isRemoteLane(w) ? cardFor(w.worker, w.pool) : localCard;
      if (!c.lanes.length && w.pool) c.pool = w.pool;
      c.lanes.push(boardWorkerLane(w));
    });
    var cards = order.map(function (k) { return byKey[k]; });
    cards.forEach(function (c) {
      c.lanes.sort(function (a, b) { return (a.lane || 0) - (b.lane || 0); });
      c.state = boardCardState(c.lanes);
      c.noLanes = c.lanes.length === 0;
      c.sample = boardSample(status, c.worker);
      // 표본이 없는 까닭이 「아직 안 왔다」인지 「읽지 못했다」인지 가른다 — 모르는 것을 다른 사실로 말하지 않는다
      c.sampleState = c.sample ? "ok" : poolsOf(status).some(function (p) { return p && p.name === c.pool && p.hosts === null; }) ? "unavailable" : "none";
      c.hold = null;
      var cpus = c.lanes.filter(function (l) { return l.state === "held" && isNum(l.holdCpu); }).map(function (l) { return l.holdCpu; });
      if (c.state === "held" && cpus.length) c.hold = { cpu: Math.round(Math.max.apply(null, cpus)) };
      var downs = c.lanes.filter(function (l) { return l.state === "down" && l.since; }).map(function (l) { return l.since; }).sort();
      c.downSince = downs.length ? downs[0] : null;
      if (c.worker && list.byWorker[c.worker] === "local") c.sameAs = list.local.name;
      if (hc && hc.key && knownComputer(hc)) {
        var mine = c.local ? hc.key === "local" : list.byWorker[c.worker] === hc.key;
        if (mine) c.here = hc.guess ? "guess" : "yes";
      }
    });
    var q = queueOf(status);
    var known = Array.isArray(q);
    var floor = boardEmptyFloor();
    var poolShared = Object.create(null);
    var totals = { running: 0, waiting: 0 };
    var remoteNames = Object.create(null);
    cards.forEach(function (c) { if (c.worker) remoteNames[c.worker] = c; });
    var attachRunning = function (r) {
      totals.running++;
      var target = null, laneNo = r.lane, i, c;
      for (i = 0; i < cards.length && !target; i++) {
        c = cards[i];
        for (var j = 0; j < c.lanes.length; j++) {
          if (c.lanes[j].state === "busy" && c.lanes[j].jobId === r.id && !c.lanes[j].row) { target = c; laneNo = c.lanes[j].lane; break; }
        }
      }
      // 로컬 이름과 원격 워커 이름이 같으면 어느 쪽인지 모른다(§4.8 규칙 4)
      var ambiguous = !!r.ran_on && r.ran_on === list.local.name && !!remoteNames[r.ran_on];
      if (!target && !ambiguous && r.ran_on && remoteNames[r.ran_on]) target = remoteNames[r.ran_on];
      if (!target && !ambiguous && r.ran_on && r.ran_on === list.local.name) target = localCard;
      if (!target || target.noLanes) { floor.unknownRunning.ids.push(r.id); return; }
      target.running.push(r.id);
      var slot = null;
      target.lanes.forEach(function (l) { if (!slot && l.lane === laneNo && !l.row) slot = l; });
      var grace = r.reason === "worker_unreachable_grace";
      if (slot) { slot.row = r; slot.grace = grace; }
      else target.extraRows.push({ row: r, grace: grace });
    };
    var anyNames = Object.create(null);
    var attachWaiting = function (r, poolName) {
      totals.waiting++;
      if (r.target_worker) {
        var c = remoteNames[r.target_worker];
        if (c) c.assigned.ids.push(r.id); else floor.targetAbsent.ids.push(r.id);
        return;
      }
      if (r.placement === "capable") {
        if (r.reason === "no_capable_machine") { floor.noMachine.ids.push(r.id); return; }
        floor.any.ids.push(r.id);
        var det = Array.isArray(r.placement_detail) ? r.placement_detail : [];
        if (det.length >= 8) floor.any.plus = true;
        det.forEach(function (n) { if (n && n.state === "eligible") anyNames[n.worker || n.display_name || n.machine || ""] = true; });
        return;
      }
      (poolShared[poolName] = poolShared[poolName] || []).push(r.id);
    };
    var rowOf = Object.create(null);
    if (known) {
      pools.forEach(function (p) {
        (p.queue || []).forEach(function (r) {
          if (!r) return;
          rowOf[r.id] = r;
          if (isRunningRow(r)) attachRunning(r); else attachWaiting(r, p.name);
        });
      });
    }
    floor.any.count = Object.keys(anyNames).filter(function (n) { return n; }).length;
    cards.forEach(function (c) {
      c.assigned.known = known;
      var rows = c.assigned.ids.map(function (id) { return rowOf[id]; });
      rows.sort(function (a, b) { return boardPosKey(a) - boardPosKey(b) || a.id - b.id; });
      c.assigned.ids = rows.map(function (r) { return r.id; });
      // 레인 줄은 큐가 읽힐 때만 행을 붙인다 — 못 읽으면 `job_id` 만 말한다
      if (!known) c.lanes.forEach(function (l) { l.row = null; });
    });
    var poolNames = Object.create(null);
    pools.forEach(function (p) { if (p && p.name) poolNames[p.name] = true; });
    cards.forEach(function (c) { poolNames[c.pool] = true; });
    Object.keys(poolShared).forEach(function (n) { poolNames[n] = true; });
    var names = Object.keys(poolNames).sort();
    names = [defName].concat(names.filter(function (n) { return n !== defName; }));
    var rank = function (c) { return c.local ? 0 : 1; };
    var outPools = [];
    names.forEach(function (n) {
      if (!poolNames[n]) return;
      var pc = cards.filter(function (c) { return c.pool === n; });
      pc.sort(function (a, b) { return rank(a) - rank(b) || (a.name < b.name ? -1 : a.name > b.name ? 1 : 0); });
      var shared = known ? { ids: (poolShared[n] || []).slice() } : null;
      if (!pc.length && !(shared && shared.ids.length)) return;
      outPools.push({ name: n, cards: pc, shared: shared });
    });
    var flat = [];
    outPools.forEach(function (p) { flat = flat.concat(p.cards); });
    var queueError = null, queueCode = null;
    if (!known) pools.forEach(function (p) { if (p && !queueError && !Array.isArray(p.queue)) { queueError = p.queue_error || null; queueCode = p.queue_error_code || null; } });
    return {
      kind: "ok", queueKnown: known, queueError: queueError, queueCode: queueCode,
      head: { n: flat.filter(function (c) { return !c.noLanes; }).length, running: totals.running, waiting: totals.waiting },
      pools: outPools, cards: flat, floor: floor
    };
  }
  /** 접힌 기억에서 지금 없는 워커의 칸을 지운다. 워커 목록을 읽지 못한 문서에서는 지우지 않는다. */
  function boardOpenPrune(open, m) {
    var out = Object.create(null);
    var keep = null;
    if (m && m.kind === "ok") { keep = Object.create(null); m.cards.forEach(function (c) { keep[c.key] = true; }); }
    Object.keys(open || {}).forEach(function (k) { if (!keep || keep[k]) out[k] = open[k]; });
    return out;
  }
  function boardHead(m, lang) {
    if (!m || m.kind !== "ok") return "";
    if (!m.queueKnown) return T(lang, "board.head_unknown", { n: m.head.n });
    return T(lang, "board.head", { n: m.head.n, running: m.head.running, waiting: m.head.waiting });
  }
  function boardJobBtn(id) { return '<button type="button" class="jlink" data-board-goto="' + id + '">#' + id + "</button>"; }
  /** `#a #b +n` — 앞 둘만 단추로, 나머지는 수로. 한 줄에 들어가도록 둘까지다(줄 높이가 수에 따라 바뀌지 않게). */
  function boardIdsHtml(ids, lang, max) {
    if (!ids.length) return "";
    max = max || BOARD_IDS_SHOWN;
    var shown = ids.slice(0, max).map(boardJobBtn).join("");
    var more = ids.length - max;
    return shown + (more > 0 ? '<span class="board-more">' + esc(T(lang, "board.more", { n: more })) + "</span>" : "");
  }
  /** 글 한 토막 + 그 뒤의 `#id` 단추들. 글은 모자라면 말줄임하고 단추는 줄지 않는다(눌리지 않으면 안 된다). */
  function boardTextHtml(text, idsHtml, noteCls) {
    return '<span class="board-t' + (noteCls ? " " + noteCls : "") + '">' + esc(text) + "</span>" + (idsHtml ? '<span class="board-ids">' + idsHtml + "</span>" : "");
  }
  function boardErrTail(lang, text, code) {
    if (code && I18N.has("error." + code)) return T(lang, "error." + code);
    return text || "";
  }
  /** 작업 줄 하나: `[레인 N ·] [끊겨 기다림] #id 프리셋 · 경과`. 안내 줄(쉬는 중 · 바쁨 · 끊김)은 `board-note` 다 — 잘리면 안 된다. */
  function boardLaneHtml(l, card, known, o, lang, showLane) {
    var prefix = showLane && isNum(l.lane) ? esc(T(lang, "board.lane", { lane: l.lane })) + " · " : "";
    var body, plain, note = false;
    var w = function (key, args) { plain = T(lang, key, args); note = true; return esc(plain); };
    var jobText = function (id, row, grace) {
      var s = "", t = "";
      if (grace) { var g = T(lang, "board.grace"); s += '<span class="board-tag">' + esc(g) + "</span>"; t += g + " "; }   // 꼬리표는 작업 줄의 앞에 둔다
      s += boardJobBtn(id);
      t += "#" + id;
      if (row && known) {
        var est = row.estimate || {};
        if (row.preset) { s += " " + esc(row.preset); t += " " + row.preset; }
        if (isNum(est.elapsed_seconds) || row.started_at) {
          var dur = fmtDuration(est.elapsed_seconds);
          s += " · " + (!grace && row.started_at ? '<span data-tick="elapsed" data-from="' + esc(row.started_at) + '">' + esc(dur) + "</span>" : esc(dur));
          t += " · " + dur;
        }
      }
      plain = t;
      return s;
    };
    if (l.row || (l.state === "busy" && l.jobId != null)) body = jobText(l.row ? l.row.id : l.jobId, l.row, l.grace);
    // 카드 머리가 이미 「연결 끊김」을 말한다. 끊긴 동안 기다리는 작업은 큐에만 있어서 큐를 못 읽으면 「작업 없음」이라 하지 못한다
    else if (l.state === "down") body = w(known ? "board.lane_down" : "board.state_down");   // mutcheck: board-down-lane-claims-no-job
    else if (l.state === "held") body = w("board.held_line");
    else if (l.state === "busy") body = w("board.state_busy");
    else body = w("board.idle_line");
    return '<div class="board-line board-lane' + (note ? " board-note" : "") + '" data-board-lane="' + (isNum(l.lane) ? l.lane : "") + '" title="'
      + esc((prefix ? T(lang, "board.lane", { lane: l.lane }) + " · " : "") + plain) + '">' + prefix + body + "</div>";
  }
  /** 부하 칸(한 줄). 표본이 없으면 왜 없는지 말한다. 끊긴 카드는 끊긴 지 얼마나 됐는지를 말한다. */
  function boardLoadHtml(c, o, lang) {
    var cls = "board-line board-load";
    if (c.state === "down") {
      return '<div class="' + cls + ' board-down board-note" data-board-load>' + esc(T(lang, "board.down_since", { age: fmtAgo(secondsSince(c.downSince, o.nowMs), lang) })) + "</div>";
    }
    var host = c.sample;
    var hp = pressureMemo(o.memo || {}, host);
    if (!host || hp.verdict === "no_sample") {
      return '<div class="' + cls + ' muted board-note" data-board-load>' + esc(T(lang, c.sampleState === "unavailable" ? "board.no_sample_read" : "board.no_sample")) + "</div>";
    }
    var vkey = "summary.verdict_" + (hp.verdict === "fine" || hp.verdict === "busy" || hp.verdict === "partial" ? hp.verdict : "unknown");
    var age = secondsSince(host.sampled_at, o.nowMs);
    var stale = host.stale || (isNum(age) && isNum(host.interval_seconds) && age > 3 * host.interval_seconds);
    var vals = T(lang, "board.load_values", { cpu: fmtPct(hp.cpu), mem: fmtPct(hp.mem), gpu: fmtPct(hp.gpu) });
    var full = T(lang, "board.load") + " " + vals + " · " + T(lang, vkey);
    // 숫자 셋만 보인다(판정 낱말은 폭을 먹어 잘렸다 — `title` 에 둔다). 85% 이상은 굵게 색을 입힌다. 숫자 자체가 글이라 색에만 기대지 않는다
    var mark = function (v, t) { return isNum(v) && v >= 85 ? '<b class="warn">' + esc(t) + "</b>" : esc(t); };
    var pieces = T(lang, "board.load_values", { cpu: "\u0000c\u0000", mem: "\u0000m\u0000", gpu: "\u0000g\u0000" });
    var html = esc(pieces).replace("\u0000c\u0000", mark(hp.cpu, fmtPct(hp.cpu))).replace("\u0000m\u0000", mark(hp.mem, fmtPct(hp.mem))).replace("\u0000g\u0000", mark(hp.gpu, fmtPct(hp.gpu)));
    return '<div class="' + cls + (stale ? "" : " board-note") + '" data-board-load data-verdict="' + hp.verdict + '" title="' + esc(full) + '"><span class="board-k">' + esc(T(lang, "board.load")) + "</span> " + html
      + (stale ? ' <span class="stale-badge">' + esc(T(lang, "host.stale", { dur: fmtDuration(age) })) + "</span>" : "") + "</div>";
  }
  /**
   * 부하 줄 밑의 한 칸 — 펼친 카드마다 늘 한 줄을 잡는다. 끊긴 카드는 저절로 이어진다는 말, 바빠서 기다리는 카드는
   * CPU 최댓값, 그 밖에는 빈 칸이다. 상태가 바뀌어도 카드 높이는 그대로다(§4.11).
   */
  function boardSlotHtml(c, lang) {
    if (c.state === "down") return '<div class="board-line board-down board-note" data-board-down-hint>' + esc(T(lang, "board.down_hint")) + "</div>";   // mutcheck: board-slot-not-reserved
    if (c.hold) return '<div class="board-line board-note" data-board-hold>' + esc(T(lang, "board.held_cpu", { cpu: c.hold.cpu })) + "</div>";
    return '<div class="board-line board-ph" aria-hidden="true"></div>';
  }
  /** 머리의 상태 낱말 — 낱말만이다. 숫자(CPU %)는 펼친 곳의 부하 줄에 있다. */
  function boardStateWord(c, lang) {
    return c.state === "none" ? T(lang, "board.no_lanes") : T(lang, "board.state_" + c.state);
  }
  /** 접힌 카드의 둘째 줄: 지금 도는 작업 하나(`gate · 3m`) + 기다리는 수. 끊긴 카드는 끊기기 전 작업을 그렇게 말한다. */
  function boardFoldedHtml(c, o, lang, known, runCount) {
    var first = null;
    c.lanes.forEach(function (l) { if (!first && (l.row || (l.state === "busy" && l.jobId != null))) first = l; });
    if (!first && c.extraRows.length) first = { row: c.extraRows[0].row, jobId: c.extraRows[0].row.id, grace: c.extraRows[0].grace };
    var main = "", tail = "";
    if (c.state === "down") {
      if (runCount) main = T(lang, "board.folded_down", { n: runCount });
      else main = T(lang, "board.down_hint");   // 머리가 이미 「연결 끊김」을 말한다 — 사람이 할 일이 없다는 말이 필요하다
      // 그 워커를 기다리는 작업 수는 접어도 보인다 — 못 읽으면 모른다고 한다
      if (!known) tail = T(lang, "board.folded_unknown");
      else if (c.assigned.ids.length) tail = T(lang, "board.folded_wait", { n: c.assigned.ids.length });   // mutcheck: board-folded-down-drops-waiting
      return '<div class="board-line board-folded" data-board-folded><span class="board-ft board-note">' + esc(main) + "</span>"
        + (tail ? '<span class="board-fq">·</span><span class="board-fq board-note">' + esc(tail) + "</span>" : "") + "</div>";
    }
    var job = "";
    if (first) {
      var row = first.row, id = row ? row.id : first.jobId;
      var est = (row && row.estimate) || {};
      job = row && known && row.preset ? row.preset : "#" + id;
      if (row && known && (isNum(est.elapsed_seconds) || row.started_at)) {
        var dur = fmtDuration(est.elapsed_seconds);
        job = esc(job) + " · " + (row.started_at && !first.grace ? '<span data-tick="elapsed" data-from="' + esc(row.started_at) + '">' + esc(dur) + "</span>" : esc(dur));
      } else job = esc(job);
    }
    var more = first && runCount > 1 ? "+" + (runCount - 1) : "";
    if (!known) tail = T(lang, "board.folded_unknown");
    else if (c.assigned.ids.length) tail = T(lang, "board.folded_wait", { n: c.assigned.ids.length });
    else if (!first) tail = T(lang, "board.folded_empty");
    // 작업 이름은 모자라면 줄고, `+N` · 기다리는 수는 줄지 않는다
    return '<div class="board-line board-folded" data-board-folded>' + (job ? '<span class="board-ft">' + job + "</span>" : "")
      + (more ? '<span class="board-fq board-more">' + more + "</span>" : "")
      + (tail ? (job ? '<span class="board-fq">·</span>' : "") + '<span class="board-fq board-note">' + esc(tail) + "</span>" : "") + "</div>";
  }
  function boardCardHtml(c, m, o, lang) {
    var open = !o.narrow || !!(o.open && o.open[c.key]);
    var runCount = c.running.length;
    c.lanes.forEach(function (l) { if (l.state === "busy" && l.jobId != null && !l.row && c.running.indexOf(l.jobId) === -1) runCount++; });
    var word = boardStateWord(c, lang);
    var chips = [];
    if (c.local) chips.push(["main", T(lang, "board.main")]);
    if (c.paused) chips.push(["paused", T(lang, "worker.paused")]);
    if (c.sameAs) chips.push(["same", T(lang, "board.same_computer", { name: c.sameAs })]);
    if (c.here) chips.push(["here", T(lang, c.here === "guess" ? "board.this_computer_guess" : "board.this_computer")]);
    // 폰에서 접힌 카드는 구조를 말하는 칩(메인 · 같은 컴퓨터)을 접어 둔다 — 줄 하나를 아낀다
    if (!open) chips = chips.filter(function (x) { return x[0] === "here" || x[0] === "paused"; });
    // 큐를 못 읽으면 끊긴 카드의 「작업 중 0개」는 지어낸 수다 — 이름과 상태만 말한다
    var label = T(lang, c.state === "down" && !m.queueKnown ? "board.card_label_down_unknown" : "board.card_label", { name: c.name, state: word, running: runCount });
    var h = '<article class="board-card" data-board-card="' + esc(c.name) + '" data-state="' + c.state + '"' + (c.here ? ' data-here="' + (c.here === "guess" ? "guess" : "true") + '"' : "")
      + ' aria-label="' + esc(label) + '">';
    h += '<div class="board-head"><span class="board-name" title="' + esc(c.name) + '">' + midHtml(c.name) + "</span>";
    if (c.state !== "none") h += '<span class="board-state"><span class="board-glyph" aria-hidden="true"></span><span class="board-word">' + esc(word) + "</span></span>";
    if (o.narrow && c.state !== "none") {
      h += '<button type="button" class="board-toggle" data-board-toggle="' + esc(c.key) + '" aria-expanded="' + (open ? "true" : "false") + '" aria-label="'
        + esc(T(lang, open ? "board.collapse" : "board.expand", { name: c.name })) + '"><span class="board-chev" aria-hidden="true"></span></button>';
    }
    h += "</div>";
    h += '<span class="board-chips">' + chips.map(function (x) { return '<span class="board-chip" data-chip="' + x[0] + '">' + esc(x[1]) + "</span>"; }).join("") + "</span>";
    if (c.state === "none") return h + '<div class="board-line board-nolanes board-note">' + esc(T(lang, "board.no_lanes")) + "</div></article>";
    if (!open) return h + boardFoldedHtml(c, o, lang, m.queueKnown, runCount) + "</article>";
    // 부하 줄 밑 한 칸(CPU 최댓값 · 끊김 안내 · 빈 칸) — 숫자는 접힌 곳이 아니라 펼친 곳에 둔다
    h += '<div class="board-body">' + boardLoadHtml(c, o, lang) + boardSlotHtml(c, lang);
    var showLane = c.lanes.length > 1;
    c.lanes.forEach(function (l) { h += boardLaneHtml(l, c, m.queueKnown, o, lang, showLane); });
    c.extraRows.forEach(function (x) { h += boardLaneHtml({ lane: x.row.lane, state: "busy", jobId: x.row.id, row: x.row, grace: x.grace }, c, m.queueKnown, o, lang, showLane); });
    var a, aText;
    if (!c.assigned.known) { aText = T(lang, "board.assigned_unknown"); a = boardTextHtml(aText, "", "board-note"); }
    else if (c.assigned.ids.length) { aText = T(lang, "board.assigned", { n: c.assigned.ids.length }); a = boardTextHtml(aText, boardIdsHtml(c.assigned.ids, lang), "board-note"); }
    else { aText = T(lang, "board.assigned_none"); a = boardTextHtml(aText, "", "board-note"); }
    h += '<div class="board-line board-assigned" data-board-assigned title="' + esc(aText) + '">' + a + "</div>";
    h += '<div class="board-expect" data-board-expect hidden></div>';
    h += '<div class="board-actions" data-board-actions hidden></div>';   // 앞 묶음이 채울 자리. 관리 링크는 절 머리에 하나 있다
    return h + "</div></article>";
  }
  /** 풀 머리: 한 줄(`<풀> 풀 · 함께 기다리는 작업 N개` + `#id`)과 그 아래 안내 한 줄. 줄 수가 작업 수에 따라 바뀌지 않는다. */
  function boardPoolHtml(p, m, single, lang) {
    if (!p.shared) return m.queueKnown ? "" : '<div class="board-pool" data-board-pool-head><div class="board-pool-main">' + boardTextHtml(T(lang, "board.pool_shared_unknown", { pool: p.name }), "", "") + '</div><div class="board-pool-hint"></div></div>';
    var n = p.shared.ids.length, main, hint = "";
    var served = p.cards.some(function (c) { return !c.noLanes && c.state !== "down"; });   // mutcheck: board-pool-promise-without-worker
    if (!n) main = boardTextHtml(T(lang, single ? "board.shared_none" : "board.pool_shared_none", { pool: p.name }), "", "");
    else if (!served) {   // 이 풀에 일을 맡을 워커가 없다(없거나, 일을 안 돌리는 카드뿐이거나, 모두 끊겼다) — 기다려도 아무도 가져가지 않는다
      main = boardTextHtml(T(lang, "board.pool_no_workers", { pool: p.name, n: n }), boardIdsHtml(p.shared.ids, lang), "");
      hint = T(lang, "board.pool_no_workers_hint");
    } else {
      main = boardTextHtml(T(lang, single ? "board.shared" : "board.pool_shared", { pool: p.name, n: n }), boardIdsHtml(p.shared.ids, lang), "");
      hint = T(lang, "board.shared_hint");
    }
    return '<div class="board-pool' + (!n || served ? "" : " board-pool-bad") + '" data-board-pool-head><div class="board-pool-main">' + main + '</div><div class="board-pool-hint">' + esc(hint) + "</div></div>";
  }
  /** 바닥: 종류마다 한 줄. 아무 워커나 맡을 작업은 늘 있고, 나머지는 있을 때만 이 차례로 잇는다. 사람이 봐야 하는 둘에는 `#id` 를 붙인다. */
  function boardFootHtml(m, lang) {
    var line = function (text, idsHtml, cls) { return '<div class="board-foot-line' + (cls ? " " + cls : "") + '">' + boardTextHtml(text, idsHtml, "") + "</div>"; };
    if (!m.queueKnown) {
      var tail = boardErrTail(lang, m.queueError, m.queueCode);
      return line(T(lang, "board.queue_unknown") + (tail ? " · " + tail : ""), "", "");
    }
    var f = m.floor, n = f.any.ids.length, h = "";
    if (!n) h += line(T(lang, "board.any_none"), "", "");
    else if (!f.any.count) h += line(T(lang, "board.any_bare", { n: n }), "", "");
    else h += line(T(lang, f.any.plus ? "board.any_plus" : "board.any", { n: n, count: f.any.count }), "", "");
    if (f.noMachine.ids.length) h += line(T(lang, "board.no_machine", { n: f.noMachine.ids.length }), boardIdsHtml(f.noMachine.ids, lang, BOARD_FOOT_IDS), "board-foot-bad");
    if (f.targetAbsent.ids.length) h += line(T(lang, "board.target_absent", { n: f.targetAbsent.ids.length }), boardIdsHtml(f.targetAbsent.ids, lang, BOARD_FOOT_IDS), "board-foot-bad");
    if (f.unknownRunning.ids.length) h += line(T(lang, "board.unknown_worker", { n: f.unknownRunning.ids.length }), "", "");
    return h;
  }
  /** 모형 → 절 본문. `o`: `{lang, nowMs, narrow, open, memo}`. 순수 함수라 노드에서도 돈다. */
  function boardHtml(m, o) {
    o = o || {};
    var lang = o.lang || EN;
    if (!m || m.kind === "hidden") return "";
    if (m.kind === "no_workers") return '<div class="board-alert" role="alert" data-error="board">' + esc(T(lang, "board.workers_unknown")) + "</div>";
    var single = m.pools.length === 1;
    var h = '<div class="board-groups">';
    m.pools.forEach(function (p) {
      h += '<div class="board-group" style="--n:' + Math.max(1, p.cards.length) + '" data-board-pool="' + esc(p.name) + '">' + boardPoolHtml(p, m, single, lang)
        + '<div class="board-cards">' + p.cards.map(function (c) { return boardCardHtml(c, m, o, lang); }).join("") + "</div></div>";
    });
    return h + '</div><div class="board-foot" data-board-foot>' + boardFootHtml(m, lang) + "</div>";
  }

  // ── M7 PR5 — 워커 카드의 「예상 대기」 한 줄(§4.5, 묶음 사이 약속 A · P) ──
  // M12 가 펼친 카드에 비워 둔 자리 `[data-board-expect]` 를 채운다. 덧붙인 예상이라 M12 의 셈(`assigned` ·
  // 바닥 줄)을 바꾸지 않는다 — 카드 모형을 읽기만 하고 고치지 않는다.
  /** 그 대기 잡이 갈 것으로 보이는 워커 이름. 양보 중이면 고른 컴퓨터, 아니면 예상 레인의 워커, 둘 다 없으면 null. */
  function expectedWorker(r) {
    var c = r.routing_choice;
    if (c && typeof c === "object" && c.code === "yielded" && typeof c.machine === "string" && c.machine) return c.machine;
    var e = r.expected_lane;
    return e && typeof e === "object" && typeof e.worker === "string" && e.worker ? e.worker : null;
  }
  /** 상태 문서 + 카드 모형 → 카드 열쇠마다 `{ids}`. 「아무 워커나」 대기 잡만, 지정 잡 · 풀 잡 · 도는 잡은 넣지 않는다. */
  function expectedWaitModel(status, m) {
    var out = {};
    if (!m || m.kind !== "ok" || !Array.isArray(m.cards)) return out;
    var byName = Object.create(null), local = null;
    m.cards.forEach(function (c) {
      out[c.key] = { ids: [] };
      if (c.local) local = c; else if (c.worker) byName[c.worker] = c;
    });
    if (!m.queueKnown) return out;
    var rows = [];
    poolsOf(status).forEach(function (p) {
      (p && Array.isArray(p.queue) ? p.queue : []).forEach(function (r) {
        if (r && typeof r === "object" && isNum(r.id) && !isRunningRow(r) && !r.target_worker && r.placement === "capable") rows.push(r);
      });
    });
    rows.sort(function (a, b) { return boardPosKey(a) - boardPosKey(b) || a.id - b.id; });
    rows.forEach(function (r) {
      var name = expectedWorker(r);
      if (name === null) return;
      var card = name === LOCAL_NAME ? local : byName[name];
      if (card) out[card.key].ids.push(r.id);
    });
    return out;
  }
  function expectedIdsHtml(ids, lang) {
    var shown = ids.slice(0, BOARD_IDS_SHOWN).map(function (id) {
      return '<span class="board-eid"><span class="board-tag board-etag">' + esc(T(lang, "board.expect_tag")) + "</span>" + boardJobBtn(id) + "</span>";
    }).join("");
    var more = ids.length - BOARD_IDS_SHOWN;
    return shown + (more > 0 ? '<span class="board-more">' + esc(T(lang, "board.more", { n: more })) + "</span>" : "");
  }
  /** 자리 안의 한 줄. 늘 한 줄이라 카드의 줄 수가 대기 잡의 수로 바뀌지 않는다. */
  function expectedWaitHtml(entry, known, lang) {
    var ids = entry && Array.isArray(entry.ids) ? entry.ids : [];
    var text, idsHtml = "";
    if (!known) text = T(lang, "board.expect_unknown");
    else if (!ids.length) text = T(lang, "board.expect_none");
    else { text = T(lang, "board.expect", { n: ids.length }); idsHtml = expectedIdsHtml(ids, lang); }
    return '<div class="board-line board-assigned board-expected" data-board-expected title="' + esc(text) + '">' + boardTextHtml(text, idsHtml, "board-note") + "</div>";
  }

  /** 설치 링크 · 교체의 URL 조각을 받아 주소창에서 지우고 값을 그대로 돌려준다(형식이 맞을 때만, 아니면 null).
   *  `rcm.token` 에는 쓰지 않는다 — 값은 로그인 표(`lt-`)나 교체의 토큰이고 쓰는 쪽은 따로다(M12 §4.1.4). */
  var HASH_VALUE_RE = { "#/token/": /^lt-[A-Za-z0-9_-]{43}$/, "#/moved/": /^[A-Za-z0-9_-]{43}$/ };
  /** 로그인 표 교환의 시한(M8 §4.16, 약속 S). 넘으면 요청을 끊고 실패 갈래로 간다. */
  var LOGIN_EXCHANGE_MS = 8000;
  var LOGIN_TICKET_RE = /^lt-[A-Za-z0-9_-]{43}$/;
  function adoptHashToken(prefix, loc, hist) {
    loc = loc || (typeof location !== "undefined" ? location : null);
    hist = hist || (typeof history !== "undefined" ? history : null);
    var re = HASH_VALUE_RE[prefix];
    if (!re || !loc || typeof loc.hash !== "string" || loc.hash.indexOf(prefix) !== 0) return null;
    var value = loc.hash.slice(prefix.length);
    if (hist && typeof hist.replaceState === "function") hist.replaceState(null, "", (loc.pathname || "/") + (loc.search || "") + "#/");   // mutcheck: here-hash-token-left-in-url
    return re.test(value) ? value : null;
  }

  /** 답이 오거나 시한이 지나는 둘 가운데 먼저 오는 때에 풀린다. 시한 타이머는 시험이 바꿔 끼운다. */
  function raceDeadline(promise, ms, setTimer) {
    var set = setTimer || (typeof setTimeout !== "undefined" ? setTimeout : null);
    return new Promise(function (resolve) {
      var done = false;
      var fin = function (v) { if (!done) { done = true; resolve(v); } };
      set(function () { fin({ timedOut: true }); }, ms);   // mutcheck: here-wait-has-no-deadline
      Promise.resolve(promise).then(function (v) { fin({ timedOut: false, value: v }); }, function (e) { fin({ timedOut: false, error: e }); });
    });
  }

  /** 원격 워커의 「이름:살아 있음」 집합 — 다시 물을지 가르는 열쇠. 살아 있음은 `down` 아닌 레인이 하나라도. */
  function hereWorkerSig(status) {
    var ws = serverWorkers(status) || [], alive = {}, names = [];
    ws.forEach(function (w) {
      if (!isRemoteLane(w)) return;
      if (!(w.worker in alive)) { alive[w.worker] = false; names.push(w.worker); }
      if (w.state !== "down") alive[w.worker] = true;
    });
    names.sort();
    return names.map(function (n) { return n + ":" + (alive[n] ? 1 : 0); }).join(",");   // mutcheck: here-refresh-misses-worker-return
  }
  /** 새 상태 문서가 `/api/here` 를 다시 물어야 하나. 첫 문서는 이미 부팅이 물었다. 직전 물음이 네트워크
   *  오류였으면(`errored`) 다음 문서에서 한 번 더. */
  function hereRefreshPlan(prev, status) {
    var sig = hereWorkerSig(status), p = prev || {};
    if (p.sig === null || p.sig === undefined) return { refresh: !!p.errored, sig: sig };
    return { refresh: sig !== p.sig || !!p.errored, sig: sig };
  }

  var rcm = {
    HERE_WAIT_MS: HERE_WAIT_MS, multiMachine: multiMachine, computerList: computerList, hereComputer: hereComputer,
    hereLine: hereLine, hereSample: hereSample, hostOwnerText: hostOwnerText, hostLabText: hostLabText, nameCap: nameCap,
    hostKey: hostKey, pressureMemo: pressureMemo, hereYours: hereYours, hereNeedsLook: hereNeedsLook,
    boardModel: boardModel, boardShown: boardShown, boardHtml: boardHtml, boardHead: boardHead, boardOpenParse: boardOpenParse, boardOpenPrune: boardOpenPrune,
    adoptHashToken: adoptHashToken, makeLoginExchange: makeLoginExchange, LOGIN_EXCHANGE_MS: LOGIN_EXCHANGE_MS,
    raceDeadline: raceDeadline, hereRefreshPlan: hereRefreshPlan, hereWorkerSig: hereWorkerSig,
    DASH: DASH, esc: esc, fmtDuration: fmtDuration, fmtClock: fmtClock, fmtClockSeconds: fmtClockSeconds, fmtAgo: fmtAgo,
    fmtCoarse: fmtCoarse, fmtCountdown: fmtCountdown, fmtBytes: fmtBytes, fmtBytesPair: fmtBytesPair, fmtMemory: fmtMemory, fmtDisk: fmtDisk, fmtMb: fmtMb, fmtPct: fmtPct,
    ordinal: ordinal, truncate: truncate, stateWord: stateWord, stateGlyph: stateGlyph, personLabel: personLabel,
    reasonText: reasonText, confidenceBadge: confidenceBadge, etaText: etaText,
    elapsedText: elapsedText, notMoving: notMoving, yourJobs: yourJobs, isMine: isMine,
    holdChip: holdChip, logCompleteNote: logCompleteNote, drawerLogNote: drawerLogNote, drawerSubText: drawerSubText, drawerTakeDoc: drawerTakeDoc, queueEmptyKey: queueEmptyKey, stuckBand: stuckBand, heardLive: heardLive, laneClass: laneClass,
    scheduledOf: scheduledOf, scheduledRowModel: scheduledRowModel, notifyFailuresBadge: notifyFailuresBadge, cancelLocked: cancelLocked, hostPressure: hostPressure,
    jobStorageLine: jobStorageLine, hostRunsNoJobs: hostRunsNoJobs, hostFacts: hostFacts,
    queueHeader: queueHeader, sortQueue: sortQueue, workerPills: workerPills, workersCrowded: workersCrowded, workerName: workerName, hostCards: hostCards, headerNote: headerNote, progressHead: progressHead, progressHeadHtml: progressHeadHtml, queueGroups: queueGroups, runningStep: runningStep,
    stepMark: stepMark, overallProgress: overallProgress, progressBarHtml: progressBarHtml, subProgress: subProgress, unitsGridHtml: unitsGridHtml, timePct: timePct, recentLine: recentLine, supersededHtml: supersededHtml, recentDetail: recentDetail, artifactsLine: artifactsLine, shelfLine: shelfLine, shelfDeletable: shelfDeletable, shelfDeleteOutcome: shelfDeleteOutcome, navModel: navModel, SSE_REFETCH_KINDS: SSE_REFETCH_KINDS, outcomeText: outcomeText, workerState: workerState, rerunCommand: rerunCommand, shellQuote: shellQuote, transitionsLine: transitionsLine,
    sourceHtml: sourceHtml, priorityChip: priorityChip, cacheText: cacheText,
    jobLinkHtml: jobLinkHtml, jobLinkLabel: jobLinkLabel, keyWithLinkHtml: keyWithLinkHtml,
    reusedOrigin: reusedOrigin, reusedFromHtml: reusedFromHtml, canRunAgain: canRunAgain, runAgainButtonHtml: runAgainButtonHtml,
    runAgainGoneHtml: runAgainGoneHtml, runAgainCommand: runAgainCommand, reusedLogNoteHtml: reusedLogNoteHtml,
    poolHeader: poolHeader, poolSummary: poolSummary, poolsOf: poolsOf, recentOf: recentOf,
    otherPoolsHaveJobs: otherPoolsHaveJobs, emptyPoolsHtml: emptyPoolsHtml,
    connection: connection, nextBackoff: nextBackoff, ACTIONABLE: ACTIONABLE, TERMINAL: TERMINAL,
    placementNoteText: placementNoteText, placementLabel: placementLabel, placementDetailLines: placementDetailLines,
    placementDetailModel: placementDetailModel, PLACE_SHOWN: PLACE_SHOWN, recentDetailModel: recentDetailModel,
    approxDuration: approxDuration, routingChoiceText: routingChoiceText, routingChoiceModel: routingChoiceModel, routingReasonHtml: routingReasonHtml,
    trialTag: trialTag, trialTagHtml: trialTagHtml, routingBlockModel: routingBlockModel, routingBlockHtml: routingBlockHtml, machineTrialLines: machineTrialLines,
    expectedWaitModel: expectedWaitModel, expectedWaitHtml: expectedWaitHtml,
    envChangedChip: envChangedChip, probeSummary: probeSummary, probeTag: probeTag, probeParts: probeParts, machineRows: machineRows, groupMachineRows: groupMachineRows, machinesDigest: machinesDigest,
    midSplit: midSplit, midHtml: midHtml, bandMore: bandMore, unreachableNote: unreachableNote,
    LOST_AFTER_MS: LOST_AFTER_MS, POLL_MS: POLL_MS,
    store: storePure,
    nearby: nearbyPure,
    handover: handoverPure
  };
  if (typeof module !== "undefined" && module.exports) module.exports = rcm;
  if (typeof globalThis !== "undefined") globalThis.rcm = rcm;
  else if (root) root.rcm = rcm;
  if (typeof document === "undefined") return;

  // ═══════════════════════════════════════════════════════════════════════════
  // DOM — 여기서부터는 브라우저에서만 돈다.
  // ═══════════════════════════════════════════════════════════════════════════
  var $ = function (sel, el) { return (el || document).querySelector(sel); };
  var $$ = function (sel, el) { return Array.prototype.slice.call((el || document).querySelectorAll(sel)); };
  var state = {
    status: null, prev: null, skewMs: 0, conn: connection(null, "init", Date.now()),
    token: null, me: null, admin: false, release: null, tokenBad: false, readAuth: false, skewUnknown: false, lastTrigger: null,
    navKey: null,  // renderNav 가 마지막으로 그린 모형 — 같으면 다시 그리지 않는다
    lang: I18N.DEFAULT_LANG,
    routing: null,  // M7 PR5 — `/api/routing` 의 마지막 문서(옛 서버 · 못 읽음은 null, 블록이 없다)
    expanded: {}, expandedRecent: {}, showAllRecent: false, showAllQueue: false,
    // 펼친 배치 블록에서 「나머지 N대 보기」를 누른 행(검토 2번) — 펼침처럼 그 브라우저에 남는다.
    // 최근 상세의 「전체 보기」(검토 3번)는 펼친 최근 행처럼 이 페이지에만 산다.
    placeAll: {}, recentFull: {},
    // 이름별 실패 이력은 `/api/status` 에 없다(결정 67) — 행을 펼칠 때 그 잡만 한 번 받는다
    recentFailures: {},
    // 호스트 이름 → 직전 압력 판정. 「바쁨」에 이력을 주는 기억이고 이 페이지에만 산다.
    hostVerdicts: {},
    // M12 — `GET /api/here` 의 답. `undefined` = 아직 안 물었다(찾는 중), `null` = 물었는데 답이 없다(모름).
    // `hereFor` 는 그 답을 받은 토큰, `hereAsk` 는 날고 있는 물음, `herePrev` 는 직전 상태 문서의 워커 집합 열쇠와
    // 직전 물음이 네트워크 오류였는지. `bootGate` 는 첫 답(또는 시한)이 올 때까지 첫 렌더를 미룬다.
    here: undefined, hereFor: undefined, hereAsk: null, hereSeq: 0, herePrev: { sig: null, errored: false }, verifySeq: 0,
    // `verifyFor` 는 마지막으로 시작한 토큰 확인(whoami)의 토큰. 401 은 그 토큰의 확인만 낡은 답으로 만든다(M19)
    verifyFor: null,
    showOthers: false, bootGate: true,
    // 워커 절(M12 PR3): 펼친 카드(이름별, `rcm.board`) · 폰 폭인가 · 직전 그림 · 직전 끊김 집합(알림은 전이만)
    boardOpen: Object.create(null), boardNarrow: false, boardHtml: null, boardDown: null,
    // `/api/machines` 문서(M5n). 404 인 옛 서버면 `machinesMissing` — 표와 칩을 그리지 않는다.
    // `machinesKey` 는 `/api/status` 의 머신 요약이 바뀌었는지 보는 열쇠다(바뀔 때만 다시 받는다).
    machines: null, machinesMissing: false, machinesKey: null, machinesLoading: false,
    es: null, retryTimer: null, pollTimer: null, refetchTimer: null, hiddenSince: null, lostShownAt: null,
    drawer: { jobId: null, offset: 0, timer: null, lines: 0, doc: null, log: null, reused: null }, cancelTarget: null, hl: null, tz: null,
    // M11 「다시 돌리기」 — 답이 올 때까지 꺼 둘 잡(`busy`)과 원본 파일이 서버에서 사라졌다고 들은 잡(`gone`)
    runAgainBusy: {}, runAgainGone: {},
    // 스토어 탭. `repos` 는 릴리스 프로파일이 있는 저장소(null = 아직 안 물어봄). 비밀 값은 여기 없다.
    view: "queue", store: { api: null, repos: null, reposStatus: null, repo: null, doc: null, secrets: null, screen: null,
      error: null, fetchError: null, fetching: false, verifying: false, loadedAt: null, timer: null, seq: 0, dialogSecret: null,
      // 릴리스 상태(`GET …/release`) · 소개 자료(`GET …/release/listing`) · 사람의 선택. 선택은 이 페이지에만 산다 —
      // 관리형 게시 체크와 친 N 은 새 플랜이 오면 지워지고 localStorage 에 가지 않는다(결정 3 · 항목 28).
      release: null, releaseStatus: null, listing: null, listingStatus: null, busy: null, reviewError: null, reviewCode: null, planError: null, validate: null,
      review: { platforms: { ios: true, android: true }, managed: false, listingFull: false, phased: true, typedN: "", planId: null, buildName: null },
      // 릴리스 드라이버(`GET …/release/driver`) · GitHub 카드(`GET …/release/github`). Start 폼의 값과 S2 의 친 N 도
      // 이 페이지에만 산다 — 회차(build_name · plan_n)가 바뀌면 지워진다. `driverDialogKey` 는 S2 대화상자를 회차마다 한 번만 저절로 연다.
      driver: null, driverStatus: null, github: null, githubStatus: null, driverError: null, driverN: "", driverDialogKey: null,
      nMode: null,   // 빌드 번호 모드 — null 이면 프로파일 기본값(nModeDefault)
      driverForm: { version: null, track: "", dryRun: false },
      // 버전 목록 · 새 버전 · 버전 하나(워크플랜 §3). `sub` 는 해시가 정한다(versions · version · status).
      // `versionTimer` 는 «만드는 중» 일 때만 도는 5초 폴링이고 상세 하나만 부른다 — 드라이버와
      // 소개 자료는 서버에서 프로세스를 돌리므로 이 화면에서 절대 폴링하지 않는다(§15).
      sub: "versions", versionId: null, versions: null, versionsStatus: null,
      version: null, versionStatus: null, versionTimer: null, versionError: null,
      newVersion: null, createError: null, creating: false, discardTarget: null, discarding: false,
      // W3 문안 편집(§3.2). `typed` 는 이 브라우저가 친 값이라 저장이 실패해도 화면에 남고(E7),
      // `seen` 은 서버의 편집본을 마지막으로 본 모습이다 — 폴링이 그것과 달라지면 «다른 곳에서
      // 바뀜»(E8). 값은 state 에만 산다 — localStorage 에 문안을 남기지 않는다.
      vedit: null,
      // 바텀시트(§4) — 접힘/펼침은 저장소마다 기억하고(`rcm.sheet.<repo>`), 드라이버는 상세
      // 폴링(5초)보다 **느리게** 따로 받는다: 그 라우트는 빌드 머신에서 `--status` 를 돌린다.
      driverTimer: null, draftTimer: null, fixAnchor: null,
      gateReturn: null },
    // 근처 기기 탭(M5w §4.6). 코드는 여기에 없다 — 대화상자 입력칸에만 잠깐 있다(LF5).
    // `windows` 는 이 페이지가 연 창들 — kind 마다 하나라 많아야 둘({id, kind, knockId, label, doc, error}).
    // `hidden` 은 이 브라우저에서 숨긴 knock id. `failures` · `windowFailures` 는 연달아 실패한 읽기 수,
    // `windowSeq` · `windowInflight` 는 창 읽기의 순서 번호와 날고 있는 읽기의 번호(0 이면 없음).
    // `sendSeq` 는 연결 보내기의 순서 번호 — 늦게 온 답이 그 뒤의 보내기 상태를 건드리지 않게 한다.
    // `notice` 는 대화상자를 닫은 뒤 결과를 모르는 채 끝난 연결 하나(`{label, kind, res}`) — 창 영역의 한 줄.
    // `devices*` 는 연결된 기기 목록(M5z §4.8) — 응답 · 못 읽은 답 · 이어서 실패한 수 · 읽기의 순서 번호 ·
    // 다음 차례. `dialog` 는 열린 삭제 다이얼로그의 상태다(`openDeviceDialog`). `removingToast` 는 마지막으로 띄운
    // 「삭제 중」 토스트의 `{name, text}` 다(`followRemovingToast`).
    nearby: { api: null, doc: null, error: null, searching: false, searchError: null, timer: null,
      searchTimer: null, windowTimer: null, windows: [], dialogId: null, sending: false,
      hidden: null, seq: 0, searchPosting: false, searchToken: null, sendToken: null, dialogDev: null, dialogStatus: null, dialogGone: false,
      failures: 0, windowFailures: 0, windowSeq: 0, windowInflight: 0, sendSeq: 0, notice: null,
      devices: null, devicesError: null, devicesFailures: 0, devicesSeq: 0, devicesTimer: null, dialog: null,
      removingToast: null }
  };
  function now() { return state.skewUnknown ? NaN : Date.now() + state.skewMs; }
  /** 지금을 ISO 로 — 시계 차이를 모르면 null(나이를 지어내지 않는다). */
  function nowIso() { var t = now(); return isNum(t) ? new Date(t).toISOString() : null; }
  function tz() { return state.tz || undefined; }

  // ── 저장소 ──
  function lsGet(k) { try { return localStorage.getItem(k); } catch (e) { return null; } }
  function lsSet(k, v) { try { if (v == null) localStorage.removeItem(k); else localStorage.setItem(k, v); } catch (e) { /* 비공개 탭 등 */ } }
  // 접힘이 아니라 **펼침**을 기억한다(2026-09-09 오너 결정 13 개정): 모든 행은 접힌 채로 뜨고,
  // 사람이 편 행만 그 브라우저에 남는다. 옛 키(`rcm.collapsed`)는 읽지 않는다 — 뜻이 뒤집혔다.
  function loadExpanded() { try { (JSON.parse(lsGet("rcm.expanded") || "[]") || []).forEach(function (id) { state.expanded[id] = true; }); } catch (e) { state.expanded = {}; } }
  function saveExpanded() { lsSet("rcm.expanded", JSON.stringify(Object.keys(state.expanded).map(Number))); }
  function loadBoardOpen() { state.boardOpen = boardOpenParse(lsGet(BOARD_OPEN_KEY)); }
  function saveBoardOpen() { lsSet(BOARD_OPEN_KEY, Object.keys(state.boardOpen).length ? JSON.stringify(state.boardOpen) : null); }
  function loadPlaceAll() { try { (JSON.parse(lsGet("rcm.place_all") || "[]") || []).forEach(function (id) { state.placeAll[id] = true; }); } catch (e) { state.placeAll = {}; } }
  function savePlaceAll() { lsSet("rcm.place_all", JSON.stringify(Object.keys(state.placeAll).map(Number))); }

  // ── 언어 (결정 36·38) ──
  // 기본은 한국어다. 브라우저 언어를 보지 않는다 — 고르면 그 브라우저에 남는다.
  function L() { return state.lang; }
  function tr(key, args) { return T(state.lang, key, args); }
  function loadLang() {
    var m = /[?&]lang=(ko|en)(&|$)/.exec(location.search);
    if (m) { state.lang = m[1]; lsSet("rcm.lang", m[1]); return; }
    state.lang = I18N.normalize(lsGet("rcm.lang"));
  }
  function setLang(lang) {
    var next = I18N.normalize(lang);
    if (next === state.lang) return;
    state.lang = next;
    lsSet("rcm.lang", next);
    applyLang();
  }
  /** 정적 노드(`data-i18n*`)와 문서 언어를 지금 언어로. 다시 그려지지 않는 것들이라 직접 훑는다. */
  function applyStatic() {
    document.documentElement.lang = state.lang;
    $$("[data-i18n]").forEach(function (el) { el.textContent = tr(el.getAttribute("data-i18n")); });
    $$("[data-i18n-html]").forEach(function (el) { el.innerHTML = tr(el.getAttribute("data-i18n-html")); });
    $$("[data-i18n-attr]").forEach(function (el) {
      el.getAttribute("data-i18n-attr").split(",").forEach(function (pair) {
        var bits = pair.split(":");
        if (bits.length === 2) el.setAttribute(bits[0].trim(), tr(bits[1].trim()));
      });
    });
    var title = $("[data-i18n='page.title']");
    if (title) document.title = title.textContent;
    var btn = $("#lang-btn");
    if (btn) { btn.textContent = tr("lang.button"); btn.setAttribute("aria-pressed", state.lang === "en" ? "true" : "false"); }
  }
  /** 언어를 바꾼 뒤 화면 전체를 다시 그린다. 열려 있는 대화상자·서랍도 다시 쓴다. */
  function applyLang() {
    applyStatic();
    render();
    renderTokenButton();
    renderNav(); renderStore(); renderNearby();
    var nbd = $("#nearby-dialog");
    if (nbd && nbd.open) nearbyDialogTexts();
    var cdl = $("#computer-dialog");
    if (cdl && cdl.open) computerDialogTexts();
    renderDevices(); renderDeviceDialog();
    if (state.cancelTarget) openCancel(state.cancelTarget);
    if (state.drawer.jobId != null) {
      var d = $("[data-drawer-title]");
      if (d) d.textContent = d.title = tr("drawer.job", { id: state.drawer.jobId, key: state.drawer.key || "" });
      renderReusedNote();
    }
  }

  // ── HTTP ──
  function api(path, opts) {
    opts = opts || {};
    var headers = opts.headers || {};
    if (state.token) headers.Authorization = "Bearer " + state.token;
    return fetch(path, { method: opts.method || "GET", headers: headers, body: opts.body, cache: "no-store" });
  }

  // ── 갱신 ──
  function scheduleRefetch() {
    if (state.refetchTimer) return;
    state.refetchTimer = setTimeout(function () { state.refetchTimer = null; fetchStatus(); }, REFETCH_COALESCE_MS);
  }
  function fetchStatus() {
    if (state.conn.mode === "paused") return Promise.resolve();
    var sent = state.token;   // 요청에 실은 토큰 — 그 사이 토큰이 바뀌었으면 이 응답은 옛 토큰의 것이다
    return api("/api/status").then(function (r) {
      if (r.status === 401 || r.status === 403) {
        // 옛 토큰의 늦은 401 은 새 토큰을 지우거나 그 확인을 접게 하지 않는다(다른 탭이 저장소 이벤트로 따라 지운다)
        if (state.token !== sent) return null;   // mutcheck: here-late-status-401-cancels-new-token
        // 토큰이 있는데 거부 → Token rejected. 토큰이 없는 401 → 이 서버는 읽기에도 토큰이 필요하다(read_auth)
        if (state.token) tokenRejected(); else { state.readAuth = true; renderTokenButton(); }
        return null;
      }
      state.readAuth = false;
      if (r.status === 503) {   // M9 — 메인이 옮겨졌다(유예와 은퇴 모드는 `/api/status` 도 503 이다)
        return r.json().then(function (b) { return b; }, function () { return null; }).then(function (b) {
          if (b && b.code === "handed_over") { handedOver(b.to_url); return null; }
          throw new Error("status 503");
        });
      }
      if (!r.ok) throw new Error("status " + r.status);
      return r.json();
    }).then(function (doc) {
      if (!doc) return;
      var arrived = Date.now();
      var gen = parseIso(doc.generated_at);
      state.skewUnknown = gen == null;  // generated_at 을 못 읽으면 상대 시간은 전부 — (조용히 브라우저 시계로 안 간다)
      if (gen != null) state.skewMs = gen - arrived;
      state.prev = state.status; state.status = doc;
      state.conn = connection(state.conn, "status_ok", now());
      maybeFetchMachines(doc);
      // 워커가 새로 붙거나 · 끊기거나 · 돌아왔거나 · 직전 물음이 네트워크 오류였으면 컴퓨터를 다시 묻는다(M12 §4.1.2 d · e)
      var plan = hereRefreshPlan(state.herePrev, doc);
      state.herePrev = { sig: plan.sig, errored: false };
      if (plan.refresh) refreshComputer(true);
      state.lostShownAt = null;
      render();
    }).catch(function () {
      /* 실패는 conn.tick 이 30초 뒤 lost 로 만든다 — 마지막 상태를 그대로 둔다 */
      renderHeaderConn();
    });
  }
  function openSse() {
    // `?poll=1` 은 SSE 를 열지 않고 10초 폴링만 한다(headless 렌더·디버그용 — 열린 스트림은 load/네트워크 idle 을 막는다)
    if (state.noSse || state.es || state.conn.mode === "paused" || typeof EventSource === "undefined") return;
    var es;
    try { es = new EventSource("/events"); } catch (e) { onSseError(); return; }
    state.es = es;
    es.onopen = function () { state.conn = connection(state.conn, "sse_open", now()); renderHeaderConn(); stopPolling(); };
    es.onerror = function () { onSseError(); };
    SSE_REFETCH_KINDS.forEach(function (kind) {
      es.addEventListener(kind, function () { scheduleRefetch(); });
    });
    es.addEventListener("hello", function () { /* 연결 확인 — 상태는 onopen 에서 */ });
  }
  function closeSse() { if (state.es) { try { state.es.close(); } catch (e) { /* 무시 */ } state.es = null; } }
  function onSseError() {
    closeSse();
    state.conn = connection(state.conn, "sse_error", now());
    renderHeaderConn();
    startPolling();
    clearTimeout(state.retryTimer);
    state.retryTimer = setTimeout(function () { state.retryTimer = null; openSse(); }, state.conn.retryIn * 1000);
  }
  function startPolling() {
    if (state.pollTimer) return;
    state.pollTimer = setInterval(function () { if (state.conn.mode !== "paused") fetchStatus(); }, POLL_MS);
  }
  function stopPolling() { if (state.pollTimer) { clearInterval(state.pollTimer); state.pollTimer = null; } }
  function pauseUpdates(kind) {
    state.conn = connection(state.conn, kind, now());
    closeSse(); stopPolling(); clearTimeout(state.retryTimer); state.retryTimer = null;
    renderHeaderConn();
  }
  function resumeUpdates(kind) {
    state.conn = connection(state.conn, kind, now());
    renderHeaderConn();
    fetchStatus().then(function () { openSse(); });
  }
  function tick() {
    var before = state.conn.mode;
    state.conn = connection(state.conn, "tick", now());
    if (state.conn.mode !== before) render(); else { tickTexts(); renderLostBanner(); }
  }

  // ── 이 브라우저는 어느 컴퓨터인가 (M12 §4.1.2) ──
  /**
   * `/api/here` 를 묻는다. 같은 토큰으로 이미 묻는 중이면 새로 부르지 않고 그 물음을 기다리며, 그 토큰의 답이
   * 이미 있으면 `force` 가 아닌 한 다시 묻지 않는다. 돌려주는 Promise 는 답이 반영될 때와 `HERE_WAIT_MS` 가
   * 지날 때 가운데 먼저 오는 때에 풀린다. 시한이 먼저 오면 아직 묻는 중일 때만 「모름」으로 바꾸고, 요청은
   * 끊지 않는다 — 늦은 답도 토큰이 같으면 받아서 다시 그린다.
   */
  function refreshComputer(force) {
    var tok = state.token || null;
    if (state.hereAsk && state.hereAsk.token === tok) return state.hereAsk.promise;
    if (!force && state.here !== undefined && state.hereFor === tok) return Promise.resolve();
    var seq = ++state.hereSeq;
    // 한 번 멈춘 요청이 다시 묻기를 영영 막지 않게 요청에도 시한을 둔다(`HERE_WAIT_MS` 는 첫 렌더만 기다리는 시간이다).
    // 시한은 시험이 `window.rcmHereTimeoutMs` 로 줄인다
    var ctrl = typeof AbortController === "function" ? new AbortController() : null;
    var limit = typeof window.rcmHereTimeoutMs === "number" ? window.rcmHereTimeoutMs : HERE_FETCH_MS;
    var killer = ctrl ? setTimeout(function () { ctrl.abort(); }, limit) : null;   // mutcheck: here-ask-never-abandoned
    var opts = { headers: tok ? { Authorization: "Bearer " + tok } : {}, cache: "no-store" };
    if (ctrl) opts.signal = ctrl.signal;
    var req = fetch("/api/here", opts)
      .then(function (r) {
        // 200 인데 JSON 이 아니면 HTTP 실패와 같다 — 다음 상태 문서마다 다시 묻지 않는다
        return r.ok ? r.json().then(function (doc) { return { doc: doc }; }, function (e) {
          // 본문이 JSON 이 아니면 HTTP 실패 — 본문을 읽다 끊기거나 시한에 끊긴 것은 네트워크 오류다(알던 값을 지우지 않고 다시 묻는다)
          if (e && e.name === "SyntaxError") return { http: r.status };   // mutcheck: here-stalled-body-reads-as-not-json
          throw e;
        }) : { http: r.status };
      })
      .catch(function () { return { net: true }; })
      .then(function (res) {
        clearTimeout(killer);
        if (state.hereAsk && state.hereAsk.seq === seq) state.hereAsk = null;
        if ((state.token || null) !== tok) return;   // 그 사이 토큰이 바뀌었다 — 이 답은 다른 토큰의 것이다
        if (res.doc && typeof res.doc === "object") { state.here = res.doc; state.hereFor = tok; }
        else if (res.net) {
          // 네트워크 오류는 지금 값을 두고 다음 상태 문서에서 다시 묻는다. 값이 아직 없으면 「모름」이다
          state.herePrev.errored = true;
          if (state.here === undefined) { state.here = null; state.hereFor = tok; }
        } else { state.here = null; state.hereFor = tok; }   // HTTP 오류(옛 서버의 404 포함)는 모름
        renderAfterHere();
      });
    var promise = raceDeadline(req, HERE_WAIT_MS).then(function (r) {
      if (r.timedOut && state.here === undefined && (state.token || null) === tok) {
        state.here = null; state.hereFor = tok; renderAfterHere();
      }
    });
    state.hereAsk = { token: tok, seq: seq, promise: promise };
    return promise;
  }
  function renderAfterHere() { if (state.status && !state.bootGate) render(); }
  /** 토큰을 잃거나 검증하지 못했다 — 그 토큰으로 안 컴퓨터는 버린다(「찾는 중」으로). 주소 답은 토큰과 무관하다. */
  function dropTokenAnswer() {
    if (state.here && state.here.how === "token") { state.here = undefined; state.hereFor = undefined; }   // mutcheck: here-computer-kept-after-token-forget
  }
  /** 컴퓨터를 사람이 고른 값. */
  function pickedComputer() { return lsGet("rcm.computer"); }
  function currentComputer() {
    return hereComputer(state.status, pickedComputer(), state.here, location.hostname, lsGet("rcm.token_via") === "link");
  }

  // ── 설치 링크의 로그인 표 (M12 §4.1.4) ──
  /** 실패 갈래 — 토큰 칸을 열고 `login.used` 글을 보인다. 저장된 토큰은 건드리지 않는다(약속 M ④). */
  function loginUsedNotice() {
    if (typeof document === "undefined") return;
    var dlg = $("#tok-dialog");
    if (!dlg) return;
    var status = $("[data-tok-status]"), input = $("#tok-input");
    if (status) status.textContent = tr("login.used");
    if (input) input.value = "";
    if (typeof dlg.showModal === "function") { if (!dlg.open) dlg.showModal(); } else dlg.setAttribute("open", "");
  }
  /** 표를 토큰과 바꾸는 함수를 만든다. `fetchFn` · `clock`(`set(fn, ms)` · `clear(handle)`)은 시험이 끼우는 자리다.
   *  본체는 토큰만 돌려준다 — whoami 를 더 부르지 않고 「바꿨다」 알림도 띄우지 않는다(약속 S, 그 알림은
   *  `applyLoginTicket` 하나). 있던 토큰은 어느 경우에도 건드리지 않는다(약속 M ④). */
  function makeLoginExchange(fetchFn, clock, fail) {
    var timers = clock || {
      set: function (fn, ms) { return setTimeout(fn, ms); },
      clear: function (h) { clearTimeout(h); }
    };
    var onFail = fail || loginUsedNotice;
    return function (value) {
      var api = typeof window !== "undefined" ? window.rcmLoginApi : null;
      if (api && typeof api.exchange === "function") {   // 시험이 끼운 자리가 먼저다 — 요청을 보내지 않는다
        return Promise.resolve().then(function () { return api.exchange(value); }).then(function (t) { return typeof t === "string" && t ? t : null; }, function () { return null; });
      }
      if (typeof value !== "string" || !LOGIN_TICKET_RE.test(value)) return Promise.resolve(null);
      return new Promise(function (resolve) {
        var settled = false, timer = null;
        var ctl = typeof AbortController === "function" ? new AbortController() : null;
        function finish(tok) {
          if (settled) return;
          settled = true;
          timers.clear(timer);
          if (tok === null) onFail();
          resolve(tok);
        }
        timer = timers.set(function () { if (ctl) ctl.abort(); finish(null); }, LOGIN_EXCHANGE_MS);
        var opts = { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ ticket: value }), cache: "no-store" };
        if (ctl) opts.signal = ctl.signal;
        Promise.resolve().then(function () { return fetchFn("/api/login", opts); })
          .then(function (r) { return r && r.ok ? r.json() : null; })
          .then(function (d) { finish(d && typeof d.token === "string" && d.token ? d.token : null); },
                function () { finish(null); });
      });
    };
  }
  /** 표를 토큰과 바꾼다(`Promise<token|null>`). 끼움 자리 `window.rcmLoginApi` 가 먼저, 아니면 `POST /api/login`. */
  var exchangeLoginTicket = makeLoginExchange(function (p, o) { return fetch(p, o); });
  /** 값 → 토큰 갈래. 교환이 토큰을 줬으면 쓰고 확인이 끝난 뒤 `true`, 아니면 `false`. 이름이 바뀌었으면 알림을 한 번 띄운다. */
  function applyLoginTicket(value) {
    return exchangeLoginTicket(value).then(function (tok) {
      if (!tok) { lsSet("rcm.token_via", null); return false; }   // 실패한 링크는 이 브라우저의 증거가 아니다
      var prev = state.token, hadOld = !!state.token && !state.tokenBad, old = hadOld ? state.me : null;
      lsSet("rcm.token", tok); lsSet("rcm.token_via", "link");
      // 새 토큰의 확인이 끝나기 전에 옛 토큰으로 안 컴퓨터를 이름표에 두지 않는다(「확실」로 보이는 틈)
      if (prev !== tok) {
        // 옛 이름 · 관리자 표시 · 거부됨 표시를 새 토큰 곁에 두지 않는다 — 새 토큰은 아직 확인 전이다
        state.me = null; state.admin = false; state.tokenBad = false; state.token = tok; state.routing = null;
        state.release = null;   // 출시 권한도 새 토큰의 확인 전에는 모른다(M19 결정 809)
        dropTokenAnswer(); refreshComputer(true);   // 확인(시한 없음)이 끝나기를 기다리지 않고 새 토큰으로 바로 묻는다
        renderTokenButton(); render();
        renderStore();   // 지운 권한을 화면에도 바로 낸다 — 확인을 기다리는 동안 출시 보내기가 켜진 채 남지 않는다
      }
      return verifyToken(tok, true).then(function (ok) {
        if (ok === true && hadOld && prev !== tok) {
          if (old && old !== state.me) toast(tr("here.token_switched", { who: old, name: state.me }));   // mutcheck: here-ticket-switch-silent
          else if (!old) toast(tr("here.token_switched_unknown", { name: state.me }));   // mutcheck: here-ticket-unknown-old-silent
        }
        return true;
      });
    });
  }

  rcm.applyLoginTicket = applyLoginTicket;   // 이미 연 페이지의 갈래를 시험이 직접 부른다
  rcm.exchangeLoginTicket = exchangeLoginTicket;

  // ── 이 컴퓨터 고르기 대화상자 (M12 §4.1) ──
  /** 컴퓨터의 상태 낱말 열쇠. 레인이 없으면 null(말하지 않는다) — 모두 끊김 > 도는 중 > 부하로 대기 > 대기. */
  function computerStateOf(c) {
    var lanes = c.lanes || [];
    if (!lanes.length) return null;
    if (lanes.every(function (l) { return l.state === "down"; })) return "down";
    if (lanes.some(function (l) { return l.state === "busy"; })) return "busy";
    return lanes.some(function (l) { return l.state === "held"; }) ? "held" : "idle";
  }
  /** 사람이 고른 값(`rcm.computer`)이 가리키는 대화상자 선택지의 값. 같은 컴퓨터의 다른 워커 이름이나 바뀐
   *  메인의 이름도 그 컴퓨터를 가리킨다. 목록에 없으면 null(「자동」이 체크된다). */
  function pickedOptionValue(cl, picked) {
    var pk = picked ? pickedKey(cl, picked) : null;
    if (!pk || !pk.key) return null;
    return pk.key === "none" ? "none" : pk.key === "local" ? "main:" + cl.local.name : pk.key;
  }
  /** 대화상자의 목록 · 글. 열 때 한 번 그리고, 열린 채 언어가 바뀌면 다시 쓴다(`render()` 는 건드리지 않는다).
   *  선택지는 버튼이다 — 화살표는 초점만 옮기고 누르기 · Enter · Space 가 고른다(`wireComputer`). */
  function computerDialogTexts() {
    var box = $("[data-computer-list]");
    if (!box) return;
    var cl = computerList(state.status), hc = currentComputer();
    var auto = hereComputer(state.status, null, state.here, location.hostname, lsGet("rcm.token_via") === "link");
    var chosen = pickedOptionValue(cl, pickedComputer());
    var opt = function (value, main, meta) {
      var on = value === (chosen === null ? "" : chosen);
      return '<button type="button" role="radio" class="cd-opt" data-computer-value="' + esc(value) + '" aria-checked="' + (on ? "true" : "false")
        + '"' + (nameCap(main, HERE_OWNER_MAX) !== main ? ' title="' + esc(main) + '"' : "") + ' tabindex="' + (on ? "0" : "-1") + '"><span class="cd-main">' + esc(nameCap(main, HERE_OWNER_MAX)) + "</span>"
        + (meta ? ' <span class="cd-meta">' + esc(meta) + "</span>" : "") + "</button>";
    };
    var html = cl.computers.map(function (c) {
      var value = c.key === "local" ? "main:" + c.name : c.key;
      var role = c.key === "local" ? tr("here.role_main") : tr("here.role_workers", { n: c.workers.length });
      var st = computerStateOf(c);
      return opt(value, c.name, role + (st ? " · " + workerState(st, L()) : ""));
    }).join("");
    html += opt("none", tr("here.all"), "");
    var how = auto.how === "token" ? (auto.tokenGuess ? "here.how_token_guess" : "here.how_token")
      : auto.how === "page" ? "here.how_page" : auto.how === "address" ? "here.how_address" : "here.how_none";
    html += opt("", tr("here.auto"), tr(how));
    box.setAttribute("role", "radiogroup");
    box.setAttribute("aria-labelledby", "computer-dialog-title");
    box.innerHTML = html;
    var hint = $("[data-computer-hint]");
    if (hint) { hint.textContent = tr("here.guess_hint"); hint.hidden = !hc.guess; }
  }
  function wireComputer() {
    var btn = $("#computer-btn"), dlg = $("#computer-dialog");
    if (!btn || !dlg) return;
    btn.addEventListener("click", function () {
      computerDialogTexts();
      if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
      var on = dlg.querySelector('[aria-checked="true"]') || dlg.querySelector("[data-computer-value]");
      if (on) on.focus();
    });
    // 고르는 것은 누르기 · Enter · Space 뿐이다 — 기억하고 닫은 뒤 다시 그린다. 「자동」은 기억을 지운다.
    // 다른 탭은 저장소 이벤트로 따라온다
    dlg.addEventListener("click", function (ev) {
      var t = ev.target.closest ? ev.target.closest("[data-computer-value]") : null;
      if (!t) return;
      lsSet("rcm.computer", t.getAttribute("data-computer-value") || null);
      dlg.close();
      render();
    });
    // 화살표는 초점만 옮긴다(저장하지 않는다). 옮긴 자리가 다음 Tab 의 자리다. Esc 는 대화상자가 닫는다
    dlg.addEventListener("keydown", function (ev) {
      var t = ev.target.closest ? ev.target.closest("[data-computer-value]") : null;
      if (!t) return;
      var all = $$("[data-computer-value]", dlg), i = all.indexOf(t), to = -1;
      if (ev.key === "ArrowDown" || ev.key === "ArrowRight") to = (i + 1) % all.length;
      else if (ev.key === "ArrowUp" || ev.key === "ArrowLeft") to = (i - 1 + all.length) % all.length;
      else if (ev.key === "Home") to = 0;
      else if (ev.key === "End") to = all.length - 1;
      if (to < 0) return;
      ev.preventDefault();
      all.forEach(function (el, k) { el.setAttribute("tabindex", k === to ? "0" : "-1"); });
      all[to].focus();   // mutcheck: here-dialog-arrow-saves
    });
    dlg.addEventListener("close", function () { try { btn.focus({ preventScroll: true }); } catch (e) { btn.focus(); } });
    var close = $("[data-computer-close]");
    if (close) close.addEventListener("click", function () { dlg.close(); });
  }

  // ── 토큰 (항목 4 · 29) ──
  function tokenRejected() {
    var rejected = state.token;   // 부르는 쪽은 모두 그 요청의 토큰이 지금 토큰인지 먼저 본다
    state.tokenBad = true; state.me = null; state.admin = false; state.token = null; state.routing = null; lsSet("rcm.token", null); lsSet("rcm.token_via", null);
    state.release = null;
    // 버리는 것은 거절된 그 토큰의 확인뿐이다. 토큰 창이 옛 토큰을 둔 채 새로 친 토큰을 확인하는 동안 옛 토큰의
    // 401 이 와도 새 토큰의 200 은 저장되고 창이 닫힌다(M19 빈틈 재확인 1)
    if (state.verifyFor === rejected) {
      state.verifySeq++;   // 날고 있는 확인의 늦은 200 이 방금 잊은 토큰과 그 권한을 되살리지 못하게 한다 — mutcheck: m19-web-401-keeps-late-whoami
    }
    dropTokenAnswer(); refreshComputer(true);
    forgetNearbyWindows();
    renderTokenButton(); render(); if (state.view === "store") renderStore();
    if (state.view === "nearby") enterNearby();
  }
  /**
   * 요청을 보낸 때의 토큰(`res.sentToken`)과 지금 토큰이 다르면 그 401 · 403 은 옛 토큰의 것이다 — 다른 탭이 방금
   * 넣은 토큰을 지우지 않는다(`fetchStatus` 가 이미 하는 방식, M12 PR3). 표지가 없으면(시험의 대역) 그대로 거절로 본다.
   */
  function tokenRejectedFor(res) {
    if (res && res.sentToken !== undefined && res.sentToken !== state.token) return;   // mutcheck: late-401-erases-new-token
    tokenRejected();
  }
  /** 서버 호출 묶음의 함수마다 부른 때의 토큰을 답에 단다(열거되지 않는 속성이라 답의 모양 비교에 끼지 않는다). */
  function stampSentToken(apiObj) {
    var out = {};
    Object.keys(apiObj).forEach(function (k) {
      var f = apiObj[k];
      if (typeof f !== "function") { out[k] = f; return; }
      out[k] = function () {
        var sent = state.token;
        var r = f.apply(apiObj, arguments);
        if (!r || typeof r.then !== "function") return r;
        return r.then(function (res) {
          if (res && typeof res === "object") { try { Object.defineProperty(res, "sentToken", { value: sent }); } catch (e) { /* 얼린 답 */ } }
          return res;
        });
      };
    });
    return out;
  }
  var STALE = { stale: true };   // `verifyToken` 의 늦은 답을 가르는 표지
  function verifyToken(tok, silent) {
    var status = $("[data-tok-status]");
    if (status && !silent) status.textContent = tr("token.checking");
    var headers = tok ? { Authorization: "Bearer " + tok } : {};
    // 확인은 겹칠 수 있다(다른 탭의 토큰 · 붙여 넣은 링크 · 늦은 응답). 더 늦게 시작한 확인이 이기고, 먼저 시작한
    // 확인의 늦은 답은 방금 받은 토큰을 지우거나 되돌리지 못한다(M12 §4.1.4)
    var seq = ++state.verifySeq;
    state.verifyFor = tok;   // 401 이 어느 토큰의 확인을 버릴지 가른다(`tokenRejected`)
    var stale = function () { return seq !== state.verifySeq; };   // mutcheck: here-late-whoami-undoes-token
    return fetch("/api/whoami", { headers: headers, cache: "no-store" }).then(function (r) {
      if (r.status === 401 || r.status === 403) return { bad: true };
      if (!r.ok) throw new Error("http " + r.status);
      return r.json();
    }).then(function (me) {
      if (stale()) return STALE;
      // 거절된 토큰의 admin · 출시 권한을 화면에 남기지 않는다(M19 결정 827)
      if (me && me.bad) { state.token = null; state.me = null; state.admin = false; state.release = null; state.tokenBad = true; state.routing = null; lsSet("rcm.token", null); lsSet("rcm.token_via", null); if (status) status.textContent = tr("token.rejected"); return false; }
      if (state.token !== tok) state.routing = null;
      state.token = tok; state.me = me && me.name ? me.name : null; state.admin = !!(me && me.admin === true); state.tokenBad = false; lsSet("rcm.token", tok);
      // 이 토큰이 golive 출시를 걸 수 있는 저장소들(M19 결정 799 · 809). 키가 없으면(옛 서버) 모름 — 닫힌 쪽
      state.release = goliveReleaseOf(me);
      if (status) status.textContent = "ok · " + (state.me || "") + (me && me.admin ? " (admin)" : "");
      return true;
    }).catch(function () {
      // 네트워크 오류 — 저장값은 지키고 검증만 못 한 것
      if (stale()) return STALE;
      // 확인하지 못한 **다른** 토큰을 받는다 — 앞 토큰의 admin · 출시 권한을 그 곁에 두지 않는다(M19 결정 827)
      // 앞 토큰의 이름 · 길 안내 답도 지운다 — 토큰 단추가 그 이름을 새 토큰 곁에 말하지 않는다(끝 갈래가 다시
      // 그린다). 같은 토큰의 확인이 실패하면 이미 확인된 이름은 그대로 둔다(M19 빈틈 재확인 7차)
      if (state.token !== tok) {
        state.admin = false; state.release = null;
        state.me = null; state.routing = null;   // mutcheck: m19-web-unverified-keeps-old-name
      }
      state.token = tok; state.tokenBad = false;
      if (status) status.textContent = tr("token.kept");
      return null;
    }).then(function (ok) {
      if (ok === STALE) return null;   // 더 새 확인이 이미 시작됐다 — 그 확인이 화면을 맡는다
      // 검증하지 못한 토큰(거절 · 네트워크 오류)의 컴퓨터는 이름표에 쓰지 않는다 — 버리고 다시 묻는다(M12 §4.1.2 b).
      // 다른 토큰으로 안 컴퓨터도 버린다(토큰 대화상자 · 다른 탭)
      if (ok !== true || (state.here && state.here.how === "token" && state.hereFor !== state.token)) dropTokenAnswer();
      refreshComputer(ok === null);
      renderTokenButton(); if (ok !== false) fetchStatus(); else render();   // 거절됐으면 상태를 다시 받지 않으니 지금 문서로 다시 그린다
      storeAuthChanged(); return ok;
    });
  }
  function renderTokenButton() {
    var b = $("#tok-btn");
    if (!b) return;
    b.classList.toggle("bad", !!state.tokenBad);
    // 열쇠는 **여기서** 붙인다 — 카탈로그는 글자만 담는다(§2.4). `index.html` 의 `data-i18n` 을
    // 뗀 것도 그래서다: `applyStatic` 이 textContent 로 덮으면 아이콘이 사라진다.
    var label = state.tokenBad ? tr("token.bad_button")
      : (state.me ? tr("token.named", { name: state.me })
        : (state.token ? tr("token.unverified")
          : (state.readAuth ? tr("token.read_auth") : tr("token.add"))));
    b.innerHTML = icon("key") + " " + esc(label);
  }
  function wireTokenDialog() {
    var dlg = $("#tok-dialog"), input = $("#tok-input");
    if (!dlg) return;
    $("#tok-btn").addEventListener("click", function () {
      $("[data-tok-status]").textContent = state.tokenBad ? tr("token.rejected_hint") : "";
      input.value = "";
      if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
      input.focus();
    });
    $("[data-tok-cancel]").addEventListener("click", function () { dlg.close(); });
    $("[data-tok-forget]").addEventListener("click", function () {
      state.token = null; state.me = null; state.admin = false; state.tokenBad = false; state.routing = null; lsSet("rcm.token", null); lsSet("rcm.token_via", null);
      state.release = null;
      state.verifySeq++;   // 날고 있는 확인이 방금 잊은 토큰을 되돌려 쓰지 못하게 한다 — mutcheck: here-forget-keeps-late-whoami
      dropTokenAnswer(); refreshComputer(true);
      renderTokenButton(); render(); storeAuthChanged(); dlg.close();
    });
    dlg.querySelector("form").addEventListener("submit", function (ev) {
      ev.preventDefault();
      var tok = input.value.trim();
      if (!tok) return;
      lsSet("rcm.token_via", null);   // 사람이 친 토큰은 설치 링크의 증거가 아니다
      verifyToken(tok).then(function (ok) { if (ok) dlg.close(); });
    });
    window.addEventListener("storage", function (ev) {
      if (ev.key === "rcm.token") {
        state.token = ev.newValue; state.tokenBad = false; state.me = null; state.admin = false; state.routing = null;
        state.release = null;   // 다른 탭의 토큰은 확인 전이다 — 앞 토큰의 출시 권한으로 보내기를 켜지 않는다(M19 결정 809)
        renderTokenButton();   // 확인이 끝나기 전에도 머리에 옛 이름이 남지 않는다(M12 PR3) — mutcheck: storage-token-change-keeps-old-name
        // 지운 권한을 화면에도 바로 낸다 — 확인을 기다리는 동안 출시 보내기 · admin 단추가 켜진 채 남지 않는다
        renderStore();
        if (state.token) {
          // 다른 탭이 토큰을 바꿨다 — 옛 토큰으로 안 컴퓨터는 확인이 끝나기 전에도 버린다(M12 §4.1.2 c)
          var other = state.hereFor !== state.token && !!state.here && state.here.how === "token";
          if (other) dropTokenAnswer();   // mutcheck: here-token-change-keeps-old-computer
          verifyToken(state.token, true);
          // 확인(whoami)에는 시한이 없다 — 컴퓨터는 확인을 기다리지 않고 새 토큰으로 바로 묻는다. 토큰이 연달아
          // 바뀌어 아직 답이 없을 때(`here === undefined`)도 마지막 토큰으로 묻는다
          if (other || state.here === undefined) { refreshComputer(true); render(); }
        } else {
          state.verifySeq++;   // mutcheck: here-storage-forget-keeps-late-whoami
          dropTokenAnswer(); refreshComputer(true); renderTokenButton(); render(); storeAuthChanged();
        }
      }
      if (ev.key === "rcm.computer") render();   // 다른 탭에서 컴퓨터를 바꾸면 이 탭도 따라온다
      if (ev.key === "rcm.board") { loadBoardOpen(); withFocus(renderBoard); }
      if (ev.key === "rcm.expanded") { state.expanded = {}; loadExpanded(); renderQueue(); }
      if (ev.key === "rcm.place_all") { state.placeAll = {}; loadPlaceAll(); renderQueue(); }
      // 다른 탭에서 언어를 바꾸면 이 탭도 따라온다
      if (ev.key === "rcm.lang") { state.lang = I18N.normalize(ev.newValue); applyLang(); }
    });
  }

  // ── 렌더: 머리 ──
  function hostName() {
    var p = pool0(state.status);
    var h = p && Array.isArray(p.hosts) && p.hosts[0];
    if (h && h.name) return h.name;
    return location.hostname || "server";
  }
  function renderHeaderConn() {
    var b = $("#live-btn");
    if (!b) return;
    var c = state.conn;
    var age = isNum(c.lastOkAt) ? fmtAgo((now() - c.lastOkAt) / 1000, L()) : DASH;
    var text;
    b.className = "livebtn " + c.mode;
    b.setAttribute("aria-pressed", c.mode === "paused" ? "true" : "false");
    if (c.mode === "live") text = tr("conn.live", { age: age });
    else if (c.mode === "polling") text = tr("conn.polling", { age: age });
    else if (c.mode === "lost") text = tr("conn.lost", { age: age });
    else text = tr("conn.paused");
    $("[data-live-text]").textContent = text;
    renderLostBanner();
  }
  function renderLostBanner() {
    var el = $("#banner-lost");
    if (!el) return;
    var c = state.conn;
    if (c.mode !== "lost") { el.hidden = true; return; }
    el.hidden = false;
    var age = isNum(c.lastOkAt) ? fmtAgo((now() - c.lastOkAt) / 1000, L()) : DASH;
    $("[data-lost-text]").textContent = tr("conn.lost_banner", { host: hostName(), age: age });
    var retry = state.retryTimer ? tr("conn.reconnecting", { countdown: fmtCountdown(c.retryIn, L()) }) : (state.pollTimer ? tr("conn.polling_every") : "");
    $("[data-lost-sub]").textContent = retry;
  }
  function renderHeader() {
    var st = state.status || {};
    var server = st.server || {};
    var hostEl = $("[data-host-name]");
    hostEl.textContent = hostName(); hostEl.title = hostName();
    var busy = busyCount(st), lanes = laneCount(st);
    $("[data-lanes-text]").textContent = isNum(busy) && isNum(lanes) && lanes > 1 ? tr("header.lanes_busy", { busy: busy, lanes: lanes }) : "";
    // 필 줄은 **한 줄**이다(넘치면 그 줄 안에서 옆으로 민다). 줄을 바꿔 쌓으면 잡이 시작·끝날 때마다
    // 필 글자 폭이 바뀌어 줄 수가 바뀌고 그 아래 화면이 통째로 뛴다. 원격 이름은 말줄임 · 전문은 title.
    var list = workerPills(server, L());
    var pills = list.map(function (p) {
      var tag = p.jobId != null ? "button" : "span";
      // 원격 머신 이름은 길 수 있다 — 필은 한 줄로 **가운데** 말줄임하고 전문은 title 로(이름 · 나머지는
      // 영역 B). 버튼이 아닌 필은 잘렸으면 눌러서 전문을 연다(`data-cut`, Codex 가독성 검토 1 · 6번) —
      // 잡이 있는 필은 누르면 그 잡으로 가므로 가로채지 않는다.
      var body = p.name ? '<span class="wn">' + midHtml(p.name) + "</span>" + esc(p.rest) : esc(p.text);
      return "<" + tag + ' class="wk ' + esc(p.cls) + '" title="' + esc(p.text) + '"' + (p.jobId != null ? ' data-goto="' + p.jobId + '" type="button"' : ' data-cut="wk"') + '><i aria-hidden="true"></i><span class="wk-t">' + body + "</span></" + tag + ">";
    }).join("");
    var strip = $("[data-workers]");
    strip.innerHTML = pills + envChipsHtml();
    strip.setAttribute("aria-label", tr("workers.band", { n: list.length }));
    // 필이 많으면 머리줄 아래 제 줄을 통째로 쓴다 — 워커 수로만 정한다(칩이 뜨고 지는 것으로는 안 바뀐다)
    var band = $("[data-wkband]");
    if (band) band.classList.toggle("crowded", workersCrowded(list));
    var err = $("[data-errchip]");
    if (server.last_error) { err.hidden = false; err.textContent = "error · " + truncate(server.last_error, 60); err.title = server.last_error; }
    else err.hidden = true;
    // 알림 훅 실패 수(M5s §4.7) — 0 이면 그리지 않는다
    var nf = $("[data-notify-failures]");
    var nfb = nf ? notifyFailuresBadge(server, L()) : null;
    if (nf && nfb) { nf.hidden = false; nf.textContent = nfb.text; nf.title = nfb.title; }
    else if (nf) nf.hidden = true;
    var skew = $("[data-skew]");
    if (state.skewUnknown) { skew.hidden = false; skew.textContent = "clock unknown"; }
    else if (Math.abs(state.skewMs) > 30000) { skew.hidden = false; skew.textContent = "clock " + (state.skewMs > 0 ? "+" : "-") + fmtDuration(Math.abs(state.skewMs) / 1000); }
    else skew.hidden = true;
    var note = headerNoteKind(state.status, now(), state.prev, L());
    var noteEl = $("#banner-note");
    if (note && note.kind === "reload") {
      if (!sessionStorage.getItem("rcm.reloaded")) { sessionStorage.setItem("rcm.reloaded", "1"); location.reload(); return; }
      noteEl.hidden = false; noteEl.textContent = note.text; noteEl.className = "banner bad";
    } else if (note && note.kind === "restart") {
      noteEl.hidden = false; noteEl.textContent = note.text; noteEl.className = "banner warn";
    } else if (server.paused) {
      noteEl.hidden = false; noteEl.className = "banner warn";
      noteEl.innerHTML = esc(tr("header.paused", { by: server.paused.by || DASH, clock: fmtClock(server.paused.at, tz(), now()) })) + '<span class="mono">rcm resume</span>';
    } else {
      var localWorkers = (server.workers || []).filter(function (w) { return !w.worker; });
      var downs = localWorkers.filter(function (w) { return w.state === "down"; });
      var remoteDown = (server.workers || []).filter(function (w) { return w.worker && w.state === "down"; });
      if (downs.length) {
        var live = localWorkers.filter(function (w) { return w.state !== "down"; }).map(function (w) { return w.lane; });
        noteEl.hidden = false; noteEl.className = "banner bad";
        noteEl.textContent = tr("header.worker_stopped", {
          lanes: downs.map(function (w) { return w.lane; }).join(", "),
          error: errorText(downs[0].error, downs[0].error_code)
        }) + (live.length ? tr("header.lanes_left", { lanes: live.join(", ") }) : tr("header.nothing_can_start"));
      } else if (remoteDown.length) {
        // 원격 워커(M5b-2)가 heartbeat 을 멈췄다 — 그 풀의 잡은 서버가 lost 로 남긴다
        // 띠는 요약 한 문장이고 이름 목록은 「이름 보기」 뒤에 있다(Codex 가독성 검토 7번) — 긴 이름
        // 둘이 다 실리면 폰 첫 화면을 띠가 먹고 「끊겼다」보다 식별자가 먼저 읽혔다
        var names = []; remoteDown.forEach(function (w) { if (names.indexOf(w.worker) < 0) names.push(w.worker); });
        var un = unreachableNote(names, L());
        noteEl.hidden = false; noteEl.className = "banner warn";
        noteEl.innerHTML = '<span>' + esc(un.text) + "</span>" + (un.inline ? "" : '<button type="button" class="banner-more" id="banner-names" data-reveal="' + esc(un.list) + '" title="' + esc(un.list) + '">' + esc(tr("header.workers_names")) + "</button>");
      } else {
        var stalled = notScheduledRow();
        if (stalled) { noteEl.hidden = false; noteEl.className = "banner warn"; noteEl.textContent = tr("header.not_scheduled", { id: stalled.id, dur: fmtDuration(stalled.estimate && stalled.estimate.waited_seconds) }); }
        else noteEl.hidden = true;
      }
    }
    renderHeaderConn();
    state.footBase = tr("footer.server", { version: server.version || DASH, uptime: fmtDuration(server.uptime_seconds), schema: st.schema_version || DASH });
    $("[data-foot-server]").textContent = state.footBase;
    if (state.debug) setTimeout(debugLayout, 0);
  }
  // `?debug=1`: 레이아웃 진단 — 뷰포트보다 넓은 요소를 푸터에 적는다(모바일 넘침 추적용)
  function debugLayout() {
    var vw = document.documentElement.clientWidth;
    var wide = [];
    $$("body *").forEach(function (el) {
      var r = el.getBoundingClientRect();
      if (r.width > 0 && r.right > vw + 1) wide.push({ el: el, right: Math.round(r.right) });
    });
    wide.sort(function (a, b) { return b.right - a.right; });
    var desc = wide.slice(0, 8).map(function (w) {
      var e = w.el;
      return (e.tagName.toLowerCase() + (e.id ? "#" + e.id : "") + (e.className && typeof e.className === "string" ? "." + e.className.trim().split(/\s+/).join(".") : "")) + "@" + w.right;
    });
    $("[data-foot-server]").textContent = state.footBase + " · debug vw=" + vw + " scroll=" + document.documentElement.scrollWidth + " wide=" + desc.join(" | ");
  }
  function notScheduledRow() {
    var q = queueOf(state.status);
    if (!Array.isArray(q)) return null;
    for (var i = 0; i < q.length; i++) if (q[i].reason === "not_scheduled") return q[i];
    return null;
  }

  // ── 렌더: 요약 ──
  /**
   * 호스트 하나의 압력 — **직전 판정을 기억해서** 넘긴다(이력). 요약 한 줄과 호스트 절이 같은
   * 기억을 쓰므로 둘이 갈라질 수 없다. 같은 표본을 다시 먹여도 결과가 같아(고정점) 한 렌더에서
   * 몇 번을 불러도 안전하다.
   */
  function pressureOf(host) { return pressureMemo(state.hostVerdicts, host); }   // 열쇠는 `source:name`(M12, F20)
  function jl(id, text) { return '<button type="button" class="jlink" data-goto="' + id + '">' + esc(text) + "</button>"; }
  function stuckLineHtml(l) { return '<span class="sl" data-cut="sl" title="#' + l.jobId + " " + esc(l.text) + '">' + jl(l.jobId, "#" + l.jobId) + ' <span class="warn">' + esc(l.text) + "</span></span>"; }
  /** 「다른 컴퓨터 N건」 — 누르면 다른 컴퓨터의 줄이 펼쳐진다(펼침은 이 페이지에만 산다). */
  function otherComputersHtml(nm, label) {
    var h = '<span class="sl"><button type="button" class="jlink other-btn" data-other-computers aria-expanded="' + (state.showOthers ? "true" : "false") + '">' + esc(label) + "</button></span>";
    if (state.showOthers) h += (nm.otherLines || []).map(stuckLineHtml).join("");
    return h;
  }
  // ── 렌더: 이 컴퓨터 고르기 줄 (M12 §4.1) ──
  function renderHere() {
    var line = $("[data-here-line]");
    if (!line) return;
    var multi = multiMachine(state.status);
    line.hidden = !multi;
    if (!multi) return;
    var m = hereLine(state.status, currentComputer(), L());
    var b = $("[data-here-basis]");
    if (b.textContent !== m.basis) b.textContent = m.basis;
    b.title = m.full;
    line.setAttribute("data-here-how", m.how);
    line.setAttribute("data-here-guess", m.guess);
    line.setAttribute("data-here-token-guess", m.tokenGuess);
  }
  // ── 렌더: 워커 절 (M12 PR3 §4.7) ──
  function renderBoardVisibility() {
    var sec = $("#board");
    if (!sec) return;
    sec.hidden = !boardShown(state.status, state.view);
  }
  /** 워커가 끊기거나 돌아온 전이만 알린다 — 1초마다 바뀌는 글에는 `aria-live` 를 달지 않는다. */
  function announceBoard(m) {
    var cur = {};
    m.cards.forEach(function (c) { if (c.state !== "none") cur[c.name] = c.state === "down"; });
    var live = $("[data-board-live]");
    if (live && state.boardDown) {
      var said = [];
      Object.keys(cur).forEach(function (n) {
        if (state.boardDown[n] === undefined || state.boardDown[n] === cur[n]) return;
        said.push(tr(cur[n] ? "board.live_down" : "board.live_back", { name: n }));
      });
      if (said.length) live.textContent = said.join(" · ");
    }
    state.boardDown = cur;
  }
  function renderBoard() {
    renderBoardVisibility();
    var sec = $("#board");
    if (!sec || !state.status || state.bootGate) return;
    var head = $("[data-board-head]"), body = $("[data-board-body]");
    if (!head || !body) return;
    var m = boardModel(state.status, L(), currentComputer());
    var manage = $("[data-board-manage]");
    if (m.kind === "hidden") {   // 원격 워커가 없다 — 문구를 DOM 에 두지 않는다
      if (state.boardHtml !== "") { body.innerHTML = ""; head.textContent = ""; state.boardHtml = ""; }
      if (manage) manage.hidden = true;
      state.boardDown = null;
      return;
    }
    if (sec.hidden) return;   // 다른 탭이다 — 돌아오면 `showView` 가 다시 그린다
    // 지워진 워커의 접힘 기억을 치운다(워커 목록을 읽은 문서에서만)
    var pruned = boardOpenPrune(state.boardOpen, m);
    if (Object.keys(pruned).length !== Object.keys(state.boardOpen).length) { state.boardOpen = pruned; saveBoardOpen(); }
    var htext = boardHead(m, L());
    if (head.textContent !== htext) head.textContent = htext;
    var admin = !!state.token && !state.tokenBad && state.admin === true;
    // 「연결된 기기에서 관리」는 카드마다 되풀이하지 않고 절 머리에 하나만 둔다(관리자 · 원격 워커가 있을 때)
    if (manage) manage.hidden = !(admin && m.kind === "ok" && m.cards.some(function (c) { return !!c.worker; }));   // mutcheck: board-manage-link-for-everyone
    var out = boardHtml(m, { lang: L(), nowMs: now(), narrow: state.boardNarrow, open: state.boardOpen, memo: state.hostVerdicts });
    if (out !== state.boardHtml) { body.innerHTML = out; state.boardHtml = out; }
    renderExpectedWait(m);
    announceBoard(m);
  }
  /** M7 PR5 — 펼친 카드의 빈 자리 `[data-board-expect]` 에 「예상 대기」 한 줄을 넣고 `hidden` 을 푼다. 접힌 카드에는
   *  자리가 없어 건너뛴다(자리를 새로 만들지 않는다). 줄이 그대로면 손대지 않는다 — 초점이 그 버튼에 있을 수 있다. */
  function renderExpectedWait(m) {
    if (!m || m.kind !== "ok") return;
    var model = expectedWaitModel(state.status, m);
    var lang = L();
    var cards = $$("#board [data-board-card]");
    m.cards.forEach(function (c) {
      var el = null;
      cards.forEach(function (x) { if (!el && x.getAttribute("data-board-card") === c.name) el = x; });
      var slot = el ? $("[data-board-expect]", el) : null;
      if (!slot) return;
      var html = expectedWaitHtml(model[c.key], m.queueKnown, lang);
      if (slot._rcmExpect !== html) { slot.innerHTML = html; slot._rcmExpect = html; }
      if (slot.hidden) slot.hidden = false;
    });
  }
  function wireBoard() {
    if (typeof matchMedia !== "function") return;
    var mq = matchMedia(BOARD_NARROW_QUERY);
    state.boardNarrow = mq.matches;
    var on = function () { state.boardNarrow = mq.matches; withFocus(renderBoard); };
    if (typeof mq.addEventListener === "function") mq.addEventListener("change", on);
    else if (typeof mq.addListener === "function") mq.addListener(on);
  }
  function renderSummary() {
    var st = state.status;
    var p = pool0(st);
    var lost = state.conn.mode === "lost";
    // 요약이 따르는 컴퓨터(M12). 원격 워커가 없는 서버는 오늘 그대로다 — 이름표 · 합집합 · 접힘이 모두 꺼진다
    var multi = multiMachine(st);
    var hc = currentComputer();
    // 23
    var yj = hereYours(st, state.me, hc, L());
    var y;
    if (yj.kind === "no_token") y = '<span class="muted">' + esc(tr("summary.add_token")) + "</span>";
    else if (yj.kind === "unknown") y = '<span class="muted">' + esc(tr("summary.queue_unknown")) + "</span>";
    else if (yj.kind === "none") y = '<span class="muted">' + esc(tr("summary.no_jobs")) + "</span>";
    // 잡마다 한 줄(말줄임 · 전문은 title) — 글 길이가 요약 띠의 높이를 바꾸면 그 아래 큐가 통째로 움직인다
    else y = yj.lines.map(function (l) { return '<span class="sl" data-cut="sl" title="#' + l.jobId + " " + esc(l.text) + '">' + (l.tagText ? '<span class="row-tag" data-row-tag>' + esc(l.tagText) + "</span> " : "") + jl(l.jobId, "#" + l.jobId) + " " + esc(l.text) + "</span>"; }).join("") + (yj.more ? '<span class="sl muted">' + esc(tr("summary.and_more", { n: yj.more })) + "</span>" : "");
    // 토큰이 없어도 컴퓨터를 알면 이 컴퓨터의 일만 보인다 — 토큰을 넣으면 내가 낸 작업도 본다는 꼬리(새 버튼은 없다)
    if (yj.addToken) y += '<span class="sl muted">' + esc(tr("here.add_token")) + "</span>";
    $("[data-yours]").innerHTML = (lost ? '<span class="muted">' + esc(tr("summary.last_known")) + "</span>" : "") + y;
    // 24
    var nm = hereNeedsLook(notMoving(st, state.me, L()), st, hc, state.me);
    var s;
    if (nm.kind === "unknown") s = '<span class="muted">' + esc(tr(nm.why === "scheduled" ? "summary.scheduled_unknown" : nm.why === "holds" ? "summary.holds_unknown" : "summary.queue_unknown")) + "</span>";
    else if (nm.kind === "ok") s = lost
      ? '<span class="muted">' + esc(tr("summary.last_known") + tr("summary.nothing_stuck")) + "</span>"
      : '<span class="ok">' + esc(tr("summary.nothing_stuck")) + "</span>";
    else if (nm.kind === "clear_here") s = otherComputersHtml(nm, tr("here.clear_here", { n: nm.others }));
    else {
      // 세 줄까지 그리고, 넘치면 「그 밖에 N개 더」 — 「그 밖에 없음」은 다 그렸을 때만(stuckBand)
      var band = stuckBand(nm, L());
      s = band.lines.map(function (l) { return stuckLineHtml(l); }).join("")
        // 꼬리는 한 줄이다 — 「N개 더」와 「모름」이 함께여도 띠 높이를 한 줄만 쓴다
        + '<span class="sl muted">' + esc(band.tail.join(" · ")) + "</span>"
        + (nm.others ? otherComputersHtml(nm, tr("here.other", { n: nm.others })) : "");
    }
    $("[data-stuck]").innerHTML = (lost && (nm.kind === "list" || nm.kind === "clear_here") ?'<span class="muted">' + esc(tr("summary.last_known")) + "</span><br>" : "") + s;
    // 25
    var hs = hereSample(st, multi ? hc : { key: null });
    var host = hs.host;
    var hp = pressureOf(host);
    var lab = $("[data-host-lab]");
    // 숫자의 주인 — 다중 머신에서만 이름표를 단다. 1초 틱이 같은 글을 다시 만들 수 있게 속성에 둔다(F38)
    var owner = multi ? hostOwnerText(hs, L()) : null;
    if (owner) { lab.setAttribute("data-owner", owner); lab.title = owner; } else { lab.removeAttribute("data-owner"); lab.removeAttribute("title"); }
    var h;
    lab.removeAttribute("data-tick");
    if (hs.state === "unavailable") {
      var hp0 = hs.pool || p;
      h = '<span class="bad">' + esc(tr("summary.host_unavailable")) + "</span>"
        // 오류 문구는 띄어쓰기 없이 길 수 있다 — 한 줄로 말줄임하고 전문은 title 로(영역 A·B 합침)
        + (hp0 && hp0.hosts_error ? ' <span class="muted herr" data-cut="herr" title="' + esc(errorText(hp0.hosts_error, hp0.hosts_error_code)) + '">'
          + esc(truncate(errorText(hp0.hosts_error, hp0.hosts_error_code), 60)) + "</span>" : "");
      lab.textContent = hostLabText(null, owner, L());
    } else if (hs.state === "down") { h = '<span class="muted">' + esc(tr("here.host_down")) + "</span>"; lab.textContent = hostLabText(null, owner, L()); }
    else if (hp.verdict === "no_sample") { h = '<span class="muted">' + esc(tr("summary.host_no_sample")) + "</span>"; lab.textContent = hostLabText(null, owner, L()); }
    else {
      var age = secondsSince(host.sampled_at, now());
      var stale = host.stale || (isNum(age) && isNum(host.interval_seconds) && age > 3 * host.interval_seconds);
      lab.textContent = hostLabText(fmtAgo(age, L()), owner, L());
      // 표본은 대개 온 지 1초일 때 그려진다. 1초 틱이 세지 않으면 늘 「1s 전」이라 멈춘 것처럼 보인다
      lab.setAttribute("data-tick", "pressure");
      lab.setAttribute("data-from", host.sampled_at || "");
      var mark = function (v) { return isNum(v) ? (v >= 85 ? '<b class="warn">' + fmtPct(v) + "</b>" : "<b>" + fmtPct(v) + "</b>") : "<b>" + DASH + "</b>"; };
      var vcls = hp.verdict === "fine" ? "ok" : hp.verdict === "busy" ? "warn" : "muted";
      var vkey = "summary.verdict_" + (hp.verdict === "fine" || hp.verdict === "busy" || hp.verdict === "partial" ? hp.verdict : "unknown");
      var verdict = '<span class="' + vcls + '">· ' + esc(tr(vkey)) + "</span>";
      // 남은 공간은 디스크 숫자에 **붙여서** 그린다 — 문장 끝에 매달면 바로 앞의 GPU 것처럼 읽힌다
      var diskLow = (isNum(hp.disk) && hp.disk >= 85) || (isNum(hp.diskFree) && hp.diskFree < DISK_LOW_FREE);
      var diskMark = (diskLow ? '<b class="warn">' : "<b>") + fmtPct(hp.disk) + "</b>"
        + (isNum(hp.diskFree) ? ' <span class="' + (diskLow ? "warn" : "muted") + '">(' + esc(tr("summary.disk_free", { free: fmtDisk(hp.diskFree) })) + ")</span>" : "");
      h = esc(tr("summary.pressure", { cpu: "\u0000cpu\u0000", mem: "\u0000mem\u0000", gpu: "\u0000gpu\u0000", disk: "\u0000disk\u0000" }))
        .replace("\u0000cpu\u0000", mark(hp.cpu)).replace("\u0000mem\u0000", mark(hp.mem)).replace("\u0000gpu\u0000", mark(hp.gpu))
        .replace("\u0000disk\u0000", diskMark)
        + "<br>" + esc(tr("summary.load", { load: hp.load })) + " " + verdict
        + (stale ? ' <span class="stale-badge">' + esc(tr("host.stale", { dur: fmtDuration(age) })) + "</span>" : "");
    }
    $("[data-pressure]").innerHTML = h;
  }

  /**
   * 막대 채움의 폭은 **DOM 에 넣은 뒤에** 스타일로 준다. 자동 레이아웃 표의 `colspan` 칸 안에서는
   * 파싱 시점의 퍼센트 폭이 「폭을 모름 → auto(=100%)」로 굳어 다시 계산되지 않는다(Chrome 실측:
   * 616px 막대 안의 `width:25%` 가 616px 로 그려졌다 — 25% 라고 적힌 막대가 가득 차 보인다).
   * 넣은 뒤에 주면 그때는 칸 폭이 정해져 있어 제대로 풀린다. HTML 에는 값만 `data-fill` 로 싣는다.
   */
  function applyBarFills(root) {
    $$("[data-fill]", root).forEach(function (el) { el.style.width = el.getAttribute("data-fill") + "%"; });
  }
  /** 큐 본문을 갈아 끼운다 — 채움 폭 적용을 한자리에 묶어 둔다(빠뜨리면 막대가 거짓말을 한다). */
  function setQueueHtml(body, html) {
    body.innerHTML = html;
    applyBarFills(body);
  }

  // ── 렌더: 큐 ──
  function expandedGc() {
    var q = queueOf(state.status) || [];
    var ids = {};
    q.forEach(function (r) { ids[r.id] = true; });
    var changed = false;
    Object.keys(state.expanded).forEach(function (k) { if (!ids[k]) { delete state.expanded[k]; changed = true; } });
    if (changed) saveExpanded();
    var placeGone = false;
    Object.keys(state.placeAll).forEach(function (k) { if (!ids[k]) { delete state.placeAll[k]; placeGone = true; } });
    if (placeGone) savePlaceAll();
  }
  /** 큐 표의 머리줄. 두 곳(기본 풀·다른 풀)이 같은 것을 쓴다 — 갈라지지 않게 한 함수로. */
  function queueHeadHtml(tzName) {
    return "<thead><tr><th>" + esc(tr("queue.col_job")) + "</th><th>" + esc(tr("queue.col_key"))
      + "</th><th>" + esc(tr("queue.col_requester")) + "</th><th>" + esc(tr("queue.col_reason"))
      + "</th><th>" + esc(tr("queue.col_elapsed")) + "</th><th>" + esc(tr("queue.col_eta"))
      + ' <span class="tzh">· ' + esc(tzName) + '</span></th><th class="source">'
      + esc(tr("queue.col_source")) + "</th></tr></thead>";
  }

  function renderQueue() {
    var st = state.status;
    var p = pool0(st);
    var body = $("[data-queue-body]");
    $("[data-queue-header]").textContent = queueHeader(st, now(), L());
    if (!p) { body.innerHTML = '<div class="banner bad" role="alert" data-error="queue">' + esc(tr("queue.no_status")) + "</div>"; return; }
    // 예약 절(M5s) — 큐 표와 따로 가서 큐가 비었거나 못 읽어도 그린다
    var sched = scheduledSectionHtml(st);
    if (p.queue === null || p.queue === undefined) {
      body.innerHTML = '<div class="banner bad" role="alert" data-error="queue">' + esc(tr("queue.unavailable", { error: errorText(p.queue_error, p.queue_error_code) })) + "</div>" + sched;
      return;
    }
    var server = st.server || {};
    // 작업 없는 풀의 줄(M5z)은 작업이 있는 풀들의 표 아래, 예약 절 위다
    var idle = emptyPoolsHtml(st, tz(), now(), L());
    // 「다른 그룹에서 기다린다」는 다른 풀에 작업이 **정말 있을 때만** — 빈 풀의 줄이나 못 읽은 풀의 빨간 띠는 아니다
    if (!p.queue.length && otherPoolsHaveJobs(st)) {   // mutcheck: web-empty-pool-says-waiting
      setQueueHtml(body, '<div class="empty">' + esc(tr("queue.empty_other_pools")) + "</div>" + extraPoolsQueueHtml(st) + idle + sched);
      return;
    }
    if (!p.queue.length) {
      var presets = Array.isArray(st.presets) ? st.presets.map(function (x) { return x.name; }).join(" · ") : "";
      // 정지 · 워커 없음 · 열린 그룹 홀드 · 홀드 모름이면 「바로 시작」을 약속하지 않는다(P6-2)
      var emptyKey = queueEmptyKey(st);
      var emptyHtml = emptyKey
        ? esc(tr(emptyKey))
        : esc(tr("queue.empty")) + "<code>rcm run &lt;preset&gt;</code>" + esc(tr("queue.empty_hint"));
      body.innerHTML = '<div class="empty">' + emptyHtml + (presets ? '<br><span class="sub">' + esc(tr("queue.presets", { names: presets })) + "</span>" : "") + "</div>" + extraPoolsQueueHtml(st) + idle + sched;
      return;
    }
    expandedGc();
    var rows = sortQueue(p.queue);
    var nm = notMoving(st, state.me, L());
    var stuckIds = {};
    nm.lines.forEach(function (l) { stuckIds[l.jobId] = true; });
    var waiting = rows.filter(function (r) { return r.state !== "running" && r.state !== "cancelling"; });
    var hiddenCount = 0;
    var foldable = waiting.length > 20;
    if (!state.showAllQueue && foldable) {
      var keep = {};
      waiting.slice(0, 20).forEach(function (r) { keep[r.id] = true; });
      rows = rows.filter(function (r) { var w = r.state !== "running" && r.state !== "cancelling"; if (!w) return true; if (keep[r.id] || isMine(r, state.me) || stuckIds[r.id] || r.id === state.hl) return true; hiddenCount++; return false; });
    }
    var tzName = st.display_timezone || "local";
    // 도는 것과 기다리는 것을 눈으로 갈라 놓는다 — 한 덩어리면 뭐가 도는지 안 읽힌다(§4.6-라)
    var html = '<div class="qwrap"><table class="q">' + queueHeadHtml(tzName) + "<tbody>";
    queueGroups(rows, L()).forEach(function (g) {
      html += '<tr class="qgroup ' + g.key + '"><th colspan="7" scope="colgroup">' + esc(g.title) + "</th></tr>";
      if (!g.rows.length) {
        html += '<tr class="qgroup-empty"><td colspan="7">' + esc(tr(g.key === "running" ? "queue.group_none_running" : "queue.group_none_waiting")) + "</td></tr>";
        return;
      }
      g.rows.forEach(function (row) { html += queueRowHtml(row, st); });
    });
    html += "</tbody></table></div>";
    if (hiddenCount) html += '<button type="button" class="more" data-more-queue>' + esc(tr("queue.more", { n: hiddenCount })) + " " + icon("chevronDown") + "</button>";
    // 다 편 뒤에도 되돌릴 길이 있다(Codex 가독성 검토 8번) — 200행을 편 뒤 「적게 보기」가 없으면 못 접는다
    else if (foldable) html += '<button type="button" class="more" data-more-queue>' + esc(tr("queue.show_fewer")) + " " + icon("chevronUp") + "</button>";
    html += extraPoolsQueueHtml(st) + idle;
    setQueueHtml(body, html + sched);
  }
  /**
   * 큐 아래의 예약 절(M5s §4.1 「표시」). 시각순 · 행마다 프리셋 · 입력 · 요청자 · 시각 · 시작 마감,
   * 내 예약이면 취소 버튼. 못 읽었으면 빨간 띠 — 빈 목록(절을 그리지 않는다)과 다르다. ETA 는 없다.
   */
  function scheduledSectionHtml(st) {
    var sc = scheduledOf(st);
    if (sc.kind === "absent" || sc.kind === "empty") return "";
    if (sc.kind === "error") {
      return '<div class="sched" data-scheduled-section><div class="pool-h">' + esc(tr("sched.title", { n: DASH })) + "</div>"
        + '<div class="banner bad" role="alert" data-error="scheduled">' + esc(tr("sched.unavailable", { error: errorText(sc.error, sc.code) })) + "</div></div>";
    }
    var locked = cancelLocked(st && st.server, state.me ? { name: state.me, admin: state.admin } : null);
    var html = '<div class="sched" data-scheduled-section><div class="pool-h">' + esc(tr("sched.title", { n: sc.rows.length })) + "</div>";
    sc.rows.forEach(function (row) {
      var m = scheduledRowModel(row, tz(), now(), L(), state.me);
      var canAct = !!state.token && !state.tokenBad && (m.mine || state.me === null) && !locked && !row._cancelRequested;
      var chips = m.inputs.map(function (s) { return '<span class="chip" data-cut="chip" title="' + esc(s) + '">' + esc(s) + "</span>"; }).join("");
      if (sc.pools[row.id]) chips += '<span class="chip" data-cut="chip">' + esc(tr("pool.name", { name: sc.pools[row.id] })) + "</span>";
      if (m.attempt) chips += '<span class="chip">' + esc(m.attempt) + "</span>";
      html += '<div class="schedrow' + (m.mine ? " mine" : "") + (row._dim ? " dim" : "") + (state.hl === row.id ? " hl" : "") + '" data-scheduled="' + row.id + '" id="job-' + row.id + '">'
        + '<span class="id">#' + row.id + "</span>"
        + '<span class="pill scheduled"><span class="g" aria-hidden="true">' + stateGlyph("scheduled") + "</span> " + esc(stateWord("scheduled", L())) + "</span>"
        + '<span class="k"><span class="kn" data-cut="kn" title="' + esc(m.preset) + '">' + esc(m.preset) + "</span>" + chips + "</span>"
        + '<span class="rq" data-cut="rq" title="' + esc(m.requester) + '">' + esc(truncate(m.requester, 40)) + "</span>"
        + '<span class="when">' + esc(m.when) + ' <span class="muted">· ' + esc(m.deadline) + "</span></span>"
        + (m.reason ? '<span class="reason' + (m.reason.actionable ? " act" : "") + (m.reason.cls ? " " + esc(m.reason.cls) : "") + '" data-cut="reason" title="' + esc(m.reason.text) + '">' + esc(m.reason.text) + "</span>" : "")
        + (row._cancelRequested ? '<span class="sub">' + esc(tr("row.cancel_requested")) + "</span>"
          : canAct ? '<button type="button" class="btn danger cancel" data-cancel="' + row.id + '">' + esc(tr("row.cancel")) + "</button>" : "")
        + "</div>";
    });
    return html + "</div>";
  }
  // 기본 풀 밖의 풀(M5b): 풀 헤더 + 같은 표. 워커가 없으면 그 대기 행은 서버가 worker_down 으로 준다
  function extraPoolsQueueHtml(st) {
    var pools = poolsOf(st).slice(1);
    var html = "";
    var tzName = st.display_timezone || "local";
    pools.forEach(function (p) {
      var head = poolHeader(p, L());
      if (p.queue === null || p.queue === undefined) {
        html += '<div class="pool-h">' + esc(head) + '</div><div class="banner bad" role="alert" data-error="queue">' + esc(tr("queue.unavailable", { error: errorText(p.queue_error, p.queue_error_code) })) + "</div>";
        return;
      }
      if (!p.queue.length) return;  // 표는 잡이 있는 풀만 — 빈 풀의 한 줄은 `emptyPoolsHtml` 이 그린다
      html += '<div class="pool-h" data-pool="' + esc(p.name || "") + '">' + esc(tr("queue.pool_jobs", { head: head, n: p.queue.length })) + "</div>";
      html += '<div class="qwrap"><table class="q">' + queueHeadHtml(tzName) + "<tbody>";
      sortQueue(p.queue).forEach(function (row) { html += queueRowHtml(row, st); });
      html += "</tbody></table></div>";
    });
    return html;
  }
  function queueRowHtml(row, st) {
    var est = row.estimate || {};
    var busy = row.state === "running" || row.state === "cancelling";
    var expanded = busy && !!state.expanded[row.id];
    // 기다리는 행은 머신별 판정(`placement_detail`, M5n §8.3)이 있을 때만 펼친다. 도는 행의 펼침과
    // 갈래가 다르다 — 단계 · 로그 · 취소는 여기 없고, 접힌 행의 취소 버튼도 그대로 남는다.
    var placeLines = !busy ? placementDetailLines(row, L()) : [];
    // M7 PR5 — 어디로 갈지(`routing_choice`)가 있는 대기 행은 컴퓨터마다 한 줄도 펼친다
    var routeLines = !busy ? routingChoiceModel(row, L()).lines : [];
    var placeOpen = (placeLines.length > 0 || routeLines.length > 0) && !!state.expanded[row.id];
    // 펼친 블록은 집계 + 머신 다섯 + 「나머지 N대 보기」(Codex 가독성 검토 2번) — 접힌 행은 그대로다
    var place = placeOpen ? placementDetailModel(row, L(), !!state.placeAll[row.id]) : null;
    // 전체 진행 막대는 접힘과 무관하게 도는 행에 늘 붙는다 — 접기가 「어디까지 왔나」를 감추면
    // 접어 둘 수 없다. 단계 목록·로그 tail·액션만 ▸ 뒤에 있다.
    // 막대는 **진행 시간 칸 안**에 산다(별도의 막대 행이 아니다) — 한 작업이 한 줄이다.
    // 끊김 유예 중인 행은 마지막으로 들은 값에서 멈춘다 — 스스로 세면 잡이 도는 것처럼 보인다(G6)
    var live = canTick() && heardLive(row);
    var bar = progressBarHtml(row, L(), live);
    var mine = isMine(row, state.me);
    var cls = [];
    if (mine) cls.push("mine");
    var lc = laneClass(row);
    if (lc) cls.push(lc);
    if (expanded || placeOpen) cls.push("exp");
    if (state.hl === row.id) cls.push("hl");
    if (row._dim) cls.push("dim");
    var pos = isNum(row.position) ? '<span class="pos">' + esc(tr("ordinal.in_line", { ordinal: ordinal(row.position, L()) })) + "</span>" : "";
    var pill;
    if (row.state === "uploading") {
      var src = row.source || {};
      var pct = isNum(src.received_bytes) && isNum(src.bytes) && src.bytes > 0 ? Math.min(100, Math.round(src.received_bytes / src.bytes * 100)) : 0;
      pill = '<span class="pill uploading"><span class="g" aria-hidden="true">↑</span> ' + esc(stateWord("uploading", L())) + ' <span class="ub"><i style="width:' + pct + '%"></i></span></span>';
    } else if (row.state === "cancelling") pill = '<span class="pill cancelling"><span class="g" aria-hidden="true">■</span> ' + esc(stateWord("cancelling", L())) + "</span>";
    else pill = '<span class="pill ' + esc(row.state) + '"><span class="g" aria-hidden="true">' + stateGlyph(row.state) + "</span> " + esc(stateWord(row.state, L())) + "</span>";
    var opened = expanded || placeOpen;
    var expBtn = busy || placeLines.length || routeLines.length ? '<button type="button" class="exp-btn" data-toggle="' + row.id + '" aria-expanded="' + (opened ? "true" : "false") + '" aria-controls="exp-' + row.id + '" aria-label="' + esc(tr(opened ? "row.collapse_job" : "row.expand_job", { id: row.id })) + '" title="' + esc(tr(opened ? "row.collapse" : "row.expand")) + '">' + (opened ? "▾" : "▸") + "</button>" : "";
    var chips = "";
    var inputs = row.inputs || {};
    Object.keys(inputs).forEach(function (k) { chips += '<button type="button" class="chip" data-inputs="' + row.id + '" title="' + esc(JSON.stringify(inputs)) + '">' + esc(k + "=" + inputs[k]) + "</button>"; });
    if (row.concurrency_group) chips += '<span class="chip" data-cut="chip" title="' + esc(tr("row.group", { name: row.concurrency_group })) + '">' + esc(tr("row.group", { name: row.concurrency_group })) + "</span>";
    // 지정 잡(`rcm run --machine`)은 어느 머신을 기다리는지 칩으로 — any-capable 은 이유 칸이 말한다
    if (typeof row.target_worker === "string" && row.target_worker) chips += '<span class="chip" data-cut="chip" title="' + esc(placementLabel(row, L())) + '">' + esc(placementLabel(row, L())) + "</span>";
    chips += priorityChip(row, L());
    chips += trialTagHtml(row, L());   // M7 PR3 — 시운전 잡은 기준 잡 번호를 단다
    var req = row.requester || {};
    var joiners = Array.isArray(row.joiners) ? row.joiners : [];
    var requester = '<span class="rq" data-cut="rq" title="' + esc((req.label || req.name || DASH) + " · " + tr("row.token_of", { name: req.name || "" })) + '">' + esc(truncate(req.label || req.name || DASH, 40)) + "</span>"
      + (mine && req.name === state.me ? '<span class="you">' + esc(tr("row.you")) + "</span>" : "")
      + (joiners.length ? '<button type="button" class="joiners" title="' + esc(tr("row.also_waiting", { labels: joiners.map(function (j) { return j.label || j.name; }).join(", ") })) + '">+' + joiners.length + "</button>" : "");
    if (mine && req.name !== state.me) requester += '<span class="you">' + esc(tr("row.you_joined")) + "</span>";
    var r = reasonText(row, st, now(), L());
    // 이유 문구에는 서버가 준 문자열(ref · group · label)이 들어간다 — escape 한 뒤 잡 링크만 버튼으로 바꾼다
    var reasonHtml = esc(r.text);
    r.links.forEach(function (l) { var id = l.jobId; reasonHtml = reasonHtml.replace("#" + id, '<button type="button" class="jlink" data-goto="' + id + '">#' + id + "</button>"); });
    // 한 갈래다 — 형편은 class 하나로만 말한다(칩 세 갈래를 따로 조립하던 자리).
    // 이유는 두 줄로 못 박힌다(style.css) — 메모 30개짜리 이유도 행을 늘리지 않게. 전문은 title 로.
    var reasonCell = '<span class="reason' + (r.actionable || busy ? " act" : "") + (r.cls ? " " + r.cls : "")
      + '" data-cut="reason" data-label="' + esc(tr("queue.col_reason")) + '" title="' + esc(r.text) + '">' + (r.cls === "blocked" ? icon("chain") + " " : "") + reasonHtml + "</span>";
    if (!busy) reasonCell += routingReasonHtml(row, L());   // M7 PR5 — 어디로 갈 것으로 보이나(`routing_choice`)
    // 펼치지 않아도 지금 무엇을 하는지 읽혀야 한다(§4.6-라). 스텝 초는 기준점으로 스스로 센다.
    var nowStep = busy && !expanded ? stepNowHtml(row.progress, live) : "";
    if (nowStep) reasonCell += '<div class="sub step-now">' + nowStep + "</div>";
    if (row.state === "uploading" && row.reason === "upload_stalled") reasonCell += '<div class="sub">' + esc(tr("row.stalled_note")) + "</div>";
    if (row._cancelRequested) reasonCell += '<div class="sub">' + esc(tr("row.cancel_requested")) + "</div>";
    // 접힌 행이면 내 잡을 여기서 바로 세울 수 있어야 한다 — 폰에서 유일한 취소 경로이고, 도는
    // 잡을 멈추는 일이 스텝 목록을 구경하는 일보다 급하다(사용자 검사 U3.6 · Codex 리뷰 4).
    // 서버가 취소에 제출 capability 를 요구하면(M5j G5) 페이지는 그것을 못 가진다 — admin 이 아니면
    // 버튼 대신 이유 한 줄. 내 잡에만(남의 잡은 오늘도 버튼이 없다).
    var locked = cancelLocked(st && st.server, state.me ? { name: state.me, admin: state.admin } : null);
    var canActRow = !!state.token && !state.tokenBad && (mine || state.me === null) && !locked;
    if (!expanded && canActRow && !row._cancelRequested && row.state !== "cancelling") reasonCell += '<div class="sub"><button type="button" class="btn danger cancel" data-cancel="' + row.id + '">' + esc(tr("row.cancel")) + "</button></div>";
    else if (!expanded && locked && mine && !!state.token && !state.tokenBad && row.state !== "cancelling") reasonCell += '<div class="sub cancel-locked">' + esc(tr("row.cancel_locked")) + "</div>";
    var el = elapsedText(row, now(), L());
    var elapsedCell = busy && isNum(est.elapsed_seconds) && heardLive(row)
      ? '<span data-tick="elapsed" data-from="' + esc(row.started_at || "") + '">' + esc(el.main) + "</span>" + (el.sub ? '<div class="sub">' + esc(el.sub) + "</div>" : "")
      : (row.state === "queued" ? '<span data-tick="waiting" data-from="' + esc(row.created_at || "") + '">' + esc(el.main) + "</span>" : esc(el.main));
    if (bar) elapsedCell += bar;
    var eta = etaText(row, tz(), now(), L());
    var conf = confidenceBadge(est, L());
    var etaCell = '<span class="eta"><span class="clk">' + esc(eta.clock) + "</span>" + (eta.rel ? ' <span class="in">· ' + esc(eta.rel) + "</span>" : "") + '</span><br><span class="conf ' + esc(conf.cls) + '"' + (conf.title ? ' title="' + esc(conf.title) + '"' : "") + ">" + esc(conf.text) + "</span>";
    if (est.overdue && !est.stuck) etaCell = '<span class="eta">' + DASH + '</span><br><span class="conf over">' + esc(tr("eta.overdue")) + "</span>";
    var source = sourceHtml(row, L(), false);
    // 칸마다 번역된 라벨(Codex 가독성 검토 4번) — 폰에서 머리줄이 사라지면 긴 값들이 한 덩어리로
    // 읽힌다. 라벨을 보일지는 style.css 가 정한다(폰에서 상태 · 실행한 사람 · 완료 예상만).
    var lab = function (key) { return ' data-label="' + esc(tr(key)) + '"'; };
    var h = '<tr class="' + cls.join(" ") + '" data-job="' + row.id + '" id="job-' + row.id + '">' +
      '<td class="job"' + lab("queue.col_job") + ">" + expBtn + '<span class="id">#' + row.id + "</span> " + pill + pos + "</td>" +
      '<td class="key"' + lab("queue.col_key") + ">" + keyWithLinkHtml(row.key || row.preset || DASH, row.link) + chips + "</td>" +
      '<td class="requester"' + lab("queue.col_requester") + ">" + requester + "</td>" +
      '<td class="reason"' + lab("queue.col_reason") + ">" + reasonCell + "</td>" +
      '<td class="elapsed"' + lab("queue.col_elapsed") + ">" + elapsedCell + "</td>" +
      '<td class="eta"' + lab("queue.col_eta") + ">" + etaCell + "</td>" +
      '<td class="source"' + lab("queue.col_source") + ">" + source + "</td></tr>";
    if (expanded) h += '<tr class="expanded" data-job="' + row.id + '"><td colspan="7" class="prog" id="exp-' + row.id + '">' + progressHtml(row) + '<div class="src-block sub">' + sourceHtml(row, L(), true) + "</div>" + tailHtml(row) + "</td></tr>";
    else if (placeOpen) {
      var allPlace = !!state.placeAll[row.id];
      h += '<tr class="expanded place" data-job="' + row.id + '"><td colspan="7" class="prog" id="exp-' + row.id + '">'
        + (routeLines.length ? '<ul class="place-list route-list" data-routing-options>'
          + routeLines.map(function (t) { return '<li title="' + esc(t) + '">' + esc(t) + "</li>"; }).join("") + "</ul>" : "")
        + (place.summary ? '<div class="place-sum">' + esc(place.summary) + "</div>" : "")
        + '<ul class="place-list">'
        + place.lines.map(function (l) { return '<li class="' + esc(l.cls) + '" title="' + esc(l.text) + '">' + esc(l.text) + "</li>"; }).join("") + "</ul>"
        + (place.total > PLACE_SHOWN
          ? '<button type="button" class="more place-more" data-place-more="' + row.id + '" aria-expanded="' + (allPlace ? "true" : "false") + '">'
            + esc(allPlace ? tr("place.fewer") : tr("place.more", { n: place.hidden })) + " " + icon(allPlace ? "chevronUp" : "chevronDown") + "</button>"
          : "")
        + "</td></tr>";
    }
    return h;
  }
  /**
   * 소스 칸. `full` 이 false 면 커밋 해시(와 uncommitted 표지)만 — 저장소 주소는 행마다 같은 값이
   * 되풀이돼 표를 옆으로 늘린다(§4.1). 펼친 블록이 `full` 로 한 번 보여 준다.
   * 기본은 true 라 이 함수를 직접 부르는 쪽(그리고 오늘의 단언)은 그대로다.
   */
  function sourceHtml(row, lang, full) {
    var s = row.source || {};
    var showAll = full !== false;
    if (s.mode === "git_ref") {
      var refLine = '<div class="sub">' + esc(s.repo || "") + " · " + esc(T(lang, "row.ref", { ref: s.ref || DASH })) + "</div>";
      return '<button type="button" class="sha" data-src="' + row.id + '">' + esc((s.sha || "").slice(0, 7) || DASH) + "</button>"
        + (showAll ? refLine : '<div class="sub">' + esc(T(lang, "row.ref", { ref: s.ref || DASH })) + "</div>");
    }
    if (row.state === "uploading" && !s.base_sha) return '<span class="sub">' + esc(T(lang, "row.not_received")) + "</span>";
    var sha = (s.base_sha || "").slice(0, 7);
    return '<button type="button" class="sha" data-src="' + row.id + '" title="' + esc(T(lang, "row.tree", { hash: s.tree_hash || DASH })) + '">' + esc(sha || DASH) + "</button>"
      + (s.dirty ? '<span class="uncommitted">' + esc(T(lang, "row.uncommitted")) + "</span>" : "")
      + (showAll ? '<div class="sub">' + esc(s.repo || "") + "</div>" : "");
  }
  /* 잡 링크(v22) — 호출자가 잡에 붙인 `link: {url, label}`(예: 그 커밋의 PR). rcm 은 그게 무엇인지
     모른다(결정 30). 서버가 이미 거르지만(core/joblink.py) 여기서 **다시** 본다 — 이 문자열은 href 로
     들어간다. `http://`·`https://` 절대 주소가 아니면, 공백·제어문자가 있으면, 500자를 넘으면 링크를
     안 만든다. 소문자 스킴만 받는 것도 서버와 같다(`JavaScript:` 같은 대소문자 장난이 여기서 끝난다). */
  // 함수 선언만 둔다 — 이 자리는 `typeof document` 의 return 뒤라 `var` 값은 node 테스트에서 안 선다.
  function linkLimits() { return { url: 500, label: 40 }; }
  function linkUrl(link) {
    var url = link && typeof link === "object" ? link.url : null;
    if (typeof url !== "string" || !url || url.length > linkLimits().url) return null;
    if (/[\s\u0000-\u001f\u007f-\u009f\u200b-\u200f\u2028-\u202e\u2060-\u2064\ufeff]/.test(url)) return null;
    if (!/^https?:\/\/[^\/?#]/.test(url)) return null;
    if (typeof URL === "function") {
      try {
        var u = new URL(url);
        if ((u.protocol !== "http:" && u.protocol !== "https:") || !u.hostname) return null;
      } catch (e) { return null; }
    }
    return url;
  }
  /** 칩의 글. 라벨이 없으면 주소의 호스트와 경로 끝 둘(`github.com/…/pull/816`). 링크가 아니면 null. */
  function jobLinkLabel(link) {
    var url = linkUrl(link);
    if (!url) return null;
    var label = typeof link.label === "string" ? link.label : "";
    if (!label) {
      var m = /^https?:\/\/([^\/?#]+)([^?#]*)/.exec(url);
      var host = m ? m[1].replace(/^[^@]*@/, "") : url;
      var segs = (m ? m[2] : "").split("/").filter(Boolean);
      label = host + (segs.length > 2 ? "/…/" : segs.length ? "/" : "") + segs.slice(-2).join("/");
    }
    return truncate(label, linkLimits().label);
  }
  /** `<a class="job-link">` 한 개 또는 빈 문자열. 새 탭 · opener 없음 · 전체 주소는 title. 글은 한 줄로
      말줄임된다(style.css `.job-link`) — 대기열 행 높이 고정(#181)을 깨지 않는다. 화살표는 장식이다. */
  function jobLinkHtml(link) {
    var label = jobLinkLabel(link);
    if (label === null) return "";
    var url = link.url;
    return '<a class="job-link" href="' + esc(url) + '" target="_blank" rel="noopener noreferrer" title="' + esc(url) + '">'
      + '<span class="jl-t">' + esc(label) + '</span> <span class="jl-a" aria-hidden="true">↗</span></a>';
  }
  /** 잡 이름 + 링크 칩을 한 줄로. 링크가 없으면 오늘의 `<span class="key">` 그대로다. */
  function keyWithLinkHtml(keyText, link, cls) {
    // 칸 폭에서 한 줄로 **가운데** 말줄임된다(style.css `.mx`) — 전문은 title 로, 잘렸으면 `data-cut`
    // 이 탭 · 키보드로 여는 손잡이가 된다(Codex 가독성 검토 1 · 6번)
    var c = cls || "key";
    var name = '<span class="' + c + '" title="' + esc(keyText) + '" data-cut="' + c + '">' + midHtml(keyText) + "</span>";
    var chip = jobLinkHtml(link);
    return chip ? '<span class="key-line">' + name + chip + "</span>" : name;
  }

  /** 시계 차이를 아는가 — 모르면 기준점으로 세지 않는다(조용히 브라우저 시계로 넘어가지 않는다). */
  function canTick() { return !state.skewUnknown; }

  /** 도는 행 한 줄: 「스텝 2/4 analyze 12s」. 초는 1초 틱이 스스로 센다. */
  function stepNowHtml(prog, live) {
    if (!prog || prog.phase === "materializing" || !prog.current_name) return "";
    var cur = runningStep(prog);
    if (!cur) return "";
    var total = isNum(prog.steps_total) ? prog.steps_total : "?";
    var i = isNum(prog.current_index) ? prog.current_index : prog.steps_done;
    var dur = fmtDuration(prog.current_seconds);
    var secs = live && cur.started_at
      ? '<span data-tick="elapsed" data-from="' + esc(cur.started_at) + '">' + esc(dur) + "</span>"
      : esc(dur);
    // 이름과 시간을 두 칸으로 나눈다 — 이름만 한 줄 말줄임(전문은 title), 몇 초째는 늘 보인다.
    // 한 덩어리 글이면 단계가 바뀔 때마다 1~3줄로 접혔다 펴져 행 높이가 출렁인다(2026-10-26 오너 보고).
    var label = tr("progress.now", { cur: i, total: total, step: prog.current_name });
    return '<span class="sn-name" data-cut="sn" title="' + esc(label) + '">' + esc(label) + '</span> <span class="sn-t">' + secs + "</span>";
  }

  function progressHtml(row) {
    var prog = row.progress;
    if (!prog || prog.phase === "materializing") return "";
    var busyRow = row.state === "running" || row.state === "cancelling";
    var head = progressHeadHtml(prog, L(), busyRow && canTick() && heardLive(row));
    var steps = Array.isArray(prog.steps) ? prog.steps : [];
    var total = isNum(prog.steps_total) ? prog.steps_total : steps.length;
    var failed = failedStepCount(prog);
    var h = '<div class="head"><b class="ph" data-cut="ph" title="' + esc(progressHead(prog, L()) || "") + '">' + (head || "") + "</b>" + (failed ? ' <span class="fail">' + esc(tr("progress.steps_failed", { n: failed })) + "</span>" : "") + ' <span class="note" title="' + esc(tr("progress.timing_note")) + '">ⓘ</span></div>';
    if (steps.length) {
      var segs = "";
      var pending = Math.max(0, total - steps.length);
      // 칸 폭은 CSS 의 flex 가 똑같이 나눈다 — 퍼센트는 표 안에서 틀어진다(style.css `.pbar i` 주석)
      steps.forEach(function (s) { segs += '<i class="' + (s.state === "running" ? "run" : s.ok === false ? "fail" : "") + '"></i>'; });
      for (var i = 0; i < pending; i++) segs += '<i class="pend"></i>';
      // 스텝 띠는 아래 목록을 눈으로 요약할 뿐이다. 한 잡에 progressbar 가 둘이면 보조기기가
      // 같은 잡의 서로 다른 두 값을 읽는다 — 의미는 행 아래 전체 막대 하나가 진다.
      h += '<div class="minibar" aria-hidden="true">' + segs + "</div>";
      h += '<div class="steps">';
      var live = busyRow && canTick() && heardLive(row);
      steps.forEach(function (s) {
        var c = s.state === "running" ? "run" : s.ok === false ? "fail" : "";
        var tick = live && s.state === "running" && s.started_at ? ' data-tick="elapsed" data-from="' + esc(s.started_at) + '"' : "";
        h += '<div class="step ' + c + '"><span class="g" aria-hidden="true">' + stepMark(s) + '</span><span class="sn" data-cut="step" title="' + esc(s.name) + '">' + esc(s.name) + '</span><span class="s"' + tick + ">" + esc(fmtDuration(s.seconds)) + "</span></div>";
      });
      for (var j = 0; j < pending; j++) h += '<div class="step pend"><span class="g" aria-hidden="true">·</span><span>…</span><span class="s">' + DASH + "</span></div>";
      h += "</div>";
    }
    // 스텝 안의 단위 격자(`::rcm::progress::`) — 스텝 목록 아래, 둘 이상일 때만
    h += unitsGridHtml(prog, L());
    return h;
  }
  function tailHtml(row) {
    var busy = row.state === "running" || row.state === "cancelling";
    var mine = isMine(row, state.me);
    var h = "";
    if (Array.isArray(row.log_tail) && row.log_tail.length) h += '<div class="tail">' + esc(row.log_tail.slice(-5).join("\n")) + "</div>";
    else if (!state.token) h += '<div class="sub" style="margin-top:8px">' + esc(tr("row.add_token_for_log")) + "</div>";
    var canAct = !!state.token && !state.tokenBad && (mine || state.me === null);
    // 취소만 잠긴다(M5j G5) — 로그는 그 잡의 토큰으로 오늘처럼 읽는다
    var locked = cancelLocked(state.status && state.status.server, state.me ? { name: state.me, admin: state.admin } : null);
    var joiners = Array.isArray(row.joiners) ? row.joiners.length : 0;
    var note = !state.token ? "" : (!mine ? '<span class="sub">' + esc(tr("row.not_your_job")) + "</span>"
      : (locked ? '<span class="sub cancel-locked">' + esc(tr("row.cancel_locked")) + "</span>"
      : (joiners ? '<span class="sub">' + esc(tr("row.others_waiting", { n: joiners })) + "</span>" : "")));
    h += '<div class="actions"><button type="button" class="btn log" data-log="' + row.id + '"' + (canAct ? "" : " disabled") + ">" + esc(tr("row.log")) + "</button>" +
      '<button type="button" class="btn danger cancel" data-cancel="' + row.id + '"' + (canAct && !locked && busy && row.state !== "cancelling" ? "" : " disabled") + ">" + esc(tr("row.cancel")) + "</button>" +
      note + "</div>";
    return h;
  }

  // ── 렌더: 호스트 (항목 16 · 19) ──
  function sparkline(history, key) {
    if (!Array.isArray(history) || history.length < 2) return "";
    var vals = history.map(function (h) { return isNum(h[key]) ? h[key] : null; });
    var max = Math.max.apply(null, vals.filter(isNum).concat([1]));
    var W = 90, H = 18, n = vals.length;
    var segs = [], cur = [];
    var gaps = [];
    for (var i = 0; i < n; i++) {
      var x = (i / (n - 1)) * W;
      if (isNum(vals[i])) { cur.push(x.toFixed(1) + "," + (H - 2 - (vals[i] / max) * (H - 4)).toFixed(1)); }
      else { if (cur.length) { segs.push(cur); cur = []; } gaps.push(i); }
    }
    if (cur.length) segs.push(cur);
    var svg = '<svg viewBox="0 0 90 18" aria-hidden="true">';
    for (var s = 0; s < segs.length; s++) {
      svg += '<polyline points="' + segs[s].join(" ") + '"></polyline>';
      if (s + 1 < segs.length) svg += '<polyline class="gap" points="' + segs[s][segs[s].length - 1] + " " + segs[s + 1][0] + '"></polyline>';
    }
    return svg + "</svg>";
  }
  /**
   * 접힌 호스트 절의 한 줄. 「세 질문」에 호스트는 없다(§4.1) — 평소엔 접어 둔다.
   *
   * `warn` 은 그 한 줄을 물들이고, `alert` 는 절을 **한 번** 펼친다. 둘이 다른 이유: 부하가
   * 높은 것은 빌드 머신이 **일하는 중**이라는 뜻이지 사람이 손댈 일이 아니다. 펼치는 것은
   * 사람이 봐야 하는 것 — 표본이 안 온다 · 호스트를 못 읽는다 · 디스크가 바닥이다 — 뿐이다.
   */
  function hostDigest() {
    var p = pool0(state.status);
    if (!p) return { text: tr("host.no_sample"), warn: false, alert: false };
    if (p.hosts === null || p.hosts === undefined) {
      return { text: tr("host.unavailable", { error: errorText(p.hosts_error, p.hosts_error_code) }), warn: true, alert: true };
    }
    var cards = hostCards(state.status, L());
    if (!cards.length) return { text: tr("host.no_sample"), warn: false, alert: false };
    var worst = null, stale = false, lowDisk = false;
    cards.forEach(function (c) {
      var hp = pressureOf(c.host);
      var age = secondsSince(c.host.sampled_at, now());
      if (c.host.stale || (isNum(age) && isNum(c.host.interval_seconds) && age > 3 * c.host.interval_seconds)) stale = true;
      if (isNum(hp.diskFree) && hp.diskFree < DISK_LOW_FREE) lowDisk = true;
      if (!worst || (hp.verdict === "busy" && worst.verdict !== "busy")) worst = hp;
    });
    var names = cards.map(function (c) { return c.host.name || DASH; }).join(" · ");
    var vkey = "summary.verdict_" + (worst.verdict === "fine" || worst.verdict === "busy" || worst.verdict === "partial" ? worst.verdict : "unknown");
    return {
      text: tr("host.digest", { names: names, n: cards.length, state: tr(vkey) }),
      warn: worst.verdict === "busy" || stale,
      alert: stale || lowDisk
    };
  }

  // 호스트 카드의 「rcm 데이터」 한 줄 (M5g §5.4) — 이 서버가 쥔 부피와 천장.
  // 경고는 셋 중 하나면 켠다: 예산 초과 · 바닥 아래 · 무진전 latch.
  // **모르는 값은 0 이 아니다** — 못 잰 회계를 0 GB 로 그리면 「지키고 있다」는 거짓말이 된다.
  function jobStorageLine(doc, now, lang) {
    if (!doc || !isNum(doc.volume_bytes) && !doc.error_code) return null;
    var limit = isNum(doc.limit_bytes) ? doc.limit_bytes : null;
    var free = isNum(doc.free_bytes) ? doc.free_bytes : null;
    var floor = isNum(doc.min_free_bytes) ? doc.min_free_bytes : null;
    var warn = Boolean(
      doc.no_progress ||
      doc.budget_unreachable ||
      (limit !== null && isNum(doc.volume_bytes) && doc.volume_bytes > limit) ||
      (floor !== null && free !== null && free < floor)
    );
    if (!isNum(doc.volume_bytes)) return { text: T(lang, "host.job_storage_unknown"), warn: true };
    var left = null;
    if (doc.next_sweep_at && now) {
      var secs = (Date.parse(doc.next_sweep_at) - Date.parse(now)) / 1000;
      if (isNum(secs)) left = fmtDuration(Math.max(0, secs));
    }
    // 회계의 나이(I6) — measured_at 은 합계에 기여한 측정 중 가장 오래된 것이라 「방금 쟀다」가 아니다.
    var measured = "";
    if (doc.measured_at && now) {
      var age = (Date.parse(now) - Date.parse(doc.measured_at)) / 1000;
      if (isNum(age)) measured = fmtAgo(Math.max(0, age), lang);
    }
    return {
      text: T(lang, "host.job_storage", {
        used: fmtDisk(doc.volume_bytes),
        limit: limit === null ? "" : fmtDisk(limit),
        next: left || "",
        measured: measured
      }),
      warn: warn
    };
  }

  function renderHostDigest() {
    var d = hostDigest();
    var el = $("[data-host-digest]");
    if (el) { el.textContent = d.text; el.title = d.text; el.className = "n" + (d.warn ? " warn" : ""); }
    var det = $("#host-details");
    if (!det) return;
    // 사람이 직접 여닫은 적이 있으면 그 선택이 이긴다. 없으면 `alert` 일 때 **한 번** 펼치고,
    // **저절로 닫지는 않는다**(`|| det.open`) — 화면은 읽는 사람 발밑을 빼지 않는다. 닫는 것은
    // 사람의 일이다. 판정으로 열림 상태를 매 렌더 다시 쓰면 85 를 스칠 때마다 절이 여닫히며
    // 그 아래가 통째로 뛴다(2026-09-14 실측: 2분에 3번 · 315px · CLS 0.245).
    var choice = lsGet("rcm.host");
    var want = choice === "open" ? true : choice === "closed" ? false : (d.alert || det.open);
    if (det.open !== want) { det.dataset.byRender = "1"; det.open = want; }
  }

  function renderHost() {
    var p = pool0(state.status);
    var body = $("[data-host-body]");
    renderHostDigest();
    if (!p) { body.innerHTML = '<div class="empty">' + esc(tr("host.no_sample")) + "</div>"; return; }
    if (p.hosts === null || p.hosts === undefined) { body.innerHTML = '<div class="banner bad" role="alert" data-error="hosts">' + esc(tr("host.unavailable", { error: errorText(p.hosts_error, p.hosts_error_code) })) + "</div>"; return; }
    var cards = hostCards(state.status, L());
    if (!cards.length) { body.innerHTML = '<div class="empty">' + esc(tr("host.no_sample")) + "</div>"; return; }
    body.innerHTML = cards.map(function (c) { return hostCardHtml(c.host, c.title); }).join("");
  }

  // ── 머신 (M5n §8.3) ──
  // `/api/machines` 는 토큰 없이도 읽힌다(read_auth 서버면 읽기 토큰). `/api/status` 의 머신 요약이
  // 바뀔 때만 다시 받는다 — 매 갱신마다 받지 않는다. 404(옛 서버)는 「표가 없다」이지 오류가 아니다.
  function machinesKeyOf(doc) {
    var s = (doc && doc.server) || {};
    return JSON.stringify([s.generation === undefined ? null : s.generation, s.machines === undefined ? null : s.machines]);
  }
  function maybeFetchMachines(doc) {
    var key = machinesKeyOf(doc);
    if (key === state.machinesKey) return;
    state.machinesKey = key;
    fetchMachines();
  }
  function fetchMachines() {
    if (state.machinesLoading) { state.machinesAgain = true; return Promise.resolve(); }
    state.machinesLoading = true;
    return api("/api/machines").then(function (r) {
      if (r.status === 404) { state.machines = null; state.machinesMissing = true; return null; }
      if (!r.ok) throw new Error("machines " + r.status);
      return r.json().then(function (doc) {
        state.machinesMissing = false;
        state.machines = doc && typeof doc === "object" ? doc : null;
      }).then(fetchRouting);
    }).catch(function () {
      /* 못 받으면 마지막 문서를 그대로 둔다 — 다음 요약 변화나 펼침에서 다시 받는다 */
      state.machinesKey = null;
    }).then(function () {
      state.machinesLoading = false;
      if (state.machinesAgain) { state.machinesAgain = false; fetchMachines(); return; }
      if (state.status) withFocus(function () { renderHeader(); renderMachines(); });
    });
  }
  /**
   * M7 PR5 — `/api/routing`(PR2 · PR4). 404(옛 서버)와 그 밖의 실패는 블록이 없다는 뜻이다 — 못 읽은 것을 마지막
   * 문서로 보이지 않는다(fail-open 금지). 요청을 보낸 뒤 토큰이 바뀌었으면 그 답은 옛 토큰의 것이라 버린다.
   * 던지지 않는다.
   */
  function fetchRouting() {
    var sent = state.token;
    function mine() { return state.token === sent; }
    return api("/api/routing?days=14").then(function (r) {
      if (!r.ok) return null;   // 404 · 401 · 5xx 모두 문서 없음이다 — mutcheck: m7-routing-failure-keeps-last
      return r.json();
    }).then(function (doc) {
      if (mine()) state.routing = doc && typeof doc === "object" ? doc : null;   // mutcheck: m7-routing-late-answer-shown
    }).catch(function () {
      if (mine()) state.routing = null;
    });
  }
  function machineList() {
    return state.machines && Array.isArray(state.machines.machines) ? state.machines.machines : [];
  }
  function findMachine(id) {
    var list = machineList();
    for (var i = 0; i < list.length; i++) if (list[i] && list[i].id === id) return list[i];
    return null;
  }
  /** 머리줄 워커 필 옆의 `환경 바뀜` 칩들 — 24시간 안에 지문이 바뀐 머신마다 하나. */
  function envChipsHtml() {
    var out = "";
    machineList().forEach(function (m) {
      var chip = envChangedChip(m, now(), L());
      if (!chip) return;
      var name = (m && (m.display_name || m.id)) || DASH;
      out += '<button type="button" class="envchip' + (chip.red ? " red" : "") + '" data-envchip="' + esc(m.id) + '"'
        + ' title="' + esc([name + " · " + chip.text].concat(chip.lines).join("\n")) + '"><b>' + esc(name) + "</b> " + esc(chip.text) + "</button>";
    });
    return out;
  }
  /** 칩을 누르면 바뀐 프로브의 앞 → 뒤 값. */
  function showEnvChange(id) {
    var m = findMachine(id);
    var chip = m ? envChangedChip(m, now(), L()) : null;
    if (!chip) return;
    var name = m.display_name || m.id || DASH;
    toast(name + " · " + chip.text + (chip.lines.length ? " — " + chip.lines.join("; ") : ""));
  }
  /** `/api/status` 에 함께 오는 머신 요약(`server.machines[]`). 옛 서버면 빈 배열. */
  function machineSummaries() {
    var s = state.status && state.status.server;
    return s && Array.isArray(s.machines) ? s.machines : [];
  }
  function renderMachinesVisibility() {
    var sec = $("#machines-section");
    if (!sec) return;
    // 절이 보일지는 **상태 문서의 요약**으로 첫 렌더에서 정한다. `/api/machines` 를 받은 뒤에야
    // 보이게 하면 첫 그림 뒤에 절 하나(44px)가 끼어들어 그 아래 「최근」이 통째로 밀린다
    // (CI ubuntu 3.13 에서 잡힌 회귀 — 느린 기계일수록 측정 사이에 끼어든다).
    sec.hidden = state.view !== "queue" || state.machinesMissing
      || !(machineSummaries().length || machineList().length);
  }
  function renderMachines() {
    renderMachinesVisibility();
    var body = $("[data-machines-body]");
    if (!body) return;
    var admin = !!state.token && !state.tokenBad && state.admin === true;
    var rows = machineRows(state.machines, admin, L());
    var failed = machineList().filter(function (m) { return machineChecks(m).some(function (c) { return c && c.state === "failed"; }); }).length;
    var summaries = machineSummaries();
    // 표 문서가 아직 없으면 요약으로 센다 — 접힌 한 줄이 문서가 올 때 바뀌지 않게
    var count = rows.length || summaries.length;
    // 같은 컴퓨터(host_key)의 줄은 붙여 그리고 머리 글도 컴퓨터를 센다(M15 §4.7). 요약에는 host_key 가 없어
    // 문서가 오기 전(또는 못 받았을 때)에는 컴퓨터 수를 모른다 — grouped 가 null 이고 머리 글은 옛 「N machines」
    var grouped = rows.length ? groupMachineRows(rows, machineList()) : null;
    if (grouped) rows = grouped.rows;
    if (!state.machines && summaries.length) {
      failed = summaries.filter(function (m) {
        return (m && Array.isArray(m.problems) ? m.problems : []).some(function (p) { return p && p.code === "check_failed"; });
      }).length;
    }
    var digest = $("[data-machines-digest]");
    if (digest) {
      digest.textContent = machinesDigest(grouped, count, failed, L());
      digest.className = "n" + (failed ? " warn" : "");
    }
    if (!rows.length) { body.innerHTML = ""; return; }
    // 칸 폭은 머리줄이 정한다(`table-layout: fixed`) — 끊김 없는 80자 이름 하나가 다른 칸을 4글자
    // 폭으로 눌러 세로로 흐르게 하지 않는다. 이름 · 호스트는 한 줄 말줄임, 지문 · 점검은 두 · 세 줄에서
    // 자른다. 잘린 칸은 전문을 title 에 둔다. 다시 점검 칸은 버튼이 하나라도 있을 때만 그린다.
    var act = rows.some(function (r) { return r.recheck; });
    var h = '<div class="mwrap"><table class="mtab' + (act ? " act" : "") + '"><thead><tr><th class="mname">' + esc(tr("machines.col_machine")) + '</th><th class="mhost">' + esc(tr("machines.col_host"))
      + '</th><th class="mfp">' + esc(tr("machines.col_fingerprint")) + '</th><th class="mpre">' + esc(tr("machines.col_presets")) + '</th><th class="mchk">' + esc(tr("machines.col_checks"))
      + "</th>" + (act ? '<th class="mact"></th>' : "") + "</tr></thead><tbody>";
    rows.forEach(function (r) {
      var m = findMachine(r.id);
      var red = machineChecks(m).some(function (c) { return c && c.state === "failed"; });
      h += '<tr data-machine="' + esc(r.id) + '"' + (r.alive === false ? ' class="down"' : "") + ">"
        + '<td class="mname"><div class="mcell"><span class="mono mn" data-cut="mn" title="' + esc(r.name) + '">' + midHtml(r.name) + "</span>" + (r.alive === false ? '<span class="mdown">' + esc(tr("machines.down")) + "</span>" : "") + (r.noJobs ? '<span class="mrole">' + esc(tr("machines.no_lanes")) + "</span>" : "") + (r.sameComputer ? '<span class="msame">' + esc(tr("machines.same_computer")) + "</span>" : "")
        + (r.name !== r.id ? '<span class="sub mono mid" data-cut="mid" title="' + esc(r.id) + '">' + midHtml(r.id) + "</span>" : "") + "</div></td>"
        + '<td class="mhost mono" title="' + esc(r.host) + '"><span class="mhv" data-cut="mhost" title="' + esc(r.host) + '">' + midHtml(r.host) + "</span></td>"
        + '<td class="mfp mono"><div class="clamp" data-cut="mfp" title="' + esc(r.fingerprint) + '">' + fingerprintHtml(r) + "</div></td>"
        + '<td class="mpre">' + esc(r.presets) + "</td>"
        + '<td class="mchk' + (red ? " bad" : "") + '">' + machineCheckHtml(r) + "</td>"
        + (act ? '<td class="mact">' + (r.recheck ? '<button type="button" class="btn recheck" data-recheck="' + esc(r.id) + '">' + esc(tr("machines.recheck")) + "</button>" : "") + "</td>" : "") + "</tr>";
      // M7 PR5 — 머신 줄 아래: 프리셋마다 시운전 진행과 마지막 차이(없으면 줄이 없다)
      var trials = machineTrialLines(m, L());
      if (trials.length) {
        h += '<tr class="mtrial-row" data-machine-trial="' + esc(r.id) + '"><td class="mtrial" colspan="' + (act ? 6 : 5) + '"><ul class="mtrial-list">'
          + trials.map(function (t) { return '<li data-trial-preset="' + esc(t.preset) + '"><b class="mono">' + esc(t.preset) + "</b> " + esc(t.text) + "</li>"; }).join("") + "</ul></td></tr>";
      }
    });
    // M7 PR5 — 「어디로 보내나」 블록. 옛 서버(`/api/routing` 없음)면 블록이 없다
    body.innerHTML = h + "</tbody></table></div>" + routingBlockHtml(routingBlockModel(state.routing, L(), { tz: tz(), admin: admin, presets: state.status && state.status.presets, machines: machineList() }), L());
  }
  /** 지문 칸 — 프로브마다 `<이름> <값>` 과 태그(있으면 제목에 까닭이나 두 값이 있다). 태그가 없으면 글 그대로다. */
  function fingerprintHtml(r) {
    var parts = Array.isArray(r.fingerprintParts) ? r.fingerprintParts : [];
    if (!parts.some(function (x) { return x.tag; })) return esc(r.fingerprint);
    return parts.map(function (x) {
      return esc(x.name + " " + x.short) + (x.tag
        ? ' <span class="ptag ' + esc(x.tag.kind) + '" data-match="' + esc(x.tag.kind) + '" title="' + esc(x.tag.title) + '">' + esc(x.tag.text) + "</span>"
        : "");
    }).join(" · ");
  }
  /**
   * 점검 칸(Codex 가독성 검토 9번) — 첫 줄은 결론 · 대상 · 잡 번호(`실패 · sim-check · #3620`, 한 줄
   * 말줄임은 점검 이름만), 잡 번호는 그 잡의 로그를 여는 버튼. 나머지 점검은 그 아래 두 줄에서
   * 자른다 — 칸 전체는 오늘처럼 세 줄 자리다. 칸 전체의 전문은 진단 줄의 title 에 남는다.
   */
  function machineCheckHtml(r) {
    var hd = r.checkHead;
    if (!hd) return '<div class="clamp" data-cut="mchk" title="' + esc(r.checks) + '">' + esc(r.checks) + "</div>";
    var sep = '<span class="mck-sep"> · </span>';
    var h = '<div class="mck-h ' + esc(hd.cls) + '" title="' + esc(hd.text) + '"><b class="mck-w">' + esc(hd.word) + "</b>" + sep
      + '<span class="mck-p">' + esc(hd.preset) + "</span>"
      + (hd.jobId !== null ? sep + '<button type="button" class="mck-j" data-log="' + hd.jobId + '" aria-label="' + esc(tr("machine.check_log", { id: hd.jobId })) + '">#' + hd.jobId + "</button>" : "")
      + "</div>";
    if (r.checkRest) h += '<div class="clamp" data-cut="mchk" title="' + esc(r.checks) + '">' + esc(r.checkRest) + "</div>";
    return h;
  }
  /** 다시 점검(admin) — `POST /machines/{id}/recheck`. 응답의 잡들을 알리고 다시 읽는다. */
  function recheckMachine(id, btn) {
    if (!state.admin) return;  // 버튼은 admin 일 때만 그려진다 — 여기는 지운 토큰과 경주하는 자리
    if (btn) btn.disabled = true;
    var sentTok = state.token;
    api("/machines/" + encodeURIComponent(id) + "/recheck", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }).then(function (r) {
      return r.json().catch(function () { return null; }).then(function (body) { return { ok: r.ok, status: r.status, body: body }; });
    }).then(function (res) {
      if (!res.ok) {
        toast(tr("machines.recheck_failed", { detail: (res.body && res.body.error) || res.status }));
        if ((res.status === 401 || res.status === 403) && state.token === sentTok) tokenRejected();
        return;
      }
      var jobs = res.body && Array.isArray(res.body.jobs) ? res.body.jobs : [];
      var m = findMachine(id);
      // 서버가 못 세운 점검(ref 를 못 풀었다 등)은 job_id 가 없다 — 「넣었습니다」로 부르지 않는다
      var missed = jobs.filter(function (j) { return !isNum(j.job_id); });
      if (!jobs.length) toast(tr("machines.recheck_none", { name: (m && (m.display_name || m.id)) || id }));
      else if (missed.length) toast(tr("machines.recheck_failed", { detail: missed.map(function (j) { return (j.preset || DASH) + " (" + (j.error_code || "not_submitted") + ")"; }).join(", ") }));
      else toast(tr("machines.recheck_sent", { names: jobs.map(function (j) { return "#" + j.job_id + " " + (j.preset || DASH); }).join(", ") }));
      state.machinesKey = null;
      fetchMachines(); scheduleRefetch();
    }).catch(function () { toast(tr("machines.recheck_failed", { detail: tr("version.edit.save.network") })); })
      .then(function () { if (btn && document.contains(btn)) btn.disabled = false; });
  }
  /**
   * M7 PR7 — 저장소 스위치(`POST /api/repos/<이름>/share`, 관리자). 눌린 값의 반대를 보내고, 서버가 받으면 그 값으로
   * 줄을 다시 그린다. 버튼은 관리자일 때만 그려지므로 여기는 지운 토큰과 경주하는 자리다.
   */
  function toggleRepoShare(name, btn) {
    if (!state.admin || !state.routing || !Array.isArray(state.routing.repos)) return;
    var cur = state.routing.repos.filter(function (r) { return r && r.name === name; })[0];
    if (!cur) return;
    if (btn) btn.disabled = true;
    var sentTok = state.token, want = cur.share !== true;
    api("/api/repos/" + encodeURIComponent(name) + "/share", { method: "POST", headers: { "Content-Type": "application/json" }, body: JSON.stringify({ on: want }) }).then(function (r) {
      return r.json().catch(function () { return null; }).then(function (body) { return { ok: r.ok, status: r.status, body: body }; });
    }).then(function (res) {
      if (!res.ok) {
        toast(tr("routing.share_failed", { detail: (res.body && res.body.error) || res.status }));
        if ((res.status === 401 || res.status === 403) && state.token === sentTok) tokenRejected();
        return;
      }
      if (state.token === sentTok && state.routing && Array.isArray(state.routing.repos)) {
        state.routing.repos.forEach(function (r) { if (r && r.name === name) r.share = want; });
        withFocus(renderMachines);
      }
      state.machinesKey = null;
      fetchMachines(); scheduleRefetch();
    }).catch(function () { toast(tr("routing.share_failed", { detail: tr("version.edit.save.network") })); })
      .then(function () { if (btn && document.contains(btn)) btn.disabled = false; });
  }
  /** 보관함에서 지우기(M5p 결정 146) — `DELETE /shelf/N` 에 Bearer. 버튼은 토큰이 있을 때만 그려진다. */
  function deleteShelfItem(id, btn) {
    if (!state.token || !isNum(id)) return;
    if (typeof confirm === "function" && !confirm(tr("shelf.delete.confirm", { id: id }))) return;
    if (btn) btn.disabled = true;
    var sent = state.token;   // 보낸 때의 토큰 — 늦은 401 이 다른 탭이 방금 넣은 토큰을 지우지 못한다(M12 PR3)
    api("/shelf/" + id, { method: "DELETE" }).then(function (r) {
      var o = shelfDeleteOutcome(r.status, id, L());
      if (o.text) toast(o.text);
      if (r.status === 401 && state.token === sent) tokenRejected();
      if (o.reload) scheduleRefetch();
    }).catch(function () { toast(tr("shelf.delete.failed", { status: "—" })); })
      .then(function () { if (btn && document.contains(btn)) btn.disabled = false; });
  }
  function wireMachines() {
    var det = $("#machines");
    if (!det) return;
    // 펼칠 때 한 번 새로 받는다 — 접힌 동안 요약이 안 바뀌어도 점검 상태는 바뀌었을 수 있다
    det.addEventListener("toggle", function () { if (det.open && !state.machinesMissing) fetchMachines(); });
  }

  /** GPU 표본이 없는 이유(결정 37). 코드가 있으면 그 언어로, 없으면 서버가 준 문구. */
  function gpuNote(h) {
    var code = h && h.gpu_note_code;
    if (code && I18N.has("gpu." + code)) return tr("gpu." + code);
    return (h && h.gpu_note) || DASH;
  }

  function hostCardHtml(h, title) {
    var age = secondsSince(h.sampled_at, now());
    var stale = h.stale || (isNum(age) && isNum(h.interval_seconds) && age > 3 * h.interval_seconds);
    var cpu = h.cpu || {}, mem = h.memory || {}, gpu = h.gpu;
    var memPct = isNum(mem.used_bytes) && isNum(mem.total_bytes) && mem.total_bytes > 0 ? mem.used_bytes / mem.total_bytes * 100 : null;
    var compPct = isNum(mem.compressed_bytes) && isNum(mem.total_bytes) && mem.total_bytes > 0 ? mem.compressed_bytes / mem.total_bytes * 100 : 0;
    var meter = function (metric, label, right, pct, pct2, warn, spark) {
      var known = isNum(pct);
      return '<div class="meter' + (warn ? " warn" : "") + (stale ? " stale" : "") + '" data-metric="' + metric + '"><div class="lab" data-cut="lab" title="' + esc(right ? label + " · " + right : label) + '"><span>' + esc(label) + "</span><span>" + esc(right) + "</span></div>" +
        '<meter min="0" max="100" value="' + (known ? Math.round(pct) : 0) + '" aria-label="' + esc(label) + '"></meter>' +
        '<div class="bar"><i style="width:' + (known ? Math.max(0, Math.min(100, pct - (pct2 || 0))) : 0) + '%"></i>' + (pct2 ? '<i class="b" style="width:' + Math.min(100, pct2) + '%"></i>' : "") + "</div>" +
        (spark ? '<div class="spark">' + spark + "<span>" + esc(tr("host.window")) + "</span></div>" : "") + "</div>";
    };
    var name = title || h.name || DASH;
    var facts = hostFacts(state.status, h, L());
    // 이름 · 나이 줄은 **한 줄**이다(말줄임 · 전문은 title) — 처리 대기 숫자의 자릿수가 5초마다 바뀌어도
    // 줄 수가 그대로여야 그 아래 카드가 뛰지 않는다
    var html = '<div class="hostcard' + (h.disk ? " m4" : "") + (stale ? " dim" : "") + '"><div class="hn"><span class="hname" data-cut="hname" title="' + esc(name) + '">' + midHtml(name) + '</span><span class="age" data-cut="age" title="' + esc(facts) + '">' + (stale ? '<span class="stale-badge">' + esc(tr("host.stale", { dur: fmtDuration(age) })) + "</span> · " : '<span data-tick="age" data-from="' + esc(h.sampled_at || "") + '">' + esc(tr("host.sampled", { age: fmtAgo(age, L()) })) + "</span> · ") + esc(facts) + "</span></div>";
    // 미터는 자기 격자(`.meters`)에 산다 — 이름 줄 · 프로세스 줄이 카드 격자의 `1 / -1` 을 쓰면
    // `auto-fit` 의 빈 칸이 접히지 않아 1240px 에서도 미터가 150px 로 눌렸다(빈 칸 셋이 남는다)
    var sub = "";
    html += '<div class="meters">';
    html += meter("cpu", tr("host.cpu", { pct: fmtPct(cpu.busy) }), isNum(cpu.user) && isNum(cpu.sys) ? tr("host.cpu_detail", { user: Math.round(cpu.user), sys: Math.round(cpu.sys) }) : (stale ? tr("host.last_known") : DASH), cpu.busy, isNum(cpu.sys) ? cpu.sys : 0, isNum(cpu.busy) && cpu.busy >= 85, sparkline(h.history, "cpu_busy"));
    html += meter("mem", tr("host.memory", { used: fmtMemory(mem.used_bytes), total: fmtMemory(mem.total_bytes) }), (isNum(memPct) ? fmtPct(memPct) : DASH) + (isNum(mem.compressed_bytes) ? " · " + tr("host.compressed", { size: fmtMemory(mem.compressed_bytes) }) : ""), memPct, compPct, isNum(memPct) && memPct >= 85, sparkline(h.history, "mem_used_bytes"));
    var disk = h.disk || null;
    if (disk) {
      var diskPct = isNum(disk.used_bytes) && isNum(disk.total_bytes) && disk.total_bytes > 0 ? disk.used_bytes / disk.total_bytes * 100 : null;
      var lowFree = isNum(disk.free_bytes) && disk.free_bytes < DISK_LOW_FREE;
      // 남은 양은 오른쪽에 글자로 — 막대만으로는 「얼마 남았나」를 못 읽는다. 경로는 그리지 않는다.
      var right = (isNum(diskPct) ? fmtPct(diskPct) : DASH) + (isNum(disk.free_bytes) ? " · " + tr("host.disk_free", { free: fmtDisk(disk.free_bytes) }) : "");
      html += meter("disk", tr("host.disk", { used: fmtDisk(disk.used_bytes), total: fmtDisk(disk.total_bytes) }), right, diskPct, 0, lowFree || (isNum(diskPct) && diskPct >= 85), "");
      // 데이터 디렉터리가 쥔 부피는 서버의 사실이라 **서버 자신의 카드에만** 그린다 — 로컬 표본은
      // `source: "local"`, 원격 워커의 표본은 `source: "worker"` 다.
      var js = h.source === "local" ? jobStorageLine((state.status && state.status.server || {}).job_storage, state.status && state.status.generated_at, L()) : null;
      if (js) sub = '<div class="substat' + (js.warn ? " warn" : "") + '" data-cut="substat" title="' + esc(js.text) + '">' + esc(js.text) + "</div>";
    }
    if (gpu) html += meter("gpu", tr("host.gpu", { pct: fmtPct(gpu.util_pct) }), isNum(gpu.mem_used_bytes) ? tr("host.gpu_used", { size: fmtMemory(gpu.mem_used_bytes) }) : DASH, gpu.util_pct, 0, isNum(gpu.util_pct) && gpu.util_pct >= 85, sparkline(h.history, "gpu_util_pct"));
    else html += '<div class="meter" data-metric="gpu"><div class="lab" data-cut="lab" title="' + esc(tr("host.gpu_none", { note: gpuNote(h) })) + '"><span>' + esc(tr("host.gpu_none", { note: gpuNote(h) })) + "</span><span></span></div></div>";
    html += "</div>" + sub;
    // 프로세스 줄도 한 줄 — 이름이 표본마다 바뀌므로(200자짜리 경로도 온다) 접히면 카드가 뛴다.
    // 이름마다 말줄임하고 전문은 그 이름의 title 에, 줄 전체는 줄의 title 에.
    if (Array.isArray(h.top) && h.top.length) {
      var procs = h.top.map(function (t) { return { comm: t.comm || DASH, rest: fmtPct(t.cpu) + " " + fmtMb(t.rss_mb) }; });
      html += '<div class="top" data-cut="top" title="' + esc(procs.map(function (t) { return t.comm + " " + t.rest; }).join("\n")) + '">' + esc(tr("host.top"))
        + procs.map(function (t) { return '<b title="' + esc(t.comm) + '">' + esc(t.comm) + "</b> " + esc(t.rest); }).join(" · ") + "</div>";
    }
    return html + "</div>";
  }

  /** 홀드 잡의 칩(M5t-b §4.8) — 전문은 title 로. 홀드가 없으면 빈 글. */
  function holdChipHtml(id) {
    var c = holdChip(state.status, id, L());
    return c ? ' <span class="chip hold" data-hold-chip="' + id + '" data-cut="chip" title="' + esc(c.title) + '">' + esc(c.text) + "</span>" : "";
  }

  /** 재사용 잡 행의 배지와 「다시 돌리기」 — 재사용 잡이 아니면 빈 글(M11 §4.4). */
  function reusedBitsHtml(job) {
    var bits = reusedFromHtml(job, L()) + runAgainButtonHtml(job, runAgainCtx(job.id), L());
    return bits ? '<span class="reused-bits">' + bits + "</span>" : "";
  }
  function runAgainCtx(id) { return { me: state.me, admin: state.admin, busy: !!state.runAgainBusy[id], gone: !!state.runAgainGone[id] }; }

  // ── 렌더: 최근 (항목 14 · 15 · 32) ──
  function renderRecent() {
    var p = pool0(state.status);
    var body = $("[data-recent-body]");
    var head = $("[data-recent-header]");
    if (!p) { body.innerHTML = '<div class="empty">' + esc(tr("recent.none")) + "</div>"; head.textContent = ""; renderEstimates(p); return; }
    // 모든 풀의 완료 잡을 모은 뒤에 「없음」을 판단한다 — 기본 풀이 비어도 다른 풀의 완료 잡은 보여야 한다
    var all = recentOf(state.status);
    if (all === undefined) {
      var bad = poolsOf(state.status).filter(function (pl) { return !Array.isArray(pl.recent); })[0] || p;
      body.innerHTML = '<div class="banner bad" role="alert" data-error="recent">' + esc(tr("recent.unavailable", { error: errorText(bad.recent_error, bad.recent_error_code) })) + "</div>"; head.textContent = ""; renderEstimates(p); return;
    }
    if (!all.length) { body.innerHTML = '<div class="empty">' + esc(tr("recent.none")) + "</div>"; head.textContent = ""; renderEstimates(p); return; }
    var shown = state.showAllRecent ? all : all.slice(0, 5);
    head.textContent = tr("recent.count", { shown: shown.length, total: all.length });
    var html = '<div class="recent">';
    shown.forEach(function (job) {
      var l = recentLine(job, tz(), now(), L());
      var open = !!state.expandedRecent[job.id];
      var failedish = job.state === "failed" || job.state === "timed_out" || job.state === "exhausted";
      // 결과마다 왼쪽 3px 레인 — 큐 표와 같은 채널이다(성공 · 실패 · 취소 · 결과를 잃음)
      html += '<div class="rrow' + (l.cls ? " " + esc(l.cls) : "") + (failedish ? " clickable" : "") + (state.hl === job.id ? " hl" : "") + '" data-job="' + job.id + '"' + (failedish ? ' data-rtoggle="' + job.id + '" role="button" tabindex="0" aria-expanded="' + (open ? "true" : "false") + '"' : "") + ">" +
        '<span class="id">#' + job.id + "</span>" +
        '<span class="pill ' + esc(l.cls) + '"><span class="g" aria-hidden="true">' + esc(l.glyph) + "</span> " + esc(l.pill) + "</span>" +
        '<span class="k">' + keyWithLinkHtml(job.key || DASH, job.link, "kn") + (job._pool ? ' <span class="chip" data-cut="chip" title="' + esc(tr("pool.name", { name: job._pool })) + '">' + esc(tr("pool.name", { name: job._pool })) + "</span>" : "") + holdChipHtml(job.id) + trialTagHtml(job, L(), true) + "</span>" +
        '<span class="s rq" data-cut="rq" title="' + esc((job.requester || {}).label || DASH) + '">' + esc(truncate((job.requester || {}).label || DASH, 40)) + "</span>" +
        '<span class="d">' + esc(l.duration) + "</span>" +
        '<span class="t">' + esc(l.when) + "</span>" +
        // 요약은 두 줄로 못 박고(전문은 title), 재실행 명령은 그 아래 한 줄이다(말줄임 · 전문은 title)
        '<span class="s sm">' + (l.summary ? '<span class="smt" data-cut="smt" title="' + esc(l.summary) + '"><b>' + supersededHtml(l.summary.split(" · ")[0], l.supersededBy) + "</b>" + esc(l.summary.indexOf(" · ") > 0 ? l.summary.slice(l.summary.indexOf(" · ")) : "") + "</span>" : "") +
        reusedBitsHtml(job) +
        (l.rerun ? '<button type="button" class="rerun" data-copy="' + esc(l.rerun) + '" title="' + esc(tr("row.copy") + " · " + l.rerun) + '">⧉ ' + esc(l.rerun) + "</button>" : "") + "</span>";
      if (state.runAgainGone[job.id]) html += runAgainGoneHtml(job, L());
      var art = artifactsLine(job, L(), now());
      if (art) html += '<div class="art ' + esc(art.cls) + '">' + esc(art.text) +
        (art.command ? ' <button type="button" class="rerun" data-copy="' + esc(art.command) + '" title="' + esc(tr("art.copy")) + '">⧉ ' + esc(art.command) + "</button>" : "") + "</div>";
      // 보관함 줄(M5p) — 링크는 경로만, 지우기는 토큰이 있을 때(admin 이 아니면 서버의 403 을 알린다)
      var shl = shelfLine(job, L());
      if (shl) html += '<div class="shelf ' + esc(shl.cls) + '" data-shelf="' + job.id + '">'
        + (shl.href ? '<a class="shelf-link" href="' + esc(shl.href) + '" target="_blank" rel="noopener">' + esc(shl.text) + "</a>" : esc(shl.text))
        + (shelfDeletable(job, { token: state.token, tokenBad: state.tokenBad }) ? ' <button type="button" class="rerun" data-shelf-delete="' + job.id + '">' + esc(tr("shelf.delete")) + "</button>" : "")
        + "</div>";
      if (open) {
        var extra = state.recentFailures[job.id];
        var full = extra && extra.failures ? Object.assign({}, job, extra) : job;
        html += recentDetailHtml(job.id, recentDetailModel(full, tz(), L()));
      }
      html += "</div>";
    });
    html += "</div>";
    if (all.length > 5) {
      html += '<button type="button" class="more" data-more-recent>'
        + esc(state.showAllRecent ? tr("recent.show_fewer") : tr("recent.show_more", { n: all.length - 5 }))
        + " " + icon(state.showAllRecent ? "chevronUp" : "chevronDown") + "</button>";
    }
    body.innerHTML = html;  // 원격 풀의 host 는 Host 절 카드로(M5b-4) — 여기엔 풀 헤더를 두지 않는다
    fitRecentDetails(body);
    renderEstimates(p);
  }
  /**
   * 펼친 최근 실패의 상세(Codex 가독성 검토 3번). 칸마다 따로 — 전이, 단계(한 줄), 이름별 실패
   * (이름마다 한 줄 · 말줄임 · 전문은 title, 여덟 개 + 「+N」), 서버 요약(네 줄 + 「전체 보기」),
   * 「로그 열기」. 요약을 보일지 · 「전체 보기」가 필요한지는 그린 뒤에 잰다(`fitRecentDetails`).
   */
  function recentDetailHtml(id, m) {
    var h = '<div class="rdetail">';
    if (m.transitions) h += '<div class="rd-tr">' + esc(m.transitions) + "</div>";
    if (m.step) h += '<div class="rd-step" title="' + esc(m.step) + '">' + esc(m.step) + "</div>";
    if (m.failures.length) {
      h += '<div class="rd-fh">' + esc(m.failuresTitle) + '</div><ul class="rd-fail">'
        + m.failures.map(function (f) {
          return '<li title="' + esc(f.title) + '"><span class="fn">' + esc(f.name) + "</span>"
            + (f.verdict ? '<span class="fv">— ' + esc(f.verdict) + "</span>" : "") + "</li>";
        }).join("") + "</ul>";
    }
    if (m.more) h += '<div class="rd-more">' + esc(m.more) + "</div>";
    if (m.unnamed) h += '<div class="rd-un">' + esc(m.unnamed) + "</div>";
    var wide = !!state.recentFull[id];
    if (m.summary) h += '<div class="rd-sum"><div class="rd-sumt' + (wide ? " full" : "") + '" title="' + esc(m.summary) + '">' + esc(m.summary) + "</div></div>";
    h += '<div class="rd-act">'
      + (m.summary ? '<button type="button" class="rd-btn" data-rfull="' + id + '" aria-expanded="' + (wide ? "true" : "false") + '">' + esc(tr(wide ? "recent.less" : "recent.full")) + "</button>" : "")
      + '<button type="button" class="rd-btn" data-log="' + id + '">' + esc(tr("recent.open_log")) + "</button></div>";
    return h + "</div>";
  }
  /**
   * 그린 뒤에 재는 두 가지. (1) 접힌 행의 요약 칸(`.smt`, 두 줄)에서 결과 문장이 다 보였으면
   * 상세에 다시 쓰지 않는다 — 같은 문장을 두 번 읽힌다. 잘렸을 때만 상세가 그 전문의 자리다.
   * (2) 상세의 요약이 네 줄 안에 들어가면 「전체 보기」를 감춘다(펼쳐 놓은 것은 「접기」가 남는다).
   * innerHTML 을 바꾼 같은 프레임 안에서 끝나므로 화면에는 중간 모습이 안 그려진다.
   */
  function fitRecentDetails(root) {
    $$(".rrow .rdetail", root).forEach(function (d) {
      var row = d.parentElement;
      var sum = $(".rd-sum", d), text = $(".rd-sumt", d), btn = $("[data-rfull]", d);
      if (!sum || !text) return;
      var smt = $(".sm .smt", row);
      var cut = !!smt && smt.scrollHeight > smt.clientHeight + 1;
      if (!cut) { sum.hidden = true; if (btn) btn.hidden = true; return; }
      if (btn && !text.classList.contains("full") && text.scrollHeight <= text.clientHeight + 1) btn.hidden = true;
    });
  }
  function renderEstimates(p) {
    var sum = $("[data-est-summary]"), body = $("[data-est-body]"), det = $("#estimates");
    if (!p || p.medians === null || p.medians === undefined) {
      sum.textContent = tr("est.unavailable", { error: tr("est.medians_unavailable") });
      body.innerHTML = '<span class="bad">' + esc(p && p.medians_error ? errorText(p.medians_error, p.medians_error_code) : tr("est.medians_unavailable")) + "</span>";
      return;
    }
    var keys = Object.keys(p.medians);
    var presets = {};
    (state.status.presets || []).forEach(function (x) { presets[x.name] = x; });
    if (!keys.length) {
      sum.textContent = tr("est.no_samples");
      det.open = true;
      body.innerHTML = (state.status.presets || []).map(function (x) {
        var src = isNum(x.expected_seconds) ? tr("est.preset", { dur: fmtDuration(x.expected_seconds) }) : tr("est.default");
        return "<span><b>" + esc(x.name) + "</b> " + esc(src) + " · " + esc(tr("conf.low")) + "</span>";
      }).join("") || "<span>" + esc(tr("est.no_presets")) + "</span>";
      return;
    }
    sum.textContent = tr("est.keys", { n: keys.length });
    body.innerHTML = keys.map(function (k) {
      var m = p.medians[k] || {};
      var n = isNum(m.sample_count) ? m.sample_count : 0;
      var conf = tr("conf." + (n >= 5 ? "high" : n >= 2 ? "med" : "low"));
      var main = n >= 2 ? fmtDuration(m.seconds) : tr("est.to_preset", { n: n });
      var tail = tr("est.row", { wait: isNum(m.wait_seconds) ? fmtDuration(m.wait_seconds) : DASH, n: n, conf: conf });
      return "<span><b>" + esc(k) + "</b> " + esc(main) + " · " + esc(tail) + "</span>";
    }).join("");
    body.title = tr("est.how");
  }

  // ── 1초 틱 ──
  function tickTexts() {
    var n = now();
    $$("[data-tick]").forEach(function (el) {
      var kind = el.getAttribute("data-tick"), from = parseIso(el.getAttribute("data-from"));
      if (from == null) return;
      var s = (n - from) / 1000;
      if (kind === "elapsed") el.textContent = fmtDuration(s);
      else if (kind === "progress") tickProgress(el, s);
      // 1초마다 다시 쓰는 자리 — 렌더 시점이 아니라 **지금** 언어를 읽는다
      else if (kind === "waiting") el.textContent = tr("elapsed.waiting", { dur: fmtDuration(s) });
      else if (kind === "age") el.textContent = tr("host.sampled", { age: fmtAgo(s, L()) });
      else if (kind === "pressure") el.textContent = hostLabText(fmtAgo(s, L()), el.getAttribute("data-owner"), L());   // mutcheck: here-host-label-tick-drops-owner
      else if (kind === "updated") el.textContent = tr("store.updated", { age: fmtAgo(s, L()) });
      else if (kind === "saved") { el.textContent = tr("version.edit.save.saved", { age: fmtCoarse(s) }); el.title = el.textContent; }
    });
    renderHeaderConn();
  }

  /**
   * 시간 눈금 막대를 1초마다 민다 — 서버가 준 숫자만 그리면 폴링 간격마다 툭툭 튄다.
   * 경계·상한은 `overallProgress` 와 **같은 규칙**이다(99% 상한, `>=` 면 초과). 추정을 넘기는
   * 순간 그 자리에서 「예상 시간 초과」로 바꾼다(다음 조회가 서버 값으로 덮는다).
   * 갱신이 멈춘 동안(사람이 정지 · 연결 끊김)에는 예측도 멈춘다 — 안 받고 있는 데이터로 새 숫자를
   * 만들어 내면 「마지막으로 안 상태」가 아니라 지어낸 상태가 된다(Codex 리뷰 9).
   */
  function tickProgress(wrap, seconds) {
    if (state.conn.mode === "paused" || state.conn.mode === "lost") return;
    var expected = parseFloat(wrap.getAttribute("data-expected"));
    var bar = wrap.querySelector(".pbar"), fill = bar && bar.querySelector("i"), lab = wrap.querySelector(".plab");
    if (!isNum(expected) || expected <= 0 || !bar || !fill || !lab) return;
    var over = seconds >= expected;
    // 「조용함」은 1초 틱이 지울 사실이 아니다 — 지금 그려진 형편에서 읽어 그대로 들고 간다.
    var quiet = bar.getAttribute("data-cond") === "quiet";
    var pct = over ? null : timePct(seconds, expected);
    // 첫 렌더와 같은 갈래다: 화면 글자는 눈금과 근거만, 형편은 막대와 `aria-valuetext`·`title` 이.
    var head = over ? null : tr(timeKey(wrap.getAttribute("data-source")), { percent: pct });
    var spoken = over ? tr("pbar.over") : head + (quiet ? " · " + tr("pbar.quiet") : "");
    fill.style.width = (over ? 100 : pct) + "%";
    bar.setAttribute("data-basis", over ? "none" : "time");
    bar.setAttribute("data-cond", over ? "over" : (quiet ? "quiet" : "normal"));
    bar.setAttribute("aria-valuetext", spoken);
    if (over) bar.removeAttribute("aria-valuenow"); else bar.setAttribute("aria-valuenow", String(pct));
    lab.textContent = head || tr("pbar.none");
    lab.title = spoken;
  }

  // innerHTML 교체 전후로 포커스를 지킨다(Codex M2 리뷰 2): 같은 data 속성·id 를 가진 요소로 되돌린다
  function focusKey(el) {
    if (!el || el === document.body) return null;
    if (el.id) return "#" + el.id;
    var attrs = ["data-goto", "data-toggle", "data-log", "data-cancel", "data-rtoggle", "data-copy", "data-inputs", "data-src", "data-more-queue", "data-more-recent", "data-place-more", "data-rfull",
      "data-nearby-search", "data-nearby-connect", "data-nearby-hide", "data-nearby-unhide", "data-nearby-window-cancel",
      "data-device-remove", "data-other-computers", "data-board-goto", "data-board-toggle", "data-run-again"];
    for (var i = 0; i < attrs.length; i++) if (el.hasAttribute(attrs[i])) return "[" + attrs[i] + '="' + el.getAttribute(attrs[i]).replace(/"/g, '\\"') + '"]';
    return null;
  }
  function withFocus(fn) {
    var was = document.activeElement;
    var key = focusKey(was);
    // 잘린 글(`data-cut`)은 id 도 손잡이 속성도 없다 — 가장 가까운 행 안의 몇 번째로 찾는다(Codex 1번)
    var cutRef = !key && was && was.hasAttribute && was.hasAttribute("data-cut") ? cutFocusRef(was) : null;
    // 글을 치던 칸이면 커서 자리도 지킨다 — 버전 페이지는 5초마다 다시 그려지는데 그때마다
    // 커서가 끝으로 튀면 문안을 고칠 수가 없다(워크플랜 §3.2 W3).
    var sel = null;
    try { if (key && was && typeof was.selectionStart === "number") sel = [was.selectionStart, was.selectionEnd]; } catch (e0) { sel = null; }
    fn();
    if (cutRef) {
      var ce = $$(cutRef.sel)[cutRef.idx];
      if (ce && ce !== document.activeElement && ce.getAttribute("tabindex") === "0") { try { ce.focus({ preventScroll: true }); } catch (e4) { ce.focus(); } }
      return;
    }
    if (!key) return;
    var el = null;
    try { el = $(key); } catch (e) { el = null; }
    if (!el) return;
    if (el !== document.activeElement) { try { el.focus({ preventScroll: true }); } catch (e2) { el.focus(); } }
    if (sel) { try { el.setSelectionRange(sel[0], sel[1]); } catch (e3) { /* 선택을 못 받는 칸 */ } }
  }
  function render() {
    if (!state.status) { renderHeaderConn(); return; }
    if (state.bootGate) return;   // 첫 `/api/here` 답(또는 시한)이 오기 전에는 그리지 않는다 — 「모름」이 먼저 보였다 바뀌지 않게(M12 §4.1.2)
    withFocus(function () { renderHeader(); renderHere(); renderLeave(); renderSummary(); renderBoard(); renderQueue(); renderHost(); renderMachines(); renderRecent(); markCut(document); });
    renderNav();  // 보관함 링크는 상태의 `shelf_storage` 를 따른다(M5p)
    renderCoordinatorBanner();   // M9 — 메인을 옮기는 중이면 띠(§4.7 4)
  }

  // ── 상호작용 ──
  function gotoJob(id) {
    state.hl = id;
    // 「그 잡을 보러 간다」는 뜻이다 — 도는 행이면 펴서 보여 준다(목업 4절 딥링크 규칙)
    var q = findRow(id);
    if (q && (q.state === "running" || q.state === "cancelling") && !state.expanded[id]) {
      state.expanded[id] = true; saveExpanded();
    }
    var row = $('tr[data-job="' + id + '"]') || $('.rrow[data-job="' + id + '"]') || $('[data-scheduled="' + id + '"]');
    if (row) {
      renderQueue(); renderRecent();
      var el = $('[data-job="' + id + '"]') || $('[data-scheduled="' + id + '"]');
      if (el) el.scrollIntoView({ behavior: "smooth", block: "center" });
      setTimeout(function () { if (state.hl === id) { state.hl = null; renderQueue(); renderRecent(); } }, 2500);
      return;
    }
    api("/jobs/" + id).then(function (r) { return r.ok ? r.json() : null; }).then(function (job) {
      if (!job) toast(tr("toast.not_found", { id: id }));
      else toast(job.finished_at
        ? tr("toast.finished", { id: id, state: stateWord(job.state, L()), clock: fmtClock(job.finished_at, tz(), now()) })
        : "#" + id + " " + stateWord(job.state, L()));
    }).catch(function () { toast(tr("toast.lookup_failed", { id: id })); });
  }
  /* 펼친 최근 행의 이름별 이력. `/api/status` 에는 없고(결정 67) 이 잡의 문서에만 있다 —
     펼칠 때 한 번만 받고 캐시한다. 실패하면 **아무것도 안 그린다**(없는 것과 못 받은 것을
     같게 보이지 않으려면 빈 배열을 지어내지 않는 쪽이 맞다). */
  function loadRecentFailures(id) {
    if (state.recentFailures[id] !== undefined) return;
    state.recentFailures[id] = null;  // 재요청 방지
    api("/jobs/" + id).then(function (r) { return r.ok ? r.json() : null; }).then(function (job) {
      if (!job || !Array.isArray(job.failures)) return;
      state.recentFailures[id] = { failures: job.failures, failures_truncated: !!job.failures_truncated };
      renderRecent();
    }).catch(function () { /* 조용히 — 상세의 나머지는 그대로 보인다 */ });
  }

  function restoreTrigger() {
    var t = state.lastTrigger; state.lastTrigger = null;
    if (t && document.contains(t)) { try { t.focus({ preventScroll: true }); } catch (e) { t.focus(); } }
  }
  function toast(text) {
    var t = $("#toast");
    t.textContent = text; t.hidden = false;
    clearTimeout(t._timer);
    t._timer = setTimeout(function () { t.hidden = true; }, 4000);
  }
  // ── 잘린 글의 전문 (Codex 가독성 검토 1번) ─────────────────────────────────────
  // 잘린 글의 전문이 title 에만 있으면 폰(hover 없음)과 키보드(span 은 포커스를 못 받는다)에서는 닿을
  // 길이 없다. 잘릴 수 있는 요소는 그리는 쪽이 `data-cut` 표지를 달고, 그려진 뒤 `markCut` 이 **실제로
  // 잘린 것만** 골라 `data-cut-open` 을 준다 — 그것이 탭 · 클릭으로 `#reveal` 을 연다. 안에 손잡이
  // (잡 링크 버튼)가 없으면 `tabindex=0` · `role=button` · 전문 `aria-label` 도 얻어 키보드로 연다
  // (손잡이가 든 요소에 role=button 을 주면 그 안의 버튼이 읽히지 않는다). 다 보이는 요소는 탭 순서에
  // 끼지 않는다. 손잡이 **안**(버튼 · 링크 · 펼쳐지는 최근 행)의 요소는 표지가 있어도 건드리지 않는다 —
  // 그 행동을 가로채면 안 된다. 쓰기는 속성뿐이라 어떤 상자도 바뀌지 않는다. title 은 보조로 남는다.
  var CUT_INERT = "button, a, [data-goto], [data-rtoggle], [data-toggle], [role=button]:not([data-cut])";
  var CUT_ACTION = "button, a, [tabindex]:not([data-cut])";
  function isCutEl(el) {
    if (el.scrollWidth > el.clientWidth + 1) return true;
    if (el.scrollHeight > el.clientHeight + 1 && getComputedStyle(el).webkitLineClamp !== "none") return true;
    var kids = el.getElementsByTagName("*");
    for (var i = 0; i < kids.length; i++) if (kids[i].scrollWidth > kids[i].clientWidth + 1) return true;
    return false;
  }
  function markCut(root) {
    var els = $$("[data-cut]", root || document);
    // 읽기를 다 하고 나서 쓴다 — 섞으면 요소마다 레이아웃을 다시 잰다
    var verdict = els.map(function (el) {
      var up = el.parentElement;
      if (up && up.closest(CUT_INERT)) return 0;
      if (!el.getClientRects().length || !isCutEl(el)) return 0;
      return el.querySelector(CUT_ACTION) ? 1 : 2;   // 1 = 누르기만 · 2 = 키보드도
    });
    els.forEach(function (el, i) {
      var v = verdict[i];
      if (v) el.setAttribute("data-cut-open", ""); else el.removeAttribute("data-cut-open");
      if (v === 2) {
        el.setAttribute("tabindex", "0"); el.setAttribute("role", "button");
        el.setAttribute("aria-label", tr("reveal.label", { text: el.getAttribute("title") || el.textContent }));
      } else if (el.hasAttribute("role")) {
        el.removeAttribute("tabindex"); el.removeAttribute("role"); el.removeAttribute("aria-label");
      }
    });
    updateBand();
  }
  var cutFrame = null;
  function scheduleCut() {
    if (cutFrame != null || typeof requestAnimationFrame !== "function") return;
    cutFrame = requestAnimationFrame(function () { cutFrame = null; markCut(document); });
  }
  /** 다시 그린 뒤 같은 잘린 요소로 포커스를 되돌리는 열쇠 — 가장 가까운 id · 잡 · 머신 · 워커 띠 안의 몇 번째. */
  function cutFocusRef(el) {
    var scope = el.parentElement && el.parentElement.closest("[id],[data-job],[data-machine],[data-workers]");
    var q = function (v) { return String(v).replace(/["\\]/g, "\\$&"); };
    var base = !scope ? "" : scope.id ? '[id="' + q(scope.id) + '"]'
      : scope.hasAttribute("data-job") ? '[data-job="' + q(scope.getAttribute("data-job")) + '"]'
      : scope.hasAttribute("data-machine") ? '[data-machine="' + q(scope.getAttribute("data-machine")) + '"]' : "[data-workers]";
    var sel = (base ? base + " " : "") + '[data-cut="' + q(el.getAttribute("data-cut")) + '"]';
    return { sel: sel, idx: Math.max(0, $$(sel).indexOf(el)) };
  }
  function revealKeyOf(el) {
    if (el.id) return "#" + el.id;
    if (el.hasAttribute("data-cut")) { var r = cutFocusRef(el); return r.sel + "@" + r.idx; }
    return "";
  }
  /** `trigger` 아래(자리가 없으면 위)에 전문을 띄운다. 같은 것을 다시 누르면 닫힌다. */
  function openReveal(trigger, text) {
    var r = $("#reveal");
    if (!r || !trigger) return;
    var key = revealKeyOf(trigger) + "|" + text;
    if (!r.hidden && state.reveal && state.reveal.key === key) { closeReveal(false); return; }
    state.reveal = { key: key, trigger: trigger, ref: trigger.hasAttribute("data-cut") ? cutFocusRef(trigger) : null };
    r.setAttribute("aria-label", tr("reveal.title"));
    $(".rv-text", r).textContent = text;
    var copy = $("#reveal-copy");
    copy.textContent = tr("reveal.copy"); copy.setAttribute("data-copy", text);
    $("#reveal-close").textContent = tr("reveal.close");
    var vw = document.documentElement.clientWidth, vh = window.innerHeight;
    r.style.left = "0px"; r.style.top = "0px"; r.style.maxWidth = Math.max(160, Math.min(480, vw - 16)) + "px";
    r.hidden = false;
    var b = trigger.getBoundingClientRect(), w = r.offsetWidth, h = r.offsetHeight;
    var left = Math.max(8, Math.min(b.left, vw - 8 - w));
    var top = b.bottom + 4;
    if (top + h > vh - 8 && b.top - 4 - h >= 8) top = b.top - 4 - h;
    r.style.left = Math.round(left + window.scrollX) + "px";
    r.style.top = Math.round(top + window.scrollY) + "px";
    try { copy.focus({ preventScroll: true }); } catch (e) { copy.focus(); }
  }
  /** 닫는다. `restore` 면 연 요소로 포커스를 돌린다(다시 그려졌으면 같은 자리의 새 요소로). */
  function closeReveal(restore) {
    var r = $("#reveal");
    if (!r || r.hidden) return;
    r.hidden = true;
    var rv = state.reveal; state.reveal = null;
    if (!restore || !rv) return;
    var t = rv.trigger && document.contains(rv.trigger) ? rv.trigger : (rv.ref ? $$(rv.ref.sel)[rv.ref.idx] : null);
    if (t) { try { t.focus({ preventScroll: true }); } catch (e) { t.focus(); } }
  }
  function openCutReveal(el) { openReveal(el, el.getAttribute("title") || el.textContent); }

  // ── 워커 띠의 「더 있음」 (Codex 가독성 검토 5번) ──
  // 표지는 넘칠 때만 있다. 표지가 띠 폭을 먹으므로 「표지 없이도 넘치나」로 정한다(켜고 끄기가
  // 서로를 뒤집지 않게). 숫자는 그려진 뒤 · 밀 때마다 잰다 — 필 폭은 글자마다 달라 미리 못 센다.
  function updateBand() {
    var strip = $("[data-workers]"), more = $("[data-wkmore]");
    if (!strip || !more) return;
    var mw = more.hidden ? 0 : more.getBoundingClientRect().width + 6;
    var need = strip.scrollWidth > strip.clientWidth + mw + 1;
    if (need === more.hidden) more.hidden = !need;
    if (!need) { strip.classList.remove("more-r", "more-l"); return; }
    var sr = strip.getBoundingClientRect();
    var items = $$(".wk, .envchip", strip).map(function (el) {
      var r = el.getBoundingClientRect();
      return { left: r.left, right: r.right, warn: el.classList.contains("down") || el.classList.contains("held"), label: el.getAttribute("title") || el.textContent };
    });
    var m = bandMore(items, sr.left, sr.right);
    var atStart = strip.scrollLeft <= 1, atEnd = strip.scrollLeft + strip.clientWidth >= strip.scrollWidth - 1;
    strip.classList.toggle("more-r", !atEnd);
    strip.classList.toggle("more-l", !atStart);
    var text = "+" + m.n;
    if (more.textContent !== text) more.textContent = text;
    more.classList.toggle("warn", m.warn);
    var list = tr("workers.hidden_list", { n: m.n }) + (m.labels.length ? "\n" + m.labels.join("\n") : "");
    more.title = list;
    more.setAttribute("data-reveal", list);
    more.setAttribute("aria-label", tr("workers.more", { n: m.n }));
  }
  function wireBand() {
    var strip = $("[data-workers]");
    if (!strip) return;
    var frame = null;
    strip.addEventListener("scroll", function () {
      if (frame != null) return;
      frame = requestAnimationFrame(function () { frame = null; updateBand(); });
    });
    strip.addEventListener("keydown", function (ev) {
      if (ev.target !== strip || (ev.key !== "ArrowRight" && ev.key !== "ArrowLeft")) return;
      ev.preventDefault();
      strip.scrollBy({ left: (ev.key === "ArrowRight" ? 1 : -1) * Math.max(80, Math.round(strip.clientWidth * 0.6)) });
    });
    // 다시 그리기는 여러 갈래다(행 펼침 · 최근 · 머신 문서 도착 · 절 열기) — 어느 쪽이든 끝나면 다시 잰다.
    // 1초 틱 · 이 장치가 스스로 쓰는 글(표지 · 전문 창 · 토스트)은 보지 않는다.
    if (typeof MutationObserver === "function") {
      new MutationObserver(function (list) {
        for (var i = 0; i < list.length; i++) {
          var t = list[i].target;
          var el = t && t.nodeType === 1 ? t : t && t.parentElement;
          if (el && el.closest && el.closest("[data-tick], [data-wkmore], #reveal, #toast")) continue;
          scheduleCut(); return;
        }
      }).observe(document.body, { childList: true, subtree: true });
    }
    document.addEventListener("toggle", scheduleCut, true);
    var rt = null;
    window.addEventListener("resize", function () { clearTimeout(rt); rt = setTimeout(function () { markCut(document); }, 120); });
  }
  function findRow(id) {
    var q = queueOf(state.status) || [];
    for (var i = 0; i < q.length; i++) if (q[i].id === id) return q[i];
    // 예약 행(M5s) — 취소 대화상자가 같은 길로 찾는다
    var s = scheduledOf(state.status).rows;
    for (var j = 0; j < s.length; j++) if (s[j].id === id) return s[j];
    return null;
  }
  /** 대기열에 없으면 최근 목록에서 — 로그 서랍의 머리는 끝난 잡의 것도 그린다. */
  function findAnyJob(id) {
    var row = findRow(id);
    if (row) return row;
    var recent = recentOf(state.status) || [];
    for (var i = 0; i < recent.length; i++) if (recent[i].id === id) return recent[i];
    return null;
  }

  // 로그 서랍 (항목 13)
  // 서랍 아랫줄 — 마지막 로그 답(`state.drawer.log`)과 잡 문서로 다시 그린다. 로그 답이 아직 없거나
  // 로그를 못 읽은 동안이면 그 자리의 말을 덮지 않는다(P6-2 G8)
  function renderDrawerSub() {
    var text = drawerSubText(state.drawer, findAnyJob(state.drawer.jobId), L());
    if (text != null) $("[data-drawer-sub]").textContent = text;
  }
  function openDrawer(id) {
    var d = $("#drawer");
    var row = findAnyJob(id);
    state.drawer.jobId = id; state.drawer.offset = 0; state.drawer.lines = 0; state.drawer.log = null; state.drawer.reused = null;
    state.drawer.key = row ? (row.key || "") : "";
    // 큐 · 최근 목록 밖의 잡(딥 링크 · 홀드 잡 링크)은 `log_complete` 를 잡 문서에서 읽는다 —
    // 한 번만, 늦게 온 답은 그 사이 다른 잡의 서랍에 붙이지 않는다(P6-1 G8). 끝난 잡은 두 번째
    // 로그 poll 이 없으므로 문서가 첫 로그 답보다 늦게 오면 아랫줄을 여기서 다시 그린다(P6-2 G8)
    state.drawer.doc = null;
    if (!row) api("/jobs/" + id).then(function (r) { return r.ok ? r.json() : null; }).then(function (job) {
      if (drawerTakeDoc(state.drawer, id, job)) renderDrawerSub();   // mutcheck: drawer-late-doc-not-redrawn
      renderReusedNote();   // 재사용 잡의 안내는 요청자를 알아야 단추를 그린다 — 문서가 늦게 오면 다시 그린다
    }).catch(function () { /* 모르면 아무 말도 하지 않는다 — 「완전함」이라고도 하지 않는다 */ });
    $("[data-drawer-title]").textContent = tr("drawer.job", { id: id, key: state.drawer.key });
    $("[data-drawer-title]").title = tr("drawer.job", { id: id, key: state.drawer.key });
    var linkSlot = $("[data-drawer-link]");
    if (linkSlot) linkSlot.innerHTML = jobLinkHtml(row && row.link);
    $("[data-drawer-sub]").textContent = "";
    $("[data-drawer-log]").textContent = "";
    d.hidden = false;
    if (location.hash !== "#/jobs/" + id + "/log") history.pushState(null, "", "#/jobs/" + id + "/log");
    pollLog();
    $("[data-drawer-close]").focus();
  }
  function closeDrawer(fromHash) {
    var d = $("#drawer");
    if (d.hidden) return;
    d.hidden = true; clearTimeout(state.drawer.timer); state.drawer.timer = null; state.drawer.jobId = null;
    if (!fromHash && /\/log$/.test(location.hash)) history.pushState(null, "", "#");
    restoreTrigger();
  }
  /** 돌지 않은 재사용 잡의 서랍 — 「no log」 대신 원본을 가리키는 안내를 로그 칸에 그린다(M11 §4.4). */
  function renderReusedNote() {
    var re = state.drawer.reused;
    if (!re || re.jobId !== state.drawer.jobId) return;
    var pre = $("[data-drawer-log]");
    if (pre) pre.innerHTML = reusedLogNoteHtml(re.origin, findAnyJob(re.jobId) || state.drawer.doc, runAgainCtx(re.jobId), L());
  }
  function pollLog() {
    var id = state.drawer.jobId;
    if (id == null) return;
    api("/jobs/" + id + "/log?offset=" + state.drawer.offset).then(function (r) {
      if (r.status === 401 || r.status === 403) { state.drawer.log = null; $("[data-drawer-sub]").textContent = r.status === 401 ? tr("row.add_token_for_log") : tr("row.not_your_job"); return null; }
      if (r.status === 404) {
        // 재사용 잡은 돈 적이 없다 — 서버가 404 `log_reused` 로 원본을 가리킨다. 다른 404 는 오늘처럼 못 읽은 것이다
        return r.json().then(function (b) {
          if (state.drawer.jobId !== id) return null;   // 그 사이 다른 잡의 서랍이다
          var origin = b && b.code === "log_reused" && b.reused_from ? b.reused_from.job_id : null;
          if (Number.isInteger(origin)) {
            state.drawer.reused = { jobId: id, origin: origin };
            renderReusedNote();
          } else {
            // 영구한 404 다(지워진 잡 · 시작 전에 끝난 잡) — 「불러오지 못했다」며 되풀이해 묻지 않는다
            state.drawer.log = null;
            $("[data-drawer-sub]").textContent = tr("drawer.no_log");
          }
          return null;
        }, function () { throw new Error("http 404"); });
      }
      if (!r.ok) throw new Error("http " + r.status);
      var more = r.headers.get("X-RCM-More") === "1";
      var next = parseInt(r.headers.get("X-RCM-Next-Offset") || "0", 10);
      return r.text().then(function (text) { return { text: text, more: more, next: next }; });
    }).then(function (res) {
      if (!res) return;
      var pre = $("[data-drawer-log]");
      if (res.text) {
        var atBottom = pre.scrollTop + pre.clientHeight >= pre.scrollHeight - 4;
        var frag = document.createDocumentFragment();
        res.text.split("\n").forEach(function (line, i, arr) {
          if (i === arr.length - 1 && line === "") return;
          var span = document.createElement("span");
          if (/^::rcm::step-end::fail/.test(line)) span.className = "mark";
          span.textContent = line + "\n";
          frag.appendChild(span);
        });
        pre.appendChild(frag);
        var mark = pre.querySelector(".mark");
        if (mark && state.drawer.lines === 0) mark.scrollIntoView({ block: "center" });
        else if (atBottom) pre.scrollTop = pre.scrollHeight;
        state.drawer.lines += 1;
      }
      state.drawer.offset = res.next;
      // 워커가 로그 일부를 남기지 못했으면(M5t-b §4.6) 머리 줄에 한 마디 — 잡 행의 `log_complete`
      // (목록 밖 잡이면 잡 문서, drawerSubText)
      state.drawer.log = { more: res.more, next: res.next };
      renderDrawerSub();
      if (res.more) state.drawer.timer = setTimeout(pollLog, 2000);
    }).catch(function () { state.drawer.log = null; $("[data-drawer-sub]").textContent = tr("drawer.load_failed"); state.drawer.timer = setTimeout(pollLog, 5000); });
  }

  // 취소 (항목 13 · 30)
  function openCancel(id) {
    var row = findRow(id);
    if (!row) return;
    state.cancelTarget = id;
    var req = row.requester || {};
    var joiners = Array.isArray(row.joiners) ? row.joiners.length : 0;
    var isJoiner = state.me && req.name !== state.me;
    $("[data-cancel-title]").textContent = tr("cancel.confirm_title", { id: id, key: row.key || "", who: req.label || req.name || DASH });
    var body;
    var others = joiners ? " " + tr("cancel.others_waiting", { n: joiners }) : "";
    if (isJoiner) body = tr("cancel.joiner_body", { who: req.label || req.name || DASH });
    else if (row.state === "running") body = tr("cancel.running_body") + others + " " + tr("cancel.cannot_undo");
    else if (row.state === "scheduled") body = tr("cancel.scheduled_body") + others;
    else body = tr("cancel.queued_body") + others;
    $("[data-cancel-body]").textContent = body;
    $("[data-cancel-go]").textContent = isJoiner ? tr("cancel.leave") : tr("cancel.go");
    var dlg = $("#cancel-dialog");
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
  }
  function doCancel() {
    var id = state.cancelTarget;
    if (id == null) return;
    var row = findRow(id);
    if (row) { row._cancelRequested = true; row._dim = true; renderQueue(); }
    var sentCancel = state.token;   // 보낸 때의 토큰 — 늦은 401 이 다른 탭이 방금 넣은 토큰을 지우지 못한다(M12 PR3)
    api("/jobs/" + id + "/cancel", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }).then(function (r) {
      return r.json().then(function (body) { return { ok: r.ok, status: r.status, body: body }; });
    }).then(function (res) {
      if (!res.ok) { toast(tr("toast.cancel_failed", { detail: (res.body && res.body.error) || res.status })); if (row) { row._cancelRequested = false; row._dim = false; } if ((res.status === 401 || res.status === 403) && state.token === sentCancel) tokenRejected(); fetchStatus(); return; }   // mutcheck: late-401-cancel-erases-new-token
      if (res.body && res.body.left) toast(tr("toast.left_join", { id: id }));
      else toast("#" + id + " " + (res.body && res.body.state ? stateWord(res.body.state, L()) : tr("toast.cancel_requested")));
      setTimeout(function () { fetchStatus(); }, 5000);
      scheduleRefetch();
    }).catch(function () { toast(tr("toast.cancel_network")); if (row) { row._cancelRequested = false; row._dim = false; renderQueue(); } });
  }

  // 다시 돌리기 (M11 §4.9) — 재사용 잡의 요청자 · admin 이 누른다. 누르면 답이 올 때까지 버튼이 꺼져
  // 요청은 하나만 간다. 서버는 같은 제출을 `reuse: false` 로 다시 낸다.
  function redrawRunAgain() { withFocus(renderRecent); renderReusedNote(); }
  function runAgain(id) {
    if (!isFinite(id) || state.runAgainBusy[id]) return;
    var sent = state.token;   // 누른 때의 토큰 — 늦은 401 이 누구 것인지 가른다
    state.runAgainBusy[id] = true;
    delete state.runAgainGone[id];
    redrawRunAgain();
    api("/jobs/" + id + "/run-again", { method: "POST", headers: { "Content-Type": "application/json" }, body: "{}" }).then(function (r) {
      return r.json().then(function (body) { return { ok: r.ok, status: r.status, body: body }; }, function () { return { ok: r.ok, status: r.status, body: null }; });
    }).then(function (res) {
      state.runAgainBusy[id] = false;
      var made = res.body && res.body.job_id;
      if (res.ok && Number.isInteger(made)) {
        toast(tr("run_again.started", { id: made }));
        redrawRunAgain();
        highlightNewJob(made);
        return;
      }
      if (res.status === 409 && res.body && res.body.code === "source_gone") { state.runAgainGone[id] = true; redrawRunAgain(); return; }
      toast(tr("run_again.failed", { detail: (res.body && res.body.error) || res.status }));
      // 토큰 거절은 401 만이고, 누른 때의 토큰이 지금도 그 토큰일 때만이다 — 늦게 온 옛 토큰의 401 이 새 토큰을
      // 지우면 안 된다. 403 은 서버의 까닭(우선순위 상한 · 요청자 아님)이라 위 토스트가 말한다
      if (res.status === 401 && state.token === sent) tokenRejected();
      redrawRunAgain();
    }).catch(function () {
      state.runAgainBusy[id] = false;
      toast(tr("run_again.network"));
      redrawRunAgain();
    });
  }
  /** 새 잡을 큐에서 강조한다 — 상태를 다시 받은 뒤 그 행으로 데려간다(`state.hl`, 2.5초 뒤 풀림). */
  function highlightNewJob(id) {
    state.hl = id;
    fetchStatus().then(function () {
      var el = $('[data-job="' + id + '"]');
      if (el && el.scrollIntoView) el.scrollIntoView({ behavior: "smooth", block: "center" });
    });
    setTimeout(function () { if (state.hl === id) { state.hl = null; renderQueue(); renderRecent(); } }, 4000);
  }

  /** 서버가 준 오류 — 코드가 있으면 그 언어로, 없으면 원문 그대로(결정 37). `args` 는 그 문구가
      쓰는 본문의 값이다(M19 `release_grant_required` 의 `repo` · `token`, `role_not_configured` 의 `role`). */
  function errorText(text, code, args) {
    if (code && I18N.has("error." + code)) return tr("error." + code, args);
    return text || tr("error.internal_error");
  }

  function wireHostDetails() {
    var det = $("#host-details");
    if (!det) return;
    det.addEventListener("toggle", function () {
      // 렌더가 다시 쓰는 값이 아니라 **사람의 선택**만 저장한다
      if (det.dataset.byRender === "1") { det.dataset.byRender = ""; return; }
      lsSet("rcm.host", det.open ? "open" : "closed");
    });
  }

  function wireLang() {
    var btn = $("#lang-btn");
    if (btn) btn.addEventListener("click", function () { setLang(state.lang === "ko" ? "en" : "ko"); });
  }

  function wireClicks() {
    document.addEventListener("click", function (ev) {
      // 잡 링크는 브라우저가 연다(새 탭) — 그 행의 펼침 · 잡 이동 · 복사 같은 손잡이가 같이 돌면 안 된다
      if (ev.target.closest && ev.target.closest("a.job-link, a.shelf-link")) return;
      // 전문 창 — 닫기 단추, 바깥을 누르면 닫힘, 잘린 글 · `data-reveal` 단추는 연다(다시 누르면 닫힘)
      var rv = $("#reveal");
      if (ev.target.closest("[data-reveal-close]")) { closeReveal(true); return; }
      var act = ev.target.closest("button, a, [data-goto]");
      var cutEl = ev.target.closest("[data-cut-open]");
      if (cutEl && act && act !== cutEl && cutEl.contains(act)) cutEl = null;   // 안의 잡 링크가 이긴다
      var revBtn = ev.target.closest("[data-reveal]");
      if (rv && !rv.hidden && !rv.contains(ev.target) && !cutEl && !revBtn) closeReveal(false);
      if (cutEl) { openCutReveal(cutEl); return; }
      if (revBtn) { openReveal(revBtn, revBtn.getAttribute("data-reveal")); return; }
      var t = ev.target.closest("[data-goto],[data-toggle],[data-log],[data-cancel],[data-more-queue],[data-more-recent],[data-rtoggle],[data-copy],[data-inputs],[data-src],[data-envchip],[data-recheck],[data-place-more],[data-rfull],[data-shelf-delete],[data-other-computers],[data-board-goto],[data-board-toggle],[data-run-again],[data-share-toggle]");
      if (!t) return;
      if (t.hasAttribute("data-share-toggle")) { toggleRepoShare(t.getAttribute("data-share-toggle"), t); return; }
      if (t.hasAttribute("data-run-again")) { runAgain(parseInt(t.getAttribute("data-run-again"), 10)); return; }
      if (t.hasAttribute("data-board-goto")) { gotoJob(parseInt(t.getAttribute("data-board-goto"), 10)); return; }
      if (t.hasAttribute("data-board-toggle")) {
        var bk = t.getAttribute("data-board-toggle");
        if (state.boardOpen[bk]) delete state.boardOpen[bk]; else state.boardOpen[bk] = true;
        saveBoardOpen(); withFocus(renderBoard); return;
      }
      if (t.hasAttribute("data-other-computers")) { state.showOthers = !state.showOthers; withFocus(renderSummary); return; }
      if (t.hasAttribute("data-shelf-delete")) { deleteShelfItem(parseInt(t.getAttribute("data-shelf-delete"), 10), t); return; }
      if (t.hasAttribute("data-place-more")) {
        var pid = parseInt(t.getAttribute("data-place-more"), 10);
        if (state.placeAll[pid]) delete state.placeAll[pid]; else state.placeAll[pid] = true;
        savePlaceAll(); withFocus(renderQueue); return;
      }
      if (t.hasAttribute("data-rfull")) {
        var fid = parseInt(t.getAttribute("data-rfull"), 10);
        state.recentFull[fid] = !state.recentFull[fid];
        withFocus(renderRecent); return;
      }
      if (t.hasAttribute("data-envchip")) { showEnvChange(t.getAttribute("data-envchip")); return; }
      if (t.hasAttribute("data-recheck")) { recheckMachine(t.getAttribute("data-recheck"), t); return; }
      if (t.hasAttribute("data-goto")) { gotoJob(parseInt(t.getAttribute("data-goto"), 10)); return; }
      if (t.hasAttribute("data-toggle")) {
        var id = parseInt(t.getAttribute("data-toggle"), 10);
        if (state.expanded[id]) delete state.expanded[id]; else state.expanded[id] = true;
        saveExpanded(); withFocus(renderQueue); return;
      }
      if (t.hasAttribute("data-log")) { state.lastTrigger = t; openDrawer(parseInt(t.getAttribute("data-log"), 10)); return; }
      if (t.hasAttribute("data-cancel")) { state.lastTrigger = t; openCancel(parseInt(t.getAttribute("data-cancel"), 10)); return; }
      if (t.hasAttribute("data-more-queue")) {
        // 「모두 보기」 ↔ 「적게 보기」(Codex 가독성 검토 8번). 접으면 단추가 화면 밖 아래로 남지 않게 데려온다
        state.showAllQueue = !state.showAllQueue; withFocus(renderQueue);
        // 접힌 뒤의 배치가 다 정해진 다음(최근 상세의 넘침 재기 같은 rAF 뒤)에 데려온다 — 바로 부르면
        // 그 뒤의 높이 변화가 단추를 다시 화면 밖으로 민다(R1 · R2 를 합친 뒤 폰에서 잡혔다)
        if (!state.showAllQueue) {
          var bring = function () { var mq = $("[data-more-queue]"); if (mq) mq.scrollIntoView({ block: "nearest" }); };
          bring();
          if (typeof requestAnimationFrame === "function") requestAnimationFrame(function () { requestAnimationFrame(bring); });
        }
        return;
      }
      if (t.hasAttribute("data-more-recent")) { state.showAllRecent = !state.showAllRecent; renderRecent(); return; }
      if (t.hasAttribute("data-rtoggle")) { var rid = parseInt(t.getAttribute("data-rtoggle"), 10); if (ev.target.closest("[data-copy]")) return; state.expandedRecent[rid] = !state.expandedRecent[rid]; if (state.expandedRecent[rid]) loadRecentFailures(rid); renderRecent(); return; }
      if (t.hasAttribute("data-copy")) { var text = t.getAttribute("data-copy"); if (navigator.clipboard) navigator.clipboard.writeText(text).then(function () { toast(tr("toast.copied", { text: text })); }, function () { toast(text); }); else toast(text); return; }
      if (t.hasAttribute("data-inputs")) { var r = findRow(parseInt(t.getAttribute("data-inputs"), 10)); if (r) toast(tr("toast.inputs", { id: r.id, json: JSON.stringify(r.inputs || {}) })); return; }
      if (t.hasAttribute("data-src")) { var rs = findRow(parseInt(t.getAttribute("data-src"), 10)); if (rs && rs.source) toast("#" + rs.id + " " + (rs.source.mode === "git_ref" ? (rs.source.sha || DASH) + " · ref " + (rs.source.ref || DASH) : (rs.source.base_sha || DASH) + (rs.source.dirty ? " · tree differs from base sha" : "") + (rs.source.tree_hash ? " · tree " + rs.source.tree_hash : ""))); return; }
    });
    document.addEventListener("keydown", function (ev) {
      // 전문 창이 열려 있으면 Escape 는 그것만 닫고 연 요소로 포커스를 돌린다
      var rv = $("#reveal");
      if (ev.key === "Escape" && rv && !rv.hidden) { ev.preventDefault(); closeReveal(true); return; }
      if ((ev.key === "Enter" || ev.key === " ") && ev.target.hasAttribute && ev.target.hasAttribute("data-cut-open") && ev.target.getAttribute("role") === "button") {
        ev.preventDefault(); openCutReveal(ev.target); return;
      }
      if (ev.key === "Escape") { closeDrawer(false); }
      if ((ev.key === "Enter" || ev.key === " ") && ev.target.hasAttribute && ev.target.hasAttribute("data-rtoggle")) { ev.preventDefault(); ev.target.click(); }
    });
    $("#live-btn").addEventListener("click", function () { if (state.conn.mode === "paused") resumeUpdates("manual_resume"); else pauseUpdates("manual_pause"); });
    $("[data-drawer-close]").addEventListener("click", function () { closeDrawer(false); });
    $("[data-cancel-keep]").addEventListener("click", function () { $("#cancel-dialog").close(); });
    $("#cancel-dialog").addEventListener("close", restoreTrigger);
    $("#tok-dialog").addEventListener("close", function () { var b = $("#tok-btn"); if (b) b.focus(); });
    $("#cancel-dialog form").addEventListener("submit", function (ev) { ev.preventDefault(); $("#cancel-dialog").close(); doCancel(); });
    // 펼친 최근 상세의 요약을 보일지는 접힌 행의 폭으로 잰다(`fitRecentDetails`) — 폭이 바뀌면 다시 잰다
    var refitTimer = null;
    window.addEventListener("resize", function () {
      clearTimeout(refitTimer);
      refitTimer = setTimeout(function () {
        var open = Object.keys(state.expandedRecent).some(function (k) { return state.expandedRecent[k]; });
        if (open && state.status) withFocus(renderRecent);
      }, 150);
    });
    window.addEventListener("hashchange", applyHash);
    window.addEventListener("popstate", applyHash);
    document.addEventListener("visibilitychange", function () {
      if (document.hidden) { state.hiddenSince = Date.now(); setTimeout(function () { if (document.hidden && state.hiddenSince && Date.now() - state.hiddenSince >= HIDDEN_PAUSE_MS && state.conn.mode !== "paused") pauseUpdates("hidden_60s"); }, HIDDEN_PAUSE_MS + 50); }
      else { state.hiddenSince = null; if (state.conn.mode === "paused" && state.conn.before) resumeUpdates("visible"); }
    });
  }
  // ═══════════════════════════════════════════════════════════════════════════
  // 스토어 탭 — DOM (docs/wireframes/web-store.html). 큐의 SSE·폴링은 이 화면에서도 그대로 산다:
  // 큐 절은 `hidden` 일 뿐 `render()` 는 계속 그린다. 스토어 자료는 SSE 가 없어 들어올 때 받고,
  // 행동(넣기·검증·가져오기) 뒤에 다시 받고, 화면이 보이는 동안 30초마다 받는다.
  // 비밀 값은 대화상자 입력칸에만 잠깐 있고, 보내면 비운다 — localStorage 에도 state 에도 없다.
  // ═══════════════════════════════════════════════════════════════════════════
  var STORE_REFRESH_MS = 30000;
  var STORE_ROWS_KEY = "rcm.store.rows";  // 사람이 여닫은 행 — `<repo>/<row>` → open|closed (큐 화면 규칙)
  // 시험은 `window.rcmStoreApi` 로 서버 호출을 통째로 바꿔 끼운다(tests/test_web_browser.py) —
  // 그것 말고는 진짜 fetch 다. 게으르게 고르는 이유: 시험의 스텁은 페이지 스크립트보다 먼저 심긴다.
  function storeApi() {
    if (root && root.rcmStoreApi) return stampSentToken(root.rcmStoreApi);
    if (!state.store.api) state.store.api = stampSentToken(makeStoreApi(function (p, o) { return fetch(p, o); }, function () { return state.token; }));
    return state.store.api;
  }
  function storeErrorDetail(res) {
    var b = res && res.body;
    if (b && typeof b === "object" && b.error) return errorText(String(b.error), b.code, { repo: b.repo, token: b.token, role: b.role });
    return "http " + (res ? res.status : "?");
  }
  function loadRowMemory() { try { return JSON.parse(lsGet(STORE_ROWS_KEY) || "{}") || {}; } catch (e) { return {}; } }
  function rememberRow(row, open) {
    var mem = loadRowMemory();
    mem[state.store.repo + "/" + row] = open ? "open" : "closed";
    lsSet(STORE_ROWS_KEY, JSON.stringify(mem));
  }

  // ── 화면 전환 (항목 1) ──
  function showView(view) {
    state.view = view;
    ["#summary", "#queue", "#host", "#recent"].forEach(function (sel) { var el = $(sel); if (el) el.hidden = view !== "queue"; });
    renderMachinesVisibility();
    renderBoardVisibility();
    if (view === "queue") renderBoard();
    var st = $("#store");
    if (st) st.hidden = view !== "store";
    var nb = $("#nearby");
    if (nb) nb.hidden = view !== "nearby";
    renderNav();
    if (view !== "store") {
      clearInterval(state.store.timer); state.store.timer = null;
      stopVersionPoll();
    }
    if (view !== "nearby") { stopNearby(); closeNearbyDialog(); closeDeviceDialog(); }   // 떠나면 코드가 든 대화상자도 닫는다
  }
  /** 머리의 `Queue | Store | 보관함` — 모양은 `navModel` 이 정한다(저장소 · 보관함 둘 다 없으면 숨는다).
      저장소가 여럿이면 고르는 칸. 상태가 올 때마다 불리므로 모형이 같으면 다시 그리지 않는다(고르는 칸의
      포커스를 빼앗지 않게). */
  function renderNav() {
    var nav = $("#view-nav");
    if (!nav) return;
    var repos = state.store.repos || [];
    var m = navModel({ status: state.status, repos: repos, view: state.view, repo: state.store.repo, lang: L(),
      admin: nearbyAdmin() });
    var key = JSON.stringify([m, repos.map(function (r) { return r.name; })]);
    if (key === state.navKey) return;
    state.navKey = key;
    if (m.hidden) { nav.hidden = true; nav.innerHTML = ""; return; }
    nav.hidden = false;
    var current = null;
    var h = m.links.map(function (l) {
      if (l.key === "store") current = l.repo;
      return '<a href="' + esc(l.href) + '" data-nav="' + esc(l.key) + '"' + (l.current ? ' aria-current="page"' : "")
        + (l.external ? ' target="_blank" rel="noopener"' : "") + ">" + esc(l.text) + "</a>";
    }).join("");
    if (repos.length > 1) {
      h += '<select data-repo-select aria-label="' + esc(tr("nav.repo")) + '">' + repos.map(function (r) {
        return '<option value="' + esc(r.name) + '"' + (r.name === current ? " selected" : "") + ">" + esc(r.name) + "</option>";
      }).join("") + "</select>";
    } else if (current) h += '<span class="mono sub">' + esc(current) + "</span>";
    nav.innerHTML = h;
  }
  /** `GET /api/repos` — 404(프로파일 PR 이 없는 서버)·오류면 탭이 없을 뿐이다. */
  function loadRepos() {
    return storeApi().repos().then(function (res) {
      state.store.repos = res.ok ? releaseRepos(res.body) : [];
      state.store.reposStatus = res.status;
      renderNav();
    }).catch(function () { state.store.repos = state.store.repos || []; renderNav(); });
  }

  // ── 들어오기 · 받기 ──
  function enterStore(repo, route) {
    if (state.store.repo !== repo) {
      state.store.repo = repo; state.store.doc = null; state.store.secrets = null; state.store.screen = null;
      state.store.fetchError = null; state.store.error = null; state.store.loadedAt = null;
      state.store.release = null; state.store.releaseStatus = null; state.store.listing = null; state.store.listingStatus = null;
      state.store.busy = null; state.store.reviewError = null; state.store.reviewCode = null; state.store.planError = null; state.store.validate = null;
      state.store.review = { platforms: { ios: true, android: true }, managed: false, listingFull: false, phased: true, typedN: "", planId: null, buildName: null };
      state.store.driver = null; state.store.driverStatus = null; state.store.github = null; state.store.githubStatus = null;
      state.store.driverError = null; state.store.driverN = ""; state.store.driverDialogKey = null;
      state.store.driverForm = { version: null, track: "", dryRun: false }; state.store.nMode = null;
      state.store.versions = null; state.store.versionsStatus = null; state.store.version = null;
      state.store.versionStatus = null; state.store.versionError = null; state.store.createError = null;
      state.store.gateReturn = null; discardVersionEdits();
    }
    // 해시가 화면을 정한다 — 버전 목록(기본) · 버전 하나 · 상태. 다른 버전으로 가면 옛 상세를 버린다.
    var sub = route && route.sub ? route.sub : "versions";
    var id = route && route.id != null ? route.id : null;
    if (state.store.sub !== sub || state.store.versionId !== id) {
      state.store.sub = sub; state.store.versionId = id;
      state.store.version = null; state.store.versionStatus = null; state.store.versionError = null;
      // 소개 자료는 **버전마다** 다르다(그 버전의 이름으로 릴리스 노트를 찾는다 · §17-14) —
      // 다른 드래프트로 가면 앞 버전의 파일 값을 물려주지 않는다
      state.store.listing = null; state.store.listingStatus = null;
      discardVersionEdits();   // 다른 버전(또는 다른 화면)으로 가면 친 값도 저장 상태도 버린다
      // 주소로 화면을 골랐으면 그 화면을 보여 준다 — 관문이 **열려 있을 때만**이다(닫혀 있으면 설정이 맞다)
      var open = !!(state.store.doc && state.store.doc.setup && state.store.doc.setup.complete === true);
      if (state.store.screen === "settings" && open) state.store.screen = "store";
    }
    showView("store");
    renderStore();
    loadStore();
    clearInterval(state.store.timer);
    state.store.timer = setInterval(function () {
      if (state.view === "store" && state.conn.mode !== "paused" && !document.hidden) loadStore();
    }, STORE_REFRESH_MS);
  }
  function loadStore(opts) {
    var repo = state.store.repo;
    if (!repo) return Promise.resolve();
    var api = storeApi();
    var seq = (state.store.seq = (state.store.seq || 0) + 1);
    // 소개 자료는 서버에서 명령을 돌리는 것이라 30초 타이머로는 안 받는다 — 처음과 새로고침·검사 뒤에만.
    // 드라이버 `--status` 도 같아서 **상태 화면에서만** 부른다. 버전 페이지는 소개 자료를 한 번만
    // 받는다(프리필이 없는 칸의 «파일에서» 폴백 · AC-C5): 5초 폴링은 상세 하나뿐이다(워크플랜 §15).
    var onStatus = state.store.sub === "status";
    var onVersion = state.store.sub === "version";
    var wantListing = (onStatus || onVersion)
      && ((opts && opts.listing) || (state.store.listing == null && state.store.listingStatus == null));
    var versionLoad = onVersion ? loadVersion() : state.store.sub === "versions" ? loadVersions() : null;
    // 버전 페이지에서는 상세를 **먼저** 받는다 — 소개 자료를 이 드래프트 자신의 이름으로 물어야
    // 하기 때문이다(§17-14). 상태 화면은 이름 없이(= 플랜의 이름으로) 그대로 부른다.
    var listingLoad = !wantListing ? null
      : onVersion ? Promise.resolve(versionLoad).then(function () { return loadListing(versionBuildName()); })
        : loadListing();
    return Promise.all([api.repos(), api.repo(repo), api.secrets(repo), loadRelease(),
      listingLoad, onStatus ? loadDriver() : null, onStatus ? loadGithub() : null,
      versionLoad]).then(function (rs) {
      if (seq !== state.store.seq || state.store.repo !== repo) return;  // 그 사이 다른 저장소로 갔다
      state.store.repos = rs[0].ok ? releaseRepos(rs[0].body) : [];
      state.store.reposStatus = rs[0].status;
      if (rs[1].ok && rs[1].body && typeof rs[1].body === "object") { state.store.doc = rs[1].body; state.store.error = null; }
      else { state.store.doc = null; state.store.error = rs[1]; }
      state.store.secrets = rs[2].ok && rs[2].body && Array.isArray(rs[2].body.items) ? rs[2].body : null;
      state.store.loadedAt = now();
      // 관문(항목 29·34): 완료가 아니면 설정 화면이다 — 사람이 스토어를 골랐어도 도로 관문이다.
      // 버전 주소로 바로 들어왔다면 가려던 곳을 적어 두고(E22), 관문이 열리면 거기로 보낸다.
      var complete = !!(state.store.doc && state.store.doc.setup && state.store.doc.setup.complete === true);
      if (!complete) {
        state.store.screen = "settings";
        if (state.store.sub !== "versions" && !state.store.gateReturn) state.store.gateReturn = location.hash;
      } else {
        // 관문에 막혀 설정으로 보냈던 사람은 관문이 열리는 순간 가려던 곳으로 간다 — 다시 «Enter
        // Store» 를 누르게 하지 않는다. 그 밖에는 설정 화면에 그대로 둔다(사람이 고른 화면이다).
        if (state.store.gateReturn) { state.store.screen = "store"; goBackToGateReturn(); return; }
        if (!state.store.screen) state.store.screen = "store";
      }
      renderNav(); renderStore(); syncVersionPoll();
    }).catch(function () {
      if (seq !== state.store.seq) return;
      state.store.error = { status: 0, body: null }; renderStore();
    });
  }
  function storeAuthChanged() {
    renderStore();   // 바뀐 권한(admin · 출시)을 다시 읽기 전에 지금 화면에 낸다 — 옛 권한의 단추가 켜진 채 남지 않는다
    if (!nearbyAdmin()) forgetNearbyWindows();   // 토큰을 잃었다 — 새 토큰에 옛 창 줄이 되살아나지 않게
    if (state.store.repo && state.view === "store") loadStore();
    renderNav();
    if (state.view === "nearby") enterNearby();   // admin 이 바뀌면 탭을 처음부터 다시 그린다(LF29)
  }

  // ── 렌더 ──
  function renderStore() {
    var body = $("[data-store-body]");
    if (!body || state.view !== "store") return;
    var repo = state.store.repo;
    var head = $("[data-store-title]");
    if (head) head.textContent = tr("store.heading", { repo: repo || DASH });
    if (state.store.repos && !state.store.repos.length) { body.innerHTML = '<p class="empty">' + esc(tr("store.none")) + "</p>"; return; }
    if (state.store.error) {
      var msg = state.store.error.status === 404 ? tr("store.unknown_repo", { repo: repo }) : tr("store.load_failed", { repo: repo, detail: storeErrorDetail(state.store.error) });
      body.innerHTML = '<p class="empty">' + esc(msg) + "</p>"; return;
    }
    if (!state.store.doc) { body.innerHTML = '<p class="empty">' + esc(tr("store.loading")) + "</p>"; return; }
    withFocus(function () {
      // 아래 여백은 시트가 있는 화면에서 `.vmain` 이 든다(afterVersionRender) — 본문 자체에
      // 주면 sticky 의 담는 상자가 그만큼 짧아진다(§17-3). 옛 렌더가 남긴 값이 있으면 지운다.
      body.style.paddingBottom = "";
      body.innerHTML = state.store.screen === "store" ? storeBodyHtml() : settingsHtml();
      // 렌더가 정한 열림은 기억이 아니다 — 사람이 바꾼 것만 `toggle` 에서 남긴다(호스트 절과 같은 규칙)
      $$("details.srow", body).forEach(function (d) { d.dataset.renderedOpen = d.open ? "1" : "0"; });
      if (state.store.screen === "store" && state.store.sub === "status") afterStoreRender();
      if (state.store.screen === "store" && state.store.sub === "version") afterVersionRender();
    });
  }
  function secretsItems() { return state.store.secrets ? state.store.secrets.items : []; }
  /** 관문 띠 + 저장된 비밀 표 (항목 29~33). */
  function settingsHtml() {
    var doc = state.store.doc, repo = state.store.repo;
    var sum = setupSummary(doc.setup, L());
    var h = '<div class="banner gate ' + sum.tone + '" role="status" data-gate>'
      + '<span class="g" aria-hidden="true">' + ROW_GLYPH[sum.tone] + "</span>"
      + "<b>" + esc(tr(sum.complete ? "store.gate.complete" : "store.gate.incomplete", { repo: repo })) + "</b>"
      + '<span data-gate-counts>' + esc(sum.text) + "</span>"
      // 버전 주소로 바로 들어왔다가 관문에 막힌 사람에게, 설정을 마치면 어디로 돌아가는지 말한다(E22)
      + (state.store.gateReturn ? '<span class="sub" data-gate-return="' + esc(state.store.gateReturn) + '">' + esc(tr("store.gate.return", { text: state.store.gateReturn })) + "</span>" : "")
      + '<span class="spacer"></span>'
      + '<button type="button" class="btn primary" data-enter-store' + (sum.complete ? "" : ' disabled title="' + esc(tr("store.gate.enter_hint")) + '"') + ">" + esc(tr("store.gate.enter")) + "</button>"
      + '<span class="sub gate-help">' + esc(tr("store.gate.help")) + "</span>"
      + "</div>";
    h += secretsTableHtml();
    return h;
  }
  function secretsTableHtml() {
    var doc = state.store.doc, repo = state.store.repo, items = secretsItems();
    var canVerify = !!state.token;
    var h = '<section class="secrets" aria-label="' + esc(tr("secrets.title", { repo: repo })) + '">'
      + '<div class="s-h"><span class="t">' + esc(tr("secrets.title", { repo: repo })) + "</span>"
      + '<span class="n">' + esc(tr("secrets.profile_line", { repo: repo, name: (state.store.secrets && state.store.secrets.dir_env) || (doc.profile && doc.profile.secrets_dir_env) || DASH })) + "</span>"
      + '<span class="spacer"></span>'
      + '<button type="button" class="btn" data-verify-all' + (canVerify && !state.store.verifying ? "" : " disabled") + (canVerify ? "" : ' title="' + esc(tr("store.gate.no_token")) + '"') + ">" + esc(tr(state.store.verifying ? "secrets.verifying" : "secrets.verify_all")) + "</button></div>";
    if (!state.admin) h += '<p class="sub readonly" data-readonly-reason>' + esc(tr("store.gate.admin_only", { repo: repo })) + "</p>";
    if (!state.store.secrets) h += '<p class="empty">' + esc(tr("store.load_failed", { repo: repo, detail: "secrets" })) + "</p>";
    else {
      h += '<div class="secwrap"><table class="sec"><thead><tr><th>' + esc(tr("secrets.col.secret")) + "</th><th>" + esc(tr("secrets.col.kind")) + "</th><th>" + esc(tr("secrets.col.state")) + "</th><th>" + esc(tr("secrets.col.fingerprint")) + "</th><th>" + esc(tr("secrets.col.verified")) + "</th><th></th></tr></thead><tbody>";
      items.forEach(function (it) { h += secretRowHtml(it); });
      h += "</tbody></table></div>";
    }
    h += '<p class="sub">' + esc(tr("secrets.never_shown")) + "</p></section>";
    return h;
  }
  function presentPill(present, word) {
    return '<span class="pill ' + (present ? "present" : "missing") + '"><span class="g" aria-hidden="true">' + (present ? "✓" : "✗") + "</span>" + esc(word) + "</span>";
  }
  /** 드롭존(항목 30). 파일 선택도 같은 자리. 「빌드 머신의 경로」 입력은 이 PR 에 없다 —
      서버 계약(STORE-TAB-API)에 경로를 받는 길이 없어서다. 드롭 파일은 메모리에서 바로 PUT. */
  function dropzoneHtml(secret, fileName, present) {
    var disabled = !state.admin;
    var text = tr(present ? "secrets.drop_replace" : "secrets.drop");
    return '<label class="drop' + (disabled ? " disabled" : "") + '" data-drop="' + esc(secret) + '"' + (fileName ? ' data-drop-file="' + esc(fileName) + '"' : "")
      + (disabled ? ' title="' + esc(tr("secrets.reject.admin")) + '"' : "") + '>'
      + '<input type="file" hidden' + (disabled ? " disabled" : "") + ' aria-label="' + esc(text) + '">'
      + '<span class="g" aria-hidden="true">⤓</span><span>' + esc(text) + "</span></label>";
  }
  function secretRowHtml(it) {
    var m = secretRowModel(it, L(), tz(), now());
    var action = "";
    if (m.input === "value") action = '<button type="button" class="btn" data-set-value="' + esc(m.name) + '"' + (state.admin ? "" : ' disabled title="' + esc(tr("secrets.reject.admin")) + '"') + ">" + esc(tr(m.action === "replace" ? "secrets.replace" : "secrets.add")) + "</button>";
    else if (m.input === "file") action = dropzoneHtml(m.name, null, m.present);
    var h = '<tr data-secret="' + esc(m.name) + '" class="' + (m.present ? "" : "missing") + '">'
      + '<td class="name"><span class="key">' + esc(m.name) + "</span>" + (m.optional ? ' <span class="chip">' + esc(tr("secrets.optional")) + "</span>" : "") + "</td>"
      + '<td class="kind">' + esc(m.kindWord) + "</td>"
      + '<td class="state">' + presentPill(m.present, m.presentWord) + "</td>"
      + '<td class="fp mono">' + esc(m.fingerprint) + "</td>"
      + '<td class="ver ' + m.verified.tone + '" title="' + esc(m.verified.text) + '"><span class="vtx">' + esc(m.verified.text) + "</span></td>"
      + '<td class="act">' + action + "</td></tr>";
    m.files.forEach(function (f) {
      h += '<tr class="subfile' + (f.present ? "" : " missing") + '" data-secret="' + esc(m.name) + '" data-file="' + esc(f.name) + '">'
        + '<td class="name"><span class="key">' + esc(f.name) + "</span></td><td class=\"kind\">" + esc(tr("secrets.kind.file")) + "</td>"
        + '<td class="state">' + presentPill(f.present, tr(f.present ? "secrets.present" : "secrets.missing")) + "</td>"
        + '<td class="fp mono">' + esc(f.fingerprint) + '</td><td class="ver"></td>'
        + '<td class="act">' + dropzoneHtml(m.name, f.name, f.present) + "</td></tr>";
    });
    return h;
  }
  /** 접히는 행 하나 (7절). 색 = 상태, 글리프 + 글자로 한 번 더. 머리의 버튼은 여닫지 않는다. */
  function srowHtml(key, st, head, extra, bodyHtml, forceOpen) {
    var open = forceOpen || rowOpen(st, loadRowMemory()[state.store.repo + "/" + key]);
    return '<details class="srow" data-row="' + key + '" data-state="' + st + '"' + (open ? " open" : "") + ">"
      + '<summary><span class="g" aria-hidden="true">' + ROW_GLYPH[st] + '</span><span class="t">' + esc(tr("row." + key)) + "</span>"
      + '<span class="sr-state">' + esc(tr("row.state." + st)) + "</span>"
      + '<span class="n">' + head + "</span>" + (extra ? '<span class="spacer"></span>' + extra : "") + "</summary>"
      + '<div class="srow-body">' + bodyHtml + "</div></details>";
  }
  /** 관문을 지난 뒤의 본문 — 해시가 고른 화면 하나(워크플랜 §3.2). */
  function storeBodyHtml() {
    if (state.store.sub === "status") return storeScreenHtml();
    if (state.store.sub === "version") return versionPageHtml();
    return versionListHtml();
  }
  /** 화면 머리 한 줄 — 언제 받았는지 · 새로고침. `extra` 는 그 화면만의 단추다. */
  function storeHeadHtml(extra) {
    return '<div class="s-h store-head"><span class="sub" data-tick="updated" data-from="' + esc(state.store.loadedAt != null ? new Date(state.store.loadedAt).toISOString() : "") + '"></span>'
      + '<span class="spacer"></span>' + (extra || "")
      + '<button type="button" class="btn" data-store-refresh>' + esc(tr("store.refresh")) + "</button></div>";
  }
  /** 요약 띠(§12) — 칩 넷, 누르면 상태 화면으로. 빨간 것이 있으면 띠가 빨갛다. */
  function statusStripHtml() {
    var m = statusStripModel({
      doc: state.store.doc, items: secretsItems(), release: releaseDoc(), profile: currentProfile(),
      fetchError: state.store.fetchError, nowMs: now(), tzName: tz()
    }, L());
    var chips = m.chips.map(function (chip) {
      // 칩은 한 줄이다 — 긴 버전 이름은 말줄임하고 전문은 title(폰에서 칩이 여러 줄 덩어리가 되지 않게)
      return '<span class="vchip ' + chip.tone + '" data-chip="' + esc(chip.code) + '" title="' + esc((chip.label ? chip.label + " " : "") + chip.text) + '">'
        + '<span class="g" aria-hidden="true">' + ROW_GLYPH[chip.tone] + "</span>"
        + (chip.label ? "<b>" + esc(chip.label) + "</b> " : "") + '<span class="vc-t">' + esc(chip.text) + "</span></span>";
    }).join("");
    return '<a class="vstrip ' + m.tone + '" href="' + esc(storeHash(state.store.repo, "status")) + '" data-strip="' + esc(m.tone) + '">'
      + chips + '<span class="spacer"></span><span class="btn" data-strip-detail>' + esc(tr("vstrip.detail")) + "</span></a>";
  }
  /** W1 버전 목록 — 스토어 탭의 첫 화면(§3.2). 행 넷은 상태 화면으로 옮겼다. */
  function versionListHtml() {
    var lang = L(), n = now();
    var m = versionListModel(state.store.versions, lang, n);
    var h = storeHeadHtml("");
    h += statusStripHtml();
    var live = m.live.known ? tr("version.list.live_line", { ios: m.live.ios || DASH, android: m.live.android || DASH }) : tr("version.list.live_unknown");
    var can = state.admin && !m.creating && state.store.versionsStatus !== 404;
    var why = !state.admin ? tr("version.list.new_hint.admin") : m.creating ? tr("version.list.new_hint.creating") : "";
    h += '<div class="s-h vhead"><span class="t">' + esc(tr("version.list.title")) + '</span><span class="n">' + esc(live) + "</span>"
      + '<span class="spacer"></span><button type="button" class="btn primary" data-version-new' + (can ? "" : ' disabled title="' + esc(why) + '"') + ">+ " + esc(tr("version.list.new")) + "</button></div>";
    if (state.store.versionsStatus === 404) return h + '<p class="empty">' + esc(tr("version.list.na")) + "</p>";
    if (state.store.versions == null) return h + '<p class="empty">' + esc(tr("store.loading")) + "</p>";
    h += '<div class="vrows">';
    m.drafts.forEach(function (row) { h += versionRowHtml(row); });
    if (!m.drafts.length) h += '<p class="empty" data-no-drafts>' + esc(tr("version.list.none")) + "</p>";
    if (m.live.known) {
      h += '<div class="vrow live" data-vrow="live"><span class="g" aria-hidden="true">' + ROW_GLYPH.ok + "</span>"
        + '<span class="vt"><b>' + esc(m.live.title) + '</b> <span class="pill v-ok">' + esc(tr("version.list.live")) + "</span></span>"
        + '<span class="vn">' + esc(m.live.fromPlanJob != null ? tr("version.list.from_plan", { id: m.live.fromPlanJob }) : "") + "</span></div>";
    }
    m.history.forEach(function (row) {
      h += '<div class="vrow old" data-vrow="' + esc(String(row.id)) + '"><span class="g" aria-hidden="true">·</span>'
        + '<span class="vt"><b>' + esc(row.title) + "</b></span>"
        + '<span class="vn">' + esc([row.submittedAt ? tr("version.row.submitted", { clock: fmtClock(row.submittedAt, tz(), n) }) : "",
          row.reviewJobId != null ? tr("version.row.review_job", { id: row.reviewJobId }) : ""].filter(Boolean).join(" · ")) + "</span></div>";
    });
    h += "</div>";
    if (m.ttlHours != null) h += '<p class="sub">' + esc(tr("version.list.ttl", { n: m.ttlHours })) + "</p>";
    h += '<p class="sub policy">' + esc(tr("store.policy")) + "</p>";
    return h;
  }
  function versionRowHtml(row) {
    var open = '<a class="btn" href="' + esc(storeHash(state.store.repo, "version", row.id)) + '" data-version-open="' + esc(String(row.id)) + '">' + esc(tr("version.row.open")) + "</a>";
    var retry = row.canRetry ? '<button type="button" class="btn" data-version-retry="' + esc(String(row.id)) + '"' + (state.admin ? "" : " disabled") + ">" + esc(tr("version.row.retry")) + "</button>" : "";
    // 못 누르는 이유는 `notes` 가 이미 글자로 말한다 — title 은 마우스에게만 있는 설명이라 거기에만
    // 두면 키보드·스크린 리더 쓰는 사람은 이유를 못 본다(C 단계 격리 검증 1).
    var why = row.discardWhy || (state.admin ? null : tr("version.list.new_hint.admin"));
    var discard = '<button type="button" class="btn danger" data-version-discard="' + esc(String(row.id)) + '"'
      + (state.admin && row.canDiscard ? "" : ' disabled' + (why ? ' title="' + esc(why) + '"' : "")) + ">" + esc(tr("version.row.discard")) + "</button>";
    return '<div class="vrow draft' + (row.expired ? " expired" : "") + '" data-vrow="' + esc(String(row.id)) + '" data-state="' + esc(row.state) + '"'
      + (row.deleting ? ' data-deleting="1"' : "") + ">"
      + '<span class="g" aria-hidden="true">' + (row.deleting ? "⌫" : row.state === "failed" ? "✗" : "✎") + "</span>"
      + '<span class="vt"><b>' + esc(row.title) + '</b> <span class="pill v-' + row.tone + '">' + esc(row.pill) + "</span></span>"
      + '<span class="vn">' + esc(row.notes.join(" · ")) + "</span>"
      + '<span class="va">' + open + retry + discard + "</span></div>";
  }
  /** W3 버전 페이지 — 이름 · 상태 · **이전 버전 값으로 채워진 편집 칸** 두 절(§3.2 · R6) ·
      「출시 예약」 영역(M5s §4.5) · 본문 끝의 바텀시트(§4 · R10). 출시를 요청하는 버튼은 그
      영역(`[data-golive-sheet]`) 안에만 있다(결정 216 · 218). 롤아웃 버튼은 어디에도 없다. */
  function versionPageHtml() {
    var v = state.store.version, lang = L(), n = now();
    var back = '<a class="btn" href="' + esc(storeHash(state.store.repo, "versions")) + '" data-version-back>' + esc(tr("version.page.back")) + "</a>";
    var h = storeHeadHtml(back);
    if (v == null) {
      return h + '<p class="empty">' + esc(state.store.versionStatus == null ? tr("store.loading")
        : tr("version.page.not_found", { id: state.store.versionId, detail: state.store.versionError || DASH })) + "</p>";
    }
    var row = versionRowModel(v, lang, n);
    var m = versionPageModel(versionEditCtx(), lang);
    // 시트가 가리지 않도록 비워 두는 아래 여백은 **이 상자**가 든다(§17-3). 예전에는
    // `[data-store-body]` 에 패딩을 줬는데, sticky 의 담는 상자는 부모의 **content box** 라
    // 시트가 그 패딩 안으로 못 내려가고, 페이지 맨 아래에서 화면 밖으로 밀려났다.
    h += '<div class="vmain" data-version-main>';
    h += '<div class="s-h vhead"><span class="t">' + esc(row.title) + '</span><span class="pill v-' + row.tone + '">' + esc(row.pill) + "</span>"
      + '<span class="n" data-version-notes>' + esc(row.notes.join(" · ")) + "</span></div>";
    if (row.state === "creating") h += '<p class="banner info" data-version-creating>' + esc(tr("version.row.creating", { id: row.createJobId != null ? row.createJobId : DASH })) + "</p>";
    if (row.error) h += '<p class="banner bad" data-version-error>' + esc(tr("version.row.error", { detail: String(row.error).slice(0, 200) })) + "</p>";
    h += versionEditHeadHtml(m, n);
    h += '<div class="stores" data-version-edit>'
      + m.sections.map(function (s) { return versionSectionHtml(s, m, versionReadOnlyCtx(v, s.platform)); }).join("")
      + "</div>";
    h += '<dl class="kv" data-version-kv>'
      + "<dt>" + esc(tr("version.page.state")) + "</dt><dd>" + esc(row.pill) + "</dd>"
      + "<dt>" + esc(tr("version.page.by")) + "</dt><dd>" + esc(v.created_by || DASH) + "</dd>"
      + "<dt>" + esc(tr("version.page.created")) + "</dt><dd>" + esc(v.created_at ? fmtClock(v.created_at, tz(), n) : DASH) + "</dd>"
      + "<dt>" + esc(tr("version.page.expires")) + "</dt><dd>" + esc(v.expires_at ? fmtClock(v.expires_at, tz(), n) : DASH) + "</dd>"
      + "</dl>";
    h += goliveSheetHtml(v, n);
    h += '<p class="sub policy">' + esc(tr("store.policy")) + "</p>";
    h += "</div>";   // /.vmain — 아래 여백은 여기서 끝난다
    // 바텀시트는 본문의 **마지막 자식**이다 — sticky 의 담는 상자가 본문 전체여야 스크롤 내내
    // 화면 아래에 붙어 있는다(§4.2). 시트를 감싸는 div 를 두면 그 div 안에서만 붙는다.
    h += sheetHtml(m);
    return h;
  }
  // ── 출시 예약 영역(M5s §4.5) ──
  /** 이 버전의 출시 예약 폼 — 버전이 바뀌면 새로 만든다. 친 번호와 시각은 state 에만 산다. */
  function goliveForm() {
    var g = state.store.golive;
    if (!g || g.versionId !== state.store.versionId) {
      g = state.store.golive = { versionId: state.store.versionId, open: false, planJob: null,
        platform: null, when: "now", at: "", typed: "", sending: false };
    }
    return g;
  }
  function goliveCtx(v) {
    var profile = currentProfile(), repo = state.store.repo;
    return { version: v, release: v && v.release && typeof v.release === "object" ? v.release : {}, profile: profile,
      form: goliveForm(), admin: state.admin, token: !!state.token, maxAge: profile.plan_max_age_minutes,
      // M19 결정 809 — admin 이거나 whoami `release` 에 이 저장소가 있으면 보낼 수 있다. 모르면(null) 거짓
      repo: repo, canRelease: goliveCanRelease(state.admin, state.release, repo) };
  }
  /**
   * 「출시 예약」 영역 — 버전 페이지의 한 절이다(시트를 덮는 대화상자가 아니다). 출시를 요청하는
   * 버튼은 여기 안에만 있고 모두 `data-golive` 를 단다 — 금지 버튼 가드는 `[data-golive]` 이면서
   * 이 영역 안에 있을 때만 봐준다(결정 218).
   */
  function goliveSheetHtml(v, nowMs) {
    var m = goliveModel(goliveCtx(v), L()), form = goliveForm();
    var h = '<section class="golive" data-golive-sheet data-open="' + (form.open ? "1" : "0") + '" aria-label="' + esc(tr("golive.title")) + '">';
    h += '<div class="s-h"><span class="t">' + esc(tr("golive.title")) + '</span><span class="n" data-golive-state>' + esc(m.stateText) + "</span>"
      + '<span class="spacer"></span>';
    if (form.open) h += '<button type="button" class="btn" data-golive="close">' + esc(tr("golive.close")) + "</button>";
    else h += '<button type="button" class="btn" data-golive="open"' + (m.canOpen ? "" : " disabled") + ">" + esc(tr("golive.open")) + "</button>";
    h += "</div>";
    if (!form.open && m.openWhy) h += '<p class="sub" data-golive-why-closed>' + esc(m.openWhy) + "</p>";
    if (form.open) {
      h += '<div class="golive-body" data-golive-body>';
      h += '<p class="sub" data-golive-plan="' + esc(m.plan.state) + '">' + esc(m.plan.text) + "</p>";
      h += '<fieldset class="golive-f"><legend>' + esc(tr("golive.field.platform")) + "</legend>"
        + m.choices.map(function (x) {
          return '<label class="ck"><input type="radio" name="golive-platform" id="golive-platform-' + x.value + '" data-golive-platform="' + x.value + '"'
            + (m.platform === x.value ? " checked" : "") + (x.enabled ? "" : " disabled") + "> " + esc(tr("golive.platform." + x.value)) + "</label>";
        }).join("") + "</fieldset>";
      h += '<fieldset class="golive-f"><legend>' + esc(tr("golive.field.when")) + "</legend>"
        + ["now", "at"].map(function (w) {
          return '<label class="ck"><input type="radio" name="golive-when" id="golive-when-' + w + '" data-golive-when="' + w + '"' + (form.when === w ? " checked" : "") + "> " + esc(tr("golive.when." + w)) + "</label>";
        }).join("")
        + ' <input type="datetime-local" id="golive-at" data-golive-at value="' + esc(form.at || "") + '"' + (form.when === "at" ? "" : " disabled") + ' aria-label="' + esc(tr("golive.when.at")) + '">'
        + '<span class="sub">' + esc(tr("golive.at_hint")) + "</span></fieldset>";
      h += '<div class="golive-f"><label for="golive-n">' + esc(tr("golive.field.n")) + "</label> "
        + '<input type="text" id="golive-n" data-golive-n inputmode="numeric" autocomplete="off" spellcheck="false" value="' + esc(form.typed || "") + '">'
        + '<span class="sub">' + esc(tr("golive.n_hint")) + "</span></div>";
      h += '<div class="golive-go"><button type="button" class="btn primary" data-golive="go"' + (m.can && !form.sending ? "" : " disabled") + ">" + esc(m.goLabel) + "</button>"
        + '<span class="sub" data-golive-why>' + esc(m.why || "") + "</span></div>";
      h += "</div>";
    }
    // 예약 목록과 마지막 결과는 접혀 있어도 보인다 — 걸어 둔 것은 늘 눈에 띄어야 한다
    h += '<div class="golive-live" data-golive-live><span class="t">' + esc(tr("golive.live.title")) + "</span>";
    if (!m.live.length) h += '<p class="sub">' + esc(tr("golive.live.none")) + "</p>";
    else h += "<ul class=\"plain\">" + m.live.map(function (r) {
      var when = r.not_before ? fmtClock(r.not_before, tz(), nowMs) : tr("golive.when.now");
      return '<li data-golive-row="' + esc(String(r.job_id)) + '">' + esc(tr("golive.live.row", { id: r.job_id, state: stateWord(r.state, L()), clock: when,
          names: tr("golive.platform." + (r.platform || "both")), n: r.confirm_build_number || DASH }))
        + ' <button type="button" class="btn" data-golive="cancel" data-golive-job="' + esc(String(r.job_id)) + '"' + (state.token ? "" : " disabled") + ">" + esc(tr("golive.live.cancel")) + "</button></li>";
    }).join("") + "</ul>";
    h += "</div>";
    if (m.result) {
      h += '<div class="golive-result" data-golive-result><span class="t">' + esc(tr("golive.result.title", { id: m.result.jobId })) + "</span> "
        + m.result.rows.map(function (r) {
          return '<span class="pill v-' + esc(r.tone) + '" data-golive-result-platform="' + esc(r.platform) + '" data-golive-word="' + esc(r.word) + '"'
            + (r.raw ? ' title="' + esc(r.raw) + '"' : "") + ">" + esc(r.text) + "</span>";
        }).join(" ");
      if (m.result.login) h += '<p class="banner warn" data-golive-login>' + esc(tr("golive.login")) + "</p>";
      h += "</div>";
    }
    return h + "</section>";
  }
  /** 영역을 열면 읽기 전용 plan 을 먼저 돌린다(M5s §4.5). 닫으면 친 번호와 시각을 잊는다. */
  function goliveOpen() {
    var form = goliveForm(), v = state.store.version, api = storeApi();
    if (!v || typeof api.golive !== "function") return;
    var m = goliveModel(goliveCtx(v), L());
    if (!m.canOpen) return;
    form.open = true; form.typed = ""; form.at = ""; form.when = "now"; form.planJob = null;
    renderStore();
    api.golive(state.store.repo, m.planBody).then(function (res) {
      if (!res.ok) { toast(storeErrorDetail(res)); return; }
      form.planJob = res.body && res.body.job_id != null ? res.body.job_id : null;
      return loadVersion().then(function () { renderStore(); });
    }).catch(function () { toast(tr("store.load_failed", { repo: state.store.repo, detail: "golive" })); });
  }
  function goliveGo() {
    var form = goliveForm(), v = state.store.version, api = storeApi();
    var m = goliveModel(goliveCtx(v), L());
    if (!m.can || form.sending) return;
    form.sending = true;
    renderStore();
    api.golive(state.store.repo, m.body).then(function (res) {
      form.sending = false;
      if (!res.ok) {
        toast(storeErrorDetail(res));
        var act = goliveRefusalAction(res.status);
        if (act === "forget") tokenRejectedFor(res);
        // 403 은 출시 권한이 없다는 답이다 — 로그인은 두고 권한을 다시 읽어 보내기를 닫는다(M19 결정 809 · 824).
        // 다시 읽기 전에 먼저 닫는다 — 그 whoami 가 네트워크에서 실패해도 옛 권한으로 켜지지 않는다(모르면 거짓)
        if (act === "reread") { state.release = null; renderStore(); }
        var reread = act === "reread" && state.token ? verifyToken(state.token, true) : null;
        return Promise.resolve(reread).then(function () { return loadVersion(); }).then(function () { renderStore(); });
      }
      toast(tr("golive.sent", { id: res.body.job_id, state: stateWord(res.body.state, L()) }));
      form.typed = ""; form.open = false;
      return loadVersion().then(function () { renderStore(); });
    }).catch(function () { form.sending = false; renderStore(); });
  }
  /** 치는 동안에는 영역을 다시 그리지 않는다 — 보내기 버튼과 이유 한 줄만 제자리에서 고친다. */
  function renderGoliveState() {
    var v = state.store.version, sec = $("[data-golive-sheet]");
    if (!v || !sec) return;
    var m = goliveModel(goliveCtx(v), L()), go = sec.querySelector('[data-golive="go"]'), why = sec.querySelector("[data-golive-why]");
    if (go) { go.disabled = !(m.can && !goliveForm().sending); go.textContent = m.goLabel; }
    if (why) why.textContent = m.why || "";
  }
  function goliveCancel(id) {
    var api = storeApi();
    if (typeof api.cancelJob !== "function") return;
    api.cancelJob(id).then(function (res) {
      if (!res.ok) { toast(storeErrorDetail(res)); return; }
      toast(tr("golive.cancelled", { id: id }));
      return loadVersion().then(function () { renderStore(); });
    });
  }
  /** 파일 폴백 — 프리필이 그 칸을 모를 때 쓰는 `store/` 값(«파일에서» · AC-C5). 릴리스 노트는
      미리보기 줄이 아니라 파일 하나라, 두 스토어에 같은 원문을 넣는다(항목 12·18). */
  function versionFileFields() {
    var listing = state.store.listing, f = listingFields(listing);
    var notes = listing && listing.release_notes && typeof listing.release_notes === "object" ? listing.release_notes : null;
    var text = notes && typeof notes.text === "string" ? notes.text : null;
    if (text != null) {
      Object.keys(PREFILL_KEYS).forEach(function (p) { if (typeof f[p].whats_new !== "string") f[p].whats_new = text; });
    }
    return f;
  }
  /** 이 브라우저의 편집 상태 — 버전이 바뀌면 새로 만든다. 문안은 state 에만 산다. */
  function versionEdits() {
    var ve = state.store.vedit;
    if (!ve || ve.id !== state.store.versionId) {
      ve = state.store.vedit = { id: state.store.versionId, typed: {}, dirty: {}, sending: {},
        sendingBody: null, remote: {}, save: { state: "idle", at: null, detail: null }, timer: null };
    }
    return ve;
  }
  function discardVersionEdits() {
    var ve = state.store.vedit;
    if (ve && ve.timer) clearTimeout(ve.timer);
    state.store.vedit = null;
  }
  function versionEditCtx() {
    var ve = versionEdits();
    return { version: state.store.version, file: versionFileFields(), typed: ve.typed, remote: ve.remote, admin: state.admin };
  }
  /** 읽기 전용 두 그룹(빌드·출시 설정 / 심사 정보·앱 콘텐츠)이 쓰는 형편. 값은 이 버전의 행과
      상세가 실어 준 릴리스 보기에서만 온다 — 이 화면은 빌드 번호를 지어내지 않는다. */
  function versionReadOnlyCtx(v, platform) {
    var lang = L(), n = now();
    var rel = v.release && typeof v.release === "object" ? v.release : {};
    var rpDoc = planEntryDoc(rel.review && rel.review.plan) || {};
    var observed = rpDoc.observed && typeof rpDoc.observed === "object" ? rpDoc.observed : {};
    var strip = versionStrip(rel, state.store.listing, currentProfile(), lang, tz(), n);
    return {
      strip: Object.assign({}, strip, { version: v[platform + "_version"] || strip.version }),
      observed: observed,
      autoRelease: typeof observed.auto_release === "boolean" ? observed.auto_release : null,
      reviewInfo: reviewInfoModel(secretsItems())
    };
  }
  /** 머리 한 줄 — «이전 버전 값으로 채워져 있습니다» · 프리필 출처 · 자동 저장 배지 · 읽기 전용
      이유 · 다른 곳에서 바뀐 칸 알림(E8). */
  function versionEditHeadHtml(m, nowMs) {
    var badge = saveBadge(versionEdits().save, L(), nowMs);
    var h = '<div class="s-h vedit-head"><span class="t" data-edit-head>' + esc(m.headText) + "</span>";
    h += '<span class="n" data-prefill-source>' + esc(m.prefillSource ? tr("version.edit.prefill_from", { source: m.prefillSource })
      : m.hasPrefill ? tr("version.edit.prefill_unknown") : tr("version.edit.no_prefill")) + "</span>";
    h += '<span class="spacer"></span><span data-save-slot>' + versionSaveBadgeHtml(badge) + "</span></div>";
    if (m.readOnly) h += '<p class="banner info" data-version-readonly="' + esc(m.readOnly) + '">' + esc(m.readOnlyText) + "</p>";
    h += '<p class="banner warn" data-version-remote' + (m.remote > 0 ? "" : " hidden") + ">"
      + esc(tr("version.edit.remote_notice", { n: m.remote })) + "</p>";
    return h;
  }
  function versionSaveBadgeHtml(badge) {
    var tick = badge.at ? ' data-tick="saved" data-from="' + esc(badge.at) + '"' : "";
    return '<span class="savebadge ' + badge.state + '" data-save-state="' + badge.state + '"><span class="txt"' + tick + ' title="' + esc(badge.text) + '">' + esc(badge.text) + "</span>"
      + (badge.retry ? ' <button type="button" class="btn" data-listing-retry>' + esc(tr("version.edit.save.retry")) + "</button>" : "") + "</span>";
  }
  function versionChipsHtml(f) {
    return (f.changed ? '<span class="chip changed" data-field-changed>' + esc(tr("version.edit.changed")) + "</span>" : "")
      + (f.remote ? '<span class="chip remote" data-field-remote>' + esc(tr("version.edit.remote")) + "</span>" : "");
  }
  /** 문안 칸 하나 — 이름 · 칩 · 입력칸 · 출처 · 카운터 · 되돌리기. id 는 `f-<플랫폼>-<키>` 라
      바텀시트의 «남은 것» 이 나중에 그대로 가리킬 수 있다(§4.1). */
  function versionFieldHtml(f, m) {
    var ro = !m.editable;
    var common = ' id="' + esc(f.id) + '" data-listing-field="' + esc(f.platform + "." + f.key) + '" spellcheck="false" autocomplete="off"' + (ro ? " readonly" : "");
    var input = f.multiline
      ? "<textarea" + common + ' rows="' + (f.key === "description" || f.key === "full_description" ? 6 : 3) + '">' + esc(f.value) + "</textarea>"
      : '<input type="text"' + common + ' value="' + esc(f.value) + '">';
    return '<div class="fld ed" data-field="' + esc(f.platform + "." + f.key) + '" data-source="' + esc(f.source) + '"' + (f.changed ? ' data-changed="1"' : "") + ">"
      + '<span class="fl"><label for="' + esc(f.id) + '">' + esc(f.label) + '</label><span class="fchips" data-field-chips>' + versionChipsHtml(f) + "</span></span>"
      + '<span class="val">' + input + '<span class="src" data-field-source>' + esc(f.sourceText) + "</span></span>"
      + '<span class="fa">' + counterHtml(f.counter)
      + '<button type="button" class="btn link" data-field-revert="' + esc(f.platform + "." + f.key) + '"' + (ro || !f.canRevert ? " disabled" : "") + ">"
      + esc(tr("version.edit.revert")) + "</button></span></div>";
  }
  /** 스토어 절 하나 — 심사 패널과 **같은 그룹 차례**(항목 15)인데 문안만 편집 칸이다.
      스크린샷 · 그래픽은 보기만이고(Q8) 빌드 · 심사 정보 두 그룹은 같은 코드를 쓴다. */
  function versionSectionHtml(section, m, roCtx) {
    var platform = section.platform, ios = platform === "ios";
    // `tabindex="-1"` — «남은 것» 의 `graphics_missing` 이 이 상자를 가리킨다. 없으면
    // `focusAnchor` 가 스크롤만 하고 포커스는 그대로라, 키보드는 그 자리로 따라오지 않는다(§17-10).
    var group = function (key, inner) {
      return '<div class="grp" data-group="' + key + '" tabindex="-1"><h4>' + esc(tr("review.group." + key)) + "</h4>" + inner + "</div>";
    };
    var h = '<section class="ssec" data-platform="' + platform + '" aria-label="' + esc(section.label) + '">'
      + '<h3><span>' + esc(section.label) + "</span>"
      + (section.version ? '<span class="pill v-new" data-section-version title="' + esc(section.version) + '">' + esc(section.version) + "</span>" : "") + "</h3>";
    var shots = screenshotGroups(state.store.listing)[platform];
    h += group(ios ? "screenshots" : "graphics",
      '<p class="sub">' + esc(tr("review.screenshots.count", { n: shots.length }))
      + ' <span class="chip ' + (section.screenshots.state === "same" ? "same" : "unknown") + '" data-shots-mark="' + section.screenshots.state + '">' + esc(section.screenshots.text) + "</span></p>"
      + screenshotsHtml(shots, []) + '<p class="sub">' + esc(tr("version.edit.screenshots.readonly")) + "</p>");
    section.groups.forEach(function (g) {
      h += group(g.key, g.fields.map(function (f) { return versionFieldHtml(f, m); }).join(""));
    });
    h += group(ios ? "build" : "release", buildGroupInnerHtml(platform, roCtx));
    h += group(ios ? "review_info" : "app_content", infoGroupInnerHtml(platform, roCtx));
    return h + "</section>";
  }
  /**
   * 치는 동안에는 innerHTML 을 갈아 끼우지 않는다 — 칩 · 출처 · 카운터 · 되돌리기 · 저장 배지만
   * 제자리에서 고친다. 입력칸의 값은 손대지 않는다(커서가 튀지 않는다).
   */
  function renderVersionEditState() {
    var body = $("[data-store-body]");
    if (!body || state.view !== "store" || state.store.sub !== "version" || state.store.screen !== "store") return;
    var lang = L(), n = now();
    var m = versionPageModel(versionEditCtx(), lang);
    var fields = {};
    m.sections.forEach(function (s) {
      s.groups.forEach(function (g) { g.fields.forEach(function (f) { fields[f.platform + "." + f.key] = f; }); });
    });
    $$("[data-version-edit] [data-field]", body).forEach(function (el) {
      var f = fields[el.getAttribute("data-field")];
      if (!f) return;
      el.setAttribute("data-source", f.source);
      if (f.changed) el.setAttribute("data-changed", "1"); else el.removeAttribute("data-changed");
      var chips = el.querySelector("[data-field-chips]");
      if (chips) chips.innerHTML = versionChipsHtml(f);
      var src = el.querySelector("[data-field-source]");
      if (src) src.textContent = f.sourceText;
      var cnt = el.querySelector(".counter");
      if (cnt) { cnt.textContent = f.counter.text; cnt.className = "counter " + f.counter.tone; cnt.title = f.counter.text; }
      var rev = el.querySelector("[data-field-revert]");
      if (rev) rev.disabled = !m.editable || !f.canRevert;
      var box = el.querySelector("[data-listing-field]");
      if (box) box.readOnly = !m.editable;
    });
    var head = body.querySelector("[data-edit-head]");
    if (head) head.textContent = m.headText;
    var warn = body.querySelector("[data-version-remote]");
    if (warn) { warn.hidden = m.remote === 0; warn.textContent = tr("version.edit.remote_notice", { n: m.remote }); }
    var slot = body.querySelector("[data-save-slot]");
    if (slot) slot.innerHTML = versionSaveBadgeHtml(saveBadge(versionEdits().save, lang, n));
    renderSheetState();   // 상한을 넘긴 칸은 시트의 «남은 것» 이기도 하다(E9)
  }
  /** 칸 하나를 쳤다 — 값은 state 에 남기고(저장이 실패해도 화면에 남는다 · E7) 800 ms 뒤에 그
      키만 보낸다. 이어서 다른 칸을 고치면 한 번에 묶여 나간다. */
  function listingFieldTyped(fieldId, value) {
    var at = fieldId.indexOf("."), platform = fieldId.slice(0, at), key = fieldId.slice(at + 1);
    if (!PREFILL_KEYS[platform] || PREFILL_KEYS[platform].indexOf(key) < 0) return;
    var ve = versionEdits();
    if (!ve.typed[platform]) ve.typed[platform] = {};
    ve.typed[platform][key] = value;
    ve.dirty[fieldId] = true;
    delete ve.remote[fieldId];   // 내가 이 칸을 고쳤다 — 마지막 저장이 이긴다(E8)
    renderVersionEditState();
    scheduleListingSave();
  }
  function scheduleListingSave() {
    var ve = versionEdits();
    if (ve.timer) clearTimeout(ve.timer);
    ve.timer = setTimeout(function () { ve.timer = null; flushListingSave(); }, VERSION_SAVE_DEBOUNCE_MS);
  }
  /**
   * 자동 저장 — **바뀐 키만** `PUT …/release/versions/<id>/listing` 으로. 앞의 저장이 아직
   * 안 끝났으면 기다렸다가 남은 것을 다시 보낸다. 실패하면 그 키들은 «보낼 것» 으로 남아
   * «다시 저장» 이 같은 몸통을 다시 보내고, 친 글은 화면에 그대로 있다(E7).
   */
  function flushListingSave() {
    var ve = versionEdits(), repo = state.store.repo, id = state.store.versionId;
    if (ve.sendingBody || repo == null || id == null) return;
    var body = listingPutBody(ve.typed, ve.dirty);
    if (body == null) return;
    ve.sendingBody = body; ve.sending = ve.dirty; ve.dirty = {};
    ve.save = { state: "saving", at: null, detail: null };
    renderVersionEditState();
    storeApi().versionListing(repo, id, body).then(function (res) {
      if (state.store.versionId !== id || state.store.vedit !== ve) return;
      ve.sendingBody = null;
      if (res.ok) {
        applySavedListing(ve, res.body);
        ve.sending = {};
        ve.save = { state: "saved", at: nowIso(), detail: null };
      } else {
        Object.keys(ve.sending).forEach(function (k) { ve.dirty[k] = true; });
        ve.sending = {};
        ve.save = { state: "failed", at: null, detail: refusalText(res, L()) };
        if (res.status === 401 || res.status === 403) tokenRejectedFor(res);
      }
      renderVersionEditState();
      if (Object.keys(ve.dirty).length && res.ok) scheduleListingSave();
    }).catch(function () {
      if (state.store.vedit !== ve) return;
      ve.sendingBody = null;
      Object.keys(ve.sending).forEach(function (k) { ve.dirty[k] = true; });
      ve.sending = {};
      ve.save = { state: "failed", at: null, detail: tr("version.edit.save.network") };
      renderVersionEditState();
    });
  }
  /** 서버가 되돌려 준 편집본 · diff 로 상세를 갱신한다 — 다음 폴링까지 기다리지 않는다. */
  function applySavedListing(ve, out) {
    var v = state.store.version;
    var doc = out && typeof out === "object" ? out : {};
    var edited = doc.edited && typeof doc.edited === "object" ? doc.edited : null;
    ve.seen = edited;
    Object.keys(ve.remote).forEach(function (k) { delete ve.remote[k]; });
    if (!v) return;
    v.edited = edited;
    v.has_edits = edited != null;
    if (doc.diff && typeof doc.diff === "object") {
      v.diff = doc.diff;
      v.changed = Array.isArray(doc.diff.fields) ? doc.diff.fields.length : 0;
    }
    if (doc.last_edit_at !== undefined) v.last_edit_at = doc.last_edit_at;
    if (typeof doc.state === "string") v.state = doc.state;
  }
  /** «되돌리기» — 이전 버전 값(없으면 빈 값)으로 되돌리고 곧바로 저장한다. 저장이 끝나면 그 칸은
      이전 버전과 같아져 diff 에서 빠진다(E10). */
  function revertListingField(fieldId) {
    var at = fieldId.indexOf("."), platform = fieldId.slice(0, at), key = fieldId.slice(at + 1);
    if (!PREFILL_KEYS[platform] || PREFILL_KEYS[platform].indexOf(key) < 0) return;
    var ve = versionEdits(), v = state.store.version || {};
    var base = listingPart(v.prefill, platform)[key];
    var value = typeof base === "string" ? base : "";
    if (!ve.typed[platform]) ve.typed[platform] = {};
    ve.typed[platform][key] = value;
    ve.dirty[fieldId] = true;
    delete ve.remote[fieldId];
    var box = $("#f-" + platform + "-" + key);
    if (box) box.value = value;
    if (ve.timer) { clearTimeout(ve.timer); ve.timer = null; }
    renderVersionEditState();
    flushListingSave();
  }
  // ── 바텀시트 — 진행 · 남은 것 · 심사 제출 (워크플랜 §4.2 · R8~R12) ──────────────────────
  //
  // 버전 페이지의 **마지막 자식**이라 스크롤해도 화면 아래에 붙어 있다(`position: sticky`).
  // 접힘/펼침은 저장소마다 기억한다. 그 밖의 선택(관리형 게시 · 친 N)은 절대 기억하지 않는다 —
  // 한 번의 확인이 다음 제출까지 넘어가면 안 된다(결정 3 · 항목 28).
  var SHEET_KEY = "rcm.sheet.";
  var SHEET_DRIVER_POLL_MS = 15000;   // 상세 5초보다 **느리게** — 이 라우트는 `--status` 를 돌린다
  var SHEET_LEFT_GLYPH = { bad: "✗", run: "▶", todo: "☐", warn: "!" };

  function sheetOpen() {
    var v = lsGet(SHEET_KEY + state.store.repo);
    return v == null ? true : v === "1";   // 처음엔 펼쳐 둔다 — 남은 것을 숨기지 않는다
  }
  function setSheetOpen(open) { lsSet(SHEET_KEY + state.store.repo, open ? "1" : "0"); }
  /** 소개 자료가 말하는 스토어별 그래픽 수. 아직 못 받았으면 null 이고 시트는 말하지 않는다. */
  function versionGraphics() {
    var listing = state.store.listing;
    if (!listing || state.store.listingStatus === 404) return { ios: null, android: null };
    var g = screenshotGroups(listing);
    return { ios: g.ios.length, android: g.android.length };
  }
  /** 시트가 보는 모든 것. 릴리스 보기는 **버전 상세가 실어 준 것**이다(따로 안 부른다 · §15). */
  function sheetCtx(page) {
    var v = state.store.version || {};
    var release = v.release && typeof v.release === "object" ? v.release : releaseDoc();
    var rv = state.store.review;
    return {
      version: v, release: release, repo: state.store.repo, profile: currentProfile(),
      driver: driverModel(), layers: release ? buildLayers(release.jobs, rowsById(state.status), L(), tz(), now()) : null,
      page: page || versionPageModel(versionEditCtx(), L()), graphics: versionGraphics(),
      choices: { platforms: rv.platforms, managed: rv.managed, listingFull: rv.listingFull, phased: rv.phased, nMode: state.store.nMode, typedN: rv.typedN },
      token: state.token, admin: state.admin, busy: state.store.busy, refusal: state.store.reviewCode,
      lang: L(), nowMs: now(), tzName: tz()
    };
  }
  function sheetNow(page) { return sheetModel(sheetCtx(page)); }
  function sheetBarHtml(m, cls) {
    var pct = isNum(m.pct) ? m.pct : null;
    return '<div class="pbar ' + cls + '" role="progressbar" aria-valuemin="0" aria-valuemax="100"'
      + (pct != null ? ' aria-valuenow="' + pct + '"' : ' data-basis="none"')
      + ' aria-valuetext="' + esc(m.head.statusLine) + '"><i data-fill="' + (pct != null ? pct : 0) + '"></i></div>';
  }
  function sheetLeftHtml(m) {
    if (!m.remaining.length) return '<p class="sub" data-sheet-none>' + esc(tr("sheet.nothing_left")) + "</p>";
    return m.remaining.map(function (r) {
      var fix = r.fix || {};
      return '<button type="button" class="ml ' + esc(r.severity) + '" data-sheet-fix="' + esc(r.code) + '"'
        + ' data-fix-anchor="' + esc(fix.anchor || "") + '" data-fix-route="' + esc(fix.route || "") + '"'
        + (fix.anchor || fix.route ? ' title="' + esc(tr("sheet.fix")) + '"' : " disabled")
        + '><span class="g" aria-hidden="true">' + (SHEET_LEFT_GLYPH[r.severity] || "·") + "</span><span>" + esc(r.text) + "</span></button>";
    }).join("");
  }
  function sheetDiffHtml(m) {
    var h = "";
    if (!m.diff.changed) h += '<p class="sub" data-sheet-diff-none>' + esc(m.diff.noneText) + "</p>";
    m.diff.fields.forEach(function (f) {
      h += '<div class="dl del" data-diff-old="' + esc(f.platform + "." + f.key) + '">' + esc(f.oldText) + "</div>"
        + '<div class="dl add" data-diff-new="' + esc(f.platform + "." + f.key) + '">' + esc(f.newText) + "</div>";
    });
    m.diff.screenshots.forEach(function (line) { h += '<div class="dl">' + esc(line) + "</div>"; });
    return h;
  }
  /** 제출 조건 — 체크박스 넷 · 관리형 게시 · 빌드 번호 토글과 칸. 심사 패널에서 옮겨 온 그대로다. */
  function sheetCondHtml(m) {
    var rv = state.store.review;
    var cb = function (name, key, checked, cls) {
      return '<label class="ck' + (cls ? " " + cls : "") + '"><input type="checkbox" data-review-check="' + name + '"' + (checked ? " checked" : "") + "> " + esc(tr(key)) + "</label>";
    };
    var h = '<div class="checks">'
      + cb("ios", "review.check.ios", rv.platforms.ios) + cb("android", "review.check.android", rv.platforms.android)
      + cb("full", "review.check.full", rv.listingFull) + cb("phased", "review.check.phased", rv.phased)
      + '<span id="sheet-managed" tabindex="-1">' + cb("managed", "review.check.managed", rv.managed === true, "managed" + (m.managedShown ? "" : " off")) + "</span>"
      + "</div>";
    h += nModeToggleHtml();
    if (m.nMode === "auto") {
      h += '<div class="nbox auto" id="sheet-n" tabindex="-1" data-n-auto><span class="lab">' + esc(tr("n.mode.label")) + '</span><span class="nval mono">' + esc(m.planN != null ? String(m.planN) : DASH) + "</span>"
        + '<span class="sub nfull">' + esc(m.planN != null ? tr("sheet.n_auto", { n: m.planN }) : tr("sheet.n_auto_unknown")) + "</span></div>";
    } else {
      h += '<div class="nbox" data-n-typed><label for="sheet-n">' + esc(tr("review.n_label")) + '</label><span class="sub">' + esc(m.planN != null ? tr("review.n_hint", { n: m.planN }) : tr("review.n_unknown")) + "</span>"
        + '<input id="sheet-n" type="text" inputmode="numeric" pattern="[0-9]*" autocomplete="off" value="' + esc(rv.typedN) + '" aria-describedby="sheet-n-state"><span id="sheet-n-state" class="nstate" data-n-state></span></div>';
    }
    return h;
  }
  function sheetResultHtml(m) {
    if (!m.result) return "";
    return '<div class="result ' + m.result.tone + '" data-sheet-result="' + esc(m.result.status) + '"><b>' + esc(tr("sheet.title.result")) + " · " + esc(m.result.status) + "</b>"
      + '<ul class="plain">' + m.result.platforms.map(function (p) { return "<li>" + esc(p.text) + "</li>"; }).join("") + "</ul>"
      + (m.result.extras.length ? '<p class="sub">' + esc(m.result.extras.join(" · ")) + "</p>" : "") + "</div>";
  }
  /** 시트 하나(W3 머리 · W4 · W5). 심사 제출만 한다 — 출시는 버전 페이지의 「출시 예약」
      영역에서 따로 요청하고, 롤아웃 버튼은 어떤 상태에도 없다. */
  function sheetHtml(page) {
    var m = sheetNow(page), open = sheetOpen();
    var busy = state.store.busy;
    var h = '<section class="sheet" id="release-sheet" data-sheet data-tone="' + esc(m.tone) + '" data-open="' + (open ? "1" : "0") + '"'
      + ' role="group" aria-label="' + esc(tr("sheet.aria")) + '">';
    h += '<div class="sh-head"><span class="grab" aria-hidden="true"></span>'
      + '<span class="ver" data-sheet-ver><span class="vt" title="' + esc(m.head.ver) + '">' + esc(m.head.ver) + '</span> <span class="pill v-' + esc(m.tone) + '" data-sheet-pill>' + esc(m.head.pill) + "</span></span>"
      + '<span class="st" data-sheet-status title="' + esc(m.head.statusLine) + '">' + esc(m.head.statusLine) + "</span>";
    // R8 — 도는 동안에는 접힌 한 줄에도 막대와 진행 정도가 보인다(줄여서라도)
    h += '<span class="mini" data-sheet-mini' + (m.head.live ? "" : " hidden") + ">" + sheetBarHtml(m, "thin")
      + '<span class="pct" data-sheet-pct>' + esc(isNum(m.pct) ? m.pct + "%" : DASH) + "</span></span>";
    if (!m.closed) {
      h += '<button type="button" class="btn primary" data-sheet-submit disabled>' + esc(tr(busy === "submit" ? "sheet.submitting" : "sheet.submit")) + "</button>";
    }
    h += '<button type="button" class="btn" data-sheet-toggle aria-expanded="' + (open ? "true" : "false") + '" aria-controls="sheet-body">'
      + esc(tr(open ? "sheet.collapse" : "sheet.expand")) + "</button></div>";
    h += '<div class="sh-body" id="sheet-body" data-sheet-body' + (open ? "" : " hidden") + ">";
    h += sheetBarHtml(m, "wide");
    h += '<div class="stages" id="sheet-stages" tabindex="-1" data-sheet-stages>'
      + m.stages.map(function (s) {
        return '<span class="chip-st ' + esc(s.state) + '" data-stage="' + esc(s.id) + '">' + esc(s.id) + " " + esc(s.label) + "</span>";
      }).join("") + "</div>";
    h += '<p class="sub" data-sheet-basis>' + esc([m.basis, m.now, m.elapsed, m.finishes].filter(Boolean).join(" · ")) + "</p>";
    h += '<div class="two"><div><div class="lab">' + esc(tr("sheet.title.left")) + '</div><div class="miss" data-sheet-left>' + sheetLeftHtml(m) + "</div></div>"
      + '<div><div class="lab">' + esc(tr("sheet.title.diff")) + '</div><div class="diffs" data-sheet-diff>' + sheetDiffHtml(m) + "</div></div></div>";
    if (!m.closed) {
      h += '<div class="lab">' + esc(tr("sheet.title.conditions")) + "</div>" + sheetCondHtml(m)
        + '<div class="actions"><span class="sub" data-sheet-reason></span>'
        + (state.store.reviewError ? '<span class="bad" data-sheet-error>' + esc(state.store.reviewError) + "</span>" : "") + "</div>";
    }
    h += '<p class="sub" data-sheet-sending><b>' + esc(tr("sheet.title.sending")) + "</b> " + esc(m.sending.join(" · ")) + "</p>";
    h += sheetResultHtml(m);
    h += '<p class="sub policy" data-sheet-policy>' + esc(m.policy) + "</p>";
    return h + "</div></section>";
  }
  /** 제출 버튼 · 이유 · N 상태만 제자리에서 — 타이핑마다 시트를 다시 그리지 않는다. */
  function renderSheetState() {
    var sheet = $("#release-sheet");
    if (!sheet) return;
    var m = sheetNow();
    var btn = sheet.querySelector("[data-sheet-submit]"), reason = sheet.querySelector("[data-sheet-reason]");
    if (btn) { btn.disabled = !m.canSubmit; btn.title = m.canSubmit ? "" : m.reasonText; }
    if (reason) reason.textContent = m.canSubmit ? "" : m.reasonText;
    var left = sheet.querySelector("[data-sheet-left]");
    if (left) left.innerHTML = sheetLeftHtml(m);
    var status = sheet.querySelector("[data-sheet-status]");
    if (status) { status.textContent = m.head.statusLine; status.title = m.head.statusLine; }
    var nState = sheet.querySelector("[data-n-state]");
    if (nState) {
      var typed = state.store.review.typedN;
      if (!typed) { nState.textContent = ""; nState.className = "nstate"; }
      else if (nMatches(typed, m.planN)) { nState.textContent = tr("review.n_ok", { n: m.planN }); nState.className = "nstate ok"; }
      else { nState.textContent = m.planN != null ? tr("review.n_mismatch", { n: m.planN }) : tr("review.n_unknown"); nState.className = "nstate bad"; }
    }
    var managed = sheet.querySelector("label.ck.managed");
    if (managed) managed.classList.toggle("off", !m.managedShown);
  }
  /** 남은 것 한 줄을 눌렀다 — 고치는 칸으로 스크롤하고 포커스를 준다(AC-D9). 다른 화면이면
      그리로 가고, 그 화면이 그려진 뒤에 같은 일을 한다. */
  function sheetGoFix(anchor, route) {
    if (route && location.hash !== route) {
      state.store.fixAnchor = anchor || null;
      location.hash = route;
      return;
    }
    focusAnchor(anchor);
  }
  function focusAnchor(anchor) {
    if (!anchor) return;
    var el;
    try { el = $(anchor, $("#store")); } catch (e) { el = null; }
    if (!el) return;
    if (typeof el.scrollIntoView === "function") el.scrollIntoView({ block: "center" });
    if (typeof el.focus === "function") el.focus({ preventScroll: true });
  }
  /**
   * 드라이버 상태를 **느리게** 받는다(§15 · 이 PR 의 결정): 상세 폴링은 5초인데 이 라우트는
   * 빌드 머신에서 `--status` 를 한 번 돌린다. 프로파일이 드라이버를 선언한 저장소에서만, 그리고
   * 버전 페이지가 열려 있는 동안만 15초에 한 번이다. 선언이 없으면 한 번도 부르지 않는다.
   */
  function stopDriverPoll() {
    if (state.store.driverTimer) { clearInterval(state.store.driverTimer); state.store.driverTimer = null; }
  }
  function syncDriverPoll() {
    var want = state.view === "store" && state.store.screen === "store"
      && state.store.sub === "version" && !!currentProfile().driver;
    if (!want) { stopDriverPoll(); return; }
    if (state.store.driverTimer) return;
    if (state.store.driver == null && state.store.driverStatus == null) loadDriver().then(renderStore);
    state.store.driverTimer = setInterval(function () {
      if (state.view !== "store" || state.store.sub !== "version" || state.store.screen !== "store") return;
      if (document.hidden || state.conn.mode === "paused") return;
      loadDriver().then(function () { renderStore(); });
    }, SHEET_DRIVER_POLL_MS);
  }
  /** 상태 화면 `#/store/<repo>/status` (항목 1~6 · 27): 행 넷 + 접힌 본체 머리 + 고정 문장. */
  function storeScreenHtml() {
    var doc = state.store.doc, repo = state.store.repo, items = secretsItems(), profile = doc.profile || {};
    var n = now();
    var h = storeHeadHtml('<a class="btn" href="' + esc(storeHash(repo, "versions")) + '" data-version-back>' + esc(tr("version.page.back")) + "</a>");
    // 최상단 큰 막대는 없다(결정 Q6) — 진행은 버전 페이지의 바텀시트와 목록 행이 말한다.
    // Setup — 프로파일이 선언한 비밀 표(읽기 전용 + Replace · Verify all)
    var setupState = rowState("setup", { setup: doc.setup });
    h += srowHtml("setup", setupState, esc(setupHead(doc.setup, items, profile, L(), tz(), n)),
      '<button type="button" class="btn" data-goto-settings>' + esc(tr("row.settings")) + "</button>", secretsTableHtml());
    // Source — 미러 · main/dev · main ⊂ dev · Fetch remote (항목 4 · 25 · 42)
    var srcCtx = { nowMs: n, fetchError: state.store.fetchError };
    var srcState = rowState("source", { doc: doc, nowMs: n, fetchError: state.store.fetchError });
    var br = doc.branches || {}, mirror = doc.mirror || {};
    var canFetch = !!state.token && !state.store.fetching;
    var fetchBtn = '<button type="button" class="btn" data-fetch-remote' + (canFetch ? "" : " disabled") + (state.token ? "" : ' title="' + esc(tr("source.no_fetch_token")) + '"') + ">" + esc(tr(state.store.fetching ? "source.fetching" : "source.fetch")) + "</button>";
    var srcBody = '<dl class="kv">'
      + "<dt>main</dt><dd class=\"mono\">" + esc(br.main || DASH) + "</dd>"
      + "<dt>dev</dt><dd class=\"mono\">" + esc(br.dev || DASH) + "</dd>"
      + "<dt>" + esc(tr("row.source")) + "</dt><dd>" + esc(br.main_in_dev === true ? tr("source.main_in_dev") : br.main_in_dev === false ? tr("source.main_not_in_dev") : tr("source.branches_unknown")) + "</dd>"
      + "<dt>mirror</dt><dd>" + esc(mirror.fetched_at ? tr("source.mirror_at", { clock: fmtClock(mirror.fetched_at, tz(), n) }) : tr("source.never_fetched")) + (mirror.path ? ' <span class="mono sub">' + esc(mirror.path) + "</span>" : "") + "</dd>"
      + "<dt>profile</dt><dd>" + esc(tr("source.profile_line", { ref: profile.default_branch || DASH, text: profile.tag || DASH })) + "</dd>"
      + (state.store.fetchError ? '<dt class="bad">fetch</dt><dd class="bad">' + esc(tr("source.fetch_failed", { detail: String(state.store.fetchError).slice(0, 60) })) + "</dd>" : "")
      + "</dl>";
    // GitHub 카드(항목 25): 미러의 최근 다섯 커밋 · 태그 · PR 은 «다음»
    srcBody += githubCardHtml(githubCardModel(state.store.github, state.store.githubStatus, profile.default_branch || "main", L(), tz(), n));
    h += srowHtml("source", srcState, esc(sourceHead(doc, srcCtx, L()).join(" · ")), fetchBtn, srcBody);
    // Build·upload(항목 5 · 46~49) · Store(항목 6 · 42) — `GET …/release` 가 404 면 «not available in this build»
    var release = releaseDoc(), rstatus = state.store.releaseStatus;
    var buildModel = buildRowModel(release, rstatus, profile, rowsById(state.status), L(), tz(), n);
    var storeModel = storeRowModel(release, rstatus, profile, L(), tz(), n, state.store.planError);
    h += buildRowHtml(buildModel);
    h += storeRowHtml(storeModel);
    // 본체(항목 7~24) — 필이 왜 못 여는지 말하고, 네 행이 초록이면 펼쳐진다
    var pill = panelPill(release, { setup: setupState, source: srcState, build: buildModel.state, store: storeModel.state }, rstatus);
    h += reviewPanelHtml(pill, { setup: setupState, source: srcState, build: buildModel.state, store: storeModel.state });
    h += '<p class="sub policy">' + esc(tr("store.policy")) + "</p>";
    return unsafeBannerHtml() + h;
  }
  /** 렌더 뒤 상태 화면의 드라이버 폼을 채운다. 제출 버튼은 이제 시트에만 있다(§4.2). */
  function afterStoreRender() { renderDriverState(); applyBarFills($("[data-store-body]")); titleClampedValues($("[data-store-body]")); maybeOpenConfirmN(); }
  /** 심사 패널 · 버전 페이지의 읽기 전용 값(`.fld .val`)은 세 줄에서 잘린다 — 잘린 글의 전문을
      title 에 둔다. 값마다 HTML 을 짜는 곳이 여럿이라 그린 뒤 한 번에 단다(이미 있는 title 은 둔다). */
  function titleClampedValues(root) {
    if (!root) return;
    $$(".fld:not(.ed) > .val:not([title])", root).forEach(function (el) {
      var t = (el.textContent || "").replace(/\s+/g, " ").trim();
      if (t) el.title = t;
    });
  }
  /** 렌더 뒤 시트를 채운다 — 제출 버튼은 HTML 에서 늘 비활성으로 나오고 여기서만 열린다. */
  function afterVersionRender() {
    renderSheetState();
    applyBarFills($("[data-store-body]"));
    titleClampedValues($("[data-store-body]"));
    // 붙어 있는 시트가 본문의 끝을 가리지 않도록 그 높이만큼 아래 여백을 준다(E23). 그 여백은
    // 시트의 **형제**인 `.vmain` 이 든다 — `[data-store-body]` 에 주면 그것이 곧 sticky 의 담는
    // 상자(부모의 content box)라, 시트가 그 패딩 안으로 못 내려가고 페이지 맨 아래에서 화면
    // 위로 밀려 올라간다(§17-3: 1280×900 에서 `sheetTop` −506, 390 폭에서는 통째로 화면 밖).
    var main = $("[data-version-main]"), sheet = $("#release-sheet");
    if (main && sheet) main.style.paddingBottom = (sheet.offsetHeight + 16) + "px";
    // 다른 화면의 «남은 것» 을 눌러 여기로 왔으면 그 칸으로 간다(AC-D9)
    var anchor = state.store.fixAnchor;
    if (anchor) { state.store.fixAnchor = null; focusAnchor(anchor); }
  }
  // ── 릴리스 상태 · 소개 자료 (STORE-TAB-API-2) ──
  function releaseDoc() { return state.store.release; }
  function currentProfile() { return (state.store.doc && state.store.doc.profile) || {}; }
  /** 새 심사 플랜이 오면 사람의 확인(관리형 게시 체크 · 친 N)은 지워진다 — 기억하지 않는다(결정 3 · 항목 28). */
  function syncReviewChoices() {
    var r = state.store.release, rv = state.store.review;
    var planId = r && r.review && r.review.plan ? r.review.plan.job_id : null;
    var buildName = r && r.plan ? r.plan.build_name : null;
    if (rv.planId !== planId || rv.buildName !== buildName) { rv.planId = planId; rv.buildName = buildName; rv.managed = false; rv.typedN = ""; }
  }
  function loadRelease() {
    var repo = state.store.repo, api = storeApi();
    if (!repo || typeof api.release !== "function") { state.store.release = null; state.store.releaseStatus = 404; return Promise.resolve(); }
    return api.release(repo).then(function (res) {
      if (state.store.repo !== repo) return;
      state.store.releaseStatus = res.status;
      state.store.release = res.ok && res.body && typeof res.body === "object" ? res.body : null;
      syncReviewChoices();
    }).catch(function () { state.store.release = null; state.store.releaseStatus = 0; });
  }
  /** 지금 보고 있는 드래프트의 대표 이름(§11 — iOS 가 있으면 iOS, 없으면 Android). 상세를
      아직 못 받았으면 null 이고, 그러면 서버가 플랜의 이름을 쓴다(옛 동작). */
  function versionBuildName() {
    var v = state.store.version;
    if (!v || typeof v !== "object") return null;
    if (v.build_name != null && v.build_name !== "") return String(v.build_name);
    return v.ios_version || v.android_version || null;
  }
  function loadListing(buildName) {
    var repo = state.store.repo, api = storeApi();
    if (!repo || typeof api.listing !== "function") { state.store.listing = null; state.store.listingStatus = 404; return Promise.resolve(); }
    return api.listing(repo, buildName || null).then(function (res) {
      if (state.store.repo !== repo) return;
      state.store.listingStatus = res.status;
      state.store.listing = res.ok && res.body && typeof res.body === "object" ? res.body : null;
    }).catch(function () { state.store.listing = null; state.store.listingStatus = 0; });
  }

  /** 드라이버 상태. 404 = 이 빌드에 없음. 회차(build_name · plan_n)가 바뀌면 친 N 과 Start 폼은 지워진다. */
  function loadDriver() {
    var repo = state.store.repo, api = storeApi();
    if (!repo || typeof api.driver !== "function") { state.store.driver = null; state.store.driverStatus = 404; return Promise.resolve(); }
    return api.driver(repo).then(function (res) {
      if (state.store.repo !== repo) return;
      var prev = state.store.driver;
      state.store.driverStatus = res.status;
      state.store.driver = res.ok && res.body && typeof res.body === "object" ? res.body : null;
      var cur = state.store.driver;
      if (!prev || !cur || prev.build_name !== cur.build_name || prev.plan_n !== cur.plan_n || prev.running !== cur.running) state.store.driverN = "";
    }).catch(function () { state.store.driver = null; state.store.driverStatus = 0; });
  }
  // ── 버전 목록 · 버전 하나 (워크플랜 §3.2). 네 라우트 가운데 **상세만** 5초로 폴링한다 ──
  function loadVersions() {
    var repo = state.store.repo, api = storeApi();
    if (!repo || typeof api.versions !== "function") { state.store.versions = null; state.store.versionsStatus = 404; return Promise.resolve(); }
    return api.versions(repo).then(function (res) {
      if (state.store.repo !== repo) return;
      state.store.versionsStatus = res.status;
      state.store.versions = res.ok && res.body && typeof res.body === "object" ? res.body : null;
    }).catch(function () { state.store.versions = null; state.store.versionsStatus = 0; });
  }
  function loadVersion() {
    var repo = state.store.repo, id = state.store.versionId, api = storeApi();
    if (!repo || id == null || typeof api.version !== "function") { state.store.version = null; state.store.versionStatus = 404; return Promise.resolve(); }
    return api.version(repo, id).then(function (res) {
      if (state.store.repo !== repo || state.store.versionId !== id) return;
      state.store.versionStatus = res.status;
      var doc = res.ok && res.body && typeof res.body === "object" ? res.body : null;
      if (doc) noteRemoteListing(doc);
      state.store.version = doc;
      state.store.versionError = res.ok ? null : storeErrorDetail(res);
    }).catch(function () { state.store.version = null; state.store.versionStatus = 0; });
  }
  /** 폴링이 가져온 편집본이 우리가 마지막으로 본 것과 달라졌으면 그 칸을 «다른 곳에서 바뀜» 으로
      센다(E8). 화면의 값은 그대로 둔다 — 폴링이 사람이 치던 글을 조용히 덮지 않는다. */
  function noteRemoteListing(doc) {
    var ve = versionEdits();
    var incoming = doc.edited && typeof doc.edited === "object" ? doc.edited : null;
    if (ve.seen !== undefined) {
      var found = remoteListingEdits(ve.seen, incoming, ve.typed);
      Object.keys(found).forEach(function (k) { ve.remote[k] = true; });
    }
    ve.seen = incoming;
  }
  function stopVersionPoll() {
    if (state.store.versionTimer) { clearInterval(state.store.versionTimer); state.store.versionTimer = null; }
  }
  /**
   * 버전 페이지가 열려 있는 동안 도는 5초 폴링(§3.2 · §15). 부르는 것은
   * `GET …/release/versions/<id>` **하나뿐**이고 그 라우트는 하위 프로세스를 돌리지 않는다 —
   * 드라이버와 소개 자료는 이 화면에서 절대 폴링하지 않는다(열어 둔 브라우저 하나가 빌드
   * 머신에서 5초마다 프로세스 셋을 돌리게 하지 않으려고 서버가 그렇게 나뉘었다).
   * «만드는 중» 이 끝나도 계속 돈다: 상태(진행 중 · 제출됨)와 **다른 브라우저의 편집**(E8)이
   * 이 폴링으로만 온다. 화면을 떠나면 멈춘다.
   */
  /**
   * 목록 화면의 짧은 폴링 — «만드는 중» 이나 «지우는 중» 인 드래프트가 있을 때만 5초에 한 번
   * `GET …/release/versions` 를 다시 받는다. 그 잡들은 보통 2~3초에 끝나는데 30초 새로고침만
   * 믿으면 누른 사람은 그 사이 «편집 중 · 열기 · 버리기» 를 보고 아무 일도 안 일어난 줄
   * 안다(C 단계 격리 검증 2). 이 라우트는 하위 프로세스를 돌리지 않는다(§14-1).
   */
  function stopDraftPoll() {
    if (state.store.draftTimer) { clearInterval(state.store.draftTimer); state.store.draftTimer = null; }
  }
  function draftsBusy() {
    var doc = state.store.versions;
    return (doc && Array.isArray(doc.drafts) ? doc.drafts : []).some(function (r) {
      return !!r && (r.state === "creating" || versionRowModel(r, L(), now()).deleting);
    });
  }
  function syncDraftPoll() {
    var want = state.view === "store" && state.store.screen === "store"
      && state.store.sub === "versions" && draftsBusy();
    if (!want) { stopDraftPoll(); return; }
    if (state.store.draftTimer) return;
    state.store.draftTimer = setInterval(function () {
      if (state.view !== "store" || state.store.sub !== "versions" || state.store.screen !== "store") return;
      if (document.hidden || state.conn.mode === "paused") return;
      loadVersions().then(function () { renderStore(); syncDraftPoll(); });
    }, VERSION_POLL_MS);
  }
  function syncVersionPoll() {
    syncDriverPoll();   // 시트의 단계와 색은 드라이버가 말한다 — 그것만 15초로 따로 받는다
    syncDraftPoll();    // 목록에서 만들거나 지우는 중인 드래프트가 있으면 그 화면도 5초로 따라간다
    var want = state.view === "store" && state.store.screen === "store"
      && state.store.sub === "version" && state.store.versionId != null;
    if (!want) { stopVersionPoll(); return; }
    if (state.store.versionTimer) return;
    state.store.versionTimer = setInterval(function () {
      if (state.view !== "store" || state.store.sub !== "version" || state.store.screen !== "store") return;
      if (document.hidden || state.conn.mode === "paused") return;
      loadVersion().then(function () { renderStore(); syncVersionPoll(); });
    }, VERSION_POLL_MS);
  }
  /** 관문에 막혀 설정 화면으로 보냈던 주소로 돌아간다(E22). 한 번 쓰면 잊는다. */
  function goBackToGateReturn() {
    var target = state.store.gateReturn;
    state.store.gateReturn = null;
    if (!target || location.hash === target) { renderNav(); renderStore(); syncVersionPoll(); return; }
    location.hash = target;
  }
  function loadGithub() {
    var repo = state.store.repo, api = storeApi();
    if (!repo || typeof api.github !== "function") { state.store.github = null; state.store.githubStatus = 404; return Promise.resolve(); }
    return api.github(repo).then(function (res) {
      if (state.store.repo !== repo) return;
      state.store.githubStatus = res.status;
      state.store.github = res.ok && res.body && typeof res.body === "object" ? res.body : null;
    }).catch(function () { state.store.github = null; state.store.githubStatus = 0; });
  }

  // ── Store 행 (항목 6 · 42) ──
  function storeRowHtml(model) {
    var canPlan = !!state.token && !state.store.busy;
    var presets = currentProfile().presets || {};
    // 이 빌드에 `…/release` 가 없거나(404) plan 프리셋이 없으면 누를 것도 없다
    var btn = "";
    if (state.store.releaseStatus !== 404 && presets.plan) {
      var dis = (canPlan ? "" : " disabled") + (state.token ? "" : ' title="' + esc(tr("store.gate.no_token")) + '"');
      btn = '<button type="button" class="btn" data-plan-refresh' + dis + ">" + esc(tr(state.store.busy === "plan" ? "store.refreshing_plan" : "store.refresh_plan")) + "</button>";
      // 버전을 아는 회차에는 한 번에 가고, 다른 버전은 대화상자로 — 모르면 Refresh 자체가 대화상자다
      if (knownPlanVersion()) btn += '<button type="button" class="btn link" data-plan-other' + dis + ">" + esc(tr("store.plan_other")) + "</button>";
    }
    var b = model.body, body;
    if (!b) body = '<p class="sub">' + esc(model.head.join(" · ")) + "</p>";
    else {
      var list = function (items) { return items.length ? "<ul class=\"plain\">" + items.map(function (x) { return "<li>" + esc(x) + "</li>"; }).join("") + "</ul>" : esc(tr("store.body.none")); };
      body = '<dl class="kv">'
        + "<dt>" + esc(tr("store.body.builds")) + "</dt><dd>" + list(b.builds) + "</dd>"
        + "<dt>" + esc(tr("store.body.tracks")) + "</dt><dd>" + list(b.tracks) + "</dd>"
        + "<dt>" + esc(tr("store.body.next")) + "</dt><dd class=\"mono\">" + esc(b.next) + (b.firstRelease ? ' <span class="chip">' + esc(tr("store.head.first_release")) + "</span>" : "") + "</dd>"
        + "<dt>" + esc(tr("store.body.measured")) + "</dt><dd>" + esc(b.measured) + (isNum(b.jobId) ? ' <span class="mono sub">#' + b.jobId + "</span>" : "") + "</dd>"
        + '<dt class="' + (b.blockers.length ? "bad" : "") + '">' + esc(tr("store.body.blockers")) + '</dt><dd class="' + (b.blockers.length ? "bad" : "") + '">' + list(b.blockers) + "</dd>"
        + "<dt>" + esc(tr("store.body.warnings")) + "</dt><dd>" + list(b.warnings) + "</dd>"
        + "</dl>";
    }
    // 거절(400 `build_name is required` · 409 …)은 머리에 빨갛게 — 접힌 행의 본문에 숨으면 아무 반응이 없는 것처럼 보인다
    var heads = model.error ? model.head.slice(0, -1) : model.head;
    var head = esc(heads.join(" · ")) + (model.error ? (heads.length ? " · " : "") + '<span class="bad" data-plan-error>' + esc(model.error) + "</span>" : "");
    return srowHtml("store", model.state, head, btn, body, !!model.error);
  }
  // ── Build·upload 행 (항목 5 · 46~49) ──
  function jobCardHtml(item) {
    var row = item.row;
    if (!row) return "";
    var live = !state.skewUnknown && (row.state === "running" || row.state === "cancelling") && heardLive(row);
    var h = "";
    if (row.state === "running" || row.state === "cancelling") h += progressBarHtml(row, L(), live);
    var prog = row.progress;
    if (prog) {
      var ph = progressHeadHtml(prog, L(), live);
      if (ph) h += '<div class="sub step-now">' + ph + "</div>";
      h += unitsGridHtml(prog, L());
    }
    return h ? '<div class="jobcard">' + h + "</div>" : "";
  }
  function buildLayersHtml(layers) {
    if (!layers || !layers.items.length) return "";
    var h = "";
    if (layers.bar) {
      var p = layers.bar.progress, pct = p && isNum(p.pct) ? p.pct : null;
      var basis = p ? p.basis : "none", cond = p ? p.condition : "normal";
      h += '<div class="longbar" role="group" aria-label="' + esc(tr("build.layers_aria")) + '">'
        + '<div class="lb-head"><b>' + esc(layers.bar.preset) + "</b> · " + esc(layers.bar.head) + '<span class="spacer"></span><span class="sub">' + esc(layers.bar.basis) + (layers.bar.finishes ? " · " + esc(layers.bar.finishes) : "") + "</span></div>"
        + '<div class="pbar wide" data-basis="' + esc(basis) + '" data-cond="' + esc(cond) + '" role="progressbar" aria-valuemin="0" aria-valuemax="100"' + (pct != null ? ' aria-valuenow="' + pct + '"' : "") + ' aria-valuetext="' + esc(layers.bar.head + " · " + layers.bar.basis) + '"><i data-fill="' + (pct != null ? pct : 0) + '" style="width:' + (pct != null ? pct : 0) + '%"></i></div>'
        + "</div>";
    }
    if (layers.now) h += '<p class="now-line"><span class="g" aria-hidden="true">▶</span>' + esc(layers.now) + "</p>";
    h += '<details class="checklist" open><summary class="sub">' + esc(tr("build.checklist", { n: layers.items.length })) + "</summary><ol class=\"steps-list\">";
    layers.items.forEach(function (it) {
      h += '<li class="ci ' + esc(it.tone) + '" data-job="' + it.id + '"><span class="g" aria-hidden="true">' + esc(it.mark) + "</span><span>" + esc(it.text) + "</span>" + (it.running ? jobCardHtml(it) : "") + "</li>";
    });
    h += "</ol>";
    if (layers.older && layers.older.length) {
      h += '<details class="older"><summary class="sub">' + esc(tr("build.older", { n: layers.older.length })) + '</summary><ol class="steps-list">';
      layers.older.forEach(function (it) { h += '<li class="ci ' + esc(it.tone) + '" data-job="' + it.id + '"><span class="g" aria-hidden="true">' + esc(it.mark) + "</span><span>" + esc(it.text) + "</span></li>"; });
      h += "</ol></details>";
    }
    h += "</details>";
    return h;
  }
  function buildRowHtml(model) {
    var dm = driverModel(), acts = driverActions(dm, driverCtx());
    var over = driverRow(dm);   // 도는 중 · 실패 · N 대기 · 모름 · 드리프트면 행의 색과 머리는 드라이버의 것
    var st = over ? over.state : model.state, head = over ? over.head : model.head;
    var busy = state.store.busy, reasonOf = function (a) { return a.reasons.map(function (k) { return tr("driver.reason." + k); }).join(" · "); };
    var extra = "";
    if (acts.abort.show) extra += '<button type="button" class="btn danger" data-driver-abort' + (acts.abort.enabled ? "" : ' disabled title="' + esc(reasonOf(acts.abort)) + '"') + ">" + esc(tr(busy === "abort" ? "driver.aborting" : "driver.abort")) + "</button>";
    if (acts.retry.show) extra += '<button type="button" class="btn" data-driver-retry' + (acts.retry.enabled ? "" : ' disabled title="' + esc(reasonOf(acts.retry)) + '"') + ">" + esc(tr(busy === "retry" ? "driver.retrying" : "driver.retry")) + "</button>";
    var body = "";
    // 스테퍼는 잡 카드 위에(항목 26). 릴리스 상태도 드라이버도 없는 빌드면 행의 «not available» 한 줄뿐이다.
    if (state.store.driverStatus !== 404 || (state.store.releaseStatus !== 404 && releaseDoc())) body += driverHtml(dm, acts);
    if (model.layers && model.layers.items.length) body += buildLayersHtml(model.layers);
    else if (!over) body += '<p class="sub">' + esc(model.head.join(" · ")) + "</p>";
    if (model.note === "lost") body = '<p class="bad">' + esc(model.head.join(" · ")) + "</p>" + body;
    return srowHtml("build", st, esc(head.join(" · ")), extra, body);
  }
  // ── 릴리스 드라이버 (항목 26 · 28 · 37~39) ──
  function driverModel() { return stepperModel(state.store.driver, { status: state.store.driverStatus, lang: L(), nowMs: now(), tzName: tz() }); }
  function driverFormVersion() {
    var f = state.store.driverForm;
    if (f.version != null) return f.version;
    var plan = (releaseDoc() || {}).plan;   // 아직 안 쳤으면 플랜의 버전이 기본값
    return plan && plan.build_name != null ? String(plan.build_name) : "";
  }
  function nMode() { return nModeOf(state.store.nMode, currentProfile()); }
  /** «자동 · 직접 입력» 토글 — 심사 패널과 릴리스 시작 폼이 같은 상태를 보여 준다. */
  function nModeToggleHtml() {
    var m = nMode();
    return '<div class="seg" role="group" aria-label="' + esc(tr("n.mode.label")) + '" data-n-mode-toggle>'
      + '<span class="seg-l">' + esc(tr("n.mode.label")) + "</span>"
      + '<button type="button" class="seg-b' + (m === "auto" ? " on" : "") + '" data-n-mode="auto" aria-pressed="' + (m === "auto") + '">' + esc(tr("n.mode.auto")) + "</button>"
      + '<button type="button" class="seg-b' + (m === "typed" ? " on" : "") + '" data-n-mode="typed" aria-pressed="' + (m === "typed") + '">' + esc(tr("n.mode.typed")) + "</button></div>";
  }
  function driverCtx() {
    return { token: state.token, admin: state.admin, busy: state.store.busy, version: driverFormVersion(), typedN: state.store.driverN, nMode: state.store.nMode, profile: currentProfile(),
      release: releaseDoc(), releaseStatus: state.store.releaseStatus, uploadPreset: !!(currentProfile().presets || {}).upload };
  }
  function driverReasons(a) { return a.reasons.map(function (k) { return tr("driver.reason." + k); }).join(" · "); }
  var DRIVER_HEAD_GLYPH = { running: "▶", ok: "✓", bad: "✗", human: "▶", lost: "?", warn: "!", na: "·" };
  function driverHtml(m, acts) {
    var busy = state.store.busy;
    var h = '<div class="driver" data-driver data-driver-stage="' + esc(m.stage || "") + '" data-driver-exit="' + (m.exit == null ? "" : m.exit) + '" role="group" aria-label="' + esc(tr("driver.aria")) + '">';
    // 폴링마다 경과 · 단계가 바뀌는 줄이라 **한 줄**이다(말줄임 · 전문은 title) — 접혀 펴지면 그
    // 아래 스테퍼가 통째로 튄다. 긴 버전 이름이 단계를 밀어내지 않게 버전은 반까지만 쓴다.
    var hp = m.headParts && m.headParts.length > 1 ? m.headParts : null;
    h += '<p class="drv-head ' + esc(m.tone) + '" data-driver-head title="' + esc(m.head) + '"><span class="g" aria-hidden="true">' + (DRIVER_HEAD_GLYPH[m.tone] || "·") + "</span>"
      + (hp ? '<span class="dh-v">' + esc(hp[0]) + '</span><span class="dh-r">' + esc("· " + hp.slice(1).join(" · ")) + "</span>"
        : '<span class="dh-r">' + esc(m.head) + "</span>") + "</p>";
    if (m.statusError) h += '<p class="sub bad">' + esc(tr("driver.status_error", { detail: m.statusError.slice(0, 80) })) + "</p>";
    if (!m.available || !m.configured) return h + "</div>";
    if (!m.idle) {
      h += '<ol class="stepper">';
      m.items.forEach(function (it) {
        h += '<li class="st ' + esc(it.state) + '" data-stage="' + it.id + '"><span class="g" aria-hidden="true">' + esc(it.glyph) + "</span><span><b>" + it.id + "</b> " + esc(it.label) + '</span><span class="sub">' + esc(it.text) + "</span></li>";
      });
      h += "</ol>";
    }
    // S2(항목 28): 대화상자는 회차마다 한 번 저절로 뜨고, 이 버튼이 다시 연다
    if (acts.confirm.show) h += '<div class="actions"><button type="button" class="btn primary" data-driver-confirm-open>' + esc(tr("driver.confirm")) + "</button>"
      + nModeToggleHtml() + '<span class="sub" data-driver-n-hint>' + esc(tr(nMode() === "auto" ? "driver.n_auto_hint" : "driver.n_typed_hint")) + "</span></div>";
    if (acts.start.show) {
      var f = state.store.driverForm;
      h += '<form class="drv-start" data-driver-start>'
        + '<label>' + esc(tr("driver.version")) + '<input type="text" data-driver-version autocomplete="off" spellcheck="false" placeholder="' + esc(tr("driver.version_hint")) + '" value="' + esc(driverFormVersion()) + '"></label>'
        + '<label>' + esc(tr("driver.track")) + '<input type="text" data-driver-track autocomplete="off" spellcheck="false" list="driver-tracks" placeholder="' + esc(tr("driver.track_default")) + '" value="' + esc(f.track) + '"></label>'
        + '<datalist id="driver-tracks"><option value="internal"></option><option value="alpha"></option><option value="beta"></option><option value="production"></option></datalist>'
        + '<label class="ck"><input type="checkbox" data-driver-dry' + (f.dryRun ? " checked" : "") + "> " + esc(tr("driver.dry_run")) + "</label>"
        + nModeToggleHtml() + '<span class="sub" data-driver-n-hint>' + esc(tr(nMode() === "auto" ? "driver.n_auto_hint" : "driver.n_typed_hint")) + "</span>"
        + '<button type="submit" class="btn primary" data-driver-start-go disabled>' + esc(tr(busy === "start" ? "driver.starting" : "driver.start")) + "</button>"
        + '<span class="sub" data-driver-reason></span></form>';
    }
    // 예행(업로드 없음). mode=upload 버튼은 일부러 없다 — 드라이버의 S7 이 업로드 길이다.
    if (acts.rehearsal.show) {
      h += '<div class="actions"><button type="button" class="btn" data-upload-rehearsal' + (acts.rehearsal.enabled ? "" : ' disabled title="' + esc(driverReasons(acts.rehearsal)) + '"') + ">" + esc(tr(busy === "rehearsal" ? "driver.rehearsing" : "driver.rehearsal")) + "</button>"
        + '<span class="sub">' + esc(acts.rehearsal.enabled ? tr("driver.rehearsal_hint") : driverReasons(acts.rehearsal)) + "</span></div>";
    }
    if (state.store.driverError) h += '<p class="bad" data-driver-error>' + esc(state.store.driverError) + "</p>";
    if (m.log.length) h += '<details class="drv-log"><summary class="sub">' + esc(tr("driver.log", { n: m.log.length })) + '</summary><pre class="notes">' + esc(m.log.join("\n")) + "</pre></details>";
    return h + "</div>";
  }
  /** Start 버튼과 이유만 제자리에서 — 타이핑마다 본체를 다시 그리지 않는다. */
  function renderDriverState() {
    var go = $("#store [data-driver-start-go]");
    if (!go) return;
    var a = driverActions(driverModel(), driverCtx()).start;
    go.disabled = !a.enabled;
    go.title = a.enabled ? "" : driverReasons(a);
    var reason = $("#store [data-driver-reason]");
    if (reason) reason.textContent = a.enabled ? "" : driverReasons(a);
  }
  function githubCardHtml(g) {
    if (g.state !== "ok") return '<p class="sub ghcard" data-github="' + esc(g.state) + '">' + esc(g.text) + "</p>";
    var h = '<div class="ghcard" data-github="ok"><div class="two"><div><div class="mini-h">' + esc(tr("github.log", { ref: g.ref, n: g.log.length })) + "</div>";
    h += g.log.length ? '<table class="gh"><tbody>' + g.log.map(function (c) {
      // 제목은 한 줄(말줄임 · 전문은 title) — 300자 제목이 행을 열 줄 넘게 늘리지 않는다
      return '<tr><td class="sha">' + esc(c.sha) + '</td><td class="subj" title="' + esc(c.subject) + '">' + esc(c.subject) + "</td>"
        + '<td class="sub meta" title="' + esc(c.author + " · " + c.at) + '">' + esc(c.author + " · " + c.at) + "</td></tr>";
    }).join("") + "</tbody></table>" : '<span class="sub">' + esc(tr("github.none")) + "</span>";
    h += '</div><div><div class="mini-h">' + esc(tr("github.tags")) + "</div>";
    h += g.tags.length ? '<ul class="plain mono">' + g.tags.map(function (t) {
      return "<li>" + esc(t.name) + (t.latest ? ' <span class="chip latest">' + esc(tr("github.latest")) + "</span>" : "") + ' <span class="sub">' + esc(t.at) + "</span></li>";
    }).join("") + "</ul>" : '<span class="sub">' + esc(tr("github.none")) + "</span>";
    h += '<div class="mini-h">' + esc(tr("github.prs")) + "</div>";
    h += g.prsText ? '<span class="sub" data-github-prs>' + esc(g.prsText) + "</span>" : '<ul class="plain">' + g.prs.map(function (p) { return "<li>#" + esc(String(p.number)) + " " + esc(p.title) + (p.state ? ' <span class="sub">' + esc(p.state) + "</span>" : "") + "</li>"; }).join("") + "</ul>";
    return h + "</div></div></div>";
  }

  // ── 심사 패널 본체 (항목 7~24 · 28 · 36 · 40) ──
  function counterHtml(c) {
    if (!c) return "";
    return '<span class="counter ' + c.tone + '" title="' + esc(c.text) + '">' + esc(c.text) + "</span>";
  }
  function fieldRowHtml(label, value, counter, changed, extra) {
    var v = value == null ? '<span class="dash">' + DASH + (extra ? " " + esc(extra) : "") + "</span>" : '<span class="val">' + esc(value) + "</span>";
    return '<div class="fld"><span class="fl">' + esc(label) + (changed ? ' <span class="chip changed">' + esc(tr("review.changed")) + "</span>" : "") + "</span>" + v + counterHtml(counter) + "</div>";
  }
  function screenshotsHtml(list, groupsOther) {
    var repo = state.store.repo, api = storeApi();
    var h = '<div class="shots">';
    if (!list.length) h += '<span class="sub">' + esc(tr("review.screenshots.none")) + "</span>";
    list.forEach(function (s) {
      var src = typeof api.listingFileUrl === "function" ? api.listingFileUrl(repo, s.path) : "";
      var dim = isNum(s.width) && isNum(s.height) ? s.width + "×" + s.height : (isNum(s.bytes) ? fmtBytes(s.bytes) : "");
      var cap = s.path.split("/").pop() + (dim ? " · " + dim : "");
      h += '<figure class="shot"><img loading="lazy" alt="' + esc(s.path) + '" src="' + esc(src) + '"><figcaption class="sub" title="' + esc(s.path + (dim ? " · " + dim : "")) + '">' + esc(cap) + "</figcaption></figure>";
    });
    h += "</div>";
    if (groupsOther && groupsOther.length) h += '<p class="sub">' + esc(tr("review.screenshots.unsorted", { n: groupsOther.length })) + "</p>";
    return h;
  }
  function verdictPillHtml(word, judgedAge) {
    var tone = verdictTone(word);
    var text = tone === "none" ? tr("review.verdict.not_judged") : String(word);
    var glyph = { ok: "✓", na: "·", running: "▶", stale: "⏱", bad: "✗", none: "·" }[tone];
    return '<span class="pill v-' + tone + '" data-verdict="' + esc(tone === "none" ? "" : String(word)) + '"><span class="g" aria-hidden="true">' + glyph + "</span>" + esc(text) + "</span>"
      + (tone !== "none" && judgedAge != null ? ' <span class="sub">' + esc(tr("review.judged", { age: fmtAgo(judgedAge, L()) })) + "</span>" : "");
  }
  /** 두 절이 같은 그룹 순서·같은 줄 위치(항목 15): 그래픽 → 문구 → 릴리스 노트 → 빌드/릴리스 → 심사 정보/정책. */
  function storeSectionHtml(platform, ctx) {
    var ios = platform === "ios", lang = L();
    var fields = ctx.fields, f = fields[platform], shots = ctx.shots;
    var listingState = ctx.listingState;
    var h = '<section class="ssec" data-platform="' + platform + '" aria-label="' + esc(tr(ios ? "review.section.ios" : "review.section.android")) + '">'
      + '<h3><span>' + esc(tr(ios ? "review.section.ios" : "review.section.android")) + "</span>" + verdictPillHtml(ctx.verdicts[platform], ctx.judgedAge) + "</h3>";
    var group = function (key, inner) { return '<div class="grp" data-group="' + key + '"><h4>' + esc(tr("review.group." + key)) + "</h4>" + inner + "</div>"; };
    // 1 그래픽
    var shotList = shots[platform];
    var shotsInner = listingState ? '<p class="sub">' + esc(listingState) + "</p>"
      : '<p class="sub">' + esc(tr("review.screenshots.count", { n: shotList.length })) + (fields.screenshotsChanged ? ' <span class="chip changed">' + esc(tr("review.changed")) + "</span>" : "") + "</p>" + screenshotsHtml(shotList, shots.other);
    h += group(ios ? "screenshots" : "graphics", shotsInner);
    // 2 문구 — 같은 줄 수. Play 에 없는 필드는 — 와 이유(항목 15)
    var rows = ios ? IOS_FIELDS : PLAY_FIELDS;
    var inner = "";
    rows.forEach(function (key) {
      var absent = ios ? !!PLAY_ONLY[key] : !!IOS_ONLY[key];
      if (absent) inner += fieldRowHtml(tr("review.field." + key), null, null, false, tr(ios ? "review.no_field.ios" : "review.no_field.play"));
      else {
        var v = Object.prototype.hasOwnProperty.call(f, key) ? f[key] : null;
        inner += fieldRowHtml(tr("review.field." + key), v, v != null ? fieldCounter(v, FIELD_LIMITS[key]) : null, !!fields.changed[key]);
      }
    });
    if (listingState) inner += '<p class="sub">' + esc(listingState) + "</p>";
    h += group(ios ? "version_info" : "store_listing", inner);
    // 3 릴리스 노트 — 같은 원문, 상한만 다르다(항목 12·18)
    var strip = ctx.strip, notes = strip.notesText;
    var notesInner;
    if (notes == null) notesInner = '<p class="bad">' + esc(tr("review.notes.missing")) + "</p>";
    else {
      var nc = fieldCounter(notes, NOTES_LIMIT[platform]);
      notesInner = '<pre class="notes">' + esc(notes) + "</pre><p class=\"sub\">" + (strip.notesPath ? esc(tr("review.notes.from", { path: strip.notesPath })) + " · " : "") + counterHtml(nc) + " · " + esc(tr("review.notes.same")) + "</p>";
    }
    h += group(ios ? "whats_new" : "release_notes", notesInner);
    h += group(ios ? "build" : "release", buildGroupInnerHtml(platform, ctx));
    h += group(ios ? "review_info" : "app_content", infoGroupInnerHtml(platform, ctx));
    return h + "</section>";
  }
  /** 그룹 4 «빌드 · 출시 설정» — 읽기 전용이고 고를 것이 없다(항목 13·19). 심사 패널과 버전
      페이지가 **같은 코드를 쓴다**(§3.2: 빌드·출시 설정은 버전 페이지에서도 지금 문구 그대로). */
  function buildGroupInnerHtml(platform, ctx) {
    var ios = platform === "ios", strip = ctx.strip, observed = (ctx.observed || {})[platform];
    var inner = '<div class="fld"><span class="fl">' + esc(tr(ios ? "review.group.build" : "review.group.release")) + '</span><span class="val">'
      + esc(ios ? tr("review.build.line", { version: strip.version, build: strip.build, state: observed != null ? String(observed) : DASH }) : tr("review.release_line", { build: strip.build, version: strip.version }) + (observed != null ? " · " + tr("review.observed", { value: String(observed) }) : ""))
      + " · " + esc(strip.buildNote) + "</span></div>";
    if (ios) {
      inner += '<div class="fld"><span class="fl">' + esc(tr("review.version_release")) + '</span><span class="val">' + esc(tr("review.manual_release")) + ' <span class="chip">' + esc(tr("review.fixed_by_repo")) + "</span>"
        + (ctx.autoRelease != null ? ' <span class="' + (ctx.autoRelease ? "bad" : "sub") + '">' + esc(tr("review.observed", { value: "automatic_release: " + ctx.autoRelease })) + "</span>" : "") + "</span></div>"
        + '<div class="fld"><span class="fl">' + esc(tr("review.phased")) + '</span><span class="val">' + esc(tr(state.store.review.phased ? "review.on" : "review.off")) + "</span></div>";
    } else {
      inner += '<div class="fld"><span class="fl">' + esc(tr("review.rollout")) + '</span><span class="val"><span class="chip">' + esc(tr("review.rollout_fixed")) + "</span></span></div>"
        + '<div class="fld"><span class="fl">' + esc(tr("review.managed")) + '</span><span class="val"><span class="pill na" data-managed-pill><span class="g" aria-hidden="true">?</span>' + esc(tr("review.managed_unknown")) + "</span> " + esc(tr("review.managed_hint")) + "</span></div>"
        + '<div class="fld"><span class="fl">' + esc(tr("review.group.review_info")) + '</span><span class="val">' + esc(tr("review.send_for_review")) + "</span></div>";
    }
    return inner;
  }
  /** 그룹 5 «앱 심사 정보 / 앱 콘텐츠» — 있음/없음만, 값은 없다(항목 14·20). 두 화면이 같이 쓴다. */
  function infoGroupInnerHtml(platform, ctx) {
    if (platform !== "ios") {
      return fieldRowHtml(tr("review.data_safety"), null, null, false, tr("review.console_only"))
        + fieldRowHtml(tr("review.content_rating"), null, null, false, tr("review.console_only"))
        + fieldRowHtml(tr("review.notes_label"), null, null, false, "");
    }
    var ri = ctx.reviewInfo;
    if (!ri) return '<p class="sub">' + DASH + "</p>";
    var inner = ri.files.map(function (f) {
      return '<div class="fld"><span class="fl">' + esc(f.name) + "</span>" + presentPill(f.present, tr(f.present ? "secrets.present" : "secrets.missing")) + "</div>";
    }).join("") + '<p class="sub">' + esc(tr("review.values_never_shown")) + "</p>";
    if (!ri.complete) inner += '<p class="bad">' + esc(tr("review.review_info_missing")) + ' <button type="button" class="btn" data-goto-settings>' + esc(tr("row.settings")) + "</button></p>";
    return inner;
  }
  function reviewChoicesCtx() {
    var rv = state.store.review;
    return { release: releaseDoc(), profile: currentProfile(), typedN: rv.typedN, nMode: state.store.nMode, platforms: rv.platforms, managed: rv.managed,
      listingFull: rv.listingFull, phased: rv.phased, admin: state.admin, token: state.token, busy: state.store.busy };
  }
  function targetsText(platforms) {
    var p = platformParam(platforms);
    return tr("review.targets." + (p || "both"));
  }
  function reviewPanelHtml(pill, rowsState) {
    var r = releaseDoc(), lang = L(), n = now(), profile = currentProfile();
    var rv = state.store.review;
    var remembered = loadRowMemory()[state.store.repo + "/review"];
    var open = panelOpen(pill, remembered, !!state.store.reviewError);
    var strip = versionStrip(r, state.store.listing, profile, lang, tz(), n);
    var head = tr("review.head", { version: strip.version, build: strip.build, targets: tr("review.targets.both") });
    var pillHtml = '<span class="pill p-' + pill.tone + '" data-panel-pill="' + esc(pill.code) + '"><span class="g" aria-hidden="true">' + ({ ok: "✓", bad: "✗", stale: "⏱", na: "·", none: "○" }[pill.tone] || "·") + "</span>" + esc(tr("review.pill." + pill.code)) + "</span>";
    var h = '<details class="srow review" id="review-panel" data-row="review" data-state="' + esc(pill.tone === "none" ? "ok" : pill.tone) + '"' + (open ? " open" : "") + ">"
      + '<summary><span class="t">' + esc(tr("review.title")) + '</span><span class="n">' + esc(head)
      + (state.store.reviewError ? ' · <span class="bad" data-review-error-head>' + esc(state.store.reviewError) + "</span>" : "") + "</span>" + pillHtml + "</summary><div class=\"srow-body\">";
    if (state.store.releaseStatus === 404 || !r) {
      h += '<p class="sub">' + esc(tr("review.na_body")) + "</p>";
      return h + '<p class="sub policy">' + esc(tr("review.policy")) + "</p></div></details>";
    }
    // 결과(항목 40) — 이번 회차의 것이면 맨 위에
    if (resultIsCurrent(r)) {
      var rm = resultModel(r.review.result, lang);
      h += '<div class="result ' + rm.tone + '" data-result="' + esc(rm.status) + '"><b>' + esc(tr("review.result.title", { version: strip.version, build: strip.build, status: rm.status })) + "</b>"
        + "<ul class=\"plain\">" + rm.platforms.map(function (p) { return "<li>" + esc(p.text) + "</li>"; }).join("") + "</ul>"
        + (rm.extras.length ? '<p class="sub">' + esc(rm.extras.join(" · ")) + "</p>" : "") + "</div>";
    }
    // 버전 띠(항목 8)
    h += '<dl class="kv strip">'
      + "<dt>" + esc(tr("review.strip.version")) + "</dt><dd class=\"mono\">" + esc(strip.version) + "</dd>"
      + "<dt>" + esc(tr("review.strip.build")) + "</dt><dd class=\"mono\">" + esc(String(strip.build)) + ' <span class="sub">' + esc(strip.buildNote) + "</span></dd>"
      + "<dt>" + esc(tr("review.strip.listing")) + "</dt><dd>" + esc(strip.listing) + "</dd>"
      + "<dt>" + esc(tr("review.strip.notes")) + "</dt><dd>" + (strip.notesPath ? '<span class="mono">' + esc(strip.notesPath) + "</span> " + counterHtml(strip.notesCounter) : '<span class="bad">' + esc(tr("review.notes.missing")) + "</span>") + "</dd>"
      + "<dt>" + esc(tr("review.strip.payload")) + "</dt><dd>" + esc(tr(rv.listingFull ? "review.payload.full" : "review.payload.notes_only")) + "</dd>"
      + "</dl>";
    h += storeCheckHtml(r, profile);
    // 두 스토어 절 — 같은 그룹 순서
    var listing = state.store.listing, listingState = null;
    if (state.store.listingStatus === 404) listingState = tr("review.listing.na");
    else if (listing && listing.configured === false) listingState = tr("review.listing.not_configured");
    else if (!listing) listingState = tr("review.listing.loading");
    var rp = r.review && r.review.plan, rpDoc = planEntryDoc(rp) || {};
    var ctx = {
      fields: listingFields(listing), shots: screenshotGroups(listing), listingState: listingState, strip: strip,
      verdicts: { ios: rpDoc.ios != null ? rpDoc.ios : null, android: rpDoc.android != null ? rpDoc.android : null },
      judgedAge: rp && isNum(rp.age_seconds) ? rp.age_seconds : null,
      observed: rpDoc.observed && typeof rpDoc.observed === "object" ? rpDoc.observed : {},
      autoRelease: rpDoc.observed && typeof rpDoc.observed.auto_release === "boolean" ? rpDoc.observed.auto_release : null,
      reviewInfo: reviewInfoModel(secretsItems())
    };
    h += '<div class="stores">' + storeSectionHtml("ios", ctx) + storeSectionHtml("android", ctx) + "</div>";
    if (listing && Array.isArray(listing.errors) && listing.errors.length) h += '<p class="sub bad">' + esc(tr("review.listing.errors", { n: listing.errors.length })) + ": " + esc(listing.errors.join(" · ").slice(0, 200)) + "</p>";
    if (ctx.fields.other.length) h += '<details class="other-lines"><summary class="sub">' + esc(tr("review.listing.other")) + "</summary><pre class=\"notes\">" + esc(ctx.fields.other.join("\n")) + "</pre></details>";
    // 스토어와 달라진 것(항목 21) + validate 결과
    var diff = listing && Array.isArray(listing.diff) ? listing.diff : [];
    h += '<div class="changes"><b>' + esc(tr("review.changes")) + "</b> " + (diff.length ? '<pre class="notes">' + esc(diff.join("\n")) + "</pre>" : '<span class="sub">' + esc(tr("review.changes_none")) + "</span>") + "</div>";
    if (state.store.validate) {
      var v = state.store.validate;
      h += '<div class="validate ' + (v.ok ? "ok" : "bad") + '" data-validate><b>' + esc(v.ok ? tr("review.validate_ok") : tr("review.validate_failed", { code: isNum(v.exit) ? v.exit : DASH })) + "</b>"
        + (v.lines && v.lines.length ? '<pre class="notes">' + esc(v.lines.join("\n")) + "</pre>" : "") + "</div>";
    }
    // 제출 조건(체크박스 · 관리형 게시 · 빌드 번호)과 «심사 제출» 은 **바텀시트**로 갔다(§4.2 ·
    // AC-D6). 이 패널은 상태 화면의 읽기 전용 배치로 남는다 — 진단용 두 작업만 여기서 돈다.
    var busy = state.store.busy;
    var canJob = !!state.token && !busy;
    h += '<div class="actions">'
      + '<button type="button" class="btn" data-validate-listing' + (canJob && listing && listing.configured !== false && state.store.listingStatus !== 404 ? "" : " disabled") + ">" + esc(tr(busy === "validate" ? "review.validating" : "review.validate")) + "</button>"
      + '<button type="button" class="btn" data-plan-review' + (canJob ? "" : " disabled") + ">" + esc(tr(busy === "review-plan" ? "review.planning" : "review.plan")) + "</button>"
      + (state.store.reviewError ? '<span class="bad" data-review-error>' + esc(state.store.reviewError) + "</span>" : "")
      + "</div>"
      + '<p class="sub">' + esc(tr("review.submit_hint", { n: isNum(profile.plan_max_age_minutes) ? profile.plan_max_age_minutes : 30 })) + "</p>"
      + (rp ? '<p class="sub" data-review-plan-line>' + esc(tr("review.plan_running", { id: rp.job_id, state: stateWord(rp.state, lang) })) + "</p>" : "");
    h += '<p class="sub policy">' + esc(tr("review.policy")) + "</p></div></details>";
    return h;
  }
  /** 스토어 심사 상태(M5s §4.4) — 읽기 전용 두 줄과 「새로 조회」. status 역할이 없으면 빈 글. */
  function storeCheckHtml(r, profile) {
    var lang = L(), m = storeCheckModel(r, profile, lang);
    if (!m) return "";
    var maxAge = isNum(profile.plan_max_age_minutes) ? profile.plan_max_age_minutes : 30;
    var h = '<div class="store-check" data-store-check data-stale="' + (m.stale ? "1" : "0") + '"><b>' + esc(tr("store_check.title")) + "</b> ";
    if (m.present) h += '<span class="sub" data-store-check-age>' + esc(tr("store_check.checked", { age: m.age, id: m.jobId != null ? m.jobId : DASH })) + "</span>"
      + (m.jobStateOk ? "" : ' <span class="bad" data-store-check-job-state="' + esc(m.jobState || "") + '">' + esc(m.jobStateText) + "</span>");
    if (m.lastFailed) h += '<p class="bad" data-store-check-failed="' + esc(m.lastFailed.state) + '">' + esc(tr("store_check.last_failed", { id: m.lastFailed.id, state: m.lastFailed.text, older: m.present })) + "</p>";
    h += '<ul class="plain">' + m.platforms.map(function (p) {
      var glyph = { ok: "✓", na: "·", running: "▶", bad: "✗", none: "·" }[p.tone] || "·";
      return '<li data-store-check-platform="' + esc(p.platform) + '" data-state="' + esc(p.state) + '"><span>' + esc(tr("review.check." + p.platform)) + "</span> "
        + '<span class="pill v-' + esc(p.tone) + '"><span class="g" aria-hidden="true">' + glyph + "</span>" + esc(p.text) + "</span> "
        + '<span class="mono">' + esc(p.version) + " (" + esc(p.build) + ")</span>"
        + (p.raw ? ' <span class="sub mono" data-store-check-raw>' + esc(p.raw) + "</span>" : "") + "</li>";
    }).join("") + "</ul>";
    if (!m.present) h += '<p class="sub" data-store-check-none>' + esc(tr("store_check.none")) + "</p>";
    else if (m.docError) h += '<p class="sub bad">' + esc(tr("store_check.doc_error", { detail: m.docError })) + "</p>";
    else if (m.stale) h += '<p class="sub" data-store-check-stale>' + esc(tr("store_check.stale", { n: maxAge })) + "</p>";
    if (m.checking) h += '<p class="sub" data-store-check-running>' + esc(tr("store_check.checking", { id: m.checking.id, state: stateWord(m.checking.state, lang) })) + "</p>";
    var busy = state.store.busy;
    h += '<div class="actions"><button type="button" class="btn" data-store-check-refresh' + (state.token && !busy ? "" : " disabled") + ">"
      + esc(tr(busy === "status" ? "store_check.refreshing" : "store_check.refresh")) + "</button></div></div>";
    return h;
  }
  function unsafeBannerHtml() {
    var b = bannerDecision(releaseDoc());
    if (!b.show) return "";
    return '<div class="banner bad unsafe" role="alert" data-unsafe-banner="' + esc(b.reason) + '"><span class="g" aria-hidden="true">✗</span><b>' + esc(tr(b.reason === "auto_release" ? "review.banner.auto_release" : "review.banner.unsafe", { version: b.version })) + "</b></div>";
  }


  // ── 행동 ──
  function verifyAll() {
    if (!state.token || state.store.verifying) return;
    var repo = state.store.repo;
    state.store.verifying = true; renderStore();
    storeApi().verify(repo, []).then(function (res) {
      state.store.verifying = false;
      if (res.ok) toast(tr("secrets.verify_done"));
      else { toast(tr("secrets.verify_call_failed", { detail: storeErrorDetail(res) })); if (res.status === 401 || res.status === 403) tokenRejectedFor(res); }
      return loadStore();
    }).catch(function () { state.store.verifying = false; toast(tr("secrets.verify_call_failed", { detail: "network" })); renderStore(); });
  }
  function fetchRemote() {
    if (!state.token || state.store.fetching) return;
    var repo = state.store.repo;
    state.store.fetching = true; renderStore();
    storeApi().fetchRemote(repo).then(function (res) {
      state.store.fetching = false;
      if (res.ok) {
        state.store.fetchError = null;
        if (res.body && state.store.doc) { if (res.body.mirror) state.store.doc.mirror = res.body.mirror; if (res.body.branches) state.store.doc.branches = res.body.branches; }
        toast(tr("source.fetch_done"));
      } else {
        state.store.fetchError = storeErrorDetail(res);
        if (res.status === 401 || res.status === 403) tokenRejectedFor(res);
      }
      return loadStore();
    }).catch(function () { state.store.fetching = false; state.store.fetchError = "network"; renderStore(); });
  }
  function putSecretFile(secret, fileName, files) {
    var item = secretsItems().filter(function (it) { return it.name === secret; })[0];
    var verdict = dropAccept(item, files, state.admin);
    if (!verdict.ok) { toast(tr(verdict.reason, verdict.args)); return; }
    var file = files[0], repo = state.store.repo, label = fileName ? secret + "/" + fileName : secret;
    toast(tr("secrets.saving"));
    file.arrayBuffer().then(function (buf) {
      return storeApi().putSecret(repo, secret, buf, "application/octet-stream", fileName);
    }).then(function (res) {
      if (res.ok) toast(tr("secrets.saved", { name: label }));
      else { toast(tr("secrets.save_failed", { name: label, detail: storeErrorDetail(res) })); if (res.status === 401 || res.status === 403) tokenRejectedFor(res); }
      return loadStore();
    }).catch(function () { toast(tr("secrets.save_failed", { name: label, detail: "network" })); });
  }
  // 값 비밀 대화상자(항목 30). 입력칸은 닫힐 때마다 비운다 — 값은 보내는 순간 말고는 어디에도 없다.
  function openSecretDialog(name) {
    if (!state.admin) { toast(tr("secrets.reject.admin")); return; }
    var dlg = $("#secret-dialog"), input = $("#secret-input");
    if (!dlg) return;
    state.store.dialogSecret = name;
    $("[data-secret-title]").textContent = tr("secrets.dialog_title", { name: name });
    $("[data-secret-status]").textContent = "";
    input.value = "";
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
    input.focus();
  }
  function submitSecretDialog() {
    var dlg = $("#secret-dialog"), input = $("#secret-input"), status = $("[data-secret-status]");
    var name = state.store.dialogSecret, value = input.value;
    if (!value || !value.trim()) { status.textContent = tr("secrets.empty_value"); return; }
    status.textContent = tr("secrets.saving");
    storeApi().putSecret(state.store.repo, name, value, "text/plain; charset=utf-8").then(function (res) {
      input.value = "";
      if (res.ok) { dlg.close(); toast(tr("secrets.saved", { name: name })); }
      else { status.textContent = tr("secrets.save_failed", { name: name, detail: storeErrorDetail(res) }); if (res.status === 401 || res.status === 403) tokenRejectedFor(res); }
      return loadStore();
    }).catch(function () { input.value = ""; status.textContent = tr("secrets.save_failed", { name: name, detail: "network" }); });
  }
  // ── 행동: plan · validate · review plan · submit (항목 23 · 28) ──
  function jobCall(kind, run, after) {
    if (!state.token || state.store.busy) return;
    var repo = state.store.repo;
    state.store.busy = kind; state.store.reviewError = null; state.store.reviewCode = null; renderStore();
    run(storeApi(), repo).then(function (res) {
      state.store.busy = null;
      if (res.ok) { after(res); }
      else {
        // 409 는 서버의 규칙이다 — 코드를 그대로 버튼 옆에 쓰고, 돌아가지 않는다. 시트의
        // «남은 것» 은 그 **코드**를 다시 쓴다(E11 — 프리셋이 listing_json 을 모른다).
        if (kind === "plan") state.store.planError = refusalText(res, L());
        else {
          state.store.reviewError = refusalText(res, L());
          var b = res.body && typeof res.body === "object" ? res.body : {};
          state.store.reviewCode = b.code || b.error_code || null;
        }
        if (res.status === 401 || res.status === 403) tokenRejectedFor(res);
      }
      return loadStore({ listing: kind === "validate" });
    }).catch(function () { state.store.busy = null; state.store.reviewError = "network"; state.store.reviewCode = null; renderStore(); });
  }
  /** 이 회차의 build_name — 플랜 항목, 없으면 plan.json 의 것. 첫 사용(플랜 없음)엔 "". */
  function knownPlanVersion() {
    var r = releaseDoc(), plan = r && r.plan, doc = planEntryDoc(plan) || {};
    return plan && plan.build_name != null ? String(plan.build_name) : (doc.build_name != null ? String(doc.build_name) : "");
  }
  /**
   * «Refresh (release-plan)». 버전을 알면 한 번에 보내고, 모르면(첫 사용) 버전을 묻는 대화상자다 —
   * 서버는 빈 build_name 을 400 으로 거절하고, 그 오류는 접힌 회색 행 속에 숨어 아무 반응이 없어 보였다.
   */
  function refreshPlan(buildName) {
    var version = buildName != null ? buildName : knownPlanVersion();
    if (!version) { openPlanDialog(); return; }
    jobCall("plan", function (api, repo) { return api.plan(repo, { build_name: version, ref: currentProfile().default_branch || "main" }); }, function (res) {
      state.store.planError = null; toast(tr("review.job_started", { id: res.body && res.body.job_id != null ? res.body.job_id : DASH }));
    });
  }
  // ── 플랜 버전 대화상자 — «Store snapshot for which version?» ──
  function openPlanDialog() {
    var dlg = $("#plan-dialog"), input = $("#plan-version");
    if (!dlg || !input) return;
    input.value = planVersionGuess(releaseDoc(), state.store.github);
    $("[data-plan-status]").textContent = "";
    renderPlanDialogState();
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", ""); }
    input.focus(); input.select();
  }
  /** Go 는 `major.minor.patch` 꼴일 때만 열린다 — 빈 값도, `1.0` 도 아니다. */
  function renderPlanDialogState() {
    var go = $("#plan-dialog [data-plan-go]"), input = $("#plan-version"), st = $("#plan-dialog [data-plan-version-state]");
    if (!go || !input) return;
    var v = input.value.trim(), ok = PLAN_VERSION_RE.test(v);
    go.disabled = !ok || !state.token || !!state.store.busy;
    go.textContent = state.store.busy === "plan" ? tr("store.refreshing_plan") : tr("store.plan_dialog.go");
    if (st) { st.textContent = v && !ok ? tr("store.plan_dialog.bad") : ""; st.className = "nstate" + (v && !ok ? " bad" : ""); }
  }
  function submitPlanDialog() {
    var dlg = $("#plan-dialog"), input = $("#plan-version");
    if (!dlg || !input) return;
    var v = input.value.trim();
    if (!PLAN_VERSION_RE.test(v) || !state.token || state.store.busy) return;
    dlg.close();   // 거절은 Store 행 머리에 빨갛게 온다
    refreshPlan(v);
  }
  // ── W2 새 버전 대화상자 (§3.2 · R3 · R4) ─────────────────────────────────────
  // 묻는 것은 버전 이름뿐이다(R3). 트랙 · dry-run · 빌드 번호는 여기 없다. 체크를 끄면 그 스토어는
  // 본문에서 빠지고(E2), 이름은 꼴이 맞고 라이브보다 커야 «만들기» 가 열린다.
  function versionListNow() { return versionListModel(state.store.versions, L(), now()); }
  function openVersionDialog(prefill) {
    var dlg = $("#version-dialog");
    if (!dlg) return;
    var m = versionListNow();
    var chosen = {};
    m.platforms.forEach(function (p) {
      var value = prefill && prefill[p] != null ? String(prefill[p]) : (m.hints[p] || "");
      chosen[p] = { on: prefill ? prefill[p] != null : true, name: value };
    });
    state.store.newVersion = chosen;
    state.store.createError = null;
    renderVersionFields();
    renderVersionDialogState();
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", ""); }
    var first = $("#version-dialog input[data-version-name]");
    if (first) { first.focus(); first.select(); }
  }
  /** 칸은 플랜이 아는 스토어만 둔다(E2) — 둘 다 모르면 둘 다. 힌트는 라이브 + patch 다. */
  function renderVersionFields() {
    var wrap = $("#version-dialog [data-version-fields]");
    if (!wrap) return;
    var m = versionListNow(), nv = state.store.newVersion || {};
    var label = { ios: "App Store · iOS", android: "Google Play · Android" };
    wrap.innerHTML = m.platforms.map(function (p) {
      var f = nv[p] || { on: true, name: "" };
      var hint = m.live[p] ? tr("version.dialog.hint", { version: m.live[p] }) : tr("version.dialog.no_hint");
      return '<div class="nbox vfield" data-version-field="' + p + '">'
        + '<label class="ck"><input type="checkbox" data-version-check="' + p + '"' + (f.on ? " checked" : "") + "> " + esc(label[p]) + "</label>"
        + '<input id="version-' + p + '" type="text" inputmode="decimal" autocomplete="off" spellcheck="false" placeholder="1.0.1"'
        + ' data-version-name="' + p + '" value="' + esc(f.name) + '"' + (f.on ? "" : " disabled") + ' aria-describedby="version-' + p + '-state">'
        + '<span class="sub">' + esc(hint) + "</span>"
        + '<span id="version-' + p + '-state" class="nstate" data-version-state="' + p + '"></span></div>';
    }).join("");
  }
  /** «만들기» 가 열리는 조건 — 스토어 하나 이상 · 고른 이름이 전부 꼴에 맞고 라이브보다 큼. */
  function versionDialogDecision() {
    var m = versionListNow(), nv = state.store.newVersion || {};
    var chosen = Object.keys(nv).filter(function (p) { return nv[p].on; });
    var reasons = {}, ok = chosen.length > 0;
    chosen.forEach(function (p) {
      var r = versionNameCheck(nv[p].name, m.live[p]);
      if (!r.ok) { ok = false; reasons[p] = r.reason; }
    });
    return { ok: ok, chosen: chosen, reasons: reasons, live: m.live };
  }
  function versionReasonText(platform, reason, live) {
    if (reason === "not_greater") return tr("version.dialog.reason.not_greater", { version: live[platform] || DASH });
    return tr("version.dialog.reason." + (reason === "pattern" ? "pattern" : "empty"));
  }
  function renderVersionDialogState() {
    var go = $("#version-dialog [data-version-go]"), st = $("#version-dialog [data-version-status]");
    if (!go) return;
    var d = versionDialogDecision();
    go.disabled = !d.ok || !state.admin || !!state.store.creating;
    go.textContent = tr(state.store.creating ? "version.dialog.creating" : "version.dialog.go");
    var first = null;
    Object.keys(state.store.newVersion || {}).forEach(function (p) {
      var el = $('#version-dialog [data-version-state="' + p + '"]');
      if (!el) return;
      var reason = d.reasons[p];
      var text = reason ? versionReasonText(p, reason, d.live) : "";
      el.textContent = text; el.className = "nstate" + (reason ? " bad" : "");
      if (text && !first) first = text;
    });
    if (!st) return;
    var err = state.store.createError;
    if (err) {
      st.className = "dlg-status sub bad";
      st.innerHTML = esc(err.text) + (err.id != null
        ? ' <a class="btn" href="' + esc(storeHash(state.store.repo, "version", err.id)) + '" data-version-exists-open="' + esc(String(err.id)) + '">' + esc(tr("version.row.open")) + "</a>" : "");
      return;
    }
    st.className = "dlg-status sub";
    st.textContent = !state.admin ? tr("version.list.new_hint.admin")
      : d.ok ? "" : (d.chosen.length ? first || "" : tr("version.dialog.reason.no_store"));
  }
  function submitVersionDialog() {
    var d = versionDialogDecision();
    if (!d.ok || !state.admin || state.store.creating) return;
    var nv = state.store.newVersion, body = {}, repo = state.store.repo;
    d.chosen.forEach(function (p) { body[p + "_version"] = String(nv[p].name).trim(); });
    state.store.creating = true; state.store.createError = null;
    renderVersionDialogState();
    storeApi().versionCreate(repo, body).then(function (res) {
      state.store.creating = false;
      if (res.ok) {
        var dlg = $("#version-dialog");
        if (dlg && dlg.open) dlg.close();
        state.store.versions = null;
        var id = res.body && typeof res.body === "object" ? res.body.id : null;
        if (id != null) { location.hash = storeHash(repo, "version", id); return; }
        loadStore();
        return;
      }
      if (res.status === 401 || res.status === 403) tokenRejectedFor(res);
      var b = res.body && typeof res.body === "object" ? res.body : {};
      var code = b.error_code || b.code || null;
      // 같은 이름의 드래프트가 이미 있으면(E3) 서버가 그 번호를 준다 — 새로 만들지 말고 열게 한다
      state.store.createError = code === "version_exists" && b.id != null
        ? { code: code, id: b.id, text: tr("version.dialog.exists", { id: b.id }) }
        : { code: code, id: null, text: tr("version.dialog.failed", { detail: refusalText(res, L()) }) };
      renderVersionDialogState();
    }).catch(function () {
      state.store.creating = false;
      state.store.createError = { code: null, id: null, text: tr("version.dialog.failed", { detail: "network" }) };
      renderVersionDialogState();
    });
  }
  // ── «버리기» 확인 (§3.2 · AC-C8) ────────────────────────────────────────────
  function openDiscardDialog(id) {
    var dlg = $("#version-discard-dialog");
    if (!dlg) return;
    var m = versionListNow();
    var row = m.drafts.filter(function (r) { return String(r.id) === String(id); })[0];
    var v = state.store.version;
    var title = row ? row.title : v && String(v.id) === String(id) ? versionTitle(v.ios_version, v.android_version) : "#" + id;
    state.store.discardTarget = id;
    var body = $("#version-discard-dialog [data-discard-body]");
    if (body) body.textContent = tr("version.discard.body", { version: title });
    var st = $("#version-discard-dialog [data-discard-status]");
    if (st) { st.textContent = ""; st.className = "dlg-status sub"; }
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", ""); }
  }
  function submitDiscardDialog() {
    var id = state.store.discardTarget, repo = state.store.repo;
    if (id == null || state.store.discarding) return;
    state.store.discarding = true;
    storeApi().versionDiscard(repo, id).then(function (res) {
      state.store.discarding = false;
      var st = $("#version-discard-dialog [data-discard-status]");
      if (res.ok) {
        var dlg = $("#version-discard-dialog");
        if (dlg && dlg.open) dlg.close();
        state.store.discardTarget = null; state.store.versions = null;
        if (state.store.sub === "version" && String(state.store.versionId) === String(id)) { location.hash = storeHash(repo, "versions"); return; }
        loadStore();
        return;
      }
      if (res.status === 401 || res.status === 403) tokenRejectedFor(res);
      if (st) { st.textContent = tr("version.discard.failed", { detail: refusalText(res, L()) }); st.className = "dlg-status sub bad"; }
    }).catch(function () {
      state.store.discarding = false;
      var st2 = $("#version-discard-dialog [data-discard-status]");
      if (st2) { st2.textContent = tr("version.discard.failed", { detail: "network" }); st2.className = "dlg-status sub bad"; }
    });
  }
  function validateListing() {
    var r = releaseDoc(), plan = r && r.plan, doc = planEntryDoc(plan) || {};
    var body = { build_name: plan && plan.build_name != null ? String(plan.build_name) : "", build: isNum(doc.n) ? String(doc.n) : "" };
    jobCall("validate", function (api, repo) { return api.validateListing(repo, body); }, function (res) {
      var b = res.body && typeof res.body === "object" ? res.body : {};
      state.store.validate = { ok: b.ok === true, lines: Array.isArray(b.lines) ? b.lines : [], exit: isNum(b.exit) ? b.exit : null };
    });
  }
  /** 「새로 조회」 — status 역할의 잡 하나(`POST …/release/status`). 이 회차의 버전을 알면 그 이름을 싣는다. */
  function checkStoreStatus() {
    var name = knownPlanVersion();
    var body = name ? { build_name: name } : {};
    jobCall("status", function (api, repo) { return api.checkStatus(repo, body); }, function (res) {
      toast(tr("review.job_started", { id: res.body && res.body.job_id != null ? res.body.job_id : DASH }));
    });
  }
  function planReview() {
    var body = reviewBody("plan", reviewChoicesCtx());
    jobCall("review-plan", function (api, repo) { return api.review(repo, body); }, function (res) {
      toast(tr("review.job_started", { id: res.body && res.body.job_id != null ? res.body.job_id : DASH }));
    });
  }
  /** «심사 제출…» — 시트가 연다. 조건은 `sheetModel.canSubmit` 하나이고, 본문은 그 모델의
      `submitBody` 그대로다(버전 id 와 이 버전의 build_name 이 들어 있다). */
  function openSubmitDialog() {
    if (!sheetNow().canSubmit) return;
    var dlg = $("#submit-dialog");
    if (!dlg) return;
    var m = sheetNow();
    $("[data-submit-title]").textContent = tr("review.dialog_title", { version: m.head.ver, build: m.planN != null ? m.planN : DASH });
    $("[data-submit-body]").textContent = tr("review.dialog_body", { targets: targetsText(state.store.review.platforms) });
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
  }
  function submitReview() {
    var dlg = $("#submit-dialog");
    if (dlg) dlg.close();
    var m = sheetNow();
    if (!m.canSubmit) return;   // 대화상자가 열린 사이 조건이 바뀌었을 수 있다
    var body = m.submitBody;
    jobCall("submit", function (api, repo) { return api.review(repo, body); }, function (res) {
      // 보낸 뒤 확인은 지운다 — 한 확인이 다음 되돌릴 수 없는 일까지 넘어가지 않는다(항목 28)
      state.store.review.managed = false; state.store.review.typedN = "";
      toast(tr("review.submitted_toast", { id: res.body && res.body.job_id != null ? res.body.job_id : DASH }));
    });
  }
  // ── 행동: 드라이버 Start · Confirm N · Abort · Retry · 예행 (항목 26 · 28 · 35) ──
  function driverCall(kind, run, after, onFail) {
    if (!state.token || state.store.busy) return;
    var repo = state.store.repo;
    state.store.busy = kind; state.store.driverError = null; renderStore(); renderConfirmNState();
    run(storeApi(), repo).then(function (res) {
      state.store.busy = null;
      if (res.ok) after(res);
      else {
        // 409 는 서버의 규칙이다 — 코드를 그대로 쓰고, 돌아가지 않는다
        state.store.driverError = refusalText(res, L());
        if (onFail) onFail(res);
        if (res.status === 401 || res.status === 403) tokenRejectedFor(res);
      }
      return loadStore();
    }).catch(function () { state.store.busy = null; state.store.driverError = "network"; renderStore(); renderConfirmNState(); });
  }
  function startDriver() {
    var m = driverModel();
    if (!driverActions(m, driverCtx()).start.enabled) return;
    var f = state.store.driverForm, body = { build_name: driverFormVersion() };
    if (f.track) body.android_track = f.track;
    if (f.dryRun) body.dry_run = true;
    if (nMode() === "auto") body.build_number = "auto";   // S2 를 서버가 플랜의 N 으로 이어 준다
    driverCall("start", function (api, repo) { return api.driverStart(repo, body); }, function (res) {
      state.store.driverForm = { version: null, track: "", dryRun: false }; state.store.driverDialogKey = null;
      toast(tr("driver.started_toast", { id: res.body && res.body.release_id != null ? res.body.release_id : DASH }));
    });
  }
  function abortDriver() {
    var m = driverModel();
    if (!driverActions(m, driverCtx()).abort.enabled) return;
    driverCall("abort", function (api, repo) { return api.driverAbort(repo, { build_name: m.version }); }, function () { toast(tr("driver.aborted_toast")); });
  }
  function retryDriver() {
    var m = driverModel();
    if (!driverActions(m, driverCtx()).retry.enabled) return;
    driverCall("retry", function (api, repo) { return api.driverRetry(repo, { build_name: m.version }); }, function () { toast(tr("driver.retried_toast")); });
  }
  function rehearseUpload() {
    if (!driverActions(driverModel(), driverCtx()).rehearsal.enabled) return;
    var body = rehearsalBody(releaseDoc());
    driverCall("rehearsal", function (api, repo) { return api.upload(repo, body); }, function (res) {
      toast(tr("driver.rehearsal_toast", { id: res.body && res.body.job_id != null ? res.body.job_id : DASH }));
    });
  }
  /** S2 의 N 대화상자(항목 28) — 회차마다 한 번 저절로, 그 뒤엔 «Confirm build number…» 가 다시 연다. */
  function maybeOpenConfirmN() {
    var m = driverModel();
    if (!m.dialog) return;
    var key = state.store.repo + "/" + m.version + "/" + m.planN;
    if (state.store.driverDialogKey === key) return;
    state.store.driverDialogKey = key;
    openConfirmN();
  }
  function openConfirmN() {
    var m = driverModel(), dlg = $("#confirm-n-dialog"), input = $("#driver-n");
    if (!m.dialog || !dlg) return;
    var auto = nMode() === "auto";
    $("[data-confirm-n-title]").textContent = tr("driver.confirm.title", { version: m.version });
    $("[data-confirm-n-body]").textContent = tr(auto ? "driver.confirm.body_auto" : "driver.confirm.body", { n: m.planN });
    $("[data-confirm-n-status]").textContent = "";
    var box = dlg.querySelector(".nbox"); if (box) box.hidden = auto;
    input.value = state.store.driverN || "";
    renderConfirmNState();
    if (!dlg.open) { if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", ""); }
    input.focus();
  }
  /** Confirm 버튼 · N 상태만 제자리에서 갱신. 맞는 N 만 연다 — 글자 그대로. */
  function renderConfirmNState() {
    var go = $("#confirm-n-dialog [data-confirm-n-go]"), st = $("#confirm-n-dialog [data-driver-n-state]");
    if (!go) return;
    var m = driverModel(), d = confirmNDecision(state.store.driverN, m.planN, nMode()), a = driverActions(m, driverCtx()).confirm;
    go.disabled = !a.enabled;
    go.title = a.enabled ? "" : driverReasons(a);
    go.textContent = state.store.busy === "confirm" ? tr("driver.confirming") : m.planN != null ? tr("driver.confirm.go", { n: m.planN }) : tr("driver.confirm.go_empty");
    if (st) {
      st.textContent = d.state === "empty" || d.state === "auto" ? "" : d.state === "ok" ? tr("review.n_ok", { n: m.planN }) : d.state === "mismatch" ? tr("review.n_mismatch", { n: m.planN }) : tr("review.n_unknown");
      st.className = "nstate" + (d.state === "ok" ? " ok" : d.state === "empty" || d.state === "auto" ? "" : " bad");
    }
  }
  function confirmDriverN() {
    var m = driverModel();
    if (!driverActions(m, driverCtx()).confirm.enabled) return;   // 대화상자가 열린 사이 회차가 바뀌었을 수 있다
    var typed = state.store.driverN, dlg = $("#confirm-n-dialog"), send = nSendValue(nMode(), typed), shown = send === "auto" ? m.planN : typed;
    driverCall("confirm", function (api, repo) { return api.driverConfirm(repo, { build_name: m.version, build_number: send }); }, function () {
      state.store.driverN = "";   // 한 확인은 한 번만 쓴다(항목 28)
      if (dlg && dlg.open) dlg.close();
      toast(tr("driver.confirmed_toast", { n: shown }));
    }, function (res) { var st = $("[data-confirm-n-status]"); if (st) st.textContent = refusalText(res, L()); });
  }
  function wireStore() {
    var st = $("#store");
    if (!st) return;
    st.addEventListener("click", function (ev) {
      var t = ev.target.closest("[data-golive],[data-enter-store],[data-goto-settings],[data-verify-all],[data-fetch-remote],[data-set-value],[data-store-refresh],[data-plan-refresh],[data-plan-other],[data-validate-listing],[data-plan-review],[data-sheet-submit],[data-sheet-toggle],[data-sheet-fix],[data-driver-abort],[data-driver-retry],[data-driver-confirm-open],[data-upload-rehearsal],[data-n-mode],[data-version-new],[data-version-discard],[data-version-retry],[data-field-revert],[data-listing-retry]");
      if (!t) return;
      if (t.closest("summary")) ev.preventDefault();  // 머리의 버튼은 행을 여닫지 않는다
      // ── 출시 예약(M5s §4.5) — 영역 밖의 `data-golive` 는 아무 일도 하지 않는다 ──
      if (t.hasAttribute("data-golive")) {
        // 영역은 부모 쪽에서 찾는다 — `closest` 는 자기 자신을 포함해, 영역 표시를 단 버튼이
        // 스스로를 영역 안으로 칠 수 있었다(#255 검증 P2)
        if (t.disabled || !t.parentElement || !t.parentElement.closest("[data-golive-sheet]")) return;
        var act = t.getAttribute("data-golive");
        if (act === "open") goliveOpen();
        else if (act === "close") { var gf = goliveForm(); gf.open = false; gf.typed = ""; gf.at = ""; renderStore(); }
        else if (act === "go") goliveGo();
        else if (act === "cancel") goliveCancel(parseInt(t.getAttribute("data-golive-job"), 10));
        return;
      }
      // ── 바텀시트(§4.2) ──
      if (t.hasAttribute("data-sheet-toggle")) { setSheetOpen(!sheetOpen()); renderStore(); return; }
      if (t.hasAttribute("data-sheet-submit")) { if (!t.disabled) { state.lastTrigger = t; openSubmitDialog(); } return; }
      if (t.hasAttribute("data-sheet-fix")) { if (!t.disabled) sheetGoFix(t.getAttribute("data-fix-anchor"), t.getAttribute("data-fix-route")); return; }
      if (t.hasAttribute("data-field-revert")) { if (!t.disabled) revertListingField(t.getAttribute("data-field-revert")); return; }
      if (t.hasAttribute("data-listing-retry")) { flushListingSave(); return; }
      if (t.hasAttribute("data-version-new")) { if (!t.disabled) { state.lastTrigger = t; openVersionDialog(null); } return; }
      if (t.hasAttribute("data-version-discard")) { if (!t.disabled) { state.lastTrigger = t; openDiscardDialog(parseInt(t.getAttribute("data-version-discard"), 10)); } return; }
      if (t.hasAttribute("data-version-retry")) {
        // 실패한 드래프트는 이름을 안 붙잡는다(§15) — 같은 이름으로 다시 만들 수 있다
        if (t.disabled) return;
        var again = versionListNow().drafts.filter(function (r) { return String(r.id) === t.getAttribute("data-version-retry"); })[0];
        state.lastTrigger = t;
        openVersionDialog(again ? { ios: again.ios, android: again.android } : null);
        return;
      }
      if (t.hasAttribute("data-enter-store")) { if (!t.disabled) { state.store.screen = "store"; if (state.store.gateReturn) { goBackToGateReturn(); return; } renderStore(); } return; }
      if (t.hasAttribute("data-goto-settings")) { state.store.screen = "settings"; renderStore(); return; }
      if (t.hasAttribute("data-verify-all")) { verifyAll(); return; }
      if (t.hasAttribute("data-fetch-remote")) { fetchRemote(); return; }
      if (t.hasAttribute("data-store-refresh")) { loadStore({ listing: true }); return; }
      if (t.hasAttribute("data-plan-refresh")) { if (!t.disabled) { state.lastTrigger = t; refreshPlan(); } return; }
      if (t.hasAttribute("data-plan-other")) { if (!t.disabled) { state.lastTrigger = t; openPlanDialog(); } return; }
      if (t.hasAttribute("data-validate-listing")) { validateListing(); return; }
      if (t.hasAttribute("data-plan-review")) { planReview(); return; }
      if (t.hasAttribute("data-driver-abort")) { if (!t.disabled) abortDriver(); return; }
      if (t.hasAttribute("data-driver-retry")) { if (!t.disabled) retryDriver(); return; }
      if (t.hasAttribute("data-driver-confirm-open")) { state.lastTrigger = t; openConfirmN(); return; }
      if (t.hasAttribute("data-n-mode")) { state.store.nMode = t.getAttribute("data-n-mode"); state.store.review.typedN = ""; state.store.driverN = ""; renderStore(); return; }
      if (t.hasAttribute("data-upload-rehearsal")) { if (!t.disabled) rehearseUpload(); return; }
      if (t.hasAttribute("data-set-value")) { state.lastTrigger = t; openSecretDialog(t.getAttribute("data-set-value")); }
    });
    st.addEventListener("click", function (ev) {
      var t = ev.target.closest("[data-store-check-refresh]");
      if (t && !t.disabled) checkStoreStatus();
    });
    st.addEventListener("input", function (ev) {
      // 문안 칸 — 800 ms 디바운스로 그 키만 보낸다(§3.2 · AC-C6)
      var fieldId = ev.target.getAttribute && ev.target.getAttribute("data-listing-field");
      if (fieldId) { if (!ev.target.readOnly) listingFieldTyped(fieldId, ev.target.value); return; }
      if (ev.target.hasAttribute && ev.target.hasAttribute("data-driver-version")) { state.store.driverForm.version = ev.target.value; renderDriverState(); return; }
      if (ev.target.hasAttribute && ev.target.hasAttribute("data-driver-track")) { state.store.driverForm.track = ev.target.value; return; }
      if (ev.target.id === "golive-n" || ev.target.id === "golive-at") {
        var gform = goliveForm();
        if (ev.target.id === "golive-n") gform.typed = ev.target.value; else gform.at = ev.target.value;
        renderGoliveState();
        return;
      }
      if (ev.target.id !== "sheet-n") return;
      state.store.review.typedN = ev.target.value;   // 기억하지 않는다 — state 에만, 새 플랜이 오면 지워진다
      renderSheetState();
    });
    st.addEventListener("submit", function (ev) {
      if (ev.target.hasAttribute && ev.target.hasAttribute("data-driver-start")) { ev.preventDefault(); startDriver(); }
    });
    st.addEventListener("change", function (ev) {
      if (ev.target.hasAttribute && ev.target.hasAttribute("data-driver-dry")) { state.store.driverForm.dryRun = !!ev.target.checked; return; }
      if (ev.target.hasAttribute && (ev.target.hasAttribute("data-golive-platform") || ev.target.hasAttribute("data-golive-when"))) {
        var gfm = goliveForm();
        if (ev.target.hasAttribute("data-golive-platform")) gfm.platform = ev.target.getAttribute("data-golive-platform");
        else { gfm.when = ev.target.getAttribute("data-golive-when"); if (gfm.when === "now") gfm.at = ""; }
        renderStore();
        return;
      }
      var check = ev.target.getAttribute && ev.target.getAttribute("data-review-check");
      if (check) {
        var rv = state.store.review, on = !!ev.target.checked;
        if (check === "ios") rv.platforms.ios = on;
        else if (check === "android") { rv.platforms.android = on; if (!on) rv.managed = false; }
        else if (check === "managed") rv.managed = on;
        else if (check === "full") rv.listingFull = on;
        else if (check === "phased") rv.phased = on;
        if (check === "android" && !on) { var m = $('#release-sheet [data-review-check="managed"]'); if (m) m.checked = false; }
        renderSheetState();
        return;
      }
      var zone = ev.target.closest("[data-drop]");
      if (!zone || ev.target.type !== "file") return;
      var files = ev.target.files;
      putSecretFile(zone.getAttribute("data-drop"), zone.getAttribute("data-drop-file"), files);
      ev.target.value = "";
    });
    ["dragenter", "dragover"].forEach(function (kind) {
      st.addEventListener(kind, function (ev) {
        var zone = ev.target.closest("[data-drop]");
        if (!zone) return;
        ev.preventDefault();
        if (!zone.classList.contains("disabled")) zone.classList.add("over");
      });
    });
    st.addEventListener("dragleave", function (ev) { var zone = ev.target.closest("[data-drop]"); if (zone) zone.classList.remove("over"); });
    st.addEventListener("drop", function (ev) {
      var zone = ev.target.closest("[data-drop]");
      if (!zone) return;
      ev.preventDefault(); zone.classList.remove("over");
      if (zone.classList.contains("disabled")) { toast(tr("secrets.reject.admin")); return; }
      putSecretFile(zone.getAttribute("data-drop"), zone.getAttribute("data-drop-file"), ev.dataTransfer ? ev.dataTransfer.files : null);
    });
    st.addEventListener("toggle", function (ev) {
      var d = ev.target;
      if (!d || !d.classList || !d.classList.contains("srow") || !d.hasAttribute("data-row")) return;
      var rendered = d.dataset.renderedOpen === "1";
      if (d.open === rendered) return;  // 렌더가 정한 상태 — 사람의 선택이 아니다
      d.dataset.renderedOpen = d.open ? "1" : "0";
      rememberRow(d.getAttribute("data-row"), d.open);
    }, true);
    var nav = $("#view-nav");
    if (nav) nav.addEventListener("change", function (ev) {
      if (ev.target.hasAttribute("data-repo-select")) location.hash = "#/store/" + encodeURIComponent(ev.target.value);
    });
    var sdlg = $("#submit-dialog");
    if (sdlg) {
      sdlg.querySelector("form").addEventListener("submit", function (ev) { ev.preventDefault(); submitReview(); });
      $("[data-submit-cancel]").addEventListener("click", function () { sdlg.close(); });
      sdlg.addEventListener("close", restoreTrigger);
    }
    var pdlg = $("#plan-dialog");
    if (pdlg) {
      pdlg.querySelector("form").addEventListener("submit", function (ev) { ev.preventDefault(); submitPlanDialog(); });
      pdlg.addEventListener("input", function (ev) { if (ev.target.id === "plan-version") renderPlanDialogState(); });
      $("[data-plan-cancel]").addEventListener("click", function () { pdlg.close(); });
      pdlg.addEventListener("close", restoreTrigger);
    }
    var ndlg = $("#confirm-n-dialog");
    if (ndlg) {
      ndlg.querySelector("form").addEventListener("submit", function (ev) { ev.preventDefault(); confirmDriverN(); });
      ndlg.addEventListener("input", function (ev) { if (ev.target.id === "driver-n") { state.store.driverN = ev.target.value; renderConfirmNState(); } });
      $("[data-confirm-n-cancel]").addEventListener("click", function () { ndlg.close(); });
      ndlg.addEventListener("close", restoreTrigger);
    }
    var dlg = $("#secret-dialog");
    if (dlg) {
      dlg.querySelector("form").addEventListener("submit", function (ev) { ev.preventDefault(); submitSecretDialog(); });
      $("[data-secret-cancel]").addEventListener("click", function () { dlg.close(); });
      dlg.addEventListener("close", function () { $("#secret-input").value = ""; state.store.dialogSecret = null; restoreTrigger(); });
    }
    // 새 버전 대화상자 — 체크 하나, 칸 하나. 값은 이 페이지에만 살고 localStorage 에 가지 않는다.
    var vdlg = $("#version-dialog");
    if (vdlg) {
      vdlg.querySelector("form").addEventListener("submit", function (ev) { ev.preventDefault(); submitVersionDialog(); });
      vdlg.addEventListener("input", function (ev) {
        var p = ev.target.getAttribute && ev.target.getAttribute("data-version-name");
        if (!p || !state.store.newVersion || !state.store.newVersion[p]) return;
        state.store.newVersion[p].name = ev.target.value;
        renderVersionDialogState();
      });
      vdlg.addEventListener("change", function (ev) {
        var p = ev.target.getAttribute && ev.target.getAttribute("data-version-check");
        if (!p || !state.store.newVersion || !state.store.newVersion[p]) return;
        state.store.newVersion[p].on = !!ev.target.checked;
        var box = $('#version-dialog input[data-version-name="' + p + '"]');
        if (box) box.disabled = !ev.target.checked;
        renderVersionDialogState();
      });
      vdlg.addEventListener("click", function (ev) {
        var link = ev.target.closest("[data-version-exists-open]");
        if (link) vdlg.close();   // 이미 있는 드래프트를 열러 간다 — 대화상자는 비켜 준다
      });
      $("[data-version-cancel]").addEventListener("click", function () { vdlg.close(); });
      vdlg.addEventListener("close", function () { state.store.createError = null; restoreTrigger(); });
    }
    var ddlg = $("#version-discard-dialog");
    if (ddlg) {
      ddlg.querySelector("form").addEventListener("submit", function (ev) { ev.preventDefault(); submitDiscardDialog(); });
      $("[data-discard-cancel]").addEventListener("click", function () { ddlg.close(); });
      ddlg.addEventListener("close", function () { state.store.discardTarget = null; restoreTrigger(); });
    }
  }

  // ═══════════════════════════════════════════════════════════════════════════
  // 근처 기기 탭 — DOM (docs/m5w-workplan.md §4.6). admin 이 아니면 이유 문장과 토큰 단추뿐이고
  // 서버를 부르지 않는다(LF29). 탭이 보이는 동안 5초마다 목록을 다시 읽고, 다른 화면으로 가면 멈춘다.
  // 코드는 대화상자 입력칸에만 있고, 보내는 순간 칸을 비운다 — state · 저장소 · URL 에 없다(LF5).
  // ═══════════════════════════════════════════════════════════════════════════
  function nearbyAdmin() { return !!state.token && !state.tokenBad && state.admin === true; }
  // 시험은 `window.rcmNearbyApi` 로 서버 호출을 통째로 바꿔 끼운다(tests/test_web_browser_nearby.py)
  function nearbyApi() {
    if (root && root.rcmNearbyApi) return root.rcmNearbyApi;
    if (!state.nearby.api) state.nearby.api = makeNearbyApi(function (p, o) { return fetch(p, o); }, function () { return state.token; });
    return state.nearby.api;
  }
  function nearbyHidden() {
    if (!state.nearby.hidden) {
      var list;
      try { list = JSON.parse(lsGet(NEARBY_HIDDEN_KEY) || "[]"); } catch (e) { list = []; }
      state.nearby.hidden = Array.isArray(list) ? list.filter(function (x) { return typeof x === "string"; }).slice(-NEARBY_HIDDEN_MAX) : [];
    }
    return state.nearby.hidden;
  }
  function saveNearbyHidden(list) {
    state.nearby.hidden = list.slice(-NEARBY_HIDDEN_MAX);
    lsSet(NEARBY_HIDDEN_KEY, state.nearby.hidden.length ? JSON.stringify(state.nearby.hidden) : null);
  }
  function nearbyDevices() {
    var d = state.nearby.doc;
    return d && Array.isArray(d.devices) ? d.devices : [];
  }
  function nearbyDevice(id) {
    var list = nearbyDevices();
    for (var i = 0; i < list.length; i++) if (list[i] && list[i].id === id) return list[i];
    return null;
  }
  /** 근처 기기 호출 하나. 401 · 403 이면 다른 탭처럼 tokenRejected 로 보내고(admin 이 풀리고 「admin
      만」 이유 화면, 근처 기기 타이머 · 대화상자를 모두 닫는다) null 을 준다 — 부른 쪽은 null 이면
      아무것도 하지 않는다(P5 GAP 1). 망 오류는 그대로 던진다. */
  function nearbyCall(name, a, b) {
    var sent = state.token;   // 부른 때의 토큰 — 늦은 401 은 다른 탭이 방금 넣은 토큰을 지우지 못한다(M12 PR3)
    return nearbyApi()[name](a, b).then(function (res) {
      if (!nearbyTokenLost(res)) return res;
      if (state.token !== sent) { nearbyLostToken(true); return null; }   // mutcheck: late-401-nearby-erases-new-token
      nearbyLostToken();
      return null;
    });
  }
  /** 토큰을 잃었다. `stale` 이면 다른 탭이 이미 새 토큰을 넣었다 — 토큰은 건드리지 않고 멈춘 단추 · 창 · 타이머만
      되돌려 새 토큰으로 처음부터 다시 읽는다(부른 쪽은 null 을 받고 아무것도 하지 않으므로 여기서 풀어야 한다). */
  function nearbyLostToken(stale) {
    stopNearby();
    if (stale) {
      // 옛 토큰으로 시작한 것만 푼다 — 새 토큰이 연 대화상자와 그 안에 친 코드는 그대로 둔다
      if (state.nearby.searchToken !== state.token) { state.nearby.searching = false; state.nearby.searchPosting = false; }   // mutcheck: late-401-nearby-stuck
      if (state.nearby.sending && state.nearby.sendToken !== state.token) { state.nearby.sending = false; closeNearbyDialog(); }   // mutcheck: late-401-nearby-closes-new-dialog
      closeDeviceDialog(); abandonHandoverDialog();
      // 날고 있던 창 읽기는 옛 토큰의 것이다 — 번호를 올려 그 답을 버리고, 다시 읽을 수 있게 비운다
      state.nearby.windowInflight = 0; state.nearby.windowSeq += 1;   // mutcheck: late-401-nearby-window-poll-dies
      if (state.view === "nearby") enterNearby();
      return;
    }
    state.nearby.searching = false; state.nearby.searchPosting = false; state.nearby.sending = false;
    closeNearbyDialog(); closeDeviceDialog(); abandonHandoverDialog();
    if (state.token) tokenRejected();
    else if (state.view === "nearby") enterNearby();
  }
  /** 숨은 탭이거나 갱신을 멈췄으면 근처 기기 읽기도 쉰다(목록 · 창 둘 다). */
  function nearbyResting() { return state.conn.mode === "paused" || !!document.hidden; }
  function enterNearby() {
    showView("nearby");
    stopNearby();
    renderNearby(); renderDevices();
    if (!nearbyAdmin()) { closeNearbyDialog(); closeDeviceDialog(); forgetNearbyWindows(); return; }   // 서버 호출 0 — 단추도 없다(LF29)
    loadNearby().then(scheduleNearbyRefresh);
    loadDevices();   // 근처 기기와 따로 읽고 따로 실패한다 — 다음 차례는 스스로 잡는다
    loadNearbyWindow();   // 이 페이지가 연 창이 아직 살아 있으면 다시 읽는다
  }
  function stopNearby() {
    clearTimeout(state.nearby.timer); state.nearby.timer = null;
    clearTimeout(state.nearby.searchTimer); state.nearby.searchTimer = null;
    stopNearbyWindowPoll();
    forgetDevices();
  }
  /** 목록 다시 읽기 — 늘 앞 타이머를 지우고 걸어서 한 벌만 돈다. 쉬는 동안에는 읽지 않고 다음 차례만
      잡는다. 읽기가 연달아 실패하면 간격이 늘어난다(P5 GAP 8). */
  function scheduleNearbyRefresh() {
    clearTimeout(state.nearby.timer); state.nearby.timer = null;
    if (state.view !== "nearby" || !nearbyAdmin()) return;
    state.nearby.timer = setTimeout(function () {
      state.nearby.timer = null;
      if (state.view !== "nearby" || !nearbyAdmin()) return;
      if (nearbyResting()) { scheduleNearbyRefresh(); return; }
      loadNearby().then(scheduleNearbyRefresh);
    }, nearbyBackoffMs(NEARBY_REFRESH_MS, state.nearby.failures, NEARBY_REFRESH_MAX_MS));
  }
  function loadNearby() {
    if (!nearbyAdmin()) return Promise.resolve();
    var seq = (state.nearby.seq = (state.nearby.seq || 0) + 1);
    return nearbyCall("nearby").then(function (res) {
      if (!res || seq !== state.nearby.seq) return;
      if (res.ok && res.body && typeof res.body === "object" && Array.isArray(res.body.devices)) {
        state.nearby.doc = res.body; state.nearby.error = null; state.nearby.failures = 0;
        var kept = nearbyPruneHidden(nearbyHidden(), res.body.devices);
        if (kept.length !== nearbyHidden().length) saveNearbyHidden(kept);
        nearbyDialogFollow();
      } else {
        // 못 읽었으면 「0대」가 아니라 실패다 — 지난 목록도 그리지 않는다(PLAN fail-open)
        state.nearby.doc = null; state.nearby.error = res; state.nearby.failures += 1;
      }
      // 서버가 검색 중이라 하면(새로 고침 뒤에도) 단추를 끄고 1초 주기로 끝을 본다. 검색 요청이
      // 아직 나가는 중이면 그 전의 문서가 「끝남」 이라도 단추를 켜지 않는다
      var running = !!(state.nearby.doc && state.nearby.doc.search && state.nearby.doc.search.running === true);
      if (running) {
        state.nearby.searching = true;
        if (!state.nearby.searchTimer) pollNearbySearch();
      } else if (state.nearby.searching && !state.nearby.searchPosting) {
        state.nearby.searching = false;
      }
      renderNearby();
    }).catch(function () {
      if (seq !== state.nearby.seq) return;
      state.nearby.doc = null; state.nearby.error = { status: 0, body: null }; state.nearby.failures += 1;
      if (!state.nearby.searchPosting) state.nearby.searching = false;
      renderNearby();
    });
  }
  function nearbyErrorDetail(res) { return nearbyErrorText(res, L()); }
  // 「검색」 — 누르면 바로 「검색 중」 · 단추 disabled, 그 뒤 1초마다 목록을 읽어 끝나기를 본다(LF49)
  function nearbySearch() {
    if (state.nearby.searching || !nearbyAdmin()) return;
    state.nearby.searching = true; state.nearby.searchError = null; state.nearby.searchPosting = true;
    state.nearby.searchToken = state.token;   // 늦은 401 이 이 검색이 옛 토큰의 것인지 가린다
    renderNearby();
    nearbyCall("search").then(function (res) {
      if (!res) return;
      state.nearby.searchPosting = false;
      if (!res.ok) {
        state.nearby.searching = false; state.nearby.searchError = res; renderNearby(); return;
      }
      pollNearbySearch();
    }).catch(function () {
      state.nearby.searchPosting = false;
      state.nearby.searching = false; state.nearby.searchError = { status: 0, body: null }; renderNearby();
    });
  }
  function pollNearbySearch() {
    clearTimeout(state.nearby.searchTimer);
    state.nearby.searchTimer = setTimeout(function () {
      state.nearby.searchTimer = null;
      if (state.view !== "nearby" || !nearbyAdmin()) return;
      loadNearby().then(function () { if (state.nearby.searching) pollNearbySearch(); });
    }, NEARBY_SEARCH_POLL_MS);
  }
  /** 이 페이지가 연 창의 지금 문서 — 아직 `GET /pair` 를 못 읽었으면 201 의 값으로. */
  function nearbyWindowDoc(w) {
    return w.doc || { id: w.id, kind: w.kind, state: "open", reason: null, expires_at: w.expiresAt, name: w.name };
  }
  /** 아직 읽을 값이 있는 창인가 — 열림이거나 잠깐 못 읽은 것이고, 페이지 시계로 만료 전이다. */
  function nearbyWindowLive(w) {
    var line = nearbyWindowLine(nearbyWindowDoc(w), null, null, L(), tz(), now(), "");
    return !!(line && line.poll);
  }
  function nearbyLiveWindows() { return state.nearby.windows.filter(nearbyWindowLive); }
  /** 창 읽기의 다음 차례 — 살아 있는 창이 있고 이 화면일 때만, 한 벌만. 읽기가 날고 있으면 그 답이
      다음 차례를 잡는다. 쉬는 동안에는 읽지 않고 차례만 넘긴다. 연달아 실패하면 간격이 늘어난다. */
  function startNearbyWindowPoll() {
    stopNearbyWindowPoll();
    if (state.view !== "nearby" || !nearbyAdmin() || state.nearby.windowInflight) return;
    if (!nearbyLiveWindows().length) return;
    state.nearby.windowTimer = setTimeout(function () {
      state.nearby.windowTimer = null;
      if (nearbyResting()) { startNearbyWindowPoll(); return; }
      loadNearbyWindow();
    }, nearbyBackoffMs(NEARBY_WINDOW_POLL_MS, state.nearby.windowFailures, NEARBY_WINDOW_POLL_MAX_MS));
  }
  function stopNearbyWindowPoll() {
    clearTimeout(state.nearby.windowTimer); state.nearby.windowTimer = null;
  }
  /** 토큰을 잃으면 이 페이지가 따라가던 창을 잊는다 — 새 토큰을 넣었을 때 옛 창 줄이 되살아나지
      않는다. 날고 있는 창 읽기의 답은 순서 번호를 올려 버린다. */
  function forgetNearbyWindows() {
    stopNearbyWindowPoll();
    state.nearby.windows = [];
    state.nearby.windowFailures = 0;
    state.nearby.windowSeq += 1;
    state.nearby.notice = null;
  }
  /** `GET /pair` 한 번으로 이 페이지가 연 창들을 읽는다. 하나만 날아가고(진행 중이면 그냥 돌아간다),
      순서 번호가 바뀐 뒤에 온 답(그 사이 취소가 창을 닫았다)은 버린다. 답은 읽기를 낼 때 있던 창에만
      적용한다 — 그 뒤에 연 창이 그 답에 없다고 「사라짐」 이 되지 않는다(P5 GAP 2). */
  function loadNearbyWindow() {
    if (!nearbyAdmin() || state.view !== "nearby") return;
    // 만료 · 사라짐 · 닫힘이면 더 묻지 않는다 — 모르는 것을 「기다리는 중」 으로 그리지 않는다
    if (!nearbyLiveWindows().length) { stopNearbyWindowPoll(); renderNearby(); return; }
    if (state.nearby.windowInflight) return;   // 하나만 날아간다 — 그 답이 다음 차례를 잡는다
    var seq = ++state.nearby.windowSeq;
    var asked = state.nearby.windows.slice();
    state.nearby.windowInflight = seq;
    function took(res) {
      if (state.nearby.windowInflight === seq) state.nearby.windowInflight = 0;
      if (!res) return;   // 토큰 거절 — 이미 모두 멈췄다
      if (seq === state.nearby.windowSeq) {
        state.nearby.windowFailures = res.ok ? 0 : state.nearby.windowFailures + 1;
        asked.forEach(function (w) {
          if (state.nearby.windows.indexOf(w) >= 0) w.doc = nearbyWindowNext(nearbyWindowDoc(w), res, L());
        });
        renderNearby();
      }
      startNearbyWindowPoll();
    }
    nearbyCall("windows").then(took).catch(function () { took({ ok: false, status: 0, body: null }); });
  }
  /** 「취소」 — 그 창 하나만. 서버가 받으면 그 창은 닫힘이고, 그 전에 나간 읽기의 답은 버린다(순서
      번호를 올린다). 못 받으면 이유를 그 창 줄에 쓰고 읽기 가드를 지나 다시 읽는다. */
  function cancelNearbyWindow(id) {
    var w = state.nearby.windows.filter(function (x) { return x.id === id; })[0];
    if (!w || !nearbyAdmin()) return;
    nearbyCall("cancel", w.kind, w.id).then(function (res) {
      if (!res) return;
      if (res.ok) {
        state.nearby.windowSeq += 1;
        w.error = null;
        w.doc = { id: w.id, kind: w.kind, name: w.name, state: "closed", reason: "cancelled", expires_at: nearbyWindowDoc(w).expires_at };
        renderNearby();
        startNearbyWindowPoll();
        return;
      }
      w.error = tr("nearby.window.cancel_failed", { detail: nearbyErrorDetail(res) });
      renderNearby();
      loadNearbyWindow();
    }).catch(function () {
      w.error = tr("nearby.window.cancel_failed", { detail: tr("version.edit.save.network") });
      renderNearby();
    });
  }

  function nearbyWindowHtml(w) {
    var doc = nearbyWindowDoc(w);
    var adv = state.nearby.doc && state.nearby.doc.advertise;
    var line = nearbyWindowLine(doc, nearbyDevice(w.knockId), adv ? adv.on : null, L(), tz(), now(), nearbyServerUrlHint(location.href));
    if (!line) return "";
    // 이름은 `<bdi>` — 이름 속 방향 바꿈 문자가 뒤의 상태 글을 뒤집지 않는다(P5 GAP 3)
    var h = '<div class="nb-window" data-nearby-window data-window-id="' + esc(w.id) + '" data-state="' + esc(line.state) + '">'
      + '<bdi class="nb-wname mono">' + esc(w.label) + "</bdi> "
      + '<span class="nb-wtext">' + esc(line.text) + "</span>";
    if (line.cancellable) h += ' <button type="button" class="btn" data-nearby-window-cancel="' + esc(w.id) + '">' + esc(tr("nearby.window.cancel")) + "</button>";
    if (line.hint) h += '<p class="sub nb-whint">' + esc(line.hint) + "</p>";
    // 결과를 모르던 연결이 열어 둔 창 — 답이 늦었다고 적는다(`late` 는 그때 받은 답)
    if (w.late) h += '<p class="sub nb-wnote" data-nearby-window-note>' + esc(nearbyOpenOutcomeText("found", w.kind, nearbyErrorDetail(w.late), L())) + "</p>";
    if (w.error) h += '<p class="sub nb-werr">' + esc(w.error) + "</p>";
    return h + "</div>";
  }
  /** 이 페이지가 연 창들 — kind 마다 하나라 많아야 둘. 다른 kind 의 창을 열어도 앞 창이 남아서
      취소할 수 있다(P5 GAP 6). */
  function nearbyWindowsHtml() { return state.nearby.windows.map(nearbyWindowHtml).join("") + nearbyNoticeHtml(); }
  /** 대화상자를 닫은 뒤 결과를 모르는 채 끝난 연결 — 기기 이름과 취소 방법을 담은 한 줄. 다음
      보내기나 토큰을 잃을 때 지운다. 이름은 `<bdi>` 다. */
  function nearbyNoticeHtml() {
    var n = state.nearby.notice;
    if (!n) return "";
    return '<p class="sub nb-wnote" data-nearby-notice>' + nearbyIsolatedHtml("nearby.window.open_unknown",
      { name: n.label, detail: nearbyErrorDetail(n.res), kind: n.kind }, ["name"]) + "</p>";
  }
  function nearbyRowHtml(dev) {
    var m = nearbyRowModel(dev, L(), tz(), now());
    var chips = "";
    if (m.changed) chips += '<span class="nb-chip warn" data-nearby-changed-badge>' + esc(m.changed) + "</span>";
    if (m.nameTaken) chips += '<span class="nb-chip" data-nearby-name-taken>' + esc(m.nameTaken) + "</span>";
    if (m.stale) chips += '<span class="nb-chip" data-nearby-stale>' + esc(tr("nearby.stale")) + "</span>";
    var facts = m.facts.map(function (f) {
      return '<span class="nb-fact" data-fact="' + esc(f.key) + '"><span class="lab">' + esc(f.label) + "</span> " + esc(f.value) + "</span>";
    }).join("");
    var connectable = !!m.id && !state.nearby.windows.some(function (w) { return w.knockId === m.id && nearbyWindowLive(w); });
    return '<div class="nb-row' + (m.stale ? " stale" : "") + '" data-knock="' + esc(m.id) + '">'
      + '<div class="nb-top"><span class="nb-name" data-cut="nb-name" title="' + esc(m.title) + '">' + esc(m.name) + "</span>"
      + '<span class="nb-short mono">' + esc(m.short) + "</span>" + chips + "</div>"
      + '<div class="nb-facts sub">' + facts + "</div>"
      + '<div class="nb-act">'
      + '<button type="button" class="btn primary" data-nearby-connect="' + esc(m.id) + '"' + (connectable ? "" : " disabled") + ">" + esc(tr("nearby.connect")) + "</button>"
      + '<button type="button" class="btn" data-nearby-hide="' + esc(m.id) + '">' + esc(tr("nearby.hide")) + "</button>"
      + "</div></div>";
  }
  function nearbyViewersHtml(doc) {
    var v = nearbyViewersModel(doc ? doc.viewers : null, L(), tz(), now());
    var h = '<section class="nb-viewers" data-nearby-viewers data-recorded="' + esc(String(v.recorded)) + '">'
      + '<h3 class="nb-h">' + esc(tr("nearby.viewers.title")) + "</h3>";
    if (v.rows.length) {
      h += '<ul class="nb-vlist">' + v.rows.map(function (r) {
        return '<li><span class="mono">' + esc(r.addr) + '</span> <span class="sub">' + esc(r.count) + " · " + esc(r.last) + "</span></li>";
      }).join("") + "</ul>";
    }
    return h + v.lines.map(function (l) { return '<p class="sub">' + esc(l) + "</p>"; }).join("") + "</section>";
  }
  // 다시 그려도 초점(검색 · 연결 · 숨기기 단추)이 제자리에 남는다 — 5초마다 innerHTML 을 바꾼다
  function renderNearby() { withFocus(drawNearby); }
  function drawNearby() {
    var body = $("[data-nearby-body]");
    if (!body || state.view !== "nearby") return;
    if (!nearbyAdmin()) {
      body.innerHTML = '<div class="empty nb-admin"><p data-nearby-admin-only>' + esc(tr("nearby.admin_only")) + "</p>"
        + '<button type="button" class="btn primary" data-nearby-token>' + icon("key") + " " + esc(tr("token.add")) + "</button></div>";
      return;
    }
    var doc = state.nearby.doc;
    var url = nearbyServerUrlHint(location.href);
    var line = state.nearby.searching ? { state: "running", text: tr("nearby.searching"), hint: null, at: null }
      : nearbySearchLine(doc, L(), tz(), now());
    var trunc = nearbyTruncatedText(doc, L());
    var head = '<div class="nb-head">'
      + '<button type="button" class="btn primary" data-nearby-search' + (state.nearby.searching ? " disabled" : "") + ">" + esc(tr("nearby.search")) + "</button>"
      + '<span class="nb-status" data-nearby-status-line data-state="' + esc(line.state) + '">' + esc(line.text) + "</span>"
      + (line.at ? '<span class="sub">' + esc(tr("nearby.search.at", { clock: line.at })) + "</span>" : "")
      + (trunc ? '<span class="sub nb-trunc" data-nearby-truncated>' + esc(trunc) + "</span>" : "")
      + "</div>";
    if (line.hint) head += '<p class="sub nb-hint" data-nearby-search-hint>' + esc(line.hint) + "</p>";
    if (state.nearby.searchError) head += '<p class="sub nb-err">' + esc(tr("nearby.search.failed", { error: nearbyErrorDetail(state.nearby.searchError) })) + "</p>";
    var h = head + nearbyWindowsHtml();
    if (!doc) {
      // 못 읽었거나 아직 안 읽었다 — 빈 목록 꼬리말을 그리지 않는다(0대가 아니다)
      if (state.nearby.error) h += '<p class="empty" data-nearby-load-failed>' + esc(tr("nearby.load_failed", { detail: nearbyErrorDetail(state.nearby.error) })) + "</p>";
      body.innerHTML = h;
      return;
    }
    var hidden = nearbyHidden();
    var shown = nearbyDevices().filter(function (d) { return d && hidden.indexOf(d.id) < 0; });
    if (shown.length) h += '<div class="nb-list" data-nearby-list>' + shown.map(nearbyRowHtml).join("") + "</div>";
    else {
      // 검색이 실패했으면 「기기 없음」 · 「망을 확인」 을 그리지 않는다 — 실패 머리줄만
      var empty = nearbyEmptyBlock(doc, L(), url, !!state.nearby.searchError);
      if (empty) {
        h += '<div class="empty nb-empty" data-nearby-empty><p>' + esc(empty.text) + "</p><ul>"
          + empty.hints.map(function (s) { return "<li>" + esc(s) + "</li>"; }).join("") + "</ul></div>";
      }
    }
    var hiddenHere = nearbyDevices().length - shown.length;
    if (hiddenHere > 0) {
      h += '<p class="sub nb-hidden">' + esc(tr("nearby.hidden", { n: hiddenHere })) + ' <button type="button" class="btn" data-nearby-unhide>' + esc(tr("nearby.unhide")) + "</button></p>";
    }
    h += nearbyViewersHtml(doc);
    body.innerHTML = h;
    if (typeof markCut === "function") markCut(body);
  }

  // ── 연결 대화상자 ──
  function openNearbyDialog(id, trigger) {
    var dev = nearbyDevice(id);
    var dlg = $("#nearby-dialog");
    if (!dev || !dlg) return;
    state.lastTrigger = trigger || null;
    state.nearby.dialogId = id;
    state.nearby.sending = false;
    state.nearby.dialogDev = dev;
    state.nearby.dialogStatus = null;
    state.nearby.dialogGone = false;
    nearbyDialogTexts();
    $("#nearby-role").value = dev.role === "client" ? "client" : "worker";
    $("#nearby-pool").value = "default";
    $("#nearby-name").value = nearbyCleanLabel(dev.name);
    $("#nearby-replace").checked = false;
    $("#nearby-code").value = "";
    renderNearbyDialogState();
    if (typeof dlg.showModal === "function") dlg.showModal(); else dlg.setAttribute("open", "");
    $("#nearby-code").focus();
  }
  /** 번역문 안의 값 가운데 keys 의 것만 `<bdi>` 로 감싼 HTML. 값은 표지 글자로 번역문에 넣었다가
      이스케이프한 뒤 바꿔 끼운다 — 번역문 · 값 모두 esc 를 지난다. */
  function nearbyIsolatedHtml(key, args, keys) {
    var marked = {};
    Object.keys(args).forEach(function (k) {
      var i = keys.indexOf(k);
      marked[k] = i >= 0 ? "\uE000" + i + "\uE001" : args[k];
    });
    return esc(tr(key, marked)).replace(/\uE000(\d+)\uE001/g, function (all, i) {
      return "<bdi>" + esc(String(args[keys[+i]])) + "</bdi>";
    });
  }
  /** 목록을 새로 읽으면 열린 대화상자의 기기 줄 · 바뀜 경고를 그 knock id 의 새 행으로 다시 쓴다.
      행이 빠졌으면 그렇다고 말한다(P5 GAP 7). 입력칸은 건드리지 않는다. */
  function nearbyDialogFollow() {
    var dlg = $("#nearby-dialog");
    if (!dlg || !dlg.open || !state.nearby.dialogId) return;
    var fresh = nearbyDevice(state.nearby.dialogId);
    state.nearby.dialogGone = !fresh;
    if (fresh) state.nearby.dialogDev = fresh;
    nearbyDialogTexts();
  }
  /** 열린 연결 대화상자를 닫는다 — 닫힘 처리기가 친 코드를 지운다. 탭을 떠나거나 토큰을 잃을 때. */
  function closeNearbyDialog() {
    var dlg = $("#nearby-dialog");
    if (!dlg || !dlg.open) return;
    // close 이벤트는 다음 차례에 온다 — 코드는 지금 지운다(처리기도 한 번 더 지운다)
    var code = $("#nearby-code");
    if (code) code.value = "";
    dlg.close();
  }
  /** 대화상자의 글 — 제목 · 기기 줄 · 바뀜 경고 · 빠짐 · 평문 경고 · 상태 줄. 언어를 바꾸면 다시 쓴다. */
  function nearbyDialogTexts() {
    var dev = state.nearby.dialogDev;
    if (!dev) return;
    var m = nearbyRowModel(dev, L(), tz(), now());
    // 이름과 표지는 `<bdi>` 로 따로 — 이름 속 방향 바꿈 문자가 문장의 나머지를 뒤집지 않는다(P5 GAP 3)
    $("[data-nearby-dialog-title]").innerHTML = nearbyIsolatedHtml("nearby.dialog.title", { name: m.name }, ["name"]);
    $("[data-nearby-device]").innerHTML = nearbyIsolatedHtml("nearby.dialog.device", { name: m.name, hash: m.short }, ["name", "hash"]);
    var gone = $("[data-nearby-dialog-gone]");
    if (gone) { gone.textContent = state.nearby.dialogGone ? tr("nearby.dialog.gone") : ""; gone.hidden = !state.nearby.dialogGone; }
    var changed = $("[data-nearby-changed]");
    var warn = nearbyChangedWarning(dev, L(), tz(), now());
    changed.textContent = warn || ""; changed.hidden = !warn;
    var plain = $("[data-nearby-plain]");
    var bare = nearbyPlainWarning(location.href);
    plain.textContent = bare ? tr("nearby.dialog.plain") : ""; plain.hidden = !bare;
    var st = state.nearby.dialogStatus;
    $("[data-nearby-status]").textContent = st ? tr(st.key, st.args) : "";
  }
  function setNearbyStatus(key, args) {
    state.nearby.dialogStatus = key ? { key: key, args: args || null } : null;
    $("[data-nearby-status]").textContent = key ? tr(key, args) : "";
  }
  function renderNearbyDialogState() {
    var worker = $("#nearby-role").value === "worker";
    var pool = $("[data-nearby-pool-field]");
    if (pool) pool.hidden = !worker;
    var hasName = !!$("#nearby-name").value.trim();
    var rep = $("#nearby-replace");
    rep.disabled = !hasName;
    if (!hasName) rep.checked = false;
    $("[data-nearby-go]").disabled = !!state.nearby.sending;
  }
  function submitNearbyDialog() {
    if (state.nearby.sending) return;   // 한 번만 나간다(LF35)
    var id = state.nearby.dialogId;
    var dev = nearbyDevice(id);
    var codeInput = $("#nearby-code");
    var made = nearbyOpenBody({ knockId: id, role: $("#nearby-role").value, pool: $("#nearby-pool").value,
      name: $("#nearby-name").value, replace: $("#nearby-replace").checked, code: codeInput.value });
    if (!made.ok) {
      setNearbyStatus(made.error === "name" ? "nearby.dialog.name_bad" : made.error === "pool" ? "nearby.dialog.pool_bad" : "nearby.dialog.code_bad");
      return;
    }
    codeInput.value = "";   // 보내자마자 비운다 — 코드는 아래 요청 본문에만 있다(LF5)
    var sent = ++state.nearby.sendSeq;
    var kind = made.body.kind;
    // 보낸 때(서버 시계) — 결과를 모르면 이 뒤에 연 창만 이 보내기의 창이다. 시계 차이를 모르면 NaN
    var sentAt = now();
    state.nearby.notice = null;
    state.nearby.sending = true;
    state.nearby.sendToken = state.token;   // 늦은 401 이 이 보내기가 옛 토큰의 것인지 가린다
    renderNearbyDialogState();
    setNearbyStatus("nearby.dialog.sending");
    var label = made.body.name || (dev && dev.name) || id;
    // 이 보내기의 대화상자가 아직 열려 있는가 — 그 사이 닫았거나 다른 기기의 대화상자를 열었으면
    // 늦게 온 답은 그 대화상자를 건드리지 않는다(창은 따라간다)
    function mine() {
      var dlg = $("#nearby-dialog");
      return !!dlg && dlg.open && state.nearby.dialogId === id;
    }
    function settled() { if (state.nearby.sendSeq === sent) state.nearby.sending = false; }
    function track(row, late) {
      if (!nearbyAdmin()) return;   // 그 사이 토큰을 잃었다 — 잊은 창을 되살리지 않는다
      var win = { id: row.id, kind: row.kind || kind, knockId: id, label: label, name: row.name || null,
        expiresAt: row.expires_at || null, doc: late ? row : null, error: null, late: late || null };
      // kind 마다 창 하나 — 같은 kind 의 앞 창은 서버에서도 끝났다(열려 있었다면 409 였다)
      state.nearby.windows = state.nearby.windows.filter(function (x) { return x.kind !== win.kind; }).concat([win]);
      if (mine()) closeNearbyDialog();
      renderNearby();
    }
    function refused(key, args) {
      if (!mine() || state.nearby.sendSeq !== sent) return;
      setNearbyStatus(key, args);
      renderNearbyDialogState();
    }
    // 답이 없거나 결과를 모르는 5xx — 실패로 단정하지 않고 `GET /pair` 를 한 번 읽는다. 그 기기의
    // 창이 있으면 따라가고, 없으면 열리지 않았다, 못 읽으면 모른다고 말한다. 코드 칸은 빈 그대로다
    function unsure(res) {
      var detail = nearbyErrorDetail(res);
      if (mine() && state.nearby.sendSeq === sent) setNearbyStatus("nearby.dialog.checking", { detail: detail });
      function finish(found) {
        settled();
        if (found.state === "found") { track(found.row, res); startNearbyWindowPoll(); return; }
        // 대화상자를 닫았거나 다른 보내기로 넘어갔다 — 모른다는 끝은 창 영역에 한 줄로 남긴다
        if (found.state === "unknown" && !(mine() && state.nearby.sendSeq === sent)) {
          if (!nearbyAdmin()) return;
          state.nearby.notice = { label: label, kind: kind, res: res };
          renderNearby();
          return;
        }
        refused(found.state === "none" ? "nearby.dialog.not_opened" : "nearby.dialog.open_unknown",
          { detail: detail, kind: kind });
      }
      nearbyCall("windows").then(function (wr) {
        if (!wr) return;   // 토큰 거절 — 이미 모두 멈췄다
        finish(nearbyOpenFound(wr, id, kind, sentAt));
      }, function () { finish({ state: "unknown", row: null }); });
    }
    nearbyCall("open", made.body).then(function (res) {
      if (!res) return;   // 토큰 거절 — 대화상자는 이미 닫혔다
      if (res.ok && res.body && typeof res.body.id === "string") {
        settled();
        track({ id: res.body.id, kind: res.body.kind, name: res.body.name, expires_at: res.body.expires_at }, null);
        loadNearbyWindow();
        return;
      }
      if (nearbyOpenUnsure(res)) { unsure(res); return; }
      settled();
      refused("nearby.dialog.failed", { detail: nearbyErrorDetail(res) });
    }, function () {
      unsure({ ok: false, status: 0, body: null });
    });
  }
  function wireNearby() {
    var sec = $("#nearby");
    if (sec) sec.addEventListener("click", function (ev) {
      var t = ev.target.closest("button");
      if (!t || !sec.contains(t)) return;
      if (t.hasAttribute("data-nearby-search")) nearbySearch();
      else if (t.hasAttribute("data-nearby-connect")) openNearbyDialog(t.getAttribute("data-nearby-connect"), t);
      else if (t.hasAttribute("data-nearby-hide")) {
        var list = nearbyHidden().filter(function (x) { return x !== t.getAttribute("data-nearby-hide"); });
        list.push(t.getAttribute("data-nearby-hide"));
        saveNearbyHidden(list); renderNearby();
      } else if (t.hasAttribute("data-nearby-unhide")) { saveNearbyHidden([]); renderNearby(); }
      else if (t.hasAttribute("data-nearby-window-cancel")) cancelNearbyWindow(t.getAttribute("data-nearby-window-cancel"));
      else if (t.hasAttribute("data-nearby-token")) { var b = $("#tok-btn"); if (b) b.click(); }
      else if (t.hasAttribute("data-device-remove")) openDeviceDialog(t.getAttribute("data-device-remove"));
      else if (t.hasAttribute("data-handover-to")) openHandoverDialog(t.getAttribute("data-handover-to"), t);
    });
    wireDevices();
    wireHandover();
    var dlg = $("#nearby-dialog");
    if (!dlg) return;
    dlg.querySelector("form").addEventListener("submit", function (ev) { ev.preventDefault(); submitNearbyDialog(); });
    dlg.addEventListener("input", renderNearbyDialogState);
    dlg.addEventListener("change", renderNearbyDialogState);
    $("[data-nearby-cancel]").addEventListener("click", function () { dlg.close(); });
    // 닫히면 친 코드를 지운다 — 보내지 않고 닫아도 칸에 남지 않는다
    dlg.addEventListener("close", function () {
      $("#nearby-code").value = ""; state.nearby.dialogId = null; state.nearby.dialogDev = null; state.nearby.dialogStatus = null;
      state.nearby.dialogGone = false;
      restoreTrigger();
    });
  }

  // ── 연결된 기기 절과 삭제 다이얼로그(docs/m5z-workplan.md §4.8) — DOM. 목록은 근처 기기와 따로 읽고 따로
  // 실패한다. 다이얼로그의 상태는 `state.nearby.dialog` 하나이고, 닫았다 다시 열면 새 객체라 늦게 온 답이
  // 뒤의 다이얼로그를 건드리지 않는다.
  function renderDevices() {
    var was = document.activeElement;
    var onRow = !!was && !!was.hasAttribute && was.hasAttribute("data-device-remove");
    withFocus(drawDevices);
    // 초점이 있던 단추의 줄이 사라졌다(지워졌거나 「삭제 중」) — 초점을 잃지 않게 절 제목으로
    if (onRow && document.activeElement === document.body) focusDevice(null);
  }
  function drawDevices() {
    var wrap = $("[data-devices]");
    var body = $("[data-devices-body]");
    if (!wrap || !body || state.view !== "nearby") return;
    wrap.hidden = !nearbyAdmin();
    body.innerHTML = wrap.hidden ? "" : devicesHtml(state.nearby.devices, state.nearby.devicesError, L(), tz(), now(), hoState().targets, state.nearby.ssh || { doc: null, err: null });
    markCut(body);
  }
  function focusDevice(key) {
    var el = (key && $('[data-device-remove="' + key + '"]')) || $("#devices-title");
    if (el) el.focus({ preventScroll: true });
  }
  function forgetDevices() {
    clearTimeout(state.nearby.devicesTimer); state.nearby.devicesTimer = null;
    state.nearby.devicesSeq += 1;   // 날고 있는 읽기의 답은 그리지 않는다
    state.nearby.devices = null; state.nearby.devicesError = null; state.nearby.devicesFailures = 0;
    state.nearby.ssh = null; state.nearby.sshSeq = (state.nearby.sshSeq || 0) + 1;
    forgetHandoverTargets();
  }
  /** 목록 읽기 하나와 그다음 5초 차례. 나중에 나간 읽기가 있으면 그리지 않는다. 이 읽기의 결과를
      `{doc, res}` 로 준다(못 읽었으면 doc 은 null, 토큰을 잃었으면 결과가 null). */
  function loadDevices() {
    if (!nearbyAdmin()) return Promise.resolve(null);
    clearTimeout(state.nearby.devicesTimer); state.nearby.devicesTimer = null;
    var seq = (state.nearby.devicesSeq += 1);
    return Promise.resolve().then(function () { return nearbyCall("devices"); }).catch(function () {
      return { ok: false, status: 0, body: null };
    }).then(function (res) {
      if (!res) return null;
      var doc = res.ok && res.body && typeof res.body === "object" && Array.isArray(res.body.devices) ? res.body : null;
      if (seq === state.nearby.devicesSeq) {
        // 못 읽었으면 지난 목록도 그리지 않는다 — 거기에는 삭제 단추가 있다
        state.nearby.devices = doc; state.nearby.devicesError = doc ? null : res;   // mutcheck: web-devices-failure-as-empty
        state.nearby.devicesFailures = doc ? 0 : state.nearby.devicesFailures + 1;
        renderDevices();
        followDeviceDialog();
        if (doc) followRemovingToast(doc);
        loadHandoverTargets();   // M9 — 같은 차례로 대상 자격을 읽는다(관리자만, 못 읽으면 단추가 없다)
        if (doc) loadDeviceSsh();   // M10 §4.12 — SSH 칸은 따로 읽고 따로 실패한다
        scheduleDevices();
      }
      return { doc: doc, res: res };
    });
  }
  /** SSH 상태 읽기(§4.12). 못 읽었으면 `err` 를 두고 칸은 「읽지 못했습니다」 한 줄이다 — 「준비 안 됨」이라 말하지 않는다. */
  function loadDeviceSsh() {
    if (typeof nearbyApi().deviceSsh !== "function") return Promise.resolve(null);
    var seq = (state.nearby.sshSeq = (state.nearby.sshSeq || 0) + 1);
    return Promise.resolve().then(function () { return nearbyCall("deviceSsh"); }).catch(function () {
      return { ok: false, status: 0, body: null };
    }).then(function (res) {
      if (!res || seq !== state.nearby.sshSeq) return null;
      var doc = res.ok && res.body && typeof res.body === "object" && !Array.isArray(res.body) ? res.body : null;
      state.nearby.ssh = doc ? { doc: doc, err: null } : { doc: null, err: res };
      renderDevices();
      return res;
    });
  }
  function scheduleDevices() {
    clearTimeout(state.nearby.devicesTimer); state.nearby.devicesTimer = null;
    if (state.view !== "nearby" || !nearbyAdmin()) return;
    state.nearby.devicesTimer = setTimeout(function () {
      state.nearby.devicesTimer = null;
      if (state.view !== "nearby" || !nearbyAdmin()) return;
      if (state.nearby.dialog) renderDeviceStatus(state.nearby.dialog);   // 읽지 못하거나 쉬는 차례에도
      if (nearbyResting()) scheduleDevices(); else loadDevices();
    }, nearbyBackoffMs(NEARBY_REFRESH_MS, state.nearby.devicesFailures, NEARBY_REFRESH_MAX_MS));
  }

  /** 삭제 다이얼로그를 열고 목록을 새로 읽는다. 읽기 전에는 물을 것이 없고 확인도 꺼져 있다. */
  function openDeviceDialog(key) {
    var dlg = $("#device-dialog");
    var dev = state.nearby.devices && state.nearby.devices.devices.filter(function (d) {
      return !!d && typeof d.name === "string" && deviceKey(d.name) === key;
    })[0];
    if (!dlg || dlg.open || !dev || state.leave) return;
    dlg.removeAttribute("data-mode");
    // phase: loading · unread(목록을 못 읽었다) · partial(그 기기의 줄이 모자라다) · ask · sending ·
    // checking(답을 잃어 목록을 다시 읽는다) · refused · gone(목록에서 빠졌다) · missing(서버가 없다고
    // 했다) · removing · removed · notyet · unknown
    var d = state.nearby.dialog = { key: key, name: dev.name, phase: "loading", row: null, changed: null, sent: null, res: null, conflict: false };
    renderDeviceDialog();
    dlg.showModal();
    $("[data-device-cancel]").focus();   // 첫 초점은 닫기 — Enter 한 번에 지워지지 않는다
    loadDevices().then(function (r) { if (r && state.nearby.dialog === d && d.phase === "loading") readIntoDialog(d, r); });
  }
  function closeDeviceDialog() {
    var dlg = $("#device-dialog");
    if (dlg && dlg.open) dlg.close();
  }
  function reconnected(was, row) { return row.connected_at !== was.connected_at; }
  /** 보낸 값과 이 줄이 무엇이 다른가. 서버가 409 로 거절했는데(`conflict`) 다시 연결된 것이면 앞 연결의
      작업은 이미 취소됐을 수 있다. 409 를 받지 않고 목록에서 안 것이면 그 말을 하지 않는다. */
  function changedSince(d, row) {
    if (!reconnected(d.sent, row)) return "jobs";
    return d.conflict ? "reconnected" : "repaired";   // mutcheck: web-device-409-hides-cancelled-jobs
  }
  /** 읽은 목록에서 그 기기의 줄을 다이얼로그에 그린다 — 처음 열 때와, 못 읽다가 읽혔을 때. */
  function readIntoDialog(d, r) {
    var row = r.doc && deviceIn(r.doc, d.name);
    if (!r.doc) { d.phase = "unread"; d.res = r.res; }
    else if (!row) d.phase = "gone";
    else askAbout(d, row, d.sent ? changedSince(d, row) : d.row && reconnected(d.row, row) ? "repaired" : null, r.res);
    renderDeviceDialog();
  }
  /** 이 줄로 묻는다. `changed` 는 앞에 물은 줄과 달라진 것 — "repaired"(다시 연결됐다) ·
      "reconnected"(다시 연결돼 서버가 거절했다) · "jobs". */
  function askAbout(d, row, changed, res) {
    if (!deviceUsable(row)) { d.phase = "partial"; d.res = res; return; }   // mutcheck: web-device-partial-row-called-unread
    d.row = row; d.changed = changed;
    d.readAt = Date.now(); d.readIso = nowIso();
    d.phase = deviceRemoving(row) ? "removing" : "ask";
  }
  /** 답을 잃은 뒤의 목록을 보고 말을 정한다. */
  function settleLost(d, doc) {
    var out = deviceLostOutcome(doc, d.sent || deviceRemoveBody(d.row));
    if (out === "changed") askAbout(d, deviceIn(doc, d.name), "repaired", d.res);
    else d.phase = out;
  }
  /** 다이얼로그가 열린 동안 목록이 새로 읽혔다. 물은 줄(`d.row`)은 바꾸지 않는다 — 바꾸면 관리자가 보지
      않은 기기를 지운다. 목록에서 빠졌는지와, 답을 잃은 요청이 그 뒤에 어떻게 됐는지만 따라간다. */
  function followDeviceDialog() {
    var d = state.nearby.dialog;
    var doc = state.nearby.devices;
    if (!d || !doc) return;
    var row = deviceIn(doc, d.name);
    var here = !!row;
    if (d.phase === "unread" || d.phase === "partial" || (d.phase === "gone" && here && !d.row)) { readIntoDialog(d, { doc: doc, res: null }); return; }
    if (d.phase === "ask" || d.phase === "refused") { if (here) return; d.phase = "gone"; }
    else if (d.phase === "gone") {
      if (!here) return;
      // 빠졌다가 돌아왔다. 다시 연결한 것이면 앞의 줄로 묻지 않는다 — 그 작업은 지금 기기의 것이 아니다
      if (reconnected(d.row, row)) askAbout(d, row, "repaired", null); else d.phase = "ask";
    } else if (d.phase === "removing" || d.phase === "notyet" || d.phase === "unknown") settleLost(d, doc);
    else return;
    renderDeviceDialog();
  }
  /** 상태 줄. 물은 줄은 다시 읽어도 바꾸지 않으므로(DV121) 노트북이 잠들었다 깨면 지난 작업이 지금 것처럼
      보인다. 그린 지 오래면 언제 읽은 것인지 적는다. 지난 시간은 이 브라우저의 시계로만 잰다. */
  function renderDeviceStatus(d) {
    var el = $("[data-device-status]");
    var old = d.phase === "ask" && Date.now() - d.readAt > DEVICE_OLD_MS;
    var text = old ? tr("devices.status.old", { clock: deviceClockSeconds(d.readIso, tz(), now()) }) : deviceStatusText(d.phase, d.res, L());
    if (el.textContent !== text) el.textContent = text;   // 같은 글을 5초마다 다시 읽어 주지 않게
  }
  function renderDeviceDialog() {
    if (state.leave) { renderLeaveDialog(); return; }
    var d = state.nearby.dialog;
    if (!d) return;
    $("[data-device-title]").innerHTML = nearbyIsolatedHtml("devices.dialog.title", { name: d.name }, ["name"]);
    // 끝났거나 물을 줄이 없으면 본문을 비운다 — 「삭제 중」 위에 「삭제할까요」가 남지 않게
    var asking = !!d.row && ["ask", "sending", "checking", "refused", "notyet", "unknown"].indexOf(d.phase) >= 0;
    var changed = $("[data-device-changed]");
    changed.hidden = !(asking && d.changed);
    changed.innerHTML = changed.hidden ? "" : esc(tr("devices.changed." + d.changed, { clock: deviceClockSeconds(d.row.connected_at, tz(), now()) }))
      + (d.changed !== "jobs" && d.row.paired_host ? " · <bdi>" + esc(d.row.paired_host) + "</bdi>" : "");
    $("[data-device-body]").innerHTML = asking ? deviceDialogHtml(d.row, L()) : "";
    renderDeviceStatus(d);
    var go = $("[data-device-go]");
    var off = !deviceCanConfirm(d.phase);
    if (off && document.activeElement === go) $("[data-device-cancel]").focus();   // 꺼지는 단추가 초점을 잃기 전에
    go.disabled = off;
    go.textContent = asking ? deviceGoText(d.row, L()) : tr("devices.remove");
  }
  /** 기기 이름으로 시작하는 토스트. 한 줄 글이라 <bdi> 가 없어 이름에서 방향 바꿈 문자를 뺀다. */
  function deviceToast(name, phase, text) {
    var line = name.replace(/[\u200e\u200f\u202a-\u202e\u2066-\u2069]/g, "") + " · " + text;
    toast(line);
    state.nearby.removingToast = phase === "removing" ? { name: name, text: line } : null;
  }
  /** 「삭제 중」 토스트가 떠 있는데 그 기기가 목록에서 빠졌으면 지워졌다고 바꾼다. 이미 거뒀거나 그사이 다른
      토스트로 바뀌었으면 건드리지 않는다. */
  function followRemovingToast(doc) {
    var was = state.nearby.removingToast;
    var t = $("#toast");
    if (!was || deviceIn(doc, was.name)) return;   // mutcheck: web-device-stale-removing-toast
    state.nearby.removingToast = null;
    if (!t.hidden && t.textContent === was.text) deviceToast(was.name, "removed", deviceStatusText("removed", null, L()));
  }
  function submitDeviceDialog() {
    var d = state.nearby.dialog;
    if (!d || !deviceCanConfirm(d.phase)) return;   // mutcheck: web-device-remove-twice
    d.sent = deviceRemoveBody(d.row);   // mutcheck: web-device-confirm-latest-row
    d.phase = "sending"; d.changed = null; d.res = null;
    renderDeviceDialog();
    // 그 사이 닫았으면 다이얼로그 대신 토스트로 말한다
    // `close` 이벤트는 닫은 뒤 한 박자 늦게 나므로 열려 있는지도 본다
    function say(lost, again) {
      if (state.nearby.dialog === d && $("#device-dialog").open) renderDeviceDialog();
      else deviceToast(d.name, d.phase, deviceToastText(d.phase, lost, d.res, L(), again));
    }
    nearbyCall("removeDevice", d.sent).catch(function () { return { ok: false, status: 0, body: null }; }).then(function (res) {
      if (!res) return;   // 토큰 거절 — 다이얼로그는 이미 닫혔다
      var out = deviceRemoveAnswer(res);
      d.res = res; d.conflict = out === "changed";
      if (out === "lost") {
        // 지워졌는지 모른다 — 성공이나 실패로 단정하지 않고 목록을 다시 읽어 본 대로 말한다
        d.phase = "checking";
        if (state.nearby.dialog === d) renderDeviceDialog();
        loadDevices().then(function (r) {
          // 토큰이 관리자 것이 아니게 돼 목록도 못 읽는다 — 지워졌는지 모른다고 말하고 끝낸다
          if (r) settleLost(d, r.doc); else { d.phase = "unknown"; closeDeviceDialog(); }
          say(true);
        });
        return;
      }
      var row = out === "changed" ? deviceIn({ devices: [res.body.device] }, d.name) : null;
      if (row) askAbout(d, row, changedSince(d, row), res);
      else d.phase = out === "changed" ? "partial" : out;   // 새 줄이 없는 409 — 아래 목록 읽기가 그린다
      if ((out === "removed" || out === "removing") && state.nearby.dialog === d) {
        closeDeviceDialog();
        state.nearby.dialog = null;
        focusDevice(d.key);
      }
      say(false, !!row && reconnected(d.sent, row));   // mutcheck: web-device-reconnected-toast-says-nothing-changed
      loadDevices();
    });
  }
  function wireDevices() {
    var dlg = $("#device-dialog");
    if (!dlg) return;
    dlg.querySelector("form").addEventListener("submit", function (ev) {
      ev.preventDefault();
      if (state.leave) submitLeave(); else submitDeviceDialog();
    });
    $("[data-device-cancel]").addEventListener("click", function () { dlg.close(); });
    var slot = $("[data-here-actions]");
    if (slot) slot.addEventListener("click", function (ev) {
      var b = ev.target && ev.target.closest ? ev.target.closest("[data-leave-computer]") : null;
      if (b) openLeaveDialog();
    });
    dlg.addEventListener("close", function () {
      if (state.leave && !dlg.open) { closedLeave(); return; }
      var d = state.nearby.dialog;
      if (!d || dlg.open) return;
      state.nearby.dialog = null;
      if (state.view === "nearby" && nearbyAdmin()) focusDevice(d.key);   // 눌렀던 단추는 다시 그려져 문서에 없을 수 있다
    });
  }

  // ── 서브의 화면이 자기 컴퓨터를 끊는다(docs/m10-workplan.md §4.6) — DOM ──
  // 단추는 고르기 줄의 `[data-here-actions]` 안에 한 번만 만들고 글만 바꾼다(초점이 남는다). 대화상자는 M5z 의
  // `#device-dialog` 를 `data-mode="leave"` 로 쓴다. 끊기 호출은 `nearbyCall` 을 타지 않는다 — 그 길은 401 · 403 을
  // 「관리자 토큰을 잃음」으로 읽는데, 여기서 401 은 끊기가 받아들여진 뒤 이 브라우저 토큰이 함께 죽은 정상 끝이다(LV146).
  // 대화상자의 상태는 `state.leave` 하나이고 닫았다 다시 열면 새 객체라 늦게 온 답이 뒤의 창을 건드리지 않는다.
  function renderLeave() {
    var slot = $("[data-here-actions]");
    if (!slot) return;
    var tok = state.token || null;
    var t = multiMachine(state.status) && state.hereFor === tok ? leaveTarget(state.here) : null;   // mutcheck: web-leave-button-without-token
    var btn = slot.querySelector("[data-leave-computer]");
    if (!t) {
      slot.hidden = true;
      if (btn && !(state.leave && $("#device-dialog") && $("#device-dialog").open)) slot.textContent = "";
      return;
    }
    if (!btn) {
      btn = document.createElement("button");
      btn.type = "button"; btn.className = "btn"; btn.setAttribute("data-leave-computer", "");
      btn.setAttribute("aria-haspopup", "dialog");
      slot.appendChild(btn);
    }
    var text = leaveButtonText(t, currentComputer().tokenGuess, L());   // mutcheck: web-leave-guess-says-this-computer
    if (btn.textContent !== text) btn.textContent = text;
    slot.hidden = false;
  }
  function leaveFailed() { return { ok: false, status: 0, body: null }; }
  function leaveCall(name, arg) {
    var api = nearbyApi();
    if (typeof api[name] !== "function") return Promise.resolve(leaveFailed());
    return Promise.resolve().then(function () { return api[name](arg); }).catch(leaveFailed);
  }
  function openLeaveDialog() {
    var dlg = $("#device-dialog");
    var t = leaveTarget(state.here);
    if (!dlg || dlg.open || state.leave || state.nearby.dialog || !t) return;
    // phase: loading · unread · partial · empty · mismatch · no_computer · unpaired(확인이 꺼진 읽기 결과) · ask ·
    // sending · checking · refused · notyet · unknown · handing_over · removing · ended · ended_login · ended_rest · gone
    var d = state.leave = { phase: "loading", label: t.label, token: state.token || null, rows: [], res: null, sent: null,
      changed: null, changedRow: null, lost: false, rest: 0, timer: null };
    dlg.setAttribute("data-mode", "leave");
    renderLeaveDialog();
    dlg.showModal();
    $("[data-device-cancel]").focus();   // 첫 초점은 닫기 — Enter 한 번에 끊기지 않는다
    leaveCall("devicesHere").then(function (res) {
      if (state.leave !== d || d.phase !== "loading" || d.token !== (state.token || null)) return;
      var r = leaveRead(res);
      d.phase = r.kind; d.rows = r.rows; d.res = res;
      renderLeaveDialog();
    });
  }
  function closedLeave() {
    var d = state.leave;
    var dlg = $("#device-dialog");
    state.leave = null;
    if (d) { clearTimeout(d.timer); d.timer = null; }
    if (dlg) dlg.removeAttribute("data-mode");
    var b = $("[data-leave-computer]");
    if (b) b.focus({ preventScroll: true });
  }
  function renderLeaveDialog() {
    var d = state.leave;
    if (!d) return;
    $("[data-device-title]").innerHTML = leaveIsolated(L(), "devices.leave.title", { name: d.label }, ["name"]);
    var asking = d.rows.length > 0 && LEAVE_OPEN_PHASES.indexOf(d.phase) >= 0 && d.phase !== "unpaired";
    var changed = $("[data-device-changed]");
    changed.hidden = !(asking && d.changed && d.changedRow);
    changed.innerHTML = changed.hidden ? "" : esc(tr("devices.changed." + d.changed, { clock: deviceClockSeconds(d.changedRow.connected_at, tz(), now()) }))
      + (d.changed !== "jobs" && d.changedRow.paired_host ? " · <bdi>" + esc(d.changedRow.paired_host) + "</bdi>" : "");
    $("[data-device-body]").innerHTML = asking ? leaveDialogHtml(d.rows, d.label, L()) : "";
    var text;
    if (d.phase === "removing") {
      text = (d.lost ? tr("devices.leave.status.lost", { detail: nearbyErrorText(d.res, L()) }) + " " : "") + tr("devices.leave.status.removing");
    } else text = leaveStatusText(d.phase, d.res, L(), d.rest);
    var el = $("[data-device-status]");
    if (el.textContent !== text) el.textContent = text;
    var go = $("[data-device-go]");
    var off = !leaveCanConfirm(d.phase) || !d.rows.length;
    if (off && document.activeElement === go) $("[data-device-cancel]").focus();   // 꺼지는 단추가 초점을 잃기 전에
    go.disabled = off;
    go.textContent = asking ? leaveGoText(d.rows, L()) : tr("devices.leave.go");
  }
  /** 창을 닫은 뒤에 온 답은 토스트로 말한다. 한 줄 글이라 `<bdi>` 가 없어 이름에서 방향 바꿈 문자를 뺀다. */
  function leaveSay(d) {
    if (state.leave === d && $("#device-dialog").open) { renderLeaveDialog(); return; }
    var text = d.phase === "removing" ? tr("devices.leave.status.removing") : leaveStatusText(d.phase, d.res, L(), d.rest);
    toast(d.label.replace(LEAVE_BIDI_RE, "") + " · " + text);
  }
  function submitLeave() {
    var d = state.leave;
    if (!d || !leaveCanConfirm(d.phase) || !d.rows.length) return;
    var bodies = leaveBodies(d.rows);   // 그린 줄의 값 그대로 — 보내기 직전에 다시 읽어 바꾸지 않는다
    d.sent = bodies; d.phase = "sending"; d.changed = null; d.changedRow = null; d.res = null; d.lost = false;
    renderLeaveDialog();
    sendLeave(d, bodies, 0);
  }
  /** 워커마다 하나씩, 차례로. 하나라도 받아들여지지 않으면 거기서 멈추고 나머지는 보내지 않는다. */
  function sendLeave(d, bodies, i) {
    if (leaveStale(d)) return;   // 줄을 읽은 뒤 토큰이 바뀌었다 — 새 토큰으로 보내지 않는다
    leaveCall("leaveDevice", bodies[i]).then(function (res) {
      if (leaveStale(d)) return;   // 새 토큰의 401 을 「로그인도 끝남」으로 말하지 않는다
      var out = leaveAnswer(res);
      d.res = res;
      if (out === "removed" || out === "removing") {
        if (i + 1 < bodies.length) { sendLeave(d, bodies, i + 1); return; }
        leaveReread(d); return;
      }
      if (out === "lost") { d.lost = true; leaveReread(d); return; }
      if (out === "login" && i > 0) {   // 앞의 워커가 끊기며 이 브라우저 토큰이 죽었다 — 남은 워커는 요청하지 못했다
        d.phase = "ended_rest"; d.rest = bodies.length - i; leaveSay(d); return;
      }
      if (i > 0) { leaveReread(d); return; }   // 앞의 것은 받아들여졌다 — 목록이 지금을 말하게 한다
      if (out === "changed") {
        var row = res.body && res.body.device;
        var mine = d.rows.map(function (r) { return r.name; }).indexOf(bodies[0].name);
        if (deviceUsable(row) && mine >= 0) {
          d.rows[mine] = row; d.changedRow = row;
          d.changed = reconnected({ connected_at: bodies[0].connected_at }, row) ? "reconnected" : "jobs";
          d.phase = "ask";   // mutcheck: web-leave-dialog-resends
        } else d.phase = "partial";
      } else if (out === "missing") d.phase = "gone";
      else d.phase = out === "login" ? "refused" : out;   // handing_over · unpaired · mismatch · no_computer · refused
      leaveSay(d);
    });
  }
  /** 보낸 뒤(또는 답을 잃은 뒤) 목록을 한 번 다시 읽고 본 대로 말한다. */
  function leaveReread(d) {
    d.phase = "checking";
    if (state.leave === d) renderLeaveDialog();
    leaveCall("devicesHere").then(function (res) { leaveSettle(d, res); });
  }
  /** 이 창이 줄을 읽은 때의 토큰이 지금 토큰이 아니면 모른다고 하고 멈춘다. */
  function leaveStale(d) {
    if (!leaveTokenChanged(d.token, state.token)) return false;
    clearTimeout(d.timer); d.timer = null;
    d.phase = "unknown"; d.res = null;
    leaveSay(d);
    return true;
  }
  function leaveSettle(d, res) {
    if (leaveStale(d)) return;
    if (res && res.status === 401) { d.phase = "ended_login"; d.res = res; leaveSay(d); return; }   // 브라우저 토큰도 죽었다 — 끝(LV146) mutcheck: web-leave-401-as-error
    var r = leaveRead(res);
    var sent = (d.sent || []).map(function (b) { return b.name; });
    var mine = r.rows.filter(function (row) { return row && sent.indexOf(row.name) >= 0; });
    if (r.kind === "empty" || ((r.kind === "ask" || r.kind === "unpaired" || r.kind === "partial") && !mine.length)) {
      d.phase = "ended"; d.res = res;
    } else if (r.kind === "ask" || r.kind === "unpaired" || r.kind === "partial") {
      if (mine.some(deviceRemoving)) { d.phase = "removing"; d.rows = mine; d.res = d.lost ? d.res : res; }
      else if (mine.some(function (row) {
        return (d.sent || []).some(function (b) { return b.name === row.name && b.connected_at !== row.connected_at; });
      })) {
        d.rows = r.rows; d.changed = "repaired"; d.changedRow = mine[0]; d.phase = "ask";
      } else { d.rows = r.rows; d.phase = "notyet"; if (!d.lost) d.res = res; }
    } else { d.phase = "unknown"; d.res = res; }
    leaveSay(d);
    if (d.phase === "removing" && state.leave === d) {
      clearTimeout(d.timer);
      d.timer = setTimeout(function () {
        d.timer = null;
        if (state.leave !== d || d.phase !== "removing") return;
        leaveCall("devicesHere").then(function (again) { if (state.leave === d && d.phase === "removing") leaveSettle(d, again); });
      }, NEARBY_REFRESH_MS);
    }
  }

  // ── 메인 바꾸기 화면(docs/M9-workplan.md §4.7, PR5) — DOM ──
  // 기기 줄의 단추(순수 함수는 위의 `handoverPure`) · `#handover-dialog` · 띠 `#coordinator-banner` · 확인 창 ·
  // 옮겨 감. 서버 호출은 근처 기기와 같은 층(`nearbyCall`)이라 토큰을 잃으면 같은 길로 접힌다.
  function hoState() {
    if (!state.ho) state.ho = { targets: null, targetsSeq: 0, dlg: null, confirm: null };
    return state.ho;
  }
  function handoverFailed() { return { ok: false, status: 0, body: null }; }
  function handoverIsMoved(res) {
    return !!res && res.status === 503 && !!res.body && typeof res.body === "object" && res.body.code === "handed_over";
  }
  function handoverErrorText(res) {
    var b = res && res.body;
    var code = b && typeof b === "object" ? b.code : null;
    if (code === "handover_active") return tr("handover.error.active");
    if (code === "handover_bad_target") return tr("handover.error.bad_target", { detail: nbCell(b.reason || code) });
    return tr("handover.error.failed", { detail: nearbyErrorText(res, L()) });
  }

  /** 대상 자격 읽기. 관리자만, 근처 기기의 기기 목록과 같은 차례로 읽는다. 못 읽었으면 단추도 까닭도 없다. */
  function loadHandoverTargets() {
    var h = hoState();
    if (!nearbyAdmin() || typeof nearbyApi().handoverTargets !== "function") return Promise.resolve(null);
    var seq = (h.targetsSeq += 1);
    return Promise.resolve().then(function () { return nearbyCall("handoverTargets"); }).catch(handoverFailed).then(function (res) {
      if (!res || seq !== h.targetsSeq) return null;
      h.targets = res.ok ? handoverTargetsMap(res.body) : null;
      renderDevices();
      return res;
    });
  }
  function forgetHandoverTargets() {
    var h = hoState();
    h.targets = null; h.targetsSeq += 1;
  }

  /** 점검 결과 단계의 본문 — 옮길 것 · 새 메인에서 돌 수 없는 것 · 기다림. */
  function handoverMissingHtml(missing, lang, showUnknown) {
    if (showUnknown && !Array.isArray(missing)) {   // mutcheck: m9-web-missing-unknown-hidden
      return '<p class="dv-warn" data-handover-missing-unknown>' + esc(T(lang, "handover.result.missing_unknown")) + "</p>";
    }
    var items = (Array.isArray(missing) ? missing : []).slice(0, 50).map(function (m) {
      var kind = m && m.kind;
      var text = kind === "public_url"
        ? T(lang, "handover.missing.public_url", { path: nbCell(m && m.path) })
        : T(lang, "handover.missing.item", { kind: I18N.has("handover.missing." + kind) ? T(lang, "handover.missing." + kind) : nbCell(kind), name: nbCell(m && m.name), path: nbCell(m && m.path) });
      return "<li data-handover-missing-item>" + esc(text) + "</li>";
    }).join("");
    return items ? '<p class="dv-warn">' + esc(T(lang, "handover.result.missing")) + '</p><ul class="dv-jobs" data-handover-missing>' + items + "</ul>" : "";
  }
  function handoverResultHtml(view, lang) {
    var v = view || {}, pre = v.preflight || {}, out = "";
    var p = function (key, args, attr) { return "<p" + (attr ? " " + attr : "") + ">" + esc(T(lang, key, args || {})) + "</p>"; };
    if (pre.sizes && isNum(pre.sizes.db_bytes)) {
      out += p("handover.result.parts", { bytes: fmtBytes(pre.sizes.db_bytes), count: isNum(pre.sizes.files) ? pre.sizes.files : DASH, size: fmtBytes(pre.sizes.files_bytes) }, "data-handover-parts");
    }
    if (isNum(pre.need_bytes)) out += p("handover.result.size", { bytes: fmtBytes(pre.need_bytes) }, "data-handover-size");
    if (isNum(pre.free_bytes)) out += p("handover.result.free", { free: fmtBytes(pre.free_bytes) });
    out += p("handover.result.boxes");
    out += handoverMissingHtml(pre.missing, lang, true);
    out += p("handover.result.sub");
    out += p("handover.result.wait", { n: isNum(v.running) ? v.running : DASH }, "data-handover-wait");   // mutcheck: m9-web-unknown-running-as-zero
    if (isNum(pre.scheduled_soon) && pre.scheduled_soon > 0) out += '<p class="dv-warn" data-handover-scheduled>' + esc(T(lang, "handover.result.scheduled", { n: pre.scheduled_soon })) + "</p>";
    return out;
  }
  function handoverEndedHtml(d, lang) {
    var last = d.last;
    if (!last || last.id !== d.id) return "<p>" + esc(T(lang, "handover.gone")) + "</p>";
    var key = "handover.refused." + last.code;
    var text = last.code && I18N.has(key) ? T(lang, key) : T(lang, "handover.refused.other", { detail: nbCell(last.code) });
    return '<p data-handover-ended>' + esc(text) + "</p>" + handoverMissingHtml(last.missing, lang);
  }
  function handoverPhaseText(v, lang) {
    lang = lang || L();
    if (v.state === "copying") return T(lang, "handover.phase.copying");
    if (v.state === "draining") return T(lang, "handover.phase.draining", { n: isNum(v.running) ? v.running : DASH });
    if (v.state === "sealed") return T(lang, "handover.phase.sealed");
    return T(lang, "handover.phase.unknown");
  }
  /** 대화상자와 띠의 「취소」가 보이는 때 — 봉인 뒤(`db_served_at`)에는 새 메인이 답하지 않거나 닿지 않을 때만(§4.7 6). */
  function handoverCancelAllowed(v) {
    if (!v) return false;
    if (v.state === "sealed") return v.target_silent === true || v.target_unreachable === true;
    return v.state === "offered" || v.state === "copying" || v.state === "draining";
  }
  /** 읽은 문서 → 대화상자의 단계. */
  function handoverPhase(d) {
    var v = d.view;
    if (!v || (d.id && v.id !== d.id)) return "ended";
    if (v.state === "offered") return v.preflight && v.preflight.ready === true ? "result" : "checking";
    if (v.state === "retired") return "done";
    return "progress";
  }

  function renderHandoverDialog() {
    var d = hoState().dlg;
    var dlg = $("#handover-dialog");
    if (!d || !dlg) return;
    var q = function (sel) { return dlg.querySelector(sel); };
    var v = d.view || {}, lang = L();
    q("[data-handover-title]").textContent = tr("handover.dialog.title", { name: d.name });
    var status = "", body = "";
    if (d.phase === "offering") status = tr("handover.status.sending");
    else if (d.phase === "checking") status = tr("handover.dialog.checking", { name: d.name });
    else if (d.phase === "result") body = handoverResultHtml(v, lang);
    else if (d.phase === "progress") status = handoverPhaseText(v, lang);
    else if (d.phase === "ended") body = handoverEndedHtml(d, lang);
    else if (d.phase === "done") status = tr("handover.done", { url: d.toUrl || v.to_url || DASH });
    if (d.error) status = d.error;
    else if (d.readError) status = tr("handover.status.unread", { detail: d.readError });
    q("[data-handover-status]").textContent = status;
    var bodyEl = q("[data-handover-body]");
    if (bodyEl.innerHTML !== body) bodyEl.innerHTML = body;
    var bar = q("[data-handover-progress]");
    bar.hidden = d.phase !== "progress";
    if (!bar.hidden) {
      var pct = handoverProgressValue(v.done_bytes, v.total_bytes);
      if (pct == null) bar.removeAttribute("value"); else bar.value = pct;
    }
    var start = q("[data-handover-start]");
    start.hidden = d.phase !== "result" || !!d.readError;   // mutcheck: m9-web-start-after-failed-read
    start.setAttribute("aria-disabled", d.starting ? "true" : "false");   // `disabled` 가 아니다 — 두 번째 누름을 막는 것은 `submitHandoverStart` 의 검사 하나다
    q("[data-handover-cancel]").hidden = !(d.phase === "progress" && handoverCancelAllowed(v));
  }
  function scheduleHandoverPoll(d) {
    clearTimeout(d.timer); d.timer = null;
    if (hoState().dlg !== d || ["checking", "result", "progress"].indexOf(d.phase) < 0) return;
    d.timer = setTimeout(function () {
      d.timer = null;
      if (hoState().dlg !== d) return;
      var seq = (d.seq += 1);
      nearbyCall("handover").catch(handoverFailed).then(function (res) {
        if (!res || hoState().dlg !== d || seq !== d.seq) return;   // 닫았거나 더 새 읽기가 있다
        if (handoverIsMoved(res)) { handoverDone(d, res.body.to_url); return; }
        if (res.ok && res.body && typeof res.body === "object" && "handover" in res.body) { d.readError = null; applyHandoverDoc(d, res.body); return; }
        d.readError = nearbyErrorText(res, L());   // 못 읽어도 지난 단계는 두고 계속 읽는다
        renderHandoverDialog(); scheduleHandoverPoll(d);
      });
    }, HANDOVER_POLL_MS);
  }
  function applyHandoverDoc(d, doc) {
    d.view = doc.handover || null; d.last = doc.last || null;
    if (d.view && !d.id) d.id = d.view.id;
    d.phase = handoverPhase(d);
    renderHandoverDialog(); scheduleHandoverPoll(d);
    if (d.phase === "done") handoverDone(d, d.view && d.view.to_url);
  }
  /** 옛 메인이 은퇴했다(503 `handed_over`) — 끝났다고 말하고 새 주소로 간다. */
  function handoverDone(d, toUrl) {
    d.phase = "done"; d.toUrl = typeof toUrl === "string" ? toUrl : null;
    clearTimeout(d.timer); d.timer = null;
    renderHandoverDialog();
    handedOver(toUrl);
  }

  function openHandoverDialog(key, trigger) {
    var dlg = $("#handover-dialog"), h = hoState();
    var name = handoverNameOf(key);
    if (!dlg || dlg.open || !name) return;
    var d = h.dlg = { name: name, key: key, phase: "offering", id: null, view: null, last: null, error: null, readError: null, starting: false, seq: 0, timer: null };
    state.lastTrigger = trigger || null;
    renderHandoverDialog();
    dlg.showModal();
    dlg.querySelector("[data-handover-close]").focus();   // 첫 초점은 닫기 — Enter 한 번에 시작되지 않는다
    nearbyCall("handoverOffer", { target: name }).catch(handoverFailed).then(function (res) {
      if (!res) return;
      if (h.dlg !== d) {   // 답이 오기 전에 닫았다 — 생긴 제안은 치운다
        if (res.ok && res.body && res.body.handover) nearbyCall("handoverCancel", res.body.handover.id).catch(handoverFailed);
        return;
      }
      if (handoverIsMoved(res)) { handoverDone(d, res.body.to_url); return; }
      if (res.ok && res.body && typeof res.body === "object" && res.body.handover) { applyHandoverDoc(d, res.body); return; }
      d.phase = "error"; d.error = handoverErrorText(res);
      renderHandoverDialog();
    });
  }
  function handoverNameOf(key) {
    var doc = state.nearby.devices;
    var list = doc && Array.isArray(doc.devices) ? doc.devices : [];
    for (var i = 0; i < list.length; i++) {
      if (list[i] && typeof list[i].name === "string" && deviceKey(list[i].name) === key) return list[i].name;
    }
    return null;
  }
  /** 토큰을 잃었다 — 닫으며 `DELETE` 를 보내지 않는다(보낼 토큰이 없다). */
  function abandonHandoverDialog() {
    var d = hoState().dlg;
    if (d) d.noCancel = true;
    closeHandoverDialog();
    var conf = $("#handover-confirm-dialog");
    if (conf && conf.open) conf.close();
  }
  function closeHandoverDialog() {
    var dlg = $("#handover-dialog");
    if (dlg && dlg.open) dlg.close();
  }
  /** 「바꾸기 시작」. 첫 답이 오기 전의 두 번째 누름은 보내지 않는다. */
  function submitHandoverStart() {
    var d = hoState().dlg;
    if (!d || d.phase !== "result" || d.starting) return;   // mutcheck: m9-web-start-twice
    d.starting = true; d.error = null;
    renderHandoverDialog();
    nearbyCall("handoverStart", { id: d.id }).catch(handoverFailed).then(function (res) {
      if (!res || hoState().dlg !== d) return;
      if (handoverIsMoved(res)) { handoverDone(d, res.body.to_url); return; }
      if (res.ok && res.body && typeof res.body === "object" && res.body.handover) { applyHandoverDoc(d, res.body); return; }
      d.starting = false; d.error = handoverErrorText(res);   // 거절됐다 — 다시 누를 수 있다
      renderHandoverDialog();
    });
  }
  /** 진행 단계의 「취소」. 봉인 뒤에는 확인 창을 거친다(§4.7 6). */
  function submitHandoverCancel(trigger) {
    var d = hoState().dlg;
    if (!d || d.phase !== "progress" || !handoverCancelAllowed(d.view)) return;
    if (d.view.state === "sealed") { openHandoverConfirm(d.view.target_unreachable === true ? "cancel_unreachable" : "cancel_silent", nbCell(d.view.target), trigger); return; }
    nearbyCall("handoverCancel", d.id).catch(handoverFailed).then(function (res) {
      if (!res || hoState().dlg !== d) return;
      if (handoverIsMoved(res)) { handoverDone(d, res.body.to_url); return; }
      if (res.ok && res.body && typeof res.body === "object") { d.error = null; d.view = null; d.last = res.body.last || null; d.phase = "ended"; clearTimeout(d.timer); renderHandoverDialog(); fetchStatus(); return; }
      d.error = handoverErrorText(res); renderHandoverDialog();
    });
  }
  /** 닫으면 점검 · 결과 단계의 제안은 `DELETE` 로 치운다(시작하기 전이라 되돌릴 것이 없다). 진행 중이면 그대로 둔다. */
  function onHandoverDialogClosed() {
    var h = hoState(), d = h.dlg;
    if (!d) return;
    clearTimeout(d.timer); d.timer = null;
    h.dlg = null;
    if ((d.phase === "checking" || d.phase === "result") && !d.starting && !d.noCancel && d.id) {
      nearbyCall("handoverCancel", d.id).catch(handoverFailed).then(function () { loadHandoverTargets(); });
    }
    restoreTrigger();
  }

  // 확인 창 — 「옛 메인 없이 시작」(H5)과 봉인 뒤의 「교체 취소」(H12 · H18)
  function openHandoverConfirm(kind, name, trigger) {
    var dlg = $("#handover-confirm-dialog"), h = hoState();
    if (!dlg || dlg.open) return;
    h.confirm = { kind: kind, name: name, busy: false };
    dlg.querySelector("[data-handover-confirm-text]").textContent = tr("handover.confirm." + kind, { name: name });
    dlg.querySelector("[data-handover-confirm-status]").textContent = "";
    dlg.querySelector("[data-handover-confirm-go]").disabled = false;
    if (trigger) state.lastTrigger = trigger;
    dlg.showModal();
    dlg.querySelector("[data-handover-confirm-close]").focus();
  }
  var mergeTo = null;
  /** 합치기 · 취소 · 다시 시작 뒤 — 상태를 곧 다시 읽는다. */
  function refreshAfterMerge() { fetchStatus(); }
  /** 합치기 확인 창(M9 §4.8 3) — 이 메인은 남은 일을 마친 뒤 `to` 의 서브가 된다. */
  function openMergeDialog(to, name, trigger) {
    var dlg = $("#merge-dialog");
    if (!dlg || dlg.open || !to) return;
    mergeTo = to;
    dlg.querySelector("[data-merge-text]").textContent = tr("coordinators.merge.ask", { name: name || to });
    dlg.querySelector("[data-merge-status]").textContent = "";
    dlg.querySelector("[data-merge-go]").disabled = false;
    if (trigger) state.lastTrigger = trigger;
    dlg.showModal();
    dlg.querySelector("[data-merge-close]").focus();
  }
  function submitMerge() {
    var dlg = $("#merge-dialog");
    if (!dlg || !mergeTo) return;
    var sent = state.token;   // 부른 때의 토큰 — 토큰이 바뀐 뒤에 온 답은 버린다(fetchRouting 과 같다)
    var go = dlg.querySelector("[data-merge-go]"), status = dlg.querySelector("[data-merge-status]");
    go.disabled = true;
    nearbyCall("merge", { url: mergeTo }).catch(function () { return null; }).then(function (r) {
      if (!r) { go.disabled = false; return; }
      if (state.token !== sent) { go.disabled = false; return; }   // mutcheck: m9-web-merge-late-answer-shown
      if (r.ok) { dlg.close(); refreshAfterMerge(); return; }
      go.disabled = false;
      var b = r.body || {};
      var count = typeof b.scheduled === "number" ? b.scheduled : (Array.isArray(b.scheduled) ? b.scheduled.length : null);
      status.textContent = b.code === "merge_has_scheduled" && count !== null
        ? tr("coordinators.merge.scheduled", { count: count })
        : tr("coordinators.merge.failed", { detail: nearbyErrorText(r, L()) });
    });
  }
  function submitHandoverConfirm() {
    var c = hoState().confirm, dlg = $("#handover-confirm-dialog");
    if (!c || !dlg || c.busy) return;
    c.busy = true;
    var go = dlg.querySelector("[data-handover-confirm-go]"), status = dlg.querySelector("[data-handover-confirm-status]");
    go.disabled = true;
    var fail = function (detail) { c.busy = false; go.disabled = false; status.textContent = tr("handover.confirm.failed", { detail: detail }); };
    // 상태 문서에는 교체 번호가 없다 — 읽어서 번호와 상태를 확인한 뒤에 보낸다
    nearbyCall("handover").catch(handoverFailed).then(function (res) {
      if (!res) return;
      var v = res.ok && res.body ? res.body.handover : null;
      var want = c.kind === "live" ? "pending" : "sealed";
      if (!v || v.state !== want) { fail(v ? String(v.state) : nearbyErrorText(res, L())); return; }
      var call = c.kind === "live" ? nearbyCall("handoverLive", { id: v.id, old_main_gone: true }) : nearbyCall("handoverCancel", v.id);
      return call.catch(handoverFailed).then(function (r) {
        if (!r) return;
        if (!r.ok) { fail(nearbyErrorText(r, L())); return; }
        c.busy = false;
        dlg.close(); closeHandoverDialog();
        toast(tr("handover.confirm.done"));
        fetchStatus();
      });
    });
  }

  /** 띠 — `#summary` 앞의 형제. 같은 글이면 다시 쓰지 않는다(눌린 단추의 초점이 남는다). */
  function renderCoordinatorBanner() {
    var el = $("#coordinator-banner");
    if (!el) return;
    var st = state.status || {};
    var html = handoverBannerHtml(st.handover, nearbyAdmin(), L())
      + coordinatorsBannerHtml(st.coordinators_seen, st.server && st.server.paused, st.handover, nearbyAdmin(), L());
    if (el.getAttribute("data-html") === html) return;
    el.setAttribute("data-html", html);
    el.innerHTML = html;
    el.hidden = html === "";
  }

  var movedToGo = null;
  /** 메인이 옮겨졌다(503 `handed_over`) — 한 번만 알리고 `<to_url>/#/moved/<토큰>` 으로 간다(§4.7 3). */
  function handedOver(toUrl) {
    if (movedToGo) return;
    var token = state.token && !state.tokenBad ? state.token : null;
    var url = handoverMovedUrl(toUrl, token);
    if (!url) return;
    try { if (new URL(url).origin === location.origin) return; } catch (e) { return; }   // 제 자리로 되돌아 돌지 않는다
    movedToGo = url;
    toast(tr("handover.moving", { url: String(toUrl) }));
    setTimeout(function () { location.assign(url); }, MOVED_GO_MS);
  }
  /** 옮겨 온 쪽 — `#/moved/<토큰>` 을 받는다. 저장된 토큰이 없거나 이 출처가 그것을 거절할 때만 쓴다(약속 M ⑤).
      `Promise` 를 돌려주고 `boot` 이 기다린다(약속 S). */
  function adoptMovedToken() {
    var v = adoptHashToken("#/moved/");
    if (!v) return Promise.resolve(null);
    var stored = lsGet("rcm.token");
    var use = function () {
      lsSet("rcm.token_via", null);   // 옮겨 온 토큰은 이 브라우저가 어느 컴퓨터인지 말하지 않는다
      lsSet("rcm.token", v); state.token = v;
      // 옮겨 온 토큰은 확인 전이다 — 앞 토큰의 admin · 출시 권한을 그 곁에 두지 않는다. 확인이 실패해도
      // 이미 같은 토큰이라 verifyToken 의 catch 는 지우지 않는다(M19 결정 809 · 827, 로그인 표 갈래와 같다)
      state.admin = false; state.release = null;
      // 이름 · 거부 표시도 지우고 토큰 단추를 다시 그린다 — 확인이 날아가 있는 동안에도, 실패한 뒤에도 앞 토큰의
      // 이름이 머리에 남지 않는다(M19 빈틈 재확인 2, 로그인 표 갈래와 같다)
      state.me = null; state.tokenBad = false; state.routing = null;   // mutcheck: m19-web-moved-keeps-old-name
      renderTokenButton();
      renderStore();
      return verifyToken(v, true);
    };
    if (!stored) return use();
    return fetch("/api/whoami", { headers: { Authorization: "Bearer " + stored }, cache: "no-store" })
      .then(function (r) { return r.status; }, function () { return 0; })
      .then(function (status) { return handoverMovedDecision(stored, status) === "use" ? use() : null; });
  }

  function wireHandover() {
    var band = $("#coordinator-banner");
    if (band) band.addEventListener("click", function (ev) {
      var t = ev.target.closest("button");
      if (!t || !band.contains(t)) return;
      var s = (state.status && state.status.handover) || {};
      if (t.hasAttribute("data-handover-cancel")) openHandoverConfirm(s.target_unreachable === true ? "cancel_unreachable" : "cancel_silent", nbCell(s.target), t);
      else if (t.hasAttribute("data-handover-live")) openHandoverConfirm("live", nbCell(s.target), t);
      else if (t.hasAttribute("data-merge-to")) openMergeDialog(t.getAttribute("data-merge-to"), t.getAttribute("data-merge-name"), t);
      else if (t.hasAttribute("data-merge-cancel")) {
        var sentC = state.token;
        nearbyCall("handoverCancel", "").catch(function () { return null; }).then(function (r) { if (r && state.token === sentC) refreshAfterMerge(); });
      } else if (t.hasAttribute("data-merge-resume")) {
        var sentR = state.token;
        nearbyCall("resume").catch(function () { return null; }).then(function (r) { if (r && state.token === sentR) refreshAfterMerge(); });
      }
    });
    var mdlg = $("#merge-dialog");
    if (mdlg) {
      mdlg.querySelector("form").addEventListener("submit", function (ev) { ev.preventDefault(); submitMerge(); });
      mdlg.querySelector("[data-merge-close]").addEventListener("click", function () { mdlg.close(); });
    }
    var dlg = $("#handover-dialog");
    if (dlg) {
      dlg.querySelector("[data-handover-start]").addEventListener("click", submitHandoverStart);
      dlg.querySelector("[data-handover-cancel]").addEventListener("click", function (ev) { submitHandoverCancel(ev.currentTarget); });
      dlg.querySelector("[data-handover-close]").addEventListener("click", closeHandoverDialog);
      dlg.addEventListener("close", onHandoverDialogClosed);
    }
    var conf = $("#handover-confirm-dialog");
    if (conf) {
      conf.querySelector("form").addEventListener("submit", function (ev) { ev.preventDefault(); submitHandoverConfirm(); });
      conf.querySelector("[data-handover-confirm-close]").addEventListener("click", function () { conf.close(); });
      conf.addEventListener("close", function () { hoState().confirm = null; restoreTrigger(); });
    }
  }

  function applyHash() {
    // 이미 연 페이지에 붙여 넣은 설치 링크 — 답을 기다리지 않는다(`replaceState` 는 `hashchange` 를 부르지 않는다)
    var ticket = adoptHashToken("#/token/");
    if (ticket) applyLoginTicket(ticket);
    adoptMovedToken();   // M9 — `#/moved/<토큰>` 도 같은 자리에서(답을 기다리지 않는다)
    var route = parseRoute(location.hash);
    if (route.view === "store") { closeDrawer(true); enterStore(route.repo, route); return; }
    if (route.view === "nearby") { closeDrawer(true); enterNearby(); return; }
    if (state.view !== "queue") showView("queue");
    var m = /^#\/jobs\/(\d+)(\/log)?$/.exec(location.hash);
    if (!m) { closeDrawer(true); return; }
    var id = parseInt(m[1], 10);
    if (m[2]) { if (state.token) openDrawer(id); else gotoJob(id); }
    else { closeDrawer(true); gotoJob(id); }
  }

  function afterLoad(fn) {
    if (document.readyState === "complete") fn(); else window.addEventListener("load", fn, { once: true });
  }
  function boot() {
    state.noSse = /[?&]poll=1(&|$)/.test(location.search);
    state.debug = /[?&]debug=1(&|$)/.test(location.search);
    loadLang();
    applyStatic();
    loadExpanded();
    loadPlaceAll();
    loadBoardOpen();
    lsSet("rcm.collapsed", null);   // 뜻이 뒤집힌 옛 키 — 남겨 두면 영영 남는다
    // 설치 링크의 조각은 받자마자 주소창에서 지운다 — 값은 로그인 표이고 토큰이 아니다(M12 §4.1.4)
    var linkValue = adoptHashToken("#/token/");
    var movedDone = adoptMovedToken();   // M9 — 옮겨 온 토큰을 먼저 받는다. 아래 확인이 끝나기 전에 저장값을 다시 읽는다(약속 S)
    state.token = lsGet("rcm.token");
    wireTokenDialog(); wireComputer(); wireClicks(); wireLang(); wireHostDetails(); wireMachines(); wireBoard(); wireStore(); wireNearby(); wireBand(); renderTokenButton();
    // 차례(§4.1.2): ① 저장된 토큰으로 컴퓨터를 묻는다 ② 옛 토큰을 확인한다(옛 이름을 알아야 알림을 띄울 수 있다)
    // ③ 「값 → 토큰」 갈래를 기다린다 ④ 저장된 토큰을 다시 읽어 그 토큰의 답을 기다린다(시한 `HERE_WAIT_MS`)
    // ⑤ 상태를 받고 첫 렌더. `bootGate` 가 첫 렌더 전의 그림을 막는다 — 「모름」이 먼저 보였다 바뀌지 않게
    refreshComputer();
    var first = (state.token ? verifyToken(state.token, true) : Promise.resolve())
      .then(function () { return linkValue ? applyLoginTicket(linkValue) : null; })
      .then(function () { return movedDone; })   // M9 — 옮겨 온 토큰의 확인도 끝난 뒤에 저장된 토큰을 읽는다(약속 S)
      .then(function () {
        state.token = lsGet("rcm.token");
        return Promise.all([refreshComputer(), fetchStatus()]);
      });
    first.catch(function () {
      // 시작 사슬의 한 갈래가 거절돼도 화면은 나온다 — 저장된 토큰을 다시 읽고 상태를 바로 받는다
      state.token = lsGet("rcm.token");
      return Promise.all([refreshComputer(), fetchStatus()]);   // mutcheck: here-boot-recovery-skips-status
    }).then(function () {   // mutcheck: here-boot-rejection-blanks-page
      state.bootGate = false;
      state.tz = state.status && state.status.display_timezone ? state.status.display_timezone : null;
      render(); startPolling();
      // 탭은 `/api/repos` 가 릴리스 프로파일을 하나라도 주는 서버에만 있다 — 404 면 큐 화면 그대로
      loadRepos().then(applyHash);
      // SSE 는 load 뒤에 연다 — 열린 스트림이 load 를 붙들면 headless 렌더·인쇄가 끝나지 않는다
      afterLoad(function () { setTimeout(openSse, 0); });
    });
    setInterval(tick, TICK_MS);
  }
  if (document.readyState === "loading") document.addEventListener("DOMContentLoaded", boot); else boot();
})(typeof window !== "undefined" ? window : null);
