//! 작은 HTTP/1.1 클라이언트(M5u 결정 387 · 377, §4.7). 크레이트 없이 직접 쓴다(결정 368).
//!
//! - 요청마다 새 TCP 연결을 열고 `Connection: close` 를 단다 — 서버가 닫은 keep-alive 연결을 다시
//!   쓰는 거짓 실패가 없다(RW12 (a)). Python `urllib` 도 요청마다 연결 하나다.
//! - 본문은 `Content-Length` 로만 보낸다(서버는 chunked 요청에 411). 큰 본문은 흘려 보낸다.
//! - 리다이렉트를 따르지 않는다(Q11 (a) + (a1)). 3xx 는 그 상태 그대로 돌려주고 부르는 쪽이 오류로
//!   읽는다 — `Location` 의 호스트로 가는 요청은 0건이라 Bearer 토큰이 새지 않는다.
//! - `https://` 는 받지 않는다. 앞단의 관문이 그 설정을 기동 전에 거절한다(§4.4 셋째 조건).
//! - 시한은 Python 소켓 시한과 같은 뜻이다: 연결 · 쓰기 · 읽기 한 번마다 `timeout`.

use std::io::{self, BufRead, BufReader, Read, Write};
use std::net::{IpAddr, SocketAddr, TcpStream, ToSocketAddrs};
use std::time::{Duration, Instant};

/// 응답 머리의 상한(서버의 요청 머리 상한과 같은 64 KiB)
pub const MAX_HEAD_BYTES: usize = 64 * 1024;
/// 메모리로 읽는 응답 본문의 상한 — JSON 답은 서버가 64 KiB 안으로 낸다. 큰 본문(스냅샷)은 `sink`
pub const MAX_BODY_BYTES: usize = 16 * 1024 * 1024;
/// 오류 답의 본문은 이만큼만 읽는다(Python `CLIENT_ERROR_BODY_MAX` 와 같은 뜻)
pub const MAX_ERROR_BODY_BYTES: usize = 64 * 1024;

/// `http://host[:port][/prefix]` 를 푼 것
#[derive(Debug, Clone, PartialEq)]
pub struct Base {
    pub host: String,
    pub port: u16,
    /// 경로 앞에 붙일 것(끝의 `/` 는 뗐다). 보통 빈 문자열
    pub prefix: String,
    /// 원래 주소(끝 `/` 뗌) — 메시지에 쓴다
    pub url: String,
}

impl Base {
    pub fn parse(url: &str) -> Result<Base, String> {
        let trimmed = url.trim().trim_end_matches('/');
        let lower = trimmed.to_ascii_lowercase();
        let Some(rest) = lower.strip_prefix("http://").map(|_| &trimmed[7..]) else {
            return Err(format!("{trimmed}: rcmw speaks plain http:// only"));
        };
        let (authority, prefix) = match rest.find('/') {
            Some(i) => (&rest[..i], rest[i..].to_string()),
            None => (rest, String::new()),
        };
        let (host, port) = if let Some(inner) = authority.strip_prefix('[') {
            let Some((h, tail)) = inner.split_once(']') else {
                return Err(format!("{trimmed}: bad address"));
            };
            let port = match tail.strip_prefix(':') {
                Some(p) => p.parse::<u16>().map_err(|_| format!("{trimmed}: bad port"))?,
                None if tail.is_empty() => 80,
                None => return Err(format!("{trimmed}: bad address")),
            };
            (h.to_string(), port)
        } else {
            match authority.rsplit_once(':') {
                Some((h, p)) => (h.to_string(), p.parse::<u16>().map_err(|_| format!("{trimmed}: bad port"))?),
                None => (authority.to_string(), 80),
            }
        };
        if host.is_empty() || host.contains('@') {
            return Err(format!("{trimmed}: bad address"));
        }
        Ok(Base { host, port, prefix, url: trimmed.to_string() })
    }

    /// `Host` 머리의 값(Python `http.client` 처럼 기본 포트 80 이면 포트를 뺀다)
    pub fn host_header(&self) -> String {
        let host = if self.host.contains(':') { format!("[{}]", self.host) } else { self.host.clone() };
        if self.port == 80 { host } else { format!("{host}:{}", self.port) }
    }
}

/// 요청 본문
pub enum Body<'a> {
    /// 본문 없음. POST · PUT 이면 `Content-Length: 0` 을 단다(Python 과 같다)
    Empty,
    Bytes(&'a [u8]),
    /// 길이를 아는 흐름 — 메모리에 올리지 않고 흘려 보낸다
    Stream(&'a mut dyn Read, u64),
}

pub struct Request<'a> {
    pub method: &'a str,
    /// 질의를 포함한 경로(`/worker/spec?pool=mac`)
    pub path: &'a str,
    /// 순서대로 보낸다. `Host` · `Connection` · `Content-Length` 는 여기서 단다
    pub headers: Vec<(String, String)>,
    pub body: Body<'a>,
    pub timeout: Duration,
}

#[derive(Debug)]
pub struct Response {
    pub status: u16,
    pub headers: Vec<(String, String)>,
    /// `sink` 를 주고 2xx 면 비어 있고 `body_len` 만 센다
    pub body: Vec<u8>,
    pub body_len: u64,
}

impl Response {
    pub fn header(&self, name: &str) -> Option<&str> {
        self.headers.iter().find(|(k, _)| k.eq_ignore_ascii_case(name)).map(|(_, v)| v.as_str())
    }
}

fn bad(msg: &str) -> io::Error {
    io::Error::new(io::ErrorKind::InvalidData, msg.to_string())
}

/// 소켓을 여는 함수 — 주소와 시한을 받아 연결 하나를 준다(M13 결정 686). 제품은 늘 `connect` 를
/// 넘긴다: env 나 빌드 옵션으로 바꾸는 길은 없다. cargo 시험만 「주소 지도」를 넘긴다
pub type ConnectFn = dyn Fn(&SocketAddr, Duration) -> io::Result<TcpStream> + Send + Sync;

/// 제품이 쓰는 `ConnectFn`
pub fn connect(addr: &SocketAddr, timeout: Duration) -> io::Result<TcpStream> {
    TcpStream::connect_timeout(addr, timeout)
}

fn connect_base(open: &ConnectFn, base: &Base, timeout: Duration) -> io::Result<TcpStream> {
    let mut last = None;
    for addr in (base.host.as_str(), base.port).to_socket_addrs()? {
        match open(&addr, timeout) {
            Ok(s) => return Ok(s),
            Err(e) => last = Some(e),
        }
    }
    Err(last.unwrap_or_else(|| io::Error::new(io::ErrorKind::NotFound, "no address for the server")))
}

/// 요청 하나를 새 연결로 보내고 답을 읽는다. `sink` 가 있으면 2xx 본문을 거기로 흘린다.
/// 닿지 않음 · 시한 · 깨진 답은 `io::Error`
pub fn send(base: &Base, req: Request, sink: Option<&mut dyn Write>) -> io::Result<Response> {
    send_via(&connect, base, req, sink)
}

/// `send` 와 같되 소켓을 여는 함수를 인자로 받는다(M13 관문이 주소 지도를 끼우는 자리)
pub fn send_via(open: &ConnectFn, base: &Base, req: Request, sink: Option<&mut dyn Write>) -> io::Result<Response> {
    let stream = connect_base(open, base, req.timeout)?;
    stream.set_read_timeout(Some(req.timeout))?;
    stream.set_write_timeout(Some(req.timeout))?;
    let _ = stream.set_nodelay(true);
    let mut head = format!("{} {}{} HTTP/1.1\r\n", req.method, base.prefix, req.path);
    head.push_str(&format!("Host: {}\r\n", base.host_header()));
    for (k, v) in &req.headers {
        if v.contains(['\r', '\n']) || k.contains(['\r', '\n', ':']) {
            return Err(io::Error::new(io::ErrorKind::InvalidInput, "header with a line break"));
        }
        head.push_str(&format!("{k}: {v}\r\n"));
    }
    let length = match &req.body {
        Body::Empty => matches!(req.method, "POST" | "PUT").then_some(0),
        Body::Bytes(b) => Some(b.len() as u64),
        Body::Stream(_, n) => Some(*n),
    };
    if let Some(n) = length {
        head.push_str(&format!("Content-Length: {n}\r\n"));
    }
    head.push_str("Connection: close\r\n\r\n");
    let mut w = io::BufWriter::with_capacity(64 * 1024, &stream);
    w.write_all(head.as_bytes())?;
    match req.body {
        Body::Empty => {}
        Body::Bytes(b) => w.write_all(b)?,
        Body::Stream(r, n) => {
            let copied = io::copy(&mut r.take(n), &mut w)?;
            if copied != n {
                return Err(bad("the request body ended before its length"));
            }
        }
    }
    w.flush()?;
    drop(w);
    let mut r = BufReader::with_capacity(64 * 1024, &stream);
    // 3xx 도 그 상태 그대로 돌려준다 — Location 으로 다시 보내지 않는다(Q11 (a) + (a1))
    read_response(&mut r, req.method == "HEAD", sink) // mutcheck: rs-follows-redirect
}

fn read_line(r: &mut impl BufRead, used: &mut usize) -> io::Result<String> {
    let mut line = Vec::new();
    let n = r.by_ref().take((MAX_HEAD_BYTES - *used + 1) as u64).read_until(b'\n', &mut line)?;
    *used += n;
    if *used > MAX_HEAD_BYTES {
        return Err(bad("the answer's head is too large"));
    }
    if n == 0 || !line.ends_with(b"\n") {
        return Err(bad("the server closed the connection before answering"));
    }
    while line.last().is_some_and(|b| *b == b'\n' || *b == b'\r') {
        line.pop();
    }
    String::from_utf8(line).map_err(|_| bad("the answer's head is not text"))
}

fn read_response(r: &mut impl BufRead, head_only: bool, sink: Option<&mut dyn Write>) -> io::Result<Response> {
    let mut used = 0;
    let status_line = read_line(r, &mut used)?;
    let mut parts = status_line.splitn(3, ' ');
    let version = parts.next().unwrap_or("");
    let status: u16 = parts.next().and_then(|s| s.parse().ok()).ok_or_else(|| bad("not an HTTP answer"))?;
    if !version.starts_with("HTTP/") || !(100..=599).contains(&status) {
        return Err(bad("not an HTTP answer"));
    }
    let mut headers = Vec::new();
    loop {
        let line = read_line(r, &mut used)?;
        if line.is_empty() {
            break;
        }
        if let Some((k, v)) = line.split_once(':') {
            headers.push((k.trim().to_string(), v.trim().to_string()));
        }
    }
    let mut resp = Response { status, headers, body: Vec::new(), body_len: 0 };
    if head_only || status == 204 || status == 304 || (100..200).contains(&status) {
        return Ok(resp);
    }
    let ok = (200..300).contains(&status);
    let cap = if ok { MAX_BODY_BYTES } else { MAX_ERROR_BODY_BYTES } as u64;
    // 2xx 를 sink 로 흘릴 때만 상한이 없다. 메모리로 읽는 답은 cap 까지(오류 답은 앞부분만 읽고
    // 나머지는 버린다 — 연결은 어차피 닫는다)
    let streaming = ok && sink.is_some();
    let limit = if streaming { u64::MAX } else { cap };
    let mut into: Box<dyn Write + '_> = match (ok, sink) {
        (true, Some(s)) => Box::new(s),
        _ => Box::new(&mut resp.body),
    };
    let chunked = resp_header(&resp.headers, "transfer-encoding").is_some_and(|v| v.eq_ignore_ascii_case("chunked"));
    let length = resp_header(&resp.headers, "content-length").map(|v| v.parse::<u64>());
    let got = if chunked {
        read_chunked(r, &mut into, limit)?
    } else if let Some(n) = length {
        let n = n.map_err(|_| bad("bad Content-Length in the answer"))?;
        if n > limit && ok {
            return Err(bad("the answer is too large"));
        }
        let want = n.min(limit);
        let got = io::copy(&mut r.take(want), &mut into)?;
        if got != want {
            return Err(bad("the answer ended before its Content-Length"));
        }
        got
    } else if ok && !streaming {
        // 길이 없는 답은 연결이 닫힐 때까지(Connection: close). 메모리로 읽는 2xx 는 상한을 한 바이트
        // 넘겨 읽어 보고, 넘으면 오류다 — 말없이 자르면 잘린 JSON 을 답으로 읽는다(P3 1라운드 #8)
        let got = io::copy(&mut r.take(limit + 1), &mut into)?;
        if got > limit { // mutcheck: rs-unsized-answer-cut-silently
            return Err(bad("the answer is too large"));
        }
        got
    } else {
        // 오류 답은 앞부분만 읽고 버린다. sink 로 흘리는 2xx 는 상한이 없다
        io::copy(&mut r.take(limit), &mut into)?
    };
    drop(into);
    resp.body_len = got;
    Ok(resp)
}

fn resp_header<'a>(headers: &'a [(String, String)], name: &str) -> Option<&'a str> {
    headers.iter().find(|(k, _)| k.eq_ignore_ascii_case(name)).map(|(_, v)| v.as_str())
}

fn read_chunked(r: &mut impl BufRead, into: &mut dyn Write, limit: u64) -> io::Result<u64> {
    let mut total = 0u64;
    loop {
        let mut used = 0;
        let line = read_line(r, &mut used)?;
        let size = line.split(';').next().unwrap_or("").trim();
        let n = u64::from_str_radix(size, 16).map_err(|_| bad("bad chunk size in the answer"))?;
        if n == 0 {
            // 꼬리 머리들
            loop {
                let mut used = 0;
                if read_line(r, &mut used)?.is_empty() {
                    return Ok(total);
                }
            }
        }
        if total.saturating_add(n) > limit {
            return Err(bad("the answer is too large"));
        }
        let got = io::copy(&mut r.take(n), into)?;
        if got != n {
            return Err(bad("the answer ended inside a chunk"));
        }
        total += n;
        let mut used = 0;
        if !read_line(r, &mut used)?.is_empty() {
            return Err(bad("bad chunk in the answer"));
        }
    }
}

// ── 전체 시한이 있는 요청(M13 결정 686 — hello 전용) ─────────────────────────

/// `send_within` 의 답 — 머리와 상한 안에서 읽은 본문
#[derive(Debug)]
pub struct Bounded {
    pub status: u16,
    /// 상한 안에서 다 읽었을 때의 본문(아니면 비어 있다)
    pub body: Vec<u8>,
    /// 본문이 상한을 넘었다 — `cap + 1` 번째 바이트에서 읽기를 멈췄다
    pub too_big: bool,
    /// 머리는 받았으나 본문을 시한 안에 다 읽지 못했다(끊김 포함)
    pub no_answer: bool,
    /// 본문으로 읽은 바이트 수 — `cap + 1` 을 넘지 않는다
    pub body_read: u64,
}

fn timed_out(what: &str) -> io::Error {
    io::Error::new(io::ErrorKind::TimedOut, what.to_string())
}

fn time_left(end: Instant) -> io::Result<Duration> {
    let left = end.saturating_duration_since(Instant::now());
    if left.is_zero() { Err(timed_out("the deadline passed")) } else { Ok(left) }
}

/// 이름은 따로 둔 스레드에서 풀고 남은 시간만 기다린다. IP 글자는 풀 것이 없다
fn resolve_within(host: &str, port: u16, left: Duration) -> io::Result<Vec<SocketAddr>> {
    if let Ok(ip) = host.parse::<IpAddr>() {
        return Ok(vec![SocketAddr::new(ip, port)]);
    }
    let (tx, rx) = std::sync::mpsc::channel();
    let name = host.to_string();
    std::thread::Builder::new().name("rcm-pair-resolve".into()).spawn(move || {
        let _ = tx.send((name.as_str(), port).to_socket_addrs().map(|it| it.collect::<Vec<_>>()));
    })?;
    rx.recv_timeout(left).map_err(|_| timed_out("the name did not resolve in time"))?
}

/// 읽을 때마다 남은 전체 시간으로 소켓 시한을 다시 건다 — 소켓 조작마다의 시한은 조금씩 흘리는
/// 서버를 막지 못한다
struct DeadlineReader<'a> {
    stream: &'a TcpStream,
    end: Instant,
    per_read: Duration,
}

impl Read for DeadlineReader<'_> {
    fn read(&mut self, buf: &mut [u8]) -> io::Result<usize> {
        let left = self.end.saturating_duration_since(Instant::now()); // mutcheck: rs-hello-deadline-per-read
        if left.is_zero() {
            return Err(timed_out("the answer took too long"));
        }
        let _ = self.per_read;
        self.stream.set_read_timeout(Some(left))?;
        let mut s = self.stream;
        s.read(buf)
    }
}

/// 요청 하나를 전체 시한 `total` 안에서 보낸다. 이름 풀기 · 연결 · 보내기 · 머리 · 본문이 모두 그 안이고,
/// 본문은 `cap` 바이트까지만 읽는다(`cap + 1` 번째에서 멈춘다). 3xx 는 따르지 않는다. 본문은 비었거나
/// `Body::Bytes` 만 보낸다
pub fn send_within_via(open: &ConnectFn, base: &Base, req: Request, total: Duration, cap: usize) -> io::Result<Bounded> {
    let end = Instant::now() + total;
    let addrs = resolve_within(&base.host, base.port, time_left(end)?)?;
    let mut last = None;
    let mut found = None;
    for addr in addrs {
        match open(&addr, time_left(end)?) {
            Ok(s) => {
                found = Some(s);
                break;
            }
            Err(e) => last = Some(e),
        }
    }
    let stream = found.ok_or_else(|| last.unwrap_or_else(|| io::Error::new(io::ErrorKind::NotFound, "no address for the server")))?;
    stream.set_write_timeout(Some(time_left(end)?))?;
    let _ = stream.set_nodelay(true);
    let mut head = format!("{} {}{} HTTP/1.1\r\nHost: {}\r\n", req.method, base.prefix, req.path, base.host_header());
    for (k, v) in &req.headers {
        if v.contains(['\r', '\n']) || k.contains(['\r', '\n', ':']) {
            return Err(io::Error::new(io::ErrorKind::InvalidInput, "header with a line break"));
        }
        head.push_str(&format!("{k}: {v}\r\n"));
    }
    let payload: &[u8] = match &req.body {
        Body::Empty => b"",
        Body::Bytes(b) => b,
        Body::Stream(..) => return Err(io::Error::new(io::ErrorKind::InvalidInput, "no streamed body here")),
    };
    if matches!(req.body, Body::Bytes(_)) || matches!(req.method, "POST" | "PUT") {
        head.push_str(&format!("Content-Length: {}\r\n", payload.len()));
    }
    head.push_str("Connection: close\r\n\r\n");
    let mut w = &stream;
    w.write_all(head.as_bytes())?;
    w.write_all(payload)?;
    w.flush()?;
    let mut r = BufReader::with_capacity(8192, DeadlineReader { stream: &stream, end, per_read: total });
    let mut used = 0;
    let status_line = read_line(&mut r, &mut used)?;
    let mut parts = status_line.splitn(3, ' ');
    let version = parts.next().unwrap_or("");
    let status: u16 = parts.next().and_then(|s| s.parse().ok()).ok_or_else(|| bad("not an HTTP answer"))?;
    if !version.starts_with("HTTP/") || !(100..=599).contains(&status) {
        return Err(bad("not an HTTP answer"));
    }
    let mut headers = Vec::new();
    loop {
        let line = read_line(&mut r, &mut used)?;
        if line.is_empty() {
            break;
        }
        if let Some((k, v)) = line.split_once(':') {
            headers.push((k.trim().to_string(), v.trim().to_string()));
        }
    }
    let mut out = Bounded { status, body: Vec::new(), too_big: false, no_answer: false, body_read: 0 };
    if req.method == "HEAD" || status == 204 || status == 304 || (100..200).contains(&status) {
        return Ok(out);
    }
    let chunked = resp_header(&headers, "transfer-encoding").is_some_and(|v| v.eq_ignore_ascii_case("chunked"));
    let length = resp_header(&headers, "content-length").map(|v| v.parse::<u64>());
    let limit = cap as u64 + 1; // mutcheck: rs-hello-body-uncapped
    let mut body = Vec::new();
    let read = if chunked {
        read_bounded_chunks(&mut r, &mut body, limit)
    } else if let Some(n) = length {
        match n {
            Ok(n) => io::copy(&mut r.by_ref().take(n.min(limit)), &mut body).and_then(|got| {
                if got < n.min(limit) { Err(bad("the answer ended before its Content-Length")) } else { Ok(got) }
            }),
            Err(_) => Err(bad("bad Content-Length in the answer")),
        }
    } else {
        io::copy(&mut r.by_ref().take(limit), &mut body)
    };
    match read {
        Ok(got) => {
            out.body_read = got;
            out.too_big = got as usize > cap;
            if !out.too_big {
                out.body = body;
            }
        }
        Err(_) => {
            out.no_answer = true;
            out.body_read = body.len() as u64;
        }
    }
    Ok(out)
}

/// 길이 없이 조각으로 오는 본문 — `limit` 바이트를 읽으면 멈춘다
fn read_bounded_chunks(r: &mut impl BufRead, into: &mut Vec<u8>, limit: u64) -> io::Result<u64> {
    let mut total = 0u64;
    loop {
        let mut used = 0;
        let line = read_line(r, &mut used)?;
        let size = line.split(';').next().unwrap_or("").trim();
        let n = u64::from_str_radix(size, 16).map_err(|_| bad("bad chunk size in the answer"))?;
        if n == 0 {
            loop {
                let mut used = 0;
                if read_line(r, &mut used)?.is_empty() {
                    return Ok(total);
                }
            }
        }
        let want = n.min(limit - total);
        let got = io::copy(&mut r.take(want), into)?;
        total += got;
        if got != want {
            return Err(bad("the answer ended inside a chunk"));
        }
        if total >= limit {
            return Ok(total);
        }
        let mut used = 0;
        if !read_line(r, &mut used)?.is_empty() {
            return Err(bad("bad chunk in the answer"));
        }
    }
}

/// `send_within_via` 에 제품의 `connect` 를 끼운 것
pub fn send_within(base: &Base, req: Request, total: Duration, cap: usize) -> io::Result<Bounded> {
    send_within_via(&connect, base, req, total, cap)
}

#[cfg(test)]
pub(crate) mod testserver {
    //! 시험용 가짜 서버 — 받은 요청을 적고 정한 답을 낸다. 연결마다 요청 하나
    use std::io::{Read, Write};
    use std::net::TcpListener;
    use std::sync::atomic::{AtomicBool, Ordering};
    use std::sync::{Arc, Mutex};
    use std::thread;

    #[derive(Debug, Clone)]
    pub struct Seen {
        pub head: String,
        pub body: Vec<u8>,
    }

    impl Seen {
        pub fn header(&self, name: &str) -> Option<String> {
            self.head.lines().skip(1).find_map(|l| {
                let (k, v) = l.split_once(':')?;
                k.trim().eq_ignore_ascii_case(name).then(|| v.trim().to_string())
            })
        }
        pub fn request_line(&self) -> &str {
            self.head.lines().next().unwrap_or("")
        }
    }

    pub struct Server {
        pub port: u16,
        pub seen: Arc<Mutex<Vec<Seen>>>,
        pub connections: Arc<Mutex<usize>>,
        stop: Arc<AtomicBool>,
    }

    /// 서버가 버려지면 귀(listener)를 닫는다. 닫지 않으면 시험이 수백 개 도는 동안 열린 파일이 쌓여
    /// 256 개로 막힌 셸(macOS 기본)에서 "Too many open files" 가 난다. 받는 스레드는 `accept` 에서 자고
    /// 있으므로 자기 포트에 한 번 연결해 깨운다
    impl Drop for Server {
        fn drop(&mut self) {
            self.stop.store(true, Ordering::SeqCst);
            let _ = std::net::TcpStream::connect(self.addr());
        }
    }

    impl Server {
        pub fn url(&self) -> String {
            format!("http://127.0.0.1:{}", self.port)
        }
        pub fn addr(&self) -> std::net::SocketAddr {
            std::net::SocketAddr::from(([127, 0, 0, 1], self.port))
        }
        pub fn requests(&self) -> Vec<Seen> {
            self.seen.lock().unwrap().clone()
        }
    }

    fn read_request(conn: &mut std::net::TcpStream) -> Option<Seen> {
        let mut buf = Vec::new();
        let mut byte = [0u8; 1];
        while !buf.ends_with(b"\r\n\r\n") {
            if conn.read(&mut byte).ok()? == 0 {
                return None;
            }
            buf.push(byte[0]);
        }
        let head = String::from_utf8_lossy(&buf).to_string();
        let seen = Seen { head, body: Vec::new() };
        let len: usize = seen.header("content-length").and_then(|v| v.parse().ok()).unwrap_or(0);
        let mut body = vec![0u8; len];
        conn.read_exact(&mut body).ok()?;
        Some(Seen { body, ..seen })
    }

    /// `answer` 가 요청마다 보낼 바이트를 정한다(None 이면 아무것도 보내지 않고 닫는다 —
    /// `hang` 이면 닫지도 않고 붙잡는다)
    pub fn start<F>(answer: F) -> Server
    where
        F: Fn(&Seen, usize) -> Option<Vec<u8>> + Send + 'static,
    {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        let seen = Arc::new(Mutex::new(Vec::new()));
        let connections = Arc::new(Mutex::new(0usize));
        let (s2, c2) = (seen.clone(), connections.clone());
        let stop = Arc::new(AtomicBool::new(false));
        let stop2 = stop.clone();
        thread::spawn(move || {
            for conn in listener.incoming() {
                if stop2.load(Ordering::SeqCst) {
                    break;
                }
                let Ok(mut conn) = conn else { break };
                *c2.lock().unwrap() += 1;
                let Some(req) = read_request(&mut conn) else { continue };
                let n = {
                    let mut g = s2.lock().unwrap();
                    g.push(req.clone());
                    g.len() - 1
                };
                match answer(&req, n) {
                    Some(bytes) => {
                        let _ = conn.write_all(&bytes);
                    }
                    None => {
                        // 답 없이 붙잡는다 — 시한 시험
                        thread::spawn(move || {
                            let mut sink = [0u8; 64];
                            let _ = conn.read(&mut sink);
                        });
                    }
                }
            }
        });
        Server { port, seen, connections, stop }
    }

    /// `start` 와 같되 연결마다 제 스레드에서 답한다 — 한 요청을 붙잡아 두는 동안 다른 요청에 답하는
    /// 시험(잡 둘의 보고 스레드 · 매달린 finish 옆의 heartbeat)
    pub fn start_threaded<F>(answer: F) -> Server
    where
        F: Fn(&Seen, usize) -> Option<Vec<u8>> + Send + Sync + 'static,
    {
        let listener = TcpListener::bind("127.0.0.1:0").unwrap();
        let port = listener.local_addr().unwrap().port();
        let seen = Arc::new(Mutex::new(Vec::new()));
        let connections = Arc::new(Mutex::new(0usize));
        let (s2, c2) = (seen.clone(), connections.clone());
        let answer = Arc::new(answer);
        let stop = Arc::new(AtomicBool::new(false));
        let stop2 = stop.clone();
        thread::spawn(move || {
            for conn in listener.incoming() {
                if stop2.load(Ordering::SeqCst) {
                    break;
                }
                let Ok(mut conn) = conn else { break };
                *c2.lock().unwrap() += 1;
                let (s3, answer) = (s2.clone(), answer.clone());
                thread::spawn(move || {
                    let Some(req) = read_request(&mut conn) else { return };
                    let n = {
                        let mut g = s3.lock().unwrap();
                        g.push(req.clone());
                        g.len() - 1
                    };
                    match answer(&req, n) {
                        Some(bytes) => {
                            let _ = conn.write_all(&bytes);
                        }
                        None => {
                            let mut sink = [0u8; 64];
                            let _ = conn.read(&mut sink);
                        }
                    }
                });
            }
        });
        Server { port, seen, connections, stop }
    }

    pub fn json(status: u16, body: &str) -> Vec<u8> {
        format!(
            "HTTP/1.1 {status} X\r\nContent-Type: application/json\r\nContent-Length: {}\r\n\r\n{body}",
            body.len()
        )
        .into_bytes()
    }
}

#[cfg(test)]
mod tests {
    use super::testserver::{json, start};
    use super::*;

    fn post<'a>(path: &'a str, body: &'a [u8]) -> Request<'a> {
        Request {
            method: "POST",
            path,
            headers: vec![("Content-Type".into(), "application/json".into())],
            body: Body::Bytes(body),
            timeout: Duration::from_secs(5),
        }
    }

    #[test]
    fn f4_a_dropped_test_server_gives_its_listener_back() {
        // macOS 의 셸은 열린 파일을 256 개로 막는다. 시험 서버가 끝난 뒤에도 귀를 닫지 않으면 시험이 수백 개 도는
        // 동안 쌓여 "Too many open files" 로 연결이 안 되고, 워커 시험이 재시도를 끝없이 돈다(rcm-ci 맥미니 조사)
        let srv = start(|_, _| None);
        let port = srv.port;
        drop(srv);
        let began = std::time::Instant::now();
        while std::net::TcpStream::connect(("127.0.0.1", port)).is_ok() {
            assert!(
                began.elapsed() < Duration::from_secs(5),
                "the listener of a dropped test server is still open"
            );
            std::thread::sleep(Duration::from_millis(10));
        }
    }

    #[test]
    fn rw12_base_urls_are_http_only() {
        let b = Base::parse("http://127.0.0.1:8790/").unwrap();
        assert_eq!((b.host.as_str(), b.port, b.prefix.as_str()), ("127.0.0.1", 8790, ""));
        assert_eq!(b.url, "http://127.0.0.1:8790");
        assert_eq!(b.host_header(), "127.0.0.1:8790");
        let b = Base::parse("http://ci.example").unwrap();
        assert_eq!((b.port, b.host_header().as_str()), (80, "ci.example"));
        let b = Base::parse("http://[::1]:9/rcm").unwrap();
        assert_eq!((b.host.as_str(), b.port, b.prefix.as_str()), ("::1", 9, "/rcm"));
        assert!(Base::parse("https://ci.example").is_err());
        assert!(Base::parse("auto").is_err());
        assert!(Base::parse("http://h:x").is_err());
    }

    #[test]
    fn rw12_a_every_request_is_a_new_connection_that_says_close() {
        let srv = start(|_, _| Some(json(200, "{}")));
        let base = Base::parse(&srv.url()).unwrap();
        for _ in 0..2 {
            let r = send(&base, post("/worker/heartbeat", b"{\"a\": 1}"), None).unwrap();
            assert_eq!(r.status, 200);
            assert_eq!(r.body, b"{}");
        }
        assert_eq!(*srv.connections.lock().unwrap(), 2);
        let reqs = srv.requests();
        assert_eq!(reqs.len(), 2);
        let r = &reqs[0];
        assert_eq!(r.request_line(), "POST /worker/heartbeat HTTP/1.1");
        assert_eq!(r.header("connection").as_deref(), Some("close"));
        assert_eq!(r.header("content-length").as_deref(), Some("8"));
        assert_eq!(r.header("host"), Some(format!("127.0.0.1:{}", srv.port)));
        assert_eq!(r.header("transfer-encoding"), None);
        assert_eq!(r.body, b"{\"a\": 1}");
    }

    #[test]
    fn rw12_b_a_stream_body_goes_with_its_length() {
        let srv = start(|_, _| Some(json(204, "")));
        let base = Base::parse(&srv.url()).unwrap();
        let data = vec![7u8; 300_000];
        let mut reader: &[u8] = &data;
        let req = Request {
            method: "PUT",
            path: "/x",
            headers: vec![],
            body: Body::Stream(&mut reader, data.len() as u64),
            timeout: Duration::from_secs(5),
        };
        assert_eq!(send(&base, req, None).unwrap().status, 204);
        let r = &srv.requests()[0];
        assert_eq!(r.header("content-length").as_deref(), Some("300000"));
        assert_eq!(r.body.len(), 300_000);
        // 빈 POST 도 Content-Length: 0
        let req = Request { method: "POST", path: "/y", headers: vec![], body: Body::Empty, timeout: Duration::from_secs(5) };
        send(&base, req, None).unwrap();
        assert_eq!(srv.requests()[1].header("content-length").as_deref(), Some("0"));
    }

    #[test]
    fn rw11_a_redirect_is_returned_not_followed() {
        let other = start(|_, _| Some(json(200, "{}")));
        let loc = other.url();
        let srv = start(move |_, _| {
            Some(format!("HTTP/1.1 302 Found\r\nLocation: {loc}/x\r\nContent-Length: 0\r\n\r\n").into_bytes())
        });
        let base = Base::parse(&srv.url()).unwrap();
        let r = send(&base, post("/worker/claim", b"{}"), None).unwrap();
        assert_eq!(r.status, 302);
        assert_eq!(*other.connections.lock().unwrap(), 0);
        assert!(other.requests().is_empty());
    }

    #[test]
    fn rw12_p3r1_8_a_2xx_without_a_length_past_the_cap_is_an_error_not_cut() {
        // P3 1라운드 #8 — 길이도 chunked 도 없는 2xx 를 메모리로 읽을 때 16 MiB 를 넘으면 오류다.
        // 말없이 잘라 돌려주면 부른 쪽이 잘린 JSON 을 답으로 읽는다. 상한까지는 그대로 받는다
        let head = b"HTTP/1.1 200 OK\r\nContent-Type: application/json\r\n\r\n".to_vec();
        let answer = |n: usize| {
            let mut bytes = head.clone();
            bytes.resize(head.len() + n, b'a');
            io::Cursor::new(bytes)
        };
        let fits = read_response(&mut answer(MAX_BODY_BYTES), false, None).unwrap();
        assert_eq!(fits.body.len(), MAX_BODY_BYTES);
        let over = read_response(&mut answer(MAX_BODY_BYTES + 1), false, None);
        assert!(over.as_ref().is_err_and(|e| e.to_string() == "the answer is too large"), "{:?}", over.map(|r| r.body.len()));
        // 오류 답(4xx · 5xx)은 앞부분만 읽고 나머지는 버린다 — 그대로
        let mut bad = b"HTTP/1.1 500 X\r\n\r\n".to_vec();
        bad.resize(bad.len() + MAX_ERROR_BODY_BYTES + 10, b'e');
        assert_eq!(read_response(&mut io::Cursor::new(bad), false, None).unwrap().body.len(), MAX_ERROR_BODY_BYTES);
    }

    #[test]
    fn rw12_answers_by_length_by_eof_and_chunked() {
        let srv = start(|_, n| {
            Some(match n {
                0 => b"HTTP/1.1 200 OK\r\nContent-Length: 3\r\n\r\nabcdef".to_vec(),
                1 => b"HTTP/1.0 200 OK\r\n\r\nto the end".to_vec(),
                _ => b"HTTP/1.1 200 OK\r\nTransfer-Encoding: chunked\r\n\r\n3\r\nabc\r\n2;x=y\r\nde\r\n0\r\n\r\n".to_vec(),
            })
        });
        let base = Base::parse(&srv.url()).unwrap();
        assert_eq!(send(&base, post("/a", b""), None).unwrap().body, b"abc");
        assert_eq!(send(&base, post("/a", b""), None).unwrap().body, b"to the end");
        assert_eq!(send(&base, post("/a", b""), None).unwrap().body, b"abcde");
    }

    #[test]
    fn rw12_b_a_short_answer_is_an_error_and_a_sink_gets_the_body() {
        let srv = start(|_, n| {
            Some(match n {
                0 => b"HTTP/1.1 200 OK\r\nContent-Length: 10\r\n\r\nabc".to_vec(),
                _ => b"HTTP/1.1 200 OK\r\nContent-Length: 4\r\n\r\nwxyz".to_vec(),
            })
        });
        let base = Base::parse(&srv.url()).unwrap();
        assert!(send(&base, post("/a", b""), None).is_err());
        let mut out = Vec::new();
        let r = send(&base, post("/a", b""), Some(&mut out)).unwrap();
        assert_eq!((r.body.len(), r.body_len, out.as_slice()), (0, 4, &b"wxyz"[..]));
    }

    #[test]
    fn rw12_d_a_server_that_never_answers_times_out() {
        let srv = start(|_, _| None);
        let base = Base::parse(&srv.url()).unwrap();
        let mut req = post("/a", b"");
        req.timeout = Duration::from_millis(200);
        assert!(send(&base, req, None).is_err());
    }

    #[test]
    fn rw12_a_refused_connection_is_an_error() {
        let port = {
            let l = std::net::TcpListener::bind("127.0.0.1:0").unwrap();
            l.local_addr().unwrap().port()
        };
        let base = Base::parse(&format!("http://127.0.0.1:{port}")).unwrap();
        assert!(send(&base, post("/a", b""), None).is_err());
    }
}
