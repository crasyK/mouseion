//! Chat Completions: the streamed answer accumulated, the tool results a recorded request carries. Quirks stay
//! options or stay in the entry. The twin of lib/py/mouseion_lib/chat.py.

use crate::sse::objects;
use fausth::value::Value;

pub const REASONING_FIELDS: [&str; 3] = ["reasoning_content", "reasoning", "reasoning_text"];

#[derive(Clone, Default, Debug, PartialEq)]
pub struct Call {
    pub index: usize,
    pub id: String,
    pub name: String,
    /// the argument text as streamed, joined
    pub arguments: String,
}

#[derive(Default)]
pub struct Reply {
    pub text: String,
    pub reasoning: String,
    /// the field reasoning first came in
    pub reasoning_field: Option<String>,
    pub calls: Vec<Call>,
    /// the last finish_reason
    pub finish: Option<String>,
    /// the last usage object
    pub usage: Option<Value>,
    pub model: Option<String>,
    pub id: Option<String>,
    pub done: bool,
    pub chunks: usize,
}

/// Chunks to a reply: content joined, reasoning from the first of `fields` a delta carries (non-empty), calls by
/// `index` (id and name from the first delta that has them, arguments joined), the last finish reason and usage.
pub fn accumulate(chunks: &[Value], fields: &[&str]) -> Reply {
    let mut out = Reply::default();
    let mut slots: Vec<Call> = Vec::new();
    for chunk in chunks {
        out.chunks += 1;
        if out.model.is_none() {
            out.model = chunk.get_str("model").map(str::to_owned);
        }
        if out.id.is_none() {
            out.id = chunk.get_str("id").map(str::to_owned);
        }
        let choice = chunk.get("choices").and_then(Value::as_array).and_then(|c| c.first());
        if let Some(u @ Value::Object(_)) = chunk.get("usage").or_else(|| choice.and_then(|c| c.get("usage"))) {
            out.usage = Some(u.clone());
        }
        let Some(choice @ Value::Object(_)) = choice else { continue };
        if let Some(f) = choice.get_str("finish_reason") {
            out.finish = Some(f.to_owned());
        }
        let Some(delta) = choice.get("delta") else { continue };
        for f in fields {
            if let Some(v) = delta.get_str(f).filter(|v| !v.is_empty()) {
                out.reasoning_field.get_or_insert_with(|| (*f).to_owned());
                out.reasoning.push_str(v);
                break;
            }
        }
        if let Some(t) = delta.get_str("content") {
            out.text.push_str(t);
        }
        for tc in delta.get("tool_calls").and_then(Value::as_array).into_iter().flatten() {
            let i = tc.get("index").and_then(Value::as_f64).unwrap_or(0.0) as usize;
            let k = match slots.iter().position(|c| c.index == i) {
                Some(k) => k,
                None => {
                    slots.push(Call { index: i, ..Call::default() });
                    slots.len() - 1
                }
            };
            let slot = &mut slots[k];
            if slot.id.is_empty() {
                if let Some(id) = tc.get_str("id") {
                    slot.id = id.to_owned();
                }
            }
            if let Some(f) = tc.get("function") {
                if slot.name.is_empty() {
                    if let Some(n) = f.get_str("name") {
                        slot.name = n.to_owned();
                    }
                }
                if let Some(a) = f.get_str("arguments") {
                    slot.arguments.push_str(a);
                }
            }
        }
    }
    slots.sort_by_key(|c| c.index);
    out.calls = slots;
    out
}

/// A streamed answer's body (server-sent events) to a reply.
pub fn parse_stream(text: &str, fields: &[&str]) -> Reply {
    let (objs, done) = objects(text);
    let mut r = accumulate(&objs, fields);
    r.done = done;
    r
}

/// The `content` of the tool message answering `call_id` in a recorded request body.
pub fn tool_result<'a>(body: &'a Value, call_id: &str) -> Option<&'a Value> {
    body.get("messages")?
        .as_array()?
        .iter()
        .find(|m| m.get_str("role") == Some("tool") && m.get_str("tool_call_id") == Some(call_id))
        .and_then(|m| m.get("content"))
}
