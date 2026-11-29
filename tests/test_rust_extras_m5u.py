"""Rust 워커(`rcmw run`)의 git_ref · 산출물 · 호스트 사실 · 드레인 cargo 시험이 돌고 통과했는지
본다.

M5u PR5 · RW17 · RW18 · RW19 · RW21 · RL12 (b) · RL22. cargo 시험은 시나리오 추적에 잡히지 않는다
(m5u F35). 그래서 RW 행마다 이 래퍼가 `cargo test --locked -- <이름 접두>` 를 돌리고 「N passed」
가 기대 수 이상인지 단언한다(§7.2). 0 은 실패다 — 필터가 아무것도 고르지 않은 것을 통과로 세지
않는다.

공유 벡터 `tests/vectors/worker/host.json` 은 Python 함수의 답이다. 이 파일의 Python 시험이 같은
행을 Python 함수에 먹여 벡터가 낡지 않았는지 본다(PR1 의 `test_worker_vectors_m5u.py` 와 같은
규칙). cargo 시험은 같은 행을 Rust 함수에 먹인다.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

import pytest

import rust_tool
from remote_ci_monitor import hostsample
from remote_ci_monitor.core import capability as cap
from remote_ci_monitor.core import hostparse as hp

pytestmark = pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)

ROOT = Path(__file__).resolve().parents[1]
VECTORS = ROOT / "tests" / "vectors" / "worker"


def ran(request, prefix: str, expected: int) -> None:
    passed, output = rust_tool.cargo_test(prefix, request)
    assert passed >= expected, f"{prefix}: {passed} passed, expected {expected}\n{output[-3000:]}"


def plain(value: Any) -> Any:
    """튜플을 목록으로 — JSON 으로 읽은 벡터와 견준다."""
    if isinstance(value, tuple | list):
        return [plain(v) for v in value]
    if isinstance(value, dict):
        return {k: plain(v) for k, v in value.items()}
    return value


def python_parser(row: dict[str, Any], monkeypatch: pytest.MonkeyPatch) -> Any:
    fn, text = row["fn"], row["input"]
    if fn == "parse_ps":
        return hp.parse_ps(text, row["limit"])
    if fn == "parse_ioreg_gpu":
        return list(hp.parse_ioreg_gpu(text))
    if fn == "parse_proc_stat_cpu":
        return hp.parse_proc_stat_cpu(text, row["second"])
    if fn == "mac_memory":
        return hp.mac_memory(hp.parse_vm_stat(text), row["total"])
    if fn == "ioreg_platform_uuid":
        # `hostsample.hardware_id` 의 macOS 갈래가 `ioreg` 출력에서 읽는 값
        monkeypatch.setattr(hostsample.sys, "platform", "darwin")
        monkeypatch.setattr(hostsample, "_run_command", lambda argv: text)
        return hostsample.hardware_id()
    return getattr(hp, fn)(text)


def test_rw19_the_host_vector_is_what_python_answers(monkeypatch):
    """RW19 (b)(c) — 벡터 `host` 의 행마다 Python 함수가 같은 답을 낸다(파서 · `real_arch` ·
    `host_key_from` · `normalize_probe_output`). 벡터가 Python 의 실제 동작이라는 보증이다."""
    doc = json.loads((VECTORS / "host.json").read_text(encoding="utf-8"))
    assert len(doc["parsers"]) >= 40
    for row in doc["parsers"]:
        assert plain(python_parser(row, monkeypatch)) == row["expect"], row
    for row in doc["real_arch"]:
        got = hp.real_arch(row["machine"], row["arm64"], row["translated"])
        assert list(got) == row["expect"], row
    for row in doc["host_key"]:
        assert cap.host_key_from(row["raw"], row["worker"]) == row["expect"], row
    for row in doc["probe_output"]:
        raw = None if row["output_hex"] is None else bytes.fromhex(row["output_hex"])
        r = cap.normalize_probe_output(
            raw, row["returncode"], missing=row["missing"], timed_out=row["timed_out"]
        )
        assert {"state": r.state, "value": r.value} == row["expect"], row


@pytest.mark.slow
def test_rw21_the_drain_state_machine_is_pythons(request):
    """RW21 (a)(c)(d)(e) · RW34 — 새 서버 버전을 들으면 드레인(새 claim 0)하고 살아 있는 레인이
    모두 잡 없이 기다릴 때만 마친다, 다시 실행한 지 300초 안이면 heartbeat 으로는 드레인하지 않고
    한 줄(레인 409 는 창과 무관), 서버가 돌아오면 취소 · 셋째 버전은 목표를 바꿈, `--once` 는 ③ 을
    무시하고 다시 실행하지 않음, 고정 워커는 꼬리 한 줄, 신호가 드레인을 이김, 줄은 `log_contract`
    바이트."""
    ran(request, "drain::tests::rw", 10)


@pytest.mark.slow
def test_rw21_rl12_b_the_rust_worker_drains_and_execs_its_restart(request):
    """RW21 (a)(b)(e) · RL12 (b) — 도는 잡이 있는 동안 heartbeat 이 새 서버 버전을 알리면 그 잡은
    끝까지 돌아 finish 를 보내고(그 뒤 claim 0), 레인이 모두 잡 없이 기다리면 넘기기 문서의
    `restart` 로 exec 한다(`drop_env` 를 지우고 `RCM_WORKER_RESTARTED_AT` 을 넣은 env, 「stopped」
    없음, 실패는 종료 1). 드레인 중 레인은 제 잡의 큐를 60초까지만 기다리고 큐는 디스크에 남긴다.
    신호가 드레인을 이긴다. 따라가는 워커의 레인 재등록 버전 409 는 종료가 아니라 드레인이다(④)."""
    ran(request, "worker::tests::rw21_drain_", 4)


@pytest.mark.slow
def test_rw19_host_facts_parsers_and_samples_are_pythons(request):
    """RW19 (a)(b)(d) — 호스트 사실 아홉 키(`HOST_KEYS` 순서, `python` 은 앞단 값), 하드웨어 신원의
    sha256 앞 16자(못 읽으면 `worker:<이름>`), 파서가 벡터 `host` 의 Python 답과 같음, heartbeat
    표본의 키 · 이력 상한, 3 × 주기를 넘긴 표본은 안 보냄, 표본 스레드가 이 머신을 잰다."""
    ran(request, "host::tests::rw19_", 7)


@pytest.mark.slow
def test_rw19_c_the_capability_report_is_pythons(request):
    """RW19 (c) — 프로브는 셸 없이 준 PATH 로(없으면 missing, shim 은 띄우지 않음), 시한을 넘기면
    손자까지 그룹째 거둠, 출력 정규화가 벡터 `host` 의 Python 답과 같음, 프리셋마다 잡 환경에서
    `missing_tools` · `workspace_tools` · `missing_passthrough`, 409 는 한 번 더, 옛 서버는 한 줄,
    다시 실행 직전에 grace 를 넘겨 도는 프로브는 끝내고 새 프로브를 띄우지 않는다."""
    ran(request, "probe::tests::rw19_", 7)


@pytest.mark.slow
def test_rw19_the_rust_worker_registers_reports_and_samples_like_python(request):
    """RW19 (a)(c)(d) — 등록(기동 · 재등록) 본문에 호스트 사실 아홉 키, 레인이 뜨기 전에 명세를
    다시 받아 능력 보고(Python 과 같은 키 순서 · 같은 호스트 사실), 재등록은 세대를 잊는다,
    heartbeat 의 새 세대는 heartbeat 스레드 밖에서 다시 잰다, heartbeat 끝의 `host_sample` 은
    낡으면 키째 없다."""
    ran(request, "worker::tests::rw19_worker_", 4)


@pytest.mark.slow
def test_rw17_the_git_ref_materializer_is_pythons(request):
    """RW17 (a)~(f) — ref 를 미러에 받아 제출 때 확정한 sha 를 분리 헤드로(원격 URL 은 워크스페이스
    `.git/config` 에 없음), 있는 미러는 다시 만들지 않고 미러에 있는 40 hex 는 원격을 부르지 않음,
    사라진 커밋은 `commit_missing` + 짧은 sha, `token_file` 은 헬퍼 경로로만(env 에 값 없음,
    `GIT_TERMINAL_PROMPT=0`), 못 읽는 자격 파일은 경로를 로그로만, fetch 시한이 지나면 손자까지
    그룹째, 실패의 공개 인자는 구조만, CLT shim · PATH 에 없는 git 은 띄우지 않고 `no_git`."""
    ran(request, "git::tests::rw17_", 7)


@pytest.mark.slow
def test_rw17_rw16_c_the_rust_worker_runs_git_ref_jobs(request):
    """RW17 (a)(b)(c) · RW16 (c) — 서버는 저장소 이름만 주고 URL 은 이 워커의 `[[repos]]` 에서
    찾는다(스냅샷 GET 0), 제출 sha 로 돌아 succeeded, git 의 줄은 그 잡의 로그 파일로, 없는
    저장소는 `repo_missing`(where=worker), 사라진 커밋은 `commit_missing`, 실패한 git 은
    `git_failed` 의 구조만 공개하고 원문은 보호된 잡 로그로, `token_file` 의 값은 어느 요청에도
    없고 못 읽는 자격 파일은 kind 없는 `git_failed`."""
    ran(request, "worker::tests::rw17_worker_", 3)
    ran(request, "worker::tests::rw16_c_rw17_worker_", 1)


def test_rw18_the_bundle_vector_is_what_python_answers(tmp_path):
    """RW18 (b) — 벡터 `bundle` 의 행마다 Python 이 같은 답을 낸다: `_write_bundle` 의 바이트
    (sha256 · 크기, 긴 이름 · 비ASCII · 실행 비트 · 레코드 채움), `compile_globs` 의 전체 일치,
    `collisions`, `check_path`. 벡터가 Python 의 실제 동작이라는 보증이다."""
    import hashlib

    from remote_ci_monitor import collect as col
    from remote_ci_monitor.core import artifacts as art

    doc = json.loads((VECTORS / "bundle.json").read_text(encoding="utf-8"))
    for case in doc["bundles"]:
        ws = tmp_path / case["id"] / "ws"
        for f in case["files"]:
            p = ws / f["path"]
            p.parent.mkdir(parents=True, exist_ok=True)
            p.write_bytes(bytes.fromhex(f["data_hex"]))
            p.chmod(0o755 if f["exec"] else 0o644)
        dest = tmp_path / case["id"] / "bundle.tar"
        col._write_bundle(ws, [f["path"] for f in case["files"]], dest)
        raw = dest.read_bytes()
        got = (len(raw), hashlib.sha256(raw).hexdigest())
        assert got == (case["size"], case["sha256"]), case["id"]
    for row in doc["globs"]:
        (pattern,) = art.compile_globs([row["glob"]])
        assert bool(pattern.match(row["path"])) is row["expect"], row
    for row in doc["collisions"]:
        assert [list(p) for p in art.collisions(row["paths"])] == row["expect"], row
    for row in doc["check_path"]:
        try:
            art.check_path(row["path"])
            ok = True
        except art.PolicyError:
            ok = False
        assert ok is row["ok"], row


@pytest.mark.slow
def test_rw18_the_artifact_collector_is_pythons(request):
    """RW18 (a)(b)(c) · RW12 (b) — 묶음 바이트가 Python `tarfile` GNU 꼴과 같고(벡터 `bundle`),
    글롭 · 충돌 · 경로 규칙이 같다, 링크 · 하드 링크 · `.git` 은 모으지 않고 센다, 상한 · 예산 ·
    충돌은 묶음째 `dropped`, 닻 내린 열기는 링크 · FIFO 를 따르지 않는다, PUT 은
    `Content-Length` 와 세션 머리로 흘려 보내고 3xx 는 따르지 않는다, 처분 키는 Python 과 같은
    순서."""
    ran(request, "collect::tests::rw", 9)


@pytest.mark.slow
def test_rw18_f50_the_rust_worker_collects_before_the_workspace_goes(request):
    """RW18 (a)(b) · F50 — 잡이 끝나면 워크스페이스를 지우기 전에 모아 처분을 finish 에 싣고,
    올리지 못한 묶음을 `ready` 로 위장하지 않는다, 스풀은 남긴다, `collect_on = "failure"` 의
    성공 잡은 처분 없음, 상한을 넘긴 묶음은 수치만, 취소 · 시간초과는 `cancel_timeout_seconds`
    예산."""
    ran(request, "worker::tests::rw18_worker_", 4)


@pytest.mark.slow
def test_rl22_rw18_c_d_the_report_queue_uploads_the_bundle_before_the_finish(request):
    """RL22 (a)(b)(c) · RW18 (c)(d) — 보고 큐의 산출물 단계(Python `_JobSender.attempt("artifacts")`
    의 짝): 끊긴 PUT · 잃은 답 · 503 뒤에 같은 스풀을 다시 올리고, `uploaded` 는 영수증을 받은
    뒤에만 적으며, finish 는 업로드 뒤에만 영수증의 sha256 으로 `ready` 를 싣는다. 업로드와 finish
    사이에 재시작하면 남긴 큐가 올린 묶음을 다시 올리지 않는다. 묶음 파일이 없거나 폴더면 보내는
    스레드는 죽지 않고 한 줄 뒤 `failed` + `upload_failed` 로 finish 를 보낸다. 끝난 지 300초 동안
    5xx 면 finish 가 먼저 가며 남은 묶음을 말한다."""
    ran(request, "collect::tests::rl22_", 2)
    ran(request, "collect::tests::rw18_d_", 1)
    ran(request, "collect::tests::rw18_c_", 1)


@pytest.mark.slow
def test_rw12_b_rw18_c_rl22_the_rust_worker_puts_the_bundle_and_the_server_has_it(
    tmp_path, request, monkeypatch
):
    """RW12 (b) · RW18 (c) · RL22 — 진짜 서버 앞에 녹화기를 두고 진짜 Rust 워커(`rcm worker` →
    `rcmw run`)로 산출물 프리셋 잡을 돌린다. 묶음은 `Content-Length` 를 단 PUT 하나로 닿고
    (chunked 아님) 그 뒤에 finish 가 간다. 서버의 산출물은 `ready` 이고 `bundle_sha256` 은 PUT
    본문의 sha256 이며, `rcm artifacts --fetch` 가 묶음을 풀어 잡이 쓴 파일을 그대로 쓴다(종료 0).
    잡 결과는 succeeded 다. 서버 · 워커는 `GoldenStack` 의 하네스라 `SessionProc` 기록을 쓴다."""
    import hashlib

    import worker_golden as wg
    from test_e2e_worker import WORKER_BINARY_ENV, WORKER_IMPL_ENV
    from test_e2e_worker import rcm as run_cli

    binary = rust_tool.release_binary(request)
    monkeypatch.setenv(WORKER_IMPL_ENV, "rust")
    monkeypatch.setenv(WORKER_BINARY_ENV, str(binary))
    (tmp_path / "stack").mkdir()
    st = wg.GoldenStack(tmp_path / "stack")
    try:
        w = st.worker()
        st.settle()
        jid = st.submit("gold_art")
        assert st.grace.wait_exit(jid, 60) == 0, w.log_text()
        assert st.grace.job(jid)["state"] == "succeeded"
        recs = [r for r in st.recorder.snapshot() if r["complete"]]
        target = f"/worker/jobs/{jid}/artifacts"
        puts = [i for i, r in enumerate(recs) if (r["method"], r["target"]) == ("PUT", target)]
        fins = [i for i, r in enumerate(recs) if r["target"] == f"/worker/jobs/{jid}/finish"]
        assert len(puts) == 1 and len(fins) == 1 and puts[0] < fins[0], [
            (r["method"], r["target"]) for r in recs
        ]
        put = recs[puts[0]]
        names = {k.lower(): v for k, v in put["headers"]}
        assert names.get("content-length") == str(put["body_len"]) and put["body_len"] > 0
        assert "transfer-encoding" not in names
        assert names.get("content-type") == "application/x-tar"
        status, view = st.grace.server.get(f"/jobs/{jid}/artifacts", st.grace.client)
        assert status == 200, view
        assert view["state"] == "ready", view
        assert view["bundle_sha256"] == put["body_sha256"]
        if put["body"] is not None:
            assert hashlib.sha256(put["body"]).hexdigest() == put["body_sha256"]
        out = tmp_path / "fetched"
        got = run_cli(
            "artifacts", str(jid), "--fetch", "--output", str(out), env=st.grace.env, timeout=60
        )
        assert got.returncode == 0, got.stdout + got.stderr
        assert (out / "out" / "a.txt").read_bytes() == b"artifact\n"
    finally:
        st.close()
