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
import os
import shutil
import subprocess
import tomllib
from pathlib import Path
from typing import Any

import pytest

from home_isolation import isolated_home_env, points_outside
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
        (0, None, "win32", False, "windows_unsure", None),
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
    assert "web page" not in out  # 웹이 합치기를 권하는 것은 뒤 PR 이 들어온 뒤의 일이다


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


def test_ho23_windows_that_cannot_read_its_network_asks_and_says_why(cfg):
    """M17 §4.6: 결정 585(Windows 는 메인이 될 수 없다)는 뒤집혔다. 0대라도 망 · 방화벽을 읽지
    못하면 믿지 않고 묻는다 — 이유를 말하고 기본 답은 이 컴퓨터를 메인으로 한다."""
    fake = tty(stdin=Stdin(), platform="win32")
    fake.world.search = Search(NOBODY)

    def unreadable() -> str:
        raise OSError("PowerShell could not be run")

    fake.world.network_view = unreadable
    assert go(fake) == 2, fake.text
    assert "cannot be the coordinator on Windows" not in fake.text
    assert "could not read the network state" in fake.err.getvalue()
    assert "role [coordinator-worker]" in fake.err.getvalue()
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


# ── 2라운드: 이미 설정이 있는 컴퓨터는 메인이 되지 않는다(격리 검토 1라운드) ────────

OTHER_CONFIG = "elsewhere/worker.toml"


def service(**kw: Any) -> core.RcmService:
    kw.setdefault("name", "ci.example.worker")
    kw.setdefault("file", Path("/s/ci.example.worker.plist"))
    return core.RcmService(**kw)


def arrange(
    ground: str, tmp_path: Path, cfg: Path, monkeypatch
) -> tuple[dict[str, Any], list[str]]:
    """근거마다 컴퓨터를 꾸미고 (`Fake` 에 넘길 인자, 명령줄)을 돌려준다."""
    kw: dict[str, Any] = {}
    argv: list[str] = []
    elsewhere = tmp_path / OTHER_CONFIG
    if ground == "clean":
        return kw, argv
    if ground in ("default-worker-toml", "default-client-toml"):
        cfg.mkdir(parents=True)
        name = "worker.toml" if "worker" in ground else "client.toml"
        (cfg / name).write_text("# mine\n")
    elif ground in ("dangling-worker-toml", "dangling-client-toml"):
        cfg.mkdir(parents=True)
        name = "worker.toml" if "worker" in ground else "client.toml"
        (cfg / name).symlink_to(tmp_path / "nowhere")
    elif ground == "env-token":
        monkeypatch.setenv("RCM_TOKEN", "x")
    elif ground == "env-worker-token":
        monkeypatch.setenv("RCM_WORKER_TOKEN", "x")
    elif ground == "legacy-home-client":  # XDG 가 다른 데를 가리켜도 `~/.config/rcm` 의 옛 자리
        mine = tmp_path / "home" / ".config" / "rcm" / "client.toml"
        mine.parent.mkdir(parents=True)
        mine.write_text('server = "http://127.0.0.1:1"\ntoken = "x"\n')
    elif ground == "cwd-rcm-toml":
        (tmp_path / "rcm.toml").write_text('[client]\nserver = "http://127.0.0.1:1"\n')
    elif ground == "config-target":
        elsewhere.parent.mkdir(parents=True)
        elsewhere.write_text("# a worker that is set up here\n")
        argv = ["--config", str(elsewhere)]
    elif ground == "config-target-forced":
        elsewhere.parent.mkdir(parents=True)
        elsewhere.write_text("# a worker that is set up here\n")
        argv = ["--config", str(elsewhere), "--force", "config"]
    elif ground == "service-other-label":
        kw["services"] = lambda: [service(config=elsewhere, data_dir=tmp_path / "wd")]
    elif ground == "service-unreadable":
        kw["services"] = lambda: [service(problem="setup cannot read it")]
    elif ground == "foreign-service":  # 다른 프로그램의 읽지 못한 파일 — 이 컴퓨터의 설정이 아니다
        kw["services"] = lambda: [service(name="x", warning="cannot read another program's file")]
    elif ground == "flag-pool":
        argv = ["--pool", "default"]  # 코디네이터의 풀과 같다 — 따라가도 부딪치지 않는다
    elif ground == "flag-lanes":
        argv = ["--lanes", "2"]
    elif ground == "flag-by":
        argv = ["--by", "me"]
    elif ground == "port-held":
        kw["port_in_use"] = lambda host, port: port == 8787
    elif ground == "port-unknown":
        kw["port_in_use"] = lambda host, port: None if port == 8787 else False
    elif ground == "platform-cygwin":
        kw["platform"] = "cygwin"
    elif ground == "platform-msys":
        kw["platform"] = "msys"
    elif ground == "platform-freebsd":
        kw["platform"] = "freebsd14"
    else:
        raise AssertionError(ground)
    return kw, argv


MAIN, ASKS, FOLLOWS, REFUSED = "main", "asks", "follows", "refused"

#: 근거마다 (찾기가 아무도 못 봄 → 결과, 한 대가 답함 → 결과). REFUSED 는 따라가려 해도 이미 있는
#: 워커 설정이 막는 경우다(종료 2, 아무것도 보내지 않음)
GROUNDS = [
    ("clean", MAIN, FOLLOWS),
    ("foreign-service", MAIN, FOLLOWS),
    ("default-worker-toml", ASKS, REFUSED),
    ("default-client-toml", ASKS, FOLLOWS),
    ("dangling-worker-toml", ASKS, REFUSED),
    ("dangling-client-toml", ASKS, FOLLOWS),
    ("env-token", ASKS, FOLLOWS),
    ("env-worker-token", ASKS, FOLLOWS),
    ("legacy-home-client", ASKS, FOLLOWS),
    ("cwd-rcm-toml", ASKS, ASKS),  # `./rcm.toml` 은 서버 설정으로도 읽혀 이미 메인이다
    ("config-target", ASKS, REFUSED),
    ("config-target-forced", ASKS, FOLLOWS),
    ("service-other-label", ASKS, FOLLOWS),
    ("service-unreadable", ASKS, REFUSED),
    ("flag-pool", ASKS, FOLLOWS),
    ("flag-lanes", ASKS, FOLLOWS),
    ("flag-by", ASKS, FOLLOWS),
    ("port-held", ASKS, FOLLOWS),
    ("port-unknown", ASKS, FOLLOWS),
    ("platform-cygwin", ASKS, FOLLOWS),
    ("platform-msys", ASKS, FOLLOWS),
    ("platform-freebsd", ASKS, FOLLOWS),
]
DECISIONS = [(g, "nobody", n) for g, n, _ in GROUNDS] + [(g, "one", o) for g, _, o in GROUNDS]


@pytest.mark.parametrize(("ground", "answer", "expected"), DECISIONS)
def test_ho17_the_decision_table_per_ground(
    ground, answer, expected, servers, cfg, tmp_path, monkeypatch
):
    """근거마다 (아무도 없음 · 한 대) 의 결과: 묻지 않고 메인 · 물음 · 따라감. 설정이 이미 있는
    컴퓨터(기본 자리 · env · cwd · `--config` 가 가리키는 파일 · 설치된 서비스)와 워커 · 클라이언트
    깃발과 8787 이 쓰이는 컴퓨터와 darwin · linux 가 아닌 컴퓨터는 아무도 없어도 메인이 되지
    않는다."""
    kw, argv = arrange(ground, tmp_path, cfg, monkeypatch)
    before = files_under(tmp_path)
    fake = tty(stdin=Stdin(), **kw)
    srv = servers(fake)
    fake.world.search = Search(NOBODY if answer == "nobody" else found(srv.url))
    code = go(fake, *argv)
    if expected == MAIN:
        assert code == 0, fake.text
        assert became_main(cfg)
    elif expected == ASKS:
        assert code == 2, fake.text
        assert not became_main(cfg)
        assert ROLE_QUESTION in fake.err.getvalue() or "pass --role" in fake.err.getvalue()
        assert files_under(tmp_path) == before  # 있던 파일도 그대로다
    elif expected == FOLLOWS:
        assert code == 0, fake.text
        assert srv.knocks and not became_main(cfg)
    else:
        assert expected == REFUSED
        assert code in (1, 2), fake.text  # 이미 있는 파일 · 읽지 못한 서비스가 막는다
        assert requests_at(srv) == 0 and not became_main(cfg)
        assert files_under(tmp_path) == before


def test_ho17_force_config_never_replaces_another_roles_config_with_a_main(
    tmp_path, cfg, monkeypatch
):
    kw, argv = arrange("config-target-forced", tmp_path, cfg, monkeypatch)
    fake = Fake(**kw)
    fake.world.search = Search(NOBODY)
    assert go(fake, *argv) == 2, fake.text
    assert (tmp_path / OTHER_CONFIG).read_text() == "# a worker that is set up here\n"


# ── 2라운드: 말은 쓴 뒤에만 · 둘째 찾기는 쓰기 바로 앞 ─────────────────────────


def test_ho21_the_main_is_announced_only_after_the_write_and_with_the_way_back(cfg):
    fake = Fake()
    fake.world.search = Search(NOBODY)
    assert go(fake) == 0, fake.text
    out = fake.out.getvalue()
    assert NOTHING_ANSWERED in out
    assert (cfg / "server.toml").exists()
    assert "to undo this: run the `to remove:` line" in out
    assert "web page" not in out  # 웹이 합치기를 권한다는 말은 그 PR 이 들어온 뒤의 것이다


def test_ho21_a_write_that_fails_never_claims_a_main(cfg, monkeypatch):
    def boom(plan):
        raise setup.SetupFailed("disk full")

    monkeypatch.setattr(setup, "_write", boom)
    fake = Fake()
    fake.world.search = Search(NOBODY)
    assert go(fake) == 1, fake.text
    assert NOTHING_ANSWERED not in fake.text


def test_ho21_a_failed_plan_never_claims_a_main(cfg):
    fake = Fake(find_rcm=lambda: (None, False))  # 서비스 파일을 만들 실행 파일이 없다 → 종료 1
    fake.world.search = Search(NOBODY)
    assert go(fake) == 1, fake.text
    assert NOTHING_ANSWERED not in fake.text
    assert not became_main(cfg)


def test_ho22_the_second_search_is_the_last_thing_before_the_write(cfg):
    events: list[str] = []
    searches = iter([NOBODY, NOBODY])

    def search() -> mdns.ServerSearch:
        events.append("search")
        return next(searches)

    def services() -> list:
        events.append("services")
        return []

    def port_in_use(host: str, port: int) -> bool:
        events.append("port")
        return False

    fake = Fake(services=services, port_in_use=port_in_use)
    fake.world.search = search
    assert go(fake) == 0, fake.text
    assert events.count("search") == 2
    assert events[-1] == "search"  # 계획 · 서비스 조회 · 포트 조회가 모두 그 앞이다


def test_ho22_a_coordinator_that_appears_while_the_plan_is_made_discards_the_plan(servers, cfg):
    fake = Fake()
    srv = servers(fake)
    fake.world.search = Search(NOBODY, found(srv.url))
    assert go(fake) == 0, fake.text
    assert srv.knocks and not became_main(cfg)
    assert NOTHING_ANSWERED not in fake.text


# ── 2라운드: 본 적이 있으면 뒤의 「아무도 없음」은 믿지 않는다 ───────────────────


def test_ho83_a_coordinator_seen_with_an_error_is_not_forgotten_by_a_later_nobody(servers, cfg):
    fake = Fake()
    srv = servers(fake)
    seen = mdns.ServerSearch(found=tuple(found_at(srv.url)), error="EHOSTUNREACH")
    fake.world.search = Search(seen, NOBODY)
    assert go(fake) == 2, fake.text
    assert not became_main(cfg) and requests_at(srv) == 0
    assert "answered a moment ago" in fake.err.getvalue()


def test_ho83_answers_lost_to_the_cap_count_as_seen(cfg):
    fake = Fake()
    fake.world.search = Search(mdns.ServerSearch(found=(), error=None, dropped=2), NOBODY)
    assert go(fake) == 2, fake.text
    assert not became_main(cfg)


def test_ho166_a_coordinator_seen_in_the_second_search_is_not_forgotten_either(servers, cfg):
    fake = Fake()
    srv = servers(fake)
    seen = mdns.ServerSearch(found=tuple(found_at(srv.url)), error="EHOSTUNREACH")
    fake.world.search = Search(NOBODY, seen, NOBODY)
    assert go(fake) == 2, fake.text
    assert not became_main(cfg) and requests_at(srv) == 0


def test_ho166_a_coordinator_seen_in_the_first_search_is_not_forgotten_by_the_second(servers, cfg):
    fake = Fake()
    srv = servers(fake)
    seen = mdns.ServerSearch(found=tuple(found_at(srv.url)), error="EHOSTUNREACH")
    fake.world.search = Search(seen, NOBODY, NOBODY)
    assert go(fake) == 2, fake.text
    assert not became_main(cfg)


# ── 2라운드: 플랫폼 · WSL ────────────────────────────────────────────────────


@pytest.mark.parametrize(
    ("platform", "kind"),
    [
        ("cygwin", "other_none"),
        ("msys", "other_none"),
        ("freebsd14", "other_none"),
        ("sunos5", "other_none"),
    ],
)
def test_ho23_only_darwin_and_linux_make_a_main_on_their_own(platform, kind):
    got = core.first_role_proposal(0, None, platform, False)
    assert (got.kind, got.role) == (kind, None)


@pytest.mark.parametrize("name", ["WSL_DISTRO_NAME", "WSL_INTEROP"])
def test_ho75_a_wsl_environment_variable_means_wsl_even_without_the_kernel_word(
    name, monkeypatch, cfg
):
    monkeypatch.setenv(name, "x")
    assert setup._in_wsl() is True
    fake = tty(stdin=Stdin(), platform="linux")
    fake.world.in_wsl = setup._in_wsl
    fake.world.search = Search(NOBODY)
    assert go(fake) == 2, fake.text
    assert not became_main(cfg)


def test_ho75_without_the_variables_or_the_kernel_word_it_is_not_wsl(monkeypatch):
    for name in ("WSL_DISTRO_NAME", "WSL_INTEROP"):
        monkeypatch.delenv(name, raising=False)
    assert setup._in_wsl() is False


# ── 2라운드: 신청하는 길도 막히면 다시 찾고 까닭을 말한다 ─────────────────────────


def test_ho20_a_knock_run_retries_a_blocked_search_and_says_why(cfg):
    fake = tty(stdin=Stdin())
    search = Search(BLOCKED)
    fake.world.search = search
    assert go(fake, "--knock") == 2, fake.text
    err = fake.err.getvalue()
    assert search.calls == 3
    assert fake.clock.slept == [setup.SEARCH_RETRY_SECONDS] * 2
    assert "cannot search this network: EHOSTUNREACH" in err
    assert not became_main(cfg)


def test_ho20_a_machine_with_settings_retries_a_blocked_search_too(cfg):
    cfg.mkdir(parents=True)
    (cfg / "worker.toml").write_text("# mine\n")
    fake = Fake()
    search = Search(BLOCKED)
    fake.world.search = search
    assert go(fake) == 2, fake.text
    assert search.calls == 3
    assert "cannot search this network: EHOSTUNREACH" in fake.err.getvalue()


def test_ho20_the_retry_line_of_an_unusable_address_says_so_in_plain_words():
    unusable = mdns.ServerSearch(found=(), error=mdns.UNLISTABLE_ERROR)
    fake = Fake()
    fake.world.search = Search(unusable)
    go(fake)
    retry = [ln for ln in fake.err.getvalue().splitlines() if "trying again" in ln]
    assert retry and all("its address cannot be used" in ln for ln in retry)
    assert not any("was blocked" in ln for ln in retry)


# ── 2라운드: 이미 메인인 컴퓨터에서 다시 돌리면 그렇다고 말한다 ───────────────────


def test_ho17_running_setup_again_on_a_main_says_it_already_is_one(cfg):
    cfg.mkdir(parents=True)
    (cfg / "server.toml").write_text("[server]\n# mine\n")
    fake = Fake()
    search = Search(NOBODY)
    fake.world.search = search
    assert go(fake) == 2, fake.text
    assert "already has a coordinator config" in fake.err.getvalue()
    assert search.calls == 0


# ── 2라운드: 변이가 잡아야 하는 시험을 더 세게 ────────────────────────────────


def test_ho20_the_error_with_a_listed_server_prints_the_blocked_line_not_a_list(servers, cfg):
    fake = Fake()
    srv = servers(fake)
    search = Search(mdns.ServerSearch(found=tuple(found_at(srv.url)), error="EPERM"))
    fake.world.search = search
    assert go(fake) == 2, fake.text
    err = fake.err.getvalue()
    assert "cannot search this network: EPERM" in err
    assert "coordinators answered" not in err and "coordinator answered" not in err
    assert search.calls == 3


# ── 3라운드: 되돌리는 안내를 그대로 따라 하면 된다 · 까닭을 말한다 ─────────────────────


def install_stub(tmp_path: Path) -> tuple[dict[str, str], Path]:
    """`launchctl` · `systemctl` 대역 — 부른 인자를 기록하기만 한다. (환경, 기록 파일). 이 시험은
    운영 서비스가 도는 컴퓨터에서도 돈다: 어느 줄을 치기 전에 두 이름이 대역으로 풀리는지 본다."""
    bindir = tmp_path / "stub-bin"
    bindir.mkdir()
    log = tmp_path / "launchctl.log"
    for name in ("launchctl", "systemctl"):
        tool = bindir / name
        tool.write_text(f'#!/bin/sh\necho "{name} $@" >> {log}\n')
        tool.chmod(0o755)
    env = {**isolated_home_env(tmp_path), "PATH": f"{bindir}:{os.environ['PATH']}"}
    for name in ("launchctl", "systemctl"):
        assert shutil.which(name, path=env["PATH"]) == str(bindir / name), name
    return env, log


def test_install_stub_env_keeps_off_the_real_home(tmp_path):
    # 안내 줄을 치는 셸이 진짜 홈 · XDG 폴더를 쓰지 않는다
    env, _ = install_stub(tmp_path)
    assert points_outside(env, tmp_path) == []


def sh(command: str, env: dict[str, str]) -> None:
    assert "com.remote-ci-monitor" not in command, command  # 운영 라벨은 치는 줄에 나오지 않는다
    done = subprocess.run(["sh", "-c", command], env=env, capture_output=True, text=True)
    assert done.returncode == 0, (command, done.stdout, done.stderr)


def printed(err: str, start: str) -> list[str]:
    return [ln.strip() for ln in err.splitlines() if ln.strip().startswith(start)]


def installed_services(tmp_path: Path):
    return lambda: setup.scan_services([tmp_path / "home"], os.environ)


@pytest.mark.parametrize("started", [False, True])
def test_ho21_the_undo_line_leads_back_and_a_second_run_joins_the_running_main(
    started, servers, cfg, tmp_path
):
    """안내의 글자를 그대로 대역으로 실행한다: 서비스를 켠 뒤에도 켜기 전에도 `to remove:` 줄이
    설정 · 준비된 서비스 파일 · 켜진 서비스를 치우고, 다시 돌린 setup 이 켜진 메인에 붙는다."""
    env, log = install_stub(tmp_path)
    fake = Fake(services=installed_services(tmp_path))
    fake.world.search = Search(NOBODY)
    assert go(fake, "--label", "test.rcm.undo-main") == 0, fake.text  # 운영 라벨이 아니다
    out, err = fake.out.getvalue(), fake.err.getvalue()
    undo = printed(out, "to undo this:")
    assert len(undo) == 1 and "to remove:" in undo[0], undo  # 그 아래 줄을 가리킨다
    if started:  # 안내의 `next —` 줄을 그대로 친다(mkdir · cp -n · 켜기)
        for line in printed(err, "mkdir -p") + printed(err, "cp -n") + printed(err, "cmp -s"):
            sh(line, env)
        assert "bootstrap" in log.read_text()
        assert any(p.name.endswith(".plist") for p in (tmp_path / "home").rglob("LaunchAgents/*"))
    (removal,) = printed(err, "to remove:")
    sh(removal.removeprefix("to remove:"), env)
    assert not any(name.endswith(("server.toml", ".plist")) for name in written(tmp_path))
    if started:
        assert "bootout" in log.read_text()
    # 다른 메인이 켜졌다 — 다시 돌린 setup 이 거절하지 않고 거기에 붙는다
    again = Fake(services=installed_services(tmp_path))
    srv = servers(again)
    again.world.search = Search(found(srv.url))
    assert go(again) == 0, again.text
    assert srv.knocks and (cfg / "worker.toml").exists() and not became_main(cfg)


def test_ho21_the_undo_line_names_the_removal_line_in_the_docs():
    text = (Path(__file__).resolve().parents[1] / "docs" / "operating.md").read_text("utf-8")
    assert "run the `to remove:` line that setup prints at the end" in text


REASONS = {
    "default-worker-toml": "already has a worker or client config",
    "default-client-toml": "already has a worker or client config",
    "dangling-worker-toml": "already has a worker or client config",
    "dangling-client-toml": "already has a worker or client config",
    "env-token": "client or worker setup",
    "env-worker-token": "client or worker setup",
    "legacy-home-client": "client or worker setup",
    "config-target": "--config names a file that already exists",
    "config-target-forced": "--config names a file that already exists",
    "service-other-label": "already has an rcm service",
    "service-unreadable": "already has an rcm service",
    "flag-pool": "--pool is for a worker",
    "flag-lanes": "--lanes is for a worker",
    "flag-by": "--by is for a client",
    "port-held": "port 8787 is already in use",
    "platform-cygwin": "only on macOS and Linux",
    "platform-msys": "only on macOS and Linux",
    "platform-freebsd": "only on macOS and Linux",
}
HOW_TO = "--role coordinator-worker --bind 0.0.0.0"


REASONS["port-unknown"] = "could not tell whether port 8787 is free"
#: 근거마다 조언에 있어야 하는 말 — 따라 하면 통하는 단계다
STEPS = {
    "port-held": ["--port N", "stop whatever holds the port"],
    "port-unknown": ["--port N"],
    "config-target": ["another --config path"],
    "config-target-forced": ["another --config path"],
    "service-unreadable": ["fix or remove that service file first"],
    "flag-pool": ["turn the main on and run this again"],
    "flag-lanes": ["turn the main on and run this again"],
    "flag-by": ["turn the main on and run this again"],
}


def advised_run(ground: str, kw: dict[str, Any], cfg: Path, tmp_path: Path):
    """조언대로 한 번 더 돌린다 — (Fake 인자, 명령줄, 메인이 써야 할 설정 파일)."""
    how = ["--role", "coordinator-worker", "--bind", "0.0.0.0", "--advertise"]
    if ground.startswith("port-"):
        return kw, [*how, "--port", "8788"], cfg / "server.toml"
    if ground.startswith("config-target"):
        fresh = tmp_path / "fresh" / "server.toml"
        return kw, [*how, "--config", str(fresh)], fresh
    if ground == "service-unreadable":
        return {**kw, "services": lambda: []}, how, cfg / "server.toml"
    return kw, how, cfg / "server.toml"  # 깃발 근거는 깃발을 뺀 것이다


@pytest.mark.parametrize("ground", sorted(g for g in REASONS if not g.startswith("platform-")))
def test_ho17_the_advice_for_every_ground_is_a_step_that_works(ground, cfg, tmp_path, monkeypatch):
    """조언한 단계를 그대로 하면 대역 위에서 메인이 써진다(종료 0). 포트는 `--port N`, 있는
    `--config` 는 다른 경로, 읽지 못한 서비스는 고친 뒤, 워커 깃발은 뺀 것이다."""
    kw, argv = arrange(ground, tmp_path, cfg, monkeypatch)
    fake = Fake(**kw)
    fake.world.search = Search(NOBODY)
    assert go(fake, *argv) == 2, fake.text
    for step in STEPS.get(ground, []):
        assert step in fake.text, (step, fake.text)
    kw2, argv2, written_config = advised_run(ground, kw, cfg, tmp_path)
    again = Fake(**kw2)
    again.world.search = Search(NOBODY)
    assert go(again, *argv2) == 0, again.text
    assert written_config.exists()


@pytest.mark.parametrize("ground", sorted(REASONS))
def test_ho17_every_ground_that_stops_a_first_machine_says_why_and_how(
    ground, cfg, tmp_path, monkeypatch
):
    kw, argv = arrange(ground, tmp_path, cfg, monkeypatch)
    fake = Fake(**kw)  # 터미널 없음 — 설치기와 같다
    fake.world.search = Search(NOBODY)
    assert go(fake, *argv) == 2, fake.text
    text = fake.text  # Windows 줄은 stdout 이다
    assert REASONS[ground] in text, text
    if not ground.startswith("platform-"):  # 그 플랫폼의 사람에게 이 명령은 답이 아니다
        assert "it was not made a coordinator on its own" in text and HOW_TO in text


def test_ho17_the_already_a_main_line_names_the_file_it_really_saw(cfg, tmp_path, monkeypatch):
    kw, argv = arrange("cwd-rcm-toml", tmp_path, cfg, monkeypatch)
    fake = Fake(**kw)
    fake.world.search = Search(NOBODY)
    assert go(fake, *argv) == 2, fake.text
    assert f"coordinator config ({tmp_path / 'rcm.toml'})" in fake.err.getvalue()


# ── 3라운드: 쓴 뒤의 Ctrl-C · 쓰기 바로 앞의 빈자리 · 알 수 없는 포트 · 본 것 ─────────


def test_ho21_ctrl_c_while_announcing_the_main_is_not_nothing_was_written(cfg, monkeypatch):
    def interrupted(world, plan):
        raise KeyboardInterrupt

    monkeypatch.setattr(setup, "_announce_main", interrupted)
    fake = Fake()
    fake.world.search = Search(NOBODY)
    assert go(fake) == 0, fake.text  # 파일은 이미 썼다 — 설정을 썼으면 0
    assert became_main(cfg)
    assert "files written" in fake.err.getvalue()
    assert "nothing was written" not in fake.err.getvalue()


def test_ho22_a_server_toml_that_appears_during_the_second_search_is_not_overwritten(cfg):
    fake = Fake()
    calls = []

    def search() -> mdns.ServerSearch:
        calls.append(1)
        if len(calls) == 2:  # 쓰기 바로 앞의 찾기가 도는 동안 다른 실행이 파일을 만들었다
            cfg.mkdir(parents=True, exist_ok=True)
            (cfg / "server.toml").write_text("# theirs\n")
        return NOBODY

    fake.world.search = search
    assert go(fake) == 1, fake.text
    assert (cfg / "server.toml").read_text() == "# theirs\n"
    assert "--force" in fake.err.getvalue()


def test_ho17_a_port_check_that_cannot_tell_asks_instead_of_making_a_main(cfg):
    fake = Fake(port_in_use=lambda host, port: None)
    fake.world.search = Search(NOBODY)
    assert go(fake) == 2, fake.text
    assert "could not tell whether port 8787 is free" in fake.err.getvalue()
    assert not became_main(cfg)


def test_ho83_an_answer_that_could_not_be_listed_counts_as_seen(cfg):
    unlistable = mdns.ServerSearch(found=(), error=mdns.UNLISTABLE_ERROR)
    fake = Fake()
    fake.world.search = Search(unlistable, NOBODY)
    assert go(fake) == 2, fake.text
    assert not became_main(cfg)
    assert "answered a moment ago" in fake.err.getvalue()


@pytest.mark.parametrize("flag", ["--knock", "--pair"])
def test_ho17_a_knock_or_pair_run_that_finds_nobody_says_what_was_asked_and_what_to_do(flag, cfg):
    """`--knock` · `--pair` 는 메인이 되지 않는다. 아무도 답하지 않으면 무엇을 청했고 아무도 답하지
    않았고 무엇을 하면 되는지 한 줄을 말한다(다른 근거의 까닭 줄과 같다)."""
    fake = Fake()
    fake.world.search = Search(NOBODY)
    assert go(fake, flag) == 2, fake.text
    err = fake.err.getvalue()
    assert f"{flag} asks to be connected to a coordinator, but none answered" in err, err
    assert "turn the main on and run this again, or pass --role worker --server URL" in err
    assert not became_main(cfg)
