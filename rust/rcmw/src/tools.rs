//! 도구 찾기와 macOS Command Line Tools shim(M5u PR3 · RW28, 정본은 Python `runner.py` 의
//! `find_tool` · `missing_tools` · `measure_tools` · `missing_note` · `is_clt_shim` · `clt_installed` ·
//! `tool_blocked` · `public_tool_name` · `_preflight_lines`).
//!
//! 서버 · `rcm check` · `rcm doctor` 는 Python 판을 그대로 쓴다(결정 380). Rust 워커는 같은 판정을
//! 공유 벡터(`find_tool` · `missing_tools` · `clt_shim`)로 맞춘다. **잡의 PATH 가 정본이다.** PATH 가
//! 없으면 빈 PATH 다(이 프로세스의 PATH 로 물러나지 않는다). PATH 의 상대 항목은 워크스페이스
//! 기준이다. shim 은 도구 이름 목록이 아니라 `/usr/bin/` 바로 아래의 `libxcselect` 바이트로 판별하고,
//! CLT 가 없으면 「없음」이다(실행하면 설치 대화상자가 뜬다).

#[cfg(unix)]
use std::ffi::CString;
use std::io::Read;
#[cfg(unix)]
use std::os::unix::ffi::OsStrExt;
use std::path::Path;
use std::process::{Command, Stdio};
use std::sync::Mutex;
use std::time::{Duration, Instant};

/// shim 이 사는 폴더(바로 아래만 본다)
pub const SHIM_DIR: &str = "/usr/bin/";
/// CLT 가 깔렸는지 묻는 명령
pub const XCODE_SELECT: &str = "/usr/bin/xcode-select";
/// shim 실행 파일이 링크하는 라이브러리 이름
pub const SHIM_MARKER: &[u8] = b"libxcselect";
/// `xcode-select -p` 답을 다시 쓰는 시간(초)
pub const CLT_CACHE_SECONDS: f64 = 60.0;
/// 사람용 표의 한 칸
pub const CLT_NOTE: &str = "missing (needs Command Line Tools)";
/// shim 바이트를 읽는 조각(러너의 `READ_CHUNK` 와 같다)
const READ_CHUNK: usize = 65536;

/// shim 판별의 자리 · 플랫폼 · CLT 설치 여부. 시험과 벡터가 바꾼다(Python 시험의 monkeypatch 자리)
pub struct Shim<'a> {
    /// `SHIM_DIR` 자리
    pub dir: String,
    /// Python `sys.platform` 꼴(`darwin` · `linux`)
    pub platform: String,
    /// CLT 가 깔렸나
    pub clt_installed: &'a (dyn Fn() -> bool + Sync),
}

impl Shim<'static> {
    /// 이 머신의 규칙
    pub fn system() -> Shim<'static> {
        Shim {
            dir: SHIM_DIR.to_string(),
            platform: if cfg!(target_os = "macos") { "darwin" } else { std::env::consts::OS }.to_string(),
            clt_installed: &clt_installed,
        }
    }
}

/// `access(path, X_OK)` 와 「있고 폴더가 아님」 — Python `shutil._access_check`
#[cfg(unix)]
fn access_check(path: &Path) -> bool {
    let Ok(c) = CString::new(path.as_os_str().as_bytes()) else {
        return false;
    };
    let ok = unsafe { libc::access(c.as_ptr(), libc::F_OK | libc::X_OK) } == 0;
    ok && std::fs::metadata(path).is_ok_and(|m| !m.is_dir())
}

/// Windows 의 도구 찾기(PATHEXT 순서 · `;` 로 나눈 PATH)는 아직이다 — R2 가 옮긴다. 그때까지 어떤
/// 도구도 찾지 못한 것으로 답한다(틀린 파일을 실행하지 않는다)
#[cfg(windows)]
fn access_check(_path: &Path) -> bool {
    false
}

/// Python `os.path.join(dir, name)`(name 에 `/` 가 없을 때)
fn join(dir: &str, name: &str) -> String {
    if dir.is_empty() || dir.ends_with('/') {
        format!("{dir}{name}")
    } else {
        format!("{dir}/{name}")
    }
}

/// Python `shutil.which(name, path=path)`(POSIX): 폴더 부분이 있으면 그 자리만, 빈 PATH 는 없음,
/// 같은 폴더는 한 번만
pub fn which(name: &str, path: &str) -> Option<String> {
    if name.contains('/') {
        return access_check(Path::new(name)).then(|| name.to_string());
    }
    if path.is_empty() {
        return None;
    }
    let mut seen: Vec<&str> = Vec::new();
    for dir in path.split(':') {
        if seen.contains(&dir) {
            continue;
        }
        seen.push(dir);
        let candidate = join(dir, name);
        if access_check(Path::new(&candidate)) {
            return Some(candidate);
        }
    }
    None
}

/// Python `os.path.abspath` 의 폴더 부분 — 정규화(`.` · `..` · 겹친 `/`)한 절대 경로의 dirname
fn abs_dirname(path: &str) -> String {
    let full = if path.starts_with('/') {
        path.to_string()
    } else {
        let cwd = std::env::current_dir().map(|p| p.to_string_lossy().into_owned()).unwrap_or_default();
        join(&cwd, path)
    };
    let mut parts: Vec<&str> = Vec::new();
    for part in full.split('/') {
        match part {
            "" | "." => {}
            ".." => {
                parts.pop();
            }
            p => parts.push(p),
        }
    }
    parts.pop();
    format!("/{}", parts.join("/"))
}

/// Python `is_clt_shim`: `/usr/bin/` 바로 아래이고 바이트에 `libxcselect` 가 든 실행 파일(macOS 만).
/// `xcode-select` 자신은 뺀다
pub fn is_clt_shim(path: &str, shim: &Shim<'_>) -> bool {
    if !shim.platform.starts_with("darwin") {
        return false;
    }
    if Path::new(path).file_name().is_some_and(|n| n == "xcode-select") {
        return false;
    }
    let trimmed = shim.dir.trim_end_matches('/');
    let folder = if trimmed.is_empty() { "/" } else { trimmed };
    if abs_dirname(path) != folder {
        return false;
    }
    let Ok(mut fh) = std::fs::File::open(path) else {
        return false;
    };
    let mut tail: Vec<u8> = Vec::new();
    let mut chunk = vec![0u8; READ_CHUNK];
    loop {
        let n = match fh.read(&mut chunk) {
            Ok(0) => return false,
            Ok(n) => n,
            Err(e) if e.kind() == std::io::ErrorKind::Interrupted => continue,
            Err(_) => return false,
        };
        let mut window = tail.clone();
        window.extend_from_slice(&chunk[..n]);
        if window.windows(SHIM_MARKER.len()).any(|w| w == SHIM_MARKER) {
            return true;
        }
        let keep = n.min(SHIM_MARKER.len());
        tail = chunk[n - keep..n].to_vec();
    }
}

/// `xcode-select -p` 답의 1분 캐시(Python `_CLT_CACHE`). 시계는 부르는 쪽이 준다
pub struct CltCache {
    cached: Mutex<Option<(f64, bool)>>,
}

impl CltCache {
    pub const fn new() -> CltCache {
        CltCache { cached: Mutex::new(None) }
    }

    /// `now` 에서 1분 안의 답이 있으면 그것, 아니면 `probe` 를 돌려 적는다
    pub fn installed(&self, now: f64, probe: impl FnOnce() -> bool) -> bool {
        if let Some((at, ok)) = *self.cached.lock().unwrap_or_else(|e| e.into_inner()) {
            if now - at < CLT_CACHE_SECONDS {
                return ok;
            }
        }
        let ok = probe();
        *self.cached.lock().unwrap_or_else(|e| e.into_inner()) = Some((now, ok));
        ok
    }
}

impl Default for CltCache {
    fn default() -> Self {
        CltCache::new()
    }
}

static CLT: CltCache = CltCache::new();

/// `xcode-select -p` 가 성공하나(1분 캐시). 명령이 없거나 5초 안에 안 끝나면 False
pub fn clt_installed() -> bool {
    CLT.installed(crate::runner::monotonic(), xcode_select_answers)
}

fn xcode_select_answers() -> bool {
    let spawned = Command::new(XCODE_SELECT)
        .arg("-p")
        .env_clear()
        .env("PATH", "/usr/bin:/bin")
        .stdin(Stdio::null())
        .stdout(Stdio::piped())
        .stderr(Stdio::null())
        .spawn();
    let Ok(mut child) = spawned else {
        return false;
    };
    let Some(mut out) = child.stdout.take() else {
        return false;
    };
    let reader = std::thread::spawn(move || {
        let mut buf = Vec::new();
        let _ = out.read_to_end(&mut buf);
        buf
    });
    let until = Instant::now() + Duration::from_secs(5);
    let status = loop {
        match child.try_wait() {
            Ok(Some(s)) => break s,
            Ok(None) if Instant::now() < until => std::thread::sleep(Duration::from_millis(10)),
            _ => {
                let _ = child.kill();
                let _ = child.wait();
                return false;
            }
        }
    };
    let out = reader.join().unwrap_or_default();
    status.success() && has_text(&out)
}

/// Python `bool(out.strip())` — 답에 공백 밖의 글자가 있나. `bytes.strip()` 은 ASCII 공백 여섯을
/// 벗긴다. Rust 의 `is_ascii_whitespace` 에는 `\x0b`(세로 탭)가 없다
fn has_text(out: &[u8]) -> bool {
    out.iter().any(|b| !matches!(b, b' ' | b'\t' | b'\n' | b'\r' | 0x0b | 0x0c)) // mutcheck: rs-clt-answer-vertical-tab
}

/// Python `tool_blocked`: 실행하면 CLT 설치 대화상자를 띄우는 shim 인가
pub fn tool_blocked(path: &str, shim: &Shim<'_>) -> bool {
    is_clt_shim(path, shim) && !(shim.clt_installed)()
}

/// Python `find_tool`: `shutil.which` 에 shim 규칙을 더한 것 — 막힌 shim 이면 None
pub fn find_tool(name: &str, path: &str, shim: &Shim<'_>) -> Option<String> {
    let found = which(name, path)?;
    (!tool_blocked(&found, shim)).then_some(found)
}

/// Python `missing_note`: 못 쓰는 shim 이라 없는 것이면 그 사연
pub fn missing_note(name: &str, env_path: Option<&str>, shim: &Shim<'_>) -> Option<&'static str> {
    let raw = env_path.unwrap_or("");
    let found = if !raw.is_empty() || name.starts_with('/') { which(name, raw) } else { None };
    found.filter(|f| tool_blocked(f, shim)).map(|_| CLT_NOTE)
}

/// Python `missing_tools`: `requires` 중 잡의 PATH(`env_path`, 없으면 빈 PATH)에서 못 찾은 것 —
/// 선언 순서대로. PATH 의 상대 항목은 `cwd`(잡이면 워크스페이스) 기준이다
pub fn missing_tools(requires: &[String], env_path: Option<&str>, cwd: &Path, shim: &Shim<'_>) -> Vec<String> {
    let base = cwd.to_string_lossy().into_owned(); // mutcheck: rs-requires-path-server-cwd
    let raw = env_path.unwrap_or("");
    let entries: Vec<String> = if raw.is_empty() {
        Vec::new()
    } else {
        raw.split(':').map(|e| py_join_entry(&base, e)).collect()
    };
    let path = entries.join(":");
    requires.iter().filter(|n| find_tool(n, &path, shim).is_none()).cloned().collect() // mutcheck: rs-requires-check-skipped
}

/// Python `os.path.join(base, entry)` — 절대 항목은 그대로
fn py_join_entry(base: &str, entry: &str) -> String {
    if entry.starts_with('/') { entry.to_string() } else { join(base, entry) }
}

/// Python `measure_tools`: 잡이 오기 전의 측정 — (없는 것, 작업 공간에만 있을 수 있는 것)
pub fn measure_tools(requires: &[String], env_path: Option<&str>, shim: &Shim<'_>) -> (Vec<String>, Vec<String>) {
    let raw = env_path.unwrap_or("");
    let entries: Vec<&str> = if raw.is_empty() { Vec::new() } else { raw.split(':').collect() };
    let absolute: Vec<&str> = entries.iter().copied().filter(|e| e.starts_with('/')).collect();
    let has_relative = entries.iter().any(|e| !e.starts_with('/'));
    let path = absolute.join(":");
    let (mut missing, mut workspace) = (Vec::new(), Vec::new());
    for name in requires {
        if name.starts_with('/') {
            let ok = std::fs::metadata(name).is_ok_and(|m| m.is_file()) && access_check(Path::new(name));
            if !ok || tool_blocked(name, shim) {
                missing.push(name.clone());
            }
            continue;
        }
        if find_tool(name, &path, shim).is_some() {
            continue;
        }
        if has_relative { workspace.push(name.clone()) } else { missing.push(name.clone()) }
    }
    (missing, workspace)
}

/// Python `public_tool_name`: 선언 항목의 공개 이름(절대 경로면 basename)
pub fn public_tool_name(tool: &str) -> String {
    tool.rsplit('/').next().unwrap_or(tool).to_string()
}

/// Python `_preflight_lines`: 잡 로그의 판정 줄 — 공개 이름과 ok/missing 만
pub fn preflight_lines(requires: &[String], missing: &[String]) -> Vec<String> {
    if !missing.is_empty() {
        return missing.iter().map(|n| format!("[rcm] required tool {}: missing", public_tool_name(n))).collect();
    }
    let verdicts: Vec<String> = requires.iter().map(|n| format!("{} ok", public_tool_name(n))).collect();
    vec![format!("[rcm] required tools: {}", verdicts.join(" · "))]
}

#[cfg(test)]
#[cfg_attr(windows, allow(dead_code))] // POSIX 만의 시험이 쓰는 도우미가 Windows 에서는 안 쓰인다
mod tests {
    // `#[cfg(unix)]` 가 붙은 시험 · 도우미는 POSIX 도구(sh · 신호 · 모드 · 심볼릭 링크)에 기댄다. 그 시험이
    // 지키는 규칙의 Windows 짝은 `#[cfg(windows)]` 시험이 따로 지킨다. 나머지는 두 OS 에서 같이 돈다
    use super::*;
    use crate::outbox::json::{self, Value};
    #[cfg(unix)]
    use std::os::unix::fs::PermissionsExt;
    use std::path::PathBuf;
    use std::sync::atomic::{AtomicUsize, Ordering};

    fn vector(name: &str) -> Value {
        let path = Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../tests/vectors/worker")
            .join(format!("{name}.json"));
        json::parse(&std::fs::read_to_string(path).unwrap()).unwrap()
    }

    fn cases(name: &str) -> Vec<Value> {
        match vector(name).get("cases") {
            Some(Value::Array(c)) => c.clone(),
            _ => panic!("no cases in {name}"),
        }
    }

    fn scratch() -> PathBuf {
        static N: AtomicUsize = AtomicUsize::new(0);
        let d = std::env::temp_dir().join(format!("rcmw-tools-{}-{}", std::process::id(), N.fetch_add(1, Ordering::SeqCst)));
        let _ = std::fs::remove_dir_all(&d);
        std::fs::create_dir_all(&d).unwrap();
        // macOS 의 /var → /private/var — abspath 비교가 실제 경로로 되게
        d.canonicalize().unwrap()
    }

    fn root_str(v: &Value, root: &Path) -> String {
        v.as_str().unwrap().replace("<root>", &root.to_string_lossy())
    }

    fn unroot(s: &str, root: &Path) -> String {
        s.replace(&*root.to_string_lossy(), "<root>")
    }

    #[cfg(unix)]
    /// `{path, mode, bytes}`(bytes 는 latin-1 글자)를 만든다
    fn make_files(root: &Path, inp: &Value) {
        let Some(Value::Array(files)) = inp.get("files") else { return };
        for f in files {
            let p = root.join(f.get("path").and_then(Value::as_str).unwrap());
            std::fs::create_dir_all(p.parent().unwrap()).unwrap();
            let text = f.get("bytes").and_then(Value::as_str).unwrap_or("#!/bin/sh\n");
            let bytes: Vec<u8> = text.chars().map(|c| c as u32 as u8).collect();
            std::fs::write(&p, bytes).unwrap();
            let mode = u32::from_str_radix(f.get("mode").and_then(Value::as_str).unwrap_or("755"), 8).unwrap();
            std::fs::set_permissions(&p, std::fs::Permissions::from_mode(mode)).unwrap();
        }
    }

    fn rule<'a>(root: &Path, inp: &Value, clt: &'a (dyn Fn() -> bool + Sync)) -> Shim<'a> {
        Shim {
            dir: format!("{}/", root.join("usr/bin").to_string_lossy()),
            platform: inp.get("platform").and_then(Value::as_str).unwrap_or("darwin").to_string(),
            clt_installed: clt,
        }
    }

    fn clt(inp: &Value) -> bool {
        inp.get("clt_installed") == Some(&Value::Bool(true))
    }

    #[cfg(unix)]
    #[test]
    fn rw28_find_tool_matches_the_vector() {
        for case in cases("find_tool") {
            let id = case.get("id").and_then(Value::as_str).unwrap().to_string();
            let inp = case.get("input").unwrap();
            let root = scratch();
            make_files(&root, inp);
            let installed = clt(inp);
            let answer = move || installed;
            let shim = rule(&root, inp, &answer);
            let Some(Value::Array(entries)) = inp.get("path_entries") else { panic!() };
            let path: Vec<String> = entries.iter().map(|e| root_str(e, &root)).collect();
            let name = root_str(inp.get("name").unwrap(), &root);
            let got = find_tool(&name, &path.join(":"), &shim).map(|s| unroot(&s, &root));
            assert_eq!(json::opt_str(got.as_deref()), *case.get("expect").unwrap(), "{id}");
            let _ = std::fs::remove_dir_all(&root);
        }
    }

    #[cfg(unix)]
    #[test]
    fn rw28_missing_tools_matches_the_vector() {
        for case in cases("missing_tools") {
            let id = case.get("id").and_then(Value::as_str).unwrap().to_string();
            let inp = case.get("input").unwrap();
            let root = scratch();
            make_files(&root, inp);
            let installed = clt(inp);
            let answer = move || installed;
            let shim = rule(&root, inp, &answer);
            let Some(Value::Array(req)) = inp.get("requires") else { panic!() };
            let requires: Vec<String> = req.iter().map(|r| root_str(r, &root)).collect();
            let path = inp.get("path").and_then(Value::as_str).map(|p| p.replace("<root>", &root.to_string_lossy()));
            let cwd = PathBuf::from(root_str(inp.get("cwd").unwrap(), &root));
            let got: Vec<Value> = missing_tools(&requires, path.as_deref(), &cwd, &shim)
                .iter()
                .map(|s| Value::Str(unroot(s, &root)))
                .collect();
            assert_eq!(Value::Array(got), *case.get("expect").unwrap(), "{id}");
            let _ = std::fs::remove_dir_all(&root);
        }
    }

    #[cfg(unix)]
    #[test]
    fn rw28_the_clt_shim_rule_matches_the_vector() {
        let mut n = 0;
        for case in cases("clt_shim") {
            let id = case.get("id").and_then(Value::as_str).unwrap().to_string();
            let inp = case.get("input").unwrap();
            let expect = case.get("expect").unwrap();
            if inp.get("kind").and_then(Value::as_str) == Some("cache") {
                // `xcode-select -p` 답을 60초 다시 쓴다 — 시계는 손으로 민다
                let cache = CltCache::new();
                let (mut now, calls) = (1000.0, std::cell::Cell::new(0));
                let Some(Value::Array(steps)) = inp.get("steps") else { panic!() };
                let mut out = Vec::new();
                for step in steps {
                    now += step.as_py_number().unwrap();
                    cache.installed(now, || {
                        calls.set(calls.get() + 1);
                        true
                    });
                    out.push(Value::Int(calls.get()));
                }
                assert_eq!(Value::Array(out), *expect, "{id}");
                n += 1;
                continue;
            }
            let root = scratch();
            make_files(&root, inp);
            let installed = clt(inp);
            let answer = move || installed;
            let shim = rule(&root, inp, &answer);
            let target = root_str(inp.get("path").unwrap(), &root);
            let got = json::object(vec![
                ("is_clt_shim", Value::Bool(is_clt_shim(&target, &shim))),
                ("tool_blocked", Value::Bool(tool_blocked(&target, &shim))),
            ]);
            assert!(got.same(expect), "{id}: {got:?}");
            n += 1;
            let _ = std::fs::remove_dir_all(&root);
        }
        assert!(n >= 8);
    }

    #[cfg(unix)]
    #[test]
    fn rw28_measure_and_notes_follow_the_python_rules() {
        let root = scratch();
        let bin = root.join("bin");
        std::fs::create_dir_all(&bin).unwrap();
        std::fs::write(bin.join("cc"), "#!/bin/sh\n").unwrap();
        std::fs::set_permissions(bin.join("cc"), std::fs::Permissions::from_mode(0o755)).unwrap();
        let no = || false;
        let shim = Shim { dir: "/usr/bin/".into(), platform: "darwin".into(), clt_installed: &no };
        let req = |v: &[&str]| v.iter().map(|s| s.to_string()).collect::<Vec<_>>();
        let path = format!("{}:tools", bin.to_string_lossy());
        assert_eq!(measure_tools(&req(&["cc", "gen", "/nope/x"]), Some(&path), &shim), (req(&["/nope/x"]), req(&["gen"])));
        assert_eq!(measure_tools(&req(&["gen"]), None, &shim), (req(&["gen"]), req(&[])));
        assert_eq!(public_tool_name("/opt/sdk/bin/flutter"), "flutter");
        assert_eq!(preflight_lines(&req(&["sh", "/x/make"]), &[]), vec!["[rcm] required tools: sh ok · make ok"]);
        assert_eq!(preflight_lines(&req(&["sh"]), &req(&["/x/make"])), vec!["[rcm] required tool make: missing"]);
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn l8_the_xcode_select_answer_is_stripped_like_python_bytes() {
        // P6-1 LOW: Python `bytes.strip()` 은 ASCII 공백 여섯(` \t\n\r\x0b\x0c`)을 벗긴다. Rust 의
        // `is_ascii_whitespace` 에는 `\x0b` 가 없다 — 세로 탭만 찍은 답을 「깔림」으로 읽었다
        for (out, want) in [
            (&b"/Library/Developer/CommandLineTools\n"[..], true),
            (b"\x0b", false),
            (b" \t\n\r\x0b\x0c", false),
            (b"", false),
            (b"\x1c", true), // bytes.strip() 은 \x1c 를 남긴다
        ] {
            assert_eq!(has_text(out), want, "{out:?}");
        }
    }
}
