"""M5t-c PR4: `rcm pair` — 코디네이터에서 짝짓기 창을 열고 기다리고 닫는다(docs/m5tc-workplan.md
§4.4 · §4.6 · §7).

서버는 둘이다. 진짜 서버는 `test_pairing_server.PairServer`(in-process HTTP, 주입
시계)이고, 옛 서버 · 위장 서버 · 응답을 고른 서버는 `test_pairing_client.Recorder` 다.
기다리는 루프는 `cli._pair_sleep` · `cli._pair_mono` 를 갈아 끼운 가짜 시계로 돈다. 잠
하나가 서버 시계와 단조 시계를 함께 밀고, 그 자리에서 시험의 다음 일(교환 · 재시작 · 정지 ·
Ctrl-C)을 한다. 진짜 잠은 없다.

코드 · 토큰 · `pair_secret` 은 실행 중에 만든다(§8 — 커밋하는 64자 hex 리터럴은 없다).
"""

from __future__ import annotations

import errno
import http.client
import io
import os
import re
import secrets
import signal
import socket
import sqlite3
import ssl
import sys
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import cli
from remote_ci_monitor import pairing as pairing_mod
from remote_ci_monitor.core import pairing as cp
from test_pairing_client import Coordinator, Recorder, impostor_hello, jbody
from test_pairing_server import PairServer

ADMIN_PLAIN = "the pairing code and the admin token cross this network in plain text"
SECRET_PLAIN = "the token and the pairing secret cross this network in plain text"
NAME_URL = "a name URL cannot stop a relay on this network"
RESTARTED = "the server restarted — whether the window was used is unknown; check rcm token list"
CONTROL = re.compile(r"[\x00-\x08\x0b-\x1f\x7f\x80-\x9f]")


def new_code() -> str:
    return "".join(secrets.choice(cp.PAIR_CODE_ALPHABET) for _ in range(cp.PAIR_CODE_LENGTH))


class Waiter:
    """`rcm pair` 의 잠. 부를 때마다 서버 시계와 단조 시계를 그만큼 밀고, `steps` 의 그 차례 일을
    한다. 일이 없으면 그냥 지나간다. `calls` 는 받은 잠(초)의 목록이다."""

    def __init__(self, server: PairServer | None = None) -> None:
        self.server = server
        self.mono = 5000.0
        self.calls: list[float] = []
        self.steps: dict[int, Callable[[], None]] = {}

    def clock(self) -> float:
        return self.mono

    def __call__(self, seconds: float) -> None:
        self.calls.append(seconds)
        self.mono += seconds
        if self.server is not None:
            self.server.clock.advance(seconds)
        step = self.steps.get(len(self.calls))
        if step is not None:
            step()


@pytest.fixture(autouse=True)
def own_home(tmp_path, monkeypatch) -> None:
    """설정 찾기가 진짜 홈의 client.toml 을 읽지 않게 — 시험마다 빈 홈이다."""
    home = tmp_path / "home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for name in ("RCM_CONFIG", "RCM_SERVER", "RCM_TOKEN", "RCM_CLIENT_CONFIG"):
        monkeypatch.delenv(name, raising=False)


@pytest.fixture
def code(monkeypatch) -> str:
    """서버가 낼 코드를 시험이 안다 — 교환을 진짜로 하려고."""
    c = new_code()
    monkeypatch.setattr(pairing_mod, "new_code", lambda: c)
    return c


@pytest.fixture
def ps(tmp_path):
    s = PairServer(tmp_path)
    yield s
    s.close()


@pytest.fixture
def waiter(monkeypatch, ps) -> Waiter:
    w = Waiter(ps)
    monkeypatch.setattr(cli, "_pair_sleep", w)
    monkeypatch.setattr(cli, "_pair_mono", w.clock)
    return w


def url_of(ps: PairServer) -> str:
    return f"http://127.0.0.1:{ps.port}"


def pair(capsys, *argv: str) -> tuple[int, str, str]:
    code = cli.main(["pair", *argv])
    out, err = capsys.readouterr()
    return code, out, err


def as_admin(ps: PairServer, *argv: str) -> list[str]:
    # `--token=…` — 토큰이 `-` 로 시작해도 argparse 가 옵션으로 읽지 않게
    return [*argv, "--server", url_of(ps), f"--token={ps.tokens['admin']}"]


def exchange(ps: PairServer, code: str, kind: str = "worker", host: str = "build-01") -> dict:
    status, body = ps.exchange(ps.exchange_body(code, kind, host))
    assert status == 200, (status, body)
    return body


def wrong_proof(ps: PairServer, kind: str = "worker") -> int:
    body = ps.exchange_body(new_code(), kind)
    body["proof"] = os.urandom(32).hex()
    return ps.exchange(body)[0]


def windows(ps: PairServer) -> list[dict]:
    status, doc = ps.req("GET", "/pair", token="admin")
    assert status == 200, doc
    return doc["windows"]


# ════════════════════════════════════════════════════════════════════════════
# PI25 코디네이터 화면 · PI17 비밀
# ════════════════════════════════════════════════════════════════════════════


def test_pi25_a_pi17_opening_prints_code_url_expiry_kind_pool_and_presets_once(
    capsys, ps, waiter, code
):
    waiter.steps[1] = lambda: exchange(ps, code)
    rc, out, err = pair(capsys, *as_admin(ps, "--worker", "--pool", "default", "--ttl", "10"))
    assert rc == 0, err
    shown = cp.format_pair_code(code)
    # 코드는 stdout 에 정확히 한 번 — stderr 에도, 다른 꼴로도 없다(PI17)
    assert out.count(shown) == 1, out
    assert code not in out.replace(shown, "") and code not in err
    assert shown not in err
    first = out.splitlines()
    assert first[0] == f"pairing code: {shown}", out
    assert "kind: worker" in out and "pool: default" in out, out
    count = ps.app.pair_presets_count("default")
    assert f"presets that can go there: {count}" in out, out
    assert "name: from the worker's host name" in out, out
    assert f"rcm setup --role worker --pair --server {ps.app.config.server.public_url}" in out
    assert "local time (in 10 min)" in out, out
    # 토큰은 어디에도 찍지 않는다 — admin 토큰도, 교환이 만든 워커 토큰도(PI17)
    assert ps.tokens["admin"] not in out + err
    for line in (out + err).splitlines():
        assert not re.search(r"[0-9a-f]{64}", line), line


def test_pi25_b_pi12_the_completion_line_names_the_machine_and_the_next_steps(
    capsys, ps, waiter, code
):
    waiter.steps[1] = lambda: exchange(ps, code, host="Dev's MacBook\n\x1b[2J Pro")
    rc, out, err = pair(capsys, *as_admin(ps, "--worker"))
    assert rc == 0, err
    done = [ln for ln in out.splitlines() if ln.startswith("paired: ")]
    assert len(done) == 1, out
    line = done[0]
    name = "Dev-s-MacBook---2J-Pro"
    assert f"worker '{name}'" in line and "pool default" in line, line
    assert f"host {name}" in line and "from 127.0.0.1" in line, line
    assert "local time" in line, line
    assert "rcm machines" in out and f"rcm token revoke {name}" in out, out
    # 제어문자 · 줄바꿈이 만든 줄이 없다(PI12 — 정리한 값만)
    assert not CONTROL.search(out + err.replace("\n", "")), repr(out)
    assert "MacBook\n" not in out


def test_pi25_d_zero_presets_warns_on_stderr_and_still_opens(capsys, ps, waiter, code):
    seen: list[list[dict]] = []
    waiter.steps[1] = lambda: (seen.append(windows(ps)), exchange(ps, code))
    rc, out, err = pair(capsys, *as_admin(ps, "--worker", "--pool", "nowhere"))
    assert rc == 0, err
    assert "warning: 0 presets reach pool nowhere" in err, err
    assert "presets that can go there: 0" in out
    assert [w["state"] for w in seen[0]] == ["open"]


# ════════════════════════════════════════════════════════════════════════════
# PI9 · PI11 기다리기의 끝
# ════════════════════════════════════════════════════════════════════════════


def test_pi9_five_wrong_codes_end_the_wait_with_exit_1(capsys, ps, waiter, code):
    waiter.steps[1] = lambda: [wrong_proof(ps) for _ in range(cp.PAIR_WRONG_CODE_LIMIT)]
    rc, out, err = pair(capsys, *as_admin(ps, "--worker"))
    assert rc == 1, err
    assert "pair: worker window closed after 5 wrong codes — open a new one with rcm pair" in err
    assert "paired:" not in out


def test_pi11_a_restart_that_forgets_the_window_is_unknown_exit_3(capsys, ps, waiter, code):
    def restart() -> None:
        ps.app._pair_windows = pairing_mod.PairWindows()  # 창은 메모리에만 있다(291)

    waiter.steps[2] = restart
    rc, out, err = pair(capsys, *as_admin(ps, "--worker"))
    assert rc == 3, err
    assert RESTARTED in err, err


def test_pi11_a_server_gone_until_expiry_plus_30_seconds_is_exit_3(capsys, ps, waiter, code):
    def stop() -> None:
        ps.httpd.shutdown()
        ps.httpd.server_close()

    waiter.steps[1] = stop
    start = waiter.mono
    rc, out, err = pair(capsys, *as_admin(ps, "--worker", "--ttl", "1"))
    assert rc == 3, err
    assert "lost the server while waiting — the window closed at" in err, err
    assert "unless it was used; check rcm token list" in err
    # 만료(60초) + 30초 전에는 끝내지 않고, 그 뒤 첫 잠에서 끝낸다(잠 하나 2초)
    waited = waiter.mono - start
    assert 90 <= waited <= 92, waiter.calls
    assert set(waiter.calls) == {cli.PAIR_POLL_SECONDS}


def test_pi11_an_expired_window_is_exit_1_and_not_a_restart(capsys, ps, waiter, code):
    # 60분 창을 끝까지 두고 30분이 더 지났다 — 닫힌 창은 닫힌 때부터 1시간 목록에 남는다(V2-10)
    waiter.steps[1] = lambda: ps.clock.advance(60 * 60 + 30 * 60)
    rc, out, err = pair(capsys, *as_admin(ps, "--worker", "--ttl", "60"))
    assert rc == 1, err
    assert "expired" in err and "without being used" in err, err
    assert "restarted" not in err


def test_pi11_a_60_minute_window_used_at_59_minutes_is_exit_0(capsys, ps, waiter, code):
    def late() -> None:
        ps.clock.advance(59 * 60)
        exchange(ps, code)

    waiter.steps[1] = late
    rc, out, err = pair(capsys, *as_admin(ps, "--worker", "--ttl", "60"))
    assert rc == 0, err
    assert "paired: worker 'build-01'" in out
    assert "restarted" not in err


def cancel_bodies(ps: PairServer, monkeypatch) -> list[Any]:
    bodies: list[Any] = []
    real = ps.app.pair_cancel

    def spy(body: Any) -> dict:
        bodies.append(body)
        return real(body)

    monkeypatch.setattr(ps.app, "pair_cancel", spy)
    return bodies


def interrupt() -> None:
    raise KeyboardInterrupt


def test_pi11_ctrl_c_cancels_its_own_window_by_id_and_exits_130(
    capsys, ps, waiter, code, monkeypatch
):
    bodies = cancel_bodies(ps, monkeypatch)
    waiter.steps[1] = interrupt
    rc, out, err = pair(capsys, *as_admin(ps, "--worker"))
    assert rc == 130, err
    (win,) = windows(ps)
    assert (win["state"], win["reason"]) == ("closed", "cancelled")
    assert bodies == [{"kind": "worker", "id": win["id"]}]
    assert "closed the pairing window" in err, err


def test_pi11_ctrl_c_after_its_window_closed_leaves_a_new_window_open(
    capsys, ps, waiter, code, monkeypatch
):
    other: dict[str, Any] = {}

    def someone_else() -> None:
        assert ps.req("POST", "/pair/cancel", token="admin", json_body={"kind": "worker"})[0] == 200
        monkeypatch.setattr(pairing_mod, "new_code", new_code)
        other.update(ps.opened("worker"))
        raise KeyboardInterrupt

    waiter.steps[1] = someone_else
    rc, out, err = pair(capsys, *as_admin(ps, "--worker"))
    assert rc == 130, err
    states = {w["id"]: w["state"] for w in windows(ps)}
    assert states[other["id"]] == "open", states  # 남이 연 새 창은 그대로다
    assert "no longer open" in err, err


def test_pi11_ctrl_c_with_the_server_down_says_when_the_window_closes(capsys, ps, waiter, code):
    def stop_then_interrupt() -> None:
        ps.httpd.shutdown()
        ps.httpd.server_close()
        raise KeyboardInterrupt

    waiter.steps[1] = stop_then_interrupt
    rc, out, err = pair(capsys, *as_admin(ps, "--worker"))
    assert rc == 130, err
    assert "could not cancel — the window closes at" in err, err


@pytest.mark.parametrize("ttl", ["61", "0", "ten"])
def test_pi11_a_ttl_outside_1_to_60_is_exit_2_with_no_request(capsys, ttl):
    rec = Recorder()
    try:
        rc, out, err = pair(capsys, "--worker", "--ttl", ttl, "--server", rec.url, "--token", "x")
    finally:
        rec.close()
    assert rc == 2, err
    assert rec.seen == []


def test_pi11_the_cancel_flag_closes_the_open_window_and_then_finds_none(capsys, ps):
    ps.opened("worker")
    rc, out, err = pair(capsys, *as_admin(ps, "--cancel", "--worker"))
    assert rc == 0, err
    assert [(w["state"], w["reason"]) for w in windows(ps)] == [("closed", "cancelled")]
    rc, out, err = pair(capsys, *as_admin(ps, "--cancel", "--worker"))
    assert rc == 1, err
    assert "no open worker pairing window" in err, err


# ════════════════════════════════════════════════════════════════════════════
# PI12 창 둘 · 이름 · PI19 다시 짝짓기
# ════════════════════════════════════════════════════════════════════════════


def test_pi12_a_a_second_window_of_the_same_kind_is_exit_1_and_the_first_stays_valid(capsys, ps):
    c = new_code()
    pairing_mod_new = pairing_mod.new_code
    try:
        pairing_mod.new_code = lambda: c  # type: ignore[assignment]
        ps.opened("worker", ttl_minutes=10)
    finally:
        pairing_mod.new_code = pairing_mod_new  # type: ignore[assignment]
    rc, out, err = pair(capsys, *as_admin(ps, "--worker"))
    assert rc == 1, err
    assert "a worker pairing window is already open until" in err, err
    assert "min left" in err and "rcm pair --cancel --worker" in err, err
    assert out == ""
    assert exchange(ps, c)["kind"] == "worker"  # 첫 창의 코드는 그대로 유효하다


def test_pi12_b_a_client_window_opens_beside_a_worker_window(capsys, ps, waiter, code):
    ps.opened("worker")
    waiter.steps[1] = lambda: exchange(ps, code, kind="client", host="laptop-1")
    rc, out, err = pair(capsys, *as_admin(ps, "--client"))
    assert rc == 0, err
    assert "kind: client" in out and "pool:" not in out, out
    assert "rcm setup --role client --pair --server" in out
    assert "paired: client 'laptop-1'" in out


def test_pi12_c_an_existing_name_is_exit_1_and_opens_nothing(capsys, ps):
    rc, out, err = pair(capsys, *as_admin(ps, "--worker", "--name", "build-02"))
    assert rc == 1, err
    assert "the coordinator already has a token named 'build-02'" in err, err
    assert "--replace" in err
    assert windows(ps) == []


def test_pi19_b_replace_says_the_old_token_stops_working_now(capsys, ps, waiter, code):
    waiter.steps[1] = lambda: exchange(ps, code)
    rc, out, err = pair(capsys, *as_admin(ps, "--worker", "--name", "build-02", "--replace"))
    assert rc == 0, err
    assert "paired: worker 'build-02'" in out, out
    assert "the old token of 'build-02' stops working now" in out, out


# ════════════════════════════════════════════════════════════════════════════
# PI22 · PI47 · PI50 서버가 열기를 거절한다
# ════════════════════════════════════════════════════════════════════════════


def test_pi22_a_a_loopback_only_server_is_exit_1_and_says_to_set_bind(capsys, tmp_path):
    s = PairServer(tmp_path, public_url="", bind="127.0.0.1")
    try:
        rc, out, err = pair(capsys, *as_admin(s, "--worker"))
        assert windows(s) == []
    finally:
        s.close()
    assert rc == 1, err
    assert "other machines cannot reach it; set bind (and public_url) first" in err, err


def old_server(status: int) -> Recorder:
    rec = Recorder()
    doc = {"error": "not found", "hint": "see GET /api/status"}
    rec.routes[("POST", "/pair")] = lambda r, s: jbody(status, doc)
    return rec


@pytest.mark.parametrize("status", [404, 405])
def test_pi47_d_an_old_server_is_exit_2_and_gets_no_other_request(capsys, status):
    rec = old_server(status)
    try:
        rc, out, err = pair(capsys, "--worker", "--server", rec.url, "--token", "x")
    finally:
        rec.close()
    assert rc == 2, err
    assert f"the server at {rec.url} does not support pairing — upgrade rcm on the coordinator" in (
        err
    )
    assert rec.paths() == ["POST /pair"]


def test_pi50_a_a_server_without_scrypt_is_exit_2_with_its_sentence(capsys, ps, monkeypatch):
    monkeypatch.setattr(cp, "scrypt_available", lambda: False)
    rc, out, err = pair(capsys, *as_admin(ps, "--worker"))
    assert rc == 2, err
    assert "this server's Python has no hashlib.scrypt" in err, err
    assert windows(ps) == []


def test_pair_a_client_token_is_exit_2_and_says_how_to_get_an_admin_token(capsys, ps):
    argv = ["--worker", "--server", url_of(ps), f"--token={ps.tokens['alice']}"]
    rc, out, err = pair(capsys, *argv)
    assert rc == 2, err
    assert "admin token required" in err
    assert "rcm token add <name> --admin on the server" in err


def test_pair_without_a_token_is_exit_2_and_sends_nothing(capsys):
    rec = Recorder()
    try:
        rc, out, err = pair(capsys, "--worker", "--server", rec.url)
    finally:
        rec.close()
    assert rc == 2, err
    assert "pairing needs an admin token: rcm token add <name> --admin on the server" in err
    assert rec.seen == []


@pytest.mark.parametrize(
    "argv, words",
    [
        ([], "--worker or --client"),
        (["--worker", "--client"], "--worker or --client"),
        (["--worker", "--replace"], "--replace needs --name"),
        (["--client", "--pool", "p"], "--pool is for --worker"),
        (["--cancel", "--worker", "--name", "x"], "--cancel takes only"),
    ],
)
def test_pair_usage_errors_are_exit_2_with_no_request(capsys, argv, words):
    rec = Recorder()
    try:
        rc, out, err = pair(capsys, *argv, "--server", rec.url, "--token", "x")
    finally:
        rec.close()
    assert rc == 2, err
    assert words in err, err
    assert rec.seen == []


# ════════════════════════════════════════════════════════════════════════════
# PI6 · PI21 평문 · 이름 URL 경고
# ════════════════════════════════════════════════════════════════════════════


def canned(urls: list[str]) -> Recorder:
    """창 하나를 열어 주고 다음 목록에서 그 창이 쓰였다고 답하는 서버."""
    rec = Recorder()
    wid = os.urandom(8).hex()
    opened = {
        "id": wid,
        "kind": "worker",
        "pool": "default",
        "name": None,
        "replace": False,
        "code": cp.format_pair_code(new_code()),
        "urls": urls,
        "opened_at": "2026-11-29T09:00:00Z",
        "expires_at": "2026-11-29T09:10:00Z",
        "presets_count": 1,
        "warnings": [],
    }
    used = {
        **opened,
        "state": "used",
        "reason": None,
        "closed_at": "2026-11-29T09:01:00Z",
        "paired": {
            "name": "build-01",
            "kind": "worker",
            "pool": "default",
            "host_name": "build-01",
            "addr": "192.0.2.7",
            "at": "2026-11-29T09:01:00Z",
        },
    }
    rec.routes[("POST", "/pair")] = lambda r, s: jbody(201, opened)
    rec.routes[("GET", "/pair")] = lambda r, s: jbody(200, {"windows": [used]})
    return rec


@pytest.fixture
def fast(monkeypatch) -> Waiter:
    w = Waiter()
    monkeypatch.setattr(cli, "_pair_sleep", w)
    monkeypatch.setattr(cli, "_pair_mono", w.clock)
    return w


@pytest.mark.parametrize(
    "urls, plain, named",
    [
        (["http://192.0.2.10:8787"], True, False),
        (["http://macmini.local:8787"], True, True),
        (["http://100.64.1.2:8787"], False, False),
        (["http://127.0.0.1:8787"], False, False),
        (["https://rcm.example.ts.net"], False, False),
        (["http://100.100.1.1:8787", "http://192.0.2.10:8787"], True, False),
    ],
)
def test_pi6_pi21_the_printed_urls_warn_about_plain_text_and_name_urls(
    capsys, fast, urls, plain, named
):
    rec = canned(urls)
    try:
        rc, out, err = pair(capsys, "--worker", "--server", rec.url, "--token", "x")
    finally:
        rec.close()
    assert rc == 0, err
    assert (SECRET_PLAIN in err) is plain, err
    assert (NAME_URL in err) is named, err
    assert err.count(SECRET_PLAIN) <= 1 and err.count(NAME_URL) <= 1
    # 루프백 서버에서 친 rcm pair 는 admin 평문 경고가 없다
    assert ADMIN_PLAIN not in err


def test_pi21_d_rcm_pair_off_the_coordinator_warns_about_the_code_and_admin_token(
    capsys, monkeypatch
):
    asked: list[str] = []

    def refuse(req: Any, timeout: float | None = None) -> Any:
        asked.append(req.full_url)
        raise urllib.error.URLError(ConnectionRefusedError(61, "Connection refused"))

    monkeypatch.setattr(urllib.request, "urlopen", refuse)
    rc, out, err = pair(capsys, "--worker", "--server", "http://192.0.2.10:8787", "--token", "x")
    assert asked == ["http://192.0.2.10:8787/pair"]
    assert f"{ADMIN_PLAIN} — run rcm pair on the coordinator or over Tailscale" in err, err
    assert rc == 3, err


@pytest.mark.parametrize(
    "url, warn",
    [
        ("http://192.0.2.10:8787", True),
        ("http://macmini.local:8787", True),
        ("http://127.0.0.1:8787", False),
        ("http://localhost:8787", False),
        ("http://[::1]:8787", False),
        ("http://100.64.0.1:8787", False),
        ("http://100.127.255.254:8787", False),
        ("http://100.128.0.1:8787", True),
        ("https://rcm.example.ts.net", False),
    ],
)
def test_pi21_d_which_admin_urls_cross_the_network_in_plain_text(url, warn):
    assert (cli.pair_admin_warning(url) is not None) is warn


# ════════════════════════════════════════════════════════════════════════════
# PI44 짝지은 설정의 rcm pair · PI28 DB 를 열지 않는다
# ════════════════════════════════════════════════════════════════════════════


def paired_config(tmp_path: Path, rec: Recorder, coord: Coordinator) -> Path:
    path = tmp_path / "client.toml"
    path.write_text(
        f'server = "{rec.url}"\ntoken = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n'
    )
    path.chmod(0o600)
    return path


def open_window_routes(rec: Recorder) -> dict[str, Any]:
    wid = os.urandom(8).hex()
    doc = {
        "id": wid,
        "kind": "worker",
        "pool": "default",
        "name": None,
        "replace": False,
        "code": cp.format_pair_code(new_code()),
        "urls": ["http://127.0.0.1:8787"],
        "opened_at": "2026-11-29T09:00:00Z",
        "expires_at": "2026-11-29T09:10:00Z",
        "presets_count": 1,
        "warnings": [],
    }
    listed = {**doc, "state": "open", "reason": None, "closed_at": None, "paired": None}
    rec.routes[("POST", "/pair")] = lambda r, s: jbody(201, doc)
    rec.routes[("GET", "/pair")] = lambda r, s: jbody(200, {"windows": [listed]})
    return doc


def test_pi44_d_a_paired_rcm_pair_meets_an_impostor_while_waiting_exit_3(capsys, tmp_path, fast):
    rec, coord = Recorder(), Coordinator()
    try:
        rec.routes[("POST", "/pair/hello")] = coord.hello_route()
        open_window_routes(rec)
        taken: list[int] = []

        def impostor() -> None:
            taken.append(len(rec.with_authorization()))
            rec.routes[("POST", "/pair/hello")] = impostor_hello

        # 연결이 끊기고(J11 — 다음 토큰 요청 앞에 hello) 그 주소를 위장 서버가 차지한다
        fast.steps[1] = lambda: rec.routes.update({("GET", "/pair"): lambda r, s: "drop"})
        fast.steps[2] = impostor
        cfg = paired_config(tmp_path, rec, coord)
        rc, out, err = pair(capsys, "--worker", "--client-config", str(cfg))
        after = rec.with_authorization()[taken[0] :] if taken else None
    finally:
        rec.close()
    assert rc == 3, err
    assert "the job (or window) stays on the server; the result is unknown here" in err, err
    assert after == []  # 위장 서버는 토큰을 받지 않았다
    assert [p for p in rec.paths() if p != "POST /pair/hello"][0] == "POST /pair"


def test_pi44_a_paired_rcm_pair_before_opening_meets_an_impostor_exit_2(capsys, tmp_path):
    rec, coord = Recorder(), Coordinator()
    try:
        rec.routes[("POST", "/pair/hello")] = impostor_hello
        open_window_routes(rec)
        rc, out, err = pair(
            capsys, "--worker", "--client-config", str(paired_config(tmp_path, rec, coord))
        )
    finally:
        rec.close()
    assert rc == 2, err
    assert "nothing was sent" in err, err
    assert rec.paths() == ["POST /pair/hello"]
    assert rec.with_authorization() == []


def test_pi44_e_a_paired_rcm_pair_keeps_waiting_through_no_answer(capsys, tmp_path, fast):
    rec, coord = Recorder(), Coordinator()
    try:
        rec.routes[("POST", "/pair/hello")] = coord.hello_route()
        doc = open_window_routes(rec)
        used = {
            **doc,
            "state": "used",
            "reason": None,
            "closed_at": "2026-11-29T09:01:00Z",
            "paired": {
                "name": "build-01",
                "kind": "worker",
                "pool": "default",
                "host_name": "build-01",
                "addr": "192.0.2.7",
                "at": "2026-11-29T09:01:00Z",
            },
        }

        def lose() -> None:
            # 관문의 hello 물러섬(5 → 60초)도 가짜 시계로 잰다 — 진짜 잠 없이
            for gate in cli._PAIR_GATES.values():
                gate.clock = fast.clock
            rec.routes.update(
                {
                    ("GET", "/pair"): lambda r, s: "drop",
                    ("POST", "/pair/hello"): lambda r, s: "drop",
                }
            )

        fast.steps[1] = lose
        fast.steps[4] = lambda: rec.routes.update(
            {
                ("GET", "/pair"): lambda r, s: jbody(200, {"windows": [used]}),
                ("POST", "/pair/hello"): coord.hello_route(),
            }
        )
        rc, out, err = pair(
            capsys, "--worker", "--client-config", str(paired_config(tmp_path, rec, coord))
        )
    finally:
        rec.close()
    assert rc == 0, err
    assert "paired: worker 'build-01'" in out


def test_pi28_rcm_pair_opens_no_database_and_writes_nothing_in_data_dir(
    capsys, tmp_path, fast, monkeypatch
):
    from remote_ci_monitor import store as store_mod

    data = tmp_path / "data"
    data.mkdir()
    server_toml = tmp_path / "server.toml"
    server_toml.write_text(f'[server]\ndata_dir = "{data}"\n')
    monkeypatch.setenv("RCM_CONFIG", str(server_toml))

    def no_store(*a: Any, **k: Any) -> None:
        raise AssertionError("rcm pair opened the database")

    monkeypatch.setattr(store_mod.Store, "__init__", no_store)
    rec = canned(["http://127.0.0.1:8787"])
    try:
        rc, out, err = pair(capsys, "--worker", "--server", rec.url, "--token", "x")
    finally:
        rec.close()
    assert rc == 0, err
    assert list(data.iterdir()) == []


# ════════════════════════════════════════════════════════════════════════════
# 도움말
# ════════════════════════════════════════════════════════════════════════════


def test_pair_help_names_the_flags(capsys):
    with pytest.raises(SystemExit) as e:
        cli.main(["pair", "--help"])
    out = capsys.readouterr().out
    assert e.value.code == 0
    for flag in ("--worker", "--client", "--pool", "--name", "--replace", "--ttl", "--cancel"):
        assert flag in out, flag


# ════════════════════════════════════════════════════════════════════════════
# rcm token list 의 두 열(PI16 c · PI27) · 따라가기 없음(§4.6)
# ════════════════════════════════════════════════════════════════════════════


def token_list(capsys, tmp_path: Path) -> tuple[list[str], dict[str, str]]:
    config = tmp_path / "server.toml"
    code = cli.main(["token", "--config", str(config), "list"])
    out, err = capsys.readouterr()
    assert code == 0, err
    lines = [ln for ln in out.splitlines() if ln.strip()]
    return lines[0].split(), {ln.split()[0]: ln for ln in lines[1:]}


def test_pi16_c_pi27_token_list_appends_pool_and_paired_from(capsys, tmp_path):
    """PI16 (c) · PI27: 앞 네 열(name · kind · created · revoked)은 자리와 문구가 그대로이고
    `pool` · `paired from` 이 뒤에 붙는다. 짝짓지 않은 토큰은 둘 다 「—」, 짝지은 토큰은 묶인 풀과
    `<정리한 host> @ <주소>`. 비밀은 찍지 않는다."""
    from datetime import UTC, datetime

    from remote_ci_monitor.store import Store

    data = tmp_path / "data"
    (tmp_path / "server.toml").write_text(f'[server]\ndata_dir = "{data}"\n')
    store = Store(data / "rcm.sqlite3")
    now = datetime.now(UTC)
    try:
        plain = store.add_token("alice-laptop", admin=False, now=now)
        paired = store.add_paired_token(
            "build-01",
            kind="worker",
            pool="lin",
            pair_id=os.urandom(16).hex(),
            paired_host="build-01",
            paired_addr="192.0.2.7",
            now=now,
        )
        client = store.add_paired_token(
            "bob-desk",
            kind="client",
            pool=None,
            pair_id=os.urandom(16).hex(),
            paired_host=None,
            paired_addr="192.0.2.8",
            now=now,
        )
    finally:
        store.close()
    header, rows = token_list(capsys, tmp_path)
    # M19 §4.8: 마지막 칸 `grants`(출시 권한)가 `paired from` 뒤에 붙는다 — grant 가 없으면 「—」
    assert header == ["name", "kind", "created", "revoked", "pool", "paired", "from", "grants"]
    assert rows["alice-laptop"].split()[1] == "client"
    assert rows["alice-laptop"].split()[3:] == ["—", "—", "—", "—"], rows["alice-laptop"]
    assert rows["build-01"].split()[3:] == ["—", "lin", "build-01", "@", "192.0.2.7", "—"]
    assert rows["bob-desk"].split()[3:] == ["—", "—", "—", "@", "192.0.2.8", "—"]
    for secret in (plain, paired, client):
        assert secret not in "".join(rows.values())


def test_pair_does_not_follow_the_server_version():
    """§4.6 「NO_FOLLOW_COMMANDS」: `rcm pair` 는 버전 따라가기를 하지 않는다."""
    from remote_ci_monitor import follow

    assert "pair" in follow.NO_FOLLOW_COMMANDS
    for argv in (["pair", "--worker"], ["pair", "--cancel", "--client"]):
        assert follow.follows(follow.prescan(argv)) is False, argv


# ════════════════════════════════════════════════════════════════════════════
# P3 1라운드: JSON 이 아닌 2xx · Ctrl-C 의 자리 · 기한 · 보낸 뒤 실패
# ════════════════════════════════════════════════════════════════════════════

HTML = (200, {"Content-Type": "text/html"}, b"<html><body>not rcm</body></html>")


def pair_caught(capsys, *argv: str) -> tuple[Any, str, str]:
    """`pair` 와 같다. 다만 명령이 예외로 끝나면 종료 코드 자리에 그 예외 이름을 둔다 — 빨강이
    traceback 이 아니라 단언에서 나게."""
    try:
        code: Any = cli.main(["pair", *argv])
    except Exception as e:  # noqa: BLE001 — 시험이 보려는 것이 바로 새는 예외다
        code = f"raised {type(e).__name__}"
    out, err = capsys.readouterr()
    return code, out, err


def refused_url() -> str:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return f"http://127.0.0.1:{port}"


@pytest.mark.parametrize("ttl", [None, "5"])
def test_p3r1_1_post_pair_answered_200_html_is_exit_3_and_says_when_a_window_closes(capsys, ttl):
    """P3 1라운드 1(HIGH): 틀린 포트 · 프록시의 200 HTML 이 `POST /pair` 의 답이면 traceback 이
    아니다. 창이 열렸는지 모르므로 종료 3 이고, 열렸다면 언제 닫히는지(수명) 한 줄이다."""
    rec = Recorder()
    rec.routes[("POST", "/pair")] = lambda r, s: HTML
    extra = ["--ttl", ttl] if ttl else []
    try:
        rc, out, err = pair_caught(capsys, "--worker", *extra, "--server", rec.url, "--token", "x")
    finally:
        rec.close()
    assert rc == 3, (rc, err)
    assert "Traceback" not in err
    assert f"the server at {rec.url} answered with something that is not JSON" in err, err
    minutes = ttl or "10"
    assert f"a window may have opened; it closes by itself within {minutes} min" in err, err
    assert rec.paths() == ["POST /pair"]


def test_p3r1_1_get_pair_answered_200_html_while_waiting_is_exit_3_with_the_closing_time(
    capsys, fast
):
    """P3 1라운드 1(HIGH): 기다리는 중의 `GET /pair` 가 200 HTML 이면 창을 연 채 말없이 끝나지
    않는다 — 종료 3 과 그 창이 언제 닫히는지 한 줄. 사용자가 닫으라고 하지 않았으므로 취소는
    보내지 않는다."""
    rec = Recorder()
    try:
        doc = open_window_routes(rec)
        fast.steps[2] = lambda: rec.routes.update({("GET", "/pair"): lambda r, s: HTML})
        rc, out, err = pair_caught(capsys, "--worker", "--server", rec.url, "--token", "x")
    finally:
        rec.close()
    assert rc == 3, (rc, err)
    assert "Traceback" not in err
    when = cli._pair_when(doc["expires_at"])
    assert "answered GET /pair with something that is not JSON" in err, err
    assert f"the window closes at {when} unless it was used; check rcm token list" in err, err
    assert "POST /pair/cancel" not in rec.paths()


def test_p3r1_1_cancel_only_answered_200_html_is_exit_2(capsys):
    """P3 1라운드 1(HIGH): `rcm pair --cancel` 은 창을 열지 않는다 — JSON 이 아닌 200 은 「이
    URL 이 rcm 서버인가」의 사용법 오류(2)다."""
    rec = Recorder()
    rec.routes[("POST", "/pair/cancel")] = lambda r, s: HTML
    try:
        rc, out, err = pair_caught(
            capsys, "--cancel", "--worker", "--server", rec.url, "--token", "x"
        )
    finally:
        rec.close()
    assert rc == 2, (rc, err)
    assert f"the server at {rec.url} answered with something that is not JSON" in err, err
    assert "Traceback" not in err


def test_p3r1_1_ctrl_c_whose_cancel_is_answered_with_html_says_when_the_window_closes(capsys, fast):
    """P3 1라운드 1(HIGH): Ctrl-C 의 취소가 200 HTML 을 받으면 「could not cancel — the window
    closes at」 으로 130 이다."""
    rec = Recorder()
    try:
        doc = open_window_routes(rec)
        rec.routes[("POST", "/pair/cancel")] = lambda r, s: HTML
        fast.steps[1] = interrupt
        rc, out, err = pair_caught(capsys, "--worker", "--server", rec.url, "--token", "x")
    finally:
        rec.close()
    assert rc == 130, (rc, err)
    when = cli._pair_when(doc["expires_at"])
    assert f"could not cancel — the window closes at {when}" in err, err


def test_p3r1_2_ctrl_c_while_the_code_is_printed_cancels_its_own_window(
    capsys, ps, waiter, code, monkeypatch
):
    """P3 1라운드 2: 코드를 찍는 사이(`_pair_opened`)의 Ctrl-C 도 자기 창 id 로 취소한다."""
    bodies = cancel_bodies(ps, monkeypatch)

    def opened_then_interrupted(doc: dict, kind: str) -> None:
        raise KeyboardInterrupt

    monkeypatch.setattr(cli, "_pair_opened", opened_then_interrupted)
    rc, out, err = pair(capsys, *as_admin(ps, "--worker"))
    assert rc == 130, err
    (win,) = windows(ps)
    assert bodies == [{"kind": "worker", "id": win["id"]}], err
    assert (win["state"], win["reason"]) == ("closed", "cancelled")
    assert "closed the pairing window" in err, err


def test_p3r1_2_ctrl_c_on_the_waiting_line_cancels_its_own_window(
    capsys, ps, waiter, code, monkeypatch
):
    """P3 1라운드 2: 「waiting for …」 줄을 쓰는 사이의 Ctrl-C 도 같은 처리 안이다."""
    bodies = cancel_bodies(ps, monkeypatch)
    real = cli._info

    def info(msg: str) -> None:
        if msg.startswith("waiting for the"):
            raise KeyboardInterrupt
        real(msg)

    monkeypatch.setattr(cli, "_info", info)
    rc, out, err = pair(capsys, *as_admin(ps, "--worker"))
    assert rc == 130, err
    (win,) = windows(ps)
    assert bodies == [{"kind": "worker", "id": win["id"]}], err
    assert "closed the pairing window" in err, err


@pytest.mark.parametrize(
    "listing",
    [{"windows": "not a list"}, {"nothing": True}, "unknown-state"],
    ids=["windows-not-a-list", "no-windows-key", "unknown-state"],
)
def test_p3r1_4_answers_that_never_say_used_or_closed_end_at_expiry_plus_30_seconds(
    capsys, fast, listing
):
    """P3 1라운드 4: 잃은 서버 기한(만료 + 30초)은 모든 회에 선다 — 200 인데 `windows` 가 목록이
    아니거나 모르는 상태여도 끝없이 돌지 않는다. 가짜 시계가 기한을 한참 넘기면 시험이 Ctrl-C 로
    루프를 끊는다(그러면 130 이라 빨강이 단언에서 난다)."""
    rec = Recorder()
    try:
        doc = open_window_routes(rec)  # 10분 창
        if listing == "unknown-state":
            row = {**doc, "state": "pending", "reason": None, "closed_at": None, "paired": None}
            answer: Any = {"windows": [row]}
        else:
            answer = listing
        rec.routes[("GET", "/pair")] = lambda r, s: jbody(200, answer)
        fast.steps[400] = interrupt  # 800초 — 기한(630초)을 한참 넘긴 뒤
        start = fast.mono
        rc, out, err = pair_caught(capsys, "--worker", "--server", rec.url, "--token", "x")
    finally:
        rec.close()
    assert rc == 3, (rc, err)
    waited = fast.mono - start
    assert 630 <= waited <= 632, waited
    when = cli._pair_when(doc["expires_at"])
    assert f"the window closed at {when} unless it was used; check rcm token list" in err, err


@pytest.mark.parametrize("answer", ["500", "drop"])
def test_p3r1_5_post_pair_failing_after_the_request_was_sent_says_a_window_may_be_open(
    capsys, answer
):
    """P3 1라운드 5: `POST /pair` 을 보낸 뒤의 실패(5xx · 답 없이 끊김)는 창이 열렸을 수 있고
    스스로 닫힌다고 말한다. 종료 3."""
    rec = Recorder()
    if answer == "500":
        rec.routes[("POST", "/pair")] = lambda r, s: jbody(500, {"error": "boom"})
    else:
        rec.routes[("POST", "/pair")] = lambda r, s: "drop"
    try:
        rc, out, err = pair_caught(capsys, "--worker", "--server", rec.url, "--token", "x")
    finally:
        rec.close()
    assert rc == 3, (rc, err)
    assert "a window may have opened; it closes by itself within 10 min" in err, err


def test_p3r1_5_the_lifetime_in_that_sentence_is_the_servers_default():
    """「within 10 min」 의 10 은 서버의 기본 수명이다 — 둘이 갈라지면 문장이 거짓이 된다."""
    assert cli.PAIR_TTL_DEFAULT == pairing_mod.PAIR_TTL_DEFAULT_MINUTES
    assert cli.PAIR_TTL_MAX == pairing_mod.PAIR_TTL_MAX_MINUTES


def test_p3r1_5_post_pair_refused_before_sending_does_not_talk_about_a_window(capsys):
    """P3 1라운드 5 의 반대쪽: 연결이 거부됐으면 아무것도 보내지 않았다 — 창 얘기는 없다."""
    rc, out, err = pair_caught(capsys, "--worker", "--server", refused_url(), "--token", "x")
    assert rc == 3, (rc, err)
    assert "cannot reach" in err, err
    assert "window may have opened" not in err, err


# ════════════════════════════════════════════════════════════════════════════
# P5 1라운드 엣지 감사(G4 · G5) · P3 2라운드 LOW
# ════════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize("signame", ["SIGTERM", "SIGHUP"])
def test_g4_a_signal_while_waiting_cancels_its_own_window_like_ctrl_c(
    capsys, ps, waiter, code, monkeypatch, signame
):
    """G4 · 변이 `pair-signal-not-cancelled`: 기다리는 동안 SIGTERM(서비스 관리자 · `kill`) ·
    SIGHUP(터미널 닫힘)을 받으면 Ctrl-C 와 같은 길이다 — 자기 창 id 로 취소하고 130. 처리기는
    `rcm pair` 안에서만이고 끝나면 원래 것으로 돌아간다."""
    sig = getattr(signal, signame)
    reached: list[int] = []

    def outside(signum: int, frame: Any) -> None:
        reached.append(signum)

    before = signal.signal(sig, outside)
    try:
        bodies = cancel_bodies(ps, monkeypatch)
        waiter.steps[1] = lambda: signal.raise_signal(sig)
        rc, out, err = pair(capsys, *as_admin(ps, "--worker", "--ttl", "1"))
        after = signal.getsignal(sig)
    finally:
        signal.signal(sig, before)
    assert rc == 130, err
    (win,) = windows(ps)
    assert bodies == [{"kind": "worker", "id": win["id"]}], err
    assert (win["state"], win["reason"]) == ("closed", "cancelled")
    assert "interrupted — closed the pairing window" in err, err
    assert reached == [] and after is outside


def test_g4_an_ignored_sighup_stays_ignored_under_nohup(capsys, ps, waiter, code):
    """G4: `nohup rcm pair …` 처럼 SIGHUP 을 무시하게 띄웠으면 `rcm pair` 도 그대로 둔다."""
    seen: list[Any] = []
    before = signal.signal(signal.SIGHUP, signal.SIG_IGN)
    try:
        waiter.steps[1] = lambda: (seen.append(signal.getsignal(signal.SIGHUP)), exchange(ps, code))
        rc, out, err = pair(capsys, *as_admin(ps, "--worker"))
    finally:
        signal.signal(signal.SIGHUP, before)
    assert rc == 0, err
    assert seen == [signal.SIG_IGN]


class ClosedStdout(io.TextIOBase):
    """닫힌 파이프의 stdout(`rcm pair --worker | head -1` 의 head 가 끝난 뒤)."""

    def writable(self) -> bool:
        return True

    def write(self, s: str) -> int:
        raise BrokenPipeError(errno.EPIPE, "Broken pipe")

    def flush(self) -> None:
        raise BrokenPipeError(errno.EPIPE, "Broken pipe")

    def fileno(self) -> int:
        raise io.UnsupportedOperation("fileno")


def test_g4_a_closed_stdout_cancels_its_own_window_without_a_traceback(
    capsys, ps, waiter, code, monkeypatch
):
    """G4 · 변이 `pair-stdout-closed-escapes`: 창을 연 화면을 찍다 stdout 이 닫혔으면(BrokenPipe)
    traceback 이 아니다 — 자기 창 id 로 취소하고 stderr 한 줄, 종료 1(창이 쓰이지 않고 닫힘)."""
    bodies = cancel_bodies(ps, monkeypatch)
    real = sys.stdout
    sys.stdout = ClosedStdout()
    try:
        rc, out, err = pair_caught(capsys, *as_admin(ps, "--worker"))
    finally:
        sys.stdout = real
    assert rc == 1, (rc, err)
    (win,) = windows(ps)
    assert bodies == [{"kind": "worker", "id": win["id"]}], err
    assert (win["state"], win["reason"]) == ("closed", "cancelled")
    assert "stdout was closed — closed the pairing window" in err, err
    assert "Traceback" not in err


def test_g4_a_stdout_closed_after_the_window_was_used_is_exit_0_and_sends_no_cancel(
    capsys, ps, waiter, code, monkeypatch
):
    """G4: 창이 쓰인 뒤 완료 줄을 찍다 stdout 이 닫혔으면 짝짓기는 끝났다 — 취소를 보내지 않고
    stderr 한 줄, 종료 0."""
    bodies = cancel_bodies(ps, monkeypatch)
    real = sys.stdout

    def used_then_closed() -> None:
        exchange(ps, code)
        sys.stdout = ClosedStdout()

    waiter.steps[1] = used_then_closed
    try:
        rc, out, err = pair_caught(capsys, *as_admin(ps, "--worker"))
    finally:
        sys.stdout = real
    assert rc == 0, (rc, err)
    assert bodies == [], err
    assert "stdout was closed — the window was used: rcm token list shows 'build-01'" in err, err
    assert "Traceback" not in err


def test_g5_another_admins_cancel_while_waiting_is_exit_1_with_its_sentence(
    capsys, ps, waiter, code
):
    """G5 · 변이 `pair-closed-cancelled-sentence`: 기다리는 동안 다른 관리자가 `rcm pair --cancel`
    로 닫으면 종료 1 「the pairing window was cancelled at <time> (rcm pair --cancel)」."""
    waiter.steps[1] = lambda: ps.req(
        "POST", "/pair/cancel", token="admin", json_body={"kind": "worker"}
    )
    rc, out, err = pair(capsys, *as_admin(ps, "--worker"))
    assert rc == 1, err
    (win,) = windows(ps)
    when = cli._pair_when(win["closed_at"])
    assert f"the pairing window was cancelled at {when} (rcm pair --cancel)" in err, err


def test_g5_a_window_the_coordinator_could_not_store_is_exit_1_with_its_sentence(
    capsys, ps, waiter, code, monkeypatch
):
    """G5 · 변이 `pair-closed-pair-failed-sentence`: 교환에서 토큰을 저장하지 못해 서버가 창을
    닫았으면(`pair_failed`) 종료 1 「the coordinator could not store the token and closed the
    window — open a new one」."""

    def broken(*a: Any, **k: Any) -> Any:
        raise sqlite3.OperationalError("disk I/O error")

    def exchange_fails() -> None:
        monkeypatch.setattr(ps.store, "add_paired_token", broken)
        status, body = ps.exchange(ps.exchange_body(code, "worker", "build-01"))
        assert status == 503, body

    waiter.steps[1] = exchange_fails
    rc, out, err = pair(capsys, *as_admin(ps, "--worker"))
    assert rc == 1, err
    assert (
        "the coordinator could not store the token and closed the window — open a new one" in err
    ), err


def test_p3r2_a_tls_eof_while_sending_post_pair_says_a_window_may_be_open(capsys, monkeypatch):
    """P3 2라운드 LOW: `POST /pair` 을 보내는 중의 TLS EOF 는 「안 보냄」 이 아니다 — 창이 열렸을 수
    있다고 말한다(종료 3). 악수에서 진 것만 「안 보냄」 이다(`setup._before_send`)."""
    rec = Recorder()

    def send(self: Any, data: Any) -> None:
        raise ssl.SSLEOFError(8, "EOF occurred in violation of protocol")

    monkeypatch.setattr(http.client.HTTPConnection, "send", send)
    try:
        rc, out, err = pair_caught(capsys, "--worker", "--server", rec.url, "--token", "x")
    finally:
        monkeypatch.undo()
        rec.close()
    assert rc == 3, (rc, err)
    assert "a window may have opened; it closes by itself within 10 min" in err, err


def test_p3r2_a_real_tls_handshake_failure_on_post_pair_talks_about_no_window(capsys):
    """P3 2라운드 LOW 의 반대쪽: https 로 평문 서버에 붙으면 악수에서 진다 — 창 얘기는 없다."""
    rec = Recorder()
    try:
        url = rec.url.replace("http://", "https://")
        rc, out, err = pair_caught(capsys, "--worker", "--server", url, "--token", "x")
    finally:
        rec.close()
    assert rc == 3, (rc, err)
    assert "window may have opened" not in err, err
    assert rec.paths() == []
