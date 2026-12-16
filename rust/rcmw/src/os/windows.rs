//! Windows 플랫폼 층(M17 R1, 결정 771). `windows-sys` 로 `os::unix` 와 같은 이름의 함수를 낸다.
//!
//! 규칙은 Python 쪽 `winfiles` · `winproc` · `winapi` 와 같다: 비공개 접근 목록은 소유자 · SYSTEM ·
//! Administrators 만(`core/winrules.private_sddl`), 프로세스 신원은 `win:<생성 FILETIME>`, 잠금은
//! 데이터 밖의 한 바이트(`LOCK_BYTE_OFFSET`), 프로세스 트리는 `KILL_ON_JOB_CLOSE` 인 Job Object 다.

use std::ffi::{OsStr, c_void};
use std::fs::File;
use std::io;
use std::os::windows::ffi::OsStrExt;
use std::os::windows::io::{AsRawHandle, FromRawHandle};
use std::os::windows::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command};
use std::ptr::{null, null_mut};
use std::sync::atomic::{AtomicUsize, Ordering};
use std::time::{Duration, Instant};

use super::PrivateOpen;

use windows_sys::Win32::Foundation::{
    CloseHandle, ERROR_LOCK_VIOLATION, ERROR_SUCCESS, FILETIME, HANDLE, INVALID_HANDLE_VALUE, LocalFree, WAIT_OBJECT_0,
};
use windows_sys::Win32::Security::Authorization::{
    ConvertSidToStringSidW, ConvertStringSecurityDescriptorToSecurityDescriptorW, GetNamedSecurityInfoW,
    SE_FILE_OBJECT, SetNamedSecurityInfoW,
};
use windows_sys::Win32::Security::Cryptography::ProcessPrng;
use windows_sys::Win32::Security::{
    ACCESS_ALLOWED_ACE, ACE_HEADER, ACL, ACL_SIZE_INFORMATION, AclSizeInformation,
    DACL_SECURITY_INFORMATION, GetAce, GetAclInformation, GetSecurityDescriptorDacl, GetTokenInformation,
    OWNER_SECURITY_INFORMATION, PROTECTED_DACL_SECURITY_INFORMATION, SECURITY_ATTRIBUTES, TOKEN_ELEVATION,
    TOKEN_QUERY, TOKEN_USER, TokenElevation, TokenUser,
};
use windows_sys::Win32::Storage::FileSystem::{
    BY_HANDLE_FILE_INFORMATION, CREATE_ALWAYS, CREATE_NEW, CreateDirectoryW, CreateFileW, FILE_ATTRIBUTE_NORMAL,
    FILE_ATTRIBUTE_REPARSE_POINT, FILE_FLAG_BACKUP_SEMANTICS, FILE_FLAG_OPEN_REPARSE_POINT, FILE_SHARE_DELETE,
    FILE_SHARE_READ, FILE_SHARE_WRITE, FILE_WRITE_ATTRIBUTES, GetDiskFreeSpaceExW, GetFileInformationByHandle, LOCKFILE_EXCLUSIVE_LOCK,
    LOCKFILE_FAIL_IMMEDIATELY, LockFileEx, OPEN_ALWAYS, OPEN_EXISTING, UnlockFileEx,
};
use windows_sys::Win32::System::Console::{
    CTRL_BREAK_EVENT, GenerateConsoleCtrlEvent, GetConsoleProcessList, SetConsoleCtrlHandler,
};
use windows_sys::Win32::System::IO::OVERLAPPED;
use windows_sys::Win32::System::JobObjects::{
    AssignProcessToJobObject, CreateJobObjectW, JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE, JOBOBJECT_BASIC_ACCOUNTING_INFORMATION,
    JOBOBJECT_EXTENDED_LIMIT_INFORMATION, JobObjectBasicAccountingInformation, JobObjectBasicProcessIdList, JobObjectExtendedLimitInformation,
    QueryInformationJobObject, SetInformationJobObject, TerminateJobObject,
};
use windows_sys::Win32::System::Performance::{QueryPerformanceCounter, QueryPerformanceFrequency};
use windows_sys::Win32::System::Registry::{HKEY_LOCAL_MACHINE, RRF_RT_REG_SZ, RRF_SUBKEY_WOW6464KEY, RegGetValueW};
use windows_sys::Win32::System::SystemInformation::{
    ComputerNameDnsHostname, GetComputerNameExW, GetNativeSystemInfo, GetSystemInfo, GlobalMemoryStatusEx, MEMORYSTATUSEX,
    OSVERSIONINFOEXW, PROCESSOR_ARCHITECTURE_AMD64, PROCESSOR_ARCHITECTURE_ARM, PROCESSOR_ARCHITECTURE_ARM64,
    PROCESSOR_ARCHITECTURE_INTEL, SYSTEM_INFO,
};
use windows_sys::Win32::System::Threading::{
    GetCurrentProcess, GetExitCodeProcess, GetProcessTimes, GetSystemTimes, OpenProcess, OpenProcessToken,
    PROCESS_QUERY_LIMITED_INFORMATION, PROCESS_TERMINATE, TerminateProcess, WaitForSingleObject,
};

const CREATE_SUSPENDED: u32 = 0x0000_0004;
const CREATE_NEW_PROCESS_GROUP: u32 = 0x0000_0200;
const GENERIC_READ: u32 = 0x8000_0000;
const GENERIC_WRITE: u32 = 0x4000_0000;
const SDDL_REVISION_1: u32 = 1;
const SYNCHRONIZE: u32 = 0x0010_0000;
const ERROR_ACCESS_DENIED: i32 = 5;
const ERROR_INVALID_PARAMETER: i32 = 87;
const STILL_ACTIVE: u32 = 259;
/// 신호 번호 — Windows 에는 신호가 없어 POSIX 와 같은 번호만 주고받는다(`SIGKILL` 은 끝내기)
const SIGKILL_NUMBER: i32 = 9;
/// 접근 목록 항목의 종류 번호(`winnt.h`). Python `winrules` 의 `_ALLOW`(`A` `OA` `XA` `ZA`)와 `_DENY`
/// (`D` `OD` `XD` `ZD`)와 같은 여덟 가지만 안다. 그 밖의 종류는 읽을 수 없는 목록이다
const ACCESS_ALLOWED_ACE_TYPE: u8 = 0;
const ACCESS_DENIED_ACE_TYPE: u8 = 1;
const ACCESS_ALLOWED_OBJECT_ACE_TYPE: u8 = 5;
const ACCESS_DENIED_OBJECT_ACE_TYPE: u8 = 6;
const ACCESS_ALLOWED_CALLBACK_ACE_TYPE: u8 = 9;
const ACCESS_DENIED_CALLBACK_ACE_TYPE: u8 = 10;
const ACCESS_ALLOWED_CALLBACK_OBJECT_ACE_TYPE: u8 = 11;
const ACCESS_DENIED_CALLBACK_OBJECT_ACE_TYPE: u8 = 12;
/// 객체 항목의 `Flags` 비트 — 켜져 있으면 그 GUID 16바이트가 SID 앞에 든다
const ACE_OBJECT_TYPE_PRESENT: u32 = 0x1;
const ACE_INHERITED_OBJECT_TYPE_PRESENT: u32 = 0x2;
/// 소유자 · SYSTEM · Administrators — `core/winrules.private_sddl` 의 세 주체
const SYSTEM_SID: &str = "S-1-5-18";
const ADMINISTRATORS_SID: &str = "S-1-5-32-544";

// ── 도우미 ───────────────────────────────────────────────────────────────────

fn wide(s: &OsStr) -> Vec<u16> {
    s.encode_wide().chain(std::iter::once(0)).collect()
}

fn wide_str(s: &str) -> Vec<u16> {
    wide(OsStr::new(s))
}

fn last() -> io::Error {
    io::Error::last_os_error()
}

/// `LocalFree` 로 돌려줄 메모리를 쥔다
struct Local(*mut c_void);

impl Drop for Local {
    fn drop(&mut self) {
        if !self.0.is_null() {
            // SAFETY: 이 API 들이 LocalAlloc 으로 준 메모리다
            unsafe { LocalFree(self.0) };
        }
    }
}

/// 열린 핸들을 닫는다
struct Handle(HANDLE);

impl Drop for Handle {
    fn drop(&mut self) {
        if !self.0.is_null() && self.0 != INVALID_HANDLE_VALUE {
            // SAFETY: 이 구조체가 쥔 핸들이다
            unsafe { CloseHandle(self.0) };
        }
    }
}

fn sid_text(sid: *mut c_void) -> io::Result<String> {
    let mut out: *mut u16 = null_mut();
    // SAFETY: sid 는 유효한 SID 를 가리킨다. out 은 LocalAlloc 으로 받는다
    if unsafe { ConvertSidToStringSidW(sid, &mut out) } == 0 {
        return Err(last());
    }
    let _free = Local(out.cast());
    // SAFETY: 널로 끝나는 UTF-16 글이다
    let len = (0..).take_while(|i| unsafe { *out.add(*i) } != 0).count();
    Ok(String::from_utf16_lossy(unsafe { std::slice::from_raw_parts(out, len) }))
}

/// 이 프로세스 토큰의 사용자 SID 글자(`S-1-5-21-…`)
pub fn current_sid() -> io::Result<String> {
    let mut token: HANDLE = null_mut();
    // SAFETY: 현재 프로세스의 토큰을 조회용으로 연다
    if unsafe { OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &mut token) } == 0 {
        return Err(last());
    }
    let token = Handle(token);
    let mut needed = 0u32;
    // SAFETY: 필요한 크기를 묻는다
    unsafe { GetTokenInformation(token.0, TokenUser, null_mut(), 0, &mut needed) };
    if needed == 0 {
        return Err(last());
    }
    let mut buf = vec![0u8; needed as usize];
    // SAFETY: buf 는 needed 바이트다. 8 바이트로 맞춘 TOKEN_USER 를 읽는다
    if unsafe { GetTokenInformation(token.0, TokenUser, buf.as_mut_ptr().cast(), needed, &mut needed) } == 0 {
        return Err(last());
    }
    // SAFETY: 위에서 채운 TOKEN_USER. 안의 SID 는 같은 buf 를 가리킨다
    let user = unsafe { std::ptr::read_unaligned(buf.as_ptr().cast::<TOKEN_USER>()) };
    sid_text(user.User.Sid)
}

fn sddl_for(sid: &str, folder: bool) -> String {
    // `core/winrules.private_sddl` 과 같은 모양
    let flags = if folder { "OICI" } else { "" };
    let entries: String = [sid, "SY", "BA"].iter().map(|who| format!("(A;{flags};FA;;;{who})")).collect();
    format!("O:{sid}D:P{entries}")
}

/// SDDL 에서 만든 보안 서술자(해제는 `Local`)
fn descriptor(sddl: &str) -> io::Result<Local> {
    let text = wide_str(sddl);
    let mut sd: *mut c_void = null_mut();
    // SAFETY: text 는 널로 끝난다. sd 는 LocalAlloc 으로 받는다
    if unsafe { ConvertStringSecurityDescriptorToSecurityDescriptorW(text.as_ptr(), SDDL_REVISION_1, &mut sd, null_mut()) }
        == 0
    {
        return Err(last());
    }
    Ok(Local(sd))
}

fn private_attributes(folder: bool) -> io::Result<(Local, SECURITY_ATTRIBUTES)> {
    let sd = descriptor(&sddl_for(&current_sid()?, folder))?;
    let attrs = SECURITY_ATTRIBUTES {
        nLength: std::mem::size_of::<SECURITY_ATTRIBUTES>() as u32,
        lpSecurityDescriptor: sd.0,
        bInheritHandle: 0,
    };
    Ok((sd, attrs))
}

// ── 잠금 ─────────────────────────────────────────────────────────────────────

fn byte_range() -> OVERLAPPED {
    // SAFETY: OVERLAPPED 는 0 으로 채워도 유효하다
    let mut ov: OVERLAPPED = unsafe { std::mem::zeroed() };
    ov.Anonymous.Anonymous.Offset = (super::LOCK_BYTE_OFFSET & 0xFFFF_FFFF) as u32;
    ov.Anonymous.Anonymous.OffsetHigh = (super::LOCK_BYTE_OFFSET >> 32) as u32;
    ov
}

/// 파일의 잠금 바이트를 기다리지 않고 잠근다. 잡았으면 `Ok(true)`, 다른 핸들이 쥐었으면 `Ok(false)`.
/// 핸들을 닫거나 프로세스가 끝나면 풀린다.
pub fn try_lock(file: &File) -> io::Result<bool> {
    let mut ov = byte_range();
    // SAFETY: 열린 핸들과 유효한 OVERLAPPED
    let ok = unsafe {
        LockFileEx(file.as_raw_handle(), LOCKFILE_EXCLUSIVE_LOCK | LOCKFILE_FAIL_IMMEDIATELY, 0, 1, 0, &mut ov)
    };
    if ok != 0 {
        return Ok(true);
    }
    let e = last();
    if e.raw_os_error() == Some(ERROR_LOCK_VIOLATION as i32) { Ok(false) } else { Err(e) }
}

/// `try_lock` 으로 잡은 잠금을 푼다
pub fn unlock(file: &File) -> io::Result<()> {
    let mut ov = byte_range();
    // SAFETY: 열린 핸들과 유효한 OVERLAPPED
    if unsafe { UnlockFileEx(file.as_raw_handle(), 0, 1, 0, &mut ov) } == 0 { Err(last()) } else { Ok(()) }
}

// ── 난수 · 시계 · 사용자 ──────────────────────────────────────────────────────

/// 운영체제의 CSPRNG(`ProcessPrng`)로 채운다
pub fn fill_random(buf: &mut [u8]) {
    // SAFETY: buf 는 쓸 수 있는 메모리다. ProcessPrng 는 늘 성공한다
    let ok = unsafe { ProcessPrng(buf.as_mut_ptr(), buf.len()) };
    assert!(ok != 0, "no CSPRNG on this machine");
}

/// 단조 시계(나노초). 시스템 절전 중에도 가는지는 정하지 않는다 — 간격을 재는 용도다
pub fn monotonic_ns() -> u64 {
    let mut freq = 0i64;
    let mut count = 0i64;
    // SAFETY: 두 호출은 늘 성공한다(XP 이후)
    unsafe {
        QueryPerformanceFrequency(&mut freq);
        QueryPerformanceCounter(&mut count);
    }
    let freq = freq.max(1) as u128;
    ((count.max(0) as u128 * 1_000_000_000) / freq) as u64
}

/// 사용자의 홈 폴더(`USERPROFILE`). 없거나 비었으면 None
pub fn home_dir() -> Option<PathBuf> {
    std::env::var_os("USERPROFILE").filter(|v| !v.is_empty()).map(PathBuf::from)
}

/// 승격된(관리자 권한의) 프로세스인가 — POSIX 의 `euid == 0` 에 해당한다. 토큰을 열거나 읽지 못하면
/// None(모른다 — Python `_elevated` 처럼 null 로 싣는다)
pub fn is_root() -> Option<bool> {
    let mut token: HANDLE = null_mut();
    // SAFETY: 현재 프로세스의 토큰을 조회용으로 연다
    if unsafe { OpenProcessToken(GetCurrentProcess(), TOKEN_QUERY, &mut token) } == 0 {
        return crate::host::root_from_token(false, false, false);
    }
    let token = Handle(token);
    let mut elevation = TOKEN_ELEVATION { TokenIsElevated: 0 };
    let mut size = 0u32;
    // SAFETY: elevation 은 TOKEN_ELEVATION 크기다
    let ok = unsafe {
        GetTokenInformation(
            token.0,
            TokenElevation,
            (&mut elevation as *mut TOKEN_ELEVATION).cast(),
            std::mem::size_of::<TOKEN_ELEVATION>() as u32,
            &mut size,
        )
    };
    crate::host::root_from_token(true, ok != 0, elevation.TokenIsElevated != 0)
}

/// 논리 프로세서 수
pub fn online_cpus() -> Option<u32> {
    // SAFETY: SYSTEM_INFO 는 0 으로 채워도 유효하다
    let mut info: SYSTEM_INFO = unsafe { std::mem::zeroed() };
    // SAFETY: info 는 쓸 수 있다
    unsafe { GetSystemInfo(&mut info) };
    (info.dwNumberOfProcessors > 0).then_some(info.dwNumberOfProcessors)
}

/// 1 · 5 · 15 분 부하 평균 — Windows 에는 없다
pub fn loadavg() -> Option<[f64; 3]> {
    None
}

/// 물리 메모리의 (전체, 쓸 수 있는) 바이트
pub fn memory() -> Option<(u64, u64)> {
    // SAFETY: MEMORYSTATUSEX 는 dwLength 를 채워 부른다
    let mut status: MEMORYSTATUSEX = unsafe { std::mem::zeroed() };
    status.dwLength = std::mem::size_of::<MEMORYSTATUSEX>() as u32;
    if unsafe { GlobalMemoryStatusEx(&mut status) } == 0 {
        return None;
    }
    Some((status.ullTotalPhys, status.ullAvailPhys))
}

/// 부팅 뒤 쌓인 (유휴, 커널, 사용자) 시간(100ns). 커널에 유휴가 들어 있다(`GetSystemTimes`, Python
/// `hostsample._system_times`). 못 읽으면 None
pub fn system_times() -> Option<(u64, u64, u64)> {
    let zero = FILETIME { dwLowDateTime: 0, dwHighDateTime: 0 };
    let (mut idle, mut kernel, mut user) = (zero, zero, zero);
    // SAFETY: 세 FILETIME 은 쓸 수 있다
    if unsafe { GetSystemTimes(&mut idle, &mut kernel, &mut user) } == 0 {
        return None;
    }
    let ticks = |t: FILETIME| (u64::from(t.dwHighDateTime) << 32) | u64::from(t.dwLowDateTime);
    Some((ticks(idle), ticks(kernel), ticks(user)))
}

#[link(name = "ntdll")]
unsafe extern "system" {
    /// 호환 모드에 속지 않는 윈도우 판(`GetVersionEx` 는 매니페스트 없이 6.2 를 준다). 성공이면 0 이상
    fn RtlGetVersion(info: *mut OSVERSIONINFOEXW) -> i32;
}

/// (주 판, 부 판, 빌드, 클라이언트 판인가) — Python `sys.getwindowsversion()` 이 쓰는 값이다. 못 읽으면
/// None
pub fn os_version() -> Option<(u32, u32, u32, bool)> {
    // SAFETY: OSVERSIONINFOEXW 는 0 으로 채워도 유효하다
    let mut info: OSVERSIONINFOEXW = unsafe { std::mem::zeroed() };
    info.dwOSVersionInfoSize = std::mem::size_of::<OSVERSIONINFOEXW>() as u32;
    // SAFETY: info 는 크기를 채워 부른다
    if unsafe { RtlGetVersion(&mut info) } < 0 {
        return None;
    }
    const VER_NT_WORKSTATION: u8 = 1;
    Some((info.dwMajorVersion, info.dwMinorVersion, info.dwBuildNumber, info.wProductType == VER_NT_WORKSTATION))
}

/// 이 컴퓨터의 CPU 구조를 Python `platform.machine()` 이 쓰는 이름으로(`AMD64` · `ARM64` · `x86` ·
/// `ARM`). 32 비트 프로세스가 64 비트 윈도우에서 돌아도 컴퓨터의 구조다. 모르는 구조는 None
pub fn machine() -> Option<String> {
    // SAFETY: SYSTEM_INFO 는 0 으로 채워도 유효하다
    let mut info: SYSTEM_INFO = unsafe { std::mem::zeroed() };
    // SAFETY: info 는 쓸 수 있다
    unsafe { GetNativeSystemInfo(&mut info) };
    // SAFETY: 이 공용체의 구조 값은 늘 채워진다
    let arch = unsafe { info.Anonymous.Anonymous.wProcessorArchitecture };
    match arch {
        PROCESSOR_ARCHITECTURE_AMD64 => Some("AMD64".into()),
        PROCESSOR_ARCHITECTURE_ARM64 => Some("ARM64".into()),
        PROCESSOR_ARCHITECTURE_INTEL => Some("x86".into()),
        PROCESSOR_ARCHITECTURE_ARM => Some("ARM".into()),
        _ => None,
    }
}

/// 윈도우가 설치할 때 만든 id 원문(`HKLM\SOFTWARE\Microsoft\Cryptography` 의 `MachineGuid`, Python
/// `hostsample._machine_guid`). 32 비트 프로세스도 64 비트 쪽을 읽는다. 못 읽거나 비었으면 None
pub fn machine_guid() -> Option<String> {
    let key = wide(OsStr::new("SOFTWARE\\Microsoft\\Cryptography"));
    let name = wide(OsStr::new("MachineGuid"));
    let mut buf = [0u16; 128];
    let mut bytes = std::mem::size_of_val(&buf) as u32;
    // SAFETY: key · name 은 널로 끝나고 buf 는 bytes 바이트다
    let rc = unsafe {
        RegGetValueW(
            HKEY_LOCAL_MACHINE,
            key.as_ptr(),
            name.as_ptr(),
            RRF_RT_REG_SZ | RRF_SUBKEY_WOW6464KEY,
            null_mut(),
            buf.as_mut_ptr().cast(),
            &mut bytes,
        )
    };
    if rc != 0 {
        return None;
    }
    let units = (bytes as usize / 2).min(buf.len());
    let text = String::from_utf16_lossy(&buf[..units]);
    let text = text.trim_end_matches('\0').trim();
    (!text.is_empty()).then(|| text.to_string())
}

/// `spawn_tracked` 와 같되 콘솔 창을 만들지 않는다(`CREATE_NO_WINDOW`) — 짧은 도구 호출(`nvidia-smi`)용
pub fn spawn_hidden(cmd: &mut Command) -> io::Result<Child> {
    spawn_tracked_with(cmd, 0x0800_0000)
}

/// 그 경로가 앉은 볼륨의 (쓴, 빈, 전체) 바이트 — Python `shutil.disk_usage` 와 같은 뜻이다(빈 것은
/// 볼륨 전체의 빈 바이트)
pub fn disk_usage(path: &Path) -> Option<(i128, i128, i128)> {
    let name = wide(path.as_os_str());
    let (mut avail, mut total, mut free) = (0u64, 0u64, 0u64);
    // SAFETY: name 은 널로 끝난다
    if unsafe { GetDiskFreeSpaceExW(name.as_ptr(), &mut avail, &mut total, &mut free) } == 0 {
        return None;
    }
    Some((i128::from(total) - i128::from(free), i128::from(free), i128::from(total)))
}

/// `~user` 를 푼 홈 폴더 글자. Windows 는 남의 홈을 묻지 않는다 — `None` 은 이 계정(`USERPROFILE`)이다
pub fn user_home(user: Option<&str>) -> Option<String> {
    match user {
        None => home_dir().map(|p| p.to_string_lossy().into_owned()),
        Some(_) => None,
    }
}

// ── 파일: 비공개 · 링크 · 소유자 ──────────────────────────────────────────────

/// 링크(심링크 · 정션 · 그 밖의 재분석 지점)인 열린 파일인가
fn is_reparse(file: &File) -> io::Result<bool> {
    // SAFETY: BY_HANDLE_FILE_INFORMATION 은 0 으로 채워도 유효하다
    let mut info: BY_HANDLE_FILE_INFORMATION = unsafe { std::mem::zeroed() };
    // SAFETY: 열린 핸들
    if unsafe { GetFileInformationByHandle(file.as_raw_handle(), &mut info) } == 0 {
        return Err(last());
    }
    Ok(info.dwFileAttributes & FILE_ATTRIBUTE_REPARSE_POINT != 0)
}

fn link_error() -> io::Error {
    io::Error::new(io::ErrorKind::InvalidInput, "refusing to follow a link")
}

/// 새 파일이면 비공개 접근 목록으로 만들고(`PrivateOpen`) 있으면 연다. 열린 뒤 링크면 거절한다.
pub fn open_private(path: &Path, o: &PrivateOpen) -> io::Result<File> {
    let name = wide(path.as_os_str());
    let mut access = 0;
    if o.read {
        access |= GENERIC_READ;
    }
    if o.write {
        access |= GENERIC_WRITE;
    }
    let disposition = if o.create_new {
        CREATE_NEW
    } else if o.truncate && o.write {
        // 있으면 비우고 없으면 만든다. 있는 파일의 접근 목록은 그대로다
        CREATE_ALWAYS
    } else {
        OPEN_ALWAYS
    };
    let mut flags = FILE_ATTRIBUTE_NORMAL;
    if o.nofollow {
        flags |= FILE_FLAG_OPEN_REPARSE_POINT;
    }
    let (_sd, attrs) = private_attributes(false)?;
    // SAFETY: name 은 널로 끝나고 attrs 는 이 호출 동안 살아 있다
    let handle = unsafe {
        CreateFileW(
            name.as_ptr(),
            access,
            FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE,
            &attrs,
            disposition,
            flags,
            null_mut(),
        )
    };
    if handle == INVALID_HANDLE_VALUE {
        return Err(last());
    }
    // SAFETY: 방금 연 핸들을 File 이 넘겨받는다
    let file = unsafe { File::from_raw_handle(handle) };
    if o.nofollow && is_reparse(&file)? {
        return Err(link_error());
    }
    Ok(file)
}

/// 폴더의 이름 바꾸기 기록을 내리는 자리 — Windows 는 폴더를 `File::open` 으로 열 수 없고(접근 거부),
/// NTFS 는 이름 바꾸기를 저널에 먼저 적으므로 할 일이 없다
pub fn sync_dir_path(path: &Path) -> io::Result<()> {
    let _ = path;
    Ok(())
}

/// 링크를 따라가지 않고 읽기로 연다. 링크면 오류다
pub fn open_nofollow(path: &Path) -> io::Result<File> {
    open_reparse_checked(path, GENERIC_READ)
}

/// `open_nofollow` 와 같되 삭제 공유를 주지 않는다 — 쥐고 있는 동안 그 폴더를 옮기거나 지우지 못한다
/// (산출물 경로를 내려가며 앞 조각을 쥘 때, F11)
pub fn open_nofollow_held(path: &Path) -> io::Result<File> {
    open_checked_sharing(path, GENERIC_READ, FILE_SHARE_READ | FILE_SHARE_WRITE)
}

/// `open_nofollow` 에 시각을 바꿀 권한(`FILE_WRITE_ATTRIBUTES`)을 더해 연다 — 쓴 blob 의 mtime 을 갱신하는 자리.
/// POSIX 는 읽기로 연 fd 로도 되므로 그쪽은 `open_nofollow` 와 같다
pub fn open_nofollow_touch(path: &Path) -> io::Result<File> {
    open_reparse_checked(path, GENERIC_READ | FILE_WRITE_ATTRIBUTES)
}

fn open_reparse_checked(path: &Path, access: u32) -> io::Result<File> {
    open_checked_sharing(path, access, FILE_SHARE_READ | FILE_SHARE_WRITE | FILE_SHARE_DELETE)
}

fn open_checked_sharing(path: &Path, access: u32, share: u32) -> io::Result<File> {
    let name = wide(path.as_os_str());
    // SAFETY: name 은 널로 끝난다
    let handle = unsafe {
        CreateFileW(
            name.as_ptr(),
            access,
            share,
            null(),
            OPEN_EXISTING,
            FILE_ATTRIBUTE_NORMAL | FILE_FLAG_OPEN_REPARSE_POINT | FILE_FLAG_BACKUP_SEMANTICS,
            null_mut(),
        )
    };
    if handle == INVALID_HANDLE_VALUE {
        return Err(last());
    }
    // SAFETY: 방금 연 핸들
    let file = unsafe { File::from_raw_handle(handle) };
    if is_reparse(&file)? { Err(link_error()) } else { Ok(file) }
}

/// 비공개 폴더를 만든다(소유자 · SYSTEM · Administrators 만, 안에 만드는 것이 물려받는다). 이미 있으면
/// `AlreadyExists`. `recursive` 면 위 폴더는 보통 접근 목록으로 먼저 만든다.
pub fn create_private_dir(path: &Path, recursive: bool) -> io::Result<()> {
    if recursive {
        if let Some(parent) = path.parent().filter(|p| !p.as_os_str().is_empty()) {
            std::fs::create_dir_all(parent)?;
        }
    }
    let name = wide(path.as_os_str());
    let (_sd, attrs) = private_attributes(true)?;
    // SAFETY: name 은 널로 끝나고 attrs 는 이 호출 동안 살아 있다
    if unsafe { CreateDirectoryW(name.as_ptr(), &attrs) } == 0 { Err(last()) } else { Ok(()) }
}

/// 있는 파일이나 폴더를 비공개로 바꾼다 — 접근 목록을 비공개 것으로 덮고 물려받기를 끊는다
/// (POSIX 의 `chmod 600` · `700`)
pub fn make_private(path: &Path, folder: bool) -> io::Result<()> {
    apply_sddl(path, &sddl_for(&current_sid()?, folder))
}

/// 시험이 임의의 접근 목록을 얹는 자리
#[cfg(test)]
pub fn set_sddl_for_test(path: &Path, sddl: &str) -> io::Result<()> {
    apply_sddl(path, sddl)
}

/// SDDL 의 소유자 · 접근 목록을 물려받기를 끊고 덮어쓴다
fn apply_sddl(path: &Path, sddl: &str) -> io::Result<()> {
    let sd = descriptor(sddl)?;
    let mut present = 0i32;
    let mut defaulted = 0i32;
    let mut dacl: *mut ACL = null_mut();
    // SAFETY: sd 는 유효한 서술자다
    if unsafe { GetSecurityDescriptorDacl(sd.0, &mut present, &mut dacl, &mut defaulted) } == 0 || present == 0 {
        return Err(last());
    }
    let name = wide(path.as_os_str());
    // SAFETY: name 은 널로 끝난다. dacl 은 sd 안을 가리킨다
    let code = unsafe {
        SetNamedSecurityInfoW(
            name.as_ptr(),
            SE_FILE_OBJECT,
            DACL_SECURITY_INFORMATION | PROTECTED_DACL_SECURITY_INFORMATION,
            null_mut(),
            null_mut(),
            dacl,
            null(),
        )
    };
    if code == ERROR_SUCCESS { Ok(()) } else { Err(io::Error::from_raw_os_error(code as i32)) }
}

/// 소유자와 접근 목록을 읽는다 — (소유자 SID 글자, 허용 항목의 SID 글자). 허용 항목은 접근 마스크가
/// 무엇이든 센다(Python `winrules` 도 그렇다). 모르는 종류의 항목이 있으면 오류다(fail-closed)
fn read_access(path: &Path) -> io::Result<(String, Vec<String>)> {
    let name = wide(path.as_os_str());
    let mut owner: *mut c_void = null_mut();
    let mut dacl: *mut ACL = null_mut();
    let mut sd: *mut c_void = null_mut();
    // SAFETY: name 은 널로 끝난다. 받은 sd 는 LocalFree 로 돌려준다
    let code = unsafe {
        GetNamedSecurityInfoW(
            name.as_ptr(),
            SE_FILE_OBJECT,
            OWNER_SECURITY_INFORMATION | DACL_SECURITY_INFORMATION,
            &mut owner,
            null_mut(),
            &mut dacl,
            null_mut(),
            &mut sd,
        )
    };
    if code != ERROR_SUCCESS {
        return Err(io::Error::from_raw_os_error(code as i32));
    }
    let _free = Local(sd);
    let owner = sid_text(owner)?;
    if dacl.is_null() {
        // 접근 목록이 없으면(NULL DACL) 모두에게 열려 있다
        return Ok((owner, vec![String::from("S-1-1-0")]));
    }
    // SAFETY: ACL_SIZE_INFORMATION 은 0 으로 채워도 유효하다
    let mut size: ACL_SIZE_INFORMATION = unsafe { std::mem::zeroed() };
    // SAFETY: dacl 은 유효한 ACL 이다
    let ok = unsafe {
        GetAclInformation(
            dacl,
            (&mut size as *mut ACL_SIZE_INFORMATION).cast(),
            std::mem::size_of::<ACL_SIZE_INFORMATION>() as u32,
            AclSizeInformation,
        )
    };
    if ok == 0 {
        return Err(last());
    }
    let mut allowed = Vec::new();
    for index in 0..size.AceCount {
        let mut ace: *mut c_void = null_mut();
        // SAFETY: index 는 항목 수 안이다
        if unsafe { GetAce(dacl, index, &mut ace) } == 0 {
            return Err(last());
        }
        // SAFETY: GetAce 가 준 항목은 ACE_HEADER 로 시작한다
        let header = unsafe { std::ptr::read_unaligned(ace.cast::<ACE_HEADER>()) };
        let sid_at = match header.AceType {
            // 거부 항목은 접근을 넓히지 않는다
            ACCESS_DENIED_ACE_TYPE
            | ACCESS_DENIED_OBJECT_ACE_TYPE
            | ACCESS_DENIED_CALLBACK_ACE_TYPE
            | ACCESS_DENIED_CALLBACK_OBJECT_ACE_TYPE => continue,
            // 허용 항목: 머리(4) + 마스크(4) 뒤에 SID 가 온다. 콜백 항목의 조건은 SID 뒤에 붙는다
            ACCESS_ALLOWED_ACE_TYPE | ACCESS_ALLOWED_CALLBACK_ACE_TYPE => std::mem::offset_of!(ACCESS_ALLOWED_ACE, SidStart),
            // 객체 항목: 마스크 뒤에 Flags(4)와 켜진 만큼의 GUID(16)가 먼저 온다
            ACCESS_ALLOWED_OBJECT_ACE_TYPE | ACCESS_ALLOWED_CALLBACK_OBJECT_ACE_TYPE => {
                // SAFETY: 객체 항목은 머리 · 마스크 · Flags 를 가진다
                let flags = unsafe { std::ptr::read_unaligned(ace.cast::<u8>().add(8).cast::<u32>()) };
                let mut at = 12;
                if flags & ACE_OBJECT_TYPE_PRESENT != 0 {
                    at += 16;
                }
                if flags & ACE_INHERITED_OBJECT_TYPE_PRESENT != 0 {
                    at += 16;
                }
                at
            }
            // 모르는 종류를 건너뛰면 읽지 못한 접근을 비공개로 세게 된다 — 읽을 수 없는 목록이다
            _ => return Err(io::Error::new(io::ErrorKind::InvalidData, "an access entry of an unknown kind")),
        };
        // SAFETY: GetAce 가 준 허용 항목이고 SID 는 위에서 센 자리에서 시작한다
        let sid = unsafe { ace.cast::<u8>().add(sid_at) };
        allowed.push(sid_text(sid.cast())?);
    }
    Ok((owner, allowed))
}

/// 비공개가 아니면 까닭 한 줄(영어, 경로는 없다). 접근 목록을 읽지 못해도 문제다(fail-open 금지).
/// 허용 항목이 소유자 · SYSTEM · Administrators 밖에 있거나 소유자가 내가 아니면 문제다
pub fn private_problem(path: &Path) -> Option<String> {
    let me = match current_sid() {
        Ok(me) => me,
        Err(_) => return Some(String::from("the current account cannot be read")),
    };
    let (owner, allowed) = match read_access(path) {
        Ok(found) => found,
        Err(e) => {
            let code = e.raw_os_error().map(|c| format!(" (WinError {c})")).unwrap_or_default();
            return Some(format!("its access list cannot be read{code}"));
        }
    };
    let mut strangers: Vec<String> = Vec::new();
    if owner != me && owner != ADMINISTRATORS_SID {
        strangers.push(owner);
    }
    for sid in allowed {
        if sid != me && sid != SYSTEM_SID && sid != ADMINISTRATORS_SID && !strangers.contains(&sid) {
            strangers.push(sid);
        }
    }
    if strangers.is_empty() {
        None
    } else {
        Some(format!("other accounts can open it or own it: {}", strangers.join(", ")))
    }
}

/// 소유자가 이 계정인가(Windows 의 `st_uid` 는 늘 0 이라 소유자 SID 로 본다)
pub fn owned_by_me(path: &Path) -> io::Result<bool> {
    let (owner, _) = read_access(path)?;
    Ok(owner == current_sid()?)
}

// ── 프로세스 ─────────────────────────────────────────────────────────────────

fn open_process(pid: i64, access: u32) -> Result<Handle, i32> {
    let Ok(pid) = u32::try_from(pid) else {
        return Err(ERROR_INVALID_PARAMETER);
    };
    if pid == 0 {
        return Err(ERROR_INVALID_PARAMETER);
    }
    // SAFETY: 조회용으로 연다
    let handle = unsafe { OpenProcess(access, 0, pid) };
    if handle.is_null() { Err(last().raw_os_error().unwrap_or(0)) } else { Ok(Handle(handle)) }
}

/// 그 pid 의 프로세스가 살아 있는가. 열 수 없으면 접근 거부는 「있다」, 없는 pid 는 「없다」, 그 밖의
/// 오류는 모르므로 「있다」다(없다고 하면 도는 프로세스를 확인됨으로 닫는다). 열었어도 기다림이
/// 끝남(`WAIT_OBJECT_0`)이 아니면(시간 초과 · `WAIT_FAILED` · 그 밖) 「있다」다
pub fn pid_alive(pid: i64) -> bool {
    match open_process(pid, PROCESS_QUERY_LIMITED_INFORMATION | SYNCHRONIZE) {
        Err(ERROR_INVALID_PARAMETER) => false,
        Err(ERROR_ACCESS_DENIED) => true,
        Err(_) => true,
        Ok(handle) => {
            // SAFETY: 열린 핸들을 기다리지 않고 본다
            alive_after_wait(unsafe { WaitForSingleObject(handle.0, 0) })
        }
    }
}

/// 핸들을 0 초 기다린 결과로 본 「살아 있나」
pub fn alive_after_wait(wait: u32) -> bool {
    wait != WAIT_OBJECT_0
}

/// 그룹이 살아 있나. 이 프로세스가 띄운 트리(`spawn_tracked`)면 Job 에 프로세스가 남았는지 본다 —
/// 리더가 끝나도 손자가 도는 동안은 참이다(F5). 수를 못 읽으면 「있다」다. 모르는 pid 는 그 프로세스
/// 하나의 살아 있음이다
pub fn group_alive(pgid: i64) -> bool {
    if let Some(tree) = u32::try_from(pgid).ok().and_then(tree_of) {
        return tree.active().map_or(true, |n| n > 0);
    }
    pid_alive(pgid)
}

/// 이 프로세스가 띄운 트리들 — 리더의 pid 가 열쇠다. 놓기 전(`forget_tree`)까지 Job 핸들이 열려 있다
static TREES: std::sync::Mutex<Vec<(u32, std::sync::Arc<ProcessTree>)>> = std::sync::Mutex::new(Vec::new());

fn tree_of(pid: u32) -> Option<std::sync::Arc<ProcessTree>> {
    let trees = TREES.lock().unwrap_or_else(|e| e.into_inner());
    trees.iter().find(|(p, _)| *p == pid).map(|(_, t)| t.clone())
}

/// 새 Job 에 명령을 띄우고 그 트리를 리더의 pid 로 기록한다(`group_alive` · `ask_tree_to_stop` ·
/// `terminate_tree` 가 본다). `forget_tree` 로 놓을 때까지 Job 핸들이 열려 있다 — 놓으면 남은
/// 프로세스가 끝난다
pub fn spawn_tracked(cmd: &mut Command) -> io::Result<Child> {
    spawn_tracked_with(cmd, 0)
}

fn spawn_tracked_with(cmd: &mut Command, extra_flags: u32) -> io::Result<Child> {
    let tree = ProcessTree::new()?;
    let child = tree.spawn_with(cmd, extra_flags)?;
    let mut trees = TREES.lock().unwrap_or_else(|e| e.into_inner());
    // pid 는 다시 쓰인다 — 같은 pid 의 옛 기록은 놓는다(리더가 거둬진 뒤 `forget_tree` 를 못 불렀다면)
    trees.retain(|(p, _)| *p != child.id());
    trees.push((child.id(), std::sync::Arc::new(tree)));
    Ok(child)
}

/// 시험이 콘솔 밖(`DETACHED_PROCESS`)의 리더를 만든다
#[cfg(test)]
pub(crate) fn spawn_tracked_detached(cmd: &mut Command) -> io::Result<Child> {
    spawn_tracked_with(cmd, 0x0000_0008)
}

/// 기록한 트리를 놓는다 — 마지막 참조가 사라지면 Job 이 닫혀 남은 프로세스가 끝난다
pub fn forget_tree(pid: u32) {
    let gone = {
        let mut trees = TREES.lock().unwrap_or_else(|e| e.into_inner());
        trees.iter().position(|(p, _)| *p == pid).map(|i| trees.remove(i))
    };
    drop(gone); // 잠금 밖에서 닫는다
}

/// 기록한 트리의 프로세스 pid 들(없으면 빈 목록)
pub fn tree_pids(pid: u32) -> Vec<u32> {
    tree_of(pid).and_then(|t| t.pids().ok()).unwrap_or_default()
}

/// 기록한 트리의 프로세스 그룹에 공손한 멈춤(Ctrl-Break)을 보낸다. 보냈으면 참 — 못 보냈으면 거짓이고
/// 부르는 쪽이 트리를 바로 끝낸다. 기록이 없는 pid 에는 보내지 않는다.
///
/// 보내기 전에 본다(Python `winproc.Tree.ask_to_stop` 과 같은 두 가지): 리더가 살아 있어야 하고, 그 pid
/// 가 이 프로세스의 콘솔 프로세스 목록에 있어야 한다. 콘솔 밖의 그룹 번호를 주면 API 가 성공이라고
/// 답하면서 이 프로세스에 신호를 보내므로 rcmw 의 종료 처리가 돌아 워커가 스스로 멈춘다. 보기와 보내기는
/// 한 동작이 아니라 그 사이에 바뀔 수 있다 — 그래서 유예 뒤의 `terminate_tree` 는 늘 필요하다. 오류는
/// 모두 거짓이다
pub fn ask_tree_to_stop(pid: u32) -> bool {
    super::ask_to_stop_with(
        tree_of(pid).is_some(),
        pid,
        || pid_alive(i64::from(pid)),
        console_pids,
        // SAFETY: 프로세스 그룹 번호(`CREATE_NEW_PROCESS_GROUP` 으로 띄운 리더의 pid)만 준다
        |group| unsafe { GenerateConsoleCtrlEvent(CTRL_BREAK_EVENT, group) != 0 },
    )
}

/// 이 프로세스가 붙은 콘솔의 프로세스 pid 들. 콘솔이 없으면 빈 목록이다
pub fn console_pids() -> io::Result<Vec<u32>> {
    let mut buf = vec![0u32; 64];
    loop {
        // SAFETY: buf 는 알린 칸 수만큼 쓸 수 있다
        let n = unsafe { GetConsoleProcessList(buf.as_mut_ptr(), buf.len() as u32) } as usize;
        if n == 0 {
            // 콘솔이 없거나 읽지 못했다 — 어느 쪽이든 그 pid 를 콘솔에서 본 것이 아니다
            return Ok(Vec::new());
        }
        if n <= buf.len() {
            buf.truncate(n);
            return Ok(buf);
        }
        buf.resize(n + 8, 0); // 모자라면 필요한 수를 돌려준다 — 그 크기로 다시
    }
}

/// 죽은 세션이 남긴 「그룹」에 신호를 보낸다(`proc.json` 의 pgid — 리더 pid). POSIX 의 `killpg` 짝이다.
/// 이 프로세스가 띄운 트리면 그 Job 을 다루고, 아니면 그 프로세스를 pid 로 끝낸다(남의 Job 은 못 건드린다 —
/// 죽은 rcmw 의 Job 은 핸들이 닫히며 이미 끝났다). 없는 프로세스는 `ESRCH`, 열 수 없으면 `EPERM`
pub fn send_group(pgid: i64, sig: i32) -> io::Result<()> {
    let Ok(pid) = u32::try_from(pgid) else {
        return Err(io::Error::from_raw_os_error(libc::ESRCH));
    };
    if tree_of(pid).is_some() {
        if sig != SIGKILL_NUMBER && ask_tree_to_stop(pid) {
            return Ok(());
        }
        return if terminate_tree(pid) { Ok(()) } else { Err(io::Error::from_raw_os_error(libc::EPERM)) };
    }
    match open_process(pgid, PROCESS_TERMINATE) {
        Err(ERROR_INVALID_PARAMETER) => Err(io::Error::from_raw_os_error(libc::ESRCH)),
        // 끝났지만 누가 핸들을 쥐고 있는 프로세스는 끝낼 권한으로는 안 열린다 — 이미 끝났으면 없는 것이다
        Err(_) if !pid_alive(pgid) => Err(io::Error::from_raw_os_error(libc::ESRCH)),
        Err(_) => Err(io::Error::from_raw_os_error(libc::EPERM)),
        Ok(handle) => {
            // SAFETY: 끝낼 권한으로 연 핸들이다
            if unsafe { TerminateProcess(handle.0, 1) } == 0 { Err(io::Error::from_raw_os_error(libc::EPERM)) } else { Ok(()) }
        }
    }
}

/// 기록한 트리 전체를 바로 끝낸다. 기록이 없거나 끝내지 못했으면 거짓
pub fn terminate_tree(pid: u32) -> bool {
    tree_of(pid).is_some_and(|t| t.terminate().is_ok())
}

/// `win:<생성 FILETIME>` — Python `winproc.process_start` 와 같은 글자. 없거나 못 읽으면 None
pub fn process_start(pid: i64) -> Option<String> {
    let handle = open_process(pid, PROCESS_QUERY_LIMITED_INFORMATION).ok()?;
    let zero = FILETIME { dwLowDateTime: 0, dwHighDateTime: 0 };
    let (mut created, mut exited, mut kernel, mut user) = (zero, zero, zero, zero);
    // SAFETY: 열린 핸들과 쓸 수 있는 FILETIME 넷
    if unsafe { GetProcessTimes(handle.0, &mut created, &mut exited, &mut kernel, &mut user) } == 0 {
        return None;
    }
    let ticks = (u64::from(created.dwHighDateTime) << 32) | u64::from(created.dwLowDateTime);
    // 끝난 프로세스를 누가 핸들로 쥐고 있어도 신원은 없다
    let mut code = 0u32;
    // SAFETY: 열린 핸들
    if unsafe { GetExitCodeProcess(handle.0, &mut code) } != 0 && code != STILL_ACTIVE {
        return None;
    }
    Some(format!("win:{ticks}"))
}

#[link(name = "ntdll")]
unsafe extern "system" {
    fn NtResumeProcess(process: HANDLE) -> i32;
}

/// 프로세스 트리 — `KILL_ON_JOB_CLOSE` 인 Job Object. 이 값을 놓으면(프로세스가 어떻게 죽든) 커널이
/// 안의 프로세스를 모두 끝낸다.
pub struct ProcessTree {
    job: HANDLE,
}

// SAFETY: Job Object 핸들은 어느 스레드에서든 쓸 수 있다
unsafe impl Send for ProcessTree {}
unsafe impl Sync for ProcessTree {}

impl ProcessTree {
    pub fn new() -> io::Result<ProcessTree> {
        // SAFETY: 이름 없는 Job Object
        let job = unsafe { CreateJobObjectW(null(), null()) };
        if job.is_null() {
            return Err(last());
        }
        let tree = ProcessTree { job };
        // SAFETY: JOBOBJECT_EXTENDED_LIMIT_INFORMATION 은 0 으로 채워도 유효하다
        let mut limits: JOBOBJECT_EXTENDED_LIMIT_INFORMATION = unsafe { std::mem::zeroed() };
        limits.BasicLimitInformation.LimitFlags = JOB_OBJECT_LIMIT_KILL_ON_JOB_CLOSE;
        // SAFETY: limits 는 이 호출 동안 살아 있다
        let ok = unsafe {
            SetInformationJobObject(
                tree.job,
                JobObjectExtendedLimitInformation,
                (&limits as *const JOBOBJECT_EXTENDED_LIMIT_INFORMATION).cast(),
                std::mem::size_of::<JOBOBJECT_EXTENDED_LIMIT_INFORMATION>() as u32,
            )
        };
        if ok == 0 {
            return Err(last()); // tree 가 Drop 으로 핸들을 닫는다
        }
        Ok(tree)
    }

    /// 명령을 멈춘 채 만들어 Job 에 넣은 다음 재개한다. 그 명령이 띄우는 손자도 모두 들어간다. 넣거나
    /// 재개하지 못하면 그 프로세스를 끝내고 오류를 돌려준다 — 추적하지 못하는 명령은 한 줄도 돌지
    /// 않는다. 호출하는 쪽이 `creation_flags` 를 따로 주면 덮어쓴다.
    pub fn spawn(&self, cmd: &mut Command) -> io::Result<Child> {
        self.spawn_with(cmd, 0)
    }

    /// `spawn` 에 만들기 깃발을 더한다(시험이 콘솔 밖의 리더를 만드는 데 쓴다)
    fn spawn_with(&self, cmd: &mut Command, extra_flags: u32) -> io::Result<Child> {
        cmd.creation_flags(CREATE_SUSPENDED | CREATE_NEW_PROCESS_GROUP | extra_flags);
        let mut child = cmd.spawn()?;
        let put = (|| {
            // SAFETY: child 의 핸들은 모든 접근 권한으로 열려 있다
            if unsafe { AssignProcessToJobObject(self.job, child.as_raw_handle()) } == 0 {
                return Err(last());
            }
            // SAFETY: 같은 핸들. 멈춘 프로세스를 재개한다
            let status = unsafe { NtResumeProcess(child.as_raw_handle()) };
            if status < 0 { Err(io::Error::other(format!("NtResumeProcess: {status:#x}"))) } else { Ok(()) }
        })();
        if let Err(e) = put {
            let _ = child.kill();
            let _ = child.wait();
            return Err(e);
        }
        Ok(child)
    }

    /// 트리 전체를 바로 끝낸다
    pub fn terminate(&self) -> io::Result<()> {
        // SAFETY: 쥔 핸들
        if unsafe { TerminateJobObject(self.job, 1) } == 0 { Err(last()) } else { Ok(()) }
    }

    /// 살아 있는 프로세스 수
    pub fn active(&self) -> io::Result<u32> {
        // SAFETY: 0 으로 채운 구조체
        let mut info: JOBOBJECT_BASIC_ACCOUNTING_INFORMATION = unsafe { std::mem::zeroed() };
        // SAFETY: info 는 요청한 크기다
        let ok = unsafe {
            QueryInformationJobObject(
                self.job,
                JobObjectBasicAccountingInformation,
                (&mut info as *mut JOBOBJECT_BASIC_ACCOUNTING_INFORMATION).cast(),
                std::mem::size_of::<JOBOBJECT_BASIC_ACCOUNTING_INFORMATION>() as u32,
                null_mut(),
            )
        };
        if ok == 0 { Err(last()) } else { Ok(info.ActiveProcesses) }
    }

    /// Job 안 프로세스의 pid 들(최대 256개 — 그 이상이면 앞의 256개만이다)
    pub fn pids(&self) -> io::Result<Vec<u32>> {
        const SLOTS: usize = 256;
        // 머리(두 u32)와 pid 칸들을 `usize` 칸으로 맞춰 둔다: 1 칸 = 머리, 그 뒤 SLOTS 칸
        let mut buf = vec![0usize; 1 + SLOTS];
        // SAFETY: buf 는 요청한 바이트 수만큼 쓸 수 있다
        let ok = unsafe {
            QueryInformationJobObject(
                self.job,
                JobObjectBasicProcessIdList,
                buf.as_mut_ptr().cast(),
                (buf.len() * std::mem::size_of::<usize>()) as u32,
                null_mut(),
            )
        };
        if ok == 0 {
            return Err(last());
        }
        // 머리: NumberOfAssignedProcesses(u32), NumberOfProcessIdsInList(u32), 그 뒤 pid 칸(usize)
        let listed = (buf[0] >> 32) as u32 as usize;
        Ok(buf[1..1 + listed.min(SLOTS)].iter().map(|p| *p as u32).collect())
    }

    /// `limit` 안에 트리가 비면 참. 수를 못 읽으면 비지 않은 것이다
    pub fn wait_empty(&self, limit: Duration) -> bool {
        let began = Instant::now();
        loop {
            if self.active().is_ok_and(|n| n == 0) {
                return true;
            }
            if began.elapsed() >= limit {
                return false;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
    }
}

impl Drop for ProcessTree {
    fn drop(&mut self) {
        // SAFETY: 이 구조체가 쥔 핸들이다. 닫으면 `KILL_ON_JOB_CLOSE` 로 트리가 끝난다
        unsafe { CloseHandle(self.job) };
    }
}

// ── 콘솔 신호 ────────────────────────────────────────────────────────────────

/// 종료 신호를 받는 함수 — 인자는 POSIX 호환 번호다(Ctrl-C · Ctrl-Break · 닫기 · 로그오프 · 종료는 모두
/// 「종료 요청」이라 15 로 준다)
pub type ShutdownHandler = extern "C" fn(i32);

static HANDLER: AtomicUsize = AtomicUsize::new(0);
const SIGTERM_LIKE: i32 = 15;

unsafe extern "system" fn console_event(_kind: u32) -> i32 {
    let at = HANDLER.load(Ordering::SeqCst);
    if at == 0 {
        return 0;
    }
    // SAFETY: `install_shutdown_handler` 가 `ShutdownHandler` 의 주소만 넣었다
    let handler: ShutdownHandler = unsafe { std::mem::transmute::<usize, ShutdownHandler>(at) };
    handler(SIGTERM_LIKE);
    1
}

/// Ctrl-C · Ctrl-Break · 콘솔 닫기 · 로그오프 · 종료를 `handler` 로 보낸다(`SetConsoleCtrlHandler`)
pub fn install_shutdown_handler(handler: ShutdownHandler) -> io::Result<()> {
    HANDLER.store(handler as usize, Ordering::SeqCst);
    // SAFETY: console_event 는 'static 이고 시그니처가 맞다
    if unsafe { SetConsoleCtrlHandler(Some(console_event), 1) } == 0 { Err(last()) } else { Ok(()) }
}

// ── OS 문자열 ────────────────────────────────────────────────────────────────

/// `OsStr` 의 바이트 — Windows 의 이름은 UTF-16 이라 UTF-8 로 바꾼다(짝이 안 맞는 글자는 대체 문자)
pub fn os_str_bytes(s: &OsStr) -> std::borrow::Cow<'_, [u8]> {
    match s.to_string_lossy() {
        std::borrow::Cow::Borrowed(text) => std::borrow::Cow::Borrowed(text.as_bytes()),
        std::borrow::Cow::Owned(text) => std::borrow::Cow::Owned(text.into_bytes()),
    }
}

/// `OsString` 을 UTF-8 바이트로
pub fn os_string_into_bytes(s: std::ffi::OsString) -> Vec<u8> {
    s.to_string_lossy().into_owned().into_bytes()
}

/// UTF-8 바이트에서 `OsString` 으로(잘못된 바이트는 대체 문자)
pub fn os_string_from_bytes(b: Vec<u8>) -> std::ffi::OsString {
    std::ffi::OsString::from(String::from_utf8_lossy(&b).into_owned())
}

/// 컴퓨터 이름(DNS 호스트 이름, `GetComputerNameExW`)
pub fn hostname() -> Option<String> {
    let mut size = 0u32;
    // SAFETY: 필요한 크기를 묻는다(이때 실패가 정상이다)
    unsafe { GetComputerNameExW(ComputerNameDnsHostname, null_mut(), &mut size) };
    if size == 0 {
        return None;
    }
    let mut buf = vec![0u16; size as usize];
    // SAFETY: buf 는 size 칸이다
    if unsafe { GetComputerNameExW(ComputerNameDnsHostname, buf.as_mut_ptr(), &mut size) } == 0 {
        return None;
    }
    Some(String::from_utf16_lossy(&buf[..size as usize]))
}

unsafe extern "C" {
    /// UCRT 의 `_mktime64` — 이 머신의 시간대로 푼 지역 시각의 UNIX 초
    fn _mktime64(tm: *mut libc::tm) -> i64;
}

/// 이 머신의 시간대로 푼 지역 시각의 UNIX 초(`_mktime64`)
pub fn local_mktime(tm: &mut libc::tm) -> i64 {
    // SAFETY: tm 은 채워 둔 구조체다
    unsafe { _mktime64(tm) }
}

/// 유효 사용자 번호 — Windows 에는 없다(소유자는 SID 로 본다, `owned_by_me` · `private_problem`)
pub fn euid() -> u32 {
    0
}
