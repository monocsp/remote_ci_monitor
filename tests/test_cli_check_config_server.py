"""`rcm check --config <server.toml>` 은 그 서버 설정의 서버를 점검한다(결정 2A, 2026-12-01).

설치 시험 B(같은 Mac, 시험 서버 `bind = "127.0.0.1"` · `advertise = false`, 클라이언트 설정과
`RCM_SERVER` 없음)에서 `rcm check --config <시험 server.toml>` 이 시험 서버가 아니라 mDNS 로
찾은 같은 망의 운영 서버를 점검했다. 문서(`docs/configuration.md`)는 `--config` 가 그 서버
파일을 점검한다고 말한다.

수용 줄:
- CK1 클라이언트 설정 · `RCM_SERVER` 없이 `rcm check --config <server.toml>`(bind 127.0.0.1,
  port P)이 `http://127.0.0.1:P` 를 점검하고 mDNS 를 부르지 않는다(가짜 탐지가 다른 서버를
  돌려줘도). 따라가기(`_follow_first`)도 찾지 않는다.
- CK2 bind `0.0.0.0` 이면 루프백으로 점검한다(`::` 이면 `[::1]`).
- CK3 `--server`(또는 `RCM_SERVER` · 클라이언트 설정)를 주면 그것을 쓰고, 그 포트가 `--config`
  의 포트와 다르면 경고 한 줄(어느 설정의 어느 포트인지, 주소 · 토큰 없이).
- CK4 `--config` 없이 클라이언트 설정도 없으면 지금처럼 mDNS 로 찾는다(회귀 없음).

실제 LAN 은 없다 — `cli.discover` 를 가짜로 바꾼다. 서버는 test_server.Server(127.0.0.1, 임의
포트)다. 운영 포트 8787 은 쓰지 않는다(conftest 가 막는다).
"""

from __future__ import annotations

import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from remote_ci_monitor import cli, follow
from test_cli_discover import FakeDiscover, client_toml, found, found_lines, row, run
from test_pairing_client import Coordinator, Recorder, impostor_hello
from test_server import Server

#: 가짜 탐지가 돌려주는 「다른 서버」 — 닫힌 포트라 붙으면 server 행이 FAIL 이 된다
GHOST_PORT = 9


@pytest.fixture
def home(monkeypatch, tmp_path) -> Path:
    """HOME · cwd 를 tmp 로, RCM_* · XDG_CONFIG_HOME 없이 — 클라이언트 설정이 없는 머신."""
    h = tmp_path / "home"
    h.mkdir()
    cwd = tmp_path / "cwd"
    cwd.mkdir()
    monkeypatch.chdir(cwd)
    monkeypatch.setenv("HOME", str(h))
    for var in ("XDG_CONFIG_HOME", "RCM_LABEL", "RCM_SERVER", "RCM_TOKEN", "RCM_CONFIG"):
        monkeypatch.delenv(var, raising=False)
    return h


@pytest.fixture
def srv(tmp_path):
    s = Server(tmp_path, workers=False)
    yield s
    s.close()


@pytest.fixture
def ghost(monkeypatch) -> FakeDiscover:
    """같은 망에 다른 서버가 하나 보이는 탐지 — 부르면 그 서버를 쓰게 된다."""
    rec = FakeDiscover((found("prod", "127.0.0.1", GHOST_PORT),))
    monkeypatch.setattr(cli, "discover", rec)
    return rec


def server_toml(tmp_path: Path, *, bind: str, port: int) -> Path:
    data = tmp_path / "test-data"
    p = tmp_path / "server.toml"
    p.write_text(
        f'[server]\nbind = "{bind}"\nport = {port}\ndata_dir = "{data}"\nadvertise = false\n'
    )
    return p


def test_ck1_check_config_checks_its_own_server_and_does_not_discover(
    srv, home, ghost, tmp_path, monkeypatch, capsys
):
    # CK1
    monkeypatch.setenv("RCM_TOKEN", srv.tokens["alice"])
    cfg = server_toml(tmp_path, bind="127.0.0.1", port=srv.port)
    code, out, err = run(capsys, ["check", "--config", str(cfg)])
    assert row(out, "server") is not None, out + err
    status, detail = row(out, "server")
    assert status == "ok" and detail.startswith(f"http://127.0.0.1:{srv.port} "), out
    assert "found on this network" not in out and found_lines(err) == [], out + err
    # 토큰이 있어도 A7 거절이 아니다 — 토큰 행은 그 시험 서버의 whoami 이름을 말한다
    assert row(out, "token") == ("ok", "alice-laptop"), out
    assert not ghost.called


def test_ck1_check_config_without_a_token_still_names_its_server(
    srv, home, ghost, tmp_path, capsys
):
    # CK1 — 토큰 없는 첫 설치: server 행은 그 서버, token 행은 오늘의 안내
    cfg = server_toml(tmp_path, bind="127.0.0.1", port=srv.port)
    code, out, err = run(capsys, ["check", "--config", str(cfg)])
    status, detail = row(out, "server")
    assert status == "ok" and detail.startswith(f"http://127.0.0.1:{srv.port} "), out
    assert row(out, "token")[0] == "FAIL", out
    assert code == 1
    assert not ghost.called


def test_ck1_the_follow_step_does_not_discover_for_check_config(
    srv, home, tmp_path, monkeypatch, capsys
):
    # CK1 — 콘솔 진입(`main()`)은 argparse 전에 따라가기가 서버를 정한다. 거기서도 찾지 않는다
    rec = FakeDiscover((found("prod", "127.0.0.1", GHOST_PORT),))
    monkeypatch.setattr(cli, "discover", rec)
    monkeypatch.setattr(follow, "install_kind", lambda: "wheel")
    cfg = server_toml(tmp_path, bind="127.0.0.1", port=srv.port)
    monkeypatch.setattr(sys, "argv", ["rcm", "check", "--config", str(cfg)])
    execs: list[str] = []

    def no_exec(path: str, *_: object) -> None:
        execs.append(path)
        raise AssertionError("must not exec")

    cli._main(None, follow_enabled=True, execve=no_exec)
    cap = capsys.readouterr()
    status, detail = row(cap.out, "server")
    assert status == "ok" and detail.startswith(f"http://127.0.0.1:{srv.port} "), cap.out
    assert not rec.called and found_lines(cap.err) == [], cap.err
    assert execs == []


def test_ck1_prescan_reads_the_config_of_check():
    # CK1 — 따라가기의 훑기가 `check --config` 의 값을 본다(줄인 이름 · `=` 꼴도)
    opts = cli._parser_options(cli.build_parser())
    assert follow.prescan(["check", "--config", "s.toml"], options=opts).check_config == "s.toml"
    assert follow.prescan(["check", "--conf=s.toml"], options=opts).check_config == "s.toml"
    assert follow.prescan(["check"], options=opts).check_config is None
    gc = follow.prescan(["gc", "--config", "s.toml"], options=opts)
    assert gc.has_gc_config and gc.check_config is None


def test_ck2_an_any_address_bind_is_checked_on_loopback(srv, home, ghost, tmp_path, capsys):
    # CK2
    cfg = server_toml(tmp_path, bind="0.0.0.0", port=srv.port)
    code, out, err = run(capsys, ["check", "--config", str(cfg)])
    status, detail = row(out, "server")
    assert status == "ok" and detail.startswith(f"http://127.0.0.1:{srv.port} "), out
    assert not ghost.called


@pytest.mark.parametrize(
    ("bind", "url"),
    [
        ("0.0.0.0", "http://127.0.0.1:8790"),
        ("", "http://127.0.0.1:8790"),
        ("::", "http://[::1]:8790"),
        ("[::]", "http://[::1]:8790"),
        ("127.0.0.1", "http://127.0.0.1:8790"),
        ("192.168.0.5", "http://192.168.0.5:8790"),
        ("fe80::1", "http://[fe80::1]:8790"),
    ],
)
def test_ck2_the_address_of_a_server_config(bind: str, url: str):
    # CK2
    assert cli._config_server_url(SimpleNamespace(bind=bind, port=8790)) == url


@pytest.mark.parametrize("how", ["flag", "env", "client"])
def test_ck3_a_given_server_wins_and_a_different_port_is_warned(
    srv, home, ghost, tmp_path, monkeypatch, capsys, how: str
):
    # CK3
    other = srv.port + 1 if srv.port < 65535 else srv.port - 1
    cfg = server_toml(tmp_path, bind="127.0.0.1", port=other)
    url = f"http://127.0.0.1:{srv.port}"
    argv = ["check", "--config", str(cfg)]
    source = {"flag": "--server", "env": "RCM_SERVER"}.get(how, "")
    if how == "flag":
        argv += ["--server", url]
    elif how == "env":
        monkeypatch.setenv("RCM_SERVER", url)
    else:
        source = str(client_toml(home, f'server = "{url}"\n'))
    monkeypatch.setenv("RCM_TOKEN", srv.tokens["alice"])
    code, out, err = run(capsys, argv)
    status, detail = row(out, "server")
    assert status == "ok" and detail.startswith(f"{url} "), out
    warned = [ln for ln in out.splitlines() if ln.startswith("warn  server config ")]
    assert len(warned) == 1, out
    line = warned[0]
    assert f"port {other} in {cfg}" in line and f"port {srv.port} (from {source})" in line, line
    assert srv.tokens["alice"] not in out + err
    assert code == 0, out + err  # 경고는 실패가 아니다
    assert not ghost.called


def test_ck3_the_same_port_says_nothing(srv, home, ghost, tmp_path, monkeypatch, capsys):
    # CK3
    cfg = server_toml(tmp_path, bind="127.0.0.1", port=srv.port)
    monkeypatch.setenv("RCM_TOKEN", srv.tokens["alice"])
    code, out, err = run(
        capsys, ["check", "--config", str(cfg), "--server", f"http://127.0.0.1:{srv.port}"]
    )
    assert row(out, "server")[0] == "ok", out
    assert row(out, "server config") is None, out


def test_ck4_without_config_or_client_config_it_still_discovers(srv, home, monkeypatch, capsys):
    # CK4
    rec = FakeDiscover((found("macmini", "127.0.0.1", srv.port),))
    monkeypatch.setattr(cli, "discover", rec)
    code, out, err = run(capsys, ["check"])
    status, detail = row(out, "server")
    assert status == "ok" and detail.endswith("(found on this network)"), out
    assert rec.called


def test_ck1_an_unreadable_config_does_not_fall_back_to_discovery(home, ghost, tmp_path, capsys):
    # CK1 — 이름 지은 서버 설정을 못 읽어도 같은 망의 다른 서버를 점검하지 않는다
    cfg = tmp_path / "server.toml"
    cfg.write_text("[server]\nport = 'not a number'\n")
    code, out, err = run(capsys, ["check", "--config", str(cfg)])
    assert code == 1, out + err
    assert row(out, "server config")[0] == "FAIL", out
    status, detail = row(out, "server")
    assert status == "warn" and "skipped" in detail, out
    assert not ghost.called


# ── A7 과 토큰 경로 · 짝지은 클라이언트 · 명시한 auto (P3 r1, 2026-12-01) ─────────────────


@pytest.fixture
def rec():
    r = Recorder()
    yield r
    r.close()


def rec_port(r: Recorder) -> int:
    return int(r.url.rsplit(":", 1)[1])


def test_ck1_an_unpaired_token_goes_only_to_the_config_server(
    srv, home, rec, tmp_path, monkeypatch, capsys
):
    # CK1 — A7 은 탐지로 찾은 서버에 토큰을 보내지 않으려는 규칙이다. `--config` 가 가리키는
    # 서버는 사용자 자신의 주소라 A7 이 아니다: 토큰은 설정 서버에만 가고, 탐지 대역(같은 망의
    # 다른 서버)은 요청을 하나도 받지 않는다
    disc = FakeDiscover((found("prod", "127.0.0.1", rec_port(rec)),))
    monkeypatch.setattr(cli, "discover", disc)
    monkeypatch.setenv("RCM_TOKEN", srv.tokens["alice"])
    cfg = server_toml(tmp_path, bind="127.0.0.1", port=srv.port)
    code, out, err = run(capsys, ["check", "--config", str(cfg)])
    assert row(out, "token") == ("ok", "alice-laptop"), out + err
    assert cli.A7_UNPAIRED_AUTO_CLIENT not in out + err
    assert disc.calls == [] and rec.seen == [], out + err


@pytest.mark.parametrize("server_key", ["", 'server = "auto"\n'], ids=["none", "auto"])
def test_ck1_a_paired_client_proves_the_config_server_before_any_token(
    home, rec, ghost, tmp_path, capsys, server_key: str
):
    # CK1 — 짝지은 클라이언트(`pair_secret`)는 설정 서버에도 hello 로 신원을 먼저 본다. 다른
    # `pair.key` 의 서버면 server identity 가 FAIL 이고 토큰 행 전에 멈춘다(토큰이 가지 않는다)
    coord = Coordinator()
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    text = f'{server_key}token = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n'
    client_toml(home, text).chmod(0o600)
    cfg = server_toml(tmp_path, bind="127.0.0.1", port=rec_port(rec))
    code, out, err = run(capsys, ["check", "--config", str(cfg)])
    assert code == 1, out + err
    assert row(out, "server identity")[0] == "FAIL", out + err
    assert row(out, "token") == ("warn", "— skipped: server not verified"), out
    assert rec.paths() and rec.paths()[0] == "POST /pair/hello", rec.paths()
    assert rec.with_authorization() == [], rec.paths()
    assert not ghost.called


def test_ck1_a_paired_client_meets_its_own_config_server_hello_first(
    home, rec, ghost, tmp_path, capsys
):
    # CK1 — 같은 `pair.key` 의 설정 서버면 hello 가 맨 먼저이고, 토큰은 그 뒤에만 간다
    coord = Coordinator()
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    text = f'token = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n'
    client_toml(home, text).chmod(0o600)
    cfg = server_toml(tmp_path, bind="127.0.0.1", port=rec_port(rec))
    code, out, err = run(capsys, ["check", "--config", str(cfg)])
    assert row(out, "server identity")[0] == "ok", out + err
    assert rec.paths()[0] == "POST /pair/hello", rec.paths()
    assert rec.with_authorization(), rec.paths()  # 확인한 뒤의 토큰 요청은 설정 서버로 간다
    assert not ghost.called


@pytest.mark.parametrize("how", ["flag", "env"])
def test_ck4_an_explicit_auto_still_discovers_with_check_config(
    srv, home, tmp_path, monkeypatch, capsys, how: str
):
    # CK4 — `--server auto` · `RCM_SERVER=auto` 는 탐지를 원한 것이다. 설정 서버로 바꾸지 않는다
    disc = FakeDiscover((found("macmini", "127.0.0.1", srv.port),))
    monkeypatch.setattr(cli, "discover", disc)
    other = srv.port + 1 if srv.port < 65535 else srv.port - 1
    cfg = server_toml(tmp_path, bind="127.0.0.1", port=other)
    argv = ["check", "--config", str(cfg)]
    if how == "flag":
        argv += ["--server", "auto"]
    else:
        monkeypatch.setenv("RCM_SERVER", "auto")
    code, out, err = run(capsys, argv)
    status, detail = row(out, "server")
    assert status == "ok" and detail.startswith(f"http://127.0.0.1:{srv.port} "), out
    assert detail.endswith("(found on this network)"), out
    assert disc.called
    # 찾은 서버의 포트가 설정의 포트와 다르면 CK3 의 경고가 그 auto 를 출처로 말한다
    source = "--server auto" if how == "flag" else "RCM_SERVER=auto"
    warned = [ln for ln in out.splitlines() if ln.startswith("warn  server config ")]
    assert len(warned) == 1 and f"port {srv.port} (from {source})" in warned[0], out


@pytest.mark.parametrize("how", ["flag", "env"])
def test_ck4_an_explicit_auto_with_an_unpaired_token_is_refused_by_a7(
    srv, home, ghost, tmp_path, monkeypatch, capsys, how: str
):
    # CK4 — 명시한 auto 는 지금의 탐지 길이다. 짝짓지 않은 토큰이면 A7 이 찾기 전에 거절한다
    monkeypatch.setenv("RCM_TOKEN", srv.tokens["alice"])
    cfg = server_toml(tmp_path, bind="127.0.0.1", port=srv.port)
    argv = ["check", "--config", str(cfg)]
    if how == "flag":
        argv += ["--server", "AUTO"]
    else:
        monkeypatch.setenv("RCM_SERVER", "auto")
    code, out, err = run(capsys, argv)
    assert code == 1, out + err
    assert row(out, "server") == ("FAIL", cli.A7_UNPAIRED_AUTO_CLIENT), out
    assert row(out, "token") is None, out
    assert not ghost.called


def test_ck4_the_follow_step_discovers_for_an_explicit_auto(srv, home, tmp_path, monkeypatch):
    # CK4 — 따라가기도 명시한 auto 면 지금처럼 찾는다(토큰이 없으니 따라가지는 않는다, A8)
    disc = FakeDiscover((found("macmini", "127.0.0.1", srv.port),))
    monkeypatch.setattr(cli, "discover", disc)
    monkeypatch.setattr(cli, "_DISCOVERY", None)
    monkeypatch.setattr(follow, "install_kind", lambda: "wheel")
    cfg = server_toml(tmp_path, bind="127.0.0.1", port=srv.port)
    argv = ["rcm", "check", "--config", str(cfg), "--server", "auto"]
    monkeypatch.setattr(sys, "argv", argv)

    def no_exec(path: str, *_: object) -> None:
        raise AssertionError("must not exec")

    assert cli._follow_first(no_exec) is None
    assert disc.called
