//! A recording: the lines Mouseion's proxy (`proxy/recorder.py`) writes for one trial, one JSON object per request
//! (seq, method, url_path or older `path`, status, req_text, req_headers, resp_text, ts, latency_s, error,
//! client_disconnected). The twin of lib/py/mouseion_lib/recording.py.

use fausth::value::{canon, parse_json, Value};

/// One recorded request.
#[derive(Clone)]
pub struct Line {
    pub seq: f64,
    pub method: String,
    pub path: String,
    pub status: u16,
    /// the request body as sent ("" when none)
    pub raw: String,
    /// the body parsed (`Null` when there is none or it isn't JSON)
    pub body: Value,
    pub resp: String,
    /// the whole line
    pub line: Value,
}

/// The request's path at the endpoint (`/v1/chat/completions`), for old and new proxy lines alike.
pub fn url_path(e: &Value) -> String {
    if let Some(p) = e.get_str("url_path").filter(|p| !p.is_empty()) {
        return p.to_owned();
    }
    let p = e.get_str("path").unwrap_or("");
    if e.get_str("answered_by") == Some("proxy") {
        p.to_owned()
    } else {
        format!("/v1{p}")
    }
}

/// Every line of a recording, in order.
pub fn read(text: &str) -> Result<Vec<Line>, String> {
    let mut out = Vec::new();
    for l in text.lines().filter(|l| !l.trim().is_empty()) {
        let e = parse_json(l).map_err(|e| format!("a recording line isn't JSON: {}", e.0))?;
        let raw = e.get_str("req_text").unwrap_or("").to_owned();
        out.push(Line {
            seq: e.get("seq").and_then(Value::as_f64).unwrap_or(0.0),
            method: e.get_str("method").unwrap_or("").to_owned(),
            path: url_path(&e),
            status: e.get("status").and_then(Value::as_f64).unwrap_or(0.0) as u16,
            body: if raw.is_empty() { Value::Null } else { parse_json(&raw).unwrap_or(Value::Null) },
            raw,
            resp: e.get_str("resp_text").unwrap_or("").to_owned(),
            line: e,
        });
    }
    Ok(out)
}

impl Line {
    /// Whether the client got a whole answer with status 200 (no error, no hang-up).
    pub fn answered(&self) -> bool {
        !self.line.get("error").is_some_and(Value::truthy)
            && !self.line.get("client_disconnected").is_some_and(Value::truthy)
            && self.status == 200
    }

    /// The line as a report names a request it doesn't compare: `seq <n> <method> <path> (HTTP <status>)`.
    pub fn summary(&self) -> String {
        let field = |k: &str| self.line.get(k).map(canon).unwrap_or_default();
        format!("seq {} {} {} (HTTP {})", field("seq"), self.method, self.path, field("status"))
    }

    /// A request of this kind that carries a body.
    pub fn is(&self, method: &str, path: &str) -> bool {
        self.method == method && self.path == path && !self.raw.is_empty()
    }
}

/// Every recorded request as (method, path, body text): what a wire comparison checks.
pub fn sequence(lines: &[Line]) -> Vec<(String, String, String)> {
    lines.iter().map(|e| (e.method.clone(), e.path.clone(), e.raw.clone())).collect()
}
