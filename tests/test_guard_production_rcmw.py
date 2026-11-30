"""`tools/guard_production.py` 가 Rust 워커 `rcmw` 를 알아본다(M5u PR7 · RW24 · F44).

형태 A(오너 Q5 (a))에서 `rcmw run --handoff-fd <n> -- <rcm worker 의 argv>` 는 `rcm worker` 가
같은 PID 로 넘긴 워커다. 꼬리 `--` 뒤는 그 `rcm worker` 의 원래 인자이고, 넘기기 문서(fd 로 받는
JSON)에 `data_dir` 이 있다. 훅이 `rcm worker` 만 알아보면 개발 빌드의 `rcmw` 가 운영 설정 · 운영
`data_dir` 의 `worker-sessions` 를 여는 길이 남는다. 그래서 `rcmw`(이름으로 — 절대 경로, `env -S`
포장 포함)가 운영 설정 · `data_dir` · 넘기기 대상과 함께 불리면 `rcm worker` 와 같은 거부가 나와야
한다.

판정은 순수 함수(`decide`)만 본다. 운영 설치는 가짜 경로다(`test_guard_production.py` 와 같다).
운영 워커에 대한 시험은 하지 않는다(`LIVE_FORBIDDEN`).
"""

from __future__ import annotations

import json
from pathlib import Path

import pytest

from test_guard_production import CONFIG, DATA, NO_PROD, bash

PROD_WORKER = f"{CONFIG}/worker.toml"
RCMW_ABS = "/Users/me/.cache/rcm/workers/0123456789abcdef/rcmw"


def worker_config(tmp_path: Path, data: Path | str | None = None) -> Path:
    """시험 워커 설정 — 자기 `data_dir` 을 가진 진짜 파일."""
    cfg = tmp_path / "worker.toml"
    cfg.write_text(f'server = "http://127.0.0.1:8790"\ndata_dir = "{data or tmp_path / "w"}"\n')
    return cfg


def handoff(tmp_path: Path, data: Path | str, name: str = "handoff.json") -> Path:
    """넘기기 문서의 꼴(`worker_launch.handoff`) — 판정에 쓰는 것은 `data_dir` 하나다."""
    path = tmp_path / name
    path.write_text(json.dumps({"server": "http://127.0.0.1:8790", "data_dir": str(data)}))
    return path


def denied(command: str, **kw) -> str:
    verdict = bash(command, **kw)
    assert verdict is not None and verdict.decision == "deny", command
    return verdict.reason


# ── 꼬리가 운영 설정 · 운영 data_dir 을 가리킨다 ─────────────────────────────


@pytest.mark.parametrize(
    "rcm_tail",
    [
        f"worker --config {PROD_WORKER}",
        f"worker --data {DATA}",
        "worker",  # `--config` 없음 → 운영 설정 폴더까지 내려간다
        f"worker --conf {PROD_WORKER}",  # 줄인 옵션도 rcm 의 파서처럼 읽는다
    ],
)
@pytest.mark.parametrize(
    "launch",
    [
        "rcmw run --handoff-fd 3 -- {tail}",
        RCMW_ABS + " run --handoff-fd 3 -- {tail}",
        "env -S 'rcmw run --handoff-fd 3 -- {tail}'",
        "/usr/bin/env -S '" + RCMW_ABS + " run --handoff-fd 3 -- {tail}'",
        "nohup rcmw run --handoff-fd=3 -- {tail}",
    ],
)
def test_rw24_rcmw_run_gets_the_same_refusal_as_rcm_worker(rcm_tail, launch):
    want = denied(f"rcm {rcm_tail}")
    got = denied(launch.format(tail=rcm_tail))
    assert want in got, (want, got)
    assert "rcmw" in got


def test_rw24_a_copy_of_the_production_config_in_the_tail_is_refused(tmp_path):
    copy = worker_config(tmp_path, data=DATA)
    want = denied(f"rcm worker --config {copy}")
    got = denied(f"rcmw run --handoff-fd 3 -- worker --config {copy}")
    assert want in got and str(DATA) in got


# ── 넘기기 대상(fd 로 주는 문서)의 data_dir ──────────────────────────────────


@pytest.mark.parametrize("redirect", ["3<{h}", "3< {h}", "3<'{h}'"])
def test_rw24_a_handoff_file_that_names_the_production_data_dir_is_refused(tmp_path, redirect):
    h = handoff(tmp_path, DATA)
    reason = denied(f"rcmw run --handoff-fd 3 {redirect.format(h=h)}")
    assert str(DATA) in reason and str(h) in reason, reason
    # 꼬리가 시험 설정이어도 넘기기 문서가 운영이면 막는다 — rcmw 는 꼬리를 읽지 않는다
    test = worker_config(tmp_path)
    denied(f"rcmw run --handoff-fd 3 {redirect.format(h=h)} -- worker --config {test}")


def test_rw24_a_handoff_inside_the_production_data_dir_is_refused(tmp_path):
    h = handoff(tmp_path, f"{DATA}/worker-sessions/..")
    denied(f"rcmw run --handoff-fd 3 3<{h}")


def test_rw24_a_handoff_the_hook_cannot_read_is_refused(tmp_path):
    # 문서를 못 읽거나(없음 · JSON 아님 · data_dir 없음) fd 를 셸이 채우면(파이프 · here-string)
    # 훅은 그 워커가 어느 data_dir 을 열지 모른다 — 막는다
    bad = tmp_path / "bad.json"
    bad.write_text("not json")
    empty = tmp_path / "empty.json"
    empty.write_text("{}")
    for command in (
        f"rcmw run --handoff-fd 3 3<{tmp_path}/missing.json",
        f"rcmw run --handoff-fd 3 3<{bad}",
        f"rcmw run --handoff-fd 3 3<{empty}",
        "rcmw run --handoff-fd 0",
        f"cat {tmp_path}/h.json | rcmw run --handoff-fd 0",
        "rcmw run --handoff-fd 3 3<<<'{}'",
        "rcmw run",
    ):
        reason = denied(command)
        assert "rcmw" in reason, (command, reason)


# ── P3 1라운드 H1 · M1 · M2: 판정하지 못하면 막는다(fail-closed) ───────────────
#
# rcmw 는 꼬리를 읽지 않는다(`handoff::parse_args`) — 워커가 여는 data_dir 은 fd 의 문서가 정한다.
# 셸이 그 fd 를 채우는 것은 같은 fd 의 마지막 리다이렉트이고, 그것은 명령 앞 · `--` 뒤에도 쓸 수
# 있다. 훅이 그 문서를 읽어 시험 쪽이라고 확인하지 못하면 꼬리가 시험 설정이어도 막는다.


@pytest.mark.parametrize(
    "shape",
    [
        "exec 3<{prod}; rcmw run --handoff-fd 3 -- worker --config {test}",
        "rcmw run --handoff-fd 3 -- worker --config {test}",
        'rcmw run --handoff-fd 3 3<<<\'{{"data_dir":"{data}"}}\' -- worker --config {test}',
        "cat {prod} | rcmw run --handoff-fd 0 -- worker --config {test}",
        "rcmw run --handoff-fd 3 3<>{prod} -- worker --config {test}",
        "rcmw run --handoff-fd 3 3<&4 4<{good} -- worker --config {test}",
        "rcmw run --handoff-fd 3 3< <(cat {prod}) -- worker --config {test}",
        "rcmw run --handoff-fd 3 '3<{good}' -- worker --config {test}",
        "rcmw run --handoff-fd 3 3<$H -- worker --config {test}",
        "rcmw run --handoff-fd 3 -- worker --config {test} # 3<{good}",
        "{{h}}<{good} rcmw run --handoff-fd 0 -- worker --config {test}",
    ],
)
def test_rw24_p3r1_h1_a_handoff_the_hook_cannot_read_is_refused_even_with_a_test_tail(
    tmp_path, monkeypatch, shape
):
    # H1 — 꼬리가 시험 설정이라는 것만으로 지나가지 않는다
    monkeypatch.setenv("H", str(tmp_path / "good.json"))
    prod = handoff(tmp_path, DATA, "prod.json")
    good = handoff(tmp_path, tmp_path / "w", "good.json")
    test = worker_config(tmp_path)
    command = shape.format(prod=prod, good=good, test=test, data=DATA)
    reason = denied(command)
    assert "`rcmw run`" in reason and "cannot" in reason, (command, reason)


def test_rw24_p3r1_h1_the_last_redirection_of_the_fd_is_the_one_the_shell_uses(tmp_path):
    # H1 — `3<시험 3<운영` 이면 셸은 운영을 쓴다. 거꾸로면 시험이다
    prod = handoff(tmp_path, DATA, "prod.json")
    good = handoff(tmp_path, tmp_path / "w", "good.json")
    test = worker_config(tmp_path)
    for command in (
        f"rcmw run --handoff-fd 3 3<{good} 3<{prod}",
        f"rcmw run --handoff-fd 3 3<{good} 3< {prod} -- worker --config {test}",
        f"rcmw run --handoff-fd 0 <{good} 0<{prod}",
    ):
        reason = denied(command)
        assert str(prod) in reason and str(DATA) in reason, (command, reason)
    assert bash(f"rcmw run --handoff-fd 3 3<{prod} 3<{good}") is None


def test_rw24_p3r1_h1_a_redirection_after_the_double_dash_is_read(tmp_path):
    # H1 — `--` 뒤에 쓴 리다이렉트도 셸이 건다
    prod = handoff(tmp_path, DATA, "prod.json")
    good = handoff(tmp_path, tmp_path / "w", "good.json")
    test = worker_config(tmp_path)
    for command in (
        f"rcmw run --handoff-fd 3 -- worker --config {test} 3<{prod}",
        f"rcmw run --handoff-fd 3 3<{good} -- worker --config {test} 3<{prod}",
    ):
        reason = denied(command)
        assert str(prod) in reason, (command, reason)
    # 꼬리 뒤의 리다이렉트는 `rcm worker` 의 인자가 아니다 — 시험 문서면 지나간다
    assert bash(f"rcmw run --handoff-fd 3 -- worker --config {test} 3<{good}") is None


@pytest.mark.parametrize(
    "shape",
    [
        "3<{prod} rcmw run --handoff-fd 3",
        "3< {prod} rcmw run --handoff-fd 3 -- worker --config {test}",
        "<{prod} rcmw run --handoff-fd 0",
        "FOO=1 3<{prod} " + RCMW_ABS + " run --handoff-fd 3",
        "nohup 3<{prod} rcmw run --handoff-fd 3",
        "3<{prod} rcmw supervise --parent 1 --grace 5 -- rcmw run --handoff-fd 3",
    ],
)
def test_rw24_p3r1_m1_a_redirection_before_the_command_does_not_hide_rcmw(tmp_path, shape):
    # M1 — 명령 앞의 리다이렉트가 `rcmw` 를 argv[0] 에서 밀어내지 않는다
    prod = handoff(tmp_path, DATA, "prod.json")
    test = worker_config(tmp_path)
    command = shape.format(prod=prod, test=test)
    reason = denied(command)
    assert str(prod) in reason and "rcmw" in reason, (command, reason)


def test_rw24_p3r1_m1_a_redirection_before_rcm_worker_does_not_hide_it():
    # M1 — 같은 까닭으로 `rcm worker` 도 숨지 않는다
    want = denied(f"rcm worker --config {PROD_WORKER}")
    assert denied(f"2>/dev/null rcm worker --config {PROD_WORKER}") == want


def test_rw24_p3r1_m1_a_test_handoff_before_the_command_passes(tmp_path):
    good = handoff(tmp_path, tmp_path / "w", "good.json")
    assert bash(f"3<{good} rcmw run --handoff-fd 3") is None
    assert bash(f"<{good} rcmw run --handoff-fd 0 2>&1") is None
    assert bash(f"rcmw run --handoff-fd 3 3<{good} >{good}.log 2>&1 &") is None


@pytest.mark.parametrize(
    "launch",
    [
        "cargo run --bin rcmw -- run --handoff-fd 3 {redirect}",
        "cargo run --release --locked --bin=rcmw -- run --handoff-fd 3 {redirect}",
        "cargo run -p rcmw -- run --handoff-fd 3 {redirect}",
        "cargo +stable run --manifest-path rust/Cargo.toml --package rcmw -- run "
        "--handoff-fd 3 {redirect}",
        "cargo -q run -- run --handoff-fd 3 {redirect}",  # 작업 공간의 바이너리는 rcmw 하나다
        "cargo r --bin rcmw -- run --handoff-fd 3 {redirect}",
        "./target/release/rcmw run --handoff-fd 3 {redirect}",
        "rust/target/debug/rcmw run --handoff-fd 3 {redirect}",
    ],
)
def test_rw24_p3r1_m2_rcmw_through_cargo_run_gets_the_same_judgement(tmp_path, launch):
    # M2 — `cargo run …-- run …` 은 `rcmw run …` 이다
    prod = handoff(tmp_path, DATA, "prod.json")
    good = handoff(tmp_path, tmp_path / "w", "good.json")
    reason = denied(launch.format(redirect=f"3<{prod}"))
    assert str(prod) in reason and str(DATA) in reason, reason
    denied(launch.format(redirect=f"-- worker --config {PROD_WORKER}"))
    denied(launch.format(redirect=""))
    assert bash(launch.format(redirect=f"3<{good}")) is None


@pytest.mark.parametrize(
    "command",
    [
        "cargo build --release --locked --bin rcmw",
        "cargo test --locked -- run",
        "cargo run --bin rcmw -- --version",
        "cargo run --example demo -- run --handoff-fd 3",
        "cargo run --bin other -- run --handoff-fd 3",
        "cargo clippy --locked -- -D warnings",
    ],
)
def test_rw24_p3r1_m2_other_cargo_commands_pass(command):
    assert bash(command) is None, command


# ── 지나가는 것 ──────────────────────────────────────────────────────────────


def test_rw24_a_test_handoff_and_a_test_config_pass(tmp_path):
    h = handoff(tmp_path, tmp_path / "w")
    test = worker_config(tmp_path)
    assert bash(f"rcmw run --handoff-fd 3 3<{h}") is None
    assert bash(f"rcmw run --handoff-fd 3 3<{h} -- worker --config {test}") is None


@pytest.mark.parametrize(
    "command",
    [
        "rcmw --version",
        f"{RCMW_ABS} --version",
        "rcmw supervise --parent 1 --grace 5 -- sleep 1",
        "cargo build --release --locked --bin rcmw",
        "ls rust/rcmw/src",
        f"cat {RCMW_ABS}.sha256",
    ],
)
def test_rw24_other_rcmw_commands_pass(command):
    assert bash(command) is None, command


def test_rw24_no_production_install_means_no_rcmw_rule(tmp_path):
    assert bash(f"rcmw run --handoff-fd 3 -- worker --config {PROD_WORKER}", prod=NO_PROD) is None
    assert bash("rcmw run --handoff-fd 0", prod=NO_PROD) is None


# ── `rcmw supervise` 는 감싸기다 — 그 안의 명령을 판정한다 ────────────────────


@pytest.mark.parametrize(
    "inner",
    [
        f"rcm worker --config {PROD_WORKER}",
        f"rcm serve --config {CONFIG}/server.toml",
        f"rm -rf {DATA}",
        f"env RCM_SERVER_DATA_DIR={DATA} rcm serve --config /tmp/x.toml",
        f"rcmw run --handoff-fd 3 -- worker --config {PROD_WORKER}",
    ],
)
def test_rw24_rcmw_supervise_does_not_hide_the_command_it_runs(inner):
    want = bash(inner)
    assert want is not None, inner
    got = bash(f"rcmw supervise --parent 1 --grace 5 -- {inner}")
    assert got is not None and got.decision == want.decision, inner
    assert want.reason in got.reason


# ── 개발 빌드가 운영 `worker-sessions` 를 건드리지 않는다(주인 해시) ─────────


def test_rw24_a_dev_worker_on_a_test_server_leaves_the_production_sessions_alone(tmp_path):
    # 훅을 비켜 같은 data_dir 을 열어도, 주인(설정의 server · server_name · 토큰 이름의 해시)이 다른
    # 세션 폴더는 잠그지도 판정하지도 않는다 — 운영 고아를 죽이거나 운영 큐를 보내는 길이 없다.
    # 같은 판정을 Rust 는 `session::tests::rw2_` · `rl38_` 가 cargo 로 잠근다(PR3)
    from remote_ci_monitor import remote_worker as rw
    from remote_ci_monitor.config import WorkerConfig
    from test_worker_session_m5tb import _dead_folder, _kill, _spawn_group, _Who, _worker

    p = _spawn_group(["sleep", "30"])
    try:
        w = _worker(tmp_path, _Who())  # 개발 빌드 · 시험 서버(`http://srv`)
        production = rw.owner_of(
            WorkerConfig(server="http://macmini.local:8787", token="x", data_dir=str(tmp_path)),
            "build-02",
        )
        folder = _dead_folder(w, production, {7: {"pgid": p.pid, "start": rw.process_start(p.pid)}})
        before = {f: f.read_bytes() for f in folder.rglob("*") if f.is_file()}
        w.prepare_sessions()
        assert p.poll() is None  # 운영 세션의 잡 그룹을 죽이지 않는다
        assert w.previous_sessions == [] and w.unverified_sessions == []  # 운영 큐를 싣지 않는다
        assert {f: f.read_bytes() for f in folder.rglob("*") if f.is_file()} == before
    finally:
        _kill(p.pid)


def test_rw24_the_setup_worker_service_path_does_not_start_with_a_venv():
    # 서비스 PATH 앞에 rcm venv 를 두지 않는다 — 잡의 `python3` 이 그 venv 로 바뀐다(operating.md)
    import sys

    from remote_ci_monitor import cli

    parts = cli.WORKER_SERVICE_PATH.split(":")
    assert parts[0] == "/opt/homebrew/bin", parts
    assert all("venv" not in p and p != str(Path(sys.executable).parent) for p in parts), parts
    assert "/usr/sbin" in parts  # macOS 의 sysctl · ioreg
