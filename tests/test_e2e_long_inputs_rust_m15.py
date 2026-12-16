"""M15 PR1 e2e(Rust) — RQ59: Rust 워커(`rcmw`)가 astral 문자가 든 4096 글자 입력을 바이트까지 같게
받는다(`tests/test_e2e_long_inputs_m15.py` 의 RQ58 과 같은 값 · 같은 프리셋).

서버가 받은 값으로 단언하므로 `RUST_REPLACED` · `tests/rust_pending.txt` 에는 줄을 더하지 않는다.
"""

from __future__ import annotations

import pytest

import rust_tool
from test_e2e_long_inputs_m15 import LongLab, mixed, printed
from test_e2e_worker import WORKER_BINARY_ENV, WORKER_IMPL_ENV

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)


@pytest.fixture
def rust_lab(tmp_path, monkeypatch, request):
    """Rust 워커로 뜬 `LongLab`. 워커 명령이 `rcmw` 를 exec 한다(`check_real_worker` 가 그 pid 의
    실행 파일이 이 바이너리인지 본다 — 조용히 파이썬으로 물러나 통과하지 못한다)."""
    binary = rust_tool.release_binary(request)
    monkeypatch.setenv(WORKER_IMPL_ENV, "rust")
    monkeypatch.setenv(WORKER_BINARY_ENV, str(binary))
    made: list[LongLab] = []

    def make() -> LongLab:
        lab = LongLab(tmp_path / "rust", worker=True)
        made.append(lab)
        return lab

    yield make
    for lab in made:
        lab.teardown()


@pytest.mark.slow
def test_rq59_rust_worker_gets_the_same_bytes_with_astral_characters(rust_lab):
    value = mixed(4096)
    assert len(value) == 4096 and len(value.encode()) > 4096
    lab = rust_lab()
    sub = lab.submit("pw", chunks=value)
    done = lab.stack.wait_terminal(int(sub["job_id"]), 60)
    assert done["state"] == "succeeded", done
    printed(lab.log(int(sub["job_id"])), value)
