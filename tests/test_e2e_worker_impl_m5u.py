"""기존 e2e 를 Rust 워커로 다시 돈다(M5u PR4 · RW26 · RW34 · §4.1 · §7.3).

선택기는 `tests/conftest.py` 다. `RCM_TEST_WORKER_IMPL=rust` 면 conftest 가 세션 시작에
`RCM_WORKER_IMPLEMENTATION=rust` 와 `RCM_WORKER_RUST_BINARY=<릴리스 프로필 빌드>` 를 `os.environ` 에
넣고(`clean_env` 가 복사해 `rcm worker` 가 `rcmw` 를 exec 한다 — 형태 A, §4.4),
`rust_pending.txt` 의 시험을 빼고(deselect), `RUST_KNOB_TESTS` 의 시험만 `test-knobs` 빌드로 바꿔
끼고, 요약에
「worker implementation rust: passed N · pending M · replaced 0」 을 찍는다. 바이너리가 없거나 돌 수
없으면 skip 이 아니라 세션 오류다.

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
import os
import re
import subprocess
import sys
from pathlib import Path

import pytest

import conftest
import rust_tool
from test_e2e_worker import WORKER_BINARY_ENV, WORKER_IMPL_ENV, check_real_worker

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
    """Rust 판으로 도는 노드 — `rust_pending.txt` 를 뺀 나머지 전부."""
    pending = conftest.rust_pending()
    return [n for n in _all_nodes() if n not in pending]


def test_rw26_the_pending_list_names_real_e2e_tests_with_a_reason():
    """RW26 — `rust_pending.txt` 의 노드는 다섯 파일의 실제 시험이고 까닭이 있다. 이름이 틀리면
    그 시험이 Rust 판에서 조용히 빠진 채 남는다."""
    pending = conftest.rust_pending()
    assert pending, "the list is empty — PR6 locks that, not PR4"
    real = set(_all_nodes())
    assert sorted(set(pending) - real) == []
    assert [n for n, why in pending.items() if not why] == []
    assert sorted(conftest.RUST_KNOB_TESTS - real) == []
    assert conftest.RUST_KNOB_TESTS.isdisjoint(pending)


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


def _run_child(nodes: list[str], binary: Path) -> tuple[int, str]:
    # `-q` 는 pyproject 의 addopts 가 준다 — 하나 더 주면 요약 줄(「N passed」)이 사라진다
    argv = [sys.executable, "-m", "pytest", "-p", "no:randomly", "-p", "no:cacheprovider"]
    argv += ["-p", "no:xdist"]
    done = subprocess.run(
        [*argv, *nodes],
        cwd=ROOT,
        env=_child_env(binary),
        capture_output=True,
        text=True,
        timeout=CHILD_TIMEOUT_SECONDS,
        check=False,
    )
    return done.returncode, done.stdout + done.stderr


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
def test_rw26_a_the_selector_deselects_the_pending_tests(request):
    """RW26 (a) — 선택기는 `rust_pending.txt` 의 시험을 skip 이 아니라 deselect 로 빼고 요약에
    그 수를 적는다. m5q 의 여섯은 모두 PR6 몫이라 아무 워커도 띄우지 않고 끝난다(종료 5 ·
    0 passed)."""
    binary = rust_tool.release_binary(request)
    path = "tests/test_e2e_worker_m5q.py"
    pending = [n for n in conftest.rust_pending() if n.startswith(f"{path}::")]
    code, output = _run_child([path], binary)
    assert code == 5 and _summary(output) == (0, len(pending), 0), output[-4000:]
    assert f"{len(pending)} deselected" in output and "skipped" not in output, output[-4000:]


@pytest.mark.slow
def test_rw26_d_the_knob_build_reads_the_knob_and_the_release_build_does_not(request):
    """RW26 (d) · RW9 (e) — knob 빌드는 `RCM_TEST_LOG_BATCH_BYTES` 를 읽고(그 글자가 바이트에 있다)
    릴리스 바이너리에는 `RCM_TEST_` 가 없다. RL18 이 그 빌드로 도는 것은 위 매트릭스가 본다."""
    rust_tool._mark_slow(request)
    knob = conftest.rust_knob_binary()
    assert KNOB_ENV.encode() in knob.read_bytes()
    release = rust_tool.release_binary(request)
    assert b"RCM_TEST_" not in release.read_bytes()
