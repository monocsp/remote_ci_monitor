//! 다시 실행(M5u 결정 393, F56) — 드레인이 끝났을 때와 기동 등록이 버전 409 를 받았을 때.
//!
//! Rust 는 인터프리터 경로도 `RESTART` 세 줄도 모른다. 앞단이 넘기기 문서의 `restart` 에 실어 준
//! 그대로 exec 한다: argv 는 `[sys.executable, "-P", "-c", RESTART, *원래 argv]`, env 는 자기 env 에서
//! `drop_env`(따라가기 변수 `BOOT_ENV` 다섯)를 지우고 `stamp_env`(`RCM_WORKER_RESTARTED_AT`)에 지금
//! (epoch 초)을 넣은 것이다. Python `follow.restart_via_installed` 와 같은 바이트다. 진짜 exec 는
//! 돌아오지 않는다. 실패하면 `restart failed: <이유>` 와 종료 1 — 감독자가 되살린다.

use std::ffi::{CString, OsString};
use std::io;

use crate::handoff::{Handoff, Restart};
use crate::os::{OsStrBytes, os_string_into_bytes};

/// 다시 실행한 지 이 초 안이면 기동 409 에서 또 따라가지 않는다(Python `follow.RESTART_WINDOW_SECONDS`)
pub const RESTART_WINDOW_SECONDS: f64 = 300.0;

/// exec 할 env — 순서는 받은 env 의 순서, `stamp_env` 가 이미 있으면 그 자리, 없으면 끝(Python
/// `dict` 의 갱신과 같다)
pub fn restart_env(
    environ: &[(OsString, OsString)],
    restart: &Restart,
    now_epoch: u64,
) -> Vec<(OsString, OsString)> {
    let stamp = OsString::from(&restart.stamp_env);
    let value = OsString::from(now_epoch.to_string());
    let mut out: Vec<(OsString, OsString)> = environ
        .iter()
        .filter(|(k, _)| !restart.drop_env.iter().any(|d| k.as_bytes() == d.as_bytes())) // mutcheck: rs-restart-keeps-follow-env
        .cloned()
        .collect();
    match out.iter_mut().find(|(k, _)| *k == stamp) {
        Some(slot) => slot.1 = value,
        None => out.push((stamp, value)),
    }
    out
}

/// `RCM_WORKER_RESTARTED_AT` 의 시각(Python `follow.restarted_at`). 없으면 None, 숫자가 아니거나
/// 미래면 `now` — 창은 읽은 때부터 300초다
pub fn restarted_at(raw: Option<&str>, now: f64) -> Option<f64> {
    let raw = raw?;
    match raw.trim().parse::<f64>() {
        Ok(at) if at.is_finite() && at <= now => Some(at),
        _ => Some(now),
    }
}

/// 300초 창이 열려 있나(이 프로세스가 300초 안에 다시 실행으로 시작했나)
pub fn window_open(raw: Option<&str>, now: f64) -> bool {
    restarted_at(raw, now).is_some_and(|at| now - at < RESTART_WINDOW_SECONDS)
}

/// exec 하는 함수 — 시험은 가짜를 준다. 진짜는 돌아오면 실패다
pub type Execve<'a> = &'a mut dyn FnMut(&CString, &[CString], &[CString]) -> io::Error;

fn cstring(bytes: &[u8]) -> io::Result<CString> {
    CString::new(bytes).map_err(|_| io::Error::new(io::ErrorKind::InvalidInput, "NUL in an argument"))
}

/// `restart` 로 exec 한다. 돌아오면 그 이유(진짜 execve 가 실패했다)
pub fn exec(restart: &Restart, environ: &[(OsString, OsString)], now_epoch: u64, execve: Execve) -> io::Error {
    let built = (|| -> io::Result<(Vec<CString>, Vec<CString>)> {
        let argv = restart.argv.iter().map(|a| cstring(a.as_bytes())).collect::<io::Result<Vec<_>>>()?;
        let mut envp = Vec::new();
        for (k, v) in restart_env(environ, restart, now_epoch) {
            let mut kv = os_string_into_bytes(k);
            kv.push(b'=');
            kv.extend(os_string_into_bytes(v));
            envp.push(cstring(&kv)?);
        }
        Ok((argv, envp))
    })();
    let (argv, envp) = match built {
        Ok(v) => v,
        Err(e) => return e,
    };
    let Some(path) = argv.first().cloned() else {
        return io::Error::new(io::ErrorKind::InvalidInput, "empty restart argv");
    };
    let _ = std::io::Write::flush(&mut std::io::stderr());
    execve(&path, &argv, &envp)
}

/// 다시 실행하는 한 길. 앞단이 세션 잠금을 쥔 모드(Windows)면 exec 하지 않고 `code` 를 돌려준다 —
/// 앞단이 Job 이 빈 것을 보고 잠금을 놓은 뒤 설치본을 다시 띄운다. 아니면 exec 한다(돌아오면 그 이유)
pub fn again(h: &Handoff, code: i32, environ: &[(OsString, OsString)], now_epoch: u64, execve: Execve) -> Result<i32, io::Error> {
    if h.session_lock_by_front {
        return Ok(code);
    }
    Err(exec(&h.restart, environ, now_epoch, execve))
}

/// 진짜 `execve(2)`
#[cfg(unix)]
pub fn real_execve(path: &CString, argv: &[CString], env: &[CString]) -> io::Error {
    let mut av: Vec<*const libc::c_char> = argv.iter().map(|a| a.as_ptr()).collect();
    av.push(std::ptr::null());
    let mut ev: Vec<*const libc::c_char> = env.iter().map(|e| e.as_ptr()).collect();
    ev.push(std::ptr::null());
    // SAFETY: 널로 끝나는 포인터 배열이고 CString 들은 이 호출 동안 산다
    unsafe { libc::execve(path.as_ptr(), av.as_ptr(), ev.as_ptr()) };
    io::Error::last_os_error()
}

/// Windows 는 제자리에서 바꾸지 않는다 — 앞단(Python)이 새 자식을 띄운다(결정 734). 앞단이 잠금을
/// 쥐는 문서는 `again` 이 exec 하지 않고 종료 코드로 끝나므로 여기에 오지 않는다. 오면 실패다
#[cfg(windows)]
pub fn real_execve(_path: &CString, _argv: &[CString], _env: &[CString]) -> io::Error {
    io::Error::new(io::ErrorKind::Unsupported, "Windows restarts through its front end, not by exec")
}

#[cfg(test)]
mod tests {
    use super::*;

    fn r() -> Restart {
        Restart {
            argv: vec!["/py".into(), "-P".into(), "-c".into(), "import x".into(), "worker".into()],
            drop_env: vec!["RCM_FOLLOWED".into(), "RCM_FOLLOW_FOUND".into()],
            stamp_env: "RCM_WORKER_RESTARTED_AT".into(),
        }
    }

    fn env(pairs: &[(&str, &str)]) -> Vec<(OsString, OsString)> {
        pairs.iter().map(|(k, v)| (OsString::from(k), OsString::from(v))).collect()
    }

    #[test]
    fn rw21_restart_env_drops_the_follow_variables_and_stamps_now() {
        let got = restart_env(
            &env(&[("PATH", "/bin"), ("RCM_FOLLOWED", "1"), ("RCM_WORKER_TOKEN", "t"), ("RCM_FOLLOW_FOUND", "1")]),
            &r(),
            1_700_000_000,
        );
        assert_eq!(
            got,
            env(&[("PATH", "/bin"), ("RCM_WORKER_TOKEN", "t"), ("RCM_WORKER_RESTARTED_AT", "1700000000")])
        );
        // 이미 있으면 그 자리에서 값만 바뀐다(dict 갱신)
        let got = restart_env(&env(&[("RCM_WORKER_RESTARTED_AT", "1"), ("A", "b")]), &r(), 5);
        assert_eq!(got, env(&[("RCM_WORKER_RESTARTED_AT", "5"), ("A", "b")]));
    }

    #[test]
    fn rw21_exec_gets_the_handoff_argv_and_that_env() {
        let mut seen: Vec<(CString, Vec<CString>, Vec<CString>)> = Vec::new();
        let mut fake = |p: &CString, a: &[CString], e: &[CString]| {
            seen.push((p.clone(), a.to_vec(), e.to_vec()));
            io::Error::from_raw_os_error(libc::ENOENT)
        };
        let err = exec(&r(), &env(&[("RCM_FOLLOWED", "x"), ("HOME", "/h")]), 42, &mut fake);
        assert_eq!(err.raw_os_error(), Some(libc::ENOENT));
        assert_eq!(seen.len(), 1);
        let (path, argv, envp) = &seen[0];
        assert_eq!(path.to_str().unwrap(), "/py");
        let argv: Vec<&str> = argv.iter().map(|a| a.to_str().unwrap()).collect();
        assert_eq!(argv, ["/py", "-P", "-c", "import x", "worker"]);
        let envp: Vec<&str> = envp.iter().map(|e| e.to_str().unwrap()).collect();
        assert_eq!(envp, ["HOME=/h", "RCM_WORKER_RESTARTED_AT=42"]);
    }

    #[test]
    fn rw21_the_restart_window_is_pythons() {
        assert_eq!(restarted_at(None, 1000.0), None);
        assert_eq!(restarted_at(Some("900"), 1000.0), Some(900.0));
        assert_eq!(restarted_at(Some("900.5"), 1000.0), Some(900.5));
        assert_eq!(restarted_at(Some("soon"), 1000.0), Some(1000.0));
        assert_eq!(restarted_at(Some("2000"), 1000.0), Some(1000.0));
        assert_eq!(restarted_at(Some("nan"), 1000.0), Some(1000.0));
        assert!(window_open(Some("800"), 1000.0));
        assert!(!window_open(Some("700"), 1000.0));
        assert!(!window_open(None, 1000.0));
        assert!(window_open(Some("x"), 1000.0));
    }
}
