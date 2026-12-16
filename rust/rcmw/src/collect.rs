//! 잡 산출물 수집(M5u PR5, Python `collect.py` · `core/artifacts.py` · `remote_worker._policy_from_claim`
//! · `_disposition` · `_collect_artifacts` 의 짝, RW18 · F50).
//!
//! 워크스페이스를 지우기 전에 claim 에 얼린 정책의 글롭에 맞는 파일을 모아 불변 tar 한 묶음
//! (`<data>/artifacts/<잡>.<무작위>/bundle.tar`)을 만든다. 같은 입력이면 같은 바이트다 — 시각 · 소유자를
//! 고정한 GNU tar 로 Python `tarfile.open(..., format=GNU_FORMAT)` 과 바이트가 같다(벡터 `bundle`).
//!
//! 경계는 워크스페이스다. 수집기는 링크를 따르지 않고(일반 파일만, 하드 링크 여럿인 파일도 뺀다)
//! 조각마다 `openat(O_NOFOLLOW)` 로 닻을 내리며 연다. `.git` 은 보지 않는다. 상한(파일 수 · 바이트) ·
//! 예산(시간) · 이름 충돌이면 묶음째 버린다(`dropped`). 잡의 성공/실패는 여기서 바꾸지 않는다.
//!
//! 처분은 finish 에 싣는다. 묶음이 `ready` 면 보내는 스레드가 finish 앞에서 올리고, 못 올린 묶음은
//! `failed` + `upload_failed` 로 바꿔 보낸다 — `ready` 로 위장하지 않는다(F50).

#[cfg(unix)]
use std::ffi::CString;
use std::ffi::{OsStr, OsString};
use std::io::{self, Read, Write};
#[cfg(unix)]
use std::os::fd::{FromRawFd, OwnedFd};
#[cfg(unix)]
use std::os::unix::ffi::OsStrExt;
#[cfg(unix)]
use std::os::unix::fs::{MetadataExt, PermissionsExt};
use std::path::{Path, PathBuf};

#[cfg(windows)]
use crate::os::OsStrBytes;

/// Windows 의 이름은 UTF-16 이라 바이트로 오가는 이름은 늘 UTF-8 이다 — `OsStr::from_bytes` 의 자리
#[cfg(windows)]
trait OsStrFromBytes {
    fn from_bytes(b: &[u8]) -> &OsStr;
}

#[cfg(windows)]
impl OsStrFromBytes for OsStr {
    fn from_bytes(b: &[u8]) -> &OsStr {
        OsStr::new(std::str::from_utf8(b).unwrap_or("?"))
    }
}

use crate::outbox::json::{self, Value};

pub const READY: &str = "ready";
pub const EMPTY: &str = "empty";
pub const DROPPED: &str = "dropped";
pub const FAILED: &str = "failed";
pub const SKIPPED: &str = "skipped";
/// 묶음 파일 이름(Python `BUNDLE_NAME`)
pub const BUNDLE_NAME: &str = "bundle.tar";
/// 경로 조각 하나의 길이(UTF-8 바이트) · 경로 전체 길이
pub const MAX_COMPONENT_BYTES: usize = 255;
pub const MAX_PATH_LEN: usize = 4096;
const BLOCK: usize = 512;
const RECORD: usize = 10240;
const CHUNK: usize = 64 * 1024;

// ── 정책 (Python `ArtifactPolicy` · `_policy_from_claim`) ───────────────────

/// 잡 하나에 얼려 둔 수집 정책
#[derive(Debug, Clone, PartialEq)]
pub struct Policy {
    pub globs: Vec<String>,
    pub max_bytes: i128,
    pub max_files: i128,
    pub timeout_seconds: i128,
    pub cancel_timeout_seconds: i128,
    /// `always`(옛 동작이 기본) | `failure`
    pub collect_on: String,
}

impl Default for Policy {
    fn default() -> Policy {
        Policy {
            globs: Vec::new(),
            max_bytes: 1_073_741_824,
            max_files: 10_000,
            timeout_seconds: 60,
            cancel_timeout_seconds: 5,
            collect_on: "always".into(),
        }
    }
}

impl Policy {
    pub fn enabled(&self) -> bool {
        !self.globs.is_empty()
    }

    /// 그 종료 상태에서 모으나. `lost` 는 어느 설정에서도 안 모은다
    pub fn collects_for(&self, state: &str) -> bool {
        if !self.enabled() || state == "lost" {
            return false;
        }
        self.collect_on != "failure" || state != "succeeded" // mutcheck: rs-artifacts-collected-on-green
    }
}

/// Python `str(v)` 과 `int(x or default)` 의 짝
fn py_text(v: &Value) -> String {
    match v {
        Value::Str(s) => s.clone(),
        Value::Int(n) => n.to_string(),
        Value::Bool(true) => "True".into(),
        Value::Bool(false) => "False".into(),
        Value::Null => "None".into(),
        Value::Float(f) => json::py_float_repr(*f),
        Value::BigInt(s) => s.clone(),
        other => json::dumps_sorted(other),
    }
}

fn int_or(v: Option<&Value>, default: i128) -> i128 {
    match v {
        None | Some(Value::Null) | Some(Value::Bool(false)) => default,
        Some(Value::Int(0)) => default,
        Some(Value::Int(n)) => *n,
        Some(Value::Bool(true)) => 1,
        Some(Value::Float(f)) if *f == 0.0 => default,
        Some(Value::Float(f)) => f.trunc() as i128,
        Some(Value::Str(s)) if s.is_empty() => default,
        Some(Value::Str(s)) => s.trim().parse().unwrap_or(default),
        _ => default,
    }
}

/// claim 응답에 실려 온 얼린 정책. 서버가 안 보냈으면 산출물을 안 모은다
pub fn policy_from_claim(claimed: &Value) -> Option<Policy> {
    let raw = match claimed.get("artifacts") {
        Some(v @ Value::Object(_)) => v.clone(),
        _ => {
            let globs = claimed.get("preset").filter(|p| p.is_object()).and_then(|p| p.get("artifacts"));
            match globs {
                Some(Value::Array(a)) if !a.is_empty() => json::object(vec![("globs", Value::Array(a.clone()))]),
                _ => return None,
            }
        }
    };
    let globs = match raw.get("globs") {
        Some(Value::Array(a)) if !a.is_empty() => a.iter().map(py_text).collect(),
        _ => return None,
    };
    let d = Policy::default();
    let collect_on = match raw.get("collect_on") {
        None | Some(Value::Null) => d.collect_on.clone(),
        Some(Value::Str(s)) if s.is_empty() => d.collect_on.clone(),
        Some(v) => py_text(v),
    };
    Some(Policy {
        globs,
        max_bytes: int_or(raw.get("max_bytes"), d.max_bytes),
        max_files: int_or(raw.get("max_files"), d.max_files),
        timeout_seconds: int_or(raw.get("timeout_seconds"), d.timeout_seconds),
        cancel_timeout_seconds: int_or(raw.get("cancel_timeout_seconds"), d.cancel_timeout_seconds),
        collect_on,
    })
}

/// 수집을 열지 말지 정할 때 쓰는 예정 종료 상태(Python `prospective_state` — 워커는 `lost` 를 넘기지
/// 않는다)
pub fn prospective_state(rc: Option<i32>, cancelled: bool, timed_out: bool) -> &'static str {
    if cancelled {
        return "cancelled";
    }
    if timed_out {
        return "timed_out";
    }
    if rc == Some(0) { "succeeded" } else { "failed" }
}

// ── 글롭 (Python `compile_globs` — 뿌리 기준 전체 일치) ───────────────────────

#[derive(Debug, Clone, PartialEq)]
enum Tok {
    Lit(char),
    /// `[^/]*`
    Star,
    /// `[^/]`
    One,
    /// `(?:.*/)?` — `**/`
    AnyDirs,
    /// `.*` — `**`(줄바꿈 빼고)
    Any,
    Class { neg: bool, items: Vec<(char, char)> },
}

/// Python `snapshot._glob_to_regex` 와 같은 뜻의 토큰
fn compile(pattern: &str) -> Vec<Tok> {
    let c: Vec<char> = pattern.chars().collect();
    let mut out = Vec::new();
    let mut i = 0;
    while i < c.len() {
        match c[i] {
            '*' if c.get(i + 1) == Some(&'*') => {
                if c.get(i + 2) == Some(&'/') {
                    out.push(Tok::AnyDirs);
                    i += 3;
                } else {
                    out.push(Tok::Any);
                    i += 2;
                }
                continue;
            }
            '*' => out.push(Tok::Star),
            '?' => out.push(Tok::One),
            '[' => match c[i + 1..].iter().position(|x| *x == ']') {
                None => out.push(Tok::Lit('[')),
                Some(off) => {
                    let body: Vec<char> = c[i + 1..i + 1 + off].to_vec();
                    let (neg, body) = match body.first() {
                        Some('!') | Some('^') => (true, body[1..].to_vec()),
                        _ => (false, body),
                    };
                    let mut items = Vec::new();
                    let mut k = 0;
                    while k < body.len() {
                        if k + 2 < body.len() && body[k + 1] == '-' {
                            items.push((body[k], body[k + 2]));
                            k += 3;
                        } else {
                            items.push((body[k], body[k]));
                            k += 1;
                        }
                    }
                    out.push(Tok::Class { neg, items });
                    i += off + 1;
                }
            },
            '\\' if i + 1 < c.len() => {
                out.push(Tok::Lit(c[i + 1]));
                i += 1;
            }
            ch => out.push(Tok::Lit(ch)),
        }
        i += 1;
    }
    out
}

const SLASH: u32 = '/' as u32;
const NEWLINE: u32 = '\n' as u32;

/// 경로를 Python 의 문자열로 본 코드 포인트들. UTF-8 이 아닌 바이트 하나는 surrogateescape 처럼
/// U+DC80..U+DCFF 하나다(`os.fsdecode` 와 같은 꼴). 정렬 · 글롭 · 충돌은 이 순서와 글자로 본다 —
/// 바이트 순서와 다르다(U+DCxx 는 U+E000 앞이지만 0xFF 는 0xEE 뒤다, P6-1 G1)
pub fn py_chars(raw: &[u8]) -> Vec<u32> {
    let mut out = Vec::with_capacity(raw.len());
    for chunk in raw.utf8_chunks() {
        out.extend(chunk.valid().chars().map(u32::from));
        out.extend(chunk.invalid().iter().map(|b| 0xDC00 + u32::from(*b))); // mutcheck: rs-artifact-name-escape-lossy
    }
    out
}

fn matches_at(toks: &[Tok], s: &[u32], memo: &mut std::collections::HashSet<(usize, usize)>) -> bool {
    fn go(t: &[Tok], ti: usize, s: &[u32], si: usize, memo: &mut std::collections::HashSet<(usize, usize)>) -> bool {
        if ti == t.len() {
            return si == s.len();
        }
        if memo.contains(&(ti, si)) {
            return false;
        }
        let ok = match &t[ti] {
            Tok::Lit(c) => si < s.len() && s[si] == u32::from(*c) && go(t, ti + 1, s, si + 1, memo),
            Tok::One => si < s.len() && s[si] != SLASH && go(t, ti + 1, s, si + 1, memo),
            Tok::Class { neg, items } => {
                si < s.len() && {
                    let hit = items.iter().any(|(a, b)| u32::from(*a) <= s[si] && s[si] <= u32::from(*b));
                    hit != *neg
                } && go(t, ti + 1, s, si + 1, memo)
            }
            Tok::Star => {
                let mut j = si;
                loop {
                    if go(t, ti + 1, s, j, memo) {
                        break true;
                    }
                    if j >= s.len() || s[j] == SLASH {
                        break false;
                    }
                    j += 1;
                }
            }
            Tok::Any => {
                let mut j = si;
                loop {
                    if go(t, ti + 1, s, j, memo) {
                        break true;
                    }
                    if j >= s.len() || s[j] == NEWLINE {
                        break false;
                    }
                    j += 1;
                }
            }
            Tok::AnyDirs => {
                // 빈 것, 또는 `.*/` — 줄바꿈 없는 글자들 뒤 `/` 로 끝나는 앞부분
                if go(t, ti + 1, s, si, memo) {
                    true
                } else {
                    let mut j = si;
                    let mut found = false;
                    while j < s.len() && s[j] != NEWLINE {
                        if s[j] == SLASH && go(t, ti + 1, s, j + 1, memo) {
                            found = true;
                            break;
                        }
                        j += 1;
                    }
                    found
                }
            }
        };
        if !ok {
            memo.insert((ti, si));
        }
        ok
    }
    go(toks, 0, s, 0, memo)
}

/// 글롭 하나가 그 상대 경로 전체와 맞나
pub fn glob_match(pattern: &str, path: &str) -> bool {
    let toks = compile(pattern);
    let s: Vec<u32> = path.chars().map(u32::from).collect();
    matches_at(&toks, &s, &mut std::collections::HashSet::new())
}

// ── 경로 · 충돌 ──────────────────────────────────────────────────────────────

/// 묶음에 담을 상대 경로 하나를 검사한다(Python `check_path`) — 정규형만 받는다
pub fn check_path(path: &str) -> Result<(), String> {
    if path.is_empty() {
        return Err("artifact path must be a non-empty string".into());
    }
    if path.chars().count() > MAX_PATH_LEN {
        return Err(format!("artifact path longer than {MAX_PATH_LEN}"));
    }
    if path.contains('\0') || path.contains('\\') {
        return Err("artifact path has NUL or backslash".into());
    }
    if path.starts_with('/') {
        return Err("artifact path is absolute".into());
    }
    let parts: Vec<&str> = path.split('/').collect();
    if parts.iter().any(|p| p.is_empty() || *p == "." || *p == "..") {
        return Err("artifact path has empty, '.' or '..' components".into());
    }
    if parts.contains(&".git") {
        return Err("artifact path names .git".into());
    }
    if parts.iter().any(|p| p.len() > MAX_COMPONENT_BYTES) {
        return Err(format!("artifact path component longer than {MAX_COMPONENT_BYTES} bytes"));
    }
    Ok(())
}

/// 한글 음절 조합(유니코드 NFC 의 한글 몫 — 자모 L+V(+T) 를 음절 하나로). macOS 가 NFD 로 돌려주는
/// 한글 이름을 NFC 이름과 같은 것으로 본다
fn compose_hangul(s: &str) -> String {
    const SBASE: u32 = 0xAC00;
    const LBASE: u32 = 0x1100;
    const VBASE: u32 = 0x1161;
    const TBASE: u32 = 0x11A7;
    const LCOUNT: u32 = 19;
    const VCOUNT: u32 = 21;
    const TCOUNT: u32 = 28;
    let mut out: Vec<char> = Vec::new();
    for ch in s.chars() {
        let c = ch as u32;
        if let Some(last) = out.last().copied() {
            let l = last as u32;
            if (LBASE..LBASE + LCOUNT).contains(&l) && (VBASE..VBASE + VCOUNT).contains(&c) {
                let syl = SBASE + ((l - LBASE) * VCOUNT + (c - VBASE)) * TCOUNT;
                *out.last_mut().unwrap() = char::from_u32(syl).unwrap_or(ch);
                continue;
            }
            if (SBASE..SBASE + 11172).contains(&l) && (l - SBASE) % TCOUNT == 0 && (TBASE + 1..TBASE + TCOUNT).contains(&c) {
                *out.last_mut().unwrap() = char::from_u32(l + (c - TBASE)).unwrap_or(ch);
                continue;
            }
        }
        out.push(ch);
    }
    out.into_iter().collect()
}

/// 이름을 접는 파일 시스템이 같다고 볼 형태(Python `collision_key` — NFC 뒤 casefold)
pub fn collision_key(path: &str) -> String {
    compose_hangul(path).to_lowercase()
}

/// 코드 포인트 열의 접은 열쇠. 짝 없는 surrogate(escape 된 바이트)는 Python 의 NFC · casefold 처럼
/// 그대로 두고, 그 앞뒤의 글자 덩어리만 접는다 — surrogate 는 조합을 끊는 시작 글자다
fn collision_key_cp(cps: &[u32]) -> Vec<u32> {
    let mut out = Vec::with_capacity(cps.len());
    let mut run = String::new();
    let flush = |run: &mut String, out: &mut Vec<u32>| {
        out.extend(collision_key(run).chars().map(u32::from));
        run.clear();
    };
    for &c in cps {
        match char::from_u32(c) {
            Some(ch) => run.push(ch),
            None => {
                flush(&mut run, &mut out);
                out.push(c);
            }
        }
    }
    flush(&mut run, &mut out);
    out
}

/// 접은 열쇠 둘이 겹치나 — 같은 이름이거나 한쪽이 다른 쪽의 디렉터리 접두다
fn clash(a: &[u32], b: &[u32]) -> bool {
    let under = |x: &[u32], y: &[u32]| y.len() > x.len() && y[..x.len()] == *x && y[x.len()] == SLASH;
    a == b || under(a, b) || under(b, a) // mutcheck: rs-artifact-collision-missed
}

/// 접었을 때 겹치는 짝의 수(바이트 이름 — Python 이 surrogateescape 로 푼 문자열로 본다)
fn clash_count(rels: &[Vec<u8>]) -> usize {
    let keys: Vec<Vec<u32>> = rels.iter().map(|r| collision_key_cp(&py_chars(r))).collect();
    let mut n = 0;
    for i in 0..keys.len() {
        for j in i + 1..keys.len() {
            n += usize::from(clash(&keys[i], &keys[j]));
        }
    }
    n
}

/// 접었을 때 겹치는 경로 짝 — 같은 이름과 디렉터리 접두를 둘 다 본다
pub fn collisions(paths: &[String]) -> Vec<(String, String)> {
    let keys: Vec<Vec<u32>> = paths.iter().map(|p| collision_key_cp(&py_chars(p.as_bytes()))).collect();
    let mut out = Vec::new();
    for i in 0..paths.len() {
        for j in i + 1..paths.len() {
            if clash(&keys[i], &keys[j]) {
                let mut pair = [paths[i].clone(), paths[j].clone()];
                pair.sort();
                out.push((pair[0].clone(), pair[1].clone()));
            }
        }
    }
    out.sort();
    out
}

// ── sha256 (흘려 가며) ───────────────────────────────────────────────────────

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

/// 흘려 넣는 sha256(`hashlib.sha256().update(...)`) — 기가 단위 묶음을 메모리에 올리지 않는다
pub struct Sha256 {
    h: [u32; 8],
    buf: Vec<u8>,
    len: u64,
}

impl Default for Sha256 {
    fn default() -> Sha256 {
        Sha256 {
            h: [0x6a09e667, 0xbb67ae85, 0x3c6ef372, 0xa54ff53a, 0x510e527f, 0x9b05688c, 0x1f83d9ab, 0x5be0cd19],
            buf: Vec::with_capacity(64),
            len: 0,
        }
    }
}

impl Sha256 {
    fn block(&mut self, block: &[u8]) {
        let mut w = [0u32; 64];
        for (i, word) in block.chunks(4).enumerate() {
            w[i] = u32::from_be_bytes([word[0], word[1], word[2], word[3]]);
        }
        for i in 16..64 {
            let s0 = w[i - 15].rotate_right(7) ^ w[i - 15].rotate_right(18) ^ (w[i - 15] >> 3);
            let s1 = w[i - 2].rotate_right(17) ^ w[i - 2].rotate_right(19) ^ (w[i - 2] >> 10);
            w[i] = w[i - 16].wrapping_add(s0).wrapping_add(w[i - 7]).wrapping_add(s1);
        }
        let [mut a, mut b, mut c, mut d, mut e, mut f, mut g, mut hh] = self.h;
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
        for (slot, v) in self.h.iter_mut().zip([a, b, c, d, e, f, g, hh]) {
            *slot = slot.wrapping_add(v);
        }
    }

    pub fn update(&mut self, mut data: &[u8]) {
        self.len += data.len() as u64;
        if !self.buf.is_empty() {
            let take = (64 - self.buf.len()).min(data.len());
            self.buf.extend_from_slice(&data[..take]);
            data = &data[take..];
            if self.buf.len() == 64 {
                let b = std::mem::take(&mut self.buf);
                self.block(&b);
            }
        }
        while data.len() >= 64 {
            self.block(&data[..64]);
            data = &data[64..];
        }
        self.buf.extend_from_slice(data);
    }

    /// 32바이트를 그대로 준다(M13 — HMAC 이 `hexdigest` 를 다시 풀지 않는다)
    pub fn digest(mut self) -> [u8; 32] {
        let bits = self.len.wrapping_mul(8);
        let mut tail = std::mem::take(&mut self.buf);
        tail.push(0x80);
        while tail.len() % 64 != 56 {
            tail.push(0);
        }
        tail.extend_from_slice(&bits.to_be_bytes());
        for b in tail.chunks(64) {
            self.block(b);
        }
        let mut out = [0u8; 32];
        for (chunk, word) in out.chunks_mut(4).zip(self.h) {
            chunk.copy_from_slice(&word.to_be_bytes());
        }
        out
    }

    pub fn hexdigest(mut self) -> String {
        let bits = self.len.wrapping_mul(8);
        let mut tail = std::mem::take(&mut self.buf);
        tail.push(0x80);
        while tail.len() % 64 != 56 {
            tail.push(0);
        }
        tail.extend_from_slice(&bits.to_be_bytes());
        for b in tail.chunks(64) {
            self.block(b);
        }
        self.h.iter().map(|x| format!("{x:08x}")).collect()
    }
}

/// 파일 하나의 sha256(흘려 가며)
pub fn file_sha256(path: &Path) -> io::Result<String> {
    let mut f = std::fs::File::open(path)?;
    let mut h = Sha256::default();
    let mut buf = vec![0u8; CHUNK];
    loop {
        let n = f.read(&mut buf)?;
        if n == 0 {
            break;
        }
        h.update(&buf[..n]);
    }
    Ok(h.hexdigest())
}

// ── tar (Python `tarfile` GNU_FORMAT) ────────────────────────────────────────

/// Python `tarfile.itn` — 8진 + NUL, 넘치면 GNU base-256
fn itn(n: u64, digits: usize) -> Vec<u8> {
    if n < 8u64.saturating_pow((digits - 1) as u32) {
        let mut v = format!("{:0width$o}", n, width = digits - 1).into_bytes();
        v.push(0);
        return v;
    }
    let mut v = vec![0u8; digits];
    let mut x = n;
    for i in (1..digits).rev() {
        v[i] = (x & 0xff) as u8;
        x >>= 8;
    }
    v[0] = 0x80;
    v
}

/// Python `tarfile.stn` — 자르고 NUL 로 채운다
fn stn(s: &[u8], len: usize) -> Vec<u8> {
    let mut v = s[..s.len().min(len)].to_vec();
    v.resize(len, 0);
    v
}

/// 헤더 블록 하나(Python `_create_header`). `magic` 은 GNU 의 `ustar  \0`
fn header(name: &[u8], mode: u32, size: u64, kind: u8) -> [u8; BLOCK] {
    let mut parts = Vec::with_capacity(BLOCK);
    parts.extend(stn(name, 100));
    parts.extend(itn(u64::from(mode & 0o7777), 8));
    parts.extend(itn(0, 8));
    parts.extend(itn(0, 8));
    parts.extend(itn(size, 12));
    parts.extend(itn(0, 12));
    parts.extend(b"        ");
    parts.push(kind);
    parts.extend(stn(b"", 100));
    parts.extend(b"ustar  \0");
    parts.extend(stn(b"", 32));
    parts.extend(stn(b"", 32));
    // 장치 번호 칸은 장치 파일에만 숫자가 든다 — 다른 멤버는 NUL(CPython 3.11.15 `_create_header`)
    parts.extend(stn(b"", 8));
    parts.extend(stn(b"", 8));
    parts.extend(stn(b"", 155));
    let mut block = [0u8; BLOCK];
    block[..parts.len()].copy_from_slice(&parts);
    let sum: u32 = block.iter().map(|b| u32::from(*b)).sum();
    let chk = format!("{sum:06o}\0");
    block[148..155].copy_from_slice(chk.as_bytes());
    block
}

/// 멤버 하나의 머리(긴 이름은 `././@LongLink` 머리와 이름 블록을 앞에)
pub fn member_head(name: &str, mode: u32, size: u64) -> Vec<u8> {
    let raw = name.as_bytes();
    let mut out = Vec::new();
    if raw.len() > 100 {
        let mut long = raw.to_vec();
        long.push(0);
        out.extend_from_slice(&header(b"././@LongLink", 0, long.len() as u64, b'L'));
        out.extend_from_slice(&long);
        out.resize(out.len().div_ceil(BLOCK) * BLOCK, 0);
    }
    out.extend_from_slice(&header(raw, mode, size, b'0'));
    out
}

// ── 열기 (링크를 따르지 않고) ────────────────────────────────────────────────

#[cfg(unix)]
fn cstr(s: &str) -> io::Result<CString> {
    CString::new(s).map_err(|_| io::Error::new(io::ErrorKind::InvalidInput, "NUL in a path"))
}

/// 워크스페이스 안의 일반 파일 하나를 링크를 따르지 않고 연다(Python `open_anchored`). 뿌리 fd 에서
/// 조각마다 `openat(O_NOFOLLOW)` 로 내려간다 — 검사한 부모가 그사이 심볼릭 링크로 바뀌어도 못 나간다
#[cfg(unix)]
pub fn open_anchored(root: &Path, rel: &str) -> io::Result<std::fs::File> {
    check_path(rel).map_err(|m| io::Error::new(io::ErrorKind::InvalidInput, m))?;
    let root_c = CString::new(root.as_os_str().as_bytes()).map_err(|_| io::Error::new(io::ErrorKind::InvalidInput, "NUL"))?;
    // SAFETY: NUL 로 끝나는 경로 · 돌려받은 fd 는 OwnedFd 가 닫는다
    let first = unsafe { libc::open(root_c.as_ptr(), libc::O_RDONLY | libc::O_DIRECTORY | libc::O_CLOEXEC) };
    if first < 0 {
        return Err(io::Error::last_os_error());
    }
    let mut dir = unsafe { OwnedFd::from_raw_fd(first) };
    let parts: Vec<&str> = rel.split('/').collect();
    use std::os::fd::AsRawFd;
    for part in &parts[..parts.len() - 1] {
        let c = cstr(part)?;
        // SAFETY: 위와 같다
        let fd = unsafe { libc::openat(dir.as_raw_fd(), c.as_ptr(), libc::O_RDONLY | libc::O_DIRECTORY | libc::O_NOFOLLOW | libc::O_CLOEXEC) };
        if fd < 0 {
            return Err(io::Error::last_os_error());
        }
        dir = unsafe { OwnedFd::from_raw_fd(fd) };
    }
    let c = cstr(parts[parts.len() - 1])?;
    // SAFETY: 위와 같다. 마지막은 O_NONBLOCK — FIFO 를 열 때 쓰는 쪽을 기다리지 않는다
    let fd = unsafe { libc::openat(dir.as_raw_fd(), c.as_ptr(), libc::O_RDONLY | libc::O_NOFOLLOW | libc::O_NONBLOCK | libc::O_CLOEXEC) }; // mutcheck: rs-artifact-open-follows-links
    if fd < 0 {
        return Err(io::Error::last_os_error());
    }
    let file = unsafe { std::fs::File::from_raw_fd(fd) };
    if !file.metadata()?.is_file() {
        return Err(io::Error::new(io::ErrorKind::InvalidInput, "artifact is not a regular file"));
    }
    Ok(file)
}

/// 링크를 따르지 않고 연다(Windows 짝). 뿌리에서 조각마다 내려가며 앞 조각의 핸들을 쥔 채 다음 조각을 연다 —
/// 조각마다 재분석 지점(심볼릭 링크 · 정션)이면 거절한다(`os::open_nofollow`). 끝은 일반 파일이어야 한다
#[cfg(windows)]
pub fn open_anchored(root: &Path, rel: &str) -> io::Result<std::fs::File> {
    check_path(rel).map_err(|m| io::Error::new(io::ErrorKind::InvalidInput, m))?;
    let mut held = vec![crate::os::open_nofollow_held(root)?];
    let mut path = root.to_path_buf();
    let parts: Vec<&str> = rel.split('/').collect();
    for (i, part) in parts.iter().enumerate() {
        path.push(part);
        // 끝이 아닌 조각은 폴더이고 쥔 채로 내려간다 — 삭제 공유를 주지 않아 쥐는 동안 옮기지 못한다
        let last = i + 1 == parts.len();
        let file = if last { crate::os::open_nofollow(&path) } else { crate::os::open_nofollow_held(&path) }?; // mutcheck: rs-artifact-open-follows-links-windows
        if last {
            if !file.metadata()?.is_file() {
                return Err(io::Error::new(io::ErrorKind::InvalidInput, "artifact is not a regular file"));
            }
            return Ok(file);
        }
        if !file.metadata()?.is_dir() {
            return Err(io::Error::new(io::ErrorKind::InvalidInput, "a parent of the artifact is not a folder"));
        }
        held.push(file);
    }
    Err(io::Error::new(io::ErrorKind::InvalidInput, "empty artifact path"))
}

/// tar 머리에 쓰는 모드 — 실행 비트가 하나라도 있으면 0o755. Windows 에는 그 비트가 없다
#[cfg(unix)]
fn file_mode(meta: &std::fs::Metadata) -> u32 {
    if meta.permissions().mode() & 0o111 != 0 { 0o755 } else { 0o644 }
}

#[cfg(windows)]
fn file_mode(_meta: &std::fs::Metadata) -> u32 {
    0o644
}

/// 하드 링크 수. Windows 는 이 값을 싼 값으로 못 얻어 1 로 둔다(링크 거르기는 R2)
#[cfg(unix)]
fn link_count(m: &std::fs::Metadata) -> u64 {
    m.nlink()
}

#[cfg(windows)]
fn link_count(_m: &std::fs::Metadata) -> u64 {
    1
}

// ── 수집 ─────────────────────────────────────────────────────────────────────

/// 수집 한 번의 결과(Python `CollectResult`). `reason_args` 는 공개되므로 수치만 담는다
#[derive(Debug, Clone, PartialEq, Default)]
pub struct CollectResult {
    pub state: &'static str,
    pub file_count: usize,
    pub total_bytes: u64,
    pub skipped_count: u64,
    pub bundle_sha256: Option<String>,
    pub bundle_path: Option<PathBuf>,
    pub reason_code: Option<&'static str>,
    pub reason_args: Option<Value>,
    /// Python 에서 `collect` 밖으로 새는 예외의 이름(`_collect_artifacts` 가 한 줄로 남긴다)
    pub raised: Option<&'static str>,
}

impl CollectResult {
    pub fn of(state: &'static str, reason: Option<&'static str>) -> CollectResult {
        CollectResult { state, reason_code: reason, ..CollectResult::default() }
    }
}

/// finish 에 싣는 구조화된 처분(Python `_disposition`)
pub fn disposition(r: &CollectResult) -> Value {
    json::object(vec![
        ("state", Value::Str(r.state.into())),
        ("bundle_sha256", json::opt_str(r.bundle_sha256.as_deref())),
        ("file_count", Value::Int(r.file_count as i128)),
        ("total_bytes", Value::Int(i128::from(r.total_bytes))),
        ("skipped_count", Value::Int(i128::from(r.skipped_count))),
        ("reason_code", json::opt_str(r.reason_code)),
        ("reason_args", r.reason_args.clone().unwrap_or(Value::Null)),
    ])
}

/// 수집이 걷는 파일 시스템. 진짜 파일 시스템과 시험의 가짜 목록이 같은 걷기를 지난다 — macOS(APFS)
/// 는 UTF-8 이 아닌 이름을 만들 수 없어서 그 이름의 걷기는 가짜 목록으로 시험한다(P6-1 G1)
pub trait Walk {
    /// 폴더 하나의 항목: (이름, 링크를 따라가면 폴더인가, 심볼릭 링크인가). 못 읽으면 Err
    fn list(&self, dir: &Path) -> io::Result<Vec<(OsString, bool, bool)>>;
    /// 링크를 따르지 않는 stat: (일반 파일인가, 링크 수, 크기)
    fn lstat(&self, path: &Path) -> io::Result<(bool, u64, u64)>;
}

/// 진짜 파일 시스템
pub struct RealFs;

impl Walk for RealFs {
    fn list(&self, dir: &Path) -> io::Result<Vec<(OsString, bool, bool)>> {
        let mut out = Vec::new();
        for e in std::fs::read_dir(dir)?.flatten() {
            // os.walk 는 scandir 의 is_dir()(링크를 따른다)로 가른다
            let is_dir = std::fs::metadata(e.path()).is_ok_and(|m| m.is_dir());
            let link = e.file_type().is_ok_and(|t| t.is_symlink());
            out.push((e.file_name(), is_dir, link));
        }
        Ok(out)
    }

    fn lstat(&self, path: &Path) -> io::Result<(bool, u64, u64)> {
        let m = std::fs::symlink_metadata(path)?;
        Ok((m.is_file(), link_count(&m), m.len()))
    }
}

/// 이름 바이트를 Python 의 정렬 순서(코드 포인트)로 줄 세운다
fn py_sort(names: &mut [Vec<u8>]) {
    names.sort_by_cached_key(|n| py_chars(n)); // mutcheck: rs-artifact-names-in-byte-order
}

/// 글롭에 맞는 후보를 걸으며 예산을 본다(Python `_budgeted_candidates`). 넘으면 `(None, 건너뛴 수)`.
/// 이름은 바이트 그대로 다룬다 — 문자열로 바꿔 경로를 다시 만들면 UTF-8 이 아닌 폴더 · 파일을 못
/// 연다(P6-1 G1). 경로는 받은 이름(`OsStr`)으로 잇고, 글롭은 Python 이 푼 코드 포인트로 맞춘다
fn candidates(fs: &dyn Walk, workspace: &Path, policy: &Policy, clock: &dyn Fn() -> f64, deadline: f64) -> (Option<Vec<Vec<u8>>>, u64) {
    let globs: Vec<Vec<Tok>> = policy.globs.iter().map(|g| compile(g)).collect();
    let mut matched: Vec<Vec<u8>> = Vec::new();
    let mut skipped = 0u64;
    let mut stack: Vec<(PathBuf, Vec<u8>)> = vec![(workspace.to_path_buf(), Vec::new())];
    while let Some((dir, prefix)) = stack.pop() {
        let Ok(entries) = fs.list(&dir) else { continue };
        let mut dirs = Vec::new();
        let mut files = Vec::new();
        for (raw, is_dir, link) in entries {
            let name = raw.as_bytes().to_vec();
            // 폴더를 가리키는 링크는 폴더 쪽에 들고 들어가지 않는다(followlinks=False)
            if is_dir {
                if name != b".git" && !link {
                    dirs.push(name);
                }
            } else {
                files.push(name);
            }
        }
        py_sort(&mut files);
        for name in files {
            let mut rel = prefix.clone();
            rel.extend_from_slice(&name);
            let chars = py_chars(&rel);
            if !globs.iter().any(|t| matches_at(t, &chars, &mut std::collections::HashSet::new())) {
                continue;
            }
            if clock() > deadline { // mutcheck: rs-artifact-budget-ignored
                return (None, skipped);
            }
            match fs.lstat(&dir.join(OsStr::from_bytes(&name))) {
                Ok((true, nlink, _)) if nlink <= 1 => matched.push(rel), // mutcheck: rs-artifact-collects-a-link
                _ => skipped += 1,
            }
        }
        py_sort(&mut dirs);
        // 위에서부터 차례로 — 스택이라 거꾸로 넣는다
        for name in dirs.into_iter().rev() {
            let mut sub = prefix.clone();
            sub.extend_from_slice(&name);
            sub.push(b'/');
            stack.push((dir.join(OsStr::from_bytes(&name)), sub)); // mutcheck: rs-artifact-dir-name-lossy
        }
    }
    py_sort(&mut matched);
    (Some(matched), skipped)
}

/// 묶음을 쓰다 멈춘 까닭. `Raised` 는 Python 에서 `collect` 밖으로 새는 예외다 — `_collect_artifacts`
/// 가 받아 `failed` + `upload_failed` 와 그 예외 이름 한 줄로 끝낸다
#[derive(Debug)]
enum WriteError {
    Io(#[allow(dead_code)] io::Error),
    Raised(&'static str),
}

impl From<io::Error> for WriteError {
    fn from(e: io::Error) -> WriteError {
        WriteError::Io(e)
    }
}

/// 묶음 안의 이름(Python `check_path` 의 순서). 경로 규칙을 어기면 Python 처럼 `PolicyError` 다 —
/// `collect` 가 받는 `ArtifactError` · `OSError` 가 아니라서 `unsafe_path` 가 되지 않고 `collect` 밖으로
/// 샌다(P6-2 G7). UTF-8 이 아니면 Python 의 문자열은 짝 없는 surrogate 를 품는다 — 앞의 규칙(길이 ·
/// NUL 이나 역슬래시 · 절대 경로 · 빈 조각과 `.` `..` · `.git`)에 걸리면 `PolicyError` 이고, 아니면
/// 조각마다 하는 `encode("utf-8")` 이 `UnicodeEncodeError` 를 낸다
fn member_name(raw: &[u8]) -> Result<&str, WriteError> {
    let policy = || WriteError::Raised("PolicyError"); // mutcheck: rs-artifact-policy-error-dropped
    if let Ok(s) = std::str::from_utf8(raw) {
        return check_path(s).map(|()| s).map_err(|_| policy());
    }
    let chars = py_chars(raw);
    let parts: Vec<&[u8]> = raw.split(|b| *b == b'/').collect();
    if chars.len() > MAX_PATH_LEN || raw.contains(&0) || raw.contains(&b'\\') || raw.first() == Some(&b'/') {
        return Err(policy());
    }
    if parts.iter().any(|p| p.is_empty() || *p == b"." || *p == b"..") || parts.contains(&&b".git"[..]) {
        return Err(policy());
    }
    for part in parts {
        if std::str::from_utf8(part).is_err() {
            return Err(WriteError::Raised("UnicodeEncodeError"));
        }
        if part.len() > MAX_COMPONENT_BYTES {
            return Err(policy());
        }
    }
    Err(WriteError::Raised("UnicodeEncodeError"))
}

/// 고른 파일을 tar 로 쓴다 — 같은 입력이면 같은 바이트(시각 · 소유자 고정). (파일 수, 원본 바이트)
fn write_bundle(workspace: &Path, rels: &[Vec<u8>], dest: &Path) -> Result<(usize, u64), WriteError> {
    let out = std::fs::File::create(dest)?;
    let mut w = io::BufWriter::with_capacity(CHUNK, out);
    let mut written: u64 = 0;
    let mut total = 0u64;
    for raw in rels {
        let rel = member_name(raw)?;
        let mut f = open_anchored(workspace, rel)?;
        let meta = f.metadata()?;
        let mode = file_mode(&meta);
        let size = meta.len();
        let head = member_head(rel, mode, size);
        w.write_all(&head)?;
        written += head.len() as u64;
        let copied = io::copy(&mut (&mut f).take(size), &mut w)?;
        if copied != size {
            return Err(io::Error::new(io::ErrorKind::UnexpectedEof, "unexpected end of data").into());
        }
        written += size;
        let pad = (BLOCK - (size as usize % BLOCK)) % BLOCK;
        w.write_all(&vec![0u8; pad])?;
        written += pad as u64;
        total += size;
    }
    // 끝의 0 블록 둘, 그리고 레코드(20 × 512)까지 채운다(Python `TarFile.close`)
    w.write_all(&[0u8; BLOCK * 2])?;
    written += (BLOCK * 2) as u64;
    let rem = (written % RECORD as u64) as usize;
    if rem != 0 {
        w.write_all(&vec![0u8; RECORD - rem])?;
    }
    w.flush()?;
    w.get_ref().sync_all()?;
    Ok((rels.len(), total))
}

/// 워크스페이스에서 산출물을 모아 `staging` 에 불변 tar 를 만든다(Python `collect`). 실행이 없었으면
/// `skipped`, 맞는 것이 없으면 `empty`, 상한 · 예산 · 충돌은 `dropped` 다
pub fn collect(workspace: &Path, policy: &Policy, staging: &Path, clock: &dyn Fn() -> f64, budget_seconds: Option<i128>) -> CollectResult {
    collect_in(&RealFs, workspace, policy, staging, clock, budget_seconds)
}

/// `collect` 를 주어진 파일 시스템 목록으로
pub fn collect_in(fs: &dyn Walk, workspace: &Path, policy: &Policy, staging: &Path, clock: &dyn Fn() -> f64, budget_seconds: Option<i128>) -> CollectResult {
    if !policy.enabled() {
        return CollectResult::of(EMPTY, Some("no_match"));
    }
    if !workspace.is_dir() {
        return CollectResult::of(SKIPPED, Some("not_run"));
    }
    let budget = budget_seconds.unwrap_or(policy.timeout_seconds);
    let deadline = clock() + budget as f64;
    let (matched, skipped) = candidates(fs, workspace, policy, clock, deadline);
    let Some(matched) = matched else {
        return CollectResult {
            state: DROPPED,
            skipped_count: skipped,
            reason_code: Some("timed_out"),
            reason_args: Some(json::object(vec![("seconds", Value::Int(budget))])),
            ..CollectResult::default()
        };
    };
    if matched.is_empty() {
        // 맞긴 맞았는데 전부 일반 파일이 아니었으면 `no_match` 는 거짓이다 — 건너뛴 수가 사정이다
        let reason = if skipped > 0 { None } else { Some("no_match") };
        return CollectResult { state: EMPTY, skipped_count: skipped, reason_code: reason, ..CollectResult::default() };
    }
    if matched.len() as i128 > policy.max_files {
        let args = json::object(vec![("limit", Value::Int(policy.max_files)), ("seen", Value::Int(matched.len() as i128))]);
        return CollectResult { state: DROPPED, skipped_count: skipped, reason_code: Some("over_files"), reason_args: Some(args), ..CollectResult::default() };
    }
    let mut seen: i128 = 0;
    for rel in &matched {
        if let Ok((_, _, size)) = fs.lstat(&workspace.join(OsStr::from_bytes(rel))) {
            seen += i128::from(size);
        }
        if seen > policy.max_bytes { // mutcheck: rs-artifact-over-bytes-kept
            let args = json::object(vec![("limit", Value::Int(policy.max_bytes)), ("seen", Value::Int(seen))]);
            return CollectResult { state: DROPPED, skipped_count: skipped, reason_code: Some("over_bytes"), reason_args: Some(args), ..CollectResult::default() };
        }
    }
    let clashes = clash_count(&matched);
    if clashes > 0 {
        // 「충돌 빼고 전부」는 없다 — 하나라도 겹치면 묶음째 버린다
        let args = json::object(vec![("pairs", Value::Int(clashes as i128))]);
        return CollectResult { state: DROPPED, skipped_count: skipped, reason_code: Some("path_conflict"), reason_args: Some(args), ..CollectResult::default() };
    }
    let dest = staging.join(BUNDLE_NAME);
    let (count, total) = match write_bundle(workspace, &matched, &dest) {
        Ok(x) => x,
        Err(WriteError::Raised(class)) => {
            // Python 은 쓰다 만 묶음을 스풀에 남긴다 — 여기서는 지운다(올리지 않을 파일이다)
            let _ = std::fs::remove_file(&dest);
            return CollectResult { raised: Some(class), ..CollectResult::of(FAILED, Some("upload_failed")) }; // mutcheck: rs-artifact-unencodable-name-dropped
        }
        Err(WriteError::Io(_)) => {
            let _ = std::fs::remove_file(&dest);
            let args = json::object(vec![("files", Value::Int(matched.len() as i128))]);
            return CollectResult { state: DROPPED, skipped_count: skipped, reason_code: Some("unsafe_path"), reason_args: Some(args), ..CollectResult::default() };
        }
    };
    match file_sha256(&dest) {
        Ok(sha) => CollectResult {
            state: READY,
            file_count: count,
            total_bytes: total,
            skipped_count: skipped,
            bundle_sha256: Some(sha),
            bundle_path: Some(dest),
            reason_code: None,
            reason_args: None,
            raised: None,
        },
        Err(_) => CollectResult::of(FAILED, Some("upload_failed")),
    }
}

/// 끝난 잡 하나의 수집(Python `RemoteWorker._collect_artifacts` 의 앞쪽 — 큐에 싣기 전까지). claim 에
/// 얼린 정책이 없거나 그 결과(`ended` = rc · 취소 · 시간초과)에 모으지 않으면 None(처분 없음).
/// 스풀 `<data>/artifacts/<잡>.<무작위>` 를 만들고, 취소 · 시간초과는 `cancel_timeout_seconds` 예산으로
/// 모은다. 스풀 폴더를 못 만드는 것은 Python 의 `except Exception` 갈래다 — 오류 이름 한 줄과
/// `failed` + `upload_failed`(벡터 `bundle` 의 `dispositions`)
pub fn collect_for_job(claimed: &Value, ended: (Option<i32>, bool, bool), data: &Path, job_id: u64, workspace: &Path, clock: &dyn Fn() -> f64, log: &dyn Fn(&str)) -> Option<CollectResult> {
    collect_for_job_in(&RealFs, claimed, ended, data, job_id, workspace, clock, log)
}

/// `collect_for_job` 을 주어진 파일 시스템 목록으로
#[allow(clippy::too_many_arguments)]
pub fn collect_for_job_in(fs: &dyn Walk, claimed: &Value, ended: (Option<i32>, bool, bool), data: &Path, job_id: u64, workspace: &Path, clock: &dyn Fn() -> f64, log: &dyn Fn(&str)) -> Option<CollectResult> {
    let policy = policy_from_claim(claimed)?;
    let (rc, cancelled, timed_out) = ended;
    if !policy.collects_for(prospective_state(rc, cancelled, timed_out)) {
        return None;
    }
    let staging = data.join("artifacts").join(staging_name(job_id));
    if let Err(e) = std::fs::create_dir_all(&staging) {
        log(&format!("lane: #{job_id} artifacts: {}", crate::runner::error_class(e.raw_os_error())));
        return Some(CollectResult::of(FAILED, Some("upload_failed"))); // mutcheck: rs-collect-error-not-failed
    }
    let forced = cancelled || timed_out;
    let budget = forced.then_some(policy.cancel_timeout_seconds); // mutcheck: rs-artifact-forced-budget-ignored
    let out = collect_in(fs, workspace, &policy, &staging, clock, budget);
    if let Some(class) = out.raised {
        log(&format!("lane: #{job_id} artifacts: {class}"));
    }
    Some(out)
}

/// 묶음 스풀 폴더 이름의 무작위 꼬리(Python `secrets.token_hex(8)`)
pub fn staging_name(job_id: u64) -> String {
    format!("{job_id}.{}", &crate::client::session_id()[..16])
}

#[cfg(test)]
#[cfg_attr(windows, allow(dead_code))] // POSIX 만의 시험이 쓰는 도우미가 Windows 에서는 안 쓰인다
pub(crate) mod tests {
    // `#[cfg(unix)]` 가 붙은 시험 · 도우미는 POSIX 도구(sh · 신호 · 모드 · 심볼릭 링크)에 기댄다. 그 시험이
    // 지키는 규칙의 Windows 짝은 `#[cfg(windows)]` 시험이 따로 지킨다. 나머지는 두 OS 에서 같이 돈다
    use super::*;

    pub(crate) fn tmp(tag: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("rcmw-collect-{tag}-{}-{}", std::process::id(), crate::client::session_id()));
        std::fs::create_dir_all(&d).unwrap();
        d
    }

    fn vector() -> Value {
        let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/worker/bundle.json");
        json::parse(&std::fs::read_to_string(path).unwrap()).unwrap()
    }

    fn rows(doc: &Value, key: &str) -> Vec<Value> {
        match doc.get(key) {
            Some(Value::Array(a)) => a.clone(),
            _ => panic!("no {key}"),
        }
    }

    fn unhex(s: &str) -> Vec<u8> {
        (0..s.len()).step_by(2).map(|i| u8::from_str_radix(&s[i..i + 2], 16).unwrap()).collect()
    }

    #[cfg(unix)]
    #[test]
    fn rw18_the_bundle_bytes_are_pythons_gnu_tar() {
        let doc = vector();
        let cases = rows(&doc, "bundles");
        assert_eq!(cases.len(), 7);
        for c in cases {
            let d = tmp("bytes");
            let ws = d.join("ws");
            let mut rels = Vec::new();
            for f in rows(&c, "files") {
                let rel = f.get("path").and_then(Value::as_str).unwrap().to_string();
                let p = ws.join(&rel);
                std::fs::create_dir_all(p.parent().unwrap()).unwrap();
                std::fs::write(&p, unhex(f.get("data_hex").and_then(Value::as_str).unwrap())).unwrap();
                let mode = if f.get("exec") == Some(&Value::Bool(true)) { 0o755 } else { 0o644 };
                std::fs::set_permissions(&p, std::fs::Permissions::from_mode(mode)).unwrap();
                rels.push(rel.into_bytes());
            }
            let dest = d.join("bundle.tar");
            write_bundle(&ws, &rels, &dest).unwrap();
            let got = std::fs::read(&dest).unwrap();
            assert_eq!(got.len() as i128, c.get("size").and_then(Value::as_py_int).unwrap(), "{:?}", c.get("id"));
            assert_eq!(file_sha256(&dest).unwrap(), c.get("sha256").and_then(Value::as_str).unwrap(), "{:?}", c.get("id"));
            assert_eq!(crate::session::sha256_hex(&got), c.get("sha256").and_then(Value::as_str).unwrap());
            let _ = std::fs::remove_dir_all(&d);
        }
    }

    #[test]
    fn rw18_b_globs_match_like_pythons_compile_globs() {
        let doc = vector();
        let cases = rows(&doc, "globs");
        assert_eq!(cases.len(), 41);
        for c in cases {
            let g = c.get("glob").and_then(Value::as_str).unwrap();
            let p = c.get("path").and_then(Value::as_str).unwrap();
            let want = c.get("expect") == Some(&Value::Bool(true));
            assert_eq!(glob_match(g, p), want, "{g} ~ {p:?}");
        }
    }

    #[test]
    fn rw18_b_collisions_and_paths_are_pythons() {
        let doc = vector();
        assert_eq!((rows(&doc, "collisions").len(), rows(&doc, "check_path").len()), (4, 11));
        for c in rows(&doc, "collisions") {
            let paths: Vec<String> = rows(&c, "paths").iter().map(|v| v.as_str().unwrap().to_string()).collect();
            let got: Vec<Value> = collisions(&paths).into_iter().map(|(a, b)| Value::Array(vec![Value::Str(a), Value::Str(b)])).collect();
            assert!(Value::Array(got.clone()).same(c.get("expect").unwrap()), "{paths:?}: {got:?}");
        }
        for c in rows(&doc, "check_path") {
            let p = c.get("path").and_then(Value::as_str).unwrap();
            assert_eq!(check_path(p).is_ok(), c.get("ok") == Some(&Value::Bool(true)), "{p:?}");
        }
    }

    #[test]
    fn rw18_the_policy_comes_from_the_claim_and_collects_by_state() {
        let p = policy_from_claim(&json::parse(r#"{"artifacts": {"globs": ["out/*.txt"], "max_files": 3, "collect_on": "failure"}}"#).unwrap()).unwrap();
        assert_eq!(p.globs, vec!["out/*.txt"]);
        assert_eq!((p.max_files, p.max_bytes, p.timeout_seconds, p.cancel_timeout_seconds), (3, 1_073_741_824, 60, 5));
        assert!(!p.collects_for("succeeded") && p.collects_for("failed") && p.collects_for("timed_out") && !p.collects_for("lost"));
        // 옛 서버: 프리셋의 글롭만, 정책 칸이 없으면 always
        let old = policy_from_claim(&json::parse(r#"{"preset": {"artifacts": ["*.log"]}}"#).unwrap()).unwrap();
        assert_eq!(old.collect_on, "always");
        assert!(old.collects_for("succeeded"));
        assert_eq!(policy_from_claim(&json::parse(r#"{"preset": {"artifacts": []}}"#).unwrap()), None);
        assert_eq!(policy_from_claim(&json::parse(r#"{"artifacts": {"globs": []}}"#).unwrap()), None);
        assert_eq!(prospective_state(Some(0), false, false), "succeeded");
        assert_eq!(prospective_state(Some(1), false, false), "failed");
        assert_eq!(prospective_state(None, true, true), "cancelled");
        assert_eq!(prospective_state(Some(0), false, true), "timed_out");
    }

    fn policy(globs: &[&str]) -> Policy {
        Policy { globs: globs.iter().map(|g| g.to_string()).collect(), ..Policy::default() }
    }

    fn put(ws: &Path, rel: &str, data: &[u8]) {
        let p = ws.join(rel);
        std::fs::create_dir_all(p.parent().unwrap()).unwrap();
        std::fs::write(p, data).unwrap();
    }

    #[cfg(unix)]
    #[test]
    fn rw18_b_collect_skips_links_and_git_and_says_why() {
        let d = tmp("collect");
        let ws = d.join("ws");
        put(&ws, "out/a.txt", b"aa");
        put(&ws, "out/sub/b.txt", b"bbb");
        put(&ws, ".git/out/x.txt", b"no");
        put(&ws, "outside.txt", b"secret");
        std::os::unix::fs::symlink(d.join("ws/outside.txt"), ws.join("out/link.txt")).unwrap();
        std::fs::hard_link(ws.join("outside.txt"), ws.join("out/hard.txt")).unwrap();
        std::os::unix::fs::symlink(ws.join("out/sub"), ws.join("out/dirlink")).unwrap();
        let clock = || 0.0;
        let r = collect(&ws, &policy(&["out/**/*.txt", "out/*.txt"]), &d, &clock, None);
        assert_eq!((r.state, r.file_count, r.total_bytes, r.skipped_count), (READY, 2, 5, 2), "{r:?}");
        assert_eq!(r.bundle_sha256.as_deref(), Some(file_sha256(r.bundle_path.as_deref().unwrap()).unwrap().as_str()));
        // 건너뛴 것만 맞았으면 empty 에 이유 없음, 아무것도 안 맞았으면 no_match
        let r = collect(&ws, &policy(&["out/link.txt"]), &d, &clock, None);
        assert_eq!((r.state, r.skipped_count, r.reason_code), (EMPTY, 1, None));
        let r = collect(&ws, &policy(&["nothing/*.bin"]), &d, &clock, None);
        assert_eq!((r.state, r.reason_code), (EMPTY, Some("no_match")));
        // 실행이 없었다
        let r = collect(&d.join("no-ws"), &policy(&["*.txt"]), &d, &clock, None);
        assert_eq!((r.state, r.reason_code), (SKIPPED, Some("not_run")));
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn rw18_b_limits_budget_and_conflicts_drop_the_whole_bundle() {
        let d = tmp("limits");
        let ws = d.join("ws");
        put(&ws, "r/a.txt", b"12345");
        put(&ws, "r/b.txt", b"67890");
        let clock = || 0.0;
        let mut p = policy(&["r/*.txt"]);
        p.max_files = 1;
        let r = collect(&ws, &p, &d, &clock, None);
        assert_eq!((r.state, r.reason_code), (DROPPED, Some("over_files")));
        assert_eq!(json::dumps_sorted(r.reason_args.as_ref().unwrap()), r#"{"limit": 1, "seen": 2}"#);
        let mut p = policy(&["r/*.txt"]);
        p.max_bytes = 7;
        let r = collect(&ws, &p, &d, &clock, None);
        assert_eq!((r.state, r.reason_code), (DROPPED, Some("over_bytes")));
        assert_eq!(json::dumps_sorted(r.reason_args.as_ref().unwrap()), r#"{"limit": 7, "seen": 10}"#);
        // 예산 — 시계가 마감을 넘기면 걷기를 멈춘다(손으로 미는 시계)
        let t = std::cell::Cell::new(0.0);
        let ticking = || {
            t.set(t.get() + 10.0);
            t.get()
        };
        let r = collect(&ws, &policy(&["r/*.txt"]), &d, &ticking, Some(5));
        assert_eq!((r.state, r.reason_code), (DROPPED, Some("timed_out")));
        assert_eq!(json::dumps_sorted(r.reason_args.as_ref().unwrap()), r#"{"seconds": 5}"#);
        // 접는 파일 시스템에서 겹치는 이름 — 한글 NFD/NFC 와 대소문자
        put(&ws, "k/\u{1112}\u{1161}\u{11ab}.txt", b"nfd");
        put(&ws, "k/\u{d55c}.txt", b"nfc");
        let r = collect(&ws, &policy(&["k/*.txt"]), &d, &clock, None);
        if r.state == DROPPED {
            assert_eq!(r.reason_code, Some("path_conflict"));
        } else {
            // NFD 와 NFC 를 같은 이름으로 쓰는 파일 시스템(APFS)이면 파일이 하나뿐이다
            assert_eq!(r.file_count, 1, "{r:?}");
        }
        put(&ws, "c/A.txt", b"1");
        put(&ws, "c/a.TXT", b"2");
        let r = collect(&ws, &policy(&["c/*"]), &d, &clock, None);
        if std::fs::read_dir(ws.join("c")).unwrap().count() == 2 {
            assert_eq!((r.state, r.reason_code), (DROPPED, Some("path_conflict")), "{r:?}");
        }
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn rw12_b_rw18_c_the_bundle_put_streams_with_its_length_and_the_session() {
        // RW12 (b) · RW18 (c) — PUT 은 `Content-Length` 로(chunked 아님), 세션 머리를 달고, 본문은
        // 파일의 바이트 그대로. 영수증의 `bundle_sha256` 을 돌려준다. 3xx 는 따르지 않는다
        use crate::http::testserver::{json as answer, start};
        let srv = start(|req, _| {
            Some(if req.request_line().contains("/2/") {
                b"HTTP/1.1 307 X\r\nLocation: http://elsewhere.invalid/x\r\nContent-Length: 0\r\n\r\n".to_vec()
            } else {
                answer(200, r#"{"bundle_sha256": "abc"}"#)
            })
        });
        let client = crate::client::WorkerClient::new(&srv.url(), "tok").unwrap();
        let d = tmp("put");
        let path = d.join(BUNDLE_NAME);
        let data: Vec<u8> = (0..300_000u32).map(|i| (i % 251) as u8).collect();
        std::fs::write(&path, &data).unwrap();
        let mut f = std::fs::File::open(&path).unwrap();
        let receipt = client.upload_bundle(1, &mut f, data.len() as u64).unwrap();
        assert_eq!(receipt.get("bundle_sha256"), Some(&Value::Str("abc".into())));
        let reqs = srv.requests();
        assert_eq!(reqs[0].request_line(), "PUT /worker/jobs/1/artifacts HTTP/1.1");
        assert_eq!(reqs[0].header("content-length").as_deref(), Some("300000"));
        assert_eq!(reqs[0].header("content-type").as_deref(), Some("application/x-tar"));
        assert_eq!(reqs[0].header("x-rcm-worker-session").as_deref(), Some(client.session_id.as_str()));
        assert_eq!(reqs[0].header("transfer-encoding"), None);
        assert!(reqs[0].body == data, "the body is not the file's bytes");
        let mut f = std::fs::File::open(&path).unwrap();
        let e = client.upload_bundle(2, &mut f, data.len() as u64).unwrap_err();
        assert_eq!(e.status, 307);
        assert_eq!(srv.requests().len(), 2, "the redirect was followed");
        let _ = std::fs::remove_dir_all(&d);
    }

    /// 읽힌 만큼을 세는 묶음 — 한 번의 `read` 가 달라고 한 가장 큰 크기와 읽은 횟수
    struct Counted {
        data: io::Cursor<Vec<u8>>,
        biggest: usize,
        reads: usize,
    }

    impl Read for Counted {
        fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
            self.biggest = self.biggest.max(buf.len());
            self.reads += 1;
            self.data.read(buf)
        }
    }

    #[test]
    fn rw12_b_the_bundle_put_never_reads_the_bundle_whole() {
        // RW12 (b) — 산출물 PUT 은 묶음을 메모리에 통째로 올리지 않는다. 시험용 reader 가 `read` 한 번에
        // 달라고 한 크기를 센다: 보내는 쪽의 64 KiB 버퍼보다 크면 통째로(또는 크게) 담은 것이다. 메모리를
        // 재는 것보다 결정적이다(같은 입력이면 같은 수)
        let srv = start(|_, _| Some(crate::http::testserver::json(200, r#"{"bundle_sha256": "abc"}"#)));
        let client = crate::client::WorkerClient::new(&srv.url(), "tok").unwrap();
        let size = 4 * 1024 * 1024;
        let data: Vec<u8> = (0..size as u32).map(|i| (i % 253) as u8).collect();
        let mut body = Counted { data: io::Cursor::new(data.clone()), biggest: 0, reads: 0 };
        client.upload_bundle(1, &mut body, size as u64).unwrap();
        assert!(body.biggest <= CHUNK, "one read asked for {} bytes (more than {CHUNK})", body.biggest);
        assert!(body.reads >= size / CHUNK, "{} reads for {size} bytes", body.reads);
        let reqs = srv.requests();
        assert_eq!(reqs[0].header("content-length").as_deref(), Some("4194304"));
        assert!(reqs[0].body == data, "the body is not the bundle's bytes");
    }

    #[cfg(unix)]
    #[test]
    fn rw18_b_the_anchored_open_never_follows_a_link() {
        // RW18 (b) — 걷기와 열기 사이에 파일이나 부모가 링크로 바뀌어도 수집기는 워크스페이스 밖을 읽지
        // 않는다: 마지막 조각도, 중간 폴더도 링크를 따르지 않고 FIFO 에 서지 않는다
        let d = tmp("anchored");
        let ws = d.join("ws");
        put(&ws, "real/a.txt", b"in");
        put(&d, "outside/a.txt", b"secret");
        std::os::unix::fs::symlink(d.join("outside/a.txt"), ws.join("real/link.txt")).unwrap();
        std::os::unix::fs::symlink(d.join("outside"), ws.join("dirlink")).unwrap();
        let mut s = String::new();
        open_anchored(&ws, "real/a.txt").unwrap().read_to_string(&mut s).unwrap();
        assert_eq!(s, "in");
        assert!(open_anchored(&ws, "real/link.txt").is_err(), "the last component followed a link");
        assert!(open_anchored(&ws, "dirlink/a.txt").is_err(), "a parent followed a link");
        assert!(open_anchored(&ws, "real/../real/a.txt").is_err());
        let fifo = CString::new(ws.join("real/pipe").as_os_str().as_bytes()).unwrap();
        // SAFETY: NUL 로 끝나는 경로
        assert_eq!(unsafe { libc::mkfifo(fifo.as_ptr(), 0o644) }, 0);
        assert!(open_anchored(&ws, "real/pipe").is_err(), "a FIFO was opened as an artifact");
        let _ = std::fs::remove_dir_all(&d);
    }

    #[cfg(windows)]
    #[test]
    fn rw18_c_the_anchored_open_refuses_a_junction_and_a_folder() {
        // RW18 (b) 의 Windows 짝 — 정션(권한 없이 만든다)을 지나거나 마지막이 정션이면 따르지 않고, 폴더는
        // 일반 파일이 아니라고 거절한다
        let d = tmp("anchored-win");
        let ws = d.join("ws");
        put(&ws, "real/a.txt", b"in");
        put(&d, "outside/a.txt", b"secret");
        let made = std::process::Command::new("cmd")
            .arg("/C")
            .arg("mklink")
            .arg("/J")
            .arg(ws.join("dirlink"))
            .arg(d.join("outside"))
            .output()
            .unwrap();
        assert!(made.status.success(), "mklink /J failed: {}", String::from_utf8_lossy(&made.stdout));
        let mut s = String::new();
        open_anchored(&ws, "real/a.txt").unwrap().read_to_string(&mut s).unwrap();
        assert_eq!(s, "in");
        assert!(open_anchored(&ws, "dirlink/a.txt").is_err(), "a parent junction was followed");
        assert!(open_anchored(&ws, "dirlink").is_err(), "a junction was opened as an artifact");
        assert!(open_anchored(&ws, "real").is_err(), "a folder was opened as an artifact");
        assert!(open_anchored(&ws, "real/../real/a.txt").is_err());
        assert!(open_anchored(&ws, "real/missing.txt").is_err());
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn rw18_the_disposition_keys_are_pythons() {
        let r = CollectResult { state: READY, file_count: 2, total_bytes: 5, skipped_count: 1, bundle_sha256: Some("ab".into()), ..CollectResult::default() };
        assert_eq!(
            crate::client::dumps(&disposition(&r)),
            r#"{"state": "ready", "bundle_sha256": "ab", "file_count": 2, "total_bytes": 5, "skipped_count": 1, "reason_code": null, "reason_args": null}"#
        );
        let mut h = Sha256::default();
        for chunk in b"hello world, streamed in pieces".chunks(7) {
            h.update(chunk);
        }
        assert_eq!(h.hexdigest(), crate::session::sha256_hex(b"hello world, streamed in pieces"));
    }

    // ── M5u PR5 둘째 라운드: 보고 큐의 산출물 단계(RW18 (c)(d) · RL22 · F50) ──
    //
    // Python `_JobSender.attempt("artifacts")` 의 짝. 손으로 단계를 밀거나(`drive`) 보내는 스레드를
    // 띄워 보고, 시계는 가짜(`sender::tests::fake`)다 — 기다림은 서버의 답으로만 갈린다

    use crate::http::testserver::{json as answer, start};
    use crate::outbox::JobOutbox;
    use crate::sender::tests::{fake, FakeProc};
    use crate::sender::{lock, Dead, JobSender, Step};
    use std::sync::Arc;

    fn ready_finish() -> Value {
        let disposition = disposition(&CollectResult { state: READY, file_count: 1, total_bytes: 6, ..CollectResult::default() });
        json::object(vec![
            ("outcome", Value::Str("succeeded".into())),
            ("exit_code", Value::Int(0)),
            ("summary", Value::Null),
            ("summary_code", Value::Null),
            ("summary_args", Value::Null),
            ("group_gone", Value::Null),
            ("artifacts", disposition),
            ("log_bytes", Value::Int(0)),
            ("finished_at", Value::Str("2026-11-30T00:00:00Z".into())),
        ])
    }

    fn pending_bundle(path: &Path) -> Value {
        json::object(vec![("path", Value::Str(path.display().to_string())), ("state", Value::Str("pending".into())), ("sha256", Value::Null)])
    }

    /// 끝난 잡의 큐 하나 — 묶음은 `pending`, finish 의 처분은 `ready`(수집기가 낸 그대로)
    fn queued(url: &str, ob: JobOutbox, bundle: &Path, dead: Option<Dead>) -> (Arc<FakeProc>, Arc<JobSender>) {
        {
            let mut s = ob.state();
            s.finish = Some(ready_finish());
            s.ended_at = Some(1_000_000.0);
            s.bundle = Some(pending_bundle(bundle));
        }
        ob.save();
        let p = fake();
        let client = Arc::new(crate::client::WorkerClient::new(url, "tok").unwrap());
        let resumed = dead.is_some();
        let s = JobSender::new(p.clone(), 7, Arc::new(ob), client, dead, resumed);
        (p, s)
    }

    /// 큐가 끝날 때까지 단계를 손으로 민다(백오프 없이). 고른 단계들
    fn drive(s: &JobSender, limit: usize) -> Vec<Step> {
        let mut steps = Vec::new();
        while let Some(step) = s.next_step() {
            assert!(steps.len() < limit, "the queue did not end: {steps:?}");
            steps.push(step);
            s.attempt(step);
        }
        steps
    }

    fn lines(srv: &crate::http::testserver::Server) -> Vec<String> {
        srv.requests().iter().map(|r| r.request_line().replace(" HTTP/1.1", "")).collect()
    }

    fn sent_artifacts(srv: &crate::http::testserver::Server) -> Value {
        let reqs = srv.requests();
        let fin = reqs.iter().rev().find(|r| r.request_line().contains("/finish ")).expect("no finish was sent");
        json::parse(std::str::from_utf8(&fin.body).unwrap()).unwrap().get("artifacts").cloned().expect("the finish has no artifacts")
    }

    fn bundle_key(s: &JobSender, key: &str) -> Value {
        s.ob.state().bundle.as_ref().and_then(|b| b.get(key)).cloned().unwrap_or(Value::Null)
    }

    #[test]
    fn rl22_a_b_rw18_c_the_upload_is_retried_and_the_finish_follows_it() {
        // RL22 (a)(b) · RW18 (c) — 첫 PUT 은 서버가 다 받았는데 답이 없고(응답 유실), 둘째는 503, 셋째가
        // 200 영수증이다. 같은 파일을 다시 올리고, 「올렸다」 는 영수증을 받은 뒤에만 적으며, finish 는
        // 업로드 뒤에만 가고 영수증의 sha256 을 싣는다(Python test_rl22_a 의 짝)
        let data = b"bundle".to_vec();
        let digest = crate::session::sha256_hex(&data);
        let receipt = format!(r#"{{"bundle_sha256": "{digest}"}}"#);
        let srv = start(move |_, n| {
            Some(match n {
                0 => Vec::new(), // 받고 답 없이 닫는다
                1 => answer(503, r#"{"error": "busy"}"#),
                2 => answer(200, &receipt),
                _ => answer(200, "{}"),
            })
        });
        let d = tmp("rl22-a");
        let path = d.join(BUNDLE_NAME);
        std::fs::write(&path, &data).unwrap();
        let (p, s) = queued(&srv.url(), JobOutbox::new(None), &path, None);
        assert_eq!(s.next_step(), Some(Step::Artifacts));
        assert!(!s.attempt(Step::Artifacts), "a lost answer counted as an upload");
        assert_eq!(bundle_key(&s, "state"), Value::Str("pending".into()), "marked before the answer");
        let rest = drive(&s, 10);
        assert_eq!(rest, vec![Step::Artifacts, Step::Artifacts, Step::Finish]);
        let put = "PUT /worker/jobs/7/artifacts".to_string();
        assert_eq!(lines(&srv), vec![put.clone(), put.clone(), put, "POST /worker/jobs/7/finish".into()]);
        for r in &srv.requests()[..3] {
            assert!(r.body == data, "a PUT body is not the bundle's bytes");
            assert_eq!(r.header("content-length").as_deref(), Some("6"));
        }
        let sent = sent_artifacts(&srv);
        assert_eq!(sent.get("state"), Some(&Value::Str("ready".into())), "{}", json::dumps_sorted(&sent));
        assert_eq!(sent.get("bundle_sha256"), Some(&Value::Str(digest.clone())));
        assert_eq!(bundle_key(&s, "state"), Value::Str("uploaded".into()));
        assert_eq!(bundle_key(&s, "sha256"), Value::Str(digest));
        assert!(s.ob.state().done);
        // 스풀은 지우지 않는다(Python `_collect_artifacts` 「스풀은 지우지 않는다」 — 나이로 쓸어 간다)
        assert!(path.is_file());
        let logs = lock(&p.logs).clone();
        assert!(logs.iter().any(|l| l.starts_with("#7 artifacts: ") && l.ends_with(" — retrying (1)")), "{logs:?}");
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn rl22_rw10_the_uploaded_disposition_keeps_pythons_key_order() {
        // RL22 · RW10 — 올린 묶음의 처분은 Python `{**disposition, "bundle_sha256": sha}` 그대로다: 키는
        // 제자리(둘째)에서 값만 바뀐다. 끝으로 옮기면 골든 `artifacts` 의 finish 줄과 다르다
        let digest = crate::session::sha256_hex(b"tar");
        let receipt = format!(r#"{{"bundle_sha256": "{digest}"}}"#);
        let srv = start(move |req, _| Some(answer(200, if req.request_line().starts_with("PUT ") { &receipt } else { "{}" })));
        let d = tmp("rl22-order");
        let path = d.join(BUNDLE_NAME);
        std::fs::write(&path, b"tar").unwrap();
        let (_p, s) = queued(&srv.url(), JobOutbox::new(None), &path, None);
        assert_eq!(drive(&s, 10), vec![Step::Artifacts, Step::Finish]);
        assert_eq!(
            crate::client::dumps(&sent_artifacts(&srv)),
            format!(r#"{{"state": "ready", "bundle_sha256": "{digest}", "file_count": 1, "total_bytes": 6, "skipped_count": 0, "reason_code": null, "reason_args": null}}"#)
        );
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn rl22_c_rw18_c_a_restart_between_upload_and_finish_uses_the_kept_bundle() {
        // RL22 (c) · RW18 (c) — 워커가 업로드 전 · 업로드 뒤 finish 전에 죽었다. 다음 프로세스가 디스크의
        // 큐를 읽어(죽은 세션 D 의 큐) 아직 안 올린 묶음은 그 스풀을 올린 뒤 finish 를, 이미 올린
        // 묶음은 다시 올리지 않고 적어 둔 sha256 으로 finish 를 보낸다
        let data = b"kept bundle".to_vec();
        let digest = crate::session::sha256_hex(&data);
        let receipt = format!(r#"{{"bundle_sha256": "{digest}"}}"#);
        let srv = start(move |req, _| {
            Some(if req.request_line().starts_with("PUT ") {
                answer(200, &receipt)
            } else if req.request_line().contains("/log ") {
                answer(200, r#"{"offset": 0}"#)
            } else {
                answer(200, "{}")
            })
        });
        let d = tmp("rl22-c");
        let path = d.join(BUNDLE_NAME);
        std::fs::write(&path, &data).unwrap();
        let dead = || Some(Dead { session_id: "d".repeat(32), confirmed: true });
        // 앞 프로세스: 업로드 전에 죽었다
        let folder = d.join("q1");
        std::fs::create_dir_all(&folder).unwrap();
        let (_p0, first) = queued(&srv.url(), JobOutbox::new(Some(folder.clone())), &path, None);
        drop(first);
        let ob = JobOutbox::load(&folder).expect("the queue was not on disk");
        assert_eq!(ob.state().bundle.as_ref().and_then(|b| b.get("state")).cloned(), Some(Value::Str("pending".into())));
        let client = Arc::new(crate::client::WorkerClient::new(&srv.url(), "tok").unwrap());
        let s = JobSender::new(fake(), 7, Arc::new(ob), client.clone(), dead(), true);
        drive(&s, 10);
        let routes: Vec<String> = lines(&srv).into_iter().filter(|l| !l.ends_with("/log")).collect();
        assert_eq!(routes, vec!["PUT /worker/jobs/7/artifacts".to_string(), "POST /worker/jobs/7/finish".into()]);
        assert_eq!(sent_artifacts(&srv).get("bundle_sha256"), Some(&Value::Str(digest.clone())));
        let on_disk = JobOutbox::load(&folder).unwrap();
        assert_eq!(on_disk.state().bundle.as_ref().and_then(|b| b.get("state")).cloned(), Some(Value::Str("uploaded".into())));
        // 앞 프로세스: 올렸고(영수증까지 디스크에) finish 전에 죽었다 — 다시 올리지 않는다
        let folder = d.join("q2");
        std::fs::create_dir_all(&folder).unwrap();
        let (_p1, second) = queued(&srv.url(), JobOutbox::new(Some(folder.clone())), &path, None);
        assert!(second.attempt(Step::Artifacts));
        drop(second);
        let before = srv.requests().len();
        let ob = JobOutbox::load(&folder).unwrap();
        let s = JobSender::new(fake(), 7, Arc::new(ob), client, dead(), true);
        drive(&s, 10);
        let routes: Vec<String> = lines(&srv)[before..].iter().filter(|l| !l.ends_with("/log")).cloned().collect();
        assert_eq!(routes, vec!["POST /worker/jobs/7/finish".to_string()], "the uploaded bundle went again");
        let sent = sent_artifacts(&srv);
        assert_eq!(sent.get("state"), Some(&Value::Str("ready".into())));
        assert_eq!(sent.get("bundle_sha256"), Some(&Value::Str(digest)));
        let _ = std::fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn rw18_d_a_missing_bundle_file_finishes_with_upload_failed() {
        // RW18 (d) · P6-1 G4 — 큐의 묶음 파일이 지워졌거나(없다) 폴더다. 보내는 스레드는 죽지 않고 한
        // 줄을 쓴 뒤 처분을 `failed` + `upload_failed` 로 바꿔 finish 를 보낸다(Python `_bundle_unreadable`
        // 의 줄 그대로). PUT 은 없다
        let srv = start(|_, _| Some(answer(200, "{}")));
        let d = tmp("rw18-d");
        for (name, make_dir, why) in [("gone.tar", false, "No such file or directory"), ("adir", true, "Is a directory")] {
            let path = d.join(name);
            if make_dir {
                std::fs::create_dir_all(&path).unwrap();
            }
            let before = srv.requests().len();
            let (p, s) = queued(&srv.url(), JobOutbox::new(None), &path, None);
            s.start();
            assert!(s.join(30.0), "the report thread did not end");
            assert!(s.ob.state().done && !s.gave_up(), "{:?}", lock(&p.logs));
            let reqs = &srv.requests()[before..];
            assert!(!reqs.iter().any(|r| r.request_line().starts_with("PUT ")), "{name}: a PUT went");
            assert_eq!(reqs.iter().filter(|r| r.request_line().contains("/finish ")).count(), 1);
            let sent = sent_artifacts(&srv);
            assert_eq!(
                crate::client::dumps(&sent),
                r#"{"state": "failed", "bundle_sha256": null, "file_count": 1, "total_bytes": 6, "skipped_count": 0, "reason_code": "upload_failed", "reason_args": null}"#
            );
            assert_eq!(bundle_key(&s, "state"), Value::Str("failed".into()));
            let said: Vec<String> = lock(&p.logs).iter().filter(|l| l.contains("cannot read the bundle")).cloned().collect();
            assert_eq!(said, vec![format!("#7 artifacts: cannot read the bundle ({why}) — the finish reports upload_failed")]);
        }
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn p6_g3_a_put_refused_with_4xx_drops_the_bundle_and_the_finish_says_upload_failed() {
        // P6-1 G3 · RW18 (c) — 산출물 PUT 의 4xx 갈래(Python `_JobSender._refused` 의 짝). 409
        // `job_closed` 는 묶음을 `skipped` 로 두고 그 잡이 닫혔다고 알린다. 그 밖의 4xx 는 `failed` 다.
        // 둘 다 PUT 은 한 번이고 다시 올리지 않으며, finish 는 그 뒤에 한 번 가고 처분은 `failed` +
        // `upload_failed` 다(올리지 못한 묶음을 `ready` 로 위장하지 않는다)
        let cases: [(u16, &str, &str, Option<&str>); 3] = [
            (409, r#"{"error": "job is closed", "code": "job_closed", "state": "cancelled"}"#, "skipped", Some("#7 artifacts: server says job is closed")),
            (400, r#"{"error": "bundle too large"}"#, "failed", None),
            (413, r#"{"error": "payload too large"}"#, "failed", None),
        ];
        for (status, body, left, said) in cases {
            let srv = start(move |req, _| Some(if req.request_line().starts_with("PUT ") { answer(status, body) } else { answer(200, "{}") }));
            let d = tmp("g3");
            let path = d.join(BUNDLE_NAME);
            std::fs::write(&path, b"tar").unwrap();
            let (p, s) = queued(&srv.url(), JobOutbox::new(None), &path, None);
            assert_eq!(drive(&s, 10), vec![Step::Artifacts, Step::Finish], "{status}");
            assert_eq!(lines(&srv), vec!["PUT /worker/jobs/7/artifacts".to_string(), "POST /worker/jobs/7/finish".into()], "{status}");
            assert_eq!(bundle_key(&s, "state"), Value::Str(left.into()), "{status}");
            assert_eq!(
                crate::client::dumps(&sent_artifacts(&srv)),
                r#"{"state": "failed", "bundle_sha256": null, "file_count": 1, "total_bytes": 6, "skipped_count": 0, "reason_code": "upload_failed", "reason_args": null}"#,
                "{status}"
            );
            assert!(s.ob.state().done, "{status}");
            let logs = lock(&p.logs).clone();
            let closed = lock(&p.closed).clone();
            match said {
                Some(line) => {
                    assert!(logs.iter().any(|l| l == line), "{status}: {logs:?}");
                    assert_eq!(closed, vec![(7, Some("cancelled".to_string()))], "{status}");
                }
                None => {
                    assert!(logs.iter().any(|l| l.starts_with("#7 artifacts: ") && l.ends_with(" — dropped")), "{status}: {logs:?}");
                    assert!(closed.is_empty(), "{status}: {closed:?}");
                }
            }
            let _ = std::fs::remove_dir_all(&d);
        }
    }

    #[cfg(unix)]
    /// 벡터 `dispositions` 의 `files` 대로 워크스페이스를 만든다(파일 · 심볼릭 링크 · 하드 링크)
    fn build_workspace(ws: &Path, files: &Value) {
        let Value::Array(items) = files else { return };
        for e in items {
            let s = |k: &str| e.get(k).and_then(Value::as_str).unwrap_or("").to_string();
            let p = ws.join(s("path"));
            std::fs::create_dir_all(p.parent().unwrap()).unwrap();
            match s("kind").as_str() {
                "file" => {
                    std::fs::write(&p, unhex(&s("data_hex"))).unwrap();
                    let exec = e.get("exec") == Some(&Value::Bool(true));
                    std::fs::set_permissions(&p, std::fs::Permissions::from_mode(if exec { 0o755 } else { 0o644 })).unwrap();
                }
                "symlink" => std::os::unix::fs::symlink(s("target"), &p).unwrap(),
                _ => std::fs::hard_link(ws.join(s("target")), &p).unwrap(),
            }
        }
    }

    #[cfg(unix)]
    #[test]
    fn rw18_f50_the_disposition_table_is_pythons() {
        // RW18 (a)(b) · F50 — 처분 표(벡터 `dispositions`, Python `RemoteWorker._collect_artifacts` +
        // `_disposition` 의 답). 하드 링크 · 심볼릭 링크는 세고 빼고, `.git` 은 어느 깊이에서든 걷지 않으며,
        // `no_match` · `not_run` · 상한 · `collect_on` · 취소 · 시간초과 · 옛 서버의 프리셋 글롭, 스풀을 못
        // 만드는 수집 예외(`failed` + `upload_failed` 와 오류 이름 한 줄)가 Python 과 같다. 처분은 키
        // 순서까지 와이어 바이트로 견준다
        let doc = vector();
        let rows = rows(&doc, "dispositions");
        assert_eq!(rows.len(), 16);
        for row in rows {
            check_disposition_row(&row);
        }
    }

    #[cfg(unix)]
    /// 벡터 `dispositions` 의 행 하나: 진짜 파일로 워크스페이스를 만들어 `collect_for_job` 에 먹이고 처분
    /// (와이어 바이트 · 키 순서) · 큐에 실림 · 로그 줄이 Python 의 답과 같은지 본다
    fn check_disposition_row(row: &Value) {
        {
            let id = row.get("id").and_then(Value::as_str).unwrap().to_string();
            let d = tmp("f50");
            let ws = d.join("ws");
            let files = row.get("files").cloned().unwrap_or(Value::Null);
            if files != Value::Null {
                std::fs::create_dir_all(&ws).unwrap();
                build_workspace(&ws, &files);
            }
            let data = d.join("data");
            std::fs::create_dir_all(&data).unwrap();
            if row.get("artifacts_is_file") == Some(&Value::Bool(true)) {
                std::fs::write(data.join("artifacts"), b"not a folder").unwrap();
            }
            let result = row.get("result").unwrap();
            let rc = result.get("rc").and_then(Value::as_strict_int).map(|n| n as i32);
            let flag = |k: &str| result.get(k) == Some(&Value::Bool(true));
            let logs = std::sync::Mutex::new(Vec::<String>::new());
            let log = |l: &str| logs.lock().unwrap().push(l.to_string());
            let clock = || 0.0;
            let out = collect_for_job(row.get("claim").unwrap(), (rc, flag("cancelled"), flag("timed_out")), &data, 7, &ws, &clock, &log);
            let got = out.as_ref().map_or(Value::Null, disposition);
            assert_eq!(crate::client::dumps(&got), crate::client::dumps(row.get("expect").unwrap()), "{id}");
            let queued = out.as_ref().is_some_and(|o| o.state == READY && o.bundle_path.is_some());
            assert_eq!(Value::Bool(queued), row.get("queued").cloned().unwrap(), "{id}");
            let want: Vec<String> = match row.get("log") {
                Some(Value::Array(l)) => l.iter().filter_map(Value::as_str).map(str::to_string).collect(),
                _ => Vec::new(),
            };
            assert_eq!(*logs.lock().unwrap(), want, "{id}");
            let _ = std::fs::remove_dir_all(&d);
        }
    }

    /// 벡터 `walks` 의 가짜 목록(Python `FakeWalkOs` 의 짝) — 이름은 바이트 그대로다. 뿌리는 진짜 빈
    /// 워크스페이스라 목록에만 있는 이름을 열면 ENOENT 다
    struct FakeWalk {
        root: Vec<u8>,
        kinds: std::collections::BTreeMap<Vec<u8>, (String, u64)>,
    }

    impl FakeWalk {
        fn new(root: &Path, tree: &Value) -> FakeWalk {
            let mut kinds = std::collections::BTreeMap::new();
            let Value::Array(items) = tree else { panic!("no tree") };
            for e in items {
                let rel = unhex(e.get("path_hex").and_then(Value::as_str).unwrap());
                let parts: Vec<&[u8]> = rel.split(|b| *b == b'/').collect();
                for i in 1..parts.len() {
                    kinds.entry(parts[..i].join(&b'/')).or_insert(("dir".to_string(), 0));
                }
                let kind = e.get("kind").and_then(Value::as_str).unwrap().to_string();
                let size = e.get("size").and_then(Value::as_strict_int).unwrap_or(0) as u64;
                kinds.insert(rel, (kind, size));
            }
            FakeWalk { root: root.as_os_str().as_bytes().to_vec(), kinds }
        }

        fn rel(&self, path: &Path) -> Option<Vec<u8>> {
            let raw = path.as_os_str().as_bytes();
            if raw == self.root.as_slice() {
                return Some(Vec::new());
            }
            raw.strip_prefix(self.root.as_slice()).and_then(|r| r.strip_prefix(b"/")).map(<[u8]>::to_vec)
        }
    }

    impl Walk for FakeWalk {
        fn list(&self, dir: &Path) -> io::Result<Vec<(OsString, bool, bool)>> {
            let gone = || io::Error::from_raw_os_error(libc::ENOENT);
            let rel = self.rel(dir).ok_or_else(gone)?;
            if !rel.is_empty() && self.kinds.get(&rel).map(|k| k.0.as_str()) != Some("dir") {
                return Err(gone());
            }
            let mut out = Vec::new();
            for (k, (kind, _)) in &self.kinds {
                let (parent, leaf) = match k.iter().rposition(|b| *b == b'/') {
                    Some(i) => (&k[..i], &k[i + 1..]),
                    None => (&k[..0], &k[..]),
                };
                if parent == rel.as_slice() {
                    let is_dir = kind == "dir" || kind == "dir_link";
                    let link = kind == "link" || kind == "dir_link";
                    out.push((OsString::from(std::ffi::OsStr::from_bytes(leaf)), is_dir, link));
                }
            }
            Ok(out)
        }

        fn lstat(&self, path: &Path) -> io::Result<(bool, u64, u64)> {
            let rel = self.rel(path).ok_or_else(|| io::Error::from_raw_os_error(libc::ENOENT))?;
            if rel.is_empty() {
                return Ok((false, 1, 0)); // 뿌리 폴더
            }
            match self.kinds.get(&rel).map(|(k, s)| (k.as_str(), *s)) {
                Some(("file", size)) => Ok((true, 1, size)),
                Some(("hardlink", size)) => Ok((true, 2, size)),
                Some((kind, size)) if kind != "gone" => Ok((false, 1, size)),
                _ => Err(io::Error::from_raw_os_error(libc::ENOENT)), // 목록 뒤에 지워졌다
            }
        }
    }

    #[cfg(unix)]
    #[test]
    fn p6_g1_the_walk_vector_is_pythons() {
        // P6-1 G1 · RW18 (b) — 벡터 `walks`(Python `RemoteWorker._collect_artifacts` 가 같은 가짜 목록에서
        // 낸 답). UTF-8 이 아닌 폴더 안까지 걷고, 그 이름을 세며(건너뜀 · 상한 · 바이트 · 충돌), 글롭은
        // escape 된 바이트 하나를 글자 하나로 맞추고, 정렬은 코드 포인트 순서다. 맞은 이름을 묶음에
        // 쓰려 하면 Python 의 `UnicodeEncodeError` 처럼 `failed` + `upload_failed` 와 오류 이름 한 줄이다
        let doc = vector();
        let rows = rows(&doc, "walks");
        assert_eq!(rows.len(), 19);
        for row in rows {
            check_walk_row(&row);
        }
    }

    /// 벡터 `walks` 의 행 하나: 가짜 목록(`FakeWalk`)으로 `collect_for_job_in` 에 먹이고 처분 · 큐에 실림 ·
    /// 로그 줄이 Python 의 답과 같은지 본다
    fn check_walk_row(row: &Value) {
        {
            let id = row.get("id").and_then(Value::as_str).unwrap().to_string();
            let d = tmp("walks");
            let ws = d.join("ws");
            let data = d.join("data");
            std::fs::create_dir_all(&ws).unwrap();
            std::fs::create_dir_all(&data).unwrap();
            let fs = FakeWalk::new(&ws, row.get("tree").unwrap());
            let logs = std::sync::Mutex::new(Vec::<String>::new());
            let log = |l: &str| logs.lock().unwrap().push(l.to_string());
            let clock = || 0.0;
            let out = collect_for_job_in(&fs, row.get("claim").unwrap(), (Some(0), false, false), &data, 7, &ws, &clock, &log);
            let got = out.as_ref().map_or(Value::Null, disposition);
            assert_eq!(crate::client::dumps(&got), crate::client::dumps(row.get("expect").unwrap()), "{id}");
            let queued = out.as_ref().is_some_and(|o| o.state == READY && o.bundle_path.is_some());
            assert_eq!(Value::Bool(queued), row.get("queued").cloned().unwrap(), "{id}");
            let want: Vec<String> = match row.get("log") {
                Some(Value::Array(l)) => l.iter().filter_map(Value::as_str).map(str::to_string).collect(),
                _ => Vec::new(),
            };
            assert_eq!(*logs.lock().unwrap(), want, "{id}");
            let _ = std::fs::remove_dir_all(&d);
        }
    }

    #[cfg(unix)]
    #[test]
    fn p6_g7_a_matched_name_that_breaks_check_path_fails_like_pythons_policy_error() {
        // P6-2 G7 — 맞은 이름이 `check_path` 를 어기면(역슬래시를 품은 이름, 폴더가 아닌 `.git` 파일,
        // 4096 자를 넘는 경로, 255 바이트를 넘는 조각) Python 은 `PolicyError` 가 `collect` 밖으로 새고
        // `_collect_artifacts` 가 `failed` + `upload_failed` 와 `lane: #7 artifacts: PolicyError` 한 줄로
        // 끝낸다(`dropped` + `unsafe_path` 가 아니다). 벡터 `dispositions` 의 두 행은 macOS 에서 진짜 파일
        // (`out/b\c.png`, `sub/.git`)이고, `walks` 의 다섯 행은 가짜 목록(UTF-8 · UTF-8 이 아닌 이름)이다
        let doc = vector();
        let pick = |key: &str| -> Vec<Value> {
            rows(&doc, key).into_iter().filter(|r| r.get("id").and_then(Value::as_str).is_some_and(|i| i.ends_with("_is_a_policy_error"))).collect()
        };
        let (real, listed) = (pick("dispositions"), pick("walks"));
        assert_eq!((real.len(), listed.len()), (2, 5));
        for row in &real {
            assert_eq!(row.get("log"), Some(&Value::Array(vec![Value::Str("lane: #7 artifacts: PolicyError".into())])));
            check_disposition_row(row);
        }
        for row in &listed {
            assert_eq!(row.get("log"), Some(&Value::Array(vec![Value::Str("lane: #7 artifacts: PolicyError".into())])));
            check_walk_row(row);
        }
    }

    #[test]
    fn rw18_f50_the_finish_dispositions_are_pythons() {
        // RW18 (c) · F50 — 보내기 직전의 처분(벡터 `finish_dispositions`, Python `_JobSender._send_finish`
        // 의 답): 올린 묶음만 영수증의 sha256 으로 그대로 가고(영수증에 sha 가 없으면 null), `pending` ·
        // `failed` · `skipped` 는 `failed` + `upload_failed`, 묶음이 없는 처분은 모은 그대로, 처분이 없으면
        // 필드도 없다. `upload_failed` 여도 잡의 결과(`outcome` · `exit_code`)는 그대로다
        let srv = start(|_, _| Some(answer(200, "{}")));
        let client = Arc::new(crate::client::WorkerClient::new(&srv.url(), "tok").unwrap());
        let doc = vector();
        let rows = rows(&doc, "finish_dispositions");
        assert_eq!(rows.len(), 8);
        for row in rows {
            let id = row.get("id").and_then(Value::as_str).unwrap().to_string();
            let ob = JobOutbox::new(None);
            {
                let mut s = ob.state();
                s.finish = row.get("finish").cloned();
                s.bundle = row.get("bundle").cloned().filter(|b| *b != Value::Null);
            }
            let s = JobSender::new(fake(), 7, Arc::new(ob), client.clone(), None, false);
            assert!(s.attempt(Step::Finish), "{id}");
            let reqs = srv.requests();
            let fin = reqs.last().unwrap();
            assert!(fin.request_line().starts_with("POST /worker/jobs/7/finish "), "{id}");
            let body = json::parse(std::str::from_utf8(&fin.body).unwrap()).unwrap();
            let want = row.get("expect").unwrap();
            for key in ["outcome", "exit_code", "summary"] {
                assert_eq!(body.get(key).cloned().unwrap_or(Value::Null), want.get(key).cloned().unwrap(), "{id}: {key}");
            }
            assert_eq!(Value::Bool(body.get("artifacts").is_some()), want.get("has_artifacts").cloned().unwrap(), "{id}");
            let sent = body.get("artifacts").cloned().unwrap_or(Value::Null);
            assert_eq!(crate::client::dumps(&sent), crate::client::dumps(want.get("artifacts").unwrap()), "{id}");
        }
    }

    #[test]
    fn rw18_c_b8_3_b_finish_sent_first_behind_the_bundle_names_only_the_bundle() {
        // RW18 (c) · batch-8 #3 — 로그는 다 갔고 묶음만 5xx 로 밀렸다. 끝난 지 300초가 지나면 finish 가
        // 먼저 가며 남은 묶음만 말하고, 처분은 `upload_failed` 다(Python test_b8_3_b 의 짝)
        let srv = start(|req, _| Some(if req.request_line().starts_with("PUT ") { answer(503, r#"{"error": "busy"}"#) } else { answer(200, "{}") }));
        let d = tmp("b8-3-b");
        let path = d.join(BUNDLE_NAME);
        std::fs::write(&path, b"tar").unwrap();
        let (p, s) = queued(&srv.url(), JobOutbox::new(None), &path, None);
        *lock(&p.wall) = 1_000_000.0 + crate::sender::FINISH_HOLD_SECONDS + 1.0;
        let steps = drive(&s, 10);
        assert_eq!(steps, vec![Step::Artifacts, Step::Finish]);
        let sent = sent_artifacts(&srv);
        assert_eq!(sent.get("reason_code"), Some(&Value::Str("upload_failed".into())));
        let said: Vec<String> = lock(&p.logs).iter().filter(|l| l.contains("not sent")).cloned().collect();
        assert_eq!(said, vec!["#7 report: the finish goes first 300s after the job ended; not sent: the bundle (upload_failed)".to_string()]);
        let _ = std::fs::remove_dir_all(&d);
    }
}
