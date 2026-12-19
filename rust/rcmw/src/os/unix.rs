//! POSIX(macOS · Linux) 플랫폼 층(M17 R1, 결정 771). 지금 코드를 그대로 옮겨 담았다 — 호출하던 자리의
//! 본문이 이 함수들의 본문이다. 동작은 같고 POSIX 골든도 그대로다. 같은 이름의 Windows 짝은 `windows.rs`.

use std::ffi::CString;
use std::fs::{DirBuilder, File, OpenOptions};
use std::io;
use std::os::fd::AsRawFd;
use std::os::unix::ffi::OsStrExt;
use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt, PermissionsExt};
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Child, Command};
use std::sync::atomic::{AtomicI32, Ordering};
use std::time::{Duration, Instant};

use super::PrivateOpen;

// ── 잠금 ─────────────────────────────────────────────────────────────────────

/// 파일을 기다리지 않고 잠근다(`flock(LOCK_EX | LOCK_NB)`). 잡았으면 `Ok(true)`, 다른 쪽이 쥐었으면
/// `Ok(false)`. 파일을 닫거나 프로세스가 끝나면 풀린다.
pub fn try_lock(file: &File) -> io::Result<bool> {
    // SAFETY: 열린 fd 에 flock(2) 만 부른다
    if unsafe { libc::flock(file.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) } == 0 {
        return Ok(true);
    }
    let e = io::Error::last_os_error();
    if e.raw_os_error() == Some(libc::EWOULDBLOCK) { Ok(false) } else { Err(e) }
}

/// `try_lock` 으로 잡은 잠금을 푼다
pub fn unlock(file: &File) -> io::Result<()> {
    // SAFETY: 열린 fd 에 flock(2) 만 부른다
    if unsafe { libc::flock(file.as_raw_fd(), libc::LOCK_UN) } == 0 { Ok(()) } else { Err(io::Error::last_os_error()) }
}

// ── 난수 · 시계 · 사용자 ──────────────────────────────────────────────────────

/// 운영체제의 CSPRNG 로 채운다(`client.rs` 에서 옮겼다)
pub fn fill_random(buf: &mut [u8]) {
    use std::io::Read;
    // getentropy(2) 는 macOS · Linux(glibc 2.25+) 둘 다 있다. 실패하면 /dev/urandom
    // SAFETY: buf 는 256 바이트 이하의 쓸 수 있는 메모리다
    if unsafe { libc::getentropy(buf.as_mut_ptr().cast(), buf.len()) } == 0 {
        return;
    }
    let mut f = std::fs::File::open("/dev/urandom").expect("no CSPRNG on this machine");
    f.read_exact(buf).expect("cannot read /dev/urandom");
}

/// 단조 시계(나노초) — Python `time.monotonic()` 과 같은 것(macOS CLOCK_UPTIME_RAW, 그 밖 MONOTONIC).
/// `runner.rs` 의 `monotonic` 에서 옮겼다
pub fn monotonic_ns() -> u64 {
    #[cfg(target_os = "macos")]
    const CLOCK: libc::clockid_t = libc::CLOCK_UPTIME_RAW;
    #[cfg(not(target_os = "macos"))]
    const CLOCK: libc::clockid_t = libc::CLOCK_MONOTONIC;
    let mut ts = libc::timespec { tv_sec: 0, tv_nsec: 0 };
    unsafe { libc::clock_gettime(CLOCK, &mut ts) };
    ts.tv_sec as u64 * 1_000_000_000 + ts.tv_nsec as u64
}

/// `~` · `~user` 를 푼 홈 폴더 글자(`git.rs` 의 `user_home` 에서 옮겼다). `None` 은 이 계정이다
pub fn user_home(user: Option<&str>) -> Option<String> {
    // SAFETY: getpw* 는 정적 버퍼를 돌려준다 — 곧바로 복사한다
    unsafe {
        let pw = match user {
            None => libc::getpwuid(libc::geteuid()),
            Some(u) => {
                let c = CString::new(u).ok()?;
                libc::getpwnam(c.as_ptr())
            }
        };
        if pw.is_null() || (*pw).pw_dir.is_null() {
            return None;
        }
        Some(std::ffi::CStr::from_ptr((*pw).pw_dir).to_string_lossy().into_owned())
    }
}

/// 사용자의 홈 폴더(`HOME`, 없으면 계정 데이터베이스)
pub fn home_dir() -> Option<PathBuf> {
    std::env::var_os("HOME").filter(|v| !v.is_empty()).map(PathBuf::from).or_else(|| user_home(None).map(PathBuf::from))
}

/// 루트로 도는가(`euid == 0`)
pub fn is_root() -> Option<bool> {
    // SAFETY: geteuid 는 실패하지 않는다
    Some(unsafe { libc::geteuid() == 0 })
}

/// 논리 프로세서 수(`host.rs` 에서 옮겼다)
pub fn online_cpus() -> Option<u32> {
    // SAFETY: sysconf 는 실패하면 -1
    let n = unsafe { libc::sysconf(libc::_SC_NPROCESSORS_ONLN) };
    (n > 0).then_some(n as u32)
}

/// 1 · 5 · 15 분 부하 평균(반올림하지 않은 값, `host.rs` 에서 옮겼다)
pub fn loadavg() -> Option<[f64; 3]> {
    let mut l = [0f64; 3];
    // SAFETY: 세 칸 배열
    let n = unsafe { libc::getloadavg(l.as_mut_ptr(), 3) };
    (n == 3).then_some(l)
}

/// Windows 의 CPU 시간 — POSIX 에는 없다(리눅스는 `/proc/stat`, macOS 는 `top`)
pub fn system_times() -> Option<(u64, u64, u64)> {
    None
}

/// Windows 의 판 번호 — POSIX 에는 없다
pub fn os_version() -> Option<(u32, u32, u32, bool)> {
    None
}

/// Windows 의 `MachineGuid` — POSIX 는 `ioreg` · `machine-id` 를 쓴다
pub fn machine_guid() -> Option<String> {
    None
}

/// Windows 의 CPU 구조 이름 — POSIX 는 `uname -m` 을 쓴다
pub fn machine() -> Option<String> {
    None
}

/// 물리 메모리의 (전체, 쓸 수 있는) 바이트 — POSIX 는 `/proc` · `vm_stat` 으로 읽으므로 여기서는 모른다
pub fn memory() -> Option<(u64, u64)> {
    None
}

/// 그 경로가 앉은 파일 시스템의 (쓴, 빈, 전체) 바이트(`host.rs` 의 `disk_usage` 에서 옮겼다)
pub fn disk_usage(path: &Path) -> Option<(i128, i128, i128)> {
    let c = CString::new(path.as_os_str().as_bytes()).ok()?;
    // SAFETY: c 는 NUL 로 끝나고 st 는 쓸 수 있는 메모리다
    let mut st: libc::statvfs = unsafe { std::mem::zeroed() };
    if unsafe { libc::statvfs(c.as_ptr(), &mut st) } != 0 {
        return None;
    }
    let frsize = st.f_frsize as i128;
    let total = st.f_blocks as i128 * frsize;
    let free = st.f_bavail as i128 * frsize;
    let used = (st.f_blocks as i128 - st.f_bfree as i128) * frsize;
    Some((used, free, total))
}

// ── 파일: 비공개 · 링크 · 소유자 ──────────────────────────────────────────────

/// `PrivateOpen` 대로 연다. 새 파일은 `o.mode`(0600 · 0700)로 만든다
pub fn open_private(path: &Path, o: &PrivateOpen) -> io::Result<File> {
    let mut opts = OpenOptions::new();
    opts.read(o.read).write(o.write);
    if o.create_new {
        opts.create_new(true);
    } else {
        opts.create(true).truncate(o.truncate);
    }
    if o.nofollow {
        opts.custom_flags(libc::O_NOFOLLOW);
    }
    opts.mode(o.mode);
    opts.open(path)
}

/// 폴더의 이름 바꾸기 기록을 디스크에 내린다(폴더를 열어 `fsync`)
pub fn sync_dir_path(path: &Path) -> io::Result<()> {
    File::open(path)?.sync_all()
}

/// 링크를 따라가지 않고 읽기로 연다(`O_NOFOLLOW`). 링크면 오류다
pub fn open_nofollow(path: &Path) -> io::Result<File> {
    OpenOptions::new().read(true).custom_flags(libc::O_NOFOLLOW).open(path)
}

/// 시각을 바꿀 fd 로 연다 — POSIX 는 읽기 fd 로도 `futimens` 가 되므로 `open_nofollow` 와 같다
pub fn open_nofollow_touch(path: &Path) -> io::Result<File> {
    open_nofollow(path)
}

/// 비공개 폴더(0700)를 만든다. 이미 있으면 `AlreadyExists`
pub fn create_private_dir(path: &Path, recursive: bool) -> io::Result<()> {
    DirBuilder::new().recursive(recursive).mode(0o700).create(path)
}

/// 있는 파일이나 폴더를 비공개로 바꾼다(`chmod 600` · `700`)
pub fn make_private(path: &Path, folder: bool) -> io::Result<()> {
    std::fs::set_permissions(path, std::fs::Permissions::from_mode(if folder { 0o700 } else { 0o600 }))
}

/// 비공개가 아니면 까닭 한 줄(영어, 경로는 없다): 소유자가 내가 아니거나 그룹 · 남이 접근한다
pub fn private_problem(path: &Path) -> Option<String> {
    let meta = match std::fs::symlink_metadata(path) {
        Ok(meta) => meta,
        Err(_) => return Some(String::from("it cannot be read")),
    };
    // SAFETY: geteuid 는 실패하지 않는다
    if meta.uid() != unsafe { libc::geteuid() } {
        return Some(String::from("another account owns it"));
    }
    if meta.mode() & 0o077 != 0 {
        return Some(String::from("group or other accounts can access it"));
    }
    None
}

/// 소유자가 이 계정인가
pub fn owned_by_me(path: &Path) -> io::Result<bool> {
    // SAFETY: geteuid 는 실패하지 않는다
    Ok(std::fs::symlink_metadata(path)?.uid() == unsafe { libc::geteuid() })
}

// ── 프로세스 ─────────────────────────────────────────────────────────────────

/// Python `_pid_alive`: `kill(pid, 0)` 이 ESRCH 가 아니면 산 것(EPERM 도 산 것). `ident.rs` 에서 옮겼다
pub fn pid_alive(pid: i64) -> bool {
    let Ok(pid) = libc::pid_t::try_from(pid) else {
        return false;
    };
    if unsafe { libc::kill(pid, 0) } == 0 {
        return true;
    }
    std::io::Error::last_os_error().raw_os_error() != Some(libc::ESRCH)
}

/// Python `_group_alive`: `killpg(pgid, 0)` 이 ESRCH 가 아니면 그룹이 있다. `ident.rs` 에서 옮겼다
pub fn group_alive(pgid: i64) -> bool {
    let Ok(pgid) = libc::pid_t::try_from(pgid) else {
        return false;
    };
    if unsafe { libc::killpg(pgid, 0) } == 0 {
        return true;
    }
    std::io::Error::last_os_error().raw_os_error() != Some(libc::ESRCH)
}

/// 프로세스 신원 문자열(`linux:<n>` · `ps:<값>`). 못 읽으면 None — 「모름」이다
pub fn process_start(pid: i64) -> Option<String> {
    crate::ident::process_start(pid)
}

/// 프로세스 트리 — 새 프로세스 그룹이다. Windows 의 Job Object 와 달리 놓아도 트리를 끝내지 않는다
/// (POSIX 는 `killpg` 로 끝낸다)
pub struct ProcessTree {
    pgid: AtomicI32,
}

impl ProcessTree {
    pub fn new() -> io::Result<ProcessTree> {
        Ok(ProcessTree { pgid: AtomicI32::new(0) })
    }

    /// 명령을 새 프로세스 그룹의 우두머리로 띄운다
    pub fn spawn(&self, cmd: &mut Command) -> io::Result<Child> {
        cmd.process_group(0);
        let child = cmd.spawn()?;
        self.pgid.store(child.id() as i32, Ordering::SeqCst);
        Ok(child)
    }

    /// 그룹 전체를 SIGKILL 로 끝낸다
    pub fn terminate(&self) -> io::Result<()> {
        let pgid = self.pgid.load(Ordering::SeqCst);
        if pgid <= 0 {
            return Ok(());
        }
        // SAFETY: killpg(2) 에 이 트리의 그룹 번호만 준다
        if unsafe { libc::killpg(pgid, libc::SIGKILL) } == 0 { Ok(()) } else { Err(io::Error::last_os_error()) }
    }

    /// 트리가 남아 있으면 1, 비었으면 0 — 그룹은 있고 없고만 안다
    pub fn active(&self) -> io::Result<u32> {
        let pgid = self.pgid.load(Ordering::SeqCst);
        if pgid <= 0 {
            return Ok(0);
        }
        Ok(u32::from(group_alive(i64::from(pgid))))
    }

    /// `limit` 안에 트리가 비면 참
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

// ── 종료 신호 ────────────────────────────────────────────────────────────────

/// 종료 신호를 받는 함수 — 신호 번호를 받는다(async-signal-safe 여야 한다)
pub type ShutdownHandler = extern "C" fn(i32);

/// SIGTERM · SIGINT 를 `handler` 로 보낸다(`worker.rs` 의 `install_signals` 에서 옮겼다)
pub fn install_shutdown_handler(handler: ShutdownHandler) -> io::Result<()> {
    for sig in [libc::SIGTERM, libc::SIGINT] {
        // SAFETY: 처리기는 부르는 쪽이 준 async-signal-safe 함수다
        unsafe {
            let mut sa: libc::sigaction = std::mem::zeroed();
            sa.sa_sigaction = handler as *const () as usize;
            sa.sa_flags = libc::SA_RESTART;
            libc::sigemptyset(&mut sa.sa_mask);
            libc::sigaction(sig, &sa, std::ptr::null_mut());
        }
    }
    Ok(())
}

// ── OS 문자열 ────────────────────────────────────────────────────────────────

/// `OsStr` 의 바이트(POSIX 는 그대로, `OsStrExt::as_bytes`)
pub fn os_str_bytes(s: &std::ffi::OsStr) -> std::borrow::Cow<'_, [u8]> {
    std::borrow::Cow::Borrowed(s.as_bytes())
}

/// `OsString` 을 바이트로(`OsStringExt::into_vec`)
pub fn os_string_into_bytes(s: std::ffi::OsString) -> Vec<u8> {
    std::os::unix::ffi::OsStringExt::into_vec(s)
}

/// 바이트에서 `OsString` 으로(`OsStringExt::from_vec`)
pub fn os_string_from_bytes(b: Vec<u8>) -> std::ffi::OsString {
    std::os::unix::ffi::OsStringExt::from_vec(b)
}

/// 컴퓨터 이름(`gethostname`, `worker.rs` 에서 옮겼다)
pub fn hostname() -> Option<String> {
    let mut buf = [0u8; 256];
    // SAFETY: 버퍼 길이를 넘기지 않는다
    if unsafe { libc::gethostname(buf.as_mut_ptr().cast(), buf.len()) } != 0 {
        return None;
    }
    let end = buf.iter().position(|b| *b == 0).unwrap_or(buf.len());
    Some(String::from_utf8_lossy(&buf[..end]).to_string())
}

/// 이 머신의 시간대로 푼 지역 시각의 UNIX 초(`mktime`, `session.rs` 에서 옮겼다)
pub fn local_mktime(tm: &mut libc::tm) -> i64 {
    i64::from(unsafe { libc::mktime(tm) })
}

/// 유효 사용자 번호(`geteuid`)
pub fn euid() -> u32 {
    // SAFETY: geteuid 는 실패하지 않는다
    unsafe { libc::geteuid() }
}
