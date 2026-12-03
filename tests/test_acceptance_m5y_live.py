"""M5y 실기 하네스 `scripts/acceptance/m5y_live.py` 의 안전 규칙(docs/m5y-workplan.md §7.4).

하네스는 진짜 서버 · 워커 · Chrome 을 띄우므로 pytest 가 부르지 않는다. 여기서는 그 파일을
들여와 순수 함수만 부른다: 운영 포트를 거절하는지, 명세의 실기 행을 빠뜨리지 않는지, 판정을 종료
코드로 맞게 바꾸는지, 시간이 모자란 행만 한 번 더 도는지, 개인정보를 지우는지, 프로세스를 이름으로
끝내지 않는지.
"""

from __future__ import annotations

import importlib.util
import re
import sys
import tomllib
from pathlib import Path
from types import ModuleType

import pytest

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = ROOT / "scripts" / "acceptance" / "m5y_live.py"


@pytest.fixture(scope="module")
def live() -> ModuleType:
    found = importlib.util.spec_from_file_location("m5y_live", SCRIPT)
    assert found and found.loader
    module = importlib.util.module_from_spec(found)
    sys.modules["m5y_live"] = module
    found.loader.exec_module(module)
    return module


# ── 서버 주소 ─────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    "url",
    [
        "http://127.0.0.1:8787",  # 운영 포트
        "http://127.0.0.1:8788",  # 다른 세션의 서버
        "http://127.0.0.1",  # 포트가 없으면 rcm 의 기본값은 8787 이다
        "http://127.0.0.1:8900",
        "http://192.0.2.10:8791",  # 이 컴퓨터가 아니다
        "http://someone:pass@127.0.0.1:8791",
        "http://127.0.0.1:nan",
        "auto",
        "",
    ],
)
def test_an_address_that_is_not_the_test_server_is_refused(live: ModuleType, url: str) -> None:
    assert live.server_problem(url)


@pytest.mark.parametrize("port", [8790, 8841, 8899])
def test_a_test_port_is_taken(live: ModuleType, port: int) -> None:
    assert live.server_problem(f"http://127.0.0.1:{port}") is None


def test_the_command_line_refuses_the_production_port(
    live: ModuleType, capsys: pytest.CaptureFixture[str]
) -> None:
    assert live.main(["--port", "8787"]) == 2
    assert "8787" in capsys.readouterr().err


def test_the_server_config_is_the_test_servers_own(live: ModuleType) -> None:
    base = "/home/example/.local/share/rcm-devtest-m5y-x/new"
    text = live.server_toml(8791, base, "C:\\가 나", "/r")
    doc = tomllib.loads(text)
    server = doc["server"]
    assert (server["bind"], server["port"], server["advertise"]) == ("127.0.0.1", 8791, False)
    assert server["public_url"] == "http://127.0.0.1:8791"
    assert server["data_dir"] == "/home/example/.local/share/rcm-devtest-m5y-x/new/data"
    assert server["lanes"] == 0  # 잡을 서버가 대신 돌면 Windows 워커 없이도 초록이다
    assert "notify" not in doc
    assert {p["env"]["M5Y_OUT"] for p in doc["presets"]} == {"C:\\가 나"}


# ── 행 ────────────────────────────────────────────────────────────────────────


def plan_rows() -> dict[str, tuple[str, str]]:
    """명세 §7.1 의 실기 행 → (어디서, PR)."""
    text = (ROOT / "docs" / "m5y-workplan.md").read_text(encoding="utf-8")
    rows = {}
    for line in text.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if re.fullmatch(r"NW\d+", cells[0]) and len(cells) == 5 and cells[3].endswith("(live)"):
            rows[cells[0]] = (cells[3], cells[4])
    return rows


def test_every_live_row_of_the_plan_is_in_the_table(live: ModuleType) -> None:
    plan = plan_rows()
    assert len(plan) > 20
    owner = {k for k, (where, pr) in plan.items() if pr == "PR7" and where != "실기 (live)"}
    assert set(live.OWNER) == owner
    assert set(live.ROWS) == {k for k, (_, pr) in plan.items() if pr == "PR7"} - owner
    assert live.LATER == {k: pr for k, (_, pr) in plan.items() if pr != "PR7"}


def test_every_row_has_a_scenario(live: ModuleType) -> None:
    covered = [row for rows, _ in live.SCENARIOS for row in rows]
    assert sorted(covered) == sorted(live.ROWS)


# ── 판정 ──────────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("verdicts", "code"),
    [
        (["PASS", "PASS"], 0),
        (["PASS", "—"], 3),  # 모르는 것은 통과가 아니다
        (["—", "FAIL", "PASS"], 1),
        ([], 3),
    ],
)
def test_the_exit_code_follows_the_worst_verdict(
    live: ModuleType, verdicts: list[str], code: int
) -> None:
    assert live.exit_code(verdicts) == code


def test_only_a_row_that_ran_out_of_time_runs_again(live: ModuleType) -> None:
    calls: list[str] = []

    def slow_once(report: live.Report) -> None:
        calls.append("slow")
        if len(calls) == 1:
            raise live.OutOfTime("job 3 did not start")
        report.row("NW4", True, "lost")

    report = live.Report()
    live.drive(("NW4",), slow_once, report)
    assert calls == ["slow", "slow"]
    assert report.rows["NW4"][0] == "PASS"
    assert "두 번째" in report.rows["NW4"][1] and "job 3 did not start" in report.rows["NW4"][1]

    def wrong(report: live.Report) -> None:
        calls.append("wrong")
        report.row("NW5", False, "failed")

    live.drive(("NW5",), wrong, report)
    assert calls.count("wrong") == 1
    assert report.rows["NW5"][0] == "FAIL"


def test_a_row_out_of_time_twice_fails(live: ModuleType) -> None:
    def never(report: live.Report) -> None:
        raise live.OutOfTime("no answer")

    report = live.Report()
    live.drive(("NW4",), never, report)
    assert report.rows["NW4"][0] == "FAIL"
    assert "두 번" in report.rows["NW4"][1]


def test_a_broken_harness_is_not_a_failed_product(live: ModuleType) -> None:
    def broken(report: live.Report) -> None:
        report.row("NW5", True, "lost after the grace")
        raise live.CannotJudge("no Chrome")

    report = live.Report()
    live.drive(("NW5", "NW60"), broken, report)
    assert report.rows["NW5"][0] == "PASS"
    assert report.rows["NW60"] == ("—", "no Chrome")


# ── 개인정보와 프로세스 ────────────────────────────────────────────────────────


def test_private_words_leave_the_evidence(live: ModuleType) -> None:
    words = {"C:\\Users\\person": "<HOME>", "DESK-1": "<PC>", "person": "<계정>"}
    text = (
        "c:\\users\\person\\x C:/Users/person/y C:\\\\Users\\\\person\\\\z desk-1 "
        "S-1-5-21-11-22-33-1001 192.0.2.44 http://127.0.0.1:8791 /home/person/q"
    )
    got = live.clean(text, words)
    assert got == (
        "<HOME>\\x <HOME>/y <HOME>\\\\z <PC> <SID> <주소> http://127.0.0.1:8791 /home/<계정>/q"
    )


def test_nothing_is_ended_by_name_and_nothing_is_registered(live: ModuleType) -> None:
    source = SCRIPT.read_text(encoding="utf-8")
    for word in ("taskkill", "Stop-Process", "pkill", "killall", "pgrep", "/Create", "winreg"):
        assert word not in source, word
