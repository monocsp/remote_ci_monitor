//! git_ref 잡의 자재화(M5u PR5, Python `materialize.prepare_git_ref` · `gitops.py` 의 짝, RW17).
//!
//! 미러(`<data>/mirrors/<repo>`, bare)를 원격과 맞추고 제출 때 확정한 sha 를 워크스페이스에 분리
//! 헤드로 체크아웃한다. ref 가 그 사이 옮겨갔어도 제출 시점의 sha 를 돈다. 미러에 그 커밋이 없으면
//! 강제 push 로 사라진 것이라 `commit_missing` 이다. 같은 data_dir 에 Python 이 만든 미러를 그대로
//! 이어 쓴다(같은 경로 · 같은 bare 꼴 · `gc.auto 0`).
//!
//! Python 과 같은 규칙:
//!
//! - 모든 호출은 argv, 셸 없음, 인자 앞에 `--`. `GIT_TERMINAL_PROMPT=0` · `LC_ALL=C`, 자격 관련 env
//!   (`PATH` `HOME` `SSH_AUTH_SOCK` `GIT_SSH_COMMAND` `XDG_CONFIG_HOME` `TMPDIR`)만 넘긴다.
//! - `[[repos]]` 의 `token_file` 이 있으면 그 저장소의 호출만 그 파일로 자격을 받는다. 명령줄
//!   수준 설정(`GIT_CONFIG_*`)으로 헬퍼 목록을 비운 뒤 파일을 읽는 헬퍼 하나만 둔다. 토큰 값은
//!   rcmw 가 읽지 않는다 — env · argv 에는 경로만 있고 값은 git 이 헬퍼를 부를 때 파일에서 나온다.
//! - git 은 자기 세션 · 그룹의 리더로 돈다. 시한을 넘기면 그룹째 SIGKILL 한다(`git-remote-https` ·
//!   자격 헬퍼 같은 손자 0).
//! - 실패의 공개 요약은 구조(`kind` · `op` · `code` · `seconds` · `error`)만 싣는다. git 의 stderr
//!   (URL · 경로가 섞인다)는 보호된 잡 로그로만 간다.
//! - CLT 가 없는 Mac 의 `/usr/bin/git` shim 은 띄우지 않고 「없음」이다(설치 대화상자가 뜬다).
//! - 같은 미러를 두 레인이 동시에 fetch 하지 않게 프로세스 안에서 미러별로 직렬화한다.

use std::collections::HashMap;
#[cfg(unix)]
use std::ffi::CString;
use std::io::Read;
#[cfg(unix)]
use std::os::unix::ffi::OsStrExt;
#[cfg(unix)]
use std::os::unix::process::CommandExt;
use std::path::{Path, PathBuf};
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex, OnceLock};
use std::time::{Duration, Instant};

use crate::outbox::json::Value;
use crate::sender::lock;
use crate::tools::{self, Shim};

/// git 의 stderr 가운데 잡 로그에 옮기는 마지막 줄 수
pub const STDERR_TAIL_LINES: usize = 20;
/// 미러 안 읽기 전용 질의의 시한(Python `has_commit` 의 30초)
pub const QUERY_TIMEOUT: Duration = Duration::from_secs(30);
/// Windows 에서 더 넘기는 이름 — git 이 홈 · 임시 폴더 · 셸 · 실행 파일 확장자를 찾는다
#[cfg(windows)]
const WINDOWS_PASSTHROUGH_ENV: [&str; 9] =
    ["SystemRoot", "USERPROFILE", "HOMEDRIVE", "HOMEPATH", "APPDATA", "LOCALAPPDATA", "TEMP", "TMP", "PATHEXT"];
const PASSTHROUGH_ENV: [&str; 6] = ["PATH", "HOME", "SSH_AUTH_SOCK", "GIT_SSH_COMMAND", "XDG_CONFIG_HOME", "TMPDIR"];
const FULL_REFSPECS: [&str; 2] = ["+refs/heads/*:refs/heads/*", "+refs/tags/*:refs/tags/*"];

/// git 호출 실패(Python `GitError` · `GitTimeout`). 문장에는 URL · 경로 · stderr 가 없다
#[derive(Debug, Clone, PartialEq)]
pub struct GitError {
    pub message: String,
    pub stderr: String,
    pub kind: &'static str,
    pub op: String,
    pub code: Option<i32>,
    pub seconds: Option<i64>,
    pub error: String,
    pub timeout: bool,
}

impl GitError {
    fn new(message: impl Into<String>, kind: &'static str, op: &str) -> GitError {
        GitError {
            message: message.into(),
            stderr: String::new(),
            kind,
            op: op.to_string(),
            code: None,
            seconds: None,
            error: String::new(),
            timeout: false,
        }
    }

    /// `outcome.summary("git_failed", …)` 에 넣을 인자
    pub fn outcome_args(&self) -> Vec<(String, Value)> {
        let mut args = vec![("kind".to_string(), Value::Str(self.kind.into()))];
        if !self.op.is_empty() {
            args.push(("op".into(), Value::Str(self.op.clone())));
        }
        if let Some(c) = self.code {
            args.push(("code".into(), Value::Int(i128::from(c))));
        }
        if let Some(s) = self.seconds {
            args.push(("seconds".into(), Value::Int(i128::from(s))));
        }
        if !self.error.is_empty() {
            args.push(("error".into(), Value::Str(self.error.clone())));
        }
        args
    }
}

/// 자재화가 실패한 까닭 — 코드 · 공개 인자 · 보호된 잡 로그로만 가는 원문
#[derive(Debug, Clone, PartialEq)]
pub struct Failure {
    pub code: &'static str,
    pub args: Vec<(String, Value)>,
    pub log: String,
}

/// Python `gitops._fmt_seconds` · `outcome._dur`
pub fn fmt_seconds(seconds: f64) -> String {
    let s = seconds as i64;
    if s >= 3600 && s % 3600 == 0 {
        return format!("{}h", s / 3600);
    }
    if s >= 60 && s % 60 == 0 {
        return format!("{}m", s / 60);
    }
    format!("{s}s")
}

/// 40 자리 hex 인가(대소문자 무관)
pub fn is_full_sha(s: &str) -> bool {
    s.len() == 40 && s.bytes().all(|b| b.is_ascii_hexdigit())
}

/// 표시용 앞 7자
pub fn short_sha(sha: &str) -> String {
    sha.chars().take(7).collect()
}

/// Python `shlex.quote`
pub fn shell_quote(s: &str) -> String {
    if s.is_empty() {
        return "''".into();
    }
    let safe = s.bytes().all(|b| b.is_ascii_alphanumeric() || b"@%+=:,./-_".contains(&b));
    if safe {
        return s.to_string();
    }
    format!("'{}'", s.replace('\'', "'\"'\"'"))
}

/// 토큰 파일을 읽어 git 자격 프로토콜로 내주는 헬퍼. `get` 외(store · erase)엔 아무것도 안 한다
pub fn credential_helper(token_file: &Path) -> String {
    let path = shell_quote(&token_file.to_string_lossy());
    format!(
        "!f() {{ test \"$1\" = get || exit 0; echo username=x-access-token; printf \"password=%s\\n\" \"$(cat {path})\"; }}; f"
    )
}

/// git 자식 프로세스 env(Python `git_env`) — `base` 는 워커 프로세스의 env
pub fn git_env(base: &[(String, String)], credential: Option<&Path>) -> Vec<(String, String)> {
    let same = |a: &str, b: &str| if cfg!(windows) { a.eq_ignore_ascii_case(b) } else { a == b };
    let mut env: Vec<(String, String)> =
        PASSTHROUGH_ENV.iter().filter_map(|k| base.iter().find(|(n, _)| same(n, k)).map(|(_, v)| ((*k).to_string(), v.clone()))).collect();
    // Windows 의 git 은 이것들이 없으면 홈 · 임시 폴더 · 셸을 못 찾는다
    #[cfg(windows)]
    for k in WINDOWS_PASSTHROUGH_ENV {
        if let Some((_, v)) = base.iter().find(|(n, _)| same(n, k)) {
            env.push((k.to_string(), v.clone()));
        }
    }
    env.push(("GIT_TERMINAL_PROMPT".into(), "0".into())); // mutcheck: rs-git-may-prompt
    env.push(("LC_ALL".into(), "C".into()));
    if let Some(c) = credential {
        env.push(("GIT_CONFIG_COUNT".into(), "2".into()));
        env.push(("GIT_CONFIG_KEY_0".into(), "credential.helper".into()));
        env.push(("GIT_CONFIG_VALUE_0".into(), String::new()));
        env.push(("GIT_CONFIG_KEY_1".into(), "credential.helper".into()));
        env.push(("GIT_CONFIG_VALUE_1".into(), credential_helper(c)));
    }
    env
}

fn env_path(env: &[(String, String)]) -> &str {
    env.iter().find(|(k, _)| k == "PATH").map(|(_, v)| v.as_str()).unwrap_or("")
}

/// `env` 의 PATH 가 부를 git 이 CLT 없는 Mac 의 shim 인가 — 실행하면 설치 대화상자가 뜬다
pub fn git_blocked(env: &[(String, String)], shim: &Shim<'_>) -> bool {
    let path = env_path(env);
    tools::which("git", path).is_some() && tools::find_tool("git", path, shim).is_none()
}

/// git 한 번의 결과
pub struct Ran {
    pub code: i32,
    pub stdout: String,
    pub stderr: String,
}

enum Spawned {
    Done(Ran),
    TimedOut,
    Missing,
    Failed(std::io::Error),
}

/// Windows 의 git 실행 — `git` 은 잡 env 의 `PATH` · `PATHEXT` 로 찾고, 새 Job Object 안에서 돌린다. 시한을
/// 넘기면 Job 째 끝낸다(ssh · 자격 헬퍼 같은 손자까지, Python `_run_process`)
#[cfg(windows)]
fn spawn_git(argv: &[String], env: &[(String, String)], cwd: Option<&Path>, timeout: Duration) -> Spawned {
    let var = |name: &str| env.iter().find(|(k, _)| k.eq_ignore_ascii_case(name)).map(|(_, v)| v.clone());
    let path = var("PATH");
    let pathext = var("PATHEXT");
    let here = cwd.map(Path::to_path_buf).or_else(|| std::env::current_dir().ok()).unwrap_or_default();
    let found = crate::runner::windows_candidates("git", path.as_deref(), pathext.as_deref(), &here)
        .into_iter()
        .find(|c| c.is_file());
    let Some(exe) = found else { return Spawned::Missing };
    let mut cmd = Command::new(exe);
    cmd.args(argv).env_clear().stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
    for (k, v) in env {
        cmd.env(k, v);
    }
    if let Some(d) = cwd {
        cmd.current_dir(d);
    }
    let mut child = match crate::runner::serialized(|| crate::os::spawn_tracked(&mut cmd)) {
        Ok(c) => c,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Spawned::Missing,
        Err(e) => return Spawned::Failed(e),
    };
    let pid = child.id();
    // 이 함수를 떠날 때 트리를 놓는다 — 남은 프로세스는 Job 이 닫히며 끝난다
    struct Forget(u32);
    impl Drop for Forget {
        fn drop(&mut self) {
            crate::os::forget_tree(self.0);
        }
    }
    let _tree = Forget(pid);
    let end_tree = |child: &mut std::process::Child| {
        if !crate::os::terminate_tree(pid) {
            let _ = child.kill();
        }
    };
    let read = |mut r: Box<dyn Read + Send>| {
        std::thread::spawn(move || {
            let mut buf = Vec::new();
            let _ = r.read_to_end(&mut buf);
            String::from_utf8_lossy(&buf).into_owned()
        })
    };
    let out = child.stdout.take().map(|s| read(Box::new(s)));
    let err = child.stderr.take().map(|s| read(Box::new(s)));
    let until = Instant::now() + timeout;
    let status = loop {
        match child.try_wait() {
            Ok(Some(s)) => break s,
            Ok(None) if Instant::now() < until => std::thread::sleep(Duration::from_millis(10)),
            _ => {
                end_tree(&mut child);
                let _ = child.wait();
                return Spawned::TimedOut;
            }
        }
    };
    // Job 의 손자가 파이프를 쥐고 남을 수 있다 — 시한까지만 기다린다(Python `communicate`)
    let joined = |h: Option<std::thread::JoinHandle<String>>| -> Option<String> {
        let h = h?;
        while !h.is_finished() {
            if Instant::now() >= until {
                crate::os::terminate_tree(pid);
                return None;
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        h.join().ok()
    };
    let stdout = joined(out);
    let stderr = joined(err);
    match (stdout, stderr) {
        (Some(stdout), Some(stderr)) => Spawned::Done(Ran { code: status.code().unwrap_or(-1), stdout, stderr }),
        _ => Spawned::TimedOut,
    }
}

/// git 을 자기 세션 · 그룹의 리더로 돌린다. 시한을 넘기면 그룹째 SIGKILL(Python `_run_process`)
#[cfg(unix)]
fn spawn_git(argv: &[String], env: &[(String, String)], cwd: Option<&Path>, timeout: Duration) -> Spawned {
    let Some(exe) = tools::which("git", env_path(env)) else { return Spawned::Missing };
    let mut cmd = Command::new(exe);
    cmd.args(argv).env_clear().stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
    for (k, v) in env {
        cmd.env(k, v);
    }
    if let Some(d) = cwd {
        cmd.current_dir(d);
    }
    // SAFETY: setsid 는 fork 된 자식에서 부를 수 있다
    unsafe {
        cmd.pre_exec(|| {
            libc::setsid();
            Ok(())
        });
    }
    let mut child = match cmd.spawn() {
        Ok(c) => c,
        Err(e) if e.kind() == std::io::ErrorKind::NotFound => return Spawned::Missing,
        Err(e) => return Spawned::Failed(e),
    };
    let read = |mut r: Box<dyn Read + Send>| {
        std::thread::spawn(move || {
            let mut buf = Vec::new();
            let _ = r.read_to_end(&mut buf);
            String::from_utf8_lossy(&buf).into_owned()
        })
    };
    let out = child.stdout.take().map(|s| read(Box::new(s)));
    let err = child.stderr.take().map(|s| read(Box::new(s)));
    let until = Instant::now() + timeout;
    let pid = child.id() as i32;
    let status = loop {
        match child.try_wait() {
            Ok(Some(s)) => break s,
            Ok(None) if Instant::now() < until => std::thread::sleep(Duration::from_millis(10)),
            _ => {
                // 직접 자식만 죽이면 ssh · 자격 헬퍼 · fetch-pack 같은 손자가 멈춘 원격을 붙들고 남는다
                // SAFETY: git 은 세션 리더라 pid = pgid 다
                if unsafe { libc::killpg(pid, libc::SIGKILL) } != 0 { // mutcheck: rs-git-timeout-leaves-the-group
                    let _ = child.kill();
                }
                let _ = child.wait();
                return Spawned::TimedOut;
            }
        }
    };
    // 그룹의 손자가 파이프를 쥐고 남을 수 있다 — 시한까지만 기다린다(Python `communicate`)
    let joined = |h: Option<std::thread::JoinHandle<String>>| -> Option<String> {
        let h = h?;
        while !h.is_finished() {
            if Instant::now() >= until {
                // SAFETY: 위와 같다
                unsafe { libc::killpg(pid, libc::SIGKILL) };
                return None;
            }
            std::thread::sleep(Duration::from_millis(10));
        }
        h.join().ok()
    };
    let stdout = joined(out);
    let stderr = joined(err);
    match (stdout, stderr) {
        (Some(stdout), Some(stderr)) => Spawned::Done(Ran { code: status.code().unwrap_or(-1), stdout, stderr }),
        _ => Spawned::TimedOut,
    }
}

#[cfg(windows)]
fn readable(path: &Path) -> bool {
    std::fs::File::open(path).is_ok()
}

#[cfg(unix)]
fn readable(path: &Path) -> bool {
    CString::new(path.as_os_str().as_bytes())
        // SAFETY: NUL 로 끝나는 경로
        .map(|c| unsafe { libc::access(c.as_ptr(), libc::R_OK) } == 0)
        .unwrap_or(false)
}

/// git 한 번(Python `_run_git`). `log` 가 있으면 stderr 의 마지막 20줄을 `[git] …` 로 남긴다
#[allow(clippy::too_many_arguments)]
pub fn run_git(
    argv: &[String],
    what: &str,
    timeout: Duration,
    cwd: Option<&Path>,
    log: Option<&dyn Fn(&str)>,
    credential: Option<&Path>,
    base: &[(String, String)],
    shim: &Shim<'_>,
) -> Result<Ran, GitError> {
    if let Some(c) = credential {
        if !readable(c) {
            // 무엇이 빠졌는지 먼저 말한다. 문장에 경로는 없다(잡 요약은 토큰 없이 읽힌다) — 경로는 로그로만
            if let Some(log) = log {
                log(&format!("[git] credential file is not readable: {}", c.display()));
            }
            return Err(GitError::new("the credential file for this repository is not readable", "no_credential", what));
        }
    }
    let env = git_env(base, credential);
    if git_blocked(&env, shim) { // mutcheck: rs-git-shim-runs
        return Err(GitError::new("git is not installed on the build machine (needs Command Line Tools)", "no_git", what));
    }
    let ran = match spawn_git(argv, &env, cwd, timeout) {
        Spawned::Done(r) => r,
        Spawned::TimedOut => {
            let mut e = GitError::new(format!("{what} timed out after {}", fmt_seconds(timeout.as_secs_f64())), "timeout", what);
            e.seconds = Some(timeout.as_secs() as i64);
            e.timeout = true;
            return Err(e);
        }
        Spawned::Missing => return Err(GitError::new("git is not installed on the build machine", "no_git", what)),
        Spawned::Failed(err) => {
            let class = crate::runner::error_class(err.raw_os_error());
            let mut e = GitError::new(format!("{what} could not start git: {class}"), "spawn", what);
            e.error = class.to_string();
            return Err(e);
        }
    };
    if let Some(log) = log {
        let trimmed = ran.stderr.trim();
        if !trimmed.is_empty() {
            let lines: Vec<&str> = trimmed.lines().collect();
            for line in &lines[lines.len().saturating_sub(STDERR_TAIL_LINES)..] {
                log(&format!("[git] {line}"));
            }
        }
    }
    if ran.code != 0 {
        let where_ = if log.is_some() { " — see the job log" } else { "" };
        let mut e = GitError::new(format!("{what} failed (exit {}){where_}", ran.code), "exit", what);
        e.code = Some(ran.code);
        e.stderr = ran.stderr;
        return Err(e);
    }
    Ok(ran)
}

/// 미러별 잠금 — 키는 미러가 생기기 전후로 같은 절대 경로다
fn mirror_lock(mirror: &Path) -> Arc<Mutex<()>> {
    static LOCKS: OnceLock<Mutex<HashMap<PathBuf, Arc<Mutex<()>>>>> = OnceLock::new();
    let key = if mirror.is_absolute() {
        mirror.to_path_buf()
    } else {
        std::env::current_dir().map(|d| d.join(mirror)).unwrap_or_else(|_| mirror.to_path_buf())
    };
    let mut map = lock(LOCKS.get_or_init(|| Mutex::new(HashMap::new())));
    map.entry(key).or_insert_with(|| Arc::new(Mutex::new(()))).clone()
}

fn s(v: &str) -> String {
    v.to_string()
}

/// 미러 하나의 git 호출 묶음
pub struct Git<'a> {
    pub base: &'a [(String, String)],
    pub shim: &'a Shim<'a>,
    pub timeout: Duration,
    pub log: &'a dyn Fn(&str),
}

impl Git<'_> {
    fn run(&self, argv: Vec<String>, what: &str, cwd: Option<&Path>, log: bool, credential: Option<&Path>) -> Result<Ran, GitError> {
        let l: Option<&dyn Fn(&str)> = if log { Some(self.log) } else { None };
        run_git(&argv, what, self.timeout, cwd, l, credential, self.base, self.shim)
    }

    /// 미러에 그 커밋이 있는가(Python `has_commit`)
    pub fn has_commit(&self, mirror: &Path, sha: &str) -> bool {
        let env = git_env(self.base, None);
        if !is_full_sha(sha) || !mirror.join("HEAD").is_file() || git_blocked(&env, self.shim) {
            return false;
        }
        let argv = vec![s("--git-dir"), mirror.to_string_lossy().into_owned(), s("cat-file"), s("-e"), format!("{}^{{commit}}", sha.to_lowercase())];
        matches!(spawn_git(&argv, &env, None, QUERY_TIMEOUT), Spawned::Done(Ran { code: 0, .. }))
    }

    /// 미러(bare)가 없으면 만든다. 있으면 그대로. 자동 gc 는 끈다(공유 객체를 지우지 않게)
    pub fn ensure_mirror(&self, mirror: &Path) -> Result<(), GitError> {
        let l = mirror_lock(mirror);
        let _g = lock(&l);
        if mirror.join("HEAD").is_file() {
            return Ok(());
        }
        if let Some(parent) = mirror.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        let m = mirror.to_string_lossy().into_owned();
        self.run(vec![s("init"), s("--bare"), s("-q"), s("--"), m.clone()], "git init", None, true, None)?;
        self.run(vec![s("--git-dir"), m, s("config"), s("gc.auto"), s("0")], "git config", None, true, None)?;
        Ok(())
    }

    fn fetch(&self, mirror: &Path, url: &str, refspecs: &[String], prune: bool, log: bool, credential: Option<&Path>) -> Result<(), GitError> {
        // `-q` 없이: 어떤 ref 가 어떻게 움직였는지(forced update 포함)가 잡 로그에 남아야 한다
        let mut argv = vec![s("--git-dir"), mirror.to_string_lossy().into_owned(), s("fetch"), s("--no-recurse-submodules")];
        argv.push(if prune { s("--prune") } else { s("--no-tags") });
        argv.push(s("--"));
        argv.push(s(url));
        argv.extend(refspecs.iter().cloned());
        self.run(argv, "git fetch", None, log, credential).map(|_| ())
    }

    /// ref 하나만 먼저 받고, 그것으로 `want_sha` 가 안 오면 미러 전체(heads · tags)를 맞춘다
    pub fn fetch_ref(&self, mirror: &Path, url: &str, r: &str, want_sha: Option<&str>, credential: Option<&Path>) -> Result<(), GitError> {
        let l = mirror_lock(mirror);
        let _g = lock(&l);
        if !is_full_sha(r) {
            let candidates: Vec<String> = if r.starts_with("refs/") {
                vec![format!("+{r}:{r}")]
            } else {
                vec![format!("+refs/heads/{r}:refs/heads/{r}"), format!("+refs/tags/{r}:refs/tags/{r}")]
            };
            for spec in candidates {
                // 후보가 원격에 없을 때의 「couldn't find remote ref」 는 정상 — 로그 생략
                match self.fetch(mirror, url, std::slice::from_ref(&spec), false, false, credential) {
                    Err(e) if e.timeout => return Err(e), // 멈춘 원격을 후보마다 다시 기다리지 않는다
                    Err(_) => continue,
                    Ok(()) => {}
                }
                let fetched = spec.split(':').next().unwrap_or("").trim_start_matches('+');
                (self.log)(&format!("[rcm] fetched {fetched}")); // mutcheck: rs-git-fetched-line-names-the-url
                if want_sha.is_none_or(|sha| self.has_commit(mirror, sha)) {
                    return Ok(());
                }
            }
        }
        let full: Vec<String> = FULL_REFSPECS.iter().map(|x| s(x)).collect();
        self.fetch(mirror, url, &full, true, true, credential)
    }

    /// 미러에서 로컬 clone(객체는 하드링크)을 만들고 sha 를 분리 헤드로 체크아웃한다
    pub fn checkout(&self, mirror: &Path, workspace: &Path, sha: &str) -> Result<(), GitError> {
        if !is_full_sha(sha) {
            return Err(GitError::new("checkout needs a full commit sha", "exit", ""));
        }
        if !self.has_commit(mirror, sha) {
            return Err(GitError::new(format!("commit {} is not in the mirror", short_sha(sha)), "exit", ""));
        }
        if let Some(parent) = workspace.parent() {
            let _ = std::fs::create_dir_all(parent);
        }
        let argv = vec![s("clone"), s("-q"), s("--no-checkout"), s("--"), mirror.to_string_lossy().into_owned(), workspace.to_string_lossy().into_owned()];
        self.run(argv, "git clone", None, true, None)?;
        self.run(vec![s("checkout"), s("-q"), s("--detach"), sha.to_lowercase()], "git checkout", Some(workspace), true, None)?;
        Ok(())
    }
}

/// `~` · `~user` 를 푼 경로(Python `Path.expanduser`) — `token_file` 은 쓴 대로 넘어온다
pub fn expand_user(raw: &str, home: Option<&str>) -> PathBuf {
    let Some(rest) = raw.strip_prefix('~') else { return PathBuf::from(raw) };
    let (user, tail) = match rest.find('/') {
        Some(i) => (&rest[..i], &rest[i..]),
        None => (rest, ""),
    };
    let base = if user.is_empty() {
        home.map(str::to_string).or_else(|| user_home(None))
    } else {
        user_home(Some(user))
    };
    match base {
        Some(b) => {
            let b = if b.len() > 1 { b.trim_end_matches('/').to_string() } else { b };
            PathBuf::from(format!("{b}{tail}"))
        }
        None => PathBuf::from(raw),
    }
}

fn user_home(user: Option<&str>) -> Option<String> {
    crate::os::user_home(user)
}

/// git_ref 잡 하나의 입력
pub struct Job<'a> {
    pub sha: Option<&'a str>,
    pub r: Option<&'a str>,
    pub repo_name: &'a str,
    pub repo_url: &'a str,
    pub credential: Option<PathBuf>,
    pub mirror: PathBuf,
}

/// Python `_check_windows_commit` — 커밋의 이름을 tar 풀기와 같은 규칙으로 본다. git 은 접으면 같은 두 이름을
/// 한 파일로 두고 0 으로 끝난다. 첫 문제의 (멤버, 로그), 없으면 `None`. 같은 조각은 한 번만 본다
pub fn check_windows_commit(names: &[String]) -> Option<(String, String)> {
    use std::collections::HashSet;
    let parts: HashSet<&str> = names.iter().flat_map(|n| n.split('/')).collect();
    let bad: HashSet<&str> = parts.into_iter().filter(|p| crate::tar::win_name_problem(p).is_some() || p.contains('\u{fffd}')).collect();
    if !bad.is_empty() {
        for name in names {
            if name.split('/').any(|p| bad.contains(p)) {
                let why = crate::tar::win_path_problem(name).unwrap_or("the name is not UTF-8");
                return Some((name.clone(), format!("WindowsPathError: '{name}': {why}")));
            }
        }
    }
    let (a, b) = crate::tar::win_first_collision(names)?; // mutcheck: rs-win-commit-collision-unchecked
    let (a, b) = (a.trim_end_matches('/').to_string(), b.trim_end_matches('/').to_string());
    Some((a.clone(), format!("WindowsPathError: '{a}': the same name as '{b}' on Windows")))
}

/// `git ls-tree -z` · `ls-files -z` 의 NUL 로 가른 이름들
pub fn parse_names(out: &str) -> Vec<String> {
    out.split('\0').filter(|n| !n.is_empty()).map(str::to_string).collect()
}

/// 거절 하나 — Python `_rejected(WindowsPathError)` 와 같은 값(`snapshot_rejected` · `unreadable` · 멤버)
#[cfg(windows)]
fn windows_rejection(member: String, log: String) -> Failure {
    Failure {
        code: "snapshot_rejected",
        args: vec![("kind".into(), Value::Str("unreadable".into())), ("member".into(), Value::Str(member))],
        log,
    }
}

/// 워크스페이스를 지운다. Windows 는 git 의 객체 파일이 읽기 전용이라 `remove_dir_all` 이 멈춘다
fn clear_workspace(path: &Path) {
    #[cfg(windows)]
    let _ = crate::tar::remove_tree_windows(path);
    #[cfg(not(windows))]
    let _ = std::fs::remove_dir_all(path);
}

/// 미러를 원격과 맞추고 제출 때 확정한 sha 를 워크스페이스에 체크아웃한다(Python `prepare_git_ref`).
/// `log` 는 그 잡의 로그 파일로 간다
pub fn prepare_git_ref(job: &Job<'_>, workspace: &Path, g: &Git<'_>) -> Result<(), Failure> {
    let sha = job.sha.unwrap_or("");
    let r = job.r.unwrap_or("");
    if !is_full_sha(sha) {
        return Err(Failure {
            code: "workspace_failed",
            args: vec![("error".into(), Value::Str("NoCommitSha".into()))],
            log: String::new(),
        });
    }
    if workspace.exists() {
        clear_workspace(workspace);
    }
    let shown = if r.is_empty() { short_sha(sha) } else { r.to_string() };
    (g.log)(&format!("[rcm] fetching {shown} from {}", job.repo_name));
    let cred = job.credential.as_deref();
    let steps = (|| -> Result<Option<Failure>, GitError> {
        g.ensure_mirror(&job.mirror)?;
        if !(is_full_sha(r) && g.has_commit(&job.mirror, sha)) { // mutcheck: rs-git-full-sha-ref-fetched-again
            g.fetch_ref(&job.mirror, job.repo_url, r, Some(sha), cred)?;
        }
        if !g.has_commit(&job.mirror, sha) { // mutcheck: rs-git-missing-commit-checked-out
            return Ok(Some(Failure {
                code: "commit_missing",
                args: vec![("sha".into(), Value::Str(short_sha(sha)))],
                log: String::new(),
            }));
        }
        #[cfg(windows)]
        {
            // 풀기 전에 이름을 본다(접히는 짝 · 예약 이름 · 못 쓰는 글자). git 은 이것들을 조용히 잃고 0 으로 끝난다
            let argv = vec![s("--git-dir"), job.mirror.to_string_lossy().into_owned(), s("ls-tree"), s("-r"), s("-z"), s("--name-only"), sha.to_lowercase()];
            let listed = g.run(argv, "git ls-tree", None, true, None)?;
            if let Some((member, log)) = check_windows_commit(&parse_names(&listed.stdout)) {
                return Ok(Some(windows_rejection(member, log)));
            }
        }
        g.checkout(&job.mirror, workspace, sha)?;
        #[cfg(windows)]
        {
            // 만들지 못한 파일이 있어도(너무 긴 경로 · 권한이 없는 링크) git 은 0 으로 끝난다
            let gone = g.run(vec![s("ls-files"), s("--deleted"), s("-z")], "git ls-files", Some(workspace), true, None)?;
            if let Some(first) = parse_names(&gone.stdout).into_iter().next() {
                clear_workspace(workspace);
                let log = format!("WindowsPathError: '{first}': git could not create it");
                return Ok(Some(windows_rejection(first, log)));
            }
        }
        Ok(None)
    })();
    match steps {
        Ok(None) => {
            (g.log)(&format!("[rcm] checked out {}", short_sha(sha)));
            Ok(())
        }
        Ok(Some(f)) => Err(f),
        Err(e) => {
            clear_workspace(workspace);
            // git 의 stderr 에는 URL · 자격 · 경로가 들어간다 — 구조만 요약으로, 원문은 잡 로그로
            let log = format!("{}\n{}", e.message, e.stderr).trim().to_string();
            Err(Failure { code: "git_failed", args: e.outcome_args(), log })
        }
    }
}

#[cfg(test)]
#[cfg_attr(windows, allow(dead_code))] // POSIX 만의 시험이 쓰는 도우미가 Windows 에서는 안 쓰인다
pub(crate) mod tests {
    // `#[cfg(unix)]` 가 붙은 시험 · 도우미는 POSIX 도구(sh · 신호 · 모드 · 심볼릭 링크)에 기댄다. 그 시험이
    // 지키는 규칙의 Windows 짝은 `#[cfg(windows)]` 시험이 따로 지킨다. 나머지는 두 OS 에서 같이 돈다
    use super::*;

    pub(crate) fn tmp(tag: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("rcmw-git-{tag}-{}-{}", std::process::id(), crate::client::session_id()));
        std::fs::create_dir_all(&d).unwrap();
        d
    }

    pub(crate) fn base_env() -> Vec<(String, String)> {
        let mut env = crate::probe::process_env();
        env.retain(|(k, _)| PASSTHROUGH_ENV.contains(&k.as_str()));
        env
    }

    fn sh(dir: &Path, script: &str) -> String {
        let out = Command::new("/bin/sh")
            .arg("-c")
            .arg(script)
            .current_dir(dir)
            .env("GIT_AUTHOR_NAME", "t")
            .env("GIT_AUTHOR_EMAIL", "t@example.invalid")
            .env("GIT_COMMITTER_NAME", "t")
            .env("GIT_COMMITTER_EMAIL", "t@example.invalid")
            .env("GIT_CONFIG_GLOBAL", "/dev/null")
            .output()
            .unwrap();
        assert!(out.status.success(), "{script}: {}", String::from_utf8_lossy(&out.stderr));
        String::from_utf8_lossy(&out.stdout).trim().to_string()
    }

    /// 로컬 원격 저장소 하나 — 커밋 둘(main), 태그 하나. (원격 경로, 첫 sha, 둘째 sha)
    pub(crate) fn remote(dir: &Path) -> (PathBuf, String, String) {
        let src = dir.join("src");
        std::fs::create_dir_all(&src).unwrap();
        sh(&src, "git init -q -b main . && echo one > f && git add f && git commit -q -m one");
        let first = sh(&src, "git rev-parse HEAD");
        sh(&src, "echo two > f && git commit -q -am two && git tag v1");
        let second = sh(&src, "git rev-parse HEAD");
        let bare = dir.join("remote.git");
        sh(dir, &format!("git clone -q --bare {} {}", src.display(), bare.display()));
        (bare, first, second)
    }

    type Lines = Mutex<Vec<String>>;

    fn git<'a>(env: &'a [(String, String)], shim: &'a Shim<'a>, lines: &'a Lines, log: &'a dyn Fn(&str)) -> Git<'a> {
        let _ = lines;
        Git { base: env, shim, timeout: Duration::from_secs(60), log }
    }

    #[cfg(unix)]
    #[test]
    fn rw17_a_a_ref_is_fetched_into_the_mirror_and_the_submitted_sha_checked_out_detached() {
        let d = tmp("ref");
        let (url, first, second) = remote(&d);
        let env = base_env();
        let shim = Shim::system();
        let lines: Lines = Mutex::new(Vec::new());
        let log = |l: &str| lines.lock().unwrap().push(l.to_string());
        let g = git(&env, &shim, &lines, &log);
        let mirror = d.join("mirrors/app");
        let ws = d.join("workspaces/1");
        // 제출 때 확정한 것은 첫 커밋 — ref 가 그 뒤로 옮겨가도 그 sha 를 돈다
        let job = Job { sha: Some(&first), r: Some("main"), repo_name: "app", repo_url: url.to_str().unwrap(), credential: None, mirror: mirror.clone() };
        prepare_git_ref(&job, &ws, &g).unwrap();
        assert_eq!(std::fs::read_to_string(ws.join("f")).unwrap(), "one\n");
        let head = sh(&ws, "git rev-parse HEAD");
        assert_eq!(head, first);
        assert_eq!(sh(&ws, "git rev-parse --abbrev-ref HEAD"), "HEAD", "not a detached head");
        assert!(mirror.join("HEAD").is_file());
        assert_eq!(sh(&mirror, "git config gc.auto"), "0");
        let l = lines.lock().unwrap().clone();
        assert_eq!(l.first().map(String::as_str), Some("[rcm] fetching main from app"));
        assert!(l.contains(&"[rcm] fetched refs/heads/main".to_string()), "{l:?}");
        assert_eq!(l.last().cloned(), Some(format!("[rcm] checked out {}", &first[..7])));
        // 워크스페이스의 origin 은 미러다 — 원격 URL 이 .git/config 에 없다
        let config = std::fs::read_to_string(ws.join(".git/config")).unwrap();
        assert!(!config.contains(url.to_str().unwrap()), "{config}");
        let _ = second;
        let _ = std::fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn rw17_a_an_existing_mirror_is_reused_without_a_new_init() {
        let d = tmp("reuse");
        let (url, first, second) = remote(&d);
        let env = base_env();
        let shim = Shim::system();
        let lines: Lines = Mutex::new(Vec::new());
        let log = |l: &str| lines.lock().unwrap().push(l.to_string());
        let g = git(&env, &shim, &lines, &log);
        let mirror = d.join("mirrors/app");
        // 원격은 이제 없다 — 원격을 부르면 실패한다
        let gone: &'static str = Box::leak(d.join("gone.git").display().to_string().into_boxed_str());
        let job = |sha: &'static str| Job { sha: Some(sha), r: Some(sha), repo_name: "app", repo_url: gone, credential: None, mirror: mirror.clone() };
        // 다른 프로세스(Python 이든 Rust 든)가 만든 미러 — 표지 파일을 남겨 다시 init 하면 사라진다
        sh(&d, &format!("git init -q --bare {} && git --git-dir {} config gc.auto 0", mirror.display(), mirror.display()));
        sh(&d, &format!("git --git-dir {} fetch -q {} '+refs/heads/*:refs/heads/*'", mirror.display(), url.display()));
        std::fs::write(mirror.join("rcm-marker"), b"kept").unwrap();
        // `git init` 은 있는 폴더의 표지를 지우지 않는다 — 다시 init 하면 되살아나는 `description` 을 지워 둔다
        let _ = std::fs::remove_file(mirror.join("description"));
        let first: &'static str = Box::leak(first.into_boxed_str());
        let second: &'static str = Box::leak(second.into_boxed_str());
        // 40 hex ref 이고 미러에 이미 있으면 원격을 부르지 않는다(원격이 사라져도 돈다)
        prepare_git_ref(&job(first), &d.join("w1"), &g).unwrap();
        prepare_git_ref(&job(second), &d.join("w2"), &g).unwrap();
        assert_eq!(std::fs::read(mirror.join("rcm-marker")).unwrap(), b"kept");
        assert!(!mirror.join("description").exists(), "the mirror was initialised again");
        assert!(!lines.lock().unwrap().iter().any(|l| l.starts_with("[rcm] fetched")));
        let _ = std::fs::remove_dir_all(&d);
    }

    /// RW17 (a) 두 구현 사이의 미러 — `tests/test_rust_extras_m5u.py` 의
    /// `test_rw17_a_python_and_rust_reuse_each_others_mirrors` 가 Python `prepare_git_ref` 로 미러를 만든
    /// 뒤 이 시험 하나를 `--ignored` 로 부른다. 계획(`plan.json`)의 Python 미러를 이어 쓰고(미러에 있는
    /// 40 hex 는 원격을 부르지 않고, 새 커밋은 그 미러로 받는다) 새 미러 하나를 만든다. 잡마다 로그 줄을
    /// `rust-lines.json` 에 적는다 — 그 미러를 다시 쓰는 Python 쪽과 판정은 pytest 가 한다
    #[test]
    #[ignore = "runs only under tests/test_rust_extras_m5u.py (Python makes and reads the mirrors)"]
    fn rw17_a_cross_mirror_entry() {
        let Ok(dir) = std::env::var("RCMW_TEST_CROSS_MIRROR") else { return };
        let dir = PathBuf::from(dir);
        let plan = crate::outbox::json::parse(&std::fs::read_to_string(dir.join("plan.json")).unwrap()).unwrap();
        let p = |k: &str| plan.get(k).and_then(Value::as_str).unwrap().to_string();
        let (origin, first, third) = (p("origin"), p("first"), p("third"));
        let env = base_env();
        let shim = Shim::system();
        let lines: Lines = Mutex::new(Vec::new());
        let log = |l: &str| lines.lock().unwrap().push(l.to_string());
        let g = git(&env, &shim, &lines, &log);
        let mut said = Vec::new();
        let jobs: [(&str, &str, &str, &str); 3] =
            [(&first, &first, "py_mirror", "rust-ws1"), (&third, "main", "py_mirror", "rust-ws2"), (&first, "main", "rust_mirror", "rust-ws3")];
        for (sha, r, mirror, ws) in jobs {
            let job = Job { sha: Some(sha), r: Some(r), repo_name: "app", repo_url: &origin, credential: None, mirror: PathBuf::from(p(mirror)) };
            prepare_git_ref(&job, &dir.join(ws), &g).unwrap();
            said.push(Value::Array(std::mem::take(&mut *lines.lock().unwrap()).into_iter().map(Value::Str).collect()));
        }
        std::fs::write(dir.join("rust-lines.json"), crate::client::dumps(&Value::Array(said))).unwrap();
    }

    #[cfg(unix)]
    #[test]
    fn rw17_b_a_force_pushed_away_commit_is_commit_missing_with_the_short_sha() {
        let d = tmp("gone");
        let (url, _first, _second) = remote(&d);
        let env = base_env();
        let shim = Shim::system();
        let lines: Lines = Mutex::new(Vec::new());
        let log = |l: &str| lines.lock().unwrap().push(l.to_string());
        let g = git(&env, &shim, &lines, &log);
        let lost = "0123456789abcdef0123456789abcdef01234567";
        let ws = d.join("ws");
        let job = Job { sha: Some(lost), r: Some("main"), repo_name: "app", repo_url: url.to_str().unwrap(), credential: None, mirror: d.join("m") };
        let err = prepare_git_ref(&job, &ws, &g).unwrap_err();
        assert_eq!(err, Failure { code: "commit_missing", args: vec![("sha".into(), Value::Str("0123456".into()))], log: String::new() });
        assert!(!ws.exists());
        // 제출 sha 가 없으면 workspace_failed(NoCommitSha)
        let job = Job { sha: None, r: Some("main"), repo_name: "app", repo_url: "", credential: None, mirror: d.join("m") };
        assert_eq!(prepare_git_ref(&job, &ws, &g).unwrap_err().args, vec![("error".to_string(), Value::Str("NoCommitSha".into()))]);
        let _ = std::fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn rw17_c_a_token_file_reaches_git_only_as_a_helper_path() {
        let d = tmp("cred");
        let token = d.join("token's file");
        let secret = format!("tok{}", "en-value-x");
        std::fs::write(&token, format!("{secret}\n")).unwrap();
        let env = git_env(&[("PATH".into(), "/usr/bin:/bin".into()), ("SECRET_ENV".into(), "x".into())], Some(&token));
        let text = format!("{env:?}");
        assert!(!text.contains(&secret), "the token value is in the git env");
        assert!(!text.contains("SECRET_ENV"));
        assert!(env.contains(&("GIT_TERMINAL_PROMPT".into(), "0".into())));
        assert!(env.contains(&("GIT_CONFIG_VALUE_0".into(), String::new())));
        let helper = &env.iter().find(|(k, _)| k == "GIT_CONFIG_VALUE_1").unwrap().1;
        assert_eq!(helper, &credential_helper(&token));
        // 헬퍼를 셸로 돌리면 git 자격 프로토콜로 토큰을 낸다(파일 끝 줄바꿈은 지운다), get 이 아니면 침묵
        let script = helper.trim_start_matches('!');
        let run = |op: &str| {
            let o = Command::new("/bin/sh").arg("-c").arg(format!("{script} {op}")).output().unwrap();
            String::from_utf8_lossy(&o.stdout).into_owned()
        };
        assert_eq!(run("get"), format!("username=x-access-token\npassword={secret}\n"));
        assert_eq!(run("store"), "");
        // 못 읽는 파일 — 경로는 로그로만, 문장에는 없다
        let lines: Lines = Mutex::new(Vec::new());
        let log = |l: &str| lines.lock().unwrap().push(l.to_string());
        let missing = d.join("nope");
        let e = run_git(&[s("--version")], "git fetch", Duration::from_secs(5), None, Some(&log), Some(&missing), &base_env(), &Shim::system()).err().unwrap();
        assert_eq!(e.kind, "no_credential");
        assert!(!e.message.contains(missing.to_str().unwrap()));
        assert_eq!(*lines.lock().unwrap(), vec![format!("[git] credential file is not readable: {}", missing.display())]);
        assert_eq!(expand_user("~/t", Some("/home/x")), PathBuf::from("/home/x/t"));
        assert_eq!(expand_user("/abs/t", Some("/home/x")), PathBuf::from("/abs/t"));
        // 자격을 단 잡 하나를 끝까지 — 워크스페이스 `.git/config` 와 미러 `config` 에 토큰 값도 그 파일의
        // 경로도 없다(헬퍼는 git 의 env 로만 간다)
        let (url, first, _) = remote(&d);
        let (env, shim) = (base_env(), Shim::system());
        let g = git(&env, &shim, &lines, &log);
        let job = Job { sha: Some(&first), r: Some("main"), repo_name: "app", repo_url: url.to_str().unwrap(), credential: Some(token.clone()), mirror: d.join("mirrors/app") };
        prepare_git_ref(&job, &d.join("ws"), &g).unwrap();
        for config in [d.join("ws/.git/config"), d.join("mirrors/app/config")] {
            let text = std::fs::read_to_string(&config).unwrap();
            assert!(!text.contains(&secret) && !text.contains("token's file"), "{}: {text}", config.display());
        }
        let _ = std::fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn rw17_d_a_fetch_past_its_timeout_reaps_its_grandchildren() {
        // 가짜 git(PATH 맨 앞) — 손자를 남기고 멈춘다. 시한이 지나면 그룹째 끝나 손자도 없다.
        // P6-1 T2: 손자는 pid 파일이 아니라 이 시험만의 인자(`sleep 60.<고유 숫자>`)로 찾는다. 부하가 큰
        // 머신에서는 가짜 git 이 pid 를 적기 전에 시한이 와 그룹째 끝날 수 있다 — 그때 pid 파일은 없고
        // 남은 손자도 없다. 그룹 끝내기가 퇴행해도 시험 끝에서 그 인자로 거둔다
        let d = tmp("slow");
        let bin = d.join("bin");
        std::fs::create_dir_all(&bin).unwrap();
        let nanos = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|t| t.subsec_nanos()).unwrap_or(0);
        let tag = format!("60.{}{nanos:09}", std::process::id());
        let fake = bin.join("git");
        std::fs::write(&fake, format!("#!/bin/sh\nsleep {tag} &\nwait\n")).unwrap();
        std::fs::set_permissions(&fake, std::os::unix::fs::PermissionsExt::from_mode(0o755)).unwrap();
        let env = vec![("PATH".to_string(), format!("{}:/usr/bin:/bin", bin.display()))];
        let lines: Lines = Mutex::new(Vec::new());
        let log = |l: &str| lines.lock().unwrap().push(l.to_string());
        // triage-1 L2: 「남지 않았다」는 pgrep 이 「없다」(1)고 답했을 때만이다. pgrep 을 못 띄웠거나 다른
        // 코드로 끝나면 시험이 빨갛다 — 못 찾은 것을 「남지 않았다」로 읽으면 그룹 끝내기가 퇴행해도 초록이다
        let found = |pattern: &str| -> bool {
            let out = std::process::Command::new("pgrep").args(["-f", pattern]).output();
            match out.as_ref().map(|o| o.status.code()) {
                Ok(Some(0)) => true,
                Ok(Some(1)) => false,
                _ => panic!("pgrep could not look for {pattern}: {out:?}"),
            }
        };
        // 대조군: pgrep 이 돌고, 이 시험이 직접 띄운 같은 꼴의 sleep 을 찾는다(이 머신의 pgrep -f 가
        // 인자로 프로세스를 본다). 돌지 않으면 대조군을 띄우기 전에 빨갛다
        let probe = format!("sleep {tag}1");
        assert!(!found(&probe), "{probe} is already running");
        let mut control = std::process::Command::new("/bin/sleep").arg(format!("{tag}1")).spawn().unwrap();
        let until = Instant::now() + Duration::from_secs(10);
        while !found(&probe) && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(20));
        }
        let seen = found(&probe);
        let _ = control.kill();
        let _ = control.wait();
        assert!(seen, "pgrep -f did not find the control process ({probe})");
        let e = run_git(&[s("fetch")], "git fetch", Duration::from_secs(1), None, Some(&log), None, &env, &Shim::system()).err().unwrap();
        let pattern = format!("sleep {tag}");
        let left = || found(&format!("{pattern}$"));
        let until = Instant::now() + Duration::from_secs(10);
        while left() && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(20));
        }
        let outlived = left();
        let _ = std::process::Command::new("pkill").args(["-9", "-f", &pattern]).status();
        assert!(e.timeout);
        assert_eq!((e.kind, e.op.as_str(), e.seconds, e.message.as_str()), ("timeout", "git fetch", Some(1), "git fetch timed out after 1s"));
        assert!(!outlived, "the git grandchild ({pattern}) outlived the timeout");
        // 실패한 git 의 공개 인자는 구조만, 원문은 로그로
        std::fs::write(&fake, "#!/bin/sh\necho 'fatal: https://host/secret/repo' >&2\nexit 128\n").unwrap();
        let e = run_git(&[s("fetch")], "git fetch", Duration::from_secs(5), None, Some(&log), None, &env, &Shim::system()).err().unwrap();
        assert_eq!(e.outcome_args(), vec![("kind".to_string(), Value::Str("exit".into())), ("op".into(), Value::Str("git fetch".into())), ("code".into(), Value::Int(128))]);
        assert_eq!(e.message, "git fetch failed (exit 128) — see the job log");
        assert!(lines.lock().unwrap().contains(&"[git] fatal: https://host/secret/repo".to_string()));
        let _ = std::fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    #[test]
    fn rw17_e_f_a_clt_shim_or_no_git_on_path_is_no_git_without_running_it() {
        let d = tmp("shim");
        let marker = d.join("ran");
        let shimdir = d.join("usr-bin");
        std::fs::create_dir_all(&shimdir).unwrap();
        let fake = shimdir.join("git");
        // shim 표지(libxcselect)가 든 실행 파일 — 띄우면 표지 파일이 생긴다
        std::fs::write(&fake, format!("#!/bin/sh\n# libxcselect\ntouch {}\n", marker.display())).unwrap();
        std::fs::set_permissions(&fake, std::os::unix::fs::PermissionsExt::from_mode(0o755)).unwrap();
        let no = || false;
        let shim = Shim { dir: format!("{}/", shimdir.display()), platform: "darwin".into(), clt_installed: &no };
        let env = vec![("PATH".to_string(), shimdir.display().to_string())];
        let e = run_git(&[s("--version")], "git init", Duration::from_secs(5), None, None, None, &env, &shim).err().unwrap();
        assert_eq!((e.kind, e.message.as_str()), ("no_git", "git is not installed on the build machine (needs Command Line Tools)"));
        assert!(!marker.exists(), "the shim was run");
        // PATH 에 git 이 없다
        let none = vec![("PATH".to_string(), d.join("empty").display().to_string())];
        let e = run_git(&[s("--version")], "git init", Duration::from_secs(5), None, None, None, &none, &Shim::system()).err().unwrap();
        assert_eq!((e.kind, e.message.as_str()), ("no_git", "git is not installed on the build machine"));
        let _ = std::fs::remove_dir_all(&d);
    }

    #[test]
    fn rw17_the_small_helpers_are_pythons() {
        assert_eq!(fmt_seconds(600.0), "10m");
        assert_eq!(fmt_seconds(7200.0), "2h");
        assert_eq!(fmt_seconds(61.0), "61s");
        assert_eq!(shell_quote("/a/b.c"), "/a/b.c");
        assert_eq!(shell_quote("it's"), "'it'\"'\"'s'");
        assert_eq!(shell_quote(""), "''");
        assert!(is_full_sha("ABCDEF0123456789abcdef0123456789abcdef01"));
        assert!(!is_full_sha("abc"));
    }

    // ── Windows 의 git(M17 R2) ──────────────────────────────────────────────────

    /// `git <args>` 를 `dir` 에서 돌려 출력을 돌려준다(시험이 저장소를 만들 때 — 셸 없이)
    #[cfg(windows)]
    fn gitc(dir: &Path, args: &[&str]) -> String {
        let out = Command::new("git")
            .args(args)
            .current_dir(dir)
            .env("GIT_AUTHOR_NAME", "t")
            .env("GIT_AUTHOR_EMAIL", "t@example.invalid")
            .env("GIT_COMMITTER_NAME", "t")
            .env("GIT_COMMITTER_EMAIL", "t@example.invalid")
            .env("GIT_CONFIG_GLOBAL", "NUL")
            .output()
            .unwrap();
        assert!(out.status.success(), "git {args:?}: {}", String::from_utf8_lossy(&out.stderr));
        String::from_utf8_lossy(&out.stdout).trim().to_string()
    }

    #[cfg(windows)]
    fn git_is_installed() -> bool {
        Command::new("git").arg("--version").output().is_ok_and(|o| o.status.success())
    }

    #[cfg(windows)]
    #[test]
    fn wm74_a_ref_is_fetched_into_the_mirror_and_checked_out_on_windows() {
        if !git_is_installed() {
            return; // 이 시험 머신에 git 이 없다
        }
        let d = tmp("win-ref");
        let src = d.join("src");
        std::fs::create_dir_all(&src).unwrap();
        gitc(&src, &["init", "-q", "-b", "main", "."]);
        std::fs::write(src.join("f"), "one\n").unwrap();
        gitc(&src, &["add", "f"]);
        gitc(&src, &["commit", "-q", "-m", "one"]);
        let first = gitc(&src, &["rev-parse", "HEAD"]);
        let bare = d.join("remote.git");
        gitc(&d, &["clone", "-q", "--bare", src.to_str().unwrap(), bare.to_str().unwrap()]);
        let env = base_env();
        let shim = Shim::system();
        let lines: Lines = Mutex::new(Vec::new());
        let log = |l: &str| lines.lock().unwrap().push(l.to_string());
        let g = git(&env, &shim, &lines, &log);
        let mirror = d.join("mirrors").join("app");
        let ws = d.join("workspaces").join("1");
        let job = Job { sha: Some(&first), r: Some("main"), repo_name: "app", repo_url: bare.to_str().unwrap(), credential: None, mirror: mirror.clone() };
        prepare_git_ref(&job, &ws, &g).unwrap_or_else(|e| panic!("{e:?} {:?}", lines.lock().unwrap()));
        assert_eq!(std::fs::read_to_string(ws.join("f")).unwrap().replace("\r\n", "\n"), "one\n");
        assert_eq!(gitc(&ws, &["rev-parse", "HEAD"]), first);
        let l = lines.lock().unwrap().clone();
        assert_eq!(l.last().cloned(), Some(format!("[rcm] checked out {}", &first[..7])), "{l:?}");
        let _ = std::fs::remove_dir_all(&d);
    }

    /// 작업 폴더 없이(색인만으로) 이름이 `names` 인 파일들을 담은 커밋을 만든다 — 접히는 이름은 Windows 의
    /// 작업 폴더에 둘 수 없기 때문이다. 그 커밋의 sha 와 그것을 담은 bare 저장소를 돌려준다
    #[cfg(windows)]
    fn commit_with_names(d: &Path, names: &[&str]) -> (String, PathBuf) {
        let src = d.join("plumb");
        std::fs::create_dir_all(&src).unwrap();
        gitc(&src, &["init", "-q", "-b", "main", "."]);
        std::fs::write(src.join("blob.txt"), "x\n").unwrap();
        let blob = gitc(&src, &["hash-object", "-w", "blob.txt"]);
        for name in names {
            gitc(&src, &["-c", "core.protectNTFS=false", "update-index", "--add", "--cacheinfo", &format!("100644,{blob},{name}")]);
        }
        let tree = gitc(&src, &["write-tree"]);
        let sha = gitc(&src, &["commit-tree", &tree, "-m", "names"]);
        gitc(&src, &["update-ref", "refs/heads/main", &sha]);
        let bare = d.join("plumb.git");
        gitc(d, &["clone", "-q", "--bare", src.to_str().unwrap(), bare.to_str().unwrap()]);
        (sha, bare)
    }

    #[cfg(windows)]
    fn prepare_names(tag: &str, names: &[&str]) -> (Result<(), Failure>, PathBuf, PathBuf) {
        let d = tmp(tag);
        let (sha, bare) = commit_with_names(&d, names);
        let env = base_env();
        let shim = Shim::system();
        let lines: Lines = Mutex::new(Vec::new());
        let log = |l: &str| lines.lock().unwrap().push(l.to_string());
        let g = git(&env, &shim, &lines, &log);
        let ws = d.join("workspaces").join("1");
        let job = Job { sha: Some(&sha), r: Some("main"), repo_name: "app", repo_url: bare.to_str().unwrap(), credential: None, mirror: d.join("mirrors").join("app") };
        let got = prepare_git_ref(&job, &ws, &g);
        (got, ws, d)
    }

    #[cfg(windows)]
    #[test]
    fn wm74_a_commit_with_names_windows_would_fold_or_refuse_is_rejected_before_the_checkout() {
        // Python `_check_windows_commit` — git 은 접으면 같은 두 이름을 한 파일로 두고 0 으로 끝난다. 그래서 풀기
        // 전에 이름을 본다: 접히는 짝, 예약 이름, 못 쓰는 글자. 거절은 `snapshot_rejected` · `unreadable` + 멤버
        if !git_is_installed() {
            return;
        }
        for (tag, names, member, why) in [
            ("win-fold", vec!["Readme.md", "readme.MD"], "Readme.md", "the same name as 'readme.MD' on Windows"),
            ("win-aux", vec!["src/aux.c", "ok.txt"], "src/aux.c", "name reserved by Windows"),
            ("win-dot", vec!["dir/trail."], "dir/trail.", "name ends with a dot or a space"),
            ("win-dir", vec!["A", "a/b"], "A", "the same name as 'a/b' on Windows"),
        ] {
            let (got, ws, d) = prepare_names(tag, &names);
            let Err(f) = got else { panic!("{names:?} was checked out") };
            assert_eq!(f.code, "snapshot_rejected", "{names:?}: {f:?}");
            assert!(f.args.contains(&("kind".to_string(), Value::Str("unreadable".into()))), "{f:?}");
            assert!(f.args.contains(&("member".to_string(), Value::Str(member.into()))), "{f:?}");
            assert!(f.log.contains("WindowsPathError") && f.log.contains(why), "{}", f.log);
            assert!(!ws.exists(), "nothing was checked out");
            let _ = std::fs::remove_dir_all(&d);
        }
    }

    #[test]
    fn wm74_the_commit_name_rule_is_the_tree_rule_for_names() {
        // 어느 OS 에서나 도는 순수 규칙: 이름만으로 첫 문제를 고른다
        let names = |v: &[&str]| v.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        assert_eq!(check_windows_commit(&names(&["a/b.txt", "c"])), None);
        let bad = check_windows_commit(&names(&["ok", "dir/nul.txt"])).unwrap();
        assert_eq!(bad.0, "dir/nul.txt");
        assert!(bad.1.contains("name reserved by Windows"), "{}", bad.1);
        let not_utf8 = check_windows_commit(&names(&["caf\u{fffd}"])).unwrap();
        assert_eq!(not_utf8.0, "caf\u{fffd}");
        assert!(not_utf8.1.contains("not UTF-8") || not_utf8.1.contains("the name is not"), "{}", not_utf8.1);
        let pair = check_windows_commit(&names(&["B", "x", "b"])).unwrap();
        assert_eq!(pair.0, "B");
        assert!(pair.1.contains("the same name as 'b' on Windows"), "{}", pair.1);
        assert_eq!(parse_names("a\0b/c\0"), vec!["a".to_string(), "b/c".to_string()]);
    }

    #[cfg(windows)]
    #[test]
    fn wm74_a_git_that_does_not_answer_is_timed_out_and_its_tree_ended() {
        if !git_is_installed() {
            return;
        }
        // 받아 놓고 아무 말도 안 하는 서버 — `ls-remote` 가 기다린다
        let listener = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        let held = std::thread::spawn(move || {
            let mut socks = Vec::new();
            while let Ok((s, _)) = listener.accept() {
                socks.push(s);
                if socks.len() >= 8 {
                    break;
                }
            }
            socks
        });
        let env = crate::probe::process_env(); // 워커의 환경 그대로 — 소켓에는 SystemRoot 가 든다
        let shim = Shim::system();
        let log = |_: &str| {};
        let began = Instant::now();
        let argv = vec!["ls-remote".to_string(), format!("http://127.0.0.1:{port}/x.git")];
        let r = run_git(&argv, "git ls-remote", Duration::from_secs(2), None, Some(&log), None, &env, &shim);
        let e = r.err().expect("a git that never answers does not succeed");
        assert!(e.timeout && e.kind == "timeout", "{e:?}");
        assert!(began.elapsed() < Duration::from_secs(20), "{:?}", began.elapsed());
        drop(held); // 서버 스레드는 그냥 둔다
    }

    #[cfg(windows)]
    #[test]
    fn wm74_a_missing_git_is_reported_as_no_git_on_windows() {
        let shim = Shim::system();
        let log = |_: &str| {};
        let env = vec![("PATH".to_string(), String::new())];
        let r = run_git(&["--version".to_string()], "git", Duration::from_secs(5), None, Some(&log), None, &env, &shim);
        assert!(r.is_err(), "no git without PATH");
    }
}
