"""M11 PR3 — 재사용 잡의 배지 · 「다시 돌리기」 · 로그 서랍(SH42 SH43 SH75 SH76).

명세는 docs/m11-workplan.md §4.4 · §4.9.

SH43 은 node 로 app.js 의 순수 함수를 부른다(`tests/web/reuse_m11.test.js` 가 같은 함수를 더 넓게
잠그고, 여기서는 행마다 「확인할 결과」 하나씩을 파이썬 쪽에서 다시 단언한다 — scenario_trace 는
파이썬 시험만 읽는다). node 가 없으면 그 시험만 skip 이다.

나머지는 진짜 Chrome(CDP)이 그린 DOM 이다. 서버는 `fake_rcm_http.FakeRcm` 이 패키지의 web/ 파일과
손으로 쓴 `/api/status` · `/api/whoami` · 로그를 내준다(`test_web_layout_m5n` 과 같은 방법). 운영
8787 에는 붙지 않는다. 답을 늦추는 시험은 짧은 지연이 아니라 **붙잡았다가 시험이 놓는다**(Event).
Chrome 이 없으면 skip, `RCM_CHROME` 이 있는데 못 찾으면 실패다(`test_web_browser` 의 규칙).
"""

from __future__ import annotations

import json
import shutil
import subprocess
import threading
import time
from collections.abc import Callable, Iterator
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from fake_rcm_http import FakeRcm, RawReply
from test_web_browser import CHROME, CHROME_REQUIRED, Chrome
from test_web_layout_m5n import FIXTURE_NOW, FIXTURES, WEB, shifted

ROOT = Path(__file__).resolve().parent.parent
APP = ROOT / "src" / "remote_ci_monitor" / "web" / "app.js"

needs_chrome = pytest.mark.skipif(
    CHROME is None and not CHROME_REQUIRED, reason="no Chrome binary found (set RCM_CHROME)"
)

ORIGIN = 410  # 원본 잡 — 픽스처의 `succeeded` 최근 행
MINE = 500  # bob 이 낸 재사용 잡
THEIRS = 501  # alice 가 낸 재사용 잡
NEW = 520  # 「다시 돌리기」가 만든 새 잡


# ── node 로 순수 함수 부르기 ──────────────────────────────────────────────────

_NODE_DRIVER = r"""
globalThis.window = globalThis;
const rcm = require(process.argv[1]);
const jobs = JSON.parse(process.argv[2]);
// 함수가 없으면 빈 글이 아닌 표지를 돌려준다 — 시험이 던지지 않고 값으로 빨개지게
const call = (name, ...args) =>
  typeof rcm[name] === "function" ? rcm[name](...args) : "<" + name + " is missing>";
const out = [];
for (const job of jobs) {
  for (const lang of ["ko", "en"]) {
    out.push([
      call("reusedFromHtml", job, lang),
      call("runAgainButtonHtml", job, { me: "bob-desk", admin: true }, lang),
    ]);
  }
}
process.stdout.write(JSON.stringify(out));
"""


def node_html(jobs: list[Any]) -> list[list[str]]:
    node = shutil.which("node")
    if node is None:
        pytest.skip("node is not installed — the web half runs in tests/web (node --test)")
    done = subprocess.run(
        [node, "-e", _NODE_DRIVER, str(APP), json.dumps(jobs)],
        capture_output=True,
        text=True,
        timeout=20,
        check=True,
    )
    return json.loads(done.stdout)


def origin_args() -> dict[str, Any]:
    return {
        "job_id": ORIGIN,
        "requester": "alice@laptop",
        "ran_on": "build-01",
        "finished_at": "2026-12-03T10:00:00Z",
    }


def test_sh43_jobs_that_did_not_reuse_draw_no_badge_and_no_button():
    # SH43 — `summary_code` 가 `reused_result` 가 아닌 끝난 잡은 둘 다 빈 글
    # (superseded · failed 포함)
    plain = [
        {"id": 1, "state": "succeeded", "summary_code": None, "summary_args": None},
        {"id": 2, "state": "failed", "summary_code": "exit_code", "summary_args": {"code": 1}},
        {"id": 3, "state": "cancelled", "summary_code": "superseded", "summary_args": {"by": 9}},
        {
            "id": 4,
            "state": "succeeded",
            "summary_code": "exit_code",
            "summary_args": origin_args(),
            "reused_from": origin_args(),
        },
    ]
    got = node_html(plain)
    assert len(got) == len(plain) * 2
    assert all(badge == "" and button == "" for badge, button in got), got


def test_sh43_a_reused_job_does_draw_both_so_the_empty_answer_is_not_a_dead_function():
    job = {
        "id": 9,
        "state": "succeeded",
        "requester": {"name": "bob-desk", "label": "bob@desk"},
        "summary_code": "reused_result",
        "summary_args": origin_args(),
        "reused_from": origin_args(),
    }
    (ko_badge, ko_button), (en_badge, en_button) = node_html([job])
    assert "재사용 · #410" in ko_badge and "다시 돌리기" in ko_button
    assert "reused · #410" in en_badge and "Run again" in en_button


# ── 진짜 Chrome ──────────────────────────────────────────────────────────────


def reused_row(base: dict[str, Any], jid: int, name: str, label: str) -> dict[str, Any]:
    """`base`(보통 잡 행)를 재사용 잡 행으로 — 돌지 않았으니 시작 · 소요가 없다."""
    return {
        **base,
        "id": jid,
        "state": "succeeded",
        "exit_code": 0,
        "requester": {"name": name, "label": label},
        "started_at": None,
        "job_seconds": None,
        "summary": f"passed in job #{ORIGIN}, not run again",
        "summary_code": "reused_result",
        "summary_args": origin_args(),
        "reused_from": origin_args(),
        "failed_step": None,
        "url": f"http://macmini:8787/#/jobs/{jid}",
        "transitions": [
            {"state": "uploading", "at": base["finished_at"]},
            {"state": "succeeded", "at": base["finished_at"]},
        ],
    }


def status_with_reused(*, running: int | None = None) -> dict[str, Any]:
    doc = json.loads((FIXTURES / "status-main.json").read_text())
    pool = doc["pools"][0]
    recent = pool["recent"]
    template = next(r for r in recent if r["id"] == ORIGIN)
    # 최근 목록은 새것이 앞이다 — 처음 다섯 행에 보이게 앞에 둔다
    pool["recent"] = [
        reused_row(template, MINE, "bob-desk", "bob@desk"),
        reused_row(template, THEIRS, "alice-laptop", "alice@laptop"),
        *recent,
    ]
    pool["recent_count"] = len(pool["recent"])
    if running is not None:
        base = pool["queue"][0]
        pool["queue"] = [
            {
                **base,
                "id": running,
                "state": "queued",
                "key": "gate",
                "requester": {"name": "bob-desk", "label": "bob@desk"},
            },
            *pool["queue"],
        ]
    return doc


def shifted_status(**kw: Any) -> Any:
    delta = datetime.now(UTC).replace(microsecond=0) - FIXTURE_NOW
    return shifted(status_with_reused(**kw), delta)


@pytest.fixture
def make_page() -> Iterator[Callable[..., FakeRcm]]:
    servers: list[FakeRcm] = []

    def make(who: str | None = "bob-desk", admin: bool = False) -> FakeRcm:
        srv = FakeRcm(static_dir=WEB)
        servers.append(srv)
        srv.route("GET", "/api/status", shifted_status())
        if who is None:
            srv.route("GET", "/api/whoami", {"error": "no token"}, status=401)
        else:
            srv.route("GET", "/api/whoami", {"name": who, "admin": admin})
        return srv

    yield make
    for srv in servers:
        srv.close()


def open_page(
    c: Chrome,
    srv: FakeRcm,
    lang: str,
    *,
    width: int = 390,
    token: str | None = "tok-test",
    hash_: str = "",
) -> None:
    c.viewport(width, 844, mobile=width < 700)
    if token is not None:
        c.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": f"localStorage.setItem('rcm.token', {json.dumps(token)});"},
        )
    ready = f"document.querySelector('.rrow[data-job=\"{MINE}\"]') !== null"
    c.open(f"{srv.url}/?poll=1&lang={lang}{hash_}", ready_js=ready)


def wait_js(c: Chrome, expr: str, timeout: float = 15.0) -> Any:
    deadline = time.monotonic() + timeout
    last: Any = None
    while time.monotonic() < deadline:
        try:
            last = c.eval(expr)
        except (AssertionError, RuntimeError):
            last = None
        if last:
            return last
        time.sleep(0.05)
    raise AssertionError(f"{expr!r} never became truthy (last {last!r})")


def wait_calls(srv: FakeRcm, path: str, count: int, timeout: float = 15.0) -> None:
    """가짜 서버가 `POST path` 를 `count` 번 받을 때까지 기다린다(요청은 클릭보다 늦게 닿는다)."""
    deadline = time.monotonic() + timeout
    while time.monotonic() < deadline:
        if len(srv.calls("POST", path)) >= count:
            return
        time.sleep(0.02)
    raise AssertionError(f"{path} got {len(srv.calls('POST', path))} calls, wanted {count}")


ROW_JS = """
((id) => {
  const row = document.querySelector('.rrow[data-job="' + id + '"]');
  if (!row) return null;
  const badge = row.querySelector('[data-reused-badge]');
  const run = row.querySelector('[data-run-again]');
  return {
    badge: badge ? badge.textContent.trim() : null,
    goto: badge ? badge.getAttribute('data-goto') : null,
    tag: badge ? badge.tagName : null,
    run: run ? run.textContent.trim() : null,
    runDisabled: run ? run.disabled : null,
  };
})
"""


def row_of(c: Chrome, jid: int) -> dict[str, Any]:
    return c.eval(f"({ROW_JS})({jid})")


def no_sideways_scroll(c: Chrome) -> bool:
    return bool(c.eval("document.documentElement.scrollWidth <= window.innerWidth + 1"))


@needs_chrome
@pytest.mark.parametrize(
    ("lang", "badge", "button"),
    [("ko", "재사용 · #410", "다시 돌리기"), ("en", "reused · #410", "Run again")],
)
def test_sh42_the_badge_links_to_the_original_and_the_button_is_the_requesters(
    make_page, tmp_path, lang, badge, button
):
    # SH42 — bob@desk 토큰: 자기 재사용 잡에는 배지 + 버튼, alice 의 재사용 잡에는 배지만(390px)
    page = make_page("bob-desk")
    with Chrome(tmp_path / f"chrome-sh42-{lang}", window="500,900") as c:
        open_page(c, page, lang)
        wait_js(
            c,
            "/bob-desk/.test(document.querySelector('#tok-btn').textContent)",
        )
        mine, theirs = row_of(c, MINE), row_of(c, THEIRS)
        assert (mine["badge"], mine["tag"], mine["goto"]) == (badge, "BUTTON", str(ORIGIN))
        assert mine["run"] == button and mine["runDisabled"] is False
        assert (theirs["badge"], theirs["goto"]) == (badge, str(ORIGIN))
        assert theirs["run"] is None
        # 배지는 #A 로 가는 링크다 — 누르면 원본 행이 강조된다
        c.eval(f"document.querySelector('.rrow[data-job=\"{MINE}\"] [data-reused-badge]').click()")
        wait_js(c, f"document.querySelector('.rrow[data-job=\"{ORIGIN}\"].hl') !== null")
        assert no_sideways_scroll(c)


@needs_chrome
def test_sh42_another_token_sees_the_badge_but_no_button(make_page, tmp_path):
    # SH42 — alice@laptop(admin 아님)의 토큰이면 bob 의 재사용 잡에도 버튼이 없다
    page = make_page("alice-laptop")
    with Chrome(tmp_path / "chrome-sh42-alice", window="500,900") as c:
        open_page(c, page, "ko")
        wait_js(c, "/alice-laptop/.test(document.querySelector('#tok-btn').textContent)")
        mine, theirs = row_of(c, MINE), row_of(c, THEIRS)
        assert mine["badge"] == "재사용 · #410" and mine["run"] is None
        assert theirs["badge"] == "재사용 · #410" and theirs["run"] == "다시 돌리기"


@needs_chrome
def test_sh42_an_admin_token_sees_the_button_on_both(make_page, tmp_path):
    page = make_page("macmini-admin", admin=True)
    with Chrome(tmp_path / "chrome-sh42-admin", window="500,900") as c:
        open_page(c, page, "en")
        wait_js(c, "/macmini-admin/.test(document.querySelector('#tok-btn').textContent)")
        assert row_of(c, MINE)["run"] == "Run again"
        assert row_of(c, THEIRS)["run"] == "Run again"


@needs_chrome
def test_sh42_without_a_token_there_is_a_badge_and_still_no_button(make_page, tmp_path):
    page = make_page(None)
    with Chrome(tmp_path / "chrome-sh42-anon", window="500,900") as c:
        open_page(c, page, "ko", token=None)
        assert row_of(c, MINE)["badge"] == "재사용 · #410"
        assert row_of(c, MINE)["run"] is None and row_of(c, THEIRS)["run"] is None


@needs_chrome
@pytest.mark.parametrize("width", [320, 390, 1280])
def test_sh42_the_row_never_scrolls_sideways_at_320_390_and_1280(make_page, tmp_path, width):
    page = make_page("bob-desk")
    for lang in ("ko", "en"):
        with Chrome(tmp_path / f"chrome-wide-{width}-{lang}", window="1300,900") as c:
            open_page(c, page, lang, width=width)
            wait_js(c, "/bob-desk/.test(document.querySelector('#tok-btn').textContent)")
            assert row_of(c, MINE)["run"] is not None
            assert no_sideways_scroll(c), (width, lang)


def run_again_route(srv: FakeRcm, *, status: int = 200) -> threading.Event:
    """`POST /jobs/500/run-again` 를 붙잡는다 — 시험이 `release` 를 켤 때까지 답하지 않는다."""
    release = threading.Event()

    def answer(_body: Any) -> Any:
        assert release.wait(20), "the test never released the answer"
        if status == 200:
            return {"job_id": NEW, "url": f"{srv.url}/#/jobs/{NEW}", "state": "queued"}
        return {"error": "token rejected"}

    srv.route("POST", f"/jobs/{MINE}/run-again", answer, status=status)
    return release


@needs_chrome
def test_sh75_one_press_sends_one_request_disables_the_button_and_highlights_the_new_job(
    make_page, tmp_path
):
    # SH75 — 토큰이 있을 때: `POST /jobs/B/run-again` 한 번, 답까지 버튼이 꺼지고,
    # 토스트가 새 번호를 말하고 큐에서 강조
    page = make_page("bob-desk")
    release = run_again_route(page)
    with Chrome(tmp_path / "chrome-sh75", window="500,900") as c:
        open_page(c, page, "ko")
        wait_js(c, "document.querySelector('[data-run-again]') !== null")
        sel = f"document.querySelector('.rrow[data-job=\"{MINE}\"] [data-run-again]')"
        c.eval(f"{sel}.click()")
        wait_js(c, f"{sel}.disabled === true")
        c.eval(f"{sel}.click()")  # 꺼진 버튼을 다시 눌러도 요청은 하나다
        c.eval(f"{sel}.dispatchEvent(new MouseEvent('click', {{bubbles: true}}))")
        # 요청이 가짜 서버에 닿을 때까지 기다리고(마감 있음), 둘째가 따라오지 않는지 잠깐 본다
        wait_calls(page, f"/jobs/{MINE}/run-again", 1)
        time.sleep(0.4)
        assert len(page.calls("POST", f"/jobs/{MINE}/run-again")) == 1
        # 답이 오기 전에 새 잡이 큐에 서 있게 한다 — 답 뒤의 상태 갱신이 그것을 보여 준다
        page.route("GET", "/api/status", shifted_status(running=NEW))
        release.set()
        wait_js(
            c,
            "!document.querySelector('#toast').hidden && "
            f"document.querySelector('#toast').textContent.includes('#{NEW}')",
        )
        assert "다시 돌리는 중" in c.eval("document.querySelector('#toast').textContent")
        wait_js(c, f"document.querySelector('[data-job=\"{NEW}\"].hl') !== null")
        wait_js(c, f"{sel}.disabled === false")  # 답이 온 뒤에는 다시 누를 수 있다
        assert len(page.calls("POST", f"/jobs/{MINE}/run-again")) == 1
        sent = page.calls("POST", f"/jobs/{MINE}/run-again")[0]
        assert sent.body == {} and sent.headers.get("authorization") == "Bearer tok-test"


@needs_chrome
def test_sh75_a_401_opens_the_token_flow_and_adds_no_job(make_page, tmp_path):
    # SH75 — 서버가 401 을 주면 `tokenRejected` 절차(토큰 단추가 「거부됨」으로)가 돌고
    # 잡은 늘지 않는다
    page = make_page("bob-desk")
    release = run_again_route(page, status=401)
    with Chrome(tmp_path / "chrome-sh75-401", window="500,900") as c:
        open_page(c, page, "ko")
        wait_js(c, "document.querySelector('[data-run-again]') !== null")
        c.eval(f"document.querySelector('.rrow[data-job=\"{MINE}\"] [data-run-again]').click()")
        release.set()
        wait_js(c, "document.querySelector('#tok-btn').classList.contains('bad')")
        assert len(page.calls("POST", f"/jobs/{MINE}/run-again")) == 1
        assert c.eval("localStorage.getItem('rcm.token')") is None
        assert c.eval(f"document.querySelector('[data-job=\"{NEW}\"]')") is None
        assert row_of(c, MINE)["run"] is None  # 토큰이 거부됐으니 버튼도 사라진다


@needs_chrome
def test_sh75_source_gone_says_so_and_offers_the_command(make_page, tmp_path):
    # §4.9 — 409 source_gone: 문구와 복사 명령(`--no-reuse`)
    page = make_page("bob-desk")
    page.route(
        "POST",
        f"/jobs/{MINE}/run-again",
        {"error": "the files are gone", "code": "source_gone"},
        status=409,
    )
    with Chrome(tmp_path / "chrome-sh75-gone", window="500,900") as c:
        open_page(c, page, "ko")
        wait_js(c, "document.querySelector('[data-run-again]') !== null")
        c.eval(f"document.querySelector('.rrow[data-job=\"{MINE}\"] [data-run-again]').click()")
        wait_js(c, f"document.querySelector('[data-run-again-gone=\"{MINE}\"]') !== null")
        text = c.eval(f"document.querySelector('[data-run-again-gone=\"{MINE}\"]').textContent")
        assert "원본 파일이 서버에 더 없습니다 — 작업 폴더에서 다시 내 주세요" in text
        assert "rcm run gate -f scope=full --no-reuse" in text


def log_routes(page: FakeRcm) -> None:
    page.route(
        "GET",
        f"/jobs/{MINE}/log",
        {
            "error": f"no log — job #{MINE} reused job #{ORIGIN}'s result",
            "code": "log_reused",
            "reused_from": origin_args(),
        },
        status=404,
    )
    page.route(
        "GET",
        f"/jobs/{ORIGIN}/log",
        RawReply(
            body=b"original log line\n",
            headers={
                "Content-Type": "text/plain; charset=utf-8",
                "X-RCM-Next-Offset": "18",
                "X-RCM-More": "0",
            },
        ),
    )


@needs_chrome
@pytest.mark.parametrize(
    ("lang", "note", "open_", "who"),
    [
        (
            "ko",
            f"#{ORIGIN} 의 결과를 썼습니다",
            f"#{ORIGIN} 로그 열기",
            "그 작업을 낸 사람과 admin 만",
        ),
        (
            "en",
            f"reused job #{ORIGIN}'s result",
            f"Open job #{ORIGIN}'s log",
            "whoever submitted it",
        ),
    ],
)
def test_sh76_the_drawer_says_whose_result_it_used_and_opens_the_original_log(
    make_page, tmp_path, lang, note, open_, who
):
    # SH76 — `#/jobs/B/log` 가 「no log」 대신 #A 의 결과를 썼다는 줄과 「#A 로그 열기」를
    # 보이고, 누르면 #A 의 로그가 열린다
    page = make_page("bob-desk")
    log_routes(page)
    with Chrome(tmp_path / f"chrome-sh76-{lang}", window="500,900") as c:
        open_page(c, page, lang, hash_=f"#/jobs/{MINE}/log")
        wait_js(c, "document.querySelector('[data-reused-note]') !== null")
        text = c.eval("document.querySelector('[data-reused-note]').textContent")
        assert note in text and open_ in text and who in text, text
        assert (
            "load" not in c.eval("document.querySelector('[data-drawer-sub]').textContent").lower()
        )
        assert c.eval("document.querySelector('[data-reused-note] [data-run-again]') !== null")
        c.eval(f"document.querySelector('[data-reused-note] [data-log=\"{ORIGIN}\"]').click()")
        wait_js(c, f"location.hash === '#/jobs/{ORIGIN}/log'")
        wait_js(
            c,
            "document.querySelector('[data-drawer-log]').textContent.includes('original log line')",
        )
        assert c.eval("document.querySelector('[data-reused-note]')") is None
        assert no_sideways_scroll(c)


# ── 2라운드 검증의 지적(review-1.md) ─────────────────────────────────────────────


def press(c: Chrome) -> str:
    """행의 「다시 돌리기」 버튼을 누르고 그 버튼을 다시 찾는 식을 돌려준다."""
    sel = f"document.querySelector('.rrow[data-job=\"{MINE}\"] [data-run-again]')"
    wait_js(c, f"{sel} !== null")
    c.eval(f"{sel}.click()")
    return sel


@needs_chrome
def test_f3_a_late_401_for_the_old_token_does_not_delete_the_new_token(make_page, tmp_path):
    # MED 3 — 누른 뒤 토큰을 바꿨는데 옛 토큰의 늦은 401 이 새 토큰을 지우면 안 된다
    page = make_page("bob-desk")
    release = run_again_route(page, status=401)
    with Chrome(tmp_path / "chrome-f3", window="500,900") as c:
        open_page(c, page, "ko")
        sel = press(c)
        wait_js(c, f"{sel}.disabled === true")
        c.eval("document.querySelector('#tok-btn').click()")
        c.eval("document.querySelector('#tok-input').value = 'tok-new'")
        c.eval("document.querySelector('#tok-dialog form').requestSubmit()")
        wait_js(c, "localStorage.getItem('rcm.token') === 'tok-new'")
        release.set()
        wait_js(c, f"{sel}.disabled === false")  # 늦은 답을 처리했다
        assert c.eval("localStorage.getItem('rcm.token')") == "tok-new"
        assert c.eval("document.querySelector('#tok-btn').classList.contains('bad')") is False


@needs_chrome
def test_f4_a_403_that_is_not_about_the_token_keeps_the_token_and_shows_the_reason(
    make_page, tmp_path
):
    # MED 4 — 토큰 거절은 401 만이다. 403 은 서버의 까닭을 그대로 보이고 토큰은 그대로 둔다
    page = make_page("bob-desk")
    why = "priority above the preset default needs an admin token"
    page.route("POST", f"/jobs/{MINE}/run-again", {"error": why}, status=403)
    with Chrome(tmp_path / "chrome-f4", window="500,900") as c:
        open_page(c, page, "en")
        sel = press(c)
        wait_js(
            c,
            f"!document.querySelector('#toast').hidden && "
            f"document.querySelector('#toast').textContent.includes({json.dumps(why)})",
        )
        assert c.eval("localStorage.getItem('rcm.token')") == "tok-test"
        assert c.eval("document.querySelector('#tok-btn').classList.contains('bad')") is False
        wait_js(c, f"{sel}.disabled === false")


@needs_chrome
@pytest.mark.parametrize("width", [320, 390])
def test_f6_the_run_again_button_is_at_least_44px_high_on_a_phone(make_page, tmp_path, width):
    # 휴대폰 너비에서 눌리는 자리의 높이가 44px 이상이다(행의 버튼과 서랍의 버튼)
    page = make_page("bob-desk")
    log_routes(page)
    with Chrome(tmp_path / f"chrome-f6-{width}", window="500,900") as c:
        open_page(c, page, "ko", width=width)
        row = f"document.querySelector('.rrow[data-job=\"{MINE}\"] [data-run-again]')"
        wait_js(c, f"{row} !== null")
        height = c.eval(
            f"document.querySelector('.rrow[data-job=\"{MINE}\"] [data-run-again]')"
            ".getBoundingClientRect().height"
        )
        assert height >= 44, height
        assert no_sideways_scroll(c)
    with Chrome(tmp_path / f"chrome-f6-drawer-{width}", window="500,900") as c:
        open_page(c, page, "ko", width=width, hash_=f"#/jobs/{MINE}/log")
        wait_js(c, "document.querySelector('[data-reused-note] [data-run-again]') !== null")
        for sel in ("[data-run-again]", "[data-log]"):
            height = c.eval(
                f"document.querySelector('[data-reused-note] {sel}').getBoundingClientRect().height"
            )
            assert height >= 44, (sel, height)


@needs_chrome
def test_f9_the_original_log_that_is_gone_says_so_and_does_not_look_like_a_load_error(
    make_page, tmp_path
):
    # LOW 9 — 지워진 원본의 로그를 열면 「없다」고 말한다(영원히 「불러오지 못했습니다」가 아니다)
    page = make_page("bob-desk")
    page.route(
        "GET",
        f"/jobs/{MINE}/log",
        {"error": "log_reused", "code": "log_reused", "reused_from": origin_args()},
        status=404,
    )
    with Chrome(tmp_path / "chrome-f9", window="500,900") as c:
        open_page(c, page, "ko", hash_=f"#/jobs/{MINE}/log")
        wait_js(c, "document.querySelector('[data-reused-note]') !== null")
        c.eval(f"document.querySelector('[data-reused-note] [data-log=\"{ORIGIN}\"]').click()")
        sub_text = "document.querySelector('[data-drawer-sub]').textContent"
        wait_js(c, f"/로그가 없습니다/.test({sub_text})")
        sub = c.eval("document.querySelector('[data-drawer-sub]').textContent")
        assert "불러오지 못했습니다" not in sub, sub
        assert len(page.calls("GET", f"/jobs/{ORIGIN}/log")) == 1


@needs_chrome
def test_f9_a_log_that_failed_to_load_still_retries_and_says_so(make_page, tmp_path):
    # 404 가 아닌 오류(여기서는 500)는 오늘처럼 「불러오지 못했습니다」이고 다시 시도한다
    page = make_page("bob-desk")
    page.route("GET", f"/jobs/{ORIGIN}/log", {"error": "boom"}, status=500)
    with Chrome(tmp_path / "chrome-f9-500", window="500,900") as c:
        open_page(c, page, "ko", hash_=f"#/jobs/{ORIGIN}/log")
        sub_text = "document.querySelector('[data-drawer-sub]').textContent"
        wait_js(c, f"/불러오지 못했습니다/.test({sub_text})")
