//! 신원 관문(M13 PR1, `docs/m13-workplan.md` §4.3 · 결정 686) — Python `client.PairGate` 의 Rust 짝.
//!
//! 짝지은 워커는 토큰을 싣기 전에 서버가 같은 신원인지 `POST /pair/hello` 로 묻는다. 답의 MAC 이 맞아야
//! 「확인됨」(J1)이고 그 전에는 토큰 요청을 한 건도 내보내지 않는다. 토큰을 싣는 길은 이 관문의
//! `request` 하나다(위험 R1). 값은 Python 상수와 같다(공유 벡터 RP7).
//!
//! - 「확인됨」은 마지막 J1 에서 600초 안이고, 이름 URL 이면 그때와 주소 집합이 같을 때다(30초마다 다시
//!   푼다). 연결에 실패하면 놓는다(J11). 검증되지 않은 거절(J6′ · J12′)에 놓는 것은 부르는 쪽의
//!   `invalidate()` 다(Python 과 같다).
//! - 확인되지 않았으면 hello 를 하고, 앞선 hello 가 실패했으면 5 → 60초 물러섬이 지날 때까지 hello 없이
//!   거절한다. hello 는 한 번에 하나다(잠금).
//! - hello 는 이름 풀기 · 연결 · 보내기 · 머리 · 본문 전체에 10초, 답 본문은 4096바이트까지만 읽는다.
//! - 토큰 요청마다 새 nonce 를 `X-RCM-Pair-Nonce` 로 싣고 오류 답(401 · 403 · 409)에는 그 거절의
//!   `pair_reject_mac` 을 보낸 본문의 sha256 으로 검증한 결과를 단다.
//! - 소켓은 `Link` 가 가진 `ConnectFn` 으로 연다. 제품은 늘 `http::connect` 다.
//! - 비밀(K · 토큰)은 `Debug` · 오류 글 · 로그에 나오지 않는다.

use crate::client::{ClientError, session_id};
use crate::pair_state::{PairStateWriter, Update};
use crate::pairing::SentenceArgs;
use crate::collect::Sha256;
use crate::http::{self, Base, Body, ConnectFn, Request, Response};
use crate::outbox::json::{self, Value};
use crate::pairing::{self, HelloVerdict, Secret};
use std::collections::{BTreeSet, HashMap};
use std::io::{self, Read};
use std::net::{IpAddr, ToSocketAddrs};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, Condvar, Mutex, MutexGuard};
use std::thread::JoinHandle;
use std::time::{Duration, Instant};

/// hello 하나의 이름 풀기 · 연결 · 보내기 · 머리 · 본문 전체 시한
pub const HELLO_DEADLINE_SECONDS: f64 = 10.0;
/// hello 답 본문 상한 — 4097번째 바이트에서 멈춘다
pub const RESPONSE_MAX_BYTES: usize = 4096;
/// 확인된 뒤에도 마지막 J1 에서 이만큼 지나면 다음 토큰 요청 앞에 hello
pub const REHELLO_SECONDS: f64 = 600.0;
/// 이름 URL 의 주소를 다시 푸는 간격과 한 번 푸는 시한
pub const RESOLVE_RECHECK_SECONDS: f64 = 30.0;
pub const RESOLVE_DEADLINE_SECONDS: f64 = 5.0;
/// hello 물러섬 5 → 10 → 20 → 40 → 60초, J1 이 5초로 되돌린다
pub const HELLO_BACKOFF_START: f64 = 5.0;
pub const HELLO_BACKOFF_MAX: f64 = 60.0;
/// 등록 재시도 물러섬 5 → 60초(PR2 의 판정 표가 쓴다)
pub const RETRY_START_SECONDS: f64 = 5.0;
pub const RETRY_MAX_SECONDS: f64 = 60.0;
/// 검증된 `bad_mac` 을 이만큼 받으면 끝낸다 · 앞의 둘 뒤의 고정 간격
pub const BAD_MAC_LIMIT: u32 = 3;
pub const BAD_MAC_RETRY_SECONDS: f64 = 5.0;
/// 같은 경고를 되풀이하는 간격
pub const WARN_REPEAT_SECONDS: f64 = 600.0;
/// 다시 찾기 때 hello 할 후보의 상한
pub const DISCOVERY_MAX: usize = 8;
/// 증명하지 못한 옮김 알림의 같은 주소를 다시 hello 하기까지(초) — 경고는 `WARN_REPEAT_SECONDS` 마다 하나다
pub const UNPROVED_MOVE_RECHECK_SECONDS: f64 = 5.0; // mutcheck: rs-handed-over-tried-once
/// 답이 아예 없던 옮김 알림의 주소를 다시 hello 하기까지(초) — hello 하나가 시한(10초)까지 heartbeat 를
/// 붙들 수 있으니 이 간격이 그 시간을 한 번으로 줄인다
pub const UNANSWERED_MOVE_RECHECK_SECONDS: f64 = 60.0;

/// 단조 시계(초). 시험이 손으로 민다
pub type Clock = Arc<dyn Fn() -> f64 + Send + Sync>;
/// 이름의 주소 집합을 푸는 함수. 시험이 주입한다
pub type Resolver = Arc<dyn Fn(&str) -> io::Result<Vec<String>> + Send + Sync>;
/// 다시 풀기 스레드가 한 바퀴 쉬는 자리 — 참을 돌려주면 스레드가 끝난다. 시험이 한 바퀴씩 돌린다
pub type RecheckWait = Arc<dyn Fn(f64) -> bool + Send + Sync>;
type Listener = Box<dyn Fn(&Hello) + Send + Sync>;

fn lock<T>(m: &Mutex<T>) -> MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|e| e.into_inner())
}

/// 소켓을 여는 함수를 든 관문의 길. 제품은 늘 `Link::product()` 다
#[derive(Clone)]
pub struct Link {
    pub connect: Arc<ConnectFn>,
}

impl Link {
    pub fn new(connect: Arc<ConnectFn>) -> Link {
        Link { connect }
    }

    pub fn product() -> Link {
        Link::new(Arc::new(http::connect))
    }
}

/// hello 하나의 판정. `verdict` 의 이름은 화면 · JSON · 로그에 그대로 내보내지 않는다
#[derive(Debug, Clone, PartialEq)]
pub struct Hello {
    pub verdict: HelloVerdict,
    /// 0 은 답이 없었다는 뜻이다
    pub status: u16,
    pub dialed: String,
    pub challenge: Option<String>,
}

/// 토큰 요청을 내보내지 못한 까닭 — 모두 토큰이 나가지 않았다는 뜻이다
#[derive(Debug)]
pub enum GateError {
    /// 끝내는 중(J6 · J7 · J9) — 이 프로세스는 더 토큰을 보내지 않는다
    Closed(String),
    /// 관문이 확인한 서버가 아닌 곳으로 가는 요청
    Elsewhere { dialed: String, url: String },
    /// 서버를 확인하지 못했다(J2 ~ J5)
    Unverified(Hello),
    /// 토큰 요청이 서버에 닿지 못했다(J11 — 확인을 놓았다)
    Unreachable(String),
    /// 요청이 시작하는 사이 관문이 다른 서버로 옮겨 갔다 — 토큰은 나가지 않았고 닿지 못한 것도 아니다
    Moved,
}

impl std::fmt::Display for GateError {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        match self {
            GateError::Closed(why) => write!(f, "stopping: {why} — not sending the token"),
            GateError::Elsewhere { dialed, url } => write!(
                f,
                "the pairing check is for {}, not {} — not sending the token",
                pairing::redact_userinfo(dialed),
                pairing::redact_userinfo(url)
            ),
            GateError::Unverified(h) => f.write_str(&pairing::hello_sentence(h.verdict, h.status, &h.dialed)),
            GateError::Unreachable(msg) => f.write_str(msg),
            GateError::Moved => f.write_str("the coordinator moved while this request was starting — not sending the token"),
        }
    }
}

impl std::error::Error for GateError {}

/// 관문을 만들 때의 바깥 의존
pub struct GateOptions {
    pub clock: Clock,
    /// 이름 URL 의 주소 집합을 푸는 함수. None 이면 5초 시한이 있는 진짜 풀이
    pub resolve: Option<Resolver>,
    /// None 이면 30초를 진짜로 기다린다
    pub recheck_wait: Option<RecheckWait>,
}

impl GateOptions {
    pub fn real() -> GateOptions {
        let began = Instant::now();
        GateOptions { clock: Arc::new(move || began.elapsed().as_secs_f64()), resolve: None, recheck_wait: None }
    }
}

/// 토큰을 싣는 요청 하나. 토큰 · nonce 머리는 관문이 단다
pub struct TokenRequest<'a> {
    pub method: &'a str,
    /// 질의를 포함한 경로
    pub path: &'a str,
    pub token: &'a str,
    /// 토큰 · nonce 를 뺀 머리
    pub headers: Vec<(String, String)>,
    pub body: Body<'a>,
    pub timeout: Duration,
}

/// 토큰 요청의 답
pub struct Answer {
    pub status: u16,
    pub headers: Vec<(String, String)>,
    pub body: Vec<u8>,
    pub body_len: u64,
    /// 이 요청에 실은 nonce
    pub nonce: String,
    /// 401 · 403 · 409 일 때만: 그 거절의 `pair_reject_mac` 이 이 요청의 nonce 와 보낸 본문으로 맞나
    pub reject_verified: Option<bool>,
}

// ── hello ───────────────────────────────────────────────────────────────────

fn base_url(server: &str) -> String {
    let url = if server.contains("://") { server.to_string() } else { format!("http://{server}") };
    url.trim_end_matches('/').to_string()
}

/// `Base::parse` 의 오류에서 이유만 남긴 글 — 그 오류 글은 주소를 되풀이하므로 쓰지 않는다
fn server_error(parse_error: &str) -> String {
    let why = if parse_error.ends_with("plain http:// only") {
        "must start with http:// (rcmw speaks plain http only)"
    } else if parse_error.ends_with("bad port") {
        "has a bad port"
    } else {
        "is not an address rcmw can use"
    };
    format!("the server address {why}")
}

/// 64자 소문자 hex — 세션 id 를 두 번 이어 만든다(`client::session_id`)
fn new_nonce() -> String {
    format!("{}{}", session_id(), session_id())
}

/// `POST /pair/hello` 하나(익명 — 토큰 · nonce 헤더를 싣지 않는다). 리디렉트를 따르지 않는다. 답은
/// 4096바이트까지만 읽고 이름 풀기부터 본문까지 모두 `deadline` 안이다
pub fn pair_hello(link: &Link, server: &str, pair_id: &str, k: &Secret, deadline: Duration) -> Hello {
    pair_hello_stats(link, server, pair_id, k, deadline).0
}

/// `pair_hello` 와 같되 본문으로 읽은 바이트 수도 준다(시험이 상한을 본다)
pub fn pair_hello_stats(link: &Link, server: &str, pair_id: &str, k: &Secret, deadline: Duration) -> (Hello, u64) {
    let url = base_url(server);
    let Some(dialed) = pairing::canonical_dialed(&url) else {
        // 정규형이 없다(사용자 정보 · 틀린 포트 · 모르는 스킴) — J5. 주소는 문장 · 상태 파일에 실리므로
        // 사용자 정보를 지운다
        return (Hello { verdict: HelloVerdict::Other, status: 0, dialed: pairing::redact_userinfo(&url), challenge: None }, 0);
    };
    let unavailable = |status: u16, read: u64| (Hello { verdict: HelloVerdict::Unavailable, status, dialed: dialed.clone(), challenge: None }, read);
    let nonce = new_nonce(); // mutcheck: rs-hello-nonce-reused
    let body = format!("{{\"v\": 1, \"pair_id\": \"{pair_id}\", \"nonce\": \"{nonce}\", \"dialed\": \"{dialed}\"}}");
    let Ok(base) = Base::parse(&url) else {
        return unavailable(0, 0);
    };
    let req = Request {
        method: "POST",
        path: "/pair/hello",
        headers: vec![
            ("Accept-Encoding".into(), "identity".into()),
            ("User-Agent".into(), format!("rcm/{}", crate::VERSION)),
            ("Accept".into(), "application/json".into()),
            ("Content-Type".into(), "application/json".into()),
        ],
        body: Body::Bytes(body.as_bytes()),
        timeout: deadline,
    };
    let Ok(answer) = http::send_within_via(&*link.connect, &base, req, deadline, RESPONSE_MAX_BYTES) else {
        return unavailable(0, 0);
    };
    if answer.no_answer {
        return unavailable(if answer.status == 200 { 0 } else { answer.status }, answer.body_read);
    }
    let doc = if answer.too_big { None } else { std::str::from_utf8(&answer.body).ok().and_then(json::parse) };
    let verdict = pairing::classify_hello(answer.status, doc.as_ref(), k.as_bytes(), pair_id, &nonce, &dialed);
    let challenge = if verdict == HelloVerdict::Ok { doc.as_ref().and_then(|d| d.get("challenge")).and_then(Value::as_str).map(str::to_string) } else { None };
    (Hello { verdict, status: answer.status, dialed, challenge }, answer.body_read)
}

fn is_ip(host: &str) -> bool {
    host.split('%').next().unwrap_or("").parse::<IpAddr>().is_ok()
}

/// 이름의 주소 집합 — 시한(`RESOLVE_DEADLINE_SECONDS`)까지만 기다린다. 넘기거나 실패하면 오류이고 부른 쪽은
/// 이전 집합을 그대로 둔다
fn resolve_addresses(host: &str) -> io::Result<Vec<String>> {
    let (tx, rx) = std::sync::mpsc::channel();
    let name = host.to_string();
    std::thread::Builder::new().name("rcm-pair-resolve".into()).spawn(move || {
        let _ = tx.send((name.as_str(), 0u16).to_socket_addrs().map(|it| it.map(|a| a.ip().to_string()).collect::<Vec<_>>()));
    })?;
    rx.recv_timeout(Duration::from_secs_f64(RESOLVE_DEADLINE_SECONDS)).map_err(|_| io::Error::new(io::ErrorKind::TimedOut, format!("cannot resolve {host}")))?
}

// ── 관문 ────────────────────────────────────────────────────────────────────

struct State {
    verified_at: Option<f64>,
    addresses: Option<BTreeSet<String>>,
    moved: bool,
    backoff: f64,
    next_hello_at: Option<f64>,
    last: Option<Hello>,
}

pub struct Gate {
    pub pair_id: String,
    k: Secret,
    /// 지금 확인하는 서버와 그 주소 분해. 옮김(`retarget`)이 바꾼다 — 짝지은 워커는 서버를 옮겨도
    /// 프로세스 · 세션 · 관문이 그대로다(M13 PR3, 결정 689)
    target: Mutex<(String, Base)>,
    clock: Clock,
    link: Link,
    resolve: Resolver,
    recheck_wait: Option<RecheckWait>,
    hello_deadline: Duration,
    state: Mutex<State>,
    hello_lock: Mutex<()>,
    closed: Mutex<Option<String>>,
    listeners: Mutex<Vec<Listener>>,
    recheck_thread: Mutex<Option<JoinHandle<()>>>,
    recheck_stopped: AtomicBool,
    wake: (Mutex<bool>, Condvar),
}

impl std::fmt::Debug for Gate {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Gate").field("pair_id", &self.pair_id).field("server", &pairing::redact_userinfo(&self.server())).finish_non_exhaustive()
    }
}

/// 보내는 본문을 읽는 대로 sha256 을 잰다(거절 MAC 은 실제로 보낸 바이트의 해시를 덮는다)
struct Hashing<'a> {
    inner: &'a mut dyn Read,
    sha: Sha256,
}

impl Read for Hashing<'_> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let n = self.inner.read(buf)?;
        self.sha.update(&buf[..n]);
        Ok(n)
    }
}

/// `&mut dyn Write` 를 짧게 다시 빌린다 — 트레이트 객체의 수명을 줄여야 `send_raw` 가 받는다
fn reborrow<'a>(s: &'a mut Option<&mut dyn io::Write>) -> Option<&'a mut dyn io::Write> {
    match s {
        Some(x) => Some(&mut **x),
        None => None,
    }
}

impl Gate {
    /// `pair_secret` 이 틀렸거나 `https://` 이면 Err(비밀은 오류 글에 싣지 않는다)
    pub fn new(server: &str, pair_secret: &str, link: Link, opts: GateOptions) -> Result<Arc<Gate>, String> {
        let Some((pair_id, k)) = pairing::parse_pair_secret(pair_secret) else {
            return Err("pair_secret is malformed".to_string());
        };
        let server = base_url(server);
        // 오류 글은 주소를 싣지 않는다 — 주소 둘레의 공백 · 줄바꿈 · 비밀번호 속 글자에 지우기가 빗나가지
        // 않게, 왜 못 쓰는지만 말한다
        let base = Base::parse(&server).map_err(|e| server_error(&e))?; // mutcheck: rs-gate-new-echoes-the-address
        let resolve: Resolver = opts.resolve.unwrap_or_else(|| Arc::new(resolve_addresses));
        Ok(Arc::new(Gate {
            pair_id,
            k: Secret::new(k),
            target: Mutex::new((server, base)),
            clock: opts.clock,
            link,
            resolve,
            recheck_wait: opts.recheck_wait,
            hello_deadline: Duration::from_secs_f64(HELLO_DEADLINE_SECONDS),
            state: Mutex::new(State { verified_at: None, addresses: None, moved: false, backoff: HELLO_BACKOFF_START, next_hello_at: None, last: None }),
            hello_lock: Mutex::new(()),
            closed: Mutex::new(None),
            listeners: Mutex::new(Vec::new()),
            recheck_thread: Mutex::new(None),
            recheck_stopped: AtomicBool::new(false),
            wake: (Mutex::new(false), Condvar::new()),
        }))
    }

    /// 이 관문이 확인하는 서버의 정규형 — 글·로그에 싣는 주소(사용자 정보 없음)
    pub fn dialed(&self) -> String {
        let server = self.server();
        pairing::canonical_dialed(&server).unwrap_or_else(|| pairing::redact_userinfo(&server))
    }

    pub fn server(&self) -> String {
        lock(&self.target).0.clone()
    }

    fn base(&self) -> Base {
        lock(&self.target).1.clone()
    }

    /// 확인하는 서버를 `url` 로 바꾼다 — 확인 상태 · hello 물러섬을 처음으로 되돌린다. 새 서버가 같은 신원을
    /// 증명했는지는 부르는 쪽이 `hello_at` 으로 이미 봤다. 토큰 요청은 그 뒤 첫 요청에서 다시 hello 한다
    pub fn retarget(&self, url: &str) -> Result<(), String> {
        let url = base_url(url);
        let base = Base::parse(&url).map_err(|e| server_error(&e))?;
        *lock(&self.target) = (url, base);
        let mut st = lock(&self.state);
        st.verified_at = None;
        st.addresses = None;
        st.moved = false;
        st.backoff = HELLO_BACKOFF_START;
        st.next_hello_at = None;
        drop(st);
        self.wake_up();
        Ok(())
    }

    /// hello 마다 부른다(워커의 경고 · 상태 파일). 값은 넘기지 않는다
    pub fn add_listener(&self, f: impl Fn(&Hello) + Send + Sync + 'static) {
        lock(&self.listeners).push(Box::new(f));
    }

    pub fn last(&self) -> Option<Hello> {
        lock(&self.state).last.clone()
    }

    fn fresh(&self, st: &State) -> bool {
        let Some(at) = st.verified_at else {
            return false;
        };
        if st.moved {
            return false;
        }
        let age = (self.clock)() - at;
        age < REHELLO_SECONDS // mutcheck: rs-rehello-timer-ignored
    }

    pub fn verified(&self) -> bool {
        self.fresh(&lock(&self.state))
    }

    /// hello 하나를 보내고 판정을 남긴다. J1 이면 「확인됨」 시계와 hello 물러섬을 새로 한다
    pub fn hello(self: &Arc<Self>) -> Hello {
        let h = pair_hello(&self.link, &self.server(), &self.pair_id, &self.k, self.hello_deadline);
        let now = (self.clock)();
        {
            let mut st = lock(&self.state);
            st.last = Some(h.clone());
            if h.verdict == HelloVerdict::Ok { // mutcheck: rs-gate-ignores-verdict
                st.verified_at = Some(now);
                st.moved = false;
                st.addresses = None; // 다음 다시 풀기가 J1 때의 집합을 잰다
                st.backoff = HELLO_BACKOFF_START; // mutcheck: rs-hello-backoff-kept-after-ok
                st.next_hello_at = None;
            } else {
                st.verified_at = None;
                st.next_hello_at = Some(now + st.backoff);
                st.backoff = (st.backoff * 2.0).min(HELLO_BACKOFF_MAX); // mutcheck: rs-hello-backoff-flat
            }
        }
        if h.verdict == HelloVerdict::Ok {
            self.start_recheck(); // mutcheck: rs-name-recheck-never-started
        }
        for f in lock(&self.listeners).iter() {
            f(&h);
        }
        h
    }

    /// 다른 후보 주소에 같은 비밀로 hello 하나(옮김 알림 검증). 이 관문의 상태는 바꾸지 않는다
    pub fn hello_at(&self, server: &str) -> Hello {
        pair_hello(&self.link, &base_url(server), &self.pair_id, &self.k, self.hello_deadline)
    }

    /// `url` 이 이 관문이 확인하는 서버로 가나 — 정규형 `dialed` 가 같을 때만
    pub fn serves(&self, url: &str) -> bool {
        let there = base_url(url);
        let here = self.server();
        if there == here {
            // 이 관문의 서버 그대로다 — 정규형이 없는 주소라도 hello 로 판정한다(J5)
            return true;
        }
        pairing::canonical_dialed(&there).is_some_and(|d| Some(d) == pairing::canonical_dialed(&here))
    }

    /// 토큰을 싣기 전. 확인됨이면 그대로, 아니면 hello — J1 이 아니면 `Unverified`. `url` 은 그 토큰
    /// 요청이 가는 곳이다. 이 관문의 서버가 아니면 hello 없이 `Elsewhere`
    pub fn ensure(self: &Arc<Self>, url: Option<&str>) -> Result<(), GateError> {
        if let Some(why) = lock(&self.closed).clone() {
            return Err(GateError::Closed(why));
        }
        if let Some(u) = url
            && !self.serves(u)
        {
            return Err(GateError::Elsewhere { dialed: self.dialed(), url: pairing::redact_userinfo(&base_url(u)) }); // mutcheck: rs-elsewhere-url-not-redacted
        }
        let _turn = lock(&self.hello_lock); // mutcheck: rs-gate-parallel-hellos
        let waiting_on = {
            let st = lock(&self.state);
            if self.fresh(&st) { // mutcheck: rs-paired-hello-skipped-at-start
                return Ok(());
            }
            if st.next_hello_at.is_some_and(|t| (self.clock)() < t) { st.last.clone() } else { None }
        };
        if let Some(last) = waiting_on {
            return Err(GateError::Unverified(last));
        }
        let h = self.hello();
        if h.verdict == HelloVerdict::Ok { Ok(()) } else { Err(GateError::Unverified(h)) }
    }

    /// 「확인 전」으로 — 연결 실패(J11) · 검증되지 않은 거절(J6′ · J12′)
    pub fn invalidate(&self) {
        lock(&self.state).verified_at = None;
    }

    /// 끝내는 중 — 이 뒤로 토큰 요청은 0건이다
    pub fn close(&self, why: &str) {
        *lock(&self.closed) = Some(why.to_string());
        self.wake_up();
    }

    /// 이 거절의 `pair_reject_mac` 이 그 요청의 nonce 와 보낸 본문으로 맞나
    pub fn reject_verified(&self, method: &str, path: &str, status: u16, body: Option<&Value>, nonce: &str, sent_sha256: &str) -> bool {
        pairing::verify_pair_reject(self.k.as_bytes(), method, path, status, body, nonce, sent_sha256)
    }

    /// 등록 본문 `pair_proof` 의 (`challenge`, `mac`)
    pub fn register_proof(&self, challenge: &str, worker_session_id: &str) -> (String, String) {
        (challenge.to_string(), pairing::register_proof_mac(self.k.as_bytes(), &self.pair_id, challenge, worker_session_id))
    }

    /// 토큰 요청 하나 — 관문을 지나고(J1 이 아니면 토큰은 나가지 않는다) 요청마다 새 nonce 를 싣는다.
    /// 연결에 실패하면 확인을 놓는다(J11). 오류 답(401 · 403 · 409)에는 `reject_verified` 를 단다
    pub fn request(self: &Arc<Self>, req: TokenRequest) -> Result<Answer, GateError> {
        self.request_with(req, None)
    }

    /// `request` 와 같되 2xx 본문을 `sink` 로 흘려 받는다(스냅샷 · blob). 오류 답은 늘 `Answer::body` 로 온다
    pub fn request_with(self: &Arc<Self>, mut req: TokenRequest, mut sink: Option<&mut dyn std::io::Write>) -> Result<Answer, GateError> {
        // 한 요청은 한 대상만 본다 — 확인한 서버와 보낼 서버가 다르면(그 사이 옮겨 갔다) 토큰을 내보내지 않는다
        let (seen_server, seen_base) = lock(&self.target).clone();
        self.ensure(None)?;
        if lock(&self.target).0 != seen_server { // mutcheck: rs-request-follows-a-move-midway
            return Err(GateError::Moved);
        }
        let nonce = new_nonce();
        let mut headers = std::mem::take(&mut req.headers);
        headers.push(("X-RCM-Pair-Nonce".into(), nonce.clone())); // mutcheck: rs-paired-request-without-nonce
        headers.push(("Authorization".into(), format!("Bearer {}", req.token)));
        let body = std::mem::replace(&mut req.body, Body::Empty);
        let (sent, sha) = match body {
            Body::Stream(inner, n) => {
                let mut hashing = Hashing { inner, sha: Sha256::default() };
                let sent = self.send_raw(&seen_base, req.method, req.path, req.timeout, headers, Body::Stream(&mut hashing, n), reborrow(&mut sink));
                (sent, hashing.sha.hexdigest())
            }
            Body::Bytes(b) => (self.send_raw(&seen_base, req.method, req.path, req.timeout, headers, Body::Bytes(b), reborrow(&mut sink)), pairing::body_sha256(b)),
            Body::Empty => (self.send_raw(&seen_base, req.method, req.path, req.timeout, headers, Body::Empty, reborrow(&mut sink)), pairing::body_sha256(b"")),
        };
        let resp: Response = match sent {
            Ok(r) => r,
            Err(e) => {
                self.invalidate(); // mutcheck: rs-gate-keeps-verified-after-failure
                return Err(GateError::Unreachable(format!("cannot reach {}: {e}", pairing::redact_userinfo(&self.server()))));
            }
        };
        let reject_verified = matches!(resp.status, 401 | 403 | 409).then(|| {
            let parsed = std::str::from_utf8(&resp.body).ok().and_then(json::parse).filter(Value::is_object).unwrap_or_else(|| Value::Object(Vec::new()));
            let path = format!("{}{}", seen_base.prefix, req.path.split('?').next().unwrap_or(""));
            self.reject_verified(req.method, &path, resp.status, Some(&parsed), &nonce, &sha)
        });
        Ok(Answer { status: resp.status, headers: resp.headers, body: resp.body, body_len: resp.body_len, nonce, reject_verified })
    }

    /// 요청 하나를 이 관문의 `ConnectFn` 으로 보낸다(리디렉트를 따르지 않는다)
    fn send_raw<'x>(
        &self,
        base: &Base,
        method: &'x str,
        path: &'x str,
        timeout: Duration,
        headers: Vec<(String, String)>,
        body: Body<'x>,
        sink: Option<&mut dyn io::Write>,
    ) -> io::Result<Response> {
        let out = Request { method, path, headers, body, timeout };
        http::send_via(&*self.link.connect, base, out, sink)
    }

    /// 다음 hello 까지 기다릴 초(J2 ~ J5 의 물러섬). 물러섬 시각이 없으면 5초 — Python `_hello_wait`
    pub fn hello_wait_seconds(&self) -> f64 {
        match lock(&self.state).next_hello_at {
            Some(t) => (t - (self.clock)()).max(0.0),
            None => RETRY_START_SECONDS,
        }
    }

    /// 지금 쓰는 시계(초) — 관문과 같은 시계로 판정 쪽도 잰다
    pub fn now(&self) -> f64 {
        (self.clock)()
    }

    // ── 이름 URL 의 주소 집합(J14) ──────────────────────────────────────────

    fn wake_up(&self) {
        *lock(&self.wake.0) = true;
        self.wake.1.notify_all();
    }

    /// 이름 URL 이면 다시 풀기 스레드를 한 번 띄운다. 이미 돌면 깨워 이 J1 의 집합을 바로 재게 한다.
    /// IP URL 은 풀 이름이 없다
    fn start_recheck(self: &Arc<Self>) {
        let host = self.base().host;
        let host = host.as_str();
        if host.is_empty() || is_ip(host) || self.recheck_stopped.load(Ordering::SeqCst) {
            return;
        }
        let mut th = lock(&self.recheck_thread);
        if th.as_ref().is_none_or(JoinHandle::is_finished) {
            let me = self.clone();
            let handle = std::thread::Builder::new().name("rcm-pair-recheck".into()).spawn(move || me.recheck_loop()).expect("the recheck thread starts");
            *th = Some(handle);
            return;
        }
        drop(th);
        self.wake_up();
    }

    /// 30초마다 이름을 다시 푼다. 토큰 요청은 이 스레드를 기다리지 않는다 — 바뀐 것을 본 뒤의 첫 토큰
    /// 요청이 hello 한다. 끝내는 중이거나 멈추면 끝난다
    fn recheck_loop(&self) {
        while !self.recheck_stopped.load(Ordering::SeqCst) && lock(&self.closed).is_none() {
            self.recheck_addresses();
            if let Some(wait) = &self.recheck_wait {
                if wait(RESOLVE_RECHECK_SECONDS) {
                    return;
                }
            } else {
                let mut flag = lock(&self.wake.0);
                if !*flag {
                    flag = self.wake.1.wait_timeout(flag, Duration::from_secs_f64(RESOLVE_RECHECK_SECONDS)).unwrap_or_else(|e| e.into_inner()).0;
                }
                *flag = false;
            }
        }
    }

    /// 이름 URL 의 주소를 다시 푼다. J1 뒤 첫 풀이가 그때의 집합이고 그 뒤 달라지면 「확인 전」이다. IP URL
    /// 은 보지 않는다. 풀지 못하면 이전 집합을 그대로 둔다
    pub fn recheck_addresses(&self) {
        let host = self.base().host;
        let host = host.as_str();
        if host.is_empty() || is_ip(host) {
            return;
        }
        let Ok(found) = (self.resolve)(host) else {
            return;
        };
        let got: BTreeSet<String> = found.into_iter().collect();
        let mut st = lock(&self.state);
        if st.verified_at.is_none() {
            return;
        }
        match &st.addresses {
            None => st.addresses = Some(got),
            Some(before) if *before != got => {
                st.addresses = Some(got);
                st.moved = true;
            }
            Some(_) => {}
        }
    }

    /// 다시 풀기 스레드가 돌고 있다
    pub fn rechecking(&self) -> bool {
        lock(&self.recheck_thread).as_ref().is_some_and(|h| !h.is_finished())
    }

    /// 다시 풀기 스레드를 멈춘다 — 이 관문을 더 쓰지 않을 때(서버를 옮김 · 끝)
    pub fn stop(&self) {
        self.recheck_stopped.store(true, Ordering::SeqCst);
        self.wake_up();
    }
}

// ── 짝지은 워커의 판정(M13 PR2, 결정 687) ───────────────────────────────────

/// 토큰 요청의 거절 → J 번호(M5t-c §4.3 판정 표). `Today` 는 짝짓지 않은 워커와 같은 오늘의 처리다
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Verdict {
    Today,
    J6,
    J6u,
    J7,
    J7u,
    J8,
    J9,
    J9u,
    J12,
    J12u,
    /// 검증된 `protocol_required` — 오늘의 종료 3
    Jproto,
    J13,
}

/// 기동 길 거절의 결과
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum StartAct {
    /// 오늘의 처리로 간다
    Today,
    /// 이만큼(초) 기다렸다 같은 요청을 다시 한다. 멈춤 신호면 종료 0
    Wait(f64),
    /// 검증된 종료 증거 — 기동이면 바로 종료 0, 도는 중이면 끝내는 중이다
    End { finishing: bool },
}

/// 끝내는 중의 요지(되풀이 줄 · 관문을 닫은 이유)
fn gist_of(reason: &str) -> String {
    match reason {
        "token_rejected" => "the coordinator rejected this worker's token",
        "proof_bad_mac" => "the coordinator rejected this worker's pairing proof",
        "pool_mismatch" => "this worker's token is bound to another pool",
        other => other,
    }
    .to_string()
}

/// 끝내는 중의 요지 — 죽은 세션 큐의 줄에도 쓴다
pub fn finishing_gist(reason: &str) -> String {
    gist_of(reason)
}

#[derive(Default)]
struct PairInner {
    warned: HashMap<(String, String), f64>,
    /// 등록 재시도 물러섬(5 → 60초). 등록 성공만 되돌린다
    retry: f64,
    holds: HashMap<String, (f64, f64)>,
    bad_macs: u32,
    finishing: Option<String>,
    registered: bool,
    /// 이 프로세스가 검증된 종료 증거를 받은 이유(J6 · J7 3번째 · J9 · J12)
    terminal: Option<String>,
    /// 상태 파일에 마지막으로 적은 `reason`(hello 의 경고를 지울지 정한다)
    reason: Option<String>,
    /// 마지막으로 증명하지 못한 옮김의 주소와 그때 — 같은 주소는 경고 창 안에서 다시 묻지 않는다
    unproved_move: Option<(String, f64, f64)>,
}

/// 짝지은 워커의 판정 · 상태. 워커 하나에 하나이고 Python `RemoteWorker` 의 `_pair_*` 에 맞는다
pub struct Pair {
    pub gate: Arc<Gate>,
    pub state: Arc<PairStateWriter>,
    log: Arc<dyn Fn(&str) + Send + Sync>,
    inner: Mutex<PairInner>,
}

impl Pair {
    pub fn new(gate: Arc<Gate>, state: Arc<PairStateWriter>, log: Arc<dyn Fn(&str) + Send + Sync>) -> Arc<Pair> {
        let pair = Arc::new(Pair { gate, state, log, inner: Mutex::new(PairInner { retry: RETRY_START_SECONDS, ..PairInner::default() }) });
        let weak = Arc::downgrade(&pair);
        pair.gate.add_listener(move |h| {
            if let Some(p) = weak.upgrade() {
                p.on_hello(h);
            }
        });
        pair
    }

    fn say(&self, text: &str) {
        (self.log)(text);
    }

    pub fn dialed(&self) -> String {
        self.gate.dialed()
    }

    /// 옮겨 가라는 알림의 주소가 같은 신원을 증명하나(M9 결정 310). 아니면 경고 한 줄이고 거짓이다
    pub fn proves_move(&self, to: &str) -> bool {
        let shown = pairing::redact_userinfo(to);
        let now = self.gate.now();
        {
            let g = lock(&self.inner);
            // 증명하지 못하는 주소가 heartbeat 마다 10초짜리 hello 를 물지 않게 한다(리뷰 5 LOW 3)
            // 같은 주소는 5초 안에 다시 hello 하지 않는다 — 위장 서버가 12초 뒤 진짜로 바뀌면 곧 따른다(RP105)
            if g.unproved_move.as_ref().is_some_and(|(at, when, wait)| *at == shown && now - when < *wait) { // mutcheck: rs-unproved-move-rechecked-every-time
                return false;
            }
        }
        let hello = self.gate.hello_at(to);
        if hello.verdict == HelloVerdict::Ok { // mutcheck: rs-proves-move-never
            return true;
        }
        // 답이 온 주소(위장 서버)는 5초 뒤, 답이 없던 주소는 60초 뒤에 다시 본다. 기다림은 hello 가 끝난
        // 때부터 센다 — 시한까지 걸린 hello 가 곧바로 다음 hello 를 부르지 않게
        // mutcheck: rs-unanswered-move-rechecked-at-five
        let wait = if hello.status == 0 { UNANSWERED_MOVE_RECHECK_SECONDS } else { UNPROVED_MOVE_RECHECK_SECONDS };
        lock(&self.inner).unproved_move = Some((shown.clone(), self.gate.now(), wait));
        self.warn(("moved".to_string(), shown.clone()), &format!("{shown} was announced as the new coordinator but does not prove its identity — not following it"));
        false
    }

    /// 상태 파일에 쓴 마지막 이유(없으면 None)
    pub fn reason(&self) -> Option<String> {
        lock(&self.inner).reason.clone()
    }

    /// 서버를 옮겼다(관문의 대상은 부르는 쪽이 이미 바꿨다) — 옛 주소의 「증명 못 함」 기억을 비운다
    pub fn moved(&self) {
        lock(&self.inner).unproved_move = None;
    }

    /// 다시 찾기가 서버를 하나도(`ambiguous` 가 아니면) 못 골랐다(M13 PR3, §4.7). `auto` 면 상태 파일에
    /// 이유를 쓰고(M9 §4.2 3), 고정 주소면 파일을 덮지 않는다 — 경고 한 줄만이다
    pub fn discovery_failed(&self, ambiguous: bool, auto: bool) {
        let (reason, sentence) = if ambiguous {
            ("discovery_ambiguous", "several servers prove this worker's identity — a copied data_dir is not supported (decision 289)")
        } else {
            ("discovery_none", "no server on this network proves this worker's identity — retrying")
        };
        if auto { // mutcheck: rs-fixed-address-discovery-writes-state
            self.update(Update { server_identity: Some("unknown".into()), reason: Some(Some(reason.to_string())), ..Update::default() });
        }
        self.warn(("discovery".to_string(), reason.to_string()), sentence);
    }

    pub fn finishing(&self) -> Option<String> {
        lock(&self.inner).finishing.clone()
    }

    /// 이 프로세스가 검증된 종료 증거를 받았나(이유)
    pub fn terminal_reason(&self) -> Option<String> {
        lock(&self.inner).terminal.clone()
    }

    pub fn is_registered(&self) -> bool {
        lock(&self.inner).registered
    }

    /// 같은 (dialed, 판정)의 경고를 처음 한 번 쓰고 그 뒤 600초마다
    fn warn(&self, key: (String, String), text: &str) {
        let now = self.gate.now();
        {
            let mut g = lock(&self.inner);
            if g.warned.get(&key).is_some_and(|last| now - last < WARN_REPEAT_SECONDS) { // mutcheck: rs-pair-warn-not-repeated
                return;
            }
            g.warned.insert(key, now);
        }
        self.say(text);
    }

    fn update(&self, u: Update) {
        if let Some(Some(r)) = &u.reason {
            lock(&self.inner).reason = Some(r.clone());
        } else if matches!(u.reason, Some(None)) {
            lock(&self.inner).reason = None;
        }
        self.state.update(u);
    }

    /// hello 하나의 판정(J1 ~ J5) → 경고와 상태 파일. 관문이 hello 마다 부른다
    pub fn on_hello(&self, h: &Hello) {
        if h.verdict == HelloVerdict::Ok {
            let mut gone = false;
            {
                let mut g = lock(&self.inner);
                let keys: Vec<(String, String)> = g.warned.keys().filter(|k| k.0 == h.dialed && matches!(k.1.as_str(), "mismatch" | "refused_address" | "unavailable" | "other")).cloned().collect();
                for k in keys {
                    g.warned.remove(&k);
                    gone = true;
                }
            }
            if gone {
                self.say(&format!("server at {} verified again", h.dialed));
            }
            let stale = lock(&self.inner).reason.as_deref().is_some_and(|r| r.starts_with("hello_") || r.starts_with("discovery_"));
            let mut u = Update { dialed: Some(Some(h.dialed.clone())), server_identity: Some("verified".into()), ..Update::default() };
            if stale {
                u.reason = Some(None);
            }
            self.update(u);
            return;
        }
        let (identity, reason) = match h.verdict {
            HelloVerdict::Mismatch => ("failing", "hello_bad_mac"),
            HelloVerdict::RefusedAddress => ("failing", "hello_wrong_address"),
            HelloVerdict::Unavailable => ("unknown", "hello_no_answer"),
            _ => ("unknown", "hello_unrecognized"),
        };
        let key = match h.verdict {
            HelloVerdict::Mismatch => "mismatch",
            HelloVerdict::RefusedAddress => "refused_address",
            HelloVerdict::Unavailable => "unavailable",
            _ => "other",
        };
        self.warn((h.dialed.clone(), key.to_string()), &pairing::hello_sentence(h.verdict, h.status, &h.dialed));
        self.update(Update { dialed: Some(Some(h.dialed.clone())), server_identity: Some(identity.into()), reason: Some(Some(reason.into())), ..Update::default() });
    }

    /// 거절 하나 → J 번호. 도는 중(`registering` 거짓)은 401 과 펜싱만 판정한다
    pub fn verdict(&self, e: &ClientError, registering: bool) -> Verdict {
        let proved = e.pair.reject_verified == Some(true);
        let code = e.code();
        if e.status == 401 {
            return if proved { Verdict::J6 } else { Verdict::J6u };
        }
        if e.status == 409 && code == Some("session_fenced") {
            return if proved { Verdict::J12 } else { Verdict::J12u }; // mutcheck: rs-fenced-unverified-exits
        }
        if !registering {
            return Verdict::Today;
        }
        if e.status == 403 && code == Some("pair_proof_invalid") {
            return match e.body.get("reason").and_then(Value::as_str) {
                Some("bad_mac") => if proved { Verdict::J7 } else { Verdict::J7u }, // mutcheck: rs-unproved-bad-mac-counted
                Some("expired" | "reused") => Verdict::J8, // mutcheck: rs-expired-proof-ends
                _ => Verdict::J13,
            };
        }
        if e.status == 409 && code == Some("pool_mismatch") {
            return if proved { Verdict::J9 } else { Verdict::J9u };
        }
        if e.status == 409 && code == Some("protocol_required") {
            return if proved { Verdict::Jproto } else { Verdict::J13 };
        }
        if e.status == 409 && e.body.get("server_version").is_some_and(|v| *v != Value::Null) {
            return Verdict::Today; // M5t-b 의 버전 409 — 오늘의 따라가기 길
        }
        if (400..500).contains(&e.status) {
            return Verdict::J13; // mutcheck: rs-registration-4xx-exits-2
        }
        Verdict::Today
    }

    /// 검증된 종료 증거(J6 · J7 3번째 · J9) — 그 순간 상태 파일에 쓰고 문장을 남긴다
    fn terminal(&self, reason: &str, sentence: &str) {
        lock(&self.inner).terminal = Some(reason.to_string());
        self.state.terminal(reason); // mutcheck: rs-terminal-written-at-exit
        self.say(sentence);
    }

    /// 끝내는 중 — 새 claim 0, 토큰 0. 도는 잡은 끝까지 돈다
    fn begin_finishing(&self, reason: &str) {
        {
            let mut g = lock(&self.inner);
            if g.finishing.is_some() {
                return;
            }
            g.finishing = Some(reason.to_string());
        }
        self.gate.close(&gist_of(reason)); // mutcheck: rs-finishing-keeps-claiming
    }

    fn end(&self, reason: &str, sentence: &str) -> StartAct {
        self.terminal(reason, sentence);
        let registered = lock(&self.inner).registered;
        if registered {
            self.begin_finishing(reason);
        }
        StartAct::End { finishing: registered }
    }

    fn retry_state(&self, reason: &str, proved: Option<bool>, key: &str, text: &str) {
        self.warn((self.dialed(), key.to_string()), text);
        let mut u = Update { registration: Some("retrying".into()), reason: Some(Some(reason.into())), ..Update::default() };
        if let Some(p) = proved {
            u.reject_verified = Some(Some(p));
        }
        self.update(u);
    }

    /// 등록 재시도 물러섬 하나(5 → 60초) — 이번에 기다릴 초를 주고 다음 몫을 두 배로 한다
    pub fn next_retry_wait(&self) -> f64 {
        let mut g = lock(&self.inner);
        let left = g.retry;
        g.retry = (left * 2.0).min(RETRY_MAX_SECONDS);
        left
    }

    /// 기동 길(프로토콜 확인 · whoami · 등록)의 거절
    pub fn refused_at_start(&self, e: &ClientError, registering: bool) -> StartAct {
        let act = self.verdict(e, registering);
        let d = self.dialed();
        let args = SentenceArgs { pool: e.body.get("reason").and_then(Value::as_str), ..SentenceArgs::default() };
        let said = |kind: &str, a: &SentenceArgs| pairing::pair_sentence(kind, &d, a).unwrap_or_default();
        match act {
            Verdict::Today | Verdict::Jproto => return StartAct::Today,
            Verdict::J12 => {
                lock(&self.inner).terminal = Some("fenced".into());
                self.state.terminal("fenced");
                return StartAct::Today;
            }
            Verdict::J6 => return self.end("token_rejected", &said("J6", &args)),
            Verdict::J7 => {
                let n = {
                    let mut g = lock(&self.inner);
                    g.bad_macs += 1;
                    g.bad_macs
                };
                if n >= BAD_MAC_LIMIT {
                    return self.end("proof_bad_mac", &said("J7", &args));
                }
                self.say(&said("J7-once", &SentenceArgs { n: Some(i64::from(n)), ..SentenceArgs::default() }));
                self.update(Update { registration: Some("retrying".into()), reason: Some(Some("proof_bad_mac".into())), reject_verified: Some(Some(true)), ..Update::default() });
                return StartAct::Wait(BAD_MAC_RETRY_SECONDS);
            }
            Verdict::J9 => return self.end("pool_mismatch", &said("J9", &args)),
            _ => {}
        }
        self.gate.invalidate(); // 다음 토큰 요청 앞에 hello(J6′ · J12′, 그 밖은 등록마다 hello)
        match act {
            Verdict::J6u => self.retry_state("token_rejected", Some(false), "J6'", &said("J6'", &args)),
            Verdict::J7u => self.retry_state("proof_bad_mac", Some(false), "J7'", &said("J7'", &args)),
            Verdict::J8 => {
                lock(&self.inner).bad_macs = 0;
                let why = e.body.get("reason").and_then(Value::as_str).unwrap_or("None").to_string();
                let text = said("J8", &SentenceArgs { why: Some(&why), ..SentenceArgs::default() });
                self.retry_state(&format!("proof_{why}"), None, &format!("J8-{why}"), &text);
            }
            Verdict::J9u => self.retry_state("pool_mismatch", Some(false), "J9'", &said("J9'", &args)),
            Verdict::J12u => self.retry_state("fenced", Some(false), "J12'", &said("J12'", &args)),
            _ => {
                let text = said("J13", &SentenceArgs { status: Some(i64::from(e.status)), code: e.code(), error: Some(&e.message), ..SentenceArgs::default() });
                self.retry_state("registration_refused", None, &format!("J13-{}", e.status), &text);
            }
        }
        StartAct::Wait(self.next_retry_wait())
    }

    /// 도는 중(heartbeat · claim · 보고)의 거절. 참이면 처리했다. J12(검증된 펜싱)는 거짓 — 펜싱 처리로 간다.
    /// `kind` 가 있으면 J6′ · J12′ 뒤 그 종류의 요청을 등록 재시도 물러섬만큼 쉰다
    pub fn refused_running(&self, e: &ClientError, kind: Option<&str>) -> bool {
        let act = self.verdict(e, false);
        let d = self.dialed();
        let said = |k: &str| pairing::pair_sentence(k, &d, &SentenceArgs::default()).unwrap_or_default();
        match act {
            Verdict::J6 => {
                if self.finishing().is_none() {
                    self.terminal("token_rejected", &said("J6"));
                    self.begin_finishing("token_rejected");
                }
                true
            }
            Verdict::J6u | Verdict::J12u => {
                self.gate.invalidate(); // J12′ 는 잡을 멈추지 않는다(343)
                let (reason, key) = if act == Verdict::J6u { ("token_rejected", "J6'") } else { ("fenced", "J12'") };
                self.retry_state(reason, Some(false), key, &said(key));
                if let Some(k) = kind {
                    self.hold(k); // mutcheck: rs-unproved-refusal-not-held
                }
                true
            }
            _ => false,
        }
    }

    /// J6′ · J12′ — 그 종류의 요청을 5 → 60초 쉰다
    fn hold(&self, kind: &str) {
        let now = self.gate.now();
        let mut g = lock(&self.inner);
        let step = g.holds.get(kind).map_or(RETRY_START_SECONDS, |h| h.0);
        g.holds.insert(kind.to_string(), ((step * 2.0).min(RETRY_MAX_SECONDS), now + step));
    }

    /// 그 종류의 요청을 다시 보내기까지 남은 초. 0 이면 지금 보낸다
    pub fn held_for(&self, kind: &str) -> f64 {
        let now = self.gate.now();
        lock(&self.inner).holds.get(kind).map_or(0.0, |h| (h.1 - now).max(0.0))
    }

    /// 그 종류의 요청이 2xx 를 받았다 — 물러섬을 5초로 되돌린다
    pub fn answered(&self, kind: &str) {
        let mut g = lock(&self.inner);
        if !g.holds.is_empty() {
            g.holds.remove(kind); // mutcheck: rs-heartbeat-2xx-keeps-hold
        }
    }

    /// 검증된 펜싱(J12) — 상태 파일에 그 순간 남긴다
    pub fn fenced(&self) {
        lock(&self.inner).terminal = Some("fenced".into());
        self.state.terminal("fenced"); // mutcheck: rs-proved-fence-without-record
    }

    /// 서버를 확인하지 못해 토큰이 나가지 않았다(J2 ~ J5). 참이면 hello 물러섬만큼 기다렸다 다시 한다
    pub fn hello_wait(&self, e: &ClientError) -> Option<f64> {
        e.is_unverified().then(|| self.gate.hello_wait_seconds())
    }

    /// 등록이 성공했다 — `last_terminal` 이 지워지는 유일한 때
    pub fn registered(&self) {
        {
            let mut g = lock(&self.inner);
            g.registered = true;
            g.bad_macs = 0;
            g.retry = RETRY_START_SECONDS;
        }
        self.state.registered();
    }

    /// 끝내는 중의 되풀이 줄 — 도는 잡이 `n` 개일 때 10분마다
    pub fn say_finishing(&self, n: usize) {
        let Some(reason) = self.finishing() else { return };
        if n == 0 {
            return;
        }
        self.warn(("finishing".into(), String::new()), &pairing::finishing_sentence(&reason, n)); // mutcheck: rs-finishing-said-per-lane
    }
}

#[cfg(test)]
pub(crate) mod testkit {
    //! 시험 도구 — 주소 지도 · 손으로 미는 시계 · 손으로 돌리는 바퀴(§7.1). 제품 빌드에는 없다
    use super::{Clock, RecheckWait};
    use crate::http::{self, ConnectFn};
    use std::net::SocketAddr;
    use std::sync::{Arc, Condvar, Mutex};
    use std::time::{Duration, Instant};

    /// 문서용 주소(`192.0.2.x`)를 시험의 루프백 서버로 잇는 표. 제품은 지도를 모른다 — `gate::Link` 를
    /// 만들 때 `http::connect` 대신 넘기는 `ConnectFn` 이다
    #[derive(Default)]
    pub struct AddressMap {
        pairs: Mutex<Vec<(SocketAddr, SocketAddr)>>,
        blocked: Mutex<Vec<SocketAddr>>,
    }

    impl AddressMap {
        pub fn new() -> Arc<AddressMap> {
            Arc::new(AddressMap::default())
        }

        pub fn add(&self, from: &str, to: SocketAddr) {
            self.pairs.lock().unwrap().push((from.parse().expect("a socket address"), to));
        }

        /// 그 주소로 가는 길을 막는다 — 연결이 실패한다(RP94)
        pub fn block(&self, from: &str) {
            self.blocked.lock().unwrap().push(from.parse().expect("a socket address"));
        }

        /// 막았던 길을 연다
        pub fn unblock(&self, from: &str) {
            let from: SocketAddr = from.parse().expect("a socket address");
            self.blocked.lock().unwrap().retain(|a| *a != from);
        }

        pub fn connect_fn(self: &Arc<Self>) -> Arc<ConnectFn> {
            let me = self.clone();
            Arc::new(move |addr: &SocketAddr, timeout: Duration| {
                if me.blocked.lock().unwrap().contains(addr) {
                    return Err(std::io::Error::new(std::io::ErrorKind::ConnectionRefused, "blocked by the test address map"));
                }
                let target = me.pairs.lock().unwrap().iter().find(|(from, _)| from == addr).map_or(*addr, |(_, to)| *to);
                http::connect(&target, timeout)
            })
        }
    }

    /// 손으로 미는 단조 시계(초)
    #[derive(Clone)]
    pub struct ManualClock(Arc<Mutex<f64>>);

    impl ManualClock {
        pub fn new(start: f64) -> ManualClock {
            ManualClock(Arc::new(Mutex::new(start)))
        }

        pub fn now(&self) -> f64 {
            *self.0.lock().unwrap()
        }

        pub fn advance(&self, seconds: f64) {
            *self.0.lock().unwrap() += seconds;
        }

        pub fn clock(&self) -> Clock {
            let me = self.clone();
            Arc::new(move || me.now())
        }
    }

    /// 다시 풀기 스레드가 기다리는 자리를 시험이 한 바퀴씩 돌린다: 스레드는 기다리러 올 때마다
    /// 도착을 알리고 시험이 `release` 할 때까지 선다
    #[derive(Default)]
    pub struct Wheel {
        state: Mutex<(u32, u32, bool)>,
        cv: Condvar,
    }

    impl Wheel {
        pub fn new() -> Arc<Wheel> {
            Arc::new(Wheel::default())
        }

        pub fn wait_fn(self: &Arc<Self>) -> RecheckWait {
            let me = self.clone();
            Arc::new(move |_seconds: f64| {
                let mut st = me.state.lock().unwrap();
                st.0 += 1;
                me.cv.notify_all();
                while st.1 < st.0 && !st.2 {
                    st = me.cv.wait(st).unwrap();
                }
                st.2
            })
        }

        /// 스레드가 `n` 번째로 기다리러 올 때까지 기다린다(없으면 시험이 실패한다)
        pub fn wait_arrivals(&self, n: u32) {
            let end = Instant::now() + Duration::from_secs(5);
            let mut st = self.state.lock().unwrap();
            while st.0 < n {
                let left = end.saturating_duration_since(Instant::now());
                assert!(!left.is_zero(), "the recheck thread never came to wait ({} of {n})", st.0);
                st = self.cv.wait_timeout(st, left).unwrap().0;
            }
        }

        pub fn release(&self) {
            let mut st = self.state.lock().unwrap();
            st.1 = st.0;
            self.cv.notify_all();
        }

        pub fn stop(&self) {
            self.state.lock().unwrap().2 = true;
            self.cv.notify_all();
        }
    }
}

#[cfg(test)]
mod tests {
    use super::testkit::{AddressMap, ManualClock, Wheel};
    use super::*;
    use crate::http::testserver::{json, start_threaded, Seen, Server};
    use crate::outbox::json as js;
    use crate::pairing::{self, derive_pair_secret, format_pair_secret, hello_mac, HelloVerdict};
    use std::io::{Read, Write};
    use std::net::TcpListener;
    use std::sync::atomic::{AtomicUsize, Ordering};
    use std::sync::{Barrier, Mutex};
    use std::time::Instant;

    const PAIR_ID: &str = "00112233445566778899aabbccddeeff";

    fn k() -> Vec<u8> {
        vec![0x0b; 32]
    }

    /// 머신이 가진 K — `pair.key` 와 `pair_id` 에서 만든다
    fn machine_k() -> [u8; 32] {
        derive_pair_secret(&k(), PAIR_ID)
    }

    fn pair_secret() -> String {
        format_pair_secret(PAIR_ID, &machine_k())
    }

    fn challenge() -> String {
        format!("1764115200.0011223344556677.{}", "ab".repeat(32))
    }

    #[derive(Clone, Copy)]
    enum Reply {
        Good,
        BadMac,
        Status(u16),
    }

    struct Rig {
        server: Server,
        gate: Arc<Gate>,
        clock: ManualClock,
        url: String,
    }

    fn body_doc(seen: &Seen) -> js::Value {
        js::parse(std::str::from_utf8(&seen.body).expect("utf-8")).expect("a JSON body")
    }

    fn hello_answer(seen: &Seen, reply: Reply) -> Vec<u8> {
        match reply {
            Reply::Status(code) => json(code, "{}"),
            Reply::Good | Reply::BadMac => {
                let doc = body_doc(seen);
                let text = |key: &str| doc.get(key).and_then(js::Value::as_str).unwrap_or("").to_string();
                let right = hello_mac(&machine_k(), PAIR_ID, &text("nonce"), &text("dialed"), &challenge());
                let mac = if matches!(reply, Reply::BadMac) { format!("{}{}", &right[..63], if right.ends_with('0') { '1' } else { '0' }) } else { right };
                json(200, &format!("{{\"v\": 1, \"challenge\": \"{}\", \"mac\": \"{mac}\"}}", challenge()))
            }
        }
    }

    fn is_hello(seen: &Seen) -> bool {
        seen.request_line().starts_with("POST /pair/hello ")
    }

    /// 루프백 서버 하나와 그 앞의 관문. 서버의 hello 는 `script(n번째)` 대로 답하고 토큰 요청은 `token`
    fn rig(
        script: impl Fn(usize) -> Reply + Send + Sync + 'static,
        token: impl Fn(&Seen, usize) -> Option<Vec<u8>> + Send + Sync + 'static,
        delay_ms: u64,
    ) -> Rig {
        let hellos = Arc::new(AtomicUsize::new(0));
        let tokens = Arc::new(AtomicUsize::new(0));
        let server = start_threaded(move |seen, _| {
            if is_hello(seen) {
                let n = hellos.fetch_add(1, Ordering::SeqCst);
                if delay_ms > 0 {
                    std::thread::sleep(Duration::from_millis(delay_ms));
                }
                Some(hello_answer(seen, script(n)))
            } else {
                token(seen, tokens.fetch_add(1, Ordering::SeqCst))
            }
        });
        let map = AddressMap::new();
        map.add(&format!("192.0.2.10:{}", server.port), format!("127.0.0.1:{}", server.port).parse().unwrap());
        let clock = ManualClock::new(1000.0);
        let url = format!("http://192.0.2.10:{}", server.port);
        let opts = GateOptions { clock: clock.clock(), resolve: None, recheck_wait: None };
        let gate = Gate::new(&url, &pair_secret(), Link::new(map.connect_fn()), opts).expect("a gate");
        Rig { server, gate, clock, url }
    }

    fn ok_token(_: &Seen, _: usize) -> Option<Vec<u8>> {
        Some(json(200, "{}"))
    }

    fn token_req(gate: &Arc<Gate>) -> Result<Answer, GateError> {
        gate.request(TokenRequest {
            method: "POST",
            path: "/worker/heartbeat",
            token: "tok-for-the-test",
            headers: vec![],
            body: Body::Bytes(b"{}"),
            timeout: Duration::from_secs(5),
        })
    }

    /// 토큰 요청이 나갔나 — 안 나갔으면 까닭을 찍는다
    fn sent(result: Result<Answer, GateError>) -> bool {
        match result {
            Ok(_) => true,
            Err(e) => {
                eprintln!("token request failed: {e}");
                false
            }
        }
    }

    fn kinds(server: &Server) -> Vec<&'static str> {
        server.requests().iter().map(|s| if is_hello(s) { "hello" } else { "token" }).collect()
    }

    fn hello_count(server: &Server) -> usize {
        kinds(server).iter().filter(|k| **k == "hello").count()
    }

    #[test]
    fn pr3_low9_a_move_during_the_hello_never_sends_the_token_to_either_server() {
        // 리뷰 3 #9 — 토큰 요청이 A 에 hello 하는 동안 관문이 B 로 옮겨 가면, 그 요청은 A 에도 B 에도 나가지
        // 않는다(B 에는 B 에 묶인 hello 가 없었다)
        let slot: Arc<Mutex<Option<Arc<Gate>>>> = Arc::new(Mutex::new(None));
        let b = start_threaded(|_, _| Some(json(200, "{}")));
        let b_url = format!("http://127.0.0.1:{}", b.port);
        let hand = slot.clone();
        let to = b_url.clone();
        let a = rig(
            move |_| {
                if let Some(g) = hand.lock().unwrap().clone() {
                    g.retarget(&to).unwrap();
                }
                Reply::Good
            },
            ok_token,
            0,
        );
        *slot.lock().unwrap() = Some(a.gate.clone());
        let answer = token_req(&a.gate);
        assert!(answer.is_err(), "the token request went out although the server moved under it");
        assert!(b.requests().iter().all(|s| s.header("authorization").is_none()), "the token reached B");
        assert!(a.server.requests().iter().all(|s| s.header("authorization").is_none()), "the token reached A");
    }

    #[test]
    fn pr3_r5_a_request_that_raced_a_move_is_not_counted_as_a_lost_contact() {
        // 리뷰 4 #1 — 옮김과 겹쳐 거절된 요청은 닿지 못한 것이 아니다: 다시 찾기를 부르는 연결 실패 수에 들지 않는다
        let slot: Arc<Mutex<Option<Arc<Gate>>>> = Arc::new(Mutex::new(None));
        let b = start_threaded(|_, _| Some(json(200, "{}")));
        let b_url = format!("http://127.0.0.1:{}", b.port);
        let hand = slot.clone();
        let a = rig(
            move |_| {
                if let Some(g) = hand.lock().unwrap().clone() {
                    g.retarget(&b_url).unwrap();
                }
                Reply::Good
            },
            ok_token,
            0,
        );
        *slot.lock().unwrap() = Some(a.gate.clone());
        let client = crate::client::WorkerClient::new(&a.url, "tok").unwrap().with_gate(a.gate.clone());
        assert!(client.whoami().is_err(), "the request should have been refused");
        assert_eq!(client.lost_streak(), 0, "a request that raced a move counted as a lost contact");
    }

    #[test]
    fn rp7_the_constants_are_the_vector() {
        let doc = crate::pairing::testvec::vector();
        let table = doc.get("constants").expect("constants");
        let js::Value::Object(items) = table else { panic!("constants is not an object") };
        let ours: Vec<(&str, f64)> = vec![
            ("PAIR_HELLO_DEADLINE_SECONDS", HELLO_DEADLINE_SECONDS),
            ("PAIR_RESPONSE_MAX_BYTES", RESPONSE_MAX_BYTES as f64),
            ("PAIR_REHELLO_SECONDS", REHELLO_SECONDS),
            ("PAIR_RESOLVE_RECHECK_SECONDS", RESOLVE_RECHECK_SECONDS),
            ("PAIR_RESOLVE_DEADLINE_SECONDS", RESOLVE_DEADLINE_SECONDS),
            ("PAIR_HELLO_BACKOFF_START", HELLO_BACKOFF_START),
            ("PAIR_HELLO_BACKOFF_MAX", HELLO_BACKOFF_MAX),
            ("PAIR_RETRY_START_SECONDS", RETRY_START_SECONDS),
            ("PAIR_RETRY_MAX_SECONDS", RETRY_MAX_SECONDS),
            ("PAIR_BAD_MAC_LIMIT", f64::from(BAD_MAC_LIMIT)),
            ("PAIR_BAD_MAC_RETRY_SECONDS", BAD_MAC_RETRY_SECONDS),
            ("PAIR_WARN_REPEAT_SECONDS", WARN_REPEAT_SECONDS),
            ("PAIR_DISCOVERY_MAX", DISCOVERY_MAX as f64),
            ("PAIR_STATE_REFRESH_SECONDS", crate::pair_state::REFRESH_SECONDS),
            ("PAIR_STATE_WARN_SECONDS", crate::pair_state::WARN_SECONDS),
        ];
        assert_eq!(items.len(), ours.len(), "the vector and the crate name different constants");
        for (name, value) in ours {
            let want = table.get(name).and_then(js::Value::as_py_number).unwrap_or_else(|| panic!("the vector has no {name}"));
            assert_eq!(value, want, "{name}");
        }
    }

    #[test]
    fn rp8_a_gate_in_front_of_a_server_with_a_wrong_mac_sends_no_token() {
        let r = rig(|_| Reply::BadMac, ok_token, 0);
        for _ in 0..2 {
            assert!(matches!(token_req(&r.gate), Err(GateError::Unverified(_))));
        }
        r.clock.advance(6.0);
        assert!(matches!(token_req(&r.gate), Err(GateError::Unverified(_))));
        let seen = r.server.requests();
        assert_eq!(seen.iter().filter(|s| s.header("authorization").is_some()).count(), 0, "a token went out");
        assert_eq!(hello_count(&r.server), 2, "first now, then after the 5 s wait");
        assert_eq!(seen.len(), 2, "nothing but hellos reached the server");
    }

    #[test]
    fn rp8_b_a_token_for_another_server_gets_neither_hello_nor_token() {
        let r = rig(|_| Reply::Good, ok_token, 0);
        let err = r.gate.ensure(Some("http://192.0.2.99:8787")).unwrap_err();
        assert!(matches!(err, GateError::Elsewhere { .. }), "{err:?}");
        assert!(r.server.requests().is_empty());
        assert_eq!(r.url, format!("http://192.0.2.10:{}", r.server.port));
    }

    #[test]
    fn rp8_c_a_closed_gate_sends_nothing() {
        let r = rig(|_| Reply::Good, ok_token, 0);
        assert!(sent(token_req(&r.gate)));
        r.gate.close("the coordinator rejected this worker's token");
        let err = token_req(&r.gate).err().expect("closed");
        assert!(matches!(err, GateError::Closed(_)), "{err:?}");
        assert!(err.to_string().starts_with("stopping: "), "{err}");
        assert_eq!(kinds(&r.server), ["hello", "token"]);
    }

    #[test]
    fn rp8_d_a_refused_gate_never_echoes_a_password_or_the_secret() {
        let secret = pair_secret();
        let opts = || GateOptions { clock: ManualClock::new(1.0).clock(), resolve: None, recheck_wait: None };
        let err = Gate::new("http://someone:hunter2@192.0.2.10:8787", &secret, Link::product(), opts()).err().expect("userinfo is refused");
        assert!(!err.contains("hunter2") && !err.contains("someone"), "{err}");
        let err = Gate::new("http://192.0.2.10:8787", &secret[..40], Link::product(), opts()).err().expect("a short secret is refused");
        assert_eq!(err, "pair_secret is malformed");
        let gate = Gate::new("http://192.0.2.10:8787", &secret, Link::product(), opts()).unwrap();
        let shown = format!("{gate:?}");
        assert!(shown.contains(PAIR_ID) && !shown.contains(&secret[33..]), "{shown}");

        // 2라운드 MED 1 — 주소 둘레의 공백 · 줄바꿈 · 비밀번호 속 `/` 가 있어도 오류 글은 주소를 되풀이하지 않는다
        for server in [
            " http://someone:hunter2@192.0.2.10:8787",
            "http://someone:hunter2@192.0.2.10:8787\n",
            "\t http://someone:hunter2@192.0.2.10:8787 \r\n",
            "http://someone:hunter2@192.0.2.10:99999",
            "https://someone:hunter2@192.0.2.10:8787",
            "http://al:hun/ter2@192.0.2.10:8787",
            "  http://al:hun/ter2@192.0.2.10:8787\n",
            "http://al:hunter2@[::1:8787",
        ] {
            let err = Gate::new(server, &secret, Link::product(), opts()).err().unwrap_or_else(|| panic!("{server:?} is refused"));
            for part in ["hunter2", "hun/ter2", "someone", "al:hun", "192.0.2"] {
                assert!(!err.contains(part), "{server:?} -> {err}");
            }
            assert!(err.starts_with("the server address "), "{server:?} -> {err}");
        }

        // MED 2 — 비밀번호에 `/` 가 있는 주소는 hello 의 `dialed`(문장 · 상태 파일에 실린다)에도 남지 않는다
        let k = pairing::Secret::new(machine_k().to_vec());
        for server in ["http://alice:pa/ss@192.0.2.10:8787", " http://alice:pa/ss@192.0.2.10:8787\n", "http://alice:pa?ss@192.0.2.10:8787"] {
            let h = pair_hello(&Link::product(), server, PAIR_ID, &k, Duration::from_secs(1));
            assert_eq!(h.verdict, HelloVerdict::Other, "{server:?}");
            let sentence = GateError::Unverified(h.clone()).to_string();
            for shown in [h.dialed.clone(), format!("{h:?}"), sentence] {
                for part in ["pa/ss", "pa?ss", "alice"] {
                    assert!(!shown.contains(part), "{server:?} -> {shown}");
                }
            }
            assert!(h.dialed.contains("***@192.0.2.10:8787"), "{}", h.dialed);
        }

        // 다른 곳으로 가는 토큰 요청의 거절 — 글에도 Debug 에도 비밀번호가 없다
        let err = gate.ensure(Some("http://alice:pa/ss@192.0.2.99:8787")).err().expect("another server is refused");
        assert!(matches!(err, GateError::Elsewhere { .. }), "{err:?}");
        for shown in [err.to_string(), format!("{err:?}")] {
            assert!(!shown.contains("pa/ss") && !shown.contains("alice"), "{shown}");
        }
    }

    #[test]
    fn rp9_two_hellos_carry_different_lowercase_hex_nonces() {
        let r = rig(|_| Reply::Status(503), ok_token, 0);
        r.gate.hello();
        r.gate.hello();
        let seen = r.server.requests();
        let nonces: Vec<String> = seen.iter().map(|s| body_doc(s).get("nonce").and_then(js::Value::as_str).unwrap().to_string()).collect();
        assert_eq!(nonces.len(), 2);
        assert_ne!(nonces[0], nonces[1]);
        for n in &nonces {
            assert!(pairing::is_hex64(n), "{n}");
        }
    }

    /// 손으로 시계를 1초씩 밀며 `ensure` 를 부르고 hello 가 나간 때를 모은다
    fn hello_times(r: &Rig, want: usize) -> Vec<f64> {
        let mut times = Vec::new();
        let mut seen = 0;
        for _ in 0..2000 {
            let _ = r.gate.ensure(None);
            let n = hello_count(&r.server);
            if n > seen {
                times.push(r.clock.now());
                seen = n;
                if times.len() == want {
                    break;
                }
            }
            r.clock.advance(1.0);
        }
        times
    }

    #[test]
    fn rp10_hello_waits_5_10_20_40_60_60_seconds() {
        let r = rig(|_| Reply::Status(503), ok_token, 0);
        let times = hello_times(&r, 7);
        let gaps: Vec<f64> = times.windows(2).map(|w| w[1] - w[0]).collect();
        assert_eq!(gaps, [5.0, 10.0, 20.0, 40.0, 60.0, 60.0]);
    }

    #[test]
    fn rp11_a_passed_hello_puts_the_wait_back_to_5_seconds() {
        let r = rig(|n| if n == 3 { Reply::Good } else { Reply::Status(503) }, ok_token, 0);
        let first = hello_times(&r, 4);
        assert_eq!(first.len(), 4, "three failures and a pass");
        assert!(r.gate.ensure(None).is_ok());
        r.gate.invalidate();
        let after = hello_times(&r, 2);
        assert_eq!(after.len(), 2);
        assert_eq!(after[1] - after[0], 5.0);
    }

    #[test]
    fn rp12_a_verified_ip_url_is_asked_again_at_600_seconds_not_599() {
        let r = rig(|_| Reply::Good, ok_token, 0);
        let t0 = r.clock.now();
        assert!(sent(token_req(&r.gate)));
        r.clock.advance(599.0);
        assert!(sent(token_req(&r.gate)));
        r.clock.advance(1.0);
        assert_eq!(r.clock.now() - t0, 600.0);
        assert!(sent(token_req(&r.gate)));
        assert_eq!(kinds(&r.server), ["hello", "token", "token", "hello", "token"]);
    }

    #[test]
    fn rp13_a_changed_address_set_makes_the_next_token_request_start_with_a_hello() {
        let hellos = Arc::new(AtomicUsize::new(0));
        let h2 = hellos.clone();
        let server = start_threaded(move |seen, _| {
            if is_hello(seen) {
                h2.fetch_add(1, Ordering::SeqCst);
                Some(hello_answer(seen, Reply::Good))
            } else {
                Some(json(200, "{}"))
            }
        });
        let url = format!("http://localhost:{}", server.port);
        let addresses = Arc::new(Mutex::new(vec!["192.0.2.1".to_string()]));
        let a2 = addresses.clone();
        let wheel = Wheel::new();
        let clock = ManualClock::new(1000.0);
        let opts = GateOptions {
            clock: clock.clock(),
            resolve: Some(Arc::new(move |_host: &str| Ok(a2.lock().unwrap().clone()))),
            recheck_wait: Some(wheel.wait_fn()),
        };
        let gate = Gate::new(&url, &pair_secret(), Link::product(), opts).expect("a gate");
        assert!(sent(token_req(&gate)));
        wheel.wait_arrivals(1); // 첫 풀이가 그때의 집합을 쟀다
        *addresses.lock().unwrap() = vec!["192.0.2.2".to_string()];
        wheel.release();
        wheel.wait_arrivals(2); // 30초 바퀴가 바뀜을 봤다
        assert!(sent(token_req(&gate)));
        let seen = server.requests();
        let kinds: Vec<&str> = seen.iter().map(|s| if is_hello(s) { "hello" } else { "token" }).collect();
        assert_eq!(kinds, ["hello", "token", "hello", "token"]);
        gate.stop();
        wheel.stop();
    }

    #[test]
    fn rp14_an_ip_url_never_resolves_a_name() {
        let calls = Arc::new(AtomicUsize::new(0));
        let c2 = calls.clone();
        let server = start_threaded(move |seen, _| if is_hello(seen) { Some(hello_answer(seen, Reply::Good)) } else { Some(json(200, "{}")) });
        let map = AddressMap::new();
        map.add(&format!("192.0.2.10:{}", server.port), format!("127.0.0.1:{}", server.port).parse().unwrap());
        let clock = ManualClock::new(1000.0);
        let opts = GateOptions {
            clock: clock.clock(),
            resolve: Some(Arc::new(move |_host: &str| {
                c2.fetch_add(1, Ordering::SeqCst);
                Ok(Vec::new())
            })),
            recheck_wait: None,
        };
        let gate = Gate::new(&format!("http://192.0.2.10:{}", server.port), &pair_secret(), Link::new(map.connect_fn()), opts).unwrap();
        assert!(sent(token_req(&gate)));
        clock.advance(300.0);
        assert!(sent(token_req(&gate)));
        assert_eq!(calls.load(Ordering::SeqCst), 0);
        assert!(!gate.rechecking());
    }

    #[test]
    fn rp15_a_failed_connection_makes_the_next_token_request_start_with_a_hello() {
        let r = rig(|_| Reply::Good, |_, n| if n == 0 { Some(b"this is not http\r\n\r\n".to_vec()) } else { Some(json(200, "{}")) }, 0);
        let err = token_req(&r.gate).err().expect("the first token request fails");
        assert!(matches!(err, GateError::Unreachable(_)), "{err:?}");
        assert!(sent(token_req(&r.gate)));
        assert_eq!(kinds(&r.server), ["hello", "token", "hello", "token"]);
    }

    /// 머리 줄을 0.2초마다 하나씩 끝없이 흘리는 서버
    fn dribbling_server() -> u16 {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        std::thread::spawn(move || {
            for conn in listener.incoming() {
                let Ok(mut conn) = conn else { break };
                std::thread::spawn(move || {
                    let mut buf = [0u8; 1024];
                    let _ = conn.read(&mut buf);
                    let _ = conn.write_all(b"HTTP/1.1 200 OK\r\n");
                    loop {
                        std::thread::sleep(Duration::from_millis(200));
                        if conn.write_all(b"X-Drip: 1\r\n").is_err() {
                            break;
                        }
                    }
                });
            }
        });
        port
    }

    #[test]
    fn rp16_a_hello_answered_one_header_line_at_a_time_ends_at_the_whole_deadline() {
        let port = dribbling_server();
        let url = format!("http://127.0.0.1:{port}");
        let (tx, rx) = std::sync::mpsc::channel();
        let started = Instant::now();
        std::thread::spawn(move || {
            let secret = pairing::Secret::new(machine_k().to_vec());
            let h = pair_hello(&Link::product(), &url, PAIR_ID, &secret, Duration::from_secs(1));
            let _ = tx.send((h, started.elapsed()));
        });
        let (h, took) = rx.recv_timeout(Duration::from_secs(6)).expect("the hello never ended");
        assert_eq!((h.verdict, h.status), (HelloVerdict::Unavailable, 0));
        assert!(took >= Duration::from_millis(900) && took < Duration::from_secs(2), "{took:?}");
    }

    #[test]
    fn rp17_a_hello_body_without_a_length_is_read_to_4097_bytes_and_no_further() {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        std::thread::spawn(move || {
            for conn in listener.incoming() {
                let Ok(mut conn) = conn else { break };
                std::thread::spawn(move || {
                    let mut buf = [0u8; 1024];
                    let _ = conn.read(&mut buf);
                    let _ = conn.write_all(b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n");
                    let chunk = vec![b'a'; 16 * 1024];
                    for _ in 0..64 {
                        if conn.write_all(&chunk).is_err() {
                            return;
                        }
                    }
                });
            }
        });
        let secret = pairing::Secret::new(machine_k().to_vec());
        let (h, body_read) = pair_hello_stats(&Link::product(), &format!("http://127.0.0.1:{port}"), PAIR_ID, &secret, Duration::from_secs(5));
        assert_eq!(h.verdict, HelloVerdict::Other);
        assert!(body_read <= 4097, "read {body_read} bytes of the body");
        assert!(body_read >= 4097, "stopped early: {body_read}");
    }

    #[test]
    fn rp18_eight_threads_on_an_unverified_gate_make_one_hello() {
        let r = rig(|_| Reply::Good, ok_token, 300);
        let barrier = Arc::new(Barrier::new(8));
        let handles: Vec<_> = (0..8)
            .map(|_| {
                let (gate, barrier) = (r.gate.clone(), barrier.clone());
                std::thread::spawn(move || {
                    barrier.wait();
                    token_req(&gate).is_ok()
                })
            })
            .collect();
        let oks = handles.into_iter().map(|h| h.join().unwrap()).filter(|ok| *ok).count();
        assert_eq!(oks, 8);
        assert_eq!(hello_count(&r.server), 1);
    }
}
