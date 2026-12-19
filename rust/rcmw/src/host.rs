//! 호스트 사실 · 하드웨어 신원 · 호스트 표본(M5u PR5, Python `hostsample.py` · `core/hostparse.py`
//! 의 짝, RW19).
//!
//! - 호스트 사실(`host_facts`)은 등록과 능력 보고에 싣는 아홉 키다(`HOST_KEYS`, 서버의
//!   `HOST_FACT_KEYS` 와 같다). 명령은 `LANG=C` · `LC_ALL=C` 와 `FACT_PATH` 로만 돈다. `python` 은
//!   앞단이 잰 값을 넘기기 문서로 받는다(결정 375). 프로세스 하나에 한 번 잰다.
//! - 하드웨어 신원(`hardware_id`)의 원문은 이 프로세스 밖으로 나가지 않는다 — `host_key_from` 이
//!   sha256 앞 16자로 바꾼다. 같은 머신에서 Python 워커와 같은 `host_key` 가 나온다.
//! - 표본(`Sampler`)은 `[host] interval_seconds` 마다 CPU · 메모리 · 부하 · GPU · 디스크 · 상위
//!   프로세스를 잰다. heartbeat 에는 낡지 않은 마지막 표본만 싣는다(낡으면 키째 안 보냄, M5f §3.1).
//!
//! 파서는 순수 함수다. 값이 없으면 `None`(0 이 아니다) — 화면은 「모름」을 「0」과 다르게 그린다.

use std::collections::VecDeque;
#[cfg(unix)]
use std::io::Read;
#[cfg(unix)]
use std::os::unix::process::CommandExt;
#[cfg(unix)]
use std::process::{Command, Stdio};
use std::sync::{Arc, Mutex};
use std::time::{Duration, Instant};

use crate::handoff::Host;
use crate::outbox::json::{self, Value};
use crate::sender::lock;

/// 등록 · 능력 보고에 싣는 호스트 사실의 키(Python `remote_worker.HOST_KEYS`)
pub const HOST_KEYS: [&str; 9] =
    ["os", "os_release", "os_like", "arch", "rosetta", "container", "root", "package_manager", "python"];
/// 명령 하나의 시한(Python `COMMAND_TIMEOUT`)
pub const COMMAND_TIMEOUT: Duration = Duration::from_secs(8);
/// Windows 의 명령 하나가 돌려주는 stdout 의 상한 — 그 너머는 버린다
#[cfg(windows)]
const OUTPUT_CAP: usize = 64 * 1024;
/// 패키지 관리자를 찾고 사실 명령을 부르는 PATH(Python `FACT_PATH`)
pub const FACT_PATH: &str = "/opt/homebrew/bin:/usr/local/bin:/usr/bin:/bin:/usr/sbin:/sbin";
/// 있는지만 본다(실행하지 않는다)
pub const PACKAGE_MANAGERS: [&str; 4] = ["brew", "apt-get", "dnf", "pacman"];
pub const CONTAINER_MARKERS: [&str; 2] = ["/.dockerenv", "/run/.containerenv"];
pub const LINUX_MACHINE_ID: [&str; 2] = ["/etc/machine-id", "/var/lib/dbus/machine-id"];
pub const PAGE_SIZE_DEFAULT: i128 = 4096;
pub const STALE_MULTIPLIER: f64 = 3.0;
pub const PROC_STAT_DELTA_SECONDS: f64 = 1.0;
pub const GPU_NO_SAMPLER: &str = "no_sampler";
pub const GPU_NO_GPU: &str = "no_gpu";
pub const GPU_SAMPLER_FAILED: &str = "sampler_failed";

/// 멈춤을 기다리는 함수 — 많아야 그 초만큼 기다리고 멈춤이 켜졌으면 참(워커의 `stopping`)
pub type Wait = Arc<dyn Fn(f64) -> bool + Send + Sync>;

/// Python `sys.platform` 꼴(`darwin` · `linux`)
pub fn platform() -> &'static str {
    if cfg!(target_os = "macos") { "darwin" } else { std::env::consts::OS }
}

// ── 명령 ───────────────────────────────────────────────────────────────────

#[cfg(all(test, unix))]
thread_local! {
    /// 시험 빌드에서만: 이 스레드의 `run_command` 가 killpg 를 부른 순간마다, 그 우두머리가 아직 거두지
    /// 않은 이 프로세스의 자식이었나(triage-1 L3). 거둔 뒤의 killpg 는 남의 그룹 번호일 수 있다
    static KILLPG_UNREAPED: std::cell::RefCell<Vec<bool>> = const { std::cell::RefCell::new(Vec::new()) };
}

/// 시험 빌드에서만: killpg 직전에 우두머리 `pid` 가 아직 거두지 않은 자식인지 적는다. `waitid` 에
/// `WNOWAIT` 를 주어 거두지 않고 본다 — 거뒀으면 ECHILD 로 -1 이다
#[cfg(all(test, unix))]
fn note_killpg(pid: i32) {
    // SAFETY: siginfo_t 는 0 으로 채워도 되는 C 구조체다. WNOWAIT 라 거두지 않는다
    let mut info: libc::siginfo_t = unsafe { std::mem::zeroed() };
    let rc = unsafe { libc::waitid(libc::P_PID, pid as libc::id_t, &mut info, libc::WEXITED | libc::WNOHANG | libc::WNOWAIT) };
    KILLPG_UNREAPED.with(|k| k.borrow_mut().push(rc == 0));
}

#[cfg(all(not(test), unix))]
#[inline(always)]
fn note_killpg(_pid: i32) {}

/// Windows 의 명령 하나(Python `_run_windows_command`) — 도구는 `PATH` 의 절대 폴더에서 `PATHEXT` 순서로
/// 찾고(상대 칸은 안 본다), 새 Job Object 안에서 콘솔 창 없이 띄운다. 시한을 넘기면 트리째 끝내고 None
/// 이다. `env` 가 있으면 그것만 넘기고 없으면 이 프로세스의 env 를 물려준다
#[cfg(windows)]
pub fn run_command(argv: &[&str], env: Option<&[(&str, &str)]>, timeout: Duration) -> Option<(i32, String)> {
    use std::io::Read;
    use std::process::{Command, Stdio};
    let (first, rest) = argv.split_first()?;
    let var = |name: &str| -> Option<String> {
        match env {
            Some(vars) => vars.iter().find(|(k, _)| k.eq_ignore_ascii_case(name)).map(|(_, v)| v.to_string()),
            None => std::env::var(name).ok(),
        }
    };
    let exe = crate::runner::windows_candidates(first, var("PATH").as_deref(), var("PATHEXT").as_deref())
        .into_iter()
        .find(|c| c.is_absolute() && c.is_file())?;
    let mut cmd = Command::new(exe);
    cmd.args(rest).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::null());
    if let Some(vars) = env {
        cmd.env_clear();
        for (k, v) in vars {
            cmd.env(k, v);
        }
    }
    let mut child = crate::os::spawn_hidden(&mut cmd).ok()?;
    let pid = child.id();
    let Some(mut out) = child.stdout.take() else {
        crate::os::terminate_tree(pid);
        let _ = child.wait();
        crate::os::forget_tree(pid);
        return None;
    };
    // 명령은 `nvidia-smi` 하나다 — 한 줄이면 되니 앞 64 KiB 만 담고 나머지는 읽어서 버린다(파이프가 막혀
    // 시한까지 기다리지 않게)
    let reader = std::thread::spawn(move || {
        let mut buf = Vec::new();
        let mut chunk = [0u8; 8192];
        while let Ok(n) = out.read(&mut chunk) {
            if n == 0 {
                break;
            }
            let room = OUTPUT_CAP.saturating_sub(buf.len());
            buf.extend_from_slice(&chunk[..n.min(room)]);
        }
        buf
    });
    let until = Instant::now() + timeout;
    let status = loop {
        match child.try_wait() {
            Ok(Some(status)) => break Some(status),
            Ok(None) => {}
            Err(_) => break None,
        }
        if Instant::now() >= until {
            break None;
        }
        std::thread::sleep(Duration::from_millis(10));
    };
    // 시한을 넘겼거나 기다리지 못했으면 트리째 끝낸다. 끝난 뒤에도 Job 을 놓아 파이프를 쥔 손자가 남지
    // 않게 한다 — 그래야 읽는 스레드가 끝난다
    if status.is_none() {
        crate::os::terminate_tree(pid);
        let _ = child.wait();
    }
    crate::os::forget_tree(pid);
    let buf = reader.join().ok()?;
    let code = status?.code().unwrap_or(-1);
    Some((code, String::from_utf8_lossy(&buf).into_owned()))
}

/// 명령 하나의 (종료 코드, stdout). 못 띄웠거나 시한을 넘겼으면 None. `env` 가 있으면 그것만
/// 넘기고(실행 파일도 그 PATH 로 찾는다) 없으면 이 프로세스의 env 를 물려준다
#[cfg(unix)]
pub fn run_command(argv: &[&str], env: Option<&[(&str, &str)]>, timeout: Duration) -> Option<(i32, String)> {
    let (first, rest) = argv.split_first()?;
    let exe = match env {
        Some(vars) => {
            let path = vars.iter().find(|(k, _)| *k == "PATH").map(|(_, v)| *v).unwrap_or("");
            crate::tools::which(first, path)?
        }
        None => first.to_string(),
    };
    let mut cmd = Command::new(exe);
    cmd.args(rest).stdin(Stdio::null()).stdout(Stdio::piped()).stderr(Stdio::null());
    if let Some(vars) = env {
        cmd.env_clear();
        for (k, v) in vars {
            cmd.env(k, v);
        }
    }
    // 자기 세션 · 그룹의 리더로 띄운다 — 시한을 넘기면 손자까지 그룹째 끝낸다(git · 프로브와 같다)
    // SAFETY: setsid 는 fork 된 자식에서 부를 수 있다
    unsafe {
        cmd.pre_exec(|| {
            libc::setsid();
            Ok(())
        });
    }
    let mut child = cmd.spawn().ok()?;
    let pid = child.id() as i32;
    let mut out = child.stdout.take()?;
    let until = Instant::now() + timeout;
    let mut buf = Vec::new();
    let mut open = true;
    // 우두머리는 거두지 않고 본다(`probe::leader_exited`, waitid + WNOWAIT). 끝난 우두머리는 좀비로
    // 남아 pid(= pgid)를 쥔다 — 그래서 시한의 killpg 는 늘 거두기 전이고 그 번호는 남의 그룹일 수
    // 없다(triage-1 L3, probe.rs 의 P6-1 T4 와 같은 순서). stdout 은 이 스레드가 poll 로 읽는다 —
    // 손자가 제 setsid 로 그룹을 나가 파이프를 쥐어도 막힌 채 떨어져 남는 읽기 스레드가 없다
    loop {
        if open {
            open = read_ready(&mut out, &mut buf);
        } else {
            std::thread::sleep(Duration::from_millis(10));
        }
        let exited = crate::probe::leader_exited(pid); // mutcheck: rs-host-command-reaps-before-killpg
        if exited && !open {
            break;
        }
        // 우두머리가 시한을 넘겼거나, 끝났는데 손자가 stdout 을 쥐고 남았다(Python
        // `subprocess.run(timeout=)` 의 `communicate`). 그룹을 끝내고 None 이다
        if Instant::now() >= until { // mutcheck: rs-host-command-waits-for-the-pipe
            note_killpg(pid);
            // SAFETY: 그 자식이 세션 리더라 pid = pgid 다. 아직 거두지 않았으니 남의 그룹 번호가 아니다
            if unsafe { libc::killpg(pid, libc::SIGKILL) } != 0 && !exited {
                let _ = child.kill();
            }
            let _ = child.wait();
            return None;
        }
    }
    let status = child.wait().ok()?;
    let code = status.code().unwrap_or(-1);
    Some((code, String::from_utf8_lossy(&buf).into_owned()))
}

/// stdout 에 읽을 것이 있으면(많아야 10ms 기다린다) 읽어 `buf` 에 붙인다. 파이프가 닫혔으면(EOF ·
/// 오류) 거짓이다
#[cfg(unix)]
fn read_ready(out: &mut std::process::ChildStdout, buf: &mut Vec<u8>) -> bool {
    use std::os::fd::AsRawFd;
    let mut fds = libc::pollfd { fd: out.as_raw_fd(), events: libc::POLLIN, revents: 0 };
    // SAFETY: pollfd 하나를 가리키는 포인터와 그 수다
    let rc = unsafe { libc::poll(&mut fds, 1, 10) };
    if rc < 0 {
        return std::io::Error::last_os_error().kind() == std::io::ErrorKind::Interrupted;
    }
    if rc == 0 {
        return true;
    }
    let mut chunk = [0u8; 65536];
    match out.read(&mut chunk) {
        Ok(0) => false,
        Ok(n) => {
            buf.extend_from_slice(&chunk[..n]);
            true
        }
        Err(e) => e.kind() == std::io::ErrorKind::Interrupted,
    }
}

/// 0 으로 끝난 명령의 stdout(Python `_run_command`)
fn run_ok(argv: &[&str]) -> Option<String> {
    match run_command(argv, None, COMMAND_TIMEOUT) {
        Some((0, out)) => Some(out),
        _ => None,
    }
}

fn read_file(path: &str) -> Option<String> {
    std::fs::read(path).ok().map(|b| String::from_utf8_lossy(&b).into_owned())
}

/// Python `str.strip()` — 유니코드 공백을 벗긴다
fn py_strip(s: &str) -> &str {
    s.trim_matches(|c: char| c.is_whitespace() || ('\u{1c}'..='\u{1f}').contains(&c))
}

// ── 신원 (M5n §3 · §4.1) ────────────────────────────────────────────────────

/// 이 컴퓨터의 하드웨어 신원 원문(macOS `IOPlatformUUID` · Linux `machine-id`). 못 읽으면 None
pub fn hardware_id() -> Option<String> {
    hardware_id_for(platform(), &crate::os::machine_guid, &|| run_ok(&["ioreg", "-rd1", "-c", "IOPlatformExpertDevice"]), &read_file)
}

/// 플랫폼마다 신원의 출처를 고른다 — Windows 는 레지스트리의 `MachineGuid`(Python `_machine_guid`), 그 밖은
/// `hardware_id_from`. 출처를 받는 순수한 몸이라 어느 OS 에서나 시험한다
pub fn hardware_id_for(
    platform: &str,
    guid: &dyn Fn() -> Option<String>,
    ioreg: &dyn Fn() -> Option<String>,
    read: &dyn Fn(&str) -> Option<String>,
) -> Option<String> {
    if platform == "windows" {
        return guid(); // mutcheck: rs-windows-id-not-the-machine-guid
    }
    hardware_id_from(platform, ioreg, read)
}

/// `hardware_id` 의 갈래 — 플랫폼 이름(Python `sys.platform`), `ioreg` 의 stdout, 파일 읽기를 받는다.
/// 이 맥에서 Linux 갈래를 벡터 `hardware_id` 의 행으로 지나게 하려고 나눴다(릴리스 바이너리에 시험
/// 갈고리는 없다 — 부르는 곳은 `hardware_id` 하나다)
pub fn hardware_id_from(platform: &str, ioreg: &dyn Fn() -> Option<String>, read: &dyn Fn(&str) -> Option<String>) -> Option<String> {
    if platform == "darwin" {
        return ioreg_platform_uuid(&ioreg().unwrap_or_default());
    }
    LINUX_MACHINE_ID.iter().find_map(|p| read(p).map(|t| py_strip(&t).to_string()).filter(|t| !t.is_empty())) // mutcheck: rs-machine-id-empty-file-wins
}

/// `ioreg -rd1 -c IOPlatformExpertDevice` 의 `"IOPlatformUUID" = "…"` 값
pub fn ioreg_platform_uuid(text: &str) -> Option<String> {
    for line in text.lines() {
        if line.contains("\"IOPlatformUUID\"") {
            if let Some((_, value)) = line.split_once('=') {
                let v = py_strip(value).trim_matches('"');
                return (!v.is_empty()).then(|| v.to_string());
            }
        }
    }
    None
}

/// 하드웨어 신원의 sha256 앞 16자. 못 읽었으면 `worker:<이름>`(그 워커 혼자 한 호스트)
pub fn host_key_from(raw: Option<&str>, worker: &str) -> String {
    let raw = py_strip(raw.unwrap_or(""));
    if raw.is_empty() {
        return format!("worker:{worker}");
    }
    crate::session::sha256_hex(raw.as_bytes())[..16].to_string()
}

// ── 호스트 사실 (M5t-a 결정 246) ─────────────────────────────────────────────

const FACT_ENV: [(&str, &str); 3] = [("PATH", FACT_PATH), ("LANG", "C"), ("LC_ALL", "C")];

/// 사실 명령 하나의 stdout(Python `_fact_command`). `systemd-detect-virt` 는 0 이 아닌 종료에도
/// stdout 이 답이다(컨테이너가 아니면 `none` 을 찍고 1 로 끝난다)
fn fact_command(argv: &[&str]) -> Option<String> {
    let (code, out) = run_command(argv, Some(&FACT_ENV), COMMAND_TIMEOUT)?;
    if code == 0 || (argv[0] == "systemd-detect-virt" && !py_strip(&out).is_empty()) {
        return Some(out);
    }
    None
}

fn fact(argv: &[&str]) -> Option<String> {
    let out = fact_command(argv)?;
    let t = py_strip(&out);
    (!t.is_empty()).then(|| t.to_string())
}

/// `/etc/os-release` — `KEY=value` 줄(값의 따옴표는 벗긴다)
pub fn parse_os_release(text: &str) -> Vec<(String, String)> {
    let mut out: Vec<(String, String)> = Vec::new();
    for raw in text.lines() {
        let line = py_strip(raw);
        if line.is_empty() || line.starts_with('#') || !line.contains('=') {
            continue;
        }
        let (key, value) = line.split_once('=').unwrap_or(("", ""));
        let mut value = py_strip(value);
        let b = value.as_bytes();
        if b.len() >= 2 && b[0] == b[b.len() - 1] && (b[0] == b'"' || b[0] == b'\'') {
            value = &value[1..value.len() - 1];
        }
        let key = py_strip(key).to_string();
        match out.iter_mut().find(|(k, _)| *k == key) {
            Some(slot) => slot.1 = value.to_string(),
            None => out.push((key, value.to_string())),
        }
    }
    out
}

/// (실제 arch, Rosetta 아래인가) — Python `real_arch`
pub fn real_arch(machine: Option<&str>, arm64: Option<&str>, translated: Option<&str>) -> (Option<String>, Option<bool>) {
    let t = py_strip(translated.unwrap_or(""));
    let a = py_strip(arm64.unwrap_or(""));
    if t == "1" {
        return (Some("arm64".into()), Some(true));
    }
    let m = Some(py_strip(machine.unwrap_or(""))).filter(|m| !m.is_empty()).map(str::to_string);
    if m.as_deref() == Some("x86_64") && a == "1" {
        return (Some("arm64".into()), Some(false));
    }
    if t == "0" || a == "0" || m.as_deref() == Some("arm64") {
        return (m, Some(false));
    }
    (m, None)
}

/// 호스트 사실 아홉 키(`HOST_KEYS` 순서). 실패한 칸은 null 이다 — Rosetta 와 컨테이너도 답을 못
/// 얻으면 거짓이 아니라 null(모름)이다
pub fn host_facts(python: Option<&str>) -> Value {
    let os = platform();
    if os == "windows" {
        return windows_facts(python);
    }
    let machine = fact(&["uname", "-m"]);
    let mut os_like: Option<String> = None;
    let rosetta: Option<bool>;
    let mut container: Option<bool> = Some(false);
    let release: Option<String>;
    let arch: Option<String>;
    if os == "darwin" {
        release = fact(&["sw_vers", "-productVersion"]);
        let (a, r) = real_arch(
            machine.as_deref(),
            fact(&["sysctl", "-n", "hw.optional.arm64"]).as_deref(),
            fact(&["sysctl", "-n", "sysctl.proc_translated"]).as_deref(),
        );
        arch = a;
        rosetta = r;
    } else {
        let info = parse_os_release(&read_file("/etc/os-release").unwrap_or_default());
        let get = |k: &str| info.iter().find(|(key, _)| key == k).map(|(_, v)| v.clone()).filter(|v| !v.is_empty());
        let joined: Vec<String> = [get("ID"), get("VERSION_ID")].into_iter().flatten().collect();
        release = (!joined.is_empty()).then(|| joined.join(" "));
        os_like = get("ID_LIKE");
        arch = machine.clone();
        rosetta = None;
        let marked = CONTAINER_MARKERS.iter().any(|p| std::path::Path::new(p).exists());
        container = Some(marked);
        if !marked && os == "linux" {
            // 표지 파일이 없고 `systemd-detect-virt` 도 답하지 않으면 모른다(null)
            container = fact(&["systemd-detect-virt", "-c"]).map(|v| v != "none");
        }
    }
    let root = crate::os::is_root().unwrap_or(false);
    let pm = PACKAGE_MANAGERS.iter().find(|n| crate::tools::which(n, FACT_PATH).is_some()).map(|n| n.to_string());
    let opt = |v: Option<bool>| v.map_or(Value::Null, Value::Bool);
    json::object(vec![
        ("os", Value::Str(os.into())),
        ("os_release", json::opt_str(release.as_deref())),
        ("os_like", json::opt_str(os_like.as_deref())),
        ("arch", json::opt_str(arch.as_deref())),
        ("rosetta", opt(rosetta)),
        ("container", opt(container)),
        ("root", Value::Bool(root)),
        ("package_manager", json::opt_str(pm.as_deref())),
        ("python", json::opt_str(python)),
    ])
}

/// Windows 의 호스트 사실(Python `_windows_facts` — 명령을 부르지 않는다). `os_like` · `rosetta` ·
/// `container` · `package_manager` 는 늘 null 이다(Windows 에는 그 뜻이 없다 — `false` 가 아니다)
fn windows_facts(python: Option<&str>) -> Value {
    windows_facts_from(python, crate::os::os_version(), crate::os::machine().as_deref(), crate::os::is_root())
}

/// `windows_facts` 의 순수한 몸 — (주, 부, 빌드, 클라이언트인가) · `GetNativeSystemInfo` 의 이름 · 승격 여부를
/// 받는다. 못 읽은 것은 null 로 싣는다(지어내지 않는다)
pub fn windows_facts_from(python: Option<&str>, version: Option<(u32, u32, u32, bool)>, machine: Option<&str>, root: Option<bool>) -> Value {
    let release = version.and_then(|(major, minor, build, client)| windows_release(major, minor, build, client));
    let arch = windows_arch(machine);
    json::object(vec![
        ("os", Value::Str("windows".into())),
        ("os_release", json::opt_str(release.as_deref())),
        ("os_like", Value::Null),
        ("arch", json::opt_str(arch.as_deref())),
        ("rosetta", Value::Null), // mutcheck: rs-windows-rosetta-not-null
        ("container", Value::Null), // mutcheck: rs-windows-container-not-null
        ("root", root.map_or(Value::Null, Value::Bool)), // mutcheck: rs-windows-root-unread-is-false
        ("package_manager", Value::Null),
        ("python", json::opt_str(python)),
    ])
}

/// 토큰 조회의 결과에서 「승격됐는가」 — 토큰을 못 열었거나 못 읽었으면 모른다(None). Python `_elevated` 와
/// 같다: 못 읽은 것을 「승격 아님」으로 지어내지 않는다
pub fn root_from_token(opened: bool, read: bool, elevated: bool) -> Option<bool> {
    (opened && read).then_some(elevated) // mutcheck: rs-windows-token-failure-is-not-elevated
}

/// 윈도우 판의 이름 — Python 3.12 이상의 `platform.release()`(`_WIN32_CLIENT_RELEASES` ·
/// `_WIN32_SERVER_RELEASES`)와 같은 표다: 클라이언트는 `10` · `11`, 서버는 `2022Server` 꼴.
/// `tests/test_m17_r3_host_rules.py` 가 두 표를 글자 그대로 맞춰 본다. 같은 PC 의 Python 워커와 값이 다를 수
/// 있는 곳이 둘이다: 3.11 은 `(주, 부)` 만 보는 다른 표라 Windows 11 도 `10` 이고 Server 2016 이후는 이름이
/// 없다(rcm 은 3.11.4 이상을 받는다). 3.12 의 앞 패치(3.12.3 에서 확인)는 Server 2025 줄이 없어 `2022Server`
/// 라고 한다. 표에 없는 판은 None(Python 은 빈 글자)이다
pub fn windows_release(major: u32, minor: u32, build: u32, client: bool) -> Option<String> {
    const CLIENT: [((u32, u32, u32), &str); 11] = [
        ((10, 1, 0), "post11"),
        ((10, 0, 22000), "11"),
        ((6, 4, 0), "10"),
        ((6, 3, 0), "8.1"),
        ((6, 2, 0), "8"),
        ((6, 1, 0), "7"),
        ((6, 0, 0), "Vista"),
        ((5, 2, 3790), "XP64"),
        ((5, 2, 0), "XPMedia"),
        ((5, 1, 0), "XP"),
        ((5, 0, 0), "2000"),
    ];
    const SERVER: [((u32, u32, u32), &str); 11] = [
        ((10, 1, 0), "post2025Server"),
        ((10, 0, 26100), "2025Server"),
        ((10, 0, 20348), "2022Server"),
        ((10, 0, 17763), "2019Server"),
        ((6, 4, 0), "2016Server"),
        ((6, 3, 0), "2012ServerR2"),
        ((6, 2, 0), "2012Server"),
        ((6, 1, 0), "2008ServerR2"),
        ((6, 0, 0), "2008Server"),
        ((5, 2, 0), "2003Server"),
        ((5, 0, 0), "2000Server"),
    ];
    let table: &[((u32, u32, u32), &str)] = if client { &CLIENT } else { &SERVER };
    table.iter().find(|(v, _)| *v <= (major, minor, build)).map(|(_, name)| name.to_string()) // mutcheck: rs-windows-release-name
}

/// `AMD64` · `ARM64` 를 macOS · Linux 가 쓰는 이름으로 — Python `windows_arch`. 모르는 이름은 그대로 둔다
pub fn windows_arch(machine: Option<&str>) -> Option<String> {
    let m = machine.unwrap_or("");
    match m.to_uppercase().as_str() {
        "AMD64" => Some("x86_64".into()), // mutcheck: rs-windows-arch-keeps-amd64
        "ARM64" => Some("arm64".into()),
        _ => (!m.is_empty()).then(|| m.to_string()),
    }
}

/// `GetSystemTimes` 를 두 번 읽은 (유휴, 커널, 사용자)의 차분 — Python `windows_cpu`. 커널 시간에는 유휴가
/// 들어 있다. 하나라도 없거나 줄었거나 전체가 안 움직였으면 None
pub fn windows_cpu(first: Option<(u64, u64, u64)>, second: Option<(u64, u64, u64)>) -> Option<Value> {
    let (a, b) = (first?, second?); // mutcheck: rs-windows-cpu-first-sample-is-zeros
    let (idle, kernel, user) = (i128::from(b.0) - i128::from(a.0), i128::from(b.1) - i128::from(a.1), i128::from(b.2) - i128::from(a.2));
    let total = kernel + user;
    if idle.min(kernel).min(user) < 0 || total <= 0 {
        return None;
    }
    let pct = |v: i128| round_to((v as f64 / total as f64 * 100.0).clamp(0.0, 100.0), 2);
    Some(json::object(vec![
        ("user", Value::Float(pct(user))),
        ("sys", Value::Float(pct(kernel - idle))), // mutcheck: rs-windows-cpu-sys-keeps-idle
        ("idle", Value::Float(pct(idle))),
        ("busy", Value::Float(round_to(100.0 - pct(idle), 2))),
    ]))
}

/// `GlobalMemoryStatusEx` 의 (총량, 쓸 수 있는 양) 바이트 — Python `windows_memory`. `used` 는 둘의 차다.
/// 압축 메모리는 모른다(null)
pub fn windows_memory(status: Option<(u64, u64)>) -> Value {
    let int = |v: Option<i128>| v.map_or(Value::Null, Value::Int);
    let total = status.map(|(total, _)| i128::from(total)); // mutcheck: rs-windows-memory-unread-is-zero
    let used = status.map(|(total, available)| i128::from(total) - i128::from(available)); // mutcheck: rs-windows-memory-used-is-total
    json::object(vec![("total_bytes", int(total)), ("used_bytes", int(used)), ("compressed_bytes", Value::Null)])
}

/// Windows 에서 `nvidia-smi` 를 찾는 고정 폴더들 — 시스템 폴더(`%SystemRoot%\System32`)와 NVIDIA 설치기의
/// 폴더. 상대 경로의 `SystemRoot` 는 믿지 않고 `C:\Windows` 로 둔다. PATH 는 이 둘에 없을 때만 본다(S-F2)
pub fn nvidia_smi_locations(system_root: Option<&str>) -> Vec<String> {
    let root = system_root.filter(|r| is_fixed_folder(r)).unwrap_or("C:\\Windows").trim_end_matches(['\\', '/']).to_string();
    vec![format!("{root}\\System32\\nvidia-smi.exe"), "C:\\Program Files\\NVIDIA Corporation\\NVSMI\\nvidia-smi.exe".to_string()]
}

/// 드라이브 문자와 뿌리가 있거나 UNC 인 폴더인가(Python `winrules._is_fixed`)
pub fn is_fixed_folder(folder: &str) -> bool {
    let f = folder.replace('/', "\\");
    let b = f.as_bytes();
    f.starts_with("\\\\") || (b.len() >= 3 && b[0].is_ascii_alphabetic() && b[1] == b':' && b[2] == b'\\')
}

/// 띄울 `nvidia-smi` — 고정 폴더에 파일이 있으면 그 경로, 없으면 이름(PATH 로 찾는다)
pub fn nvidia_smi_argv0(system_root: Option<&str>, exists: &dyn Fn(&str) -> bool) -> String {
    nvidia_smi_locations(system_root).into_iter().find(|p| exists(p)).unwrap_or_else(|| "nvidia-smi".to_string()) // mutcheck: rs-windows-nvidia-path-before-fixed-folders
}

/// 읽은 GPU 칸이 말이 되는가 — 사용률은 0..=100, 메모리는 음수가 아니고 `i64` 안이다. 아니면 믿지 않는다
pub fn plausible_gpu(gpu: &Value) -> bool {
    // 메모리는 MiB 로 읽어 바이트로 옮긴다 — `i64` 바이트 안(`2^43` MiB 미만, 열린 구간)이어야 옮길 때 넘치지 않는다
    const MAX_MIB: i128 = 1 << 43;
    let int = |k: &str| match gpu.get(k) {
        Some(Value::Int(n)) => Some(*n),
        _ => None,
    };
    let bytes_ok = |k: &str| int(k).is_some_and(|n| (0..MAX_MIB << 20).contains(&n));
    int("util_pct").is_some_and(|n| (0..=100).contains(&n)) && bytes_ok("mem_used_bytes") && bytes_ok("mem_total_bytes") // mutcheck: rs-windows-gpu-reading-trusted
}

// ── 파서 (Python `core/hostparse.py`) ────────────────────────────────────────

/// Python `round(v, digits)` — 이진 값 그대로의 십진 반올림(`5.55` 는 실제로 5.5499… 라 5.5).
/// Rust 의 자리수 서식이 같은 규칙(정확한 값, 동점은 짝수)으로 자른다
pub fn round_to(v: f64, digits: i32) -> f64 {
    if !v.is_finite() {
        return v;
    }
    format!("{:.*}", digits.max(0) as usize, v).parse().unwrap_or(v) // mutcheck: rs-host-round-not-pythons
}

/// `[\d.]+` 로 시작하는 앞부분과 나머지
fn take_num(s: &str) -> (&str, &str) {
    let end = s.find(|c: char| !(c.is_ascii_digit() || c == '.')).unwrap_or(s.len());
    (&s[..end], &s[end..])
}

fn py_float(s: &str) -> Option<f64> {
    if s.is_empty() || s.matches('.').count() > 1 || s == "." {
        return None;
    }
    s.parse::<f64>().ok()
}

fn skip_ws(s: &str) -> &str {
    s.trim_start_matches(|c: char| c.is_whitespace())
}

/// `vm_stat` → (키, 페이지 수)(+ `page_size`). 「Pages …:」 줄이 하나도 없으면 None
pub fn parse_vm_stat(text: &str) -> Option<Vec<(String, i128)>> {
    if text.is_empty() {
        return None;
    }
    let mut out: Vec<(String, i128)> = Vec::new();
    let page = text
        .find("page size of ")
        .and_then(|i| {
            let rest = &text[i + "page size of ".len()..];
            let end = rest.find(|c: char| !c.is_ascii_digit()).unwrap_or(rest.len());
            (end > 0 && rest[end..].starts_with(" bytes")).then(|| rest[..end].parse::<i128>().ok()).flatten()
        })
        .unwrap_or(PAGE_SIZE_DEFAULT);
    out.push(("page_size".into(), page));
    for line in text.lines() {
        let l = skip_ws(line);
        let Some(rest) = l.strip_prefix("Pages ") else { continue };
        let Some(colon) = rest.find(':') else { continue };
        let name = &rest[..colon];
        if name.is_empty() || !name.chars().all(|c| c.is_ascii_alphabetic() || c == ' ') {
            continue;
        }
        let after = skip_ws(&rest[colon + 1..]);
        if after.len() == rest[colon + 1..].len() {
            continue; // `:\s+` — 공백이 하나는 있어야 한다
        }
        let end = after.find(|c: char| !c.is_ascii_digit()).unwrap_or(after.len());
        if end == 0 {
            continue;
        }
        let tail = &after[end..];
        let tail = tail.strip_prefix('.').unwrap_or(tail);
        if !py_strip(tail).is_empty() {
            continue;
        }
        let raw = name.trim_end_matches(' ').to_lowercase();
        let raw = raw.trim().to_string();
        let key = match raw.as_str() {
            "wired down" => "wired".to_string(),
            "occupied by compressor" => "compressor".to_string(),
            "stored in compressor" => "stored_in_compressor".to_string(),
            other => other.replace(' ', "_"),
        };
        let n = after[..end].parse::<i128>().ok()?;
        match out.iter_mut().find(|(k, _)| *k == key) {
            Some(slot) => slot.1 = n,
            None => out.push((key, n)),
        }
    }
    (out.len() > 1).then_some(out)
}

fn vm_get(vm: &[(String, i128)], key: &str) -> Option<i128> {
    vm.iter().find(|(k, _)| k == key).map(|(_, v)| *v)
}

/// used = (active + wired + compressor) × page_size. compressed = compressor × page_size
pub fn mac_memory(vm: Option<&[(String, i128)]>, total: Option<i128>) -> Value {
    let mut used = None;
    let mut compressed = None;
    if let Some(vm) = vm {
        let page = vm_get(vm, "page_size").filter(|p| *p != 0).unwrap_or(PAGE_SIZE_DEFAULT);
        if let (Some(a), Some(w), Some(c)) = (vm_get(vm, "active"), vm_get(vm, "wired"), vm_get(vm, "compressor")) {
            used = Some((a + w + c) * page);
        }
        compressed = vm_get(vm, "compressor").map(|c| c * page);
    }
    let int = |v: Option<i128>| v.map_or(Value::Null, Value::Int);
    json::object(vec![("total_bytes", int(total)), ("used_bytes", int(used)), ("compressed_bytes", int(compressed))])
}

/// 대소문자를 가리지 않고 `needle` 을 찾는다(ASCII)
fn find_ci(hay: &str, needle: &str, from: usize) -> Option<usize> {
    let h = hay.as_bytes();
    let n = needle.as_bytes();
    if h.len() < n.len() {
        return None;
    }
    (from..=h.len() - n.len()).find(|&i| h[i..i + n.len()].eq_ignore_ascii_case(n))
}

/// `CPU usage: X% user, Y% sys, Z% idle` 를 `at` 에서 읽는다
fn top_cpu_at(text: &str, at: usize) -> Option<(f64, f64, f64)> {
    let mut s = skip_ws(&text[at + "CPU usage:".len()..]);
    let mut vals = [0f64; 3];
    for (i, word) in ["user", "sys", "idle"].iter().enumerate() {
        let (num, rest) = take_num(s);
        if num.is_empty() {
            return None;
        }
        vals[i] = py_float(num)?;
        let rest = rest.strip_prefix('%')?;
        let rest = skip_ws(rest);
        if rest.len() < word.len() || !rest[..word.len()].eq_ignore_ascii_case(word) {
            return None;
        }
        let rest = &rest[word.len()..];
        if i < 2 {
            s = skip_ws(rest.strip_prefix(',')?);
        }
    }
    Some((vals[0], vals[1], vals[2]))
}

/// `top -l 2 -n 0 -s 1` 의 **마지막** CPU usage 줄. 첫 표본은 부팅 이후 누적이라 버린다
pub fn parse_top_cpu(text: &str) -> Option<Value> {
    let mut last = None;
    let mut from = 0;
    while let Some(i) = find_ci(text, "CPU usage:", from) {
        if let Some(v) = top_cpu_at(text, i) {
            last = Some(v);
        }
        from = i + 1;
    }
    let (user, sys, idle) = last?;
    Some(json::object(vec![
        ("user", Value::Float(round_to(user, 2))),
        ("sys", Value::Float(round_to(sys, 2))),
        ("idle", Value::Float(round_to(idle, 2))),
        ("busy", Value::Float(round_to(100.0 - idle, 2))),
    ]))
}

/// `Load Avg: a, b, c` 의 마지막
pub fn parse_top_load(text: &str) -> Option<[f64; 3]> {
    let mut last = None;
    let mut from = 0;
    while let Some(i) = text[from..].find("Load Avg:").map(|i| i + from) {
        let mut s = skip_ws(&text[i + "Load Avg:".len()..]);
        let mut vals = [0f64; 3];
        let mut ok = true;
        for (k, slot) in vals.iter_mut().enumerate() {
            let (num, rest) = take_num(s);
            match (!num.is_empty()).then(|| py_float(num)).flatten() {
                Some(v) => *slot = v,
                None => {
                    ok = false;
                    break;
                }
            }
            if k < 2 {
                match rest.strip_prefix(',') {
                    Some(r) => s = skip_ws(r),
                    None => {
                        ok = false;
                        break;
                    }
                }
            }
        }
        if ok {
            last = Some(vals);
        }
        from = i + 1;
    }
    last
}

/// `%cpu rss comm` 줄 → cpu 내림차순 `limit` 개. comm 은 basename, rss 는 KiB → MB 정수
pub fn parse_ps(text: &str, limit: i64) -> Vec<Value> {
    if text.is_empty() || limit <= 0 {
        return Vec::new();
    }
    let mut rows: Vec<(f64, Value)> = Vec::new();
    for line in text.lines() {
        let s = skip_ws(line);
        let (num, rest) = take_num(s);
        if num.is_empty() {
            continue;
        }
        let r = skip_ws(rest);
        if r.len() == rest.len() {
            continue;
        }
        let end = r.find(|c: char| !c.is_ascii_digit()).unwrap_or(r.len());
        if end == 0 {
            continue;
        }
        let after = &r[end..];
        let comm_part = skip_ws(after);
        if comm_part.len() == after.len() {
            continue;
        }
        let comm = py_strip(comm_part);
        if comm.is_empty() {
            continue;
        }
        let Some(cpu) = py_float(num) else { continue };
        let Ok(rss) = r[..end].parse::<i128>() else { continue };
        let trimmed = comm.trim_end_matches('/');
        let base = trimmed.rsplit('/').next().unwrap_or("");
        let name = if base.is_empty() { comm } else { base };
        let cpu = round_to(cpu, 1);
        rows.push((
            cpu,
            json::object(vec![
                ("comm", Value::Str(name.to_string())),
                ("cpu", Value::Float(cpu)),
                ("rss_mb", Value::Int((rss as f64 / 1024.0).round_ties_even() as i128)),
            ]),
        ));
    }
    rows.sort_by(|a, b| b.0.partial_cmp(&a.0).unwrap_or(std::cmp::Ordering::Equal));
    rows.into_iter().take(limit as usize).map(|(_, v)| v).collect()
}

/// `ioreg -r -d 1 -w 0 -c IOAccelerator` 의 PerformanceStatistics → (gpu, note). 가속기가 여럿이면
/// util 은 max, 메모리는 합. Apple Silicon 은 통합 메모리라 `mem_total_bytes` 는 null
pub fn parse_ioreg_gpu(text: &str) -> (Option<Value>, Option<String>) {
    let none = || (None, Some("no IOAccelerator PerformanceStatistics".to_string()));
    if text.is_empty() {
        return none();
    }
    let mut blocks = Vec::new();
    let mut from = 0;
    while let Some(i) = text[from..].find("\"PerformanceStatistics\"").map(|i| i + from) {
        let rest = skip_ws(&text[i + "\"PerformanceStatistics\"".len()..]);
        from = i + 1;
        let Some(rest) = rest.strip_prefix('=') else { continue };
        let Some(rest) = skip_ws(rest).strip_prefix('{') else { continue };
        let Some(end) = rest.find('}') else { continue };
        blocks.push(&rest[..end]);
    }
    if blocks.is_empty() {
        return none();
    }
    let (mut utils, mut mems) = (Vec::new(), Vec::new());
    for block in blocks {
        let mut stats: Vec<(String, i128)> = Vec::new();
        let mut s = block;
        while let Some(q) = s.find('"') {
            let after = &s[q + 1..];
            let Some(close) = after.find('"') else { break };
            let key = &after[..close];
            let rest = skip_ws(&after[close + 1..]);
            s = &after[close + 1..];
            if key.is_empty() {
                continue;
            }
            let Some(rest) = rest.strip_prefix('=') else { continue };
            let rest = skip_ws(rest);
            let neg = rest.starts_with('-');
            let digits = if neg { &rest[1..] } else { rest };
            let end = digits.find(|c: char| !c.is_ascii_digit()).unwrap_or(digits.len());
            if end == 0 {
                continue;
            }
            let n: i128 = digits[..end].parse().unwrap_or(0);
            let n = if neg { -n } else { n };
            match stats.iter_mut().find(|(k, _)| k == key) {
                Some(slot) => slot.1 = n,
                None => stats.push((key.to_string(), n)),
            }
        }
        if let Some((_, u)) = stats.iter().find(|(k, _)| k == "Device Utilization %") {
            utils.push(*u);
        }
        if let Some((_, m)) = stats.iter().find(|(k, _)| k == "In use system memory") {
            mems.push(*m);
        }
    }
    if utils.is_empty() && mems.is_empty() {
        return (None, Some("PerformanceStatistics without utilization or memory keys".into()));
    }
    let int = |v: Option<i128>| v.map_or(Value::Null, Value::Int);
    let gpu = json::object(vec![
        ("util_pct", int(utils.iter().copied().max())),
        ("mem_used_bytes", int((!mems.is_empty()).then(|| mems.iter().sum()))),
        ("mem_total_bytes", Value::Null),
        ("source", Value::Str("ioreg".into())),
    ]);
    (Some(gpu), None)
}

pub fn parse_sysctl_int(text: &str) -> Option<i128> {
    py_strip(text).split_whitespace().next()?.parse().ok()
}

pub fn parse_proc_loadavg(text: &str) -> Option<[f64; 3]> {
    let mut s = skip_ws(text);
    let mut vals = [0f64; 3];
    for (k, slot) in vals.iter_mut().enumerate() {
        let (num, rest) = take_num(s);
        if num.is_empty() {
            return None;
        }
        *slot = py_float(num)?;
        if k < 2 {
            let r = skip_ws(rest);
            if r.len() == rest.len() {
                return None;
            }
            s = r;
        }
    }
    Some(vals)
}

/// MemTotal · MemAvailable(kB) → bytes. MemAvailable 이 없으면(옛 커널) used 는 null
pub fn parse_proc_meminfo(text: &str) -> Value {
    let mut values: Vec<(String, i128)> = Vec::new();
    for line in text.lines() {
        let Some((key, rest)) = line.split_once(':') else { continue };
        if key.is_empty() || !key.chars().all(|c| c.is_alphanumeric() || c == '_') {
            continue;
        }
        let r = skip_ws(rest);
        if r.len() == rest.len() {
            continue;
        }
        let end = r.find(|c: char| !c.is_ascii_digit()).unwrap_or(r.len());
        if end == 0 || !skip_ws(&r[end..]).starts_with("kB") {
            continue;
        }
        let n: i128 = r[..end].parse().unwrap_or(0);
        match values.iter_mut().find(|(k, _)| k == key) {
            Some(slot) => slot.1 = n,
            None => values.push((key.to_string(), n)),
        }
    }
    let get = |k: &str| values.iter().find(|(key, _)| key == k).map(|(_, v)| *v);
    let total = get("MemTotal");
    let avail = get("MemAvailable");
    let int = |v: Option<i128>| v.map_or(Value::Null, Value::Int);
    let used = match (total, avail) {
        (Some(t), Some(a)) => Some((t - a) * 1024),
        _ => None,
    };
    json::object(vec![
        ("total_bytes", int(total.map(|t| t * 1024))),
        ("used_bytes", int(used)),
        ("compressed_bytes", Value::Null),
    ])
}

fn cpu_fields(text: &str) -> Option<Vec<i128>> {
    let line = text.lines().find(|l| l.starts_with("cpu "))?;
    line.split_whitespace().skip(1).map(|x| x.parse::<i128>().ok()).collect()
}

/// 두 /proc/stat 표본의 `cpu` 줄 차분. total 이 0 이면 None
pub fn parse_proc_stat_cpu(first: &str, second: &str) -> Option<Value> {
    let a = cpu_fields(first)?;
    let b = cpu_fields(second)?;
    if a.len() < 4 || b.len() < 4 {
        return None;
    }
    let n = a.len().min(b.len());
    let delta: Vec<i128> = (0..n).map(|i| b[i] - a[i]).collect();
    if delta.iter().any(|d| *d < 0) {
        return None; // 카운터가 줄었다(재부팅 · 오버플로) — 모른다
    }
    let total: i128 = delta.iter().take(8).sum();
    if total <= 0 {
        return None;
    }
    let at = |i: usize| if i < n { delta[i] } else { 0 };
    let pct = |v: i128| round_to((v as f64 / total as f64 * 100.0).clamp(0.0, 100.0), 2);
    let idle = pct(at(3) + at(4));
    Some(json::object(vec![
        ("user", Value::Float(pct(at(0) + at(1)))),
        ("sys", Value::Float(pct(at(2) + at(5) + at(6)))),
        ("idle", Value::Float(idle)),
        ("busy", Value::Float(round_to(100.0 - idle, 2))),
    ]))
}

/// `nvidia-smi --query-gpu=utilization.gpu,memory.used,memory.total --format=csv,noheader,nounits`
pub fn parse_nvidia_smi(text: &str) -> Option<Value> {
    let first = py_strip(text).lines().next().unwrap_or("");
    if first.is_empty() {
        return None;
    }
    let lowered = first.to_lowercase();
    if ["failed", "error", "not found", "couldn't", "unable"].iter().any(|h| lowered.contains(h)) {
        return None;
    }
    let parts: Vec<&str> = first.split(',').map(py_strip).collect();
    if parts.len() < 3 {
        return None;
    }
    let num = |s: &str| s.parse::<f64>().ok().filter(|f| f.is_finite()).map(|f| f.trunc() as i128);
    let (util, used, total) = (num(parts[0])?, num(parts[1])?, num(parts[2])?);
    // MiB → 바이트. `<< 20` 은 i128 을 넘으면 감싸 돌아(2^108 MiB 가 0 바이트) 말이 되는 값으로 보인다 — 넘치면 끝값에 붙여 두어
    // `plausible_gpu` 가 거른다(Python 은 큰 정수를 그대로 쓰지만 i64 를 넘는 값은 어느 쪽도 믿지 않는다)
    let bytes = |mib: i128| mib.saturating_mul(1 << 20); // mutcheck: rs-windows-gpu-mib-wraps-into-bytes
    Some(json::object(vec![
        ("util_pct", Value::Int(util)),
        ("mem_used_bytes", Value::Int(bytes(used))),
        ("mem_total_bytes", Value::Int(bytes(total))),
        ("source", Value::Str("nvidia-smi".into())),
    ]))
}

// ── 표본 (Python `HostSampler`) ──────────────────────────────────────────────

/// 그 경로가 앉은 파일 시스템의 사용량(Python `shutil.disk_usage`)
pub fn disk_usage(path: &std::path::Path) -> Option<Value> {
    let (used, free, total) = crate::os::disk_usage(path)?;
    Some(json::object(vec![
        ("used_bytes", Value::Int(used)),
        ("free_bytes", Value::Int(free)),
        ("total_bytes", Value::Int(total)),
        ("path", Value::Str(path.to_string_lossy().into_owned())),
    ]))
}

fn loadavg() -> Option<[f64; 3]> {
    let l = crate::os::loadavg()?;
    Some([round_to(l[0], 2), round_to(l[1], 2), round_to(l[2], 2)])
}

fn cpu_count() -> Option<i128> {
    crate::os::online_cpus().map(i128::from)
}

fn load_value(l: Option<[f64; 3]>) -> Value {
    l.map_or(Value::Null, |l| Value::Array(l.iter().map(|v| Value::Float(*v)).collect()))
}

/// 표본 하나 — heartbeat 에 싣는 키 순서(Python `host_json` 에서 `name` · `source` · `sampled_at` ·
/// `age_seconds` · `stale` 을 뺀 것)
#[derive(Debug, Clone)]
pub struct Sample {
    pub sampled_at: f64,
    pub doc: Value,
}

/// 수집 한 번의 날것
pub struct Raw {
    pub cpu: Option<Value>,
    pub memory: Value,
    pub load: Option<[f64; 3]>,
    pub top: Vec<Value>,
    pub gpu: Option<Value>,
    pub gpu_note: Option<String>,
    pub gpu_note_code: Option<String>,
}

/// `[host] interval_seconds` 마다 표본 하나(Python `HostSampler`)
pub struct Sampler {
    pub cfg: Host,
    pub disk_path: std::path::PathBuf,
    latest: Mutex<Option<Sample>>,
    history: Mutex<VecDeque<Value>>,
    pub error: Mutex<Option<String>>,
    /// 앞 표본의 CPU 시간(Windows — 차분이라 첫 표본은 cpu 가 null 이다)
    cpu_times: Mutex<Option<(u64, u64, u64)>>,
}

impl Sampler {
    pub fn new(cfg: Host, disk_path: std::path::PathBuf) -> Arc<Sampler> {
        Arc::new(Sampler {
            cfg,
            disk_path,
            latest: Mutex::new(None),
            history: Mutex::new(VecDeque::new()),
            error: Mutex::new(None),
            cpu_times: Mutex::new(None),
        })
    }

    fn collect_mac(&self) -> Raw {
        let vm = parse_vm_stat(&run_ok(&["vm_stat"]).unwrap_or_default());
        let total = parse_sysctl_int(&run_ok(&["sysctl", "-n", "hw.memsize"]).unwrap_or_default());
        let top_text = run_ok(&["top", "-l", "2", "-n", "0", "-s", "1"]).unwrap_or_default();
        let cpu = parse_top_cpu(&top_text);
        let load = loadavg().or_else(|| parse_top_load(&top_text));
        let top = parse_ps(&run_ok(&["ps", "-Aro", "%cpu=,rss=,comm="]).unwrap_or_default(), self.cfg.top_processes);
        let (gpu, note, code) = if self.cfg.gpu == "off" {
            (None, Some("disabled".to_string()), Some(GPU_NO_GPU.to_string()))
        } else {
            let (gpu, note) = parse_ioreg_gpu(&run_ok(&["ioreg", "-r", "-d", "1", "-w", "0", "-c", "IOAccelerator"]).unwrap_or_default());
            let code = gpu.is_none().then(|| GPU_SAMPLER_FAILED.to_string());
            (gpu, note, code)
        };
        Raw { cpu, memory: mac_memory(vm.as_deref(), total), load, top, gpu, gpu_note: note, gpu_note_code: code }
    }

    fn collect_linux(&self, wait: &dyn Fn(f64) -> bool) -> Raw {
        let load = parse_proc_loadavg(&read_file("/proc/loadavg").unwrap_or_default()).or_else(loadavg);
        let memory = parse_proc_meminfo(&read_file("/proc/meminfo").unwrap_or_default());
        let first = read_file("/proc/stat").unwrap_or_default();
        if !first.is_empty() {
            wait(PROC_STAT_DELTA_SECONDS);
        }
        let second = read_file("/proc/stat").unwrap_or_default();
        let cpu = if !first.is_empty() && !second.is_empty() { parse_proc_stat_cpu(&first, &second) } else { None };
        let top = parse_ps(&run_ok(&["ps", "-eo", "%cpu=,rss=,comm=", "--sort=-%cpu"]).unwrap_or_default(), self.cfg.top_processes);
        let (gpu, note, code) = self.nvidia_gpu();
        Raw { cpu, memory, load, top, gpu, gpu_note: note, gpu_note_code: code }
    }

    /// `nvidia-smi` 로 잰 GPU 칸과 그 쪽지(Linux · Windows 가 같다)
    fn nvidia_gpu(&self) -> (Option<Value>, Option<String>, Option<String>) {
        let (mut gpu, mut note, mut code) = (None, None, None);
        if self.cfg.gpu == "off" {
            note = Some("disabled".into());
            code = Some(GPU_NO_GPU.into());
        } else {
            let tool = if platform() == "windows" {
                nvidia_smi_argv0(std::env::var("SystemRoot").ok().as_deref(), &|p| std::path::Path::new(p).is_file())
            } else {
                "nvidia-smi".to_string()
            };
            let argv = [tool.as_str(), "--query-gpu=utilization.gpu,memory.used,memory.total", "--format=csv,noheader,nounits"];
            match run_ok(&argv) {
                None => {
                    note = Some("nvidia-smi not found".into());
                    code = Some(GPU_NO_SAMPLER.into());
                }
                Some(out) => {
                    gpu = parse_nvidia_smi(&out).filter(|g| platform() != "windows" || plausible_gpu(g));
                    if gpu.is_none() {
                        note = Some("nvidia-smi returned no usable data".into());
                        code = Some(GPU_SAMPLER_FAILED.into());
                    }
                }
            }
        }
        (gpu, note, code)
    }

    /// Windows — `GetSystemTimes` 의 차분(앞 표본이 없으면 cpu 는 null) · `GlobalMemoryStatusEx` · GPU.
    /// 부하 평균은 없어 load 는 null 이고(0 이 아니다) 상위 프로세스는 비어 있다(Python `_collect_windows`)
    fn collect_windows(&self) -> Raw {
        let now = crate::os::system_times();
        let before = std::mem::replace(&mut *lock(&self.cpu_times), now);
        let (gpu, note, code) = self.nvidia_gpu();
        Raw {
            cpu: windows_cpu(before, now),
            memory: windows_memory(crate::os::memory()),
            load: None,
            top: Vec::new(),
            gpu,
            gpu_note: note,
            gpu_note_code: code,
        }
    }

    /// 한 번 수집해 마지막 표본과 이력을 갱신한다. 전부 실패면 None 과 `error`
    pub fn sample_once(&self, now: f64, wait: &dyn Fn(f64) -> bool) -> Option<Sample> {
        let raw = match platform() {
            "darwin" => self.collect_mac(),
            "linux" => self.collect_linux(wait),
            "windows" => self.collect_windows(),
            other => {
                *lock(&self.error) = Some(format!("sampler: unsupported platform {other}"));
                return None;
            }
        };
        Some(self.record(raw, now))
    }

    /// 수집한 것을 표본으로 — 시험은 날것을 넣는다
    pub fn record(&self, raw: Raw, now: f64) -> Sample {
        let used = raw.memory.get("used_bytes").cloned().unwrap_or(Value::Null);
        let disk = disk_usage(&self.disk_path);
        let busy = raw.cpu.as_ref().and_then(|c| c.get("busy")).cloned().unwrap_or(Value::Null);
        let util = raw.gpu.as_ref().and_then(|g| g.get("util_pct")).cloned().unwrap_or(Value::Null);
        let entry = json::object(vec![
            ("at", Value::Str(iso_seconds(now))),
            ("cpu_busy", busy),
            ("mem_used_bytes", used),
            ("gpu_util_pct", util),
        ]);
        let history = {
            let mut h = lock(&self.history);
            h.push_back(entry);
            while h.len() > self.cfg.history_samples.max(1) as usize {
                h.pop_front();
            }
            Value::Array(h.iter().cloned().collect())
        };
        let nonempty = |v: Option<Value>| v.filter(|v| !matches!(v, Value::Object(o) if o.is_empty())).unwrap_or(Value::Null);
        let doc = json::object(vec![
            ("interval_seconds", Value::Float(self.cfg.interval_seconds as f64)),
            ("os", Value::Str(platform().into())),
            ("cores", cpu_count().map_or(Value::Null, Value::Int)),
            ("load", load_value(raw.load)),
            ("cpu", nonempty(raw.cpu)),
            ("memory", nonempty(Some(raw.memory))),
            ("gpu", nonempty(raw.gpu)),
            ("disk", nonempty(disk)),
            ("gpu_note", json::opt_str(raw.gpu_note.as_deref())),
            ("gpu_note_code", json::opt_str(raw.gpu_note_code.as_deref())),
            ("top", Value::Array(raw.top)),
            ("history", history),
        ]);
        let sample = Sample { sampled_at: now, doc };
        *lock(&self.latest) = Some(sample.clone());
        *lock(&self.error) = None;
        sample
    }

    /// 전부 실패한 수집인가(cpu · 메모리 used · 부하가 모두 모름) — Python `sample_once` 의 거름
    pub fn all_failed(raw: &Raw) -> bool {
        raw.cpu.is_none() && raw.memory.get("used_bytes").is_none_or(|v| *v == Value::Null) && raw.load.is_none()
    }

    /// heartbeat 에 실을 표본. 없거나 낡았으면(3 × 주기를 넘긴 나이) None — 아예 안 보낸다(M5f §3.1)
    pub fn heartbeat_doc(&self, now: f64) -> Option<Value> {
        let latest = lock(&self.latest).clone()?;
        let age = now - latest.sampled_at;
        if age > STALE_MULTIPLIER * self.cfg.interval_seconds as f64 { // mutcheck: rs-stale-host-sample-sent
            return None;
        }
        Some(latest.doc)
    }

    /// 표본 스레드 — 멈출 때까지 `max(2, interval)` 마다
    pub fn start(self: &Arc<Self>, wait: Wait, now: Arc<dyn Fn() -> f64 + Send + Sync>) -> std::io::Result<std::thread::JoinHandle<()>> {
        let me = Arc::clone(self);
        std::thread::Builder::new().name("rcm-hostsample".into()).spawn(move || {
            let interval = (me.cfg.interval_seconds as f64).max(2.0);
            while !wait(0.0) {
                let started = Instant::now();
                let raw = match platform() {
                    "darwin" => Some(me.collect_mac()),
                    "linux" => Some(me.collect_linux(&*wait)),
                    "windows" => Some(me.collect_windows()),
                    _ => None,
                };
                match raw {
                    Some(raw) if !Sampler::all_failed(&raw) => {
                        me.record(raw, now());
                    }
                    Some(_) => {
                        *lock(&me.error) = Some("sampler: all collectors failed (cpu, memory, load are unknown)".into());
                    }
                    None => *lock(&me.error) = Some(format!("sampler: unsupported platform {}", platform())),
                }
                let took = started.elapsed().as_secs_f64();
                if wait((interval - took).max(0.5)) {
                    break;
                }
            }
        })
    }
}

/// UTC · 초 단위 · `Z`(Python `core.status.iso`)
pub fn iso_seconds(epoch: f64) -> String {
    let secs = epoch.floor() as i64;
    let days = secs.div_euclid(86_400);
    let rem = secs.rem_euclid(86_400);
    let (y, m, d) = civil_from_days(days);
    format!("{y:04}-{m:02}-{d:02}T{:02}:{:02}:{:02}Z", rem / 3600, (rem / 60) % 60, rem % 60)
}

fn civil_from_days(z: i64) -> (i64, u32, u32) {
    let z = z + 719_468;
    let era = z.div_euclid(146_097);
    let doe = z.rem_euclid(146_097);
    let yoe = (doe - doe / 1460 + doe / 36_524 - doe / 146_096) / 365;
    let y = yoe + era * 400;
    let doy = doe - (365 * yoe + yoe / 4 - yoe / 100);
    let mp = (5 * doy + 2) / 153;
    let d = (doy - (153 * mp + 2) / 5 + 1) as u32;
    let m = if mp < 10 { mp + 3 } else { mp - 9 } as u32;
    (if m <= 2 { y + 1 } else { y }, m, d)
}

#[cfg(test)]
mod tests {
    // `#[cfg(unix)]` 가 붙은 시험 · 도우미는 POSIX 도구(sh · 신호 · 모드 · 심볼릭 링크)에 기댄다. 그 시험이
    // 지키는 규칙의 Windows 짝은 `#[cfg(windows)]` 시험이 따로 지킨다. 나머지는 두 OS 에서 같이 돈다
    use super::*;

    fn vector() -> Value {
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../../tests/vectors/worker/host.json");
        json::parse(&std::fs::read_to_string(path).unwrap()).unwrap()
    }

    fn cases(doc: &Value, group: &str) -> Vec<Value> {
        match doc.get(group) {
            Some(Value::Array(items)) => items.clone(),
            _ => panic!("no {group} in the vector"),
        }
    }

    fn s<'a>(c: &'a Value, k: &str) -> &'a str {
        c.get(k).and_then(Value::as_str).unwrap_or("")
    }

    fn triple(v: Option<[f64; 3]>) -> Value {
        load_value(v)
    }

    fn pairs(v: Option<Vec<(String, i128)>>) -> Value {
        v.map_or(Value::Null, |v| Value::Object(v.into_iter().map(|(k, n)| (k, Value::Int(n))).collect()))
    }

    fn opt(v: Option<Value>) -> Value {
        v.unwrap_or(Value::Null)
    }

    fn same(got: &Value, want: &Value, what: &str) {
        assert!(got.same(want), "{what}: got {} want {}", json::dumps_sorted(got), json::dumps_sorted(want));
    }

    #[test]
    fn rw19_b_the_parsers_answer_what_python_answers() {
        let doc = vector();
        let mut n = 0;
        for c in cases(&doc, "parsers") {
            let input = s(&c, "input");
            let want = c.get("expect").unwrap();
            let got = match s(&c, "fn") {
                "parse_vm_stat" => pairs(parse_vm_stat(input)),
                "parse_top_cpu" => opt(parse_top_cpu(input)),
                "parse_top_load" => triple(parse_top_load(input)),
                "parse_ps" => Value::Array(parse_ps(input, c.get("limit").and_then(Value::as_py_int).unwrap_or(5) as i64)),
                "parse_ioreg_gpu" => {
                    let (g, note) = parse_ioreg_gpu(input);
                    Value::Array(vec![opt(g), json::opt_str(note.as_deref())])
                }
                "parse_sysctl_int" => parse_sysctl_int(input).map_or(Value::Null, Value::Int),
                "parse_proc_loadavg" => triple(parse_proc_loadavg(input)),
                "parse_proc_meminfo" => parse_proc_meminfo(input),
                "parse_proc_stat_cpu" => opt(parse_proc_stat_cpu(input, s(&c, "second"))),
                "parse_nvidia_smi" => opt(parse_nvidia_smi(input)),
                "parse_os_release" => Value::Object(parse_os_release(input).into_iter().map(|(k, v)| (k, Value::Str(v))).collect()),
                "ioreg_platform_uuid" => json::opt_str(ioreg_platform_uuid(input).as_deref()),
                "mac_memory" => {
                    let vm = parse_vm_stat(input);
                    mac_memory(vm.as_deref(), c.get("total").and_then(Value::as_py_int))
                }
                other => panic!("unknown parser {other}"),
            };
            same(&got, want, &format!("{} {:?}", s(&c, "fn"), c.get("id")));
            n += 1;
        }
        assert_eq!(n, 46);
    }

    #[cfg(unix)]
    fn alive(pid: i32) -> bool {
        // SAFETY: 신호 0 은 존재만 본다
        unsafe { libc::kill(pid, 0) == 0 }
    }

    #[cfg(unix)]
    #[test]
    fn p6_t1_a_grandchild_holding_stdout_does_not_hold_the_command_past_its_timeout() {
        // P6-1 T1 — 명령은 바로 끝났는데 그 손자가 stdout 파이프를 쥐고 남는다. Python
        // `subprocess.run(timeout=)` 은 그래도 시한에서 끝나 None 이다. 시한 안에 stdout 을 다 못 읽으면
        // None 이고, 그 명령의 그룹(자기 세션)을 끝내 손자도 남지 않는다
        let d = std::env::temp_dir().join(format!("rcmw-host-t1-{}-{}", std::process::id(), crate::client::session_id()));
        std::fs::create_dir_all(&d).unwrap();
        let pidfile = d.join("grandchild.pid");
        // 손자는 시한(1초)보다 오래 산다. 짧게 둔다 — 변이(시한 없이 기다림)가 그만큼만 걸린다
        let script = format!("sleep 5 & echo $! > {}; echo hi", pidfile.display());
        let got = run_command(&["/bin/sh", "-c", &script], None, Duration::from_secs(1));
        let pid: Option<i32> = std::fs::read_to_string(&pidfile).ok().and_then(|t| t.trim().parse().ok());
        let gone = pid.is_none_or(|p| {
            let until = Instant::now() + Duration::from_secs(10);
            while alive(p) && Instant::now() < until {
                std::thread::sleep(Duration::from_millis(20));
            }
            !alive(p)
        });
        if let Some(p) = pid.filter(|p| alive(*p)) {
            // SAFETY: 이 시험이 띄운 sleep 이다 — 고침이 퇴행해도 남기지 않는다
            unsafe { libc::kill(p, libc::SIGKILL) };
        }
        let _ = std::fs::remove_dir_all(&d);
        assert_eq!(got, None, "the command waited for its grandchild's pipe past the timeout");
        assert!(gone, "the grandchild {pid:?} outlived the timeout");
    }

    #[cfg(unix)]
    #[test]
    fn triage1_l3_the_pipe_held_path_kills_the_group_before_it_reaps_the_leader() {
        // triage-1 L3 — 명령은 바로 끝났는데 손자가 stdout 을 쥐고 시한을 넘긴다. 그 갈래는 그룹을
        // killpg 로 끝내는데, 그때 우두머리는 아직 거두지 않은 좀비여야 한다(좀비가 pid = pgid 를 쥔다).
        // 이미 거뒀으면 그룹이 비었을 때(손자가 제 setsid 로 나갔을 때) 그 번호가 남의 그룹에 다시 쓰일
        // 수 있다. probe.rs 의 P6-1 T4 와 같은 순서다
        let nanos = std::time::SystemTime::now().duration_since(std::time::UNIX_EPOCH).map(|t| t.subsec_nanos()).unwrap_or(0);
        let pattern = format!("sleep 5.{}{nanos:09}", std::process::id());
        KILLPG_UNREAPED.with(|k| k.borrow_mut().clear());
        let got = run_command(&["/bin/sh", "-c", &format!("{pattern} & echo hi")], None, Duration::from_secs(1));
        let kills = KILLPG_UNREAPED.with(|k| std::mem::take(&mut *k.borrow_mut()));
        // 고침이 퇴행해 손자가 남아도 이 시험만의 인자로 거둔다
        let _ = Command::new("pkill").args(["-9", "-f", &pattern]).status();
        assert_eq!(got, None, "the command waited for its grandchild's pipe past the timeout");
        assert!(!kills.is_empty(), "the pipe held past the timeout but the group was never killed");
        assert!(kills.iter().all(|unreaped| *unreaped), "killpg went to a leader that was already reaped: {kills:?}");
    }

    #[test]
    fn rw19_b_real_arch_and_host_key_are_pythons() {
        let doc = vector();
        assert_eq!((cases(&doc, "real_arch").len(), cases(&doc, "host_key").len()), (7, 4));
        for c in cases(&doc, "real_arch") {
            let arg = |k: &str| c.get(k).and_then(Value::as_str);
            let (a, r) = real_arch(arg("machine"), arg("arm64"), arg("translated"));
            let got = Value::Array(vec![json::opt_str(a.as_deref()), r.map_or(Value::Null, Value::Bool)]);
            same(&got, c.get("expect").unwrap(), "real_arch");
        }
        for c in cases(&doc, "host_key") {
            let raw = c.get("raw").and_then(Value::as_str);
            assert_eq!(host_key_from(raw, s(&c, "worker")), s(&c, "expect"));
        }
    }

    #[test]
    fn rw19_a_host_facts_have_the_nine_keys_in_order_and_the_fronts_python() {
        let facts = host_facts(Some("3.11.15"));
        let Value::Object(items) = &facts else { panic!() };
        let keys: Vec<&str> = items.iter().map(|(k, _)| k.as_str()).collect();
        assert_eq!(keys, HOST_KEYS);
        assert_eq!(facts.get("python"), Some(&Value::Str("3.11.15".into())));
        assert_eq!(facts.get("os").and_then(Value::as_str), Some(platform()));
        assert!(matches!(facts.get("root"), Some(Value::Bool(_))));
        if platform() == "darwin" {
            // 이 맥에서 Python `hostsample.host_facts()` 가 내는 타입과 같다(골든 `host` 칸)
            assert!(matches!(facts.get("os_release"), Some(Value::Str(_))));
            assert_eq!(facts.get("os_like"), Some(&Value::Null));
            assert!(matches!(facts.get("arch"), Some(Value::Str(_))));
            assert!(matches!(facts.get("rosetta"), Some(Value::Bool(_))));
            assert_eq!(facts.get("container"), Some(&Value::Bool(false)));
        }
        assert_eq!(host_facts(None).get("python"), Some(&Value::Null));
    }

    #[test]
    fn rw19_b_both_hardware_id_branches_answer_what_python_answers() {
        // RW19 (b) — 벡터 `hardware_id` 의 행마다 플랫폼 · `ioreg` 출력 · 파일을 바꿔 Python
        // `hostsample.hardware_id` 와 같은 원문과 같은 `host_key` 가 나온다. Linux 갈래(`/etc/machine-id`
        // 가 먼저, 비었거나 없으면 `/var/lib/dbus/machine-id`)도 이 맥에서 지난다
        let doc = vector();
        let rows = cases(&doc, "hardware_id");
        assert_eq!(rows.len(), 11);
        for c in rows {
            let ioreg = c.get("ioreg").and_then(Value::as_str).map(str::to_string);
            let files = c.get("files").cloned().unwrap_or(Value::Null);
            let read = |p: &str| files.get(p).and_then(Value::as_str).map(str::to_string);
            let raw = hardware_id_from(s(&c, "platform"), &|| ioreg.clone(), &read);
            assert_eq!(json::opt_str(raw.as_deref()), c.get("expect").cloned().unwrap(), "{}", s(&c, "id"));
            assert_eq!(host_key_from(raw.as_deref(), "build-02"), s(&c, "host_key"), "{}", s(&c, "id"));
        }
    }

    #[test]
    fn rw19_b_hardware_id_hashes_to_a_stable_host_key() {
        let raw = hardware_id();
        let key = host_key_from(raw.as_deref(), "w");
        if platform() == "darwin" {
            // 이 맥에서 `ioreg` 가 UUID 줄을 내면 대체값(`worker:<이름>`)은 받지 않는다 — Python
            // `hostsample.hardware_id` 와의 같음은 `tests/test_rust_extras_m5u.py` 의 RW19 e2e 가 본다
            let out = std::process::Command::new("/usr/sbin/ioreg").args(["-rd1", "-c", "IOPlatformExpertDevice"]).output();
            if out.is_ok_and(|o| String::from_utf8_lossy(&o.stdout).contains("\"IOPlatformUUID\"")) {
                assert!(raw.is_some(), "ioreg answers on this Mac but hardware_id is None");
            }
        }
        if raw.is_some() {
            assert_eq!(key.len(), 16);
            assert!(key.chars().all(|c| c.is_ascii_hexdigit()));
            assert_eq!(key, host_key_from(hardware_id().as_deref(), "other-name"));
        } else {
            assert_eq!(key, "worker:w");
        }
    }

    fn sampler(interval: i64, history: i64) -> Arc<Sampler> {
        let cfg = Host { interval_seconds: interval, gpu: "auto".into(), top_processes: 5, history_samples: history };
        Sampler::new(cfg, std::env::temp_dir())
    }

    fn raw() -> Raw {
        Raw {
            cpu: parse_top_cpu("CPU usage: 10.0% user, 5.0% sys, 85.0% idle"),
            memory: mac_memory(None, Some(1 << 30)),
            load: Some([1.0, 2.0, 3.0]),
            top: Vec::new(),
            gpu: None,
            gpu_note: Some("no IOAccelerator PerformanceStatistics".into()),
            gpu_note_code: Some(GPU_SAMPLER_FAILED.into()),
        }
    }

    #[test]
    fn rw19_d_a_stale_sample_is_not_sent() {
        let s = sampler(5, 60);
        assert_eq!(s.heartbeat_doc(1000.0), None);
        s.record(raw(), 1000.0);
        assert!(s.heartbeat_doc(1015.0).is_some(), "exactly 3 × interval is not stale yet");
        assert_eq!(s.heartbeat_doc(1015.5), None, "a stale sample was sent");
    }

    #[test]
    fn rw19_d_the_heartbeat_sample_has_pythons_keys_and_a_bounded_history() {
        let s = sampler(5, 2);
        for t in [1000.0, 1005.0, 1010.0] {
            s.record(raw(), t);
        }
        let doc = s.heartbeat_doc(1010.0).unwrap();
        let Value::Object(items) = &doc else { panic!() };
        let keys: Vec<&str> = items.iter().map(|(k, _)| k.as_str()).collect();
        assert_eq!(
            keys,
            ["interval_seconds", "os", "cores", "load", "cpu", "memory", "gpu", "disk", "gpu_note", "gpu_note_code", "top", "history"]
        );
        assert_eq!(doc.get("interval_seconds"), Some(&Value::Float(5.0)));
        assert_eq!(doc.get("gpu"), Some(&Value::Null));
        let Some(Value::Array(h)) = doc.get("history") else { panic!() };
        assert_eq!(h.len(), 2);
        assert_eq!(h[1].get("at").and_then(Value::as_str), Some("1970-01-01T00:16:50Z"));
        let Value::Object(e) = &h[0] else { panic!() };
        assert_eq!(e.iter().map(|(k, _)| k.as_str()).collect::<Vec<_>>(), ["at", "cpu_busy", "mem_used_bytes", "gpu_util_pct"]);
        let disk = doc.get("disk").unwrap();
        assert!(matches!(disk.get("total_bytes"), Some(Value::Int(_))), "{}", json::dumps_sorted(disk));
        // 전부 실패한 수집은 표본이 아니다
        let mut bad = raw();
        bad.cpu = None;
        bad.load = None;
        assert!(Sampler::all_failed(&bad));
        assert!(!Sampler::all_failed(&raw()));
    }

    #[cfg(unix)]
    #[test]
    fn rw19_d_the_sampler_thread_measures_this_machine_and_stops() {
        let s = sampler(2, 60);
        let stop = Arc::new(crate::sender::Event::new());
        let s2 = stop.clone();
        let t = s.start(Arc::new(move |d| s2.wait(d)), Arc::new(crate::runner::wall)).unwrap();
        let until = Instant::now() + Duration::from_secs(20);
        while s.heartbeat_doc(crate::runner::wall()).is_none() && Instant::now() < until {
            std::thread::sleep(Duration::from_millis(20));
        }
        stop.set();
        let doc = s.heartbeat_doc(crate::runner::wall()).expect("no sample from this machine");
        assert!(matches!(doc.get("cores"), Some(Value::Int(n)) if *n > 0));
        assert!(t.join().is_ok());
    }

    // ── Windows (M17 R3, D1) — Python `hostparse.windows_*` · `hostsample._windows_facts` 의 짝 ──

    #[test]
    fn d1_windows_release_names_the_edition_the_way_pythons_platform_release_does() {
        assert_eq!(windows_release(10, 0, 26300, true).as_deref(), Some("11"));
        assert_eq!(windows_release(10, 0, 22000, true).as_deref(), Some("11"));
        assert_eq!(windows_release(10, 0, 21999, true).as_deref(), Some("10"));
        assert_eq!(windows_release(10, 0, 19045, true).as_deref(), Some("10"));
        assert_eq!(windows_release(6, 3, 9600, true).as_deref(), Some("8.1"));
        assert_eq!(windows_release(6, 1, 7601, true).as_deref(), Some("7"));
        assert_eq!(windows_release(10, 0, 26100, false).as_deref(), Some("2025Server"));
        assert_eq!(windows_release(10, 0, 20348, false).as_deref(), Some("2022Server"));
        assert_eq!(windows_release(10, 0, 17763, false).as_deref(), Some("2019Server"));
        assert_eq!(windows_release(10, 0, 14393, false).as_deref(), Some("2016Server"));
        assert_eq!(windows_release(4, 0, 1381, true), None, "a version the table does not know is unknown, not a guess");
    }

    #[test]
    fn d1_windows_arch_uses_the_names_the_other_platforms_use() {
        assert_eq!(windows_arch(Some("AMD64")).as_deref(), Some("x86_64"));
        assert_eq!(windows_arch(Some("amd64")).as_deref(), Some("x86_64"));
        assert_eq!(windows_arch(Some("ARM64")).as_deref(), Some("arm64"));
        assert_eq!(windows_arch(Some("x86")).as_deref(), Some("x86"), "an unknown name stays as it is");
        assert_eq!(windows_arch(Some("")), None);
        assert_eq!(windows_arch(None), None);
    }

    #[test]
    fn d1_windows_cpu_is_the_difference_of_two_system_time_readings() {
        let first = Some((100, 400, 200));
        // 유휴 +50 · 커널 +80(유휴를 품는다) · 사용자 +20 → 전체 100
        let got = windows_cpu(first, Some((150, 480, 220))).expect("a cpu reading");
        same(&got, &json::parse(r#"{"user":20.0,"sys":30.0,"idle":50.0,"busy":50.0}"#).unwrap(), "windows_cpu");
        let Value::Object(o) = &got else { panic!() };
        assert_eq!(o.iter().map(|(k, _)| k.as_str()).collect::<Vec<_>>(), ["user", "sys", "idle", "busy"]);
        assert!(windows_cpu(None, first).is_none(), "the first sample has nothing to subtract");
        assert!(windows_cpu(first, None).is_none());
        assert!(windows_cpu(first, Some((90, 480, 220))).is_none(), "a counter that went back is unknown");
        assert!(windows_cpu(first, first).is_none(), "a clock that did not move is unknown, not 0 %");
    }

    #[test]
    fn d1_windows_memory_is_total_minus_available_and_unknown_when_unread() {
        same(
            &windows_memory(Some((16, 6))),
            &json::parse(r#"{"total_bytes":16,"used_bytes":10,"compressed_bytes":null}"#).unwrap(),
            "windows_memory",
        );
        same(
            &windows_memory(None),
            &json::parse(r#"{"total_bytes":null,"used_bytes":null,"compressed_bytes":null}"#).unwrap(),
            "windows_memory(None)",
        );
    }

    #[cfg(windows)]
    #[test]
    fn d1_the_windows_facts_have_the_shape_the_python_worker_reports() {
        let facts = host_facts(Some("3.12.0"));
        let keys: Vec<&str> = match &facts {
            Value::Object(o) => o.iter().map(|(k, _)| k.as_str()).collect(),
            _ => panic!("not an object"),
        };
        assert_eq!(keys, HOST_KEYS);
        assert_eq!(facts.get("os").and_then(Value::as_str), Some("windows"));
        for null in ["os_like", "rosetta", "container", "package_manager"] {
            assert!(matches!(facts.get(null), Some(Value::Null)), "{null} is not null: {}", json::dumps_sorted(&facts));
        }
        assert!(matches!(facts.get("root"), Some(Value::Bool(_))));
        assert_eq!(facts.get("python").and_then(Value::as_str), Some("3.12.0"));
        let release = facts.get("os_release").and_then(Value::as_str).expect("os_release");
        assert!(release.chars().next().is_some_and(|c| c.is_ascii_digit()), "{release}");
        let arch = facts.get("arch").and_then(Value::as_str).expect("arch");
        assert!(["x86_64", "arm64", "x86", "ARM"].contains(&arch), "{arch}");
    }

    #[cfg(windows)]
    #[test]
    fn d1_the_windows_sampler_reads_memory_now_and_cpu_from_the_second_sample() {
        let s = sampler(2, 60);
        let first = s.collect_windows();
        assert!(first.cpu.is_none(), "the first sample has no earlier reading");
        assert!(first.load.is_none(), "Windows has no load average — null, not 0");
        assert!(first.top.is_empty());
        assert!(matches!(first.memory.get("total_bytes"), Some(Value::Int(n)) if *n > 0));
        assert!(matches!(first.memory.get("used_bytes"), Some(Value::Int(n)) if *n > 0));
        let until = Instant::now() + Duration::from_secs(10);
        let second = loop {
            std::thread::sleep(Duration::from_millis(300));
            let raw = s.collect_windows();
            if raw.cpu.is_some() || Instant::now() > until {
                break raw;
            }
        };
        let cpu = second.cpu.as_ref().expect("a cpu reading from the second sample");
        let busy = match cpu.get("busy") {
            Some(Value::Float(f)) => *f,
            other => panic!("busy is not a number: {other:?}"),
        };
        assert!((0.0..=100.0).contains(&busy), "{busy}");
        assert!(!Sampler::all_failed(&second));
    }

    #[cfg(windows)]
    #[test]
    fn d1_the_windows_machine_id_is_the_registrys_machine_guid() {
        let id = hardware_id().expect("this Windows has a MachineGuid");
        assert_eq!(id.trim(), id, "no padding");
        assert!(id.len() >= 32, "{id}");
        assert_ne!(host_key_from(Some(&id), "w"), "worker:w");
    }

    #[cfg(windows)]
    #[test]
    fn d1_a_windows_command_runs_hidden_and_is_ended_at_its_time_limit() {
        let (code, out) = run_command(&["cmd", "/c", "echo", "hello"], None, Duration::from_secs(20)).expect("cmd ran");
        assert_eq!((code, out.trim()), (0, "hello"));
        let began = Instant::now();
        let slow = run_command(&["ping", "-n", "30", "127.0.0.1"], None, Duration::from_millis(500));
        assert!(slow.is_none(), "a command past its time is None");
        assert!(began.elapsed() < Duration::from_secs(10), "{:?}", began.elapsed());
        assert!(run_command(&["no-such-tool-for-rcmw-tests"], None, Duration::from_secs(5)).is_none());
    }

    // ── R3 round 1 (S-F1 · S-F2 · B-F5 · B-F7) ──────────────────────────────────

    #[test]
    fn b_f7_a_token_that_cannot_be_read_is_unknown_not_not_elevated() {
        assert_eq!(root_from_token(false, false, false), None);
        assert_eq!(root_from_token(true, false, false), None);
        assert_eq!(root_from_token(true, true, false), Some(false));
        assert_eq!(root_from_token(true, true, true), Some(true));
        let facts = windows_facts_from(None, None, None, None);
        assert!(matches!(facts.get("root"), Some(Value::Null)), "{}", json::dumps_sorted(&facts));
    }

    #[test]
    fn b_f5_the_windows_facts_never_invent_what_windows_has_no_word_for() {
        let facts = windows_facts_from(Some("3.12.0"), Some((10, 0, 26100, true)), Some("AMD64"), Some(true));
        let keys: Vec<&str> = match &facts {
            Value::Object(o) => o.iter().map(|(k, _)| k.as_str()).collect(),
            _ => panic!("not an object"),
        };
        assert_eq!(keys, HOST_KEYS);
        assert_eq!(facts.get("os").and_then(Value::as_str), Some("windows"));
        assert_eq!(facts.get("os_release").and_then(Value::as_str), Some("11"));
        assert_eq!(facts.get("arch").and_then(Value::as_str), Some("x86_64"));
        assert!(matches!(facts.get("root"), Some(Value::Bool(true))));
        for null in ["os_like", "rosetta", "container", "package_manager"] {
            assert!(matches!(facts.get(null), Some(Value::Null)), "{null} is not null: {}", json::dumps_sorted(&facts));
        }
        // 못 읽은 것은 null 이다 — 지어내지 않는다
        let unread = windows_facts_from(None, None, None, Some(false));
        for null in ["os_release", "arch", "python"] {
            assert!(matches!(unread.get(null), Some(Value::Null)), "{null}: {}", json::dumps_sorted(&unread));
        }
        assert!(matches!(unread.get("root"), Some(Value::Bool(false))));
    }

    #[test]
    fn b_f5_the_machine_id_on_windows_is_the_guid_and_no_other_source() {
        let guid = || Some("GUID-1".to_string());
        let ioreg = || Some("\"IOPlatformUUID\" = \"IOREG\"".to_string());
        let read = |_: &str| Some("linux-id".to_string());
        assert_eq!(hardware_id_for("windows", &guid, &ioreg, &read).as_deref(), Some("GUID-1"));
        assert_eq!(hardware_id_for("windows", &|| None, &ioreg, &read), None, "an unread guid is not replaced by another source");
        assert_eq!(hardware_id_for("linux", &guid, &ioreg, &read).as_deref(), Some("linux-id"));
    }

    #[test]
    fn s_f2_nvidia_smi_is_looked_for_in_the_fixed_folders_before_path() {
        let sys = r"C:\Windows\System32\nvidia-smi.exe";
        let nv = r"C:\Program Files\NVIDIA Corporation\NVSMI\nvidia-smi.exe";
        assert_eq!(nvidia_smi_locations(Some(r"C:\Windows")), [sys, nv]);
        assert_eq!(nvidia_smi_locations(Some(r"D:\Win\")), [r"D:\Win\System32\nvidia-smi.exe", nv]);
        assert_eq!(nvidia_smi_locations(Some(r"..\evil")), [sys, nv], "a relative SystemRoot is not trusted");
        assert_eq!(nvidia_smi_locations(None), [sys, nv]);
        assert_eq!(nvidia_smi_argv0(None, &|q: &str| q == nv), nv);
        assert_eq!(nvidia_smi_argv0(None, &|q: &str| q == sys || q == nv), sys);
        assert_eq!(nvidia_smi_argv0(None, &|_: &str| false), "nvidia-smi", "PATH is the last place");
    }

    #[test]
    fn s_f2_a_gpu_reading_that_cannot_be_true_is_not_trusted() {
        let read = |t: &str| parse_nvidia_smi(t).expect("parsed");
        assert!(plausible_gpu(&read("0, 0, 0")));
        assert!(plausible_gpu(&read("100, 24000, 24576")));
        assert!(!plausible_gpu(&read("101, 1, 2")));
        assert!(!plausible_gpu(&read("-1, 1, 2")));
        assert!(!plausible_gpu(&read("5, -1, 2")));
        assert!(!plausible_gpu(&read("5, 1, 1e30")), "a total that overflows when shifted into bytes");
        assert!(!plausible_gpu(&read("5, 1e300, 2")));
    }

    #[test]
    fn f2_a_reading_that_wraps_when_shifted_into_bytes_is_not_trusted() {
        let read = |t: &str| parse_nvidia_smi(t).expect("parsed");
        // 3.2451855e32 MiB 는 2^108 에 가깝다 — `<< 20` 은 i128 을 감싸 돈다. 꼭 2^108 이면 0 바이트가 되어 말이 되는 값으로 보인다
        assert!(!plausible_gpu(&read("5, 1, 324518553658426726783156020576256")), "2^108 MiB wraps to 0 bytes");
        assert!(!plausible_gpu(&read("5, 324518553658426726783156020576256, 2")));
        assert!(!plausible_gpu(&read("5, 1, 3.2451855e32")), "a total that wraps around i128");
        assert!(!plausible_gpu(&read("5, 3.2451855e32, 2")), "a used value that wraps around i128");
        let doc = read("5, 1, 3.2451855e32");
        assert!(matches!(doc.get("mem_total_bytes"), Some(Value::Int(n)) if *n > i128::from(i64::MAX)), "{doc:?}");
        // 상한은 열린 구간이다 — 2^43 MiB 는 `i64` 바이트(2^63)를 넘는다
        assert!(plausible_gpu(&read("5, 1, 8796093022207")), "2^43 - 1 MiB still fits i64 bytes");
        assert!(!plausible_gpu(&read("5, 1, 8796093022208")), "2^43 MiB is 2^63 bytes");
        assert!(!plausible_gpu(&read("5, 8796093022208, 8796093022207")));
    }

    #[cfg(windows)]
    struct TempFiles(Vec<std::path::PathBuf>);
    #[cfg(windows)]
    impl Drop for TempFiles {
        fn drop(&mut self) {
            for p in &self.0 {
                let _ = std::fs::remove_file(p);
            }
        }
    }

    #[cfg(windows)]
    #[test]
    fn s_f1_a_tool_in_the_current_folder_is_not_found_through_a_relative_path_entry() {
        // PATH 의 `.` 은 상대 칸이다 — 현재 폴더의 같은 이름 파일을 띄우면 안 된다(Python `winrules._is_fixed`)
        let cmd_exe = std::path::PathBuf::from(std::env::var("SystemRoot").unwrap_or_else(|_| r"C:\Windows".into())).join(r"System32\cmd.exe");
        let planted = std::env::current_dir().unwrap().join("rcmw_sf1_planted_tool.exe");
        let _cleanup = TempFiles(vec![planted.clone()]);
        std::fs::copy(&cmd_exe, &planted).expect("plant a runnable file in the current folder");
        let env = [("PATH", r".;C:\rcmw-sf1-nowhere"), ("PATHEXT", ".EXE")];
        let ran = run_command(&["rcmw_sf1_planted_tool", "/c", "echo", "planted"], Some(&env), Duration::from_secs(10));
        assert!(ran.is_none(), "a relative PATH entry was searched: {ran:?}");
        // 같은 파일이 절대 칸에 있으면 찾는다 — 시험이 도구를 못 찾아서 통과하는 것을 막는다
        let dir = std::env::current_dir().unwrap();
        let abs = format!("{};C:\\rcmw-sf1-nowhere", dir.display());
        let env = [("PATH", abs.as_str()), ("PATHEXT", ".EXE")];
        let ran = run_command(&["rcmw_sf1_planted_tool", "/c", "echo", "planted"], Some(&env), Duration::from_secs(10));
        assert_eq!(ran.map(|(c, o)| (c, o.trim().to_string())), Some((0, "planted".to_string())));
    }

    #[cfg(windows)]
    #[test]
    fn s_f2_a_windows_command_gives_back_at_most_64_kib_of_output() {
        let big = std::env::temp_dir().join(format!("rcmw_sf2_big_{}.txt", std::process::id()));
        let _cleanup = TempFiles(vec![big.clone()]);
        std::fs::write(&big, "0123456789abcdef\n".repeat(12_000)).unwrap(); // ≈ 200 KB
        let path = big.to_string_lossy().into_owned();
        let (code, out) = run_command(&["cmd", "/c", "type", &path], None, Duration::from_secs(20)).expect("cmd ran");
        assert_eq!(code, 0);
        assert!(!out.is_empty() && out.len() <= 64 * 1024, "{} bytes", out.len());
    }
}
