//! tree 잡의 자재화(M5u PR4 · RW12 (b) · RW16, Python `RemoteWorker._materialize` 의 tree 갈래).
//!
//! 스냅샷을 `<data>/jobs/<id>/tree.tar.gz` 로 받고(`.part` 에 받아 길이를 확인한 뒤 바꾼다) 워크스페이스에
//! 거르며 푼다(`tar::extract_tree`). 받은 파일은 풀든 못 풀든 지운다.
//!
//! - 서버와 끊김(상태 0 · 503): `snapshot_unreachable` — `lost`(결정 259)
//! - 그 밖의 거절(404 · 409 …): `snapshot_download_failed` + `status`
//! - 거른 결과의 거절: `snapshot_rejected` + `kind` + `member`
//! - 워크스페이스를 못 만듦: Python 은 그 OSError 가 올라가 안전망이 `worker error` 로 닫는다
//!
//! M11: 서버가 등록 응답에서 `tree_blobs: true` 라고 하고 캐시가 켜져 있으면(`tree_cache_max_bytes`,
//! 기본 4 GiB) 먼저 `tree_cache` 의 길(manifest + 모자란 blob)로 간다. 되돌아가면 아래의 길 그대로다.
//!
//! git_ref 잡은 이 파일이 아니라 `git.rs` 가 이 워커의 미러에서 받는다(M5u PR5, RW17).

use std::path::Path;

use crate::client::WorkerClient;
use crate::outbox::json::Value;
use crate::tar::{self, TreeError};
use crate::tree_cache::{self, Route};

/// 자재화가 실패한 까닭
#[derive(Debug)]
pub enum Failure {
    /// 서버와 끊겼다 — `lost` + `snapshot_unreachable`
    Unreachable { log: String },
    /// 확정 결함 — `failed` + 코드 · 공개 인자
    Code { code: &'static str, args: Vec<(String, Value)>, log: String },
    /// OS 오류(안전망 — `worker error: <클래스>`)
    Io(std::io::Error),
}

/// 스냅샷을 받아 푼다
pub fn materialize_tree(client: &WorkerClient, data_dir: &Path, job_id: u64, workspace: &Path) -> Result<(), Failure> {
    if workspace.exists() {
        let _ = std::fs::remove_dir_all(workspace);
    }
    // M11 — 서버가 manifest 와 모자란 blob 만 받는 길을 내고 캐시가 켜져 있으면 그 길로 먼저 간다. 캐시는
    // 최적화일 뿐이라 잡은 캐시 때문에 실패하지 않는다: 되돌아가면 아래의 `GET …/tree` 로 전체를 받는다.
    // 끊김(상태 0)은 되돌아가기보다 먼저 본다 — `lost`(결정 259)
    match tree_cache::materialize_cached(client, data_dir, job_id, workspace) {
        Route::Cached => return Ok(()),
        Route::Unreachable(e) => return Err(Failure::Unreachable { log: format!("download failed: {}", e.message) }),
        Route::Tar(Some(reason)) => {
            crate::worker::log_line(&format!("#{job_id}: file cache not used ({reason}) — downloading the whole tar"));
        }
        Route::Tar(None) => {}
    }
    let tar_path = data_dir.join("jobs").join(job_id.to_string()).join("tree.tar.gz");
    if let Err(e) = client.download_tree(job_id, &tar_path) {
        if e.status == 0 || e.status == 503 {
            return Err(Failure::Unreachable { log: format!("download failed: {}", e.message) });
        }
        // 공개로는 상태 코드만 — 서버 문구에는 경로가 섞인다
        return Err(Failure::Code {
            code: "snapshot_download_failed",
            args: vec![("status".into(), Value::Int(i128::from(e.status)))],
            log: format!("download failed: {}", e.message),
        });
    }
    let out = tar::extract_tree(&tar_path, workspace);
    let _ = std::fs::remove_file(&tar_path);
    match out {
        Ok(_) => Ok(()),
        Err(TreeError::Io(e)) => Err(Failure::Io(e)),
        Err(TreeError::Rejected(r)) => {
            let mut args = vec![("kind".to_string(), Value::Str(r.kind.into()))];
            if let Some(m) = r.member {
                args.push(("member".into(), Value::Str(m)));
            }
            Err(Failure::Code { code: "snapshot_rejected", args, log: r.log })
        }
    }
}

#[cfg(test)]
mod tests {
    // `#[cfg(unix)]` 가 붙은 시험 · 도우미는 POSIX 도구(sh · 신호 · 모드 · 심볼릭 링크)에 기댄다. 그 시험이
    // 지키는 규칙의 Windows 짝은 `#[cfg(windows)]` 시험이 따로 지킨다. 나머지는 두 OS 에서 같이 돈다
    use super::*;
    use crate::http::testserver::{json as answer, start};
    #[cfg(unix)]
    use crate::tar::tests::{gzip, tar_bytes};

    fn tmp(tag: &str) -> std::path::PathBuf {
        let d = std::env::temp_dir().join(format!("rcmw-tree-{tag}-{}-{}", std::process::id(), crate::client::session_id()));
        std::fs::create_dir_all(&d).unwrap();
        d
    }

    #[cfg(unix)]
    #[test]
    fn rw12_b_the_snapshot_is_streamed_to_a_part_file_and_extracted() {
        let body = gzip(&tar_bytes(&[("a.txt".into(), b'0', 0o644, b"hi".to_vec(), String::new())]));
        let len = body.len();
        let srv = start(move |_, _| {
            let mut out = format!("HTTP/1.1 200 OK\r\nContent-Length: {len}\r\n\r\n").into_bytes();
            out.extend_from_slice(&body);
            Some(out)
        });
        let root = tmp("ok");
        let c = WorkerClient::new(&srv.url(), "t").unwrap();
        materialize_tree(&c, &root, 3, &root.join("ws")).unwrap();
        assert_eq!(std::fs::read(root.join("ws/a.txt")).unwrap(), b"hi");
        // 받은 파일과 .part 는 남지 않는다
        assert!(std::fs::read_dir(root.join("jobs/3")).unwrap().next().is_none());
        let r = &srv.requests()[0];
        assert_eq!(r.request_line(), "GET /worker/jobs/3/tree HTTP/1.1");
        assert_eq!(r.header("accept").as_deref(), Some("application/gzip"));
        assert_eq!(r.header("x-rcm-worker-session"), Some(c.session_id.clone()));
        let _ = std::fs::remove_dir_all(&root);
    }

    #[test]
    fn rw16_b_rl23_a_short_body_is_unreachable_a_404_is_a_download_failure() {
        let srv = start(|_, n| {
            Some(match n {
                0 => b"HTTP/1.1 200 OK\r\nContent-Length: 100\r\n\r\nshort".to_vec(),
                _ => answer(404, r#"{"error": "no snapshot at /srv/x"}"#),
            })
        });
        let root = tmp("bad");
        let c = WorkerClient::new(&srv.url(), "t").unwrap();
        let e = materialize_tree(&c, &root, 4, &root.join("ws")).unwrap_err();
        assert!(matches!(e, Failure::Unreachable { .. }), "{e:?}");
        let e = materialize_tree(&c, &root, 4, &root.join("ws")).unwrap_err();
        match e {
            Failure::Code { code, args, .. } => {
                assert_eq!(code, "snapshot_download_failed");
                assert_eq!(args, vec![("status".to_string(), Value::Int(404))]);
            }
            other => panic!("{other:?}"),
        }
        // .part 는 남지 않는다
        let left: Vec<_> = std::fs::read_dir(root.join("jobs/4")).unwrap().collect();
        assert!(left.is_empty(), "{left:?}");
        let _ = std::fs::remove_dir_all(&root);
    }

    #[cfg(unix)]
    #[test]
    fn rw16_a_rejected_snapshot_names_its_kind_and_member() {
        let body = gzip(&tar_bytes(&[("../x".into(), b'0', 0o644, b"x".to_vec(), String::new())]));
        let len = body.len();
        let srv = start(move |_, _| {
            let mut out = format!("HTTP/1.1 200 OK\r\nContent-Length: {len}\r\n\r\n").into_bytes();
            out.extend_from_slice(&body);
            Some(out)
        });
        let root = tmp("rej");
        let c = WorkerClient::new(&srv.url(), "t").unwrap();
        match materialize_tree(&c, &root, 5, &root.join("ws")).unwrap_err() {
            Failure::Code { code, args, .. } => {
                assert_eq!(code, "snapshot_rejected");
                assert_eq!(args[0], ("kind".to_string(), Value::Str("escapes_workspace".into())));
                assert_eq!(args[1], ("member".to_string(), Value::Str("../x".into())));
            }
            other => panic!("{other:?}"),
        }
        assert!(!root.join("x").exists());
        let _ = std::fs::remove_dir_all(&root);
    }
}
