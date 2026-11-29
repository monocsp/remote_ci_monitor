"""기존 e2e 를 Rust 워커로 다시 돈다(M5u PR4 · RW26 · RW34 · §4.1 · §7.3).

워커 e2e 파일마다 자식 pytest 를 하나 띄운다. 자식의 env 에는 `RCM_WORKER_IMPLEMENTATION=rust` 와
`RCM_WORKER_RUST_BINARY=<릴리스 프로필 빌드>` 가 있어 `rcm worker` 가 `rcmw` 를 exec 한다(형태 A,
§4.4). 시험 함수 본문은 고치지 않는다 — 도우미만(`WorkerProc.start` · `kill` · `M5nWorker.kill` 의
실행 파일 확인, `panicked at` 0건, `WRAPPER` 한 줄). `tests/rust_pending.txt` 의 시험은 빼고
나머지는 모두 통과해야 한다. 빠진 수 · 통과 수는 자식 출력과 함께 단언 문구에 남는다.

`RUST_KNOB_TESTS` 의 시험만 `test-knobs` 빌드로 돈다(RL18 — 조각 200바이트). 릴리스 바이너리에는
`RCM_TEST_` 글자가 없고(`tests/test_rust_build_m5u.py`) knob 빌드에는 있다(여기서 본다).

자식 pytest 의 서버 · 워커는 `SessionProc` 라 `RCM_TEST_SESSION_PIDS` 기록을 그대로 물려받는다.
"""

from __future__ import annotations

import ast
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest

import rust_tool
from test_e2e_worker import WORKER_BINARY_ENV, WORKER_IMPL_ENV, check_real_worker

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

ROOT = Path(__file__).resolve().parents[1]
PENDING = ROOT / "tests" / "rust_pending.txt"
#: Rust 판으로 다시 도는 워커 e2e(RW26 (a)의 다섯 파일)
E2E_FILES = (
    "tests/test_e2e_worker.py",
    "tests/test_e2e_worker_grace_m5tb.py",
    "tests/test_e2e_worker_outbox_m5tb.py",
    "tests/test_e2e_m5n.py",
    "tests/test_e2e_worker_m5q.py",
)
#: `test-knobs` 빌드로 도는 시험(§4.1 — 지금은 RL18 하나)
RUST_KNOB_TESTS = frozenset(
    {
        "tests/test_e2e_worker_outbox_m5tb.py::"
        "test_rl18_a_b_c_a_release_secret_never_reaches_the_server_log",
    }
)
#: 자식 pytest 하나의 시한(초) — 파일 하나의 e2e 는 직렬이면 몇 분이다
CHILD_TIMEOUT_SECONDS = 1500
KNOB_ENV = "RCM_TEST_LOG_BATCH_BYTES"


def rust_pending(text: str | None = None) -> dict[str, str]:
    """`rust_pending.txt` 의 (노드, 까닭). 빈 줄과 `#` 로 시작하는 줄은 건너뛴다."""
    out: dict[str, str] = {}
    for raw in (PENDING.read_text(encoding="utf-8") if text is None else text).splitlines():
        line = raw.strip()
        if not line or line.startswith("#"):
            continue
        node, _, why = line.partition("#")
        out[node.strip()] = why.strip()
    return out


def _test_names(path: str) -> list[str]:
    """파일 맨 위의 `def test_…` 이름들(소스를 읽어서 — 수집하지 않는다)."""
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    return [
        n.name for n in tree.body if isinstance(n, ast.FunctionDef) and n.name.startswith("test_")
    ]


def test_rw26_the_pending_list_names_real_e2e_tests_with_a_reason():
    """RW26 — `rust_pending.txt` 의 노드는 다섯 파일의 실제 시험이고 까닭이 있다. 이름이 틀리면
    그 시험이 Rust 판에서 조용히 빠진 채 남는다."""
    pending = rust_pending()
    assert pending, "the list is empty — PR6 locks that, not PR4"
    real = {f"{path}::{name}" for path in E2E_FILES for name in _test_names(path)}
    assert sorted(set(pending) - real) == []
    assert [n for n, why in pending.items() if not why] == []
    assert sorted(RUST_KNOB_TESTS - real) == []
    assert RUST_KNOB_TESTS.isdisjoint(pending)


def test_rw26_the_pending_parser_skips_comments_and_keeps_the_reason():
    text = "# head\n\ntests/a.py::test_x  # PR5 git_ref\ntests/b.py::test_y#PR6\n"
    assert rust_pending(text) == {"tests/a.py::test_x": "PR5 git_ref", "tests/b.py::test_y": "PR6"}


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


def _child_env(binary: Path) -> dict[str, str]:
    env = dict(os.environ)
    env.pop("RCM_TEST_WORKER_IMPL", None)
    env.pop(KNOB_ENV, None)
    env[WORKER_IMPL_ENV] = "rust"
    env[WORKER_BINARY_ENV] = str(binary)
    return env


def _run_child(
    nodes: list[str], deselect: list[str], binary: Path, workers: int
) -> tuple[int, str]:
    # `-q` 는 pyproject 의 addopts 가 준다 — 하나 더 주면 요약 줄(「N passed」)이 사라진다
    argv = [sys.executable, "-m", "pytest", "-p", "no:randomly", "-p", "no:cacheprovider"]
    if workers > 1:
        argv += ["-n", str(workers)]
    for node in deselect:
        argv += ["--deselect", node]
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


def _passed(output: str) -> int:
    found = re.findall(r"(\d+) passed", output)
    return int(found[-1]) if found else 0


@pytest.mark.slow
@pytest.mark.parametrize("path", E2E_FILES)
def test_rw26_a_the_worker_e2e_passes_with_the_rust_worker(request, path):
    """RW26 (a) · RW34 — 시험 함수 본문 수정 0 으로 Rust 워커에서 통과한다. 빠지는 것은
    `rust_pending.txt` 와 `RUST_KNOB_TESTS` 뿐이다. 워커마다 실행 파일이 그 바이너리인지
    (`WorkerProc.start` · `kill`), 로그에 `panicked at` 이 없는지 도우미가 본다."""
    binary = rust_tool.release_binary(request)
    pending = rust_pending()
    names = _test_names(path)
    skipped = [
        f"{path}::{n}"
        for n in names
        if f"{path}::{n}" in pending or f"{path}::{n}" in RUST_KNOB_TESTS
    ]
    expected = len(names) - len(skipped)
    if expected == 0:
        pytest.skip(f"every test of {path} is pending in Rust: {[pending.get(s) for s in skipped]}")
    code, output = _run_child([path], skipped, binary, workers=2)
    summary = f"{path}: rust passed {_passed(output)} of {expected}, pending {len(skipped)}"
    assert code == 0 and _passed(output) == expected, f"{summary}\n{output[-6000:]}"


def _knob_binary(request) -> Path:
    """`cargo build --release --features test-knobs` 의 이 프로세스 몫(따로 둔 대상 폴더)."""
    rust_tool._mark_slow(request)
    target = rust_tool.target_dir()
    with rust_tool.build_lock():
        rust_tool._checked(
            (
                "build",
                "--release",
                "--locked",
                "--features",
                "test-knobs",
                "--target-dir",
                str(target / "rcm-knobs"),
            )
        )
        built = target / "rcm-knobs" / "release" / "rcmw"
        mine = target / "rcm-pytest-held-knobs" / str(os.getpid())
        mine.mkdir(parents=True, exist_ok=True)
        held = mine / "rcmw"
        held.unlink(missing_ok=True)
        try:
            os.link(built, held)
        except OSError:
            shutil.copy2(built, held)
    return held


@pytest.mark.slow
def test_rw26_d_rl18_the_knob_test_runs_on_the_test_knobs_build(request):
    """RW26 (d) · RW9 (e) — RL18 만 `test-knobs` 빌드로 돈다. 그 빌드는 `RCM_TEST_LOG_BATCH_BYTES`
    를 읽어 조각을 200바이트로 줄이고(`WRAPPER` 가 넘긴다), 비밀이 조각 경계를 넘어도 서버 로그 ·
    `rcm logs` 에 원문 0건이다."""
    binary = _knob_binary(request)
    assert KNOB_ENV.encode() in binary.read_bytes()
    release = rust_tool.release_binary(request)
    assert b"RCM_TEST_" not in release.read_bytes()
    nodes = sorted(RUST_KNOB_TESTS)
    code, output = _run_child(nodes, [], binary, workers=1)
    assert code == 0 and _passed(output) == len(nodes), output[-6000:]
