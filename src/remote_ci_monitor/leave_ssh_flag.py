"""떠나기가 남기는 내용 없는 표시 `ssh-admin-wanted` (docs/m14-workplan.md §4.4, 결정 739 · 746).

관리자 그룹 계정의 SSH 키는 `%ProgramData%\\ssh\\administrators_authorized_keys` 에 있고 그 파일은
승격해야 고친다. 승격 없이 도는 워커는 그 줄을 뺄 수 없으므로 「바꿀 것이 있다」 는 표시만
`%LOCALAPPDATA%\\rcm\\state\\ssh-admin-wanted` 에 남긴다. 표시는 내용이 없다. 무엇을 넣고 뺄지는
승격된 쪽이 그때 메인에서 받은 키와 `installed.json` 으로 정하고 사용자가 쓸 수 있는 이 파일의
내용은 믿지 않는다. 표시는 `state\\` 에 있어서 워커 폴더 치우기가 지우지 않는다.
"""

from __future__ import annotations

import os
from pathlib import Path

from remote_ci_monitor import paths, winapi, winfiles

FLAG_NAME = "ssh-admin-wanted"


def flag_path() -> Path:
    """표시 파일의 자리 — 상태 자리 안(`name` 을 주어 옛 배치에 이미 있는 표시도 찾는다)."""
    return paths.state_dir(name=FLAG_NAME) / FLAG_NAME


def is_admin() -> bool:
    """이 계정이 관리자 그룹인가. 판정하지 못하면 관리자로 본다(F72). 키를 사용자 파일에 써서
    조용히 안 되는 일을 막으려는 것이다. `winapi.is_admin_member` 는 PR6 이 더한다 — 아직 없으면
    같은 쪽(관리자)으로 본다."""
    check = getattr(winapi, "is_admin_member", None)
    if check is None:
        return True
    try:
        return bool(check())
    except Exception:  # noqa: BLE001 — 어떤 실패든 관리자로 본다
        return True


def write_if_admin() -> bool:
    """Windows 이고 관리자 계정이면 표시를 쓴다. 썼으면(이미 있었어도) 참. 쓰지 못하면 `OSError`."""
    if not winapi.IS_WINDOWS or not is_admin():
        return False
    path = flag_path()
    if path.is_file():
        return True
    os.makedirs(path.parent, exist_ok=True)
    winfiles.write_private(path, b"")
    return True
