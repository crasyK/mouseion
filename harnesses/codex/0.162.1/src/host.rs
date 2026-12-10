//! The host: Codex's request loop around Fausth's engine. The model is reached through a `Transport` (replay: a
//! recording; live: HTTP); the bindings of the three handlers are Codex's logic (Apache-2.0, ported from
//! core/src/compact.rs, core/src/session/turn.rs, core/src/responses_retry.rs, core/src/context/*).

use mouseion_lib::harness::{decision, with_attempts};
use mouseion_lib::json::{obj, s};
use crate::wire::{parse_stream, to_engine, End, Kind, Part, Stream, Wire};
use fausth::value::{canon, Map, Value};
use fausth::{Host, HostError, Message, Request};

/// A recorded or received answer.
pub struct Answer {
    pub status: u16,
    pub text: String,
}

/// Where requests go. `peek` is the recorded request the next `send` is compared with (replay); `None` live.
pub trait Transport {
    fn peek(&self) -> Option<&Value>;
    fn send(&mut self, body: &str, label: &str) -> Result<Answer, HostError>;
    /// The tool output Codex sent for a provider call id (replay: from the next request that carries it).
    fn output(&mut self, call_id: &str) -> Option<String>;
}

/// The host values the hooks' texts use (§2.1 names).
pub type Values = Map;

pub struct CodexHost<T: Transport> {
    pub wire: Wire,
    pub transport: T,
    pub values: Values,
    pub task: Option<String>,
    /// The last request the engine rendered: the compaction's summary request reuses its `system` (gap 6, O6).
    last_request: Option<Request>,
    /// The last response's calls not yet answered: (tool, parsed args or None, provider call id).
    pending: Vec<(String, Option<Value>, String)>,
    /// Failed attempts in a row (Codex's stream retry state); HTTP errors count one per five transport attempts.
    failures: u32,
    http_streak: u32,
    /// The last response ended with response.completed (compaction is checked only after one).
    last_completed: bool,
    pub last_total_tokens: Option<f64>,
    pub compactions: Vec<String>,
    /// Live: tools are stubs; `--no-tools` answers every call with one text.
    pub tool_stub: Option<String>,
    pub notes: Vec<String>,
}

pub const TRANSPORT_ATTEMPTS: u32 = 5; // request_max_retries 4 (codex-client/src/retry.rs)

impl<T: Transport> CodexHost<T> {
    pub fn new(wire: Wire, transport: T, values: Values, task: String) -> Self {
        CodexHost {
            wire,
            transport,
            values,
            task: Some(task),
            last_request: None,
            pending: Vec::new(),
            failures: 0,
            http_streak: 0,
            last_completed: false,
            last_total_tokens: None,
            compactions: Vec::new(),
            tool_stub: None,
            notes: Vec::new(),
        }
    }

    /// One attempt: the body for the recorded request it will be compared with, sent, read.
    fn attempt(&mut self, req: &Request, kind: &Kind, label: &str) -> Result<Stream, HostError> {
        let rec = self.transport.peek().cloned();
        let body = self.wire.body(req, kind, rec.as_ref());
        let ans = self.transport.send(&body, label)?;
        Ok(parse_stream(ans.status, &ans.text))
    }

    /// A sampling request until Codex keeps an answer (core/src/session/turn.rs run_sampling_request): attempts that
    /// bring no item (an HTTP 5xx or 429, a stream that failed or broke before its first item) are sent again
    /// unchanged; an attempt with items goes to the engine (the items are in Codex's history already, and the
    /// post_response hook decides); a 4xx or a fatal `response.failed` goes to the engine at once (the turn fails).
    /// The attempts sent again go to the engine with the answer it gets (Fausth 0.7.3 `attempts`, logged only).
    fn exchange(&mut self, req: &Request, label: &str) -> Result<(Stream, Vec<String>), HostError> {
        let mut attempts = Vec::new();
        loop {
            let st = self.attempt(req, &Kind::Turn, label)?;
            match &st.end {
                End::Completed => {
                    self.failures = 0;
                    self.http_streak = 0;
                    return Ok((st, attempts));
                }
                End::Http(status, _) => {
                    if !retryable_status(*status) {
                        return Ok((st, attempts));
                    }
                    self.count_http();
                }
                End::Failed(code) if fatal_code(code) => return Ok((st, attempts)),
                _ => {
                    self.http_streak = 0;
                    self.failures += 1;
                    if !st.items.is_empty() {
                        return Ok((st, attempts));
                    }
                }
            }
            if self.failures > MAX_RETRIES {
                return Ok((st, attempts));
            }
            attempts.push(format!("{label}: {}, sent again", crate::wire::finish_text(&st.end)));
        }
    }

    /// Five transport attempts (codex-client retry.rs: request_max_retries 4) make one failed stream attempt.
    fn count_http(&mut self) {
        self.http_streak += 1;
        if self.http_streak % TRANSPORT_ATTEMPTS == 0 {
            self.failures += 1;
        }
    }

    /// The AGENTS.md part of Codex's `user` context message; none without an AGENTS.md (the engine has filled
    /// `with.text` with the host values, §2.1; whether a hook is skipped for an empty value is open, SPEC-DIFF X2).
    fn codex_context(&self, input: &Value) -> Result<Value, HostError> {
        if self.values.get_str("AGENTS_MD").unwrap_or("").is_empty() {
            return Ok(decision(obj([("decision", s("allow"))])));
        }
        let text = input.get("with").and_then(|w| w.get_str("text")).unwrap_or("");
        let message = obj([("role", s("user")), ("group", s("user"))]);
        Ok(decision(obj([("decision", s("add_context")), ("text", s(text)), ("message", message)])))
    }

    fn codex_stream(&self, input: &Value) -> Value {
        let reply = input.get("reply");
        let finish = reply.and_then(|r| r.get_str("finish")).unwrap_or("completed");
        let calls = reply.and_then(|r| r.get("tool_calls")).and_then(Value::as_array).map_or(0, Vec::len);
        let max = input.get("with").and_then(|w| w.get("max_retries")).and_then(Value::as_f64).unwrap_or(5.0) as u32;
        if finish == "completed" {
            return decision(obj([("decision", s("allow"))]));
        }
        let fatal = finish
            .strip_prefix("http:")
            .is_some_and(|r| !retryable_status(r.split(':').next().and_then(|x| x.parse().ok()).unwrap_or(0)))
            || finish.strip_prefix("failed:").is_some_and(fatal_code);
        if fatal || self.failures > max {
            return decision(obj([
                ("decision", s("end")),
                ("text", s(&format!("the turn failed ({finish}; {} failed attempts in a row)", self.failures))),
            ]));
        }
        if calls == 0 {
            // Codex asks again with what arrived (its history keeps it)
            return decision(obj([("decision", s("retry")), ("keep_reply", Value::Bool(true))]));
        }
        decision(obj([("decision", s("allow"))]))
    }

    /// Codex's count for the compaction hook's `when` (Fausth 0.7.4 §5.5; history.rs get_total_token_usage): the last
    /// response's total_tokens + the items after the last item the model made (bytes/4, rounded up; no encrypted
    /// reasoning, so nothing for earlier reasoning), against the hook's `with.context_window`. Codex checks only after
    /// a completed response whose calls ask for a follow-up (core/src/session/turn.rs): otherwise it has no count (0).
    fn count(&self, input: &Value) -> Value {
        let window = input.get("with").and_then(|w| w.get("context_window")).and_then(Value::as_f64).unwrap_or(272000.0);
        let context: Vec<Message> =
            input.get("context").and_then(Value::as_array).into_iter().flatten().filter_map(Message::from_value).collect();
        let last_assistant = context.iter().rposition(|m| matches!(m, Message::Assistant { .. }));
        let tokens = match (self.last_total_tokens, last_assistant) {
            (Some(last_total), Some(i)) if self.last_completed => {
                let providers = provider_ids(&context[i]);
                let after: f64 = context[i + 1..]
                    .iter()
                    .map(|m| match m {
                        Message::Tool { call_id, text, .. } => {
                            text.len() + providers.get(call_id).map_or(call_id.len(), String::len)
                        }
                        Message::User { text } | Message::Context { text, .. } => text.len(),
                        Message::Assistant { .. } => 0,
                    })
                    .map(|bytes| (bytes as f64 / 4.0).ceil())
                    .sum();
                last_total + after
            }
            _ => 0.0,
        };
        obj([("tokens", Value::from(tokens)), ("window", Value::from(window))])
    }

    /// core/src/compact.rs: the compaction, once the hook's `when` holds (Codex's count, `count`, at 90% of the
    /// window).
    fn codex_compact(&mut self, input: &Value) -> Result<Value, HostError> {
        let w = input.get("with").cloned().unwrap_or(Value::Null);
        let num = |k: &str, d: f64| w.get(k).and_then(Value::as_f64).unwrap_or(d);
        let active = input.get("tokens").and_then(Value::as_f64).unwrap_or(0.0);
        let context: Vec<Message> = input
            .get("context")
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .filter_map(Message::from_value)
            .collect();
        let prompt = w.get_str("prompt").unwrap_or("").to_owned();
        let prefix = w.get_str("summary_prefix").unwrap_or("").to_owned();
        let max_user = num("user_message_max_tokens", 20000.0) as usize;
        let system = self.last_request.as_ref().map(|r| r.system.clone()).unwrap_or_default();
        let mut messages = context.clone();
        messages.push(Message::User { text: prompt });
        let req = Request { system, tools: Vec::new(), messages, params: None };
        // compact.rs run_compact_task_inner_impl: every error is retried (up to stream_max_retries, a 5xx after
        // its transport retries), the same request each time; an overflow reported in the stream
        // (`response.failed` context_length_exceeded) drops the oldest history item instead. Items of failed attempts
        // still enter the history (drain_to_completed), which matters only for the summary's fallback.
        let mut drop_first = 0usize;
        let mut arrived: Vec<Value> = Vec::new();
        self.failures = 0;
        self.http_streak = 0;
        let st = loop {
            let st = self.attempt(&req, &Kind::Compaction { drop_first }, "compaction")?;
            arrived.extend(st.items.iter().cloned());
            match &st.end {
                End::Completed => break st,
                End::Failed(code) if code == "context_length_exceeded" => {
                    drop_first += 1;
                    self.failures = 0;
                    continue;
                }
                End::Http(status, _) if retryable_status(*status) => self.count_http(),
                _ => {
                    self.http_streak = 0;
                    self.failures += 1;
                }
            }
            if self.failures > MAX_RETRIES {
                // the turn ends before its next request (Fausth 0.7.3 `end` on `pre_request`, SPEC-DIFF X6)
                let text = format!("the compaction failed ({}): Codex's turn ends", crate::wire::finish_text(&st.end));
                return Ok(decision(obj([("decision", s("end")), ("text", s(&text))])));
            }
        };
        self.failures = 0;
        self.http_streak = 0;
        self.last_total_tokens = st.usage.as_ref().and_then(|u| u.get("total_tokens")).and_then(Value::as_f64);
        // the summary: the last assistant message in the history once the compaction's items are in it
        let mut summary = String::new();
        for it in arrived.iter().rev() {
            if it.get_str("type") == Some("message") && it.get_str("role") == Some("assistant") {
                let t: String = it
                    .get("content")
                    .and_then(Value::as_array)
                    .into_iter()
                    .flatten()
                    .filter_map(|p| p.get_str("text"))
                    .collect();
                if !t.trim().is_empty() {
                    summary = t;
                    break;
                }
            }
        }
        if summary.is_empty() {
            summary = last_assistant_text(&context);
        }
        let summary_text = format!("{prefix}\n{summary}");
        // the user's own messages, newest first up to `max_user` tokens (ids kept), then the summary
        let mut users: Vec<(String, String)> = Vec::new(); // (key, text)
        for m in &context {
            if let Message::User { text } = m {
                match self.wire.joined.get(text) {
                    Some(parts) => {
                        for p in parts {
                            if let Part::User { key, text } = p {
                                users.push((key.clone(), text.clone()));
                            }
                        }
                    }
                    None if text.starts_with(&format!("{prefix}\n")) => {}
                    None => users.push((format!("user:{text}"), text.clone())),
                }
            }
        }
        let mut kept = Vec::new();
        let mut remaining = max_user;
        for (key, text) in users.iter().rev() {
            if remaining == 0 {
                break;
            }
            let tokens = text.len().div_ceil(4);
            if tokens <= remaining {
                kept.push(Part::User { key: key.clone(), text: text.clone() });
                remaining -= tokens;
            } else {
                kept.push(Part::User { key: key.clone(), text: truncate_tokens(text, remaining) });
                break;
            }
        }
        kept.reverse();
        self.wire.window += 1;
        let window = self.wire.window;
        kept.push(Part::Summary { window, text: summary_text });
        let joined: Vec<String> = kept
            .iter()
            .map(|p| match p {
                Part::User { text, .. } | Part::Summary { text, .. } => text.clone(),
            })
            .collect();
        let joined = joined.join("\n\n");
        self.wire.joined.insert(joined.clone(), kept);
        self.compactions.push(format!(
            "compaction before the next request: {active} tokens by Codex's count (the hook's when held), summary {} chars, window {window}",
            summary.len()
        ));
        Ok(decision(obj([
            ("decision", s("replace_context")),
            ("text", s(&joined)),
            ("keep", Value::from(0u64)),
            ("wrap", Value::Bool(false)),
        ])))
    }

    /// Take the pending call these arguments belong to (the engine hands the host a tool and its arguments).
    fn take(&mut self, tool: &str, args: &Value) -> Option<String> {
        let c = canon(args);
        let i = self.pending.iter().position(|(t, a, _)| t == tool && a.as_ref().is_some_and(|a| canon(a) == c))?;
        Some(self.pending.remove(i).2)
    }
}

pub const MAX_RETRIES: u32 = 5; // stream_max_retries (model-provider-info)

fn retryable_status(status: u16) -> bool {
    status == 429 || status >= 500 || status == 0
}

/// `response.failed` codes Codex doesn't retry (codex-api/src/sse/responses.rs, protocol error.rs).
fn fatal_code(code: &str) -> bool {
    matches!(
        code,
        "context_length_exceeded" | "insufficient_quota" | "usage_not_included" | "invalid_prompt" | "cyber_policy"
    )
}

/// Engine call id → the provider's call id, from an assistant message's skeleton (calls in order).
fn provider_ids(m: &Message) -> std::collections::HashMap<String, String> {
    let mut out = std::collections::HashMap::new();
    if let Message::Assistant { tool_calls, reasoning_opaque, .. } = m {
        let ids: Vec<String> = reasoning_opaque
            .as_ref()
            .and_then(|o| o.get("data"))
            .and_then(|d| d.get("items"))
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .filter(|i| i.get_str("type") == Some("function_call"))
            .filter_map(|i| i.get_str("call_id").map(str::to_owned))
            .collect();
        for (c, p) in tool_calls.iter().zip(ids) {
            out.insert(c.call_id.clone(), p);
        }
    }
    out
}

/// The text of the last assistant message item in the context (its skeleton's last message part).
fn last_assistant_text(context: &[Message]) -> String {
    for m in context.iter().rev() {
        if let Message::Assistant { text, reasoning_opaque, .. } = m {
            let items = reasoning_opaque
                .as_ref()
                .and_then(|o| o.get("data"))
                .and_then(|d| d.get("items"))
                .and_then(Value::as_array)
                .cloned()
                .unwrap_or_default();
            let mut at = 0usize;
            let mut last = String::new();
            for it in items.iter().filter(|i| i.get_str("type") == Some("message")) {
                let mut t = String::new();
                for p in it.get("parts").and_then(Value::as_array).into_iter().flatten() {
                    let n = p.get("len").and_then(Value::as_f64).unwrap_or(0.0) as usize;
                    t.push_str(text.get(at..at + n).unwrap_or(""));
                    at += n;
                }
                if !t.trim().is_empty() {
                    last = t;
                }
            }
            if !last.is_empty() {
                return last;
            }
        }
    }
    String::new()
}

/// utils/string truncate_text with a token budget (4 bytes a token): the first and last halves of the budget on
/// character boundaries, `…<n> tokens truncated…` between (n = removed bytes / 4, rounded up). Not provoked offline.
fn truncate_tokens(text: &str, tokens: usize) -> String {
    let budget = tokens * 4;
    if text.len() <= budget {
        return text.to_owned();
    }
    let half = budget / 2;
    let mut head = half;
    while !text.is_char_boundary(head) {
        head -= 1;
    }
    let mut tail = text.len() - (budget - half);
    while !text.is_char_boundary(tail) {
        tail += 1;
    }
    let removed = tail - head;
    format!("{}…{} tokens truncated…{}", &text[..head], removed.div_ceil(4), &text[tail..])
}

impl<T: Transport> Host for CodexHost<T> {
    fn user(&mut self) -> Result<Option<String>, HostError> {
        Ok(self.task.take())
    }

    fn model(&mut self, request: &Request) -> Result<Value, HostError> {
        self.last_request = Some(request.clone());
        let (st, attempts) = self.exchange(request, "turn")?;
        self.last_completed = st.end == End::Completed;
        if let Some(t) = st.usage.as_ref().and_then(|u| u.get("total_tokens")).and_then(Value::as_f64) {
            if self.last_completed {
                self.last_total_tokens = Some(t);
            }
        }
        let resp = with_attempts(to_engine(&st), &attempts);
        self.pending = resp
            .get("tool_calls")
            .and_then(Value::as_array)
            .into_iter()
            .flatten()
            .map(|c| {
                (
                    c.get_str("tool").unwrap_or("").to_owned(),
                    if c.get("malformed").is_some() { None } else { c.get("args").cloned() },
                    c.get_str("call_id").unwrap_or("").to_owned(),
                )
            })
            .collect();
        Ok(resp)
    }

    fn call(&mut self, id: &str, input: &Value) -> Result<Value, HostError> {
        match id {
            "codex_context" => return self.codex_context(input),
            "codex_stream" => return Ok(self.codex_stream(input)),
            "codex_compact" => return self.codex_compact(input),
            _ => {}
        }
        let Some(call_id) = self.take(id, input) else {
            return Err(HostError::Infra(format!("no pending call of {id} with these arguments")));
        };
        if let Some(stub) = &self.tool_stub {
            return Ok(obj([("ok", Value::Bool(true)), ("result", s(stub))]));
        }
        match self.transport.output(&call_id) {
            Some(text) => Ok(obj([("ok", Value::Bool(true)), ("result", s(&text))])),
            None => Err(HostError::End(format!(
                "no recorded output for {call_id}: Codex's run ended before its next request"
            ))),
        }
    }

    fn tokens(&mut self, input: &Value) -> Option<Value> {
        Some(self.count(input))
    }

    /// The values the engine fills the hooks' `with` strings with when they fire (§2.1).
    fn host_values(&mut self) -> Option<Map> {
        Some(self.values.clone())
    }
}
