//! Live: requests over HTTP (http:// only: Mouseion's proxy), as Goose sends them. Written for completeness and never
//! run: it calls a model. The tools are stubs (`--no-tools` answers every call with one text). Headers are Goose's
//! (`agent-session-id`, the key, `accept: */*`, no User-Agent); the `GET <host>/v1/models` probe goes first, as Goose
//! sends it when the provider declares no context limit. `base_url` is the host without `/v1`, as the wrapper's
//! custom provider has it (Goose appends `v1/chat/completions`).

use crate::host::{Answer, Transport};
use fausth::value::Value;
use fausth::HostError;

pub struct LiveTransport {
    pub base_url: String,
    pub key: String,
    pub session_id: String,
}

/// `&`, `<`, `>` escaped, as the turn context writes the folder.
pub fn xml_escape(s: &str) -> String {
    s.replace('&', "&amp;").replace('<', "&lt;").replace('>', "&gt;")
}

/// The project hints Goose appends to its system prompt (AGENTS.md / .goosehints in the folder): not built for
/// live runs (Terminal-Bench's task folders have none); "".
pub fn hints(_cwd: &str) -> String {
    String::new()
}

impl LiveTransport {
    /// One exchange (mouseion-lib's `live::request`) with Goose's headers; a cut stream keeps what arrived.
    fn request(&self, method: &str, path: &str, body: Option<&str>) -> Result<Answer, HostError> {
        let url = format!("{}{path}", self.base_url.trim_end_matches('/'));
        let mut h = vec![("agent-session-id", self.session_id.clone()), ("authorization", format!("Bearer {}", self.key))];
        if body.is_some() {
            h.push(("content-type", "application/json".into()));
        }
        h.push(("accept", "*/*".into()));
        h.push(("host", String::new()));
        h.push(("connection", "close".into()));
        let a = mouseion_lib::live::request(method, &url, &h, body, None)?;
        Ok(Answer { status: Some(a.status), text: a.text, broken: a.broken })
    }

    /// `GET <host>/v1/models` (its answer only gives Goose a context limit when it lists one; KIT's doesn't).
    pub fn probe(&self) {
        let _ = self.request("GET", "/v1/models", None);
    }
}

impl Transport for LiveTransport {
    fn peek(&self) -> Option<&Value> {
        None
    }

    fn send(&mut self, _what: &str, body: &str) -> Result<Answer, HostError> {
        self.request("POST", "/v1/chat/completions", Some(body))
    }

    fn output(&mut self, _call_id: &str) -> Option<String> {
        None
    }

    fn compacts_next(&self) -> Option<bool> {
        None
    }

    fn continues(&self) -> Option<bool> {
        None
    }
}
