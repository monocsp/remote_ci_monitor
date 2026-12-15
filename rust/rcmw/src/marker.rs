//! 끊기 표식 `left.json` 과 알리미 박동 `left.lock`(M13 §4.8, M10 §4.3 · §4.5).
//!
//! 모양과 토큰 sha256 대조는 Python `leave_marker` 와 같아야 한다. 두 구현은 같은 벡터
//! `tests/vectors/pairing/left_marker.json` 으로 견준다(RP208). 없거나 읽지 못하거나 모양이
//! 틀린 표식은 없는 것이다.

use std::fs;
use std::io::Write;
use std::path::{Path, PathBuf};

use crate::os::{PrivateOpen, open_private};
use crate::outbox::json::{self, Value};

pub const MARKER_NAME: &str = "left.json";
pub const LOCK_NAME: &str = "left.lock";

#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum State {
    Leaving,
    Left,
}

impl State {
    pub fn name(self) -> &'static str {
        match self {
            State::Leaving => "leaving",
            State::Left => "left",
        }
    }
}

#[derive(Debug, Clone, PartialEq, Eq)]
pub struct Marker {
    pub state: State,
    pub token_sha256: String,
    pub server: String,
    pub name: String,
    pub at: String,
    pub proven: Option<bool>,
}

fn hex64(s: &str) -> bool {
    s.len() == 64 && s.bytes().all(|b| b.is_ascii_digit() || (b'a'..=b'f').contains(&b))
}

/// 표식 글을 읽는다. 모양이 틀리면 None — Python `_shaped` 와 같은 판정이다.
pub fn parse(text: &str) -> Option<Marker> {
    let doc = json::parse(text)?;
    if !doc.is_object() {
        return None;
    }
    // Python `doc.get("v") != 1` — 1 · 1.0 · true 는 같다
    if doc.get("v").and_then(Value::as_py_number) != Some(1.0) {
        return None;
    }
    let text_of = |key: &str| doc.get(key).and_then(Value::as_str).map(str::to_string);
    let server = text_of("server")?;
    let name = text_of("name")?;
    let at = text_of("at")?;
    let token_sha256 = text_of("token_sha256")?;
    if !hex64(&token_sha256) {
        return None;
    }
    let state = match doc.get("state").and_then(Value::as_str)? {
        "leaving" => State::Leaving,
        "left" => State::Left,
        _ => return None, // mutcheck: rs-marker-shape-loose
    };
    let proven = match doc.get("proven") {
        None | Some(Value::Null) => None,
        Some(Value::Bool(b)) => Some(*b),
        Some(_) => return None,
    };
    match doc.get("blocked") {
        None => {}
        Some(Value::Array(items)) if items.iter().all(|v| matches!(v, Value::Str(_))) => {}
        Some(_) => return None,
    }
    Some(Marker { state, token_sha256, server, name, at, proven })
}

/// `<data>/left.json` 을 읽는다. 없거나 읽지 못하거나 모양이 틀리면 None.
pub fn read(data: &Path) -> Option<Marker> {
    let text = fs::read_to_string(data.join(MARKER_NAME)).ok()?;
    parse(&text)
}

/// 이 토큰(sha256)의 표식. 다른 토큰의 것이면 None.
pub fn for_token(data: &Path, token_sha256: &str) -> Option<Marker> {
    read(data).filter(|m| m.token_sha256 == token_sha256)
}

/// 표식을 원자적으로 쓴다(같은 폴더에 0600 으로 쓴 뒤 `rename`). 쓰지 못하면 그 오류.
pub fn write(data: &Path, m: &Marker) -> std::io::Result<()> {
    let doc = json::object(vec![
        ("v", Value::Int(1)),
        ("server", Value::Str(m.server.clone())),
        ("name", Value::Str(m.name.clone())),
        ("token_sha256", Value::Str(m.token_sha256.clone())),
        ("at", Value::Str(m.at.clone())),
        ("state", Value::Str(m.state.name().to_string())),
        ("proven", m.proven.map_or(Value::Null, Value::Bool)),
        ("blocked", Value::Array(Vec::new())),
    ]);
    let tmp = data.join(format!(".left-{}.tmp", std::process::id()));
    let result = (|| {
        let mut file = open_private(&tmp, &PrivateOpen { write: true, truncate: true, mode: 0o600, ..PrivateOpen::default() })?;
        file.write_all(json::dumps_sorted(&doc).as_bytes())?;
        file.sync_all()?;
        fs::rename(&tmp, data.join(MARKER_NAME))?;
        fs::File::open(data)?.sync_all()
    })();
    if result.is_err() {
        let _ = fs::remove_file(&tmp);
    }
    result
}

/// 알리미 박동 파일의 경로
pub fn lock_path(data: &Path) -> PathBuf {
    data.join(LOCK_NAME)
}

/// 박동 간격(초)
pub const BEAT_SECONDS: f64 = 5.0;

/// 알리미 잠금 — `left.lock` 에 `flock` 을 건다. 잡았으면 그 파일(놓으면 풀린다. exec 에서도 풀린다),
/// 다른 쪽이 쥐었거나 열지 못하면 None. 잠금이 없어도 박동은 한다
pub fn notifier_lock(data: &Path) -> Option<fs::File> {
    let file = open_private(&lock_path(data), &PrivateOpen { read: true, write: true, mode: 0o600, ..PrivateOpen::default() }).ok()?;
    // 잠금은 플랫폼 층이 건다(POSIX `flock`, Windows 는 데이터 밖 한 바이트 — Python 과 서로 보인다)
    crate::os::try_lock(&file).ok()?.then_some(file)
}

/// 박동 — `left.lock` 을 만들고 mtime 을 지금으로 고친다(알리미의 `beat` 와 같다).
pub fn beat(data: &Path) -> std::io::Result<()> {
    let file = open_private(&lock_path(data), &PrivateOpen { write: true, mode: 0o600, ..PrivateOpen::default() })?;
    file.set_modified(std::time::SystemTime::now())
}

#[cfg(test)]
mod tests {
    use super::*;

    fn vector() -> Value {
        let path = Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/pairing/left_marker.json");
        json::parse(&fs::read_to_string(path).unwrap()).unwrap()
    }

    #[test]
    fn rp208_the_marker_rows_are_the_vector() {
        let doc = vector();
        let Some(Value::Array(rows)) = doc.get("rows") else { panic!("rows") };
        assert!(rows.len() >= 7);
        let base = std::env::temp_dir().join(format!("rcmw-marker-{}", std::process::id()));
        let _ = fs::remove_dir_all(&base);
        for (i, row) in rows.iter().enumerate() {
            let dir = base.join(i.to_string());
            fs::create_dir_all(&dir).unwrap();
            let id = row.get("id").and_then(Value::as_str).unwrap();
            if let Some(text) = row.get("file").and_then(Value::as_str) {
                fs::write(dir.join(MARKER_NAME), text).unwrap();
            }
            if let Some(text) = row.get("symlink_to").and_then(Value::as_str) {
                fs::write(dir.join("real.json"), text).unwrap();
                #[cfg(unix)]
                std::os::unix::fs::symlink(dir.join("real.json"), dir.join(MARKER_NAME)).unwrap();
                #[cfg(windows)]
                if std::os::windows::fs::symlink_file(dir.join("real.json"), dir.join(MARKER_NAME)).is_err() {
                    continue; // 링크를 만들 권한이 없으면 이 행은 건너뛴다
                }
            }
            let token = row.get("token_sha256").and_then(Value::as_str).unwrap();
            let got = for_token(&dir, token).map(|m| m.state.name().to_string());
            let want = row.get("state").and_then(Value::as_str).map(str::to_string);
            assert_eq!(got, want, "row {id}");
        }
        let _ = fs::remove_dir_all(&base);
    }

    #[cfg(unix)]
    #[test]
    fn rp208_a_written_marker_reads_back_and_is_private() {
        let dir = std::env::temp_dir().join(format!("rcmw-marker-w-{}", std::process::id()));
        let _ = fs::remove_dir_all(&dir);
        fs::create_dir_all(&dir).unwrap();
        let m = Marker {
            state: State::Left,
            token_sha256: "ab".repeat(32),
            server: "http://x".into(),
            name: "w1".into(),
            at: "2026-12-08T00:00:00Z".into(),
            proven: Some(true),
        };
        write(&dir, &m).unwrap();
        assert_eq!(read(&dir), Some(m));
        #[cfg(unix)]
        {
            use std::os::unix::fs::PermissionsExt;
            assert_eq!(fs::metadata(dir.join(MARKER_NAME)).unwrap().permissions().mode() & 0o777, 0o600);
        }
        #[cfg(windows)]
        assert_eq!(crate::os::private_problem(&dir.join(MARKER_NAME)), None);
        let _ = fs::remove_dir_all(&dir);
    }
}
