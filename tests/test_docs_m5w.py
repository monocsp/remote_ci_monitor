"""M5w 문서 잠금 — 같은 망 기기 찾기와 웹에서 연결(docs/m5w-workplan.md §5 · §7 LF60).

PR1 이 놓은 뼈대다. 뒤 PR(PR2 기기 · PR3 서버 · PR4 웹 · PR5 문서)이 이 파일에 시험을 더한다.
문서가 코드와 같은 이름을 쓰고 같은 약속을 하는지 본다. 이름은 코드에서 읽는다. 문서의 글자를
시험에 다시 적어 두면 코드가 바뀌어도 둘이 함께 맞는 것처럼 보이기 때문이다.
"""

from __future__ import annotations

import re
from pathlib import Path

from remote_ci_monitor.core.mdns import KNOCK_SERVICE, SERVICE
from remote_ci_monitor.knock_client import KNOCK_GIVE_UP_MINUTES
from remote_ci_monitor.nearby import (
    KNOCK_RATE_PER_ADDR,
    KNOCK_RATE_TOTAL,
    KNOCK_RATE_WINDOW_SECONDS,
    NEARBY_FRESH_SECONDS,
)
from remote_ci_monitor.pairing import KNOCK_RETRY_AFTER_SECONDS

ROOT = Path(__file__).resolve().parents[1]
CHANGELOG = (ROOT / "CHANGELOG.md").read_text()


def section(text: str, heading: str) -> str:
    """`heading` 제목(##~####) 아래부터 다음 제목 앞까지."""
    m = re.search(rf"^#{{2,4}} {re.escape(heading)}\s*$", text, re.M)
    assert m, f"no heading {heading!r}"
    rest = text[m.end() :]
    nxt = re.search(r"^#{2,4} ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def flat(text: str) -> str:
    return " ".join(text.split())


def short(service: str) -> str:
    """`_rcm-knock._tcp.local.` → 문서가 쓰는 꼴 `_rcm-knock._tcp`."""
    return service.removesuffix(".local.")


# ── PR1 와이어 ─────────────────────────────────────────────────────────────


def test_changelog_names_the_knock_service_apart_from_the_server_service():
    """CHANGELOG 는 대기 기기의 mDNS 서비스 이름을 코드와 같게 적고, 서버 광고가 그대로라고
    말한다(§4.7 「서버 mDNS 광고」 · 「새 mDNS 서비스」)."""
    body = flat(CHANGELOG)
    assert f"`{short(KNOCK_SERVICE)}`" in body
    assert short(KNOCK_SERVICE) != short(SERVICE)
    assert f"The server's own `{short(SERVICE)}` advertisement keeps the same bytes." in body


# ── PR5 문서(LF60) ──────────────────────────────────────────────────────────

I18N = (ROOT / "src" / "remote_ci_monitor" / "web" / "i18n.js").read_text(encoding="utf-8")
README = (ROOT / "README.md").read_text(encoding="utf-8")
README_KO = (ROOT / "README.ko.md").read_text(encoding="utf-8")
USAGE = (ROOT / "docs" / "usage.md").read_text(encoding="utf-8")
USAGE_KO = (ROOT / "docs" / "usage.ko.md").read_text(encoding="utf-8")
OPERATING = (ROOT / "docs" / "operating.md").read_text(encoding="utf-8")
CONFIGURATION = (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8")
PLAN = (ROOT / "PLAN.md").read_text(encoding="utf-8")
KNOCK_CMD = "rcm setup --role worker --knock"


def tab_label(lang: str) -> str:
    """웹 머리의 탭 이름 — i18n.js 의 `nav.nearby`(영어 사전이 먼저, 한국어가 다음)."""
    labels = re.findall(r'"nav\.nearby":\s*"([^"]+)"', I18N)
    assert len(labels) == 2, labels
    return labels[0] if lang == "en" else labels[1]


def test_lf60_both_readmes_name_the_nearby_tab_as_the_screen_does():
    """LF60: 두 README 의 웹 화면 절은 화면과 같은 이름의 탭과 그것이 admin 토큰 뒤에 나온다는 것을
    적고, 탭의 사용법이 든 사용 안내 10절로 보낸다."""
    for text, lang, heading, admin, link in (
        (README, "en", "The web page", "admin token", "docs/usage.md#10-the-web-page"),
        (README_KO, "ko", "웹 화면", "관리자 토큰", "docs/usage.ko.md#10-웹-화면"),
    ):
        web = section(text, heading)
        items = [flat(i) for i in re.split(r"^- ", web, flags=re.M)[1:]]
        hits = [i for i in items if i.startswith(f"**{tab_label(lang)}**")]
        assert len(hits) == 1 and admin in hits[0], (lang, hits)
        assert f"]({link})" in web, lang


def test_lf60_the_nearby_tab_sections_name_the_route_and_the_knock_command():
    """LF60: 기기에서 치는 `rcm setup --role worker --knock` 과 탭의 주소 `#/nearby` 는 사용 안내의
    탭 절(영 · 한)에 있다. WSL2 의 `--server` 길은 아래 두 시험(3절 · 11절)이 본다."""
    for text, lang, heading in (
        (USAGE, "en", "The Nearby tab"),
        (USAGE_KO, "ko", "근처 기기 탭"),
    ):
        body = flat(section(text, heading))
        assert re.search(rf"\*\*{re.escape(tab_label(lang))}\*\* ?\(`#/nearby`\)", body), lang
        assert f"`{KNOCK_CMD}`" in body, lang


def test_lf60_both_usage_guides_give_wsl_the_knock_server_path():
    """LF60: 두 사용법 가이드의 `### Windows (WSL)` 은 `--knock --server <URL>` 길과 mirrored
    네트워크를 함께 적는다(WSL2 기본 NAT 은 멀티캐스트를 넘기지 않는다)."""
    for text in (USAGE, USAGE_KO):
        wsl = flat(section(text, "Windows (WSL)"))
        assert "`--knock --server <URL>`" in wsl
        assert "rcm setup --role client --knock --server http://" in wsl
        assert "networkingMode=mirrored" in wsl


def test_lf60_the_second_machine_chapters_walk_the_knock_path_and_keep_the_code_off_the_wire():
    """LF60: 「11. A second machine」 · 「11. 두 번째 컴퓨터」 는 기기에서 `--knock` 을 치고
    웹의 탭에서 연결하는 길을 적고, 코드가 기기와 서버 사이 망으로 나가지 않는다고 말한다."""
    en = "The code never crosses the network between the machine and the coordinator"
    ko = "코드는 기기와 코디네이터 사이 망으로 나가지 않는다"
    for text, lang, heading, sentence in (
        (USAGE, "en", "11. A second machine", en),
        (USAGE_KO, "ko", "11. 두 번째 컴퓨터", ko),
    ):
        body = flat(section(text, heading))
        assert KNOCK_CMD in body, lang
        assert f"{KNOCK_CMD} --server http://" in body, lang
        assert f"**{tab_label(lang)}**" in body, lang
        assert sentence in body, lang
        assert "configuration.md#letting-the-coordinator-connect-this-machine---knock" in body


def test_lf60_the_nearby_tab_sections_sit_at_the_end_of_the_web_page_chapter():
    """LF60(PR4 이 남긴 잠금): `### The Nearby tab` · `### 근처 기기 탭` 은 「10」 장 안, 「11」 장
    바로 앞에 있고, 코드가 어디에도 남지 않는다고 말한다."""
    cases = (
        (
            USAGE,
            "## 10. The web page",
            "### The Nearby tab",
            "## 11. A second machine",
            "kept nowhere",
        ),
        (
            USAGE_KO,
            "## 10. 웹 화면",
            "### 근처 기기 탭",
            "## 11. 두 번째 컴퓨터",
            "어디에도 남지 않는다",
        ),
    )
    for text, ten, tab, eleven, kept in cases:
        i, j, k = text.index(ten), text.index(tab), text.index(eleven)
        assert i < j < k
        assert re.search(r"^## ", text[i + len(ten) : j], re.M) is None  # 사이에 다른 장이 없다
        assert re.search(r"^#{2,3} ", text[j + len(tab) : k], re.M) is None  # 「11」 바로 앞 소절
        assert kept in flat(text[j:k])


def test_lf60_operating_states_the_knock_limits_with_the_code_s_numbers():
    """LF60(PR3 이 남긴 잠금): operating 의 근처 기기 소절은 속도 상한 값 · 오류 코드 ·
    `Retry-After` 를 코드와 같은 수로 적고, knock 창 201 의 `"code": null`, 서버가 기기로 연결하지
    않는다는 것, 밀어냄의 두 원칙을 적는다."""
    body = flat(section(OPERATING, "Nearby machines: the Nearby tab and knock windows"))
    assert (
        f"one budget per {KNOCK_RATE_WINDOW_SECONDS} seconds: {KNOCK_RATE_PER_ADDR} requests per "
        f"source address and {KNOCK_RATE_TOTAL} in total"
    ) in body
    assert f"`429 knock_rate_limited` with `Retry-After: {KNOCK_RETRY_AFTER_SECONDS}`" in body
    assert '`"code": null`' in body
    assert "The server never connects to a machine." in body
    assert f"quiet for more than {NEARBY_FRESH_SECONDS} seconds" in body
    assert "An mDNS answer never pushes out a machine that asked directly." in body
    assert f"`{short(KNOCK_SERVICE)}`" in body


def test_lf60_configuration_says_where_the_code_goes_and_when_to_pass_server():
    """LF60(PR2 의 소절): configuration 의 `--knock` 소절은 코드가 기기와 코디네이터 사이 망으로
    나가지 않는다는 것과 WSL2 · 믿지 못하는 망에서 `--server` 를 주라는 것을 적는다. CHANGELOG 는
    코드와 같은 포기 시간을 적는다."""
    body = flat(section(CONFIGURATION, "Letting the coordinator connect this machine: `--knock`"))
    assert "The code never crosses the network between the machine and the coordinator" in body
    assert "Use `--server` under WSL2" in body
    assert "So on a network you do not trust, pass `--server`." in body
    assert f"`{short(KNOCK_SERVICE)}`" in body
    assert f"It gives up after {KNOCK_GIVE_UP_MINUTES} minutes." in flat(CHANGELOG)


def test_lf60_plan_and_changelog_name_the_two_anonymous_knock_routes():
    """LF60(PR3 이 남긴 잠금): PLAN 「보안」 은 M5w 의 익명 쓰기 둘을 말하고 「서버 API」 표에 네
    라우트 행이 있다. CHANGELOG 는 두 익명 라우트와 탭과 기기 명령을 적는다."""
    assert "M5w 가 더한 익명 쓰기도 둘이다" in PLAN
    for route in (
        "POST /pair/knock",
        "POST /pair/knock/claim",
        "GET /pair/nearby",
        "POST /pair/nearby/search",
    ):
        assert re.search(rf"^\| `{re.escape(route)}` \|", PLAN, re.M), route
    body = flat(CHANGELOG)
    assert "`POST /pair/knock` and `POST /pair/knock/claim`" in body
    assert "The web page has a Nearby tab for admins." in body
    assert "`rcm setup --role worker|client --knock`" in body
