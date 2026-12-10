"""M10 PR1 — 끊기 표식 · 알리미 잠금 · 표식을 지키는 워커(§4.3 · §4.5, §13 15 행).

표식 파일 `left.json` 은 토큰 값을 싣지 않고 토큰의 sha256 으로 그 토큰과 짝지어진다. 다시 짝지어
새 토큰을 받으면 옛 표식은 무시된다.
"""

from __future__ import annotations

import errno
import fcntl
import json
import os
import stat
from pathlib import Path

import pytest

from m10_system_guard import refuse_real_system  # noqa: F401
from remote_ci_monitor import leave_marker as lm

T1, T2 = "tok-one-aaaaaaaa", "tok-two-bbbbbbbb"


def write_config(folder: Path, token: str | None, data: Path, name: str = "worker.toml") -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    path = folder / name
    lines = ['server = "http://127.0.0.1:9"', f'data_dir = "{data}"']
    if token is not None:
        lines.append(f'token = "{token}"')
    path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    path.chmod(0o600)
    return path


def mark(data: Path, token: str, state: str = "left", **extra) -> None:
    data.mkdir(parents=True, exist_ok=True)
    err = lm.write_marker(
        data,
        server="http://127.0.0.1:9",
        name="build-01",
        token_sha256=lm.token_sha256(token),
        at="2026-12-04T00:00:00Z",
        state=state,
        proven=True,
        **extra,
    )
    assert err is None


def test_lv34_a_marker_is_tied_to_the_token_by_its_sha256_and_never_holds_it(tmp_path):
    mark(tmp_path, T1)
    raw = (tmp_path / "left.json").read_text()
    assert T1 not in raw
    assert json.loads(raw)["token_sha256"] == lm.token_sha256(T1)
    assert stat.S_IMODE((tmp_path / "left.json").stat().st_mode) == 0o600
    assert lm.marker_for(tmp_path, T1)["state"] == "left"
    # 다시 짝지어 새 토큰을 받았다 — 옛 표식은 없는 것이다
    assert lm.marker_for(tmp_path, T2) is None


@pytest.mark.parametrize(
    "text",
    [
        "not json",
        "[]",
        '{"v": 2, "server": "s", "name": "n", "token_sha256": "' + "a" * 64 + '"}',
        '{"v": 1, "server": "s", "name": "n", "token_sha256": "short", "at": "x", "state": "left"}',
        '{"v": 1, "server": "s", "name": "n", "token_sha256": "' + "a" * 64 + '", "at": "x", '
        '"state": "gone", "proven": null, "blocked": []}',
    ],
)
def test_lv34_a_marker_of_the_wrong_shape_is_no_marker(tmp_path, text):
    (tmp_path / "left.json").write_text(text)
    assert lm.read_marker(tmp_path) is None


def test_lv162_a_marker_that_cannot_be_written_is_an_error_value_not_a_crash(tmp_path, monkeypatch):
    tmp_path = tmp_path / "data"
    tmp_path.mkdir()
    real = os.replace

    def full(src, dst):
        raise OSError(errno.ENOSPC, "no space")

    monkeypatch.setattr(os, "replace", full)
    err = lm.write_marker(
        tmp_path,
        server="s",
        name="n",
        token_sha256=lm.token_sha256(T1),
        at="x",
        state="left",
        proven=None,
    )
    monkeypatch.setattr(os, "replace", real)
    assert isinstance(err, OSError) and err.errno == errno.ENOSPC
    assert not (tmp_path / "left.json").exists()
    assert [p.name for p in tmp_path.iterdir()] == [], "no half-written file stays"


def test_lv141_the_notifier_lock_tells_mine_held_and_unknown_apart(tmp_path, monkeypatch):
    path = tmp_path / "left.lock"
    state, fd = lm.notifier_lock(path)
    assert state == "mine" and isinstance(fd, int)
    assert stat.S_IMODE(path.stat().st_mode) == 0o600
    assert lm.notifier_lock(path) == ("held", None)
    os.close(fd)
    assert lm.notifier_lock(path)[0] == "mine"

    def odd(fd_, op):
        raise OSError(errno.ENOLCK, "no locks")

    monkeypatch.setattr(fcntl, "flock", odd)
    other = tmp_path / "other.lock"
    assert lm.notifier_lock(other) == ("unknown", None)


def test_lv148_the_beat_moves_the_lock_files_mtime_without_locking_it(tmp_path):
    path = tmp_path / "left.lock"
    path.write_text("")
    os.utime(path, (1000, 1000))
    assert lm.beat(path) is None
    assert path.stat().st_mtime > 1_000_000
    missing = tmp_path / "gone" / "left.lock"
    assert isinstance(lm.beat(missing), OSError)


@pytest.mark.parametrize(
    ("marker_token", "state", "file_token", "want"),
    [
        (T1, "left", T1, True),  # LV164 첫째
        (T1, "leaving", T1, False),  # 둘째 — 아직 메인에 알리는 중이다
        (T1, "left", T2, False),  # 셋째 — 토큰이 다르다
        (None, "left", T1, False),  # 표식이 없다
        (T1, "left", None, False),  # 파일에 토큰이 없다(env 는 보지 않는다)
    ],
)
def test_lv164_left_config_is_true_only_for_a_left_marker_that_matches_the_files_token(
    tmp_path, monkeypatch, marker_token, state, file_token, want
):
    monkeypatch.setenv("RCM_WORKER_TOKEN", T1)  # env 는 보지 않는다
    data = tmp_path / "data"
    config = write_config(tmp_path / "cfg", file_token, data)
    data.mkdir()
    if marker_token is not None:
        mark(data, marker_token, state)
    assert lm.left_config(config) is want


def test_lv164_left_config_is_false_for_an_unreadable_config_or_marker(tmp_path):
    assert lm.left_config(tmp_path / "missing.toml") is False
    data = tmp_path / "data"
    config = write_config(tmp_path / "cfg", T1, data)
    data.mkdir()
    (data / "left.json").write_text("{")
    assert lm.left_config(config) is False
    config.write_text("not = [toml")
    assert lm.left_config(config) is False
