//! 능력 보고(M5u PR5, Python `RemoteWorker.measure` · `measure_and_report` · `hostsample.run_probes`
//! 의 짝, RW19 (c)).
//!
//! 서버의 `GET /worker/spec` 이 준 명세대로 **이 프로세스의 환경**에서 잰다: 프로브(`[[probes]]`)의
//! 정규화한 출력(지문), 프리셋마다 잡이 받을 환경에서 못 찾는 `requires` 도구 · 작업 공간에만 있을지
//! 모르는 도구 · 서비스 환경에 없는 `env_passthrough` 이름. 그 본문을 `POST /worker/capabilities`
//! 로 보낸다. 같은 머신의 Python 보고와 같아야 `any-capable` 배치와 사유 코드가 안 바뀐다.
//!
//! 프로브 규칙은 Python 과 같다. 셸 없이 argv 로, 실행 파일은 `env` 의 PATH 로 찾고(이 프로세스의
//! PATH 로 물러나지 않는다), CLT 없는 Mac 의 shim 은 띄우지 않고 「없음」이다. 자기 세션 · 그룹의
//! 리더로 띄워 시한을 넘기면 그룹째 SIGKILL 한다(손자 0). 출력은 앞 64 KiB 만 지니고 나머지는
//! 읽어 버린다. 모두 함께 돈다 — 가장 긴 시한 하나만 기다린다.

use std::io::Read;
#[cfg(unix)]
use std::os::unix::process::{CommandExt, ExitStatusExt};
use std::process::{Child, Command, Stdio};
use std::sync::atomic::{AtomicBool, AtomicI64, Ordering};
use std::sync::Mutex;
use std::time::{Duration, Instant};

use crate::client::{REQUEST_TIMEOUT, WorkerClient};
use crate::outbox::json::{self, Value};
use crate::sender::lock;
use crate::tools::{self, Shim};

pub const PROBE_OK: &str = "ok";
pub const PROBE_ERROR: &str = "error";
pub const PROBE_MISSING: &str = "missing";
pub const PROBE_TIMEOUT: &str = "timeout";
/// 정규화한 값의 상한(Python `PROBE_VALUE_MAX`)
pub const PROBE_VALUE_MAX: usize = 120;
/// 앞에서 몇 줄을 쓰나(Python `PROBE_LINES`)
pub const PROBE_LINES: usize = 2;
/// 프로브 출력 중 지니는 앞부분(스트림마다)
pub const PROBE_OUTPUT_KEEP: usize = 64 * 1024;
/// 명세가 주기를 안 주면(Python `probe_interval_seconds` 의 기본)
pub const PROBE_INTERVAL_DEFAULT: i64 = 600;

/// 프로브 한 번의 결과(Python `ProbeResult` 의 `state` · `value`)
#[derive(Debug, Clone, PartialEq)]
pub struct ProbeResult {
    pub state: &'static str,
    pub value: Option<String>,
}

/// Python `core/capability._CONTROL` 과 같은 글자: C0 · DEL · C1, 그리고 서식 글자(범주 Cf — 폭 없는
/// 글자 · bidi 표시 · BOM · 소프트 하이픈). 한쪽만 빼면 서버가 다시 씻을 때 값이 갈린다
fn control(c: char) -> bool {
    c < '\u{20}'
        || ('\u{7f}'..='\u{9f}').contains(&c)
        || matches!(
            c,
            '\u{ad}'
                | '\u{600}'..='\u{605}'
                | '\u{61c}'
                | '\u{6dd}'
                | '\u{70f}'
                | '\u{180e}'
                | '\u{200b}'..='\u{200f}'
                | '\u{202a}'..='\u{202e}'
                | '\u{2060}'..='\u{2064}'
                | '\u{2066}'..='\u{206f}'
                | '\u{feff}'
                | '\u{fff9}'..='\u{fffb}'
        )
}

/// Python `str.splitlines()` 의 줄 경계
fn line_break(c: char) -> bool {
    matches!(c, '\n' | '\r' | '\u{0b}' | '\u{0c}' | '\u{1c}' | '\u{1d}' | '\u{1e}' | '\u{85}' | '\u{2028}' | '\u{2029}')
}

fn splitlines(text: &str) -> Vec<String> {
    let mut out = Vec::new();
    let mut cur = String::new();
    let mut chars = text.chars().peekable();
    while let Some(c) = chars.next() {
        if line_break(c) {
            if c == '\r' && chars.peek() == Some(&'\n') {
                chars.next();
            }
            out.push(std::mem::take(&mut cur));
        } else {
            cur.push(c);
        }
    }
    if !cur.is_empty() {
        out.push(cur);
    }
    out
}

/// 프로브 한 번의 결과를 지문에 넣을 모양으로(Python `normalize_probe_output`). 실패의 출력은
/// 버린다 — 경로가 섞이기 쉽고 값이 흔들린다. 코드만 남긴다
pub fn normalize(output: Option<&[u8]>, returncode: Option<i32>, missing: bool, timed_out: bool) -> ProbeResult {
    if missing {
        return ProbeResult { state: PROBE_MISSING, value: None };
    }
    if timed_out {
        return ProbeResult { state: PROBE_TIMEOUT, value: None };
    }
    match returncode {
        Some(0) => {}
        Some(rc) => return ProbeResult { state: PROBE_ERROR, value: Some(format!("exit {rc}")) },
        None => return ProbeResult { state: PROBE_ERROR, value: Some("exit None".into()) },
    }
    let Some(output) = output else { return ProbeResult { state: PROBE_OK, value: Some(String::new()) } };
    let text = String::from_utf8_lossy(output);
    let mut lines: Vec<String> = Vec::new();
    for raw in splitlines(&text) {
        let cleaned: String = raw.chars().filter(|c| !control(*c)).collect();
        let line = cleaned.trim_matches(char::is_whitespace);
        if !line.is_empty() {
            lines.push(line.to_string());
        }
        if lines.len() >= PROBE_LINES {
            break;
        }
    }
    let joined = lines.join(" · ");
    // 자른 뒤에도 다듬는다(Python `[:PROBE_VALUE_MAX].strip()`) — 120 번째 글자가 빈칸이어도 같은 값이다
    let cut: String = joined.chars().take(PROBE_VALUE_MAX).collect();
    ProbeResult { state: PROBE_OK, value: Some(cut.trim_matches(char::is_whitespace).to_string()) }
}

/// 명세의 프로브 하나
#[derive(Debug, Clone)]
pub struct Probe {
    pub name: String,
    pub argv: Vec<String>,
    pub timeout_seconds: u64,
}

/// 지금 도는 프로브 그룹 — exec 직전에 끝낸다(Python `_LIVE_PROBES` · `_PROBES_CLOSED`). Python 은
/// 모듈 전역이고 여기서는 보고 하나(`Reporter`)가 든다 — 워커 프로세스에는 보고가 하나뿐이다
#[derive(Default)]
pub struct Live {
    st: Mutex<(bool, Vec<i32>)>,
    /// 시험 빌드에서만: 우두머리를 거둔 순간마다 그 pgid 가 아직 목록에 있었나(P6-1 T4)
    #[cfg(test)]
    reaped: Mutex<Vec<bool>>,
}

impl Live {
    /// 우두머리 `pid` 를 방금 거뒀다 — 시험 빌드는 그때 목록을 적는다
    #[cfg(test)]
    fn note_reaped(&self, pid: i32) {
        let listed = lock(&self.st).1.contains(&pid);
        lock(&self.reaped).push(listed);
    }
    #[cfg(not(test))]
    fn note_reaped(&self, _pid: i32) {}

    /// 도는 프로브를 그룹째 끝내고 그 뒤로는 새 프로브를 띄우지 않는다. 끝낸 수. 락을 쥔 채 끝낸다 —
    /// 목록의 우두머리는 목록에서 빠지기 전에는 거두지 않으므로(`reap`) 락 안의 pgid 는 다른 그룹의
    /// 번호일 수 없다(P6-1 T4)
    pub fn kill_probes(&self) -> usize {
        let mut st = lock(&self.st);
        st.0 = true;
        #[cfg(unix)]
        for g in &st.1 {
            // SAFETY: killpg 는 실패해도 해가 없다
            unsafe { libc::killpg(*g, libc::SIGKILL) };
        }
        // Windows 는 프로브마다 Job 하나다 — 리더의 pid 로 트리 전체를 끝낸다
        #[cfg(windows)]
        for g in &st.1 {
            crate::os::terminate_tree(*g as u32);
        }
        st.1.len()
    }
}

/// Windows: 프로브의 Job 째(손자까지) 끝낸다. 기록이 없으면 리더만
#[cfg(windows)]
fn kill_group(child: &mut Child) {
    if !crate::os::terminate_tree(child.id()) {
        let _ = child.kill();
    }
}

#[cfg(unix)]
fn kill_group(child: &mut Child) {
    let pid = child.id() as i32;
    // SAFETY: 그 자식이 세션 리더라 pid = pgid 다
    if unsafe { libc::killpg(pid, libc::SIGKILL) } != 0 {
        let _ = child.kill();
    }
}

fn drain(mut r: impl Read + Send + 'static) -> std::thread::JoinHandle<Vec<u8>> {
    std::thread::spawn(move || {
        let mut keep = Vec::new();
        let mut buf = [0u8; 65536];
        loop {
            match r.read(&mut buf) {
                Ok(0) | Err(_) => break,
                Ok(n) => {
                    let room = PROBE_OUTPUT_KEEP.saturating_sub(keep.len());
                    keep.extend_from_slice(&buf[..n.min(room)]);
                }
            }
        }
        keep
    })
}

#[cfg(unix)]
fn rc_of(status: std::process::ExitStatus) -> Option<i32> {
    status.code().or_else(|| status.signal().map(|s| -s))
}

#[cfg(windows)]
fn rc_of(status: std::process::ExitStatus) -> Option<i32> {
    status.code()
}

/// Windows 의 프로브 하나 — 실행 파일은 `env` 의 `PATH` · `PATHEXT` 로 찾고(이 프로세스의 PATH 로 물러나지
/// 않는다), 새 Job Object 안에서 띄운다. 시한을 넘기면 Job 째 끝낸다(손자 0)
#[cfg(windows)]
pub fn run_probe(probe: &Probe, env: &[(String, String)], _shim: &Shim<'_>, live: &Live) -> ProbeResult {
    let missing = || normalize(None, None, true, false);
    let var = |name: &str| env.iter().find(|(k, _)| k.eq_ignore_ascii_case(name)).map(|(_, v)| v.clone());
    let Some(exe) = probe.argv.first() else { return missing() };
    let here = std::env::current_dir().unwrap_or_default();
    let resolved = crate::runner::windows_candidates(exe, var("PATH").as_deref(), var("PATHEXT").as_deref(), &here)
        .into_iter()
        .find(|c| c.is_file());
    let Some(resolved) = resolved else { return missing() };
    let mut child = {
        let mut st = lock(&live.st);
        if st.0 {
            return normalize(None, None, false, true); // 곧 exec 한다 — 띄우지 않는다
        }
        let mut cmd = Command::new(&resolved);
        cmd.args(&probe.argv[1..]).env_clear().stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
        for (k, v) in env {
            cmd.env(k, v);
        }
        match crate::runner::serialized(|| crate::os::spawn_tracked(&mut cmd)) {
            Ok(c) => {
                st.1.push(c.id() as i32);
                c
            }
            Err(_) => return missing(),
        }
    };
    waited(&mut child, probe, live)
}

/// Windows: 그 프로브를 끝낼 목록에서 빼고 우두머리를 거둔 뒤 Job 을 놓는다(남은 프로세스가 끝난다)
#[cfg(windows)]
fn reap(child: &mut Child, live: &Live) -> Option<std::process::ExitStatus> {
    let pid = child.id() as i32;
    lock(&live.st).1.retain(|g| *g != pid);
    let status = child.wait().ok();
    live.note_reaped(pid);
    crate::os::forget_tree(pid as u32);
    status
}

#[cfg(windows)]
fn waited(child: &mut Child, probe: &Probe, live: &Live) -> ProbeResult {
    let timeout = Duration::from_secs(probe.timeout_seconds);
    let deadline = Instant::now() + timeout;
    let readers = [child.stdout.take().map(drain), child.stderr.take().map(drain)];
    let exited = loop {
        if !matches!(child.try_wait(), Ok(None)) {
            break true;
        }
        if Instant::now() >= deadline {
            break false;
        }
        std::thread::sleep(Duration::from_millis(10));
    };
    if !exited {
        kill_group(child);
        reap(child, live);
        return normalize(None, None, false, true);
    }
    // 우두머리는 끝났다 — Job 의 손자가 파이프를 쥐고 있으면 시한까지 기다린다
    while readers.iter().flatten().any(|r| !r.is_finished()) {
        if Instant::now() >= deadline {
            kill_group(child);
            reap(child, live);
            return normalize(None, None, false, true);
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    let status = reap(child, live);
    let [a, b] = readers;
    let stdout = a.map(|r| r.join().unwrap_or_default()).unwrap_or_default();
    let stderr = b.map(|r| r.join().unwrap_or_default()).unwrap_or_default();
    let has_text = stdout.iter().any(|c| !c.is_ascii_whitespace() && *c != 0x0b);
    let output = if has_text { stdout } else { stderr };
    normalize(Some(&output), status.and_then(rc_of), false, false)
}

/// 프로브 하나(Python `_run_probe` · `_wait_probe`)
#[cfg(unix)]
pub fn run_probe(probe: &Probe, env: &[(String, String)], shim: &Shim<'_>, live: &Live) -> ProbeResult {
    let missing = || normalize(None, None, true, false);
    let path = env.iter().find(|(k, _)| k == "PATH").map(|(_, v)| v.as_str()).unwrap_or("");
    let Some(exe) = probe.argv.first() else { return missing() };
    let resolved = if exe.starts_with('/') {
        let ok = std::fs::metadata(exe).is_ok_and(|m| m.is_file()) && tools::which(exe, "").is_some();
        if !ok {
            return missing();
        }
        exe.clone()
    } else {
        match tools::which(exe, path) {
            Some(p) => p,
            None => return missing(),
        }
    };
    if tools::tool_blocked(&resolved, shim) {
        return missing(); // CLT 없는 macOS 의 shim — 띄우면 설치 대화상자가 뜬다(결정 246)
    }
    let mut child = {
        let mut st = lock(&live.st);
        if st.0 {
            return normalize(None, None, false, true); // 곧 exec 한다 — 띄우지 않는다
        }
        let mut cmd = Command::new(&resolved);
        cmd.args(&probe.argv[1..]).env_clear().stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped());
        for (k, v) in env {
            cmd.env(k, v);
        }
        // SAFETY: setsid 는 fork 된 자식에서 부를 수 있다 — 자기 세션 · 그룹의 리더가 된다
        unsafe {
            cmd.pre_exec(|| {
                libc::setsid();
                Ok(())
            });
        }
        match cmd.spawn() {
            Ok(c) => {
                st.1.push(c.id() as i32);
                c
            }
            Err(_) => return missing(),
        }
    };
    waited(&mut child, probe, live)
}

/// 우두머리가 끝났나 — 거두지 않고 본다(`waitid` + `WNOWAIT`). 끝난 우두머리는 좀비로 남아 pid(=
/// pgid)를 쥔다. 그래서 끝낼 목록에서 뺀 뒤에 거두면 그사이 그 번호가 다른 그룹에 쓰이지 않는다
/// (P6-1 T4). 못 보면(오류) 끝난 것으로 본다 — 거두는 `wait` 가 답을 준다
#[cfg(unix)]
pub(crate) fn leader_exited(pid: i32) -> bool {
    // SAFETY: siginfo_t 는 0 으로 채워도 되는 C 구조체다
    let mut info: libc::siginfo_t = unsafe { std::mem::zeroed() };
    // SAFETY: 이 프로세스의 자식 하나를 본다. WNOWAIT 라 거두지 않는다. WNOHANG 에 아직이면 si_signo 는 0
    let rc = unsafe { libc::waitid(libc::P_PID, pid as libc::id_t, &mut info, libc::WEXITED | libc::WNOHANG | libc::WNOWAIT) };
    rc != 0 || info.si_signo != 0
}

/// 그 프로브를 끝낼 목록에서 빼고 나서 우두머리를 거둔다. 이 순서라야 kill_probes 가 거둔 pgid 를 못 본다
#[cfg(unix)]
fn reap(child: &mut Child, live: &Live) -> Option<std::process::ExitStatus> {
    let pid = child.id() as i32;
    lock(&live.st).1.retain(|g| *g != pid);
    let status = child.wait().ok(); // mutcheck: rs-probe-reaped-while-listed
    live.note_reaped(pid); // 거둔 바로 그때 — 시험 빌드가 목록을 본다
    status
}

#[cfg(unix)]
fn waited(child: &mut Child, probe: &Probe, live: &Live) -> ProbeResult {
    let pid = child.id() as i32;
    let timeout = Duration::from_secs(probe.timeout_seconds);
    let deadline = Instant::now() + timeout;
    let readers = [child.stdout.take().map(drain), child.stderr.take().map(drain)];
    let exited = loop {
        if leader_exited(pid) {
            break true;
        }
        if Instant::now() >= deadline {
            break false;
        }
        std::thread::sleep(Duration::from_millis(10));
    };
    if !exited {
        kill_group(child); // mutcheck: rs-probe-timeout-leaves-the-group
        reap(child, live);
        return normalize(None, None, false, true);
    }
    // 우두머리는 끝났다(아직 거두지 않았다) — 그룹의 손자가 파이프를 쥐고 있으면 시한까지 기다린다
    while readers.iter().flatten().any(|r| !r.is_finished()) {
        if Instant::now() >= deadline {
            kill_group(child);
            reap(child, live);
            return normalize(None, None, false, true);
        }
        std::thread::sleep(Duration::from_millis(10));
    }
    let status = reap(child, live);
    let [a, b] = readers;
    let stdout = a.map(|r| r.join().unwrap_or_default()).unwrap_or_default();
    let stderr = b.map(|r| r.join().unwrap_or_default()).unwrap_or_default();
    let has_text = stdout.iter().any(|c| !c.is_ascii_whitespace() && *c != 0x0b);
    let output = if has_text { stdout } else { stderr };
    normalize(Some(&output), status.and_then(rc_of), false, false)
}

/// 프로브들을 **함께** 돌린다 → (이름, 결과)를 설정 순서로(같은 이름은 첫 자리에 뒤의 결과)
pub fn run_probes(probes: &[Probe], env: &[(String, String)], live: &Live) -> Vec<(String, ProbeResult)> {
    let results: Vec<ProbeResult> = std::thread::scope(|s| {
        let handles: Vec<_> = probes
            .iter()
            .map(|p| s.spawn(move || run_probe(p, env, &Shim::system(), live)))
            .collect();
        handles.into_iter().map(|h| h.join().unwrap_or_else(|_| normalize(None, None, false, true))).collect()
    });
    let mut out: Vec<(String, ProbeResult)> = Vec::new();
    for (p, r) in probes.iter().zip(results) {
        match out.iter_mut().find(|(n, _)| *n == p.name) {
            Some(slot) => slot.1 = r,
            None => out.push((p.name.clone(), r)),
        }
    }
    out
}

/// Python `str(v)` — 명세의 `env` 값과 목록 항목
fn py_str(v: &Value) -> String {
    match v {
        Value::Str(s) => s.clone(),
        Value::Null => "None".into(),
        Value::Bool(true) => "True".into(),
        Value::Bool(false) => "False".into(),
        Value::Int(n) => n.to_string(),
        Value::BigInt(s) => s.clone(),
        Value::Float(f) => json::py_float_repr(*f),
        other => json::dumps_sorted(other),
    }
}

fn strs(v: Option<&Value>) -> Vec<String> {
    match v {
        Some(Value::Array(items)) => items.iter().map(py_str).collect(),
        _ => Vec::new(),
    }
}

fn truthy_int(v: Option<&Value>) -> Option<i128> {
    v.and_then(Value::as_py_int).filter(|n| *n != 0)
}

/// 명세의 프로브 목록(Python: `argv` 가 있는 객체만)
pub fn probes_of(spec: &Value) -> Vec<Probe> {
    let Some(Value::Array(items)) = spec.get("probes") else { return Vec::new() };
    items
        .iter()
        .filter(|p| p.is_object() && matches!(p.get("argv"), Some(Value::Array(a)) if !a.is_empty()))
        .map(|p| Probe {
            name: p.get("name").map(py_str).unwrap_or_else(|| "None".into()),
            argv: strs(p.get("argv")),
            timeout_seconds: truthy_int(p.get("timeout_seconds")).unwrap_or(10).max(0) as u64, // mutcheck: rs-probe-default-timeout-zero
        })
        .collect()
}

/// 명세대로 이 프로세스의 환경에서 잰 보고 본문(Python `measure`) — 키 순서 그대로
pub fn measure(spec: &Value, env: &[(String, String)], host_key: &str, accept_any: bool, repos: &[String], host: Value, live: &Live) -> Vec<(&'static str, Value)> {
    let fingerprint: Vec<(String, Value)> = run_probes(&probes_of(spec), env, live)
        .into_iter()
        .map(|(name, r)| (name, json::object(vec![("state", Value::Str(r.state.into())), ("value", json::opt_str(r.value.as_deref()))])))
        .collect();
    let shim = Shim::system();
    let mut presets: Vec<(String, Value)> = Vec::new();
    if let Some(Value::Array(items)) = spec.get("presets") {
        for p in items {
            let Some(name) = p.get("name").and_then(Value::as_str).filter(|_| p.is_object()) else { continue };
            let passthrough = strs(p.get("env_passthrough"));
            let fixed: Vec<(String, String)> = match p.get("env") {
                Some(Value::Object(kv)) => kv.iter().map(|(k, v)| (k.clone(), py_str(v))).collect(),
                _ => Vec::new(),
            };
            let has = |list: &[(String, String)], k: &str| list.iter().any(|(n, _)| n == k);
            // 잡이 받을 환경 중 프리셋이 정하는 부분(Python `jobenv.job_env`) — PATH 를 정한다
            let mut job: Vec<(String, String)> =
                passthrough.iter().filter_map(|k| env.iter().find(|(n, _)| n == k).cloned()).collect();
            for (k, v) in &fixed {
                match job.iter_mut().find(|(n, _)| n == k) {
                    Some(slot) => slot.1 = v.clone(),
                    None => job.push((k.clone(), v.clone())),
                }
            }
            let path = job.iter().rev().find(|(k, _)| k == "PATH").map(|(_, v)| v.as_str());
            let (missing, workspace) = tools::measure_tools(&strs(p.get("requires")), path, &shim);
            let lacking: Vec<Value> = passthrough
                .iter()
                .filter(|n| !has(env, n) && !has(&fixed, n)) // mutcheck: rs-missing-passthrough-ignores-preset-env
                .map(|n| Value::Str(n.clone()))
                .collect();
            let list = |v: Vec<String>| Value::Array(v.into_iter().map(Value::Str).collect());
            // M7: 서버가 명세에 실은 절대 경로 가운데 이 컴퓨터에 없는 것. 있는지만 본다(실행 권한은
            // 보지 않는다). 문자열이 아닌 항목 · 목록이 아닌 `paths` 는 보지 않는다(Python 과 같다)
            let missing_paths: Vec<String> = match p.get("paths") {
                Some(Value::Array(items)) => items
                    .iter()
                    .filter_map(Value::as_str)
                    .filter(|x| !std::path::Path::new(x).exists())
                    .map(str::to_string)
                    .collect(),
                _ => Vec::new(),
            };
            let entry = json::object(vec![
                ("missing_tools", list(missing)),
                ("workspace_tools", list(workspace)),
                ("missing_passthrough", Value::Array(lacking)),
                ("missing_paths", list(missing_paths)),
            ]);
            match presets.iter_mut().find(|(n, _)| n == name) {
                Some(slot) => slot.1 = entry, // mutcheck: rs-caps-later-preset-dropped
                None => presets.push((name.to_string(), entry)),
            }
        }
    }
    vec![
        ("generation", spec.get("generation").cloned().unwrap_or(Value::Null)),
        ("host_key", Value::Str(host_key.into())),
        ("accept_any", Value::Bool(accept_any)),
        ("fingerprint", Value::Object(fingerprint)),
        ("presets", Value::Object(presets)),
        // M7: 이 워커 설정의 `[[repos]]` 이름들 — URL · 토큰은 선을 타지 않는다
        ("repos", Value::Array(repos.iter().cloned().map(Value::Str).collect())),
        // 서버 재시작 뒤에도 다음 보고가 호스트 사실을 다시 채운다(TD42)
        ("host", host),
    ]
}

/// 보고의 상태(Python `generation` · `probe_interval_seconds` · `_last_measured` · `_measure_lock`)
pub struct Reporter {
    pub live: Live,
    generation: Mutex<Option<String>>,
    interval: AtomicI64,
    last: Mutex<Option<f64>>,
    busy: AtomicBool,
}

impl Default for Reporter {
    fn default() -> Reporter {
        Reporter {
            live: Live::default(),
            generation: Mutex::new(None),
            interval: AtomicI64::new(PROBE_INTERVAL_DEFAULT),
            last: Mutex::new(None),
            busy: AtomicBool::new(false),
        }
    }
}

/// `measure_and_report` 에 넘기는 바깥 것
pub struct Inputs<'a> {
    pub client: &'a WorkerClient,
    pub env: &'a [(String, String)],
    pub host_key: &'a str,
    pub accept_any: bool,
    /// 이 워커 설정의 `[[repos]]` 이름들(M7 — 보고의 `repos`)
    pub repos: &'a [String],
    pub host: Value,
    /// 단조 시계 지금
    pub mono: f64,
    pub log: &'a dyn Fn(&str),
}

impl Reporter {
    /// 등록은 서버가 이 워커의 보고를 지우는 일이다 — 아직 이 세대로 보고하지 않았다고 둔다(M5n §19-5)
    pub fn forget_generation(&self) {
        *lock(&self.generation) = None; // mutcheck: rs-register-keeps-the-generation
    }

    pub fn generation(&self) -> Option<String> {
        lock(&self.generation).clone()
    }

    /// heartbeat 응답의 `generation` 을 보고 다시 잴 때인가(세대가 바뀌었거나 주기가 지났다). 세대를
    /// 안 보내는 서버(M5n 이전)에는 보고하지 않는다
    pub fn due(&self, heard: Option<&Value>, mono: f64) -> bool {
        let Some(heard) = heard.and_then(Value::as_str) else { return false };
        let interval = self.interval.load(Ordering::SeqCst) as f64;
        let late = lock(&self.last).is_none_or(|t| mono - t >= interval);
        lock(&self.generation).as_deref() != Some(heard) || late
    }

    pub fn measuring(&self) -> bool {
        self.busy.load(Ordering::SeqCst)
    }

    /// 명세를 받아 재고 보낸다. 세대가 그 사이 바뀌었으면(409) 한 번 더. 실패는 로그만 — 보고가 없는
    /// 워커는 any-capable 잡을 안 받을 뿐 pool 잡은 그대로 돈다(fail-closed). 이미 재는 중이면 거짓
    pub fn measure_and_report(&self, i: Inputs<'_>) -> bool {
        if self.busy.swap(true, Ordering::SeqCst) {
            return false;
        }
        struct Done<'a>(&'a AtomicBool);
        impl Drop for Done<'_> {
            fn drop(&mut self) {
                self.0.store(false, Ordering::SeqCst);
            }
        }
        let _done = Done(&self.busy);
        for attempt in 0..2 {
            let sent = i.client.spec().and_then(|spec| {
                let interval = truthy_int(spec.get("probe_interval_seconds")).unwrap_or(i128::from(PROBE_INTERVAL_DEFAULT));
                self.interval.store(interval as i64, Ordering::SeqCst);
                let body = measure(&spec, i.env, i.host_key, i.accept_any, i.repos, i.host.clone(), &self.live);
                i.client.post("/worker/capabilities", body, REQUEST_TIMEOUT).map(|_| spec)
            });
            match sent {
                Ok(spec) => {
                    let learned = match spec.get("generation") {
                        Some(Value::Str(s)) if !s.is_empty() => Some(s.clone()),
                        Some(v @ (Value::Int(_) | Value::Float(_) | Value::BigInt(_) | Value::Bool(true))) => Some(py_str(v)),
                        _ => None,
                    };
                    *lock(&self.generation) = learned;
                    *lock(&self.last) = Some(i.mono);
                    return true;
                }
                Err(e) if e.status == 409 && attempt == 0 => continue,
                Err(e) if e.status == 404 => {
                    (i.log)("capabilities: server does not take reports (older rcm)");
                    return false;
                }
                Err(e) => {
                    (i.log)(&format!("capabilities: {}", e.message));
                    return false;
                }
            }
        }
        false
    }

    /// exec 직전 — 측정이 돌고 있으면 `grace` 초까지 기다리고, 그래도 돌면 그 프로브를 끝낸다. exec
    /// 뒤에 부모가 바뀐 프로브가 남지 않게(§14 B질문13)
    pub fn release_probes(&self, grace: f64) {
        let until = Instant::now() + Duration::from_secs_f64(grace.max(0.0));
        while self.measuring() && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(20));
        }
        if self.measuring() {
            self.live.kill_probes(); // mutcheck: rs-exec-leaves-the-probes
        }
    }
}

/// 이 프로세스의 env(문자열만)
pub fn process_env() -> Vec<(String, String)> {
    std::env::vars_os()
        .filter_map(|(k, v)| Some((k.into_string().ok()?, v.into_string().ok()?)))
        .collect()
}

#[cfg(test)]
#[cfg_attr(windows, allow(dead_code))] // POSIX 만의 시험이 쓰는 도우미가 Windows 에서는 안 쓰인다
pub(crate) mod tests {
    // `#[cfg(unix)]` 가 붙은 시험 · 도우미는 POSIX 도구(sh · 신호 · 모드 · 심볼릭 링크)에 기댄다. 그 시험이
    // 지키는 규칙의 Windows 짝은 `#[cfg(windows)]` 시험이 따로 지킨다. 나머지는 두 OS 에서 같이 돈다
    use super::*;
    use crate::http::testserver::{json as answer, start};

    fn vector_group(key: &str) -> Vec<Value> {
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/worker/host.json");
        let doc = json::parse(&std::fs::read_to_string(path).unwrap()).unwrap();
        match doc.get(key) {
            Some(Value::Array(items)) => items.clone(),
            _ => panic!("no {key}"),
        }
    }

    /// 벡터 행의 `repos`(이 워커 설정의 `[[repos]]` 이름들) — 없으면 빈 목록
    fn row_repos(row: &Value) -> Vec<String> {
        match row.get("repos") {
            Some(Value::Array(items)) => items.iter().filter_map(Value::as_str).map(str::to_string).collect(),
            _ => Vec::new(),
        }
    }

    fn vector_rows() -> Vec<Value> {
        vector_group("probe_output")
    }

    fn unhex(s: &str) -> Vec<u8> {
        (0..s.len()).step_by(2).map(|i| u8::from_str_radix(&s[i..i + 2], 16).unwrap()).collect()
    }

    #[test]
    fn rw19_c_probe_output_is_normalized_like_python() {
        let rows = vector_rows();
        assert_eq!(rows.len(), 12);
        for c in rows {
            let out = c.get("output_hex").and_then(Value::as_str).map(unhex);
            let rc = c.get("returncode").and_then(Value::as_py_int).map(|n| n as i32);
            let got = normalize(out.as_deref(), rc, c.get("missing") == Some(&Value::Bool(true)), c.get("timed_out") == Some(&Value::Bool(true)));
            let want = c.get("expect").unwrap();
            assert_eq!(Some(got.state), want.get("state").and_then(Value::as_str), "{c:?}");
            assert_eq!(got.value.as_deref(), want.get("value").and_then(Value::as_str), "{c:?}");
        }
    }

    #[test]
    fn m8_invisible_format_characters_are_not_a_value_like_in_python() {
        // Python `core/capability._CONTROL` 이 서식 글자(범주 Cf: 폭 없는 글자 · bidi 표시 · BOM ·
        // 소프트 하이픈)도 뺀다. 그것만 찍은 프로브는 값이 없고, 섞이면 그 글자만 빠진다
        let only = "\u{200b} \u{feff}\n".as_bytes();
        assert_eq!(normalize(Some(only), Some(0), false, false).value.as_deref(), Some(""));
        let mixed = "Flutter\u{200b} 3.47\u{ad}.8\u{202e}\n".as_bytes();
        assert_eq!(normalize(Some(mixed), Some(0), false, false).value.as_deref(), Some("Flutter 3.47.8"));
    }

    #[test]
    fn m8_a_cut_at_120_characters_is_trimmed_like_in_python() {
        // 120 번째 글자가 빈칸이면 자른 뒤에 끝의 빈칸을 뗀다 — 같은 출력이 코디네이터와 워커에서 같은
        // 값이다(Python `normalize_probe_output` 도 자른 뒤에 `.strip()` 한다)
        let line = format!("{} tail\n", "a".repeat(119));
        let got = normalize(Some(line.as_bytes()), Some(0), false, false);
        assert_eq!(got.value.as_deref(), Some("a".repeat(119).as_str()));
    }

    #[cfg(unix)]
    #[test]
    fn rw19_c_the_report_is_the_bytes_python_measures() {
        // RW19 (c) — 벡터 `capabilities` 의 행마다 Python `RemoteWorker.measure`(워커 이름 build-02, 행의
        // env · 하드웨어 id · 호스트 사실)가 낸 보고 본문의 `json.dumps` 글과 Rust `measure` 의 본문이
        // 키 순서까지 바이트로 같다: 지문(정규화 · 시한 · 셸 없음 · 이름의 `str`), 프리셋마다
        // `missing_tools` · `workspace_tools` · `missing_passthrough`(같은 이름은 첫 자리에 뒤의 값),
        // `accept_any`, `host_key`, 명세가 비어도 같은 꼴. 머신과 무관한 입력만 쓴다(`/usr/bin:/bin` 의
        // `sh` · `env` · `printf` · `true`, 없는 이름) — 머신마다 다른 하드웨어 id · 호스트 사실은 행이 정한다
        let rows = vector_group("capabilities");
        assert_eq!(rows.len(), 4);
        for row in rows {
            let id = row.get("id").and_then(Value::as_str).unwrap().to_string();
            let env: Vec<(String, String)> = match row.get("env") {
                Some(Value::Object(kv)) => kv.iter().map(|(k, v)| (k.clone(), v.as_str().unwrap().to_string())).collect(),
                _ => panic!("{id}: no env"),
            };
            let key = crate::host::host_key_from(row.get("hardware_id").and_then(Value::as_str), "build-02");
            let accept_any = row.get("accept_any") == Some(&Value::Bool(true));
            let host = row.get("host").cloned().unwrap();
            let body = measure(row.get("spec").unwrap(), &env, &key, accept_any, &row_repos(&row), host, &Live::default());
            let got = crate::client::dumps(&json::object(body));
            assert_eq!(got, row.get("expect").and_then(Value::as_str).unwrap(), "{id}");
        }
    }

    #[cfg(unix)]
    #[test]
    fn pk80_the_paths_row_is_the_bytes_python_measures() {
        // PK80 — 벡터 `capabilities` 의 `paths` 행: 명세에 적힌 절대 경로 가운데 없는 것이
        // `missing_paths`, 이 워커의 `[[repos]]` 이름이 `repos` 다. 문자열이 아닌 항목 · 목록이 아닌
        // `paths` 는 보지 않는다. Python `RemoteWorker.measure` 가 낸 글과 바이트로 같다
        let rows = vector_group("capabilities");
        let row = rows.iter().find(|r| r.get("id").and_then(Value::as_str) == Some("paths")).expect("paths row");
        let env: Vec<(String, String)> = match row.get("env") {
            Some(Value::Object(kv)) => kv.iter().map(|(k, v)| (k.clone(), v.as_str().unwrap().to_string())).collect(),
            _ => panic!("no env"),
        };
        let key = crate::host::host_key_from(row.get("hardware_id").and_then(Value::as_str), "build-02");
        let host = row.get("host").cloned().unwrap();
        let body = measure(row.get("spec").unwrap(), &env, &key, true, &row_repos(row), host, &Live::default());
        let got = crate::client::dumps(&json::object(body));
        assert_eq!(got, row.get("expect").and_then(Value::as_str).unwrap());
    }

    pub(crate) fn path_env() -> Vec<(String, String)> {
        vec![("PATH".into(), "/usr/bin:/bin".into()), ("HOME".into(), "/h".into())]
    }

    fn probe(name: &str, argv: &[&str], timeout: u64) -> Probe {
        Probe { name: name.into(), argv: argv.iter().map(|s| s.to_string()).collect(), timeout_seconds: timeout }
    }

    #[cfg(unix)]
    #[test]
    fn rw19_c_probes_run_without_a_shell_on_the_given_path() {
        let env = path_env();
        let live = Live::default();
        let got = run_probes(
            &[
                probe("echo", &["echo", "v1.2", "x"], 5),
                probe("fails", &["sh", "-c", "echo err >&2; exit 3"], 5),
                probe("nothere", &["no-such-tool-rcmw"], 5),
                probe("abs", &["/bin/echo", "ok"], 5),
                probe("absmissing", &["/no/such/rcmw-tool"], 5),
                probe("env", &["sh", "-c", "echo $HOME:$RCMW_LEAK"], 5),
                probe("stderr", &["sh", "-c", "echo only-err >&2"], 5),
            ],
            &env,
            &live,
        );
        let map: std::collections::HashMap<_, _> = got.into_iter().collect();
        assert_eq!(map["echo"], ProbeResult { state: PROBE_OK, value: Some("v1.2 x".into()) });
        assert_eq!(map["fails"], ProbeResult { state: PROBE_ERROR, value: Some("exit 3".into()) });
        assert_eq!(map["nothere"].state, PROBE_MISSING);
        assert_eq!(map["abs"].value.as_deref(), Some("ok"));
        assert_eq!(map["absmissing"].state, PROBE_MISSING);
        // 이 프로세스의 env 를 물려주지 않는다 — 준 env 만
        assert_eq!(map["env"].value.as_deref(), Some("/h:"));
        assert_eq!(map["stderr"].value.as_deref(), Some("only-err"));
        // 상대 이름을 이 프로세스의 PATH 로 찾지 않는다
        let none = run_probes(&[probe("echo", &["echo", "x"], 5)], &[("PATH".into(), String::new())], &live);
        assert_eq!(none[0].1.state, PROBE_MISSING);
    }

    #[cfg(unix)]
    #[test]
    fn rw19_c_a_clt_shim_probe_is_missing_without_running_it() {
        // RW19 (c) · 결정 246 — CLT 가 없는 macOS 의 `/usr/bin` shim(실행 파일에 `libxcselect`)을 가리키는
        // 프로브는 띄우지 않고 missing 이다. 띄우면 설치 대화상자가 뜬다. 같은 파일도 CLT 가 깔렸으면 돈다
        let d = std::env::temp_dir().join(format!("rcmw-probe-shim-{}-{}", std::process::id(), crate::client::session_id()));
        let shimdir = d.join("usr-bin");
        std::fs::create_dir_all(&shimdir).unwrap();
        let marker = d.join("ran");
        let fake = shimdir.join("clang");
        std::fs::write(&fake, format!("#!/bin/sh\n# libxcselect\n/usr/bin/touch {}\necho 17\n", marker.display())).unwrap();
        std::fs::set_permissions(&fake, std::os::unix::fs::PermissionsExt::from_mode(0o755)).unwrap();
        let env = vec![("PATH".to_string(), shimdir.display().to_string())];
        let live = Live::default();
        let no = || false;
        let shim = Shim { dir: format!("{}/", shimdir.display()), platform: "darwin".into(), clt_installed: &no };
        for argv in [vec!["clang".to_string()], vec![fake.display().to_string()]] {
            let p = Probe { name: "cc".into(), argv, timeout_seconds: 5 };
            assert_eq!(run_probe(&p, &env, &shim, &live).state, PROBE_MISSING);
        }
        assert!(!marker.exists(), "the shim was run");
        let yes = || true;
        let installed = Shim { clt_installed: &yes, ..shim };
        let p = Probe { name: "cc".into(), argv: vec!["clang".into()], timeout_seconds: 5 };
        assert_eq!(run_probe(&p, &env, &installed, &live).value.as_deref(), Some("17"));
        assert!(marker.exists());
        let _ = std::fs::remove_dir_all(&d);
    }

    #[cfg(unix)]
    fn alive(pid: i32) -> bool {
        // SAFETY: 신호 0 은 존재만 본다
        unsafe { libc::kill(pid, 0) == 0 }
    }

    #[cfg(unix)]
    #[test]
    fn rw19_c_a_probe_past_its_timeout_is_killed_with_its_grandchildren() {
        let dir = std::env::temp_dir().join(format!("rcmw-probe-{}-{}", std::process::id(), crate::client::session_id()));
        std::fs::create_dir_all(&dir).unwrap();
        let pidfile = dir.join("child.pid");
        let script = format!("sleep 60 & echo $! > {}; wait", pidfile.display());
        let started = Instant::now();
        let got = run_probes(&[probe("slow", &["sh", "-c", &script], 1)], &path_env(), &Live::default());
        assert_eq!(got[0].1.state, PROBE_TIMEOUT);
        assert!(started.elapsed() < Duration::from_secs(30));
        let pid: i32 = std::fs::read_to_string(&pidfile).unwrap().trim().parse().unwrap();
        let until = Instant::now() + Duration::from_secs(10);
        while alive(pid) && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(20));
        }
        assert!(!alive(pid), "the probe's grandchild {pid} outlived its timeout");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[cfg(unix)]
    #[test]
    fn rw19_c_measure_reports_the_presets_on_the_job_environment() {
        let spec = json::parse(
            r#"{"generation": "g1", "probe_interval_seconds": 30,
                "probes": [{"name": "sh", "argv": ["sh", "-c", "echo 1"], "timeout_seconds": 5}, {"name": "noargv", "argv": []}],
                "presets": [
                  {"name": "a", "requires": ["sh", "no-such-tool-rcmw", "/no/such/abs"], "env_passthrough": ["PATH", "JAVA_HOME", "GIVEN"], "env": {"GIVEN": 1}},
                  {"name": "rel", "requires": ["env", "tool"], "env_passthrough": [], "env": {"PATH": "tools:/usr/bin"}},
                  {"name": "nopath", "requires": ["sh"], "env_passthrough": [], "env": {}},
                  {"bad": true}
                ]}"#,
        )
        .unwrap();
        let body = measure(&spec, &path_env(), "abcd", true, &["app".to_string()], Value::Null, &Live::default());
        let keys: Vec<&str> = body.iter().map(|(k, _)| *k).collect();
        assert_eq!(keys, ["generation", "host_key", "accept_any", "fingerprint", "presets", "repos", "host"]);
        let doc = Value::Object(body.into_iter().map(|(k, v)| (k.to_string(), v)).collect());
        let text = json::dumps_sorted(&doc);
        assert_eq!(doc.get("generation"), Some(&Value::Str("g1".into())));
        assert!(text.contains(r#""fingerprint": {"sh": {"state": "ok", "value": "1"}}"#), "{text}");
        let presets = doc.get("presets").unwrap();
        let a = presets.get("a").unwrap();
        assert_eq!(json::dumps_sorted(a), r#"{"missing_passthrough": ["JAVA_HOME"], "missing_paths": [], "missing_tools": ["no-such-tool-rcmw", "/no/such/abs"], "workspace_tools": []}"#);
        // PATH 의 상대 항목이 있으면 못 찾은 도구는 「작업 공간에 있을지 모른다」
        assert_eq!(json::dumps_sorted(presets.get("rel").unwrap()), r#"{"missing_passthrough": [], "missing_paths": [], "missing_tools": [], "workspace_tools": ["tool"]}"#);
        // 잡 환경에 PATH 가 없으면 빈 PATH — 이 프로세스의 PATH 로 물러나지 않는다
        assert_eq!(json::dumps_sorted(presets.get("nopath").unwrap()), r#"{"missing_passthrough": [], "missing_paths": [], "missing_tools": ["sh"], "workspace_tools": []}"#);
    }

    #[test]
    fn rw19_c_the_report_retries_a_409_once_and_learns_the_generation() {
        let srv = start(|req, n| {
            let line = req.request_line().to_string();
            Some(if line.starts_with("GET /worker/spec") {
                answer(200, r#"{"generation": "g2", "probe_interval_seconds": 7, "probes": [], "presets": []}"#)
            } else if n == 1 {
                answer(409, r#"{"error": "generation changed"}"#)
            } else {
                answer(200, "{}")
            })
        });
        let client = WorkerClient::new(&srv.url(), "tok").unwrap();
        let r = Reporter::default();
        let logs = Mutex::new(Vec::new());
        let log = |l: &str| logs.lock().unwrap().push(l.to_string());
        let inputs = || Inputs { client: &client, env: &[], host_key: "k", accept_any: false, repos: &[], host: Value::Null, mono: 100.0, log: &log };
        assert!(r.due(Some(&Value::Str("g2".into())), 100.0));
        assert!(r.measure_and_report(inputs()));
        let lines: Vec<String> = srv.requests().iter().map(|q| q.request_line().to_string()).collect();
        assert_eq!(lines.iter().filter(|l| l.starts_with("POST /worker/capabilities")).count(), 2, "{lines:?}");
        assert_eq!(r.generation().as_deref(), Some("g2"));
        assert!(!r.due(Some(&Value::Str("g2".into())), 106.0));
        assert!(r.due(Some(&Value::Str("g2".into())), 107.0), "the interval from the spec was not kept");
        assert!(r.due(Some(&Value::Str("g3".into())), 101.0));
        assert!(!r.due(None, 1e9), "a server without generations got a report");
        r.forget_generation();
        assert!(r.due(Some(&Value::Str("g2".into())), 101.0));
        assert!(logs.lock().unwrap().is_empty());
    }

    #[cfg(unix)]
    #[test]
    fn rw19_c_rw21_the_exec_ends_a_probe_still_running_after_grace() {
        // RW19 (c) · RW21 — 다시 실행 직전에 측정이 grace 를 넘겨 돌면 그 프로브 그룹을 끝내고, 그 뒤로는
        // 새 프로브를 띄우지 않는다(exec 뒤에 부모가 바뀐 프로브가 남지 않게, §14 B질문13)
        let r = std::sync::Arc::new(Reporter::default());
        let r2 = r.clone();
        r.busy.store(true, Ordering::SeqCst); // 측정 중
        let worker = std::thread::spawn(move || run_probes(&[probe("slow", &["sleep", "60"], 60)], &path_env(), &r2.live));
        let until = Instant::now() + Duration::from_secs(10);
        while lock(&r.live.st).1.is_empty() && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(10));
        }
        assert!(!lock(&r.live.st).1.is_empty(), "the probe did not start");
        let started = Instant::now();
        r.release_probes(0.2);
        let got = worker.join().unwrap();
        assert_eq!(got[0].1, ProbeResult { state: PROBE_ERROR, value: Some("exit -9".into()) }, "the probe group was not killed");
        assert!(started.elapsed() < Duration::from_secs(30), "the probe outlived the exec");
        let after = run_probes(&[probe("echo", &["echo", "x"], 5)], &path_env(), &r.live);
        assert_eq!(after[0].1.state, PROBE_TIMEOUT, "a probe started after the exec was decided");
    }

    #[cfg(unix)]
    #[test]
    fn p6_t4_a_probe_leaves_the_live_list_before_its_leader_is_reaped() {
        // P6-1 T4 — 우두머리를 거두면(pid 를 놓으면) 그 pgid 는 다시 쓰일 수 있다. 거둔 뒤에도 목록에
        // 남아 있으면 그사이 kill_probes 가 남의 그룹을 죽인다. 바로 끝난 프로브와 시한을 넘긴 프로브
        // 모두, 거두는 순간 그 pgid 는 목록에 없다
        let live = Live::default();
        let got = run_probes(&[probe("quick", &["true"], 5), probe("slow", &["sleep", "30"], 1)], &path_env(), &live);
        assert_eq!(got.len(), 2);
        assert_eq!(got[1].1.state, PROBE_TIMEOUT);
        assert_eq!(*lock(&live.reaped), vec![false, false], "a reaped leader's pgid was still in the kill list");
        assert!(lock(&live.st).1.is_empty());
    }

    #[test]
    fn rw19_c_an_old_server_without_reports_is_one_line() {
        let srv = start(|req, _| {
            Some(if req.request_line().starts_with("GET") { answer(200, "{}") } else { answer(404, r#"{"error": "not found"}"#) })
        });
        let client = WorkerClient::new(&srv.url(), "tok").unwrap();
        let r = Reporter::default();
        let logs = Mutex::new(Vec::new());
        let log = |l: &str| logs.lock().unwrap().push(l.to_string());
        let ok = r.measure_and_report(Inputs { client: &client, env: &[], host_key: "k", accept_any: true, repos: &[], host: Value::Null, mono: 1.0, log: &log });
        assert!(!ok);
        assert_eq!(*logs.lock().unwrap(), vec!["capabilities: server does not take reports (older rcm)".to_string()]);
    }

    // ── Windows 의 프로브(M17 R2) ───────────────────────────────────────────────

    #[cfg(windows)]
    fn win_env() -> Vec<(String, String)> {
        process_env()
    }

    #[cfg(windows)]
    #[test]
    fn wm74_a_probe_runs_without_a_shell_on_the_jobs_path_on_windows() {
        let r = run_probe(&probe("ver", &["cmd", "/c", "echo", "1.2.3"], 30), &win_env(), &Shim::system(), &Live::default());
        assert_eq!((r.state, r.value.as_deref()), (PROBE_OK, Some("1.2.3")), "{r:?}");
        let r = run_probe(&probe("no", &["no-such-tool-rcmw"], 5), &win_env(), &Shim::system(), &Live::default());
        assert_eq!(r.state, PROBE_MISSING);
        // 이 프로세스의 PATH 로 물러나지 않는다 — 잡의 PATH 가 비면 없다
        let r = run_probe(&probe("cmd", &["cmd", "/c", "echo", "x"], 5), &[("PATH".into(), String::new())], &Shim::system(), &Live::default());
        assert_eq!(r.state, PROBE_MISSING);
        let r = run_probe(&probe("fail", &["cmd", "/c", "exit 3"], 30), &win_env(), &Shim::system(), &Live::default());
        assert_eq!((r.state, r.value.as_deref()), (PROBE_ERROR, Some("exit 3")), "{r:?}");
    }

    #[cfg(windows)]
    #[test]
    fn wm75_a_probe_past_its_time_ends_with_its_whole_job_on_windows() {
        let live = Live::default();
        let began = Instant::now();
        let r = run_probe(&probe("slow", &["cmd", "/c", "ping -n 60 127.0.0.1 > nul"], 1), &win_env(), &Shim::system(), &live);
        assert_eq!(r.state, PROBE_TIMEOUT, "{r:?}");
        assert!(began.elapsed() < Duration::from_secs(15), "{:?}", began.elapsed());
        assert!(lock(&live.st).1.is_empty(), "the probe is still listed");
        assert_eq!(*lock(&live.reaped).first().unwrap(), false, "the probe was reaped while it was still listed");
    }

    #[cfg(windows)]
    #[test]
    fn wm75_ending_the_probes_stops_one_that_is_running_and_launches_no_more() {
        let live = std::sync::Arc::new(Live::default());
        let l2 = live.clone();
        let t = std::thread::spawn(move || {
            run_probe(&probe("slow", &["cmd", "/c", "ping -n 60 127.0.0.1 > nul"], 60), &win_env(), &Shim::system(), &l2)
        });
        let until = Instant::now() + Duration::from_secs(10);
        while lock(&live.st).1.is_empty() && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(10));
        }
        assert_eq!(live.kill_probes(), 1);
        let r = t.join().unwrap();
        assert_ne!(r.state, PROBE_OK, "{r:?}");
        let r = run_probe(&probe("late", &["cmd", "/c", "echo", "x"], 30), &win_env(), &Shim::system(), &live);
        assert_eq!(r.state, PROBE_TIMEOUT, "no probe starts once the worker is about to restart");
    }
}
