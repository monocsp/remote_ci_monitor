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
#: `admin_kind` 의 답: 관리자가 아니다 · 관리자다 · 판정하지 못했다(관리자로 본다)
NOT_ADMIN, ADMIN, UNKNOWN = "", "admin", "unknown"


def flag_path() -> Path:
    """표시 파일의 자리. 승격된 쪽은 `%LOCALAPPDATA%\\rcm\\state` 만 읽으므로 `XDG_STATE_HOME` 은
    따르지 않는다(`name` 을 주어 옛 배치에 이미 있는 표시도 찾는다)."""
    return paths.state_dir(xdg=False, name=FLAG_NAME) / FLAG_NAME


def admin_kind() -> str:
    """이 계정이 관리자 그룹인가: `ADMIN` · `NOT_ADMIN` · `UNKNOWN`. 판정하지 못하면 관리자로 본다
    (F72) — 키를 사용자 파일에 써서 조용히 안 되는 일을 막으려는 것이다. `winapi.is_admin_member`
    는 PR6 이 더한다. 아직 없으면 판정하지 못한 것이다."""
    check = getattr(winapi, "is_admin_member", None)
    if check is None:
        return UNKNOWN
    try:
        return ADMIN if check() else NOT_ADMIN
    except Exception:  # noqa: BLE001 — 어떤 실패든 모르는 것이다
        return UNKNOWN


def write_flag() -> str:
    """Windows 이고 관리자(일 수 있는) 계정이면 표시를 쓰고 `ADMIN` 이나 `UNKNOWN` 을, 아니면
    `NOT_ADMIN`(빈 글자)을 돌려준다. 쓰지 못하면 `OSError`, 설치기가 옮기는 중이면
    `paths.Moving` 이다."""
    if not winapi.IS_WINDOWS:
        return NOT_ADMIN
    kind = admin_kind()
    if kind == NOT_ADMIN:
        return NOT_ADMIN
    path = flag_path()
    if not path.is_file():
        os.makedirs(path.parent, exist_ok=True)
        winfiles.write_private(path, b"")
    return kind


def write_if_admin() -> bool:
    """`write_flag` 가 표시를 남겼으면 참."""
    return bool(write_flag())
