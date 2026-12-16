"""Rust 워커(`rcmw run`)의 cargo 시험이 돌고 통과했는지 보고, 바이너리를 앞단과 이어 돌린다.

M5u PR4 · RW10 · RW11 · RW12 · RW21 · RW23 · RW32 (d) · RW35 · RL13 · RL32. cargo 시험은 시나리오
추적에 잡히지 않는다(m5u F35). 그래서 RW 행마다 이 래퍼가 `cargo test --locked -- <이름 접두>`
를 돌리고 「N passed」 가 기대 수 이상인지 단언한다(§7.2). 0 은 실패다.

둘째 라운드부터 `rcmw run` 은 잡 고리까지 돈다: heartbeat(`seq` · `claims_settled`) · claim ·
스냅샷 받기와 tar.gz 거절 필터 · 러너 · 잡마다 보내는 스레드(응답 표) · finish · 감시 틱 · W4 표 ·
펜싱 · 죽은 세션 큐. 기존 e2e 를 Rust 로 다시 도는 매트릭스는 `tests/test_e2e_worker_impl_m5u.py`
다(RW26).
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import tempfile
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest

import rust_tool

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

ROOT = Path(__file__).resolve().parents[1]


def pr4_cargo_rl_rows(workplan: str) -> list[int]:
    """명세 §7.4 RL 대응표에서 Rust 칸이 cargo 로 시작하고 PR 칸이 PR4 인 행의 번호. 「e2e + cargo」
    행은 Python 이름(`test_rl3_…`)이 붙은 e2e 를 Rust 매트릭스가 다시 돌아 그 이름으로 추적된다."""
    section = workplan.split("### 7.4 ", 1)[1].split("### 7.5 ", 1)[0]
    rows = []
    for line in section.splitlines():
        cells = [c.strip() for c in line.strip().strip("|").split("|")]
        if len(cells) == 4 and re.fullmatch(r"RL\d+", cells[0]):
            if cells[2].startswith("cargo") and "PR4" in cells[3]:
                rows.append(int(cells[0][2:]))
    return rows


def cargo_test_names(root: Path) -> list[str]:
    """`rust/rcmw/src/*.rs` 의 `#[test]` 함수 이름(소스를 읽어서 — cargo 를 부르지 않는다)."""
    names = []
    for path in sorted((root / "rust" / "rcmw" / "src").glob("*.rs")):
        names += re.findall(r"#\[test\]\s*(?:#\[[^\]]*\]\s*)*fn ([a-z0-9_]+)\(", path.read_text())
    return names


def rl_rows_without_a_cargo_test(root: Path) -> list[int]:
    rows = pr4_cargo_rl_rows((root / "docs" / "m5u-workplan.md").read_text(encoding="utf-8"))
    names = cargo_test_names(root)
    return [n for n in rows if not any(re.search(rf"(?:^|_)rl{n}_", name) for name in names)]


def test_rw27_every_pr4_cargo_rl_row_has_a_cargo_test_named_after_it():
    """RW27 — §7.4 의 RL 대응표에서 PR4 의 cargo 행마다 이름에 그 RL ID(`rl12_…`)가 든 cargo 시험이
    있다. 이름이 없으면 그 행을 덮는 시험을 찾을 수 없다(시나리오 추적은 cargo 를 읽지 않는다)."""
    rows = pr4_cargo_rl_rows((ROOT / "docs" / "m5u-workplan.md").read_text(encoding="utf-8"))
    assert len(rows) >= 25, rows
    assert rl_rows_without_a_cargo_test(ROOT) == []


def ran(request, prefix: str, expected: int, windows: int | None = None) -> None:
    """`windows` 는 Windows 에서 그 접두사로 도는 시험 수다. `cfg(unix)` 시험(심볼릭 링크,
    `mkfifo`, `/bin/sh` 가짜 도구, `umask`)은 거기서 컴파일되지 않는다(M17 R3). 없으면 같다."""
    if windows is not None and sys.platform == "win32":
        expected = windows
    passed, output = rust_tool.cargo_test(prefix, request)
    assert passed >= expected, f"{prefix}: {passed} passed, expected {expected}\n{output[-3000:]}"


@pytest.mark.slow
def test_rw32_d_the_handoff_reader_refuses_what_it_does_not_know(request):
    """RW32 (d) · RW23 — 넘기기 문서의 키 목록이 벡터 `handoff_keys` 와 같고, 모르는 키 ·
    빠진 키 · 틀린 타입은 거절(조용히 무시 0), fd 는 읽고 닫는다. `{:?}` 에 토큰이 없다(P3
    1라운드 #6)."""
    ran(request, "handoff::tests::rw", 7, windows=6)


@pytest.mark.slow
def test_rw21_the_restart_is_the_handoff_argv_with_the_follow_env_dropped(request):
    """RW21 · 결정 393 — `restart.argv` 로 exec, env 에서 `drop_env` 를 지우고 `stamp_env` 에
    지금을 넣음(Python dict 갱신 순서), 300초 창은 Python `follow.restarted_at` 과 같음."""
    ran(request, "restart::tests::rw21_", 3)


@pytest.mark.slow
def test_rw12_the_http_client_opens_a_connection_per_request_and_never_follows(request):
    """RW12 (a)(b)(d) · RW11 — 요청마다 새 연결 + `Connection: close`, 본문은
    `Content-Length` 로(흐름도), 길이 · EOF · chunked 답, 짧은 답은 오류, 시한, 3xx 는 따르지
    않고 `Location` 으로 가는 연결 0. 길이 없는 2xx 가 상한을 넘으면 오류다(P3 1라운드 #8)."""
    ran(request, "http::tests::rw1", 9)


@pytest.mark.slow
def test_rw10_rw11_the_worker_client_speaks_pythons_wire(request):
    """RW10 · RW11 — JSON 본문이 Python `json.dumps` 바이트, 세션 id 32자 hex, 등록 키 순서
    + `worker_impl`(Q9 (a)), 오류의 상태 · 문장 · 본문, 2xx 인데 JSON 아님 → 502, 3xx 문장,
    닿지 않음 → 0, `?pool=` 인코딩, `https://` 는 클라이언트가 아님."""
    ran(request, "client::tests::rw", 7)


@pytest.mark.slow
def test_rw11_rl13_rl32_the_start_registration_is_pythons(request):
    """RW11 · RL13 · RL32 · RW35 — 벡터 `refused` 의 register 행(401 · 403 · 짝짓기 거절 ·
    `pool_mismatch` · `protocol_required` 3 · 펜싱 0 · 버전 409), 버전 409 에 따라가면
    `restart` exec(실패는 종료 1), 아니면 종료 2, 300초 창, 틀린 `server_version`, 닿지 않으면
    5초마다, 3xx 는 거절로 끝남."""
    ran(request, "worker::tests::rw11_", 3)
    ran(request, "worker::tests::rl13_", 2)
    ran(request, "worker::tests::rl32_", 3)
    ran(request, "worker::tests::rw21_", 1)


@pytest.mark.slow
def test_rw35_the_rust_worker_registers_with_worker_impl_rust(request):
    """RW35 (보내는 쪽, PR4) — Rust 워커의 등록 본문 끝에 `"worker_impl": "rust"`, 등록
    `version` 은 `rcmw --version`. 서버가 읽고 보이는 쪽은 PR7 이다."""
    ran(request, "worker::tests::rw35_", 1)
    ran(request, "client::tests::rw10_rl47_register_", 1)


@pytest.mark.slow
def test_rw16_the_snapshot_filter_is_the_python_data_filter(request):
    """RW16 — 벡터 `tar_filter` 를 Rust 가 같은 기대로 먹는다(절대 경로 · `..` · 바깥 링크 · 절대
    링크 · 장치 · FIFO · 링크를 지난 멤버), 모드는 `filter="data"`, 깨진 gz 는 닫힌 까닭, PAX 이름,
    realpath 는 posixpath. 거절이면 워크스페이스를 지우고 밖에 생긴 파일 0. 링크는 만들 때 쓰는
    이름으로 거르고(Python 3.14, P3 1라운드 #4) 하드 링크는 그 파일에 걸며, u64 를 넘는 크기는
    거절한다(#5). 폴더를 가리키는 하드 링크는 멤버 이름을 단 거절이고, 블록 올림이 u64 를 넘는
    건너뛰기 멤버는 깨진 아카이브다(P6 L5)."""
    ran(request, "tar::tests::rw16_", 10, windows=3)


@pytest.mark.slow
def test_rw12_b_rw16_b_the_snapshot_is_streamed_to_a_part_file(request):
    """RW12 (b) · RW16 (b) — 스냅샷은 `.part` 에 받아 길이를 본 뒤 바꾸고, 짧으면
    `snapshot_unreachable`(Python 과 같이 상태 0), 404 는 `snapshot_download_failed` + 상태, `.part`
    0. 거절된 스냅샷은 `snapshot_rejected` + `kind` + `member`."""
    ran(request, "tree::tests::rw", 3, windows=1)


@pytest.mark.slow
def test_rw11_rw14_rw15_the_report_sender_is_pythons(request):
    """RW11 · RW14 · RW15 · RW3 · RL16 · RL46 — 잡마다 보내는 스레드: phase → 로그(오프셋) → finish,
    `log_gap` 은 `expected_offset` 부터, 응답 표(5xx 백오프 · 4xx 버림 · `job_closed` 와 늦은 결과
    키 · `not_registered` 재등록 · `protocol_required` · 펜싱), 3xx 는 따르지 않고 물러섬, 펜싱되면
    좁은 확인 finish, 죽은 세션 큐는 D 로 재등록하지 않고 ok_at 을 올리지 않음, 끝난 지 300초 5xx 면
    finish 먼저, 연결 실패는 순서 유지, 이어 보내기는 오프셋 질의부터."""
    ran(request, "sender::tests::rw", 10)


@pytest.mark.slow
def test_rw5_rl1_rl26_the_self_stop_clock_is_pythons(request):
    """RW5 · RL1 · RL2 · RL26 · RL30 · RL33 · RL56 — 문턱 `G − (T_req + grace_J + 10)`, 연결 상한
    `L`, 표식 잡 grace 줄이기, `wgap = max(벽, 단조)`(잠듦 · 벽시계 뒤로), 일반 잡은 멈추지 않음.
    감시 틱 하나의 panic 은 「watchdog: panic」 한 줄이고 감시는 계속 돈다(P6 G1)."""
    ran(request, "watchdog::tests::rl", 5)
    ran(request, "worker::tests::rw5_", 3)


@pytest.mark.slow
def test_rw34_the_rust_worker_log_lines_are_the_log_contract(request):
    """RW34 — e2e 가 단언하는 워커 로그 줄을 Rust 가 벡터 `log_contract` 의 틀 그대로 찍는다:
    자기 멈춤 · 펜싱 · 따라가기 409 · 기동 줄(고리를 한 번 돌려 찍힌 줄) · 로그 재시도."""
    ran(request, "worker::tests::rw34_", 1)
    ran(request, "sender::tests::rw34_", 1)


@pytest.mark.slow
def test_rw4_an_irreversible_job_without_its_proc_record_never_starts(request):
    """RW4 (c)(d) — 표식 잡의 `proc.json` 을 쓸 수 없으면 띄우지 않고 `launch_failed` +
    `group_gone: true`(표지 파일 0), 일반 잡은 로그 한 줄 뒤 띄운다, 없는 argv[0] 은
    `launch_executable_missing` 이고 그 경로는 공개 요약이 아니라 잡 로그로만. 잡 고리의 panic 은
    `worker error: panic` 으로 닫히고 running 에서 빠지며, 레인 고리의 panic 은 종료 1, 음수 잡
    id 는 running 에 들지 않는다(P3 1라운드 #1 · #3 · #7). 그 잡을 닫는 길의 panic(머리말 ·
    finish 안 · 기록 뒤 · claim 답 읽기 전)도 잡을 running 에 남기지 않는다(P6 L1)."""
    ran(request, "worker::tests::rw4_", 16, windows=9)


@pytest.mark.slow
def test_rw10_rw13_rw15_the_worker_loop_runs_a_job(request):
    """RW10 · RW13 · RW15 · RW16 · RL25 · RL50 — 가짜 서버로 고리 전체: spec → whoami → register →
    claim → phase → tree → phase → log → finish(골든 순서), 거절된 스냅샷은 프로세스 없이 failed,
    옛 서버는 POST 없이 종료 3, 늦은 heartbeat 답은 취소 · 멈춤을 적용하지 않음(seq), W4 표(답의
    `closed_jobs` 포함), 펜싱된 heartbeat 은 종료 0, 등록하지 못한 시작은 세션 폴더를 남기지
    않음. heartbeat 한 회차 · 도우미의 panic 뒤에도 heartbeat 이 나가고(P6 G1), 따라가는 exec 전과
    세션 폴더를 준비하지 못한 시작에도 폴더가 남지 않으며(G2 · G3), 멈출 때 묶인 레인은 grace +
    10초까지만 기다린다(G5)."""
    ran(request, "worker::tests::rw10_rl14_", 1, windows=0)
    ran(request, "worker::tests::rw16_", 2)
    ran(request, "worker::tests::rw11_rl25_", 1)
    ran(request, "worker::tests::rw13_", 8, windows=6)
    ran(request, "worker::tests::rw15_", 3)
    ran(request, "worker::tests::rw25_", 3)
    ran(request, "worker::tests::rw23_", 1)


@pytest.mark.slow
def test_xr22_xr24_xr25_xr33_the_rust_lanes_spread_their_first_claims(request):
    """XR22 · XR24 · XR25 · XR33 (M5x PR2, docs/m5x-workplan.md §4.4 · §4.9) — 레인 1 은 첫 claim
    앞에서 기다리지 않고(순수 함수 · 고리), 레인 k ≥ 2 는 `r × CLAIM_MIN_INTERVAL` 을 기다린다.
    그 대기는 정지로 끊기고, 대기 중에 켜진 `paused` · 드레인이 풀릴 때까지 claim 하지 않는다.
    여섯은 모두 OS 와 무관해 기대 수를 플랫폼으로 나누지 않는다(결정 442)."""
    # XR30 — 새 cargo 시험 하나를 지우면 이 접두어 잠금이 빨갛다
    ran(request, "worker::tests::xr", 6)


# ── 바이너리를 앞단과 이어서 ──────────────────────────────────────────────────


class _Recorder(ThreadingHTTPServer):
    daemon_threads = True

    def __init__(self, status: int, answer: dict, by_path: dict | None = None):
        self.seen: list[tuple[str, str, dict, bytes]] = []
        self.status = status
        self.answer = answer
        #: 경로마다 다른 (상태, 본문) — 없으면 위의 둘
        self.by_path = by_path or {}
        super().__init__(("127.0.0.1", 0), _Handler)


class _Handler(BaseHTTPRequestHandler):
    def _any(self) -> None:
        n = int(self.headers.get("Content-Length") or 0)
        body = self.rfile.read(n) if n else b""
        srv: _Recorder = self.server  # type: ignore[assignment]
        srv.seen.append((self.command, self.path, dict(self.headers), body))
        status, answer = srv.by_path.get(self.path, (srv.status, srv.answer))
        data = json.dumps(answer).encode()
        self.send_response(status)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    do_GET = _any
    do_POST = _any

    def log_message(self, *_a) -> None:
        pass


@pytest.fixture
def recorder():
    servers: list[_Recorder] = []

    def make(status: int, answer: dict, by_path: dict | None = None) -> _Recorder:
        srv = _Recorder(status, answer, by_path)
        threading.Thread(target=srv.serve_forever, daemon=True).start()
        servers.append(srv)
        return srv

    yield make
    for srv in servers:
        srv.shutdown()
        srv.server_close()


def _clean_env(tmp_path: Path) -> dict[str, str]:
    env = {k: v for k, v in os.environ.items() if not k.startswith("RCM_")}
    env["XDG_CONFIG_HOME"] = str(tmp_path / "xdg")
    env["PYTHONPATH"] = str(ROOT / "src")
    return env


@pytest.mark.slow
@pytest.mark.skipif(
    sys.platform == "win32", reason="POSIX 넘기기 fd 를 쓴다 — Windows 는 상속 핸들이다(WM79)"
)
def test_rw32_d_rcmw_run_exits_2_on_an_unknown_handoff_key_before_any_request(
    request, recorder, tmp_path
):
    """RW32 (d) — 바이너리 그대로: 모르는 키가 든 넘기기 문서면 서버에 요청 0건으로 종료 2."""
    binary = rust_tool.release_binary(request)
    srv = recorder(200, {})
    keys = json.loads((ROOT / "tests/vectors/worker/handoff_keys.json").read_text())["keys"]
    doc = {k: None for k in keys}
    doc.update(
        server=f"http://127.0.0.1:{srv.server_port}",
        token="t",
        not_a_key="x",  # 본보기로 쓰지 않는 이름 — M13 PR2 부터 pair_secret 은 아는 키다(L3)
    )
    with tempfile.TemporaryFile() as fh:
        fh.write(json.dumps(doc).encode())
        fh.seek(0)
        fd = fh.fileno()
        done = subprocess.run(
            [str(binary), "run", "--handoff-fd", str(fd), "--", "worker"],
            pass_fds=(fd,),
            capture_output=True,
            timeout=20,
            check=False,
        )
    assert done.returncode == 2, done.stderr
    assert b"unknown key" in done.stderr and b"not_a_key" in done.stderr, done.stderr
    assert srv.seen == []


@pytest.mark.slow
@pytest.mark.skipif(
    sys.platform == "win32", reason="POSIX 넘기기 fd 를 쓴다 — Windows 는 상속 핸들이다(WM74)"
)
def test_rw23_rcm_worker_execs_rcmw_which_registers_with_the_token_from_the_fd(
    request, recorder, tmp_path
):
    """RW23 — 진짜 `rcm worker` → 같은 PID 로 `rcmw run`: Rust 가 넘기기 fd 의 토큰으로
    등록하고(`worker_impl: "rust"`, 등록 `version` = `rcmw --version`), 401 이면 Python 과 같은
    `rcm: … — set RCM_WORKER_TOKEN` 과 종료 2."""
    binary = rust_tool.release_binary(request)
    # 등록 전의 GET 둘(프로토콜 · 토큰 이름)은 지나고 등록이 401 — 골든 순서
    srv = recorder(
        401,
        {"error": "unauthorized"},
        {
            "/worker/spec?pool=mac": (200, {"worker_protocol": 2}),
            "/api/whoami": (200, {"name": "build-02"}),
        },
    )
    token = "tok-from-the-fd"
    cfg = tmp_path / "worker.toml"
    cfg.write_text(
        f'implementation = "rust"\nrust_binary = "{binary}"\n'
        f'server = "http://127.0.0.1:{srv.server_port}"\npool = "mac"\n'
        f'data_dir = "{tmp_path / "data"}"\n'
    )
    env = _clean_env(tmp_path)
    env["RCM_WORKER_TOKEN"] = token
    done = subprocess.run(
        [
            sys.executable,
            "-m",
            "remote_ci_monitor.cli",
            "worker",
            "--config",
            str(cfg),
            "--no-follow",
        ],
        env=env,
        capture_output=True,
        text=True,
        timeout=30,
        check=False,
    )
    assert done.returncode == 2, done.stderr
    assert "rcm: unauthorized — set RCM_WORKER_TOKEN" in done.stderr
    registers = [s for s in srv.seen if s[1] == "/worker/register"]
    assert len(registers) == 1, srv.seen
    _, _, headers, body = registers[0]
    assert headers.get("Authorization") == f"Bearer {token}"
    sent = json.loads(body)
    assert sent["worker_impl"] == "rust"
    version = subprocess.run(
        [str(binary), "--version"], capture_output=True, text=True, check=True
    ).stdout.strip()
    assert sent["version"] == version
    assert sent["pool"] == "mac"
    assert list(sent)[:8] == [
        "worker_session_id",
        "pool",
        "lanes",
        "host_name",
        "version",
        "worker_protocol",
        "previous_sessions",
        "unverified_sessions",
    ]


# ── M17 R2: Windows 에서 도는 rcmw(Job Object · 인계 핸들 · 앞단이 쥔 잠금) ──────────────────────
# e2e(win) 행의 단위 조각이다. 진짜 Windows 서버 · 워커로 도는 쪽은 `scripts/acceptance/` 의 라이브
# 스크립트가 본다. Linux · macOS 에서도 같은 이름의 시험 중 그 OS 에서 도는 것이 돈다.

ON_WINDOWS = sys.platform == "win32"
windows_only = pytest.mark.skipif(not ON_WINDOWS, reason="Windows 에서만 돈다")


@pytest.mark.slow
def test_wm74_the_windows_runner_git_probe_and_tar_ports_pass(request):
    """WM74 — Windows rcmw 가 `demo` 잡을 받는 데 쓰는 조각(러너 · 프로그램 찾기 · git · 프로브 ·
    tar · 산출물 열기 · 잡 환경의 기본 이름 층)의 cargo 시험. POSIX 에서는 같은 이름 중 그 OS 의
    것만 돈다."""
    ran(request, "wm74", 25 if ON_WINDOWS else 9)


@pytest.mark.slow
def test_wm75_cancelling_a_job_ends_the_whole_job_tree(request):
    """WM75 — 취소하면 손자까지 끝나고 남은 프로세스가 0 이다(Job 의 활성 수 · SIGKILL 은
    트리 전체)."""
    ran(request, "wm75", 10 if ON_WINDOWS else 2)


@windows_only
@pytest.mark.slow
def test_wm76_a_tree_dropped_or_left_by_a_dead_session_is_ended(request):
    """WM76 — 떨어뜨린 Job 은 `KILL_ON_JOB_CLOSE` 로 트리를 끝내고, 죽은 세션이 남긴 리더 pid
    도 끝낸다."""
    ran(request, "wm76", 2)


@pytest.mark.slow
def test_wm80_a_follow_restart_is_the_exit_code_when_the_front_holds_the_lock(request):
    """WM80 — 앞단이 잠금을 쥔 rcmw 는 드레인 · 판 이동 · 409 뒤 exec 대신 재시작 코드로 끝난다."""
    ran(request, "wm80", 3)


@pytest.mark.slow
def test_wm123_leaving_and_left_end_with_their_codes_under_the_front(request):
    """WM123 — `rcm leave` 는 떠나기 코드, 표식이 남은 뒤는 떠남 코드로 끝나고 rcmw 는 치우지
    않는다."""
    ran(request, "wm123", 2)


@pytest.mark.slow
def test_wm106_no_placeholder_is_left_and_the_windows_cargo_tests_pass(request):
    """WM106 — R2 끝: `not_yet` 자리표시 0건, 크레이트 전체의 Windows 허용 경고 0건(어느 OS 에서나
    소스로 본다), Windows 에서는 cargo 시험 모두 초록(370 개 이상). POSIX 의 전체 cargo 시험은
    `rcm-ci` 의 cargo 단계가 돈다."""
    src = rust_tool.RUST_DIR / "rcmw" / "src"
    left = [p.name for p in src.rglob("*.rs") if "not_yet" in p.read_text(encoding="utf-8")]
    assert left == []
    lib = (src / "lib.rs").read_text(encoding="utf-8")
    assert "#![cfg_attr(windows" not in lib
    if ON_WINDOWS:
        ran(request, "", 370)
