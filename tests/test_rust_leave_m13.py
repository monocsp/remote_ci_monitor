"""M13 PR4 — 끊기와 치우기(§4.8)의 시험. 이 조각은 표식(RP208)이다.

Rust 쪽은 `cargo test marker::tests::rp208_` 를 감싼다. 두 구현은 같은 벡터를 읽는다.
"""

from __future__ import annotations

import fcntl
import hashlib
import json
import os
from pathlib import Path

import pytest

import rust_tool
from m10_system_guard import refuse_real_system  # noqa: F401  (픽스처)
from remote_ci_monitor import leave_marker, worker_helper

VECTOR = Path(__file__).parent / "vectors" / "pairing" / "left_marker.json"


def rows() -> list[dict]:
    return json.loads(VECTOR.read_text(encoding="utf-8"))["rows"]


def test_rp208_python_answers_every_row_of_the_vector(tmp_path):
    # RP208 — M10 의 leave_marker 가 벡터의 표와 같은 답을 낸다
    assert len(rows()) >= 7
    for i, row in enumerate(rows()):
        folder = tmp_path / str(i)
        folder.mkdir()
        if "file" in row:
            (folder / leave_marker.MARKER_NAME).write_text(row["file"], encoding="utf-8")
        if "symlink_to" in row:
            (folder / "real.json").write_text(row["symlink_to"], encoding="utf-8")
            (folder / leave_marker.MARKER_NAME).symlink_to(folder / "real.json")
        got = leave_marker.read_marker(folder)
        sha = row["token_sha256"]
        state = got["state"] if got is not None and got["token_sha256"] == sha else None
        assert state == row["state"], row["id"]


@pytest.mark.skipif(not rust_tool.AVAILABLE, reason=rust_tool.SKIP_REASON)
@pytest.mark.slow
def test_rp208_marker_rs_answers_every_row_of_the_vector(request):
    # RP208 — marker.rs 가 같은 표에 같은 답을 낸다
    passed, output = rust_tool.cargo_test("marker::tests::rp208_", request)
    assert passed >= 2, output[-3000:]


# ── 도우미 `cleanup`(RP125 · RP127 · RP231) ─────────────────────────────────────────────────────

TOKEN = "tok-cleanup"
OWN = "1" * 32
DEAD = "2" * 32


def _box(home: Path) -> tuple[Path, Path]:
    config = home / ".config" / "rcm" / "worker.toml"
    config.parent.mkdir(parents=True)
    data = home / ".local" / "share" / "rcm-worker"
    data.mkdir(parents=True)
    config.write_text(
        f'server = "http://127.0.0.1:9"\ntoken = "{TOKEN}"\ndata_dir = "{data}"\nname = "w1"\n'
        'implementation = "rust"\n',
        encoding="utf-8",
    )
    config.chmod(0o600)
    return config, data


def _start(token: str = TOKEN, **extra) -> dict:
    return {
        "v": 1,
        "kind": "cleanup",
        "session_id": OWN,
        "server": "http://127.0.0.1:9",
        "token_sha256": hashlib.sha256(token.encode()).hexdigest(),
        "last_ok": None,
        "reason": "token_rejected",
        **extra,
    }


def _session(data: Path, name: str) -> Path:
    folder = data / "worker-sessions" / name
    folder.mkdir(parents=True)
    (folder / "lock").write_bytes(b"")
    return folder


def _run(config: Path, start: dict) -> list[dict]:
    out: list[dict] = []
    worker_helper.run_helper("cleanup", start, ["worker", "--config", str(config)], out.append)
    return out


def test_rp125_a_cleanup_with_the_parents_session_lock_held_is_not_a_live_worker(
    refuse_real_system,  # noqa: F811
):
    # RP125 — 부모의 세션 잠금은 쥔 채로 두고 죽은 세션은 잠금이 놓여 있다 → worker.toml 이 지워진다
    config, data = _box(refuse_real_system)
    own = _session(data, OWN)
    _session(data, DEAD)
    fd = os.open(own / "lock", os.O_RDWR)
    fcntl.flock(fd, fcntl.LOCK_EX | fcntl.LOCK_NB)
    try:
        out = _run(config, _start())
    finally:
        os.close(fd)
    assert out and out[-1]["type"] == "done", out
    assert not config.exists()


def test_rp127_files_outside_the_name_list_keep_their_bytes(refuse_real_system):  # noqa: F811
    # RP127 — 워커 data_dir 이 사용자 파일이 있는 다른 폴더다
    config, data = _box(refuse_real_system)
    (data / "notes.txt").write_bytes(b"mine\n")
    (data / "workspaces").mkdir()
    out = _run(config, _start())
    assert out and out[-1]["type"] == "done"
    assert (data / "notes.txt").read_bytes() == b"mine\n"
    assert not (data / "workspaces").exists()
    assert not config.exists()


def test_rp231_a_marker_of_another_token_is_rewritten_for_the_file_token(
    refuse_real_system,  # noqa: F811
):
    # RP231 — 다른 토큰의 표식이어도 worker.toml 의 토큰이 시작 메시지와 같으면 도우미가 바꿔 쓴다
    config, data = _box(refuse_real_system)
    leave_marker.write_marker(
        data,
        server="http://old",
        name="old",
        token_sha256="c" * 64,
        at="2026-12-01T00:00:00Z",
        state="left",
        proven=True,
    )
    out = _run(config, _start())
    assert out and out[-1]["type"] == "done"
    assert not config.exists()
