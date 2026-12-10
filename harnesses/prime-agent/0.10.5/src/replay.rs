//! Replay: the rebuild answers from a recording of the original Prime Agent (Mouseion's proxy, or checks/capture.py,
//! which runs the shipped binary offline through a test instance of the same proxy), and every request it builds is
//! compared with the one Prime sent: JSON first (members compared by name), then byte for byte; and the request's
//! headers as a set (Prime's three id headers come in a different order in almost every request).

use crate::host::{Answer, Transport};
use crate::wire::{check_headers, Kind};
use fausth::value::{canon, parse_json, Value};
use fausth::HostError;
use mouseion_lib::chat::tool_result;
use mouseion_lib::compare::Tally;
use mouseion_lib::recording;
use mouseion_lib::replay as rp;
use std::collections::HashMap;

pub struct Rec {
    pub seq: f64,
    pub status: u16,
    pub raw: String,
    pub req: Value,
    pub resp: String,
    pub kind: Kind,
    pub headers: Vec<(String, String)>,
    pub note: Option<String>,
}

pub struct ReplayTransport {
    pub reqs: Vec<Rec>,
    pub used: Vec<bool>,
    pub other: Vec<String>,
    pub session_id: String,
    /// The comparisons; a request identical only as JSON, or whose headers differ, counts as a problem too.
    pub tally: Tally,
    pub sent: usize,
    pub out_of_order: usize,
    ids: HashMap<String, String>,
    /// From the recorded refine requests' conversations: call ordinal → Prime's error flag.
    flags: HashMap<usize, bool>,
}

impl ReplayTransport {
    pub fn read(text: &str) -> Result<Self, String> {
        let mut reqs = Vec::new();
        let mut other = Vec::new();
        for e in recording::read(text)? {
            if !e.is("POST", "/v1/chat/completions") {
                other.push(e.summary());
                continue;
            }
            if e.body.is_null() {
                return Err("a recorded body isn't JSON".into());
            }
            let headers = rp::headers(&e);
            let note = if e.line.get("client_disconnected").is_some() || e.line.get("error").is_some() {
                Some(format!(
                    "seq {} broke off: {}",
                    e.line.get("seq").map(canon).unwrap_or_default(),
                    e.line.get_str("error").unwrap_or("client disconnected")
                ))
            } else {
                None
            };
            reqs.push(Rec {
                seq: e.seq,
                status: e.status,
                kind: Kind::of(&e.body),
                raw: e.raw,
                req: e.body,
                resp: e.resp,
                headers,
                note,
            })
        }
        let sid = |r: &Rec| r.headers.iter().find(|(k, _)| k == "x-pi-session-id").map(|(_, v)| v.clone());
        let session_id = reqs.iter().find(|r| r.kind == Kind::Turn).and_then(sid).unwrap_or_default();
        // a subagent (`rlm.spawn`) is a child session with its own id and requests: not rebuilt, reported
        let (reqs, children): (Vec<Rec>, Vec<Rec>) =
            reqs.into_iter().partition(|r| sid(r).is_none_or(|s| s == session_id));
        for c in children {
            other.push(format!("seq {} POST /v1/chat/completions of a child session {} (a subagent: not rebuilt)", c.seq, sid(&c).unwrap_or_default()));
        }
        let mut flags = HashMap::new();
        for r in reqs.iter().filter(|r| matches!(r.kind, Kind::Review | Kind::Refine)) {
            let user = r
                .req
                .get("messages")
                .and_then(Value::as_array)
                .and_then(|m| m.get(1))
                .and_then(|m| m.get_str("content"))
                .unwrap_or("");
            let mut rest = user;
            while let Some(i) = rest.find("\n\n[Tool result (") {
                rest = &rest[i + 16..];
                let Some(end) = rest.find("]: ") else { break };
                let label = &rest[..end];
                if let Some(h) = label.rfind(") #") {
                    if let Ok(n) = label[h + 3..].parse::<usize>() {
                        flags.insert(n, label[..h].ends_with(", error"));
                    }
                }
            }
        }
        let used = vec![false; reqs.len()];
        Ok(ReplayTransport {
            reqs,
            used,
            other,
            session_id,
            tally: Tally::new("Prime"),
            sent: 0,
            out_of_order: 0,
            ids: HashMap::new(),
            flags,
        })
    }

    pub fn first_turn(&self) -> Option<&Rec> {
        self.reqs.iter().find(|r| r.kind == Kind::Turn)
    }

    pub fn unused(&self) -> Vec<&Rec> {
        self.reqs.iter().zip(&self.used).filter(|(_, u)| !**u).map(|(r, _)| r).collect()
    }

    /// The recorded request the copy's next `kind` request is compared with: the first one not yet used, or, for the
    /// two summary requests Prime sends at once (their order on the wire is a race), the first unused one of that kind
    /// among the next two.
    fn pick(&self, kind: Kind) -> Option<usize> {
        let first = self.used.iter().position(|u| !u)?;
        if self.reqs[first].kind == kind {
            return Some(first);
        }
        if matches!(kind, Kind::SummaryHistory | Kind::SummaryPrefix) {
            if let Some(i) = (first + 1..self.reqs.len().min(first + 2))
                .find(|&i| !self.used[i] && self.reqs[i].kind == kind && matches!(self.reqs[first].kind, Kind::SummaryHistory | Kind::SummaryPrefix))
            {
                return Some(i);
            }
        }
        Some(first)
    }
}

impl Transport for ReplayTransport {
    fn send(&mut self, kind: Kind, body: &str) -> Result<Answer, HostError> {
        self.sent += 1;
        let Some(i) = self.pick(kind) else {
            return Err(HostError::End(format!(
                "the copy sends a {} request, but Prime sent only {} (its run ends here)",
                kind.label(),
                self.reqs.len()
            )));
        };
        if self.used[..i].iter().any(|u| !u) {
            self.out_of_order += 1;
        }
        self.used[i] = true;
        let rec = &self.reqs[i];
        let tag = format!("{} {} (seq {})", kind.label(), self.tally.compared + 1, rec.seq);
        let status = if rec.status != 200 { format!(" [HTTP {}]", rec.status) } else { String::new() };
        let mine = parse_json(body).unwrap_or(Value::Null);
        let same_json = self.tally.compare(&format!("{tag}{status}"), &mine, body, &rec.req, &rec.raw);
        let mut lines = Vec::new();
        if rec.kind != kind {
            lines.push(format!("  the recorded request is a {} request", rec.kind.label()));
        }
        if !rec.headers.is_empty() {
            let mut problems = check_headers(&rec.headers, kind, &self.session_id);
            if let Some(id) = rec.headers.iter().find(|(k, _)| k == "idempotency-key").map(|(_, v)| v.clone()) {
                match self.ids.get(&id) {
                    Some(b) if *b != rec.raw => problems.push(format!("idempotency-key {id} reused for another body")),
                    _ => {
                        self.ids.insert(id, rec.raw.clone());
                    }
                }
            }
            lines.extend(problems.into_iter().map(|p| format!("  header: {p}")));
        }
        // Prime's request counts only when it is the same bytes with Prime's headers (identical JSON alone doesn't)
        let same_bytes = body == rec.raw;
        if lines.is_empty() && same_bytes {
            if let Some(l) = self.tally.lines.last_mut() {
                l.push_str(", headers as Prime's");
            }
        } else if same_json {
            self.tally.problems += 1;
        }
        self.tally.lines.extend(lines);
        if let Some(n) = &rec.note {
            self.tally.lines.push(format!("  note: {n}"));
        }
        Ok(Answer { status: rec.status, text: rec.resp.clone() })
    }

    fn output(&mut self, call_id: &str) -> Option<String> {
        let next = self.reqs.iter().zip(&self.used).filter(|(r, u)| !**u && r.kind == Kind::Turn);
        next.filter_map(|(r, _)| tool_result(&r.req, call_id)).next().map(rp::result_text)
    }

    fn next_turn(&self) -> Option<Value> {
        self.reqs.iter().zip(&self.used).find(|(r, u)| !**u && r.kind == Kind::Turn).map(|(r, _)| r.req.clone())
    }

    fn error_flag(&self, index: usize) -> Option<bool> {
        self.flags.get(&index).copied()
    }
}
