//! 도우미 프로세스를 띄우고 말을 주고받는다(M13 PR3, `docs/m13-workplan.md` §4.6 · 결정 681 · 690).
//!
//! 관리 일 가운데 Python 이 가진 것(망에서 서버 찾기)은 Rust 로 다시 짓지 않는다. `rcmw` 가 넘기기 문서의
//! `helper` 명령으로 Python 도우미를 **자식 프로세스**로 띄우고 한 줄 JSON 을 주고받는다.
//!
//! - 띄우기: `argv + [종류, "--", *tail]`. 제 프로세스 그룹이고 stdin · stdout 은 파이프, stderr 는 워커 로그
//!   (이 프로세스의 stderr 를 그대로 물려준다). 토큰도 비밀도 인자에 없다.
//! - stdin 은 도우미가 끝날 때까지 연다 — 닫힌 stdin 은 도우미에게 「부모가 죽었다」다.
//! - 시한을 넘기면 그 그룹에 SIGTERM, 5초 뒤 SIGKILL. 이 프로세스가 멈출 때도 도는 도우미를 같은 순서로
//!   거둔다([`stop_all`]).
//! - stdout 은 전체 64 KiB, 줄 하나도 64 KiB 까지다. 넘거나 JSON 이 아니면 읽기를 멈추고 도우미를 거두고
//!   로그 한 줄을 남긴다.
//! - 파이프를 만들고 띄우는 동안 [`crate::runner::SPAWN_LOCK`] 을 쥔다 — 같은 순간에 뜨는 잡의 fd 에 도우미의
//!   파이프가 새지 않게 한다.

use std::io::{BufRead, BufReader, Read, Write};
#[cfg(unix)]
use std::os::fd::AsRawFd;
#[cfg(unix)]
use std::os::unix::process::CommandExt;
use std::process::{Command, Stdio};
use std::sync::Mutex;
#[cfg(all(test, unix))]
use std::sync::atomic::{AtomicBool, Ordering};
use std::time::{Duration, Instant};

use crate::handoff::Helper;
use crate::outbox::json::{self, Value};

/// 한 줄의 상한 · stdout 전체의 상한(바이트)
pub const LINE_MAX: usize = 64 * 1024;
/// 시한을 넘기거나 멈출 때 SIGTERM 에서 SIGKILL 까지
pub const KILL_AFTER: Duration = Duration::from_secs(5);
/// `discover` 의 시한(§4.6 의 표)
pub const DISCOVER_DEADLINE: Duration = Duration::from_secs(15);
/// `ssh` 의 시한(§4.6 의 표) · 그 뒤 다시 띄우는 간격(§4.9)
pub const SSH_DEADLINE: Duration = Duration::from_secs(90);
pub const SSH_EVERY: Duration = Duration::from_secs(3600);
/// 시한이 없는 도우미(`cleanup` · `handover`) — 옛 데이터가 수십 GB 일 수 있다
pub const NO_DEADLINE: Duration = Duration::from_secs(10 * 365 * 24 * 3600);

/// 도는 도우미의 프로세스 그룹들 — 멈출 때 거둔다
static RUNNING: Mutex<Vec<i32>> = Mutex::new(Vec::new());

fn lock<T>(m: &Mutex<T>) -> std::sync::MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|e| e.into_inner())
}

/// 도우미 한 번의 결과
#[derive(Debug, Default)]
pub struct Outcome {
    /// 읽은 줄(JSON 객체)들
    pub lines: Vec<Value>,
    /// 시한 · 멈춤 · 상한으로 우리가 거뒀나
    pub killed: bool,
    /// 거둔 까닭이 시한이 아니라 부르는 쪽의 멈춤이었나
    pub stopped: bool,
    /// 띄우지 못했거나 읽다가 멈춘 이유(로그에 한 줄)
    pub error: Option<String>,
}

#[cfg(test)]
thread_local! {
    /// 이 스레드에서 마지막으로 `run` 에 준 시한 — 부르는 자리가 시한을 어떻게 주는지 시험이 본다
    pub static LAST_DEADLINE: std::cell::Cell<Option<Duration>> = const { std::cell::Cell::new(None) };
}

/// 도는 동안 도우미와 주고받는 쪽(`handover` 만 쓴다) — 줄이 올 때마다 `line` 을, 20ms 마다 `outgoing` 을
/// 부른다. `outgoing` 이 준 줄은 도우미의 stdin 에 쓴다
pub trait Live {
    fn line(&mut self, _v: &Value) {}
    fn outgoing(&mut self) -> Option<Value> {
        None
    }
}

struct Quiet;
impl Live for Quiet {}

/// `kind` 도우미를 띄워 끝날 때까지 줄을 모은다. `start` 는 stdin 의 첫 줄이다. `stop` 이 참이 되면 거둔다.
/// 이 함수는 부르는 스레드를 막는다 — heartbeat · 레인에서 부르지 말고 따로 둔 스레드에서 부른다
pub fn run(helper: &Helper, kind: &str, start: &Value, deadline: Duration, stop: &dyn Fn() -> bool) -> Outcome {
    run_live(helper, kind, start, deadline, stop, &mut Quiet)
}

/// `run` 과 같고 도는 동안 줄을 주고받는다(§4.6 의 `handover`). stdin 은 여전히 도우미가 끝날 때까지 연다.
/// Windows: 도우미는 새 Job Object 안에서 돈다(그 손자까지 한 트리). 시작 줄 뒤의 쓰기는 따로 둔 스레드가
/// 한다 — Windows 의 파이프는 기다리지 않는 쓰기가 없어, 도우미가 읽지 않아도 거두는 길이 막히지 않게 한다
#[cfg(windows)]
pub fn run_live(helper: &Helper, kind: &str, start: &Value, deadline: Duration, stop: &dyn Fn() -> bool, live: &mut dyn Live) -> Outcome {
    use std::sync::Arc;
    use std::sync::atomic::{AtomicBool, Ordering};
    #[cfg(test)]
    LAST_DEADLINE.with(|c| c.set(Some(deadline)));
    let mut out = Outcome::default();
    let Some(program) = helper.argv.first() else {
        out.error = Some(String::from("the helper command is empty"));
        return out;
    };
    let mut cmd = Command::new(program);
    cmd.args(&helper.argv[1..]).arg(kind).arg("--").args(&helper.tail);
    cmd.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::inherit());
    let spawned = {
        let _spawning = crate::runner::SPAWN_LOCK.lock().unwrap_or_else(|e| e.into_inner());
        crate::os::spawn_tracked(&mut cmd)
    };
    let mut child = match spawned {
        Ok(c) => c,
        Err(e) => {
            out.error = Some(format!("cannot start: {}", crate::outbox::strerror(&e).unwrap_or_else(|| e.to_string())));
            return out;
        }
    };
    let pid = child.id();
    lock(&RUNNING).push(pid as i32);
    let mut stdin = child.stdin.take();
    let stdout = child.stdout.take();
    // 시작 메시지 한 줄 — 도우미가 읽기 전에 죽었으면 쓰기가 실패한다(그냥 둔다)
    let mut line = json::dumps_sorted(start);
    line.push('\n');
    if let Some(w) = stdin.as_mut() {
        let _ = w.write_all(line.as_bytes()).and_then(|_| w.flush());
    }
    // 시작 줄 뒤의 쓰기: 쌓아 두는 곳과 그것을 비우는 스레드. 막힌 쓰기는 도우미가 끝나 파이프가 깨지면 풀린다
    let pending: Arc<Mutex<Vec<u8>>> = Arc::new(Mutex::new(Vec::new()));
    let closed = Arc::new(AtomicBool::new(false));
    let done = Arc::new(AtomicBool::new(false));
    if let Some(mut w) = stdin.take() {
        let (queue, gone, finished) = (pending.clone(), closed.clone(), done.clone());
        let writer = std::thread::Builder::new().name("rcm-helper-write".into()).spawn(move || {
            while !finished.load(Ordering::SeqCst) {
                let chunk: Vec<u8> = std::mem::take(&mut *lock(&queue));
                if !chunk.is_empty() && w.write_all(&chunk).and_then(|_| w.flush()).is_err() {
                    gone.store(true, Ordering::SeqCst); // 도우미가 stdin 을 닫았다 — 더 쓰지 않는다
                    return;
                }
                std::thread::sleep(Duration::from_millis(20));
            }
        });
        if writer.is_err() {
            closed.store(true, Ordering::SeqCst);
        }
    }
    let (tx, rx) = std::sync::mpsc::channel::<Result<Value, String>>();
    let reader = stdout.map(|so| {
        std::thread::Builder::new().name("rcm-helper-read".into()).spawn(move || read_lines(so, &tx)).ok()
    });
    let began = Instant::now();
    let mut term_at: Option<Instant> = None;
    loop {
        while let Ok(item) = rx.try_recv() {
            match item {
                Ok(v) => {
                    live.line(&v);
                    out.lines.push(v);
                }
                Err(why) => {
                    out.error.get_or_insert(why);
                    if term_at.is_none() {
                        term_at = Some(Instant::now());
                        win_signal(pid, false);
                        out.killed = true;
                    }
                }
            }
        }
        match child.try_wait() {
            Ok(Some(_)) => break,
            Ok(None) => {}
            Err(_) => break,
        }
        while let Some(msg) = live.outgoing() {
            let mut text = json::dumps_sorted(&msg);
            text.push('\n');
            let mut queued = lock(&pending);
            if !closed.load(Ordering::SeqCst) && queued.len() + text.len() <= PENDING_MAX {
                queued.extend_from_slice(text.as_bytes());
            } // 넘치거나 닫혔으면 버린다 — 읽지 않는 도우미에게 더 쌓지 않는다
        }
        let over = began.elapsed() >= deadline;
        if term_at.is_none() && (over || stop()) {
            term_at = Some(Instant::now());
            out.killed = true;
            out.stopped = !over;
            win_signal(pid, false);
        }
        if term_at.is_some_and(|t| t.elapsed() >= KILL_AFTER) {
            win_signal(pid, true);
        }
        std::thread::sleep(Duration::from_millis(20));
    }
    // Job 에 남은 자손도 거둔다 — 도우미가 부른 프로세스가 남지 않게
    win_signal(pid, true);
    let _ = child.wait();
    done.store(true, Ordering::SeqCst);
    if let Some(Some(r)) = reader {
        let _ = r.join();
    }
    while let Ok(item) = rx.try_recv() {
        match item {
            Ok(v) => {
                live.line(&v);
                out.lines.push(v);
            }
            Err(why) => {
                out.error.get_or_insert(why);
            }
        }
    }
    crate::os::forget_tree(pid);
    lock(&RUNNING).retain(|p| *p != pid as i32);
    out
}

#[cfg(unix)]
pub fn run_live(helper: &Helper, kind: &str, start: &Value, deadline: Duration, stop: &dyn Fn() -> bool, live: &mut dyn Live) -> Outcome {
    #[cfg(test)]
    LAST_DEADLINE.with(|c| c.set(Some(deadline)));
    let mut out = Outcome::default();
    let Some(program) = helper.argv.first() else {
        out.error = Some(String::from("the helper command is empty"));
        return out;
    };
    let mut cmd = Command::new(program);
    cmd.args(&helper.argv[1..]).arg(kind).arg("--").args(&helper.tail);
    cmd.stdin(Stdio::piped()).stdout(Stdio::piped()).stderr(Stdio::inherit()).process_group(0);
    let spawned = {
        let _spawning = crate::runner::SPAWN_LOCK.lock().unwrap_or_else(|e| e.into_inner());
        cmd.spawn()
    };
    let mut child = match spawned {
        Ok(c) => c,
        Err(e) => {
            out.error = Some(format!("cannot start: {}", crate::outbox::strerror(&e).unwrap_or_else(|| e.to_string())));
            return out;
        }
    };
    let pgid = child.id() as i32;
    lock(&RUNNING).push(pgid);
    let mut stdin = child.stdin.take();
    let stdout = child.stdout.take();
    let mut pending: Vec<u8> = Vec::new();
    // 시작 메시지 한 줄 — 도우미가 읽기 전에 죽었으면 쓰기가 실패한다(그냥 둔다)
    let mut line = json::dumps_sorted(start);
    line.push('\n');
    if let Some(w) = stdin.as_mut() {
        let _ = w.write_all(line.as_bytes()).and_then(|_| w.flush());
    }
    // 시작 줄 뒤의 쓰기는 막히지 않는다 — 도우미가 읽지 않으면 파이프가 차고, 막힌 쓰기가 거두는 길을 닫는다
    if let Some(w) = stdin.as_ref() {
        set_nonblocking(w.as_raw_fd()); // mutcheck: rs-helper-stdin-blocks
    }
    let (tx, rx) = std::sync::mpsc::channel::<Result<Value, String>>();
    let reader = stdout.map(|so| {
        std::thread::Builder::new().name("rcm-helper-read".into()).spawn(move || read_lines(so, &tx)).ok()
    });
    let began = Instant::now();
    let mut term_at: Option<Instant> = None;
    loop {
        while let Ok(item) = rx.try_recv() {
            match item {
                Ok(v) => {
                    live.line(&v);
                    out.lines.push(v);
                }
                Err(why) => {
                    out.error.get_or_insert(why);
                    if term_at.is_none() {
                        term_at = Some(Instant::now());
                        signal_group(pgid, libc::SIGTERM);
                        out.killed = true;
                    }
                }
            }
        }
        match child.try_wait() {
            Ok(Some(_)) => break,
            Ok(None) => {}
            Err(_) => break,
        }
        while let Some(msg) = live.outgoing() {
            let mut text = json::dumps_sorted(&msg);
            text.push('\n');
            if pending.len() + text.len() <= PENDING_MAX {
                pending.extend_from_slice(text.as_bytes());
            } // 넘치면 버린다 — 읽지 않는 도우미에게 더 쌓지 않는다
        }
        if let Some(w) = stdin.as_ref() {
            if flush_pending(w.as_raw_fd(), &mut pending).is_err() {
                stdin = None; // 도우미가 stdin 을 닫았다 — 더 쓰지 않는다
                pending.clear();
            }
        }
        let over = began.elapsed() >= deadline; // mutcheck: rs-helper-no-deadline
        if term_at.is_none() && (over || stop()) {
            term_at = Some(Instant::now());
            out.killed = true;
            out.stopped = !over; // mutcheck: rs-helper-stop-reads-as-timeout
            signal_group(pgid, libc::SIGTERM);
        }
        if term_at.is_some_and(|t| t.elapsed() >= KILL_AFTER) {
            signal_group(pgid, libc::SIGKILL); // mutcheck: rs-helper-never-killed
        }
        std::thread::sleep(Duration::from_millis(20));
    }
    // 그룹에 남은 자손도 거둔다 — 도우미가 부른 프로세스가 남지 않게
    signal_group(pgid, libc::SIGKILL);
    let _ = child.wait();
    drop(stdin);
    if let Some(Some(r)) = reader {
        let _ = r.join();
    }
    while let Ok(item) = rx.try_recv() {
        match item {
            Ok(v) => {
                live.line(&v);
                out.lines.push(v);
            }
            Err(why) => {
                out.error.get_or_insert(why);
            }
        }
    }
    lock(&RUNNING).retain(|p| *p != pgid);
    out
}

/// 파이프를 기다리지 않는 쓰기로 바꾼다
#[cfg(unix)]
fn set_nonblocking(fd: i32) {
    // SAFETY: 우리가 가진 파이프의 fd 에 플래그만 바꾼다
    unsafe {
        let flags = libc::fcntl(fd, libc::F_GETFL);
        if flags >= 0 {
            libc::fcntl(fd, libc::F_SETFL, flags | libc::O_NONBLOCK);
        }
    }
}

/// 쌓아 둔 바이트를 막히지 않고 쓴다. 파이프가 차면 남기고 돌아온다. 닫힌 파이프 등은 오류다
#[cfg(unix)]
fn flush_pending(fd: i32, pending: &mut Vec<u8>) -> Result<(), ()> {
    while !pending.is_empty() {
        // SAFETY: `pending` 의 길이만큼만 읽는다
        let n = unsafe { libc::write(fd, pending.as_ptr().cast(), pending.len()) };
        if n > 0 {
            pending.drain(..n as usize);
            continue;
        }
        let err = std::io::Error::last_os_error();
        match err.kind() {
            std::io::ErrorKind::WouldBlock | std::io::ErrorKind::Interrupted => return Ok(()),
            _ => return Err(()),
        }
    }
    Ok(())
}

/// stdout 을 줄 단위로 읽어 JSON 객체를 보낸다. 줄 · 전체 상한을 넘거나 JSON 이 아니면 이유 하나를 보내고 멈춘다
fn read_lines(stdout: impl Read, tx: &std::sync::mpsc::Sender<Result<Value, String>>) {
    let mut r = BufReader::new(stdout);
    let mut total = 0usize;
    loop {
        let mut buf = Vec::new();
        let n = match (&mut r).take(LINE_MAX as u64 + 1).read_until(b'\n', &mut buf) {
            Ok(n) => n,
            Err(_) => return,
        };
        if n == 0 {
            return;
        }
        total += n;
        if n > LINE_MAX || total > LINE_MAX { // mutcheck: rs-helper-output-unbounded
            let _ = tx.send(Err(String::from("answered more than 64 KiB — ignoring it")));
            return;
        }
        let text = String::from_utf8_lossy(&buf);
        let text = text.trim_end_matches(['\n', '\r']);
        if text.is_empty() {
            continue;
        }
        match json::parse(text).filter(Value::is_object) { // mutcheck: rs-helper-junk-trusted
            Some(v) => {
                if tx.send(Ok(v)).is_err() {
                    return;
                }
            }
            None => {
                let _ = tx.send(Err(String::from("answered something that is not a JSON object — ignoring it")));
                return;
            }
        }
    }
}

#[cfg(unix)]
fn signal_group(pgid: i32, sig: libc::c_int) {
    unsafe {
        libc::killpg(pgid, sig);
    }
}

/// 시험 전용 — 도우미를 오래 띄우는 시험은 읽기 잠금을 쥔다. `stop_all`(치우기 길)은 쓰기 잠금을 기다려
/// 병렬로 도는 다른 시험의 도우미를 거두지 않는다
#[cfg(test)]
pub static TEST_GATE: std::sync::RwLock<()> = std::sync::RwLock::new(());

#[cfg(test)]
thread_local! {
    /// 이 스레드가 쥔 `TEST_GATE` 읽기 잠금과 그것을 나눠 쥔 수 — 같은 스레드가 두 번 읽기 잠금을 걸면
    /// 그 사이에 쓰기를 기다리는 `stop_all` 과 서로 막힐 수 있어 한 번만 건다
    static GATE_HELD: std::cell::RefCell<(u32, Option<std::sync::RwLockReadGuard<'static, ()>>)> = const { std::cell::RefCell::new((0, None)) };
}

/// 시험 전용 — `TEST_GATE` 를 같은 스레드에서 겹쳐 쥘 수 있는 읽기 잠금. 마지막 것이 놓일 때 풀린다
#[cfg(test)]
pub struct GateHold(());

#[cfg(test)]
pub fn hold_gate() -> GateHold {
    GATE_HELD.with(|h| {
        let mut h = h.borrow_mut();
        if h.0 == 0 {
            h.1 = Some(TEST_GATE.read().unwrap_or_else(|e| e.into_inner()));
        }
        h.0 += 1;
    });
    GateHold(())
}

#[cfg(test)]
impl Drop for GateHold {
    fn drop(&mut self) {
        GATE_HELD.with(|h| {
            let mut h = h.borrow_mut();
            h.0 -= 1;
            if h.0 == 0 {
                h.1 = None;
            }
        });
    }
}

/// 멈출 때 — 도는 도우미를 모두 SIGTERM, 5초 뒤 SIGKILL 하고 없어질 때까지 기다린다. 뜨는 중인 도우미는
/// `run` 의 `stop` 이 거둔다(부르는 쪽이 멈춤을 먼저 켠다)
pub fn stop_all() {
    #[cfg(test)]
    let _gate = TEST_GATE.write().unwrap_or_else(|e| e.into_inner());
    let groups: Vec<i32> = lock(&RUNNING).clone();
    stop_groups(&groups);
}

/// `groups`(Windows 는 도우미 트리의 리더 pid)의 도우미를 공손한 멈춤(Ctrl-Break, 못 보내면 바로 끝냄)으로
/// 청하고, 5초 뒤에도 남았으면 Job 째 끝낸다. 명부에서 빠질 때까지 기다린다(`stop_all` 의 몸)
#[cfg(windows)]
pub fn stop_groups(groups: &[i32]) {
    for g in groups {
        win_signal(*g as u32, false);
    }
    let began = Instant::now();
    while lock(&RUNNING).iter().any(|g| groups.contains(g)) {
        if began.elapsed() >= KILL_AFTER + Duration::from_secs(1) {
            for g in groups {
                win_signal(*g as u32, true);
            }
            break;
        }
        std::thread::sleep(Duration::from_millis(20));
    }
}

/// Windows 의 그룹 신호 — `kill` 이면 Job 의 모든 프로세스를 끝내고, 아니면 Ctrl-Break 를 청한다(못 보내면
/// 바로 끝낸다)
#[cfg(windows)]
fn win_signal(pid: u32, kill: bool) {
    if !kill && crate::os::ask_tree_to_stop(pid) {
        return;
    }
    crate::os::terminate_tree(pid);
}

/// `groups` 의 도우미를 SIGTERM, 5초 뒤 SIGKILL 하고 명부에서 빠질 때까지 기다린다(`stop_all` 의 몸)
#[cfg(unix)]
pub fn stop_groups(groups: &[i32]) {
    for g in groups {
        signal_group(*g, libc::SIGTERM); // mutcheck: rs-helper-left-at-stop
    }
    let began = Instant::now();
    while lock(&RUNNING).iter().any(|g| groups.contains(g)) {
        if began.elapsed() >= KILL_AFTER + Duration::from_secs(1) {
            for g in groups {
                signal_group(*g, libc::SIGKILL);
            }
            break;
        }
        std::thread::sleep(Duration::from_millis(20));
    }
}

/// 시작 메시지(§4.6) — `session_id` · 지금 붙은 서버 · 토큰의 sha256 · 마지막으로 닿은 때 · 이유
pub fn start_message(kind: &str, session_id: &str, server: &str, token: &str, last_ok: i64, reason: Option<&str>) -> Value {
    json::object(vec![
        ("v", Value::Int(1)),
        ("kind", Value::Str(kind.to_string())),
        ("session_id", Value::Str(session_id.to_string())),
        ("server", Value::Str(server.to_string())),
        ("token_sha256", Value::Str(crate::session::sha256_hex(token.as_bytes()))),
        ("last_ok", Value::Int(i128::from(last_ok))),
        ("reason", reason.map_or(Value::Null, |r| Value::Str(r.to_string()))),
    ])
}

/// `handover` 의 시한 — 없다(M9 의 러너는 단계마다 며칠도 걸릴 수 있다)
pub const HANDOVER_DEADLINE: Duration = NO_DEADLINE;
/// `retired` 의 시한(§4.6 의 표)
pub const RETIRED_DEADLINE: Duration = Duration::from_secs(60);
/// 옛 서버를 지우지 못했을 때 다시 묻기까지(초)
pub const RETIRED_RETRY_SECONDS: i64 = 60;
/// 그 간격의 상한(1시간)
pub const RETIRED_RETRY_MAX: i64 = 3600;
/// 옛 서버 정리가 `failures` 번째 실패한 뒤 다시 묻기까지(초)
pub fn retired_wait(failures: u32) -> i64 {
    // mutcheck: rs-retired-backoff-never-grows
    (RETIRED_RETRY_SECONDS << failures.saturating_sub(1).min(6)).min(RETIRED_RETRY_MAX)
}
/// 도우미의 stdin 에 쌓아 두는 줄의 상한(바이트) — 도우미가 읽지 않으면 넘치는 줄은 버린다
pub const PENDING_MAX: usize = 256 * 1024;
/// 죽은 `handover` 도우미를 다시 띄우는 물러섬(5 → 60초 두 배씩)
pub const HANDOVER_BACKOFF_START: f64 = 5.0;
pub const HANDOVER_BACKOFF_MAX: f64 = 60.0;

/// 시작 메시지에 정수 키 하나를 더한다 — `ssh` 가 기한을 늘려도 되는 창(2H)을 셀 때 하트비트 간격을 쓴다
pub fn with_int(mut start: Value, key: &str, n: i64) -> Value {
    if let Value::Object(items) = &mut start {
        items.push((key.to_string(), Value::Int(i128::from(n))));
    }
    start
}

/// 시작 메시지에 값 하나를 더한다 — `handover` 가 heartbeat 답의 그 부분을 실을 때
pub fn with_value(mut start: Value, key: &str, v: Value) -> Value {
    if let Value::Object(items) = &mut start {
        items.push((key.to_string(), v));
    }
    start
}

/// 시작 메시지에 문자열 키 하나를 더한다 — `ssh` 가 서명에 쓸 부모의 등록 이름
pub fn with_str(mut start: Value, key: &str, text: &str) -> Value {
    if let Value::Object(items) = &mut start {
        items.push((key.to_string(), Value::Str(text.to_string())));
    }
    start
}

/// `found` 줄들에서 주소만 — 문자열이 아닌 것은 버린다
pub fn found_urls(lines: &[Value]) -> Option<Vec<String>> {
    for l in lines {
        if l.get("type").and_then(Value::as_str) == Some("found") && l.get("v").and_then(Value::as_strict_int) == Some(1) {
            if let Some(Value::Array(items)) = l.get("urls") {
                return Some(items.iter().filter_map(|i| i.as_str().map(str::to_string)).collect());
            }
        }
    }
    None
}

#[cfg(test)]
mod tests {
    // `#[cfg(unix)]` 가 붙은 시험 · 도우미는 POSIX 도구(sh · 신호 · 모드 · 심볼릭 링크)에 기댄다. 그 시험이
    // 지키는 규칙의 Windows 짝은 `#[cfg(windows)]` 시험이 따로 지킨다. 나머지는 두 OS 에서 같이 돈다
    use super::*;

    fn helper_sh(script: &str) -> Helper {
        // `sh -c <script> <이름> <종류> -- <꼬리>` — 종류와 꼬리는 $0 이후의 인자다
        Helper { argv: vec!["/bin/sh".into(), "-c".into(), script.into(), "helper-double".into()], tail: vec!["worker".into()] }
    }

    fn start() -> Value {
        start_message("discover", &"0".repeat(32), "http://192.0.2.10:8787", "tok", 1, None)
    }

    #[test]
    fn rp107_the_start_message_carries_a_hash_of_the_token_and_the_command_no_secret() {
        let doc = json::dumps_sorted(&start());
        assert!(!doc.contains("\"tok\""), "{doc}");
        assert!(doc.contains(&crate::session::sha256_hex(b"tok")), "{doc}");
        assert_eq!(start().get("v").and_then(Value::as_strict_int), Some(1));
    }

    #[cfg(unix)]
    #[test]
    fn pr3_a_helper_that_answers_one_line_is_read_and_its_kind_and_tail_follow_the_command() {
        let script = r#"read first; echo "{\"v\":1,\"type\":\"found\",\"urls\":[\"http://192.0.2.20:8787\"]}"; echo "$1 $2 $3" >&2"#;
        let out = run(&helper_sh(script), "discover", &start(), Duration::from_secs(10), &|| false);
        assert_eq!(found_urls(&out.lines), Some(vec!["http://192.0.2.20:8787".to_string()]), "{out:?}");
        assert!(!out.killed && out.error.is_none(), "{out:?}");
    }

    #[cfg(unix)]
    #[test]
    fn rp130_a_cleanup_helper_that_works_past_every_deadline_is_never_signalled() {
        // 치우기는 시한이 없다 — 오래 일해도 신호를 받지 않고 끝난 뒤에야 돌아온다(300초는 시한 상수의 꼬리일 뿐
        // 시계를 앞으로 밀 수 없어 짧은 작업으로 「시한 없음」과 「신호 0」을 본다)
        let script = r#"read first; sleep 1; echo '{"v":1,"type":"done","ok":true,"line":"ok"}'"#;
        let out = run(&helper_sh(script), "cleanup", &start(), NO_DEADLINE, &|| false);
        assert!(!out.killed && out.error.is_none(), "{out:?}");
        assert_eq!(out.lines.last().and_then(|l| l.get("type")).and_then(Value::as_str), Some("done"));
        assert!(NO_DEADLINE >= Duration::from_secs(300), "the cleanup deadline is shorter than 300 seconds");
    }

    #[test]
    fn rp110_more_than_64_kib_of_not_json_is_ignored_with_one_error() {
        let script = r"yes 'not json at all not json at all' | head -c 102400; exit 0";
        let out = run(&helper_sh(script), "discover", &start(), Duration::from_secs(10), &|| false);
        assert!(out.lines.is_empty(), "{out:?}");
        assert!(out.error.is_some(), "{out:?}");
    }

    #[cfg(unix)]
    #[test]
    fn rp109_a_helper_that_never_answers_is_ended_at_the_deadline_with_its_children() {
        // 시한을 짧게 둔 대역 — 진짜 15초는 e2e 가 잰다. `sleep` 자식도 그룹으로 함께 끝난다
        let script = "sleep 4 & wait";
        let began = Instant::now();
        let out = run(&helper_sh(script), "discover", &start(), Duration::from_millis(200), &|| false);
        assert!(out.killed && out.lines.is_empty(), "{out:?}");
        assert!(began.elapsed() < Duration::from_secs(5), "{:?}", began.elapsed());
    }

    /// `f` 를 따로 둔 스레드에서 돌리고 `secs` 초 안에 끝나지 않으면 `None` — 시험이 멈추지 않고 빨갛게 끝난다
    fn bounded<T: Send + 'static>(secs: u64, f: impl FnOnce() -> T + Send + 'static) -> Option<T> {
        let (tx, rx) = std::sync::mpsc::channel();
        std::thread::spawn(move || {
            let _ = tx.send(f());
        });
        rx.recv_timeout(Duration::from_secs(secs)).ok()
    }

    #[cfg(unix)]
    #[test]
    fn rp109_b_a_helper_that_ignores_sigterm_is_killed_five_seconds_later() {
        // SIGTERM 을 무시하는 도우미 — 5초 뒤의 SIGKILL 가지가 없으면 `run` 이 영영 돌아오지 않는다
        let dir = std::env::temp_dir().join(format!("rcmw-helper-rp109b-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let pidfile = dir.join("pid");
        let _ = std::fs::remove_file(&pidfile);
        let script = format!("trap '' TERM; echo $$ > {}; while :; do sleep 1; done", pidfile.display());
        let h = helper_sh(&script);
        // 시한이 아니라 준비 표식이 거둠을 시작한다 — 셸이 trap 을 걸기 전에 SIGTERM 이 닿는 일이 없다
        let ready = pidfile.clone();
        let began = Instant::now();
        let out = bounded(30, move || run(&h, "discover", &start(), Duration::from_secs(60), &|| ready.exists()));
        let pid = std::fs::read_to_string(&pidfile).ok().and_then(|t| t.trim().parse::<i32>().ok());
        if out.is_none() {
            if let Some(p) = pid {
                signal_group(p, libc::SIGKILL); // 시험이 남기지 않게 거둔다
            }
        }
        let out = out.expect("the helper that ignores SIGTERM was never killed");
        assert!(out.killed, "{out:?}");
        assert!(began.elapsed() >= Duration::from_secs(4), "ended before the SIGKILL grace: {:?}", began.elapsed());
        // 죽은 자식을 거두는 데 걸리는 틈을 준다
        let pid = pid.expect("a pid");
        let until = Instant::now() + Duration::from_secs(3);
        while unsafe { libc::killpg(pid, 0) } == 0 && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(20));
        }
        assert_ne!(unsafe { libc::killpg(pid, 0) }, 0, "the helper group is still there");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn rp110_b_valid_json_lines_past_64_kib_are_cut_off_with_one_error() {
        // 줄마다 올바른 JSON 이어도 전체가 64 KiB 를 넘으면 읽기를 멈춘다
        let script = r#"yes '{"v":1,"type":"noise"}' | head -c 200000; exit 0"#;
        let out = run(&helper_sh(script), "discover", &start(), Duration::from_secs(10), &|| false);
        assert!(out.error.is_some(), "{} lines kept", out.lines.len());
        assert!(out.lines.len() < 4000, "kept {} lines", out.lines.len());
    }

    #[cfg(unix)]
    #[test]
    fn pr3_a_stop_signal_ends_a_running_helper() {
        let stopped = AtomicBool::new(false);
        let stopper = &stopped;
        let began = Instant::now();
        let out = std::thread::scope(|s| {
            s.spawn(|| {
                std::thread::sleep(Duration::from_millis(150));
                stopper.store(true, Ordering::SeqCst);
            });
            run(&helper_sh("sleep 300 & wait"), "discover", &start(), Duration::from_secs(60), &|| stopped.load(Ordering::SeqCst))
        });
        assert!(out.killed, "{out:?}");
        assert!(began.elapsed() < Duration::from_secs(5));
    }

    #[cfg(unix)]
    #[test]
    fn rp112_stopping_ends_a_running_helper_and_its_children_before_it_returns() {
        // RP112 — 도는 도우미를 둔 채 멈추면 `stop_groups` 가 돌아온 때 도우미와 그 자식이 없다.
        // 시험은 자기 도우미만 거둔다(다른 시험의 도우미를 건드리지 않게 `stop_all` 이 아니라 그룹으로)
        let dir = std::env::temp_dir().join(format!("rcmw-helper-rp112-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let pidfile = dir.join("pid");
        let _ = std::fs::remove_file(&pidfile);
        let script = format!("echo $$ > {}; sleep 300 & wait", pidfile.display());
        let h = helper_sh(&script);
        let runner = std::thread::spawn(move || run(&h, "discover", &start(), Duration::from_secs(60), &|| false));
        let until = Instant::now() + Duration::from_secs(10);
        let pid = loop {
            if let Some(p) = std::fs::read_to_string(&pidfile).ok().and_then(|t| t.trim().parse::<i32>().ok()) {
                break p;
            }
            assert!(Instant::now() < until, "the helper never wrote its pid");
            std::thread::sleep(Duration::from_millis(10));
        };
        assert_eq!(unsafe { libc::kill(pid, 0) }, 0, "the helper is not running");
        let began = Instant::now();
        stop_groups(&[pid]);
        let out = runner.join().unwrap();
        assert!(out.lines.is_empty());
        assert!(began.elapsed() < Duration::from_secs(4), "{:?}", began.elapsed());
        // 그룹 전체가 없다 — 그룹에 신호 0 이 닿지 않는다
        assert_ne!(unsafe { libc::killpg(pid, 0) }, 0, "something of the helper group is still there");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn pr3_a_helper_that_cannot_start_is_an_error_not_a_panic() {
        let h = Helper { argv: vec!["/nonexistent-helper".into()], tail: vec![] };
        let out = run(&h, "discover", &start(), Duration::from_secs(1), &|| false);
        assert!(out.error.is_some() && out.lines.is_empty(), "{out:?}");
    }

    struct Flood {
        sent: bool,
    }
    impl Live for Flood {
        fn outgoing(&mut self) -> Option<Value> {
            if self.sent {
                return None;
            }
            self.sent = true;
            Some(json::object(vec![("v", Value::Int(1)), ("type", Value::Str("heartbeat".into())), ("pad", Value::Str("x".repeat(200 * 1024)))]))
        }
    }

    #[cfg(unix)]
    #[test]
    fn r2_low7_a_helper_that_stops_reading_cannot_block_the_stop() {
        let _gate = TEST_GATE.read().unwrap_or_else(|e| e.into_inner());
        // LOW 7 — 도우미가 stdin 을 읽지 않으면 파이프가 찬다. 쓰기가 막혀 거두는 길이 닫히면 안 된다
        let stopped = std::sync::Arc::new(AtomicBool::new(false));
        let s2 = stopped.clone();
        let done = bounded(15, move || {
            let h = helper_sh("read first; sleep 30");
            let began = Instant::now();
            let stop = move || began.elapsed() >= Duration::from_millis(500) || s2.load(Ordering::SeqCst);
            let mut live = Flood { sent: false };
            run_live(&h, "handover", &start(), Duration::from_secs(60), &stop, &mut live)
        });
        stopped.store(true, Ordering::SeqCst);
        let out = done.expect("run_live stayed blocked in a write to a helper that stopped reading");
        assert!(out.killed, "{out:?}");
    }

    // ── Windows 의 도우미(M14 R2) ───────────────────────────────────────────────

    /// PowerShell 스크립트 하나를 도우미로 — `<script> <종류> -- <꼬리>` 가 `$args` 로 온다
    #[cfg(windows)]
    fn helper_ps(tag: &str, script: &str) -> Helper {
        let dir = std::env::temp_dir().join(format!("rcmw-helper-{tag}-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let file = dir.join("helper.ps1");
        std::fs::write(&file, script).unwrap();
        Helper {
            argv: vec![
                "powershell.exe".into(),
                "-NoProfile".into(),
                "-NonInteractive".into(),
                "-ExecutionPolicy".into(),
                "Bypass".into(),
                "-File".into(),
                file.display().to_string(),
            ],
            tail: vec!["worker".into()],
        }
    }

    #[cfg(windows)]
    #[test]
    fn wm74_a_windows_helper_answers_a_line_and_its_kind_and_tail_follow_the_command() {
        let script = "$first = [Console]::In.ReadLine()
$k = $args -join ' '
[Console]::Out.WriteLine('{\"v\":1,\"type\":\"found\",\"urls\":[\"http://192.0.2.20:8787\"],\"args\":\"' + $k + '\"}')
";
        let out = run(&helper_ps("answers", script), "discover", &start(), Duration::from_secs(30), &|| false);
        assert_eq!(found_urls(&out.lines), Some(vec!["http://192.0.2.20:8787".to_string()]), "{out:?}");
        assert_eq!(out.lines[0].get("args").and_then(Value::as_str), Some("discover -- worker"), "{out:?}");
        assert!(!out.killed && out.error.is_none(), "{out:?}");
    }

    #[cfg(windows)]
    #[test]
    fn wm74_a_windows_helper_past_its_deadline_is_ended_with_its_children() {
        // 도우미가 `ping` 을 자식으로 두고 오래 잔다 — 시한이 되면 Job 째 끝난다
        let script = "Start-Process -NoNewWindow ping -ArgumentList '-n','60','127.0.0.1' | Out-Null
Start-Sleep -Seconds 60
";
        let began = Instant::now();
        let out = bounded(30, move || run(&helper_ps("deadline", script), "discover", &start(), Duration::from_secs(3), &|| false))
            .expect("run stayed blocked past the deadline");
        assert!(out.killed && out.lines.is_empty(), "{out:?}");
        assert!(!out.stopped, "{out:?}");
        assert!(began.elapsed() < Duration::from_secs(25), "{:?}", began.elapsed());
    }

    #[cfg(windows)]
    #[test]
    fn wm74_a_windows_helper_gets_the_lines_the_worker_writes_while_it_runs() {
        struct Ping(bool);
        impl Live for Ping {
            fn outgoing(&mut self) -> Option<Value> {
                if self.0 {
                    return None;
                }
                self.0 = true;
                Some(json::object(vec![("v", Value::Int(1)), ("type", Value::Str("ping".into()))]))
            }
        }
        let script = "$first = [Console]::In.ReadLine()
$next = [Console]::In.ReadLine()
if ($next -like '*ping*') { [Console]::Out.WriteLine('{\"v\":1,\"type\":\"done\",\"ok\":true,\"line\":\"pong\"}') }
";
        let out = run_live(&helper_ps("live", script), "handover", &start(), Duration::from_secs(30), &|| false, &mut Ping(false));
        let last = out.lines.last().and_then(|l| l.get("line")).and_then(Value::as_str);
        assert_eq!(last, Some("pong"), "{out:?}");
        assert!(!out.killed, "{out:?}");
    }

    #[cfg(windows)]
    #[test]
    fn wm74_a_windows_helper_that_stops_reading_cannot_block_the_stop() {
        let _gate = TEST_GATE.read().unwrap_or_else(|e| e.into_inner());
        let script = "Start-Sleep -Seconds 60
";
        let done = bounded(30, move || {
            let began = Instant::now();
            let stop = move || began.elapsed() >= Duration::from_millis(1500);
            let mut live = Flood { sent: false };
            run_live(&helper_ps("flood", script), "handover", &start(), Duration::from_secs(120), &stop, &mut live)
        });
        let out = done.expect("run_live stayed blocked in a write to a helper that stopped reading");
        assert!(out.killed && out.stopped, "{out:?}");
    }
}
