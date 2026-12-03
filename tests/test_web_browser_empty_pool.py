"""작업 없는 풀의 한 줄(M5z PR2)을 진짜 Chrome(CDP)으로 본다 — 명세 docs/m5z-workplan.md §4.9.

`emptyPoolsHtml` 이 만드는 글은 tests/web/empty_pool.test.js 와 tests/test_empty_pool_m5z.py 가
잠근다. 여기서는 `renderQueue` 가 그 줄을 큐 영역의 어디에 놓는지, 「다른 그룹에서 작업이
기다립니다」를 언제 쓰는지, 폰 폭에서 옆으로 새지 않는지를 본다. Chrome 이 없으면 skip,
`RCM_CHROME` 이 있으면 실패다(`test_web_browser.pytestmark`).
"""

from __future__ import annotations

import json
from datetime import UTC, datetime
from typing import Any

import pytest

from remote_ci_monitor.config import parse_preset
from test_empty_pool_m5z import LINUX_PRESETS, register, status_doc
from test_server import PRESETS, Server, sh
from test_web_browser import Chrome, _submit_tree, pytestmark  # noqa: F401  (Chrome 이 없으면 skip)

OTHER_POOLS = "다른 그룹에서 작업이 기다립니다"
EMPTY_HERE = "큐가 비었습니다 — rcm run <preset> 하면 바로 시작합니다."
#: 큐 영역이 그려졌나 — 첫 상태 응답 전에는 비어 있다
DRAWN = "document.querySelector('[data-queue-body] > *') !== null"

#: 큐 영역의 보이는 글, 자식의 차례, 빈 풀 줄들, 페이지 폭
QUEUE_JS = """
(() => {
  const body = document.querySelector('[data-queue-body]');
  const squeeze = (s) => s.replace(/\\s+/g, ' ').trim();
  return {
    text: squeeze(body.innerText),
    order: [...body.children].map((e) => e.className),
    lines: [...body.querySelectorAll('[data-empty-pool]')].map((e) => {
      const r = e.getBoundingClientRect();
      return { pool: e.dataset.emptyPool, text: squeeze(e.innerText), height: r.height,
        left: r.left, right: r.right, scroll: e.scrollWidth, client: e.clientWidth };
    }),
    band: [...body.querySelectorAll('.banner.bad[data-error="queue"]')].map((e) => e.innerText),
    page: document.documentElement.scrollWidth,
    width: window.innerWidth,
  };
})()
"""


def queue_area(
    c: Chrome, srv: Server, *, lang: str = "ko", ready: str = DRAWN, query: str = ""
) -> dict[str, Any]:
    c.open(f"http://127.0.0.1:{srv.port}/?poll=1&lang={lang}{query}", ready_js=ready)
    got = c.eval(QUEUE_JS)
    assert c.page_errors() == []
    return got


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    try:
        s.cfg.presets = tuple(parse_preset(p) for p in LINUX_PRESETS)
        yield s
    finally:
        s.close()


def test_dv62_a_server_with_one_pool_draws_the_empty_queue_as_before(srv, tmp_path):
    srv.cfg.presets = tuple(parse_preset(p) for p in PRESETS)
    names = " · ".join(p["name"] for p in PRESETS)
    today = f"{EMPTY_HERE} 작업 유형: {names}"
    with Chrome(tmp_path / "chrome", window="1240,900") as c:
        assert queue_area(c, srv)["text"] == today
        # 기본 풀에 붙은 원격 워커도 풀을 늘리지 않는다 — 여전히 풀 하나다
        register(srv, "build-01", pool="default")
        assert [p["name"] for p in status_doc(srv)["pools"]] == ["default"]
        got = queue_area(c, srv)
    assert got["text"] == today
    assert got["order"] == ["empty"]


def test_dv64_empty_pools_do_not_say_that_jobs_wait_in_another_one(srv, tmp_path):
    register(srv, "build-01")
    doc = status_doc(srv)
    assert [(p["name"], p["queue"]) for p in doc["pools"]] == [("default", []), ("linux", [])]
    with Chrome(tmp_path / "chrome", window="1240,900") as c:
        got = queue_area(c, srv)
        assert OTHER_POOLS not in got["text"]
        assert [(x["pool"], x["text"]) for x in got["lines"]] == [
            ("linux", "linux · build-01 대기 · 작업 없음")
        ]
        assert got["lines"][0]["height"] > 0
        # 기본 풀의 빈 큐 문구는 그대로이고 줄은 그 아래다
        assert got["text"].startswith(EMPTY_HERE)
        assert got["order"] == ["empty", "pool-empty"]


def test_the_line_sits_under_the_pools_with_jobs_and_above_the_schedule(srv, tmp_path):
    """줄의 자리(§4.9): 작업이 있는 풀들의 표 아래, 예약 절 위. 기본 풀에 작업이 있을 때도 같다.
    다른 풀에 작업이 정말 있으면 「다른 그룹에서 작업이 기다립니다」는 그대로 나온다."""
    srv.cfg.presets = (*srv.cfg.presets, parse_preset(sh("tiny", "echo gpu", pool="gpu")))
    register(srv, "build-01")
    _submit_tree(srv, "alice", "cd" * 32, preset="tiny")
    _submit_tree(srv, "alice", "ef" * 32, start_in_seconds=3600)
    with Chrome(tmp_path / "chrome", window="1240,900") as c:
        got = queue_area(c, srv)
        assert OTHER_POOLS in got["text"]
        assert got["order"] == ["empty", "pool-h", "qwrap", "pool-empty", "sched"]
        assert [x["pool"] for x in got["lines"]] == ["linux"]
        _submit_tree(srv, "bob", "ab" * 32)  # 이제 기본 풀에도 작업이 있다
        got = queue_area(c, srv)
        assert OTHER_POOLS not in got["text"]
        assert got["order"] == ["qwrap", "pool-h", "qwrap", "pool-empty", "sched"]


def test_a_pool_with_only_a_scheduled_job_has_its_line_and_the_schedule_is_below(srv, tmp_path):
    """예약된 작업은 `queue` 가 아니라 `scheduled` 에 있다. 그래서 줄이 나오고(§4.9 는 `queue` 만
    본다) 그 작업은 바로 아래 예약 절에 보인다."""
    register(srv, "build-01")
    job = _submit_tree(srv, "alice", "cd" * 32, preset="lin", start_in_seconds=3600)
    (linux,) = [p for p in status_doc(srv)["pools"] if p["name"] == "linux"]
    assert linux["queue"] == [] and [j["id"] for j in linux["scheduled"]] == [job]
    with Chrome(tmp_path / "chrome", window="1240,900") as c:
        got = queue_area(c, srv)
        assert [(x["pool"], x["text"]) for x in got["lines"]] == [
            ("linux", "linux · build-01 대기 · 작업 없음")
        ]
        assert got["order"] == ["empty", "pool-empty", "sched"]
        rows = "[...document.querySelectorAll('[data-queue-body] > .sched [data-scheduled]')]"
        assert c.eval(f"{rows}.map((e) => e.dataset.scheduled)") == [str(job)]


def test_a_worker_that_just_took_a_job_is_not_beside_no_jobs(srv, tmp_path, monkeypatch):
    """`/api/status` 의 큐는 최대 0.2초 전의 것이고 워커의 상태는 지금 것이다. 그 사이에 워커가
    작업을 집으면 큐는 비어 있고 워커에는 번호가 있다. 줄은 보이되 「작업 없음」은 쓰지 않는다."""
    register(srv, "build-01")
    before = srv.app._snapshot()
    job = _submit_tree(srv, "alice", "cd" * 32, preset="lin")
    claimed = srv.store.claim(1, datetime.now(UTC), pool="linux", worker_name="build-01")
    assert claimed is not None and claimed.id == job
    monkeypatch.setattr(srv.app, "_snapshot", lambda: before)
    doc = status_doc(srv)
    assert [p["queue"] for p in doc["pools"] if p["name"] == "linux"] == [[]]
    assert [w["job_id"] for w in doc["server"]["workers"] if w["worker"] == "build-01"] == [job]
    with Chrome(tmp_path / "chrome", window="1240,900") as c:
        got = queue_area(c, srv)
    assert [(x["pool"], x["text"]) for x in got["lines"]] == [
        ("linux", f"linux · build-01 진행 중 #{job}")
    ]
    assert got["lines"][0]["height"] > 0


def test_dv65_a_pool_whose_queue_was_not_read_is_a_red_band_not_no_jobs(srv, tmp_path, monkeypatch):
    register(srv, "build-01")
    real = srv.app.status

    def unread(*args: Any, **kwargs: Any) -> dict[str, Any]:
        doc = real(*args, **kwargs)
        (linux,) = [p for p in doc["pools"] if p["name"] == "linux"]
        linux.update(queue=None, queue_error="database locked")
        return doc

    monkeypatch.setattr(srv.app, "status", unread)
    with Chrome(tmp_path / "chrome", window="1240,900") as c:
        got = queue_area(c, srv)
    assert len(got["band"]) == 1 and "database locked" in got["band"][0], got
    assert got["lines"] == [] and "작업 없음" not in got["text"]
    # 못 읽은 풀에 작업이 있는지는 모른다 — 기다린다고 말하지 않는다(§4.9)
    assert OTHER_POOLS not in got["text"]
    assert got["text"].startswith(EMPTY_HERE)


def test_dv66_a_long_pool_and_worker_name_stay_inside_390px_in_both_languages(srv, tmp_path):
    srv.cfg.presets = tuple(parse_preset(p) for p in PRESETS)  # linux 풀로 갈 프리셋이 없다
    pool = "p" * 64  # 이름의 상한(`config._NAME_RE`) — 끊어 쓸 자리가 없는 가장 긴 글이다
    workers = ["w" * 63 + n for n in "123"]
    for name in workers:
        register(srv, name, pool=pool)
    texts = {}
    with Chrome(tmp_path / "chrome", window="900,844") as c:
        c.viewport(390, 844, mobile=True)
        for lang in ("ko", "en"):
            got = queue_area(c, srv, lang=lang)
            assert got["width"] == 390, got
            assert got["page"] <= 390, (lang, got)
            assert len(got["lines"]) == 1, (lang, got)
            line = got["lines"][0]
            assert 0 <= line["left"] < line["right"] <= 390, (lang, line)
            assert line["scroll"] <= line["client"], (lang, line)
            texts[lang] = line["text"]
    for name in (pool, *workers):  # 줄바꿈은 해도 이름을 자르지 않는다
        assert name in texts["ko"] and name in texts["en"], json.dumps(texts, ensure_ascii=False)
    assert texts["ko"].endswith("작업 없음 · 이 풀로 갈 프리셋이 없습니다")
    assert texts["en"].endswith("no jobs · no preset goes to this pool")
