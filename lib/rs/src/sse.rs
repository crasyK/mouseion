//! Server-sent events split as the recording proxy splits them (proxy/recorder.py SSEStats): events end at a blank
//! line, lines at \r\n, \n or \r only, an event's `data:` lines joined by \n with the space after the colon dropped.
//! The twin of lib/py/mouseion_lib/sse.py.

use fausth::value::{parse_json, Value};

pub struct Event {
    pub name: String,
    pub data: String,
}

fn blocks(text: &str) -> Vec<&str> {
    let b = text.as_bytes();
    let (mut out, mut start, mut i) = (Vec::new(), 0, 0);
    while i < b.len() {
        // a blank line: \n\n, \n\r\n, \r\n\n or \r\n\r\n
        let nl = |j: usize| -> Option<usize> {
            if b.get(j) == Some(&b'\n') {
                Some(j + 1)
            } else if b.get(j) == Some(&b'\r') && b.get(j + 1) == Some(&b'\n') {
                Some(j + 2)
            } else {
                None
            }
        };
        if let Some(j) = nl(i) {
            if let Some(k) = nl(j) {
                out.push(&text[start..i]);
                start = k;
                i = k;
                continue;
            }
        }
        i += 1;
    }
    out.push(&text[start..]);
    out
}

/// Every event with data, in order (a last event without its blank line included).
pub fn events(text: &str) -> Vec<Event> {
    let mut out = Vec::new();
    for block in blocks(text) {
        let mut name = String::new();
        let mut data: Vec<&str> = Vec::new();
        for line in block.split("\r\n").flat_map(|l| l.split('\n')).flat_map(|l| l.split('\r')) {
            if let Some(d) = line.strip_prefix("data:") {
                data.push(d.trim_start_matches(' '));
            } else if let Some(n) = line.strip_prefix("event:") {
                name = n.trim().to_owned();
            }
        }
        if !data.is_empty() {
            out.push(Event { name, data: data.join("\n") });
        }
    }
    out
}

/// The events' JSON objects (data that isn't a JSON object skipped) and whether `[DONE]` came.
pub fn objects(text: &str) -> (Vec<Value>, bool) {
    let mut out = Vec::new();
    let mut done = false;
    for e in events(text) {
        if e.data.trim() == "[DONE]" {
            done = true;
            continue;
        }
        if let Ok(v @ Value::Object(_)) = parse_json(&e.data) {
            out.push(v);
        }
    }
    (out, done)
}
