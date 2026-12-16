//! 잡 하나의 보고 큐와 세션 폴더 파일 쓰기(M5u PR3 · RW3, 정본은 Python
//! `src/remote_ci_monitor/remote_worker.py` 의 `JobOutbox` · `_write_json` · `_write_json_unsynced` ·
//! `_fsync_dir` · `_read_json`).
//!
//! 세션 폴더의 `jobs/<id>/` 에 `stream.log`(서버로 가는 스트림 바이트 그대로)와 `outbox.json`(보낼
//! phase · `acked` · finish · 끝난 시각 · 산출물 묶음 · `done` …)을 둔다. Python 워커와 Rust 워커가 같은
//! 폴더를 이어 쓰므로(되돌리기, M5u §4.3) 두 구현은 같은 상태에서 같은 바이트를 쓴다. 바이트 꼴은
//! `json.dumps(data, sort_keys=True)` — `\uXXXX` 이스케이프 · `", "` · `": "` · Python 의 실수
//! 표기(`1767571200.0`)다(디스크 골든 `tests/golden/worker/disk/`).
//!
//! 쓰기는 임시 파일 → fsync → rename → 폴더 fsync 다(P6-1 G1). 읽는 쪽이 반쯤 쓴 파일을 보지 않고,
//! OS 가 죽은 뒤에도 빈 파일이 남지 않는다. 실패하면 임시 파일을 지운다(G2).

use std::fs::{File, OpenOptions};
use std::io::{self, Read, Seek, SeekFrom, Write};
#[cfg(unix)]
use std::os::fd::AsRawFd;
use std::path::{Path, PathBuf};
use std::sync::{Mutex, MutexGuard};

use json::Value;

/// 스풀 파일 이름(서버로 가는 스트림 바이트 그대로)
pub const STREAM_FILE: &str = "stream.log";
/// 보고 큐 파일 이름
pub const OUTBOX_FILE: &str = "outbox.json";

/// Python `json` 과 같은 바이트를 읽고 쓰는 작은 JSON(M5u §4.1 의 2). 크레이트 허용 목록에
/// `serde_json` 이 있지만 그 출력은 Python 과 바이트가 다르다(실수 표기 · 이스케이프 · 구분자).
/// 읽기는 `json.loads` 가 받는 것을 받는다(`NaN` · `Infinity`, 같은 키는 뒤의 값).
pub mod json {
    use std::fmt::Write as _;

    #[derive(Debug, Clone, PartialEq)]
    pub enum Value {
        Null,
        Bool(bool),
        Int(i128),
        /// `i128` 을 넘는 정수 — Python 은 그대로 들고 그대로 쓴다. 숫자 글자를 둔다
        BigInt(String),
        Float(f64),
        Str(String),
        Array(Vec<Value>),
        /// 키 순서는 읽은 순서다(Python `dict`). 같은 키는 첫 자리에 뒤의 값
        Object(Vec<(String, Value)>),
    }

    impl Value {
        pub fn get(&self, key: &str) -> Option<&Value> {
            match self {
                Value::Object(items) => items.iter().find(|(k, _)| k == key).map(|(_, v)| v),
                _ => None,
            }
        }

        pub fn as_str(&self) -> Option<&str> {
            match self {
                Value::Str(s) => Some(s),
                _ => None,
            }
        }

        /// Python `isinstance(v, int)` — `bool` 도 int 다(`True` 는 1)
        pub fn as_py_int(&self) -> Option<i128> {
            match self {
                Value::Int(n) => Some(*n),
                Value::Bool(b) => Some(i128::from(*b)),
                _ => None,
            }
        }

        /// `isinstance(v, int) and not isinstance(v, bool)`
        pub fn as_strict_int(&self) -> Option<i128> {
            match self {
                Value::Int(n) => Some(*n),
                _ => None,
            }
        }

        /// `isinstance(v, (int, float))` 의 float 값(`bool` 포함, Python 과 같다)
        pub fn as_py_number(&self) -> Option<f64> {
            match self {
                Value::Int(n) => Some(*n as f64),
                Value::Bool(b) => Some(f64::from(u8::from(*b))),
                Value::Float(f) => Some(*f),
                Value::BigInt(s) => s.parse().ok(),
                _ => None,
            }
        }

        pub fn is_object(&self) -> bool {
            matches!(self, Value::Object(_))
        }

        /// 키 순서를 보지 않는 같음(Python `dict ==`)
        pub fn same(&self, other: &Value) -> bool {
            match (self, other) {
                (Value::Object(a), Value::Object(b)) => {
                    a.len() == b.len()
                        && a.iter().all(|(k, v)| other.get(k).is_some_and(|w| v.same(w)))
                        && b.iter().all(|(k, _)| self.get(k).is_some())
                }
                (Value::Array(a), Value::Array(b)) => {
                    a.len() == b.len() && a.iter().zip(b).all(|(x, y)| x.same(y))
                }
                (Value::Int(a), Value::Float(b)) | (Value::Float(b), Value::Int(a)) => {
                    (*a as f64) == *b
                }
                (Value::Bool(a), Value::Int(b)) | (Value::Int(b), Value::Bool(a)) => {
                    i128::from(*a) == *b
                }
                _ => self == other,
            }
        }
    }

    /// 키 · 값 쌍으로 객체를 만든다
    pub fn object(items: Vec<(&str, Value)>) -> Value {
        Value::Object(items.into_iter().map(|(k, v)| (k.to_string(), v)).collect())
    }

    pub fn opt_str(v: Option<&str>) -> Value {
        v.map_or(Value::Null, |s| Value::Str(s.to_string()))
    }

    // ── 쓰기: json.dumps(value, sort_keys=True) ─────────────────────────────

    /// `json.dumps(value, sort_keys=True)` 와 같은 글
    pub fn dumps_sorted(value: &Value) -> String {
        let mut out = String::new();
        write_value(&mut out, value);
        out
    }

    fn write_value(out: &mut String, value: &Value) {
        match value {
            Value::Null => out.push_str("null"),
            Value::Bool(true) => out.push_str("true"),
            Value::Bool(false) => out.push_str("false"),
            Value::Int(n) => {
                let _ = write!(out, "{n}");
            }
            Value::BigInt(s) => out.push_str(s),
            Value::Float(f) => out.push_str(&json_float(*f)),
            Value::Str(s) => write_str(out, s),
            Value::Array(items) => {
                out.push('[');
                for (i, item) in items.iter().enumerate() {
                    if i > 0 {
                        out.push_str(", ");
                    }
                    write_value(out, item);
                }
                out.push(']');
            }
            Value::Object(items) => {
                let mut sorted: Vec<&(String, Value)> = items.iter().collect();
                // Python 의 str 비교는 코드 포인트 순서 — UTF-8 바이트 순서와 같다
                sorted.sort_by(|a, b| a.0.cmp(&b.0));
                out.push('{');
                for (i, (k, v)) in sorted.into_iter().enumerate() {
                    if i > 0 {
                        out.push_str(", ");
                    }
                    write_str(out, k);
                    out.push_str(": ");
                    write_value(out, v);
                }
                out.push('}');
            }
        }
    }

    /// `ensure_ascii=True` 의 문자열: `"` `\` 와 제어 문자 · 비 ASCII(0x7f 포함)는 이스케이프,
    /// 16진은 소문자, BMP 밖은 대리 쌍
    fn write_str(out: &mut String, s: &str) {
        out.push('"');
        for c in s.chars() {
            match c {
                '"' => out.push_str("\\\""),
                '\\' => out.push_str("\\\\"),
                '\n' => out.push_str("\\n"),
                '\r' => out.push_str("\\r"),
                '\t' => out.push_str("\\t"),
                '\u{8}' => out.push_str("\\b"),
                '\u{c}' => out.push_str("\\f"),
                ' '..='~' => out.push(c),
                _ => {
                    let mut buf = [0u16; 2];
                    for unit in c.encode_utf16(&mut buf) {
                        let _ = write!(out, "\\u{unit:04x}");
                    }
                }
            }
        }
        out.push('"');
    }

    /// JSON 의 실수 — `float.__repr__`, 끝없는 값은 `Infinity` · `NaN`(Python 의 `allow_nan`)
    pub fn json_float(f: f64) -> String {
        if f.is_nan() {
            return "NaN".into();
        }
        if f.is_infinite() {
            return if f > 0.0 { "Infinity".into() } else { "-Infinity".into() };
        }
        py_float_repr(f)
    }

    /// Python `repr(float)`: 가장 짧은 왕복 자릿수, 10진 지수가 -4 이상 16 미만이면 고정 소수점
    /// (`.0` 을 붙인다), 아니면 `1e+16` · `1.5e-05` 꼴
    pub fn py_float_repr(f: f64) -> String {
        if f.is_nan() {
            return "nan".into();
        }
        if f.is_infinite() {
            return if f > 0.0 { "inf".into() } else { "-inf".into() };
        }
        let sci = format!("{f:e}"); // 가장 짧은 자릿수: "-1.5e-7", "0e0"
        let (negative, sci) = match sci.strip_prefix('-') {
            Some(rest) => (true, rest),
            None => (false, sci.as_str()),
        };
        let (mantissa, exp) = sci.split_once('e').unwrap_or((sci, "0"));
        let exp: i32 = exp.parse().unwrap_or(0);
        let digits: String = mantissa.chars().filter(|c| *c != '.').collect();
        let mut out = String::new();
        if negative {
            out.push('-');
        }
        let decpt = exp + 1;
        if (-4..16).contains(&exp) {
            if decpt <= 0 {
                out.push_str("0.");
                out.push_str(&"0".repeat((-decpt) as usize));
                out.push_str(&digits);
            } else if decpt as usize >= digits.len() {
                out.push_str(&digits);
                out.push_str(&"0".repeat(decpt as usize - digits.len()));
                out.push_str(".0");
            } else {
                out.push_str(&digits[..decpt as usize]);
                out.push('.');
                out.push_str(&digits[decpt as usize..]);
            }
        } else {
            out.push_str(&digits[..1]);
            if digits.len() > 1 {
                out.push('.');
                out.push_str(&digits[1..]);
            }
            let _ = write!(out, "e{}{:02}", if exp < 0 { '-' } else { '+' }, exp.abs());
        }
        out
    }

    // ── 읽기: json.loads ────────────────────────────────────────────────────

    /// `json.loads(text)`. 받지 않는 글이면 None. UTF-8 BOM 으로 시작하면 Python 처럼 거절한다
    pub fn parse(text: &str) -> Option<Value> {
        if text.starts_with('\u{feff}') {
            return None;
        }
        let mut p = Parser { t: text, s: text.as_bytes(), i: 0 };
        p.ws();
        let v = p.value(0)?;
        p.ws();
        (p.i == p.s.len()).then_some(v)
    }

    /// 중첩 상한 — Python 의 재귀 상한(1000) 근처에서 RecursionError(ValueError 아님)가 나는 대신
    /// 여기서는 거절한다
    const MAX_DEPTH: usize = 900;

    /// Python 이 10진 글에서 읽는 정수의 최대 자리 수(`sys.int_info.default_max_str_digits`)
    const INT_MAX_STR_DIGITS: usize = 4300;

    struct Parser<'a> {
        t: &'a str,
        s: &'a [u8],
        i: usize,
    }

    impl Parser<'_> {
        fn ws(&mut self) {
            while self.i < self.s.len() && matches!(self.s[self.i], b' ' | b'\t' | b'\n' | b'\r') {
                self.i += 1;
            }
        }

        fn eat(&mut self, lit: &str) -> bool {
            if self.s[self.i..].starts_with(lit.as_bytes()) {
                self.i += lit.len();
                true
            } else {
                false
            }
        }

        fn value(&mut self, depth: usize) -> Option<Value> {
            if depth > MAX_DEPTH { // mutcheck: rs-json-depth-unlimited
                return None;
            }
            match *self.s.get(self.i)? {
                b'{' => self.object(depth),
                b'[' => self.array(depth),
                b'"' => self.string().map(Value::Str),
                b'n' if self.eat("null") => Some(Value::Null),
                b't' if self.eat("true") => Some(Value::Bool(true)),
                b'f' if self.eat("false") => Some(Value::Bool(false)),
                b'N' if self.eat("NaN") => Some(Value::Float(f64::NAN)),
                b'I' if self.eat("Infinity") => Some(Value::Float(f64::INFINITY)),
                b'-' if self.eat("-Infinity") => Some(Value::Float(f64::NEG_INFINITY)),
                b'-' | b'0'..=b'9' => self.number(),
                _ => None,
            }
        }

        fn object(&mut self, depth: usize) -> Option<Value> {
            self.i += 1;
            let mut items: Vec<(String, Value)> = Vec::new();
            // 키 → 자리. 같은 키를 목록에서 찾으면 키가 많은 파일에서 제곱으로 느려진다(P6-1 LOW L6)
            let mut seen: std::collections::HashMap<String, usize> = std::collections::HashMap::new();
            self.ws();
            if self.eat("}") {
                return Some(Value::Object(items));
            }
            loop {
                self.ws();
                if self.s.get(self.i) != Some(&b'"') {
                    return None;
                }
                let key = self.string()?;
                self.ws();
                if !self.eat(":") {
                    return None;
                }
                self.ws();
                let v = self.value(depth + 1)?;
                // 같은 키는 첫 자리에 뒤의 값(Python `dict`)
                match seen.get(&key) {
                    Some(&at) => items[at].1 = v,
                    None => {
                        seen.insert(key.clone(), items.len());
                        items.push((key, v));
                    }
                }
                self.ws();
                if self.eat(",") {
                    continue;
                }
                if self.eat("}") {
                    return Some(Value::Object(items));
                }
                return None;
            }
        }

        fn array(&mut self, depth: usize) -> Option<Value> {
            self.i += 1;
            let mut items = Vec::new();
            self.ws();
            if self.eat("]") {
                return Some(Value::Array(items));
            }
            loop {
                self.ws();
                items.push(self.value(depth + 1)?);
                self.ws();
                if self.eat(",") {
                    continue;
                }
                if self.eat("]") {
                    return Some(Value::Array(items));
                }
                return None;
            }
        }

        fn hex4(&mut self) -> Option<u32> {
            let h = self.s.get(self.i..self.i + 4)?;
            let h = std::str::from_utf8(h).ok()?;
            if !h.bytes().all(|b| b.is_ascii_hexdigit()) {
                return None;
            }
            self.i += 4;
            u32::from_str_radix(h, 16).ok()
        }

        fn string(&mut self) -> Option<String> {
            self.i += 1;
            let mut out = String::new();
            loop {
                let b = *self.s.get(self.i)?;
                match b {
                    b'"' => {
                        self.i += 1;
                        return Some(out);
                    }
                    b'\\' => {
                        self.i += 1;
                        let e = *self.s.get(self.i)?;
                        self.i += 1;
                        match e {
                            b'"' => out.push('"'),
                            b'\\' => out.push('\\'),
                            b'/' => out.push('/'),
                            b'b' => out.push('\u{8}'),
                            b'f' => out.push('\u{c}'),
                            b'n' => out.push('\n'),
                            b'r' => out.push('\r'),
                            b't' => out.push('\t'),
                            b'u' => {
                                let hi = self.hex4()?;
                                let c = if (0xd800..0xdc00).contains(&hi)
                                    && self.s[self.i..].starts_with(b"\\u")
                                {
                                    let save = self.i;
                                    self.i += 2;
                                    match self.hex4() {
                                        Some(lo) if (0xdc00..0xe000).contains(&lo) => {
                                            0x10000 + ((hi - 0xd800) << 10) + (lo - 0xdc00)
                                        }
                                        _ => {
                                            self.i = save;
                                            hi
                                        }
                                    }
                                } else {
                                    hi
                                };
                                // 짝 없는 대리 값은 Rust 글자가 못 든다 — U+FFFD 로 둔다
                                out.push(char::from_u32(c).unwrap_or('\u{fffd}'));
                            }
                            _ => return None,
                        }
                    }
                    0..=0x1f => return None, // strict: 문자열 안의 제어 문자
                    _ => {
                        // UTF-8 한 글자를 통째로(`i` 는 늘 글자 경계에 있다)
                        let c = self.t.get(self.i..)?.chars().next()?;
                        out.push(c);
                        self.i += c.len_utf8();
                    }
                }
            }
        }

        fn number(&mut self) -> Option<Value> {
            let start = self.i;
            if self.s[self.i] == b'-' {
                self.i += 1;
            }
            match self.s.get(self.i)? {
                b'0' => self.i += 1,
                b'1'..=b'9' => {
                    while self.s.get(self.i).is_some_and(u8::is_ascii_digit) {
                        self.i += 1;
                    }
                }
                _ => return None,
            }
            let mut float = false;
            if self.s.get(self.i) == Some(&b'.')
                && self.s.get(self.i + 1).is_some_and(u8::is_ascii_digit)
            {
                float = true;
                self.i += 1;
                while self.s.get(self.i).is_some_and(u8::is_ascii_digit) {
                    self.i += 1;
                }
            }
            if matches!(self.s.get(self.i), Some(b'e' | b'E')) {
                let save = self.i;
                self.i += 1;
                if matches!(self.s.get(self.i), Some(b'+' | b'-')) {
                    self.i += 1;
                }
                if self.s.get(self.i).is_some_and(u8::is_ascii_digit) {
                    float = true;
                    while self.s.get(self.i).is_some_and(u8::is_ascii_digit) {
                        self.i += 1;
                    }
                } else {
                    self.i = save;
                }
            }
            let text = std::str::from_utf8(&self.s[start..self.i]).ok()?;
            if float {
                return text.parse().ok().map(Value::Float);
            }
            // Python 3.11 의 `int()` 는 4300 자리(부호 빼고)를 넘는 글을 ValueError 로 거절한다
            // (`sys.int_info.default_max_str_digits`) — `json.loads` 도 그래서 받지 않는다
            if text.trim_start_matches('-').len() > INT_MAX_STR_DIGITS { // mutcheck: rs-json-int-digit-limit
                return None;
            }
            // i128 밖의 정수는 글자 그대로 — Python 의 int 와 같은 출력이다
            Some(match text.parse::<i128>() {
                Ok(n) => Value::Int(n),
                Err(_) => Value::BigInt(text.to_string()),
            })
        }
    }
}

// ── 파일 쓰기 · 읽기 ─────────────────────────────────────────────────────────

/// `errno` 의 C 문구(Python `OSError.strerror` — `os.strerror(errno)` 와 같다)
#[cfg(windows)]
pub fn strerror(_e: &io::Error) -> Option<String> {
    // Windows 의 오류 문장은 Python 워커의 Windows 문장과 같게 R3 의 골든이 맞춘다(F47)
    None
}

/// `errno` 의 C 문구(Python `OSError.strerror` — `os.strerror(errno)` 와 같다)
#[cfg(unix)]
pub fn strerror(e: &io::Error) -> Option<String> {
    let n = e.raw_os_error()?;
    // `strerror` 는 정적 버퍼를 돌려줄 수 있어 스레드에 안전하지 않다 — 레인 · 보고 스레드가 함께
    // 부른다. XSI `strerror_r` 로 제 버퍼에 받는다(glibc 에서도 libc 크레이트가 XSI 판을 잇는다)
    // 모르는 errno 면 EINVAL 을 돌려주면서도 「Unknown error: N」 을 채운다 — `os.strerror` 도 그 글이다
    let mut buf = [0 as libc::c_char; 256];
    unsafe { libc::strerror_r(n, buf.as_mut_ptr(), buf.len()) };
    buf[buf.len() - 1] = 0;
    let text = unsafe { std::ffi::CStr::from_ptr(buf.as_ptr()) }.to_string_lossy().into_owned();
    (!text.is_empty()).then_some(text)
}

/// 시험만 쓰는 끼우개(결정 373 — 릴리스에는 없다). 스레드마다 따로라 병렬 시험이 서로 닿지 않는다
#[cfg(test)]
pub(crate) mod hooks {
    use std::cell::{Cell, RefCell};

    thread_local! {
        /// 부른 차례: "file"(파일 fsync) · "rename" · "dir"(폴더 fsync)
        pub(crate) static SEEN: RefCell<Vec<&'static str>> = const { RefCell::new(Vec::new()) };
        /// 이 errno 로 rename 을 실패시킨다
        pub(crate) static FAIL_RENAME: Cell<Option<i32>> = const { Cell::new(None) };
        /// 이 errno 로 폴더 fsync 를 실패시킨다
        pub(crate) static FAIL_DIR_SYNC: Cell<Option<i32>> = const { Cell::new(None) };
    }

    pub(crate) fn seen(what: &'static str) {
        SEEN.with(|s| s.borrow_mut().push(what));
    }

    #[cfg_attr(windows, allow(dead_code))] // 쓰는 시험이 POSIX 만이다
    pub(crate) fn take_seen() -> Vec<&'static str> {
        SEEN.with(|s| std::mem::take(&mut *s.borrow_mut()))
    }
}

fn sync_file(file: &File) -> io::Result<()> {
    #[cfg(test)]
    hooks::seen("file");
    file.sync_all()
}

fn rename(from: &Path, to: &Path) -> io::Result<()> {
    #[cfg(test)]
    {
        hooks::seen("rename");
        if let Some(errno) = hooks::FAIL_RENAME.with(|c| c.get()) {
            return Err(io::Error::from_raw_os_error(errno));
        }
    }
    std::fs::rename(from, to)
}

/// 같은 폴더의 임시 이름 `.<이름>.<8 hex>`(Python `secrets.token_hex(4)`)
fn temp_name(path: &Path) -> PathBuf {
    let mut raw = [0u8; 4];
    let ok = File::open("/dev/urandom").and_then(|mut f| f.read_exact(&mut raw)).is_ok();
    if !ok {
        let n = std::time::SystemTime::now()
            .duration_since(std::time::UNIX_EPOCH)
            .map(|d| d.subsec_nanos())
            .unwrap_or(0)
            ^ std::process::id();
        raw = n.to_le_bytes();
    }
    let hex: String = raw.iter().map(|b| format!("{b:02x}")).collect();
    let name = path.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
    path.with_file_name(format!(".{name}.{hex}"))
}

/// 새로 쓸 파일을 연다(있으면 비운다). fd 는 close-on-exec 다 — 워커가 띄운 잡 프로세스와 그 자손이
/// `outbox.json` · 세션 파일의 fd 를 물려받지 않는다(RW2 (b), Python `open()` 의 비상속 fd)
fn create_file(path: &Path) -> io::Result<File> {
    File::create(path) // mutcheck: rs-outbox-json-fd-inherited
}

/// Python `_write_json`: 임시 파일에 쓰고 fsync 한 뒤 rename, 그 폴더도 fsync. 실패하면 임시 파일을
/// 지우고 그 오류(Err). 저장은 됐는데 폴더 fsync 만 실패하면 Ok(Some(그 오류)) — 부른 쪽이 말한다
pub fn write_json(path: &Path, data: &Value) -> io::Result<Option<io::Error>> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)?;
    }
    let tmp = temp_name(path);
    let written = (|| {
        let mut fh = create_file(&tmp)?;
        fh.write_all(json::dumps_sorted(data).as_bytes())?;
        fh.flush()?;
        sync_file(&fh)?; // mutcheck: rs-json-not-synced-before-rename
        drop(fh);
        rename(&tmp, path)
    })();
    if let Err(e) = written {
        let _ = std::fs::remove_file(&tmp); // mutcheck: rs-failed-save-leaves-temp
        return Err(e);
    }
    Ok(fsync_dir(path.parent().unwrap_or(Path::new(".")))) // mutcheck: rs-json-folder-not-synced
}

/// Python `_write_json_unsynced`: 임시 파일 → rename, fsync 는 하지 않는다(`ok_at.json` 용)
pub fn write_json_unsynced(path: &Path, data: &Value) -> io::Result<()> {
    if let Some(parent) = path.parent() {
        std::fs::create_dir_all(parent)?;
    }
    let tmp = temp_name(path);
    let written = std::fs::write(&tmp, json::dumps_sorted(data)).and_then(|_| rename(&tmp, path));
    if written.is_err() {
        let _ = std::fs::remove_file(&tmp);
    }
    written
}

/// Python `_fsync_dir`: 이름 바꾸기를 디스크에 남긴다. 폴더를 못 열면 건너뛰고(None), 연 폴더의
/// fsync 가 실패하면 그 오류를 돌려준다 — 삼키지 않는다(batch-5 #5)
pub fn fsync_dir(folder: &Path) -> Option<io::Error> {
    let Ok(dir) = File::open(folder) else {
        return None;
    };
    match sync_dir(&dir) {
        Ok(()) => None,
        Err(e) => Some(e), // mutcheck: rs-dir-sync-error-swallowed
    }
}

fn sync_dir(dir: &File) -> io::Result<()> {
    #[cfg(test)]
    {
        hooks::seen("dir");
        if let Some(errno) = hooks::FAIL_DIR_SYNC.with(|c| c.get()) {
            return Err(io::Error::from_raw_os_error(errno));
        }
    }
    #[cfg(windows)]
    {
        let _ = dir; // 폴더는 열리지 않아 여기까지 오지 않는다 — NTFS 는 이름 바꾸기를 기록한다
        Ok(())
    }
    #[cfg(unix)]
    match unsafe { libc::fsync(dir.as_raw_fd()) } {
        0 => Ok(()),
        _ => Err(io::Error::last_os_error()),
    }
}

/// Python `_read_json`: UTF-8 로 읽어 JSON 객체면 그 값, 아니면(없음 · 깨짐 · 객체 아님) None
pub fn read_json(path: &Path) -> Option<Value> {
    let bytes = std::fs::read(path).ok()?;
    let text = String::from_utf8(bytes).ok()?;
    json::parse(&text).filter(Value::is_object)
}

// ── 보고 큐 ──────────────────────────────────────────────────────────────────

/// `JobOutbox` 의 상태(Python 의 같은 이름 필드). `JobOutbox::state()` 로 잠그고 바꾼다
#[derive(Debug, Default)]
pub struct State {
    mem: Vec<u8>,
    fh: Option<File>,
    /// 그 잡이 낸 스트림 바이트(깨진 뒤에도 센다)
    pub length: u64,
    /// 스풀에 실제로 있는 바이트
    pub written: u64,
    pub broken: bool,
    /// 서버가 2xx 로 확인한 오프셋(하한)
    pub acked: u64,
    pub phase: Option<String>,
    pub finish: Option<Value>,
    pub ended_at: Option<f64>,
    pub bundle: Option<Value>,
    pub log_stopped: bool,
    pub done: bool,
}

type LogFn = Box<dyn Fn(&str) + Send + Sync>;
type DirErrorFn = Box<dyn Fn(&io::Error) + Send + Sync>;

/// 한 잡의 보고 큐(M5t-b §4.4 · §4.5, 결정 271 · 337). 폴더가 없으면 메모리에만 둔다
pub struct JobOutbox {
    pub folder: Option<PathBuf>,
    /// 저장 실패를 말할 곳(워커 로그). 없으면 말하지 않는다(P6-1 G2)
    log: Option<LogFn>,
    /// 줄 머리 — 죽은 세션 D 의 큐는 `dead session <D> #N`. 없으면 `#N`
    label: Option<String>,
    /// 이름 바꾸기 뒤 폴더 fsync 가 실패했을 때 부를 것
    on_dir_error: Option<DirErrorFn>,
    save_failed_said: Mutex<bool>,
    state: Mutex<State>,
    /// 저장 하나(스냅숏 → 쓰기 → 이름 바꾸기)를 통째로 줄 세운다 — 옛 스냅숏이 나중에 이름을
    /// 바꾸지 않게(RL14 a b)
    save_lock: Mutex<()>,
    /// 시험 훅 — 스냅숏 뒤 · 쓰기 전. 꺼내서 부른다(훅의 잠금이 저장을 줄 세우면 안 된다)
    #[cfg(test)]
    pub(crate) before_write: Mutex<Option<std::sync::Arc<dyn Fn() + Send + Sync>>>,
}

fn lock<T>(m: &Mutex<T>) -> MutexGuard<'_, T> {
    m.lock().unwrap_or_else(|e| e.into_inner())
}

impl JobOutbox {
    pub fn new(folder: Option<PathBuf>) -> JobOutbox {
        JobOutbox {
            folder,
            log: None,
            label: None,
            on_dir_error: None,
            save_failed_said: Mutex::new(false),
            state: Mutex::new(State::default()),
            save_lock: Mutex::new(()),
            #[cfg(test)]
            before_write: Mutex::new(None),
        }
    }

    pub fn with_log(mut self, log: LogFn) -> JobOutbox {
        self.log = Some(log);
        self
    }

    pub fn with_label(mut self, label: String) -> JobOutbox {
        self.label = Some(label);
        self
    }

    pub fn with_dir_error(mut self, f: DirErrorFn) -> JobOutbox {
        self.on_dir_error = Some(f);
        self
    }

    /// 상태를 잠근다(Python 이 필드를 바로 읽고 쓰는 자리)
    pub fn state(&self) -> MutexGuard<'_, State> {
        lock(&self.state)
    }

    /// Python `JobOutbox.load`: 죽은 세션 · exec 전 이미지가 남긴 큐. `outbox.json` 이 없거나
    /// 깨졌으면 None
    pub fn load(folder: &Path) -> Option<JobOutbox> {
        let data = read_json(&folder.join(OUTBOX_FILE))?;
        let ob = JobOutbox::new(Some(folder.to_path_buf()));
        let size = std::fs::metadata(folder.join(STREAM_FILE)).map(|m| m.len()).unwrap_or(0);
        {
            let mut s = ob.state();
            s.broken = matches!(data.get("broken"), Some(Value::Bool(true)));
            s.written = size;
            let counted = data.get("length").and_then(Value::as_py_int);
            s.length = match counted {
                Some(n) if s.broken => (size as i128).max(n).clamp(0, i128::from(u64::MAX)) as u64,
                _ => size,
            };
            let acked = data.get("acked").and_then(Value::as_py_int);
            s.acked = match acked {
                Some(n) if 0 <= n && n <= i128::from(s.length) => n as u64,
                _ => 0,
            };
            s.phase = data.get("phase").and_then(Value::as_str).map(str::to_string);
            s.finish = data.get("finish").filter(|v| v.is_object()).cloned();
            s.ended_at = data.get("ended_at").and_then(Value::as_py_number);
            s.bundle = data.get("bundle").filter(|v| v.is_object()).cloned();
            s.log_stopped = matches!(data.get("log_stopped"), Some(Value::Bool(true)));
            s.done = matches!(data.get("done"), Some(Value::Bool(true)));
        }
        Some(ob)
    }

    /// 저장할 문서 — Python `save` 의 `data` 와 같은 아홉 키
    pub fn snapshot(&self) -> Value {
        let s = self.state();
        json::object(vec![
            ("acked", Value::Int(i128::from(s.acked))),
            ("phase", json::opt_str(s.phase.as_deref())),
            ("finish", s.finish.clone().unwrap_or(Value::Null)),
            ("ended_at", s.ended_at.map_or(Value::Null, Value::Float)),
            ("bundle", s.bundle.clone().unwrap_or(Value::Null)),
            ("log_stopped", Value::Bool(s.log_stopped)),
            ("done", Value::Bool(s.done)),
            ("broken", Value::Bool(s.broken)),
            ("length", Value::Int(i128::from(s.length))),
        ])
    }

    /// Python `JobOutbox.save`. 실패하면 한 번 말하고(다시 되면 다음 실패도 한 번) 메모리에 둔다
    pub fn save(&self) {
        let Some(folder) = self.folder.as_ref() else {
            return;
        };
        let unsynced = {
            let _order = lock(&self.save_lock); // mutcheck: rs-outbox-save-out-of-order
            let data = self.snapshot();
            #[cfg(test)]
            {
                let hook = lock(&self.before_write).clone();
                if let Some(f) = hook {
                    f();
                }
            }
            match write_json(&folder.join(OUTBOX_FILE), &data) {
                Err(e) => {
                    let mut said = lock(&self.save_failed_said);
                    if !*said { // mutcheck: rs-outbox-save-failure-silent
                        *said = true;
                        if let Some(log) = &self.log {
                            let who = self.label.clone().unwrap_or_else(|| {
                                format!("#{}", folder.file_name().unwrap_or_default().to_string_lossy())
                            });
                            let why = strerror(&e).unwrap_or_else(|| "OSError".into());
                            log(&format!(
                                "{who} report: cannot save {OUTBOX_FILE} ({why}) — the report is only in \
                                 memory; a restart before it is sent loses it"
                            ));
                        }
                    }
                    return;
                }
                Ok(unsynced) => {
                    *lock(&self.save_failed_said) = false;
                    unsynced
                }
            }
        };
        if let (Some(e), Some(f)) = (unsynced, &self.on_dir_error) {
            f(&e);
        }
    }

    /// 관찰자의 `output` — 펌프를 막지 않는다(네트워크는 보내는 스레드가)
    pub fn append(&self, data: &[u8]) {
        if data.is_empty() {
            return;
        }
        let broke = {
            let mut s = self.state();
            s.length += data.len() as u64;
            if s.broken {
                return;
            }
            let Some(folder) = self.folder.as_ref() else {
                s.mem.extend_from_slice(data);
                s.written += data.len() as u64;
                return;
            };
            let wrote = (|| {
                if s.fh.is_none() {
                    std::fs::create_dir_all(folder)?;
                    // fd 는 close-on-exec 다(std 가 O_CLOEXEC 를 단다) — 잡 프로세스가 물려받지 않는다(RW2 (b))
                    s.fh = Some(
                        OpenOptions::new().create(true).append(true).open(folder.join(STREAM_FILE))?, // mutcheck: rs-stream-log-fd-inherited
                    );
                }
                let fh = s.fh.as_mut().expect("opened above");
                fh.write_all(data)?;
                fh.flush()
            })();
            match wrote {
                Ok(()) => {
                    s.written += data.len() as u64;
                    false
                }
                Err(_) => {
                    s.broken = true; // 그 뒤 바이트는 세기만 한다 — 서버는 log_complete 거짓
                    true
                }
            }
        };
        if broke {
            self.save();
        }
    }

    /// 스풀의 `[start, start + limit)` 에서 있는 만큼. 파일을 못 읽거나 `written` 보다 짧으면
    /// None(빈 바이트와 다르다)
    pub fn read(&self, start: u64, limit: u64) -> Option<Vec<u8>> {
        let folder = {
            let s = self.state();
            let end = s.written.min(start.saturating_add(limit));
            if start >= end {
                return Some(Vec::new());
            }
            match self.folder.as_ref() {
                None => return Some(s.mem[start as usize..end as usize].to_vec()),
                Some(f) => (f.clone(), end),
            }
        };
        let (folder, end) = folder;
        let want = (end - start) as usize;
        let mut data = Vec::with_capacity(want);
        let read = (|| {
            let mut fh = File::open(folder.join(STREAM_FILE))?;
            fh.seek(SeekFrom::Start(start))?;
            fh.take(want as u64).read_to_end(&mut data)
        })();
        if read.is_err() {
            return None;
        }
        // 파일이 `written` 보다 짧다(잘렸다) — 앞부분이나 빈 바이트를 조각으로 보내면 `acked` 가
        // 그대로인 채 쉬지 않고 돈다. 못 읽음과 같다(P3 2라운드)
        if data.len() < want { // mutcheck: rs-short-spool-read-sent
            return None;
        }
        Some(data)
    }

    pub fn pending(&self) -> u64 {
        let s = self.state();
        s.written.saturating_sub(s.acked)
    }

    pub fn close(&self) {
        self.state().fh = None;
    }
}

#[cfg(test)]
#[cfg_attr(windows, allow(dead_code))] // POSIX 만의 시험이 쓰는 도우미가 Windows 에서는 안 쓰인다
mod tests {
    use super::json::{dumps_sorted, parse, py_float_repr, Value};
    use super::*;
    use std::sync::Arc;
    use std::sync::atomic::{AtomicUsize, Ordering};

    pub(crate) fn scratch(name: &str) -> PathBuf {
        static N: AtomicUsize = AtomicUsize::new(0);
        let dir = std::env::temp_dir().join(format!(
            "rcmw-ob-{name}-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::SeqCst)
        ));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn golden(state: &str) -> PathBuf {
        Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../tests/golden/worker/disk")
            .join(state)
    }

    fn copy_dir(from: &Path, to: &Path) {
        std::fs::create_dir_all(to).unwrap();
        for e in std::fs::read_dir(from).unwrap() {
            let e = e.unwrap();
            let p = e.path();
            if p.is_dir() {
                copy_dir(&p, &to.join(e.file_name()));
            } else {
                std::fs::copy(&p, to.join(e.file_name())).unwrap();
            }
        }
    }

    fn logs() -> (Arc<Mutex<Vec<String>>>, LogFn) {
        let seen = Arc::new(Mutex::new(Vec::new()));
        let sink = seen.clone();
        (seen, Box::new(move |line: &str| sink.lock().unwrap().push(line.to_string())))
    }

    // ── JSON 의 바이트(Python json.dumps(sort_keys=True)) ─────────────────────

    #[test]
    fn rw3_json_floats_are_python_repr() {
        let cases = [
            (1767571200.0, "1767571200.0"),
            (1767571200.123456, "1767571200.123456"),
            (0.1, "0.1"),
            (1e16, "1e+16"),
            (1.5e16, "1.5e+16"),
            (1e15, "1000000000000000.0"),
            (1e-4, "0.0001"),
            (1e-5, "1e-05"),
            (-2.5e-7, "-2.5e-07"),
            (-0.0, "-0.0"),
            (0.0, "0.0"),
            (123.0, "123.0"),
        ];
        for (f, want) in cases {
            assert_eq!(py_float_repr(f), want, "{f:e}");
        }
    }

    /// JSON 의 `\uXXXX` 한 개(시험의 기대 글을 이스케이프 그대로 쓰려고)
    fn u(hex: &str) -> String {
        format!("\\u{hex}")
    }

    #[test]
    fn rw3_json_strings_escape_like_ensure_ascii() {
        let v = Value::Str("한 \"q\" \\ \n\t\u{1}\u{7f}~ 😀".into());
        let want = format!(
            r#""{} \"q\" \\ \n\t{}{}~ {}{}""#,
            u("d55c"),
            u("0001"),
            u("007f"),
            u("d83d"),
            u("de00")
        );
        assert_eq!(dumps_sorted(&v), want);
        let o = parse(r#"{"b": 1, "a": [true, null, 2.5], "c": {"z": "x", "y": -0}}"#).unwrap();
        assert_eq!(dumps_sorted(&o), r#"{"a": [true, null, 2.5], "b": 1, "c": {"y": 0, "z": "x"}}"#);
    }

    #[test]
    fn rw3_json_reads_what_python_reads() {
        let pair = format!("\"{}{}\"", u("d83d"), u("de00"));
        assert_eq!(parse(&pair), Some(Value::Str("😀".into())));
        // 짝 없는 대리 값은 U+FFFD(Rust 글자가 못 든다), 짝은 한 글자
        assert_eq!(parse(&format!("\"{}x\"", u("d800"))), Some(Value::Str("\u{fffd}x".into())));
        assert_eq!(parse(&format!("\"{}\"", u("00e9"))), Some(Value::Str("é".into())));
        assert_eq!(parse(r#"{"a": 1, "a": 2}"#), parse(r#"{"a": 2}"#));
        assert!(matches!(parse("NaN"), Some(Value::Float(f)) if f.is_nan()));
        assert_eq!(parse(" [1e2, -Infinity] "), Some(Value::Array(vec![Value::Float(100.0), Value::Float(f64::NEG_INFINITY)])));
        assert_eq!(parse("123456789012345678901234567890123456789012"), Some(Value::BigInt("123456789012345678901234567890123456789012".into())));
        for bad in ["", "{", r#"{"a" 1}"#, "[1,]", "01", "\"\u{1}\"", "\u{feff}{}", "{} x", "tru", "1."] {
            assert_eq!(parse(bad), None, "{bad:?}");
        }
    }

    #[test]
    fn p2_deep_nesting_and_odd_numbers_are_refused_like_python_not_a_crash() {
        // P6-1 P2: 중첩 상한이 없으면 깊은 `[` · `{` 가 스택을 넘쳐 프로세스가 죽는다(abort). Python
        // 은 RecursionError 를 낸다 — 여기서는 받지 않는 글(None)이다
        for open in ["[", "{\"a\": "] {
            assert_eq!(parse(&open.repeat(100_000)), None, "{open}");
        }
        let nested = format!("{}{}", "[".repeat(900), "]".repeat(900));
        assert!(parse(&nested).is_some(), "Python reads 900 levels");
        // 넘치는 실수는 Python `float('1e999')` 처럼 무한이다
        assert_eq!(parse("1e999"), Some(Value::Float(f64::INFINITY)));
        assert_eq!(parse("-1e999"), Some(Value::Float(f64::NEG_INFINITY)));
        assert!(parse(&format!("1{}.0", "0".repeat(5000))).is_some(), "a float has no digit limit");
        // 정수는 4300 자리까지(부호 빼고) — 넘으면 Python 이 ValueError(int_max_str_digits)로 거절한다
        let digits = "9".repeat(4300);
        assert_eq!(parse(&digits), Some(Value::BigInt(digits.clone())));
        assert_eq!(parse(&format!("-{digits}")), Some(Value::BigInt(format!("-{digits}"))));
        assert_eq!(parse(&format!("{digits}9")), None);
        assert_eq!(parse(&format!("[-{digits}9]")), None);
        // 잘린 `\u` 이스케이프
        for bad in ["\"\\u12", "\"\\u12\"", "\"\\u12g4\"", "{\"a\": \"\\u"] {
            assert_eq!(parse(bad), None, "{bad:?}");
        }
    }

    #[test]
    fn l6_many_keys_keep_pythons_dict_order_and_last_value() {
        // P6-1 LOW L6: 같은 키 검사가 키 수의 제곱이었다. 키가 많아도 Python `dict` 의 뜻 그대로다 —
        // 키는 처음 나온 자리, 값은 마지막 것
        let mut text = String::from("{");
        for i in 0..50_000 {
            text.push_str(&format!("\"k{i}\": {i}, "));
        }
        text.push_str("\"k0\": \"last\", \"k49999\": null}");
        let Some(Value::Object(items)) = parse(&text) else { panic!("not an object") };
        assert_eq!(items.len(), 50_000);
        assert_eq!(items[0], ("k0".to_string(), Value::Str("last".into())));
        assert_eq!(items[1], ("k1".to_string(), Value::Int(1)));
        assert_eq!(items[49_999], ("k49999".to_string(), Value::Null));
    }

    #[cfg(unix)]
    #[test]
    fn l3_strerror_reads_the_c_text_into_its_own_buffer() {
        // P6-1 LOW L3: `strerror_r` 로 바꾼 뒤에도 Python `os.strerror` 와 같은 글이다
        assert_eq!(strerror(&io::Error::from_raw_os_error(libc::EIO)).as_deref(), Some("Input/output error"));
        assert_eq!(strerror(&io::Error::from_raw_os_error(libc::ENOSPC)).as_deref(), Some("No space left on device"));
        let unknown = strerror(&io::Error::from_raw_os_error(9999)).unwrap();
        assert!(unknown.starts_with("Unknown error") && unknown.contains("9999"), "{unknown}");
        assert_eq!(strerror(&io::Error::other("no errno")), None);
        // 여러 스레드가 함께 불러도 제 글이다
        let threads: Vec<_> = (0..8)
            .map(|i| {
                std::thread::spawn(move || {
                    let (n, want) = if i % 2 == 0 { (libc::EIO, "Input/output error") } else { (libc::ENOENT, "No such file or directory") };
                    (0..200).all(|_| strerror(&io::Error::from_raw_os_error(n)).as_deref() == Some(want))
                })
            })
            .collect();
        assert!(threads.into_iter().all(|t| t.join().unwrap()));
    }

    #[test]
    fn p2_load_refuses_an_outbox_python_cannot_read() {
        let deep = "[".repeat(100_000);
        let long = format!(r#"{{"acked": {}}}"#, "1".repeat(4301));
        for (case, text) in [("deep", deep.as_str()), ("long int", long.as_str()), ("cut escape", r#"{"phase": "\u12"}"#)] {
            let dir = scratch("p2load");
            std::fs::write(dir.join(OUTBOX_FILE), text).unwrap();
            assert!(JobOutbox::load(&dir).is_none(), "{case}");
            let _ = std::fs::remove_dir_all(&dir);
        }
    }

    // ── 디스크 골든: Python 이 쓴 폴더를 읽고 같은 상태에서 같은 바이트(RW3) ─────────

    #[test]
    fn rw3_the_python_outbox_reads_back_and_saves_the_same_bytes() {
        for state in ["running", "finish_queued"] {
            let dir = scratch(state);
            copy_dir(&golden(state), &dir);
            let job = dir.join("jobs/1");
            let want = std::fs::read(job.join(OUTBOX_FILE)).unwrap();
            let ob = JobOutbox::load(&job).expect(state);
            {
                let s = ob.state();
                assert_eq!((s.acked, s.written), (7, std::fs::metadata(job.join(STREAM_FILE)).unwrap().len()));
            }
            ob.save();
            assert_eq!(String::from_utf8(std::fs::read(job.join(OUTBOX_FILE)).unwrap()).unwrap(), String::from_utf8(want).unwrap(), "{state}");
            if state == "finish_queued" {
                let s = ob.state();
                assert_eq!(s.ended_at, Some(1767571200.0));
                assert_eq!(s.finish.as_ref().and_then(|f| f.get("exit_code")), Some(&Value::Int(5)));
                drop(s);
                assert_eq!(ob.read(7, 100).unwrap(), b"after\n");
            }
            let _ = std::fs::remove_dir_all(&dir);
        }
    }

    #[test]
    fn rw3_load_reads_each_key_like_python() {
        let dir = scratch("load");
        let put = |outbox: &str, stream: &[u8]| {
            std::fs::write(dir.join(OUTBOX_FILE), outbox).unwrap();
            std::fs::write(dir.join(STREAM_FILE), stream).unwrap();
            JobOutbox::load(&dir)
        };
        // 깨진 스풀이면 센 길이가 이긴다, acked 는 길이 안에서만
        let ob = put(r#"{"broken": true, "length": 50, "acked": 40, "ended_at": 7}"#, b"abc").unwrap();
        let s = ob.state();
        assert_eq!((s.broken, s.length, s.written, s.acked, s.ended_at), (true, 50, 3, 40, Some(7.0)));
        drop(s);
        let ob = put(r#"{"length": 50, "acked": 40, "phase": 3, "finish": [1], "done": 1}"#, b"abc").unwrap();
        let s = ob.state();
        assert_eq!((s.length, s.acked, s.phase.clone(), s.finish.is_none(), s.done), (3, 0, None, true, false));
        drop(s);
        // 빈 파일 · 잘린 JSON · 객체 아님은 None
        for bad in ["", "{\"acked\": 1", "[1]", "null"] {
            assert!(put(bad, b"").is_none(), "{bad:?}");
        }
        // 비 ASCII summary 는 같은 이스케이프로 다시 쓴다
        let escaped = format!("{}{}", u("d55c"), u("ae00"));
        let ob = put(&format!(r#"{{"finish": {{"summary": "{escaped}"}}}}"#), b"").unwrap();
        assert_eq!(ob.state().finish.as_ref().and_then(|f| f.get("summary")).and_then(Value::as_str), Some("한글"));
        ob.save();
        let text = std::fs::read_to_string(dir.join(OUTBOX_FILE)).unwrap();
        assert!(text.contains(&format!(r#""finish": {{"summary": "{escaped}"}}"#)), "{text}");
        let _ = std::fs::remove_dir_all(&dir);
    }

    // ── 쓰기 순서 · 실패(P6-1 G1 · G2 · batch-5 #5) ─────────────────────────────

    #[cfg(unix)]
    #[test]
    fn rw3_the_outbox_is_synced_before_and_after_the_rename() {
        let dir = scratch("sync");
        let ob = JobOutbox::new(Some(dir.join("jobs/7")));
        hooks::take_seen();
        ob.state().finish = Some(json::object(vec![("outcome", Value::Str("succeeded".into()))]));
        ob.save();
        assert_eq!(hooks::take_seen(), vec!["file", "rename", "dir"]);
        assert!(JobOutbox::load(&dir.join("jobs/7")).unwrap().state().finish.is_some());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(unix)]
    #[test]
    fn rw3_a_failed_save_says_so_once_and_leaves_no_temp_file() {
        let dir = scratch("full");
        let folder = dir.join("jobs/7");
        let (seen, log) = logs();
        let ob = JobOutbox::new(Some(folder.clone())).with_log(log);
        ob.save();
        hooks::FAIL_RENAME.with(|c| c.set(Some(libc::ENOSPC)));
        ob.state().acked = 0;
        ob.save();
        ob.save();
        hooks::FAIL_RENAME.with(|c| c.set(None));
        let lines = seen.lock().unwrap().clone();
        assert_eq!(lines.len(), 1, "{lines:?}");
        assert!(lines[0].starts_with("#7 report: cannot save outbox.json (No space left on device)"), "{lines:?}");
        assert!(lines[0].ends_with("a restart before it is sent loses it"));
        let names: Vec<String> = std::fs::read_dir(&folder).unwrap().map(|e| e.unwrap().file_name().to_string_lossy().into_owned()).collect();
        assert_eq!(names, vec![OUTBOX_FILE.to_string()]);
        // 저장이 다시 되면 다음 실패도 한 번 말한다
        ob.save();
        hooks::FAIL_RENAME.with(|c| c.set(Some(libc::ENOSPC)));
        ob.save();
        hooks::FAIL_RENAME.with(|c| c.set(None));
        assert_eq!(seen.lock().unwrap().len(), 2);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(unix)]
    #[test]
    fn rw3_a_folder_that_cannot_be_synced_is_reported_not_swallowed() {
        let dir = scratch("dirsync");
        let errs = Arc::new(Mutex::new(Vec::new()));
        let sink = errs.clone();
        let ob = JobOutbox::new(Some(dir.join("jobs/8")))
            .with_dir_error(Box::new(move |e: &io::Error| sink.lock().unwrap().push(e.raw_os_error())));
        hooks::FAIL_DIR_SYNC.with(|c| c.set(Some(libc::EINVAL)));
        ob.save();
        let direct = write_json(&dir.join("claim.json"), &Value::Object(vec![]));
        hooks::FAIL_DIR_SYNC.with(|c| c.set(None));
        assert_eq!(*errs.lock().unwrap(), vec![Some(libc::EINVAL)]);
        assert_eq!(direct.unwrap().and_then(|e| e.raw_os_error()), Some(libc::EINVAL));
        // 저장 자체는 됐다
        assert!(read_json(&dir.join("jobs/8").join(OUTBOX_FILE)).is_some());
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// 저장 순서를 스레드 경쟁에 맡기지 않는다(P2-5, rcm-ci #4467). 보내는 스레드의 저장이 옛
    /// 스냅숏을 뜨고 쓰기 앞에 선 동안 레인이 상태를 바꾸고 저장한다. 그 저장이 지금 들어올 수
    /// 있으면 훅이 그 자리에서 끝까지 돌린다. `save_lock` 이 쥐여 있어 못 들어오면 옛 저장이 끝난
    /// 뒤에 돈다. 가장 나쁜 스케줄러를 손으로 짠 것이다. 잠금이 있으면 늘 새것이 남고 없으면 늘
    /// 옛것이 나중에 떨어진다
    #[test]
    fn rl14_an_older_outbox_snapshot_never_lands_after_a_newer_one() {
        let dir = scratch("order");
        let ob = Arc::new(JobOutbox::new(Some(dir.join("jobs/7"))));
        ob.append(b"line\n");
        let lane_waited = Arc::new(Mutex::new(None::<bool>));
        let armed = Mutex::new(true);
        {
            let ob_in = Arc::downgrade(&ob);
            let lane_waited = lane_waited.clone();
            *lock(&ob.before_write) = Some(Arc::new(move || {
                // 보내는 스레드의 첫 저장에서만 한 번 돈다. 안에서 부르는 레인의 저장에는 걸리지 않는다
                let first = std::mem::replace(&mut *armed.lock().unwrap(), false);
                if !first {
                    return;
                }
                let ob = ob_in.upgrade().unwrap();
                {
                    let mut s = ob.state();
                    s.finish = Some(json::object(vec![("outcome", Value::Str("succeeded".into()))]));
                    s.ended_at = Some(1.0);
                }
                let free = ob.save_lock.try_lock().is_ok();
                *lane_waited.lock().unwrap() = Some(!free);
                if free {
                    // 줄 세우는 잠금이 없으니 레인의 저장이 옛 저장보다 먼저 끝난다
                    ob.save();
                }
            }));
        }
        ob.state().acked = 5;
        ob.save();
        // 잠금이 레인을 세웠다면 레인의 저장은 옛 저장이 끝난 지금 돈다
        let waited = lane_waited.lock().unwrap().expect("the hook never ran");
        if waited {
            ob.save();
        }
        let on_disk = JobOutbox::load(&dir.join("jobs/7")).unwrap();
        let s = on_disk.state();
        assert!(s.finish.is_some(), "an older snapshot replaced the newer one (lane waited: {waited})");
        assert_eq!(s.acked, 5);
        drop(s);
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// pytest 래퍼(`tests/test_rust_session_m5u.py`)가 Python `JobOutbox.load` 로 읽을 큐를 쓴다
    /// (env `RCM_TEST_OUTBOX_DIR`). 래퍼 없이 돌면 같은 큐를 임시 폴더에 쓰고 Rust 로 다시 읽는다
    #[test]
    fn rw3_writes_a_queue_for_python() {
        let folder = std::env::var_os("RCM_TEST_OUTBOX_DIR").map(PathBuf::from).unwrap_or_else(|| scratch("forpy").join("jobs/7"));
        let ob = JobOutbox::new(Some(folder.clone()));
        ob.append(b"head\n");
        ob.append(b"tail\n");
        {
            let mut s = ob.state();
            s.acked = 5;
            s.phase = Some("executing".into());
            s.ended_at = Some(1767571200.25);
            s.finish = Some(json::object(vec![
                ("outcome", Value::Str("failed".into())),
                ("exit_code", Value::Int(-9)),
                ("summary", Value::Str("빌드 실패 — ☃".into())),
                ("log_bytes", Value::Int(10)),
            ]));
        }
        ob.save();
        let text = std::fs::read_to_string(folder.join(OUTBOX_FILE)).unwrap();
        assert!(text.contains(r#""ended_at": 1767571200.25"#), "{text}");
        let summary: String = ["be4c", "b4dc"].map(u).concat()
            + " "
            + &["c2e4", "d328"].map(u).concat()
            + " "
            + &u("2014")
            + " "
            + &u("2603");
        assert!(text.contains(&format!(r#""summary": "{summary}""#)), "{text}");
        let back = JobOutbox::load(&folder).unwrap();
        let s = back.state();
        assert_eq!((s.acked, s.length, s.written, s.ended_at), (5, 10, 10, Some(1767571200.25)));
    }

    #[cfg(unix)]
    fn close_on_exec(fd: std::os::fd::RawFd) -> bool {
        let flags = unsafe { libc::fcntl(fd, libc::F_GETFD) };
        flags >= 0 && flags & libc::FD_CLOEXEC != 0
    }

    #[cfg(unix)]
    #[test]
    fn rw2_b_the_stream_log_fd_is_close_on_exec() {
        // 큐가 잡 내내 쥐는 `stream.log` 의 fd(RW2 (b) · RW7 의 「3번 이상 fd 0개」)
        let dir = scratch("spoolfd");
        let ob = JobOutbox::new(Some(dir.join("jobs/4")));
        ob.append(b"line\n");
        let s = ob.state();
        let fh = s.fh.as_ref().expect("the spool is open after the first append");
        assert!(close_on_exec(fh.as_raw_fd()), "the stream.log fd leaks into job processes");
        drop(s);
        ob.close();
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(unix)]
    #[test]
    fn rw2_b_the_outbox_json_fd_is_close_on_exec() {
        // `outbox.json` 과 세션 파일은 `write_json` 이 `create_file` 로 연 임시 파일에 쓴 뒤 이름을
        // 바꾼다. 그 fd 가 열린 동안 잡 프로세스가 띄워져도 물려받지 않는다(RW2 (b))
        let dir = scratch("jsonfd");
        let fh = create_file(&dir.join(".outbox.json.tmp")).unwrap();
        assert!(close_on_exec(fh.as_raw_fd()), "the outbox.json fd leaks into job processes");
        drop(fh);
        let path = dir.join(OUTBOX_FILE);
        write_json(&path, &json::object(vec![("acked", Value::Int(0))])).unwrap();
        assert_eq!(std::fs::read_to_string(&path).unwrap(), r#"{"acked": 0}"#);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn rw9_a_spool_shorter_than_written_is_unreadable_not_a_short_piece() {
        let dir = scratch("short");
        let ob = JobOutbox::new(Some(dir.clone()));
        ob.append(b"0123456789\n");
        assert_eq!(ob.read(0, 100).unwrap(), b"0123456789\n");
        assert_eq!(ob.read(11, 100).unwrap(), b"");
        std::fs::write(dir.join(STREAM_FILE), b"0123").unwrap();
        assert_eq!(ob.read(0, 100), None);
        std::fs::remove_file(dir.join(STREAM_FILE)).unwrap();
        assert_eq!(ob.read(0, 100), None);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn rw9_a_spool_that_cannot_be_written_is_broken_and_still_counted() {
        let dir = scratch("broken");
        let ob = JobOutbox::new(Some(dir.join("jobs/3")));
        ob.append(b"abc");
        // 스풀을 폴더로 바꿔 쓰기를 막는다(가득 찬 디스크 대신)
        ob.close();
        std::fs::remove_file(dir.join("jobs/3").join(STREAM_FILE)).unwrap();
        std::fs::create_dir(dir.join("jobs/3").join(STREAM_FILE)).unwrap();
        ob.append(b"defg");
        ob.append(b"hi");
        let s = ob.state();
        assert_eq!((s.broken, s.length, s.written), (true, 9, 3));
        drop(s);
        let saved = read_json(&dir.join("jobs/3").join(OUTBOX_FILE)).unwrap();
        assert_eq!(saved.get("broken"), Some(&Value::Bool(true)));
        let _ = std::fs::remove_dir_all(&dir);
    }
}
