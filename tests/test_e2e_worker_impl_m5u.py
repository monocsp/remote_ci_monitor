"""기존 e2e 를 Rust 워커로 다시 돈다(M5u PR4 · RW26 · RW34 · §4.1 · §7.3).

선택기는 `tests/conftest.py` 다. `RCM_TEST_WORKER_IMPL=rust` 면 conftest 가 세션 시작에
`RCM_WORKER_IMPLEMENTATION=rust` 와 `RCM_WORKER_RUST_BINARY=<릴리스 프로필 빌드>` 를 `os.environ` 에
넣고(`clean_env` 가 복사해 `rcm worker` 가 `rcmw` 를 exec 한다 — 형태 A, §4.4),
`rust_pending.txt`(PR6 부터 빈 파일)와 `RUST_REPLACED`(python 전용 일곱 — 대신하는 Rust 시험은
`tests/test_e2e_rust_follow_m5u.py`)의 시험을 빼고(deselect), `RUST_KNOB_TESTS` 의 시험만
`test-knobs` 빌드로 바꿔 끼고, 요약에 「worker implementation rust: passed N · pending M · replaced
R」 을 찍는다. 바이너리가 없거나 돌 수 없으면 skip 이 아니라 세션 오류다.

rcm-ci 의 전체 pytest 는 python 판이다. 이 파일의 `slow` 시험이 워커 e2e 를 시험 노드마다 자식
pytest(`RCM_TEST_WORKER_IMPL=rust`) 하나로 다시 돌린다 — 노드마다 따로 두어 xdist 가 그 시간을 여러
칸에 나눈다(파일 하나를 한 칸에 두면 grace 파일이 그 칸을 4분 넘게 잡았다). 시험 함수 본문은 고치지
않는다 — 도우미만(`WorkerProc.start` · `kill` · `M5nWorker.kill` 의 실행 파일 확인, `panicked at`
0건, `WRAPPER` 한 줄).

자식 pytest 의 서버 · 워커는 `SessionProc` 라 `RCM_TEST_SESSION_PIDS` 기록을 그대로 물려받는다.

아래쪽은 두 구현을 한 data_dir · 한 토큰 위에서 섞는 e2e 다(RW1 · RW2 · RW3 · RW7 · RW12 · RW15 ·
RW23 · RW25). 워커마다 env 로 구현을 고르므로 선택기와 상관없이 돈다.
"""

from __future__ import annotations

import ast
import json
import os
import re
import signal
import socket
import subprocess
import sys
import tempfile
import threading
import time
import urllib.request
from pathlib import Path
from typing import Any

import pytest

import conftest
import rust_tool
import test_e2e_worker
import worker_golden as wg
from remote_ci_monitor import worker_launch
from request_recorder import RequestRecorder
from tcp_relay import TcpRelay
from test_e2e_worker import (
    PID_LINE,
    RCM,
    SESSION_PIDS_ENV,
    TERMINAL,
    WORKER_BINARY_ENV,
    WORKER_IMPL_ENV,
    _recorded_pgid,
    check_real_worker,
    is_dead,
    kill_group,
    pgrep_workers,
    wait_until,
)
from test_e2e_worker_grace_m5tb import Grace, GWorker
from test_e2e_worker_outbox_m5tb import GATED, GATED_TOML, queued_finish, server_log

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

ROOT = Path(__file__).resolve().parents[1]
#: Rust 판으로 다시 도는 워커 e2e(RW26 (a)의 다섯 파일)
E2E_FILES = (
    "tests/test_e2e_worker.py",
    "tests/test_e2e_worker_grace_m5tb.py",
    "tests/test_e2e_worker_outbox_m5tb.py",
    "tests/test_e2e_m5n.py",
    "tests/test_e2e_worker_m5q.py",
)
#: 자식 pytest 하나(시험 하나)의 시한(초) — G 만료를 기다리는 grace 시험도 이 안에 끝난다
CHILD_TIMEOUT_SECONDS = 900
KNOB_ENV = "RCM_TEST_LOG_BATCH_BYTES"
#: 선택기의 요약 줄(`tests/conftest.py` 의 `pytest_terminal_summary_impl`)
SUMMARY_RE = re.compile(
    r"worker implementation rust: passed (\d+) · pending (\d+) · replaced (\d+)"
)


def _test_names(path: str) -> list[str]:
    """파일 맨 위의 `def test_…` 이름들(소스를 읽어서 — 수집하지 않는다)."""
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    return [
        n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
    ]


def _all_nodes() -> list[str]:
    return [f"{path}::{name}" for path in E2E_FILES for name in _test_names(path)]


def _matrix_nodes() -> list[str]:
    """Rust 판으로 도는 노드 — `rust_pending.txt` 와 `RUST_REPLACED` 를 뺀 나머지 전부."""
    pending = conftest.rust_pending()
    return [n for n in _all_nodes() if n not in pending and n not in conftest.RUST_REPLACED]


#: 아래 골든 대조 시험(RW10)의 노드 — 시나리오마다 하나. `rust_pending.txt` 가 시나리오 하나를 뺄 수
#: 있게 매개변수까지 쓴다
GOLDEN_TEST = "test_rw10_the_rust_worker_matches_the_golden"
GOLDEN_NODE = "tests/test_e2e_worker_impl_m5u.py::" + GOLDEN_TEST + "[{}]"


def _golden_nodes() -> list[str]:
    return [GOLDEN_NODE.format(s) for s in wg.SCENARIOS]


def _golden_scenarios() -> list[str]:
    """Rust 가 대조하는 골든 시나리오 — `rust_pending.txt` 가 뺀 것(PR5 몫)을 뺀 나머지 전부."""
    pending = conftest.rust_pending()
    return [s for s in wg.SCENARIOS if GOLDEN_NODE.format(s) not in pending]


def test_rw26_the_pending_list_names_real_e2e_tests_with_a_reason():
    """RW26 — `rust_pending.txt` 의 노드는 다섯 파일의 실제 시험이고 까닭이 있다. 이름이 틀리면
    그 시험이 Rust 판에서 조용히 빠진 채 남는다."""
    pending = conftest.rust_pending()
    real = set(_all_nodes()) | set(_golden_nodes())
    assert sorted(set(pending) - real) == []
    assert [n for n, why in pending.items() if not why] == []
    assert sorted(conftest.RUST_KNOB_TESTS - real) == []
    assert conftest.RUST_KNOB_TESTS.isdisjoint(pending)


#: `rust_pending.txt` 의 까닭이 될 수 있는 꼬리표 — 명세 §5 의 PR5 행(git_ref · 산출물 · 호스트
#: 사실과 능력 보고 · 드레인)과 PR6 행(`RUST_REPLACED` 로 옮길 것). 자유 글은 받지 않는다 — 아무
#: 시험이나 「나중에」 로 빼 둘 수 없게
PENDING_TAGS = frozenset(
    {"PR5:git_ref", "PR5:artifacts", "PR5:host", "PR5:drain", "PR6:rust_replaced"}
)


def test_rw26_a_pending_reason_is_one_of_the_pr5_pr6_tags():
    """RW26 — `rust_pending.txt` 의 까닭은 정해진 꼬리표 하나뿐이다(PR5 · PR6 이 지울 일). 다른
    글이면 빨갛다."""
    pending = conftest.rust_pending()
    assert {n: why for n, why in pending.items() if why not in PENDING_TAGS} == {}


def test_rw26_pr6_the_pending_list_is_empty():
    """RW26 (PR6) — `rust_pending.txt` 는 비어 있다. 기존 워커 e2e 는 모두 Rust 판으로 돌거나
    (매트릭스) `RUST_REPLACED` 의 Rust 시험이 대신한다. 새 줄이 생기면 빨갛다 — 「나중에」 로 빼 둘
    자리가 없다."""
    assert conftest.rust_pending() == {}
    covered = set(_matrix_nodes()) | set(conftest.RUST_REPLACED)
    assert sorted(set(_all_nodes()) - covered) == []


#: python 판에서만 도는 일곱 — m5q 여섯과 RL12 (b)(F53)
PYTHON_ONLY = (
    *(f"tests/test_e2e_worker_m5q.py::{n}" for n in _test_names("tests/test_e2e_worker_m5q.py")),
    "tests/test_e2e_worker_outbox_m5tb.py::"
    "test_rl12_b_a_report_left_by_the_drain_exec_is_sent_before_the_new_image_registers",
)


def test_rw26_e_the_replaced_tests_are_real_and_each_has_a_rust_twin():
    """RW26 (e) — `RUST_REPLACED` 는 설치본 따라가기를 쓰는 일곱을 빠짐없이 키로 갖고, 값은
    `tests/test_e2e_rust_follow_m5u.py` 의 실제 시험이며 서로 다르다. 이름이 틀리면 python 전용
    시험이 Rust 판에서 빠진 채 아무것도 대신하지 않는다."""
    assert sorted(conftest.RUST_REPLACED) == sorted(PYTHON_ONLY)
    assert conftest.rust_replaced_problems() == []
    values = list(conftest.RUST_REPLACED.values())
    assert len(set(values)) == len(values)
    assert all(v.startswith("tests/test_e2e_rust_follow_m5u.py::") for v in values)
    assert conftest.RUST_KNOB_TESTS.isdisjoint(conftest.RUST_REPLACED)
    # 틀린 이름은 문제로 나온다(잠금이 공허하지 않다)
    wrong = {PYTHON_ONLY[0]: "tests/test_e2e_rust_follow_m5u.py::test_no_such_test"}
    assert conftest.rust_replaced_problems(wrong) == [
        "tests/test_e2e_rust_follow_m5u.py::test_no_such_test"
    ]


def test_rw26_e_a_twin_that_is_skipped_or_xfailed_does_not_replace_anything(tmp_path):
    """RW26 (e) — 대신하는 Rust 시험이 skip · xfail 이면 이름은 맞아도 아무것도 대신하지 않는다.
    함수의 표식(`skip` · `skipif` · `xfail`), 본문 맨 위의 `pytest.skip` · `pytest.xfail` 부르기,
    모듈 `pytestmark` 의 `skip` · `xfail` 은 문제로 나온다. 모듈의 `skipif`(cargo 가 없는 머신 —
    `RCM_REQUIRE_RUST=1` 이면 세션 오류)는 받는다."""
    tests = tmp_path / "tests"
    tests.mkdir()
    head = "import pytest\n\n"
    (tests / "ok.py").write_text(
        head + "pytestmark = pytest.mark.skipif(False, reason='no cargo')\n\n"
        "def test_old():\n    pass\n\n\ndef test_twin():\n    assert True\n"
    )
    bodies = {
        "skip": "@pytest.mark.skip(reason='later')\ndef test_twin():\n    pass\n",
        "skipif": "@pytest.mark.skipif(True, reason='x')\ndef test_twin():\n    pass\n",
        "xfail": "@pytest.mark.xfail\ndef test_twin():\n    pass\n",
        "call_skip": "def test_twin():\n    pytest.skip('later')\n",
        "call_xfail": "def test_twin():\n    pytest.xfail('later')\n",
        "module_xfail": "pytestmark = [pytest.mark.xfail]\n\ndef test_twin():\n    pass\n",
        "module_skip": "pytestmark = pytest.mark.skip\n\ndef test_twin():\n    pass\n",
    }
    for name, body in bodies.items():
        (tests / f"{name}.py").write_text(head + body)
    old = "tests/ok.py::test_old"
    assert conftest.rust_replaced_problems({old: "tests/ok.py::test_twin"}, tmp_path) == []
    for name in bodies:
        twin = f"tests/{name}.py::test_twin"
        got = conftest.rust_replaced_problems({old: twin}, tmp_path)
        assert got == [f"{twin} (skipped or xfailed)"], (name, got)


def test_rw26_the_pending_parser_skips_comments_and_keeps_the_reason():
    text = "# head\n\ntests/a.py::test_x  # PR5 git_ref\ntests/b.py::test_y#PR6\n"
    got = conftest.rust_pending(text)
    assert got == {"tests/a.py::test_x": "PR5 git_ref", "tests/b.py::test_y": "PR6"}


def test_rw26_c_the_real_rust_check_refuses_a_python_worker(request):
    """RW26 (c) — 고른 구현이 Rust 인데 워커 pid 의 실행 파일이 그 바이너리가 아니면 실패다(skip
    이 아니다). 이 pytest 프로세스(파이썬)를 워커로 내밀면 단언이 빨갛다."""
    binary = rust_tool.release_binary(request)
    env = {WORKER_IMPL_ENV: "rust", WORKER_BINARY_ENV: str(binary)}
    with pytest.raises(AssertionError, match="not the Rust binary"):
        check_real_worker(os.getpid(), env, wait=0)
    with pytest.raises(AssertionError, match="without"):
        check_real_worker(os.getpid(), {WORKER_IMPL_ENV: "rust"}, wait=0)
    check_real_worker(os.getpid(), {})  # 고르지 않았으면 보지 않는다


def test_rw26_c_the_lsof_answer_is_read_by_inode_on_every_platform(monkeypatch):
    """RW26 (c) — 아래 시험은 macOS 에서만 `lsof` 갈래를 지난다(Linux 는 `/proc/<pid>/exe`). 그
    갈래를 정해 둔 답으로 어디서나 읽는다: 이름이 없는 경로(`/rcmw`)여도 첫 파일의 장치 ·
    inode 다."""
    answer = "p7\nftxt\nD0x1000010\ni4242\nn/rcmw-gone\nftxt\nD0x1000011\ni5\nn/usr/lib/dyld\n"

    def lsof(cmd, **_kw):
        assert cmd[0] == "lsof", cmd
        return subprocess.CompletedProcess(cmd, 0, answer, "")

    monkeypatch.setattr(sys, "platform", "darwin")
    monkeypatch.setattr(test_e2e_worker.subprocess, "run", lsof)
    assert test_e2e_worker.worker_executable_id(7) == (0x1000010, 4242)


def test_rw26_c_the_real_rust_check_reads_the_inode_not_the_name_lsof_remembers(request):
    """RW26 (c) — macOS `lsof` 의 `txt` 이름은 exec 한 경로가 아니라 그 inode 를 마지막으로 찾은
    링크다. 같은 inode 의 다른 링크를 쓰고 지우면 이름은 없는 경로(`/rcmw`)가 된다. `-n 8` 전체에서
    xdist 워커마다 같은 inode 의 하드 링크를 떠 쓰고 지우는 사이 `[partition]` 이 2.3초 만에 「not
    the Rust binary」 로 빨갰던 길이다. 확인은 이름이 아니라 실행 파일의 inode 로 한다(Python 워커는
    여전히 거절 — 위 시험)."""
    binary = rust_tool.release_binary(request)
    other = binary.with_name("rcmw-other-link")
    other.unlink(missing_ok=True)
    env = {WORKER_IMPL_ENV: "rust", WORKER_BINARY_ENV: str(binary)}
    r, w = os.pipe()
    proc = subprocess.Popen([str(binary), "run", "--handoff-fd", "0"], stdin=r)
    os.close(r)
    stop = threading.Event()

    def churn() -> None:
        # 다른 xdist 워커가 하는 일 — 같은 inode 의 제 링크를 떠서 찾고 지운다
        while not stop.is_set():
            os.link(binary, other)
            os.stat(other)
            other.unlink()
            stop.wait(0.001)

    churner = threading.Thread(target=churn, daemon=True)
    try:
        check_real_worker(proc.pid, env)  # exec 가 끝나 그 바이너리로 돌 때까지
        os.link(binary, other)
        subprocess.run([str(other), "--version"], capture_output=True, check=True, timeout=30)
        other.unlink()
        assert proc.poll() is None
        check_real_worker(proc.pid, env, wait=0)
        # 확인이 바이너리 경로를 찾는 순간 이름이 잠깐 맞게 돌아오므로, 남이 링크를 쓰고 지우는
        # 동안에도 거듭 본다
        churner.start()
        for _ in range(20):
            check_real_worker(proc.pid, env, wait=0)
        assert proc.poll() is None
    finally:
        stop.set()
        if churner.is_alive():
            churner.join(10)
        other.unlink(missing_ok=True)
        os.close(w)
        proc.kill()
        proc.wait(10)


def test_rw26_d_only_the_knob_tests_get_the_test_knobs_build(tmp_path):
    """RW26 (d) — `RUST_KNOB_TESTS` 의 시험만 `test-knobs` 빌드를 받고 나머지는 릴리스 바이너리다.
    다른 시험에는 knob 빌드를 만들지도 않는다."""
    release, knob = tmp_path / "release", tmp_path / "knob"
    made: list[Path] = []

    def build() -> Path:
        made.append(knob)
        return knob

    (node,) = conftest.RUST_KNOB_TESTS
    assert conftest.worker_binary_for(node, release, build) == knob
    assert conftest.worker_binary_for(f"{node}[x]", release, build) == knob
    others = [n for n in _matrix_nodes() if n not in conftest.RUST_KNOB_TESTS]
    made.clear()
    assert {conftest.worker_binary_for(n, release, build) for n in others} == {release}
    assert made == []


def test_rw26_b_the_selector_refuses_a_binary_it_cannot_run(tmp_path):
    """RW26 (b) — 선택기의 판정은 앞단과 같다: 없음 · 실행 비트 없음 · 아키텍처 틀림 · 버전 다름."""
    missing = tmp_path / "none"
    assert "does not exist" in (conftest.rust_binary_problem(missing) or "")
    plain = tmp_path / "plain"
    plain.write_bytes(b"\xcf\xfa\xed\xfe")
    assert "not executable" in (conftest.rust_binary_problem(plain) or "")
    script = tmp_path / "script"
    script.write_text("#!/bin/sh\necho 0.0.0\n")
    script.chmod(0o755)
    assert "unknown platform" in (conftest.rust_binary_problem(script) or "")
    with pytest.raises(pytest.UsageError, match="the Rust worker binary .* does not exist"):
        conftest.rust_worker_binary({conftest.PRODUCT_BINARY_ENV: str(missing)})


def _child_env(binary: Path) -> dict[str, str]:
    env = dict(os.environ)
    env.pop(KNOB_ENV, None)
    env.pop(WORKER_IMPL_ENV, None)
    env["RCM_TEST_WORKER_IMPL"] = "rust"
    env[WORKER_BINARY_ENV] = str(binary)  # 자식이 다시 빌드하지 않게 — 선택기가 같은 판정을 한다
    return env


def _reap_sessions(folder: Path) -> None:
    """`SessionProc` 가 `SESSION_PIDS_ENV` 폴더에 남기고 아직 거두지 않은 자식의 그룹을 죽인다.
    거둔 자식의 파일은 지워져 있으니 남은 것만 죽는다(`scripts/mutcheck.py` `_kill_sessions` 와
    같은 규칙)."""
    if not folder.is_dir():
        return
    for mark in folder.iterdir():
        if not mark.name.isdigit():
            continue
        try:
            os.killpg(int(mark.name), signal.SIGKILL)
        except OSError:
            pass
        mark.unlink(missing_ok=True)


def _run_child(nodes: list[str], binary: Path) -> tuple[int, str]:
    """자식 pytest 하나. 그 시험이 새 세션으로 띄운 서버 · 워커는 자식의 프로세스 그룹 밖이라,
    시험이 teardown 없이 끝나거나 자식이 시한에 죽으면 부모 1 로 남는다(2026-11-29 셋). 그래서
    자식에게 제 `SESSION_PIDS_ENV` 폴더를 주고 자식이 끝난 뒤(시한 포함) 그 폴더에 남은 그룹을
    죽인다. 바깥(mutcheck)이 이미 폴더를 정했으면 그것을 그대로 물려준다 — 그 폴더는 다른 시험의
    자식도 적으니 여기서 쓸지 않고, 바깥이 거둔다."""
    # `-q` 는 pyproject 의 addopts 가 준다 — 하나 더 주면 요약 줄(「N passed」)이 사라진다
    argv = [sys.executable, "-m", "pytest", "-p", "no:randomly", "-p", "no:cacheprovider"]
    argv += ["-p", "no:xdist"]
    env = _child_env(binary)
    with tempfile.TemporaryDirectory(prefix="rcm-child-sessions-") as scratch:
        own = None if env.get(SESSION_PIDS_ENV) else Path(scratch)
        if own is not None:
            env[SESSION_PIDS_ENV] = str(own)
        proc = subprocess.Popen(
            [*argv, *nodes],
            cwd=ROOT,
            env=env,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
        )
        try:
            out, err = proc.communicate(timeout=CHILD_TIMEOUT_SECONDS)
        except BaseException:
            proc.kill()
            # 파이프를 물려받은 자식이 살아 있으면 communicate 가 안 끝난다 — 먼저 죽인다
            if own is not None:
                _reap_sessions(own)
            proc.communicate()
            raise
        finally:
            if own is not None:
                _reap_sessions(own)
    return proc.returncode, out + err


def _summary(output: str) -> tuple[int, int, int] | None:
    found = SUMMARY_RE.findall(output)
    return tuple(int(x) for x in found[-1]) if found else None  # type: ignore[return-value]


@pytest.mark.slow
@pytest.mark.parametrize("node", _matrix_nodes(), ids=lambda n: n.rsplit("::", 1)[1])
def test_rw26_a_the_worker_e2e_passes_with_the_rust_worker(request, node):
    """RW26 (a) · RW34 — 시험 함수 본문 수정 0 으로 Rust 워커에서 통과한다. 선택기가 워커 env 를
    넣고, 워커마다 실행 파일이 그 바이너리인지(`WorkerProc.start` · `kill`), 로그에 `panicked at`
    이 없는지 도우미가 본다. `RUST_KNOB_TESTS` 의 시험은 자식 안의 선택기가 knob 빌드로 돌린다."""
    binary = rust_tool.release_binary(request)
    code, output = _run_child([node], binary)
    assert code == 0 and _summary(output) == (1, 0, 0), f"{node}\n{output[-6000:]}"


@pytest.mark.slow
def test_rw26_a_e_the_selector_deselects_the_replaced_tests(request):
    """RW26 (a) · (e) — 선택기는 `RUST_REPLACED` 의 시험을 skip 이 아니라 deselect 로 빼고 요약에
    「replaced N」 을 적는다. m5q 의 여섯은 모두 대신하는 Rust 시험이 있어 아무 워커도 띄우지 않고
    끝난다(종료 5 · 0 passed · pending 0)."""
    binary = rust_tool.release_binary(request)
    path = "tests/test_e2e_worker_m5q.py"
    replaced = [n for n in conftest.RUST_REPLACED if n.startswith(f"{path}::")]
    assert len(replaced) == 6
    code, output = _run_child([path], binary)
    assert code == 5 and _summary(output) == (0, 0, len(replaced)), output[-4000:]
    assert f"{len(replaced)} deselected" in output and "skipped" not in output, output[-4000:]


#: 자식 pytest 가 돌릴 시험 — `SessionProc` 하나를 띄우고 거두지 않은 채 끝난다(teardown 없이
#: 죽은 시험의 서버 · 워커와 같은 처지)
LEAVES_A_SESSION_CHILD = """
import sys
from pathlib import Path

sys.path.insert(0, {tests!r})
from test_e2e_worker import SessionProc


def test_leaves_a_session_child():
    child = SessionProc(["sleep", "300"])
    Path({pidfile!r}).write_text(str(child.pid))
    assert False, "ends without reaping its session child"
"""


@pytest.mark.slow
def test_rw26_a_a_child_run_reaps_the_session_children_its_tests_left(tmp_path, request):
    """2026-11-29 · P2-2 — 자식 pytest 의 시험이 teardown 없이 끝나거나 자식이 시한에 죽으면 그
    시험이 새 세션으로 띄운 서버 · 워커(`SessionProc`)는 자식의 프로세스 그룹 밖이라 부모 1 로
    남았다. `_run_child` 는 자식에게 제 `SESSION_PIDS_ENV` 폴더를 주고, 자식이 끝난 뒤 그 폴더에
    남은 pid 의 그룹을 죽인다(`scripts/mutcheck.py` `_kill_sessions` 와 같은 규칙)."""
    binary = rust_tool.release_binary(request)
    pidfile = tmp_path / "session-child.pid"
    test = tmp_path / "test_leaves_a_session_child.py"
    test.write_text(LEAVES_A_SESSION_CHILD.format(tests=str(ROOT / "tests"), pidfile=str(pidfile)))
    code, output = _run_child([str(test)], binary)
    assert pidfile.is_file(), output[-3000:]
    pid = int(pidfile.read_text())
    try:
        assert code == 1, output[-3000:]
        wait_until(lambda: is_dead(pid), 10, f"the session child {pid} to be reaped")
    finally:
        try:
            os.killpg(pid, signal.SIGKILL)
        except OSError:
            pass


@pytest.mark.slow
def test_rw26_d_the_knob_build_reads_the_knob_and_the_release_build_does_not(request):
    """RW26 (d) · RW9 (e) — knob 빌드는 `RCM_TEST_LOG_BATCH_BYTES` 를 읽고(그 글자가 바이트에 있다)
    릴리스 바이너리에는 `RCM_TEST_` 가 없다. RL18 이 그 빌드로 도는 것은 위 매트릭스가 본다."""
    rust_tool._mark_slow(request)
    knob = conftest.rust_knob_binary()
    assert KNOB_ENV.encode() in knob.read_bytes()
    release = rust_tool.release_binary(request)
    assert b"RCM_TEST_" not in release.read_bytes()


# ── 두 구현 섞기: 한 data_dir · 한 토큰 위에서 Python 과 Rust 가 번갈아 돈다 ─────────────────

#: 잡 프로세스가 시작할 때의 상태를 한 줄 JSON 으로 찍는다(RW7). 파이썬이 시작하며 바꾸는
#: SIGPIPE 는 보지 않는다 — 두 구현의 같은 프로브를 맞대어 본다
PROBE_PY = """\
import json, os, signal, sys
fds = []
for fd in range(3, 256):
    try:
        os.fstat(fd)
    except OSError:
        continue
    fds.append(fd)
null, out, err = (os.fstat(n) for n in (0, 1, 2))
dev = os.stat("/dev/null")
doc = {
    "env_keys": list(os.environ),
    "leader": os.getpid() == os.getpgid(0) == os.getsid(0),
    "blocked": sorted(int(s) for s in signal.pthread_sigmask(signal.SIG_BLOCK, [])),
    "term_default": signal.getsignal(signal.SIGTERM) == signal.SIG_DFL,
    "int_ignored": signal.getsignal(signal.SIGINT) == signal.SIG_IGN,
    "fds": fds,
    "stdin_null": (null.st_dev, null.st_ino) == (dev.st_dev, dev.st_ino),
    "one_pipe": (out.st_dev, out.st_ino) == (err.st_dev, err.st_ino),
    "cwd_ws": os.path.realpath(os.getcwd()) == os.path.realpath(os.environ["RCM_WORKSPACE"]),
}
print("PROBE " + json.dumps(doc), flush=True)
"""
#: 첫 TERM 을 무시하는 잡 — 워커가 그 그룹을 멈추는 동안(grace) 두 번째 신호가 닿는다(RW23)
STUBBORN = f'{PID_LINE}; trap "" TERM; while :; do sleep 1; done'
CROSS_TOML = """
[[presets]]
name = "probe"
pool = "linux"
argv = ["{python}", "{probe}"]
env_passthrough = ["PATH", "HOME"]
timeout_seconds = 60
[presets.env]
RCM_PROBE = "1"

[[presets]]
name = "stubborn"
pool = "linux"
argv = ["sh", "-c", '{stubborn}']
timeout_seconds = 300
[presets.env]
RCM_MARK_DIR = "{marks}"
"""
#: 구현을 바꿔 가며 같은 data_dir 를 도는 순서 — 두 방향과 두 번 뒤집기(RW25 (d))
FLIPS = ("rust", "python", "rust", "python")
BOTH_WAYS = [("python", "rust"), ("rust", "python")]


def impl_env(env: dict[str, str], impl: str, binary: Path) -> dict[str, str]:
    """워커 하나의 env — `rust` 면 앞단이 `rcmw` 를 exec 하고, `python` 이면 그 env 가 없다."""
    out = dict(env)
    if impl == "rust":
        out[WORKER_IMPL_ENV] = "rust"
        out[WORKER_BINARY_ENV] = str(binary)
    else:
        out.pop(WORKER_IMPL_ENV, None)
        out.pop(WORKER_BINARY_ENV, None)
    return out


class Cross(Grace):
    """`Grace` 에 구현을 고르는 `spawn_impl` 과 RW 프리셋을 더한 것."""

    def __init__(self, tmp: Path, binary: Path, *, grace_seconds: int | None = None):
        super().__init__(tmp)
        self.binary = binary
        probe = tmp / "probe.py"
        probe.write_text(PROBE_PY)
        text = self.server.config.read_text()
        if grace_seconds is not None:
            assert "grace_seconds = 2\n" in text
            text = text.replace("grace_seconds = 2\n", f"grace_seconds = {grace_seconds}\n", 1)
        self.server.config.write_text(
            text
            + GATED_TOML.format(gated=GATED, marks=self.marks)
            + CROSS_TOML.format(
                python=sys.executable, probe=probe, stubborn=STUBBORN, marks=self.marks
            )
        )
        self.shared = tmp / "wdata-shared"

    def spawn_impl(
        self,
        impl: str,
        *,
        name: str = "build-02",
        data_dir: Path | None = None,
        url: str | None = None,
        lanes: int = 1,
        timeout: float = 30,
    ) -> GWorker:
        if url is None:
            url = self.relay.url if self.relay is not None else self.server.url
        w = GWorker(self.server, name, self.tokens[name], self.tmp, url, len(self.workers))
        if data_dir is not None:
            w.data_dir = data_dir
            w.argv[w.argv.index("--data") + 1] = str(data_dir)
        w.argv[w.argv.index("--lanes") + 1] = str(lanes)
        w.env = impl_env(w.env, impl, self.binary)
        self.workers.append(w)
        w.start(self.client, timeout)
        return w

    def teardown(self) -> None:
        """`Grace.teardown` 그대로이되 워커 하나의 확인(`check_real_worker` · `panicked at`)이
        실패해도 그 전에 모든 워커 그룹 · 잡 그룹 · 서버를 죽이고 그 실패를 올린다. `Grace` 는 첫
        실패에서 멈춰 서버와 나머지 워커가 세션 밖 고아로 남았다(2026-11-29 셋)."""
        try:
            super().teardown()
        finally:
            for w in self.workers:
                if w.proc is not None and w.proc.poll() is None:
                    kill_group(w.proc.pid)
                    w.proc.wait(timeout=10)
            if self.relay is not None:
                self.relay.close()
            self.server.kill()
            for p in self.marks.glob("*.pid"):
                text = p.read_text().strip()
                if text.isdigit():
                    kill_group(int(text))

    def kill9(self, w: GWorker) -> None:
        """워커 프로세스만 SIGKILL — 잡 그룹은 그대로(진짜 충돌처럼)."""
        assert w.proc is not None
        os.kill(w.proc.pid, signal.SIGKILL)
        w.proc.wait(timeout=10)


@pytest.fixture
def cross(tmp_path: Path, request):
    c = Cross(tmp_path, rust_tool.release_binary(request))
    yield c
    c.teardown()


class _FailingCheck:
    """teardown 의 확인(`check_real_worker` · `panicked at`)에서 실패하는 워커 대역. 제 세션의
    `sleep` 하나를 거느린다 — 확인이 실패해도 그 그룹이 죽어야 한다."""

    def __init__(self) -> None:
        self.proc = subprocess.Popen(["sleep", "300"], start_new_session=True)

    def kill(self) -> None:
        raise AssertionError("the worker check failed")


@pytest.mark.slow
def test_rw23_a_failed_worker_check_in_teardown_still_kills_the_server_and_the_workers(
    tmp_path, request
):
    """2026-11-29 · P2-2 — 시험 서버 셋이 부모 1 로 남았다. `Grace.teardown` 은 워커마다
    `kill()` 을 부르고 그다음에 서버를 죽이는데, 워커의 확인이 실패하면 그 자리에서 멈춰 서버와
    나머지 워커가 세션 밖 고아로 남는다. `Cross.teardown` 은 확인의 실패를 그대로 올리되 그 전에
    모든 워커 그룹과 서버를 죽인다."""
    c = Cross(tmp_path, rust_tool.release_binary(request))
    c.server.start()
    fake = _FailingCheck()
    c.workers.append(fake)  # type: ignore[arg-type]
    server = c.server.proc
    assert server is not None
    try:
        with pytest.raises(AssertionError, match="the worker check failed"):
            c.teardown()
        wait_until(lambda: is_dead(server.pid), 10, "the test server to be killed")
        wait_until(lambda: is_dead(fake.proc.pid), 10, "the other worker group to be killed")
    finally:
        for pid in (server.pid, fake.proc.pid):
            try:
                os.killpg(pid, signal.SIGKILL)
            except OSError:
                pass
        server.wait(timeout=10)
        fake.proc.wait(timeout=10)


def _probe(grace: Grace, jid: int) -> dict[str, Any]:
    lines = [ln for ln in server_log(grace, jid).decode().splitlines() if ln.startswith("PROBE ")]
    assert len(lines) == 1, server_log(grace, jid)
    return json.loads(lines[0][len("PROBE ") :])


def _session_files_held(pid: int, data_dir: Path) -> list[str]:
    """`lsof -p <pid>` 에 보이는 세션 폴더 아래 파일(RW2 (b) — 잡이 물려받은 lock · outbox ·
    stream)."""
    out = subprocess.run(
        ["lsof", "-a", "-p", str(pid), "-Ffn"], capture_output=True, text=True, timeout=10
    ).stdout
    root = os.path.realpath(data_dir / "worker-sessions")
    held, fd = [], ""
    for line in out.splitlines():
        if line.startswith("f"):
            fd = line[1:]
        elif line.startswith("n") and fd.isdigit():  # 열린 fd 만 — cwd · txt 는 빼고
            if os.path.realpath(line[1:]).startswith(root):
                held.append(f"{fd}:{line[1:]}")
    return held


@pytest.mark.slow
@pytest.mark.parametrize("preset", ["plain", "ship"])
def test_rw1_rw25_b_d_kill_9_and_the_other_implementation_takes_the_folder(cross, preset):
    """RW1 · RW25 (b)(d) · RW2 (b) — 잡이 도는 중 워커를 `kill -9` 하고 같은 data_dir 로 다른
    구현을 띄운다. 두 방향으로 두 번 뒤집는다. 새 워커는 앞 구현의 `proc.json`(pgid · 시작 시각)을
    같은 프로세스로 읽어 산 그룹(일반 잡)을 멈추고, 등록이 앞 세션을 확인된 고아로 닫는다: 잡은
    lost(`worker_restarted_without_job`), 홀드 0, `rcm wait` 는 lost 의 3. 표식 잡은 감독자가 먼저
    끝낸다(RL43). 잡의 fd 에는 세션 폴더 파일이 없다(O_CLOEXEC). 서버 쪽은 바꾸지 않는다."""
    # XR13 · XR14 — `[ship]`: 감독 잡, FLIPS 1 · 3 단계는 Rust → Python, 2 단계는 Python → Rust
    # XR15 — `[plain]`: 감독자 없는 일반 잡, 새 워커가 산 그룹을 멈춘다
    cross.server.start()
    jid = pid = None
    for step, impl in enumerate(FLIPS):
        w = cross.spawn_impl(impl, data_dir=cross.shared)
        if jid is not None:
            assert pid is not None
            wait_until(lambda p=pid: is_dead(p), 30, f"{impl} to stop the orphan of #{jid}")
            if preset == "plain":  # 산 그룹을 다음 구현이 멈췄다
                line = f"orphan #{jid}: stopped process group"
                wait_until(lambda ln=line, me=w: ln in me.log_text(), 10, f"{impl}: {line}")
            done = cross.wait_state(jid, TERMINAL, 30)
            assert (done["state"], done["summary_code"]) == (
                "lost",
                "worker_restarted_without_job",
            ), (impl, done)
            assert cross.holds() == [], impl
            assert cross.wait_exit(jid, 10) == 3
            if preset == "ship":
                # 끝 상태 단언 뒤에 둔다(M5x XR13). 정당한 모름(`ps` 시한 초과 · 산 멤버)이면 잡이
                # 63 초 running 이라 위의 30 초 단언이 먼저 빨갛다 — 이 단언은 판정이 어느 길로
                # 갔는지 이름만 붙인다. 새 워커가 방금 끝난 그룹을 모름으로 읽은 흔적이 없다
                text = w.log_text()
                for unknown in (
                    "process identity unknown",
                    "cannot verify process",
                    "cannot signal process group",
                    "leader gone but its group is alive",
                ):
                    assert unknown not in text, (impl, unknown)
        if step == len(FLIPS) - 1:
            break
        jid = cross.submit(preset)
        pid = cross.pid(jid)
        wait_until(
            lambda j=jid: _recorded_pgid(cross.shared, j) is not None, 10, f"proc.json #{jid}"
        )
        assert _session_files_held(pid, cross.shared) == [], impl
        cross.kill9(w)
        if preset == "plain":
            assert not is_dead(pid)  # 감독자가 없는 일반 잡은 워커가 죽어도 산다
    last = cross.submit("fails")
    assert cross.wait_exit(last, 30) == 1  # 마지막 구현이 다음 잡을 받는다


@pytest.mark.slow
@pytest.mark.parametrize("log_5xx", [False, True], ids=["plain", "log_5xx"])
@pytest.mark.parametrize("first,second", BOTH_WAYS, ids=["py-rust", "rust-py"])
def test_rw3_rw14_a_finish_left_on_disk_is_sent_by_the_other_implementation(
    cross, first, second, log_5xx
):
    """RW3 · RW14 (a) · RW25 (b) — 잡이 끝나 finish 를 디스크 큐에 쓴 채 워커가 `kill -9` 로 죽고
    다른 구현이 같은 data_dir 로 이어 보낸다. 큐 파일은 아홉 키, 이어 보내기는 남은 로그만, finish
    는 한 번이다: 잡은 진짜 결과(종료 5 → failed), `late_result` 없음, `log_complete`, 서버
    `log.txt` 바이트가 잡 출력과 같다. `log_5xx` 면 서버의 로그 쓰기를 막아 두어 이어 보내기가 5xx
    를 받는다 — 그동안 등록은 0이고 큐는 디스크에 남으며, 막은 것을 풀면 마저 보낸다."""
    cross.server.start()
    rec = RequestRecorder(cross.server.port)  # 워커 → 중계 → 녹화기 → 서버
    cross.relay = TcpRelay(rec.port)
    old = cross.spawn_impl(first, data_dir=cross.shared)
    jid = cross.submit("gated")
    cross.wait_state(jid, ("running",), 30)
    wait_until(lambda: b"before" in _log_or_empty(cross, jid), 20, "the first line")
    cross.relay.stop()
    (cross.marks / f"go.{jid}").touch()
    wait_until(lambda: queued_finish(cross.shared, jid) is not None, 30, "the finish on disk")
    fin = queued_finish(cross.shared, jid)
    assert fin is not None and (fin["outcome"], fin["exit_code"]) == ("failed", 5), fin
    (box,) = cross.shared.glob(f"worker-sessions/*/jobs/{jid}/outbox.json")
    keys = {"acked", "phase", "finish", "ended_at", "bundle", "log_stopped", "done", "broken"}
    assert keys | {"length"} >= set(json.loads(box.read_text())) >= keys, box.read_text()
    cross.kill9(old)
    log = cross.server.data_dir / "jobs" / str(jid) / "log.txt"
    if log_5xx:
        log.chmod(0o444)
    cross.relay.resume()
    rec.clear()
    if log_5xx:
        late: list[GWorker] = []
        starter = threading.Thread(
            target=lambda: late.append(cross.spawn_impl(second, data_dir=cross.shared, timeout=90))
        )
        starter.start()

        def refused_logs() -> int:
            return sum(
                1
                for r in rec.snapshot()
                if r["target"].endswith(f"/jobs/{jid}/log") and (r["status"] or 0) >= 500
            )

        try:
            wait_until(lambda: refused_logs() >= 2, 30, "the resumed log to get 5xx twice")
            # 그동안 등록 0 — 죽은 세션 큐를 다 보내기(또는 300초) 전에는 등록하지 않는다
            assert [r for r in rec.snapshot() if r["target"] == "/worker/register"] == []
            assert cross.job(jid)["state"] == "running"
            assert server_log(cross, jid) == b"before\n"
        finally:
            # 실패해도 띄우는 스레드를 거둔 뒤에 teardown 이 돈다 — 아니면 teardown 뒤에 뜬 워커가
            # 고아로 남는다(P2-3 빨강 판에서 실제로 남았다)
            log.chmod(0o644)
            starter.join(120)  # 서버가 앞 세션의 레인을 아직 보여 주므로 등록 전에도 돌아온다
        assert late, cross.workers[-1].log_text()
        again = late[0]

        def targets() -> list[str]:
            return [r["target"] for r in rec.snapshot()]

        wait_until(lambda: "/worker/register" in targets(), 60, "the register after the queue")
        order = targets()
        assert order.index("/worker/register") > max(
            i for i, t in enumerate(order) if t.endswith(f"/jobs/{jid}/finish")
        ), order
    else:
        again = cross.spawn_impl(second, data_dir=cross.shared)
    assert cross.wait_exit(jid, 60) == 1, (again.log_text(), cross.job(jid))
    doc = cross.job(jid)
    assert (doc["state"], doc["exit_code"]) == ("failed", 5), doc
    assert doc["late_result"] is None and doc["log_complete"] is True, doc
    assert server_log(cross, jid) == b"before\nafter\n"
    rec.close()


def _log_or_empty(grace: Grace, jid: int) -> bytes:
    try:
        return server_log(grace, jid)
    except OSError:
        return b""


@pytest.mark.slow
@pytest.mark.parametrize("first,second", BOTH_WAYS, ids=["py-rust", "rust-py"])
def test_rw15_a_rw2_a_the_other_implementation_fences_a_live_worker_on_the_same_folder(
    cross, first, second
):
    """RW15 (a) · RW2 (a) — 같은 토큰 · 같은 data_dir 로 다른 구현 B 가 뜬다. A 는 살아서 세션 폴더
    `lock` 을 쥐고 있으므로 B 는 그 폴더를 잠그지 못해 건너뛴다(flock 이 두 구현 사이에 보인다 —
    고아 줄 0, 등록이 A 세션을 고아로 닫지 않는다). B 의 등록이 A 를 펜싱하고, A 는 표식 잡 그룹을
    멈춘 뒤 좁은 확인 finish(lost · `worker_replaced` · 홀드 0)를 보내고 종료 0 이다."""
    cross.server.start()
    a = cross.spawn_impl(first, data_dir=cross.shared)
    x = cross.submit("ship")
    px = cross.pid(x)
    wait_until(lambda: _recorded_pgid(cross.shared, x) is not None, 10, f"proc.json #{x}")
    b = cross.spawn_impl(second, data_dir=cross.shared)
    assert a.wait_exit(30) == 0, a.log_text()
    wait_until(lambda: is_dead(px), 10, "the fenced worker to stop its group")
    lx = cross.wait_state(x, TERMINAL, 30)
    assert (lx["state"], lx["summary_code"]) == ("lost", "worker_replaced"), lx
    assert cross.wait_exit(x, 10) == 3
    assert cross.holds() == []
    assert "orphan #" not in b.log_text(), b.log_text()
    y = cross.submit("fails")
    assert cross.wait_exit(y, 30) == 1  # 남은 B 가 다음 잡을 받는다


def _folder_bytes(folder: Path) -> dict[str, bytes]:
    return {
        p.relative_to(folder).as_posix(): p.read_bytes()
        for p in sorted(folder.rglob("*"))
        if p.is_file()
    }


def _carries(record: dict[str, Any], session_id: str) -> bool:
    """녹화한 요청 하나가 그 세션 id 를 싣는가(본문 어디든 · 헤더 값 어디든)."""
    if session_id.encode() in (record["body"] or b""):
        return True
    return any(session_id in value for _, value in record["headers"])


def _own_beat(record: dict[str, Any], session_id: str) -> bool:
    """그 세션이 제 이름으로 보낸 heartbeat · 능력 보고(본문 첫 키가 제 세션 id)."""
    head = f'{{"worker_session_id": "{session_id}"'.encode()
    return record["target"] in ("/worker/heartbeat", "/worker/capabilities") and (
        record["body"] or b""
    ).startswith(head)


@pytest.mark.slow
@pytest.mark.parametrize("first,second", BOTH_WAYS, ids=["py-rust", "rust-py"])
def test_rw2_a_a_live_folder_is_left_byte_for_byte_and_its_session_id_is_never_sent(
    cross, first, second
):
    """RW2 (a) — 명세의 세 단언 그대로다. 산 워커 A 가 세션 폴더 `lock` 을 쥔 채 같은 data_dir ·
    같은 토큰으로 다른 구현 B 가 뜬다. B 는 A 폴더를 잠그지 못해 건너뛴다: A 의 잡 그룹 pid 가 살고,
    A 폴더의 파일은 바이트 그대로이며, B 가 서버로 보낸 요청(녹화기)에 A 세션 id 가 0건이다. A 는
    그동안 SIGSTOP 으로 멈춰 둔다. 그러면 A 폴더를 바꿀 수 있는 것은 B 뿐이고, 같은 토큰의 B 가
    등록하며 A 를 펜싱해도 A 가 먼저 끝나 폴더를 바꾸지 않는다(§13 #34 가 약하게 바꾼 까닭). 두
    워커는 같은 녹화기 주소로 말한다 — 주소가 다르면 `owner.json` 의 주인이 달라 B 는 A 폴더를 잠가
    보지도 않는다(RW2 (c)). 멈춘 뒤에 녹화기에 닿은 요청 가운데 A 세션 id 를 실은 것은 멈추기 전에
    이미 보낸 A 자신의 heartbeat 뿐이어야 한다. 잠금이 안 보이면 B 는 A 폴더를 고아로 읽어 그룹을
    멈추고 등록에 A 를 싣는다. A 를 깨우면 펜싱을 알고 종료 0, 잡은 lost(`worker_replaced`)다."""
    cross.server.start()
    rec = RequestRecorder(cross.server.port)
    a = cross.spawn_impl(first, data_dir=cross.shared, url=rec.url)
    x = cross.submit("plain")
    px = cross.pid(x)
    wait_until(lambda: _recorded_pgid(cross.shared, x) is not None, 10, f"proc.json #{x}")
    sessions = cross.shared / "worker-sessions"
    (sid_a,) = [p.name for p in sessions.iterdir() if p.is_dir()]
    assert a.proc is not None
    os.kill(a.proc.pid, signal.SIGSTOP)
    try:
        mark = len(rec.snapshot())
        before = _folder_bytes(sessions / sid_a)
        assert "lock" in before and f"jobs/{x}/proc.json" in before, sorted(before)
        b = cross.spawn_impl(second, data_dir=cross.shared, url=rec.url)

        def b_beat() -> bool:
            return any(
                r["target"] == "/worker/heartbeat" and r["complete"] and not _own_beat(r, sid_a)
                for r in rec.snapshot()[mark:]
            )

        # B 의 첫 heartbeat — 기동 정리(세션 폴더 훑기)와 등록을 마쳤다
        wait_until(b_beat, 30, f"{second}: the first heartbeat")
        assert _folder_bytes(sessions / sid_a) == before
        after = rec.snapshot()[mark:]
        sent = [r["target"] for r in after if _carries(r, sid_a) and not _own_beat(r, sid_a)]
        assert sent == [], sent
        assert not is_dead(px), "B stopped the live worker's job group"
        assert "orphan #" not in b.log_text(), b.log_text()
        assert len([p for p in sessions.iterdir() if p.is_dir()]) == 2  # B 는 제 폴더를 만들었다
    finally:
        os.kill(a.proc.pid, signal.SIGCONT)
    try:
        assert a.wait_exit(30) == 0, a.log_text()
        lx = cross.wait_state(x, TERMINAL, 30)
        assert (lx["state"], lx["summary_code"]) == ("lost", "worker_replaced"), lx
    finally:
        rec.close()  # 그 뒤 B 의 요청은 닿지 않는다 — 워커는 픽스처의 teardown 이 거둔다


@pytest.mark.slow
def test_rw7_the_job_starts_in_the_same_state_under_both_implementations(cross):
    """RW7 — 같은 프리셋을 Python 워커와 Rust 워커가 차례로 돌린다. 잡 env 의 키와 순서가 같고
    (`build_env`: passthrough · preset.env · RCM_* — 워커의 토큰 · 서버 · 구현 env 는 0), 잡은 새
    세션 · 새 그룹의 리더, 막힌 신호 0, SIGTERM 은 기본 처분, SIGINT 는 무시하지 않음, 3번 이상의
    fd 0, stdin 은 /dev/null, stdout · stderr 는 한 파이프, cwd 는 워크스페이스다. 토큰은 서버
    로그에 0건이다."""
    cross.server.start()
    seen: dict[str, dict[str, Any]] = {}
    for impl in ("python", "rust"):
        w = cross.spawn_impl(impl)
        jid = cross.submit("probe")
        assert cross.wait_exit(jid, 30) == 0, w.log_text()
        seen[impl] = _probe(cross, jid)
        assert cross.tokens["build-02"].encode() not in server_log(cross, jid)
        w.signal(signal.SIGTERM)
        assert w.wait_exit(30) == 0
    py, rs = seen["python"], seen["rust"]
    assert rs["env_keys"] == py["env_keys"], (py["env_keys"], rs["env_keys"])
    assert not [k for k in rs["env_keys"] if k.startswith(("RCM_WORKER", "RCM_SERVER", "RCM_TOK"))]
    assert {"PATH", "HOME", "RCM_PROBE", "RCM_JOB_ID", "RCM_LOG_FILE"} <= set(rs["env_keys"])
    for doc in (py, rs):
        assert doc["leader"] and doc["blocked"] == [] and doc["term_default"], doc
        assert not doc["int_ignored"] and doc["fds"] == [], doc
        assert doc["stdin_null"] and doc["one_pipe"] and doc["cwd_ws"], doc


@pytest.mark.slow
@pytest.mark.parametrize("impl", ["python", "rust"])
def test_rw23_a_second_signal_exits_one_at_once_and_ps_shows_a_worker(tmp_path, request, impl):
    """RW23 — `ps` · `pgrep -f "worker --server …"` 에 워커로 보이고(exec argv 꼬리), 첫 SIGTERM
    은 도는 잡을 멈추기 시작하며(TERM 을 무시하는 잡이라 grace 동안 기다린다) 그사이 둘째 SIGTERM
    은 곧바로 종료 1 이다. 시험 서버의 grace 는 20초로 늘려 둘째 신호가 닿을 창을 연다."""
    c = Cross(tmp_path, rust_tool.release_binary(request), grace_seconds=20)
    try:
        c.server.start()
        w = c.spawn_impl(impl)
        assert w.proc is not None
        assert str(w.proc.pid) in pgrep_workers(c.server.port)
        jid = c.submit("stubborn")
        c.pid(jid)
        w.signal(signal.SIGTERM)
        wait_until(lambda: "signal 15: stopping" in w.log_text(), 10, "the first signal line")
        w.signal(signal.SIGTERM)
        assert w.wait_exit(10) == 1, w.log_text()
        assert "signal 15 again: exiting now" in w.log_text(), w.log_text()
    finally:
        c.teardown()


def _group_gone(pgid: int) -> bool:
    try:
        os.killpg(pgid, 0)
    except ProcessLookupError:
        return True
    except PermissionError:
        return False
    return False


@pytest.mark.slow
@pytest.mark.parametrize("impl", ["python", "rust"])
def test_rw23_p6_g5_one_sigterm_stops_a_term_ignoring_job_and_its_group(cross, impl):
    """P6 G5 — 첫 TERM 을 무시하는 잡이 도는 중에 워커가 SIGTERM 하나를 받는다. 워커는 grace 뒤
    그 그룹을 SIGKILL 로 멈추고 잡을 lost 로 닫은 뒤 종료 0 이다. 그룹은 사라진다. 걸린 시간은
    단언하지 않는다 — 부하에 흔들린다. 레인을 기다리는 grace + 10초 상한은 cargo 시험
    `rw23_p6_g5_a`(손으로 미는 시계)가 잠근다. 서버 쪽 잡 상태는 보지 않는다: 멈추는 동안
    heartbeat 이 없어 서버가 그 잡을 끊김 유예(`worker_unreachable_grace`)에 두며, 두 구현이
    같다."""
    cross.server.start()
    w = cross.spawn_impl(impl)
    jid = cross.submit("stubborn")
    pid = cross.pid(jid)
    w.signal(signal.SIGTERM)
    assert w.wait_exit(60) == 0, w.log_text()
    assert f"lane 1: #{jid} lost in " in w.log_text(), w.log_text()
    wait_until(lambda: _group_gone(pid), 10, f"the job group {pid} to go")


@pytest.mark.slow
def test_rw23_the_pid_the_service_started_is_the_rust_worker_after_the_exec(cross):
    """RW23 — 서비스가 보는 PID 가 `rcm worker` 실행 전후로 같다. 이 시험이 띄운 것은 Python 앞단
    (`python -m remote_ci_monitor.cli worker …`)이고, 등록 뒤 그 pid 의 실행 파일은 `rcmw` 다(exec —
    자식으로 띄우지 않았다). 부모는 띄운 쪽 그대로이고 그 pid 아래 자식 프로세스는 없으며, `pgrep -f
    "worker --server …"` 가 그 pid 하나를 찾는다. 서비스가 보낸 SIGTERM 은 그 pid 가 받아 종료 0."""
    cross.server.start()
    w = cross.spawn_impl("rust")
    assert w.proc is not None
    pid = w.proc.pid
    assert w.argv[: len(RCM)] == RCM and w.argv[len(RCM)] == "worker", w.argv
    check_real_worker(pid, w.env, wait=0)  # 등록을 본 뒤다 — exec 는 이미 끝났다
    ps = subprocess.run(["ps", "-o", "ppid=", "-p", str(pid)], capture_output=True, text=True)
    assert int(ps.stdout.strip()) == os.getpid(), ps.stdout
    # 앞단이 워커를 자식으로 띄웠다면 그 자식은 내내 있다. 호스트 표본 · 능력 프로브(`top` ·
    # `ioreg` …, RW19 — Python 워커도 같다)는 잠깐 떴다 사라지므로 자식이 하나도 없는 때를 기다린다
    seen: list[list[str]] = []

    def no_child() -> bool:
        out = subprocess.run(["pgrep", "-P", str(pid)], capture_output=True, text=True)
        seen.append(out.stdout.split())
        return seen[-1] == []

    try:
        wait_until(no_child, 20, f"a moment with no child under {pid}")
    except AssertionError:
        raise AssertionError(f"the front started {seen[-1]} instead of exec-ing") from None
    assert pgrep_workers(cross.server.port) == [str(pid)]
    w.signal(signal.SIGTERM)
    assert w.wait_exit(30) == 0, w.log_text()


@pytest.mark.slow
def test_rw12_a_every_request_is_its_own_connection_under_both_implementations(cross):
    """RW12 (a) — 요청마다 새 연결과 `Connection: close` 다(결정 387). 녹화기 앞에서 두 구현이 각각
    잡 하나를 돌린다: 받은 연결 수 = 요청 수, 본문 뒤 바이트 0(연결을 다시 쓰지 않는다), 워커 로그의
    `server unreachable` 0줄."""
    cross.server.start()
    for impl in ("python", "rust"):
        rec = RequestRecorder(cross.server.port)
        try:
            w = cross.spawn_impl(impl, url=rec.url)
            jid = cross.submit("fails")
            assert cross.wait_exit(jid, 30) == 1
            w.signal(signal.SIGTERM)
            assert w.wait_exit(30) == 0
            reqs = rec.snapshot()
            assert reqs and rec.accepted == len(reqs), (impl, rec.accepted, len(reqs))
            assert sum(r["trailing_bytes"] for r in reqs) == 0, impl
            closes = [dict((k.lower(), v) for k, v in r["headers"]).get("connection") for r in reqs]
            assert set(closes) == {"close"}, (impl, closes)
            assert "server unreachable" not in w.log_text(), w.log_text()
        finally:
            rec.close()


class TimedRecorder(RequestRecorder):
    """요청 머리가 닿은 순간(`at`)을 단조 시계로 적는 녹화기 — 시험이 폴링한 순간이 아니다."""

    def _append(self, record: dict[str, Any]) -> None:
        record["at"] = time.monotonic()
        super()._append(record)


@pytest.mark.slow
def test_rw12_c_48_lanes_of_empty_claims_spread_and_status_never_503(cross):
    """RW12 (c) — Rust 워커 레인 48 개가 빈 claim 을 되풀이하는 동안 `/api/status` 가 503 을 내지
    않는다. 빈 답을 받은 레인은 다음 claim 전에 1초 이상 2초 미만의 지터를 쉰다.

    잣대는 녹화기가 같은 자리(요청 머리가 닿은 순간 `at`)에서 잰 한 레인의 claim 사이 간격이다.
    간격 = 요청 하나 + 쉼이라 쉼보다 짧아지지 않는다. 부하는 간격을 늘릴 뿐 줄이지 못한다. 줄어드는
    것은 앞 claim 의 `at` 만 늦게 찍힌 경우인데, 하한을 레인마다 간격 여럿의 평균(처음부터 끝까지의
    거리 ÷ 간격 수)에 걸어 그 오차가 간격 수로 나뉜다. 그래서 뜨거운 고리(쉼 0)나 1초 아래의
    쉼은 평균 1초 미만으로 빨갛다. 지터가 없으면(쉼이 늘 1초) 간격이 1초 + 요청 하나에 몰려
    1.5초를 넘는 것이 거의 없으니 「1.5초 이상이 다섯에 하나 이상」 이 빨갛다(같은 격자에 묶이지
    않는다). 부하로 간격이 늘면 그 셈이 늘 뿐이라 거짓 빨강이 되지 않는다. 전에는 쉼을 답이 끝난
    순간(`done_at`, 중계가 연결을 닫은 순간)부터 쟀는데, 부하에서 그 순간이 늦게 찍혀 쉼이 짧아
    보였다(P3 1라운드 #10)."""
    cross.server.start()
    rec = TimedRecorder(cross.server.port)
    try:
        cross.spawn_impl("rust", url=rec.url, lanes=48, timeout=60)
        codes: list[int] = []
        until = time.monotonic() + 12
        while time.monotonic() < until:
            codes.append(cross.server.get("/api/status", cross.client)[0])
            time.sleep(0.1)
        seen: dict[int, list[dict[str, Any]]] = {}
        for r in rec.snapshot():
            if r["target"] == "/worker/claim" and r["body"] and r["status"] == 204:
                seen.setdefault(json.loads(r["body"])["lane"], []).append(r)
        assert set(codes) == {200}, sorted(set(codes))
        assert len(seen) == 48, sorted(seen)
        gaps = [
            b["at"] - a["at"]
            for claims in seen.values()
            for a, b in zip(claims, claims[1:], strict=False)
        ]
        assert len(gaps) >= 48, len(gaps)
        means = {
            lane: (claims[-1]["at"] - claims[0]["at"]) / (len(claims) - 1)
            for lane, claims in seen.items()
            if len(claims) >= 3
        }
        assert len(means) >= 40, len(means)
        fast = {lane: round(m, 3) for lane, m in means.items() if m < 1.0}
        assert fast == {}, (fast, len(means))
        long = sum(1 for g in gaps if g >= 1.5)
        assert long >= len(gaps) // 5, (long, len(gaps), sorted(gaps)[::10])
        # XR26 — 빈 204 뒤 쉼이 [1, 2) 초의 지터다(정상 상태, M5x 가 바꾸지 않는다)
    finally:
        rec.close()


# ── M5x PR2: 레인 48 개의 첫 claim 흩기(docs/m5x-workplan.md §4.4 · XR19 · XR20 · XR23 · XR28) ──

#: 등록(또는 일시정지 해제) 뒤 `/api/status` 를 지켜보는 시간(RW12 (c) 의 12 초)
WATCH_SECONDS = 12
#: `/api/status` 를 읽는 간격(XR19 — 0.1 초 이하)
STATUS_EVERY = 0.05
#: 지켜본 1 초마다 받아야 하는 `/api/status` 답의 최소 수. 0.05 초 간격이면 초마다 스무 개쯤 온다.
#: 부하로 답 몇 개가 시한을 넘겨도 이만큼은 받아야 「지켜봤다」 고 말한다(P3 1라운드 A3)
MIN_STATUS_ANSWERS_PER_SECOND = 1


class StatusPoller:
    """`/api/status` 를 `STATUS_EVERY` 마다 읽는 스레드 — 워커를 띄우기 전에 켠다(XR19). 답마다
    (읽기 시작한 순간, 상태 코드)를 남긴다. 503 도 답이다. 시한 초과(`E2EServer.get` 의 5 초 소켓
    시한) · 연결 오류는 답이 아니므로 `no_answer` 에 따로 남기고 찍기만 한다(XR19 는 「받은 답이
    모두 200」 이다 — P3 1라운드 A3 = B2)."""

    def __init__(self, cross: Cross):
        self.cross = cross
        self.codes: list[tuple[float, int]] = []
        self.no_answer: list[str] = []
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._run, daemon=True)

    def start(self) -> StatusPoller:
        self._thread.start()
        return self

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(15)

    def _run(self) -> None:
        while not self._stop.is_set():
            self.read_once()
            self._stop.wait(STATUS_EVERY)

    def read_once(self) -> None:
        """`/api/status` 를 한 번 읽는다 — 스레드가 `STATUS_EVERY` 마다 부른다."""
        at = time.monotonic()
        try:
            self.codes.append((at, self.cross.server.get("/api/status", self.cross.client)[0]))
        except OSError as e:
            self.no_answer.append(f"{at:.3f} {e!r}")

    def check(self, seconds: float) -> None:
        """`seconds` 초를 지켜본 폴러의 판정 — 받은 답이 모두 200 이고(503 은 답이라 실패다),
        답을 초마다 `MIN_STATUS_ANSWERS_PER_SECOND` 개 이상 받았다. 답 없음은 수와 앞의 셋을
        찍기만 한다."""
        codes = [c for _, c in self.codes]
        missed = f"no answer: {len(self.no_answer)} {self.no_answer[:3]}"
        print(f"/api/status: {len(codes)} answers, {missed}")
        assert set(codes) == {200}, sorted(set(codes))
        least = seconds * MIN_STATUS_ANSWERS_PER_SECOND
        assert len(codes) >= least, f"{len(codes)} answers in {seconds}s, {least} needed; {missed}"


class _StatusAnswers:
    """`/api/status` 의 답을 차례로 내주는 가짜 서버 — 예외는 그대로 던진다(`E2EServer.get` 의 꼴).
    `Cross` 자리에도 그대로 들어간다(`server` 는 자기 자신, `client` 는 토큰)."""

    def __init__(self, answers: list[int | OSError]):
        self.answers = list(answers)
        self.server = self
        self.client = "token"

    def get(self, path: str, token: str | None = None) -> tuple[int, Any]:
        got = self.answers.pop(0)
        if isinstance(got, OSError):
            raise got
        return got, {}


def _polled(answers: list[int | OSError]) -> StatusPoller:
    """스레드 없이 `read_once` 를 답 수만큼 부른 폴러 — 시계를 기다리지 않는다."""
    poll = StatusPoller(_StatusAnswers(answers))  # type: ignore[arg-type]
    for _ in answers:
        poll.read_once()
    return poll


def test_xr19_a_status_read_that_times_out_is_no_answer_not_a_failure():
    """XR19 — 받은 답이 모두 200 이고 충분하면 그 사이의 시한 초과(`E2EServer.get` 의 5 초 소켓
    시한) · 연결 오류는 실패가 아니다. 「답 없음」 으로 따로 세어 찍기만 한다(P3 1라운드 A3 = B2:
    부하 평균 15 에서 느린 답 하나가 48 레인 시험을 503 이 아닌 시한 초과로 빨갛게 했다)."""
    _polled([200] * 12 + [TimeoutError("timed out"), ConnectionResetError(54, "reset")]).check(12)


def test_xr19_a_503_answer_still_fails_the_status_check():
    """XR19 — 503 은 답이다. 다른 답이 모두 200 이어도 폴러 판정은 상태 코드를 담아 실패한다."""
    with pytest.raises(AssertionError, match="503"):
        _polled([200] * 20 + [503]).check(12)


def test_xr19_too_few_status_answers_fail_the_status_check():
    """XR19 — 지켜본 시간에 견줘 답이 너무 적으면(초마다 `MIN_STATUS_ANSWERS_PER_SECOND` 개 미만)
    「지켜봤다」 고 말할 수 없어 실패한다. 답이 모두 시한을 넘겨도 초록이 되지 않게 한다."""
    with pytest.raises(AssertionError, match="answers"):
        _polled([200] * 5 + [TimeoutError("timed out")] * 3).check(12)


def _admin_post(cross: Cross, path: str) -> int:
    req = urllib.request.Request(
        cross.server.url + path,
        data=b"{}",
        method="POST",
        headers={"Authorization": f"Bearer {cross.admin}", "Content-Type": "application/json"},
    )
    with urllib.request.urlopen(req, timeout=10) as resp:
        return resp.status


def _first_claims(reqs: list[dict[str, Any]], since: float = 0.0) -> dict[int, float]:
    """레인마다 `since` 뒤 첫 claim 의 머리가 녹화기에 닿은 순간."""
    out: dict[int, float] = {}
    for r in reqs:
        if r["target"] == "/worker/claim" and r["body"] and r["at"] >= since:
            lane = json.loads(r["body"])["lane"]
            out[lane] = min(out.get(lane, r["at"]), r["at"])
    return out


def _worker_503s(reqs: list[dict[str, Any]]) -> int:
    """녹화기가 본 `/worker/*` 의 503 수 — 단언하지 않고 찍기만 한다(RW12 (c) 는 `/api/status` 만
    요구한다. 워커는 claim 503 에서 [2, 4) 초로 회복한다)."""
    return sum(1 for r in reqs if r["target"].startswith("/worker/") and r["status"] == 503)


@pytest.mark.slow
@pytest.mark.parametrize("impl", ["python", "rust"])
def test_xr19_xr20_xr23_48_lanes_spread_their_first_claims_and_status_never_503(cross, impl):
    """XR19 (python) · XR20 (rust) · XR23 — 레인 48 개 워커가 뜬다. `/api/status` 는 워커를 띄우기
    전부터 등록 뒤 12 초까지 0.05 초마다 읽고, 그 답이 모두 200 이다(RW12 (c) 글자대로 · M5f
    §15-C4). 레인 2..48 의 첫 claim 가운데 가장 늦은 것이 레인 1 의 첫 claim 보다 0.3 초 이상 5.0
    초 미만 늦다(결정 439) — 흩지 않으면 48 개가 10 ms 안에 몰린다(m5x §3.2 M4)."""
    cross.server.start()
    rec = TimedRecorder(cross.server.port)
    poll = StatusPoller(cross).start()
    try:
        cross.spawn_impl(impl, url=rec.url, lanes=48, timeout=60)
        time.sleep(WATCH_SECONDS)
        poll.stop()
        reqs = rec.snapshot()
        print(f"worker 503: {_worker_503s(reqs)}")
        poll.check(WATCH_SECONDS)
        firsts = _first_claims(reqs)
        assert sorted(firsts) == list(range(1, 49)), sorted(firsts)
        late = max(firsts[lane] for lane in range(2, 49)) - firsts[1]
        assert 0.3 <= late < 5.0, f"lanes 2..48 started {late:.3f}s after lane 1"
    finally:
        poll.stop()
        rec.close()


@pytest.mark.slow
@pytest.mark.parametrize("impl", ["python", "rust"])
def test_xr28_48_lanes_started_while_paused_stay_spread_after_the_resume(cross, impl):
    """XR28 (결정 436) — 서버가 일시정지인 채로 레인 48 개 워커가 뜨고 5 초 뒤 풀린다. 흩기가
    `paused` 검사보다 앞이라 레인마다 흩어진 위상이 `wait(1.0)` 격자에 남는다: 해제 뒤 레인들의 첫
    claim 가운데 마지막이 처음 것보다 0.3 초 이상 늦고, 해제 뒤 12 초 동안 `/api/status` 는 모두
    200 이다."""
    cross.server.start()
    assert _admin_post(cross, "/pause") == 200
    rec = TimedRecorder(cross.server.port)
    poll: StatusPoller | None = None
    try:
        cross.spawn_impl(impl, url=rec.url, lanes=48, timeout=60)
        time.sleep(5)
        poll = StatusPoller(cross).start()
        resumed = time.monotonic()
        assert _admin_post(cross, "/resume") == 200
        time.sleep(WATCH_SECONDS)
        poll.stop()
        reqs = rec.snapshot()
        print(f"worker 503: {_worker_503s(reqs)}")
        poll.check(WATCH_SECONDS)
        firsts = _first_claims(reqs, since=resumed)
        assert sorted(firsts) == list(range(1, 49)), sorted(firsts)
        spread = max(firsts.values()) - min(firsts.values())
        assert spread >= 0.3, f"the first claims after the resume came within {spread:.3f}s"
    finally:
        if poll is not None:
            poll.stop()
        rec.close()


class DripProxy:
    """요청줄에 `path` 가 든 첫 연결의 응답을 `count` 바이트까지 1초에 한 바이트씩 넘기고 그 뒤로는
    아무것도 넘기지 않는 중계(RW12 (d) — 소켓 시한 안쪽으로 흘리다 멈추는 서버). 마지막 바이트를
    보낸 시각과 클라이언트가 그 연결을 끊은 시각을 적는다. 나머지 연결은 그대로 넘긴다."""

    def __init__(self, upstream_port: int, path: str, count: int):
        self.upstream = ("127.0.0.1", upstream_port)
        self.path = path.encode()
        self.count = count
        self.started: float | None = None
        self.last_byte: float | None = None
        self.ended: float | None = None
        self._taken = False
        self._lock = threading.Lock()
        self._listener = socket.socket()
        self._listener.bind(("127.0.0.1", 0))
        self._listener.listen(64)
        self.port = self._listener.getsockname()[1]
        self._socks: list[socket.socket] = []
        threading.Thread(target=self._accept, daemon=True).start()

    @property
    def url(self) -> str:
        return f"http://127.0.0.1:{self.port}"

    def close(self) -> None:
        self._listener.close()
        for s in self._socks:
            _quiet_close(s)

    def _accept(self) -> None:
        while True:
            try:
                client, _ = self._listener.accept()
            except OSError:
                return
            threading.Thread(target=self._serve, args=(client,), daemon=True).start()

    def _serve(self, client: socket.socket) -> None:
        try:
            first = client.recv(65536)
            up = socket.create_connection(self.upstream, timeout=30)
        except OSError:
            _quiet_close(client)
            return
        up.settimeout(None)
        self._socks += [client, up]
        with self._lock:
            drip = not self._taken and self.path in first.split(b"\r\n", 1)[0]
            self._taken = self._taken or drip
        up.sendall(first)
        if not drip:
            threading.Thread(target=self._copy, args=(client, up), daemon=True).start()
            self._copy(up, client)
            return
        threading.Thread(target=self._watch_client, args=(client, up), daemon=True).start()
        self.started = time.monotonic()
        answer = b""
        try:
            while len(answer) < self.count:
                more = up.recv(65536)
                if not more:
                    break
                answer += more
            for i in range(min(self.count, len(answer))):
                client.sendall(answer[i : i + 1])
                self.last_byte = time.monotonic()
                time.sleep(1.0)
        except OSError:
            pass

    def _watch_client(self, client: socket.socket, up: socket.socket) -> None:
        """클라이언트 쪽 읽기 — 남은 요청 본문은 위로 넘기고, 끊으면(0 바이트 · 오류) 시각을
        적는다."""
        try:
            while True:
                data = client.recv(65536)
                if not data:
                    break
                up.sendall(data)
        except OSError:
            pass
        self.ended = time.monotonic()
        _quiet_close(client)
        _quiet_close(up)

    @staticmethod
    def _copy(src: socket.socket, dst: socket.socket) -> None:
        try:
            while True:
                data = src.recv(65536)
                if not data:
                    break
                dst.sendall(data)
        except OSError:
            pass
        _quiet_close(src)
        _quiet_close(dst)


def _quiet_close(s: socket.socket) -> None:
    try:
        s.shutdown(socket.SHUT_RDWR)
    except OSError:
        pass
    try:
        s.close()
    except OSError:
        pass


#: 흘리는 바이트 수 — 1초에 하나라 그 동안은 소켓 시한(15초)이 걸리지 않는다
DRIP_BYTES = 20


@pytest.mark.slow
@pytest.mark.parametrize("impl", ["python", "rust"])
def test_rw12_d_a_dripping_heartbeat_ends_at_the_socket_timeout_like_python(cross, impl):
    """RW12 (d) — 요청 기한은 Python 과 같은 뜻이다: 연결 · 쓰기 · 읽기 한 번마다의 시한(일반 15초)
    이고 요청 전체의 시한이 아니다. heartbeat 응답을 1초에 한 바이트씩 20초 흘리는 동안 워커는 그
    연결을 끊지 않고, 흘리기를 멈추면 마지막 바이트에서 15초 전에는 끊지 않는다(그리고 끊는다).
    그사이 워커는 잡을 받는다 — 붙잡힌 heartbeat 하나가 레인을 막지 않는다."""
    cross.server.start()
    drip = DripProxy(cross.server.port, "/worker/heartbeat", DRIP_BYTES)
    try:
        cross.spawn_impl(impl, url=drip.url)
        wait_until(lambda: drip.started is not None, 30, "the dripping heartbeat")
        jid = cross.submit("fails")
        assert cross.wait_exit(jid, 30) == 1
        wait_until(lambda: drip.ended is not None, 120, "the worker to give the heartbeat up")
        assert drip.started is not None and drip.ended is not None
        assert drip.last_byte is not None, "the worker cut the drip before its first byte"
        dripped = drip.last_byte - drip.started
        assert dripped >= DRIP_BYTES - 2, (dripped, "the worker cut a request that kept talking")
        silent = drip.ended - drip.last_byte
        assert silent >= 14.0, silent
    finally:
        drip.close()


# ── 골든 대조: 진짜 Rust 워커가 녹화기를 거쳐 낸 와이어를 커밋된 골든과(RW10) ─────────────────


def test_rw10_rw26_the_rust_worker_is_compared_with_every_golden_scenario_whole():
    """RW10 · RW26 (PR5) — Rust 워커가 호스트 사실 · 능력 보고 · 표본 · git_ref · 산출물을 보내니
    골든은 깎지 않고 통째로 대조한다. 시나리오 열한 개가 모두 Rust 판으로 돌고, `rust_pending.txt`
    에 PR5 꼬리표가 남지 않는다(PR4 의 `GOLDEN_PENDING` 표 · 첫 heartbeat 으로 끝내는 `settle` 은
    지웠다 — §13 PR4 51번)."""
    assert _golden_scenarios() == list(wg.SCENARIOS)
    assert {n: why for n, why in conftest.rust_pending().items() if why.startswith("PR5:")} == {}


@pytest.mark.slow
@pytest.mark.parametrize("scenario", _golden_scenarios())
def test_rw10_the_rust_worker_matches_the_golden(scenario, tmp_path, request, monkeypatch):
    """RW10 (Rust 대조, PR4 · PR5) — 골든 시나리오를 진짜 Rust 워커(`rcm worker` →
    `rcmw run`, 같은 pid 의 실행 파일이 그 바이너리 — `WorkerProc.start`)로 돌리고 녹화기가
    서버 앞에서 적은 요청을 `recording_problems(rec, allowed, impl="rust")` 로 대조한다:
    버전(`rcmw --version`) · 한 연결에 요청 하나 · 줄(라우트 · 헤더 이름 · 키 순서 · 값) · 횟수
    규칙 · 세션 순서 · 디스크. Rust 만 보내는 `worker_impl` 은 `allowed.json` 의
    `rust_only_keys` 로 빠진다. PR5 부터 골든을 깎지 않는다 — 호스트 사실 · 능력 보고 ·
    표본(`settle` 이 기다린다), git_ref, 산출물 PUT 까지 같다."""
    binary = rust_tool.release_binary(request)
    monkeypatch.setenv(WORKER_IMPL_ENV, "rust")
    monkeypatch.setenv(WORKER_BINARY_ENV, str(binary))
    rec = wg.run_scenario(scenario, tmp_path)
    registers = [r for r in rec.records if r["target"] == "/worker/register"]
    assert registers, rec.records
    assert all(json.loads(r["body"]).get("worker_impl") == "rust" for r in registers), registers
    version = worker_launch.binary_version(binary)
    assert version is not None
    assert wg.recording_problems(rec, wg.load_allowed(), impl="rust", version=version) == []
