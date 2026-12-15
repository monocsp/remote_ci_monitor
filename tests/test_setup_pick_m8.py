"""M8 PR1: 역할 없는 `rcm setup --knock | --pair` 가 먼저 같은 망의 코디네이터를 찾는다
(docs/m8-workplan.md §4.3 · §7.1 의 IN1 · IN2 · IN3 · IN6 · IN7 · IN10~IN15).

한 대면 묻지 않고 그 코디네이터를 쓰고(기기 화면에 이름 · 주소 한 줄), 여럿이면 번호 목록으로
묻는다. 없음 · 막힘은 M8 PR1 에서는 지금의 흐름(역할 질문)으로 떨어진다(M9 PR1 의 몫).

바깥 세계는 `test_setup_knock.Fake` 다. `World.search` 만 시험이 정한 결과를 준다. 코디네이터는
§4.2 와이어대로 답하는 루프백의 가짜(`KnockServer`)이고 시간은 손으로 미는 시계다. 진짜 망에
질의도 알림도 하지 않는다. 기기 비밀 · 코드 · 토큰은 실행 중에 만든다(§8).
"""

from __future__ import annotations

import errno
import re
import tomllib
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import mdns, setup
from remote_ci_monitor.core.mdns import Found
from test_knock_e2e import Posts
from test_pairing_client import Recorder
from test_pairing_server import PairServer
from test_pick_m8 import answer, run_search
from test_setup_knock import (  # noqa: F401 — `home` 는 격리 픽스처(autouse)
    LABEL,
    Announcer,
    Clock,
    Fake,
    KnockServer,
    files_under,
    found_at,
    go,
    home,
)
from test_setup_pair import exchange_route, new_code

BIDI, ZWSP = chr(0x202E), chr(0x200B)  # ruff 가 \u 이스케이프를 글자로 풀어 쓰므로 chr 로 만든다
BAD_NAME = "bu\x1bild\n-01" + BIDI + ZWSP + "!"
LIST_PROMPT = "number, r to search again, or an address"
#: Windows 흉내 시험이 부팅 작업에 쓰는 `pythonw.exe` 와 계정(`test_win_autostart` 와 같은 값)
PYTHONW = r"C:\Tools\rcm venv\Scripts\pythonw.exe"
SID = "S-1-5-21-1-2-3-1001"


# ── 도우미 ───────────────────────────────────────────────────────────────────


@pytest.fixture
def cfg(tmp_path) -> Path:
    return tmp_path / "xdg-config" / "rcm"


@pytest.fixture
def servers():
    """가짜 코디네이터를 만드는 공장 — 시험이 끝나면 모두 닫는다."""
    made: list[KnockServer] = []

    def make(fake: Fake, **kw: Any) -> KnockServer:
        s = KnockServer(fake, **kw)
        made.append(s)
        return s

    yield make
    for s in made:
        s.close()


class Search:
    """`World.search` 대역 — 부를 때마다 다음 결과를 주고(마지막 것은 되풀이) 부른 수를 센다."""

    def __init__(self, *results: mdns.ServerSearch):
        self.results = list(results)
        self.calls = 0

    def __call__(self) -> mdns.ServerSearch:
        got = self.results[min(self.calls, len(self.results) - 1)]
        self.calls += 1
        return got


def found(*urls: str) -> mdns.ServerSearch:
    return mdns.ServerSearch(found=tuple(found_at(*urls)), error=None)


class Stdin:
    """줄을 하나씩 주는 stdin. 읽을 때마다 `reads` 를 세고, `on_read(n)` 이 있으면 그때의 상태를
    남긴다. 줄이 떨어지면 EOF(빈 문자열)다."""

    def __init__(self, *lines: str, on_read: Callable[[int], None] | None = None):
        self.lines = [ln if ln.endswith("\n") else ln + "\n" for ln in lines]
        self.reads = 0
        self.on_read = on_read

    def readline(self) -> str:
        self.reads += 1
        if self.on_read is not None:
            self.on_read(self.reads)
        return self.lines.pop(0) if self.lines else ""


def tty(**kw: Any) -> Fake:
    return Fake(interactive=lambda: True, **kw)


#: 역할 질문으로 떨어지는 길(찾지 못했거나 막혔을 때)이 이어서 묻는 라벨 · 레인을 미리 준다
ANSWERED = ("--label", LABEL, "--lanes", "1")


def knock_args(*extra: str) -> list[str]:
    """역할도 서버도 없는 `--knock`. 라벨 · 레인은 주지 않는다 — 찾은 뒤에는 다른 질문이 없다."""
    return ["--knock", *extra]


def requests_at(*srvs: KnockServer) -> int:
    return sum(len(s.rec.seen) for s in srvs)


def lines_of(text: str, prefix: str) -> list[str]:
    return [ln.strip() for ln in text.splitlines() if ln.strip().startswith(prefix)]


ROW_RE = re.compile(r"\d+\) [^\n]*?  rcm \S+")


def row_lines(err: str) -> list[str]:
    """목록의 줄 — `<번호>) <이름>  <주소>  rcm <판>`(역할 질문의 줄과 섞이지 않게). 질문의 끝에
    줄바꿈은 사람이 치는 Enter 가 만든다 — 시험의 stdin 은 되울리지 않으므로 줄 안에서 찾는다."""
    return ROW_RE.findall(err)


# ── 한 대 ────────────────────────────────────────────────────────────────────


def test_in1_one_coordinator_is_used_without_asking_and_the_screen_names_it(servers, cfg):
    """IN1: TTY 에서 역할 없는 `--knock`, 코디네이터 한 대가 답한다 — stdin 읽기 0 번, knock
    신청은 그 한 대뿐, 기기 화면의 코드 줄 앞에 그 코디네이터의 이름 · 주소 줄이 있다."""
    stdin = Stdin()
    fake = tty(stdin=stdin)
    srv = servers(fake)
    search = Search(found(srv.url))
    fake.world.search = search
    assert go(fake, *knock_args()) == 0, fake.text
    assert stdin.reads == 0
    assert search.calls == 1
    assert srv.knocks and len(srv.proof_claims()) == 1
    lines = fake.out.getvalue().splitlines()
    assert lines[0].startswith("this machine: build-01 · macos · rcm ")
    assert lines[0].endswith("asks to be a worker")
    assert lines[1] == f"coordinator: coord-0 {srv.url} (the only one that answered)"
    assert lines[2].startswith("code: ")
    assert LIST_PROMPT not in fake.err.getvalue()
    doc = tomllib.loads((cfg / "worker.toml").read_text(encoding="utf-8"))
    assert doc["server"] == srv.url


def test_in1_without_a_terminal_one_coordinator_is_knocked_at_and_the_code_goes_to_stdout(
    servers, cfg
):
    """터미널이 없어도 한 대면 knock 길로 간다(약속 R①) — 코드는 stdout 이고 읽는 것이 없다."""
    stdin = Stdin()
    fake = Fake(stdin=stdin)  # interactive 아님
    srv = servers(fake)
    fake.world.search = Search(found(srv.url))
    assert go(fake, *knock_args("--yes")) == 0, fake.text
    assert stdin.reads == 0
    assert fake.code() is not None
    assert f"coordinator: coord-0 {srv.url} (the only one that answered)" in fake.out.getvalue()
    assert (cfg / "worker.toml").exists()


def test_in1_the_one_found_is_the_only_address_the_device_secret_goes_to(servers):
    fake = tty()
    one = servers(fake)
    elsewhere = servers(fake)  # 찾지 못한 서버 — 요청이 가면 안 된다
    fake.world.search = Search(found(one.url))
    assert go(fake, *knock_args()) == 0, fake.text
    assert one.knocks and requests_at(elsewhere) == 0


# ── 여러 대 ──────────────────────────────────────────────────────────────────


def three(fake: Fake, servers) -> list[KnockServer]:
    return [servers(fake) for _ in range(3)]


def test_in2_several_coordinators_and_no_answer_is_exit_2_and_nothing_is_sent(servers, cfg):
    """IN2: 세 대가 답하고 답이 EOF 다 — 종료 2, 쓴 파일 0, knock 신청 0(저절로 고르지 않는다)."""
    stdin = Stdin()  # 첫 읽기부터 EOF
    fake = tty(stdin=stdin)
    srvs = three(fake, servers)
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, *knock_args()) == 2, fake.text
    assert stdin.reads == 1
    assert requests_at(*srvs) == 0
    assert files_under(cfg.parent) == []
    err = fake.err.getvalue()
    assert len(row_lines(err)) == 3, err
    assert LIST_PROMPT in err
    assert fake.out.getvalue() == ""


def test_in2_without_a_terminal_several_coordinators_is_exit_2_and_nothing_is_sent(servers, cfg):
    stdin = Stdin("1")
    fake = Fake(stdin=stdin)
    srvs = three(fake, servers)
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, *knock_args("--yes")) == 2, fake.text
    assert stdin.reads == 0
    assert requests_at(*srvs) == 0
    assert files_under(cfg.parent) == []
    assert fake.out.getvalue() == ""


def test_in3_choosing_two_knocks_only_at_the_second_row_and_nothing_goes_out_before(servers, cfg):
    """IN3: 세 대 중 2 를 고른다 — 세 줄이 나오고, 답하기 전에는 어느 주소로도 요청이 0 건이며,
    knock 신청은 2 번 줄의 주소 하나뿐이다."""
    fake = tty()
    srvs = three(fake, servers)
    before: list[int] = []
    fake.world.stdin = Stdin("2", on_read=lambda n: before.append(requests_at(*srvs)))
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, *knock_args()) == 0, fake.text
    assert before == [0]
    err = fake.err.getvalue()
    assert row_lines(err) == [
        f"1) coord-0  {srvs[0].url}  rcm 0.15.0",
        f"2) coord-1  {srvs[1].url}  rcm 0.15.0",
        f"3) coord-2  {srvs[2].url}  rcm 0.15.0",
    ]
    assert srvs[1].knocks and requests_at(srvs[0], srvs[2]) == 0
    doc = tomllib.loads((cfg / "worker.toml").read_text(encoding="utf-8"))
    assert doc["server"] == srvs[1].url
    assert f"coordinator: coord-1 {srvs[1].url}" in fake.out.getvalue()


def test_in3_a_wrong_answer_is_asked_again_before_anything_goes_out(servers):
    fake = tty()
    srvs = three(fake, servers)
    before: list[int] = []
    fake.world.stdin = Stdin(
        "9", "0", "what", "", "3", on_read=lambda n: before.append(requests_at(*srvs))
    )
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, *knock_args()) == 0, fake.text
    assert before == [0, 0, 0, 0, 0]
    assert srvs[2].knocks and requests_at(srvs[0], srvs[1]) == 0


def test_in3_a_typed_address_is_used_like_server_and_shows_no_coordinator_line(servers, cfg):
    fake = tty()
    srvs = three(fake, servers)
    typed = servers(fake)  # 목록에 없는 서버
    fake.world.stdin = Stdin(typed.url)
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, *knock_args()) == 0, fake.text
    assert typed.knocks and requests_at(*srvs) == 0
    assert "coordinator:" not in fake.out.getvalue()
    doc = tomllib.loads((cfg / "worker.toml").read_text(encoding="utf-8"))
    assert doc["server"] == typed.url


def test_in3_with_yes_there_is_no_one_to_ask_so_several_is_exit_2(servers):
    fake = tty()
    srvs = three(fake, servers)
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, *knock_args("--yes")) == 2, fake.text
    assert requests_at(*srvs) == 0


def test_in6_r_searches_again_and_the_list_comes_back_with_the_new_server(servers):
    """IN6: 여러 대 목록에서 `r` 을 치고 그 사이 응답기가 하나 더 뜬다 — 목록이 네 줄로 다시 나오고
    답하기 전 knock 신청은 0 이다."""
    fake = tty()
    srvs = [servers(fake) for _ in range(4)]
    before: list[int] = []
    fake.world.stdin = Stdin("r", "4", on_read=lambda n: before.append(requests_at(*srvs)))
    search = Search(found(*(s.url for s in srvs[:3])), found(*(s.url for s in srvs)))
    fake.world.search = search
    assert go(fake, *knock_args()) == 0, fake.text
    assert search.calls == 2
    assert before == [0, 0]
    rows = row_lines(fake.err.getvalue())
    assert len(rows) == 3 + 4
    assert rows[-1] == f"4) coord-3  {srvs[3].url}  rcm 0.15.0"
    assert srvs[3].knocks and requests_at(*srvs[:3]) == 0


def test_in6_a_search_that_is_blocked_on_r_keeps_the_old_list_and_says_so(servers):
    fake = tty()
    srvs = [servers(fake) for _ in range(2)]
    fake.world.stdin = Stdin("r", "1")
    search = Search(
        found(*(s.url for s in srvs)), mdns.ServerSearch(found=(), error="EHOSTUNREACH")
    )
    fake.world.search = search
    assert go(fake, *knock_args()) == 0, fake.text
    err = fake.err.getvalue()
    assert "EHOSTUNREACH" in err
    assert srvs[0].knocks and requests_at(srvs[1]) == 0


# ── 막힘 · 없음은 지금의 흐름 ─────────────────────────────────────────────────


def lan_tty(*lines: str) -> Fake:
    """TTY 이고, 알림 대역과 1초에 끊기는 시계가 있다 — LAN 모드로 가면 거기서 멈춘다."""
    return tty(stdin=Stdin(*lines), announcer=Announcer(), clock=Clock(interrupt_at=1.0))


def test_in7_a_blocked_search_draws_no_list_and_falls_to_the_role_question(servers, monkeypatch):
    """IN7: 막힘이면 M8 의 고르기 화면이 그려지지 않는다 — 지금의 역할 질문으로 간다. 찾은 것이
    있어도 막힘이 이긴다(fail-open 금지)."""
    monkeypatch.setattr(
        setup, "SEARCH_RETRY_SECONDS", 0.0
    )  # 시계가 1초에 끊기므로 잠 없이 다시 찾는다
    fake = lan_tty("worker")
    srv = servers(fake)
    search = Search(mdns.ServerSearch(found=tuple(found_at(srv.url)), error="EHOSTUNREACH"))
    fake.world.search = search
    assert go(fake, *knock_args(*ANSWERED)) == 130, (
        fake.text
    )  # 역할 질문 뒤 LAN 모드 기다림을 시계가 끊는다
    err = fake.err.getvalue()
    assert search.calls == 3  # M9 PR1: 신청하는 길도 막히면 같은 간격으로 다시 찾는다
    assert "Which role does this machine take?" in err
    assert row_lines(err) == []
    assert "coordinator:" not in fake.out.getvalue()
    assert requests_at(srv) == 0


def test_a_search_that_finds_nobody_falls_to_the_role_question():
    fake = lan_tty("1", "")  # 역할 client, 큐 이름은 기본값
    search = Search(mdns.ServerSearch(found=(), error=None))
    fake.world.search = search
    assert go(fake, "--knock", "--label", LABEL) == 130, fake.text
    assert search.calls == 1
    assert "Which role does this machine take?" in fake.err.getvalue()


def test_without_a_terminal_a_blocked_search_is_the_old_pass_role_error():
    fake = Fake()
    search = Search(mdns.ServerSearch(found=(), error="EHOSTUNREACH"))
    fake.world.search = search
    assert go(fake, "--knock", "--yes") == 2
    assert "pass --role" in fake.err.getvalue()
    assert search.calls == 3


# ── 역할이 있으면 찾지 않는다 ────────────────────────────────────────────────


def test_in10_with_a_role_and_no_server_the_search_is_never_called(cfg):
    """IN10: TTY 가 아니고 `--role worker --pair` 에 `--server` 가 없다 — 질의 0 번, 종료 2,
    쓴 파일 0."""
    fake = Fake()
    search = Search(found("http://127.0.0.1:1"))
    fake.world.search = search
    argv = ["--role", "worker", "--pair", "--yes", "--lanes", "1", "--label", LABEL]
    assert go(fake, *argv) == 2, fake.text
    assert search.calls == 0
    assert files_under(cfg.parent) == []


def test_in14_a_given_role_or_server_keeps_the_old_paths_and_never_searches(servers, cfg):
    """IN14: `--role worker --knock --server` 를 준 길 — 찾기를 한 번도 부르지 않고 기기 화면은
    그대로 두 줄(기기 줄 · 코드 줄)이다."""
    fake = Fake()
    srv = servers(fake)
    search = Search(found("http://127.0.0.1:1"))
    fake.world.search = search
    argv = ["--role", "worker", "--knock", "--label", LABEL, "--yes", "--server", srv.url]
    assert go(fake, *argv) == 0, fake.text
    assert search.calls == 0
    lines = fake.out.getvalue().splitlines()
    assert lines[0].endswith("asks to be a worker") and lines[1].startswith("code: ")
    assert "coordinator:" not in fake.out.getvalue()
    assert (cfg / "worker.toml").exists()


def test_in14_the_lan_mode_with_a_role_announces_and_never_searches(servers):
    """IN14: `--role worker --knock`(서버 없음)의 LAN 모드는 지금처럼 알린다. 찾기는 없다."""
    announcer = Announcer()
    fake = Fake(clock=Clock(interrupt_at=1.0), announcer=announcer)
    srv = servers(fake)
    fake.world.discover = lambda: found_at(srv.url)
    search = Search(found("http://127.0.0.1:1"))
    fake.world.search = search
    assert go(fake, "--role", "worker", "--knock", "--label", LABEL, "--yes") == 130, fake.text
    assert search.calls == 0
    assert announcer.packets(), "the LAN mode did not announce"
    assert "announcing on this network" in fake.err.getvalue()


def test_a_server_given_without_a_role_is_not_searched_for(servers):
    fake = tty(stdin=Stdin("worker"))
    srv = servers(fake)
    search = Search(found("http://127.0.0.1:1"))
    fake.world.search = search
    assert go(fake, *knock_args("--server", srv.url, *ANSWERED)) == 0, fake.text
    assert search.calls == 0
    assert srv.knocks


def plain_args(*extra: str) -> list[str]:
    """`--role` 도 `--server` 도 `--knock` 도 `--pair` 도 없다. 라벨 · 레인도 주지 않는다."""
    return [*extra]


# ── 옵션 없는 역할 없는 setup 도 찾는다(§4.3 · M9 HO32) ───────────────────────


def test_in1_a_plain_setup_in_a_terminal_knocks_at_the_one_coordinator_without_asking(servers, cfg):
    """IN1: 옵션 없는 TTY setup 에 코디네이터 한 대가 답한다 — `--knock` 을 준 것과 같은 길이다.
    stdin 읽기 0 번, 신청은 그 한 대뿐, 기기 화면에 코디네이터 줄이 있다."""
    stdin = Stdin()
    fake = tty(stdin=stdin)
    srv = servers(fake)
    elsewhere = servers(fake)
    search = Search(found(srv.url))
    fake.world.search = search
    assert go(fake, *plain_args()) == 0, fake.text
    assert stdin.reads == 0 and search.calls == 1
    assert srv.knocks and len(srv.proof_claims()) == 1 and requests_at(elsewhere) == 0
    lines = fake.out.getvalue().splitlines()
    assert lines[1] == f"coordinator: coord-0 {srv.url} (the only one that answered)"
    assert "Which role does this machine take?" not in fake.err.getvalue()
    doc = tomllib.loads((cfg / "worker.toml").read_text(encoding="utf-8"))
    assert doc["server"] == srv.url


def test_in3_a_plain_setup_in_a_terminal_with_several_asks_and_then_knocks_at_the_chosen(
    servers, cfg
):
    """IN3: 옵션 없는 TTY setup 에 여러 대가 답한다 — 목록 · 고르기 · 같은 knock 길. 답하기 전에는
    요청이 0 건이고 신청은 고른 줄 하나뿐이다."""
    fake = tty()
    srvs = three(fake, servers)
    before: list[int] = []
    fake.world.stdin = Stdin("3", on_read=lambda n: before.append(requests_at(*srvs)))
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, *plain_args()) == 0, fake.text
    assert before == [0]
    assert len(row_lines(fake.err.getvalue())) == 3
    assert srvs[2].knocks and requests_at(srvs[0], srvs[1]) == 0
    doc = tomllib.loads((cfg / "worker.toml").read_text(encoding="utf-8"))
    assert doc["server"] == srvs[2].url


def test_in1_a_plain_setup_without_a_terminal_knocks_at_the_one_coordinator(servers, cfg):
    """IN1 → M9 HO174(약속 R①): `--knock` 도 `--pair` 도 없고 터미널도 없어도 한 대면 그
    코디네이터에 신청한다. 코드는 stdout 에 보이고 읽는 것이 없다. M8 PR1 은 여기서 종료 2 였다."""
    stdin = Stdin("1")
    fake = Fake(stdin=stdin)
    srv = servers(fake)
    search = Search(found(srv.url))
    fake.world.search = search
    assert go(fake, "--label", LABEL, "--lanes", "1") == 0, fake.text
    assert search.calls == 1 and stdin.reads == 0
    assert srv.knocks and fake.code() is not None
    doc = tomllib.loads((cfg / "worker.toml").read_text(encoding="utf-8"))
    assert doc["server"] == srv.url


def test_in1_a_plain_setup_with_yes_knocks_at_the_one_coordinator_even_in_a_terminal(servers, cfg):
    """IN1 → M9 HO174: `--yes` 도 한 대면 같은 길이다 — 묻는 것이 없으니 거절할 까닭이 없다."""
    fake = tty(stdin=Stdin())
    srv = servers(fake)
    fake.world.search = Search(found(srv.url))
    assert go(fake, *plain_args("--yes")) == 0, fake.text
    assert srv.knocks
    assert (cfg / "worker.toml").exists()


def test_in7_a_plain_setup_in_a_terminal_with_a_blocked_search_asks_the_role(servers):
    """IN7: 옵션 없는 TTY setup 에서 찾기가 막혔다 — 목록 없이 지금의 역할 질문이다."""
    fake = tty(stdin=Stdin("worker"))  # 역할 worker 뒤 코디네이터 주소를 묻는 데서 답이 끝난다
    srv = servers(fake)
    search = Search(mdns.ServerSearch(found=tuple(found_at(srv.url)), error="EHOSTUNREACH"))
    fake.world.search = search
    assert go(fake, *plain_args()) == 2, fake.text
    err = fake.err.getvalue()
    assert search.calls == 3  # M9 PR1: 막힘이면 10초 간격으로 2번 더 찾는다(시계 대역이 민다)
    assert "Which role does this machine take?" in err and row_lines(err) == []
    assert "coordinator URL" in err and "coordinator:" not in fake.out.getvalue()
    assert requests_at(srv) == 0


def test_in5_a_plain_setup_in_a_terminal_that_finds_nobody_becomes_the_main_without_asking(cfg):
    """IN5 → M9 HO17 · HO81: 옵션 없는 TTY setup 에 아무도 답하지 않는다 — 오류가 없으니 묻지 않고
    이 컴퓨터가 메인이 된다. M8 PR1 은 여기서 역할을 물었다."""
    stdin = Stdin()
    fake = tty(stdin=stdin)
    search = Search(mdns.ServerSearch(found=(), error=None))
    fake.world.search = search
    assert go(fake, *plain_args()) == 0, fake.text
    assert search.calls == 2  # 첫 찾기 · 쓰기 직전 찾기
    assert stdin.reads == 0
    assert "Which role does this machine take?" not in fake.err.getvalue()
    assert (cfg / "server.toml").exists()


def test_in7_a_plain_setup_without_a_terminal_and_a_block_after_nobody_is_the_old_pass_role_error():
    """첫 찾기는 0대, 쓰기 직전 찾기가 막혔다 — 「없다」고 말할 수 없으니 메인이 되지 않고 종료 2 다
    (M9 HO166). 막힘은 세 번 찾는다."""
    fake = Fake()
    search = Search(mdns.ServerSearch(found=(), error=None), mdns.ServerSearch((), "EPERM"))
    fake.world.search = search
    assert go(fake, *plain_args()) == 2
    assert "pass --role" in fake.err.getvalue()
    assert search.calls == 4


def test_in10_a_plain_setup_with_a_role_or_a_server_never_searches(servers):
    fake = tty(stdin=Stdin("worker"))
    srv = servers(fake)
    search = Search(found("http://127.0.0.1:1"))
    fake.world.search = search
    assert go(fake, "--role", "client", "--server", srv.url, "--yes") == 0, fake.text
    assert go(fake, "--server", srv.url, "--yes") == 2  # 서버를 줘도 역할이 없으면 지금처럼
    assert search.calls == 0


# ── 가짜 코디네이터 ──────────────────────────────────────────────────────────


def test_in11_a_lone_impostor_gets_the_device_secret_and_nothing_is_written(servers, cfg):
    """IN11: 하나뿐인 응답기가 코드를 모르는 가짜다 — 기기 비밀이 실린 요청은 그 가짜 하나에만 가고
    worker.toml 은 쓰이지 않는다. 가짜는 claim proof 를 받지 못한다."""
    fake = tty(clock=Clock(interrupt_at=10.0))
    other = servers(fake)  # 찾지 못한 서버 — 요청이 가면 안 된다
    impostor = servers(fake, ready_proof="wrong", open_after=0)
    impostor.claim_answer = lambda s, doc: None
    fake.world.search = Search(found(impostor.url))
    assert go(fake, *knock_args()) == 130, fake.text
    assert impostor.knocks and impostor.proof_claims() == []
    assert requests_at(other) == 0
    assert files_under(cfg.parent) == []
    assert len(impostor.secrets_seen()) == 1


def test_in12_a_server_picked_for_pair_that_does_not_know_the_code_writes_nothing(servers, cfg):
    """IN12: `--pair` 로 고른 서버가 코드를 모른다(다른 `pair.key`) — 종료 1, 설정 쓰기 0, 그
    서버가 받은 요청에 토큰도 `pair_secret` 도 없다."""
    code = new_code()
    right = Recorder()
    fake = Fake(
        interactive=lambda: True,
        stdin=Stdin("2"),
        read_code=lambda prompt: code,
    )
    impostor = servers(fake)
    try:
        # 목록의 2 번이 가짜: 그 서버의 교환 답은 다른 코드의 키로 만든 MAC 이다
        impostor.rec.routes[("POST", "/pair/exchange")] = exchange_route(impostor.coord, new_code())
        fake.world.search = Search(found(right.url, impostor.url))
        argv = ["--pair"]
        assert go(fake, *argv) == 1, fake.text
        assert len(right.seen) == 0
        assert impostor.rec.seen
        for s in impostor.rec.seen:
            assert b'"token"' not in s.body and b'"pair_secret"' not in s.body
        assert "does not know this code" in fake.err.getvalue()
        assert files_under(cfg.parent) == []
    finally:
        right.close()


# ── 글 정리 ──────────────────────────────────────────────────────────────────


def test_in13_a_dirty_name_is_clean_in_the_list_and_on_the_device_screen(servers):
    """IN13: TXT 이름에 ESC · 줄바꿈 · bidi 제어 글자가 있다 — 목록 줄과 기기 화면의 코디네이터 줄에
    그 글자들이 없다."""
    fake = tty(stdin=Stdin("1"))
    a = servers(fake)
    b = servers(fake)
    dirty = [
        Found(BAD_NAME, "a.local.", int(a.url.rsplit(":", 1)[1]), ("127.0.0.1",), "0.15.0"),
        Found("clean", "b.local.", int(b.url.rsplit(":", 1)[1]), ("127.0.0.1",), "0.15.0"),
    ]
    fake.world.search = Search(mdns.ServerSearch(found=tuple(dirty), error=None))
    assert go(fake, *knock_args()) == 0, fake.text
    for stream in (fake.err.getvalue(), fake.out.getvalue()):
        for bad in ("\x1b", BIDI, ZWSP):
            assert bad not in stream
    assert any("build-01!" in ln for ln in row_lines(fake.err.getvalue()))
    assert "coordinator: build-01! " in fake.out.getvalue()
    assert "\n-01" not in fake.err.getvalue()


def test_in13_a_dirty_name_alone_is_clean_on_the_device_screen(servers):
    fake = tty()
    srv = servers(fake)
    dirty = Found(BAD_NAME, "a.local.", int(srv.url.rsplit(":", 1)[1]), ("127.0.0.1",), "0.15.0")
    fake.world.search = Search(mdns.ServerSearch(found=(dirty,), error=None))
    assert go(fake, *knock_args()) == 0, fake.text
    out = fake.out.getvalue()
    assert "coordinator: build-01! " in out
    for bad in ("\x1b", BIDI, ZWSP):
        assert bad not in out


# ── Windows ──────────────────────────────────────────────────────────────────


def test_in15_the_windows_flow_is_the_same_as_in1(servers, cfg):
    """IN15: `World.platform = "win32"`, TTY, 역할 없음, `--knock`, 한 대 — IN1 과 같은 결과다."""
    stdin = Stdin()
    # Windows 의 설정은 부팅 작업을 계획에 더한다 — 이 컴퓨터의 `pythonw.exe` 와 계정이 아니라
    # 정해 준 값으로(Windows 가 아닌 컴퓨터에는 `pythonw.exe` 가 없다)
    fake = tty(stdin=stdin, platform="win32", pythonw=lambda: PYTHONW, task_user=lambda: SID)
    srv = servers(fake)
    fake.world.search = Search(found(srv.url))
    assert go(fake, *knock_args()) == 0, fake.text
    assert stdin.reads == 0
    lines = fake.out.getvalue().splitlines()
    assert lines[0].startswith("this machine: build-01 · other · rcm ")
    assert lines[1] == f"coordinator: coord-0 {srv.url} (the only one that answered)"
    assert srv.knocks and len(srv.proof_claims()) == 1
    assert (cfg / "worker.toml").exists()


# ── `--pair`: 찾은 한 대 ─────────────────────────────────────────────────────


def test_in1_pair_with_one_found_uses_it_and_says_which_coordinator_on_stderr(servers, cfg):
    code = new_code()
    stdin = Stdin()
    fake = tty(stdin=stdin, read_code=lambda prompt: code)
    srv = servers(fake)  # 이 서버의 교환 답을 코드로 만든다
    srv.rec.routes[("POST", "/pair/exchange")] = exchange_route(srv.coord, code)
    fake.world.search = Search(found(srv.url))
    argv = ["--pair"]
    assert go(fake, *argv) == 0, fake.text
    assert f"coordinator: coord-0 {srv.url} (the only one that answered)" in fake.err.getvalue()
    doc = tomllib.loads((cfg / "worker.toml").read_text(encoding="utf-8"))
    assert doc["server"] == srv.url
    assert stdin.reads == 0


# ── IN11 e2e: 진짜 서버 ──────────────────────────────────────────────────────


def test_in11_e2e_a_real_server_nobody_typed_the_code_on_gets_only_proofs_and_nothing_is_saved(
    tmp_path, monkeypatch, cfg
):
    """IN11(e2e): 하나뿐인 응답기가 진짜 rcm 서버(in-process)인데 아무도 거기서 이 기기의 코드를
    치지 않았다 — 코드를 모르는 서버다. 신청은 그 서버 하나에만 가고 claim 증명은 가지 않으며 설정은
    쓰이지 않는다. 찾지 못한 다른 진짜 서버에는 요청이 가지 않는다."""
    (tmp_path / "found").mkdir()
    (tmp_path / "other").mkdir()
    fake = tty(clock=Clock(interrupt_at=10.0))
    posts = Posts(fake.clock)
    posts.install(monkeypatch)
    real, other = PairServer(tmp_path / "found"), PairServer(tmp_path / "other")
    try:
        fake.world.search = Search(found(real.dialed))
        assert go(fake, *knock_args()) == 130, fake.text
        assert posts.knocks(real.dialed), "the device never knocked at the found server"
        assert {p["url"] for p in posts.log} == {real.dialed}
        assert posts.claims() == []
        assert files_under(cfg.parent) == []
        assert f"coordinator: coord-0 {real.dialed}" in fake.out.getvalue()
    finally:
        real.close()
        other.close()


# ── 격리 검토 1라운드(batch-3) ───────────────────────────────────────────────


def test_in1_after_the_pick_no_other_question_is_asked_only_the_pair_code_remains(servers, cfg):
    """검토 Opus #1(HIGH): 한 대(또는 고른 뒤)에는 라벨 · 레인 질문이 없다 — 레인은 1, 서비스 이름은
    기본값이다. `--pair` 의 코드 입력만 남는다. 라벨 · 레인 플래그 없이 stdin 읽기 수를 본다."""
    stdin = Stdin()
    fake = tty(stdin=stdin)
    srv = servers(fake)
    fake.world.search = Search(found(srv.url))
    assert go(fake, "--knock") == 0, fake.text
    assert stdin.reads == 0
    asked = fake.err.getvalue()
    assert "lanes" not in asked and "service label" not in asked
    doc = tomllib.loads((cfg / "worker.toml").read_text(encoding="utf-8"))
    assert doc["lanes"] == 1


def test_in3_after_the_pick_only_the_pick_itself_reads_stdin(servers):
    fake = tty()
    srvs = three(fake, servers)
    stdin = Stdin("2")
    fake.world.stdin = stdin
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, "--knock") == 0, fake.text
    assert stdin.reads == 1


def test_in3_a_lanes_flag_given_by_the_user_is_kept_after_the_pick(servers, cfg):
    fake = tty(stdin=Stdin())
    srv = servers(fake)
    fake.world.search = Search(found(srv.url))
    assert go(fake, "--knock", "--lanes", "3") == 0, fake.text
    assert tomllib.loads((cfg / "worker.toml").read_text(encoding="utf-8"))["lanes"] == 3


def test_in7_a_world_search_that_raises_an_oserror_is_blocked_not_a_crash():
    """검토 Opus #2: 예상 밖의 `OSError` 는 막힘이다 — 역할 질문으로 떨어진다."""

    def boom() -> mdns.ServerSearch:
        raise OSError(errno.EMFILE, "Too many open files")

    fake = tty(stdin=Stdin("worker"))
    fake.world.search = boom
    assert go(fake, "--knock") == 2, (
        fake.text
    )  # 역할 worker 뒤 코디네이터 주소 질문에서 답이 끝난다
    assert "Which role does this machine take?" in fake.err.getvalue()
    assert "unexpected error" not in fake.err.getvalue()


def test_in148_the_default_world_search_is_blocked_under_the_fixture_and_asks_the_role():
    """`World.search` 를 갈아 끼우지 않은 setup 은 시험의 고정물 때문에 곧바로 막힘을 받는다 — 진짜
    망에 묻지 않고 지금의 역할 질문으로 떨어진다(F123)."""
    fake = tty(stdin=Stdin("worker"))
    assert go(fake, "--knock") == 2, fake.text
    assert "Which role does this machine take?" in fake.err.getvalue()
    assert "unexpected error" not in fake.err.getvalue()


def test_in3_two_hosts_with_one_name_and_port_are_listed_and_nothing_is_sent_until_chosen(
    servers,
):
    """검토 Opus #3: 같은 이름 · 포트라도 SRV 호스트가 다르면 다른 줄이다 — 사람이 고른다."""
    fake = tty()
    srv = servers(fake)
    port = int(srv.url.rsplit(":", 1)[1])
    two = (
        Found("same", "x.local.", port, ("127.0.0.1",), "0.15.0"),
        Found("same", "y.local.", port, ("127.0.0.1",), "0.15.0"),
    )
    before: list[int] = []
    fake.world.stdin = Stdin("2", on_read=lambda n: before.append(requests_at(srv)))
    fake.world.search = Search(mdns.ServerSearch(found=two, error=None))
    assert go(fake, "--knock") == 0, fake.text
    assert before == [0]
    assert len(row_lines(fake.err.getvalue())) == 2


def test_in5_a_server_toml_on_this_machine_means_no_search_and_the_role_question(servers, cfg):
    """검토 Sonnet 25: 이미 코디네이터인 컴퓨터는 자기 자신을 찾아 워커로 붙으면 안 된다 — 찾지
    않고 지금의 역할 질문으로 간다."""
    cfg.mkdir(parents=True)
    (cfg / "server.toml").write_text("[server]\n", encoding="utf-8")
    fake = tty(stdin=Stdin("worker"))
    srv = servers(fake)
    search = Search(found(srv.url))
    fake.world.search = search
    go(fake, "--knock")
    assert search.calls == 0
    assert "Which role does this machine take?" in fake.err.getvalue()
    assert requests_at(srv) == 0


@pytest.mark.parametrize(
    "flags", [["--port", "8800"], ["--bind", "0.0.0.0"], ["--data-dir", "d"], ["--advertise"]]
)
def test_in10_a_coordinator_only_flag_means_no_search(servers, flags):
    """검토 Sonnet 34: 코디네이터에만 쓰이는 깃발이 있으면 찾지 않는다 — 워커로 붙는 길이 그 깃발을
    조용히 버린다."""
    fake = tty(stdin=Stdin("coordinator-worker"))
    srv = servers(fake)
    search = Search(found(srv.url))
    fake.world.search = search
    go(fake, *flags)
    assert search.calls == 0
    assert requests_at(srv) == 0


def test_in2_an_existing_config_is_refused_before_the_list_is_asked(servers, cfg):
    """검토 Sonnet 24: 이미 있는 설정 파일은 고르라고 묻기 전에 막는다."""
    cfg.mkdir(parents=True)
    (cfg / "worker.toml").write_text("# mine\n", encoding="utf-8")
    stdin = Stdin("1")
    fake = tty(stdin=stdin)
    srvs = three(fake, servers)
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, "--knock") == 2, fake.text
    assert stdin.reads == 0
    assert "--force config" in fake.err.getvalue()
    assert requests_at(*srvs) == 0
    assert (cfg / "worker.toml").read_text(encoding="utf-8") == "# mine\n"


def test_in2_a_python_without_scrypt_is_refused_before_the_list_is_asked(servers, monkeypatch):
    """검토 Sonnet 26: scrypt 가 없는 Python 은 고르라고 묻기 전에 멈춘다."""
    monkeypatch.setattr(setup.cpair, "scrypt_available", lambda: False)
    stdin = Stdin("1")
    fake = tty(stdin=stdin)
    srvs = three(fake, servers)
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, "--knock") == 2, fake.text
    assert stdin.reads == 0
    assert "hashlib.scrypt" in fake.err.getvalue()
    assert requests_at(*srvs) == 0


def test_in3_servers_cut_off_by_the_cap_are_announced_after_the_list(servers):
    """검토 Sonnet 16: 잘렸으면 한 대로 치지 않고 목록 끝에 한 줄로 알린다."""
    fake = tty()
    srv = servers(fake)
    before: list[int] = []
    fake.world.stdin = Stdin("1", on_read=lambda n: before.append(requests_at(srv)))
    fake.world.search = Search(
        mdns.ServerSearch(found=tuple(found_at(srv.url)), error=None, dropped=5)
    )
    assert go(fake, "--knock") == 0, fake.text
    assert before == [0]
    assert "5 more answered" in fake.err.getvalue()


def broken_server_toml(cfg: Path, kind: str) -> None:
    """기본 자리의 `server.toml` 을 읽지 못하게 만든다."""
    cfg.mkdir(parents=True, exist_ok=True)
    path = cfg / "server.toml"
    if kind == "garbage":
        path.write_text("[server\n", encoding="utf-8")
    elif kind == "directory":
        path.mkdir()
    elif kind == "unreadable":
        path.write_text("[server]\n", encoding="utf-8")
        path.chmod(0)
    else:
        path.symlink_to(cfg / "nowhere.toml")


@pytest.mark.parametrize("kind", ["garbage", "directory", "dangling-link", "unreadable"])
def test_in5_a_server_toml_that_cannot_be_read_still_means_no_search(servers, cfg, kind):
    """2라운드 검토 Opus #2 · Sonnet N2 · N3: 읽히지 않아도 있으면(깨진 TOML · 폴더 · 끊어진
    링크 · 권한 없음) 이 컴퓨터는 코디네이터일 수 있다 — 찾지 않고 역할 질문으로 간다."""
    broken_server_toml(cfg, kind)
    fake = tty(stdin=Stdin("worker"))
    srv = servers(fake)
    search = Search(found(srv.url))
    fake.world.search = search
    go(fake, "--knock")
    assert search.calls == 0
    assert "Which role does this machine take?" in fake.err.getvalue()
    assert requests_at(srv) == 0


def test_in5_a_worker_config_named_with_config_does_not_make_a_sub_a_main(servers, tmp_path):
    """3라운드 검토 Opus #2: `--config` 가 이미 있는 워커 설정을 가리켜도 그 파일이 `server.toml` 인
    것은 아니다 — 기본 자리에 서버 설정이 없으면 찾는다."""
    mine = tmp_path / "elsewhere" / "worker.toml"
    mine.parent.mkdir()
    mine.write_text("# old\n", encoding="utf-8")
    fake = Fake()
    srv = servers(fake)
    search = Search(found(srv.url))
    fake.world.search = search
    argv = ["--knock", "--yes", "--config", str(mine), "--force", "config"]
    assert go(fake, *argv) == 0, fake.text
    assert search.calls == 1 and srv.knocks
    assert mine.read_text(encoding="utf-8") != "# old\n"


@pytest.mark.parametrize("kind", ["garbage", "directory", "dangling-link"])
def test_in5_a_broken_default_server_toml_still_stops_the_search_when_config_points_elsewhere(
    servers, cfg, tmp_path, kind
):
    broken_server_toml(cfg, kind)
    mine = tmp_path / "elsewhere" / "worker.toml"
    mine.parent.mkdir()
    fake = tty(stdin=Stdin("worker"))
    srv = servers(fake)
    search = Search(found(srv.url))
    fake.world.search = search
    go(fake, "--knock", "--config", str(mine))
    assert search.calls == 0
    assert "Which role does this machine take?" in fake.err.getvalue()
    assert requests_at(srv) == 0


def test_in7_the_role_less_flow_reads_unlistable_answers_from_a_real_search_as_blocked(servers):
    """3라운드 검토 Opus #1: 진짜 `search_servers` 가 낸 「보았지만 목록에 못 냈다」 를 setup 이
    「아무도 없다」 로 읽지 않는다 — 역할 질문으로 가고 아무것도 보내지 않는다."""
    fake = tty(stdin=Stdin("worker"))
    srv = servers(fake)
    fake.world.search = lambda: run_search([answer("real", port=0)])[0]
    go(fake, "--knock")
    assert "Which role does this machine take?" in fake.err.getvalue()
    assert requests_at(srv) == 0


def test_in6_r_over_unlistable_answers_names_the_error_and_never_says_none(servers):
    """3라운드 검토 Opus #3: 다시 찾기가 막힘이면 문구에 오류 이름이 있고 None 이 찍히지 않는다."""
    fake = tty()
    srvs = three(fake, servers)
    fake.world.stdin = Stdin("r", "1")
    unlistable = run_search([answer("real", port=0)])[0]
    fake.world.search = Search(found(*(s.url for s in srvs)), unlistable)
    assert go(fake, "--knock") == 0, fake.text
    err = fake.err.getvalue()
    # M9 PR1: 사람이 알 말로 — 망이 막힌 것이 아니라 답한 서버의 주소를 쓸 수 없다
    assert (
        "a coordinator answered on this network, but its address cannot be used (EADDRNOTAVAIL)"
        " — the list is unchanged" in err
    )
    assert "cannot search this network" not in err
    assert "None" not in err


def test_in6_r_blocked_by_cut_off_answers_alone_does_not_print_none(servers):
    fake = tty()
    srvs = three(fake, servers)
    fake.world.stdin = Stdin("r", "1")
    fake.world.search = Search(
        found(*(s.url for s in srvs)), mdns.ServerSearch(found=(), error=None, dropped=2)
    )
    assert go(fake, "--knock") == 0, fake.text
    assert "None" not in fake.err.getvalue()
    assert "list is unchanged" in fake.err.getvalue()


def test_in10_by_is_not_a_coordinator_flag_and_does_not_stop_the_search(servers):
    """2라운드 검토 Opus #5: `--by` 는 클라이언트 깃발이다 — 근처 기기 탭이 클라이언트를 고를 수
    있으니 찾기를 막지 않는다."""
    fake = tty(stdin=Stdin())
    srv = servers(fake)
    search = Search(found(srv.url))
    fake.world.search = search
    assert go(fake, "--knock", "--by", "me") == 0, fake.text
    assert search.calls == 1 and srv.knocks


def test_in3_a_client_chosen_on_the_web_page_is_not_warned_about_a_lanes_flag_nobody_typed(
    servers, cfg
):
    """2라운드 검토 Opus #4: 고른 뒤 코디네이터가 client 로 정하면 우리가 넣은 레인 1 이 「쓰이지
    않는다」 는 경고로 나오면 안 된다."""
    fake = tty(stdin=Stdin())
    srv = servers(fake, kind="client")
    fake.world.search = Search(found(srv.url))
    assert go(fake, "--knock") == 0, fake.text
    assert (cfg / "client.toml").exists()
    assert "--lanes" not in fake.err.getvalue()


def test_in2_with_yes_the_refusal_names_yes_not_a_missing_terminal(servers):
    """2라운드 검토 Opus #6: 터미널에서 `--yes` 로 거절당하면 「터미널이 없다」 고 하면 틀리다."""
    fake = tty(stdin=Stdin())
    srvs = three(fake, servers)
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, "--yes") == 2, fake.text
    err = fake.err.getvalue()
    assert "--yes" in err and "no terminal" not in err


def test_in2_the_refusal_counts_the_servers_that_were_cut_off_and_says_so(servers):
    """2라운드 검토 Opus 제안 · 지시 4: 터미널 없는 거절의 목록도 잘린 수를 말하고, 한 줄뿐이어도
    복수로 말하지 않는다."""
    fake = Fake()
    srv = servers(fake)
    fake.world.search = Search(
        mdns.ServerSearch(found=tuple(found_at(srv.url)), error=None, dropped=4)
    )
    assert go(fake, "--knock") == 2, fake.text
    err = fake.err.getvalue()
    assert "4 more answered" in err
    assert "5 coordinators answered" in err
    solo = Fake()
    solo.world.search = Search(
        mdns.ServerSearch(found=tuple(found_at(srv.url)), error=None, dropped=1)
    )
    assert go(solo, "--knock") == 2
    assert "2 coordinators answered" in solo.err.getvalue()


def test_in2_a_pair_run_with_an_existing_config_stops_with_exit_1_before_the_list(servers, cfg):
    """2라운드 검토 Opus 제안: `--pair` 의 이른 파일 검사는 교환 전의 거절처럼 종료 1 이다."""
    cfg.mkdir(parents=True)
    (cfg / "worker.toml").write_text("# mine\n", encoding="utf-8")
    stdin = Stdin("1")
    fake = tty(stdin=stdin)
    srvs = three(fake, servers)
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, "--pair") == 1, fake.text
    assert stdin.reads == 0 and requests_at(*srvs) == 0


def test_in3_a_5000_digit_answer_is_asked_again(servers):
    fake = tty()
    srvs = three(fake, servers)
    before: list[int] = []
    fake.world.stdin = Stdin("9" * 5000, "1", on_read=lambda n: before.append(requests_at(*srvs)))
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, "--knock") == 0, fake.text
    assert before == [0, 0]


def test_in3_a_typed_address_with_an_upper_case_scheme_is_accepted(servers):
    fake = tty()
    srvs = three(fake, servers)
    typed = servers(fake)
    fake.world.stdin = Stdin(typed.url.replace("http://", "HTTP://"))
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, "--knock") == 0, fake.text
    assert typed.knocks and requests_at(*srvs) == 0


def test_in3_a_bad_typed_address_does_not_talk_about_a_flag_the_user_never_gave(servers):
    fake = tty()
    srvs = three(fake, servers)
    fake.world.stdin = Stdin("http://", "1")
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, "--knock") == 0, fake.text
    assert "--server must" not in fake.err.getvalue()


def test_in2_the_no_terminal_message_does_not_ask_for_a_flag_the_user_never_gave(servers):
    """검토 Sonnet 20: `--server` 를 안 준 사람에게 「--server 를 주라」 가 아니라 할 수 있는 길
    둘을 말한다."""
    fake = Fake()
    srvs = three(fake, servers)
    fake.world.search = Search(found(*(s.url for s in srvs)))
    assert go(fake, "--knock") == 2, fake.text
    err = fake.err.getvalue()
    assert "pass --server URL" not in err
    assert "--role worker --server URL" in err and "terminal" in err


def test_the_knock_help_matches_what_it_does_now():
    """검토 Opus 제안: `--knock` 도움말이 역할도 서버도 없을 때의 찾기를 말한다."""
    text = setup.build_parser().format_help()
    assert "found on this network" in text
