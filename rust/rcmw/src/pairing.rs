//! 짝짓기의 순수 계산(M13 PR1, `docs/m13-workplan.md` §4.3). 시계 · 난수 · 소켓을 보지 않는다.
//!
//! 함수 이름은 `core/pairing.py` 의 워커 쪽 함수와 맞춘다: `enc` · `pair_mac` · `parse_pair_secret` ·
//! `hello_mac` · `classify_hello` · `register_proof_mac` · `canonical_dialed` · `pair_reject_mac` ·
//! `verify_pair_reject`, 그리고 로그 문장을 만드는 `hello_sentence` · `pair_sentence` ·
//! `finishing_sentence`. Python 과 같은 입력에 같은 출력을 내는지는 공유 벡터가 잠근다
//! (`tests/vectors/pairing/pairing.json`, RP1 ~ RP7).
//!
//! - HMAC-SHA256 은 `collect::Sha256` 위에 짓는다(결정 685 — 크레이트를 들이지 않는다).
//! - MAC 을 견줄 때는 길이를 먼저 보고 모든 바이트의 차이를 모은 뒤 한 번 판정한다. 상수 시간인지는
//!   시험으로 잴 수 없어서 코드 검토가 본다.
//! - 비밀(K · 키)은 `Secret` 에만 담고 `Debug` 는 가린다. 이 모듈의 어떤 글에도 값이 나오지 않는다.

use crate::collect::Sha256;
use crate::outbox::json::Value;
use std::net::{Ipv4Addr, Ipv6Addr};

// 용도 라벨 — `enc` 의 첫 필드
pub const LABEL_SECRET: &str = "rcm-pair-secret-v1";
pub const LABEL_HELLO: &str = "rcm-hello-v1";
pub const LABEL_REGISTER: &str = "rcm-register-v1";
pub const LABEL_REJECT: &str = "rcm-pair-reject-v1";

/// 값을 담는 바이트 — `Debug` 가 내용을 찍지 않는다
pub struct Secret(Vec<u8>);

impl Secret {
    pub fn new(bytes: Vec<u8>) -> Secret {
        Secret(bytes)
    }

    pub fn as_bytes(&self) -> &[u8] {
        &self.0
    }
}

impl std::fmt::Debug for Secret {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.write_str("Secret(<redacted>)")
    }
}

// ── 인코딩과 MAC ─────────────────────────────────────────────────────────────

pub fn to_hex(bytes: &[u8]) -> String {
    use std::fmt::Write as _;
    let mut out = String::with_capacity(bytes.len() * 2);
    for b in bytes {
        let _ = write!(out, "{b:02x}");
    }
    out
}

/// 소문자 · 대문자 hex 모두 읽는다(짝 길이만 본다). 아니면 None
pub fn from_hex(text: &str) -> Option<Vec<u8>> {
    let b = text.as_bytes();
    if b.len() % 2 != 0 {
        return None;
    }
    let nibble = |c: u8| match c {
        b'0'..=b'9' => Some(c - b'0'),
        b'a'..=b'f' => Some(c - b'a' + 10),
        b'A'..=b'F' => Some(c - b'A' + 10),
        _ => None,
    };
    b.chunks(2).map(|p| Some(nibble(p[0])? << 4 | nibble(p[1])?)).collect()
}

fn is_lower_hex(text: &str, len: usize) -> bool {
    text.len() == len && text.bytes().all(|c| matches!(c, b'0'..=b'9' | b'a'..=b'f'))
}

/// 소문자 hex 64자(`HEX64_RE`)
pub fn is_hex64(text: &str) -> bool {
    is_lower_hex(text, 64)
}

fn sha256(data: &[u8]) -> [u8; 32] {
    let mut h = Sha256::default();
    h.update(data);
    h.digest()
}

/// HMAC-SHA256(RFC 2104 · 4231)
pub fn hmac_sha256(key: &[u8], msg: &[u8]) -> [u8; 32] {
    let mut block = [0u8; 64];
    if key.len() > 64 {
        block[..32].copy_from_slice(&sha256(key)); // mutcheck: rs-hmac-long-key-not-hashed
    } else {
        block[..key.len()].copy_from_slice(key);
    }
    let mut inner = Sha256::default();
    inner.update(&block.map(|b| b ^ 0x36));
    inner.update(msg);
    let inner = inner.digest();
    let mut outer = Sha256::default();
    outer.update(&block.map(|b| b ^ 0x5c));
    outer.update(&inner);
    outer.digest()
}

/// 필드마다 UTF-8 바이트 수(4바이트 big-endian) + 그 바이트
pub fn enc(fields: &[&str]) -> Vec<u8> {
    let mut out = Vec::new();
    for f in fields {
        out.extend_from_slice(&(f.len() as u32).to_be_bytes()); // mutcheck: rs-pair-enc-little-endian
        out.extend_from_slice(f.as_bytes());
    }
    out
}

/// `HMAC-SHA256(key, enc(label, *fields))` 의 소문자 hex 64자
pub fn pair_mac(key: &[u8], label: &str, fields: &[&str]) -> String {
    let mut all = Vec::with_capacity(fields.len() + 1);
    all.push(label);
    all.extend_from_slice(fields);
    to_hex(&hmac_sha256(key, &enc(&all)))
}

/// K = `HMAC-SHA256(pair.key, enc("rcm-pair-secret-v1", pair_id))`
pub fn derive_pair_secret(key: &[u8], pair_id: &str) -> [u8; 32] {
    hmac_sha256(key, &enc(&[LABEL_SECRET, pair_id]))
}

/// 머신이 받는 값 `"<pair_id>:<K 의 소문자 hex 64자>"`
pub fn format_pair_secret(pair_id: &str, k: &[u8]) -> String {
    format!("{pair_id}:{}", to_hex(k))
}

/// `pair_secret` 을 (`pair_id`, K 바이트)로. 꼴이 틀리면 None. MAC 키는 hex 글자가 아니라 바이트다
pub fn parse_pair_secret(text: &str) -> Option<(String, Vec<u8>)> {
    if text.len() != 32 + 1 + 64 || text.as_bytes()[32] != b':' {
        return None;
    }
    let (id, rest) = (&text[..32], &text[33..]);
    if !is_lower_hex(id, 32) || !is_lower_hex(rest, 64) {
        return None;
    }
    Some((id.to_string(), from_hex(rest)?))
}

/// 두 MAC 글을 견준다 — 길이를 먼저 보고, 모든 바이트의 차이를 모은 뒤 한 번 판정한다
pub fn mac_equal(a: &[u8], b: &[u8]) -> bool {
    if a.len() != b.len() {
        return false;
    }
    let mut diff = 0u8;
    for i in 0..a.len() { // mutcheck: rs-same-mac-prefix-only
        diff |= std::hint::black_box(a[i] ^ b[i]);
    }
    std::hint::black_box(diff) == 0
}

/// 본문 바이트의 sha256 소문자 hex — 거절 MAC 의 마지막 칸
pub fn body_sha256(data: &[u8]) -> String {
    to_hex(&sha256(data))
}

// ── 챌린지 · hello · 등록 증명 ──────────────────────────────────────────────

/// hello 200 의 `mac` — MAC 이 챌린지를 덮는다
pub fn hello_mac(k: &[u8], pair_id: &str, nonce: &str, dialed: &str, challenge: &str) -> String {
    pair_mac(k, LABEL_HELLO, &[pair_id, nonce, dialed, challenge])
}

/// `^([0-9]{1,12})\.([0-9a-f]{16})\.([0-9a-f]{64})$`
pub fn challenge_shape_ok(c: &str) -> bool {
    let parts: Vec<&str> = c.split('.').collect();
    let [t, r, mac] = parts[..] else {
        return false;
    };
    (1..=12).contains(&t.len()) && t.bytes().all(|b| b.is_ascii_digit()) && is_lower_hex(r, 16) && is_lower_hex(mac, 64)
}

/// hello 응답의 분류. 이 이름은 이 함수 안에서만 쓴다 — 화면 · JSON · 로그에 그대로 내보내지 않는다
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum HelloVerdict {
    /// J1 — 같은 신원이다
    Ok,
    /// J2 — MAC 이 틀리다
    Mismatch,
    /// J3 — 서버가 이 주소를 자기 것으로 받지 않는다
    RefusedAddress,
    /// J4 — 답이 없다 · 429 · 5xx
    Unavailable,
    /// J5 — 그 밖의 답
    Other,
}

impl HelloVerdict {
    /// Python `classify_hello` 가 내는 이름
    pub fn name(self) -> &'static str {
        match self {
            HelloVerdict::Ok => "ok",
            HelloVerdict::Mismatch => "mismatch",
            HelloVerdict::RefusedAddress => "refused_address",
            HelloVerdict::Unavailable => "unavailable",
            HelloVerdict::Other => "other",
        }
    }
}

/// `v` 는 정수 1 만이다(`true` · 1.0 · "1" 은 아니다)
fn is_one(v: Option<&Value>) -> bool {
    v.and_then(Value::as_strict_int) == Some(1) // mutcheck: rs-hello-v-loose
}

/// hello 응답의 분류. `status` 0 은 연결 실패 · 시한 초과, `body` None 은 읽지 못했다는 뜻이다
pub fn classify_hello(status: u16, body: Option<&Value>, k: &[u8], pair_id: &str, nonce: &str, dialed: &str) -> HelloVerdict {
    if status == 200 {
        let Some(doc) = body.filter(|b| b.is_object()) else {
            return HelloVerdict::Other;
        };
        if !is_one(doc.get("v")) {
            return HelloVerdict::Other;
        }
        let challenge = doc.get("challenge").and_then(Value::as_str).filter(|c| challenge_shape_ok(c));
        let mac = doc.get("mac").and_then(Value::as_str).filter(|m| is_hex64(m));
        let (Some(challenge), Some(mac)) = (challenge, mac) else {
            return HelloVerdict::Other;
        };
        let want = hello_mac(k, pair_id, nonce, dialed, challenge);
        return if mac_equal(mac.as_bytes(), want.as_bytes()) { HelloVerdict::Ok } else { HelloVerdict::Mismatch };
    }
    if status == 421 && body.and_then(|b| b.get("code")).and_then(Value::as_str) == Some("host_not_this_server") {
        return HelloVerdict::RefusedAddress;
    }
    if status == 0 || status == 429 || (500..=599).contains(&status) {
        return HelloVerdict::Unavailable;
    }
    HelloVerdict::Other
}

/// 등록 본문 `pair_proof.mac`
pub fn register_proof_mac(k: &[u8], pair_id: &str, challenge: &str, session: &str) -> String {
    pair_mac(k, LABEL_REGISTER, &[pair_id, challenge, session])
}

// ── dialed ──────────────────────────────────────────────────────────────────

/// Python `ipaddress.IPv6Address.compressed` — 0 이 둘 넘게 이어진 가장 긴 자리(같으면 앞쪽)를 `::` 로
fn compress_v6(a: &Ipv6Addr) -> String {
    let h = a.segments();
    let (mut best, mut best_len, mut at, mut len) = (0usize, 0usize, 0usize, 0usize);
    for (i, seg) in h.iter().enumerate() {
        if *seg == 0 {
            if len == 0 {
                at = i;
            }
            len += 1;
            if len > best_len {
                best = at;
                best_len = len;
            }
        } else {
            len = 0;
        }
    }
    let hex = |s: &[u16]| s.iter().map(|x| format!("{x:x}")).collect::<Vec<_>>().join(":");
    if best_len > 1 {
        format!("{}::{}", hex(&h[..best]), hex(&h[best + best_len..]))
    } else {
        hex(&h)
    }
}

/// Python `IPv4Address(text)` — 점 셋 · 옥텟 1~3자리 · 앞의 0 없음 · 255 이하
fn parse_v4(text: &str) -> Option<Ipv4Addr> {
    let parts: Vec<&str> = text.split('.').collect();
    if parts.len() != 4 {
        return None;
    }
    let mut octets = [0u8; 4];
    for (slot, p) in octets.iter_mut().zip(&parts) {
        if p.is_empty() || p.len() > 3 || !p.bytes().all(|b| b.is_ascii_digit()) || (p.len() > 1 && p.starts_with('0')) {
            return None;
        }
        *slot = p.parse::<u8>().ok()?;
    }
    Some(Ipv4Addr::from(octets))
}

fn scheme_of(url: &str) -> Option<(String, &str)> {
    let i = url.find(':')?;
    let first = url.chars().next()?;
    if i == 0 || !first.is_ascii_alphabetic() {
        return None;
    }
    let head = &url[..i];
    if !head.chars().all(|c| c.is_ascii_alphanumeric() || matches!(c, '+' | '-' | '.')) {
        return None;
    }
    Some((head.to_ascii_lowercase(), &url[i + 1..]))
}

/// 머신이 접속한 URL 의 정규형 `"<scheme>://<host>:<port>"` — Python `canonical_dialed` 와 같다.
/// 스킴은 `http` · `https` 만, 사용자 정보가 있으면 None, 호스트는 소문자 · 끝의 점 제거, IPv6 는 zone
/// id 를 떼고 IPv4-mapped 는 IPv4 로, IPv4 는 앞의 0 이 있으면 None, 포트가 없으면 80 · 443,
/// 1~65535 밖이면 None, 경로 · 질의 · 조각은 버린다. IPv6 글은 손으로 줄인다(표준 `Display` 는
/// `::1.2.3.4` 를 다르게 쓴다)
pub fn canonical_dialed(url: &str) -> Option<String> {
    if url.is_empty() {
        return None;
    }
    // urlsplit 의 앞손질: 탭 · 줄바꿈은 지우고 앞의 제어 문자 · 공백은 뗀다
    let cleaned: String = url.chars().filter(|c| !matches!(c, '\t' | '\r' | '\n')).collect();
    let rest = cleaned.trim_start_matches(|c: char| c <= ' ');
    let (scheme, rest) = scheme_of(rest)?;
    if scheme != "http" && scheme != "https" {
        return None;
    }
    let netloc = match rest.strip_prefix("//") {
        Some(r) => &r[..r.find(['/', '?', '#']).unwrap_or(r.len())],
        None => "",
    };
    if netloc.contains('[') != netloc.contains(']') || netloc.contains('@') {
        return None;
    }
    // Python 3.11.4+ `urlsplit` 의 `_check_bracketed_netloc` — 여는 대괄호 앞에 글자가 있거나, 첫 닫는
    // 대괄호 뒤가 비지 않았는데 `:` 로 시작하지 않으면 주소가 아니다
    if let Some((before, bracketed)) = netloc.split_once('[') {
        let after = bracketed.split_once(']').map_or("", |(_, r)| r);
        if !before.is_empty() || (!after.is_empty() && !after.starts_with(':')) { // mutcheck: rs-dialed-text-after-bracket
            return None;
        }
    }
    // `urlsplit(...).port` — 대괄호가 있으면 그 안은 호스트, 닫는 대괄호 뒤의 첫 `:` 다음이 포트
    let port_text = match netloc.split_once('[') {
        Some((_, bracketed)) => {
            let after = bracketed.split_once(']').map_or("", |(_, r)| r);
            after.split_once(':').map_or("", |(_, p)| p)
        }
        None => netloc.split_once(':').map_or("", |(_, p)| p),
    };
    let port: u32 = if port_text.is_empty() {
        if scheme == "http" { 80 } else { 443 }
    } else {
        if !port_text.bytes().all(|b| b.is_ascii_digit()) {
            return None;
        }
        port_text.parse::<u32>().ok().filter(|p| *p <= 65535)?
    };
    if !(1..=65535).contains(&port) {
        return None;
    }
    let host = if let Some(inner) = netloc.strip_prefix('[') {
        let end = inner.find(']')?;
        let raw = inner[..end].split('%').next().unwrap_or("");
        let ip6: Ipv6Addr = raw.parse().ok()?;
        match ip6.to_ipv4_mapped() {
            Some(v4) => v4.to_string(), // mutcheck: rs-dialed-mapped-kept
            None => format!("[{}]", compress_v6(&ip6)),
        }
    } else {
        let hostport = netloc.rsplit_once(':').map_or(netloc, |(h, _)| h);
        let host = hostport.to_lowercase();
        let host = host.trim_end_matches('.');
        if host.is_empty() {
            return None;
        }
        if host.bytes().all(|b| b.is_ascii_digit() || b == b'.') {
            parse_v4(host)?.to_string()
        } else if host.bytes().all(|b| b.is_ascii_lowercase() || b.is_ascii_digit() || matches!(b, b'.' | b'_' | b'-')) {
            host.to_string()
        } else {
            return None;
        }
    };
    Some(format!("{scheme}://{host}:{port}"))
}

/// `scheme://user:pass@host…` 의 사용자 정보를 `***` 로 지운다 — 로그 · 상태 파일에 싣는 주소.
/// 비밀번호에는 `/` · `?` · `#` · `@` 도 들 수 있어 어디서 사용자 정보가 끝나는지 가를 수 없다. 그래서
/// 스킴 뒤의 **마지막** `@` 까지를 지운다(경로의 `@` 도 지우지만 보여 주는 주소는 서버 주소라 경로가
/// 없다 — 못 가르면 지우는 쪽이 안전하다). `@` 가 없으면 그대로다
pub fn redact_userinfo(url: &str) -> String {
    let (scheme, sep, rest) = match url.split_once("://") {
        Some((s, r)) => (s, "://", r),
        None => ("", "", url),
    };
    match rest.rsplit_once('@') { // mutcheck: rs-redact-userinfo-first-slash
        Some((_, after)) => format!("{scheme}{sep}***@{after}"),
        None => url.to_string(),
    }
}

// ── 거절 MAC ────────────────────────────────────────────────────────────────

/// `pair_mac(K, "rcm-pair-reject-v1", method, path, status, code, reason, nonce, <본문의 sha256>)`.
/// 없는 `code` · `reason` 은 빈 문자열이다
#[allow(clippy::too_many_arguments)]
pub fn pair_reject_mac(k: &[u8], method: &str, path: &str, status: u16, code: &str, reason: &str, nonce: &str, body_hash: &str) -> String {
    pair_mac(k, LABEL_REJECT, &[method, path, &status.to_string(), code, reason, nonce, body_hash])
}

/// 머신의 거절 검증. 참이 아닌 모든 경우(키 없음 · 꼴 틀림 · 다른 nonce · 다른 본문 · 다른 K)는 종료 증거가
/// 아니다. `nonce` 는 그 요청에 실어 보낸 값 하나, `sent_sha256` 은 보낸 본문의 sha256 이다
pub fn verify_pair_reject(k: &[u8], method: &str, path: &str, status: u16, body: Option<&Value>, nonce: &str, sent_sha256: &str) -> bool {
    let Some(doc) = body.filter(|b| b.is_object()) else {
        return false;
    };
    let Some(got) = doc.get("pair_reject_mac").and_then(Value::as_str).filter(|m| is_hex64(m)) else {
        return false;
    };
    let code = doc.get("code").and_then(Value::as_str).unwrap_or("");
    let reason = doc.get("reason").and_then(Value::as_str).unwrap_or("");
    let want = pair_reject_mac(k, method, path, status, code, reason, nonce, sent_sha256); // mutcheck: rs-reject-body-hash-ignored
    mac_equal(got.as_bytes(), want.as_bytes()) // mutcheck: rs-reject-mac-not-verified
}

// ── 로그 문장 ───────────────────────────────────────────────────────────────

const PAIR_AGAIN: &str = "pair again: rcm pair --worker on the coordinator, then rcm setup --role worker --pair";
const NOT_RESTARTED: &str = "(stopping after running jobs; the service will not restart it)";
const BAD_MAC_LIMIT: u32 = 3;

/// 찾기(mDNS)가 아무것도 못 찾았다
pub const A2_NONE: &str = "no server on this network proves this worker's identity — retrying";
/// 찾기가 증명하는 서버를 여럿 찾았다
pub const A2_SEVERAL: &str = "several servers prove this worker's identity — a copied data_dir is not supported (decision 289)";

fn line_char(cp: u32) -> bool {
    cp >= 0x20
        && !(0x7F..=0x9F).contains(&cp)
        && cp != 0x061C
        && !(0x200B..=0x200F).contains(&cp)
        && !(0x2028..=0x202E).contains(&cp)
        && !(0x2060..=0x2069).contains(&cp)
        && cp != 0xFEFF
}

/// `core/progress.clean_line` — 제어 문자 · bidi · 보이지 않는 글자를 지우고 앞뒤 공백을 뗀다
pub fn clean_line(text: &str) -> String {
    let kept: String = text.chars().filter(|c| line_char(*c as u32)).collect();
    kept.trim_matches(|c: char| c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c)).to_string()
}

/// `core/doctor.clean_text` — `clean_line` 뒤 `limit` 글자까지(코드 포인트)
pub fn clean_text(text: &str, limit: usize) -> String {
    clean_line(text).chars().take(limit).collect()
}

/// J2 · J3 · J4 · J5 의 문장 — 값은 싣지 않고 주소는 `dialed` 다
pub fn hello_sentence(verdict: HelloVerdict, status: u16, dialed: &str) -> String {
    let d = dialed;
    match verdict {
        HelloVerdict::Mismatch => format!(
            "server at {d} could not prove it is the coordinator this worker was paired with — another machine may hold this address, or the coordinator's pair.key was reset (then pair again: rcm pair --worker on the coordinator, then rcm setup --role worker --pair); not sending the token, retrying"
        ),
        HelloVerdict::RefusedAddress => format!(
            "the coordinator does not answer to {d} — use the URL rcm pair printed, or set public_url on the coordinator; not sending the token, retrying"
        ),
        _ => {
            let what = if status == 0 { "no answer".to_string() } else { status.to_string() };
            format!("cannot verify the server at {d} yet ({what}) — not sending the token, retrying")
        }
    }
}

/// `pair_sentence` 의 꼬리 인자 — 쓰지 않는 것은 None
#[derive(Default)]
pub struct SentenceArgs<'a> {
    pub n: Option<i64>,
    pub why: Option<&'a str>,
    pub pool: Option<&'a str>,
    pub status: Option<i64>,
    pub code: Option<&'a str>,
    pub error: Option<&'a str>,
}

/// `config._NAME_RE` — `^[A-Za-z0-9][A-Za-z0-9._-]{0,63}$`
fn name_ok(text: &str) -> bool {
    let b = text.as_bytes();
    (1..=64).contains(&b.len()) && b[0].is_ascii_alphanumeric() && b.iter().all(|c| c.is_ascii_alphanumeric() || matches!(c, b'.' | b'_' | b'-'))
}

/// J9 · J9′ 의 (`'<P>'` 자리, `set pool = "<P>"` 자리)
fn pool_phrase(pool: Option<&str>) -> (String, String) {
    match pool.filter(|p| name_ok(p)) {
        Some(p) => (format!("'{p}'"), format!("set pool = \"{p}\"")),
        None => ("another pool".to_string(), "set pool to the pool rcm pair printed".to_string()),
    }
}

fn shown<T: std::fmt::Display>(v: Option<T>) -> String {
    v.map_or_else(|| "None".to_string(), |x| x.to_string())
}

/// J6 · J6′ · J7 · J7-once · J7′ · J8 · J9 · J9′ · J12′ · J13 의 문장. 모르는 종류는 None
pub fn pair_sentence(kind: &str, dialed: &str, a: &SentenceArgs) -> Option<String> {
    let d = dialed;
    Some(match kind {
        "J6" => format!("the coordinator at {d} rejected this worker's token and proved it with the pairing key — the token was revoked; {PAIR_AGAIN} {NOT_RESTARTED}"),
        "J6'" => format!("the server at {d} answered 401 without proof from the coordinator — not stopping for it; if this worker was paired again (--replace), restart the service; retrying"),
        "J7" => format!("the coordinator at {d} rejected this worker's pairing proof {BAD_MAC_LIMIT} times and proved it with the pairing key — this worker's token and pair_secret do not belong together; {PAIR_AGAIN} {NOT_RESTARTED}"),
        "J7-once" => format!("the coordinator at {d} rejected this worker's pairing proof (bad_mac) and proved it — registering again with a new challenge ({} of {BAD_MAC_LIMIT})", shown(a.n)),
        "J7'" => "the coordinator rejected the pairing proof (bad_mac) but the answer is not proved with this worker's pair_secret — the token and pair_secret may not belong together (then pair again), or something on the path changed the request; retrying".to_string(),
        "J8" => format!("the coordinator rejected the pairing proof ({}) — registering again with a new challenge", shown(a.why)),
        "J9" => {
            let (place, fix) = pool_phrase(a.pool);
            format!("the coordinator at {d} says this worker's token is bound to pool {place} and proved it — {fix} in worker.toml or pair again {NOT_RESTARTED}")
        }
        "J9'" => {
            let (place, fix) = pool_phrase(a.pool);
            format!("the server at {d} says this worker's token is bound to pool {place}, without proof from the coordinator — {fix} in worker.toml if that is right; retrying")
        }
        "J12'" => format!("the server at {d} answered 409 session_fenced without proof from the coordinator — not stopping jobs or exiting for it; retrying"),
        "J13" => {
            let code = match a.code {
                Some(c) if !c.is_empty() => c,
                _ => "—",
            };
            let said = clean_text(a.error.unwrap_or(""), 200); // mutcheck: rs-j13-server-text-not-cleaned
            let said = if said.is_empty() { "—".to_string() } else { said };
            format!(
                "the coordinator refused registration: {} {} — retrying (the service is not restarted for this); the server said (not verified): {said}",
                shown(a.status),
                clean_text(code, 64)
            )
        }
        _ => return None,
    })
}

/// 끝내는 중의 되풀이 줄의 요지
fn finishing_gist(reason: &str) -> &'static str {
    match reason {
        "token_rejected" => "the coordinator rejected this worker's token",
        "proof_bad_mac" => "the coordinator rejected this worker's pairing proof",
        "pool_mismatch" => "this worker's token is bound to another pool",
        _ => "stopping",
    }
}

/// 끝내는 중의 되풀이 줄 — 도는 잡이 `n` 개다
pub fn finishing_sentence(reason: &str, n: usize) -> String {
    format!(
        "stopping: {} — waiting for {n} running job(s); cancel requests cannot reach this worker now",
        finishing_gist(reason)
    )
}

#[cfg(test)]
pub(crate) mod testvec {
    //! 공유 벡터 `tests/vectors/pairing/pairing.json` 읽기(L17 — 비밀처럼 보이는 글은 벡터에도 없다)
    use crate::outbox::json::{self, Value};

    pub fn vector() -> Value {
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/pairing/pairing.json");
        let text = std::fs::read_to_string(&path).unwrap_or_else(|e| panic!("{}: {e}", path.display()));
        json::parse(&text).expect("the pairing vector is JSON")
    }

    pub fn rows<'a>(doc: &'a Value, name: &str) -> &'a [Value] {
        match doc.get(name) {
            Some(Value::Array(items)) => items,
            _ => panic!("the vector has no list `{name}`"),
        }
    }

    pub fn s<'a>(row: &'a Value, key: &str) -> &'a str {
        row.get(key).and_then(Value::as_str).unwrap_or_else(|| panic!("row without text `{key}`: {row:?}"))
    }

    pub fn strs<'a>(row: &'a Value, key: &str) -> Vec<&'a str> {
        match row.get(key) {
            Some(Value::Array(items)) => items.iter().map(|v| v.as_str().expect("text")).collect(),
            _ => panic!("row without a list `{key}`"),
        }
    }

    pub fn id(row: &Value) -> String {
        row.get("id").and_then(Value::as_str).map(str::to_string).or_else(|| row.get("url").and_then(Value::as_str).map(str::to_string)).unwrap_or_default()
    }

    /// 낱칸 `body_raw`(문자열이거나 null) → 파싱한 본문(읽을 수 없으면 None)
    pub fn body(row: &Value) -> Option<Value> {
        row.get("body_raw").and_then(Value::as_str).and_then(json::parse)
    }
}

#[cfg(test)]
mod tests {
    use super::testvec::{body, id, rows, s, strs, vector};
    use super::*;
    use crate::collect::Sha256;
    use crate::outbox::json::Value;

    fn hex(text: &str) -> Vec<u8> {
        from_hex(text).unwrap_or_else(|| panic!("not hex: {text}"))
    }

    #[test]
    fn rp1_enc_rows_are_the_vector() {
        let doc = vector();
        let list = rows(&doc, "enc");
        assert_eq!(list.len(), 7);
        for row in list {
            assert_eq!(to_hex(&enc(&strs(row, "fields"))), s(row, "want"), "{}", id(row));
        }
    }

    #[test]
    fn rp1_pair_mac_rows_are_the_vector() {
        let doc = vector();
        let list = rows(&doc, "pair_mac");
        assert_eq!(list.len(), 6);
        for row in list {
            let got = pair_mac(&hex(s(row, "k")), s(row, "label"), &strs(row, "fields"));
            assert_eq!(got, s(row, "want"), "{}", id(row));
        }
    }

    #[test]
    fn rp1_derive_parse_and_register_rows_are_the_vector() {
        let doc = vector();
        for row in rows(&doc, "derive_pair_secret") {
            let k = derive_pair_secret(&hex(s(row, "k")), s(row, "pair_id"));
            assert_eq!(to_hex(&k), s(row, "want"), "{}", id(row));
            assert_eq!(format_pair_secret(s(row, "pair_id"), &k), s(row, "text"), "{}", id(row));
        }
        let list = rows(&doc, "parse_pair_secret");
        assert_eq!(list.len(), 9);
        for row in list {
            let got = parse_pair_secret(s(row, "text")).map(|(pid, k)| (pid, to_hex(&k)));
            let want = match row.get("want") {
                Some(Value::Array(a)) => Some((a[0].as_str().unwrap().to_string(), a[1].as_str().unwrap().to_string())),
                _ => None,
            };
            assert_eq!(got, want, "{}", id(row));
        }
        let list = rows(&doc, "register_proof_mac");
        assert_eq!(list.len(), 4);
        for row in list {
            let got = register_proof_mac(&hex(s(row, "k")), s(row, "pair_id"), s(row, "challenge"), s(row, "session"));
            assert_eq!(got, s(row, "want"), "{}", id(row));
        }
    }

    #[test]
    fn rp1_b_a_secret_never_prints() {
        let k = Secret::new(vec![7u8; 32]);
        assert_eq!(format!("{k:?}"), "Secret(<redacted>)");
        assert!(!format!("{k:#?}").contains('7'));
    }

    /// RFC 4231 의 HMAC-SHA-256 경우 1 · 2 · 3 · 4 · 6 · 7(경우 5 는 잘라 쓰는 것이라 뺀다)
    #[test]
    fn rp2_rfc4231_cases_1_2_3_4_6_7() {
        let long_key = vec![0xaau8; 131];
        let cases: Vec<(Vec<u8>, Vec<u8>, &str)> = vec![
            (vec![0x0b; 20], b"Hi There".to_vec(), "b0344c61d8db38535ca8afceaf0bf12b881dc200c9833da726e9376c2e32cff7"),
            (b"Jefe".to_vec(), b"what do ya want for nothing?".to_vec(), "5bdcc146bf60754e6a042426089575c75a003f089d2739839dec58b964ec3843"),
            (vec![0xaa; 20], vec![0xdd; 50], "773ea91e36800e46854db8ebd09181a72959098b3ef8c122d9635514ced565fe"),
            ((1u8..=25).collect(), vec![0xcd; 50], "82558a389a443c0ea4cc819899f2083a85f0faa3e578f8077a2e3ff46729665b"),
            (
                long_key.clone(),
                b"Test Using Larger Than Block-Size Key - Hash Key First".to_vec(),
                "60e431591ee0b67f0d8a26aacbf5b77f8e0bc6213728c5140546040f0ee37f54",
            ),
            (
                long_key,
                b"This is a test using a larger than block-size key and a larger than block-size data. The key needs to be hashed before being used by the HMAC algorithm.".to_vec(),
                "9b09ffa71b942fcb27635fbcd5b0e944bfdc63644f0713938a7f51535c3a35e2",
            ),
        ];
        assert_eq!(cases.len(), 6);
        for (i, (key, data, want)) in cases.iter().enumerate() {
            assert_eq!(to_hex(&hmac_sha256(key, data)), *want, "case #{i}");
        }
    }

    #[test]
    fn rp2_digest_is_the_hexdigest_as_bytes() {
        for data in [&b""[..], b"abc", &[7u8; 64], &[9u8; 1000]] {
            let mut h = Sha256::default();
            h.update(data);
            let hexed = h.hexdigest();
            let mut g = Sha256::default();
            g.update(data);
            assert_eq!(to_hex(&g.digest()), hexed);
        }
        let mut g = Sha256::default();
        g.update(b"abc");
        assert_eq!(to_hex(&g.digest()), "ba7816bf8f01cfea414140de5dae2223b00361a396177a9cb410ff61f20015ad");
    }

    #[test]
    fn rp3_canonical_dialed_rows_are_the_vector() {
        let doc = vector();
        let list = rows(&doc, "canonical_dialed");
        assert!(list.len() >= 50);
        for row in list {
            let want = row.get("want").and_then(Value::as_str).map(str::to_string);
            assert_eq!(canonical_dialed(s(row, "url")), want, "{:?}", s(row, "url"));
        }
    }

    #[test]
    fn rp3_b_redact_userinfo_cuts_at_the_last_at_before_a_query_or_fragment() {
        // 비밀번호에 `/` · `?` · `#` · `@` 가 있어도 `***@` 앞은 남지 않는다
        for url in [
            "http://alice:pa/ss@192.0.2.10:8787",
            "http://alice:pa?ss@192.0.2.10:8787",
            "http://alice:pa#ss@192.0.2.10:8787",
            "http://alice:p@ss@192.0.2.10:8787",
            "http://alice:pa/ss/word@192.0.2.10:8787/x",
            "alice:pa/ss@192.0.2.10:8787",
        ] {
            let shown = redact_userinfo(url);
            assert!(shown.contains("***@192.0.2.10:8787"), "{url} -> {shown}");
            for secret in ["pa/ss", "pa?ss", "pa#ss", "p@ss", "alice", "word"] {
                assert!(!shown.contains(secret), "{url} -> {shown}");
            }
        }
        // `@` 가 없으면 그대로. `@` 가 어디에 있든 그 앞은 지운다(경로의 `@` 도 — 보여 주는 주소는
        // 서버 주소라 경로가 없고, 못 가르는 쪽은 지우는 쪽이 안전하다)
        assert_eq!(redact_userinfo("http://192.0.2.10:8787"), "http://192.0.2.10:8787");
        assert_eq!(redact_userinfo("http://192.0.2.10:8787/x"), "http://192.0.2.10:8787/x");
        assert_eq!(redact_userinfo("http://192.0.2.10:8787/a@b"), "http://***@b");
    }

    #[test]
    fn rp3_c_redact_userinfo_rows_are_the_shared_vector() {
        // 같은 줄을 Python `redact_userinfo` 도 시험한다 — 비밀번호의 `/` 도 같은 답이다
        let doc = vector();
        let rows = rows(&doc, "redact_userinfo");
        assert!(rows.iter().any(|r| r.get("url").and_then(Value::as_str) == Some("http://alice:pa/ss@h:8787")));
        for row in rows {
            let url = row.get("url").and_then(Value::as_str).unwrap();
            let want = row.get("want").and_then(Value::as_str).unwrap();
            assert_eq!(redact_userinfo(url), want, "{url}");
        }
    }

    #[test]
    fn rp4_classify_hello_rows_are_the_vector() {
        let doc = vector();
        let list = rows(&doc, "classify_hello");
        assert_eq!(list.len(), 37);
        for row in list {
            let status = match row.get("status") {
                Some(Value::Int(n)) => *n as u16,
                other => panic!("status: {other:?}"),
            };
            let parsed = body(row);
            let got = classify_hello(status, parsed.as_ref(), &hex(s(row, "k")), s(row, "pair_id"), s(row, "nonce"), s(row, "dialed"));
            assert_eq!(got.name(), s(row, "want"), "{}", id(row));
        }
    }

    #[test]
    fn rp5_verify_pair_reject_rows_are_the_vector() {
        let doc = vector();
        let list = rows(&doc, "verify_pair_reject");
        assert_eq!(list.len(), 19);
        let mut trues = 0;
        for row in list {
            let status = match row.get("status") {
                Some(Value::Int(n)) => *n as u16,
                other => panic!("status: {other:?}"),
            };
            let parsed = body(row);
            let got = verify_pair_reject(&hex(s(row, "k")), s(row, "method"), s(row, "path"), status, parsed.as_ref(), s(row, "nonce"), s(row, "sent_sha256"));
            let want = matches!(row.get("want"), Some(Value::Bool(true)));
            assert_eq!(got, want, "{}", id(row));
            trues += usize::from(want);
        }
        assert_eq!(trues, 6);
    }

    #[test]
    fn rp5_mac_equal_looks_at_the_length_then_every_byte() {
        let a = "a".repeat(64);
        assert!(mac_equal(a.as_bytes(), a.as_bytes()));
        for i in [0usize, 31, 32, 33, 63] {
            let mut b = a.clone().into_bytes();
            b[i] = b'b';
            assert!(!mac_equal(a.as_bytes(), &b), "byte {i}");
        }
        assert!(!mac_equal(a.as_bytes(), &a.as_bytes()[..63]));
        assert!(!mac_equal(&a.as_bytes()[..63], a.as_bytes()));
        assert!(mac_equal(b"", b""));
    }

    fn render(row: &Value) -> String {
        match s(row, "fn") {
            "hello" => {
                let status = match row.get("status") {
                    Some(Value::Int(n)) => *n as u16,
                    other => panic!("status: {other:?}"),
                };
                let verdict = match s(row, "verdict") {
                    "mismatch" => HelloVerdict::Mismatch,
                    "refused_address" => HelloVerdict::RefusedAddress,
                    "unavailable" => HelloVerdict::Unavailable,
                    _ => HelloVerdict::Other,
                };
                hello_sentence(verdict, status, s(row, "dialed"))
            }
            "pair" => {
                let args = row.get("args").expect("args");
                let text = |k: &str| args.get(k).and_then(Value::as_str);
                let int = |k: &str| args.get(k).and_then(Value::as_py_int).map(|n| n as i64);
                let a = SentenceArgs { n: int("n"), why: text("why"), pool: text("pool"), status: int("status"), code: text("code"), error: text("error") };
                pair_sentence(s(row, "kind"), s(row, "dialed"), &a).unwrap_or_else(|| panic!("no such sentence {}", s(row, "kind")))
            }
            "finishing" => {
                let n = row.get("n").and_then(Value::as_py_int).unwrap() as usize;
                finishing_sentence(s(row, "reason"), n)
            }
            _ => match s(row, "id") {
                "a2-none" => A2_NONE.to_string(),
                "a2-several" => A2_SEVERAL.to_string(),
                other => panic!("text row {other}"),
            },
        }
    }

    #[test]
    fn rp6_sentence_rows_are_the_vector() {
        let doc = vector();
        let list = rows(&doc, "sentences");
        assert_eq!(list.len(), 34);
        for row in list {
            assert_eq!(render(row), s(row, "want"), "{}", id(row));
        }
    }
}
