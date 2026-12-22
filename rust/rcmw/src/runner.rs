//! 잡 실행기(M5u PR3 · RW6 · RW7 · RW8 · RW9, 정본은 Python `src/remote_ci_monitor/runner.py` 의
//! `run_job` · `_pump` · `_reap_group` · `_abandon` · `_not_started` · `build_env` · `_launch_error`, 그리고
//! `remote_worker.py` 의 `_result_outcome`).
//!
//! 규칙(Python 러너 그대로):
//! - 프리셋의 `argv` 만, 셸 없이, `cwd = workspace`. 새 세션 · 새 그룹의 리더(`setsid`, pid = pgid =
//!   sid). env 는 비우고 `build_env` 만(워커의 환경 · 토큰이 새지 않는다). stdin 은 `/dev/null`,
//!   stdout · stderr 는 한 파이프. 신호 마스크는 비고 무시된 신호는 기본 처분으로, 3번 이상의 fd 는
//!   물려주지 않는다(m5u F15~F17 · §4.7).
//! - `argv[0]` 은 Python `_posixsubprocess` 처럼 잡의 PATH(없으면 `/bin:/usr/bin`)의 후보마다
//!   `execve` 를 해 본다 — `execvp` 의 `/bin/sh` 물러남이 없고 env 순서가 `build_env` 의 순서다.
//! - 첫 점검은 띄운 직후 곧바로, 이후 1초 박자. 취소 · 시간초과 · 멈춤이면 그룹에 SIGTERM,
//!   `grace_seconds` 뒤 SIGKILL(손자까지). 시간초과와 `started` · `finished` 는 벽시계, SIGTERM 에서
//!   SIGKILL 까지와 박자는 단조 시계다(결정 333).
//! - 출력은 줄 단위로 로그 파일과 관찰자에 같은 바이트를 준다. 개행 없는 긴 출력은 `MAX_LINE_BYTES`
//!   를 넘으면 그 자리에 `\n` 을 붙여 흘리고, EOF 뒤 남은 조각에도 `\n` 을 붙인다. 바이트로만 다룬다.
//! - 표식 잡(`irreversible`)은 같은 바이너리의 `rcmw supervise` 로 감싸고, 리더가 끝나면 남은 그룹을
//!   거둔다(S7, 결정 339-c). 감독자의 미시작 표지 + 125 는 그 코드로 읽는다.
//! - 종료 코드로 실패를 내지 않는다. 시작 실패는 `RunnerError` — 문구가 아니라 코드다.

use std::ffi::OsString;
#[cfg(unix)]
use std::ffi::{CString, OsStr};
use std::fs::{File, OpenOptions};
use std::io::{self, Read, Write};
#[cfg(unix)]
use std::os::fd::AsRawFd;
#[cfg(unix)]
use std::os::unix::process::{CommandExt, ExitStatusExt};
use std::path::{Path, PathBuf};
use std::process::{Child, Command, ExitStatus, Stdio};
use std::sync::atomic::{AtomicBool, Ordering};
use std::sync::{Arc, mpsc};
use std::time::{Duration, Instant};

#[cfg(windows)]
use crate::os::OsStrBytes;
#[cfg(unix)]
use std::os::unix::ffi::OsStrExt;
use crate::outbox::json::{self, Value};
use crate::tools;

/// 그룹을 끝내는 신호 — POSIX 는 SIGKILL, Windows 는 트리를 끝내는 자리표시(번호만 같다)
#[cfg(unix)]
const SIGKILL: libc::c_int = libc::SIGKILL;
#[cfg(windows)]
const SIGKILL: libc::c_int = 9;

pub const READ_CHUNK: usize = 65536;
pub const POLL_SECONDS: f64 = 1.0;
pub const MAX_LINE_BYTES: usize = 64 * 1024;
/// 감독자가 명령을 띄우지 못했을 때의 종료와 표지(`supervise.rs` 와 같다)
pub const SUPERVISOR_NOT_STARTED_EXIT: i32 = crate::supervise::NOT_STARTED_EXIT;
pub const SUPERVISOR_MARKER: &[u8] = crate::supervise::NOT_STARTED_MARKER.as_bytes();
/// S7 — 리더가 끝난 뒤 그룹 소멸(ESRCH)을 확인하는 창
pub const GROUP_GONE_WAIT_SECONDS: f64 = 2.0;
/// 잡이 도는 단계의 이름(`core/model.py` 의 `PHASE_EXECUTING`)
pub const PHASE_EXECUTING: &str = "executing";
/// Python `os.defpath` — 잡 env 에 PATH 가 없을 때 `argv[0]` 을 찾는 자리
#[cfg(unix)]
const DEFPATH: &str = "/bin:/usr/bin";

/// 러너의 단조 시계 — Python `time.monotonic()` 과 같은 것(Windows 는 플랫폼 층의 시계)
#[cfg(windows)]
pub fn monotonic() -> f64 {
    crate::os::monotonic_ns() as f64 / 1e9
}

/// 러너의 단조 시계 — Python `time.monotonic()` 과 같은 것(macOS CLOCK_UPTIME_RAW, 그 밖 MONOTONIC)
#[cfg(unix)]
pub fn monotonic() -> f64 {
    #[cfg(target_os = "macos")]
    const CLOCK: libc::clockid_t = libc::CLOCK_UPTIME_RAW;
    #[cfg(not(target_os = "macos"))]
    const CLOCK: libc::clockid_t = libc::CLOCK_MONOTONIC;
    let mut ts = libc::timespec { tv_sec: 0, tv_nsec: 0 };
    unsafe { libc::clock_gettime(CLOCK, &mut ts) };
    ts.tv_sec as f64 + ts.tv_nsec as f64 / 1e9
}

/// 벽시계(UNIX 초)
pub fn wall() -> f64 {
    std::time::SystemTime::now()
        .duration_since(std::time::UNIX_EPOCH)
        .map(|d| d.as_secs_f64())
        .unwrap_or(0.0)
}

/// Python `OSError(errno)` 이 만드는 예외 클래스 이름(결정 376, 벡터 `error_class`)
pub fn error_class(errno: Option<i32>) -> &'static str {
    let Some(e) = errno else {
        return "OSError";
    };
    match e {
        libc::EAGAIN | libc::EALREADY | libc::EINPROGRESS => "BlockingIOError",
        libc::ECHILD => "ChildProcessError",
        #[cfg(unix)]
        libc::EPIPE | libc::ESHUTDOWN => "BrokenPipeError",
        #[cfg(windows)]
        libc::EPIPE => "BrokenPipeError",
        libc::ECONNABORTED => "ConnectionAbortedError",
        libc::ECONNREFUSED => "ConnectionRefusedError",
        libc::ECONNRESET => "ConnectionResetError",
        libc::EEXIST => "FileExistsError",
        libc::ENOENT => "FileNotFoundError",
        libc::EISDIR => "IsADirectoryError",
        libc::ENOTDIR => "NotADirectoryError",
        libc::EINTR => "InterruptedError",
        libc::EACCES | libc::EPERM => "PermissionError",
        libc::ESRCH => "ProcessLookupError",
        libc::ETIMEDOUT => "TimeoutError",
        _ => "OSError",
    }
}

// ── 잡의 모양 ────────────────────────────────────────────────────────────────

/// 잡의 출처(`core/model.py` 의 `Source` 가운데 env 가 쓰는 칸)
#[derive(Debug, Clone, Default)]
pub struct Source {
    pub mode: String,
    pub ref_: Option<String>,
    pub base_sha: Option<String>,
    pub dirty: Option<bool>,
}

/// 마스킹(릴리스 비밀 → `****`) — 로그 파일과 관찰자에 주기 전에 거친다
pub type Mask = Arc<dyn Fn(&[u8]) -> Vec<u8> + Send + Sync>;

/// 실행에 필요한 것 전부(Python `RunSpec`)
#[derive(Clone)]
pub struct RunSpec {
    pub job_id: i64,
    pub preset_name: String,
    pub argv: Vec<String>,
    /// 프리셋 env(순서 그대로)
    pub env: Vec<(String, String)>,
    pub env_passthrough: Vec<String>,
    pub timeout_seconds: Option<u64>,
    /// 잡 입력(순서 그대로, 값은 JSON)
    pub inputs: Vec<(String, Value)>,
    pub requester_label: String,
    pub source: Source,
    pub workspace: PathBuf,
    pub log_path: PathBuf,
    pub grace_seconds: u64,
    /// 시작 전에 최종 환경에서 찾아야 하는 도구(이름 또는 절대 경로)
    pub requires: Vec<String>,
    pub mask: Option<Mask>,
    /// claim 이 얼린 표식 — 감독자 아래에서 돌고 끝에 그룹을 거둔다
    pub irreversible: bool,
    pub disconnect_grace_seconds: Option<u64>,
}

/// Python `core.inputs.env_for_inputs`: `RCM_INPUT_<이름>` — 영숫자 밖은 `_`, 대문자. 참 · 거짓은
/// `1` · `0`, 그 밖은 `str(value)`
pub fn env_for_inputs(inputs: &[(String, Value)]) -> Vec<(String, String)> {
    let mut out: Vec<(String, String)> = Vec::new();
    for (name, value) in inputs {
        let key: String = name.chars().map(|c| if c.is_ascii_alphanumeric() { c.to_ascii_uppercase() } else { '_' }).collect();
        let text = match value {
            Value::Bool(b) => (if *b { "1" } else { "0" }).to_string(),
            Value::Str(s) => s.clone(),
            Value::Int(n) => n.to_string(),
            Value::BigInt(s) => s.clone(),
            Value::Float(f) => json::py_float_repr(*f),
            Value::Null => "None".to_string(),
            other => json::dumps_sorted(other),
        };
        set(&mut out, format!("RCM_INPUT_{key}"), text);
    }
    out
}

/// 환경 변수 이름이 같은가 — Windows 의 이름은 대소문자를 가리지 않는다(`Path` 와 `PATH` 는 하나다)
fn env_name_eq(a: &[u8], b: &[u8]) -> bool {
    if cfg!(windows) { a.eq_ignore_ascii_case(b) } else { a == b }
}

/// 순서 있는 사전의 `d[k] = v` — 있으면 그 자리의 값만 바꾼다(Python `dict`)
fn set<K: PartialEq, V>(map: &mut Vec<(K, V)>, key: K, value: V) {
    match map.iter_mut().find(|(k, _)| *k == key) {
        Some(slot) => slot.1 = value,
        None => map.push((key, value)),
    }
}

/// Windows 가 모든 잡에 늘 주는 이름(Python `winrules.BASE_ENV_NAMES` — 없으면 자식이 소켓도 못 연다).
/// 공유 벡터 `windows_job_env.json` 의 `base_names` 와 같아야 한다
pub const BASE_ENV_NAMES: [&str; 19] = [
    "SYSTEMROOT",
    "WINDIR",
    "SYSTEMDRIVE",
    "COMSPEC",
    "PATHEXT",
    "TEMP",
    "TMP",
    "USERPROFILE",
    "HOMEDRIVE",
    "HOMEPATH",
    "APPDATA",
    "LOCALAPPDATA",
    "PROGRAMDATA",
    "PROGRAMFILES",
    "PROGRAMFILES(X86)",
    "PROGRAMW6432",
    "NUMBER_OF_PROCESSORS",
    "PROCESSOR_ARCHITECTURE",
    "OS",
];

/// Python `winrules.env_get`: 같은 글자의 이름이 먼저, 없으면 대소문자를 가리지 않고 처음 만난 것
fn env_get<'a>(environ: &'a [(String, String)], name: &str) -> Option<&'a str> {
    let exact = environ.iter().find(|(k, _)| k == name);
    let found = exact.or_else(|| {
        let wanted = name.to_uppercase();
        environ.iter().find(|(k, _)| k.to_uppercase() == wanted)
    });
    found.map(|(_, v)| v.as_str())
}

/// Python `jobenv.windows_job_env`(결정 457): 늘 주는 기본 이름 → `env_passthrough` → 프리셋 env.
/// `HOME` 을 달라고 했는데 없으면 `USERPROFILE` 값을 준다. 이름은 대소문자를 가리지 않으므로 뒤
/// 단계가 앞 단계의 `Path` 를 `PATH` 로도 덮는다 — 결과에 겹치는 이름이 없고 이름의 글자는 마지막에
/// 적은 대로다(자리는 처음 놓인 곳). 플랫폼과 무관한 규칙이라 Linux 에서도 시험한다
pub fn windows_job_env(
    env_passthrough: &[String],
    preset_env: &[(String, String)],
    environ: &[(String, String)],
) -> Vec<(String, String)> {
    let mut base: Vec<(String, String)> = Vec::new();
    for name in BASE_ENV_NAMES { // mutcheck: rcmw-win-job-env-base-layer-missing
        if let Some(value) = env_get(environ, name) {
            base.push((name.to_string(), value.to_string()));
        }
    }
    let mut passed: Vec<(String, String)> = Vec::new();
    for name in env_passthrough {
        let mut value = env_get(environ, name);
        if value.is_none() && name.to_uppercase() == "HOME" {
            value = env_get(environ, "USERPROFILE");
        }
        if let Some(value) = value {
            set(&mut passed, name.clone(), value.to_string());
        }
    }
    let mut chosen: Vec<(String, (String, String))> = Vec::new();
    for layer in [&base, &passed, &preset_env.to_vec()] {
        for (name, value) in layer {
            set(&mut chosen, name.to_uppercase(), (name.clone(), value.clone()));
        }
    }
    chosen.into_iter().map(|(_, pair)| pair).collect()
}

/// Python `build_env`: env_passthrough → preset.env → `RCM_*` 아홉 → `RCM_INPUT_*` 순으로 덮어쓴다.
/// 워커의 환경은 passthrough 에 든 이름만 온다. Windows 는 그 밑에 기본 이름을 깔고(`windows_job_env`)
/// 끝에 이름의 대소문자 겹침을 지운다 — 프리셋의 `rcm_job_id` 가 이기지 않게
pub fn build_env(spec: &RunSpec, environ: &[(OsString, OsString)]) -> Vec<(OsString, OsString)> {
    build_env_for(spec, environ, cfg!(windows))
}

/// `build_env` 의 플랫폼 인자판 — Linux 에서도 Windows 쪽 길을 시험한다
pub fn build_env_for(spec: &RunSpec, environ: &[(OsString, OsString)], windows: bool) -> Vec<(OsString, OsString)> {
    let mut env: Vec<(OsString, OsString)> = Vec::new();
    let ours = |k: &str, v: String| (OsString::from(k), OsString::from(v));
    let mut later: Vec<(OsString, OsString)> = Vec::new();
    if windows {
        let text: Vec<(String, String)> = environ
            .iter()
            .map(|(k, v)| (k.to_string_lossy().into_owned(), v.to_string_lossy().into_owned()))
            .collect();
        for (k, v) in windows_job_env(&spec.env_passthrough, &spec.env, &text) {
            env.push((OsString::from(k), OsString::from(v)));
        }
    } else {
        for key in &spec.env_passthrough {
            if let Some((_, v)) = environ.iter().find(|(k, _)| env_name_eq(&k.as_bytes(), key.as_bytes())) {
                set(&mut env, OsString::from(key), v.clone());
            }
        }
        later.extend(spec.env.iter().map(|(k, v)| ours(k, v.clone())));
    }
    later.extend([
        ours("RCM_JOB_ID", spec.job_id.to_string()),
        ours("RCM_PRESET", spec.preset_name.clone()),
        ours("RCM_REQUESTER", spec.requester_label.clone()),
        ours("RCM_SOURCE_MODE", spec.source.mode.clone()),
        ours("RCM_REF", spec.source.ref_.clone().unwrap_or_default()),
        ours("RCM_BASE_SHA", spec.source.base_sha.clone().unwrap_or_default()),
        ours("RCM_DIRTY", (if spec.source.dirty == Some(true) { "1" } else { "0" }).to_string()),
        ours("RCM_WORKSPACE", spec.workspace.to_string_lossy().into_owned()),
        ours("RCM_LOG_FILE", spec.log_path.to_string_lossy().into_owned()),
    ]);
    later.extend(env_for_inputs(&spec.inputs).into_iter().map(|(k, v)| ours(&k, v)));
    for (k, v) in later {
        set(&mut env, k, v);
    }
    if windows {
        let names: Vec<String> = env.iter().map(|(k, _)| k.to_string_lossy().into_owned()).collect();
        let keep: Vec<bool> = names.iter().map(|k| *k == k.to_uppercase() || !names.contains(&k.to_uppercase())).collect();
        let mut i = 0;
        env.retain(|_| {
            i += 1;
            keep[i - 1]
        });
    }
    env
}

// ── 실패 ─────────────────────────────────────────────────────────────────────

/// 프로세스를 띄우지 못했다(Python `RunnerError`). 문구가 아니라 코드(`outcome.PREFLIGHT_CODES`)를
/// 들고, 원문은 `log` 로 보호된 잡 로그에만 간다
#[derive(Debug, Clone, PartialEq)]
pub struct RunnerError {
    pub code: String,
    /// 공개 인자(`args_public`)
    pub args: Vec<(String, String)>,
    pub log: String,
    /// 그룹이 사라졌다는 확인(띄우지 못했으면 참). None 은 모름(Python 의 속성이 없는 경우)
    pub group_gone: Option<bool>,
}

impl RunnerError {
    pub fn new(code: &str, log: String) -> RunnerError {
        RunnerError { code: code.into(), args: Vec::new(), log, group_gone: None }
    }

    fn arg(mut self, key: &str, value: &str) -> RunnerError {
        self.args.push((key.into(), value.into()));
        self
    }

    fn gone(mut self, gone: Option<bool>) -> RunnerError {
        self.group_gone = gone;
        self
    }
}

/// `run_job` 이 결과 대신 돌려주는 것
#[derive(Debug)]
pub enum RunFailure {
    Runner(RunnerError),
    /// 프리셋 `requires` 의 도구가 잡의 최종 환경에 없다 — 프로세스는 뜨지 않았다(M5j G4)
    ToolMissing { tool: String, public_name: String },
    /// 관찰자가 실패했다. 띄운 뒤였으면 그룹을 끝내고 확인한 대로 `group_gone`
    Observer { error: String, group_gone: Option<bool> },
    /// 자재화 · 로그 폴더 같은 OS 오류(Python 에서 그대로 올라가는 예외)
    Io(io::Error),
    /// 잡 로그를 쓰지 못했다(Python 은 `log.write` 의 OSError 가 그대로 올라가 잡이 실패한다). 띄운
    /// 뒤였으면 그룹을 끝내고 확인한 대로, 띄우기 전이면 참(그룹이 없다)
    Log { error: io::Error, group_gone: Option<bool> },
}

impl From<RunnerError> for RunFailure {
    fn from(e: RunnerError) -> RunFailure {
        RunFailure::Runner(e)
    }
}

/// Python `safe_error`: 오류 문구에서 절대 경로를 지운다(상태 JSON 에 실린다). 경로는 Python
/// `_PATH_RE` 처럼 `/[^\s'"]+` — `/` 뒤에 한 글자 이상이다. 맨 `/` 는 그대로 둔다
pub fn safe_error(class: &str, text: &str) -> String {
    let path_char = |n: &char| !(n.is_whitespace() || *n == '\'' || *n == '"');
    let mut out = String::new();
    let mut chars = text.chars().peekable();
    while let Some(c) = chars.next() {
        if c == '/' && chars.peek().is_some_and(path_char) { // mutcheck: rs-safe-error-bare-slash
            while chars.peek().is_some_and(path_char) {
                chars.next();
            }
            out.push_str("<path>");
        } else {
            out.push(c);
        }
    }
    let cut: String = out.chars().take(160).collect();
    if cut.is_empty() { class.to_string() } else { format!("{class}: {cut}") }
}

fn io_text(e: &io::Error) -> String {
    crate::outbox::strerror(e).unwrap_or_else(|| e.to_string())
}

/// Python `repr(str)` 의 가까운 판(잡 로그의 `cannot start '…'`)
pub fn py_repr(s: &str) -> String {
    let quote = if s.contains('\'') && !s.contains('"') { '"' } else { '\'' };
    let mut out = String::new();
    out.push(quote);
    for c in s.chars() {
        match c {
            '\\' => out.push_str("\\\\"),
            '\n' => out.push_str("\\n"),
            '\r' => out.push_str("\\r"),
            '\t' => out.push_str("\\t"),
            c if c == quote => {
                out.push('\\');
                out.push(c);
            }
            c if (c as u32) < 0x20 || c as u32 == 0x7f => out.push_str(&format!("\\x{:02x}", c as u32)),
            c => out.push(c),
        }
    }
    out.push(quote);
    out
}

/// Python `_launch_error`: 띄우지 못한 OS 오류 → 코드. 없는 명령은 프리셋의 `argv` 를, 권한은 파일
/// 모드를 고치라는 말이다. 나머지는 클래스 이름만 인자로 남긴다
pub fn launch_error(e: &io::Error, argv0: &str) -> RunnerError {
    let class = error_class(e.raw_os_error());
    let log = format!("cannot start {}: {}", py_repr(argv0), safe_error(class, &io_text(e)));
    match e.raw_os_error() {
        Some(libc::ENOENT) => RunnerError::new("launch_executable_missing", log),
        // Win32: ERROR_PATH_NOT_FOUND · ERROR_ACCESS_DENIED
        #[cfg(windows)]
        Some(3) => RunnerError::new("launch_executable_missing", log),
        #[cfg(windows)]
        Some(5) => RunnerError::new("launch_permission_denied", log),
        Some(libc::EACCES) | Some(libc::EPERM) => RunnerError::new("launch_permission_denied", log),
        // std 가 프로그램을 못 찾았다고만 하고 OS 번호를 주지 않는 경우(Windows 의 `Command`)
        None if e.kind() == io::ErrorKind::NotFound => RunnerError::new("launch_executable_missing", log),
        _ => RunnerError::new("launch_failed", log).arg("error", class),
    }
}

// ── 관찰자 · 결과 ────────────────────────────────────────────────────────────

/// `spawning` 이 띄우기를 막은 까닭
#[derive(Debug)]
pub enum SpawnRefused {
    /// 그 코드 그대로(`group_gone` 은 참이 된다)
    Runner(RunnerError),
    /// 그 밖의 실패(Python 예외 클래스 이름과 문구) — `launch_failed` 가 된다
    Other { class: String, message: String },
}

/// 관찰자 — 원격 워커가 서버로 보고한다(PR4). 러너는 마커를 모른다
pub trait Observer {
    fn phase(&self, phase: &str);
    /// 마스킹된 출력 바이트. 실패하면 러너가 그룹을 끝내고 그 실패를 올린다
    fn output(&self, data: &[u8]) -> Result<(), String>;
    fn should_cancel(&self) -> bool;
    fn should_stop(&self) -> bool;
    /// 띄우기 직전 확인을 지난 뒤 · 띄우기 바로 앞(M5t-b 결정 333 — `proc.json` 의 `{pgid: null}`)
    fn spawning(&self) -> Result<(), SpawnRefused> {
        Ok(())
    }
    /// 띄운 직후(`{pgid, start}`). 실패해도 잡은 멈추지 않는다 — 잡 로그에 한 줄. Err 는 클래스 이름
    fn spawned(&self, _pid: i32) -> Result<(), String> {
        Ok(())
    }
}

/// Python `RunResult`. 시각은 UNIX 초(벽시계)
#[derive(Debug, Clone, PartialEq)]
pub struct RunResult {
    /// 종료 코드. 신호로 죽었으면 음수(−9 · −11)
    pub rc: Option<i32>,
    pub started: f64,
    pub finished: f64,
    pub cancelled: bool,
    pub timed_out: bool,
    /// `should_stop` 으로 끊었다
    pub lost: bool,
    pub term_sent_at: Option<f64>,
    pub kill_sent: bool,
    /// 표식 잡의 그룹이 사라졌다는 확인. 띄우지 않았으면 참, 일반 잡은 None
    pub group_gone: Option<bool>,
}

impl RunResult {
    fn at(t: f64) -> RunResult {
        RunResult {
            rc: None,
            started: t,
            finished: t,
            cancelled: false,
            timed_out: false,
            lost: false,
            term_sent_at: None,
            kill_sent: false,
            group_gone: None,
        }
    }
}

/// `run_job` 의 시계 · env · 자리. 기본은 이 프로세스의 것
pub struct RunOptions<'a> {
    pub now: &'a dyn Fn() -> f64,
    pub mono: &'a dyn Fn() -> f64,
    /// 워커의 환경(passthrough 의 원천). None 이면 이 프로세스의 env
    pub environ: Option<Vec<(OsString, OsString)>>,
    /// 자재화(있으면 맨 먼저)
    pub materialize: Option<&'a dyn Fn(&RunSpec) -> Result<(), RunFailure>>,
    /// 점검 박자(초)
    pub poll_seconds: f64,
    /// `rcmw` 의 자리(감독자). None 이면 이 실행 파일
    pub supervisor: Option<PathBuf>,
    /// 도구 판정의 shim 규칙. None 이면 이 머신의 것
    pub shim: Option<&'a tools::Shim<'a>>,
    /// 감독자에 넘길 `--parent`(시험만 — 틀린 부모를 만든다)
    #[cfg(test)]
    pub parent: Option<String>,
}

impl Default for RunOptions<'_> {
    fn default() -> Self {
        RunOptions {
            now: &wall,
            mono: &monotonic,
            environ: None,
            materialize: None,
            poll_seconds: POLL_SECONDS,
            supervisor: None,
            shim: None,
            #[cfg(test)]
            parent: None,
        }
    }
}

// ── 띄우기 ───────────────────────────────────────────────────────────────────

/// 자식에서 쓸 미리 만든 C 문자열들(fork 뒤에는 할당하지 않는다)
#[cfg(unix)]
struct Exec {
    candidates: Vec<CString>,
    argv: Vec<CString>,
    envp: Vec<CString>,
    /// 3번 이상의 fd — close-on-exec 를 단다. None 이면 목록을 못 읽었다(상한까지 모두)
    fds: Option<Vec<libc::c_int>>,
    open_max: libc::c_int,
}

/// 포인터 배열을 자식 클로저로 옮긴다 — `pre_exec` 는 fork 된 자식에서 한 번만 돈다
#[cfg(unix)]
struct ExecPtrs {
    exec: Exec,
    argv: Vec<*const libc::c_char>,
    envp: Vec<*const libc::c_char>,
}

#[cfg(unix)]
unsafe impl Send for ExecPtrs {}
#[cfg(unix)]
unsafe impl Sync for ExecPtrs {}

#[cfg(unix)]
fn cstring(s: &[u8]) -> Result<CString, RunnerError> {
    // argv · env 의 NUL 은 Python Popen 의 ValueError 다 — 프로세스는 뜨지 않는다
    CString::new(s).map_err(|_| RunnerError::new("launch_failed", "embedded null byte".into()).arg("error", "ValueError")) // mutcheck: rs-popen-error-not-launch-failed
}

/// 이 프로세스의 열린 fd 가운데 3번 이상(목록을 못 읽으면 None)
#[cfg(unix)]
fn listed_fds() -> Option<Vec<libc::c_int>> {
    let dir = if cfg!(target_os = "linux") { "/proc/self/fd" } else { "/dev/fd" };
    let entries = std::fs::read_dir(dir).ok()?;
    Some(entries.filter_map(|e| e.ok()?.file_name().to_str()?.parse().ok()).filter(|fd| *fd > 2).collect())
}

#[cfg(unix)]
fn open_max() -> libc::c_int {
    let n = unsafe { libc::sysconf(libc::_SC_OPEN_MAX) };
    if n <= 0 || n > 1 << 20 { 1 << 20 } else { n as libc::c_int }
}

/// Python `os.get_exec_path(env)` 의 후보들 — `argv[0]` 에 `/` 가 있으면 그것 하나
#[cfg(unix)]
fn exec_candidates(argv0: &str, env: &[(OsString, OsString)]) -> Vec<Vec<u8>> {
    if argv0.contains('/') {
        return vec![argv0.as_bytes().to_vec()];
    }
    let path = env.iter().find(|(k, _)| k == "PATH").map(|(_, v)| v.as_bytes().to_vec());
    let path = path.unwrap_or_else(|| DEFPATH.as_bytes().to_vec());
    path.split(|b| *b == b':')
        .map(|dir| {
            let mut c = dir.to_vec();
            if !c.is_empty() && !c.ends_with(b"/") {
                c.push(b'/');
            }
            c.extend_from_slice(argv0.as_bytes());
            c
        })
        .collect()
}

/// 자식 쪽(fork 뒤 · exec 전). 비동기 신호 안전한 호출만 한다
#[cfg(unix)]
fn child_setup(p: &ExecPtrs) -> io::Result<()> {
    unsafe {
        if libc::setsid() < 0 {
            return Err(io::Error::last_os_error());
        }
        // 신호 마스크를 비우고, 무시된 신호를 기본 처분으로(무시는 exec 를 지나 남는다)
        let mut empty: libc::sigset_t = std::mem::zeroed();
        libc::sigemptyset(&mut empty);
        libc::pthread_sigmask(libc::SIG_SETMASK, &empty, std::ptr::null_mut());
        for sig in 1..65 {
            if sig == libc::SIGKILL || sig == libc::SIGSTOP {
                continue;
            }
            let mut old: libc::sigaction = std::mem::zeroed();
            if libc::sigaction(sig, std::ptr::null(), &mut old) == 0 && old.sa_sigaction == libc::SIG_IGN {
                libc::signal(sig, libc::SIG_DFL);
            }
        }
        let mark = |fd: libc::c_int| {
            let flags = libc::fcntl(fd, libc::F_GETFD);
            if flags >= 0 {
                libc::fcntl(fd, libc::F_SETFD, flags | libc::FD_CLOEXEC);
            }
        };
        match &p.exec.fds {
            Some(fds) => fds.iter().copied().for_each(mark),
            None => (3..p.exec.open_max).for_each(mark),
        }
        // Python `_posixsubprocess`: 후보마다 execve. ENOENT · ENOTDIR 밖의 첫 오류를 기억한다
        let mut saved = 0;
        let mut last = libc::ENOENT;
        for cand in &p.exec.candidates {
            libc::execve(cand.as_ptr(), p.argv.as_ptr(), p.envp.as_ptr());
            last = *errno_location();
            if last != libc::ENOENT && last != libc::ENOTDIR && saved == 0 {
                saved = last;
            }
        }
        Err(io::Error::from_raw_os_error(if saved != 0 { saved } else { last }))
    }
}

#[cfg(target_os = "macos")]
unsafe fn errno_location() -> *mut libc::c_int {
    unsafe { libc::__error() }
}

#[cfg(all(unix, not(target_os = "macos")))]
unsafe fn errno_location() -> *mut libc::c_int {
    unsafe { libc::__errno_location() }
}

/// 프로세스를 띄우는 순간을 하나로 세운다(M13 PR3, F29) — 도우미(`helper`)가 파이프를 만들고 띄우는 동안
/// 잡이 fork 하면 도우미의 fd 가 잡으로 샐 수 있다. macOS 에서 `pipe` 와 `FD_CLOEXEC` 는 두 번의 호출이다.
/// 잡을 띄우는 쪽도 fd 목록을 찍는 데서 fork 까지 이 자물쇠를 쥔다
pub static SPAWN_LOCK: std::sync::Mutex<()> = std::sync::Mutex::new(());

/// `f`(프로세스를 띄우는 한 번)를 `SPAWN_LOCK` 을 쥔 채 부른다. Windows 에서 상속 가능한 핸들은 띄우는 그
/// 순간에만 있다 — 같은 순간에 다른 스레드가 띄운 자식이 그 파이프 끝을 물려받으면 파이프가 닫히지 않아
/// 읽는 쪽이 EOF 를 못 본다(git · 프로브가 이 길을 쓴다)
pub fn serialized<T>(f: impl FnOnce() -> T) -> T {
    let _spawning = SPAWN_LOCK.lock().unwrap_or_else(|e| e.into_inner()); // mutcheck: rcmw-win-spawn-not-serialized
    f()
}

/// 띄운 프로세스와 그 파이프의 읽는 쪽
struct Spawned {
    child: Child,
    reader: io::PipeReader,
    /// Windows 의 잡 트리(Job Object)의 수명 — `run_job` 이 끝나면 놓는다. POSIX 는 비어 있다
    _tree: TreeGuard,
}

/// 잡 하나의 Job Object 를 쥔다 — 놓으면(`run_job` 의 끝) 남은 프로세스가 `KILL_ON_JOB_CLOSE` 로 끝난다.
/// POSIX 의 그룹은 놓는 일이 없다
#[derive(Default)]
struct TreeGuard {
    #[cfg(windows)]
    pid: u32,
}

impl TreeGuard {
    #[cfg(windows)]
    fn of(pid: u32) -> TreeGuard {
        TreeGuard { pid }
    }
}

impl Drop for TreeGuard {
    fn drop(&mut self) {
        #[cfg(windows)]
        crate::os::forget_tree(self.pid);
    }
}

/// 그룹에 보내는 신호가 트리에 하는 일(Windows) — 번호 둘만 안다. SIGKILL 은 트리 전체를 바로 끝내고
/// 그 밖(SIGTERM)은 공손한 멈춤을 청한다. 두 OS 가 같이 컴파일해 어디서나 시험한다
#[derive(Debug, Clone, Copy, PartialEq, Eq)]
pub enum TreeAction {
    AskToStop,
    Terminate,
}

pub fn tree_action(sig: libc::c_int) -> TreeAction {
    if sig == SIGKILL { TreeAction::Terminate } else { TreeAction::AskToStop } // mutcheck: rcmw-win-job-tree-not-killed
}

/// Windows 에서 `argv[0]` 을 찾는 후보 — 경로가 있으면(`\` · `/` · `:`) 그것 하나(+ 확장자 붙인 것),
/// 없으면 `PATH` 의 칸마다 이름 그대로와 `PATHEXT` 의 확장자를 붙인 것 순서로. 칸은 드라이브 문자와 뿌리가 있거나
/// UNC 인 절대 폴더만 본다 — `.` · `rel` · `D:rel` 같은 상대 칸은 건너뛴다(Python `windows_tool` · 결정 458,
/// 현재 폴더에 놓인 같은 이름의 파일이 도구로 뜨지 않게). 이름에 이미 확장자가 있으면 그대로가 먼저다.
/// 순수 계산이라 어느 OS 에서나 시험한다
pub fn windows_candidates(argv0: &str, path: Option<&str>, pathext: Option<&str>) -> Vec<PathBuf> {
    let exts: Vec<&str> = pathext.unwrap_or(".COM;.EXE;.BAT;.CMD").split(';').filter(|e| e.starts_with('.')).collect();
    let with_exts = |base: PathBuf| -> Vec<PathBuf> {
        let mut out = vec![base.clone()];
        let name = base.file_name().map(|n| n.to_string_lossy().into_owned()).unwrap_or_default();
        out.extend(exts.iter().map(|e| base.with_file_name(format!("{name}{e}"))));
        out
    };
    if argv0.contains(['\\', '/', ':']) {
        return with_exts(PathBuf::from(argv0));
    }
    let mut out = Vec::new();
    for dir in path.unwrap_or("").split(';').filter(|d| !d.is_empty()) {
        let dir = dir.trim_matches('"');
        if !crate::host::is_fixed_folder(dir) { // mutcheck: rs-win-relative-path-entry-searched
            continue;
        }
        out.extend(with_exts(PathBuf::from(dir).join(argv0)));
    }
    out
}

/// Windows 에서 띄울 프로그램 — 후보(`windows_candidates`) 가운데 파일인 첫 것이다. 경로 없는 이름이 후보에서 안
/// 나왔으면 도구가 없다(`None`): 이름 그대로 `Command::new` 에 넘기면 std 가 자식의 PATH(상대 칸 포함)로 다시 찾는다
/// (Python `_popen`: `windows_tool` 이 None 이면 ENOENT). 경로가 있는 이름은 그대로 시도한다. `is_file` 을 받아
/// 어느 OS 에서나 시험한다
pub fn windows_program(argv0: &str, path: Option<&str>, pathext: Option<&str>, is_file: impl Fn(&Path) -> bool) -> Option<PathBuf> {
    match windows_candidates(argv0, path, pathext).into_iter().find(|c| is_file(c)) {
        Some(found) => Some(found),
        None if !argv0.contains(['\\', '/', ':']) => None, // mutcheck: rs-win-job-bare-name-falls-back-to-std-search
        None => Some(PathBuf::from(argv0)),
    }
}

/// Windows 의 잡 띄우기 — `argv[0]` 은 잡의 `PATH` · `PATHEXT` 로 찾고, 새 Job Object(`KILL_ON_JOB_CLOSE`)
/// 안에서 멈춘 채 만들어 넣은 뒤 재개한다(손자까지 같은 Job). 잡 env 는 비우고 `build_env` 만 준다.
/// 자식이 물려받는 핸들은 표준 입출력 셋뿐이다(std 의 파이프 · 파일은 상속 불가로 열린다)
#[cfg(windows)]
fn spawn(argv: &[String], env: &[(OsString, OsString)], cwd: &Path, shown: &str) -> Result<Spawned, RunFailure> {
    let Some(argv0) = argv.first() else {
        let e = RunnerError::new("launch_failed", "cannot start: empty argv".into()).arg("error", "IndexError");
        return Err(e.gone(Some(true)).into());
    };
    let fail = |e: RunnerError| RunFailure::Runner(e.gone(Some(true)));
    let nul = |what: &str| fail(RunnerError::new("launch_failed", format!("{what}")).arg("error", "ValueError"));
    for (k, v) in env {
        let (k, v) = (k.to_string_lossy(), v.to_string_lossy());
        if k.contains('=') || k.is_empty() {
            return Err(nul("illegal environment variable name"));
        }
        if k.contains('\0') || v.contains('\0') {
            return Err(nul("embedded null byte"));
        }
    }
    if argv.iter().any(|a| a.contains('\0')) {
        return Err(nul("embedded null byte"));
    }
    let var = |name: &str| env.iter().find(|(k, _)| k.to_string_lossy().eq_ignore_ascii_case(name)).map(|(_, v)| v.to_string_lossy().into_owned());
    let path = var("PATH").or_else(|| std::env::var("PATH").ok());
    let pathext = var("PATHEXT").or_else(|| std::env::var("PATHEXT").ok());
    let Some(program) = windows_program(argv0, path.as_deref(), pathext.as_deref(), Path::is_file) else {
        return Err(fail(launch_error(&io::Error::from_raw_os_error(libc::ENOENT), shown)));
    };
    let _spawning = SPAWN_LOCK.lock().unwrap_or_else(|e| e.into_inner());
    let (reader, writer) = io::pipe().map_err(|e| fail(launch_error(&e, shown)))?;
    let err_writer = writer.try_clone().map_err(|e| fail(launch_error(&e, shown)))?;
    let mut cmd = Command::new(&program);
    cmd.args(&argv[1..]).env_clear().current_dir(cwd).stdin(Stdio::null()).stdout(writer).stderr(err_writer);
    for (k, v) in env {
        cmd.env(k, v);
    }
    let spawned = crate::os::spawn_tracked(&mut cmd);
    drop(_spawning);
    drop(cmd); // 부모 쪽 쓰는 끝을 닫는다 — 안 닫으면 EOF 가 오지 않는다
    match spawned {
        Ok(child) => {
            let tree = TreeGuard::of(child.id());
            Ok(Spawned { child, reader, _tree: tree })
        }
        Err(e) if e.raw_os_error().is_some() || e.kind() == io::ErrorKind::NotFound => Err(fail(launch_error(&e, shown))),
        Err(e) => Err(fail(
            RunnerError::new("launch_failed", format!("cannot start {}: {e}", py_repr(shown))).arg("error", "OSError"),
        )),
    }
}

/// `shown` 은 잡 로그의 원문에 둘 `argv[0]` — 감독자로 감쌌어도 프리셋의 명령이다(Python 과 같다)
#[cfg(unix)]
fn spawn(argv: &[String], env: &[(OsString, OsString)], cwd: &Path, shown: &str) -> Result<Spawned, RunFailure> {
    let Some(argv0) = argv.first() else {
        // Python 은 `args[0]` 의 IndexError — 프로세스는 뜨지 않았다
        let e = RunnerError::new("launch_failed", "cannot start: empty argv".into()).arg("error", "IndexError");
        return Err(e.gone(Some(true)).into());
    };
    let fail = |e: RunnerError| RunFailure::Runner(e.gone(Some(true)));
    let mut envp = Vec::new();
    for (k, v) in env {
        if k.as_bytes().contains(&b'=') {
            return Err(fail(RunnerError::new("launch_failed", "illegal environment variable name".into()).arg("error", "ValueError")));
        }
        let mut kv = k.as_bytes().to_vec();
        kv.push(b'=');
        kv.extend_from_slice(v.as_bytes());
        envp.push(cstring(&kv).map_err(fail)?);
    }
    let args = argv.iter().map(|a| cstring(a.as_bytes())).collect::<Result<Vec<_>, _>>().map_err(fail)?;
    let candidates =
        exec_candidates(argv0, env).iter().map(|c| cstring(c)).collect::<Result<Vec<_>, _>>().map_err(fail)?;
    let _spawning = SPAWN_LOCK.lock().unwrap_or_else(|e| e.into_inner());
    let (reader, writer) = io::pipe().map_err(|e| fail(launch_error(&e, shown)))?;
    let err_writer = writer.try_clone().map_err(|e| fail(launch_error(&e, shown)))?;
    // fd 목록은 파이프를 만든 뒤 · fork 바로 앞에서 찍는다(P6-1 LOW L5) — 그 사이에 다른 레인이 연 fd 가
    // 목록에서 빠질 창을 줄인다. 창이 0 은 아니다: 그 뒤에 열린 fd 는 std 가 연 것이면 O_CLOEXEC 다
    let exec = Exec { candidates, argv: args, envp, fds: listed_fds(), open_max: open_max() };
    let mut ptrs = ExecPtrs { argv: Vec::new(), envp: Vec::new(), exec };
    ptrs.argv = ptrs.exec.argv.iter().map(|c| c.as_ptr()).chain([std::ptr::null()]).collect();
    ptrs.envp = ptrs.exec.envp.iter().map(|c| c.as_ptr()).chain([std::ptr::null()]).collect();
    // 프로그램 자리는 쓰이지 않는다 — 자식 클로저가 execve 하거나 그 errno 로 실패한다
    let mut cmd = Command::new(OsStr::new("/rcmw-runner-exec"));
    cmd.env_clear().current_dir(cwd).stdin(Stdio::null()).stdout(writer).stderr(err_writer);
    unsafe {
        cmd.pre_exec(move || child_setup(&ptrs));
    }
    let spawned = cmd.spawn();
    drop(_spawning);
    drop(cmd); // 부모 쪽 쓰는 끝을 닫는다 — 안 닫으면 EOF 가 오지 않는다
    match spawned {
        Ok(child) => Ok(Spawned { child, reader, _tree: TreeGuard::default() }),
        Err(e) if e.raw_os_error().is_some() => Err(fail(launch_error(&e, shown))),
        Err(e) => Err(fail(
            RunnerError::new("launch_failed", format!("cannot start {}: {e}", py_repr(shown))).arg("error", "OSError"),
        )),
    }
}

/// 종료 상태 → Python `returncode`
#[cfg(windows)]
fn returncode(status: ExitStatus) -> i32 {
    status.code().unwrap_or(-1)
}

/// 종료 상태 → Python `returncode`(신호면 음수)
#[cfg(unix)]
fn returncode(status: ExitStatus) -> i32 {
    status.code().unwrap_or_else(|| -status.signal().unwrap_or(0))
}

/// Windows 는 신호가 없다 — 그룹 전체는 Job Object 다. SIGTERM 은 프로세스 그룹에 Ctrl-Break 를 청하고(콘솔이
/// 없어 못 보내면 바로 끝낸다), SIGKILL 은 Job 의 모든 프로세스를 `TerminateJobObject` 로 끝낸다(손자까지).
/// 기록한 트리가 없으면 리더만 끝낸다
#[cfg(windows)]
fn signal_group(child: &mut Child, sig: libc::c_int) {
    let pid = child.id();
    if tree_action(sig) == TreeAction::AskToStop && crate::os::ask_tree_to_stop(pid) {
        return;
    }
    if !crate::os::terminate_tree(pid) {
        let _ = child.kill();
    }
}

/// Python `signal_group`: 그룹 전체에(손자까지). 그룹에 못 보내면(EPERM) 아직 안 거둔 프로세스에만
#[cfg(unix)]
fn signal_group(child: &mut Child, sig: libc::c_int) {
    let pid = child.id() as libc::pid_t;
    if unsafe { libc::killpg(pid, sig) } == 0 {
        return;
    }
    if io::Error::last_os_error().raw_os_error() == Some(libc::EPERM)
        && matches!(child.try_wait(), Ok(None))
    {
        unsafe { libc::kill(pid, sig) };
    }
}

fn group_alive(pgid: u32) -> bool {
    crate::ident::group_alive(i64::from(pgid))
}

/// 이 실행 파일(감독자는 같은 바이너리의 `rcmw supervise`, m5u F4)
fn supervisor_path(opts: &RunOptions<'_>) -> Option<PathBuf> {
    opts.supervisor.clone().or_else(|| std::env::current_exe().ok())
}

/// Python `supervised_argv` 의 `SupervisorMissing` — 감독자 파일이 없는 깨진 설치
fn supervisor_missing() -> RunnerError {
    RunnerError::new("launch_failed", "missing rcmw".into()).arg("error", "SupervisorMissing")
}

/// Python `supervised_argv`: 표식 잡의 argv — 감독자로 감싼다(결정 331 · 339-c (4)). 파일이 없으면
/// 깨진 설치다
pub fn supervised_argv(spec: &RunSpec, opts: &RunOptions<'_>) -> Result<Vec<String>, RunnerError> {
    let path = supervisor_path(opts).filter(|p| p.is_file());
    let Some(path) = path else {
        return Err(supervisor_missing());
    };
    #[allow(unused_mut)]
    let mut parent = std::process::id().to_string();
    #[cfg(test)]
    if let Some(p) = &opts.parent {
        parent = p.clone();
    }
    let mut argv = vec![
        path.to_string_lossy().into_owned(),
        "supervise".into(),
        "--parent".into(),
        parent,
        "--grace".into(),
        spec.grace_seconds.to_string(),
        "--".into(),
    ];
    argv.extend(spec.argv.iter().cloned());
    Ok(argv)
}

/// Python `_not_started`: 리더가 125 로 끝났고 파이프 첫 바이트부터 표지가 나왔을 때만 감독자의
/// 미시작으로 읽는다. 러너 플래그가 있으면 그 결과(None), `launch_*` 면 그 코드
fn not_started(result: &RunResult, head: &[u8]) -> Option<RunnerError> {
    if result.rc != Some(SUPERVISOR_NOT_STARTED_EXIT) || !head.starts_with(SUPERVISOR_MARKER) {
        return None;
    }
    let rest = &head[SUPERVISOR_MARKER.len()..];
    let line = rest.split(|b| *b == b'\n').next().unwrap_or(b"");
    let reason: String = line.iter().map(|b| if b.is_ascii() { *b as char } else { '\u{fffd}' }).collect();
    let log = "the supervisor could not start the command".to_string();
    if reason == "launch_executable_missing" {
        return Some(RunnerError::new("launch_executable_missing", log));
    }
    if reason == "launch_permission_denied" { // mutcheck: rs-supervisor-permission-denied-unmapped
        return Some(RunnerError::new("launch_permission_denied", log));
    }
    if reason == "launch_failed" {
        return Some(RunnerError::new("launch_failed", reason).arg("error", "SupervisorLaunch"));
    }
    if result.lost || result.cancelled || result.timed_out { // mutcheck: rs-supervisor-not-started-beats-the-flag
        return None;
    }
    Some(RunnerError::new("launch_failed", reason).arg("error", "SupervisorNotStarted"))
}

/// 러너가 잡 로그에 남기는 한 줄. 쓰지 못해도 잡을 막지 않는다
fn note(log: &mut File, line: &str) {
    let _ = log.write_all(format!("{line}\n").as_bytes()).and_then(|_| log.flush());
}

/// Python `run_job`: 자재화(있으면) → `requires` 검사 → `phase executing` → 띄우기 → 펌프 → 결과.
/// 도구가 없으면 `ToolMissing` — 프로세스를 띄우지 않는다
pub fn run_job(spec: &RunSpec, observer: &dyn Observer, opts: &RunOptions<'_>) -> Result<RunResult, RunFailure> {
    if let Some(materialize) = opts.materialize {
        materialize(spec)?;
    }
    if let Some(parent) = spec.log_path.parent() {
        std::fs::create_dir_all(parent).map_err(RunFailure::Io)?;
    }
    let environ = opts.environ.clone().unwrap_or_else(|| std::env::vars_os().collect());
    let env = build_env(spec, &environ);
    let mut log = OpenOptions::new().create(true).append(true).open(&spec.log_path).map_err(|e| {
        let class = error_class(e.raw_os_error());
        RunnerError::new("log_unavailable", format!("cannot open log file: {}", safe_error(class, &io_text(&e))))
            .arg("error", class)
    })?;
    let now = opts.now;
    if !spec.requires.is_empty() {
        // 자재화가 길었다면 그사이 취소 · 종료 요청이 와 있을 수 있다 — 그게 이긴다. 프로세스를
        // 띄우지 않았으니 그룹은 없다(`group_gone` 참, RL41 (c))
        if observer.should_stop() {
            let at = now();
            let mut r = RunResult::at(at);
            r.lost = true;
            r.group_gone = Some(true); // mutcheck: rs-requires-early-stop-group-unknown
            return Ok(r);
        }
        if observer.should_cancel() { // mutcheck: rs-requires-cancel-ignored
            let at = now();
            let mut r = RunResult::at(at);
            r.cancelled = true;
            r.group_gone = Some(true); // mutcheck: rs-requires-early-cancel-group-unknown
            return Ok(r);
        }
        // 띄우기 직전, 최종 환경에서 — 프로세스가 볼 PATH 그대로, 상대 항목은 워크스페이스 기준
        let path = env.iter().find(|(k, _)| k == "PATH").map(|(_, v)| v.to_string_lossy().into_owned());
        let system = tools::Shim::system();
        let shim = opts.shim.unwrap_or(&system);
        let missing = tools::missing_tools(&spec.requires, path.as_deref(), &spec.workspace, shim);
        let batch: String = tools::preflight_lines(&spec.requires, &missing).iter().map(|l| format!("{l}\n")).collect();
        // 못 쓰면 잡이 실패한다(Python 은 `log.write` 의 OSError 가 올라간다). 띄우기 전이라 그룹은 없다
        let wrote = log.write_all(batch.as_bytes()).and_then(|_| log.flush());
        wrote.map_err(|error| RunFailure::Log { error, group_gone: Some(true) })?; // mutcheck: rs-requires-log-write-failure-swallowed
        observer.output(batch.as_bytes()).map_err(|error| RunFailure::Observer { error, group_gone: None })?;
        if let Some(tool) = missing.first() {
            return Err(RunFailure::ToolMissing { tool: tool.clone(), public_name: tools::public_tool_name(tool) });
        }
    }
    let started = now();
    observer.phase(PHASE_EXECUTING);
    // 띄우기 직전 확인 — requires 와 상관없이(결정 333). 확인과 띄우기 사이에는 네트워크가 없다
    if observer.should_stop() { // mutcheck: rs-popen-check-only-with-requires
        let mut r = RunResult::at(started);
        r.lost = true;
        r.group_gone = Some(true);
        return Ok(r);
    }
    if observer.should_cancel() {
        let mut r = RunResult::at(started);
        r.cancelled = true;
        r.group_gone = Some(true);
        return Ok(r);
    }
    #[cfg(unix)]
    let argv = if spec.irreversible { supervised_argv(spec, opts)? } else { spec.argv.clone() }; // mutcheck: rs-m5tb-no-supervisor-wrap
    // Windows 에는 감독자가 없다 — Job Object 가 그 일을 한다(F39): 표식 잡도 프리셋의 명령을 바로 띄운다
    #[cfg(windows)]
    let argv = spec.argv.clone();
    match observer.spawning() {
        Ok(()) => {}
        Err(SpawnRefused::Runner(e)) => return Err(e.gone(Some(true)).into()), // 띄우기 전이다
        Err(SpawnRefused::Other { class, message }) => {
            let log = format!("observer: {}", safe_error(&class, &message));
            return Err(RunnerError::new("launch_failed", log).arg("error", &class).gone(Some(true)).into());
        }
    }
    let shown = spec.argv.first().map(String::as_str).unwrap_or("");
    let Spawned { mut child, reader, _tree } = match spawn(&argv, &env, &spec.workspace, shown) {
        // 표식 잡이 띄우는 것은 감독자다 — 확인 뒤에 그 파일이 사라졌으면 ENOENT 는 프리셋의 명령이
        // 아니라 감독자의 것이다(명령의 ENOENT 는 감독자가 표지로 알린다). 확인에서 없을 때와 같은
        // 깨진 설치로 닫는다. 워크스페이스가 없는 ENOENT 는 감독자가 있으므로 명령의 이름으로 남는다
        Err(RunFailure::Runner(e))
            if spec.irreversible
                && e.code == "launch_executable_missing"
                && !Path::new(&argv[0]).is_file() => // mutcheck: rs-supervisor-gone-at-spawn-blames-the-command
        {
            return Err(supervisor_missing().gone(Some(true)).into());
        }
        spawned => spawned?,
    };
    // 여기서부터 프로세스가 돈다 — 관찰자의 어떤 실패도 그 프로세스를 감시 없이 남기면 안 된다
    match observer.spawned(child.id() as i32) {
        Ok(()) => {}
        Err(class) => { // mutcheck: rs-runner-spawned-error-escapes
            note(&mut log, &format!("[rcm] observer: spawned: {class}")); // mutcheck: rs-spawned-error-not-logged
        }
    }
    let pumped = pump(spec, &mut child, reader, &mut log, observer, started, opts);
    let (result, head) = match pumped {
        Ok(done) => done,
        Err(broke) => {
            // 펌프 안의 관찰자 호출이나 로그 쓰기가 실패했다 — 그룹을 끝내고 거둔 뒤 올린다
            let group_gone = Some(abandon(&mut child, spec));
            return Err(match broke {
                Broke::Observer(error) => RunFailure::Observer { error, group_gone },
                Broke::Log(error) => RunFailure::Log { error, group_gone },
            });
        }
    };
    if spec.irreversible {
        if let Some(mut failure) = not_started(&result, &head) {
            failure.group_gone = result.group_gone;
            return Err(failure.into());
        }
    }
    Ok(result)
}

/// 읽는 스레드를 멈추는 표지 — 펌프가 어떻게 끝나든(관찰자 실패 포함) 파이프를 닫게 한다
struct StopReader(Arc<AtomicBool>);

impl Drop for StopReader {
    fn drop(&mut self) {
        self.0.store(true, Ordering::SeqCst);
    }
}

/// Windows 는 `poll` 이 없다 — 막히는 읽기로 EOF(프로세스가 끝나 파이프가 닫힘)까지 읽는다
#[cfg(windows)]
fn start_reader(mut reader: io::PipeReader, stop: Arc<AtomicBool>, job_id: i64) -> mpsc::Receiver<Option<Vec<u8>>> {
    let (tx, rx) = mpsc::channel();
    let spawned = std::thread::Builder::new().name(format!("rcm-reader-{job_id}")).spawn(move || {
        let mut buf = vec![0u8; READ_CHUNK];
        while !stop.load(Ordering::SeqCst) {
            match reader.read(&mut buf) {
                Ok(0) => break,
                Ok(n) => {
                    if tx.send(Some(buf[..n].to_vec())).is_err() {
                        break;
                    }
                }
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(_) => break,
            }
        }
        let _ = tx.send(None);
    });
    if spawned.is_err() {
        let (tx2, rx2) = mpsc::channel();
        let _ = tx2.send(None);
        return rx2;
    }
    rx
}

/// 파이프를 읽어 조각을 넘기는 스레드. 멈춤 표지를 보거나 받는 쪽이 사라지면 파이프를 닫고 끝난다
#[cfg(unix)]
fn start_reader(mut reader: io::PipeReader, stop: Arc<AtomicBool>, job_id: i64) -> mpsc::Receiver<Option<Vec<u8>>> {
    let (tx, rx) = mpsc::channel();
    let fd = reader.as_raw_fd();
    let spawned = std::thread::Builder::new().name(format!("rcm-reader-{job_id}")).spawn(move || {
        let mut buf = vec![0u8; READ_CHUNK];
        while !stop.load(Ordering::SeqCst) {
            let mut pfd = libc::pollfd { fd, events: libc::POLLIN, revents: 0 };
            let ready = unsafe { libc::poll(&mut pfd, 1, 100) };
            if ready == 0 {
                continue;
            }
            if ready < 0 {
                if io::Error::last_os_error().kind() == io::ErrorKind::Interrupted {
                    continue;
                }
                break;
            }
            match reader.read(&mut buf) {
                Ok(0) => break,
                Ok(n) => {
                    if tx.send(Some(buf[..n].to_vec())).is_err() {
                        break;
                    }
                }
                Err(e) if e.kind() == io::ErrorKind::Interrupted => continue,
                Err(_) => break,
            }
        }
        let _ = tx.send(None);
    });
    if spawned.is_err() {
        // 스레드를 못 띄우면 곧바로 EOF 다. 읽는 끝은 못 띄운 클로저와 함께 닫혀, 잡의 다음 쓰기는
        // EPIPE(기본 처분이면 SIGPIPE 로 죽음)다. 펌프는 한 번 점검하고 `grace_seconds + 5` 초까지 끝나기를
        // 기다린 뒤 그룹을 SIGKILL 한다(Python 은 스레드 시작의 RuntimeError 로 `_abandon` 한 뒤 올린다)
        let (tx2, rx2) = mpsc::channel();
        let _ = tx2.send(None);
        return rx2;
    }
    rx
}

/// 그 시간 안에 끝나면 상태(실시간으로 잰다 — Python `proc.wait(timeout)`)
fn wait_for(child: &mut Child, seconds: f64) -> Option<ExitStatus> {
    let until = Instant::now() + Duration::from_secs_f64(seconds.max(0.0));
    loop {
        if let Ok(Some(status)) = child.try_wait() {
            return Some(status);
        }
        if Instant::now() >= until {
            return None;
        }
        std::thread::sleep(Duration::from_millis(10));
    }
}

/// 펌프가 멈춘 까닭 — `run_job` 이 그룹을 끝낸 뒤 올린다
enum Broke {
    /// 관찰자(`output`)가 실패했다(그 문구)
    Observer(String),
    /// 잡 로그를 쓰지 못했다(Python `_pump` 의 `log.write` 예외)
    Log(io::Error),
}

/// 펌프의 상태(`check` 가 바꾼다)
struct Pumping<'a> {
    spec: &'a RunSpec,
    observer: &'a dyn Observer,
    mono: &'a dyn Fn() -> f64,
    result: RunResult,
    grace: f64,
    timeout: Option<f64>,
    /// 러너가 보낸 첫 SIGTERM 의 단조 시각
    term_mono: Option<f64>,
}

impl Pumping<'_> {
    fn term(&mut self, child: &mut Child, now: f64) {
        signal_group(child, libc::SIGTERM);
        self.result.term_sent_at = Some(now);
        if self.term_mono.is_none() {
            self.term_mono = Some((self.mono)());
        }
    }

    /// 취소 · 시간초과 · 멈춤(Python `check`)
    fn check(&mut self, child: &mut Child, now: f64) {
        let r = &self.result;
        let forced = r.cancelled || r.timed_out || r.lost;
        if !forced && self.observer.should_stop() {
            self.result.lost = true;
            self.term(child, now);
        } else if !forced && self.observer.should_cancel() {
            self.result.cancelled = true;
            self.term(child, now);
        } else if !forced && self.timeout.is_some_and(|t| now - self.result.started > t) {
            self.result.timed_out = true;
            self.term(child, now);
        }
        if self.spec.irreversible && self.term_mono.is_none() && matches!(child.try_wait(), Ok(Some(_))) {
            // S7: 리더(감독자)가 끝났는데 파이프를 쥔 멤버가 남았다 — 지금 SIGTERM
            self.term(child, now);
        }
        let kill_due = self.term_mono.is_some_and(|t0| !self.result.kill_sent && (self.mono)() - t0 >= self.grace); // mutcheck: rs-runner-grace-wall-clock
        if kill_due {
            signal_group(child, SIGKILL);
            self.result.kill_sent = true;
        }
    }
}

/// Python `_pump`: 출력을 파일과 관찰자로 흘리며 취소 · 시간초과 · 멈춤을 본다. 프로세스가 끝날
/// 때까지. 두 번째 값은 파이프의 첫 바이트들이다(감독자 표지). 관찰자의 `output` 이 실패하거나 잡
/// 로그를 쓰지 못하면 Err — 로그가 먼저다(Python 처럼 못 쓴 조각은 관찰자에게도 가지 않는다)
fn pump(
    spec: &RunSpec,
    child: &mut Child,
    reader: io::PipeReader,
    log: &mut File,
    observer: &dyn Observer,
    started: f64,
    opts: &RunOptions<'_>,
) -> Result<(RunResult, Vec<u8>), Broke> {
    let stop = Arc::new(AtomicBool::new(false));
    let _stop = StopReader(stop.clone());
    let chunks = start_reader(reader, stop, spec.job_id);
    let now = opts.now;
    let mono = opts.mono;
    let poll = Duration::from_secs_f64(opts.poll_seconds.max(0.001));
    let mut p = Pumping {
        spec,
        observer,
        mono,
        result: RunResult::at(started),
        grace: spec.grace_seconds as f64,
        timeout: spec.timeout_seconds.filter(|t| *t > 0).map(|t| t as f64),
        term_mono: None,
    };
    let head_max = SUPERVISOR_MARKER.len() + 64;
    let mut head: Vec<u8> = Vec::new();
    let mut buf: Vec<u8> = Vec::new();
    let mut eof = false;
    let emit = |log: &mut File, batch: Vec<u8>| -> Result<(), Broke> {
        let batch = match &spec.mask {
            Some(mask) => mask(&batch), // 파일에도 관찰자에게도 마스킹된 바이트만 간다
            None => batch,
        };
        // 디스크가 차도 잡이 succeeded 로 끝나지 않게 — 못 쓰면 그룹을 끝내고 실패로(P6-1 P1)
        log.write_all(&batch).and_then(|_| log.flush()).map_err(Broke::Log)?; // mutcheck: rs-runner-log-write-failure-swallowed
        observer.output(&batch).map_err(Broke::Observer)
    };
    p.check(child, now()); // 첫 점검은 곧바로(결정 333 — 1초 기다리지 않는다)
    let mut last_check = mono();
    while !eof {
        let data = match chunks.recv_timeout(poll) {
            Ok(Some(d)) => Some(d),
            Ok(None) | Err(mpsc::RecvTimeoutError::Disconnected) => {
                eof = true;
                None
            }
            Err(mpsc::RecvTimeoutError::Timeout) => None,
        };
        let t = now();
        if let Some(data) = data {
            if head.len() < head_max {
                let take = (head_max - head.len()).min(data.len());
                head.extend_from_slice(&data[..take]);
            }
            buf.extend_from_slice(&data);
            let mut lines: Vec<u8> = Vec::new();
            if let Some(last) = buf.iter().rposition(|b| *b == b'\n') {
                lines = buf.drain(..=last).collect();
            }
            if buf.len() > MAX_LINE_BYTES { // mutcheck: rs-runner-long-line-never-cut
                // 개행 없는 긴 출력은 잘라서 흘린다
                lines.append(&mut buf);
                lines.push(b'\n');
            }
            if !lines.is_empty() {
                emit(log, lines)?;
            }
        }
        if mono() - last_check >= opts.poll_seconds || eof {
            last_check = mono();
            p.check(child, t);
        }
        if !eof && p.result.kill_sent && matches!(child.try_wait(), Ok(Some(_))) {
            break; // 손자가 파이프를 잡고 있어도 더 기다리지 않는다
        }
    }
    if !buf.is_empty() {
        buf.push(b'\n');
        emit(log, std::mem::take(&mut buf))?;
    }
    drop(_stop);
    let status = match wait_for(child, spec.grace_seconds as f64 + 5.0) {
        Some(s) => s,
        None => {
            signal_group(child, SIGKILL);
            child.wait().map_err(|e| Broke::Observer(e.to_string()))?
        }
    };
    p.result.rc = Some(returncode(status));
    if spec.irreversible {
        let gone = reap_group(child, &mut p); // mutcheck: rs-m5tb-no-s7-reap
        p.result.group_gone = Some(gone);
    }
    p.result.finished = now();
    Ok((p.result, head))
}

/// Python `_reap_group`(S7, 결정 339-c (2)): 리더가 끝난 뒤 남은 그룹 멤버를 거둔다. 러너가 이미
/// SIGTERM 을 보냈으면 다시 보내지 않고 **그 첫 SIGTERM** + grace 에 SIGKILL, 안 보냈으면 지금 SIGTERM.
/// 그 뒤 2초 안에 ESRCH 면 그룹이 사라졌다(참). 리더는 이미 거뒀다
fn reap_group(child: &mut Child, p: &mut Pumping<'_>) -> bool {
    let pgid = child.id();
    let leader_end = (p.mono)();
    if !group_alive(pgid) {
        return true;
    }
    if p.term_mono.is_none() {
        signal_group(child, libc::SIGTERM);
        p.term_mono = Some((p.mono)());
    }
    // 시한은 첫 SIGTERM 부터다. 리더 끝부터 재면 2·grace 가 나온다(RL51)
    let kill_at = p.term_mono.unwrap_or(leader_end) + p.grace; // mutcheck: rs-reap-grace-from-leader-end
    let _ = leader_end;
    while group_alive(pgid) {
        if !p.result.kill_sent && (p.mono)() >= kill_at {
            signal_group(child, SIGKILL);
            p.result.kill_sent = true;
        }
        if p.result.kill_sent && (p.mono)() >= kill_at + GROUP_GONE_WAIT_SECONDS {
            return false;
        }
        std::thread::sleep(Duration::from_millis(50));
    }
    true
}

/// Python `_abandon`: 감시를 이어 갈 수 없는 그룹을 끝낸다 — SIGTERM, `grace_seconds` 뒤 SIGKILL,
/// 그 뒤 2초 안에 그룹이 사라졌으면 참. 리더는 거둔다(좀비 리더는 그룹에 남는다). 주입한 시계가
/// 멈춰 있어도 끝나도록 실시간으로 잰다
fn abandon(child: &mut Child, spec: &RunSpec) -> bool {
    // mutcheck: rs-runner-abandon-leaves-group
    signal_group(child, libc::SIGTERM);
    let _ = wait_for(child, spec.grace_seconds as f64);
    signal_group(child, SIGKILL);
    let reaped = wait_for(child, GROUP_GONE_WAIT_SECONDS).is_some();
    let until = Instant::now() + Duration::from_secs_f64(GROUP_GONE_WAIT_SECONDS);
    while group_alive(child.id()) && Instant::now() < until {
        std::thread::sleep(Duration::from_millis(50));
    }
    reaped && !group_alive(child.id())
}

// ── 결과 → 끝(벡터 `exit_rules`) ─────────────────────────────────────────────

/// `remote_worker._result_outcome` 의 답
#[derive(Debug, Clone, PartialEq)]
pub struct Outcome {
    pub outcome: &'static str,
    pub summary: Option<String>,
    pub summary_code: Option<&'static str>,
    pub summary_args: Option<Vec<(String, Value)>>,
}

/// `worker.format_limit`: 시간초과 요약 — `limit 2h` · `limit 2m` · `limit 3s`, 시한이 없으면 `limit`
pub fn format_limit(seconds: Option<u64>) -> String {
    match seconds {
        None => "limit".into(),
        Some(s) if s % 3600 == 0 => format!("limit {}h", s / 3600),
        Some(s) if s % 60 == 0 => format!("limit {}m", s / 60),
        Some(s) => format!("limit {s}s"),
    }
}

/// `remote_worker._result_outcome`: 우선순위는 lost > cancelled > timed_out > rc. 자기 멈춤이면
/// `worker_self_stopped`(결정 334)
pub fn result_outcome(result: &RunResult, timeout_seconds: Option<u64>, self_stop_seconds: Option<i64>) -> Outcome {
    if result.lost {
        if let Some(seconds) = self_stop_seconds {
            return Outcome {
                outcome: "lost",
                summary: Some(format!("worker stopped the job itself after {seconds}s without the server")),
                summary_code: Some("worker_self_stopped"),
                summary_args: Some(vec![("seconds".into(), Value::Int(i128::from(seconds)))]),
            };
        }
        return Outcome { outcome: "lost", summary: Some("worker stopped".into()), summary_code: None, summary_args: None };
    }
    if result.cancelled {
        return Outcome { outcome: "cancelled", summary: None, summary_code: None, summary_args: None };
    }
    if result.timed_out {
        return Outcome { outcome: "timed_out", summary: Some(format_limit(timeout_seconds)), summary_code: None, summary_args: None };
    }
    let outcome = if result.rc == Some(0) { "succeeded" } else { "failed" };
    Outcome { outcome, summary: None, summary_code: None, summary_args: None }
}

#[cfg(test)]
#[cfg_attr(windows, allow(dead_code))] // POSIX 만의 시험이 쓰는 도우미가 Windows 에서는 안 쓰인다
mod tests {
    // `#[cfg(unix)]` 가 붙은 시험 · 도우미는 POSIX 도구(sh · 신호 · 모드 · 심볼릭 링크)에 기댄다. 그 시험이
    // 지키는 규칙의 Windows 짝은 `#[cfg(windows)]` 시험이 따로 지킨다. 나머지는 두 OS 에서 같이 돈다
    use super::*;
    #[cfg(unix)]
    use std::sync::OnceLock;
    #[cfg(unix)]
    use std::sync::atomic::AtomicU64;
    use std::sync::atomic::AtomicUsize;
    use std::sync::Mutex;

    // ── 도우미 ───────────────────────────────────────────────────────────────

    type SpawningHook = Box<dyn FnMut(&Obs) -> Result<(), SpawnRefused> + Send>;
    type OutputHook = Box<dyn FnMut(&Obs, &[u8]) -> Result<(), String> + Send>;

    /// 러너 관찰자 대역(`test_job_supervisor_m5tb.Obs` 의 짝)
    #[derive(Default)]
    struct Obs {
        stop: AtomicBool,
        cancel: AtomicBool,
        out: Mutex<Vec<u8>>,
        phases: Mutex<Vec<String>>,
        pids: Mutex<Vec<i32>>,
        on_spawning: Mutex<Option<SpawningHook>>,
        on_output: Mutex<Option<OutputHook>>,
        spawned_err: Mutex<Option<String>>,
    }

    impl Observer for Obs {
        fn phase(&self, phase: &str) {
            self.phases.lock().unwrap().push(phase.into());
        }
        fn output(&self, data: &[u8]) -> Result<(), String> {
            self.out.lock().unwrap().extend_from_slice(data);
            match self.on_output.lock().unwrap().as_mut() {
                Some(f) => f(self, data),
                None => Ok(()),
            }
        }
        fn should_cancel(&self) -> bool {
            self.cancel.load(Ordering::SeqCst)
        }
        fn should_stop(&self) -> bool {
            self.stop.load(Ordering::SeqCst)
        }
        fn spawning(&self) -> Result<(), SpawnRefused> {
            match self.on_spawning.lock().unwrap().as_mut() {
                Some(f) => f(self),
                None => Ok(()),
            }
        }
        fn spawned(&self, pid: i32) -> Result<(), String> {
            self.pids.lock().unwrap().push(pid);
            match self.spawned_err.lock().unwrap().clone() {
                Some(class) => Err(class),
                None => Ok(()),
            }
        }
    }

    impl Obs {
        fn out(&self) -> Vec<u8> {
            self.out.lock().unwrap().clone()
        }
        fn text(&self) -> String {
            String::from_utf8_lossy(&self.out()).into_owned()
        }
        fn pid(&self) -> Option<i32> {
            self.pids.lock().unwrap().first().copied()
        }
        fn wait_pid(&self) -> i32 {
            let until = Instant::now() + Duration::from_secs(10);
            loop {
                if let Some(p) = self.pid() {
                    return p;
                }
                assert!(Instant::now() < until, "the job never started");
                std::thread::sleep(Duration::from_millis(5));
            }
        }
    }

    fn scratch(name: &str) -> PathBuf {
        static N: AtomicUsize = AtomicUsize::new(0);
        let d = std::env::temp_dir().join(format!(
            "rcmw-run-{name}-{}-{}",
            std::process::id(),
            N.fetch_add(1, Ordering::SeqCst)
        ));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(d.join("ws")).unwrap();
        d.canonicalize().unwrap()
    }

    fn spec(dir: &Path, argv: &[&str]) -> RunSpec {
        RunSpec {
            job_id: 1,
            preset_name: "ship".into(),
            argv: argv.iter().map(|s| s.to_string()).collect(),
            env: vec![],
            env_passthrough: vec!["PATH".into()],
            timeout_seconds: None,
            inputs: vec![],
            requester_label: "t".into(),
            source: Source { mode: "tree".into(), ..Source::default() },
            workspace: dir.join("ws"),
            log_path: dir.join("log.txt"),
            grace_seconds: 10,
            requires: vec![],
            mask: None,
            irreversible: false,
            disconnect_grace_seconds: None,
        }
    }

    fn sh(script: &str) -> Vec<String> {
        vec!["/bin/sh".into(), "-c".into(), script.into()]
    }

    fn run(s: &RunSpec, obs: &Obs) -> Result<RunResult, RunFailure> {
        run_job(s, obs, &RunOptions::default())
    }

    fn runner_err(f: Result<RunResult, RunFailure>) -> RunnerError {
        match f {
            Err(RunFailure::Runner(e)) => e,
            other => panic!("expected a RunnerError, got {other:?}"),
        }
    }

    fn alive(pid: i64) -> bool {
        // 좀비는 죽은 것으로 본다
        if !crate::ident::pid_alive(pid) {
            return false;
        }
        let out = Command::new("ps").args(["-o", "stat=", "-p", &pid.to_string()]).output();
        out.map(|o| {
            let s = String::from_utf8_lossy(&o.stdout).trim().to_string();
            !s.is_empty() && !s.starts_with('Z')
        })
        .unwrap_or(true)
    }

    fn wait_dead(pid: i64, seconds: f64) -> Option<f64> {
        let began = Instant::now();
        while began.elapsed().as_secs_f64() < seconds {
            if !alive(pid) {
                return Some(began.elapsed().as_secs_f64());
            }
            std::thread::sleep(Duration::from_millis(20));
        }
        None
    }

    fn read_pid(path: &Path) -> i64 {
        let until = Instant::now() + Duration::from_secs(10);
        loop {
            if let Ok(t) = std::fs::read_to_string(path) {
                if let Ok(p) = t.trim().parse() {
                    return p;
                }
            }
            assert!(Instant::now() < until, "no pid in {}", path.display());
            std::thread::sleep(Duration::from_millis(10));
        }
    }

    // ── Windows 의 잡 트리(M17 R2) ───────────────────────────────────────────────

    #[test]
    fn wm75_sigkill_ends_the_whole_tree_and_sigterm_only_asks() {
        // WM75 의 단위 짝 — 두 OS 가 같이 본다. SIGKILL 이 트리를 끝내는 일로 이어지지 않으면 취소해도
        // 손자가 남는다
        assert_eq!(tree_action(SIGKILL), TreeAction::Terminate);
        assert_eq!(tree_action(libc::SIGTERM), TreeAction::AskToStop);
    }

    #[test]
    fn wm74_the_program_is_looked_for_in_path_then_with_each_pathext() {
        let names = |v: Vec<PathBuf>| -> Vec<String> {
            v.iter().map(|p| p.file_name().unwrap().to_string_lossy().into_owned()).collect()
        };
        let got = windows_candidates("npm", Some("C:\\a;D:\\b"), Some(".EXE;.CMD"));
        assert_eq!(names(got.clone()), ["npm", "npm.EXE", "npm.CMD", "npm", "npm.EXE", "npm.CMD"]);
        assert!(got[3].to_string_lossy().starts_with("D:"), "{:?}", got[3]);
        // 이름에 경로가 있으면 PATH 를 보지 않는다
        let got = windows_candidates("tools\\run", Some("C:\\a"), Some(".CMD"));
        assert_eq!(got.len(), 2, "{got:?}");
        // PATHEXT 가 없으면 기본 넷
        assert_eq!(windows_candidates("x", Some("C:\\a"), None).len(), 5);
        // PATH 가 없거나 비면 후보가 없다 — 그때는 이름 그대로 OS 가 찾는다
        assert!(windows_candidates("x", None, None).is_empty());
    }

    #[test]
    fn f1_pure_a_bare_name_without_a_candidate_is_not_started_by_name() {
        // `windows_program` 은 Windows 의 `spawn` 이 쓰는 판정이고 어느 OS 에서나 돈다. 경로 없는 이름이 후보에서 안
        // 나왔으면 `None` 이다 — 이름 그대로 넘기면 std 가 자식의 PATH 의 상대 칸(`.`)으로 다시 찾는다(F1)
        assert_eq!(windows_program("tool", Some("."), Some(".EXE"), |_| true), None);
        assert_eq!(windows_program("tool", Some(r"C:\a"), Some(".EXE"), |_| false), None);
        assert_eq!(windows_program("tool", None, None, |_| true), None);
        // 후보 가운데 파일인 첫 것이다
        let found = windows_program("tool", Some(r"C:\a"), Some(".EXE"), |p| p.to_string_lossy().ends_with("tool.EXE"));
        assert!(found.is_some_and(|p| p.to_string_lossy().ends_with("tool.EXE")));
        // 경로가 있는 이름은 후보에 파일이 없어도 그대로 시도한다
        assert_eq!(windows_program(r"tools\run", Some(r"C:\a"), Some(".CMD"), |_| false), Some(PathBuf::from(r"tools\run")));
    }

    #[test]
    fn s_f1_a_relative_path_entry_is_never_searched() {
        // Python `windows_tool`(결정 458) — PATH 의 절대 폴더만 본다. `.` · `rel` · `..\x` 는 현재 폴더에 기대는 칸이다
        let got = windows_candidates("npm", Some(r".;rel;..\x;C:\a;\\srv\share\t;D:rel;E:/b"), Some(".EXE"));
        let dirs: Vec<String> = got.iter().map(|p| p.parent().unwrap().to_string_lossy().replace('/', "\\")).collect();
        let mut dirs = dirs;
        dirs.dedup();
        assert_eq!(dirs, [r"C:\a", r"\\srv\share\t", r"E:\b"], "{got:?}");
        assert!(windows_candidates("npm", Some(".;rel"), Some(".EXE")).is_empty());
        // 이름에 경로가 있으면 PATH 를 보지 않는다 — 그 이름 그대로다
        assert_eq!(windows_candidates(r"tools\run", Some(r".;C:\a"), Some(".CMD")).len(), 2);
    }

    #[test]
    fn wm74_environment_names_match_without_case_on_windows_only() {
        assert!(env_name_eq(b"PATH", b"PATH"));
        assert_eq!(env_name_eq(b"Path", b"PATH"), cfg!(windows));
    }

    #[cfg(windows)]
    fn cmd(script: &str) -> Vec<String> {
        vec!["cmd".into(), "/c".into(), script.into()]
    }

    #[cfg(windows)]
    fn win_spec(dir: &Path, argv: Vec<String>) -> RunSpec {
        let mut s = spec(dir, &[]);
        s.argv = argv;
        s.env_passthrough = vec!["PATH".into(), "SystemRoot".into(), "ComSpec".into(), "PATHEXT".into()];
        s.grace_seconds = 1;
        s
    }

    #[cfg(windows)]
    #[test]
    fn wm74_a_job_runs_in_a_job_object_and_its_output_reaches_the_log() {
        let dir = scratch("win-run");
        let obs = Obs::default();
        let r = run(&win_spec(&dir, cmd("echo hello from the job")), &obs).unwrap();
        assert_eq!(r.rc, Some(0), "{}", obs.text());
        assert!(obs.text().contains("hello from the job"), "{}", obs.text());
        assert!(std::fs::read_to_string(dir.join("log.txt")).unwrap().contains("hello from the job"));
        let pid = obs.pid().unwrap();
        assert!(obs.phases.lock().unwrap().iter().any(|p| p == PHASE_EXECUTING));
        assert!(crate::os::tree_pids(pid as u32).is_empty(), "the tree is let go after the job");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(windows)]
    #[test]
    fn wm74_a_program_that_is_not_there_is_launch_executable_missing() {
        let dir = scratch("win-missing");
        let obs = Obs::default();
        let e = runner_err(run(&win_spec(&dir, vec!["no-such-program-rcmw".into()]), &obs));
        assert_eq!(e.code, "launch_executable_missing", "{e:?}");
        assert!(obs.pid().is_none());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(windows)]
    #[test]
    fn f1_a_bare_name_is_not_found_through_a_relative_path_entry_of_the_job() {
        // 후보가 없을 때 이름 그대로 `Command::new` 에 넘기면 std 가 자식의 PATH 로 다시 찾는다 — `.` 같은 상대 칸은
        // rcmw 의 현재 폴더에 기댄다. 경로 없는 이름이 후보에서 안 나왔으면 도구가 없는 것이다(Python `windows_tool`)
        let dir = scratch("win-f1");
        let cmd_exe = PathBuf::from(std::env::var("SystemRoot").unwrap_or_else(|_| r"C:\Windows".into())).join(r"System32\cmd.exe");
        let here = std::env::current_dir().unwrap();
        let planted = here.join("rcmw_f1_planted_tool.exe");
        struct Gone(PathBuf);
        impl Drop for Gone {
            fn drop(&mut self) {
                let _ = std::fs::remove_file(&self.0);
            }
        }
        let _gone = Gone(planted.clone());
        std::fs::copy(&cmd_exe, &planted).expect("plant a runnable file in rcmw's current folder");
        let mut s = win_spec(&dir, vec!["rcmw_f1_planted_tool".into(), "/c".into(), "exit 0".into()]);
        s.env = vec![("PATH".into(), ".".into()), ("PATHEXT".into(), ".EXE".into())];
        let obs = Obs::default();
        let e = runner_err(run(&s, &obs));
        assert_eq!(e.code, "launch_executable_missing", "{e:?}");
        assert!(e.log.contains("cannot start 'rcmw_f1_planted_tool'"), "{e:?}");
        assert!(obs.pid().is_none(), "the file of the current folder was started");
        // 같은 파일이 PATH 의 절대 칸에 있으면 뜬다 — 시험이 파일을 못 띄워서 통과하는 것을 막는다
        s.env = vec![("PATH".into(), here.display().to_string()), ("PATHEXT".into(), ".EXE".into())];
        let obs = Obs::default();
        let r = run(&s, &obs).unwrap();
        assert_eq!(r.rc, Some(0), "{}", obs.text());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(windows)]
    #[test]
    fn wm74_a_cmd_script_is_found_through_pathext_in_the_jobs_path() {
        let dir = scratch("win-pathext");
        std::fs::write(dir.join("ws").join("tool.cmd"), "@echo off\r\necho from the script\r\n").unwrap();
        let mut s = win_spec(&dir, vec!["tool".into()]);
        s.env = vec![("PATH".into(), format!("{};{}", dir.join("ws").display(), std::env::var("PATH").unwrap_or_default()))];
        let obs = Obs::default();
        let r = run(&s, &obs).unwrap();
        assert_eq!(r.rc, Some(0), "{}", obs.text());
        assert!(obs.text().contains("from the script"), "{}", obs.text());
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(windows)]
    #[test]
    fn wm75_cancelling_a_job_ends_its_grandchild_too() {
        // WM75 — 잡이 손자 프로세스(`ping`)를 띄워 둔다. 취소하면 트리 전체가 끝나고 상태는 cancelled 다
        let dir = scratch("win-cancel");
        let obs = Arc::new(Obs::default());
        let s = win_spec(&dir, cmd("ping -n 60 127.0.0.1 > nul"));
        let o2 = obs.clone();
        let runner = std::thread::spawn(move || run(&s, &o2));
        let leader = obs.wait_pid() as u32;
        let began = Instant::now();
        let mut members = crate::os::tree_pids(leader);
        while members.len() < 2 && began.elapsed() < Duration::from_secs(10) {
            std::thread::sleep(Duration::from_millis(20));
            members = crate::os::tree_pids(leader);
        }
        assert!(members.len() >= 2, "the shell and its ping run in the job: {members:?}");
        obs.cancel.store(true, Ordering::SeqCst);
        let r = runner.join().unwrap().unwrap();
        assert!(r.cancelled, "{r:?}");
        let until = Instant::now() + Duration::from_secs(10);
        while members.iter().any(|p| crate::os::pid_alive(i64::from(*p))) && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(20));
        }
        let left: Vec<u32> = members.iter().copied().filter(|p| crate::os::pid_alive(i64::from(*p))).collect();
        assert!(left.is_empty(), "processes of the cancelled job still run: {left:?}");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn wm74_serialized_spawns_wait_for_the_spawn_lock() {
        // F4 — git · 프로브가 프로세스를 띄우는 한 번은 `SPAWN_LOCK` 을 쥔 채다. 자물쇠를 다른 곳이 쥐고
        // 있는 동안 띄우는 일은 시작하지 못하고, 놓으면 곧 돈다(실패 방향이 안전한 시험: 자물쇠가 없으면 곧바로 돈다)
        use std::sync::atomic::{AtomicBool, Ordering};
        let entered = Arc::new(AtomicBool::new(false));
        let held = SPAWN_LOCK.lock().unwrap_or_else(|e| e.into_inner());
        let worker = {
            let entered = entered.clone();
            std::thread::spawn(move || serialized(|| entered.store(true, Ordering::SeqCst)))
        };
        std::thread::sleep(std::time::Duration::from_millis(150));
        assert!(!entered.load(Ordering::SeqCst), "the spawn ran while the lock was held elsewhere");
        drop(held);
        worker.join().unwrap();
        assert!(entered.load(Ordering::SeqCst));
    }

    #[cfg(windows)]
    #[test]
    fn wm75_a_job_that_leaves_a_process_behind_is_ended_with_its_job() {
        // 리더가 끝나도 `start /b` 로 띄운 `ping` 이 Job 에 남는다 — 일이 끝나 Job 을 놓으면 그것도 끝난다
        let dir = scratch("win-leftover");
        let obs = Arc::new(Obs::default());
        let s = win_spec(&dir, cmd("start /b ping -n 60 127.0.0.1 > nul"));
        let o2 = obs.clone();
        let runner = std::thread::spawn(move || run(&s, &o2));
        let leader = obs.wait_pid() as u32;
        let mut members = Vec::new();
        let began = Instant::now();
        while !members.iter().any(|p| *p != leader) && began.elapsed() < Duration::from_secs(10) {
            members = crate::os::tree_pids(leader);
            std::thread::sleep(Duration::from_millis(20));
        }
        assert!(members.iter().any(|p| *p != leader), "the ping is in the job: {members:?}");
        // 펌프는 파이프가 닫히기를 기다린다 — `ping` 이 stdout 을 쥐고 있으니 취소해 끝낸다
        obs.cancel.store(true, Ordering::SeqCst);
        let _ = runner.join().unwrap();
        let until = Instant::now() + Duration::from_secs(10);
        while members.iter().any(|p| crate::os::pid_alive(i64::from(*p))) && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(20));
        }
        assert!(members.iter().all(|p| !crate::os::pid_alive(i64::from(*p))), "{members:?}");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(unix)]
    fn kill_quietly(pid: i64) {
        unsafe { libc::kill(pid as libc::pid_t, libc::SIGKILL) };
    }

    /// 행위 스레드가 패닉으로 끝나면 취소를 건다 — 잡을 끝낼 쪽이 사라져 `run_job` 이 영영 돌아오지
    /// 않는 일을 막는다(FL3)
    struct CancelOnPanic(Arc<Obs>);

    impl Drop for CancelOnPanic {
        fn drop(&mut self) {
            if std::thread::panicking() {
                self.0.cancel.store(true, Ordering::SeqCst);
            }
        }
    }

    /// 잡을 지켜보다 끝내는 시험 스레드(취소를 걸거나 감독자를 죽인다). 그 스레드가 실패하면
    /// 취소를 걸어 잡을 끝낸다 — 시험은 `join()` 에서 그 패닉으로 빨갛게 끝나고 멈추지 않는다
    fn actor<T: Send + 'static>(obs: &Arc<Obs>, f: impl FnOnce() -> T + Send + 'static) -> std::thread::JoinHandle<T> {
        let guard = CancelOnPanic(obs.clone());
        std::thread::spawn(move || {
            let _guard = guard;
            f()
        })
    }

    #[cfg(unix)]
    #[test]
    fn fl3_an_actor_that_fails_ends_the_job_instead_of_hanging_the_test_binary() {
        // FL3 (rcm-ci 잡 4527 · 4566): 감독자 시험 셋은 SIGTERM 에만 끝나는 잡을 띄우고 행위
        // 스레드가 취소하거나 감독자를 죽인다. 그 스레드가 `read_pid` 의 10초 시한에 패닉하면 아무도
        // 잡을 끝내지 않아 `run_job` 이 돌아오지 않고 시험 바이너리가 멈춘다(7시간 넘게, 감독자
        // 셋과 함께). 실패한 행위 스레드는 취소를 걸어 잡을 끝내야 한다 — 시험은 빨갛게 끝난다
        let dir = scratch("actorfail");
        let obs = Arc::new(Obs::default());
        // 잡이 뜬 뒤에 실패한다 — 잡 4527 의 고아처럼 잡과 그 그룹이 이미 있다. 뜨기 전에 실패하면
        // 러너는 띄우기 직전 확인에서 곧바로 돌아오고, 그것은 이 시험이 보려는 길이 아니다
        let o = obs.clone();
        let failed = actor(&obs, move || {
            o.wait_pid();
            panic!("no pid before the deadline (simulated)")
        });
        let mut s = spec(&dir, &[]);
        s.argv = sh("trap 'exit 0' TERM; while :; do sleep 0.1; done");
        s.grace_seconds = 1;
        let (tx, rx) = mpsc::channel();
        let runner = {
            let obs = obs.clone();
            std::thread::spawn(move || {
                let _ = tx.send(run(&s, &obs));
            })
        };
        let ended = rx.recv_timeout(Duration::from_secs(30));
        if ended.is_err() {
            obs.cancel.store(true, Ordering::SeqCst); // 빨간 판도 끝나게
        }
        runner.join().unwrap();
        assert!(failed.join().is_err(), "the actor was meant to fail");
        let r = ended.expect("run_job never returned after its actor failed: the test binary would hang").unwrap();
        // `group_gone` 은 보지 않는다 — 표식 없는 잡의 펌프 길은 그 값을 정하지 않는다(None)
        assert!(r.cancelled, "{r:?}");
    }

    #[cfg(unix)]
    /// `rcmw` 바이너리(감독자). 시험 바이너리는 `rcmw supervise` 가 아니므로 같은 작업 공간을 따로
    /// 빌드한다 — 시험 프로세스마다 한 번, 대상 폴더 `<target>/rcmw-runner-tests`.
    ///
    /// cargo 는 아무것도 안 바뀐 빌드에서도 `debug/rcmw` 를 지우고 다시 놓는다. 그 폴더를 여러 시험
    /// 프로세스가 함께 쓰므로(rcm-ci 의 xdist 워커들) 그 자리를 그대로 띄우면 다른 프로세스의 빌드
    /// 가 그 파일을 지우는 순간과 겹친다(P2-3, rcm-ci #4458 · #4460). 그래서 빌드는 잠금 아래에서
    /// 하고, 같은 잠금 아래에서 이 프로세스의 몫(`held/<pid>/rcmw`, 같은 inode 의 하드 링크)을 떠
    /// 둔다. cargo 는 다음 빌드에서 새 inode 를 놓으므로 그 몫은 바뀌지 않는다
    fn rcmw() -> PathBuf {
        static HELD: OnceLock<PathBuf> = OnceLock::new();
        HELD.get_or_init(|| {
            let (built, _lock) = build_rcmw();
            hold_rcmw(&built) // mutcheck: rs-runner-tests-supervisor-not-held
        })
        .clone()
    }

    #[cfg(unix)]
    /// 다른 시험 프로세스의 `rcmw()` 가 하는 빌드 그대로 — 잠금(`rcmw-runner-tests.lock` 의 flock)을
    /// 잡고 빌드한 뒤 cargo 가 내놓은 자리와 그 잠금을 돌려준다. 잠금은 그 파일을 닫을 때 풀린다
    fn build_rcmw() -> (PathBuf, File) {
        let manifest = Path::new(env!("CARGO_MANIFEST_DIR"));
        let target = std::env::var_os("CARGO_TARGET_DIR")
            .map(PathBuf::from)
            .unwrap_or_else(|| manifest.join("../target"));
        let dir = target.join("rcmw-runner-tests");
        std::fs::create_dir_all(&dir).unwrap();
        let lock = File::create(target.join("rcmw-runner-tests.lock")).unwrap();
        assert_eq!(unsafe { libc::flock(lock.as_raw_fd(), libc::LOCK_EX) }, 0, "flock: {}", io::Error::last_os_error());
        let out = Command::new(env!("CARGO"))
            .args(["build", "--locked", "--offline", "--bin", "rcmw", "--target-dir"])
            .arg(&dir)
            .current_dir(manifest.join(".."))
            .env_remove("CARGO_TARGET_DIR")
            .output()
            .expect("run cargo build for rcmw");
        assert!(out.status.success(), "cargo build rcmw: {}", String::from_utf8_lossy(&out.stderr));
        (dir.join("debug").join("rcmw"), lock)
    }

    /// 빌드 잠금 아래에서 부른다. 끝난 프로세스의 몫은 지운다(pid 가 다시 쓰이면 남을 뿐 해는 없다)
    fn hold_rcmw(built: &Path) -> PathBuf {
        let held = built.parent().unwrap().parent().unwrap().join("held");
        let me = std::process::id();
        if let Ok(entries) = std::fs::read_dir(&held) {
            for entry in entries.flatten() {
                let pid = entry.file_name().to_str().and_then(|n| n.parse::<i64>().ok());
                if pid.is_some_and(|p| p != i64::from(me) && !crate::ident::pid_alive(p)) {
                    let _ = std::fs::remove_dir_all(entry.path());
                }
            }
        }
        let mine = held.join(me.to_string());
        let _ = std::fs::remove_dir_all(&mine);
        std::fs::create_dir_all(&mine).unwrap();
        let path = mine.join("rcmw");
        // 하드 링크는 쓰는 fd 를 열지 않는다 — 복사하면 그사이 다른 스레드의 fork 가 그 fd 를 물려받아
        // Linux 에서 ETXTBSY 가 날 수 있다. 같은 폴더 아래라 링크가 안 되는 일은 드물다
        if std::fs::hard_link(built, &path).is_err() {
            std::fs::copy(built, &path).unwrap();
        }
        path
    }

    #[cfg(unix)]
    #[test]
    fn rw6_the_supervisor_a_test_runs_is_not_replaced_by_another_test_processs_build() {
        // P2-3: cargo 는 아무것도 안 바뀐 빌드에서도 `debug/rcmw` 를 지우고 다시 놓는다. 공유
        // 대상 폴더에서 다른 시험 프로세스의 `rcmw()` 가 그 빌드를 하는 동안 이 프로세스가 감독자를
        // 띄우면 그 파일이 없다(rcm-ci #4458 · #4460). 이 프로세스가 쓰는 감독자는 그 빌드에 안 바뀐다
        use std::os::unix::fs::MetadataExt;
        let mine = rcmw();
        let before = std::fs::metadata(&mine).unwrap().ino();
        drop(build_rcmw());
        let after = std::fs::metadata(&mine).map(|m| m.ino());
        assert_eq!(after.ok(), Some(before), "another build replaced the supervisor this process runs: {}", mine.display());
    }

    #[cfg(unix)]
    #[test]
    fn rw6_a_supervisor_gone_at_the_spawn_is_a_broken_install_not_a_missing_command() {
        // P2-3: 확인(`supervised_argv`)과 띄우기 사이에 감독자 파일이 사라지면 ENOENT 는 감독자의
        // 것이다 — 「cannot start '<명령>'」 으로 프리셋의 명령을 탓하지 않고, 확인에서 없을 때와
        // 같은 깨진 설치(Python `supervised_argv` 의 `SupervisorMissing`)다
        let dir = scratch("supgone");
        let ran = dir.join("ran");
        let sup = dir.join("rcmw");
        std::fs::write(&sup, b"").unwrap();
        let opts = RunOptions { supervisor: Some(sup.clone()), ..RunOptions::default() };
        let obs = Obs::default();
        let gone = sup.clone();
        *obs.on_spawning.lock().unwrap() = Some(Box::new(move |_o: &Obs| {
            std::fs::remove_file(&gone).unwrap();
            Ok(())
        }));
        let e = runner_err(run_job(&irreversible(&dir, vec!["touch".into(), ran.to_string_lossy().into_owned()], 10), &obs, &opts));
        assert_eq!(
            (e.code.as_str(), e.args.clone(), e.log.as_str(), e.group_gone),
            ("launch_failed", vec![("error".into(), "SupervisorMissing".into())], "missing rcmw", Some(true))
        );
        assert!(!ran.exists() && obs.pid().is_none());
        // 감독자가 있고 워크스페이스가 없으면 Python 처럼 명령의 이름으로 남는다(그 ENOENT 는 감독자 것이 아니다)
        std::fs::write(&sup, b"").unwrap();
        let mut s = irreversible(&dir, vec!["touch".into(), ran.to_string_lossy().into_owned()], 10);
        s.workspace = dir.join("no-such-workspace");
        let e = runner_err(run_job(&s, &Obs::default(), &opts));
        assert_eq!((e.code.as_str(), e.group_gone), ("launch_executable_missing", Some(true)));
        assert!(e.log.starts_with("cannot start 'touch': FileNotFoundError"), "{}", e.log);
    }

    #[cfg(unix)]
    fn opts_with_rcmw() -> RunOptions<'static> {
        RunOptions { supervisor: Some(rcmw()), ..RunOptions::default() }
    }

    fn irreversible(dir: &Path, argv: Vec<String>, grace: u64) -> RunSpec {
        let mut s = spec(dir, &[]);
        s.argv = argv;
        s.irreversible = true;
        s.grace_seconds = grace;
        s
    }

    /// 자식 하나를 남기는 명령 — SIGTERM 을 무시하는 손자가 pid 를 적고, 명령은 SIGTERM 에 끝난다
    /// (`test_job_supervisor_m5tb.LEAVES_A_TERM_IGNORING_CHILD` 의 셸 판)
    fn leaves_a_term_ignoring_child(pidfile: &Path) -> Vec<String> {
        sh(&format!(
            "(trap '' TERM; exec sleep 30 >/dev/null 2>&1) & echo $! > {}; trap 'exit 0' TERM; while :; do sleep 0.1; done",
            pidfile.display()
        ))
    }

    fn os_pairs(v: &[(&str, &str)]) -> Vec<(OsString, OsString)> {
        v.iter().map(|(k, val)| (OsString::from(k), OsString::from(val))).collect()
    }

    fn vector(name: &str) -> Value {
        let path = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../tests/vectors/worker")
            .join(format!("{name}.json"));
        json::parse(&std::fs::read_to_string(path).unwrap()).unwrap()
    }

    // ── RW7: 잡 프로세스가 시작하는 상태 ───────────────────────────────────────

    #[test]
    fn rw7_build_env_matches_the_vector() {
        let doc = vector("build_env");
        let Some(Value::Array(cases)) = doc.get("cases") else { panic!() };
        assert!(cases.len() >= 3);
        for case in cases {
            let inp = case.get("input").unwrap();
            let s = |k: &str| inp.get(k).and_then(Value::as_str).unwrap_or("").to_string();
            let pairs = |k: &str| match inp.get(k) {
                Some(Value::Object(items)) => items.clone(),
                _ => vec![],
            };
            let strs = |v: Vec<(String, Value)>| -> Vec<(String, String)> {
                v.into_iter().map(|(k, v)| (k, v.as_str().unwrap().to_string())).collect()
            };
            let src = inp.get("source").unwrap();
            let mut sp = spec(Path::new("/x"), &["true"]);
            sp.job_id = inp.get("job_id").and_then(Value::as_py_int).unwrap() as i64;
            sp.preset_name = s("preset_name");
            sp.env = strs(pairs("env"));
            sp.env_passthrough = match inp.get("env_passthrough") {
                Some(Value::Array(a)) => a.iter().map(|v| v.as_str().unwrap().to_string()).collect(),
                _ => vec![],
            };
            sp.inputs = pairs("inputs");
            sp.requester_label = s("requester_label");
            sp.source = Source {
                mode: src.get("mode").and_then(Value::as_str).unwrap().into(),
                ref_: src.get("ref").and_then(Value::as_str).map(str::to_string),
                base_sha: src.get("base_sha").and_then(Value::as_str).map(str::to_string),
                dirty: match src.get("dirty") {
                    Some(Value::Bool(b)) => Some(*b),
                    _ => None,
                },
            };
            sp.workspace = PathBuf::from(s("workspace"));
            sp.log_path = PathBuf::from(s("log_path"));
            let environ: Vec<(OsString, OsString)> =
                strs(pairs("environ")).into_iter().map(|(k, v)| (k.into(), v.into())).collect();
            let got = Value::Object(
                build_env(&sp, &environ)
                    .into_iter()
                    .map(|(k, v)| (k.to_string_lossy().into_owned(), Value::Str(v.to_string_lossy().into_owned())))
                    .collect(),
            );
            assert!(got.same(case.get("expect").unwrap()), "{:?}: {got:?}", case.get("id"));
        }
    }

    fn string_pairs(v: Option<&Value>) -> Vec<(String, String)> {
        match v {
            Some(Value::Object(items)) => {
                items.iter().map(|(k, v)| (k.clone(), v.as_str().unwrap().to_string())).collect()
            }
            _ => vec![],
        }
    }

    // WM74(잡 환경): Windows 의 잡 환경은 기본 이름 층을 깐다(Python `jobenv.windows_job_env`, 결정 457)
    #[test]
    fn wm74_the_base_names_are_pythons_base_env_names() {
        let doc = vector("windows_job_env");
        let Some(Value::Array(names)) = doc.get("base_names") else { panic!() };
        let python: Vec<&str> = names.iter().map(|v| v.as_str().unwrap()).collect();
        assert_eq!(BASE_ENV_NAMES.to_vec(), python);
    }

    #[test]
    fn wm74_windows_job_env_matches_the_vector() {
        let doc = vector("windows_job_env");
        let Some(Value::Array(cases)) = doc.get("cases") else { panic!() };
        assert!(cases.len() >= 5);
        for case in cases {
            let passthrough: Vec<String> = match case.get("passthrough") {
                Some(Value::Array(a)) => a.iter().map(|v| v.as_str().unwrap().to_string()).collect(),
                _ => vec![],
            };
            let mut got = windows_job_env(
                &passthrough,
                &string_pairs(case.get("preset")),
                &string_pairs(case.get("environ")),
            );
            got.sort();
            let Some(Value::Array(expect)) = case.get("expect") else { panic!() };
            let want: Vec<(String, String)> = expect
                .iter()
                .map(|pair| {
                    let Value::Array(p) = pair else { panic!() };
                    (p[0].as_str().unwrap().to_string(), p[1].as_str().unwrap().to_string())
                })
                .collect();
            assert_eq!(got, want, "{:?}", case.get("name"));
        }
    }

    #[test]
    fn wm74_build_env_on_windows_has_the_base_names_and_one_name_per_spelling() {
        let mut sp = spec(Path::new("/x"), &["true"]);
        sp.env_passthrough = vec!["Path".into()];
        sp.env = vec![("rcm_job_id".into(), "preset".into()), ("Keep".into(), "k".into())];
        sp.job_id = 7;
        let environ = os_pairs(&[
            ("SystemRoot", r"C:\Windows"),
            ("Path", r"C:\bin"),
            ("RCM_WORKER_TOKEN", "rcm-token-must-not-leak"),
            ("Other", "o"),
        ]);
        let env: Vec<(String, String)> = build_env_for(&sp, &environ, true)
            .into_iter()
            .map(|(k, v)| (k.to_string_lossy().into_owned(), v.to_string_lossy().into_owned()))
            .collect();
        let get = |name: &str| env.iter().find(|(k, _)| k == name).map(|(_, v)| v.clone());
        assert_eq!(get("SYSTEMROOT").as_deref(), Some(r"C:\Windows"), "{env:?}");
        assert_eq!(get("Path").as_deref(), Some(r"C:\bin"));
        assert_eq!(get("RCM_JOB_ID").as_deref(), Some("7"), "the real name beats the preset's spelling");
        assert_eq!(get("rcm_job_id"), None);
        assert_eq!(get("Keep").as_deref(), Some("k"));
        assert_eq!(get("RCM_WORKER_TOKEN"), None);
        assert_eq!(get("Other"), None);
        let mut upper: Vec<String> = env.iter().map(|(k, _)| k.to_uppercase()).collect();
        let before = upper.len();
        upper.sort();
        upper.dedup();
        assert_eq!(upper.len(), before, "no two spellings of one name: {env:?}");
    }

    #[cfg(unix)]
    #[test]
    fn rw7_the_job_env_is_build_env_and_nothing_else() {
        // 워커는 토큰과 서비스 PATH 를 환경으로 받았고 프리셋은 PATH · HOME 만 넘긴다
        let dir = scratch("env");
        let environ = os_pairs(&[
            ("PATH", "/usr/bin:/bin"),
            ("HOME", "/h"),
            ("RCM_WORKER_TOKEN", "rcm-token-must-not-leak"),
            ("RCM_SERVER", "http://127.0.0.1:9"),
            ("RCM_WORKER_IMPLEMENTATION", "rust"),
            ("SECRET", "x"),
        ]);
        let mut s = spec(&dir, &["/usr/bin/env"]);
        s.env_passthrough = vec!["PATH".into(), "HOME".into()];
        s.env = vec![("A".into(), "1".into())];
        s.inputs = vec![("flavor".into(), Value::Str("dev".into()))];
        let obs = Obs::default();
        let r = run_job(&s, &obs, &RunOptions { environ: Some(environ.clone()), ..RunOptions::default() }).unwrap();
        assert_eq!(r.rc, Some(0));
        let printed: Vec<String> = obs.text().lines().map(str::to_string).collect();
        let want: Vec<String> = build_env(&s, &environ)
            .iter()
            .map(|(k, v)| format!("{}={}", k.to_string_lossy(), v.to_string_lossy()))
            .collect();
        assert_eq!(printed, want, "the job env is not build_env, in its order");
        assert!(!obs.text().contains("rcm-token-must-not-leak"));
        // 이 프로세스의 환경에서도 passthrough 밖은 오지 않는다
        let obs = Obs::default();
        run(&spec(&dir, &["/usr/bin/env"]), &obs).unwrap();
        for line in obs.text().lines() {
            let key = line.split('=').next().unwrap();
            assert!(key == "PATH" || key.starts_with("RCM_"), "{line}");
        }
    }

    #[cfg(unix)]
    #[test]
    fn rw7_the_job_runs_in_the_workspace() {
        let dir = scratch("cwd");
        let obs = Obs::default();
        run(&spec(&dir, &["/bin/pwd"]), &obs).unwrap();
        assert_eq!(obs.text(), format!("{}\n", dir.join("ws").display()));
    }

    /// 프로세스의 3번 이상 fd 와 fd 0 의 이름
    fn fds_of(pid: i32) -> (Vec<i32>, String) {
        if cfg!(target_os = "linux") {
            let fds = std::fs::read_dir(format!("/proc/{pid}/fd"))
                .map(|rd| rd.filter_map(|e| e.ok()?.file_name().to_str()?.parse().ok()).collect())
                .unwrap_or_default();
            let fds: Vec<i32> = fds;
            let stdin = std::fs::read_link(format!("/proc/{pid}/fd/0")).map(|p| p.display().to_string());
            return (fds.into_iter().filter(|f| *f > 2).collect(), stdin.unwrap_or_default());
        }
        let out = Command::new("/usr/sbin/lsof").args(["-a", "-p", &pid.to_string(), "-d", "0-1023", "-Ffn"]).output().unwrap();
        let text = String::from_utf8_lossy(&out.stdout).into_owned();
        let (mut fds, mut stdin, mut current) = (Vec::new(), String::new(), -1);
        for line in text.lines() {
            if let Some(n) = line.strip_prefix('f') {
                current = n.parse().unwrap_or(-1);
                if current > 2 {
                    fds.push(current);
                }
            } else if let (Some(name), 0) = (line.strip_prefix('n'), current) {
                stdin = name.to_string();
            }
        }
        (fds, stdin)
    }

    #[cfg(unix)]
    #[test]
    fn rp113_jobs_started_while_helpers_start_never_inherit_a_helper_pipe() {
        // RP113 — 도우미가 파이프를 만들고 띄우는 동안 잡이 fork 해도 도우미의 fd 가 잡에 새지 않는다.
        // 도우미를 스무 번 띄우는 스레드와 잡 스무 개를 겹쳐 돌리고 잡마다 3번 이상의 fd 가 없는지 본다
        let helper = crate::handoff::Helper { argv: vec!["/bin/sh".into(), "-c".into(), "read x".into(), "dbl".into()], tail: vec![] };
        let start = crate::helper::start_message("discover", &"0".repeat(32), "http://192.0.2.1:8787", "tok", 0, None);
        let done = Arc::new(AtomicBool::new(false));
        let spawner = {
            let (done, helper, start) = (done.clone(), helper, start);
            std::thread::spawn(move || {
                for _ in 0..20 {
                    // 도우미는 첫 줄을 읽고 끝난다 — 띄우기만 겹치면 된다
                    let _ = crate::helper::run(&helper, "discover", &start, Duration::from_secs(5), &|| false);
                }
                done.store(true, Ordering::SeqCst);
            })
        };
        let mut jobs = 0;
        while jobs < 20 {
            let dir = scratch("rp113");
            let obs = Arc::new(Obs::default());
            let seen = Arc::new(Mutex::new(None));
            let probe = {
                let (obs, seen) = (obs.clone(), seen.clone());
                std::thread::spawn(move || {
                    let pid = obs.wait_pid();
                    let until = Instant::now() + Duration::from_secs(10);
                    while !obs.text().contains("up\n") && Instant::now() < until {
                        std::thread::sleep(Duration::from_millis(5));
                    }
                    *seen.lock().unwrap() = Some(fds_of(pid).0);
                    obs.cancel.store(true, Ordering::SeqCst);
                })
            };
            let mut s = spec(&dir, &[]);
            s.argv = sh("echo up; exec sleep 30");
            s.grace_seconds = 1;
            let _ = run(&s, &obs).unwrap();
            probe.join().unwrap();
            assert_eq!(seen.lock().unwrap().clone().unwrap(), Vec::<i32>::new(), "job {jobs} inherited a helper fd");
            jobs += 1;
        }
        spawner.join().unwrap();
        assert!(done.load(Ordering::SeqCst));
    }

    #[cfg(unix)]
    #[test]
    fn rw7_the_job_leads_its_own_session_with_dev_null_stdin_one_pipe_and_no_inherited_fds() {
        let dir = scratch("proc");
        // close-on-exec 없는 fd 둘(설정 넘기기 fd 같은 것) — 잡에 닿으면 안 된다
        let leaked = unsafe { libc::open(c"/dev/null".as_ptr(), libc::O_RDONLY) };
        let mut pipe = [0; 2];
        assert_eq!(unsafe { libc::pipe(pipe.as_mut_ptr()) }, 0);
        let obs = Arc::new(Obs::default());
        let seen = Arc::new(Mutex::new(None));
        let probe = {
            let (obs, seen) = (obs.clone(), seen.clone());
            std::thread::spawn(move || {
                let pid = obs.wait_pid();
                let until = Instant::now() + Duration::from_secs(10);
                while !(obs.text().contains("out\n") && obs.text().contains("err\n")) && Instant::now() < until {
                    std::thread::sleep(Duration::from_millis(10));
                }
                let (pgid, sid) = unsafe { (libc::getpgid(pid), libc::getsid(pid)) };
                *seen.lock().unwrap() = Some((pid, pgid, sid, fds_of(pid)));
                obs.cancel.store(true, Ordering::SeqCst);
            })
        };
        let mut s = spec(&dir, &[]);
        s.argv = sh("echo out; echo err >&2; exec sleep 30");
        s.grace_seconds = 1;
        let r = run(&s, &obs).unwrap();
        probe.join().unwrap();
        unsafe {
            libc::close(leaked);
            libc::close(pipe[0]);
            libc::close(pipe[1]);
        }
        assert!(r.cancelled);
        let (pid, pgid, sid, (fds, stdin)) = seen.lock().unwrap().clone().unwrap();
        assert_eq!((pgid, sid), (pid, pid), "the job does not lead a new session and group");
        assert_eq!(fds, Vec::<i32>::new(), "the job inherited fds above 2");
        assert_eq!(stdin, "/dev/null");
        assert_eq!(obs.text(), "out\nerr\n", "stdout and stderr are not one pipe");
    }

    fn set_disposition(sig: libc::c_int, handler: libc::sighandler_t) -> libc::sighandler_t {
        unsafe { libc::signal(sig, handler) }
    }

    /// `rw7_signals_and_the_mask_start_at_their_defaults` 의 몸을 도는 자식 시험 프로세스의 표지
    const SIGNAL_CHILD_ENV: &str = "RCM_TEST_SIGNAL_CHILD";

    #[cfg(unix)]
    #[test]
    fn rw7_signals_and_the_mask_start_at_their_defaults() {
        // 워커가 SIGINT · SIGTERM 을 무시하고 SIGUSR1 을 막은 채(Rust 런타임은 SIGPIPE 를 무시한다)
        // 띄운 잡 — 잡에서는 모두 기본 처분이고 마스크는 비었다. 처분은 프로세스 전체의 것이라 시험
        // 바이너리를 다시 띄워 그 안에서만 바꾼다(P6-1 LOW L4). 같은 프로세스의 다른 시험이 그 창에
        // 띄운 자식은 무시된 SIGTERM 을 물려받는다
        let out = Command::new(std::env::current_exe().unwrap())
            .args(["--exact", "runner::tests::signal_defaults_child_entry", "--ignored", "--test-threads=1"])
            .env(SIGNAL_CHILD_ENV, "1")
            .stdin(Stdio::null())
            .output()
            .unwrap();
        let text = String::from_utf8_lossy(&out.stdout).into_owned() + &String::from_utf8_lossy(&out.stderr);
        assert!(out.status.success() && text.contains("1 passed"), "{text}");
    }

    #[cfg(unix)]
    #[test]
    #[ignore = "runs only as the child of rw7_signals_and_the_mask_start_at_their_defaults"]
    fn signal_defaults_child_entry() {
        if std::env::var(SIGNAL_CHILD_ENV).is_err() {
            return;
        }
        let dir = scratch("sig");
        let old_int = set_disposition(libc::SIGINT, libc::SIG_IGN);
        let old_term = set_disposition(libc::SIGTERM, libc::SIG_IGN);
        let mut block: libc::sigset_t = unsafe { std::mem::zeroed() };
        let mut old_mask: libc::sigset_t = unsafe { std::mem::zeroed() };
        unsafe {
            libc::sigemptyset(&mut block);
            libc::sigaddset(&mut block, libc::SIGUSR1);
            libc::pthread_sigmask(libc::SIG_BLOCK, &block, &mut old_mask);
        }
        let mut got = Vec::new();
        for (name, sig) in [("PIPE", libc::SIGPIPE), ("INT", libc::SIGINT), ("TERM", libc::SIGTERM), ("USR1", libc::SIGUSR1)] {
            let obs = Obs::default();
            let mut s = spec(&dir, &[]);
            s.argv = sh(&format!("kill -{name} $$; echo survived"));
            let r = run(&s, &obs);
            got.push((name, r.map(|r| r.rc).ok().flatten(), obs.text(), sig));
        }
        unsafe {
            libc::pthread_sigmask(libc::SIG_SETMASK, &old_mask, std::ptr::null_mut());
        }
        set_disposition(libc::SIGINT, old_int);
        set_disposition(libc::SIGTERM, old_term);
        for (name, rc, text, sig) in got {
            assert_eq!((rc, text.as_str()), (Some(-sig), ""), "SIG{name} did not start at its default");
        }
    }

    // ── RW8: 종료 규칙 ───────────────────────────────────────────────────────

    #[test]
    fn rw8_exit_rules_match_the_vector() {
        let doc = vector("exit_rules");
        let Some(Value::Array(cases)) = doc.get("cases") else { panic!() };
        assert!(cases.len() >= 10);
        for case in cases {
            let inp = case.get("input").unwrap();
            let flag = |k: &str| inp.get(k) == Some(&Value::Bool(true));
            let mut r = RunResult::at(0.0);
            r.rc = inp.get("rc").and_then(Value::as_strict_int).map(|n| n as i32);
            (r.cancelled, r.timed_out, r.lost) = (flag("cancelled"), flag("timed_out"), flag("lost"));
            let timeout = inp.get("timeout_seconds").and_then(Value::as_strict_int).map(|n| n as u64);
            let stop = inp.get("self_stop_seconds").and_then(Value::as_strict_int).map(|n| n as i64);
            let o = result_outcome(&r, timeout, stop);
            let got = json::object(vec![
                ("outcome", Value::Str(o.outcome.into())),
                ("summary", json::opt_str(o.summary.as_deref())),
                ("summary_code", json::opt_str(o.summary_code)),
                ("summary_args", o.summary_args.map_or(Value::Null, Value::Object)),
            ]);
            assert!(got.same(case.get("expect").unwrap()), "{:?}: {got:?}", case.get("id"));
        }
    }

    #[test]
    fn rw8_error_classes_match_the_vector() {
        let doc = vector("error_class");
        let Some(Value::Array(cases)) = doc.get("cases") else { panic!() };
        for case in cases {
            let name = case.get("input").and_then(|i| i.get("errno")).and_then(Value::as_str).unwrap();
            let errno = match name {
                "ENOENT" => libc::ENOENT,
                "EACCES" => libc::EACCES,
                "EPERM" => libc::EPERM,
                "EISDIR" => libc::EISDIR,
                "ENOTDIR" => libc::ENOTDIR,
                "E2BIG" => libc::E2BIG,
                "EMFILE" => libc::EMFILE,
                "ENOEXEC" => libc::ENOEXEC,
                "ETXTBSY" => libc::ETXTBSY,
                other => panic!("unknown errno {other}"),
            };
            let expect = case.get("expect").unwrap();
            assert_eq!(Some(error_class(Some(errno))), expect.get("class").and_then(Value::as_str), "{name}");
            let e = launch_error(&io::Error::from_raw_os_error(errno), "x");
            assert_eq!(Some(e.code.as_str()), expect.get("launch_code").and_then(Value::as_str), "{name}");
            let args = Value::Object(e.args.iter().map(|(k, v)| (k.clone(), Value::Str(v.clone()))).collect());
            assert!(args.same(expect.get("launch_args").unwrap()), "{name}");
        }
    }

    #[cfg(unix)]
    #[test]
    fn rw8_exit_codes_and_signals_pass_through() {
        let dir = scratch("codes");
        for (script, rc, outcome) in [
            ("exit 0", 0, "succeeded"),
            ("exit 3", 3, "failed"),
            ("kill -9 $$", -9, "failed"),
            ("kill -11 $$", -11, "failed"),
        ] {
            let mut s = spec(&dir, &[]);
            s.argv = sh(script);
            let r = run(&s, &Obs::default()).unwrap();
            assert_eq!(r.rc, Some(rc), "{script}");
            assert_eq!(result_outcome(&r, None, None).outcome, outcome);
            assert_eq!(r.group_gone, None, "a plain job does not say");
        }
    }

    #[cfg(unix)]
    #[test]
    fn rw8_a_timeout_follows_the_wall_clock_and_reaches_the_whole_group() {
        // 벽시계를 손으로 민다: 명령이 SIGTERM 무시를 걸고 손자를 적을 때까지 1000초, 그 뒤 1010초 —
        // 시한 5초를 넘었다
        let dir = scratch("timeout");
        let pidfile = dir.join("grandchild.pid");
        let now = || if std::fs::metadata(&pidfile).is_ok_and(|m| m.len() > 0) { 1010.0 } else { 1000.0 };
        let mut s = spec(&dir, &[]);
        s.argv = sh(&format!("trap '' TERM; sleep 30 & echo $! > {}; wait; wait", pidfile.display()));
        s.timeout_seconds = Some(5);
        s.grace_seconds = 1;
        let began = Instant::now();
        let r = run_job(&s, &Obs::default(), &RunOptions { now: &now, ..RunOptions::default() }).unwrap();
        assert!(r.timed_out && !r.cancelled && !r.lost);
        assert_eq!(r.rc, Some(-9), "SIGTERM is ignored, so SIGKILL after grace");
        assert!(began.elapsed() < Duration::from_secs(6), "{:?}", began.elapsed());
        let grandchild = read_pid(&pidfile);
        assert!(wait_dead(grandchild, 3.0).is_some(), "the grandchild survived the group signal");
        assert_eq!(result_outcome(&r, s.timeout_seconds, None).summary.as_deref(), Some("limit 5s"));
    }

    #[cfg(unix)]
    #[test]
    fn rw8_cancel_and_stop_end_the_job_and_stop_wins() {
        let dir = scratch("flags");
        for (cancel, stop) in [(true, false), (false, true), (true, true)] {
            let obs = Arc::new(Obs::default());
            let setter = {
                let obs = obs.clone();
                std::thread::spawn(move || {
                    obs.wait_pid();
                    obs.cancel.store(cancel, Ordering::SeqCst);
                    obs.stop.store(stop, Ordering::SeqCst);
                })
            };
            let mut s = spec(&dir, &["sleep", "30"]);
            s.grace_seconds = 1;
            let r = run(&s, &obs).unwrap();
            setter.join().unwrap();
            assert_eq!((r.lost, r.cancelled), (stop, cancel && !stop), "{cancel} {stop}");
            assert_eq!(r.rc, Some(-libc::SIGTERM));
            assert!(r.term_sent_at.is_some() && !r.kill_sent);
        }
    }

    #[cfg(unix)]
    /// 세션을 빠져나가 파이프를 쥐는 손자. `RCM_TEST_ESCAPE` 가 `leader` 면 자기를 새 세션으로 다시
    /// 띄우고 pid 를 적은 뒤 SIGTERM 을 무시하며 잔다. `child` 면 잔다
    #[test]
    #[ignore = "runs only as the job of rw8_b_…"]
    fn escaper_entry() {
        match std::env::var("RCM_TEST_ESCAPE").as_deref() {
            Ok("leader") => {
                let mut cmd = Command::new(std::env::current_exe().unwrap());
                cmd.args(["--exact", "runner::tests::escaper_entry", "--ignored", "--test-threads=1"])
                    .env("RCM_TEST_ESCAPE", "child");
                unsafe {
                    cmd.pre_exec(|| {
                        libc::setsid();
                        Ok(())
                    });
                }
                let child = cmd.spawn().unwrap();
                std::fs::write(std::env::var("RCM_TEST_ESCAPE_PID").unwrap(), child.id().to_string()).unwrap();
                set_disposition(libc::SIGTERM, libc::SIG_IGN);
                std::thread::sleep(Duration::from_secs(30));
            }
            Ok("child") => std::thread::sleep(Duration::from_secs(30)),
            Ok("detach") => {
                // RL49: 세션을 빠져나간 자손을 /dev/null 로 남기고 곧바로 끝난다
                let mut cmd = Command::new(std::env::current_exe().unwrap());
                cmd.args(["--exact", "runner::tests::escaper_entry", "--ignored", "--test-threads=1"])
                    .env("RCM_TEST_ESCAPE", "child")
                    .stdin(Stdio::null())
                    .stdout(Stdio::null())
                    .stderr(Stdio::null());
                unsafe {
                    cmd.pre_exec(|| {
                        libc::setsid();
                        Ok(())
                    });
                }
                let child = cmd.spawn().unwrap();
                std::fs::write(std::env::var("RCM_TEST_ESCAPE_PID").unwrap(), child.id().to_string()).unwrap();
            }
            _ => {}
        }
    }

    #[cfg(unix)]
    #[test]
    fn rw6_rl49_a_descendant_that_left_the_session_is_not_seen() {
        // 명령이 `setsid` 로 세션을 빠져나간 자손을 남기고 끝난다. rcm 은 그 자손을 끊지 않는다(지금
        // 할 수 있는 일이 아님을 고정한다). 그룹은 사라져 `group_gone` 은 참이다(m5tb §1.3 · §9)
        let dir = scratch("rl49");
        let pidfile = dir.join("daemon.pid");
        let me = std::env::current_exe().unwrap().to_string_lossy().into_owned();
        let argv = [&me, "--exact", "runner::tests::escaper_entry", "--ignored", "--test-threads=1"];
        let mut s = irreversible(&dir, argv.iter().map(|a| a.to_string()).collect(), 1);
        s.env = vec![
            ("RCM_TEST_ESCAPE".into(), "detach".into()),
            ("RCM_TEST_ESCAPE_PID".into(), pidfile.to_string_lossy().into_owned()),
        ];
        let r = run_job(&s, &Obs::default(), &opts_with_rcmw()).unwrap();
        let daemon = read_pid(&pidfile);
        let still = alive(daemon);
        kill_quietly(daemon);
        assert_eq!((r.rc, r.group_gone), (Some(0), Some(true)));
        assert!(still, "the runner reached a descendant outside the session");
    }

    #[cfg(unix)]
    #[test]
    fn rw8_b_a_grandchild_holding_the_pipe_after_sigkill_does_not_hold_the_runner() {
        let dir = scratch("escape");
        let pidfile = dir.join("escaped.pid");
        let me = std::env::current_exe().unwrap().to_string_lossy().into_owned();
        let mut s = spec(&dir, &[&me, "--exact", "runner::tests::escaper_entry", "--ignored", "--test-threads=1"]);
        s.env = vec![
            ("RCM_TEST_ESCAPE".into(), "leader".into()),
            ("RCM_TEST_ESCAPE_PID".into(), pidfile.to_string_lossy().into_owned()),
        ];
        s.grace_seconds = 1;
        let obs = Arc::new(Obs::default());
        let at = Arc::new(Mutex::new(None));
        let canceller = {
            let (obs, at, pidfile) = (obs.clone(), at.clone(), pidfile.clone());
            std::thread::spawn(move || {
                let escaped = read_pid(&pidfile);
                std::thread::sleep(Duration::from_millis(200)); // SIGTERM 무시가 걸리게
                *at.lock().unwrap() = Some(Instant::now());
                obs.cancel.store(true, Ordering::SeqCst);
                escaped
            })
        };
        let r = run(&s, &obs).unwrap();
        let escaped = canceller.join().unwrap();
        let took = at.lock().unwrap().unwrap().elapsed();
        assert!(alive(escaped), "the escaped grandchild should still hold the pipe");
        kill_quietly(escaped);
        assert!(r.cancelled && r.kill_sent);
        assert_eq!(r.rc, Some(-9));
        assert!(took < Duration::from_secs(1 + 3), "waited for the pipe: {took:?}");
    }

    #[cfg(unix)]
    #[test]
    fn rw8_d_commands_that_cannot_start_say_why_with_a_code() {
        let dir = scratch("nostart");
        let missing = runner_err(run(&spec(&dir, &["/nonexistent/rcm-no-such-tool"]), &Obs::default()));
        assert_eq!((missing.code.as_str(), missing.group_gone), ("launch_executable_missing", Some(true)));
        assert_eq!(
            missing.log,
            "cannot start '/nonexistent/rcm-no-such-tool': FileNotFoundError: No such file or directory"
        );
        let f = dir.join("not-executable");
        std::fs::write(&f, "#!/bin/sh\necho ran\n").unwrap();
        let denied = runner_err(run(&spec(&dir, &[f.to_str().unwrap()]), &Obs::default()));
        assert_eq!(denied.code, "launch_permission_denied");
        let nul = runner_err(run(&spec(&dir, &["echo", "a\0b"]), &Obs::default()));
        assert_eq!((nul.code.as_str(), nul.args.clone(), nul.group_gone), ("launch_failed", vec![("error".into(), "ValueError".into())], Some(true)));
        let empty = runner_err(run(&spec(&dir, &[]), &Obs::default()));
        assert_eq!((empty.code.as_str(), empty.args.clone()), ("launch_failed", vec![("error".into(), "IndexError".into())]));
        // 셔뱅 없는 스크립트 — Python 의 execve 처럼 ENOEXEC(`/bin/sh` 로 물러나지 않는다)
        let bare = dir.join("bare");
        std::fs::write(&bare, "echo ran\n").unwrap();
        std::fs::set_permissions(&bare, std::os::unix::fs::PermissionsExt::from_mode(0o755)).unwrap();
        let noexec = runner_err(run(&spec(&dir, &[bare.to_str().unwrap()]), &Obs::default()));
        assert_eq!((noexec.code.as_str(), noexec.args.clone()), ("launch_failed", vec![("error".into(), "OSError".into())]));
    }

    #[cfg(unix)]
    #[test]
    fn rw8_argv0_is_looked_up_on_the_jobs_path_like_python() {
        // 앞 항목의 실행 권한 없는 같은 이름은 건너뛴다. PATH 가 없으면 /bin:/usr/bin 이다
        let dir = scratch("lookup");
        for (sub, mode) in [("a", 0o644), ("b", 0o755)] {
            std::fs::create_dir_all(dir.join(sub)).unwrap();
            let p = dir.join(sub).join("tool");
            std::fs::write(&p, format!("#!/bin/sh\necho {sub}\n")).unwrap();
            std::fs::set_permissions(&p, std::os::unix::fs::PermissionsExt::from_mode(mode)).unwrap();
        }
        let path = format!("{}:{}", dir.join("a").display(), dir.join("b").display());
        let obs = Obs::default();
        let r = run_job(&spec(&dir, &["tool"]), &obs, &RunOptions { environ: Some(os_pairs(&[("PATH", &path)])), ..RunOptions::default() });
        assert_eq!((r.unwrap().rc, obs.text()), (Some(0), "b\n".to_string()));
        let mut s = spec(&dir, &["sh", "-c", "echo $0"]);
        s.env_passthrough = vec![];
        let obs = Obs::default();
        assert_eq!(run(&s, &obs).unwrap().rc, Some(0), "no PATH falls back to /bin:/usr/bin");
        let missing = runner_err(run_job(&spec(&dir, &["tool"]), &Obs::default(), &RunOptions {
            environ: Some(os_pairs(&[("PATH", "/nonexistent")])),
            ..RunOptions::default()
        }));
        assert_eq!(missing.code, "launch_executable_missing");
    }

    #[test]
    fn rw8_a_flag_raised_while_preparing_starts_no_process() {
        // RL41 (a) requires 없이도 · (c) requires 가 있는 표식 잡도 — 띄우기 직전 확인이 끊는다
        let dir = scratch("prep");
        let ran = dir.join("ran");
        for requires in [vec![], vec!["sh".to_string(), "touch".to_string()]] {
            for irreversible in [false, true] {
                for stop in [true, false] {
                    let obs = Obs::default();
                    let mut s = spec(&dir, &["touch", ran.to_str().unwrap()]);
                    s.irreversible = irreversible;
                    s.requires = requires.clone();
                    let raise = |_: &RunSpec| -> Result<(), RunFailure> {
                        if stop { obs.stop.store(true, Ordering::SeqCst) } else { obs.cancel.store(true, Ordering::SeqCst) }
                        Ok(())
                    };
                    let opts = RunOptions { materialize: Some(&raise), supervisor: Some(PathBuf::from("/bin/sh")), ..RunOptions::default() };
                    let r = run_job(&s, &obs, &opts).unwrap();
                    let case = format!("requires={requires:?} irreversible={irreversible} stop={stop}");
                    assert_eq!((r.lost, r.cancelled), (stop, !stop), "{case}");
                    assert_eq!((r.rc, r.group_gone), (None, Some(true)), "{case}");
                    assert!(obs.pids.lock().unwrap().is_empty() && !ran.exists(), "{case}");
                    if !requires.is_empty() {
                        assert!(!obs.phases.lock().unwrap().contains(&PHASE_EXECUTING.to_string()), "{case}");
                    }
                }
            }
        }
    }

    #[cfg(unix)]
    #[test]
    fn rw8_the_first_check_comes_right_after_the_spawn() {
        // 박자를 20초로 늘린다. 첫 점검이 곧바로가 아니면 멈춤이 그만큼 늦는다
        let dir = scratch("first");
        let obs = Obs::default();
        *obs.on_spawning.lock().unwrap() = Some(Box::new(|o: &Obs| {
            o.stop.store(true, Ordering::SeqCst);
            Ok(())
        }));
        let mut s = spec(&dir, &["sleep", "30"]);
        s.grace_seconds = 1;
        let began = Instant::now();
        let r = run_job(&s, &obs, &RunOptions { poll_seconds: 20.0, ..RunOptions::default() }).unwrap();
        assert!(r.lost && obs.pid().is_some());
        assert!(began.elapsed() < Duration::from_secs(1 + 4), "{:?}", began.elapsed());
    }

    #[cfg(unix)]
    #[test]
    fn rw8_sigkill_follows_the_monotonic_clock_when_the_wall_clock_goes_back() {
        // RL34 (f): SIGTERM 뒤 벽시계가 1시간 뒤로 가도 SIGKILL 은 단조 시계로 grace + 2초 안
        let dir = scratch("mono");
        let obs = Arc::new(Obs::default());
        let after = AtomicU64::new(0);
        let now = || {
            if obs.should_cancel() {
                after.fetch_add(1, Ordering::SeqCst);
            }
            wall() - if after.load(Ordering::SeqCst) >= 2 { 3600.0 } else { 0.0 }
        };
        let canceller = {
            let obs = obs.clone();
            std::thread::spawn(move || {
                obs.wait_pid();
                std::thread::sleep(Duration::from_millis(300));
                obs.cancel.store(true, Ordering::SeqCst);
            })
        };
        let mut s = spec(&dir, &[]);
        s.argv = sh("trap '' TERM; sleep 6");
        s.grace_seconds = 1;
        let began = Instant::now();
        let r = run_job(&s, &*obs, &RunOptions { now: &now, ..RunOptions::default() }).unwrap();
        canceller.join().unwrap();
        assert!(r.cancelled);
        assert_eq!(r.rc, Some(-9));
        assert!(began.elapsed() < Duration::from_secs_f64(0.3 + 1.0 + 2.0 + 1.0), "{:?}", began.elapsed());
    }

    #[cfg(unix)]
    #[test]
    fn rw8_requires_is_checked_in_the_jobs_final_env() {
        let dir = scratch("requires");
        let env = |path: &str| RunOptions { environ: Some(os_pairs(&[("PATH", path)])), ..RunOptions::default() };
        // 없는 도구: 판정 줄을 로그와 관찰자에 남기고 띄우지 않는다
        let mut s = spec(&dir, &["true"]);
        s.requires = vec!["sh".into(), "rcm-missing-tool".into()];
        let obs = Obs::default();
        match run_job(&s, &obs, &env("/bin:/usr/bin")) {
            Err(RunFailure::ToolMissing { tool, public_name }) => assert_eq!((tool.as_str(), public_name.as_str()), ("rcm-missing-tool", "rcm-missing-tool")),
            other => panic!("{other:?}"),
        }
        assert_eq!(obs.text(), "[rcm] required tool rcm-missing-tool: missing\n");
        assert!(std::fs::read_to_string(&s.log_path).unwrap().ends_with("[rcm] required tool rcm-missing-tool: missing\n"));
        assert!(obs.pids.lock().unwrap().is_empty());
        // 있으면 한 줄 · 그리고 띄운다
        s.requires = vec!["sh".into()];
        let obs = Obs::default();
        assert_eq!(run_job(&s, &obs, &env("/bin:/usr/bin")).unwrap().rc, Some(0));
        assert_eq!(obs.text(), "[rcm] required tools: sh ok\n");
        // PATH 의 상대 항목은 워크스페이스 기준이다(이 프로세스의 cwd 가 아니다)
        std::fs::create_dir_all(dir.join("ws/tools")).unwrap();
        let tool = dir.join("ws/tools/gen");
        std::fs::write(&tool, "#!/bin/sh\n").unwrap();
        std::fs::set_permissions(&tool, std::os::unix::fs::PermissionsExt::from_mode(0o755)).unwrap();
        s.requires = vec!["gen".into()];
        let obs = Obs::default();
        assert_eq!(run_job(&s, &obs, &env("tools:/bin:/usr/bin")).unwrap().rc, Some(0), "{}", obs.text());
        // 빈 PATH 는 빈 PATH 다
        s.requires = vec!["sh".into()];
        assert!(matches!(run_job(&s, &Obs::default(), &env("")), Err(RunFailure::ToolMissing { .. })));
    }

    #[cfg(unix)]
    #[test]
    fn rw8_c_a_job_stuck_after_output_without_a_newline_times_out_and_keeps_the_partial_line() {
        // RW8 (c): 개행 없이 찍고 읽기에서 멈춘 잡. 줄이 끝나지 않아도 러너는 점검을 거르지 않는다 —
        // 시한이 지나면 SIGTERM 으로 끝내고, 남은 부분 줄은 `\n` 을 달아 로그와 관찰자에 간다.
        // stdin 은 `/dev/null` 이라(RW7) 막히는 읽기는 FIFO 다. 벽시계는 손으로 민다: 표지 파일이
        // 생기기 전 1000초, 뒤 1010초 — 시한 5초를 넘었다. 표지는 부분 줄을 찍고 1초 뒤에 생긴다
        // (러너가 부분 줄을 받은 뒤에 시한이 지나게 — 변이 `rs-runner-pump-blocks-on-read`)
        use std::os::unix::fs::OpenOptionsExt;
        let dir = scratch("nonewline");
        let fifo = dir.join("in.fifo");
        let ready = dir.join("ready");
        let c = CString::new(fifo.as_os_str().as_bytes()).unwrap();
        assert_eq!(unsafe { libc::mkfifo(c.as_ptr(), 0o600) }, 0, "mkfifo");
        // 시험이 빨개도 끝나도록: 20초 뒤부터 FIFO 를 열고 닫아 읽기를 풀어 준다. 한 번으로는 읽는 쪽이
        // `read` 에 남은 일이 있어(rcm-ci 4661, 변이 실행이 300초 상한까지 멈춤) 읽는 쪽이 없어질
        // 때(ENXIO)까지 되풀이한다
        let unblock = fifo.clone();
        std::thread::spawn(move || {
            std::thread::sleep(Duration::from_secs(20));
            for _ in 0..100 {
                if OpenOptions::new().write(true).custom_flags(libc::O_NONBLOCK).open(&unblock).is_err() {
                    break;
                }
                std::thread::sleep(Duration::from_millis(200));
            }
        });
        let now = || if ready.exists() { 1010.0 } else { 1000.0 };
        let obs = Obs::default();
        let mut s = spec(&dir, &[]);
        s.argv = sh(&format!("printf partial; sleep 1; : > {}; read x < {}", ready.display(), fifo.display()));
        s.timeout_seconds = Some(5);
        s.grace_seconds = 1;
        let r = run_job(&s, &obs, &RunOptions { now: &now, ..RunOptions::default() }).unwrap();
        assert!(r.timed_out && !r.cancelled && !r.lost, "{r:?}");
        assert_eq!(r.rc, Some(-15), "the job did not end on the runner's SIGTERM");
        assert_eq!(obs.out(), b"partial\n");
        assert_eq!(std::fs::read(&s.log_path).unwrap(), b"partial\n");
        assert_eq!(result_outcome(&r, s.timeout_seconds, None).outcome, "timed_out");
        assert_eq!(result_outcome(&r, s.timeout_seconds, None).summary.as_deref(), Some("limit 5s"));
    }

    // ── RW9: 출력 바이트 ──────────────────────────────────────────────────────

    #[cfg(unix)]
    #[test]
    fn rw9_bytes_pass_through_untouched_and_the_last_line_gets_a_newline() {
        let dir = scratch("bytes");
        let obs = Obs::default();
        let mut s = spec(&dir, &[]);
        s.argv = sh(r"printf '\377\000a\rb\nlast'");
        run(&s, &obs).unwrap();
        assert_eq!(obs.out(), b"\xff\x00a\rb\nlast\n");
        assert_eq!(std::fs::read(&s.log_path).unwrap(), b"\xff\x00a\rb\nlast\n");
    }

    #[cfg(unix)]
    #[test]
    fn rw9_a_line_longer_than_max_line_bytes_is_delivered_without_waiting_for_eof() {
        let dir = scratch("long");
        let obs = Obs::default();
        *obs.on_output.lock().unwrap() = Some(Box::new(|o: &Obs, _d: &[u8]| {
            if o.out().len() > MAX_LINE_BYTES {
                o.cancel.store(true, Ordering::SeqCst);
            }
            Ok(())
        }));
        let mut s = spec(&dir, &[]);
        s.argv = sh("head -c 100000 /dev/zero | tr '\\0' x; exec sleep 30");
        s.grace_seconds = 1;
        let began = Instant::now();
        let r = run(&s, &obs).unwrap();
        assert!(r.cancelled, "the long line never came before the end");
        assert!(began.elapsed() < Duration::from_secs(10));
        let out = obs.out();
        let first = out.iter().position(|b| *b == b'\n').unwrap();
        assert!(first > MAX_LINE_BYTES && out[..first].iter().all(|b| *b == b'x'));
    }

    #[cfg(unix)]
    #[test]
    fn rw9_the_mask_runs_before_the_log_and_the_observer() {
        let dir = scratch("mask");
        let obs = Obs::default();
        let mut s = spec(&dir, &[]);
        s.argv = sh("echo token=hunter2; printf 'tail hunter2'");
        s.mask = Some(Arc::new(|b: &[u8]| String::from_utf8_lossy(b).replace("hunter2", "****").into_bytes()));
        run(&s, &obs).unwrap();
        assert_eq!(obs.text(), "token=****\ntail ****\n");
        assert_eq!(std::fs::read_to_string(&s.log_path).unwrap(), "token=****\ntail ****\n");
    }

    // ── RW6: 감독자로 감싸는 러너 쪽 ─────────────────────────────────────────────

    #[cfg(unix)]
    #[test]
    fn rw6_the_supervisor_wraps_only_an_irreversible_job() {
        let dir = scratch("wrap");
        let obs = Obs::default();
        run_job(&irreversible(&dir, sh("echo $PPID"), 10), &obs, &opts_with_rcmw()).unwrap();
        assert_eq!(obs.text().trim().parse::<i32>().ok(), obs.pid(), "the command's parent is not the supervisor");
        let plain = Obs::default();
        run_job(&spec(&dir, &["sh", "-c", "echo $$"]), &plain, &opts_with_rcmw()).unwrap();
        assert_eq!(plain.text().trim().parse::<i32>().ok(), plain.pid());
    }

    #[cfg(unix)]
    #[test]
    fn rw6_d_exit_codes_through_the_supervisor_are_the_commands() {
        let dir = scratch("supcodes");
        for (script, rc) in [("exit 7", 7), ("kill -9 $$", -9), ("exit 125", 125)] {
            let r = run_job(&irreversible(&dir, sh(script), 10), &Obs::default(), &opts_with_rcmw()).unwrap();
            assert_eq!((r.rc, r.group_gone), (Some(rc), Some(true)), "{script}");
        }
    }

    #[cfg(unix)]
    #[test]
    fn rw6_c_commands_that_cannot_start_under_the_supervisor_keep_their_codes() {
        let dir = scratch("supnostart");
        let f = dir.join("not-executable");
        std::fs::write(&f, "#!/bin/sh\necho ran\n").unwrap();
        for (argv, code) in [("/nonexistent/rcm-no-such-tool", "launch_executable_missing"), (f.to_str().unwrap(), "launch_permission_denied")] {
            let plain = runner_err(run_job(&spec(&dir, &[argv]), &Obs::default(), &opts_with_rcmw()));
            let wrapped = runner_err(run_job(&irreversible(&dir, vec![argv.into()], 10), &Obs::default(), &opts_with_rcmw()));
            assert_eq!((plain.code.as_str(), wrapped.code.as_str()), (code, code), "{argv}");
            assert_eq!(wrapped.group_gone, Some(true));
        }
        // argv 의 NUL — 감독자를 띄우기 전이다
        let nul = runner_err(run_job(&irreversible(&dir, vec!["echo".into(), "a\0b".into()], 10), &Obs::default(), &opts_with_rcmw()));
        assert_eq!((nul.code.as_str(), nul.group_gone), ("launch_failed", Some(true)));
    }

    // 감독자 감싸기는 POSIX 만의 길이다(Windows 는 Job Object, F39)
    #[cfg(unix)]
    #[test]
    fn rw6_a_missing_supervisor_is_a_broken_install() {
        let dir = scratch("nosup");
        let opts = RunOptions { supervisor: Some(dir.join("gone")), ..RunOptions::default() };
        let e = runner_err(run_job(&irreversible(&dir, vec!["true".into()], 10), &Obs::default(), &opts));
        assert_eq!((e.code.as_str(), e.args.clone()), ("launch_failed", vec![("error".into(), "SupervisorMissing".into())]));
    }

    #[cfg(unix)]
    #[test]
    fn rw6_b_a_killed_supervisor_is_reaped_by_the_runner() {
        // 감독자만 kill -9(워커는 산 채) — 러너가 리더 끝을 보고 S7 로 남은 그룹을 거둔다
        let dir = scratch("reap");
        let pidfile = dir.join("child.pid");
        let obs = Arc::new(Obs::default());
        let box_ = Arc::new(Mutex::new(None));
        // 감독자는 행위 스레드보다 먼저 짓는다 — 그 빌드(부하 · 다른 시험 프로세스의 잠금)가
        // `read_pid` 의 10초에 들어가면 행위 스레드가 패닉한다(FL3, rcm-ci 잡 4527 · 4566)
        let opts = opts_with_rcmw();
        let killer = {
            let (o, box_, pidfile) = (obs.clone(), box_.clone(), pidfile.clone());
            actor(&obs, move || {
                let child = read_pid(&pidfile);
                kill_quietly(i64::from(o.wait_pid()));
                *box_.lock().unwrap() = Some((child, Instant::now()));
            })
        };
        let r = run_job(&irreversible(&dir, leaves_a_term_ignoring_child(&pidfile), 1), &*obs, &opts).unwrap();
        killer.join().unwrap();
        let (child, leader_end) = box_.lock().unwrap().unwrap();
        let took = leader_end.elapsed();
        let still = alive(child);
        kill_quietly(child);
        assert_eq!((r.rc, r.group_gone), (Some(-9), Some(true)));
        assert!(!still, "the term-ignoring child outlived the reap");
        assert!(took < Duration::from_secs_f64(1.0 + 2.0 + 0.5 + 1.0), "{took:?}");
    }

    #[cfg(unix)]
    #[test]
    fn rw6_b_the_runner_reaps_from_its_first_sigterm_not_from_the_leader_end() {
        // RL51 (c): 취소의 SIGTERM 뒤 grace 를 거의 다 쓰고 리더가 끝났다. SIGKILL 시한은 첫 SIGTERM
        // + grace 다 — 리더 끝 + grace 면 2·grace 가 나온다
        let dir = scratch("reapfirst");
        let pidfile = dir.join("child.pid");
        let grace = 3u64;
        let obs = Arc::new(Obs::default());
        let box_ = Arc::new(Mutex::new(None));
        // 감독자는 행위 스레드보다 먼저 짓는다 — 그 빌드(부하 · 다른 시험 프로세스의 잠금)가
        // `read_pid` 의 10초에 들어가면 행위 스레드가 패닉한다(FL3, rcm-ci 잡 4527 · 4566)
        let opts = opts_with_rcmw();
        let acting = {
            let (o, box_, pidfile) = (obs.clone(), box_.clone(), pidfile.clone());
            actor(&obs, move || {
                let child = read_pid(&pidfile);
                let leader = o.wait_pid();
                o.cancel.store(true, Ordering::SeqCst);
                let term = Instant::now();
                *box_.lock().unwrap() = Some((child, term));
                std::thread::sleep(Duration::from_secs_f64(grace as f64 * 0.8));
                kill_quietly(i64::from(leader));
                let dead = wait_dead(child, 10.0).map(|_| term.elapsed());
                kill_quietly(child);
                dead
            })
        };
        let r = run_job(&irreversible(&dir, leaves_a_term_ignoring_child(&pidfile), grace), &*obs, &opts).unwrap();
        let dead = acting.join().unwrap();
        assert!(r.cancelled && r.group_gone == Some(true));
        let dead = dead.expect("the child never died");
        assert!(dead < Duration::from_secs_f64(grace as f64 + 1.5), "{dead:?}");
    }

    #[cfg(unix)]
    #[test]
    fn rw6_e_a_live_worker_cancel_sweeps_a_term_ignoring_child_from_the_first_sigterm() {
        let dir = scratch("sweep");
        let pidfile = dir.join("child.pid");
        let obs = Arc::new(Obs::default());
        // 감독자는 행위 스레드보다 먼저 짓는다 — 그 빌드(부하 · 다른 시험 프로세스의 잠금)가
        // `read_pid` 의 10초에 들어가면 행위 스레드가 패닉한다(FL3, rcm-ci 잡 4527 · 4566)
        let opts = opts_with_rcmw();
        let acting = {
            let (o, pidfile) = (obs.clone(), pidfile.clone());
            actor(&obs, move || {
                let child = read_pid(&pidfile);
                o.wait_pid();
                let term = Instant::now();
                o.cancel.store(true, Ordering::SeqCst);
                let dead = wait_dead(child, 10.0).map(|_| term.elapsed());
                kill_quietly(child);
                dead
            })
        };
        let r = run_job(&irreversible(&dir, leaves_a_term_ignoring_child(&pidfile), 1), &*obs, &opts).unwrap();
        let dead = acting.join().unwrap().expect("the term-ignoring child outlived the cancel");
        assert!(r.cancelled && r.group_gone == Some(true));
        assert!(dead < Duration::from_secs_f64(1.0 + 0.5 + 1.5), "{dead:?}");
    }

    #[cfg(unix)]
    #[test]
    fn rw6_c_a_supervisor_that_sees_the_wrong_parent_logs_the_marker_and_the_flag_wins() {
        let dir = scratch("wrongparent");
        let ran = dir.join("ran");
        for stop in [true, false] {
            let obs = Obs::default();
            *obs.on_output.lock().unwrap() = Some(Box::new(move |o: &Obs, _d: &[u8]| {
                // 감독자가 표지를 낸 뒤 · 러너의 끝 점검 전에 선 플래그
                if stop { o.stop.store(true, Ordering::SeqCst) } else { o.cancel.store(true, Ordering::SeqCst) }
                Ok(())
            }));
            let opts = RunOptions { parent: Some("1".into()), ..opts_with_rcmw() };
            let r = run_job(&irreversible(&dir, vec!["touch".into(), ran.to_string_lossy().into_owned()], 10), &obs, &opts).unwrap();
            assert!(!ran.exists(), "the command ran");
            let out = obs.out();
            let first = out.split(|b| *b == b'\n').next().unwrap();
            assert_eq!(first, [SUPERVISOR_MARKER, b"parent_gone"].concat());
            assert_eq!((r.lost, r.cancelled), (stop, !stop));
        }
        // 플래그가 없으면 감독자의 미시작이다
        let opts = RunOptions { parent: Some("1".into()), ..opts_with_rcmw() };
        let e = runner_err(run_job(&irreversible(&dir, vec!["touch".into(), ran.to_string_lossy().into_owned()], 10), &Obs::default(), &opts));
        assert_eq!((e.code.as_str(), e.args.clone()), ("launch_failed", vec![("error".into(), "SupervisorNotStarted".into())]));
        assert!(!ran.exists());
    }

    #[cfg(unix)]
    #[test]
    fn rw6_an_observer_failing_right_after_the_spawn_does_not_abandon_the_job() {
        let dir = scratch("spawnedfail");
        let obs = Obs::default();
        *obs.spawned_err.lock().unwrap() = Some("RuntimeError".into());
        let s = irreversible(&dir, sh("echo hi"), 10);
        let r = run_job(&s, &obs, &opts_with_rcmw()).unwrap();
        assert_eq!((r.rc, r.group_gone), (Some(0), Some(true)));
        assert!(obs.text().contains("hi"));
        assert!(std::fs::read_to_string(&s.log_path).unwrap().contains("[rcm] observer: spawned: RuntimeError\n"));
    }

    #[cfg(unix)]
    #[test]
    fn rw6_an_observer_failing_in_the_pump_ends_the_group_and_says_it_is_gone() {
        let dir = scratch("outputfail");
        let obs = Obs::default();
        *obs.on_output.lock().unwrap() = Some(Box::new(|_o: &Obs, _d: &[u8]| Err("BrokenObserver".into())));
        let mut s = spec(&dir, &[]);
        s.argv = sh("echo hi; exec sleep 30");
        s.grace_seconds = 1;
        let began = Instant::now();
        let r = run(&s, &obs);
        let pid = obs.pid().unwrap();
        match r {
            Err(RunFailure::Observer { error, group_gone }) => assert_eq!((error.as_str(), group_gone), ("BrokenObserver", Some(true))),
            other => panic!("{other:?}"),
        }
        assert!(!alive(i64::from(pid)), "the job was left running unwatched");
        assert!(began.elapsed() < Duration::from_secs(1 + 2 + 3));
    }

    #[test]
    fn l7_safe_error_keeps_a_bare_slash_like_python() {
        // P6-1 LOW: Python `_PATH_RE` 는 `/[^\s'"]+` — `/` 뒤에 한 글자 이상이어야 경로다
        for (text, want) in [
            ("a / b", "OSError: a / b"),
            ("ends with /", "OSError: ends with /"),
            ("/", "OSError: /"),
            ("say '/'", "OSError: say '/'"),
            ("x/y z", "OSError: x<path> z"),
            ("//", "OSError: <path>"),
            ("open /tmp/a.txt", "OSError: open <path>"),
        ] {
            assert_eq!(safe_error("OSError", text), want, "{text:?}");
        }
    }

    // ── 쓰지 못하는 잡 로그(M5u PR3 P6-1 P1) ─────────────────────────────────

    #[cfg(unix)]
    /// `log.txt` 자리에 FIFO 를 둔다. 읽는 쪽은 러너가 로그를 연 순간 닫히고 `closed` 표지를 남긴다 —
    /// 그 뒤의 쓰기는 모두 EPIPE 다(Rust 런타임은 SIGPIPE 를 무시한다). 가득 찬 장치와 같은 자리다
    fn unwritable_log(dir: &Path) -> (PathBuf, PathBuf) {
        let fifo = dir.join("log.txt");
        let c = CString::new(fifo.as_os_str().as_bytes()).unwrap();
        assert_eq!(unsafe { libc::mkfifo(c.as_ptr(), 0o600) }, 0);
        let closed = dir.join("closed");
        let (f, done) = (fifo.clone(), closed.clone());
        std::thread::spawn(move || {
            let reader = File::open(&f).unwrap(); // 러너가 쓰려고 열 때까지 막힌다
            drop(reader);
            std::fs::write(&done, "").unwrap();
        });
        (fifo, closed)
    }

    #[cfg(unix)]
    #[test]
    fn p1_a_job_log_that_cannot_be_written_fails_the_job_and_ends_its_group() {
        // P1: 로그 쓰기 실패를 삼키면 디스크가 차도 잡이 succeeded 로 끝난다. Python `_pump` 는
        // `log.write` 의 OSError 로 `_abandon` 한 뒤 올린다(runner.py:608-610 · :500-505)
        let dir = scratch("p1pump");
        let (log, closed) = unwritable_log(&dir);
        let pidfile = dir.join("pid");
        let mut s = spec(&dir, &[]);
        s.log_path = log;
        s.grace_seconds = 1;
        s.timeout_seconds = Some(3); // 고치기 전 코드가 30초를 기다리지 않게
        s.argv = sh(&format!(
            "echo $$ > {}; while [ ! -e {} ]; do sleep 0.05; done; echo after; exec sleep 30",
            pidfile.display(),
            closed.display()
        ));
        let obs = Obs::default();
        let r = run(&s, &obs);
        let pid = read_pid(&pidfile);
        match r {
            Err(RunFailure::Log { error, group_gone }) => {
                assert_eq!((error.raw_os_error(), group_gone), (Some(libc::EPIPE), Some(true)));
            }
            other => panic!("the job went on without its log: {other:?}"),
        }
        assert!(wait_dead(pid, 5.0).is_some(), "the job was left running unwatched");
        // 로그에 못 쓴 조각은 관찰자에게도 가지 않는다(Python 은 `log.write` 가 먼저 터진다)
        assert_eq!(obs.text(), "");
    }

    #[cfg(unix)]
    #[test]
    fn p1_a_requires_line_that_cannot_be_logged_fails_before_the_spawn() {
        // P1: `requires` 판정 줄의 쓰기 실패도 같다(runner.py:436-438) — 띄우지 않는다. shim 규칙의
        // CLT 확인을 끼워 읽는 쪽이 닫힌 뒤에 쓰게 한다
        let dir = scratch("p1requires");
        let (log, closed) = unwritable_log(&dir);
        let bin = dir.join("bin");
        std::fs::create_dir_all(&bin).unwrap();
        std::fs::write(bin.join("t"), "#!/bin/sh\n# libxcselect\n").unwrap();
        std::fs::set_permissions(bin.join("t"), std::os::unix::fs::PermissionsExt::from_mode(0o755)).unwrap();
        let wait = move || {
            let until = Instant::now() + Duration::from_secs(10);
            while !closed.exists() && Instant::now() < until {
                std::thread::sleep(Duration::from_millis(10));
            }
            true
        };
        let shim = tools::Shim { dir: bin.to_string_lossy().into_owned(), platform: "darwin".into(), clt_installed: &wait };
        let ran = dir.join("ran");
        let mut s = spec(&dir, &[]);
        s.log_path = log;
        s.requires = vec!["t".into()];
        s.argv = sh(&format!(": > {}", ran.display()));
        let opts = RunOptions {
            environ: Some(vec![("PATH".into(), bin.clone().into_os_string())]),
            shim: Some(&shim),
            ..RunOptions::default()
        };
        let obs = Obs::default();
        match run_job(&s, &obs, &opts) {
            Err(RunFailure::Log { error, group_gone }) => {
                assert_eq!((error.raw_os_error(), group_gone), (Some(libc::EPIPE), Some(true)));
            }
            other => panic!("the job went on without its log: {other:?}"),
        }
        assert!(!ran.exists() && obs.pid().is_none(), "started a job whose log cannot be written");
        assert_eq!(obs.text(), "");
    }

    #[cfg(unix)]
    #[test]
    fn rw6_a_refused_spawning_starts_nothing() {
        // RL31 (c): 띄우기 직전 기록(`{pgid: null}`)이 실패한 표식 잡은 띄우지 않는다
        let dir = scratch("spawningfail");
        let ran = dir.join("ran");
        let obs = Obs::default();
        *obs.on_spawning.lock().unwrap() = Some(Box::new(|_o: &Obs| {
            Err(SpawnRefused::Other { class: "OSError".into(), message: "No space left on device".into() })
        }));
        let e = runner_err(run_job(&irreversible(&dir, vec!["touch".into(), ran.to_string_lossy().into_owned()], 10), &obs, &opts_with_rcmw()));
        assert_eq!((e.code.as_str(), e.args.clone(), e.group_gone), ("launch_failed", vec![("error".into(), "OSError".into())], Some(true)));
        assert!(!ran.exists() && obs.pid().is_none());
    }
}
