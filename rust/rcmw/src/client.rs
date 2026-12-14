//! 워커가 서버에 말하는 쪽(Python `client.WorkerClient` 의 짝, M5u 결정 385 · 387 · 374).
//!
//! 와이어는 프로토콜 2 그대로다: 같은 경로 · 같은 헤더 이름 · 같은 JSON 키와 순서(골든
//! `tests/golden/worker/` 가 잠근다). 더하는 것은 Rust 만 보내는 등록 키 `worker_impl` 하나다(Q9 (a)).
//! JSON 본문은 Python `json.dumps(body)` 와 같은 바이트다(`", "` · `": "`, `ensure_ascii`, 넣은 순서).
//!
//! 오류는 Python `ClientError` 와 같은 꼴이다: 닿지 않으면 상태 0 과 `cannot reach <server>: <이유>`,
//! 서버가 거절하면 그 상태와 본문의 `error`(없으면 `HTTP <code>`), 2xx 인데 JSON 이 아니면 502.
//! 다른 것은 3xx 하나다 — Python 은 따르지만 rcmw 는 따르지 않고 그 상태로 오류를 낸다(Q11 (a) +
//! (a1)). 부르는 쪽은 5xx 처럼 물러서고 1분에 한 번 [`redirect_line`] 을 쓴다.

use std::sync::Arc;
use std::sync::atomic::{AtomicBool, AtomicU32, Ordering};
use std::time::Duration;

use crate::gate::{Gate, GateError, TokenRequest};
use crate::http::{self, Base, Body, Request};
use crate::outbox::json::{self, Value};

/// 요청 하나의 기한(Python `WORKER_REQUEST_TIMEOUT_SECONDS`)
pub const REQUEST_TIMEOUT: Duration = Duration::from_secs(15);
/// 로그 POST 의 기한
pub const LOG_TIMEOUT: Duration = Duration::from_secs(60);
/// 산출물 PUT 의 기한
pub const ARTIFACTS_TIMEOUT: Duration = Duration::from_secs(300);
/// 워커가 서버에서 받는 manifest 답의 상한(Python `MAX_MANIFEST_ANSWER`, M11) — 서버가 manifest 를
/// 검사하는 한도(항목 20만 개)보다 넉넉하다. 넘으면 읽기를 멈추고 502 로 본다
pub const MAX_MANIFEST_ANSWER: u64 = 64 * 1024 * 1024;
/// `tree_cache_max_bytes` 의 기본값(4 GiB) — 앞단이 넘긴 설정이 이 값을 고쳐 준다(`0` 은 끔)
pub const TREE_CACHE_DEFAULT_BYTES: u64 = 4 * 1024 * 1024 * 1024;

/// 관문(짝지은 워커)이 이 오류에 붙인 것 — 짝짓지 않은 워커는 늘 기본값이다
#[derive(Debug, Clone, PartialEq, Default)]
pub struct PairNote {
    /// 401 · 403 · 409 의 `pair_reject_mac` 이 이 요청의 nonce 와 보낸 본문으로 맞나
    pub reject_verified: Option<bool>,
    /// 토큰이 나가지 않은 까닭(관문이 막았다)
    pub stop: Option<GateStop>,
}

/// 관문이 토큰 요청을 막은 까닭 — Python `PairClosed` · `PairUnverified` 에 해당한다
#[derive(Debug, Clone, Copy, PartialEq)]
pub enum GateStop {
    /// 끝내는 중
    Closed,
    /// 서버를 확인하지 못했다(J2 ~ J5). `refused_hello` 가 참이면 421 · 거절이 아니라 답이 없던 것
    Unverified,
    /// 다른 서버로 가는 요청
    Elsewhere,
}

#[derive(Debug, Clone, PartialEq)]
pub struct ClientError {
    /// 0 은 닿지 않음
    pub status: u16,
    pub message: String,
    /// 오류 본문(객체가 아니면 빈 객체)
    pub body: Value,
    pub pair: PairNote,
}

impl ClientError {
    pub fn plain(status: u16, message: impl Into<String>, body: Value) -> ClientError {
        ClientError { status, message: message.into(), body, pair: PairNote::default() }
    }
    pub fn is_gate_closed(&self) -> bool {
        self.pair.stop == Some(GateStop::Closed)
    }
    pub fn is_unverified(&self) -> bool {
        self.pair.stop == Some(GateStop::Unverified)
    }
    pub fn code(&self) -> Option<&str> {
        self.body.get("code").and_then(Value::as_str)
    }
    pub fn is_redirect(&self) -> bool {
        (300..400).contains(&self.status)
    }
}

/// 3xx 를 받았을 때 1분에 한 번 쓰는 줄(§4.7)
pub fn redirect_line(status: u16) -> String {
    format!("server answered {status} — rcmw does not follow redirects; set server to the final URL")
}

/// 교체 중의 503 `{"code": "handing_over"}` — 기동 요청이 연결 실패처럼 기다려야 하는 답(M9 PR2,
/// Python `client.waits_for_handover`). 그 밖의 상태는 지금처럼 종료 2 다
pub fn waits_for_handover(e: &ClientError) -> bool {
    e.status == 503 && e.code() == Some("handing_over")
}

/// 서버 주소로 쓸 수 있는 글인가 — rcmw 는 TLS 가 없으니 `http://` 만이다. 호스트 있음 · 사용자 정보 ·
/// 질의 · 조각 없음 · 공백과 제어 문자 없음 · 포트가 읽힘(Python `client._server_url_ok` 의 짝)
pub fn server_url_ok(url: &str) -> bool {
    if url.is_empty() || url.len() > 2048 || !url.is_ascii() || url.chars().any(|c| c.is_whitespace() || c.is_control()) {
        return false;
    }
    let Some(rest) = url.strip_prefix("http://") else { return false };
    if rest.contains(['?', '#']) {
        return false;
    }
    let authority = rest.split('/').next().unwrap_or("");
    if authority.is_empty() || authority.contains('@') {
        return false;
    }
    let (host, port) = if let Some(v6) = authority.strip_prefix('[') {
        let Some((host, after)) = v6.split_once(']') else { return false };
        if !after.is_empty() && !after.starts_with(':') {
            return false;
        }
        (host, after.strip_prefix(':'))
    } else {
        match authority.rsplit_once(':') {
            Some((host, port)) => (host, Some(port)),
            None => (authority, None),
        }
    };
    if host.is_empty() {
        return false;
    }
    port.is_none_or(|p| !p.is_empty() && p.bytes().all(|b| b.is_ascii_digit()) && p.parse::<u16>().is_ok_and(|n| n != 0))
}

/// 503 `handed_over` 의 `to_url`(끝의 `/` 뗀 것). 알림이 아니거나 주소를 믿을 수 없으면 None(Python
/// `client.moved_target`). rcmw 는 짝짓기를 하지 않아 알림을 믿는다 — 그래서 주소 검사가 더 중요하다
pub fn moved_target(e: &ClientError) -> Option<String> {
    if e.status != 503 || e.code() != Some("handed_over") {
        return None;
    }
    let url = e.body.get("to_url").and_then(Value::as_str)?;
    server_url_ok(url).then(|| url.trim_end_matches('/').to_string()) // mutcheck: rs-m9-moved-url-unchecked
}

/// 주소가 이 컴퓨터 자신인가(`127.x` · `::1` · `localhost`) — 고정 루프백 주소는 다시 찾지 않는다(M13 PR3)
pub fn is_loopback(url: &str) -> bool {
    let Ok(base) = Base::parse(url) else { return false };
    let host = base.host.trim_start_matches('[').trim_end_matches(']').to_ascii_lowercase();
    host == "localhost" || host.parse::<std::net::IpAddr>().is_ok_and(|ip| ip.is_loopback()) // mutcheck: rs-loopback-fixed-address-discovers
}

/// 같은 서버 주소인가 — 끝의 `/` · 대소문자 · 기본 포트를 무시한다(Python `client.same_server`)
pub fn same_server(a: &str, b: &str) -> bool {
    fn key(u: &str) -> String {
        let u = u.trim().trim_end_matches('/').to_ascii_lowercase();
        let rest = u.strip_prefix("http://").unwrap_or(&u).to_string();
        let (authority, path) = match rest.split_once('/') {
            Some((a, p)) => (a.to_string(), format!("/{p}")),
            None => (rest, String::new()),
        };
        let has_port = authority.rsplit_once(':').is_some_and(|(_, p)| !p.is_empty() && p.bytes().all(|b| b.is_ascii_digit()));
        if has_port { format!("{authority}{path}") } else { format!("{authority}:80{path}") }
    }
    key(a) == key(b)
}

/// Python `json.dumps(value)` 와 같은 글(넣은 순서 그대로)
pub fn dumps(value: &Value) -> String {
    let mut out = String::new();
    write_ordered(&mut out, value);
    out
}

fn write_ordered(out: &mut String, value: &Value) {
    match value {
        Value::Array(items) => {
            out.push('[');
            for (i, item) in items.iter().enumerate() {
                if i > 0 {
                    out.push_str(", ");
                }
                write_ordered(out, item);
            }
            out.push(']');
        }
        Value::Object(items) => {
            out.push('{');
            for (i, (k, v)) in items.iter().enumerate() {
                if i > 0 {
                    out.push_str(", ");
                }
                // 문자열 하나의 글은 정렬과 무관하다 — 같은 이스케이프 규칙을 빌린다
                out.push_str(&json::dumps_sorted(&Value::Str(k.clone())));
                out.push_str(": ");
                write_ordered(out, v);
            }
            out.push('}');
        }
        other => out.push_str(&json::dumps_sorted(other)),
    }
}

/// 32자 소문자 hex — `secrets.token_hex(16)` 처럼 운영체제의 CSPRNG 에서
pub fn session_id() -> String {
    let mut buf = [0u8; 16];
    fill_random(&mut buf);
    buf.iter().map(|b| format!("{b:02x}")).collect()
}

fn fill_random(buf: &mut [u8]) {
    use std::io::Read;
    // getentropy(2) 는 macOS · Linux(glibc 2.25+) 둘 다 있다. 실패하면 /dev/urandom
    // SAFETY: buf 는 256 바이트 이하의 쓸 수 있는 메모리다
    if unsafe { libc::getentropy(buf.as_mut_ptr().cast(), buf.len()) } == 0 {
        return;
    }
    let mut f = std::fs::File::open("/dev/urandom").expect("no CSPRNG on this machine");
    f.read_exact(buf).expect("cannot read /dev/urandom");
}

/// `urllib.parse.quote(value, safe="")`
fn quote(value: &str) -> String {
    value
        .bytes()
        .map(|b| match b {
            b'A'..=b'Z' | b'a'..=b'z' | b'0'..=b'9' | b'_' | b'.' | b'-' | b'~' => (b as char).to_string(),
            _ => format!("%{b:02X}"),
        })
        .collect()
}

pub struct WorkerClient {
    pub base: Base,
    pub server: String,
    token: String,
    pub session_id: String,
    pub timeout: Duration,
    /// 있으면 `/worker/spec?pool=<인코딩>`(M5t-c §4.5)
    pub pool: Option<String>,
    /// 서버가 마지막 등록 응답에서 `tree_blobs: true` 라고 했나(M11 §4.6). 재등록마다 다시 읽는다
    tree_blobs: AtomicBool,
    /// 파일 캐시의 한도(M11 §4.7). `0` 은 끔
    pub tree_cache_max_bytes: u64,
    /// 짝지은 워커의 신원 관문(M13). 있으면 모든 토큰 요청이 이 관문을 지난다
    pub gate: Option<Arc<Gate>>,
    /// 서버에 닿지 못한 요청이 이어서 몇 번인가(M13 PR3, §4.7) — 어떤 답이든(거절 포함) 오면 0 이다.
    /// 세션이 다른 복사본(`with_session`)과 하나를 나눠 쓴다
    lost: Arc<AtomicU32>,
    /// 끊는 중이다(M13 PR4, §4.8) — 토큰이 든 요청은 하나도 나가지 않는다. 세션이 다른 복사본과 나눠 쓴다
    closed: Arc<AtomicBool>,
}

fn empty() -> Value {
    Value::Object(Vec::new())
}

impl WorkerClient {
    pub fn new(server: &str, token: &str) -> Result<WorkerClient, String> {
        let base = Base::parse(server)?;
        Ok(WorkerClient {
            server: base.url.clone(),
            base,
            token: token.to_string(),
            session_id: session_id(),
            timeout: REQUEST_TIMEOUT,
            pool: None,
            tree_blobs: AtomicBool::new(false),
            tree_cache_max_bytes: TREE_CACHE_DEFAULT_BYTES,
            gate: None,
            lost: Arc::new(AtomicU32::new(0)),
            closed: Arc::new(AtomicBool::new(false)),
        })
    }

    /// 이 클라이언트의 토큰 요청을 관문 뒤로 보낸다(짝지은 워커)
    pub fn with_gate(mut self, gate: Arc<Gate>) -> WorkerClient {
        self.gate = Some(gate);
        self
    }

    /// 같은 서버 · 토큰, 다른 세션 id(죽은 세션 D 의 큐 · 재확인 — Python `copy.copy(client)`)
    pub fn with_session(&self, session_id: &str) -> WorkerClient {
        WorkerClient {
            base: self.base.clone(),
            server: self.server.clone(),
            token: self.token.clone(),
            session_id: session_id.to_string(),
            timeout: self.timeout,
            pool: self.pool.clone(),
            tree_blobs: AtomicBool::new(self.tree_blobs()),
            tree_cache_max_bytes: self.tree_cache_max_bytes,
            gate: self.gate.clone(),
            lost: self.lost.clone(),
            closed: self.closed.clone(),
        }
    }

    /// 끊는 중 — 이 뒤로 토큰 요청은 보내지 않는다(관문이 닫힌 것과 같은 오류가 난다)
    pub fn close_token(&self) {
        self.closed.store(true, Ordering::SeqCst);
    }

    pub fn token_closed(&self) -> bool {
        self.closed.load(Ordering::SeqCst)
    }

    /// 지금 붙은 서버(관문이 있으면 관문이 옮긴 곳). 로그와 오류 글에 쓴다
    pub fn server_now(&self) -> String {
        match &self.gate {
            Some(g) => g.server(),
            None => self.server.clone(),
        }
    }

    /// 서버에 닿지 못한 요청의 이어진 횟수
    pub fn lost_streak(&self) -> u32 {
        self.lost.load(Ordering::SeqCst)
    }

    /// 새 서버로 옮겼거나 다시 찾았다 — 센 것을 비운다
    pub fn reset_lost(&self) {
        self.lost.store(0, Ordering::SeqCst);
    }

    fn note_reach(&self, reached: bool) {
        if reached {
            self.lost.store(0, Ordering::SeqCst); // mutcheck: rs-lost-streak-never-reset
        } else {
            self.lost.fetch_add(1, Ordering::SeqCst);
        }
    }

    /// 서버가 manifest 와 모자란 blob 만 받는 길을 낸다고 마지막 등록에서 말했나
    pub fn tree_blobs(&self) -> bool {
        self.tree_blobs.load(Ordering::Relaxed)
    }

    pub fn spec_path(&self) -> String {
        match &self.pool {
            Some(p) => format!("/worker/spec?pool={}", quote(p)),
            None => String::from("/worker/spec"),
        }
    }

    fn headers(&self, accept: &str) -> Vec<(String, String)> {
        let mut out = vec![
            ("Accept-Encoding".into(), "identity".into()),
            ("User-Agent".into(), format!("rcm/{}", crate::VERSION)),
            ("Accept".into(), accept.into()),
        ];
        // 관문이 있으면 토큰은 관문이 싣는다(hello 가 통과한 뒤에만, 요청마다 nonce 와 함께)
        if self.gate.is_none() {
            out.push(("Authorization".into(), format!("Bearer {}", self.token))); // mutcheck: rs-gated-token-bypasses-gate
        }
        out
    }

    /// 요청 하나를 보낸다. 관문이 있으면 관문을 지나고(확인 전에는 토큰이 나가지 않는다) 거절 답에
    /// 검증 결과를 단다. 닿지 않거나 관문이 막으면 상태 0 의 오류다
    fn exchange<'r>(&'r self, req: Request<'r>, sink: Option<&mut dyn std::io::Write>) -> Result<(http::Response, PairNote), ClientError> {
        if self.token_closed() { // mutcheck: rs-leave-keeps-sending-the-token
            let pair = PairNote { reject_verified: None, stop: Some(GateStop::Closed) };
            let message = String::from("this computer is leaving its coordinator — no request carries the token");
            return Err(ClientError { status: 0, message, body: empty(), pair });
        }
        let Some(gate) = &self.gate else {
            return match http::send(&self.base, req, sink) {
                Ok(r) => {
                    self.note_reach(true);
                    Ok((r, PairNote::default()))
                }
                Err(e) => {
                    self.note_reach(false);
                    Err(self.unreachable(&e))
                }
            };
        };
        let headers: Vec<(String, String)> = req.headers.into_iter().filter(|(k, _)| !k.eq_ignore_ascii_case("authorization")).collect();
        let tr = TokenRequest { method: req.method, path: req.path, token: &self.token, headers, body: req.body, timeout: req.timeout };
        match gate.request_with(tr, sink) {
            Ok(a) => {
                self.note_reach(true);
                let note = PairNote { reject_verified: a.reject_verified, stop: None };
                Ok((http::Response { status: a.status, headers: a.headers, body: a.body, body_len: a.body_len }, note))
            }
            Err(e) => {
                let stop = match &e {
                    GateError::Closed(_) => Some(GateStop::Closed),
                    GateError::Unverified(_) => Some(GateStop::Unverified),
                    GateError::Elsewhere { .. } => Some(GateStop::Elsewhere),
                    GateError::Unreachable(_) | GateError::Moved => None,
                };
                match &e {
                    GateError::Unreachable(_) => self.note_reach(false), // mutcheck: rs-moved-request-counts-as-lost
                    GateError::Unverified(h) => self.note_reach(h.status != 0), // 상태 0 은 답이 없었다 — 그 밖은 위장 서버도 답한 것이다
                    _ => {}
                }
                Err(ClientError { status: 0, message: e.to_string(), body: empty(), pair: PairNote { reject_verified: None, stop } })
            }
        }
    }

    pub fn session_header(&self) -> (String, String) {
        ("X-RCM-Worker-Session".into(), self.session_id.clone())
    }

    /// 요청 하나 — 답을 `ClientError` 규칙으로 읽는다. 2xx 면 본문 바이트(204 · 빈 본문은 None)
    pub fn request<'r>(&'r self, req: Request<'r>, sink: Option<&mut dyn std::io::Write>) -> Result<Option<Vec<u8>>, ClientError> {
        let (resp, note) = self.exchange(req, sink)?;
        let status = resp.status;
        if (200..300).contains(&status) {
            if status == 204 || (resp.body.is_empty() && resp.body_len == 0) {
                return Ok(None);
            }
            return Ok(Some(resp.body));
        }
        Err(Self::refusal(&resp, note))
    }

    fn json_answer(raw: Option<Vec<u8>>, status_hint: u16) -> Result<Option<Value>, ClientError> {
        let Some(raw) = raw else { return Ok(None) };
        match std::str::from_utf8(&raw).ok().and_then(json::parse) {
            Some(v) => Ok(Some(v)),
            None => Err(ClientError::plain(502, format!("HTTP {status_hint} with an answer that is not JSON"), empty(),)),
        }
    }

    /// `POST <path>` 에 JSON — 세션 id 를 맨 앞에 싣는다(Python `_post`). 204 · 빈 본문은 None
    pub fn post(&self, path: &str, body: Vec<(&str, Value)>, timeout: Duration) -> Result<Option<Value>, ClientError> {
        let mut items = vec![("worker_session_id", Value::Str(self.session_id.clone()))];
        items.extend(body);
        let text = dumps(&json::object(items));
        let mut headers = self.headers("application/json");
        headers.push(("Content-Type".into(), "application/json".into()));
        let req = Request { method: "POST", path, headers, body: Body::Bytes(text.as_bytes()), timeout };
        Self::json_answer(self.request(req, None)?, 200)
    }

    /// `GET <path>` 의 JSON(세션 없음 — `/worker/spec` · `/api/whoami`)
    pub fn get(&self, path: &str) -> Result<Option<Value>, ClientError> {
        let req = Request {
            method: "GET",
            path,
            headers: self.headers("application/json"),
            body: Body::Empty,
            timeout: self.timeout,
        };
        Self::json_answer(self.request(req, None)?, 200)
    }

    #[allow(clippy::too_many_arguments)]
    pub fn register(
        &self,
        pool: &str,
        lanes: u32,
        host_name: Option<&str>,
        version: &str,
        host: Option<Value>,
        previous_sessions: &[String],
        unverified_sessions: &[String],
    ) -> Result<Value, ClientError> {
        let list = |v: &[String]| Value::Array(v.iter().map(|s| Value::Str(s.clone())).collect());
        let mut body = vec![
            ("pool", Value::Str(pool.into())),
            ("lanes", Value::Int(i128::from(lanes))),
            ("host_name", json::opt_str(host_name)),
            ("version", Value::Str(version.into())),
            ("worker_protocol", Value::Int(2)),
            ("previous_sessions", list(previous_sessions)),
            ("unverified_sessions", list(unverified_sessions)),
        ];
        if let Some(h) = host {
            body.push(("host", h));
        }
        // 짝지은 워커: 등록마다 새 hello 를 하고 그 챌린지로 증명한다(M5t-c §4.2). J1 이 아니면 토큰은
        // 나가지 않는다 — 부르는 쪽이 hello 물러섬만큼 기다렸다 다시 한다
        if let Some(gate) = &self.gate {
            let h = gate.hello();
            let challenge = h.challenge.clone().filter(|_| h.verdict == crate::pairing::HelloVerdict::Ok);
            let Some(challenge) = challenge else {
                return Err(ClientError {
                    status: 0,
                    message: GateError::Unverified(h).to_string(),
                    body: empty(),
                    pair: PairNote { reject_verified: None, stop: Some(GateStop::Unverified) },
                });
            };
            let (c, mac) = gate.register_proof(&challenge, &self.session_id);
            body.push(("pair_proof", json::object(vec![("challenge", Value::Str(c)), ("mac", Value::Str(mac))]))); // mutcheck: rs-register-without-proof
        }
        // Rust 만 보내는 구현 표식(Q9 (a), 결정 374). 옛 서버는 모르는 키를 버린다
        body.push(("worker_impl", Value::Str("rust".into())));
        let out = self.post("/worker/register", body, self.timeout)?.unwrap_or_else(empty);
        // 재등록마다 다시 읽는다 — 서버가 옛 판으로 바뀌면 다음 잡부터 `/tree` 다(M11 §4.7)
        self.tree_blobs.store(out.get("tree_blobs") == Some(&Value::Bool(true)), Ordering::Relaxed);
        Ok(out)
    }

    /// `GET /worker/spec`(Python `spec`) — 빈 본문은 빈 객체
    pub fn spec(&self) -> Result<Value, ClientError> {
        Ok(self.get(&self.spec_path())?.unwrap_or_else(empty))
    }

    pub fn health(&self) -> Result<Value, ClientError> {
        Ok(self.get("/api/health")?.unwrap_or_else(empty))
    }

    pub fn whoami(&self) -> Result<Value, ClientError> {
        Ok(self.get("/api/whoami")?.unwrap_or_else(empty))
    }

    /// `seq` · `claims_settled` 는 목록을 찍은 순간의 값이다(M5t-b 결정 339-a)
    pub fn heartbeat(&self, jobs: &[u64], host_sample: Option<Value>, seq: u64, claims_settled: u64) -> Result<Value, ClientError> {
        self.heartbeat_with(jobs, host_sample, seq, claims_settled, None)
    }

    /// `heartbeat` 에 메인 교체의 대상일 때 러너의 진행(`handover`)을 싣는다(M13 PR5). 키는 맨 끝이다
    pub fn heartbeat_with(&self, jobs: &[u64], host_sample: Option<Value>, seq: u64, claims_settled: u64, handover: Option<Value>) -> Result<Value, ClientError> {
        let mut body = vec![
            ("jobs", Value::Array(jobs.iter().map(|j| Value::Int(i128::from(*j))).collect())),
            ("seq", Value::Int(i128::from(seq))),
            ("claims_settled", Value::Int(i128::from(claims_settled))),
        ];
        if let Some(h) = host_sample {
            body.push(("host_sample", h));
        }
        if let Some(h) = handover {
            body.push(("handover", h));
        }
        Ok(self.post("/worker/heartbeat", body, self.timeout)?.unwrap_or_else(empty))
    }

    /// 잡이 있으면 claim 응답, 없으면(204) None. 기한은 `timeout + wait + 5`(Python 과 같다)
    pub fn claim(&self, lane: u32, wait_seconds: u64, claim_seq: u64) -> Result<Option<Value>, ClientError> {
        let body = vec![
            ("lane", Value::Int(i128::from(lane))), // mutcheck: rs-golden-claim-key-order
            ("wait_seconds", Value::Int(i128::from(wait_seconds))),
            ("claim_seq", Value::Int(i128::from(claim_seq))),
        ];
        let timeout = self.timeout + Duration::from_secs(wait_seconds + 5);
        self.post("/worker/claim", body, timeout)
    }

    pub fn phase(&self, job_id: u64, phase: &str) -> Result<Option<Value>, ClientError> {
        self.post(&format!("/worker/jobs/{job_id}/phase"), vec![("phase", Value::Str(phase.into()))], self.timeout)
    }

    /// 로그 조각 하나(빈 본문은 오프셋 질의). 기한 60초
    pub fn log(&self, job_id: u64, data: &[u8], offset: u64) -> Result<Option<Value>, ClientError> {
        let path = format!("/worker/jobs/{job_id}/log");
        let mut headers = self.headers("application/json");
        headers.push(("Content-Type".into(), "application/octet-stream".into()));
        headers.push(self.session_header());
        headers.push(("X-RCM-Log-Offset".into(), offset.to_string()));
        let timeout = self.timeout.max(LOG_TIMEOUT);
        let req = Request { method: "POST", path: &path, headers, body: Body::Bytes(data), timeout };
        Self::json_answer(self.request(req, None)?, 200)
    }

    /// Python `finish` — 키 순서는 outcome · exit_code · log_bytes · group_gone · summary ·
    /// summary_code · summary_args · artifacts · finished_at(있는 것만). `extra` 의 순서는 보지 않는다
    pub fn finish(&self, job_id: u64, outcome: &str, exit_code: Value, summary: Value, extra: Vec<(&str, Value)>) -> Result<Option<Value>, ClientError> {
        let pick = |k: &str| extra.iter().find(|(n, _)| *n == k).map(|(_, v)| v.clone()).filter(|v| *v != Value::Null);
        let mut body = vec![("outcome", Value::Str(outcome.into())), ("exit_code", exit_code)];
        for key in ["log_bytes", "group_gone"] {
            if let Some(v) = pick(key) {
                body.push((key, v));
            }
        }
        if summary != Value::Null {
            body.push(("summary", summary));
        }
        if let Some(code) = pick("summary_code") {
            body.push(("summary_code", code));
            body.push(("summary_args", pick("summary_args").unwrap_or_else(empty)));
        }
        for key in ["artifacts", "finished_at"] {
            if let Some(v) = pick(key) {
                body.push((key, v));
            }
        }
        self.post(&format!("/worker/jobs/{job_id}/finish"), body, self.timeout)
    }

    /// `GET /worker/jobs/{id}/tree` 를 `dest` 에 흘려 받는다(`.part` → 바꾸기). 받은 바이트 수.
    /// `Content-Length` 와 다르면 상태 0 의 오류다(Python 과 같다 — 잘린 다운로드로 풀지 않는다)
    pub fn download_tree(&self, job_id: u64, dest: &std::path::Path) -> Result<u64, ClientError> {
        let path = format!("/worker/jobs/{job_id}/tree");
        let mut headers = self.headers("application/gzip");
        headers.push(self.session_header());
        if let Some(parent) = dest.parent() {
            std::fs::create_dir_all(parent).map_err(|e| self.unreachable(&e))?;
        }
        let mut part_name = dest.file_name().unwrap_or_default().to_os_string();
        part_name.push(".part");
        let part = dest.with_file_name(part_name);
        let mut file = std::fs::File::create(&part).map_err(|e| self.unreachable(&e))?;
        let timeout = self.timeout.max(LOG_TIMEOUT);
        let req = Request { method: "GET", path: &path, headers, body: Body::Empty, timeout };
        let sent = self.exchange(req, Some(&mut file));
        drop(file);
        let (resp, note) = match sent {
            Ok(r) => r,
            Err(e) => {
                let _ = std::fs::remove_file(&part);
                if let Some(text) = cut_short(&e) {
                    return Err(ClientError::plain(0, format!("snapshot download incomplete: {text}"), empty()));
                }
                return Err(e);
            }
        };
        if !(200..300).contains(&resp.status) {
            let _ = std::fs::remove_file(&part);
            return Err(Self::refusal(&resp, note));
        }
        std::fs::rename(&part, dest).map_err(|e| {
            let _ = std::fs::remove_file(&part);
            self.unreachable(&e)
        })?;
        Ok(resp.body_len)
    }

    /// `GET /worker/jobs/{id}/manifest` — 그 잡의 파일 목록 `{files, links}`(M11 §4.6). 세션은 헤더로
    /// 싣는다. 압축을 청하지 않는다(서버는 평문으로 답한다). 서버가 말한 크기를 믿지 않고
    /// `MAX_MANIFEST_ANSWER` 에서 읽기를 멈춘다 — 넘거나 JSON 이 아니면 502 이고 부르는 쪽이
    /// `GET …/tree` 로 되돌아간다. 잘린 본문은 상태 0(끊김)이다
    pub fn manifest(&self, job_id: u64) -> Result<Value, ClientError> {
        self.manifest_capped(job_id, MAX_MANIFEST_ANSWER as usize)
    }

    fn manifest_capped(&self, job_id: u64, cap: usize) -> Result<Value, ClientError> {
        let path = format!("/worker/jobs/{job_id}/manifest");
        let mut headers = self.headers("application/json");
        headers.push(self.session_header());
        let timeout = self.timeout.max(LOG_TIMEOUT);
        let req = Request { method: "GET", path: &path, headers, body: Body::Empty, timeout };
        let mut sink = CappedBuf { buf: Vec::new(), cap, over: false };
        let sent = self.exchange(req, Some(&mut sink));
        let (resp, note) = match sent {
            Ok(r) => r,
            Err(e) => {
                if sink.over {
                    return Err(ClientError::plain(502, "the manifest answer is too large", empty()));
                }
                if let Some(text) = cut_short(&e) {
                    return Err(ClientError::plain(0, format!("manifest download incomplete: {text}"), empty()));
                }
                return Err(e);
            }
        };
        if !(200..300).contains(&resp.status) {
            return Err(Self::refusal(&resp, note));
        }
        match std::str::from_utf8(&sink.buf).ok().and_then(json::parse) {
            Some(v) => Ok(v),
            None => Err(ClientError::plain(502, "the manifest answer is not JSON", empty())),
        }
    }

    /// `POST /worker/jobs/{id}/blobs` — 해시마다 내용을 멤버 이름 = 해시로 담은 tar.gz 를 `dest` 에 흘려
    /// 받는다(M11 §4.6). 본문은 `{"sha256": [...]}` 이고 세션은 헤더다(본문에 싣지 않는다). 서버가 말한
    /// `Content-Length` 도 믿지 않고 `max_bytes` 를 넘게 보내면 502 다. 잘린 본문은 상태 0(끊김)이다.
    /// 받은 바이트 수를 돌려주고, 오류에는 `dest` 를 남기지 않는다
    pub fn blobs(&self, job_id: u64, hashes: &[String], dest: &std::path::Path, max_bytes: u64) -> Result<u64, ClientError> {
        let path = format!("/worker/jobs/{job_id}/blobs");
        let list = Value::Array(hashes.iter().map(|h| Value::Str(h.clone())).collect());
        let text = dumps(&json::object(vec![("sha256", list)]));
        let mut headers = self.headers("application/gzip");
        headers.push(("Content-Type".into(), "application/json".into()));
        headers.push(self.session_header());
        if let Some(parent) = dest.parent() {
            std::fs::create_dir_all(parent).map_err(|e| self.unreachable(&e))?;
        }
        let file = std::fs::File::create(dest).map_err(|e| self.unreachable(&e))?;
        let mut sink = CappedFile { file, cap: max_bytes, seen: 0, over: false };
        let timeout = self.timeout.max(LOG_TIMEOUT);
        let req = Request { method: "POST", path: &path, headers, body: Body::Bytes(text.as_bytes()), timeout };
        let sent = self.exchange(req, Some(&mut sink));
        let over = sink.over;
        drop(sink);
        let (resp, note) = match sent {
            Ok(r) => r,
            Err(e) => {
                let _ = std::fs::remove_file(dest);
                if over {
                    return Err(ClientError::plain(502, "the blob answer is larger than the manifest allows", empty()));
                }
                if let Some(text) = cut_short(&e) {
                    return Err(ClientError::plain(0, format!("blob download incomplete: {text}"), empty()));
                }
                return Err(e);
            }
        };
        if !(200..300).contains(&resp.status) {
            let _ = std::fs::remove_file(dest);
            return Err(Self::refusal(&resp, note));
        }
        Ok(resp.body_len)
    }

    /// 2xx 가 아닌 답을 `ClientError` 로(3xx 는 따르지 않는다)
    fn refusal(resp: &http::Response, pair: PairNote) -> ClientError {
        if (300..400).contains(&resp.status) {
            return ClientError { pair, ..ClientError::plain(resp.status, redirect_line(resp.status), empty()) };
        }
        let parsed = std::str::from_utf8(&resp.body).ok().and_then(json::parse).filter(Value::is_object);
        let body = parsed.unwrap_or_else(empty);
        let message = match body.get("error").and_then(Value::as_str) {
            Some(m) if !m.is_empty() => m.to_string(),
            _ => format!("HTTP {}", resp.status),
        };
        ClientError { pair, ..ClientError::plain(resp.status, message, body) }
    }

    /// `PUT /worker/jobs/{id}/artifacts` — 모은 묶음을 흘려 올리고 영수증을 받는다(Python
    /// `upload_bundle`, M5e §6). 본문은 `Content-Length` 로 보내고 메모리에 올리지 않는다(RW12 (b)).
    /// 기한은 300초(Python `max(self.timeout, 300)`). 파일을 여는 것은 부르는 쪽이다 — 못 열면
    /// 네트워크 오류가 아니라 묶음이 없는 것이다(Python `_bundle_unreadable`). 읽는 쪽을 `Read` 로 받아
    /// 시험이 한 번에 읽는 크기를 센다(통째로 읽지 않음, RW12 (b))
    pub fn upload_bundle(&self, job_id: u64, file: &mut dyn std::io::Read, size: u64) -> Result<Value, ClientError> {
        let path = format!("/worker/jobs/{job_id}/artifacts");
        let mut headers = self.headers("application/json");
        headers.push(("Content-Type".into(), "application/x-tar".into()));
        headers.push(self.session_header());
        let timeout = self.timeout.max(ARTIFACTS_TIMEOUT);
        let req = Request { method: "PUT", path: &path, headers, body: Body::Stream(file, size), timeout }; // mutcheck: rs-bundle-put-read-whole
        Ok(Self::json_answer(self.request(req, None)?, 200)?.unwrap_or_else(empty))
    }

    fn unreachable(&self, e: &dyn std::fmt::Display) -> ClientError {
        ClientError::plain(0, format!("cannot reach {}: {e}", self.server), empty())
    }
}

/// 받는 도중 `Content-Length` 보다 일찍 끊긴 오류면 그 이유 글(`the answer ended before …`)
fn cut_short(e: &ClientError) -> Option<&str> {
    if e.status != 0 {
        return None;
    }
    e.message.find("the answer ended before its Content-Length").map(|at| &e.message[at..])
}

/// 상한까지만 담는 메모리 sink — 넘기면 쓰기를 오류로 거절하고 `over` 를 켠다(부르는 쪽이 502 로 읽는다)
struct CappedBuf {
    buf: Vec<u8>,
    cap: usize,
    over: bool,
}

impl std::io::Write for CappedBuf {
    fn write(&mut self, data: &[u8]) -> std::io::Result<usize> {
        if self.buf.len() + data.len() > self.cap {
            self.over = true;
            return Err(std::io::Error::other("the answer is too large"));
        }
        self.buf.extend_from_slice(data);
        Ok(data.len())
    }
    fn flush(&mut self) -> std::io::Result<()> {
        Ok(())
    }
}

/// 상한까지만 파일에 쓰는 sink — `CappedBuf` 의 파일판
struct CappedFile {
    file: std::fs::File,
    cap: u64,
    seen: u64,
    over: bool,
}

impl std::io::Write for CappedFile {
    fn write(&mut self, data: &[u8]) -> std::io::Result<usize> {
        if self.seen + data.len() as u64 > self.cap {
            self.over = true;
            return Err(std::io::Error::other("the answer is too large"));
        }
        let n = self.file.write(data)?;
        self.seen += n as u64;
        Ok(n)
    }
    fn flush(&mut self) -> std::io::Result<()> {
        self.file.flush()
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::http::testserver::{json as answer, start};

    fn obj(text: &str) -> Value {
        json::parse(text).unwrap()
    }

    #[test]
    fn m9_the_announced_address_is_checked() {
        let ok = |u: &str| server_url_ok(u);
        assert!(ok("http://192.0.2.10:8787") && ok("http://[::1]:8787/x") && ok("http://mini.local"));
        for bad in [
            "https://192.0.2.10:8787",
            "http://user:pw@192.0.2.10",
            "http://192.0.2.10:0",
            "http://192.0.2.10:70000",
            "http://192.0.2.10?x=1",
            "http://192.0.2.10#f",
            "file:///etc/passwd",
            "http://ex\u{ff41}mple.test",
            "http://host\u{202e}.test",
            "http://",
            "http://192.0.2.10 /x",
        ] {
            assert!(!ok(bad), "{bad}");
        }
        assert!(same_server("http://MINI:80/", "http://mini") && !same_server("http://a:1", "http://a:2"));
    }

    #[test]
    fn rw10_json_bodies_are_pythons_bytes() {
        // 비 ASCII 는 \u 이스케이프로 나간다(ensure_ascii) — 시험 글은 그 여섯 글자를 직접 만든다
        let esc = format!("{}u00e9", '\\');
        let v = obj(&format!(r#"{{"b": [1, 2.5, true, null], "a": "{}\"x\n", "n": {{"z": 1e20}}}}"#, '\u{e9}'));
        let want = format!(r#"{{"b": [1, 2.5, true, null], "a": "{esc}\"x\n", "n": {{"z": 1e+20}}}}"#);
        assert_eq!(dumps(&v), want);
        assert_eq!(dumps(&obj("[]")), "[]");
        assert_eq!(dumps(&obj("{}")), "{}");
    }

    #[test]
    fn rw10_session_ids_are_32_lowercase_hex_and_fresh() {
        let a = session_id();
        let b = session_id();
        assert_eq!(a.len(), 32);
        assert!(a.chars().all(|c| c.is_ascii_hexdigit() && !c.is_ascii_uppercase()), "{a}");
        assert_ne!(a, b);
    }

    #[test]
    fn rw10_rl47_register_sends_pythons_keys_then_worker_impl() {
        let srv = start(|_, _| Some(answer(200, r#"{"name": "build-02", "heartbeat_seconds": 5}"#)));
        let c = WorkerClient::new(&srv.url(), "tok-123").unwrap();
        let out = c
            .register("mac", 2, Some("host-a"), "0.13.0", None, &["d".repeat(32)], &[])
            .unwrap();
        assert_eq!(out.get("name").and_then(Value::as_str), Some("build-02"));
        let r = &srv.requests()[0];
        assert_eq!(r.request_line(), "POST /worker/register HTTP/1.1");
        assert_eq!(r.header("authorization").as_deref(), Some("Bearer tok-123"));
        assert_eq!(r.header("user-agent"), Some(format!("rcm/{}", crate::VERSION)));
        assert_eq!(r.header("accept").as_deref(), Some("application/json"));
        assert_eq!(r.header("accept-encoding").as_deref(), Some("identity"));
        assert_eq!(r.header("content-type").as_deref(), Some("application/json"));
        let want = format!(
            concat!(
                r#"{{"worker_session_id": "{}", "pool": "mac", "lanes": 2, "host_name": "host-a", "#,
                r#""version": "0.13.0", "worker_protocol": 2, "previous_sessions": ["{}"], "#,
                r#""unverified_sessions": [], "worker_impl": "rust"}}"#
            ),
            c.session_id,
            "d".repeat(32)
        );
        assert_eq!(String::from_utf8(r.body.clone()).unwrap(), want);
    }

    #[test]
    fn rw11_refusals_carry_status_message_and_body() {
        let srv = start(|_, n| {
            Some(match n {
                0 => answer(409, r#"{"error": "fenced", "code": "session_fenced"}"#),
                1 => b"HTTP/1.1 500 X\r\nContent-Length: 4\r\n\r\noops".to_vec(),
                2 => b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\nnope".to_vec(),
                3 => b"HTTP/1.1 307 X\r\nLocation: http://elsewhere/\r\nContent-Length: 0\r\n\r\n".to_vec(),
                4 => b"HTTP/1.1 204 X\r\n\r\n".to_vec(),
                _ => answer(403, r#"["not", "an", "object"]"#),
            })
        });
        let c = WorkerClient::new(&srv.url(), "t").unwrap();
        let e = c.post("/worker/heartbeat", vec![], REQUEST_TIMEOUT).unwrap_err();
        assert_eq!((e.status, e.message.as_str(), e.code()), (409, "fenced", Some("session_fenced")));
        let e = c.post("/worker/heartbeat", vec![], REQUEST_TIMEOUT).unwrap_err();
        assert_eq!((e.status, e.message.as_str()), (500, "HTTP 500"));
        let e = c.post("/worker/heartbeat", vec![], REQUEST_TIMEOUT).unwrap_err();
        assert_eq!((e.status, e.message.as_str()), (502, "HTTP 200 with an answer that is not JSON"));
        let e = c.post("/worker/heartbeat", vec![], REQUEST_TIMEOUT).unwrap_err();
        assert_eq!(e.status, 307);
        assert!(e.is_redirect());
        assert_eq!(e.message, redirect_line(307));
        assert_eq!(c.post("/worker/claim", vec![], REQUEST_TIMEOUT).unwrap(), None);
        let e = c.post("/worker/heartbeat", vec![], REQUEST_TIMEOUT).unwrap_err();
        assert_eq!((e.status, e.message.as_str(), e.body.clone()), (403, "HTTP 403", Value::Object(vec![])));
    }

    #[test]
    fn rw11_the_refused_vector_answers_come_out_of_the_client_as_the_senders_errors() {
        // RW11 — 보내는 쪽 행(벡터 `refused`)의 답을 가짜 서버가 그대로 내면 클라이언트가 그 행의
        // 오류(상태 · 문장 · 본문)를 낸다. 2xx 인데 JSON 이 아니면 502, 문장이 없으면 `HTTP <code>`,
        // 닿지 않으면 상태 0. 보내는 스레드는 그 오류를 같은 표로 판정한다(sender.rs 의 같은 벡터 시험)
        let rows = crate::sender::tests::refused_rows("step");
        assert!(rows.len() >= 19, "{}", rows.len());
        let closed = {
            let l = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
            format!("http://127.0.0.1:{}", l.local_addr().unwrap().port())
        };
        for row in rows {
            let id = row.get("id").and_then(Value::as_str).unwrap().to_string();
            let input = row.get("input").unwrap();
            let status = input.get("status").and_then(Value::as_py_int).unwrap() as u16;
            let message = input.get("message").and_then(Value::as_str).map(str::to_string).unwrap_or_else(|| format!("HTTP {status}"));
            let body = match input.get("body") {
                Some(Value::Object(items)) => items.clone(),
                _ => Vec::new(),
            };
            let path = match input.get("step").and_then(Value::as_str).unwrap() {
                "heartbeat" => "/worker/heartbeat".to_string(),
                step => format!("/worker/jobs/7/{step}"),
            };
            if status == 0 {
                let e = WorkerClient::new(&closed, "t").unwrap().post(&path, vec![], REQUEST_TIMEOUT).unwrap_err();
                assert_eq!(e.status, 0, "{id}");
                assert!(e.message.starts_with(&format!("cannot reach {closed}: ")), "{id}: {}", e.message);
                continue;
            }
            let raw = if message.ends_with("with an answer that is not JSON") {
                b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\nnope".to_vec()
            } else {
                let mut items = body.clone();
                if message != format!("HTTP {status}") {
                    items.insert(0, ("error".into(), Value::Str(message.clone())));
                }
                answer(status, &dumps(&Value::Object(items)))
            };
            let srv = start(move |_, _| Some(raw.clone()));
            let e = WorkerClient::new(&srv.url(), "t").unwrap().post(&path, vec![], REQUEST_TIMEOUT).unwrap_err();
            assert_eq!((e.status, e.message.as_str()), (status, message.as_str()), "{id}");
            for (k, v) in &body {
                assert_eq!(e.body.get(k), Some(v), "{id}: body {k}");
            }
        }
    }

    #[test]
    fn rw11_an_unreachable_server_is_status_zero() {
        let port = {
            let l = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
            l.local_addr().unwrap().port()
        };
        let url = format!("http://127.0.0.1:{port}");
        let c = WorkerClient::new(&url, "t").unwrap();
        let e = c.get("/api/whoami").unwrap_err();
        assert_eq!(e.status, 0);
        assert!(e.message.starts_with(&format!("cannot reach {url}: ")), "{}", e.message);
    }

    #[test]
    fn rw11_the_spec_query_carries_the_pool() {
        let srv = start(|_, _| Some(answer(200, "{}")));
        let mut c = WorkerClient::new(&srv.url(), "t").unwrap();
        c.pool = Some("ios lab".into());
        c.get(&c.spec_path()).unwrap();
        assert_eq!(srv.requests()[0].request_line(), "GET /worker/spec?pool=ios%20lab HTTP/1.1");
        assert_eq!(srv.requests()[0].header("content-length"), None);
    }

    #[test]
    fn m8_in18_a_spec_with_the_new_reference_and_tool_keys_still_reads() {
        // M8 이 `/worker/spec` 의 프로브에 `reference` 를, 도구에 단계 키 다섯을 더했다(더하기만). 옛 `rcmw` 는
        // 모르는 키를 무시하고 프로브를 그대로 읽는다 — `deny_unknown_fields` 가 어디에도 없다(IN18)
        const SPEC: &str = r#"{"generation": "1:0", "worker_protocol": 2,
            "probes": [{"name": "xc", "argv": ["xcodebuild", "-version"], "timeout_seconds": 7, "reference": "Xcode 27.2"}],
            "presets": [],
            "tools": [{"name": "fvm", "docs": "", "install": {}, "install_argv": {"darwin": [["brew", "install", "fvm"]]},
                       "install_admin": [], "version_probe": "xc", "version_capture": null, "bin_dirs": {}}]}"#;
        let srv = start(|_, _| Some(answer(200, SPEC)));
        let c = WorkerClient::new(&srv.url(), "t").unwrap();
        let spec = c.spec().unwrap();
        let probes = crate::probe::probes_of(&spec);
        assert_eq!(probes.len(), 1);
        assert_eq!(probes[0].name, "xc");
        assert_eq!(probes[0].argv, ["xcodebuild", "-version"]);
        assert_eq!(probes[0].timeout_seconds, 7);
    }

    #[test]
    fn sh56_the_registration_answer_sets_tree_blobs_and_every_registration_reads_it_again() {
        // M11 §4.7 — 재등록마다 `tree_blobs` 를 다시 읽는다. 서버가 옛 판으로 바뀌면 다음 잡부터 `/tree` 다
        let srv = start(|_, n| {
            Some(match n {
                0 => answer(200, r#"{"name": "build-02", "tree_blobs": true}"#),
                1 => answer(200, r#"{"name": "build-02"}"#),
                2 => answer(200, r#"{"name": "build-02", "tree_blobs": "yes"}"#),
                _ => answer(200, r#"{"name": "build-02", "tree_blobs": true}"#),
            })
        });
        let c = WorkerClient::new(&srv.url(), "t").unwrap();
        assert!(!c.tree_blobs()); // 등록 전에는 모른다
        for want in [true, false, false, true] {
            c.register("mac", 1, None, "0.16.0", None, &[], &[]).unwrap();
            assert_eq!(c.tree_blobs(), want);
        }
        assert_eq!(c.tree_cache_max_bytes, TREE_CACHE_DEFAULT_BYTES);
        assert!(c.with_session(&"a".repeat(32)).tree_blobs());
    }

    #[test]
    fn sh56_the_manifest_request_carries_the_session_in_a_header_and_reads_the_plain_answer() {
        let srv = start(|_, _| Some(answer(200, r#"{"files": [], "links": []}"#)));
        let c = WorkerClient::new(&srv.url(), "tok-9").unwrap();
        let v = c.manifest(7).unwrap();
        assert!(v.get("files").is_some());
        let r = &srv.requests()[0];
        assert_eq!(r.request_line(), "GET /worker/jobs/7/manifest HTTP/1.1");
        assert_eq!(r.header("x-rcm-worker-session"), Some(c.session_id.clone()));
        assert_eq!(r.header("authorization").as_deref(), Some("Bearer tok-9"));
        assert_eq!(r.header("accept").as_deref(), Some("application/json"));
        assert_eq!(r.header("accept-encoding").as_deref(), Some("identity")); // 압축을 청하지 않는다
        assert!(r.body.is_empty());
    }

    #[test]
    fn sh56_a_refused_cut_off_too_large_or_unreadable_manifest_is_the_clients_error() {
        let srv = start(|_, n| {
            Some(match n {
                0 => answer(404, r#"{"error": "no manifest for this job", "code": "no_manifest"}"#),
                1 => b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\n{\"files\"".to_vec(),
                2 => answer(200, "not json"),
                _ => answer(200, r#"{"files": [], "links": [], "pad": "xxxxxxxxxxxxxxxxxxxxxxxxxxxxxxxx"}"#),
            })
        });
        let c = WorkerClient::new(&srv.url(), "t").unwrap();
        let e = c.manifest(7).unwrap_err();
        assert_eq!((e.status, e.code()), (404, Some("no_manifest")));
        let e = c.manifest(7).unwrap_err();
        assert_eq!(e.status, 0, "{e:?}"); // 잘린 본문은 끊김이다
        let e = c.manifest(7).unwrap_err();
        assert_eq!(e.status, 502);
        let e = c.manifest_capped(7, 20).unwrap_err(); // 서버가 말한 크기를 믿지 않는다
        assert_eq!((e.status, e.message.as_str()), (502, "the manifest answer is too large"));
    }

    fn tmp_file(tag: &str) -> std::path::PathBuf {
        let d = std::env::temp_dir().join(format!("rcmw-cl-{tag}-{}-{}", std::process::id(), session_id()));
        std::fs::create_dir_all(&d).unwrap();
        d.join("blobs.part")
    }

    #[test]
    fn sh56_the_blob_request_sends_the_hashes_without_a_session_in_the_body_and_streams_the_answer() {
        let body = b"\x1f\x8b-pretend-gzip-bytes".to_vec();
        let len = body.len();
        let srv = start(move |_, _| {
            let mut out = format!("HTTP/1.1 200 OK\r\nContent-Type: application/gzip\r\nContent-Length: {len}\r\n\r\n").into_bytes();
            out.extend_from_slice(&body);
            Some(out)
        });
        let c = WorkerClient::new(&srv.url(), "tok-9").unwrap();
        let dest = tmp_file("ok");
        let hashes = vec!["a".repeat(64), "b".repeat(64)];
        assert_eq!(c.blobs(7, &hashes, &dest, 1000).unwrap(), len as u64);
        assert_eq!(std::fs::read(&dest).unwrap(), b"\x1f\x8b-pretend-gzip-bytes");
        let r = &srv.requests()[0];
        assert_eq!(r.request_line(), "POST /worker/jobs/7/blobs HTTP/1.1");
        assert_eq!(String::from_utf8(r.body.clone()).unwrap(), format!(r#"{{"sha256": ["{}", "{}"]}}"#, hashes[0], hashes[1]));
        assert_eq!(r.header("x-rcm-worker-session"), Some(c.session_id.clone()));
        assert_eq!(r.header("accept").as_deref(), Some("application/gzip"));
        assert_eq!(r.header("content-type").as_deref(), Some("application/json"));
        assert_eq!(r.header("authorization").as_deref(), Some("Bearer tok-9"));
    }

    #[test]
    fn sh56_a_refused_cut_off_or_too_large_blob_answer_leaves_no_file_and_says_why() {
        let srv = start(|_, n| {
            Some(match n {
                0 => answer(409, r#"{"error": "a requested blob is missing on the server", "code": "blob_missing"}"#),
                1 => answer(400, r#"{"error": "too many", "code": "too_many_blobs"}"#),
                2 => b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nshort".to_vec(),
                _ => {
                    let mut out = b"HTTP/1.1 200 OK\r\nContent-Length: 64\r\n\r\n".to_vec();
                    out.extend_from_slice(&[7u8; 64]);
                    out
                }
            })
        });
        let c = WorkerClient::new(&srv.url(), "t").unwrap();
        let dest = tmp_file("bad");
        let hashes = vec!["a".repeat(64)];
        let e = c.blobs(7, &hashes, &dest, 1000).unwrap_err();
        assert_eq!((e.status, e.code()), (409, Some("blob_missing")));
        let e = c.blobs(7, &hashes, &dest, 1000).unwrap_err();
        assert_eq!((e.status, e.code()), (400, Some("too_many_blobs")));
        let e = c.blobs(7, &hashes, &dest, 1000).unwrap_err();
        assert_eq!(e.status, 0, "{e:?}"); // 잘린 본문은 끊김이다
        let e = c.blobs(7, &hashes, &dest, 10).unwrap_err(); // 서버가 말한 Content-Length 도 믿지 않는다
        assert_eq!((e.status, e.message.as_str()), (502, "the blob answer is larger than the manifest allows"));
        assert!(!dest.exists());
    }

    #[test]
    fn rw32_https_and_auto_are_not_clients() {
        assert!(WorkerClient::new("https://ci.example", "t").is_err());
        assert!(WorkerClient::new("auto", "t").is_err());
    }
}
