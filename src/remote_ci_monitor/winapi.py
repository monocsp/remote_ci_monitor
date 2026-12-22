"""Windows API 의 얇은 층 (docs/m5y-workplan.md §4.1 · 결정 449 · 450).

ctypes 를 부르는 곳은 이 모듈뿐이다. 함수 하나가 API 하나(또는 떼어 쓸 수 없는 묶음)이고, 실패는
모두 `OSError` 다 — 번호는 `error_code` 로 읽는다. 규칙은 여기 두지 않는다: 프로세스 트리는
`winproc`, 파일은 `winfiles`, 순수한 판단은 `core/winrules` 다.

macOS 와 Linux 에서도 들여올 수 있다. DLL 은 함수를 부를 때 `open_dll` 이 연다(NW33). 시험은 부르는
모듈의 `winapi` 이름이나 이 모듈의 함수를 가짜로 바꾸고, Windows 가지를 타려면 `IS_WINDOWS` 를
바꾼다. `os.name` 은 바꾸지 않는다(`pathlib` 이 깨진다).
"""

from __future__ import annotations

import ctypes
import dataclasses
import functools
import ntpath
import os
import re
import sys
from ctypes import POINTER, byref, c_int32, c_size_t, c_uint32, c_uint64, c_void_p, c_wchar_p
from typing import Any

IS_WINDOWS = sys.platform == "win32"

# `subprocess` 는 이 이름들을 Windows 에서만 준다(`CREATE_SUSPENDED` 는 어디에도 없다)
CREATE_SUSPENDED = 0x00000004
CREATE_NEW_PROCESS_GROUP = 0x00000200
CREATE_NO_WINDOW = 0x08000000

ERROR_ACCESS_DENIED = 5
ERROR_SHARING_VIOLATION = 32
ERROR_INVALID_PARAMETER = 87
ERROR_NOT_FOUND = 1168
ERROR_NOT_A_REPARSE_POINT = 4390

_INVALID_HANDLE = c_void_p(-1).value
_SUCCESS = 0

# ── DLL 과 오류 ──────────────────────────────────────────────────────────────


class MayHaveHappened(OSError):
    """바깥 일을 시작했는데 끝을 보지 못했다 — 일이 일어났을 수도 있다(M17 PR7 R4). 시작조차 못 한
    오류(`OSError`)와 다르다: 부른 쪽은 「아무것도 안 바뀌었다」고 말할 수 없다."""


def _unseen(error: OSError) -> MayHaveHappened:
    """시작한 일의 끝을 보지 못한 오류 — 같은 번호 · 글로 `MayHaveHappened` 를 만든다."""
    raised = MayHaveHappened(error.errno, error.strerror, error.filename)
    code = error_code(error)
    if code:
        raised.winerror = code  # type: ignore[attr-defined]
    return raised


def clean_environment() -> dict[str, str]:
    """승격된 쪽이 띄우는 자식(`powershell.exe` · `schtasks.exe`)에게 줄 환경 — 허용 목록뿐이다
    (N2). 사용자가 바꿀 수 있는 환경 변수(`PSModulePath` · `TEMP` · `PATH` …)를 물려주지 않는다.
    값은 환경 변수가 아니라 Windows 에 물어 얻는다. `TEMP` · `TMP` 는 Windows 폴더의 `Temp` 다.
    사용자의 폴더가 아니다."""
    system = system_folder()
    root = ntpath.dirname(system.rstrip("\\"))
    temp = ntpath.join(root, "Temp")
    return {
        "SystemRoot": root,
        "windir": root,
        "ProgramData": program_data_folder(),
        "TEMP": temp,
        "TMP": temp,
        "PATH": system,
    }


def error_code(error: OSError) -> int:
    """Windows 오류 번호. 번호가 없는 오류(POSIX 의 것)는 0."""
    return getattr(error, "winerror", None) or 0


def open_dll(name: str) -> Any:
    """시스템 폴더의 DLL 을 연다. 이 모듈에서 DLL 을 여는 곳은 여기 하나다(NW29 가 센다).

    System32 만 찾는다 — 실행 파일 곁에 놓인 같은 이름의 DLL 을 읽지 않는다."""
    if sys.platform != "win32":
        raise OSError(f"{name} is only on Windows")
    return ctypes.WinDLL(name, use_last_error=True, winmode=0x800)  # LOAD_LIBRARY_SEARCH_SYSTEM32


@functools.cache
def _function(dll: str, name: str, restype: Any, *argtypes: Any) -> Any:
    function = getattr(open_dll(dll), name)
    function.restype, function.argtypes = restype, argtypes
    return function


def _error(code: int, path: Any = None) -> OSError:
    """`FileNotFoundError` 처럼 갈래가 맞는 `OSError`. 다섯째 값(winerror)이 갈래를 정한다."""
    text = ctypes.FormatError(code).strip()  # type: ignore[attr-defined]
    return OSError(0, text, None if path is None else os.fspath(path), code)


def _last_error(path: Any = None) -> OSError:
    return _error(ctypes.get_last_error(), path)  # type: ignore[attr-defined]


def _kernel32(name: str, restype: Any, *argtypes: Any) -> Any:
    return _function("kernel32", name, restype, *argtypes)


def _advapi32(name: str, restype: Any, *argtypes: Any) -> Any:
    return _function("advapi32", name, restype, *argtypes)


def close_handle(handle: int) -> None:
    """핸들을 닫는다. 같은 핸들을 두 번 닫으면 안 된다 — 번호가 다시 쓰인다."""
    if not _kernel32("CloseHandle", c_int32, c_void_p)(handle):
        raise _last_error()


# ── Job Object ───────────────────────────────────────────────────────────────

_JOB_BASIC_ACCOUNTING = 1
_JOB_EXTENDED_LIMIT = 9
_JOB_LIMIT_KILL_ON_CLOSE = 0x2000


class _BasicLimits(ctypes.Structure):
    _fields_ = [
        ("PerProcessUserTimeLimit", ctypes.c_int64),
        ("PerJobUserTimeLimit", ctypes.c_int64),
        ("LimitFlags", c_uint32),
        ("MinimumWorkingSetSize", c_size_t),
        ("MaximumWorkingSetSize", c_size_t),
        ("ActiveProcessLimit", c_uint32),
        ("Affinity", c_size_t),
        ("PriorityClass", c_uint32),
        ("SchedulingClass", c_uint32),
    ]


class _ExtendedLimits(ctypes.Structure):
    _fields_ = [
        ("BasicLimitInformation", _BasicLimits),
        ("IoInfo", c_uint64 * 6),
        ("ProcessMemoryLimit", c_size_t),
        ("JobMemoryLimit", c_size_t),
        ("PeakProcessMemoryUsed", c_size_t),
        ("PeakJobMemoryUsed", c_size_t),
    ]


class _BasicAccounting(ctypes.Structure):
    _fields_ = [
        ("TotalUserTime", ctypes.c_int64),
        ("TotalKernelTime", ctypes.c_int64),
        ("ThisPeriodTotalUserTime", ctypes.c_int64),
        ("ThisPeriodTotalKernelTime", ctypes.c_int64),
        ("TotalPageFaultCount", c_uint32),
        ("TotalProcesses", c_uint32),
        ("ActiveProcesses", c_uint32),
        ("TotalTerminatedProcesses", c_uint32),
    ]


def create_job() -> int:
    """이름 없고 자식이 물려받지 않는 Job Object 의 핸들."""
    job = _kernel32("CreateJobObjectW", c_void_p, c_void_p, c_wchar_p)(None, None)
    if not job:
        raise _last_error()
    return job


def set_kill_on_close(job: int) -> None:
    """마지막 핸들이 닫히면(쥔 프로세스가 죽어도) 커널이 안의 프로세스를 모두 끝내게 한다."""
    limits = _ExtendedLimits()
    limits.BasicLimitInformation.LimitFlags = _JOB_LIMIT_KILL_ON_CLOSE
    call = _kernel32("SetInformationJobObject", c_int32, c_void_p, c_int32, c_void_p, c_uint32)
    if not call(job, _JOB_EXTENDED_LIMIT, byref(limits), ctypes.sizeof(limits)):
        raise _last_error()


def assign_process(job: int, pid: int) -> None:
    """프로세스를 Job Object 에 넣는다. 그 뒤에 그 프로세스가 띄우는 것도 모두 들어간다."""
    # SET_QUOTA | TERMINATE, 그리고 `_open_process` 가 pid 를 확인하는 데 드는 조회 권한
    process = _open_process(pid, 0x0100 | 0x0001 | 0x1000)
    try:
        if not _kernel32("AssignProcessToJobObject", c_int32, c_void_p, c_void_p)(job, process):
            raise _last_error()
    finally:
        close_handle(process)


def terminate_job(job: int, code: int) -> None:
    """Job Object 안의 모든 프로세스를 종료 코드 `code` 로 끝낸다."""
    if not _kernel32("TerminateJobObject", c_int32, c_void_p, c_uint32)(job, code):
        raise _last_error()


def job_active(job: int) -> int:
    """Job Object 안에 살아 있는 프로세스 수."""
    info = _BasicAccounting()
    call = _kernel32(
        "QueryInformationJobObject", c_int32, c_void_p, c_int32, c_void_p, c_uint32, c_void_p
    )
    if not call(job, _JOB_BASIC_ACCOUNTING, byref(info), ctypes.sizeof(info), None):
        raise _last_error()
    return info.ActiveProcesses


# ── 프로세스 ─────────────────────────────────────────────────────────────────


class _ThreadEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", c_uint32),
        ("cntUsage", c_uint32),
        ("th32ThreadID", c_uint32),
        ("th32OwnerProcessID", c_uint32),
        ("tpBasePri", c_int32),
        ("tpDeltaPri", c_int32),
        ("dwFlags", c_uint32),
    ]


def resume_process(pid: int) -> None:
    """`CREATE_SUSPENDED` 로 만든 프로세스를 재개한다. 멈춘 스레드를 못 찾으면 오류다.

    `subprocess` 는 첫 스레드의 핸들을 바로 닫으므로 스레드 목록에서 그 프로세스의 것을 찾는다."""
    resumed = False
    for thread_id in _threads_of(pid):
        thread = _kernel32("OpenThread", c_void_p, c_uint32, c_int32, c_uint32)(0x2, 0, thread_id)
        if not thread:
            raise _last_error()
        try:
            before = _kernel32("ResumeThread", c_uint32, c_void_p)(thread)
            if before == 0xFFFFFFFF:
                raise _last_error()
            resumed = resumed or before > 0
        finally:
            close_handle(thread)
    if not resumed:
        raise _error(ERROR_NOT_FOUND)


def _threads_of(pid: int) -> list[int]:
    snapshot = _kernel32("CreateToolhelp32Snapshot", c_void_p, c_uint32, c_uint32)(0x4, 0)
    if snapshot == _INVALID_HANDLE:
        raise _last_error()
    try:
        entry = _ThreadEntry()
        entry.dwSize = ctypes.sizeof(entry)
        found = []
        more = _kernel32("Thread32First", c_int32, c_void_p, c_void_p)(snapshot, byref(entry))
        step = _kernel32("Thread32Next", c_int32, c_void_p, c_void_p)
        while more:
            if entry.th32OwnerProcessID == pid:
                found.append(entry.th32ThreadID)
            more = step(snapshot, byref(entry))
        return found
    finally:
        close_handle(snapshot)


def console_pids() -> list[int]:
    """이 프로세스의 콘솔에 붙은 프로세스들. 콘솔이 없으면 `OSError`(winerror 6)."""
    call = _kernel32("GetConsoleProcessList", c_uint32, c_void_p, c_uint32)
    size = 64
    while True:
        buffer = (c_uint32 * size)()
        count = call(buffer, size)
        if not count:
            raise _last_error()
        if count <= size:
            return list(buffer[:count])
        size = count + 64


def send_ctrl_break(pid: int) -> None:
    """프로세스 그룹 `pid` 에 Ctrl-Break 를 보낸다. `winproc.Tree.ask_to_stop` 을 거쳐 부른다.

    그 그룹이 이 콘솔에 있는지 먼저 봐야 한다. 다른 콘솔의 그룹 번호를 주면 API 는 성공이라고
    답하고 **이 프로세스**가 Ctrl-Break 를 받기도 한다(Windows 11 에서 잼). 0 은 콘솔 전체라
    거절한다."""
    if pid <= 0:
        raise _error(ERROR_INVALID_PARAMETER)
    if not _kernel32("GenerateConsoleCtrlEvent", c_int32, c_uint32, c_uint32)(1, pid):
        raise _last_error()


def enable_ansi(fd: int) -> None:
    """콘솔인 `fd` 가 ANSI 이스케이프(줄 지우기 · 화면 지우기)를 따르게 한다. 안 켜면 옛 콘솔 창은
    그 글자를 그대로 찍는다."""
    import msvcrt

    handle = msvcrt.get_osfhandle(fd)  # type: ignore[attr-defined]
    mode = c_uint32()
    if not _kernel32("GetConsoleMode", c_int32, c_void_p, POINTER(c_uint32))(handle, byref(mode)):
        raise _last_error()
    wanted = mode.value | 0x0004  # ENABLE_VIRTUAL_TERMINAL_PROCESSING
    if not _kernel32("SetConsoleMode", c_int32, c_void_p, c_uint32)(handle, wanted):
        raise _last_error()


def _open_process(pid: int, access: int) -> int:
    handle = _kernel32("OpenProcess", c_void_p, c_uint32, c_int32, c_uint32)(access, 0, pid)
    if not handle:
        raise _last_error()
    # OpenProcess 는 pid 의 아래 두 비트를 버린다: 1235 를 물으면 1232 를 연다
    if _kernel32("GetProcessId", c_uint32, c_void_p)(handle) != pid:
        close_handle(handle)
        raise _error(ERROR_INVALID_PARAMETER)
    return handle


def open_process(pid: int) -> int:
    """끝났는지와 생성 시각을 볼 핸들. 없는 pid 는 winerror 87, 접근 거부는 5 다."""
    return _open_process(pid, 0x00100000 | 0x1000)  # SYNCHRONIZE | QUERY_LIMITED_INFORMATION


def process_ended(handle: int) -> bool:
    """끝난 프로세스인가. 누가 핸들을 쥐고 있으면 끝난 pid 도 열린다(M2d)."""
    result = _kernel32("WaitForSingleObject", c_uint32, c_void_p, c_uint32)(handle, 0)
    if result == 0xFFFFFFFF:
        raise _last_error()
    return result == 0


def process_created(handle: int) -> int:
    """생성 시각(FILETIME, 1601 년부터 100 ns 단위). 같은 프로세스에서 늘 같다."""
    times = (c_uint64 * 4)()  # 생성 · 종료 · 커널 · 사용자
    size = ctypes.sizeof(c_uint64)
    call = _kernel32("GetProcessTimes", c_int32, c_void_p, *[c_void_p] * 4)
    if not call(handle, *(ctypes.addressof(times) + size * i for i in range(4))):
        raise _last_error()
    return times[0]


# ── 계정 ────────────────────────────────────────────────────────────────────


def _token() -> int:
    me = _kernel32("GetCurrentProcess", c_void_p)()
    token = c_void_p()
    call = _advapi32("OpenProcessToken", c_int32, c_void_p, c_uint32, c_void_p)
    if not call(me, 0x8, byref(token)):  # TOKEN_QUERY
        raise _last_error()
    return token.value or 0


def _local_free(pointer: Any) -> None:
    _kernel32("LocalFree", c_void_p, c_void_p)(pointer)


def _sid_text(sid: int) -> str:
    text = c_wchar_p()
    if not _advapi32("ConvertSidToStringSidW", c_int32, c_void_p, c_void_p)(sid, byref(text)):
        raise _last_error()
    try:
        return text.value or ""
    finally:
        _local_free(text)


def user_sid() -> str:
    """이 프로세스 계정의 SID(`S-1-5-…`)."""
    token = _token()
    try:
        call = _advapi32(
            "GetTokenInformation", c_int32, c_void_p, c_int32, c_void_p, c_uint32, POINTER(c_uint32)
        )
        size = c_uint32()
        call(token, 1, None, 0, byref(size))  # TokenUser — 필요한 크기를 묻는다
        buffer = ctypes.create_string_buffer(size.value)
        if not call(token, 1, buffer, size, byref(size)):
            raise _last_error()
        # TOKEN_USER 의 첫 칸이 SID 를 가리킨다
        return _sid_text(c_void_p.from_buffer(buffer).value or 0)
    finally:
        close_handle(token)


def full_sid(text: str) -> str:
    """SDDL 의 줄임말(`BU`)이나 SID 글자를 `S-1-…` 로. 모르는 글자면 `OSError`."""
    sid = c_void_p()
    if not _advapi32("ConvertStringSidToSidW", c_int32, c_wchar_p, c_void_p)(text, byref(sid)):
        raise _last_error()
    try:
        return _sid_text(sid.value or 0)
    finally:
        _local_free(sid)


def user_profile_dir() -> str:
    """이 프로세스 계정의 프로필 폴더. 환경 변수가 아니라 토큰에서 얻는다(§4.8)."""
    token = _token()
    try:
        call = _function(
            "userenv", "GetUserProfileDirectoryW", c_int32, c_void_p, c_void_p, POINTER(c_uint32)
        )
        size = c_uint32()
        call(token, None, byref(size))  # 필요한 크기를 묻는다
        buffer = ctypes.create_unicode_buffer(size.value)
        if not call(token, buffer, byref(size)):
            raise _last_error()
        return buffer.value
    finally:
        close_handle(token)


def long_paths_enabled() -> bool:
    """이 컴퓨터가 260 자 이상인 경로를 받는가. 못 읽으면 거짓이다(Windows 의 기본값)."""
    if sys.platform != "win32":
        return False
    import winreg

    try:
        with winreg.OpenKey(
            winreg.HKEY_LOCAL_MACHINE, r"SYSTEM\CurrentControlSet\Control\FileSystem"
        ) as key:
            return winreg.QueryValueEx(key, "LongPathsEnabled")[0] == 1
    except OSError:
        return False


def user_name() -> str:
    """이 프로세스 토큰의 계정 이름 — `GetUserNameW`. 환경 변수 `USERNAME` 이 아니다."""
    if sys.platform != "win32":
        raise OSError("not Windows")
    call = _advapi32("GetUserNameW", c_int32, c_void_p, POINTER(c_uint32))
    size = c_uint32(257)
    buffer = ctypes.create_unicode_buffer(257)
    if not call(buffer, byref(size)):
        raise _last_error()
    return buffer.value


def profile_path(sid: str) -> str:
    """이 SID 계정의 프로필 폴더 — 환경 변수가 아니라 `ProfileList` 레지스트리에서 읽는다.
    승격된 쪽이 사용자 환경을 믿지 않고 사용자의 폴더를 찾는 길이다(M17 PR9b R2). 못 읽으면
    `OSError`."""
    if sys.platform != "win32":
        raise OSError("not Windows")
    import winreg

    if not re.fullmatch(r"S-1-[0-9-]{1,100}", sid):
        raise OSError("not a SID")
    key = r"SOFTWARE\Microsoft\Windows NT\CurrentVersion\ProfileList" + "\\" + sid
    with winreg.OpenKey(winreg.HKEY_LOCAL_MACHINE, key) as handle:
        value, kind = winreg.QueryValueEx(handle, "ProfileImagePath")
    if kind not in (winreg.REG_SZ, winreg.REG_EXPAND_SZ) or not isinstance(value, str) or not value:
        raise OSError("no profile path")
    return expand_profile(value, ntpath.dirname(system_folder().rstrip("\\")))


def expand_profile(value: str, system_root: str) -> str:
    """프로필 경로의 `%SystemDrive%` · `%SystemRoot%` 만 시스템이 준 값으로 풀고 다른 `%` 는
    거부한다 — 사용자가 바꿀 수 있는 환경 변수는 보지 않는다. 풀린 경로는 절대여야 한다(N2)."""
    drive = ntpath.splitdrive(system_root)[0]
    swaps = {"%systemdrive%": drive, "%systemroot%": system_root}
    out = re.sub(r"%[^%]*%", lambda m: swaps.get(m.group(0).casefold(), m.group(0)), value)
    if "%" in out:
        raise OSError("the profile path uses a variable other than SystemDrive or SystemRoot")
    if not ntpath.isabs(out) or not ntpath.splitdrive(out)[0]:
        raise OSError("the profile path is not absolute")
    return out


# ── 파일과 접근 목록 ──────────────────────────────────────────────────────────

_GENERIC_READ = 0x80000000
_GENERIC_WRITE = 0x40000000
_SHARE_ALL = 0x1 | 0x2 | 0x4  # 읽기 · 쓰기 · 삭제
_CREATE_NEW = 1
_OPEN_ALWAYS = 4
_OWNER_AND_DACL = 0x1 | 0x4
_FILE_OBJECT = 1


class _SecurityAttributes(ctypes.Structure):
    _fields_ = [
        ("nLength", c_uint32),
        ("lpSecurityDescriptor", c_void_p),
        ("bInheritHandle", c_int32),
    ]


def _descriptor(sddl: str) -> c_void_p:
    """SDDL 로 만든 보안 설명자. 다 쓰면 `_local_free` 한다."""
    found = c_void_p()
    call = _advapi32(
        "ConvertStringSecurityDescriptorToSecurityDescriptorW",
        c_int32,
        c_wchar_p,
        c_uint32,
        c_void_p,
        c_void_p,
    )
    if not call(sddl, 1, byref(found), None):
        raise _last_error()
    return found


def _attributes(descriptor: c_void_p) -> _SecurityAttributes:
    return _SecurityAttributes(ctypes.sizeof(_SecurityAttributes), descriptor, 0)


def _create_file(
    path: Any,
    disposition: int,
    share: int,
    attributes: Any,
    access: int = _GENERIC_READ | _GENERIC_WRITE,
) -> int:
    """`CreateFileW` 로 열어 파이썬의 fd 로. 줄 끝을 바꾸지 않고 자식이 물려받지 않는다."""
    import msvcrt

    call = _kernel32(
        "CreateFileW",
        c_void_p,
        c_wchar_p,
        c_uint32,
        c_uint32,
        c_void_p,
        c_uint32,
        c_uint32,
        c_void_p,
    )
    handle = call(os.fspath(path), access, share, attributes, disposition, 0x80, None)
    if handle == _INVALID_HANDLE:
        raise _last_error(path)
    try:
        return msvcrt.open_osfhandle(  # type: ignore[attr-defined]
            handle,
            (os.O_RDWR if access & _GENERIC_WRITE else os.O_RDONLY)
            | os.O_BINARY  # type: ignore[attr-defined]
            | os.O_NOINHERIT,  # type: ignore[attr-defined]
        )
    except BaseException:
        close_handle(handle)
        raise


def create_file(path: Any, sddl: str) -> int:
    """처음부터 접근 목록 `sddl` 을 가진 새 파일의 fd. 이미 있으면 `FileExistsError`."""
    descriptor = _descriptor(sddl)
    try:
        return _create_file(path, _CREATE_NEW, 0x1 | 0x2, byref(_attributes(descriptor)))
    finally:
        _local_free(descriptor)


def open_shared(path: Any) -> int:
    """공유 삭제로 연 fd. 없으면 만든다. 열려 있어도 그 파일과 폴더를 지울 수 있다(M3a)."""
    return _create_file(path, _OPEN_ALWAYS, _SHARE_ALL, None)


def open_held(path: Any) -> int:
    """읽기만 나누어 연 fd. 닫을 때까지 아무도 그 파일을 쓰거나 지우거나 옮기지 못하고, 그 위의
    폴더도 옮기지 못한다. 누가 이미 쓰려고 열었으면 winerror 32 다."""
    return _create_file(path, 3, 0x1, None, _GENERIC_READ)  # OPEN_EXISTING, FILE_SHARE_READ


def make_folder(path: Any, sddl: str) -> None:
    """처음부터 접근 목록 `sddl` 을 가진 새 폴더. 이미 있으면 `FileExistsError`."""
    descriptor = _descriptor(sddl)
    try:
        call = _kernel32("CreateDirectoryW", c_int32, c_wchar_p, c_void_p)
        if not call(os.fspath(path), byref(_attributes(descriptor))):
            raise _last_error(path)
    finally:
        _local_free(descriptor)


def read_sddl(target: Any) -> str:
    """파일이나 폴더의 소유자와 DACL 을 SDDL 글자로. `target` 은 경로이거나 열린 fd 다."""
    descriptor = c_void_p()
    rest = (c_uint32, c_uint32, c_void_p, c_void_p, c_void_p, c_void_p, c_void_p)
    if isinstance(target, int):
        import msvcrt

        call = _advapi32("GetSecurityInfo", c_uint32, c_void_p, *rest)
        what: Any = msvcrt.get_osfhandle(target)  # type: ignore[attr-defined]
    else:
        call = _advapi32("GetNamedSecurityInfoW", c_uint32, c_wchar_p, *rest)
        what = os.fspath(target)
    code = call(what, _FILE_OBJECT, _OWNER_AND_DACL, None, None, None, None, byref(descriptor))
    if code != _SUCCESS:
        raise _error(code, None if isinstance(target, int) else target)
    text = c_wchar_p()
    try:
        convert = _advapi32(
            "ConvertSecurityDescriptorToStringSecurityDescriptorW",
            c_int32,
            c_void_p,
            c_uint32,
            c_uint32,
            c_void_p,
            c_void_p,
        )
        if not convert(descriptor, 1, _OWNER_AND_DACL, byref(text), None):
            raise _last_error()
        return text.value or ""
    finally:
        _local_free(text)
        _local_free(descriptor)


def app_alias_package(path: Any) -> str:
    """앱 실행 별칭(`WindowsApps` 의 빈 `.exe`)이 여는 패키지의 이름(`…_<게시자>`). 띄우지 않고
    재분석 정보만 읽는다. 별칭이 아니면 winerror 4390 이다."""
    call = _kernel32(
        "CreateFileW",
        c_void_p,
        c_wchar_p,
        c_uint32,
        c_uint32,
        c_void_p,
        c_uint32,
        c_uint32,
        c_void_p,
    )
    # 속성만, OPEN_EXISTING, BACKUP_SEMANTICS | OPEN_REPARSE_POINT
    handle = call(os.fspath(path), 0, _SHARE_ALL, None, 3, 0x02200000, None)
    if handle == _INVALID_HANDLE:
        raise _last_error(path)
    try:
        control = _kernel32(
            "DeviceIoControl",
            c_int32,
            c_void_p,
            c_uint32,
            c_void_p,
            c_uint32,
            c_void_p,
            c_uint32,
            c_void_p,
            c_void_p,
        )
        buffer, size = ctypes.create_string_buffer(16384), c_uint32()
        if not control(handle, 0x900A8, None, 0, buffer, len(buffer), byref(size), None):
            raise _last_error(path)
    finally:
        close_handle(handle)
    data = buffer.raw[: size.value]
    if int.from_bytes(data[:4], "little") != 0x8000001B:  # IO_REPARSE_TAG_APPEXECLINK
        raise _error(ERROR_NOT_A_REPARSE_POINT, path)
    # 앞 8 바이트 · 판 번호 4 바이트 뒤에 NUL 로 나눈 UTF-16 글자들이 온다. 첫째가 패키지다
    return data[12:].decode("utf-16-le", "replace").split("\0")[0]


def final_path(fd: int) -> str:
    """열린 파일의 진짜 경로(정션과 심링크를 다 푼 뒤). `\\\\?\\` 접두사는 뗀다."""
    import msvcrt

    handle = msvcrt.get_osfhandle(fd)  # type: ignore[attr-defined]
    call = _kernel32("GetFinalPathNameByHandleW", c_uint32, c_void_p, c_void_p, c_uint32, c_uint32)
    size = 512
    while True:
        buffer = ctypes.create_unicode_buffer(size)
        needed = call(handle, buffer, size, 0)
        if not needed:
            raise _last_error()
        if needed < size:
            break
        size = needed + 1
    text = buffer.value
    if text.startswith("\\\\?\\UNC\\"):
        return "\\\\" + text[8:]
    return text.removeprefix("\\\\?\\")


# ── 설치(worker_install, §4.12) ───────────────────────────────────────────────

ERROR_CANCELLED = 1223


def is_elevated() -> bool:
    """이 프로세스가 관리자 권한으로 승격됐나."""
    token = _token()
    try:
        call = _advapi32(
            "GetTokenInformation", c_int32, c_void_p, c_int32, c_void_p, c_uint32, POINTER(c_uint32)
        )
        value, size = c_uint32(), c_uint32()
        if not call(token, 20, byref(value), ctypes.sizeof(value), byref(size)):  # TokenElevation
            raise _last_error()
        return value.value != 0
    finally:
        close_handle(token)


def account_sid(name: str) -> str:
    """계정 이름(`PC\\이름` 이나 `이름`)의 SID. 모르는 이름이면 `OSError`."""
    call = _advapi32("LookupAccountNameW", c_int32, c_void_p, c_wchar_p, *[c_void_p] * 5)
    sid, size = ctypes.create_string_buffer(68), c_uint32(68)  # SECURITY_MAX_SID_SIZE
    domain, length, use = ctypes.create_unicode_buffer(256), c_uint32(256), c_uint32()
    if not call(None, name, sid, byref(size), domain, byref(length), byref(use)):
        raise _last_error()
    return _sid_text(ctypes.addressof(sid))


def system_folder() -> str:
    """`C:\\Windows\\System32`. 환경 변수가 아니라 Windows 에 묻는다 — 승격할 프로그램의 자리다."""
    buffer = ctypes.create_unicode_buffer(260)
    if not _kernel32("GetSystemDirectoryW", c_uint32, c_void_p, c_uint32)(buffer, len(buffer)):
        raise _last_error()
    return buffer.value


class _ProcessEntry(ctypes.Structure):
    _fields_ = [
        ("dwSize", c_uint32),
        ("cntUsage", c_uint32),
        ("th32ProcessID", c_uint32),
        ("th32DefaultHeapID", c_size_t),
        ("th32ModuleID", c_uint32),
        ("cntThreads", c_uint32),
        ("th32ParentProcessID", c_uint32),
        ("pcPriClassBase", c_int32),
        ("dwFlags", c_uint32),
        ("szExeFile", ctypes.c_wchar * 260),
    ]


def process_parents() -> dict[int, int]:
    """지금 있는 모든 프로세스의 pid → 부모 pid. 부모는 이미 끝났고 번호가 다시 쓰였을 수 있다."""
    snapshot = _kernel32("CreateToolhelp32Snapshot", c_void_p, c_uint32, c_uint32)(0x2, 0)
    if snapshot == _INVALID_HANDLE:
        raise _last_error()
    try:
        entry = _ProcessEntry()
        entry.dwSize = ctypes.sizeof(entry)
        if not _kernel32("Process32FirstW", c_int32, c_void_p, c_void_p)(snapshot, byref(entry)):
            raise _last_error()
        step = _kernel32("Process32NextW", c_int32, c_void_p, c_void_p)
        found = {}
        while True:
            found[entry.th32ProcessID] = entry.th32ParentProcessID
            if not step(snapshot, byref(entry)):
                return found
    finally:
        close_handle(snapshot)


def process_path(handle: int) -> str:
    """`open_process` 로 연 프로세스의 실행 파일."""
    buffer, size = ctypes.create_unicode_buffer(32768), c_uint32(32768)
    call = _kernel32("QueryFullProcessImageNameW", c_int32, c_void_p, c_uint32, c_void_p, c_void_p)
    if not call(handle, 0, buffer, byref(size)):
        raise _last_error()
    return buffer.value


class _ShellExecute(ctypes.Structure):
    _fields_ = [
        ("cbSize", c_uint32),
        ("fMask", c_uint32),
        ("hwnd", c_void_p),
        ("lpVerb", c_wchar_p),
        ("lpFile", c_wchar_p),
        ("lpParameters", c_wchar_p),
        ("lpDirectory", c_wchar_p),
        ("nShow", c_int32),
        ("hInstApp", c_void_p),
        ("lpIDList", c_void_p),
        ("lpClass", c_wchar_p),
        ("hkeyClass", c_void_p),
        ("dwHotKey", c_uint32),
        ("hIcon", c_void_p),
        ("hProcess", c_void_p),
    ]


def run_elevated(program: str, arguments: str, *, verb: str = "runas") -> int:
    """관리자 승인을 받아 프로그램 하나를 돌리고 종료 코드를 준다. 「아니요」면 winerror 1223 이다.

    끝날 때까지 기다린다. 먼저 돌아오면 부른 쪽이 쥔 파일을 놓아, 그 프로그램이 아직 안 읽은
    파일이 바뀔 수 있다. 조금씩 기다리므로 Ctrl-C 는 듣는다."""
    joined = _function("ole32", "CoInitializeEx", c_int32, c_void_p, c_uint32)(None, 0x2 | 0x4) >= 0
    try:
        info = _ShellExecute(
            cbSize=ctypes.sizeof(_ShellExecute),
            # NOCLOSEPROCESS | NOASYNC | FLAG_NO_UI. 마지막 것이 없으면 실패가 창으로 떠서 멈춘다
            fMask=0x40 | 0x100 | 0x400,
            lpVerb=verb,
            lpFile=program,
            lpParameters=arguments,
            lpDirectory=system_folder(),
            nShow=1,
        )
        if not _function("shell32", "ShellExecuteExW", c_int32, c_void_p)(byref(info)):
            raise _last_error(program)
    finally:
        if joined:
            _function("ole32", "CoUninitialize", None)()
    # 여기부터는 프로세스가 이미 떴다. 보지 못한 것은 「시작하지 못했다」가 아니라 「모른다」다(H2)
    try:
        if not info.hProcess:
            raise _error(ERROR_NOT_FOUND, program)
        try:
            wait = _kernel32("WaitForSingleObject", c_uint32, c_void_p, c_uint32)
            while (result := wait(info.hProcess, 200)) == 258:  # WAIT_TIMEOUT
                pass
            if result:
                raise _last_error()
            code = c_uint32()
            call = _kernel32("GetExitCodeProcess", c_int32, c_void_p, c_void_p)
            if not call(info.hProcess, byref(code)):
                raise _last_error()
            return code.value
        finally:
            close_handle(info.hProcess)
    except OSError as e:
        raise _unseen(e) from None


def announce_environment() -> None:
    """환경 변수가 바뀌었다고 알린다. 그 뒤에 여는 창이 새 `Path` 를 본다."""
    call = _function(
        "user32",
        "SendMessageTimeoutW",
        c_size_t,
        c_void_p,
        c_uint32,
        c_size_t,
        c_wchar_p,
        c_uint32,
        c_uint32,
        c_void_p,
    )
    # 모든 창에 WM_SETTINGCHANGE 를. 멈춘 창은 기다리지 않는다(SMTO_ABORTIFHUNG)
    call(0xFFFF, 0x1A, 0, "Environment", 0x2, 1000, None)


# ── 소켓 ────────────────────────────────────────────────────────────────────


def exclusive_bind(sock: Any) -> None:
    """바인드하기 **전에** 이 소켓이 포트를 독점하게 한다(`SO_EXCLUSIVEADDRUSE`, M17 결정 763).

    Windows 의 `SO_REUSEADDR` 는 두 번째 프로세스가 같은 포트에 바인드하게 둔다. 독점이면 둘째는
    「주소 사용 중」으로 실패한다. Windows 가 아니면 `OSError` 다."""
    import socket

    option = getattr(socket, "SO_EXCLUSIVEADDRUSE", None)
    if option is None:
        raise OSError("SO_EXCLUSIVEADDRUSE is only on Windows")
    sock.setsockopt(socket.SOL_SOCKET, option, 1)


# ── 네트워크 인터페이스 ───────────────────────────────────────────────────────

_AF_INET = 2
#: GAA_FLAG_SKIP_ANYCAST | SKIP_MULTICAST | SKIP_DNS_SERVER — 주소와 종류와 색인만 읽는다
_GAA_SKIP = 0x2 | 0x4 | 0x8
_ERROR_BUFFER_OVERFLOW = 111
_IF_OPER_STATUS_UP = 1
#: `IfType` — 4.6 의 「가상 · 터널은 세지 않는다」 판정이 쓴다
IF_TYPE_LOOPBACK = 24
IF_TYPE_VIRTUAL = 53
IF_TYPE_TUNNEL = 131


class _SocketAddress(ctypes.Structure):
    _fields_ = [("Sockaddr", c_void_p), ("SockaddrLength", c_int32)]


class _UnicastAddress(ctypes.Structure):
    pass


# IP_ADAPTER_UNICAST_ADDRESS(Vista 이상): 주소 뒤로 `OnLinkPrefixLength` 까지 읽는다
_UnicastAddress._fields_ = [
    ("Length", c_uint32),
    ("Flags", c_uint32),
    ("Next", POINTER(_UnicastAddress)),
    ("Address", _SocketAddress),
    ("PrefixOrigin", c_int32),
    ("SuffixOrigin", c_int32),
    ("DadState", c_int32),
    ("ValidLifetime", c_uint32),
    ("PreferredLifetime", c_uint32),
    ("LeaseLifetime", c_uint32),
    ("OnLinkPrefixLength", ctypes.c_ubyte),
]


class _AdapterAddresses(ctypes.Structure):
    pass


_AdapterAddresses._fields_ = [
    ("Length", c_uint32),
    ("IfIndex", c_uint32),
    ("Next", POINTER(_AdapterAddresses)),
    ("AdapterName", c_void_p),
    ("FirstUnicast", POINTER(_UnicastAddress)),
    ("FirstAnycast", c_void_p),
    ("FirstMulticast", c_void_p),
    ("FirstDnsServer", c_void_p),
    ("DnsSuffix", c_void_p),
    ("Description", c_void_p),
    ("FriendlyName", c_wchar_p),
    ("PhysicalAddress", ctypes.c_ubyte * 8),
    ("PhysicalAddressLength", c_uint32),
    ("Flags", c_uint32),
    ("Mtu", c_uint32),
    ("IfType", c_uint32),
    ("OperStatus", c_uint32),
    ("Ipv6IfIndex", c_uint32),
]


@dataclasses.dataclass(frozen=True)
class Adapter:
    """한 인터페이스의 IPv4 주소 하나. 주소가 여럿이면 `Adapter` 도 여럿이다."""

    name: str
    index: int
    kind: int  #: `IfType` — 6 이더넷 · 71 Wi-Fi · 24 루프백 · 53 가상 · 131 터널
    address: str
    up: bool
    #: 이 주소의 서브넷 길이(`OnLinkPrefixLength`). 모르면 0 — 0 은 어느 주소도 품지 않는다고 본다
    prefix: int = 0


def ipv4_adapters() -> list[Adapter]:
    """이 컴퓨터의 인터페이스마다 IPv4 주소(`GetAdaptersAddresses`, 표준 라이브러리 밖의 패키지
    없이). 못 읽으면 `OSError`. Windows 에서만 부른다."""
    call = _function(
        "iphlpapi",
        "GetAdaptersAddresses",
        c_uint32,
        c_uint32,
        c_uint32,
        c_void_p,
        c_void_p,
        POINTER(c_uint32),
    )
    size = c_uint32(16 * 1024)
    for _ in range(4):  # 목록이 그사이 커질 수 있다
        buffer = ctypes.create_string_buffer(size.value)
        code = call(_AF_INET, _GAA_SKIP, None, buffer, byref(size))
        if code == 0:
            break
        if code != _ERROR_BUFFER_OVERFLOW:
            raise _error(code)
    else:
        raise _error(_ERROR_BUFFER_OVERFLOW)
    found: list[Adapter] = []
    adapter = ctypes.cast(buffer, POINTER(_AdapterAddresses))
    while adapter:
        one = adapter.contents
        address = one.FirstUnicast
        while address:
            sock = address.contents
            if sock.Address.Sockaddr and sock.Address.SockaddrLength >= 8:
                raw = ctypes.string_at(sock.Address.Sockaddr, 8)
                if int.from_bytes(raw[:2], "little") == _AF_INET:
                    found.append(
                        Adapter(
                            name=one.FriendlyName or "",
                            index=one.IfIndex,
                            kind=one.IfType,
                            address=".".join(str(part) for part in raw[4:8]),
                            up=one.OperStatus == _IF_OPER_STATUS_UP,
                            prefix=int(sock.OnLinkPrefixLength),
                        )
                    )
            address = sock.Next
        adapter = one.Next
    return found


# ── 관리자 그룹 소속(M17 §4.4, F72 · F73) ─────────────────────────────────────

ADMINISTRATORS_SID = "S-1-5-32-544"


class _SidAndAttributes(ctypes.Structure):
    _fields_ = [("Sid", c_void_p), ("Attributes", c_uint32)]


def _groups_of(token: int) -> set[str]:
    """그 토큰의 그룹 SID 모두 — 거부 전용 항목(`SE_GROUP_USE_FOR_DENY_ONLY`)도 센다."""
    call = _advapi32(
        "GetTokenInformation", c_int32, c_void_p, c_int32, c_void_p, c_uint32, POINTER(c_uint32)
    )
    size = c_uint32()
    call(token, 2, None, 0, byref(size))  # TokenGroups — 필요한 크기를 묻는다
    if not size.value:
        raise _last_error()
    buffer = ctypes.create_string_buffer(size.value)
    if not call(token, 2, buffer, size, byref(size)):
        raise _last_error()
    count = c_uint32.from_buffer(buffer).value
    # TOKEN_GROUPS: 개수 하나 뒤에 포인터 크기로 맞춘 자리에서 배열이 시작한다
    entries = (_SidAndAttributes * count).from_buffer(buffer, ctypes.sizeof(c_void_p))
    return {_sid_text(entry.Sid or 0) for entry in entries}


def _token_group_sids() -> set[str]:
    """이 프로세스 토큰과 거기에 연결된 토큰(`TokenLinkedToken`)의 그룹 SID. 연결된 토큰은 승격 없이
    도는 관리자 계정에만 있고, 못 읽어도 이 토큰의 그룹이 이미 답한다."""
    token = _token()
    try:
        found = _groups_of(token)
        call = _advapi32(
            "GetTokenInformation", c_int32, c_void_p, c_int32, c_void_p, c_uint32, POINTER(c_uint32)
        )
        linked, size = c_void_p(), c_uint32()
        if call(token, 19, byref(linked), ctypes.sizeof(linked), byref(size)) and linked.value:
            try:
                found |= _groups_of(linked.value)
            except OSError:
                pass
            finally:
                close_handle(linked.value)
        return found
    finally:
        close_handle(token)


def is_admin_member() -> bool:
    """이 계정이 Administrators 그룹의 구성원인가. 승격 여부(`is_elevated`)가 아니다 — 승격 없이
    도는 관리자 계정의 걸러진 토큰에도 이 그룹이 거부 전용으로 든다. 판정이 실패하면 참이다:
    키를 사용자 파일에 써서 조용히 안 되는 일을 막으려는 것이다."""
    try:
        return ADMINISTRATORS_SID in _token_group_sids()
    except (OSError, ValueError):
        return True


# ── 기계 전체 뮤텍스와 알려진 폴더(M17 §4.5, 결정 784) ────────────────────────

ERROR_ALREADY_EXISTS = 183
_WAIT_ABANDONED = 0x80
_WAIT_OBJECT_0 = 0
_WAIT_TIMEOUT = 0x102
#: `FOLDERID_ProgramData` — 환경 변수 `%ProgramData%` 를 믿지 않고 Windows 에 묻는다
_FOLDERID_PROGRAMDATA = "{62AB5D82-FDC1-4DC3-A9DD-070D1D495D97}"


def open_mutex(name: str, sddl: str) -> int:
    """이름 있는 뮤텍스의 핸들. 없으면 접근 목록 `sddl` 로 만들고, 있으면 그것을 연다. 쥐지는
    않는다. 열 권한이 없으면 winerror 5 의 `OSError` 다."""
    descriptor = _descriptor(sddl)
    try:
        call = _kernel32("CreateMutexW", c_void_p, c_void_p, c_int32, c_wchar_p)
        handle = call(byref(_attributes(descriptor)), 0, name)
    finally:
        _local_free(descriptor)
    if not handle:
        raise _last_error()
    return handle


def wait_mutex(handle: int, seconds: float) -> str:
    """뮤텍스를 쥔다: `ok` · `abandoned`(쥐던 프로세스가 놓지 않고 죽었다 — 쥔 것이다) · `timeout`.

    조금씩 기다리므로 Ctrl-C 는 듣는다."""
    wait = _kernel32("WaitForSingleObject", c_uint32, c_void_p, c_uint32)
    end = seconds * 1000.0
    waited = 0.0
    while True:
        result = wait(handle, 200)
        if result == _WAIT_OBJECT_0:
            return "ok"
        if result == _WAIT_ABANDONED:
            return "abandoned"
        if result != _WAIT_TIMEOUT:
            raise _last_error()
        waited += 200.0
        if waited >= end:
            return "timeout"


def release_mutex(handle: int) -> None:
    """쥔 뮤텍스를 놓는다. 쥐지 않은 것이면 `OSError`."""
    if not _kernel32("ReleaseMutex", c_int32, c_void_p)(handle):
        raise _last_error()


def program_data_folder() -> str:
    """`C:\\ProgramData`. 환경 변수가 아니라 Windows 에 묻는다 — 승격된 쪽이 쓰는 자리다."""

    class _Guid(ctypes.Structure):
        _fields_ = [
            ("Data1", c_uint32),
            ("Data2", ctypes.c_uint16),
            ("Data3", ctypes.c_uint16),
            ("Data4", ctypes.c_ubyte * 8),
        ]

    guid = _Guid()
    if (
        _function("ole32", "CLSIDFromString", c_int32, c_wchar_p, c_void_p)(
            _FOLDERID_PROGRAMDATA, byref(guid)
        )
        != 0
    ):
        raise _error(ERROR_INVALID_PARAMETER)
    out = c_wchar_p()
    call = _function(
        "shell32", "SHGetKnownFolderPath", c_int32, c_void_p, c_uint32, c_void_p, c_void_p
    )
    if call(byref(guid), 0, None, byref(out)) != 0 or not out.value:
        raise _error(ERROR_NOT_FOUND)
    try:
        return out.value
    finally:
        _function("ole32", "CoTaskMemFree", None, c_void_p)(out)
