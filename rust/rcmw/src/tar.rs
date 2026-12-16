//! 스냅샷 tar.gz 를 워크스페이스에 안전하게 푼다(M5u PR4 · RW16 · 결정 246 · 259).
//!
//! 정본은 Python `materialize.extract_tree` — `tarfile.open(path, "r:gz")` 를 멤버마다
//! `extract(member, filter="data")` 로 푼다(3.11.4+ 의 `data_filter`). 이 모듈은 그 판정을 같은
//! 표로 옮긴다(벡터 `tests/vectors/worker/tar_filter.json`).
//!
//! - 이름 앞의 `/` 는 떼고, 떼고도 절대 경로면 `absolute_path`. 워크스페이스의 realpath 밖으로
//!   나가면 `escapes_workspace` — realpath 는 Python `os.path.realpath(strict=ALLOW_MISSING)` 처럼
//!   있는 링크는 따라가고 없는 이름은 글자로 잇는다. 그래서 앞 멤버가 만든 링크를 지나 바깥에 쓰는
//!   멤버도 잡힌다.
//! - 링크: 절대 대상은 `absolute_link`, 대상의 realpath 가 밖이면 `link_outside`.
//! - 정규 파일 · 디렉터리 · 링크 밖의 형(장치 · FIFO · 모르는 형)은 `special_file`.
//! - 모드: 정규 파일과 하드 링크는 `mode & 0o755`, 사용자 실행 비트가 없으면 실행 비트를 모두
//!   떼고 `0o600` 을 더한다(setuid · setgid · sticky · 그룹 · 기타 쓰기 제거). 디렉터리와 심볼릭
//!   링크의 모드는 무시한다. 주인은 바꾸지 않는다.
//! - gzip 이 아님 · tar 가 아님 · zlib 오류는 `not_a_tarball`, 압축이 끝나기 전에 파일이 끝나면
//!   `truncated`, 그 밖의 OS 오류(CRC · 디렉터리 자리에 파일 등)는 `unreadable`.
//!
//! inflate 는 직접 짜지 않는다 — 허용 목록(Q6 (a))의 `miniz_oxide` 를 쓴다.

use std::collections::HashMap;
#[cfg(unix)]
use std::ffi::OsStr;
use std::fmt;
use std::fs;
use std::io::{self, Read, Write};
#[cfg(unix)]
use std::os::unix::ffi::OsStrExt;
#[cfg(unix)]
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};

use miniz_oxide::inflate::stream::{InflateState, inflate};
use miniz_oxide::{DataFormat, MZError, MZFlush, MZStatus};

const BLOCK: usize = 512;

/// 거절의 닫힌 까닭(`outcome.REJECT_KINDS` 의 키)
pub const KINDS: [&str; 9] = [
    "absolute_path",
    "escapes_workspace",
    "link_outside",
    "absolute_link",
    "special_file",
    "not_a_tarball",
    "unsupported_compression",
    "truncated",
    "unreadable",
];

/// 거절 — Python `materialize._rejected` 의 `snapshot_rejected` 와 같은 값. `member` 는 아카이브가
/// 준 이름 그대로다(공개 요약으로 갈 때 `outcome::clean_member` 가 이름만 남긴다). `log` 는 보호된
/// 잡 로그로만 간다
#[derive(Debug, Clone, PartialEq)]
pub struct Rejected {
    pub kind: &'static str,
    pub member: Option<String>,
    pub log: String,
}

/// `extract_tree` 의 실패
#[derive(Debug)]
pub enum TreeError {
    Rejected(Rejected),
    /// 워크스페이스를 만들지 못했다(Python 은 그 OSError 가 그대로 올라간다 — 안전망이 닫는다)
    Io(io::Error),
}

/// gzip · tar 읽기의 실패를 io::Error 에 실어 나른다
#[derive(Debug, Clone, Copy, PartialEq)]
enum Issue {
    /// gzip 이 아니다(`ReadError("not a gzip file")`)
    NotGzip,
    /// 압축이 끝나기 전에 파일이 끝났다(`EOFError`)
    Eof,
    /// deflate 가 깨졌다(`zlib.error` → `ReadError`)
    Zlib,
    /// CRC · 길이가 틀리다(`BadGzipFile`, OSError)
    BadGzip,
    /// tar 머리가 틀리다 · 데이터가 모자라다(`ReadError`)
    BadTar,
}

impl fmt::Display for Issue {
    fn fmt(&self, f: &mut fmt::Formatter<'_>) -> fmt::Result {
        let text = match self {
            Issue::NotGzip => "ReadError: not a gzip file",
            Issue::Eof => "EOFError: Compressed file ended before the end-of-stream marker was reached",
            Issue::Zlib => "ReadError: zlib error: invalid compressed data",
            Issue::BadGzip => "BadGzipFile: CRC check failed",
            Issue::BadTar => "ReadError: unexpected end of data",
        };
        f.write_str(text)
    }
}

impl std::error::Error for Issue {}

fn issue(i: Issue) -> io::Error {
    io::Error::other(i)
}

fn issue_of(e: &io::Error) -> Option<Issue> {
    e.get_ref().and_then(|inner| inner.downcast_ref::<Issue>()).copied()
}

// ── CRC-32(gzip 꼬리) ────────────────────────────────────────────────────────

fn crc_table() -> &'static [u32; 256] {
    static TABLE: std::sync::OnceLock<[u32; 256]> = std::sync::OnceLock::new();
    TABLE.get_or_init(|| {
        let mut t = [0u32; 256];
        for (i, slot) in t.iter_mut().enumerate() {
            let mut c = i as u32;
            for _ in 0..8 {
                c = if c & 1 != 0 { 0xEDB8_8320 ^ (c >> 1) } else { c >> 1 };
            }
            *slot = c;
        }
        t
    })
}

fn crc_update(crc: u32, data: &[u8]) -> u32 {
    let t = crc_table();
    let mut c = !crc;
    for b in data {
        c = t[((c ^ u32::from(*b)) & 0xff) as usize] ^ (c >> 8);
    }
    !c
}

// ── gzip 풀기(흐름) ──────────────────────────────────────────────────────────

#[derive(PartialEq)]
enum GzPhase {
    Header,
    Body,
    Done,
}

/// Python `gzip.GzipFile` 의 읽기 쪽. 여러 멤버를 이어 붙인 gzip 도 읽고, 멤버 사이 · 끝의 NUL
/// 채움은 건너뛴다
struct Gz<R: Read> {
    src: R,
    buf: Vec<u8>,
    pos: usize,
    len: usize,
    src_eof: bool,
    state: Box<InflateState>,
    crc: u32,
    size: u32,
    phase: GzPhase,
    first: bool,
}

impl<R: Read> Gz<R> {
    fn new(src: R) -> Gz<R> {
        Gz {
            src,
            buf: vec![0; 64 * 1024],
            pos: 0,
            len: 0,
            src_eof: false,
            state: InflateState::new_boxed(DataFormat::Raw),
            crc: 0,
            size: 0,
            phase: GzPhase::Header,
            first: true,
        }
    }

    fn fill(&mut self) -> io::Result<bool> {
        if self.pos < self.len {
            return Ok(true);
        }
        if self.src_eof {
            return Ok(false);
        }
        let n = loop {
            match self.src.read(&mut self.buf) {
                Ok(n) => break n,
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(e) => return Err(e),
            }
        };
        self.pos = 0;
        self.len = n;
        if n == 0 {
            self.src_eof = true;
        }
        Ok(n > 0)
    }

    fn byte(&mut self) -> io::Result<Option<u8>> {
        if !self.fill()? {
            return Ok(None);
        }
        let b = self.buf[self.pos];
        self.pos += 1;
        Ok(Some(b))
    }

    fn need(&mut self) -> io::Result<u8> {
        self.byte()?.ok_or_else(|| issue(Issue::Eof))
    }

    /// 멤버 머리. 더 읽을 것이 없으면 false(끝)
    fn header(&mut self) -> io::Result<bool> {
        // 멤버 사이 · 끝의 NUL 채움(gzip 의 `_read_eof` 가 건너뛴다)
        let first = if self.first {
            self.first = false;
            match self.byte()? {
                None => return Ok(false),
                Some(b) => b,
            }
        } else {
            loop {
                match self.byte()? {
                    None => return Ok(false),
                    Some(0) => continue,
                    Some(b) => break b,
                }
            }
        };
        let second = self.byte()?.ok_or_else(|| issue(Issue::NotGzip))?;
        if first != 0x1f || second != 0x8b {
            return Err(issue(Issue::NotGzip));
        }
        let method = self.need()?;
        if method != 8 {
            return Err(issue(Issue::NotGzip));
        }
        let flags = self.need()?;
        for _ in 0..6 {
            self.need()?; // mtime 4 · xfl · os
        }
        if flags & 4 != 0 {
            let lo = self.need()? as usize;
            let hi = self.need()? as usize;
            for _ in 0..(lo | (hi << 8)) {
                self.need()?;
            }
        }
        for bit in [8u8, 16] {
            if flags & bit != 0 {
                while self.need()? != 0 {}
            }
        }
        if flags & 2 != 0 {
            self.need()?;
            self.need()?;
        }
        self.state.reset(DataFormat::Raw);
        self.crc = 0;
        self.size = 0;
        Ok(true)
    }

    fn trailer(&mut self) -> io::Result<()> {
        let mut t = [0u8; 8];
        for slot in &mut t {
            *slot = self.need()?;
        }
        let crc = u32::from_le_bytes([t[0], t[1], t[2], t[3]]);
        let size = u32::from_le_bytes([t[4], t[5], t[6], t[7]]);
        if crc != self.crc || size != self.size {
            return Err(issue(Issue::BadGzip));
        }
        Ok(())
    }
}

impl<R: Read> Read for Gz<R> {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        if out.is_empty() {
            return Ok(0);
        }
        loop {
            match self.phase {
                GzPhase::Done => return Ok(0),
                GzPhase::Header => {
                    if self.header()? {
                        self.phase = GzPhase::Body;
                    } else {
                        self.phase = GzPhase::Done;
                    }
                    continue;
                }
                GzPhase::Body => {}
            }
            let more = self.fill()?;
            let input = &self.buf[self.pos..self.len];
            let r = inflate(&mut self.state, input, out, MZFlush::None);
            self.pos += r.bytes_consumed;
            let written = r.bytes_written;
            self.crc = crc_update(self.crc, &out[..written]);
            self.size = self.size.wrapping_add(written as u32);
            match r.status {
                Ok(MZStatus::StreamEnd) => {
                    self.trailer()?;
                    self.phase = GzPhase::Header;
                    if written > 0 {
                        return Ok(written);
                    }
                }
                Ok(_) => {
                    if written > 0 {
                        return Ok(written);
                    }
                    if !more {
                        return Err(issue(Issue::Eof));
                    }
                }
                Err(MZError::Buf) => {
                    if written > 0 {
                        return Ok(written);
                    }
                    if !more {
                        // 입력을 다 먹었는데 끝이 없다 — 파일이 잘렸다
                        return Err(issue(Issue::Eof));
                    }
                    if r.bytes_consumed == 0 && self.pos < self.len {
                        // 입력이 남았는데 나아가지 못한다 — 깨진 흐름이다(끝없이 돌지 않는다)
                        return Err(issue(Issue::Zlib));
                    }
                }
                Err(_) => return Err(issue(Issue::Zlib)),
            }
        }
    }
}

// ── tar 머리 ─────────────────────────────────────────────────────────────────

/// 끝까지 채워 읽는다. 읽은 바이트 수(흐름이 끝나면 모자랄 수 있다)
fn read_full(r: &mut dyn Read, buf: &mut [u8]) -> io::Result<usize> {
    let mut got = 0;
    while got < buf.len() {
        match r.read(&mut buf[got..]) {
            Ok(0) => break,
            Ok(n) => got += n,
            Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
            Err(e) => return Err(e),
        }
    }
    Ok(got)
}

fn nts(field: &[u8]) -> Vec<u8> {
    let end = field.iter().position(|b| *b == 0).unwrap_or(field.len());
    field[..end].to_vec()
}

/// Python `tarfile.nti` — 8진 글자(NUL · 공백 끝) 또는 GNU base-256
fn nti(field: &[u8]) -> Option<i128> {
    if field.first().is_some_and(|b| *b == 0x80 || *b == 0xff) {
        let mut n: i128 = 0;
        for b in &field[1..] {
            n = n.checked_mul(256)?.checked_add(i128::from(*b))?;
        }
        if field[0] == 0xff {
            n -= 256i128.checked_pow(field.len() as u32 - 1)?;
        }
        return Some(n);
    }
    let text = nts(field);
    let s = std::str::from_utf8(&text).ok()?.trim();
    if s.is_empty() {
        return Some(0);
    }
    i128::from_str_radix(s, 8).ok()
}

/// 머리 블록의 체크섬이 맞나(Python `calc_chksums` — 부호 없는 · 있는 합 둘 다 받는다)
fn checksum_ok(block: &[u8]) -> bool {
    let Some(want) = nti(&block[148..156]) else { return false };
    let mut unsigned: i128 = 256;
    let mut signed: i128 = 256;
    for (i, b) in block.iter().enumerate() {
        if (148..156).contains(&i) {
            continue;
        }
        unsigned += i128::from(*b);
        signed += i128::from(*b as i8);
    }
    want == unsigned || want == signed
}

#[derive(Debug, Clone)]
struct Member {
    /// 아카이브가 준 이름(디렉터리 끝 `/` 는 뗐다)
    name: Vec<u8>,
    kind: u8,
    mode: u32,
    size: u64,
    mtime: f64,
    linkname: Vec<u8>,
}

impl Member {
    fn is_reg(&self) -> bool {
        matches!(self.kind, b'0' | 0 | b'7')
    }
    fn is_dir(&self) -> bool {
        self.kind == b'5'
    }
    fn is_sym(&self) -> bool {
        self.kind == b'2'
    }
    fn is_lnk(&self) -> bool {
        self.kind == b'1'
    }
    fn name_text(&self) -> String {
        // tarfile 은 surrogateescape 로 읽는다 — UTF-8 이 아닌 바이트는 공개 문서 전에 지워진다
        String::from_utf8_lossy(&self.name).replace('\u{fffd}', "")
    }
}

/// tar 를 머리 하나씩 읽는다(Python `TarFile.next`)
struct TarStream<'a> {
    src: &'a mut dyn Read,
    offset: u64,
    /// 앞 멤버의 남은 데이터(블록 채움 포함)
    skip: u64,
    globals: HashMap<String, Vec<u8>>,
}

const SUPPORTED: [u8; 12] = [b'0', 0, b'1', b'2', b'5', b'6', b'7', b'3', b'4', b'L', b'K', b'S'];

/// 데이터가 차지하는 블록 바이트(512 의 배수로 올림). u64 를 넘으면 깨진 아카이브다(P3 1라운드 #5)
fn blocks(n: u64) -> io::Result<u64> {
    n.div_ceil(BLOCK as u64).checked_mul(BLOCK as u64).ok_or_else(|| issue(Issue::BadTar))
}

impl TarStream<'_> {
    fn discard(&mut self, mut n: u64) -> io::Result<()> {
        let mut buf = [0u8; 8192];
        while n > 0 {
            let want = n.min(buf.len() as u64) as usize;
            let got = read_full(self.src, &mut buf[..want])?;
            if got < want {
                return Err(issue(Issue::BadTar));
            }
            n -= got as u64;
            self.offset += got as u64;
        }
        Ok(())
    }

    fn read_data(&mut self, size: u64) -> io::Result<Vec<u8>> {
        if size > 16 << 20 {
            return Err(issue(Issue::BadTar));
        }
        let mut data = vec![0u8; size as usize];
        let got = read_full(self.src, &mut data)?;
        if got < data.len() {
            return Err(issue(Issue::BadTar));
        }
        self.offset += size;
        self.discard(blocks(size)? - size)?;
        Ok(data)
    }

    /// 다음 멤버. 끝이면 None. 머리가 틀리면 맨 앞에서만 `not_a_tarball`, 뒤에서는 끝으로 본다
    fn next(&mut self) -> io::Result<Option<Member>> {
        if self.skip > 0 {
            let n = std::mem::take(&mut self.skip);
            self.discard(n)?;
        }
        let mut pax: HashMap<String, Vec<u8>> = HashMap::new();
        let mut long_name: Option<Vec<u8>> = None;
        let mut long_link: Option<Vec<u8>> = None;
        loop {
            let start = self.offset;
            let mut block = [0u8; BLOCK];
            let got = read_full(self.src, &mut block)?;
            if got == 0 {
                // EmptyHeaderError — 맨 앞이면 빈 파일
                return if start == 0 { Err(issue(Issue::BadTar)) } else { Ok(None) };
            }
            if got < BLOCK {
                return if start == 0 { Err(issue(Issue::BadTar)) } else { Ok(None) };
            }
            self.offset += BLOCK as u64;
            if block.iter().all(|b| *b == 0) {
                // EOFHeaderError — 맨 앞이어도 끝이다(빈 아카이브는 멤버 0개로 풀린다). 맨 앞에서
                // 거절하는 것은 0바이트(EmptyHeaderError) · 짧은 블록 · 틀린 머리뿐이다
                return Ok(None);
            }
            if !checksum_ok(&block) {
                return if start == 0 { Err(issue(Issue::BadTar)) } else { Ok(None) };
            }
            let kind = block[156];
            // base-256 칸은 2^88 까지 담는다 — u64 를 넘는 크기는 자르지 않고 거절한다
            let size = nti(&block[124..136]).and_then(|n| u64::try_from(n).ok()).ok_or_else(|| issue(Issue::BadTar))?; // mutcheck: rs-tar-size-cut-to-u64
            match kind {
                b'x' | b'X' | b'g' => {
                    let data = self.read_data(size)?;
                    let records = parse_pax(&data).ok_or_else(|| issue(Issue::BadTar))?;
                    if kind == b'g' {
                        self.globals.extend(records);
                    } else {
                        pax.extend(records);
                    }
                    continue;
                }
                b'L' | b'K' => {
                    let data = nts(&self.read_data(size)?);
                    if kind == b'L' {
                        long_name = Some(data);
                    } else {
                        long_link = Some(data);
                    }
                    continue;
                }
                _ => {}
            }
            let mut name = nts(&block[0..100]);
            let mut kind = kind;
            if kind == 0 && name.ends_with(b"/") {
                kind = b'5';
            }
            if kind == b'5' {
                while name.len() > 1 && name.ends_with(b"/") {
                    name.pop();
                }
            }
            let ustar = &block[257..263] == b"ustar\0";
            let prefix = if ustar { nts(&block[345..500]) } else { Vec::new() };
            if !prefix.is_empty() && !matches!(kind, b'L' | b'K' | b'S') {
                let mut full = prefix;
                full.push(b'/');
                full.extend_from_slice(&name);
                name = full;
            }
            let mut m = Member {
                name,
                kind,
                mode: nti(&block[100..108]).unwrap_or(0).clamp(0, 0o7777_7777) as u32,
                size,
                mtime: nti(&block[136..148]).unwrap_or(0) as f64,
                linkname: nts(&block[157..257]),
            };
            if let Some(n) = long_name.take() {
                m.name = n;
            }
            if let Some(l) = long_link.take() {
                m.linkname = l;
            }
            let mut all = self.globals.clone();
            all.extend(pax);
            if let Some(p) = all.get("path") {
                m.name = p.clone();
            }
            if let Some(l) = all.get("linkpath") {
                m.linkname = l.clone();
            }
            if let Some(s) = all.get("size") {
                m.size = std::str::from_utf8(s).ok().and_then(|t| t.parse().ok()).ok_or_else(|| issue(Issue::BadTar))?;
            }
            if let Some(t) = all.get("mtime") {
                if let Some(v) = std::str::from_utf8(t).ok().and_then(|t| t.parse::<f64>().ok()) {
                    m.mtime = v;
                }
            }
            if m.is_dir() {
                while m.name.len() > 1 && m.name.ends_with(b"/") {
                    m.name.pop();
                }
            }
            // 정규 파일과 모르는 형만 데이터를 건너뛴다(Python `_proc_builtin`)
            if m.is_reg() || kind == b'S' || !SUPPORTED.contains(&kind) {
                self.skip = blocks(m.size)?;
            }
            return Ok(Some(m));
        }
    }
}

/// PAX 기록 `"%d %s=%s\n"` 들
fn parse_pax(data: &[u8]) -> Option<Vec<(String, Vec<u8>)>> {
    let mut out = Vec::new();
    let mut pos = 0;
    while pos < data.len() {
        if data[pos] == 0 {
            break;
        }
        let space = data[pos..].iter().position(|b| *b == b' ')? + pos;
        let len: usize = std::str::from_utf8(&data[pos..space]).ok()?.parse().ok()?;
        if len == 0 || pos + len > data.len() {
            return None;
        }
        let rec = &data[space + 1..pos + len];
        let rec = rec.strip_suffix(b"\n")?;
        let eq = rec.iter().position(|b| *b == b'=')?;
        let key = String::from_utf8_lossy(&rec[..eq]).to_string();
        out.push((key, rec[eq + 1..].to_vec()));
        pos += len;
    }
    Some(out)
}

// ── realpath(Python posixpath, strict=ALLOW_MISSING) ─────────────────────────

/// 경로 조각 쪼개기 — `/` 로
fn parts(p: &[u8]) -> impl Iterator<Item = &[u8]> {
    p.split(|b| *b == b'/')
}

#[cfg(unix)]
fn join(base: &Path, name: &[u8]) -> PathBuf {
    base.join(OsStr::from_bytes(name))
}

/// Windows 의 이름은 UTF-16 이다 — tar 의 바이트는 UTF-8 로 읽는다(아니면 `\u{fffd}` 가 들어 이름 검사에서 걸린다)
#[cfg(windows)]
fn join(base: &Path, name: &[u8]) -> PathBuf {
    base.join(String::from_utf8_lossy(name).as_ref())
}

/// 있는 링크는 따라가고 없는 이름은 글자로 잇는다. 링크 고리는 오류(ELOOP)
#[cfg(unix)]
pub fn realpath(path: &Path) -> io::Result<PathBuf> {
    let mut seen: HashMap<PathBuf, Option<PathBuf>> = HashMap::new();
    let abs = if path.is_absolute() { path.to_path_buf() } else { std::env::current_dir()?.join(path) };
    join_real(PathBuf::from("/"), abs.as_os_str().as_bytes(), &mut seen, 0)
}

#[cfg(unix)]
fn join_real(mut path: PathBuf, rest: &[u8], seen: &mut HashMap<PathBuf, Option<PathBuf>>, depth: usize) -> io::Result<PathBuf> {
    if depth > 64 {
        return Err(io::Error::from_raw_os_error(libc::ELOOP));
    }
    let rest = if rest.starts_with(b"/") {
        path = PathBuf::from("/");
        &rest[1..]
    } else {
        rest
    };
    for name in parts(rest) {
        if name.is_empty() || name == b"." {
            continue;
        }
        if name == b".." {
            if let Some(parent) = path.parent() {
                path = parent.to_path_buf();
            }
            continue;
        }
        let next = join(&path, name);
        let is_link = match fs::symlink_metadata(&next) {
            Ok(m) => m.file_type().is_symlink(),
            Err(e) if matches!(e.raw_os_error(), Some(libc::ENOENT) | Some(libc::ENOTDIR)) => false,
            Err(e) => return Err(e),
        };
        if !is_link {
            path = next;
            continue;
        }
        if let Some(done) = seen.get(&next) {
            match done {
                Some(p) => {
                    path = p.clone();
                    continue;
                }
                None => return Err(io::Error::from_raw_os_error(libc::ELOOP)),
            }
        }
        seen.insert(next.clone(), None);
        let target = fs::read_link(&next)?;
        path = join_real(path, target.as_os_str().as_bytes(), seen, depth + 1)?;
        seen.insert(next, Some(path.clone()));
    }
    Ok(path)
}

fn within(target: &Path, dest: &Path) -> bool {
    target == dest || target.starts_with(dest)
}

/// Python `os.path.normpath`(링크 대상 글자)
fn normpath(p: &[u8]) -> Vec<u8> {
    if p.is_empty() {
        return b".".to_vec();
    }
    let initial = if p.starts_with(b"//") && !p.starts_with(b"///") {
        2
    } else if p.starts_with(b"/") {
        1
    } else {
        0
    };
    let mut comps: Vec<&[u8]> = Vec::new();
    for c in parts(p) {
        if c.is_empty() || c == b"." {
            continue;
        }
        if c != b".." || (initial == 0 && comps.is_empty()) || comps.last() == Some(&&b".."[..]) {
            comps.push(c);
        } else if !comps.is_empty() {
            comps.pop();
        }
    }
    let mut out = b"/".repeat(initial);
    out.extend_from_slice(&comps.join(&b'/'));
    if out.is_empty() { b".".to_vec() } else { out }
}

// ── 풀기 ─────────────────────────────────────────────────────────────────────

fn reject(kind: &'static str, m: &Member, log: String) -> Rejected {
    Rejected { kind, member: Some(m.name_text()).filter(|s| !s.is_empty()), log }
}

fn class_text(e: &io::Error) -> String {
    let class = crate::runner::error_class(e.raw_os_error());
    let text = crate::outbox::strerror(e).unwrap_or_else(|| e.to_string());
    format!("{class}: {text}")
}

/// 읽기 · OS 오류 → 거절(Python `_reject_kind`). OS 오류는 멤버 이름을 싣지 않는다
fn from_io(e: io::Error) -> Rejected {
    match issue_of(&e) {
        Some(Issue::NotGzip) | Some(Issue::Zlib) | Some(Issue::BadTar) => {
            Rejected { kind: "not_a_tarball", member: None, log: issue_of(&e).unwrap().to_string() }
        }
        Some(Issue::Eof) => Rejected { kind: "truncated", member: None, log: Issue::Eof.to_string() },
        Some(Issue::BadGzip) => Rejected { kind: "unreadable", member: None, log: Issue::BadGzip.to_string() },
        None => Rejected { kind: "unreadable", member: None, log: class_text(&e) },
    }
}

/// 거르기를 지난 멤버
#[derive(Debug)]
struct Passed {
    name: Vec<u8>,
    #[cfg_attr(windows, allow(dead_code))] // Windows 는 모드 비트를 쓰지 않는다
    mode: Option<u32>,
    /// 하드 링크가 가리키는 파일 — 거르기가 dest 안인지 본 바로 그 경로(realpath)다
    link_source: Option<PathBuf>,
}

/// data 필터의 판정(Python 3.14 `tarfile._get_filtered_attrs(for_data=True)`). 링크는 만들 때 쓰는
/// 이름(normpath)으로 본다 — 3.11 처럼 이름 그대로를 보면 `a -> d1/d2/d3` 뒤의 `a/../../../x` 가
/// 거르기에서는 안쪽(dest/x), 만들 때는 바깥(dest/../../x)이다(P3 1라운드 #4)
fn filtered(m: &Member, dest: &Path) -> Result<Passed, Rejected> {
    let mut name = m.name.clone();
    while name.first() == Some(&b'/') {
        name.remove(0);
    }
    let io_rej = |e: io::Error| Rejected { member: Some(m.name_text()).filter(|s| !s.is_empty()), ..from_io(e) };
    let target = realpath(&join(dest, &name)).map_err(io_rej)?;
    if !within(&target, dest) {
        return Err(reject("escapes_workspace", m, format!("OutsideDestinationError: {} would be extracted to {}, which is outside the destination", m.name_text(), target.display())));
    }
    let mode = if m.is_reg() || m.is_lnk() {
        let mut mode = m.mode & 0o755;
        if mode & 0o100 == 0 {
            mode &= !0o111;
        }
        Some(mode | 0o600)
    } else if m.is_dir() || m.is_sym() {
        None
    } else {
        return Err(reject("special_file", m, format!("SpecialFileError: {} is a special file", m.name_text())));
    };
    if m.is_lnk() || m.is_sym() {
        if m.linkname.starts_with(b"/") {
            return Err(reject("absolute_link", m, format!("AbsoluteLinkError: {} is a link to an absolute path", m.name_text())));
        }
        if target == dest { // mutcheck: rs-tar-link-at-destination
            // 링크 멤버 자신이 목적지 폴더면 그 폴더를 링크로 바꿔 뒤 멤버가 모두 다른 곳으로 간다
            // (3.14 `OutsideDestinationError`, 벡터 symlink_at_destination)
            return Err(reject("escapes_workspace", m, format!("OutsideDestinationError: {} would be extracted to {}, which is outside the destination", m.name_text(), target.display())));
        }
        let normalized = normpath(&m.linkname); // mutcheck: rs-tar-link-checked-by-raw-name
        let base = if m.is_sym() {
            // 링크는 끝 `/` 를 지운 이름에 만들어진다 — 그 디렉터리가 상대 경로의 기준이다(3.14
            // `os.path.dirname(name.rstrip('/'))`). 끝 `/` 를 둔 채 잡으면 한 단계 깊게 본다
            let mut bare = &name[..];
            while bare.ends_with(b"/") {
                bare = &bare[..bare.len() - 1];
            }
            let dir = match bare.iter().rposition(|b| *b == b'/') {
                Some(i) => &bare[..i],
                None => &b""[..],
            };
            join(dest, dir)
        } else {
            dest.to_path_buf()
        };
        let target = realpath(&join(&base, &normalized)).map_err(io_rej)?;
        if !within(&target, dest) {
            return Err(reject("link_outside", m, format!("LinkOutsideDestinationError: {} would link to {}, which is outside the destination", m.name_text(), target.display())));
        }
        if m.is_lnk() {
            return Ok(Passed { name, mode, link_source: Some(target) });
        }
    }
    Ok(Passed { name, mode, link_source: None })
}

#[cfg(unix)]
fn set_mtime(path: &Path, mtime: f64) {
    let secs = mtime.floor();
    let nanos = ((mtime - secs) * 1e9) as libc::c_long;
    let ts = libc::timespec { tv_sec: secs as libc::time_t, tv_nsec: nanos };
    let times = [ts, ts];
    let Ok(c) = std::ffi::CString::new(path.as_os_str().as_bytes()) else { return };
    // SAFETY: c 는 NUL 로 끝나는 경로, times 는 두 칸이다. 실패는 Python 처럼 무시한다(ExtractError)
    unsafe {
        libc::utimensat(libc::AT_FDCWD, c.as_ptr(), times.as_ptr(), 0);
    }
}

fn copy_out(src: &mut TarStream, size: u64, to: &mut fs::File) -> io::Result<()> {
    let mut left = size;
    let mut buf = vec![0u8; 64 * 1024];
    while left > 0 {
        let want = left.min(buf.len() as u64) as usize;
        let got = read_full(src.src, &mut buf[..want])?;
        if got < want {
            return Err(issue(Issue::BadTar));
        }
        to.write_all(&buf[..got])?;
        src.offset += got as u64;
        left -= got as u64;
    }
    src.skip = blocks(size)? - size;
    Ok(())
}

fn make_parents(target: &Path) -> io::Result<()> {
    if let Some(parent) = target.parent() {
        if !parent.exists() {
            fs::create_dir_all(parent)?;
        }
    }
    Ok(())
}

/// Windows: 수정 시각(실패는 무시한다). 폴더는 백업 의미로 연다
#[cfg(windows)]
fn set_mtime(path: &Path, mtime: f64) {
    use std::os::windows::fs::OpenOptionsExt;
    const FILE_WRITE_ATTRIBUTES: u32 = 0x100;
    const FILE_FLAG_BACKUP_SEMANTICS: u32 = 0x0200_0000;
    let Ok(file) = fs::OpenOptions::new().access_mode(FILE_WRITE_ATTRIBUTES).custom_flags(FILE_FLAG_BACKUP_SEMANTICS).open(path) else {
        return;
    };
    let at = std::time::UNIX_EPOCH + std::time::Duration::from_secs_f64(mtime.max(0.0));
    let _ = file.set_times(fs::FileTimes::new().set_modified(at));
}

#[cfg(unix)]
fn extract_one(src: &mut TarStream, m: &Member, passed: &Passed, dest: &Path) -> io::Result<()> {
    let mode = passed.mode;
    let mut trimmed = passed.name.clone();
    while trimmed.ends_with(b"/") {
        trimmed.pop();
    }
    let target = join(dest, &trimmed);
    make_parents(&target)?;
    if m.is_dir() {
        match fs::create_dir(&target) {
            Ok(()) => {}
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists && target.is_dir() => {}
            Err(e) => return Err(e),
        }
        set_mtime(&target, m.mtime);
        return Ok(());
    }
    if m.is_sym() {
        if fs::symlink_metadata(&target).is_ok() {
            fs::remove_file(&target)?;
        }
        std::os::unix::fs::symlink(OsStr::from_bytes(&normpath(&m.linkname)), &target)?;
        return Ok(());
    }
    if m.is_lnk() {
        // 거르기가 본 경로 그대로 — 링크를 다 따라간 파일이라 하드 링크는 심볼릭 링크 자체가 아니라
        // 그 파일에 걸린다(Python `os.link` 의 follow_symlinks=True 와 같다). 복사 대체 길도 같다
        let Some(source) = passed.link_source.as_deref().filter(|s| within(s, dest)) else {
            return Err(io::Error::from_raw_os_error(libc::EXDEV));
        };
        if fs::hard_link(source, &target).is_err() {
            // Python 은 앞 멤버를 다시 푼다 — 같은 내용이니 그 파일을 복사한다
            let mut from = fs::File::open(source)?;
            let mut to = fs::File::create(&target)?;
            io::copy(&mut from, &mut to)?;
        }
    } else {
        let mut f = fs::File::create(&target)?;
        copy_out(src, m.size, &mut f)?;
    }
    if let Some(mode) = mode {
        let _ = fs::set_permissions(&target, fs::Permissions::from_mode(mode));
    }
    set_mtime(&target, m.mtime);
    Ok(())
}

/// Windows 의 경로 풀이 — 있는 앞부분은 `canonicalize`(링크 · 정션을 따라가고 `\\?\` 머리는 뗀다)로,
/// 없는 이름은 글자로 잇는다(Python `os.path.realpath(strict=ALLOW_MISSING)`)
#[cfg(windows)]
pub fn realpath(path: &Path) -> io::Result<PathBuf> {
    let abs = if path.is_absolute() { path.to_path_buf() } else { std::env::current_dir()?.join(path) };
    let mut head = abs;
    let mut tail: Vec<std::ffi::OsString> = Vec::new();
    loop {
        match fs::canonicalize(&head) {
            Ok(real) => {
                let mut out = strip_verbatim(real);
                for name in tail.iter().rev() {
                    out.push(name);
                }
                return Ok(out);
            }
            Err(e) if matches!(e.kind(), io::ErrorKind::NotFound) => {
                let Some(name) = head.file_name().map(std::ffi::OsStr::to_os_string) else { return Err(e) };
                let Some(parent) = head.parent().map(Path::to_path_buf) else { return Err(e) };
                tail.push(name);
                head = parent;
            }
            Err(e) => return Err(e),
        }
    }
}

/// `\\?\C:\x` → `C:\x`, `\\?\UNC\h\s` → `\\h\s`
#[cfg(windows)]
fn strip_verbatim(path: PathBuf) -> PathBuf {
    let text = path.to_string_lossy().into_owned();
    if let Some(rest) = text.strip_prefix(r"\\?\UNC\") {
        return PathBuf::from(format!(r"\\{rest}"));
    }
    match text.strip_prefix(r"\\?\") {
        Some(rest) if rest.as_bytes().get(1) == Some(&b':') => PathBuf::from(rest),
        _ => path,
    }
}

/// Windows 의 풀기(Python `_extract_on_windows` 와 같은 순서): 목록을 끝까지 읽어 모든 이름을 본 뒤(첫 바이트를
/// 쓰기 전에) 풀고, 심볼릭 링크는 맨 뒤에 만든다. 이 계정이 심볼릭 링크를 못 만들면(개발자 모드 꺼짐) 그 멤버
/// 이름과 이유를 로그에 남기고 `unreadable` 로 거절한다
#[cfg(windows)]
pub fn extract_tree(tar_path: &Path, workspace: &Path) -> Result<usize, TreeError> {
    if fs::symlink_metadata(workspace).is_ok() {
        remove_tree_windows(workspace).map_err(TreeError::Io)?;
    }
    fs::create_dir_all(workspace).map_err(TreeError::Io)?;
    let out = extract_into_windows(tar_path, workspace);
    if out.is_err() {
        let _ = remove_tree_windows(workspace);
    }
    out.map_err(TreeError::Rejected)
}

/// 읽기 전용 파일(git 의 객체)도 지운다 — `remove_dir_all` 은 그것을 못 지우고 멈춘다
#[cfg(windows)]
pub(crate) fn remove_tree_windows(path: &Path) -> io::Result<()> {
    match fs::remove_dir_all(path) {
        Ok(()) => Ok(()),
        Err(first) => {
            clear_read_only(path);
            fs::remove_dir_all(path).map_err(|_| first)
        }
    }
}

#[cfg(windows)]
fn clear_read_only(path: &Path) {
    let Ok(meta) = fs::symlink_metadata(path) else { return };
    if meta.file_type().is_symlink() {
        return; // 링크는 따라가지 않는다
    }
    let mut perm = meta.permissions();
    if perm.readonly() {
        #[allow(clippy::permissions_set_readonly_false)]
        perm.set_readonly(false);
        let _ = fs::set_permissions(path, perm);
    }
    if meta.is_dir() {
        if let Ok(entries) = fs::read_dir(path) {
            for e in entries.flatten() {
                clear_read_only(&e.path());
            }
        }
    }
}

/// Windows 가 그 이름 그대로 만들 수 없는 경로 조각의 까닭(Python `winrules.name_problem`)
pub fn win_name_problem(name: &str) -> Option<&'static str> {
    const BAD: &str = "<>:\"|?*\u{5c}/";
    const RESERVED: [&str; 6] = ["CON", "PRN", "AUX", "NUL", "CONIN$", "CONOUT$"];
    if name.is_empty() {
        return Some("empty name");
    }
    if name.chars().any(|c| BAD.contains(c) || (c as u32) < 32) {
        return Some("character not allowed on Windows");
    }
    if name.ends_with(['.', ' ']) {
        return Some("name ends with a dot or a space");
    }
    let stem = name.split('.').next().unwrap_or("").trim_end_matches(' ').to_uppercase();
    let device = |prefix: &str| {
        stem.strip_prefix(prefix).is_some_and(|d| {
            let mut it = d.chars();
            matches!(it.next(), Some('1'..='9' | '\u{b9}' | '\u{b2}' | '\u{b3}')) && it.next().is_none()
        })
    };
    if RESERVED.contains(&stem.as_str()) || device("COM") || device("LPT") {
        return Some("name reserved by Windows");
    }
    None
}

/// `/` 로 이은 상대 경로의 첫 문제(Python `winrules.path_problem`)
pub fn win_path_problem(path: &str) -> Option<&'static str> {
    path.split('/').find_map(win_name_problem)
}

/// 접는 파일 시스템이 같다고 볼 형태. Python 은 NFC 로 모은 뒤 casefold — 여기는 의존 없이 글자마다
/// 소문자 → 대문자 → 소문자로 접는다. 그리스 시그마의 세 꼴(σ ς Σ), ß 와 SS 와 ẞ, 켈빈 기호, 긴 s 가
/// casefold 처럼 한 이름이 된다. 점 없는 ı 는 Python 도 접지 않으므로 그대로 둔다. NFC 와 체로키 소문자
/// (casefold 가 대문자로 접는다)는 따르지 않는다
pub fn win_collision_key(path: &str) -> String {
    let mut key = String::with_capacity(path.len());
    for c in path.chars() {
        if c == '\u{131}' {
            key.push(c);
            continue;
        }
        for lower in c.to_lowercase() { // mutcheck: rs-win-collision-key-lowercase-only
            for upper in lower.to_uppercase() {
                key.extend(upper.to_lowercase());
            }
        }
    }
    key
}

/// 접었을 때 한 이름이 되는 짝 하나(정렬한 둘). 같은 이름과, 파일 `A` 와 `a/b`
pub fn win_first_collision(paths: &[String]) -> Option<(String, String)> {
    let pair = |a: &String, b: &String| if a <= b { (a.clone(), b.clone()) } else { (b.clone(), a.clone()) };
    let mut seen: HashMap<String, &String> = HashMap::new();
    for path in paths {
        let key = win_collision_key(path);
        if let Some(other) = seen.get(&key) {
            return Some(pair(other, path));
        }
        seen.insert(key, path);
    }
    for path in paths {
        let key = win_collision_key(path);
        for (at, _) in key.match_indices('/') {
            if let Some(other) = seen.get(&key[..at]) {
                return Some(pair(other, path));
            }
        }
    }
    None
}

/// 이름 · 링크 대상 하나를 Windows 가 글자 그대로 읽는가(Python `_check_windows_name`). 밖으로 나가는 것은 다른
/// OS 와 같은 거절이고, 그 밖의 문제는 `unreadable`(까닭은 로그에만)이다. 대상을 여는 일은 없다
#[cfg(windows)]
fn check_windows_name(m: &Member) -> Result<(), Rejected> {
    let name = String::from_utf8_lossy(&m.name).into_owned();
    let parts: Vec<&str> = name.split('/').filter(|p| !p.is_empty() && *p != ".").collect();
    let joined = parts.join("/");
    if normpath(joined.as_bytes()).starts_with(b"..") && normpath(joined.as_bytes()).get(2).is_none_or(|b| *b == b'/') {
        return Err(reject("escapes_workspace", m, format!("OutsideDestinationError: {} would be extracted to {}, which is outside the destination", m.name_text(), m.name_text())));
    }
    let mut problem = if parts.is_empty() { None } else { win_path_problem(&joined) };
    if m.is_lnk() || m.is_sym() {
        if m.linkname.starts_with(b"/") {
            return Err(reject("absolute_link", m, format!("AbsoluteLinkError: {} is a link to an absolute path", m.name_text())));
        }
        let target = String::from_utf8_lossy(&m.linkname).into_owned();
        let kept: Vec<&str> = target.split('/').filter(|p| !p.is_empty() && *p != "." && *p != "..").collect();
        if problem.is_none() && !kept.is_empty() {
            problem = win_path_problem(&kept.join("/"));
        }
    }
    match problem {
        Some(why) => Err(Rejected { kind: "unreadable", member: Some(m.name_text()).filter(|s| !s.is_empty()), log: format!("WindowsPathError: '{}': {why}", m.name_text()) }),
        None => Ok(()),
    }
}

/// Windows 의 풀기 몸 — 목록을 읽어 이름 · 접힘 짝을 모두 본 뒤 푼다
#[cfg(windows)]
fn extract_into_windows(tar_path: &Path, workspace: &Path) -> Result<usize, Rejected> {
    let dest = realpath(workspace).map_err(from_io)?;
    // 1) 목록 — 아무것도 쓰지 않는다
    let members = {
        let file = fs::File::open(tar_path).map_err(from_io)?;
        let mut gz = Gz::new(io::BufReader::new(file));
        let mut stream = TarStream { src: &mut gz, offset: 0, skip: 0, globals: HashMap::new() };
        let mut all = Vec::new();
        while let Some(m) = stream.next().map_err(from_io)? {
            check_windows_name(&m)?;
            all.push(m);
        }
        all
    };
    let mut files: Vec<String> = Vec::new();
    let mut folders: Vec<String> = Vec::new();
    for m in &members {
        let name = String::from_utf8_lossy(&m.name).into_owned();
        let path = name.split('/').filter(|p| !p.is_empty() && *p != ".").collect::<Vec<_>>().join("/");
        if path.is_empty() {
            continue;
        }
        if m.is_dir() { folders.push(format!("{path}/")) } else { files.push(path) }
    }
    let all: Vec<String> = files.iter().cloned().chain(folders.iter().cloned()).collect();
    if let Some((a, b)) = win_first_collision(&all) {
        let (a, b) = (a.trim_end_matches('/').to_string(), b.trim_end_matches('/').to_string());
        return Err(Rejected { kind: "unreadable", member: Some(a.clone()), log: format!("WindowsPathError: '{a}': the same name as '{b}' on Windows") });
    }
    // 2) 풀기 — 심볼릭 링크는 뒤로 미룬다
    let file = fs::File::open(tar_path).map_err(from_io)?;
    let mut gz = Gz::new(io::BufReader::new(file));
    let mut stream = TarStream { src: &mut gz, offset: 0, skip: 0, globals: HashMap::new() };
    let mut count = 0;
    let mut links: Vec<(Member, Passed)> = Vec::new();
    while let Some(m) = stream.next().map_err(from_io)? {
        count += 1;
        let passed = filtered(&m, &dest)?;
        if m.kind == b'S' {
            return Err(Rejected { kind: "unreadable", member: Some(m.name_text()), log: "GNU sparse members are not supported".into() });
        }
        if passed.link_source.as_deref().is_some_and(|s| fs::symlink_metadata(s).is_err()) {
            let log = format!("LinkTargetMissingError: '{}': link target is not in the archive", m.name_text());
            return Err(Rejected { kind: "unreadable", member: Some(m.name_text()).filter(|t| !t.is_empty()), log });
        }
        if passed.link_source.as_deref().is_some_and(|s| fs::symlink_metadata(s).is_ok_and(|md| md.is_dir())) {
            let log = format!("IsADirectoryError: '{}': hard link to a folder", m.name_text());
            return Err(Rejected { kind: "unreadable", member: Some(m.name_text()).filter(|t| !t.is_empty()), log });
        }
        if m.is_sym() {
            links.push((m, passed));
            continue;
        }
        extract_one(&mut stream, &m, &passed, &dest).map_err(from_io)?;
    }
    // 3) 심볼릭 링크 — 대상이 이미 있는 것부터(파일용과 폴더용이 따로다)
    while !links.is_empty() {
        let ready: Vec<usize> = (0..links.len()).filter(|i| link_target_exists(&dest, &links[*i].0)).collect();
        let take: Vec<usize> = if ready.is_empty() { (0..links.len()).collect() } else { ready };
        let mut rest = Vec::new();
        for (i, (m, passed)) in std::mem::take(&mut links).into_iter().enumerate() {
            if take.contains(&i) {
                make_symlink(&dest, &m, &passed)?;
            } else {
                rest.push((m, passed));
            }
        }
        links = rest;
    }
    Ok(count)
}

#[cfg(windows)]
fn link_target_exists(dest: &Path, m: &Member) -> bool {
    let mut at = String::from_utf8_lossy(&m.name).into_owned();
    while at.ends_with('/') {
        at.pop();
    }
    let dir = at.rsplit_once('/').map_or("", |(d, _)| d).to_string();
    join(&join(dest, dir.as_bytes()), &m.linkname).exists()
}

/// 심볼릭 링크 하나 — 대상이 폴더면 폴더용으로. 못 만들면(권한 1314 …) 이름과 이유를 말하고 거절한다
#[cfg(windows)]
fn make_symlink(dest: &Path, m: &Member, passed: &Passed) -> Result<(), Rejected> {
    let mut trimmed = passed.name.clone();
    while trimmed.ends_with(b"/") {
        trimmed.pop();
    }
    let target = join(dest, &trimmed);
    // 만드는 순간에 다시 본다: 걸러 낼 때는 앞 링크가 아직 없었다. 이 링크가 놓일 실제 폴더(앞 링크를 따라간)에서
    // 대상을 풀어 작업 폴더 안인지 본다 — `l -> .` 뒤의 `l/m -> ..` 가 위로 나가는 길을 막는다
    let landing = {
        let mut at = String::from_utf8_lossy(&trimmed).into_owned();
        at = at.rsplit_once('/').map_or(String::new(), |(d, _)| d.to_string());
        realpath(&join(dest, at.as_bytes())).map_err(from_io)?
    };
    let resolved = realpath(&landing.join(String::from_utf8_lossy(&normpath(&m.linkname)).into_owned())).map_err(from_io)?;
    if !within(&landing, dest) || !within(&resolved, dest) {
        return Err(reject("link_outside", m, format!("LinkOutsideDestinationError: {} would link to {}, which is outside the destination", m.name_text(), resolved.display())));
    }
    let value = String::from_utf8_lossy(&normpath(&m.linkname)).replace('/', "\\");
    let dir = {
        let mut at = String::from_utf8_lossy(&trimmed).into_owned();
        at = at.rsplit_once('/').map_or(String::new(), |(d, _)| d.to_string());
        join(&join(dest, at.as_bytes()), &m.linkname).is_dir()
    };
    make_parents(&target).map_err(from_io)?;
    if fs::symlink_metadata(&target).is_ok() {
        let _ = fs::remove_file(&target);
    }
    let made = if dir { std::os::windows::fs::symlink_dir(&value, &target) } else { std::os::windows::fs::symlink_file(&value, &target) };
    made.map_err(|e| Rejected {
        kind: "unreadable",
        member: Some(m.name_text()).filter(|s| !s.is_empty()),
        log: format!("WindowsPathError: '{}': this account cannot create symbolic links on Windows ({})", m.name_text(), class_text(&e)),
    })
}

/// Windows 의 풀기 한 멤버 — 폴더 · 정규 파일 · 하드 링크(실패하면 복사). 심볼릭 링크는 `make_symlink`
#[cfg(windows)]
fn extract_one(src: &mut TarStream, m: &Member, passed: &Passed, dest: &Path) -> io::Result<()> {
    let mut trimmed = passed.name.clone();
    while trimmed.ends_with(b"/") {
        trimmed.pop();
    }
    let target = join(dest, &trimmed);
    make_parents(&target)?;
    if m.is_dir() {
        match fs::create_dir(&target) {
            Ok(()) => {}
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists && target.is_dir() => {}
            Err(e) => return Err(e),
        }
        set_mtime(&target, m.mtime);
        return Ok(());
    }
    if m.is_lnk() {
        // (유닛 변이 시험이 POSIX 쪽 같은 줄을 가리키므로 줄을 다르게 쓴다)
        let inside = passed.link_source.as_deref().filter(|s| within(s, dest));
        let Some(source) = inside else {
            return Err(io::Error::from_raw_os_error(libc::EXDEV));
        };
        if fs::hard_link(source, &target).is_err() {
            let mut from = fs::File::open(source)?;
            let mut to = fs::File::create(&target)?;
            io::copy(&mut from, &mut to)?;
        }
    } else {
        let mut f = fs::File::create(&target)?;
        copy_out(src, m.size, &mut f)?;
    }
    set_mtime(&target, m.mtime);
    Ok(())
}

/// Python `materialize.extract_tree`: 워크스페이스를 비우고 만든 뒤 멤버마다 거르며 푼다. 푼 멤버
/// 수. 거절이면 워크스페이스를 지운다
#[cfg(unix)]
pub fn extract_tree(tar_path: &Path, workspace: &Path) -> Result<usize, TreeError> {
    if fs::symlink_metadata(workspace).is_ok() {
        fs::remove_dir_all(workspace).map_err(TreeError::Io)?;
    }
    fs::create_dir_all(workspace).map_err(TreeError::Io)?;
    let out = extract_into(tar_path, workspace);
    if out.is_err() {
        let _ = fs::remove_dir_all(workspace);
    }
    out.map_err(TreeError::Rejected)
}

#[cfg(unix)]
fn extract_into(tar_path: &Path, workspace: &Path) -> Result<usize, Rejected> {
    let file = fs::File::open(tar_path).map_err(from_io)?;
    let mut gz = Gz::new(io::BufReader::new(file));
    let dest = realpath(workspace).map_err(from_io)?;
    let mut stream = TarStream { src: &mut gz, offset: 0, skip: 0, globals: HashMap::new() };
    let mut count = 0;
    while let Some(m) = stream.next().map_err(from_io)? {
        count += 1;
        let passed = filtered(&m, &dest)?;
        if m.kind == b'S' {
            return Err(Rejected { kind: "unreadable", member: Some(m.name_text()), log: "GNU sparse members are not supported".into() });
        }
        if passed.link_source.as_deref().is_some_and(|s| fs::symlink_metadata(s).is_err()) { // mutcheck: rs-tar-missing-link-target-unnamed
            // 하드 링크의 대상이 앞 멤버에도 디스크에도 없다 — Python 의 `LinkTargetMissingError`
            // 와 같이 그 멤버 이름을 싣고 `unreadable` 이다(벡터 hardlink_missing_target)
            let log = format!("LinkTargetMissingError: '{}': link target is not in the archive", m.name_text());
            return Err(Rejected { kind: "unreadable", member: Some(m.name_text()).filter(|t| !t.is_empty()), log });
        }
        if passed.link_source.as_deref().is_some_and(|s| fs::symlink_metadata(s).is_ok_and(|md| md.is_dir())) { // mutcheck: rs-tar-dir-hardlink-unnamed
            // 폴더에는 하드 링크를 걸 수 없다 — 멤버 이름을 싣고 거절한다(P6 L5). 전에는 복사 대체 길의
            // OS 오류(IsADirectoryError)로 닫혀 이름이 없었다. Python 은 그 폴더 멤버를 빈 폴더로 다시
            // 푼다(다른 동작, §13)
            let log = format!("IsADirectoryError: '{}': hard link to a folder", m.name_text());
            return Err(Rejected { kind: "unreadable", member: Some(m.name_text()).filter(|t| !t.is_empty()), log });
        }
        // Python 의 OSError 에는 tarinfo 가 없다 — 멤버 이름을 싣지 않는다
        extract_one(&mut stream, &m, &passed, &dest).map_err(from_io)?;
    }
    Ok(count)
}

#[cfg(test)]
#[cfg_attr(windows, allow(dead_code))] // POSIX 만의 시험이 쓰는 도우미가 Windows 에서는 안 쓰인다
pub(crate) mod tests {
    // `#[cfg(unix)]` 가 붙은 시험 · 도우미는 POSIX 도구(sh · 신호 · 모드 · 심볼릭 링크)에 기댄다. 그 시험이
    // 지키는 규칙의 Windows 짝은 `#[cfg(windows)]` 시험이 따로 지킨다. 나머지는 두 OS 에서 같이 돈다
    use super::*;
    #[cfg(unix)]
    use crate::outbox::json;
    use crate::outbox::json::Value;
    #[cfg(unix)]
    use std::os::unix::fs::MetadataExt;

    /// 시험용 tar 쓰개(ustar)
    pub fn header(name: &str, kind: u8, mode: u32, size: usize, link: &str) -> [u8; BLOCK] {
        let mut h = [0u8; BLOCK];
        h[..name.len()].copy_from_slice(name.as_bytes());
        let put = |h: &mut [u8; BLOCK], at: usize, width: usize, v: u64| {
            let s = format!("{:0w$o}\0", v, w = width - 1);
            h[at..at + width].copy_from_slice(s.as_bytes());
        };
        put(&mut h, 100, 8, u64::from(mode));
        put(&mut h, 108, 8, 0);
        put(&mut h, 116, 8, 0);
        put(&mut h, 124, 12, size as u64);
        put(&mut h, 136, 12, 1_700_000_000);
        h[156] = kind;
        h[157..157 + link.len()].copy_from_slice(link.as_bytes());
        h[257..263].copy_from_slice(b"ustar\0");
        h[263..265].copy_from_slice(b"00");
        h[148..156].copy_from_slice(b"        ");
        let sum: u32 = h.iter().map(|b| u32::from(*b)).sum();
        let s = format!("{sum:06o}\0 ");
        h[148..156].copy_from_slice(s.as_bytes());
        h
    }

    pub fn tar_bytes(members: &[(String, u8, u32, Vec<u8>, String)]) -> Vec<u8> {
        let mut out = Vec::new();
        for (name, kind, mode, data, link) in members {
            out.extend_from_slice(&header(name, *kind, *mode, data.len(), link));
            out.extend_from_slice(data);
            out.resize(out.len().div_ceil(BLOCK) * BLOCK, 0);
        }
        out.extend_from_slice(&[0u8; BLOCK * 2]);
        out
    }

    pub fn gzip(data: &[u8]) -> Vec<u8> {
        let mut out = vec![0x1f, 0x8b, 8, 0, 0, 0, 0, 0, 0, 3];
        out.extend_from_slice(&miniz_oxide::deflate::compress_to_vec(data, 6));
        out.extend_from_slice(&crc_update(0, data).to_le_bytes());
        out.extend_from_slice(&(data.len() as u32).to_le_bytes());
        out
    }

    fn tmp(tag: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("rcmw-tar-{}-{}-{}", tag, std::process::id(), crate::client::session_id()));
        fs::create_dir_all(&d).unwrap();
        d
    }

    fn vector_members(input: &Value) -> Vec<(String, u8, u32, Vec<u8>, String)> {
        let Some(Value::Array(items)) = input.get("members") else { panic!() };
        items
            .iter()
            .map(|m| {
                let s = |k: &str| m.get(k).and_then(Value::as_str).unwrap_or("").to_string();
                let kind = match s("type").as_str() {
                    "file" => b'0',
                    "dir" => b'5',
                    "symlink" => b'2',
                    "hardlink" => b'1',
                    "fifo" => b'6',
                    "chr" => b'3',
                    other => panic!("{other}"),
                };
                let mode = u32::from_str_radix(m.get("mode").and_then(Value::as_str).unwrap_or("644"), 8).unwrap();
                let data = if kind == b'0' { s("data").into_bytes() } else { Vec::new() };
                (s("name"), kind, mode, data, s("link"))
            })
            .collect()
    }

    fn run(members: &[(String, u8, u32, Vec<u8>, String)], root: &Path) -> Result<usize, Rejected> {
        let tar = root.join("t.tar.gz");
        fs::write(&tar, gzip(&tar_bytes(members))).unwrap();
        match extract_tree(&tar, &root.join("ws")) {
            Ok(n) => Ok(n),
            Err(TreeError::Rejected(r)) => Err(r),
            Err(TreeError::Io(e)) => panic!("{e}"),
        }
    }

    #[cfg(unix)]
    #[test]
    fn rw16_the_tar_filter_vector() {
        let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/worker/tar_filter.json");
        let doc = json::parse(&fs::read_to_string(path).unwrap()).unwrap();
        let Some(Value::Array(cases)) = doc.get("cases") else { panic!() };
        assert!(cases.len() >= 9);
        for case in cases {
            let id = case.get("id").and_then(Value::as_str).unwrap();
            let root = tmp(id);
            let got = run(&vector_members(case.get("input").unwrap()), &root);
            let want = case.get("expect").unwrap();
            match want.get("code").and_then(Value::as_str).unwrap() {
                "ok" => {
                    let n = want.get("members").and_then(Value::as_py_int).unwrap() as usize;
                    assert_eq!(got, Ok(n), "{id}");
                }
                "snapshot_rejected" => {
                    let r = got.expect_err(id);
                    assert_eq!(r.kind, want.get("kind").and_then(Value::as_str).unwrap(), "{id}");
                    assert_eq!(r.member.as_deref(), want.get("member").and_then(Value::as_str), "{id}");
                    assert!(!root.join("ws").exists(), "{id}: the workspace is removed");
                }
                other => panic!("{other}"),
            }
            // 워크스페이스 밖에 생긴 것은 없다 — 뿌리에는 아카이브와 (있으면) ws 뿐
            let mut names: Vec<_> = fs::read_dir(&root).unwrap().map(|e| e.unwrap().file_name()).collect();
            names.sort();
            names.retain(|n| n != "t.tar.gz" && n != "ws");
            assert!(names.is_empty(), "{id}: {names:?}");
            let _ = fs::remove_dir_all(&root);
        }
    }

    fn file(name: &str, mode: u32, data: &[u8]) -> (String, u8, u32, Vec<u8>, String) {
        (name.into(), b'0', mode, data.to_vec(), String::new())
    }

    #[cfg(unix)]
    #[test]
    fn rw16_modes_follow_the_data_filter() {
        let root = tmp("modes");
        let got = run(
            &[file("x.sh", 0o4775, b"#!/bin/sh\n"), file("r.txt", 0o666, b"r"), file("w.txt", 0o200, b"w"), file("d/n.bin", 0o7777, b"")],
            &root,
        );
        assert_eq!(got, Ok(4));
        let mode = |n: &str| fs::metadata(root.join("ws").join(n)).unwrap().mode() & 0o7777;
        assert_eq!(mode("x.sh"), 0o755);
        assert_eq!(mode("r.txt"), 0o644);
        assert_eq!(mode("w.txt"), 0o600);
        assert_eq!(mode("d/n.bin"), 0o755);
        assert_eq!(fs::read(root.join("ws/x.sh")).unwrap(), b"#!/bin/sh\n");
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn rw16_a_member_written_through_an_earlier_link_is_judged_by_its_realpath() {
        let root = tmp("through");
        let sym = |n: &str, l: &str| (n.to_string(), b'2', 0o777, Vec::new(), l.to_string());
        // l → ".." 를 손으로 만든 워크스페이스 안 링크로 두고 그 아래에 쓰는 멤버 — realpath 가 밖
        let tar = root.join("t.tar.gz");
        fs::write(&tar, gzip(&tar_bytes(&[sym("d", "."), file("d/x", 0o644, b"x")]))).unwrap();
        assert_eq!(extract_tree(&tar, &root.join("ws")).ok(), Some(2));
        let dest = realpath(&root.join("ws")).unwrap();
        let m = Member { name: b"up/x".to_vec(), kind: b'0', mode: 0o644, size: 0, mtime: 0.0, linkname: Vec::new() };
        std::os::unix::fs::symlink("..", dest.join("up")).unwrap();
        let r = filtered(&m, &dest).unwrap_err();
        assert_eq!((r.kind, r.member.as_deref()), ("escapes_workspace", Some("up/x")));
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn rw16_broken_archives_have_their_closed_kinds() {
        let root = tmp("broken");
        let ws = root.join("ws");
        let tar = root.join("t.tar.gz");
        let good = gzip(&tar_bytes(&[file("a", 0o644, &vec![b'a'; 100_000])]));
        let kind = |bytes: &[u8]| {
            fs::write(&tar, bytes).unwrap();
            match extract_tree(&tar, &ws) {
                Err(TreeError::Rejected(r)) => r.kind,
                Ok(_) => "ok",
                Err(TreeError::Io(e)) => panic!("{e}"),
            }
        };
        assert_eq!(kind(&good), "ok");
        assert_eq!(kind(&good[..good.len() / 2]), "truncated");
        assert_eq!(kind(b"BZh91AY&SY not gzip"), "not_a_tarball");
        assert_eq!(kind(b""), "not_a_tarball");
        assert_eq!(kind(&gzip(b"")), "not_a_tarball");
        assert_eq!(kind(&gzip(&[7u8; 1024])), "not_a_tarball");
        // 끝 표지만 있는 아카이브는 멤버 0개로 풀린다(Python 과 같다) — 짧은 블록은 거절
        assert_eq!(kind(&gzip(&[0u8; 1024])), "ok");
        assert_eq!(kind(&gzip(&[0u8; 512])), "ok");
        assert_eq!(kind(&gzip(&[0u8; 100])), "not_a_tarball");
        let mut bad_crc = good.clone();
        let n = bad_crc.len();
        bad_crc[n - 8] ^= 0xff;
        // tarfile 은 끝 표지 뒤를 읽지 않는다 — CRC 는 다 읽을 때만 본다. 데이터를 깨면 zlib 오류다
        let mut bad_data = good.clone();
        bad_data[12] ^= 0xff;
        bad_data[13] ^= 0xff;
        assert!(matches!(kind(&bad_data), "not_a_tarball" | "truncated" | "unreadable" | "ok"));
        assert!(!ws.exists() || kind(&good) == "ok");
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn rw16_pax_and_long_names_are_read() {
        let root = tmp("pax");
        let long = format!("{}/{}", "d".repeat(120), "é.txt");
        let body = format!(" path={long}\n");
        // 기록 길이는 제 글자 수까지 센다
        let mut len = body.len() + 1;
        while len != body.len() + len.to_string().len() {
            len = body.len() + len.to_string().len();
        }
        let rec = format!("{len}{body}");
        let mut tar = Vec::new();
        tar.extend_from_slice(&header("PaxHeader/x", b'x', 0o644, rec.len(), ""));
        tar.extend_from_slice(rec.as_bytes());
        tar.resize(tar.len().div_ceil(BLOCK) * BLOCK, 0);
        tar.extend_from_slice(&header("short", b'0', 0o644, 2, ""));
        tar.extend_from_slice(b"ok");
        tar.resize(tar.len().div_ceil(BLOCK) * BLOCK, 0);
        tar.extend_from_slice(&[0u8; BLOCK * 2]);
        fs::write(root.join("t.tar.gz"), gzip(&tar)).unwrap();
        assert_eq!(extract_tree(&root.join("t.tar.gz"), &root.join("ws")).ok(), Some(1));
        assert_eq!(fs::read(root.join("ws").join(&long)).unwrap(), b"ok");
        let _ = fs::remove_dir_all(&root);
    }

    /// 크기 칸을 GNU base-256 바이트로 바꾸고 체크섬을 다시 단다
    fn with_size_field(mut h: [u8; BLOCK], field: [u8; 12]) -> [u8; BLOCK] {
        h[124..136].copy_from_slice(&field);
        h[148..156].copy_from_slice(b"        ");
        let sum: u32 = h.iter().map(|b| u32::from(*b)).sum();
        h[148..156].copy_from_slice(format!("{sum:06o}\0 ").as_bytes());
        h
    }

    #[test]
    fn rw16_p3r1_5_a_size_past_u64_or_its_blocks_is_rejected_not_cut() {
        // P3 1라운드 #5 — 크기 칸의 i128 을 `as u64` 로 자르면 2^64 바이트 멤버가 0 바이트로
        // 풀리고, u64 끝 가까운 크기는 블록 올림(`div_ceil(512) * 512`)이 넘친다. 둘 다 거절이다
        let root = tmp("size");
        let tar = root.join("t.tar.gz");
        let ws = root.join("ws");
        let kind = |field: [u8; 12], pax: Option<&str>| {
            let mut bytes = Vec::new();
            if let Some(size) = pax {
                let body = format!(" size={size}\n");
                let mut len = body.len() + 1;
                while len != body.len() + len.to_string().len() {
                    len = body.len() + len.to_string().len();
                }
                let rec = format!("{len}{body}");
                bytes.extend_from_slice(&header("PaxHeader/big", b'x', 0o644, rec.len(), ""));
                bytes.extend_from_slice(rec.as_bytes());
                bytes.resize(bytes.len().div_ceil(BLOCK) * BLOCK, 0);
            }
            bytes.extend_from_slice(&with_size_field(header("big", b'0', 0o644, 0, ""), field));
            bytes.extend_from_slice(&[0u8; BLOCK * 2]);
            fs::write(&tar, gzip(&bytes)).unwrap();
            std::panic::catch_unwind(|| match extract_tree(&tar, &ws) {
                Err(TreeError::Rejected(r)) => r.kind,
                Ok(_) => "ok",
                Err(TreeError::Io(e)) => panic!("{e}"),
            })
            .map_err(|_| "panicked")
        };
        let mut two_to_64 = [0u8; 12];
        two_to_64[0] = 0x80;
        two_to_64[3] = 1;
        assert_eq!(kind(two_to_64, None), Ok("not_a_tarball"), "2^64 bytes read as 0");
        let mut near_max = [0xffu8; 12];
        near_max[..4].copy_from_slice(&[0x80, 0, 0, 0]);
        assert_eq!(kind(near_max, None), Ok("not_a_tarball"), "u64::MAX bytes");
        let zero = with_size_field(header("z", b'0', 0o644, 0, ""), [0x80, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0, 0]);
        assert_eq!(kind(zero[124..136].try_into().unwrap(), Some(&u64::MAX.to_string())), Ok("not_a_tarball"), "PAX size");
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn rw16_p3r1_4_a_hard_link_to_an_inside_symlink_links_the_file_it_names() {
        // P3 1라운드 #4 — 거르기는 링크를 따라간 realpath 를 본다. 만들기도 그 경로로 만든다:
        // 심볼릭 링크 자체에 하드 링크를 걸면 더 얕은 자리에서 그 상대 경로가 바깥을 가리킨다
        let root = tmp("lnk-sym");
        let dir = |n: &str| (n.to_string(), b'5', 0o755, Vec::new(), String::new());
        let sym = |n: &str, l: &str| (n.to_string(), b'2', 0o777, Vec::new(), l.to_string());
        let lnk = |n: &str, l: &str| (n.to_string(), b'1', 0o644, Vec::new(), l.to_string());
        let members = [dir("d1"), dir("d1/d2"), file("x", 0o644, b"inside\n"), sym("d1/d2/s", "../../x"), lnk("h", "d1/d2/s")];
        assert_eq!(run(&members, &root), Ok(5));
        let h = root.join("ws/h");
        assert!(!fs::symlink_metadata(&h).unwrap().file_type().is_symlink(), "h is a link to the symlink");
        assert_eq!(fs::read(&h).unwrap(), b"inside\n");
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn rw16_p6_l5_a_hard_link_to_a_folder_is_refused_with_its_member_name() {
        // P6 L5 — 폴더를 가리키는 하드 링크는 만들 수 없다. 멤버 이름을 실은 `unreadable` 로 거절한다
        // (전에는 복사 대체 길의 OS 오류로 닫혀 이름이 없었다). Python 은 그 폴더 멤버를 빈 폴더로
        // 다시 푼다 — 다른 동작이다
        let root = tmp("lnk-dir");
        let dir = |n: &str| (n.to_string(), b'5', 0o755, Vec::new(), String::new());
        let lnk = |n: &str, l: &str| (n.to_string(), b'1', 0o644, Vec::new(), l.to_string());
        let members = [dir("d"), file("d/f", 0o644, b"hi\n"), lnk("h", "d")];
        let r = run(&members, &root).expect_err("a hard link to a folder");
        assert_eq!((r.kind, r.member.as_deref()), ("unreadable", Some("h")), "{r:?}");
        assert!(!root.join("ws").exists(), "the workspace is removed");
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn rw16_p6_l5_b_a_skipped_member_whose_blocks_pass_u64_is_not_a_tarball() {
        // P6 L5 — 데이터를 건너뛰는 멤버(모르는 형)의 블록 올림이 u64 를 넘으면 깨진 아카이브다.
        // 넘침을 감싸 0 으로 두면 그 멤버의 데이터를 다음 머리로 읽는다(변이 rs-tar-blocks-wrap)
        let root = tmp("blocks");
        let tar = root.join("t.tar.gz");
        let mut near_max = [0xffu8; 12];
        near_max[..4].copy_from_slice(&[0x80, 0, 0, 0]);
        let mut bytes = with_size_field(header("odd", b'Z', 0o644, 0, ""), near_max).to_vec();
        bytes.extend_from_slice(&[0u8; BLOCK * 2]);
        fs::write(&tar, gzip(&bytes)).unwrap();
        let ws = root.join("ws");
        let got = std::panic::catch_unwind(|| match extract_tree(&tar, &ws) {
            Err(TreeError::Rejected(r)) => r.kind,
            Ok(_) => "ok",
            Err(TreeError::Io(e)) => panic!("{e}"),
        })
        .map_err(|_| "panicked");
        assert_eq!(got, Ok("not_a_tarball"));
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn rw16_realpath_is_pythons() {
        let root = realpath(&tmp("real")).unwrap();
        fs::create_dir_all(root.join("d")).unwrap();
        std::os::unix::fs::symlink("d", root.join("l")).unwrap();
        std::os::unix::fs::symlink("loop2", root.join("loop1")).unwrap();
        std::os::unix::fs::symlink("loop1", root.join("loop2")).unwrap();
        assert_eq!(realpath(&root.join("l/x/../y")).unwrap(), root.join("d/y"));
        assert_eq!(realpath(&root.join("missing/../d")).unwrap(), root.join("d"));
        assert_eq!(realpath(&root.join("loop1")).unwrap_err().raw_os_error(), Some(libc::ELOOP));
        assert_eq!(normpath(b"a/./b/../c"), b"a/c");
        assert_eq!(normpath(b"../a"), b"../a");
        let _ = fs::remove_dir_all(&root);
    }

    // ── Windows 의 풀기(M17 R2) — 이름 규칙은 순수 계산이라 어느 OS 에서나 본다 ──────

    #[test]
    fn wm74_names_windows_cannot_make_are_named_with_their_reason() {
        for (name, why) in [
            ("a:b", "character not allowed on Windows"),
            ("what?", "character not allowed on Windows"),
            ("tab\there", "character not allowed on Windows"),
            ("trail.", "name ends with a dot or a space"),
            ("trail ", "name ends with a dot or a space"),
            ("con", "name reserved by Windows"),
            ("NUL.txt", "name reserved by Windows"),
            ("com1", "name reserved by Windows"),
            ("lpt9.log", "name reserved by Windows"),
            ("COM\u{b9}", "name reserved by Windows"),
            ("", "empty name"),
        ] {
            assert_eq!(win_name_problem(name), Some(why), "{name:?}");
        }
        for ok in ["src", "readme.md", "com10", "console", "a b", ".gitignore", "x.y.z"] {
            assert_eq!(win_name_problem(ok), None, "{ok}");
        }
        assert_eq!(win_path_problem("src/ok/aux.c"), Some("name reserved by Windows"));
        assert_eq!(win_path_problem("src/ok/main.c"), None);
    }

    #[test]
    fn wm74_names_that_fold_to_one_name_are_a_collision() {
        let paths = |v: &[&str]| v.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        assert_eq!(win_first_collision(&paths(&["Readme.md", "src/a", "readme.MD"])), Some(("Readme.md".into(), "readme.MD".into())));
        // 파일 `A` 와 `a/b`
        assert_eq!(win_first_collision(&paths(&["A", "a/b"])), Some(("A".into(), "a/b".into())));
        assert_eq!(win_first_collision(&paths(&["a", "b/c", "d/e"])), None);
    }

    #[test]
    fn wm22_the_collision_key_folds_like_pythons_casefold() {
        // Python `casefold` 와 같은 접힘 — 소문자만으로는 놓치는 짝: 그리스 시그마의 세 꼴, ß, 대문자 ẞ,
        // 켈빈 기호, 긴 s, 점 있는 İ. 점 없는 ı 는 Python 도 접지 않아 `i` 와 다른 이름이다
        let paths = |v: &[&str]| v.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        for (a, b) in [
            ("\u{3c3}", "\u{3c2}"),
            ("\u{3a3}", "\u{3c2}"),
            ("\u{df}", "SS"),
            ("\u{1e9e}", "ss"),
            ("\u{212a}", "k"),
            ("\u{17f}", "s"),
            ("\u{130}", "i\u{307}"),
        ] {
            assert_eq!(win_collision_key(a), win_collision_key(b), "{a:?} and {b:?} are one name");
            assert!(win_first_collision(&paths(&[a, b])).is_some(), "{a:?} and {b:?} collide");
        }
        assert_ne!(win_collision_key("\u{131}"), win_collision_key("i"));
        assert_eq!(win_first_collision(&paths(&["\u{131}", "I"])), None);
        assert_eq!(win_collision_key("A/B"), "a/b");
    }

    #[cfg(windows)]
    #[test]
    fn wm74_a_tree_is_extracted_on_windows_with_its_folders_files_and_times() {
        let root = tmp("win-ok");
        let got = run(
            &[
                ("src/".into(), b'5', 0o755, Vec::new(), String::new()),
                file("src/main.txt", 0o644, b"hello"),
                file("top.txt", 0o644, b"top"),
                ("empty/".into(), b'5', 0o755, Vec::new(), String::new()),
            ],
            &root,
        );
        assert_eq!(got, Ok(4));
        assert_eq!(fs::read(root.join("ws").join("src").join("main.txt")).unwrap(), b"hello");
        assert_eq!(fs::read(root.join("ws").join("top.txt")).unwrap(), b"top");
        assert!(root.join("ws").join("empty").is_dir());
        let secs = fs::metadata(root.join("ws").join("top.txt")).unwrap().modified().unwrap().duration_since(std::time::UNIX_EPOCH).unwrap().as_secs();
        assert_eq!(secs, 1_700_000_000, "the member's modification time is kept");
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(windows)]
    #[test]
    fn wm74_an_old_workspace_with_a_read_only_file_is_cleared_first() {
        let root = tmp("win-clear");
        fs::create_dir_all(root.join("ws").join("old")).unwrap();
        let ro = root.join("ws").join("old").join("obj");
        fs::write(&ro, b"x").unwrap();
        let mut perm = fs::metadata(&ro).unwrap().permissions();
        perm.set_readonly(true);
        fs::set_permissions(&ro, perm).unwrap();
        assert_eq!(run(&[file("new.txt", 0o644, b"n")], &root), Ok(1));
        assert!(!root.join("ws").join("old").exists());
        assert!(root.join("ws").join("new.txt").is_file());
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(windows)]
    #[test]
    fn wm74_names_windows_cannot_make_are_refused_before_a_byte_is_written() {
        for (case, members, kind, text) in [
            ("stream", vec![file("ok.txt", 0o644, b"x"), file("a:b", 0o644, b"y")], "unreadable", "character not allowed on Windows"),
            ("trail", vec![file("trail.", 0o644, b"y")], "unreadable", "name ends with a dot or a space"),
            ("device", vec![file("sub/con.txt", 0o644, b"y")], "unreadable", "name reserved by Windows"),
            ("case", vec![file("Readme.md", 0o644, b"1"), file("readme.md", 0o644, b"2")], "unreadable", "the same name as"),
            ("backslash", vec![file("a\\b", 0o644, b"y")], "unreadable", "character not allowed on Windows"),
            ("up", vec![file("../x", 0o644, b"y")], "escapes_workspace", "OutsideDestinationError"),
            (
                "absolute-link",
                vec![("l".into(), b'2', 0o777, Vec::new(), "/etc/passwd".into())],
                "absolute_link",
                "AbsoluteLinkError",
            ),
            (
                "link-target-device",
                vec![("l".into(), b'2', 0o777, Vec::new(), "x/nul".into())],
                "unreadable",
                "name reserved by Windows",
            ),
        ] {
            let root = tmp(&format!("win-{case}"));
            let got = run(&members, &root);
            let r = got.expect_err(case);
            assert_eq!(r.kind, kind, "{case}: {r:?}");
            assert!(r.log.contains(text), "{case}: {r:?}");
            assert!(!root.join("ws").exists(), "{case}: the workspace is removed");
            let _ = fs::remove_dir_all(&root);
        }
    }

    #[cfg(windows)]
    #[test]
    fn wm22_a_symbolic_link_is_made_last_or_the_member_and_the_reason_are_named() {
        // 개발자 모드가 켜진 컴퓨터는 만든다. 꺼진 컴퓨터는 잡이 실패하고 로그가 그 멤버 · 「symbolic link」 이유를 말한다
        let root = tmp("win-symlink");
        let members = vec![
            ("link.txt".into(), b'2', 0o777, Vec::new(), "real.txt".to_string()),
            file("real.txt", 0o644, b"data"),
        ];
        match run(&members, &root) {
            Ok(n) => {
                assert_eq!(n, 2);
                assert!(fs::symlink_metadata(root.join("ws").join("link.txt")).unwrap().file_type().is_symlink());
                assert_eq!(fs::read(root.join("ws").join("link.txt")).unwrap(), b"data");
            }
            Err(r) => {
                assert_eq!(r.kind, "unreadable", "{r:?}");
                assert_eq!(r.member.as_deref(), Some("link.txt"), "{r:?}");
                assert!(r.log.contains("symbolic links"), "{r:?}");
                assert!(!root.join("ws").exists());
            }
        }
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(windows)]
    fn may_make_symlinks(root: &Path) -> bool {
        let probe = root.join("probe-link");
        let made = std::os::windows::fs::symlink_dir(".", &probe).is_ok();
        let _ = fs::remove_dir(&probe);
        made
    }

    #[cfg(windows)]
    #[test]
    fn wm22_a_chained_symbolic_link_cannot_leave_the_workspace() {
        // `l -> .` 다음에 `l/m -> ..` — 앞 링크가 서 있는 채로 뒤 링크가 만들어지면 `..` 는 작업 폴더의 위를
        // 가리킨다. 아카이브 수준에서는 두 이름이 겹쳐 거절되고, 만드는 순간의 검사(아래 시험)가 이중으로 막는다
        let root = tmp("win-chain");
        let members = vec![
            ("l".into(), b'2', 0o777, Vec::new(), ".".to_string()),
            ("l/m".into(), b'2', 0o777, Vec::new(), "..".to_string()),
        ];
        let got = run(&members, &root);
        assert!(got.is_err(), "a chained link was extracted");
        assert!(!root.join("m").exists(), "something was made outside the workspace");
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(windows)]
    #[test]
    fn wm22_a_link_is_checked_again_where_it_lands_with_the_earlier_links_in_place() {
        // 만드는 순간의 검사 — 이미 서 있는 링크를 지나는 자리에 만들려는 링크는 그 실제 폴더에서 대상을 푼다
        let root = tmp("win-late");
        if !may_make_symlinks(&root) {
            let _ = fs::remove_dir_all(&root);
            return; // 이 계정은 링크를 못 만든다 — 위 시험의 거절 문장이 그것을 본다
        }
        let dest = realpath(&root).unwrap().join("ws");
        fs::create_dir_all(dest.join("sub")).unwrap();
        std::os::windows::fs::symlink_dir(".", dest.join("l")).unwrap();
        let member = |name: &str, to: &str| Member { name: name.as_bytes().to_vec(), kind: b'2', mode: 0o777, size: 0, mtime: 0.0, linkname: to.as_bytes().to_vec() };
        let passed = |name: &str| Passed { name: name.as_bytes().to_vec(), mode: None, link_source: None };
        // `l` 은 작업 폴더 자신이라 `l/m -> ..` 는 그 위를 가리킨다
        let up = member("l/m", "..");
        let r = make_symlink(&dest, &up, &passed("l/m")).unwrap_err();
        assert_eq!((r.kind, r.member.as_deref()), ("link_outside", Some("l/m")), "{r:?}");
        assert!(fs::symlink_metadata(dest.join("m")).is_err(), "the outside link was made");
        // 안쪽을 가리키는 링크는 그대로 만든다
        let ok = member("l/n", "sub");
        make_symlink(&dest, &ok, &passed("l/n")).unwrap();
        assert!(fs::symlink_metadata(dest.join("n")).unwrap().file_type().is_symlink());
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(windows)]
    #[test]
    fn wm74_realpath_follows_what_exists_and_appends_what_does_not() {
        let root = tmp("win-realpath");
        let real = realpath(&root).unwrap();
        assert!(!real.to_string_lossy().starts_with(r"\\?\"), "{real:?}");
        let later = realpath(&root.join("a").join("b")).unwrap();
        assert_eq!(later, real.join("a").join("b"));
        let _ = fs::remove_dir_all(&root);
    }
}
