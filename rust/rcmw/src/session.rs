//! 세션 폴더(M5u PR3 · RW1 · RW2 · RW3 · RW31, 정본은 Python `remote_worker.py` 의 `owner_of` ·
//! `try_lock` · `judge_orphan` · `DeadSession` · `sweep_sessions` · `RemoteWorker.prepare_sessions` ·
//! `_settle_reported` · `_drop_own_session` · `_write_claim` · `_write_proc` · `_save_json` ·
//! `_dir_not_synced` · `_forget_job_dir` · `mark_ok` · `dead_queues` · `_set_aside`).
//!
//! `<data>/worker-sessions/<S>/` — `lock`(살아 있는 동안 `flock`), `owner.json`(주인), `ok_at.json`,
//! `jobs/<id>/claim.json` · `proc.json` · `outbox.json` · `stream.log`. 락은 `flock(LOCK_EX | LOCK_NB)`
//! 다 — POSIX `fcntl` 레코드 락이면 Python 의 `flock` 과 서로 안 보여 산 세션을 죽은 것으로 읽는다
//! (RW2, m5u F19). 죽은 세션 D 의 폴더를 잠글 수 있으면 D 는 죽었다. 주인(`owner.json`)이 다른
//! 폴더는 잠가 보지도 지우지도 않는다(결정 325). Rust 는 `server = "auto"` 를 받지 않으므로(결정 379)
//! 주인 해시는 늘 명시 URL 로 계산한다 — Python `auto` 워커의 폴더는 남의 폴더다(m5u F20).

use std::collections::BTreeSet;
use std::io;
#[cfg(unix)]
use std::fs::OpenOptions;
#[cfg(unix)]
use std::os::fd::{AsRawFd, OwnedFd};
#[cfg(unix)]
use std::os::unix::fs::OpenOptionsExt;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Mutex};
use std::time::Duration;

use crate::ident;
use crate::outbox::json::{self, Value};
use crate::outbox::{self, JobOutbox, OUTBOX_FILE, STREAM_FILE};

pub const SESSIONS_DIR: &str = "worker-sessions";
/// 등록 본문의 `previous_sessions` · `unverified_sessions` 한 목록의 최대 수 — 서버의 상한과 같다
pub const SESSION_LIST_MAX: usize = 64;
/// 오래된 세션 폴더를 지우는 나이(일)
pub const WORKSPACE_KEEP_DAYS: u64 = 7;
/// 그룹을 SIGKILL 한 뒤 사라지기를 기다리는 시간(초)
const GONE_WAIT_SECONDS: f64 = 2.0;

/// 죽은 세션 잡 하나의 판정(Python `CONFIRMED` · `UNKNOWN`)
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Verdict {
    /// 그룹이 없다(띄운 적 없음 · 거둠 · 다른 프로세스)
    Confirmed,
    /// 신원을 확인할 수 없다 — 신호를 보내지 않는다
    Unknown,
}

impl Verdict {
    pub fn as_str(self) -> &'static str {
        match self {
            Verdict::Confirmed => "confirmed",
            Verdict::Unknown => "unknown",
        }
    }
}

type LogFn = Arc<dyn Fn(&str) + Send + Sync>;

// ── sha256(owner.json) ───────────────────────────────────────────────────────

const K: [u32; 64] = [
    0x428a2f98, 0x71374491, 0xb5c0fbcf, 0xe9b5dba5, 0x3956c25b, 0x59f111f1, 0x923f82a4, 0xab1c5ed5,
    0xd807aa98, 0x12835b01, 0x243185be, 0x550c7dc3, 0x72be5d74, 0x80deb1fe, 0x9bdc06a7, 0xc19bf174,
    0xe49b69c1, 0xefbe4786, 0x0fc19dc6, 0x240ca1cc, 0x2de92c6f, 0x4a7484aa, 0x5cb0a9dc, 0x76f988da,
    0x983e5152, 0xa831c66d, 0xb00327c8, 0xbf597fc7, 0xc6e00bf3, 0xd5a79147, 0x06ca6351, 0x14292967,
    0x27b70a85, 0x2e1b2138, 0x4d2c6dfc, 0x53380d13, 0x650a7354, 0x766a0abb, 0x81c2c92e, 0x92722c85,
    0xa2bfe8a1, 0xa81a664b, 0xc24b8b70, 0xc76c51a3, 0xd192e819, 0xd6990624, 0xf40e3585, 0x106aa070,
    0x19a4c116, 0x1e376c08, 0x2748774c, 0x34b0bcb5, 0x391c0cb3, 0x4ed8aa4a, 0x5b9cca4f, 0x682e6ff3,
    0x748f82ee, 0x78a5636f, 0x84c87814, 0x8cc70208, 0x90befffa, 0xa4506ceb, 0xbef9a3f7, 0xc67178f2,
];

/// sha256 의 16진(소문자) — `hashlib.sha256(data).hexdigest()`
pub fn sha256_hex(data: &[u8]) -> String {
    let mut h: [u32; 8] = [
        0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19,
    ];
    let mut msg = data.to_vec();
    let bits = (data.len() as u64).wrapping_mul(8);
    msg.push(0x80);
    while msg.len() % 64 != 56 {
        msg.push(0);
    }
    msg.extend_from_slice(&bits.to_be_bytes());
    for block in msg.chunks(64) {
        let mut w = [0u32; 64];
        for (i, word) in block.chunks(4).enumerate() {
            w[i] = u32::from_be_bytes([word[0], word[1], word[2], word[3]]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);
        }
        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh] = h;
        for i in 0..64 {
            let s1 = e.rotate_right(6) ^ e.rotate_right(11) ^ e.rotate_right(25);
            let ch = (e & f) ^ (!e & g);
            let t1 = hh.wrapping_add(s1).wrapping_add(ch).wrapping_add(K[i]).wrapping_add(w[i]);
            let s0 = a.rotate_right(2) ^ a.rotate_right(13) ^ a.rotate_right(22);
            let maj = (a & b) ^ (a & c) ^ (b & c);
            let t2 = s0.wrapping_add(maj);
            hh = g;
            g = f;
            f = e;
            e = d.wrapping_add(t1);
            d = c;
            c = b;
            b = a;
            a = t1.wrapping_add(t2);
        }
        for (slot, v) in h.iter_mut().zip([a, b, c, d, e, f, g, hh]) {
            *slot = slot.wrapping_add(v);
        }
    }
    h.iter().map(|x| format!("{x:08x}")).collect()
}

/// Python `str.strip()` — 유니코드 공백과 `\x1c`~`\x1f`
fn py_strip(s: &str) -> &str {
    s.trim_matches(|c: char| c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c))
}

/// Python `owner_of`: `{"server_sha256": sha256("<server, 앞뒤 공백 · 끝의 / 뺌>\n<server_name>"),
/// "token_name": …}`. 토큰 값은 적지 않는다(결정 325)
pub fn owner_of(server: &str, server_name: &str, token_name: &str) -> Value {
    let key = format!("{}\n{server_name}", py_strip(server).trim_end_matches('/'));
    json::object(vec![
        ("server_sha256", Value::Str(sha256_hex(key.as_bytes()))),
        ("token_name", Value::Str(token_name.to_string())),
    ])
}

/// 새 폴더에 쓰는 주인(첫째)과 제 것으로 받아들이는 주인들(M13 PR3, 결정 691). 주인은 설정의 글
/// (`configured`, 찾은 서버면 `auto`)로 센다. 설정이 `auto` 가 아니면 지금 붙은 주소(`server`)로 센
/// 폴더도 받는다 — 옮긴 서버로 시작한 앞 프로세스가 남긴 것이다. Python `owner_of` ·
/// `owner_alternates` 와 같고 `tests/vectors/pairing/owner.json` 이 두 쪽을 묶는다
pub fn owners_for(configured: &str, server: &str, server_name: &str, token_name: &str) -> (Value, Vec<Value>) {
    let configured = if py_strip(configured).is_empty() { "auto" } else { configured }; // mutcheck: rs-owner-ignores-configured-text
    let primary = owner_of(configured, server_name, token_name);
    if py_strip(configured) == "auto" {
        return (primary, Vec::new());
    }
    let other = owner_of(server, server_name, token_name);
    let alts = if other.same(&primary) { Vec::new() } else { vec![other] }; // mutcheck: rs-owner-only-the-config-text
    (primary, alts)
}

/// 세션 잠금을 쥔 것 — 놓으면(닫으면) 풀린다. POSIX 는 fd, Windows 는 잠금 바이트를 쥔 파일이다
#[cfg(unix)]
pub type SessionLock = OwnedFd;
#[cfg(windows)]
pub type SessionLock = std::fs::File;

/// 프로세스 번호의 형 — POSIX `pid_t`(i32), Windows 에는 이 이름이 없어 같은 폭으로 둔다
#[cfg(unix)]
type PidT = libc::pid_t;
#[cfg(windows)]
type PidT = i32;

// ── 락 ───────────────────────────────────────────────────────────────────────

/// Python `try_lock`: `flock(LOCK_EX | LOCK_NB)` 로 잠가 본다. 잠그면 fd(놓으면 풀린다), 누가 쥐고
/// 있거나 판정할 수 없으면 None. fd 는 close-on-exec 다 — 잡의 자손이 락을 물려받아 영영 「산
/// 세션」으로 남지 않는다(RW2 b)
#[cfg(unix)]
pub fn try_lock(path: &Path) -> Option<SessionLock> {
    // Python `os.open(path, O_RDWR | O_CREAT, 0o600)` — 모드는 새로 만들 때만. std 는 O_CLOEXEC 를 단다
    let file = OpenOptions::new().read(true).write(true).create(true).truncate(false).mode(0o600).open(path).ok()?;
    let fd = OwnedFd::from(file);
    // EWOULDBLOCK 은 산 세션이다. 그 밖의 오류(네트워크 파일 시스템 등)는 판정할 수 없다 — 둘 다 None
    if unsafe { libc::flock(fd.as_raw_fd(), libc::LOCK_EX | libc::LOCK_NB) } != 0 {
        return None;
    }
    Some(fd)
}

/// Windows: 잠금은 데이터 밖의 한 바이트(`os::LOCK_BYTE_OFFSET`)다 — Python 워커도 같은 자리를 잠그므로
/// 서로 「쥠」으로 본다(WM78). 파일 핸들은 상속되지 않는다(잡의 자손이 잠금을 물려받지 않는다)
#[cfg(windows)]
pub fn try_lock(path: &Path) -> Option<SessionLock> {
    let file = crate::os::open_private(
        path,
        &crate::os::PrivateOpen { read: true, write: true, mode: 0o600, ..crate::os::PrivateOpen::default() },
    )
    .ok()?;
    crate::os::try_lock(&file).ok()?.then_some(file)
}

// ── 고아 판정 ────────────────────────────────────────────────────────────────

/// Python 의 예외 클래스 이름(로그 줄에 쓴다, 결정 376)
fn class_of(e: &io::Error) -> &'static str {
    crate::runner::error_class(e.raw_os_error())
}

/// 그룹에 신호를 보낸다(`libc::killpg`). `judge_orphan` 과 `SessionDir::prepare` 가 이 이름을
/// `judge_orphan_with` 의 `send_group` 으로 넘긴다 — 시험은 그 자리에 EPERM 을 준다(M5x 결정 433)
#[cfg(windows)]
fn killpg_send(pgid: i64, sig: i32) -> io::Result<()> {
    // Windows 의 그룹은 Job Object 다 — 죽은 rcmw 의 Job 은 핸들이 닫히며 이미 끝났다. 남은 리더가 있으면
    // 그 프로세스를 pid 로 끝낸다(`os::send_group`)
    crate::os::send_group(pgid, sig)
}

#[cfg(unix)]
fn killpg_send(pgid: i64, sig: i32) -> io::Result<()> {
    if unsafe { libc::killpg(pgid as libc::pid_t, sig) } == 0 {
        Ok(())
    } else {
        Err(io::Error::last_os_error())
    }
}

/// Python `_gone_within`: `seconds` 안에 리더 pid 와 그룹(pgid)이 둘 다 ESRCH 가 되면 참(M5x 결정
/// 430). 첫 검사는 잠들기 전에 한다 — 이미 없으면 잠들지 않고 바로 참이고, `seconds` 가 0 이면 한
/// 번만 본다(§4.2). 그래서 2 초를 다 쓰는 것은 그룹이 남는 잡뿐이다
fn gone_within(pgid: i64, seconds: f64) -> bool {
    let until = std::time::Instant::now() + Duration::from_secs_f64(seconds.max(0.0)); // mutcheck: rs-gone-within-sleeps-first
    loop {
        if !ident::pid_alive(pgid) && !ident::group_alive(pgid) {
            return true;
        }
        let now = std::time::Instant::now();
        if now >= until {
            return false;
        }
        std::thread::sleep((until - now).min(Duration::from_millis(50)));
    }
}

/// Python `_GoneBudget`: 등록 전 판정 한 번이 나눠 쓰는 기다림 몫(M5x 결정 446, §4.11). 「모름」 죽은
/// 세션은 7 일까지 남아 시작마다 다시 판정되므로, 잡마다 2 초를 쓰면 등록이 그룹이 남는 잡 수만큼
/// 끝없이 늦어진다. `wait` 는 남은 몫만큼 `gone_within` 을 부르고 쓴 시간을 몫에서 뺀다. 몫이 0 이면
/// 한 번만 본다. prepare 는 한 스레드에서 돌므로 `Cell` 이면 된다
struct GoneBudget {
    left: std::cell::Cell<f64>,
}

impl GoneBudget {
    fn new(seconds: f64) -> GoneBudget {
        GoneBudget { left: std::cell::Cell::new(seconds.max(0.0)) }
    }

    fn wait(&self, pgid: i64) -> bool {
        let began = std::time::Instant::now();
        let gone = gone_within(pgid, self.left.get());
        self.left.set((self.left.get() - began.elapsed().as_secs_f64()).max(0.0));
        gone
    }
}

/// Python `judge_orphan`: 죽은 세션의 잡 하나를 판정한다(m5tb §4.4 step 6). 같은 그룹일 때만 신호를
/// 보낸다 — SIGTERM, `grace_seconds` 뒤 SIGKILL, 2초 안에 사라졌으면 확인됨. 재확인이 부르는
/// 자리라 기다림 몫은 늘 새 2 초다(M5x 결정 446)
pub fn judge_orphan(job_dir: &Path, grace_seconds: f64, log: &dyn Fn(&str)) -> Verdict {
    judge_orphan_with(
        job_dir,
        grace_seconds,
        log,
        &ident::process_start,
        &killpg_send,
        &GoneBudget::new(GONE_WAIT_SECONDS),
    )
}

/// `judge_orphan` 의 몸. `start_of` 는 지금 그 pid 의 시작 문자열을 읽는다(`ident::process_start`).
/// 시험은 산 pid 에서 `ps` 가 실패한 경우를 이 자리로 준다. `send_group` 은 그룹에 SIGTERM 을
/// 보낸다(`killpg_send`) — 시험은 EPERM 을 준다. 방금 끝난 그룹을 「모름」으로 읽지 않도록 세 창에서
/// `budget` 으로 기다린다(M5x 결정 429 · 430 · 445)
fn judge_orphan_with(
    job_dir: &Path,
    grace_seconds: f64,
    log: &dyn Fn(&str),
    start_of: &dyn Fn(i64) -> Option<String>,
    send_group: &dyn Fn(i64, i32) -> io::Result<()>,
    budget: &GoneBudget,
) -> Verdict {
    let name = job_dir.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
    let bytes = match std::fs::read(job_dir.join("proc.json")) {
        Ok(b) => b,
        // Popen 직전 확인 전에 죽었다 — 띄운 적 없음(결정 333)
        Err(e) if e.kind() == io::ErrorKind::NotFound => return Verdict::Confirmed,
        Err(e) => {
            // 있는데 못 읽는다 — 띄웠는지 모른다. 없음과 섞으면 도는 그룹이 사라졌다고 읽는다
            log(&format!("orphan #{name}: cannot read proc.json ({}) — not touching it", class_of(&e)));
            return Verdict::Unknown; // mutcheck: rs-orphan-unreadable-proc-confirmed
        }
    };
    let proc = String::from_utf8(bytes).ok().and_then(|t| json::parse(&t));
    if !proc.as_ref().is_some_and(Value::is_object) { // mutcheck: rs-orphan-broken-proc-confirmed
        log(&format!("orphan #{name}: proc.json is not a record — not touching it"));
        return Verdict::Unknown;
    }
    let proc = proc.expect("checked above");
    let Some(pgid) = proc.get("pgid").and_then(Value::as_strict_int) else {
        return Verdict::Unknown; // 띄우는 순간 죽었을 수 있다
    };
    if pgid <= 1 || PidT::try_from(pgid).is_err() {
        return Verdict::Unknown;
    }
    let pgid = pgid as i64;
    let recorded = proc.get("start").cloned().unwrap_or(Value::Null);
    if !ident::pid_alive(pgid) {
        // 창 (c): 리더는 거둬졌고 좀비 · 끝나 가는 멤버만 남았을 수 있다 — macOS 는 좀비만 든 그룹에
        // `killpg(pgid, 0)` 이 EPERM 이라 산 것으로 읽힌다. 몫에서 기다린 뒤 그룹으로 판정한다
        // (M5x 결정 445). 결과는 버린다 — 증거는 아래 줄 그대로다
        budget.wait(pgid); // mutcheck: rs-orphan-leaderless-group-not-waited
        if ident::group_alive(pgid) { // mutcheck: rs-m5tb-leaderless-group-confirmed
            log(&format!("orphan #{name}: leader gone but its group is alive — not touching it"));
            return Verdict::Unknown; // 리더만 죽고 멤버가 산다(m5tb F59 · W13)
        }
        return Verdict::Confirmed;
    }
    let now = start_of(pgid); // mutcheck: rs-orphan-ps-failure-same-process
    let now_valid = now.as_ref().is_some_and(|s| ident::start_valid(&Value::Str(s.clone())));
    if !(ident::start_valid(&recorded) && now_valid) {
        // 창 (a): 신원을 읽는 사이 리더가 끝나 거둬졌으면 창 (c) 와 같이 기다린 뒤 그룹으로 판정한다
        // (M5x 결정 429). 리더가 살아 있으면(`ps` 실패 · 시한 초과) 기다리지 않고 모름이다(RL31 (a))
        if !ident::pid_alive(pgid) { // mutcheck: rs-orphan-exited-before-ps-unknown
            budget.wait(pgid); // mutcheck: rs-orphan-exited-before-ps-not-waited
            if !ident::group_alive(pgid) { // mutcheck: rs-orphan-exited-before-ps-ignores-group
                return Verdict::Confirmed;
            }
        }
        log(&format!("orphan #{name}: cannot verify process {pgid} — not touching it"));
        return Verdict::Unknown;
    }
    if recorded.as_str() != now.as_deref() { // mutcheck: rs-orphan-kill-no-lstart
        return Verdict::Confirmed; // pid 가 재사용됐다 — 원래 그룹은 없다. 손대지 않는다
    }
    #[cfg(unix)]
    let pg = pgid as libc::pid_t;
    if let Err(e) = send_group(pgid, libc::SIGTERM) {
        return match e.raw_os_error() {
            Some(libc::ESRCH) => Verdict::Confirmed,
            Some(libc::EPERM) => {
                // 창 (b): 거두지 않은 좀비 리더만 남은 그룹(macOS 의 EPERM)이거나 진짜 권한 오류다.
                // pid 와 그룹이 몫 안에 둘 다 사라지면 확인됨, 남으면 모름이다(M5x 결정 430)
                let gone = budget.wait(pgid); // mutcheck: rs-orphan-zombie-leader-unknown
                if gone { // mutcheck: rs-orphan-eperm-confirmed-without-gone
                    return Verdict::Confirmed;
                }
                log(&format!("orphan #{name}: cannot signal process group {pgid} — not touching it"));
                Verdict::Unknown
            }
            _ => Verdict::Unknown,
        };
    }
    let wait_gone = |seconds: f64| {
        let until = std::time::Instant::now() + Duration::from_secs_f64(seconds.max(0.0));
        while ident::group_alive(pgid) && std::time::Instant::now() < until {
            std::thread::sleep(Duration::from_millis(50));
        }
    };
    wait_gone(grace_seconds);
    if ident::group_alive(pgid) {
        #[cfg(unix)]
        unsafe { libc::killpg(pg, libc::SIGKILL) }; // mutcheck: rs-orphan-term-ignoring-group-left
    }
    wait_gone(GONE_WAIT_SECONDS);
    let alive = ident::group_alive(pgid);
    log(&format!(
        "orphan #{name}: stopped process group {pgid}{}",
        if alive { " (still there)" } else { "" }
    ));
    if alive { Verdict::Unknown } else { Verdict::Confirmed }
}

// ── 시각 ─────────────────────────────────────────────────────────────────────

/// 1970-01-01 부터 센 날 → (년, 월, 일)(그레고리력)
fn civil(days: i64) -> (i64, u32, u32) {
    let z = days + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    (yoe + era * 400 + i64::from(m <= 2), m, d)
}

/// (년, 월, 일) → 1970-01-01 부터 센 날
fn days_from_civil(y: i64, m: u32, d: u32) -> i64 {
    let y = if m <= 2 { y - 1 } else { y };
    let era = y.div_euclid(400);
    let yoe = y.rem_euclid(400);
    let m = i64::from(m);
    let doy = (153 * (if m > 2 { m - 3 } else { m + 9 }) + 2) / 5 + i64::from(d) - 1;
    let doe = yoe * 365 + yoe / 4 - yoe / 100 + doy;
    era * 146_097 + doe - 719_468
}

/// Python `datetime.fromtimestamp(epoch, UTC).isoformat()` — 마이크로초가 0 이면 소수부가 없다
pub fn iso_exact(epoch: f64) -> String {
    let mut secs = epoch.trunc();
    let mut us = ((epoch - secs) * 1e6).round_ties_even();
    if us >= 1e6 {
        secs += 1.0;
        us -= 1e6;
    } else if us < 0.0 {
        secs -= 1.0;
        us += 1e6;
    }
    let secs = secs as i64;
    let (y, mo, d) = civil(secs.div_euclid(86_400));
    let rem = secs.rem_euclid(86_400);
    let (h, mi, s) = (rem / 3600, rem % 3600 / 60, rem % 60);
    let frac = if us as i64 == 0 { String::new() } else { format!(".{:06}", us as i64) };
    format!("{y:04}-{mo:02}-{d:02}T{h:02}:{mi:02}:{s:02}{frac}+00:00")
}

/// Python `datetime.fromisoformat(wall.replace("Z", "+00:00")).timestamp()` 의 꼴들 —
/// `YYYY-MM-DD[T ]HH:MM[:SS[.f…]][Z|±HH[[:]MM[[:]SS]]]`. 오프셋이 없으면 이 머신의 지역 시각이다.
/// Python 이 거절하는 글(없는 날짜 · 군더더기 · 24시간 오프셋)은 None 이다 — 받는 꼴이 Python 보다
/// 좁을 수는 있어도(그러면 lock 의 mtime 으로 물러난다) 넓지는 않다
pub fn parse_iso(text: &str) -> Option<f64> {
    let text = text.replace('Z', "+00:00");
    let b = text.as_bytes();
    let num = |a: usize, n: usize| -> Option<i64> {
        let s = text.get(a..a + n)?;
        s.bytes().all(|c| c.is_ascii_digit()).then(|| s.parse().ok())?
    };
    if b.len() < 16 || b[4] != b'-' || b[7] != b'-' || !matches!(b[10], b'T' | b' ') || b[13] != b':' {
        return None;
    }
    let (y, mo, d, h, mi) = (num(0, 4)?, num(5, 2)?, num(8, 2)?, num(11, 2)?, num(14, 2)?);
    let mut i = 16;
    let mut sec = 0;
    let mut us = 0i64;
    if b.get(i) == Some(&b':') {
        sec = num(i + 1, 2)?;
        i += 3;
        if b.get(i) == Some(&b'.') {
            let start = i + 1;
            let mut end = start;
            while b.get(end).is_some_and(u8::is_ascii_digit) {
                end += 1;
            }
            let digits = &text[start..end];
            if digits.is_empty() {
                return None;
            }
            let six: String = digits.chars().chain(std::iter::repeat('0')).take(6).collect();
            us = six.parse().ok()?;
            i = end;
        }
    }
    if y < 1 || !(1..=12).contains(&mo) || h > 23 || mi > 59 || sec > 59 {
        return None;
    }
    // 그 달에 없는 날은 Python 이 거절한다(`day is out of range for month`)
    let leap = y % 4 == 0 && (y % 100 != 0 || y % 400 == 0);
    let month_days = [31, if leap { 29 } else { 28 }, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31];
    if !(1..=month_days[(mo - 1) as usize]).contains(&d) { // mutcheck: rs-ok-at-impossible-date
        return None;
    }
    let base = days_from_civil(y, mo as u32, d as u32) * 86_400 + h * 3600 + mi * 60 + sec;
    let offset = match b.get(i) {
        None => None,
        Some(sign @ (b'+' | b'-')) => {
            // `±HH`, `±HHMM[SS]`, `±HH:MM[:SS]` — 숫자만, 그 뒤에는 아무것도 없다. 소수 초 오프셋 같은
            // 드문 꼴은 받지 않는다(그러면 lock 의 mtime 으로 물러난다)
            let mut j = i + 1;
            let oh = num(j, 2)?;
            j += 2;
            let (mut om, mut os) = (0, 0);
            if j < b.len() {
                let colon = b[j] == b':';
                if colon {
                    j += 1;
                }
                om = num(j, 2)?;
                j += 2;
                if j < b.len() {
                    if colon {
                        if b[j] != b':' {
                            return None;
                        }
                        j += 1;
                    }
                    os = num(j, 2)?;
                    j += 2;
                }
            }
            if j != b.len() || om > 59 || os > 59 { // mutcheck: rs-ok-at-offset-trailing-junk
                return None;
            }
            let off = oh * 3600 + om * 60 + os;
            if off >= 86_400 {
                return None; // Python: 오프셋은 24시간보다 작아야 한다
            }
            Some(if *sign == b'-' { -off } else { off })
        }
        Some(_) => return None,
    };
    let utc = match offset {
        Some(off) => base - off,
        None => {
            // 지역 시각 — mktime 이 이 머신의 시간대로 푼다
            let mut tm: libc::tm = unsafe { std::mem::zeroed() };
            tm.tm_year = (y - 1900) as libc::c_int;
            tm.tm_mon = (mo - 1) as libc::c_int;
            tm.tm_mday = d as libc::c_int;
            tm.tm_hour = h as libc::c_int;
            tm.tm_min = mi as libc::c_int;
            tm.tm_sec = sec as libc::c_int;
            tm.tm_isdst = -1;
            crate::os::local_mktime(&mut tm)
        }
    };
    Some(((utc as i128 * 1_000_000 + i128::from(us)) as f64) / 1e6)
}

fn wall_now() -> f64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs_f64())
        .unwrap_or(0.0)
}

fn mtime(path: &Path) -> Option<f64> {
    let m = std::fs::metadata(path).ok()?.modified().ok()?;
    let d = m.duration_since(std::time::UNIX_EPOCH).ok()?;
    Some(d.as_secs() as f64 + f64::from(d.subsec_nanos()) * 1e-9)
}

// ── 죽은 세션 ────────────────────────────────────────────────────────────────

/// 잠근 죽은 세션 D — 잡마다 판정을 담는다
#[derive(Debug)]
pub struct DeadSession {
    pub session_id: String,
    pub path: PathBuf,
    /// D 의 `lock`. 등록이 받을 때까지 쥔다
    pub lock: Option<SessionLock>,
    /// (잡 id, 판정) — 폴더 이름의 글자 순서
    pub verdicts: Vec<(u64, Verdict)>,
    /// 숫자로 보이는데 잡 id(u64)로 못 읽은 잡 폴더 이름 — 판정하지 못했다
    pub unjudged: Vec<String>,
}

impl DeadSession {
    pub fn verified(&self) -> bool {
        self.unjudged.is_empty() && self.verdicts.iter().all(|(_, v)| *v == Verdict::Confirmed)
    }

    /// D 의 마지막 2xx 보낸 시각(벽). `ok_at.json` 이 없으면 `lock` 의 mtime(m5tb §4.4 step 9)
    pub fn ok_at(&self) -> f64 {
        let data = outbox::read_json(&self.path.join("ok_at.json"));
        if let Some(wall) = data.as_ref().and_then(|d| d.get("wall")).and_then(Value::as_str) {
            if let Some(t) = parse_iso(wall) {
                return t;
            }
        }
        mtime(&self.path.join("lock")).unwrap_or_else(wall_now)
    }

    pub fn claim(&self, job_id: u64) -> Value {
        outbox::read_json(&self.path.join("jobs").join(job_id.to_string()).join("claim.json"))
            .unwrap_or(Value::Object(Vec::new()))
    }
}

/// 폴더 항목들을 이름순으로. 항목 하나라도 오류면 목록 전체가 오류다 — 건너뛰면 그 잡의 판정이
/// 빠진 채 죽은 세션이 「확인됨」이 된다(P6-1 G1)
fn sorted_paths(items: impl Iterator<Item = io::Result<PathBuf>>) -> io::Result<Vec<PathBuf>> {
    let mut out = items.collect::<io::Result<Vec<PathBuf>>>()?; // mutcheck: rs-dead-session-entry-error-skipped
    out.sort();
    Ok(out)
}

/// 이름순 폴더 항목(Python `sorted(p.iterdir())` — 못 읽으면 예외)
fn sorted_entries(dir: &Path) -> io::Result<Vec<PathBuf>> {
    sorted_paths(std::fs::read_dir(dir)?.map(|e| e.map(|e| e.path())))
}

/// `prepare` 의 목록 — 못 읽으면 시작이 멈추는 문장(Python 은 `iterdir` 의 예외로 멈춘다)
fn listed(dir: &Path) -> Result<Vec<PathBuf>, String> {
    sorted_entries(dir).map_err(|e| format!("cannot read the worker session folder {} ({})", dir.display(), class_of(&e)))
}

fn name_of(p: &Path) -> String {
    p.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default()
}

fn is_session_name(name: &str) -> bool {
    name.len() == 32 && name.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
}

fn is_job_name(name: &str) -> bool {
    !name.is_empty() && name.bytes().all(|b| b.is_ascii_digit())
}

/// Python `name.isdigit()` 가 받을 수 있는 이름(유니코드 숫자). 잡 id(u64)로 못 읽는 것은 판정할 수
/// 없다 — 그 세션은 「모름」이다(P6-1 LOW, G1 과 같은 원인)
fn looks_numeric(name: &str) -> bool {
    !name.is_empty() && name.chars().all(char::is_numeric)
}

/// Python `sweep_sessions`: 시작 청소(m5tb F41 · 결정 325). 잠긴 폴더는 건너뛰고, `keep_days` 지났고
/// 잠글 수 있는 폴더만 지운다(주인을 가리지 않는다 — 큐는 24시간 창을 이미 넘었다). 목록을 못 읽으면
/// Err(Python `iterdir` 의 예외 — 시작이 멈춘다)
pub fn sweep_sessions(root: &Path, keep_days: u64, now: f64) -> io::Result<()> {
    let base = root.join(SESSIONS_DIR);
    if !base.is_dir() {
        return Ok(());
    }
    let cutoff = now - (keep_days * 86_400) as f64;
    for entry in sorted_entries(&base)? {
        if !entry.is_dir() || mtime(&entry).is_none_or(|m| m >= cutoff) {
            continue;
        }
        let Some(lock) = try_lock(&entry.join("lock")) else { // mutcheck: rs-m5tb-sweep-deletes-locked
            continue;
        };
        if !std::fs::symlink_metadata(&entry).is_ok_and(|m| m.file_type().is_symlink()) {
            let _ = std::fs::remove_dir_all(&entry);
        }
        drop(lock);
    }
    Ok(())
}

// ── 이 프로세스의 세션 폴더 ──────────────────────────────────────────────────

/// 워커 로그와 「프로세스마다 한 번」 말하는 것들. 보고 큐(`JobOutbox`)의 폴더 fsync 실패도 여기로 온다
pub struct Notes {
    log: LogFn,
    dir_sync_said: AtomicBool,
}

impl Notes {
    pub fn new(log: LogFn) -> Arc<Notes> {
        Arc::new(Notes { log, dir_sync_said: AtomicBool::new(false) })
    }

    pub fn log(&self, line: &str) {
        (self.log)(line);
    }

    /// Python `_dir_not_synced`: 이름 바꾸기 뒤 폴더 fsync 가 실패했다 — 프로세스마다 한 줄
    pub fn dir_not_synced(&self, e: &io::Error) {
        if !self.dir_sync_said.swap(true, Ordering::SeqCst) {
            let why = outbox::strerror(e).unwrap_or_else(|| class_of(e).to_string());
            self.log(&format!(
                "session folder: cannot sync a folder to disk ({why}) — an OS crash may lose the last saved report"
            ));
        }
    }
}

/// 마지막 2xx 의 보낸 시각(벽 · 단조)과 `ok_at.json` 을 마지막으로 쓴 단조 시각
#[derive(Debug, Default)]
struct OkAt {
    best: Option<(f64, f64)>,
    written: f64,
}

/// 죽은 세션들의 잠금을 놓는다 — 놓은 수
pub fn release_locks(dead: &mut [DeadSession]) -> usize {
    let mut n = 0;
    for d in dead {
        if d.lock.take().is_some() { // mutcheck: rs-dead-locks-kept-over-cleanup
            n += 1;
        }
    }
    n
}

/// 이 프로세스의 세션 폴더 S 와 잠근 죽은 세션들(Python `RemoteWorker` 의 세션 부분)
pub struct SessionDir {
    pub dir: PathBuf,
    lock: Option<SessionLock>,
    pub owner: Value,
    pub dead: Vec<DeadSession>,
    /// 등록에 실을 확인된 D(오래된 것부터)
    pub previous: Vec<String>,
    /// 등록에 실을 「모름」 D(오래된 것부터)
    pub unverified: Vec<String>,
    /// 그룹이 사라졌다고 확인하지 못한 표식 잡 — 그 폴더는 다음 프로세스가 다시 판정한다
    group_unconfirmed: Mutex<BTreeSet<u64>>,
    ok: Mutex<OkAt>,
    pub notes: Arc<Notes>,
}

impl SessionDir {
    /// Python `prepare_sessions`(프로토콜 확인 뒤 · 등록 전, m5tb §4.4 step 3~6 · 8 · 9): 제 폴더를
    /// 만들어 잠그고 `owner.json` 을 쓴다. 같은 주인의 죽은 세션 D 를 잠가 고아를 판정한다. 못
    /// 잠그면 Err(종료 2 의 문장)
    pub fn prepare(
        data_path: &Path,
        session_id: &str,
        owner: Value,
        grace_seconds: f64,
        notes: Arc<Notes>,
    ) -> Result<SessionDir, String> {
        Self::prepare_with(data_path, session_id, owner, &[], grace_seconds, notes)
    }

    /// `prepare` 와 같고, 이미 남은 폴더의 주인으로 `alt_owners` 도 받아들인다 — 옮긴 주소로 센 폴더(M9 PR2,
    /// Python `owner_alternates`)
    pub fn prepare_with(
        data_path: &Path,
        session_id: &str,
        owner: Value,
        alt_owners: &[Value],
        grace_seconds: f64,
        notes: Arc<Notes>,
    ) -> Result<SessionDir, String> {
        let base = data_path.join(SESSIONS_DIR);
        let own = base.join(session_id);
        let _ = std::fs::create_dir_all(&own);
        let Some(lock) = try_lock(&own.join("lock")) else {
            return Err(format!("cannot lock the worker session folder {}", own.display()));
        };
        let mut s = SessionDir {
            dir: own.clone(),
            lock: Some(lock),
            owner: owner.clone(),
            dead: Vec::new(),
            previous: Vec::new(),
            unverified: Vec::new(),
            group_unconfirmed: Mutex::new(BTreeSet::new()),
            ok: Mutex::new(OkAt::default()),
            notes: notes.clone(),
        };
        // 못 쓰면 시작이 멈춘다(Python `_save_json` 의 예외). 주인 없이 이어 가면 크래시 뒤 다음 시작이
        // 이 폴더를 남의 것으로 보고 판정하지 않는다 — 그 잡들의 그룹이 주인 없이 남는다(P6-1 G2)
        let owner_file = own.join("owner.json");
        if let Err(e) = s.try_save_json(&owner_file, &owner) { // mutcheck: rs-owner-file-failure-swallowed
            return Err(format!("cannot write the worker session file {} ({})", owner_file.display(), class_of(&e)));
        }
        let log = |line: &str| notes.log(line);
        // 이 시작의 판정 전체가 기다림 몫 하나를 나눠 쓴다 — 등록이 늦어지는 시간은 합쳐 2 초
        // 이하다(M5x 결정 446)
        let budget = GoneBudget::new(GONE_WAIT_SECONDS);
        for entry in listed(&base)? {
            if entry == own || !entry.is_dir() || !is_session_name(&name_of(&entry)) {
                continue;
            }
            if !outbox::read_json(&entry.join("owner.json")).is_some_and(|o| o.same(&owner) || alt_owners.iter().any(|a| o.same(a))) { // mutcheck: rs-adopt-foreign-session
                continue; // 남의 폴더 · 주인 없는 폴더는 잠가 보지도 않는다(W9 · 결정 325)
            }
            let Some(dlock) = try_lock(&entry.join("lock")) else {
                continue; // 살아 있는 세션이거나 판정할 수 없다
            };
            let mut verdicts = Vec::new();
            let mut unjudged = Vec::new();
            let jobs = entry.join("jobs");
            if jobs.is_dir() {
                // 못 읽으면 시작이 멈춘다 — 빈 판정은 「확인됨」이라 폴더가 지워지고 보류가 풀린다
                for job_dir in listed(&jobs)? { // mutcheck: rs-dead-session-unlisted-jobs-confirmed
                    let name = name_of(&job_dir);
                    if let (true, Ok(id)) = (is_job_name(&name), name.parse::<u64>()) {
                        let verdict = judge_orphan_with(
                            &job_dir,
                            grace_seconds,
                            &log,
                            &ident::process_start,
                            &killpg_send,
                            &budget, // mutcheck: rs-orphan-gone-budget-per-job
                        );
                        verdicts.push((id, verdict));
                    } else if looks_numeric(&name) {
                        unjudged.push(name); // mutcheck: rs-unjudgeable-job-name-skipped
                    }
                }
            }
            let dead =
                DeadSession { session_id: name_of(&entry), path: entry, lock: Some(dlock), verdicts, unjudged };
            if !dead.verified() {
                notes.log(&format!(
                    "dead session {}: process identity unknown — keeping its group held, checking again later",
                    &dead.session_id[..8]
                ));
            }
            s.dead.push(dead);
        }
        // 오래된 것부터(P6 GAP1) — 서버의 목록 상한을 넘으면 앞의 것만 싣고 나머지는 다음 시작에
        let mut order: Vec<(f64, String, bool)> =
            s.dead.iter().map(|d| (d.ok_at(), d.session_id.clone(), d.verified())).collect();
        order.sort_by(|a, b| a.0.total_cmp(&b.0).then_with(|| a.1.cmp(&b.1)));
        for (_, id, verified) in order {
            if verified { s.previous.push(id) } else { s.unverified.push(id) }
        }
        Ok(s)
    }

    /// 등록 본문의 `previous_sessions` · `unverified_sessions`(각각 `SESSION_LIST_MAX` 까지). 둘 다
    /// 비면 키를 싣지 않는다(None)
    pub fn register_lists(&self) -> Option<(Vec<String>, Vec<String>)> {
        if self.previous.is_empty() && self.unverified.is_empty() { // mutcheck: rs-m5tb-no-previous-sessions
            return None;
        }
        Some((
            self.previous[..self.previous.len().min(SESSION_LIST_MAX)].to_vec(), // mutcheck: rs-session-list-uncapped
            self.unverified[..self.unverified.len().min(SESSION_LIST_MAX)].to_vec(),
        ))
    }

    /// Python `_settle_reported`: 등록이 받은 확인된 D 는 폴더를 지운다(잠금을 쥔 채). 「모름」 D 는
    /// 재확인이 쓰므로 남긴다. 싣지 못한 확인된 D 는 잠금만 놓고 다음 시작에 싣는다
    pub fn settle_reported(&mut self, previous: &[String]) {
        for dead in &mut self.dead {
            if !dead.verified() {
                continue;
            }
            if previous.contains(&dead.session_id) {
                let _ = std::fs::remove_dir_all(&dead.path);
            }
            dead.lock = None;
        }
        self.previous.clear();
        self.unverified.clear();
    }

    /// 죽은 세션 폴더의 잠금을 모두 놓는다(M13 PR4, F36) — 치우기 도우미(M10 의 3b)가 잠긴 폴더를 살아 있는
    /// 워커로 읽고 멈추지 않게. 자기 세션의 잠금은 쥔 채로 둔다
    pub fn release_dead_locks(&mut self) -> usize {
        release_locks(&mut self.dead)
    }

    /// Python `_drop_own_session`: 등록하지 못한 시작의 제 폴더를 지운다(P6 GAP1)
    pub fn drop_own(mut self) {
        let _ = std::fs::remove_dir_all(&self.dir);
        self.lock = None;
    }

    pub fn job_dir(&self, job_id: u64) -> PathBuf {
        self.dir.join("jobs").join(job_id.to_string())
    }

    /// Python `_save_json`: `write_json` 으로 쓰고 폴더 fsync 실패는 한 번 말한다. 쓰기 실패는 Err
    pub fn try_save_json(&self, path: &Path, data: &Value) -> io::Result<()> {
        if let Some(e) = outbox::write_json(path, data)? {
            self.notes.dir_not_synced(&e);
        }
        Ok(())
    }

    /// Python `_write_claim`: `{"irreversible", "disconnect_grace_seconds"}`
    pub fn write_claim(&self, job_id: u64, irreversible: bool, grace: Option<i64>) -> io::Result<()> {
        let data = json::object(vec![
            ("irreversible", Value::Bool(irreversible)),
            ("disconnect_grace_seconds", grace.map_or(Value::Null, |g| Value::Int(i128::from(g)))),
        ]);
        self.try_save_json(&self.job_dir(job_id).join("claim.json"), &data)
    }

    /// Python `_write_proc`(결정 333): 띄우기 직전 `{pgid: null}`, 띄운 뒤 `{pgid, start}`
    pub fn write_proc(&self, job_id: u64, pid: Option<i64>) -> io::Result<()> {
        let start = pid.and_then(ident::process_start);
        self.try_save_json(&self.job_dir(job_id).join("proc.json"), &proc_record(pid, start.as_deref()))
    }

    /// 잡이 끝났다(Python `_finish` 의 표식 부분). 표식 잡인데 그룹이 사라졌다고 확인하지 못했으면
    /// 그 폴더를 남긴다 — 다음 프로세스가 `proc.json` 으로 다시 판정해 홀드를 푼다(RL44)
    pub fn job_finished(&self, job_id: u64, irreversible: bool, group_gone: Option<bool>) {
        if irreversible && group_gone != Some(true) {
            self.group_unconfirmed.lock().unwrap_or_else(|e| e.into_inner()).insert(job_id); // mutcheck: rs-unconfirmed-group-folder-dropped
        }
    }

    /// Python `_forget_job_dir`: 끝난 잡의 폴더를 지운다(그룹을 모르는 표식 잡은 남긴다)
    pub fn forget_job_dir(&self, job_id: u64) {
        if self.group_unconfirmed.lock().unwrap_or_else(|e| e.into_inner()).contains(&job_id) {
            return;
        }
        let _ = std::fs::remove_dir_all(self.job_dir(job_id));
    }

    /// Python `mark_ok`: 2xx 를 받은 요청의 보낸 시각으로 `ok_at` 을 올린다(벽 · 단조 각각 최댓값).
    /// `ok_at.json` 은 `heartbeat_seconds` 마다 많아야 한 번, fsync 없이 덮어쓴다
    pub fn mark_ok(&self, wall: f64, mono: f64, heartbeat_seconds: f64) {
        let (best, due) = {
            let mut ok = self.ok.lock().unwrap_or_else(|e| e.into_inner());
            ok.best = Some(match ok.best {
                None => (wall, mono),
                Some((w, m)) => (w.max(wall), m.max(mono)),
            });
            let due = mono - ok.written >= heartbeat_seconds;
            if due {
                ok.written = mono;
            }
            (ok.best.expect("set above").0, due)
        };
        if due {
            let data = json::object(vec![("wall", Value::Str(iso_exact(best)))]);
            if let Err(e) = outbox::write_json_unsynced(&self.dir.join("ok_at.json"), &data) {
                self.notes.log(&format!("session folder: {}", class_of(&e)));
            }
        }
    }

    pub fn ok_at(&self) -> Option<(f64, f64)> {
        self.ok.lock().unwrap_or_else(|e| e.into_inner()).best
    }

    /// Python `dead_queues`: 죽은 세션 D 마다 남은 보고 큐(`dead` 의 자리, 잡 id, 큐). 못 읽는 큐는
    /// 격리 폴더로 옮기고(`set_aside`) 끝난(`done`) 큐는 건너뛴다. `jobs/` 를 못 읽으면 Err(Python 의
    /// `iterdir` 예외) — 빠진 큐를 두고 등록하면 그 D 의 폴더가 지워져 보내지 못한 보고를 잃는다
    pub fn dead_queues(&self) -> io::Result<Vec<(usize, u64, JobOutbox)>> {
        let mut out = Vec::new();
        for (index, dead) in self.dead.iter().enumerate() {
            let jobs = dead.path.join("jobs");
            if !jobs.is_dir() {
                continue;
            }
            for job_dir in sorted_entries(&jobs)? {
                let name = name_of(&job_dir);
                let Ok(job_id) = name.parse::<u64>() else { continue };
                if !is_job_name(&name) {
                    continue;
                }
                let loaded = JobOutbox::load(&job_dir);
                if loaded.is_none() { // mutcheck: rs-readable-outbox-set-aside
                    self.set_aside(dead, &job_dir); // mutcheck: rs-unreadable-outbox-silent
                    continue;
                }
                let notes = self.notes.clone();
                let errs = self.notes.clone();
                let ob = loaded
                    .expect("checked above")
                    .with_log(Box::new(move |line: &str| notes.log(line)))
                    .with_label(format!("dead session {} #{name}", &dead.session_id[..8]))
                    .with_dir_error(Box::new(move |e: &io::Error| errs.dir_not_synced(e)));
                if ob.state().done {
                    continue;
                }
                out.push((index, job_id, ob));
            }
        }
        Ok(out)
    }

    /// Python `_set_aside`: D 의 잡 폴더에 `outbox.json` 이 없거나 못 읽는다. 스풀과 깨진 outbox 는
    /// 지우지 않고 `worker-sessions/unreadable-<D>-<id>/` 로 옮기고 한 줄을 남긴다. 둘 다 없으면
    /// 보고를 시작하기 전에 죽은 잡이다 — 말할 것이 없다
    pub fn set_aside(&self, dead: &DeadSession, job_dir: &Path) {
        let (ob, stream) = (job_dir.join(OUTBOX_FILE), job_dir.join(STREAM_FILE));
        let why = if !ob.exists() {
            if !stream.exists() {
                return;
            }
            "missing".to_string()
        } else {
            match std::fs::metadata(&ob) {
                Ok(m) if m.len() == 0 => "empty".to_string(),
                Ok(_) => "not readable JSON".to_string(),
                Err(e) => class_of(&e).to_string(),
            }
        };
        let name = name_of(job_dir);
        let parent = dead.path.parent().unwrap_or(Path::new("."));
        let mut dest = parent.join(format!("unreadable-{}-{name}", dead.session_id));
        if dest.exists() {
            let tag: String = sha256_hex(format!("{}{}", wall_now(), std::process::id()).as_bytes())[..4].to_string();
            dest = parent.join(format!("unreadable-{}-{name}-{tag}", dead.session_id));
        }
        let moved = (|| {
            std::fs::create_dir_all(parent)?;
            std::fs::create_dir(&dest)?; // Python `dest.mkdir(parents=True)` — 있으면 실패
            for f in [&stream, &ob] {
                if f.exists() {
                    std::fs::rename(f, dest.join(f.file_name().expect("a file")))?;
                }
            }
            Ok::<(), io::Error>(())
        })();
        let kept = match moved {
            Ok(()) => dest.display().to_string(),
            Err(e) => format!("{} (cannot move it: {})", job_dir.display(), class_of(&e)),
        };
        self.notes.log(&format!(
            "dead session {} job #{name}: outbox unreadable ({why}) — the job will close as \
             restarted-without-job; spool kept in {kept}",
            &dead.session_id[..8]
        ));
    }
}

/// `proc.json` 의 문서 `{"pgid", "start"}`
pub fn proc_record(pid: Option<i64>, start: Option<&str>) -> Value {
    json::object(vec![
        ("pgid", pid.map_or(Value::Null, |p| Value::Int(i128::from(p)))),
        ("start", json::opt_str(start)),
    ])
}

#[cfg(test)]
#[cfg_attr(windows, allow(dead_code))] // POSIX 만의 시험이 쓰는 도우미가 Windows 에서는 안 쓰인다
mod tests {
    // `#[cfg(unix)]` 가 붙은 시험 · 도우미는 POSIX 도구(sh · 신호 · 모드 · 심볼릭 링크)에 기댄다. 그 시험이
    // 지키는 규칙의 Windows 짝은 `#[cfg(windows)]` 시험이 따로 지킨다. 나머지는 두 OS 에서 같이 돈다
    use super::*;
    #[cfg(unix)]
    use std::os::unix::process::CommandExt;
    use std::process::{Child, Command, Stdio};
    use std::sync::atomic::AtomicUsize;

    const HOLD_ENV: &str = "RCM_TEST_HOLD_LOCK";
    const READY_ENV: &str = "RCM_TEST_HOLD_READY";
    /// pytest 래퍼(`tests/test_rust_session_m5u.py`)가 Python 의 `fcntl.flock` 으로 쥔 파일
    const PY_LOCK_ENV: &str = "RCM_TEST_PY_LOCK";
    /// pytest 래퍼가 Python 의 `fcntl.flock` 으로 잡아 보는 동안 Rust 가 쥐는 파일
    const RUST_LOCK_ENV: &str = "RCM_TEST_RUST_LOCK";

    fn scratch(name: &str) -> PathBuf {
        static N: AtomicUsize = AtomicUsize::new(0);
        let d = std::env::temp_dir().join(format!(
            "rcmw-sess-{name}-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::SeqCst)
        ));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        d
    }

    #[test]
    fn rp201_releasing_the_dead_locks_frees_the_flock_for_the_cleanup_helper() {
        let dir = scratch("rp201-locks");
        let lock = dir.join("lock");
        let fd = try_lock(&lock).expect("the first lock");
        let mut dead = vec![DeadSession { session_id: sid('b'), path: dir.clone(), lock: Some(fd), verdicts: vec![], unjudged: vec![] }];
        assert!(try_lock(&lock).is_none(), "still held");
        assert_eq!(release_locks(&mut dead), 1);
        // 병렬로 도는 다른 시험이 그 사이에 fork 하면 자식이 exec 하기 전까지 fd 사본을 쥔다(O_CLOEXEC 는
        // exec 때 닫힌다). 그 잠깐은 기다린다 — 정말로 놓지 않았다면 5초 안에도 풀리지 않는다
        let until = std::time::Instant::now() + std::time::Duration::from_secs(5);
        let mut freed = try_lock(&lock).is_some();
        while !freed && std::time::Instant::now() < until {
            std::thread::sleep(std::time::Duration::from_millis(20));
            freed = try_lock(&lock).is_some();
        }
        assert!(freed, "the lock was kept");
    }

    fn texts(v: &Value, key: &str) -> Vec<String> {
        match v.get(key) {
            Some(Value::Array(items)) => items.iter().map(|i| i.as_str().unwrap().to_string()).collect(),
            _ => panic!("no list {key}"),
        }
    }

    #[test]
    fn rp196_b_an_empty_configured_text_is_counted_as_auto() {
        let (empty, _) = owners_for("", "http://192.0.2.20:8787", "main-mac", "w1");
        let (auto, _) = owners_for("auto", "http://192.0.2.99:8787", "main-mac", "w1");
        assert!(empty.same(&auto), "an empty text must give the same owner as auto");
    }

    #[test]
    fn rp196_the_owner_is_the_configured_text_and_the_moved_address_is_also_taken() {
        // RP196 — 같은 벡터를 Python(`tests/test_worker_owner_m13.py`)도 먹는다
        let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/pairing/owner.json");
        let doc = json::parse(&std::fs::read_to_string(path).unwrap()).unwrap();
        let name = doc.get("token_name").and_then(Value::as_str).unwrap().to_string();
        let server_name = doc.get("server_name").and_then(Value::as_str).unwrap().to_string();
        let Some(Value::Array(cases)) = doc.get("cases") else { panic!("no cases") };
        assert!(cases.len() >= 5);
        for case in cases {
            let id = case.get("id").and_then(Value::as_str).unwrap();
            let configured = case.get("configured_server").and_then(Value::as_str).unwrap();
            let server = case.get("server").and_then(Value::as_str).unwrap();
            let (primary, alts) = owners_for(configured, server, &server_name, &name);
            let mut want_write: Vec<Value> = Vec::new();
            for t in texts(case, "write") {
                let o = owner_of(&t, &server_name, &name);
                if !want_write.iter().any(|w| w.same(&o)) {
                    want_write.push(o);
                }
            }
            assert_eq!(want_write.len(), 1, "{id}");
            assert!(primary.same(&want_write[0]), "{id}: write");
            let mut want_accept: Vec<Value> = Vec::new();
            for t in texts(case, "accept") {
                let o = owner_of(&t, &server_name, &name);
                if !want_accept.iter().any(|w| w.same(&o)) {
                    want_accept.push(o);
                }
            }
            let mut got = vec![primary];
            got.extend(alts);
            assert_eq!(got.len(), want_accept.len(), "{id}: accept count");
            for (g, w) in got.iter().zip(&want_accept) {
                assert!(g.same(w), "{id}: accept");
            }
        }
    }

    fn vector(name: &str) -> Value {
        let path = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../tests/vectors/worker")
            .join(format!("{name}.json"));
        json::parse(&std::fs::read_to_string(path).unwrap()).unwrap()
    }

    fn golden(rel: &str) -> String {
        let root = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/golden/worker/disk");
        std::fs::read_to_string(root.join(rel)).unwrap()
    }

    type Seen = Arc<Mutex<Vec<String>>>;

    fn notes() -> (Seen, Arc<Notes>) {
        let seen = Arc::new(Mutex::new(Vec::new()));
        let sink = seen.clone();
        (seen, Notes::new(Arc::new(move |l: &str| sink.lock().unwrap().push(l.to_string()))))
    }

    fn lines(seen: &Seen) -> Vec<String> {
        seen.lock().unwrap().clone()
    }

    #[cfg(unix)]
    /// 새 세션 · 새 그룹의 리더로 띄운다. 리더가 끝나면 곧바로 거둔다(좀비가 그룹을 붙들지 않게)
    fn spawn_group(argv: &[&str]) -> i64 {
        let mut cmd = Command::new(argv[0]);
        cmd.args(&argv[1..]).stdin(Stdio::null()).stdout(Stdio::null()).stderr(Stdio::null());
        unsafe {
            cmd.pre_exec(|| {
                libc::setsid();
                Ok(())
            });
        }
        let mut child: Child = cmd.spawn().unwrap();
        let pid = i64::from(child.id());
        std::thread::spawn(move || {
            let _ = child.wait();
        });
        pid
    }

    #[cfg(unix)]
    fn kill_group(pgid: i64) {
        unsafe { libc::killpg(pgid as libc::pid_t, libc::SIGKILL) };
    }

    fn gone(pid: i64, seconds: f64) -> bool {
        let until = std::time::Instant::now() + Duration::from_secs_f64(seconds);
        while std::time::Instant::now() < until {
            if !ident::pid_alive(pid) {
                return true;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        false
    }

    fn dead_job(root: &Path, proc: Option<&str>) -> PathBuf {
        let d = root.join("jobs").join("5");
        std::fs::create_dir_all(&d).unwrap();
        if let Some(text) = proc {
            std::fs::write(d.join("proc.json"), text).unwrap();
        }
        d
    }

    fn record(pid: i64, start: Option<&str>) -> String {
        json::dumps_sorted(&proc_record(Some(pid), start))
    }

    fn other_start() -> &'static str {
        if cfg!(target_os = "linux") { "linux:1" } else { "ps:Mon Jan  1 00:00:00 2001" }
    }

    fn owner() -> Value {
        owner_of("http://127.0.0.1:8790", "", "build-02")
    }

    fn sid(c: char) -> String {
        c.to_string().repeat(32)
    }

    fn dead_folder(base: &Path, id: &str, owner: Option<&Value>) -> PathBuf {
        let d = base.join(SESSIONS_DIR).join(id);
        std::fs::create_dir_all(d.join("jobs")).unwrap();
        if let Some(o) = owner {
            std::fs::write(d.join("owner.json"), json::dumps_sorted(o)).unwrap();
        }
        d
    }

    fn prepare(data: &Path) -> (Seen, SessionDir) {
        let (seen, n) = notes();
        (seen, SessionDir::prepare(data, &sid('a'), owner(), 1.0, n).unwrap())
    }

    // ── 주인 · 해시 ─────────────────────────────────────────────────────────

    #[test]
    fn rw2_c_owner_sha_matches_the_vector() {
        let empty = "e3b0c44298fc1c149afbf4c8996fb92427ae41e4649b934ca495991b7852b855";
        assert_eq!(sha256_hex(b""), empty);
        let abc = "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad";
        assert_eq!(sha256_hex(b"abc"), abc);
        let doc = vector("owner_sha");
        let Some(Value::Array(cases)) = doc.get("cases") else { panic!() };
        assert!(cases.len() >= 3);
        for case in cases {
            let inp = case.get("input").unwrap();
            let s = |k: &str| inp.get(k).and_then(Value::as_str).unwrap();
            let got = owner_of(s("server"), s("server_name"), s("token_name"));
            assert!(got.same(case.get("expect").unwrap()), "{:?}", case.get("id"));
        }
    }

    #[test]
    fn rw3_the_session_files_have_the_python_bytes() {
        // 디스크 골든의 owner · claim · proc · ok_at 과 같은 바이트(Python `json.dumps(sort_keys=True)`)
        assert_eq!(json::dumps_sorted(&owner()), golden("running/owner.json"));
        let dir = scratch("bytes");
        let (_, s) = prepare(&dir);
        let read = |p: PathBuf| std::fs::read_to_string(p).unwrap();
        assert_eq!(read(s.dir.join("owner.json")), golden("running/owner.json"));
        s.write_claim(1, false, Some(90)).unwrap();
        assert_eq!(read(s.job_dir(1).join("claim.json")), golden("running/jobs/1/claim.json"));
        let start = "ps:Mon Jan  5 00:00:00 2026";
        assert_eq!(record(4242, Some(start)), golden("running/jobs/1/proc.json"));
        s.mark_ok(1767571200.5, 10.0, 1.0);
        assert_eq!(read(s.dir.join("ok_at.json")), golden("running/ok_at.json"));
        s.write_proc(2, None).unwrap();
        assert_eq!(read(s.job_dir(2).join("proc.json")), r#"{"pgid": null, "start": null}"#);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn rw3_ok_at_reads_python_isoformat_and_falls_back_to_the_lock_mtime() {
        assert_eq!(iso_exact(1767571200.5), "2026-01-05T00:00:00.500000+00:00");
        assert_eq!(iso_exact(1767571200.0), "2026-01-05T00:00:00+00:00");
        assert_eq!(iso_exact(0.0000005), "1970-01-01T00:00:00+00:00"); // 반올림은 짝수 쪽
        assert_eq!(iso_exact(951782400.25), "2000-02-29T00:00:00.250000+00:00");
        for (text, want) in [
            ("2026-01-05T00:00:00.500000+00:00", 1767571200.5),
            ("2026-01-05T00:00:00Z", 1767571200.0),
            ("2026-01-05T09:00:00+09:00", 1767571200.0),
            ("2026-01-05T00:00:00.5+00:00", 1767571200.5),
        ] {
            assert_eq!(parse_iso(text), Some(want), "{text}");
        }
        assert_eq!(parse_iso("yesterday"), None);
        let dir = scratch("okat");
        std::fs::write(dir.join("lock"), "").unwrap();
        let dead =
            DeadSession { session_id: sid('b'), path: dir.clone(), lock: None, verdicts: vec![], unjudged: vec![] };
        assert_eq!(dead.ok_at(), mtime(&dir.join("lock")).unwrap());
        std::fs::write(dir.join("ok_at.json"), golden("running/ok_at.json")).unwrap();
        assert_eq!(dead.ok_at(), 1767571200.5);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn l2_parse_iso_refuses_what_fromisoformat_refuses() {
        // P6-1 LOW: Python `datetime.fromisoformat` 이 거절하는 글은 거절한다 — 그러면 `ok_at` 은
        // lock 의 mtime 으로 물러난다. 오프셋 뒤 군더더기 · 부호 붙은 분 · 없는 날짜 · 24시간 오프셋
        for text in [
            "2026-01-05T00:00:00+00:00junk",
            "2026-01-05T00:00:00+09:00:30junk",
            "2026-01-05T00:00:00+090030x",
            "2026-01-05T00:00:00+09:-3",
            "2026-01-05T00:00:00+09:+3",
            "2026-02-30T00:00:00+00:00",
            "2026-02-29T00:00:00+00:00",
            "2026-04-31T00:00:00+00:00",
            "2026-01-05T00:00:00+24:00",
            "2026-01-05T00:00:00+09:00Z",
            "2026-01-05T00:00:00+09:0",
            "0000-01-05T00:00:00+00:00",
        ] {
            assert_eq!(parse_iso(text), None, "{text}");
        }
        // 받는 꼴은 Python 과 같은 값이다(`python3.11 -c 'datetime.fromisoformat(…).timestamp()'`)
        for (text, want) in [
            ("2024-02-29T00:00:00+00:00", 1709164800.0),
            ("2026-01-05T00:00:00+0900", 1767538800.0),
            ("2026-01-05T00:00:00+09", 1767538800.0),
            ("2026-01-05T00:00:00+09:00:30", 1767538770.0),
            ("2026-01-05T00:00:00-01:30", 1767576600.0),
        ] {
            assert_eq!(parse_iso(text), Some(want), "{text}");
        }
        let dir = scratch("okatjunk");
        std::fs::write(dir.join("lock"), "").unwrap();
        std::fs::write(dir.join("ok_at.json"), r#"{"wall": "2026-01-05T00:00:00+00:00junk"}"#).unwrap();
        let dead =
            DeadSession { session_id: sid('b'), path: dir.clone(), lock: None, verdicts: vec![], unjudged: vec![] };
        assert_eq!(dead.ok_at(), mtime(&dir.join("lock")).unwrap());
        let _ = std::fs::remove_dir_all(&dir);
    }

    // ── 락(RW2 · RL38) ───────────────────────────────────────────────────────

    /// 다른 프로세스가 락을 쥔다 — 시험 바이너리를 다시 띄워 이 시험 하나만 돌린다
    #[test]
    #[ignore = "runs only as the child of the lock tests"]
    fn lock_holder_entry() {
        let (Ok(path), Ok(ready)) = (std::env::var(HOLD_ENV), std::env::var(READY_ENV)) else {
            return;
        };
        let _held = try_lock(Path::new(&path)).expect("the holder takes the lock");
        std::fs::write(ready, "held").unwrap();
        std::thread::sleep(Duration::from_secs(30));
    }

    fn hold_in_another_process(path: &Path) -> Child {
        let ready = path.with_extension("ready");
        let child = Command::new(std::env::current_exe().unwrap())
            .args(["--exact", "session::tests::lock_holder_entry", "--ignored", "--test-threads=1"])
            .env(HOLD_ENV, path)
            .env(READY_ENV, &ready)
            .stdin(Stdio::null())
            .stdout(Stdio::null())
            .stderr(Stdio::null())
            .spawn()
            .unwrap();
        let until = std::time::Instant::now() + Duration::from_secs(10);
        while !ready.exists() {
            assert!(std::time::Instant::now() < until, "the holder never took the lock");
            std::thread::sleep(Duration::from_millis(10));
        }
        child
    }

    #[test]
    fn rw2_a_a_flock_held_by_another_process_is_not_taken_and_is_freed_by_its_death() {
        let dir = scratch("flock");
        let path = dir.join("lock");
        let mut holder = hold_in_another_process(&path);
        assert!(try_lock(&path).is_none(), "took a lock another process holds");
        let _ = holder.kill();
        let _ = holder.wait();
        assert!(try_lock(&path).is_some(), "the dead holder's lock is still there");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn rw2_a_python_held_lock_is_seen() {
        // pytest 래퍼가 Python `fcntl.flock(LOCK_EX)` 으로 쥔 파일(env). 래퍼 없이 돌면 같은 시험을
        // 다른 프로세스의 Rust 락으로 한다
        if let Ok(path) = std::env::var(PY_LOCK_ENV) {
            assert!(try_lock(Path::new(&path)).is_none(), "the Rust lock ignored Python's flock");
            return;
        }
        let dir = scratch("pylock");
        let mut holder = hold_in_another_process(&dir.join("lock"));
        assert!(try_lock(&dir.join("lock")).is_none());
        let _ = holder.kill();
        let _ = holder.wait();
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(unix)]
    #[test]
    fn rw2_a_rust_held_lock_waits_for_python() {
        // pytest 래퍼가 Python 의 `fcntl.flock(LOCK_NB)` 으로 잡아 보는 동안 쥔다. `<path>.go` 가
        // 생기면 놓는다. 래퍼 없이 돌면 락의 fd 가 close-on-exec 인지만 본다(RW2 b)
        let wrapped = std::env::var(RUST_LOCK_ENV).ok().map(PathBuf::from);
        let path = wrapped.clone().unwrap_or_else(|| scratch("rlock").join("lock"));
        let held = try_lock(&path).expect("take the lock");
        let flags = unsafe { libc::fcntl(held.as_raw_fd(), libc::F_GETFD) };
        assert!(flags >= 0 && flags & libc::FD_CLOEXEC != 0, "the lock fd leaks into job processes");
        if wrapped.is_some() {
            std::fs::write(path.with_extension("held"), "").unwrap();
            let until = std::time::Instant::now() + Duration::from_secs(20);
            while !path.with_extension("go").exists() && std::time::Instant::now() < until {
                std::thread::sleep(Duration::from_millis(10));
            }
        }
    }

    #[cfg(unix)]
    #[test]
    fn rl38_a_foreign_or_ownerless_folder_is_not_locked_judged_or_touched() {
        let data = scratch("foreign");
        let pid = spawn_group(&["sleep", "30"]);
        let start = ident::process_start(pid);
        // 산 그룹을 가리키는 잡이 든 남의 폴더 · 주인 없는 폴더 — 받아들이면 그룹을 죽인다
        let other = owner_of("http://127.0.0.1:9999", "", "build-02");
        for (id, o) in [(sid('c'), Some(&other)), (sid('d'), None)] {
            let d = dead_folder(&data, &id, o);
            std::fs::create_dir_all(d.join("jobs/5")).unwrap();
            std::fs::write(d.join("jobs/5/proc.json"), record(pid, start.as_deref())).unwrap();
        }
        let foreign_owner = data.join(SESSIONS_DIR).join(sid('c')).join("owner.json");
        let before = std::fs::read(&foreign_owner).unwrap();
        let (_, s) = prepare(&data);
        assert!(s.dead.is_empty(), "adopted a folder of another owner");
        assert!(s.register_lists().is_none());
        assert!(ident::pid_alive(pid), "judged another owner's job");
        for id in [sid('c'), sid('d')] {
            assert!(try_lock(&data.join(SESSIONS_DIR).join(&id).join("lock")).is_some(), "locked {id}");
        }
        assert_eq!(std::fs::read(&foreign_owner).unwrap(), before);
        kill_group(pid);
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn m9_a_folder_owned_by_the_moved_address_is_adopted_with_the_second_owner() {
        // 옮긴 주소로 센 폴더도 받아들인다(Python `owner_alternates`) — 받아들이지 않으면 끝난 잡의 결과를 잃는다
        let data = scratch("alt");
        let moved = owner_of("http://127.0.0.1:9001", "", "build-02");
        dead_folder(&data, &sid('f'), Some(&moved));
        let (_, plain) = {
            let (seen, n) = notes();
            (seen, SessionDir::prepare(&data, &sid('a'), owner(), 1.0, n).unwrap())
        };
        assert!(plain.dead.iter().all(|d| d.session_id != sid('f')), "adopted a folder of another owner without being told");
        drop(plain);
        let (_, n) = notes();
        let both = SessionDir::prepare_with(&data, &sid('b'), owner(), &[moved], 1.0, n).unwrap();
        assert!(both.dead.iter().any(|d| d.session_id == sid('f')), "did not adopt the folder counted with the moved address");
        drop(both);
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rl38_a_live_session_folder_is_skipped() {
        let data = scratch("live");
        let d = dead_folder(&data, &sid('e'), Some(&owner()));
        let mut holder = hold_in_another_process(&d.join("lock"));
        let (_, s) = prepare(&data);
        assert!(s.dead.is_empty(), "a live session was read as dead");
        let _ = holder.kill();
        let _ = holder.wait();
        // 제 폴더는 잠겨 있다 — 같은 id 로 두 번째 프로세스는 시작하지 못한다
        let (_, n) = notes();
        let again = SessionDir::prepare(&data, &sid('a'), owner(), 1.0, n);
        assert!(again.err().is_some_and(|e| e.starts_with("cannot lock the worker session folder")));
        drop(s);
        let _ = std::fs::remove_dir_all(&data);
    }

    #[cfg(unix)]
    #[test]
    fn rl38_the_sweep_deletes_only_old_and_lockable_folders() {
        let data = scratch("sweep");
        let old_free = dead_folder(&data, &sid('1'), Some(&owner()));
        let old_held = dead_folder(&data, &sid('2'), None);
        let young = dead_folder(&data, &sid('3'), None);
        let mut holder = hold_in_another_process(&old_held.join("lock"));
        let now = mtime(&young).unwrap();
        // 8일 뒤의 「지금」. young 의 mtime 은 그 1시간 앞으로 당긴다
        let later = now + 8.0 * 86_400.0;
        let touch = |p: &Path, t: f64| {
            let c = std::ffi::CString::new(p.to_string_lossy().as_bytes()).unwrap();
            let tv = libc::timeval { tv_sec: t as libc::time_t, tv_usec: 0 };
            assert_eq!(unsafe { libc::utimes(c.as_ptr(), [tv, tv].as_ptr()) }, 0);
        };
        touch(&young, later - 3600.0);
        touch(&old_free, now);
        touch(&old_held, now);
        sweep_sessions(&data, WORKSPACE_KEEP_DAYS, later).unwrap();
        assert!(!old_free.exists(), "an old free folder was kept");
        assert!(old_held.exists(), "deleted a folder another process holds");
        assert!(young.exists(), "deleted a young folder");
        let _ = holder.kill();
        let _ = holder.wait();
        let _ = std::fs::remove_dir_all(&data);
    }

    // ── 고아 판정(RW1 · RW31 · RL15 · RL31) ───────────────────────────────────

    #[cfg(unix)]
    #[test]
    fn rl15_the_same_group_is_stopped_and_confirmed() {
        let root = scratch("same");
        let pid = spawn_group(&["sleep", "30"]);
        let start = ident::process_start(pid);
        assert!(start.is_some());
        let d = dead_job(&root, Some(&record(pid, start.as_deref())));
        let seen = Mutex::new(Vec::new());
        let v = judge_orphan(&d, 1.0, &|l: &str| seen.lock().unwrap().push(l.to_string()));
        assert_eq!(v, Verdict::Confirmed);
        assert!(gone(pid, 5.0));
        let want = format!("orphan #5: stopped process group {pid}");
        assert!(seen.lock().unwrap().contains(&want), "{:?}", seen.lock().unwrap());
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn rl15_a_reused_pid_is_left_alone_and_confirmed() {
        let root = scratch("reused");
        let pid = spawn_group(&["sleep", "30"]);
        let d = dead_job(&root, Some(&record(pid, Some(other_start()))));
        assert_eq!(judge_orphan(&d, 1.0, &|_| {}), Verdict::Confirmed);
        assert!(ident::pid_alive(pid), "signalled a reused pid");
        kill_group(pid);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn rl15_a_group_that_ignores_sigterm_gets_sigkill_after_the_grace() {
        // SIGTERM 무시를 건 뒤 `sleep` 으로 바뀐다(무시한 처분은 exec 를 지나 남는다). 표지 파일이
        // 생긴 뒤에 판정한다 — 그 전이면 SIGTERM 에 죽어 SIGKILL 길을 지나지 않는다. 시작 문자열은
        // exec 로 바뀌지 않는다
        let root = scratch("termignored");
        let ready = root.join("ready");
        let script = format!("trap '' TERM; : > {}; exec sleep 30", ready.display());
        let pid = spawn_group(&["sh", "-c", &script]);
        let until = std::time::Instant::now() + Duration::from_secs(5);
        while !ready.exists() {
            assert!(std::time::Instant::now() < until, "the group never ignored SIGTERM");
            std::thread::sleep(Duration::from_millis(10));
        }
        let start = ident::process_start(pid);
        assert!(start.is_some());
        let d = dead_job(&root, Some(&record(pid, start.as_deref())));
        let seen = Mutex::new(Vec::new());
        let v = judge_orphan(&d, 0.3, &|l: &str| seen.lock().unwrap().push(l.to_string()));
        let lines = seen.lock().unwrap().clone();
        assert_eq!(v, Verdict::Confirmed, "{lines:?}");
        assert!(gone(pid, 5.0), "the group that ignores SIGTERM is still there");
        assert_eq!(lines, vec![format!("orphan #5: stopped process group {pid}")]);
        kill_group(pid);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn rl31_a_live_group_whose_start_ps_cannot_read_is_unknown() {
        // `proc.json` 의 `start` 는 그 프로세스의 것이 맞는데 지금의 `ps`(또는 `/proc`)가 시작 시각을
        // 못 읽는다. 명세(RW1)는 「`ps` 실패」를 모름으로 본다 — Python `judge_orphan` 의
        // `_start_valid(now)` 가 거짓인 길(`remote_worker.py:1420-1422`)
        let root = scratch("psfails");
        let pid = spawn_group(&["sleep", "30"]);
        let start = ident::process_start(pid);
        assert!(start.is_some());
        let d = dead_job(&root, Some(&record(pid, start.as_deref())));
        let seen = Mutex::new(Vec::new());
        let v = judge_orphan_with(
            &d,
            0.3,
            &|l: &str| seen.lock().unwrap().push(l.to_string()),
            &|_| None,
            &killpg_send,
            &GoneBudget::new(GONE_WAIT_SECONDS),
        );
        assert_eq!(v, Verdict::Unknown);
        assert!(ident::pid_alive(pid), "signalled a group whose start could not be read");
        let want = format!("orphan #5: cannot verify process {pid} — not touching it");
        assert_eq!(seen.lock().unwrap().clone(), vec![want]);
        kill_group(pid);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn rl31_identity_unknown_cases_send_no_signal() {
        let root = scratch("unknown");
        let pid = spawn_group(&["sleep", "30"]);
        let other = other_start();
        let cases = [
            r#"{"pgid": null, "start": null}"#.to_string(),
            format!(r#"{{"pgid": true, "start": "{other}"}}"#),
            format!(r#"{{"pgid": 1, "start": "{other}"}}"#),
            format!(r#"{{"pgid": "{pid}", "start": null}}"#),
            format!(r#"{{"pgid": {pid}}}"#),
            format!(r#"{{"pgid": {pid}, "start": "ps:yesterday"}}"#),
            r#"{"pgid": 99999999999, "start": null}"#.to_string(),
        ];
        for text in &cases {
            let d = dead_job(&root, Some(text));
            assert_eq!(judge_orphan(&d, 1.0, &|_| {}), Verdict::Unknown, "{text}");
        }
        assert!(ident::pid_alive(pid));
        // proc.json 이 없으면 띄운 적이 없다 — 확인됨
        let d = dead_job(&root, None);
        let _ = std::fs::remove_file(d.join("proc.json"));
        assert_eq!(judge_orphan(&d, 1.0, &|_| {}), Verdict::Confirmed);
        kill_group(pid);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn rl31_a_proc_record_that_exists_but_cannot_be_read_is_unknown() {
        let root = scratch("broken");
        for (case, make) in [("dir", 0), ("not-json", 1), ("list", 2), ("bad-utf8", 3)] {
            let d = dead_job(&root, None);
            let p = d.join("proc.json");
            let _ = std::fs::remove_dir_all(&p);
            let _ = std::fs::remove_file(&p);
            match make {
                0 => std::fs::create_dir(&p).unwrap(),
                1 => std::fs::write(&p, "{\"pgid\": 4").unwrap(),
                2 => std::fs::write(&p, "[4242]").unwrap(),
                _ => std::fs::write(&p, b"{\"pgid\": \xff}").unwrap(),
            }
            let seen = Mutex::new(Vec::new());
            let v = judge_orphan(&d, 1.0, &|l: &str| seen.lock().unwrap().push(l.to_string()));
            assert_eq!(v, Verdict::Unknown, "{case}");
            let want = if make == 0 {
                "orphan #5: cannot read proc.json (IsADirectoryError) — not touching it"
            } else {
                "orphan #5: proc.json is not a record — not touching it"
            };
            assert_eq!(seen.lock().unwrap().clone(), vec![want.to_string()], "{case}");
        }
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn p2_a_proc_record_python_cannot_parse_is_unknown_and_not_a_crash() {
        // P6-1 P2: 깊은 중첩 · 4300 자리를 넘는 정수 · 잘린 `\u` 는 Python `json.loads` 가 받지
        // 않는다 — 「proc.json is not a record」 로 모름이다(깊은 중첩은 Python 이면 RecursionError)
        let root = scratch("p2proc");
        let cases = [
            "[".repeat(100_000),
            format!(r#"{{"pgid": {}, "start": null}}"#, "7".repeat(4301)),
            r#"{"pgid": 4242, "start": "ps:\u12"}"#.to_string(),
        ];
        for text in &cases {
            let d = dead_job(&root, Some(text));
            let seen = Mutex::new(Vec::new());
            let v = judge_orphan(&d, 1.0, &|l: &str| seen.lock().unwrap().push(l.to_string()));
            assert_eq!(v, Verdict::Unknown, "{}", &text[..40.min(text.len())]);
            let want = "orphan #5: proc.json is not a record — not touching it".to_string();
            assert_eq!(seen.lock().unwrap().clone(), vec![want], "{}", &text[..40.min(text.len())]);
        }
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn rl31_a_leaderless_group_is_unknown_and_left_alone() {
        let root = scratch("leaderless");
        let pidfile = root.join("member.pid");
        let script = format!("sleep 30 & echo $! > {}; exit 0", pidfile.display());
        let leader = spawn_group(&["sh", "-c", &script]);
        let until = std::time::Instant::now() + Duration::from_secs(5);
        while !(pidfile.exists() && !ident::pid_alive(leader)) {
            assert!(std::time::Instant::now() < until, "the leader did not end");
            std::thread::sleep(Duration::from_millis(20));
        }
        let member: i64 = std::fs::read_to_string(&pidfile).unwrap().trim().parse().unwrap();
        let d = dead_job(&root, Some(&record(leader, Some(other_start()))));
        let seen = Mutex::new(Vec::new());
        let v = judge_orphan(&d, 1.0, &|l: &str| seen.lock().unwrap().push(l.to_string()));
        assert_eq!(v, Verdict::Unknown);
        assert!(ident::pid_alive(member), "signalled a group whose leader is gone");
        let want = "orphan #5: leader gone but its group is alive — not touching it";
        assert_eq!(seen.lock().unwrap().clone(), vec![want.to_string()]);
        kill_group(leader);
        let _ = std::fs::remove_dir_all(&root);
    }

    // ── M5x 고아 판정의 세 창 · 기다림 몫(XR, docs/m5x-workplan.md §4.1 · §4.2 · §4.10 · §4.11) ──
    //
    // 시계는 재려는 판정 호출 바로 앞에서 켠다. 창 (a) 모의는 리더를 거둔 뒤에 켠다 — 프로세스
    // 띄우기 · `ps` · 잡 폴더 만들기 · 리더 kill · wait 는 창 밖이다. 부하로 느려진 준비가 거짓
    // 빨강을 내지 않게(P5 E1). 「기다리지 않음」의 상한 2.0 초는 2 초 기다림과만 가른다 — 기다림은
    // `until` 에 닿을 때까지 돌므로 기다린 판정은 2.0 초 아래로 돌아올 수 없다. 몫을 나누는 XR38 의
    // 상한 6.0 초는 잡마다 2 초(셋이면 6 초 이상)와 가른다. 나머지 상한 5.0 초는 grace 30 초 고리로
    // 갔는지만 가른다. 하한(2.0 초)은 규칙 자체의 기다림이다.
    // 실제 좀비 시험은 macOS 에서만 돈다(결정 442) — 좀비만 든 그룹에 `killpg` 가 EPERM 인 동작(M8)에
    // 기댄다. 실제 좀비는 리더를 이 시험 프로세스 세션 안의 자기 그룹(`process_group(0)`)으로, 멤버를
    // `process_group(<리더>)` 로 띄워 만든다. setsid 로 만든 그룹에는 멤버를 넣을 수 없다(F33 (2))

    const XR_GRACE: f64 = 30.0;

    /// `send_group` 을 센다. `refuse_term` 이면 SIGTERM 에 EPERM 을 주고(다른 uid 의 멤버를 흉내),
    /// 아니면 진짜 `killpg` 를 보낸다
    struct GroupSpy {
        sent: Mutex<Vec<(i32, std::time::Instant)>>,
        refuse_term: bool,
    }

    impl GroupSpy {
        fn new(refuse_term: bool) -> GroupSpy {
            GroupSpy { sent: Mutex::new(Vec::new()), refuse_term }
        }

        fn send(&self, pgid: i64, sig: i32) -> io::Result<()> {
            self.sent.lock().unwrap().push((sig, std::time::Instant::now()));
            if self.refuse_term && sig == libc::SIGTERM {
                return Err(io::Error::from_raw_os_error(libc::EPERM));
            }
            killpg_send(pgid, sig)
        }

        fn signals(&self) -> Vec<i32> {
            self.sent.lock().unwrap().iter().map(|(s, _)| *s).collect()
        }

        fn first_at(&self) -> std::time::Instant {
            self.sent.lock().unwrap()[0].1
        }
    }

    fn fresh() -> GoneBudget {
        GoneBudget::new(GONE_WAIT_SECONDS)
    }

    fn until(what: &str, seconds: f64, cond: &dyn Fn() -> bool) {
        let end = std::time::Instant::now() + Duration::from_secs_f64(seconds);
        while !cond() {
            assert!(std::time::Instant::now() < end, "timed out waiting for {what}");
            std::thread::sleep(Duration::from_millis(10));
        }
    }

    fn pid_in(path: &Path) -> Option<i64> {
        std::fs::read_to_string(path).ok()?.trim().parse().ok()
    }

    #[cfg(unix)]
    /// 산 리더(`exec` 한 뒤의 명령)와 같은 그룹의 산 멤버(`member`). (리더, 멤버)
    fn group_with_member(root: &Path, member: &str, leader_then: &str) -> (i64, i64) {
        let pidfile = root.join(format!("member-{}.pid", N_GROUP.fetch_add(1, Ordering::SeqCst)));
        let script = format!("{member} & echo $! > {}; {leader_then}", pidfile.display());
        let leader = spawn_group(&["sh", "-c", &script]);
        until("the member pid", 5.0, &|| pid_in(&pidfile).is_some());
        (leader, pid_in(&pidfile).unwrap())
    }

    static N_GROUP: AtomicUsize = AtomicUsize::new(0);

    #[cfg(unix)]
    /// 리더(pid = pgid)는 끝나 거둬졌고 멤버만 남은 그룹(RL31 (b)). (pgid, 멤버)
    fn leaderless(root: &Path, member: &str) -> (i64, i64) {
        let (leader, m) = group_with_member(root, member, "exit 0");
        until("the leader to end", 5.0, &|| !ident::pid_alive(leader));
        (leader, m)
    }

    /// 「끝나 가는 멤버」: 표식 파일이 생기면 끝난다. 끝난 멤버는 고아라 launchd · init 이 거둔다 —
    /// 고아를 거두지 않는 PID 1 의 Linux 컨테이너(init 없이 시험이 PID 1)에서는 좀비로 남아 이
    /// 쌍둥이가 빨개질 수 있다(§4.9). 고리는 600 번(30 초 남짓)에서 스스로 끝난다 — 시험이 단언에서
    /// 빨개지면(변이를 넣은 실행이 늘 그렇다) `mark_after` 의 스레드가 표식을 쓰기 전에 시험
    /// 프로세스가 끝나고, 상한이 없으면 고리가 빌드 머신에 영영 남는다
    fn ending_member(marker: &Path) -> String {
        format!(
            "(n=0; while [ ! -e {} ] && [ $n -lt 600 ]; do sleep 0.05; n=$((n+1)); done)",
            marker.display()
        )
    }

    /// `seconds` 뒤 표식 파일을 만들고 그 시각을 남기는 스레드. 시각은 표식을 쓰기 앞에 남긴다 —
    /// 멤버는 표식을 봐야 끝나므로 판정이 확인되었으면 시각은 이미 있다(쓴 뒤에 남기면 판정이 그
    /// 저장보다 먼저 돌아와 거짓 빨강이 난다)
    fn mark_after(marker: &Path, seconds: f64) -> Arc<Mutex<Option<std::time::Instant>>> {
        let at = Arc::new(Mutex::new(None));
        let (marker, slot) = (marker.to_path_buf(), at.clone());
        std::thread::spawn(move || {
            std::thread::sleep(Duration::from_secs_f64(seconds));
            *slot.lock().unwrap() = Some(std::time::Instant::now());
            std::fs::write(&marker, b"").unwrap();
        });
        at
    }

    #[cfg(unix)]
    fn leader_ends_then_none(pid: i64) -> Option<String> {
        unsafe { libc::kill(pid as libc::pid_t, libc::SIGKILL) };
        assert!(gone(pid, 5.0), "the leader did not end");
        None
    }

    const XR_LEADER_GONE: &str = "orphan #5: leader gone but its group is alive — not touching it";

    #[cfg(unix)]
    #[test]
    fn xr2_leader_gone_during_the_identity_read_with_a_live_member_is_unknown_after_the_wait() {
        let root = scratch("xr2");
        let (leader, member) = group_with_member(&root, "sleep 30", "exec sleep 30");
        let start = ident::process_start(leader);
        assert!(start.is_some());
        let d = dead_job(&root, Some(&record(leader, start.as_deref())));
        let spy = GroupSpy::new(false);
        let seen = Mutex::new(Vec::new());
        let began = std::time::Instant::now();
        let v = judge_orphan_with(
            &d,
            XR_GRACE,
            &|l: &str| seen.lock().unwrap().push(l.to_string()),
            &leader_ends_then_none,
            &|p, s| spy.send(p, s),
            &fresh(),
        );
        let took = began.elapsed().as_secs_f64();
        assert_eq!(v, Verdict::Unknown);
        assert!((2.0..5.0).contains(&took), "{took}");
        assert_eq!(spy.signals(), Vec::<i32>::new());
        assert!(ident::pid_alive(member), "the member was touched");
        let want = format!("orphan #5: cannot verify process {leader} — not touching it");
        assert_eq!(seen.lock().unwrap().clone(), vec![want]);
        kill_group(leader);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn xr9_leader_gone_during_the_identity_read_and_the_group_empty_is_confirmed_at_once() {
        let root = scratch("xr9");
        let leader = spawn_group(&["sleep", "30"]);
        let start = ident::process_start(leader);
        assert!(start.is_some());
        let d = dead_job(&root, Some(&record(leader, start.as_deref())));
        let spy = GroupSpy::new(false);
        let seen = Mutex::new(Vec::new());
        let read_at = Mutex::new(None);
        let read = |pid: i64| {
            let none = leader_ends_then_none(pid);
            *read_at.lock().unwrap() = Some(std::time::Instant::now()); // 리더를 거둔 뒤 켠다(E1)
            none
        };
        let v = judge_orphan_with(
            &d,
            XR_GRACE,
            &|l: &str| seen.lock().unwrap().push(l.to_string()),
            &read,
            &|p, s| spy.send(p, s),
            &fresh(),
        );
        let done = std::time::Instant::now();
        assert_eq!(v, Verdict::Confirmed);
        let read_at = read_at.lock().unwrap().expect("the identity was never read");
        let took = (done - read_at).as_secs_f64();
        assert!(took < 2.0, "{took}"); // 그룹이 이미 없으면 기다림은 잠들지 않는다(§4.2)
        assert_eq!(spy.signals(), Vec::<i32>::new());
        let lines = seen.lock().unwrap().clone();
        assert!(!lines.iter().any(|l| l.contains("cannot verify process")), "{lines:?}");
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn xr4_a_live_group_whose_sigterm_is_refused_is_unknown_after_the_wait() {
        let root = scratch("xr4");
        let (leader, member) = group_with_member(&root, "sleep 30", "exec sleep 30");
        let start = ident::process_start(leader);
        assert!(start.is_some());
        let d = dead_job(&root, Some(&record(leader, start.as_deref())));
        let spy = GroupSpy::new(true);
        let seen = Mutex::new(Vec::new());
        let v = judge_orphan_with(
            &d,
            XR_GRACE,
            &|l: &str| seen.lock().unwrap().push(l.to_string()),
            &ident::process_start,
            &|p, s| spy.send(p, s),
            &fresh(),
        );
        let done = std::time::Instant::now();
        assert_eq!(v, Verdict::Unknown);
        assert_eq!(spy.signals(), vec![libc::SIGTERM]);
        let took = (done - spy.first_at()).as_secs_f64();
        assert!((2.0..5.0).contains(&took), "{took}");
        assert!(ident::pid_alive(member) && ident::pid_alive(leader), "the group was touched");
        let want = format!("orphan #5: cannot signal process group {leader} — not touching it");
        assert_eq!(seen.lock().unwrap().clone(), vec![want]);
        kill_group(leader);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn xr36_a_leaderless_group_with_a_live_member_is_unknown_after_the_wait() {
        let root = scratch("xr36");
        let (pgid, member) = leaderless(&root, "sleep 30");
        let d = dead_job(&root, Some(&record(pgid, Some(other_start()))));
        let spy = GroupSpy::new(false);
        let seen = Mutex::new(Vec::new());
        let began = std::time::Instant::now();
        let v = judge_orphan_with(
            &d,
            XR_GRACE,
            &|l: &str| seen.lock().unwrap().push(l.to_string()),
            &ident::process_start,
            &|p, s| spy.send(p, s),
            &fresh(),
        );
        let took = began.elapsed().as_secs_f64();
        assert_eq!(v, Verdict::Unknown);
        assert!((2.0..5.0).contains(&took), "{took}");
        assert_eq!(spy.signals(), Vec::<i32>::new());
        assert!(ident::pid_alive(member), "the member was touched");
        assert_eq!(seen.lock().unwrap().clone(), vec![XR_LEADER_GONE.to_string()]);
        kill_group(pgid);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn xr35_ending_member_left_by_a_gone_leader_is_confirmed_once_it_ends() {
        // 「끝나 가는 멤버」 쌍둥이(OS 무관): 리더는 끝나 거둬졌고 멤버는 판정 시작 0.3 초 뒤 끝난다
        let root = scratch("xr35");
        let marker = root.join("end");
        let (pgid, _member) = leaderless(&root, &ending_member(&marker));
        let d = dead_job(&root, Some(&record(pgid, Some(other_start()))));
        let spy = GroupSpy::new(false);
        let seen = Mutex::new(Vec::new());
        let began = std::time::Instant::now();
        let marked = mark_after(&marker, 0.3);
        let v = judge_orphan_with(
            &d,
            XR_GRACE,
            &|l: &str| seen.lock().unwrap().push(l.to_string()),
            &ident::process_start,
            &|p, s| spy.send(p, s),
            &fresh(),
        );
        let done = std::time::Instant::now();
        assert_eq!(v, Verdict::Confirmed);
        let marked = marked.lock().unwrap().expect("confirmed before the member was told to end");
        assert!(marked <= done && (done - began).as_secs_f64() >= 0.3);
        assert!((done - began).as_secs_f64() < 5.0);
        assert_eq!(spy.signals(), Vec::<i32>::new());
        assert!(!seen.lock().unwrap().contains(&XR_LEADER_GONE.to_string()));
        kill_group(pgid);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn xr37_ending_member_left_by_a_leader_that_ends_during_the_read_is_confirmed() {
        // 「끝나 가는 멤버」 쌍둥이(OS 무관): 신원 읽기 안에서 리더가 끝나 거둬지고, 멤버는 읽기가
        // 돌아온 0.3 초 뒤 끝난다
        let root = scratch("xr37");
        let marker = root.join("end");
        let (leader, _member) = group_with_member(&root, &ending_member(&marker), "exec sleep 30");
        let start = ident::process_start(leader);
        assert!(start.is_some());
        let d = dead_job(&root, Some(&record(leader, start.as_deref())));
        let marked: Mutex<Option<Arc<Mutex<Option<std::time::Instant>>>>> = Mutex::new(None);
        let read_then_end = |pid: i64| {
            let none = leader_ends_then_none(pid);
            *marked.lock().unwrap() = Some(mark_after(&marker, 0.3));
            none
        };
        let spy = GroupSpy::new(false);
        let seen = Mutex::new(Vec::new());
        let began = std::time::Instant::now();
        let v = judge_orphan_with(
            &d,
            XR_GRACE,
            &|l: &str| seen.lock().unwrap().push(l.to_string()),
            &read_then_end,
            &|p, s| spy.send(p, s),
            &fresh(),
        );
        let done = std::time::Instant::now();
        assert_eq!(v, Verdict::Confirmed);
        let at = marked.lock().unwrap().clone().expect("the identity was never read");
        let at = at.lock().unwrap().expect("confirmed before the member was told to end");
        assert!(at <= done);
        assert!((done - began).as_secs_f64() < 5.0);
        assert_eq!(spy.signals(), Vec::<i32>::new());
        let lines = seen.lock().unwrap().clone();
        assert!(!lines.iter().any(|l| l.contains("cannot verify process")), "{lines:?}");
        kill_group(leader);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn xr38_three_dead_sessions_with_leaderless_live_groups_share_one_two_second_wait() {
        let data = scratch("xr38");
        let mut groups = Vec::new();
        for c in ['1', '2', '3'] {
            let (pgid, member) = leaderless(&data, "sleep 30");
            let d = dead_folder(&data, &sid(c), Some(&owner()));
            std::fs::create_dir_all(d.join("jobs/5")).unwrap();
            std::fs::write(d.join("jobs/5/proc.json"), record(pgid, Some(other_start()))).unwrap();
            groups.push((pgid, member));
        }
        let (seen, n) = notes();
        let began = std::time::Instant::now();
        let s = SessionDir::prepare(&data, &sid('a'), owner(), XR_GRACE, n).unwrap();
        let took = began.elapsed().as_secs_f64();
        assert!((2.0..6.0).contains(&took), "{took}"); // 잡마다 2 초면 6 초 이상
        assert_eq!(s.unverified, vec![sid('1'), sid('2'), sid('3')]);
        assert!(s.dead.iter().all(|d| d.verdicts == vec![(5, Verdict::Unknown)]));
        assert!(groups.iter().all(|(_, m)| ident::pid_alive(*m)), "a member was touched");
        let lines = lines(&seen);
        assert_eq!(lines.iter().filter(|l| *l == XR_LEADER_GONE).count(), 3, "{lines:?}");
        for c in ['1', '2', '3'] {
            let want = format!(
                "dead session {}: process identity unknown — keeping its group held, checking again later",
                sid(c).get(..8).unwrap()
            );
            assert!(lines.contains(&want), "{lines:?}");
        }
        for (pgid, _) in groups {
            kill_group(pgid);
        }
        let _ = std::fs::remove_dir_all(&data);
    }

    #[cfg(unix)]
    #[test]
    fn xr38_a_spent_budget_looks_once_and_still_confirms_a_group_already_gone() {
        // 몫을 다 쓴 뒤의 잡은 기다리지 않고 한 번만 본다(§4.11). 그룹이 남으면 지금처럼 모름이고,
        // 이미 없으면 확인됨이다(안전한 쪽)
        let root = scratch("xr38spent");
        let (pgid, member) = leaderless(&root, "sleep 30");
        let live = dead_job(&root, Some(&record(pgid, Some(other_start()))));
        // 창 (a) 의 잡도 시계 앞에 만든다 — 프로세스 띄우기 · `ps` 는 창 밖이다(E1)
        let leader = spawn_group(&["sleep", "30"]);
        let start_now = ident::process_start(leader);
        assert!(start_now.is_some());
        let other = root.join("other");
        let gone_job = dead_job(&other, Some(&record(leader, start_now.as_deref())));
        let budget = GoneBudget::new(GONE_WAIT_SECONDS);
        let spy = GroupSpy::new(false);
        let seen = Mutex::new(Vec::new());
        let log = |l: &str| seen.lock().unwrap().push(l.to_string());
        let send = |p: i64, s: i32| spy.send(p, s);
        let start = ident::process_start;
        assert_eq!(judge_orphan_with(&live, XR_GRACE, &log, &start, &send, &budget), Verdict::Unknown);
        assert_eq!(budget.left.get(), 0.0);
        seen.lock().unwrap().clear();
        let began = std::time::Instant::now();
        assert_eq!(judge_orphan_with(&live, XR_GRACE, &log, &start, &send, &budget), Verdict::Unknown);
        let took = began.elapsed().as_secs_f64();
        assert!(took < 2.0, "{took}");
        assert_eq!(seen.lock().unwrap().clone(), vec![XR_LEADER_GONE.to_string()]);
        // 창 (a): 신원을 읽는 사이 리더가 끝났고 그룹도 없다 — 한 번 보고 확인됨
        let read_at = Mutex::new(None);
        let read = |pid: i64| {
            let none = leader_ends_then_none(pid);
            *read_at.lock().unwrap() = Some(std::time::Instant::now()); // 리더를 거둔 뒤 켠다(E1)
            none
        };
        let v = judge_orphan_with(&gone_job, XR_GRACE, &log, &read, &send, &budget);
        let done = std::time::Instant::now();
        assert_eq!(v, Verdict::Confirmed);
        let read_at = read_at.lock().unwrap().expect("the identity was never read");
        let took = (done - read_at).as_secs_f64();
        assert!(took < 2.0, "{took}");
        assert_eq!(spy.signals(), Vec::<i32>::new());
        assert!(ident::pid_alive(member));
        kill_group(pgid);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn xr38_the_recheck_after_registering_gets_a_fresh_two_second_wait() {
        // 재확인(`worker.rs` 의 recheck)은 `judge_orphan` 을 부른다 — 잡마다 새 2 초 몫(F35)
        let data = scratch("xr38recheck");
        let (pgid, member) = leaderless(&data, "sleep 30");
        let d = dead_folder(&data, &sid('1'), Some(&owner()));
        std::fs::create_dir_all(d.join("jobs/5")).unwrap();
        std::fs::write(d.join("jobs/5/proc.json"), record(pgid, Some(other_start()))).unwrap();
        let (_seen, n) = notes();
        let s = SessionDir::prepare(&data, &sid('a'), owner(), XR_GRACE, n).unwrap(); // 몫을 다 쓴다
        assert_eq!(s.unverified, vec![sid('1')]);
        let began = std::time::Instant::now();
        let v = judge_orphan(&d.join("jobs/5"), XR_GRACE, &|_| {});
        let took = began.elapsed().as_secs_f64();
        assert_eq!(v, Verdict::Unknown);
        assert!((2.0..5.0).contains(&took), "{took}");
        assert!(ident::pid_alive(member));
        kill_group(pgid);
        let _ = std::fs::remove_dir_all(&data);
    }

    // ── 실제 좀비(macOS 만, 결정 442) ──

    #[cfg(target_os = "macos")]
    fn stat_of(pid: i64) -> String {
        Command::new("ps")
            .args(["-o", "stat=", "-p", &pid.to_string()])
            .env("LC_ALL", "C")
            .output()
            .map(|o| String::from_utf8_lossy(&o.stdout).trim().to_string())
            .unwrap_or_default()
    }

    #[cfg(target_os = "macos")]
    fn wait_zombie(pid: i64) {
        until("a zombie", 5.0, &|| stat_of(pid).starts_with('Z'));
    }

    #[cfg(target_os = "macos")]
    fn in_group(argv: &[&str], group: i32) -> Child {
        Command::new(argv[0]).args(&argv[1..]).stdin(Stdio::null()).process_group(group).spawn().unwrap()
    }

    /// 시작 신호를 받은 뒤 `delay` 초가 지나면(또는 `now` 를 부르면) 자식을 거두고 그 시각을 남긴다
    #[cfg(target_os = "macos")]
    struct Reaper {
        at: Arc<Mutex<Option<std::time::Instant>>>,
        tx: std::sync::mpsc::Sender<bool>,
        handle: Option<std::thread::JoinHandle<()>>,
    }

    #[cfg(target_os = "macos")]
    impl Reaper {
        fn new(mut child: Child, delay: f64, started: bool) -> Reaper {
            let (tx, rx) = std::sync::mpsc::channel::<bool>();
            let at = Arc::new(Mutex::new(None));
            let slot = at.clone();
            let handle = std::thread::spawn(move || {
                let go = started || rx.recv().unwrap_or(false);
                if go {
                    let _ = rx.recv_timeout(Duration::from_secs_f64(delay));
                }
                // 시각을 거두기 앞에 남긴다 — 거둔 뒤에 남기면 판정이 그 저장보다 먼저 돌아올 수 있다
                *slot.lock().unwrap() = Some(std::time::Instant::now());
                let _ = child.wait();
            });
            Reaper { at, tx, handle: Some(handle) }
        }

        fn start(&self) {
            let _ = self.tx.send(true);
        }

        fn at(&self) -> Option<std::time::Instant> {
            *self.at.lock().unwrap()
        }

        fn now(mut self) {
            let _ = self.tx.send(false);
            let _ = self.tx.send(false);
            if let Some(h) = self.handle.take() {
                let _ = h.join();
            }
        }
    }

    /// 거두지 않은 좀비 리더(시작 문자열은 살아 있을 때 읽은 것)
    #[cfg(target_os = "macos")]
    fn zombie_leader() -> (Child, i64, String) {
        let leader = in_group(&["sleep", "30"], 0);
        let pid = i64::from(leader.id());
        let start = ident::process_start(pid).expect("the leader start");
        unsafe { libc::kill(pid as libc::pid_t, libc::SIGKILL) };
        wait_zombie(pid);
        (leader, pid, start)
    }

    /// 리더(`sleep 30`)와 같은 그룹의 거두지 않은 좀비 멤버(M8 (2))
    #[cfg(target_os = "macos")]
    fn zombie_member_group() -> (Child, Child, i64, String) {
        let leader = in_group(&["sleep", "30"], 0);
        let pid = i64::from(leader.id());
        let member = in_group(&["true"], pid as i32);
        wait_zombie(i64::from(member.id()));
        let start = ident::process_start(pid).expect("the leader start");
        (leader, member, pid, start)
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn xr6_zombie_leader_with_a_live_member_is_stopped_and_confirmed() {
        let root = scratch("xr6");
        let leader = in_group(&["sleep", "30"], 0);
        let pid = i64::from(leader.id());
        let start = ident::process_start(pid).expect("the leader start");
        let member = in_group(&["sleep", "30"], pid as i32);
        let member_pid = i64::from(member.id());
        unsafe { libc::kill(pid as libc::pid_t, libc::SIGKILL) };
        wait_zombie(pid);
        let member_reaper = Reaper::new(member, 0.0, true); // 멤버는 끝나는 대로 거둔다
        let reaper = Reaper::new(leader, 0.3, true);
        let d = dead_job(&root, Some(&record(pid, Some(&start))));
        let seen = Mutex::new(Vec::new());
        let v = judge_orphan(&d, XR_GRACE, &|l: &str| seen.lock().unwrap().push(l.to_string()));
        assert_eq!(v, Verdict::Confirmed);
        assert_eq!(seen.lock().unwrap().clone(), vec![format!("orphan #5: stopped process group {pid}")]);
        unsafe { libc::kill(member_pid as libc::pid_t, libc::SIGKILL) };
        member_reaper.now();
        reaper.now();
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn xr11_zombie_leader_alone_is_confirmed_once_it_is_reaped() {
        let root = scratch("xr11");
        let (leader, pid, start) = zombie_leader();
        let d = dead_job(&root, Some(&record(pid, Some(&start))));
        let seen = Mutex::new(Vec::new());
        let began = std::time::Instant::now();
        let reaper = Reaper::new(leader, 0.3, true);
        let v = judge_orphan(&d, XR_GRACE, &|l: &str| seen.lock().unwrap().push(l.to_string()));
        let done = std::time::Instant::now();
        assert_eq!(v, Verdict::Confirmed);
        assert!(reaper.at().is_some_and(|at| at <= done), "confirmed before the zombie was reaped");
        assert!((done - began).as_secs_f64() < 5.0);
        let lines = seen.lock().unwrap().clone();
        assert!(!lines.iter().any(|l| l.contains("not touching it")), "{lines:?}");
        reaper.now();
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn xr12_a_leader_that_ends_on_sigterm_and_is_reaped_later_is_confirmed() {
        let root = scratch("xr12");
        let mut leader = in_group(&["sleep", "30"], 0);
        let pid = i64::from(leader.id());
        let start = ident::process_start(pid).expect("the leader start");
        let reaped = Arc::new(Mutex::new(None));
        let slot = reaped.clone();
        let watcher = std::thread::spawn(move || {
            until("the leader to end", 10.0, &|| stat_of(pid).starts_with('Z'));
            std::thread::sleep(Duration::from_millis(300));
            *slot.lock().unwrap() = Some(std::time::Instant::now()); // 거두기 앞에 남긴다
            let _ = leader.wait();
        });
        let d = dead_job(&root, Some(&record(pid, Some(&start))));
        let spy = GroupSpy::new(false);
        let seen = Mutex::new(Vec::new());
        let v = judge_orphan_with(
            &d,
            XR_GRACE,
            &|l: &str| seen.lock().unwrap().push(l.to_string()),
            &ident::process_start,
            &|p, s| spy.send(p, s),
            &fresh(),
        );
        let done = std::time::Instant::now();
        assert_eq!(v, Verdict::Confirmed);
        assert_eq!(spy.signals(), vec![libc::SIGTERM]);
        assert!((done - spy.first_at()).as_secs_f64() < 5.0);
        assert!(reaped.lock().unwrap().is_some_and(|at| at <= done));
        assert_eq!(seen.lock().unwrap().clone(), vec![format!("orphan #5: stopped process group {pid}")]);
        let _ = watcher.join();
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn xr31_a_zombie_leader_nobody_reaps_in_the_wait_is_unknown() {
        let root = scratch("xr31");
        let (leader, pid, start) = zombie_leader();
        let reaper = Reaper::new(leader, 6.0, true);
        let d = dead_job(&root, Some(&record(pid, Some(&start))));
        let spy = GroupSpy::new(false);
        let seen = Mutex::new(Vec::new());
        let v = judge_orphan_with(
            &d,
            XR_GRACE,
            &|l: &str| seen.lock().unwrap().push(l.to_string()),
            &ident::process_start,
            &|p, s| spy.send(p, s),
            &fresh(),
        );
        let done = std::time::Instant::now();
        assert_eq!(v, Verdict::Unknown);
        assert!(reaper.at().is_none(), "the zombie was reaped before the verdict");
        assert_eq!(spy.signals(), vec![libc::SIGTERM]);
        let took = (done - spy.first_at()).as_secs_f64();
        assert!((2.0..5.0).contains(&took), "{took}");
        let want = format!("orphan #5: cannot signal process group {pid} — not touching it");
        assert_eq!(seen.lock().unwrap().clone(), vec![want]);
        reaper.now();
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn xr35_real_zombie_member_left_by_a_reaped_leader_is_confirmed() {
        let root = scratch("xr35z");
        let (mut leader, member, pid, start) = zombie_member_group();
        let _ = leader.kill();
        let _ = leader.wait();
        let d = dead_job(&root, Some(&record(pid, Some(&start))));
        let spy = GroupSpy::new(false);
        let seen = Mutex::new(Vec::new());
        let began = std::time::Instant::now();
        let reaper = Reaper::new(member, 0.3, true);
        let v = judge_orphan_with(
            &d,
            XR_GRACE,
            &|l: &str| seen.lock().unwrap().push(l.to_string()),
            &ident::process_start,
            &|p, s| spy.send(p, s),
            &fresh(),
        );
        let done = std::time::Instant::now();
        assert_eq!(v, Verdict::Confirmed);
        assert!(reaper.at().is_some_and(|at| at <= done), "confirmed before the member was reaped");
        assert!((done - began).as_secs_f64() < 5.0);
        assert_eq!(spy.signals(), Vec::<i32>::new());
        assert!(!seen.lock().unwrap().contains(&XR_LEADER_GONE.to_string()));
        reaper.now();
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(target_os = "macos")]
    #[test]
    fn xr37_real_zombie_member_left_after_the_leader_ends_during_the_read_is_confirmed() {
        let root = scratch("xr37z");
        let (leader, member, pid, start) = zombie_member_group();
        let reaper = Reaper::new(member, 0.3, false);
        let leader = Mutex::new(Some(leader));
        let read_then_reap = |_: i64| {
            if let Some(mut l) = leader.lock().unwrap().take() {
                let _ = l.kill();
                let _ = l.wait();
            }
            reaper.start();
            None
        };
        let d = dead_job(&root, Some(&record(pid, Some(&start))));
        let spy = GroupSpy::new(false);
        let seen = Mutex::new(Vec::new());
        let began = std::time::Instant::now();
        let v = judge_orphan_with(
            &d,
            XR_GRACE,
            &|l: &str| seen.lock().unwrap().push(l.to_string()),
            &read_then_reap,
            &|p, s| spy.send(p, s),
            &fresh(),
        );
        let done = std::time::Instant::now();
        assert_eq!(v, Verdict::Confirmed);
        assert!(reaper.at().is_some_and(|at| at <= done), "confirmed before the member was reaped");
        assert!((done - began).as_secs_f64() < 5.0);
        assert_eq!(spy.signals(), Vec::<i32>::new());
        let lines = seen.lock().unwrap().clone();
        assert!(!lines.iter().any(|l| l.contains("cannot verify process")), "{lines:?}");
        reaper.now();
        let _ = std::fs::remove_dir_all(&root);
    }

    // ── 등록 목록(RL14 · GAP1) ────────────────────────────────────────────────

    #[cfg(unix)]
    #[test]
    fn rl14_dead_sessions_go_to_previous_or_unverified_in_the_first_register() {
        let data = scratch("lists");
        let pid = spawn_group(&["sleep", "30"]);
        dead_folder(&data, &sid('1'), Some(&owner()));
        let held = dead_folder(&data, &sid('2'), Some(&owner()));
        std::fs::create_dir_all(held.join("jobs/5")).unwrap();
        let unknown = format!(r#"{{"pgid": {pid}, "start": "ps:yesterday"}}"#);
        std::fs::write(held.join("jobs/5/proc.json"), unknown).unwrap();
        let (seen, s) = prepare(&data);
        assert_eq!(s.register_lists(), Some((vec![sid('1')], vec![sid('2')])));
        let want = "dead session 22222222: process identity unknown — keeping its group held, \
                    checking again later";
        assert!(lines(&seen).iter().any(|l| l == want), "{:?}", lines(&seen));
        let verdicts = &s.dead.iter().find(|d| d.session_id == sid('2')).unwrap().verdicts;
        assert_eq!(verdicts, &vec![(5, Verdict::Unknown)]);
        kill_group(pid);
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn gap1_more_than_64_dead_sessions_go_oldest_first_and_the_rest_wait_on_disk() {
        let data = scratch("cap");
        let mut ids = Vec::new();
        for i in 0..70u32 {
            let id = format!("{:032x}", 1000 - i); // 이름순과 나이순을 뒤집는다
            let d = dead_folder(&data, &id, Some(&owner()));
            let wall = Value::Str(iso_exact(1_767_571_200.0 + f64::from(i)));
            let doc = json::dumps_sorted(&json::object(vec![("wall", wall)]));
            std::fs::write(d.join("ok_at.json"), doc).unwrap();
            ids.push(id);
        }
        let (_, mut s) = prepare(&data);
        let (previous, unverified) = s.register_lists().unwrap();
        assert_eq!(previous, ids[..SESSION_LIST_MAX].to_vec(), "not the 64 oldest, oldest first");
        assert!(unverified.is_empty());
        // 등록이 받은 64개만 지운다 — 나머지는 잠금만 놓고 다음 시작에
        s.settle_reported(&previous);
        for (i, id) in ids.iter().enumerate() {
            assert_eq!(data.join(SESSIONS_DIR).join(id).exists(), i >= SESSION_LIST_MAX, "{id}");
        }
        assert!(try_lock(&data.join(SESSIONS_DIR).join(&ids[69]).join("lock")).is_some());
        s.drop_own();
        assert!(!data.join(SESSIONS_DIR).join(sid('a')).exists());
        let _ = std::fs::remove_dir_all(&data);
    }

    // ── 못 읽는 죽은 세션 · 못 쓰는 owner.json(M5u PR3 P6-1 G1 · G2) ───────────────

    #[cfg(unix)]
    fn chmod(path: &Path, mode: u32) {
        use std::os::unix::fs::PermissionsExt;
        std::fs::set_permissions(path, std::fs::Permissions::from_mode(mode)).unwrap();
    }

    /// 락이 풀렸나. 같은 프로세스의 다른 시험이 fork 한 자식이 exec 하기 전까지는 fd 를 함께 쥐므로
    /// (close-on-exec 는 exec 때 닫힌다) 그 짧은 창을 기다린다
    fn freed(path: &Path) -> bool {
        let until = std::time::Instant::now() + Duration::from_secs(5);
        loop {
            if try_lock(path).is_some() {
                return true;
            }
            if std::time::Instant::now() >= until {
                return false;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
    }

    #[cfg(unix)]
    /// root 는 모드와 상관없이 읽는다 — 못 읽는 폴더를 만들 수 없다
    fn running_as_root() -> bool {
        unsafe { libc::geteuid() == 0 }
    }

    #[cfg(unix)]
    #[test]
    fn g1_a_dead_session_whose_jobs_folder_cannot_be_listed_stops_the_start() {
        // G1: 못 읽은 `jobs/` 는 빈 판정이 아니다. 빈 판정이면 `verified()` 가 참이 되어 D 가
        // previous 로 가고, 등록 뒤 `settle_reported` 가 폴더를 지우고 서버는 보류를 푼다. Python 은
        // `sorted(jobs.iterdir())` 의 PermissionError 로 시작이 멈춘다(remote_worker.py:2108)
        if running_as_root() {
            return;
        }
        let data = scratch("g1jobs");
        let pid = spawn_group(&["sleep", "30"]);
        let d = dead_folder(&data, &sid('1'), Some(&owner()));
        std::fs::create_dir_all(d.join("jobs/5")).unwrap();
        let start = ident::process_start(pid);
        std::fs::write(d.join("jobs/5/proc.json"), record(pid, start.as_deref())).unwrap();
        chmod(&d.join("jobs"), 0o300); // 들어갈 수는 있고 목록은 못 읽는다
        let (_, n) = notes();
        let got = SessionDir::prepare(&data, &sid('a'), owner(), 1.0, n);
        chmod(&d.join("jobs"), 0o700);
        let err = got.err().expect("started as if the unreadable dead session had no jobs");
        let want = format!("cannot read the worker session folder {}", d.join("jobs").display());
        assert!(err.starts_with(&want), "{err}");
        assert!(err.ends_with("(PermissionError)"), "{err}");
        assert!(d.join("jobs/5/proc.json").exists(), "the dead session's job folder is gone");
        assert!(ident::pid_alive(pid));
        // 시작이 멈추면 D 의 잠금도 놓는다 — 다음 시작이 다시 판정한다
        assert!(freed(&d.join("lock")), "the dead session stays locked");
        kill_group(pid);
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn g1_one_entry_that_cannot_be_read_fails_the_whole_listing() {
        // G1: 항목 하나의 오류(EIO 등)를 건너뛰면 그 잡의 판정이 빠진 채 D 가 「확인됨」이 된다
        let items = vec![
            Ok(PathBuf::from("b")),
            Err(io::Error::from_raw_os_error(libc::EIO)),
            Ok(PathBuf::from("a")),
        ];
        let got = sorted_paths(items.into_iter());
        assert!(got.as_ref().is_err_and(|e| e.raw_os_error() == Some(libc::EIO)), "{got:?}");
        let fine = sorted_paths(vec![Ok(PathBuf::from("b")), Ok(PathBuf::from("a"))].into_iter());
        assert_eq!(fine.unwrap(), vec![PathBuf::from("a"), PathBuf::from("b")]);
    }

    #[test]
    fn g1_a_job_folder_named_like_a_number_rust_cannot_hold_leaves_the_session_unknown() {
        // P6-1 LOW(G1 과 같은 원인): Python `name.isdigit()` 가 받는 이름인데 u64 로 못 읽는 것 —
        // u64 를 넘는 수, ASCII 가 아닌 숫자. 판정 없이 건너뛰면 D 가 「확인됨」이 된다. 「모름」 이다
        for (case, name) in [("too big", "18446744073709551616"), ("arabic-indic", "\u{663}")] {
            let data = scratch("g1names");
            let d = dead_folder(&data, &sid('1'), Some(&owner()));
            std::fs::create_dir_all(d.join("jobs").join(name)).unwrap();
            let (seen, mut s) = prepare(&data);
            assert_eq!(s.register_lists(), Some((vec![], vec![sid('1')])), "{case}");
            let want = "dead session 11111111: process identity unknown — keeping its group held, \
                        checking again later";
            assert!(lines(&seen).iter().any(|l| l == want), "{case}: {:?}", lines(&seen));
            s.settle_reported(&[sid('1')]);
            assert!(d.join("jobs").join(name).exists(), "{case}: deleted a session it could not judge");
            let _ = std::fs::remove_dir_all(&data);
        }
        // 숫자가 아닌 이름은 Python 처럼 건너뛴다 — 잡 폴더가 아니다
        let data = scratch("g1names");
        let d = dead_folder(&data, &sid('1'), Some(&owner()));
        std::fs::create_dir_all(d.join("jobs/notes")).unwrap();
        let (_, s) = prepare(&data);
        assert_eq!(s.register_lists(), Some((vec![sid('1')], vec![])));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn g2_an_owner_file_that_cannot_be_written_stops_the_start() {
        // G2: `owner.json` 없이 시작하면 크래시 뒤 다음 시작이 그 폴더를 주인 없음(남의 것)으로 보고
        // 판정하지 않는다 — 그 잡들의 그룹이 주인 없이 남는다. Python 은 `_save_json` 의 예외로 시작이
        // 멈춘다(remote_worker.py:2095)
        let data = scratch("g2owner");
        let own = data.join(SESSIONS_DIR).join(sid('a'));
        std::fs::create_dir_all(own.join("owner.json").join("x")).unwrap(); // 파일 자리에 폴더
        let (seen, n) = notes();
        let got = SessionDir::prepare(&data, &sid('a'), owner(), 1.0, n);
        let err = got.err().expect("started without its owner.json");
        let want = format!("cannot write the worker session file {}", own.join("owner.json").display());
        assert!(err.starts_with(&want), "{err}");
        assert!(lines(&seen).is_empty(), "{:?}", lines(&seen));
        // 제 폴더의 잠금은 놓는다
        assert!(freed(&own.join("lock")), "its own folder stays locked");
        let _ = std::fs::remove_dir_all(&data);
    }

    // ── 잡 폴더(RL44) · 죽은 세션 큐(RW3 · P6-1 G1 · batch-5) ─────────────────────

    #[test]
    fn rl44_a_finish_without_group_gone_keeps_the_folder_for_the_next_process() {
        let data = scratch("keep");
        let (_, s) = prepare(&data);
        let jobs = [(1, true, None), (2, true, Some(false)), (3, true, Some(true)), (4, false, None)];
        for (job, irreversible, gone) in jobs {
            s.write_claim(job, irreversible, Some(90)).unwrap();
            s.job_finished(job, irreversible, gone);
            s.forget_job_dir(job);
        }
        let kept: Vec<bool> = (1..=4).map(|j| s.job_dir(j).exists()).collect();
        assert_eq!(kept, vec![true, true, false, false]);
        let _ = std::fs::remove_dir_all(&data);
    }

    fn dead_with_job(data: &Path, id: &str, outbox: Option<&[u8]>, stream: &[u8]) -> PathBuf {
        let d = dead_folder(data, id, Some(&owner()));
        let job = d.join("jobs/7");
        std::fs::create_dir_all(&job).unwrap();
        if let Some(b) = outbox {
            std::fs::write(job.join(OUTBOX_FILE), b).unwrap();
        }
        std::fs::write(job.join(STREAM_FILE), stream).unwrap();
        job
    }

    #[test]
    fn rw3_an_unreadable_dead_queue_is_set_aside_with_one_line_and_its_spool_kept() {
        for (case, outbox, why) in [
            ("missing", None, "missing"),
            ("empty", Some(&b""[..]), "empty"),
            ("cut", Some(&b"{\"acked\": 3, \"fin"[..]), "not readable JSON"),
        ] {
            let data = scratch(case);
            let id = sid('5');
            let job = dead_with_job(&data, &id, outbox, b"spooled\n");
            let (seen, s) = prepare(&data);
            assert!(s.dead_queues().unwrap().is_empty(), "{case}");
            let dest = data.join(SESSIONS_DIR).join(format!("unreadable-{id}-7"));
            assert_eq!(std::fs::read(dest.join(STREAM_FILE)).unwrap(), b"spooled\n", "{case}");
            assert!(!job.join(STREAM_FILE).exists());
            let said: Vec<String> =
                lines(&seen).into_iter().filter(|l| l.contains("outbox unreadable")).collect();
            let want = format!(
                "dead session 55555555 job #7: outbox unreadable ({why}) — the job will close as \
                 restarted-without-job; spool kept in {}",
                dest.display()
            );
            assert_eq!(said, vec![want], "{case}");
            let _ = std::fs::remove_dir_all(&data);
        }
    }

    #[test]
    fn rw3_a_readable_dead_queue_is_not_set_aside_and_a_done_one_is_skipped() {
        let data = scratch("readable");
        let id = sid('6');
        let queued = golden("finish_queued/jobs/1/outbox.json");
        let job = dead_with_job(&data, &id, Some(queued.as_bytes()), b"before\nafter\n");
        let other = dead_folder(&data, &sid('7'), Some(&owner())).join("jobs/9");
        std::fs::create_dir_all(&other).unwrap();
        std::fs::write(other.join(OUTBOX_FILE), r#"{"done": true}"#).unwrap();
        let nothing = dead_folder(&data, &sid('8'), Some(&owner())).join("jobs/3");
        std::fs::create_dir_all(&nothing).unwrap();
        let (seen, s) = prepare(&data);
        let queues = s.dead_queues().unwrap();
        let got: Vec<(String, u64)> =
            queues.iter().map(|(i, j, _)| (s.dead[*i].session_id.clone(), *j)).collect();
        assert_eq!(got, vec![(id.clone(), 7)]);
        assert!(job.join(OUTBOX_FILE).exists() && job.join(STREAM_FILE).exists());
        let (_, _, ob) = &queues[0];
        let (acked, length) = {
            let st = ob.state();
            (st.acked, st.length)
        };
        assert_eq!((acked, length), (7, 13));
        assert!(!lines(&seen).iter().any(|l| l.contains("outbox unreadable")), "{:?}", lines(&seen));
        // 죽은 세션의 큐는 저장 실패를 `dead session <D> #N` 으로 말한다
        std::fs::remove_dir_all(&job).unwrap();
        std::fs::write(&job, "").unwrap(); // 폴더 자리에 파일 — 저장이 실패한다
        ob.save();
        let head = "dead session 66666666 #7 report: cannot save outbox.json";
        assert!(lines(&seen).iter().any(|l| l.starts_with(head)), "{:?}", lines(&seen));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[cfg(unix)]
    #[test]
    fn rw3_a_folder_that_cannot_be_synced_is_said_once_per_process() {
        let data = scratch("dirsync");
        let (seen, s) = prepare(&data);
        crate::outbox::hooks::FAIL_DIR_SYNC.with(|c| c.set(Some(libc::EINVAL)));
        s.write_claim(8, false, Some(90)).unwrap();
        s.write_proc(8, None).unwrap();
        crate::outbox::hooks::FAIL_DIR_SYNC.with(|c| c.set(None));
        let said: Vec<String> = lines(&seen).into_iter().filter(|l| l.contains("cannot sync")).collect();
        let want = "session folder: cannot sync a folder to disk (Invalid argument) — an OS crash may \
                    lose the last saved report";
        assert_eq!(said, vec![want.to_string()]);
        assert!(outbox::read_json(&s.job_dir(8).join("claim.json")).is_some());
        let _ = std::fs::remove_dir_all(&data);
    }
}
