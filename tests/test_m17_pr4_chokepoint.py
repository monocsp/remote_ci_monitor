"""M17 PR4 — 서버 쪽 모듈은 파일을 바꾸고 지울 때 `fsops` 한 길목만 쓴다 (`docs/m17-workplan.md`
§4.1, F17, 결정 753).

Windows 는 누가 읽는 중인 파일을 바꾸거나 지울 수 없다(WinError 5 · 32). 그래서 서버가 다루는
`os.replace` · `os.rename` · `shutil.rmtree` · `Path.unlink` 는 모두 `fsops` 를 지나야 2 초까지 다시
해 본다. 한 군데라도 날것이 남으면 그 자리만 Windows 에서 잡 하나를 잃는다 — 1 차 검토가 찾은 것이
정확히 그것이었다(handover · shelf_copier · release_secrets · pair_state · submissions …).

이 시험은 아래 모듈의 구문 트리에서 날것 호출을 찾는다. 허용 목록(`ALLOWED`)의 항목은 이유를 달고,
더는 맞지 않는 항목(지워졌거나 옮겨진 것)은 시험이 스스로 잡는다.

워커 · 클라이언트 · 설치기 쪽 모듈(`worker*` · `remote_worker` · `client` · `cli` ·
`install` · `follow` · `leave_*` · `setup` …)은 이 PR 의 몫이 아니다. 그쪽은 PR1 ~ PR3 이
`winfiles` 로 옮겼거나 따로 다룬다.
"""

from __future__ import annotations

import ast
from pathlib import Path

import pytest

SRC = Path(__file__).resolve().parents[1] / "src" / "remote_ci_monitor"

#: 서버(코디네이터) 쪽에서 파일을 바꾸고 지우는 모듈들
SERVER_SIDE = (
    "server",
    "store",
    "janitor",
    "tree_cache",
    "handover",
    "coordinators",
    "shelf_copier",
    "release_secrets",
    "release_driver",
    "pair_state",
    "submissions",
    "remote_workers",
    "pairing",
    "materialize",
    "device_ssh",
    "config_lock",
    "become",
)

#: 날것이어도 되는 자리: (모듈, 호출 글자) -> 이유. 새 항목은 이유가 있어야 한다.
ALLOWED: dict[tuple[str, str], str] = {
    ("release_secrets", "<path>.rmdir"): (
        "빈 폴더 치우기 — rmdir 는 비어 있을 때만 지우고 아니면 OSError 라 그대로 둔다(`_rmdir` 가 "
        "삼킨다). 읽는 중인 파일을 지우는 일이 아니라서 다시 해 볼 일이 없다"
    ),
    ("become", "<path>.rmdir"): (
        "인계 뒤 빈 데이터 폴더 치우기 — 비었을 때만 지워지고 아니면 남겨 둔다. 파일을 지우지 "
        "않으므로 읽는 중인 파일에 막힐 일이 없다"
    ),
}

RAW_FUNCTIONS = {
    ("os", "replace"),
    ("os", "rename"),
    ("os", "unlink"),
    ("os", "remove"),
    ("os", "rmdir"),
    ("shutil", "rmtree"),
    ("shutil", "move"),
}

#: `from <모듈> import <이름>` 으로 날것을 들여오는 것도 같은 호출이다
RAW_IMPORTS = {
    "os": {"replace", "rename", "unlink", "remove", "rmdir"},
    "shutil": {"rmtree", "move"},
}


def raw_calls(module: str) -> list[tuple[int, str]]:
    """`(줄, 호출 글자)` — `fsops` 를 지나지 않는 바꾸기 · 지우기 호출."""
    tree = ast.parse((SRC / f"{module}.py").read_text(encoding="utf-8"))
    found: list[tuple[int, str]] = []
    for node in ast.walk(tree):
        if isinstance(node, ast.ImportFrom) and node.module in RAW_IMPORTS:
            for alias in node.names:
                if alias.name in RAW_IMPORTS[node.module]:
                    found.append((node.lineno, f"from {node.module} import {alias.name}"))
            continue
        if not isinstance(node, ast.Call) or not isinstance(node.func, ast.Attribute):
            continue
        attr, owner = node.func.attr, node.func.value
        if isinstance(owner, ast.Name) and (owner.id, attr) in RAW_FUNCTIONS:
            found.append((node.lineno, f"{owner.id}.{attr}"))
        elif attr in ("unlink", "rmdir") and not (
            isinstance(owner, ast.Name) and owner.id == "fsops"
        ):
            found.append((node.lineno, f"<path>.{attr}"))
        elif (
            attr in ("replace", "rename")
            and len(node.args) == 1
            and not node.keywords
            and not (isinstance(owner, ast.Name) and owner.id == "fsops")
        ):
            # 인자가 하나인 `.replace(x)` · `.rename(x)` 는 Path 다
            # (str.replace 는 인자가 둘, datetime 은 이름 인자)
            found.append((node.lineno, f"<path>.{attr}"))
    return found


@pytest.mark.parametrize("module", SERVER_SIDE)
def test_f17_a_server_side_module_has_no_raw_replace_rename_rmtree_or_unlink(module):
    left = [
        (line, text) for line, text in raw_calls(module) if (module, text) not in ALLOWED
    ]  # F17 chokepoint
    assert left == [], f"{module}.py calls the filesystem past fsops: {left}"


def test_f17_every_allowed_entry_still_matches_a_call_and_names_a_reason():
    for (module, text), reason in ALLOWED.items():
        assert module in SERVER_SIDE
        assert reason.strip(), (module, text)
        assert any(t == text for _, t in raw_calls(module)), (
            f"stale allowlist entry {module} {text}"
        )


def test_f17_the_guard_sees_a_raw_call(tmp_path, monkeypatch):
    # 조사기가 눈이 먼 것이 아님: 날것을 심은 가짜 모듈에서 모두 찾는다 — 이름을 들여와 부르는
    # `from os import replace` 도 같은 호출이다(R2-4)
    fake = tmp_path / "fake_mod.py"
    fake.write_text(
        "import os, shutil\n"
        "from os import replace, getcwd\n"
        "from shutil import rmtree as drop\n"
        "def f(p, q):\n"
        "    os.replace(p, q)\n"
        "    os.rename(p, q)\n"
        "    shutil.rmtree(p)\n"
        "    p.unlink(missing_ok=True)\n"
        "    p.replace(q)\n"
        "    p.rmdir()\n"
        "    'x'.replace('a', 'b')\n",
        encoding="utf-8",
    )
    monkeypatch.setitem(globals(), "SRC", tmp_path)
    assert [t for _, t in raw_calls("fake_mod")] == [
        "from os import replace",
        "from shutil import rmtree",
        "os.replace",
        "os.rename",
        "shutil.rmtree",
        "<path>.unlink",
        "<path>.replace",
        "<path>.rmdir",
    ]


def test_f5_the_busy_rmtree_message_is_neutral(monkeypatch, tmp_path):
    # 못 지운 까닭을 아는 척하지 않는다 — 쥔 프로세스일 수도, 권한일 수도 있다
    from remote_ci_monitor import fsops, winapi, winfiles

    folder = tmp_path / "held"
    folder.mkdir()
    monkeypatch.setattr(winapi, "IS_WINDOWS", True)
    monkeypatch.setattr(winfiles, "remove_tree", lambda path, **k: False)
    with pytest.raises(PermissionError) as raised:
        fsops.rmtree(folder)
    assert "could not remove" in str(raised.value)
    assert "in use" not in str(raised.value)


def test_f5_the_unlink_docstring_makes_no_read_only_promise():
    from remote_ci_monitor import fsops

    assert "읽기 전용" not in (fsops.unlink.__doc__ or "")
