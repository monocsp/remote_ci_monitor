//! 플랫폼 층(M17 R1, `docs/m17-workplan.md` §4.10 · 결정 771 · 776).
//!
//! 위쪽 모듈은 OS 를 가르지 않고 이 모듈의 함수만 부른다. 층은 둘이다. `unix`(macOS · Linux)는 지금
//! 코드 그대로 옮겨 담은 것이고, `windows` 는 Windows API(`windows-sys`)로 같은 일을 한다. 두 모듈은
//! 같은 이름의 함수를 낸다(아래 `pub use`). 이 층이 맡는 일:
//!
//! - 잠금: 파일 한 개를 기다리지 않고 잠근다(`try_lock` · `unlock`). Windows 는 데이터 밖의 한
//!   바이트(`LOCK_BYTE_OFFSET`)를 `LockFileEx` 로 잠근다. Python `winfiles` 도 같은 자리를 잠그므로 두
//!   구현이 서로 「쥠」으로 본다(결정 776).
//! - 비공개 파일 · 폴더: 만드는 순간부터 소유자만 연다(POSIX 모드 0600 · 0700, Windows 는 ACL).
//! - 링크를 따라가지 않는 열기, 난수, 사용자와 홈, 단조 시계, 호스트 표본, 프로세스 신원과 살아 있음,
//!   프로세스 트리(Job Object / 프로세스 그룹), 종료 신호.
//!
//! Windows 의 모든 모듈이 실제 구현을 가진다(M17 R2 가 R1 의 자리표시를 모두 바꿨다).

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

/// Ctrl-Break 보내기 규칙(Windows 의 `ask_tree_to_stop` 이 쓴다) — 부르는 일을 닫아 어느 OS 에서나 시험한다.
/// `tracked`: 이 프로세스가 띄운 트리인가. 리더가 살아 있고 그 pid 가 이 프로세스의 콘솔 프로세스 목록에
/// 있을 때만 보낸다(콘솔 밖의 그룹에 보내면 API 가 성공이라고 답하면서 이 프로세스에 신호를 돌려보낸다).
/// 목록을 못 읽으면 보내지 않는다
pub fn ask_to_stop_with(
    tracked: bool,
    pid: u32,
    leader_alive: impl Fn() -> bool,
    console_pids: impl Fn() -> std::io::Result<Vec<u32>>,
    send: impl Fn(u32) -> bool,
) -> bool {
    if !tracked || !leader_alive() { // mutcheck: rcmw-win-ctrl-break-unguarded
        return false;
    }
    match console_pids() {
        Ok(listed) if listed.contains(&pid) => send(pid), // mutcheck: rcmw-win-ctrl-break-ignores-console-list
        _ => false,
    }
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

    /// 닫힌 핸들의 잠금을 잡는다. 다른 스레드의 시험이 프로세스를 띄우는 동안 그 자식은 `exec` 하기 전까지
    /// 열린 파일의 사본을 쥐고, 그동안은 닫아도 잠금이 풀리지 않는다(macOS 에서 실제로 보였다). 풀리는
    /// 것은 자식이 `exec` 한 직후라 몇 번 더 본다 — 끝내 안 풀리면 시험이 빨갛다
    fn take_after_close(file: &std::fs::File) -> bool {
        for _ in 0..500 {
            if try_lock(file).unwrap() {
                return true;
            }
            std::thread::sleep(std::time::Duration::from_millis(10));
        }
        false
    }

    #[test]
    fn wm78_the_lock_byte_is_two_to_the_fortieth() {
        // Python `winfiles` 와 같은 자리(결정 776) — 이 값이 달라지면 서로 보지 못한다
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
        assert!(take_after_close(&first), "closing the holder frees it");
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// 잠금을 놓은 직후 다른 스레드가 프로세스를 띄우면 그 자식이 `exec` 하기 전까지 열린 파일의 사본을
    /// 쥔다 — 닫아도 그동안은 잠금이 풀리지 않는다(`rcm-ci` #5363, macOS). 이 시험은 그 상황을 만든다
    #[test]
    fn wm78_closing_the_holder_frees_the_lock_even_while_other_threads_start_processes() {
        let dir = scratch("lock-spawn");
        let path = dir.join("spawn.lock");
        let churn = std::thread::spawn(|| {
            for _ in 0..300 {
                #[cfg(unix)]
                let mut cmd = std::process::Command::new("true");
                #[cfg(windows)]
                let mut cmd = {
                    let mut c = std::process::Command::new("cmd");
                    c.args(["/c", "exit", "0"]);
                    c
                };
                let _ = cmd.status();
            }
        });
        let waiter = open_lock_file(&path);
        for _ in 0..300 {
            let holder = open_lock_file(&path);
            // 잠금 파일은 exec 하는 자식에게 넘어가지 않는다 — 기다림은 fork 와 exec 사이의 틈뿐이다
            #[cfg(unix)]
            {
                use std::os::fd::AsRawFd;
                // SAFETY: 열린 fd 의 플래그를 읽기만 한다
                let flags = unsafe { libc::fcntl(holder.as_raw_fd(), libc::F_GETFD) };
                assert!(flags >= 0 && flags & libc::FD_CLOEXEC != 0, "the lock file is close-on-exec");
            }
            assert!(try_lock(&holder).unwrap(), "the holder takes it");
            drop(holder);
            assert!(take_after_close(&waiter), "closing the holder frees it");
            unlock(&waiter).unwrap();
        }
        churn.join().unwrap();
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
        // 한 프로세스 안의 핸들 여럿으로 본다. 다른 프로세스(Python `winfiles`)와의 짝은 아래
        // `wm78_python_winfiles_and_rcmw_see_each_others_session_lock` 이 본다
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

    /// 이 체크아웃의 가상환경 파이썬(Python `winfiles` 를 쓰는 짝 시험용). 없으면 시험은 말하고 넘어간다
    #[cfg(windows)]
    fn repo_python() -> Option<std::path::PathBuf> {
        let root = std::path::Path::new(env!("CARGO_MANIFEST_DIR")).join("../..");
        let py = root.join(".venv/Scripts/python.exe");
        py.is_file().then_some(py)
    }

    #[cfg(windows)]
    fn winfiles_child(py: &std::path::Path, mode: &str, path: &std::path::Path) -> std::process::Child {
        let script = [
            "import sys",
            "from remote_ci_monitor import winfiles",
            "fd = winfiles.try_lock(sys.argv[2])",
            "print('held' if fd is not None else 'busy', flush=True)",
            "if sys.argv[1] == 'hold':",
            "    sys.stdin.read()",
        ]
        .join("\n");
        std::process::Command::new(py)
            .args(["-c", &script, mode])
            .arg(path)
            .stdin(std::process::Stdio::piped())
            .stdout(std::process::Stdio::piped())
            .stderr(std::process::Stdio::null())
            .spawn()
            .unwrap()
    }

    #[cfg(windows)]
    fn first_line(child: &mut std::process::Child) -> String {
        use std::io::BufRead;
        let mut line = String::new();
        std::io::BufReader::new(child.stdout.as_mut().unwrap()).read_line(&mut line).unwrap();
        line.trim().to_string()
    }

    #[cfg(windows)]
    #[test]
    fn wm78_python_winfiles_and_rcmw_see_each_others_session_lock() {
        // 두 프로세스가 같은 바이트(2**40)를 다툰다 — Python `winfiles` 가 쥐면 rcmw 가 「쥠」으로 보고, 놓으면
        // 잡힌다. 거꾸로 rcmw 가 쥐면 Python 이 「쥠」으로 본다
        let Some(py) = repo_python() else {
            eprintln!("wm78 pair test skipped: no .venv/Scripts/python.exe in this checkout");
            return;
        };
        let dir = scratch("lock-pair");
        let path = dir.join("session.lock");
        let mut holder = winfiles_child(&py, "hold", &path);
        assert_eq!(first_line(&mut holder), "held", "Python did not take the lock");
        let mine = open_lock_file(&path);
        assert!(!try_lock(&mine).unwrap(), "rcmw took a lock that Python holds");
        drop(holder.stdin.take()); // 파이썬이 읽기를 마치고 끝난다 — 프로세스가 끝나면 OS 가 푼다
        let _ = holder.wait();
        assert!(try_lock(&mine).unwrap(), "the lock was not free after Python ended");
        let mut probe = winfiles_child(&py, "probe", &path);
        assert_eq!(first_line(&mut probe), "busy", "Python took a lock that rcmw holds");
        let _ = probe.wait();
        unlock(&mine).unwrap();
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

    /// 셸 하나가 `ping` 을 띄우고 끝난다 — 리더(셸)가 끝난 뒤에도 `ping` 은 Job 안에서 돈다
    #[cfg(windows)]
    fn spawn_leader_that_leaves_a_grandchild() -> std::process::Child {
        let mut cmd = std::process::Command::new("cmd");
        cmd.args(["/c", "start /b ping -n 30 127.0.0.1 > nul"])
            .stdin(std::process::Stdio::null())
            .stdout(std::process::Stdio::null())
            .stderr(std::process::Stdio::null());
        spawn_tracked(&mut cmd).unwrap()
    }

    #[cfg(windows)]
    #[test]
    fn wm75_group_alive_follows_the_job_not_the_leader() {
        // F5 — 리더가 끝나도 Job 에 프로세스가 남아 있으면 그룹은 산다. 끝낸 뒤에는 죽었다
        let mut leader = spawn_leader_that_leaves_a_grandchild();
        let pid = leader.id();
        let _ = leader.wait();
        let began = std::time::Instant::now();
        while tree_pids(pid).is_empty() && began.elapsed() < std::time::Duration::from_secs(10) {
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        assert!(!pid_alive(i64::from(pid)), "the leader has ended");
        assert!(group_alive(i64::from(pid)), "a grandchild still runs in the job");
        assert!(terminate_tree(pid));
        let began = std::time::Instant::now();
        while group_alive(i64::from(pid)) && began.elapsed() < std::time::Duration::from_secs(10) {
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        assert!(!group_alive(i64::from(pid)), "the job is empty after terminate_tree");
        forget_tree(pid);
    }

    #[cfg(windows)]
    #[test]
    fn wm75_a_pid_that_is_not_a_tree_is_judged_by_that_process_alone() {
        let mut child = test_sleeper();
        let pid = i64::from(child.id());
        assert!(group_alive(pid));
        let _ = child.kill();
        let _ = child.wait();
        assert!(!group_alive(pid));
        assert!(!terminate_tree(child.id()), "no tree is recorded for a plain child");
    }

    #[cfg(windows)]
    #[test]
    fn wm76_a_tree_dropped_without_terminate_ends_its_processes() {
        // F8 — KILL_ON_JOB_CLOSE: 앞단 · rcmw 가 어떻게 죽든 Job 핸들이 닫히면 트리가 끝난다
        let tree = ProcessTree::new().unwrap();
        let mut cmd = std::process::Command::new("cmd");
        cmd.args(["/c", "ping -n 30 127.0.0.1 > nul"])
            .stdin(std::process::Stdio::null())
            .stdout(std::process::Stdio::null())
            .stderr(std::process::Stdio::null());
        let mut child = tree.spawn(&mut cmd).unwrap();
        let began = std::time::Instant::now();
        let mut members = tree.pids().unwrap();
        while members.len() < 2 && began.elapsed() < std::time::Duration::from_secs(10) {
            std::thread::sleep(std::time::Duration::from_millis(20));
            members = tree.pids().unwrap();
        }
        assert!(members.len() >= 2, "the shell and its ping are in the tree: {members:?}");
        drop(tree); // terminate 를 부르지 않는다
        let began = std::time::Instant::now();
        while members.iter().any(|p| pid_alive(i64::from(*p))) && began.elapsed() < std::time::Duration::from_secs(10) {
            std::thread::sleep(std::time::Duration::from_millis(20));
        }
        assert!(members.iter().all(|p| !pid_alive(i64::from(*p))), "processes survived the job handle: {members:?}");
        let _ = child.wait();
    }

    #[cfg(windows)]
    #[test]
    fn wm79_a_held_directory_handle_blocks_renaming_the_folder_while_it_is_held() {
        // F11 — 산출물 경로를 내려가며 쥔 폴더 핸들은 삭제 공유를 주지 않는다: 쥐고 있는 동안 그 폴더를
        // 다른 이름으로 옮기거나 링크로 바꿔칠 수 없다(그러면 쥔 앞 조각과 열린 뒷 조각이 어긋난다)
        let dir = scratch("held");
        let sub = dir.join("a");
        std::fs::create_dir_all(&sub).unwrap();
        let moved = dir.join("b");
        let held = open_nofollow_held(&sub).unwrap();
        assert!(std::fs::rename(&sub, &moved).is_err(), "a held folder cannot be renamed");
        drop(held);
        std::fs::rename(&sub, &moved).unwrap();
        let plain = open_nofollow(&moved).unwrap();
        std::fs::rename(&moved, &sub).expect("the plain open shares delete, which is why the held one is separate");
        drop(plain);
        let _ = std::fs::remove_dir_all(&dir);
    }

    /// 종료 처리가 돌았는지 — 콘솔 밖 그룹에 보낸 신호가 이 프로세스로 돌아오면 여기가 켜진다
    #[cfg(windows)]
    static HANDLER_FIRED: std::sync::atomic::AtomicBool = std::sync::atomic::AtomicBool::new(false);

    #[cfg(windows)]
    extern "C" fn flag_handler(_sig: i32) {
        HANDLER_FIRED.store(true, std::sync::atomic::Ordering::SeqCst);
    }

    #[cfg(windows)]
    fn quiet_sleeper_cmd() -> std::process::Command {
        let mut cmd = std::process::Command::new("ping");
        cmd.args(["-n", "30", "127.0.0.1"])
            .stdin(std::process::Stdio::null())
            .stdout(std::process::Stdio::null())
            .stderr(std::process::Stdio::null());
        cmd
    }

    /// 보낸 신호가 이 프로세스의 처리기에 닿을 시간을 준다(닿았다면 곧이다)
    #[cfg(windows)]
    fn handler_fired_soon() -> bool {
        let began = std::time::Instant::now();
        while began.elapsed() < std::time::Duration::from_millis(500) {
            if HANDLER_FIRED.load(std::sync::atomic::Ordering::SeqCst) {
                return true;
            }
            std::thread::sleep(std::time::Duration::from_millis(10));
        }
        false
    }

    #[test]
    fn wm75_ctrl_break_is_sent_only_to_a_live_leader_in_our_console() {
        // F1 — 규칙 자체(가짜로): 보기가 하나라도 안 맞거나 실패하면 보내지 않는다
        use std::cell::Cell;
        let sent = Cell::new(0u32);
        let send = |_: u32| {
            sent.set(sent.get() + 1);
            true
        };
        let listed = || Ok(vec![4, 77, 90]);
        assert!(ask_to_stop_with(true, 77, || true, listed, send), "a live leader in our console is asked");
        assert_eq!(sent.get(), 1);
        assert!(!ask_to_stop_with(false, 77, || true, listed, send), "an untracked pid is never asked");
        assert!(!ask_to_stop_with(true, 77, || false, listed, send), "a dead leader is never asked");
        assert!(!ask_to_stop_with(true, 78, || true, listed, send), "a group outside our console is never asked");
        let broken = || -> std::io::Result<Vec<u32>> { Err(std::io::Error::from_raw_os_error(5)) };
        assert!(!ask_to_stop_with(true, 77, || true, broken, send), "an unreadable console list is a no");
        let nobody = || Ok(Vec::new());
        assert!(!ask_to_stop_with(true, 77, || true, nobody, send), "no console at all is a no");
        assert_eq!(sent.get(), 1, "only the first call reached the API");
        assert!(!ask_to_stop_with(true, 77, || true, listed, |_| false), "a failed send is a no");
    }

    #[cfg(windows)]
    #[test]
    fn wm75_ctrl_break_for_a_dead_leader_or_a_group_outside_the_console_never_reaches_our_handler() {
        // F1 — 진짜 API 로: 끝난 리더나 콘솔 밖 그룹에 신호를 보내면 Windows 가 성공이라고 답하면서 이
        // 프로세스에 돌려보낸다. 그러면 rcmw 가 스스로 멈춘다. 거짓을 돌려주고 처리기는 돌지 않는다
        assert!(install_shutdown_handler(flag_handler).is_ok());
        HANDLER_FIRED.store(false, std::sync::atomic::Ordering::SeqCst);
        let mut dead = spawn_tracked(&mut quiet_sleeper_cmd()).unwrap();
        let dead_pid = dead.id();
        assert!(terminate_tree(dead_pid));
        let _ = dead.wait();
        assert!(!ask_tree_to_stop(dead_pid), "the leader has ended");
        assert!(!handler_fired_soon(), "a signal for a dead leader came back to us");
        let mut outside = spawn_tracked_detached(&mut quiet_sleeper_cmd()).unwrap();
        let outside_pid = outside.id();
        assert!(!ask_tree_to_stop(outside_pid), "a detached leader is not in our console");
        assert!(!handler_fired_soon(), "a signal for a group outside our console came back to us");
        assert!(terminate_tree(outside_pid));
        let _ = outside.wait();
        forget_tree(dead_pid);
        forget_tree(outside_pid);
    }

    #[cfg(windows)]
    #[test]
    fn wm75_ctrl_break_reaches_a_tracked_tree_or_says_it_could_not() {
        // 콘솔이 없으면 못 보낸다(거짓) — 그때 러너는 트리를 바로 끝낸다. 있으면 참이고 자식이 끝난다
        assert!(install_shutdown_handler(flag_handler).is_ok());
        let mut child = spawn_tracked(&mut quiet_sleeper_cmd()).unwrap();
        let pid = child.id();
        assert!(!ask_tree_to_stop(pid + 1), "no tree is recorded under another pid");
        let in_console = console_pids().unwrap().contains(&pid);
        // 콘솔을 쥔 시험 환경이면 참이다. 없으면 거짓이고 처리기는 돌지 않았다
        assert_eq!(ask_tree_to_stop(pid), in_console, "asked exactly when the leader shares our console");
        assert!(terminate_tree(pid));
        let _ = child.wait();
        forget_tree(pid);
    }

    #[cfg(windows)]
    #[test]
    fn wm76_a_group_left_by_a_dead_session_is_ended_by_its_leader_pid() {
        // 죽은 세션의 `proc.json` 이 남긴 리더 — 이 프로세스의 트리가 아니다. pid 로 끝내고, 없는 pid 는 ESRCH
        let mut child = test_sleeper();
        let pid = i64::from(child.id());
        assert!(send_group(pid, 15).is_ok());
        let _ = child.wait();
        drop(child);
        // 끝난 pid 를 다시 부르지 않는다 — Windows 는 pid 를 곧바로 다시 쓰므로 병렬로 도는 다른 시험의
        // 프로세스를 맞힐 수 있다. 없는 pid(범위 밖)가 ESRCH 다
        let gone = send_group(i64::from(u32::MAX - 3), 15).unwrap_err();
        assert_eq!(gone.raw_os_error(), Some(libc::ESRCH), "{gone:?}");
        assert_eq!(send_group(-5, 15).unwrap_err().raw_os_error(), Some(libc::ESRCH));
    }

    #[cfg(windows)]
    #[test]
    fn os_shutdown_handler_installs() {
        assert!(install_shutdown_handler(flag_handler).is_ok());
    }
}
