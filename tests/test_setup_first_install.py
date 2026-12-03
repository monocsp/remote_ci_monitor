"""M9 PR1: 역할 없는 `rcm setup` 이 같은 망에서 메인을 찾고, 0대면 묻지 않고 메인이 된다
(docs/m9-workplan.md §4.1 · §7.1 의 HO17 · HO81 · HO82 · HO31 · HO21 · HO18 · HO20 · HO83 · HO75 ·
HO22 · HO23 · HO32 · HO166 · HO174 · HO177).

바깥 세계는 `test_setup_knock.Fake` 다. `World.search` 만 시험이 정한 결과를 준다(`Search` 는
부를 때마다 다음 결과를 주고 마지막 것을 되풀이한다). 막힘 뒤의 기다림은 `Fake` 의 손으로 미는
시계가 받으므로
실제로 자지 않는다. 진짜 망에 질의도 알림도 하지 않는다. 여기서 잘못되면 망에 메인이 둘 생기므로
「찾기가 실패한 것」과 「아무도 없는 것」을 가르는 갈래마다 시험이 있다.
"""

from __future__ import annotations

import errno
import tomllib
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import mdns, setup
from remote_ci_monitor.core import setup as core
from test_pick_m8 import answer, run_search
from test_setup_knock import (  # noqa: F401 — `home` 는 격리 픽스처(autouse)
    Clock,
    Fake,
    KnockServer,
    files_under,
    found_at,
    go,
    home,
)
from test_setup_pick_m8 import Search, Stdin, found, requests_at, tty

BLOCKED = mdns.ServerSearch(found=(), error="EHOSTUNREACH")
NOBODY = mdns.ServerSearch(found=(), error=None)
NOTHING_ANSWERED = (
    "no rcm coordinator answered on this network — this machine is the coordinator now"
)
NOT_ANSWERING = (
    "a coordinator that is switched off, has advertise = false, listens only on Tailscale"
)
ROLE_QUESTION = "Which role does this machine take?"


@pytest.fixture
def cfg(tmp_path) -> Path:
    return tmp_path / "xdg-config" / "rcm"


@pytest.fixture
def servers():
    made: list[KnockServer] = []

    def make(fake: Fake, **kw: Any) -> KnockServer:
        s = KnockServer(fake, **kw)
        made.append(s)
        return s

    yield make
    for s in made:
        s.close()


def server_toml(cfg: Path) -> dict[str, Any]:
    return tomllib.loads((cfg / "server.toml").read_text(encoding="utf-8"))


def written(tmp_path: Path) -> list[str]:
    """setup 이 쓴 파일 — 설정 폴더 · 데이터 폴더 · 서비스 폴더 어디든."""
    return files_under(tmp_path)


def became_main(cfg: Path) -> bool:
    return (cfg / "server.toml").exists()


# ── 순수 판정 ────────────────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("found_count", "error", "platform", "in_wsl", "kind", "role"),
    [
        (0, None, "darwin", False, "none_seen", "coordinator-worker"),
        (0, None, "linux", False, "none_seen", "coordinator-worker"),
        (0, None, "linux", True, "wsl_unknown", None),
        (0, None, "win32", False, "windows_none", None),
        (0, "EHOSTUNREACH", "darwin", False, "blocked", None),
        (3, "EPERM", "darwin", False, "blocked", None),  # 찾은 것이 있어도 막힘이 이긴다
        (0, "EHOSTUNREACH", "linux", True, "blocked", None),
        (1, None, "darwin", False, "one", "worker"),
        (2, None, "linux", False, "several", "worker"),
        (1, None, "win32", False, "one", "worker"),
    ],
)
def test_ho17_first_role_proposal_table(found_count, error, platform, in_wsl, kind, role):
    got = core.first_role_proposal(found_count, error, platform, in_wsl)
    assert (got.kind, got.role) == (kind, role)


# ── 0대면 묻지 않고 메인 ─────────────────────────────────────────────────────


def test_ho17_a_plain_setup_that_finds_nobody_writes_a_coordinator_config(cfg, tmp_path):
    fake = Fake()
    fake.world.search = Search(NOBODY)
    assert go(fake) == 0, fake.text
    doc = server_toml(cfg)
    assert doc["server"]["lanes"] == 1
    assert not (cfg / "worker.toml").exists()
    assert not any(name.endswith("pair.key") for name in written(tmp_path))


def test_ho81_the_first_machine_is_never_asked_anything(cfg):
    stdin = Stdin()
    fake = tty(stdin=stdin)
    fake.world.search = Search(NOBODY)
    assert go(fake) == 0, fake.text
    assert stdin.reads == 0
    assert ROLE_QUESTION not in fake.err.getvalue()
    assert became_main(cfg)


def test_ho82_without_a_terminal_the_first_machine_still_becomes_the_main(cfg):
    fake = Fake()  # interactive 아님
    fake.world.search = Search(NOBODY)
    assert go(fake) == 0, fake.text
    assert became_main(cfg)


def test_ho82_yes_in_a_terminal_is_the_same_as_no_terminal(cfg):
    fake = tty(stdin=Stdin())
    fake.world.search = Search(NOBODY)
    assert go(fake, "--yes") == 0, fake.text
    assert became_main(cfg)


def test_ho31_the_auto_main_listens_on_every_address_and_advertises(cfg):
    fake = Fake(addresses=lambda: ["192.168.77.20", "100.101.102.103"])
    fake.world.search = Search(NOBODY)
    assert go(fake) == 0, fake.text
    doc = server_toml(cfg)
    assert doc["server"]["bind"] == "0.0.0.0"
    assert doc["server"]["advertise"] is True


def test_ho21_the_first_machine_says_who_does_not_answer(cfg):
    fake = Fake()
    fake.world.search = Search(NOBODY)
    assert go(fake) == 0, fake.text
    out = fake.out.getvalue()
    assert NOTHING_ANSWERED in out
    assert NOT_ANSWERING in out
    assert "if one shows up later, the web page offers to join it" in out


# ── 한 대면 그 메인에 knock(터미널이 없어도) ──────────────────────────────────


def test_ho18_one_coordinator_found_means_no_server_toml_and_no_data_dir(servers, cfg, tmp_path):
    fake = tty(stdin=Stdin())
    srv = servers(fake)
    fake.world.search = Search(found(srv.url))
    assert go(fake) == 0, fake.text
    assert not became_main(cfg)
    assert (cfg / "worker.toml").exists()
    assert not (tmp_path / "home" / ".local" / "share" / "rcm").exists()
    assert not any("rcm.sqlite3" in name for name in written(tmp_path))


def test_ho174_without_a_terminal_one_coordinator_is_knocked_at_exactly_once(servers, cfg):
    fake = Fake()  # interactive 아님
    srv = servers(fake)
    other = servers(fake)
    fake.world.search = Search(found(srv.url))
    code = go(fake)
    assert code != 2, fake.text
    assert code == 0, fake.text
    assert len(srv.knocks) >= 1 and len({k["knock_secret"] for k in srv.knocks}) == 1
    assert requests_at(other) == 0
    assert fake.code() is not None  # 코드는 stdout 이다
    assert not became_main(cfg)


def test_ho174_yes_in_a_terminal_also_knocks_at_the_one_found(servers, cfg):
    fake = tty(stdin=Stdin())
    srv = servers(fake)
    fake.world.search = Search(found(srv.url))
    assert go(fake, "--yes") == 0, fake.text
    assert srv.knocks and not became_main(cfg)


def test_ho174_several_without_a_terminal_is_still_exit_2_and_nothing_is_sent(servers, cfg):
    fake = Fake()
    a, b = servers(fake), servers(fake)
    fake.world.search = Search(found(a.url, b.url))
    assert go(fake) == 2, fake.text
    assert requests_at(a, b) == 0
    assert not became_main(cfg) and files_under(cfg.parent) == []


# ── 막힘은 「없다」가 아니다 ──────────────────────────────────────────────────


def test_ho20_a_blocked_search_three_times_asks_the_role_with_no_default(cfg):
    fake = tty(stdin=Stdin())
    search = Search(BLOCKED)
    fake.world.search = search
    assert go(fake) == 2, fake.text
    err = fake.err.getvalue()
    assert "cannot search this network: EHOSTUNREACH" in err
    assert ROLE_QUESTION in err
    assert "role: " in err and "role [" not in err  # 기본 답이 없다
    assert search.calls == 3
    assert fake.clock.slept == [setup.SEARCH_RETRY_SECONDS, setup.SEARCH_RETRY_SECONDS]
    assert not became_main(cfg)


def test_ho20_on_macos_the_local_network_hint_follows_the_blocked_line():
    fake = tty(stdin=Stdin())
    fake.world.search = Search(BLOCKED)
    go(fake)
    assert mdns.LOCAL_NETWORK_HINT in fake.err.getvalue()


def test_ho20_on_linux_there_is_no_macos_hint():
    fake = tty(stdin=Stdin(), platform="linux")
    fake.world.search = Search(BLOCKED)
    go(fake)
    assert "cannot search this network: EHOSTUNREACH" in fake.err.getvalue()
    assert mdns.LOCAL_NETWORK_HINT not in fake.err.getvalue()


def test_ho20_blocked_without_a_terminal_is_exit_2_after_three_searches(cfg):
    fake = Fake()
    search = Search(BLOCKED)
    fake.world.search = search
    assert go(fake) == 2, fake.text
    assert search.calls == 3
    assert "cannot search this network: EHOSTUNREACH" in fake.err.getvalue()
    assert not became_main(cfg) and files_under(cfg.parent) == []


def test_ho20_an_error_with_something_found_is_blocked_not_a_main(servers, cfg):
    fake = Fake()
    srv = servers(fake)
    fake.world.search = Search(mdns.ServerSearch(found=tuple(found_at(srv.url)), error="EPERM"))
    assert go(fake) == 2, fake.text
    assert not became_main(cfg) and requests_at(srv) == 0


def test_ho20_cut_off_answers_alone_are_never_nobody(cfg):
    fake = Fake()
    fake.world.search = Search(mdns.ServerSearch(found=(), error=None, dropped=2))
    assert go(fake) == 2, fake.text
    assert not became_main(cfg)


def test_ho20_answers_seen_but_none_listable_are_never_nobody(cfg):
    fake = Fake()
    fake.world.search = lambda: run_search([answer("real", port=0)])[0]
    assert go(fake) == 2, fake.text
    assert not became_main(cfg)
    assert "EADDRNOTAVAIL" in fake.err.getvalue()


def test_ho20_a_world_search_that_raises_is_blocked_not_a_main(cfg):
    def boom() -> mdns.ServerSearch:
        raise OSError(errno.EMFILE, "Too many open files")

    fake = Fake()
    fake.world.search = boom
    assert go(fake) == 2, fake.text
    assert not became_main(cfg)


def test_ho83_a_block_that_clears_on_the_retry_and_stays_empty_makes_the_main(cfg):
    stdin = Stdin()
    fake = tty(stdin=stdin)
    search = Search(BLOCKED, NOBODY, NOBODY)
    fake.world.search = search
    assert go(fake) == 0, fake.text
    assert stdin.reads == 0 and ROLE_QUESTION not in fake.err.getvalue()
    assert search.calls == 3  # 막힘 · 다시 찾기 · 쓰기 직전
    assert fake.clock.slept == [setup.SEARCH_RETRY_SECONDS]
    assert became_main(cfg)


def test_ho83_a_retry_that_finds_one_coordinator_goes_the_one_way(servers, cfg):
    fake = Fake()
    srv = servers(fake)
    fake.world.search = Search(BLOCKED, found(srv.url))
    assert go(fake) == 0, fake.text
    assert srv.knocks and not became_main(cfg)


# ── WSL · Windows ────────────────────────────────────────────────────────────


def test_ho75_inside_wsl_a_search_that_finds_nobody_asks_the_role(cfg):
    fake = tty(stdin=Stdin(), in_wsl=lambda: True, platform="linux")
    fake.world.search = Search(NOBODY)
    assert go(fake) == 2, fake.text
    err = fake.err.getvalue()
    assert ROLE_QUESTION in err and "role: " in err and "role [" not in err
    assert "inside WSL the search may not reach this network" in err
    assert not became_main(cfg)


def test_ho75_inside_wsl_without_a_terminal_is_exit_2(cfg):
    fake = Fake(in_wsl=lambda: True, platform="linux")
    fake.world.search = Search(NOBODY)
    assert go(fake) == 2, fake.text
    assert not became_main(cfg) and files_under(cfg.parent) == []


def test_ho23_windows_cannot_be_the_main_and_says_so_on_stdout(cfg):
    fake = tty(stdin=Stdin(), platform="win32")
    fake.world.search = Search(NOBODY)
    assert go(fake) == 2, fake.text
    assert "this machine cannot be the coordinator on Windows" in fake.out.getvalue()
    assert not became_main(cfg)


# ── 쓰기 직전에 다시 찾는다 ───────────────────────────────────────────────────


def test_ho22_a_coordinator_that_appears_before_the_write_stops_the_main(servers, cfg):
    fake = Fake(clock=Clock(interrupt_at=1.0))
    fake.world.search = Search(NOBODY, found("http://127.0.0.1:1"))
    assert go(fake) == 130, fake.text  # 한 대 길의 기다림을 시계가 끊는다
    assert (
        "a coordinator appeared on this network: coord-0 http://127.0.0.1:1" in fake.err.getvalue()
    )
    assert files_under(cfg.parent) == []  # server.toml 도 서비스 파일도 없다


def test_ho22_the_coordinator_that_appeared_is_the_one_knocked_at(servers, cfg):
    fake = Fake()
    srv = servers(fake)
    search = Search(NOBODY, found(srv.url))
    fake.world.search = search
    assert go(fake) == 0, fake.text
    assert search.calls == 2
    assert srv.knocks and not became_main(cfg)


def test_ho22_two_that_appear_before_the_write_are_exit_2_without_a_main(servers, cfg):
    fake = Fake()
    a, b = servers(fake), servers(fake)
    fake.world.search = Search(NOBODY, found(a.url, b.url))
    assert go(fake) == 2, fake.text
    err = fake.err.getvalue()
    assert err.count("a coordinator appeared on this network:") >= 1
    assert requests_at(a, b) == 0 and files_under(cfg.parent) == []


def test_ho166_a_second_search_blocked_three_times_never_writes_the_main(cfg):
    stdin = Stdin()
    fake = tty(stdin=stdin)
    search = Search(NOBODY, BLOCKED)
    fake.world.search = search
    assert go(fake) == 2, fake.text
    assert search.calls == 4  # 첫 찾기 · 쓰기 직전 찾기 셋(막힘)
    assert ROLE_QUESTION in fake.err.getvalue()
    assert "cannot search this network: EHOSTUNREACH" in fake.err.getvalue()
    assert not became_main(cfg) and files_under(cfg.parent) == []


def test_ho166_a_second_search_blocked_without_a_terminal_is_exit_2(cfg):
    fake = Fake()
    fake.world.search = Search(NOBODY, BLOCKED)
    assert go(fake) == 2, fake.text
    assert not became_main(cfg) and files_under(cfg.parent) == []


# ── 역할 질문의 글 ───────────────────────────────────────────────────────────


def test_ho177_the_role_question_says_main_and_sub():
    fake = tty(stdin=Stdin())
    fake.world.search = Search(BLOCKED)
    go(fake)
    err = fake.err.getvalue()
    assert "coordinator-worker — the main — hands out the work and also runs jobs" in err
    assert "worker — a sub — runs the jobs the main hands it" in err
    assert "client — sends jobs and reads their results" in err
    assert "coordinator — queues jobs and hands them to other machines; runs none itself" in err


# ── 역할이 있으면 찾지 않는다 · 이미 설정이 있으면 메인이 되지 않는다 ───────────


@pytest.mark.parametrize(
    "argv",
    [
        ["--role", "worker", "--server", "http://127.0.0.1:9", "--pool", "p", "--lanes", "1"],
        ["--role", "coordinator-worker", "--bind", "0.0.0.0", "--advertise"],
        ["--role", "client", "--server", "http://127.0.0.1:9"],
    ],
)
def test_ho32_a_given_role_never_searches(argv):
    fake = Fake()
    search = Search(NOBODY)
    fake.world.search = search
    go(fake, *argv, "--yes")
    assert search.calls == 0


def test_ho17_a_computer_that_is_already_a_main_is_not_searched_or_rewritten(cfg):
    cfg.mkdir(parents=True)
    (cfg / "server.toml").write_text("[server]\n# mine\n", encoding="utf-8")
    fake = Fake()
    search = Search(NOBODY)
    fake.world.search = search
    assert go(fake) == 2, fake.text
    assert search.calls == 0
    assert (cfg / "server.toml").read_text(encoding="utf-8") == "[server]\n# mine\n"


def test_ho17_a_computer_with_a_worker_config_does_not_silently_become_a_main(cfg):
    cfg.mkdir(parents=True)
    (cfg / "worker.toml").write_text("# mine\n", encoding="utf-8")
    fake = Fake()
    search = Search(NOBODY)
    fake.world.search = search
    assert go(fake) == 2, fake.text
    assert not became_main(cfg)
    assert (cfg / "worker.toml").read_text(encoding="utf-8") == "# mine\n"


def test_ho17_knock_without_a_role_is_never_turned_into_a_main(cfg):
    fake = tty(stdin=Stdin())
    fake.world.search = Search(NOBODY)
    assert go(fake, "--knock") == 2, fake.text
    assert ROLE_QUESTION in fake.err.getvalue()
    assert not became_main(cfg)


def test_ho17_a_coordinator_only_flag_keeps_the_role_question(cfg):
    fake = tty(stdin=Stdin())
    search = Search(NOBODY)
    fake.world.search = search
    assert go(fake, "--port", "8800") == 2, fake.text
    assert search.calls == 0 and ROLE_QUESTION in fake.err.getvalue()
