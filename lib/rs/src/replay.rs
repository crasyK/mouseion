//! The replay host's shared part for entries whose original sends several kinds of request (main, title, summary,
//! reminder …): each kind walks its own recorded stream in recorded order, a tool's result comes from the first later
//! request that carries it, and a recorded request of a kind the copy doesn't build ends the copy there ("as far as
//! recorded"). The Rust counterpart of Python's and TypeScript's `replay.Stream`, which walk one stream; resends stay
//! in the Rust entries' hosts (their retry loops ask for the next recorded request of the kind and give the engine
//! the abandoned ones as `attempts`: `harness::with_attempts`).

use crate::compare::Tally;
use crate::json::write;
use crate::recording::Line;
use fausth::value::{parse_json, Value};
use fausth::HostError;
use std::collections::VecDeque;

/// A recorded request's status as the hosts keep it: `None` when the proxy logged none (the client hung up first).
pub fn status(line: &Line) -> Option<u16> {
    (line.status != 0).then_some(line.status)
}

/// A tool result as the engine gets it: a string as it is, anything else as compact JSON.
pub fn result_text(v: &Value) -> String {
    match v {
        Value::String(t) => t.clone(),
        other => write(other),
    }
}

pub struct Streams {
    /// The original's name in report lines and end texts ("Grok", "Muse" …).
    pub who: String,
    queues: Vec<(String, VecDeque<Line>)>,
    /// Requests that may carry tool results, with their seq, in recorded order.
    carriers: Vec<(f64, Value)>,
    /// The seq of the last main request taken: results come from requests after it.
    pub last_main: f64,
    /// Recorded requests of kinds not built: (seq, what); the copy ends at the first one before its next main request.
    stops: Vec<(f64, String)>,
    /// Where the copy ended at a stop.
    pub stopped: Option<(f64, String)>,
    /// Recorded requests that aren't model requests (their `Line::summary`).
    pub other: Vec<String>,
    pub tally: Tally,
    /// The earliest `ts` of a request added.
    pub first_ts: Option<f64>,
}

impl Streams {
    pub fn new(who: &str) -> Self {
        Streams {
            who: who.into(),
            queues: Vec::new(),
            carriers: Vec::new(),
            last_main: f64::NEG_INFINITY,
            stops: Vec::new(),
            stopped: None,
            other: Vec::new(),
            tally: Tally::new(who),
            first_ts: None,
        }
    }

    fn seen(&mut self, line: &Line) {
        let ts = line.line.get("ts").and_then(Value::as_f64).unwrap_or(0.0);
        self.first_ts = Some(self.first_ts.map_or(ts, |f| f.min(ts)));
    }

    /// A recorded request of this kind; `carries`: its body may carry tool results.
    pub fn add(&mut self, kind: &str, line: Line, carries: bool) {
        self.seen(&line);
        if carries {
            self.carriers.push((line.seq, line.body.clone()));
        }
        match self.queues.iter_mut().find(|(k, _)| k == kind) {
            Some((_, q)) => q.push_back(line),
            None => self.queues.push((kind.into(), VecDeque::from([line]))),
        }
    }

    /// A recorded request of a kind not built (`what` names it in the end text); `carries` as in `add`.
    pub fn stop(&mut self, what: &str, line: &Line, carries: bool) {
        self.seen(line);
        if carries {
            self.carriers.push((line.seq, line.body.clone()));
        }
        self.stops.push((line.seq, what.into()));
    }

    /// The next recorded request of this kind (none left: `None`).
    pub fn next(&mut self, kind: &str) -> Option<Line> {
        self.queues.iter_mut().find(|(k, _)| k == kind)?.1.pop_front()
    }

    /// The next recorded request of this kind without taking it.
    pub fn peek(&self, kind: &str) -> Option<&Line> {
        self.queues.iter().find(|(k, _)| k == kind)?.1.front()
    }

    /// Recorded requests of this kind not taken yet.
    pub fn left_of(&self, kind: &str) -> usize {
        self.queues.iter().find(|(k, _)| k == kind).map_or(0, |(_, q)| q.len())
    }

    /// Recorded requests not taken yet, of every kind.
    pub fn left(&self) -> usize {
        self.queues.iter().map(|(_, q)| q.len()).sum()
    }

    /// The stop between the last main request and the next one of `main`, if any (it becomes `stopped`).
    pub fn stop_before(&mut self, main: &str) -> Option<(f64, String)> {
        let next = self.peek(main).map_or(f64::INFINITY, |r| r.seq);
        let last = self.last_main;
        let hit = self.stops.iter().find(|(c, _)| *c > last && *c < next).cloned();
        if hit.is_some() {
            self.stopped = hit.clone();
        }
        hit
    }

    /// The next recorded request of `kind` for the copy's request of that name (`main`: the kind is the main loop's;
    /// results then come from requests after it), or the end where the original sent none.
    pub fn take(&mut self, kind: &str, name: &str, main: bool) -> Result<Line, HostError> {
        let Some(rec) = self.next(kind) else {
            return Err(HostError::End(format!(
                "the copy sends a {name} request {} didn't send (its run ends here)",
                self.who
            )));
        };
        if main {
            self.last_main = rec.seq;
        }
        Ok(rec)
    }

    /// Compare the copy's request (`body` as sent) with a recorded one, labelled `<label> (seq <n>)<note>`, the note
    /// naming a status other than 200 (`no_answer` when there was none). Returns whether the JSON was identical.
    pub fn compare(&mut self, label: &str, rec: &Line, body: &str, no_answer: &str) -> bool {
        let note = match status(rec) {
            Some(200) => String::new(),
            Some(s) => format!(" [HTTP {s}]"),
            None => format!(" [{no_answer}]"),
        };
        let mine = parse_json(body).unwrap_or(Value::Null);
        self.tally.compare(&format!("{label} (seq {}){note}", rec.seq), &mine, body, &rec.body, &rec.raw)
    }

    /// The first request after the last main one whose `find` gives a result for this call.
    pub fn carrier<'a>(&'a self, find: impl Fn(&'a Value) -> Option<&'a Value>) -> Option<(&'a Value, &'a Value)> {
        self.carriers.iter().filter(|(seq, _)| *seq > self.last_main).find_map(|(_, r)| find(r).map(|x| (r, x)))
    }

    /// The tool result `find` reads from the first later request that carries one, as text.
    pub fn result<'a>(&'a self, find: impl Fn(&'a Value) -> Option<&'a Value>) -> Option<String> {
        self.carrier(find).map(|(_, x)| result_text(x))
    }

    /// Every request that may carry results, in recorded order.
    pub fn carriers(&self) -> &[(f64, Value)] {
        &self.carriers
    }
}

/// A Responses API request's `function_call_output` for this call id.
pub fn function_output<'a>(body: &'a Value, call_id: &str) -> Option<&'a Value> {
    body.get("input")?.as_array()?.iter().find_map(|it| {
        (it.get_str("type") == Some("function_call_output") && it.get_str("call_id") == Some(call_id))
            .then(|| it.get("output").unwrap_or(&Value::Null))
    })
}

/// A recorded request's header by name (any case).
pub fn header<'a>(line: &'a Line, name: &str) -> Option<&'a str> {
    line.line
        .get("req_headers")?
        .as_object()?
        .iter()
        .find(|(n, _)| n.eq_ignore_ascii_case(name))
        .and_then(|(_, v)| v.as_str())
}

/// A recorded request's headers, names lowercased, in recorded order.
pub fn headers(line: &Line) -> Vec<(String, String)> {
    match line.line.get("req_headers") {
        Some(Value::Object(m)) => {
            m.iter().map(|(k, v)| (k.to_ascii_lowercase(), v.as_str().unwrap_or("").to_owned())).collect()
        }
        _ => Vec::new(),
    }
}
