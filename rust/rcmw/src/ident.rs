//! 프로세스 신원(M5u PR3 · RW1 · RW31, 정본은 Python `remote_worker.py` 의 `linux_start` · `ps_start`
//! · `process_start` · `_start_valid` · `LSTART_RE` · `_pid_alive` · `_group_alive`).
//!
//! 죽은 세션의 `proc.json` 에 적힌 `start` 가 지금 그 pid 의 시작 문자열과 같을 때만 같은 프로세스로
//! 읽는다. Linux 는 `/proc/<pid>/stat` 의 22번째 칸(`linux:<n>`), 그 밖은 `LC_ALL=C TZ=UTC ps -o
//! lstart=`(`ps:<값>`)이다. 못 읽으면 None — 「모름」이다. 「모름」을 「확인됨」으로 읽는 길은 없다.
//! 두 구현이 같은 문자열을 쓰므로 Python 워커가 남긴 `proc.json` 을 Rust 가 같은 프로세스로 읽고
//! 반대도 같다(교차 kill -9, RW1). 시작 문자열이 우연히 같은 재사용 pid 는 두 구현 다 같은 프로세스로
//! 읽는다 — Python 과 같은 한계다(RW31).

use std::io::Read;
use std::path::Path;
use std::process::{Command, Stdio};
use std::time::{Duration, Instant};

use crate::outbox::json::Value;

/// 리눅스 프로세스 표
pub const PROC_ROOT: &str = "/proc";
/// `ps` 를 기다리는 상한(초) — Python `subprocess.run(timeout=5)`
const PS_TIMEOUT_SECONDS: u64 = 5;

/// Python `str.split()` 이 끊는 ASCII 공백(`\x1c`~`\x1f` 포함)
fn py_space(b: u8) -> bool {
    matches!(b, b' ' | b'\t' | b'\n' | 0x0b | 0x0c | b'\r' | 0x1c..=0x1f)
}

/// `linux:<starttime>` — `/proc/<pid>/stat` 의 마지막 `)` 뒤에서 센 20번째 칸(전체 22번째). 이름에
/// 괄호 · 공백이 들 수 있어 마지막 `)` 뒤에서 센다(m5tb F59). 못 읽으면 None
pub fn linux_start(pid: i64, proc_root: &Path) -> Option<String> {
    let raw = std::fs::read(proc_root.join(pid.to_string()).join("stat")).ok()?;
    stat_start(&raw)
}

/// `stat` 바이트 → `linux:<n>`(Python: ascii 로 읽고 못 읽는 바이트는 U+FFFD — 공백도 숫자도 아니다)
pub fn stat_start(raw: &[u8]) -> Option<String> {
    let after = match raw.iter().rposition(|b| *b == b')') {
        Some(i) => &raw[i + 1..],
        None => raw,
    };
    let fields: Vec<&[u8]> = after.split(|b| py_space(*b)).filter(|f| !f.is_empty()).collect();
    let field = fields.get(19)?;
    if field.is_empty() || !field.iter().all(u8::is_ascii_digit) {
        return None;
    }
    Some(format!("linux:{}", String::from_utf8_lossy(field)))
}

const DAYS: [&str; 7] = ["Mon", "Tue", "Wed", "Thu", "Fri", "Sat", "Sun"];
const MONTHS: [&str; 12] =
    ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/// Python `LSTART_RE.match(value)` — `^(요일) (달) [ 0-9][0-9] [0-9]{2}:[0-9]{2}:[0-9]{2} [0-9]{4}$`.
/// Python 의 `$` 는 끝의 줄바꿈 하나 앞에서도 맞는다
pub fn lstart_matches(value: &str) -> bool {
    let v = value.strip_suffix('\n').unwrap_or(value).as_bytes();
    if v.len() != 24 {
        return false;
    }
    let digit = |i: usize| v[i].is_ascii_digit();
    let text = |a: usize, b: usize| std::str::from_utf8(&v[a..b]).unwrap_or("");
    DAYS.contains(&text(0, 3))
        && v[3] == b' '
        && MONTHS.contains(&text(4, 7))
        && v[7] == b' '
        && (v[8] == b' ' || digit(8))
        && digit(9)
        && v[10] == b' '
        && digit(11)
        && digit(12)
        && v[13] == b':'
        && digit(14)
        && digit(15)
        && v[16] == b':'
        && digit(17)
        && digit(18)
        && v[19] == b' '
        && (20..24).all(digit)
}

/// Python `ps_start`: `ps -o lstart= -p <pid>` 를 `LC_ALL=C TZ=UTC` 로 읽는다. 서비스와 손으로 띄운
/// 셸이 같은 문자열을 쓴다(m5tb F71)
pub fn ps_start(pid: i64) -> Option<String> {
    ps_start_with(Path::new("ps"), pid)
}

/// `ps_start` 의 `ps` 자리를 받는 판(시험이 가짜 `ps` 를 준다)
pub fn ps_start_with(ps: &Path, pid: i64) -> Option<String> {
    let mut cmd = Command::new(ps);
    cmd.args(["-o", "lstart=", "-p", &pid.to_string()]);
    cmd.env("LC_ALL", "C").env("TZ", "UTC"); // mutcheck: rs-ps-lstart-locale
    let mut child = cmd.stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::piped()).spawn().ok()?;
    let mut stdout = child.stdout.take()?;
    let reader = std::thread::spawn(move || {
        let mut buf = Vec::new();
        let _ = stdout.read_to_end(&mut buf);
        buf
    });
    let until = Instant::now() + Duration::from_secs(PS_TIMEOUT_SECONDS);
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break status,
            Ok(None) if Instant::now() < until => std::thread::sleep(Duration::from_millis(5)),
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return None;
            }
        }
    };
    let out = reader.join().ok()?;
    let text = String::from_utf8(out).ok()?;
    let value = py_strip(&text);
    if !status.success() || !lstart_matches(value) {
        return None;
    }
    Some(format!("ps:{value}"))
}

/// Python `str.strip()` — 유니코드 공백과 `\x1c`~`\x1f`
fn py_strip(s: &str) -> &str {
    s.trim_matches(|c: char| c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c))
}

/// 프로세스 신원 — 리눅스는 `/proc`, 그 밖은 `ps`. 못 읽으면 None(「모름」으로 간다)
pub fn process_start(pid: i64) -> Option<String> {
    let root = Path::new(PROC_ROOT);
    if root.join("self").join("stat").exists() {
        return linux_start(pid, root);
    }
    ps_start(pid)
}

/// Python `_start_valid`: `linux:<숫자>` 이거나 `ps:<lstart 꼴>` 인 문자열
pub fn start_valid(value: &Value) -> bool {
    let Some(s) = value.as_str() else {
        return false;
    };
    if let Some(n) = s.strip_prefix("linux:") {
        return !n.is_empty() && n.bytes().all(|b| b.is_ascii_digit());
    }
    s.strip_prefix("ps:").is_some_and(lstart_matches)
}

/// Python `_pid_alive`: `kill(pid, 0)` 이 ESRCH 가 아니면 산 것(EPERM 도 산 것)
pub fn pid_alive(pid: i64) -> bool {
    let Ok(pid) = libc::pid_t::try_from(pid) else {
        return false;
    };
    if unsafe { libc::kill(pid, 0) } == 0 {
        return true;
    }
    std::io::Error::last_os_error().raw_os_error() != Some(libc::ESRCH)
}

/// Python `_group_alive`: `killpg(pgid, 0)` 이 ESRCH 가 아니면 그룹이 있다
pub fn group_alive(pgid: i64) -> bool {
    let Ok(pgid) = libc::pid_t::try_from(pgid) else {
        return false;
    };
    if unsafe { libc::killpg(pgid, 0) } == 0 {
        return true;
    }
    std::io::Error::last_os_error().raw_os_error() != Some(libc::ESRCH)
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::outbox::json;
    use std::os::unix::fs::PermissionsExt;

    fn vector(name: &str) -> Value {
        let path = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../tests/vectors/worker")
            .join(format!("{name}.json"));
        json::parse(&std::fs::read_to_string(path).unwrap()).unwrap()
    }

    #[test]
    fn rw1_rw31_process_identity_matches_the_vector() {
        let doc = vector("ident");
        let Some(Value::Array(cases)) = doc.get("cases") else { panic!() };
        assert!(cases.len() >= 10);
        for case in cases {
            let id = case.get("id").and_then(Value::as_str).unwrap();
            let inp = case.get("input").unwrap();
            let expect = case.get("expect").unwrap();
            let got = match inp.get("kind").and_then(Value::as_str).unwrap() {
                "stat" => {
                    let stat = inp.get("stat").and_then(Value::as_str).unwrap();
                    json::opt_str(stat_start(stat.as_bytes()).as_deref())
                }
                "lstart" => Value::Bool(lstart_matches(py_strip(inp.get("lstart").and_then(Value::as_str).unwrap()))),
                _ => Value::Bool(start_valid(inp.get("value").unwrap())),
            };
            assert_eq!(&got, expect, "{id}");
        }
    }

    #[test]
    fn rw31_the_same_start_string_is_the_same_process_and_a_trailing_newline_matches() {
        // 같은 시작 문자열은 같은 프로세스(Python 과 같은 한계). `$` 는 끝 줄바꿈 앞에서도 맞는다
        assert!(start_valid(&Value::Str("ps:Mon Nov  6 03:04:05 2026\n".into())));
        assert!(!start_valid(&Value::Str("ps:Mon Nov  6 03:04:05 2026\n\n".into())));
        assert!(!start_valid(&Value::Str("linux:12a".into())));
        assert!(!start_valid(&Value::Bool(true)));
    }

    #[test]
    fn rw1_linux_start_reads_a_proc_folder() {
        let dir = std::env::temp_dir().join(format!("rcmw-ident-{}", std::process::id()));
        std::fs::create_dir_all(dir.join("42")).unwrap();
        std::fs::write(dir.join("42/stat"), "42 (a) b) S 1 42 42 0 -1 4194560 100 0 0 0 0 0 0 0 20 0 1 0 555 1000 10").unwrap();
        assert_eq!(linux_start(42, &dir).as_deref(), Some("linux:555"));
        assert_eq!(linux_start(43, &dir), None);
        let _ = std::fs::remove_dir_all(&dir);
    }

    fn fake_ps(dir: &Path, body: &str) -> std::path::PathBuf {
        std::fs::create_dir_all(dir).unwrap();
        let p = dir.join("ps");
        std::fs::write(&p, format!("#!/bin/sh\n{body}\n")).unwrap();
        std::fs::set_permissions(&p, std::fs::Permissions::from_mode(0o755)).unwrap();
        p
    }

    #[test]
    fn rw1_ps_is_read_in_the_c_locale_and_utc_and_a_locale_answer_is_unknown() {
        let dir = std::env::temp_dir().join(format!("rcmw-ps-{}", std::process::id()));
        // 가짜 ps: C 로케일 · UTC 일 때만 lstart 꼴로 답한다
        let ps = fake_ps(
            &dir,
            r#"if [ "$LC_ALL" = C ] && [ "$TZ" = UTC ]; then echo ' Wed Nov 25 18:32:46 2026'; else echo '2026년 11월 26일 목요일 03시 32분 46초'; fi"#,
        );
        assert_eq!(ps_start_with(&ps, 1).as_deref(), Some("ps:Wed Nov 25 18:32:46 2026"));
        let ko = fake_ps(&dir.join("ko"), "echo '2026년 11월 26일 목요일 03시 32분 46초'");
        assert_eq!(ps_start_with(&ko, 1), None);
        let failed = fake_ps(&dir.join("fail"), "echo ' Wed Nov 25 18:32:46 2026'; exit 1");
        assert_eq!(ps_start_with(&failed, 1), None);
        assert_eq!(ps_start_with(&dir.join("missing"), 1), None);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn rw1_the_real_ps_names_a_live_process() {
        let mut child = Command::new("sleep").arg("5").spawn().unwrap();
        let pid = i64::from(child.id());
        let start = process_start(pid);
        assert!(start.as_deref().is_some_and(|s| start_valid(&Value::Str(s.into()))), "{start:?}");
        assert_eq!(process_start(pid), start, "the start string is stable");
        assert!(pid_alive(pid));
        let _ = child.kill();
        let _ = child.wait();
        assert!(!pid_alive(pid));
    }
}
