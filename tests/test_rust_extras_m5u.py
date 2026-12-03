"""Rust 워커(`rcmw run`)의 git_ref · 산출물 · 호스트 사실 · 드레인 cargo 시험이 돌고 통과했는지
본다.

M5u PR5 · RW17 · RW18 · RW19 · RW21 · RL12 (b) · RL22. cargo 시험은 시나리오 추적에 잡히지 않는다
(m5u F35). 그래서 RW 행마다 이 래퍼가 `cargo test --locked -- <이름 접두>` 를 돌리고 「N passed」
가 그 접두의 시험 수와 같은지 단언한다(§7.2). 0 은 실패다 — 필터가 아무것도 고르지 않은 것을
통과로 세지 않는다. 수는 하한이 아니라 실제 수다: 시험이 빠지거나 이름이 바뀌어 덜 돌면 빨갛고,
접두에 시험을 더하면 여기 수도 고친다(`--ignored` 로만 도는 시험은 세지 않는다).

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
    assert passed == expected, f"{prefix}: {passed} passed, expected {expected}\n{output[-3000:]}"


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
    # 묶음마다 실제 행 수 — 행을 지우면 빨갛다(cargo 쪽도 같은 수를 단언한다)
    sizes = {k: len(v) for k, v in doc.items() if isinstance(v, list)}
    assert sizes == {
        "parsers": 46,
        "real_arch": 7,
        "host_key": 4,
        "probe_output": 12,
        "hardware_id": 11,
        "capabilities": 4,
    }, sizes
    for row in doc["parsers"]:
        assert plain(python_parser(row, monkeypatch)) == row["expect"], row
    for row in doc["real_arch"]:
        got = hp.real_arch(row["machine"], row["arm64"], row["translated"])
        assert list(got) == row["expect"], row
    for row in doc["host_key"]:
        assert cap.host_key_from(row["raw"], row["worker"]) == row["expect"], row
    # RW19 (b) — `hardware_id` 의 두 갈래(macOS `ioreg`, Linux `/etc/machine-id` 다음
    # `/var/lib/dbus/machine-id`)를 행마다 플랫폼 · 명령 · 파일을 바꿔 지난다. cargo 는 같은 행을
    # `host::hardware_id_from` 에 먹인다 — 이 맥에서 돌 수 없는 Linux 갈래도 두 구현이 같다
    for row in doc["hardware_id"]:
        files = row["files"]
        monkeypatch.setattr(hostsample.sys, "platform", row["platform"])
        monkeypatch.setattr(
            hostsample,
            "_run_command",
            lambda argv, row=row: row["ioreg"] if argv == hostsample.MAC_PLATFORM else None,
        )
        monkeypatch.setattr(hostsample, "_read_file", lambda p, files=files: files.get(p))
        raw = hostsample.hardware_id()
        assert raw == row["expect"], row
        assert cap.host_key_from(raw, "build-02") == row["host_key"], row
    for row in doc["probe_output"]:
        raw = None if row["output_hex"] is None else bytes.fromhex(row["output_hex"])
        r = cap.normalize_probe_output(
            raw, row["returncode"], missing=row["missing"], timed_out=row["timed_out"]
        )
        assert {"state": r.state, "value": r.value} == row["expect"], row


def test_rw19_c_the_capability_vector_is_what_python_measures(monkeypatch):
    """RW19 (c) — 벡터 `capabilities` 의 행마다 Python `RemoteWorker.measure`(이름 build-02 의
    시험용 워커, 행의 env · `accept_any` · 호스트 사실, `hostsample.hardware_id` 는 행의 값)가 낸
    보고의 `json.dumps` 글이 행의 `expect` 와 바이트로 같다. 프로브는 진짜로 돈다(셸 없이 행의
    PATH 로, 시한 1초 하나). cargo
    `probe::tests::rw19_c_the_report_is_the_bytes_python_measures` 가 같은 행을 Rust `measure` 에
    먹여 같은 글을 낸다. 머신마다 다른 것(하드웨어 id · 호스트 사실 · 서비스 env)은 행이 정하고,
    도구는 `/usr/bin:/bin` 의 `sh` · `env` · `printf` · `true` 와 없는 이름만 쓴다."""
    from types import SimpleNamespace

    from remote_ci_monitor.remote_worker import RemoteWorker

    doc = json.loads((VECTORS / "host.json").read_text(encoding="utf-8"))
    assert [row["id"] for row in doc["capabilities"]] == ["probes", "presets", "old_spec", "paths"]
    for row in doc["capabilities"]:
        monkeypatch.setattr(hostsample, "hardware_id", lambda row=row: row["hardware_id"])
        stub = SimpleNamespace(
            environ=dict(row["env"]),
            name="build-02",
            # M7: 보고의 `repos` 는 이 워커 설정의 `[[repos]]` 이름들이다
            config=SimpleNamespace(
                accept_any=row["accept_any"],
                repos=tuple(SimpleNamespace(name=n) for n in row.get("repos", ())),
            ),
            host_facts=lambda row=row: dict(row["host"]),
        )
        body = RemoteWorker.measure(stub, row["spec"])  # type: ignore[arg-type]
        assert json.dumps(body) == row["expect"], row["id"]


def test_pk80_python_reports_the_missing_paths_and_repos_the_vector_names(monkeypatch):
    """PK80 — 같은 명세(벡터 `capabilities` 의 `paths` 행)를 Python 워커와 Rust 워커에 준다.
    없는 경로와 저장소 둘이 있다. Python 의 보고는 명세에 적힌 경로 가운데 없는 것
    (`missing_paths`)과 이 워커의 저장소 이름(`repos`)을 낸다. 문자열이 아닌 항목 · 목록이 아닌
    `paths` 는 보지 않는다. 같은 행의 Rust 보고가 이 글과 바이트로 같음은 cargo
    `probe::tests::pk80_` 가 본다(아래 시험)."""
    from types import SimpleNamespace

    from remote_ci_monitor.remote_worker import RemoteWorker

    doc = json.loads((VECTORS / "host.json").read_text(encoding="utf-8"))
    row = next(r for r in doc["capabilities"] if r["id"] == "paths")
    monkeypatch.setattr(hostsample, "hardware_id", lambda: row["hardware_id"])
    stub = SimpleNamespace(
        environ=dict(row["env"]),
        name="build-02",
        config=SimpleNamespace(
            accept_any=row["accept_any"],
            repos=tuple(SimpleNamespace(name=n) for n in row["repos"]),
        ),
        host_facts=lambda: dict(row["host"]),
    )
    body = RemoteWorker.measure(stub, row["spec"])  # type: ignore[arg-type]
    assert list(body) == [
        "generation",
        "host_key",
        "accept_any",
        "fingerprint",
        "presets",
        "repos",
        "host",
    ]
    assert body["repos"] == ["app", "rcm"]
    missing = {name: item["missing_paths"] for name, item in body["presets"].items()}
    assert missing == {
        "scripted": ["/no/such/rcmw-script.sh", "/no/such/rcmw-script.sh"],
        "nopaths": [],
        "badpaths": [],
        "nokey": [],
    }


@pytest.mark.slow
def test_pk80_the_rust_report_names_the_missing_paths_and_repos_like_python(request):
    """PK80 — cargo `probe::tests::pk80_`: 같은 벡터 행의 Rust `measure` 가 `missing_paths` 와
    `repos` 를 Python 과 같은 글로 낸다."""
    ran(request, "probe::tests::pk80_", 1)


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
    `restart` 로 exec 한다(`drop_env` 를 지우고 `RCM_WORKER_RESTARTED_AT` 에 exec 때의
    벽시계 초를 넣은 env, 「stopped」 없음, 실패는 종료 1). 드레인 중 레인은 제 잡의 큐를
    60초까지만 기다린다. 손으로 민 시계로 59초에는 아직 기다리고 60초에 풀리며, 그 안에
    전달되면 곧 참으로 풀린다. 못 보낸 큐는 디스크에 남긴다. 신호가 드레인을 이긴다.
    따라가는 워커의 레인 재등록 버전 409 는 종료가 아니라 드레인이다(④)."""
    ran(request, "worker::tests::rw21_drain_", 6)


@pytest.mark.slow
def test_rw19_host_facts_parsers_and_samples_are_pythons(request):
    """RW19 (a)(b)(d) — 호스트 사실 아홉 키(`HOST_KEYS` 순서, `python` 은 앞단 값), 하드웨어 신원의
    sha256 앞 16자(못 읽으면 `worker:<이름>`, `ioreg` 가 답하는 맥에서는 대체값을 받지 않음), 신원의
    두 갈래(macOS · Linux)와 파서가 벡터 `host` 의 Python 답과 같음, heartbeat
    표본의 키 · 이력 상한, 3 × 주기를 넘긴 표본은 안 보냄, 표본 스레드가 이 머신을 잰다."""
    ran(request, "host::tests::rw19_", 8)


@pytest.mark.slow
def test_rw19_a_b_the_rust_worker_reports_the_host_key_python_computes_here(
    tmp_path, request, monkeypatch
):
    """RW19 (a)(b) — 진짜 서버 앞의 녹화기로 진짜 Rust 워커(`rcm worker` → `rcmw run`)의 능력
    보고를 받는다. 그 본문의 `host_key` 는 같은 머신에서 Python 이 계산한
    `host_key_from(hardware_id(), "build-02")` 와 같다. 이 맥에서 `ioreg` 가 신원을 내면
    `worker:` 대체값을 받지 않는다. 호스트 사실(`python` 밖의 여덟 키)도 키 순서까지 Python
    `hostsample.host_facts()` 와 같다. 바이너리에 시험 갈고리는 없다 — 바깥에서 보이는 와이어
    값만 본다(RW27)."""
    import worker_golden as wg
    from test_e2e_worker import WORKER_BINARY_ENV, WORKER_IMPL_ENV

    raw = hostsample.hardware_id()
    if Path("/usr/sbin/ioreg").exists() and hostsample.sys.platform == "darwin":
        assert raw is not None, "ioreg is here but Python read no hardware id"
    want = cap.host_key_from(raw, "build-02")
    binary = rust_tool.release_binary(request)
    monkeypatch.setenv(WORKER_IMPL_ENV, "rust")
    monkeypatch.setenv(WORKER_BINARY_ENV, str(binary))
    (tmp_path / "stack").mkdir()
    st = wg.GoldenStack(tmp_path / "stack")
    try:
        w = st.worker()
        st.settle()
        caps = [
            r
            for r in st.recorder.snapshot()
            if r["target"] == "/worker/capabilities" and r["complete"]
        ]
        assert caps and caps[0]["body"], w.log_text()
        body = json.loads(caps[0]["body"])
        assert body["host_key"] == want, (body["host_key"], want)
        if raw is not None:
            assert not body["host_key"].startswith("worker:"), body["host_key"]
        from remote_ci_monitor.remote_worker import HOST_KEYS

        measured = hostsample.host_facts()  # Python 워커의 `RemoteWorker.host_facts` 와 같은 순서로
        facts = {k: measured.get(k) for k in HOST_KEYS if k != "python"}
        got = {k: v for k, v in body["host"].items() if k != "python"}
        assert list(got) == list(facts) and got == facts, (got, facts)
    finally:
        st.close()


#: RW19 (c) e2e 의 서버 설정 덧붙임 — 프로브와 프리셋 둘. `GOLDEN_TOML` 은 `str.format` 을 지나므로
#: 중괄호를 쓰지 않는다. `git` 은 이 맥의 `/usr/bin` shim 판정(CLT 유무)까지 두 구현이 같은지 본다
CAPS_TOML = """
[[presets]]
name = "gold_caps"
pool = "linux"
argv = ["true"]
timeout_seconds = 60
requires = ["sh", "git", "no-such-tool-rcmw", "/bin/sh", "/no/such/abs", "tool"]
env_passthrough = ["PATH", "HOME", "LANG", "RCMW_CAPS_UNSET", "RCMW_CAPS_GIVEN"]
[presets.env]
RCMW_CAPS_GIVEN = "1"

[[presets]]
name = "gold_caps_rel"
pool = "linux"
argv = ["true"]
timeout_seconds = 60
requires = ["env", "tool", "git"]
[presets.env]
PATH = "tools:/usr/bin:/bin"

[[probes]]
name = "sh-echo"
argv = ["sh", "-c", "echo one; echo; echo two; echo three"]
timeout_seconds = 10

[[probes]]
name = "home"
argv = ["sh", "-c", "echo $HOME"]

[[probes]]
name = "fails"
argv = ["sh", "-c", "echo out; exit 4"]

[[probes]]
name = "nothere"
argv = ["no-such-tool-rcmw", "--version"]

[[probes]]
name = "git"
argv = ["git", "--version"]
"""


@pytest.mark.slow
def test_rw19_c_the_rust_worker_reports_what_the_python_worker_reports_here(
    tmp_path, request, monkeypatch
):
    """RW19 (c) — 같은 서버(프로브 다섯 · 도구와 `env_passthrough` 를 가진 프리셋 둘) 앞의 녹화기로
    같은 맥에서 Python 워커(`rcm worker`)를 띄워 능력 보고를 받고, 멈춘 뒤 같은 이름 · 같은 env 로
    Rust 워커(`rcm worker` → `rcmw run`)를 띄워 받는다. 두 본문은 `worker_session_id` 만 빼고
    키 순서까지 바이트로 같다: `generation`, `host_key`, `accept_any`, `fingerprint`(정규화 · 실패 ·
    missing · 이 맥의 git), 프리셋마다 `missing_tools` · `workspace_tools` · `missing_passthrough`,
    `host`(앞단이 잰 `python` 까지). 빼는 `worker_session_id` 는 세션마다 새로 뽑는 난수라 두 워커가
    같을 수 없다. 시각 · 경로는 본문에 없다. 바이너리에 시험 갈고리는 없다(RW27)."""
    import signal

    import worker_golden as wg
    from test_e2e_worker import WORKER_BINARY_ENV, WORKER_IMPL_ENV

    binary = rust_tool.release_binary(request)
    monkeypatch.delenv(WORKER_IMPL_ENV, raising=False)
    monkeypatch.delenv(WORKER_BINARY_ENV, raising=False)
    monkeypatch.setattr(wg, "GOLDEN_TOML", wg.GOLDEN_TOML + CAPS_TOML)
    (tmp_path / "stack").mkdir()
    st = wg.GoldenStack(tmp_path / "stack")

    def report(since: int) -> bytes:
        caps = [
            r
            for r in st.recorder.snapshot()[since:]
            if r["target"] == "/worker/capabilities" and r["complete"] and r["body"]
        ]
        assert caps, "no capabilities report"
        doc = json.loads(caps[0]["body"])
        assert isinstance(doc.pop("worker_session_id"), str), doc
        return json.dumps(doc).encode()

    try:
        py = st.worker()
        st.settle()
        python_body = report(0)
        py.signal(signal.SIGTERM)
        assert py.wait_exit(30) == 0, py.log_text()
        since = len(st.recorder.snapshot())
        st.grace.server.env[WORKER_IMPL_ENV] = "rust"
        st.grace.server.env[WORKER_BINARY_ENV] = str(binary)
        rs = st.worker()
        st.settle(since)
        rust_body = report(since)
        doc = json.loads(python_body)
        assert set(doc["presets"]) >= {"gold_caps", "gold_caps_rel"}, doc["presets"]
        assert doc["presets"]["gold_caps"]["missing_passthrough"] == ["RCMW_CAPS_UNSET"], doc
        assert doc["presets"]["gold_caps_rel"]["workspace_tools"] == ["tool"], doc
        assert len(doc["fingerprint"]) == 5, doc["fingerprint"]
        assert rust_body == python_body, (rust_body, python_body, rs.log_text())
    finally:
        st.close()


@pytest.mark.slow
def test_rw19_c_the_capability_report_is_pythons(request):
    """RW19 (c) — 프로브는 셸 없이 준 PATH 로(없으면 missing, CLT 없는 맥의 shim 은 띄우지 않고
    missing — 가짜 `libxcselect` 실행 파일로 본다, CLT 가 깔렸으면 같은 파일이 돈다), 시한을 넘기면
    손자까지 그룹째 거둠, 출력 정규화가 벡터 `host` 의 Python 답과 같음, 프리셋마다 잡 환경에서
    `missing_tools` · `workspace_tools` · `missing_passthrough`, 409 는 한 번 더, 옛 서버는 한 줄,
    다시 실행 직전에 grace 를 넘겨 도는 프로브는 끝내고 새 프로브를 띄우지 않는다. 보고 본문은
    벡터 `capabilities` 의 Python 글과 바이트로 같다."""
    ran(request, "probe::tests::rw19_", 9)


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
    없고 못 읽는 자격 파일은 kind 없는 `git_failed`. URL 에 박힌 자격(`user:password@`)은 성공한
    잡에서도 실패한 잡에서도 요청 · 잡 로그 · 공개 요약 · 작업 공간 `.git`(잡이 훑는다) · 데이터
    폴더(미러 `config` · `FETCH_HEAD`, 세션 큐, 잡 로그 파일)에 없다."""
    ran(request, "worker::tests::rw17_worker_", 4)
    ran(request, "worker::tests::rw16_c_rw17_worker_", 1)


def test_rw18_the_bundle_vector_is_what_python_answers(tmp_path):
    """RW18 (b) — 벡터 `bundle` 의 행마다 Python 이 같은 답을 낸다: `_write_bundle` 의 바이트
    (sha256 · 크기, 긴 이름 · 비ASCII · 실행 비트 · 레코드 채움), `compile_globs` 의 전체 일치,
    `collisions`, `check_path`. 벡터가 Python 의 실제 동작이라는 보증이다."""
    import hashlib

    from remote_ci_monitor import collect as col
    from remote_ci_monitor.core import artifacts as art

    doc = json.loads((VECTORS / "bundle.json").read_text(encoding="utf-8"))
    # 묶음마다 실제 행 수 — 행을 지우면 빨갛다(cargo 쪽도 같은 수를 단언한다)
    sizes = {k: len(v) for k, v in doc.items() if isinstance(v, list)}
    assert sizes == {
        "bundles": 7,
        "globs": 41,
        "collisions": 4,
        "check_path": 11,
        "dispositions": 16,
        "finish_dispositions": 8,
        "walks": 19,
    }, sizes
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


def _git(cwd: Path, *args: str) -> str:
    import subprocess

    env = {
        "PATH": "/usr/bin:/bin:/opt/homebrew/bin:/usr/local/bin",
        "HOME": str(cwd),
        "GIT_CONFIG_GLOBAL": "/dev/null",
        "GIT_AUTHOR_NAME": "t",
        "GIT_AUTHOR_EMAIL": "t@example.invalid",
        "GIT_COMMITTER_NAME": "t",
        "GIT_COMMITTER_EMAIL": "t@example.invalid",
    }
    out = subprocess.run(
        ["git", *args], cwd=cwd, env=env, capture_output=True, text=True, check=True, timeout=60
    )
    return out.stdout.strip()


@pytest.mark.slow
def test_rw17_a_python_and_rust_reuse_each_others_mirrors(tmp_path, request, monkeypatch):
    """RW17 (a) 두 방향 — 같은 data_dir 의 `mirrors/<repo>/` 를 다른 구현이 이어 쓴다. Python
    `materialize.prepare_git_ref` 가 만든 미러를 Rust(`git::prepare_git_ref`, cargo 의
    `--ignored` 시험 하나)가 다시 init 하지 않고 쓰며(미러에 있는 40 hex 는 원격을 부르지 않고,
    새 커밋은 그 미러로 받는다), Rust 가 만든 미러를 Python 이 같은 규칙으로 쓴다. 손으로
    `git init --bare` 한 미러는 없다. 다시 init 했는지는 init 이 되살리는 `description` 을 지워
    두고 본다. 워크스페이스 `.git/config` 에는 원격 URL 이 없고, 미러의 `gc.auto` 는 0 이다."""
    from types import SimpleNamespace

    from remote_ci_monitor import materialize

    origin_src = tmp_path / "src"
    origin_src.mkdir()
    _git(origin_src, "init", "-q", "-b", "main", ".")
    (origin_src / "f").write_text("one\n")
    _git(origin_src, "add", "f")
    _git(origin_src, "commit", "-q", "-m", "one")
    first = _git(origin_src, "rev-parse", "HEAD")
    origin = tmp_path / "remote.git"
    _git(tmp_path, "clone", "-q", "--bare", str(origin_src), str(origin))
    py_mirror = tmp_path / "py-data" / "mirrors" / "app"
    rust_mirror = tmp_path / "rust-data" / "mirrors" / "app"

    def py_job(sha: str, ref: str, mirror: Path, ws: Path) -> list[str]:
        said: list[str] = []
        job = SimpleNamespace(source=SimpleNamespace(sha=sha, ref=ref))
        materialize.prepare_git_ref(
            job,  # type: ignore[arg-type]
            ws,
            repo_name="app",
            repo_url=str(origin),
            mirror=mirror,
            timeout=60,
            log=said.append,
        )
        assert "remote.git" not in (ws / ".git" / "config").read_text(), ws
        return said

    # Python 이 미러를 만든다. 그 뒤 원격에 새 커밋이 생긴다
    py_job(first, "main", py_mirror, tmp_path / "py-ws0")
    (py_mirror / "description").unlink()
    (py_mirror / "made-by").write_text("python")
    (origin_src / "f").write_text("three\n")
    _git(origin_src, "commit", "-q", "-am", "three")
    third = _git(origin_src, "rev-parse", "HEAD")
    _git(origin_src, "push", "-q", str(origin), "main")
    plan = {
        "origin": str(origin),
        "first": first,
        "third": third,
        "py_mirror": str(py_mirror),
        "rust_mirror": str(rust_mirror),
    }
    (tmp_path / "plan.json").write_text(json.dumps(plan))
    monkeypatch.setenv("RCMW_TEST_CROSS_MIRROR", str(tmp_path))
    rust_tool.cargo_test("git::tests::rw17_a_cross_mirror_entry", request)  # 시험 빌드를 한 번
    done = rust_tool.cargo(
        "test", "--locked", "--", "--ignored", "--exact", "git::tests::rw17_a_cross_mirror_entry"
    )
    output = done.stdout + done.stderr
    assert done.returncode == 0 and rust_tool.passed_count(output) == 1, output[-3000:]
    rust_said = json.loads((tmp_path / "rust-lines.json").read_text())
    # Rust 가 Python 의 미러를 이어 썼다 — init 0, 40 hex 는 fetch 없이, 새 커밋은 받아서
    assert not (py_mirror / "description").exists(), "Rust ran git init on the Python mirror"
    assert (py_mirror / "made-by").read_text() == "python"
    assert _git(tmp_path / "rust-ws1", "rev-parse", "HEAD") == first
    assert not any(line.startswith("[rcm] fetched") for line in rust_said[0]), rust_said[0]
    assert _git(tmp_path / "rust-ws2", "rev-parse", "HEAD") == third
    assert "[rcm] fetched refs/heads/main" in rust_said[1], rust_said[1]
    for ws in ("rust-ws1", "rust-ws2", "rust-ws3"):
        assert "remote.git" not in (tmp_path / ws / ".git" / "config").read_text(), ws
    # Python 이 Rust 의 미러를 이어 쓴다
    assert _git(rust_mirror, "config", "gc.auto") == "0"
    (rust_mirror / "description").unlink()
    (rust_mirror / "made-by").write_text("rust")
    said = py_job(first, first, rust_mirror, tmp_path / "py-ws1")
    assert not any(line.startswith("[rcm] fetched") for line in said), said
    assert _git(tmp_path / "py-ws1", "rev-parse", "HEAD") == first
    said = py_job(third, "main", rust_mirror, tmp_path / "py-ws2")
    assert "[rcm] fetched refs/heads/main" in said, said
    assert _git(tmp_path / "py-ws2", "rev-parse", "HEAD") == third
    assert not (rust_mirror / "description").exists(), "Python ran git init on the Rust mirror"
    assert (rust_mirror / "made-by").read_text() == "rust"
    assert _git(py_mirror, "config", "gc.auto") == "0"


def build_workspace(ws: Path, files: list[dict[str, Any]]) -> None:
    """벡터 `dispositions` 의 `files` 대로 워크스페이스를 만든다(파일 · 심볼릭 링크 · 하드 링크)."""
    for e in files:
        p = ws / e["path"]
        p.parent.mkdir(parents=True, exist_ok=True)
        if e["kind"] == "file":
            p.write_bytes(bytes.fromhex(e["data_hex"]))
            p.chmod(0o755 if e["exec"] else 0o644)
        elif e["kind"] == "symlink":
            p.symlink_to(e["target"])
        else:
            p.hardlink_to(ws / e["target"])


def disposition_outcome(row: dict[str, Any], base: Path) -> dict[str, Any]:
    """벡터 `dispositions` 의 행 하나를 진짜 파일로 만들어 Python `RemoteWorker._collect_artifacts`
    (시험용 워커, 잡 7)와 `_disposition` 에 먹인다. 처분 · 큐에 실림 · 로그 줄을 돌려준다."""
    import threading
    from types import SimpleNamespace

    from remote_ci_monitor.remote_worker import RemoteWorker, _disposition, _utcnow

    ws = base / "ws"
    if row["files"] is not None:
        ws.mkdir(parents=True)
        build_workspace(ws, row["files"])
    data = base / "data"
    data.mkdir(parents=True)
    if row.get("artifacts_is_file"):
        (data / "artifacts").write_text("not a folder")
    logs: list[str] = []
    ob = SimpleNamespace(bundle=None, save=lambda: None)
    worker = SimpleNamespace(
        config=SimpleNamespace(data_path=data),
        now_fn=_utcnow,
        _lock=threading.Lock(),
        _senders={7: SimpleNamespace(ob=ob)},
        log=logs.append,
        client=None,
    )
    spec = SimpleNamespace(workspace=ws)
    got = RemoteWorker._collect_artifacts(
        worker, 7, row["claim"], spec, SimpleNamespace(**row["result"])
    )
    queued = ob.bundle is not None and ob.bundle.get("state") == "pending"
    return {"expect": _disposition(got), "queued": queued, "log": logs}


def test_rw18_f50_the_disposition_table_is_what_python_answers(tmp_path):
    """RW18 (a)(b) · F50 — 처분 표. 행마다 Python `RemoteWorker._collect_artifacts`(시험용
    워커, 잡 7)와 `_disposition` 이 벡터의 처분 · 큐에 실림 · 로그 줄을 낸다. 하드 링크 ·
    심볼릭 링크는 세고 빼며, `.git` 은 어느 깊이에서든 걷지 않는다. `no_match` · `not_run` ·
    상한 · `collect_on` · 취소와 시간초과 · 옛 서버의 프리셋 글롭이 있고, 스풀 폴더를 못 만드는
    수집 예외는 `failed` + `upload_failed` 와 오류 이름 한 줄이다. `finish_dispositions` 는
    보내기 직전의 처분(`_JobSender._send_finish`)이다. 올린 묶음만 영수증의 sha256 으로
    `ready` 이고 나머지는 `failed` + `upload_failed` 이며 잡의 결과는 그대로다. cargo
    `collect::tests::rw18_f50_` 가 같은 행을 Rust 에 먹인다.

    P6-2 G7 — 맞은 UTF-8 이름이 `check_path` 를 어기면(역슬래시를 품은 파일 이름, 폴더가 아닌
    `.git` 파일) Python 은 `PolicyError` 가 `collect` 밖으로 새 `failed` + `upload_failed` 와
    `lane: #7 artifacts: PolicyError` 한 줄이다. 이 행들은 macOS 에서 진짜 파일로 만든다."""
    from types import SimpleNamespace

    from remote_ci_monitor.remote_worker import _JobSender

    doc = json.loads((VECTORS / "bundle.json").read_text(encoding="utf-8"))
    assert len(doc["dispositions"]) == 16 and len(doc["finish_dispositions"]) == 8
    for row in doc["dispositions"]:
        got = disposition_outcome(row, tmp_path / row["id"])
        want = {k: row[k] for k in ("expect", "queued", "log")}
        assert got == want, row["id"]
        if got["expect"] is not None:  # 키 순서
            assert list(got["expect"]) == list(row["expect"]), row["id"]
    for row in doc["finish_dispositions"]:
        calls: list[tuple[tuple[Any, ...], dict[str, Any]]] = []
        sender = SimpleNamespace(
            ob=SimpleNamespace(finish=row["finish"], bundle=row["bundle"]),
            client=SimpleNamespace(finish=lambda *a, calls=calls, **kw: calls.append((a, kw))),
            dead=None,
            job_id=7,
        )
        _JobSender._send_finish(sender, False)
        ((args, kw),) = calls
        assert args[1:] == (
            row["expect"]["outcome"],
            row["expect"]["exit_code"],
            row["expect"]["summary"],
        ), row["id"]
        assert ("artifacts" in kw) is row["expect"]["has_artifacts"], row["id"]
        assert kw.get("artifacts") == row["expect"]["artifacts"], row["id"]
        if kw.get("artifacts") is not None:  # 키 순서도 와이어의 일부다
            assert list(kw["artifacts"]) == list(row["expect"]["artifacts"]), row["id"]


#: 벡터 `walks` 의 항목 종류 → (lstat 의 종류 비트, 링크 수). `dir_link` 는 폴더를 가리키는
#: 심볼릭 링크, `gone` 은 목록에는 있는데 lstat 이 실패하는 항목(그사이 지워졌다)이다
WALK_KINDS = {
    "file": (0o100644, 1),
    "hardlink": (0o100644, 2),
    "dir": (0o040755, 1),
    "link": (0o120777, 1),
    "dir_link": (0o120777, 1),
}


class FakeWalkOs:
    """`collect.py` 가 보는 `os` — `walk` 와 `lstat` 만 가짜 목록에서 답하고 나머지(열기 · 경로
    함수)는 진짜 `os` 다(P6-1 G1). macOS(APFS)는 UTF-8 이 아닌 이름을 만들지 못한다(EILSEQ).
    그래서 그런 이름의 걷기는 이 목록으로 본다. 이름은 `os.fsdecode` 그대로 surrogateescape 로
    풀어 준다 — 진짜 `os.walk` 가 그 이름을 주는 꼴이다. cargo 쪽 `FakeWalk` 가 같은 목록을 Rust
    `collect::Walk` 로 답한다."""

    def __init__(self, root: Path, tree: list[dict[str, Any]]) -> None:
        import os

        self._os = os
        self._root = os.fsencode(root)
        self._kinds: dict[bytes, tuple[str, int]] = {}
        for e in tree:
            rel = bytes.fromhex(e["path_hex"])
            parts = rel.split(b"/")
            for i in range(1, len(parts)):
                self._kinds.setdefault(b"/".join(parts[:i]), ("dir", 0))
            self._kinds[rel] = (e["kind"], e.get("size", 0))

    def __getattr__(self, name: str) -> Any:
        return getattr(self._os, name)

    def _rel(self, path: Any) -> bytes | None:
        raw = self._os.fsencode(path)
        if raw == self._root:
            return b""
        if raw.startswith(self._root + b"/"):
            return raw[len(self._root) + 1 :]
        return None

    def walk(self, top: Any, followlinks: bool = False) -> Any:
        assert followlinks is False
        top = self._os.fspath(top)
        rel = self._rel(top)
        dirs: list[str] = []
        files: list[str] = []
        for k, (kind, _) in self._kinds.items():
            parent, _, leaf = k.rpartition(b"/")
            if parent != rel:
                continue
            (dirs if kind in ("dir", "dir_link") else files).append(self._os.fsdecode(leaf))
        yield top, dirs, files
        for name in dirs:  # 호출자가 고친 dirnames 를 따른다(os.walk topdown)
            child = self._os.path.join(top, name)
            if self._kinds[self._rel(child) or b""][0] == "dir":  # 링크는 따라가지 않는다
                yield from self.walk(child)

    def lstat(self, path: Any) -> Any:
        rel = self._rel(path)
        if rel is None:
            return self._os.lstat(path)
        kind, size = ("dir", 0) if rel == b"" else self._kinds.get(rel, ("gone", 0))
        if kind == "gone":
            raise FileNotFoundError(2, "No such file or directory")
        mode, nlink = WALK_KINDS[kind]
        return self._os.stat_result((mode, 0, 0, nlink, 0, 0, size, 0, 0, 0))


def walk_outcome(row: dict[str, Any], base: Path, monkeypatch: pytest.MonkeyPatch) -> dict:
    """벡터 `walks` 의 행 하나를 Python `RemoteWorker._collect_artifacts`(시험용 워커, 잡 7)에
    먹인다. 걷기와 lstat 은 가짜 목록, 열기는 진짜 빈 워크스페이스다 — 목록에만 있는 UTF-8
    이름은 열 때 `FileNotFoundError`(→ `unsafe_path`), UTF-8 이 아닌 이름은 `check_path` 의
    `encode` 가 `UnicodeEncodeError` 를 낸다(→ `failed` + `upload_failed` 와 오류 이름 한 줄)."""
    import threading
    from types import SimpleNamespace

    from remote_ci_monitor import collect as col
    from remote_ci_monitor.remote_worker import RemoteWorker, _disposition, _utcnow

    ws = base / "ws"
    ws.mkdir(parents=True)
    data = base / "data"
    data.mkdir()
    logs: list[str] = []
    ob = SimpleNamespace(bundle=None, save=lambda: None)
    worker = SimpleNamespace(
        config=SimpleNamespace(data_path=data),
        now_fn=_utcnow,
        _lock=threading.Lock(),
        _senders={7: SimpleNamespace(ob=ob)},
        log=logs.append,
        client=None,
    )
    result = SimpleNamespace(rc=0, cancelled=False, timed_out=False)
    with monkeypatch.context() as m:
        m.setattr(col, "os", FakeWalkOs(ws, row["tree"]))
        got = RemoteWorker._collect_artifacts(
            worker, 7, row["claim"], SimpleNamespace(workspace=ws), result
        )
    queued = ob.bundle is not None and ob.bundle.get("state") == "pending"
    return {"expect": _disposition(got), "queued": queued, "log": logs}


def test_p6_g1_the_walk_vector_is_what_python_answers(tmp_path, monkeypatch):
    """P6-1 G1 · RW18 (b) — 벡터 `walks`: UTF-8 이 아닌 폴더 · 파일 이름. Python 은 os.walk
    (surrogateescape)로 그 폴더 안까지 걷고, 그 이름을 세고(상한 · 바이트 · 충돌 · 건너뜀),
    글롭은 escape 된 바이트 하나를 글자 하나로 맞추고, 정렬은 코드 포인트 순서다(바이트 순서가
    아니다). 맞은 이름을 묶음에 쓰려 하면 `check_path` 가 `UnicodeEncodeError` 를 내 `failed` +
    `upload_failed` 와 `lane: #7 artifacts: UnicodeEncodeError` 한 줄이다. 그 앞의 경로 규칙
    (역슬래시 · `.git` · 경로 길이 · 조각 길이)에 먼저 걸리면 `PolicyError` 다(P6-2 G7). cargo
    `collect::tests::p6_g1_` 가 같은 행을 Rust 의 가짜 목록에 먹인다."""
    doc = json.loads((VECTORS / "bundle.json").read_text(encoding="utf-8"))
    assert len(doc["walks"]) == 19
    for row in doc["walks"]:
        got = walk_outcome(row, tmp_path / row["id"], monkeypatch)
        want = {k: row[k] for k in ("expect", "queued", "log")}
        assert got == want, row["id"]
        assert list(got["expect"]) == list(row["expect"]), row["id"]  # 키 순서


@pytest.mark.slow
def test_p6_g1_the_rust_collector_walks_names_that_are_not_utf8(request):
    """P6-1 G1 — cargo `collect::tests::p6_g1_`: 벡터 `walks` 를 Rust 의 가짜 목록에 먹여 처분 ·
    큐에 실림 · 로그 줄이 Python 의 답과 같다(이름은 바이트로 다루고 문자열로 바꾸지 않는다)."""
    ran(request, "collect::tests::p6_g1_", 1)


@pytest.mark.slow
def test_p6_g7_a_name_that_breaks_check_path_fails_like_pythons_policy_error(request):
    """P6-2 G7 — cargo `collect::tests::p6_g7_`: 맞은 이름이 `check_path` 를 어기면(역슬래시를 품은
    이름, 폴더가 아닌 `.git` 파일, 너무 긴 경로 · 조각) Rust 도 Python 처럼 `failed` +
    `upload_failed` 와 `lane: #7 artifacts: PolicyError` 한 줄이다(`dropped` + `unsafe_path` 가
    아니다). 벡터 `dispositions` 의 두 행은 macOS 에서 진짜 파일, `walks` 의 다섯 행은
    가짜 목록이다."""
    ran(request, "collect::tests::p6_g7_", 1)


@pytest.mark.slow
def test_p6_g3_a_refused_bundle_put_finishes_with_upload_failed(request):
    """P6-1 G3 · RW18 (c) — cargo `collect::tests::p6_g3_`: 산출물 PUT 이 409 `job_closed` 면 묶음은
    `skipped`, 그 밖의 4xx 면 `failed` 이고 다시 올리지 않는다. 둘 다 finish 는 그 뒤에 한 번 가고
    처분은 `failed` + `upload_failed` 다(Python `_JobSender._refused` 의 짝)."""
    ran(request, "collect::tests::p6_g3_", 1)


@pytest.mark.slow
def test_p6_g4_the_start_sweep_ages_by_the_worker_clock(request):
    """P6-1 G4 — cargo `worker::tests::p6_g4_`: 시작 청소는 워커의 주입 시계로 7일을 재 오래된
    폴더만 지우고, 6일 된 폴더 · 파일 · 링크는 둔다(Python `_sweep_workspaces` 의 rmtree 는
    폴더가 아닌 것에서 실패하고 넘어간다)."""
    ran(request, "worker::tests::p6_g4_", 1)


@pytest.mark.slow
def test_p6_g5_a_death_between_bundle_and_finish_record_sends_neither(request):
    """P6-1 G5 — cargo `worker::tests::p6_g5_`: 묶음을 큐에 `pending` 으로 저장한 뒤 finish 기록
    전에 죽으면, 다음 시작은 그 세션을 죽은 세션으로 읽어 로그만 보내고 묶음 · finish 는 보내지
    않는다. 등록이 그 세션을 넘긴 뒤의 시작도 마찬가지다."""
    ran(request, "worker::tests::p6_g5_", 1)


@pytest.mark.slow
def test_p6_t1_a_host_command_ends_at_its_timeout_even_if_a_grandchild_holds_stdout(request):
    """P6-1 T1 — cargo `host::tests::p6_t1_`: 호스트 사실 명령의 손자가 stdout 을 쥐고 남아도
    시한에서 None 이고(Python `subprocess.run(timeout=)`), 그 명령의 그룹을 끝내 손자도 남지
    않는다."""
    ran(request, "host::tests::p6_t1_", 1)


@pytest.mark.slow
def test_triage1_l3_a_host_command_kills_its_group_before_it_reaps_the_leader(request):
    """triage-1 L3 — cargo `host::tests::triage1_l3_`: 손자가 stdout 을 쥐고 시한을 넘긴 호스트
    명령은 우두머리를 거두기 전에 그룹을 끝낸다. 거둔 뒤의 killpg 는 다시 쓰인 남의 그룹 번호에
    갈 수 있다."""
    ran(request, "host::tests::triage1_l3_", 1)


@pytest.mark.slow
def test_p6_t4_a_probe_leaves_the_kill_list_before_its_leader_is_reaped(request):
    """P6-1 T4 — cargo `probe::tests::p6_t4_`: 프로브 우두머리는 끝낼 목록에서 빠진 뒤에야
    거둔다. 그래서 exec 직전의 kill_probes 가 재사용된 pgid 를 죽이지 않는다."""
    ran(request, "probe::tests::p6_t4_", 1)


@pytest.mark.slow
def test_rw18_the_artifact_collector_is_pythons(request):
    """RW18 (a)(b)(c) · RW12 (b) — 묶음 바이트가 Python `tarfile` GNU 꼴과 같고(벡터 `bundle`),
    글롭 · 충돌 · 경로 규칙이 같다, 링크 · 하드 링크 · `.git` 은 모으지 않고 센다, 상한 · 예산 ·
    충돌은 묶음째 `dropped`, 닻 내린 열기는 링크 · FIFO 를 따르지 않는다, PUT 은
    `Content-Length` 와 세션 머리로 흘려 보내고 3xx 는 따르지 않는다, 4 MiB 묶음을 `read` 한 번에
    64 KiB 넘게 달라고 하지 않는다(통째로 메모리에 올리지 않음), 처분 키는 Python 과 같은 순서,
    처분 표(벡터 `dispositions` · `finish_dispositions`, `rw18_f50_`)가 Python 의 답과 같다."""
    ran(request, "collect::tests::rw", 14)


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
    ran(request, "collect::tests::rl22_", 3)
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
