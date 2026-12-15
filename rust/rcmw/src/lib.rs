//! rcmw — rcm 원격 워커의 Rust 바이너리(M5u, `docs/m5u-workplan.md`).
//!
//! PR2 에서는 하위 명령 둘이다.
//!
//! - `rcmw --version` — 버전 한 줄. `__version__` 과 같은 글자다(빌드 잠금,
//!   `tests/test_rust_build_m5u.py`).
//! - `rcmw supervise --parent <pid> --grace <초> -- <argv…>` — 되돌릴 수 없는 명령의 감독자.
//!   Python 감독자(`src/remote_ci_monitor/job_supervisor.py`)와 같은 argv 계약이다.
//!
//! - `rcmw run --handoff-fd <n> -- <argv…>` — 원격 워커(PR4). `rcm worker` 가 검사한 설정을 넘기기
//!   fd 로 받아 같은 PID 에서 돈다(`worker`). 지금은 기동 등록까지이고 잡 고리는 PR4 가 잇는다.

// Windows 에서는 아직 안 이은 모듈이 「지원 안 함」 자리만 남기고 컴파일된다(`os::windows::not_yet`).
// 그 자리 때문에 안 쓰이는 항목이 생기므로 R2 가 모듈을 이을 때까지 Windows 에서만 경고를 끈다 — R2 가 지운다
#![cfg_attr(windows, allow(dead_code, unused_imports, unused_variables, unused_mut))]

use std::ffi::OsString;
use std::io::Write;

// M14 R1 — 플랫폼 층(`os::unix` · `os::windows`). 위쪽 모듈은 OS 를 가르지 않고 이 층만 부른다
pub mod os;
// POSIX 의 감독자(프로세스 그룹 · `getppid` · SIGCHLD). 파일은 그대로다 — 변이 시험이 이 자리를 가리킨다
#[cfg(unix)]
pub mod supervise;
// Windows 는 감독자 없이 Job Object 가 같은 일을 한다(`os::windows::ProcessTree`, F39). 러너가 읽는 세
// 상수만 두 OS 가 같이 쓰고, `rcmw supervise` 는 「지원 안 함」으로 끝난다
#[cfg(windows)]
pub mod supervise {
    pub const NOT_STARTED_EXIT: i32 = 125;
    pub const POLL_SECONDS: f64 = 0.25;
    pub const NOT_STARTED_MARKER: &str = "[rcm] supervisor: not started: ";

    pub fn main(_args: &[std::ffi::OsString]) -> i32 {
        use std::io::Write;
        let _ = writeln!(
            std::io::stderr(),
            "{NOT_STARTED_MARKER}{}",
            crate::os::not_yet::text("rcmw supervise (Windows uses a Job Object)")
        );
        NOT_STARTED_EXIT
    }
}
// M5u PR3 — 러너 · 도구 찾기 · 신원 · 세션 폴더 · 보고 큐 · 로그 조각(라이브러리, `rcmw run` 은 PR4)
pub mod chunk;
pub mod ident;
pub mod outbox;
pub mod runner;
pub mod session;
pub mod tools;
// M5u PR4 — 워커 프로토콜 고리(`rcmw run`)
pub mod client;
pub mod handoff;
pub mod helper;
pub mod http;
pub mod restart;
pub mod sender;
pub mod tar;
pub mod tree;
pub mod tree_cache;
pub mod watchdog;
pub mod worker;
// M5u PR5 — 드레인 · git_ref · 산출물 · 호스트 사실 · 능력 보고
pub mod drain;
pub mod collect;
pub mod git;
pub mod host;
pub mod probe;
// M13 PR1 — 짝지은 워커의 신원 확인(순수 계산 · 관문 · 상태 파일). 아직 워커에 잇지 않는다
pub mod gate;
// M13 PR4 — 끊기 표식 `left.json` 과 알리미 박동
pub mod leftovers;
pub mod marker;
pub mod pair_state;
pub mod pairing;

/// `rust/rcmw/Cargo.toml` 의 버전 — `__version__` 과 `rust/Cargo.lock` 의 `rcmw` 항목과 늘 같다
pub const VERSION: &str = env!("CARGO_PKG_VERSION");

/// 하위 명령을 모르거나 없을 때의 종료 코드(argparse 의 사용법 오류와 같은 값)
pub const USAGE_EXIT: i32 = 2;

const USAGE: &str = "usage: rcmw --version\n       rcmw supervise --parent <pid> --grace <seconds> -- <command> [args...]\n       rcmw run --handoff-fd <n> -- <rcm worker argv...>   (started by rcm worker)\n";

/// 명령 줄(프로그램 이름을 뺀 것)을 받아 종료 코드를 돌려준다. `supervise` 는 명령을 띄운 뒤로는
/// 돌아오지 않고 명령과 같은 상태로 프로세스를 끝낸다.
pub fn run(args: Vec<OsString>) -> i32 {
    match args.first().and_then(|a| a.to_str()) {
        Some("--version") if args.len() == 1 => {
            let mut out = std::io::stdout().lock();
            let ok = writeln!(out, "{VERSION}").and_then(|_| out.flush()).is_ok();
            if ok { 0 } else { 1 }
        }
        Some("supervise") => supervise::main(&args[1..]),
        Some("run") => {
            // 넘기기 fd 의 번호와 `--` 만 읽는다 — 꼬리(앞단의 argv)는 `ps` 에 보이려고 둔 것이다
            let rest: Vec<String> = args[1..].iter().map(|a| a.to_string_lossy().into_owned()).collect();
            worker::main(&rest)
        }
        _ => {
            let _ = std::io::stderr().write_all(USAGE.as_bytes());
            USAGE_EXIT
        }
    }
}
