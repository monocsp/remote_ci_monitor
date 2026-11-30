//! 로그 조각(M5u PR3 · RW9, 정본은 Python `_JobSender._chunk` — `remote_worker.py`).
//!
//! `acked` 부터 `LOG_BATCH_BYTES` 이하, 마지막 `\n` 에서 자른다 — 한 줄이 두 요청에 걸치지 않는다
//! (m5tb F34 · F35). 서버는 조각마다 비밀을 가리므로 줄 가운데서 자르면 두 조각에 걸친 비밀을 온전히
//! 가리지 못한다. 줄 끝이 배치 안에 없으면 그 줄 끝까지(`LOG_PIECE_MAX_BYTES` 안에서) 한 조각이고,
//! 그 안에도 없으면 상한에서 자른다(서버가 413 으로 거절하는 크기를 만들지 않는다). 줄 끝 없는
//! 꼬리는 스트림이 더 자라지 않을 때(잡이 끝났거나 죽은 세션 D 의 큐)만 보낸다. 오프셋은 가리기 전
//! 원본 바이트 기준이다 — 워커는 가리지 않는다.

use crate::outbox::JobOutbox;

/// 로그 조각의 보통 상한(256 KiB, m5u F22)
pub const LOG_BATCH_BYTES: u64 = 256 * 1024;
/// 줄 끝이 없을 때의 상한(4 MiB) — 서버의 로그 본문 상한
pub const LOG_PIECE_MAX_BYTES: u64 = 4 * 1024 * 1024;

/// 조각을 읽을 스풀(보고 큐). 시험이 읽는 동안 잡이 끝나는 순간을 만든다
pub trait Spool {
    /// finish 기록이 있나(레인이 출력을 다 쓴 뒤에 적는다)
    fn finished(&self) -> bool;
    fn acked(&self) -> u64;
    /// `[start, start + limit)` 에서 있는 만큼. 못 읽으면 None
    fn read(&self, start: u64, limit: u64) -> Option<Vec<u8>>;
}

impl Spool for JobOutbox {
    fn finished(&self) -> bool {
        self.state().finish.is_some()
    }

    fn acked(&self) -> u64 {
        self.state().acked
    }

    fn read(&self, start: u64, limit: u64) -> Option<Vec<u8>> {
        JobOutbox::read(self, start, limit)
    }
}

/// 보낼 다음 조각. 빈 바이트면 지금 보낼 것이 없다(도는 잡의 줄 끝 없는 꼬리). 스풀을 못 읽으면
/// None. `dead` 는 죽은 세션 D 의 큐다(스트림이 더 자라지 않는다)
pub fn next_piece(spool: &dyn Spool, dead: bool) -> Option<Vec<u8>> {
    piece(spool, dead, LOG_BATCH_BYTES, LOG_PIECE_MAX_BYTES)
}

/// `next_piece` 의 상한을 받는 판(벡터 `chunk` 가 작은 상한으로 부른다)
pub fn piece(spool: &dyn Spool, dead: bool, batch: u64, piece_max: u64) -> Option<Vec<u8>> {
    // 스트림이 더 자라지 않는지는 읽기 **전에** 본다. 읽은 뒤에 보면 그 사이 줄 끝이 이어 쓰이고
    // 잡이 끝난 경우 줄 끝 없는 조각을 보내 다음 조각이 줄 가운데서 시작한다(P3 2라운드)
    let final_ = dead || spool.finished();
    let mut data = spool.read(spool.acked(), batch)?;
    let mut cut = data.iter().rposition(|b| *b == b'\n'); // mutcheck: rs-log-chunk-splits-a-line
    if cut.is_none() && data.len() as u64 >= batch { // mutcheck: rs-long-line-cut-mid-line
        data = spool.read(spool.acked(), piece_max)?; // mutcheck: rs-long-line-read-past-the-limit
        cut = data.iter().position(|b| *b == b'\n');
    }
    if let Some(cut) = cut {
        data.truncate(cut + 1);
        return Some(data);
    }
    if data.len() as u64 >= piece_max || final_ { // mutcheck: rs-chunk-end-seen-after-read
        return Some(data);
    }
    Some(Vec::new())
}

#[cfg(test)]
mod tests {
    use super::*;
    use crate::outbox::json::{self, Value};
    use std::cell::{Cell, RefCell};

    fn vector(name: &str) -> Value {
        let path = std::path::Path::new(env!("CARGO_MANIFEST_DIR"))
            .join("../../tests/vectors/worker")
            .join(format!("{name}.json"));
        json::parse(&std::fs::read_to_string(path).unwrap()).unwrap()
    }

    /// 메모리 스풀. `on_read` 가 첫 읽기 뒤에 한 번 돈다
    struct Fake {
        data: RefCell<Vec<u8>>,
        acked: u64,
        finished: Cell<bool>,
        on_read: RefCell<Option<Box<dyn FnOnce(&Fake)>>>,
    }

    impl Spool for Fake {
        fn finished(&self) -> bool {
            self.finished.get()
        }
        fn acked(&self) -> u64 {
            self.acked
        }
        fn read(&self, start: u64, limit: u64) -> Option<Vec<u8>> {
            let data = self.data.borrow();
            let end = (data.len() as u64).min(start + limit);
            let got = data[start.min(end) as usize..end as usize].to_vec();
            drop(data);
            if let Some(f) = self.on_read.borrow_mut().take() {
                f(self);
            }
            Some(got)
        }
    }

    fn fake(stream: &[u8], acked: u64, finished: bool) -> Fake {
        Fake { data: RefCell::new(stream.to_vec()), acked, finished: Cell::new(finished), on_read: RefCell::new(None) }
    }

    #[test]
    fn rw9_chunks_match_the_vector() {
        let doc = vector("chunk");
        let Some(Value::Array(cases)) = doc.get("cases") else { panic!("no cases") };
        assert!(cases.len() >= 6);
        for case in cases {
            let id = case.get("id").and_then(Value::as_str).unwrap();
            let inp = case.get("input").unwrap();
            let stream = inp.get("stream").and_then(Value::as_str).unwrap();
            let f = fake(
                stream.as_bytes(),
                inp.get("acked").and_then(Value::as_py_int).unwrap() as u64,
                inp.get("final") == Some(&Value::Bool(true)),
            );
            let batch = inp.get("batch").and_then(Value::as_py_int).unwrap() as u64;
            let max = inp.get("piece_max").and_then(Value::as_py_int).unwrap() as u64;
            let got = piece(&f, false, batch, max).map(|b| Value::Str(String::from_utf8(b).unwrap()));
            assert_eq!(got.unwrap_or(Value::Null), case.get("expect").cloned().unwrap(), "{id}");
        }
    }

    #[test]
    fn rw9_a_dead_sessions_tail_goes_without_a_line_end() {
        let f = fake(b"aa\nbb", 3, false);
        assert_eq!(piece(&f, false, 8, 32).unwrap(), b"");
        assert_eq!(piece(&f, true, 8, 32).unwrap(), b"bb");
    }

    #[test]
    fn rw9_a_job_that_ends_while_its_piece_is_read_is_not_cut_mid_line() {
        // 읽은 뒤 · finish 를 보기 전에 줄 끝이 이어 쓰이고 잡이 끝난다(test_worker_outbox_m5tb
        // `test_rl17_c_d_…`) — 이번 조각은 비고 다음 조각이 그 줄 전체다
        let f = fake(b"abc", 0, false);
        *f.on_read.borrow_mut() = Some(Box::new(|f: &Fake| {
            f.data.borrow_mut().extend_from_slice(b"def\n");
            f.finished.set(true);
        }));
        assert_eq!(piece(&f, false, 16, 32).unwrap(), b"", "a running job's piece went without its line end");
        assert_eq!(piece(&f, false, 16, 32).unwrap(), b"abcdef\n");
    }

    #[test]
    fn rw9_a_line_longer_than_the_piece_limit_is_cut_at_the_limit() {
        let mut stream = vec![b'x'; 50];
        stream.push(b'\n');
        let f = fake(&stream, 0, false);
        assert_eq!(piece(&f, false, 16, 32).unwrap(), vec![b'x'; 32]);
        let f = fake(&stream, 32, false);
        let mut rest = vec![b'x'; 18];
        rest.push(b'\n');
        assert_eq!(piece(&f, false, 16, 32).unwrap(), rest);
        // 배치보다 길고 상한 안의 줄은 통째로(줄 가운데서 자르지 않는다)
        let mut line = vec![b'y'; 20];
        line.extend_from_slice(b"\nz");
        assert_eq!(piece(&fake(&line, 0, false), false, 16, 32).unwrap(), &line[..21]);
    }

    #[test]
    fn rw9_the_real_outbox_feeds_the_same_pieces() {
        let ob = JobOutbox::new(None);
        ob.append(b"one\ntwo\nthr");
        assert_eq!(next_piece(&ob, false).unwrap(), b"one\ntwo\n");
        ob.state().acked = 8;
        assert_eq!(next_piece(&ob, false).unwrap(), b"");
        ob.state().finish = Some(Value::Object(vec![]));
        assert_eq!(next_piece(&ob, false).unwrap(), b"thr");
    }

    #[test]
    fn rw9_constants_match_the_vector() {
        let doc = vector("constants");
        let Some(Value::Array(cases)) = doc.get("cases") else { panic!() };
        let find = |n: &str| {
            cases
                .iter()
                .find(|c| c.get("input").and_then(|i| i.get("name")).and_then(Value::as_str) == Some(n))
                .and_then(|c| c.get("expect").cloned())
                .unwrap_or_else(|| panic!("{n} not in the vector"))
        };
        assert_eq!(find("LOG_BATCH_BYTES"), Value::Int(i128::from(LOG_BATCH_BYTES)));
        assert_eq!(find("LOG_PIECE_MAX_BYTES"), Value::Int(i128::from(LOG_PIECE_MAX_BYTES)));
    }
}
