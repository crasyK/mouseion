//! Live: requests over HTTP (http:// only: Mouseion's proxy), with Prime Agent's headers (lowercase, no User-Agent,
//! a fresh 32-hex request id twice and the session id, in a random order per request; the refine calls only the
//! session id). Written for completeness and never run: it calls a model. The tools are stubs (`--no-tools` answers
//! every call with one text); no kernel, so no harness messages.

use crate::host::{Answer, Transport};
use crate::wire::Kind;
use fausth::value::Value;
use fausth::HostError;

pub struct LiveTransport {
    pub base_url: String,
    pub key: String,
    pub session_id: String,
}

impl Transport for LiveTransport {
    fn next_turn(&self) -> Option<Value> {
        None
    }

    fn send(&mut self, kind: Kind, body: &str) -> Result<Answer, HostError> {
        let url = format!("{}/chat/completions", self.base_url.trim_end_matches('/'));
        let mut ids = vec![("x-pi-session-id".to_owned(), self.session_id.clone())];
        if kind.header_names().contains(&"idempotency-key") {
            let id = uuid::Uuid::new_v4().simple().to_string();
            ids.push(("idempotency-key".into(), id.clone()));
            ids.push(("x-acp-model-request-id".into(), id));
            // a HashMap's order: different per request
            let r = uuid::Uuid::new_v4().as_bytes()[0] as usize;
            ids.swap(0, r % 3);
            ids.swap(1, 1 + (r / 3) % 2);
        }
        // Prime sends `accept-encoding: gzip`; this std-only client can't inflate, so it asks for identity
        let mut h = vec![("authorization", format!("Bearer {}", self.key))];
        h.extend(ids.iter().map(|(k, v)| (k.as_str(), v.clone())));
        h.push(("content-type", "application/json".into()));
        h.push(("accept", "*/*".into()));
        h.push(("accept-encoding", "identity".into()));
        let a = mouseion_lib::live::request("POST", &url, &h, Some(body), None)?;
        if a.broken {
            return Err(HostError::Infra("read: the stream broke off".into()));
        }
        Ok(Answer { status: a.status, text: a.text })
    }

    fn output(&mut self, _call_id: &str) -> Option<String> {
        None
    }
}
