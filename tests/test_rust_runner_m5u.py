"""Rust 러너 · 도구 찾기의 cargo 시험이 돌고 통과했는지 본다.

M5u PR3 · RW6 · RW7 · RW8 · RW9 · RW27 · RW28. cargo 시험은 시나리오 추적에 잡히지 않는다
(m5u F35). 그래서 RW 행마다 이 래퍼가 `cargo test --locked -- <이름 접두>` 를 돌리고
「N passed」 가 기대 수 이상인지 단언한다(§7.2). 0 은 실패다 — 필터가 아무것도 고르지 않은
것이나 시험 하나가 `#[ignore]` 로 빠진 것을 통과로 세지 않는다.

대응하는 Python 시험은 `tests/test_job_supervisor_m5tb.py` 의 러너 시험과
`tests/test_runner.py` · `tests/test_requires_m5l.py` 다. 그 파일들은 한 줄도 바꾸지
않는다(RW28). 러너가 감싸는 감독자는 같은 바이너리의 `rcmw supervise` 이고, cargo 시험이 그
바이너리를 따로 빌드한다(`runner::tests::rcmw`).
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

import rust_tool

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

ROOT = Path(__file__).resolve().parents[1]


def ran(request, prefix: str, expected: int) -> None:
    passed, output = rust_tool.cargo_test(prefix, request)
    assert passed >= expected, f"{prefix}: {passed} passed, expected {expected}\n{output[-3000:]}"


@pytest.mark.slow
def test_rw7_the_job_process_starts_in_the_state_python_gives_it(request):
    """RW7 — env 는 `build_env` 그대로(순서 · 벡터), 토큰 · 워커 env 0, cwd 는
    워크스페이스, 새 세션 · 새 그룹의 리더, stdin `/dev/null`, stdout · stderr 한 파이프,
    3번 이상 fd 0, 무시 · 막힌 신호 0."""
    ran(request, "runner::tests::rw7_", 5)


@pytest.mark.slow
def test_rw8_the_exit_rules_codes_signals_and_clocks_are_pythons(request):
    """RW8 — 벡터 `exit_rules` · `error_class`, 종료 코드 · 음수 신호, 벽시계 시간초과와
    단조 SIGKILL, 취소 · 멈춤(멈춤이 이김), 첫 점검은 곧바로, 준비 중 플래그는 띄우지 않음,
    파이프를 쥔 손자를 기다리지 않음, 개행 없는 출력 뒤 멈춘 잡도 시간초과로 끝나고 그 부분
    줄이 로그 · 관찰자에 닿음((c)), 시작 실패 코드, `argv[0]` 찾기, `requires` 판정
    (RL34 · RL41 · RL43)."""
    ran(request, "runner::tests::rw8_", 13)


@pytest.mark.slow
def test_rw9_the_runner_passes_bytes_and_cuts_long_lines_like_python(request):
    """RW9 — 바이트 그대로(잘못된 UTF-8 · NUL · `\\r`), 마지막 줄에 `\\n`, 64 KiB 넘는
    개행 없는 줄은 EOF 를 기다리지 않고 흘림, 마스킹은 로그와 관찰자 앞."""
    ran(request, "runner::tests::rw9_", 3)


@pytest.mark.slow
def test_rw6_the_runner_side_of_the_supervisor_is_pythons(request):
    """RW6 (b) · 러너 쪽 — 표식 잡만 `rcmw supervise` 로 감쌈, 감독자를 지나도 종료 코드 ·
    시작 실패 코드가 같음, 죽은 감독자의 그룹을 러너가 거둠(첫 SIGTERM + grace), 틀린
    부모의 표지와 플래그, 관찰자 실패(RL43 · RL49 · RL51 · RL52). 띄울 때 사라진
    감독자는 명령이 아니라 깨진 설치이고, 시험이 띄우는 감독자는 다른 시험 프로세스의
    빌드에 안 바뀜(P2-3)."""
    ran(request, "runner::tests::rw6_", 14)


@pytest.mark.slow
def test_p1_a_job_log_that_cannot_be_written_fails_the_job(request):
    """P6-1 P1 — 잡 로그(펌프의 줄 · `requires` 판정 줄)를 쓰지 못하면 Python 처럼 그룹을
    끝내고(띄운 뒤) 실패로 올린다. 삼키면 디스크가 차도 잡이 succeeded 로 끝난다."""
    ran(request, "runner::tests::p1_", 2)


@pytest.mark.slow
def test_l7_safe_error_keeps_a_bare_slash(request):
    """P6-1 LOW L7 — `safe_error` 는 Python `_PATH_RE`(`/[^\\s'"]+`)처럼 `/` 뒤에 한 글자
    이상일 때만 `<path>` 로 바꾼다."""
    ran(request, "runner::tests::l7_", 1)


@pytest.mark.slow
def test_l8_the_xcode_select_answer_is_stripped_like_python(request):
    """P6-1 LOW L8 — `xcode-select -p` 의 답은 Python `bytes.strip()` 처럼 ASCII 공백
    여섯(`\\x0b` 포함)을 벗기고 본다."""
    ran(request, "tools::tests::l8_", 1)


@pytest.mark.slow
def test_rw28_tool_lookup_and_the_clt_shim_rule_match_the_vectors(request):
    """RW28 — 벡터 `find_tool` · `missing_tools` · `clt_shim`(60초 캐시 포함)을 Rust 가
    같은 답으로 먹는다. 서버 · `rcm check` · doctor 는 Python 판 그대로다(결정 380)."""
    ran(request, "tools::tests::rw28_", 4)


# ── RW27: 이 PR 의 Rust 변이(§7.5) ─────────────────────────────────────────────

#: §7.5 의 러너 19 가운데 PR3 몫. `supervisor-not-isolated` 는 n/a 다 — Rust 감독자는
#: 인터프리터가 아니다. 그 자리에 `rs-supervisor-env-leaks` 를 단다
RUNNER = (
    "requires-check-skipped requires-path-server-cwd requires-cancel-ignored "
    "popen-check-only-with-requires m5tb-first-check-waits-a-second runner-grace-wall-clock "
    "m5tb-no-supervisor-wrap reap-grace-from-leader-end m5tb-no-s7-reap "
    "supervisor-not-started-beats-the-flag requires-early-stop-group-unknown "
    "requires-early-cancel-group-unknown supervisor-permission-denied-unmapped "
    "runner-spawned-error-escapes runner-abandon-leaves-group popen-error-not-launch-failed "
    "spawned-error-not-logged runner-long-line-never-cut"
).split()
#: §7.5 의 세션 · 신원 · 디스크 파일 24
SESSION = (
    "adopt-foreign-session orphan-kill-no-lstart ps-lstart-locale m5tb-no-previous-sessions "
    "m5tb-leaderless-group-confirmed m5tb-sweep-deletes-locked orphan-broken-proc-confirmed "
    "orphan-unreadable-proc-confirmed unconfirmed-group-folder-dropped session-list-uncapped "
    "json-not-synced-before-rename json-folder-not-synced failed-save-leaves-temp "
    "dir-sync-error-swallowed outbox-save-out-of-order unreadable-outbox-silent "
    "outbox-save-failure-silent readable-outbox-set-aside long-line-cut-mid-line "
    "long-line-never-cut long-line-read-past-the-limit chunk-end-seen-after-read "
    "short-spool-read-sent log-chunk-splits-a-line"
).split()


def mutants() -> dict[str, dict[str, object]]:
    """`scripts/mutcheck.py` 의 `MUTANTS` 를 읽기만 한다(그 모듈을 불러오지 않는다)."""
    tree = ast.parse((ROOT / "scripts" / "mutcheck.py").read_text(encoding="utf-8"))
    out: dict[str, dict[str, object]] = {}
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "Mutant":
            kw: dict[str, object] = {}
            for k in node.keywords:
                try:
                    kw[str(k.arg)] = ast.literal_eval(k.value)
                except ValueError:  # `path=T + "…"` 처럼 이름을 쓰는 칸 — 여기서는 안 본다
                    continue
            out[str(kw["name"])] = kw
    return out


def test_rw27_every_python_runner_and_session_mutant_has_its_rust_twin():
    """RW27 — §7.5 의 PR3 몫 43개(러너 18 + `rs-supervisor-env-leaks` + 세션 24)가
    `MUTANTS` 에 있고, 그 Python 짝도 있으며, 닻이 그 파일에 정확히 한 번 맞는다(옮겨진
    줄은 `pattern not found` 다)."""
    table = mutants()
    want = [f"rs-{n}" for n in RUNNER + SESSION] + ["rs-supervisor-env-leaks"]
    assert len(want) == 43
    missing = [n for n in want if n not in table]
    assert missing == [], missing
    assert [n for n in RUNNER + SESSION if n not in table] == []
    for name in want:
        m = table[name]
        text = (ROOT / str(m["path"])).read_text(encoding="utf-8")
        assert text.count(str(m["old"])) == 1, name
        assert str(m["path"]).startswith("rust/rcmw/src/"), name
