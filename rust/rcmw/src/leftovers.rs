//! 남은 조각의 쓸기(M13 PR4 · §4.8 5번). 치우기가 옮겨 둔 `.rcm-left-<hex 32자>` 폴더를 시작할 때 뒤에서
//! 지운다. 그 안의 것은 아무도 다시 쓰지 않으므로 누가 언제 지워도 된다. 무엇을 옮길지는 정하지 않는다 —
//! 지우는 규칙이 두 벌이 되지 않게 이미 옮겨진 폴더만 본다.
//!
//! 이름은 `.rcm-left-` 와 소문자 hex 32자가 정확히 맞아야 하고, 심볼릭 링크가 아닌 폴더이고, 주인이 이
//! 사용자여야 한다. 링크를 따라 들어가지 않는다. 모드 때문에 못 지우는 폴더는 소유자 권한을 켜고 다시
//! 지운다. 그래도 남는 것은 경로와 까닭을 한 줄 적고 넘어간다 — 쓸기의 실패는 워커를 끝내지 않는다.

use std::fs;
use std::io;
#[cfg(unix)]
use std::os::unix::fs::PermissionsExt;
use std::path::{Path, PathBuf};
use std::sync::Arc;

pub const PREFIX: &str = ".rcm-left-";

/// 지우는 함수 — 시험은 쉼이나 실패를 넣는다
pub type Remover = Arc<dyn Fn(&Path) -> io::Result<()> + Send + Sync>;

/// 이름이 `.rcm-left-` 와 소문자 hex 32자인가
pub fn name_matches(name: &str) -> bool {
    let Some(hex) = name.strip_prefix(PREFIX) else { return false };
    hex.len() == 32 && hex.bytes().all(|b| matches!(b, b'0'..=b'9' | b'a'..=b'f'))
}

/// 쓸 폴더들 — 이름이 맞고 링크가 아닌 폴더이며 주인이 이 사용자다
pub fn candidates(data: &Path) -> Vec<PathBuf> {
    let Ok(entries) = fs::read_dir(data) else { return Vec::new() };
    let mut out = Vec::new();
    for entry in entries.flatten() {
        let name = entry.file_name();
        let Some(name) = name.to_str() else { continue };
        if !name_matches(name) { // mutcheck: rs-leftovers-loose-name
            continue;
        }
        let path = entry.path();
        let Ok(meta) = fs::symlink_metadata(&path) else { continue }; // mutcheck: rs-leftovers-follow-links
        if meta.file_type().is_symlink() || !meta.is_dir() || !crate::os::owned_by_me(&path).unwrap_or(false) {
            continue;
        }
        out.push(path);
    }
    out.sort();
    out
}

/// 진짜 지우기 — 링크는 따라가지 않는다(`remove_dir_all` 은 링크를 지울 뿐 안으로 들어가지 않는다)
pub fn real_remove(path: &Path) -> io::Result<()> {
    match fs::remove_dir_all(path) {
        Err(e) if e.kind() == io::ErrorKind::PermissionDenied => {
            open_up(path); // mutcheck: rs-leftovers-stop-at-read-only
            fs::remove_dir_all(path)
        }
        other => other,
    }
}

/// 모드 때문에 못 지우는 폴더에 소유자 권한을 켠다 — 폴더만, 링크는 건드리지 않는다
#[cfg(unix)]
fn open_up(path: &Path) {
    let Ok(meta) = fs::symlink_metadata(path) else { return };
    if meta.file_type().is_symlink() || !meta.is_dir() {
        return;
    }
    let mut perm = meta.permissions();
    perm.set_mode(perm.mode() | 0o700);
    let _ = fs::set_permissions(path, perm);
    if let Ok(entries) = fs::read_dir(path) {
        for entry in entries.flatten() {
            open_up(&entry.path());
        }
    }
}

/// Windows 는 읽기 전용 속성을 끈다 — 폴더만, 링크는 건드리지 않는다
#[cfg(windows)]
fn open_up(path: &Path) {
    let Ok(meta) = fs::symlink_metadata(path) else { return };
    if meta.file_type().is_symlink() || !meta.is_dir() {
        return;
    }
    let mut perm = meta.permissions();
    perm.set_readonly(false);
    let _ = fs::set_permissions(path, perm);
    if let Ok(entries) = fs::read_dir(path) {
        for entry in entries.flatten() {
            open_up(&entry.path());
        }
    }
}

/// 한 번 쓴다 — 지운 폴더의 수. 못 지운 것은 한 줄 적는다
pub fn sweep(data: &Path, remove: &Remover, log: &dyn Fn(&str)) -> usize {
    let mut done = 0;
    for path in candidates(data) {
        match remove(&path) {
            Ok(()) => done += 1,
            Err(e) => log(&format!("cannot remove the leftover {} ({}) — remove it by hand", path.display(), e)), // mutcheck: rs-leftovers-failure-ends-the-worker
        }
    }
    done
}

#[cfg(test)]
pub static TEST_REMOVER: std::sync::Mutex<Option<Remover>> = std::sync::Mutex::new(None);

/// 따로 둔 스레드에서 쓴다 — 등록을 기다리게 하지 않는다
pub fn spawn(data: PathBuf, log: Arc<dyn Fn(&str) + Send + Sync>) {
    #[cfg(test)]
    let remover: Remover = TEST_REMOVER.lock().ok().and_then(|g| g.clone()).unwrap_or_else(|| Arc::new(real_remove));
    #[cfg(not(test))]
    let remover: Remover = Arc::new(real_remove);
    let _ = std::thread::Builder::new().name("rcm-worker-leftovers".into()).spawn(move || {
        sweep(&data, &remover, &*log);
    });
}

#[cfg(test)]
#[cfg_attr(windows, allow(dead_code))] // POSIX 만의 시험이 쓰는 도우미가 Windows 에서는 안 쓰인다
mod tests {
    // `#[cfg(unix)]` 가 붙은 시험 · 도우미는 POSIX 도구(sh · 신호 · 모드 · 심볼릭 링크)에 기댄다. 그 시험이
    // 지키는 규칙의 Windows 짝은 `#[cfg(windows)]` 시험이 따로 지킨다. 나머지는 두 OS 에서 같이 돈다
    use super::*;
    use std::sync::Mutex;

    fn scratch(tag: &str) -> PathBuf {
        let d = std::env::temp_dir().join(format!("rcmw-left-{tag}-{}", std::process::id()));
        let _ = fs::remove_dir_all(&d);
        fs::create_dir_all(&d).unwrap();
        d
    }

    const HEX: &str = "0123456789abcdef0123456789abcdef";
    const UPPER: &str = "FEDCBA9876543210FEDCBA9876543210"; // 대소문자를 가리지 않는 볼륨에서도 다른 이름이다

    #[cfg(unix)]
    #[test]
    fn rp227_only_the_exact_real_folder_is_swept_and_links_are_never_followed() {
        let d = scratch("rp227");
        let outside = scratch("rp227-out");
        fs::write(outside.join("keep.txt"), b"mine\n").unwrap();
        let real = d.join(format!("{PREFIX}{HEX}"));
        fs::create_dir_all(real.join("inner")).unwrap();
        std::os::unix::fs::symlink(&outside, real.join("inner").join("out")).unwrap();
        fs::create_dir_all(d.join(".rcm-left-notes")).unwrap();
        fs::create_dir_all(d.join(format!("{PREFIX}{}", &HEX[..31]))).unwrap();
        fs::create_dir_all(d.join(format!("{PREFIX}{}", UPPER))).unwrap();
        std::os::unix::fs::symlink(&outside, d.join(format!("{PREFIX}{}", HEX.replace('0', "1")))).unwrap();
        let n = sweep(&d, &(Arc::new(real_remove) as Remover), &|_| {});
        assert_eq!(n, 1);
        assert!(!real.exists());
        assert!(d.join(".rcm-left-notes").exists());
        assert!(d.join(format!("{PREFIX}{}", &HEX[..31])).exists());
        assert!(d.join(format!("{PREFIX}{}", UPPER)).exists());
        assert!(fs::symlink_metadata(d.join(format!("{PREFIX}{}", HEX.replace('0', "1")))).is_ok());
        assert_eq!(fs::read(outside.join("keep.txt")).unwrap(), b"mine\n");
    }

    #[test]
    fn rp228_the_sweep_runs_on_its_own_thread_and_never_holds_the_caller() {
        // 지우는 함수가 풀어 줄 때까지 멈춰 있어도 `spawn` 은 곧 돌아온다(등록은 쓸기를 기다리지 않는다)
        let d = scratch("rp228");
        fs::create_dir_all(d.join(format!("{PREFIX}{HEX}"))).unwrap();
        let (started_tx, started_rx) = std::sync::mpsc::channel::<()>();
        let (release_tx, release_rx) = std::sync::mpsc::channel::<()>();
        let release_rx = Mutex::new(release_rx);
        let remover: Remover = Arc::new(move |p: &Path| {
            let _ = started_tx.send(());
            let _ = release_rx.lock().unwrap().recv();
            real_remove(p)
        });
        *TEST_REMOVER.lock().unwrap() = Some(remover);
        let (back_tx, back_rx) = std::sync::mpsc::channel::<()>();
        let dir = d.clone();
        std::thread::spawn(move || {
            spawn(dir, Arc::new(|_| {}));
            let _ = back_tx.send(());
        });
        let back = back_rx.recv_timeout(std::time::Duration::from_secs(2));
        let _ = release_tx.send(()); // 어느 쪽이든 멈춘 지우기를 푼다
        *TEST_REMOVER.lock().unwrap() = None;
        assert!(back.is_ok(), "spawn waited for the sweep");
        started_rx.recv_timeout(std::time::Duration::from_secs(10)).expect("the sweep started");
    }

    #[cfg(unix)]
    #[test]
    fn rp229_a_read_only_folder_is_opened_and_a_failing_one_is_one_log_line() {
        let d = scratch("rp229");
        let a = d.join(format!("{PREFIX}{HEX}"));
        fs::create_dir_all(a.join("sub")).unwrap();
        fs::write(a.join("sub").join("f"), b"x").unwrap();
        fs::set_permissions(a.join("sub"), fs::Permissions::from_mode(0o500)).unwrap();
        let b = d.join(format!("{PREFIX}{}", HEX.replace('0', "2")));
        fs::create_dir_all(&b).unwrap();
        let bad = b.clone();
        let remover: Remover = Arc::new(move |p: &Path| {
            if p == bad {
                Err(io::Error::from_raw_os_error(libc::EPERM))
            } else {
                real_remove(p)
            }
        });
        let lines = std::sync::Mutex::new(Vec::<String>::new());
        let n = sweep(&d, &remover, &|l| lines.lock().unwrap().push(l.to_string()));
        assert_eq!(n, 1);
        assert!(!a.exists(), "the 0500 folder stays");
        assert!(b.exists());
        let lines = lines.lock().unwrap();
        assert_eq!(lines.len(), 1, "{lines:?}");
        assert!(lines[0].contains(&b.display().to_string()), "{lines:?}");
    }
}
