//! Goose 1.61.1's wire: the Chat Completions body Goose writes for a request (oi-kit-provider-types
//! formats/openai.rs `create_request_for_model_with_options` and `format_messages_with_options`, a serde_json object
//! with insertion order kept), made from Fausth's neutral request; and the event stream Goose reads
//! (`response_to_streaming_message`), made into Fausth's model response. The logic follows Goose's source (v1.61.1,
//! Apache-2.0, Copyright the goose authors / AAIF), checked against the release binary's own requests
//! (checks/static_check.sh).
//!
//! What the neutral request can't carry is kept here (NOTES.md gaps):
//! - the argument text of earlier calls: serde_json's writing of the arguments Goose parsed (gap 3), and the
//!   placeholder `unparseable_tool_call` / `{}` for a call whose arguments Goose couldn't use (gap 4), both kept per
//!   provider call id in `Wire::calls` when the reply is read;
//! - the order of a reply's tool messages: Goose appends each result when its tool finishes (gap 2; replay: the
//!   recorded order, taken the first time the reply is sent; live: call order).

use mouseion_lib::json::{obj, s, write};
use fausth::value::{parse_json, Map, Value};
use fausth::{Message, Request};
use std::collections::{BTreeMap, HashMap};

/// The run's own request values: from the recording (replay) or the command line (live).
#[derive(Clone, Debug, Default)]
pub struct RunValues {
    pub model: String,
    /// `max_tokens`: the canonical registry's output limit for the model (131,072 for GLM 5.3 Flash).
    pub max_tokens: Option<f64>,
    /// The provider's `request_params`, appended after `stream_options` in their order (the wrapper's custom
    /// provider: `{"reasoning_effort": "high"}`; Harbor's built-in `openai` provider: none).
    pub request_params: Vec<(String, Value)>,
}

/// How Goose wrote a call back, by provider call id.
#[derive(Clone, Debug)]
pub struct CallText {
    /// The name in later requests (`unparseable_tool_call` for a call whose arguments Goose couldn't use).
    pub name: String,
    /// The argument text in later requests.
    pub arguments: String,
}

pub struct Wire {
    pub vals: RunValues,
    /// A reply's provider call ids → its tool messages' ids in the order Goose sent them.
    pub tool_order: HashMap<String, Vec<String>>,
    /// How each call goes back (by provider call id).
    pub calls: HashMap<String, CallText>,
}

impl Wire {
    pub fn new(vals: RunValues) -> Self {
        Wire { vals, tool_order: HashMap::new(), calls: HashMap::new() }
    }

    /// Goose's request body for a neutral request, byte for byte. `rec` is the recorded request it will be compared
    /// with (replay): the order of parallel tool results is taken from it.
    pub fn body(&mut self, req: &Request, rec: Option<&Value>) -> String {
        let mut members: Vec<(String, String)> = Vec::new();
        members.push(("model".into(), write(&s(&self.vals.model))));
        members.push(("messages".into(), write(&Value::Array(self.messages(req, rec)))));
        if !req.tools.is_empty() {
            members.push(("tools".into(), write(&tools(req))));
            members.push(("tool_choice".into(), write(&s("auto"))));
        }
        if let Some(n) = self.vals.max_tokens {
            members.push(("max_tokens".into(), write(&Value::Number(n))));
        }
        members.push(("stream".into(), "true".into()));
        members.push(("stream_options".into(), "{\"include_usage\":true}".into()));
        for (k, v) in &self.vals.request_params {
            match members.iter_mut().find(|(n, _)| n == k) {
                Some(m) => m.1 = write(v),
                None => members.push((k.clone(), write(v))),
            }
        }
        let mut out = String::from("{");
        for (i, (k, v)) in members.iter().enumerate() {
            if i > 0 {
                out.push(',');
            }
            fausth::value::quote(k, &mut out);
            out.push(':');
            out.push_str(v);
        }
        out.push('}');
        out
    }

    /// The `messages` array (`fix_conversation`, `merge_consecutive_messages_for_request` and
    /// `format_messages_with_options` with `preserve_thinking_context: true`): assistant text trimmed at its end; an
    /// assistant message with neither text nor calls left out (one with reasoning only after the conversation fixes,
    /// so the user messages around it stay apart; an empty one before them, so they merge); consecutive user messages
    /// joined with "\n".
    fn messages(&mut self, req: &Request, rec: Option<&Value>) -> Vec<Value> {
        // (message, may merge into a preceding user message)
        let mut out: Vec<(Value, bool)> = vec![(obj([("role", s("system")), ("content", s(&req.system))]), false)];
        let msgs = &req.messages;
        let mut barrier = false;
        let mut i = 0;
        while i < msgs.len() {
            match &msgs[i] {
                Message::User { text } | Message::Context { text, .. } => {
                    out.push((obj([("role", s("user")), ("content", s(text))]), !barrier));
                    barrier = false;
                }
                Message::Tool { call_id, text, .. } => {
                    out.push((tool_message(call_id, text), false));
                    barrier = false;
                }
                Message::Assistant { text, tool_calls, reasoning, .. } => {
                    let text = text.trim_end();
                    let reasoning = reasoning.as_deref().filter(|r| !r.is_empty());
                    if text.is_empty() && tool_calls.is_empty() {
                        barrier = reasoning.is_some();
                        i += 1;
                        continue;
                    }
                    barrier = false;
                    let mut m = Map::new();
                    m.insert("role", s("assistant"));
                    m.insert("content", if text.is_empty() { Value::Null } else { s(text) });
                    if !tool_calls.is_empty() {
                        let calls: Vec<Value> = tool_calls
                            .iter()
                            .map(|c| {
                                let (name, args) = match self.calls.get(&c.call_id) {
                                    Some(t) => (t.name.clone(), t.arguments.clone()),
                                    None => (c.tool.clone(), c.text()),
                                };
                                obj([
                                    ("id", s(&c.call_id)),
                                    ("type", s("function")),
                                    ("function", obj([("name", s(&name)), ("arguments", s(&args))])),
                                ])
                            })
                            .collect();
                        m.insert("tool_calls", Value::Array(calls));
                    }
                    if let Some(r) = reasoning {
                        m.insert("reasoning_content", s(r));
                    }
                    out.push((Value::Object(m), false));
                    // the reply's tool messages, in the order Goose sent them
                    let ids: Vec<String> = tool_calls.iter().map(|c| c.call_id.clone()).collect();
                    let mut results: Vec<(String, String)> = Vec::new();
                    while let Some(Message::Tool { call_id, text, .. }) = msgs.get(i + 1) {
                        results.push((call_id.clone(), text.clone()));
                        i += 1;
                    }
                    if results.len() > 1 {
                        if let Some(order) = self.order(&ids, rec) {
                            results.sort_by_key(|(id, _)| order.iter().position(|o| o == id).unwrap_or(usize::MAX));
                        }
                    }
                    for (id, text) in results {
                        out.push((tool_message(&id, &text), false));
                    }
                }
            }
            i += 1;
        }
        let mut merged: Vec<Value> = Vec::new();
        for (m, may_merge) in out {
            let is_user = m.get_str("role") == Some("user");
            if let (true, true, Some(prev)) = (is_user, may_merge, merged.last_mut()) {
                if prev.get_str("role") == Some("user") {
                    let joined =
                        format!("{}\n{}", prev.get_str("content").unwrap_or(""), m.get_str("content").unwrap_or(""));
                    if let Some(o) = prev.as_object_mut() {
                        o.insert("content", s(&joined));
                    }
                    continue;
                }
            }
            merged.push(m);
        }
        merged
    }

    /// The order of a reply's tool messages: the one already used, else (replay) the recorded request's.
    fn order(&mut self, ids: &[String], rec: Option<&Value>) -> Option<Vec<String>> {
        let key = ids.join("\u{1}");
        if let Some(o) = self.tool_order.get(&key) {
            return Some(o.clone());
        }
        let msgs = rec?.get("messages")?.as_array()?;
        for (k, m) in msgs.iter().enumerate() {
            let calls: Vec<&str> = m
                .get("tool_calls")
                .and_then(Value::as_array)
                .map(|a| a.iter().filter_map(|c| c.get_str("id")).collect())
                .unwrap_or_default();
            if m.get_str("role") != Some("assistant") || calls != ids.iter().map(String::as_str).collect::<Vec<_>>() {
                continue;
            }
            let order: Vec<String> = msgs[k + 1..]
                .iter()
                .take_while(|t| t.get_str("role") == Some("tool"))
                .filter_map(|t| t.get_str("tool_call_id").map(str::to_owned))
                .collect();
            let mut a = order.clone();
            a.sort();
            let mut b: Vec<String> = ids.to_vec();
            b.sort();
            if a == b {
                self.tool_order.insert(key, order.clone());
                return Some(order);
            }
            return None;
        }
        None
    }
}

fn tool_message(id: &str, text: &str) -> Value {
    obj([("role", s("tool")), ("content", s(text)), ("tool_call_id", s(id))])
}

/// The tools as Goose sends them (`format_tools`): `{type, function: {name, description, parameters, strict}}`.
fn tools(req: &Request) -> Value {
    Value::Array(
        req.tools
            .iter()
            .map(|t| {
                obj([
                    ("type", s("function")),
                    (
                        "function",
                        obj([
                            ("name", s(&t.name)),
                            ("description", s(&t.description)),
                            ("parameters", t.input.clone()),
                            ("strict", Value::Bool(false)),
                        ]),
                    ),
                ])
            })
            .collect(),
    )
}

// ---------------------------------------------------------------------------------------------------------------
// The event stream Goose reads

/// A Chat Completions stream as Goose accumulates it.
#[derive(Clone, Debug, Default)]
pub struct Stream {
    pub text: String,
    pub reasoning: String,
    /// Tool calls by `index` (index order): (id, name, arguments).
    pub calls: BTreeMap<i64, (String, String, String)>,
    pub finish: Option<String>,
    pub usage: Option<Value>,
    /// An error inside the stream (an `error` member, or a line that isn't JSON: Goose fails the request).
    pub error: Option<String>,
    /// `[DONE]` arrived.
    pub done: bool,
}

/// `response_to_streaming_message`, as far as the bytes of later requests depend on it: `data:` lines (with or
/// without a space), `[DONE]` ends the stream, a frame with an `error` fails it; `reasoning_content` (else
/// `reasoning`) and `content` deltas accumulate; a call needs an id and a name in its first delta, later deltas add
/// argument text by `index`.
///
/// Goose's tool-call branch: the first chunk whose delta carries tool calls starts it, and from then on Goose only
/// collects calls (and reasoning) until a chunk with a `finish_reason` or one with no choices ends it (at once if that
/// first chunk's `finish_reason` is `tool_calls` or `length`). `content` in the starting chunk and in every chunk
/// read inside the branch is dropped (KIT sends a reply's last text delta in the same chunk as the first call's
/// delta), a call delta inside it needs an `index`, a frame without `choices` is skipped, and an empty `data:` line
/// fails the stream. After it, chunks are read as before (a later call starts the branch again), but text after a
/// branch is a text block of its own behind the calls: Goose's request trims each block's end
/// (`trim_assistant_text_whitespace`), leaves out empty ones and joins the rest with "\n" (`format_messages`), so
/// `text` holds that join when there's more than one block.
pub fn parse_stream(text: &str) -> Stream {
    let mut st = Stream::default();
    // Inside Goose's tool-call branch (its inner loop).
    let mut in_calls = false;
    // Text blocks: a branch ends the current one.
    let mut blocks: Vec<String> = vec![String::new()];
    for line in text.split('\n') {
        let line = line.trim_end_matches('\r');
        let Some(data) = line.strip_prefix("data: ").or_else(|| line.strip_prefix("data:")) else { continue };
        let data = data.trim();
        if data.is_empty() && !in_calls {
            continue;
        }
        if data == "[DONE]" {
            st.done = true;
            break;
        }
        let chunk = match parse_json(data) {
            Ok(c) => c,
            Err(e) => {
                st.error = Some(format!("Failed to parse streaming chunk: {}", e.0));
                break;
            }
        };
        if let Some(e) = chunk.get("error") {
            st.error = Some(e.get_str("message").unwrap_or("Unknown server error").to_owned());
            break;
        }
        if chunk.as_object().is_some_and(|o| !o.contains_key("choices")) {
            continue; // a metadata-only frame
        }
        if let Some(u) = chunk.get("usage").filter(|u| u.as_object().is_some()) {
            st.usage = Some(u.clone());
        }
        let Some(choice) = chunk.get("choices").and_then(Value::as_array).and_then(|c| c.first()) else {
            in_calls = false; // no choices: the branch ends
            continue;
        };
        let finish = choice.get_str("finish_reason").filter(|f| !f.is_empty());
        if let Some(f) = finish {
            st.finish = Some(f.to_owned());
        }
        let delta = choice.get("delta");
        let reasoning = delta.and_then(|d| {
            d.get_str("reasoning_content")
                .filter(|r| !r.is_empty())
                .or_else(|| d.get_str("reasoning").filter(|r| !r.is_empty()))
        });
        if let Some(r) = reasoning {
            st.reasoning.push_str(r);
        }
        let calls: Vec<&Value> =
            delta.and_then(|d| d.get("tool_calls")).and_then(Value::as_array).into_iter().flatten().collect();
        if in_calls {
            for tc in calls {
                let Some(idx) = tc.get("index").and_then(Value::as_f64).map(|x| x as i64) else { continue };
                add_call(&mut st, Some(idx), 0, tc);
            }
            if choice.get("finish_reason").is_some_and(|f| !f.is_null()) {
                in_calls = false;
            }
            continue;
        }
        if !calls.is_empty() {
            // The branch starts: this chunk's text is dropped.
            for (pos, tc) in calls.into_iter().enumerate() {
                let idx = tc.get("index").and_then(Value::as_f64).map(|x| x as i64);
                add_call(&mut st, idx, pos as i64, tc);
            }
            in_calls = !matches!(finish, Some("tool_calls" | "length"));
            if !blocks.last().is_some_and(String::is_empty) {
                blocks.push(String::new());
            }
            continue;
        }
        let block = blocks.last_mut().expect("one block");
        match delta.and_then(|d| d.get("content")) {
            Some(Value::String(t)) => block.push_str(t),
            Some(Value::Array(parts)) => {
                for p in parts.iter().filter(|p| p.get_str("type") == Some("text")) {
                    block.push_str(p.get_str("text").unwrap_or(""));
                }
            }
            _ => {}
        }
    }
    let blocks: Vec<&String> = blocks.iter().filter(|b| !b.is_empty()).collect();
    st.text = match blocks.as_slice() {
        [] => String::new(),
        [one] => (*one).clone(),
        many => many.iter().map(|b| b.trim_end()).filter(|b| !b.is_empty()).collect::<Vec<_>>().join("\n"),
    };
    st
}

/// One tool call delta: more arguments (and a non-empty new name) for a known `index`, else a new call when it has an
/// id and a name (at its `index`, else at its position in the chunk).
fn add_call(st: &mut Stream, idx: Option<i64>, pos: i64, tc: &Value) {
    let f = tc.get("function");
    let name = f.and_then(|f| f.get_str("name"));
    let args = f.and_then(|f| f.get_str("arguments")).unwrap_or("");
    match idx.and_then(|i| st.calls.get_mut(&i)) {
        Some(e) => {
            if let Some(n) = name.filter(|n| !n.is_empty()) {
                e.1 = n.to_owned();
            }
            e.2.push_str(args);
        }
        None => {
            if let (Some(id), Some(n)) = (tc.get_str("id"), name) {
                st.calls.insert(idx.unwrap_or(pos), (id.to_owned(), n.to_owned(), args.to_owned()));
            }
        }
    }
}
