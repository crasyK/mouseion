//! The copy's live mode: one HTTP/1.1 exchange over a plain TCP connection (http:// only: Mouseion's proxy), the
//! headers in the order the entry gives them. Written in every entry and run in almost none (Mouseion never runs a
//! harness against a real endpoint in its checks); the head's names, order and values stay the entry's wire. Retries
//! stay in the entries' hosts (replay walks them too). The twin of lib/py/mouseion_lib/live.py's `post`.

use fausth::HostError;
use std::io::{BufRead, BufReader, Read, Write};
use std::net::TcpStream;
use std::time::Instant;

/// The status of a request that got no answer at all.
pub const NO_ANSWER: u16 = 0;

/// What came back: the status (`NO_ANSWER` when the deadline passed before an answer started), the body (a chunked one
/// joined), and whether a chunked body broke off (what arrived is kept).
#[derive(Debug, Default, Clone, PartialEq)]
pub struct Answer {
    pub status: u16,
    pub text: String,
    pub broken: bool,
}

impl Answer {
    /// The status as the entries' answers keep it: `None` when there was no answer.
    pub fn status(&self) -> Option<u16> {
        (self.status != NO_ANSWER).then_some(self.status)
    }
}

fn infra(what: &str) -> impl Fn(std::io::Error) -> HostError + '_ {
    move |e| HostError::Infra(format!("{what}: {e}"))
}

/// `http://host:port/path` → (`host:port`, `/path`).
pub fn split(url: &str) -> Result<(String, String), HostError> {
    let rest = url.strip_prefix("http://").ok_or_else(|| HostError::Infra("live supports http:// only".into()))?;
    Ok(rest.split_once('/').map(|(h, p)| (h.to_owned(), format!("/{p}"))).unwrap_or((rest.to_owned(), "/".into())))
}

/// One request: `method url`, the headers in this order (a `host` or `content-length` header given with an empty
/// value is filled in its place), then `host`, `content-length` (with a body) and `connection: close` where the entry
/// gave none. A `deadline` gives up a request whose answer hasn't started by then (`NO_ANSWER`).
pub fn request(
    method: &str,
    url: &str,
    headers: &[(&str, String)],
    body: Option<&str>,
    deadline: Option<Instant>,
) -> Result<Answer, HostError> {
    let (hostport, path) = split(url)?;
    let mut head = format!("{method} {path} HTTP/1.1\r\n");
    let has = |n: &str| headers.iter().any(|(k, _)| k.eq_ignore_ascii_case(n));
    for (k, v) in headers {
        let v = match () {
            _ if v.is_empty() && k.eq_ignore_ascii_case("host") => hostport.clone(),
            _ if v.is_empty() && k.eq_ignore_ascii_case("content-length") => body.unwrap_or("").len().to_string(),
            _ => v.clone(),
        };
        head.push_str(&format!("{k}: {v}\r\n"));
    }
    if !has("host") {
        head.push_str(&format!("host: {hostport}\r\n"));
    }
    if body.is_some() && !has("content-length") {
        head.push_str(&format!("content-length: {}\r\n", body.unwrap_or("").len()));
    }
    if !has("connection") {
        head.push_str("connection: close\r\n");
    }
    head.push_str("\r\n");
    exchange(&hostport, &head, body.unwrap_or(""), deadline)
}

/// Send a whole head and body to `hostport` and read the answer (status line, headers, a chunked or plain body).
pub fn exchange(hostport: &str, head: &str, body: &str, deadline: Option<Instant>) -> Result<Answer, HostError> {
    let left = || deadline.map(|d| d.saturating_duration_since(Instant::now()));
    if left().is_some_and(|l| l.is_zero()) {
        return Ok(Answer::default());
    }
    let mut conn = TcpStream::connect(hostport).map_err(infra("connect"))?;
    conn.write_all(head.as_bytes()).and_then(|_| conn.write_all(body.as_bytes())).map_err(infra("send"))?;
    if left().is_some_and(|l| l.is_zero()) {
        return Ok(Answer::default());
    }
    conn.set_read_timeout(left()).map_err(infra("timeout"))?;
    let mut r = BufReader::new(conn);
    let mut line = String::new();
    match r.read_line(&mut line) {
        Ok(_) => {}
        Err(e) if matches!(e.kind(), std::io::ErrorKind::WouldBlock | std::io::ErrorKind::TimedOut) => {
            return Ok(Answer::default());
        }
        Err(e) => return Err(infra("read")(e)),
    }
    r.get_ref().set_read_timeout(None).map_err(infra("timeout"))?;
    let status: u16 = line.split(' ').nth(1).and_then(|x| x.parse().ok()).unwrap_or(0);
    let mut chunked = false;
    loop {
        line.clear();
        r.read_line(&mut line).map_err(infra("read"))?;
        if line == "\r\n" || line.is_empty() {
            break;
        }
        let l = line.to_ascii_lowercase();
        if l.starts_with("transfer-encoding:") && l.contains("chunked") {
            chunked = true;
        }
    }
    let mut raw = Vec::new();
    let mut broken = false;
    if chunked {
        loop {
            line.clear();
            if r.read_line(&mut line).is_err() {
                broken = true;
                break;
            }
            let n = usize::from_str_radix(line.trim(), 16).unwrap_or(0);
            if n == 0 {
                break;
            }
            let mut buf = vec![0; n + 2];
            if r.read_exact(&mut buf).is_err() {
                broken = true;
                break;
            }
            raw.extend_from_slice(&buf[..n]);
        }
    } else {
        broken = r.read_to_end(&mut raw).is_err();
    }
    Ok(Answer { status, text: String::from_utf8_lossy(&raw).into_owned(), broken })
}

/// The stub text a live run's tools answer with (`--no-tools`: tools are off; otherwise: they are stubs).
pub fn tool_stub(no_tools: bool) -> String {
    if no_tools { "Tools are disabled in this smoke test." } else { "This rebuild's tools are stubs; nothing ran." }.into()
}
