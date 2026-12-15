"""M8 PR3 — 「이 컴퓨터에서 웹 열기」 링크를 진짜 페이지에 넣어 본다(docs/m8-workplan.md §4.16 ·
IN128 · IN156 · IN157, 약속 M ⑦).

서버는 in-process 진짜 서버이고 링크는 `install.make_link` 가 워커 설정으로 찍은 문자열 **그대로**다
(다시 싸거나 풀지 않는다). 페이지는 M12 의 `adoptHashToken` · `applyLoginTicket` 위에 M8 의
교환 본체(`makeLoginExchange`)가 올라간 진짜 코드다. Chrome 이 없으면 skip 이다.
"""

from __future__ import annotations

import json
import re
import time
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import install
from test_server import Server
from test_web_browser import Chrome, pytestmark  # noqa: F401

READY = "!!document.querySelector('#tok-btn') && !!document.querySelector('[data-queue-header]')"
WORKER = "build-02"


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    s.worker_secret = s.store.add_token(WORKER, admin=False, now=datetime.now(UTC), kind="worker")
    try:
        yield s
    finally:
        s.close()


def link_for(srv: Server, tmp_path: Path) -> str:
    """워커 설정으로 `rcm web` 이 찍는 링크 — 진짜 서버에 표를 청한다."""
    config = tmp_path / "worker.toml"
    config.write_text(
        f'server = "http://127.0.0.1:{srv.port}"\ntoken = "{srv.worker_secret}"\n'
        'pool = "default"\nlanes = 1\n'
    )
    config.chmod(0o600)
    return install.make_link(config, environ={})


def wait(c: Chrome, expr: str, *, timeout: float = 15.0) -> None:
    deadline = time.monotonic() + timeout
    last = None
    while time.monotonic() < deadline:
        last = c.eval(expr)
        if last:
            return
        time.sleep(0.05)
    raise AssertionError(f"not true within {timeout}s: {expr} → {last!r}")


def whoami(c: Chrome, token: str) -> dict[str, Any]:
    r = c.call(
        "Runtime.evaluate",
        {
            "expression": "fetch('/api/whoami', {headers: {Authorization: 'Bearer ' + "
            f"{json.dumps(token)}}}}}).then(r => r.json())",
            "awaitPromise": True,
            "returnByValue": True,
        },
    )
    return r["result"]["value"]


def state(c: Chrome) -> dict[str, Any]:
    return c.eval(
        "({href: location.href, hash: location.hash, token: localStorage.getItem('rcm.token'),"
        " via: localStorage.getItem('rcm.token_via'),"
        " status: (document.querySelector('[data-tok-status]') || {}).textContent || '',"
        " logins: performance.getEntriesByType('resource')"
        ".filter(e => e.name.includes('/api/login')).length,"
        " btn: document.querySelector('#tok-btn').textContent})"
    )


def test_in128_the_link_rcm_web_printed_signs_this_browser_in(tmp_path, srv):
    # IN128 첫째 — 저장된 토큰이 없는 브라우저
    link = link_for(srv, tmp_path)
    ticket = link.split("#/token/", 1)[1]
    assert ticket.startswith("lt-")
    with Chrome(tmp_path / "chrome-a", window="1240,1000") as c:
        c.open(link, ready_js=READY)
        wait(c, "!!localStorage.getItem('rcm.token')")
        got = state(c)
        assert "lt-" not in got["href"] and got["hash"] == "#/", got
        assert got["token"] != ticket and got["via"] == "link", got
        assert whoami(c, got["token"])["name"] == f"{WORKER}-web"
        wait(c, f"document.querySelector('#tok-btn').textContent.includes('{WORKER}-web')")
        assert c.page_errors() == []


def test_in128_the_same_link_a_second_time_opens_the_token_box_with_the_login_used_text(
    tmp_path, srv
):
    # IN128 둘째
    link = link_for(srv, tmp_path)
    with Chrome(tmp_path / "chrome-b1", window="1240,1000") as first:
        first.open(link, ready_js=READY)
        wait(first, f"document.querySelector('#tok-btn').textContent.includes('{WORKER}-web')")
    with Chrome(tmp_path / "chrome-b", window="1240,1000") as c:  # 저장된 것이 없는 다른 브라우저
        c.open(link, ready_js=READY)
        wait(c, "document.querySelector('#tok-dialog').open")
        got = state(c)
        assert got["token"] is None, got
        assert "rcm web" in got["status"], got
        assert "lt-" not in got["href"]


def test_in128_a_forty_three_character_token_in_the_fragment_is_never_exchanged(tmp_path, srv):
    # IN128 셋째 — 토큰 모양의 값은 `/api/login` 으로 가지 않는다
    token = "T" * 43
    with Chrome(tmp_path / "chrome-c", window="1240,1000") as c:
        c.open(f"http://127.0.0.1:{srv.port}/#/token/{token}", ready_js=READY)
        c.frames(3)
        got = state(c)
        assert got["logins"] == 0, got
        assert got["token"] is None, got


def test_in157_a_link_arriving_in_an_open_page_is_exchanged_without_a_reload(tmp_path, srv):
    # IN157
    link = link_for(srv, tmp_path)
    ticket = link.split("#/token/", 1)[1]
    with Chrome(tmp_path / "chrome-d", window="1240,1000") as c:
        c.open(f"http://127.0.0.1:{srv.port}/", ready_js=READY)
        c.eval("window.__marker = 'same-page'")
        c.eval(f"location.hash = '#/token/{ticket}'")
        wait(c, "!!localStorage.getItem('rcm.token')")
        got = state(c)
        assert c.eval("window.__marker") == "same-page"
        assert "lt-" not in got["href"] and got["token"] != ticket, got


TOAST_WATCH = """
window.__toasts = [];
const t = document.querySelector('#toast');
new MutationObserver(() => { if (t.textContent) window.__toasts.push(t.textContent); })
  .observe(t, {childList: true, characterData: true, subtree: true});
"""


def test_in156_a_good_link_over_a_stored_token_switches_once_and_says_so_once(tmp_path, srv):
    # IN156 (a) — 알림은 M12 의 것이고 정확히 한 번이다
    link = link_for(srv, tmp_path)
    ticket = link.split("#/token/", 1)[1]
    with Chrome(tmp_path / "chrome-e", window="1240,1000") as c:
        base = f"http://127.0.0.1:{srv.port}/"
        c.open(base, ready_js=READY)
        c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['alice'])})")
        c.open(base + "?again=1", ready_js=READY)
        wait(c, "document.querySelector('#tok-btn').textContent.includes('alice-laptop')")
        c.eval(TOAST_WATCH)
        c.eval(f"location.hash = '#/token/{ticket}'")
        wait(c, f"localStorage.getItem('rcm.token') !== {json.dumps(srv.tokens['alice'])}")
        wait(c, "window.__toasts.length >= 1")
        c.frames(3)
        toasts = c.eval("window.__toasts")
        assert len(toasts) == 1, toasts
        assert "alice-laptop" in toasts[0] and f"{WORKER}-web" in toasts[0], toasts


def test_in156_a_used_link_over_a_stored_token_keeps_it_and_says_login_used(tmp_path, srv):
    # IN156 (b)
    link = link_for(srv, tmp_path)
    ticket = link.split("#/token/", 1)[1]
    with Chrome(tmp_path / "chrome-f", window="1240,1000") as c:
        base = f"http://127.0.0.1:{srv.port}/"
        c.open(f"{base}#/token/{ticket}", ready_js=READY)
        wait(c, f"document.querySelector('#tok-btn').textContent.includes('{WORKER}-web')")
        c.eval(f"localStorage.setItem('rcm.token', {json.dumps(srv.tokens['alice'])})")
        c.open(base + "?again=1", ready_js=READY)
        wait(c, "document.querySelector('#tok-btn').textContent.includes('alice-laptop')")
        c.eval(f"location.hash = '#/token/{ticket}'")
        wait(c, "document.querySelector('#tok-dialog').open")
        assert state(c)["token"] == srv.tokens["alice"]
        assert re.search(r"rcm web", state(c)["status"])


def test_in156_a_good_link_over_a_revoked_stored_token_replaces_it_without_a_toast(tmp_path, srv):
    # IN156 (c)
    link = link_for(srv, tmp_path)
    ticket = link.split("#/token/", 1)[1]
    with Chrome(tmp_path / "chrome-g", window="1240,1000") as c:
        base = f"http://127.0.0.1:{srv.port}/"
        c.open(base, ready_js=READY)
        c.eval("localStorage.setItem('rcm.token', 'R'.repeat(43))")
        c.open(base + "?again=1", ready_js=READY)
        wait(c, "document.querySelector('#tok-btn').classList.contains('bad')")
        c.eval(TOAST_WATCH)
        c.eval(f"location.hash = '#/token/{ticket}'")
        wait(c, "localStorage.getItem('rcm.token') !== 'R'.repeat(43)")
        c.frames(5)
        assert c.eval("window.__toasts") == []
