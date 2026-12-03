"""M11 PR4 e2e — 진짜 `rcm serve` + 진짜 Rust 워커(`rcmw`), 한 머신의 두 프로세스(명세 §7.3).

PR2 의 `tests/test_e2e_tree_cache_m11.py` 와 같은 하네스(세어 주는 중계 · 작업 폴더를
`hashes` 로 내는 잡)를 쓴다. 다른 것은 워커가 Rust 라는 것뿐이다. 워커 설정은 기본값(캐시 켜짐,
4 GiB)이다.

- SH56: 기본 설정의 Rust 워커가 SH24 와 같은 두 잡을 집는다 — 같은 바이트 상한을 지키고
  워크스페이스의 sha256 · 실행 비트 · 링크가 작업 폴더와 같다
- SH57: 파이썬 워커가 채운 `tree-cache/` 를 그대로 두고 같은 `data_dir` 의 워커를 Rust 로 바꿔 같은
  트리를 돈다 — Rust 가 그 캐시를 쓴다(공용 벡터 · 잘못된 manifest 는 `cargo test` 가 잠근다)
- SH92: Rust 워커가 쓰는 캐시의 blob 하나를 비트 하나 바꿔 두면 다시 받고 캐시도 고쳐진다
- SH49 · SH79 의 Rust 짝: `tree_blobs` 를 말하지 않는 서버에는 `…/manifest` 를 부르지 않는다
- SH58(받는 도중 `kill -9`)은 live lane 이다 — `scripts/acceptance/` 가 아니라 메인 세션의 몫이다
"""

from __future__ import annotations

import hashlib
import json
import os
import signal
import stat

import pytest

import rust_tool
from test_e2e_tree_cache_m11 import Lab, blob_files, populate
from test_e2e_worker import WORKER_BINARY_ENV, WORKER_IMPL_ENV, WorkerProc

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)


@pytest.fixture
def rust_lab(tmp_path, monkeypatch, request):
    """Rust 워커로 뜬 `Lab`. `rcm worker` 가 `rcmw` 를 exec 한다(`check_real_worker` 가 그 pid 의
    실행 파일이 이 바이너리인지 본다 — 조용히 파이썬으로 물러나 통과하지 못한다)."""
    binary = rust_tool.release_binary(request)
    monkeypatch.setenv(WORKER_IMPL_ENV, "rust")
    monkeypatch.setenv(WORKER_BINARY_ENV, str(binary))
    made: list[Lab] = []

    def make(**kw) -> Lab:
        lab = Lab(tmp_path, **kw)
        made.append(lab)
        return lab

    yield make
    for lab in made:
        lab.teardown()


def sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_sh56_the_rust_worker_downloads_a_manifest_the_second_time_and_only_the_changed_file(
    rust_lab,
):
    # SH56 — SH24 와 같은 두 잡: 같은 트리의 둘째 잡은 manifest + 1 KiB 이하, 파일 하나만 바뀐
    # 잡은 그 파일 크기를 더한 값 이하이고 워크스페이스의 모든 파일의 sha256 이 같다
    lab = rust_lab()
    big = populate(lab)
    first = lab.run()
    assert lab.listed(first) == lab.expected()
    assert lab.proxy.body_bytes(first) >= len(big)  # 빈 캐시는 모자란 것을 다 받는다
    assert "GET tree" not in lab.proxy.paths(first), lab.proxy.paths(first)
    assert stat.S_IMODE(lab.cache_dir.stat().st_mode) == 0o700
    assert all(stat.S_IMODE(p.stat().st_mode) == 0o600 for p in blob_files(lab.cache_dir))

    second = lab.run()
    assert lab.listed(second) == lab.expected()
    manifest = next(r for r in lab.proxy.for_job(second) if r.path.endswith("/manifest"))
    assert lab.proxy.body_bytes(second) <= manifest.resp_bytes + 1024, lab.proxy.paths(second)
    assert "GET tree" not in lab.proxy.paths(second) and "POST blobs" not in lab.proxy.paths(second)

    changed = os.urandom(300)
    (lab.tree / "data" / "notes.txt").write_bytes(changed)
    third = lab.run()
    assert lab.listed(third) == lab.expected()
    manifest = next(r for r in lab.proxy.for_job(third) if r.path.endswith("/manifest"))
    assert lab.proxy.body_bytes(third) <= manifest.resp_bytes + len(changed) + 1024, (
        lab.proxy.paths(third)
    )


def test_sh56_fifteen_hundred_files_are_asked_for_512_at_a_time_by_the_rust_worker(rust_lab):
    # SH65 의 Rust 짝 — 요청 하나의 해시는 512개 이하다
    lab = rust_lab()
    many = lab.tree / "many"
    many.mkdir()
    for i in range(1500):
        (many / f"f{i:04d}.txt").write_text(f"file number {i}\n" * 3)
    job = lab.run()
    assert lab.listed(job) == lab.expected()
    asks = [json.loads(r.req_body)["sha256"] for r in lab.proxy.for_job(job)
            if r.path.endswith("/blobs")]  # fmt: skip
    assert len(asks) >= 3, lab.proxy.paths(job)
    assert all(len(a) <= 512 for a in asks)
    assert sum(len(a) for a in asks) >= 1500


def test_sh56_a_server_that_does_not_offer_blobs_is_never_asked_for_a_manifest_by_rust(rust_lab):
    # SH49 의 Rust 짝 — 등록 응답에서 `tree_blobs` 를 뺀 중계(옛 판 대역): 지금의 `GET …/tree`
    lab = rust_lab(strip="tree_blobs")
    populate(lab)
    job = lab.run()
    assert lab.listed(job) == lab.expected()
    assert lab.proxy.paths(job).count("GET tree") == 1
    assert "GET manifest" not in lab.proxy.paths(job) and "POST blobs" not in lab.proxy.paths(job)


def test_sh56_a_token_scope_server_is_not_asked_for_a_manifest_by_rust(rust_lab):
    # SH79 의 Rust 짝 — `tree_blobs` 가 false 이면 `GET …/tree` 이고 캐시에 blob 이 없다
    lab = rust_lab(scope="token")
    populate(lab)
    job = lab.run()
    assert lab.listed(job) == lab.expected()
    assert lab.proxy.paths(job).count("GET tree") == 1
    assert "GET manifest" not in lab.proxy.paths(job) and "POST blobs" not in lab.proxy.paths(job)
    assert blob_files(lab.cache_dir) == []


def test_sh57_the_rust_worker_uses_the_cache_the_python_worker_filled(
    tmp_path, monkeypatch, request
):
    # SH57 — 파이썬 워커가 채운 `tree-cache/` 를 그대로 두고 같은 data_dir · 같은 토큰의 워커를
    # Rust 로 바꾼다. 둘째 잡은 manifest 뿐이다(받은 blob 0개)
    binary = rust_tool.release_binary(request)
    monkeypatch.delenv(WORKER_IMPL_ENV, raising=False)  # 첫 워커는 파이썬이다
    monkeypatch.delenv(WORKER_BINARY_ENV, raising=False)
    lab = Lab(tmp_path)
    try:
        populate(lab)
        first = lab.run()
        assert lab.listed(first) == lab.expected()
        held = {p.name for p in blob_files(lab.cache_dir)}
        assert held and lab.worker.env.get(WORKER_IMPL_ENV) != "rust"
        lab.worker.signal(signal.SIGTERM)
        lab.worker.wait_exit(30)

        rust = WorkerProc(
            lab.stack.server,
            lab.stack.worker_token,
            lab.stack.worker_data,
            tmp_path / "worker-rust.log",
        )
        rust.argv[rust.argv.index("--server") + 1] = lab.proxy.url
        rust.env[WORKER_IMPL_ENV] = "rust"
        rust.env[WORKER_BINARY_ENV] = str(binary)
        lab.stack.workers.append(rust)
        rust.start(lab.stack.client_token)  # `check_real_worker` — 정말 `rcmw` 다

        second = lab.run()
        assert lab.listed(second) == lab.expected()
        manifest = next(r for r in lab.proxy.for_job(second) if r.path.endswith("/manifest"))
        assert lab.proxy.body_bytes(second) <= manifest.resp_bytes + 1024, lab.proxy.paths(second)
        assert "GET tree" not in lab.proxy.paths(second) and "POST blobs" not in lab.proxy.paths(
            second
        )
        assert {p.name for p in blob_files(lab.cache_dir)} == held
    finally:
        lab.teardown()


def test_sh92_a_blob_flipped_in_the_rust_workers_cache_is_fetched_again_and_the_cache_mends(
    rust_lab,
):
    # SH92 — 캐시에서 워크스페이스로 복사하면서 sha256 을 다시 본다. 다르면 그 blob 을 지우고 한 번
    # 다시 받는다. 워크스페이스는 manifest 와 같고 캐시 파일의 sha256 은 이름과 같다
    lab = rust_lab()
    big = populate(lab)
    first = lab.run()
    assert lab.listed(first) == lab.expected()
    victim = sha(big)
    path = next(p for p in blob_files(lab.cache_dir) if p.name == victim)
    raw = bytearray(path.read_bytes())
    raw[len(raw) // 2] ^= 0x01
    path.write_bytes(bytes(raw))
    second = lab.run()
    assert lab.listed(second) == lab.expected()
    asked = [json.loads(r.req_body)["sha256"] for r in lab.proxy.for_job(second)
             if r.path.endswith("/blobs")]  # fmt: skip
    assert asked == [[victim]]
    assert sha(path.read_bytes()) == victim  # 캐시도 고쳐졌다
    assert "GET tree" not in lab.proxy.paths(second)
