//! rcmw — rcm 원격 워커의 Rust 바이너리(M5u, `docs/m5u-workplan.md`).
//!
//! PR2 에서는 하위 명령 둘이다.
//!
//! - `rcmw --version` — 버전 한 줄. `__version__` 과 같은 글자다(빌드 잠금,
//!   `tests/test_rust_build_m5u.py`).
//! - `rcmw supervise --parent <pid> --grace <초> -- <argv…>` — 되돌릴 수 없는 명령의 감독자.
//!   Python 감독자(`src/remote_ci_monitor/job_supervisor.py`)와 같은 argv 계약이다.
//!
//! 워커 고리(`rcmw run`)는 PR4 에서 온다.

use std::ffi::OsString;
use std::io::Write;

pub mod supervise;
// M5u PR3 — 러너 · 도구 찾기 · 신원 · 세션 폴더 · 보고 큐 · 로그 조각(라이브러리, `rcmw run` 은 PR4)
pub mod chunk;
pub mod ident;
pub mod outbox;
pub mod runner;
pub mod session;
pub mod tools;

/// `rust/rcmw/Cargo.toml` 의 버전 — `__version__` 과 `rust/Cargo.lock` 의 `rcmw` 항목과 늘 같다
pub const VERSION: &str = env!("CARGO_PKG_VERSION");

/// 하위 명령을 모르거나 없을 때의 종료 코드(argparse 의 사용법 오류와 같은 값)
pub const USAGE_EXIT: i32 = 2;

const USAGE: &str = "usage: rcmw --version\n       rcmw supervise --parent <pid> --grace <seconds> -- <command> [args...]\n";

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
        _ => {
            let _ = std::io::stderr().write_all(USAGE.as_bytes());
            USAGE_EXIT
        }
    }
}
