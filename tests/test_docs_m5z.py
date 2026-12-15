"""M5z 문서 잠금 — 연결된 기기 목록과 삭제(docs/m5z-workplan.md §5 PR1 · §7 DV108).

운영 문서가 라우트 · 상태 · 오류 코드를 코드와 같은 이름으로 적는지 본다. 이름은 코드에서 읽는다.
문서의 글자를 시험에 다시 적어 두면 코드가 바뀌어도 둘이 함께 맞는 것처럼 보이기 때문이다.
"""

from __future__ import annotations

import re
from pathlib import Path

from remote_ci_monitor import devices
from remote_ci_monitor.cli import POOLS_UNKNOWN_TEXT
from remote_ci_monitor.core import devices as rules

ROOT = Path(__file__).resolve().parents[1]
PLAN = (ROOT / "PLAN.md").read_text(encoding="utf-8")
CHANGELOG = (ROOT / "CHANGELOG.md").read_text(encoding="utf-8")
OPERATING = (ROOT / "docs" / "operating.md").read_text(encoding="utf-8")
CONFIGURATION = (ROOT / "docs" / "configuration.md").read_text(encoding="utf-8")

ROUTES = ("GET /api/devices", "POST /api/devices/remove")
HEADING = "Connected devices: list them and remove one"


def section(text: str, heading: str) -> str:
    """`heading` 제목(##~####) 아래부터 다음 제목 앞까지."""
    m = re.search(rf"^#{{2,4}} {re.escape(heading)}\s*$", text, re.M)
    assert m, f"no heading {heading!r}"
    rest = text[m.end() :]
    nxt = re.search(r"^#{2,4} ", rest, re.M)
    return rest[: nxt.start()] if nxt else rest


def flat(text: str) -> str:
    return " ".join(text.split())


def test_dv108_the_plan_table_has_both_device_routes():
    """PLAN 「서버 API」 표에 두 행이 있고 둘 다 관리자만이다. 삭제 본문은 코드가 받는 키 셋이다."""
    table = section(PLAN, "서버 API (`server.py`)")
    for route in ROUTES:
        assert re.search(rf"^\| `{re.escape(route)}` \| admin", table, re.M), route
    row = re.search(rf"^\| `{re.escape(ROUTES[1])}` \|.*$", table, re.M)
    assert row and "`{name, connected_at, jobs}`" in row.group(0)
    assert devices.REMOVAL_KEYS == {"name", "connected_at", "jobs"}


def test_dv108_operating_names_the_routes_the_states_and_the_answers():
    """운영 문서는 두 라우트, 워커 상태 일곱, 오류 코드 셋을 적는다."""
    body = flat(section(OPERATING, HEADING))
    for route in ROUTES:
        assert f"`{route}`" in body, route
    states = [v for k, v in vars(rules).items() if k.startswith("STATE_")]
    assert len(states) == 7
    for word in (*states, devices.BAD_REQUEST, devices.NO_SUCH_DEVICE, devices.DEVICE_CHANGED):
        assert f"`{word}`" in body, word


def test_dv108_operating_says_which_tokens_are_404_and_when_to_try_again():
    """관리자와 스토어 드라이버의 토큰은 지울 수 없다(§4.3). 바쁜 DB 는 다시 하면 된다."""
    body = section(OPERATING, HEADING)
    gone = re.search(rf"^\| 404 `{devices.NO_SUCH_DEVICE}` \|.*$", body, re.M)
    assert gone and "an admin token" in gone.group(0)
    assert "a store driver's token" in gone.group(0)
    assert re.search(r"^\| 503 `database_busy` \|.*Nothing was changed", body, re.M)


def test_dv108_operating_says_what_a_409_after_the_jobs_were_cancelled_means():
    """409 는 보통 아무것도 바꾸지 않았다는 뜻이다. 삭제가 시작된 뒤에 같은 이름이 다시 연결된
    경우만 다르다. 그때는 앞 연결의 작업이 이미 취소됐을 수 있다."""
    body = section(OPERATING, HEADING)
    row = re.search(rf"^\| 409 `{devices.DEVICE_CHANGED}` \|.*$", body, re.M)
    assert row and "Nothing was changed" in row.group(0)
    assert "the new connection is not removed" in row.group(0)
    assert "jobs of the earlier one may already be cancelled" in row.group(0)


def test_dv108_operating_says_what_unregistered_means_and_what_it_does_not():
    """`unregistered` 는 「켠 적 없다」가 아니다(§4.2, F35)."""
    body = flat(section(OPERATING, HEADING))
    assert "`unregistered` means that the server has no registration of this token now" in body
    assert "It does not mean that the service was never started" in body


def test_dv108_operating_sets_removal_apart_from_revoking_the_token():
    """삭제와 `rcm token revoke` 의 차이, 짝짓지 않은 워커의 서비스를 멈추라는 안내(F44)."""
    body = flat(section(OPERATING, HEADING))
    assert "`rcm token revoke`" in body
    assert "Admin tokens are not in the list" in body
    assert "stop the service on that machine too" in body


def test_dv108_configuration_explains_pools_without_workers_and_its_null():
    """`pools_without_workers` 가 세는 풀과 `null` 의 뜻, `rcm check` 가 그때 적는 글."""
    body = flat(CONFIGURATION)
    assert "a pool where jobs wait and no worker is registered" in body
    assert "`pools_without_workers: null`" in body
    assert POOLS_UNKNOWN_TEXT in body


def test_dv108_the_changelog_says_that_check_fails_more_often():
    """CHANGELOG 는 두 라우트와 `rcm check` 가 새로 FAIL 이 되는 경우를 적는다(§4.7, R10)."""
    body = flat(CHANGELOG)
    for route in ROUTES:
        assert f"`{route}`" in body, route
    assert "`linux (no workers)`" in body
    assert "`pools_without_workers: null`" in body
