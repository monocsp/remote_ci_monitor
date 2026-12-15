"""M13 PR3 — 도우미 `worker_helper` 의 Python 쪽(RP199 와 뼈대).

도우미는 `rcmw` 가 자식으로 띄우는 Python 프로세스다(§4.6). 시작 메시지 한 줄을 stdin 으로
받아 일하고 stdout 에 한 줄짜리 JSON 으로 답한다. 이 시험은 같은 프로세스에서 부른다 —
진짜 `rcmw` 와 붙이는 것은 `tests/test_e2e_pair_move_rust_m13.py` 다.
"""

from __future__ import annotations

import hashlib
import io
import json
import subprocess
import sys
import time
from pathlib import Path

import pytest

import remote_ci_monitor
from remote_ci_monitor import cli, worker_helper
from test_pairing_client import Coordinator, Recorder

PAIR_TOKEN = "tok-helper"


@pytest.fixture
def rec():
    r = Recorder()
    yield r
    r.close()


def sha(text: str) -> str:
    return hashlib.sha256(text.encode()).hexdigest()


def write_config(tmp_path: Path, server: str, coord: Coordinator, token: str = PAIR_TOKEN) -> Path:
    path = tmp_path / "worker.toml"
    path.write_text(
        f'server = "{server}"\ntoken = "{token}"\npair_secret = "{coord.pair_secret}"\n'
        f'implementation = "rust"\ndata_dir = "{tmp_path / "wd"}"\n',
        encoding="utf-8",
    )
    path.chmod(0o600)
    return path


def start_message(token: str, **extra) -> dict:
    return {
        "v": 1,
        "kind": "discover",
        "session_id": "0" * 32,
        "server": "http://192.0.2.10:8787",
        "token_sha256": sha(token),
        "last_ok": 1764800000,
        "reason": None,
        **extra,
    }


def tree_bytes(root: Path) -> dict[str, bytes]:
    return {
        str(p.relative_to(root)): p.read_bytes() for p in sorted(root.rglob("*")) if p.is_file()
    }


# ── 띄우는 명령(§4.6 「띄우기」) ──────────


def test_rp107_the_launch_command_names_the_package_folder_and_carries_no_secret():
    argv = worker_helper.helper_argv()
    folder = str(Path(remote_ci_monitor.__file__).resolve().parent.parent)
    assert argv[:3] == [sys.executable, "-P", "-c"]
    assert argv[3] == worker_helper.HELPER and argv[4] == folder
    assert len(argv) == 5
    assert len(worker_helper.HELPER.strip().splitlines()) == 4
    assert "remote_ci_monitor.worker_helper" in worker_helper.HELPER or (
        "worker_helper" in worker_helper.HELPER and "main()" in worker_helper.HELPER
    )
    assert "RESTART" not in worker_helper.HELPER  # 설치본을 부르고 따라가기를 다시 하지 않는다


def test_rp199_a_helper_whose_token_differs_does_nothing(rec, tmp_path):
    # RP199 — 설정 파일의 토큰이 시작 메시지의 token_sha256 과 다르면 요청 0건 · 바이트 그대로 ·
    # ok:false. 그사이 다시 짝지은 컴퓨터에서 옛 워커의 도우미가 새 신원으로 일하지 않게 하는 장치다
    coord = Coordinator()
    cfg_path = write_config(tmp_path, rec.url, coord, token="tok-new")
    (tmp_path / "wd").mkdir()
    (tmp_path / "wd" / "keep.txt").write_text("kept")
    before = tree_bytes(tmp_path)
    out: list[dict] = []
    code = worker_helper.run_helper(
        "discover",
        start_message("tok-old"),  # 부모가 뜰 때의 토큰 — 지금 파일은 다르다
        ["worker", "--config", str(cfg_path)],
        out.append,
    )
    assert code == 0
    assert [m["type"] for m in out] == ["done"] and out[0]["ok"] is False, out
    assert out[0]["v"] == 1 and isinstance(out[0]["line"], str) and out[0]["line"]
    assert rec.seen == []
    assert tree_bytes(tmp_path) == before


def test_rp199_low10_discover_compares_with_the_running_identity_env_first(
    rec, tmp_path, monkeypatch
):
    # LOW 10 — rcmw 는 돌고 있는 워커의 토큰(config.py 의 풀이: env 가 먼저)의 sha256 을 보낸다.
    # discover · ssh 는 같은 풀이로 견준다. 파일 토큰과 다른 env 가 함께 있어도 다시 찾기가 산다
    coord = Coordinator()
    monkeypatch.setenv("RCM_WORKER_TOKEN", "tok-env")
    cfg_path = write_config(tmp_path, rec.url, coord, token=PAIR_TOKEN)
    monkeypatch.setattr(cli, "_paired_candidates", lambda timeout=1.5: ["http://192.0.2.20:8787"])
    out: list[dict] = []
    worker_helper.run_helper(
        "discover", start_message("tok-env"), ["worker", "--config", str(cfg_path)], out.append
    )
    assert out == [{"v": 1, "type": "found", "urls": ["http://192.0.2.20:8787"]}]
    out.clear()
    worker_helper.run_helper(
        "discover", start_message(PAIR_TOKEN), ["worker", "--config", str(cfg_path)], out.append
    )
    assert out and out[0]["type"] == "done" and out[0]["ok"] is False  # 돌고 있는 것은 env 의 토큰


# ── discover(§4.6 의 종류 표) ──────────


def test_pr3_discover_answers_with_the_candidates_of_the_mdns_search(rec, tmp_path, monkeypatch):
    coord = Coordinator()
    cfg_path = write_config(tmp_path, rec.url, coord)
    seen_timeouts: list[float] = []

    def fake(timeout: float = 1.5) -> list[str]:
        seen_timeouts.append(timeout)
        return ["http://192.0.2.20:8787", "http://192.0.2.30:8787"]

    monkeypatch.setattr(cli, "_paired_candidates", fake)
    out: list[dict] = []
    code = worker_helper.run_helper(
        "discover", start_message(PAIR_TOKEN), ["worker", "--config", str(cfg_path)], out.append
    )
    assert code == 0
    assert out == [
        {"v": 1, "type": "found", "urls": ["http://192.0.2.20:8787", "http://192.0.2.30:8787"]}
    ]
    assert rec.seen == []  # 도우미는 서버에 묻지 않는다 — hello 와 판정은 rcmw 가 한다


def test_pr3_a_search_that_raises_is_found_nothing(rec, tmp_path, monkeypatch):
    coord = Coordinator()
    cfg_path = write_config(tmp_path, rec.url, coord)

    def boom(timeout: float = 1.5) -> list[str]:
        raise OSError("no multicast")

    monkeypatch.setattr(cli, "_paired_candidates", boom)
    out: list[dict] = []
    worker_helper.run_helper(
        "discover", start_message(PAIR_TOKEN), ["worker", "--config", str(cfg_path)], out.append
    )
    assert out == [{"v": 1, "type": "found", "urls": []}]


def test_pr3_an_unknown_kind_ends_with_ok_false(tmp_path):
    out: list[dict] = []
    worker_helper.run_helper("nothing", start_message(PAIR_TOKEN), ["worker"], out.append)
    assert out[0]["type"] == "done" and out[0]["ok"] is False


# ── stdin · stdout 의 틀(64 KiB · JSON) ──────────


def run_main(argv: list[str], stdin_text: str):
    stdin = io.StringIO(stdin_text)
    stdout = io.StringIO()
    code = worker_helper.main(argv, stdin=stdin, stdout=stdout, watch=False)
    return code, [json.loads(line) for line in stdout.getvalue().splitlines()]


def test_pr3_main_reads_one_start_line_and_answers_in_lines(rec, tmp_path, monkeypatch):
    coord = Coordinator()
    cfg_path = write_config(tmp_path, rec.url, coord)
    monkeypatch.setattr(cli, "_paired_candidates", lambda timeout=1.5: [])
    code, out = run_main(
        ["discover", "--", "worker", "--config", str(cfg_path)],
        json.dumps(start_message(PAIR_TOKEN)) + "\n",
    )
    assert code == 0 and out == [{"v": 1, "type": "found", "urls": []}]


@pytest.mark.parametrize(
    "text",
    [
        pytest.param("", id="empty"),
        pytest.param("not json\n", id="not-json"),
        pytest.param("[1]\n", id="not-an-object"),
        pytest.param(json.dumps({"v": 2}) + "\n", id="wrong-version"),
        pytest.param("x" * (worker_helper.LINE_MAX + 10) + "\n", id="line-too-long"),
    ],
)
def test_pr3_a_bad_start_line_ends_with_ok_false(text):
    code, out = run_main(["discover", "--", "worker"], text)
    assert out and out[-1]["type"] == "done" and out[-1]["ok"] is False


# ── 부모 보기(RP111 의 Python 쪽 몸통) ──────────


def test_pr4_the_start_line_is_read_before_the_parent_watch_can_eat_it():
    # M13 PR4 — 부모 보기는 stdin 에 읽을 것이 있으면 버린다. 시작 줄을 읽기 전에 그 스레드가 돌면
    # 시작 메시지를 삼켜 도우미가 영영 멈춘다(rp129 의 간헐 정지). 줄을 먼저 읽고 스레드를 띄운다
    order: list[str] = []
    real = worker_helper._read_start

    def read(stdin):
        order.append("read")
        return real(stdin)

    watched = lambda **kw: order.append("watch")  # noqa: E731
    stdin = io.StringIO(json.dumps({"v": 1, "kind": "discover"}) + "\n")
    out = io.StringIO()
    old = (worker_helper._read_start, worker_helper.start_parent_watch)
    worker_helper._read_start, worker_helper.start_parent_watch = read, watched
    try:
        worker_helper.main(["discover", "--"], stdin=stdin, stdout=out, watch=True)
    finally:
        worker_helper._read_start, worker_helper.start_parent_watch = old
    assert order == ["read", "watch"], order


def test_rp111_the_parent_watch_ends_the_process_when_stdin_closes_or_the_parent_changes():
    # 시계 · 부모 pid · 끝내는 함수를 시험이 쥔다 — 진짜 sleep 도 진짜 종료도 없다
    ended: list[int] = []
    pids = iter([100, 100, 100, 1])
    state = {"stdin_closed": False}

    watch = worker_helper.ParentWatch(
        start_ppid=100,
        getppid=lambda: next(pids),
        stdin_closed=lambda: state["stdin_closed"],
        on_dead=ended.append,
    )
    assert watch.poll() is False and watch.poll() is False and watch.poll() is False
    assert watch.poll() is True and ended == [1]  # 부모가 바뀌었다
    ended.clear()
    watch = worker_helper.ParentWatch(
        start_ppid=100,
        getppid=lambda: 100,
        stdin_closed=lambda: state["stdin_closed"],
        on_dead=ended.append,
    )
    assert watch.poll() is False
    state["stdin_closed"] = True
    assert watch.poll() is True and ended == [1]  # stdin 이 닫혔다


@pytest.mark.slow
def test_rp111_a_real_helper_process_ends_when_its_stdin_is_closed(tmp_path):
    # 진짜 프로세스 하나 — stdin 을 닫으면 10초 안에 끝난다(부모 pid 가 같아도)
    script = (
        "import sys, time\n"
        f"sys.path.insert(0, {str(Path(remote_ci_monitor.__file__).resolve().parent.parent)!r})\n"
        "from remote_ci_monitor import worker_helper\n"
        "worker_helper.start_parent_watch()\n"
        "time.sleep(60)\n"
    )
    proc = subprocess.Popen(
        [sys.executable, "-P", "-c", script], stdin=subprocess.PIPE, stdout=subprocess.PIPE
    )
    try:
        time.sleep(0.3)
        assert proc.poll() is None
        assert proc.stdin is not None
        proc.stdin.close()
        proc.wait(timeout=10)
    finally:
        if proc.poll() is None:
            proc.kill()
            proc.wait()
    assert proc.returncode is not None
