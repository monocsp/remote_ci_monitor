"""M9 PR2: 모든 기기가 메인이 옮겨 간 것을 따라간다(docs/m9-workplan.md §4.2 · 결정 596 · 597).

옛 메인 A 의 알림(503 `handed_over` + `to_url`)이 본선이고 mDNS 는 알림을 놓친 짝지은 기기의
대비다. 짝지은 기기는 `to_url` 이 같은 신원을 증명해야 옮기고(결정 310) 짝짓지 않은 기기는 A 의
알림을 믿는다. 옮기면 `server-moved.json` 을 쓰고 설정 파일은 고치지 않는다. 시험 서버는 루프백
기록 서버 (`Recorder`)이고 진짜 LAN · mDNS 는 없다. 시계는 `Harness` 가 손으로 민다.

행 이름은 `docs/m9-workplan.md` §7.1 의 HO 번호다(`tests/test_wait_moved_coordinator.py` 가 `rcm
wait`, `tests/test_worker_waits_handover.py` 가 기동 503 의 기다림을 맡는다)."""

from __future__ import annotations

import json
import os
import re
import stat
from pathlib import Path
from types import SimpleNamespace
from typing import Any

import pytest

import remote_ci_monitor.client as rc
import remote_ci_monitor.remote_worker as rw
from remote_ci_monitor import cli, worker_launch
from remote_ci_monitor.config import WorkerConfig
from remote_ci_monitor.pair_state import PairStateWriter
from remote_ci_monitor.remote_worker import process_start
from test_pairing_client import Coordinator, Recorder, Seen, impostor_hello, jbody
from test_pairing_worker_e2e import Harness, ok_register

# ── 도우미 ──


def handed_over(to_url: str):
    """옛 메인 A 가 은퇴하며 모든 요청에 주는 답(§4.2 1)."""
    return lambda r, s: jbody(
        503,
        {
            "error": "the coordinator moved to another machine",
            "code": "handed_over",
            "to_url": to_url,
        },
    )


def moved_file(data: Path) -> dict[str, Any]:
    return json.loads((data / "server-moved.json").read_text())


@pytest.fixture
def rec():
    r = Recorder()
    yield r
    r.close()


@pytest.fixture
def coord():
    return Coordinator()


@pytest.fixture
def others():
    made: list[Recorder] = []

    def make() -> Recorder:
        r = Recorder()
        made.append(r)
        return r

    yield make
    for r in made:
        r.close()


def real(rec: Recorder, coord: Coordinator) -> None:
    rec.routes[("POST", "/pair/hello")] = coord.hello_route()


def registered(tmp_path, rec: Recorder, coord: Coordinator, **kw) -> Harness:
    """A 에 등록해 둔 짝지은 워커(그 뒤의 A 는 시험이 정한다)."""
    real(rec, coord)
    rec.routes[("POST", "/worker/register")] = ok_register
    h = Harness(tmp_path, rec, coord, **kw)
    h.w.register()
    return h


def unpaired_worker(tmp_path, server: str, logs: list[str]) -> rw.RemoteWorker:
    cfg = WorkerConfig(
        server=server, token="tok-unpaired", data_dir=str(tmp_path / "data"), name="w1"
    )
    return rw.RemoteWorker(cfg, log=logs.append, wait_fn=lambda s: False)


# ── 알림 받기 — HO84 · HO85 · HO86 · HO87 ──


def test_ho84_a_proved_move_in_a_heartbeat_sends_the_next_registration_to_b(
    tmp_path, rec, coord, others
):
    """HO84: 짝지은 워커의 heartbeat 에 A 가 503 `handed_over` 를 주고 B 가 같은 `pair.key` 로
    증명하면 다음 등록 요청은 B 로 간다. A 는 그 뒤 등록을 받지 않는다."""
    b = others()
    real(b, coord)
    b.routes[("POST", "/worker/register")] = ok_register
    h = registered(tmp_path, rec, coord)
    rec.routes[("POST", "/worker/heartbeat")] = handed_over(b.url)
    assert h.w.heartbeat_once() is False
    assert h.w.client.server == b.url
    h.w.register()
    assert b.paths().count("POST /worker/register") == 1
    assert rec.paths().count("POST /worker/register") == 1  # 처음 등록뿐이다
    assert h.count(f"server moved: {rec.url} → {b.url}") == 1


def test_ho85_the_move_is_written_beside_the_data_and_the_config_bytes_stay(
    tmp_path, rec, coord, others
):
    """HO85: `<worker data_dir>/server-moved.json` 의 `from` 이 A, `to` 가 B 이고 `worker.toml`
    바이트는 그대로다. 파일은 0600 이다."""
    b = others()
    real(b, coord)
    h = registered(tmp_path, rec, coord)
    cfg_file = tmp_path / "worker.toml"
    cfg_file.write_text(f'server = "{rec.url}"\ntoken = "t"\n')
    before = cfg_file.read_bytes()
    rec.routes[("POST", "/worker/heartbeat")] = handed_over(b.url)
    h.w.heartbeat_once()
    doc = moved_file(tmp_path / "data")
    assert (doc["v"], doc["from"], doc["to"]) == (1, rec.url, b.url)
    assert doc["pair_id"] == h.cfg.pair_secret.split(":", 1)[0]
    assert isinstance(doc["at"], str) and doc["at"]
    assert stat.S_IMODE((tmp_path / "data" / "server-moved.json").stat().st_mode) == 0o600
    assert cfg_file.read_bytes() == before


def test_ho86_a_server_that_does_not_prove_itself_never_gets_the_token(
    tmp_path, rec, coord, others
):
    """HO86: 알림의 `to_url` 서버가 다른 신원이면 그 서버의 요청 기록에 이 워커의 `Authorization`
    헤더가 0건이다 — 토큰은 옮겨 가지 않고 파일도 쓰지 않는다."""
    fake = others()
    fake.routes[("POST", "/pair/hello")] = impostor_hello
    h = registered(tmp_path, rec, coord)
    rec.routes[("POST", "/worker/heartbeat")] = handed_over(fake.url)
    h.w.heartbeat_once()
    h.w.heartbeat_once()
    assert fake.with_authorization() == []
    assert set(fake.paths()) == {"POST /pair/hello"}
    assert h.w.client.server == rec.url
    assert not (tmp_path / "data" / "server-moved.json").exists()


def test_ho86_b_a_move_to_itself_or_a_loop_of_unproved_hops_goes_nowhere(
    tmp_path, rec, coord, others
):
    """HO86(변): 자기 자신을 가리키는 주소는 옮김이 아니다. 알림이 계속 새 주소를 가리켜도 한 번의
    성공(2xx) 없이 이어 따라가는 횟수에는 끝이 있다(A→B→A 고리)."""
    h = registered(tmp_path, rec, coord)
    rec.routes[("POST", "/worker/heartbeat")] = handed_over(rec.url)
    h.w.heartbeat_once()
    assert h.w.client.server == rec.url and h.count("server moved") == 0
    b = others()
    real(b, coord)
    rec.routes[("POST", "/worker/heartbeat")] = handed_over(b.url)
    b.routes[("POST", "/worker/heartbeat")] = handed_over(rec.url)
    for _ in range(12):
        h.w.heartbeat_once()
    assert h.count("server moved") <= rw.MOVE_CHAIN_MAX


def test_ho87_an_unpaired_worker_trusts_as_announcement_without_any_hello(tmp_path, rec, others):
    """HO87: 짝짓지 않은 토큰 워커는 A 의 알림을 믿고 옮긴다 — hello 도 mDNS 도 없다. 다음 등록
    요청이 B 로 간다."""
    b = others()
    b.routes[("POST", "/worker/register")] = ok_register
    rec.routes[("POST", "/worker/register")] = handed_over(b.url)
    logs: list[str] = []
    w = unpaired_worker(tmp_path, rec.url, logs)
    w.register()
    assert w.client.server == b.url
    assert b.paths() == ["POST /worker/register"]
    assert "POST /pair/hello" not in rec.paths() + b.paths()
    assert moved_file(tmp_path / "data")["pair_id"] is None


# ── 시작할 때의 파일 — HO88 · HO89 · HO93 ──


class FakeWorker:
    """`cmd_worker` 가 만드는 워커 — 만든 설정과 클라이언트와 `discover` 를 남기고 바로 끝난다."""

    made: list[FakeWorker] = []

    def __init__(self, cfg, *, client=None, once=False, discover=None, **kw):
        self.cfg, self.client, self.discover = cfg, client, discover
        self.pair = getattr(client, "pair", None)
        self.signalled = False
        self.restart_for = None
        self.follows, self.follow_tail = False, None
        FakeWorker.made.append(self)

    def run(self) -> int:
        return 0

    def stop(self) -> None:
        pass

    def find_paired_server(self) -> None:
        self.client = SimpleNamespace(server="http://127.0.0.1:1")  # 찾은 서버 — 시험은 보지 않는다


@pytest.fixture
def fake_worker(monkeypatch):
    FakeWorker.made = []
    monkeypatch.setattr(rw, "RemoteWorker", FakeWorker)
    return FakeWorker


@pytest.fixture
def home(monkeypatch, tmp_path):
    h = tmp_path / "home"
    h.mkdir()
    monkeypatch.setenv("HOME", str(h))
    monkeypatch.chdir(tmp_path)
    for var in ("XDG_CONFIG_HOME", "RCM_CONFIG", "RCM_SERVER", "RCM_TOKEN", "RCM_WORKER_TOKEN"):
        monkeypatch.delenv(var, raising=False)
    return tmp_path


def toml(path: Path, text: str) -> Path:
    path.write_text(text)
    path.chmod(0o600)
    return path


def cli_run(capsys, argv: list[str]) -> tuple[int, str, str]:
    try:
        code = cli.main(argv)
    except SystemExit as e:
        code = e.code if isinstance(e.code, int) else 2
    cap = capsys.readouterr()
    return code, cap.out, cap.err


def write_moved(data: Path, frm: str, to: str, pair_id: str | None = None) -> Path:
    data.mkdir(parents=True, exist_ok=True)
    path = data / "server-moved.json"
    path.write_text(
        json.dumps(
            {"v": 1, "from": frm, "to": to, "pair_id": pair_id, "at": "2026-12-04T00:00:00Z"}
        )
    )
    path.chmod(0o600)
    return path


def worker_toml(home: Path, server: str, extra: str = "", data: Path | None = None) -> Path:
    return toml(
        home / "worker.toml",
        f'server = "{server}"\ntoken = "tok-w"\ndata_dir = "{data or home / "wd"}"\n{extra}',
    )


def test_ho88_a_restart_with_a_moved_file_starts_at_b(home, fake_worker, capsys):
    """HO88: `server-moved.json`(from = 설정의 `server`)이 있는 워커를 다시 시작하면 첫 요청이 B
    로 간다 — 설정 파일은 A 를 말해도."""
    a, b = "http://192.0.2.10:8787", "http://192.0.2.20:8787"
    cfg = worker_toml(home, a)
    write_moved(home / "wd", a, b)
    code, _, err = cli_run(capsys, ["worker", "--config", str(cfg)])
    assert code == 0, err
    (made,) = fake_worker.made
    assert made.client.server == b and made.cfg.server == b


def test_ho88_b_a_paired_worker_proves_the_moved_address_before_it_uses_it(
    home, fake_worker, capsys, others
):
    """HO88(짝지은 기기): 파일의 `to` 는 쓰기 전에 hello 로 다시 증명받는다. 증명하지 못하면
    설정의 주소로 시작하고 `to` 에는 토큰이 가지 않는다."""
    coord = Coordinator()
    fake, b = others(), others()
    fake.routes[("POST", "/pair/hello")] = impostor_hello
    real(b, coord)
    a = "http://192.0.2.10:8787"
    secret = f'pair_secret = "{coord.pair_secret}"\n'
    cfg = worker_toml(home, a, secret)
    write_moved(home / "wd", a, fake.url, coord.pair_secret.split(":", 1)[0])
    cli_run(capsys, ["worker", "--config", str(cfg)])
    assert fake_worker.made[-1].client.server == a
    assert fake.with_authorization() == []
    write_moved(home / "wd", a, b.url, coord.pair_secret.split(":", 1)[0])
    cli_run(capsys, ["worker", "--config", str(cfg)])
    assert fake_worker.made[-1].client.server == b.url


def test_ho89_a_moved_file_from_another_server_is_ignored_and_removed(home, fake_worker, capsys):
    """HO89: 파일의 `from` 이 설정의 `server` 와 다르면 사람이 `server` 를 바꾼 것이다 — 첫 요청은
    설정의 주소로 가고 파일은 지워진다."""
    a, b, c = "http://192.0.2.10:8787", "http://192.0.2.20:8787", "http://192.0.2.30:8787"
    cfg = worker_toml(home, c)
    path = write_moved(home / "wd", a, b)
    code, _, err = cli_run(capsys, ["worker", "--config", str(cfg)])
    assert code == 0, err
    assert fake_worker.made[-1].client.server == c
    assert not path.exists()


def test_ho88_d_worker_check_says_which_server_it_uses_and_where_it_came_from(home, others, capsys):
    """`rcm worker --check` 는 `server-moved.json` 이 쓰이고 있으면 `server` 행에 `using <B>
    (moved from <A> at <at>)` 를 보인다(§4.2 4)."""
    b = others()
    b.routes[("GET", "/api/health")] = lambda r, s: jbody(200, {"ok": True, "version": "0"})
    b.routes[("GET", "/api/whoami")] = lambda r, s: jbody(200, {"name": "w", "kind": "worker"})
    a = "http://192.0.2.10:8787"
    cfg = worker_toml(home, a)
    write_moved(home / "wd", a, b.url)
    code, out, err = cli_run(capsys, ["worker", "--check", "--config", str(cfg)])
    m = re.search(r"^(?:ok |FAIL|warn)  server {7} (.*)$", out, re.M)
    assert m is not None, out
    want = f"using {b.url} (moved from {a} at 2026-12-04T00:00:00Z)"
    assert m.group(1).endswith(want), m.group(1)


def test_ho93_a_rust_worker_is_handed_the_moved_server(tmp_path):
    """HO93: `server-moved.json` 이 있는 `implementation = "rust"` 워커의 넘기기 문서는 `server`
    가 B 다 (앞단이 시작할 때 파일을 푼다 — rcmw 는 파일을 읽지 않는다)."""
    a, b = "http://192.0.2.10:8787", "http://192.0.2.20:8787"
    data = tmp_path / "wd"
    write_moved(data, a, b)
    cfg = WorkerConfig(server=a, token="tok", data_dir=str(data), implementation="rust")
    doc = worker_launch.handoff(cfg, once=False, following=False, follow_tail=None, follow_argv=[])
    assert doc["server"] == b
    other = WorkerConfig(
        server="http://192.0.2.99:8787", token="tok", data_dir=str(data), implementation="rust"
    )
    doc = worker_launch.handoff(
        other, once=False, following=False, follow_tail=None, follow_argv=[]
    )
    assert doc["server"] == "http://192.0.2.99:8787"
    assert not (data / "server-moved.json").exists()


# ── mDNS 대비 — HO26 · HO25 · HO33 · HO34 · HO35 · HO2 · HO30 ──


def test_ho26_five_failures_find_b_by_its_proof_and_remember_the_move(tmp_path, rec, coord, others):
    """HO26: 짝지은 Python 워커, 고정 A, 알림 없이 멈춘 A. 연결 실패가 다섯 번째에 이르면 로그에
    `server moved: <A> → <B>` 가 한 번 있고 B 에 등록되며 같은 `server-moved.json` 이 남는다."""
    b = others()
    real(b, coord)
    b.routes[("POST", "/worker/register")] = ok_register
    rec.routes[("POST", "/pair/hello")] = lambda r, s: "drop"
    h = Harness(tmp_path, rec, coord, discover=lambda: [b.url])
    for _ in range(rw.REDISCOVER_AFTER_FAILURES):
        h.w._connection_failed()
    assert h.count(f"server moved: {rec.url} → {b.url}") == 1
    h.w.register()
    assert "POST /worker/register" in b.paths()
    doc = moved_file(tmp_path / "data")
    assert (doc["from"], doc["to"]) == (rec.url, b.url)


def test_ho25_four_failures_ask_nobody(tmp_path, rec, coord, others):
    """HO25: 실패가 네 번째까지만이면 hello 후보 조회가 0번이다."""
    b = others()
    real(b, coord)
    asked: list[int] = []
    h = Harness(tmp_path, rec, coord, discover=lambda: asked.append(1) or [b.url])
    for _ in range(rw.REDISCOVER_AFTER_FAILURES - 1):
        h.w._connection_failed()
    assert asked == [] and b.paths() == []


def test_ho33_a_fixed_url_worker_never_gives_its_token_to_another_identity(
    tmp_path, rec, coord, others
):
    """HO33: 고정 URL 짝지은 워커, A 가 멈추고 망에 다른 신원의 서버 C 만 있다. C 의 기록에 이
    워커의 `Authorization` 이 0건이고 워커는 옮기지 않는다."""
    c = others()
    c.routes[("POST", "/pair/hello")] = impostor_hello
    h = Harness(tmp_path, rec, coord, discover=lambda: [c.url])
    for _ in range(rw.REDISCOVER_AFTER_FAILURES):
        h.w._connection_failed()
    assert c.with_authorization() == []
    assert h.w.client.server == rec.url
    assert not (tmp_path / "data" / "server-moved.json").exists()


def test_ho34_a_fixed_url_worker_keeps_its_hello_state_when_nobody_proves(tmp_path, rec, coord):
    """HO34: 고정 URL 짝지은 워커는 A 가 멈추고 증명하는 서버가 없어도 상태 파일의 `reason` 을
    `discovery_none` 으로 덮지 않는다 — `hello_no_answer` 그대로다."""
    rec.routes[("POST", "/pair/hello")] = lambda r, s: "drop"
    h = Harness(tmp_path, rec, coord, discover=lambda: [])
    with pytest.raises(rc.PairUnverified):
        h.w.client.spec()
    assert h.state()["reason"] == "hello_no_answer"
    for _ in range(rw.REDISCOVER_AFTER_FAILURES):
        h.w._connection_failed()
    assert h.state()["reason"] == "hello_no_answer"


def paired_cfg(server: str, secret: str = "") -> WorkerConfig:
    return WorkerConfig(server=server, token="tok", pair_secret=secret, data_dir="/nonexistent/wd")


def test_ho35_only_a_paired_worker_with_a_fixed_non_loopback_address_looks_around(
    home, fake_worker, capsys
):
    """HO35: 짝짓지 않은 토큰 워커 · 루프백 고정 URL 의 짝지은 워커는 mDNS 질의 · hello 의
    길(`discover`)을 받지 않는다. 루프백 아닌 고정 URL 의 짝지은 워커와 짝지은 `auto` 만
    받는다."""
    secret = Coordinator().pair_secret
    cases = [
        ("http://192.0.2.10:8787", "", False),  # 짝짓지 않음
        ("http://127.0.0.1:8787", secret, False),  # 루프백
        ("http://localhost:8787", secret, False),
        ("http://[::1]:8787", secret, False),
        ("http://192.0.2.10:8787", secret, True),  # 루프백이 아닌 고정 주소
        ("auto", secret, True),
    ]
    for server, pair_secret, wants in cases:
        cfg = toml(
            home / "worker.toml",
            f'server = "{server}"\ntoken = "tok-w"\ndata_dir = "{home / "wd"}"\n'
            + (f'pair_secret = "{pair_secret}"\n' if pair_secret else ""),
        )
        fake_worker.made.clear()
        cli_run(capsys, ["worker", "--config", str(cfg)])
        assert fake_worker.made, (server, "the worker was never built")
        got = fake_worker.made[-1].discover
        assert (got is not None) is wants, (server, bool(pair_secret), got)


def test_ho35_b_an_unpaired_worker_asks_nobody_after_many_failures(tmp_path, rec):
    """HO35: 짝짓지 않은 토큰 워커는 알림 없이 멈춘 A 앞에서 다섯 번 넘게 실패해도 후보를 묻지
    않는다."""
    asked: list[int] = []
    cfg = WorkerConfig(server=rec.url, token="tok", data_dir=str(tmp_path / "data"))
    w = rw.RemoteWorker(cfg, log=lambda m: None, discover=lambda: asked.append(1) or [rec.url])
    for _ in range(rw.REDISCOVER_AFTER_FAILURES * 2):
        w._connection_failed()
    assert asked == [] and rec.paths() == []


@pytest.mark.parametrize(
    "url, loopback",
    [
        ("http://127.0.0.1:8787", True),
        ("http://127.5.5.5", True),
        ("http://localhost:8787", True),
        ("http://LOCALHOST", True),
        ("http://[::1]:8787", True),
        ("http://192.0.2.10:8787", False),
        ("http://mac-mini.local:8787", False),
        ("http://10.0.0.1", False),
        ("", False),
    ],
)
def test_ho35_c_loopback_is_decided_by_the_address(url, loopback):
    assert rc.is_loopback_url(url) is loopback


def test_ho2_two_proving_servers_move_nothing_and_say_so(tmp_path, rec, coord, others):
    """HO2: 고정 URL 짝지은 워커, A 가 멈추고 같은 `pair.key` 의 서버 둘이 증명한다 — 옮기지 않고
    로그에 `several servers prove this worker's identity` 가 있다."""
    a, b = others(), others()
    real(a, coord)
    real(b, coord)
    h = Harness(tmp_path, rec, coord, discover=lambda: [a.url, b.url])
    for _ in range(rw.REDISCOVER_AFTER_FAILURES):
        h.w._connection_failed()
    assert h.w.client.server == rec.url
    assert h.count("several servers prove this worker's identity") == 1
    assert not (tmp_path / "data" / "server-moved.json").exists()


def test_ho30_an_ordinary_server_restart_is_not_a_move(tmp_path, rec, coord):
    """HO30: 짝지은 워커가 붙은 서버를 평범하게 재시작하면 — 연결 실패 뒤 같은 주소가 증명한다 —
    워커 로그에 `server moved` 줄이 0 이고 파일도 없다."""
    real(rec, coord)
    h = Harness(tmp_path, rec, coord, discover=lambda: [rec.url])
    for _ in range(rw.REDISCOVER_AFTER_FAILURES * 2):
        h.w._connection_failed()
    assert h.count("server moved") == 0
    assert not (tmp_path / "data" / "server-moved.json").exists()


def test_ho15_a_worker_paired_after_the_backup_is_told_the_coordinator_does_not_know_it(
    home, rec, coord, capsys
):
    """HO15: B 에 A 의 백업(DB + `pair.key`)을 복원해 띄웠다. 백업 뒤에 짝지어진 워커 W3 의 토큰은
    B 의 DB 에 없다 — B 는 증명 없는 401 을 주고 `rcm worker --check` 의 `worker state` 가 「(not
    proved by the coordinator)」 로 끝난다."""
    real(rec, coord)
    rec.routes[("POST", "/worker/register")] = lambda r, s: jbody(
        401, {"error": "invalid or revoked token"}
    )
    h = Harness(home, rec, coord, max_waits=3)  # 데이터 폴더는 home/data
    cfg = worker_toml(home, rec.url, f'pair_secret = "{coord.pair_secret}"\n', data=home / "data")
    # 상태 파일은 진짜 시계로 쓴다 — 가짜 시계의 1970년은 「오래 갱신 안 됨」으로 읽힌다
    st = PairStateWriter(h.cfg.data_path, h.cfg.pair_id)
    h.w.pair_state = st
    st.set_session(h.w.session_id)
    st.update(process_start=process_start(os.getpid()))
    st.start(thread=False)
    h.w._pair_state_open = True
    with pytest.raises(rw.WorkerExit):
        h.w.register()
    st.write()
    code, out, err = cli_run(capsys, ["worker", "--check", "--config", str(cfg)])
    m = re.search(r"^(?:ok |FAIL|warn)  worker state\s+(.*)$", out, re.M)
    assert m is not None, out
    assert m.group(1).endswith("(not proved by the coordinator)"), m.group(1)


# ── 클라이언트 — HO36 · HO90 · HO39 ──


def client_toml(home: Path, server: str, coord: Coordinator, paired: bool = True) -> Path:
    extra = f'pair_secret = "{coord.pair_secret}"\n' if paired else ""
    return toml(home / "client.toml", f'server = "{server}"\ntoken = "{coord.token}"\n{extra}')


def serve_a_submit(r: Recorder, job_id: int = 9) -> None:
    """`rcm run gate --ref main --no-wait` 가 부르는 길 — status · health · whoami · POST /jobs."""
    r.routes[("GET", "/api/status")] = lambda rr, s: jbody(
        200, {"presets": [{"name": "gate", "source_modes": ["git_ref"]}]}
    )
    r.routes[("GET", "/api/health")] = lambda rr, s: jbody(200, {"ok": True, "version": "0"})
    r.routes[("GET", "/api/whoami")] = lambda rr, s: jbody(200, {"name": "c1", "kind": "client"})
    r.routes[("POST", "/jobs")] = lambda rr, s: jbody(
        201, {"job_id": job_id, "state": "queued", "sha": "abc1234", "url": "http://x/jobs/9"}
    )
    r.routes[("GET", f"/jobs/{job_id}")] = lambda rr, s: jbody(
        200,
        {"id": job_id, "state": "queued", "preset": "gate", "created_at": "2026-12-04T00:00:00Z"},
    )


RUN = ["run", "gate", "--ref", "main", "--no-wait"]


def test_ho36_a_paired_client_follows_to_the_server_that_proves_itself(
    home, rec, coord, others, capsys, monkeypatch
):
    """HO36: 짝지은 클라이언트, `client.toml` 의 `server` 가 루프백 아닌 고정 A. A 가 알림 없이
    멈추고 B 가 증명한다. `rcm run` 의 잡이 B 에 만들어지고 stderr 에 `server moved: <A> → <B>` 가
    한 줄 있다."""
    b = others()
    real(b, coord)
    serve_a_submit(b)
    rec.routes[("POST", "/pair/hello")] = lambda r, s: "drop"
    monkeypatch.setattr(cli, "is_loopback_url", lambda url: False)  # 시험 서버는 루프백이다
    monkeypatch.setattr(cli, "_paired_candidates", lambda *a, **k: [b.url])
    cfg = client_toml(home, rec.url, coord)
    code, out, err = cli_run(capsys, [*RUN, "--client-config", str(cfg)])
    assert code == 0, err
    assert "POST /jobs" in b.paths()
    assert err.count(f"server moved: {rec.url} → {b.url}") == 1
    doc = json.loads((home / "server-moved.json").read_text())
    assert (doc["from"], doc["to"]) == (rec.url, b.url)


def test_ho33_b_a_fixed_url_client_never_gives_its_token_to_another_identity(
    home, rec, coord, others, capsys, monkeypatch
):
    """HO33(클라이언트): 고정 URL 클라이언트도 증명하지 못하는 서버에는 토큰을 주지 않는다."""
    c = others()
    c.routes[("POST", "/pair/hello")] = impostor_hello
    rec.routes[("POST", "/pair/hello")] = lambda r, s: "drop"
    monkeypatch.setattr(cli, "is_loopback_url", lambda url: False)
    monkeypatch.setattr(cli, "_paired_candidates", lambda *a, **k: [c.url])
    cfg = client_toml(home, rec.url, coord)
    code, out, err = cli_run(capsys, [*RUN, "--client-config", str(cfg)])
    assert c.with_authorization() == []
    assert "POST /jobs" not in c.paths() and "server moved" not in err
    assert not (home / "server-moved.json").exists()


def test_ho90_a_503_handed_over_moves_a_proving_client_and_the_job_lands_on_b(
    home, rec, coord, others, capsys
):
    """HO90: 짝지은 클라이언트의 `rcm run` 이 503 `handed_over`(`to_url` B, B 증명)를 받으면 잡이
    B 에 만들어지고 `<config dir>/server-moved.json` 의 `to` 가 B 다."""
    b = others()
    real(b, coord)
    serve_a_submit(b)
    real(rec, coord)
    rec.routes[("GET", "/api/status")] = handed_over(b.url)
    cfg = client_toml(home, rec.url, coord)
    code, out, err = cli_run(capsys, [*RUN, "--client-config", str(cfg)])
    assert code == 0, err
    assert "POST /jobs" in b.paths() and "POST /jobs" not in rec.paths()
    assert json.loads((home / "server-moved.json").read_text())["to"] == b.url


def test_ho90_b_an_unpaired_client_trusts_the_announcement(home, rec, coord, others, capsys):
    """HO90(짝짓지 않음): 짝짓지 않은 클라이언트는 알림을 믿고 옮긴다 — hello 는 없다."""
    b = others()
    serve_a_submit(b)
    rec.routes[("GET", "/api/status")] = handed_over(b.url)
    cfg = client_toml(home, rec.url, coord, paired=False)
    code, out, err = cli_run(capsys, [*RUN, "--client-config", str(cfg)])
    assert code == 0, err
    assert "POST /jobs" in b.paths()
    assert "POST /pair/hello" not in b.paths()


def test_ho90_c_a_proof_that_fails_keeps_the_client_where_it_is(home, rec, coord, others, capsys):
    """HO90(증명 실패): `to_url` 이 증명하지 못하면 옮기지 않고 그 서버에 토큰도 가지 않는다."""
    fake = others()
    fake.routes[("POST", "/pair/hello")] = impostor_hello
    real(rec, coord)
    rec.routes[("GET", "/api/status")] = handed_over(fake.url)
    cfg = client_toml(home, rec.url, coord)
    cli_run(capsys, [*RUN, "--client-config", str(cfg)])
    assert fake.with_authorization() == []
    assert not (home / "server-moved.json").exists()


def test_ho39_run_waits_out_a_handing_over_coordinator_instead_of_refusing(
    home, rec, coord, capsys, monkeypatch
):
    """HO39: `rcm run` 이 409 `handing_over` 를 세 번 받은 뒤 201 을 받으면 거절(2)이 아니라 그
    잡의 결과 코드로 끝난다. 5초마다 다시 보내고 처음 한 번만 한 줄을 적는다."""
    sleeps: list[float] = []
    monkeypatch.setattr(cli, "_handover_sleep", sleeps.append)
    serve_a_submit(rec)
    attempts: list[int] = []

    def submit(r: Recorder, s: Seen):
        attempts.append(1)
        if len(attempts) <= 3:
            return jbody(409, {"error": "the coordinator is handing over", "code": "handing_over"})
        return jbody(
            201, {"job_id": 9, "state": "queued", "sha": "abc1234", "url": "http://x/jobs/9"}
        )

    rec.routes[("POST", "/jobs")] = submit
    job = {
        "id": 9,
        "state": "failed",
        "exit_code": 1,
        "preset": "gate",
        "created_at": "2026-12-04T00:00:00Z",
    }
    rec.routes[("GET", "/jobs/9")] = lambda r, s: jbody(200, job)
    cfg = client_toml(home, rec.url, Coordinator(), paired=False)
    code, out, err = cli_run(
        capsys, ["run", "gate", "--ref", "main", "--poll", "--client-config", str(cfg)]
    )
    assert code == rc.exit_code_for(job) != 2, err
    assert len(attempts) == 4 and sleeps == [cli.HANDOVER_RETRY_SECONDS] * 3
    assert cli.HANDOVER_RUN_LINE in err and err.count(cli.HANDOVER_RUN_LINE) == 1


def test_ho88_c_a_client_starts_at_the_moved_server_too(home, rec, coord, others, capsys):
    """HO88(클라이언트): `<config dir>/server-moved.json` 의 `from` 이 `client.toml` 의 `server`
    와 같으면 첫 요청이 `to` 로 간다."""
    b = others()
    serve_a_submit(b)
    cfg = client_toml(home, "http://192.0.2.10:8787", coord, paired=False)
    write_moved(home, "http://192.0.2.10:8787", b.url)
    code, out, err = cli_run(capsys, [*RUN, "--client-config", str(cfg)])
    assert code == 0, err
    assert "POST /jobs" in b.paths()


# ── 2라운드: 검토의 지적(review-1-opus.md · review-1-sonnet.md) ──


def hello_503(to_url: str):
    """은퇴한 A 가 `/pair/hello` 에도 503 `handed_over` 로 답한다(§4.3 7 의 관문 표)."""
    return lambda r, s: jbody(503, {"error": "moved", "code": "handed_over", "to_url": to_url})


def spec_answer(r: Recorder, s: Seen):
    return jbody(200, {"worker_protocol": 2, "presets": [], "probes": []})


def test_ho84_c_a_retired_server_that_answers_hello_with_503_is_followed_at_the_start(
    tmp_path, rec, coord, others
):
    """Opus 1 · F1: 은퇴한 A 는 hello 도 503 `handed_over` 로 답한다. 새로 뜬 짝지은 워커는 토큰
    요청에 닿기 전에 막힌다 — hello 의 힌트로 옮기되 믿는 근거는 B 의 증명뿐이다."""
    b = others()
    real(b, coord)
    b.routes[("GET", "/worker/spec")] = spec_answer
    rec.routes[("POST", "/pair/hello")] = hello_503(b.url)
    h = Harness(tmp_path, rec, coord)
    h.w.check_protocol()
    assert h.w.client.server == b.url
    assert rec.with_authorization() == []
    assert "GET /worker/spec" in b.paths()


def test_ho84_d_a_stale_gate_follows_a_503_hello_in_the_heartbeat(tmp_path, rec, coord, others):
    """Opus 1: 확인이 오래돼(600초) 다시 hello 해야 하는 도는 워커의 heartbeat 도 따라간다."""
    b = others()
    real(b, coord)
    h = registered(tmp_path, rec, coord)
    h.w.pair.invalidate()
    rec.routes[("POST", "/pair/hello")] = hello_503(b.url)
    h.w.heartbeat_once()
    assert h.w.client.server == b.url
    assert rec.with_authorization() == [] or all(
        s.path == "/worker/register" for s in rec.with_authorization()
    )


def test_ho84_e_a_503_hello_is_followed_by_the_registration_too(tmp_path, rec, coord, others):
    """Opus 1: 등록이 hello 에서 막혀 증명이 없을 때(`proof is None`)도 힌트를 따른다."""
    b = others()
    real(b, coord)
    b.routes[("POST", "/worker/register")] = ok_register
    rec.routes[("POST", "/pair/hello")] = hello_503(b.url)
    h = Harness(tmp_path, rec, coord)
    h.w.register()
    assert b.paths().count("POST /worker/register") == 1
    assert rec.with_authorization() == []


def test_ho84_f_a_503_hello_that_points_at_an_impostor_sends_it_only_a_hello(
    tmp_path, rec, coord, others
):
    """Opus 1: 가짜 A 가 준 주소에는 hello 말고 아무것도 가지 않는다 — A 의 답은 힌트일 뿐이다."""
    fake = others()
    fake.routes[("POST", "/pair/hello")] = impostor_hello
    rec.routes[("POST", "/pair/hello")] = hello_503(fake.url)
    h = Harness(tmp_path, rec, coord, max_waits=3)
    with pytest.raises(rw.WorkerExit):
        h.w.check_protocol()
    assert fake.with_authorization() == []
    assert set(fake.paths()) == {"POST /pair/hello"}
    assert not (tmp_path / "data" / "server-moved.json").exists()


def test_ho90_d_a_new_rcm_run_follows_a_503_hello(home, rec, coord, others, capsys):
    """Opus 1: 새 `rcm run` 프로세스는 hello 부터 시작한다 — 은퇴한 A 의 503 hello 도 따라간다."""
    b = others()
    real(b, coord)
    serve_a_submit(b)
    rec.routes[("POST", "/pair/hello")] = hello_503(b.url)
    cfg = client_toml(home, rec.url, coord)
    code, out, err = cli_run(capsys, [*RUN, "--client-config", str(cfg)])
    assert code == 0, err
    assert "POST /jobs" in b.paths()
    assert rec.with_authorization() == []


def test_ho36_b_a_submit_that_may_have_left_is_never_sent_twice(
    home, rec, coord, others, capsys, monkeypatch
):
    """Opus 3: 보냈는지 모르는 `POST /jobs`(연결이 끊김)는 다시 보내지 않는다 — 다른 서버로도."""
    b = others()
    real(b, coord)
    serve_a_submit(b)
    serve_a_submit(rec)
    hello = coord.hello_route()
    cut = {"on": False}

    def submit(r, s):
        cut["on"] = True
        return "drop"

    rec.routes[("POST", "/jobs")] = submit
    rec.routes[("POST", "/pair/hello")] = lambda r, s: "drop" if cut["on"] else hello(r, s)
    monkeypatch.setattr(cli, "is_loopback_url", lambda url: False)
    monkeypatch.setattr(cli, "_paired_candidates", lambda *a, **k: [b.url])
    cfg = client_toml(home, rec.url, coord)
    code, out, err = cli_run(capsys, [*RUN, "--client-config", str(cfg)])
    assert "POST /jobs" not in b.paths(), err
    assert code != 0


def test_ho36_c_a_read_that_never_left_is_sent_again(home, rec, coord, others, capsys, monkeypatch):
    """Opus 3: 읽기(GET)는 다시 보내도 된다 — 앞의 HO36 이 그 길이다. 여기서는 연결 거부가 쓰기도
    막지 않는다는 것(보내지 않은 것이 확실하다)을 본다."""
    b = others()
    real(b, coord)
    serve_a_submit(b)
    dead = Recorder()
    dead_url = dead.url
    dead.close()  # 아무도 듣지 않는 주소 — 연결 거부
    monkeypatch.setattr(cli, "is_loopback_url", lambda url: False)
    monkeypatch.setattr(cli, "_paired_candidates", lambda *a, **k: [b.url])
    cfg = client_toml(home, dead_url, coord)
    code, out, err = cli_run(capsys, [*RUN, "--client-config", str(cfg)])
    assert code == 0, err
    assert "POST /jobs" in b.paths()


def test_ho89_b_a_one_time_server_flag_does_not_erase_the_remembered_move(
    home, fake_worker, capsys
):
    """Opus 6: `--server` 한 번이 기억을 지우지 않는다 — 파일은 그대로, 그 실행은 준 주소로 간다."""
    a, b, other = "http://192.0.2.10:8787", "http://192.0.2.20:8787", "http://192.0.2.30:8787"
    cfg = worker_toml(home, a)
    path = write_moved(home / "wd", a, b)
    code, _, err = cli_run(capsys, ["worker", "--config", str(cfg), "--server", other])
    assert code == 0, err
    assert fake_worker.made[-1].client.server == other
    assert path.exists()
    cli_run(capsys, ["worker", "--config", str(cfg)])
    assert fake_worker.made[-1].client.server == b


def test_ho89_c_a_client_server_flag_or_env_keeps_the_file(
    home, rec, coord, others, capsys, monkeypatch
):
    """Opus 6: 클라이언트도 `--server` · `RCM_SERVER` 로 한 번 준 주소가 파일을 지우지 않는다."""
    b = others()
    serve_a_submit(b)
    a = "http://192.0.2.10:8787"
    cfg = client_toml(home, a, coord, paired=False)
    path = write_moved(home, a, "http://192.0.2.99:8787")
    code, out, err = cli_run(capsys, [*RUN, "--client-config", str(cfg), "--server", b.url])
    assert code == 0, err
    assert path.exists()
    monkeypatch.setenv("RCM_SERVER", b.url)
    code, out, err = cli_run(capsys, [*RUN, "--client-config", str(cfg)])
    assert code == 0, err
    assert path.exists()


def test_ho88_e_rcm_check_uses_the_moved_server(home, rec, coord, others, capsys):
    """Opus 8: `rcm check` 도 시작할 때의 규칙을 탄다 — 옮긴 서버를 점검한다."""
    b = others()
    b.routes[("GET", "/api/health")] = lambda r, s: jbody(200, {"ok": True, "version": "0"})
    a = "http://192.0.2.10:8787"
    cfg = client_toml(home, a, coord, paired=False)
    write_moved(home, a, b.url)
    code, out, err = cli_run(capsys, ["check", "--client-config", str(cfg)])
    row = re.search(r"^(?:ok |FAIL|warn)  server {7} (.*)$", out, re.M)
    assert row is not None, out
    assert b.url in row.group(1) and "192.0.2.10" not in row.group(1), row.group(1)


def test_ho30_b_a_restart_seen_at_another_spelling_of_the_same_server_is_not_a_move(
    tmp_path, rec, coord
):
    """Opus 9: 호스트 이름 주소의 서버를 IP 로 다시 찾았을 뿐이면(A 가 다시 증명한다) 옮김이
    아니다."""
    real(rec, coord)
    other_spelling = rec.url.replace("127.0.0.1", "localhost")
    h = Harness(tmp_path, rec, coord, discover=lambda: [other_spelling])
    for _ in range(rw.REDISCOVER_AFTER_FAILURES):
        h.w._connection_failed()
    assert h.count("server moved") == 0
    assert h.w.client.server == rec.url
    assert not (tmp_path / "data" / "server-moved.json").exists()


def test_ho86_c_the_chain_limit_has_an_end_in_time(tmp_path, others):
    """Opus 10: 한 번의 성공 없이 세 번 옮긴 뒤에는 따라가지 않지만, 시간이 지나면 다시 따라간다."""
    servers = [others() for _ in range(6)]
    for i, s in enumerate(servers[:-1]):
        s.routes[("POST", "/worker/heartbeat")] = handed_over(servers[i + 1].url)
    now = {"t": 1000.0}
    cfg = WorkerConfig(server=servers[0].url, token="tok", data_dir=str(tmp_path / "data"))
    w = rw.RemoteWorker(cfg, log=lambda m: None, mono_fn=lambda: now["t"], wait_fn=lambda s: False)
    for _ in range(5):
        w.heartbeat_once()
    assert w.client.server == servers[3].url  # 셋까지
    now["t"] += 1000.0
    w.heartbeat_once()
    assert w.client.server == servers[4].url


@pytest.mark.parametrize(
    "to_url",
    [
        "http://user:pw@127.0.0.1:8787",
        "file:///etc/passwd",
        "http://127.0.0.1:0",
        "http://127.0.0.1:8787?x=1",
        "http://127.0.0.1:8787#frag",
        "http://exａmple.test:8787",
        "http://host‮.test:8787",
        "ftp://127.0.0.1:8787",
        "http://",
        "http://127.0.0.1:8787/" + "a" * 3000,
        "http://127.0.0.1:8787 /x",
    ],
)
def test_ho86_d_an_odd_announced_address_is_never_followed(to_url):
    """F3 · 사용자 정보 · 파일 URL · 포트 0 · 질의 · 조각 · 비 ASCII · 긴 주소는 따르지 않는다."""
    assert rc.moved_target({"code": "handed_over", "to_url": to_url}) is None


def test_ho86_e_a_3xx_from_the_announced_address_is_not_a_proof(tmp_path, rec, coord, others):
    """되돌림(3xx): 알린 주소의 hello 가 리디렉트면 증명이 아니다 — 옮기지 않고 토큰도 안 간다."""
    b = others()
    b.routes[("POST", "/pair/hello")] = lambda r, s: jbody(
        302, {"error": "redirect"}, {"Location": rec.url + "/pair/hello"}
    )
    h = registered(tmp_path, rec, coord)
    rec.routes[("POST", "/worker/heartbeat")] = handed_over(b.url)
    h.w.heartbeat_once()
    assert h.w.client.server == rec.url
    assert b.with_authorization() == []


@pytest.mark.parametrize(
    "url, loopback",
    [
        ("http://localhost.:8787", True),
        ("http://127.1", True),
        ("http://0.0.0.0:8787", True),
        ("http://foo.localhost:8787", True),
        ("http://2130706433", True),
        ("http://0x7f000001", True),
        ("http://[::]:8787", True),
        ("http://192.0.2.10", False),
        ("http://10", False),
    ],
)
def test_ho35_d_other_spellings_of_loopback_are_loopback(url, loopback):
    """F2: 마지막 점 · `127.1` · `0.0.0.0` · `*.localhost` · 십진 · 십육진도 이 기계의 서버다."""
    assert rc.is_loopback_url(url) is loopback


def test_ho85_b_a_damaged_moved_file_is_ignored(tmp_path):
    """깨짐 · 반쪽 · 아주 큼 · 폴더 · 모르는 판은 옮김이 아니다 — 설정의 주소로 시작한다."""
    path = tmp_path / "server-moved.json"
    good = json.dumps(
        {"v": 1, "from": "http://a:1", "to": "http://b:1", "pair_id": None, "at": "t"}
    )
    cases = [
        "not json",
        good[: len(good) // 2],
        good + " " * 200_000,
        json.dumps({"v": 2, "from": "http://a:1", "to": "http://b:1", "pair_id": None, "at": "t"}),
        json.dumps({"v": 1, "from": "http://a:1", "to": "file:///x", "pair_id": None, "at": "t"}),
    ]
    for text in cases:
        path.write_text(text)
        assert rc.read_server_moved(path) is None
        assert rc.apply_server_moved("http://a:1", path) == ("http://a:1", None)
    path.unlink()
    path.mkdir()
    assert rc.read_server_moved(path) is None


def test_ho85_c_two_writers_at_once_leave_one_whole_file(tmp_path):
    """워커 둘 · 스레드 여럿이 함께 써도 한 번도 실패하지 않고 파일은 늘 온전하다(임시 이름이
    고유하다)."""
    import threading

    path = tmp_path / "server-moved.json"
    errors: list[BaseException] = []

    def write(i: int) -> None:
        try:
            for n in range(30):
                rc.write_server_moved(
                    path, frm="http://a:1", to=f"http://b{i}:{n}", pair_id=None, at="t"
                )
        except BaseException as e:  # noqa: BLE001
            errors.append(e)

    threads = [threading.Thread(target=write, args=(i,)) for i in range(4)]
    for t in threads:
        t.start()
    for t in threads:
        t.join()
    assert errors == []
    assert rc.read_server_moved(path) is not None
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert [p.name for p in tmp_path.iterdir()] == ["server-moved.json"]


def test_ho85_d_an_unwritable_data_dir_still_moves_and_says_so(tmp_path, rec, others):
    """쓸 수 없는 폴더: 옮김은 되고 「cannot remember the move」 한 줄이다."""
    b = others()
    b.routes[("POST", "/worker/register")] = ok_register
    rec.routes[("POST", "/worker/register")] = handed_over(b.url)
    logs: list[str] = []
    w = unpaired_worker(tmp_path, rec.url, logs)
    data = tmp_path / "data"
    data.mkdir()
    data.chmod(0o500)
    try:
        w.register()
    finally:
        data.chmod(0o700)
    assert w.client.server == b.url
    assert any("cannot remember the move" in line for line in logs), logs


def test_ho138_e_a_dead_sessions_report_follows_the_move(tmp_path, others):
    """Opus 7: 죽은 세션의 보고 큐가 가진 클라이언트도 옮긴 서버로 간다 — 세션 id 는 그 큐의
    것이다."""
    a, b = others(), others()
    cfg = WorkerConfig(server=a.url, token="tok", data_dir=str(tmp_path / "data"))
    w = rw.RemoteWorker(cfg, log=lambda m: None, wait_fn=lambda s: False)
    old = rc.WorkerClient(a.url, "tok")
    old.session_id = "d" * 32
    w.client = rc.WorkerClient(b.url, "tok")
    holder = SimpleNamespace(
        _client=old,
        dead=SimpleNamespace(session_id="d" * 32),
        proc=SimpleNamespace(client=w.client),
    )
    got = rw._JobSender.client.fget(holder)
    assert got.server == b.url and got.session_id == "d" * 32


def test_ho138_f_a_claim_answer_without_a_job_is_asked_again_slowly(tmp_path, rec, coord):
    """F4: 옮긴 서버가 빈 `{}` 를 claim 답으로 주면 뜨겁게 돌지 않고 물러서며 다시 묻는다."""
    holder: list[rw.RemoteWorker] = []

    def claim(r, s):
        if len(r.seen) >= 60:  # 뜨겁게 도는 구현이 시험을 붙잡지 못하게 — 60번째에서 멈춘다
            holder[0].stopping.set()
        return jbody(200, {})

    rec.routes[("POST", "/worker/claim")] = claim
    logs: list[str] = []
    cfg = WorkerConfig(server=rec.url, token="tok", data_dir=str(tmp_path / "data"))
    waits: list[float] = []
    w = rw.RemoteWorker(cfg, log=logs.append, wait_fn=lambda s: False)
    holder.append(w)

    def stop_after(seconds: float) -> bool:
        waits.append(seconds)
        if len(waits) >= 3:
            w.stopping.set()
        return w.stopping.is_set()

    w.stopping.wait = stop_after  # type: ignore[method-assign]
    w._lane_loop(1)
    assert len(waits) >= 3 and all(x >= rw.RETRY_WAIT_SECONDS for x in waits), waits
    assert rec.paths().count("POST /worker/claim") <= 4
    assert not any("KeyError" in line for line in logs), logs


def test_ho86_f_an_unpaired_worker_does_not_step_down_from_https_to_http(tmp_path, others):
    """제안: https 에서 http 로 내려가는 알림은 따르지 않는다 — 토큰이 평문으로 간다."""
    b = others()
    cfg = WorkerConfig(server="https://127.0.0.1:1", token="tok", data_dir=str(tmp_path / "data"))
    logs: list[str] = []
    w = rw.RemoteWorker(cfg, log=logs.append, wait_fn=lambda s: False)
    err = rc.ClientError(503, "moved", {"code": "handed_over", "to_url": b.url})
    assert w._follow_notice(err) is False
    assert w.client.server == "https://127.0.0.1:1"


# ── 3라운드: 옮김의 사슬은 파일에 남아 다시 시작을 건넌다(워커 · 앞단) ──


def test_ho84_g_the_moved_file_counts_the_chain_and_forgets_it_after_the_reset_window(tmp_path):
    """검토 2 LOW 2 · 4: 옮길 때마다 파일의 `chain` 이 하나 늘고, 앞 옮김에서 600초가 지났으면 다시
    1 이다 — 프로세스가 다시 떠도 사슬을 센다. 시각은 쓰는 쪽이 넘기는 `at` 이다(진짜 시계 없음)."""
    path = tmp_path / "server-moved.json"
    stamps = ["2026-12-04T00:00:00Z", "2026-12-04T00:05:00Z", "2026-12-04T00:20:00Z"]
    chains = []
    for i, at in enumerate(stamps):
        rc.remember_move(
            path,
            configured="http://a:1",
            current=f"http://h{i}:1",
            to=f"http://h{i + 1}:1",
            pair_id=None,
            at=at,
        )
        chains.append(json.loads(path.read_text()).get("chain"))
    assert chains == [1, 2, 1]


def test_ho84_h_a_moved_file_with_a_damaged_chain_is_not_a_move(tmp_path):
    """`chain` 이 있으면 0 이상의 정수다. 아니면 우리가 쓴 파일이 아니다."""
    path = tmp_path / "server-moved.json"
    base = {"v": 1, "from": "http://a:1", "to": "http://b:1", "pair_id": None, "at": "t"}
    for bad in ("x", -1, True, 1.5, None):
        path.write_text(json.dumps({**base, "chain": bad}))
        assert rc.read_server_moved(path) is None, bad
    path.write_text(json.dumps({**base, "chain": 2}))
    assert rc.read_server_moved(path) is not None
    path.write_text(json.dumps(base))  # 옛 파일 — `chain` 이 없다
    assert rc.read_server_moved(path) is not None
