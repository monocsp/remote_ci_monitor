//! rcmw — rcm 원격 워커의 Rust 바이너리(M5u, `docs/m5u-workplan.md`). 아직 하위 명령이 없는 뼈대다.

use std::ffi::OsString;

pub mod supervise;

/// 하위 명령을 모르거나 없을 때의 종료 코드(argparse 의 사용법 오류와 같은 값)
pub const USAGE_EXIT: i32 = 2;

/// 명령 줄(프로그램 이름을 뺀 것)을 받아 종료 코드를 돌려준다
pub fn run(_args: Vec<OsString>) -> i32 {
    USAGE_EXIT
}
