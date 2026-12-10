//! Live: requests over HTTP (http:// only: Mouseion's proxy), as Codex sends them (mouseion-lib's `live`). Written for
//! completeness and never run: it calls a model. The tools are stubs (`--no-tools` answers every call with one text).

use crate::host::{Answer, Transport};
use fausth::value::Value;
use fausth::HostError;

pub struct LiveTransport {
    pub base_url: String,
    pub key: String,
    pub headers: Vec<(String, String)>,
}

impl Transport for LiveTransport {
    fn peek(&self) -> Option<&Value> {
        None
    }

    fn send(&mut self, body: &str, _label: &str) -> Result<Answer, HostError> {
        let url = format!("{}/responses", self.base_url.trim_end_matches('/'));
        let mut h = vec![
            ("Host", String::new()),
            ("Authorization", format!("Bearer {}", self.key)),
            ("Content-Type", "application/json".into()),
            ("Accept", "text/event-stream".into()),
            ("Content-Length", String::new()),
            ("Connection", "close".into()),
        ];
        h.extend(self.headers.iter().map(|(k, v)| (k.as_str(), v.clone())));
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
