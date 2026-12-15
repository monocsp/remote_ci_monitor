//! 플랫폼 층(M14 R1, `docs/m14-workplan.md` §4.10 · 결정 733 · 738).
//!
//! 위쪽 모듈은 OS 를 가르지 않고 이 모듈의 함수만 부른다. 층은 둘이다. `unix`(macOS · Linux)는 지금
//! 코드 그대로 옮겨 담은 것이고, `windows` 는 Windows API(`windows-sys`)로 같은 일을 한다. 두 모듈은
//! 같은 이름의 함수를 낸다(아래 `pub use`). 이 층이 맡는 일:
//!
//! - 잠금: 파일 한 개를 기다리지 않고 잠근다(`try_lock` · `unlock`). Windows 는 데이터 밖의 한
//!   바이트(`LOCK_BYTE_OFFSET`)를 `LockFileEx` 로 잠근다. Python `winfiles` 도 같은 자리를 잠그므로 두
//!   구현이 서로 「쥠」으로 본다(결정 738).
//! - 비공개 파일 · 폴더: 만드는 순간부터 소유자만 연다(POSIX 모드 0600 · 0700, Windows 는 ACL).
//! - 링크를 따라가지 않는 열기, 난수, 사용자와 홈, 단조 시계, 호스트 표본, 프로세스 신원과 살아 있음,
//!   프로세스 트리(Job Object / 프로세스 그룹), 종료 신호.
//!
//! Windows 에서 아직 옮기지 않은 모듈은 `windows::not_yet` 의 오류를 돌려주는 자리표시로 컴파일만
//! 된다. R2 가 그 자리표시를 모두 실제 구현으로 바꾼다(끝에 `not_yet` 은 0건).

/// Windows 가 잠그는 한 바이트의 자리. 데이터 파일 안이 아니라 `2**40` 이라 그 바이트를 잠가도
/// 다른 핸들이 데이터를 읽고 쓰는 데 걸리지 않고 파일 크기도 늘지 않는다(F60). Python 쪽
/// `winfiles` 가 PR1 이후 같은 자리를 잠근다 — 이 값을 바꾸면 두 구현이 서로 보지 못한다.
pub const LOCK_BYTE_OFFSET: u64 = 1 << 40; // mutcheck: rcmw-win-lock-not-shared-with-python

#[cfg(unix)]
pub mod unix;
#[cfg(windows)]
pub mod windows;

#[cfg(unix)]
pub use unix as sys;
#[cfg(windows)]
pub use windows as sys;

pub use sys::*;

/// `OsStr` 의 바이트 — POSIX 는 그대로 빌려 주고(`OsStrExt::as_bytes`), Windows 는 UTF-8 로 바꾼다.
/// 호출하는 쪽은 두 OS 에서 같은 `k.as_bytes()` 를 쓴다
pub trait OsStrBytes {
    fn as_bytes(&self) -> std::borrow::Cow<'_, [u8]>;
}

impl OsStrBytes for std::ffi::OsStr {
    fn as_bytes(&self) -> std::borrow::Cow<'_, [u8]> {
        sys::os_str_bytes(self)
    }
}

/// 비공개 파일을 여는 방법 — `OpenOptions` 의 필요한 조합이다. 새로 만들 때만 비공개 접근 권한
/// (POSIX 는 `mode`, Windows 는 소유자 · SYSTEM · Administrators 만 가진 ACL)을 준다.
#[derive(Debug, Clone, Copy, Default)]
pub struct PrivateOpen {
    pub read: bool,
    pub write: bool,
    /// 이미 있으면 실패한다(`create_new`). 아니면 없을 때만 만들고 있으면 연다
    pub create_new: bool,
    /// 열면서 비운다. `create_new` 이면 뜻이 없다
    pub truncate: bool,
    /// 링크(심링크 · 재분석 지점)면 따라가지 않고 거절한다
    pub nofollow: bool,
    /// POSIX 의 새 파일 모드(`0o600` · `0o700`). Windows 는 쓰지 않는다
    pub mode: u32,
}

#[cfg(test)]
mod tests {
    use super::*;
    use std::fs::OpenOptions;
    use std::io::{Read, Seek, SeekFrom, Write};

    fn scratch(tag: &str) -> std::path::PathBuf {
        let dir = std::env::temp_dir().join(format!("rcmw-os-{tag}-{}", std::process::id()));
        let _ = std::fs::remove_dir_all(&dir);
        std::fs::create_dir_all(&dir).unwrap();
        dir
    }

    fn open_lock_file(path: &std::path::Path) -> std::fs::File {
        OpenOptions::new().read(true).write(true).create(true).truncate(false).open(path).unwrap()
    }

    #[test]
    fn wm78_the_lock_byte_is_two_to_the_fortieth() {
        // Python `winfiles` 와 같은 자리(결정 738) — 이 값이 달라지면 서로 보지 못한다
        assert_eq!(LOCK_BYTE_OFFSET, 2u64.pow(40));
    }

    #[test]
    fn wm78_a_lock_held_by_one_handle_is_busy_for_another_and_free_after_unlock() {
        let dir = scratch("lock");
        let path = dir.join("session.lock");
        let first = open_lock_file(&path);
        let second = open_lock_file(&path);
        assert!(try_lock(&first).unwrap(), "the first handle takes it");
        assert!(!try_lock(&second).unwrap(), "the second handle sees it held");
        unlock(&first).unwrap();
        assert!(try_lock(&second).unwrap(), "after the unlock the second handle takes it");
        assert!(!try_lock(&first).unwrap(), "and now the first one sees it held");
        drop(second);
        assert!(try_lock(&first).unwrap(), "closing the holder frees it");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn wm78_a_held_lock_does_not_block_reading_or_growing_the_file() {
        // 잠금 바이트는 데이터 밖이다: 쥐고 있어도 다른 핸들이 읽고 쓰고, 파일 크기는 그대로다
        let dir = scratch("lock-data");
        let path = dir.join("marker.lock");
        std::fs::write(&path, b"hello").unwrap();
        let holder = open_lock_file(&path);
        assert!(try_lock(&holder).unwrap());
        let mut reader = OpenOptions::new().read(true).write(true).open(&path).unwrap();
        let mut text = String::new();
        reader.read_to_string(&mut text).unwrap();
        assert_eq!(text, "hello");
        reader.seek(SeekFrom::End(0)).unwrap();
        reader.write_all(b" world").unwrap();
        reader.flush().unwrap();
        assert_eq!(std::fs::read(&path).unwrap(), b"hello world");
        assert_eq!(std::fs::metadata(&path).unwrap().len(), 11, "the lock byte adds no data");
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn wm78_a_lock_held_on_one_handle_refuses_every_other_handle_to_the_same_file() {
        // 한 프로세스 안의 핸들 여럿으로 본다. 다른 프로세스(Python `winfiles`)와의 짝 시험은 PR1 이
        // 들어온 뒤에 거기서 더한다
        let dir = scratch("lock-twice");
        let path = dir.join("again.lock");
        let held = open_lock_file(&path);
        assert!(try_lock(&held).unwrap());
        for _ in 0..3 {
            let other = open_lock_file(&path);
            assert!(!try_lock(&other).unwrap());
        }
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn os_random_fills_distinct_bytes() {
        let mut a = [0u8; 32];
        let mut b = [0u8; 32];
        fill_random(&mut a);
        fill_random(&mut b);
        assert_ne!(a, [0u8; 32]);
        assert_ne!(a, b);
    }

    #[test]
    fn os_monotonic_clock_does_not_go_backwards() {
        let a = monotonic_ns();
        let b = monotonic_ns();
        assert!(b >= a);
        assert!(a > 0);
    }

    #[test]
    fn os_home_dir_is_an_existing_folder() {
        let home = home_dir().expect("a home folder");
        assert!(home.is_dir(), "{home:?}");
    }

    #[test]
    fn os_a_private_file_is_created_private_and_a_second_create_new_fails() {
        let dir = scratch("private");
        let path = dir.join("secret.json");
        let mut file = open_private(
            &path,
            &PrivateOpen { write: true, create_new: true, mode: 0o600, ..PrivateOpen::default() },
        )
        .unwrap();
        file.write_all(b"{}").unwrap();
        drop(file);
        assert_eq!(private_problem(&path), None, "a fresh private file has no problem");
        assert_eq!(owned_by_me(&path).unwrap(), true);
        let again = open_private(
            &path,
            &PrivateOpen { write: true, create_new: true, mode: 0o600, ..PrivateOpen::default() },
        );
        assert_eq!(again.unwrap_err().kind(), std::io::ErrorKind::AlreadyExists);
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// 남이 읽을 수 있게 바꾼다 — POSIX 는 `0644`, Windows 는 Everyone 읽기 항목을 더한다
    #[cfg(unix)]
    fn open_it_to_others(path: &std::path::Path) {
        use std::os::unix::fs::PermissionsExt;
        std::fs::set_permissions(path, std::fs::Permissions::from_mode(0o644)).unwrap();
    }

    #[cfg(windows)]
    fn open_it_to_others(path: &std::path::Path) {
        let me = sys::current_sid().unwrap();
        sys::set_sddl_for_test(path, &format!("O:{me}D:P(A;;FA;;;{me})(A;;FA;;;SY)(A;;FA;;;BA)(A;;FR;;;WD)")).unwrap();
    }

    // F7: 비공개 검사가 「문제 없음」만 돌려주는 거짓 초록이 아님을 본다
    #[test]
    fn os_a_file_opened_to_others_is_a_private_problem() {
        let dir = scratch("opened");
        let path = dir.join("shared.json");
        open_private(&path, &PrivateOpen { write: true, create_new: true, mode: 0o600, ..PrivateOpen::default() })
            .unwrap();
        assert_eq!(private_problem(&path), None);
        open_it_to_others(&path);
        let problem = private_problem(&path).expect("a file others can read is not private");
        assert!(!problem.contains(path.to_str().unwrap()), "the reason must not carry the path: {problem}");
        let _ = std::fs::remove_dir_all(&dir);
    }

    // 객체 허용 항목도 센다 — Python `winrules` 의 `OA` 와 같다. (권한 없는 `(A;;;;;WD)` 는 Windows 가
    // 접근 목록을 얹을 때 떨어뜨리므로 만들 수 없다. 마스크 0 을 건너뛰던 줄은 지웠다)
    #[cfg(windows)]
    #[test]
    fn os_every_allow_entry_counts_whatever_its_mask_or_kind() {
        let dir = scratch("kinds");
        let path = dir.join("odd.json");
        std::fs::write(&path, b"{}").unwrap();
        let me = sys::current_sid().unwrap();
        let head = format!("O:{me}D:P(A;;FA;;;{me})(A;;FA;;;SY)(A;;FA;;;BA)");
        for (why, entry) in [
            ("an object allow entry", "(OA;;FA;00000000-0000-0000-0000-000000000001;;WD)"),
            ("an object allow entry with both ids", "(OA;;FA;00000000-0000-0000-0000-000000000001;00000000-0000-0000-0000-000000000002;WD)"),
        ] {
            sys::set_sddl_for_test(&path, &format!("{head}{entry}")).unwrap();
            assert!(private_problem(&path).is_some(), "{why} was not counted");
        }
        // 거부 항목은 접근을 넓히지 않는다
        sys::set_sddl_for_test(&path, &format!("{head}(D;;FA;;;WD)")).unwrap();
        assert_eq!(private_problem(&path), None);
        let _ = std::fs::remove_dir_all(&dir);
    }

    // F3: 기다림이 끝났을 때(WAIT_OBJECT_0)만 「없다」이고, 실패나 그 밖은 모르므로 「있다」다
    #[cfg(windows)]
    #[test]
    fn os_a_failed_wait_reads_as_alive() {
        assert!(!alive_after_wait(0), "WAIT_OBJECT_0: the process ended");
        assert!(alive_after_wait(0x102), "WAIT_TIMEOUT: still running");
        assert!(alive_after_wait(0xFFFF_FFFF), "WAIT_FAILED: unknown, so alive");
        assert!(alive_after_wait(0x80), "WAIT_ABANDONED_0: unknown, so alive");
    }

    #[test]
    fn os_a_private_folder_hands_its_privacy_to_new_files() {
        let dir = scratch("private-dir");
        let folder = dir.join("cache");
        create_private_dir(&folder, false).unwrap();
        assert_eq!(private_problem(&folder), None);
        let file = folder.join("blob");
        open_private(&file, &PrivateOpen { write: true, create_new: true, mode: 0o600, ..PrivateOpen::default() })
            .unwrap();
        assert_eq!(private_problem(&file), None);
        assert_eq!(create_private_dir(&folder, false).unwrap_err().kind(), std::io::ErrorKind::AlreadyExists);
        let _ = std::fs::remove_dir_all(&dir);
    }

    #[test]
    fn os_open_nofollow_refuses_a_link_and_opens_a_plain_file() {
        let dir = scratch("nofollow");
        let real = dir.join("real.txt");
        std::fs::write(&real, b"x").unwrap();
        let mut plain = open_nofollow(&real).unwrap();
        let mut text = String::new();
        plain.read_to_string(&mut text).unwrap();
        assert_eq!(text, "x");
        if make_test_link(&real, &dir.join("link.txt")) {
            assert!(open_nofollow(&dir.join("link.txt")).is_err(), "a link is not followed");
        }
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// 링크를 만들 수 있으면 만든다(Windows 는 개발자 모드나 권한이 없으면 만들지 못한다)
    fn make_test_link(target: &std::path::Path, link: &std::path::Path) -> bool {
        #[cfg(unix)]
        {
            std::os::unix::fs::symlink(target, link).is_ok()
        }
        #[cfg(windows)]
        {
            std::os::windows::fs::symlink_file(target, link).is_ok()
        }
    }

    #[test]
    fn os_pid_alive_sees_this_process_and_not_a_finished_one() {
        assert!(pid_alive(i64::from(std::process::id())));
        let mut child = test_sleeper();
        let pid = i64::from(child.id());
        assert!(pid_alive(pid));
        let _ = child.kill();
        let _ = child.wait();
        assert!(!pid_alive(pid));
        assert!(!pid_alive(-5));
    }

    #[test]
    fn os_a_process_start_string_is_stable_and_names_the_process() {
        let pid = i64::from(std::process::id());
        let first = process_start(pid).expect("this process has a start string");
        assert_eq!(process_start(pid).as_deref(), Some(first.as_str()));
        // 신원은 시작 시각이라 두 프로세스가 같은 틱(리눅스 10ms)이나 같은 초(macOS `ps`)에 뜨면
        // 값이 같다 — 서로 다르다고 단정하지 않는다. 살아 있는 동안 늘 같고, 끝나면 없다.
        let mut child = test_sleeper();
        let child_pid = i64::from(child.id());
        let alive = process_start(child_pid).expect("the child has one");
        assert_eq!(process_start(child_pid).as_deref(), Some(alive.as_str()));
        let _ = child.kill();
        let _ = child.wait();
        assert_eq!(process_start(child_pid), None, "no start string once it has ended");
    }

    /// 오래 자는 자식 하나(시험이 끝낸다)
    fn test_sleeper() -> std::process::Child {
        #[cfg(unix)]
        let mut cmd = std::process::Command::new("sleep");
        #[cfg(unix)]
        cmd.arg("30");
        #[cfg(windows)]
        let mut cmd = std::process::Command::new("ping");
        #[cfg(windows)]
        cmd.args(["-n", "30", "127.0.0.1"]);
        cmd.stdin(std::process::Stdio::null())
            .stdout(std::process::Stdio::null())
            .stderr(std::process::Stdio::null())
            .spawn()
            .unwrap()
    }

    #[test]
    fn os_process_tree_ends_the_whole_tree() {
        let tree = ProcessTree::new().unwrap();
        // 셸이 sleeper 를 자식으로 띄운다 — 트리는 둘이다
        #[cfg(unix)]
        let mut cmd = {
            let mut c = std::process::Command::new("/bin/sh");
            c.args(["-c", "sleep 30; sleep 30"]);
            c
        };
        #[cfg(windows)]
        let mut cmd = {
            let mut c = std::process::Command::new("cmd");
            c.args(["/c", "ping -n 30 127.0.0.1 > nul"]);
            c
        };
        cmd.stdin(std::process::Stdio::null())
            .stdout(std::process::Stdio::null())
            .stderr(std::process::Stdio::null());
        let mut child = tree.spawn(&mut cmd).unwrap();
        // 자손이 뜰 때까지 본다(시계는 시험 안의 짧은 반복이다)
        let began = std::time::Instant::now();
        // Windows 의 Job 은 프로세스 수를 센다(둘). POSIX 의 그룹은 있고 없고만 안다(하나)
        let expect = if cfg!(windows) { 2 } else { 1 };
        while tree.active().unwrap() < expect && began.elapsed() < std::time::Duration::from_secs(10) {
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        assert!(tree.active().unwrap() >= expect, "the shell and its child are in the tree");
        tree.terminate().unwrap();
        let _ = child.wait();
        assert!(tree.wait_empty(std::time::Duration::from_secs(10)), "nothing is left in the tree");
        assert_eq!(tree.active().unwrap(), 0);
    }

    #[cfg(windows)]
    #[test]
    fn os_shutdown_handler_installs() {
        extern "C" fn on_signal(_sig: i32) {}
        assert!(install_shutdown_handler(on_signal).is_ok());
    }
}
