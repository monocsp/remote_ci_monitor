//! 잡마다 보고를 보내는 스레드(M5u PR4 · RW3 · RW11 · RW14 · RW15, Python `_JobSender` 의 짝).
//!
//! 순서는 phase → 로그(`acked` 부터 256 KiB 이하, 마지막 줄 끝에서 자름 — `chunk`) → 산출물 →
//! finish 이다. 잡끼리는 서로 기다리지 않는다. 응답 표(`refused`)는 Python `_JobSender._refused`
//! 그대로다: 펜싱 · `log_gap` · `not_registered` · `protocol_required` · `job_closed` · 4xx 버림 ·
//! 5xx 와 연결 실패의 백오프(1초에서 두 배씩 30초, 도는 잡은 횟수로 포기하지 않음). 다른 것은 3xx
//! 하나다 — rcmw 는 따르지 않고 5xx 처럼 물러서며 1분에 한 번 그 줄을 쓴다(Q11 (a) + (a1)).
//!
//! 죽은 세션 D 의 큐(`dead`)는 D 의 세션 id 로 보내고, 응답 표가 다르며(W5 를 부르지 않고 D 로
//! 재등록하지 않는다), 2xx 가 새 세션의 `ok_at` 을 올리지 않는다.

use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Condvar, Mutex, MutexGuard};
use std::time::Duration;

use crate::chunk;
use crate::client::{ClientError, WorkerClient};
use crate::outbox::JobOutbox;
use crate::outbox::json::{self, Value};

pub const LOG_FLUSH_SECONDS: f64 = 1.0;
/// 잡이 끝난 뒤 로그 · 산출물이 5xx 로 막혀 있으면 이만큼 지나 finish 를 먼저 보낸다(결정 324)
pub const FINISH_HOLD_SECONDS: f64 = 300.0;
/// 끝난 뒤 다시 보내는 창(결정 264)
pub const RETRANSMIT_SECONDS: f64 = 24.0 * 3600.0;
pub const BACKOFF_START_SECONDS: f64 = 1.0;
pub const BACKOFF_MAX_SECONDS: f64 = 30.0;
/// 멈추는 중이면 이만큼 더 해 보고 나머지는 디스크에 남긴다
pub const STOP_REPORT_SECONDS: f64 = 7.0;
/// 3xx 줄을 다시 쓰는 간격(§4.7 — 1분에 한 번)
pub const REDIRECT_LINE_SECONDS: f64 = 60.0;

/// 로그 조각의 보통 상한. `test-knobs` 빌드만 env 로 줄인다(결정 373 — e2e RL18 의 200바이트,
/// Python 시험의 `WRAPPER` 가 `remote_worker.LOG_BATCH_BYTES` 를 바꾸는 자리의 짝). 릴리스 빌드에는
/// 그 env 의 이름이 없다(RW26 d)
pub fn batch_bytes() -> u64 {
    #[cfg(feature = "test-knobs")]
    {
        static KNOB: std::sync::OnceLock<u64> = std::sync::OnceLock::new();
        let knob = *KNOB.get_or_init(|| {
            std::env::var("RCM_TEST_LOG_BATCH_BYTES").ok().and_then(|v| v.parse().ok()).filter(|n| *n > 0).unwrap_or(0)
        });
        if knob > 0 {
            return knob;
        }
    }
    chunk::LOG_BATCH_BYTES
}

/// Python `threading.Event`
#[derive(Default)]
pub struct Event {
    flag: Mutex<bool>,
    cv: Condvar,
}

impl Event {
    pub fn new() -> Event {
        Event::default()
    }
    pub fn set(&self) {
        *lock(&self.flag) = true;
        self.cv.notify_all();
    }
    pub fn clear(&self) {
        *lock(&self.flag) = false;
    }
    pub fn is_set(&self) -> bool {
        *lock(&self.flag)
    }
    /// 켜질 때까지 많아야 `seconds`. 켜졌으면 참
    pub fn wait(&self, seconds: f64) -> bool {
        let mut g = lock(&self.flag);
        if *g {
            return true;
        }
        let deadline = std::time::Instant::now() + Duration::from_secs_f64(seconds.max(0.0));
        while !*g {
            let now = std::time::Instant::now();
            if now >= deadline {
                return false;
            }
            g = self.cv.wait_timeout(g, deadline - now).unwrap_or_else(|e| e.into_inner()).0;
        }
        true
    }
}

pub fn lock<T>(m: &Mutex<T>) -> MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|e| e.into_inner())
}

/// 보내는 스레드가 워커에게 묻고 알리는 것(Python 의 `self.proc`)
/// 짝지은 워커의 판정이 보고 하나의 거절에 내린 결정(M13)
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum PairAct {
    /// 오늘의 응답 표로 간다(짝짓지 않은 워커는 늘 이것이다)
    Today,
    /// 검증된 401(J6) — 보고는 디스크에 남기고 이 보내는 스레드는 멈춘다
    Halt,
    /// 검증되지 않은 401 · 펜싱(J6′ · J12′) — 같은 항목을 물러서며 다시
    Retry,
}

pub trait Proc: Send + Sync {
    fn log(&self, line: &str);
    /// 벽시계(epoch 초)
    fn epoch(&self) -> f64;
    /// 단조 시계(초)
    fn mono(&self) -> f64;
    fn mark_ok(&self, wall: f64, mono: f64);
    fn stopping(&self) -> bool;
    /// 이 프로세스가 펜싱됐다(W5)
    fn fenced(&self) -> bool;
    fn on_fenced(&self, what: &str);
    /// 보고의 409 `job_closed`(W4)
    fn closed_by_409(&self, job_id: u64, e: &ClientError);
    /// 409 `not_registered` — 같은 세션 id 로 재등록
    fn reregister(&self, what: &str);
    /// 서버가 죽은 세션을 모른다 — 그 큐를 모두 지운다
    fn drop_dead_queue(&self, dead_session: &str, message: &str);
    /// 3xx 줄 — 1분에 한 번만(프로세스 하나에 한 시계)
    fn redirect_said(&self, status: u16);
    /// 짝지은 워커의 판정(M13). 짝짓지 않은 워커는 오늘의 표다
    fn pair_running(&self, _e: &ClientError, _what: &str) -> PairAct {
        PairAct::Today
    }
}

/// 죽은 세션 D 의 큐
#[derive(Clone, Debug)]
pub struct Dead {
    pub session_id: String,
    /// 그 잡의 고아 판정이 「확인됨」(CONFIRMED)
    pub confirmed: bool,
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Step {
    Phase,
    Query,
    Log,
    Artifacts,
    Finish,
}

impl Step {
    pub fn name(self) -> &'static str {
        match self {
            Step::Phase => "phase",
            Step::Query => "query",
            Step::Log => "log",
            Step::Artifacts => "artifacts",
            Step::Finish => "finish",
        }
    }
}

#[derive(Default)]
struct Flags {
    query_first: bool,
    delay: f64,
    last_5xx: bool,
    answered: bool,
    answered_local: bool,
    spool_unreadable: bool,
    read_failed_said: bool,
    unreadable_first_said: bool,
    local_error: bool,
    finish_tried: bool,
    local_first_said: bool,
    phase_first_said: bool,
    left_behind_said: bool,
    failures: u64,
    narrow_sent: bool,
    gave_up: bool,
    stop_deadline: Option<f64>,
    last_log: f64,
    abandon_said: bool,
}

type OnEnd = Box<dyn FnOnce() + Send>;

pub struct JobSender {
    pub job_id: u64,
    pub ob: Arc<JobOutbox>,
    pub client: Arc<WorkerClient>,
    pub dead: Option<Dead>,
    proc: Arc<dyn Proc>,
    pub wake: Event,
    pub halt: Event,
    /// D 의 큐가 받은 펜싱(이 프로세스의 큐는 `proc.fenced()`)
    dead_fenced: AtomicBool,
    flags: Mutex<Flags>,
    ended: Mutex<(bool, Option<OnEnd>)>,
    alive: AtomicBool,
    done_cv: (Mutex<bool>, Condvar),
    /// 시험 빌드에서만: 있으면 `drop_reports` · `late_answer` 는 부른 이름만 여기 적고 아무것도
    /// 하지 않는다. 벡터 `refused` 의 Python 쪽이 그 둘을 바꿔 끼우고 부른 차례를 적는 것과 같다
    #[cfg(test)]
    pub calls: Mutex<Option<Arc<Mutex<Vec<String>>>>>,
}

impl JobSender {
    pub fn new(proc: Arc<dyn Proc>, job_id: u64, ob: Arc<JobOutbox>, client: Arc<WorkerClient>, dead: Option<Dead>, resumed: bool) -> Arc<JobSender> {
        let last_log = proc.mono();
        Arc::new(JobSender {
            job_id,
            ob,
            client,
            dead,
            proc,
            wake: Event::new(),
            halt: Event::new(),
            dead_fenced: AtomicBool::new(false),
            flags: Mutex::new(Flags { query_first: resumed, last_log, ..Flags::default() }),
            ended: Mutex::new((false, None)),
            alive: AtomicBool::new(false),
            done_cv: (Mutex::new(false), Condvar::new()),
            #[cfg(test)]
            calls: Mutex::new(None),
        })
    }

    /// 스레드를 띄운다
    pub fn start(self: &Arc<Self>) -> Arc<Self> {
        self.alive.store(true, Ordering::SeqCst);
        let me = Arc::clone(self);
        let spawned = std::thread::Builder::new().name(format!("rcm-report-{}", self.job_id)).spawn(move || {
            // Python `run` 의 바깥 except 짝 — 보내는 스레드가 죽으면 레인이 그 큐를 기다리며 묶인다.
            // panic 은 스레드를 끝내고(`end`) 큐는 디스크에 두어 다음 워커 프로세스가 보낸다
            let ran = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| Arc::clone(&me).run()));
            if ran.is_err() { // mutcheck: rs-sender-panic-holds-the-lane
                me.proc.log(&format!("#{} report: panic — keeping the report on disk for the next worker process", me.job_id));
                me.lock_flags().gave_up = true;
                me.end();
            }
        });
        if spawned.is_err() {
            // 스레드를 띄우지 못했다 — 디스크의 큐는 다음 프로세스가 보낸다
            self.proc.log(&format!("#{} report: cannot start a thread — keeping the report on disk for the next worker process", self.job_id));
            self.lock_flags().gave_up = true;
            self.end();
        }
        Arc::clone(self)
    }

    pub fn alive(&self) -> bool {
        self.alive.load(Ordering::SeqCst)
    }

    /// 끝날 때까지 많아야 `seconds`. 끝났으면 참
    pub fn join(&self, seconds: f64) -> bool {
        let (m, cv) = &self.done_cv;
        let mut g = lock(m);
        let deadline = std::time::Instant::now() + Duration::from_secs_f64(seconds.max(0.0));
        while !*g {
            let now = std::time::Instant::now();
            if now >= deadline {
                return false;
            }
            g = cv.wait_timeout(g, deadline - now).unwrap_or_else(|e| e.into_inner()).0;
        }
        true
    }

    /// 보내는 스레드가 끝나면 `f` 를 한 번 부른다. 이미 끝났으면 지금 부른다
    pub fn when_ended(&self, f: OnEnd) {
        {
            let mut g = lock(&self.ended);
            if !g.0 {
                g.1 = Some(f);
                return;
            }
        }
        f();
    }

    pub fn gave_up(&self) -> bool {
        self.lock_flags().gave_up
    }

    pub fn answered(&self) -> (bool, bool) {
        let f = self.lock_flags();
        (f.answered, f.answered_local)
    }

    pub fn query_first(&self) -> bool {
        self.lock_flags().query_first
    }

    fn lock_flags(&self) -> MutexGuard<'_, Flags> {
        lock(&self.flags)
    }

    fn fenced(&self) -> bool {
        if self.dead.is_some() { self.dead_fenced.load(Ordering::SeqCst) } else { self.proc.fenced() }
    }

    fn label(&self, step: &str) -> String {
        match &self.dead {
            None => format!("#{} {step}", self.job_id),
            Some(d) => format!("dead session {} #{} {step}", &d.session_id[..8.min(d.session_id.len())], self.job_id),
        }
    }

    // ── 고르기 ──

    fn log_due(&self) -> bool {
        let (stopped, finished) = {
            let s = self.ob.state();
            (s.log_stopped, s.finish.is_some())
        };
        if stopped {
            return false;
        }
        if self.lock_flags().query_first {
            return true;
        }
        let pending = self.ob.pending();
        if pending == 0 {
            return false;
        }
        if finished || self.dead.is_some() {
            return true;
        }
        let since = self.proc.mono() - self.lock_flags().last_log;
        let due = pending >= batch_bytes() || since >= LOG_FLUSH_SECONDS;
        due && self.chunk().is_some_and(|c| !c.is_empty())
    }

    fn art_due(&self) -> bool {
        let s = self.ob.state();
        s.finish.is_some() && s.bundle.as_ref().and_then(|b| b.get("state")).and_then(Value::as_str) == Some("pending")
    }

    fn window_over(&self) -> bool {
        let ended = self.ob.state().ended_at;
        ended.is_some_and(|e| self.proc.epoch() - e >= RETRANSMIT_SECONDS)
    }

    fn finish_first(&self) -> bool {
        let (has_finish, ended, log_stopped, phase) = {
            let s = self.ob.state();
            (s.finish.is_some(), s.ended_at, s.log_stopped, s.phase.is_some())
        };
        let Some(ended) = ended else { return false };
        if !has_finish {
            return false;
        }
        let log_left = self.ob.pending() > 0 || self.lock_flags().query_first; // mutcheck: rs-stuck-query-holds-finish
        let blocked = (!log_stopped && log_left) || self.art_due();
        let phase = phase && !self.fenced(); // mutcheck: rs-phase-holds-finish
        if !(blocked || phase) {
            return false;
        }
        let age = self.proc.epoch() - ended;
        let mut f = self.lock_flags();
        if age >= RETRANSMIT_SECONDS {
            if !f.abandon_said {
                f.abandon_said = true;
                drop(f);
                let what = if blocked { "log and artifacts" } else { "phase" };
                let them = if blocked { "them" } else { "it" };
                self.proc.log(&format!("#{} report: {what} not delivered in 24h — sending the finish without {them}", self.job_id));
            }
            return true;
        }
        if !blocked {
            if !(f.last_5xx || f.local_error) || age < FINISH_HOLD_SECONDS {
                return false;
            }
            if !f.phase_first_said {
                f.phase_first_said = true;
                drop(f);
                self.proc.log(&format!(
                    "#{} report: phase still not delivered {}s after the job ended — sending the finish first, the phase is dropped",
                    self.job_id, FINISH_HOLD_SECONDS as u64
                ));
            }
            return true;
        }
        if f.spool_unreadable && age >= FINISH_HOLD_SECONDS { // mutcheck: rs-unreadable-spool-holds-finish
            if !f.unreadable_first_said {
                f.unreadable_first_said = true;
                drop(f);
                self.proc.log(&format!(
                    "#{} report: spooled log still unreadable {}s after the job ended — sending the finish first, the log stays incomplete",
                    self.job_id, FINISH_HOLD_SECONDS as u64
                ));
            }
            return true;
        }
        if f.local_error && age >= FINISH_HOLD_SECONDS {
            if !f.local_first_said {
                f.local_first_said = true;
                drop(f);
                self.proc.log(&format!(
                    "#{} report: still failing with an unexpected error {}s after the job ended — sending the finish first",
                    self.job_id, FINISH_HOLD_SECONDS as u64
                ));
            }
            return true;
        }
        age >= FINISH_HOLD_SECONDS && f.last_5xx // mutcheck: rs-finish-waits-forever
    }

    fn say_left_behind(&self) {
        if self.lock_flags().left_behind_said || self.window_over() {
            return;
        }
        let (phase, log_stopped) = {
            let s = self.ob.state();
            (s.phase.is_some(), s.log_stopped)
        };
        let mut parts: Vec<String> = Vec::new();
        if phase && !self.fenced() {
            parts.push("the phase".into());
        }
        let pending = self.ob.pending();
        if !log_stopped && pending > 0 { // mutcheck: rs-left-log-unsaid
            parts.push(format!("the last {pending} bytes of the log (log_complete is false)"));
        }
        if self.art_due() {
            parts.push("the bundle (upload_failed)".into());
        }
        if parts.is_empty() || parts == ["the phase"] {
            return;
        }
        self.lock_flags().left_behind_said = true;
        self.proc.log(&format!(
            "{}: the finish goes first {}s after the job ended; not sent: {}",
            self.label("report"),
            FINISH_HOLD_SECONDS as u64,
            parts.join(", ")
        ));
    }

    pub fn next_step(&self) -> Option<Step> {
        let (done, has_finish, phase) = {
            let s = self.ob.state();
            (s.done, s.finish.is_some(), s.phase.is_some())
        };
        if done {
            return None;
        }
        if has_finish && self.finish_first() {
            self.say_left_behind(); // mutcheck: rs-left-behind-unsaid
            return Some(Step::Finish);
        }
        if phase && !self.fenced() {
            return Some(Step::Phase);
        }
        if self.log_due() {
            return Some(if self.lock_flags().query_first { Step::Query } else { Step::Log });
        }
        if !has_finish {
            return None;
        }
        if self.art_due() {
            return Some(Step::Artifacts);
        }
        Some(Step::Finish)
    }

    fn chunk(&self) -> Option<Vec<u8>> {
        chunk::piece(self.ob.as_ref(), self.dead.is_some(), batch_bytes(), chunk::LOG_PIECE_MAX_BYTES)
    }

    // ── 보내기 ──

    fn stopping_past_deadline(&self) -> bool {
        if self.dead.is_some() || !self.proc.stopping() {
            return false;
        }
        let now = self.proc.mono();
        let mut f = self.lock_flags();
        let deadline = *f.stop_deadline.get_or_insert(now + STOP_REPORT_SECONDS);
        now >= deadline
    }

    fn run(self: Arc<Self>) {
        while !self.ob.state().done && !self.halt.is_set() {
            if self.stopping_past_deadline() {
                self.lock_flags().gave_up = true;
                break;
            }
            let Some(step) = self.next_step() else {
                if self.dead.is_some() && self.ob.state().finish.is_none() {
                    break; // D 의 끝나지 않은 잡 — 로그를 다 보냈다
                }
                self.wake.wait(LOG_FLUSH_SECONDS);
                self.wake.clear();
                continue;
            };
            if self.attempt(step) {
                self.lock_flags().delay = 0.0;
                continue;
            }
            if step == Step::Finish && self.window_over() { // mutcheck: rs-finish-kept-past-24h
                self.proc.log(&format!("#{} report: finish not delivered in 24h — dropping the report", self.job_id));
                self.ob.state().done = true;
                self.ob.save();
                break;
            }
            let delay = {
                let mut f = self.lock_flags();
                f.delay = BACKOFF_MAX_SECONDS.min(BACKOFF_START_SECONDS.max(f.delay * 2.0));
                f.delay
            };
            self.halt.wait(delay);
        }
        self.end();
    }

    fn end(&self) {
        self.ob.close();
        let f = {
            let mut g = lock(&self.ended);
            g.0 = true;
            g.1.take()
        };
        self.alive.store(false, Ordering::SeqCst);
        {
            let (m, cv) = &self.done_cv;
            *lock(m) = true;
            cv.notify_all();
        }
        if let Some(f) = f {
            f();
        }
    }

    /// 한 번 보낸다. 진행했으면(받았거나 그 항목을 정리했으면) 참, 다시 해 볼 일이면 거짓
    pub fn attempt(&self, step: Step) -> bool {
        let sent = (self.proc.epoch(), self.proc.mono());
        let outcome: Result<(), ClientError> = match step {
            Step::Phase => {
                let phase = self.ob.state().phase.clone();
                match phase {
                    None => Ok(()),
                    Some(p) => self.client.phase(self.job_id, &p).map(|_| {
                        let mut s = self.ob.state();
                        if s.phase.as_deref() == Some(p.as_str()) {
                            s.phase = None;
                        }
                    }),
                }
            }
            Step::Query | Step::Log => {
                let piece = if step == Step::Query { Some(Vec::new()) } else { self.chunk() };
                let Some(piece) = piece else {
                    return self.spool_unreadable(); // mutcheck: rs-unreadable-spool-sent-empty
                };
                self.lock_flags().spool_unreadable = false;
                let offset = self.ob.state().acked;
                self.client.log(self.job_id, &piece, offset).map(|out| {
                    let got = out.as_ref().and_then(|o| o.get("offset")).and_then(|v| match v {
                        Value::Int(n) => Some(*n),
                        _ => None,
                    });
                    {
                        let mut s = self.ob.state();
                        match got {
                            // 2xx 의 `offset` 으로만 오른다
                            Some(n) => s.acked = (n.max(0) as u64).min(s.written), // mutcheck: rs-log-acked-own-count
                            None => s.acked += piece.len() as u64,
                        }
                    }
                    let mut f = self.lock_flags();
                    f.query_first = false;
                    f.last_log = self.proc.mono();
                })
            }
            Step::Artifacts => {
                // 큐의 묶음 스풀을 열어 흘려 올린다(Python `upload_bundle` — 크기를 재고 연 파일을 넘긴다).
                // 못 여는 것은 지워졌거나 파일이 아닌 것이다. 다시 해도 같으니 산출물 실패 갈래로 간다 —
                // 처분은 `failed`(`upload_failed`, `send_finish`), finish 는 이어서 간다(P6-1 G4)
                let path = {
                    let s = self.ob.state();
                    s.bundle.as_ref().and_then(|b| b.get("path")).and_then(Value::as_str).map(std::path::PathBuf::from).unwrap_or_default()
                };
                let opened = std::fs::File::open(&path).and_then(|f| {
                    let meta = f.metadata()?;
                    if meta.is_dir() {
                        // Python `open()` 의 IsADirectoryError 짝 — 유닉스에서는 폴더도 열린다
                        return Err(std::io::Error::from_raw_os_error(libc::EISDIR));
                    }
                    Ok((f, meta.len()))
                });
                let (mut file, size) = match opened {
                    Ok(x) => x,
                    Err(e) => {
                        let why = crate::outbox::strerror(&e).unwrap_or_else(|| crate::runner::error_class(e.raw_os_error()).to_string());
                        self.proc.log(&format!("{}: cannot read the bundle ({why}) — the finish reports upload_failed", self.label("artifacts")));
                        set_state(&mut self.ob.state().bundle, "failed"); // mutcheck: rs-missing-bundle-kills-the-sender
                        self.ob.save();
                        return true;
                    }
                };
                // 「올렸다」 는 영수증을 받은 뒤에만 적는다 — 끊기거나 답을 잃으면 `pending` 그대로 다시
                // 올린다(서버는 같은 해시를 멱등으로 받는다, RL22 b)
                self.client.upload_bundle(self.job_id, &mut file, size).map(|receipt| {
                    let sha = receipt.get("bundle_sha256").cloned().unwrap_or(Value::Null);
                    let mut s = self.ob.state();
                    set_state(&mut s.bundle, "uploaded");
                    if let Some(Value::Object(items)) = s.bundle.as_mut() {
                        match items.iter_mut().find(|(k, _)| k == "sha256") {
                            Some(slot) => slot.1 = sha,
                            None => items.push(("sha256".into(), sha)),
                        }
                    }
                })
            }
            Step::Finish => {
                let fenced = self.fenced(); // mutcheck: rs-fenced-finish-keeps-its-outcome
                let sent = self.send_finish(fenced).map(|_| { // mutcheck: rs-finish-in-flight-not-owed
                    self.ob.state().done = true;
                });
                // 답(성공이든 오류든)을 받은 뒤에 「가 봤다」 를 세운다. 첫 요청이 떠 있는 동안은
                // 아직 빚이다 — 등록 대기의 상한이 그 틈에 큐를 끊으면 끝난 잡의 결과를 잃는다
                // (batch-7 #2, rcm-ci 4482)
                self.lock_flags().finish_tried = true;
                sent
            }
        };
        match outcome {
            Err(e) => {
                let done = self.refused(step, &e);
                if done {
                    let mut f = self.lock_flags();
                    f.local_error = false;
                    f.spool_unreadable = false;
                    f.last_5xx = false;
                }
                self.ob.save();
                done
            }
            Ok(()) => {
                self.ob.save();
                if self.dead.is_none() {
                    self.proc.mark_ok(sent.0, sent.1);
                }
                let mut f = self.lock_flags();
                f.local_error = false;
                f.last_5xx = false;
                f.answered = false;
                f.answered_local = false;
                f.failures = 0;
                true
            }
        }
    }

    fn spool_unreadable(&self) -> bool {
        let mut f = self.lock_flags();
        if !f.read_failed_said {
            f.read_failed_said = true;
            drop(f);
            self.proc.log(&format!("#{} report: cannot read the spooled log — retrying", self.job_id));
            f = self.lock_flags();
        }
        f.spool_unreadable = true;
        f.answered = true;
        f.answered_local = true;
        false
    }

    /// 끝난 잡의 finish 가 아직 한 번도 답을 받지 않았고(떠 있는 첫 요청도 여기 든다), 앞을 막은 것이
    /// 서버 오류나 로컬 오류다
    pub fn owes_finish(&self) -> bool {
        let (has_finish, ended, done) = {
            let s = self.ob.state();
            (s.finish.is_some(), s.ended_at, s.done)
        };
        let Some(ended) = ended else { return false };
        if !has_finish || done || self.fenced() {
            return false;
        }
        if self.proc.epoch() < ended { // mutcheck: rs-future-end-owes-finish
            return false;
        }
        let f = self.lock_flags();
        !f.finish_tried && f.answered
    }

    fn send_finish(&self, fenced: bool) -> Result<(), ClientError> {
        let (rec, bundle) = {
            let s = self.ob.state();
            (s.finish.clone().unwrap_or(Value::Object(Vec::new())), s.bundle.clone())
        };
        let gone = rec.get("group_gone").cloned().filter(|v| *v != Value::Null);
        if fenced {
            // 펜싱된 세션은 결과를 보낼 수 없다 — 좁은 확인만(결정 261)
            if let Some(d) = &self.dead {
                if !d.confirmed {
                    return Ok(()); // 「모름」은 보내지 않는다 — 재확인에 맡긴다
                }
            }
            let mut extra = vec![("summary_code", Value::Str("worker_replaced".into())), ("summary_args", Value::Object(Vec::new()))];
            if let Some(g) = gone {
                extra.push(("group_gone", g));
            }
            self.client.finish(self.job_id, "lost", Value::Null, Value::Null, extra)?;
            self.lock_flags().narrow_sent = true;
            return Ok(());
        }
        let mut extra: Vec<(&str, Value)> = Vec::new();
        for key in ["group_gone", "finished_at", "summary_code", "summary_args", "log_bytes"] {
            if let Some(v) = rec.get(key) {
                if *v != Value::Null {
                    extra.push((key, v.clone()));
                }
            }
        }
        let mut disposition = rec.get("artifacts").cloned().filter(|v| *v != Value::Null);
        if let (Some(b), Some(Value::Object(d))) = (&bundle, &disposition) {
            if b.get("state").and_then(Value::as_str) == Some("uploaded") {
                // Python `{**disposition, "bundle_sha256": sha}` — 있는 키는 제자리에서 값만 바뀐다
                let mut d = d.clone();
                let sha = b.get("sha256").cloned().unwrap_or(Value::Null);
                match d.iter_mut().find(|(k, _)| k == "bundle_sha256") { // mutcheck: rs-uploaded-sha-moved-to-the-end
                    Some(slot) => slot.1 = sha,
                    None => d.push(("bundle_sha256".into(), sha)),
                }
                disposition = Some(Value::Object(d));
            } else {
                let get = |k: &str| d.iter().find(|(n, _)| n == k).map(|(_, v)| v.clone()).unwrap_or(Value::Null);
                disposition = Some(json::object(vec![
                    ("state", Value::Str("failed".into())),
                    ("bundle_sha256", Value::Null),
                    ("file_count", get("file_count")),
                    ("total_bytes", get("total_bytes")),
                    ("skipped_count", get("skipped_count")),
                    ("reason_code", Value::Str("upload_failed".into())),
                    ("reason_args", Value::Null),
                ]));
            }
        }
        if let Some(d) = disposition {
            extra.push(("artifacts", d));
        }
        let outcome = rec.get("outcome").and_then(Value::as_str).unwrap_or("failed").to_string();
        let rc = rec.get("exit_code").cloned().unwrap_or(Value::Null);
        let summary = rec.get("summary").cloned().unwrap_or(Value::Null);
        self.client.finish(self.job_id, &outcome, rc, summary, extra)?;
        Ok(())
    }

    /// 시험 빌드에서 벡터 시험이 부른 이름을 적게 했으면 적고 참
    #[cfg(test)]
    fn called(&self, name: &str) -> bool {
        let calls = lock(&self.calls).clone();
        calls.map(|c| lock(&c).push(name.to_string())).is_some()
    }
    #[cfg(not(test))]
    fn called(&self, _name: &str) -> bool {
        false
    }

    fn drop_reports(&self) {
        if self.called("drop_reports") {
            return;
        }
        let mut s = self.ob.state();
        s.phase = None;
        s.log_stopped = true;
        if s.bundle.as_ref().and_then(|b| b.get("state")).and_then(Value::as_str) == Some("pending") {
            set_state(&mut s.bundle, "skipped");
        }
    }

    fn drop_item(&self, step: Step, failed: bool) {
        let mut s = self.ob.state();
        match step {
            Step::Phase => s.phase = None,
            Step::Query | Step::Log => s.log_stopped = true,
            Step::Artifacts => set_state(&mut s.bundle, if failed { "failed" } else { "skipped" }),
            Step::Finish => s.done = true,
        }
    }

    fn late_answer(&self, body: &Value) {
        if self.called("late_answer") {
            return;
        }
        let jid = self.job_id;
        match body.get("late_result_recorded") {
            Some(Value::Bool(true)) => self.proc.log(&format!("#{jid} late result recorded")),
            Some(Value::Bool(false)) if body.get("state").and_then(Value::as_str) == Some("lost") => {
                self.proc.log(&format!("#{jid} late result not recorded — the server keeps the result it already has"))
            }
            _ => {}
        }
        if matches!(body.get("hold_released"), Some(Value::Bool(true))) {
            self.proc.log(&format!("#{jid} hold released"));
        }
    }

    /// 응답 표(Python `_refused`). 참이면 진행, 거짓이면 백오프
    pub fn refused(&self, step: Step, e: &ClientError) -> bool {
        let jid = self.job_id;
        let code = e.code();
        let what = match &self.dead {
            None => format!("#{jid} {}", step.name()),
            Some(d) => format!("dead session {} #{jid}", &d.session_id[..8.min(d.session_id.len())]),
        };
        if e.is_gate_closed() {
            // 끝내는 중의 관문 — 연결 실패가 아니라 이 프로세스가 더는 토큰을 보내지 않는다. 죽은 세션의
            // 큐는 디스크에 둔 채 멈추고, 도는 잡의 큐는 조용히 물러선다
            if self.dead.is_some() { // mutcheck: rs-dead-queue-pair-closed-retries
                self.halt.set();
                return true;
            }
            return false;
        }
        match self.proc.pair_running(e, &what) { // mutcheck: rs-dead-queue-skips-pair-verdict
            PairAct::Halt => {
                // J6 — 보고는 디스크에 남긴다. 같은 이름으로 다시 짝지은 워커가 보낸다
                self.halt.set(); // mutcheck: rs-dead-queue-dropped-on-proved-401
                return true;
            }
            PairAct::Retry => {
                if self.dead.is_some() {
                    let mut f = self.lock_flags();
                    f.answered = true;
                    f.answered_local = false;
                }
                return false;
            }
            PairAct::Today => {}
        }
        if e.status == 409 && code == Some("session_fenced") {
            match &self.dead {
                None => self.proc.on_fenced(&what),
                Some(_) => self.dead_fenced.store(true, Ordering::SeqCst),
            }
            self.drop_reports();
            let narrow = self.lock_flags().narrow_sent;
            if step == Step::Finish && narrow {
                self.ob.state().done = true;
            } else if let Some(d) = &self.dead {
                if self.ob.state().finish.is_none() || !d.confirmed {
                    self.ob.state().done = true;
                }
            }
            return true;
        }
        if e.status == 409 && code == Some("log_gap") && matches!(step, Step::Query | Step::Log) {
            if let Some(Value::Int(expected)) = e.body.get("expected_offset") {
                let mut s = self.ob.state();
                s.acked = ((*expected).max(0) as u64).min(s.written); // mutcheck: rs-log-gap-not-followed
            }
            return true;
        }
        if e.status == 409 && code == Some("not_registered") {
            if let Some(d) = &self.dead {
                self.proc.drop_dead_queue(&d.session_id, &e.message);
                return true;
            }
            self.proc.reregister(&what);
            return false;
        }
        if e.status == 409 && code == Some("protocol_required") {
            self.proc.log(&format!("{what}: {} — keeping the report", e.message));
            self.halt.set();
            return true;
        }
        if e.status == 409 {
            self.proc.log(&format!("{what}: server says {}", e.message));
            if step == Step::Finish && code == Some("job_closed") {
                self.late_answer(&e.body); // mutcheck: rs-late-answer-keys-ignored
            }
            if code == Some("job_closed") && self.dead.is_none() {
                self.proc.closed_by_409(jid, e);
            }
            self.drop_item(step, false);
            if step == Step::Finish {
                self.ob.state().done = true;
            }
            return true;
        }
        if self.dead.is_some() && matches!(e.status, 401 | 403) { // mutcheck: rs-dead-403-drops-the-queue
            self.proc.log(&format!("{what}: {} — keeping the queue on disk", e.message));
            self.halt.set();
            return true;
        }
        if e.is_redirect() {
            // 따르지 않는다(Q11 (a)) — 5xx 처럼 물러서고 줄은 1분에 한 번
            self.proc.redirect_said(e.status);
        } else if e.status != 0 && e.status < 500 {
            self.proc.log(&format!("{what}: {} — dropped", e.message));
            self.drop_item(step, true);
            return true;
        }
        let mut f = self.lock_flags();
        f.local_error = false;
        f.last_5xx = e.status != 0;
        f.answered = e.status != 0; // mutcheck: rs-local-answer-kept-on-connection-failure
        f.answered_local = false;
        f.failures += 1;
        let n = f.failures;
        drop(f);
        if !e.is_redirect() && (n == 1 || n == 10 || n % 60 == 0) {
            self.proc.log(&format!("{what}: {} — retrying ({n})", e.message));
        }
        false
    }
}

fn set_state(bundle: &mut Option<Value>, state: &str) {
    if let Some(Value::Object(items)) = bundle.as_mut() {
        if let Some(slot) = items.iter_mut().find(|(k, _)| k == "state") {
            slot.1 = Value::Str(state.into());
        } else {
            items.push(("state".into(), Value::Str(state.into())));
        }
    }
}

#[cfg(test)]
pub(crate) mod tests {
    use super::*;
    use crate::http::testserver::{json as answer, start};
    use std::sync::atomic::AtomicU64;

    /// 시험용 워커 — 시계를 손으로 민다
    #[derive(Default)]
    pub struct FakeProc {
        pub logs: Mutex<Vec<String>>,
        pub wall: Mutex<f64>,
        pub mono: Mutex<f64>,
        pub ok: Mutex<Vec<(f64, f64)>>,
        pub stopping: AtomicBool,
        pub fenced: AtomicBool,
        pub fence_calls: AtomicU64,
        pub reregisters: AtomicU64,
        pub dropped: Mutex<Vec<String>>,
        pub closed: Mutex<Vec<(u64, Option<String>)>>,
        pub redirects: Mutex<Vec<u16>>,
        /// 워커 쪽을 부른 차례(벡터 `refused` 의 `calls`)
        pub calls: Arc<Mutex<Vec<String>>>,
        /// 이 글로 시작하는 줄을 쓰려 하면 한 번 panic 한다(보내는 스레드의 panic 주입)
        pub panic_on: Mutex<Option<String>>,
    }

    impl Proc for FakeProc {
        fn log(&self, line: &str) {
            let hit = {
                let mut p = lock(&self.panic_on);
                let hit = p.as_deref().is_some_and(|prefix| line.starts_with(prefix));
                if hit {
                    *p = None;
                }
                hit
            };
            if hit {
                panic!("injected panic at the log line {line:?}");
            }
            lock(&self.logs).push(line.to_string());
        }
        fn epoch(&self) -> f64 {
            *lock(&self.wall)
        }
        fn mono(&self) -> f64 {
            *lock(&self.mono)
        }
        fn mark_ok(&self, wall: f64, mono: f64) {
            lock(&self.ok).push((wall, mono));
        }
        fn stopping(&self) -> bool {
            self.stopping.load(Ordering::SeqCst)
        }
        fn fenced(&self) -> bool {
            self.fenced.load(Ordering::SeqCst)
        }
        fn on_fenced(&self, _what: &str) {
            lock(&self.calls).push("on_fenced".into());
            self.fence_calls.fetch_add(1, Ordering::SeqCst);
            self.fenced.store(true, Ordering::SeqCst);
        }
        fn closed_by_409(&self, job_id: u64, e: &ClientError) {
            lock(&self.calls).push("closed_by_409".into());
            lock(&self.closed).push((job_id, e.body.get("state").and_then(Value::as_str).map(str::to_string)));
        }
        fn reregister(&self, _what: &str) {
            lock(&self.calls).push("reregister".into());
            self.reregisters.fetch_add(1, Ordering::SeqCst);
        }
        fn drop_dead_queue(&self, dead: &str, _message: &str) {
            lock(&self.calls).push("drop_dead_queue".into());
            lock(&self.dropped).push(dead.to_string());
        }
        fn redirect_said(&self, status: u16) {
            lock(&self.redirects).push(status);
        }
    }

    pub fn fake() -> Arc<FakeProc> {
        let p = FakeProc::default();
        *lock(&p.wall) = 1_000_000.0;
        *lock(&p.mono) = 100.0;
        Arc::new(p)
    }

    fn finish_record(outcome: &str, rc: Value) -> Value {
        json::object(vec![
            ("outcome", Value::Str(outcome.into())),
            ("exit_code", rc),
            ("summary", Value::Null),
            ("summary_code", Value::Null),
            ("summary_args", Value::Null),
            ("group_gone", Value::Null),
            ("artifacts", Value::Null),
            ("log_bytes", Value::Int(6)),
            ("finished_at", Value::Str("2026-11-29T00:00:00Z".into())),
        ])
    }

    fn sender(url: &str, proc: Arc<FakeProc>, dead: Option<Dead>) -> Arc<JobSender> {
        let client = Arc::new(WorkerClient::new(url, "tok").unwrap());
        let ob = Arc::new(JobOutbox::new(None));
        JobSender::new(proc, 7, ob, client, dead, false)
    }

    fn ended(s: &JobSender, outcome: &str) {
        let mut st = s.ob.state();
        st.finish = Some(finish_record(outcome, Value::Int(0)));
        st.ended_at = Some(1_000_000.0);
    }

    #[test]
    fn rw11_rl16_rl36_the_steps_go_phase_log_finish_with_offsets() {
        let srv = start(|_, n| {
            Some(match n {
                0 => answer(200, "{}"),
                1 => answer(200, r#"{"offset": 6}"#),
                _ => answer(200, "{}"),
            })
        });
        let p = fake();
        let s = sender(&srv.url(), p.clone(), None);
        s.ob.state().phase = Some("executing".into());
        s.ob.append(b"hello\n");
        ended(&s, "succeeded");
        assert_eq!(s.next_step(), Some(Step::Phase));
        assert!(s.attempt(Step::Phase));
        assert_eq!(s.next_step(), Some(Step::Log));
        assert!(s.attempt(Step::Log));
        assert_eq!(s.ob.state().acked, 6);
        assert_eq!(s.next_step(), Some(Step::Finish));
        assert!(s.attempt(Step::Finish));
        assert!(s.ob.state().done);
        assert_eq!(s.next_step(), None);
        let reqs = srv.requests();
        assert_eq!(reqs[0].request_line(), "POST /worker/jobs/7/phase HTTP/1.1");
        assert_eq!(reqs[1].request_line(), "POST /worker/jobs/7/log HTTP/1.1");
        assert_eq!(reqs[1].header("x-rcm-log-offset").as_deref(), Some("0"));
        assert_eq!(reqs[1].header("x-rcm-worker-session"), Some(s.client.session_id.clone()));
        assert_eq!(reqs[1].header("content-type").as_deref(), Some("application/octet-stream"));
        assert_eq!(reqs[1].body, b"hello\n");
        let fin = String::from_utf8(reqs[2].body.clone()).unwrap();
        let want = format!(
            r#"{{"worker_session_id": "{}", "outcome": "succeeded", "exit_code": 0, "log_bytes": 6, "finished_at": "2026-11-29T00:00:00Z"}}"#,
            s.client.session_id
        );
        assert_eq!(fin, want);
        // 2xx 셋 모두 보낸 시각으로 ok_at 을 올린다
        assert_eq!(lock(&p.ok).len(), 3);
    }

    #[test]
    fn rw11_rl16_rl37_log_gap_resends_from_the_expected_offset() {
        let srv = start(|_, _| Some(answer(409, r#"{"error": "gap", "code": "log_gap", "expected_offset": 3}"#)));
        let p = fake();
        let s = sender(&srv.url(), p, None);
        s.ob.append(b"ab\ncd\n");
        ended(&s, "succeeded");
        s.ob.state().acked = 6;
        s.ob.state().acked = 0;
        assert!(s.attempt(Step::Log));
        assert_eq!(s.ob.state().acked, 3);
        assert!(!s.ob.state().log_stopped);
    }

    #[test]
    fn rw11_the_refused_table_for_a_running_session() {
        let p = fake();
        let cases: Vec<(u16, &str, bool)> = vec![
            (503, r#"{"error": "busy", "code": "log_write_failed"}"#, false),
            (500, "{}", false),
            (400, r#"{"error": "bad"}"#, true),
            (413, r#"{"error": "too big"}"#, true),
            (409, r#"{"error": "closed", "code": "job_closed", "state": "lost", "late_result_recorded": true, "hold_released": true}"#, true),
            (409, r#"{"error": "who", "code": "not_registered"}"#, false),
            (409, r#"{"error": "old", "code": "protocol_required"}"#, true),
            (409, r#"{"error": "x", "code": "session_fenced"}"#, true),
        ];
        for (status, body, done) in cases {
            let text = body.to_string();
            let srv = start(move |_, _| Some(answer(status, &text)));
            let s = sender(&srv.url(), p.clone(), None);
            s.ob.append(b"x\n");
            ended(&s, "succeeded");
            assert_eq!(s.attempt(Step::Finish), done, "{status} {body}");
        }
        let logs = lock(&p.logs).clone();
        assert!(logs.contains(&"#7 finish: busy — retrying (1)".to_string()), "{logs:?}");
        assert!(logs.contains(&"#7 finish: bad — dropped".to_string()), "{logs:?}");
        assert!(logs.contains(&"#7 finish: server says closed".to_string()), "{logs:?}");
        assert!(logs.contains(&"#7 late result recorded".to_string()), "{logs:?}");
        assert!(logs.contains(&"#7 hold released".to_string()), "{logs:?}");
        assert!(logs.contains(&"#7 finish: old — keeping the report".to_string()), "{logs:?}");
        assert_eq!(p.reregisters.load(Ordering::SeqCst), 1);
        assert_eq!(p.fence_calls.load(Ordering::SeqCst), 1);
        assert_eq!(lock(&p.closed).as_slice(), &[(7, Some("lost".to_string()))]);
    }

    /// 벡터 `refused` 의 행(Python `_JobSender._refused` 를 잰 기대)
    pub(crate) fn refused_rows(kind: &str) -> Vec<Value> {
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/worker/refused.json");
        let doc = json::parse(&std::fs::read_to_string(path).unwrap()).unwrap();
        let Some(Value::Array(cases)) = doc.get("cases") else { panic!("refused.json has no cases") };
        cases.iter().filter(|c| c.get("input").and_then(|i| i.get("kind")).and_then(Value::as_str) == Some(kind)).cloned().collect()
    }

    /// 행의 단계. Python 벡터는 `_refused` 에 단계 이름을 글로만 넘긴다 — 보내는 스레드에 없는
    /// `heartbeat` 행(재등록 · 연결 실패)은 그 판정이 단계와 무관하므로 phase 로 돌리고 줄의 이름만 바꿔 본다
    fn row_step(name: &str) -> Step {
        match name {
            "phase" | "heartbeat" => Step::Phase,
            "query" => Step::Query,
            "log" => Step::Log,
            "artifacts" => Step::Artifacts,
            "finish" => Step::Finish,
            other => panic!("unknown step {other}"),
        }
    }

    #[test]
    fn rw11_rl4_rl11_rl24_rl39_the_refused_vector_step_rows_match_python() {
        // RW11 — 같은 표(벡터 `refused`)를 Python 과 Rust 가 먹는다: 진행 여부 · 부른 것 · 멈춤 ·
        // 끝남 · 로그 멈춤 · acked · 로그 줄. 401 · 403 · 411 · 502 · 2xx 인데 JSON 이 아님(502)을 포함한다
        let rows = refused_rows("step");
        assert!(rows.len() >= 19, "{}", rows.len());
        for row in rows {
            let id = row.get("id").and_then(Value::as_str).unwrap().to_string();
            let input = row.get("input").unwrap();
            let want = row.get("expect").unwrap();
            let step_name = input.get("step").and_then(Value::as_str).unwrap();
            let step = row_step(step_name);
            let p = fake();
            let dead = matches!(input.get("dead"), Some(Value::Bool(true))).then(|| Dead { session_id: "d".repeat(32), confirmed: true });
            let s = sender("http://127.0.0.1:9", p.clone(), dead);
            *lock(&s.calls) = Some(p.calls.clone());
            s.ob.append(b"line\n");
            s.ob.state().phase = Some("executing".into());
            if matches!(input.get("finish"), Some(Value::Bool(true))) {
                s.ob.state().finish = Some(json::object(vec![("outcome", Value::Str("succeeded".into()))]));
            }
            let status = input.get("status").and_then(Value::as_py_int).unwrap() as u16;
            let message = input.get("message").and_then(Value::as_str).map(str::to_string).unwrap_or_else(|| format!("HTTP {status}"));
            let body = input.get("body").cloned().unwrap_or(Value::Object(Vec::new()));
            let proceed = s.refused(step, &ClientError::plain(status, message, body));
            let st = s.ob.state();
            let lines: Vec<String> = lock(&p.logs).iter().map(|l| if step_name == "heartbeat" { l.replacen("#7 phase", "#7 heartbeat", 1) } else { l.clone() }).collect();
            let strs = |k: &str| match want.get(k) {
                Some(Value::Array(items)) => items.iter().map(|v| v.as_str().unwrap().to_string()).collect::<Vec<_>>(),
                _ => panic!("{id}: {k}"),
            };
            let flag = |k: &str| matches!(want.get(k), Some(Value::Bool(true)));
            assert_eq!(proceed, flag("proceed"), "{id}: proceed");
            assert_eq!(lock(&p.calls).clone(), strs("calls"), "{id}: calls");
            assert_eq!(s.halt.is_set(), flag("halt"), "{id}: halt");
            assert_eq!(st.done, flag("done"), "{id}: done");
            assert_eq!(st.log_stopped, flag("log_stopped"), "{id}: log_stopped");
            assert_eq!(i128::from(st.acked), want.get("acked").and_then(Value::as_py_int).unwrap(), "{id}: acked");
            assert_eq!(lines, strs("lines"), "{id}: lines");
        }
    }

    #[test]
    fn rw11_a_redirect_backs_off_and_is_not_followed() {
        let other = start(|_, _| Some(answer(200, "{}")));
        let loc = other.url();
        let srv = start(move |_, _| Some(format!("HTTP/1.1 308 X\r\nLocation: {loc}\r\nContent-Length: 0\r\n\r\n").into_bytes()));
        let p = fake();
        let s = sender(&srv.url(), p.clone(), None);
        ended(&s, "succeeded");
        assert!(!s.attempt(Step::Finish));
        assert!(!s.ob.state().done);
        assert_eq!(lock(&p.redirects).as_slice(), &[308]);
        assert_eq!(*other.connections.lock().unwrap(), 0);
    }

    #[test]
    fn rw15_a_fenced_process_sends_only_the_narrow_finish() {
        let srv = start(|_, _| Some(answer(200, "{}")));
        let p = fake();
        p.fenced.store(true, Ordering::SeqCst);
        let s = sender(&srv.url(), p, None);
        {
            let mut st = s.ob.state();
            st.finish = Some(finish_record("succeeded", Value::Int(0)));
            if let Some(Value::Object(items)) = st.finish.as_mut() {
                for (k, v) in items.iter_mut() {
                    if k == "group_gone" {
                        *v = Value::Bool(true);
                    }
                }
            }
            st.ended_at = Some(1_000_000.0);
            st.phase = Some("executing".into());
        }
        // 펜싱이면 phase 는 보내지 않는다
        assert_eq!(s.next_step(), Some(Step::Finish));
        assert!(s.attempt(Step::Finish));
        let body = String::from_utf8(srv.requests()[0].body.clone()).unwrap();
        assert!(body.ends_with(r#""outcome": "lost", "exit_code": null, "group_gone": true, "summary_code": "worker_replaced", "summary_args": {}}"#), "{body}");
    }

    #[test]
    fn rw14_rl39_b_a_dead_queue_unknown_to_the_server_is_dropped_not_reregistered() {
        let srv = start(|_, _| Some(answer(409, r#"{"error": "unknown session", "code": "not_registered"}"#)));
        let p = fake();
        let dead = Dead { session_id: "d".repeat(32), confirmed: true };
        let s = sender(&srv.url(), p.clone(), Some(dead));
        ended(&s, "succeeded");
        assert!(s.attempt(Step::Finish));
        assert_eq!(p.reregisters.load(Ordering::SeqCst), 0);
        assert_eq!(lock(&p.dropped).as_slice(), &["d".repeat(32)]);
        // D 의 2xx 는 새 세션의 ok_at 을 올리지 않는다
        let srv = start(|_, _| Some(answer(200, "{}")));
        let s = sender(&srv.url(), p.clone(), Some(Dead { session_id: "e".repeat(32), confirmed: true }));
        ended(&s, "succeeded");
        assert!(s.attempt(Step::Finish));
        assert!(lock(&p.ok).is_empty());
    }

    #[test]
    fn rw14_rl40_rl46_the_finish_goes_first_after_300s_of_5xx() {
        let srv = start(|_, _| Some(answer(503, r#"{"error": "log store down"}"#)));
        let p = fake();
        let s = sender(&srv.url(), p.clone(), None);
        s.ob.append(b"a\n");
        ended(&s, "succeeded");
        assert_eq!(s.next_step(), Some(Step::Log));
        assert!(!s.attempt(Step::Log));
        *lock(&p.wall) += 299.0;
        assert_eq!(s.next_step(), Some(Step::Log));
        *lock(&p.wall) += 1.0;
        assert_eq!(s.next_step(), Some(Step::Finish));
        let logs = lock(&p.logs).clone();
        assert!(logs.iter().any(|l| l == "#7 report: the finish goes first 300s after the job ended; not sent: the last 2 bytes of the log (log_complete is false)"), "{logs:?}");
        // 24시간이 지나면 finish 마저 못 보낸 보고를 버린다
        *lock(&p.wall) += RETRANSMIT_SECONDS;
        assert!(s.window_over());
    }

    #[test]
    fn rw14_rl40_a_connection_failure_keeps_the_order() {
        let port = {
            let l = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
            l.local_addr().unwrap().port()
        };
        let p = fake();
        let s = sender(&format!("http://127.0.0.1:{port}"), p.clone(), None);
        s.ob.append(b"a\n");
        ended(&s, "succeeded");
        assert!(!s.attempt(Step::Log));
        assert_eq!(s.answered(), (false, false));
        *lock(&p.wall) += 10_000.0;
        // 연결 실패면 finish 도 못 가니 순서를 지킨다(5xx 가 아니다)
        assert_eq!(s.next_step(), Some(Step::Log));
    }

    #[test]
    fn rw34_the_log_retry_line_is_the_log_contract_bytes() {
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/worker/log_contract.json");
        let doc = json::parse(&std::fs::read_to_string(path).unwrap()).unwrap();
        let Some(Value::Array(cases)) = doc.get("cases") else { panic!() };
        let case = cases.iter().find(|c| c.get("id").and_then(Value::as_str) == Some("log_retrying")).unwrap();
        let template = case.get("expect").and_then(Value::as_str).unwrap();
        let srv = start(|_, _| Some(answer(503, r#"{"error": "server log is full"}"#)));
        let p = fake();
        let s = sender(&srv.url(), p.clone(), None);
        s.ob.append(b"a\n");
        ended(&s, "succeeded");
        assert!(!s.attempt(Step::Log));
        let want = template.replace("<id>", "7").replace("<message>", "server log is full").replace("<n>", "1");
        assert_eq!(lock(&p.logs).as_slice(), &[want]);
    }

    #[test]
    fn rw3_a_resumed_queue_asks_for_the_offset_first() {
        let srv = start(|_, _| Some(answer(200, r#"{"offset": 2}"#)));
        let p = fake();
        let client = Arc::new(WorkerClient::new(&srv.url(), "tok").unwrap());
        let ob = Arc::new(JobOutbox::new(None));
        ob.append(b"ab\ncd\n");
        ob.state().acked = 0;
        let s = JobSender::new(p, 7, ob, client, None, true);
        assert_eq!(s.next_step(), Some(Step::Query));
        assert!(s.attempt(Step::Query));
        assert_eq!(srv.requests()[0].body, b"");
        assert_eq!(s.ob.state().acked, 2);
        assert!(!s.query_first());
    }

    /// `end` 는 `join` 을 먼저 깨우고 `when_ended` 의 것을 나중에 부른다 — `join` 뒤에 바로 세면
    /// 아직 안 불렸을 수 있다. `want` 가 될 때까지 많아야 10초 기다리고 지금 값을 낸다
    fn called(n: &AtomicU64, want: u64) -> u64 {
        let until = std::time::Instant::now() + Duration::from_secs(10);
        while n.load(Ordering::SeqCst) < want && std::time::Instant::now() < until {
            std::thread::sleep(Duration::from_millis(5));
        }
        n.load(Ordering::SeqCst)
    }

    #[test]
    fn rw11_the_sender_thread_sends_and_ends_once() {
        let srv = start(|_, _| Some(answer(200, "{}")));
        let p = fake();
        let s = sender(&srv.url(), p, None);
        ended(&s, "failed");
        let calls = Arc::new(AtomicU64::new(0));
        let c2 = calls.clone();
        s.start();
        s.when_ended(Box::new(move || {
            c2.fetch_add(1, Ordering::SeqCst);
        }));
        assert!(s.join(10.0));
        assert_eq!(called(&calls, 1), 1);
        assert!(s.ob.state().done);
        // 이미 끝났으면 when_ended 는 바로 부른다
        let c3 = calls.clone();
        s.when_ended(Box::new(move || {
            c3.fetch_add(1, Ordering::SeqCst);
        }));
        assert_eq!(calls.load(Ordering::SeqCst), 2);
        assert_eq!(srv.requests().len(), 1);
    }

    #[test]
    fn rw14_a_panic_in_the_sender_thread_ends_it_and_keeps_the_result_on_disk() {
        // Python `_JobSender.run` 의 바깥 except 짝(P2-5 확인 7): 보내는 스레드가 panic 해도 그
        // 스레드는 끝난다(레인이 그 큐를 기다리며 묶이지 않는다). 결과는 디스크 큐에 그대로 남아 다음
        // 워커 프로세스가 죽은 세션 큐로 보낸다. 줄은 하나다
        let srv = start(|_, _| Some(answer(503, r#"{"error": "busy"}"#)));
        let p = fake();
        *lock(&p.panic_on) = Some("#7 finish: busy".into());
        let dir = std::env::temp_dir().join(format!("rcmw-sender-panic-{}-{}", std::process::id(), crate::client::session_id()));
        let _ = std::fs::remove_dir_all(&dir);
        let ob = Arc::new(JobOutbox::new(Some(dir.clone())));
        let client = Arc::new(WorkerClient::new(&srv.url(), "tok").unwrap());
        let s = JobSender::new(p.clone(), 7, ob, client, None, false);
        ended(&s, "succeeded");
        s.ob.save();
        let ends = Arc::new(AtomicU64::new(0));
        let e2 = ends.clone();
        s.start();
        s.when_ended(Box::new(move || {
            e2.fetch_add(1, Ordering::SeqCst);
        }));
        assert!(s.join(10.0), "the sender thread never ended after its panic — the lane waits on it forever");
        assert!(!s.alive());
        assert!(s.gave_up());
        assert_eq!(called(&ends, 1), 1);
        assert!(!s.ob.state().done);
        let disk = std::fs::read_to_string(dir.join(crate::outbox::OUTBOX_FILE)).unwrap();
        assert!(disk.contains(r#""outcome": "succeeded""#), "{disk}");
        let logs = lock(&p.logs).clone();
        let line = "#7 report: panic — keeping the report on disk for the next worker process";
        assert_eq!(logs.iter().filter(|l| *l == line).count(), 1, "{logs:?}");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn rw14_rl19_a_a_running_job_never_gives_up_on_5xx() {
        // RL19 (a) — 잡이 도는 동안에는 횟수로 포기하지 않는다. 로그가 5xx 를 이백 번 받아도 그 항목은
        // 남고(멈춤 · 버림 0), 벽시계가 하루를 넘겨도 끝나지 않은 잡에는 24시간 창이 없다
        let srv = start(|_, _| Some(answer(503, r#"{"error": "server log is full", "code": "log_write_failed"}"#)));
        let p = fake();
        let s = sender(&srv.url(), p.clone(), None);
        s.ob.append(b"still running\n");
        *lock(&p.mono) += LOG_FLUSH_SECONDS; // 도는 잡의 로그는 모아 두었다가 이만큼 뒤에 간다
        for _ in 0..200 {
            assert_eq!(s.next_step(), Some(Step::Log));
            assert!(!s.attempt(Step::Log));
        }
        *lock(&p.wall) += RETRANSMIT_SECONDS + 3600.0;
        let st = s.ob.state();
        assert!(!st.log_stopped && !st.done && st.acked == 0, "a running job gave its log up");
        drop(st);
        assert_eq!(s.next_step(), Some(Step::Log));
        assert!(!s.halt.is_set());
        assert_eq!(srv.requests().len(), 200);
        let logs = lock(&p.logs).clone();
        assert_eq!(logs.iter().filter(|l| l.ends_with("— dropped")).count(), 0, "{logs:?}");
    }

    #[test]
    fn rw27_local_error_is_never_set_so_the_unexpected_twins_stay_n_a() {
        // §7.5 의 n/a 일곱(rs-unexpected-* · rs-*-local-error-* · rs-safety-net-drops-the-result)의
        // 까닭이 코드에서 참인지 본다: Rust 의 한 단계는 ClientError 나 못 읽는 스풀로만 실패하고
        // `local_error` 를 참으로 두는 곳이 없다. panic 은 단계마다가 아니라 스레드째 받는다(위 시험).
        // 누가 `local_error` 를 살리면 이 시험이 빨개지고, 그때 일곱 변이를 Rust 에도 단다
        let src = include_str!("sender.rs");
        let product = &src[..src.find("#[cfg(test)]\npub(crate) mod tests").unwrap()];
        assert!(!product.contains("local_error = true"), "JobSender.local_error is set somewhere");
        let catches: Vec<_> = product.match_indices("catch_unwind").collect();
        assert_eq!(catches.len(), 1, "a panic must end the thread, not become a per-step local error");
        let start = product.find("pub fn start(self: &Arc<Self>)").unwrap();
        let alive = product.find("pub fn alive(&self)").unwrap();
        assert!((start..alive).contains(&catches[0].0), "the one catch_unwind is not in JobSender::start");
    }

    // ── M5u PR4 셋째 라운드: §7.5 프로토콜 고리 변이를 잡는 시험 ──

    fn refusing_url() -> String {
        let port = {
            let l = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
            l.local_addr().unwrap().port()
        };
        format!("http://127.0.0.1:{port}")
    }

    fn down() -> crate::http::testserver::Server {
        start(|_, _| Some(answer(503, r#"{"error": "down"}"#)))
    }

    fn dead(tag: char) -> Option<Dead> {
        Some(Dead { session_id: tag.to_string().repeat(32), confirmed: true })
    }

    #[test]
    fn rw14_rl46_a_resumed_queue_stuck_on_its_offset_query_sends_the_finish_first() {
        // RW14 — 이어 보내는 큐의 첫 빈 질의도 로그 단계다. 다 보낸 로그라도 질의가 5xx 면 300초 뒤
        // finish 가 먼저 간다(질의를 기다리느라 finish 를 영영 붙잡지 않는다)
        let srv = down();
        let p = fake();
        let client = Arc::new(WorkerClient::new(&srv.url(), "tok").unwrap());
        let ob = Arc::new(JobOutbox::new(None));
        ob.append(b"ab\n");
        ob.state().acked = 3;
        let s = JobSender::new(p.clone(), 7, ob, client, None, true);
        ended(&s, "succeeded");
        assert_eq!(s.next_step(), Some(Step::Query));
        assert!(!s.attempt(Step::Query));
        *lock(&p.wall) += FINISH_HOLD_SECONDS;
        assert_eq!(s.next_step(), Some(Step::Finish));
    }

    #[test]
    fn rw14_rl46_a_phase_stuck_on_5xx_lets_the_finish_go_first_after_300s() {
        // RW14 — 끝난 잡의 밀린 phase 도 로그와 같은 300초 규칙이다(batch-6)
        let srv = down();
        let p = fake();
        let s = sender(&srv.url(), p.clone(), None);
        s.ob.state().phase = Some("executing".into());
        ended(&s, "succeeded");
        assert_eq!(s.next_step(), Some(Step::Phase));
        assert!(!s.attempt(Step::Phase));
        *lock(&p.wall) += FINISH_HOLD_SECONDS - 1.0;
        assert_eq!(s.next_step(), Some(Step::Phase));
        *lock(&p.wall) += 1.0;
        assert_eq!(s.next_step(), Some(Step::Finish));
        let logs = lock(&p.logs).clone();
        let line = "#7 report: phase still not delivered 300s after the job ended — sending the finish first, the phase is dropped";
        assert!(logs.iter().any(|l| l == line), "{logs:?}");
    }

    #[test]
    fn rw14_d_rl19_b_a_phase_unsent_for_24h_lets_the_finish_go_without_it() {
        // RW14 (d) — 연결 실패뿐이라(5xx 아님) 300초 규칙은 걸리지 않고, 24시간 창이 끝이다
        let p = fake();
        let s = sender(&refusing_url(), p.clone(), None);
        s.ob.state().phase = Some("executing".into());
        ended(&s, "succeeded");
        assert!(!s.attempt(Step::Phase));
        *lock(&p.wall) += FINISH_HOLD_SECONDS;
        assert_eq!(s.next_step(), Some(Step::Phase));
        *lock(&p.wall) += RETRANSMIT_SECONDS;
        assert_eq!(s.next_step(), Some(Step::Finish));
        let logs = lock(&p.logs).clone();
        assert!(logs.iter().any(|l| l == "#7 report: phase not delivered in 24h — sending the finish without it"), "{logs:?}");
    }

    #[test]
    fn rw14_d_rl19_b_a_finish_still_refused_24h_after_the_end_is_dropped_by_the_thread() {
        // RW14 (d) — finish 마저 24시간 안에 못 보냈으면 큐 항목을 버리고 스레드가 끝난다
        let srv = down();
        let p = fake();
        let s = sender(&srv.url(), p.clone(), None);
        ended(&s, "failed");
        *lock(&p.wall) += RETRANSMIT_SECONDS;
        s.start();
        assert!(s.join(30.0), "the report thread keeps a finish past the 24h window");
        assert!(s.ob.state().done);
        assert_eq!(srv.requests().len(), 1);
        let logs = lock(&p.logs).clone();
        assert!(logs.contains(&"#7 report: finish not delivered in 24h — dropping the report".to_string()), "{logs:?}");
    }

    #[test]
    fn rw14_e_a_finish_is_not_owed_while_the_wall_clock_is_before_the_end() {
        // RW14 (e) — 벽시계가 잡의 끝보다 앞이면(뒤로 감) 빚진 finish 로 세지 않는다
        let srv = down();
        let p = fake();
        let s = sender(&srv.url(), p.clone(), dead('d'));
        s.ob.append(b"a\n");
        ended(&s, "succeeded");
        assert!(!s.attempt(Step::Log));
        assert!(s.owes_finish());
        *lock(&p.wall) -= 10.0;
        assert!(!s.owes_finish());
    }

    #[test]
    fn rw14_a_a_dead_queue_that_got_a_2xx_is_no_longer_answering() {
        // RW14 (a) — 5xx 를 받은 뒤 2xx 를 받은 큐는 「서버가 응답하는 중」에서 빠진다
        let srv = start(|_, n| Some(if n == 0 { answer(503, r#"{"error": "down"}"#) } else { answer(200, "{}") }));
        let p = fake();
        let s = sender(&srv.url(), p, dead('d'));
        s.ob.append(b"a\n");
        ended(&s, "succeeded");
        assert!(!s.attempt(Step::Log));
        assert_eq!(s.answered(), (true, false));
        assert!(s.attempt(Step::Log));
        assert_eq!(s.answered(), (false, false));
    }

    #[test]
    fn rw14_rw15_rl39_a_a_fenced_dead_queue_does_not_fence_this_process() {
        // RW14 · RW15 — D 의 세션이 펜싱됐다는 답은 D 의 큐만 멈춘다. 이 프로세스(W5)는 그대로다
        let srv = start(|_, _| Some(answer(409, r#"{"error": "x", "code": "session_fenced"}"#)));
        let p = fake();
        let s = sender(&srv.url(), p.clone(), dead('d'));
        s.ob.state().phase = Some("executing".into());
        ended(&s, "succeeded");
        assert!(s.attempt(Step::Finish));
        assert_eq!(p.fence_calls.load(Ordering::SeqCst), 0);
        assert!(!p.fenced.load(Ordering::SeqCst));
        // D 의 펜싱은 phase 를 버린다 — 확인된 고아의 finish 는 좁은 확인으로 남는다
        assert_eq!(s.next_step(), Some(Step::Finish));
    }

    fn unreadable_spool(tag: &str) -> (Arc<JobOutbox>, std::path::PathBuf) {
        let dir = std::env::temp_dir().join(format!("rcmw-sender-{tag}-{}-{}", std::process::id(), crate::client::session_id()));
        let _ = std::fs::remove_dir_all(&dir);
        let ob = Arc::new(JobOutbox::new(Some(dir.clone())));
        ob.append(b"0123456789\n");
        // 스풀이 적은 바이트보다 짧다 — 읽을 수 없다(디스크가 잘랐다)
        std::fs::write(dir.join(crate::outbox::STREAM_FILE), b"0123").unwrap();
        (ob, dir)
    }

    #[test]
    fn rw9_a_rw14_rl20_b_an_unreadable_spool_is_not_sent_and_the_finish_goes_first_after_300s() {
        // RW9 (a) · RW14 — 못 읽는 스풀을 빈 조각으로 보내지 않는다(로그 요청 0). 로컬 오류도 응답으로
        // 세고, 300초 뒤에는 로그를 두고 finish 를 먼저 보낸다
        let srv = start(|_, _| Some(answer(200, "{}")));
        let p = fake();
        let (ob, dir) = unreadable_spool("spool");
        let client = Arc::new(WorkerClient::new(&srv.url(), "tok").unwrap());
        let s = JobSender::new(p.clone(), 7, ob, client, None, false);
        ended(&s, "succeeded");
        assert_eq!(s.next_step(), Some(Step::Log));
        assert!(!s.attempt(Step::Log));
        assert!(srv.requests().is_empty(), "an unreadable spool went out as a log piece");
        assert_eq!(s.answered(), (true, true));
        *lock(&p.wall) += FINISH_HOLD_SECONDS;
        assert_eq!(s.next_step(), Some(Step::Finish));
        let logs = lock(&p.logs).clone();
        assert!(logs.contains(&"#7 report: cannot read the spooled log — retrying".to_string()), "{logs:?}");
        let line = "#7 report: spooled log still unreadable 300s after the job ended — sending the finish first, the log stays incomplete";
        assert!(logs.iter().any(|l| l == line), "{logs:?}");
        let _ = std::fs::remove_dir_all(&dir);
    }
}
