//! Replay: the rebuild answers from a recording of the original Codex (Mouseion's recording proxy, or
//! checks/capture.py, which runs the shipped binary offline through a test instance of the same proxy), and every
//! request it builds is compared with the one Codex sent: JSON first (members compared by name), then byte for byte
//! (mouseion-lib's `Tally`).

use crate::host::{Answer, Transport};
use fausth::value::{parse_json, Value};
use fausth::HostError;
use mouseion_lib::compare::Tally;
use mouseion_lib::recording::{self, Line};
use mouseion_lib::replay::{function_output, result_text};

pub struct ReplayTransport {
    pub reqs: Vec<Line>,
    pub other: Vec<String>,
    pub pos: usize,
    pub tally: Tally,
}

impl ReplayTransport {
    pub fn read(text: &str) -> Result<Self, String> {
        let (mut reqs, mut other) = (Vec::new(), Vec::new());
        for e in recording::read(text)? {
            if e.is("POST", "/v1/responses") {
                if e.body.is_null() {
                    return Err("a recorded body isn't JSON".into());
                }
                reqs.push(e);
            } else {
                other.push(e.summary());
            }
        }
        Ok(ReplayTransport { reqs, other, pos: 0, tally: Tally::new("Codex") })
    }
}

impl Transport for ReplayTransport {
    fn peek(&self) -> Option<&Value> {
        self.reqs.get(self.pos).map(|r| &r.body)
    }

    fn send(&mut self, body: &str, label: &str) -> Result<Answer, HostError> {
        let Some(rec) = self.reqs.get(self.pos) else {
            return Err(HostError::End(format!(
                "the copy sends a {label} request, but Codex sent only {} (its run ends here)",
                self.reqs.len()
            )));
        };
        let status = if rec.status != 200 { format!(" [HTTP {}]", rec.status) } else { String::new() };
        let tag = format!("{label} {} (seq {}){status}", self.pos + 1, rec.seq);
        let mine = parse_json(body).unwrap_or(Value::Null);
        self.tally.compare(&tag, &mine, body, &rec.body, &rec.raw);
        let ans = Answer { status: rec.status, text: rec.resp.clone() };
        self.pos += 1;
        Ok(ans)
    }

    fn output(&mut self, call_id: &str) -> Option<String> {
        let later = &self.reqs[self.pos.min(self.reqs.len())..];
        later.iter().find_map(|r| function_output(&r.body, call_id)).map(result_text)
    }
}
