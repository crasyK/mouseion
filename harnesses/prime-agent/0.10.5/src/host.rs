//! The host: Prime Agent's request loop around Fausth's engine. The model is reached through a `Transport` (replay: a
//! recording; live: HTTP); the handlers of harness.yaml are Prime's logic, ported from its Rust source (MIT,
//! (c) 2025-2026 Prime Intellect Ltd.; a port of the Prime Agent TypeScript product, (c) 2025 Mario Zechner):
//! session_engine/auto_retry.rs (retries), pa-ai json_parse.rs and pa-agent validation.rs (arguments),
//! bash_notices.rs (harness messages), pa-cli print_boundary.rs (the turn boundary, boundary.rs).

use crate::boundary::{self, Assistant, Entry, Msg};
use mouseion_lib::harness::{allow, decision};
use mouseion_lib::json::{obj, s};
use crate::partial_json::parse_streaming_json;
use crate::validation;
use crate::wire::{parse_stream, to_engine, turn_body, Config, Kind, Reply};
use fausth::value::{canon, parse_json, Map, Value};
use fausth::{Host, HostError, Message, Request, ToolSpec};
use serde_json::Value as J;
use std::collections::HashMap;

/// A recorded or received answer.
pub struct Answer {
    pub status: u16,
    pub text: String,
}

/// Where requests go.
pub trait Transport {
    fn send(&mut self, kind: Kind, body: &str) -> Result<Answer, HostError>;
    /// The tool output Prime sent for a provider call id (replay: from the next request that carries it).
    fn output(&mut self, call_id: &str) -> Option<String>;
    /// The next agent-turn request still to come (replay), to read a harness message from.
    fn next_turn(&self) -> Option<Value>;
    /// Whether Prime marked the result of the n-th call (1-based, in session order) as an error (replay: from the
    /// recorded refine requests' conversation, `[Tool result (python_repl, error) #n]`).
    fn error_flag(&self, _index: usize) -> Option<bool> {
        None
    }
}

/// Provider retries in print mode: none. auto_retry.rs (3 retries, base 2 s) runs only in the daemon's turn engine
/// (pa-daemon agent_engine/turn/model.rs); the print run's stream fails at the first error (static check s11-retry).
const MAX_RETRIES: u32 = 0;

pub struct PrimeHost<T: Transport> {
    pub cfg: Config,
    pub transport: T,
    pub values: Map,
    pub task: Option<String>,
    /// python_repl's input schema, as Prime's validator reads it.
    schema: J,
    /// For each reply given to the engine, in order: the field its reasoning streamed in, its usage total.
    fields: Vec<Option<String>>,
    totals: Vec<Option<u64>>,
    /// The arguments Prime keeps for each call (its stream parser's result), by provider id; the call's ordinal.
    call_args: HashMap<String, serde_json::Map<String, J>>,
    call_index: HashMap<String, usize>,
    /// The last reply's calls not yet run: (tool, provider id, the arguments as the engine will run them).
    pending: Vec<(String, String, String)>,
    /// Results the tool pack gave: provider id → error flag.
    executed: HashMap<String, bool>,
    /// Harness messages the host added (they are custom messages in Prime's session).
    steered: Vec<String>,
    boundary_done: bool,
    pub tool_stub: Option<String>,
    pub notes: Vec<String>,
}

impl<T: Transport> PrimeHost<T> {
    pub fn new(cfg: Config, transport: T, values: Map, task: String, schema: J) -> Self {
        PrimeHost {
            cfg,
            transport,
            values,
            task: Some(task),
            schema,
            fields: Vec::new(),
            totals: Vec::new(),
            call_args: HashMap::new(),
            call_index: HashMap::new(),
            pending: Vec::new(),
            executed: HashMap::new(),
            steered: Vec::new(),
            boundary_done: false,
            tool_stub: None,
            notes: Vec::new(),
        }
    }

    /// One agent turn: a failed attempt that may be retried is sent again with the same body, `MAX_RETRIES` times
    /// (0 in print mode: the comparison stays as the daemon's policy reads).
    #[allow(clippy::absurd_extreme_comparisons)]
    fn exchange(&mut self, body: &str) -> Result<Reply, HostError> {
        let mut retries = 0;
        loop {
            let ans = self.transport.send(Kind::Turn, body)?;
            let r = parse_stream(ans.status, &ans.text);
            if r.error.is_none() || !r.retryable || retries >= MAX_RETRIES {
                return Ok(r);
            }
            retries += 1;
        }
    }

    /// The `arguments` pre_check hook: Prime's argument pipeline (see harness.yaml).
    fn arguments(&self, input: &Value) -> Value {
        let call = input.get("call").cloned().unwrap_or(Value::Null);
        let engine_args = call.get("args").cloned().unwrap_or(Value::Null);
        let malformed = call.get_str("malformed");
        let text = match (malformed, call.get_str("raw")) {
            (Some(m), _) => m.to_owned(),
            (None, Some(r)) => r.to_owned(),
            (None, None) => canon(&engine_args),
        };
        let stored = match parse_streaming_json(Some(&text)) {
            J::Object(m) => J::Object(m),
            _ => J::Object(serde_json::Map::new()),
        };
        let coerced = validation::coerced(&self.schema, &stored);
        let to_f = |v: &J| parse_json(&serde_json::to_string(v).unwrap_or_default()).unwrap_or(Value::Null);
        let same = malformed.is_none() && canon(&engine_args) == canon(&to_f(&stored));
        let modify = |args: Value, shown: &str| {
            decision(obj([("decision", s("modify")), ("args", args), ("shown", s(shown))]))
        };
        // Prime's own check after coercing (`check_arguments: none`, SPEC-DIFF P5): a call it refuses gets its
        // message. `reject` when the model's text stays the call's; a repaired text goes back as Prime wrote it
        // (`modify`, shown: modified), and then the binding refuses the call (`call`).
        let tool = call.get_str("tool").unwrap_or("python_repl");
        if let Err(text) = validation::validate_tool_arguments(tool, &self.schema, &stored) {
            return if same {
                decision(obj([("decision", s("reject")), ("text", s(&text))]))
            } else {
                modify(to_f(&stored), "modified")
            };
        }
        match (same, coerced == stored) {
            (true, true) => allow(),
            (true, false) => modify(to_f(&coerced), "model"),
            (false, _) => modify(to_f(&coerced), "modified"),
        }
    }

    /// The session's entries for the turn boundary (boundary.rs), from the conversation the engine renders.
    fn entries(&self, context: &[Message], failed: Option<&Reply>) -> Vec<Entry> {
        // the header, model_change, thinking_level_change, service_tier_change
        let mut out = vec![Entry::Other, Entry::Other, Entry::Other, Entry::Other];
        let mut users = 0;
        let mut k = 0;
        for m in context {
            match m {
                Message::Context { text, .. } => out.push(Entry::Custom { text: text.clone(), digest: true }),
                Message::User { text } => {
                    users += 1;
                    if users > 1 && self.steered.contains(text) {
                        out.push(Entry::Custom { text: text.clone(), digest: false });
                    } else {
                        out.push(Entry::Message(Msg::User(text.clone())));
                    }
                }
                Message::Assistant { text, tool_calls, reasoning, .. } => {
                    let calls = tool_calls
                        .iter()
                        .map(|c| {
                            let args = self.call_args.get(&c.call_id).cloned().unwrap_or_else(|| {
                                match parse_streaming_json(Some(&c.text())) {
                                    J::Object(m) => m,
                                    _ => serde_json::Map::new(),
                                }
                            });
                            (c.call_id.clone(), c.tool.clone(), args)
                        })
                        .collect();
                    out.push(Entry::Message(Msg::Assistant(Assistant {
                        text: text.clone(),
                        thinking: reasoning.clone().unwrap_or_default(),
                        calls,
                        total: self.totals.get(k).cloned().flatten(),
                        failed: false,
                    })));
                    k += 1;
                }
                Message::Tool { call_id, tool, text, .. } => {
                    let is_error = self.executed.get(call_id).copied().unwrap_or(true);
                    out.push(Entry::Message(Msg::ToolResult {
                        call_id: call_id.clone(),
                        name: tool.clone(),
                        text: text.clone(),
                        is_error,
                    }));
                }
            }
        }
        if let Some(r) = failed {
            let calls = r
                .calls
                .iter()
                .map(|(id, name, raw)| {
                    let args = match parse_streaming_json(Some(raw)) {
                        J::Object(m) => m,
                        _ => serde_json::Map::new(),
                    };
                    (id.clone(), name.clone(), args)
                })
                .collect();
            out.push(Entry::Message(Msg::Assistant(Assistant {
                text: r.text.clone(),
                thinking: r.thinking.clone(),
                calls,
                total: None,
                failed: true,
            })));
        }
        out
    }

    /// Prime's turn boundary after the run settles (boundary.rs), once.
    fn boundary(&mut self, context: &[Message], failed: Option<&Reply>) -> Result<(), HostError> {
        if self.boundary_done {
            return Ok(());
        }
        self.boundary_done = true;
        let entries = self.entries(context, failed);
        let turns = entries
            .iter()
            .filter(|e| matches!(e, Entry::Message(Msg::Assistant(a)) if !a.failed))
            .count() as u32;
        let cfg = self.cfg.clone();
        let transport = &mut self.transport;
        let mut send = |kind: Kind, body: String| -> Result<Reply, HostError> {
            let ans = transport.send(kind, &body)?;
            Ok(parse_stream(ans.status, &ans.text))
        };
        let out = boundary::run(&cfg, &entries, turns, &mut send)?;
        self.notes.extend(out.notes.into_iter().map(|n| format!("turn boundary: {n}")));
        Ok(())
    }

    /// A harness message waiting before the next request (replay: the recorded next turn request carries one user
    /// message more than the copy's request would, after the copy's last message).
    fn harness_message(&self, input: &Value) -> Option<String> {
        let next = self.transport.next_turn()?;
        let req = request_of(input)?;
        let mine = parse_json(&turn_body(&self.cfg, &req, &self.fields)).ok()?;
        let a = mine.get("messages").and_then(Value::as_array)?;
        let b = next.get("messages").and_then(Value::as_array)?;
        // the developer message aside (a stop hook's input carries no system prompt)
        if a.is_empty() || b.len() != a.len() + 1 || b[1..a.len()] != a[1..] {
            return None;
        }
        let last = b.last()?;
        if last.get_str("role") != Some("user") {
            return None;
        }
        let parts = last.get("content").and_then(Value::as_array)?;
        Some(parts.iter().filter_map(|p| p.get_str("text")).collect::<Vec<_>>().join(""))
    }
}

/// The request a hook input describes: its context, and `system` and `tools` (pre_request) or the host's.
fn request_of(input: &Value) -> Option<Request> {
    let messages =
        input.get("context")?.as_array()?.iter().map(Message::from_value).collect::<Option<Vec<Message>>>()?;
    let tools = input
        .get("tools")
        .and_then(Value::as_array)
        .map(|t| {
            t.iter()
                .map(|t| ToolSpec {
                    name: t.get_str("name").unwrap_or_default().to_owned(),
                    description: t.get_str("description").unwrap_or_default().to_owned(),
                    input: t.get("input").cloned().unwrap_or(Value::Null),
                })
                .collect()
        })
        .unwrap_or_default();
    Some(Request { system: input.get_str("system").unwrap_or_default().to_owned(), tools, messages, params: None })
}

fn context_of(input: &Value) -> Vec<Message> {
    input.get("context").and_then(Value::as_array).into_iter().flatten().filter_map(Message::from_value).collect()
}

impl<T: Transport> Host for PrimeHost<T> {
    fn user(&mut self) -> Result<Option<String>, HostError> {
        Ok(self.task.take())
    }

    fn model(&mut self, request: &Request) -> Result<Value, HostError> {
        let body = turn_body(&self.cfg, request, &self.fields);
        let r = self.exchange(&body)?;
        self.fields.push(r.thinking_field.clone());
        self.totals.push(if r.error.is_some() { None } else { r.total_tokens() });
        self.pending.clear();
        let resp = to_engine(&r);
        for (id, name, raw) in &r.calls {
            let stored = match parse_streaming_json(Some(raw)) {
                J::Object(m) => m,
                _ => serde_json::Map::new(),
            };
            let n = self.call_index.len() + 1;
            self.call_index.insert(id.clone(), n);
            let coerced = validation::coerced(&self.schema, &J::Object(stored.clone()));
            let f = parse_json(&serde_json::to_string(&coerced).unwrap_or_default()).unwrap_or(Value::Null);
            self.pending.push((name.clone(), id.clone(), canon(&f)));
            self.call_args.insert(id.clone(), stored);
        }
        if r.error.is_some() {
            self.notes.push(format!("reply {} failed: {}", self.fields.len(), r.error.clone().unwrap_or_default()));
        }
        Ok(resp)
    }

    fn call(&mut self, id: &str, input: &Value) -> Result<Value, HostError> {
        match id {
            "pa_arguments" => return Ok(self.arguments(input)),
            "pa_steer" => {
                return Ok(decision(match self.harness_message(input) {
                    Some(text) => {
                        self.steered.push(text.clone());
                        obj([("decision", s("add_context")), ("text", s(&text)), ("wrap", Value::Bool(false))])
                    }
                    None => obj([("decision", s("allow"))]),
                }));
            }
            "pa_wake" => {
                let mut with_reply = input.clone();
                // the request a wake would answer: this context (it ends with the final answer)
                if let Value::Object(m) = &mut with_reply {
                    m.insert("system", s(""));
                }
                return Ok(decision(match self.harness_message(&with_reply) {
                    Some(text) => {
                        self.steered.push(text.clone());
                        obj([("decision", s("continue")), ("text", s(&text)), ("wrap", Value::Bool(false))])
                    }
                    None => obj([("decision", s("allow"))]),
                }));
            }
            "pa_boundary" => {
                self.boundary(&context_of(input), None)?;
                return Ok(allow());
            }
            "pa_reply" => {
                let reply = input.get("reply");
                let Some(failure) = reply.and_then(|r| r.get_str("failure")) else {
                    return Ok(allow());
                };
                let failed = Reply {
                    text: reply.and_then(|r| r.get_str("text")).unwrap_or("").to_owned(),
                    thinking: reply.and_then(|r| r.get_str("reasoning")).unwrap_or("").to_owned(),
                    ..Reply::default()
                };
                self.boundary(&context_of(input), Some(&failed))?;
                return Ok(decision(obj([
                    ("decision", s("end")),
                    ("text", s(&format!("the reply failed after Prime's retries ({failure}); the run ends"))),
                ])));
            }
            _ => {}
        }
        // python_repl: arguments Prime's validator refuses (repaired ones the pre_check hook let through) get its
        // message as the call's error
        let args: J = serde_json::from_str(&canon(input)).unwrap_or(J::Null);
        if let Err(text) = validation::validate_tool_arguments(id, &self.schema, &args) {
            let coerced = validation::coerced(&self.schema, &args);
            let c = canon(&parse_json(&serde_json::to_string(&coerced).unwrap_or_default()).unwrap_or(Value::Null));
            if let Some(i) = self.pending.iter().position(|(t, _, a)| t == id && *a == c) {
                self.pending.remove(i);
            }
            return Ok(obj([("ok", Value::Bool(false)), ("error", s(&text))]));
        }
        // python_repl: the pending call these arguments belong to
        let c = canon(input);
        let Some(i) = self.pending.iter().position(|(t, _, a)| t == id && *a == c) else {
            return Err(HostError::Infra(format!("no pending call of {id} with these arguments")));
        };
        let (_, call_id, _) = self.pending.remove(i);
        if let Some(stub) = &self.tool_stub {
            self.executed.insert(call_id, false);
            return Ok(obj([("ok", Value::Bool(true)), ("result", s(stub))]));
        }
        let index = self.call_index.get(&call_id).copied().unwrap_or(0);
        let is_error = self.transport.error_flag(index).unwrap_or(false);
        match self.transport.output(&call_id) {
            Some(text) => {
                self.executed.insert(call_id, is_error);
                Ok(if is_error {
                    obj([("ok", Value::Bool(false)), ("error", s(&text))])
                } else {
                    obj([("ok", Value::Bool(true)), ("result", s(&text))])
                })
            }
            None => Err(HostError::End(format!(
                "no recorded output for {call_id}: Prime's run ended before its next request"
            ))),
        }
    }

    /// The values the engine fills the hooks' `with` strings with when they fire (§2.1).
    fn host_values(&mut self) -> Option<Map> {
        Some(self.values.clone())
    }
}
