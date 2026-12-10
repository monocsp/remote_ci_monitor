# ruff: noqa: E501 — 독스트링의 한국어 줄이 두 칸 폭이라 길다
"""M13 PR8 — 짝지은 Rust 서브가 화면에서 제약 없이 보인다: 진짜 Chrome(CDP, 폭 390 px)으로 본다.

서버가 구현(Python · Rust)을 가르지 않는다(F26): 짝지은 토큰이면 같은 줄이다. 그래서 두 시험은 M9 PR5 ·
M10 PR3 의 가짜 층(`test_web_browser_handover` 의 `/api/devices*` · `/api/handover/targets`,
`test_web_browser_leave_m10` 의 `LEAVE_JS`)을 그대로 쓰고, 줄의 글에 「Rust」 가 끼지 않는 것까지 본다.
워커 프로세스가 종료 0 으로 끝나는 쪽은 실기 대본(`scripts/acceptance/m13_live.sh`)이 본다.

진짜 홈 · 8787 에 닿지 않는다(가짜 `fetch` 와 시험 서버 하나). 시간은 기다리지 않는다. Chrome 이 없으면
skip, `RCM_CHROME` 이 있으면 실패다.
"""

from __future__ import annotations

import pytest

from test_server import Server
from test_web_browser import Chrome
from test_web_browser_computer import HostChrome
from test_web_browser_devices import _worker as device_row
from test_web_browser_handover import TARGETS, TO_BUTTONS, _open_nearby
from test_web_browser_leave_m10 import (
    BUILD,
    GO,
    STATUS,
    TOKEN_FALSE,
    ask,
    posts,
    queue_page,
)
from test_web_browser_nearby import _js_wait, _q, needs_chrome

PHONE = 390


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    try:
        yield s
    finally:
        s.close()


@needs_chrome
@pytest.mark.parametrize("lang", ["ko", "en"])
def test_rp160_a_paired_sub_is_disconnected_from_its_own_login_link(tmp_path, srv, lang):
    """# RP160: 서브 컴퓨터의 로그인 링크로 연 화면에서 「이 컴퓨터 끊기」 로 끊는다 — 한 번의 요청이
    가고, 끝낸 안내에 「Rust」 가 없고, 그 기기가 목록에서 사라진 뒤 화면이 깨지지 않는다."""
    with HostChrome(tmp_path / f"chrome-rp160-{lang}", window="500,900") as c:
        c.viewport(PHONE, 800, mobile=True)
        queue_page(c, srv, here=TOKEN_FALSE, lang=lang, fake={"after": "gone"})
        ask(c)
        c.eval(f"{GO}.click()")
        done = "/메인에서 끊었습니다/" if lang == "ko" else "/disconnected/i"
        _js_wait(c, f"{done}.test({STATUS})")
        said = c.eval(STATUS)
        assert "Rust" not in said, said
        sent = posts(c)
        assert len(sent) == 1 and sent[0]["name"] == BUILD, sent
        assert c.eval("document.documentElement.scrollWidth - window.innerWidth") <= 0
        assert c.page_errors() == []


@needs_chrome
@pytest.mark.parametrize("lang", ["ko", "en"])
def test_rp161_the_admin_sees_the_switch_to_main_button_on_a_paired_sub(tmp_path, srv, lang):
    """# RP161: 관리자가 기기 탭을 연다. 짝지은 서브 줄에 「메인으로 바꾸기」 단추가 있고 짝짓지 않은
    줄에는 없다. 어느 줄의 글에도 「Rust」 가 없다."""
    devices = [device_row("build-01"), device_row("build-02")]
    with Chrome(tmp_path / f"chrome-rp161-{lang}", window="500,900") as c:
        c.viewport(PHONE, 800, mobile=True)
        _open_nearby(c, srv, {"devices": devices, "targets": TARGETS[:2]}, lang=lang)
        _js_wait(c, f"{TO_BUTTONS} === 1")
        assert (
            c.eval(_q("#nearby [data-handover-to]", ".getAttribute('data-handover-to')"))
            == "build-01"
        )
        rows = c.eval("document.getElementById('nearby').innerText")
        assert "Rust" not in rows and "rust" not in rows.lower().replace("trust", ""), rows
        label = "메인으로 바꾸기" if lang == "ko" else "main"
        assert label in c.eval(_q("#nearby [data-handover-to]", ".innerText")), lang
        assert c.eval("document.documentElement.scrollWidth - window.innerWidth") <= 0
        assert c.page_errors() == []
