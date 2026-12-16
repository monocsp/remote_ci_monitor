"""M14 PR4 — 릴리스 비밀 저장소는 Windows 에서 접근 목록으로 비공개다 (`docs/m14-workplan.md`
§4.1, F10 · 1 차 검토 제안 (a)).

`os.fchmod` 는 Windows 에 없다 — 없는 함수를 부르면 비밀을 저장하는 순간 `AttributeError` 로 서버의
요청 하나가 죽는다. Windows 는 `winfiles.create_private`(첫 바이트 전부터 비공개인 파일)와
`make_private_folder` 를 쓰고, 이미 있는 폴더는 `private_problem` 으로 본다.

`pc` 는 `winapi.IS_WINDOWS` 를 켜고 `os.fchmod` 를 없애며 `winfiles` 를 흉내 낸다 — 어느 OS 에서나
돈다. `windows_only` 가 붙은 시험은 진짜 접근 목록을 읽는다.
"""

from __future__ import annotations

import os
import sys
from datetime import UTC, datetime
from pathlib import Path
from types import SimpleNamespace

import pytest

from remote_ci_monitor import winapi, winfiles
from remote_ci_monitor.release_secrets import SecretError, SecretStore
from test_release_secrets import TOKEN, profile

windows_only = pytest.mark.skipif(sys.platform != "win32", reason="real Windows API")
NOW = datetime(2026, 9, 17, 12, 0, tzinfo=UTC)
BINARY = getattr(os, "O_BINARY", 0)


@pytest.fixture
def pc(monkeypatch) -> SimpleNamespace:
    """Windows 로 보이는 PC. `os.fchmod` 는 없다. 비공개 파일 · 폴더는 만든 것을 적는다."""
    seen = SimpleNamespace(files=[], folders=[], problems={})
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.delattr(os, "fchmod", raising=False)

    def create_private(path):
        seen.files.append(Path(path).name)
        return os.open(path, os.O_WRONLY | os.O_CREAT | os.O_EXCL | BINARY, 0o600)

    def make_private_folder(path):
        seen.folders.append(Path(path).name)
        Path(path).mkdir()  # 있으면 FileExistsError — 진짜 함수와 같다

    monkeypatch.setattr(winfiles, "create_private", create_private)
    monkeypatch.setattr(winfiles, "make_private_folder", make_private_folder)
    monkeypatch.setattr(
        winfiles, "private_problem", lambda target: seen.problems.get(Path(target).name)
    )
    return seen


def make_store(tmp_path: Path) -> SecretStore:
    return SecretStore(tmp_path / "secrets" / "app", profile(), now_fn=lambda: NOW)


def test_secret_writes_do_not_call_fchmod_and_use_a_private_file_on_windows(pc, tmp_path):
    assert not hasattr(os, "fchmod")
    store = make_store(tmp_path)
    item = store.put("GH_TOKEN", (TOKEN + "\n").encode(), content_type="text/plain")
    assert item["present"] is True
    assert (store.root / "GH_TOKEN").read_bytes() == TOKEN.encode()
    assert pc.files and all(name.startswith(".tmp-") for name in pc.files)
    assert [p.name for p in store.root.iterdir()] == ["GH_TOKEN"]  # 임시 파일이 남지 않는다


def test_the_secrets_folder_is_made_private_on_windows(pc, tmp_path):
    store = make_store(tmp_path)
    store.put("GH_TOKEN", TOKEN.encode(), content_type="text/plain")
    assert pc.folders == ["app"]


def test_a_dir_secret_file_is_written_in_a_private_subfolder(pc, tmp_path):
    store = make_store(tmp_path)
    store.put("review_information", b"demo", content_type="text/plain", file_name="demo_user.txt")
    assert "review_information" in pc.folders
    assert (store.root / "review_information" / "demo_user.txt").read_bytes() == b"demo"


def test_an_existing_secrets_folder_that_is_not_private_is_refused(pc, tmp_path):
    store = make_store(tmp_path)
    store.root.mkdir(parents=True)
    pc.problems["app"] = "other accounts can open it or own it: S-1-1-0"
    with pytest.raises(SecretError) as refused:
        store.put("GH_TOKEN", TOKEN.encode(), content_type="text/plain")
    assert refused.value.status == 503 and "not private" in str(refused.value)
    assert not (store.root / "GH_TOKEN").exists()


@windows_only
def test_real_windows_secret_file_and_folder_have_the_private_acl(tmp_path):
    store = make_store(tmp_path)
    store.put("GH_TOKEN", TOKEN.encode(), content_type="text/plain")
    assert winfiles.private_problem(store.root) is None
    assert winfiles.private_problem(store.root / "GH_TOKEN") is None
    assert (store.root / "GH_TOKEN").read_bytes() == TOKEN.encode()


def test_r2_a_refused_folder_is_logged_with_its_path_and_the_fix_but_the_api_text_stays_clean(
    pc, tmp_path, monkeypatch
):
    # R2-3: 사용자는 API 의 「not private」 만 보고는 어느 폴더를 어떻게 고칠지 모른다 — 서버 로그에
    # 폴더와 고치는 한 줄을 남긴다. 응답 글에는 경로를 싣지 않는다
    lines: list[str] = []
    store = make_store(tmp_path)
    store.log = lines.append
    store.root.mkdir(parents=True)
    pc.problems["app"] = "other accounts can open it or own it: S-1-1-0"
    monkeypatch.setattr(winfiles, "private_fix", lambda path: f"icacls-for {Path(path).name}")
    with pytest.raises(SecretError) as refused:
        store.put("GH_TOKEN", TOKEN.encode(), content_type="text/plain")
    assert str(tmp_path) not in str(refused.value) and "icacls" not in str(refused.value)
    assert len(lines) == 1
    assert str(store.root) in lines[0] and "icacls-for app" in lines[0]
    assert TOKEN not in lines[0]


def test_r2_the_server_hands_its_log_to_every_secret_store_it_opens():
    import ast

    import remote_ci_monitor.server as server_mod

    tree = ast.parse(Path(server_mod.__file__).read_text(encoding="utf-8"))
    calls = [
        node
        for node in ast.walk(tree)
        if isinstance(node, ast.Call)
        and isinstance(node.func, ast.Name)
        and node.func.id == "store_for"
    ]
    assert calls, "the server no longer opens secret stores through store_for"
    assert [c.lineno for c in calls if "log" not in {k.arg for k in c.keywords}] == []
