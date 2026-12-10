//! Replay: the rebuild answers from a recording of the original Goose (Mouseion's recording proxy, or
//! checks/capture.py, which runs the shipped binary offline through a test instance of the same proxy), and every
//! request it builds is compared with the one Goose sent: JSON first (members compared by name), then byte for byte.
//!
//! Goose's requests are taken in recorded order: its `GET /v1/models` probe (sent once at start when the provider
//! declares no context limit; checked, not built from the engine), then every `POST /v1/chat/completions`, main
//! requests and compaction requests alike.

use crate::host::{Answer, Transport};
use fausth::value::{parse_json, Value};
use fausth::HostError;
use mouseion_lib::chat::tool_result;
use mouseion_lib::recording;
use mouseion_lib::replay::{status, Streams};

pub const COMPACTION_START: &str = "This conversation is being compacted to free up context.";

/// Goose's requests walk one recorded stream (mouseion-lib's `Streams`, kind `post`): main and compaction requests
/// alike, results from the first later request.
pub struct ReplayTransport {
    pub st: Streams,
    /// `GET /v1/models` before the first model request.
    pub probes: Vec<f64>,
    /// Model requests recorded, and the compaction requests among them.
    pub posts: usize,
    pub compactions: usize,
}

fn is_compaction(req: &Value) -> bool {
    req.get("messages")
        .and_then(Value::as_array)
        .and_then(|m| m.last())
        .and_then(|m| m.get_str("content"))
        .is_some_and(|t| t.contains(COMPACTION_START))
}

impl ReplayTransport {
    pub fn read(text: &str) -> Result<Self, String> {
        let mut t = ReplayTransport { st: Streams::new("Goose"), probes: Vec::new(), posts: 0, compactions: 0 };
        for e in recording::read(text)? {
            if e.is("POST", "/v1/chat/completions") {
                if e.body.is_null() {
                    return Err("a recorded body isn't JSON".into());
                }
                t.posts += 1;
                t.compactions += is_compaction(&e.body) as usize;
                t.st.add("post", e, true);
            } else if e.method == "GET" && e.path == "/v1/models" && t.posts == 0 {
                t.probes.push(e.seq);
            } else {
                t.st.other.push(e.summary());
            }
        }
        Ok(t)
    }

    /// Goose's first main request (not a compaction).
    pub fn first(&self) -> Option<Value> {
        let first = self.st.carriers().iter().map(|(_, r)| r).find(|r| !is_compaction(r))?;
        Some(first.clone())
    }
}

impl Transport for ReplayTransport {
    fn peek(&self) -> Option<&Value> {
        self.st.peek("post").map(|r| &r.body)
    }

    fn send(&mut self, what: &str, body: &str) -> Result<Answer, HostError> {
        let rec = self.st.take("post", what, true)?;
        let kind = if is_compaction(&rec.body) { "compaction" } else { "main" };
        let tag = format!("{what} (seq {}, Goose's {kind})", rec.seq);
        let broken = rec.line.get("error").is_some_and(|x| !matches!(x, Value::Null));
        let note = match status(&rec) {
            Some(200) if !broken => String::new(),
            Some(200) => " [the answer broke off upstream; Goose saw its stream end]".into(),
            Some(s) => format!(" [HTTP {s}]"),
            None => " [no answer: Goose hung up first]".into(),
        };
        let mine = parse_json(body).unwrap_or(Value::Null);
        self.st.tally.compare(&format!("{tag}{note}"), &mine, body, &rec.body, &rec.raw);
        Ok(Answer { status: status(&rec), text: rec.resp, broken: false })
    }

    fn output(&mut self, call_id: &str) -> Option<String> {
        self.st.result(|r| tool_result(r, call_id))
    }

    fn compacts_next(&self) -> Option<bool> {
        Some(self.st.peek("post").is_some_and(|r| is_compaction(&r.body)))
    }

    fn continues(&self) -> Option<bool> {
        Some(self.st.left() > 0)
    }
}
