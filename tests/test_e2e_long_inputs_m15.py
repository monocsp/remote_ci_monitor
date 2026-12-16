"""M15 PR1 e2e — 진짜 `rcm serve` 와 `rcm` 하위 프로세스로 본 긴 입력 선언 `max_length`
(명세 `docs/m15-workplan.md` §4.1 · 행 RQ1 · RQ4 · RQ5 · RQ46 · RQ58 · RQ60, 다시 돌리기는 RQ1).

`tests/test_e2e_worker.py` 의 `Stack`(서버 · 토큰 · 워커)에 이 파일의 프리셋을 덧붙여 쓴다.

- `p`: 로컬 레인. 입력 `chunks`(`max_length = 4096`)의 바이트 수와 cksum 을 로그에 찍는다
- `pw`: `p` 와 같은 일을 풀 `linux`(원격 워커)에서 한다
- `pq`: 풀 `linux` 인데 워커를 띄우지 않아 잡이 큐에 머문다(합류 · 상태 문서 크기)
- `wide`: 선언 없는 string 입력 22개(본문 64 KiB 한도를 넘기는 모양)
- `p46`: 선언 3072 + 선언 없는 넷(합 4096)

기준 커밋에서는 설정의 `max_length` 를 몰라 서버가 서지 못해 모든 시험이 설정 단계에서 빨갛다.
그 까닭은 「선언 키가 없다」 하나다.
"""

from __future__ import annotations

import http.client
import json
import sqlite3
import subprocess
from pathlib import Path
from typing import Any

import pytest

from remote_ci_monitor import cli
from remote_ci_monitor import client as client_mod
from test_e2e_worker import Stack, last_json, rcm

WIDE_NAMES = [f"i{n:02d}" for n in range(1, 23)]
P46_PLAIN = ["s1", "s2", "s3", "s4"]
SCRIPT = 'printf %s "$RCM_INPUT_CHUNKS" | wc -c; printf %s "$RCM_INPUT_CHUNKS" | cksum'
EMOJI = "\U0001f600"


def preset_toml(
    name: str, argv: list[str], inputs: list[tuple[str, int | None]], pool: str | None = None
) -> str:
    out = f'\n[[presets]]\nname = "{name}"\nargv = {json.dumps(argv)}\ntimeout_seconds = 60\n'
    if pool is not None:
        out += f'pool = "{pool}"\n'
    for input_name, limit in inputs:
        out += f'[[presets.inputs]]\nname = "{input_name}"\ntype = "string"\n'
        if limit is not None:
            out += f"max_length = {limit}\n"
    return out


PRESETS_TOML = (
    preset_toml("p", ["sh", "-c", SCRIPT], [("chunks", 4096)])
    + preset_toml("pw", ["sh", "-c", SCRIPT], [("chunks", 4096)], pool="linux")
    + preset_toml("pq", ["true"], [("chunks", 4096)], pool="linux")
    + preset_toml("wide", ["true"], [(n, None) for n in WIDE_NAMES])
    + preset_toml("p46", ["true"], [("chunks", 3072)] + [(n, None) for n in P46_PLAIN])
)


class LongLab:
    """서버 하나(+ 원할 때 원격 파이썬 워커) 와 작업 폴더 하나."""

    def __init__(self, tmp_path: Path, *, worker: bool = False):
        tmp_path.mkdir(parents=True, exist_ok=True)
        self.stack = Stack(tmp_path)
        cfg = self.stack.server.config
        cfg.write_text(cfg.read_text() + PRESETS_TOML)
        self.tree = tmp_path / "tree"
        self.tree.mkdir()
        (self.tree / "a.txt").write_text("hello\n")
        if worker:
            self.stack.start()
        else:
            self.stack.server.start()

    @property
    def env(self) -> dict[str, str]:
        return self.stack.env

    def run(self, preset: str, *flags: str, **inputs: str):
        args = [arg for k, v in inputs.items() for arg in ("-f", f"{k}={v}")]
        return rcm("run", preset, *flags, *args, env=self.env, cwd=self.tree, timeout=120)

    def submit(self, preset: str, **inputs: str) -> dict[str, Any]:
        out = self.run(preset, "--no-wait", "--no-join", **inputs)
        assert out.returncode == 0, out.stderr
        return last_json(out.stdout)

    def job_count(self) -> int:
        path = self.stack.server.data_dir / "rcm.sqlite3"
        conn = sqlite3.connect(f"file:{path}?mode=ro", uri=True)
        try:
            return int(conn.execute("SELECT COUNT(*) FROM jobs").fetchone()[0])
        finally:
            conn.close()

    def log(self, job_id: int) -> str:
        return (self.stack.server.data_dir / "jobs" / str(job_id) / "log.txt").read_text()

    def teardown(self) -> None:
        self.stack.teardown()


@pytest.fixture
def lab(tmp_path):
    made: list[LongLab] = []

    def make(sub: str = "lab", **kw: Any) -> LongLab:
        item = LongLab(tmp_path / sub, **kw)
        made.append(item)
        return item

    yield make
    for item in made:
        item.teardown()


def commas(n: int) -> str:
    return ("ab," * (n // 3 + 1))[:n]


def mixed(n: int = 4096) -> str:
    """한글 · ASCII · astral 을 섞은 정확히 n 글자."""
    unit = "가나다abc" + EMOJI
    return (unit * (n // len(unit) + 1))[:n]


def cksum_of(value: str) -> list[str]:
    out = subprocess.run(["cksum"], input=value.encode(), capture_output=True, timeout=10)
    return out.stdout.decode().split()


def printed(log: str, value: str) -> tuple[list[str], list[str]]:
    """잡이 로그에 찍은 줄에서 (바이트 수 줄, cksum 줄)을 찾는다."""
    want_bytes = [str(len(value.encode()))]
    want_sum = cksum_of(value)
    rows = [ln.split() for ln in log.splitlines()]
    assert want_bytes in rows, (want_bytes, log[-500:])
    assert want_sum in rows, (want_sum, log[-500:])
    return want_bytes, want_sum


# ── RQ1 ──────────────────────────────────────────────────────────────────────


def test_rq1_declared_4096_runs_and_4097_is_refused_everywhere(lab):
    lb = lab()
    value = commas(4096)
    sub = lb.submit("p", chunks=value)
    done = lb.stack.wait_terminal(int(sub["job_id"]), 40)
    assert done["state"] == "succeeded", done
    assert done["inputs"]["chunks"] == value
    printed(lb.log(int(sub["job_id"])), value)
    # 4097 글자는 보내기 전에 거절된다 — 종료 2 · 잡 수 그대로
    before = lb.job_count()
    out = lb.run("p", "--no-wait", "--no-join", chunks=commas(4097))
    assert out.returncode == 2, out.stderr
    assert "preset 'p' input 'chunks': value longer than 4096 characters" in out.stderr
    assert lb.job_count() == before
    # 예상 시간 질의도 같은 상한을 쓴다
    eta = rcm("eta", "p", "-f", f"chunks={value}", env=lb.env, cwd=lb.tree, timeout=60)
    assert eta.returncode == 0, eta.stderr


# 다시 돌리기는 재사용 잡에만 선다 — 서버 장치는 재사용 시험들의 `M5nServer` 다
def test_rq1_run_again_takes_4096(tmp_path):
    import test_reuse_submit_m11 as base
    from test_reuse_submit_m11 import mktree, reused_of, snap_of, tree_job
    from test_run_again_m11 import run_again
    from test_server_m5n import M5nServer

    chunky = preset_toml("chunky", ["sh", "-c", "echo chunky"], [("chunks", 4096)])
    srv = M5nServer(tmp_path, presets=base.PRESETS + chunky)
    try:
        srv.reported(base.WORKER, pool="default", host_key=base.HOST_C)
        snap = snap_of(mktree(tmp_path))
        value = commas(4096)
        a, _ = tree_job(srv, snap, "chunky", inputs={"chunks": value})
        assert srv.claimed(base.WORKER) == a
        srv.clock.advance(5)
        assert srv.finish(base.WORKER, a, "succeeded", exit_code=0)[0] == 200
        srv.clock.advance(5)
        b, resp = tree_job(
            srv, snap, "chunky", token="bob", label="bob@desk", inputs={"chunks": value}
        )
        assert reused_of(resp)["job_id"] == a, resp
        status, again = run_again(srv, b, "bob")
        assert status == 200, again
        assert srv.store.get_job(again["job_id"]).inputs == {"chunks": value}
    finally:
        srv.close()


# ── RQ4 ──────────────────────────────────────────────────────────────────────


def test_rq4_body_size_cases(lab):
    lb = lab()
    # (a) 12 바이트로 풀리는 astral 4096 글자 — 본문 64 KiB 안이다
    astral = EMOJI * 4096
    a = lb.submit("p", chunks=astral)
    assert lb.stack.job(int(a["job_id"]))["inputs"]["chunks"] == astral
    # (b) JSON 에서 두 바이트로 풀리는 문자
    quotes = '"\\' * 2048
    b = lb.submit("p", chunks=quotes)
    assert lb.stack.job(int(b["job_id"]))["inputs"]["chunks"] == quotes
    # (c) 선언 없는 22개 입력이 각각 256 글자: 본문이 64 KiB 를 넘어 서버가 413 으로 거절한다
    before = lb.job_count()
    out = lb.run("wide", "--no-wait", "--no-join", **{n: EMOJI * 256 for n in WIDE_NAMES})
    assert out.returncode == 2, out.stderr
    assert "submit failed:" in out.stderr, out.stderr
    assert lb.job_count() == before
    # (d) 65537 바이트 본문은 413 이고 서버 로그에 Traceback 이 없다
    conn = http.client.HTTPConnection("127.0.0.1", lb.stack.server.port, timeout=15)
    head, tail = b'{"preset": "p", "pad": "', b'"}'
    body = head + b"x" * (65537 - len(head) - len(tail)) + tail
    assert len(body) == 65537
    conn.request(
        "POST",
        "/jobs",
        body=body,
        headers={
            "Authorization": f"Bearer {lb.stack.client_token}",
            "Content-Type": "application/json",
            "Content-Length": str(len(body)),
        },
    )
    resp = conn.getresponse()
    text = resp.read().decode(errors="replace")
    conn.close()
    assert resp.status == 413, (resp.status, text)
    assert "JSON body larger than 65536 bytes" in text, text
    assert lb.job_count() == before
    assert "Traceback" not in lb.stack.server.log_text()


# ── RQ5 ──────────────────────────────────────────────────────────────────────


def test_rq5_long_values_differing_after_256_do_not_join(lab):
    lb = lab()
    x = "a" * 300 + "1" + "a" * 3795
    y = "a" * 300 + "2" + "a" * 3795
    assert len(x) == len(y) == 4096 and x[:256] == y[:256]
    # 워커가 없어 첫 잡은 큐에 머문다 — 합류할 수 있는 상태다
    first = last_json(lb.run("pq", "--no-wait", chunks=x).stdout)
    second = last_json(lb.run("pq", "--no-wait", chunks=y).stdout)
    assert first["joined"] is False and second["joined"] is False, (first, second)
    assert first["job_id"] != second["job_id"]
    assert lb.stack.job(int(first["job_id"]))["inputs"]["chunks"] == x
    assert lb.stack.job(int(second["job_id"]))["inputs"]["chunks"] == y
    again = last_json(lb.run("pq", "--no-wait", chunks=x).stdout)
    assert again["joined"] is True and again["job_id"] == first["job_id"], again


# ── RQ46 ─────────────────────────────────────────────────────────────────────


def test_rq46_declared_preset_worst_body_stays_under_64_kib(lab, monkeypatch, tmp_path, capsys):
    lb = lab()
    home = tmp_path / "inproc-home"
    home.mkdir()
    monkeypatch.setenv("HOME", str(home))
    for var in ("XDG_CONFIG_HOME", "XDG_STATE_HOME", "RCM_LABEL", "RCM_CONFIG"):
        monkeypatch.delenv(var, raising=False)
    monkeypatch.setenv("RCM_SERVER", lb.stack.server.url)
    monkeypatch.setenv("RCM_TOKEN", lb.stack.client_token)
    sizes: list[int] = []
    real = client_mod.Client._request_once

    def recording(self, method, path, *, json_body=None, **kw):
        if method == "POST" and path == "/jobs":
            sizes.append(len(json.dumps(json_body).encode()))
        return real(self, method, path, json_body=json_body, **kw)

    monkeypatch.setattr(client_mod.Client, "_request_once", recording)
    inputs = {"chunks": EMOJI * 3072, **{n: EMOJI * 256 for n in P46_PLAIN}}
    flags = [arg for k, v in inputs.items() for arg in ("-f", f"{k}={v}")]
    code = cli.main(["run", "p46", "--dir", str(lb.tree), "--no-wait", "--no-join", *flags])
    assert code == 0
    assert len(sizes) == 1 and 40_000 < sizes[0] < 65_536, sizes  # 최악의 선언 · 413 이 아니다
    job_id = int(last_json(capsys.readouterr().out)["job_id"])
    assert lb.stack.job(job_id)["inputs"] == inputs


# ── RQ58 ─────────────────────────────────────────────────────────────────────


@pytest.mark.slow
def test_rq58_long_astral_value_reaches_local_lane_and_python_worker(lab):
    value = mixed(4096)
    assert len(value) == 4096 and len(value.encode()) > 4096
    local = lab("local")
    sub = local.submit("p", chunks=value)
    assert local.stack.wait_terminal(int(sub["job_id"]), 40)["state"] == "succeeded"
    printed(local.log(int(sub["job_id"])), value)
    remote = lab("remote", worker=True)
    sub = remote.submit("pw", chunks=value)
    assert remote.stack.wait_terminal(int(sub["job_id"]), 60)["state"] == "succeeded"
    printed(remote.log(int(sub["job_id"])), value)


# ── RQ60 ─────────────────────────────────────────────────────────────────────


def queued_ids(lb: LongLab, values: list[str]) -> list[int]:
    return [int(lb.submit("pq", chunks=v)["job_id"]) for v in values]


def one_screen(lb: LongLab, *argv: str) -> list[str]:
    out = rcm(*argv, env=lb.env, cwd=lb.tree, timeout=60)
    assert out.returncode == 0, out.stderr
    return out.stdout.splitlines()


@pytest.mark.slow
def test_rq60_status_size_grows_only_by_the_values_and_cli_lines_do_not(lab):
    longs = [f"{n:02d}" + "q" * 4094 for n in range(20)]
    shorts = [f"{n:02d}" for n in range(20)]
    big, small = lab("big"), lab("small")
    queued_ids(big, longs)
    queued_ids(small, shorts)

    def raw(lb: LongLab) -> bytes:
        status, doc = lb.stack.server.get("/api/status", lb.stack.client_token)
        assert status == 200
        return json.dumps(doc).encode()

    grown = len(raw(big)) - len(raw(small))
    # 값은 큐 줄에 한 번씩만 실린다 — 두 번 실리면 이 한도를 넘는다
    assert grown <= sum(len(json.dumps(v)) for v in longs), grown
    for argv in (("jobs",), ("top",)):
        long_lines = one_screen(big, *argv)
        short_lines = one_screen(small, *argv)
        assert not [ln for ln in long_lines if "q" * 100 in ln], argv
        assert max(map(len, long_lines)) <= max(map(len, short_lines)) + 8, argv
