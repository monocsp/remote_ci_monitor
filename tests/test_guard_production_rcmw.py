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
    # P3 3라운드 — 그물이 「cannot judge」 로 먼저 막아도, 그 뒤의 조각 판정이 넘기기를 읽지 못해
    # 막는다는 까닭(`_rcmw_unknown`)이 함께 나온다. 그물 뒤의 판정도 fail-closed 로 남는다
    assert "the hook cannot read it" in reason, (command, reason)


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
    # P3 3라운드 — 같은 fd 가 둘이면 거꾸로여도 막는다(「마지막이 이긴다」 를 흉내 내지 않는다)
    cannot_judge(f"rcmw run --handoff-fd 3 3<{prod} 3<{good}")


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
    # P3 3라운드 — 바탕 실행 `&` 는 조각 하나의 꼴 밖이다
    cannot_judge(f"rcmw run --handoff-fd 3 3<{good} >{good}.log 2>&1 &")


@pytest.mark.parametrize(
    "launch",
    [
        "cargo run --bin rcmw -- run --handoff-fd 3 {redirect}",
        "cargo run --release --locked --bin=rcmw -- run --handoff-fd 3 {redirect}",
        "cargo run -p rcmw -- run --handoff-fd 3 {redirect}",
        "cargo +stable run --manifest-path rust/Cargo.toml --package rcmw -- run "
        "--handoff-fd 3 {redirect}",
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
    # P3 3라운드 — 안쪽이 평범한 rcmw 명령이 아니면 둘 다 「cannot judge」 이고, 그 뒤에 붙는
    # 「혼자서도 막히는 까닭」 이 안쪽 명령의 것이다
    assert want.reason.rsplit("refused too: ", 1)[-1] in got.reason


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


# ── P3 2라운드: 가드가 확실히 읽지 못하는 rcmw 글은 막는다(fail-closed) ─────────
#
# 1 · 2라운드 HIGH 는 모두 같은 종류였다 — 가드의 셸 해석이 bash 와 어긋나는 철자(유니코드 숫자,
# 줄 잇기, `$'…'`, 한 개짜리 `&`, `$(…)`)가 있으면 그 틈으로 운영 data_dir 을 여는 `rcmw run` 이
# 지나갔다. 운영 설치가 있으면 rcmw 를 부를 수 있는 명령은 가드가 확실히 읽는 단순한 글일 때만
# 판정하고, 그 밖은 「cannot judge」 로 막는다.


def hook(command: str, monkeypatch, capsys, prod=None) -> dict:
    """훅 진입점(`main`)을 지나는 판정 — 예외가 경고 · 허용으로 새는지 본다."""
    import io
    import sys

    from test_guard_production import PROD, guard

    monkeypatch.setattr(guard, "find_production", lambda: prod or PROD)
    payload = {"tool_name": "Bash", "tool_input": {"command": command}, "cwd": "/tmp"}
    monkeypatch.setattr(sys, "stdin", io.StringIO(json.dumps(payload)))
    assert guard.main() == 0
    return json.loads(capsys.readouterr().out or "{}")


def hook_denied(command: str, monkeypatch, capsys) -> str:
    out = hook(command, monkeypatch, capsys)
    decision = out.get("hookSpecificOutput", {}).get("permissionDecision")
    assert decision == "deny", (command, out)
    return out["hookSpecificOutput"]["permissionDecisionReason"]


def cannot_judge(command: str, **kw) -> str:
    reason = denied(command, **kw)
    assert "cannot judge" in reason and "rcmw" in reason, (command, reason)
    return reason


@pytest.fixture
def docs(tmp_path):
    """(운영 넘기기, 시험 넘기기, 시험 워커 설정)"""
    prod = handoff(tmp_path, DATA, "prod.json")
    good = handoff(tmp_path, tmp_path / "w", "good.json")
    return prod, good, worker_config(tmp_path)


def test_rw24_p3r2_1_a_unicode_digit_does_not_make_the_hook_allow(docs, monkeypatch, capsys):
    # 1 (HIGH) — `²` 는 isdigit 이지만 int 가 못 읽는다. 훅이 터져 경고하고 허용했다. `rcm worker`
    # 는 이 PR 전에는 막혔다
    prod, good, _ = docs
    for command in (
        f"rcmw run --handoff-fd 3 3<{prod} ²>x",
        f"rcm worker --config {PROD_WORKER} ²>x",
    ):
        hook_denied(command, monkeypatch, capsys)


def test_rw24_p3r2_1_an_arabic_indic_digit_is_not_the_fd(docs):
    # 1 (HIGH) — `٣<good` 은 bash 에서 fd 3 이 아니다(낱말 `٣` 와 fd 0). fd 3 은 운영이다
    prod, good, _ = docs
    cannot_judge(f"rcmw run --handoff-fd 3 3<{prod} ٣<{good}")


def test_rw24_p3r2_1_only_ascii_digits_name_a_fd():
    # 1 — `_redirections` 는 ASCII 숫자만 fd 로 읽는다. 다른 숫자는 낱말이고 리다이렉션은 fd 0 · 1
    from test_guard_production import guard

    assert [r.fds for r in guard._redirections("x 3<a ٣<b")] == [{3}, {0}]
    assert [r.fds for r in guard._redirections("x ²>y")] == [{1}]


@pytest.mark.parametrize(
    "shape",
    [
        "rcmw run --handoff-fd 3 3<{good} \\\n 3<{prod}",
        "rcmw run --handoff-fd 3 \\\n 3<{prod}",
        "echo \\'; rcmw run --handoff-fd 3 3<{prod}; echo \\'",
    ],
)
def test_rw24_p3r2_2_a_line_continuation_or_backslash_is_refused(docs, shape):
    # 2 (HIGH) — 줄 잇기는 bash 가 한 줄로 잇는다. `\'` 는 따옴표가 아니다
    prod, good, _ = docs
    cannot_judge(shape.format(prod=prod, good=good))


def test_rw24_p3r2_2_a_line_continued_rcmw_with_a_test_handoff_is_refused_too(docs):
    # 2 — 흔한 꼴이지만 rcmw 는 한 줄로 쓴다(가드가 확실히 읽는 글만 판정한다)
    _, good, _ = docs
    cannot_judge(f"rcmw run --handoff-fd 3 \\\n 3<{good}")


@pytest.mark.parametrize(
    "command",
    [
        f"echo \\'; rcm worker --config {PROD_WORKER}; echo \\'",
        f"rm \\\n -rf {DATA}",
        f"rcm worker \\\n --config {PROD_WORKER}",
    ],
)
def test_rw24_p3r2_2_the_split_reads_backslashes_as_bash_does(command):
    # 2 — `_split_segments` 는 줄 잇기를 잇고 `\'` 를 글자로 읽는다(rcm worker · rm 도 같은 틈)
    denied(command)


@pytest.mark.parametrize(
    "shape",
    [
        "rcmw run --handoff-fd 3 3<{good} -- $'\\'' 3<{prod}",
        "echo $'\\''; rcmw run --handoff-fd 3 3<{prod}; echo $'\\''",
    ],
)
def test_rw24_p3r2_3_an_ansi_c_quote_is_refused(docs, shape):
    # 3 (HIGH) — `$'…'` 안의 `\'` 는 이스케이프다. 가드는 평범한 `'` 로 읽어 따옴표 끝을 잘못 맞췄다
    prod, good, _ = docs
    cannot_judge(shape.format(prod=prod, good=good))


def test_rw24_p3r2_3_the_split_reads_ansi_c_quotes_as_bash_does():
    # 3 — `rcm worker` 도 같은 틈이었다
    denied(f"echo $'\\''; rcm worker --config {PROD_WORKER}; echo $'\\''")


@pytest.mark.parametrize(
    "shape",
    [
        "rcmw run --handoff-fd 3 3<{prod} & true 3<{good}",
        "true & rcmw run --handoff-fd 3 3<{prod}",
    ],
)
def test_rw24_p3r2_4_a_single_ampersand_is_a_separator(docs, shape):
    # 4 (HIGH) — 한 개짜리 `&` 는 명령을 나눈다
    prod, good, _ = docs
    reason = denied(shape.format(prod=prod, good=good))
    assert "rcmw" in reason, reason


def test_rw24_p3r2_4_a_single_ampersand_does_not_hide_rcm_worker():
    # 4 — 이 PR 전부터 있던 `rcm worker` 의 같은 틈
    want = denied(f"rcm worker --config {PROD_WORKER}")
    assert denied(f"true & rcm worker --config {PROD_WORKER}") == want


@pytest.mark.parametrize(
    "shape",
    [
        "rcmw run --handoff-fd 3 3<{prod} $(true 3<{good})",
        "rcmw run --handoff-fd 3 3<{prod} `true 3<{good}`",
        "rcmw run --handoff-fd 3 3<{good} -- worker --config <(cat {prod})",
        "echo $(rcmw run --handoff-fd 3 3<{prod})",
    ],
)
def test_rw24_p3r2_5_a_command_substitution_is_refused(docs, shape):
    # 5 (MED) — 치환 안의 리다이렉션은 바깥 명령의 것이 아니다. 치환 안의 rcmw 도 실행된다
    prod, good, _ = docs
    cannot_judge(shape.format(prod=prod, good=good))


@pytest.mark.parametrize(
    "shape",
    [
        "eval 'rcmw run --handoff-fd 3 3<{good}'",
        "bash -c 'rcmw run --handoff-fd 3 3<{good}'",
        "sh -c 'rcmw run --handoff-fd 3 3<{good}'",
        "echo {good} | xargs rcmw run --handoff-fd 3",
        "rcmw run --handoff-fd 3 3<{good} # 3<{prod}",
        "rcmw run --handoff-fd 3 3<{good} -- worker --config {{a,b}}",
        "cat <<EOF\n'\nEOF\nrcmw run --handoff-fd 3 3<{prod}",
        "rcmw run --handoff-fd 3 3<{good}\x00",
        # 명령 자리에 가드가 읽지 않는 낱말이 오면 그 뒤의 rcmw 가 판정에서 빠진다
        "if true; then rcmw run --handoff-fd 3 3<{prod}; fi",
        "! rcmw run --handoff-fd 3 3<{prod}",
        "caffeinate -i rcmw run --handoff-fd 3 3<{prod}",
        "sudo -u me rcmw run --handoff-fd 3 3<{prod}",
        "time -p rcmw run --handoff-fd 3 3<{prod}",
        "R=rcmw; $R run --handoff-fd 3 3<{prod}",
        "noglob rcmw run --handoff-fd 3 3<{prod}",
        "=rcmw run --handoff-fd 3 3<{prod}",
        "echo rcmw run --handoff-fd 3 3<{good} | sh",
    ],
)
def test_rw24_p3r2_the_hook_refuses_rcmw_text_it_cannot_read_as_bash_does(docs, shape):
    # 원칙 — 목록이 정본은 아니다: 가드가 bash 와 같게 읽는다고 보일 수 없는 것은 막는다
    prod, good, _ = docs
    cannot_judge(shape.format(prod=prod, good=good))


def test_rw24_p3r2_6_cargo_run_names_rcmw_only_with_a_handoff_fd():
    # 6 (LOW) — 대상 없는 `cargo run -- run …` 은 `--handoff-fd` 가 있을 때만 rcmw 다. rcmw 의
    # `run` 은 `--handoff-fd` 없이는 시작하지 않는다(`handoff::parse_args`)
    for command in ("cargo run -- run serve", "cargo run -- run", "cargo run -q -- run --port 3"):
        assert bash(command) is None, command
    denied("cargo run -- run --handoff-fd 3")


def test_rw24_p3r2_6_a_nul_in_the_handoff_path_is_unreadable(tmp_path):
    # 6 (LOW) — `Path.open` 은 NUL 에 ValueError 를 낸다. 「읽지 못함」 이다
    from test_guard_production import guard

    assert guard._handoff_data_dir(tmp_path / "a\x00b.json", tmp_path) is None


def test_rw24_p3r2_6_a_fifo_handoff_is_not_opened(tmp_path, monkeypatch):
    # 6 (LOW) — `3<fifo` 는 쓰는 쪽이 올 때까지 open 이 멈춘다. 정규 파일이 아니면 열지 않는다
    import os

    from test_guard_production import guard

    fifo = tmp_path / "h.fifo"
    os.mkfifo(fifo)
    opened: list[Path] = []
    real_open = Path.open

    def recording_open(self, *a, **kw):
        if self == fifo:
            opened.append(self)
            raise OSError("would block")
        return real_open(self, *a, **kw)

    monkeypatch.setattr(Path, "open", recording_open)
    assert guard._handoff_data_dir(fifo, tmp_path) is None
    assert opened == []
    denied(f"rcmw run --handoff-fd 3 3<{fifo}")


def test_rw24_p3r2_a_crash_while_judging_rcm_or_rcmw_is_a_deny(monkeypatch, capsys):
    # 해석기의 어떤 예외도 허용이 되지 않는다 — rcm · rcmw · cargo-rcmw 를 부를 수 있는 명령의
    # 판정 중 예외는 거절이다. rcm 과 무관한 명령은 그대로 경고만 남긴다
    from test_guard_production import guard

    def boom(*_a, **_kw):
        raise RuntimeError("boom")

    monkeypatch.setattr(guard, "_redirections", boom)
    for command in (
        "rcmw run --handoff-fd 3 3</tmp/h.json",
        "cargo run --bin rcmw -- run --handoff-fd 3 3</tmp/h.json",
        "rcm worker --config /tmp/w.toml",
    ):
        assert "boom" in hook_denied(command, monkeypatch, capsys), command
    out = hook("ls /tmp", monkeypatch, capsys)
    assert "hookSpecificOutput" not in out and "boom" in out.get("systemMessage", ""), out


def test_rw24_p3r2_rcmw_in_capitals_is_rcmw_on_a_case_folding_disk(docs, monkeypatch):
    # macOS 의 디스크는 대소문자를 가리지 않는다 — `RCMW` 도 rcmw 를 실행한다(`FOLD_CASE`)
    from test_guard_production import guard

    prod, _, _ = docs
    monkeypatch.setattr(guard, "FOLD_CASE", True)
    denied(f"RCMW run --handoff-fd 3 3<{prod}")
    denied(f"./target/release/Rcmw run --handoff-fd 3 3<{prod}")


# ── P3 2라운드: 막으면 안 되는 단순한 명령 ─────────────────────────────────────


def test_rw24_p3r2_simple_test_commands_still_pass(docs):
    _, good, test = docs
    for command in (
        f"rcmw run --handoff-fd 3 3<{good}",
        f"rcmw run --handoff-fd 3 3<{good} -- worker --config {test}",
        f"rcmw run --handoff-fd 3 3<'{good}' >/tmp/w.log 2>&1",
        "rcmw --version",
        f"cargo run --bin rcmw -- run --handoff-fd 3 3<{good}",
    ):
        assert bash(command) is None, command


def test_rw24_p3r2_no_production_install_means_no_simple_text_rule(docs):
    prod, good, _ = docs
    for command in (
        f"rcmw run --handoff-fd 3 \\\n 3<{good}",
        f"rcmw run --handoff-fd 3 3<{good} $(true)",
        f"true & rcmw run --handoff-fd 3 3<{prod}",
    ):
        assert bash(command, prod=NO_PROD) is None, command


@pytest.mark.parametrize(
    "command",
    [
        "git status && git diff | head -20",
        "git log --oneline -5 || true",
        "ls -la rust/rcmw/src/*.rs",
        "wc -l rust/rcmw/src/*.rs | tail -1",
        "cat target/release/rcmw.sha256 | cut -d' ' -f1",
        "grep -rn 'rcmw' tools | head",
        "./.venv/bin/python -m pytest \\\n  tests/test_guard_production_rcmw.py -q",
        "python3 -c 'print(1)' && pytest -q",
        "cargo build --release \\\n  --locked && cargo test --locked -- --nocapture",
        "gh pr view 315 --json title | cat",
        "git commit \\\n  -F msg.txt",
        "sleep 1 & wait",
        "ls &>/dev/null; ls 2>&1 | head",
        "echo a\\;b",
    ],
)
def test_rw24_p3r2_common_commands_still_pass(command):
    assert bash(command) is None, command


# ── P3 3라운드: rcmw 판정은 setup 식 허용 목록이다 ───────────────────────────────
#
# 세 라운드 연속 같은 종류의 HIGH(가드의 셸 읽기가 bash 와 다른 철자)가 나왔다. 그래서 `rcm setup`
# 규칙과 같은 허용 목록으로 바꾼다(결정 2026-11-30). 그물: 따옴표 밖 낱말 `--handoff-fd`(따옴표 글
# 안의 것도, 그 글이 git · gh 가 아닌 명령의 인자이면), 따옴표 밖 명령 자리의 `rcmw`. 그물에 든 글은
# 글 전체가 평범한 rcmw 명령 하나일 때만 판정하고 그 밖은 「cannot judge」 로 막는다.


@pytest.mark.parametrize(
    "shape",
    [
        # 이름을 바꾼 복사본 · 링크 · 별칭 — 머리가 rcmw 가 아니어도 `--handoff-fd` 가 그물이다
        "cp rust/target/release/rcmw /tmp/w && /tmp/w run --handoff-fd 3 3<{prod}",
        "/tmp/w run --handoff-fd 3 3<{prod}",
        "/tmp/w run --handoff-fd 3 3<{good}",
        "ln -s {rcmw} ./w && ./w run --handoff-fd 3 3<{prod}",
        "./w run --handoff-fd 3 3<{good}",
        "alias w=rcmw; w run --handoff-fd 3 3<{prod}",
        "shopt -s expand_aliases\nalias w=rcmw\nw run --handoff-fd 3 3<{prod}",
        # 목록 밖의 런처
        "taskset -c 0 rcmw run --handoff-fd 3 3<{prod}",
        "lockf /tmp/l rcmw run --handoff-fd 3 3<{prod}",
        "chrt -f 1 rcmw run --handoff-fd 3 3<{prod}",
        "numactl -C 0 rcmw run --handoff-fd 3 3<{prod}",
        "systemd-run --user rcmw run --handoff-fd 3 3<{prod}",
        # 따옴표 글 안의 `--handoff-fd` — git · gh 가 아닌 명령의 인자다
        'tmux new -d "rcmw run --handoff-fd 3 3<{prod}"',
        "perl -e 'system \"rcmw run --handoff-fd 3 3<{prod}\"'",
        "ssh build-02 'rcmw run --handoff-fd 3 3<{prod}'",
        "python3 -c 'import os; os.system(\"/tmp/w run --handoff-fd 3 3<{prod}\")'",
        # 펼치기로 가린 이름 — 「--h」 로 시작하는 낱말의 `$` · 글롭, 명령 자리의 글롭
        "/tmp/w run --handoff-f$X 3 3<{prod}",
        "X=d; ./target/release/r?mw run --handoff-f$X 3 3<{prod}",
        "./target/release/r?mw run $F 3 3<{prod}",
        # git · gh 의 인자여도 명령 치환은 실행된다
        'git commit -m "$(rcmw run --handoff-fd 3 3<{prod})"',
        'gh pr comment 1 --body "`/tmp/w run --handoff-fd 3 3<{prod}`"',
        # 셸이 읽는 here-document 몸
        "sh <<'EOF'\nrcmw run --handoff-fd 3 3<{prod}\nEOF",
        "cat <<EOF | sh\n/tmp/w run --handoff-fd 3 3<{prod}\nEOF",
    ],
)
def test_rw24_p3r3_a_command_that_is_not_one_plain_rcmw_command_is_refused(docs, shape):
    # HIGH — 머리가 rcmw 가 아니면 판정하지 않던 틈. `--handoff-fd` 가 보이면 그물이고, 꼴 밖이면
    # 막는다
    prod, good, _ = docs
    cannot_judge(shape.format(prod=prod, good=good, rcmw=RCMW_ABS))


@pytest.mark.parametrize(
    "shape",
    [
        "cd -P /other && rcmw run --handoff-fd 3 3<h.json",
        "cd -- /other && rcmw run --handoff-fd 3 3<h.json",
        "pushd /other && rcmw run --handoff-fd 3 3<h.json",
        "pushd /other; rcmw run --handoff-fd 3 3<h.json",
        "cp {prod} h.json && rcmw run --handoff-fd 3 3<h.json",
        "cp {prod} {good} && rcmw run --handoff-fd 3 3<{good}",
        "rcmw run --handoff-fd 3 3<{good} >{good}.log 2>&1 &",
        "rcmw run --handoff-fd 3 3<{good} && echo done",
        'rcmw run --handoff-fd 3 3<"{good}" || true',
        "FOO=1 rcmw run --handoff-fd 3 3<{good}",
        "env rcmw run --handoff-fd 3 3<{good}",
        "nohup rcmw run --handoff-fd 3 3<{good}",
    ],
)
def test_rw24_p3r3_one_command_only_no_cd_no_second_command(docs, shape):
    # HIGH · MED — 조각이 정확히 하나이고 cd · pushd · 감싸기 · 할당 · 바탕 실행이 없어야 한다
    prod, good, _ = docs
    cannot_judge(shape.format(prod=prod, good=good))


@pytest.mark.parametrize(
    "shape",
    [
        "rcmw run --handoff-fd 3 3<{prod} 3<{good}",
        "rcmw run --handoff-fd 3 3<{good} 3<{good}",
        "rcmw run --handoff-fd 3 3<{good} -- worker --config {test} 3<{good}",
        "rcmw run --handoff-fd 3 3<{good} 3>/tmp/x",
        "rcmw run --handoff-fd 3 3<{good} 0<{good}",
        "rcmw run --handoff-fd 1 1<{good} >/tmp/x",
        "rcmw run --handoff-fd 3 3<>{good}",
        "rcmw run --handoff-fd 3 3<&0 <{good}",
        "rcmw run --handoff-fd 3 3<{good} >&/tmp/x",
        "rcmw run --handoff-fd=3 3<{good}",
        "rcmw run --handoff-fd 3 --handoff-fd 4 3<{good}",
        "rcmw run --handoff-fd 3 extra 3<{good}",
        "rcmw run --handoff-fd +3 3<{good}",
        "rcmw run --handoff-fd 3 3<{good}x>/tmp/y",
        "rcmw run --handoff-fd 3 3<~other/h.json",
    ],
)
def test_rw24_p3r3_the_handoff_fd_has_exactly_one_plain_input_redirect(docs, shape):
    # 같은 fd 가 둘이면 「마지막이 이긴다」 를 흉내 내지 않고 막는다(zsh 의 MULTIOS 는 둘을 잇는다).
    # 넘기기 fd 의 입력 리다이렉트는 `N<파일` 하나뿐이고, 다른 입력 · 그 fd 의 출력은 없다
    prod, good, test = docs
    cannot_judge(shape.format(prod=prod, good=good, test=test))


@pytest.mark.parametrize(
    "shape",
    [
        "cargo -q run -- run --handoff-fd 3 3<{good}",
        "cargo run -- run --handoff-fd 3 3<{good}",
        "cargo run --example demo -- run --handoff-fd 3 3<{good}",
        "cargo run --bin other -- run --handoff-fd 3 3<{good}",
        "cargo run --bin rcmw --bin other -- run --handoff-fd 3 3<{good}",
        "cargo test -- --handoff-fd 3",
        "cargo run --bin rcmw --handoff-fd 3 -- run --handoff-fd 3 3<{good}",
    ],
)
def test_rw24_p3r3_cargo_run_must_name_rcmw(docs, shape):
    # `cargo run` 은 `--bin rcmw` · `--bin=rcmw` · `-p rcmw` · `--package rcmw` 로 rcmw 를
    # 골라야 한다
    _, good, _ = docs
    cannot_judge(shape.format(good=good))


@pytest.mark.parametrize(
    "shape",
    [
        "rcmw supervise --parent 1 --grace 5 -- nohup rcmw run --handoff-fd 3 3<{good}",
        "rcmw supervise --parent 1 --grace 5 -- /tmp/w run --handoff-fd 3 3<{good}",
        "rcmw supervise --parent 1 --grace 5 -- sh -c 'rcmw run --handoff-fd 3 3<{good}'",
        "rcmw supervise --parent 1 --grace 5 -- rcmw run --handoff-fd 3 3<{good} 3<{prod}",
        "rcmw supervise --parent 1 --grace 5 -- FOO=1 rcm worker --config {test}",
    ],
)
def test_rw24_p3r3_supervise_judges_its_command_by_the_same_rule(docs, shape):
    # `rcmw supervise … -- <명령>` 의 안쪽 명령도 같은 규칙이다 — 감싸기 · 이름 바꾼 rcmw 는
    # 꼴 밖이다
    prod, good, test = docs
    cannot_judge(shape.format(prod=prod, good=good, test=test))


@pytest.mark.parametrize(
    "shape",
    [
        "rcmw --version | head -1",
        "cd /tmp && rcmw --version",
        "rcmw --version; true",
        "time rcmw --version && true",
    ],
)
def test_rw24_p3r3_rcmw_in_a_command_place_puts_the_whole_text_under_the_net(shape):
    # 그물: 따옴표 밖 명령 자리의 `rcmw` — 평범한 rcmw 명령 하나가 아니면 막는다
    cannot_judge(shape)


@pytest.mark.parametrize(
    "quote",
    [
        "echo >'f'& rcm worker --config {prod}",
        'cat <"in"& rcm worker --config {prod}',
        "echo >$'f'& rcm worker --config {prod}",
        'echo 2>"f"& rcm worker --config {prod}',
    ],
)
def test_rw24_p3r3_4_a_quoted_redirect_target_does_not_glue_the_next_ampersand(quote):
    # HIGH(4) — 따옴표가 닫힌 뒤 `prev` 가 `>` · `<` 로 남아 `&` 를 `>&` 로 읽었다. rcm worker
    # 에도 걸린다
    want = denied(f"rcm worker --config {PROD_WORKER}")
    assert denied(quote.format(prod=PROD_WORKER)) == want


def test_rw24_p3r3_4_the_split_sees_the_ampersand_after_a_quoted_target():
    from test_guard_production import guard

    assert guard._split_segments("echo >'f'& ls") == ["echo >'f'", " ls"]
    assert guard._split_segments('cat <"in"& ls') == ['cat <"in"', " ls"]
    assert guard._split_segments("echo >$'f'& ls") == ["echo >$'f'", " ls"]
    assert guard._split_segments("ls 2>&1 & ls") == ["ls 2>&1 ", " ls"]


# ── P3 3라운드: 막으면 안 되는 것 ──────────────────────────────────────────────


@pytest.mark.parametrize(
    "command",
    [
        'git commit -m "feat(rust): rcmw 를 고친다"',
        'git commit -m "fix(guard): rcmw run --handoff-fd 3 3<h.json 을 읽는다"',
        "git commit -F /tmp/msg.txt",
        "gh pr create --base dev --title 'x' --body-file pr-body.md",
        "gh pr comment 315 --body 'rcmw run --handoff-fd 3 3<h.json 은 막힌다'",
        "grep -rn 'rcmw' tools",
        "grep -rn -- --handoff-fd rust/rcmw/src",
        "ls rust/rcmw/src/*.rs",
        "cat rust/rcmw/src/handoff.rs | head -20",
        'echo "rcmw run --handoff-fd 3 3<h.json"',
        "python3 -c 'print(1)'",
        './.venv/bin/python -m pytest tests/test_guard_production_rcmw.py -k "a and b" -q',
        "cd rust && cargo test --locked",
        "cargo build -p rcmw",
        "rcmw --version",
        f"{RCMW_ABS} --version",
        "rcmw supervise --parent 1 --grace 5 -- sleep 1",
        # 글만 남기는 git 의 here-document 몸(정확히 이 꼴, P3 5라운드 `_message_heredoc`)
        "git commit -F - <<'EOF'\nfix(guard): rcmw run --handoff-fd 3 3<h.json\nEOF",
    ],
)
def test_rw24_p3r3_ordinary_commands_pass(command):
    assert bash(command) is None, command


@pytest.mark.parametrize(
    "shape",
    [
        "rcmw run --handoff-fd 3 3<{good}",
        "rcmw run --handoff-fd 3 3< {good}",
        "rcmw run --handoff-fd 03 3<{good}",
        "rcmw run --handoff-fd 0 <{good}",
        "3<{good} rcmw run --handoff-fd 3",
        "rcmw run --handoff-fd 3 3<{good} >{good}.log 2>&1",
        "rcmw run --handoff-fd 3 3<{good} >>{good}.log 2>>{good}.err",
        "rcmw run --handoff-fd 3 3<{good} &>{good}.log",
        "rcmw run --handoff-fd 3 3<'{good}' -- worker --config '{test}'",
        "rcmw run --handoff-fd 3 -- worker --config {test} 3<{good}",
        "{rcmw} run --handoff-fd 3 3<{good}",
        "./target/release/rcmw run --handoff-fd 3 3<{good}",
        "cargo run --bin rcmw -- run --handoff-fd 3 3<{good}",
        "cargo run --release --bin=rcmw -- run --handoff-fd 3 3<{good}",
        "cargo run -p rcmw -- run --handoff-fd 3 3<{good}",
        "cargo +stable run --manifest-path rust/Cargo.toml --package rcmw -- run --handoff-fd 3 "
        "3<{good}",
        "rcmw supervise --parent 1 --grace 5 -- rcmw run --handoff-fd 3 3<{good}",
        "rcmw supervise --parent 1 --grace 5 -- rcm worker --config {test}",
    ],
)
def test_rw24_p3r3_a_plain_rcmw_command_with_a_test_handoff_passes(docs, shape):
    _, good, test = docs
    command = shape.format(good=good, test=test, rcmw=RCMW_ABS)
    assert bash(command) is None, command


def test_rw24_p3r3_a_plain_relative_handoff_is_read_from_the_hook_cwd(tmp_path):
    good = handoff(tmp_path, tmp_path / "w", "h.json")
    prod = handoff(tmp_path, DATA, "p.json")
    assert bash(f"rcmw run --handoff-fd 3 3<{good.name}", cwd=tmp_path) is None
    reason = denied(f"rcmw run --handoff-fd 3 3<{prod.name}", cwd=tmp_path)
    assert str(prod) in reason and str(DATA) in reason, reason


def test_rw24_p3r3_a_plain_command_with_a_production_handoff_names_it(docs):
    # 평범한 꼴이면 기존 판정(넘기기의 data_dir) 문구가 나온다
    prod, _, _ = docs
    for command in (
        f"rcmw run --handoff-fd 3 3<{prod}",
        f"cargo run --bin rcmw -- run --handoff-fd 3 3<{prod}",
        f"rcmw supervise --parent 1 --grace 5 -- rcmw run --handoff-fd 3 3<{prod}",
    ):
        reason = denied(command)
        assert str(prod) in reason and str(DATA) in reason and "cannot judge" not in reason


def test_rw24_p3r3_a_refused_shape_also_says_the_rule_that_refuses_it_alone(docs):
    # 꼴 밖이라 막힌 글이 혼자서도 막히는 것이면(운영 넘기기 · 운영 설정) 그 까닭도 함께 말한다
    prod, good, _ = docs
    reason = cannot_judge(f"rcmw run --handoff-fd 3 3<{good} 3<{prod}")
    assert str(prod) in reason, reason
    want = denied(f"rcm worker --config {PROD_WORKER}")
    reason = cannot_judge(f"nohup rcmw run --handoff-fd 3 -- worker --config {PROD_WORKER}")
    assert want in reason, reason


def test_rw24_p3r3_a_cargo_run_that_names_no_binary_never_passes(docs):
    # 대상을 고르지 않은 `cargo run -- run --handoff-fd …` 은 평범한 rcmw 명령의 꼴이 아니라 운영
    # 넘기기든 시험 넘기기든 지나가지 않는다(P3 1라운드 M2 의 바뀜). rcmw 를 고른 `cargo run`
    # 만 rcmw 로 읽는다(`_cargo_rcmw`)
    prod, good, _ = docs
    cannot_judge(f"cargo -q run -- run --handoff-fd 3 3<{prod}")
    cannot_judge(f"cargo -q run -- run --handoff-fd 3 3<{good}")
    from test_guard_production import guard

    assert guard._cargo_rcmw(["cargo", "-q", "run", "--", "run", "--handoff-fd", "3"]) is None
    assert guard._cargo_rcmw(["cargo", "run", "-p", "rcmw", "--", "run"]) == ["rcmw", "run"]


def test_rw24_p3r3_no_production_install_means_no_rcmw_net(docs):
    prod, good, _ = docs
    for command in (
        f"/tmp/w run --handoff-fd 3 3<{prod}",
        f"cd /tmp && rcmw run --handoff-fd 3 3<{good} &",
        f'tmux new -d "rcmw run --handoff-fd 3 3<{prod}"',
        "rcmw --version | head -1",
    ):
        assert bash(command, prod=NO_PROD) is None, command


# ── P3 4라운드: 그물 밖이라고 건너뛰는 것은 글로 읽는 here-document 몸뿐이다 ─────────────
#
# 3라운드는 그물 밖 글에서 rcmw 로 읽힌 조각을 모두 건너뛰었다. 그래서 그물이 명령 자리로 보지
# 않는 rcmw(`cargo run -p rcmw` 의 인자, `{fd}<x` 뒤의 머리)가 감싼 운영 명령이 다시 지나갔다.
# 3라운드 전에는 막혔다.

WORKER_PROD = f"rcm worker --config {PROD_WORKER}"


@pytest.mark.parametrize(
    "shape",
    [
        "cargo run -p rcmw -- supervise --parent 1 --grace 5 -- {inner}",
        "cargo run --bin rcmw -- supervise --parent 1 --grace 5 -- {inner}",
        "cargo r --package=rcmw -- supervise --parent 1 --grace 5 -- {inner}",
        "{{fd}}<x rcmw supervise --parent 1 --grace 5 -- {inner}",
        "{{fd}}<x cargo run -p rcmw -- supervise --parent 1 --grace 5 -- {inner}",
        "3<x rcmw supervise --parent 1 --grace 5 -- {inner}",
        "time cargo run -p rcmw -- supervise --parent 1 --grace 5 -- {inner}",
        "nice -n 5 rcmw supervise --parent 1 --grace 5 -- {inner}",
        "env -u X rcmw supervise --parent 1 --grace 5 -- {inner}",
        "timeout -s KILL 5 rcmw supervise --parent 1 --grace 5 -- {inner}",
        # 셸이 실행하는 here-document 몸은 글이 아니다
        "bash <<'EOF'\ncargo run -p rcmw -- supervise --parent 1 --grace 5 -- {inner}\nEOF",
        "cat <<'EOF' | sh\nrcmw supervise --parent 1 --grace 5 -- {inner}\nEOF",
        # 몸의 아포스트로피가 뒤의 진짜 명령을 몸 줄에 붙이지 않는다
        "cat <<'EOF' > x.md\nit's\nEOF\nrcmw supervise --parent 1 --grace 5 -- {inner}",
        # 끝 낱말을 감싸지 않은 몸의 역슬래시 — 셸이 줄을 이어 끝 낱말 줄을 만들 수 있다
        "cat <<EOF > x.md\nEO\\\nF\nrcmw supervise --parent 1 --grace 5 -- {inner}\nEOF",
    ],
)
def test_rw24_p3r4_1_an_inner_production_command_is_refused_again(shape):
    # HIGH(퇴행) — 3라운드 전에는 막혔다
    want = denied(WORKER_PROD)
    reason = denied(shape.format(inner=WORKER_PROD))
    assert want in reason, reason


def test_rw24_p3r4_1_a_body_apostrophe_does_not_hide_rcm_worker():
    # 같은 붙음이 rcm worker 도 숨겼다 — 몸 줄 `it's` 가 따옴표를 열어 뒤 줄까지 한 조각이었다
    want = denied(WORKER_PROD)
    assert denied(f"cat <<'EOF' > x.md\nit's\nEOF\n{WORKER_PROD}") == want


def test_rw24_p3r4_1_here_document_body_lines_are_judged_too():
    # P3 5라운드: 그물 밖이어도 몸 줄을 건너뛰지 않는다. 몸은 그 몸만의 글로 나누고(`it's` 가
    # 끝 낱말 뒤로 새지 않는다) 끝 낱말 줄도 조각이다
    from test_guard_production import PROD, WORKTREE, guard

    command = f"rcmw supervise --parent 1 --grace 5 -- {WORKER_PROD}"
    verdict = guard._segments_verdict(command, WORKTREE, PROD, False, {})
    assert verdict is not None and verdict.decision == "deny", verdict
    assert guard._split_segments("cat <<'EOF' > x\nit's\nEOF\nls") == [
        "cat <<'EOF' > x",
        "it's",
        "EOF",
        "ls",
    ]


# ── P3 4라운드: 감싸는 명령 뒤의 명령 자리는 첫 낱말 하나다 ──────────────────────────


@pytest.mark.parametrize(
    "shape",
    [
        "sudo -u me rcmw --version; true",
        "sudo -u me rcmw supervise --parent 1 --grace 5 -- " + WORKER_PROD,
        "timeout 5 rcmw --version; true",
        "nice -n 5 rcmw --version | cat",
        "env -u X FOO=1 rcmw --version | cat",
        "env -S 'rcmw --version' | cat",
        "time -p r?mw --version | cat",
        "sudo -- rcmw --version | cat",
        "uv run rcmw --version | cat",
        "bash -lc 'rcmw --version' | cat",
        "watch -n 1 'rcmw --version' | cat",
        "ssh -p 22 build-02 rcmw --version | cat",
        "if true; then rcmw --version; fi",
        # 앞의 이름 붙인 fd 를 지난 머리, rcmw 를 고르는 `cargo run`
        "{fd}<x rcmw --version | cat",
        "cargo run -p rcmw -- --version | cat",
        "time cargo run --bin rcmw -- --version | cat",
    ],
)
def test_rw24_p3r4_2_the_command_a_wrapper_runs_is_still_under_the_net(shape):
    # 감싸기의 옵션 · 옵션 값을 지난 첫 낱말은 여전히 명령 자리다
    cannot_judge(shape)


# ── P3 4라운드: git · gh 예외는 글만 남기는 하위 명령의 글 인자뿐이다 ─────────────────

HANDOFF_RUN = "rcmw run --handoff-fd 3 3<h.json"


@pytest.mark.parametrize(
    "shape",
    [
        "git -c alias.x='!{h}' x",
        "git config alias.x '!{h}'",
        "gh alias set x '!{h}'",
        "git rebase -x '{h}' HEAD~1",
        "git bisect run {h}",
        "git submodule foreach '{h}'",
        "git filter-branch --tree-filter '{h}' HEAD",
        "git -c core.sshCommand='{h}' fetch",
        "git -c core.pager='{h}' log",
        "git -c alias.x='!{h}' commit -m 'x'",
        "GIT_EDITOR='{h}' git commit",
        "git commit -m x && git -c core.pager='{h}' log",
    ],
)
def test_rw24_p3r4_3_text_that_git_or_gh_runs_is_under_the_net(shape):
    # MED/LOW — git · gh 의 모든 글을 커밋 메시지로 보았다. 별칭 · `-x` · `bisect run` ·
    # `core.pager` 는 git 이 실행한다
    cannot_judge(shape.format(h=HANDOFF_RUN))


@pytest.mark.parametrize(
    "command",
    [
        'git commit -m "fix(guard): ' + HANDOFF_RUN + ' 을 읽는다"',
        "git commit --message='" + HANDOFF_RUN + "'",
        "git commit -m'rcmw run --handoff-fd 3'",
        'git -C /tmp/x commit -q -m "rcmw run --handoff-fd 3"',
        'git tag -a v1 -m "rcmw run --handoff-fd 3"',
        'git notes add -m "rcmw run --handoff-fd 3"',
        'gh pr create --base dev --title "rcmw --handoff-fd" --body "' + HANDOFF_RUN + '"',
        "gh issue comment 1 -b 'rcmw run --handoff-fd 3'",
        "gh release create v1 --notes 'rcmw run --handoff-fd 3'",
        "gh pr edit 315 --body '" + HANDOFF_RUN + "'",
    ],
)
def test_rw24_p3r4_3_text_left_by_commit_tag_notes_and_gh_passes(command):
    assert bash(command) is None, command


# ── P3 4라운드: 따옴표 안의 `~` · heredoc 을 품은 커밋 메시지 ─────────────────────────


def test_rw24_p3r4_4a_a_quoted_tilde_is_not_the_home_folder(tmp_path, monkeypatch):
    # LOW — bash 는 `3<'~/h.json'` 을 cwd 의 `./~/h.json` 으로 읽는다. 훅은 홈으로 펼쳤다
    handoff(tmp_path, tmp_path / "w", "h.json")
    monkeypatch.setenv("HOME", str(tmp_path))
    assert bash("rcmw run --handoff-fd 3 3<~/h.json") is None
    for shape in (
        "rcmw run --handoff-fd 3 3<'~/h.json'",
        'rcmw run --handoff-fd 3 3<"~/h.json"',
        "rcmw run --handoff-fd 3 3<'~'/h.json",
    ):
        cannot_judge(shape)


def test_rw24_p3r4_4b_a_commit_message_from_a_quoted_here_document_passes():
    # LOW — `$(cat <<'EOF' … EOF)` 몸의 아포스트로피를 따옴표로 읽어 글을 나누지 못했다
    for body in ("fix(rust): rcmw don't stop", "fix(rust): " + HANDOFF_RUN + ", don't"):
        command = "git commit -m \"$(cat <<'EOF'\n" + body + '\n\nbody\nEOF\n)"'
        assert bash(command) is None, command


def test_rw24_p3r4_4b_a_here_document_that_ends_early_runs_the_rest():
    # 몸 안에 끝 낱말 줄이 먼저 오면 그 뒤 줄은 `$(…)` 안의 명령이다
    command = "git commit -m \"$(cat <<'EOF'\nx\nEOF\n" + HANDOFF_RUN + '\nEOF\n)"'
    cannot_judge(command)


@pytest.mark.parametrize(
    "shape",
    [
        "rcmw run --handoff-fd 3 3<{good} -- worker --config =rcm",
        "rcmw run --handoff-fd 3 3<{good} -- worker --config a~b",
    ],
)
def test_rw24_p3r4_4c_a_word_the_shell_may_expand_is_not_plain(docs, shape):
    # 4c — `=명령`(zsh) · 가운데의 `~` 는 셸이 펼칠 수 있다
    _, good, _ = docs
    cannot_judge(shape.format(good=good))


# ── P3 5라운드: 그물은 「낱말이 어디든 있으면」 이다 ──────────────────────────────────────
#
# 3~5라운드 HIGH 는 모두 그물이 rcmw 의 명령 자리를 셸 문법으로 찾는 데서 나왔다(메인 세션 결정
# 2026-11-30). 그래서 명령 자리를 찾지 않는다: 운영 설치가 있을 때 글 어디에든(따옴표 · 인자 ·
# here-document 몸 포함) basename 이 rcmw 인 낱말 · rcmw 에 맞을 수 있는 글롭 · `--handoff-fd` ·
# 가린 `--h…` 가 있으면 그물이다. 그물 밖은 `_only_text`, git · gh 의 메시지 값, 조각 하나짜리
# 평범한 `cargo build|test|check|clippy|doc|fmt` 셋뿐이다.

SUPERVISE_PROD = "rcmw supervise --parent 1 --grace 5 -- " + WORKER_PROD


@pytest.mark.parametrize(
    "shape",
    [
        "if true; then X=1 {s}; fi",
        "for a in b; do X=1 {s}; done",
        "if false; then :; else X=1 {s}; fi",
        "if false; then :; elif X=1 {s}; then :; fi",
        "while X=1 {s}; do break; done",
        "until X=1 {s}; do :; done",
        "! X=1 {s}",
        "eval X=1 {s}",
    ],
)
def test_rw24_p3r5_1_a_keyword_and_an_assignment_do_not_hide_rcmw(shape):
    # HIGH — 키워드 뒤의 할당을 명령 자리로 읽어 그 뒤의 rcmw 를 놓쳤다
    cannot_judge(shape.format(s=SUPERVISE_PROD))


@pytest.mark.parametrize(
    "shape",
    [
        "echo hi # <<EOF\n{s}\nEOF",
        "echo hi # <<'{s}'\n{s}",
        "echo $[1<<2]\n{s}",
        "echo $((1<<2))\n{s}",
    ],
)
def test_rw24_p3r5_2_a_here_document_the_shell_does_not_open_hides_no_rcmw(shape):
    # HIGH — 주석 · 수식 안의 `<<` 를 here-document 로 읽어 다음 줄을 글로 건너뛰었다. `$((`
    # 는 setup 그물이 먼저 막을 수 있어(`_setup_net`) 까닭 글은 보지 않는다
    reason = denied(shape.format(s=SUPERVISE_PROD))
    assert "cannot" in reason, reason
    from test_guard_production import guard

    assert guard._rcmw_net(shape.format(s=SUPERVISE_PROD))


def test_rw24_p3r5_2_a_closing_word_line_is_still_a_command():
    # 주석 안의 `<<'…'` 의 끝 낱말 줄이 진짜 명령이다 — 끝 낱말 줄도 조각으로 판정한다
    want = denied(WORKER_PROD)
    assert want in denied(f"echo hi # <<'{WORKER_PROD}'\n{WORKER_PROD}")


@pytest.mark.parametrize(
    "inner",
    [WORKER_PROD, SUPERVISE_PROD],
)
def test_rw24_p3r5_3_a_quote_across_the_lines_of_a_run_body_is_split_with_the_body(inner):
    # MED — 셸이 실행하는 몸을 줄마다 나누어 여러 줄 따옴표 뒤의 명령을 놓쳤다. 몸은 그 몸만의
    # 글로 나눈다
    want = denied(WORKER_PROD)
    reason = denied(f"bash <<'EOF'\necho 'x\n'; {inner}\nEOF")
    assert want in reason, reason


def test_rw24_p3r5_3_the_split_reads_a_body_as_one_text():
    from test_guard_production import guard

    assert guard._split_segments("bash <<'EOF'\necho 'x\n'; ls\nEOF\npwd") == [
        "bash <<'EOF'",
        "echo 'x\n'",
        " ls",
        "EOF",
        "pwd",
    ]


@pytest.mark.parametrize(
    "shape",
    [
        "sudo -Eu me {s}",
        "sudo -nu root {s}",
        "ssh -vp 22 host {s}",
        "su me -c '{s}'",
        "su - me -c '{s}'",
    ],
)
def test_rw24_p3r5_4_an_option_cluster_of_a_wrapper_does_not_hide_rcmw(shape):
    # HIGH — 옵션 묶음(`-Eu`) · `su -c` 를 표로 읽지 못해 rcmw 를 놓쳤다
    cannot_judge(shape.format(s=SUPERVISE_PROD))


@pytest.mark.parametrize(
    "command",
    [
        # 대가: 명령 자리가 아니어도 rcmw 낱말이 있으면 그물이다(P3 4라운드에는 지나갔다)
        "sudo cp rust/target/release/rcmw /usr/local/bin",
        "command -v rcmw",
        "time cargo build -p rcmw",
        "timeout 900 cargo test -p rcmw",
        "env RUSTFLAGS=x cargo clippy -p rcmw",
        "nice -n 5 cargo test -p rcmw --locked",
        "nohup cargo build -p rcmw > build.log 2>&1",
        "cargo build --release --locked --bin rcmw && cargo test --locked",
        "cargo build --release --locked -p rcmw && ls -la rust/target/release/rcmw",
        "time pytest -k rcmw",
        "timeout -k 5 600 ./.venv/bin/python -m pytest -k rcmw -q",
        # rcmw 에 맞을 수 있는 글롭
        "time ls *",
        "for f in a b; do ls *; done",
        # 낱말 `--handoff-fd`
        "git grep -e '--handoff-fd'",
        "rg -- --handoff-fd",
    ],
)
def test_rw24_p3r5_5_an_rcmw_word_anywhere_puts_the_text_under_the_net(command):
    cannot_judge(command)


@pytest.mark.parametrize(
    "command",
    [
        # here-document 몸의 줄도 판정한다 — 글로 읽는 몸이어도 건너뛰지 않는다
        "cat <<'EOF' > notes.md\nrcmw run --handoff-fd 3 3<h.json\nEOF",
        "cat <<'EOF' > notes.md\n" + SUPERVISE_PROD + "\nEOF",
        "git commit -F - <<'EOF'\n" + HANDOFF_RUN + "\nEOF",
    ],
)
def test_rw24_p3r5_5_a_here_document_body_line_is_judged(command):
    # 대가(P3 4라운드에는 지나갔다): 문서 · 메시지는 Write 도구나 `-F <파일>` 로 쓴다
    denied(command)


@pytest.mark.parametrize(
    "command",
    [
        "cargo build -p rcmw",
        "cargo test -p rcmw",
        "cargo check --bin=rcmw",
        "cargo clippy -p rcmw -- -D warnings",
        "cargo doc -p rcmw --no-deps",
        "cargo fmt -p rcmw -- --check",
        'git commit -m "feat(rust): rcmw 를 고친다"',
        "git commit -F - <<'EOF'\nfeat(rust): rcmw 를 고친다\nEOF",
        "gh pr create --base dev --title 'rcmw' --body-file - <<'EOF'\nrcmw 를 고친다\nEOF",
        "grep -rn 'rcmw' tools",
        "ls rust/rcmw/src/*.rs",
        # `ls` 는 글만 내는 명령이다(`_only_text`) — 명령 글 전체가 글만 다룬다
        "ls -la rust/target/release/rcmw",
        "rcmw --version",
        "rcmw supervise --parent 1 --grace 5 -- sleep 1",
        "cargo run -p rcmw -- supervise --parent 1 --grace 5 -- sleep 1",
    ],
)
def test_rw24_p3r5_6_the_three_ways_out_of_the_net_pass(command):
    assert bash(command) is None, command


@pytest.mark.parametrize(
    "command",
    [
        # 조각 하나짜리 평범한 cargo 만 그물 밖이다
        "cargo build -p rcmw > build.log",
        "cargo build -p rcmw; true",
        "cargo build -p rcmw | tail",
        "cargo test -p rcmw $X",
        "cargo test -p rcmw -- 'r*'",
        "cargo +stable build -p rcmw",
        "cargo install --path rust/rcmw",
        "cargo test -p rcmw -- --handoff-fd 3",
        # 메시지 값 밖의 낱말은 센다
        'git commit -m "x" -- rust/target/release/rcmw',
        'git commit -m "$(rcmw --version)"',
        # 메시지 here-document 는 정확히 그 꼴만 — 주석 · 수식 · 둘째 명령이 있으면 몸을 센다
        "git commit -F - # <<'EOF'\nsudo -u me rcmw --version\nEOF",
        "git commit -F - $[1<<2] <<'EOF'\nsudo -u me rcmw --version\nEOF",
        "git commit -F - <<'EOF' && true\nsudo -u me rcmw --version\nEOF",
        "git commit -F - <<'EOF'\nx\nEOF\nsudo -u me rcmw --version\nEOF",
        "git commit -F - <<EOF\nsudo -u me rcmw --version\nEOF",
    ],
)
def test_rw24_p3r5_6_each_way_out_is_exactly_its_shape(command):
    cannot_judge(command)


def test_rw24_p3r5_rcmw_in_capitals_anywhere_on_a_case_folding_disk(monkeypatch):
    from test_guard_production import guard

    monkeypatch.setattr(guard, "FOLD_CASE", True)
    cannot_judge("sudo -Eu me RCMW --version")
    monkeypatch.setattr(guard, "FOLD_CASE", False)
    assert bash("sudo -Eu me RCMW --version") is None


# ── P3 6라운드: 감싸 숨긴 이름 · 괄호 글롭 · cargo 예외의 꼴 ─────────────────────────────
#
# 이름이나 `--handoff-fd` 를 따옴표 · 이스케이프 · 치환 · 글롭 · 변수로 일부러 숨긴 글은 이 훅이
# 다 알아본다고 약속하지 않는다(실수 막기다). 다만 아래 꼴은 값싸게 막는다.


@pytest.mark.parametrize(
    "name",
    [
        "$'rcmw'",
        '$"rcmw"',
        "$'\\x72cmw'",
        "$'\\162cmw'",
        "$'\\u0072cmw'",
        "$'\\U00000072cmw'",
        "rc$'m'w",
        "r$(:)cmw",
        "r`:`cmw",
        "r${X}mw",
        "rc$X",
        "\"r\"$'\\x63'mw",
    ],
)
def test_rw24_p3r6_1_a_name_wrapped_in_quotes_escapes_or_substitutions_is_rcmw(name):
    # HIGH — `_letters` 는 따옴표 · 역슬래시만 벗겨 `$'rcmw'` 가 `$rcmw` 가 되었다. `$'…'` 를 풀고
    # 낱말에 붙은 치환은 무엇이든 될 수 있는 조각으로 본다
    from test_guard_production import guard

    command = f"{name} {SUPERVISE_PROD[len('rcmw ') :]}"
    assert guard._rcmw_net(command), command
    denied(command)


@pytest.mark.parametrize(
    "hidden",
    ["$'\\x2d\\x2dhandoff-fd'", "$'--handoff-fd'", '$"--handoff-fd"', "--handoff-f$'\\144'"],
)
def test_rw24_p3r6_1_a_handoff_word_from_an_escape_is_handoff(docs, hidden):
    from test_guard_production import guard

    prod, _, _ = docs
    command = f"./w run {hidden} 3 3<{prod}"
    assert guard._rcmw_net(command), command
    cannot_judge(command)


@pytest.mark.parametrize(
    "command",
    [
        # 낱말 전체가 치환 · 변수면 이름을 만들 글자가 없다 — 그물이 아니다(그 안의 글은 센다)
        'cd "$(git rev-parse --show-toplevel)" && make',
        'cp "$HOME/a" "${TMPDIR}/b"',
        "X=$(date) make",
    ],
)
def test_rw24_p3r6_1_a_word_that_is_only_a_substitution_is_not_a_name(command):
    from test_guard_production import guard

    assert not guard._rcmw_net(command), command


@pytest.mark.parametrize(
    "name",
    ["rc[^x]w", "rc[!x]w", "rc[a,m]w", "rc[[:alpha:]]w", "rc[=m=]w", "r[a-c]mw", "[r]cmw"],
)
def test_rw24_p3r6_2_a_bracket_glob_is_one_letter_and_is_not_cut(name):
    # HIGH — bash 는 `rc[^x]w` 를 rcmw 로 펼친다. fnmatch 는 `^` 부정을 모르고, 그물은 괄호 안의
    # `! , : =` 에서 낱말을 잘랐다. 괄호 식 하나를 `?` 로 본 글롭이 rcmw 에 맞으면 그물이다
    from test_guard_production import guard

    command = f"{name} {SUPERVISE_PROD[len('rcmw ') :]}"
    assert guard._rcmw_net(command), command
    cannot_judge(command)


@pytest.mark.parametrize(
    "command",
    [
        "cargo test --config 'target.x.runner=\"" + SUPERVISE_PROD + "\"' -p rcmw",
        "cargo build --config build.rustc-wrapper=rcmw",
        "cargo doc --config doc.browser=rcmw -p rcmw",
        "cargo test -Z unstable-options -p rcmw",
        "cargo build --manifest-path rust/rcmw/Cargo.toml --bin rcmw",
        "cargo build --target-dir /tmp/x -p rcmw",
        "cargo test -p rcmw --features x",
        "cargo test -p rcmw name",
        "cargo test -p --config -p rcmw",
        # `--` 뒤 꼬리(시험 이름 거르기)의 낱말은 그대로 센다
        "cargo test -p x -- rcmw",
    ],
)
def test_rw24_p3r6_3_the_cargo_way_out_takes_only_the_listed_options(command):
    # MED — 예외가 `--config '…runner="rcmw …"'` · `build.rustc-wrapper` · `doc.browser` 를 받았다
    cannot_judge(command)


@pytest.mark.parametrize(
    "command",
    [
        "cargo test -p rcmw --release --locked -- handoff_parse",
        "cargo build --release --locked --bin rcmw",
        "cargo build --release --frozen --offline --bin=rcmw",
        "cargo test --package rcmw --test handoff -q",
        "cargo test --package=rcmw --test=handoff -v",
        "cargo test --workspace --all-targets --no-run",
        "cargo build --lib -p rcmw",
        "cargo test --tests -p rcmw",
        "cargo doc -p rcmw --no-deps",
    ],
)
def test_rw24_p3r6_3_a_cargo_with_the_listed_options_passes(command):
    assert bash(command) is None, command


@pytest.mark.parametrize(
    "command",
    [
        # `=` — 할당 · 옵션 값
        "X=rcmw " + SUPERVISE_PROD[len("rcmw ") :],
        # `!` — git 별칭이 셸로 실행하는 글
        "git -c alias.x='!" + SUPERVISE_PROD + "' x",
        # `:` — 경로 목록 · 원격 자리
        "rsync -a build/w host:rcmw",
        # `{` · `,` · `}` — 중괄호 펼치기
        "{rcmw,x} " + SUPERVISE_PROD[len("rcmw ") :],
        "{x,rcmw} " + SUPERVISE_PROD[len("rcmw ") :],
    ],
)
def test_rw24_p3r6_4_each_cutting_letter_finds_rcmw_without_a_handoff_word(command):
    # MED — `_NET_BREAKS` 의 `= ! , : { }` 가 하나라도 빠지면 이 글이 그대로 지나간다
    from test_guard_production import guard

    assert "--handoff-fd" not in command
    assert guard._rcmw_net(command), command
    cannot_judge(command)


@pytest.mark.parametrize(
    "command",
    [
        "rc[!x]w supervise --parent 1 --grace 5 -- sleep 1",
        "$'\\x72cmw' --version",
        "r`:`cmw --version",
        "./w run --handoff-f$X 3 3</tmp/h.json",
    ],
)
def test_rw24_p3r6_5_a_crash_on_a_hidden_name_is_a_deny(command, monkeypatch, capsys):
    # LOW — 훅이 터졌을 때(`_about_rcm`)도 그물과 같은 판정으로 본다
    from test_guard_production import guard

    def boom(*_a, **_kw):
        raise RuntimeError("boom")

    monkeypatch.setattr(guard, "_redirections", boom)
    assert "boom" in hook_denied(command, monkeypatch, capsys), command


def test_rw24_p3r6_6_a_plain_cargo_build_of_rcmw_is_outside_the_net():
    # 변이 m5u-guard-rcmw-net-trusts-cargo 가 빨개지는 좁은 시험
    from test_guard_production import guard

    assert not guard._rcmw_net("cargo build -p rcmw")
    assert bash("cargo build -p rcmw") is None


def test_rw24_p3r6_6_a_commit_message_here_document_body_is_outside_the_net():
    # 변이 m5u-guard-rcmw-net-message-body 가 빨개지는 좁은 시험
    from test_guard_production import guard

    command = "git commit -F - <<'EOF'\nfeat(rust): rcmw 를 고친다\nEOF"
    assert not guard._rcmw_net(command)
    assert bash(command) is None


# ── P6 6: `_NET_BREAKS` 의 셸 글자마다 좁은 시험 ─────────────────────────────────
#
# 따옴표 글 안에서 이름 바로 앞에 셸 글자가 붙은 꼴이다. `--handoff-fd` 가 없으니 그물에 드는
# 길은 그 글자에서 낱말을 자르는 것 하나다. 글자 하나를 `_NET_BREAKS` 에서 빼는 변이
# `m5u-guard-rcmw-net-keeps-<글자>` 가 이 시험을 빨갛게 한다.


@pytest.mark.parametrize(
    "command",
    [
        "bash -c 'true;" + SUPERVISE_PROD + "'",
        "bash -c 'true&" + SUPERVISE_PROD + "'",
        "bash -c 'true|" + SUPERVISE_PROD + "'",
        "bash -c '(" + SUPERVISE_PROD + ")'",
        "bash -c 'case x in x)" + SUPERVISE_PROD + ";; esac'",
        "bash -c 'true<" + SUPERVISE_PROD + "'",
        "bash -c 'true>" + SUPERVISE_PROD + "'",
        "bash -c 'echo `" + SUPERVISE_PROD + "`'",
    ],
    ids=["semicolon", "amp", "pipe", "lparen", "rparen", "lt", "gt", "backtick"],
)
def test_rw24_p6_6_each_shell_letter_cuts_a_quoted_rcmw_name(command):
    from test_guard_production import guard

    assert "--handoff-fd" not in command
    assert guard._rcmw_net(command), command
    cannot_judge(command)


# ── P6 7: `_shown` · `_bracket_end` · `_net_handoff` 갈래마다 좁은 시험 ─────────────────
#
# 갈래 하나를 끄는 변이(`$"` · `$'` 를 풀지 않음, 괄호 식 안의 `[.` 클래스를 모름, `--h…` 를
# `_shown` 글에서 찾지 않음)가 자기 id 의 경우를 빨갛게 한다. 가드 코드는 바꾸지 않는다.


@pytest.mark.parametrize(
    "command",
    [
        'r$"c"mw ' + SUPERVISE_PROD[len("rcmw ") :],
        "r$'c'mw " + SUPERVISE_PROD[len("rcmw ") :],
        "rc[[.m.]]w " + SUPERVISE_PROD[len("rcmw ") :],
        "./w run $'\\x2d\\x2dhandoff-fd' 3 3</tmp/h.json",
    ],
    ids=["dollar-double", "dollar-single", "bracket-class", "handoff-shown"],
)
def test_rw24_p6_7_each_shown_and_bracket_branch_has_its_own_case(command):
    from test_guard_production import guard

    assert guard._rcmw_net(command), command
    denied(command)
