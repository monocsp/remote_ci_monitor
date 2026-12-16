//! `rcmw run` 의 입력 — Python 앞단이 넘긴 설정 문서(M5u 결정 388 · 390 · 393, §4.4).
//!
//! 앞단(`src/remote_ci_monitor/worker_launch.py`)은 `worker.toml` · env · 플래그를 풀고 검사한 뒤
//! 그 결과를 JSON 한 문서로 이름 없는 0600 임시 파일에 쓰고 fd 만 넘긴다. Rust 는 그 fd 를 읽고
//! 곧바로 닫는다 — 토큰은 argv · `/proc/<pid>/cmdline` · 디스크 경로 어디에도 없다(RW23).
//!
//! 키는 벡터 `tests/vectors/worker/handoff_keys.json` 과 같아야 한다. 모르는 키가 있으면 무시하지
//! 않고 종료 2 로 끝난다(RW32 (d)) — 더 새 rcm 이 Rust 가 모르는 설정을 넘기는 길을 막는다.

use std::path::PathBuf;

use crate::outbox::json::{self, Value};

/// 넘기기 문서의 최상위 키(정렬). `worker_launch.HANDOFF_KEYS` ∪ `FRONT_STATE_KEYS`
pub const KEYS: [&str; 22] = [
    "accept_any",
    "configured_server",
    "data_dir",
    "follow_tail",
    "following",
    "git_fetch_timeout_seconds",
    "grace_seconds",
    "helper",
    "host",
    "keep_workspace_on_failure",
    "lanes",
    "name",
    "once",
    "pair_secret",
    "pool",
    "python",
    "repos",
    "restart",
    "server",
    "server_name",
    "token",
    "tree_cache_max_bytes",
];
/// Windows 앞단만 문서에 더하는 키(M17 R2, 결정 783) — 벡터의 `windows_keys`. POSIX rcmw 는 모르는
/// 키로 거절한다
pub const WINDOWS_KEYS: [&str; 1] = ["session_lock_by_front"];
/// Windows rcmw 가 앞단에 알리는 종료 코드(벡터의 `windows_exit_codes`) — 다른 어느 종료 코드와도
/// 겹치지 않는다. 앞단은 이 셋에서만 잠금을 놓는다
pub const EXIT_RESTART: i32 = 70;
pub const EXIT_LEAVING: i32 = 71;
pub const EXIT_LEFT: i32 = 72;
/// `[host]` 의 키(`config.HostSection` 의 필드 순서)
pub const HOST_KEYS: [&str; 4] = ["interval_seconds", "gpu", "top_processes", "history_samples"];
/// `[[repos]]` 한 항목의 키
pub const REPO_KEYS: [&str; 3] = ["name", "url", "token_file"];
/// `restart` 의 키(결정 393)
pub const RESTART_KEYS: [&str; 3] = ["argv", "drop_env", "stamp_env"];
/// `helper` 의 키(M13 PR3, §4.6) — 도우미를 띄울 명령과 원래 `rcm worker` 인자 꼬리
pub const HELPER_KEYS: [&str; 2] = ["argv", "tail"];
/// 넘기기 문서의 크기 상한 — 앞단이 쓰는 문서는 수 KiB 다
pub const MAX_BYTES: usize = 1 << 20;

#[derive(Debug, Clone, PartialEq)]
pub struct Host {
    pub interval_seconds: i64,
    pub gpu: String,
    pub top_processes: i64,
    pub history_samples: i64,
}

#[derive(Debug, Clone, PartialEq)]
pub struct Repo {
    pub name: String,
    pub url: String,
    pub token_file: Option<String>,
}

/// 다시 실행할 방법(결정 393): `argv` 로 exec 하고 env 에서 `drop_env` 를 지우고 `stamp_env` 에
/// 지금(epoch 초)을 넣는다. Python `follow.restart_via_installed` 와 같은 결과다
#[derive(Debug, Clone, PartialEq)]
pub struct Restart {
    pub argv: Vec<String>,
    pub drop_env: Vec<String>,
    pub stamp_env: String,
}

/// 도우미를 띄울 방법(M13 PR3, §4.6): `argv` 에 `[종류, "--", *tail]` 을 붙여 자식으로 띄운다.
/// 토큰도 비밀도 없다
#[derive(Debug, Clone, PartialEq)]
pub struct Helper {
    pub argv: Vec<String>,
    pub tail: Vec<String>,
}

/// `Debug` 는 손으로 쓴다 — `{:?}`(패닉 · 로그)에 토큰이 찍히지 않게 `token: <redacted>` 로
/// 둔다(P3 1라운드 #6)
#[derive(Clone, PartialEq)]
pub struct Handoff {
    pub server: String,
    pub token: String,
    pub pool: String,
    pub lanes: u32,
    pub name: String,
    pub data_dir: PathBuf,
    pub grace_seconds: u64,
    pub keep_workspace_on_failure: bool,
    pub git_fetch_timeout_seconds: u64,
    pub server_name: String,
    pub accept_any: bool,
    pub host: Host,
    pub repos: Vec<Repo>,
    /// 앞단이 잰 `platform.python_version()`(결정 375)
    pub python: Option<String>,
    pub once: bool,
    /// 서버 버전이 바뀌면 드레인하고 `restart` 로 다시 실행하나(`_worker_follow_policy` 의 첫 값)
    pub following: bool,
    /// 따라가지 않는 이유 꼬리(고정 · installed 등)
    pub follow_tail: Option<String>,
    pub restart: Restart,
    /// 파일 캐시(`<data_dir>/tree-cache`)의 상한 바이트 — `0` 은 캐시를 끈다(Python 쪽 설정과 같다)
    pub tree_cache_max_bytes: u64,
    /// 짝짓기 비밀(`<pair_id>.<hex>` 꼴). 짝짓지 않은 워커는 빈 문자열이다(M13 결정 683)
    pub pair_secret: String,
    /// 도우미를 띄울 명령(`argv`)과 그 뒤에 붙일 `rcm worker` 인자 꼬리(`tail`)
    pub helper: Helper,
    /// 설정의 글(§4.7) — 세션 폴더 주인과 `server-moved.json` 의 `from`. 찾은 서버면 `auto`
    pub configured_server: String,
    /// 세션 잠금을 Python 앞단이 쥔다(Windows, 결정 783). 참이면 rcmw 는 exec 하지 않고 종료 코드
    /// (`EXIT_RESTART` · `EXIT_LEAVING` · `EXIT_LEFT`)로 앞단에 넘긴다
    pub session_lock_by_front: bool,
}

impl std::fmt::Debug for Handoff {
    fn fmt(&self, f: &mut std::fmt::Formatter<'_>) -> std::fmt::Result {
        f.debug_struct("Handoff")
            .field("server", &self.server)
            .field("token", &format_args!("<redacted>")) // mutcheck: rs-handoff-debug-shows-token
            .field("pool", &self.pool)
            .field("lanes", &self.lanes)
            .field("name", &self.name)
            .field("data_dir", &self.data_dir)
            .field("grace_seconds", &self.grace_seconds)
            .field("keep_workspace_on_failure", &self.keep_workspace_on_failure)
            .field("git_fetch_timeout_seconds", &self.git_fetch_timeout_seconds)
            .field("server_name", &self.server_name)
            .field("accept_any", &self.accept_any)
            .field("host", &self.host)
            .field("repos", &self.repos)
            .field("python", &self.python)
            .field("once", &self.once)
            .field("following", &self.following)
            .field("follow_tail", &self.follow_tail)
            .field("restart", &self.restart)
            .field("tree_cache_max_bytes", &self.tree_cache_max_bytes)
            .field("pair_secret", &format_args!("<redacted>")) // mutcheck: rs-handoff-debug-shows-pair-secret
            .field("helper", &self.helper)
            .field("configured_server", &self.configured_server)
            .field("session_lock_by_front", &self.session_lock_by_front)
            .finish()
    }
}

/// `rcmw run --handoff-fd <n> -- <앞단의 argv…>` 에서 fd. 꼬리는 읽지 않는다 — `ps` 에 워커로
/// 보이려고 둔 것이다
pub fn parse_args(args: &[String]) -> Result<i32, String> {
    let usage = || String::from("usage: rcmw run --handoff-fd <n> -- <rcm worker argv…>");
    if args.first().map(String::as_str) != Some("--handoff-fd") {
        return Err(usage());
    }
    let fd: i32 = args.get(1).and_then(|s| s.parse().ok()).ok_or_else(usage)?;
    if fd < 0 {
        return Err(usage());
    }
    match args.get(2).map(String::as_str) {
        None | Some("--") => Ok(fd),
        Some(_) => Err(usage()),
    }
}

/// 인계 문서를 어디서 읽나 — POSIX 는 fd, Windows 는 상속 핸들(M17 R2)
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum Source {
    Fd(i32),
    Handle(u64),
}

/// `rcmw run --handoff-fd <n>`(POSIX) 또는 `--handoff-handle <n>`(Windows) `-- …`. 다른 OS 의
/// 플래그는 거절한다
pub fn parse_source(args: &[String], windows: bool) -> Result<Source, String> {
    if !windows {
        return parse_args(args).map(Source::Fd);
    }
    let usage = || String::from("usage: rcmw run --handoff-handle <n> -- <rcm worker argv…>");
    if args.first().map(String::as_str) != Some("--handoff-handle") {
        return Err(usage());
    }
    let handle: u64 = args.get(1).and_then(|s| s.parse().ok()).ok_or_else(usage)?;
    if handle == 0 {
        return Err(usage());
    }
    match args.get(2).map(String::as_str) {
        None | Some("--") => Ok(Source::Handle(handle)),
        Some(_) => Err(usage()),
    }
}

fn unknown_keys(where_: &str, v: &Value, known: &[&str]) -> Result<(), String> {
    let Value::Object(items) = v else {
        return Err(format!("handoff: {where_} is not an object"));
    };
    let mut extra: Vec<&str> = items
        .iter()
        .map(|(k, _)| k.as_str())
        .filter(|k| !known.contains(k))
        .collect();
    if !extra.is_empty() { // mutcheck: rs-handoff-unknown-key-ignored
        extra.sort_unstable();
        return Err(format!(
            "handoff: unknown key(s) in {where_}: {} — this rcmw is older than the rcm that started it",
            extra.join(", ")
        ));
    }
    if let Some(missing) = known.iter().find(|k| v.get(k).is_none()) {
        return Err(format!("handoff: {where_} has no {missing}"));
    }
    Ok(())
}

fn field<'a>(v: &'a Value, key: &str) -> &'a Value {
    // unknown_keys 가 키가 다 있는지 먼저 봤다
    v.get(key).unwrap_or(&Value::Null)
}

fn string(v: &Value, key: &str) -> Result<String, String> {
    field(v, key).as_str().map(str::to_string).ok_or_else(|| format!("handoff: {key} must be a string"))
}

fn opt_string(v: &Value, key: &str) -> Result<Option<String>, String> {
    match field(v, key) {
        Value::Null => Ok(None),
        Value::Str(s) => Ok(Some(s.clone())),
        _ => Err(format!("handoff: {key} must be a string or null")),
    }
}

fn boolean(v: &Value, key: &str) -> Result<bool, String> {
    match field(v, key) {
        Value::Bool(b) => Ok(*b),
        _ => Err(format!("handoff: {key} must be true or false")),
    }
}

fn int(v: &Value, key: &str, min: i64, max: i64) -> Result<i64, String> {
    match field(v, key).as_strict_int() {
        Some(n) if n >= i128::from(min) && n <= i128::from(max) => Ok(n as i64),
        _ => Err(format!("handoff: {key} must be an integer from {min} to {max}")),
    }
}

fn strings(v: &Value, key: &str) -> Result<Vec<String>, String> {
    let bad = || format!("handoff: {key} must be a list of strings");
    match field(v, key) {
        Value::Array(items) => items.iter().map(|i| i.as_str().map(str::to_string).ok_or_else(bad)).collect(),
        _ => Err(bad()),
    }
}

/// 넘기기 문서를 읽는다. 모르는 키 · 빠진 키 · 틀린 타입은 `Err(한 줄)` — 부르는 쪽이 종료 2
pub fn parse(text: &str) -> Result<Handoff, String> {
    parse_for(text, cfg!(windows))
}

/// `parse` 의 OS 를 고른 꼴 — 시험이 두 OS 의 문서를 같은 곳에서 읽는다
pub fn parse_for(text: &str, windows: bool) -> Result<Handoff, String> {
    let doc = json::parse(text).ok_or_else(|| String::from("handoff: not a JSON document"))?;
    let mut known: Vec<&str> = KEYS.to_vec();
    if windows {
        known.extend(WINDOWS_KEYS);
    }
    unknown_keys("the handoff", &doc, &known)?;
    let host = field(&doc, "host");
    unknown_keys("host", host, &HOST_KEYS)?;
    let restart = field(&doc, "restart");
    unknown_keys("restart", restart, &RESTART_KEYS)?;
    let helper = field(&doc, "helper");
    unknown_keys("helper", helper, &HELPER_KEYS)?;
    let mut repos = Vec::new();
    let Value::Array(items) = field(&doc, "repos") else {
        return Err(String::from("handoff: repos must be a list"));
    };
    for item in items {
        unknown_keys("repos", item, &REPO_KEYS)?;
        repos.push(Repo {
            name: string(item, "name")?,
            url: string(item, "url")?,
            token_file: opt_string(item, "token_file")?,
        });
    }
    let argv = strings(restart, "argv")?;
    if argv.is_empty() {
        return Err(String::from("handoff: restart argv is empty"));
    }
    Ok(Handoff {
        server: string(&doc, "server")?,
        token: string(&doc, "token")?,
        pool: string(&doc, "pool")?,
        lanes: int(&doc, "lanes", 1, 64)? as u32,
        name: string(&doc, "name")?,
        data_dir: PathBuf::from(string(&doc, "data_dir")?),
        grace_seconds: int(&doc, "grace_seconds", 1, i64::MAX)? as u64,
        keep_workspace_on_failure: boolean(&doc, "keep_workspace_on_failure")?,
        git_fetch_timeout_seconds: int(&doc, "git_fetch_timeout_seconds", 1, i64::MAX)? as u64,
        server_name: string(&doc, "server_name")?,
        accept_any: boolean(&doc, "accept_any")?,
        host: Host {
            interval_seconds: int(host, "interval_seconds", 2, i64::MAX)?,
            gpu: string(host, "gpu")?,
            top_processes: int(host, "top_processes", i64::MIN, i64::MAX)?,
            history_samples: int(host, "history_samples", 1, i64::MAX)?,
        },
        repos,
        python: opt_string(&doc, "python")?,
        once: boolean(&doc, "once")?,
        following: boolean(&doc, "following")?,
        follow_tail: opt_string(&doc, "follow_tail")?,
        restart: Restart {
            argv,
            drop_env: strings(restart, "drop_env")?,
            stamp_env: string(restart, "stamp_env")?,
        },
        tree_cache_max_bytes: int(&doc, "tree_cache_max_bytes", 0, i64::MAX)? as u64,
        pair_secret: string(&doc, "pair_secret")?,
        helper: Helper { argv: strings(helper, "argv")?, tail: strings(helper, "tail")? },
        configured_server: string(&doc, "configured_server")?,
        session_lock_by_front: if windows { boolean(&doc, "session_lock_by_front")? } else { false },
    })
}

/// 읽을 것을 끝까지 읽고 닫는다 — 성공이든 실패든 `reader` 는 이 함수가 가져가 닫는다. 닫지 않으면
/// rcmw 가 띄우는 잡이 그 핸들을 물려받는다(Windows 의 `CreateProcess` 는 상속 가능한 핸들을 모두
/// 넘긴다, WM79). POSIX fd 와 Windows 핸들이 같은 길이다
pub fn read_document<R: std::io::Read>(reader: R, what: &str) -> Result<String, String> {
    use std::io::Read;
    let mut reader = reader;
    let mut out = Vec::new();
    let read = (&mut reader).take(MAX_BYTES as u64 + 1).read_to_end(&mut out);
    drop(reader); // mutcheck: rcmw-win-handoff-handle-leaks
    read.map_err(|e| format!("handoff: cannot read {what}: {e}"))?;
    if out.len() > MAX_BYTES {
        return Err(String::from("handoff: the document is too large"));
    }
    String::from_utf8(out).map_err(|_| String::from("handoff: not UTF-8"))
}

/// fd 를 끝까지 읽고 닫는다(성공이든 실패든 닫는다)
#[cfg(unix)]
pub fn read_fd(fd: i32) -> Result<String, String> {
    use std::os::fd::FromRawFd;
    if unsafe { libc::fcntl(fd, libc::F_GETFD) } == -1 {
        return Err(format!("handoff: fd {fd} is not open"));
    }
    // SAFETY: 앞단이 이 프로세스에 넘긴 fd 이고 여기서만 쓴다. File 이 닫는다
    let file = unsafe { std::fs::File::from_raw_fd(fd) };
    read_document(file, &format!("fd {fd}"))
}

/// Windows 는 인계 문서를 상속 핸들로 받는다(`--handoff-handle`, R2). 앞단이 이 프로세스에 넘긴
/// 핸들이고 여기서만 쓴다 — `File` 이 닫는다. 열려 있지 않은 값이면 이유와 함께 거절한다
#[cfg(windows)]
pub fn read_handle(handle: u64) -> Result<String, String> {
    use std::os::windows::io::FromRawHandle;
    use windows_sys::Win32::Foundation::{GetHandleInformation, HANDLE};
    let raw = handle as usize as HANDLE;
    let mut flags = 0u32;
    // SAFETY: 값만 보는 호출이다 — 열려 있지 않은 핸들이면 0
    if unsafe { GetHandleInformation(raw, &mut flags) } == 0 {
        return Err(format!("handoff: handle {handle} is not open"));
    }
    // SAFETY: 앞단이 넘긴, 이 프로세스만 쓰는 핸들이다. 이 `File` 이 읽은 뒤 닫는다
    let file = unsafe { std::fs::File::from_raw_handle(raw as *mut std::ffi::c_void) };
    read_document(file, &format!("handle {handle}"))
}

/// `Source` 에서 읽는다
pub fn read_source(source: Source) -> Result<String, String> {
    match source {
        #[cfg(unix)]
        Source::Fd(fd) => read_fd(fd),
        #[cfg(windows)]
        Source::Handle(h) => read_handle(h),
        #[allow(unreachable_patterns)]
        other => Err(format!("handoff: {other:?} is not a source on this OS")),
    }
}

#[cfg(test)]
mod tests {
    use super::*;

    /// 이 모듈의 시험 문서는 POSIX 꼴이다(`sample`) — Windows 꼴은 `sample_windows` 와 `parse_for`
    fn parse(text: &str) -> Result<Handoff, String> {
        parse_for(text, false)
    }

    fn vector() -> Value {
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../tests/vectors/worker/handoff_keys.json");
        json::parse(&std::fs::read_to_string(path).unwrap()).unwrap()
    }

    fn names(v: &Value) -> Vec<String> {
        match v {
            Value::Array(items) => items.iter().map(|i| i.as_str().unwrap().to_string()).collect(),
            _ => panic!("not a list"),
        }
    }

    fn sample() -> String {
        concat!(
            r#"{"accept_any": true, "configured_server": "http://127.0.0.1:8790", "#,
            r#""data_dir": "/tmp/rcm-w", "follow_tail": null, "#,
            r#""following": true, "git_fetch_timeout_seconds": 600, "grace_seconds": 10, "#,
            r#""helper": {"argv": ["/py", "-P", "-c", "h", "/src"], "tail": ["worker"]}, "#,
            r#""host": {"gpu": "auto", "history_samples": 60, "interval_seconds": 5, "#,
            r#""top_processes": 5}, "keep_workspace_on_failure": true, "lanes": 2, "#,
            r#""name": "build-02", "once": false, "pair_secret": "", "pool": "mac", "python": "3.11.15", "#,
            r#""repos": [{"name": "app", "token_file": null, "url": "https://g/app.git"}], "#,
            r#""restart": {"argv": ["/py", "-P", "-c", "x", "worker"], "#,
            r#""drop_env": ["RCM_FOLLOWED"], "stamp_env": "RCM_WORKER_RESTARTED_AT"}, "#,
            r#""server": "http://127.0.0.1:8790", "server_name": "", "token": "tké", "#,
            r#""tree_cache_max_bytes": 4294967296}"#
        )
        .to_string()
    }

    #[test]
    fn rw23_p3r1_6_debug_never_prints_the_token() {
        // P3 1라운드 #6 — `{:?}` 로 찍힌 넘기기 문서(패닉 · 로그)에 토큰이 없다
        let h = parse(&sample()).unwrap();
        let shown = format!("{h:?}");
        assert!(!shown.contains("tk\u{e9}") && !shown.contains("tké"), "{shown}");
        assert!(shown.contains("token: <redacted>"), "{shown}");
        assert!(shown.contains("server: \"http://127.0.0.1:8790\""), "{shown}");
    }

    #[test]
    fn rp51_debug_never_prints_the_pair_secret_either() {
        // RP51 — 토큰과 짝짓기 비밀 둘 다 `<redacted>` 로 찍힌다(값은 이 시험이 만든다)
        let secret = format!("{}.{}", "ab".repeat(16), "0b".repeat(32));
        let text = sample().replacen("\"pair_secret\": \"\"", &format!("\"pair_secret\": \"{secret}\""), 1);
        let h = parse(&text).unwrap();
        assert_eq!(h.pair_secret, secret);
        let shown = format!("{h:?}");
        assert!(!shown.contains(&secret) && !shown.contains(&"0b".repeat(32)), "{shown}");
        assert_eq!(shown.matches("<redacted>").count(), 2, "{shown}");
        assert!(shown.contains("pair_secret: <redacted>"), "{shown}");
    }

    #[test]
    fn rw32_d_the_key_lists_are_the_vectors() {
        let v = vector();
        assert_eq!(names(v.get("keys").unwrap()), KEYS);
        assert_eq!(names(v.get("host_keys").unwrap()), HOST_KEYS);
        assert_eq!(names(v.get("repo_keys").unwrap()), REPO_KEYS);
        assert_eq!(names(v.get("restart_keys").unwrap()), RESTART_KEYS);
        assert_eq!(names(v.get("helper_keys").unwrap()), HELPER_KEYS);
    }

    #[test]
    fn rw23_a_handoff_document_reads_every_field() {
        let h = parse(&sample()).unwrap();
        assert_eq!(h.server, "http://127.0.0.1:8790");
        assert_eq!(h.token, "tk\u{e9}");
        assert_eq!((h.pool.as_str(), h.lanes, h.name.as_str()), ("mac", 2, "build-02"));
        assert_eq!(h.data_dir, PathBuf::from("/tmp/rcm-w"));
        assert_eq!((h.grace_seconds, h.git_fetch_timeout_seconds), (10, 600));
        assert!(h.keep_workspace_on_failure && h.accept_any && h.following && !h.once);
        assert_eq!(h.host.interval_seconds, 5);
        assert_eq!(h.host.gpu, "auto");
        assert_eq!(h.repos, vec![Repo {
            name: "app".into(),
            url: "https://g/app.git".into(),
            token_file: None
        }]);
        assert_eq!(h.python.as_deref(), Some("3.11.15"));
        assert_eq!(h.follow_tail, None);
        assert_eq!(h.restart.argv, ["/py", "-P", "-c", "x", "worker"]);
        assert_eq!(h.restart.drop_env, ["RCM_FOLLOWED"]);
        assert_eq!(h.restart.stamp_env, "RCM_WORKER_RESTARTED_AT");
    }

    #[test]
    fn sh50_the_handoff_carries_the_file_cache_limit_and_zero_means_off() {
        // SH50 — 앞단이 넘긴 `tree_cache_max_bytes` 를 그대로 읽는다. `0` 은 끔이라 그대로 `0`
        assert_eq!(parse(&sample()).unwrap().tree_cache_max_bytes, 4_294_967_296);
        let off = sample().replacen("\"tree_cache_max_bytes\": 4294967296", "\"tree_cache_max_bytes\": 0", 1);
        assert_eq!(parse(&off).unwrap().tree_cache_max_bytes, 0);
        let small = sample().replacen("4294967296", "134217728", 1);
        assert_eq!(parse(&small).unwrap().tree_cache_max_bytes, 134_217_728);
    }

    #[test]
    fn sh50_a_negative_or_non_integer_cache_limit_is_refused() {
        for bad in ["-1", "\"lots\"", "1.5", "null", "true"] {
            let text = sample().replacen("\"tree_cache_max_bytes\": 4294967296", &format!("\"tree_cache_max_bytes\": {bad}"), 1);
            let err = parse(&text).unwrap_err();
            assert!(err.contains("tree_cache_max_bytes"), "{bad}: {err}");
        }
    }

    #[test]
    fn rw32_d_an_unknown_key_is_refused_not_ignored() {
        let text = sample().replacen("{\"accept_any\"", "{\"not_a_key\": \"x\", \"accept_any\"", 1);
        let err = parse(&text).unwrap_err();
        assert!(err.contains("not_a_key"), "{err}");
        // [host] · repos · restart 안의 모르는 키도
        let text = sample().replacen("\"gpu\": \"auto\"", "\"gpu\": \"auto\", \"fan\": 1", 1);
        assert!(parse(&text).unwrap_err().contains("fan"));
        let text = sample().replacen("\"stamp_env\"", "\"keep\": 1, \"stamp_env\"", 1);
        assert!(parse(&text).unwrap_err().contains("keep"));
        let text = sample().replacen("\"token_file\": null", "\"token_file\": null, \"x\": 2", 1);
        assert!(parse(&text).unwrap_err().contains("x"));
    }

    #[test]
    fn rw32_d_a_missing_key_or_a_wrong_type_is_refused() {
        let text = sample().replacen("\"lanes\": 2, ", "", 1);
        assert!(parse(&text).unwrap_err().contains("lanes"));
        let text = sample().replacen("\"lanes\": 2", "\"lanes\": \"2\"", 1);
        assert!(parse(&text).unwrap_err().contains("lanes"));
        let text = sample().replacen("\"lanes\": 2", "\"lanes\": 0", 1);
        assert!(parse(&text).unwrap_err().contains("lanes"));
        assert!(parse("[1]").is_err());
        assert!(parse("{").is_err());
    }

    #[test]
    fn rw23_the_argv_names_the_fd_and_ignores_the_tail() {
        let args: Vec<String> = ["--handoff-fd", "7", "--", "worker", "--server", "http://x"]
            .iter()
            .map(|s| s.to_string())
            .collect();
        assert_eq!(parse_args(&args), Ok(7));
        assert!(parse_args(&["--handoff-fd".into()]).is_err());
        assert!(parse_args(&["--handoff-fd".into(), "x".into()]).is_err());
        assert!(parse_args(&["--config".into(), "w.toml".into()]).is_err());
        assert!(parse_args(&[]).is_err());
    }

    #[cfg(unix)]
    #[test]
    fn rw23_the_fd_is_read_and_closed() {
        use std::io::{Seek, Write};
        use std::os::fd::IntoRawFd;
        let dir = std::env::temp_dir().join(format!("rcmw-handoff-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("doc");
        let mut f = std::fs::File::create(&path).unwrap();
        f.write_all(sample().as_bytes()).unwrap();
        f.rewind().unwrap();
        drop(f);
        let fd = std::fs::File::open(&path).unwrap().into_raw_fd();
        assert_eq!(read_fd(fd).unwrap(), sample());
        std::fs::remove_dir_all(&dir).unwrap();
    }

    fn sample_windows() -> String {
        sample().replacen("{\"accept_any\"", "{\"session_lock_by_front\": true, \"accept_any\"", 1)
    }

    #[test]
    fn wm125_the_windows_document_carries_the_front_lock_key_and_a_posix_one_refuses_it() {
        // WM125 — Windows 문서만 `session_lock_by_front` 를 가진다(벡터의 windows_keys)
        let h = parse_for(&sample_windows(), true).unwrap();
        assert!(h.session_lock_by_front);
        assert!(!parse_for(&sample(), false).unwrap().session_lock_by_front);
        let err = parse_for(&sample_windows(), false).unwrap_err();
        assert!(err.contains("session_lock_by_front"), "{err}");
        let err = parse_for(&sample(), true).unwrap_err();
        assert!(err.contains("session_lock_by_front"), "{err}");
        let wrong = sample_windows().replacen("\"session_lock_by_front\": true", "\"session_lock_by_front\": 1", 1);
        assert!(parse_for(&wrong, true).unwrap_err().contains("session_lock_by_front"));
    }

    #[test]
    fn wm125_the_vector_lists_the_windows_keys_and_the_exit_codes() {
        let v = vector();
        assert_eq!(names(v.get("windows_keys").unwrap()), WINDOWS_KEYS);
        let codes = v.get("windows_exit_codes").unwrap();
        let code = |k: &str| codes.get(k).unwrap().as_strict_int().unwrap() as i32;
        assert_eq!((code("restart"), code("leaving"), code("left")), (EXIT_RESTART, EXIT_LEAVING, EXIT_LEFT));
        assert_eq!((EXIT_RESTART, EXIT_LEAVING, EXIT_LEFT), (70, 71, 72));
    }

    #[test]
    fn wm79_the_argv_names_the_fd_on_posix_and_the_handle_on_windows() {
        let a = |v: &[&str]| v.iter().map(|s| s.to_string()).collect::<Vec<String>>();
        assert_eq!(parse_source(&a(&["--handoff-fd", "7", "--", "worker"]), false), Ok(Source::Fd(7)));
        assert_eq!(parse_source(&a(&["--handoff-handle", "1234", "--", "worker", "--server", "x"]), true), Ok(Source::Handle(1234)));
        // 다른 OS 의 플래그 · 빠진 값 · 0 · 숫자 아님은 거절
        assert!(parse_source(&a(&["--handoff-handle", "1234"]), false).is_err());
        assert!(parse_source(&a(&["--handoff-fd", "7"]), true).is_err());
        assert!(parse_source(&a(&["--handoff-handle"]), true).is_err());
        assert!(parse_source(&a(&["--handoff-handle", "0"]), true).is_err());
        assert!(parse_source(&a(&["--handoff-handle", "-3"]), true).is_err());
        assert!(parse_source(&a(&["--handoff-handle", "x"]), true).is_err());
        assert!(parse_source(&a(&["--handoff-handle", "9", "extra"]), true).is_err());
        assert!(parse_source(&[], true).is_err());
    }

    struct Probe {
        inner: std::io::Cursor<Vec<u8>>,
        closed: std::rc::Rc<std::cell::Cell<bool>>,
    }

    impl std::io::Read for Probe {
        fn read(&mut self, buf: &mut [u8]) -> std::io::Result<usize> {
            self.inner.read(buf)
        }
    }

    impl Drop for Probe {
        fn drop(&mut self) {
            self.closed.set(true);
        }
    }

    fn probe(bytes: &[u8]) -> (Probe, std::rc::Rc<std::cell::Cell<bool>>) {
        let closed = std::rc::Rc::new(std::cell::Cell::new(false));
        (Probe { inner: std::io::Cursor::new(bytes.to_vec()), closed: closed.clone() }, closed)
    }

    #[test]
    fn wm79_the_document_is_read_and_its_handle_closed_so_no_job_inherits_it() {
        // WM79 — 읽은 뒤 핸들을 닫는다(성공 · 너무 큼 · UTF-8 아님 · 읽기 실패 모두). 닫지 않으면
        // rcmw 가 띄우는 잡이 그 핸들을 상속 목록에 받는다
        let (p, closed) = probe(sample().as_bytes());
        assert_eq!(read_document(p, "handle 4").unwrap(), sample());
        assert!(closed.get(), "the reader was not closed");
        let (p, closed) = probe(&vec![b'x'; MAX_BYTES + 1]);
        assert!(read_document(p, "handle 4").unwrap_err().contains("too large"));
        assert!(closed.get());
        let (p, closed) = probe(&[0xff, 0xfe]);
        assert!(read_document(p, "handle 4").unwrap_err().contains("UTF-8"));
        assert!(closed.get());
    }

    #[test]
    fn wm79_a_document_of_exactly_the_limit_is_read() {
        let (p, _) = probe(&vec![b'x'; MAX_BYTES]);
        assert_eq!(read_document(p, "fd 3").unwrap().len(), MAX_BYTES);
    }

    #[cfg(windows)]
    fn handle_is_open(handle: u64) -> bool {
        use windows_sys::Win32::Foundation::HANDLE;
        use windows_sys::Win32::Foundation::GetHandleInformation;
        let mut flags = 0u32;
        // SAFETY: 값만 보는 호출이다 — 닫힌 핸들이면 0 을 돌려준다
        unsafe { GetHandleInformation(handle as usize as HANDLE, &mut flags) != 0 }
    }

    #[cfg(windows)]
    #[test]
    fn wm79_the_inherited_handle_is_read_and_closed_on_windows() {
        use std::io::{Seek, Write};
        use std::os::windows::io::IntoRawHandle;
        let dir = std::env::temp_dir().join(format!("rcmw-handoff-handle-{}", std::process::id()));
        std::fs::create_dir_all(&dir).unwrap();
        let path = dir.join("doc");
        let mut f = std::fs::OpenOptions::new().read(true).write(true).create(true).truncate(true).open(&path).unwrap();
        f.write_all(sample_windows().as_bytes()).unwrap();
        f.rewind().unwrap();
        let handle = f.into_raw_handle() as usize as u64;
        assert!(handle_is_open(handle));
        assert_eq!(read_handle(handle).unwrap(), sample_windows());
        assert!(!handle_is_open(handle), "the handle is still open — a job would inherit it");
        std::fs::remove_dir_all(&dir).unwrap();
    }

    #[cfg(windows)]
    #[test]
    fn wm79_a_handle_that_is_not_open_is_refused_with_a_reason() {
        let err = read_handle(0xdead_0000).unwrap_err();
        assert!(err.contains("handoff") && err.contains("handle"), "{err}");
    }
}
