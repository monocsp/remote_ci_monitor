//! 짝지은 워커의 상태 파일(M13 PR1, `docs/m13-workplan.md` §4.5 · 결정 688) — Python `pair_state.py` 의 쓰는 쪽.
//!
//! 짝지은 워커(설정에 `pair_secret` 이 있음)만 `<워커 data_dir>/pair-state/<pair_id>.json` 을 쓴다. 파일의
//! 경로 · 키 열넷 · 값 · 모드 · 원자 쓰기 · 60초 간격 · 쓰기에 실패했을 때 10분마다 남기는 줄은 모두
//! `pair_state.py` 그대로다. 키를 정렬한 공백 없는 JSON 한 줄이라 같은 입력이면 두 구현의 파일이 바이트까지
//! 같다(공유 벡터 `tests/vectors/pairing/pairing.json` 의 `state`, RP19).
//!
//! - 쓰는 스레드는 하나다(`pair-state`). 다른 스레드는 값을 바꾸고 그 스레드를 깨울 뿐이다. 판정이 바뀌면
//!   바로, 바뀌지 않아도 60초마다 쓴다. 검증된 종료 증거(`last_terminal`)는 받은 그 순간 그 자리에서 쓴다.
//! - 시작할 때는 자기 파일의 `last_terminal` 을 옮겨 담고 등록에 성공했을 때만 지운다. 그래서 Python 워커와
//!   Rust 워커를 바꿔 띄워도 이어진다(RP23).
//! - 비밀은 싣지 않는다: 토큰 · `pair_secret` · K · nonce · `pair_reject_mac` 은 없고 세션은 sha256 앞 12자
//!   (`session_tag`)만 싣는다.
//! - 읽는 쪽(`rcm worker --check` · doctor)은 Python 그대로다. 이 모듈의 `read_pair_state` 는 시작할 때
//!   자기 파일을 읽는 데만 쓴다.

use crate::outbox::json::{self, Value};
use std::fs::{self, OpenOptions};
use std::io::{self, Read, Write};
#[cfg(unix)]
use std::os::unix::fs::{MetadataExt, OpenOptionsExt};
#[cfg(windows)]
use std::os::windows::fs::OpenOptionsExt;

/// Windows 에는 `O_NOFOLLOW` 가 없다 — 같은 식(`custom_flags(libc::O_NOFOLLOW)`)이 재분석 지점을 열기만
/// 하는 `FILE_FLAG_OPEN_REPARSE_POINT` 가 되게 이 이름만 덮는다. 새 파일(`create_new`)은 링크일 수 없다
#[cfg(windows)]
mod libc {
    pub const O_NOFOLLOW: u32 = 0x0020_0000;
}
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::mpsc::Receiver;
use std::sync::{Arc, Condvar, Mutex, MutexGuard};
use std::thread::JoinHandle;
use std::time::Duration;

/// 판정이 바뀌지 않아도 다시 쓰는 간격(초)
pub const REFRESH_SECONDS: f64 = 60.0;
/// 쓰기 실패 로그 줄을 되풀이하는 간격(초)
pub const WARN_SECONDS: f64 = 600.0;
/// `close` 가 쓰는 스레드를 기다리는 길이(초)
pub const CLOSE_WAIT_SECONDS: f64 = 5.0;
/// 워커 `data_dir` 아래의 폴더 이름
pub const DIR: &str = "pair-state";
/// 읽는 파일의 상한 — 정상 파일은 1 KiB 안팎이다
pub const MAX_BYTES: usize = 65536;

/// `last_terminal.reason` — 검증된 J6 · J7(3번째) · J9 · J12(펜싱)
const TERMINAL_REASONS: [&str; 4] = ["token_rejected", "proof_bad_mac", "pool_mismatch", "fenced"];
/// `reject_verified` 가 값을 가지는 reason
const REJECT_REASONS: [&str; 4] = ["token_rejected", "proof_bad_mac", "pool_mismatch", "fenced"];

fn lock<T>(m: &Mutex<T>) -> MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|e| e.into_inner())
}

// ── 시각 ────────────────────────────────────────────────────────────────────

fn days_from_civil(y: i64, m: i64, d: i64) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = if y >= 0 { y } else { y - 399 } / 400;
    let yoe = y - era * 400;
    let doy = (153 * (if m > 2 { m - 3 } else { m + 9 }) + 2) / 5 + d - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146097 + doe - 719468
}

fn civil_from_days(days: i64) -> (i64, i64, i64) {
    let z = days + 719468;
    let era = if z >= 0 { z } else { z - 146096 } / 146097;
    let doe = z - era * 146097;
    let yoe = (doe - doe / 1460 + doe / 36524 - doe / 146096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = doy - (153 * mp + 2) / 5 + 1;
    let m = if mp < 10 { mp + 3 } else { mp - 9 };
    (yoe + era * 400 + i64::from(m <= 2), m, d)
}

/// `%Y-%m-%dT%H:%M:%SZ`(UTC) — Python `_iso`
pub fn iso_from_epoch(secs: i64) -> String {
    let (y, m, d) = civil_from_days(secs.div_euclid(86400));
    let rest = secs.rem_euclid(86400);
    format!("{y:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}Z", rest / 3600, rest % 3600 / 60, rest % 60)
}

/// `iso_from_epoch` 의 거꾸로 — 꼴이 다르거나 없는 날짜면 None
pub fn epoch_from_iso(text: &str) -> Option<i64> {
    let b = text.as_bytes();
    if b.len() != 20 || b[4] != b'-' || b[7] != b'-' || b[10] != b'T' || b[13] != b':' || b[16] != b':' || b[19] != b'Z' {
        return None;
    }
    let num = |from: usize, to: usize| -> Option<i64> {
        let part = &text[from..to];
        if part.bytes().all(|c| c.is_ascii_digit()) { part.parse().ok() } else { None }
    };
    let (y, m, d) = (num(0, 4)?, num(5, 7)?, num(8, 10)?);
    let (hh, mm, ss) = (num(11, 13)?, num(14, 16)?, num(17, 19)?);
    let leap = (y % 4 == 0 && y % 100 != 0) || y % 400 == 0;
    let month_days = [31, if leap { 29 } else { 28 }, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    if !(1..=12).contains(&m) || d < 1 || d > month_days[(m - 1) as usize] || hh > 23 || mm > 59 || ss > 59 {
        return None;
    }
    Some(days_from_civil(y, m, d) * 86400 + hh * 3600 + mm * 60 + ss)
}

/// 세션 id 의 sha256 소문자 hex 앞 12자 — 원값은 싣지 않는다
pub fn session_tag(session_id: &str) -> String {
    crate::pairing::body_sha256(session_id.as_bytes())[..12].to_string()
}

// ── 글 ──────────────────────────────────────────────────────────────────────

/// 키를 정렬한 공백 없는 JSON(`json.dumps(sort_keys=True, separators=(",", ":"))`, `ensure_ascii`)
fn dump(value: &Value, out: &mut String) {
    match value {
        Value::Object(items) => {
            let mut sorted: Vec<&(String, Value)> = items.iter().collect();
            sorted.sort_by(|a, b| a.0.cmp(&b.0)); // mutcheck: rs-pair-state-key-order
            out.push('{');
            for (i, (k, v)) in sorted.into_iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                out.push_str(&json::dumps_sorted(&Value::Str(k.clone())));
                out.push(':');
                dump(v, out);
            }
            out.push('}');
        }
        Value::Array(items) => {
            out.push('[');
            for (i, v) in items.iter().enumerate() {
                if i > 0 {
                    out.push(',');
                }
                dump(v, out);
            }
            out.push(']');
        }
        other => out.push_str(&json::dumps_sorted(other)),
    }
}

fn text(v: &Option<String>) -> Value {
    json::opt_str(v.as_deref())
}

#[derive(Clone)]
struct Doc {
    pair_id: String,
    dialed: Option<String>,
    server_identity: String,
    registration: String,
    reason: Option<String>,
    reject_verified: Option<bool>,
    since: String,
    updated_at: String,
    pid: i64,
    process_start: Option<String>,
    session_tag: Option<String>,
    exited: Option<Value>,
    last_terminal: Option<Value>,
}

impl Doc {
    /// 키 열넷 — `STATE_KEYS` 의 차례로 넣는다(파일에는 정렬해서 쓴다)
    fn value(&self) -> Value {
        json::object(vec![
            ("v", Value::Int(1)),
            ("pair_id", Value::Str(self.pair_id.clone())),
            ("dialed", text(&self.dialed)),
            ("server_identity", Value::Str(self.server_identity.clone())),
            ("registration", Value::Str(self.registration.clone())),
            ("reason", text(&self.reason)),
            ("reject_verified", self.reject_verified.map_or(Value::Null, Value::Bool)),
            ("since", Value::Str(self.since.clone())),
            ("updated_at", Value::Str(self.updated_at.clone())),
            ("pid", Value::Int(i128::from(self.pid))),
            ("process_start", text(&self.process_start)),
            ("session_tag", text(&self.session_tag)),
            ("exited", self.exited.clone().unwrap_or(Value::Null)),
            ("last_terminal", self.last_terminal.clone().unwrap_or(Value::Null)),
        ])
    }
}

/// `update` 에 주는 바뀔 칸. `None` 은 건드리지 않고 `Some(None)` 은 null 로 둔다
#[derive(Default)]
pub struct Update {
    pub dialed: Option<Option<String>>,
    pub server_identity: Option<String>,
    pub registration: Option<String>,
    pub reason: Option<Option<String>>,
    pub reject_verified: Option<Option<bool>>,
}

// ── 읽기(시작할 때 자기 파일) ────────────────────────────────────────────────

pub enum ReadState {
    /// 폴더나 파일이 없다
    Missing,
    /// 링크 · 보통 파일 아님 · 0600 아님 · 소유 uid 가 다름(폴더도) · JSON 아님 · `v` ≠ 1 · `pair_id` 가 다름
    Unreadable,
    Ok(Value),
}

/// Python `read_pair_state` — `euid` 는 읽는 사람의 유효 uid 다
pub fn read_pair_state(data: &Path, pair_id: &str, euid: u32) -> ReadState {
    let folder = data.join(DIR);
    let path = folder.join(format!("{pair_id}.json"));
    let st = match fs::symlink_metadata(&folder) {
        Ok(st) => st,
        Err(e) if e.kind() == io::ErrorKind::NotFound => return ReadState::Missing,
        Err(_) => return ReadState::Unreadable,
    };
    #[cfg(unix)]
    if !st.is_dir() || st.uid() != euid {
        return ReadState::Unreadable;
    }
    // Windows: 비공개(소유자 · SYSTEM · Administrators 만)가 아니면 읽지 않는다 — `euid` 는 쓰지 않는다
    #[cfg(windows)]
    let _ = euid;
    #[cfg(windows)]
    if !st.is_dir() || st.file_type().is_symlink() || crate::os::private_problem(&folder).is_some() {
        return ReadState::Unreadable;
    }
    let st = match fs::symlink_metadata(&path) {
        Ok(st) => st,
        Err(e) if e.kind() == io::ErrorKind::NotFound => return ReadState::Missing,
        Err(_) => return ReadState::Unreadable,
    };
    #[cfg(unix)]
    if !st.is_file() || st.uid() != euid || st.mode() & 0o7777 != 0o600 {
        return ReadState::Unreadable;
    }
    #[cfg(windows)]
    if !st.is_file() || st.file_type().is_symlink() || crate::os::private_problem(&path).is_some() {
        return ReadState::Unreadable;
    }
    let mut raw = Vec::new();
    #[cfg(unix)]
    let read = OpenOptions::new().read(true).custom_flags(libc::O_NOFOLLOW).open(&path).and_then(|f| f.take(MAX_BYTES as u64 + 1).read_to_end(&mut raw));
    #[cfg(windows)]
    let read = crate::os::open_nofollow(&path).and_then(|f| f.take(MAX_BYTES as u64 + 1).read_to_end(&mut raw));
    if read.is_err() || raw.len() > MAX_BYTES {
        return ReadState::Unreadable;
    }
    let Some(doc) = std::str::from_utf8(&raw).ok().and_then(json::parse) else {
        return ReadState::Unreadable;
    };
    if !doc.is_object() || doc.get("v").and_then(Value::as_py_number) != Some(1.0) /* mutcheck: rs-pair-state-v-int-only */ || doc.get("pair_id").and_then(Value::as_str) != Some(pair_id) {
        return ReadState::Unreadable;
    }
    ReadState::Ok(doc)
}

// ── 쓰기 ────────────────────────────────────────────────────────────────────

pub type NowFn = Arc<dyn Fn() -> i64 + Send + Sync>;
pub type MonoFn = Arc<dyn Fn() -> f64 + Send + Sync>;
pub type LogFn = Arc<dyn Fn(&str) + Send + Sync>;

/// 쓰는 쪽의 바깥 의존 — 시각(유닉스 초) · 단조 시계 · 로그 · 프로세스. 시험이 모두 갈아 끼운다
pub struct StateOptions {
    pub now: NowFn,
    pub mono: MonoFn,
    pub log: LogFn,
    pub pid: i64,
    pub process_start: Option<String>,
    pub refresh: Duration,
    /// `close` 가 쓰는 스레드를 기다리는 길이 — 넘으면 기다리지 않고 마저 쓴다(Python `join(timeout=5)`)
    pub close_wait: Duration,
    pub euid: u32,
}

impl StateOptions {
    /// 제품의 값 — 벽시계 · 단조 시계 · 이 프로세스의 pid 와 시작 시각
    pub fn real(pid: i64, process_start: Option<String>, log: LogFn) -> StateOptions {
        let began = std::time::Instant::now();
        StateOptions {
            now: Arc::new(|| std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map_or(0, |d| d.as_secs() as i64)),
            mono: Arc::new(move || began.elapsed().as_secs_f64()),
            log,
            pid,
            process_start,
            refresh: Duration::from_secs_f64(REFRESH_SECONDS),
            close_wait: Duration::from_secs_f64(CLOSE_WAIT_SECONDS),
            euid: crate::os::euid(),
        }
    }
}

/// 쓰기가 왜 안 됐나 — 로그 줄에 싣는 글
enum WriteError {
    /// 폴더가 쓸 자리가 아니다(링크 · 남의 것 · 그룹/기타 비트)
    NotOurs(&'static str),
    Io(io::Error),
}

impl From<io::Error> for WriteError {
    fn from(e: io::Error) -> WriteError {
        WriteError::Io(e)
    }
}

pub struct PairStateWriter {
    data: PathBuf,
    pair_id: String,
    now: NowFn,
    mono: MonoFn,
    euid: u32,
    log: LogFn,
    refresh: Duration,
    close_wait: Duration,
    doc: Mutex<Doc>,
    write_lock: Mutex<()>,
    fail_said_at: Mutex<Option<f64>>,
    wake: (Mutex<bool>, Condvar),
    stop: AtomicBool,
    closed: AtomicBool,
    thread: Mutex<Option<(JoinHandle<()>, Receiver<()>)>>,
    #[cfg(test)]
    inject: std::sync::atomic::AtomicU32,
    #[cfg(test)]
    hang: Mutex<Option<HangGate>>,
    #[cfg(test)]
    hanging: AtomicBool,
    #[cfg(test)]
    gave_up: AtomicBool,
}

/// 시험 전용 — 쓰는 스레드를 세워 두는 문. `true` 가 되면 풀린다
#[cfg(test)]
pub(crate) type HangGate = Arc<(Mutex<bool>, Condvar)>;

impl PairStateWriter {
    pub fn new(data: &Path, pair_id: &str, opts: StateOptions) -> Arc<PairStateWriter> {
        let now = iso_from_epoch((opts.now)());
        let doc = Doc {
            pair_id: pair_id.to_string(),
            dialed: None,
            server_identity: "unknown".into(),
            registration: "none".into(),
            reason: None,
            reject_verified: None,
            since: now.clone(),
            updated_at: now,
            pid: opts.pid,
            process_start: opts.process_start,
            session_tag: None,
            exited: None,
            last_terminal: None,
        };
        Arc::new(PairStateWriter {
            data: data.to_path_buf(),
            pair_id: pair_id.to_string(),
            now: opts.now,
            mono: opts.mono,
            euid: opts.euid,
            log: opts.log,
            refresh: opts.refresh,
            close_wait: opts.close_wait,
            doc: Mutex::new(doc),
            write_lock: Mutex::new(()),
            fail_said_at: Mutex::new(None),
            wake: (Mutex::new(false), Condvar::new()),
            stop: AtomicBool::new(false),
            closed: AtomicBool::new(false),
            thread: Mutex::new(None),
            #[cfg(test)]
            inject: std::sync::atomic::AtomicU32::new(0),
            #[cfg(test)]
            hang: Mutex::new(None),
            #[cfg(test)]
            hanging: AtomicBool::new(false),
            #[cfg(test)]
            gave_up: AtomicBool::new(false),
        })
    }

    fn folder(&self) -> PathBuf {
        self.data.join(DIR)
    }

    pub fn path(&self) -> PathBuf {
        self.folder().join(format!("{}.json", self.pair_id))
    }

    fn wake_up(&self) {
        *lock(&self.wake.0) = true;
        self.wake.1.notify_all();
    }

    /// 첫 쓰기 전에 자기 파일을 읽는다 — 읽히면 `last_terminal` 을 그대로 옮기고 `exited` 는 null 로
    /// 시작한다. 읽히지 않으면 새로 쓰고 로그 한 줄. `thread` 면 쓰는 스레드를 띄운다
    pub fn start(self: &Arc<Self>, thread: bool) {
        match read_pair_state(&self.data, &self.pair_id, self.euid) {
            ReadState::Ok(prev) => {
                let term = prev.get("last_terminal").filter(|t| t.is_object());
                if let Some(t) = term.filter(|t| t.get("reason").and_then(Value::as_str).is_some_and(|r| TERMINAL_REASONS.contains(&r))) {
                    let carried = json::object(vec![
                        ("reason", t.get("reason").cloned().unwrap_or(Value::Null)),
                        ("at", t.get("at").cloned().unwrap_or(Value::Null)),
                        ("pid", t.get("pid").cloned().unwrap_or(Value::Null)),
                    ]);
                    lock(&self.doc).last_terminal = Some(carried); // mutcheck: rs-pair-state-terminal-dropped-at-start
                }
            }
            ReadState::Unreadable => (self.log)("the previous pairing state file could not be read — starting a new one"),
            ReadState::Missing => {}
        }
        self.write();
        if thread {
            let me = self.clone();
            // 스레드가 끝나면(패닉 포함) 보내는 쪽이 떨어져 `close` 가 알아챈다
            let (done_tx, done_rx) = std::sync::mpsc::channel::<()>();
            let handle = std::thread::Builder::new()
                .name("pair-state".into())
                .spawn(move || {
                    let _done = done_tx;
                    me.run_loop();
                })
                .expect("the pair-state thread starts");
            *lock(&self.thread) = Some((handle, done_rx));
        }
    }

    fn run_loop(&self) {
        while !self.stop.load(Ordering::SeqCst) {
            {
                let mut flag = lock(&self.wake.0);
                while !*flag {
                    let (g, timeout) = self.wake.1.wait_timeout(flag, self.refresh).unwrap_or_else(|e| e.into_inner());
                    flag = g;
                    if timeout.timed_out() {
                        break;
                    }
                }
                *flag = false;
            }
            if self.stop.load(Ordering::SeqCst) {
                break;
            }
            self.tick();
        }
    }

    /// 한 번 쓴다(`updated_at` 을 새로) — 스레드의 한 바퀴
    pub fn tick(&self) {
        self.write();
    }

    pub fn set_session(&self, id: Option<&str>) {
        lock(&self.doc).session_tag = id.filter(|s| !s.is_empty()).map(session_tag); // mutcheck: rs-pair-state-empty-session-hashed
        self.wake_up();
    }

    /// 값을 바꾸고 스레드를 깨운다. 판정 조합(신원 · 등록 · reason)이 바뀌면 `since` 를 새로 한다
    pub fn update(&self, u: Update) {
        {
            let mut d = lock(&self.doc);
            let before = (d.server_identity.clone(), d.registration.clone(), d.reason.clone());
            if let Some(v) = u.dialed {
                d.dialed = v;
            }
            if let Some(v) = u.server_identity {
                d.server_identity = v;
            }
            if let Some(v) = u.registration {
                d.registration = v;
            }
            if let Some(v) = u.reason {
                d.reason = v;
            }
            if let Some(v) = u.reject_verified {
                d.reject_verified = v;
            }
            if !d.reason.as_deref().is_some_and(|r| REJECT_REASONS.contains(&r)) {
                d.reject_verified = None;
            }
            if (d.server_identity.clone(), d.registration.clone(), d.reason.clone()) != before {
                d.since = iso_from_epoch((self.now)());
            }
        }
        self.wake_up();
    }

    /// 등록이 성공했다 — `last_terminal` 이 null 이 되는 유일한 때다
    pub fn registered(&self) {
        lock(&self.doc).last_terminal = None;
        self.update(Update { registration: Some("registered".into()), reason: Some(None), reject_verified: Some(None), ..Update::default() });
    }

    /// 검증된 종료 증거(J6 · J7 3번째 · J9 · J12 펜싱). 그 순간 그 자리에서 쓴다
    pub fn terminal(&self, reason: &str) {
        {
            let mut d = lock(&self.doc);
            let at = iso_from_epoch((self.now)());
            d.last_terminal = Some(json::object(vec![("reason", Value::Str(reason.into())), ("at", Value::Str(at)), ("pid", Value::Int(i128::from(d.pid)))]));
        }
        self.update(Update { registration: Some("failed".into()), reason: Some(Some(reason.into())), reject_verified: Some(Some(true)), ..Update::default() });
        self.write();
    }

    /// 스레드를 멈추고(기다린다) `exited` 를 한 번 쓴다. `last_terminal` 은 건드리지 않는다 — 멈춤 ·
    /// 프로토콜 종료가 검증된 종료 증거를 덮지 않는다
    pub fn close(&self, code: i64, reason: &str) {
        if self.closed.swap(true, Ordering::SeqCst) { // mutcheck: rs-pair-state-closes-twice
            return; // `exited` 는 한 번만 쓴다 — exec 가 돌아온 뒤의 둘째 닫기가 덮지 않는다
        }
        self.stop.store(true, Ordering::SeqCst);
        self.wake_up();
        let thread = lock(&self.thread).take();
        if let Some((handle, done)) = thread {
            // Python `join(timeout=5)` — 스레드를 기다리는 일은 시간을 넘으면 그만둔다(떨어진 핸들).
            // 그래도 아래 마지막 `write` 는 서 있는 쓰기가 쥔 `write_lock` 을 기다린다 — 막힌 디스크에서는
            // `exited` 도 그 쓰기가 풀린 뒤에야 나간다(Python 도 `_write_lock` 이 같다)
            match done.recv_timeout(self.close_wait) { // mutcheck: rs-pair-state-close-waits-forever
                Err(std::sync::mpsc::RecvTimeoutError::Timeout) => {
                    #[cfg(test)]
                    self.gave_up.store(true, Ordering::SeqCst);
                    drop(handle);
                }
                _ => {
                    let _ = handle.join();
                }
            }
        }
        {
            let mut d = lock(&self.doc);
            let at = iso_from_epoch((self.now)());
            d.exited = Some(json::object(vec![
                ("code", Value::Int(i128::from(code))),
                ("reason", Value::Str(reason.into())),
                ("at", Value::Str(at)),
                ("pid", Value::Int(i128::from(d.pid))),
            ]));
        }
        self.write();
    }

    /// exec 로 다시 실행하기 직전(M13 PR2) — 스레드를 멈추고 `exited` 를 한 번 쓴다. Python 은 `run()` 이
    /// 끝나며 `close_pair_state` 로 같은 것을 쓰고 그 뒤에 exec 한다. 새 프로세스는 같은 pid 로 이어 쓴다
    pub fn release(&self, code: i64, reason: &str) {
        self.close(code, reason); // mutcheck: rs-pair-state-release-skips-exited
    }

    #[cfg(test)]
    pub(crate) fn thread_done(&self) -> bool {
        lock(&self.thread).is_none()
    }

    #[cfg(test)]
    pub(crate) fn write_lock_held(&self) -> bool {
        self.write_lock.try_lock().is_err()
    }

    /// 원자 쓰기. 실패는 로그 한 줄(10분 되풀이)이고 일은 멈추지 않는다
    fn write(&self) {
        let data = {
            let mut d = lock(&self.doc);
            d.updated_at = iso_from_epoch((self.now)());
            let mut out = String::new();
            dump(&d.value(), &mut out);
            out
        };
        let _one_writer = lock(&self.write_lock);
        if let Err(e) = self.write_atomic(data.as_bytes()) {
            let now = (self.mono)();
            let mut said = lock(&self.fail_said_at);
            if said.is_none_or(|at| now - at >= WARN_SECONDS) {
                *said = Some(now);
                let why = match e {
                    WriteError::NotOurs(why) => why.to_string(),
                    WriteError::Io(e) => crate::outbox::strerror(&e).unwrap_or_else(|| "OSError".into()),
                };
                (self.log)(&format!("cannot write the pairing state file in {}: {why}", self.folder().display()));
            }
        }
    }

    /// 임시 파일(`O_CREAT` · `O_EXCL` · 0600) → `fsync` → `rename` → 폴더 `fsync`. 폴더가 링크 · 남의
    /// 것 · 그룹/기타 비트면 쓰지 않는다
    fn write_atomic(&self, data: &[u8]) -> Result<(), WriteError> {
        let folder = self.folder();
        fs::create_dir_all(&self.data)?;
        match crate::os::create_private_dir(&folder, false) {
            Ok(()) => {}
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => {}
            Err(e) => return Err(e.into()),
        }
        let st = fs::symlink_metadata(&folder)?; // mutcheck: rs-pair-state-follows-link
        if st.file_type().is_symlink() || !st.is_dir() {
            return Err(WriteError::NotOurs("the folder is a link or not a folder"));
        }
        #[cfg(unix)]
        if st.uid() != self.euid {
            return Err(WriteError::NotOurs("the folder belongs to another user"));
        }
        #[cfg(unix)]
        if st.mode() & 0o077 != 0 {
            return Err(WriteError::NotOurs("the folder is readable by others — chmod 700 it"));
        }
        #[cfg(windows)]
        if crate::os::private_problem(&folder).is_some() {
            return Err(WriteError::NotOurs("the folder is open to other accounts — make it private"));
        }
        let name = format!("{}.json", self.pair_id);
        let mut opts = OpenOptions::new();
        let tmp = folder.join(format!(".{name}.tmp-{}-{}", std::process::id(), &crate::client::session_id()[..8])); // mutcheck: rs-pair-state-written-in-place
        opts.write(true).create_new(true).custom_flags(libc::O_NOFOLLOW);
        // Windows: 폴더가 비공개로 확인됐으므로 새 파일은 그 접근 목록을 물려받는다(0600 에 해당)
        #[cfg(unix)]
        opts.mode(0o600); // mutcheck: rs-pair-state-group-readable
        let written = (|| -> io::Result<()> {
            let mut f = opts.open(&tmp)?;
            f.write_all(data)?;
            f.sync_all()?;
            drop(f);
            #[cfg(test)]
            self.hang_if_asked();
            #[cfg(test)]
            if self.take_injected() {
                return Err(io::Error::other("injected failure before the rename"));
            }
            fs::rename(&tmp, folder.join(&name))
        })();
        if let Err(e) = written {
            let _ = fs::remove_file(&tmp);
            return Err(e.into());
        }
        if let Ok(dir) = fs::File::open(&folder) {
            let _ = dir.sync_all();
        }
        Ok(())
    }

    #[cfg(test)]
    fn take_injected(&self) -> bool {
        let mut left = self.inject.load(Ordering::SeqCst);
        while left > 0 {
            match self.inject.compare_exchange(left, left - 1, Ordering::SeqCst, Ordering::SeqCst) {
                Ok(_) => return true,
                Err(now) => left = now,
            }
        }
        false
    }

    /// 시험 전용 — 다음 쓰기 하나가 임시 파일을 쓴 뒤 이 문이 열릴 때까지 선다
    #[cfg(test)]
    pub(crate) fn hang_next_write(&self, gate: HangGate) {
        *lock(&self.hang) = Some(gate);
    }

    /// 시험 전용 — 쓰기가 문 앞에 서 있나
    #[cfg(test)]
    pub(crate) fn hanging(&self) -> bool {
        self.hanging.load(Ordering::SeqCst)
    }

    /// 시험 전용 — `close` 가 스레드를 기다리다 포기했나
    #[cfg(test)]
    pub(crate) fn gave_up(&self) -> bool {
        self.gave_up.load(Ordering::SeqCst)
    }

    #[cfg(test)]
    fn hang_if_asked(&self) {
        let gate = lock(&self.hang).take();
        if let Some(gate) = gate {
            self.hanging.store(true, Ordering::SeqCst);
            let mut open = lock(&gate.0);
            while !*open {
                open = gate.1.wait(open).unwrap_or_else(|e| e.into_inner());
            }
        }
    }

    /// 시험 전용 — 다음 `times` 번의 쓰기가 임시 파일을 쓴 뒤 이름을 바꾸기 앞에서 실패한다
    #[cfg(test)]
    pub(crate) fn fail_before_rename(&self, times: u32) {
        self.inject.store(times, Ordering::SeqCst);
    }
}

#[cfg(test)]
mod tests {
    // `#[cfg(unix)]` 가 붙은 시험 · 도우미는 POSIX 도구(sh · 신호 · 모드 · 심볼릭 링크)에 기댄다. 그 시험이
    // 지키는 규칙의 Windows 짝은 `#[cfg(windows)]` 시험이 따로 지킨다. 나머지는 두 OS 에서 같이 돈다
    use super::*;
    use crate::outbox::json::Value;
    use crate::pairing::testvec::{s, vector};
    #[cfg(unix)]
    use std::os::unix::fs::{DirBuilderExt, MetadataExt, PermissionsExt};
    use std::sync::atomic::{AtomicI64, Ordering};
    use std::sync::Mutex;

    const PAIR_ID: &str = "00112233445566778899aabbccddeeff";

    fn scratch(tag: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("rcmw-pair-state-{tag}-{}-{}", std::process::id(), crate::client::session_id()));
        std::fs::create_dir_all(&d).unwrap();
        d
    }

    struct Rig {
        now: Arc<AtomicI64>,
        mono: Arc<Mutex<f64>>,
        lines: Arc<Mutex<Vec<String>>>,
    }

    fn options(rig: &Rig, pid: i64, process_start: Option<&str>) -> StateOptions {
        let (now, mono, lines) = (rig.now.clone(), rig.mono.clone(), rig.lines.clone());
        StateOptions {
            now: Arc::new(move || now.load(Ordering::SeqCst)),
            mono: Arc::new(move || *mono.lock().unwrap()),
            log: Arc::new(move |line: &str| lines.lock().unwrap().push(line.to_string())),
            pid,
            process_start: process_start.map(str::to_string),
            refresh: Duration::from_secs(3600),
            close_wait: Duration::from_secs(5),
            euid: crate::os::euid(),
        }
    }

    fn rig(at: &str) -> Rig {
        Rig { now: Arc::new(AtomicI64::new(epoch_from_iso(at).unwrap())), mono: Arc::new(Mutex::new(0.0)), lines: Arc::default() }
    }

    fn text_of(data: &Path) -> String {
        std::fs::read_to_string(data.join("pair-state").join(format!("{PAIR_ID}.json"))).unwrap()
    }

    fn fields(value: &Value) -> Update {
        let mut u = Update::default();
        let Value::Object(items) = value else { panic!("fields is not an object") };
        for (key, v) in items {
            let text = || match v {
                Value::Str(t) => Some(t.clone()),
                _ => None,
            };
            match key.as_str() {
                "dialed" => u.dialed = Some(text()),
                "server_identity" => u.server_identity = text(),
                "registration" => u.registration = text(),
                "reason" => u.reason = Some(text()),
                "reject_verified" => {
                    u.reject_verified = Some(match v {
                        Value::Bool(b) => Some(*b),
                        _ => None,
                    })
                }
                other => panic!("the vector sets {other}"),
            }
        }
        u
    }

    /// 벡터의 run 하나를 쓰는 쪽에 준다 — 단계마다 파일 글을 모은다
    fn play(rig: &Rig, data: &Path, run: &Value) -> Vec<String> {
        let pid = run.get("pid").and_then(Value::as_py_int).unwrap() as i64;
        let process_start = run.get("process_start").and_then(Value::as_str);
        rig.now.store(epoch_from_iso(s(run, "created_at")).unwrap(), Ordering::SeqCst);
        let w = PairStateWriter::new(data, PAIR_ID, options(rig, pid, process_start));
        let Some(Value::Array(steps)) = run.get("steps") else { panic!("no steps") };
        let mut files = Vec::new();
        for step in steps {
            rig.now.store(epoch_from_iso(s(step, "at")).unwrap(), Ordering::SeqCst);
            match s(step, "op") {
                "start" => w.start(false),
                "update" => w.update(fields(step.get("fields").unwrap())),
                "session" => w.set_session(Some(s(step, "id"))),
                "registered" => w.registered(),
                "terminal" => w.terminal(s(step, "reason")),
                "close" => w.close(step.get("code").and_then(Value::as_py_int).unwrap() as i64, s(step, "reason")),
                other => panic!("op {other}"),
            }
            if s(step, "op") != "close" {
                w.tick();
            }
            files.push(text_of(data));
        }
        files
    }

    #[test]
    fn rp19_the_state_vector_is_what_the_rust_writer_writes() {
        let doc = vector();
        let state = doc.get("state").unwrap();
        let Some(Value::Array(runs)) = state.get("runs") else { panic!("no runs") };
        assert_eq!(runs.len(), 2);
        let data = scratch("rp19").join("data");
        let r = rig("2026-01-05T10:00:00Z");
        for run in runs {
            let got = play(&r, &data, run);
            let Some(Value::Array(steps)) = run.get("steps") else { panic!() };
            assert_eq!(got.len(), steps.len());
            for (text, step) in got.iter().zip(steps) {
                assert_eq!(text, s(step, "file"), "{} at {}", s(step, "op"), s(step, "at"));
            }
        }
        assert!(r.lines.lock().unwrap().is_empty(), "{:?}", r.lines.lock().unwrap());
    }

    #[test]
    fn rp19_b_the_thread_writes_a_changed_value_at_once() {
        let data = scratch("rp19b").join("data");
        let r = rig("2026-01-05T10:00:00Z");
        let w = PairStateWriter::new(&data, PAIR_ID, options(&r, 7, None));
        w.start(true);
        w.update(Update { server_identity: Some("verified".into()), ..Update::default() });
        let mut seen = false;
        for _ in 0..500 {
            if text_of(&data).contains("\"server_identity\":\"verified\"") {
                seen = true;
                break;
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        w.close(0, "stopped");
        assert!(seen, "the thread did not write the change");
        assert!(text_of(&data).contains("\"exited\":{"));
    }

    #[test]
    fn rp20_writes_the_verified_registered_state_for_the_python_reader() {
        // 환경 변수가 있으면 Python 시험(`tests/test_rust_pairing_m13.py`)이 그 폴더를 읽는다
        let data = match std::env::var("RCM_M13_RP20_OUT") {
            Ok(dir) if !dir.is_empty() => PathBuf::from(dir),
            _ => scratch("rp20").join("data"),
        };
        let r = rig("2026-01-05T10:00:00Z");
        let w = PairStateWriter::new(&data, PAIR_ID, options(&r, 4242, Some("linux:123456")));
        w.start(false);
        w.update(Update { dialed: Some(Some("http://192.0.2.10:8787".into())), server_identity: Some("verified".into()), ..Update::default() });
        w.set_session(Some("11223344556677889900aabbccddeeff"));
        w.registered();
        w.tick();
        let text = text_of(&data);
        assert!(text.contains("\"registration\":\"registered\"") && text.contains("\"server_identity\":\"verified\""), "{text}");
    }

    #[cfg(unix)]
    #[test]
    fn rp21_a_new_folder_is_0700_and_the_file_0600_even_with_umask_022() {
        let data = scratch("rp21").join("data");
        let r = rig("2026-01-05T10:00:00Z");
        let before = unsafe { libc::umask(0o022) };
        let w = PairStateWriter::new(&data, PAIR_ID, options(&r, 1, None));
        w.start(false);
        unsafe { libc::umask(before) };
        let folder = std::fs::metadata(data.join("pair-state")).unwrap();
        let file = std::fs::metadata(data.join("pair-state").join(format!("{PAIR_ID}.json"))).unwrap();
        assert_eq!(folder.permissions().mode() & 0o777, 0o700);
        assert_eq!(file.permissions().mode() & 0o777, 0o600);
        assert_eq!(file.uid(), unsafe { libc::geteuid() });
    }

    #[cfg(unix)]
    #[test]
    fn rp22_a_link_in_place_of_the_folder_is_not_written_through() {
        let base = scratch("rp22");
        let data = base.join("data");
        let elsewhere = base.join("elsewhere");
        std::fs::create_dir_all(&data).unwrap();
        std::fs::create_dir_all(&elsewhere).unwrap();
        std::fs::set_permissions(&elsewhere, std::fs::Permissions::from_mode(0o700)).unwrap();
        std::os::unix::fs::symlink(&elsewhere, data.join("pair-state")).unwrap();
        let before = std::fs::read_dir(&elsewhere).unwrap().count();
        let r = rig("2026-01-05T10:00:00Z");
        let w = PairStateWriter::new(&data, PAIR_ID, options(&r, 1, None));
        w.start(false);
        w.tick();
        w.close(0, "stopped");
        assert_eq!(std::fs::read_dir(&elsewhere).unwrap().count(), before);
        let said = r.lines.lock().unwrap().join("\n");
        assert!(said.contains("cannot write the pairing state file in") && said.contains("link"), "{said}");
    }

    #[test]
    fn rp23_a_new_process_keeps_last_terminal_until_its_registration() {
        let data = scratch("rp23").join("data");
        let r = rig("2026-01-05T10:00:00Z");
        let first = PairStateWriter::new(&data, PAIR_ID, options(&r, 100, Some("linux:1")));
        first.start(false);
        first.registered();
        r.now.store(epoch_from_iso("2026-01-05T10:02:00Z").unwrap(), Ordering::SeqCst);
        first.terminal("token_rejected");
        first.close(0, "token_rejected");
        let terminal_of = |text: &str| {
            let doc = crate::outbox::json::parse(text.trim()).unwrap();
            doc.get("last_terminal").cloned().unwrap()
        };
        let stopped = terminal_of(&text_of(&data));
        assert_ne!(stopped, Value::Null);
        assert_eq!(stopped.get("at").and_then(Value::as_str), Some("2026-01-05T10:02:00Z"));
        assert_eq!(stopped.get("pid").and_then(Value::as_py_int), Some(100));
        let second = PairStateWriter::new(&data, PAIR_ID, options(&r, 200, None));
        second.start(false);
        assert_eq!(terminal_of(&text_of(&data)), stopped, "kept at start");
        second.update(Update { server_identity: Some("verified".into()), ..Update::default() });
        second.tick();
        assert_eq!(terminal_of(&text_of(&data)), stopped, "kept until the registration");
        second.registered();
        second.tick();
        assert_eq!(terminal_of(&text_of(&data)), Value::Null);
        let doc = crate::outbox::json::parse(text_of(&data).trim()).unwrap();
        assert_eq!(doc.get("exited"), Some(&Value::Null), "a new process starts with exited null");
    }

    #[test]
    fn rp24_a_failure_before_the_rename_leaves_the_previous_bytes() {
        let data = scratch("rp24").join("data");
        let r = rig("2026-01-05T10:00:00Z");
        let w = PairStateWriter::new(&data, PAIR_ID, options(&r, 1, None));
        w.start(false);
        let before = text_of(&data);
        r.now.store(epoch_from_iso("2026-01-05T10:05:00Z").unwrap(), Ordering::SeqCst);
        w.update(Update { server_identity: Some("verified".into()), ..Update::default() });
        w.fail_before_rename(1);
        w.tick();
        assert_eq!(text_of(&data), before);
        let leftovers: Vec<_> = std::fs::read_dir(data.join("pair-state")).unwrap().map(|e| e.unwrap().file_name()).collect();
        assert_eq!(leftovers.len(), 1, "a half-written temporary file stayed: {leftovers:?}");
        w.tick();
        assert!(text_of(&data).contains("verified"));
    }

    #[test]
    fn rp24_b_the_failure_line_is_said_once_every_600_seconds() {
        let data = scratch("rp24b").join("data");
        let r = rig("2026-01-05T10:00:00Z");
        let w = PairStateWriter::new(&data, PAIR_ID, options(&r, 1, None));
        w.start(false);
        w.fail_before_rename(100);
        let lines = || r.lines.lock().unwrap().len();
        w.tick();
        assert_eq!(lines(), 1);
        *r.mono.lock().unwrap() = 599.0;
        w.tick();
        assert_eq!(lines(), 1);
        *r.mono.lock().unwrap() = 600.0;
        w.tick();
        assert_eq!(lines(), 2);
        assert!(r.lines.lock().unwrap()[0].starts_with("cannot write the pairing state file in "));
    }

    #[cfg(unix)]
    #[test]
    fn rp23_b_a_hand_edited_file_is_read_like_python_reads_it() {
        // RP23 — `v` 는 `!= 1` 로 본다(1.0 · true 도 받는다), 같은 키는 뒤의 값, 알려진 reason 의
        // `last_terminal` 만 옮긴다. 행은 Python 이 쓴 벡터의 `state_read`
        let doc = vector();
        let Some(Value::Array(rows)) = doc.get("state_read") else { panic!("no state_read rows") };
        assert!(rows.len() >= 14);
        let r = rig("2026-01-05T10:10:00Z");
        for (i, row) in rows.iter().enumerate() {
            let id = s(row, "id");
            let data = scratch(&format!("rp23b{i}")).join("data");
            let folder = data.join("pair-state");
            std::fs::DirBuilder::new().recursive(true).mode(0o700).create(&folder).unwrap();
            let file = folder.join(format!("{PAIR_ID}.json"));
            std::fs::write(&file, s(row, "text")).unwrap();
            std::fs::set_permissions(&file, std::fs::Permissions::from_mode(0o600)).unwrap();
            let euid = unsafe { libc::geteuid() };
            let status = match read_pair_state(&data, PAIR_ID, euid) {
                ReadState::Ok(_) => "ok",
                ReadState::Unreadable => "unreadable",
                ReadState::Missing => "missing",
            };
            assert_eq!(status, s(row, "want_status"), "{id}");
            let w = PairStateWriter::new(&data, PAIR_ID, options(&r, 7, None));
            w.start(false);
            let written = crate::outbox::json::parse(text_of(&data).trim()).unwrap();
            let want = row.get("want_last_terminal").unwrap();
            assert_eq!(written.get("last_terminal").unwrap(), want, "{id}");
        }
    }

    #[test]
    fn rp24_c_close_stops_waiting_for_a_hung_writer_thread() {
        // RP24 — Python 은 `join(timeout=5)` 이다. 막힌 디스크에서 쓰기가 서 있어도 `close` 는 시간을
        // 넘기면 기다리지 않고 `exited` 를 쓰러 간다. 시계를 만지지 않는다: 막는 문은 시험이 열고,
        // 포기했는지는 표지로 본다(느린 기계에서도 같은 답)
        let data = scratch("rp24c").join("data");
        let r = rig("2026-01-05T10:00:00Z");
        let mut opts = options(&r, 1, None);
        opts.close_wait = Duration::from_millis(20);
        let w = PairStateWriter::new(&data, PAIR_ID, opts);
        w.start(true);
        let gate: HangGate = Arc::new((Mutex::new(false), Condvar::new()));
        w.hang_next_write(gate.clone());
        w.update(Update { server_identity: Some("verified".into()), ..Update::default() });
        let spin = |what: &dyn Fn() -> bool, tries: u32| {
            for _ in 0..tries {
                if what() {
                    return true;
                }
                std::thread::sleep(Duration::from_millis(1));
            }
            false
        };
        assert!(spin(&|| w.hanging(), 20_000), "the writer thread never reached the gate");
        let closing = {
            let w = w.clone();
            std::thread::spawn(move || w.close(0, "stopped"))
        };
        let gave_up = spin(&|| w.gave_up(), 3_000);
        // 정확히: 서 있는 쓰기가 `write_lock` 을 쥐고 있고, `close` 의 `exited` 는 아직 파일에 없다
        let held = w.write_lock_held();
        let early = text_of(&data).contains("\"exited\":{");
        {
            // 빨간 때에도 멈추지 않도록 문은 어느 쪽이든 연다
            *lock(&gate.0) = true;
            gate.1.notify_all();
        }
        closing.join().unwrap();
        assert!(gave_up, "close waited for the hung writer thread");
        assert!(held, "a stuck write must hold write_lock while close has given up waiting");
        assert!(!early, "exited cannot be written while the stuck write holds the lock");
        assert!(text_of(&data).contains("\"exited\":{"));
    }

    #[test]
    fn rp43_release_writes_exited_once_before_the_exec_and_stops_the_thread() {
        // RP43 · M13 PR2 — exec 로 다시 실행하기 전에 `exited` 가 한 번 적히고 쓰는 스레드가 멈춘다
        let data = scratch("rp43").join("data");
        let r = rig("2026-01-05T10:00:00Z");
        let w = PairStateWriter::new(&data, PAIR_ID, options(&r, 1, None));
        w.start(true);
        assert!(!text_of(&data).contains("\"exited\":{"));
        w.release(0, "stopped");
        let text = text_of(&data);
        assert!(text.contains("\"exited\":{\"at\":"), "{text}");
        assert!(text.contains("\"code\":0") && text.contains("\"reason\":\"stopped\""), "{text}");
        assert!(w.thread_done(), "the writer thread kept running after release");
    }

    #[test]
    fn rp43_b_a_second_close_after_a_failed_exec_keeps_the_first_exited() {
        // 리뷰 4 LOW 4 — exec 가 돌아와 `main` 이 다시 닫아도 `exited` 는 처음 한 번의 것이다
        let data = scratch("rp43b").join("data");
        let r = rig("2026-01-05T10:00:00Z");
        let w = PairStateWriter::new(&data, PAIR_ID, options(&r, 1, None));
        w.start(true);
        w.release(0, "stopped");
        w.close(1, "failed");
        let text = text_of(&data);
        assert!(text.contains("\"code\":0") && text.contains("\"reason\":\"stopped\""), "{text}");
        assert!(!text.contains("\"reason\":\"failed\""), "{text}");
    }

    #[test]
    fn rp19_c_the_time_text_is_the_civil_time_in_utc() {
        for text in ["1970-01-01T00:00:00Z", "2026-01-05T10:00:00Z", "2024-02-29T23:59:59Z", "2100-03-01T00:00:00Z", "1969-12-31T23:59:59Z"] {
            let secs = epoch_from_iso(text).unwrap();
            assert_eq!(iso_from_epoch(secs), text);
        }
        assert_eq!(epoch_from_iso("1970-01-02T00:00:00Z"), Some(86400));
        assert_eq!(epoch_from_iso("2026-13-01T00:00:00Z"), None);
        assert_eq!(epoch_from_iso("nonsense"), None);
    }
}
