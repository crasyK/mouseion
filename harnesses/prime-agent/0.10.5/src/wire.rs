//! Prime Agent 0.10.5's Chat Completions wire (crates/pa-ai/src/providers/openai_completions: params.rs, convert.rs,
//! stream.rs; a Rust port of pi-ai 0.74's openai-completions.ts), for a custom host from models.json without `compat`
//! and a reasoning model: the neutral request (spec §9) to Prime's body, Prime's stream reading back to the engine's
//! model response (§14), and Prime's headers. Copyright (c) 2025-2026 Prime Intellect Ltd., MIT license.
//!
//! What pi 1.5.2's wire.ts (harnesses/pi/1.5.2) has too: the body's key order, `content: null` on a call-only turn,
//! reasoning sent back under the field it streamed in, tool results as `role: tool`, user content as text parts. What
//! differs: the system prompt as `developer`, `"strict": false` on the tool, `max_completion_tokens` = the model's
//! configured maxTokens (no clamp), a reasoning-only assistant turn kept, lowercase headers with per-request ids.

use mouseion_lib::json::{obj, s, write};
use fausth::value::{parse_json, Map, Value};
use fausth::{Message, Request};

pub const REASONING_FIELDS: [&str; 3] = ["reasoning_content", "reasoning", "reasoning_text"];

/// The run's fixed request values (models.json, the command line).
#[derive(Clone, Debug)]
pub struct Config {
    pub model: String,
    pub max_tokens: u64,
    pub context_window: u64,
    /// `--thinking high` through the model's thinkingLevelMap: `reasoning_effort` (absent at `off`).
    pub effort: Option<String>,
}

/// Which request: the agent's turn, a compaction summary, the auto-refine review, the /refine plan.
#[derive(Clone, Copy, Debug, PartialEq, Eq)]
pub enum Kind {
    Turn,
    SummaryHistory,
    SummaryPrefix,
    Review,
    Refine,
}

impl Kind {
    pub fn label(self) -> &'static str {
        match self {
            Kind::Turn => "turn",
            Kind::SummaryHistory => "summary",
            Kind::SummaryPrefix => "prefix summary",
            Kind::Review => "refine review",
            Kind::Refine => "refine",
        }
    }

    /// Prime's headers for this request (params.rs build_headers + the session engine's per-request ids): the
    /// summary requests go through the session's provider stack with its ids; the refine calls send only the
    /// session id. `authorization` is never recorded by the proxy.
    pub fn header_names(self) -> &'static [&'static str] {
        match self {
            Kind::Turn | Kind::SummaryHistory | Kind::SummaryPrefix => &[
                "x-pi-session-id",
                "idempotency-key",
                "x-acp-model-request-id",
                "content-type",
                "accept",
                "accept-encoding",
            ],
            Kind::Review | Kind::Refine => &["x-pi-session-id", "content-type", "accept", "accept-encoding"],
        }
    }

    /// The recorded request's kind, from its body.
    pub fn of(body: &Value) -> Kind {
        let system = body
            .get("messages")
            .and_then(Value::as_array)
            .and_then(|m| m.first())
            .and_then(|m| m.get_str("content"))
            .unwrap_or("");
        if body.get("tools").is_some() {
            Kind::Turn
        } else if system.starts_with("You are a context summarization assistant.") {
            let user = body
                .get("messages")
                .and_then(Value::as_array)
                .and_then(|m| m.get(1))
                .and_then(|m| m.get("content"))
                .and_then(Value::as_array)
                .and_then(|p| p.first())
                .and_then(|p| p.get_str("text"))
                .unwrap_or("");
            let tail = user.rfind("\n</conversation>\n\n").map_or(user, |i| &user[i..]);
            if tail.contains("This is the PREFIX of a turn that was too large to keep.") {
                Kind::SummaryPrefix
            } else {
                Kind::SummaryHistory
            }
        } else if system.starts_with("You are Prime Agent's automatic /refine review gate.") {
            Kind::Review
        } else if system.starts_with("You are Prime Agent's /refine continual harness subsystem.") {
            Kind::Refine
        } else {
            Kind::Turn
        }
    }
}

/// What the stream of one answer said, as Prime's stream reader keeps it.
#[derive(Clone, Debug, Default)]
pub struct Reply {
    #[allow(dead_code)]
    pub status: u16,
    pub text: String,
    pub thinking: String,
    pub thinking_field: Option<String>,
    /// (provider id, name, the argument text as streamed), in block order.
    pub calls: Vec<(String, String, String)>,
    pub finish: Option<String>,
    pub saw_done: bool,
    /// The usage chunk: (prompt, completion, cache read, cache write).
    pub usage: Option<(u64, u64, u64, u64)>,
    /// Why the answer failed (Prime's StopReason::Error), and whether Prime retries it (auto_retry.rs).
    pub error: Option<String>,
    pub retryable: bool,
    pub overflow: bool,
}

impl Reply {
    /// Prime's usage total (convert.rs parse_chunk_usage): input + output + cache read + cache write.
    pub fn total_tokens(&self) -> Option<u64> {
        self.usage.map(|(p, c, read, write)| p.saturating_sub(read).saturating_sub(write) + c + read + write)
    }
}

fn split_sse(text: &str) -> Vec<String> {
    // SseDecoder: `data:` lines (one optional space after the colon) of an event joined with "\n", events at blank lines
    let mut events = Vec::new();
    let mut data: Vec<String> = Vec::new();
    for line in text.split('\n') {
        let line = line.strip_suffix('\r').unwrap_or(line);
        if line.is_empty() {
            if !data.is_empty() {
                events.push(data.join("\n"));
                data.clear();
            }
            continue;
        }
        if let Some(rest) = line.strip_prefix("data:") {
            data.push(rest.strip_prefix(' ').unwrap_or(rest).to_owned());
        }
    }
    if !data.is_empty() {
        events.push(data.join("\n"));
    }
    events
}

/// Read one answer: an HTTP error, or the event stream (stream.rs run_stream and handle_chunk).
pub fn parse_stream(status: u16, body: &str) -> Reply {
    use crate::partial_json::{parse_json_with_repair, parse_streaming_json};
    use serde_json::Value as J;
    let mut r = Reply { status, ..Reply::default() };
    if !(200..300).contains(&status) {
        // errors.rs openai_http_error and auto_retry.rs: client errors other than 404/408/409/429 are permanent (a
        // 401 is retried once, not modelled: KIT answers a good key); a 413 or an overflow message is a context
        // overflow, which Prime doesn't retry but recovers from at the turn boundary
        let lower = body.to_ascii_lowercase();
        r.overflow = status == 413
            || ["context length", "context_length", "maximum context", "too many tokens", "prompt is too long"]
                .iter()
                .any(|p| lower.contains(p));
        r.retryable = !r.overflow && (status >= 500 || matches!(status, 0 | 404 | 408 | 409 | 429));
        r.error = Some(format!("HTTP {status}"));
        return r;
    }
    let mut by_index: Vec<(u64, usize)> = Vec::new();
    let mut by_id: Vec<(String, usize)> = Vec::new();
    for data in split_sse(body) {
        if data.trim() == "[DONE]" {
            r.saw_done = true;
            break;
        }
        let chunk = match parse_json_with_repair(&data) {
            Ok(v) => v,
            Err(_) => parse_streaming_json(Some(&data)),
        };
        let J::Object(_) = &chunk else { continue };
        let usage_of = |u: &J| -> Option<(u64, u64, u64, u64)> {
            let J::Object(_) = u else { return None };
            let n = |v: Option<&J>| v.and_then(J::as_u64).unwrap_or(0);
            let prompt = n(u.get("prompt_tokens"));
            let details = u.get("prompt_tokens_details");
            let cached = details
                .and_then(|d| d.get("cached_tokens"))
                .map(|v| v.as_u64().unwrap_or(0))
                .or_else(|| u.get("prompt_cache_hit_tokens").map(|v| v.as_u64().unwrap_or(0)))
                .unwrap_or(0);
            let write = n(details.and_then(|d| d.get("cache_write_tokens")));
            let read = if write > 0 { cached.saturating_sub(write) } else { cached };
            Some((prompt, n(u.get("completion_tokens")), read, write))
        };
        if let Some(u) = chunk.get("usage").and_then(usage_of) {
            r.usage = Some(u);
        }
        let Some(choice) = chunk.get("choices").and_then(J::as_array).and_then(|c| c.first()) else { continue };
        if !chunk.get("usage").is_some_and(J::is_object) {
            if let Some(u) = choice.get("usage").and_then(usage_of) {
                r.usage = Some(u);
            }
        }
        if let Some(f) = choice.get("finish_reason").and_then(J::as_str) {
            r.finish = Some(f.to_owned());
        }
        let Some(delta) = choice.get("delta").and_then(J::as_object) else { continue };
        if let Some(c) = delta.get("content").and_then(J::as_str) {
            r.text.push_str(c);
        }
        for field in REASONING_FIELDS {
            if let Some(v) = delta.get(field).and_then(J::as_str).filter(|v| !v.is_empty()) {
                if r.thinking_field.is_none() {
                    r.thinking_field = Some(field.to_owned());
                }
                r.thinking.push_str(v);
                break;
            }
        }
        for tc in delta.get("tool_calls").and_then(J::as_array).into_iter().flatten() {
            let index = tc.get("index").and_then(J::as_u64);
            let id = tc.get("id").and_then(J::as_str).filter(|i| !i.is_empty());
            let mut block = index.and_then(|i| by_index.iter().find(|(k, _)| *k == i).map(|(_, b)| *b));
            if block.is_none() {
                block = id.and_then(|i| by_id.iter().find(|(k, _)| k == i).map(|(_, b)| *b));
            }
            let b = match block {
                Some(b) => b,
                None => {
                    r.calls.push((id.unwrap_or("").to_owned(), String::new(), String::new()));
                    r.calls.len() - 1
                }
            };
            if let Some(i) = index {
                if !by_index.iter().any(|(k, _)| *k == i) {
                    by_index.push((i, b));
                }
            }
            if let Some(i) = id {
                if !by_id.iter().any(|(k, _)| k == i) {
                    by_id.push((i.to_owned(), b));
                }
                if r.calls[b].0.is_empty() {
                    r.calls[b].0 = i.to_owned();
                }
            }
            if r.calls[b].1.is_empty() {
                if let Some(n) = tc.get("function").and_then(|f| f.get("name")).and_then(J::as_str) {
                    r.calls[b].1 = n.to_owned();
                }
            }
            if let Some(a) = tc.get("function").and_then(|f| f.get("arguments")).and_then(J::as_str) {
                r.calls[b].2.push_str(a);
            }
        }
    }
    let stop_error = match r.finish.as_deref() {
        None | Some("stop" | "end" | "length" | "function_call" | "tool_calls") => None,
        Some(other) => Some(format!("Provider finish_reason: {other}")),
    };
    if let Some(e) = stop_error {
        r.error = Some(e);
        r.retryable = true;
    } else if r.finish.is_none() && !r.saw_done {
        r.error = Some("the stream ended before a finish reason".into());
        r.retryable = true;
    }
    r
}

/// The engine's model response (§14) from a reply Prime keeps: the provider's call ids, the argument text (`raw`) when
/// it reads as JSON, else `malformed` for the `arguments` pre_check hook, which repairs it as Prime's parser does.
pub fn to_engine(r: &Reply) -> Value {
    let mut out = Map::new();
    out.insert("text", s(&r.text));
    if !r.calls.is_empty() {
        let calls = r
            .calls
            .iter()
            .map(|(id, name, raw)| {
                let mut c = Map::new();
                c.insert("tool", s(name));
                c.insert("call_id", s(id));
                match parse_json(raw) {
                    Ok(v) => {
                        c.insert("args", v);
                        c.insert("raw", s(raw));
                    }
                    Err(e) => {
                        c.insert("malformed", s(raw));
                        c.insert("parse_error", s(&e.0));
                    }
                }
                Value::Object(c)
            })
            .collect();
        out.insert("tool_calls", Value::Array(calls));
    }
    if !r.thinking.is_empty() {
        out.insert("reasoning", s(&r.thinking));
    }
    if let Some((p, c, read, write)) = r.usage {
        out.insert(
            "usage",
            obj([
                ("prompt_tokens", Value::from(p as f64)),
                ("completion_tokens", Value::from(c as f64)),
                ("cache_read_tokens", Value::from(read as f64)),
                ("cache_write_tokens", Value::from(write as f64)),
            ]),
        );
    }
    if let Some(f) = &r.finish {
        out.insert("finish", s(f));
    }
    if let Some(e) = &r.error {
        out.insert("failure", s(e));
    }
    Value::Object(out)
}

fn text_parts(parts: &[String]) -> Value {
    Value::Array(parts.iter().map(|t| obj([("type", s("text")), ("text", s(t))])).collect())
}

/// Prime's body for an agent turn (params.rs build_params, convert.rs convert_messages): `fields` holds, for each
/// assistant message of the request in order, the field its reasoning streamed in.
pub fn turn_body(cfg: &Config, req: &Request, fields: &[Option<String>]) -> String {
    let mut messages = vec![obj([("role", s("developer")), ("content", s(&req.system))])];
    let mut k = 0usize;
    for m in &req.messages {
        match m {
            Message::Context { role, text, parts } if role == "user" => {
                let p = parts.clone().unwrap_or_else(|| vec![text.clone()]);
                messages.push(obj([("role", s("user")), ("content", text_parts(&p))]));
            }
            Message::Context { role, text, .. } => {
                messages.push(obj([("role", s(role)), ("content", s(text))]));
            }
            Message::User { text } => {
                messages.push(obj([("role", s("user")), ("content", text_parts(std::slice::from_ref(text)))]));
            }
            Message::Assistant { text, tool_calls, reasoning, .. } => {
                let field = fields.get(k).cloned().flatten();
                k += 1;
                let mut a = Map::new();
                a.insert("role", s("assistant"));
                a.insert("content", Value::Null);
                if !text.trim().is_empty() {
                    a.insert("content", s(text));
                }
                let thinking = reasoning.as_deref().filter(|r| !r.trim().is_empty());
                if let Some(t) = thinking {
                    match &field {
                        Some(f) => {
                            a.insert(f, s(t));
                        }
                        // no signature: the reasoning goes in front of the text (convert.rs); never seen with KIT
                        None => {
                            let joined = if text.trim().is_empty() { t.to_owned() } else { format!("{t}\n\n{text}") };
                            a.insert("content", s(&joined));
                        }
                    }
                }
                if !tool_calls.is_empty() {
                    let calls = tool_calls
                        .iter()
                        .map(|c| {
                            obj([
                                ("id", s(&c.call_id)),
                                ("type", s("function")),
                                ("function", obj([("name", s(&c.tool)), ("arguments", s(&c.text()))])),
                            ])
                        })
                        .collect();
                    a.insert("tool_calls", Value::Array(calls));
                }
                let has_content = matches!(a.get("content"), Some(Value::String(t)) if !t.is_empty());
                if !has_content && tool_calls.is_empty() && thinking.is_none() {
                    continue;
                }
                messages.push(Value::Object(a));
            }
            Message::Tool { call_id, text, .. } => {
                messages.push(obj([("role", s("tool")), ("content", s(text)), ("tool_call_id", s(call_id))]));
            }
        }
    }
    let tools: Vec<Value> = req
        .tools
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
        .collect();
    let mut body = base(cfg, messages, cfg.max_tokens);
    if !tools.is_empty() {
        body.insert("tools", Value::Array(tools));
    }
    if let Some(e) = &cfg.effort {
        body.insert("reasoning_effort", s(e));
    }
    write(&Value::Object(body))
}

fn base(cfg: &Config, messages: Vec<Value>, max_tokens: u64) -> Map {
    let mut body = Map::new();
    body.insert("model", s(&cfg.model));
    body.insert("messages", Value::Array(messages));
    body.insert("stream", Value::Bool(true));
    body.insert("stream_options", obj([("include_usage", Value::Bool(true))]));
    body.insert("store", Value::Bool(false));
    body.insert("max_completion_tokens", Value::from(max_tokens as f64));
    body
}

/// A side request (compaction_exec.rs complete_summary_call; refine.rs session_refiner_call): the subsystem's own
/// system prompt as `developer`, one user message (text parts for a summary, a plain string for the refine calls),
/// no tools, no reasoning_effort.
pub fn side_body(cfg: &Config, system: &str, user: SideUser, max_tokens: u64) -> String {
    let content = match user {
        SideUser::Parts(p) => text_parts(&p),
        SideUser::Text(t) => s(&t),
    };
    let messages = vec![
        obj([("role", s("developer")), ("content", s(system))]),
        obj([("role", s("user")), ("content", content)]),
    ];
    write(&Value::Object(base(cfg, messages, max_tokens)))
}

pub enum SideUser {
    Parts(Vec<String>),
    Text(String),
}

/// The headers recorded for a request (names lowercased), checked as a set (Prime builds them in a HashMap: the
/// three id headers come in a different order in almost every request): the names `kind` sends, the session id, and
/// for a turn or summary request a 32-hex id sent twice (`idempotency-key` = `x-acp-model-request-id`; minted per
/// request, semantic_edges.rs, and kept for a retry of the same body: the caller checks that).
pub fn check_headers(headers: &[(String, String)], kind: Kind, session_id: &str) -> Vec<String> {
    let mut problems = Vec::new();
    let get = |n: &str| headers.iter().find(|(k, _)| k == n).map(|(_, v)| v.as_str());
    let mut names: Vec<&str> =
        headers.iter().map(|(k, _)| k.as_str()).filter(|k| !matches!(*k, "host" | "content-length")).collect();
    names.sort_unstable();
    let mut want: Vec<&str> = kind.header_names().to_vec();
    want.sort_unstable();
    if names != want {
        problems.push(format!("headers {names:?}, Prime sends {want:?}"));
    }
    if get("x-pi-session-id") != Some(session_id) {
        problems.push(format!("x-pi-session-id {:?}, not the prompt's session id", get("x-pi-session-id")));
    }
    for (k, v) in [("content-type", "application/json"), ("accept", "*/*"), ("accept-encoding", "gzip")] {
        if get(k) != Some(v) {
            problems.push(format!("{k} {:?}", get(k)));
        }
    }
    if matches!(kind, Kind::Turn | Kind::SummaryHistory | Kind::SummaryPrefix) {
        let id = get("idempotency-key").unwrap_or("");
        if id.len() != 32 || !id.bytes().all(|b| b.is_ascii_hexdigit() && !b.is_ascii_uppercase()) {
            problems.push(format!("idempotency-key {id:?} isn't 32 hex digits"));
        }
        if get("x-acp-model-request-id") != Some(id) {
            problems.push("x-acp-model-request-id differs from idempotency-key".into());
        }
    }
    problems
}
