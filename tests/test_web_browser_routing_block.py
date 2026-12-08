# ruff: noqa: E501 — 페이지 안에서 도는 JS 조각이 문자열로 길게 들어 있다(한 줄이 한 식이다)
"""M7 PR7 — 머신 절의 「어디로 보내나」 블록에 저장소 스위치가 붙는다(docs/m7-workplan.md §4.5 · §4.9).

PK120(관리자가 스위치를 누른다 · 관리자가 아니면 스위치가 없다)과 PK123 · PK134 의 블록 글 세 꼴(꺼짐 ·
증명 없음 / 꺼짐 · 증명 있음 / 켜짐)을 진짜 Chrome(CDP)으로 본다. 서버는 `fake_rcm_http.FakeRcm` 이
패키지의 web/ 파일과 손으로 쓴 `/api/status` · `/api/machines` · `/api/routing` 을 내준다. 스위치를 누르면
가짜 서버의 `POST /api/repos/app/share` 가 값을 뒤집고 이어지는 `/api/routing` 이 그 값을 낸다. 시계는
쓰지 않는다 — 조건이 참이 될 때까지 짧게 훑어 본다. Chrome 이 없으면 skip, `RCM_CHROME` 이 있으면 실패다.

이 시험 파일의 이름은 `tests/test_conftest_hygiene.py` 의 Chrome 파일 목록에 있다.
"""

from __future__ import annotations

import json
from collections.abc import Callable, Iterator
from pathlib import Path
from typing import Any

import pytest

from fake_rcm_http import FakeRcm
from test_web_browser import Chrome, pytestmark  # noqa: F401  (Chrome 이 없으면 skip)
from test_web_browser_computer import multi_doc, text, wait
from test_web_browser_routing import OPEN_JS, PHONE_MAX, ROUTING_DOC, machine, no_overflow, url

ROOT = Path(__file__).resolve().parent.parent
WEB = ROOT / "src" / "remote_ci_monitor" / "web"
WIDTHS = [(1240, "en"), (390, "ko"), (390, "en")]

OK = {"state": "eligible", "code": "ok", "detail": {}}
NEEDED = {
    "state": "unknown",
    "code": "trial_needed",
    "detail": {"equal": 0, "need": 10, "last": None},
}

#: (켜짐 여부 · 증명된 컴퓨터 · 시운전 중인 컴퓨터) → 블록의 저장소 줄
LINES = {
    "off-none": {
        "ko": "app — 다른 컴퓨터에 보내지 않음. 켜면 노는 컴퓨터에서 시운전을 시작합니다",
        "en": "app — not sent to other machines. Turn on to start trial runs on idle machines",
    },
    "off-proven": {
        "ko": "app — 저장소 코드는 보내지 않음 · 세션이 보낸 작업 트리만 증명된 컴퓨터 2대로",
        "en": "app — repository code stays here · session trees go to 2 proven machines",
    },
    "on": {
        "ko": "app — 다른 컴퓨터에도 보냄 · 증명된 컴퓨터 2대 · 시운전 중 1대",
        "en": "app — sent to other machines · 2 proven · 1 on trial",
    },
}
SCENES = {
    "off-none": (False, [NEEDED, NEEDED, NEEDED]),
    "off-proven": (False, [OK, OK, NEEDED]),
    "on": (True, [OK, OK, NEEDED]),
}


def routing_doc(share: bool) -> dict[str, Any]:
    return {
        **ROUTING_DOC,
        "repos": [
            {"name": "app", "share": share, "auto": ["auto"]},
            {"name": "other", "share": False, "auto": []},
        ],
    }


def build(shared: bool, verdicts: list[dict[str, Any]]) -> tuple[FakeRcm, dict[str, bool]]:
    """가짜 서버 — 저장소 `app` 의 자동 프리셋 `auto`(제 풀 `default`)와 컴퓨터 셋(풀 `linux`)."""
    doc = multi_doc(remote=False)
    doc["server"]["generation"] = "1:1"
    doc["presets"] = [
        {"name": "auto", "repo": "app", "placement": "any-capable", "pool": "default"},
        {"name": "pinned", "repo": "other", "placement": "pool", "pool": "mac2"},
    ]
    machines = [machine("@local", "local", {"auto": OK})]
    for i, verdict in enumerate(verdicts):
        m = machine(f"linux-0{i + 1}", "remote", {"auto": verdict})
        m["pool"] = "linux"
        machines.append(m)
    doc["server"]["machines"] = [
        {
            "id": m["id"],
            "display_name": m["display_name"],
            "kind": m["kind"],
            "pool": m["pool"],
            "host_label": m["host_label"],
            "alive": True,
            "fingerprint_hash": "1111aaaa2222bbbb",
            "fingerprint_changed_at": None,
            "eligible_count": 1,
            "preset_count": len(m["presets"]),
            "problems": [],
        }
        for m in machines
    ]
    flag = {"on": shared}
    srv = FakeRcm(static_dir=WEB)
    srv.route("GET", "/api/status", doc)
    srv.route("GET", "/api/machines", {"generation": "1:1", "machines": machines})
    srv.route("GET", "/api/routing", lambda _b: routing_doc(flag["on"]))

    def flip(body: Any) -> dict[str, Any]:
        flag["on"] = bool(body["on"])
        return {"repo": "app", "share": flag["on"]}

    srv.route("POST", "/api/repos/app/share", flip)
    return srv, flag


@pytest.fixture
def make_page() -> Iterator[Callable[..., FakeRcm]]:
    servers: list[FakeRcm] = []

    def make(scene: str, *, admin: bool = True) -> FakeRcm:
        shared, verdicts = SCENES[scene]
        srv, _flag = build(shared, verdicts)
        servers.append(srv)
        who = {"name": "macmini-admin", "admin": True} if admin else {"name": "bob", "admin": False}
        srv.route("GET", "/api/whoami", who)
        return srv

    yield make
    for srv in servers:
        srv.close()


def open_page(
    c: Chrome, srv: FakeRcm, lang: str, *, width: int = 1240, token: str | None = "tok"
) -> None:
    c.viewport(width, 900, mobile=width <= PHONE_MAX)
    if token is not None:
        c.call(
            "Page.addScriptToEvaluateOnNewDocument",
            {"source": f"localStorage.setItem('rcm.token', {json.dumps(token)});"},
        )
    ready = (
        "document.querySelectorAll('#machines tr[data-machine]').length === 4 && "
        "document.querySelector('#machines [data-repo-share=\"app\"]') !== null && "
        f"document.documentElement.lang === {json.dumps(lang)}"
    )
    c.open(url(srv, lang), ready_js=ready)
    assert c.eval(OPEN_JS) is True
    c.frames(2)


LINE_JS = "[...document.querySelectorAll('#machines [data-repo-share=\"app\"] .routing-text')].map((e) => e.textContent.replace(/\\s+/g, ' ').trim())[0]"


@pytest.mark.parametrize("scene", sorted(SCENES))
@pytest.mark.parametrize(("width", "lang"), WIDTHS)
def test_pk123_pk134_the_repo_line_says_in_three_forms_where_its_code_goes(
    make_page, tmp_path, scene, width, lang
):
    srv = make_page(scene)
    with Chrome(tmp_path / f"chrome-pk123-{scene}-{width}-{lang}", window="1280,900") as c:
        open_page(c, srv, lang, width=width)
        got = c.eval(LINE_JS)
        assert got == LINES[scene][lang], got
        assert c.eval("document.querySelectorAll('#machines [data-repo-share]').length") == 2
        # `other` 는 증명된 컴퓨터도 자동 프리셋도 없다
        other = text(c, '#machines [data-repo-share="other"]')
        assert other.startswith("other"), other
        body = c.eval("document.querySelector('#machines [data-routing-block]').innerText")
        assert "undefined" not in body and "NaN" not in body and "null" not in body
        no_overflow(c, width, f"{scene}-{lang}@{width}")
        assert c.page_errors() == []


def test_pk120_an_admin_presses_the_switch_and_one_request_flips_the_line(make_page, tmp_path):
    srv = make_page("off-none")
    with Chrome(tmp_path / "chrome-pk120-admin", window="1240,900") as c:
        open_page(c, srv, "ko")
        sel = '#machines [data-share-toggle="app"]'
        assert c.eval(f"document.querySelectorAll('{sel}').length") == 1
        assert c.eval(f"document.querySelector('{sel}').getAttribute('aria-pressed')") == "false"
        assert (
            c.eval("document.querySelector('#machines [data-repo-share=\"app\"]').dataset.share")
            == "off"
        )
        c.eval(f"document.querySelector('{sel}').click()")
        wait(
            c,
            "document.querySelector('#machines [data-repo-share=\"app\"]').dataset.share === 'on'",
        )
        calls = srv.calls("POST", "/api/repos/app/share")
        assert len(calls) == 1 and calls[0].body == {"on": True}, [x.body for x in calls]
        assert "다른 컴퓨터에도 보냄" in c.eval(LINE_JS)
        assert c.eval(f"document.querySelector('{sel}').getAttribute('aria-pressed')") == "true"
        # 한 번 더 누르면 끈다
        c.eval(f"document.querySelector('{sel}').click()")
        wait(
            c,
            "document.querySelector('#machines [data-repo-share=\"app\"]').dataset.share === 'off'",
        )
        calls = srv.calls("POST", "/api/repos/app/share")
        assert [x.body for x in calls] == [{"on": True}, {"on": False}]
        assert c.page_errors() == []


def test_pk120_without_an_admin_token_there_is_no_switch_only_the_numbers(make_page, tmp_path):
    srv = make_page("off-proven", admin=False)
    with Chrome(tmp_path / "chrome-pk120-user", window="1240,900") as c:
        open_page(c, srv, "ko")
        assert c.eval(LINE_JS) == LINES["off-proven"]["ko"]
        assert c.eval("document.querySelectorAll('#machines [data-share-toggle]').length") == 0
        assert (
            c.eval(
                "document.querySelectorAll('#machines [data-routing-block] button, #machines [data-routing-block] a').length"
            )
            == 0
        )
        assert srv.calls("POST", "/api/repos/app/share") == []
        assert c.page_errors() == []


def test_pk120_a_token_less_page_has_no_switch_either(make_page, tmp_path):
    srv = make_page("on")
    srv.route("GET", "/api/whoami", {"error": "no token"}, status=401)
    with Chrome(tmp_path / "chrome-pk120-anon", window="1240,900") as c:
        open_page(c, srv, "en", token=None)
        assert c.eval(LINE_JS) == LINES["on"]["en"]
        assert c.eval("document.querySelectorAll('#machines [data-share-toggle]').length") == 0
        assert c.page_errors() == []


def test_pk134_a_hand_written_any_capable_preset_never_counts_on_the_switch_line(
    make_page, tmp_path
):
    """검토 1 MED 1 — 같은 저장소의 손으로 쓴 `any-capable` 프리셋이 증명된 머신에서 돌아도, 스위치가 꺼진
    저장소의 줄은 자동 프리셋만 센다. 자동 프리셋(`auto`)은 증명이 없으니 「보내지 않음」 글이다."""
    srv = make_page("off-none")
    status = multi_doc(remote=False)
    status["server"]["generation"] = "1:1"
    status["presets"] = [
        {"name": "auto", "repo": "app", "placement": "any-capable", "pool": "default"},
        {"name": "hand", "repo": "app", "placement": "any-capable", "pool": "default"},
    ]
    machines = [machine("@local", "local", {"auto": OK, "hand": OK})]
    for i in range(3):
        m = machine(f"linux-0{i + 1}", "remote", {"auto": NEEDED, "hand": OK})
        m["pool"] = "linux"
        machines.append(m)
    status["server"]["machines"] = [
        {
            "id": m["id"],
            "display_name": m["display_name"],
            "kind": m["kind"],
            "pool": m["pool"],
            "host_label": m["host_label"],
            "alive": True,
            "fingerprint_hash": "1111aaaa2222bbbb",
            "fingerprint_changed_at": None,
            "eligible_count": 1,
            "preset_count": len(m["presets"]),
            "problems": [],
        }
        for m in machines
    ]
    srv.route("GET", "/api/status", status)
    srv.route("GET", "/api/machines", {"generation": "1:1", "machines": machines})
    with Chrome(tmp_path / "chrome-pk134-hand", window="1240,900") as c:
        open_page(c, srv, "en")
        got = c.eval(LINE_JS)
        assert got == LINES["off-none"]["en"], got
        assert c.page_errors() == []
