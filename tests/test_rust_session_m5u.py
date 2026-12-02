"""Rust 세션 폴더 · 보고 큐 · 신원 · 로그 조각의 cargo 시험이 돌고 통과했는지 본다.

M5u PR3 · RW1 · RW2 · RW3 · RW9 · RW31. 래퍼 규칙은 `tests/test_rust_runner_m5u.py` 와
같다(§7.2 — 접두어마다 「N passed」 ≥ 그 접두어의 기대 수, 합이 아니다).

여기에는 두 구현이 한 폴더를 함께 보는 시험이 더 있다. 하나는 락이다 — Python 의
`fcntl.flock` 과 Rust 의 `libc::flock` 이 서로 보인다(RW2 (a)). 다른 하나는 디스크
파일이다 — Rust 가 쓴 `outbox.json` 을 Python `JobOutbox.load` 가 같은 뜻으로 읽고,
Python 이 다시 쓰면 같은 바이트다(RW3). 반대 방향(Python 이 쓴 폴더를 Rust 가 읽음)은
디스크 골든 `tests/golden/worker/disk/` 를 cargo 시험이 먹는다.
"""

from __future__ import annotations

import fcntl
import os
import subprocess
import sys
import time

import pytest

import rust_tool
from remote_ci_monitor import remote_worker as rw

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)


def ran(request, expected: dict[str, int]) -> None:
    """접두어마다 그 기대 수 이상이 돌고 통과했다. 합으로 세면 한 접두어가 모자라고 다른 접두어가
    넘칠 때 지나간다(변이 `rs-session-cargo-test-dropped`)."""
    for prefix, want in expected.items():
        passed, output = rust_tool.cargo_test(prefix, request)
        assert passed >= want, f"{prefix}: {passed} passed, expected {want}\n{output[-3000:]}"


@pytest.mark.slow
def test_rw1_rw31_process_identity_matches_the_vector_and_the_live_process(request):
    """RW1 · RW31 — 벡터 `ident`(stat 의 마지막 `)` · lstart 의 한 자리 날짜 ·
    `_start_valid`), C 로케일 · UTC 의 `ps`, 같은 시작 문자열은 같은 프로세스(Python 과
    같은 한계), 재사용 pid 는 손대지 않음, 「모름」(못 읽는 · 깨진 proc.json, 리더 없는
    그룹, pgid 이상)은 신호 0(RL15 · RL31)."""
    ran(
        request,
        {
            "ident::tests::rw1_": 4,
            "ident::tests::rw31_": 1,
            "session::tests::rl15_": 3,  # TERM 을 무시하는 그룹에 SIGTERM → grace → SIGKILL
            # XR5 — 기록은 맞는데 지금의 `ps` 가 못 읽음(산 리더는 기다리지 않고 모름)
            "session::tests::rl31_": 4,
        },
    )


#: M5x 의 cargo 시험 수(§4.9 · 결정 442). OS 와 무관한 아홉 — XR2 · XR4 · XR9 · XR35 쌍둥이 ·
#: XR36 · XR37 쌍둥이 · XR38 셋(몫 하나 · 몫을 다 쓴 뒤 한 번 보기 · 재확인의 새 몫). macOS 에서만
#: 도는 여섯 — 실제 좀비 XR6 · XR11 · XR12 · XR31 · XR35 · XR37. cargo 가 있는 비 macOS 머신에서는
#: `#[cfg(target_os = "macos")]` 시험이 컴파일되지 않아 통과 수에 들지 않는다(F36)
XR_CARGO_TESTS = 9 + (6 if sys.platform == "darwin" else 0)


@pytest.mark.slow
def test_xr2_xr4_xr9_the_rust_orphan_check_waits_for_a_group_that_just_ended(request):
    """M5x PR1 — Rust 고아 판정의 세 창(docs/m5x-workplan.md §4.1 · §4.2 · §4.10)과 등록 전
    판정의 기다림 몫(§4.11). 창 (a) 신원 읽기 사이에 리더가 끝남, (b) 좀비 리더와 EPERM,
    (c) 리더는 거둬졌고 좀비 · 끝나 가는 멤버만 남음. 확인됨은 ESRCH 를 본 뒤에만이고 산 그룹에는
    신호가 없다. 등록 전 판정은 몫 하나(2 초)를 나눠 쓰고 재확인은 새 몫을 받는다."""
    # XR2 XR4 XR6 XR9 XR11 XR12 XR31 XR35 XR36 XR37 XR38
    # XR30 — 접두어 잠금: 새 cargo 시험 하나가 빠지거나 이름이 바뀌면 통과 수가 모자라 빨갛다
    ran(request, {"session::tests::xr": XR_CARGO_TESTS})


@pytest.mark.slow
def test_rw2_session_locks_owners_and_the_sweep(request):
    """RW2 — `flock` 은 다른 프로세스가 쥐면 못 잡고 그 프로세스가 죽으면 풀린다, 락 fd 는
    close-on-exec, 주인 해시는 벡터 `owner_sha` 와 같고 남의 · 주인 없는 폴더는 잠그지도
    판정하지도 않는다, 청소는 오래되고 잠글 수 있는 폴더만(RL38)."""
    ran(
        request,
        {
            "session::tests::rw2_": 4,
            "session::tests::rl38_": 3,
            "outbox::tests::rw2_b_": 2,  # `stream.log` · `outbox.json` 의 fd 도 close-on-exec
        },
    )


@pytest.mark.slow
def test_rw3_disk_queue_and_session_files_are_pythons_bytes(request):
    """RW3 — Python `json.dumps(sort_keys=True)` 의 바이트(실수 · `\\uXXXX`), 디스크
    골든을 읽고 같은 바이트로 다시 씀, fsync → rename → 폴더 fsync, 실패는 한 번 말하고
    임시 파일 0, 옛 스냅숏이 새 것을 덮지 않음, 못 읽는 죽은 세션 큐는
    `unreadable-<D>-<id>/` 로, 등록 목록은 오래된 것부터 64개(RL14 · RL44 · GAP1)."""
    ran(
        request,
        {
            "outbox::tests::rw3_": 9,
            "outbox::tests::rl14_": 1,
            "session::tests::rw3_": 5,
            "session::tests::rl14_": 1,
            "session::tests::rl44_": 1,
            "session::tests::gap1_": 1,
        },
    )


@pytest.mark.slow
def test_g1_a_dead_session_that_cannot_be_read_is_never_confirmed(request):
    """P6-1 G1 — 죽은 세션의 `jobs/` 를 못 읽거나 항목 하나가 오류면 빈 판정(「확인됨」)이
    아니라 시작이 멈춘다(Python 의 `iterdir` 예외). u64 로 못 읽는 숫자 이름의 잡 폴더는 그
    세션을 「모름」으로 둔다(지우지 않고 previous 에 싣지 않는다)."""
    ran(request, {"session::tests::g1_": 3})


@pytest.mark.slow
def test_g2_an_owner_file_that_cannot_be_written_stops_the_start(request):
    """P6-1 G2 — 시작 때 `owner.json` 을 못 쓰면 시작이 멈춘다(Python 의 `_save_json` 예외).
    로그 한 줄로 삼키고 이어 가면 크래시 뒤 다음 시작이 그 폴더를 남의 것으로 본다."""
    ran(request, {"session::tests::g2_": 1})


@pytest.mark.slow
def test_p2_json_that_python_refuses_is_refused_not_a_crash(request):
    """P6-1 P2 — 깊은 `[` · `{` 중첩(100000)은 스택 넘침이 아니라 받지 않는 글이다(중첩 상한
    `MAX_DEPTH`). `1e999` 는 무한, 4300 자리를 넘는 정수와 잘린 `\\u12` 는 Python 처럼
    거절한다. `judge_orphan` 은 모름, `JobOutbox.load` 는 None."""
    ran(request, {"outbox::tests::p2_": 2, "session::tests::p2_": 1})


@pytest.mark.slow
def test_l2_ok_at_refuses_what_fromisoformat_refuses(request):
    """P6-1 LOW L2 — `parse_iso` 는 Python `datetime.fromisoformat` 이 거절하는 글(오프셋
    뒤 군더더기 · 부호 붙은 분 · 없는 날짜 · 24시간 오프셋)을 거절하고, 그러면 `ok_at` 은
    lock 의 mtime 으로 물러난다."""
    ran(request, {"session::tests::l2_": 1})


@pytest.mark.slow
def test_l3_strerror_is_thread_safe_and_pythons_text(request):
    """P6-1 LOW L3 — `strerror` 는 `strerror_r` 로 제 버퍼에 받는다(레인 · 보고 스레드가
    함께 부른다). 글은 Python `os.strerror` 와 같다(모르는 errno 도)."""
    ran(request, {"outbox::tests::l3_": 1})


@pytest.mark.slow
def test_l6_many_json_keys_keep_pythons_dict_meaning(request):
    """P6-1 LOW L6 — 같은 키 검사는 키 → 자리 표로 한다(키 수의 제곱이 아니다). 키가 5만
    개여도 키는 처음 나온 자리, 값은 마지막 것(Python `dict`)."""
    ran(request, {"outbox::tests::l6_": 1})


@pytest.mark.slow
def test_rw9_log_pieces_match_the_vector_and_end_at_a_line_end(request):
    """RW9 — 벡터 `chunk` · `constants`, 읽기 전에 본 「끝남」, 상한에서 자름, 죽은
    세션의 꼬리, 스풀이 `written` 보다 짧으면 못 읽음, 쓰지 못한 스풀은 깨짐이고 계속
    센다."""
    ran(request, {"chunk::tests::rw9_": 6, "outbox::tests::rw9_": 2})


# ── 두 구현이 한 폴더를 함께 본다 ──────────────────────────────────────────────


def _cargo(test: str, **extra: str) -> subprocess.CompletedProcess:
    env = {**os.environ, "CARGO_TARGET_DIR": str(rust_tool.target_dir()), **extra}
    return subprocess.run(
        [rust_tool.CARGO, "test", "--locked", "--", test],
        cwd=rust_tool.RUST_DIR,
        env=env,
        capture_output=True,
        text=True,
        timeout=rust_tool.CARGO_TIMEOUT_SECONDS,
        check=False,
    )


@pytest.mark.slow
def test_rw2_a_python_flock_and_the_rust_flock_see_each_other(request, tmp_path):
    """RW2 (a) — Python 워커 A 가 쥔 `lock` 을 Rust 가 잡지 못하고, Rust 가 쥔 `lock` 을
    Python 이 잡지 못한다. POSIX 레코드 락이면 서로 안 보여 산 세션을 죽은 것으로 읽는다."""
    seen = "session::tests::rw2_a_python_held_lock_is_seen"
    rust_tool.cargo_test(seen, request)  # 시험 바이너리를 빌드한다
    held = tmp_path / "python.lock"
    fd = os.open(held, os.O_RDWR | os.O_CREAT, 0o600)
    try:
        fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        done = _cargo(seen, RCM_TEST_PY_LOCK=str(held))
    finally:
        os.close(fd)
    assert rust_tool.passed_count(done.stdout + done.stderr) == 1, done.stdout[-3000:]

    rust = tmp_path / "rust.lock"
    env = {
        **os.environ,
        "CARGO_TARGET_DIR": str(rust_tool.target_dir()),
        "RCM_TEST_RUST_LOCK": str(rust),
    }
    proc = subprocess.Popen(
        [rust_tool.CARGO, "test", "--locked", "--", "session::tests::rw2_a_rust_held_lock_waits"],
        cwd=rust_tool.RUST_DIR,
        env=env,
        stdout=subprocess.PIPE,
        stderr=subprocess.STDOUT,
        text=True,
    )
    try:
        deadline = time.monotonic() + 60
        while not rust.with_suffix(".held").exists():
            assert proc.poll() is None, "the Rust side ended before it held the lock"
            assert time.monotonic() < deadline, "the Rust side never held the lock"
            time.sleep(0.02)
        fd = os.open(rust, os.O_RDWR)
        try:
            with pytest.raises(BlockingIOError):
                fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
        finally:
            os.close(fd)
        rust.with_suffix(".go").write_text("", encoding="utf-8")
        out, _ = proc.communicate(timeout=60)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert rust_tool.passed_count(out) == 1, out[-3000:]
    # 놓은 뒤에는 Python 이 잡는다
    assert rw.try_lock(rust) is not None


@pytest.mark.slow
def test_rw3_python_reads_the_queue_rust_wrote_and_writes_the_same_bytes(request, tmp_path):
    """RW3 (Rust 가 쓰고 Python 이 읽는 방향) — Rust 가 쓴 `outbox.json`(비 ASCII summary ·
    실수 `ended_at` · finish · acked)을 Python `JobOutbox.load` 가 같은 값으로 읽고, Python
    이 다시 저장하면 같은 바이트다."""
    folder = tmp_path / "jobs" / "7"
    wrote = "outbox::tests::rw3_writes_a_queue_for_python"
    rust_tool.cargo_test(wrote, request)  # 시험 바이너리를 빌드한다
    done = _cargo(wrote, RCM_TEST_OUTBOX_DIR=str(folder))
    assert rust_tool.passed_count(done.stdout + done.stderr) == 1, done.stdout[-3000:]
    written = (folder / rw.OUTBOX_FILE).read_bytes()
    ob = rw.JobOutbox.load(folder)
    assert ob is not None
    assert (ob.acked, ob.length, ob.written, ob.broken) == (5, 10, 10, False)
    assert ob.ended_at == 1767571200.25
    assert ob.finish is not None and ob.finish["summary"] == "빌드 실패 — ☃"
    assert ob.finish["exit_code"] == -9 and ob.phase == "executing"
    assert ob.read(ob.acked, 100) == b"tail\n"
    ob.save()
    assert (folder / rw.OUTBOX_FILE).read_bytes() == written
