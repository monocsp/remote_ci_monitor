//! `rcmw supervise` — 되돌릴 수 없는 명령의 감독자(M5u PR2 · RW6, 정본은 Python 감독자
//! `src/remote_ci_monitor/job_supervisor.py` 의 동작이다 — M5t-b §4.13 · 결정 331 · 339-c).
//!
//! ```text
//! rcmw supervise --parent <러너 pid> --grace <grace_J> -- <argv…>
//! ```
//!
//! 감독자는 새 세션 · 새 그룹의 리더로 뜨고(러너의 `setsid`), 명령은 같은 그룹의 자식이다. 하는
//! 일은 Python 감독자와 같은 셋이다.
//!
//! 1. 시작 확인: 자기 그룹의 우두머리가 아니거나(`not_group_leader` — 그룹 신호가 부른 쪽에 닿는다),
//!    부모가 `--parent` 가 아니거나 이미 SIGTERM 을 받았으면 명령을 띄우지 않고 표지 줄과 종료
//!    125 로 끝난다. 명령을 띄우지 못한 실패(argv 오류 · 실행 파일 없음 · 권한)도 같다.
//! 2. 부모 감시: 0.25초마다 `getppid()` 를 보고 바뀌면(워커가 죽었다) 그룹에 SIGTERM, 첫 SIGTERM
//!    + grace 에 SIGKILL.
//! 3. 명령 끝 뒤 쓸기: SIGTERM 을 받았거나 부모가 바뀌었으면 남은 그룹 멤버를 첫 SIGTERM + grace
//!    까지 기다렸다가 그룹에 SIGKILL 한다.
//!
//! 끝날 때는 명령과 같은 상태로 끝난다. 신호로 죽었으면 같은 신호로 죽는다. 이 감독자는 잡 env 를
//! 명령에 그대로 넘기고 자기 동작에는 env 를 하나도 읽지 않는다(RW6 (f)). 시험 훅은
//! `#[cfg(test)]` 안에만 있어 명령 줄로도 릴리스 바이너리로도 닿지 않는다(결정 373).

use std::ffi::{OsStr, OsString};
use std::io::Read;
use std::process::{Command, Stdio};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::mpsc;
use std::thread;
use std::time::{Duration, Instant};

/// 명령을 띄우지 못했다 — POSIX `env` · `nohup` 이 도구 자신의 실패에 쓰는 값(결정 339-c (3))
pub const NOT_STARTED_EXIT: i32 = 125;
/// 부모 감시 · 쓸기의 박자(초, m5tb F78)
pub const POLL_SECONDS: f64 = 0.25;
/// 표준 출력 첫 바이트부터 나오는 미시작 표지. 러너가 종료 125 와 함께 읽는다
pub const NOT_STARTED_MARKER: &str = "[rcm] supervisor: not started: ";
/// 그룹 멤버를 세는 `ps` 의 상한(초) — Python 의 `communicate(timeout=5)`
const PS_TIMEOUT_SECONDS: u64 = 5;

/// 첫 SIGTERM 의 단조 시각(나노초). 0 은 「아직 없음」이다. 신호 처리기가 쓰므로 원자값이다
static TERM_AT: AtomicU64 = AtomicU64::new(0);

/// 감독자의 단조 시계 — Python 감독자의 `time.monotonic()` 과 같은 것. macOS 는 `mach_absolute_time()`
/// 과 같은 CLOCK_UPTIME_RAW(잠든 동안 멈춘다), 그 밖은 CLOCK_MONOTONIC 이다(P3 1라운드 LOW)
#[cfg(target_os = "macos")]
const CLOCK: libc::clockid_t = libc::CLOCK_UPTIME_RAW; // mutcheck: rs-supervisor-clock-not-pythons
#[cfg(not(target_os = "macos"))]
const CLOCK: libc::clockid_t = libc::CLOCK_MONOTONIC;

fn monotonic_ns() -> u64 {
    let mut ts = libc::timespec { tv_sec: 0, tv_nsec: 0 };
    // clock_gettime 은 신호 처리기 안에서 불러도 된다(async-signal-safe)
    unsafe { libc::clock_gettime(CLOCK, &mut ts) };
    (ts.tv_sec as u64)
        .saturating_mul(1_000_000_000)
        .saturating_add(ts.tv_nsec as u64)
        .max(1)
}

fn now() -> f64 {
    monotonic_ns() as f64 / 1e9
}

/// 첫 SIGTERM 만 적는다(뒤의 것은 무시)
fn mark_term() {
    let _ = TERM_AT.compare_exchange(0, monotonic_ns(), Ordering::SeqCst, Ordering::SeqCst);
}

fn term_at() -> Option<f64> {
    match TERM_AT.load(Ordering::SeqCst) {
        0 => None,
        ns => Some(ns as f64 / 1e9),
    }
}

extern "C" fn on_term(_sig: libc::c_int) {
    mark_term();
}

/// SIGTERM 처리기. exec 하면 기본으로 돌아가므로 명령에 상속되지 않는다(무시는 상속된다)
fn install_term_handler() -> bool {
    unsafe {
        let mut sa: libc::sigaction = std::mem::zeroed();
        sa.sa_sigaction = on_term as extern "C" fn(libc::c_int) as libc::sighandler_t;
        sa.sa_flags = libc::SA_RESTART;
        libc::sigemptyset(&mut sa.sa_mask);
        libc::sigaction(libc::SIGTERM, &sa, std::ptr::null_mut()) == 0
    }
}

/// SIGCHLD 를 기본 처분으로 되돌린다(엣지 감사 G2). 띄운 쪽이 SIG_IGN 으로 물려주면(exec 뒤에도
/// 남는다) Linux 커널이 끝난 자식을 바로 거두고 `waitpid` 가 ECHILD 를 낸다 — 실패한 명령이 성공으로
/// 읽힌다. 명령도 이 처분을 물려받으므로 기본으로 받게 한다
fn reset_sigchld() -> bool {
    unsafe { libc::signal(libc::SIGCHLD, libc::SIG_DFL) != libc::SIG_ERR }
}

/// 시험 훅(Python 감독자 `main(before_check=…, before_popen=…)` 의 짝). 릴리스에는 칸이 없다
#[derive(Default)]
pub(crate) struct Hooks {
    #[cfg(test)]
    pub(crate) before_check: Option<fn()>,
    #[cfg(test)]
    pub(crate) before_popen: Option<fn()>,
}

impl Hooks {
    fn before_check(&self) {
        #[cfg(test)]
        if let Some(f) = self.before_check {
            f();
        }
        let _ = self;
    }

    fn before_popen(&self) {
        #[cfg(test)]
        if let Some(f) = self.before_popen {
            f();
        }
        let _ = self;
    }
}

fn not_started(reason: &str) -> i32 {
    let line = format!("{NOT_STARTED_MARKER}{reason}\n");
    // 버퍼 없이 fd 1 에 한 번 — 표준 출력이 닫혀 있어도 감독자는 죽지 않는다
    unsafe { libc::write(1, line.as_ptr().cast(), line.len()) };
    NOT_STARTED_EXIT // mutcheck: rs-supervisor-failure-exit-one
}

/// 읽은 argv. `parent` 는 Python `int()` 처럼 범위가 없으므로 넓게 든다(어떤 pid 와도 다르면 그만)
#[derive(Debug, PartialEq)]
pub(crate) struct Args {
    pub(crate) parent: i128,
    pub(crate) grace: f64,
    pub(crate) cmd: Vec<OsString>,
}

/// Python `_parse` 와 같다: 첫 `--` 앞은 `--parent` · `--grace` 의 짝(같은 키가 또 오면 뒤의 것),
/// 뒤는 비지 않은 명령. 어긋나면 Err — 호출자가 `launch_failed` 로 끝낸다
pub(crate) fn parse(argv: &[OsString]) -> Result<Args, &'static str> {
    let cut = argv.iter().position(|a| a == "--").ok_or("missing --")?;
    let (head, cmd) = (&argv[..cut], &argv[cut + 1..]);
    if head.len() % 2 != 0 {
        return Err("bad arguments");
    }
    let (mut parent, mut grace) = (None, None);
    for pair in head.chunks(2) {
        match pair[0].to_str() {
            Some("--parent") => parent = Some(&pair[1]),
            Some("--grace") => grace = Some(&pair[1]),
            _ => return Err("bad arguments"),
        }
    }
    let (Some(parent), Some(grace)) = (parent, grace) else {
        return Err("bad arguments");
    };
    if cmd.is_empty() {
        return Err("bad arguments");
    }
    Ok(Args {
        parent: py_int(parent).ok_or("bad --parent")?,
        grace: py_float(grace).ok_or("bad --grace")?,
        cmd: cmd.to_vec(),
    })
}

/// 밑줄이 숫자 사이에만 있는 ASCII 숫자열인가(Python 의 `1_000`)
fn underscored_digits(s: &str) -> bool {
    !s.is_empty()
        && s
            .split('_')
            .all(|part| !part.is_empty() && part.bytes().all(|b| b.is_ascii_digit()))
}

/// Python `int(str)` 의 ASCII 판: 앞뒤 공백, 부호 하나, 숫자 사이의 밑줄
fn py_int(s: &OsStr) -> Option<i128> {
    let s = s.to_str()?.trim();
    let (negative, digits) = match s.as_bytes().first() {
        Some(b'-') => (true, &s[1..]),
        Some(b'+') => (false, &s[1..]),
        _ => (false, s),
    };
    if !underscored_digits(digits) {
        return None;
    }
    let value = digits
        .bytes()
        .filter(|b| *b != b'_')
        .fold(0i128, |v, b| v.saturating_mul(10).saturating_add(i128::from(b - b'0')));
    Some(if negative { -value } else { value })
}

/// Python `float(str)` 의 ASCII 판: 앞뒤 공백, `inf` · `nan`, 숫자 사이의 밑줄
fn py_float(s: &OsStr) -> Option<f64> {
    let s = s.to_str()?.trim();
    if s.contains('_') {
        let bytes = s.as_bytes();
        let between_digits = bytes.iter().enumerate().all(|(i, b)| {
            *b != b'_'
                || (i > 0
                    && i + 1 < bytes.len()
                    && bytes[i - 1].is_ascii_digit()
                    && bytes[i + 1].is_ascii_digit())
        });
        if !between_digits {
            return None;
        }
        return s.replace('_', "").parse().ok();
    }
    s.parse().ok()
}

/// 러너 `_launch_error` 와 같은 분류 — 감독자가 있어도 요약 코드가 같다
fn launch_code(e: &std::io::Error) -> &'static str {
    match e.raw_os_error() {
        Some(libc::ENOENT) => "launch_executable_missing",
        Some(libc::EACCES) | Some(libc::EPERM) => "launch_permission_denied",
        _ => "launch_failed",
    }
}

fn killpg(pgid: libc::pid_t, sig: libc::c_int) {
    // ESRCH · EPERM 은 조용히 넘긴다(Python `_killpg`)
    unsafe { libc::killpg(pgid, sig) };
}

/// 자기 그룹의 우두머리인가(러너가 새 세션으로 띄웠나)
fn leads_own_group() -> bool {
    unsafe { libc::getpgrp() == libc::getpid() }
}

fn parent_pid() -> i128 {
    i128::from(unsafe { libc::getppid() })
}

/// Python `Popen(close_fds=True)` 처럼 명령이 0 · 1 · 2 만 물려받게 한다 — 3번 이상에
/// close-on-exec 를 단다(m5u F17)
fn close_fds_on_exec() {
    let dir = if cfg!(target_os = "linux") { "/proc/self/fd" } else { "/dev/fd" };
    let listed: Option<Vec<libc::c_int>> = std::fs::read_dir(dir).ok().map(|entries| {
        entries
            .filter_map(|e| e.ok()?.file_name().to_str()?.parse().ok())
            .collect()
    });
    for fd in cloexec_targets(listed, open_max()) {
        unsafe {
            let flags = libc::fcntl(fd, libc::F_GETFD);
            if flags >= 0 {
                libc::fcntl(fd, libc::F_SETFD, flags | libc::FD_CLOEXEC);
            }
        }
    }
}

/// close-on-exec 를 달 fd 들: 읽은 fd 목록 가운데 3번 이상. 목록을 못 읽었으면 닫을 범위를 모르므로
/// 3 부터 상한 앞까지 모두다(fail-closed, P3 1라운드 LOW)
pub(crate) fn cloexec_targets(listed: Option<Vec<libc::c_int>>, open_max: libc::c_int) -> Vec<libc::c_int> {
    match listed {
        Some(fds) => fds.into_iter().filter(|fd| *fd > 2).collect(),
        None => (3..open_max).collect(), // mutcheck: rs-supervisor-unread-fd-list-closes-nothing
    }
}

/// 목록을 못 읽었을 때 훑는 fd 수의 끝. 상한을 모르거나(`sysconf` 가 -1) 이보다 크면 이 값이다 —
/// 끝없는(`RLIM_INFINITY`) 상한에 끝없이 돌지 않게
const OPEN_MAX_FALLBACK: libc::c_int = 1 << 20;

/// 열 수 있는 fd 수의 상한(`sysconf(_SC_OPEN_MAX)`)
fn open_max() -> libc::c_int {
    let n = unsafe { libc::sysconf(libc::_SC_OPEN_MAX) };
    if n <= 0 || n > libc::c_long::from(OPEN_MAX_FALLBACK) {
        OPEN_MAX_FALLBACK
    } else {
        n as libc::c_int
    }
}

/// 자식이 끝나면 곧바로 깨는 막는 `waitpid` 를 스레드에서 돈다(폴링 sleep 이면 잡 끝이 늦는다,
/// m5tb F78). 스레드를 못 띄우면 짧은 폴링으로 대신한다
struct Reaper {
    pid: libc::pid_t,
    rx: Option<mpsc::Receiver<libc::c_int>>,
}

/// 상태를 모를 때 넘기는 「종료 1」의 대기 상태(`WIFEXITED`, `WEXITSTATUS` 1)
const UNKNOWN_STATUS: libc::c_int = 1 << 8;

/// 거둔 상태 대신 오류를 받았을 때 넘길 상태(`errno` 가 없으면 거두는 스레드가 상태 없이 끝났다).
/// ECHILD(누가 먼저 거뒀다)는 Python 감독자처럼 0 이다. 그 밖은 종료 1 — 모르는 상태를 성공으로
/// 넘기지 않는다(P3 1라운드 LOW)
fn lost_status(errno: Option<i32>) -> libc::c_int {
    match errno {
        Some(libc::ECHILD) => 0,
        _ => UNKNOWN_STATUS, // mutcheck: rs-supervisor-lost-status-is-success
    }
}

fn wait_blocking(pid: libc::pid_t) -> libc::c_int {
    let mut status: libc::c_int = 0;
    loop {
        let r = unsafe { libc::waitpid(pid, &mut status, 0) };
        if r == pid {
            return status;
        }
        let errno = std::io::Error::last_os_error().raw_os_error();
        if r < 0 && errno == Some(libc::EINTR) {
            continue;
        }
        return lost_status(errno);
    }
}

impl Reaper {
    fn start(pid: libc::pid_t) -> Reaper {
        let (tx, rx) = mpsc::channel();
        let started = thread::Builder::new()
            .name("rcm-supervisor-reap".into())
            .spawn(move || {
                let _ = tx.send(wait_blocking(pid));
            })
            .is_ok();
        Reaper { pid, rx: started.then_some(rx) }
    }

    /// `timeout` 안에 끝나면 그 상태
    fn wait(&self, timeout: Duration) -> Option<libc::c_int> {
        match &self.rx {
            Some(rx) => match rx.recv_timeout(timeout) {
                Ok(status) => Some(status),
                Err(mpsc::RecvTimeoutError::Timeout) => None,
                Err(mpsc::RecvTimeoutError::Disconnected) => Some(lost_status(None)),
            },
            None => {
                let until = Instant::now() + timeout;
                loop {
                    let mut status: libc::c_int = 0;
                    let r = unsafe { libc::waitpid(self.pid, &mut status, libc::WNOHANG) };
                    if r == self.pid {
                        return Some(status);
                    }
                    if r < 0 {
                        return Some(lost_status(std::io::Error::last_os_error().raw_os_error()));
                    }
                    if Instant::now() >= until {
                        return None;
                    }
                    thread::sleep(Duration::from_millis(10));
                }
            }
        }
    }
}

/// `ps -A -o pid= -o pgid=` 의 출력에서 자기와 그 `ps` 말고 그룹 `pgid` 의 멤버가 있나
pub(crate) fn members_in(out: &[u8], pgid: i64, me: i64, ps_pid: i64) -> bool {
    String::from_utf8_lossy(out).lines().any(|line| {
        let parts: Vec<&str> = line.split_whitespace().collect();
        if parts.len() != 2 || !parts.iter().all(|p| p.bytes().all(|b| b.is_ascii_digit())) {
            return false;
        }
        match (parts[0].parse::<i64>(), parts[1].parse::<i64>()) {
            (Ok(pid), Ok(group)) => group == pgid && pid != me && pid != ps_pid,
            _ => false,
        }
    })
}

/// 자기 그룹에 자기와 이 `ps` 말고 남은 멤버가 있나(m5tb F84). `ps` 를 못 돌리면 「남았다」
fn members_left(pgid: libc::pid_t) -> bool {
    let spawned = Command::new("ps")
        .args(["-A", "-o", "pid=", "-o", "pgid="])
        .env("LC_ALL", "C")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn();
    let Ok(mut ps) = spawned else {
        return true; // mutcheck: rs-supervisor-ps-missing-means-empty
    };
    let ps_pid = i64::from(ps.id());
    let Some(mut stdout) = ps.stdout.take() else {
        let _ = ps.kill();
        let _ = ps.wait();
        return true;
    };
    let (tx, rx) = mpsc::channel();
    let reader = thread::Builder::new().spawn(move || {
        let mut buf = Vec::new();
        let _ = tx.send(stdout.read_to_end(&mut buf).map(|_| buf));
    });
    let read = match reader {
        Ok(_) => rx.recv_timeout(Duration::from_secs(PS_TIMEOUT_SECONDS)).ok(),
        Err(_) => None,
    };
    let Some(Ok(out)) = read else {
        let _ = ps.kill();
        let _ = ps.wait();
        return true; // mutcheck: rs-supervisor-ps-timeout-means-empty
    };
    match ps.wait() {
        Ok(status) if status.success() => {}
        _ => return true, // mutcheck: rs-supervisor-ps-failure-means-empty
    }
    let me = i64::from(unsafe { libc::getpid() });
    members_in(&out, i64::from(pgid), me, ps_pid)
}

/// 명령과 같은 종료 상태로 끝난다. 신호로 죽었으면 같은 신호로 끝나 러너가 같은 `-s` 를 본다.
///
/// 신호는 이 스레드에 보낸다(`raise`). 프로세스에 보내면(`kill(getpid())`) macOS 는 스레드가 여럿일 때
/// 다른 스레드에 늦게 배달해서, 그 사이에 `_exit(128 + sig)` 가 먼저 돌아 종료가 143 이 되었다(cargo
/// 시험 `rl51_a_…` 에서 잰 것). 이 스레드에서 막혀 있던 신호도 풀어 둔다
fn exit_like(status: libc::c_int) -> ! {
    unsafe {
        if libc::WIFSIGNALED(status) {
            let sig = libc::WTERMSIG(status);
            // SIGKILL · SIGSTOP 은 처리기를 바꿀 수 없다 — 실패는 그대로 넘긴다
            libc::signal(sig, libc::SIG_DFL);
            let mut set: libc::sigset_t = std::mem::zeroed();
            libc::sigemptyset(&mut set);
            libc::sigaddset(&mut set, sig);
            libc::pthread_sigmask(libc::SIG_UNBLOCK, &set, std::ptr::null_mut());
            libc::raise(sig);
            libc::_exit(128 + sig);
        }
        libc::_exit(if libc::WIFEXITED(status) { libc::WEXITSTATUS(status) } else { 1 })
    }
}

/// 워커가 죽었나 — 바뀌었으면 한 번만 그룹에 SIGTERM(아직 SIGTERM 이 없을 때)
fn watch_parent(parent: i128, pgid: libc::pid_t, changed: &mut bool) {
    if *changed || parent_pid() == parent { // mutcheck: rs-supervisor-ignores-parent-death
        return;
    }
    *changed = true;
    if term_at().is_none() {
        mark_term();
        killpg(pgid, libc::SIGTERM);
    }
}

/// `rcmw supervise <args>`. 명령을 띄우지 못하면 표지를 쓰고 125 를 돌려주고, 띄웠으면 돌아오지
/// 않는다(명령과 같은 상태로 프로세스를 끝낸다)
pub fn main(args: &[OsString]) -> i32 {
    run(args, &Hooks::default())
}

pub(crate) fn run(args: &[OsString], hooks: &Hooks) -> i32 {
    // 명령이 뜨기 전의 실패는 모두 표지 + 125 다(결정 339-c (3))
    let Ok(args) = parse(args) else {
        return not_started("launch_failed");
    };
    if !reset_sigchld() { // mutcheck: rs-supervisor-sigchld-inherited
        return not_started("launch_failed");
    }
    if !install_term_handler() {
        return not_started("launch_failed");
    }
    // 그룹 신호(`killpg(getpgrp())`)는 이 그룹에만 닿아야 한다. 우두머리가 아니면 부른 쪽(워커)의
    // 그룹이다 — 띄우지 않는다(엣지 감사 G3)
    if !leads_own_group() { // mutcheck: rs-supervisor-no-group-leader-check
        return not_started("not_group_leader");
    }
    hooks.before_check();
    if parent_pid() != args.parent { // mutcheck: rs-supervisor-no-parent-check
        return not_started("parent_gone");
    }
    if term_at().is_some() { // mutcheck: rs-supervisor-term-before-check-ignored
        return not_started("terminated");
    }
    hooks.before_popen();
    close_fds_on_exec();
    let child = match Command::new(&args.cmd[0]).args(&args.cmd[1..]).spawn() {
        Ok(child) => child,
        Err(e) => return not_started(launch_code(&e)),
    };
    let popen_done = now();
    let pgid = unsafe { libc::getpgrp() };
    // 시작 확인 뒤 · spawn 이 돌아오기 전에 온 SIGTERM 은 명령이 못 받았을 수 있다. 한 번 다시
    // 보낸다(결정 339-c (1))
    if term_at().is_some_and(|t| t < popen_done) { // mutcheck: rs-supervisor-popen-window-term-dropped
        killpg(pgid, libc::SIGTERM);
    }

    let reaper = Reaper::start(child.id() as libc::pid_t);
    let poll = Duration::from_secs_f64(POLL_SECONDS);
    let mut parent_changed = false;
    let status = loop {
        if let Some(status) = reaper.wait(poll) {
            break status;
        }
        watch_parent(args.parent, pgid, &mut parent_changed);
        if term_at().is_some_and(|t| now() >= t + args.grace) { // mutcheck: rs-supervisor-grace-not-waited
            killpg(pgid, libc::SIGKILL); // 감독자 자신도 함께 끝난다
        }
    };
    watch_parent(args.parent, pgid, &mut parent_changed);
    let Some(first) = term_at() else {
        exit_like(status);
    };
    // 받았거나 바뀌었다 — 남은 멤버를 첫 SIGTERM + grace 까지 보고, 그때도 남으면 그룹 SIGKILL
    while members_left(pgid) { // mutcheck: rs-supervisor-no-post-command-sweep
        if now() >= first + args.grace { // mutcheck: rs-supervisor-sweep-grace-not-waited
            killpg(pgid, libc::SIGKILL);
        }
        thread::sleep(poll);
    }
    exit_like(status)
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::os::fd::AsRawFd;
    use std::os::unix::process::{CommandExt, ExitStatusExt};
    use std::path::PathBuf;
    use std::sync::atomic::AtomicUsize;

    /// 훅 시험의 자식이 읽는 env. 이름이 `RCM_TEST_` 로 시작하므로 릴리스 바이너리의 바이트
    /// 검사(`tests/test_rust_build_m5u.py`)가 시험 코드가 빠졌는지도 함께 본다
    const CHILD_HOOK_ENV: &str = "RCM_TEST_SUPERVISE_HOOK";
    const CHILD_OUT_ENV: &str = "RCM_TEST_SUPERVISE_STDOUT";
    const CHILD_ARGS_ENV: &str = "RCM_TEST_SUPERVISE_ARGS";
    const ARG_SEP: char = '\u{1f}';

    /// Python 시험의 `os.kill(os.getpid(), SIGTERM)` 짝. 이 스레드에 보내야 처리기가 돌아온 뒤에
    /// 다음 줄이 돈다(프로세스에 보내면 libtest 의 다른 스레드가 늦게 받는다)
    fn term_self() {
        unsafe { libc::raise(libc::SIGTERM) };
    }

    /// 훅 시험의 자식 쪽. 감독자는 그룹에 신호를 보내고 프로세스를 끝내므로 시험 프로세스 안에서
    /// 돌 수 없다. 시험 바이너리를 새 세션으로 다시 띄워 이 시험 하나만 돌린다
    #[test]
    #[ignore = "runs only as the child of the hook tests"]
    fn child_entry() {
        let Ok(hook) = std::env::var(CHILD_HOOK_ENV) else {
            return;
        };
        let out = std::fs::File::create(std::env::var(CHILD_OUT_ENV).unwrap()).unwrap();
        unsafe { libc::dup2(out.as_raw_fd(), 1) };
        let args: Vec<OsString> = std::env::var(CHILD_ARGS_ENV)
            .unwrap()
            .split(ARG_SEP)
            .map(OsString::from)
            .collect();
        let hooks = match hook.as_str() {
            "before_check" => Hooks { before_check: Some(term_self), ..Hooks::default() },
            "before_popen" => Hooks { before_popen: Some(term_self), ..Hooks::default() },
            _ => Hooks::default(),
        };
        std::process::exit(run(&args, &hooks));
    }

    fn scratch(name: &str) -> PathBuf {
        static N: AtomicUsize = AtomicUsize::new(0);
        let dir = std::env::temp_dir().join(format!(
            "rcmw-{name}-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::SeqCst)
        ));
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    /// 감독자를 시험 바이너리의 자식으로(새 세션의 리더로) 돌린다 — (종료 상태, 표준 출력)
    fn supervise_in_child(dir: &PathBuf, hook: &str, args: &[String]) -> (std::process::ExitStatus, Vec<u8>) {
        let out = dir.join("stdout");
        let mut cmd = Command::new(std::env::current_exe().unwrap());
        cmd.args(["--exact", "supervise::tests::child_entry", "--ignored", "--test-threads=1"])
            .env(CHILD_HOOK_ENV, hook)
            .env(CHILD_OUT_ENV, &out)
            .env(CHILD_ARGS_ENV, args.join(&ARG_SEP.to_string()))
            .current_dir(dir)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null());
        // 러너처럼 새 세션 · 새 그룹 — 감독자의 killpg 가 시험 프로세스에 닿지 않게
        unsafe {
            cmd.pre_exec(|| {
                libc::setsid();
                Ok(())
            });
        }
        let status = cmd.status().unwrap();
        (status, std::fs::read(&out).unwrap_or_default())
    }

    fn me() -> String {
        std::process::id().to_string()
    }

    fn argv(parent: &str, grace: &str, cmd: &[&str]) -> Vec<String> {
        let mut v = vec!["--parent".into(), parent.into(), "--grace".into(), grace.into(), "--".into()];
        v.extend(cmd.iter().map(|s| s.to_string()));
        v
    }

    // ── 훅 둘(`test_job_supervisor_m5tb.py:204` · `:212`) ──────────────────────

    #[test]
    fn rl52_a_sigterm_before_the_check_starts_nothing() {
        let dir = scratch("before-check");
        let flag = dir.join("ran");
        let args = argv(&me(), "5", &["touch", flag.to_str().unwrap()]);
        let (status, out) = supervise_in_child(&dir, "before_check", &args);
        assert_eq!(status.code(), Some(125));
        assert_eq!(out, format!("{NOT_STARTED_MARKER}terminated\n").into_bytes());
        assert!(!flag.exists());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn rl52_a_wrong_parent_starts_nothing_and_exits_125() {
        let dir = scratch("wrong-parent");
        let flag = dir.join("ran");
        let args = argv("1", "1", &["touch", flag.to_str().unwrap()]);
        let (status, out) = supervise_in_child(&dir, "none", &args);
        assert_eq!(status.code(), Some(125));
        assert_eq!(out, format!("{NOT_STARTED_MARKER}parent_gone\n").into_bytes());
        assert!(!flag.exists());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn rl51_a_sigterm_in_the_popen_window_reaches_the_command() {
        // 시작 확인 뒤 · spawn 전에 온 SIGTERM — 감독자가 spawn 뒤 그룹에 한 번 보낸다. 시계는
        // 재지 않는다: 명령이 끝까지 돌았다면 `done` 이 있고 종료가 0 이다
        let dir = scratch("popen-window");
        let done = dir.join("done");
        let script = format!("sleep 2; touch {}", done.to_str().unwrap());
        let args = argv(&me(), "5", &["sh", "-c", &script]);
        let (status, _) = supervise_in_child(&dir, "before_popen", &args);
        assert!(!done.exists(), "the command ran to its end");
        assert_eq!(status.signal(), Some(libc::SIGTERM), "{status:?}");
        let _ = std::fs::remove_dir_all(&dir);
    }

    // ── 거둔 상태를 모를 때(P3 1라운드 LOW) ──────────────────────────────────────

    fn exited_with(status: libc::c_int) -> Option<i32> {
        libc::WIFEXITED(status).then(|| libc::WEXITSTATUS(status))
    }

    #[test]
    fn rw6_d_wait_error_other_than_echild_is_not_a_success() {
        // ECHILD(누가 먼저 거뒀다)는 Python 감독자처럼 0. 그 밖의 오류는 종료 1 — 모르는 상태를
        // 성공으로 넘기지 않는다
        assert_eq!(lost_status(Some(libc::ECHILD)), 0);
        for errno in [Some(libc::EINVAL), Some(libc::EFAULT), None] {
            assert_eq!(exited_with(lost_status(errno)), Some(1), "{errno:?}");
        }
    }

    #[test]
    fn rw6_d_wait_a_reaper_gone_without_a_status_is_not_a_success() {
        let (tx, rx) = mpsc::channel::<libc::c_int>();
        drop(tx);
        let status = Reaper { pid: 0, rx: Some(rx) }.wait(Duration::from_millis(10));
        assert_eq!(status.and_then(exited_with), Some(1));
    }

    // ── 명령이 물려받는 fd(P3 1라운드 LOW) ───────────────────────────────────────

    #[test]
    fn rw6_f_fds_listed_above_2_get_close_on_exec() {
        assert_eq!(cloexec_targets(Some(vec![0, 1, 2, 3, 7, 40]), 64), vec![3, 7, 40]);
    }

    #[test]
    fn rw6_f_fds_an_unreadable_list_marks_every_fd_up_to_the_limit() {
        // fd 목록을 못 읽으면 닫을 범위를 모른다 — 상한까지 모두 단다(fail-closed)
        assert_eq!(cloexec_targets(None, 8), vec![3, 4, 5, 6, 7]);
    }

    // ── 시계(P3 1라운드 LOW) ───────────────────────────────────────────────────

    #[test]
    fn rw6_clock_is_the_one_python_time_monotonic_reads() {
        // Python 감독자의 `time.monotonic()` 은 macOS 에서 `mach_absolute_time()`(= CLOCK_UPTIME_RAW,
        // 잠든 동안 멈춘다), 그 밖에서는 CLOCK_MONOTONIC 이다. 두 감독자의 grace 가 같은 시계로 간다
        #[cfg(target_os = "macos")]
        assert_eq!(CLOCK, libc::CLOCK_UPTIME_RAW);
        #[cfg(not(target_os = "macos"))]
        assert_eq!(CLOCK, libc::CLOCK_MONOTONIC);
    }

    // ── 상수(`test_job_supervisor_m5tb.py:113`) ────────────────────────────────

    #[test]
    fn rl52_constants_match_the_python_supervisor() {
        let sup = include_str!("../../../src/remote_ci_monitor/job_supervisor.py");
        let runner = include_str!("../../../src/remote_ci_monitor/runner.py");
        assert!(sup.contains(&format!("\nSUPERVISOR_NOT_STARTED_EXIT = {NOT_STARTED_EXIT}\n")));
        assert!(sup.contains(&format!("\nSUPERVISOR_POLL_SECONDS = {POLL_SECONDS}\n")));
        assert!(sup.contains(&format!("\nNOT_STARTED_MARKER = \"{NOT_STARTED_MARKER}\"\n")));
        assert!(runner.contains(&format!("\nSUPERVISOR_NOT_STARTED_EXIT = {NOT_STARTED_EXIT}\n")));
        assert!(runner.contains(&format!("\nSUPERVISOR_MARKER = b\"{NOT_STARTED_MARKER}\"\n")));
    }

    // ── argv 읽기(`test_job_supervisor_m5tb.py:174` 과 Python `_parse`) ─────────

    fn os(v: &[&str]) -> Vec<OsString> {
        v.iter().map(OsString::from).collect()
    }

    #[test]
    fn rl52_parse_reads_the_runners_argv() {
        let got = parse(&os(&["--parent", "41", "--grace", "30", "--", "make", "--", "x"])).unwrap();
        assert_eq!(got, Args { parent: 41, grace: 30.0, cmd: os(&["make", "--", "x"]) });
        let got = parse(&os(&["--grace", "1.5", "--parent", "7", "--", "true"])).unwrap();
        assert_eq!((got.parent, got.grace), (7, 1.5));
        // 같은 키가 또 오면 뒤의 것(Python 의 dict)
        let got = parse(&os(&["--parent", "1", "--grace", "1", "--parent", "9", "--", "x"]));
        assert_eq!(got.unwrap().parent, 9);
        let got = parse(&os(&["--grace", "1", "--parent", "1", "--grace", "2", "--", "x"]));
        assert_eq!(got.unwrap().grace, 2.0);
    }

    #[test]
    fn rl52_parse_refuses_what_python_refuses() {
        for bad in [
            &["--parent", "x", "--", "true"][..],
            &["--parent", "1", "--grace", "1"],
            &["--parent", "1", "--grace", "1", "--"],
            &["--parent", "1", "--", "true"],
            &["--parent", "1", "--grace", "1", "--poll", "1", "--", "true"],
            &["--parent", "1", "--grace", "--", "true"],
            &["--parent", "1__0", "--grace", "1", "--", "true"],
            &["--parent", "1", "--grace", "_1", "--", "true"],
            &[],
        ] {
            assert!(parse(&os(bad)).is_err(), "{bad:?}");
        }
    }

    #[test]
    fn rl52_parse_numbers_like_python() {
        let n = |s: &str| py_int(OsStr::new(s));
        assert_eq!((n(" 12 "), n("+7"), n("-3"), n("1_000"), n("007")), (Some(12), Some(7), Some(-3), Some(1000), Some(7)));
        assert_eq!((n(""), n("1.0"), n("_1"), n("1_"), n("0x10")), (None, None, None, None, None));
        assert!(n("99999999999999999999999").unwrap() > i128::from(i32::MAX));
        let f = |s: &str| py_float(OsStr::new(s));
        assert_eq!((f("1"), f(" 2.5 "), f("1_0.5"), f(".5"), f("5."), f("1e1")), (Some(1.0), Some(2.5), Some(10.5), Some(0.5), Some(5.0), Some(10.0)));
        assert_eq!(f("inf"), Some(f64::INFINITY));
        assert!(f("nan").unwrap().is_nan());
        assert_eq!((f(""), f("1__0"), f("_1"), f("x")), (None, None, None, None));
    }

    #[test]
    fn rl52_parse_counts_group_members_like_python() {
        let ps = b"  1     1\n 50    40\n 60    40\n 70    40\nbad line here\n";
        assert!(members_in(ps, 40, 50, 60));
        assert!(!members_in(b" 50 40\n 60 40\n", 40, 50, 60));
        assert!(!members_in(b" 80 41\n", 40, 50, 60));
    }
}
