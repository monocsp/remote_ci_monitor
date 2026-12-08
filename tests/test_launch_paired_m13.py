"""M13 PR2 — 짝지은 Rust 워커의 앞단 시험(RP35 ~ RP47 · RP85 ~ RP87 · RP189 ~ RP191).

앞단(`rcm worker`)은 같은 프로세스에서 `cli._main` 으로 돈다. 서버는 `Recorder` 이고 exec 는
`FakeExec` 가 받는다. 시계는 시험이 쥔다 — 물러서는 곳(`_hello_wait` · `_launch_sleep`)은
갈아 끼운다.
"""
# ruff: noqa: F811 — 다른 시험 모듈의 픽스처를 들여와 인자로 받는다

from __future__ import annotations

import hashlib
import json
import platform
import threading
from pathlib import Path

import pytest

from m10_system_guard import refuse_real_system  # noqa: F401  (픽스처)
from pair_vectors import VECTOR
from remote_ci_monitor import (
    __version__,
    doctor,
    follow,
    remote_worker,
    worker_binaries,
    worker_launch,
)
from remote_ci_monitor.client import ClientError, redact_userinfo
from remote_ci_monitor.config import WorkerConfig
from remote_ci_monitor.pair_state import read_pair_state
from test_pairing_client import Coordinator, Recorder, impostor_hello, jbody
from test_worker_launch_m5u import (  # noqa: F401 — 픽스처를 이 모듈에서 쓴다
    FakeExec,
    fake_binary,
    flow,
    python_worker,
    run_main,
    version_ok,
)

TARGET = "aarch64-apple-darwin"
BIN_ROUTE = worker_binaries.ROUTE + TARGET


@pytest.fixture
def rec():
    r = Recorder()
    yield r
    r.close()


@pytest.fixture
def coord():
    return Coordinator()


@pytest.fixture(autouse=True)
def _no_gate_left():
    yield
    follow.set_pair_gate(None)


class UnverifiedGate:
    """서버를 확인하지 못하는 관문 대역 — 토큰이 나가지 않는다."""

    def ensure(self, url=None):
        raise ClientError(0, "the server could not prove it is the coordinator")


def _fetch(rec, tmp_path):
    return worker_binaries.fetch(
        rec.url, "tok", TARGET, root=tmp_path / "cache", version=__version__
    )


def test_rp_redact_userinfo_hides_a_password_with_a_slash():
    # 비밀번호의 `/` 에서 끊기면 `pa/ss` 의 뒷부분이 로그에 남는다(Rust 는 마지막 `@` 까지 지운다)
    assert redact_userinfo("http://alice:pa/ss@h:8787") == "http://***@h:8787"


def test_rp_redact_userinfo_rows_of_the_shared_vector_are_what_python_answers():
    rows = json.loads(VECTOR.read_text(encoding="utf-8"))["redact_userinfo"]
    assert any(r["url"] == "http://alice:pa/ss@h:8787" for r in rows)
    for row in rows:
        assert redact_userinfo(row["url"]) == row["want"], row["url"]


# ── 바이너리 받기: 다시 해 볼 실패와 종료 2 인 실패(RP39 · RP191 · RP190) ───────────────────────


def test_rp39_an_unverified_server_makes_the_download_retryable_not_a_follow_error(rec, tmp_path):
    follow.set_pair_gate(UnverifiedGate())
    with pytest.raises(worker_binaries.FetchError) as e:
        _fetch(rec, tmp_path)
    assert e.value.retry is True
    assert rec.seen == []  # 토큰은커녕 요청 자체가 나가지 않았다


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param((302, {"Location": "http://127.0.0.1:1/x"}, b""), id="302"),
        pytest.param(jbody(403, {"error": "forbidden"}), id="403"),
        pytest.param(jbody(404, {"error": "not found"}), id="404-no-code"),
    ],
)
def test_rp191_answers_that_waiting_cannot_change_are_not_retryable(rec, tmp_path, answer):
    rec.routes[("GET", BIN_ROUTE)] = lambda r, s: answer
    with pytest.raises(worker_binaries.FetchError) as e:
        _fetch(rec, tmp_path)
    assert e.value.retry is False
    assert len(rec.seen) == 1


@pytest.mark.parametrize("status", [401, 500, 503])
def test_rp190_answers_that_may_pass_are_retryable(rec, tmp_path, status):
    rec.routes[("GET", BIN_ROUTE)] = lambda r, s: jbody(status, {"error": "later"})
    with pytest.raises(worker_binaries.FetchError) as e:
        _fetch(rec, tmp_path)
    assert e.value.retry is True


def test_rp190_find_binary_lets_a_retryable_failure_through_only_for_a_paired_config(
    rec, monkeypatch, tmp_path
):
    rec.routes[("GET", BIN_ROUTE)] = lambda r, s: jbody(500, {"error": "x"})
    monkeypatch.setattr(worker_binaries, "host_target", lambda: TARGET)
    monkeypatch.setattr(follow, "cache_root", lambda: tmp_path / "cache")
    base = {"server": rec.url, "token": "tok", "implementation": "rust"}
    with pytest.raises(worker_binaries.FetchError):
        worker_launch.find_binary(WorkerConfig(**base, pair_secret="x" * 10))
    with pytest.raises(worker_launch.LaunchError):  # 짝짓지 않은 설정은 지금처럼 종료 2
        worker_launch.find_binary(WorkerConfig(**base))


# ── 앞단의 짝지은 시작 길(RP35 ~ RP43 · RP189 ~ RP191) ──────────────────────────────────────────


@pytest.fixture
def front(monkeypatch, tmp_path, flow, version_ok):  # noqa: F811
    """`rcm worker` 앞단의 준비 — 이 머신이 공개 target 인 것처럼 하고 캐시를 시험 폴더로."""
    monkeypatch.setattr(worker_binaries, "host_target", lambda: TARGET)
    monkeypatch.setattr(follow, "cache_root", lambda: tmp_path / "cache")
    monkeypatch.setattr(worker_launch, "_launch_sleep", lambda s: None)
    waits: list[float] = []

    def sleeper(seconds: float) -> None:
        waits.append(seconds)
        if len(waits) > 60:  # 물러서기만 하고 끝나지 않는 앞단은 시험이 멈춰 준다
            raise AssertionError("the front end kept backing off")

    monkeypatch.setattr(worker_launch, "_launch_sleep", sleeper)
    return waits


def paired_toml(tmp_path: Path, rec: Recorder, coord: Coordinator, extra: str = "") -> Path:
    path = tmp_path / "worker.toml"
    path.write_text(
        'implementation = "rust"\n'
        f'server = "{rec.url}"\ntoken = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n'
        f'data_dir = "{tmp_path / "wd"}"\n{extra}'
    )
    path.chmod(0o600)
    return path


def serve(rec: Recorder, coord: Coordinator | None, *, body: bytes | None = None, sha=None):
    """진짜 코디네이터의 길 — hello · spec · health · 바이너리."""
    if coord is not None:
        rec.routes[("POST", "/pair/hello")] = coord.hello_route()
    rec.routes[("GET", "/worker/spec")] = lambda r, s: jbody(200, {"worker_protocol": 2})
    rec.routes[("GET", "/api/health")] = lambda r, s: jbody(
        200, {"ok": True, "version": __version__}
    )
    data = body if body is not None else worker_launch.header_for(platform.machine()) + b"\0" * 64
    digest = sha or hashlib.sha256(data).hexdigest()
    rec.routes[("GET", BIN_ROUTE)] = lambda r, s: (
        200,
        {
            worker_binaries.VERSION_HEADER: __version__,
            worker_binaries.SHA_HEADER: digest,
            "Content-Type": "application/octet-stream",
        },
        data,
    )


def stop_waiting(monkeypatch):
    """서버를 확인하지 못해 물러서는 자리를 끝낸다 — 시계를 건드리지 않고 「멈춤 신호」로."""
    monkeypatch.setattr(remote_worker.RemoteWorker, "_hello_wait", lambda self: True)


def test_rp37_the_binary_request_carries_a_nonce_and_follows_a_hello(
    front, monkeypatch, tmp_path, rec, coord
):
    serve(rec, coord)
    fake = FakeExec()
    cfg = paired_toml(tmp_path, rec, coord)
    run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
    got = [i for i, s in enumerate(rec.seen) if s.path.startswith(worker_binaries.ROUTE)]
    assert len(got) == 1, rec.paths()
    assert rec.seen[got[0]].headers.get("X-RCM-Pair-Nonce")
    assert any(s.path == "/pair/hello" for s in rec.seen[: got[0]])
    assert len(fake.calls) == 1
    assert fake.handoff["pair_secret"] == coord.pair_secret  # 비밀은 넘기기 문서로만 간다


def test_rp35_an_impostor_never_gets_the_binary_request(front, monkeypatch, tmp_path, rec, coord):
    serve(rec, None)
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    stop_waiting(monkeypatch)
    fake = FakeExec()
    cfg = paired_toml(tmp_path, rec, coord)
    code = run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
    assert code == 0
    assert not [p for p in rec.paths() if worker_binaries.ROUTE in p]
    assert rec.with_authorization() == []
    assert fake.calls == []


def test_rp36_an_impostor_that_announces_a_newer_version_is_not_followed(
    front, monkeypatch, tmp_path, rec, coord
):
    serve(rec, None)
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    rec.routes[("GET", "/api/health")] = lambda r, s: jbody(
        200,
        {"ok": True, "version": "99.0.0", "client_wheel": {"path": "/client/x.whl"}},
    )
    stop_waiting(monkeypatch)
    cfg = paired_toml(tmp_path, rec, coord)
    run_main(monkeypatch, ["worker", "--config", str(cfg)], FakeExec())
    assert not [p for p in rec.paths() if "/api/health" in p or "/client/" in p]


def test_rp38_a_server_that_comes_back_is_waited_for_and_then_the_exec_runs_once(
    front, monkeypatch, tmp_path, rec, coord
):
    # RP38 — 7초 뒤 켜지는 서버를 손으로 미는 대기로: 처음 둘의 hello 가 503 이고 그 뒤 진짜다
    serve(rec, coord)
    real_hello = rec.routes[("POST", "/pair/hello")]
    calls = {"n": 0}

    def late(r, s):
        calls["n"] += 1
        return jbody(503, {"error": "down"}) if calls["n"] <= 2 else real_hello(r, s)

    rec.routes[("POST", "/pair/hello")] = late
    monkeypatch.setattr(remote_worker.RemoteWorker, "_hello_wait", lambda self: False)
    fake = FakeExec()
    cfg = paired_toml(tmp_path, rec, coord)
    run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
    assert calls["n"] >= 3
    assert len(fake.calls) == 1


def test_rp40_a_verified_server_with_another_sha256_is_exit_2_and_no_python_worker(
    front, monkeypatch, tmp_path, rec, coord, python_worker
):
    serve(rec, coord, sha="0" * 64)
    fake = FakeExec()
    cfg = paired_toml(tmp_path, rec, coord)
    code = run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
    assert code == 2
    assert fake.calls == [] and python_worker == []


def test_rp41_a_verified_404_no_worker_binary_runs_the_same_config_as_a_python_worker(
    front, monkeypatch, tmp_path, rec, coord, python_worker
):
    serve(rec, coord)
    rec.routes[("GET", BIN_ROUTE)] = lambda r, s: jbody(
        404, {"error": "none", "code": worker_binaries.NO_BINARY_CODE}
    )
    fake = FakeExec()
    cfg = paired_toml(tmp_path, rec, coord)
    run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
    assert python_worker == [1]  # 이미 만든 짝지은 `RemoteWorker` 로 돈다
    assert fake.calls == []


def test_rp42_a_verified_401_before_the_download_ends_the_front_end_with_exit_0(
    front, monkeypatch, tmp_path, rec, coord, capsys, refuse_real_system
):
    # M13 PR4: 이 끝은 이제 치우기를 부른다(RP124). 격리한 홈에서 돌려 진짜 설정을 읽지 않는다
    serve(rec, coord)
    rec.routes[("GET", "/worker/spec")] = lambda r, s: coord.reject(
        s, 401, {"error": "invalid or revoked token"}
    )
    fake = FakeExec()
    cfg = paired_toml(tmp_path, rec, coord)
    code = run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
    assert code == 0
    assert "rejected this worker's token and proved it" in capsys.readouterr().err
    assert fake.calls == []
    assert not [p for p in rec.paths() if worker_binaries.ROUTE in p]


def test_rp43_the_state_file_is_released_before_the_exec_with_exited_still_null(
    front, monkeypatch, tmp_path, rec, coord
):
    serve(rec, coord)
    seen: list[tuple[str, dict | None]] = []
    threads: list[list[str]] = []

    class Probe(FakeExec):
        def __call__(self, path, argv, env):
            seen.append(read_pair_state(tmp_path / "wd", coord.pair_id))
            threads.append([t.name for t in threading.enumerate()])
            super().__call__(path, argv, env)

    cfg = paired_toml(tmp_path, rec, coord)
    before = [t.name for t in threading.enumerate()].count("pair-state")  # 앞 시험이 남긴 것
    run_main(monkeypatch, ["worker", "--config", str(cfg)], Probe())
    status, doc = seen[0]
    assert status == "ok" and doc["exited"] is None
    assert doc["server_identity"] == "verified"
    assert threads[0].count("pair-state") <= before, (
        "the state file thread was still running at the exec"
    )


def test_rp190_a_503_twice_then_the_binary_is_waited_for_not_exit_2(
    front, monkeypatch, tmp_path, rec, coord
):
    serve(rec, coord)
    good = rec.routes[("GET", BIN_ROUTE)]
    calls = {"n": 0}

    def flaky(r, s):
        calls["n"] += 1
        return jbody(503, {"error": "busy"}) if calls["n"] <= 2 else good(r, s)

    rec.routes[("GET", BIN_ROUTE)] = flaky
    fake = FakeExec()
    cfg = paired_toml(tmp_path, rec, coord)
    run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
    assert len(fake.calls) == 1
    assert front == [5.0, 10.0]  # 5 → 10초로 물러선다
    # 다시 할 때마다 관문의 확인이 먼저다(5번의 첫 요청이 hello)
    assert sum(1 for p in rec.paths() if p == "POST /pair/hello") >= 3


@pytest.mark.parametrize(
    "answer",
    [
        pytest.param((302, {"Location": "http://127.0.0.1:1/x"}, b""), id="302"),
        pytest.param(jbody(403, {"error": "forbidden"}), id="403"),
        pytest.param(jbody(404, {"error": "not found"}), id="404-no-code"),
    ],
)
def test_rp191_a_302_403_or_codeless_404_is_exit_2_after_one_request(
    front, monkeypatch, tmp_path, rec, coord, answer
):
    serve(rec, coord)
    rec.routes[("GET", BIN_ROUTE)] = lambda r, s: answer
    cfg = paired_toml(tmp_path, rec, coord)
    code = run_main(monkeypatch, ["worker", "--config", str(cfg)], FakeExec())
    assert code == 2
    assert len([p for p in rec.paths() if worker_binaries.ROUTE in p]) == 1


# ── `rcm worker --check` · doctor(RP44 ~ RP47) ─────────────────────────────────────────────────


def _check(monkeypatch, tmp_path, rec, coord, capsys):
    cfg = paired_toml(tmp_path, rec, coord)
    code = run_main(monkeypatch, ["worker", "--check", "--config", str(cfg)], FakeExec())
    out = capsys.readouterr().out
    return code, out


def _row(out: str, name: str):
    for line in out.splitlines():
        mark, _, rest = line.partition("  ")
        if rest.strip().startswith(name):
            return mark.strip(), rest.strip()
    return None


def test_rp44_check_against_an_impostor_sends_no_token_and_no_binary_request(
    front, monkeypatch, tmp_path, rec, coord, capsys
):
    serve(rec, None)
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    code, out = _check(monkeypatch, tmp_path, rec, coord, capsys)
    assert code == 1
    assert rec.with_authorization() == []
    assert not [p for p in rec.paths() if worker_binaries.ROUTE in p]


def test_rp45_check_against_an_impostor_skips_the_rust_binary_row(
    front, monkeypatch, tmp_path, rec, coord, capsys
):
    serve(rec, None)
    rec.routes[("POST", "/pair/hello")] = impostor_hello
    code, out = _check(monkeypatch, tmp_path, rec, coord, capsys)
    state, detail = _row(out, "rust binary")
    assert state == "FAIL" and "skipped: server not verified" in detail


def test_rp46_check_against_the_real_coordinator_is_ok_on_identity_binary_and_impl(
    front, monkeypatch, tmp_path, rec, coord, capsys
):
    serve(rec, coord)
    rec.routes[("GET", "/api/whoami")] = lambda r, s: jbody(200, {"name": "w1", "kind": "worker"})
    code, out = _check(monkeypatch, tmp_path, rec, coord, capsys)
    for name in ("server identity", "rust binary", "worker impl"):
        assert _row(out, name)[0] == "ok", out


def test_rp47_doctor_accepts_a_paired_rust_config(tmp_path):
    binary = fake_binary(tmp_path)
    cfg = WorkerConfig(
        server="http://127.0.0.1:1",
        token="tok",
        pair_secret="a" * 32 + ":" + "b" * 64,
        implementation="rust",
        rust_binary=str(binary),
    )
    row = doctor.impl_requirement(cfg, {})
    assert "refuses this config" not in json.dumps(row)


# ── 설정 검사(RP85 ~ RP87) ──────────────────────────────────────────────────────────────────────


def test_rp85_an_https_server_with_a_pair_secret_is_exit_2_with_no_request(
    monkeypatch, tmp_path, flow, rec, coord, capsys
):
    cfg = tmp_path / "worker.toml"
    cfg.write_text(
        'implementation = "rust"\nserver = "https://127.0.0.1:1"\n'
        f'token = "{coord.token}"\npair_secret = "{coord.pair_secret}"\n'
    )
    cfg.chmod(0o600)
    code = run_main(monkeypatch, ["worker", "--config", str(cfg)], FakeExec())
    err = capsys.readouterr().err
    assert code == 2
    assert 'server = "https://' in err and "is not supported by the Rust worker yet" in err
    assert rec.seen == []
    assert coord.pair_secret not in err


@pytest.mark.parametrize("check", [False, True])
@pytest.mark.parametrize("server", ["auto", ""])
def test_rp86_an_unpaired_auto_or_empty_server_is_refused_before_any_mdns_query(
    monkeypatch, tmp_path, flow, capsys, check, server
):
    monkeypatch.setenv("RCM_WORKER_TOKEN", "tok-rp86")
    cfg = tmp_path / "worker.toml"
    cfg.write_text(f'implementation = "rust"\nserver = "{server}"\n')
    cfg.chmod(0o600)
    argv = ["worker", "--config", str(cfg), *(["--check"] if check else [])]
    code = run_main(monkeypatch, argv, FakeExec())
    assert code == 2
    assert flow.calls == 0  # mDNS 질의 0번


def test_rp87_pair_secret_is_a_handoff_key_and_the_key_sets_are_exact():
    assert worker_launch.key_set_problems() == []
    assert "pair_secret" in worker_launch.HANDOFF_KEYS


class _StopWaiting(Exception):
    pass


def test_rp191_b_a_moved_notice_to_an_address_that_cannot_prove_itself_is_not_followed(
    front, monkeypatch, tmp_path, rec, coord
):
    """M9 PR2 x M13 PR2: 짝지은 앞단은 옮겨 가라는 알림의 주소가 같은 신원을 증명해야 옮긴다.
    증명하지 못하는 주소에는 토큰도 없고 `server-moved.json` 도 없고 exec 도 없다."""
    other = Recorder()
    try:
        serve(rec, coord)
        other.routes[("POST", "/pair/hello")] = impostor_hello
        rec.routes[("GET", BIN_ROUTE)] = lambda r, s: jbody(
            503, {"error": "moved", "code": "handed_over", "to_url": other.url}
        )
        sleeps: list[float] = []

        def sleep(seconds: float) -> None:
            sleeps.append(seconds)
            if len(sleeps) >= 2:
                raise _StopWaiting

        monkeypatch.setattr(worker_launch, "_launch_sleep", sleep)
        fake = FakeExec()
        cfg = paired_toml(tmp_path, rec, coord)
        with pytest.raises(_StopWaiting):
            run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
        assert other.with_authorization() == []
        assert not (tmp_path / "wd" / "server-moved.json").exists()
        assert fake.calls == []
    finally:
        other.close()


def test_rp48_b_the_exec_argv_and_environment_never_carry_the_pair_secret(
    front, monkeypatch, tmp_path, rec, coord
):
    """RP48 의 앞단 쪽 — 비밀 · 키 · 토큰은 넘기기 문서로만 가고 exec 의 인자나 env 에 없다."""
    serve(rec, coord)
    fake = FakeExec()
    cfg = paired_toml(tmp_path, rec, coord)
    run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
    assert len(fake.calls) == 1
    _path, argv, env = fake.calls[0]
    text = "\n".join([*argv, *env.keys(), *env.values()])
    for secret in (coord.pair_secret, coord.k.hex(), coord.token):
        assert secret not in text


def test_rp191_c_a_proved_move_is_followed_the_gate_moves_and_the_exec_runs_once(
    front, monkeypatch, tmp_path, rec, coord
):
    """리뷰 4 HIGH 1 — 증명된 옮김 뒤 관문도 새 서버의 것이다. 아니면 바이너리를 영영 못 받는다."""
    other = Recorder()
    try:
        serve(rec, coord)
        serve(other, coord)
        rec.routes[("GET", BIN_ROUTE)] = lambda r, s: jbody(
            503, {"error": "moved", "code": "handed_over", "to_url": other.url}
        )
        sleeps: list[float] = []

        def sleep(seconds: float) -> None:
            sleeps.append(seconds)
            if len(sleeps) >= 5:
                raise _StopWaiting

        monkeypatch.setattr(worker_launch, "_launch_sleep", sleep)
        fake = FakeExec()
        cfg = paired_toml(tmp_path, rec, coord)
        run_main(monkeypatch, ["worker", "--config", str(cfg)], fake)
        assert len(fake.calls) == 1, (sleeps, other.paths())
        assert fake.handoff["server"].rstrip("/") == other.url.rstrip("/")
        mine = [s.path for s in other.seen]
        assert mine and mine[0] == "/pair/hello", mine
    finally:
        other.close()


def _exited(tmp_path, coord):
    status, doc = read_pair_state(tmp_path / "wd", coord.pair_id)
    assert status == "ok", status
    return doc["exited"]


def test_rp191_d_every_non_exec_return_of_the_front_end_writes_exited(
    front, monkeypatch, tmp_path, rec, coord
):
    """리뷰 4 MED 2 — 종료 2 (바이너리 거절) 도 `exited` 를 쓴다."""
    serve(rec, coord)
    rec.routes[("GET", BIN_ROUTE)] = lambda r, s: jbody(403, {"error": "no", "code": "forbidden"})
    cfg = paired_toml(tmp_path, rec, coord)
    assert run_main(monkeypatch, ["worker", "--config", str(cfg)], FakeExec()) == 2
    got = _exited(tmp_path, coord)
    assert got and got["code"] == 2


def test_rp191_e_an_exec_error_still_writes_exited_1(front, monkeypatch, tmp_path, rec, coord):
    serve(rec, coord)

    class Boom(FakeExec):
        def __call__(self, path, argv, env):
            raise OSError(8, "Exec format error")

    cfg = paired_toml(tmp_path, rec, coord)
    assert run_main(monkeypatch, ["worker", "--config", str(cfg)], Boom()) == 1
    got = _exited(tmp_path, coord)
    assert got and got["code"] == 1


def test_rp191_f_after_a_proved_move_and_a_404_the_python_worker_talks_to_the_new_server(
    front, monkeypatch, tmp_path, rec, coord
):
    """리뷰 5 MED 1 — 증명된 옮김 뒤 `worker.client` 도 새 서버의 것이다. 새 서버가 404
    `no_worker_binary` 로 답해 Python 워커로 이어 가면 그 첫 요청이 새 서버로 간다."""
    other = Recorder()
    try:
        serve(rec, coord)
        serve(other, coord)
        rec.routes[("GET", BIN_ROUTE)] = lambda r, s: jbody(
            503, {"error": "moved", "code": "handed_over", "to_url": other.url}
        )
        other.routes[("GET", BIN_ROUTE)] = lambda r, s: jbody(
            404, {"error": "none", "code": worker_binaries.NO_BINARY_CODE}
        )
        monkeypatch.setattr(worker_launch, "_launch_sleep", lambda s: None)
        after: dict = {}

        def fake_run(self):
            before_a, before_b = len(rec.seen), len(other.seen)
            self.check_protocol()  # 토큰을 싣는 첫 요청 — 이 워커의 클라이언트가 가는 곳
            after["a"] = [s.path for s in rec.seen[before_a:]]
            after["b"] = [s.path for s in other.seen[before_b:]]
            return 0

        monkeypatch.setattr(remote_worker.RemoteWorker, "run", fake_run)
        cfg = paired_toml(tmp_path, rec, coord)
        run_main(monkeypatch, ["worker", "--config", str(cfg)], FakeExec())
        assert after["a"] == [], after
        assert any(p.startswith("/worker/spec") for p in after["b"]), after
    finally:
        other.close()
