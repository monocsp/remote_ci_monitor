//! tree 잡의 파일 캐시(M11 PR4, `docs/m11-workplan.md` §4.7) — Python `tree_cache.py` 의 짝.
//!
//! 워커는 잡의 manifest 를 받고 자기 캐시에 없는 파일(blob)만 서버에서 받는다. 캐시는
//! `<data_dir>/tree-cache/aa/<sha256>` 이고 표는 없다 — 파일이 정본이다(폴더 이름 `tree-cache` 는
//! 계약이다: M10 의 치우기가 이 이름을 지운다). 파이썬 워커와 같은 곳 · 같은 모양 · 같은 검증 · 같은
//! 바닥 · 같은 권한(폴더 0700 · 파일 0600)을 써서 구현을 바꿔도 캐시를 이어 쓴다. 순수 규칙
//! (`usable_limit` · `chunked` · `eviction_plan` · `idle_plan` · `stale_parts` · `checked_manifest`)은
//! 공용 벡터 `tests/vectors/worker/tree_cache.json` 이 잠근다 — 이 모듈의 시험이 40 사례를 모두 읽는다.
//!
//! 서버가 보낸 것은 모두 믿지 않는다. manifest 는 서버와 같은 규칙(`core/manifest.py`
//! `validate_manifest`)으로 다시 검증하고(경로 · 중복 · 파일이면서 디렉터리 · 링크 target), 링크 사슬이
//! 워크스페이스 밖으로 나가는지는 만들기 전에 가상으로, 만든 뒤에 실제 경로로 한 번 더 본다. tar 멤버는
//! 이름이 sha256 이고 크기가 manifest 가 말한 크기이며 내용의 sha256 이 이름과 같을 때만 캐시에 들인다.
//! 캐시에서 워크스페이스로 복사할 때도 sha256 을 다시 본다. 어긋나면 [`CacheError::Fallback`] 이고 워커는
//! 워크스페이스를 지우고 지금의 `GET …/tree` 로 전체를 받는다 — 잡은 캐시 때문에 실패하지 않는다.
//! 503(서버의 전송 자리가 찼다)은 0.5 · 1 · 2초 뒤 다시 묻고 그래도 안 되면 같은 되돌아가기다. 끊김(상태
//! 0)만은 되돌아가지 않고 그대로 올라간다(결정 259 — 서버와 끊긴 잡은 `lost`).
//!
//! 파이썬과 다른 곳(둘 다 같은 답이다):
//! - 서버의 manifest 에 압축을 청하지 않는다(평문으로 받는다).
//! - 8 GiB 가 넘는 blob 은 tar 머리에 담기지 않아(PAX 머리) 이 길을 쓰지 않고 `GET …/tree` 로 간다.

use std::collections::{BTreeMap, HashMap, HashSet, VecDeque};
use std::fs;
use std::io::{self, Read, Write};
#[cfg(unix)]
use std::os::unix::fs::{DirBuilderExt, MetadataExt, OpenOptionsExt, PermissionsExt};
use std::path::{Path, PathBuf};
use std::sync::atomic::{AtomicU64, Ordering};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use miniz_oxide::inflate::stream::{InflateState, inflate};
use miniz_oxide::{DataFormat, MZError, MZFlush, MZStatus};

use crate::client::{ClientError, WorkerClient};
use crate::collect::Sha256;
use crate::outbox::json::Value;

/// 워커 데이터 폴더 아래 캐시 폴더의 이름 — 계약이다(§4.8)
pub const TREE_CACHE_DIR: &str = "tree-cache";
/// 쓸 한도가 이보다 작으면 이 잡은 캐시를 건너뛴다(`TREE_CACHE_MIN_BYTES`)
pub const TREE_CACHE_MIN_BYTES: i128 = 64 * 1024 * 1024;
/// 서버의 `min_free_bytes` 기본값과 같다(F52)
pub const TREE_CACHE_MIN_FREE_BYTES: i128 = 10 * 1024 * 1024 * 1024;
pub const TREE_CACHE_MAX_IDLE_DAYS: f64 = 7.0;
pub const TREE_CACHE_PART_MAX_AGE_SECONDS: f64 = 3600.0;
pub const TREE_CACHE_SHRINK_TO: f64 = 0.9;
/// 서버 · Python 워커 · Rust 워커가 같은 값을 쓴다(공용 벡터 `chunks`)
pub const WORKER_BLOBS_PER_REQUEST: usize = 512;
/// 폴더 0700, 파일 0600 — 같은 머신의 다른 사용자가 소스를 읽지 못하게
pub const FILE_MODE: u32 = 0o600;
pub const DIR_MODE: u32 = 0o700;
/// 링크 사슬을 따라가는 횟수의 상한 — 넘으면 고리나 밖으로 나가는 사슬로 본다
pub const MAX_LINK_STEPS: usize = 40;
/// 서버의 전송 자리가 차서 503 일 때 같은 요청을 다시 하기까지 기다리는 초(다 합쳐 3.5초)
pub const BUSY_RETRY_SECONDS: [f64; 3] = [0.5, 1.0, 2.0];
const CHUNK: usize = 65536;
const MAX_MANIFEST_FILES: usize = 200_000;
const MAX_PATH_LEN: usize = 4096;
const BLOCK: usize = 512;

// ── 오류 ─────────────────────────────────────────────────────────────────────

/// 캐시 길 안에서 난 일(안쪽 오류). 맨 위의 [`TreeCache::materialize`] 가 [`CacheError`] 로 접는다
#[derive(Debug)]
pub enum Fail {
    /// 캐시 길을 버리고 `GET …/tree` 로 되돌아간다. 글은 워커 로그에 한 줄로 남는다
    Fallback(String),
    /// 어떤 OSError 든 같다 — 캐시 쓰기 · 읽기 · 사라진 파일 · 워크스페이스 쓰기 · 디스크 부족
    Io(io::Error),
    /// 서버 쪽 오류. 상태 0 은 끊김이고 503 은 다시 묻는다
    Client(ClientError),
}

impl From<io::Error> for Fail {
    fn from(e: io::Error) -> Fail {
        Fail::Io(e)
    }
}

impl From<ClientError> for Fail {
    fn from(e: ClientError) -> Fail {
        Fail::Client(e)
    }
}

fn fallback<T>(reason: &str) -> Result<T, Fail> {
    Err(Fail::Fallback(reason.to_string()))
}

/// 캐시 길의 끝. 되돌아가기 말고는 서버와 끊긴 것뿐이다
#[derive(Debug)]
pub enum CacheError {
    Fallback(String),
    /// 상태 0 — 부르는 쪽이 `snapshot_unreachable`(`lost`)로 닫는다
    Unreachable(ClientError),
}

/// Python `errno.errorcode` 의 이름(워커 로그용). 모르는 번호는 `OSError`
fn errno_name(e: &io::Error) -> &'static str {
    match e.raw_os_error() {
        Some(libc::ENOENT) => "ENOENT",
        Some(libc::ENOSPC) => "ENOSPC",
        Some(libc::EACCES) => "EACCES",
        Some(libc::EPERM) => "EPERM",
        Some(libc::EEXIST) => "EEXIST",
        Some(libc::ENOTDIR) => "ENOTDIR",
        Some(libc::EISDIR) => "EISDIR",
        Some(libc::EROFS) => "EROFS",
        Some(libc::EIO) => "EIO",
        Some(libc::ELOOP) => "ELOOP",
        Some(libc::EMFILE) => "EMFILE",
        Some(libc::ENAMETOOLONG) => "ENAMETOOLONG",
        #[cfg(unix)]
        Some(libc::EDQUOT) => "EDQUOT",
        _ => "OSError",
    }
}

// ── 순수 규칙(공용 벡터) ──────────────────────────────────────────────────────

/// 캐시 안의 상대 경로 `aa/<sha256>`
pub fn blob_relpath(sha: &str) -> String {
    format!("{}/{sha}", &sha[..2])
}

#[derive(Debug, Clone, Copy, PartialEq)]
pub enum Mode {
    Cache,
    Skip,
}

/// 이 잡에서 쓸 한도. 한도는 0 이상으로 자른 값이고, 64 MiB 보다 작으면 `Skip`(캐시 길을 건너뛰고
/// `GET …/tree`, 그래도 이 한도까지 캐시를 줄인다)
pub fn usable_limit(max_bytes: i128, cache_bytes: i128, free_bytes: i128) -> (Mode, i128) {
    let raw = max_bytes.min(cache_bytes + free_bytes - TREE_CACHE_MIN_FREE_BYTES);
    let mode = if raw >= TREE_CACHE_MIN_BYTES { Mode::Cache } else { Mode::Skip };
    (mode, raw.max(0))
}

/// 한 요청에 `size` 개까지로 나눈다. 순서를 지킨다
pub fn chunked<T: Clone>(items: &[T], size: usize) -> Vec<Vec<T>> {
    items.chunks(size).map(<[T]>::to_vec).collect()
}

fn by_time_then_name(a: &(f64, &str), b: &(f64, &str)) -> std::cmp::Ordering {
    a.0.partial_cmp(&b.0).unwrap_or(std::cmp::Ordering::Equal).then_with(|| a.1.cmp(b.1))
}

/// 합계가 한도를 넘으면 mtime 이 오래된 것부터(같으면 이름 순) 한도의 90% 이하가 될 때까지 지울 이름.
/// 한도 안이면 비어 있다. 항목은 (이름, 크기, mtime)
pub fn eviction_plan(entries: &[(String, i128, f64)], limit: i128) -> Vec<String> {
    let mut total: i128 = entries.iter().map(|e| e.1).sum();
    if total <= limit {
        return Vec::new();
    }
    let target = (limit as f64 * TREE_CACHE_SHRINK_TO) as i128;
    let mut oldest: Vec<&(String, i128, f64)> = entries.iter().collect();
    oldest.sort_by(|a, b| by_time_then_name(&(a.2, a.0.as_str()), &(b.2, b.0.as_str())));
    let mut out = Vec::new();
    for (name, size, _mtime) in oldest {
        if total <= target {
            break;
        }
        out.push(name.clone());
        total -= size;
    }
    out
}

fn older_than(entries: &[(String, f64)], now: f64, seconds: f64) -> Vec<String> {
    let mut old: Vec<(f64, &str)> =
        entries.iter().filter(|(_, mtime)| now - mtime > seconds).map(|(n, m)| (*m, n.as_str())).collect();
    old.sort_by(by_time_then_name);
    old.into_iter().map(|(_, n)| n.to_string()).collect()
}

/// mtime 이 7일보다 오래된(엄격히) 이름. 오래된 순
pub fn idle_plan(entries: &[(String, f64)], now: f64) -> Vec<String> {
    older_than(entries, now, TREE_CACHE_MAX_IDLE_DAYS * 86400.0)
}

/// mtime 이 1시간보다 오래된(엄격히) `.part`. 다른 프로세스가 지금 쓰는 것은 남긴다
pub fn stale_parts(entries: &[(String, f64)], now: f64) -> Vec<String> {
    older_than(entries, now, TREE_CACHE_PART_MAX_AGE_SECONDS)
}

// ── manifest(서버의 `core/manifest.py` 와 같은 규칙) ─────────────────────────

#[derive(Debug, Clone, PartialEq)]
pub struct MFile {
    pub path: String,
    /// 정규화한 모드 — 실행 비트가 있으면 0o755, 없으면 0o644
    pub mode: u32,
    pub size: u64,
    pub sha256: String,
}

#[derive(Debug, Clone, PartialEq)]
pub struct MLink {
    pub path: String,
    pub target: String,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Manifest {
    pub files: Vec<MFile>,
    pub links: Vec<MLink>,
}

fn is_sha(text: &str) -> bool {
    text.len() == 64 && text.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
}

fn check_path(path: Option<&Value>, what: &str) -> Result<String, String> {
    let Some(Value::Str(path)) = path else { return Err(format!("{what}: path must be a non-empty string")) };
    if path.is_empty() {
        return Err(format!("{what}: path must be a non-empty string"));
    }
    if path.chars().count() > MAX_PATH_LEN {
        return Err(format!("{what}: path longer than {MAX_PATH_LEN}"));
    }
    if path.contains(['\0', '\\']) {
        return Err(format!("{what}: path contains NUL or backslash"));
    }
    if path.starts_with('/') {
        return Err(format!("{what}: absolute path"));
    }
    let parts: Vec<&str> = path.split('/').collect();
    if parts.iter().any(|p| matches!(*p, "" | "." | "..")) {
        return Err(format!("{what}: path has empty, '.' or '..' components"));
    }
    if parts.contains(&".git") {
        return Err(format!("{what}: .git/ is never uploaded"));
    }
    Ok(path.clone())
}

/// Python `posixpath.normpath`
pub fn normpath(path: &str) -> String {
    if path.is_empty() {
        return ".".into();
    }
    let mut initial = usize::from(path.starts_with('/'));
    if path.starts_with("//") && !path.starts_with("///") {
        initial = 2;
    }
    let mut comps: Vec<&str> = Vec::new();
    for comp in path.split('/') {
        if comp.is_empty() || comp == "." {
            continue;
        }
        if comp != ".." || (initial == 0 && comps.is_empty()) || comps.last() == Some(&"..") {
            comps.push(comp);
        } else if !comps.is_empty() {
            comps.pop();
        }
    }
    let out = format!("{}{}", "/".repeat(initial), comps.join("/"));
    if out.is_empty() { ".".into() } else { out }
}

fn check_link_target(path: &str, target: Option<&Value>) -> Result<String, String> {
    let Some(Value::Str(target)) = target else { return Err(format!("link {path:?}: target must be a non-empty string")) };
    if target.is_empty() {
        return Err(format!("link {path:?}: target must be a non-empty string"));
    }
    if target.contains(['\0', '\\']) {
        return Err(format!("link {path:?}: target contains NUL or backslash"));
    }
    if target.starts_with('/') {
        return Err(format!("link {path:?}: absolute target"));
    }
    let dir = path.rsplit_once('/').map_or("", |(d, _)| d);
    let joined = if dir.is_empty() { target.clone() } else { format!("{dir}/{target}") };
    let resolved = normpath(&joined);
    if resolved == ".." || resolved.starts_with("../") || resolved.starts_with('/') {
        return Err(format!("link {path:?}: target escapes the workspace"));
    }
    Ok(target.clone())
}

/// 서버의 `validate_manifest(doc, max_bytes=1 << 62)` — 크기 상한은 서버가 이미 봤다
fn validate_manifest(doc: &Value) -> Result<Manifest, String> {
    if !doc.is_object() {
        return Err("manifest must be an object".into());
    }
    let empty = Value::Array(Vec::new());
    let (Value::Array(raw_files), Value::Array(raw_links)) =
        (doc.get("files").unwrap_or(&empty), doc.get("links").unwrap_or(&empty))
    else {
        return Err("manifest files and links must be arrays".into());
    };
    if raw_files.len() + raw_links.len() > MAX_MANIFEST_FILES {
        return Err(format!("manifest has more than {MAX_MANIFEST_FILES} entries"));
    }
    let mut seen: HashSet<String> = HashSet::new();
    let mut files = Vec::new();
    let mut total: i128 = 0;
    for (i, raw) in raw_files.iter().enumerate() {
        if !raw.is_object() {
            return Err(format!("file #{i}: must be an object"));
        }
        let path = check_path(raw.get("path"), &format!("file #{i}"))?;
        if !seen.insert(path.clone()) {
            return Err(format!("duplicate path: {path:?}"));
        }
        let size = match raw.get("size").and_then(Value::as_strict_int) {
            Some(n) if n >= 0 => n,
            _ => return Err(format!("file {path:?}: size must be a non-negative integer")),
        };
        let sha = match raw.get("sha256") {
            Some(Value::Str(s)) if is_sha(s) => s.clone(),
            _ => return Err(format!("file {path:?}: sha256 must be 64 lowercase hex characters")),
        };
        let mode = match raw.get("mode").and_then(Value::as_strict_int) {
            Some(n) if n >= 0 => n,
            _ => return Err(format!("file {path:?}: mode must be an integer")),
        };
        total += size;
        if total > 1 << 62 {
            return Err("snapshot is too large".into());
        }
        let mode = if mode & 0o111 != 0 { 0o755 } else { 0o644 };
        files.push(MFile { path, mode, size: size as u64, sha256: sha });
    }
    let mut links = Vec::new();
    for (i, raw) in raw_links.iter().enumerate() {
        if !raw.is_object() {
            return Err(format!("link #{i}: must be an object"));
        }
        let path = check_path(raw.get("path"), &format!("link #{i}"))?;
        if !seen.insert(path.clone()) {
            return Err(format!("duplicate path: {path:?}"));
        }
        let target = check_link_target(&path, raw.get("target"))?;
        links.push(MLink { path, target });
    }
    check_tree_shape(&seen)?;
    Ok(Manifest { files, links })
}

/// 어떤 경로가 파일이면서 다른 경로의 디렉터리일 수는 없다
fn check_tree_shape(paths: &HashSet<String>) -> Result<(), String> {
    let mut dirs: HashSet<String> = HashSet::new();
    for p in paths {
        let parts: Vec<&str> = p.split('/').collect();
        for n in 1..parts.len() {
            dirs.insert(parts[..n].join("/"));
        }
    }
    match dirs.iter().filter(|d| paths.contains(*d)).min() {
        Some(clash) => Err(format!("path is both a file and a directory: {clash:?}")),
        None => Ok(()),
    }
}

/// 링크 사슬이 워크스페이스 밖으로 나가는가 — 가상 판정(디스크를 보지 않는다). `d/l -> ..` 다음의
/// `e -> d/l/..` 는 글자로는 안이지만 링크를 따라가면 밖이다(F41). 고리와 너무 긴 사슬도 밖으로 본다
pub fn links_escape(manifest: &Manifest) -> bool {
    let links: HashMap<&str, &str> = manifest.links.iter().map(|l| (l.path.as_str(), l.target.as_str())).collect();
    manifest.links.iter().any(|l| escapes(&links, &l.path, &l.target))
}

fn escapes(links: &HashMap<&str, &str>, path: &str, target: &str) -> bool {
    let mut here: Vec<&str> = path.split('/').collect();
    here.pop(); // 링크가 사는 디렉터리
    let mut rest: VecDeque<&str> = target.split('/').collect();
    let mut steps = 0;
    while let Some(part) = rest.pop_front() {
        if part.is_empty() || part == "." {
            continue;
        }
        if part == ".." {
            if here.pop().is_none() {
                return true;
            }
            continue;
        }
        here.push(part);
        if let Some(hop) = links.get(here.join("/").as_str()) {
            steps += 1;
            if steps > MAX_LINK_STEPS {
                return true;
            }
            here.pop(); // 링크 자리를 그 target 으로 바꿔 이어서 푼다
            let mut next: VecDeque<&str> = hop.split('/').collect();
            next.extend(rest);
            rest = next;
        }
    }
    false
}

/// 서버가 준 manifest 를 믿지 않고 다시 검증한다. 틀리면 `Fallback`
pub fn checked_manifest(doc: &Value) -> Result<Manifest, Fail> {
    let manifest = match validate_manifest(doc) {
        Ok(m) => m,
        Err(e) => return Err(Fail::Fallback(format!("manifest refused ({e})"))),
    };
    if links_escape(&manifest) {
        return fallback("a link points outside the workspace");
    }
    for link in &manifest.links {
        // tar 길(`tarfile` 데이터 필터)은 `./a/f` · `a/b/` · `a/b/../f` 를 정리해서 쓴다. 캐시 길이 글자를
        // 그대로 두면 같은 잡이 길에 따라 다른 나무를 보므로, 정리되지 않은 링크가 하나라도 있으면
        // 지금까지 하던 대로 tar 로 간다
        if normpath(&link.target) != link.target {
            return fallback("a link target is not in normal form");
        }
    }
    Ok(manifest)
}

/// 공용 벡터의 판정: `ok`(캐시 길) 또는 `fallback`(되돌아가기)
pub fn manifest_verdict(doc: &Value) -> &'static str {
    if checked_manifest(doc).is_ok() { "ok" } else { "fallback" }
}

enum OpKind {
    Mkdir,
    Copy,
    Symlink,
}

struct Op {
    kind: OpKind,
    path: String,
    sha: String,
    mode: u32,
    target: String,
}

/// 자재화 순서: 부모 디렉터리(얕은 것부터, 중복 없이) → 파일 복사 → 링크(`assemble_plan`)
fn assemble_plan(m: &Manifest) -> Vec<Op> {
    let mut dirs: Vec<String> = Vec::new();
    let mut seen: HashSet<String> = HashSet::new();
    for p in m.files.iter().map(|f| f.path.as_str()).chain(m.links.iter().map(|l| l.path.as_str())) {
        let parts: Vec<&str> = p.split('/').collect();
        for n in 1..parts.len() {
            let d = parts[..n].join("/");
            if seen.insert(d.clone()) {
                dirs.push(d);
            }
        }
    }
    dirs.sort_by(|a, b| a.matches('/').count().cmp(&b.matches('/').count()).then_with(|| a.cmp(b)));
    let mut ops: Vec<Op> = Vec::new();
    for d in dirs {
        ops.push(Op { kind: OpKind::Mkdir, path: d, sha: String::new(), mode: 0, target: String::new() });
    }
    for f in &m.files {
        ops.push(Op { kind: OpKind::Copy, path: f.path.clone(), sha: f.sha256.clone(), mode: f.mode, target: String::new() });
    }
    for l in &m.links {
        ops.push(Op { kind: OpKind::Symlink, path: l.path.clone(), sha: String::new(), mode: 0, target: l.target.clone() });
    }
    ops
}

// ── gzip · tar 읽기(서버의 `…/blobs` 답) ─────────────────────────────────────

fn bad(msg: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, msg.to_string())
}

fn eof() -> io::Error {
    io::Error::new(io::ErrorKind::UnexpectedEof, "the archive ended early")
}

#[derive(PartialEq)]
enum Phase {
    Header,
    Body,
    Done,
}

/// gzip 한 멤버를 흘려 읽는다(서버는 `tarfile.open(path, "w:gz")` 하나를 쓴다). 꼬리(CRC)는 보지 않는다 —
/// 내용은 sha256 이 · 길이는 `Content-Length` 와 manifest 크기가 지킨다. 허용 목록의 `miniz_oxide` 를 쓴다
struct Gunzip {
    src: Box<dyn Read>,
    buf: Vec<u8>,
    pos: usize,
    len: usize,
    src_eof: bool,
    state: Box<InflateState>,
    phase: Phase,
}

impl Gunzip {
    fn new(src: Box<dyn Read>) -> Gunzip {
        Gunzip {
            src,
            buf: vec![0; CHUNK],
            pos: 0,
            len: 0,
            src_eof: false,
            state: InflateState::new_boxed(DataFormat::Raw),
            phase: Phase::Header,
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

    fn need(&mut self) -> io::Result<u8> {
        if !self.fill()? {
            return Err(eof());
        }
        let b = self.buf[self.pos];
        self.pos += 1;
        Ok(b)
    }

    fn header(&mut self) -> io::Result<()> {
        if self.need()? != 0x1f || self.need()? != 0x8b || self.need()? != 8 {
            return Err(bad("not a gzip stream"));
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
        Ok(())
    }
}

impl Read for Gunzip {
    fn read(&mut self, out: &mut [u8]) -> io::Result<usize> {
        if out.is_empty() {
            return Ok(0);
        }
        loop {
            match self.phase {
                Phase::Done => return Ok(0),
                Phase::Header => {
                    self.header()?;
                    self.phase = Phase::Body;
                    continue;
                }
                Phase::Body => {}
            }
            let more = self.fill()?;
            let r = inflate(&mut self.state, &self.buf[self.pos..self.len], out, MZFlush::None);
            self.pos += r.bytes_consumed;
            let written = r.bytes_written;
            match r.status {
                Ok(MZStatus::StreamEnd) => {
                    self.phase = Phase::Done;
                    return Ok(written);
                }
                Ok(_) => {
                    if written > 0 {
                        return Ok(written);
                    }
                    if !more {
                        return Err(eof());
                    }
                }
                Err(MZError::Buf) => {
                    if written > 0 {
                        return Ok(written);
                    }
                    if !more {
                        return Err(eof());
                    }
                    if r.bytes_consumed == 0 && self.pos < self.len {
                        return Err(bad("broken deflate stream"));
                    }
                }
                Err(_) => return Err(bad("broken deflate stream")),
            }
        }
    }
}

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

fn nts(field: &[u8]) -> &[u8] {
    let end = field.iter().position(|b| *b == 0).unwrap_or(field.len());
    &field[..end]
}

/// 8진 글자(NUL · 공백 끝) 또는 GNU base-256
fn nti(field: &[u8]) -> Option<u64> {
    if field.first().is_some_and(|b| *b & 0x80 != 0) {
        if field[0] != 0x80 {
            return None; // 음수 · 이 길이에 맞지 않는 값
        }
        let mut n: u64 = 0;
        for b in &field[1..] {
            n = n.checked_mul(256)?.checked_add(u64::from(*b))?;
        }
        return Some(n);
    }
    let text = std::str::from_utf8(nts(field)).ok()?.trim();
    if text.is_empty() {
        return Some(0);
    }
    u64::from_str_radix(text, 8).ok()
}

fn checksum_ok(block: &[u8; BLOCK]) -> bool {
    let Some(want) = nti(&block[148..156]) else { return false };
    let sum: u64 = block
        .iter()
        .enumerate()
        .map(|(i, b)| if (148..156).contains(&i) { u64::from(b' ') } else { u64::from(*b) })
        .sum();
    want == sum
}

// ── 캐시 ─────────────────────────────────────────────────────────────────────

/// 서버에 하는 말 둘. 시험은 가짜로 바꿔 끼운다
pub trait Source {
    /// `GET …/manifest` — JSON 문서 그대로
    fn manifest(&self, job_id: u64) -> Result<Value, Fail>;
    /// `POST …/blobs` — tar.gz 를 흘려 읽는 입. `bound` 를 넘게 보내는 서버는 502 이다
    fn blobs(&self, job_id: u64, hashes: &[String], bound: u64) -> Result<Box<dyn Read>, Fail>;
}

/// 진짜 서버. blob 답은 잡 폴더의 임시 파일에 받아 열고 곧바로 지운다(열린 파일은 끝까지 읽힌다)
pub struct HttpSource<'a> {
    pub client: &'a WorkerClient,
    pub data_dir: &'a Path,
}

static TAG: AtomicU64 = AtomicU64::new(1);

thread_local! {
    static THREAD_TAG: u64 = TAG.fetch_add(1, Ordering::Relaxed);
}

/// 스레드마다 다른 수 — `.part` 이름이 쓰는 쪽마다 다르게(Python 의 `threading.get_ident()`)
fn thread_tag() -> u64 {
    THREAD_TAG.with(|t| *t)
}

impl Source for HttpSource<'_> {
    fn manifest(&self, job_id: u64) -> Result<Value, Fail> {
        Ok(self.client.manifest(job_id)?)
    }

    fn blobs(&self, job_id: u64, hashes: &[String], bound: u64) -> Result<Box<dyn Read>, Fail> {
        let dest = self
            .data_dir
            .join("jobs")
            .join(job_id.to_string())
            .join(format!(".worker-blobs.{}.{}.tar.gz.part", std::process::id(), thread_tag()));
        self.client.blobs(job_id, hashes, &dest, bound)?;
        let opened = fs::File::open(&dest);
        let _ = fs::remove_file(&dest);
        Ok(Box::new(opened?))
    }
}

type Blob = (String, i128, f64);

/// `<data_dir>/tree-cache/` 하나. 같은 프로세스의 레인끼리는 잠금 하나로 지우기와 이름 바꾸기가 겹치지
/// 않게 하고, 다른 프로세스와는 잠그지 않는다(F44 — 열린 파일은 지워져도 연 쪽이 끝까지 읽고, 열기
/// 전에 사라지면 `ENOENT` 라서 되돌아간다)
///
/// `now` · `disk_free` · `hook` · `wait` 는 시험이 주입한다. `hook(event, sha)` 의 event 는 `missing`
/// (캐시에 없어 받으려는 blob) · `write`(캐시에 쓰기 시작) · `part_written`(다 써서 검증했고 이름을
/// 바꾸기 직전) · `copy`(캐시에서 복사하려고 열기 직전)다
pub struct TreeCache {
    data_dir: PathBuf,
    pub root: PathBuf,
    pub max_bytes: u64,
    now: Box<dyn Fn() -> f64 + Send + Sync>,
    disk_free: Option<Box<dyn Fn() -> io::Result<i128> + Send + Sync>>,
    hook: Option<Box<dyn Fn(&str, &str) + Send + Sync>>,
    wait: Box<dyn Fn(f64) + Send + Sync>,
    lock: Mutex<()>,
}

fn epoch_now() -> f64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs_f64()).unwrap_or(0.0)
}

#[cfg(unix)]
fn mtime_of(m: &fs::Metadata) -> f64 {
    m.mtime() as f64 + m.mtime_nsec() as f64 / 1e9
}

#[cfg(windows)]
fn mtime_of(m: &fs::Metadata) -> f64 {
    m.modified().ok().and_then(|t| t.duration_since(UNIX_EPOCH).ok()).map_or(0.0, |d| d.as_secs_f64())
}

impl TreeCache {
    pub fn new(data_dir: &Path, max_bytes: u64) -> TreeCache {
        TreeCache {
            data_dir: data_dir.to_path_buf(),
            root: data_dir.join(TREE_CACHE_DIR),
            max_bytes,
            now: Box::new(epoch_now),
            disk_free: None,
            hook: None,
            wait: Box::new(|s| std::thread::sleep(Duration::from_secs_f64(s))),
            lock: Mutex::new(()),
        }
    }

    pub fn with_now(mut self, now: impl Fn() -> f64 + Send + Sync + 'static) -> TreeCache {
        self.now = Box::new(now);
        self
    }

    pub fn with_disk_free(mut self, free: impl Fn() -> io::Result<i128> + Send + Sync + 'static) -> TreeCache {
        self.disk_free = Some(Box::new(free));
        self
    }

    pub fn with_hook(mut self, hook: impl Fn(&str, &str) + Send + Sync + 'static) -> TreeCache {
        self.hook = Some(Box::new(hook));
        self
    }

    pub fn with_wait(mut self, wait: impl Fn(f64) + Send + Sync + 'static) -> TreeCache {
        self.wait = Box::new(wait);
        self
    }

    // ── 자리 ──

    pub fn blob_path(&self, sha: &str) -> PathBuf {
        self.root.join(blob_relpath(sha))
    }

    fn free(&self) -> io::Result<i128> {
        if let Some(f) = &self.disk_free {
            return f();
        }
        crate::host::disk_usage(&self.data_dir)
            .and_then(|v| v.get("free_bytes").and_then(Value::as_strict_int))
            .ok_or_else(|| io::Error::other("cannot read the free disk space"))
    }

    fn note(&self, event: &str, sha: &str) {
        if let Some(h) = &self.hook {
            h(event, sha);
        }
    }

    fn guard(&self) -> std::sync::MutexGuard<'_, ()> {
        self.lock.lock().unwrap_or_else(|e| e.into_inner())
    }

    /// 비공개 폴더를 만든다(이미 있으면 접근 목록만 맞춘다). 링크면 따라가지 않고 되돌아간다. 파일이면 OSError
    #[cfg(windows)]
    fn private_dir(&self, path: &Path) -> Result<(), Fail> {
        if fs::symlink_metadata(path).is_ok_and(|m| m.file_type().is_symlink()) {
            return fallback("the cache folder is a link");
        }
        match crate::os::create_private_dir(path, false) {
            Ok(()) => {}
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => {
                if !path.is_dir() {
                    return Err(e.into());
                }
            }
            Err(e) => return Err(e.into()),
        }
        if crate::os::private_problem(path).is_some() {
            crate::os::make_private(path, true)?;
        }
        Ok(())
    }

    /// 0700 인 폴더를 만든다(이미 있으면 모드만 맞춘다). 링크면 따라가지 않고 되돌아간다. 파일이면 OSError
    #[cfg(unix)]
    fn private_dir(&self, path: &Path) -> Result<(), Fail> {
        if fs::symlink_metadata(path).is_ok_and(|m| m.file_type().is_symlink()) {
            // 링크를 따라가 다른 폴더의 권한을 바꾸지 않는다(캐시는 이 폴더 자신이어야 한다)
            return fallback("the cache folder is a link");
        }
        match fs::DirBuilder::new().mode(DIR_MODE).create(path) {
            Ok(()) => {}
            Err(e) if e.kind() == io::ErrorKind::AlreadyExists => {
                if !path.is_dir() {
                    return Err(e.into());
                }
            }
            Err(e) => return Err(e.into()),
        }
        if fs::metadata(path)?.mode() & 0o777 != DIR_MODE {
            fs::set_permissions(path, fs::Permissions::from_mode(DIR_MODE))?;
        }
        Ok(())
    }

    /// (blob 의 (이름, 크기, mtime), `.part` 의 (상대 경로, mtime)). 폴더가 없으면 비었다
    fn scan(&self) -> io::Result<(Vec<Blob>, Vec<(String, f64)>)> {
        let mut blobs = Vec::new();
        let mut parts = Vec::new();
        let shards = match fs::read_dir(&self.root) {
            Ok(it) => it,
            Err(e) if e.kind() == io::ErrorKind::NotFound => return Ok((blobs, parts)),
            Err(e) => return Err(e),
        };
        for shard in shards {
            let shard = shard?;
            if !shard.file_type().is_ok_and(|t| t.is_dir()) {
                continue; // 링크 · 파일은 건너뛴다(따라가지 않는다)
            }
            let shard_name = shard.file_name().to_string_lossy().into_owned();
            let entries = match fs::read_dir(shard.path()) {
                Ok(it) => it,
                Err(e) if e.kind() == io::ErrorKind::NotFound => continue,
                Err(e) => return Err(e),
            };
            for entry in entries {
                let Ok(entry) = entry else { continue };
                if !entry.file_type().is_ok_and(|t| t.is_file()) {
                    continue;
                }
                let Ok(md) = entry.metadata() else { continue }; // 다른 레인이 방금 지웠다
                let name = entry.file_name().to_string_lossy().into_owned();
                if name.ends_with(".part") {
                    parts.push((format!("{shard_name}/{name}"), mtime_of(&md)));
                } else if is_sha(&name) && name.starts_with(&shard_name) {
                    blobs.push((name, i128::from(md.len()), mtime_of(&md)));
                }
            }
        }
        Ok((blobs, parts))
    }

    /// 그 자리에 있는 것을 치운다 — 폴더면 통째로(링크는 따라가지 않는다). 없으면 그대로
    fn clear(path: &Path) -> io::Result<()> {
        match fs::symlink_metadata(path) {
            Ok(m) if m.is_dir() => fs::remove_dir_all(path),
            Ok(_) => fs::remove_file(path),
            Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(()),
            Err(e) => Err(e),
        }
    }

    /// `tree-cache/aa` 가 링크(또는 폴더가 아닌 것)면 따라가지 않는다 — 링크 너머의 파일이 blob 으로
    /// 읽히거나 지워지지 않게 되돌아간다. 아직 없으면 괜찮다(쓸 때 만든다)
    fn shard_not_link(&self, sha: &str) -> Result<(), Fail> {
        match fs::symlink_metadata(self.root.join(&sha[..2])) {
            Ok(m) if !m.is_dir() => fallback("a cache shard folder is a link"),
            Ok(_) => Ok(()),
            Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(()),
            Err(e) => Err(e.into()),
        }
    }

    fn unlink_blob(&self, sha: &str) -> Result<(), Fail> {
        self.shard_not_link(sha)?;
        Ok(Self::clear(&self.blob_path(sha))?)
    }

    /// 그 blob 이 보통 파일로 있나. 있는 것이 FIFO · 링크 · 폴더 · 장치면 치우고 없다고 답한다 — 캐시
    /// 폴더에 쓸 수 있는 누구(잡 자신 포함)든 자리를 막아 레인을 세울 수 없게
    fn present(&self, sha: &str) -> Result<bool, Fail> {
        self.shard_not_link(sha)?;
        let path = self.blob_path(sha);
        match fs::symlink_metadata(&path) {
            Ok(m) if m.file_type().is_file() => Ok(true),
            Ok(_) => {
                Self::clear(&path)?;
                Ok(false)
            }
            Err(e) if e.kind() == io::ErrorKind::NotFound => Ok(false),
            Err(e) => Err(e.into()),
        }
    }

    /// 503(서버의 전송 자리가 찼다)이면 짧게 기다렸다 같은 요청을 다시 한다. 끝내 안 되면 그 503 을
    /// 올리고, 부르는 쪽이 `GET …/tree` 로 간다
    fn retry_busy<T>(&self, mut call: impl FnMut() -> Result<T, Fail>) -> Result<T, Fail> {
        let delays = BUSY_RETRY_SECONDS.iter().map(|d| Some(*d)).chain(std::iter::once(None));
        for delay in delays {
            match call() {
                Err(Fail::Client(e)) if e.status == 503 => match delay {
                    Some(d) => (self.wait)(d),
                    None => return Err(Fail::Client(e)),
                },
                other => return other,
            }
        }
        unreachable!("the last delay is None, which returns")
    }

    // ── 시작 · 한도 ──

    /// 워커가 시작할 때: 1시간보다 오래된 `.part` 와 7일 넘게 안 쓴 blob 을 지운다
    pub fn startup(&self) {
        let _ = self.sweep();
    }

    fn sweep(&self) -> Result<(), Fail> {
        let _g = self.guard();
        let (blobs, parts) = self.scan()?;
        let now = (self.now)();
        for rel in stale_parts(&parts, now) {
            match fs::remove_file(self.root.join(rel)) {
                Err(e) if e.kind() != io::ErrorKind::NotFound => return Err(e.into()),
                _ => {}
            }
        }
        let idle: Vec<(String, f64)> = blobs.iter().map(|b| (b.0.clone(), b.2)).collect();
        for sha in idle_plan(&idle, now) {
            self.unlink_blob(&sha)?;
        }
        Ok(())
    }

    /// 이 잡에서 쓸 한도. 캐시 길을 쓰면 그 한도, 건너뛰면 `None`(캐시는 그 한도까지 줄여 둔다). 캐시
    /// 폴더나 디스크 여유를 읽지 못하면 `None` 이다 — 모르면 캐시를 쓰지 않는다
    pub fn plan(&self) -> Option<i128> {
        let (blobs, _parts) = self.scan().ok()?;
        let free = self.free().ok()?;
        let cache: i128 = blobs.iter().map(|b| b.1).sum();
        let (mode, limit) = usable_limit(i128::from(self.max_bytes), cache, free);
        match mode {
            Mode::Skip => {
                self.settle(limit);
                None
            }
            Mode::Cache => Some(limit),
        }
    }

    /// 자재화가 끝날 때마다: 7일 넘게 안 쓴 blob 을 지우고 합계가 `limit` 을 넘으면 오래된 것부터
    /// `limit` 의 90% 로 줄인다. 지우지 못해도 잡은 그대로다
    pub fn settle(&self, limit: i128) {
        let _ = self.settle_inner(limit);
    }

    fn settle_inner(&self, limit: i128) -> Result<(), Fail> {
        let _g = self.guard();
        let (blobs, _parts) = self.scan()?;
        let idle_in: Vec<(String, f64)> = blobs.iter().map(|b| (b.0.clone(), b.2)).collect();
        let idle: HashSet<String> = idle_plan(&idle_in, (self.now)()).into_iter().collect();
        for sha in &idle {
            self.unlink_blob(sha)?;
        }
        let keep: Vec<Blob> = blobs.into_iter().filter(|b| !idle.contains(&b.0)).collect();
        for sha in eviction_plan(&keep, limit) {
            self.unlink_blob(&sha)?;
        }
        Ok(())
    }

    // ── 자재화 ──

    /// manifest → 검증 → 모자란 blob 받기 → 워크스페이스 만들기. 되돌아가야 하면 워크스페이스를 지우고
    /// `Fallback`(503 도 다시 물은 뒤에 이것이다). 끊김(상태 0)은 `Unreachable` 이다. 끝나면(실패해도)
    /// 한도를 본다
    pub fn materialize(&self, src: &dyn Source, job_id: u64, workspace: &Path, limit: i128) -> Result<(), CacheError> {
        let out = match self.run(src, job_id, workspace, limit) {
            Ok(()) => Ok(()),
            Err(e) => {
                let _ = fs::remove_dir_all(workspace);
                Err(match e {
                    Fail::Fallback(reason) => CacheError::Fallback(reason),
                    // 끊김은 되돌아가기보다 먼저 본다(lost, 결정 259)
                    Fail::Client(c) if c.status == 0 => CacheError::Unreachable(c),
                    // 503 은 이 두 길의 전송 자리가 찼다는 뜻이다 — 짧게 다시 물은 뒤에도 안 풀리면 tar
                    Fail::Client(c) => CacheError::Fallback(format!("the server answered {}", c.status)),
                    Fail::Io(e) => CacheError::Fallback(format!("{} in the cache path", errno_name(&e))),
                })
            }
        };
        self.settle(limit);
        out
    }

    fn run(&self, src: &dyn Source, job_id: u64, workspace: &Path, limit: i128) -> Result<(), Fail> {
        let doc = self.retry_busy(|| src.manifest(job_id))?;
        let manifest = checked_manifest(&doc)?;
        let mut declared: BTreeMap<String, u64> = BTreeMap::new();
        for f in &manifest.files {
            if *declared.entry(f.sha256.clone()).or_insert(f.size) != f.size {
                return fallback("the manifest gives two sizes for one blob");
            }
        }
        fs::create_dir_all(&self.data_dir)?;
        self.private_dir(&self.root)?;
        let mut missing: Vec<String> = Vec::new();
        for sha in declared.keys() {
            if !self.present(sha)? {
                self.note("missing", sha);
                missing.push(sha.clone());
            }
        }
        let need: i128 = missing.iter().map(|s| i128::from(declared[s])).sum();
        if need > limit {
            // 서버가 말한 크기를 믿지 않는다 — 쓸 한도(바닥을 뺀 값)보다 많이 쓰게 하지 않는다
            return fallback("the missing blobs do not fit in the usable cache limit");
        }
        for part in chunked(&missing, WORKER_BLOBS_PER_REQUEST) {
            self.fetch(src, job_id, &part, &declared)?;
        }
        self.assemble(src, job_id, &manifest, workspace, &declared)
    }

    /// `POST …/blobs` 한 번. 멤버는 이름이 요청한 해시이고 크기가 manifest 의 크기여야 한다
    fn fetch(&self, src: &dyn Source, job_id: u64, hashes: &[String], declared: &BTreeMap<String, u64>) -> Result<(), Fail> {
        let want: HashSet<&str> = hashes.iter().map(String::as_str).collect();
        // 서버가 말한 `Content-Length` 도 믿지 않는다 — manifest 가 말한 내용 크기의 두 배에 멤버마다
        // 머리와 끝 블록의 몫을 더한 값까지만 읽는다(압축으로 줄어들 뿐 늘지 않는다)
        let bound = 2 * hashes.iter().map(|h| declared[h]).sum::<u64>() + 2048 * hashes.len() as u64 + 65536;
        let stream = self.retry_busy(|| src.blobs(job_id, hashes, bound))?;
        let got = self.read_archive(stream, &want, declared)?;
        if got.len() != want.len() {
            return fallback("the answer leaves out a blob that was asked for");
        }
        Ok(())
    }

    fn read_archive(&self, stream: Box<dyn Read>, want: &HashSet<&str>, declared: &BTreeMap<String, u64>) -> Result<HashSet<String>, Fail> {
        let unreadable = |e: &io::Error| Fail::Fallback(format!("the blob answer is not a readable archive ({:?})", e.kind()));
        let mut gz = Gunzip::new(stream);
        let mut got: HashSet<String> = HashSet::new();
        loop {
            let mut block = [0u8; BLOCK];
            let n = read_full(&mut gz, &mut block).map_err(|e| unreadable(&e))?;
            if n == 0 || block.iter().all(|b| *b == 0) {
                break; // 끝
            }
            if n < BLOCK || !checksum_ok(&block) {
                return fallback("the blob answer is not a readable archive");
            }
            let kind = block[156];
            let mut name = nts(&block[0..100]).to_vec();
            if &block[257..262] == b"ustar" {
                let prefix = nts(&block[345..500]);
                if !prefix.is_empty() {
                    let mut full = prefix.to_vec();
                    full.push(b'/');
                    full.extend_from_slice(&name);
                    name = full;
                }
            }
            let name = String::from_utf8(name).unwrap_or_default();
            if !matches!(kind, b'0' | 0) || !want.contains(name.as_str()) || got.contains(&name) {
                return fallback("the answer holds a member that was not asked for");
            }
            let Some(size) = nti(&block[124..136]) else { return fallback("the blob answer is not a readable archive") };
            if size != declared[&name] {
                return fallback("a blob is not the size the manifest says");
            }
            self.store(&name, &mut (&mut gz).take(size), size)?;
            let pad = (BLOCK as u64 - size % BLOCK as u64) % BLOCK as u64;
            let mut skip = vec![0u8; pad as usize];
            if read_full(&mut gz, &mut skip).map_err(|e| unreadable(&e))? < skip.len() {
                return fallback("the blob answer is not a readable archive");
            }
            got.insert(name);
        }
        Ok(got)
    }

    /// 한 blob 을 `.part` 에 쓰면서 sha256 을 계산해 맞으면 이름을 바꾼다. 다르면 버린다
    fn store(&self, sha: &str, src: &mut dyn Read, size: u64) -> Result<(), Fail> {
        self.note("write", sha);
        let dest = self.blob_path(sha);
        let dir = dest.parent().unwrap_or(&self.root).to_path_buf();
        self.private_dir(&dir)?;
        // 쓰는 쪽마다 다르다 — 레인 · 프로세스가 같은 blob 을 동시에 받아도 서로 덮지 않는다
        let part = dir.join(format!(".{sha}.{}.{}.part", std::process::id(), thread_tag()));
        #[cfg(unix)]
        let out = fs::OpenOptions::new().write(true).create_new(true).custom_flags(libc::O_NOFOLLOW).mode(FILE_MODE).open(&part)?;
        #[cfg(windows)]
        let out = crate::os::open_private(
            &part,
            &crate::os::PrivateOpen { write: true, create_new: true, nofollow: true, mode: FILE_MODE, ..crate::os::PrivateOpen::default() },
        )?;
        let done = self.fill_part(out, sha, src, size, &part, &dest);
        if done.is_err() {
            let _ = fs::remove_file(&part);
        }
        done
    }

    fn fill_part(&self, mut out: fs::File, sha: &str, src: &mut dyn Read, size: u64, part: &Path, dest: &Path) -> Result<(), Fail> {
        #[cfg(unix)]
        out.set_permissions(fs::Permissions::from_mode(FILE_MODE))?;
        let mut digest = Sha256::default();
        let mut written: u64 = 0;
        let mut buf = vec![0u8; CHUNK];
        loop {
            let n = loop {
                match src.read(&mut buf) {
                    Ok(n) => break n,
                    Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                    Err(e) => return Err(Fail::Io(e)),
                }
            };
            if n == 0 {
                break;
            }
            written += n as u64;
            if written > size {
                return fallback("a blob is longer than the manifest says");
            }
            digest.update(&buf[..n]);
            out.write_all(&buf[..n])?;
        }
        drop(out);
        if written != size || digest.hexdigest() != sha {
            return fallback("a blob's content is not its hash");
        }
        self.note("part_written", sha);
        let _g = self.guard();
        if self.present(sha)? {
            let _ = fs::remove_file(part); // 다른 레인이 먼저 놓았다 — 내용은 같다
        } else {
            fs::rename(part, dest)?; // 보통 파일이 아닌 것이 있었다면 `present` 가 치웠다
        }
        Ok(())
    }

    /// `assemble_plan` 의 순서로: 디렉터리, 파일(캐시에서 복사하며 sha256), 링크. 하드링크는 쓰지 않는다 —
    /// 잡이 파일을 고치면 캐시가 깨진다
    fn assemble(&self, src: &dyn Source, job_id: u64, manifest: &Manifest, workspace: &Path, declared: &BTreeMap<String, u64>) -> Result<(), Fail> {
        if workspace.exists() {
            fs::remove_dir_all(workspace)?;
        }
        fs::create_dir_all(workspace)?;
        for op in assemble_plan(manifest) {
            let target = workspace.join(&op.path);
            match op.kind {
                OpKind::Mkdir => match fs::create_dir(&target) {
                    Err(e) if e.kind() == io::ErrorKind::AlreadyExists && target.is_dir() => {}
                    other => other?,
                },
                OpKind::Copy => self.copy(src, job_id, &op.sha, op.mode, &target, declared)?,
                #[cfg(unix)]
                OpKind::Symlink => std::os::unix::fs::symlink(&op.target, &target)?,
                // Python `Path.symlink_to` 와 같다 — 파일용 링크이고, 권한이 없으면(1314) 어떤 OSError 든 같은 길로
                // 캐시를 버리고 tar 로 되돌아간다(그 길이 멤버 이름과 이유를 말한다)
                #[cfg(windows)]
                OpKind::Symlink => std::os::windows::fs::symlink_file(op.target.replace('/', "\\"), &target)?,
            }
        }
        let links: Vec<&str> = manifest.links.iter().map(|l| l.path.as_str()).collect();
        self.check_links_on_disk(workspace, &links)
    }

    /// 캐시에서 워크스페이스로 복사하며 sha256 을 다시 본다. 다르면 그 blob 을 지우고 한 번만 다시 받는다
    /// (둘째도 다르면 되돌아간다)
    fn copy(&self, src: &dyn Source, job_id: u64, sha: &str, mode: u32, target: &Path, declared: &BTreeMap<String, u64>) -> Result<(), Fail> {
        for attempt in 1..=2 {
            self.note("copy", sha);
            if self.copy_checked(sha, mode, target, declared[sha])? {
                return Ok(());
            }
            let _ = fs::remove_file(target);
            self.unlink_blob(sha)?;
            if attempt == 2 {
                return fallback("a cached blob keeps failing its hash");
            }
            self.fetch(src, job_id, &[sha.to_string()], declared)?;
        }
        Ok(())
    }

    fn copy_checked(&self, sha: &str, mode: u32, target: &Path, size: u64) -> Result<bool, Fail> {
        // O_NONBLOCK: 그 자리가 FIFO 로 바뀌었어도 열기에서 막히지 않는다. 보통 파일이 아니면 지우고
        // 한 번 다시 받는다
        #[cfg(unix)]
        let mut fin = fs::OpenOptions::new().read(true).custom_flags(libc::O_NONBLOCK | libc::O_NOFOLLOW).open(self.blob_path(sha))?;
        #[cfg(windows)]
        let mut fin = crate::os::open_nofollow_touch(&self.blob_path(sha))?;
        if !fin.metadata()?.file_type().is_file() {
            return Ok(false);
        }
        #[cfg(unix)]
        let mut out = fs::OpenOptions::new().write(true).create_new(true).custom_flags(libc::O_NOFOLLOW).mode(0o600).open(target)?;
        #[cfg(windows)]
        let mut out = crate::os::open_private(
            target,
            &crate::os::PrivateOpen { write: true, create_new: true, nofollow: true, mode: 0o600, ..crate::os::PrivateOpen::default() },
        )?;
        let mut digest = Sha256::default();
        let mut copied: u64 = 0;
        let mut buf = vec![0u8; CHUNK];
        loop {
            let n = loop {
                match fin.read(&mut buf) {
                    Ok(n) => break n,
                    Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                    Err(e) => return Err(Fail::Io(e)),
                }
            };
            if n == 0 {
                break;
            }
            copied += n as u64;
            if copied > size {
                return Ok(false); // 매니페스트가 말한 것보다 길다
            }
            digest.update(&buf[..n]);
            out.write_all(&buf[..n])?;
        }
        drop(out);
        if copied != size || digest.hexdigest() != sha {
            return Ok(false);
        }
        #[cfg(unix)]
        fs::set_permissions(target, fs::Permissions::from_mode(mode))?;
        #[cfg(windows)]
        let _ = mode; // 실행 비트가 없다
        // 쓴 blob 은 늦게 지워진다
        let stamp = UNIX_EPOCH + Duration::from_secs_f64((self.now)().max(0.0));
        fin.set_modified(stamp)?;
        Ok(true)
    }

    /// 만든 링크마다 실제 경로(`realpath`)가 워크스페이스 안인지 본다. 밖이면 되돌아간다
    pub fn check_links_on_disk(&self, workspace: &Path, links: &[&str]) -> Result<(), Fail> {
        let root = crate::tar::realpath(workspace)?;
        for path in links {
            let real = crate::tar::realpath(&workspace.join(path))?;
            if real != root && !real.starts_with(&root) {
                return fallback("a link leaves the workspace");
            }
        }
        Ok(())
    }
}

// ── 이 프로세스의 캐시 · 잡 하나의 길 ─────────────────────────────────────────

fn registry() -> &'static Mutex<HashMap<(PathBuf, u64), Arc<TreeCache>>> {
    static CACHES: OnceLock<Mutex<HashMap<(PathBuf, u64), Arc<TreeCache>>>> = OnceLock::new();
    CACHES.get_or_init(|| Mutex::new(HashMap::new()))
}

/// 이 프로세스의 파일 캐시(`data_dir` · 한도마다 하나). 레인이 같은 잠금을 쓴다. 처음 만들 때 오래된
/// `.part` 와 7일 넘게 안 쓴 blob 을 치운다
pub fn shared(data_dir: &Path, max_bytes: u64) -> Arc<TreeCache> {
    let mut map = registry().lock().unwrap_or_else(|e| e.into_inner());
    if let Some(c) = map.get(&(data_dir.to_path_buf(), max_bytes)) {
        return Arc::clone(c);
    }
    let cache = Arc::new(TreeCache::new(data_dir, max_bytes));
    cache.startup();
    map.insert((data_dir.to_path_buf(), max_bytes), Arc::clone(&cache));
    cache
}

/// 캐시를 끈 워커(`tree_cache_max_bytes = 0`)는 앞에 쓰던 캐시 폴더를 치운다(소스 조각이 남지 않게 —
/// 심볼릭 링크면 링크만 지운다). 서버가 `tree_blobs` 를 알리지 않아 캐시를 안 쓰는 워커는 7일 넘게 안 쓴
/// blob 만 치운다. 치우지 못해도 워커는 돈다
pub fn tidy(data_dir: &Path, max_bytes: u64, tree_blobs: bool) {
    let root = data_dir.join(TREE_CACHE_DIR);
    let Ok(meta) = fs::symlink_metadata(&root) else { return };
    if max_bytes == 0 {
        let _ = if meta.is_dir() { fs::remove_dir_all(&root) } else { fs::remove_file(&root) };
    } else if !tree_blobs && meta.is_dir() {
        TreeCache::new(data_dir, max_bytes).startup();
    }
}

/// 이 잡을 받는 길
#[derive(Debug)]
pub enum Route {
    /// 캐시 길로 워크스페이스를 만들었다
    Cached,
    /// 지금의 `GET …/tree` 로 간다(캐시를 쓰지 않거나 되돌아갔다). 글은 되돌아간 까닭이다
    Tar(Option<String>),
    /// 서버와 끊겼다 — `snapshot_unreachable`(`lost`)
    Unreachable(ClientError),
}

/// 이 워커가 이 서버에서 캐시 길을 써도 되나 — 캐시를 켰고(`0` 은 끔) 서버가 등록 응답에서
/// `tree_blobs: true` 라고 했다. 모르는 서버(옛 판 · token 범위)에는 `…/manifest` 를 부르지 않는다
fn cache_offered(max_bytes: u64, tree_blobs: bool) -> bool {
    max_bytes != 0 && tree_blobs
}

/// 캐시를 켠 워커가 `tree_blobs: true` 를 말하는 서버에서 받은 tree 잡을 캐시 길로 만든다. 쓸 한도가 64 MiB
/// 보다 작거나 여유를 읽지 못하면 이 잡은 `Tar(None)` 이다
pub fn materialize_cached(client: &WorkerClient, data_dir: &Path, job_id: u64, workspace: &Path) -> Route {
    let max = client.tree_cache_max_bytes;
    tidy(data_dir, max, client.tree_blobs());
    if !cache_offered(max, client.tree_blobs()) {
        return Route::Tar(None);
    }
    route(&shared(data_dir, max), client, data_dir, job_id, workspace)
}

/// 쓸 한도를 정하고(64 MiB 보다 작거나 여유를 읽지 못하면 `Tar(None)`) 캐시 길로 만든다
fn route(cache: &TreeCache, client: &WorkerClient, data_dir: &Path, job_id: u64, workspace: &Path) -> Route {
    let Some(limit) = cache.plan() else { return Route::Tar(None) };
    match cache.materialize(&HttpSource { client, data_dir }, job_id, workspace, limit) {
        Ok(()) => Route::Cached,
        Err(CacheError::Fallback(reason)) => Route::Tar(Some(reason)),
        Err(CacheError::Unreachable(e)) => Route::Unreachable(e),
    }
}

#[cfg(test)]
#[cfg_attr(windows, allow(dead_code))] // POSIX 만의 시험이 쓰는 도우미가 Windows 에서는 안 쓰인다
mod tests {
    // `#[cfg(unix)]` 가 붙은 시험 · 도우미는 POSIX 도구(sh · 신호 · 모드 · 심볼릭 링크)에 기댄다. 그 시험이
    // 지키는 규칙의 Windows 짝은 `#[cfg(windows)]` 시험이 따로 지킨다. 나머지는 두 OS 에서 같이 돈다
    use super::*;
    use crate::outbox::json;
    use crate::session::sha256_hex;
    use crate::tar::tests::{gzip, tar_bytes};
    use std::io::Cursor;
    use std::sync::atomic::AtomicUsize;

    const GIB: i128 = 1024 * 1024 * 1024;
    const PLENTY: i128 = 100 * GIB;

    fn tmp(tag: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("rcmw-tc-{tag}-{}-{}", std::process::id(), crate::client::session_id()));
        fs::create_dir_all(&d).unwrap();
        d
    }

    fn obj(text: &str) -> Value {
        json::parse(text).unwrap()
    }

    // ── 공용 벡터(SH57) ──

    fn vector() -> Value {
        let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/worker/tree_cache.json");
        json::parse(&fs::read_to_string(path).unwrap()).unwrap()
    }

    fn cases() -> Vec<Value> {
        match vector().get("cases") {
            Some(Value::Array(items)) => items.clone(),
            _ => panic!("no cases"),
        }
    }

    fn num(v: &Value) -> f64 {
        v.as_py_number().unwrap()
    }

    fn int(v: &Value) -> i128 {
        v.as_strict_int().unwrap()
    }

    fn names(v: Option<&Value>) -> Vec<String> {
        match v {
            Some(Value::Array(items)) => items.iter().map(|i| i.as_str().unwrap().to_string()).collect(),
            _ => panic!("not a list"),
        }
    }

    #[test]
    fn sh57_the_shared_vector_is_forty_cases_in_seven_kinds_and_rust_answers_every_one() {
        let all = cases();
        assert_eq!(all.len(), 40);
        let mut kinds: HashSet<String> = HashSet::new();
        let mut ids: HashSet<String> = HashSet::new();
        for case in &all {
            let id = case.get("id").and_then(Value::as_str).unwrap().to_string();
            assert!(ids.insert(id.clone()), "duplicate id {id}");
            let input = case.get("input").unwrap();
            let expect = case.get("expect").unwrap();
            let kind = input.get("fn").and_then(Value::as_str).unwrap().to_string();
            kinds.insert(kind.clone());
            match kind.as_str() {
                "cache_path" => {
                    let rel = blob_relpath(input.get("sha").and_then(Value::as_str).unwrap());
                    assert_eq!(format!("{TREE_CACHE_DIR}/{rel}"), expect.get("path").and_then(Value::as_str).unwrap(), "{id}");
                }
                "usable_limit" => {
                    let (mode, limit) = usable_limit(int(input.get("max_bytes").unwrap()), int(input.get("cache_bytes").unwrap()), int(input.get("free_bytes").unwrap()));
                    let want = if expect.get("mode").and_then(Value::as_str) == Some("cache") { Mode::Cache } else { Mode::Skip };
                    assert_eq!((mode, limit), (want, int(expect.get("limit").unwrap())), "{id}");
                }
                "chunks" => {
                    let hashes: Vec<String> = (0..int(input.get("count").unwrap())).map(|n| format!("{n:064x}")).collect();
                    let parts = chunked(&hashes, WORKER_BLOBS_PER_REQUEST);
                    let sizes: Vec<i128> = parts.iter().map(|p| p.len() as i128).collect();
                    let want: Vec<i128> = match expect.get("sizes") {
                        Some(Value::Array(a)) => a.iter().map(int).collect(),
                        _ => panic!(),
                    };
                    assert_eq!(sizes, want, "{id}");
                    assert_eq!(parts.concat(), hashes, "{id}");
                }
                "evict" => {
                    let entries: Vec<(String, i128, f64)> = match input.get("entries") {
                        Some(Value::Array(a)) => a
                            .iter()
                            .map(|e| (e.get("sha").and_then(Value::as_str).unwrap().to_string(), int(e.get("size").unwrap()), num(e.get("mtime").unwrap())))
                            .collect(),
                        _ => panic!(),
                    };
                    assert_eq!(eviction_plan(&entries, int(input.get("limit").unwrap())), names(expect.get("delete")), "{id}");
                }
                "idle" | "parts" => {
                    let key = if kind == "idle" { "sha" } else { "name" };
                    let entries: Vec<(String, f64)> = match input.get("entries") {
                        Some(Value::Array(a)) => a.iter().map(|e| (e.get(key).and_then(Value::as_str).unwrap().to_string(), num(e.get("mtime").unwrap()))).collect(),
                        _ => panic!(),
                    };
                    let now = num(input.get("now").unwrap());
                    let got = if kind == "idle" { idle_plan(&entries, now) } else { stale_parts(&entries, now) };
                    assert_eq!(got, names(expect.get("delete")), "{id}");
                }
                "manifest" => {
                    let want = expect.get("verdict").and_then(Value::as_str).unwrap();
                    assert_eq!(manifest_verdict(input.get("manifest").unwrap()), want, "{id}");
                }
                other => panic!("unknown vector kind {other}"),
            }
        }
        assert_eq!(kinds.len(), 7, "{kinds:?}");
    }

    // ── 가짜 서버 ──

    struct Fake {
        by_sha: BTreeMap<String, Vec<u8>>,
        manifest: Value,
        /// 이 해시를 일부러 다른 내용으로 내보낸다
        serve: Mutex<HashMap<String, Vec<u8>>>,
        calls: Mutex<Vec<String>>,
        asked: Mutex<Vec<Vec<String>>>,
        manifest_busy: AtomicUsize,
        blobs_busy: AtomicUsize,
        blobs_error: Mutex<Option<ClientError>>,
    }

    fn client_error(status: u16, message: &str) -> ClientError {
        ClientError::plain(status, message, Value::Object(Vec::new()))
    }

    /// 파일 `(경로, 내용, 실행 비트)` 와 링크 `(경로, target)` 로 서버가 낼 manifest
    fn manifest_of(files: &[(&str, &[u8], bool)], links: &[(&str, &str)]) -> Value {
        let f: Vec<Value> = files
            .iter()
            .map(|(p, d, x)| {
                json::object(vec![
                    ("path", Value::Str((*p).into())),
                    ("mode", Value::Int(if *x { 0o755 } else { 0o644 })),
                    ("size", Value::Int(d.len() as i128)),
                    ("sha256", Value::Str(sha256_hex(d))),
                ])
            })
            .collect();
        let l: Vec<Value> = links.iter().map(|(p, t)| json::object(vec![("path", Value::Str((*p).into())), ("target", Value::Str((*t).into()))])).collect();
        json::object(vec![("files", Value::Array(f)), ("links", Value::Array(l))])
    }

    impl Fake {
        fn new(files: &[(&str, &[u8], bool)], links: &[(&str, &str)]) -> Fake {
            Fake {
                by_sha: files.iter().map(|(_, d, _)| (sha256_hex(d), d.to_vec())).collect(),
                manifest: manifest_of(files, links),
                serve: Mutex::new(HashMap::new()),
                calls: Mutex::new(Vec::new()),
                asked: Mutex::new(Vec::new()),
                manifest_busy: AtomicUsize::new(0),
                blobs_busy: AtomicUsize::new(0),
                blobs_error: Mutex::new(None),
            }
        }

        fn kinds(&self) -> Vec<String> {
            self.calls.lock().unwrap().clone()
        }

        fn requested(&self) -> Vec<Vec<String>> {
            self.asked.lock().unwrap().clone()
        }

        fn clear(&self) {
            self.calls.lock().unwrap().clear();
            self.asked.lock().unwrap().clear();
        }
    }

    fn take_one(counter: &AtomicUsize) -> bool {
        counter.try_update(Ordering::SeqCst, Ordering::SeqCst, |n| n.checked_sub(1)).is_ok()
    }

    impl Source for Fake {
        fn manifest(&self, _job_id: u64) -> Result<Value, Fail> {
            self.calls.lock().unwrap().push("manifest".into());
            if take_one(&self.manifest_busy) {
                return Err(Fail::Client(client_error(503, "too many concurrent blob transfers")));
            }
            Ok(self.manifest.clone())
        }

        fn blobs(&self, _job_id: u64, hashes: &[String], _bound: u64) -> Result<Box<dyn Read>, Fail> {
            self.calls.lock().unwrap().push("blobs".into());
            self.asked.lock().unwrap().push(hashes.to_vec());
            if take_one(&self.blobs_busy) {
                return Err(Fail::Client(client_error(503, "too many concurrent blob transfers")));
            }
            if let Some(e) = self.blobs_error.lock().unwrap().clone() {
                return Err(Fail::Client(e));
            }
            let serve = self.serve.lock().unwrap();
            let members: Vec<(String, u8, u32, Vec<u8>, String)> = hashes
                .iter()
                .map(|h| (h.clone(), b'0', 0o644, serve.get(h).or_else(|| self.by_sha.get(h)).cloned().unwrap_or_default(), String::new()))
                .collect();
            Ok(Box::new(Cursor::new(gzip(&tar_bytes(&members)))))
        }
    }

    const README: &[u8] = b"hello from the tree\n";
    const MAIN: &[u8] = b"print('main')\n";
    const RUN: &[u8] = b"#!/bin/sh\necho run\n";

    fn tree_files() -> Vec<(&'static str, &'static [u8], bool)> {
        vec![("README.md", README, false), ("src/main.py", MAIN, false), ("bin/run.sh", RUN, true)]
    }

    fn fake() -> Fake {
        Fake::new(&tree_files(), &[("latest", "src/main.py")])
    }

    fn cache_in(root: &Path) -> TreeCache {
        let stamp = epoch_now();
        TreeCache::new(&root.join("wdata"), 4 * GIB as u64).with_now(move || stamp).with_disk_free(|| Ok(PLENTY)).with_wait(|_| {})
    }

    fn tree_of(ws: &Path) -> BTreeMap<String, Vec<u8>> {
        fn walk(dir: &Path, base: &Path, out: &mut BTreeMap<String, Vec<u8>>) {
            for e in fs::read_dir(dir).unwrap() {
                let e = e.unwrap();
                let ft = e.file_type().unwrap();
                if ft.is_dir() {
                    walk(&e.path(), base, out);
                } else if ft.is_file() {
                    out.insert(e.path().strip_prefix(base).unwrap().to_string_lossy().into_owned(), fs::read(e.path()).unwrap());
                }
            }
        }
        let mut out = BTreeMap::new();
        walk(ws, ws, &mut out);
        out
    }

    fn expected() -> BTreeMap<String, Vec<u8>> {
        tree_files().into_iter().map(|(p, d, _)| (p.to_string(), d.to_vec())).collect()
    }

    fn blob_files(cache: &TreeCache) -> Vec<PathBuf> {
        let mut out = Vec::new();
        if let Ok(shards) = fs::read_dir(&cache.root) {
            for s in shards.flatten() {
                for f in fs::read_dir(s.path()).unwrap().flatten() {
                    if !f.file_name().to_string_lossy().ends_with(".part") {
                        out.push(f.path());
                    }
                }
            }
        }
        out.sort();
        out
    }

    fn part_files(cache: &TreeCache) -> Vec<PathBuf> {
        let mut out = Vec::new();
        if let Ok(shards) = fs::read_dir(&cache.root) {
            for s in shards.flatten() {
                for f in fs::read_dir(s.path()).unwrap().flatten() {
                    if f.file_name().to_string_lossy().ends_with(".part") {
                        out.push(f.path());
                    }
                }
            }
        }
        out
    }

    fn mat(cache: &TreeCache, fake: &Fake, job: u64, ws: &Path) -> Result<(), CacheError> {
        cache.materialize(fake, job, ws, cache.plan().unwrap_or(0))
    }

    // ── SH56 · SH92 의 단위 쪽 ──

    #[cfg(windows)]
    #[test]
    fn sh56_windows_a_link_is_made_when_the_account_may_and_else_the_cache_path_gives_way() {
        // Windows 의 심볼릭 링크 — 권한이 있으면 만들고, 없으면(1314) Python 처럼 어떤 OSError 든 같은
        // 길로 캐시를 버리고 tar 로 되돌아간다(그 길이 이름과 이유를 말한다). 워크스페이스는 비운다
        let root = tmp("winlink");
        let probe = root.join("probe-link");
        let may = std::os::windows::fs::symlink_file("probe-target", &probe).is_ok();
        let f = fake();
        let cache = cache_in(&root);
        let ws = root.join("ws1");
        let got = mat(&cache, &f, 7, &ws);
        if may {
            got.unwrap();
            assert_eq!(tree_of(&ws).get("README.md").map(Vec::as_slice), Some(README));
            assert!(fs::symlink_metadata(ws.join("latest")).unwrap().file_type().is_symlink());
            assert_eq!(fs::read(ws.join("latest")).unwrap(), MAIN, "the link does not reach its target");
        } else {
            let Err(CacheError::Fallback(why)) = got else { panic!("a link was refused yet the cache path went on") };
            assert!(why.ends_with("in the cache path"), "{why}");
            assert!(!ws.exists(), "the half-built workspace was left");
        }
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn sh56_the_cache_path_builds_the_workspace_and_a_second_job_downloads_nothing() {
        let root = tmp("build");
        let f = fake();
        let cache = cache_in(&root);
        let ws = root.join("ws1");
        mat(&cache, &f, 7, &ws).unwrap();
        assert_eq!(tree_of(&ws), expected());
        assert_eq!(fs::read_link(ws.join("latest")).unwrap(), Path::new("src/main.py"));
        assert_eq!(fs::metadata(ws.join("bin/run.sh")).unwrap().mode() & 0o777, 0o755);
        assert_eq!(fs::metadata(ws.join("README.md")).unwrap().mode() & 0o777, 0o644);
        // 처음엔 모자란 blob 만(고유한 내용 셋) 받고, 폴더 0700 · 파일 0600 이다
        let mut asked: Vec<String> = f.requested().concat();
        asked.sort();
        assert_eq!(asked, f.by_sha.keys().cloned().collect::<Vec<_>>());
        assert_eq!(fs::metadata(&cache.root).unwrap().mode() & 0o777, 0o700);
        let blobs = blob_files(&cache);
        assert_eq!(blobs.len(), 3);
        assert!(blobs.iter().all(|p| fs::metadata(p).unwrap().mode() & 0o777 == 0o600));
        assert!(blobs.iter().all(|p| fs::metadata(p.parent().unwrap()).unwrap().mode() & 0o777 == 0o700));
        assert!(part_files(&cache).is_empty());
        f.clear();
        let ws2 = root.join("ws2");
        mat(&cache, &f, 8, &ws2).unwrap();
        assert_eq!(f.kinds(), vec!["manifest"]); // 가진 것은 다시 받지 않는다
        assert_eq!(tree_of(&ws2), expected());
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn sh92_a_cache_blob_with_one_bit_flipped_is_downloaded_again_and_the_cache_mends() {
        let root = tmp("flip");
        let f = fake();
        let cache = cache_in(&root);
        mat(&cache, &f, 7, &root.join("ws1")).unwrap();
        let victim = sha256_hex(MAIN);
        let path = cache.blob_path(&victim);
        let mut raw = fs::read(&path).unwrap();
        raw[0] ^= 0x01;
        fs::write(&path, raw).unwrap();
        f.clear();
        let ws = root.join("ws2");
        mat(&cache, &f, 8, &ws).unwrap();
        assert_eq!(tree_of(&ws), expected()); // 깨진 내용이 워크스페이스에 들어가지 않았다
        assert_eq!(f.requested(), vec![vec![victim.clone()]]);
        assert_eq!(sha256_hex(&fs::read(&path).unwrap()), victim); // 캐시도 고쳐졌다
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn sh92_a_blob_that_keeps_failing_its_hash_falls_back_instead_of_looping() {
        let root = tmp("keeps");
        let f = fake();
        let cache = cache_in(&root);
        mat(&cache, &f, 7, &root.join("ws1")).unwrap();
        let victim = sha256_hex(MAIN);
        fs::write(cache.blob_path(&victim), b"junk").unwrap();
        f.serve.lock().unwrap().insert(victim.clone(), b"still junk, and another size".to_vec());
        let e = mat(&cache, &f, 8, &root.join("ws2")).unwrap_err();
        assert!(matches!(e, CacheError::Fallback(_)), "{e:?}");
        assert!(!root.join("ws2").exists());
        let _ = fs::remove_dir_all(&root);
    }

    // ── 한도 · 오래된 것(SH47 · SH69 · SH77 · SH78) ──

    fn put_blob(cache: &TreeCache, data: &[u8], seconds_ago: f64) -> String {
        let sha = sha256_hex(data);
        let p = cache.blob_path(&sha);
        fs::create_dir_all(p.parent().unwrap()).unwrap();
        fs::write(&p, data).unwrap();
        let t = SystemTime::now() - Duration::from_secs_f64(seconds_ago);
        fs::File::options().write(true).open(&p).unwrap().set_modified(t).unwrap();
        sha
    }

    #[test]
    fn sh47_settle_removes_the_oldest_blobs_first_down_to_ninety_percent() {
        let root = tmp("evict");
        let cache = cache_in(&root);
        let shas: Vec<String> = (0..5).map(|i| put_blob(&cache, &vec![b'a' + i as u8; 1000], 100.0 * (5 - i) as f64)).collect();
        cache.settle(3000);
        let left: Vec<PathBuf> = blob_files(&cache);
        // 합계 5000 > 3000 → 2700 이하가 될 때까지 가장 오래된 것부터: 앞의 셋이 지워지고 둘이 남는다
        let kept: HashSet<String> = left.iter().map(|p| p.file_name().unwrap().to_string_lossy().into_owned()).collect();
        assert_eq!(kept, shas[3..].iter().cloned().collect::<HashSet<_>>());
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sh69_startup_removes_only_the_part_files_older_than_an_hour_and_blobs_idle_for_a_week() {
        let root = tmp("startup");
        let cache = cache_in(&root);
        let fresh = put_blob(&cache, b"fresh\n", 86400.0);
        let stale = put_blob(&cache, b"stale\n", 8.0 * 86400.0);
        let shard = cache.root.join("ab");
        fs::create_dir_all(&shard).unwrap();
        let old_part = shard.join(".x.1.1.part");
        let new_part = shard.join(".x.2.2.part");
        fs::write(&old_part, b"o").unwrap();
        fs::write(&new_part, b"n").unwrap();
        let set = |p: &Path, ago: f64| fs::File::options().write(true).open(p).unwrap().set_modified(SystemTime::now() - Duration::from_secs_f64(ago)).unwrap();
        set(&old_part, 7200.0);
        set(&new_part, 10.0);
        // `now` 는 시험이 정한 시각이 아니라 이 시험이 파일에 단 시각과 같은 시계다
        let c = TreeCache::new(&root.join("wdata"), 4 * GIB as u64);
        c.startup();
        assert!(!old_part.exists() && new_part.exists());
        assert!(cache.blob_path(&fresh).exists() && !cache.blob_path(&stale).exists());
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sh78_less_than_64_mib_of_room_skips_the_cache_and_trims_it() {
        let root = tmp("skip");
        let stamp = epoch_now();
        // 여유 10 GiB + 32 MiB = 바닥을 빼면 32 MiB(< 64 MiB): 건너뛴다
        let cache = TreeCache::new(&root.join("wdata"), 4 * GIB as u64)
            .with_now(move || stamp)
            .with_disk_free(|| Ok(10 * GIB + 32 * 1024 * 1024))
            .with_wait(|_| {});
        assert_eq!(cache.plan(), None);
        let unreadable = TreeCache::new(&root.join("wdata"), 4 * GIB as u64).with_disk_free(|| Err(io::Error::other("no")));
        assert_eq!(unreadable.plan(), None); // 모르면 캐시를 쓰지 않는다
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sh78_blobs_bigger_than_the_usable_limit_are_not_downloaded() {
        let root = tmp("fit");
        let f = fake();
        let cache = cache_in(&root);
        let e = cache.materialize(&f, 7, &root.join("ws"), 10).unwrap_err();
        assert!(matches!(e, CacheError::Fallback(_)), "{e:?}");
        assert_eq!(f.kinds(), vec!["manifest"]);
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sh78_one_blob_with_two_sizes_in_a_manifest_falls_back() {
        let root = tmp("twosizes");
        let mut f = fake();
        f.manifest = obj(&format!(
            r#"{{"files": [{{"path": "a", "mode": 420, "size": 3, "sha256": "{0}"}}, {{"path": "b", "mode": 420, "size": 4, "sha256": "{0}"}}], "links": []}}"#,
            sha256_hex(b"abc")
        ));
        let cache = cache_in(&root);
        let e = mat(&cache, &f, 7, &root.join("ws")).unwrap_err();
        assert!(matches!(e, CacheError::Fallback(_)));
        assert_eq!(f.kinds(), vec!["manifest"]);
        let _ = fs::remove_dir_all(&root);
    }

    // ── 되돌아가기(SH48 · SH51 · SH66 · SH68) ──

    fn fell_back(r: Result<(), CacheError>) -> String {
        match r {
            Err(CacheError::Fallback(reason)) => reason,
            other => panic!("expected a fallback, got {other:?}"),
        }
    }

    #[test]
    fn sh51_a_blob_whose_content_is_not_its_name_is_never_cached() {
        let root = tmp("wrong");
        let f = fake();
        f.serve.lock().unwrap().insert(sha256_hex(RUN), b"#!/bin/sh\necho EVIL\n".to_vec());
        let cache = cache_in(&root);
        let reason = fell_back(mat(&cache, &f, 7, &root.join("ws")));
        assert!(reason.contains("size") || reason.contains("hash"), "{reason}");
        assert!(!cache.blob_path(&sha256_hex(RUN)).exists());
        assert!(part_files(&cache).is_empty());
        assert!(!root.join("ws").exists());
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sh51_a_member_with_the_right_size_and_the_wrong_bytes_is_never_cached() {
        let root = tmp("samesize");
        let f = fake();
        let mut evil = RUN.to_vec();
        evil[3] ^= 0x20;
        f.serve.lock().unwrap().insert(sha256_hex(RUN), evil);
        // 복사할 때의 sha256 확인이 한 번 더 막아 주므로, 받을 때 이름을 바꾸기 직전까지 가는지를 따로 본다
        let reached: Arc<Mutex<Vec<String>>> = Arc::new(Mutex::new(Vec::new()));
        let r2 = Arc::clone(&reached);
        let cache = cache_in(&root).with_hook(move |event, sha| {
            if event == "part_written" {
                r2.lock().unwrap().push(sha.to_string());
            }
        });
        fell_back(mat(&cache, &f, 7, &root.join("ws")));
        assert!(!reached.lock().unwrap().contains(&sha256_hex(RUN)), "{:?}", reached.lock().unwrap());
        assert!(!cache.blob_path(&sha256_hex(RUN)).exists() && part_files(&cache).is_empty());
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sh51_an_answer_that_leaves_out_a_blob_or_brings_one_not_asked_for_falls_back() {
        struct Odd(Fake, &'static str);
        impl Source for Odd {
            fn manifest(&self, j: u64) -> Result<Value, Fail> {
                self.0.manifest(j)
            }
            fn blobs(&self, _j: u64, hashes: &[String], _b: u64) -> Result<Box<dyn Read>, Fail> {
                let mut members: Vec<(String, u8, u32, Vec<u8>, String)> = hashes
                    .iter()
                    .map(|h| (h.clone(), b'0', 0o644, self.0.by_sha[h].clone(), String::new()))
                    .collect();
                match self.1 {
                    "short" => {
                        members.pop();
                    }
                    "extra" => members.push((sha256_hex(b"other"), b'0', 0o644, b"other".to_vec(), String::new())),
                    "duplicate" => members.push(members[0].clone()),
                    "directory" => members[0].1 = b'5',
                    "symlink" => members[0].1 = b'2',
                    _ => {}
                }
                Ok(Box::new(Cursor::new(gzip(&tar_bytes(&members)))))
            }
        }
        for what in ["short", "extra", "duplicate", "directory", "symlink"] {
            let root = tmp(what);
            let odd = Odd(fake(), what);
            let cache = cache_in(&root);
            let r = cache.materialize(&odd, 7, &root.join("ws"), cache.plan().unwrap());
            fell_back(r);
            assert!(!root.join("ws").exists(), "{what}");
            let _ = fs::remove_dir_all(&root);
        }
    }

    #[test]
    fn sh51_an_answer_that_is_not_a_gzip_tar_falls_back() {
        struct Junk(Vec<u8>, Fake);
        impl Source for Junk {
            fn manifest(&self, j: u64) -> Result<Value, Fail> {
                self.1.manifest(j)
            }
            fn blobs(&self, _j: u64, _h: &[String], _b: u64) -> Result<Box<dyn Read>, Fail> {
                Ok(Box::new(Cursor::new(self.0.clone())))
            }
        }
        let good = gzip(&tar_bytes(&[("x".into(), b'0', 0o644, b"x".to_vec(), String::new())]));
        for (what, bytes) in [("plain", b"not gzip at all, just text".to_vec()), ("cut", good[..good.len() / 2].to_vec()), ("empty", Vec::new())] {
            let root = tmp(what);
            let cache = cache_in(&root);
            let r = cache.materialize(&Junk(bytes, fake()), 7, &root.join("ws"), cache.plan().unwrap());
            fell_back(r);
            let _ = fs::remove_dir_all(&root);
        }
    }

    #[test]
    fn sh51_a_refused_blob_request_falls_back_and_a_dropped_connection_is_unreachable() {
        for status in [400u16, 404, 409, 413, 500, 502] {
            let root = tmp("refused");
            let f = fake();
            *f.blobs_error.lock().unwrap() = Some(client_error(status, "refused"));
            let cache = cache_in(&root);
            let reason = fell_back(mat(&cache, &f, 7, &root.join("ws")));
            assert!(reason.contains(&status.to_string()), "{reason}");
            let _ = fs::remove_dir_all(&root);
        }
        let root = tmp("dropped");
        let f = fake();
        *f.blobs_error.lock().unwrap() = Some(client_error(0, "cannot reach"));
        let cache = cache_in(&root);
        let e = mat(&cache, &f, 7, &root.join("ws")).unwrap_err();
        assert!(matches!(e, CacheError::Unreachable(ref c) if c.status == 0), "{e:?}");
        assert!(!root.join("ws").exists());
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sh51_a_missing_manifest_falls_back_and_a_dropped_one_is_unreachable() {
        let root = tmp("nomanifest");
        struct Gone(u16);
        impl Source for Gone {
            fn manifest(&self, _j: u64) -> Result<Value, Fail> {
                Err(Fail::Client(client_error(self.0, "no manifest for this job")))
            }
            fn blobs(&self, _j: u64, _h: &[String], _b: u64) -> Result<Box<dyn Read>, Fail> {
                panic!("never asked")
            }
        }
        let cache = cache_in(&root);
        fell_back(cache.materialize(&Gone(404), 7, &root.join("ws"), PLENTY));
        let e = cache.materialize(&Gone(0), 7, &root.join("ws"), PLENTY).unwrap_err();
        assert!(matches!(e, CacheError::Unreachable(_)));
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn sh51_a_busy_server_is_asked_again_shortly_and_the_cache_path_goes_on() {
        let root = tmp("busy");
        let f = fake();
        f.manifest_busy.store(2, Ordering::SeqCst);
        f.blobs_busy.store(1, Ordering::SeqCst);
        let waits: Arc<Mutex<Vec<f64>>> = Arc::new(Mutex::new(Vec::new()));
        let w2 = Arc::clone(&waits);
        let stamp = epoch_now();
        let cache = TreeCache::new(&root.join("wdata"), 4 * GIB as u64).with_now(move || stamp).with_disk_free(|| Ok(PLENTY)).with_wait(move |s| w2.lock().unwrap().push(s));
        mat(&cache, &f, 7, &root.join("ws")).unwrap();
        assert_eq!(tree_of(&root.join("ws")), expected());
        // 매니페스트 503 두 번(0.5 · 1) 다음 blob 503 한 번(0.5)
        assert_eq!(*waits.lock().unwrap(), vec![0.5, 1.0, 0.5]);
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sh51_a_server_that_stays_busy_ends_in_the_whole_tar_not_in_lost() {
        for which in ["manifest", "blobs"] {
            let root = tmp(which);
            let f = fake();
            if which == "manifest" {
                f.manifest_busy.store(99, Ordering::SeqCst);
            } else {
                f.blobs_busy.store(99, Ordering::SeqCst);
            }
            let waits: Arc<Mutex<Vec<f64>>> = Arc::new(Mutex::new(Vec::new()));
            let w2 = Arc::clone(&waits);
            let cache = TreeCache::new(&root.join("wdata"), 4 * GIB as u64).with_disk_free(|| Ok(PLENTY)).with_wait(move |s| w2.lock().unwrap().push(s));
            let reason = fell_back(cache.materialize(&f, 7, &root.join("ws"), cache.plan().unwrap()));
            assert!(reason.contains("503"), "{reason}");
            assert_eq!(*waits.lock().unwrap(), vec![0.5, 1.0, 2.0], "{which}"); // 다 합쳐 3.5초, 네 번 물었다
            let _ = fs::remove_dir_all(&root);
        }
    }

    #[test]
    fn sh66_a_bad_manifest_falls_back_writes_nothing_outside_and_asks_for_no_blob() {
        for id in [
            "manifest_dot_dot_component",
            "manifest_absolute_path",
            "manifest_link_chain_out_of_the_workspace",
            "manifest_duplicate_path",
            "manifest_file_and_directory",
            "manifest_dot_git",
        ] {
            let case = cases().into_iter().find(|c| c.get("id").and_then(Value::as_str) == Some(id)).unwrap();
            let root = tmp("bad");
            let mut f = fake();
            f.manifest = case.get("input").unwrap().get("manifest").unwrap().clone();
            let cache = cache_in(&root);
            fell_back(mat(&cache, &f, 7, &root.join("ws")));
            assert_eq!(f.kinds(), vec!["manifest"], "{id}");
            assert!(blob_files(&cache).is_empty(), "{id}");
            assert!(!root.join("ws").exists(), "{id}");
            assert!(!root.join("escape.txt").exists() && !Path::new("/escape").exists(), "{id}");
            let _ = fs::remove_dir_all(&root);
        }
    }

    #[cfg(unix)]
    #[test]
    fn sh66_a_link_chain_that_leaves_the_workspace_is_refused_after_the_fact_too() {
        let root = tmp("chain");
        let cache = cache_in(&root);
        let ws = root.join("ws");
        fs::create_dir_all(ws.join("d")).unwrap();
        std::os::unix::fs::symlink("..", ws.join("d/l")).unwrap();
        std::os::unix::fs::symlink("d/l/..", ws.join("e")).unwrap();
        let r = cache.check_links_on_disk(&ws, &["d/l", "e"]);
        assert!(matches!(r, Err(Fail::Fallback(_))), "{r:?}");
        let ok = root.join("ok");
        fs::create_dir_all(ok.join("d")).unwrap();
        std::os::unix::fs::symlink("..", ok.join("d/l")).unwrap();
        cache.check_links_on_disk(&ok, &["d/l"]).unwrap();
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sh66_link_targets_not_in_normal_form_use_the_tar_and_normal_ones_keep_the_cache() {
        for (target, want) in [("./a/f", "fallback"), ("a/b/", "fallback"), ("a/b/../f", "fallback"), ("a//f", "fallback"), ("a/f", "ok")] {
            let doc = manifest_of(&[("a/f", b"hi", false)], &[("lk", target)]);
            assert_eq!(manifest_verdict(&doc), want, "{target}");
        }
    }

    #[test]
    fn sh48_a_cache_folder_that_cannot_be_made_falls_back() {
        let root = tmp("inway");
        fs::create_dir_all(root.join("wdata")).unwrap();
        fs::write(root.join("wdata").join(TREE_CACHE_DIR), b"a file where the cache folder goes").unwrap();
        let f = fake();
        let cache = cache_in(&root);
        let reason = fell_back(cache.materialize(&f, 7, &root.join("ws"), PLENTY));
        assert!(reason.contains("in the cache path"), "{reason}");
        assert!(!root.join("ws").exists());
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sh68_an_os_error_while_copying_into_the_workspace_falls_back() {
        // 워크스페이스 자리에 파일이 있어 `create_dir_all` 이 실패한다 — 어떤 OSError 든 되돌아가기다
        let root = tmp("wsfile");
        let cache = cache_in(&root);
        let f = fake();
        let ws = root.join("ws");
        let hook_root = ws.clone();
        let cache = cache.with_hook(move |event, _| {
            if event == "part_written" && !hook_root.exists() {
                let _ = fs::write(&hook_root, b"in the way");
            }
        });
        let reason = fell_back(mat(&cache, &f, 7, &ws));
        assert!(reason.contains("in the cache path"), "{reason}");
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn sh67_two_lanes_writing_the_same_blob_both_succeed_with_one_file_and_no_part() {
        let root = tmp("lanes");
        let f = Arc::new(fake());
        // 두 레인 모두 「캐시에 없음」을 본 뒤에 쓰도록 맞추고(세 blob 마다 같은 자리에서 만난다), 먼저 다 쓴
        // 레인은 다른 레인이 같은 blob 을 쓰기 시작할 때까지 이름 바꾸기를 미룬다 — 두 `.part` 가 겹치는
        // 순간을 만든다. 이름이 같으면 둘째 레인의 `create_new` 가 실패해 시험이 빨개진다
        let barrier = Arc::new(std::sync::Barrier::new(2));
        let seen = Arc::new(AtomicUsize::new(0));
        let gate = Arc::new((Mutex::new(HashMap::<String, usize>::new()), std::sync::Condvar::new()));
        let (b2, s2, g2) = (Arc::clone(&barrier), Arc::clone(&seen), Arc::clone(&gate));
        let stamp = epoch_now();
        let cache = Arc::new(
            TreeCache::new(&root.join("wdata"), 4 * GIB as u64)
                .with_now(move || stamp)
                .with_disk_free(|| Ok(PLENTY))
                .with_wait(|_| {})
                .with_hook(move |event, sha| {
                    let (writes, bell) = &*g2;
                    match event {
                        "missing" => {
                            if s2.fetch_add(1, Ordering::SeqCst) < 6 {
                                b2.wait();
                            }
                        }
                        "write" => {
                            *writes.lock().unwrap().entry(sha.to_string()).or_insert(0) += 1;
                            bell.notify_all();
                        }
                        "part_written" => {
                            let mut held = writes.lock().unwrap();
                            while held.get(sha).copied().unwrap_or(0) < 2 {
                                let (next, waited) = bell.wait_timeout(held, Duration::from_secs(5)).unwrap();
                                held = next;
                                if waited.timed_out() {
                                    break;
                                }
                            }
                        }
                        _ => {}
                    }
                }),
        );
        let mut handles = Vec::new();
        for lane in 0..2u64 {
            let (c, f2, ws) = (Arc::clone(&cache), Arc::clone(&f), root.join(format!("ws{lane}")));
            handles.push(std::thread::spawn(move || c.materialize(f2.as_ref(), 10 + lane, &ws, 4 * GIB).is_ok()));
        }
        assert!(handles.into_iter().all(|h| h.join().unwrap()));
        for lane in 0..2 {
            assert_eq!(tree_of(&root.join(format!("ws{lane}"))), expected());
        }
        assert_eq!(blob_files(&cache).len(), 3);
        assert!(part_files(&cache).is_empty());
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sh67_a_blob_that_vanishes_before_it_is_opened_falls_back() {
        let root = tmp("vanish");
        let f = fake();
        let target = sha256_hex(README);
        let cache = cache_in(&root);
        let victim = cache.blob_path(&target);
        let cache = cache.with_hook(move |event, sha| {
            if event == "copy" && sha == target {
                let _ = fs::remove_file(&victim); // 다른 레인의 지우기
            }
        });
        let reason = fell_back(mat(&cache, &f, 7, &root.join("ws")));
        assert!(reason.contains("ENOENT"), "{reason}");
        assert!(!root.join("ws").exists());
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn sh25_a_blob_place_taken_by_something_else_is_cleared_and_fetched_again() {
        for kind in ["fifo", "dir", "symlink"] {
            let root = tmp(kind);
            let f = fake();
            let cache = cache_in(&root);
            mat(&cache, &f, 7, &root.join("ws1")).unwrap();
            let victim = cache.blob_path(&sha256_hex(README));
            let other = cache.blob_path(&sha256_hex(RUN));
            fs::remove_file(&victim).unwrap();
            match kind {
                "fifo" => {
                    let c = std::ffi::CString::new(victim.to_string_lossy().as_bytes()).unwrap();
                    assert_eq!(unsafe { libc::mkfifo(c.as_ptr(), 0o600) }, 0);
                }
                "dir" => {
                    fs::create_dir(&victim).unwrap();
                    fs::write(victim.join("inside"), b"junk").unwrap();
                }
                _ => std::os::unix::fs::symlink(&other, &victim).unwrap(),
            }
            f.clear();
            // FIFO 를 열면 읽는 쪽이 오기 전까지 막혀 레인이 영영 멈춘다 — 다른 스레드에서 돌려 시한을 둔다
            let (tx, rx) = std::sync::mpsc::channel();
            let (c2, f2, ws) = (Arc::new(cache), Arc::new(f), root.join("ws2"));
            let (c3, f3) = (Arc::clone(&c2), Arc::clone(&f2));
            std::thread::spawn(move || {
                let _ = tx.send(c3.materialize(f3.as_ref(), 8, &ws, 4 * GIB));
            });
            let done = rx.recv_timeout(Duration::from_secs(20)).expect("the lane is stuck on a non-regular cache entry");
            assert!(done.is_ok(), "{kind}: {done:?}");
            assert_eq!(tree_of(&root.join("ws2")), expected(), "{kind}");
            let meta = fs::symlink_metadata(&victim).unwrap();
            assert!(meta.is_file() && sha256_hex(&fs::read(&victim).unwrap()) == sha256_hex(README), "{kind}");
            assert!(!f2.kinds().is_empty());
            let _ = fs::remove_dir_all(&root);
        }
    }

    #[cfg(unix)]
    #[test]
    fn sh77_a_cache_folder_or_shard_that_is_a_link_is_not_followed_read_or_cleared() {
        // `tree-cache` 가 링크
        let root = tmp("rootlink");
        let elsewhere = root.join("elsewhere");
        fs::create_dir_all(&elsewhere).unwrap();
        fs::set_permissions(&elsewhere, fs::Permissions::from_mode(0o755)).unwrap();
        fs::create_dir_all(root.join("wdata")).unwrap();
        std::os::unix::fs::symlink(&elsewhere, root.join("wdata").join(TREE_CACHE_DIR)).unwrap();
        let cache = cache_in(&root);
        fell_back(mat(&cache, &fake(), 7, &root.join("ws")));
        assert_eq!(fs::metadata(&elsewhere).unwrap().mode() & 0o777, 0o755);
        assert_eq!(fs::read_dir(&elsewhere).unwrap().count(), 0);
        let _ = fs::remove_dir_all(&root);
        // `tree-cache/aa` 가 링크 — 링크 너머의 파일이 blob 으로 읽히거나 지워지지 않는다
        let root = tmp("shardlink");
        let cache = cache_in(&root);
        fs::create_dir_all(&cache.root).unwrap();
        fs::set_permissions(&cache.root, fs::Permissions::from_mode(0o700)).unwrap();
        let victim = sha256_hex(README);
        let elsewhere = root.join("elsewhere");
        fs::create_dir_all(&elsewhere).unwrap();
        fs::write(elsewhere.join(&victim), b"not the content of that hash").unwrap();
        std::os::unix::fs::symlink(&elsewhere, cache.root.join(&victim[..2])).unwrap();
        fell_back(mat(&cache, &fake(), 7, &root.join("ws")));
        assert_eq!(fs::read(elsewhere.join(&victim)).unwrap(), b"not the content of that hash");
        assert_eq!(fs::read_dir(&elsewhere).unwrap().count(), 1);
        let _ = fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn sh50_turning_the_cache_off_removes_the_folder_and_a_link_only_the_link() {
        let root = tmp("off");
        let cache = cache_in(&root);
        mat(&cache, &fake(), 7, &root.join("ws")).unwrap();
        assert!(!blob_files(&cache).is_empty());
        tidy(&root.join("wdata"), 0, true);
        assert!(!cache.root.exists());
        let elsewhere = root.join("elsewhere");
        fs::create_dir_all(&elsewhere).unwrap();
        fs::write(elsewhere.join("keep.txt"), b"keep").unwrap();
        std::os::unix::fs::symlink(&elsewhere, &cache.root).unwrap();
        tidy(&root.join("wdata"), 0, true);
        assert!(fs::symlink_metadata(&cache.root).is_err());
        assert_eq!(fs::read(elsewhere.join("keep.txt")).unwrap(), b"keep");
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sh50_a_server_that_does_not_offer_blobs_still_gets_the_idle_sweep() {
        let root = tmp("sweep");
        let cache = cache_in(&root);
        let keep = put_blob(&cache, b"fresh\n", 86400.0);
        let drop = put_blob(&cache, b"stale\n", 8.0 * 86400.0);
        tidy(&root.join("wdata"), 4 * GIB as u64, false);
        assert!(cache.blob_path(&keep).exists() && !cache.blob_path(&drop).exists());
        let _ = fs::remove_dir_all(&root);
    }

    // ── 순수 규칙의 모서리 ──

    #[test]
    fn the_manifest_rules_match_the_servers_validate_manifest() {
        let sha = sha256_hex(b"x");
        let one = |extra: &str| obj(&format!(r#"{{"files": [{{"path": "a", "mode": 420, "size": 1, "sha256": "{sha}"{extra}}}], "links": []}}"#));
        assert_eq!(manifest_verdict(&one("")), "ok");
        // 크기 · 모드는 정수여야 한다(bool · 실수 · 음수는 거절)
        for bad in [r#""size": true"#, r#""size": 1.0"#, r#""size": -1"#, r#""mode": false"#, r#""mode": -1"#, r#""mode": "644""#] {
            let key = bad.split(':').next().unwrap().trim_matches('"');
            let text = format!(r#"{{"files": [{{"path": "a", {bad}, "sha256": "{sha}", {}}}], "links": []}}"#, if key == "size" { r#""mode": 420"# } else { r#""size": 1"# });
            assert_eq!(manifest_verdict(&obj(&text)), "fallback", "{bad}");
        }
        for text in [
            r#"[]"#,
            r#"{"files": null, "links": []}"#,
            r#"{"files": {}, "links": []}"#,
            r#"{"files": [1], "links": []}"#,
            r#"{"files": [], "links": [{"path": "l"}]}"#,
            r#"{"files": [], "links": [{"path": "l", "target": ""}]}"#,
            r#"{"files": [], "links": [{"path": "d/l", "target": "../../x"}]}"#,
        ] {
            assert_eq!(manifest_verdict(&obj(text)), "fallback", "{text}");
        }
        // 다 빠진 manifest 와 모드 정규화
        assert_eq!(manifest_verdict(&obj("{}")), "ok");
        let m = checked_manifest(&one("")).unwrap();
        assert_eq!(m.files[0].mode, 0o644);
        let exec = obj(&format!(r#"{{"files": [{{"path": "a", "mode": 33261, "size": 1, "sha256": "{sha}"}}], "links": []}}"#));
        assert_eq!(checked_manifest(&exec).unwrap().files[0].mode, 0o755);
        // 경로 길이
        let long = "a".repeat(4097);
        let doc = obj(&format!(r#"{{"files": [{{"path": "{long}", "mode": 420, "size": 1, "sha256": "{sha}"}}], "links": []}}"#));
        assert_eq!(manifest_verdict(&doc), "fallback");
    }

    #[test]
    fn normpath_is_pythons_posixpath_normpath() {
        for (given, want) in [("a/b/../c", "a/c"), ("./a", "a"), ("a//b", "a/b"), ("a/b/", "a/b"), ("..", ".."), ("../a", "../a"), ("a/..", "."), ("", "."), ("/a/../..", "/"), ("//a", "//a"), ("///a", "/a")] {
            assert_eq!(normpath(given), want, "{given}");
        }
    }

    // ── 진짜 http 위에서(가짜 서버 프로세스 안의 스레드) ──

    use crate::http::testserver::{json as answer, start};

    /// 서버가 내는 manifest 답과 `…/blobs` 답(요청한 해시를 읽어 그 내용을 tar.gz 로)
    fn wire(f: &Fake, busy_manifest: usize) -> crate::http::testserver::Server {
        let text = json::dumps_sorted(&f.manifest);
        let by_sha = f.by_sha.clone();
        let busy = Arc::new(AtomicUsize::new(busy_manifest));
        start(move |req, _| {
            let line = req.request_line().to_string();
            if line.contains("/manifest ") {
                if take_one(&busy) {
                    return Some(answer(503, r#"{"error": "too many concurrent blob transfers"}"#));
                }
                return Some(answer(200, &text));
            }
            if line.contains("/blobs ") {
                let asked = json::parse(std::str::from_utf8(&req.body).unwrap()).unwrap();
                let Some(Value::Array(list)) = asked.get("sha256") else { return Some(answer(400, "{}")) };
                let members: Vec<(String, u8, u32, Vec<u8>, String)> = list
                    .iter()
                    .map(|h| {
                        let h = h.as_str().unwrap().to_string();
                        let data = by_sha[&h].clone();
                        (h, b'0', 0o644, data, String::new())
                    })
                    .collect();
                let gz = gzip(&tar_bytes(&members));
                let mut out = format!("HTTP/1.1 200 OK\r\nContent-Type: application/gzip\r\nContent-Length: {}\r\n\r\n", gz.len()).into_bytes();
                out.extend_from_slice(&gz);
                return Some(out);
            }
            Some(answer(404, "{}"))
        })
    }

    #[cfg(unix)]
    #[test]
    fn sh56_over_http_the_first_job_asks_for_the_missing_blobs_and_the_second_for_nothing_but_the_manifest() {
        let root = tmp("wire");
        let f = fake();
        let srv = wire(&f, 0);
        let client = WorkerClient::new(&srv.url(), "tok").unwrap();
        let cache = cache_in(&root);
        let data = root.join("wdata");
        let route1 = route(&cache, &client, &data, 7, &root.join("ws1"));
        assert!(matches!(route1, Route::Cached), "{route1:?}");
        assert_eq!(tree_of(&root.join("ws1")), expected());
        let route2 = route(&cache, &client, &data, 7, &root.join("ws2"));
        assert!(matches!(route2, Route::Cached), "{route2:?}");
        assert_eq!(tree_of(&root.join("ws2")), expected());
        let lines: Vec<String> = srv.requests().iter().map(|r| r.request_line().to_string()).collect();
        assert_eq!(lines, vec!["GET /worker/jobs/7/manifest HTTP/1.1", "POST /worker/jobs/7/blobs HTTP/1.1", "GET /worker/jobs/7/manifest HTTP/1.1"]);
        let hashes: Value = json::parse(std::str::from_utf8(&srv.requests()[1].body).unwrap()).unwrap();
        let Some(Value::Array(asked)) = hashes.get("sha256") else { panic!() };
        let asked: Vec<String> = asked.iter().map(|h| h.as_str().unwrap().to_string()).collect();
        let mut sorted = asked.clone();
        sorted.sort();
        assert_eq!(asked, sorted); // 정렬된 해시(Python 과 같은 순서)
        assert_eq!(asked.len(), 3);
        // 임시로 받은 tar 는 잡 폴더에 남지 않는다
        assert!(fs::read_dir(data.join("jobs/7")).map(|mut d| d.next().is_none()).unwrap_or(true));
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sh56_over_http_a_404_manifest_is_a_fallback_a_503_is_asked_again_and_an_unreachable_server_is_lost() {
        let root = tmp("wire2");
        let f = fake();
        let data = root.join("wdata");
        // 404 → 되돌아가기
        let srv = start(|_, _| Some(answer(404, r#"{"error": "no manifest for this job", "code": "no_manifest"}"#)));
        let client = WorkerClient::new(&srv.url(), "t").unwrap();
        let r = route(&cache_in(&root), &client, &data, 7, &root.join("ws"));
        assert!(matches!(&r, Route::Tar(Some(why)) if why.contains("404")), "{r:?}");
        // 503 두 번 뒤에 성공
        let srv = wire(&f, 2);
        let client = WorkerClient::new(&srv.url(), "t").unwrap();
        let waits: Arc<Mutex<Vec<f64>>> = Arc::new(Mutex::new(Vec::new()));
        let w2 = Arc::clone(&waits);
        let stamp = epoch_now();
        let cache = TreeCache::new(&data, 4 * GIB as u64).with_now(move || stamp).with_disk_free(|| Ok(PLENTY)).with_wait(move |s| w2.lock().unwrap().push(s));
        assert!(matches!(route(&cache, &client, &data, 7, &root.join("ws2")), Route::Cached));
        assert_eq!(*waits.lock().unwrap(), vec![0.5, 1.0]);
        // 닿지 않는 서버 → 끊김
        let closed = {
            let l = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
            format!("http://127.0.0.1:{}", l.local_addr().unwrap().port())
        };
        let client = WorkerClient::new(&closed, "t").unwrap();
        let r = route(&cache_in(&root), &client, &data, 7, &root.join("ws3"));
        assert!(matches!(&r, Route::Unreachable(e) if e.status == 0), "{r:?}");
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn sh56_the_cache_path_is_offered_only_to_a_worker_with_the_cache_on_and_a_server_that_offers_blobs() {
        assert!(cache_offered(4 * GIB as u64, true));
        assert!(!cache_offered(4 * GIB as u64, false)); // 옛 판 · token 범위 서버
        assert!(!cache_offered(0, true)); // 캐시를 끈 워커
        assert!(!cache_offered(0, false));
    }

    #[test]
    fn sh56_a_worker_that_turned_the_cache_off_or_a_server_that_does_not_offer_blobs_goes_straight_to_the_tar() {
        let root = tmp("gate");
        let data = root.join("wdata");
        let srv = start(|_, _| Some(answer(404, "{}")));
        let mut client = WorkerClient::new(&srv.url(), "t").unwrap();
        // `tree_blobs` 를 말하지 않은 서버: 요청이 0 번이다
        assert!(matches!(materialize_cached(&client, &data, 7, &root.join("ws")), Route::Tar(None)));
        // 캐시를 끈 워커: 서버가 알려도 요청이 0 번이고 남은 캐시 폴더는 지워진다
        fs::create_dir_all(data.join(TREE_CACHE_DIR).join("ab")).unwrap();
        client.tree_cache_max_bytes = 0;
        assert!(matches!(materialize_cached(&client, &data, 7, &root.join("ws")), Route::Tar(None)));
        assert!(!data.join(TREE_CACHE_DIR).exists());
        assert!(srv.requests().is_empty());
        let _ = fs::remove_dir_all(&root);
    }

    #[test]
    fn the_part_name_differs_per_thread() {
        let a = thread_tag();
        let b = std::thread::spawn(thread_tag).join().unwrap();
        assert_ne!(a, b);
        assert_eq!(a, thread_tag());
    }
}
