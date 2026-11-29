//! `rcmw run` — 원격 워커 프로세스(M5u PR4, Python `remote_worker.RemoteWorker` 의 짝).
//!
//! 앞단 `rcm worker` 가 검사한 설정을 넘기기 fd 로 받는다(§4.4). 이 판은 기동까지다: 넘기기 읽기,
//! 기동 등록과 그 거절 표(벡터 `refused` 의 register 행), 버전 409 의 다시 실행(RL13 · RL32 ·
//! 결정 393). 잡 고리(heartbeat · claim · 자재화 · 러너 · 보내기 · 감시 틱)는 다음 라운드가 잇는다.
//!
//! 끝낼 때의 줄은 Python `cmd_worker` 처럼 `rcm: <문장>` 이고 워커 로그 줄은 `[rcm worker] <문장>`
//! 이다 — e2e 가 같은 글을 단언한다(벡터 `log_contract`).

use std::ffi::OsString;
use std::io::Write;
use std::time::{Duration, SystemTime, UNIX_EPOCH};

use crate::client::{ClientError, WorkerClient};
use crate::handoff::{self, Handoff};
use crate::outbox::json::Value;
use crate::restart;

/// Python `remote_worker.FENCED`
pub const FENCED: &str = "replaced by a newer worker process with the same token — stopping";
/// 옛 서버(프로토콜 1)의 종료 코드(Python `EXIT_PROTOCOL`)
pub const EXIT_PROTOCOL: i32 = 3;
/// 기동 등록이 닿지 않을 때 다시 해 보는 간격(Python `REGISTER_RETRY_SECONDS`)
pub const REGISTER_RETRY: Duration = Duration::from_secs(5);
/// 버전 글의 상한(Python `follow.VERSION_MAX`)
pub const VERSION_MAX: usize = 64;

/// 끝내는 이유 — 메시지(있으면 `rcm: ` 를 붙여 stderr)와 종료 코드
#[derive(Debug, Clone, PartialEq)]
pub struct Exit {
    pub code: i32,
    pub message: String,
}

impl Exit {
    pub fn new(code: i32, message: impl Into<String>) -> Exit {
        Exit { code, message: message.into() }
    }
}

/// 워커 로그 한 줄(`[rcm worker] …`)
pub fn log_line(msg: &str) {
    let mut err = std::io::stderr().lock();
    let _ = writeln!(err, "[rcm worker] {msg}");
    let _ = err.flush();
}

/// Python `follow.valid_version` — `[0-9]+(\.[0-9]+)*([.+-][0-9A-Za-z]+)*`, 64자 이하
pub fn valid_version(v: &str) -> bool {
    if v.is_empty() || v.len() > VERSION_MAX {
        return false;
    }
    let b = v.as_bytes();
    let mut i = 0;
    let digits = |i: &mut usize| {
        let s = *i;
        while *i < b.len() && b[*i].is_ascii_digit() {
            *i += 1;
        }
        *i > s
    };
    if !digits(&mut i) {
        return false;
    }
    // (\.[0-9]+)* — 다음이 '.' 이고 그 뒤가 숫자들이면 먹는다. 아니면 꼬리 갈래로 넘긴다
    while i < b.len() && b[i] == b'.' {
        let mut j = i + 1;
        if digits(&mut j) && (j == b.len() || matches!(b[j], b'.' | b'+' | b'-')) {
            i = j;
        } else {
            break;
        }
    }
    // ([.+-][0-9A-Za-z]+)*
    while i < b.len() {
        if !matches!(b[i], b'.' | b'+' | b'-') {
            return false;
        }
        let s = i + 1;
        let mut j = s;
        while j < b.len() && b[j].is_ascii_alphanumeric() {
            j += 1;
        }
        if j == s {
            return false;
        }
        i = j;
    }
    true
}

/// 기동에 필요한 바깥 것 — 시험은 가짜를 준다
pub struct StartEnv<'a> {
    /// `RCM_WORKER_RESTARTED_AT` 의 값
    pub restarted_at: Option<String>,
    /// 지금(epoch 초)
    pub now: f64,
    /// exec 할 env
    pub environ: Vec<(OsString, OsString)>,
    pub execve: restart::Execve<'a>,
    pub log: &'a mut dyn FnMut(&str),
    /// 닿지 않을 때 기다림. true 면 멈춤 신호를 받았다
    pub wait: &'a mut dyn FnMut(Duration) -> bool,
}

/// 버전 409 의 `server_version` 이 형식 검사를 지나고 이 빌드와 다르면 그 값(Python
/// `_raise_for_version`). 틀린 값은 로그 한 줄 뒤 None — 평범한 409 로 끝난다
fn follow_version(e: &ClientError, log: &mut dyn FnMut(&str)) -> Option<String> {
    let v = e.body.get("server_version")?;
    if *v == Value::Null {
        return None;
    }
    match v.as_str() {
        Some(s) if valid_version(s) => (s != crate::VERSION).then(|| s.to_string()),
        _ => {
            log("ignoring a malformed server_version from the server");
            None
        }
    }
}

/// 기동 등록이 버전 409 를 받았다(M5q ②, 결정 393). 따라가면 `restart` 로 exec 한다 — 돌아오면
/// 실패라 `restart failed` 와 종료 1. 따라가지 않으면 409 문장(+ 이유 꼬리)과 종료 2
fn follow_409(h: &Handoff, e: &ClientError, version: &str, env: &mut StartEnv) -> Exit {
    if !h.following {
        let msg = match &h.follow_tail {
            Some(tail) if !tail.is_empty() => format!("{} · {tail}", e.message),
            _ => e.message.clone(),
        };
        return Exit::new(2, msg);
    }
    if restart::window_open(env.restarted_at.as_deref(), env.now) {
        // 300초 안에 이미 다시 실행했다 — 고리를 막고 감독자에게 맡긴다
        return Exit::new(2, format!("{} · not following: already following v{}", e.message, crate::VERSION));
    }
    (env.log)(&format!("register: server runs v{version} — following"));
    let err = restart::exec(&h.restart, &env.environ, env.now as u64, env.execve); // mutcheck: rs-m5q-worker-follow-not-a-worker-exit
    (env.log)(&format!("restart failed: {}", strerror(&err)));
    Exit::new(1, "")
}

/// Python `OSError.strerror` 꼴(`No such file or directory`)
fn strerror(e: &std::io::Error) -> String {
    crate::outbox::strerror(e).unwrap_or_else(|| e.to_string())
}

/// 기동 등록(Python `RemoteWorker.register` 의 거절 표 + `cmd_worker` 의 `WorkerFollow`).
/// 성공하면 등록 답. 끝내야 하면 `Exit`. 따라가야 하면 `restart` 로 exec 하고 돌아오지 않는다
pub fn start_register(client: &WorkerClient, h: &Handoff, name: &str, env: &mut StartEnv) -> Result<Value, Exit> {
    loop {
        match client.register(&h.pool, h.lanes, Some(name), crate::VERSION, None, &[], &[]) {
            Ok(out) => return Ok(out),
            Err(e) => {
                if e.status == 409 && e.code() == Some("session_fenced") {
                    return Err(Exit::new(0, FENCED));
                }
                if e.status == 409 && e.code() == Some("protocol_required") {
                    return Err(Exit::new(EXIT_PROTOCOL, e.message));
                }
                if e.status == 403 {
                    return Err(Exit::new(2, format!("{} (rcm token add NAME --worker on the server)", e.message)));
                }
                if e.status == 401 {
                    return Err(Exit::new(2, format!("{} — set RCM_WORKER_TOKEN", e.message)));
                }
                if e.status == 409 {
                    if let Some(version) = follow_version(&e, env.log) {
                        return Err(follow_409(h, &e, &version, env));
                    }
                }
                if e.status != 0 {
                    // 3xx 도 여기 — 따르지 않고(Q11 (a)) 그 상태의 거절로 끝난다(Python 의 5xx 와 같은 자리)
                    return Err(Exit::new(2, e.message));
                }
                (env.log)(&format!("register: {} — retrying in {}s", e.message, REGISTER_RETRY.as_secs()));
                if (env.wait)(REGISTER_RETRY) {
                    return Err(Exit::new(0, "stopped before registering"));
                }
            }
        }
    }
}

fn epoch_now() -> f64 {
    SystemTime::now().duration_since(UNIX_EPOCH).map(|d| d.as_secs_f64()).unwrap_or(0.0)
}

fn short_hostname() -> String {
    let mut buf = [0u8; 256];
    // SAFETY: 버퍼 길이를 넘기지 않는다
    if unsafe { libc::gethostname(buf.as_mut_ptr().cast(), buf.len()) } != 0 {
        return String::new();
    }
    let end = buf.iter().position(|b| *b == 0).unwrap_or(buf.len());
    let name = String::from_utf8_lossy(&buf[..end]).to_string();
    name.split('.').next().unwrap_or("").to_string()
}

fn finish(exit: Exit) -> i32 {
    if !exit.message.is_empty() {
        let mut err = std::io::stderr().lock();
        let _ = writeln!(err, "rcm: {}", exit.message);
        let _ = err.flush();
    }
    exit.code
}

/// `rcmw run --handoff-fd <n> -- <앞단 argv…>` 의 몸통. 종료 코드를 돌려준다
pub fn main(args: &[String]) -> i32 {
    let fd = match handoff::parse_args(args) {
        Ok(fd) => fd,
        Err(e) => return finish(Exit::new(2, e)),
    };
    // 읽고 곧바로 닫는다 — 잡 프로세스가 이 fd 를 물려받지 않는다(RW7)
    let h = match handoff::read_fd(fd).and_then(|t| handoff::parse(&t)) {
        Ok(h) => h,
        Err(e) => return finish(Exit::new(2, e)),
    };
    let mut client = match WorkerClient::new(&h.server, &h.token) {
        Ok(c) => c,
        Err(e) => return finish(Exit::new(2, e)),
    };
    client.pool = Some(h.pool.clone());
    let name = if h.name.is_empty() { short_hostname() } else { h.name.clone() };
    let mut log = |m: &str| log_line(m);
    let mut execve = |p: &std::ffi::CString, a: &[std::ffi::CString], e: &[std::ffi::CString]| restart::real_execve(p, a, e);
    let mut wait = |d: Duration| {
        std::thread::sleep(d);
        false
    };
    let mut env = StartEnv {
        restarted_at: std::env::var("RCM_WORKER_RESTARTED_AT").ok(),
        now: epoch_now(),
        environ: std::env::vars_os().collect(),
        execve: &mut execve,
        log: &mut log,
        wait: &mut wait,
    };
    match start_register(&client, &h, &name, &mut env) {
        Ok(_) => {
            // 잡 고리는 다음 라운드(M5u PR4 진행 중) — 등록까지만 하고 그렇다고 말한다
            finish(Exit::new(1, "rcmw run: registered; the Rust job loop is not in this build yet"))
        }
        Err(exit) => finish(exit),
    }
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::http::testserver::{json as answer, start};
    use crate::outbox::json;
    use std::ffi::CString;
    use std::io;

    fn handoff(server: &str, following: bool) -> Handoff {
        let text = format!(
            concat!(
                r#"{{"accept_any": true, "data_dir": "/tmp/rcmw-w", "follow_tail": null, "following": {}, "#,
                r#""git_fetch_timeout_seconds": 600, "grace_seconds": 10, "#,
                r#""host": {{"gpu": "auto", "history_samples": 60, "interval_seconds": 5, "top_processes": 5}}, "#,
                r#""keep_workspace_on_failure": true, "lanes": 1, "name": "build-02", "once": false, "#,
                r#""pool": "mac", "python": "3.11.15", "repos": [], "#,
                r#""restart": {{"argv": ["/py", "-P", "-c", "boot", "worker", "--config", "w.toml"], "#,
                r#""drop_env": ["RCM_FOLLOWED"], "stamp_env": "RCM_WORKER_RESTARTED_AT"}}, "#,
                r#""server": "{}", "server_name": "", "token": "tok"}}"#
            ),
            following, server
        );
        handoff::parse(&text).unwrap()
    }

    struct Run {
        exit: Result<Value, Exit>,
        logs: Vec<String>,
        execs: Vec<(String, Vec<String>, Vec<String>)>,
        waits: usize,
    }

    fn run_start(url: &str, following: bool, restarted_at: Option<&str>, exec_fails: bool, stop_after_waits: usize) -> Run {
        let client = WorkerClient::new(url, "tok").unwrap();
        let h = handoff(url, following);
        let mut logs = Vec::new();
        let mut execs = Vec::new();
        let mut waits = 0usize;
        let exit = {
            let mut log = |m: &str| logs.push(m.to_string());
            let mut execve = |p: &CString, a: &[CString], e: &[CString]| {
                let s = |c: &CString| c.to_str().unwrap().to_string();
                execs.push((s(p), a.iter().map(s).collect(), e.iter().map(s).collect()));
                if exec_fails { io::Error::from_raw_os_error(libc::ENOENT) } else { io::Error::other("fake exec returned") }
            };
            let mut wait = |_: Duration| {
                waits += 1;
                waits >= stop_after_waits
            };
            let mut env = StartEnv {
                restarted_at: restarted_at.map(str::to_string),
                now: 1_000_000.0,
                environ: vec![("HOME".into(), "/h".into()), ("RCM_FOLLOWED".into(), "x".into())],
                execve: &mut execve,
                log: &mut log,
                wait: &mut wait,
            };
            start_register(&client, &h, "build-02", &mut env)
        };
        Run { exit, logs, execs, waits }
    }

    fn vector_rows() -> Vec<Value> {
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/worker/refused.json");
        let doc = json::parse(&std::fs::read_to_string(path).unwrap()).unwrap();
        match doc.get("cases").unwrap() {
            Value::Array(items) => items
                .iter()
                .filter(|c| c.get("input").and_then(|i| i.get("kind")).and_then(Value::as_str) == Some("register"))
                .cloned()
                .collect(),
            _ => panic!(),
        }
    }

    #[test]
    fn rw11_the_register_rows_of_the_refused_vector() {
        let rows = vector_rows();
        assert!(rows.len() >= 8, "{}", rows.len());
        for row in rows {
            let input = row.get("input").unwrap();
            let status = input.get("status").and_then(Value::as_py_int).unwrap() as u16;
            let message = input.get("message").and_then(Value::as_str).unwrap().to_string();
            let mut body = match input.get("body") {
                Some(Value::Object(items)) => items.clone(),
                _ => Vec::new(),
            };
            body.insert(0, ("error".into(), Value::Str(message)));
            let text = crate::client::dumps(&Value::Object(body));
            let srv = start(move |_, _| Some(answer(status, &text)));
            let got = run_start(&srv.url(), true, None, false, 1);
            let want = row.get("expect").unwrap();
            let id = row.get("id").and_then(Value::as_str).unwrap();
            let exit = got.exit.expect_err(id);
            assert_eq!(i128::from(exit.code), want.get("exit").and_then(Value::as_py_int).unwrap(), "{id}");
            assert_eq!(exit.message, want.get("message").and_then(Value::as_str).unwrap(), "{id}");
            assert!(got.execs.is_empty(), "{id}");
        }
    }

    #[test]
    fn rl13_version_409_while_following_execs_the_restart() {
        let srv = start(|_, _| Some(answer(409, r#"{"error": "server runs 9.9.9", "server_version": "9.9.9"}"#)));
        let got = run_start(&srv.url(), true, None, false, 1);
        assert_eq!(got.execs.len(), 1);
        let (path, argv, env) = &got.execs[0];
        assert_eq!(path, "/py");
        assert_eq!(argv, &["/py", "-P", "-c", "boot", "worker", "--config", "w.toml"]);
        assert_eq!(env, &["HOME=/h", "RCM_WORKER_RESTARTED_AT=1000000"]);
        assert!(got.logs.contains(&"register: server runs v9.9.9 — following".to_string()), "{:?}", got.logs);
        // 가짜 exec 가 돌아왔다 — 진짜라면 실패다: restart failed 와 종료 1
        let exit = got.exit.unwrap_err();
        assert_eq!(exit.code, 1);
        assert!(got.logs.iter().any(|l| l.starts_with("restart failed: ")), "{:?}", got.logs);
    }

    #[test]
    fn rl32_version_409_without_following_ends_with_its_message() {
        let srv = start(|_, _| Some(answer(409, r#"{"error": "server runs 9.9.9", "server_version": "9.9.9"}"#)));
        let got = run_start(&srv.url(), false, None, false, 1);
        assert!(got.execs.is_empty());
        assert_eq!(got.exit.unwrap_err(), Exit::new(2, "server runs 9.9.9"));
    }

    #[test]
    fn rl32_version_409_right_after_a_restart_does_not_loop() {
        let srv = start(|_, _| Some(answer(409, r#"{"error": "server runs 9.9.9", "server_version": "9.9.9"}"#)));
        let got = run_start(&srv.url(), true, Some("999900"), false, 1);
        assert!(got.execs.is_empty());
        let want = format!("server runs 9.9.9 · not following: already following v{}", crate::VERSION);
        assert_eq!(got.exit.unwrap_err(), Exit::new(2, want));
    }

    #[test]
    fn rl32_a_malformed_or_same_server_version_is_the_plain_409() {
        for (v, logged) in [("\"x y\"", true), (&format!("\"{}\"", crate::VERSION)[..], false), ("5", true)] {
            let text = format!(r#"{{"error": "version mismatch", "server_version": {v}}}"#);
            let srv = start(move |_, _| Some(answer(409, &text)));
            let got = run_start(&srv.url(), true, None, false, 1);
            assert!(got.execs.is_empty());
            assert_eq!(got.exit.unwrap_err(), Exit::new(2, "version mismatch"));
            assert_eq!(got.logs.contains(&"ignoring a malformed server_version from the server".to_string()), logged);
        }
    }

    #[test]
    fn rl13_a_failed_restart_exec_is_exit_one() {
        let srv = start(|_, _| Some(answer(409, r#"{"error": "x", "server_version": "9.9.9"}"#)));
        let got = run_start(&srv.url(), true, None, true, 1);
        assert_eq!(got.exit.unwrap_err().code, 1);
        assert!(got.logs.iter().any(|l| l.starts_with("restart failed: ")), "{:?}", got.logs);
    }

    #[test]
    fn rw11_an_unreachable_server_is_retried_every_five_seconds() {
        let port = {
            let l = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
            l.local_addr().unwrap().port()
        };
        let got = run_start(&format!("http://127.0.0.1:{port}"), true, None, false, 3);
        assert_eq!(got.waits, 3);
        assert_eq!(got.exit.unwrap_err(), Exit::new(0, "stopped before registering"));
        assert_eq!(got.logs.len(), 3);
        assert!(got.logs[0].starts_with("register: cannot reach "), "{:?}", got.logs);
        assert!(got.logs[0].ends_with(" — retrying in 5s"), "{:?}", got.logs);
    }

    #[test]
    fn rw11_a_redirect_at_register_ends_like_a_refusal_and_is_not_followed() {
        let other = start(|_, _| Some(answer(200, "{}")));
        let loc = other.url();
        let srv = start(move |_, _| Some(format!("HTTP/1.1 301 X\r\nLocation: {loc}\r\nContent-Length: 0\r\n\r\n").into_bytes()));
        let got = run_start(&srv.url(), true, None, false, 1);
        assert_eq!(got.exit.unwrap_err(), Exit::new(2, crate::client::redirect_line(301)));
        assert_eq!(*other.connections.lock().unwrap(), 0);
    }

    #[test]
    fn rw35_register_carries_worker_impl_and_succeeds() {
        let srv = start(|_, _| Some(answer(200, r#"{"name": "build-02", "heartbeat_seconds": 5}"#)));
        let got = run_start(&srv.url(), true, None, false, 1);
        let out = got.exit.unwrap();
        assert_eq!(out.get("name").and_then(Value::as_str), Some("build-02"));
        let body = String::from_utf8(srv.requests()[0].body.clone()).unwrap();
        assert!(body.ends_with(r#", "worker_impl": "rust"}"#), "{body}");
        assert!(body.contains(&format!(r#""version": "{}""#, crate::VERSION)), "{body}");
    }

    #[test]
    fn rw21_valid_version_is_pythons() {
        for ok in ["0.13.0", "1", "1.2.3-rc1", "1.2+local.5", "10.0.0.dev3"] {
            assert!(valid_version(ok), "{ok}");
        }
        for bad in ["", "v1", "1.", "1..2", "1.2 ", "x", "1-", &"1".repeat(65)] {
            assert!(!valid_version(bad), "{bad}");
        }
    }
}
