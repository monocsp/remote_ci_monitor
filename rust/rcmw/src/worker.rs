//! `rcmw run` — 원격 워커 프로세스(M5u PR4, Python `remote_worker.RemoteWorker` 의 짝).
//!
//! 앞단 `rcm worker` 가 검사한 설정을 넘기기 fd 로 받는다(§4.4). 이 판은 기동까지다: 넘기기 읽기,
//! 기동 등록과 그 거절 표(벡터 `refused` 의 register 행), 버전 409 의 다시 실행(RL13 · RL32 ·
//! 결정 393). 잡 고리(heartbeat · claim · 자재화 · 러너 · 보내기 · 감시 틱)는 다음 라운드가 잇는다.
//!
//! 끝낼 때의 줄은 Python `cmd_worker` 처럼 `rcm: <문장>` 이고 워커 로그 줄은 `[rcm worker] <문장>`
//! 이다 — e2e 가 같은 글을 단언한다(벡터 `log_contract`).

use std::collections::{BTreeMap, BTreeSet, HashMap, HashSet};
use std::ffi::OsString;
use std::io::Write;
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicBool, AtomicI32, AtomicI64, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use crate::client::{ClientError, WorkerClient};
use crate::handoff::{self, Handoff};
use crate::outbox::JobOutbox;
use crate::outbox::json::{self, Value};
use crate::restart;
use crate::runner::{self, RunFailure, RunOptions, RunSpec, RunnerError, SpawnRefused};
use crate::sender::{self, Dead, Event, JobSender, Proc, lock};
use crate::session::{self, Notes, SessionDir, Verdict};
use crate::tree;
use crate::watchdog::{self, Watched};

/// Python `remote_worker.FENCED`
pub const FENCED: &str = "replaced by a newer worker process with the same token — stopping";
/// 옛 서버(프로토콜 1)의 종료 코드(Python `EXIT_PROTOCOL`)
pub const EXIT_PROTOCOL: i32 = 3;
/// 기동 등록이 닿지 않을 때 다시 해 보는 간격(Python `REGISTER_RETRY_SECONDS`)
pub const REGISTER_RETRY: Duration = Duration::from_secs(5);
/// 버전 글의 상한(Python `follow.VERSION_MAX`)
pub const VERSION_MAX: usize = 64;

/// 끝내는 이유 — 메시지(있으면 `rcm: ` 를 붙여 stderr)와 종료 코드
#[derive(Debug, Clone, PartialEq)]
pub struct Exit {
    pub code: i32,
    pub message: String,
}

impl Exit {
    pub fn new(code: i32, message: impl Into<String>) -> Exit {
        Exit { code, message: message.into() }
    }
}

/// 워커 로그 한 줄(`[rcm worker] …`)
pub fn log_line(msg: &str) {
    let mut err = std::io::stderr().lock();
    let _ = writeln!(err, "[rcm worker] {msg}");
    let _ = err.flush();
}

/// Python `follow.valid_version` — `[0-9]+(\.[0-9]+)*([.+-][0-9A-Za-z]+)*`, 64자 이하
pub fn valid_version(v: &str) -> bool {
    if v.is_empty() || v.len() > VERSION_MAX {
        return false;
    }
    let b = v.as_bytes();
    let mut i = 0;
    let digits = |i: &mut usize| {
        let s = *i;
        while *i < b.len() && b[*i].is_ascii_digit() {
            *i += 1;
        }
        *i > s
    };
    if !digits(&mut i) {
        return false;
    }
    // (\.[0-9]+)* — 다음이 '.' 이고 그 뒤가 숫자들이면 먹는다. 아니면 꼬리 갈래로 넘긴다
    while i < b.len() && b[i] == b'.' {
        let mut j = i + 1;
        if digits(&mut j) && (j == b.len() || matches!(b[j], b'.' | b'+' | b'-')) {
            i = j;
        } else {
            break;
        }
    }
    // ([.+-][0-9A-Za-z]+)*
    while i < b.len() {
        if !matches!(b[i], b'.' | b'+' | b'-') {
            return false;
        }
        let s = i + 1;
        let mut j = s;
        while j < b.len() && b[j].is_ascii_alphanumeric() {
            j += 1;
        }
        if j == s {
            return false;
        }
        i = j;
    }
    true
}

/// 기동에 필요한 바깥 것 — 시험은 가짜를 준다
pub struct StartEnv<'a> {
    /// `RCM_WORKER_RESTARTED_AT` 의 값
    pub restarted_at: Option<String>,
    /// 지금(epoch 초)
    pub now: f64,
    /// exec 할 env
    pub environ: Vec<(OsString, OsString)>,
    pub execve: restart::Execve<'a>,
    pub log: &'a mut dyn FnMut(&str),
    /// 닿지 않을 때 기다림. true 면 멈춤 신호를 받았다
    pub wait: &'a mut dyn FnMut(Duration) -> bool,
}

/// 버전 409 의 `server_version` 이 형식 검사를 지나고 이 빌드와 다르면 그 값(Python
/// `_raise_for_version`). 틀린 값은 로그 한 줄 뒤 None — 평범한 409 로 끝난다
fn follow_version(e: &ClientError, log: &mut dyn FnMut(&str)) -> Option<String> {
    let v = e.body.get("server_version")?;
    if *v == Value::Null {
        return None;
    }
    match v.as_str() {
        Some(s) if valid_version(s) => (s != crate::VERSION).then(|| s.to_string()),
        _ => {
            log("ignoring a malformed server_version from the server");
            None
        }
    }
}

/// 기동 등록이 버전 409 를 받았다(M5q ②, 결정 393). 따라가면 `restart` 로 exec 한다 — 돌아오면
/// 실패라 `restart failed` 와 종료 1. 따라가지 않으면 409 문장(+ 이유 꼬리)과 종료 2
fn follow_409(h: &Handoff, e: &ClientError, version: &str, env: &mut StartEnv) -> Exit {
    if !h.following {
        let msg = match &h.follow_tail {
            Some(tail) if !tail.is_empty() => format!("{} · {tail}", e.message),
            _ => e.message.clone(),
        };
        return Exit::new(2, msg);
    }
    if restart::window_open(env.restarted_at.as_deref(), env.now) {
        // 300초 안에 이미 다시 실행했다 — 고리를 막고 감독자에게 맡긴다
        return Exit::new(2, format!("{} · not following: already following v{}", e.message, crate::VERSION));
    }
    (env.log)(&format!("register: server runs v{version} — following"));
    let err = restart::exec(&h.restart, &env.environ, env.now as u64, env.execve); // mutcheck: rs-m5q-worker-follow-not-a-worker-exit
    (env.log)(&format!("restart failed: {}", strerror(&err)));
    Exit::new(1, "")
}

/// Python `OSError.strerror` 꼴(`No such file or directory`)
fn strerror(e: &std::io::Error) -> String {
    crate::outbox::strerror(e).unwrap_or_else(|| e.to_string())
}

/// 기동 등록(Python `RemoteWorker.register` 의 거절 표 + `cmd_worker` 의 `WorkerFollow`).
/// 성공하면 등록 답. 끝내야 하면 `Exit`. 따라가야 하면 `restart` 로 exec 하고 돌아오지 않는다
pub fn start_register(client: &WorkerClient, h: &Handoff, name: &str, env: &mut StartEnv) -> Result<Value, Exit> {
    register_with(client, h, name, env, &[], &[])
}

/// 등록 고리(Python `RemoteWorker.register`) — `previous` · `unverified` 는 첫 등록만 싣는다
pub fn register_with(
    client: &WorkerClient,
    h: &Handoff,
    name: &str,
    env: &mut StartEnv,
    previous: &[String],
    unverified: &[String],
) -> Result<Value, Exit> {
    loop {
        match client.register(&h.pool, h.lanes, Some(name), crate::VERSION, None, previous, unverified) {
            Ok(out) => return Ok(out),
            Err(e) => {
                if e.status == 409 && e.code() == Some("session_fenced") {
                    return Err(Exit::new(0, FENCED));
                }
                if e.status == 409 && e.code() == Some("protocol_required") {
                    return Err(Exit::new(EXIT_PROTOCOL, e.message));
                }
                if e.status == 403 {
                    return Err(Exit::new(2, format!("{} (rcm token add NAME --worker on the server)", e.message)));
                }
                if e.status == 401 {
                    return Err(Exit::new(2, format!("{} — set RCM_WORKER_TOKEN", e.message)));
                }
                if e.status == 409 {
                    if let Some(version) = follow_version(&e, env.log) {
                        return Err(follow_409(h, &e, &version, env));
                    }
                }
                if e.status != 0 {
                    // 3xx 도 여기 — 따르지 않고(Q11 (a)) 그 상태의 거절로 끝난다(Python 의 5xx 와 같은 자리)
                    return Err(Exit::new(2, e.message));
                }
                (env.log)(&format!("register: {} — retrying in {}s", e.message, REGISTER_RETRY.as_secs()));
                if (env.wait)(REGISTER_RETRY) {
                    return Err(Exit::new(0, "stopped before registering"));
                }
            }
        }
    }
}

fn epoch_now() -> f64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs_f64()).unwrap_or(0.0)
}

// ── 워커 프로세스(Python `RemoteWorker`) ────────────────────────────────────

/// 빈 204 가 이보다 빨리 오면 이만큼 쉰다
pub const CLAIM_MIN_INTERVAL: f64 = 1.0;
/// 503 · 연결 실패 뒤 다시 claim 하기까지
pub const RETRY_WAIT_SECONDS: f64 = 2.0;
pub const STOP_SUMMARY: &str = "worker stopped";
pub const PROTOCOL_OLD_SERVER: &str =
    "the server speaks worker protocol 1 — upgrade rcm on the server (this worker needs protocol 2)";
/// 죽은 세션 D 의 큐가 서버 오류를 받는 시간이 이만큼이면 큐를 디스크에 둔 채 등록한다(결정 337)
pub const DEAD_SESSION_WAIT_SECONDS: f64 = 300.0;
/// 상한에 닿은 뒤 빚진 finish 를 기다리는 상한(백오프 한 번 + 요청 두 번)
pub const OWED_FINISH_WAIT_SECONDS: f64 = sender::BACKOFF_MAX_SECONDS + 2.0 * 15.0;
pub const WORKSPACE_KEEP_DAYS: u64 = 7;
/// 이 세션의 finish 가 서버에 이미 기록된 끝 상태(W4 첫 행)
const FINISH_RECORDED: [&str; 5] = ["succeeded", "failed", "timed_out", "retried", "exhausted"];
/// 원격 claim 된 잡이 될 수 없는 상태(서버 버그 신호)
const NOT_CLAIMED: [&str; 4] = ["expired", "scheduled", "queued", "uploading"];

/// Python `_fmt_seconds`
pub fn fmt_seconds(seconds: f64) -> String {
    let s = seconds.max(0.0) as u64;
    if s < 60 {
        format!("{s}s")
    } else if s < 3600 {
        format!("{}m {:02}s", s / 60, s % 60)
    } else {
        format!("{}h {:02}m", s / 3600, (s % 3600) / 60)
    }
}

/// Python `_iso` — `%Y-%m-%dT%H:%M:%SZ`
pub fn iso_z(epoch: f64) -> String {
    let full = session::iso_exact(epoch.floor());
    format!("{}Z", &full[..19])
}

/// Python `str(v)` — 프리셋 env 의 값
fn py_str(v: &Value) -> String {
    match v {
        Value::Str(s) => s.clone(),
        Value::Bool(b) => (if *b { "True" } else { "False" }).into(),
        Value::Int(n) => n.to_string(),
        Value::BigInt(s) => s.clone(),
        Value::Float(f) => json::py_float_repr(*f),
        Value::Null => "None".into(),
        other => json::dumps_sorted(other),
    }
}

fn int_of(v: Option<&Value>) -> Option<i128> {
    v.and_then(Value::as_strict_int)
}

/// Python `outcome._norm_path` 의 보이지 않는 문자
fn invisible(c: char) -> bool {
    let u = c as u32;
    u <= 0x1f
        || (0x7f..=0x9f).contains(&u)
        || u == 0x061c
        || (0x200b..=0x200f).contains(&u)
        || (0x2028..=0x202e).contains(&u)
        || (0x2060..=0x2064).contains(&u)
        || (0x2066..=0x2069).contains(&u)
        || u == 0xfeff
}

fn norm_path(s: &str) -> String {
    s.chars().filter(|c| !invisible(*c)).collect::<String>().replace('\\', "/")
}

/// Python `outcome._clean_member` — 아카이브 멤버 이름의 마지막 이름만(60자)
pub fn clean_member(v: &str) -> Option<String> {
    let norm = norm_path(v);
    let name = norm.split('/').filter(|p| !p.is_empty() && *p != "." && *p != "..").last()?.trim().to_string();
    (!name.is_empty()).then(|| name.chars().take(60).collect())
}

fn class_ok(s: &str) -> bool {
    let b = s.as_bytes();
    !b.is_empty() && b.len() <= 40 && b[0].is_ascii_uppercase() && b.iter().all(u8::is_ascii_alphanumeric)
}

fn name_ok(s: &str) -> bool {
    let b = s.as_bytes();
    !b.is_empty()
        && b.len() <= 60
        && b[0].is_ascii_alphanumeric()
        && b.iter().all(|c| c.is_ascii_alphanumeric() || b"._@:+-".contains(c))
}

/// Python `outcome.summary` 의 인자 고르기(`clean_args`, 엄하지 않게) — 모양이 틀린 값은 버린다
pub fn clean_args(code: &str, args: &[(String, Value)]) -> Vec<(String, Value)> {
    let mut out = Vec::new();
    for (k, v) in args {
        let kept = match (code, k.as_str(), v) {
            (_, _, Value::Null) => None,
            ("snapshot_rejected", "kind", Value::Str(s)) => {
                let s = s.trim();
                (crate::tar::KINDS.contains(&s) || class_ok(s)).then(|| Value::Str(s.into()))
            }
            ("snapshot_rejected", "member", Value::Str(s)) => clean_member(s).map(Value::Str),
            ("tool_missing", "tool", Value::Str(s)) => {
                let n = norm_path(s);
                let name: String = n.rsplit('/').next().unwrap_or("").trim().chars().take(120).collect();
                (!name.is_empty()).then_some(Value::Str(name))
            }
            ("preset_missing", "preset", Value::Str(s)) | ("repo_missing", "repo", Value::Str(s)) => {
                let s = s.trim();
                name_ok(s).then(|| Value::Str(s.into()))
            }
            ("repo_missing", "where", Value::Str(s)) => Some(Value::Str(s.clone())),
            (_, "error", Value::Str(s)) => {
                let s = s.trim();
                class_ok(s).then(|| Value::Str(s.into()))
            }
            (_, "status" | "seconds", Value::Int(n)) if (-(1i128 << 31)) < *n && *n < (1i128 << 31) => Some(Value::Int(*n)),
            _ => None,
        };
        if let Some(v) = kept {
            out.push((k.clone(), v));
        }
    }
    out
}

fn arg<'a>(args: &'a [(String, Value)], key: &str) -> Option<&'a Value> {
    args.iter().find(|(k, _)| k == key).map(|(_, v)| v)
}

fn arg_text(args: &[(String, Value)], key: &str) -> String {
    match arg(args, key) {
        Some(v) => py_str(v),
        None => "?".into(),
    }
}

/// `outcome.REJECT_KINDS`
fn reject_text(kind: &str) -> String {
    match kind {
        "absolute_path" => "absolute path in archive",
        "escapes_workspace" => "member escapes the workspace",
        "link_outside" => "link points outside the workspace",
        "absolute_link" => "absolute link target in archive",
        "special_file" => "device or special file in archive",
        "not_a_tarball" => "not a valid tar.gz",
        "unsupported_compression" => "unsupported compression",
        "truncated" => "truncated archive",
        "unreadable" => "unreadable archive",
        other => return other.to_string(),
    }
    .to_string()
}

/// Python `outcome.summary(code, **args)` 의 문장 — 이 워커가 내는 코드만. 서버는 코드로 다시
/// 그린다(`remote_workers._preflight_summary`)
pub fn summary_text(code: &str, args: &[(String, Value)]) -> String {
    match code {
        "preset_missing" => format!("preset '{}' is no longer configured", arg_text(args, "preset")),
        "tool_missing" => format!("required tool {} is missing", arg_text(args, "tool")),
        "snapshot_rejected" => {
            let kind = reject_text(&arg_text(args, "kind"));
            match arg(args, "member").and_then(Value::as_str) {
                Some(m) if !m.is_empty() => format!("snapshot rejected: {kind}: {m}"),
                _ => format!("snapshot rejected: {kind}"),
            }
        }
        "snapshot_download_failed" => match arg(args, "status") {
            Some(s) => format!("cannot download the snapshot from the server (HTTP {})", py_str(s)),
            None => "cannot download the snapshot from the server".into(),
        },
        "launch_executable_missing" => "the preset's command was not found".into(),
        "launch_permission_denied" => "the preset's command is not executable".into(),
        "launch_failed" => format!("the preset's command could not be started ({})", arg_text(args, "error")),
        "log_unavailable" => format!("the job log file could not be opened ({})", arg_text(args, "error")),
        "workspace_failed" => match arg(args, "error") {
            Some(e) => format!("the workspace could not be prepared ({})", py_str(e)),
            None => "the workspace could not be prepared".into(),
        },
        "repo_missing" => {
            if arg(args, "where").and_then(Value::as_str) == Some("worker") {
                format!("repo '{}' is not configured on this worker", arg_text(args, "repo"))
            } else {
                format!("repo '{}' is no longer configured", arg_text(args, "repo"))
            }
        }
        "snapshot_unreachable" => "the worker could not reach the server for the snapshot".into(),
        "worker_self_stopped" => {
            format!("worker stopped the job itself after {}s without the server", arg_text(args, "seconds"))
        }
        other => other.into(),
    }
}

/// `(문장, 코드, 인자)` — Python `outcome.summary`
fn outcome_summary(code: &str, args: &[(String, Value)]) -> (String, String, Vec<(String, Value)>) {
    let clean = clean_args(code, args);
    (summary_text(code, &clean), code.to_string(), clean)
}

/// Python `PHASE_MATERIALIZING`
pub const PHASE_MATERIALIZING: &str = "materializing";

/// 실행되지 못한 잡의 산출물 처분(`_disposition(CollectResult(skipped, not_run))`)
fn not_run() -> Value {
    json::object(vec![
        ("state", Value::Str("skipped".into())),
        ("bundle_sha256", Value::Null),
        ("file_count", Value::Int(0)),
        ("total_bytes", Value::Int(0)),
        ("skipped_count", Value::Int(0)),
        ("reason_code", Value::Str("not_run".into())),
        ("reason_args", Value::Null),
    ])
}

/// 시계 — 시험은 손으로 민다
pub struct Clock {
    pub wall: Box<dyn Fn() -> f64 + Send + Sync>,
    pub mono: Box<dyn Fn() -> f64 + Send + Sync>,
}

impl Default for Clock {
    fn default() -> Clock {
        Clock { wall: Box::new(runner::wall), mono: Box::new(runner::monotonic) }
    }
}

/// 잡 하나의 관찰자(Python `_RemoteObserver`)
pub struct Observed {
    worker: Arc<Worker>,
    pub job_id: u64,
    pub outbox: Arc<JobOutbox>,
    pub sender: Arc<JobSender>,
    pub irreversible: bool,
    /// claim 에 얼린 G_J
    pub grace_seconds: Option<i64>,
    pub grace_j: i64,
    pub self_stop: AtomicBool,
    pub self_stop_seconds: AtomicI64,
    pub closed_stop: AtomicBool,
    pub closed_state: Mutex<Option<String>>,
    pub launching: AtomicBool,
    pub finish_sent: AtomicBool,
    last_wake: Mutex<f64>,
}

impl Observed {
    fn final_flush(&self) {
        self.sender.wake.set();
    }

    /// W4 표 — 서버 상태는 이미 정해졌고 워커의 finish 는 확인으로만 쓰인다
    pub fn server_closed(&self, state: &str, had_cancel: bool) {
        *lock(&self.closed_state) = Some(state.to_string());
        if FINISH_RECORDED.contains(&state) || state == "cancelled" {
            self.closed_stop.store(true, Ordering::SeqCst); // mutcheck: rs-closed-by-server-cancels
        } else if state == "lost" && (self.irreversible || had_cancel) { // mutcheck: rs-job-closed-kills-running
            // 표식 잡 · 취소 요청이 있던 잡만 멈춘다. 일반 잡은 계속 돈다(결정 253 · 322)
            self.closed_stop.store(true, Ordering::SeqCst);
        }
    }
}

impl runner::Observer for Observed {
    fn phase(&self, phase: &str) {
        self.outbox.state().phase = Some(phase.to_string());
        self.outbox.save();
        self.sender.wake.set();
    }

    fn output(&self, data: &[u8]) -> Result<(), String> {
        // 스풀에 덧붙이고 돌아온다 — 펌프를 네트워크로 막지 않는다(RL5)
        self.outbox.append(data); // mutcheck: rs-log-sent-in-the-pump
        let now = self.worker.mono();
        let mut last = lock(&self.last_wake);
        if self.outbox.pending() >= sender::batch_bytes() || now - *last >= sender::LOG_FLUSH_SECONDS {
            *last = now;
            self.sender.wake.set();
        }
        Ok(())
    }

    fn should_cancel(&self) -> bool {
        lock(&self.worker.st).cancel_requested.contains(&self.job_id) || self.closed_stop.load(Ordering::SeqCst)
    }

    fn should_stop(&self) -> bool {
        self.worker.stopping.is_set() || self.self_stop.load(Ordering::SeqCst)
    }

    fn spawning(&self) -> Result<(), SpawnRefused> {
        self.launching.store(true, Ordering::SeqCst);
        if let Err(e) = self.worker.write_proc(self.job_id, None) {
            let class = runner::error_class(e.raw_os_error());
            self.worker.log(&format!("#{} session folder: {class}", self.job_id));
            if self.irreversible { // mutcheck: rs-spawning-record-missing-still-spawns
                let why = crate::outbox::strerror(&e).unwrap_or_else(|| e.to_string());
                let mut err = RunnerError::new("launch_failed", format!("cannot record the process in the worker session folder: {why}"));
                err.args.push(("error".into(), class.into()));
                return Err(SpawnRefused::Runner(err));
            }
        }
        Ok(())
    }

    fn spawned(&self, pid: i32) -> Result<(), String> {
        // 실패해도 잡은 멈추지 않는다 — 「띄우는 중」 기록이 남아 다음 프로세스는 「모름」으로 읽는다
        if let Err(e) = self.worker.write_proc(self.job_id, Some(i64::from(pid))) { // mutcheck: rs-spawned-record-error-escapes
            self.worker.log(&format!("#{} session folder: {}", self.job_id, runner::error_class(e.raw_os_error())));
        }
        Ok(())
    }
}

#[derive(Default)]
struct St {
    running: BTreeMap<u64, u32>,
    cancel_requested: HashSet<u64>,
    paused: bool,
    claim_seq: u64,
    open_claims: BTreeSet<u64>,
    hb_seq: u64,
    hb_applied: u64,
    observers: HashMap<u64, Arc<Observed>>,
    senders: HashMap<u64, Arc<JobSender>>,
    lane_queues: HashMap<u32, Arc<JobSender>>,
    heartbeat_seconds: i64,
    claim_wait_seconds: u64,
    timeout_seconds: i64,
}

impl St {
    /// 열린 claim 이 있으면 `min(열린 것) − 1`, 없으면 마지막 번호(결정 339-a)
    fn claims_settled(&self) -> u64 {
        match self.open_claims.iter().next() {
            Some(first) => first - 1,
            None => self.claim_seq,
        }
    }
}

#[derive(Default)]
struct Hb {
    failures: u64,
    unregistered: u64,
    inflight: u32,
    skipped: u64,
}

pub struct Worker {
    pub h: Handoff,
    pub client: Arc<WorkerClient>,
    pub stopping: Event,
    fenced: AtomicBool,
    pub exit_code: AtomicI32,
    log_fn: Arc<dyn Fn(&str) + Send + Sync>,
    clock: Clock,
    st: Mutex<St>,
    hb: Mutex<Hb>,
    session: Mutex<Option<SessionDir>>,
    rereg: Mutex<()>,
    redirect_at: Mutex<Option<f64>>,
    dead_dropped: Mutex<HashSet<String>>,
    rand: Mutex<u64>,
    name: Mutex<String>,
    /// `RCM_WORKER_RESTARTED_AT`
    pub restarted_at: Option<String>,
}

impl Worker {
    pub fn new(h: Handoff, client: WorkerClient, name: String, log: Arc<dyn Fn(&str) + Send + Sync>, clock: Clock) -> Arc<Worker> {
        let seed = client.session_id.bytes().fold(0x9e37_79b9_7f4a_7c15u64, |a, b| a.rotate_left(5) ^ u64::from(b)) | 1;
        Arc::new(Worker {
            h,
            client: Arc::new(client),
            stopping: Event::new(),
            fenced: AtomicBool::new(false),
            exit_code: AtomicI32::new(0),
            log_fn: log,
            clock,
            st: Mutex::new(St { heartbeat_seconds: 5, claim_wait_seconds: 20, timeout_seconds: 60, ..St::default() }),
            hb: Mutex::new(Hb::default()),
            session: Mutex::new(None),
            rereg: Mutex::new(()),
            redirect_at: Mutex::new(None),
            dead_dropped: Mutex::new(HashSet::new()),
            rand: Mutex::new(seed),
            name: Mutex::new(name),
            restarted_at: std::env::var("RCM_WORKER_RESTARTED_AT").ok(),
        })
    }

    pub fn session_id(&self) -> &str {
        &self.client.session_id
    }

    fn data(&self) -> &Path {
        &self.h.data_dir
    }

    /// `[base, 2 × base)` 의 대기 — 빈 204 를 받은 레인들이 같은 격자에 묶이지 않게(M5f §15-C4)
    fn backoff(&self, base: f64) -> f64 {
        let mut x = lock(&self.rand);
        *x ^= *x << 13;
        *x ^= *x >> 7;
        *x ^= *x << 17;
        let r = (*x >> 11) as f64 / (1u64 << 53) as f64;
        base + r * base // mutcheck: rs-claim-backoff-no-jitter
    }

    fn heartbeat_seconds(&self) -> i64 {
        lock(&self.st).heartbeat_seconds
    }

    fn floor(&self) -> i64 {
        let st = lock(&self.st);
        watchdog::connected_age_floor(st.timeout_seconds, st.heartbeat_seconds)
    }

    pub fn ok_at(&self) -> Option<(f64, f64)> {
        lock(&self.session).as_ref().and_then(SessionDir::ok_at)
    }

    fn write_proc(&self, job_id: u64, pid: Option<i64>) -> std::io::Result<()> {
        match lock(&self.session).as_ref() {
            Some(s) => s.write_proc(job_id, pid),
            None => Ok(()),
        }
    }

    fn job_dir(&self, job_id: u64) -> Option<PathBuf> {
        lock(&self.session).as_ref().map(|s| s.job_dir(job_id))
    }

    // ── 등록 ──

    fn apply_register(&self, out: &Value) {
        let int = |k: &str, d: i64| out.get(k).and_then(Value::as_py_int).filter(|n| *n != 0).map(|n| n as i64).unwrap_or(d);
        {
            let mut st = lock(&self.st);
            st.heartbeat_seconds = int("heartbeat_seconds", 5).max(1);
            st.claim_wait_seconds = int("claim_wait_seconds", 20).max(0) as u64;
            st.timeout_seconds = int("worker_timeout_seconds", 60);
        }
        if let Some(n) = out.get("name").and_then(Value::as_str).filter(|n| !n.is_empty()) {
            *lock(&self.name) = n.to_string();
        }
        let name = lock(&self.name).clone();
        match out.get("fenced_sessions") {
            Some(Value::Null) => self.log(&format!( // mutcheck: rs-replaced-unknown-silent
                "the server restarted recently and cannot tell whether this replaced another process of worker {name} — if a service worker with this token was running, it has stopped and will not start again by itself"
            )),
            Some(Value::Int(n)) if *n > 0 => {
                let noun = if *n == 1 { "process" } else { "processes" };
                self.log(&format!( // mutcheck: rs-replaced-service-silent
                    "replaced {n} other {noun} of worker {name} — a service worker with this token has stopped and will not start again by itself"
                ));
            }
            _ => {}
        }
    }

    /// 도는 중의 재등록(같은 세션 id — 멱등, 결정 260). 버전 409 의 드레인은 PR5 — 여기서는 종료한다
    fn register_running(&self) -> Result<(), Exit> {
        loop {
            let sent = (self.epoch(), self.mono());
            let name = lock(&self.name).clone();
            match self.client.register(&self.h.pool, self.h.lanes, Some(&name), crate::VERSION, None, &[], &[]) {
                Ok(out) => {
                    self.mark_ok(sent.0, sent.1);
                    self.apply_register(&out);
                    return Ok(());
                }
                Err(e) => {
                    if e.status == 409 && e.code() == Some("session_fenced") {
                        return Err(Exit::new(0, FENCED));
                    }
                    if e.status == 409 && e.code() == Some("protocol_required") {
                        return Err(Exit::new(EXIT_PROTOCOL, e.message));
                    }
                    if e.status == 403 {
                        return Err(Exit::new(2, format!("{} (rcm token add NAME --worker on the server)", e.message)));
                    }
                    if e.status == 401 {
                        return Err(Exit::new(2, format!("{} — set RCM_WORKER_TOKEN", e.message)));
                    }
                    if e.status == 409 {
                        let mut quiet = |_: &str| {};
                        let version = follow_version(&e, &mut quiet);
                        let tail = self.h.follow_tail.as_deref().filter(|t| !t.is_empty() && version.is_some());
                        return Err(Exit::new(2, match tail {
                            Some(t) => format!("{} · {t}", e.message),
                            None => e.message,
                        }));
                    }
                    if e.status != 0 {
                        return Err(Exit::new(2, e.message));
                    }
                    self.log(&format!("register: {} — retrying in {}s", e.message, REGISTER_RETRY.as_secs()));
                    if self.stopping.wait(REGISTER_RETRY.as_secs_f64()) {
                        return Err(Exit::new(0, "stopped before registering"));
                    }
                }
            }
        }
    }

    // ── heartbeat ──

    /// heartbeat 하나를 도우미 스레드에서 보내고 15초까지만 기다린다(결정 335). Err(None) 은 매달린
    /// 도우미가 상한이라 보내지 않은 회차
    fn heartbeat_call(self: &Arc<Self>, jobs: Vec<u64>, seq: u64, settled: u64) -> Result<Value, Option<ClientError>> {
        {
            let mut hb = lock(&self.hb);
            if hb.inflight >= watchdog::HEARTBEAT_INFLIGHT_MAX {
                hb.skipped += 1;
                hb.failures += 1;
                let n = hb.skipped;
                drop(hb);
                if n == 1 || n == 12 || n % 60 == 0 {
                    self.log(&format!("heartbeat: {} requests in flight — skipping one", watchdog::HEARTBEAT_INFLIGHT_MAX));
                }
                return Err(None);
            }
            hb.inflight += 1;
        }
        let sent = (self.epoch(), self.mono());
        let (tx, rx) = std::sync::mpsc::channel();
        let me = Arc::clone(self);
        let spawned = std::thread::Builder::new().name("rcm-worker-heartbeat-call".into()).spawn(move || {
            let out = me.client.heartbeat(&jobs, None, seq, settled);
            if out.is_ok() {
                me.mark_ok(sent.0, sent.1);
            }
            lock(&me.hb).inflight -= 1;
            let _ = tx.send(out);
        });
        if spawned.is_err() {
            lock(&self.hb).inflight -= 1;
            return Err(Some(ClientError { status: 0, message: "cannot start a thread".into(), body: Value::Object(Vec::new()) }));
        }
        let deadline = Duration::from_secs(watchdog::HEARTBEAT_DEADLINE_SECONDS as u64);
        match rx.recv_timeout(deadline) { // mutcheck: rs-heartbeat-no-deadline
            Ok(Ok(v)) => Ok(v),
            Ok(Err(e)) => Err(Some(e)),
            Err(_) => Err(Some(ClientError {
                status: 0,
                message: format!("no answer in {}s", watchdog::HEARTBEAT_DEADLINE_SECONDS),
                body: Value::Object(Vec::new()),
            })),
        }
    }

    pub fn heartbeat_once(self: &Arc<Self>) -> bool {
        // 순번 · 목록 · 「끝난 claim 까지」는 한 잠금 구간에서 함께 찍는다(결정 339-a)
        let (seq, jobs, settled) = {
            let mut st = lock(&self.st);
            st.hb_seq += 1;
            (st.hb_seq, st.running.keys().copied().collect::<Vec<_>>(), st.claims_settled())
        };
        let out = match self.heartbeat_call(jobs, seq, settled) {
            Ok(out) => out,
            Err(None) => return false,
            Err(Some(e)) => {
                if e.status == 409 && e.code() == Some("session_fenced") {
                    self.on_fenced("heartbeat");
                    return false;
                }
                if e.status == 409 {
                    let n = {
                        let mut hb = lock(&self.hb);
                        hb.unregistered += 1;
                        hb.unregistered
                    };
                    if n == 3 || n == 12 || n % 60 == 0 {
                        self.log("heartbeat: worker not registered");
                    }
                    return false;
                }
                if e.is_redirect() {
                    self.redirect_said(e.status);
                }
                let n = {
                    let mut hb = lock(&self.hb);
                    hb.failures += 1;
                    hb.failures
                };
                if n == 3 || n == 12 || n % 60 == 0 {
                    let gone = n as i64 * self.heartbeat_seconds();
                    self.log(&format!("heartbeat: server unreachable for {gone}s ({})", e.message));
                }
                return false;
            }
        };
        let was = {
            let mut hb = lock(&self.hb);
            let was = hb.failures;
            hb.failures = 0;
            hb.unregistered = 0;
            was
        };
        if was >= 3 {
            self.log("heartbeat: server reachable again");
        }
        if let Some(t) = int_of(out.get("timeout_seconds")).filter(|t| *t > 0) {
            lock(&self.st).timeout_seconds = t as i64;
        }
        // 서버가 닫은 잡을 먼저 안다(W4) — 이미 기록된 finish 를 다시 보내지 않게
        self.apply_closed_jobs(out.get("closed_jobs")); // mutcheck: rs-closed-jobs-ignored
        let cancel: HashSet<u64> = match out.get("cancel") {
            Some(Value::Array(items)) => items.iter().filter_map(|v| v.as_py_int()).filter(|n| *n >= 0).map(|n| n as u64).collect(),
            _ => HashSet::new(),
        };
        let paused = match out.get("paused") {
            None | Some(Value::Null) | Some(Value::Bool(false)) => false,
            Some(Value::Int(0)) => false,
            Some(Value::Str(s)) => !s.is_empty(),
            Some(Value::Array(a)) => !a.is_empty(),
            Some(Value::Object(o)) => !o.is_empty(),
            _ => true,
        };
        let mut st = lock(&self.st);
        // 늦게 온 응답이 새 취소를 지우지 않게 — 이미 적용한 것보다 큰 seq 의 응답만(결정 339-a)
        if seq > st.hb_applied { // mutcheck: rs-stale-hb-response-applied
            st.hb_applied = seq;
            st.cancel_requested = cancel;
            st.paused = paused; // mutcheck: rs-stale-hb-paused-applied
        }
        true
    }

    fn apply_closed_jobs(&self, closed: Option<&Value>) {
        let Some(Value::Array(items)) = closed else { return };
        for item in items {
            let (Some(id), Some(state)) = (item.get("id").and_then(Value::as_strict_int), item.get("state").and_then(Value::as_str)) else {
                continue;
            };
            if id < 0 {
                continue;
            }
            let had_cancel = matches!(item.get("had_cancel"), Some(Value::Bool(true)));
            self.job_closed(id as u64, state, had_cancel);
        }
    }

    /// 서버가 알린 끝 상태를 W4 표로(heartbeat `closed_jobs` · 보고의 409 `job_closed`)
    pub fn job_closed(&self, job_id: u64, state: &str, had_cancel: bool) {
        if !FINISH_RECORDED.contains(&state) && state != "cancelled" && state != "lost" {
            let how = if NOT_CLAIMED.contains(&state) { "a claimed job cannot be" } else { "unknown state" };
            self.log(&format!("#{job_id}: server reports {state} ({how}) — ignoring"));
            return;
        }
        let (observer, sender) = {
            let st = lock(&self.st);
            (st.observers.get(&job_id).cloned(), st.senders.get(&job_id).cloned())
        };
        if let Some(o) = observer {
            o.server_closed(state, had_cancel);
        }
        if let Some(s) = sender {
            if FINISH_RECORDED.contains(&state) && s.ob.state().finish.is_some() {
                // 이 세션의 finish 가 기록됐고 2xx 만 잃었다 — 큐 항목을 전달됨으로 지운다
                self.log(&format!("#{job_id} finish: the server already has it ({state})"));
                s.ob.state().done = true;
                s.ob.save();
                s.wake.set();
            }
        }
    }

    fn heartbeat_loop(self: &Arc<Self>) {
        loop {
            let every = self.heartbeat_seconds() as f64;
            if self.stopping.wait(every) {
                return;
            }
            self.heartbeat_once();
        }
    }

    // ── 감시(W3) ──

    pub fn watchdog_tick(&self) {
        let ok = self.ok_at();
        let floor = self.floor();
        let observers: Vec<Arc<Observed>> = lock(&self.st).observers.values().cloned().collect();
        let jobs: Vec<Watched> = observers
            .iter()
            .map(|o| Watched {
                job_id: o.job_id,
                irreversible: o.irreversible,
                grace_seconds: o.grace_seconds,
                grace_j: o.grace_j,
                stopped: o.self_stop.load(Ordering::SeqCst),
            })
            .collect();
        for (job_id, seconds) in watchdog::tick(ok, (self.epoch(), self.mono()), floor, &jobs) {
            if let Some(o) = observers.iter().find(|o| o.job_id == job_id) {
                o.self_stop_seconds.store(seconds, Ordering::SeqCst);
                o.self_stop.store(true, Ordering::SeqCst); // mutcheck: rs-self-stop-reports-cancelled
                self.log(&watchdog::no_answer_line(job_id, seconds));
            }
        }
    }

    fn watchdog_loop(self: &Arc<Self>) {
        while !self.stopping.wait(watchdog::WATCHDOG_TICK_SECONDS) {
            self.watchdog_tick();
        }
    }

    // ── 레인 ──

    fn lane_held(&self, lane: u32) -> bool {
        let mut st = lock(&self.st);
        let Some(sender) = st.lane_queues.get(&lane).cloned() else { return false };
        if st.running.get(&sender.job_id) == Some(&lane) {
            return true;
        }
        st.lane_queues.remove(&lane);
        false
    }

    fn lane_loop(self: &Arc<Self>, lane: u32) {
        while !self.stopping.is_set() {
            if self.lane_held(lane) { // mutcheck: rs-lane-claims-over-its-open-queue
                self.stopping.wait(1.0);
                continue;
            }
            if lock(&self.st).paused {
                if self.stopping.wait(1.0) {
                    break;
                }
                continue;
            }
            let asked_at = self.mono();
            let (claim_seq, wait) = {
                let mut st = lock(&self.st);
                st.claim_seq += 1;
                let seq = st.claim_seq;
                st.open_claims.insert(seq);
                (seq, st.claim_wait_seconds)
            };
            let sent = (self.epoch(), self.mono());
            let got = self.client.claim(lane, wait, claim_seq);
            {
                // 응답 · 204 · 오류 · 시한 어느 경우든 이 claim 은 끝났다. 잡을 받았으면 `running` 에
                // 넣는 것과 같은 잠금 구간이다 — 그 사이의 heartbeat 이 「없음」을 세지 않게(R20)
                let mut st = lock(&self.st); // mutcheck: rs-claim-settled-before-running
                if let Ok(Some(c)) = &got {
                    if let Some(id) = c.get("job").and_then(|j| j.get("id")).and_then(Value::as_strict_int) {
                        st.running.insert(id as u64, lane);
                    }
                }
                st.open_claims.remove(&claim_seq);
            }
            let claimed = match got {
                Ok(c) => {
                    self.mark_ok(sent.0, sent.1);
                    c
                }
                Err(e) => {
                    if e.status == 409 && e.code() == Some("session_fenced") {
                        self.on_fenced(&format!("lane {lane}"));
                        break;
                    }
                    if e.status == 409 && e.message.contains("not registered") {
                        self.log(&format!("lane {lane}: {} — registering again", e.message));
                        let done = {
                            let _g = lock(&self.rereg);
                            self.register_running()
                        };
                        if let Err(x) = done {
                            self.log(&format!("lane {lane}: {}", x.message));
                            if x.code != 0 {
                                self.exit_code.store(x.code, Ordering::SeqCst);
                            }
                            self.stopping.set();
                            break;
                        }
                        continue;
                    }
                    if e.is_redirect() {
                        self.redirect_said(e.status);
                    } else if e.status != 0 && e.status != 503 {
                        self.log(&format!("lane {lane}: claim: {}", e.message));
                    }
                    self.stopping.wait(self.backoff(RETRY_WAIT_SECONDS));
                    continue;
                }
            };
            let Some(claimed) = claimed else {
                // 서버가 기다리지 않고 204 를 줬다 — 뜨거운 루프 금지
                if self.mono() - asked_at < CLAIM_MIN_INTERVAL {
                    self.stopping.wait(self.backoff(CLAIM_MIN_INTERVAL));
                }
                continue;
            };
            let me = Arc::clone(self);
            let ran = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| me.run_claimed(lane, &claimed)));
            if ran.is_err() {
                self.log(&format!("lane {lane}: panic in the job loop"));
            }
            if self.h.once {
                self.stopping.set();
                break;
            }
        }
    }

    fn spec_from_claim(&self, claimed: &Value) -> Option<RunSpec> {
        let empty = Value::Object(Vec::new());
        let job = claimed.get("job").filter(|v| v.is_object()).unwrap_or(&empty);
        let preset = claimed.get("preset").filter(|v| v.is_object()).unwrap_or(&empty);
        let job_id = job.get("id").and_then(Value::as_strict_int).filter(|n| *n >= 0)? as u64;
        let src = job.get("source").filter(|v| v.is_object()).unwrap_or(&empty);
        let s = |v: &Value, k: &str| v.get(k).and_then(Value::as_str).map(str::to_string);
        let strs = |v: Option<&Value>| match v {
            Some(Value::Array(items)) => items.iter().map(py_str).collect(),
            _ => Vec::new(),
        };
        let source = runner::Source {
            mode: s(src, "mode").unwrap_or_else(|| "tree".into()),
            ref_: s(src, "ref"),
            base_sha: s(src, "base_sha"),
            dirty: match src.get("dirty") {
                Some(Value::Bool(b)) => Some(*b),
                _ => None,
            },
        };
        let requester = job.get("requester").filter(|v| v.is_object()).unwrap_or(&empty);
        let label = s(requester, "label").filter(|l| !l.is_empty()).or_else(|| s(job, "requested_by")).unwrap_or_default();
        let irreversible = matches!(job.get("irreversible"), Some(Value::Bool(true)));
        let frozen = int_of(job.get("disconnect_grace_seconds")).map(|g| g as i64);
        let timeout = int_of(job.get("timeout_seconds"))
            .filter(|t| *t != 0)
            .or_else(|| int_of(preset.get("timeout_seconds")))
            .filter(|t| *t > 0)
            .map(|t| t as u64);
        let env = match preset.get("env") {
            Some(Value::Object(items)) => items.iter().map(|(k, v)| (k.clone(), py_str(v))).collect(),
            _ => Vec::new(),
        };
        let inputs = match job.get("inputs") {
            Some(Value::Object(items)) => items.clone(),
            _ => Vec::new(),
        };
        let (grace, lowered) = watchdog::grace_for(self.h.grace_seconds as i64, irreversible, frozen, self.floor());
        if lowered {
            self.log(&format!(
                "#{job_id}: grace_seconds {} lowered to {grace} for this job — fits disconnect_grace_seconds",
                self.h.grace_seconds
            ));
        }
        let name = s(job, "preset").filter(|p| !p.is_empty()).or_else(|| s(preset, "name")).unwrap_or_default();
        Some(RunSpec {
            job_id: job_id as i64,
            preset_name: name,
            argv: strs(preset.get("argv")),
            env,
            env_passthrough: strs(preset.get("env_passthrough")),
            timeout_seconds: timeout,
            inputs,
            requester_label: label,
            source,
            workspace: self.data().join("workspaces").join(job_id.to_string()),
            log_path: self.data().join("jobs").join(job_id.to_string()).join("log.txt"),
            grace_seconds: grace.max(0) as u64,
            requires: strs(preset.get("requires")),
            mask: None,
            irreversible,
            disconnect_grace_seconds: frozen.map(|g| g.max(0) as u64),
        })
    }

    fn run_claimed(self: &Arc<Self>, lane: u32, claimed: &Value) {
        let Some(spec) = self.spec_from_claim(claimed) else {
            self.log(&format!("lane {lane}: claim answer without a job id — ignoring"));
            return;
        };
        let job_id = spec.job_id as u64;
        lock(&self.st).running.insert(job_id, lane);
        self.log(&format!("lane {lane}: claimed #{job_id} {}", spec.preset_name));
        let notes = self.notes();
        let n2 = notes.clone();
        let outbox = Arc::new(
            JobOutbox::new(self.job_dir(job_id))
                .with_log(Box::new(move |l: &str| notes.log(l)))
                .with_dir_error(Box::new(move |e: &std::io::Error| n2.dir_not_synced(e))),
        );
        let proc: Arc<dyn Proc> = Arc::clone(self) as Arc<dyn Proc>;
        let sender = JobSender::new(proc, job_id, outbox.clone(), self.client.clone(), None, false);
        lock(&self.st).senders.insert(job_id, sender.clone());
        sender.start();
        let observer = Arc::new(Observed {
            worker: Arc::clone(self),
            job_id,
            outbox,
            sender,
            irreversible: spec.irreversible,
            grace_seconds: spec.disconnect_grace_seconds.map(|g| g as i64),
            grace_j: spec.grace_seconds as i64,
            self_stop: AtomicBool::new(false),
            self_stop_seconds: AtomicI64::new(0),
            closed_stop: AtomicBool::new(false),
            closed_state: Mutex::new(None),
            launching: AtomicBool::new(false),
            finish_sent: AtomicBool::new(false),
            last_wake: Mutex::new(self.mono()),
        });
        lock(&self.st).observers.insert(job_id, observer.clone());
        self.run_one(lane, &spec, &observer);
    }

    fn notes(&self) -> Arc<Notes> {
        match lock(&self.session).as_ref() {
            Some(s) => s.notes.clone(),
            None => Notes::new(self.log_fn.clone()),
        }
    }

    fn stop_summary(&self, o: &Observed) -> Option<i64> {
        o.self_stop.load(Ordering::SeqCst).then(|| o.self_stop_seconds.load(Ordering::SeqCst))
    }

    /// 실행 전 실패(자재화 · 띄우기 · 도구 없음)를 닫는다
    #[allow(clippy::too_many_arguments)]
    fn close_before_start(
        self: &Arc<Self>,
        lane: u32,
        spec: &RunSpec,
        o: &Arc<Observed>,
        code: &str,
        args: &[(String, Value)],
        unreachable: bool,
        group_gone: Option<bool>,
    ) {
        use runner::Observer as _;
        o.final_flush();
        let job_id = o.job_id;
        if o.should_stop() || o.should_cancel() {
            // 준비 중에 종료 · 취소가 왔다 — 그게 이긴다(M5l S4). 프로세스는 없었다
            let stop = o.should_stop();
            let (outcome, summary, scode, sargs) = if stop {
                match self.stop_summary(o) {
                    Some(s) => {
                        let (t, c, a) = outcome_summary("worker_self_stopped", &[("seconds".into(), Value::Int(i128::from(s)))]);
                        ("lost", Some(t), Some(c), Some(a))
                    }
                    None => ("lost", Some(STOP_SUMMARY.to_string()), None, None),
                }
            } else {
                ("cancelled", None, None, None)
            };
            self.finish(job_id, outcome, Value::Null, summary, o, Some(not_run()), None, scode, sargs, group_gone);
            self.log(&format!("lane {lane}: #{job_id} {outcome} before start"));
            self.cleanup(spec, true);
            return;
        }
        let (text, scode, sargs) =
            if unreachable { outcome_summary("snapshot_unreachable", &[]) } else { outcome_summary(code, args) };
        let outcome = if unreachable { "lost" } else { "failed" };
        self.finish(job_id, outcome, Value::Null, Some(text.clone()), o, Some(not_run()), None, Some(scode), Some(sargs), group_gone);
        self.log(&format!("lane {lane}: #{job_id} failed — {text}"));
        self.cleanup(spec, true);
    }

    fn run_one(self: &Arc<Self>, lane: u32, spec: &RunSpec, o: &Arc<Observed>) {
        use runner::Observer as _;
        let job_id = o.job_id;
        if let Some(s) = lock(&self.session).as_ref() {
            if let Err(e) = s.write_claim(job_id, spec.irreversible, spec.disconnect_grace_seconds.map(|g| g as i64)) {
                self.log(&format!("#{job_id} session folder: {}", runner::error_class(e.raw_os_error())));
            }
        }
        let started = self.mono();
        if spec.argv.is_empty() {
            // 잡이 큐에 있는 사이 서버 설정에서 프리셋이 사라졌다 — 로컬 레인과 같은 코드
            let args = vec![("preset".to_string(), Value::Str(spec.preset_name.clone()))];
            self.close_before_start(lane, spec, o, "preset_missing", &args, false, Some(true));
            return;
        }
        o.phase(PHASE_MATERIALIZING);
        let failed_tree: Mutex<Option<tree::Failure>> = Mutex::new(None);
        let materialize = |s: &RunSpec| -> Result<(), RunFailure> {
            if s.source.mode == "git_ref" {
                // git_ref 는 PR5 — 이 판은 워크스페이스를 만들 수 없다고 닫는다
                *lock(&failed_tree) = Some(tree::Failure::Code {
                    code: "workspace_failed",
                    args: vec![("error".into(), Value::Str("NotImplementedError".into()))],
                    log: "git_ref jobs are not in this rcmw build yet (M5u PR5)".into(),
                });
                return Err(RunFailure::Runner(RunnerError::new("workspace_failed", String::new())));
            }
            match tree::materialize_tree(&self.client, self.data(), job_id, &s.workspace) {
                Ok(()) => Ok(()),
                Err(tree::Failure::Io(e)) => Err(RunFailure::Io(e)),
                Err(other) => {
                    *lock(&failed_tree) = Some(other);
                    Err(RunFailure::Runner(RunnerError::new("workspace_failed", String::new())))
                }
            }
        };
        let now = || self.epoch();
        let mono = || self.mono();
        let opts = RunOptions { now: &now, mono: &mono, materialize: Some(&materialize), ..RunOptions::default() }; // mutcheck: rs-runner-own-monotonic-clock
        let observer: &dyn runner::Observer = o.as_ref();
        let ran = runner::run_job(spec, observer, &opts);
        let side = lock(&failed_tree).take();
        let failure = match ran {
            Ok(result) => return self.ran_to_end(lane, spec, o, result, started),
            Err(f) => f,
        };
        match failure {
            RunFailure::ToolMissing { public_name, .. } => {
                // 최종 환경에 도구가 없다 — 프로세스는 뜨지 않았다(M5j G4). PATH 는 어디에도 싣지 않는다
                let args = vec![("tool".to_string(), Value::Str(public_name))];
                self.close_before_start(lane, spec, o, "tool_missing", &args, false, Some(true));
            }
            RunFailure::Runner(e) => {
                let gone = Some(e.group_gone != Some(false));
                let (code, args, log, unreachable) = match side {
                    Some(tree::Failure::Unreachable { log }) => ("snapshot_unreachable".to_string(), Vec::new(), log, true),
                    Some(tree::Failure::Code { code, args, log }) => (code.to_string(), args, log, false),
                    _ => {
                        let args = e.args.iter().map(|(k, v)| (k.clone(), Value::Str(v.clone()))).collect();
                        (e.code.clone(), args, e.log.clone(), false)
                    }
                };
                // 원문(경로 · argv[0])은 보호된 잡 로그로만 — 공개 요약에는 싣지 않는다(F2b)
                if !log.is_empty() {
                    let _ = o.output(format!("[rcm] {log}\n").as_bytes());
                }
                self.close_before_start(lane, spec, o, &code, &args, unreachable, gone);
            }
            RunFailure::Observer { error, group_gone } => self.safety_net(lane, spec, o, &error, group_gone),
            RunFailure::Io(e) => self.safety_net(lane, spec, o, runner::error_class(e.raw_os_error()), Some(true)),
            RunFailure::Log { error, group_gone } => {
                self.safety_net(lane, spec, o, runner::error_class(error.raw_os_error()), group_gone)
            }
        }
    }

    /// 바깥 안전망(Python `run_claimed` 의 except) — 잡이 `running` 에 멈추지 않게 닫는다. 띄우기
    /// 전이면 그룹은 없다. 띄운 뒤면 러너가 확인한 값, 모르면 싣지 않는다
    fn safety_net(self: &Arc<Self>, lane: u32, spec: &RunSpec, o: &Arc<Observed>, class: &str, group_gone: Option<bool>) {
        if o.finish_sent.load(Ordering::SeqCst) { // mutcheck: rs-run-claimed-error-leaves-job-running
            self.log(&format!("lane {lane}: {class}"));
            return;
        }
        self.log(&format!("lane {lane}: #{} worker error: {class}", o.job_id));
        o.final_flush();
        let gone = if o.launching.load(Ordering::SeqCst) { group_gone } else { Some(true) }; // mutcheck: rs-safety-net-unlaunched-group-unknown
        let summary = Some(format!("worker error: {class}"));
        self.finish(o.job_id, "failed", Value::Null, summary, o, None, None, None, None, gone);
        self.cleanup(spec, true);
    }

    fn ran_to_end(self: &Arc<Self>, lane: u32, spec: &RunSpec, o: &Arc<Observed>, result: runner::RunResult, started: f64) {
        o.final_flush();
        let out = runner::result_outcome(&result, spec.timeout_seconds, self.stop_summary(o));
        let rc = result.rc.map_or(Value::Null, |r| Value::Int(i128::from(r)));
        let args = out.summary_args.clone();
        // 산출물 수집 · 올리기는 PR5 — 이 판은 처분을 싣지 않는다(서버는 `unknown` 으로 읽는다)
        self.finish(
            o.job_id,
            out.outcome,
            rc,
            out.summary.clone(),
            o,
            None,
            Some(result.finished),
            out.summary_code.map(str::to_string),
            args,
            result.group_gone,
        );
        self.log(&format!("lane {lane}: #{} {} in {}", o.job_id, out.outcome, fmt_seconds(self.mono() - started)));
        self.cleanup(spec, out.outcome != "succeeded");
    }

    fn cleanup(&self, spec: &RunSpec, failed: bool) {
        if !(failed && self.h.keep_workspace_on_failure) {
            let _ = std::fs::remove_dir_all(&spec.workspace);
        }
    }

    /// 완료를 그 잡의 보고 큐에 적고 큐가 끝날 때까지 레인이 기다린다(M5t-b §4.5). 큐가 끝난 **뒤에**
    /// heartbeat 목록에서 뺀다 — 먼저 빼면 서버가 그 잡을 「잊힌 잡」으로 닫는다(F10)
    #[allow(clippy::too_many_arguments)]
    fn finish(
        self: &Arc<Self>,
        job_id: u64,
        outcome: &str,
        rc: Value,
        summary: Option<String>,
        o: &Arc<Observed>,
        artifacts: Option<Value>,
        finished: Option<f64>,
        summary_code: Option<String>,
        summary_args: Option<Vec<(String, Value)>>,
        group_gone: Option<bool>,
    ) {
        o.finish_sent.store(true, Ordering::SeqCst);
        let sender = {
            let mut st = lock(&self.st);
            st.cancel_requested.remove(&job_id);
            st.observers.remove(&job_id);
            st.senders.get(&job_id).cloned()
        };
        if let Some(s) = lock(&self.session).as_ref() {
            s.job_finished(job_id, o.irreversible, group_gone);
        }
        let sender = sender.unwrap_or_else(|| o.sender.clone());
        let ob = sender.ob.clone();
        let code_args = summary_code.as_ref().map(|_| Value::Object(summary_args.unwrap_or_default()));
        let length = ob.state().length;
        let record = json::object(vec![
            ("outcome", Value::Str(outcome.into())),
            ("exit_code", rc),
            ("summary", json::opt_str(summary.as_deref())),
            ("summary_code", json::opt_str(summary_code.as_deref())),
            ("summary_args", code_args.unwrap_or(Value::Null)),
            ("group_gone", group_gone.map_or(Value::Null, Value::Bool)),
            ("artifacts", artifacts.unwrap_or(Value::Null)),
            ("log_bytes", Value::Int(i128::from(length))),
            ("finished_at", finished.map_or(Value::Null, |f| Value::Str(iso_z(f)))),
        ]);
        let recorded = lock(&o.closed_state).as_deref().is_some_and(|s| FINISH_RECORDED.contains(&s));
        {
            let mut s = ob.state();
            if recorded {
                // 서버가 이 세션의 finish 를 이미 기록했다(W4 첫 행) — 다시 보내지 않는다
                s.done = true;
            } else {
                s.finish = Some(record);
                s.ended_at = Some(self.epoch());
            }
        }
        ob.save();
        sender.wake.set();
        if !self.await_queue(&sender) {
            let mut st = lock(&self.st);
            if let Some(lane) = st.running.get(&job_id).copied() {
                st.lane_queues.insert(lane, sender.clone());
            }
        }
        let me = Arc::clone(self);
        let s2 = sender.clone();
        sender.when_ended(Box::new(move || me.queue_ended(job_id, &s2))); // mutcheck: rs-queued-job-left-the-heartbeat
    }

    /// 레인이 제 잡의 큐가 끝나기를 기다린다. 끝났으면(`done`) 참. 멈추는 중이면 보내는 스레드가
    /// `STOP_REPORT_SECONDS` 뒤 디스크에 남기고 끝난다(드레인의 60초 한도는 PR5)
    fn await_queue(&self, sender: &Arc<JobSender>) -> bool {
        while sender.alive() {
            sender.join(0.2);
        }
        sender.ob.state().done
    }

    /// 보내는 스레드가 끝났다 — heartbeat 목록에서 빼고, 다 보냈으면 폴더를 지운다
    fn queue_ended(&self, job_id: u64, sender: &Arc<JobSender>) {
        {
            let mut st = lock(&self.st);
            let unsent = !sender.ob.state().done;
            if unsent && !self.stopping.is_set() { // mutcheck: rs-halted-queue-left-the-heartbeat
                return;
            }
            st.running.remove(&job_id);
            if st.senders.get(&job_id).is_some_and(|s| Arc::ptr_eq(s, sender)) {
                st.senders.remove(&job_id);
            }
            if unsent { // mutcheck: rs-unsent-finish-folder-dropped
                return;
            }
        }
        if let Some(s) = lock(&self.session).as_ref() {
            s.forget_job_dir(job_id);
        }
    }

    // ── 시작 ──

    /// 등록 **전에** 서버의 워커 프로토콜을 본다(M5t-b T13 · 결정 270). GET 만 보낸다
    fn check_protocol(&self) -> Result<(), Exit> {
        loop {
            let asked = self.client.spec().or_else(|e| if e.status == 404 { Ok(Value::Object(Vec::new())) } else { Err(e) });
            let version = match asked {
                Ok(spec) if spec.get("worker_protocol").and_then(Value::as_strict_int).is_some_and(|p| p >= 2) => return Ok(()),
                Ok(_) => self.client.health().map(|h| h.get("version").and_then(Value::as_str).map(str::to_string)),
                Err(e) => Err(e),
            };
            match version {
                Ok(v) => {
                    if v.as_deref() == Some(crate::VERSION) {
                        return Err(Exit::new(EXIT_PROTOCOL, PROTOCOL_OLD_SERVER));
                    }
                    return Ok(()); // 버전이 다르다 — 등록이 버전 409 를 받고 따라가거나 종료 2
                }
                Err(e) => self.start_refusal(e, "register")?,
            }
        }
    }

    /// 기동의 GET 이 거절됐다 — 401 · 403 · 그 밖의 상태는 종료 2, 닿지 않으면 5초 뒤 다시
    fn start_refusal(&self, e: ClientError, what: &str) -> Result<(), Exit> {
        if e.status == 403 {
            return Err(Exit::new(2, format!("{} (rcm token add NAME --worker on the server)", e.message)));
        }
        if e.status == 401 {
            return Err(Exit::new(2, format!("{} — set RCM_WORKER_TOKEN", e.message)));
        }
        if e.status != 0 {
            return Err(Exit::new(2, e.message));
        }
        self.log(&format!("{what}: {} — retrying in {}s", e.message, REGISTER_RETRY.as_secs()));
        if self.stopping.wait(REGISTER_RETRY.as_secs_f64()) {
            return Err(Exit::new(0, "stopped before registering"));
        }
        Ok(())
    }

    /// `GET /api/whoami` 의 `name`(F64). 401 · 403 은 「— set RCM_WORKER_TOKEN」
    fn token_name(&self) -> Result<String, Exit> {
        loop {
            match self.client.whoami() {
                Ok(out) => return Ok(out.get("name").and_then(Value::as_str).unwrap_or("").to_string()),
                Err(e) if matches!(e.status, 401 | 403) => {
                    return Err(Exit::new(2, format!("{} — set RCM_WORKER_TOKEN", e.message)));
                }
                Err(e) => self.start_refusal(e, "whoami")?,
            }
        }
    }

    fn sweep_workspaces(&self) {
        let cutoff = SystemTime::now() - Duration::from_secs(WORKSPACE_KEEP_DAYS * 86_400);
        for base in ["workspaces", "jobs", "artifacts"] {
            let Ok(entries) = std::fs::read_dir(self.data().join(base)) else { continue };
            for entry in entries.flatten() {
                let old = entry.metadata().and_then(|m| m.modified()).is_ok_and(|t| t < cutoff);
                if old {
                    let p = entry.path();
                    if p.is_dir() {
                        let _ = std::fs::remove_dir_all(&p);
                    } else {
                        let _ = std::fs::remove_file(&p);
                    }
                }
            }
        }
    }

    /// 등록 전에 D 의 큐를 D 의 세션 id 로 보낸다(§4.4 의 7 · 결정 326 · 337)
    fn send_dead_queues(self: &Arc<Self>) -> Result<(), Exit> {
        let (queues, deads): (Vec<(usize, u64, JobOutbox)>, Vec<(String, Vec<(u64, Verdict)>)>) = {
            let guard = lock(&self.session);
            let Some(s) = guard.as_ref() else { return Ok(()) };
            let queues = s.dead_queues().map_err(|e| {
                Exit::new(1, format!("cannot read a dead worker session folder ({})", runner::error_class(e.raw_os_error())))
            })?;
            (queues, s.dead.iter().map(|d| (d.session_id.clone(), d.verdicts.clone())).collect())
        };
        if queues.is_empty() {
            return Ok(());
        }
        let proc: Arc<dyn Proc> = Arc::clone(self) as Arc<dyn Proc>;
        let mut senders = Vec::new();
        for (index, job_id, ob) in queues {
            let (sid, verdicts) = &deads[index];
            let confirmed = verdicts.iter().any(|(j, v)| *j == job_id && *v == Verdict::Confirmed);
            let resumed = ob.state().acked > 0;
            let client = Arc::new(self.client.with_session(sid));
            let dead = Dead { session_id: sid.clone(), confirmed };
            senders.push(JobSender::new(proc.clone(), job_id, Arc::new(ob), client, Some(dead), resumed));
        }
        {
            let mut st = lock(&self.st);
            for s in &senders {
                st.senders.insert(s.job_id, s.clone());
            }
        }
        for s in &senders {
            s.start();
        }
        let mut answered = 0.0;
        let mut local = false;
        let mut cut: HashSet<usize> = HashSet::new();
        let mut capped_at: Option<f64> = None;
        let mut last = self.mono(); // mutcheck: rs-dead-session-wall-clock
        while senders.iter().any(|s| s.alive()) {
            if self.stopping.wait(0.05) {
                break;
            }
            let now = self.mono();
            let answering = senders.iter().any(|s| s.alive() && s.answered().0);
            if answering {
                answered += (now - last).max(0.0);
                if senders.iter().any(|s| s.alive() && s.answered() == (true, true)) {
                    local = true;
                }
            }
            last = now;
            if answered >= DEAD_SESSION_WAIT_SECONDS { // mutcheck: rs-dead-session-wait-forever
                let why = if local { "server errors or local errors" } else { "server errors" };
                let at = *capped_at.get_or_insert(now);
                let late = now - at >= OWED_FINISH_WAIT_SECONDS; // mutcheck: rs-owed-finish-waits-forever
                let mut owed = false;
                for (i, s) in senders.iter().enumerate() {
                    if cut.contains(&i) {
                        continue;
                    }
                    if s.alive() && s.owes_finish() && !late { // mutcheck: rs-untried-finish-cut-off
                        owed = true;
                        continue;
                    }
                    if s.alive() && !s.ob.state().done {
                        let d = s.dead.as_ref().map(|d| d.session_id[..8].to_string()).unwrap_or_default();
                        self.log(&format!(
                            "dead session {d} queue not delivered after {}s of {why} — registering; job #{} will close as restarted-without-job",
                            DEAD_SESSION_WAIT_SECONDS as u64, s.job_id
                        ));
                    }
                    s.halt.set();
                    cut.insert(i);
                }
                if !owed {
                    break;
                }
            }
        }
        for s in &senders {
            s.halt.set();
        }
        for s in &senders {
            s.join(2.0);
        }
        let mut st = lock(&self.st);
        for s in &senders {
            if st.senders.get(&s.job_id).is_some_and(|x| Arc::ptr_eq(x, s)) {
                st.senders.remove(&s.job_id);
            }
        }
        Ok(())
    }

    /// 「모름」 잡이 있는 D 마다 `D.ok_at + G_J − m_J` 에 다시 본다(step 9)
    fn schedule_rechecks(self: &Arc<Self>) {
        let floor = self.floor();
        let mut plans = Vec::new();
        if let Some(s) = lock(&self.session).as_ref() {
            for dead in &s.dead {
                for (job_id, verdict) in &dead.verdicts {
                    if *verdict != Verdict::Unknown {
                        continue;
                    }
                    let claim = dead.claim(*job_id);
                    let grace = int_of(claim.get("disconnect_grace_seconds"))
                        .map(|g| g as i64)
                        .unwrap_or(floor + watchdog::DISCONNECT_GRACE_MARGIN_SECONDS);
                    let irreversible = matches!(claim.get("irreversible"), Some(Value::Bool(true)));
                    let (grace_j, lowered) = watchdog::grace_for(self.h.grace_seconds as i64, irreversible, Some(grace), floor);
                    if lowered {
                        self.log(&format!(
                            "#{job_id}: grace_seconds {} lowered to {grace_j} for this job — fits disconnect_grace_seconds",
                            self.h.grace_seconds
                        ));
                    }
                    let when = dead.ok_at() + watchdog::self_stop_threshold(grace, grace_j) as f64;
                    plans.push((dead.session_id.clone(), dead.path.clone(), *job_id, (when - self.epoch()).max(0.0)));
                }
            }
        }
        for (sid, path, job_id, delay) in plans {
            let me = Arc::clone(self);
            let _ = std::thread::Builder::new().name(format!("rcm-worker-recheck-{job_id}")).spawn(move || {
                if me.stopping.wait(delay) {
                    return;
                }
                me.recheck(&sid, &path, job_id);
            });
        }
    }

    /// D 의 「모름」 잡을 다시 판정한다. 확인되면 D 의 id 로 좁은 확인 finish 를 한 번 보낸다
    pub fn recheck(&self, sid: &str, path: &Path, job_id: u64) -> Verdict {
        let log = |l: &str| self.log(l);
        let verdict = session::judge_orphan(&path.join("jobs").join(job_id.to_string()), self.h.grace_seconds as f64, &log);
        let d = &sid[..8.min(sid.len())];
        if verdict != Verdict::Confirmed {
            self.log(&format!("dead session {d} job #{job_id}: still unknown"));
            return verdict;
        }
        let client = self.client.with_session(sid);
        let extra = vec![
            ("summary_code", Value::Str("worker_replaced".into())),
            ("summary_args", Value::Object(Vec::new())),
            ("group_gone", Value::Bool(true)),
        ];
        match client.finish(job_id, "lost", Value::Null, Value::Null, extra) {
            Ok(_) => self.log(&format!("dead session {d} job #{job_id}: confirmed gone")),
            Err(e) => self.log(&format!("dead session {d} job #{job_id}: {}", e.message)),
        }
        verdict
    }

    /// 기동부터 끝까지(Python `RemoteWorker._run`). 종료 코드
    pub fn run(self: &Arc<Self>, env: &mut StartEnv) -> Result<i32, Exit> {
        std::fs::create_dir_all(self.data())
            .map_err(|e| Exit::new(1, format!("cannot create the data folder {} ({})", self.data().display(), runner::error_class(e.raw_os_error()))))?;
        self.sweep_workspaces();
        session::sweep_sessions(self.data(), WORKSPACE_KEEP_DAYS, self.epoch())
            .map_err(|e| Exit::new(1, format!("cannot read the worker session folder ({})", runner::error_class(e.raw_os_error()))))?;
        // 등록 전에 프로토콜을 본다 — 세션 폴더는 그 뒤에 만든다(재시작 루프가 빈 폴더를 쌓지 않게)
        self.check_protocol()?;
        let token_name = self.token_name()?;
        let owner = session::owner_of(&self.h.server, &self.h.server_name, &token_name);
        let notes = Notes::new(self.log_fn.clone());
        let dir = SessionDir::prepare(self.data(), self.session_id(), owner, self.h.grace_seconds as f64, notes)
            .map_err(|m| Exit::new(2, m))?;
        *lock(&self.session) = Some(dir);
        // 죽은 세션 D 의 보고 큐를 D 의 id 로 먼저 보낸다 — 등록은 그 뒤다
        let registered = self.send_dead_queues().and_then(|_| {
            let lists = lock(&self.session).as_ref().and_then(SessionDir::register_lists).unwrap_or_default();
            let sent = (self.epoch(), self.mono());
            let name = lock(&self.name).clone();
            let out = register_with(&self.client, &self.h, &name, env, &lists.0, &lists.1)?;
            self.mark_ok(sent.0, sent.1);
            Ok((out, lists.0))
        });
        let (out, previous) = match registered {
            Ok(x) => x,
            Err(exit) => {
                // 등록하지 못한 시작은 폴더를 남기지 않는다(P6 GAP1)
                if let Some(dir) = lock(&self.session).take() {
                    dir.drop_own(); // mutcheck: rs-failed-start-keeps-its-folder
                }
                return Err(exit);
            }
        };
        if let Some(s) = lock(&self.session).as_mut() {
            s.settle_reported(&previous); // mutcheck: rs-reported-dead-folder-kept
        }
        self.apply_register(&out);
        self.schedule_rechecks();
        let py = |v: Option<&Value>| v.map_or("None".to_string(), py_str);
        self.log(&format!(
            "rcm worker {} · pool {} · lanes {} · server {} · heartbeat {}s",
            lock(&self.name),
            py(out.get("pool")),
            py(out.get("lanes")),
            self.client.server,
            self.heartbeat_seconds()
        ));
        self.heartbeat_once();
        let spawn = |name: String, f: Box<dyn FnOnce() + Send>| std::thread::Builder::new().name(name).spawn(f);
        let me = Arc::clone(self);
        let hb = spawn("rcm-worker-heartbeat".into(), Box::new(move || me.heartbeat_loop()));
        let me = Arc::clone(self);
        let dog = spawn("rcm-worker-watchdog".into(), Box::new(move || me.watchdog_loop()));
        let mut lanes = Vec::new();
        for lane in 1..=self.h.lanes {
            let me = Arc::clone(self);
            match spawn(format!("rcm-worker-lane-{lane}"), Box::new(move || me.lane_loop(lane))) {
                Ok(t) => lanes.push(t),
                Err(_) => self.log(&format!("lane {lane}: cannot start a thread")),
            }
        }
        while lanes.iter().any(|t| !t.is_finished()) {
            self.stopping.wait(0.2);
            if self.stopping.is_set() {
                break;
            }
        }
        self.stopping.set();
        let until = self.mono() + self.h.grace_seconds as f64 + 10.0;
        for t in lanes {
            while !t.is_finished() && self.mono() < until {
                std::thread::sleep(Duration::from_millis(50));
            }
            if t.is_finished() {
                let _ = t.join();
            }
        }
        for t in [hb, dog].into_iter().flatten() {
            let until = self.mono() + 2.0;
            while !t.is_finished() && self.mono() < until {
                std::thread::sleep(Duration::from_millis(20));
            }
        }
        self.log("stopped");
        if self.fenced.load(Ordering::SeqCst) {
            return Ok(0); // 펜싱 — 감독자가 되살리지 않는다(결정 258)
        }
        Ok(self.exit_code.load(Ordering::SeqCst))
    }
}

impl Proc for Worker {
    fn log(&self, line: &str) {
        (self.log_fn)(line);
    }
    fn epoch(&self) -> f64 {
        (self.clock.wall)()
    }
    fn mono(&self) -> f64 {
        (self.clock.mono)()
    }
    fn mark_ok(&self, wall: f64, mono: f64) {
        let hb = self.heartbeat_seconds() as f64;
        if let Some(s) = lock(&self.session).as_ref() {
            s.mark_ok(wall, mono, hb);
        }
    }
    fn stopping(&self) -> bool {
        self.stopping.is_set()
    }
    fn fenced(&self) -> bool {
        self.fenced.load(Ordering::SeqCst)
    }
    /// 409 `session_fenced`(W5) — 모든 레인을 멈추고(잡은 좁은 확인 finish 로 닫는다) 종료 0
    fn on_fenced(&self, what: &str) {
        if !self.fenced.swap(true, Ordering::SeqCst) {
            self.log(&format!("{what}: {FENCED}"));
        }
        self.exit_code.store(0, Ordering::SeqCst); // mutcheck: rs-fenced-exit-nonzero
        self.stopping.set();
    }
    fn closed_by_409(&self, job_id: u64, e: &ClientError) {
        if let (Some("job_closed"), Some(state)) = (e.code(), e.body.get("state").and_then(Value::as_str)) {
            self.job_closed(job_id, state, false);
        }
    }
    fn reregister(&self, what: &str) {
        let _g = lock(&self.rereg);
        self.log(&format!("{what}: worker not registered — registering again"));
        if let Err(x) = self.register_running() {
            self.log(&format!("{what}: {}", x.message));
        }
    }
    fn drop_dead_queue(&self, dead_session: &str, message: &str) {
        if lock(&self.dead_dropped).insert(dead_session.to_string()) {
            self.log(&format!("dead session {}: {message} — dropping its queue", &dead_session[..8.min(dead_session.len())]));
        }
        let senders: Vec<Arc<JobSender>> = lock(&self.st).senders.values().cloned().collect();
        for s in senders {
            if s.dead.as_ref().is_some_and(|d| d.session_id == dead_session) {
                s.ob.state().done = true;
                s.ob.save();
                s.halt.set();
            }
        }
    }
    fn redirect_said(&self, status: u16) {
        let now = self.mono();
        let mut at = lock(&self.redirect_at);
        if at.is_none_or(|t| now - t >= sender::REDIRECT_LINE_SECONDS) {
            *at = Some(now);
            drop(at);
            self.log(&crate::client::redirect_line(status));
        }
    }
}

// ── 신호(Python `cmd_worker._stop`) ─────────────────────────────────────────

static SIGNALS: AtomicI32 = AtomicI32::new(0);
static FIRST_SIGNAL: AtomicI32 = AtomicI32::new(0);

extern "C" fn on_signal(sig: libc::c_int) {
    // 신호 처리기 안에서는 할당하지 않는다 — 숫자를 손으로 적는다
    if SIGNALS.fetch_add(1, Ordering::SeqCst) >= 1 {
        let mut buf = [0u8; 64];
        let mut n = 0;
        for b in b"signal " {
            buf[n] = *b;
            n += 1;
        }
        let mut digits = [0u8; 10];
        let mut d = 0;
        let mut v = sig.max(0) as u32;
        loop {
            digits[d] = b'0' + (v % 10) as u8;
            d += 1;
            v /= 10;
            if v == 0 {
                break;
            }
        }
        while d > 0 {
            d -= 1;
            buf[n] = digits[d];
            n += 1;
        }
        for b in b" again: exiting now\n" {
            buf[n] = *b;
            n += 1;
        }
        // SAFETY: write(2) 와 _exit(2) 는 신호 처리기에서 부를 수 있다
        unsafe {
            libc::write(2, buf.as_ptr().cast(), n);
            libc::_exit(1);
        }
    }
    FIRST_SIGNAL.store(sig, Ordering::SeqCst);
}

fn install_signals() {
    for sig in [libc::SIGTERM, libc::SIGINT] {
        // SAFETY: 처리기는 위의 async-signal-safe 함수다
        unsafe {
            let mut sa: libc::sigaction = std::mem::zeroed();
            sa.sa_sigaction = on_signal as *const () as usize;
            sa.sa_flags = libc::SA_RESTART;
            libc::sigemptyset(&mut sa.sa_mask);
            libc::sigaction(sig, &sa, std::ptr::null_mut());
        }
    }
}

/// 첫 신호는 도는 잡을 `lost` + `worker stopped` 로 보고하고 종료 0(RW23)
fn watch_signals(stopping: Arc<Worker>) {
    let _ = std::thread::Builder::new().name("rcm-worker-signals".into()).spawn(move || {
        loop {
            let sig = FIRST_SIGNAL.load(Ordering::SeqCst);
            if sig != 0 {
                let mut err = std::io::stderr().lock();
                let _ = writeln!(err, "signal {sig}: stopping — running jobs are reported as lost");
                let _ = err.flush();
                drop(err);
                stopping.stopping.set();
                return;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
    });
}

fn short_hostname() -> String {
    let mut buf = [0u8; 256];
    // SAFETY: 버퍼 길이를 넘기지 않는다
    if unsafe { libc::gethostname(buf.as_mut_ptr().cast(), buf.len()) } != 0 {
        return String::new();
    }
    let end = buf.iter().position(|b| *b == 0).unwrap_or(buf.len());
    let name = String::from_utf8_lossy(&buf[..end]).to_string();
    name.split('.').next().unwrap_or("").to_string()
}

fn finish(exit: Exit) -> i32 {
    if !exit.message.is_empty() {
        let mut err = std::io::stderr().lock();
        let _ = writeln!(err, "rcm: {}", exit.message);
        let _ = err.flush();
    }
    exit.code
}

/// `rcmw run --handoff-fd <n> -- <앞단 argv…>` 의 몸통. 종료 코드를 돌려준다
pub fn main(args: &[String]) -> i32 {
    let fd = match handoff::parse_args(args) {
        Ok(fd) => fd,
        Err(e) => return finish(Exit::new(2, e)),
    };
    // 읽고 곧바로 닫는다 — 잡 프로세스가 이 fd 를 물려받지 않는다(RW7)
    let h = match handoff::read_fd(fd).and_then(|t| handoff::parse(&t)) {
        Ok(h) => h,
        Err(e) => return finish(Exit::new(2, e)),
    };
    let mut client = match WorkerClient::new(&h.server, &h.token) {
        Ok(c) => c,
        Err(e) => return finish(Exit::new(2, e)),
    };
    client.pool = Some(h.pool.clone());
    let name = if h.name.is_empty() { short_hostname() } else { h.name.clone() };
    install_signals();
    let worker = Worker::new(h, client, name, Arc::new(log_line), Clock::default());
    watch_signals(Arc::clone(&worker));
    let mut log = |m: &str| log_line(m);
    let mut execve = |p: &std::ffi::CString, a: &[std::ffi::CString], e: &[std::ffi::CString]| restart::real_execve(p, a, e);
    let stop = Arc::clone(&worker);
    let mut wait = move |d: Duration| stop.stopping.wait(d.as_secs_f64());
    let mut env = StartEnv {
        restarted_at: worker.restarted_at.clone(),
        now: epoch_now(),
        environ: std::env::vars_os().collect(),
        execve: &mut execve,
        log: &mut log,
        wait: &mut wait,
    };
    match worker.run(&mut env) {
        Ok(code) => code,
        Err(exit) => finish(exit),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::http::testserver::{json as answer, start};
    use crate::outbox::json;
    use std::ffi::CString;
    use std::io;

    fn handoff(server: &str, following: bool) -> Handoff {
        let text = format!(
            concat!(
                r#"{{"accept_any": true, "data_dir": "/tmp/rcmw-w", "follow_tail": null, "following": {}, "#,
                r#""git_fetch_timeout_seconds": 600, "grace_seconds": 10, "#,
                r#""host": {{"gpu": "auto", "history_samples": 60, "interval_seconds": 5, "top_processes": 5}}, "#,
                r#""keep_workspace_on_failure": true, "lanes": 1, "name": "build-02", "once": false, "#,
                r#""pool": "mac", "python": "3.11.15", "repos": [], "#,
                r#""restart": {{"argv": ["/py", "-P", "-c", "boot", "worker", "--config", "w.toml"], "#,
                r#""drop_env": ["RCM_FOLLOWED"], "stamp_env": "RCM_WORKER_RESTARTED_AT"}}, "#,
                r#""server": "{}", "server_name": "", "token": "tok"}}"#
            ),
            following, server
        );
        handoff::parse(&text).unwrap()
    }

    struct Run {
        exit: Result<Value, Exit>,
        logs: Vec<String>,
        execs: Vec<(String, Vec<String>, Vec<String>)>,
        waits: usize,
    }

    fn run_start(url: &str, following: bool, restarted_at: Option<&str>, exec_fails: bool, stop_after_waits: usize) -> Run {
        let client = WorkerClient::new(url, "tok").unwrap();
        let h = handoff(url, following);
        let mut logs = Vec::new();
        let mut execs = Vec::new();
        let mut waits = 0usize;
        let exit = {
            let mut log = |m: &str| logs.push(m.to_string());
            let mut execve = |p: &CString, a: &[CString], e: &[CString]| {
                let s = |c: &CString| c.to_str().unwrap().to_string();
                execs.push((s(p), a.iter().map(s).collect(), e.iter().map(s).collect()));
                if exec_fails { io::Error::from_raw_os_error(libc::ENOENT) } else { io::Error::other("fake exec returned") }
            };
            let mut wait = |_: Duration| {
                waits += 1;
                waits >= stop_after_waits
            };
            let mut env = StartEnv {
                restarted_at: restarted_at.map(str::to_string),
                now: 1_000_000.0,
                environ: vec![("HOME".into(), "/h".into()), ("RCM_FOLLOWED".into(), "x".into())],
                execve: &mut execve,
                log: &mut log,
                wait: &mut wait,
            };
            start_register(&client, &h, "build-02", &mut env)
        };
        Run { exit, logs, execs, waits }
    }

    fn vector_rows() -> Vec<Value> {
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/worker/refused.json");
        let doc = json::parse(&std::fs::read_to_string(path).unwrap()).unwrap();
        match doc.get("cases").unwrap() {
            Value::Array(items) => items
                .iter()
                .filter(|c| c.get("input").and_then(|i| i.get("kind")).and_then(Value::as_str) == Some("register"))
                .cloned()
                .collect(),
            _ => panic!(),
        }
    }

    #[test]
    fn rw11_the_register_rows_of_the_refused_vector() {
        let rows = vector_rows();
        assert!(rows.len() >= 8, "{}", rows.len());
        for row in rows {
            let input = row.get("input").unwrap();
            let status = input.get("status").and_then(Value::as_py_int).unwrap() as u16;
            let message = input.get("message").and_then(Value::as_str).unwrap().to_string();
            let mut body = match input.get("body") {
                Some(Value::Object(items)) => items.clone(),
                _ => Vec::new(),
            };
            body.insert(0, ("error".into(), Value::Str(message)));
            let text = crate::client::dumps(&Value::Object(body));
            let srv = start(move |_, _| Some(answer(status, &text)));
            let got = run_start(&srv.url(), true, None, false, 1);
            let want = row.get("expect").unwrap();
            let id = row.get("id").and_then(Value::as_str).unwrap();
            let exit = got.exit.expect_err(id);
            assert_eq!(i128::from(exit.code), want.get("exit").and_then(Value::as_py_int).unwrap(), "{id}");
            assert_eq!(exit.message, want.get("message").and_then(Value::as_str).unwrap(), "{id}");
            assert!(got.execs.is_empty(), "{id}");
        }
    }

    #[test]
    fn rl13_version_409_while_following_execs_the_restart() {
        let srv = start(|_, _| Some(answer(409, r#"{"error": "server runs 9.9.9", "server_version": "9.9.9"}"#)));
        let got = run_start(&srv.url(), true, None, false, 1);
        assert_eq!(got.execs.len(), 1);
        let (path, argv, env) = &got.execs[0];
        assert_eq!(path, "/py");
        assert_eq!(argv, &["/py", "-P", "-c", "boot", "worker", "--config", "w.toml"]);
        assert_eq!(env, &["HOME=/h", "RCM_WORKER_RESTARTED_AT=1000000"]);
        assert!(got.logs.contains(&"register: server runs v9.9.9 — following".to_string()), "{:?}", got.logs);
        // 가짜 exec 가 돌아왔다 — 진짜라면 실패다: restart failed 와 종료 1
        let exit = got.exit.unwrap_err();
        assert_eq!(exit.code, 1);
        assert!(got.logs.iter().any(|l| l.starts_with("restart failed: ")), "{:?}", got.logs);
    }

    #[test]
    fn rl32_version_409_without_following_ends_with_its_message() {
        let srv = start(|_, _| Some(answer(409, r#"{"error": "server runs 9.9.9", "server_version": "9.9.9"}"#)));
        let got = run_start(&srv.url(), false, None, false, 1);
        assert!(got.execs.is_empty());
        assert_eq!(got.exit.unwrap_err(), Exit::new(2, "server runs 9.9.9"));
    }

    #[test]
    fn rl32_version_409_right_after_a_restart_does_not_loop() {
        let srv = start(|_, _| Some(answer(409, r#"{"error": "server runs 9.9.9", "server_version": "9.9.9"}"#)));
        let got = run_start(&srv.url(), true, Some("999900"), false, 1);
        assert!(got.execs.is_empty());
        let want = format!("server runs 9.9.9 · not following: already following v{}", crate::VERSION);
        assert_eq!(got.exit.unwrap_err(), Exit::new(2, want));
    }

    #[test]
    fn rl32_a_malformed_or_same_server_version_is_the_plain_409() {
        for (v, logged) in [("\"x y\"", true), (&format!("\"{}\"", crate::VERSION)[..], false), ("5", true)] {
            let text = format!(r#"{{"error": "version mismatch", "server_version": {v}}}"#);
            let srv = start(move |_, _| Some(answer(409, &text)));
            let got = run_start(&srv.url(), true, None, false, 1);
            assert!(got.execs.is_empty());
            assert_eq!(got.exit.unwrap_err(), Exit::new(2, "version mismatch"));
            assert_eq!(got.logs.contains(&"ignoring a malformed server_version from the server".to_string()), logged);
        }
    }

    #[test]
    fn rl13_a_failed_restart_exec_is_exit_one() {
        let srv = start(|_, _| Some(answer(409, r#"{"error": "x", "server_version": "9.9.9"}"#)));
        let got = run_start(&srv.url(), true, None, true, 1);
        assert_eq!(got.exit.unwrap_err().code, 1);
        assert!(got.logs.iter().any(|l| l.starts_with("restart failed: ")), "{:?}", got.logs);
    }

    #[test]
    fn rw11_an_unreachable_server_is_retried_every_five_seconds() {
        let port = {
            let l = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
            l.local_addr().unwrap().port()
        };
        let got = run_start(&format!("http://127.0.0.1:{port}"), true, None, false, 3);
        assert_eq!(got.waits, 3);
        assert_eq!(got.exit.unwrap_err(), Exit::new(0, "stopped before registering"));
        assert_eq!(got.logs.len(), 3);
        assert!(got.logs[0].starts_with("register: cannot reach "), "{:?}", got.logs);
        assert!(got.logs[0].ends_with(" — retrying in 5s"), "{:?}", got.logs);
    }

    #[test]
    fn rw11_a_redirect_at_register_ends_like_a_refusal_and_is_not_followed() {
        let other = start(|_, _| Some(answer(200, "{}")));
        let loc = other.url();
        let srv = start(move |_, _| Some(format!("HTTP/1.1 301 X\r\nLocation: {loc}\r\nContent-Length: 0\r\n\r\n").into_bytes()));
        let got = run_start(&srv.url(), true, None, false, 1);
        assert_eq!(got.exit.unwrap_err(), Exit::new(2, crate::client::redirect_line(301)));
        assert_eq!(*other.connections.lock().unwrap(), 0);
    }

    #[test]
    fn rw35_register_carries_worker_impl_and_succeeds() {
        let srv = start(|_, _| Some(answer(200, r#"{"name": "build-02", "heartbeat_seconds": 5}"#)));
        let got = run_start(&srv.url(), true, None, false, 1);
        let out = got.exit.unwrap();
        assert_eq!(out.get("name").and_then(Value::as_str), Some("build-02"));
        let body = String::from_utf8(srv.requests()[0].body.clone()).unwrap();
        assert!(body.ends_with(r#", "worker_impl": "rust"}"#), "{body}");
        assert!(body.contains(&format!(r#""version": "{}""#, crate::VERSION)), "{body}");
    }

    #[test]
    fn rw21_valid_version_is_pythons() {
        for ok in ["0.13.0", "1", "1.2.3-rc1", "1.2+local.5", "10.0.0.dev3"] {
            assert!(valid_version(ok), "{ok}");
        }
        for bad in ["", "v1", "1.", "1..2", "1.2 ", "x", "1-", &"1".repeat(65)] {
            assert!(!valid_version(bad), "{bad}");
        }
    }

    // ── 워커 고리 ────────────────────────────────────────────────────────────

    fn tmp(tag: &str) -> std::path::PathBuf {
        let d = std::env::temp_dir().join(format!("rcmw-worker-{tag}-{}-{}", std::process::id(), crate::client::session_id()));
        std::fs::create_dir_all(&d).unwrap();
        d
    }

    fn loop_handoff(server: &str, data: &Path, once: bool) -> Handoff {
        let text = format!(
            concat!(
                r#"{{"accept_any": true, "data_dir": "{}", "follow_tail": null, "following": false, "#,
                r#""git_fetch_timeout_seconds": 600, "grace_seconds": 2, "#,
                r#""host": {{"gpu": "auto", "history_samples": 60, "interval_seconds": 5, "top_processes": 5}}, "#,
                r#""keep_workspace_on_failure": false, "lanes": 1, "name": "build-02", "once": {}, "#,
                r#""pool": "mac", "python": "3.11.15", "repos": [], "#,
                r#""restart": {{"argv": ["/py"], "drop_env": [], "stamp_env": "RCM_WORKER_RESTARTED_AT"}}, "#,
                r#""server": "{}", "server_name": "", "token": "tok"}}"#
            ),
            data.display(),
            once,
            server
        );
        handoff::parse(&text).unwrap()
    }

    type Logs = Arc<Mutex<Vec<String>>>;

    fn worker_at(url: &str, data: &Path, once: bool) -> (Arc<Worker>, Logs) {
        let logs: Logs = Arc::new(Mutex::new(Vec::new()));
        let l2 = logs.clone();
        let mut client = WorkerClient::new(url, "tok").unwrap();
        client.pool = Some("mac".into());
        let w = Worker::new(loop_handoff(url, data, once), client, "build-02".into(), Arc::new(move |m: &str| l2.lock().unwrap().push(m.to_string())), Clock::default());
        (w, logs)
    }

    fn run_worker(w: &Arc<Worker>) -> Result<i32, Exit> {
        let mut log = |_: &str| {};
        let mut execve = |_: &CString, _: &[CString], _: &[CString]| io::Error::other("no exec in tests");
        let stop = Arc::clone(w);
        let mut wait = move |d: Duration| stop.stopping.wait(d.as_secs_f64());
        let mut env = StartEnv {
            restarted_at: None,
            now: epoch_now(),
            environ: Vec::new(),
            execve: &mut execve,
            log: &mut log,
            wait: &mut wait,
        };
        w.run(&mut env)
    }

    fn claim_answer(argv: &str, extra: &str) -> String {
        format!(
            concat!(
                r#"{{"job": {{"id": 1, "preset": "lin", "state": "running", "source": {{"mode": "tree"}}, "#,
                r#""requester": {{"name": "ci", "label": "ci"}}, "inputs": {{}}{}}}, "#,
                r#""preset": {{"name": "lin", "argv": {}, "env": {{"N": 5}}, "env_passthrough": ["PATH"]}}}}"#
            ),
            extra, argv
        )
    }

    fn job_server(claim: String, tarball: Vec<u8>) -> crate::http::testserver::Server {
        let claimed = Arc::new(AtomicBool::new(false));
        start(move |req, _| {
            let line = req.request_line().to_string();
            let path = line.split(' ').nth(1).unwrap_or("").to_string();
            Some(match path.as_str() {
                "/worker/spec?pool=mac" => answer(200, r#"{"worker_protocol": 2}"#),
                "/api/whoami" => answer(200, r#"{"name": "build-02", "role": "worker"}"#),
                "/worker/register" => answer(
                    200,
                    r#"{"name": "build-02", "pool": "mac", "lanes": 1, "heartbeat_seconds": 1, "claim_wait_seconds": 0}"#,
                ),
                "/worker/claim" if !claimed.swap(true, Ordering::SeqCst) => answer(200, &claim),
                "/worker/claim" => b"HTTP/1.1 204 X\r\n\r\n".to_vec(),
                "/worker/jobs/1/tree" => {
                    let mut out = format!("HTTP/1.1 200 OK\r\nContent-Length: {}\r\n\r\n", tarball.len()).into_bytes();
                    out.extend_from_slice(&tarball);
                    out
                }
                _ => answer(200, "{}"),
            })
        })
    }

    fn paths(srv: &crate::http::testserver::Server) -> Vec<String> {
        srv.requests()
            .iter()
            .map(|r| r.request_line().rsplit_once(' ').map(|x| x.0.to_string()).unwrap_or_default())
            .filter(|l| l != "POST /worker/heartbeat")
            .collect()
    }

    #[test]
    fn rw10_rl14_a_tree_job_runs_end_to_end_in_pythons_request_order() {
        use crate::tar::tests::{gzip, tar_bytes};
        let script = b"#!/bin/sh\necho \"hi $N\"\n".to_vec();
        let tarball = gzip(&tar_bytes(&[("run.sh".into(), b'0', 0o755, script, String::new())]));
        let srv = job_server(claim_answer(r#"["/bin/sh", "run.sh"]"#, ""), tarball);
        let data = tmp("e2e");
        let (w, logs) = worker_at(&srv.url(), &data, true);
        assert_eq!(run_worker(&w), Ok(0));
        // 골든 success.jsonl 의 순서(능력 보고는 PR5) — heartbeat 는 따로 돈다. phase 는 보내는
        // 스레드가 마지막 값만 보내므로 스냅샷 GET 과 앞뒤가 바뀌거나 하나로 합쳐질 수 있다(Python 도
        // 같다) — phase 는 따로 본다
        let all = paths(&srv);
        let phases = all.iter().filter(|p| *p == "POST /worker/jobs/1/phase").count();
        assert!((1..=2).contains(&phases), "{all:?}");
        let seen: Vec<&String> = all.iter().filter(|p| *p != "POST /worker/jobs/1/phase").collect();
        assert_eq!(
            seen,
            [
                "GET /worker/spec?pool=mac",
                "GET /api/whoami",
                "POST /worker/register",
                "POST /worker/claim",
                "GET /worker/jobs/1/tree",
                "POST /worker/jobs/1/log",
                "POST /worker/jobs/1/finish",
            ]
        );
        let last_phase = srv.requests().into_iter().filter(|r| r.request_line().contains("/phase ")).last().unwrap();
        assert!(String::from_utf8(last_phase.body).unwrap().ends_with(r#""phase": "executing"}"#));
        let reqs = srv.requests();
        let body = |p: &str| String::from_utf8(reqs.iter().find(|r| r.request_line().contains(p)).unwrap().body.clone()).unwrap();
        assert_eq!(body("/log "), "hi 5\n");
        let fin = body("/finish ");
        assert!(fin.contains(r#""outcome": "succeeded", "exit_code": 0, "log_bytes": 5, "finished_at": ""#), "{fin}");
        let hb = reqs.iter().find(|r| r.request_line().starts_with("POST /worker/heartbeat")).unwrap();
        let hb = String::from_utf8(hb.body.clone()).unwrap();
        assert!(hb.contains(r#""seq": 1, "claims_settled": 0}"#), "{hb}");
        let logs = logs.lock().unwrap().clone();
        let banner = format!("rcm worker build-02 · pool mac · lanes 1 · server {} · heartbeat 1s", srv.url());
        assert!(logs.contains(&banner), "{logs:?}");
        assert!(logs.contains(&"lane 1: claimed #1 lin".to_string()), "{logs:?}");
        assert!(logs.iter().any(|l| l.starts_with("lane 1: #1 succeeded in ")), "{logs:?}");
        assert_eq!(logs.last().map(String::as_str), Some("stopped"));
        // 보고가 끝난 잡 폴더는 지운다 · 워크스페이스도(성공)
        let sid = w.session_id().to_string();
        assert!(!data.join("worker-sessions").join(&sid).join("jobs/1").exists());
        assert!(!data.join("workspaces/1").exists());
        assert!(data.join("worker-sessions").join(&sid).join("ok_at.json").exists());
        let _ = std::fs::remove_dir_all(&data);
    }

    fn contract(id: &str) -> String {
        let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/worker/log_contract.json");
        let doc = json::parse(&std::fs::read_to_string(path).unwrap()).unwrap();
        let Some(Value::Array(cases)) = doc.get("cases") else { panic!() };
        let case = cases.iter().find(|c| c.get("id").and_then(Value::as_str) == Some(id)).unwrap();
        case.get("expect").and_then(Value::as_str).unwrap().to_string()
    }

    fn fill(template: &str, values: &[(&str, &str)]) -> String {
        values.iter().fold(template.to_string(), |t, (k, v)| t.replace(&format!("<{k}>"), v))
    }

    #[test]
    fn rw34_the_worker_log_lines_are_the_log_contract_bytes() {
        assert_eq!(watchdog::no_answer_line(9, 265), fill(&contract("self_stop_no_answer"), &[("id", "9"), ("seconds", "265")]));
        assert_eq!(FENCED, contract("fenced"));
        // 버전 409 의 따라가기 줄 — follow_409 가 찍는 그대로
        let srv = start(|_, _| Some(answer(409, r#"{"error": "x", "server_version": "9.9.9"}"#)));
        let got = run_start(&srv.url(), true, None, false, 1);
        let want = fill(&contract("follow_409"), &[("version", "9.9.9")]);
        assert!(got.logs.contains(&want), "{:?}", got.logs);
        // 기동 줄 — 고리 전체를 한 번 돌려 찍힌 줄을 본다
        use crate::tar::tests::{gzip, tar_bytes};
        let srv = job_server(claim_answer(r#"["/bin/sh", "-c", "true"]"#, ""), gzip(&tar_bytes(&[])));
        let data = tmp("rw34");
        let (w, logs) = worker_at(&srv.url(), &data, true);
        assert_eq!(run_worker(&w), Ok(0));
        let url = srv.url();
        let banner = fill(&contract("start_banner"), &[("name", "build-02"), ("pool", "mac"), ("lanes", "1"), ("server", &url), ("seconds", "1")]);
        assert!(logs.lock().unwrap().contains(&banner), "{banner}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw16_a_rejected_snapshot_closes_failed_with_its_code_and_no_process() {
        use crate::tar::tests::{gzip, tar_bytes};
        let tarball = gzip(&tar_bytes(&[("../evil".into(), b'0', 0o644, b"x".to_vec(), String::new())]));
        let srv = job_server(claim_answer(r#"["/bin/sh", "-c", "touch ran"]"#, ""), tarball);
        let data = tmp("rej");
        let (w, logs) = worker_at(&srv.url(), &data, true);
        assert_eq!(run_worker(&w), Ok(0));
        let reqs = srv.requests();
        let fin = reqs.iter().find(|r| r.request_line().contains("/finish ")).unwrap();
        let fin = String::from_utf8(fin.body.clone()).unwrap();
        assert!(
            fin.contains(concat!(
                r#""outcome": "failed", "exit_code": null, "log_bytes": "#
            )),
            "{fin}"
        );
        assert!(fin.contains(r#""group_gone": true, "summary": "snapshot rejected: member escapes the workspace: evil", "summary_code": "snapshot_rejected", "summary_args": {"kind": "escapes_workspace", "member": "evil"}, "artifacts": {"state": "skipped""#), "{fin}");
        // 원문은 보호된 잡 로그로
        let log = reqs.iter().find(|r| r.request_line().contains("/log ")).unwrap();
        assert!(String::from_utf8_lossy(&log.body).starts_with("[rcm] OutsideDestinationError: ../evil"), "{:?}", String::from_utf8_lossy(&log.body));
        assert!(!data.join("ran").exists() && !data.join("workspaces/ran").exists());
        assert!(logs.lock().unwrap().iter().any(|l| l == "lane 1: #1 failed — snapshot rejected: member escapes the workspace: evil"));
        let _ = std::fs::remove_dir_all(&data);
    }

    /// 첫 claim 에 답하기 전에 `worker-sessions/<S>/jobs/1` 을 파일로 만들어 둔다 — 그 잡의
    /// `claim.json` · `proc.json` 을 쓸 수 없다(RW4 (c))
    fn blocked_job_server(data: PathBuf, claim: String) -> crate::http::testserver::Server {
        let claimed = Arc::new(AtomicBool::new(false));
        start(move |req, _| {
            let line = req.request_line().to_string();
            let path = line.split(' ').nth(1).unwrap_or("").to_string();
            Some(match path.as_str() {
                "/worker/spec?pool=mac" => answer(200, r#"{"worker_protocol": 2}"#),
                "/api/whoami" => answer(200, r#"{"name": "build-02"}"#),
                "/worker/register" => answer(200, r#"{"name": "build-02", "pool": "mac", "lanes": 1, "heartbeat_seconds": 1}"#),
                "/worker/claim" if !claimed.swap(true, Ordering::SeqCst) => {
                    let body = json::parse(&String::from_utf8_lossy(&req.body)).unwrap();
                    let sid = body.get("worker_session_id").and_then(Value::as_str).unwrap().to_string();
                    let jobs = data.join("worker-sessions").join(sid).join("jobs");
                    std::fs::create_dir_all(&jobs).unwrap();
                    std::fs::write(jobs.join("1"), b"not a folder").unwrap();
                    answer(200, &claim)
                }
                "/worker/claim" => b"HTTP/1.1 204 X\r\n\r\n".to_vec(),
                "/worker/jobs/1/tree" => {
                    let tarball = crate::tar::tests::gzip(&crate::tar::tests::tar_bytes(&[]));
                    let mut out = format!("HTTP/1.1 200 OK\r\nContent-Length: {}\r\n\r\n", tarball.len()).into_bytes();
                    out.extend_from_slice(&tarball);
                    out
                }
                _ => answer(200, "{}"),
            })
        })
    }

    #[test]
    fn rw4_c_an_irreversible_job_whose_proc_record_cannot_be_written_is_not_started() {
        let data = tmp("rw4c");
        let marker = data.join("ran");
        let argv = format!(r#"["/usr/bin/touch", "{}"]"#, marker.display());
        let extra = r#", "irreversible": true, "disconnect_grace_seconds": 300"#;
        let srv = blocked_job_server(data.clone(), claim_answer(&argv, extra));
        let (w, logs) = worker_at(&srv.url(), &data, true);
        assert_eq!(run_worker(&w), Ok(0));
        assert!(!marker.exists(), "the irreversible command must not start");
        let reqs = srv.requests();
        let fin = reqs.iter().find(|r| r.request_line().contains("/finish ")).unwrap();
        let fin = String::from_utf8(fin.body.clone()).unwrap();
        assert!(fin.contains(r#""outcome": "failed", "exit_code": null"#), "{fin}");
        assert!(fin.contains(r#""group_gone": true"#), "{fin}");
        // Python `_write_json` 의 `mkdir(exist_ok=True)` 가 그 자리의 파일에 FileExistsError 를 낸다
        assert!(fin.contains(r#""summary_code": "launch_failed", "summary_args": {"error": "FileExistsError"}"#), "{fin}");
        let logs = logs.lock().unwrap().clone();
        assert!(logs.contains(&"#1 session folder: FileExistsError".to_string()), "{logs:?}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw4_c_a_plain_job_whose_proc_record_cannot_be_written_still_runs() {
        let data = tmp("rw4plain");
        let marker = data.join("ran");
        let argv = format!(r#"["/usr/bin/touch", "{}"]"#, marker.display());
        let srv = blocked_job_server(data.clone(), claim_answer(&argv, ""));
        let (w, _) = worker_at(&srv.url(), &data, true);
        assert_eq!(run_worker(&w), Ok(0));
        assert!(marker.exists(), "a plain job runs after the log line");
        let fin = srv.requests().into_iter().find(|r| r.request_line().contains("/finish ")).unwrap();
        assert!(String::from_utf8(fin.body).unwrap().contains(r#""outcome": "succeeded", "exit_code": 0"#));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw4_d_a_missing_command_closes_with_its_launch_code() {
        let data = tmp("rw4d");
        let srv = job_server(claim_answer(r#"["/nonexistent/rcm-no-such-tool"]"#, ""), crate::tar::tests::gzip(&crate::tar::tests::tar_bytes(&[])));
        let (w, _) = worker_at(&srv.url(), &data, true);
        assert_eq!(run_worker(&w), Ok(0));
        let reqs = srv.requests();
        let fin = String::from_utf8(reqs.iter().find(|r| r.request_line().contains("/finish ")).unwrap().body.clone()).unwrap();
        assert!(fin.contains(r#""summary": "the preset's command was not found", "summary_code": "launch_executable_missing", "summary_args": {}"#), "{fin}");
        // argv[0] 은 공개 요약이 아니라 보호된 잡 로그로만
        assert!(!fin.contains("rcm-no-such-tool"), "{fin}");
        let log = reqs.iter().find(|r| r.request_line().contains("/log ")).unwrap();
        assert!(String::from_utf8_lossy(&log.body).contains("cannot start '/nonexistent/rcm-no-such-tool'"));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw11_rl25_an_old_server_ends_with_exit_three_before_any_post() {
        let srv = start(|req, _| {
            Some(if req.request_line().starts_with("GET /worker/spec") {
                answer(404, r#"{"error": "not found"}"#)
            } else {
                answer(200, &format!(r#"{{"version": "{}"}}"#, crate::VERSION))
            })
        });
        let data = tmp("old");
        let (w, _) = worker_at(&srv.url(), &data, true);
        assert_eq!(run_worker(&w), Err(Exit::new(EXIT_PROTOCOL, PROTOCOL_OLD_SERVER)));
        assert!(srv.requests().iter().all(|r| r.request_line().starts_with("GET ")));
        // 세션 폴더는 프로토콜 확인 뒤에 만든다
        assert!(!data.join("worker-sessions").exists() || std::fs::read_dir(data.join("worker-sessions")).unwrap().next().is_none());
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw13_rl50_a_stale_heartbeat_answer_does_not_apply_cancel_or_pause() {
        let srv = start(|_, _| Some(answer(200, r#"{"cancel": [9], "paused": true, "timeout_seconds": 90}"#)));
        let data = tmp("hb");
        let (w, _) = worker_at(&srv.url(), &data, true);
        {
            let mut st = w.st.lock().unwrap();
            st.hb_applied = 5;
            st.hb_seq = 3;
            st.claim_seq = 7;
            st.open_claims.insert(6);
            st.open_claims.insert(7);
            st.running.insert(4, 1);
        }
        assert!(w.heartbeat_once());
        {
            let st = w.st.lock().unwrap();
            assert!(st.cancel_requested.is_empty() && !st.paused, "seq 4 ≤ applied 5 — not applied");
            assert_eq!(st.timeout_seconds, 90);
        }
        let body = String::from_utf8(srv.requests()[0].body.clone()).unwrap();
        // 열린 claim 6 · 7 → 끝난 claim 은 5 까지
        assert!(body.ends_with(r#""jobs": [4], "seq": 4, "claims_settled": 5}"#), "{body}");
        w.st.lock().unwrap().hb_seq = 10;
        assert!(w.heartbeat_once());
        let st = w.st.lock().unwrap();
        assert!(st.cancel_requested.contains(&9) && st.paused);
        assert_eq!(st.hb_applied, 11);
        drop(st);
        let _ = std::fs::remove_dir_all(&data);
    }

    fn observed(w: &Arc<Worker>, job_id: u64, irreversible: bool) -> Arc<Observed> {
        let ob = Arc::new(JobOutbox::new(None));
        let proc: Arc<dyn Proc> = Arc::clone(w) as Arc<dyn Proc>;
        let sender = JobSender::new(proc, job_id, ob.clone(), w.client.clone(), None, false);
        let o = Arc::new(Observed {
            worker: Arc::clone(w),
            job_id,
            outbox: ob,
            sender: sender.clone(),
            irreversible,
            grace_seconds: Some(300),
            grace_j: 10,
            self_stop: AtomicBool::new(false),
            self_stop_seconds: AtomicI64::new(0),
            closed_stop: AtomicBool::new(false),
            closed_state: Mutex::new(None),
            launching: AtomicBool::new(false),
            finish_sent: AtomicBool::new(false),
            last_wake: Mutex::new(0.0),
        });
        let mut st = w.st.lock().unwrap();
        st.observers.insert(job_id, o.clone());
        st.senders.insert(job_id, sender);
        o
    }

    #[test]
    fn rw15_rl10_the_w4_table_stops_only_what_it_must() {
        let data = tmp("w4");
        let (w, logs) = worker_at("http://127.0.0.1:9", &data, true);
        let plain = observed(&w, 1, false);
        let marked = observed(&w, 2, true);
        let cancelled = observed(&w, 3, false);
        let recorded = observed(&w, 4, false);
        w.job_closed(1, "lost", false);
        w.job_closed(2, "lost", false);
        w.job_closed(3, "lost", true);
        recorded.outbox.state().finish = Some(Value::Object(Vec::new()));
        w.job_closed(4, "succeeded", false);
        w.job_closed(5, "queued", false);
        use runner::Observer as _;
        assert!(!plain.should_cancel(), "a plain lost job keeps running (decision 253 · 322)");
        assert!(marked.should_cancel());
        assert!(cancelled.should_cancel());
        assert!(recorded.should_cancel() && recorded.outbox.state().done);
        let logs = logs.lock().unwrap().clone();
        assert!(logs.contains(&"#4 finish: the server already has it (succeeded)".to_string()), "{logs:?}");
        assert!(logs.contains(&"#5: server reports queued (a claimed job cannot be) — ignoring".to_string()), "{logs:?}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw5_rl1_the_watchdog_tick_stops_only_irreversible_jobs() {
        let data = tmp("dog");
        let srv = start(|_, _| Some(answer(200, "{}")));
        let (w, logs) = worker_at(&srv.url(), &data, true);
        let owner = session::owner_of(&srv.url(), "", "build-02");
        let dir = SessionDir::prepare(&data, w.session_id(), owner, 2.0, Notes::new(Arc::new(|_: &str| {}))).unwrap();
        *w.session.lock().unwrap() = Some(dir);
        let plain = observed(&w, 1, false);
        let marked = observed(&w, 2, true);
        // 300초 G · grace 10 → 문턱 265초. ok_at 을 266초 전으로
        let now = (w.epoch(), w.mono());
        w.mark_ok(now.0 - 266.0, now.1 - 266.0);
        w.watchdog_tick();
        assert!(!plain.self_stop.load(Ordering::SeqCst));
        assert!(marked.self_stop.load(Ordering::SeqCst));
        assert!(marked.self_stop_seconds.load(Ordering::SeqCst) >= 266);
        let logs = logs.lock().unwrap().clone();
        assert!(logs.iter().any(|l| l.starts_with("#2: no answer from the server for 26")), "{logs:?}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw15_rl21_the_heartbeat_answer_closes_jobs_through_the_w4_table() {
        let srv = start(|_, _| Some(answer(200, r#"{"closed_jobs": [{"id": 2, "state": "cancelled"}, {"id": "x", "state": "lost"}]}"#)));
        let data = tmp("hbclosed");
        let (w, _) = worker_at(&srv.url(), &data, true);
        let o = observed(&w, 2, false);
        assert!(w.heartbeat_once());
        use runner::Observer as _;
        assert!(o.should_cancel());
        assert_eq!(o.closed_state.lock().unwrap().as_deref(), Some("cancelled"));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw25_p6_gap1_a_start_that_cannot_register_leaves_no_session_folder() {
        let srv = start(|req, _| {
            let line = req.request_line().to_string();
            Some(if line.starts_with("GET /worker/spec") {
                answer(200, r#"{"worker_protocol": 2}"#)
            } else if line.starts_with("GET /api/whoami") {
                answer(200, r#"{"name": "build-02"}"#)
            } else {
                answer(401, r#"{"error": "unauthorized"}"#)
            })
        });
        let data = tmp("gap1");
        let (w, _) = worker_at(&srv.url(), &data, true);
        assert_eq!(run_worker(&w), Err(Exit::new(2, "unauthorized — set RCM_WORKER_TOKEN")));
        let left: Vec<_> = std::fs::read_dir(data.join("worker-sessions")).unwrap().collect();
        assert!(left.is_empty(), "{left:?}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw15_a_fenced_heartbeat_stops_every_lane_with_exit_zero() {
        let srv = start(|_, _| Some(answer(409, r#"{"error": "fenced", "code": "session_fenced"}"#)));
        let data = tmp("fence");
        let (w, logs) = worker_at(&srv.url(), &data, true);
        w.exit_code.store(2, Ordering::SeqCst);
        assert!(!w.heartbeat_once());
        assert!(w.stopping.is_set() && w.fenced());
        assert_eq!(w.exit_code.load(Ordering::SeqCst), 0);
        assert_eq!(logs.lock().unwrap().as_slice(), &[format!("heartbeat: {FENCED}")]);
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw16_summaries_and_args_are_pythons() {
        let (t, c, a) = outcome_summary("snapshot_rejected", &[("kind".into(), Value::Str("link_outside".into())), ("member".into(), Value::Str("a/\u{202e}b/".into()))]);
        assert_eq!((t.as_str(), c.as_str()), ("snapshot rejected: link points outside the workspace: b", "snapshot_rejected"));
        assert_eq!(a[1], ("member".to_string(), Value::Str("b".into())));
        let (t, _, a) = outcome_summary("tool_missing", &[("tool".into(), Value::Str("/opt/x/bin/xcrun".into()))]);
        assert_eq!((t.as_str(), a[0].1.as_str()), ("required tool xcrun is missing", Some("xcrun")));
        let (t, _, a) = outcome_summary("launch_failed", &[("error".into(), Value::Str("ghp_token-like".into()))]);
        assert_eq!((t.as_str(), a.len()), ("the preset's command could not be started (?)", 0));
        assert_eq!(summary_text("snapshot_download_failed", &[("status".into(), Value::Int(404))]), "cannot download the snapshot from the server (HTTP 404)");
        assert_eq!(fmt_seconds(59.9), "59s");
        assert_eq!(fmt_seconds(61.0), "1m 01s");
        assert_eq!(fmt_seconds(3725.0), "1h 02m");
        assert_eq!(iso_z(1_700_000_000.7), "2023-11-14T22:13:20Z");
    }

    // ── M5u PR4 셋째 라운드: 죽은 세션 큐 · 안전망 · 등록 답 (§7.5 프로토콜 고리 변이) ──

    /// 지금의 벽시계(초) — 죽은 세션 시험의 고정 벽시계
    fn wall_now() -> f64 {
        SystemTime::now().duration_since(UNIX_EPOCH).unwrap().as_secs_f64()
    }

    /// 죽은 세션 D 하나를 디스크에 만든다. 잡 1 은 끝나 finish 가 큐에 있고 로그 `body` 는 아직 다
    /// 보내지 않았다. `proc` 이 있으면 그 바이트를 `proc.json` 으로 둔다(없으면 띄운 적 없음 —
    /// 확인됨). 잠금은 놓고 돌아온다
    fn dead_session(data: &Path, url: &str, ended_at: f64, proc: Option<&[u8]>) -> String {
        let sid = crate::client::session_id();
        let owner = session::owner_of(url, "", "build-02");
        let s = SessionDir::prepare(data, &sid, owner, 2.0, Notes::new(Arc::new(|_: &str| {}))).unwrap();
        let dir = s.job_dir(1);
        let ob = JobOutbox::new(Some(dir.clone()));
        ob.append(b"late line\n");
        {
            let mut st = ob.state();
            st.finish = Some(json::object(vec![
                ("outcome", Value::Str("failed".into())),
                ("exit_code", Value::Int(5)),
                ("summary", Value::Null),
                ("summary_code", Value::Null),
                ("summary_args", Value::Null),
                ("group_gone", Value::Null),
                ("artifacts", Value::Null),
                ("log_bytes", Value::Int(10)),
                ("finished_at", Value::Str(session::iso_exact(ended_at))),
            ]));
            st.ended_at = Some(ended_at);
        }
        ob.save();
        ob.close();
        if let Some(bytes) = proc {
            std::fs::write(dir.join("proc.json"), bytes).unwrap();
        }
        drop(s);
        sid
    }

    /// 손으로 미는 시계 — 벽시계는 그대로이고 단조 시계는 부를 때마다 `step` 초씩 간다(죽은 세션의
    /// 300초 창이 진짜 시간을 기다리지 않게)
    fn racing_clock(wall: f64, step: f64) -> Clock {
        let mono = Arc::new(Mutex::new(1000.0f64));
        Clock {
            wall: Box::new(move || wall),
            mono: Box::new(move || {
                let mut m = mono.lock().unwrap();
                *m += step;
                *m
            }),
        }
    }

    /// 죽은 세션 시험의 서버 — 등록까지 받고 claim 은 204. `/worker/jobs/1/*` 는 `jobs` 가 답한다
    fn dead_server<F>(jobs: F) -> crate::http::testserver::Server
    where
        F: Fn(&str, usize) -> Vec<u8> + Send + 'static,
    {
        start(move |req, n| {
            let line = req.request_line().to_string();
            let path = line.split(' ').nth(1).unwrap_or("").to_string();
            Some(match path.as_str() {
                "/worker/spec?pool=mac" => answer(200, r#"{"worker_protocol": 2}"#),
                "/api/whoami" => answer(200, r#"{"name": "build-02", "role": "worker"}"#),
                "/worker/register" => answer(
                    200,
                    r#"{"name": "build-02", "pool": "mac", "lanes": 1, "heartbeat_seconds": 1, "claim_wait_seconds": 0}"#,
                ),
                "/worker/claim" => b"HTTP/1.1 204 X\r\n\r\n".to_vec(),
                p if p.starts_with("/worker/jobs/1/") => jobs(p, n),
                _ => answer(200, "{}"),
            })
        })
    }

    /// 워커를 스레드에서 돌리고 등록을 보면 멈춘다. 등록이 `bound` 초 안에 오지 않으면 None
    fn run_until_registered(w: &Arc<Worker>, srv: &crate::http::testserver::Server, bound: f64) -> Option<Result<i32, Exit>> {
        let me = Arc::clone(w);
        let handle = std::thread::spawn(move || run_worker(&me));
        let until = std::time::Instant::now() + Duration::from_secs_f64(bound);
        let registered = || srv.requests().iter().any(|r| r.request_line().starts_with("POST /worker/register"));
        while !registered() && std::time::Instant::now() < until {
            std::thread::sleep(Duration::from_millis(20));
        }
        let seen = registered();
        w.stopping.set();
        let out = handle.join().unwrap();
        seen.then_some(out)
    }

    fn lines(srv: &crate::http::testserver::Server) -> Vec<String> {
        srv.requests().iter().map(|r| r.request_line().rsplit_once(' ').map(|x| x.0.to_string()).unwrap_or_default()).collect()
    }

    #[test]
    fn rw14_a_e_rl46_a_dead_queue_answered_5xx_for_300s_is_left_on_disk_and_the_worker_registers() {
        // RW14 (a)(e) — D 의 로그가 계속 5xx 다. 서버가 응답한 시간이 단조 시계로 300초(+ 빚진 finish
        // 60초)가 되면 큐를 두고 등록한다. 벽시계는 서 있어도(뒤로 가도) 단조 시계로 끝난다. 등록 전에
        // D 의 요청이 먼저 가고, 등록이 받은 D 의 폴더는 지운다
        let wall = wall_now();
        let srv = dead_server(|_, _| answer(503, r#"{"error": "log store down"}"#));
        let data = tmp("dead-5xx");
        let d = dead_session(&data, &srv.url(), wall - 10.0, None);
        let logs: Logs = Arc::new(Mutex::new(Vec::new()));
        let l2 = logs.clone();
        let mut client = WorkerClient::new(&srv.url(), "tok").unwrap();
        client.pool = Some("mac".into());
        let w = Worker::new(
            loop_handoff(&srv.url(), &data, false),
            client,
            "build-02".into(),
            Arc::new(move |m: &str| l2.lock().unwrap().push(m.to_string())),
            racing_clock(wall, 50.0),
        );
        let ran = run_until_registered(&w, &srv, 60.0);
        assert!(ran.is_some(), "the worker never registered behind a dead queue: {:?}", logs.lock().unwrap());
        let order = lines(&srv);
        let reg = order.iter().position(|l| l == "POST /worker/register").unwrap();
        assert!(order[..reg].iter().any(|l| l == "POST /worker/jobs/1/log"), "{order:?}");
        let logs = logs.lock().unwrap().clone();
        let line = format!(
            "dead session {} queue not delivered after 300s of server errors — registering; job #1 will close as restarted-without-job",
            &d[..8]
        );
        assert!(logs.contains(&line), "{logs:?}");
        let body = String::from_utf8(srv.requests()[reg].body.clone()).unwrap();
        assert!(body.contains(&format!(r#""previous_sessions": ["{d}"]"#)), "{body}");
        assert!(!data.join("worker-sessions").join(&d).exists(), "the reported dead folder is still there");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw14_a_rw9_a_dead_queue_stuck_on_an_unreadable_spool_names_local_errors_too() {
        // RW14 (a) · RW9 (a) — D 의 스풀을 읽을 수 없다(로컬 오류)는 것도 300초 창에 들고, 상한의 줄은
        // 서버 오류만이 아니라 로컬 오류도 말한다(batch-7)
        let wall = wall_now();
        let srv = dead_server(|_, _| answer(503, r#"{"error": "log store down"}"#));
        let data = tmp("dead-local");
        let d = dead_session(&data, &srv.url(), wall - 10.0, None);
        let spool = data.join("worker-sessions").join(&d).join("jobs/1").join(crate::outbox::STREAM_FILE);
        // 길이는 그대로 두고 읽기만 막는다(불러올 때 크기는 보이지만 조각을 읽을 수 없다)
        std::fs::set_permissions(&spool, std::os::unix::fs::PermissionsExt::from_mode(0o000)).unwrap();
        let logs: Logs = Arc::new(Mutex::new(Vec::new()));
        let l2 = logs.clone();
        let mut client = WorkerClient::new(&srv.url(), "tok").unwrap();
        client.pool = Some("mac".into());
        let w = Worker::new(
            loop_handoff(&srv.url(), &data, false),
            client,
            "build-02".into(),
            Arc::new(move |m: &str| l2.lock().unwrap().push(m.to_string())),
            racing_clock(wall, 50.0),
        );
        assert!(run_until_registered(&w, &srv, 60.0).is_some(), "{:?}", logs.lock().unwrap());
        let logs = logs.lock().unwrap().clone();
        let line = format!(
            "dead session {} queue not delivered after 300s of server errors or local errors — registering; job #1 will close as restarted-without-job",
            &d[..8]
        );
        assert!(logs.contains(&line), "{logs:?}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw14_b_connection_failures_do_not_count_toward_the_dead_queue_window() {
        // RW14 (b) — 연결 실패 시간은 300초 창에 세지 않는다. 연결이 두 번 끊긴 뒤 서버가 답하면 D 의
        // 큐를 다 보내고(finish 포함) 그 뒤에 등록한다
        let wall = wall_now();
        let flip = Arc::new(AtomicI64::new(0));
        let f2 = flip.clone();
        let srv2 = dead_server(move |p, _| {
            if p.ends_with("/finish") || f2.fetch_add(1, Ordering::SeqCst) >= 2 { answer(200, "{}") } else { Vec::new() }
        });
        let data = tmp("dead-conn");
        let d = dead_session(&data, &srv2.url(), wall - 10.0, None);
        let mut client = WorkerClient::new(&srv2.url(), "tok").unwrap();
        client.pool = Some("mac".into());
        let w = Worker::new(loop_handoff(&srv2.url(), &data, false), client, "build-02".into(), Arc::new(|_: &str| {}), racing_clock(wall, 50.0));
        assert!(run_until_registered(&w, &srv2, 60.0).is_some());
        let order = lines(&srv2);
        let reg = order.iter().position(|l| l == "POST /worker/register").unwrap();
        let fin = order.iter().position(|l| l == "POST /worker/jobs/1/finish");
        assert!(fin.is_some_and(|f| f < reg), "D's finish did not go before the register: {order:?}");
        let body = String::from_utf8(srv2.requests()[fin.unwrap()].body.clone()).unwrap();
        assert!(body.contains(&format!(r#""worker_session_id": "{d}""#)) && body.contains(r#""exit_code": 5"#), "{body}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw1_rl31_a_dead_session_whose_identity_is_unknown_is_logged_and_listed_unverified() {
        // RW1 · RL31 — D 의 proc.json 이 기록이 아니다: 「모름」이다. 한 줄을 남기고 등록은 그 D 를
        // unverified_sessions 로 싣는다(previous 가 아니다 — 홀드가 풀리지 않는다)
        let wall = wall_now();
        let srv = dead_server(|_, _| answer(200, "{}"));
        let data = tmp("dead-unknown");
        let d = dead_session(&data, &srv.url(), wall - 10.0, Some(b"not a record"));
        let logs: Logs = Arc::new(Mutex::new(Vec::new()));
        let l2 = logs.clone();
        let mut client = WorkerClient::new(&srv.url(), "tok").unwrap();
        client.pool = Some("mac".into());
        let w = Worker::new(
            loop_handoff(&srv.url(), &data, false),
            client,
            "build-02".into(),
            Arc::new(move |m: &str| l2.lock().unwrap().push(m.to_string())),
            racing_clock(wall, 1.0),
        );
        assert!(run_until_registered(&w, &srv, 60.0).is_some());
        let logs = logs.lock().unwrap().clone();
        let line = format!("dead session {}: process identity unknown — keeping its group held, checking again later", &d[..8]);
        assert!(logs.contains(&line), "{logs:?}");
        let reqs = srv.requests();
        let reg = reqs.iter().find(|r| r.request_line().starts_with("POST /worker/register")).unwrap();
        let body = String::from_utf8(reg.body.clone()).unwrap();
        assert!(body.contains(&format!(r#""unverified_sessions": ["{d}"]"#)), "{body}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw4_the_safety_net_closes_a_job_whose_workspace_cannot_be_made() {
        // RW4 — 워크스페이스를 만들 수 없다(OS 오류): 바깥 안전망이 잡을 `worker error` 로 닫고 띄운
        // 적이 없으니 그룹은 없다고 싣는다. 잡이 running 에 남지 않는다
        use crate::tar::tests::{gzip, tar_bytes};
        let tarball = gzip(&tar_bytes(&[("run.sh".into(), b'0', 0o755, b"#!/bin/sh\necho hi\n".to_vec(), String::new())]));
        let srv = job_server(claim_answer(r#"["/bin/sh", "run.sh"]"#, ""), tarball);
        let data = tmp("safety");
        std::fs::write(data.join("workspaces"), b"not a folder").unwrap();
        let (w, logs) = worker_at(&srv.url(), &data, true);
        assert_eq!(run_worker(&w), Ok(0));
        let reqs = srv.requests();
        let fin = reqs.iter().find(|r| r.request_line().starts_with("POST /worker/jobs/1/finish"));
        let fin = String::from_utf8(fin.expect("the job was left running").body.clone()).unwrap();
        assert!(fin.contains(r#""outcome": "failed""#) && fin.contains(r#""summary": "worker error: "#), "{fin}");
        assert!(fin.contains(r#""group_gone": true"#), "{fin}");
        let logs = logs.lock().unwrap().clone();
        assert!(logs.iter().any(|l| l.starts_with("lane 1: #1 worker error: ")), "{logs:?}");
        let _ = std::fs::remove_dir_all(&data);
    }

    fn registered_with(extra: &'static str) -> Vec<String> {
        let srv = start(move |req, _| {
            let path = req.request_line().split(' ').nth(1).unwrap_or("").to_string();
            Some(match path.as_str() {
                "/worker/spec?pool=mac" => answer(200, r#"{"worker_protocol": 2}"#),
                "/api/whoami" => answer(200, r#"{"name": "build-02", "role": "worker"}"#),
                "/worker/register" => answer(
                    200,
                    &format!(r#"{{"name": "build-02", "pool": "mac", "lanes": 1, "heartbeat_seconds": 1, "claim_wait_seconds": 0{extra}}}"#),
                ),
                "/worker/claim" => b"HTTP/1.1 204 X\r\n\r\n".to_vec(),
                _ => answer(200, "{}"),
            })
        });
        let data = tmp("replaced");
        let (w, logs) = worker_at(&srv.url(), &data, false);
        assert!(run_until_registered(&w, &srv, 30.0).is_some());
        let _ = std::fs::remove_dir_all(&data);
        let out = logs.lock().unwrap().clone();
        out
    }

    #[test]
    fn rw15_rl12_the_register_answer_says_a_service_worker_was_replaced() {
        // RW15 · RL12 — 등록 답의 `fenced_sessions` 가 이 토큰의 다른 프로세스를 펜싱했다고(또는 서버가
        // 재시작해 모른다고) 말하면 한 줄을 남긴다 — 서비스 워커가 다시 뜨지 않는다는 경고다
        let two = registered_with(r#", "fenced_sessions": 2"#);
        let line = "replaced 2 other processes of worker build-02 — a service worker with this token has stopped and will not start again by itself";
        assert!(two.iter().any(|l| l == line), "{two:?}");
        let unknown = registered_with(r#", "fenced_sessions": null"#);
        let line = "the server restarted recently and cannot tell whether this replaced another process of worker build-02 — if a service worker with this token was running, it has stopped and will not start again by itself";
        assert!(unknown.iter().any(|l| l == line), "{unknown:?}");
    }

    #[test]
    fn rl32_a_lane_that_cannot_register_again_ends_the_worker_with_its_exit_code() {
        // RL32 · m5q — claim 이 「not registered」 인데 다시 등록하는 길에 버전 409 를 받으면 레인이 워커를
        // 그 코드(2)로 끝낸다 — 0 으로 끝나 서비스가 되살리지 않는 일이 없다
        let registers = Arc::new(AtomicI64::new(0));
        let r2 = registers.clone();
        let srv = start(move |req, _| {
            let path = req.request_line().split(' ').nth(1).unwrap_or("").to_string();
            Some(match path.as_str() {
                "/worker/spec?pool=mac" => answer(200, r#"{"worker_protocol": 2}"#),
                "/api/whoami" => answer(200, r#"{"name": "build-02", "role": "worker"}"#),
                "/worker/register" if r2.fetch_add(1, Ordering::SeqCst) == 0 => answer(
                    200,
                    r#"{"name": "build-02", "pool": "mac", "lanes": 1, "heartbeat_seconds": 60, "claim_wait_seconds": 0}"#,
                ),
                "/worker/register" => answer(409, r#"{"error": "worker version 0.0.1 does not match the server", "server_version": "9.9.9"}"#),
                "/worker/claim" => answer(409, r#"{"error": "worker session not registered"}"#),
                _ => answer(200, "{}"),
            })
        });
        let data = tmp("lane-exit");
        let (w, logs) = worker_at(&srv.url(), &data, false);
        let code = run_worker(&w);
        assert_eq!(code, Ok(2), "{:?}", logs.lock().unwrap());
        let _ = std::fs::remove_dir_all(&data);
    }

    /// 세션 폴더를 연 워커와 잡 1 의 폴더 · 끝났으나 보내지 못한 큐
    fn worker_with_queue(tag: &str, url: &str) -> (Arc<Worker>, Arc<JobSender>, std::path::PathBuf) {
        let data = tmp(tag);
        let (w, _) = worker_at(url, &data, false);
        let owner = session::owner_of(url, "", "build-02");
        let s = SessionDir::prepare(&data, w.session_id(), owner, 2.0, Notes::new(Arc::new(|_: &str| {}))).unwrap();
        let ob = Arc::new(JobOutbox::new(Some(s.job_dir(1))));
        ob.append(b"x\n");
        ob.state().finish = Some(Value::Object(Vec::new()));
        ob.save();
        *lock(&w.session) = Some(s);
        let proc: Arc<dyn Proc> = Arc::clone(&w) as Arc<dyn Proc>;
        let sender = JobSender::new(proc, 1, ob, w.client.clone(), None, false);
        {
            let mut st = lock(&w.st);
            st.running.insert(1, 1);
            st.senders.insert(1, sender.clone());
        }
        (w, sender, data)
    }

    #[test]
    fn rw14_rl14_a_halted_queue_stays_in_the_heartbeat_and_a_stopped_one_leaves_its_folder() {
        // RW14 · RL14 — 보내는 스레드가 멈췄는데(예: protocol_required) 큐가 남았다: 멈추는 중이 아니면
        // 잡은 heartbeat 목록에 남는다(서버가 그 잡을 사라졌다고 읽지 않게). 멈추는 중이면 목록에서는
        // 빼되 보내지 못한 폴더는 지우지 않는다 — 다음 프로세스가 이어 보낸다
        let srv = start(|_, _| Some(answer(200, "{}")));
        let (w, sender, data) = worker_with_queue("queue-ended", &srv.url());
        let folder = data.join("worker-sessions").join(w.session_id()).join("jobs/1");
        w.queue_ended(1, &sender);
        assert!(lock(&w.st).running.contains_key(&1), "a halted queue left the heartbeat");
        w.stopping.set();
        w.queue_ended(1, &sender);
        assert!(!lock(&w.st).running.contains_key(&1), "a stopped queue stayed in the heartbeat");
        assert!(folder.join("outbox.json").exists(), "the unsent report folder was dropped");
        // 다 보낸 큐는 폴더를 지운다
        sender.ob.state().done = true;
        w.queue_ended(1, &sender);
        assert!(!folder.exists());
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw1_m5tb_a_recheck_that_confirms_the_group_gone_sends_the_narrow_finish_for_the_dead_session() {
        // RW1 · m5tb step 9 — 「모름」 잡을 다시 봐서 그룹이 사라졌다고 확인하면 D 의 세션 id 로 좁은 확인
        // finish(lost · worker_replaced · group_gone)를 보낸다
        let srv = start(|_, _| Some(answer(200, "{}")));
        let data = tmp("recheck");
        let d = dead_session(&data, &srv.url(), wall_now() - 10.0, None);
        let (w, logs) = worker_at(&srv.url(), &data, false);
        let path = data.join("worker-sessions").join(&d);
        assert_eq!(w.recheck(&d, &path, 1), Verdict::Confirmed);
        let reqs = srv.requests();
        assert_eq!(reqs.len(), 1, "{:?}", reqs.iter().map(|r| r.request_line().to_string()).collect::<Vec<_>>());
        assert!(reqs[0].request_line().starts_with("POST /worker/jobs/1/finish"));
        let body = String::from_utf8(reqs[0].body.clone()).unwrap();
        assert!(body.contains(&format!(r#""worker_session_id": "{d}""#)), "{body}");
        assert!(body.contains(r#""summary_code": "worker_replaced""#) && body.contains(r#""group_gone": true"#), "{body}");
        assert!(logs.lock().unwrap().contains(&format!("dead session {} job #1: confirmed gone", &d[..8])));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw13_rl26_a_refused_heartbeat_does_not_move_ok_at_and_a_2xx_does() {
        // RW13 · RL26 — ok_at 은 2xx 를 받은 요청의 보낸 시각으로만 오른다. 거절된 heartbeat 가 올리면
        // 자기 멈춤 시계가 서버와 끊긴 시간을 덜 센다
        let srv = start(|_, n| Some(if n == 0 { answer(500, r#"{"error": "x"}"#) } else { answer(200, "{}") }));
        let (w, _sender, data) = worker_with_queue("hb-ok", &srv.url());
        assert!(w.heartbeat_call(Vec::new(), 1, 0).is_err());
        assert_eq!(w.ok_at(), None);
        assert!(w.heartbeat_call(Vec::new(), 2, 0).is_ok());
        assert!(w.ok_at().is_some());
        let _ = std::fs::remove_dir_all(&data);
    }
}
