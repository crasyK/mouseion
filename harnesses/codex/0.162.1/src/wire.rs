//! Codex 0.162.1's wire: the Responses request body Codex writes for a request (core/src/client.rs
//! `build_responses_request`, codex-api `ResponsesApiRequest`, protocol `ResponseItem`), made from Fausth's neutral
//! request; and the Responses event stream Codex reads (codex-api/src/sse/responses.rs), made into Fausth's model
//! response. Apache-2.0 (OpenAI Codex, Copyright 2025 OpenAI): the logic is ported from Codex's source.
//!
//! What the neutral request can't carry is kept here (NOTES.md gaps 1, 3, 5, 6):
//! - the initial context: the `session_start` wrappers in `system` become Codex's `developer` and `user` messages;
//! - a response's items: their ids, order and kinds ride in the assistant entry's `reasoning_opaque`
//!   (`{provider: "codex", data: {items: [...]}}`), the texts in `text`, `reasoning` and the calls;
//! - argument text that isn't JSON, which Codex sends back as it came (Fausth shows `{}`);
//! - a compaction's replacement: one neutral user message that Codex writes as several items.
//!
//! Item ids Codex makes itself (`msg_`/`fco_` + UUIDv7) are host values: replay takes each from the recorded request
//! at the item's position the first time the item is sent, and every later request must repeat it; live makes them.

use mouseion_lib::json::{obj, s, write};
use fausth::value::{parse_json, Map, Value};
use fausth::{Message, Request};
use std::collections::HashMap;
use uuid::Uuid;

/// Which request Codex is making.
#[derive(Clone, Debug, PartialEq)]
pub enum Kind {
    /// A sampling request of the turn.
    Turn,
    /// The local compaction's summary request (core/src/compact.rs): `tools: []`, no parallel calls, the last user
    /// message (the prompt) without an id; `drop_first` history items left out after context overflows.
    Compaction { drop_first: usize },
}

/// The run's own values (client_metadata), from the recording or made by `live`.
#[derive(Clone, Debug, Default)]
pub struct RunValues {
    pub thread_id: String,
    pub installation_id: String,
    pub turn_id: String,
    pub turn_started_at_ms: f64,
    pub analytics_enabled: bool,
    pub model: String,
    pub effort: Option<String>,
}

/// One part of a neutral user message that Codex writes as its own item (a compaction's replacement, gap 6).
#[derive(Clone, Debug)]
pub enum Part {
    /// A user message kept by the compaction: written with the id it had (`key`).
    User { key: String, text: String },
    /// The summary message of window `window`.
    Summary { window: u32, text: String },
}

pub const PROVIDER: &str = "codex";

pub struct Wire {
    pub vals: RunValues,
    /// Compactions so far: the `x-codex-window-id` number.
    pub window: u32,
    /// `context_window_id` per window (a UUIDv7 Codex makes when the window starts).
    pub window_ids: HashMap<u32, String>,
    /// Ids of the items Codex made, by key: the initial context per window, user messages, tool outputs, summaries.
    ids: HashMap<String, String>,
    /// Engine call id → the provider's call id (the skeleton's), filled while rendering.
    pub call_ids: HashMap<String, String>,
    /// Compaction replacements: the neutral text → the items Codex writes for it.
    pub joined: HashMap<String, Vec<Part>>,
    /// Live: make ids; replay: take them from the recorded request.
    pub live: bool,
}

impl Wire {
    pub fn new(vals: RunValues, live: bool) -> Self {
        Wire {
            vals,
            window: 0,
            window_ids: HashMap::new(),
            ids: HashMap::new(),
            call_ids: HashMap::new(),
            joined: HashMap::new(),
            live,
        }
    }

    /// The id of the item with this key: the one it got when first sent, else a new one (live) or the recorded
    /// request's id at `pos` (replay).
    fn id(&mut self, key: &str, prefix: &str, pos: usize, rec: Option<&Value>) -> String {
        if let Some(id) = self.ids.get(key) {
            return id.clone();
        }
        let id = if self.live {
            format!("{prefix}_{}", Uuid::now_v7())
        } else {
            rec.and_then(|r| r.get("input"))
                .and_then(Value::as_array)
                .and_then(|a| a.get(pos))
                .and_then(|i| i.get_str("id"))
                .unwrap_or("(no recorded id)")
                .to_owned()
        };
        self.ids.insert(key.to_owned(), id.clone());
        id
    }

    fn context_window_id(&mut self, rec: Option<&Value>) -> String {
        if let Some(id) = self.window_ids.get(&self.window) {
            return id.clone();
        }
        let id = if self.live {
            Uuid::now_v7().to_string()
        } else {
            rec.and_then(|r| r.get("client_metadata"))
                .and_then(|m| m.get_str("x-codex-turn-metadata"))
                .and_then(|t| parse_json(t).ok())
                .and_then(|t| t.get_str("context_window_id").map(str::to_owned))
                .unwrap_or_default()
        };
        self.window_ids.insert(self.window, id.clone());
        id
    }

    /// The `msg_` id of the base instructions: UUIDv5 of the text in a namespace that is UUIDv5(OID, thread id)
    /// (core/src/client.rs build_responses_request).
    pub fn base_id(&self, text: &str) -> String {
        let ns = Uuid::new_v5(&Uuid::NAMESPACE_OID, self.vals.thread_id.as_bytes());
        format!("msg_{}", Uuid::new_v5(&ns, text.as_bytes()))
    }

    /// Codex's request body for a neutral request, byte for byte. `rec` is the recorded request this one is compared
    /// with (replay): ids Codex made and the client_metadata order are taken from it.
    pub fn body(&mut self, req: &Request, kind: &Kind, rec: Option<&Value>) -> String {
        let base = &req.system;
        let mut input: Vec<Value> = Vec::new();
        if !base.is_empty() {
            input.push(message(Some(self.base_id(base)), "developer", &[("input_text", base.as_str())], None));
        }
        // The history Codex keeps (everything after the base instructions), then the compaction prompt.
        let mut history: Vec<(String, Value)> = Vec::new(); // (key of a Codex-made item or "", item without id)
        let w = self.window;
        let last = req.messages.len().saturating_sub(1);
        self.call_ids.clear();
        for (i, m) in req.messages.iter().enumerate() {
            match m {
                // the initial context (§9.3's context messages): a `developer` and a `user` message of parts, with
                // new ids after each compaction (the window)
                Message::Context { role, text, parts } => {
                    let texts: Vec<&str> = match parts {
                        Some(p) => p.iter().map(String::as_str).collect(),
                        None => vec![text.as_str()],
                    };
                    let parts: Vec<(&str, &str)> = texts.iter().map(|t| ("input_text", *t)).collect();
                    let key = if role == "developer" { format!("ctx-dev:{w}") } else { format!("ctx-user:{w}") };
                    history.push((key, message(None, role, &parts, None)));
                }
                Message::User { text } => {
                    if matches!(kind, Kind::Compaction { .. }) && i == last {
                        history.push((String::new(), message(None, "user", &[("input_text", text)], None)));
                    } else if let Some(parts) = self.joined.get(text).cloned() {
                        for p in parts {
                            match p {
                                Part::User { key, text } => {
                                    history.push((key, message(None, "user", &[("input_text", &text)], None)))
                                }
                                Part::Summary { window, text } => history.push((
                                    format!("summary:{window}"),
                                    message(None, "user", &[("input_text", &text)], None),
                                )),
                            }
                        }
                    } else {
                        history.push((format!("user:{text}"), message(None, "user", &[("input_text", text)], None)));
                    }
                }
                Message::Assistant { text, tool_calls, reasoning, reasoning_opaque } => {
                    for item in self.assistant_items(text, tool_calls, reasoning.as_deref(), reasoning_opaque.as_ref())
                    {
                        history.push((String::new(), item));
                    }
                }
                Message::Tool { call_id, text, .. } => {
                    let provider = self.call_ids.get(call_id).cloned().unwrap_or_else(|| call_id.clone());
                    let item =
                        obj([("type", s("function_call_output")), ("call_id", s(&provider)), ("output", s(text))]);
                    history.push((format!("fco:{call_id}"), item));
                }
            }
        }
        let skip = match kind {
            Kind::Compaction { drop_first } => *drop_first,
            Kind::Turn => 0,
        };
        for (key, mut item) in history.into_iter().skip(skip) {
            if !key.is_empty() {
                let prefix = if item.get_str("type") == Some("function_call_output") { "fco" } else { "msg" };
                let id = self.id(&key, prefix, input.len(), rec);
                item = with_id(item, &id);
            }
            input.push(item);
        }
        let compaction = matches!(kind, Kind::Compaction { .. });
        let tools: Vec<Value> = if compaction {
            Vec::new()
        } else {
            req.tools
                .iter()
                .map(|t| {
                    obj([
                        ("type", s("function")),
                        ("name", s(&t.name)),
                        ("description", s(&t.description)),
                        ("strict", Value::Bool(false)),
                        ("parameters", t.input.clone()),
                    ])
                })
                .collect()
        };
        let mut reasoning = Map::new();
        if let Some(e) = &self.vals.effort {
            reasoning.insert("effort", s(e));
        }
        reasoning.insert("summary", s("auto"));
        let metadata = self.client_metadata(compaction, rec);
        let body = obj([
            ("model", s(&self.vals.model)),
            ("stream", Value::Bool(true)),
            ("input", Value::Array(input)),
            ("tools", Value::Array(tools)),
            ("tool_choice", s("auto")),
            ("parallel_tool_calls", Value::Bool(!compaction)),
            ("reasoning", Value::Object(reasoning)),
            ("store", Value::Bool(false)),
            ("include", Value::Array(vec![s("reasoning.encrypted_content")])),
            ("prompt_cache_key", s(&self.vals.thread_id)),
            ("client_metadata", metadata),
        ]);
        write(&body)
    }

    /// `client_metadata` (core/src/responses_metadata.rs): string values; `x-codex-turn-metadata` is a JSON text in
    /// a fixed order. Codex keeps the map in a HashMap, so its order differs per request: replay takes the recorded
    /// order, live writes Codex's field order.
    fn client_metadata(&mut self, compaction: bool, rec: Option<&Value>) -> Value {
        let v = self.vals.clone();
        let window_id = format!("{}:{}", v.thread_id, self.window);
        let cw = self.context_window_id(rec);
        let mut t = Map::new();
        t.insert("installation_id", s(&v.installation_id));
        t.insert("session_id", s(&v.thread_id));
        t.insert("thread_id", s(&v.thread_id));
        t.insert("agent_name", s("/root"));
        t.insert("turn_id", s(&v.turn_id));
        t.insert("window_id", s(&window_id));
        t.insert("window_number", Value::Number(self.window as f64));
        t.insert("context_window_id", s(&cw));
        t.insert("request_kind", s(if compaction { "compaction" } else { "turn" }));
        t.insert("root_turn_id", s(&v.turn_id));
        t.insert("thread_source", s("user"));
        t.insert("turn_trigger", s("exec"));
        t.insert("sandbox", s("none"));
        t.insert("sandbox_mode", s("danger-full-access"));
        t.insert("auto_review_enabled", Value::Bool(false));
        t.insert("node_repl_auto_review_required", Value::Bool(false));
        t.insert("node_repl_disabled", Value::Bool(false));
        // After the first turn Codex adds `workspaces` (cwd → commit hash and has_changes), between the node-repl
        // flags and the turn start time. Replay copies that object from the recorded request; live has none.
        if let Some(w) = rec
            .and_then(|r| r.get("client_metadata"))
            .and_then(|m| m.get_str("x-codex-turn-metadata"))
            .and_then(|text| parse_json(text).ok())
            .and_then(|inner| inner.get("workspaces").cloned())
        {
            t.insert("workspaces", w);
        }
        t.insert("turn_started_at_unix_ms", Value::Number(v.turn_started_at_ms));
        t.insert("analytics_enabled", Value::Bool(v.analytics_enabled));
        if compaction {
            t.insert(
                "compaction",
                obj([
                    ("trigger", s("auto")),
                    ("reason", s("context_limit")),
                    ("implementation", s("responses")),
                    ("phase", s("mid_turn")),
                    ("strategy", s("memento")),
                ]),
            );
        } else {
            t.insert("model", s(&v.model));
            if let Some(e) = &v.effort {
                t.insert("reasoning_effort", s(e));
            }
        }
        let mut members: HashMap<&str, Value> = HashMap::new();
        members.insert("session_id", s(&v.thread_id));
        members.insert("thread_id", s(&v.thread_id));
        members.insert("turn_id", s(&v.turn_id));
        members.insert("root_turn_id", s(&v.turn_id));
        members.insert("x-codex-turn-metadata", s(&write(&Value::Object(t))));
        members.insert("x-codex-window-id", s(&window_id));
        members.insert("x-codex-installation-id", s(&v.installation_id));
        let default = [
            "session_id",
            "thread_id",
            "turn_id",
            "root_turn_id",
            "x-codex-turn-metadata",
            "x-codex-window-id",
            "x-codex-installation-id",
        ];
        let recorded: Vec<String> = rec
            .and_then(|r| r.get("client_metadata"))
            .and_then(Value::as_object)
            .map(|m| m.keys().cloned().collect())
            .unwrap_or_default();
        let mut order: Vec<String> = recorded.into_iter().filter(|k| members.contains_key(k.as_str())).collect();
        for k in default {
            if !order.iter().any(|o| o == k) {
                order.push(k.to_owned());
            }
        }
        let mut m = Map::new();
        for k in order {
            if let Some(v) = members.remove(k.as_str()) {
                m.insert(k, v);
            }
        }
        Value::Object(m)
    }

    /// A response's items as Codex sends them back: the skeleton in `reasoning_opaque` gives ids, order and kinds;
    /// the texts come from the neutral message (gap 3).
    fn assistant_items(
        &mut self,
        text: &str,
        calls: &[fausth::ToolCall],
        reasoning: Option<&str>,
        opaque: Option<&Value>,
    ) -> Vec<Value> {
        let skeleton = opaque
            .filter(|o| o.get_str("provider") == Some(PROVIDER))
            .and_then(|o| o.get("data"))
            .and_then(|d| d.get("items"))
            .and_then(Value::as_array)
            .cloned()
            .unwrap_or_else(|| default_skeleton(text, calls.len(), reasoning));
        let reasoning = reasoning.unwrap_or("");
        let (mut at_text, mut at_reasoning, mut at_call) = (0usize, 0usize, 0usize);
        let mut out = Vec::new();
        for sk in &skeleton {
            match sk.get_str("type") {
                Some("reasoning") => {
                    let mut m = Map::new();
                    m.insert("type", s("reasoning"));
                    if let Some(id) = sk.get_str("id") {
                        m.insert("id", s(id));
                    }
                    m.insert("summary", sk.get("summary").cloned().unwrap_or(Value::Array(vec![])));
                    match sk.get("parts") {
                        Some(Value::Array(parts)) => {
                            let mut content = Vec::new();
                            let mut any_text = false;
                            for p in parts {
                                let n = p.get("len").and_then(Value::as_f64).unwrap_or(0.0) as usize;
                                let t = slice(reasoning, &mut at_reasoning, n);
                                let ty = p.get_str("type").unwrap_or("reasoning_text");
                                any_text |= ty == "reasoning_text";
                                content.push(obj([("type", s(ty)), ("text", s(&t))]));
                            }
                            // protocol models.rs should_serialize_reasoning_content: written only when it holds
                            // reasoning_text
                            if any_text {
                                m.insert("content", Value::Array(content));
                            }
                        }
                        _ => m.insert("content", Value::Null),
                    }
                    m.insert("encrypted_content", sk.get("encrypted_content").cloned().unwrap_or(Value::Null));
                    out.push(Value::Object(m));
                }
                Some("message") => {
                    let mut m = Map::new();
                    m.insert("type", s("message"));
                    if let Some(id) = sk.get_str("id") {
                        m.insert("id", s(id));
                    }
                    m.insert("role", s(sk.get_str("role").unwrap_or("assistant")));
                    let mut content = Vec::new();
                    for p in sk.get("parts").and_then(Value::as_array).into_iter().flatten() {
                        let n = p.get("len").and_then(Value::as_f64).unwrap_or(0.0) as usize;
                        let t = slice(text, &mut at_text, n);
                        content.push(obj([("type", s(p.get_str("type").unwrap_or("output_text"))), ("text", s(&t))]));
                    }
                    m.insert("content", Value::Array(content));
                    if let Some(phase) = sk.get_str("phase") {
                        m.insert("phase", s(phase));
                    }
                    out.push(Value::Object(m));
                }
                Some("function_call") => {
                    let Some(call) = calls.get(at_call) else { continue };
                    at_call += 1;
                    let provider = sk.get_str("call_id").unwrap_or(&call.call_id).to_owned();
                    self.call_ids.insert(call.call_id.clone(), provider.clone());
                    let mut m = Map::new();
                    m.insert("type", s("function_call"));
                    if let Some(id) = sk.get_str("id") {
                        m.insert("id", s(id));
                    }
                    m.insert("name", s(&call.tool));
                    if let Some(ns) = sk.get_str("namespace") {
                        m.insert("namespace", s(ns));
                    }
                    // as_sent (§9.4): also a text that wasn't JSON goes back as it came (Fausth 0.7.3; gap 5)
                    m.insert("arguments", s(&call.text()));
                    m.insert("call_id", s(&provider));
                    out.push(Value::Object(m));
                }
                _ => {}
            }
        }
        out
    }
}

/// The skeleton for an assistant entry without one: reasoning, text, calls (Chat Completions' order).
fn default_skeleton(text: &str, calls: usize, reasoning: Option<&str>) -> Vec<Value> {
    let mut v = Vec::new();
    if let Some(r) = reasoning.filter(|r| !r.is_empty()) {
        v.push(obj([
            ("type", s("reasoning")),
            ("summary", Value::Array(vec![])),
            ("parts", Value::Array(vec![obj([("type", s("reasoning_text")), ("len", Value::from(r.len()))])])),
        ]));
    }
    if !text.is_empty() {
        v.push(obj([
            ("type", s("message")),
            ("role", s("assistant")),
            ("parts", Value::Array(vec![obj([("type", s("output_text")), ("len", Value::from(text.len()))])])),
        ]));
    }
    for _ in 0..calls {
        v.push(obj([("type", s("function_call"))]));
    }
    v
}

/// `n` bytes of `text` from `*at` (on character boundaries; the lengths were measured on the same texts).
fn slice(text: &str, at: &mut usize, n: usize) -> String {
    let start = (*at).min(text.len());
    let end = (start + n).min(text.len());
    *at = end;
    text.get(start..end).unwrap_or("").to_owned()
}

/// A `message` item (protocol models.rs field order: type, id, role, content, phase).
fn message(id: Option<String>, role: &str, parts: &[(&str, &str)], phase: Option<&str>) -> Value {
    let mut m = Map::new();
    m.insert("type", s("message"));
    if let Some(id) = id {
        m.insert("id", s(&id));
    }
    m.insert("role", s(role));
    m.insert("content", Value::Array(parts.iter().map(|(ty, t)| obj([("type", s(ty)), ("text", s(t))])).collect()));
    if let Some(p) = phase {
        m.insert("phase", s(p));
    }
    Value::Object(m)
}

/// The item with `id` as its second member (after `type`), where Codex's structs put it.
fn with_id(item: Value, id: &str) -> Value {
    let Value::Object(m) = item else { return item };
    let mut out = Map::new();
    for (k, v) in m.iter() {
        out.insert(k.clone(), v.clone());
        if k == "type" {
            out.insert("id", s(id));
        }
    }
    Value::Object(out)
}

// ---------------------------------------------------------------------------------------------------------------
// The event stream Codex reads

/// How a response stream ended (codex-api/src/sse/responses.rs).
#[derive(Clone, Debug, PartialEq)]
pub enum End {
    Completed,
    /// `response.incomplete` with its reason (`max_output_tokens` for KIT's `length`).
    Incomplete(String),
    /// `response.failed` with its error code.
    Failed(String),
    /// The stream closed before a final event.
    Cut,
    /// No stream: an HTTP error status, with the body's error code.
    Http(u16, String),
}

#[derive(Clone, Debug)]
pub struct Stream {
    /// `response.output_item.done` items, in order, as Codex deserializes them (unknown kinds dropped).
    pub items: Vec<Value>,
    pub usage: Option<Value>,
    pub end: End,
}

/// Read a recorded or received answer: Codex's SSE (`data:` lines), or an HTTP error body.
pub fn parse_stream(status: u16, text: &str) -> Stream {
    if status != 200 {
        let code = parse_json(text)
            .ok()
            .and_then(|v| v.get("error").and_then(|e| e.get_str("code")).map(str::to_owned))
            .unwrap_or_default();
        return Stream { items: vec![], usage: None, end: End::Http(status, code) };
    }
    let mut items = Vec::new();
    let mut usage = None;
    let mut end = End::Cut;
    for line in text.split('\n') {
        let Some(data) = line.strip_prefix("data:") else { continue };
        let Ok(ev) = parse_json(data.trim_start_matches(' ').trim_end_matches('\r')) else { continue };
        match ev.get_str("type") {
            Some("response.output_item.done") => {
                if let Some(item) = ev.get("item").and_then(codex_item) {
                    items.push(item);
                }
            }
            Some("response.completed") => {
                usage = ev.get("response").and_then(|r| r.get("usage")).filter(|u| u.as_object().is_some()).cloned();
                end = End::Completed;
                break;
            }
            Some("response.incomplete") => {
                let reason = ev
                    .get("response")
                    .and_then(|r| r.get("incomplete_details"))
                    .and_then(|d| d.get_str("reason"))
                    .unwrap_or("")
                    .to_owned();
                end = End::Incomplete(reason);
                break;
            }
            Some("response.failed") => {
                let code = ev
                    .get("response")
                    .and_then(|r| r.get("error"))
                    .and_then(|e| e.get_str("code"))
                    .unwrap_or("")
                    .to_owned();
                end = End::Failed(code);
                break;
            }
            _ => {}
        }
    }
    Stream { items, usage, end }
}

/// An output item as Codex's `ResponseItem` reads it (fields it doesn't know, like `status` and `annotations`,
/// are gone); `None` for kinds this tool set never produces.
fn codex_item(item: &Value) -> Option<Value> {
    let ty = item.get_str("type")?;
    let id = item.get_str("id");
    let mut m = Map::new();
    m.insert("type", s(ty));
    if let Some(id) = id {
        m.insert("id", s(id));
    }
    match ty {
        "reasoning" => {
            m.insert("summary", item.get("summary").cloned().unwrap_or(Value::Array(vec![])));
            m.insert("content", item.get("content").cloned().unwrap_or(Value::Null));
            m.insert("encrypted_content", item.get("encrypted_content").cloned().unwrap_or(Value::Null));
        }
        "message" => {
            m.insert("role", s(item.get_str("role").unwrap_or("assistant")));
            let parts: Vec<Value> = item
                .get("content")
                .and_then(Value::as_array)
                .into_iter()
                .flatten()
                .map(|p| {
                    obj([("type", s(p.get_str("type").unwrap_or(""))), ("text", s(p.get_str("text").unwrap_or("")))])
                })
                .collect();
            m.insert("content", Value::Array(parts));
            if let Some(phase) = item.get_str("phase") {
                m.insert("phase", s(phase));
            }
        }
        "function_call" => {
            m.insert("name", s(item.get_str("name").unwrap_or("")));
            if let Some(ns) = item.get_str("namespace") {
                m.insert("namespace", s(ns));
            }
            m.insert("arguments", s(item.get_str("arguments").unwrap_or("")));
            m.insert("call_id", s(item.get_str("call_id").unwrap_or("")));
        }
        _ => return None,
    }
    Some(Value::Object(m))
}

/// Fausth's model response (§14) for a stream: texts and calls for the engine, the items' skeleton in
/// `reasoning_opaque`, `finish` = how the stream ended (`completed`, `incomplete:<reason>`, `failed:<code>`, `cut`,
/// `http:<status>:<code>`).
pub fn to_engine(st: &Stream) -> Value {
    let mut text = String::new();
    let mut reasoning = String::new();
    let mut calls = Vec::new();
    let mut skeleton = Vec::new();
    for it in &st.items {
        match it.get_str("type") {
            Some("reasoning") => {
                let mut sk = Map::new();
                sk.insert("type", s("reasoning"));
                if let Some(id) = it.get_str("id") {
                    sk.insert("id", s(id));
                }
                sk.insert("summary", it.get("summary").cloned().unwrap_or(Value::Array(vec![])));
                match it.get("content") {
                    Some(Value::Array(parts)) => {
                        let mut ps = Vec::new();
                        for p in parts {
                            let t = p.get_str("text").unwrap_or("");
                            reasoning.push_str(t);
                            ps.push(obj([("type", s(p.get_str("type").unwrap_or(""))), ("len", Value::from(t.len()))]));
                        }
                        sk.insert("parts", Value::Array(ps));
                    }
                    _ => sk.insert("parts", Value::Null),
                }
                sk.insert("encrypted_content", it.get("encrypted_content").cloned().unwrap_or(Value::Null));
                skeleton.push(Value::Object(sk));
            }
            Some("message") => {
                let mut sk = Map::new();
                sk.insert("type", s("message"));
                if let Some(id) = it.get_str("id") {
                    sk.insert("id", s(id));
                }
                sk.insert("role", s(it.get_str("role").unwrap_or("assistant")));
                let mut ps = Vec::new();
                for p in it.get("content").and_then(Value::as_array).into_iter().flatten() {
                    let t = p.get_str("text").unwrap_or("");
                    text.push_str(t);
                    ps.push(obj([("type", s(p.get_str("type").unwrap_or(""))), ("len", Value::from(t.len()))]));
                }
                sk.insert("parts", Value::Array(ps));
                if let Some(phase) = it.get_str("phase") {
                    sk.insert("phase", s(phase));
                }
                skeleton.push(Value::Object(sk));
            }
            Some("function_call") => {
                let name = it.get_str("name").unwrap_or("");
                let raw = it.get_str("arguments").unwrap_or("");
                let call_id = it.get_str("call_id").unwrap_or("");
                let mut sk = Map::new();
                sk.insert("type", s("function_call"));
                if let Some(id) = it.get_str("id") {
                    sk.insert("id", s(id));
                }
                sk.insert("call_id", s(call_id));
                if let Some(ns) = it.get_str("namespace") {
                    sk.insert("namespace", s(ns));
                }
                let mut call = Map::new();
                call.insert("tool", s(name));
                if !call_id.is_empty() {
                    call.insert("call_id", s(call_id));
                }
                match arguments(raw) {
                    Ok(args) => {
                        call.insert("args", args);
                        call.insert("raw", s(raw));
                    }
                    Err(parse_error) => {
                        call.insert("malformed", s(raw));
                        call.insert("parse_error", s(&parse_error));
                    }
                }
                calls.push(Value::Object(call));
                skeleton.push(Value::Object(sk));
            }
            _ => {}
        }
    }
    let mut out = Map::new();
    out.insert("text", s(&text));
    if !calls.is_empty() {
        out.insert("tool_calls", Value::Array(calls));
    }
    if !reasoning.is_empty() {
        out.insert("reasoning", s(&reasoning));
    }
    if !skeleton.is_empty() {
        out.insert(
            "reasoning_opaque",
            obj([("provider", s(PROVIDER)), ("data", obj([("items", Value::Array(skeleton))]))]),
        );
    }
    if let Some(u) = &st.usage {
        out.insert("usage", u.clone());
    }
    out.insert("finish", s(&finish_text(&st.end)));
    Value::Object(out)
}

pub fn finish_text(end: &End) -> String {
    match end {
        End::Completed => "completed".into(),
        End::Incomplete(r) => format!("incomplete:{r}"),
        End::Failed(c) => format!("failed:{c}"),
        End::Cut => "cut".into(),
        End::Http(st, c) => format!("http:{st}:{c}"),
    }
}

/// The arguments as Fausth reads them, or serde_json's message for a text that isn't JSON (Codex's handlers parse
/// with `serde_json::from_str`, so its syntax errors are these texts, positions included).
pub fn arguments(raw: &str) -> Result<Value, String> {
    if let Err(e) = serde_json::from_str::<serde_json::Value>(raw) {
        return Err(e.to_string());
    }
    parse_json(raw).map_err(|e| e.0)
}
