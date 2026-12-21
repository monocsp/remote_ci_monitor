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
use std::sync::atomic::{AtomicBool, AtomicI32, AtomicI64, AtomicU8, Ordering};
use std::sync::{Arc, Mutex};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use crate::client::{self, ClientError, WorkerClient};
use crate::collect;
use crate::drain::{self, Drain};
use crate::gate::{self, Gate, GateOptions, Link, Pair, StartAct};
use crate::git;
use crate::helper;
use crate::pairing::HelloVerdict;
use crate::host::{self, Sampler};
use crate::probe;
use crate::handoff::{self, Handoff};
use crate::outbox::JobOutbox;
use crate::pair_state::{PairStateWriter, StateOptions};
use crate::outbox::json::{self, Value};
use crate::restart;
use crate::runner::{self, RunFailure, RunOptions, RunSpec, RunnerError, SpawnRefused};
use crate::sender::{self, Dead, Event, JobSender, PairAct, Proc, lock};
use crate::session::{self, Notes, SessionDir, Verdict};
use crate::tree;
use crate::watchdog::{self, Watched};

/// 도우미 `handover` 와 주고받는 쪽 — 도우미의 줄을 상태에 옮기고 새 heartbeat 답을 도우미에 넘긴다
struct HandoverLive {
    w: Arc<Worker>,
    /// 도우미에 넘긴 마지막 답의 번호
    sent: u64,
    /// 도우미에 넘긴 마지막 닿음의 번호
    touched: u64,
    /// 도우미가 말한 끝
    end: Option<String>,
    /// 진행에서 본 교체의 id
    id: Option<String>,
}

impl helper::Live for HandoverLive {
    fn line(&mut self, v: &Value) {
        if v.get("v").and_then(Value::as_strict_int) != Some(1) {
            return;
        }
        match v.get("type").and_then(Value::as_str) {
            Some("progress") => {
                if let Some(h) = v.get("handover").filter(|h| matches!(h, Value::Object(_))) {
                    self.id = h.get("id").and_then(Value::as_str).map(str::to_string);
                    lock(&self.w.handover).progress = Some(h.clone());
                }
            }
            Some("finish_jobs") => {
                self.w.claims_halted.store(true, Ordering::SeqCst); // mutcheck: rs-handover-keeps-claiming
                self.w.log("handover: no new jobs — finishing the running ones");
            }
            Some("end") => {
                self.end = v.get("how").and_then(Value::as_str).map(str::to_string);
            }
            _ => {}
        }
    }

    fn outgoing(&mut self) -> Option<Value> {
        let running = self.w.st().running.len() as i128;
        let st = lock(&self.w.handover);
        if st.touches != self.touched {
            // A 가 2xx 가 아닌 답을 했다 — 어떤 답이든 닿는다는 뜻이다(M9 §4.5 10). 러너의 `touch()` 를 부른다
            self.touched = st.touches;
            return Some(json::object(vec![("v", Value::Int(1)), ("type", Value::Str("touch".into()))]));
        }
        if st.answers == self.sent {
            return None;
        }
        self.sent = st.answers;
        Some(json::object(vec![
            ("v", Value::Int(1)),
            ("type", Value::Str("heartbeat".into())),
            ("handover", st.section.clone().unwrap_or(Value::Null)),
            ("running", Value::Int(running)),
        ]))
    }
}

/// 떨어질 때 `discovering` 을 놓는다 — 도우미 스레드가 어떻게 끝나든 다음 차례가 막히지 않는다
struct ReleaseOnDrop(Arc<Worker>);

impl Drop for ReleaseOnDrop {
    fn drop(&mut self) {
        self.0.discovering.store(false, Ordering::SeqCst);
    }
}

/// Python `remote_worker.FENCED`
pub const FENCED: &str = "replaced by a newer worker process with the same token — stopping";
/// 옛 서버(프로토콜 1)의 종료 코드(Python `EXIT_PROTOCOL`)
pub const EXIT_PROTOCOL: i32 = 3;
/// 레인 스레드가 잡 바깥에서 panic 했을 때의 종료 코드. Python 에서 처리되지 않은 예외로 끝난
/// 프로세스의 코드와 같다
pub const EXIT_LANE_PANIC: i32 = 1;
/// 기동 등록이 닿지 않을 때 다시 해 보는 간격(Python `REGISTER_RETRY_SECONDS`)
pub const REGISTER_RETRY: Duration = Duration::from_secs(5);
/// 버전 글의 상한(Python `follow.VERSION_MAX`)
pub const VERSION_MAX: usize = 64;
/// 도는 중의 재등록이 끝내는 중(검증된 J6 · J7 · J9)으로 끝났다는 표지(실제 종료 코드가 아니다) —
/// 레인은 새 claim 없이 빠지고 워커를 멈추지 않는다
pub const EXIT_FINISHING: i32 = -78;
/// 기동 요청이 끝나지 않고 「옮겨 갔다」로 돌아왔다는 표지(실제 종료 코드가 아니다 — `run` 이 풀어 쓴다)
pub const EXIT_MOVED: i32 = -77;
/// 옛 메인이 옮겨 간 곳을 적는 파일(`<data_dir>/server-moved.json`, Python `client.SERVER_MOVED_FILE`)
pub const MOVED_FILE: &str = "server-moved.json";
/// 앞단이 `--server` · 환경 변수로 한 번 준 주소로 띄웠다는 표지(env, 값 `1`) — 그 주소는 설정의 글이 아니라
/// `server-moved.json` 을 읽지도 지우지도 쓰지도 않는다(Python `moved_skipped`)
pub const ONE_TIME_SERVER_ENV: &str = "RCM_WORKER_SERVER_ONE_TIME";
/// 성공 없이 이어 따라갈 수 있는 옮김의 수(Python `client.MOVE_CHAIN_MAX`)
pub const MOVE_CHAIN_MAX: u32 = 3;
/// 이 초가 지나면 사슬을 잊는다(Python `client.MOVE_CHAIN_RESET_SECONDS`)
pub const MOVE_CHAIN_RESET_SECONDS: f64 = 600.0;
/// 짝지은 워커가 연결 실패 몇 번째에 도우미 `discover` 를 띄우나 — 그 뒤 이 수의 배수마다(§4.7)
pub const DISCOVER_AFTER: u32 = 5;
/// 교체 중(503 `handing_over`)에 기동 요청이 기다리며 남기는 줄 — 프로세스에 처음 한 번, 그 뒤 1분마다
pub const HANDOVER_WAIT_LINE: &str = "the coordinator is being handed over — waiting";

/// 기동 요청이 교체 중에 기다리는 간격. 릴리스는 `REGISTER_RETRY`(5초)이고 `test-knobs` 빌드만 env
/// `RCMW_TEST_REGISTER_RETRY_MS` 로 줄인다 — e2e 가 진짜 5초를 자지 않게
pub fn register_retry() -> Duration {
    #[cfg(feature = "test-knobs")]
    if let Some(ms) = std::env::var("RCMW_TEST_REGISTER_RETRY_MS").ok().and_then(|v| v.parse::<u64>().ok()) {
        return Duration::from_millis(ms);
    }
    REGISTER_RETRY
}

/// 교체 중 줄을 쓸 차례인가 — 프로세스에 처음 한 번, 그 뒤 1분마다(Python `_say_handing_over`)
fn handover_line_due() -> bool {
    static SAID: Mutex<Option<std::time::Instant>> = Mutex::new(None);
    let mut said = lock(&SAID);
    let now = std::time::Instant::now();
    match *said {
        Some(at) if now.duration_since(at) < Duration::from_secs(60) => false,
        _ => {
            *said = Some(now);
            true
        }
    }
}

/// 설정에 적힌 서버의 글 — 이 프로세스의 `server` 가 `server-moved.json` 의 `to` 면 그 파일의 `from` 이다.
/// 세션 폴더의 주인이 옮겨 가도 그대로라 옮긴 뒤 다시 뜬 워커가 끝난 잡의 결과를 잃지 않는다(M13 F33)
pub fn configured_server(h: &Handoff) -> String {
    // 앞단이 넘긴 글이다(M13 PR3, 결정 691) — 찾은 서버면 `auto`, 옮긴 뒤에도 설정의 글 그대로.
    // 파일을 읽어 짐작하지 않는다
    if h.configured_server.trim().is_empty() { h.server.clone() } else { h.configured_server.clone() } // mutcheck: rs-configured-text-from-server
}

/// 한 번 준 주소로 떠 있나(env `RCM_WORKER_SERVER_ONE_TIME` 이 `1`)
pub fn one_time_server(environ: &[(OsString, OsString)]) -> bool {
    environ.iter().any(|(k, v)| k.as_encoded_bytes() == ONE_TIME_SERVER_ENV.as_bytes() && v.as_encoded_bytes() == b"1")
}

/// `server-moved.json` 의 지금 사슬 — 쓴 지 `MOVE_CHAIN_RESET_SECONDS` 안이면 `chain`(없으면 1), 아니면 0
pub fn move_chain(data_dir: &Path, now: f64) -> u32 {
    let Some(doc) = std::fs::read_to_string(data_dir.join(MOVED_FILE)).ok().and_then(|t| json::parse(&t)) else {
        return 0;
    };
    let Some(at) = doc.get("at").and_then(Value::as_str).and_then(session::parse_iso) else {
        return 0;
    };
    if (now - at).abs() > MOVE_CHAIN_RESET_SECONDS { // mutcheck: rs-moved-chain-future-stamp
        return 0;
    }
    match doc.get("chain") {
        None => 1, // 옛 파일 — 한 번 옮긴 것으로 센다
        Some(Value::Int(n)) if (0..=i128::from(u32::MAX)).contains(n) => *n as u32,
        Some(_) => 0, // 우리가 쓴 값이 아니다
    }
}

/// `server-moved.json` 을 쓴다 — 0600, 임시 파일 → `fsync` → 이름 바꾸기(Python `write_server_moved`).
/// `from` 은 설정의 글이다
pub fn write_server_moved(h: &Handoff, to: &str, now: f64) -> std::io::Result<()> {
    std::fs::create_dir_all(&h.data_dir)?;
    let chain = move_chain(&h.data_dir, now) + 1; // 앞 옮김이 600초 안이면 하나 늘고 아니면 1
    let doc = Value::Object(vec![
        ("at".into(), Value::Str(iso_z(now))),
        ("chain".into(), Value::Int(i128::from(chain))),
        ("from".into(), Value::Str(configured_server(h))), // mutcheck: rs-moved-file-from-current
        ("pair_id".into(), pair_id_of(h).map_or(Value::Null, Value::Str)),
        ("to".into(), Value::Str(to.to_string())),
        ("v".into(), Value::Int(1)),
    ]);
    static SEQ: std::sync::atomic::AtomicU64 = std::sync::atomic::AtomicU64::new(0);
    let seq = SEQ.fetch_add(1, Ordering::SeqCst);
    let tmp = h.data_dir.join(format!("{MOVED_FILE}.{}.{seq}.tmp", std::process::id()));
    let mut f = crate::os::open_private(
        &tmp,
        &crate::os::PrivateOpen { write: true, truncate: true, mode: 0o600, ..crate::os::PrivateOpen::default() },
    )?;
    f.write_all(json::dumps_sorted(&doc).as_bytes())?;
    f.sync_all()?;
    drop(f);
    std::fs::rename(&tmp, h.data_dir.join(MOVED_FILE))
}

/// 이 워커의 `pair_id`(짝지었으면) — `server-moved.json` 에 적는다
fn pair_id_of(h: &Handoff) -> Option<String> {
    crate::pairing::parse_pair_secret(&h.pair_secret).map(|(id, _)| id)
}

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

/// 시작하는 동안의 표식 지킴이(§4.8) — 레인이 뜨기 전, 서버를 기다리는 동안 0.25초마다 끊기 표식을 본다.
/// 표식이 보이면 `stopping` 을 걸어 기다림(프로토콜 확인 · 등록 재시도)을 끝낸다. 끝나면(`end` 나 버려질 때)
/// 스레드도 끝난다
struct StartupWatch(Arc<AtomicBool>);

impl StartupWatch {
    fn start(worker: &Arc<Worker>) -> Self {
        let over = Arc::new(AtomicBool::new(false));
        let (flag, me) = (Arc::clone(&over), Arc::clone(worker));
        let _ = std::thread::Builder::new().name("rcm-worker-startup-watch".into()).spawn(move || {
            while !flag.load(Ordering::SeqCst) {
                me.leave_check(); // mutcheck: rs-startup-wait-ignores-the-marker
                if me.leave.load(Ordering::SeqCst) != LEAVE_NONE {
                    me.stopping.set();
                    return;
                }
                std::thread::sleep(Duration::from_millis(250));
            }
        });
        StartupWatch(over)
    }

    fn end(self) {}
}

impl Drop for StartupWatch {
    fn drop(&mut self) {
        self.0.store(true, Ordering::SeqCst);
    }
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
fn follow_409(h: &Handoff, pair: Option<&Pair>, e: &ClientError, version: &str, env: &mut StartEnv) -> Exit {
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
    release_pair(pair);
    match restart::again(h, handoff::EXIT_RESTART, &env.environ, env.now as u64, env.execve) { // mutcheck: rs-m5q-worker-follow-not-a-worker-exit
        Ok(code) => Exit::new(code, ""), // 앞단이 잠금을 쥔 모드 — 앞단이 새 판을 띄운다
        Err(err) => {
            (env.log)(&format!("restart failed: {}", strerror(&err)));
            Exit::new(1, "")
        }
    }
}

/// exec 직전 — 짝지은 워커는 상태 파일 스레드를 멈추고 `exited` 를 쓴다(Python 과 같다). 다시 실행하는
/// 모든 길(기동 등록의 따라가기 · 옮김, 드레인 뒤, 옮김 뒤)이 이 하나를 부른다
fn release_pair(pair: Option<&Pair>) {
    if let Some(p) = pair {
        let reason = p.terminal_reason().unwrap_or_else(|| "stopped".to_string());
        p.state.release(0, &reason);
    }
}

/// 다시 실행한 지 300초 안인데 또 옮기라는 알림이면 5초 쉬고 간다 — 두 서버가 서로를 가리키거나 한
/// 서버가 자기를 가리켜도 앞단과 rcmw 가 서로를 뜨겁게 다시 실행하지 않는다. 멈춤 신호면 끝낸다
fn pace_before_restart(env: &mut StartEnv) -> Option<Exit> {
    if restart::window_open(env.restarted_at.as_deref(), env.now) && (env.wait)(register_retry()) { // mutcheck: rs-m9-restart-without-pause
        return Some(Exit::new(0, "stopped before registering"));
    }
    None
}

/// 사슬이 가득 차서 따르지 않는다는 줄(Python `_follow_to` 의 경고와 같은 말)
fn chain_line(to: &str, chain: u32) -> String {
    format!("not following the coordinator to {to}: it has moved {chain} times without an answer")
}

/// 기동 등록이 503 `handed_over` 를 받았다(M9 PR2, §4.2 8). 옮겨 간 곳을 적고 `restart` 로 exec 한다 —
/// 앞단이 그 파일을 풀어 `server` 를 정해 넘긴다. 돌아오면 실패라 `restart failed` 와 종료 1
fn moved_409(h: &Handoff, pair: Option<&Pair>, to: &str, env: &mut StartEnv) -> Exit {
    (env.log)(&format!("server moved: {} → {to}", h.server));
    // 한 번 준 주소는 설정의 글이 아니다 — 기억해 둔 옮김을 덮어쓰지 않는다
    if !one_time_server(&env.environ) { // mutcheck: rs-m9-one-time-writes-the-file
        if let Err(e) = write_server_moved(h, to, env.now) {
            (env.log)(&format!("cannot remember the move in {}: {}", h.data_dir.join(MOVED_FILE).display(), strerror(&e)));
        }
    }
    release_pair(pair);
    match restart::again(h, handoff::EXIT_RESTART, &env.environ, env.now as u64, env.execve) {
        Ok(code) => Exit::new(code, ""),
        Err(err) => {
            (env.log)(&format!("restart failed: {}", strerror(&err)));
            Exit::new(1, "")
        }
    }
}

/// Python `OSError.strerror` 꼴(`No such file or directory`)
fn strerror(e: &std::io::Error) -> String {
    crate::outbox::strerror(e).unwrap_or_else(|| e.to_string())
}

/// 기동 등록(Python `RemoteWorker.register` 의 거절 표 + `cmd_worker` 의 `WorkerFollow`).
/// 성공하면 등록 답. 끝내야 하면 `Exit`. 따라가야 하면 `restart` 로 exec 하고 돌아오지 않는다
pub fn start_register(client: &WorkerClient, h: &Handoff, name: &str, env: &mut StartEnv) -> Result<Value, Exit> {
    register_with(client, h, name, env, None, &[], &[])
}

/// 등록 고리(Python `RemoteWorker.register`) — `previous` · `unverified` 는 첫 등록만 싣는다.
/// `host` 는 호스트 사실 아홉 키(등록마다 같은 값)
pub fn register_with(
    client: &WorkerClient,
    h: &Handoff,
    name: &str,
    env: &mut StartEnv,
    host: Option<Value>,
    previous: &[String],
    unverified: &[String],
) -> Result<Value, Exit> {
    register_paired(client, None, h, name, env, host, previous, unverified)
}

/// 등록 고리 — `pair` 가 있으면 짝지은 워커의 판정(J6 ~ J13)을 오늘의 거절 표보다 먼저 지난다
#[allow(clippy::too_many_arguments)]
pub fn register_paired(
    client: &WorkerClient,
    pair: Option<&Pair>,
    h: &Handoff,
    name: &str,
    env: &mut StartEnv,
    host: Option<Value>,
    previous: &[String],
    unverified: &[String],
) -> Result<Value, Exit> {
    let (mut said_self, mut said_chain) = (false, false);
    loop {
        // 매 회 본다 — 물러서는 동안 다른 스레드가 검증된 J6 을 받아 끝내는 중이 될 수 있다
        if pair.is_some_and(|p| p.finishing().is_some()) { // mutcheck: rs-register-loop-ignores-finishing
            return Err(Exit::new(0, ""));
        }
        match client.register(&h.pool, h.lanes, Some(name), crate::VERSION, host.clone(), previous, unverified) {
            Ok(out) => {
                if let Some(p) = pair {
                    p.registered(); // `last_terminal` 이 지워지는 유일한 때
                }
                return Ok(out);
            }
            Err(e) => {
                if let Some(p) = pair {
                    if e.is_gate_closed() {
                        return Err(Exit::new(0, ""));
                    }
                    let waited = match p.refused_at_start(&e, true) {
                        StartAct::Wait(s) => Some(s),
                        StartAct::End { .. } => return Err(Exit::new(0, "")),
                        StartAct::Today => p.hello_wait(&e),
                    };
                    if let Some(s) = waited {
                        if (env.wait)(Duration::from_secs_f64(s)) {
                            return Err(Exit::new(0, "stopped before registering"));
                        }
                        continue;
                    }
                }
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
                        return Err(follow_409(h, pair, &e, &version, env));
                    }
                }
                if client::waits_for_handover(&e) { // mutcheck: rs-m9-register-503-exits
                    // 교체 중이다 — 연결 실패처럼 5초마다 다시(M9 PR2). 줄은 처음 한 번과 1분마다
                    if handover_line_due() {
                        (env.log)(HANDOVER_WAIT_LINE);
                    }
                    if (env.wait)(register_retry()) {
                        return Err(Exit::new(0, "stopped before registering"));
                    }
                    continue;
                }
                if let Some(to) = client::moved_target(&e) { // mutcheck: rs-m9-start-moved-not-followed
                    if client::same_server(&to, &h.server) { // mutcheck: rs-m9-self-address-followed
                        // 자기 자신을 가리킨다 — 옮김이 아니다. 줄 하나를 남기고 기다렸다가 다시 묻는다
                        if !said_self { // mutcheck: rs-m9-self-address-line-every-time
                            said_self = true;
                            (env.log)(&format!("{} announced its own address as the new coordinator — waiting", h.server));
                        }
                        if (env.wait)(register_retry()) {
                            return Err(Exit::new(0, "stopped before registering"));
                        }
                        continue;
                    }
                    let chain = if one_time_server(&env.environ) { 0 } else { move_chain(&h.data_dir, env.now) };
                    if chain >= MOVE_CHAIN_MAX { // mutcheck: rs-m9-chain-limit-removed
                        // 방금 세 번 옮겼다 — 따르지 않고 기다린다(Python 워커와 같은 한도). 줄은 한 번
                        if !said_chain {
                            said_chain = true;
                            (env.log)(&chain_line(&to, chain));
                        }
                        if (env.wait)(register_retry()) {
                            return Err(Exit::new(0, "stopped before registering"));
                        }
                        continue;
                    }
                    if let Some(stop) = pace_before_restart(env) {
                        return Err(stop);
                    }
                    return Err(moved_409(h, pair, &to, env));
                }
                if e.status != 0 {
                    // 3xx 도 여기 — 따르지 않고(Q11 (a)) 그 상태의 거절로 끝난다(Python 의 5xx 와 같은 자리)
                    return Err(Exit::new(2, e.message));
                }
                (env.log)(&format!("register: {} — retrying in {}s", e.message, REGISTER_RETRY.as_secs()));
                if (env.wait)(register_retry()) {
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
/// 잡 고리의 panic 이 `worker error: <종류>` 에 싣는 종류(Python 은 예외 클래스 이름)
pub const PANIC_CLASS: &str = "panic";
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

/// claim 답의 잡 id. 정수이고 0 이상 · i64 안이어야 한다(서버의 id 는 SQLite 정수) — 아니면 「잡 id
/// 없음」이다. `running` 에 넣는 자리와 `spec_from_claim` 이 같은 거름을 쓴다(P3 1라운드 #7)
fn claim_job_id(job: &Value) -> Option<u64> {
    let n = job.get("id").and_then(Value::as_strict_int)?;
    i64::try_from(n).ok().and_then(|n| u64::try_from(n).ok())
}

/// 레인이 첫 claim 앞에서 쉬는 초(Python `_first_claim_delay`, M5x 결정 434 · 435). 레인 1 은 0,
/// 레인 k ≥ 2 는 `r × CLAIM_MIN_INTERVAL`(r ∈ [0, 1), 지터와 같은 난수원 `rand01`). 레인 스레드는
/// 첫 heartbeat 뒤 한꺼번에 뜬다 — 흩지 않으면 레인 48 개의 첫 claim 이 10 ms 안에 몰려 서버의
/// 동시 요청 상한(32)을 넘고 그 순간 `/api/status` 까지 503 이다(m5x §3.2 M4)
pub fn first_claim_delay(lane: u32, r: f64) -> f64 {
    if lane < 2 { // mutcheck: rs-first-claim-lane1-waits
        return 0.0;
    }
    r * CLAIM_MIN_INTERVAL // mutcheck: rs-first-claim-not-spread
}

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
            ("commit_missing", "sha", Value::Str(s)) => {
                let s = s.trim();
                (4..=64).contains(&s.len()).then_some(()).filter(|_| s.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))).map(|_| Value::Str(s.into()))
            }
            ("git_failed", "op", Value::Str(s)) => {
                let s = s.trim();
                let verb = s.strip_prefix("git ").unwrap_or("");
                ((1..=12).contains(&verb.len()) && verb.bytes().all(|b| b.is_ascii_lowercase() || b == b'-')).then(|| Value::Str(s.into()))
            }
            ("git_failed", "kind", Value::Str(s)) => {
                ["timeout", "exit", "no_git", "spawn"].contains(&s.as_str()).then(|| Value::Str(s.clone())) // mutcheck: rs-git-kind-not-closed
            }
            (_, "error", Value::Str(s)) => {
                let s = s.trim();
                class_ok(s).then(|| Value::Str(s.into()))
            }
            (_, "status" | "seconds", Value::Int(n)) if (-(1i128 << 31)) < *n && *n < (1i128 << 31) => Some(Value::Int(*n)),
            ("git_failed", "code", Value::Int(n)) if (-(1i128 << 31)) < *n && *n < (1i128 << 31) => Some(Value::Int(*n)),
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
        "commit_missing" => format!("commit {} not found after fetch (ref moved or was force-pushed?)", arg_text(args, "sha")),
        "git_failed" => {
            // `op`(소스 리터럴)와 닫힌 `kind` 로만 만든다 — git 의 stderr 는 보호된 잡 로그로만 간다
            let op = arg(args, "op").map(py_str).unwrap_or_else(|| "git".into());
            match arg(args, "kind").and_then(Value::as_str) {
                Some("timeout") => {
                    let secs = arg(args, "seconds").and_then(Value::as_py_int).map(|n| git::fmt_seconds(n as f64)).unwrap_or_else(|| "?".into());
                    format!("{op} timed out after {secs}")
                }
                Some("exit") => format!("{op} failed (exit {}), see the job log", arg_text(args, "code")),
                Some("no_git") => "git is not installed on the build machine".into(),
                Some("spawn") => format!("{op} could not start git: {}", arg_text(args, "error")),
                _ => format!("{op} failed, see the job log"),
            }
        }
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
    /// 러너가 낸 결과와 시작 시각 — 그 뒤에 panic 해도 이 결과를 보낸다(Python `observer.result`)
    ran: Mutex<Option<(runner::RunResult, f64)>>,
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
        self.worker.st().cancel_requested.contains(&self.job_id) || self.closed_stop.load(Ordering::SeqCst)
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

/// `st` 의 잠금(Python `self._lock`). 시험 빌드에서는 잠금 구간이 끝날 때마다 `st_probe` 가 그
/// 순간의 상태를 본다 — Python 시험이 `w._lock` 을 감싸 보는 자리의 짝(R20)
struct StGuard<'a> {
    g: std::sync::MutexGuard<'a, St>,
    #[cfg(test)]
    w: &'a Worker,
}

impl std::ops::Deref for StGuard<'_> {
    type Target = St;
    fn deref(&self) -> &St {
        &self.g
    }
}

impl std::ops::DerefMut for StGuard<'_> {
    fn deref_mut(&mut self) -> &mut St {
        &mut self.g
    }
}

#[cfg(test)]
impl Drop for StGuard<'_> {
    fn drop(&mut self) {
        if let Some(probe) = lock(&self.w.st_probe).as_ref() {
            probe(&self.g);
        }
    }
}

#[cfg(test)]
type StProbe = Box<dyn Fn(&St) + Send + Sync>;

#[derive(Default)]
struct Hb {
    failures: u64,
    unregistered: u64,
    inflight: u32,
    skipped: u64,
}

/// heartbeat 도우미가 쥔 「보내는 중」 한 칸. 어떻게 끝나든(panic 포함) 돌려준다 — Python 의
/// `finally: self._hb_inflight -= 1` 과 같다(P6 G1). 돌려주지 않으면 네 번 뒤에는 상한에 걸려 모든
/// heartbeat 를 건너뛴다
struct Inflight<'a>(&'a Mutex<Hb>);

impl Drop for Inflight<'_> {
    fn drop(&mut self) {
        lock(self.0).inflight -= 1; // mutcheck: rs-heartbeat-helper-panic-keeps-its-slot
    }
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
    #[cfg(test)]
    st_probe: Mutex<Option<StProbe>>,
    /// 시험 빌드에서만: 이름 붙은 자리에서 panic 한다(`fault`). 항목 하나가 panic 하나다
    #[cfg(test)]
    fault_at: Mutex<Vec<&'static str>>,
    /// 시험 빌드에서만: 닿은 자리의 이름(`reach`). 다른 스레드가 어디까지 갔는지 시험이 본다
    #[cfg(test)]
    reached: Mutex<Vec<&'static str>>,
    /// heartbeat 하나를 기다리는 상한(결정 335 — 15초). 시험만 줄인다
    hb_deadline: Mutex<Duration>,
    hb: Mutex<Hb>,
    session: Mutex<Option<SessionDir>>,
    rereg: Mutex<()>,
    redirect_at: Mutex<Option<f64>>,
    dead_dropped: Mutex<HashSet<String>>,
    rand: Mutex<u64>,
    name: Mutex<String>,
    /// `RCM_WORKER_RESTARTED_AT`
    pub restarted_at: Option<String>,
    /// 앞단이 한 번 준 주소로 띄웠다(env `RCM_WORKER_SERVER_ONE_TIME`) — `server-moved.json` 을 쓰지 않는다
    pub moved_skipped: bool,
    /// 사슬이 가득 차 따르지 않는다는 줄을 이미 남겼다
    chain_said: AtomicBool,
    /// 서버 버전이 바뀌었을 때의 드레인(M5u PR5, `drain.rs`)
    pub drain: Drain,
    /// 첫 신호를 받았다 — 드레인 끝이어도 다시 실행하지 않는다(Python `signalled`)
    pub signalled: AtomicBool,
    /// 호스트 사실 — 프로세스 하나에 한 번 잰다(등록과 능력 보고가 같은 값을 보낸다)
    facts: std::sync::OnceLock<Value>,
    /// 능력 보고의 세대 · 주기 · 재는 중(`probe.rs`)
    pub reporter: probe::Reporter,
    /// heartbeat 의 `host_sample` 을 내는 표본 스레드
    sampler: Mutex<Option<Arc<Sampler>>>,
    /// 표본 스레드를 띄우나 — 시험 빌드는 기본이 끔(`top` · `ioreg` 를 시험마다 돌리지 않게)
    pub sample_host: AtomicBool,
    /// 도는 잡의 claim 답(git_ref 의 `repo` · `sha`, 산출물 정책) — 잡이 끝나면 뺀다
    claims: Mutex<HashMap<u64, Value>>,
    /// 짝지은 워커의 판정 · 상태 파일(M13). 짝짓지 않은 워커는 None 이고 모든 길이 지금과 같다
    pub pair: Option<Arc<Pair>>,
    /// 도우미 `discover` 가 돌고 있다(M13 PR3) — 하나만 띄운다
    discovering: AtomicBool,
    /// 다음에 다시 찾을 연결 실패의 이어진 횟수(처음 5, 그 뒤 5의 배수마다)
    discover_next: std::sync::atomic::AtomicU32,
    /// 시험 빌드: 다시 찾기를 따로 둔 스레드가 아니라 부른 자리에서 돌린다
    #[cfg(test)]
    discover_inline: AtomicBool,
    /// 끊기 표식을 본 상태(M13 PR4, §4.8) — `LEAVE_*`
    leave: AtomicU8,
    /// 박동 스레드를 멈추는 신호 · 알리미 잠금(exec 에서 풀린다)
    leave_halt: Event,
    leave_lock: Mutex<Option<std::fs::File>>,
    /// 메인이 2xx 로 받아 준 마지막 **heartbeat** 를 보낸 때(epoch 초, 0 이면 아직 없다) — 도우미 `ssh` 의
    /// `last_ok`(§4.9). hello 도 다른 요청의 2xx 도 세지 않는다
    hb_ok_sent: AtomicI64,
    /// 다음에 도우미 `ssh` 를 띄울 때(단조 시계 초). None 이면 등록 뒤 첫 번째다
    ssh_next: Mutex<Option<f64>>,
    /// 도우미 `ssh` 가 돌고 있다 — 하나만 띄운다
    sshing: AtomicBool,
    /// 시험 빌드: `ssh` 도우미를 따로 둔 스레드가 아니라 부른 자리에서 돌린다
    #[cfg(test)]
    ssh_inline: AtomicBool,
    /// 메인 교체의 대상일 때의 상태(M13 PR5, §4.10)
    handover: Mutex<HandoverSt>,
    /// 도우미가 `finish_jobs` 를 말했다 — 새 claim 0. heartbeat 와 보고는 계속 보낸다
    claims_halted: AtomicBool,
    /// 되돌림이 끝났다 — 잡이 0 이면 멈추고 넘기기 문서의 `restart` 로 다시 실행한다
    handover_restart: AtomicBool,
    /// 이 등록 뒤에 도우미 `retired` 를 이미 띄웠다 — 등록마다 한 번
    retiring: AtomicBool,
    /// 정리가 끝나지 않았을 때 다시 묻기 전까지의 시각(에포크 초) — 매 heartbeat 마다 도우미를 띄우지 않는다
    retire_not_before: AtomicI64,
    /// 이어서 실패한 횟수 — 다시 묻는 간격이 이것으로 늘어난다
    retire_failures: std::sync::atomic::AtomicU32,
    /// 시험 빌드: `handover` 도우미를 따로 둔 스레드가 아니라 부른 자리에서 돌린다
    #[cfg(test)]
    handover_inline: AtomicBool,
    /// 시험 빌드: 죽은 `handover` 도우미를 다시 띄우기 앞의 물러섬(초) — 0 이면 쉬지 않는다
    #[cfg(test)]
    handover_backoff_test: Mutex<Option<f64>>,
}

/// 도우미 `handover` 를 둘러싼 상태 — 한 잠금 아래에 둔다
#[derive(Default)]
struct HandoverSt {
    /// 도우미가 돌고 있다(스레드 하나)
    running: bool,
    /// 마지막 heartbeat 답의 `handover` 부분과 그 답의 번호(도우미에 새 줄로 넘긴다)
    section: Option<Value>,
    answers: u64,
    /// HTTP 답을 받았으나 2xx 가 아닌 횟수 — 도우미에 `touch` 로 넘긴다
    touches: u64,
    /// 도우미가 마지막으로 말한 진행 — 도우미가 도는 동안만 heartbeat 에 싣는다
    progress: Option<Value>,
    /// 끝난 교체의 id — 같은 제안을 다시 띄우지 않는다
    ended: HashSet<String>,
}

/// 끊기 표식을 아직 보지 못했다 · `leaving`(메인은 아직 모른다) · `left`(메인의 확인을 받았다)
const LEAVE_NONE: u8 = 0;
const LEAVE_LEAVING: u8 = 1;
const LEAVE_LEFT: u8 = 2;

impl Worker {
    pub fn new(h: Handoff, client: WorkerClient, name: String, log: Arc<dyn Fn(&str) + Send + Sync>, clock: Clock) -> Arc<Worker> {
        let seed = client.session_id.bytes().fold(0x9e37_79b9_7f4a_7c15u64, |a, b| a.rotate_left(5) ^ u64::from(b)) | 1;
        let restarted_at = std::env::var("RCM_WORKER_RESTARTED_AT").ok();
        let moved_skipped = one_time_server(&std::env::vars_os().collect::<Vec<_>>());
        // 재실행 시각은 프로세스가 시작할 때 한 번 읽는다(§14 B질문9)
        let restarted_epoch = restart::restarted_at(restarted_at.as_deref(), (clock.wall)());
        let policy = drain::Policy { once: h.once, following: h.following, follow_tail: h.follow_tail.clone() };
        let pair = client.gate.as_ref().map(|gate| {
            let pid = i64::from(std::process::id());
            let state = PairStateWriter::new(&h.data_dir, &gate.pair_id, StateOptions::real(pid, crate::ident::process_start(pid), log.clone()));
            Pair::new(gate.clone(), state, log.clone())
        });
        Arc::new(Worker {
            h,
            client: Arc::new(client),
            stopping: Event::new(),
            fenced: AtomicBool::new(false),
            exit_code: AtomicI32::new(0),
            log_fn: log,
            clock,
            st: Mutex::new(St { heartbeat_seconds: 5, claim_wait_seconds: 20, timeout_seconds: 60, ..St::default() }),
            #[cfg(test)]
            st_probe: Mutex::new(None),
            #[cfg(test)]
            fault_at: Mutex::new(Vec::new()),
            #[cfg(test)]
            reached: Mutex::new(Vec::new()),
            hb_deadline: Mutex::new(Duration::from_secs(watchdog::HEARTBEAT_DEADLINE_SECONDS as u64)),
            hb: Mutex::new(Hb::default()),
            session: Mutex::new(None),
            rereg: Mutex::new(()),
            redirect_at: Mutex::new(None),
            dead_dropped: Mutex::new(HashSet::new()),
            rand: Mutex::new(seed),
            name: Mutex::new(name),
            restarted_at,
            moved_skipped,
            chain_said: AtomicBool::new(false),
            drain: Drain::new(policy, restarted_epoch),
            signalled: AtomicBool::new(false),
            facts: std::sync::OnceLock::new(),
            reporter: probe::Reporter::default(),
            sampler: Mutex::new(None),
            sample_host: AtomicBool::new(!cfg!(test)),
            claims: Mutex::new(HashMap::new()),
            pair,
            discovering: AtomicBool::new(false),
            discover_next: std::sync::atomic::AtomicU32::new(DISCOVER_AFTER),
            #[cfg(test)]
            discover_inline: AtomicBool::new(false),
            leave: AtomicU8::new(LEAVE_NONE),
            leave_halt: Event::new(),
            leave_lock: Mutex::new(None),
            hb_ok_sent: AtomicI64::new(0),
            ssh_next: Mutex::new(None),
            sshing: AtomicBool::new(false),
            #[cfg(test)]
            ssh_inline: AtomicBool::new(false),
            handover: Mutex::new(HandoverSt::default()),
            claims_halted: AtomicBool::new(false),
            handover_restart: AtomicBool::new(false),
            retiring: AtomicBool::new(false),
            retire_not_before: AtomicI64::new(0),
            retire_failures: std::sync::atomic::AtomicU32::new(0),
            #[cfg(test)]
            handover_inline: AtomicBool::new(false),
            #[cfg(test)]
            handover_backoff_test: Mutex::new(None),
        })
    }

    /// 도우미 `ssh` 를 띄울 때인가(§4.9) — 짝지은 워커가 등록을 마친 뒤 한 번, 그 뒤 1시간마다. `--once` ·
    /// 끊는 중 · 끝내는 중은 아니다. 부르면 다음 때를 한 시간 뒤로 민다
    pub fn ssh_due(&self) -> bool {
        let registered = self.pair.as_ref().is_some_and(|p| p.is_registered());
        if !registered || self.h.once || self.finishing() { // mutcheck: rs-once-starts-the-ssh-helper
            return false;
        }
        let now = self.mono();
        let mut next = lock(&self.ssh_next);
        if next.is_some_and(|t| now < t) { // mutcheck: rs-ssh-asked-every-heartbeat
            return false;
        }
        *next = Some(now + helper::SSH_EVERY.as_secs_f64());
        true
    }

    /// heartbeat 가 부른다 — 때가 되면 도우미 `ssh` 를 따로 둔 스레드에서 돌린다. heartbeat · 레인은 기다리지
    /// 않는다(RP140)
    fn maybe_ssh(self: &Arc<Self>) {
        if self.stopping.is_set() || !self.ssh_due() {
            return;
        }
        if self.sshing.swap(true, Ordering::SeqCst) {
            return; // 이미 돈다 — 종류마다 하나
        }
        let me = Arc::clone(self);
        let run = move || {
            me.ssh_now(); // mutcheck: rs-ssh-helper-never-runs
            me.sshing.store(false, Ordering::SeqCst);
        };
        #[cfg(test)]
        if self.ssh_inline.load(Ordering::SeqCst) {
            run();
            return;
        }
        // heartbeat 스레드는 도우미를 기다리지 않는다 — 따로 둔 스레드에서 돈다(RP140)
        if std::thread::Builder::new().name("rcm-worker-ssh".into()).spawn(run).is_err() { // mutcheck: rs-ssh-helper-blocks
            self.sshing.store(false, Ordering::SeqCst);
        }
    }

    /// 도우미 `ssh` 를 한 번 돌린다. 무엇을 보낼지는 도우미(M10 의 함수)가 정한다. 실패는 로그 한 줄이고 한
    /// 시간 뒤 다시 한다
    pub fn ssh_now(&self) {
        let last_ok = self.hb_ok_sent.load(Ordering::SeqCst); // mutcheck: rs-ssh-last-ok-counts-other-requests
        let start = helper::start_message("ssh", self.session_id(), &self.current_server(), &self.h.token, last_ok, None);
        let start = helper::with_int(start, "heartbeat_seconds", self.heartbeat_seconds());
        let start = helper::with_str(start, "name", &lock(&self.name).clone());
        let out = helper::run(&self.h.helper, "ssh", &start, helper::SSH_DEADLINE, &|| self.stopping.is_set());
        if let Some(why) = &out.error {
            self.log(&format!("helper ssh: {why}"));
        } else if out.stopped {
            self.log("helper ssh: ended because the worker is stopping");
        } else if out.killed {
            self.log("helper ssh: did not finish in time — asking again in an hour");
        }
        if let Some(done) = out.lines.iter().rev().find(|l| l.get("type").and_then(Value::as_str) == Some("done")) {
            if !matches!(done.get("ok"), Some(Value::Bool(true))) {
                self.log(&format!("helper ssh: {}", done.get("line").and_then(Value::as_str).unwrap_or("not done")));
            }
        }
    }

    /// 끊기 표식을 본다(§4.8) — heartbeat 가 돌 때마다 파일 stat 하나다. 이 프로세스의 토큰과 맞는 표식만
    /// 본다. `leaving` 이면 토큰 요청을 닫고 박동을 시작하며 멈춘다(새 claim 0, 도는 잡은 메인의 취소와 같은
    /// 길). `left` 면 토큰만 닫고 도는 잡이 끝나기를 기다린다. 한 번 `left` 가 되면 되돌지 않는다
    fn leave_check(self: &Arc<Self>) {
        if self.leave.load(Ordering::SeqCst) == LEAVE_LEFT {
            return;
        }
        let sha = session::sha256_hex(self.h.token.as_bytes());
        let Some(m) = crate::marker::for_token(self.data(), &sha) else { return }; // mutcheck: rs-leave-marker-of-another-token
        let want = match m.state {
            crate::marker::State::Leaving => LEAVE_LEAVING,
            crate::marker::State::Left => LEAVE_LEFT,
        };
        if self.leave.swap(want, Ordering::SeqCst) == want {
            return;
        }
        self.client.close_token();
        if want == LEAVE_LEAVING {
            self.start_leave_beat();
            self.log(&format!("this computer is leaving {} — stopping; it tells it when it answers", m.server));
            self.stopping.set(); // mutcheck: rs-leaving-keeps-claiming
        } else {
            self.log("this worker left its coordinator — waiting for its jobs to end");
        }
    }

    /// 알리미 박동 — `left.lock` 의 mtime 을 5초마다 고친다. 잡을 멈추는 일을 기다리지 않는 스레드다
    fn start_leave_beat(self: &Arc<Self>) {
        *lock(&self.leave_lock) = crate::marker::notifier_lock(self.data());
        let me = Arc::clone(self);
        let _ = std::thread::Builder::new().name("rcm-worker-leave-beat".into()).spawn(move || {
            let mut failed = false;
            loop {
                match crate::marker::beat(me.data()) {
                    Ok(()) => failed = false,
                    Err(e) if !failed => {
                        failed = true;
                        me.log(&format!("cannot update {}: {}", crate::marker::lock_path(me.data()).display(), strerror(&e)));
                    }
                    Err(_) => {}
                }
                if me.leave_halt.wait(crate::marker::BEAT_SECONDS) { // mutcheck: rs-leave-beat-only-once
                    return;
                }
            }
        });
    }

    // ── 메인 교체(M13 PR5, §4.10) ──

    /// heartbeat 에 실을 러너의 진행 — 도우미가 도는 동안만 싣는다
    fn handover_progress(&self) -> Option<Value> {
        let st = lock(&self.handover);
        if st.running { st.progress.clone() } else { None }
    }

    /// A 가 2xx 가 아닌 HTTP 답을 했다 — 도우미가 돌면 `touch` 로 넘겨 러너의 `a_last_seen` 이 움직인다
    fn handover_touch(&self) {
        let mut st = lock(&self.handover);
        if st.running {
            st.touches += 1;
        }
    }

    /// heartbeat 답의 `handover` 부분. 도우미가 돌면 그 줄을 도우미에 넘기고, 아니면 `role == "target"` 인
    /// 제안(아직 끝나지 않은 id)이면 도우미를 띄운다 — 한 번에 하나
    fn handover_heard(self: &Arc<Self>, section: Option<&Value>) {
        let doc = section.filter(|v| matches!(v, Value::Object(_))).cloned();
        let mut st = lock(&self.handover);
        st.section = doc.clone();
        st.answers += 1;
        if st.running || self.pair.is_none() || self.h.once || self.stopping.is_set() {
            return;
        }
        let Some(d) = doc else { return };
        if d.get("role").and_then(Value::as_str) != Some("target") {
            return;
        }
        let Some(id) = d.get("id").and_then(Value::as_str) else { return };
        if st.ended.contains(id) {
            return;
        }
        st.running = true;
        drop(st);
        let me = Arc::clone(self);
        let run = move || me.handover_loop();
        #[cfg(test)]
        if self.handover_inline.load(Ordering::SeqCst) {
            run();
            return;
        }
        if std::thread::Builder::new().name("rcm-worker-handover".into()).spawn(run).is_err() {
            lock(&self.handover).running = false;
        }
    }

    /// 도우미 `handover` 를 돌린다. 도우미가 끝을 말하지 않고 죽으면 5 → 60초 물러서며 다시 띄운다 —
    /// 러너가 `handover-run.json` 으로 이어 간다
    fn handover_loop(self: &Arc<Self>) {
        let mut backoff = helper::HANDOVER_BACKOFF_START;
        loop {
            let (start, answers) = self.handover_start();
            let touched = lock(&self.handover).touches;
            let mut live = HandoverLive { w: Arc::clone(self), sent: answers, touched, end: None, id: None };
            let out = helper::run_live(&self.h.helper, "handover", &start, helper::HANDOVER_DEADLINE, &|| self.stopping.is_set(), &mut live);
            lock(&self.handover).progress = None; // mutcheck: rs-handover-key-without-a-runner
            if let Some(why) = &out.error {
                self.log(&format!("helper handover: {why}"));
            }
            if let Some(how) = live.end.take() {
                // 끝났다 — 같은 제안을 다시 띄우지 않는다
                let offered = start.get("handover").and_then(|h| h.get("id")).and_then(Value::as_str).map(str::to_string);
                if let Some(id) = live.id.take().or(offered) {
                    lock(&self.handover).ended.insert(id);
                }
                self.handover_ended(&how);
                break;
            }
            if self.stopping.is_set() {
                break;
            }
            if !self.handover_wanted() { // mutcheck: rs-handover-runner-not-restarted
                // 다시 띄울 까닭이 없다 — 끝 없이 죽은 도우미가 새 claim 을 막은 채로 두지 않는다
                self.claims_halted.store(false, Ordering::SeqCst); // mutcheck: rs-handover-gave-up-keeps-halted
                self.log("helper handover: ended without finishing and nothing is left to continue — gave up");
                break;
            }
            let wait = self.handover_backoff(backoff);
            self.log(&format!("helper handover: ended without finishing — starting it again in {}s", wait as i64));
            if self.stopping.wait(wait) {
                break;
            }
            backoff = (backoff * 2.0).min(helper::HANDOVER_BACKOFF_MAX);
        }
        lock(&self.handover).running = false;
    }

    fn handover_backoff(&self, backoff: f64) -> f64 {
        #[cfg(test)]
        if let Some(s) = *lock(&self.handover_backoff_test) {
            return s;
        }
        backoff
    }

    /// 도우미의 시작 메시지와 그 시점의 답 번호
    fn handover_start(&self) -> (Value, u64) {
        let running = self.st().running.len() as i64;
        let last_ok = self.hb_ok_sent.load(Ordering::SeqCst);
        let (section, answers) = {
            let st = lock(&self.handover);
            (st.section.clone(), st.answers)
        };
        let start = helper::start_message("handover", self.session_id(), &self.current_server(), &self.h.token, last_ok, None);
        let start = helper::with_int(start, "heartbeat_seconds", self.heartbeat_seconds());
        let start = helper::with_int(start, "running", running);
        (helper::with_value(start, "handover", section.unwrap_or(Value::Null)), answers)
    }

    /// 다시 띄울 까닭이 있나 — 러너의 파일이 남았거나 아직 끝나지 않은 제안이 있다
    fn handover_wanted(&self) -> bool {
        if std::fs::symlink_metadata(self.data().join("handover-run.json")).is_ok() {
            return true;
        }
        let st = lock(&self.handover);
        st.section.as_ref().is_some_and(|d| {
            d.get("role").and_then(Value::as_str) == Some("target") && d.get("id").and_then(Value::as_str).is_some_and(|id| !st.ended.contains(id))
        })
    }

    /// 도우미가 말한 끝(`stay` · `restart` · `placed`)을 받는다
    fn handover_ended(&self, how: &str) {
        match how {
            "restart" => { // mutcheck: rs-handover-refusal-restarts
                self.log("handover: rolled back — waiting for the running jobs, then restarting");
                self.handover_restart.store(true, Ordering::SeqCst);
                while !self.st().running.is_empty() {
                    if self.stopping.wait(0.2) {
                        return;
                    }
                }
                self.stopping.set();
            }
            "placed" => self.log("handover: the new coordinator is live here — waiting for this service to be stopped"),
            _ => {
                self.claims_halted.store(false, Ordering::SeqCst);
                self.log("handover: ended without a move — carrying on");
            }
        }
    }

    /// 등록에 성공해 heartbeat 가 2xx 를 받은 뒤 `retired-server.json` 이 있으면 도우미 `retired` 를 따로 둔
    /// 스레드에서 한 번 돌린다 — 이 워커가 옛 메인의 것이고 등록 성공이 증명이다. 그 앞에서는 부르지 않는다(M9 §4.5 13)
    fn maybe_retired(self: &Arc<Self>) {
        if self.pair.is_none() || self.h.once || self.stopping.is_set() {
            return;
        }
        if std::fs::symlink_metadata(self.data().join("retired-server.json")).is_err() {
            return;
        }
        if (self.epoch() as i64) < self.retire_not_before.load(Ordering::SeqCst) {
            return;
        }
        if self.retiring.swap(true, Ordering::SeqCst) {
            return;
        }
        let me = Arc::clone(self);
        let run = move || {
            let last_ok = me.hb_ok_sent.load(Ordering::SeqCst);
            let start = helper::start_message("retired", me.session_id(), &me.current_server(), &me.h.token, last_ok, None);
            let out = helper::run(&me.h.helper, "retired", &start, helper::RETIRED_DEADLINE, &|| me.stopping.is_set());
            let mut failed = false;
            if let Some(why) = &out.error {
                me.log(&format!("helper retired: {why}"));
                failed = true;
            } else if out.killed && !out.stopped {
                me.log("helper retired: did not finish in time — asking again in a minute");
                failed = true;
            }
            match out.lines.iter().rev().find(|l| l.get("type").and_then(Value::as_str) == Some("done")) {
                Some(done) if matches!(done.get("ok"), Some(Value::Bool(true))) => {}
                Some(done) => {
                    me.log(&format!("helper retired: {}", done.get("line").and_then(Value::as_str).unwrap_or("not done")));
                    failed = true;
                }
                None => failed = true,
            }
            if !failed {
                me.retire_failures.store(0, Ordering::SeqCst);
            }
            if failed && !out.stopped && !me.stopping.is_set() {
                // 지우지 못했다 — 성공으로 치지 않는다. 1분 뒤 다음 heartbeat 가 다시 묻는다
                let failures = me.retire_failures.fetch_add(1, Ordering::SeqCst) + 1;
                me.retire_not_before.store(me.epoch() as i64 + helper::retired_wait(failures), Ordering::SeqCst);
                me.retiring.store(false, Ordering::SeqCst); // mutcheck: rs-retired-failure-never-retried
            }
        };
        #[cfg(test)]
        if self.handover_inline.load(Ordering::SeqCst) {
            run();
            return;
        }
        if std::thread::Builder::new().name("rcm-worker-retired".into()).spawn(run).is_err() {
            self.retiring.store(false, Ordering::SeqCst);
        }
    }

    /// 지금 붙은 서버(옮겼으면 옮긴 곳)
    pub fn current_server(&self) -> String {
        self.client.server_now()
    }

    /// 도우미 `discover` 를 띄울 때인가(§4.7). 짝지은 워커이고 연결 실패가 이어서 5번(그 뒤 5번마다)이며
    /// 고정 루프백 주소가 아닐 때다. 부르면 다음 차례를 5 더 뒤로 민다
    pub fn discover_due(&self) -> bool {
        // `--once` 는 도우미를 띄우지 않는다(§4.6)
        if self.pair.is_none() || self.h.once { // mutcheck: rs-once-starts-the-helper
            return false;
        }
        let streak = self.client.lost_streak();
        if streak == 0 {
            self.discover_next.store(DISCOVER_AFTER, Ordering::SeqCst);
            return false;
        }
        let next = self.discover_next.load(Ordering::SeqCst);
        if streak < next { // mutcheck: rs-discover-never
            return false;
        }
        let fixed = configured_server(&self.h).trim() != "auto";
        if fixed && client::is_loopback(&self.current_server()) {
            return false;
        }
        self.discover_next.store((streak / DISCOVER_AFTER + 1) * DISCOVER_AFTER, Ordering::SeqCst); // mutcheck: rs-discover-at-every-failure
        true
    }

    /// heartbeat 가 부른다 — 때가 되면 도우미 `discover` 를 따로 둔 스레드에서 돌린다. heartbeat · 레인은
    /// 도우미를 기다리지 않는다(§4.6)
    fn maybe_discover(self: &Arc<Self>) {
        if self.stopping.is_set() || !self.discover_due() {
            return;
        }
        if self.discovering.swap(true, Ordering::SeqCst) {
            return; // 이미 돈다 — 종류마다 하나
        }
        let me = Arc::clone(self);
        let run = move || {
            // `discover_now` 가 패닉해도 `discovering` 이 영영 켜져 있지 않게 떨어질 때 놓는다
            let _release = ReleaseOnDrop(Arc::clone(&me));
            me.discover_now();
        };
        #[cfg(test)]
        if self.discover_inline.load(Ordering::SeqCst) {
            run();
            return;
        }
        // mutcheck: rs-helper-waited-in-the-heartbeat
        if std::thread::Builder::new().name("rcm-worker-discover".into()).spawn(run).is_err() {
            self.discovering.store(false, Ordering::SeqCst);
        }
    }

    /// 도우미 `discover` 로 후보를 받아 앞 8개에 hello 를 보내고 정확히 하나가 통과하면 옮긴다(M5t-c 310)
    pub fn discover_now(self: &Arc<Self>) {
        let (Some(pair), Some(gate)) = (&self.pair, &self.client.gate) else { return };
        let cur = self.current_server();
        let auto = configured_server(&self.h).trim() == "auto";
        self.log(&format!("server unreachable at {} — looking for it on the network", crate::pairing::redact_userinfo(&cur)));
        let last_ok = self.ok_at().map_or(0, |(wall, _)| wall as i64);
        let start = helper::start_message("discover", self.session_id(), &cur, &self.h.token, last_ok, None);
        let out = helper::run(&self.h.helper, "discover", &start, helper::DISCOVER_DEADLINE, &|| self.stopping.is_set());
        if let Some(why) = &out.error {
            self.log(&format!("helper discover: {why}"));
            return;
        }
        let Some(urls) = helper::found_urls(&out.lines) else {
            self.log("helper discover: no answer");
            return;
        };
        let mut candidates: Vec<String> = Vec::new();
        for u in urls {
            if !client::server_url_ok(&u) {
                continue;
            }
            let u = u.trim_end_matches('/').to_string();
            if !candidates.iter().any(|c| client::same_server(c, &u)) {
                candidates.push(u);
            }
        }
        candidates.truncate(gate::DISCOVERY_MAX); // mutcheck: rs-discovery-candidates-unbounded
        let proved: Vec<String> = candidates.into_iter().filter(|u| gate.hello_at(u).verdict == HelloVerdict::Ok).collect(); // mutcheck: rs-discover-moves-without-proof
        match proved.len() {
            0 => pair.discovery_failed(false, auto),
            1 => { // mutcheck: rs-discover-picks-the-first-of-two
                if client::same_server(&proved[0], &cur) {
                    return; // 지금 붙은 곳이 다시 답한다 — 옮길 것이 없다
                }
                if self.move_in_process(&proved[0]) {
                    self.reregister("server moved");
                }
            }
            _ => pair.discovery_failed(true, auto),
        }
    }

    /// 짝지은 워커가 프로세스 안에서 서버를 옮긴다(M13 PR3, 결정 689) — pid · 세션 · 도는 잡은 그대로다.
    /// 부르는 쪽이 `to` 가 같은 신원을 증명했음을 이미 확인했다. 파일(`server-moved.json`)을 쓰고 관문의 대상을
    /// 바꾼다. 다음 토큰 요청이 새 서버에 hello 하고, 부르는 쪽이 다시 등록한다
    fn move_in_process(&self, to: &str) -> bool {
        let (Some(pair), Some(gate)) = (&self.pair, &self.client.gate) else { return false };
        let from = self.current_server();
        if client::same_server(to, &from) {
            return false;
        }
        self.log(&format!("server moved: {} → {to}", crate::pairing::redact_userinfo(&from)));
        if !self.moved_skipped { // mutcheck: rs-inprocess-move-writes-no-file
            if let Err(e) = write_server_moved(&self.h, to, self.epoch()) {
                self.log(&format!("cannot remember the move in {}: {}", self.h.data_dir.join(MOVED_FILE).display(), strerror(&e)));
            }
        }
        if let Err(e) = gate.retarget(to) {
            self.log(&format!("cannot follow the coordinator to {to}: {e}"));
            return false;
        }
        pair.moved();
        self.client.reset_lost();
        self.discover_next.store(DISCOVER_AFTER, Ordering::SeqCst);
        self.chain_said.store(false, Ordering::SeqCst);
        true
    }

    /// 짝지은 워커의 기동 거절. Ok(true) 면 기다렸으니 같은 요청을 다시, Ok(false) 면 오늘의 처리, Err 면 끝
    fn pair_start(&self, e: &ClientError, registering: bool) -> Result<bool, Exit> {
        let Some(p) = &self.pair else { return Ok(false) };
        if e.is_gate_closed() {
            return Err(Exit::new(0, ""));
        }
        let secs = match p.refused_at_start(e, registering) {
            StartAct::Wait(s) => s,
            StartAct::End { .. } => return Err(Exit::new(0, "")),
            StartAct::Today => match p.hello_wait(e) {
                Some(s) => s,
                None => return Ok(false),
            },
        };
        if self.stopping.wait(secs) {
            return Err(Exit::new(0, "stopped before registering"));
        }
        Ok(true)
    }

    /// 새 claim 도 토큰 요청도 하지 않는 때 — 짝지은 워커의 검증된 401(J6 · J7 · J9)이거나 끊기 표식을 본 뒤
    fn finishing(&self) -> bool {
        self.leave.load(Ordering::SeqCst) != LEAVE_NONE || self.pair.as_ref().is_some_and(|p| p.finishing().is_some())
    }

    pub fn session_id(&self) -> &str {
        &self.client.session_id
    }

    /// 호스트 사실 아홉 키(Python `host_facts`) — `python` 은 앞단이 잰 값(결정 375)
    pub fn host_facts(&self) -> Value {
        self.facts.get_or_init(|| host::host_facts(self.h.python.as_deref())).clone()
    }

    /// 명세를 받아 재고 보낸다(Python `measure_and_report`). 레인이 뜨기 전 · 세대가 바뀌었을 때
    pub fn measure_and_report(&self) -> bool {
        let name = lock(&self.name).clone();
        let key = host::host_key_from(host::hardware_id().as_deref(), &name); // mutcheck: rs-host-key-falls-back-on-a-mac
        let env = probe::process_env(); // mutcheck: rs-caps-measured-without-home
        let log = |l: &str| self.log(l);
        // M7: 보고의 `repos` — 이 워커 설정의 `[[repos]]` 이름들(URL · 토큰은 선을 타지 않는다)
        let repos: Vec<String> = self.h.repos.iter().map(|r| r.name.clone()).collect();
        self.reporter.measure_and_report(probe::Inputs {
            client: &self.client,
            env: &env,
            host_key: &key,
            accept_any: self.h.accept_any,
            repos: &repos,
            host: self.host_facts(),
            mono: self.mono(),
            log: &log,
        })
    }

    /// heartbeat 스레드에서 재지 않는다 — 프로브 묶음이 `worker_timeout_seconds` 를 넘으면 서버가
    /// 이 워커를 down 으로 본다. 따로 띄우고, 재는 중이면 겹치지 않는다
    fn measure_later(self: &Arc<Self>) {
        let me = Arc::clone(self);
        let _ = std::thread::Builder::new().name("rcm-worker-measure".into()).spawn(move || {
            let ran = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| me.measure_and_report()));
            if ran.is_err() {
                me.log(&format!("capabilities: {PANIC_CLASS}"));
            }
        });
    }

    /// 낡지 않은 마지막 표본(없으면 None — 키째 안 보낸다)
    fn host_sample(&self) -> Option<Value> {
        let sampler = lock(&self.sampler).clone()?;
        sampler.heartbeat_doc(self.epoch())
    }

    fn start_sampler(self: &Arc<Self>) {
        if !self.sample_host.load(Ordering::SeqCst) {
            return;
        }
        let sampler = Sampler::new(self.h.host.clone(), self.h.data_dir.clone());
        let stop = Arc::clone(self);
        let clock = Arc::clone(self);
        let started = sampler.start(Arc::new(move |d| stop.stopping.wait(d)), Arc::new(move || clock.epoch()));
        if started.is_ok() {
            *lock(&self.sampler) = Some(sampler);
        }
    }

    fn st(&self) -> StGuard<'_> {
        StGuard {
            g: lock(&self.st),
            #[cfg(test)]
            w: self,
        }
    }

    fn data(&self) -> &Path {
        &self.h.data_dir
    }

    /// 시험 빌드에서만: `at` 이 걸어 둔 자리면 panic 한다(걸어 둔 항목 하나를 쓴다) — 잡 고리 ·
    /// 레인 고리 · heartbeat · 감시 고리의 panic 이 잡을 `running` 에 남기지 않고 고리를 조용히 죽이지
    /// 않는지 보는 자리(P3 1라운드 #1 · #3, P6 G1 · L1)
    #[cfg(test)]
    fn fault(&self, at: &str) {
        let hit = {
            let mut g = lock(&self.fault_at);
            g.iter().position(|f| *f == at).map(|i| g.remove(i))
        };
        if hit.is_some() {
            panic!("test fault at {at}");
        }
    }

    #[cfg(not(test))]
    #[inline(always)]
    fn fault(&self, _at: &str) {}

    /// 시험 빌드에서만: 이 스레드가 `at` 에 닿았다고 적는다. finish 를 보내는 것은 보내는 스레드고
    /// 잡을 heartbeat 목록에 두는 것은 레인 스레드다 — 시험은 서버가 본 것만으로 레인의 자리를 알 수
    /// 없다(triage-1 #1, 4506 번 잡)
    #[cfg(test)]
    fn reach(&self, at: &'static str) {
        lock(&self.reached).push(at);
    }

    #[cfg(not(test))]
    #[inline(always)]
    fn reach(&self, _at: &'static str) {}

    /// `[0, 1)` 의 난수(xorshift). 지터(`backoff`)와 첫 claim 흩기(`first_claim_delay`)가 나눠 쓴다
    fn rand01(&self) -> f64 {
        let mut x = lock(&self.rand);
        *x ^= *x << 13;
        *x ^= *x >> 7;
        *x ^= *x << 17;
        (*x >> 11) as f64 / (1u64 << 53) as f64
    }

    /// `[base, 2 × base)` 의 대기 — 빈 204 를 받은 레인들이 같은 격자에 묶이지 않게(M5f §15-C4)
    fn backoff(&self, base: f64) -> f64 {
        base + self.rand01() * base // mutcheck: rs-claim-backoff-no-jitter
    }

    fn heartbeat_seconds(&self) -> i64 {
        self.st().heartbeat_seconds
    }

    fn floor(&self) -> i64 {
        let st = self.st();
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
        self.retiring.store(false, Ordering::SeqCst); // 새 등록마다 옛 서버의 정리를 한 번 다시 물을 수 있다
        let int = |k: &str, d: i64| out.get(k).and_then(Value::as_py_int).filter(|n| *n != 0).map(|n| n as i64).unwrap_or(d);
        {
            let mut st = self.st();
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

    /// 도는 중의 재등록(같은 세션 id — 멱등, 결정 260). 버전 409 면 `Err` 의 둘째 값이 서버 버전이다 —
    /// 따라가는 워커의 레인은 그 값으로 드레인한다(④, Python `WorkerFollow`)
    fn register_running(&self) -> Result<(), (Exit, Option<String>)> {
        loop {
            if self.finishing() {
                return Err((Exit::new(EXIT_FINISHING, ""), None));
            }
            let sent = (self.epoch(), self.mono());
            let name = lock(&self.name).clone();
            let host = Some(self.host_facts()); // mutcheck: rs-reregister-without-host-facts
            match self.client.register(&self.h.pool, self.h.lanes, Some(&name), crate::VERSION, host, &[], &[]) {
                Ok(out) => {
                    if let Some(p) = &self.pair {
                        p.registered();
                    }
                    self.mark_ok(sent.0, sent.1);
                    self.reporter.forget_generation();
                    self.apply_register(&out);
                    return Ok(());
                }
                Err(e) => {
                    if client::waits_for_handover(&e) {
                        if handover_line_due() {
                            self.log(HANDOVER_WAIT_LINE);
                        }
                        if self.stopping.wait(register_retry().as_secs_f64()) {
                            return Err((Exit::new(0, "stopped before registering"), None));
                        }
                        continue;
                    }
                    if let Some(to) = client::moved_target(&e) {
                        if self.pair.is_some() {
                            if self.note_moved_running(&to) {
                                continue; // 새 서버에 등록한다(관문이 hello 부터)
                            }
                            if self.stopping.wait(5.0) {
                                return Err((Exit::new(0, "stopped before registering"), None));
                            }
                            continue; // 옮기지 못했다 — 같은 답이면 5초 뒤 다시 본다
                        }
                        self.note_moved(&to);
                        return Ok(()); // 레인은 드레인 중이라 다시 claim 하지 않고 멈춰 선다
                    }
                    match self.pair_start(&e, true) {
                        Ok(true) => continue,
                        Ok(false) => {}
                        Err(x) if x.code == 0 && x.message.is_empty() => return Err((Exit::new(EXIT_FINISHING, ""), None)),
                        Err(x) => return Err((x, None)),
                    }
                    if e.status == 409 && e.code() == Some("session_fenced") {
                        return Err((Exit::new(0, FENCED), None));
                    }
                    if e.status == 409 && e.code() == Some("protocol_required") {
                        return Err((Exit::new(EXIT_PROTOCOL, e.message), None));
                    }
                    if e.status == 403 {
                        return Err((Exit::new(2, format!("{} (rcm token add NAME --worker on the server)", e.message)), None));
                    }
                    if e.status == 401 {
                        return Err((Exit::new(2, format!("{} — set RCM_WORKER_TOKEN", e.message)), None));
                    }
                    if e.status == 409 {
                        let mut quiet = |_: &str| {};
                        let version = follow_version(&e, &mut quiet);
                        let tail = self.h.follow_tail.as_deref().filter(|t| !t.is_empty() && version.is_some());
                        let exit = Exit::new(2, match tail {
                            Some(t) => format!("{} · {t}", e.message),
                            None => e.message,
                        });
                        return Err((exit, version));
                    }
                    if e.status != 0 {
                        return Err((Exit::new(2, e.message), None));
                    }
                    self.log(&format!("register: {} — retrying in {}s", e.message, REGISTER_RETRY.as_secs()));
                    if self.stopping.wait(register_retry().as_secs_f64()) {
                        return Err((Exit::new(0, "stopped before registering"), None));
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
        let sample = self.host_sample(); // mutcheck: rs-heartbeat-without-host-sample
        let (tx, rx) = std::sync::mpsc::channel();
        let me = Arc::clone(self);
        let carried = self.handover_progress(); // mutcheck: rs-handover-progress-dropped
        let spawned = std::thread::Builder::new().name("rcm-worker-heartbeat-call".into()).spawn(move || {
            let held = Inflight(&me.hb);
            me.fault("hb_call");
            let out = me.client.heartbeat_with(&jobs, sample, seq, settled, carried);
            if out.is_ok() {
                me.mark_ok(sent.0, sent.1);
            }
            drop(held);
            let _ = tx.send(out);
        });
        if spawned.is_err() {
            lock(&self.hb).inflight -= 1;
            return Err(Some(ClientError::plain(0, "cannot start a thread", Value::Object(Vec::new()))));
        }
        let deadline = *lock(&self.hb_deadline);
        match rx.recv_timeout(deadline) { // mutcheck: rs-heartbeat-no-deadline
            Ok(Ok(v)) => Ok(v),
            Ok(Err(e)) => Err(Some(e)),
            // 도우미가 panic 했다 — Python 은 도우미의 예외를 부른 쪽에서 다시 올린다. 그 회차를 끝내는
            // 것은 heartbeat 고리의 catch_unwind 다(「heartbeat: panic」)
            Err(std::sync::mpsc::RecvTimeoutError::Disconnected) => {
                std::panic::resume_unwind(Box::new("the heartbeat helper panicked"))
            }
            Err(_) => Err(Some(ClientError::plain(
                0,
                format!("no answer in {}s", watchdog::HEARTBEAT_DEADLINE_SECONDS),
                Value::Object(Vec::new()),
            ))),
        }
    }

    pub fn heartbeat_once(self: &Arc<Self>) -> bool {
        self.fault("heartbeat");
        self.leave_check();
        if self.leave.load(Ordering::SeqCst) != LEAVE_NONE {
            return false; // 끊는 중이면 heartbeat 도 토큰 요청이다 — 보내지 않는다
        }
        self.maybe_discover();
        if self.pair.as_ref().is_some_and(|p| p.held_for("heartbeat") > 0.0) {
            return false; // J6′ · J12′ 의 물러섬 — hello 도 요청도 보내지 않는다
        }
        self.maybe_ssh();
        let sent_at = self.epoch();
        // 순번 · 목록 · 「끝난 claim 까지」는 한 잠금 구간에서 함께 찍는다(결정 339-a)
        let (seq, jobs, settled) = {
            let mut st = self.st();
            st.hb_seq += 1;
            (st.hb_seq, st.running.keys().copied().collect::<Vec<_>>(), st.claims_settled())
        };
        let out = match self.heartbeat_call(jobs, seq, settled) {
            Ok(out) => out,
            Err(None) => return false,
            Err(Some(e)) => {
                if e.status != 0 {
                    self.handover_touch(); // mutcheck: rs-handover-touch-not-forwarded
                }
                if let Some(to) = client::moved_target(&e) { // mutcheck: rs-m9-retired-not-followed
                    // 짝지은 워커는 프로세스 안에서 옮기고 다시 등록한다. 짝짓지 않은 워커는 드레인을 시작하고
                    // 도는 잡을 끝낸 뒤 앞단이 새 메인으로 다시 시작한다
                    if self.note_moved_running(&to) {
                        self.reregister("server moved");
                    }
                    return false;
                }
                if self.pair.as_ref().is_some_and(|p| p.refused_running(&e, Some("heartbeat"))) {
                    return false;
                }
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
        if let Some(p) = &self.pair {
            p.answered("heartbeat");
        }
        self.hb_ok_sent.store(sent_at as i64, Ordering::SeqCst); // mutcheck: rs-ssh-last-ok-never-set
        self.handover_heard(out.get("handover")); // mutcheck: rs-handover-offer-ignored
        self.maybe_retired(); // mutcheck: rs-retired-cleanup-never-asked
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
            self.st().timeout_seconds = t as i64;
        }
        // 서버가 닫은 잡을 먼저 안다(W4) — 이미 기록된 finish 를 다시 보내지 않게
        self.apply_closed_jobs(out.get("closed_jobs")); // mutcheck: rs-closed-jobs-ignored
        // 서버 버전이 바뀌었으면 드레인한다(③). heartbeat 스레드는 보고를 다시 보내지 않는다
        self.drain.heard(out.get("server_version"), crate::VERSION, self.epoch(), &|l| self.log(l));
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
        let mut st = self.st();
        // 늦게 온 응답이 새 취소를 지우지 않게 — 이미 적용한 것보다 큰 seq 의 응답만(결정 339-a)
        if seq > st.hb_applied { // mutcheck: rs-stale-hb-response-applied
            st.hb_applied = seq;
            st.cancel_requested = cancel;
            st.paused = paused; // mutcheck: rs-stale-hb-paused-applied
        }
        drop(st);
        // 서버가 설정을 다시 읽었거나(세대) 다시 잴 때가 됐다 — 명세부터 다시 받는다(M5n §4.2)
        if self.reporter.due(out.get("generation"), self.mono()) { // mutcheck: rs-generation-change-not-measured
            self.measure_later();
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
            let st = self.st();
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
            self.heartbeat_guarded();
        }
    }

    /// heartbeat 한 회차. 그 안의 panic 은 한 줄을 남기고 고리를 죽이지 않는다 — Python
    /// `_heartbeat_loop` 의 `except Exception` 과 같다(P6 G1). 고리가 죽으면 워커는 claim 하고 잡을
    /// 돌리는데 서버는 heartbeat 를 못 받아 그 잡을 lost 로 닫는다
    fn heartbeat_guarded(self: &Arc<Self>) {
        let ran = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| self.heartbeat_once())); // mutcheck: rs-heartbeat-panic-ends-the-loop
        if ran.is_err() {
            self.log(&format!("heartbeat: {PANIC_CLASS}"));
        }
    }

    // ── 감시(W3) ──

    pub fn watchdog_tick(&self) {
        self.fault("watchdog");
        let ok = self.ok_at();
        let floor = self.floor();
        let observers: Vec<Arc<Observed>> = self.st().observers.values().cloned().collect();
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
        while !self.stopping.wait(watchdog::WATCHDOG_TICK_SECONDS) { // mutcheck: rs-self-stop-in-heartbeat-loop
            // 틱 하나의 panic 은 한 줄을 남기고 감시를 죽이지 않는다 — Python `_watchdog_loop` 와 같다
            // (P6 G1). 감시가 죽으면 서버와 끊긴 표식 잡이 스스로 멈추지 않는다
            let ticked = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| self.watchdog_tick())); // mutcheck: rs-watchdog-panic-ends-the-loop
            if ticked.is_err() {
                self.log(&format!("watchdog: {PANIC_CLASS}"));
            }
        }
    }

    // ── 레인 ──

    fn lane_held(&self, lane: u32) -> bool {
        let mut st = self.st();
        let Some(sender) = st.lane_queues.get(&lane).cloned() else { return false };
        if st.running.get(&sender.job_id) == Some(&lane) {
            return true;
        }
        st.lane_queues.remove(&lane);
        false
    }

    /// 레인 스레드의 몸통. 잡 바깥(레인 고리)의 panic 은 레인을 조용히 죽이지 않는다: 한 줄을 남기고
    /// 워커를 종료 1 로 멈춘다(P3 1라운드 #3). 레인 하나가 빠진 채 도는 워커는 서버가 아는 레인 수만큼
    /// claim 하지 못한다. 감독자(launchd `SuccessfulExit = false` · systemd `Restart=on-failure`)가
    /// 다시 띄우면 레인이 돌아온다
    fn lane_main(self: &Arc<Self>, lane: u32) {
        let ran = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| self.lane_loop(lane)));
        if ran.is_err() { // mutcheck: rs-lane-panic-exits-0
            self.lane_died(lane);
        }
    }

    fn lane_died(&self, lane: u32) {
        self.log(&format!("lane {lane}: panic outside a job — stopping the worker (exit {EXIT_LANE_PANIC})"));
        let _ = self.exit_code.compare_exchange(0, EXIT_LANE_PANIC, Ordering::SeqCst, Ordering::SeqCst);
        self.stopping.set();
    }

    fn lane_loop(self: &Arc<Self>, lane: u32) {
        // 흩기는 고리 앞이다 — 드레인 · 열린 큐 · `paused` 검사는 대기 뒤 첫 바퀴에서 그대로 돌고,
        // 일시정지 중에 뜬 레인도 흩어진 위상을 지닌다(결정 436). 대기는 정지로 끊긴다
        let delay = first_claim_delay(lane, self.rand01());
        if delay > 0.0 {
            self.reach("first_claim_wait");
            if self.stopping.wait(delay) { // mutcheck: rs-first-claim-wait-not-interruptible
                return;
            }
        }
        while !self.stopping.is_set() {
            self.fault("lane");
            if self.finishing() {
                break; // 끝내는 중 — 새 claim 0. 도는 잡은 이 레인이 이미 끝냈다
            }
            if self.claims_halted.load(Ordering::SeqCst) {
                // 메인 교체 — 새 claim 0, 도는 잡은 이 레인이 이미 끝냈다. 되돌림이면 곧 멈춘다
                if self.stopping.wait(1.0) {
                    break;
                }
                continue;
            }
            if self.drain.lane_waits(lane) { // mutcheck: rs-m5q-worker-lane-claims-while-draining
                // 드레인 중 — claim 하지 않고 기다린다. 받은 잡은 이미 끝내고 보고했다(§3.3 의 2)
                self.reach("drain_wait");
                self.stopping.wait(drain::DRAIN_WAIT_SECONDS);
                continue;
            }
            if self.lane_held(lane) { // mutcheck: rs-lane-claims-over-its-open-queue
                self.stopping.wait(1.0);
                continue;
            }
            if self.st().paused {
                if self.stopping.wait(1.0) {
                    break;
                }
                continue;
            }
            let asked_at = self.mono();
            let (claim_seq, wait) = {
                let mut st = self.st();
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
                let mut st = self.st(); // mutcheck: rs-claim-settled-before-running
                if let Ok(Some(c)) = &got {
                    // 음수 id 는 `spec_from_claim` 이 「잡 id 없음」으로 버린다 — 넣으면 빼는 쪽이 없다
                    // (P3 1라운드 #7). 0 이상만 u64 로 바꾼다
                    if let Some(id) = c.get("job").and_then(claim_job_id) { // mutcheck: rs-negative-claim-id-kept
                        st.running.insert(id, lane);
                    }
                }
                st.open_claims.remove(&claim_seq); // mutcheck: rs-lost-claim-never-settled
            }
            let claimed = match got {
                Ok(c) => {
                    self.mark_ok(sent.0, sent.1);
                    if let Some(p) = &self.pair {
                        p.answered(&format!("claim {lane}"));
                    }
                    c
                }
                Err(e) => {
                    if let Some(to) = client::moved_target(&e) {
                        if self.note_moved_running(&to) {
                            continue; // 다음 claim 이 새 서버로 간다 — 등록이 없으면 아래의 409 가 다시 등록한다
                        }
                        if self.pair.is_some() && self.stopping.wait(5.0) {
                            break;
                        }
                        continue;
                    }
                    if let Some(p) = &self.pair {
                        let kind = format!("claim {lane}");
                        if p.refused_running(&e, Some(&kind)) {
                            // J6′ · J12′ 면 등록 재시도 물러섬(5 → 60초), 그 밖은 오늘의 2~4초
                            self.stopping.wait(p.held_for(&kind).max(self.backoff(RETRY_WAIT_SECONDS)));
                            continue;
                        }
                    }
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
                        if let Err((x, follow)) = done {
                            if x.code == EXIT_FINISHING {
                                break; // 검증된 J6 · J7 · J9 — 끝내는 중(새 claim 0)
                            }
                            if let Some(version) = follow.filter(|_| self.h.following) { // mutcheck: rs-lane-409-ends-a-following-worker
                                // ④ — 다른 레인의 잡을 잃지 않고 드레인한다(M5q §3.2)
                                self.drain.from_lane(lane, &version, &|l| self.log(l));
                                continue;
                            }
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
                // run_claimed 가 제 잡을 닫는다. 여기 닿는 것은 보고 큐 전(claim 답 읽기)의 panic 이다
                self.log(&format!("lane {lane}: panic in the job loop"));
                if let Some(id) = claimed.get("job").and_then(claim_job_id) {
                    if !self.st().senders.contains_key(&id) { // mutcheck: rs-pre-queue-panic-stays-running
                        self.forget_job(id);
                    }
                }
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
        let job_id = claim_job_id(job)?;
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
        self.fault("claim");
        let Some(spec) = self.spec_from_claim(claimed) else {
            self.log(&format!("lane {lane}: claim answer without a job id — ignoring"));
            return;
        };
        let job_id = spec.job_id as u64;
        self.st().running.insert(job_id, lane);
        self.log(&format!("lane {lane}: claimed #{job_id} {}", spec.preset_name));
        // 잡을 닫는 길이 claim 답을 읽는다(git_ref 의 저장소 · sha, 산출물 정책). 어떻게 끝나든 뺀다
        lock(&self.claims).insert(job_id, claimed.clone());
        struct Forget<'a>(&'a Mutex<HashMap<u64, Value>>, u64);
        impl Drop for Forget<'_> {
            fn drop(&mut self) {
                lock(self.0).remove(&self.1);
            }
        }
        let _claim = Forget(&self.claims, job_id);
        // 잡 하나의 panic 이 그 잡을 `running` 에 남기지 않는다 — Python `run_claimed` 의 바깥
        // except 와 같은 결과다(P3 1라운드 #1). 레인은 다음 claim 으로 간다
        let opened = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| self.open_job(job_id, &spec)));
        let observer = match opened {
            Ok(o) => o,
            Err(_) => {
                // 보고 큐도 관찰자도 아직 없다 — 닫을 길이 없으니 heartbeat 에서 뺀다(서버가 닫는다)
                self.log(&format!("lane {lane}: #{job_id} worker error: {PANIC_CLASS}"));
                self.forget_job(job_id);
                return;
            }
        };
        let ran = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| self.run_one(lane, &spec, &observer)));
        if ran.is_err() { // mutcheck: rs-job-panic-leaves-job-running
            // 닫는 길 자체(머리말 · finish · 결과 보내기)의 panic 도 잡을 running 에 남기지 않는다.
            // 보내는 스레드가 이미 있어 레인 고리의 「큐 전 panic」 갈래가 빼지 않는다(P6 L1)
            let closed = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| self.job_panicked(lane, &spec, &observer)));
            if closed.is_err() { // mutcheck: rs-panic-while-closing-stays-running
                // heartbeat 에 영영 남기지 않는다(서버가 빠진 잡을 닫는다)
                self.log(&format!("lane {lane}: #{job_id} panic while closing it — dropping it from the heartbeat"));
                self.forget_job(job_id);
            }
        }
    }

    /// 잡의 보고 큐 · 보내는 스레드 · 관찰자
    fn open_job(self: &Arc<Self>, job_id: u64, spec: &RunSpec) -> Arc<Observed> {
        self.fault("open");
        let notes = self.notes();
        let n2 = notes.clone();
        let outbox = Arc::new(
            JobOutbox::new(self.job_dir(job_id))
                .with_log(Box::new(move |l: &str| notes.log(l)))
                .with_dir_error(Box::new(move |e: &std::io::Error| n2.dir_not_synced(e))),
        );
        let proc: Arc<dyn Proc> = Arc::clone(self) as Arc<dyn Proc>;
        let sender = JobSender::new(proc, job_id, outbox.clone(), self.client.clone(), None, false);
        self.st().senders.insert(job_id, sender.clone());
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
            ran: Mutex::new(None),
            last_wake: Mutex::new(self.mono()),
        });
        self.st().observers.insert(job_id, observer.clone());
        observer
    }

    /// 잡 고리의 panic(P3 1라운드 #1). 완료를 이미 큐에 적었으면 그 큐가 끝내며 heartbeat 에서
    /// 뺀다. 아니면 Python 의 바깥 except 처럼 닫는다: 러너가 결과를 냈으면 그 결과를, 없으면
    /// `worker error: panic` failed 를 보낸다. 띄우기 전이면 그룹은 없고, 띄운 뒤면 모른다(None)
    fn job_panicked(self: &Arc<Self>, lane: u32, spec: &RunSpec, o: &Arc<Observed>) {
        self.fault("close");
        let job_id = o.job_id;
        let sender = self.st().senders.get(&job_id).cloned().unwrap_or_else(|| o.sender.clone());
        let recorded = {
            let s = sender.ob.state();
            s.finish.is_some() || s.done
        };
        if o.finish_sent.load(Ordering::SeqCst) && recorded {
            // Python 은 다시 올리고 레인이 한 줄을 남긴다. 큐가 끝날 때 빼는 고리를 다시 건다 —
            // panic 이 그 고리를 걸기 전에 났을 수 있다(같은 일을 두 번 해도 결과는 같다)
            self.log(&format!("lane {lane}: panic in the job loop"));
            let me = Arc::clone(self);
            let s2 = sender.clone();
            sender.when_ended(Box::new(move || me.queue_ended(job_id, &s2))); // mutcheck: rs-panic-after-record-stays-running
            return;
        }
        self.log(&format!("lane {lane}: #{job_id} worker error: {PANIC_CLASS}"));
        // 여기서 또 panic 하면 부른 쪽(run_claimed)이 받아 잡을 heartbeat 에서 뺀다
        match lock(&o.ran).take() {
            // 러너는 이미 결과를 냈다 — 그 결과를 보낸다. 산출물은 없다(Python 안전망과 같다)
            Some((result, started)) => self.ran_to_end(lane, spec, o, result, started, false),
            None => {
                o.final_flush();
                let gone = if o.launching.load(Ordering::SeqCst) { None } else { Some(true) };
                let summary = Some(format!("worker error: {PANIC_CLASS}"));
                self.finish(job_id, "failed", Value::Null, summary, o, None, None, None, None, gone);
                self.cleanup(spec, true);
            }
        }
    }

    /// 닫을 수 없는 잡을 heartbeat 목록 · 관찰자 · 보내는 스레드에서 뺀다
    fn forget_job(&self, job_id: u64) {
        let sender = {
            let mut st = self.st();
            st.running.remove(&job_id);
            st.observers.remove(&job_id);
            st.cancel_requested.remove(&job_id);
            st.senders.remove(&job_id)
        };
        if let Some(s) = sender {
            s.halt.set();
            s.wake.set();
        }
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
        self.fault("run");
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
            let made = if s.source.mode == "git_ref" {
                self.materialize_git(s, o)
            } else {
                tree::materialize_tree(&self.client, self.data(), job_id, &s.workspace)
            };
            match made {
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
            Ok(result) => {
                *lock(&o.ran) = Some((result.clone(), started));
                self.fault("ran");
                return self.ran_to_end(lane, spec, o, result, started, true);
            }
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

    /// git_ref 잡의 워크스페이스(Python `_materialize` 의 git_ref 갈래). 저장소는 **이 워커의**
    /// `[[repos]]` 에서 찾는다 — 토큰은 선을 타지 않는다. 없으면 고칠 설정이 워커 쪽이라
    /// `repo_missing` + `where = worker`. git 이 남기는 줄은 그 잡의 로그 파일과 관찰자(서버 로그)로
    /// 간다(M15 §4.5)
    fn materialize_git(&self, s: &RunSpec, o: &Arc<Observed>) -> Result<(), tree::Failure> {
        use runner::Observer as _;
        let job_id = o.job_id;
        if s.workspace.exists() {
            let _ = std::fs::remove_dir_all(&s.workspace);
        }
        let claimed = lock(&self.claims).get(&job_id).cloned().unwrap_or(Value::Null);
        let src = claimed.get("job").and_then(|j| j.get("source")).cloned().unwrap_or(Value::Null);
        let field = |k: &str| src.get(k).and_then(Value::as_str).map(str::to_string);
        let wanted = field("repo");
        let Some(repo) = self.h.repos.iter().find(|r| Some(&r.name) == wanted.as_ref()) else { // mutcheck: rs-git-repo-from-the-server
            let args = vec![
                ("repo".to_string(), Value::Str(wanted.unwrap_or_default())),
                ("where".to_string(), Value::Str("worker".into())),
            ];
            return Err(tree::Failure::Code { code: "repo_missing", args, log: String::new() });
        };
        if let Some(parent) = s.workspace.parent() {
            std::fs::create_dir_all(parent).map_err(tree::Failure::Io)?;
        }
        if let Some(parent) = s.log_path.parent() {
            std::fs::create_dir_all(parent).map_err(tree::Failure::Io)?;
        }
        let log_path = s.log_path.clone();
        let ob = Arc::clone(o);
        let log = move |line: &str| {
            use std::io::Write as _;
            let bytes = format!("{line}\n");
            if let Ok(mut f) = std::fs::OpenOptions::new().create(true).append(true).open(&log_path) {
                let _ = f.write_all(bytes.as_bytes());
            }
            // 같은 바이트를 서버 로그로도 보낸다 — 파일 열기가 실패해도 보낸다
            let _ = ob.output(bytes.as_bytes()); // mutcheck: rs-m15-git-lines-local-only
        };
        let home = std::env::var("HOME").ok();
        let sha = field("sha");
        let r = field("ref");
        let job = git::Job {
            sha: sha.as_deref(),
            r: r.as_deref(),
            repo_name: &repo.name,
            repo_url: &repo.url,
            credential: repo.token_file.as_deref().map(|t| git::expand_user(t, home.as_deref())),
            mirror: self.data().join("mirrors").join(&repo.name),
        };
        let base = probe::process_env();
        let shim = crate::tools::Shim::system();
        let g = git::Git { base: &base, shim: &shim, timeout: Duration::from_secs(self.h.git_fetch_timeout_seconds), log: &log };
        git::prepare_git_ref(&job, &s.workspace, &g)
            .map_err(|f| tree::Failure::Code { code: f.code, args: f.args, log: f.log })
    }

    #[allow(clippy::too_many_arguments)]
    fn ran_to_end(self: &Arc<Self>, lane: u32, spec: &RunSpec, o: &Arc<Observed>, result: runner::RunResult, started: f64, collect: bool) {
        o.final_flush();
        let out = runner::result_outcome(&result, spec.timeout_seconds, self.stop_summary(o));
        let rc = result.rc.map_or(Value::Null, |r| Value::Int(i128::from(r)));
        let args = out.summary_args.clone();
        // 워크스페이스를 지우기 전에 모으고, 큐에 finish 를 적기 전에 묶음을 큐에 둔다(M5e §5).
        // 정책이 없거나 그 상태에서 모으지 않으면 처분을 싣지 않는다 — 그게 `unknown` 이다
        let bundle = if collect { self.collect_artifacts(o.job_id, spec, &result) } else { None };
        let artifacts = bundle.as_ref().map(collect::disposition);
        self.finish(
            o.job_id,
            out.outcome,
            rc,
            out.summary.clone(),
            o,
            artifacts,
            Some(result.finished),
            out.summary_code.map(str::to_string),
            args,
            result.group_gone,
        );
        self.log(&format!("lane {lane}: #{} {} in {}", o.job_id, out.outcome, fmt_seconds(self.mono() - started)));
        self.cleanup(spec, out.outcome != "succeeded");
    }

    /// 모아서 그 잡의 보고 큐에 둔다(Python `_collect_artifacts`). 올리기는 보고 큐에서 finish 바로
    /// 앞 단계다(M5t-b 결정 275) — 재시작 뒤에도 같은 스풀을 올린다. 스풀은 지우지 않는다 — 전송
    /// 결과가 불확실하면 다시 보내야 한다(시작할 때 나이로 쓸어 간다). 오류는 여기서 잡는다 — 산출물
    /// 때문에 잡이 죽지 않는다
    fn collect_artifacts(&self, job_id: u64, spec: &RunSpec, result: &runner::RunResult) -> Option<collect::CollectResult> {
        let claimed = lock(&self.claims).get(&job_id).cloned()?;
        let mono = || self.mono();
        let log = |l: &str| self.log(l);
        let ended = (result.rc, result.cancelled, result.timed_out);
        let out = collect::collect_for_job(&claimed, ended, &self.data(), job_id, &spec.workspace, &mono, &log)?;
        let Some(path) = out.bundle_path.clone().filter(|_| out.state == collect::READY) else { return Some(out) };
        let sender = self.st().senders.get(&job_id).cloned();
        let Some(sender) = sender else {
            // 큐 없이는 올릴 길이 없다 — `ready` 로 위장하지 않는다(F50)
            return Some(collect::CollectResult::of(collect::FAILED, Some("upload_failed")));
        };
        sender.ob.state().bundle = Some(json::object(vec![
            ("path", Value::Str(path.to_string_lossy().into_owned())),
            ("state", Value::Str("pending".into())),
            ("sha256", Value::Null),
        ]));
        sender.ob.save();
        Some(out)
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
        self.fault("finish");
        let sender = {
            let mut st = self.st();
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
        self.fault("after_record");
        // 잡은 큐가 끝날 때까지 heartbeat 목록(`running`)에 남는다 — 빼는 것은 `queue_ended` 다
        if !self.await_queue(&sender) { // mutcheck: rs-queued-job-left-the-heartbeat
            let mut st = self.st();
            if let Some(lane) = st.running.get(&job_id).copied() {
                st.lane_queues.insert(lane, sender.clone());
            }
        }
        let me = Arc::clone(self);
        let s2 = sender.clone();
        sender.when_ended(Box::new(move || me.queue_ended(job_id, &s2)));
    }

    /// 레인이 제 잡의 큐가 끝나기를 기다린다. 끝났으면(`done`) 참. 멈추는 중이면 보내는 스레드가
    /// `STOP_REPORT_SECONDS` 뒤 디스크에 남기고 끝난다. 드레인 중이면 `DRAIN_REPORT_SECONDS` 까지만
    /// 기다린다 — 그 뒤 레인은 풀리고 다시 실행한다. 보내는 스레드는 멈추지 않고 exec 까지 보낸다.
    /// 남은 것은 디스크에 있고 새 이미지가 등록 전에 보낸다(M5q · §4.4)
    fn await_queue(&self, sender: &Arc<JobSender>) -> bool {
        self.reach("await_queue");
        let mut since: Option<f64> = None;
        while sender.alive() {
            sender.join(0.2);
            if self.finishing() {
                // 끝내는 중은 토큰을 보내지 않는다 — 기다려도 큐는 끝나지 않는다. 디스크에 남는다
                return sender.ob.state().done;
            }
            if self.drain.draining() && !self.stopping.is_set() {
                let now = self.mono();
                let s = *since.get_or_insert(now);
                if now - s >= drain::DRAIN_REPORT_SECONDS && !sender.ob.state().done { // mutcheck: rs-drain-waits-for-the-queue-forever
                    self.log(&format!("job #{} still not reported — restarting anyway", sender.job_id));
                    return false;
                }
            }
        }
        sender.ob.state().done // mutcheck: rs-drain-delivered-queue-said-unsent
    }

    /// 보내는 스레드가 끝났다 — heartbeat 목록에서 빼고, 다 보냈으면 폴더를 지운다
    fn queue_ended(&self, job_id: u64, sender: &Arc<JobSender>) {
        {
            let mut st = self.st();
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
                Err(e) => {
                    if self.pair_start(&e, false)? {
                        continue;
                    }
                    self.start_refusal(e, "register")?
                }
            }
        }
    }

    /// 기동의 GET 이 거절됐다 — 401 · 403 · 그 밖의 상태는 종료 2, 닿지 않으면 5초 뒤 다시
    fn start_refusal(&self, e: ClientError, what: &str) -> Result<(), Exit> {
        if client::waits_for_handover(&e) {
            // 교체 중이다 — 연결 실패처럼 5초마다 다시(M9 PR2, F51). 줄은 처음 한 번과 1분마다
            if handover_line_due() {
                self.log(HANDOVER_WAIT_LINE);
            }
            if self.stopping.wait(register_retry().as_secs_f64()) {
                return Err(Exit::new(0, "stopped before registering"));
            }
            return Ok(());
        }
        if let Some(to) = client::moved_target(&e) {
            self.note_moved(&to);
            return Err(Exit::new(EXIT_MOVED, ""));
        }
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
        if self.stopping.wait(register_retry().as_secs_f64()) {
            return Err(Exit::new(0, "stopped before registering"));
        }
        Ok(())
    }

    /// 도는 중 받은 옮김 알림 — 짝지은 워커는 알림의 주소가 같은 신원을 증명하면 프로세스 안에서 옮긴다
    /// (드레인도 exec 도 없다). 짝짓지 않은 워커는 `note_moved` 의 드레인 · exec 길이다. 옮겼으면 참이고
    /// 부르는 쪽이 새 서버에 다시 등록한다
    fn note_moved_running(&self, to: &str) -> bool {
        if self.pair.is_none() { // mutcheck: rs-paired-handed-over-execs
            self.note_moved(to);
            return false;
        }
        if client::same_server(to, &self.current_server()) {
            return false;
        }
        let chain = if self.moved_skipped { 0 } else { move_chain(&self.h.data_dir, self.epoch()) };
        if chain >= MOVE_CHAIN_MAX {
            if !self.chain_said.swap(true, Ordering::SeqCst) {
                self.log(&chain_line(to, chain));
            }
            return false;
        }
        if self.pair.as_ref().is_some_and(|p| !p.proves_move(to)) { // mutcheck: rs-inprocess-handed-over-without-proof
            return false; // 증명하지 못한 주소 — 토큰도 파일도 없다. 같은 답이면 5초 뒤 다시 본다
        }
        self.move_in_process(to)
    }

    /// 옛 메인이 새 메인으로 옮겨 갔다고 알렸다 — 처음 알림이면 옮긴 곳을 적고 드레인을 시작한다. 드레인이
    /// 끝나면(`run`) 앞단으로 다시 실행해 그 파일의 `to` 로 간다. 알림의 주소는 앞단이 다시 검사한다
    fn note_moved(&self, to: &str) {
        if client::same_server(to, &self.h.server) {
            return;
        }
        let chain = if self.moved_skipped { 0 } else { move_chain(&self.h.data_dir, self.epoch()) };
        if chain >= MOVE_CHAIN_MAX { // mutcheck: rs-m9-heartbeat-chain-limit-removed
            // 방금 세 번 옮겼다 — 따르지 않는다. 줄은 한 번(heartbeat 마다 쓰지 않는다)
            if !self.chain_said.swap(true, Ordering::SeqCst) {
                self.log(&chain_line(to, chain));
            }
            return;
        }
        if self.drain.moved_to().is_some() {
            return; // 둘째 알림은 처음 것을 바꾸지 않는다
        }
        if self.pair.as_ref().is_some_and(|p| !p.proves_move(to)) { // mutcheck: rs-handed-over-without-proof
            return; // 짝지은 워커는 알림의 주소가 같은 신원을 증명해야 옮긴다 — 파일도 드레인도 없다
        }
        if !self.drain.moved(to) {
            return;
        }
        self.log(&format!("server moved: {} → {to}", self.h.server));
        if !self.moved_skipped { // mutcheck: rs-m9-heartbeat-one-time-writes-the-file
            if let Err(e) = write_server_moved(&self.h, to, self.epoch()) {
                self.log(&format!("cannot remember the move in {}: {}", self.h.data_dir.join(MOVED_FILE).display(), strerror(&e)));
            }
        }
        self.log(&format!("server moved to {to} — {}", drain::DRAINING));
    }

    /// 기동의 거절이 「옮겨 갔다」였다 — 처음에는 다시 실행하고, 그 밖의 거절은 그대로 돌려준다
    fn start_ended(&self, x: Exit, env: &mut StartEnv) -> Result<i32, Exit> {
        if x.code == EXIT_MOVED {
            return Ok(self.restart_after_move(env));
        }
        Err(x)
    }

    /// 새 메인으로 간다 — 잡은 다 보고했다(또는 기동이라 잡이 없다). 넘기기 문서의 `restart` 로 같은 PID 에서
    /// 앞단을 다시 실행한다. 돌아오면 실패라 로그 한 줄과 종료 1 — 감독자가 다시 띄우면 앞단이 ① 부터 한다
    fn restart_after_move(&self, env: &mut StartEnv) -> i32 {
        self.release_probes();
        let to = self.drain.moved_to().unwrap_or_default();
        let recent = restart::window_open(env.restarted_at.as_deref(), env.now);
        if recent && (env.wait)(register_retry()) {
            return 0; // 쉬는 동안 멈춤 신호를 받았다
        }
        self.log(&format!("drained — restarting through the installed rcm for the coordinator at {to}"));
        self.release_pair_state();
        let stamp = self.epoch() as u64; // 다시 실행 표지 — 300초 창은 버전 따라가기가 본다
        self.restart_or_code(handoff::EXIT_RESTART, stamp, env)
    }

    /// 다시 실행하는 한 길 — 앞단이 세션 잠금을 쥔 문서면 exec 하지 않고 `code` 로 끝난다(앞단이 Job 이
    /// 빈 것을 보고 잠금을 놓은 뒤 설치본을 띄운다, 결정 783). 아니면 exec — 돌아오면 실패라 로그 한 줄과 1
    fn restart_or_code(&self, code: i32, stamp: u64, env: &mut StartEnv) -> i32 {
        match restart::again(&self.h, code, &env.environ, stamp, env.execve) {
            Ok(code) => code,
            Err(err) => {
                self.log(&format!("restart failed: {}", strerror(&err)));
                1
            }
        }
    }

    /// `GET /api/whoami` 의 `name`(F64). 401 · 403 은 「— set RCM_WORKER_TOKEN」
    fn token_name(&self) -> Result<String, Exit> {
        loop {
            match self.client.whoami() {
                Ok(out) => return Ok(out.get("name").and_then(Value::as_str).unwrap_or("").to_string()),
                Err(e) => {
                    if self.pair_start(&e, false)? {
                        continue;
                    }
                    if matches!(e.status, 401 | 403) {
                        return Err(Exit::new(2, format!("{} — set RCM_WORKER_TOKEN", e.message)));
                    }
                    self.start_refusal(e, "whoami")?
                }
            }
        }
    }

    /// 시작할 때 `WORKSPACE_KEEP_DAYS` 넘은 워크스페이스 · 잡 폴더 · 묶음 스풀을 지운다(Python
    /// `_sweep_workspaces`). 나이는 워커의 주입 시계로 잰다 — 바로 다음의 `sweep_sessions` 와 같은
    /// 시계다(P6-1 G4). mtime 은 링크를 따라 읽고(`entry.stat()`), 지우는 것은 진짜 폴더뿐이다 — Python
    /// 의 `shutil.rmtree(ignore_errors=True)` 는 파일과 링크에서 실패하고 넘어간다
    fn sweep_workspaces(&self) {
        let cutoff = self.epoch() - (WORKSPACE_KEEP_DAYS * 86_400) as f64; // mutcheck: rs-sweep-on-the-real-clock
        let epoch_of = |t: SystemTime| match t.duration_since(UNIX_EPOCH) {
            Ok(d) => d.as_secs_f64(),
            Err(e) => -e.duration().as_secs_f64(),
        };
        for base in ["workspaces", "jobs", "artifacts"] {
            let Ok(entries) = std::fs::read_dir(self.data().join(base)) else { continue };
            for entry in entries.flatten() {
                let p = entry.path();
                let old = std::fs::metadata(&p).and_then(|m| m.modified()).is_ok_and(|t| epoch_of(t) < cutoff);
                if old && std::fs::symlink_metadata(&p).is_ok_and(|m| m.is_dir()) {
                    let _ = std::fs::remove_dir_all(&p);
                }
            }
        }
    }

    /// 등록 전에 D 의 큐를 D 의 세션 id 로 보낸다(§4.4 의 7 · 결정 326 · 337)
    fn send_dead_queues(self: &Arc<Self>, owner_token: &str) -> Result<(), Exit> {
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
            let mut st = self.st();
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
            if let Some(reason) = self.pair.as_ref().and_then(|p| p.finishing()) {
                // 한 큐의 검증된 401(J6)로 끝내는 중이다 — 이 프로세스는 더 토큰을 보내지 않는다.
                // 남은 큐를 모두 디스크에 둔 채 멈추고 등록(종료 0)으로 간다
                let name = if owner_token.is_empty() { "<this worker's name>" } else { owner_token };
                self.log(&format!(
                    "dead session queues: stopping: {} — keeping them on disk; only this worker paired again under the same name sends them (on the coordinator: rcm pair --worker --name {name} --replace, then rcm setup --role worker --pair)",
                    crate::gate::finishing_gist(&reason)
                ));
                break;
            }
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
        let mut st = self.st();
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
    /// 시작 · 도는 중 · 죽은 큐 어느 길로든 검증된 401(J6)로 끝났으면 이 컴퓨터를 치운다(§4.8). J7 · J9 · J12 와
    /// 검증되지 않은 거절은 치우지 않는다(M10 §4.10)
    pub fn run(self: &Arc<Self>, env: &mut StartEnv) -> Result<i32, Exit> {
        let mut result = self.run_inner(env);
        // 시작하며 기다리는 동안 끊기 표식을 보아 멈춘 것이다 — 그냥 끝내지 않고 알리미가 되거나 치우러 간다
        if matches!(&result, Err(x) if x.code == 0) && !self.signalled.load(Ordering::SeqCst) && self.leave.load(Ordering::SeqCst) != LEAVE_NONE {
            if let Some(code) = self.startup_leave(env) {
                result = Ok(code);
            }
        }
        let ended = match &result {
            Ok(code) => *code == 0,
            Err(x) => x.code == 0,
        };
        let proven = self.pair.as_ref().is_some_and(|p| p.terminal_reason().as_deref() == Some("token_rejected")); // mutcheck: rs-cleanup-on-bad-mac
        if ended && proven && !self.signalled.load(Ordering::SeqCst) && self.leave.load(Ordering::SeqCst) != LEAVE_LEFT { // mutcheck: rs-cleanup-never-asked
            return Ok(self.clean_up("token_rejected"));
        }
        result
    }

    /// (아래 `StartupWatch` 가 시작하는 동안 0.25초마다 같은 표식을 본다.)
    /// 시작하는 동안에도 끊기 표식을 본다(§4.8) — 등록하기 전 · 죽은 큐를 보내기 전 · 능력을 재기 전.
    /// 표식이 있으면 토큰 요청을 더 보내지 않고 `leaving` 은 앞단으로 다시 실행해 알리미가 되며 `left`
    /// 는 치운다. 아직 잡도 레인도 없으니 기다릴 것이 없다. 표식이 없으면 None
    fn startup_leave(self: &Arc<Self>, env: &mut StartEnv) -> Option<i32> {
        self.leave_check();
        match self.leave.load(Ordering::SeqCst) {
            LEAVE_LEAVING => Some(self.exec_notifier(env)), // mutcheck: rs-startup-never-hands-over
            LEAVE_LEFT => Some(self.clean_up("left")), // mutcheck: rs-startup-never-cleans-a-left-marker
            _ => None,
        }
    }

    fn run_inner(self: &Arc<Self>, env: &mut StartEnv) -> Result<i32, Exit> {
        std::fs::create_dir_all(self.data())
            .map_err(|e| Exit::new(1, format!("cannot create the data folder {} ({})", self.data().display(), runner::error_class(e.raw_os_error()))))?;
        if let Some(p) = &self.pair {
            // 상태 파일 스레드는 프로세스마다 한 번 — 앞단이 쓰던 파일을 이어 쓴다(pid · 시작 시각이 같다)
            p.state.set_session(Some(self.session_id()));
            p.state.start(true);
        }
        self.sweep_workspaces();
        session::sweep_sessions(self.data(), WORKSPACE_KEEP_DAYS, self.epoch())
            .map_err(|e| Exit::new(1, format!("cannot read the worker session folder ({})", runner::error_class(e.raw_os_error()))))?;
        if let Some(code) = self.startup_leave(env) {
            return Ok(code);
        }
        // 시작이 서버를 기다리며 멈춰 있는 동안(프로토콜 확인 · 등록 재시도)에도 표식을 본다 — 이 문 아래
        // 레인이 뜰 때까지 0.25초마다. 표식이 보이면 멈춤을 걸어 기다림을 끝내고, 아래 `run` 이 알리미로 넘긴다
        let startup = StartupWatch::start(self);
        // 등록 전에 프로토콜을 본다 — 세션 폴더는 그 뒤에 만든다(재시작 루프가 빈 폴더를 쌓지 않게)
        // mutcheck: rs-retired-cleanup-before-registration
        if let Err(x) = self.check_protocol() {
            return self.start_ended(x, env);
        }
        let token_name = match self.token_name() {
            Ok(name) => name,
            Err(x) => return self.start_ended(x, env),
        };
        // 주인은 설정의 글로 셈한다 — 옮긴 뒤 다시 떠도 같은 폴더를 받는다(M9 PR2)
        let (owner, alt_owners) = session::owners_for(&configured_server(&self.h), &self.current_server(), &self.h.server_name, &token_name);
        let notes = Notes::new(self.log_fn.clone());
        let dir = match SessionDir::prepare_with(self.data(), self.session_id(), owner, &alt_owners, self.h.grace_seconds as f64, notes) {
            Ok(dir) => dir,
            Err(m) => {
                // 시작이 멈춘다 — 이 프로세스의 세션 id 로 만든 폴더를 남기지 않는다. 감독자의 재시작
                // 고리와 가득 찬 디스크가 만나면 시작마다 빈 폴더가 하나씩 쌓인다(P6 G3). 세션 id 는
                // 프로세스마다 새로 뽑으므로 그 폴더는 이 프로세스의 것이다
                let own = self.data().join(session::SESSIONS_DIR).join(self.session_id());
                let _ = std::fs::remove_dir_all(own); // mutcheck: rs-unprepared-session-folder-kept
                return Err(Exit::new(2, m));
            }
        };
        *lock(&self.session) = Some(dir);
        // 남은 조각의 쓸기 — 따로 둔 스레드 하나, 등록을 기다리게 하지 않는다(§4.8 5번)
        if self.pair.is_some() {
            crate::leftovers::spawn(self.data().to_path_buf(), self.log_fn.clone()); // mutcheck: rs-leftovers-never-swept
        }
        if let Some(code) = self.startup_leave(env) {
            return Ok(code);
        }
        // 죽은 세션 D 의 보고 큐를 D 의 id 로 먼저 보낸다 — 등록은 그 뒤다
        let registered = self.send_dead_queues(&token_name).and_then(|_| {
            let lists = lock(&self.session).as_ref().and_then(SessionDir::register_lists).unwrap_or_default();
            let sent = (self.epoch(), self.mono());
            let name = lock(&self.name).clone();
            // 버전 409 를 따라가면 exec 하기 **전에** 자기 세션 폴더를 지운다 — exec 가 성공하면
            // 돌아오지 않아 아래의 실패 갈래가 돌지 않는다. Python 은 `WorkerFollow` 를 포함한
            // BaseException 에서 먼저 지운다(P6 G2)
            let me = Arc::clone(self);
            let outer = &mut *env.execve;
            let mut execve = |p: &std::ffi::CString, a: &[std::ffi::CString], e: &[std::ffi::CString]| {
                if let Some(dir) = lock(&me.session).take() {
                    dir.drop_own(); // mutcheck: rs-follow-exec-keeps-its-folder
                }
                outer(p, a, e)
            };
            let mut env = StartEnv {
                restarted_at: env.restarted_at.clone(),
                now: env.now,
                environ: env.environ.clone(),
                execve: &mut execve,
                log: &mut *env.log,
                wait: &mut *env.wait,
            };
            let host = Some(self.host_facts()); // mutcheck: rs-register-without-host-facts
            let out = register_paired(&self.client, self.pair.as_deref(), &self.h, &name, &mut env, host, &lists.0, &lists.1)?;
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
            self.client.server_now(),
            self.heartbeat_seconds()
        ));
        self.start_sampler();
        if let Some(code) = self.startup_leave(env) {
            return Ok(code);
        }
        startup.end();
        // 레인이 뜨기 **전에** 재서 보낸다 — 첫 claim 부터 이 워커가 무엇을 할 수 있는지 서버가 안다
        self.measure_and_report(); // mutcheck: rs-lanes-start-before-the-report
        self.heartbeat_guarded();
        let spawn = |name: String, f: Box<dyn FnOnce() + Send>| std::thread::Builder::new().name(name).spawn(f);
        let me = Arc::clone(self);
        let hb = spawn("rcm-worker-heartbeat".into(), Box::new(move || me.heartbeat_loop()));
        let me = Arc::clone(self);
        let dog = spawn("rcm-worker-watchdog".into(), Box::new(move || me.watchdog_loop()));
        let mut lanes = Vec::new();
        for lane in 1..=self.h.lanes {
            let me = Arc::clone(self);
            match spawn(format!("rcm-worker-lane-{lane}"), Box::new(move || me.lane_main(lane))) {
                Ok(t) => lanes.push((lane, t)),
                Err(_) => self.log(&format!("lane {lane}: cannot start a thread")),
            }
        }
        while lanes.iter().any(|(_, t)| !t.is_finished()) {
            if let Some(p) = &self.pair {
                if p.finishing().is_some() {
                    p.say_finishing(self.st().observers.len());
                }
            }
            let alive: BTreeSet<u32> = lanes.iter().filter(|(_, t)| !t.is_finished()).map(|(n, _)| *n).collect();
            if self.drain.drained(&alive, self.stopping.is_set()) {
                break; // 레인은 이미 잡 없이 기다린다(§3.3 의 4) — 여기서 처음 멈춘다
            }
            self.stopping.wait(0.2);
            if self.stopping.is_set() {
                break;
            }
        }
        self.stopping.set();
        Self::stop_helpers(); // 끝난 뒤 남는 도우미가 없다(§4.6)
        if self.h.once && self.drain.draining() {
            // `--once` 의 ④ — 등록이 막혀 잡을 받지 못했다(§14 B질문4)
            self.exit_code.store(2, Ordering::SeqCst);
        }
        let until = self.mono() + self.h.grace_seconds as f64 + 10.0;
        for (n, t) in lanes {
            while !t.is_finished() && self.mono() < until { // mutcheck: rs-stop-waits-for-a-stuck-lane
                std::thread::sleep(Duration::from_millis(50));
            }
            if t.is_finished() && t.join().is_err() {
                // lane_main 이 받지 못한 panic(그 줄 자체) — 버리지 않는다
                self.lane_died(n);
            }
        }
        for t in [hb, dog].into_iter().flatten() {
            let until = self.mono() + 2.0;
            while !t.is_finished() && self.mono() < until {
                std::thread::sleep(Duration::from_millis(20));
            }
        }
        if !self.signalled.load(Ordering::SeqCst) {
            // 끊기 표식을 봤다(§4.8) — 잡은 모두 끝났다. `leaving` 은 앞단으로 다시 실행해 Python 알리미가 되고,
            // `left` 는 이 컴퓨터를 치운다
            match self.leave.load(Ordering::SeqCst) {
                LEAVE_LEAVING => return Ok(self.exec_notifier(env)),
                LEAVE_LEFT => return Ok(self.clean_up("left")),
                _ => {}
            }
        }
        let restart_for = self.drain.restart_for();
        let moved = self.drain.moved_to();
        if restart_for.is_none() && moved.is_none() {
            self.log("stopped"); // 드레인 끝이면 다시 실행 줄을 쓴다
        }
        if self.fenced.load(Ordering::SeqCst) {
            return Ok(0); // 펜싱 — 감독자가 되살리지 않는다(결정 258)
        }
        if self.handover_restart.load(Ordering::SeqCst) && !self.signalled.load(Ordering::SeqCst) { // mutcheck: rs-rollback-ends-the-worker
            return Ok(self.restart_after_handover(env));
        }
        let code = self.exit_code.load(Ordering::SeqCst);
        if moved.is_some() && !self.signalled.load(Ordering::SeqCst) {
            return Ok(self.restart_after_move(env)); // 새 메인으로 — 앞단이 `server-moved.json` 을 푼다
        }
        match restart_for {
            Some(version) if !self.signalled.load(Ordering::SeqCst) && self.h.following => {
                Ok(self.restart_after_drain(&version, env))
            }
            _ => Ok(code),
        }
    }

    /// 드레인이 끝났다 — 잡은 다 보고했다. 측정 프로브를 정리하고 넘기기 문서의 `restart` 로 같은 PID
    /// 에서 다시 실행한다(Python `cmd_worker` 의 드레인 끝 · 결정 393). 진짜 exec 는 돌아오지 않는다 —
    /// 돌아오면 실패라 로그 한 줄과 종료 1. 감독자가 다시 띄우면 앞단이 ① 부터 한다
    fn restart_after_drain(&self, version: &str, env: &mut StartEnv) -> i32 {
        self.release_probes();
        self.log(&format!("{}{}", drain::DRAINED, drain::clean(version)));
        self.release_pair_state();
        self.restart_or_code(handoff::EXIT_RESTART, self.epoch() as u64, env) // mutcheck: rs-drain-restart-stamp-not-now
    }

    /// 메인 교체가 되돌려졌다 — 잡은 모두 끝났다. 넘기기 문서의 `restart` 로 같은 pid 에서 앞단을 다시 부른다.
    /// 앞단은 `handover-run.json` 이 없으니 평소 워커로 돌아온다. 돌아오면 실패라 로그 한 줄과 종료 1
    fn restart_after_handover(&self, env: &mut StartEnv) -> i32 {
        self.release_probes();
        self.log("handover: rolled back — restarting the worker");
        self.release_pair_state();
        let stamp = self.epoch() as u64;
        self.restart_or_code(handoff::EXIT_RESTART, stamp, env)
    }

    /// `leaving` 의 끝 — 잡이 0 이다. 앞단으로 다시 실행하면 표식을 먼저 보고 Python 알리미가 된다(M10 §4.5).
    /// 세션 잠금은 close-on-exec 라 exec 에서 풀린다. 돌아오면 실패라 로그 한 줄과 종료 1
    fn exec_notifier(&self, env: &mut StartEnv) -> i32 {
        self.release_probes();
        self.log("stopped — restarting through the installed rcm to tell the coordinator");
        self.release_pair_state();
        self.restart_or_code(handoff::EXIT_LEAVING, self.epoch() as u64, env) // mutcheck: rs-leaving-never-hands-over
    }

    /// 이 컴퓨터를 치운다(§4.8) — `left` 표식을 보았거나 검증된 401(J6)을 받았다. 잡은 모두 끝났다.
    /// 도우미를 부르기 앞에 하는 일: 도는 다른 도우미를 거두고, 상태 파일에 `exited` 를 쓰고 그 스레드를 멈춘다.
    /// 그 뒤에는 `data_dir` 에 아무것도 쓰지 않는다. 표식이 없으면 먼저 `left` 를 쓴다. 도우미는 끝날 때까지
    /// 기다린다(시한이 없다) — 신호를 받으면 거두고 끝난다. 어디서 끝나도 다음 기동이 이어 치운다. 종료 0
    fn clean_up(&self, reason: &str) -> i32 {
        Self::stop_helpers();
        self.cleanup_now(reason)
    }

    /// 도는 도우미를 모두 거둔다 — SIGTERM, 5초 뒤 SIGKILL. 끝낼 때와 치우기 앞에서 같은 길이다: 치우기
    /// 도우미가 뜰 때 다른 도우미(신호를 무시하는 ssh 까지)가 없다
    fn stop_helpers() {
        helper::stop_all(); // mutcheck: rs-cleanup-leaves-the-other-helpers
    }

    /// 치우기 도우미의 시한 — 없다. 오래 걸려도 도중에 끊으면 반쯤 지운 컴퓨터가 남는다
    fn cleanup_deadline() -> Duration {
        helper::NO_DEADLINE // mutcheck: rs-cleanup-cut-by-a-limit
    }

    /// `clean_up` 의 몸 — 다른 도우미를 거둔 뒤의 일. 시험은 프로세스 전체의 도우미를 거두지 않으려 이쪽을 부른다
    fn cleanup_now(&self, reason: &str) -> i32 {
        self.end_senders(); // mutcheck: rs-cleanup-races-the-report-threads
        self.release_pair_state();
        if let Some(s) = lock(&self.session).as_mut() {
            s.release_dead_locks();
        }
        let sha = session::sha256_hex(self.h.token.as_bytes());
        let marker_path = self.data().join(crate::marker::MARKER_NAME);
        if std::fs::symlink_metadata(&marker_path).is_err() {
            let m = crate::marker::Marker {
                state: crate::marker::State::Left,
                token_sha256: sha,
                server: self.current_server(),
                name: lock(&self.name).clone(),
                at: iso_z(self.epoch()),
                proven: Some(true),
            };
            if let Err(e) = crate::marker::write(self.data(), &m) {
                self.log(&format!("cannot write {}: {} — cleaning anyway", marker_path.display(), strerror(&e)));
            }
        }
        if self.h.session_lock_by_front {
            // 앞단이 잠금과 자기 폴더를 쥐고 있어 `worker-sessions` 를 옮길 수 없다 — 표식은 남겼다.
            // 앞단이 Job 이 빈 것을 보고 놓은 뒤 설치본이 `left` 표식을 보고 치운다
            self.log("this computer left its coordinator — the installed rcm removes its worker data");
            return handoff::EXIT_LEFT;
        }
        let last_ok = self.ok_at().map_or(0, |(wall, _)| wall as i64);
        let start = helper::start_message("cleanup", self.session_id(), &self.current_server(), &self.h.token, last_ok, Some(reason));
        self.log("this computer left its coordinator — removing its worker data");
        let out = helper::run(&self.h.helper, "cleanup", &start, Self::cleanup_deadline(), &|| self.signalled.load(Ordering::SeqCst)); // mutcheck: rs-cleanup-left-at-stop
        if let Some(why) = &out.error {
            self.log(&format!("helper cleanup: {why}"));
        }
        match out.lines.iter().rev().find(|l| l.get("type").and_then(Value::as_str) == Some("done")) {
            Some(done) => {
                let line = done.get("line").and_then(Value::as_str).unwrap_or("");
                if !line.is_empty() {
                    self.log(line);
                }
            }
            None => self.log("helper cleanup: no answer — the next start finishes it"),
        }
        0
    }

    /// 치우기 앞에서 남은 보내는 스레드를 멈추고 끝나기를 기다린다. 검증된 401 로 끝내는 중이면 레인은 큐를
    /// 기다리지 않고 풀리고(`await_queue`), 보내는 스레드는 `STOP_REPORT_SECONDS` 까지 실패한 시도마다
    /// `outbox.json` 을 다시 쓴다. 그 쓰기는 부모 폴더를 만들므로, 도우미가 `worker-sessions` 를 옮긴 뒤에
    /// 쓰면 그 폴더가 되살아나 치운 `data_dir` 에 남는다. 신호를 받으면 기다리지 않는다
    fn end_senders(&self) {
        let senders: Vec<Arc<JobSender>> = {
            let st = self.st();
            st.senders.values().chain(st.lane_queues.values()).cloned().collect()
        };
        for s in &senders {
            s.halt.set();
        }
        for s in &senders {
            while !s.join(0.5) {
                if self.signalled.load(Ordering::SeqCst) {
                    return;
                }
            }
        }
    }

    /// exec 직전 — 짝지은 워커는 상태 파일 스레드를 멈추고 `exited` 를 쓴다(Python 과 같다)
    fn release_pair_state(&self) {
        release_pair(self.pair.as_deref());
    }

    /// exec 직전 — 측정이 돌고 있으면 `grace_seconds` 까지 기다리고, 그래도 돌면 그 프로브를 끝낸다
    fn release_probes(&self) {
        self.reporter.release_probes(self.h.grace_seconds as f64);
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
            if let Some(p) = &self.pair {
                p.fenced();
            }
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
        if let Err((x, _)) = self.register_running() {
            if x.code == EXIT_FINISHING {
                // 검증된 J6 · J7 · J9 — 이유는 J 문장이 이미 찍었다. 끝내는 중의 문장
                if let Some(p) = &self.pair {
                    p.say_finishing(self.st().observers.len());
                }
            } else {
                self.log(&format!("{what}: {}", x.message));
            }
        }
    }
    fn pair_running(&self, e: &ClientError, _what: &str) -> PairAct {
        let Some(p) = &self.pair else { return PairAct::Today };
        if !p.refused_running(e, None) {
            return PairAct::Today;
        }
        if e.status == 401 && e.pair.reject_verified == Some(true) {
            PairAct::Halt
        } else {
            PairAct::Retry
        }
    }
    fn drop_dead_queue(&self, dead_session: &str, message: &str) {
        if lock(&self.dead_dropped).insert(dead_session.to_string()) {
            self.log(&format!("dead session {}: {message} — dropping its queue", &dead_session[..8.min(dead_session.len())]));
        }
        let senders: Vec<Arc<JobSender>> = self.st().senders.values().cloned().collect();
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
            #[cfg(unix)]
            libc::write(2, buf.as_ptr().cast(), n);
            #[cfg(windows)]
            libc::write(2, buf.as_ptr().cast(), n as u32);
            libc::_exit(1);
        }
    }
    FIRST_SIGNAL.store(sig, Ordering::SeqCst);
}

fn install_signals() {
    // 처리기는 위의 async-signal-safe 함수다. POSIX 는 SIGTERM · SIGINT, Windows 는 콘솔 신호(Ctrl-C ·
    // Ctrl-Break · 닫기 · 로그오프 · 종료)를 같은 처리기로 보낸다 — 플랫폼 층이 건다
    let _ = crate::os::install_shutdown_handler(on_signal);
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
                stopping.signalled.store(true, Ordering::SeqCst);
                stopping.stopping.set();
                return;
            }
            std::thread::sleep(Duration::from_millis(50));
        }
    });
}

fn short_hostname() -> String {
    let Some(name) = crate::os::hostname() else {
        return String::new();
    };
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

/// 넘기기 문서로 서버 클라이언트를 만든다 — 풀 이름과 파일 캐시 상한(`0` 은 끔)을 싣는다
fn build_client(h: &Handoff) -> Result<WorkerClient, String> {
    let mut client = WorkerClient::new(&h.server, &h.token)?;
    if !h.pair_secret.is_empty() {
        // 짝지은 워커 — 토큰은 관문을 지나서만 나간다. 비밀이 틀렸으면 오류 글에 싣지 않고 종료 2
        let gate = Gate::new(&h.server, &h.pair_secret, Link::product(), GateOptions::real())?;
        client.gate = Some(gate);
    }
    client.pool = Some(h.pool.clone());
    client.tree_cache_max_bytes = h.tree_cache_max_bytes;
    Ok(client)
}

/// `rcmw run --handoff-fd <n> -- <앞단 argv…>`(Windows 는 `--handoff-handle <n>`)의 몸통. 종료 코드를
/// 돌려준다
pub fn main(args: &[String]) -> i32 {
    let source = match handoff::parse_source(args, cfg!(windows)) {
        Ok(source) => source,
        Err(e) => return finish(Exit::new(2, e)),
    };
    // 읽고 곧바로 닫는다 — 잡 프로세스가 이 fd · 핸들을 물려받지 않는다(RW7 · WM79)
    let h = match handoff::read_source(source).and_then(|t| handoff::parse(&t)) {
        Ok(h) => h,
        Err(e) => return finish(Exit::new(2, e)),
    };
    let client = match build_client(&h) {
        Ok(c) => c,
        Err(e) => return finish(Exit::new(2, e)),
    };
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
    let result = worker.run(&mut env);
    let code = match &result {
        Ok(code) => *code,
        Err(exit) => exit.code,
    };
    if let Some(p) = &worker.pair {
        // 스레드를 멈추고 `exited` 를 한 번 쓴다 — `last_terminal` 은 건드리지 않는다
        let reason = match p.terminal_reason() {
            Some(r) => r,
            None if code == EXIT_PROTOCOL => "protocol".to_string(),
            None => "stopped".to_string(),
        };
        p.state.close(i64::from(code), &reason);
    }
    match result {
        Ok(code) => code,
        Err(exit) => finish(exit),
    }
}

#[cfg(test)]
#[cfg_attr(windows, allow(dead_code))] // POSIX 만의 시험이 쓰는 도우미가 Windows 에서는 안 쓰인다
mod tests {
    // `#[cfg(unix)]` 가 붙은 시험 · 도우미는 POSIX 도구(sh · 신호 · 모드 · 심볼릭 링크)에 기댄다. 그 시험이
    // 지키는 규칙의 Windows 짝은 `#[cfg(windows)]` 시험이 따로 지킨다. 나머지는 두 OS 에서 같이 돈다
    use super::*;
    use crate::http::testserver::{json as answer, start};
    use crate::outbox::json;
    use std::ffi::CString;
    use std::io;

    #[test]
    fn sh50_the_client_gets_the_handoffs_file_cache_limit_and_zero_is_off() {
        // SH50 — 넘기기 문서의 `tree_cache_max_bytes` 가 클라이언트까지 간다. `0` 이면 캐시 길이 꺼진다
        let mut h = handoff("http://127.0.0.1:1", false);
        h.tree_cache_max_bytes = 134_217_728;
        assert_eq!(build_client(&h).unwrap().tree_cache_max_bytes, 134_217_728);
        h.tree_cache_max_bytes = 0;
        let c = build_client(&h).unwrap();
        assert_eq!(c.tree_cache_max_bytes, 0);
        assert_eq!(c.pool.as_deref(), Some(h.pool.as_str()));
    }

    fn handoff(server: &str, following: bool) -> Handoff {
        let dir = tmp("handoff");
        let text = format!(
            concat!(
                r#"{{"accept_any": true, "configured_server": "", "helper": {{"argv": ["/nonexistent-helper"], "tail": ["worker"]}}, "#,
                r#""data_dir": {:?}, "follow_tail": null, "following": {}, "#,
                r#""git_fetch_timeout_seconds": 600, "grace_seconds": 10, "#,
                r#""host": {{"gpu": "auto", "history_samples": 60, "interval_seconds": 5, "top_processes": 5}}, "#,
                r#""keep_workspace_on_failure": true, "lanes": 1, "name": "build-02", "once": false, "pair_secret": "", "#,
                r#""pool": "mac", "python": "3.11.15", "repos": [], "#,
                r#""restart": {{"argv": ["/py", "-P", "-c", "boot", "worker", "--config", "w.toml"], "#,
                r#""drop_env": ["RCM_FOLLOWED"], "stamp_env": "RCM_WORKER_RESTARTED_AT"}}, "#,
                r#""server": "{}", "server_name": "", "token": "tok", "tree_cache_max_bytes": 4294967296}}"#
            ),
            dir.display().to_string(), following, server
        );
        let mut h = handoff::parse_for(&text, false).unwrap(); // 시험의 문서는 POSIX 꼴이다
        h.configured_server = server.to_string();
        h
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

    fn handoff_in(server: &str, data_dir: &std::path::Path) -> Handoff {
        let mut h = handoff(server, true);
        h.data_dir = data_dir.to_path_buf();
        h
    }

    /// `run_start` 와 같다 — 넘기기 문서와 exec env 를 시험이 정한다
    fn run_start_in(h: &Handoff, environ: Vec<(OsString, OsString)>, stop_after_waits: usize) -> Run {
        let client = WorkerClient::new(&h.server, "tok").unwrap();
        let mut logs = Vec::new();
        let mut execs = Vec::new();
        let mut waits = 0usize;
        let exit = {
            let mut log = |m: &str| logs.push(m.to_string());
            let mut execve = |p: &CString, a: &[CString], e: &[CString]| {
                let s = |c: &CString| c.to_str().unwrap().to_string();
                execs.push((s(p), a.iter().map(s).collect(), e.iter().map(s).collect()));
                io::Error::other("fake exec returned")
            };
            let mut wait = |_: Duration| {
                waits += 1;
                waits >= stop_after_waits
            };
            let mut env = StartEnv {
                restarted_at: None,
                now: 1_000_000.0,
                environ,
                execve: &mut execve,
                log: &mut log,
                wait: &mut wait,
            };
            start_register(&client, h, "build-02", &mut env)
        };
        Run { exit, logs, execs, waits }
    }

    fn moved_server(to: &'static str) -> crate::http::testserver::Server {
        start(move |_, _| Some(answer(503, &format!(r#"{{"error": "moved", "code": "handed_over", "to_url": "{to}"}}"#))))
    }

    #[test]
    fn m9_the_chain_is_counted_in_the_file_and_forgotten_after_the_reset_window() {
        let dir = tmp("chain");
        let h = handoff_in("http://127.0.0.1:1", &dir);
        let t = 1_000_000.0;
        write_server_moved(&h, "http://127.0.0.1:2", t).unwrap();
        assert_eq!(move_chain(&dir, t), 1);
        write_server_moved(&h, "http://127.0.0.1:3", t + 100.0).unwrap();
        assert_eq!(move_chain(&dir, t + 100.0), 2);
        // 앞 옮김에서 600초가 지났으면 사슬은 잊혔다 — 읽는 쪽도 쓰는 쪽도
        assert_eq!(move_chain(&dir, t + 100.0 + MOVE_CHAIN_RESET_SECONDS + 1.0), 0);
        write_server_moved(&h, "http://127.0.0.1:4", t + 800.0).unwrap();
        assert_eq!(move_chain(&dir, t + 800.0), 1);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn m9_a_full_chain_is_not_followed_at_the_start_and_says_so_once() {
        let dir = tmp("chain-full");
        let srv = moved_server("http://127.0.0.1:9");
        let h = handoff_in(&srv.url(), &dir);
        let at = iso_z(999_900.0);
        let doc = format!(r#"{{"v": 1, "from": "http://127.0.0.1:7", "to": "{}", "pair_id": null, "at": "{at}", "chain": 3}}"#, srv.url());
        std::fs::write(dir.join(MOVED_FILE), &doc).unwrap();
        let got = run_start_in(&h, Vec::new(), 3);
        let exit = got.exit.expect_err("ended");
        assert_eq!((exit.code, exit.message.as_str()), (0, "stopped before registering"));
        assert!(got.execs.is_empty(), "followed a full chain: {:?}", got.execs);
        assert_eq!(got.waits, 3);
        let said = got.logs.iter().filter(|l| l.contains("not following") && l.contains("moved 3 times")).count();
        assert_eq!(said, 1, "{:?}", got.logs);
        assert_eq!(std::fs::read_to_string(dir.join(MOVED_FILE)).unwrap(), doc);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn m9_a_chain_that_is_not_full_is_followed_and_counted() {
        let dir = tmp("chain-two");
        let srv = moved_server("http://127.0.0.1:9");
        let h = handoff_in(&srv.url(), &dir);
        let at = iso_z(999_900.0);
        let doc = format!(r#"{{"v": 1, "from": "http://127.0.0.1:7", "to": "{}", "pair_id": null, "at": "{at}", "chain": 2}}"#, srv.url());
        std::fs::write(dir.join(MOVED_FILE), &doc).unwrap();
        let got = run_start_in(&h, Vec::new(), 3);
        assert_eq!(got.execs.len(), 1, "{:?}", got.logs);
        let text = std::fs::read_to_string(dir.join(MOVED_FILE)).unwrap();
        assert!(text.contains(r#""chain": 3"#) || text.contains(r#""chain":3"#), "{text}");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn m9_a_one_time_server_follows_the_announcement_but_writes_no_move_file() {
        let dir = tmp("one-time");
        let srv = moved_server("http://127.0.0.1:9");
        let h = handoff_in(&srv.url(), &dir);
        let environ: Vec<(OsString, OsString)> = vec![("HOME".into(), "/h".into()), (ONE_TIME_SERVER_ENV.into(), "1".into())];
        assert!(one_time_server(&environ) && !one_time_server(&[]));
        let got = run_start_in(&h, environ, 3);
        assert_eq!(got.execs.len(), 1, "{:?}", got.logs);
        assert!(!dir.join(MOVED_FILE).exists(), "wrote the move file for a one-time address");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn m9_waiting_on_an_announcement_of_the_server_itself_says_so_once() {
        use std::sync::{Arc, Mutex};
        let me = Arc::new(Mutex::new(String::new()));
        let cell = me.clone();
        let srv = start(move |_, _| {
            let to = cell.lock().unwrap().clone();
            Some(answer(503, &format!(r#"{{"error": "moved", "code": "handed_over", "to_url": "{to}"}}"#)))
        });
        *me.lock().unwrap() = srv.url();
        let got = run_start(&srv.url(), true, None, false, 3);
        assert_eq!(got.waits, 3);
        let said = got.logs.iter().filter(|l| l.contains("its own address")).count();
        assert_eq!(said, 1, "{:?}", got.logs);
    }

    #[test]
    fn m9_an_announcement_that_points_at_the_server_itself_is_waited_on() {
        use std::sync::{Arc, Mutex};
        let me = Arc::new(Mutex::new(String::new()));
        let cell = me.clone();
        let srv = start(move |_, _| {
            let to = cell.lock().unwrap().clone();
            Some(answer(503, &format!(r#"{{"error": "moved", "code": "handed_over", "to_url": "{to}"}}"#)))
        });
        *me.lock().unwrap() = srv.url();
        let got = run_start(&srv.url(), true, None, false, 2);
        let exit = got.exit.expect_err("ended");
        assert_eq!((exit.code, exit.message.as_str()), (0, "stopped before registering"));
        assert!(got.execs.is_empty() && got.waits >= 1);
    }

    #[test]
    fn m9_a_recent_restart_waits_before_it_moves_again() {
        let srv = start(|_, _| Some(answer(503, r#"{"error": "moved", "code": "handed_over", "to_url": "http://127.0.0.1:9"}"#)));
        // 지금은 1_000_000 이고 999_900 에 다시 실행했다 — 300초 창 안이다. 쉬는 동안 멈춤 신호를 받는다
        let got = run_start(&srv.url(), true, Some("999900"), false, 1);
        let exit = got.exit.expect_err("ended");
        assert_eq!(exit.code, 0);
        assert!(got.execs.is_empty(), "restarted without pausing");
        assert_eq!(got.waits, 1);
    }

    #[test]
    fn rw11_rl24_the_register_rows_of_the_refused_vector() {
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

    /// 짝지은 등록 고리를 가짜 execve 로 — exec 순간에 상태 파일에 `exited` 가 있었는지 돌려준다
    fn paired_exec_sees_exited(body: &'static str, status: u16, tag: &str) -> (bool, bool) {
        let srv = start(move |_, _| Some(answer(status, body)));
        let clock = crate::gate::testkit::ManualClock::new(1000.0);
        let pair = test_pair(tag, &clock);
        let client = WorkerClient::new(&srv.url(), "tok").unwrap();
        let h = handoff(&srv.url(), true);
        let path = pair.state.path();
        let mut seen = false;
        let mut execs = 0;
        let mut log = |_: &str| {};
        let mut execve = |_: &CString, _: &[CString], _: &[CString]| {
            execs += 1;
            seen = std::fs::read_to_string(&path).is_ok_and(|t| t.contains("\"exited\":{"));
            io::Error::other("fake exec returned")
        };
        let mut wait = |_: Duration| true;
        let mut env = StartEnv { restarted_at: None, now: 1_000_000.0, environ: vec![], execve: &mut execve, log: &mut log, wait: &mut wait };
        let _ = register_paired(&client, Some(&pair), &h, "build-02", &mut env, None, &[], &[]);
        drop(env);
        (execs == 1, seen)
    }

    #[test]
    fn rp43_a_version_409_follow_writes_exited_before_the_exec() {
        // M13 PR2 — 기동 등록의 따라가기 exec 도 다른 다시 실행 길처럼 `exited` 를 먼저 쓴다
        let (execed, exited_first) = paired_exec_sees_exited(r#"{"error": "server runs 9.9.9", "server_version": "9.9.9"}"#, 409, "rp43f");
        assert!(execed);
        assert!(exited_first, "the follow exec ran without writing exited");
    }

    #[test]
    fn rp43_a_moved_503_restart_writes_exited_before_the_exec() {
        let (execed, exited_first) = paired_exec_sees_exited(r#"{"error": "moved", "code": "handed_over", "to_url": "http://127.0.0.1:9"}"#, 503, "rp43m");
        assert!(execed);
        assert!(exited_first, "the moved exec ran without writing exited");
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

    /// 짝지은 판정 시험용 — 관문은 닿지 않는 문서용 주소를 보고, 시계는 손으로 민다
    fn test_pair(tag: &str, clock: &crate::gate::testkit::ManualClock) -> Arc<Pair> {
        test_pair_logged(tag, clock).0
    }

    fn test_pair_logged(tag: &str, clock: &crate::gate::testkit::ManualClock) -> (Arc<Pair>, Arc<Mutex<Vec<String>>>) {
        use crate::pairing::{derive_pair_secret, format_pair_secret};
        let pair_id = "00112233445566778899aabbccddeeff";
        let secret = format_pair_secret(pair_id, &derive_pair_secret(&[0x0b; 32], pair_id));
        let opts = GateOptions { clock: clock.clock(), resolve: None, recheck_wait: None };
        let gate = Gate::new("http://192.0.2.1:8787", &secret, Link::product(), opts).unwrap();
        let dir = std::env::temp_dir().join(format!("rcmw-worker-pair-{tag}-{}-{}", std::process::id(), crate::client::session_id()));
        std::fs::create_dir_all(&dir).unwrap();
        let state = PairStateWriter::new(&dir, pair_id, StateOptions::real(1, None, Arc::new(|_: &str| {})));
        let lines: Arc<Mutex<Vec<String>>> = Arc::default();
        let sink = lines.clone();
        (Pair::new(gate, state, Arc::new(move |m: &str| sink.lock().unwrap().push(m.to_string()))), lines)
    }

    fn refusal(status: u16, proved: Option<bool>, body: &str) -> ClientError {
        let mut e = ClientError::plain(status, "refused", json::parse(body).unwrap());
        e.pair.reject_verified = proved;
        e
    }

    #[test]
    fn rp60_unproved_heartbeat_refusals_are_spaced_5_10_20_40_60_60_seconds_apart() {
        // RP60 — 손으로 미는 시계: 막힘이 풀리기 전에는 보내지 않고, 풀리면 보내서 또 거절받는다
        let clock = crate::gate::testkit::ManualClock::new(1000.0);
        let pair = test_pair("rp60", &clock);
        let e = refusal(401, Some(false), "{}");
        let mut sends = Vec::new();
        for _ in 0..7 {
            let wait = pair.held_for("heartbeat");
            clock.advance(wait);
            assert_eq!(pair.held_for("heartbeat"), 0.0);
            sends.push(clock.now());
            assert!(pair.refused_running(&e, Some("heartbeat")));
        }
        let gaps: Vec<f64> = sends.windows(2).map(|p| p[1] - p[0]).collect();
        assert_eq!(gaps, vec![5.0, 10.0, 20.0, 40.0, 60.0, 60.0]);
        assert!(pair.terminal_reason().is_none(), "an unproved 401 is never a terminal proof");
        pair.answered("heartbeat");
        assert_eq!(pair.held_for("heartbeat"), 0.0);
    }

    #[test]
    fn rp80_a_lane_backing_off_to_register_again_ends_when_another_thread_gets_a_proved_401() {
        // RP80 — 물러서는 동안 다른 스레드가 검증된 401(J6)을 받았다: 그 뒤 등록 요청 0건, 종료 0
        let srv = start(|_, _| Some(answer(400, r#"{"error": "no"}"#)));
        let clock = crate::gate::testkit::ManualClock::new(1000.0);
        let pair = test_pair("rp80", &clock);
        let client = WorkerClient::new(&srv.url(), "tok").unwrap();
        let h = handoff(&srv.url(), false);
        let mut logs = Vec::new();
        let mut waits = 0usize;
        let mut execve = |_: &CString, _: &[CString], _: &[CString]| io::Error::other("no exec");
        let mut log = |m: &str| logs.push(m.to_string());
        let other = pair.clone();
        let mut wait = |_: Duration| {
            waits += 1;
            // 다른 레인의 heartbeat 가 검증된 401 을 받았다
            if waits == 1 {
                assert!(other.refused_running(&refusal(401, Some(true), "{}"), None));
                false
            } else {
                true // 변이가 끝내는 중을 못 보면 다음 물러섬에서 멈춤 신호로 끝난다
            }
        };
        let mut env = StartEnv { restarted_at: None, now: 1_000_000.0, environ: vec![], execve: &mut execve, log: &mut log, wait: &mut wait };
        let got = register_paired(&client, Some(&pair), &h, "build-02", &mut env, None, &[], &[]);
        assert_eq!(got.unwrap_err(), Exit::new(0, ""));
        assert_eq!(waits, 1);
        assert_eq!(srv.requests().len(), 1, "a registration was sent after the proved 401");
        assert_eq!(pair.finishing().as_deref(), Some("token_rejected"));
        assert!(matches!(pair.gate.ensure(None), Err(crate::gate::GateError::Closed(_))), "the gate must close when finishing begins");
    }

    #[test]
    fn pair_the_verdict_table_follows_the_j_rows() {
        // RP63 ~ RP69 의 판정 표 — 증명 여부가 같은 거절의 길을 가른다
        use crate::gate::Verdict::*;
        let clock = crate::gate::testkit::ManualClock::new(1000.0);
        let pair = test_pair("rp66", &clock);
        let bad_mac = r#"{"code": "pair_proof_invalid", "reason": "bad_mac"}"#;
        let rows: Vec<(u16, Option<bool>, &str, bool, crate::gate::Verdict)> = vec![
            (401, Some(true), "{}", false, J6),
            (401, Some(false), "{}", true, J6u),
            (401, None, "{}", true, J6u),
            (409, Some(true), r#"{"code": "session_fenced"}"#, false, J12),
            (409, Some(false), r#"{"code": "session_fenced"}"#, false, J12u),
            (403, Some(true), bad_mac, true, J7),
            (403, Some(false), bad_mac, true, J7u),
            (403, Some(true), r#"{"code": "pair_proof_invalid", "reason": "expired"}"#, true, J8),
            (403, Some(true), r#"{"code": "pair_proof_invalid", "reason": "reused"}"#, true, J8),
            (409, Some(true), r#"{"code": "pool_mismatch"}"#, true, J9),
            (409, Some(false), r#"{"code": "pool_mismatch"}"#, true, J9u),
            (409, Some(true), r#"{"code": "protocol_required"}"#, true, Jproto),
            (409, Some(false), r#"{"code": "protocol_required"}"#, true, J13),
            (400, None, "{}", true, J13),
            (422, Some(true), "{}", true, J13),
            (403, Some(true), bad_mac, false, Today),
            (500, None, "{}", true, Today),
        ];
        for (status, proved, body, registering, want) in rows {
            let got = pair.verdict(&refusal(status, proved, body), registering);
            assert_eq!(got, want, "{status} {proved:?} {body} registering={registering}");
        }
    }

    #[test]
    fn pair_the_same_warning_is_said_once_and_again_after_600_seconds() {
        let clock = crate::gate::testkit::ManualClock::new(1000.0);
        let (pair, lines) = test_pair_logged("rp67", &clock);
        let e = refusal(401, Some(false), "{}");
        let said = || lines.lock().unwrap().iter().filter(|l| l.contains("without proof")).count();
        pair.refused_running(&e, None);
        pair.refused_running(&e, None);
        assert_eq!(said(), 1);
        clock.advance(599.0);
        pair.refused_running(&e, None);
        assert_eq!(said(), 1);
        clock.advance(2.0);
        pair.refused_running(&e, None);
        assert_eq!(said(), 2);
    }

    #[test]
    fn rp79_the_finishing_line_is_said_once_for_all_lanes() {
        let clock = crate::gate::testkit::ManualClock::new(1000.0);
        let (pair, lines) = test_pair_logged("rp79", &clock);
        assert!(pair.refused_running(&refusal(401, Some(true), "{}"), None));
        for _ in 0..4 {
            pair.say_finishing(2);
        }
        let finishing = lines.lock().unwrap().iter().filter(|l| l.starts_with("stopping:")).count();
        assert_eq!(finishing, 1);
        // 같은 검증된 401 을 또 받아도 끝내는 중은 한 번이다
        assert!(pair.refused_running(&refusal(401, Some(true), "{}"), None));
        let proved = lines.lock().unwrap().iter().filter(|l| l.contains("proved it")).count();
        assert_eq!(proved, 1);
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
                r#"{{"accept_any": true, "configured_server": "", "helper": {{"argv": ["/nonexistent-helper"], "tail": ["worker"]}}, "#,
                r#""data_dir": "{}", "follow_tail": null, "following": false, "#,
                r#""git_fetch_timeout_seconds": 600, "grace_seconds": 2, "#,
                r#""host": {{"gpu": "auto", "history_samples": 60, "interval_seconds": 5, "top_processes": 5}}, "#,
                r#""keep_workspace_on_failure": false, "lanes": 1, "name": "build-02", "once": {}, "pair_secret": "", "#,
                r#""pool": "mac", "python": "3.11.15", "repos": [], "#,
                r#""restart": {{"argv": ["/py"], "drop_env": [], "stamp_env": "RCM_WORKER_RESTARTED_AT"}}, "#,
                r#""server": "{}", "server_name": "", "token": "tok", "tree_cache_max_bytes": 4294967296}}"#
            ),
            // Windows 경로의 역슬래시는 JSON 에서 이스케이프해야 한다
            data.display().to_string().replace('\\', "\\\\"),
            once,
            server
        );
        let mut h = handoff::parse_for(&text, false).unwrap(); // 시험의 문서는 POSIX 꼴이다
        h.configured_server = server.to_string();
        h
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

    #[cfg(unix)]
    #[test]
    fn rw10_rl14_a_tree_job_runs_end_to_end_in_pythons_request_order() {
        use crate::tar::tests::{gzip, tar_bytes};
        let script = b"#!/bin/sh\necho \"hi $N\"\n".to_vec();
        let tarball = gzip(&tar_bytes(&[("run.sh".into(), b'0', 0o755, script, String::new())]));
        let srv = job_server(claim_answer(r#"["/bin/sh", "run.sh"]"#, ""), tarball);
        let data = tmp("e2e");
        let (w, logs) = worker_at(&srv.url(), &data, true);
        assert_eq!(run_worker(&w), Ok(0));
        // 골든 success.jsonl 의 순서 — heartbeat 는 따로 돈다. 등록 뒤 레인이 뜨기 전에 명세를 다시
        // 받아 능력 보고를 보낸다(PR5, Python `measure_and_report`). phase 는 보내는 스레드가 마지막
        // 값만 보내므로 스냅샷 GET 과 앞뒤가 바뀌거나 하나로 합쳐질 수 있다(Python 도 같다) — phase 는
        // 따로 본다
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
                "GET /worker/spec?pool=mac",
                "POST /worker/capabilities",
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

    #[cfg(unix)]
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

    #[cfg(unix)]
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

    #[cfg(unix)]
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

    #[cfg(unix)]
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
            ran: Mutex::new(None),
            last_wake: Mutex::new(0.0),
        });
        let mut st = w.st.lock().unwrap();
        st.observers.insert(job_id, o.clone());
        st.senders.insert(job_id, sender);
        o
    }

    #[test]
    fn rw15_rl10_rl35_the_w4_table_stops_only_what_it_must() {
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
    fn rw15_rl21_rl35_the_heartbeat_answer_closes_jobs_through_the_w4_table() {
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

    #[cfg(unix)]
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

    /// `at` 자리에 panic 을 하나 건 워커로 잡 #`id` 하나를 `--once` 로 돌린다
    fn faulted(at: &[&'static str], tag: &str, id: i64) -> (Arc<Worker>, Logs, crate::http::testserver::Server, Result<i32, Exit>) {
        use crate::tar::tests::{gzip, tar_bytes};
        let tarball = gzip(&tar_bytes(&[("run.sh".into(), b'0', 0o755, b"#!/bin/sh\necho hi\n".to_vec(), String::new())]));
        let claim = claim_answer(r#"["/bin/sh", "run.sh"]"#, "").replacen(r#""id": 1"#, &format!(r#""id": {id}"#), 1);
        let srv = job_server(claim, tarball);
        let data = tmp(tag);
        let (w, logs) = worker_at(&srv.url(), &data, true);
        *lock(&w.fault_at) = at.to_vec();
        let exit = run_worker(&w);
        (w, logs, srv, exit)
    }

    fn finish_body(srv: &crate::http::testserver::Server) -> Option<Value> {
        let reqs = srv.requests();
        let fin = reqs.iter().find(|r| r.request_line().starts_with("POST /worker/jobs/1/finish"))?;
        Some(json::parse(&String::from_utf8(fin.body.clone()).unwrap()).unwrap())
    }

    fn left_the_heartbeat(w: &Arc<Worker>, job: u64) -> bool {
        wait_until(10.0, || {
            let st = w.st();
            !st.running.contains_key(&job) && !st.observers.contains_key(&job)
        })
    }

    #[test]
    fn rw4_p3r1_1_a_panic_before_the_launch_closes_the_job_as_a_worker_error() {
        // P3 1라운드 #1 — run_one 안의 panic: Python `run_claimed` 의 바깥 except 처럼 잡을
        // `worker error: <종류>` failed 로 닫는다. 띄우기 전이니 그룹은 없다. running · 관찰자에서 빠진다
        let (w, logs, srv, exit) = faulted(&["run"], "panic-run", 1);
        assert_eq!(exit, Ok(0));
        let fin = finish_body(&srv).expect("the job was left running");
        assert_eq!(fin.get("outcome").and_then(Value::as_str), Some("failed"), "{fin:?}");
        assert_eq!(fin.get("summary").and_then(Value::as_str), Some("worker error: panic"), "{fin:?}");
        assert_eq!(fin.get("group_gone"), Some(&Value::Bool(true)), "{fin:?}");
        let logs = logs.lock().unwrap().clone();
        assert!(logs.iter().any(|l| l == "lane 1: #1 worker error: panic"), "{logs:?}");
        assert!(left_the_heartbeat(&w, 1), "the job stayed in running");
        let _ = std::fs::remove_dir_all(w.data());
    }

    #[cfg(unix)]
    #[test]
    fn rw4_p3r1_1_b_a_panic_after_the_run_sends_the_result_the_runner_had() {
        // P3 1라운드 #1 — 러너가 결과를 낸 뒤의 panic: Python 처럼 그 결과(성공 · 종료 코드 0)를
        // 보낸다(변이 safety-net-drops-the-result 의 짝). 버리면 끝난 잡이 실패로 남는다
        let (w, _logs, srv, exit) = faulted(&["ran"], "panic-ran", 1);
        assert_eq!(exit, Ok(0));
        let fin = finish_body(&srv).expect("the job was left running");
        assert_eq!(fin.get("outcome").and_then(Value::as_str), Some("succeeded"), "{fin:?}");
        assert_eq!(fin.get("exit_code").and_then(Value::as_py_int), Some(0), "{fin:?}");
        assert!(left_the_heartbeat(&w, 1), "the job stayed in running");
        let _ = std::fs::remove_dir_all(w.data());
    }

    #[cfg(unix)]
    #[test]
    fn rw4_p3r1_1_c_a_panic_inside_finish_before_the_record_still_closes_the_job() {
        // P3 1라운드 #1 — finish 가 `finish_sent` 를 켠 뒤 기록을 큐에 적기 전에 panic: 기록이 없으니
        // 보낸 것이 아니다. 다시 닫는다
        let (w, _logs, srv, exit) = faulted(&["finish"], "panic-finish", 1);
        assert_eq!(exit, Ok(0));
        let fin = finish_body(&srv).expect("the job was left running");
        assert_eq!(fin.get("outcome").and_then(Value::as_str), Some("succeeded"), "{fin:?}");
        assert!(left_the_heartbeat(&w, 1), "the job stayed in running");
        let _ = std::fs::remove_dir_all(w.data());
    }

    #[test]
    fn rw4_p3r1_1_d_a_panic_before_the_job_has_a_queue_drops_it_from_running() {
        // P3 1라운드 #1 — 보고 큐 · 관찰자를 만들기 전의 panic: 닫을 큐가 없다. running 에서 빼
        // heartbeat 이 그 잡을 영영 싣지 않게 한다(서버는 빠진 잡을 닫는다)
        let (w, logs, _srv, exit) = faulted(&["open"], "panic-open", 1);
        assert_eq!(exit, Ok(0));
        let logs = logs.lock().unwrap().clone();
        assert!(logs.iter().any(|l| l == "lane 1: #1 worker error: panic"), "{logs:?}");
        assert!(left_the_heartbeat(&w, 1), "the job stayed in running");
        assert!(!w.st().senders.contains_key(&1));
        let _ = std::fs::remove_dir_all(w.data());
    }

    #[test]
    fn rw4_p3r1_3_a_lane_thread_panic_stops_the_worker_with_exit_1() {
        // P3 1라운드 #3 — 잡 바깥(레인 고리)의 panic 은 레인을 조용히 죽이지 않는다: 한 줄을 남기고
        // 워커가 멈추며 종료 1(Python 의 처리되지 않은 예외와 같은 코드)이다. 감독자가 다시 띄운다
        use crate::tar::tests::{gzip, tar_bytes};
        let srv = job_server(claim_answer(r#"["/bin/true"]"#, ""), gzip(&tar_bytes(&[])));
        let data = tmp("panic-lane");
        let (w, logs) = worker_at(&srv.url(), &data, false);
        *lock(&w.fault_at) = vec!["lane"];
        assert_eq!(run_worker(&w), Ok(1));
        let logs = logs.lock().unwrap().clone();
        assert!(logs.iter().any(|l| l == "lane 1: panic outside a job — stopping the worker (exit 1)"), "{logs:?}");
        assert_eq!(logs.last().map(String::as_str), Some("stopped"), "{logs:?}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw4_p3r1_7_a_negative_job_id_never_enters_running() {
        // P3 1라운드 #7 — 음수 잡 id 의 claim 답은 「잡 id 없음」으로 버린다. `id as u64` 로 running
        // 에 넣으면 빼는 쪽(spec_from_claim 의 거름)이 없어 heartbeat 에 영영 남는다
        let (w, logs, _srv, exit) = faulted(&["none"], "negative-id", -1);
        assert_eq!(exit, Ok(0));
        let logs = logs.lock().unwrap().clone();
        assert!(logs.iter().any(|l| l == "lane 1: claim answer without a job id — ignoring"), "{logs:?}");
        assert!(w.st().running.is_empty(), "{:?}", w.st().running);
        let _ = std::fs::remove_dir_all(w.data());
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
    fn rw1_m5tb_rl45_a_recheck_that_confirms_the_group_gone_sends_the_narrow_finish_for_the_dead_session() {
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

    // ── M5u PR4 넷째 라운드: 남은 프로토콜 고리 변이 (§7.5) ──

    /// 손으로 미는 시계 — 벽시계와 단조 시계가 `advance` 로만 간다. `calls` 는 단조 시계를 부른 수
    struct Hand {
        t: Mutex<(f64, f64)>,
        calls: AtomicI64,
    }

    impl Hand {
        fn advance(&self, dt: f64) {
            let mut t = self.t.lock().unwrap();
            t.0 += dt;
            t.1 += dt;
        }
        fn calls(&self) -> i64 {
            self.calls.load(Ordering::SeqCst)
        }
    }

    fn hand_clock(wall: f64) -> (Clock, Arc<Hand>) {
        let hand = Arc::new(Hand { t: Mutex::new((wall, 1000.0)), calls: AtomicI64::new(0) });
        let (a, b) = (hand.clone(), hand.clone());
        let clock = Clock {
            wall: Box::new(move || a.t.lock().unwrap().0),
            mono: Box::new(move || {
                b.calls.fetch_add(1, Ordering::SeqCst);
                b.t.lock().unwrap().1
            }),
        };
        (clock, hand)
    }

    /// 조건이 참이 될 때까지, 많아야 `bound` 초. 시간을 단언하지 않는다 — 넘으면 거짓을 돌려준다
    fn wait_until(bound: f64, f: impl Fn() -> bool) -> bool {
        let until = std::time::Instant::now() + Duration::from_secs_f64(bound);
        while !f() {
            if std::time::Instant::now() >= until {
                return false;
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        true
    }

    /// 죽은 세션 D 하나에 끝난 잡 여럿 — 잡마다 finish 가 큐에 있고 로그 한 줄을 아직 보내지 않았다
    fn dead_session_jobs(data: &Path, url: &str, ended_at: f64, jobs: &[u64]) -> String {
        let sid = crate::client::session_id();
        let owner = session::owner_of(url, "", "build-02");
        let s = SessionDir::prepare(data, &sid, owner, 2.0, Notes::new(Arc::new(|_: &str| {}))).unwrap();
        for job in jobs {
            let ob = JobOutbox::new(Some(s.job_dir(*job)));
            ob.append(format!("job {job}\n").as_bytes());
            {
                let mut st = ob.state();
                st.finish = Some(json::object(vec![
                    ("outcome", Value::Str("succeeded".into())),
                    ("exit_code", Value::Int(0)),
                    ("summary", Value::Null),
                    ("summary_code", Value::Null),
                    ("summary_args", Value::Null),
                    ("group_gone", Value::Null),
                    ("artifacts", Value::Null),
                    ("log_bytes", Value::Int(6)),
                    ("finished_at", Value::Str(session::iso_exact(ended_at))),
                ]));
                st.ended_at = Some(ended_at);
            }
            ob.save();
            ob.close();
        }
        drop(s);
        sid
    }

    fn worker_with_clock(url: &str, data: &Path, clock: Clock) -> (Arc<Worker>, Logs) {
        let logs: Logs = Arc::new(Mutex::new(Vec::new()));
        let l2 = logs.clone();
        let mut client = WorkerClient::new(url, "tok").unwrap();
        client.pool = Some("mac".into());
        let w = Worker::new(
            loop_handoff(url, data, false),
            client,
            "build-02".into(),
            Arc::new(move |m: &str| l2.lock().unwrap().push(m.to_string())),
            clock,
        );
        (w, logs)
    }

    #[test]
    fn rp104_a_paired_worker_does_not_drain_for_a_moved_notice_that_cannot_prove_itself() {
        // 리뷰 4 MED 3 — 짝지은 워커는 알림의 주소가 hello 를 통과해야 옮긴다(Python 과 같다)
        let srv = start(|_, _| Some(answer(200, "{}")));
        let data = tmp("rp104");
        let clock = crate::gate::testkit::ManualClock::new(1000.0);
        let (mut w, _) = worker_at(&srv.url(), &data, false);
        let (pair, said) = test_pair_logged("rp104", &clock);
        Arc::get_mut(&mut w).unwrap().pair = Some(pair);
        w.note_moved("http://127.0.0.1:9");
        assert!(w.drain.moved_to().is_none(), "drained for an address that did not prove itself");
        assert!(!data.join(MOVED_FILE).exists(), "wrote server-moved.json for an unproved address");
        assert!(said.lock().unwrap().iter().any(|l| l.contains("does not prove")), "{:?}", said.lock().unwrap());
    }

    #[test]
    fn rp104_b_a_paired_worker_follows_a_moved_notice_that_proves_itself() {
        // 리뷰 5 LOW 2 — 증명하는 서버로의 알림은 따른다: 드레인을 시작하고 `server-moved.json` 을 쓴다
        use crate::pairing::{derive_pair_secret, hello_mac};
        let pair_id = "00112233445566778899aabbccddeeff";
        let k = derive_pair_secret(&[0x0b; 32], pair_id);
        let challenge = format!("1764115200.0011223344556677.{}", "ab".repeat(32));
        let proving = start(move |req, _| {
            let doc = json::parse(std::str::from_utf8(&req.body).unwrap_or("")).unwrap_or(Value::Null);
            let text = |key: &str| doc.get(key).and_then(Value::as_str).unwrap_or("").to_string();
            let mac = hello_mac(&k, pair_id, &text("nonce"), &text("dialed"), &challenge);
            Some(answer(200, &format!(r#"{{"v": 1, "challenge": "{challenge}", "mac": "{mac}"}}"#)))
        });
        let srv = start(|_, _| Some(answer(200, "{}")));
        let data = tmp("rp104b");
        let clock = crate::gate::testkit::ManualClock::new(1000.0);
        let (mut w, _) = worker_at(&srv.url(), &data, false);
        Arc::get_mut(&mut w).unwrap().pair = Some(test_pair("rp104b", &clock));
        w.note_moved(&proving.url());
        assert_eq!(w.drain.moved_to().as_deref(), Some(proving.url().as_str()));
        assert!(data.join(MOVED_FILE).exists(), "no server-moved.json for an address that proved itself");
    }

    #[test]
    fn rp104_c_an_address_that_did_not_prove_itself_is_not_asked_again_within_the_warning_window() {
        // 리뷰 5 LOW 3 — heartbeat 마다 10초짜리 hello 를 같은 주소에 보내지 않는다
        let hellos = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let counted = hellos.clone();
        let refusing = start(move |_, _| {
            counted.fetch_add(1, std::sync::atomic::Ordering::SeqCst);
            Some(answer(500, "{}"))
        });
        let clock = crate::gate::testkit::ManualClock::new(1000.0);
        let pair = test_pair("rp104c", &clock);
        assert!(!pair.proves_move(&refusing.url()));
        assert!(!pair.proves_move(&refusing.url()));
        assert_eq!(hellos.load(std::sync::atomic::Ordering::SeqCst), 1, "asked the same address twice");
        clock.advance(crate::gate::WARN_REPEAT_SECONDS + 1.0);
        assert!(!pair.proves_move(&refusing.url()));
        assert_eq!(hellos.load(std::sync::atomic::Ordering::SeqCst), 2, "never asked again after the window");
    }

    // ── M13 PR3: 다시 찾기 · 프로세스 안의 옮김(RP94 ~ RP105) ──

    const PAIR_ID: &str = "00112233445566778899aabbccddeeff";

    fn pair_secret_text() -> String {
        use crate::pairing::{derive_pair_secret, format_pair_secret};
        format_pair_secret(PAIR_ID, &derive_pair_secret(&[0x0b; 32], PAIR_ID))
    }

    /// 같은 신원을 증명하는 가짜 서버 — hello 에 맞는 MAC 을 내고 그 밖의 길은 `other` 가 답한다
    fn proving_server(other: impl Fn(&str) -> Option<Vec<u8>> + Send + 'static) -> crate::http::testserver::Server {
        use crate::pairing::{derive_pair_secret, hello_mac};
        let k = derive_pair_secret(&[0x0b; 32], PAIR_ID);
        let challenge = format!("1764115200.0011223344556677.{}", "ab".repeat(32));
        start(move |req, _| {
            if path_of(req) == "/pair/hello" {
                let doc = json::parse(std::str::from_utf8(&req.body).unwrap_or("")).unwrap_or(Value::Null);
                let text = |key: &str| doc.get(key).and_then(Value::as_str).unwrap_or("").to_string();
                let mac = hello_mac(&k, PAIR_ID, &text("nonce"), &text("dialed"), &challenge);
                return Some(answer(200, &format!(r#"{{"v": 1, "challenge": "{challenge}", "mac": "{mac}"}}"#)));
            }
            other(&path_of(req))
        })
    }

    struct Disc {
        w: Arc<Worker>,
        data: PathBuf,
        launches: PathBuf,
        urls: PathBuf,
        logs: Logs,
        map: Arc<crate::gate::testkit::AddressMap>,
        clock: crate::gate::testkit::ManualClock,
        /// 도우미 대역이 도는 동안 병렬로 도는 다른 시험의 `helper::stop_all` 이 그것을 거두지 못하게 한다.
        /// 거둬진 대역은 시작 줄을 적지도 답하지도 못해 시험이 엉뚱한 값을 본다(RP209 의 `last_ok` 0 · RP98 의 hello 0)
        _gate: helper::GateHold,
    }

    impl Disc {
        fn launches(&self) -> usize {
            std::fs::read_to_string(&self.launches).map_or(0, |t| t.lines().count())
        }
        fn offer(&self, urls: &[&str]) {
            let quoted: Vec<String> = urls.iter().map(|u| format!("\"{u}\"")).collect();
            std::fs::write(&self.urls, quoted.join(",")).unwrap();
        }
        fn beat(&self, n: usize) {
            for _ in 0..n {
                self.w.heartbeat_once();
            }
        }
        fn said(&self, needle: &str) -> usize {
            self.logs.lock().unwrap().iter().filter(|l| l.contains(needle)).count()
        }
    }

    /// 짝지은 워커 하나 — `server` 는 `configured` 로 적힌 주소, 길은 시험의 주소 지도가 잇는다. 도우미는
    /// 부른 횟수를 적고 `urls` 파일의 주소를 `found` 로 답하는 셸이다
    fn disc_rig(tag: &str, server: &str, configured: &str, real: &[(&str, std::net::SocketAddr)], blocked: &[&str]) -> Disc {
        disc_rig_with(tag, server, configured, real, blocked, None)
    }

    /// `script` 는 도우미 대역의 셸 본문 — 없으면 부른 횟수를 적고 `urls` 의 주소를 `found` 로 답한다
    fn disc_rig_with(tag: &str, server: &str, configured: &str, real: &[(&str, std::net::SocketAddr)], blocked: &[&str], script: Option<String>) -> Disc {
        disc_rig_full(tag, server, configured, real, blocked, script, false)
    }

    fn disc_rig_full(tag: &str, server: &str, configured: &str, real: &[(&str, std::net::SocketAddr)], blocked: &[&str], script: Option<String>, once: bool) -> Disc {
        disc_rig_clocked(tag, server, configured, real, blocked, script, once, Clock::default())
    }

    #[allow(clippy::too_many_arguments)]
    fn disc_rig_clocked(tag: &str, server: &str, configured: &str, real: &[(&str, std::net::SocketAddr)], blocked: &[&str], script: Option<String>, once: bool, worker_clock: Clock) -> Disc {
        let gate_hold = helper::hold_gate();
        let data = tmp(tag);
        let launches = data.join("helper-launches.txt");
        let urls = data.join("helper-urls.txt");
        std::fs::write(&urls, "").unwrap();
        let map = crate::gate::testkit::AddressMap::new();
        for (from, to) in real {
            map.add(from, *to);
        }
        for b in blocked {
            map.block(b);
        }
        let clock = crate::gate::testkit::ManualClock::new(1000.0);
        let opts = GateOptions { clock: clock.clock(), resolve: None, recheck_wait: None };
        let gate = Gate::new(server, &pair_secret_text(), Link::new(map.connect_fn()), opts).unwrap();
        let client = WorkerClient::new(server, "tok").unwrap().with_gate(gate);
        let logs: Logs = Arc::new(Mutex::new(Vec::new()));
        let l2 = logs.clone();
        let mut h = loop_handoff(server, &data, once);
        h.pair_secret = pair_secret_text();
        h.configured_server = configured.to_string();
        // 기본 대역은 `discover` 만 센다 — 등록 뒤에 뜨는 `ssh` 는 `done` 으로만 답한다(M13 PR4)
        let script = script.unwrap_or_else(|| {
            format!(
                "read start; case \"$start\" in *discover*) echo x >> {}; printf '{{\"v\":1,\"type\":\"found\",\"urls\":[%s]}}\\n' \"$(cat {})\";; *) printf '{{\"v\":1,\"type\":\"done\",\"ok\":true,\"line\":\"x\"}}\\n';; esac",
                launches.display(),
                urls.display()
            )
        });
        h.helper = handoff::Helper { argv: vec!["/bin/sh".into(), "-c".into(), script, "helper-double".into()], tail: vec!["worker".into()] };
        let w = Worker::new(h, client, "build-02".into(), Arc::new(move |m: &str| l2.lock().unwrap().push(m.to_string())), worker_clock);
        w.discover_inline.store(true, Ordering::SeqCst);
        w.ssh_inline.store(true, Ordering::SeqCst);
        Disc { w, data, launches, urls, logs, map, clock, _gate: gate_hold }
    }

    fn registering(path: &str) -> Option<Vec<u8>> {
        start_answer(path, 5).or_else(|| Some(answer(200, "{}")))
    }

    #[cfg(unix)]
    #[test]
    fn rp94_five_lost_contacts_in_a_row_start_the_discover_helper_and_one_proved_address_is_followed() {
        let b = proving_server(registering);
        let a = start(|_, _| Some(answer(200, "{}")));
        let d = disc_rig("rp94", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr()), ("192.0.2.20:8787", b.addr())], &["192.0.2.10:8787"]);
        d.offer(&["http://192.0.2.20:8787"]);
        d.beat(5);
        assert_eq!(d.launches(), 0, "asked the helper before the fifth failure had passed");
        d.beat(1);
        assert_eq!(d.launches(), 1);
        assert_eq!(d.said("server moved: http://192.0.2.10:8787 → http://192.0.2.20:8787"), 1, "{:?}", d.logs.lock().unwrap());
        assert_eq!(d.w.current_server(), "http://192.0.2.20:8787");
        // 옮긴 뒤 B 에 등록했다 — 첫 요청은 hello 다
        let reqs = b.requests();
        assert_eq!(reqs[0].request_line().split(' ').nth(1), Some("/pair/hello"));
        assert!(reqs.iter().any(|r| path_of(r) == "/worker/register"), "{:?}", reqs.iter().map(|r| r.request_line().to_string()).collect::<Vec<_>>());
        let _ = std::fs::remove_dir_all(&d.data);
    }

    // ── M13 PR4: 도우미 `ssh`(RP132 · RP209) ──

    /// 도우미 대역 — 받은 시작 메시지를 `starts` 에 적고 `done` 으로 답한다
    fn ssh_double(tag: &str) -> (String, PathBuf, PathBuf) {
        let dir = tmp(tag);
        let starts = dir.join("helper-starts.txt");
        let script = format!("read start; echo \"$start\" >> {}; printf '{{\"v\":1,\"type\":\"done\",\"ok\":true,\"line\":\"x\"}}\\n'", starts.display());
        (script, dir, starts)
    }

    /// 종류가 `ssh` 인 시작 메시지의 줄들
    fn ssh_starts(starts: &Path) -> Vec<String> {
        std::fs::read_to_string(starts).unwrap_or_default().lines().map(|l| l.replace(' ', "")).filter(|l| l.contains("\"kind\":\"ssh\"")).collect()
    }

    #[cfg(unix)]
    #[test]
    fn rp132_the_ssh_helper_starts_once_after_the_registration_not_at_every_heartbeat() {
        // RP132 — 등록하고 heartbeat 를 열 번 보낸다(도우미 대역) → `ssh` 를 띄운 횟수가 1
        let a = proving_server(registering);
        let (script, dir, starts) = ssh_double("rp132-sh");
        let d = disc_rig_with("rp132", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr())], &[], Some(script));
        assert!(d.w.register_running().is_ok());
        d.beat(10);
        assert_eq!(ssh_starts(&starts).len(), 1, "{:?}", ssh_starts(&starts));
        let _ = std::fs::remove_dir_all(&d.data);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn rp132_b_an_unregistered_or_once_worker_never_starts_the_ssh_helper() {
        let a = proving_server(registering);
        let (script, dir, starts) = ssh_double("rp132b-sh");
        let d = disc_rig_with("rp132b", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr())], &[], Some(script));
        d.beat(3); // 등록하지 않았다
        assert!(ssh_starts(&starts).is_empty());
        let (script, dir2, starts2) = ssh_double("rp132c-sh");
        let once = disc_rig_full("rp132c", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr())], &[], Some(script), true);
        assert!(once.w.register_running().is_ok());
        once.beat(3);
        assert!(ssh_starts(&starts2).is_empty());
        for p in [&d.data, &once.data, &dir, &dir2] {
            let _ = std::fs::remove_dir_all(p);
        }
    }

    #[cfg(unix)]
    #[test]
    fn rp209_last_ok_is_the_last_heartbeat_the_main_computer_accepted_not_a_hello() {
        // RP209 — heartbeat 하나가 2xx 를 받은 뒤 3시간 동안 hello 만 통과하고 heartbeat 는 MAC 없는 401 을 받는다.
        // 그 뒤 뜬 도우미의 `last_ok` 는 그 하나의 heartbeat 를 보낸 시각이다
        let wall = Arc::new(Mutex::new(1_764_800_000.0f64));
        let w1 = wall.clone();
        let clock = Clock { wall: Box::new(move || *w1.lock().unwrap()), mono: Box::new(runner::monotonic) };
        let refuse = Arc::new(AtomicBool::new(false));
        let r2 = refuse.clone();
        let a = proving_server(move |path| {
            if path == "/worker/heartbeat" && r2.load(Ordering::SeqCst) {
                return Some(answer(401, r#"{"error": "unauthorized"}"#));
            }
            registering(path)
        });
        let (script, dir, starts) = ssh_double("rp209-sh");
        let d = disc_rig_clocked("rp209", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr())], &[], Some(script), false, clock);
        assert!(d.w.register_running().is_ok());
        d.beat(1); // 2xx — 이 시각이 `last_ok` 다
        refuse.store(true, Ordering::SeqCst);
        for _ in 0..3 {
            *wall.lock().unwrap() += 3600.0;
            d.clock.advance(3600.0); // 관문의 hello 는 계속 통과한다
            d.beat(1);
        }
        // hello 도 heartbeat 가 아닌 다른 요청(보고 · claim)의 2xx 도 `last_ok` 를 밀지 못한다 — 그런 2xx 는
        // 세션 쪽 `ok_at` 만 민다
        let later = *wall.lock().unwrap() + 7200.0;
        d.w.mark_ok(later, d.w.mono());
        d.w.ssh_now();
        let all = ssh_starts(&starts);
        let line = all.last().expect("a start message");
        assert!(line.contains("\"last_ok\":1764800000"), "{line}");
        let _ = std::fs::remove_dir_all(&d.data);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(unix)]
    #[test]
    fn rp130_b_the_cleanup_call_site_gives_the_helper_no_deadline() {
        // RP130 — 치우기를 부르는 자리(`cleanup_now`)가 도우미에 주는 시한이 없다. 시한을 주는 줄이 고쳐지면
        // (예: 120초) 이 시험이 깨진다. 짧은 대역이 끝난 뒤 `run` 이 받은 시한을 본다
        let script = r#"read s; printf '{"v":1,"type":"done","ok":true,"line":"x"}\n'"#;
        let d = disc_rig_with("rp130b", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[], &[], Some(script.to_string()));
        assert_eq!(d.w.cleanup_now("left"), 0);
        let given = crate::helper::LAST_DEADLINE.with(|c| c.get()).expect("the cleanup helper was run");
        assert!(given >= Duration::from_secs(300), "the cleanup helper got a deadline of {given:?}");
        let _ = std::fs::remove_dir_all(&d.data);
    }

    #[cfg(unix)]
    #[test]
    fn rp206_b_a_report_thread_still_retrying_does_not_bring_worker_sessions_back_after_the_cleanup() {
        // RP206 — 검증된 401 로 끝내는 중에는 레인이 큐를 기다리지 않아 잡의 보내는 스레드가 아직 돈다. 그
        // 스레드가 실패한 finish 시도마다 `outbox.json` 을 다시 쓰면(부모 폴더를 만든다) 도우미가 옮긴
        // `worker-sessions` 가 되살아난다. 도우미 대역은 그 폴더를 지우고 3초 기다린다 — 그사이 쓰기가 없어야 한다
        let url = "http://127.0.0.1:9";
        let data = tmp("rp206b");
        let script = format!(
            "read s; rm -rf '{}'; sleep 3; printf '{{\"v\":1,\"type\":\"done\",\"ok\":true,\"line\":\"x\"}}\\n'",
            data.join(session::SESSIONS_DIR).display()
        );
        let mut h = loop_handoff(url, &data, false);
        h.helper = handoff::Helper { argv: vec!["/bin/sh".into(), "-c".into(), script, "helper-double".into()], tail: vec!["worker".into()] };
        let w = Worker::new(h, WorkerClient::new(url, "tok").unwrap(), "build-02".into(), Arc::new(|_: &str| {}), Clock::default());
        let owner = session::owner_of(url, "", "build-02");
        let s = SessionDir::prepare(&data, w.session_id(), owner, 2.0, Notes::new(Arc::new(|_: &str| {}))).unwrap();
        // 로그는 다 보냈고 finish 만 남은 큐
        let ob = Arc::new(JobOutbox::new(Some(s.job_dir(1))));
        ob.state().finish = Some(Value::Object(Vec::new()));
        ob.save();
        *lock(&w.session) = Some(s);
        let proc: Arc<dyn Proc> = Arc::clone(&w) as Arc<dyn Proc>;
        let sender = JobSender::new(proc, 1, ob, w.client.clone(), None, false);
        lock(&w.st).senders.insert(1, sender.clone());
        w.client.close_token(); // 검증된 401 뒤처럼 토큰 요청을 닫는다
        w.stopping.set();
        sender.start();
        assert_eq!(w.cleanup_now("token_rejected"), 0);
        assert!(!data.join(session::SESSIONS_DIR).exists(), "worker-sessions came back during the cleanup");
        assert!(!sender.alive(), "the report thread still runs after the cleanup");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[cfg(unix)]
    #[test]
    fn rp140_c_a_helper_ended_because_the_worker_stops_is_not_logged_as_a_timeout() {
        let d = disc_rig_with("rp140c", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[], &[], Some("read s; sleep 30".to_string()));
        d.w.stopping.set();
        d.w.ssh_now();
        let logs = d.logs.lock().unwrap().clone();
        assert!(logs.iter().any(|l| l.contains("ended because the worker is stopping")), "{logs:?}");
        assert!(!logs.iter().any(|l| l.contains("did not finish in time")), "{logs:?}");
        let _ = std::fs::remove_dir_all(&d.data);
    }

    #[test]
    fn rp95_four_lost_contacts_never_start_the_helper() {
        let a = start(|_, _| Some(answer(200, "{}")));
        let d = disc_rig("rp95", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr())], &["192.0.2.10:8787"]);
        d.beat(5); // 다섯 번째 호출의 시작에서는 실패가 넷이다
        assert_eq!(d.launches(), 0);
        let _ = std::fs::remove_dir_all(&d.data);
    }

    #[test]
    fn rp107_b_a_once_worker_never_starts_the_discover_helper() {
        // 스펙 §4.6 — `--once` 는 도우미를 띄우지 않는다. 연결 실패가 열 번 이어져도 부른 횟수는 0 이다
        let a = start(|_, _| Some(answer(200, "{}")));
        let d = disc_rig_full("rp107b", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr())], &["192.0.2.10:8787"], None, true);
        d.offer(&[]);
        d.beat(10);
        assert_eq!(d.launches(), 0);
        let _ = std::fs::remove_dir_all(&d.data);
    }

    #[test]
    fn rp95_b_a_success_in_between_starts_the_count_again() {
        // 넷 실패 · 성공 하나 · 넷 실패 — 이어서 다섯이 아니다
        let a = proving_server(registering);
        let d = disc_rig("rp95b", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr())], &["192.0.2.10:8787"]);
        d.beat(4);
        d.map.unblock("192.0.2.10:8787");
        d.clock.advance(120.0); // hello 물러섬이 끝난 뒤여야 성공이 나온다
        d.beat(1);
        d.map.block("192.0.2.10:8787");
        d.beat(5);
        assert_eq!(d.launches(), 0, "the failures before the success still counted");
        let _ = std::fs::remove_dir_all(&d.data);
    }

    #[test]
    fn rp99_b_loopback_means_localhost_127_x_and_ipv6_only() {
        for url in ["http://127.0.0.1:8787", "http://127.0.0.2:8787", "http://localhost:8787", "http://LOCALHOST:8787", "http://[::1]:8787"] {
            assert!(client::is_loopback(url), "{url}");
        }
        for url in ["http://192.0.2.10:8787", "http://10.0.0.5:8787", "http://my-mac.local:8787", "http://[2001:db8::1]:8787", "not a url"] {
            assert!(!client::is_loopback(url), "{url}");
        }
    }

    #[cfg(unix)]
    #[test]
    fn rp96_an_address_that_cannot_prove_itself_gets_no_token_and_the_worker_does_not_move() {
        // 잘못 구현해 위장 서버로 옮기면 그 서버와의 대화에서 멈출 수 있다 — 매달리지 않고 빨갛게 끝나게 안전망을 둔다
        // 단언이 먼저 실패해도 떨어질 때 깃발이 켜진다 — 안전망이 다른 시험까지 죽이지 않게
        struct Done(Arc<AtomicBool>);
        impl Drop for Done {
            fn drop(&mut self) {
                self.0.store(true, Ordering::SeqCst);
            }
        }
        let finished = Arc::new(AtomicBool::new(false));
        let flag = finished.clone();
        let _done = Done(finished.clone());
        std::thread::spawn(move || {
            for _ in 0..300 {
                std::thread::sleep(std::time::Duration::from_millis(100));
                if flag.load(Ordering::SeqCst) {
                    return;
                }
            }
            eprintln!("rp96: the worker hung after an unproved address (30s) — failing");
            std::process::abort();
        });
        let a = start(|_, _| Some(answer(200, "{}")));
        let impostor = start(|_, _| Some(answer(200, r#"{"v": 1, "challenge": "1764115200.0011223344556677.00", "mac": "00"}"#)));
        let d = disc_rig("rp96", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr()), ("192.0.2.30:8787", impostor.addr())], &["192.0.2.10:8787"]);
        d.offer(&["http://192.0.2.30:8787"]);
        d.beat(6);
        assert_eq!(d.launches(), 1);
        assert_eq!(d.w.current_server(), "http://192.0.2.10:8787");
        assert!(impostor.requests().iter().all(|r| r.header("authorization").is_none()));
        assert!(!d.data.join(MOVED_FILE).exists());
        assert!(!d.w.pair.as_ref().unwrap().reason().is_some_and(|r| r.starts_with("discovery_")), "a fixed address does not write a discovery reason");
        let _ = std::fs::remove_dir_all(&d.data);
    }

    #[cfg(unix)]
    #[test]
    fn rp97_two_proving_servers_are_ambiguous_and_an_auto_worker_writes_why() {
        let a = start(|_, _| Some(answer(200, "{}")));
        let b1 = proving_server(registering);
        let b2 = proving_server(registering);
        let rig = |tag: &str, configured: &str| {
            disc_rig(tag, "http://192.0.2.10:8787", configured, &[("192.0.2.10:8787", a.addr()), ("192.0.2.20:8787", b1.addr()), ("192.0.2.21:8787", b2.addr())], &["192.0.2.10:8787"])
        };
        let auto = rig("rp97a", "auto");
        auto.offer(&["http://192.0.2.20:8787", "http://192.0.2.21:8787"]);
        auto.beat(6);
        assert_eq!(auto.w.current_server(), "http://192.0.2.10:8787");
        assert_eq!(auto.w.pair.as_ref().unwrap().reason().as_deref(), Some("discovery_ambiguous"));
        let fixed = rig("rp97b", "http://192.0.2.10:8787");
        fixed.offer(&["http://192.0.2.20:8787", "http://192.0.2.21:8787"]);
        fixed.beat(6);
        assert!(!fixed.w.pair.as_ref().unwrap().reason().is_some_and(|r| r.starts_with("discovery_")));
        let none = rig("rp97c", "auto");
        none.offer(&[]);
        none.beat(6);
        assert_eq!(none.w.pair.as_ref().unwrap().reason().as_deref(), Some("discovery_none"));
        let _ = std::fs::remove_dir_all(&auto.data);
        let _ = std::fs::remove_dir_all(&fixed.data);
        let _ = std::fs::remove_dir_all(&none.data);
    }

    #[cfg(unix)]
    #[test]
    fn rp98_at_most_eight_candidates_get_a_hello() {
        let a = start(|_, _| Some(answer(200, "{}")));
        let counted = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let c2 = counted.clone();
        let many = start(move |_, _| {
            c2.fetch_add(1, Ordering::SeqCst);
            Some(answer(500, "{}"))
        });
        let ips: Vec<String> = (31..40).map(|n| format!("192.0.2.{n}:8787")).collect();
        let mut real: Vec<(&str, std::net::SocketAddr)> = vec![("192.0.2.10:8787", a.addr())];
        for ip in &ips {
            real.push((ip.as_str(), many.addr()));
        }
        let d = disc_rig("rp98", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &real, &["192.0.2.10:8787"]);
        let urls: Vec<String> = ips.iter().map(|i| format!("http://{i}")).collect();
        let refs: Vec<&str> = urls.iter().map(String::as_str).collect();
        d.offer(&refs);
        d.beat(6);
        assert_eq!(counted.load(Ordering::SeqCst), 8);
        let _ = std::fs::remove_dir_all(&d.data);
    }

    #[cfg(unix)]
    #[test]
    fn rp108_a_helper_that_never_answers_does_not_hold_the_heartbeat() {
        // RP108 — 다시 찾기는 따로 둔 스레드다: 도우미가 멈춰 있어도 heartbeat 는 곧 돌아온다. 돌아온 때
        // 도우미는 아직 돈다(`discovering`) — heartbeat 가 기다렸다면 시한(15초)이 끝나 거둬진 뒤다
        let a = start(|_, _| Some(answer(200, "{}")));
        let dir = tmp("rp108-sh");
        let release = dir.join("release");
        let started = dir.join("started");
        let script = format!("echo x >> {}; read start; while [ ! -e {} ]; do sleep 0.02; done", started.display(), release.display());
        let d = disc_rig_with("rp108", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr())], &["192.0.2.10:8787"], Some(script));
        d.w.discover_inline.store(false, Ordering::SeqCst);
        d.beat(6);
        assert!(wait_until(10.0, || started.exists()), "the helper never started");
        assert!(d.w.discovering.load(Ordering::SeqCst), "the heartbeat waited for the helper to end");
        std::fs::write(&release, "go").unwrap();
        assert!(wait_until(10.0, || !d.w.discovering.load(Ordering::SeqCst)));
        let _ = std::fs::remove_dir_all(&dir);
        let _ = std::fs::remove_dir_all(&d.data);
    }

    #[test]
    fn rp99_a_fixed_loopback_address_never_looks_for_the_server() {
        let gone = {
            let l = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
            l.local_addr().unwrap()
        };
        let url = format!("http://127.0.0.1:{}", gone.port());
        let d = disc_rig("rp99", &url, &url, &[], &[]);
        d.beat(12);
        assert_eq!(d.launches(), 0);
        let _ = std::fs::remove_dir_all(&d.data);
    }

    #[cfg(unix)]
    #[test]
    fn rp94_b_after_the_fifth_failure_it_looks_again_every_fifth() {
        let a = start(|_, _| Some(answer(200, "{}")));
        let d = disc_rig("rp94b", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr())], &["192.0.2.10:8787"]);
        d.offer(&[]);
        d.beat(6);
        assert_eq!(d.launches(), 1);
        d.beat(4);
        assert_eq!(d.launches(), 1, "asked again before five more failures");
        d.beat(1);
        assert_eq!(d.launches(), 2);
        let _ = std::fs::remove_dir_all(&d.data);
    }

    #[cfg(unix)]
    #[test]
    fn rp100_a_proved_move_keeps_the_process_the_session_and_writes_the_file() {
        use std::os::unix::fs::PermissionsExt;
        let a = start(|_, _| Some(answer(200, "{}")));
        let b = proving_server(registering);
        let d = disc_rig("rp100", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr()), ("192.0.2.20:8787", b.addr())], &[]);
        let session = d.w.session_id().to_string();
        assert!(d.w.note_moved_running("http://192.0.2.20:8787"));
        assert_eq!(d.w.session_id(), session);
        assert_eq!(d.w.client.session_id, session);
        let path = d.data.join(MOVED_FILE);
        assert_eq!(std::fs::metadata(&path).unwrap().permissions().mode() & 0o777, 0o600);
        let doc = json::parse(&std::fs::read_to_string(&path).unwrap()).unwrap();
        assert_eq!(doc.get("from").and_then(Value::as_str), Some("http://192.0.2.10:8787"));
        assert_eq!(doc.get("to").and_then(Value::as_str), Some("http://192.0.2.20:8787"));
        assert_eq!(doc.get("pair_id").and_then(Value::as_str), Some(PAIR_ID));
        assert!(!b.requests().iter().any(|r| r.header("authorization").is_some()), "the token went out before the hello");
        // 다음 토큰 요청은 B 로 가고 그 앞이 hello 다
        let _ = d.w.client.whoami();
        let lines: Vec<String> = b.requests().iter().map(|r| r.request_line().to_string()).collect();
        assert!(lines[0].starts_with("POST /pair/hello") && lines.iter().any(|l| l.contains("/api/whoami")), "{lines:?}");
        let _ = std::fs::remove_dir_all(&d.data);
    }

    #[test]
    fn rp102_the_from_text_is_the_configured_text_also_for_auto() {
        let a = start(|_, _| Some(answer(200, "{}")));
        let b = proving_server(registering);
        let d = disc_rig("rp102", "http://192.0.2.10:8787", "auto", &[("192.0.2.10:8787", a.addr()), ("192.0.2.20:8787", b.addr())], &[]);
        assert!(d.w.note_moved_running("http://192.0.2.20:8787"));
        let doc = json::parse(&std::fs::read_to_string(d.data.join(MOVED_FILE)).unwrap()).unwrap();
        assert_eq!(doc.get("from").and_then(Value::as_str), Some("auto"));
        let _ = std::fs::remove_dir_all(&d.data);
    }

    #[test]
    fn rp104_d_an_impostor_in_the_notice_gets_no_token_no_file_and_no_move() {
        let a = start(|_, _| Some(answer(200, "{}")));
        let impostor = start(|_, _| Some(answer(500, "{}")));
        let d = disc_rig("rp104d", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr()), ("192.0.2.40:8787", impostor.addr())], &[]);
        assert!(!d.w.note_moved_running("http://192.0.2.40:8787"));
        assert_eq!(d.w.current_server(), "http://192.0.2.10:8787");
        assert!(!d.data.join(MOVED_FILE).exists());
        assert!(impostor.requests().iter().all(|r| r.header("authorization").is_none()));
        let _ = std::fs::remove_dir_all(&d.data);
    }

    #[test]
    fn rp105_the_same_address_is_looked_at_again_after_five_seconds() {
        let clock = crate::gate::testkit::ManualClock::new(1000.0);
        let proving_now = Arc::new(AtomicBool::new(false));
        let flag = proving_now.clone();
        let hellos = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let counted = hellos.clone();
        let server = {
            use crate::pairing::{derive_pair_secret, hello_mac};
            let k = derive_pair_secret(&[0x0b; 32], PAIR_ID);
            let challenge = format!("1764115200.0011223344556677.{}", "ab".repeat(32));
            start(move |req, _| {
                counted.fetch_add(1, Ordering::SeqCst);
                if !flag.load(Ordering::SeqCst) {
                    return Some(answer(500, "{}"));
                }
                let doc = json::parse(std::str::from_utf8(&req.body).unwrap_or("")).unwrap_or(Value::Null);
                let text = |key: &str| doc.get(key).and_then(Value::as_str).unwrap_or("").to_string();
                let mac = hello_mac(&k, PAIR_ID, &text("nonce"), &text("dialed"), &challenge);
                Some(answer(200, &format!(r#"{{"v": 1, "challenge": "{challenge}", "mac": "{mac}"}}"#)))
            })
        };
        let pair = test_pair("rp105", &clock);
        assert!(!pair.proves_move(&server.url()));
        clock.advance(4.0);
        assert!(!pair.proves_move(&server.url()));
        assert_eq!(hellos.load(Ordering::SeqCst), 1, "asked again inside five seconds");
        proving_now.store(true, Ordering::SeqCst);
        clock.advance(1.5);
        assert!(pair.proves_move(&server.url()), "still refused after five seconds");
    }

    #[test]
    fn rp105_b_an_address_that_never_answers_is_not_asked_every_five_seconds() {
        // 답이 없는 주소의 hello 는 시한(10초)까지 heartbeat 를 붙든다 — 그래서 5초 규칙은 답이 온
        // 주소(위장 서버)에만 쓰고, 답이 없으면 60초 안에 다시 묻지 않는다. 시계는 손으로 민다
        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let url = format!("http://{}", listener.local_addr().unwrap());
        let accepted = Arc::new(std::sync::atomic::AtomicUsize::new(0));
        let counted = accepted.clone();
        std::thread::spawn(move || {
            for conn in listener.incoming() {
                counted.fetch_add(1, Ordering::SeqCst);
                drop(conn);
            }
        });
        let clock = crate::gate::testkit::ManualClock::new(1000.0);
        let pair = test_pair("rp105b", &clock);
        assert!(!pair.proves_move(&url));
        let first = accepted.load(Ordering::SeqCst);
        assert!(first >= 1);
        clock.advance(10.0);
        assert!(!pair.proves_move(&url));
        assert_eq!(accepted.load(Ordering::SeqCst), first, "asked an unanswering address again inside a minute");
        clock.advance(55.0);
        assert!(!pair.proves_move(&url));
        assert!(accepted.load(Ordering::SeqCst) > first, "never asked again after a minute");
    }

    #[test]
    fn pr3_low1_a_server_moved_stamp_from_the_future_does_not_keep_the_chain() {
        let data = tmp("low1");
        let now = 1_800_000_000.0;
        let write = |at: f64, chain: i64| {
            let doc = Value::Object(vec![("at".into(), Value::Str(iso_z(at))), ("chain".into(), Value::Int(i128::from(chain)))]);
            std::fs::write(data.join(MOVED_FILE), json::dumps_sorted(&doc)).unwrap();
        };
        write(now - 100.0, 3);
        assert_eq!(move_chain(&data, now), 3);
        write(now + 100.0, 3);
        assert_eq!(move_chain(&data, now), 3);
        write(now + MOVE_CHAIN_RESET_SECONDS + 5.0, 3);
        assert_eq!(move_chain(&data, now), 0);
        let _ = std::fs::remove_dir_all(&data);
    }

    fn path_of(req: &crate::http::testserver::Seen) -> String {
        req.request_line().split(' ').nth(1).unwrap_or("").to_string()
    }

    /// 등록까지의 답 — 그 밖의 길은 None(시험이 정한다)
    fn start_answer(path: &str, heartbeat_seconds: u32) -> Option<Vec<u8>> {
        match path {
            "/worker/spec?pool=mac" => Some(answer(200, r#"{"worker_protocol": 2}"#)),
            "/api/whoami" => Some(answer(200, r#"{"name": "build-02", "role": "worker"}"#)),
            "/worker/register" => Some(answer(
                200,
                &format!(
                    r#"{{"name": "build-02", "pool": "mac", "lanes": 1, "heartbeat_seconds": {heartbeat_seconds}, "claim_wait_seconds": 0}}"#
                ),
            )),
            _ => None,
        }
    }

    #[test]
    fn rw13_rl50_r20_the_claimed_job_is_running_in_the_lock_section_that_settles_its_claim() {
        // RW13 · RL50 (R20) — heartbeat 이 찍는 「끝난 claim 까지」에 든 claim 의 잡은 그 순간 `running`
        // 에 있다. `st` 의 잠금 구간이 끝날 때마다 (끝난 claim 까지, 잡 1 이 running 에 있나) 를 적는다
        let srv = start(|req, _| {
            Some(if path_of(req) == "/worker/claim" { answer(200, &claim_answer("[]", "")) } else { answer(200, "{}") })
        });
        let data = tmp("r20");
        let (w, _) = worker_at(&srv.url(), &data, true);
        let seen: Arc<Mutex<Vec<(u64, bool)>>> = Arc::default();
        let s2 = seen.clone();
        *w.st_probe.lock().unwrap() =
            Some(Box::new(move |st: &St| s2.lock().unwrap().push((st.claims_settled(), st.running.contains_key(&1)))));
        w.lane_loop(1);
        *w.st_probe.lock().unwrap() = None;
        let seen = seen.lock().unwrap().clone();
        let first = seen.iter().position(|s| s.1).expect("job 1 never ran");
        let early: Vec<&(u64, bool)> = seen[..first].iter().filter(|s| s.0 >= 1).collect();
        assert!(early.is_empty(), "the claim was settled while job 1 was not running: {seen:?}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rl9_a_claim_whose_answer_is_lost_is_settled_and_the_next_heartbeat_has_no_job() {
        // RL9 (워커 몫) — 서버가 claim 을 확정했는데 답이 잘려 잃었다. 워커는 그 잡을 모르고 띄우지
        // 않는다. 그 claim 이 워커에서 끝난(오류) 뒤 찍은 heartbeat 은 `claims_settled` ≥ 그 claim 의
        // 번호이고 `jobs` 에 그 잡이 없다 — 서버가 그것으로 잡을 닫는다(결정 339-a)
        let claims = Arc::new(AtomicI64::new(0));
        let beat_done = Arc::new(AtomicBool::new(false));
        let (c2, b2) = (claims.clone(), beat_done.clone());
        let srv = crate::http::testserver::start_threaded(move |req, _| {
            Some(match path_of(req).as_str() {
                "/worker/claim" => {
                    if c2.fetch_add(1, Ordering::SeqCst) == 0 {
                        // 확정한 claim 의 답이 중간에 끊긴다
                        b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\nContent-Length: 80\r\n\r\n{\"job\"".to_vec()
                    } else {
                        let deadline = std::time::Instant::now() + Duration::from_secs(20);
                        while !b2.load(Ordering::SeqCst) && std::time::Instant::now() < deadline {
                            std::thread::sleep(Duration::from_millis(10));
                        }
                        answer(200, &claim_answer("[]", ""))
                    }
                }
                _ => answer(200, "{}"),
            })
        });
        let data = tmp("rl9");
        let (w, _) = worker_at(&srv.url(), &data, true);
        let lane = {
            let w = Arc::clone(&w);
            std::thread::spawn(move || w.lane_loop(1))
        };
        let deadline = std::time::Instant::now() + Duration::from_secs(20);
        while claims.load(Ordering::SeqCst) < 2 && std::time::Instant::now() < deadline {
            std::thread::sleep(Duration::from_millis(10));
        }
        assert_eq!(claims.load(Ordering::SeqCst), 2, "the lane never asked again after the lost answer");
        assert!(w.heartbeat_once());
        beat_done.store(true, Ordering::SeqCst);
        lane.join().unwrap();
        let reqs = srv.requests();
        let hb = reqs.iter().find(|r| path_of(r) == "/worker/heartbeat").expect("no heartbeat");
        let body = String::from_utf8(hb.body.clone()).unwrap();
        // 잃은 claim 1 은 끝났다(claim 2 가 열려 있어 끝난 것은 1 까지) — 잡은 없다
        assert!(body.ends_with(r#""jobs": [], "seq": 1, "claims_settled": 1}"#), "{body}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw14_rl46_c_the_answer_of_an_ended_dead_queue_does_not_count_toward_the_window() {
        // RW14 · RL46 (c) — D 의 큐 둘. #1 은 finish 가 503 뒤 409 job_closed 로 끝나 응답 깃발을 든 채
        // 끝난다. 그 뒤 #2 의 로그 요청 하나가 연결 실패로 400초 걸린다. 300초 창은 끝난 큐의 깃발을
        // 보지 않는다 — #2 는 다음 시도에 다 보내고, 워커는 큐를 두고 가지 않고 등록한다
        let wall = wall_now();
        let (clock, hand) = hand_clock(wall);
        let slot: Arc<Mutex<Option<Arc<Worker>>>> = Arc::default();
        let (h2, slot2) = (hand.clone(), slot.clone());
        let finish1 = Arc::new(AtomicI64::new(0));
        let log2 = Arc::new(AtomicI64::new(0));
        let srv = crate::http::testserver::start_threaded(move |req, _| {
            let path = path_of(req);
            if let Some(a) = start_answer(&path, 1) {
                return Some(a);
            }
            Some(match path.as_str() {
                "/worker/claim" => b"HTTP/1.1 204 X\r\n\r\n".to_vec(),
                "/worker/jobs/1/finish" if finish1.fetch_add(1, Ordering::SeqCst) == 0 => {
                    answer(503, r#"{"error": "store busy"}"#)
                }
                "/worker/jobs/1/finish" => answer(409, r#"{"error": "job is lost", "code": "job_closed", "state": "lost"}"#),
                "/worker/jobs/2/log" if log2.fetch_add(1, Ordering::SeqCst) == 0 => {
                    // #1 의 보내는 스레드가 끝난 뒤에 400초를 민다. 죽은 세션 고리가 그 400초를 본 뒤에
                    // (단조 시계를 세 번 더 부른 뒤에) 연결 실패로 끝낸다
                    let ended = || {
                        let w = slot2.lock().unwrap().clone();
                        w.and_then(|w| w.st().senders.get(&1).cloned()).is_some_and(|s| !s.alive())
                    };
                    assert!(wait_until(20.0, ended), "job 1's queue never ended");
                    let c0 = h2.calls();
                    h2.advance(400.0);
                    assert!(wait_until(20.0, || h2.calls() >= c0 + 3));
                    Vec::new()
                }
                _ => answer(200, "{}"),
            })
        });
        let data = tmp("dead-ended");
        let d = dead_session_jobs(&data, &srv.url(), wall - 10.0, &[1, 2]);
        let (w, logs) = worker_with_clock(&srv.url(), &data, clock);
        *slot.lock().unwrap() = Some(w.clone());
        let ran = run_until_registered(&w, &srv, 60.0);
        *slot.lock().unwrap() = None;
        assert!(ran.is_some(), "{:?}", logs.lock().unwrap());
        let logs = logs.lock().unwrap().clone();
        assert!(!logs.iter().any(|l| l.contains("queue not delivered")), "{logs:?}");
        let order = lines(&srv);
        let reg = order.iter().position(|l| l == "POST /worker/register").unwrap();
        assert!(order[..reg].iter().any(|l| l == "POST /worker/jobs/2/finish"), "{order:?}");
        assert!(!data.join("worker-sessions").join(&d).exists());
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw13_rl34_a_hanging_heartbeat_is_cut_at_its_deadline_and_a_late_2xx_moves_ok_at() {
        // RW13 · RL34 — heartbeat 하나는 상한(15초, 시험은 0.2초)까지만 기다린다. 소켓 시한만 남으면
        // 매달린 heartbeat 뒤에 회차가 묶인다. 늦게 온 2xx 는 그 요청의 보낸 시각으로 ok_at 을 올린다
        let release = Arc::new(AtomicBool::new(false));
        let r2 = release.clone();
        let srv = crate::http::testserver::start_threaded(move |_, _| {
            // 시험이 놓아줄 때까지(많아야 5초) 답하지 않는다
            wait_until(5.0, || r2.load(Ordering::SeqCst));
            Some(answer(200, "{}"))
        });
        let (w, _sender, data) = worker_with_queue("hb-deadline", &srv.url());
        *w.hb_deadline.lock().unwrap() = Duration::from_millis(200);
        let out = w.heartbeat_call(Vec::new(), 1, 0);
        let held = !release.load(Ordering::SeqCst);
        let before = w.ok_at();
        release.store(true, Ordering::SeqCst);
        assert!(held, "the heartbeat waited for the server's answer");
        let err = out.expect_err("a heartbeat past its deadline is not an answer").expect("cut, not skipped");
        assert_eq!((err.status, err.message.as_str()), (0, "no answer in 15s"));
        assert_eq!(before, None);
        assert!(wait_until(10.0, || w.ok_at().is_some()), "the late 2xx did not move ok_at");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw14_rl12_b_c_a_lane_waits_for_its_open_queue_before_it_claims_again() {
        // RL12 (b)(c) — 레인의 앞 잡 큐가 아직 안 끝났다(`lane_queues`, 그 잡이 아직 `running`): 그 레인은
        // claim 하지 않고 기다린다. 큐가 끝나 잡이 running 에서 빠지면 다시 claim 한다
        let srv = start(|req, _| {
            Some(if path_of(req) == "/worker/claim" { b"HTTP/1.1 204 X\r\n\r\n".to_vec() } else { answer(200, "{}") })
        });
        let (w, sender, data) = worker_with_queue("lane-held", &srv.url());
        w.st().lane_queues.insert(1, sender.clone());
        // 레인이 잡혀 있는 큐를 본 첫 잠금 구간 끝에서 멈춘다 — 그 회차가 claim 을 보내는지 본다
        let weak = Arc::downgrade(&w);
        *w.st_probe.lock().unwrap() = Some(Box::new(move |st: &St| {
            if st.lane_queues.contains_key(&1) {
                if let Some(w) = weak.upgrade() {
                    w.stopping.set();
                }
            }
        }));
        w.lane_loop(1);
        *w.st_probe.lock().unwrap() = None;
        let claims = || srv.requests().iter().filter(|r| r.request_line().starts_with("POST /worker/claim")).count();
        assert_eq!(claims(), 0, "the lane claimed over its open queue");
        // 큐가 끝났다(잡이 running 에서 빠졌다) — 레인이 다시 claim 한다
        w.stopping.clear();
        w.st().running.remove(&1);
        let me = w.clone();
        let lane = std::thread::spawn(move || me.lane_loop(1));
        let claimed = wait_until(20.0, || claims() > 0);
        w.stopping.set();
        lane.join().unwrap();
        assert!(claimed, "the lane never claimed after its queue ended");
        assert!(!w.st().lane_queues.contains_key(&1));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw14_rl5_the_runner_pump_hands_output_to_the_spool_and_sends_nothing_itself() {
        // RL5 — 관찰자의 `output` 은 스풀에 덧붙이고 보내는 스레드를 깨운 뒤 돌아온다. 로그를 보내는
        // 것은 보내는 스레드다 — 분단 중 매달린 전송 하나가 펌프(로컬 log.txt · 취소 · 자기 멈춤
        // 점검)를 막지 않게. 이 관찰자의 보내는 스레드는 띄우지 않았다
        let srv = start(|_, _| Some(answer(200, "{}")));
        let data = tmp("pump");
        let (w, _) = worker_at(&srv.url(), &data, true);
        let o = observed(&w, 1, false);
        use runner::Observer as _;
        let mut batch = vec![b'x'; sender::batch_bytes() as usize];
        batch.push(b'\n');
        assert_eq!(o.output(&batch), Ok(()));
        let sent: Vec<String> = srv.requests().iter().map(|r| r.request_line().to_string()).collect();
        assert!(sent.is_empty(), "the pump sent the log itself: {sent:?}");
        assert_eq!(o.outbox.pending(), batch.len() as u64);
        assert!(o.sender.wake.is_set(), "a full batch wakes the sender");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[cfg(unix)]
    #[test]
    fn rw13_b5_1_ok_at_is_replaced_without_fsync_while_the_report_queue_is_synced() {
        // batch-5 #1 — heartbeat 마다 오르는 ok_at.json 은 fsync 없이 이름만 바꿔 넣는다(느린 디스크가
        // 회차를 늦추지 않게). 보고 큐는 그대로 파일 · 폴더 fsync 를 한다
        let (w, sender, data) = worker_with_queue("okat-sync", "http://127.0.0.1:9");
        crate::outbox::hooks::take_seen();
        w.mark_ok(w.epoch(), w.mono());
        assert_eq!(crate::outbox::hooks::take_seen(), vec!["rename"]);
        assert!(data.join("worker-sessions").join(w.session_id()).join("ok_at.json").exists());
        sender.ob.save();
        assert_eq!(crate::outbox::hooks::take_seen(), vec!["file", "rename", "dir"]);
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw14_rl12_b_f10_a_finished_job_stays_in_the_heartbeat_until_its_queue_is_sent() {
        // RL12 (b) · F10 — 끝난 잡은 그 큐(finish)가 끝날 때까지 heartbeat 목록에 남는다. 먼저 빼면
        // 서버가 그 잡을 「잊힌 잡」으로 닫는다. finish 를 붙잡아 둔 사이의 heartbeat 이 그 잡을 싣는다
        let release = Arc::new(AtomicBool::new(false));
        let r2 = release.clone();
        let claimed = AtomicBool::new(false);
        let tarball = crate::tar::tests::gzip(&crate::tar::tests::tar_bytes(&[]));
        let claim = claim_answer(r#"["/bin/sh", "-c", "true"]"#, "");
        let srv = crate::http::testserver::start_threaded(move |req, _| {
            let path = path_of(req);
            if let Some(a) = start_answer(&path, 60) {
                return Some(a);
            }
            Some(match path.as_str() {
                "/worker/claim" if !claimed.swap(true, Ordering::SeqCst) => answer(200, &claim),
                "/worker/claim" => b"HTTP/1.1 204 X\r\n\r\n".to_vec(),
                "/worker/jobs/1/tree" => {
                    let mut out = format!("HTTP/1.1 200 OK\r\nContent-Length: {}\r\n\r\n", tarball.len()).into_bytes();
                    out.extend_from_slice(&tarball);
                    out
                }
                "/worker/jobs/1/finish" => {
                    wait_until(20.0, || r2.load(Ordering::SeqCst));
                    answer(200, "{}")
                }
                _ => answer(200, "{}"),
            })
        });
        let data = tmp("hb-queue");
        let (w, _) = worker_at(&srv.url(), &data, true);
        let me = w.clone();
        let run = std::thread::spawn(move || run_worker(&me));
        let finishing = || srv.requests().iter().any(|r| r.request_line().starts_with("POST /worker/jobs/1/finish"));
        let held = wait_until(30.0, finishing);
        // finish 를 서버에 보내는 것은 보내는 스레드다. 레인 스레드는 그때 아직 큐를 기다리는 자리 앞일
        // 수 있다 — 그 자리에 닿은 뒤에 heartbeat 을 쏜다. 그래야 그 앞에서 잡을 빼는 결함이 부하와
        // 상관없이 늘 이 heartbeat 에 보인다(triage-1 #1, 4506 번 잡)
        let waiting = wait_until(30.0, || lock(&w.reached).contains(&"await_queue"));
        let n = srv.requests().len();
        let beat = w.heartbeat_once();
        release.store(true, Ordering::SeqCst);
        assert_eq!(run.join().unwrap(), Ok(0));
        assert!(held && beat, "the finish never reached the server");
        assert!(waiting, "the lane never reached await_queue");
        let beats: Vec<String> = srv.requests()[n..]
            .iter()
            .filter(|r| r.request_line().starts_with("POST /worker/heartbeat"))
            .map(|r| String::from_utf8_lossy(&r.body).into_owned())
            .collect();
        assert!(!beats.is_empty());
        assert!(beats.iter().all(|b| b.contains(r#""jobs": [1]"#)), "the job left the heartbeat before its finish was sent: {beats:?}");
        // 큐가 끝난 뒤에는 빠진다
        assert!(!w.st().running.contains_key(&1));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[cfg(unix)]
    #[test]
    fn rw13_rl34_f_the_worker_hands_its_monotonic_clock_to_the_runner() {
        // RL34 (f) — 러너는 워커의 단조 시계로 유예를 잰다. 시험의 단조 시계는 부를 때마다 1000초씩
        // 간다: 시간초과의 SIGTERM 을 무시하는 잡이 유예(600초)를 기다리지 않고 곧 SIGKILL 을 받는다.
        // 러너가 제 시계를 쓰면 그 잡은 끝까지 돌아 `survived` 를 찍는다
        let srv = job_server(
            claim_answer(r#"["/bin/sh", "-c", "trap '' TERM; echo started; sleep 20; echo survived"]"#, r#", "timeout_seconds": 1"#),
            crate::tar::tests::gzip(&crate::tar::tests::tar_bytes(&[])),
        );
        let data = tmp("runner-mono");
        let logs: Logs = Arc::new(Mutex::new(Vec::new()));
        let l2 = logs.clone();
        let mut client = WorkerClient::new(&srv.url(), "tok").unwrap();
        client.pool = Some("mac".into());
        let mut h = loop_handoff(&srv.url(), &data, true);
        h.grace_seconds = 600;
        let mono = Arc::new(Mutex::new(1000.0f64));
        let clock = Clock {
            wall: Box::new(runner::wall),
            mono: Box::new(move || {
                let mut m = mono.lock().unwrap();
                *m += 1000.0;
                *m
            }),
        };
        let w = Worker::new(h, client, "build-02".into(), Arc::new(move |m: &str| l2.lock().unwrap().push(m.to_string())), clock);
        assert_eq!(run_worker(&w), Ok(0));
        let reqs = srv.requests();
        let fin = reqs.iter().find(|r| r.request_line().starts_with("POST /worker/jobs/1/finish")).expect("no finish");
        let fin = String::from_utf8(fin.body.clone()).unwrap();
        assert!(fin.contains(r#""outcome": "timed_out""#), "{fin}");
        let local = std::fs::read_to_string(data.join("jobs/1/log.txt")).unwrap();
        assert!(local.contains("started"), "{local}");
        assert!(!local.contains("survived"), "the runner waited out the grace on its own clock: {local}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw4_rl43_a_worker_error_before_anything_was_launched_says_the_group_is_gone() {
        // RW4 · RL43 — 바깥 안전망이 띄우기 전의 실패를 닫으면 그룹은 없다고 싣는다(서버가 홀드하지
        // 않게). 띄운 뒤라면 러너가 확인한 값 그대로이고, 모르면 싣지 않는다
        let data = tmp("net-unlaunched");
        let (w, _) = worker_at("http://127.0.0.1:9", &data, true);
        let claimed = json::parse(&claim_answer(r#"["/bin/true"]"#, "")).unwrap();
        let spec = w.spec_from_claim(&claimed).unwrap();
        let before = observed(&w, 1, false);
        w.safety_net(1, &spec, &before, "OSError", None);
        let fin = before.outbox.state().finish.clone().expect("the safety net sent no finish");
        assert_eq!(fin.get("group_gone"), Some(&Value::Bool(true)));
        assert_eq!(fin.get("summary").and_then(Value::as_str), Some("worker error: OSError"));
        let after = observed(&w, 2, false);
        after.launching.store(true, Ordering::SeqCst);
        w.safety_net(1, &spec, &after, "OSError", None);
        let fin = after.outbox.state().finish.clone().expect("the safety net sent no finish");
        assert_eq!(fin.get("group_gone"), Some(&Value::Null));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw5_rl34_the_watchdog_judges_on_its_own_thread_while_the_heartbeat_hangs() {
        // RW5 · RL34 — 감시 틱은 heartbeat 와 따로 도는 스레드다. heartbeat 이 답을 받지 못해도 표식 잡을
        // 문턱에서 멈춘다(1판처럼 판정이 heartbeat 회차 뒤에 묶이지 않는다)
        let srv = crate::http::testserver::start_threaded(|_, _| None);
        let data = tmp("dog-loop");
        let (w, _) = worker_at(&srv.url(), &data, true);
        let owner = session::owner_of(&srv.url(), "", "build-02");
        let dir = SessionDir::prepare(&data, w.session_id(), owner, 2.0, Notes::new(Arc::new(|_: &str| {}))).unwrap();
        *w.session.lock().unwrap() = Some(dir);
        *w.hb_deadline.lock().unwrap() = Duration::from_millis(200);
        w.st().heartbeat_seconds = 1;
        let marked = observed(&w, 2, true);
        let now = (w.epoch(), w.mono());
        w.mark_ok(now.0 - 266.0, now.1 - 266.0);
        let (a, b) = (w.clone(), w.clone());
        let hb = std::thread::spawn(move || a.heartbeat_loop());
        let dog = std::thread::spawn(move || b.watchdog_loop());
        let stopped = wait_until(10.0, || marked.self_stop.load(Ordering::SeqCst));
        w.stopping.set();
        dog.join().unwrap();
        hb.join().unwrap();
        assert!(stopped, "no watchdog tick judged the irreversible job");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[cfg(unix)]
    #[test]
    fn rw4_rl31_c_a_proc_record_that_cannot_be_written_after_spawn_is_logged_and_the_job_stays_watched() {
        // RW4 · RL31 (c) — 띄운 뒤 `proc.json` 의 둘째 쓰기(pid)가 실패해도 관찰자는 오류를 올리지
        // 않는다. 워커 로그에 한 줄을 남기고 잡은 계속 감시된다(「띄우는 중」 기록이 남아 다음
        // 프로세스는 「모름」으로 읽는다)
        let data = tmp("spawned");
        let (w, logs) = worker_at("http://127.0.0.1:9", &data, true);
        let owner = session::owner_of("http://127.0.0.1:9", "", "build-02");
        let dir = SessionDir::prepare(&data, w.session_id(), owner, 2.0, Notes::new(Arc::new(|_: &str| {}))).unwrap();
        *w.session.lock().unwrap() = Some(dir);
        let o = observed(&w, 1, true);
        use runner::Observer as _;
        assert!(o.spawning().is_ok());
        let job = data.join("worker-sessions").join(w.session_id()).join("jobs/1");
        assert!(job.join("proc.json").exists());
        std::fs::remove_dir_all(&job).unwrap();
        std::fs::write(&job, b"not a folder").unwrap();
        assert_eq!(o.spawned(4242), Ok(()));
        let logs = logs.lock().unwrap().clone();
        assert!(logs.contains(&"#1 session folder: FileExistsError".to_string()), "{logs:?}");
        assert!(w.st().observers.contains_key(&1));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw14_b7_2_c_the_300s_cap_does_not_cut_off_a_finish_that_has_not_been_tried() {
        // RW14 · batch-7 #2 — D 의 로그가 5xx 만 받아 300초 창이 찼다. 그 잡의 finish 는 아직 한 번도
        // 보내 보지 않았다: 빚진 finish 는 상한(60초) 안에서 기다린다. 끝난 지 300초가 지나 finish 가
        // 먼저 가고, 그 뒤에 등록한다. 로그 5xx 하나마다 시계를 150초 민다
        let wall = wall_now();
        let (clock, hand) = hand_clock(wall);
        let h2 = hand.clone();
        let srv = crate::http::testserver::start_threaded(move |req, _| {
            let path = path_of(req);
            if let Some(a) = start_answer(&path, 1) {
                return Some(a);
            }
            Some(match path.as_str() {
                "/worker/claim" => b"HTTP/1.1 204 X\r\n\r\n".to_vec(),
                "/worker/jobs/1/log" => {
                    h2.advance(150.0);
                    answer(503, r#"{"error": "log store down"}"#)
                }
                _ => answer(200, "{}"),
            })
        });
        let data = tmp("dead-untried");
        let d = dead_session_jobs(&data, &srv.url(), wall - 10.0, &[1]);
        let (w, logs) = worker_with_clock(&srv.url(), &data, clock);
        assert!(run_until_registered(&w, &srv, 60.0).is_some(), "{:?}", logs.lock().unwrap());
        let logs = logs.lock().unwrap().clone();
        assert!(!logs.iter().any(|l| l.contains("queue not delivered")), "{logs:?}");
        let order = lines(&srv);
        let reg = order.iter().position(|l| l == "POST /worker/register").unwrap();
        let fin = order.iter().position(|l| l == "POST /worker/jobs/1/finish");
        assert!(fin.is_some_and(|f| f < reg), "the untried finish was cut off: {order:?}");
        let body = String::from_utf8(srv.requests()[fin.unwrap()].body.clone()).unwrap();
        assert!(body.contains(&format!(r#""worker_session_id": "{d}""#)), "{body}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw14_b7_2_d_the_300s_cap_does_not_cut_off_the_first_finish_while_its_answer_is_on_the_way() {
        // RW14 · batch-7 #2 — 위 시험의 짝. 빚진 finish 의 첫 요청이 떠 있는 동안 등록 대기는 그 큐를
        // 끊지 않는다(상한 60초는 백오프 한 번과 요청 두 번이다). 서버는 finish 를 받고 등록 대기가
        // 단조 시계를 세 번 더 읽을 때까지(대기 틱 셋) 답을 쥔다 — 1판은 그 틈에 「queue not
        // delivered」 를 적고 큐를 멈췄다(rcm-ci 4482 의 대조 실행이 부하에서 그 틈에 걸렸다)
        let wall = wall_now();
        let (clock, hand) = hand_clock(wall);
        let h2 = hand.clone();
        let srv = crate::http::testserver::start_threaded(move |req, _| {
            let path = path_of(req);
            if let Some(a) = start_answer(&path, 1) {
                return Some(a);
            }
            Some(match path.as_str() {
                "/worker/claim" => b"HTTP/1.1 204 X\r\n\r\n".to_vec(),
                "/worker/jobs/1/log" => {
                    h2.advance(150.0);
                    answer(503, r#"{"error": "log store down"}"#)
                }
                "/worker/jobs/1/finish" => {
                    let seen = h2.calls();
                    wait_until(10.0, || h2.calls() >= seen + 3);
                    answer(200, "{}")
                }
                _ => answer(200, "{}"),
            })
        });
        let data = tmp("dead-in-flight");
        let d = dead_session_jobs(&data, &srv.url(), wall - 10.0, &[1]);
        let (w, logs) = worker_with_clock(&srv.url(), &data, clock);
        assert!(run_until_registered(&w, &srv, 60.0).is_some(), "{:?}", logs.lock().unwrap());
        let logs = logs.lock().unwrap().clone();
        assert!(!logs.iter().any(|l| l.contains("queue not delivered")), "{logs:?}");
        let order = lines(&srv);
        let reg = order.iter().position(|l| l == "POST /worker/register").unwrap();
        let fin = order.iter().position(|l| l == "POST /worker/jobs/1/finish");
        assert!(fin.is_some_and(|f| f < reg), "the finish in flight was cut off: {order:?}");
        let body = String::from_utf8(srv.requests()[fin.unwrap()].body.clone()).unwrap();
        assert!(body.contains(&format!(r#""worker_session_id": "{d}""#)), "{body}");
        let _ = std::fs::remove_dir_all(&data);
    }

    // ── M5u PR4 P6 1라운드: 엣지 감사 GAP · P3 2라운드 LOW ──

    fn posts(srv: &crate::http::testserver::Server, path: &str) -> usize {
        let want = format!("POST {path} ");
        srv.requests().iter().filter(|r| r.request_line().starts_with(&want)).count()
    }

    #[test]
    fn rw13_p6_g1_a_a_panic_in_one_heartbeat_does_not_end_the_heartbeat_loop() {
        // P6 G1 — heartbeat 한 번의 panic 은 그 스레드를 죽이지 않는다. Python `_heartbeat_loop` 처럼
        // 「heartbeat: <종류>」 한 줄을 남기고 다음 회차를 보낸다. 고리가 죽으면 워커는 claim 하고 잡을
        // 돌리는데 서버는 heartbeat 를 못 받아 그 잡을 lost 로 닫는다
        let srv = start(|_, _| Some(answer(200, "{}")));
        let data = tmp("g1-hb");
        let (w, logs) = worker_at(&srv.url(), &data, false);
        w.st().heartbeat_seconds = 1;
        *lock(&w.fault_at) = vec!["heartbeat"];
        let a = w.clone();
        let hb = std::thread::spawn(move || a.heartbeat_loop());
        let sent = wait_until(10.0, || posts(&srv, "/worker/heartbeat") >= 1);
        w.stopping.set();
        let _ = hb.join();
        assert!(sent, "no heartbeat after the panicking one");
        let logs = logs.lock().unwrap().clone();
        assert!(logs.iter().any(|l| l == "heartbeat: panic"), "{logs:?}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw5_p6_g1_b_a_panic_in_one_watchdog_tick_does_not_end_the_watchdog_loop() {
        // P6 G1 — 감시 틱 한 번의 panic 뒤에도 감시는 돈다(Python `_watchdog_loop` 의 「watchdog:
        // <종류>」). 감시가 죽으면 서버와 끊긴 표식 잡이 스스로 멈추지 않는다
        let srv = start(|_, _| Some(answer(200, "{}")));
        let data = tmp("g1-dog");
        let (w, logs) = worker_at(&srv.url(), &data, true);
        let owner = session::owner_of(&srv.url(), "", "build-02");
        let dir = SessionDir::prepare(&data, w.session_id(), owner, 2.0, Notes::new(Arc::new(|_: &str| {}))).unwrap();
        *w.session.lock().unwrap() = Some(dir);
        w.st().heartbeat_seconds = 1;
        let marked = observed(&w, 2, true);
        let now = (w.epoch(), w.mono());
        w.mark_ok(now.0 - 266.0, now.1 - 266.0);
        *lock(&w.fault_at) = vec!["watchdog"];
        let b = w.clone();
        let dog = std::thread::spawn(move || b.watchdog_loop());
        let stopped = wait_until(10.0, || marked.self_stop.load(Ordering::SeqCst));
        w.stopping.set();
        let _ = dog.join();
        assert!(stopped, "no watchdog tick after the panicking one");
        let logs = logs.lock().unwrap().clone();
        assert!(logs.iter().any(|l| l == "watchdog: panic"), "{logs:?}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw13_p6_g1_c_a_panicking_heartbeat_helper_gives_its_slot_back() {
        // P6 G1 — heartbeat 도우미 스레드가 panic 해도 「보내는 중」 수를 돌려준다(Python 의 `finally`).
        // 돌려주지 않으면 네 번 뒤에는 상한(4)에 걸려 모든 heartbeat 를 건너뛴다
        let srv = start(|_, _| Some(answer(200, "{}")));
        let data = tmp("g1-call");
        let (w, _) = worker_at(&srv.url(), &data, false);
        *lock(&w.fault_at) = vec!["hb_call"; watchdog::HEARTBEAT_INFLIGHT_MAX as usize];
        for _ in 0..watchdog::HEARTBEAT_INFLIGHT_MAX {
            // heartbeat 고리처럼 한 회차의 panic 을 받는다
            let _ = std::panic::catch_unwind(std::panic::AssertUnwindSafe(|| w.heartbeat_once()));
        }
        let fifth = w.heartbeat_once();
        assert!(fifth, "the heartbeat after the panicking helpers was skipped");
        assert_eq!(posts(&srv, "/worker/heartbeat"), 1);
        assert_eq!(lock(&w.hb).inflight, 0);
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw25_p6_g2_a_following_version_409_removes_the_session_folder_before_the_exec() {
        // P6 G2 — 기동 등록이 버전 409 를 받아 따라가면 exec 하기 **전에** 자기 세션 폴더를 지운다
        // (Python 은 `WorkerFollow` 를 포함한 BaseException 에서 먼저 지운다). exec 가 성공하면
        // 돌아오지 않으니 그 뒤에 지우는 길은 돌지 않는다
        let srv = start(|req, _| {
            let p = path_of(req);
            Some(match p.as_str() {
                "/worker/register" => answer(409, r#"{"error": "server runs 9.9.9", "server_version": "9.9.9"}"#),
                _ => start_answer(&p, 1).unwrap_or_else(|| answer(200, "{}")),
            })
        });
        let data = tmp("g2");
        let url = srv.url();
        let mut h = loop_handoff(&url, &data, true);
        h.following = true;
        let mut client = WorkerClient::new(&url, "tok").unwrap();
        client.pool = Some("mac".into());
        let w = Worker::new(h, client, "build-02".into(), Arc::new(|_: &str| {}), Clock::default());
        let own = data.join(session::SESSIONS_DIR).join(w.session_id());
        let mut seen = Vec::new();
        let exit = {
            let mut log = |_: &str| {};
            let mut execve = |_: &CString, _: &[CString], _: &[CString]| {
                seen.push(own.exists());
                io::Error::other("fake exec returned")
            };
            let mut wait = |_: Duration| true;
            let mut env = StartEnv {
                restarted_at: None,
                now: epoch_now(),
                environ: Vec::new(),
                execve: &mut execve,
                log: &mut log,
                wait: &mut wait,
            };
            w.run(&mut env)
        };
        assert_eq!(exit.map_err(|e| e.code), Err(1));
        assert_eq!(seen, vec![false], "the session folder was still there when the restart exec ran");
        assert!(!own.exists());
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw25_p6_g3_a_start_whose_owner_file_cannot_be_written_leaves_no_session_folder() {
        // P6 G3 — 세션 폴더를 만들고 잠근 뒤 `owner.json` 을 못 쓰면 시작이 종료 2 로 멈춘다. 그때 그
        // 폴더를 남기지 않는다 — 감독자의 재시작 고리와 가득 찬 디스크가 만나면 시작마다 하나씩 쌓인다
        let srv = start(|req, _| Some(start_answer(&path_of(req), 1).unwrap_or_else(|| answer(200, "{}"))));
        let data = tmp("g3");
        let (w, _) = worker_at(&srv.url(), &data, true);
        let own = data.join(session::SESSIONS_DIR).join(w.session_id());
        // 파일이 갈 자리에 폴더 — 이름 바꾸기가 실패한다
        std::fs::create_dir_all(own.join("owner.json")).unwrap();
        let exit = run_worker(&w).unwrap_err();
        assert_eq!(exit.code, 2, "{exit:?}");
        assert!(exit.message.starts_with("cannot write the worker session file "), "{exit:?}");
        assert!(!own.exists(), "the start left its session folder");
        assert_eq!(posts(&srv, "/worker/register"), 0);
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw23_p6_g5_a_the_stop_waits_for_a_stuck_lane_at_most_grace_plus_ten_seconds() {
        // P6 G5 — 멈출 때 레인을 기다리는 상한은 grace + 10초다(Python 의 `t.join(timeout=grace + 10)`).
        // 레인이 claim 답을 기다리며 묶여 있어도 워커는 그 상한에서 끝난다. 시계는 손으로 민다 —
        // 진짜로는 기다리지 않는다
        let release = Arc::new(AtomicBool::new(false));
        let claims = Arc::new(AtomicI64::new(0));
        let (r2, c2) = (release.clone(), claims.clone());
        let srv = crate::http::testserver::start_threaded(move |req, _| {
            let p = path_of(req);
            if p == "/worker/claim" {
                c2.fetch_add(1, Ordering::SeqCst);
                // 시험이 놓아줄 때까지(많아야 30초) 답하지 않는다
                wait_until(30.0, || r2.load(Ordering::SeqCst));
                return Some(b"HTTP/1.1 204 X\r\n\r\n".to_vec());
            }
            Some(start_answer(&p, 1).unwrap_or_else(|| answer(200, "{}")))
        });
        let data = tmp("g5");
        let (clock, hand) = hand_clock(wall_now());
        let (w, logs) = worker_with_clock(&srv.url(), &data, clock);
        let me = w.clone();
        let run = std::thread::spawn(move || run_worker(&me));
        let claimed = wait_until(10.0, || claims.load(Ordering::SeqCst) >= 1);
        w.stopping.set();
        let done = wait_until(10.0, || {
            hand.advance(1.0);
            run.is_finished()
        });
        release.store(true, Ordering::SeqCst);
        assert!(claimed, "the lane never claimed");
        assert!(done, "the stop waited for the stuck lane past grace + 10 s");
        assert_eq!(run.join().unwrap(), Ok(0));
        assert_eq!(logs.lock().unwrap().last().map(String::as_str), Some("stopped"));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[cfg(unix)]
    #[test]
    fn rw4_p6_l1_a_panic_after_the_finish_is_recorded_sends_it_once_and_leaves_running() {
        // P6 L1 — finish 를 큐에 적은 **뒤의** panic: 다시 닫지 않는다(finish 하나). 큐가 끝날 때 빼는
        // 고리를 다시 걸어 잡이 running 에서 빠진다. 줄은 Python 이 다시 올린 예외를 레인이 받는 줄이다
        let (w, logs, srv, exit) = faulted(&["after_record"], "panic-after-record", 1);
        assert_eq!(exit, Ok(0));
        assert!(wait_until(10.0, || finish_body(&srv).is_some()), "the recorded finish was not sent");
        assert_eq!(posts(&srv, "/worker/jobs/1/finish"), 1);
        let fin = finish_body(&srv).unwrap();
        assert_eq!(fin.get("outcome").and_then(Value::as_str), Some("succeeded"), "{fin:?}");
        let logs = logs.lock().unwrap().clone();
        assert!(logs.iter().any(|l| l == "lane 1: panic in the job loop"), "{logs:?}");
        assert!(left_the_heartbeat(&w, 1), "the job stayed in running");
        let _ = std::fs::remove_dir_all(w.data());
    }

    #[test]
    fn rw4_p6_l1_b_panic_while_closing_a_panicked_job_drops_it_from_the_heartbeat() {
        // P6 L1 — 잡 고리의 panic 을 닫다가(finish 안에서) 또 panic: 그 잡을 heartbeat 목록 · 관찰자 ·
        // 보내는 스레드에서 뺀다. 남기면 heartbeat 이 그 잡을 영영 싣는다(서버는 빠진 잡을 닫는다)
        let (w, logs, _srv, exit) = faulted(&["run", "finish"], "panic-close-finish", 1);
        assert_eq!(exit, Ok(0));
        let logs = logs.lock().unwrap().clone();
        assert!(logs.iter().any(|l| l == "lane 1: #1 panic while closing it — dropping it from the heartbeat"), "{logs:?}");
        assert!(left_the_heartbeat(&w, 1), "the job stayed in running");
        assert!(!w.st().senders.contains_key(&1));
        let _ = std::fs::remove_dir_all(w.data());
    }

    #[test]
    fn rw4_p6_l1_c_panic_at_the_start_of_closing_drops_the_job_too() {
        // P6 L1 — 닫는 길의 머리말(보내는 스레드를 찾고 기록을 보는 자리)의 panic 도 같다. 보내는
        // 스레드가 이미 있어 레인 고리의 「큐 전 panic」 갈래가 빼지 않는다 — 닫는 길이 뺀다
        let (w, logs, _srv, exit) = faulted(&["run", "close"], "panic-close-head", 1);
        assert_eq!(exit, Ok(0));
        let logs = logs.lock().unwrap().clone();
        assert!(logs.iter().any(|l| l == "lane 1: #1 panic while closing it — dropping it from the heartbeat"), "{logs:?}");
        assert!(left_the_heartbeat(&w, 1), "the job stayed in running");
        assert!(!w.st().senders.contains_key(&1));
        let _ = std::fs::remove_dir_all(w.data());
    }

    #[test]
    fn rw4_p6_l1_d_panic_before_the_claim_answer_is_read_drops_the_claimed_job() {
        // P6 L1 — claim 답을 읽기 전의 panic: 보고 큐가 없으니 레인 고리가 잡을 running 에서 뺀다
        let (w, logs, srv, exit) = faulted(&["claim"], "panic-claim", 1);
        assert_eq!(exit, Ok(0));
        let logs = logs.lock().unwrap().clone();
        assert!(logs.iter().any(|l| l == "lane 1: panic in the job loop"), "{logs:?}");
        assert!(left_the_heartbeat(&w, 1), "the job stayed in running");
        assert_eq!(posts(&srv, "/worker/jobs/1/finish"), 0);
        let _ = std::fs::remove_dir_all(w.data());
    }

    // ── M5u PR5: 드레인 고리 (RW21 · RL12 b) ──

    /// 따라가는 워커(넘기기 문서 `following: true`) — 시계와 레인 수를 고를 수 있다
    fn following_worker(url: &str, data: &Path, lanes: u32, clock: Clock) -> (Arc<Worker>, Logs) {
        let logs: Logs = Arc::new(Mutex::new(Vec::new()));
        let l2 = logs.clone();
        let mut client = WorkerClient::new(url, "tok").unwrap();
        client.pool = Some("mac".into());
        let mut h = loop_handoff(url, data, false);
        h.following = true;
        h.lanes = lanes;
        h.restart = handoff::Restart {
            argv: vec!["/py".into(), "-P".into(), "-c".into(), "boot".into(), "worker".into()],
            drop_env: vec!["RCM_FOLLOWED".into()],
            stamp_env: "RCM_WORKER_RESTARTED_AT".into(),
        };
        let w = Worker::new(h, client, "build-02".into(), Arc::new(move |m: &str| l2.lock().unwrap().push(m.to_string())), clock);
        (w, logs)
    }

    type Execs = Arc<Mutex<Vec<(Vec<String>, Vec<String>)>>>;

    /// `run` 을 가짜 execve 로 — exec 한 argv · env 를 모은다(돌아오면 실패로 읽힌다)
    fn run_capturing_exec(w: &Arc<Worker>) -> (Result<i32, Exit>, Execs) {
        let execs: Execs = Arc::new(Mutex::new(Vec::new()));
        let e2 = execs.clone();
        let mut log = |_: &str| {};
        let mut execve = move |_: &CString, a: &[CString], e: &[CString]| {
            let s = |c: &CString| c.to_str().unwrap().to_string();
            e2.lock().unwrap().push((a.iter().map(s).collect(), e.iter().map(s).collect()));
            io::Error::other("fake exec returned")
        };
        let stop = Arc::clone(w);
        let mut wait = move |d: Duration| stop.stopping.wait(d.as_secs_f64());
        // 묶인 워커가 시험을 영영 붙잡지 않게 — 상한이 지나면 멈춘다(그 시험은 단언에서 빨개진다)
        let bound = Arc::clone(w);
        std::thread::spawn(move || {
            bound.stopping.wait(25.0);
            bound.stopping.set();
        });
        let mut env = StartEnv {
            restarted_at: None,
            now: epoch_now(),
            environ: vec![("HOME".into(), "/h".into()), ("RCM_FOLLOWED".into(), "x".into())],
            execve: &mut execve,
            log: &mut log,
            wait: &mut wait,
        };
        (w.run(&mut env), execs)
    }

    /// 잡 하나를 주고, 그 claim 뒤의 heartbeat 부터 `server_version` 을 바꿔 답하는 서버
    fn drain_server(argv: &'static str, version: &'static str) -> crate::http::testserver::Server {
        use crate::tar::tests::{gzip, tar_bytes};
        let tarball = gzip(&tar_bytes(&[]));
        let claimed = Arc::new(AtomicBool::new(false));
        start(move |req, _| {
            let path = req.request_line().split(' ').nth(1).unwrap_or("").to_string();
            Some(match path.as_str() {
                "/worker/spec?pool=mac" => answer(200, r#"{"worker_protocol": 2}"#),
                "/api/whoami" => answer(200, r#"{"name": "build-02", "role": "worker"}"#),
                "/worker/register" => answer(
                    200,
                    r#"{"name": "build-02", "pool": "mac", "lanes": 2, "heartbeat_seconds": 1, "claim_wait_seconds": 0}"#,
                ),
                "/worker/heartbeat" if claimed.load(Ordering::SeqCst) => {
                    answer(200, &format!(r#"{{"server_version": "{version}"}}"#))
                }
                "/worker/claim" if !claimed.swap(true, Ordering::SeqCst) => answer(200, &claim_answer(argv, "")),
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

    #[cfg(unix)]
    #[test]
    fn rw21_drain_a_the_running_job_is_reported_then_the_worker_execs_restart() {
        // RW21 (a) — 잡이 도는 중 heartbeat 이 새 서버 버전을 알린다: 새 claim 0, 받은 잡은 끝까지 돌려
        // finish 를 보내고, 레인 둘이 모두 잡 없이 기다리면 넘기기 문서의 `restart` 로 exec 한다(env 는
        // `drop_env` 를 지우고 `RCM_WORKER_RESTARTED_AT` 을 넣은 것). 「stopped」 는 쓰지 않는다
        let srv = drain_server(r#"["/bin/sh", "-c", "sleep 2; echo done"]"#, "9.9.9");
        let data = tmp("drain-a");
        let (w, logs) = following_worker(&srv.url(), &data, 2, Clock::default());
        let before = wall_now().floor() as u64;
        let (code, execs) = run_capturing_exec(&w);
        let after = wall_now().ceil() as u64;
        let logs = logs.lock().unwrap().clone();
        assert_eq!(code, Ok(1), "{logs:?}"); // 가짜 exec 가 돌아왔다 — 진짜면 돌아오지 않는다
        let execs = execs.lock().unwrap().clone();
        assert_eq!(execs.len(), 1, "{logs:?}");
        assert_eq!(execs[0].0, vec!["/py", "-P", "-c", "boot", "worker"]);
        assert!(execs[0].1.iter().any(|e| e == "HOME=/h"));
        assert!(!execs[0].1.iter().any(|e| e.starts_with("RCM_FOLLOWED=")), "{:?}", execs[0].1);
        // 값은 exec 하던 때의 벽시계 초(정수 — Python `str(int(time.time()))`, F56)다
        let stamps: Vec<&String> = execs[0].1.iter().filter(|e| e.starts_with("RCM_WORKER_RESTARTED_AT=")).collect();
        assert_eq!(stamps.len(), 1, "{:?}", execs[0].1);
        let at: u64 = stamps[0].trim_start_matches("RCM_WORKER_RESTARTED_AT=").parse().expect("the stamp is not whole seconds");
        assert!((before..=after).contains(&at), "stamp {at} is not the exec time ({before}..={after})");
        let draining = logs.iter().position(|l| l == &format!("server runs v9.9.9 — {}", drain::DRAINING)).expect("no drain line");
        let drained = logs.iter().position(|l| l == "drained — restarting through the installed rcm for v9.9.9").expect("no drained line");
        assert!(draining < drained);
        assert!(logs.iter().any(|l| l.starts_with("lane ") && l.contains("#1 succeeded in")), "{logs:?}");
        assert!(logs.iter().any(|l| l == "restart failed: fake exec returned"), "{logs:?}");
        assert!(!logs.iter().any(|l| l == "stopped"), "{logs:?}");
        // 받은 잡은 끝까지 보고했다 — finish 는 exec 전에 갔다. 드레인 뒤로는 claim 이 없다
        let lines = lines(&srv);
        let finish = lines.iter().position(|l| l.starts_with("POST /worker/jobs/1/finish")).expect("no finish");
        let claims_after = lines[finish..].iter().filter(|l| l.starts_with("POST /worker/claim")).count();
        assert_eq!(claims_after, 0, "{lines:?}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw21_drain_e_a_signal_during_the_drain_stops_without_restarting() {
        // RW21 (e) — 신호가 드레인을 이긴다: 멈춘 워커는 다시 실행하지 않고 「stopped」 로 끝난다
        let srv = drain_server(r#"["/bin/sh", "-c", "sleep 30"]"#, "9.9.9");
        let data = tmp("drain-sig");
        let (w, logs) = following_worker(&srv.url(), &data, 1, Clock::default());
        let w2 = w.clone();
        let l2 = logs.clone();
        let watcher = std::thread::spawn(move || {
            // 드레인이 시작되면 신호를 받은 것처럼 멈춘다
            let drained = wait_until(20.0, || l2.lock().unwrap().iter().any(|l| l.contains(drain::DRAINING)));
            w2.signalled.store(true, Ordering::SeqCst);
            w2.stopping.set();
            drained
        });
        let (code, execs) = run_capturing_exec(&w);
        assert!(watcher.join().unwrap(), "{:?}", logs.lock().unwrap());
        assert_eq!(code, Ok(0));
        assert!(execs.lock().unwrap().is_empty());
        assert!(logs.lock().unwrap().iter().any(|l| l == "stopped"));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw21_drain_rl12_b_a_queue_not_delivered_in_60s_releases_the_lane() {
        // RW21 (b) · RL12 (b) — 드레인 중 레인은 제 잡의 큐를 60초까지만 기다린다(손으로 미는 시계).
        // 그 뒤 「restarting anyway」 한 줄과 함께 풀리고 큐는 디스크에 남는다(보내는 스레드는 계속 돈다)
        let srv = start(|_, _| Some(answer(500, r#"{"error": "busy"}"#)));
        let data = tmp("drain-60");
        let (clock, hand) = hand_clock(wall_now());
        let (w, logs) = following_worker(&srv.url(), &data, 1, clock);
        let owner = session::owner_of(&srv.url(), "", "build-02");
        let s = SessionDir::prepare(&data, w.session_id(), owner, 2.0, Notes::new(Arc::new(|_: &str| {}))).unwrap();
        let ob = Arc::new(JobOutbox::new(Some(s.job_dir(1))));
        ob.append(b"x\n");
        ob.state().finish = Some(Value::Object(Vec::new()));
        ob.save();
        *lock(&w.session) = Some(s);
        let proc: Arc<dyn Proc> = Arc::clone(&w) as Arc<dyn Proc>;
        let sender = JobSender::new(proc, 1, ob, w.client.clone(), None, false);
        sender.start();
        w.drain.from_lane(1, "9.9.9", &|_| {});
        let (tx, rx) = std::sync::mpsc::channel();
        let (w2, s2) = (w.clone(), sender.clone());
        std::thread::spawn(move || {
            let _ = tx.send(w2.await_queue(&s2));
        });
        let released: Mutex<Option<bool>> = Mutex::new(None);
        let got = wait_until(10.0, || {
            hand.advance(1.0);
            if let Ok(v) = rx.try_recv() {
                *released.lock().unwrap() = Some(v);
            }
            released.lock().unwrap().is_some()
        });
        assert!(got, "the lane waited past 60s for its queue while draining");
        assert_eq!(*released.lock().unwrap(), Some(false));
        assert!(sender.alive(), "the sender stopped with the lane");
        let anyway = fill(&contract("drain_restart_anyway"), &[("id", "1")]); // 벡터 `log_contract` 의 줄
        assert!(logs.lock().unwrap().iter().any(|l| *l == anyway), "{:?}", logs.lock().unwrap());
        assert!(data.join("worker-sessions").join(w.session_id()).join("jobs/1/outbox.json").exists());
        w.stopping.set();
        sender.halt.set();
        sender.wake.set();
        sender.join(5.0);
        let _ = std::fs::remove_dir_all(&data);
    }

    /// 드레인 중인 레인 하나와 그 잡의 큐 — finish 는 서버가 `release` 를 받을 때까지 붙잡는다. 큐를
    /// 기다리는 레인(`await_queue`)은 제 스레드에서 돌고 그 답이 `rx` 로 온다. 돌아올 때 시계는 아직
    /// 움직이지 않았고, 기다리는 쪽이 그 시계를 이미 두 번 읽었다(보내는 스레드는 finish 에 서 있어 시계를
    /// 읽지 않는다) — 60초를 세는 출발점이 손으로 민 적 없는 그 값이다
    #[allow(clippy::type_complexity)]
    fn held_finish_queue(tag: &str) -> (crate::http::testserver::Server, Arc<Worker>, Logs, Arc<Hand>, Arc<JobSender>, std::sync::mpsc::Sender<()>, std::sync::mpsc::Receiver<bool>, PathBuf) {
        let (release, held_rx) = std::sync::mpsc::channel::<()>();
        let held_rx = Mutex::new(held_rx);
        let held = Arc::new(AtomicBool::new(false));
        let h2 = held.clone();
        let srv = start(move |req, _| {
            if req.request_line().contains("/finish ") {
                h2.store(true, Ordering::SeqCst);
                let _ = held_rx.lock().unwrap().recv();
                return Some(answer(200, "{}"));
            }
            Some(answer(200, r#"{"offset": 2}"#))
        });
        let data = tmp(tag);
        let (clock, hand) = hand_clock(wall_now());
        let (w, logs) = following_worker(&srv.url(), &data, 1, clock);
        let owner = session::owner_of(&srv.url(), "", "build-02");
        let s = SessionDir::prepare(&data, w.session_id(), owner, 2.0, Notes::new(Arc::new(|_: &str| {}))).unwrap();
        let ob = Arc::new(JobOutbox::new(Some(s.job_dir(1))));
        ob.append(b"x\n");
        ob.state().finish = Some(Value::Object(Vec::new()));
        ob.save();
        *lock(&w.session) = Some(s);
        let proc: Arc<dyn Proc> = Arc::clone(&w) as Arc<dyn Proc>;
        let sender = JobSender::new(proc, 1, ob, w.client.clone(), None, false);
        sender.start();
        assert!(wait_until(10.0, || held.load(Ordering::SeqCst)), "the finish never reached the server");
        w.drain.from_lane(1, "9.9.9", &|_| {});
        let (tx, rx) = std::sync::mpsc::channel();
        let (w2, s2) = (w.clone(), sender.clone());
        let before = hand.calls();
        std::thread::spawn(move || {
            let _ = tx.send(w2.await_queue(&s2));
        });
        assert!(wait_until(10.0, || hand.calls() >= before + 2), "the waiting lane never read the clock");
        (srv, w, logs, hand, sender, release, rx, data)
    }

    /// 기다리는 레인이 지금 시계를 몇 번 더 읽거나 풀릴 때까지 — 풀렸으면 그 답
    fn after_reads(hand: &Hand, rx: &std::sync::mpsc::Receiver<bool>, reads: i64) -> Option<bool> {
        let before = hand.calls();
        let got = Mutex::new(None);
        let seen = wait_until(10.0, || {
            if let Ok(v) = rx.try_recv() {
                *got.lock().unwrap() = Some(v);
            }
            got.lock().unwrap().is_some() || hand.calls() >= before + reads
        });
        assert!(seen, "the waiting lane neither read the clock nor let go");
        let v = *got.lock().unwrap();
        v
    }

    #[test]
    fn rw21_drain_rl12_b_the_queue_wait_does_not_end_before_60s() {
        // RW21 (b) · RL12 (b) 아래 한계 — 손으로 민 시계로 59초가 지나도 레인은 제 잡의 큐를 계속 기다리고
        // 「restarting anyway」 를 쓰지 않는다. 1초를 더 밀어 60초가 되면 그제야 거짓으로 풀린다
        let (_srv, w, logs, hand, sender, release, rx, data) = held_finish_queue("drain-59");
        hand.advance(59.0);
        assert_eq!(after_reads(&hand, &rx, 3), None, "the lane let go of its queue before 60s");
        assert!(!logs.lock().unwrap().iter().any(|l| l.ends_with("restarting anyway")), "{:?}", logs.lock().unwrap());
        hand.advance(1.0);
        let got = Mutex::new(None);
        assert!(wait_until(10.0, || {
            if let Ok(v) = rx.try_recv() {
                *got.lock().unwrap() = Some(v);
            }
            got.lock().unwrap().is_some()
        }));
        assert_eq!(*got.lock().unwrap(), Some(false));
        let anyway = fill(&contract("drain_restart_anyway"), &[("id", "1")]); // 벡터 `log_contract` 의 줄
        assert!(logs.lock().unwrap().iter().any(|l| *l == anyway), "{:?}", logs.lock().unwrap());
        let _ = release.send(());
        w.stopping.set();
        sender.halt.set();
        sender.wake.set();
        sender.join(5.0);
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw21_drain_rl12_b_a_queue_delivered_within_60s_releases_the_lane_as_reported() {
        // RW21 (b) · RL12 (b) 제시간 전달 — 드레인 30초째에 서버가 붙잡던 finish 에 답한다. 레인은 그 큐가
        // 끝나자 곧 참으로 풀리고(60초를 채우지 않는다) 「restarting anyway」 는 없다
        let (_srv, w, logs, hand, sender, release, rx, data) = held_finish_queue("drain-30");
        hand.advance(30.0);
        assert_eq!(after_reads(&hand, &rx, 3), None);
        release.send(()).unwrap();
        let got = Mutex::new(None);
        assert!(wait_until(10.0, || {
            if let Ok(v) = rx.try_recv() {
                *got.lock().unwrap() = Some(v);
            }
            got.lock().unwrap().is_some()
        }), "the lane did not let go when its queue was delivered");
        assert_eq!(*got.lock().unwrap(), Some(true));
        assert!(sender.ob.state().done);
        assert!(!logs.lock().unwrap().iter().any(|l| l.ends_with("restarting anyway")), "{:?}", logs.lock().unwrap());
        w.stopping.set();
        sender.join(5.0);
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw21_drain_m5q_a_lane_409_drains_a_following_worker_instead_of_exiting() {
        // RW21 · M5q ④ — 따라가는 워커의 레인 재등록이 버전 409 면 종료하지 않고 드레인한다. 잡이
        // 없으니 곧 드레인을 마치고 다시 실행한다
        let r = Arc::new(AtomicI64::new(0));
        let r2 = r.clone();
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
        let data = tmp("drain-lane");
        let (w, logs) = following_worker(&srv.url(), &data, 1, Clock::default());
        let (code, execs) = run_capturing_exec(&w);
        let logs = logs.lock().unwrap().clone();
        assert_eq!(code, Ok(1), "{logs:?}");
        assert_eq!(execs.lock().unwrap().len(), 1, "{logs:?}");
        assert!(logs.iter().any(|l| l == &format!("lane 1: server runs v9.9.9 — {}", drain::DRAINING)), "{logs:?}");
        let _ = std::fs::remove_dir_all(&data);
    }

    // ── M5u PR5: 호스트 사실 · 능력 보고 · 표본 (RW19) ──

    fn bodies(srv: &crate::http::testserver::Server, line_start: &str) -> Vec<Value> {
        srv.requests()
            .iter()
            .filter(|r| r.request_line().starts_with(line_start))
            .map(|r| json::parse(std::str::from_utf8(&r.body).unwrap()).unwrap())
            .collect()
    }

    fn keys(v: &Value) -> Vec<String> {
        match v {
            Value::Object(items) => items.iter().map(|(k, _)| k.clone()).collect(),
            _ => Vec::new(),
        }
    }

    #[test]
    fn rw19_worker_a_register_and_the_report_carry_the_host_facts_before_the_first_claim() {
        // RW19 (a)(c) — 등록 본문에 호스트 사실 아홉 키(`python` 은 앞단 값), 등록 뒤 레인이 뜨기 전에
        // 명세를 다시 받아 능력 보고를 보낸다. 보고의 키 순서 · host_key 꼴 · 같은 호스트 사실
        use crate::tar::tests::{gzip, tar_bytes};
        let srv = job_server(claim_answer(r#"["/bin/sh", "-c", "true"]"#, ""), gzip(&tar_bytes(&[])));
        let data = tmp("rw19-reg");
        let (w, _logs) = worker_at(&srv.url(), &data, true);
        assert_eq!(run_worker(&w), Ok(0));
        let reg = &bodies(&srv, "POST /worker/register")[0];
        assert_eq!(
            keys(reg),
            ["worker_session_id", "pool", "lanes", "host_name", "version", "worker_protocol", "previous_sessions", "unverified_sessions", "host", "worker_impl"]
        );
        let host_doc = reg.get("host").unwrap();
        assert_eq!(keys(host_doc), host::HOST_KEYS);
        assert_eq!(host_doc.get("python"), Some(&Value::Str("3.11.15".into())));
        let caps = bodies(&srv, "POST /worker/capabilities");
        assert_eq!(caps.len(), 1);
        assert_eq!(keys(&caps[0]), ["worker_session_id", "generation", "host_key", "accept_any", "fingerprint", "presets", "repos", "host"]);
        assert!(caps[0].get("host").unwrap().same(host_doc));
        let key = caps[0].get("host_key").and_then(Value::as_str).unwrap();
        assert_eq!(key, host::host_key_from(host::hardware_id().as_deref(), "build-02"), "the reported host_key is not this machine's");
        let lines = lines(&srv);
        let report = lines.iter().position(|l| l.starts_with("POST /worker/capabilities")).unwrap();
        let claim = lines.iter().position(|l| l.starts_with("POST /worker/claim")).unwrap();
        assert!(report < claim, "{lines:?}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw19_worker_a_a_re_registration_sends_the_host_facts_and_forgets_the_generation() {
        // RW19 (a) — 도는 중의 재등록도 호스트 사실을 싣고, 서버가 이 워커의 보고를 지웠으니 세대를
        // 잊는다(다음 heartbeat 이 다시 잰다, M5n §19-5)
        let srv = start(|req, _| {
            let path = req.request_line().split(' ').nth(1).unwrap_or("").to_string();
            Some(match path.as_str() {
                "/worker/register" => answer(200, r#"{"name": "build-02", "heartbeat_seconds": 1}"#),
                "/worker/spec?pool=mac" => answer(200, r#"{"generation": "g1", "presets": []}"#),
                _ => answer(200, "{}"),
            })
        });
        let data = tmp("rw19-rereg");
        let (w, _logs) = worker_at(&srv.url(), &data, false);
        assert!(w.measure_and_report());
        assert_eq!(w.reporter.generation().as_deref(), Some("g1"));
        assert!(w.register_running().is_ok());
        assert_eq!(w.reporter.generation(), None);
        let reg = &bodies(&srv, "POST /worker/register")[0];
        assert_eq!(keys(reg.get("host").unwrap()), host::HOST_KEYS);
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw19_worker_c_a_new_generation_in_the_heartbeat_measures_again_off_the_heartbeat_thread() {
        // RW19 (c) — heartbeat 응답의 `generation` 이 보고한 세대와 다르면 따로 띄운 스레드에서 다시
        // 재서 보낸다. 같은 세대면(주기 안) 보내지 않는다. 세대를 안 보내는 서버에는 보고하지 않는다
        let served = Arc::new(Mutex::new(String::from("g1")));
        let g2 = served.clone();
        let srv = start(move |req, _| {
            let path = req.request_line().split(' ').nth(1).unwrap_or("").to_string();
            let g = g2.lock().unwrap().clone();
            Some(match path.as_str() {
                "/worker/spec?pool=mac" => answer(200, &format!(r#"{{"generation": "{g}", "presets": []}}"#)),
                "/worker/heartbeat" => answer(200, &format!(r#"{{"generation": "{g}"}}"#)),
                _ => answer(200, "{}"),
            })
        });
        let data = tmp("rw19-gen");
        let (w, _logs) = worker_at(&srv.url(), &data, false);
        assert!(w.measure_and_report());
        let count = || bodies(&srv, "POST /worker/capabilities").len();
        assert!(w.heartbeat_once());
        // 같은 세대 — 다시 재지 않는다(그사이 다른 보고가 가면 빨개진다)
        assert!(!w.reporter.due(Some(&Value::Str("g1".into())), w.mono()));
        assert_eq!(count(), 1);
        *served.lock().unwrap() = "g2".into();
        assert!(w.heartbeat_once());
        assert!(wait_until(10.0, || count() == 2), "a new generation was not measured");
        assert!(wait_until(10.0, || w.reporter.generation().as_deref() == Some("g2")));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn rw19_worker_d_the_heartbeat_carries_a_fresh_host_sample_and_drops_a_stale_one() {
        // RW19 (d) — 표본이 있으면 heartbeat 끝에 `host_sample`(Python `host_json` 에서 다섯 키를 뺀
        // 것), 3 × 주기보다 낡으면 키째 보내지 않는다(fail-open 구멍을 막는다, M5f §3.1)
        let srv = start(|_, _| Some(answer(200, "{}")));
        let data = tmp("rw19-sample");
        let (clock, hand) = hand_clock(wall_now());
        let (w, _logs) = worker_with_clock(&srv.url(), &data, clock);
        let sampler = Sampler::new(w.h.host.clone(), data.clone());
        let raw = || host::Raw {
            cpu: host::parse_top_cpu("CPU usage: 1.0% user, 2.0% sys, 97.0% idle"),
            memory: host::mac_memory(None, Some(1024)),
            load: Some([0.5, 0.5, 0.5]),
            top: Vec::new(),
            gpu: None,
            gpu_note: None,
            gpu_note_code: None,
        };
        sampler.record(raw(), w.epoch());
        *lock(&w.sampler) = Some(sampler);
        assert!(w.heartbeat_call(Vec::new(), 1, 0).is_ok());
        let hb = bodies(&srv, "POST /worker/heartbeat");
        assert_eq!(keys(&hb[0]), ["worker_session_id", "jobs", "seq", "claims_settled", "host_sample"]);
        let sample = hb[0].get("host_sample").unwrap();
        assert_eq!(keys(sample).first().map(String::as_str), Some("interval_seconds"));
        assert!(sample.get("name").is_none() && sample.get("stale").is_none() && sample.get("sampled_at").is_none());
        hand.advance(3.0 * 5.0 + 1.0);
        assert!(w.heartbeat_call(Vec::new(), 2, 0).is_ok());
        let hb = bodies(&srv, "POST /worker/heartbeat");
        assert_eq!(keys(&hb[1]), ["worker_session_id", "jobs", "seq", "claims_settled"]);
        let _ = std::fs::remove_dir_all(&data);
    }

    // ── M5u PR5: git_ref 잡 (RW17 · RW16 c) ──

    fn git_claim(repo: &str, r: &str, sha: &str) -> String {
        format!(
            concat!(
                r#"{{"job": {{"id": 1, "preset": "lin", "state": "running", "#,
                r#""source": {{"mode": "git_ref", "repo": "{}", "ref": "{}", "sha": "{}"}}, "#,
                r#""requester": {{"name": "ci", "label": "ci"}}, "inputs": {{}}}}, "#,
                r#""preset": {{"name": "lin", "argv": ["/bin/sh", "-c", "cat f; git rev-parse HEAD"], "env": {{}}, "env_passthrough": ["PATH", "HOME"]}}}}"#
            ),
            repo, r, sha
        )
    }

    fn git_worker(url: &str, data: &Path, repos: Vec<handoff::Repo>) -> (Arc<Worker>, Logs) {
        let logs: Logs = Arc::new(Mutex::new(Vec::new()));
        let l2 = logs.clone();
        let mut client = WorkerClient::new(url, "tok").unwrap();
        client.pool = Some("mac".into());
        let mut h = loop_handoff(url, data, true);
        h.repos = repos;
        let w = Worker::new(h, client, "build-02".into(), Arc::new(move |m: &str| l2.lock().unwrap().push(m.to_string())), Clock::default());
        (w, logs)
    }

    fn finish_of(srv: &crate::http::testserver::Server) -> String {
        let reqs = srv.requests();
        let fin = reqs.iter().find(|r| r.request_line().contains("/finish ")).expect("no finish");
        String::from_utf8(fin.body.clone()).unwrap()
    }

    fn log_of(srv: &crate::http::testserver::Server) -> String {
        srv.requests()
            .iter()
            .filter(|r| r.request_line().contains("/jobs/1/log "))
            .map(|r| String::from_utf8_lossy(&r.body).into_owned())
            .collect()
    }

    #[cfg(unix)]
    #[test]
    fn rw17_worker_a_a_git_ref_job_runs_on_the_submitted_sha_from_this_workers_repos() {
        // RW17 (a) — 서버는 저장소 이름만 준다. URL 은 이 워커의 `[[repos]]` 의 것이고, 제출 때 확정한
        // sha 를 분리 헤드로 돈다. 미러는 data_dir/mirrors/<이름> 이고 잡이 끝나도 남는다
        let d = git::tests::tmp("worker-ref");
        let (remote, first, _second) = git::tests::remote(&d);
        let srv = job_server(git_claim("app", "main", &first), Vec::new());
        let data = d.join("data");
        let repos = vec![handoff::Repo { name: "app".into(), url: remote.display().to_string(), token_file: None }];
        let (w, logs) = git_worker(&srv.url(), &data, repos);
        assert_eq!(run_worker(&w), Ok(0));
        let fin = finish_of(&srv);
        assert!(fin.contains(r#""outcome": "succeeded", "exit_code": 0"#), "{fin} {:?}", logs.lock().unwrap());
        let log = log_of(&srv);
        assert!(log.contains(&format!("one\n{first}\n")), "{log:?}");
        assert!(data.join("mirrors/app/HEAD").is_file());
        // git 이 남긴 줄은 그 잡의 로그 파일과 서버 로그로(Python `_materialize` 의 `_log`)
        let local = std::fs::read_to_string(data.join("jobs/1/log.txt")).unwrap();
        assert!(local.starts_with("[rcm] fetching main from app\n"), "{local}");
        assert!(!srv.requests().iter().any(|r| r.request_line().contains("/tree ")), "a git_ref job asked for a snapshot");
        let _ = std::fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn rq32_worker_git_ref_lines_reach_the_server() {
        // M15 RQ32 — 워커가 자재화하며 남기는 줄은 서버 로그에도 간다. 로컬 레인의 로그와 같은 꼴로
        // 첫 줄이 가져오는 줄이고, 체크아웃 줄은 스크립트 출력보다 앞에 온다. 워커 쪽 파일에도 그대로 남는다
        let d = git::tests::tmp("worker-rq32");
        let (remote, first, _second) = git::tests::remote(&d);
        let srv = job_server(git_claim("app", "main", &first), Vec::new());
        let data = d.join("data");
        let repos = vec![handoff::Repo { name: "app".into(), url: remote.display().to_string(), token_file: None }];
        let (w, logs) = git_worker(&srv.url(), &data, repos);
        assert_eq!(run_worker(&w), Ok(0));
        let fin = finish_of(&srv);
        assert!(fin.contains(r#""outcome": "succeeded", "exit_code": 0"#), "{fin} {:?}", logs.lock().unwrap());
        let log = log_of(&srv);
        assert!(log.starts_with("[rcm] fetching main from app\n"), "{log:?}");
        let checked = format!("[rcm] checked out {}\n", &first[..7]);
        let at = log.find(&checked).unwrap_or_else(|| panic!("no checkout line in {log:?}"));
        assert_eq!(log.matches(&checked).count(), 1, "{log:?}");
        let out = log.find("one\n").unwrap_or_else(|| panic!("no script output in {log:?}"));
        assert!(at < out, "the checkout line must come before the script output: {log:?}");
        let local = std::fs::read_to_string(data.join("jobs/1/log.txt")).unwrap();
        assert!(local.starts_with("[rcm] fetching main from app\n"), "{local}");
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn rw16_c_rw17_worker_a_repo_this_worker_does_not_have_is_repo_missing_where_worker() {
        // RW16 (c) — 서버에는 있고 이 워커에는 없는 저장소: 프로세스 없이 failed + repo_missing(where=worker)
        let srv = job_server(git_claim("other", "main", "0123456789abcdef0123456789abcdef01234567"), Vec::new());
        let d = git::tests::tmp("worker-missing");
        // 이 워커에는 다른 이름의 저장소 하나 — 서버가 준 이름으로만 찾는다
        let repos = vec![handoff::Repo { name: "app".into(), url: d.join("app.git").display().to_string(), token_file: None }];
        let (w, _logs) = git_worker(&srv.url(), &d, repos);
        assert_eq!(run_worker(&w), Ok(0));
        let fin = finish_of(&srv);
        assert!(
            fin.contains(r#""summary": "repo 'other' is not configured on this worker", "summary_code": "repo_missing", "summary_args": {"repo": "other", "where": "worker"}"#),
            "{fin}"
        );
        assert!(fin.contains(r#""outcome": "failed", "exit_code": null"#), "{fin}");
        let _ = std::fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn rw17_worker_b_a_force_pushed_commit_and_a_failing_git_close_with_their_codes() {
        // RW17 (b) — 사라진 커밋은 commit_missing(짧은 sha). git 이 실패하면 git_failed 의 구조만 공개하고
        // 원문(stderr)은 보호된 잡 로그로 간다
        let d = git::tests::tmp("worker-gone");
        let (remote, _first, _second) = git::tests::remote(&d);
        let lost = "0123456789abcdef0123456789abcdef01234567";
        let srv = job_server(git_claim("app", "main", lost), Vec::new());
        let repos = vec![handoff::Repo { name: "app".into(), url: remote.display().to_string(), token_file: None }];
        let (w, _logs) = git_worker(&srv.url(), &d.join("data"), repos);
        assert_eq!(run_worker(&w), Ok(0));
        let fin = finish_of(&srv);
        assert!(
            fin.contains(r#""summary": "commit 0123456 not found after fetch (ref moved or was force-pushed?)", "summary_code": "commit_missing", "summary_args": {"sha": "0123456"}"#),
            "{fin}"
        );
        // 없는 원격 — git fetch 가 실패한다
        let srv = job_server(git_claim("app", "main", lost), Vec::new());
        let gone = d.join("no-such-remote.git");
        let repos = vec![handoff::Repo { name: "app".into(), url: gone.display().to_string(), token_file: None }];
        let (w, _logs) = git_worker(&srv.url(), &d.join("data2"), repos);
        assert_eq!(run_worker(&w), Ok(0));
        let fin = finish_of(&srv);
        assert!(
            fin.contains(r#""summary": "git fetch failed (exit 128), see the job log", "summary_code": "git_failed", "summary_args": {"kind": "exit", "op": "git fetch", "code": 128}"#),
            "{fin}"
        );
        assert!(!fin.contains(gone.to_str().unwrap()), "the remote path is in the public summary");
        let log = log_of(&srv);
        // 자재화 줄이 서버 로그의 첫 줄이 되고(M15 §4.5), 실패 줄은 그 뒤에 온다
        assert!(log.starts_with("[rcm] fetching main from app\n"), "{log:?}");
        assert!(log.contains("[rcm] git fetch failed (exit 128) — see the job log\n"), "{log:?}");
        let _ = std::fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn rw17_worker_c_a_token_file_never_reaches_the_server() {
        // RW17 (c) — `token_file` 의 토큰은 서버로 가지 않는다: 어느 요청 본문에도 그 값이 없다. 못 읽는
        // 파일이면 git_failed(no_credential 은 닫힌 kind 가 아니라 kind 없이 「failed, see the job log」)
        let d = git::tests::tmp("worker-cred");
        let (remote, first, _second) = git::tests::remote(&d);
        let token = d.join("token");
        let secret = format!("tok{}", "en-in-a-file-y");
        std::fs::write(&token, &secret).unwrap();
        let srv = job_server(git_claim("app", "main", &first), Vec::new());
        let repos = vec![handoff::Repo { name: "app".into(), url: remote.display().to_string(), token_file: Some(token.display().to_string()) }];
        let (w, _logs) = git_worker(&srv.url(), &d.join("data"), repos);
        assert_eq!(run_worker(&w), Ok(0));
        assert!(finish_of(&srv).contains(r#""outcome": "succeeded""#));
        // 자재화 줄이 서버 로그에 간다 — 저장소 이름만 있고 URL 도 토큰도 없다(M15 RQ67)
        assert!(log_of(&srv).contains("[rcm] fetching main from app\n"), "{}", log_of(&srv));
        for r in srv.requests() {
            assert!(!String::from_utf8_lossy(&r.body).contains(&secret), "{}", r.request_line());
            assert!(!r.request_line().contains(&secret));
        }
        // 디스크에도 없다 — 미러의 `config`, 잡 로그, 세션 큐 어디에도 토큰 값이 적히지 않는다. 데이터
        // 폴더의 파일을 모두 훑는다(워크스페이스 `.git/config` 는 `git::tests::rw17_c_` 가 본다)
        let mut stack = vec![d.join("data")];
        let mut scanned = 0;
        while let Some(dir) = stack.pop() {
            for e in std::fs::read_dir(&dir).unwrap().flatten() {
                let p = e.path();
                if e.file_type().unwrap().is_dir() {
                    stack.push(p);
                } else if let Ok(bytes) = std::fs::read(&p) {
                    scanned += 1;
                    assert!(!String::from_utf8_lossy(&bytes).contains(&secret), "the token is in {}", p.display());
                }
            }
        }
        assert!(scanned > 0 && d.join("data/mirrors/app/config").is_file());
        let srv = job_server(git_claim("app", "main", &first), Vec::new());
        let missing = d.join("missing-token");
        let repos = vec![handoff::Repo { name: "app".into(), url: remote.display().to_string(), token_file: Some(missing.display().to_string()) }];
        let (w, _logs) = git_worker(&srv.url(), &d.join("data2"), repos);
        assert_eq!(run_worker(&w), Ok(0));
        let fin = finish_of(&srv);
        assert!(fin.contains(r#""summary": "git fetch failed, see the job log", "summary_code": "git_failed", "summary_args": {"op": "git fetch"}"#), "{fin}");
        assert!(!fin.contains(missing.to_str().unwrap()));
        let _ = std::fs::remove_dir_all(&d);
    }

    /// 데이터 폴더의 파일을 모두 읽어 `needles` 중 하나라도 있으면 그 경로(훑은 파일 수와 함께)
    fn scan_for(dir: &Path, needles: &[&str]) -> (usize, Option<String>) {
        let mut stack = vec![dir.to_path_buf()];
        let mut scanned = 0;
        while let Some(dir) = stack.pop() {
            for e in std::fs::read_dir(&dir).unwrap().flatten() {
                let p = e.path();
                if e.file_type().unwrap().is_dir() {
                    stack.push(p);
                } else if let Ok(bytes) = std::fs::read(&p) {
                    scanned += 1;
                    let text = String::from_utf8_lossy(&bytes);
                    if needles.iter().any(|n| text.contains(n)) {
                        return (scanned, Some(p.display().to_string()));
                    }
                }
            }
        }
        (scanned, None)
    }

    #[cfg(unix)]
    #[test]
    fn rw17_worker_c_a_credential_in_the_url_never_leaves_git() {
        // RW17 (c) — `[[repos]]` 의 URL 에 박힌 자격(`scheme://user:password@host/…`)으로 git_ref 잡을
        // 끝까지 돈다. 그 자격은 git 의 argv 로만 간다(Python `gitops` 와 같은 자리 — 지우는 곳은 git 의
        // URL 익명화다): 어느 요청(줄 · 본문)에도, 잡 로그 · 공개 요약에도, 잡이 도는 동안의 작업 공간
        // (`.git` 전체를 잡이 훑는다)에도, 끝난 뒤의 데이터 폴더(미러 `config` · `FETCH_HEAD`, 세션 큐)
        // 에도 없다. 원격이 없어 실패해도 같다(요약은 구조만)
        let d = git::tests::tmp("worker-url-cred");
        let (remote, first, _second) = git::tests::remote(&d);
        let secret = format!("pass{}", "word-in-the-url-z");
        let user = "x-access-token";
        let url = format!("file://{user}:{secret}@localhost{}", remote.display());
        let claim = format!(
            concat!(
                r#"{{"job": {{"id": 1, "preset": "lin", "state": "running", "#,
                r#""source": {{"mode": "git_ref", "repo": "app", "ref": "main", "sha": "{}"}}, "#,
                r#""requester": {{"name": "ci", "label": "ci"}}, "inputs": {{}}}}, "#,
                r#""preset": {{"name": "lin", "argv": ["/bin/sh", "-c", "cat f; cat .git/config; grep -rlF {} . || echo ws-clean"], "env": {{}}, "env_passthrough": ["PATH", "HOME"]}}}}"#
            ),
            first, user
        );
        let srv = job_server(claim, Vec::new());
        let repos = vec![handoff::Repo { name: "app".into(), url: url.clone(), token_file: None }];
        let (w, logs) = git_worker(&srv.url(), &d.join("data"), repos);
        assert_eq!(run_worker(&w), Ok(0));
        let fin = finish_of(&srv);
        assert!(fin.contains(r#""outcome": "succeeded""#), "{fin}");
        let log = log_of(&srv);
        assert!(log.contains("one\n") && log.contains("ws-clean\n"), "{log:?}");
        assert!(log.contains("[rcm] fetching main from app\n"), "{log:?}");
        let check = |srv: &crate::http::testserver::Server, logs: &Logs, data: &Path| {
            for r in srv.requests() {
                let body = String::from_utf8_lossy(&r.body).into_owned();
                for needle in [secret.as_str(), user] {
                    assert!(!body.contains(needle) && !r.request_line().contains(needle), "{needle} in {}: {body}", r.request_line());
                }
            }
            let said = logs.lock().unwrap().join("\n");
            assert!(!said.contains(&secret) && !said.contains(user), "{said}");
            let (scanned, hit) = scan_for(data, &[secret.as_str(), user]);
            assert_eq!(hit, None, "the URL credential is on disk");
            assert!(scanned > 0 && data.join("mirrors/app/config").is_file());
        };
        check(&srv, &logs, &d.join("data"));
        // 없는 원격 — git 이 실패해도 자격은 요약 · 로그 · 디스크에 없다
        let gone = format!("file://{user}:{secret}@localhost{}", d.join("no-such.git").display());
        let srv = job_server(git_claim("app", "main", &first), Vec::new());
        let repos = vec![handoff::Repo { name: "app".into(), url: gone, token_file: None }];
        let (w, logs) = git_worker(&srv.url(), &d.join("data2"), repos);
        assert_eq!(run_worker(&w), Ok(0));
        let fin = finish_of(&srv);
        assert!(fin.contains(r#""summary_code": "git_failed", "summary_args": {"kind": "exit", "op": "git fetch", "code": 128}"#), "{fin}");
        // git 이 남긴 줄(원격 경로가 든 `fatal:`)은 보호된 잡 로그 파일에 있다 — 훑는 범위에 든다
        assert!(scan_for(&d.join("data2"), &["[git] fatal:"]).1.is_some(), "git's own lines are not on disk");
        check(&srv, &logs, &d.join("data2"));
        let _ = std::fs::remove_dir_all(&d);
    }

    // ── M5u PR5: 산출물 (RW18 · F50) ──

    fn artifact_claim(argv: &str, policy: &str) -> String {
        format!(
            concat!(
                r#"{{"job": {{"id": 1, "preset": "lin", "state": "running", "source": {{"mode": "tree"}}, "#,
                r#""requester": {{"name": "ci", "label": "ci"}}, "inputs": {{}}}}, "#,
                r#""preset": {{"name": "lin", "argv": {}, "env": {{}}, "env_passthrough": ["PATH"]}}, "#,
                r#""artifacts": {}}}"#
            ),
            argv, policy
        )
    }

    fn finish_artifacts(srv: &crate::http::testserver::Server) -> Option<Value> {
        let reqs = srv.requests();
        let fin = reqs.iter().find(|r| r.request_line().contains("/finish "))?;
        let body = json::parse(std::str::from_utf8(&fin.body).unwrap()).unwrap();
        body.get("artifacts").cloned()
    }

    fn bundles(data: &Path) -> Vec<PathBuf> {
        let Ok(entries) = std::fs::read_dir(data.join("artifacts")) else { return Vec::new() };
        entries.flatten().map(|e| e.path().join("bundle.tar")).filter(|p| p.is_file()).collect()
    }

    #[cfg(unix)]
    #[test]
    fn rw18_worker_a_the_bundle_is_collected_before_the_workspace_goes_and_never_reported_ready_unsent() {
        // RW18 (a)(b) · F50 — 잡이 끝나면 워크스페이스를 지우기 전에 글롭에 맞는 파일을 묶음으로 모은다.
        // finish 의 처분은 그 묶음의 수를 싣고, 올리지 못한 묶음을 `ready` 로 위장하지 않는다(올렸으면
        // PUT 하나와 `ready`, 아니면 `failed` + `upload_failed`)
        let script = r#"["/bin/sh", "-c", "mkdir -p out/sub && echo one > out/a.txt && echo two > out/sub/b.txt && ln -s a.txt out/link.txt && echo x > out/c.png"]"#;
        let policy = r#"{"globs": ["out/**/*.txt"], "max_files": 10}"#;
        use crate::tar::tests::{gzip, tar_bytes};
        let srv = job_server(artifact_claim(script, policy), gzip(&tar_bytes(&[])));
        let data = tmp("rw18-a");
        let (w, _logs) = worker_at(&srv.url(), &data, true);
        assert_eq!(run_worker(&w), Ok(0));
        let d = finish_artifacts(&srv).expect("the finish has no artifacts disposition");
        assert_eq!(d.get("file_count"), Some(&Value::Int(2)), "{}", json::dumps_sorted(&d));
        assert_eq!(d.get("total_bytes"), Some(&Value::Int(8)));
        assert_eq!(d.get("skipped_count"), Some(&Value::Int(1)), "the symlink was not skipped");
        // RW18 (c) · RW12 (b) — 묶음은 보고 큐에서 finish 바로 앞에 PUT 하나로 올라가고(본문은 스풀의
        // 바이트 그대로), 그 뒤에야 finish 가 `ready` 를 싣는다
        let reqs = srv.requests();
        let puts: Vec<usize> = (0..reqs.len()).filter(|&i| reqs[i].request_line().starts_with("PUT /worker/jobs/1/artifacts")).collect();
        let fin = reqs.iter().position(|r| r.request_line().contains("/finish ")).unwrap();
        assert_eq!(d.get("state"), Some(&Value::Str("ready".into())), "{}", json::dumps_sorted(&d));
        assert_eq!(puts.len(), 1, "ready without exactly one upload");
        assert!(puts[0] < fin, "the finish went before the upload");
        // 스풀은 지우지 않는다 — 다시 올릴 수 있어야 한다. 워크스페이스는 지웠다
        let found = bundles(&data);
        assert_eq!(found.len(), 1, "{found:?}");
        assert!(reqs[puts[0]].body == std::fs::read(&found[0]).unwrap(), "the PUT body is not the spooled bundle");
        let listing = std::process::Command::new("tar").arg("-tf").arg(&found[0]).output().unwrap();
        assert_eq!(String::from_utf8_lossy(&listing.stdout), "out/a.txt\nout/sub/b.txt\n");
        assert!(!data.join("workspaces/1").exists());
        let _ = std::fs::remove_dir_all(&data);
    }

    #[cfg(unix)]
    #[test]
    fn rw18_worker_a_a_green_job_with_collect_on_failure_sends_no_disposition() {
        // RW18 (a) — `collect_on = "failure"` 면 성공한 잡은 모으지 않는다. 처분 키가 없으면 서버는
        // `unknown` 으로 읽는다(빈 수집 `empty` 와 다르다)
        let policy = r#"{"globs": ["*.txt"], "collect_on": "failure"}"#;
        use crate::tar::tests::{gzip, tar_bytes};
        let srv = job_server(artifact_claim(r#"["/bin/sh", "-c", "echo a > a.txt"]"#, policy), gzip(&tar_bytes(&[])));
        let data = tmp("rw18-green");
        let (w, _logs) = worker_at(&srv.url(), &data, true);
        assert_eq!(run_worker(&w), Ok(0));
        assert_eq!(finish_artifacts(&srv), None);
        assert!(bundles(&data).is_empty());
        // 실패한 잡은 모은다
        let srv = job_server(artifact_claim(r#"["/bin/sh", "-c", "echo a > a.txt; exit 3"]"#, policy), gzip(&tar_bytes(&[])));
        let data2 = tmp("rw18-red");
        let (w, _logs) = worker_at(&srv.url(), &data2, true);
        assert_eq!(run_worker(&w), Ok(0));
        let d = finish_artifacts(&srv).expect("a failed job was not collected");
        assert_eq!(d.get("file_count"), Some(&Value::Int(1)));
        let _ = std::fs::remove_dir_all(&data);
        let _ = std::fs::remove_dir_all(&data2);
    }

    #[cfg(unix)]
    #[test]
    fn rw18_worker_b_a_bundle_over_its_limit_is_dropped_with_the_counts() {
        // RW18 (b) — 상한을 넘긴 묶음은 통째로 버리고(`dropped` + `over_files`) 그 수치만 공개한다
        let policy = r#"{"globs": ["*.txt"], "max_files": 1}"#;
        use crate::tar::tests::{gzip, tar_bytes};
        let srv = job_server(artifact_claim(r#"["/bin/sh", "-c", "echo a > a.txt; echo b > b.txt"]"#, policy), gzip(&tar_bytes(&[])));
        let data = tmp("rw18-limit");
        let (w, _logs) = worker_at(&srv.url(), &data, true);
        assert_eq!(run_worker(&w), Ok(0));
        let d = finish_artifacts(&srv).unwrap();
        assert_eq!(
            crate::client::dumps(&d),
            r#"{"state": "dropped", "bundle_sha256": null, "file_count": 0, "total_bytes": 0, "skipped_count": 0, "reason_code": "over_files", "reason_args": {"limit": 1, "seen": 2}}"#
        );
        assert!(!srv.requests().iter().any(|r| r.request_line().starts_with("PUT ")));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[cfg(unix)]
    #[test]
    fn rw18_worker_a_a_timed_out_or_cancelled_job_collects_within_the_cancel_budget() {
        // RW18 (a) — 취소 · 시간초과 잡은 `cancel_timeout_seconds`(기본 5초) 예산 안에서 모은다. 걷는
        // 동안 단조 시계가 그 예산을 넘기면 `dropped` + `timed_out`. 평범하게 끝난 잡은 `timeout_seconds`
        let data = tmp("rw18-budget");
        let srv = start(|_, _| Some(answer(200, "{}")));
        let (w, _logs) = worker_with_clock(&srv.url(), &data, racing_clock(wall_now(), 3.0));
        let claimed = json::parse(&artifact_claim(r#"["true"]"#, r#"{"globs": ["*.txt"]}"#)).unwrap();
        lock(&w.claims).insert(1, claimed.clone());
        let spec = w.spec_from_claim(&claimed).unwrap();
        for name in ["a.txt", "b.txt", "c.txt"] {
            std::fs::create_dir_all(&spec.workspace).unwrap();
            std::fs::write(spec.workspace.join(name), b"x").unwrap();
        }
        let result = |timed_out: bool| runner::RunResult {
            rc: if timed_out { None } else { Some(1) },
            started: 0.0,
            finished: 0.0,
            cancelled: false,
            timed_out,
            lost: false,
            term_sent_at: None,
            kill_sent: false,
            group_gone: None,
        };
        let forced = w.collect_artifacts(1, &spec, &result(true)).unwrap();
        assert_eq!((forced.state, forced.reason_code), (collect::DROPPED, Some("timed_out")), "{forced:?}");
        assert_eq!(forced.reason_args.as_ref().map(json::dumps_sorted).as_deref(), Some(r#"{"seconds": 5}"#));
        let plain = w.collect_artifacts(1, &spec, &result(false)).unwrap();
        assert_ne!(plain.state, collect::DROPPED, "{plain:?}");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[cfg(unix)]
    #[test]
    fn p6_g5_a_death_between_the_bundle_and_the_finish_record_sends_neither_on_the_next_start() {
        // P6-1 G5 — 워커가 묶음을 모아 큐에 `pending` 으로 저장한 뒤, finish 기록을 큐에 적기 전에
        // 죽었다(collect_artifacts 와 finish 사이). 다음 프로세스는 그 세션을 죽은 세션 D 로 읽고 D 의
        // 로그만 보낸다. 결과를 모르니 finish 는 보내지 않고 묶음도 올리지 않는다(Python `_JobSender`
        // 의 「D 의 끝나지 않은 잡」 갈래). 등록은 D 를 넘겨 서버가 그 잡을 닫게 하고, D 의 폴더는
        // 지운다. 그다음 시작도 그 잡의 묶음 · finish 를 보내지 않는다. 스풀은 나이로 쓸어 간다
        let srv = dead_server(|p, _| answer(200, if p.ends_with("/log") { r#"{"offset": 6}"# } else { "{}" }));
        let data = tmp("g5-window");
        let (a, _) = worker_at(&srv.url(), &data, false);
        let owner = session::owner_of(&srv.url(), "", "build-02");
        let s = SessionDir::prepare(&data, a.session_id(), owner, 2.0, Notes::new(Arc::new(|_: &str| {}))).unwrap();
        let ob = Arc::new(JobOutbox::new(Some(s.job_dir(1))));
        ob.append(b"built\n");
        ob.save();
        *lock(&a.session) = Some(s);
        let proc: Arc<dyn Proc> = Arc::clone(&a) as Arc<dyn Proc>;
        let sender = JobSender::new(proc, 1, ob.clone(), a.client.clone(), None, false);
        lock(&a.st).senders.insert(1, sender.clone());
        let claimed = json::parse(&artifact_claim(r#"["true"]"#, r#"{"globs": ["*.txt"]}"#)).unwrap();
        lock(&a.claims).insert(1, claimed.clone());
        let spec = a.spec_from_claim(&claimed).unwrap();
        std::fs::create_dir_all(&spec.workspace).unwrap();
        std::fs::write(spec.workspace.join("a.txt"), b"x").unwrap();
        let ran = runner::RunResult { rc: Some(0), started: 0.0, finished: 0.0, cancelled: false, timed_out: false, lost: false, term_sent_at: None, kill_sent: false, group_gone: None };
        let out = a.collect_artifacts(1, &spec, &ran).unwrap();
        assert_eq!(out.state, collect::READY, "{out:?}");
        // 여기서 죽는다 — finish 는 적지 않았다. 세션 락이 풀린다
        let dead = a.session_id().to_string();
        let on_disk = JobOutbox::load(&data.join("worker-sessions").join(&dead).join("jobs/1")).expect("the queue was not on disk");
        assert!(on_disk.state().finish.is_none());
        assert_eq!(on_disk.state().bundle.as_ref().and_then(|b| b.get("state")).cloned(), Some(Value::Str("pending".into())));
        drop(on_disk);
        *lock(&a.session) = None;
        let sent_for_job = |srv: &crate::http::testserver::Server| -> Vec<String> {
            lines(srv).into_iter().filter(|l| l.starts_with("PUT /worker/jobs/1/artifacts") || l.starts_with("POST /worker/jobs/1/finish")).collect()
        };
        for round in 0..2 {
            let before = srv.requests().len();
            let (b, logs) = worker_with_clock(&srv.url(), &data, racing_clock(wall_now(), 1.0));
            assert!(run_until_registered(&b, &srv, 60.0).is_some(), "round {round}: {:?}", logs.lock().unwrap());
            assert_eq!(sent_for_job(&srv), Vec::<String>::new(), "round {round}: the bundle or a finish went for the dead job");
            let reqs = srv.requests();
            let reg = reqs[before..].iter().find(|r| r.request_line().starts_with("POST /worker/register")).unwrap();
            let body = String::from_utf8(reg.body.clone()).unwrap();
            if round == 0 {
                assert!(reqs[before..].iter().any(|r| r.request_line().starts_with("POST /worker/jobs/1/log")), "D's log did not go");
                assert!(body.contains(&format!(r#""previous_sessions": ["{dead}"]"#)), "{body}");
                assert!(!data.join("worker-sessions").join(&dead).exists(), "the reported dead folder is still there");
            } else {
                assert!(!body.contains(&dead), "the dead session came back: {body}");
            }
        }
        assert_eq!(bundles(&data).len(), 1, "the spool goes by age, not here");
        let _ = std::fs::remove_dir_all(&data);
    }

    /// 폴더나 파일의 mtime 을 epoch 초로 맞춘다
    fn set_mtime(path: &Path, epoch: f64) {
        let t = UNIX_EPOCH + Duration::from_secs_f64(epoch);
        std::fs::File::open(path).unwrap().set_modified(t).unwrap();
    }

    #[cfg(unix)]
    #[test]
    fn p6_g4_the_start_sweep_ages_entries_by_the_injected_clock() {
        // P6-1 G4 — 시작 청소(Python `_sweep_workspaces`)는 주입 시계로 7일을 잰다. 바로 다음의
        // `sweep_sessions` 와 같은 시계다. 7일이 지난 워크스페이스 · 잡 폴더 · 묶음 스풀은 지우고, 덜 된
        // 것은 둔다. Python 의 `shutil.rmtree` 는 폴더가 아닌 것(파일 · 링크)에서 실패하고 넘어간다 —
        // 오래된 파일과 링크는 남는다. 진짜 시계로 재면 두 시각이 모두 오래돼 둘 다 지워진다
        let t0 = 1_000_000_000.0;
        let day = 86_400.0;
        let data = tmp("g4-sweep");
        let (clock, _hand) = hand_clock(t0 + 7.0 * day + 3600.0);
        let (w, _logs) = worker_with_clock("http://127.0.0.1:9", &data, clock);
        let mut old = Vec::new();
        let mut kept = Vec::new();
        for base in ["workspaces", "jobs", "artifacts"] {
            let stale = data.join(base).join("1");
            let fresh = data.join(base).join("2");
            for (dir, at) in [(&stale, t0), (&fresh, t0 + 6.0 * day)] {
                std::fs::create_dir_all(dir.join("sub")).unwrap();
                std::fs::write(dir.join("sub/f"), b"x").unwrap();
                set_mtime(dir, at);
            }
            let file = data.join(base).join("stray");
            std::fs::write(&file, b"x").unwrap();
            set_mtime(&file, t0);
            let link = data.join(base).join("link");
            std::os::unix::fs::symlink(&stale, &link).unwrap();
            old.push(stale);
            kept.extend([fresh, file, link]);
        }
        w.sweep_workspaces();
        for p in &old {
            assert!(!p.exists(), "{} is older than 7 days by the worker clock and stayed", p.display());
        }
        for p in &kept {
            assert!(p.symlink_metadata().is_ok(), "{} was swept", p.display());
        }
        let _ = std::fs::remove_dir_all(&data);
    }

    // ── M5x PR2: 레인들의 첫 claim 흩기(docs/m5x-workplan.md §4.4 · XR22 · XR24 · XR25 · XR33) ──

    /// claim 에 늘 빈 204 를 주는 서버
    fn empty_claims() -> crate::http::testserver::Server {
        start(|req, _| {
            Some(if path_of(req) == "/worker/claim" { b"HTTP/1.1 204 X\r\n\r\n".to_vec() } else { answer(200, "{}") })
        })
    }

    fn claims_of(srv: &crate::http::testserver::Server) -> usize {
        srv.requests().iter().filter(|r| r.request_line().starts_with("POST /worker/claim")).count()
    }

    /// 다음 `rand01()` 이 `at_least` 이상이 되는 시드를 골라 다시 넣는다(F37)
    fn seed_rand_at_least(w: &Worker, at_least: f64) {
        for n in 1u64.. {
            let seed = n.wrapping_mul(0x9e37_79b9_7f4a_7c15) | 1;
            *lock(&w.rand) = seed;
            if w.rand01() >= at_least {
                *lock(&w.rand) = seed;
                return;
            }
        }
    }

    #[test]
    fn xr22_lane_one_has_no_first_claim_delay() {
        // XR22 — 레인 1 의 첫 claim 앞 대기는 난수와 상관없이 정확히 0 이다
        for r in [0.0, 0.5, 0.999] {
            assert_eq!(first_claim_delay(1, r), 0.0, "r = {r}");
        }
    }

    #[test]
    fn xr22_lane_one_claims_without_the_first_claim_wait() {
        // XR22 — 레인 1 의 고리는 첫 claim 앞에서 기다리지 않는다. 난수는 0.5 이상으로 둔다 — 레인
        // 1 도 흩는 구현이면 그만큼 기다리며 `first_claim_wait` 를 남긴다. `reached` 는 워커 하나에
        // 하나라 다른 레인이 섞이지 않게 `lane_loop(1)` 을 직접 부른다
        let srv = empty_claims();
        let data = tmp("xr22");
        let (w, _) = worker_at(&srv.url(), &data, false);
        seed_rand_at_least(&w, 0.5);
        let me = Arc::clone(&w);
        let lane = std::thread::spawn(move || me.lane_loop(1));
        let claimed = wait_until(20.0, || claims_of(&srv) >= 1);
        w.stopping.set();
        lane.join().unwrap();
        assert!(claimed, "lane 1 never claimed");
        assert!(!lock(&w.reached).contains(&"first_claim_wait"), "{:?}", lock(&w.reached));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn xr33_lanes_two_and_up_wait_r_times_the_claim_interval() {
        // XR33 — 레인 k ≥ 2 의 대기는 `r × CLAIM_MIN_INTERVAL`(r = 0 → 0.0, 0.5 → 0.5, 0.999 →
        // 0.999). 폭은 1.0 초이고 새 상수나 설정 키는 없다(결정 435)
        assert_eq!(CLAIM_MIN_INTERVAL, 1.0);
        for lane in [2, 3, 48] {
            for r in [0.0, 0.5, 0.999] {
                let got = first_claim_delay(lane, r);
                assert_eq!(got, r * CLAIM_MIN_INTERVAL, "lane {lane}, r = {r}");
                assert!((0.0..1.0).contains(&got), "lane {lane}: {got}");
            }
        }
    }

    #[test]
    fn xr24_a_stop_during_the_first_claim_wait_ends_the_lane_without_a_claim() {
        // XR24 — 레인 2 가 0.95 초 이상의 첫 claim 대기에 든 뒤 0.05 초에 정지가 켜진다. 레인은 claim
        // 없이 끝나고 정지 뒤 0.5 초 안에 돌아온다 — 대기가 정지로 끊긴다. 끊기지 않는 대기면 정지 뒤
        // 0.9 초 넘어 돌아온다(F39: claim 0 회만으로는 그런 대기도 통과한다)
        let srv = empty_claims();
        let data = tmp("xr24");
        let (w, _) = worker_at(&srv.url(), &data, false);
        seed_rand_at_least(&w, 0.95);
        let me = Arc::clone(&w);
        let lane = std::thread::spawn(move || me.lane_loop(2));
        let waiting = wait_until(5.0, || lock(&w.reached).contains(&"first_claim_wait"));
        std::thread::sleep(Duration::from_millis(50));
        let stopped_at = std::time::Instant::now();
        w.stopping.set();
        lane.join().unwrap();
        let back = stopped_at.elapsed().as_secs_f64();
        assert!(waiting, "lane 2 never waited before its first claim");
        assert_eq!(claims_of(&srv), 0, "{:?}", lines(&srv));
        assert!(back < 0.5, "the lane came back {back:.3}s after the stop");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn xr25_paused_during_the_first_claim_wait_holds_the_claim_until_resumed() {
        // XR25 — 첫 claim 을 기다리는 동안 `paused` 가 켜지면 켜져 있는 동안 claim 0 회, 풀리면 그때
        // claim 한다(흩기는 `paused` 검사보다 앞이다 — 결정 436). 레인이 대기 뒤 `paused` 를 봤는지는
        // `st` 잠금 구간이 끝날 때 `paused` 가 켜져 있던 횟수로 센다(여기서 켠 한 번 + 레인의 회차마다 둘)
        let srv = empty_claims();
        let data = tmp("xr25-paused");
        let (w, _) = worker_at(&srv.url(), &data, false);
        seed_rand_at_least(&w, 0.5);
        let me = Arc::clone(&w);
        let lane = std::thread::spawn(move || me.lane_loop(2));
        let waiting = wait_until(5.0, || lock(&w.reached).contains(&"first_claim_wait"));
        let seen = Arc::new(AtomicI64::new(0));
        let s2 = seen.clone();
        *w.st_probe.lock().unwrap() = Some(Box::new(move |st: &St| {
            if st.paused {
                s2.fetch_add(1, Ordering::SeqCst);
            }
        }));
        w.st().paused = true;
        let looked = wait_until(20.0, || seen.load(Ordering::SeqCst) >= 5);
        let while_paused = claims_of(&srv);
        w.st().paused = false;
        let claimed = wait_until(20.0, || claims_of(&srv) >= 1);
        w.stopping.set();
        lane.join().unwrap();
        *w.st_probe.lock().unwrap() = None;
        assert!(waiting, "lane 2 never waited before its first claim");
        assert!(looked, "the lane never looked at paused after its first claim wait");
        assert_eq!(while_paused, 0, "the lane claimed while paused");
        assert!(claimed, "the lane never claimed after the pause ended");
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn xr25_a_drain_during_the_first_claim_wait_holds_the_claim_until_cancelled() {
        // XR25 — 첫 claim 을 기다리는 동안 드레인이 켜지면 레인은 claim 없이 「잡 없이 기다림」에 든다
        // (`drain.lane_waits`). 드레인이 풀리면(서버가 지금 버전으로 돌아옴) 그때 claim 한다. claim 수는
        // 레인이 첫 claim 대기를 끝내고 드레인 갈래에 든 뒤(`drain_wait` 도달점, 시험 빌드에서만 남는다)
        // 센다 — 고정 시간을 자고 세면 부하로 대기가 덜 끝났을 때 거짓 초록이다(P3 1라운드 B1). 난수는
        // 0.9 이상으로 둔다: 대기가 길어야 드레인이 확실히 대기 안에서 켜진다.
        // 드레인이 켜진 바로 그때 레인 2 는 아직 첫 claim 대기 안이다 — 「잡 없이 기다림」이 아니라
        // 살아 있는 레인 2 만으로는 드레인을 마치지 않는다(P5 1라운드 E1: 대기 전에 레인을 idle 로
        // 넣는 고침이면 드레인이 일찍 끝난다). 거짓이면 아무것도 바꾸지 않는 판정이라 뒤를 흐리지 않는다
        let srv = empty_claims();
        let data = tmp("xr25-drain");
        let (w, _) = following_worker(&srv.url(), &data, 1, Clock::default());
        seed_rand_at_least(&w, 0.9);
        let me = Arc::clone(&w);
        let lane = std::thread::spawn(move || me.lane_loop(2));
        let waiting = wait_until(5.0, || lock(&w.reached).contains(&"first_claim_wait"));
        w.drain.from_lane(9, "9.9.9", &|_| {});
        let drained_in_first_wait = w.drain.drained(&BTreeSet::from([2]), false);
        let held = wait_until(20.0, || lock(&w.reached).contains(&"drain_wait"));
        let while_draining = claims_of(&srv);
        w.drain.heard(Some(&Value::Str(crate::VERSION.into())), crate::VERSION, epoch_now(), &|_| {});
        let claimed = wait_until(20.0, || claims_of(&srv) >= 1);
        w.stopping.set();
        lane.join().unwrap();
        assert!(waiting, "lane 2 never waited before its first claim");
        assert!(!drained_in_first_wait, "the drain ended while lane 2 was still in its first claim wait");
        assert!(held, "the lane never held its claim for the drain: {:?}", lock(&w.reached));
        assert!(!w.drain.draining(), "the drain did not end");
        assert_eq!(while_draining, 0, "the lane claimed while draining");
        assert!(claimed, "the lane never claimed after the drain ended");
        let _ = std::fs::remove_dir_all(&data);
    }

    // ── M13 PR5 라운드 2: 도우미 `handover` 와 `retired` 의 Rust 쪽(RP147 · MED 1 · LOW 3 · LOW 8) ──

    const OFFER: &str = r#"{"handover": {"id": "h1", "role": "target", "state": "offered"}}"#;

    fn wait_for(what: &str, secs: u64, mut ok: impl FnMut() -> bool) {
        let end = std::time::Instant::now() + Duration::from_secs(secs);
        while std::time::Instant::now() < end {
            if ok() {
                return;
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        panic!("timed out waiting for {what}");
    }

    fn handover_rig(tag: &str, script: String, serve: impl Fn(&str) -> Option<Vec<u8>> + Send + 'static) -> (Disc, crate::http::testserver::Server) {
        let a = proving_server(serve);
        let d = disc_rig_with(tag, "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr())], &[], Some(script));
        assert!(d.w.register_running().is_ok());
        (d, a)
    }

    #[cfg(unix)]
    #[test]
    fn r2_med1_a_non_2xx_heartbeat_answer_is_forwarded_to_the_helper_as_a_touch() {
        let _gate = helper::hold_gate();
        // MED 1 — A 가 503 으로 답해도 닿는다는 뜻이다(M9 §4.5 10). 도우미가 돌 때 그 사실을 `touch` 줄로 넘긴다
        let refuse = Arc::new(AtomicBool::new(false));
        let r2 = refuse.clone();
        let dir = tmp("r2-med1-sh");
        let lines = dir.join("lines.txt");
        let script = format!(
            "read start; case \"$start\" in *handover*) echo started > {d}/started; while read line; do echo \"$line\" >> {l}; done;; *) printf '{{\"v\":1,\"type\":\"done\",\"ok\":true,\"line\":\"x\"}}\\n';; esac",
            d = dir.display(),
            l = lines.display()
        );
        let (d, _a) = handover_rig("r2-med1", script, move |path| {
            if path == "/worker/heartbeat" {
                return Some(if r2.load(Ordering::SeqCst) { answer(503, r#"{"error": "handing_over"}"#) } else { answer(200, OFFER) });
            }
            registering(path)
        });
        d.beat(1);
        wait_for("the handover helper", 10, || dir.join("started").exists());
        refuse.store(true, Ordering::SeqCst);
        d.beat(1);
        wait_for("a touch line", 10, || std::fs::read_to_string(&lines).unwrap_or_default().replace(' ', "").contains("\"type\":\"touch\""));
        d.w.stopping.set();
        let _ = std::fs::remove_dir_all(&d.data);
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// 도우미 대역: 시작 줄을 읽고 `body` 를 돌린다. 몇 번째 실행인지는 `count` 파일에 적힌다
    fn counted_double(dir: &Path, body: &str) -> String {
        format!("read start; n=$(cat {c} 2>/dev/null || echo 0); echo $((n+1)) > {c}; {body}", c = dir.join("count").display())
    }

    #[cfg(unix)]
    #[test]
    fn r2_rp147_a_helper_that_dies_without_an_end_leaves_no_key_and_is_started_again_until_it_ends() {
        let _gate = helper::hold_gate();
        // RP147 — 첫 도우미가 진행만 말하고 죽는다: 다시 뜨기 전에 heartbeat 의 `handover` 키가 없고(진행이 비었다)
        // 두 번째 도우미가 끝을 말하면 같은 제안을 더 띄우지 않는다
        let dir = tmp("r2-rp147-sh");
        let body = r#"if [ "$n" = 0 ]; then printf '{"v":1,"type":"progress","handover":{"id":"h1","phase":"check","done_bytes":0,"total_bytes":0}}\n'; sleep 0.2; exit 1; fi; printf '{"v":1,"type":"end","how":"stay"}\n'"#;
        let (d, _a) = handover_rig("r2-rp147", counted_double(&dir, body), |p| registering(p));
        d.w.handover_inline.store(true, Ordering::SeqCst);
        *d.w.handover_backoff_test.lock().unwrap() = Some(0.6);
        let w = d.w.clone();
        let gap = std::thread::spawn(move || {
            wait_for("the first helper's progress", 10, || w.handover_progress().is_some());
            wait_for("the first helper to be gone", 10, || w.handover_progress().is_none());
            w.handover_progress()
        });
        d.w.handover_heard(Some(&json::parse(OFFER).unwrap().get("handover").unwrap().clone()));
        assert!(gap.join().unwrap().is_none(), "the progress stayed after the helper died");
        assert_eq!(std::fs::read_to_string(dir.join("count")).unwrap().trim(), "2");
        assert!(d.said("starting it again") >= 1, "{:?}", d.logs.lock().unwrap());
        assert!(lock(&d.w.handover).ended.contains("h1"));
        let _ = std::fs::remove_dir_all(&d.data);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(unix)]
    #[test]
    fn r2_low3_a_helper_that_dies_after_finish_jobs_with_no_run_file_gives_the_claims_back_and_says_so() {
        let _gate = helper::hold_gate();
        // LOW 3 — `finish_jobs` 뒤 끝 없이 죽고 러너의 파일도 제안도 없다. 다시 띄울 까닭이 없다 —
        // 새 claim 멈춤이 남지 않아야 하고 로그 한 줄이 있어야 한다
        let dir = tmp("r2-low3-sh");
        let body = r#"printf '{"v":1,"type":"finish_jobs"}\n'; sleep 0.5; exit 1"#;
        let (d, _a) = handover_rig("r2-low3", counted_double(&dir, body), |p| registering(p));
        d.w.handover_inline.store(true, Ordering::SeqCst);
        let w = d.w.clone();
        let cancel = std::thread::spawn(move || {
            wait_for("the halt", 10, || w.claims_halted.load(Ordering::SeqCst));
            lock(&w.handover).section = None; // A 가 교체를 거둔다
        });
        d.w.handover_heard(Some(&json::parse(OFFER).unwrap().get("handover").unwrap().clone()));
        cancel.join().unwrap();
        assert!(!d.w.claims_halted.load(Ordering::SeqCst), "the worker never claims again");
        assert!(d.said("gave up") >= 1, "{:?}", d.logs.lock().unwrap());
        let _ = std::fs::remove_dir_all(&d.data);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(unix)]
    #[test]
    fn r2_low8_a_retired_helper_that_did_not_finish_is_logged_and_asked_again_after_a_minute() {
        let _gate = helper::hold_gate();
        // LOW 8 — `ok: false` 는 로그 한 줄이고 한 번만 막는 것이 아니라 1분 뒤 다시 묻는다
        let wall = Arc::new(Mutex::new(1_764_800_000.0f64));
        let w1 = wall.clone();
        let clock = Clock { wall: Box::new(move || *w1.lock().unwrap()), mono: Box::new(runner::monotonic) };
        let a = proving_server(|p| registering(p));
        let dir = tmp("r2-low8-sh");
        let script = format!(
            "read start; case \"$start\" in *retired*) n=$(cat {c} 2>/dev/null || echo 0); echo $((n+1)) > {c}; if [ \"$n\" = 0 ]; then ok=false; else ok=true; fi; printf '{{\"v\":1,\"type\":\"done\",\"ok\":%s,\"line\":\"retired: x\"}}\\n' $ok;; *) printf '{{\"v\":1,\"type\":\"done\",\"ok\":true,\"line\":\"x\"}}\\n';; esac",
            c = dir.join("count").display()
        );
        let d = disc_rig_clocked("r2-low8", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr())], &[], Some(script), false, clock);
        d.w.handover_inline.store(true, Ordering::SeqCst);
        assert!(d.w.register_running().is_ok());
        std::fs::write(d.data.join("retired-server.json"), "{}").unwrap();
        let asked = || std::fs::read_to_string(dir.join("count")).map_or(0, |t| t.trim().parse::<u32>().unwrap_or(0));
        d.beat(1);
        assert_eq!(asked(), 1);
        assert!(d.said("helper retired: retired: x") >= 1, "{:?}", d.logs.lock().unwrap());
        d.beat(2);
        assert_eq!(asked(), 1, "asked again at once");
        *wall.lock().unwrap() += 61.0;
        d.beat(1);
        assert_eq!(asked(), 2, "never asked again");
        let _ = std::fs::remove_dir_all(&d.data);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(unix)]
    #[test]
    fn r3_low3_a_retired_cleanup_that_keeps_failing_is_asked_less_and_less_often() {
        // 리뷰 2 LOW 3 — 옛 서버의 표식이 영영 없으면 매분 도우미를 띄우지 않는다: 60 → 120 → 240초 …
        let _gate = helper::hold_gate();
        let wall = Arc::new(Mutex::new(1_764_800_000.0f64));
        let w1 = wall.clone();
        let clock = Clock { wall: Box::new(move || *w1.lock().unwrap()), mono: Box::new(runner::monotonic) };
        let a = proving_server(|p| registering(p));
        let dir = tmp("r3-low3-sh");
        let script = format!(
            "read start; case \"$start\" in *retired*) n=$(cat {c} 2>/dev/null || echo 0); echo $((n+1)) > {c}; printf '{{\"v\":1,\"type\":\"done\",\"ok\":false,\"line\":\"retired: x\"}}\\n';; *) printf '{{\"v\":1,\"type\":\"done\",\"ok\":true,\"line\":\"x\"}}\\n';; esac",
            c = dir.join("count").display()
        );
        let d = disc_rig_clocked("r3-low3", "http://192.0.2.10:8787", "http://192.0.2.10:8787", &[("192.0.2.10:8787", a.addr())], &[], Some(script), false, clock);
        d.w.handover_inline.store(true, Ordering::SeqCst);
        assert!(d.w.register_running().is_ok());
        std::fs::write(d.data.join("retired-server.json"), "{}").unwrap();
        let asked = || std::fs::read_to_string(dir.join("count")).map_or(0, |t| t.trim().parse::<u32>().unwrap_or(0));
        d.beat(1);
        assert_eq!(asked(), 1);
        *wall.lock().unwrap() += 61.0; // 첫 실패 뒤 60초
        d.beat(1);
        assert_eq!(asked(), 2);
        *wall.lock().unwrap() += 61.0; // 두 번째 실패 뒤 120초가 지나지 않았다
        d.beat(1);
        assert_eq!(asked(), 2, "asked again after only a minute");
        *wall.lock().unwrap() += 60.0;
        d.beat(1);
        assert_eq!(asked(), 3, "never asked again after two minutes");
        assert_eq!(helper::retired_wait(1), 60);
        assert_eq!(helper::retired_wait(2), 120);
        assert_eq!(helper::retired_wait(3), 240);
        assert_eq!(helper::retired_wait(40), 3600);
        let _ = std::fs::remove_dir_all(&d.data);
        let _ = std::fs::remove_dir_all(&dir);
    }

    // ── 앞단이 세션 잠금을 쥔 모드(Windows, M17 R2) ────────────────────────────────

    /// 앞단이 잠금을 쥔 넘기기 문서로 만든 워커 — exec 가 아니라 종료 코드로 앞단에 넘긴다
    fn front_worker(tag: &str, front: bool) -> (Arc<Worker>, Logs, std::path::PathBuf) {
        let data = tmp(tag);
        let url = "http://192.0.2.10:8787";
        let mut h = loop_handoff(url, &data, false);
        h.session_lock_by_front = front;
        let logs: Logs = Arc::new(Mutex::new(Vec::new()));
        let l2 = logs.clone();
        let w = Worker::new(h, WorkerClient::new(url, "tok").unwrap(), "build-02".into(), Arc::new(move |m: &str| l2.lock().unwrap().push(m.to_string())), Clock::default());
        (w, logs, data)
    }

    /// `f` 를 가짜 execve 와 함께 부르고 execve 가 불린 횟수를 돌려준다
    fn counting<T>(f: impl FnOnce(&mut StartEnv) -> T) -> (T, usize) {
        let calls = std::cell::Cell::new(0usize);
        let mut log = |_: &str| {};
        let mut execve = |_: &CString, _: &[CString], _: &[CString]| {
            calls.set(calls.get() + 1);
            io::Error::other("fake exec returned")
        };
        let mut wait = |_: Duration| false;
        let mut env = StartEnv { restarted_at: None, now: 1_000_000.0, environ: Vec::new(), execve: &mut execve, log: &mut log, wait: &mut wait };
        let out = f(&mut env);
        drop(env);
        (out, calls.get())
    }

    #[test]
    fn wm80_a_drain_for_a_new_server_version_ends_with_the_restart_code_when_the_front_holds_the_lock() {
        // WM80 — 드레인이 끝나면 exec 하지 않고 종료 코드 `restart`(70)로 앞단에 넘긴다. 앞단이 새 판을 띄운다
        let (w, logs, data) = front_worker("wm80-drain", true);
        let (code, execs) = counting(|env| w.restart_after_drain("9.9.9", env));
        assert_eq!((code, execs), (handoff::EXIT_RESTART, 0), "{:?}", logs.lock().unwrap());
        assert!(logs.lock().unwrap().iter().any(|l| l == "drained — restarting through the installed rcm for v9.9.9"));
        assert!(!logs.lock().unwrap().iter().any(|l| l.starts_with("restart failed")), "{:?}", logs.lock().unwrap());
        // 앞단이 잠금을 쥐지 않은 문서는 그대로 exec 한다(POSIX 와 같다)
        let (w, _, data2) = front_worker("wm80-drain-posix", false);
        let (code, execs) = counting(|env| w.restart_after_drain("9.9.9", env));
        assert_eq!((code, execs), (1, 1));
        let _ = std::fs::remove_dir_all(&data);
        let _ = std::fs::remove_dir_all(&data2);
    }

    #[test]
    fn wm80_a_rolled_back_handover_and_a_moved_server_restart_through_the_front_too() {
        let (w, _, data) = front_worker("wm80-handover", true);
        let (code, execs) = counting(|env| w.restart_after_handover(env));
        assert_eq!((code, execs), (handoff::EXIT_RESTART, 0));
        let (code, execs) = counting(|env| w.restart_after_move(env));
        assert_eq!((code, execs), (handoff::EXIT_RESTART, 0));
        let _ = std::fs::remove_dir_all(&data);
    }

    #[test]
    fn wm80_a_409_for_a_new_version_at_the_start_ends_with_the_restart_code_when_the_front_holds_the_lock() {
        let srv = start(|_, _| Some(answer(409, r#"{"error": "server runs 9.9.9", "server_version": "9.9.9"}"#)));
        let mut h = handoff(&srv.url(), true);
        h.session_lock_by_front = true;
        let got = run_start_in(&h, vec![("HOME".into(), "/h".into())], 1);
        assert!(got.execs.is_empty(), "{:?}", got.execs);
        assert_eq!(got.exit.unwrap_err().code, handoff::EXIT_RESTART);
        assert!(!got.logs.iter().any(|l| l.starts_with("restart failed")), "{:?}", got.logs);
        // 옮겨 간 서버도 같다
        let dir = tmp("wm80-moved");
        let srv = moved_server("http://127.0.0.1:9");
        let mut h = handoff_in(&srv.url(), &dir);
        h.session_lock_by_front = true;
        let got = run_start_in(&h, vec![("HOME".into(), "/h".into())], 3);
        assert!(got.execs.is_empty(), "{:?}", got.execs);
        assert_eq!(got.exit.unwrap_err().code, handoff::EXIT_RESTART);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn wm123_leaving_ends_with_the_leaving_code_so_the_front_releases_the_lock_after_the_job_is_empty() {
        // WM123 — 잡이 0 이 된 `leaving` 은 exec 하지 않고 종료 코드 `leaving`(71)로 끝난다
        let (w, logs, data) = front_worker("wm123-leaving", true);
        let (code, execs) = counting(|env| w.exec_notifier(env));
        assert_eq!((code, execs), (handoff::EXIT_LEAVING, 0), "{:?}", logs.lock().unwrap());
        assert!(logs.lock().unwrap().iter().any(|l| l.starts_with("stopped — ")), "{:?}", logs.lock().unwrap());
        let (w, _, data2) = front_worker("wm123-leaving-posix", false);
        assert_eq!(counting(|env| w.exec_notifier(env)), (1, 1));
        let _ = std::fs::remove_dir_all(&data);
        let _ = std::fs::remove_dir_all(&data2);
    }

    #[test]
    fn wm123_a_left_marker_ends_with_the_left_code_and_the_worker_does_not_clean_up_under_the_front() {
        // WM123 — 치우기는 앞단이 잠금과 자기 폴더를 놓은 뒤 설치본이 한다. rcmw 는 `left` 표식만 남기고
        // 도우미를 부르지 않고 종료 코드 `left`(72)로 끝난다
        let (w, logs, data) = front_worker("wm123-left", true);
        assert_eq!(w.cleanup_now("left"), handoff::EXIT_LEFT, "{:?}", logs.lock().unwrap());
        assert!(data.join(crate::marker::MARKER_NAME).exists(), "no left marker");
        let said = logs.lock().unwrap().clone();
        assert!(!said.iter().any(|l| l.starts_with("helper cleanup")), "{said:?}");
        assert!(said.iter().any(|l| l.contains("the installed rcm removes")), "{said:?}");
        let _ = std::fs::remove_dir_all(&data);
    }
}
