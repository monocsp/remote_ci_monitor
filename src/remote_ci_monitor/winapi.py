"""Windows API 의 얇은 층 (docs/m5y-workplan.md §4.1) — 서명만 있는 뼈대."""

from __future__ import annotations

import ctypes
import os
import sys
from typing import Any

IS_WINDOWS = sys.platform == "win32"

CREATE_SUSPENDED = 0x4
CREATE_NEW_PROCESS_GROUP = 0x200
CREATE_NO_WINDOW = 0x08000000
ERROR_ACCESS_DENIED = 5
ERROR_INVALID_PARAMETER = 87


def error_code(error: OSError) -> int:
    return getattr(error, "winerror", None) or 0


def open_dll(name: str) -> Any:
    return ctypes.WinDLL(name) if IS_WINDOWS else ctypes.CDLL(None)


_KERNEL32 = open_dll("kernel32")


def create_job() -> int:
    return 0


def set_kill_on_close(job: int) -> None:
    pass


def assign_process(job: int, pid: int) -> None:
    pass


def resume_process(pid: int) -> None:
    pass


def terminate_job(job: int, code: int) -> None:
    pass


def job_active(job: int) -> int:
    return -1


def close_handle(handle: int) -> None:
    pass


def console_pids() -> list[int]:
    return []


def send_ctrl_break(pid: int) -> None:
    pass


def open_process(pid: int) -> int:
    return 0


def process_ended(handle: int) -> bool:
    return False


def process_created(handle: int) -> int:
    return 0


def user_sid() -> str:
    return ""


def full_sid(text: str) -> str:
    return text


def user_profile_dir() -> str:
    return os.getcwd()


def long_paths_enabled() -> bool:
    return False


def read_sddl(target: Any) -> str:
    return ""


def create_file(path: Any, sddl: str) -> int:
    return -1


def open_shared(path: Any) -> int:
    return -1


def make_folder(path: Any, sddl: str) -> None:
    pass


def final_path(fd: int) -> str:
    return ""
