"""M5t-c PR4: `rcm setup --role worker --pair` · `--role client --pair` — 코드를 받아 증명으로
교환하고, 답을 검사한 뒤에만 설정을 쓴다(docs/m5tc-workplan.md §4.4 · §4.6 「교환 오류 표」 · §7).

서버는 셋이다. 진짜 서버는 `test_pairing_server.PairServer`(in-process HTTP, 주입 시계)이고,
응답을 고른 서버 · 위장 서버는 `test_pairing_client.Recorder` 다. 가짜 코디네이터는
`test_pairing_client.Coordinator` 의 `pair.key` 로 hello 와 교환 응답을 진짜처럼 계산한다(시험은
코드를 안다). setup 은 `setup.run` 을 가짜 `World` 로 이 프로세스에서 부른다 — 진짜
`launchctl` · `systemctl` 은 부르지 않는다. 시간이 걸린 시험(흘리기)은 시한 상수를 줄이고 주입한
시계로 잰다.

코드 · 토큰 · `pair_secret` 은 실행 중에 만든다(§8 — 커밋하는 64자 hex 리터럴은 없다).
"""

from __future__ import annotations

import hashlib
import http.client
import io
import json
import os
import secrets
import socket
import ssl
import tomllib
import urllib.error
import urllib.request
from collections.abc import Callable
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import cli, setup
from remote_ci_monitor import client as rc
from remote_ci_monitor.config import load_client_config, load_worker_config
from remote_ci_monitor.core import pairing as cp
from test_pairing_client import Coordinator, Recorder, Seen, jbody
from test_pairing_server import PairServer

RCM = Path("/opt/rcm-test/venv/bin/rcm")
LABEL = "test.rcm.pair-worker"
SYSTEM_PLACE_NAMES = ("LaunchAgents", "LaunchDaemons", "system")

WRONG_SHAPE = "pairing codes are 10 characters of A–Z and 2–7 (no 0, 1, 8 or 9) — check the code"
DOES_NOT_KNOW = (
    "answered but does not know this code — it is not the coordinator that showed it; "
    "nothing was saved"
)
WRONG_OR_USED = "the code was wrong or used, or the window is closed — ask for a new code"
OLD_SERVER = (
    "does not support pairing — upgrade rcm on the coordinator (or check the URL); "
    "nothing was saved"
)
MALFORMED = (
    "the coordinator refused the request as malformed — the two rcm versions may differ; "
    "nothing was saved"
)
NO_ANSWER = (
    "no answer after the request was sent — a token may have been issued: on the coordinator "
    "check rcm token list (paired from) and revoke it, then open a new window"
)
STORE_FAILED = (
    "the coordinator could not store the token and closed the window — open a new one "
    "(rcm pair) and run this again"
)
NO_SCRYPT = (
    "this Python has no hashlib.scrypt (it was built without OpenSSL 1.1+) — rcm cannot pair "
    "here: use a Python built with OpenSSL, or set server and a token from rcm token add by hand"
)
RESTART = "restart the worker service — a running worker still holds the old token"
SECRET_PLAIN = "the token and the pairing secret cross this network in plain text"
NAME_URL = "a name URL cannot stop a relay on this network"


def new_code() -> str:
    return "".join(secrets.choice(cp.PAIR_CODE_ALPHABET) for _ in range(cp.PAIR_CODE_LENGTH))


def code_forms(code: str) -> list[str]:
    """코드가 새는지 볼 꼴 — 화면 꼴 · 정규화한 꼴 · 소문자 꼴."""
    flat = cp.normalize_pair_code(code)
    return [flat, cp.format_pair_code(flat), flat.lower(), cp.format_pair_code(flat).lower()]


# ── 격리 ─────────────────────────────────────────────────────────────────────


@pytest.fixture(autouse=True)
def home(tmp_path, monkeypatch) -> Path:
    """임시 HOME · XDG 와 셸의 `RCM_*` 없음. 시스템 자리 · passwd 의 홈도 임시 폴더다."""
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.setenv("XDG_CONFIG_HOME", str(tmp_path / "xdg-config"))
    monkeypatch.setenv("XDG_DATA_HOME", str(tmp_path / "xdg-data"))
    for name in (
        "RCM_CONFIG",
        "RCM_SERVER",
        "RCM_TOKEN",
        "RCM_WORKER_TOKEN",
        "RCM_SERVER_DATA_DIR",
        "RCM_CLIENT_CONFIG",
    ):
        monkeypatch.delenv(name, raising=False)
    monkeypatch.chdir(tmp_path)
    places = tuple(tmp_path / "sys" / n for n in SYSTEM_PLACE_NAMES)
    monkeypatch.setattr(setup, "SYSTEM_SERVICE_PLACES", places)
    monkeypatch.setattr(setup, "account_home", lambda: tmp_path / "account-home")
    return h


@pytest.fixture
def cfg(tmp_path) -> Path:
    return tmp_path / "xdg-config" / "rcm"


@pytest.fixture
def ps(tmp_path):
    s = PairServer(tmp_path)
    yield s
    s.close()


@pytest.fixture
def rec():
    r = Recorder()
    yield r
    r.close()


@pytest.fixture
def other():
    r = Recorder()
    yield r
    r.close()


@pytest.fixture
def coord() -> Coordinator:
    return Coordinator()


class Fake:
    """가짜 바깥 세계. 코드는 stdin 한 줄(TTY 가 아니다). `prompts` 는 TTY 프롬프트의 목록이다."""

    def __init__(self, code: str | None = None, *, host: str = "build-01.lan", **kw: Any):
        self.out, self.err = io.StringIO(), io.StringIO()
        self.stdin = io.StringIO("" if code is None else code + "\n")
        self.prompts: list[str] = []
        fields: dict[str, Any] = {
            "platform": "darwin",
            "stdin": self.stdin,
            "stdout": self.out,
            "stderr": self.err,
            "interactive": lambda: False,
            "addresses": lambda: [],
            "is_local_address": lambda a: a in ("127.0.0.1", "0.0.0.0"),
            "port_in_use": lambda host, port: False,
            "service_loaded": lambda manager, label: False,
            "host_facts": lambda: {"os": "darwin", "arch": "arm64", "root": False},
            "find_rcm": lambda: (RCM, False),
            "services": lambda: [],
            "host_name": lambda: host,
        }
        fields.update(kw)
        self.world = setup.World(**fields)

    @property
    def text(self) -> str:
        return self.out.getvalue() + self.err.getvalue()


def go(fake: Fake, *argv: str) -> int:
    return setup.run(setup.build_parser().parse_args(list(argv)), fake.world)


def worker(url: str, *extra: str) -> list[str]:
    base = ["--role", "worker", "--server", url, "--pair", "--lanes", "1", "--label", LABEL]
    return [*base, "--yes", *extra]


def client(url: str, *extra: str) -> list[str]:
    return ["--role", "client", "--server", url, "--pair", "--yes", *extra]


def url_of(ps: PairServer) -> str:
    return f"http://127.0.0.1:{ps.port}"


def closed_port() -> int:
    s = socket.socket()
    s.bind(("127.0.0.1", 0))
    port = s.getsockname()[1]
    s.close()
    return port


def files_under(root: Path) -> list[str]:
    if not root.exists():
        return []
    # 설정 잠금 파일(`worker.toml.lock`, M10 §13 22 행) 하나만 뺀다 — 비교는 그대로 정확하다
    return sorted(
        str(p.relative_to(root))
        for p in root.rglob("*")
        if p.is_file() and p.name != "worker.toml.lock"
    )


def exchange_route(
    coord: Coordinator,
    code: str,
    *,
    name: str = "build-01",
    pool: str = "default",
    count: int = 2,
    status: int = 200,
    kind: str | None = None,
    extra: dict[str, Any] | None = None,
) -> Callable[[Recorder, Seen], Any]:
    """코드를 아는 가짜 코디네이터의 교환 답 — 응답 MAC 은 그 코드 키로 계산한다. `kind` 를 주면
    답의 kind 를 바꾸고 MAC 도 그 kind 로 다시 계산한다(PI34 b)."""

    def route(r: Recorder, s: Seen) -> Any:
        doc = json.loads(s.body)
        key = cp.pair_code_key(cp.normalize_pair_code(code))
        k = kind or doc["kind"]
        p = pool if k == "worker" else None
        c = count if k == "worker" else None
        sn = secrets.token_hex(32)
        mac = cp.exchange_response_mac(
            key,
            kind=k,
            host_name=doc["host_name"],
            worker_nonce=doc["worker_nonce"],
            server_nonce=sn,
            name=name,
            pool=p,
            presets_count=c,
            token=coord.token,
            pair_secret=coord.pair_secret,
        )
        out = {
            "v": 1,
            "name": name,
            "kind": k,
            "pool": p,
            "presets_count": c,
            "token": coord.token,
            "pair_secret": coord.pair_secret,
            "server_nonce": sn,
            "mac": mac,
            **(extra or {}),
        }
        return jbody(status, out)

    return route


def fake_coordinator(rec: Recorder, coord: Coordinator, code: str, **kw: Any) -> None:
    rec.routes[("POST", "/pair/exchange")] = exchange_route(coord, code, **kw)
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()


def no_secret_in(text: str, *secrets_: str) -> None:
    for s in secrets_:
        assert s not in text


# ════════════════════════════════════════════════════════════════════════════
# 진짜 서버와 끝까지
# ════════════════════════════════════════════════════════════════════════════


def test_pi24_pi17_worker_pair_writes_a_0600_worker_toml_the_server_issued(ps, cfg):
    """PI24 · PI17(PR4) · PI42: 진짜 서버의 창 하나로 짝짓는다. 쓴 파일은 umask 가 느슨해도
    0600 이고 서버가 발급한 토큰 · `pair_secret` · 창의 풀 · 토큰 이름을 담는다. stdout 은 쓴
    파일 경로뿐이고 코드 · 토큰 · `pair_secret` 은 어디에도 찍히지 않는다. 끝줄은 TR13 개정."""
    win = ps.opened("worker", pool="lin")
    fake = Fake(win["code"].lower())  # 소문자 · 대시도 정규화된다(PI38)
    old = os.umask(0)
    try:
        code = go(fake, *worker(url_of(ps)))
    finally:
        os.umask(old)
    assert code == 0, fake.text
    path = cfg / "worker.toml"
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    doc = tomllib.loads(path.read_text(encoding="utf-8"))
    info = ps.store.verify_token(doc["token"])
    assert info is not None and (info.kind, info.pool, info.name) == ("worker", "lin", doc["name"])
    assert doc["name"] == "build-01"  # host_name 은 호스트 이름의 첫 조각
    assert (doc["server"], doc["pool"]) == (url_of(ps), "lin")
    parsed = cp.parse_pair_secret(doc["pair_secret"])
    assert parsed is not None and parsed[0] == info.pair_id
    loaded = load_worker_config(path, environ={})
    assert loaded.pair_secret == doc["pair_secret"] and loaded.token == doc["token"]
    service = cfg / "service" / f"{LABEL}.plist"
    assert fake.out.getvalue().splitlines() == [str(path), str(service)]
    err = fake.err.getvalue()
    assert f"paired with {url_of(ps)} as 'build-01' · pool lin · " in err, err
    assert "presets can come here · results go back to the coordinator and the requester's" in err
    last = err.strip().splitlines()[-1]
    assert last.startswith("then: start the service, then run `") and "doctor --role worker" in last
    assert "put the worker token in" not in err and "rcm token add" not in err
    assert RESTART not in err and "Traceback" not in err
    no_secret_in(fake.text, *code_forms(win["code"]), doc["token"], doc["pair_secret"])
    assert ps.app.pair_window_state("worker")["state"] == "used"
    assert [f for f in files_under(cfg) if f.endswith(".tmp")] == []


def test_pi24_a_b_client_pair_writes_a_0600_client_toml(ps, cfg):
    """PI24 (a) (b): client 창 + `--role client --pair` → kind client, 풀 없음, 0600 의
    `client.toml` 에 `server` · `token` · `pair_secret`."""
    win = ps.opened("client")
    fake = Fake(win["code"], host="carol-laptop.local")
    old = os.umask(0o022)
    try:
        code = go(fake, *client(url_of(ps)))
    finally:
        os.umask(old)
    assert code == 0, fake.text
    path = cfg / "client.toml"
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    doc = tomllib.loads(path.read_text(encoding="utf-8"))
    info = ps.store.verify_token(doc["token"])
    assert info is not None and (info.kind, info.pool) == ("client", None)
    assert doc["server"] == url_of(ps)
    loaded = load_client_config(path, environ={})
    assert loaded.pair_secret == doc["pair_secret"] and loaded.token == doc["token"]
    assert fake.out.getvalue().splitlines() == [str(path)]
    err = fake.err.getvalue()
    assert f"paired with {url_of(ps)} as '{info.name}'" in err, err
    last = err.strip().splitlines()[-1]
    assert last.startswith("then: run `") and "doctor --role client" in last, last
    no_secret_in(fake.text, *code_forms(win["code"]), doc["token"], doc["pair_secret"])


def test_pi24_a_the_paired_client_token_is_refused_on_worker_routes(ps, cfg):
    win = ps.opened("client")
    assert go(Fake(win["code"]), *client(url_of(ps))) == 0
    token = tomllib.loads((cfg / "client.toml").read_text())["token"]
    req = urllib.request.Request(
        url_of(ps) + "/worker/spec", headers={"Authorization": f"Bearer {token}"}
    )
    with pytest.raises(urllib.error.HTTPError) as ei:
        urllib.request.urlopen(req, timeout=10)
    assert ei.value.code == 403


@pytest.mark.parametrize("typed", ["lower", "spaces"])
def test_pi38_lowercase_dashes_and_spaces_are_normalised(ps, cfg, typed):
    win = ps.opened("worker")
    flat = cp.normalize_pair_code(win["code"])
    if typed == "lower":
        text = cp.format_pair_code(flat).lower()
    else:
        text = f" {flat[:5]} {flat[5:]} "
    fake = Fake(text)
    assert go(fake, *worker(url_of(ps))) == 0, fake.text
    assert (cfg / "worker.toml").is_file()


BAD_SHAPES = [
    "ABCDE-FGH0K",
    "ABCDE-FGH1K",
    "ABCDE-FGH8K",
    "ABCDE-FGH9K",
    "ABCDEFGHJ",
    "ABCDEFGHJKL",
]


@pytest.mark.parametrize("bad", BAD_SHAPES)
def test_pi38_a_code_of_the_wrong_shape_is_exit_2_before_any_request(rec, cfg, bad):
    """PI38 · 변이 `code-format-not-prechecked`: 0 · 1 · 8 · 9 가 든 코드와 길이가 틀린 코드는
    요청을 하나도 보내지 않고 종료 2 다."""
    fake = Fake(bad)
    assert go(fake, *worker(rec.url)) == 2, fake.text
    assert WRONG_SHAPE in fake.err.getvalue()
    assert rec.seen == []
    assert files_under(cfg) == []


def test_pi38_wrong_shapes_do_not_count_against_the_window(ps, cfg):
    """PI38: 모양이 틀린 코드는 창의 실패로 세지 않는다 — 다섯 번 넘게 쳐도 창은 열린 채이고 그
    뒤 맞는 코드가 짝짓는다."""
    win = ps.opened("worker")
    for bad in BAD_SHAPES:
        assert go(Fake(bad), *worker(url_of(ps))) == 2
    state = ps.app.pair_window_state("worker")
    assert (state["state"], state["failures"]) == ("open", 0)
    fake = Fake(win["code"])
    assert go(fake, *worker(url_of(ps))) == 0, fake.text


def test_pi43_a_wrong_code_on_the_real_server_is_the_fixed_404_line(ps, cfg):
    ps.opened("worker")
    fake = Fake(new_code())
    assert go(fake, *worker(url_of(ps))) == 1
    assert WRONG_OR_USED in fake.err.getvalue(), fake.err.getvalue()
    assert files_under(cfg) == []
    assert ps.app.pair_window_state("worker")["failures"] == 1


def test_pi43_name_taken_on_the_real_server_saves_nothing_and_leaves_the_window(ps, cfg):
    """PI43 409: 증명은 맞지만 그 이름(`build-02`)의 토큰이 이미 있다 — 파일 0, 종료 1, 창은 열린
    채이고 실패 수가 그대로다."""
    win = ps.opened("worker")
    fake = Fake(win["code"], host="build-02.lan")
    assert go(fake, *worker(url_of(ps))) == 1
    err = fake.err.getvalue()
    assert (
        "the coordinator already has a token named 'build-02' — on the coordinator: rcm pair "
        "--cancel --worker, then rcm pair --worker --name <another name> (or --name build-02 "
        "--replace); nothing was saved"
    ) in err, err
    assert files_under(cfg) == []
    state = ps.app.pair_window_state("worker")
    assert (state["state"], state["failures"]) == ("open", 0)


# ════════════════════════════════════════════════════════════════════════════
# 교환 오류 표(§4.6) — 응답을 고른 서버
# ════════════════════════════════════════════════════════════════════════════

NO_WINDOW = {"error": "no open pairing window for that code", "code": "no_pairing_window"}


def _answer(case: str, coord: Coordinator, code: str, other: Recorder) -> Any:
    if case == "200-mac-from-another-code":
        return exchange_route(coord, new_code())
    if case == "200-kind-admin":
        return exchange_route(coord, code, kind="admin")
    if case == "200-over-4-kib":
        return lambda r, s: jbody(200, {"pad": "x" * 5000})
    if case == "200-deep":
        return lambda r, s: (200, {"Content-Type": "application/json"}, b"[" * 5000)
    if case == "200-not-json":
        return lambda r, s: (200, {"Content-Type": "text/html"}, b"<html>hi</html>")
    if case == "404-fixed":
        return lambda r, s: jbody(404, NO_WINDOW)
    if case == "404-old-server":
        return lambda r, s: jbody(404, {"error": "not found", "hint": "GET /api/status"})
    if case == "405-old-server":
        return lambda r, s: jbody(405, {"error": "method not allowed"})
    if case == "400-bad-pair-request":
        return lambda r, s: jbody(400, {"error": "bad pairing request", "code": "bad_pair_request"})
    if case == "409-name-taken":
        return lambda r, s: jbody(
            409,
            {
                "error": "the coordinator already has a token named 'build-01'",
                "code": "name_taken",
                "name": "build-01",
            },
        )
    if case == "409-carrying-a-valid-answer":
        # 변이 `setup-saves-on-409`: 409 본문이 코드를 아는 응답(맞는 MAC)을 싣고 있어도 쓰지
        # 않는다
        return exchange_route(coord, code, status=409, extra={"code": "name_taken"})
    if case == "413":
        return lambda r, s: jbody(413, {"error": "pairing body larger than 1024 bytes"})
    if case == "429":
        return lambda r, s: jbody(429, {"error": "too many requests"})
    if case == "503-pair-failed":
        return lambda r, s: jbody(503, {"error": "could not store", "code": "pair_failed"})
    if case == "503-busy":
        return lambda r, s: jbody(503, {"error": "server busy"})
    if case == "500":
        return lambda r, s: jbody(500, {"error": "boom"})
    if case == "307":
        return lambda r, s: (307, {"Location": other.url + "/pair/exchange"}, b"")
    if case == "drop":
        return lambda r, s: "drop"
    raise AssertionError(case)


EXCHANGE_TABLE = [
    ("200-mac-from-another-code", DOES_NOT_KNOW),
    ("200-kind-admin", DOES_NOT_KNOW),
    ("200-over-4-kib", DOES_NOT_KNOW),
    ("200-deep", DOES_NOT_KNOW),
    ("200-not-json", DOES_NOT_KNOW),
    ("404-fixed", WRONG_OR_USED),
    ("404-old-server", OLD_SERVER),
    ("405-old-server", OLD_SERVER),
    ("400-bad-pair-request", MALFORMED),
    ("409-name-taken", "the coordinator already has a token named 'build-01' — on the"),
    ("409-carrying-a-valid-answer", "the coordinator already has a token named 'build-01'"),
    ("413", "the coordinator answered 413: pairing body larger than 1024 bytes — nothing was"),
    ("429", "the coordinator answered 429: too many requests — nothing was saved"),
    ("503-pair-failed", STORE_FAILED),
    ("503-busy", NO_ANSWER),
    ("500", NO_ANSWER),
    ("307", "the coordinator answered 307"),
    ("drop", NO_ANSWER),
]


@pytest.mark.parametrize(("case", "line"), EXCHANGE_TABLE, ids=[c for c, _ in EXCHANGE_TABLE])
def test_pi43_the_exchange_error_table(rec, other, coord, cfg, case, line):
    """PI43 · PI34 · PI8 (b) · 변이 `setup-saves-on-409` · `setup-old-server-404-as-wrong-code` ·
    `exchange-response-mac-not-checked`: 행마다 §4.6 의 종료 코드 · 문장이고 200 · MAC 맞음 밖에서는
    파일이 생기지 않는다. traceback 은 없다. 307 은 따라가지 않는다."""
    code = new_code()
    rec.routes[("POST", "/pair/exchange")] = _answer(case, coord, code, other)
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    fake = Fake(code)
    assert go(fake, *worker(rec.url)) == 1, fake.text
    err = fake.err.getvalue()
    assert line in err, err
    assert "Traceback" not in err and "Error:" not in err
    assert files_under(cfg) == []
    assert rec.paths() == ["POST /pair/exchange"]  # 교환 하나뿐 — hello 도 없다
    assert other.seen == []
    if case in ("drop", "500", "503-busy"):
        assert "build-01" not in err  # 이름을 모르므로 이름을 지어 말하지 않는다(PI8 b)
    no_secret_in(fake.text, *code_forms(code), coord.token, coord.pair_secret)


def test_pi43_connection_refused_before_sending_is_cannot_reach(cfg):
    url = f"http://127.0.0.1:{closed_port()}"
    fake = Fake(new_code())
    assert go(fake, *worker(url)) == 1
    assert f"cannot reach {url} — nothing was sent" in fake.err.getvalue(), fake.err.getvalue()
    assert files_under(cfg) == []


class TickingClock:
    """부를 때마다 `step` 초씩 가는 단조 시계 — 소켓 읽기 하나가 시계를 한 번 본다."""

    def __init__(self, step: float = 1.0, t: float = 1000.0) -> None:
        self.t, self.step = t, step

    def __call__(self) -> float:
        self.t += self.step
        return self.t


def test_pi43_a_dripping_answer_stops_at_the_exchange_deadline(rec, cfg, monkeypatch):
    """PI43 흘리기: 머리 뒤에 본문을 조금씩 흘리는 서버도 `PAIR_EXCHANGE_DEADLINE_SECONDS` 뒤
    「no answer after the request was sent」 종료 1 이다. 시한 상수를 줄이고 주입한 시계
    (소켓 읽기마다 1초)로 잰다 — 진짜 30초를 기다리지 않는다."""
    monkeypatch.setattr(rc, "PAIR_EXCHANGE_DEADLINE_SECONDS", 10.0)
    rec.routes[("POST", "/pair/exchange")] = lambda r, s: "drip"
    fake = Fake(new_code(), clock=TickingClock())
    assert go(fake, *worker(rec.url)) == 1
    assert NO_ANSWER in fake.err.getvalue(), fake.err.getvalue()
    assert files_under(cfg) == []


def test_pi43_name_and_code_are_not_setup_flags(cfg, capsys):
    """PI43 · PI17: `--name` · `--code` 는 argparse 가 모르는 인자로 종료 2 — 코드는 인자로 받지
    않는다."""
    for flag in ("--name", "--code"):
        with pytest.raises(SystemExit) as ei:
            cli.main(
                ["setup", "--role", "worker", "--server", "http://127.0.0.1:1", "--pair", flag, "x"]
            )
        assert ei.value.code == 2
        assert "unrecognized arguments" in capsys.readouterr().err
    assert files_under(cfg) == []


def test_pi43_the_sent_host_name_is_the_first_label_cut_to_64(rec, coord, cfg):
    code = new_code()
    fake_coordinator(rec, coord, code)
    fake = Fake(code, host="h" * 70 + ".example.lan")
    assert go(fake, *worker(rec.url)) == 0, fake.text
    sent = json.loads(rec.seen[0].body)
    assert sent["host_name"] == "h" * 64
    assert set(sent) == {"v", "kind", "host_name", "worker_nonce", "proof"}
    assert (sent["v"], sent["kind"]) == (1, "worker")


# ════════════════════════════════════════════════════════════════════════════
# 교환 사칭자 · 코드가 망에 나가지 않음 · 경고
# ════════════════════════════════════════════════════════════════════════════


def test_pi21_pi34_the_code_never_crosses_the_network(rec, coord, cfg):
    """PI21 · PI34 · 변이 `exchange-sends-code`: setup 이 보낸 바이트(경로 · 머리 · 본문)에 코드가
    한 번도 없다 — 친 꼴 · 대문자 · `-` 없는 꼴 · 소문자 모두."""
    code = new_code()
    fake_coordinator(rec, coord, code)
    typed = cp.format_pair_code(code).lower()
    assert go(Fake(typed), *worker(rec.url)) == 0
    assert rec.paths() == ["POST /pair/exchange", "POST /pair/hello"]
    for s in rec.seen:
        sent = f"{s.method} {s.path}\n{s.headers}\n".encode() + s.body
        for form in code_forms(code):
            assert form.encode() not in sent, s.path
        assert not any(k.lower() == "authorization" for k in s.headers)


@pytest.mark.parametrize("case", ["mac-from-another-code", "kind-admin"])
def test_pi34_an_impostor_exchange_server_gets_no_file(rec, coord, cfg, case):
    """PI34 (a) (b): 가짜 교환 서버의 200 — 코드를 모르고 만든 MAC, kind 를 admin 으로 바꾼 답 —
    에는 파일이 0 이고 종료 1 「answered but does not know this code — nothing was saved」."""
    code = new_code()
    route = (
        exchange_route(coord, new_code())
        if case == "mac-from-another-code"
        else (exchange_route(coord, code, kind="admin"))
    )
    rec.routes[("POST", "/pair/exchange")] = route
    fake = Fake(code)
    assert go(fake, *worker(rec.url)) == 1
    assert f"the server at {rec.url} {DOES_NOT_KNOW}" in fake.err.getvalue()
    assert files_under(cfg) == []
    assert not (cfg / "worker.toml").exists()


def test_pi6_pi21_a_name_url_through_a_relay_passes_and_warns(tmp_path, cfg, monkeypatch):
    """PI6 · PI21: 워커 URL 이 이름이고(`http://pair.example:<port>`, 이름 풀이를 주입) 그 이름을
    가로챈 중계가 교환과 hello 를 본문 그대로 진짜 서버에 넘긴다 — 중계는 통과한다(결정 282 의
    남는 위험). setup 은 stderr 에 평문 경고와 이름 URL 경고를 낸다."""
    relay = Recorder()
    port = relay.httpd.server_address[1]
    real = PairServer(tmp_path / "relayed", public_url=f"http://pair.example:{port}")
    try:

        def forward(r: Recorder, s: Seen) -> Any:
            req = urllib.request.Request(
                f"http://127.0.0.1:{real.port}{s.path}",
                data=s.body,
                method=s.method,
                headers={"Content-Type": "application/json"},
            )
            try:
                with urllib.request.urlopen(req, timeout=10) as resp:
                    return resp.status, {"Content-Type": "application/json"}, resp.read()
            except urllib.error.HTTPError as e:
                return e.code, {"Content-Type": "application/json"}, e.read()

        relay.routes[("POST", "/pair/exchange")] = forward
        relay.routes[("POST", "/pair/hello")] = forward
        resolve = socket.getaddrinfo

        def fake_resolve(host: Any, *a: Any, **kw: Any) -> Any:
            return resolve("127.0.0.1" if host == "pair.example" else host, *a, **kw)

        monkeypatch.setattr(socket, "getaddrinfo", fake_resolve)
        win = real.opened("worker")
        fake = Fake(win["code"])
        url = f"http://pair.example:{port}"
        assert go(fake, *worker(url)) == 0, fake.text
        err = fake.err.getvalue()
        assert SECRET_PLAIN in err and NAME_URL in err
        assert relay.paths() == ["POST /pair/exchange", "POST /pair/hello"]
        assert tomllib.loads((cfg / "worker.toml").read_text())["server"] == url
    finally:
        real.close()
        relay.close()


def test_pi21_a_loopback_url_has_no_plain_text_warning(rec, coord, cfg):
    code = new_code()
    fake_coordinator(rec, coord, code)
    fake = Fake(code)
    assert go(fake, *worker(rec.url)) == 0
    assert SECRET_PLAIN not in fake.err.getvalue() and NAME_URL not in fake.err.getvalue()


# ════════════════════════════════════════════════════════════════════════════
# 순서: scrypt ⓪ → 있는 파일 ① → 코드 ② → 교환 ③ → 검사 ④ → 쓰기 ⑤ → 주소 확인 ⑥
# ════════════════════════════════════════════════════════════════════════════


def test_pi50_b_without_scrypt_setup_is_exit_2_before_asking_for_the_code(rec, cfg, monkeypatch):
    """PI50 (b) · 변이 `setup-scrypt-missing-crashes`: `hashlib.scrypt` 가 없으면 코드를 읽기
    전에(파일 검사보다도 먼저) 종료 2 와 그 문장이다. `AttributeError` · traceback 은 없다."""
    monkeypatch.delattr(hashlib, "scrypt")
    for existing in (False, True):
        if existing:
            cfg.mkdir(parents=True)
            (cfg / "worker.toml").write_text('server = "http://x:1"\n')
        fake = Fake(new_code())
        assert go(fake, *worker(rec.url)) == 2, fake.text
        err = fake.err.getvalue()
        assert NO_SCRYPT in err, err
        assert "AttributeError" not in err and "Traceback" not in err
        assert fake.stdin.tell() == 0
    assert rec.seen == []


def test_an_existing_config_is_refused_before_the_code_is_read(rec, cfg):
    """① 쓸 파일이 이미 있으면 `--force` 없이 교환 전에 거절한다(종료 1) — 코드를 읽지 않고
    요청도 없다."""
    cfg.mkdir(parents=True)
    path = cfg / "worker.toml"
    path.write_text('server = "http://x:1"\n')
    fake = Fake(new_code())
    assert go(fake, *worker(rec.url)) == 1
    assert "exists — pass --force config to replace it" in fake.err.getvalue()
    assert fake.stdin.tell() == 0 and rec.seen == []
    assert path.read_text() == 'server = "http://x:1"\n'


def test_pi19_b_force_over_an_old_config_prints_the_restart_line(rec, coord, cfg):
    """PI19 (b): `--force` 로 있던 설정을 바꿨으면 완료 줄 다음에 「restart the worker service」."""
    cfg.mkdir(parents=True)
    (cfg / "worker.toml").write_text('server = "http://x:1"\ntoken = "old"\n')
    code = new_code()
    fake_coordinator(rec, coord, code)
    fake = Fake(code)
    assert go(fake, *worker(rec.url, "--force")) == 0, fake.text
    lines = fake.err.getvalue().splitlines()
    done = [i for i, ln in enumerate(lines) if ln.startswith("paired with ")]
    assert len(done) == 1, lines
    assert lines[done[0] + 1] == RESTART, lines
    doc = tomllib.loads((cfg / "worker.toml").read_text())
    assert doc["token"] == coord.token


def test_without_an_old_config_there_is_no_restart_line(rec, coord, cfg):
    code = new_code()
    fake_coordinator(rec, coord, code)
    fake = Fake(code)
    assert go(fake, *worker(rec.url, "--force")) == 0, fake.text
    assert RESTART not in fake.err.getvalue()


def test_pool_is_not_needed_with_pair_and_a_different_pool_is_exit_2(rec, coord, cfg):
    """`--pair` 면 `--yes` 에서 `--pool` 이 필요 없다(창이 정한다). 주면 창의 풀과 다를 때 종료 2
    — 파일은 없고, 발급된 토큰을 폐기하라고 말한다."""
    code = new_code()
    fake_coordinator(rec, coord, code, pool="lin")
    fake = Fake(code)
    assert go(fake, *worker(rec.url, "--pool", "mac")) == 2, fake.text
    err = fake.err.getvalue()
    assert "--pool mac" in err and "'lin'" in err and "rcm token revoke build-01" in err, err
    assert files_under(cfg) == []
    rec.seen.clear()
    fake = Fake(code)
    assert go(fake, *worker(rec.url, "--pool", "lin")) == 0, fake.text
    assert tomllib.loads((cfg / "worker.toml").read_text())["pool"] == "lin"


def test_the_address_check_failure_keeps_the_file_and_exits_1(rec, coord, cfg):
    """⑥ 주소 확인: 저장한 URL 의 hello 가 421(`refused_address`)이면 파일은 둔 채 stderr 에 이유와
    고치는 법, 종료 1."""
    code = new_code()
    fake_coordinator(rec, coord, code)
    rec.routes[("POST", "/pair/hello")] = lambda r, s: jbody(
        421,
        {"error": "this server does not answer to that address", "code": "host_not_this_server"},
    )
    fake = Fake(code)
    assert go(fake, *worker(rec.url)) == 1, fake.text
    err = fake.err.getvalue()
    assert "set public_url on the coordinator, then rcm worker --check" in err, err
    assert "paired with " not in err
    path = cfg / "worker.toml"
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    assert tomllib.loads(path.read_text())["token"] == coord.token
    no_secret_in(fake.text, coord.token, coord.pair_secret)


def test_a_file_that_cannot_be_written_names_the_token_to_revoke(rec, coord, cfg, monkeypatch):
    """교환 오류 표 마지막 행: 200 인데 파일을 쓰지 못함 → 종료 1 「issued as '<name>' but not saved
    — on the coordinator: rcm token revoke <name>, then open a new window」."""
    code = new_code()
    fake_coordinator(rec, coord, code)

    def full(path: Path, data: bytes, mode: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(setup, "write_synced", full)
    fake = Fake(code)
    assert go(fake, *worker(rec.url)) == 1
    err = fake.err.getvalue()
    assert (
        "issued as 'build-01' but not saved — on the coordinator: rcm token revoke build-01, then "
        "open a new window"
    ) in err, err
    assert not (cfg / "worker.toml").exists()


def test_pi17_the_code_comes_from_the_terminal_prompt_on_a_tty(rec, coord, cfg):
    """PI17: TTY 면 `getpass` 프롬프트로 받는다(되울리지 않는다) — stdin 을 읽지 않는다."""
    code = new_code()
    fake_coordinator(rec, coord, code)
    prompts: list[str] = []

    def read_code(prompt: str) -> str:
        prompts.append(prompt)
        return code

    fake = Fake(None, interactive=lambda: True, read_code=read_code)
    assert go(fake, *worker(rec.url)) == 0, fake.text
    assert prompts == ["pairing code (from rcm pair): "]
    assert fake.stdin.tell() == 0
    no_secret_in(fake.text, *code_forms(code))


def test_no_code_on_stdin_is_a_usage_error(rec, cfg):
    fake = Fake(None)
    assert go(fake, *worker(rec.url)) == 2
    assert "no pairing code" in fake.err.getvalue()
    assert rec.seen == []


def test_pair_is_only_for_the_worker_and_client_roles(tmp_path, cfg):
    fake = Fake(new_code())
    argv = [
        "--role",
        "coordinator",
        "--bind",
        "127.0.0.1",
        "--port",
        "18799",
        "--data-dir",
        str(tmp_path / "srv"),
        "--no-advertise",
        "--yes",
        "--pair",
    ]
    assert go(fake, *argv) == 2
    assert "--pair is for --role worker or --role client" in fake.err.getvalue()
    assert files_under(cfg) == []


# ════════════════════════════════════════════════════════════════════════════
# 코디네이터 setup 이 찍는 워커 명령(R12 · TR27) · 짝짓지 않는 길은 그대로
# ════════════════════════════════════════════════════════════════════════════


@pytest.mark.parametrize("role", ["coordinator", "coordinator-worker"])
def test_pi42_e_the_coordinator_setup_prints_rcm_pair_first(tmp_path, cfg, role):
    """PI42 (e) · R12: 코디네이터 setup 은 「add a worker: rcm pair --worker (then on the worker:
    rcm setup --role worker --pair --server <URL>)」 을 먼저, 「without pairing: rcm token add …
    --worker」 를 그다음에 찍는다."""
    fake = Fake(None)
    argv = [
        "--role",
        role,
        "--bind",
        "127.0.0.1",
        "--port",
        "18799",
        "--data-dir",
        str(tmp_path / "srv"),
        "--label",
        "test.rcm.pair-server",
        "--no-advertise",
        "--yes",
    ]
    assert go(fake, *argv) == 0, fake.text
    lines = [ln.strip() for ln in fake.err.getvalue().splitlines()]
    pairs = [i for i, ln in enumerate(lines) if ln.startswith("add a worker: ")]
    plains = [i for i, ln in enumerate(lines) if ln.startswith("without pairing: ")]
    assert len(pairs) == len(plains) == 1, lines
    pair, plain = pairs[0], plains[0]
    assert pair < plain
    assert lines[pair] == (
        f"add a worker: {RCM} pair --worker (then on the worker: rcm setup --role worker --pair "
        "--server <URL>)"
    )
    config = cfg / "server.toml"
    assert (
        lines[plain] == f"without pairing: {RCM} token --config {config} add WORKER_NAME --worker"
    )


def test_an_unpaired_worker_setup_still_prints_the_token_lines(cfg):
    """기존 setup 경로는 바뀌지 않는다 — `--pair` 없는 워커 setup 은 토큰 줄과 TR13 끝줄 그대로."""
    fake = Fake(None)
    argv = [
        "--role",
        "worker",
        "--server",
        "http://127.0.0.1:1",
        "--pool",
        "p1",
        "--lanes",
        "1",
        "--label",
        LABEL,
        "--yes",
    ]
    assert go(fake, *argv) == 0, fake.text
    err = fake.err.getvalue()
    assert "rcm token add WORKER_NAME --worker" in err
    assert "then: put the worker token in, start the service, and run `" in err
    assert "paired with" not in err


# 앞 PR 들의 안내 문장이 가리키는 명령 — 실제 플래그로 읽혀야 한다(P2-2 할 일 6)
GUIDANCE = [
    # client.hello_sentence · client_hello_sentence · A1 · A7 · PAIR_PROOF_REQUIRED
    ["setup", "--role", "worker", "--pair"],
    ["setup", "--role", "client", "--pair"],
    # rcm init worker 의 첫 줄 · config 의 pair_secret 꼴 오류
    ["setup", "--role", "worker", "--pair", "--server", "http://h:8787", "--force"],
    # 죽은 세션 큐 줄(remote_worker) · 이 setup 의 409 name_taken 줄
    ["pair", "--worker", "--name", "build-01", "--replace"],
    ["pair", "--cancel", "--worker"],
    ["pair", "--cancel", "--client"],
    # 템플릿 머리 주석 · README · configuration
    ["pair", "--worker", "--pool", "linux"],
    ["pair", "--client"],
]


@pytest.mark.parametrize("argv", GUIDANCE, ids=[" ".join(a) for a in GUIDANCE])
def test_the_commands_the_guidance_names_parse_with_the_real_flags(argv):
    """안내 문장이 말하는 `rcm setup …` · `rcm pair …` 이 rcm 의 파서와 운영 보호 훅의 파서(setup)
    둘 다에서 읽힌다."""
    from remote_ci_monitor.core import setup as core

    args = cli.build_parser().parse_args(argv)
    assert args.command == argv[0]
    if argv[0] == "setup":
        assert core.parse_args(argv[1:]).pair is True


# ════════════════════════════════════════════════════════════════════════════
# P3 1라운드: 교환을 보낸 뒤의 Ctrl-C · Issued 의 repr
# ════════════════════════════════════════════════════════════════════════════

MAY_BE_ISSUED = (
    "a token may have been issued: on the coordinator check rcm token list (paired from) and "
    "revoke it, then open a new window"
)


def test_p3r1_3_ctrl_c_after_the_exchange_was_sent_says_a_token_may_be_issued(
    rec, coord, cfg, monkeypatch
):
    """P3 1라운드 3: 교환 요청을 보낸 뒤 답을 읽는 사이의 Ctrl-C — 코디네이터가 이미 토큰을
    냈을 수 있다. 「nothing was written」 에 「보낸 뒤 답 없음」 줄의 폐기 힌트가 붙는다."""
    code = new_code()
    fake_coordinator(rec, coord, code)

    def interrupted(*a: Any, **k: Any) -> Any:
        raise KeyboardInterrupt

    monkeypatch.setattr(rc, "read_bounded_json", interrupted)
    fake = Fake(code)
    assert go(fake, *worker(rec.url)) == 130, fake.text
    err = fake.err.getvalue()
    assert "interrupted — nothing was written" in err, err
    assert MAY_BE_ISSUED in err, err
    assert rec.paths() == ["POST /pair/exchange"]
    assert files_under(cfg) == []
    no_secret_in(fake.text, *code_forms(code), coord.token, coord.pair_secret)


def test_p3r1_3_ctrl_c_before_the_exchange_says_nothing_about_a_token(rec, coord, cfg):
    """P3 1라운드 3 의 반대쪽: 코드를 읽는 사이의 Ctrl-C 는 아무것도 보내지 않았다 — 힌트 없음."""
    fake_coordinator(rec, coord, new_code())

    class Stdin:
        def readline(self) -> str:
            raise KeyboardInterrupt

    fake = Fake(None, stdin=Stdin())
    assert go(fake, *worker(rec.url)) == 130, fake.text
    err = fake.err.getvalue()
    assert "interrupted — nothing was written" in err, err
    assert "may have been issued" not in err, err
    assert rec.paths() == []


def test_p3r1_6_issued_does_not_show_the_token_or_the_pair_secret_in_its_repr():
    """P3 1라운드 6: `Issued` 의 repr(예외 · 디버그 출력)에 토큰 · `pair_secret` 이 없다."""
    token, secret = secrets.token_hex(16), secrets.token_hex(16)
    issued = setup.Issued(
        name="build-01", pool="default", presets_count=2, token=token, pair_secret=secret
    )
    shown = repr(issued)
    assert "build-01" in shown
    assert token not in shown and secret not in shown, shown


# ════════════════════════════════════════════════════════════════════════════
# P5 1라운드 엣지 감사(G1 · G2 · G3 · G6 · G7) · P3 2라운드 LOW
# ════════════════════════════════════════════════════════════════════════════

OLD_CONFIG = 'server = "http://x:1"\ntoken = "old-token-value"\n'


def old_worker_config(cfg: Path) -> Path:
    cfg.mkdir(parents=True, exist_ok=True)
    path = cfg / "worker.toml"
    path.write_text(OLD_CONFIG)
    path.chmod(0o600)
    return path


def test_g1_force_keeps_the_old_bytes_when_the_exchange_fails(rec, coord, cfg):
    """G1: `--force` 로 덮어쓰려다 교환이 실패하면(틀린 코드의 404) 옛 설정은 바이트 그대로다 —
    교환은 쓰기 전이다. 임시 파일도 남지 않는다."""
    path = old_worker_config(cfg)
    rec.routes[("POST", "/pair/exchange")] = lambda r, s: jbody(404, NO_WINDOW)
    fake = Fake(new_code())
    assert go(fake, *worker(rec.url, "--force")) == 1, fake.text
    assert WRONG_OR_USED in fake.err.getvalue()
    assert path.read_text() == OLD_CONFIG
    assert files_under(cfg) == ["worker.toml"]


def test_g1_force_keeps_the_old_bytes_when_the_write_fails_midway(rec, coord, cfg, monkeypatch):
    """G1 · 변이 `setup-pair-write-in-place`: 쓰는 도중(`fsync`)에 실패해도 옛 설정은 바이트 ·
    권한 그대로다 — `write_synced` 는 옆의 임시 파일에 쓰고 이름을 바꾼다. 임시 파일은 남지 않고,
    발급된 토큰을 폐기하라고 말한다."""
    path = old_worker_config(cfg)
    code = new_code()
    fake_coordinator(rec, coord, code)

    def no_space(fd: int) -> None:
        raise OSError(28, "No space left on device")

    monkeypatch.setattr(os, "fsync", no_space)
    fake = Fake(code)
    assert go(fake, *worker(rec.url, "--force")) == 1, fake.text
    monkeypatch.undo()
    err = fake.err.getvalue()
    assert "rcm token revoke build-01" in err, err
    assert path.is_file(), files_under(cfg)  # 제자리 쓰기는 실패한 뒤 파일째 지운다
    assert path.read_text() == OLD_CONFIG
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    assert files_under(cfg) == ["worker.toml"]
    no_secret_in(fake.text, coord.token, coord.pair_secret)


def test_g2_force_with_a_failed_address_check_still_says_restart_the_worker(rec, coord, cfg):
    """G2 · 변이 `setup-restart-line-only-on-success`: `--force` 로 워커 설정을 바꿨는데 ⑥ 주소
    확인이 실패해도 설정은 바뀌었다 — 도는 워커는 옛(폐기됐을 수 있는) 토큰을 쥐고 있으므로
    「restart the worker service」 줄이 나온다."""
    old_worker_config(cfg)
    code = new_code()
    fake_coordinator(rec, coord, code)
    rec.routes[("POST", "/pair/hello")] = lambda r, s: jbody(
        421,
        {"error": "this server does not answer to that address", "code": "host_not_this_server"},
    )
    fake = Fake(code)
    assert go(fake, *worker(rec.url, "--force")) == 1, fake.text
    lines = fake.err.getvalue().splitlines()
    failed = [i for i, ln in enumerate(lines) if "but the address check failed" in ln]
    assert len(failed) == 1, lines
    assert lines[failed[0] + 1] == RESTART, lines
    assert tomllib.loads((cfg / "worker.toml").read_text())["token"] == coord.token


@pytest.mark.parametrize(
    ("raised", "line"),
    [
        (KeyboardInterrupt, "but the address check was interrupted"),
        (RuntimeError("boom"), "but the address check failed: RuntimeError: boom"),
    ],
    ids=["ctrl-c", "unexpected-error"],
)
def test_g3_an_interrupted_or_crashing_address_check_keeps_the_file_and_exits_1(
    rec, coord, cfg, monkeypatch, raised, line
):
    """G3 · 변이 `setup-address-check-interrupt-passes` · `setup-address-check-crash-passes`: ⑥
    주소 확인 중의 Ctrl-C · 예기치 않은 예외 — 파일은 남고 종료 1, 성공 줄은 없다."""
    code = new_code()
    fake_coordinator(rec, coord, code)

    def hello(*a: Any, **k: Any) -> Any:
        raise raised

    monkeypatch.setattr(rc, "pair_hello", hello)
    fake = Fake(code)
    assert go(fake, *worker(rec.url)) == 1, fake.text
    err = fake.err.getvalue()
    assert f"saved {cfg / 'worker.toml'}, {line}" in err, err
    assert "paired with " not in err and "Traceback" not in err
    path = cfg / "worker.toml"
    assert oct(path.stat().st_mode & 0o777) == "0o600"
    assert tomllib.loads(path.read_text())["token"] == coord.token
    no_secret_in(fake.text, coord.token, coord.pair_secret)


def test_g6_a_config_path_that_is_a_symlink_is_refused_before_the_code_is_read(
    rec, coord, cfg, tmp_path
):
    """G6 · 변이 `setup-pair-writes-over-a-link`: 설정 경로가 심볼릭 링크(dotfiles)면 `os.replace`
    가 링크를 일반 파일로 바꾸고 링크 대상에는 옛 토큰이 남는다. 그래서 교환 전에(코드를 읽기
    전에, 토큰이 발급되기 전에) 거절하고 대상 경로를 `--config` 로 주라고 말한다. 그 경로로는
    짝짓기가 되고 링크는 새 설정을 가리킨다."""
    dotfiles = tmp_path / "dotfiles"
    dotfiles.mkdir()
    target = dotfiles / "worker.toml"
    target.write_text(OLD_CONFIG)
    target.chmod(0o600)
    cfg.mkdir(parents=True)
    link = cfg / "worker.toml"
    link.symlink_to(target)
    code = new_code()
    fake_coordinator(rec, coord, code)
    real = target.resolve()
    for extra in ((), ("--force",)):
        fake = Fake(code)
        assert go(fake, *worker(rec.url, *extra)) == 1, fake.text
        err = fake.err.getvalue()
        assert f"{link} is a symbolic link to {real}" in err, err
        assert f"--config {real}" in err and "nothing was written" in err, err
        assert fake.stdin.tell() == 0 and rec.seen == []
        assert link.is_symlink() and target.read_text() == OLD_CONFIG
    fake = Fake(code)
    assert go(fake, *worker(rec.url, "--force", "--config", str(real))) == 0, fake.text
    assert link.is_symlink() and link.resolve() == real
    assert tomllib.loads(link.read_text())["token"] == coord.token
    assert oct(real.stat().st_mode & 0o777) == "0o600"


def test_g6_a_dangling_symlink_is_refused_too(rec, coord, cfg, tmp_path):
    """G6: 대상이 없는 링크도 같다 — `exists()` 는 거짓이지만 `os.replace` 는 링크를 바꾼다."""
    cfg.mkdir(parents=True)
    link = cfg / "worker.toml"
    link.symlink_to(tmp_path / "nowhere" / "worker.toml")
    fake = Fake(new_code())
    assert go(fake, *worker(rec.url)) == 1, fake.text
    assert f"{link} is a symbolic link to" in fake.err.getvalue(), fake.err.getvalue()
    assert link.is_symlink() and rec.seen == []


REVOKE_HINT = (
    "interrupted — nothing was written; issued as 'build-01' but not saved — on the coordinator: "
    "rcm token revoke build-01, then open a new window"
)


@pytest.mark.parametrize("where", ["after-the-answer", "before-the-write", "during-the-write"])
def test_g7_ctrl_c_after_a_verified_answer_names_the_token_to_revoke(
    rec, coord, cfg, monkeypatch, where
):
    """G7 · 변이 `setup-interrupt-after-exchange-no-revoke`: 검사를 통과한 답을 받은 뒤 · 쓰기 전 ·
    쓰는 중의 Ctrl-C 는 종료 130 이고 「issued as '<name>' but not saved — … rcm token revoke
    <name>」 을 말한다. 파일은 없고 값은 새지 않는다."""
    code = new_code()
    fake_coordinator(rec, coord, code)

    def interrupted(*a: Any, **k: Any) -> Any:
        raise KeyboardInterrupt

    if where == "after-the-answer":
        monkeypatch.setattr(setup, "_paired_config", interrupted)
    elif where == "during-the-write":
        monkeypatch.setattr(setup, "write_synced", interrupted)
    else:
        real = setup._check_production
        calls: list[int] = []

        def second_call_interrupted(*a: Any, **k: Any) -> Any:
            calls.append(1)
            if len(calls) == 2:  # 쓰기 직전의 두 번째 검사
                raise KeyboardInterrupt
            return real(*a, **k)

        monkeypatch.setattr(setup, "_check_production", second_call_interrupted)
    fake = Fake(code)
    assert go(fake, *worker(rec.url)) == 130, fake.text
    err = fake.err.getvalue()
    assert REVOKE_HINT in err, err
    assert rec.paths() == ["POST /pair/exchange"]
    assert files_under(cfg) == []
    no_secret_in(fake.text, *code_forms(code), coord.token, coord.pair_secret)


def test_p3r2_plan_planned_and_pairjob_reprs_do_not_show_the_config_bytes():
    """P3 2라운드 LOW · 변이 `planned-repr-shows-config`: `Planned.data` 는 쓸 설정의 바이트(토큰 ·
    `pair_secret`)다. `Planned` · `Plan` · `PairJob` 의 repr(예외 · 디버그 출력)에 값이 없다."""
    token, secret = secrets.token_hex(16), secrets.token_hex(16)
    data = f'token = "{token}"\npair_secret = "{secret}"\n'.encode()
    planned = setup.Planned(Path("/x/worker.toml"), data, 0o600, "config", synced=True)
    issued = setup.Issued(
        name="build-01", pool="default", presets_count=2, token=token, pair_secret=secret
    )
    job = setup.PairJob(kind="worker", url="http://h:8787", issued=issued)
    plan = setup.Plan(role="worker", config=Path("/x/worker.toml"), files=[planned], pair=job)
    for shown in (repr(planned), repr(job), repr(plan)):
        assert "worker.toml" in shown or "build-01" in shown, shown
        assert token not in shown and secret not in shown, shown


def raise_in(name: str, exc: BaseException) -> BaseException:
    """`name` 이라는 함수 안에서 던져진 예외 — 분류가 traceback 의 자리를 본다."""

    def thrower() -> None:
        raise exc

    thrower.__code__ = thrower.__code__.replace(co_name=name)
    try:
        thrower()
    except BaseException as e:  # noqa: BLE001 — 던져진 예외를 그대로 돌려준다
        return e
    raise AssertionError("unreachable")


def test_p3r2_only_a_tls_handshake_failure_counts_as_not_sent():
    """P3 2라운드 LOW · 변이 `setup-ssl-error-always-not-sent`: TLS 오류는 악수에서 진 것만 「안
    보냄」 이다. 악수 뒤(보내는 중 · 읽는 중)의 `SSLEOFError` 등은 「보냈을 수 있음」 이다."""
    assert setup._before_send(raise_in("do_handshake", ssl.SSLError(1, "handshake failure")))
    assert setup._before_send(ssl.SSLCertVerificationError(1, "certificate verify failed"))
    assert not setup._before_send(raise_in("sendall", ssl.SSLEOFError(8, "EOF")))
    assert not setup._before_send(raise_in("read", ssl.SSLError(1, "bad record mac")))
    assert setup._before_send(ConnectionRefusedError(61, "refused"))


def test_p3r2_a_tls_eof_while_sending_the_exchange_says_a_token_may_be_issued(
    rec, coord, cfg, monkeypatch
):
    """P3 2라운드 LOW: 교환 요청을 보내는 중의 TLS EOF 는 「nothing was sent」 가 아니다 — 보냈을
    수 있으므로 「보낸 뒤 답 없음」 줄(폐기 힌트)이다."""
    code = new_code()
    fake_coordinator(rec, coord, code)

    def send(self: Any, data: Any) -> None:
        raise ssl.SSLEOFError(8, "EOF occurred in violation of protocol")

    monkeypatch.setattr(http.client.HTTPConnection, "send", send)
    fake = Fake(code)
    assert go(fake, *worker(rec.url)) == 1, fake.text
    monkeypatch.undo()
    err = fake.err.getvalue()
    assert NO_ANSWER in err, err
    assert "nothing was sent" not in err, err
    assert files_under(cfg) == []


def test_p3r2_a_real_tls_handshake_failure_is_still_cannot_reach(rec, cfg):
    """P3 2라운드 LOW 의 반대쪽: https 로 평문 서버에 붙으면 악수에서 진다 — 「cannot reach …
    nothing was sent」 그대로다."""
    url = rec.url.replace("http://", "https://")
    fake = Fake(new_code())
    assert go(fake, *worker(url)) == 1, fake.text
    assert f"cannot reach {url} — nothing was sent" in fake.err.getvalue(), fake.err.getvalue()
    assert files_under(cfg) == []


# ════════════════════════════════════════════════════════════════════════════
# M13 PR8: 다시 짝지을 때 구현을 지킨다(결정 695)
# ════════════════════════════════════════════════════════════════════════════


def test_rp163_repairing_keeps_implementation_and_rust_binary(rec, coord, cfg):
    """# RP163: `--force config` 로 다시 짝지어도 옛 `worker.toml` 의 `implementation` ·
    `rust_binary` 는 새 파일에 그대로 있다. 토큰은 새 것이다."""
    cfg.mkdir(parents=True)
    (cfg / "worker.toml").write_text(
        'server = "http://x:1"\ntoken = "old"\n'
        'implementation = "rust"\nrust_binary = "/opt/rcm-test/bin/helper-worker"\n'
    )
    code = new_code()
    fake_coordinator(rec, coord, code)
    fake = Fake(code)
    assert go(fake, *worker(rec.url, "--force", "config")) == 0, fake.text
    doc = tomllib.loads((cfg / "worker.toml").read_text())
    assert doc["implementation"] == "rust", doc
    assert doc["rust_binary"] == "/opt/rcm-test/bin/helper-worker", doc
    assert doc["token"] == coord.token


@pytest.mark.parametrize(
    "old",
    [
        'implementation = "rust"\nrust_binary = [unclosed\n',  # TOML 이 아니다
        'implementation = "rust"\nrust_binary = "relative/bin"\n',  # 절대 경로 검사에 진다
        'implementation = "cobol"\n',  # 모르는 구현
    ],
)
def test_rp164_an_unreadable_or_invalid_old_config_pairs_without_the_implementation(
    rec, coord, cfg, old
):
    """# RP164: 옛 파일을 TOML 로 읽지 못하거나 값이 검사에 지면 짝짓기는 성공하고 새 파일에
    `implementation` 값이 없다(템플릿 그대로)."""
    cfg.mkdir(parents=True)
    (cfg / "worker.toml").write_text(old)
    code = new_code()
    fake_coordinator(rec, coord, code)
    fake = Fake(code)
    assert go(fake, *worker(rec.url, "--force", "config")) == 0, fake.text
    doc = tomllib.loads((cfg / "worker.toml").read_text())
    assert "implementation" not in doc, doc
    assert "rust_binary" not in doc, doc
    assert doc["token"] == coord.token


def test_rp163_a_fresh_install_has_no_implementation_value(rec, coord, cfg):
    """# RP163: 옛 파일이 없는 새 설치는 바뀌지 않는다(기본은 Python)."""
    code = new_code()
    fake_coordinator(rec, coord, code)
    fake = Fake(code)
    assert go(fake, *worker(rec.url)) == 0, fake.text
    assert "implementation" not in tomllib.loads((cfg / "worker.toml").read_text())
