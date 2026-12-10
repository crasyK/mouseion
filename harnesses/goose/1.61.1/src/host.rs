//! The host: Goose's request loop around Fausth's engine. The model is reached through a `Transport` (replay: a
//! recording; live: HTTP); the handlers' bindings are Goose's logic (src/goose.rs, ported from its source v1.61.1,
//! Apache-2.0, Copyright the goose authors / AAIF): the provider's retries (oi-kit-provider-types retry.rs,
//! goose agents/reply_parts.rs), the turn context (agents/moim.rs, state_machine/inference_preparation.rs),
//! in-thread compaction (oi-kit-agent compaction/), argument and name repair (ops_llm.rs `prepare_tool_requests`),
//! empty and thinking-only replies (oi-kit-agent empty_response.rs, state_machine/ops_thinking_recovery.rs).

use crate::goose;
use mouseion_lib::harness::{allow, decision, with_attempts};
use mouseion_lib::json::{obj, s};
use crate::wire::{parse_stream, CallText, Stream, Wire};
use fausth::value::{canon, parse_json, Map, Value};
use fausth::{Host, HostError, Message, Request, ToolSpec};

/// A recorded or received answer; `status: None` when none ever arrived (Goose hung up first, or the trial ended).
pub struct Answer {
    pub status: Option<u16>,
    pub text: String,
    /// Live: a chunked body cut short (reqwest would report it). Replay: never; a break the recorder saw reached Goose
    /// as a clean end of its HTTP/1.0 body (src/replay.rs).
    pub broken: bool,
}

/// Where requests go. `peek` is the recorded request the next `send` is compared with (replay).
pub trait Transport {
    fn peek(&self) -> Option<&Value>;
    fn send(&mut self, what: &str, body: &str) -> Result<Answer, HostError>;
    /// The tool result Goose sent for a provider call id (replay: from the next request that carries it).
    fn output(&mut self, call_id: &str) -> Option<String>;
    /// Replay: whether Goose's next request is its compaction request (the trigger counts tool results with a local
    /// tokenizer the rebuild doesn't have: NOTES.md gap 8). Live: `None`.
    fn compacts_next(&self) -> Option<bool>;
    /// Replay: whether Goose sent another request (an empty reply after tool results ends the run only when they
    /// all succeeded, which only Goose's tools know: NOTES.md gap 9). Live: `None`.
    fn continues(&self) -> Option<bool>;
}

/// One call of the last reply, as Goose stored it.
struct Pending {
    call_id: String,
    /// The name Goose runs it under (after `recover_mangled_tool_name`).
    tool: String,
    /// Canonical forms of the arguments the engine may call the tool with (the model's, then Goose's repaired ones).
    args: Vec<String>,
}

pub struct GooseHost<T: Transport> {
    pub wire: Wire,
    pub transport: T,
    pub values: Map,
    pub task: String,
    asked: bool,
    pending: Vec<Pending>,
    /// The last reply as Goose read it (for the stop and pre_check hooks).
    last: Stream,
    /// `session.usage.total_tokens`: the last reply's reported total (cleared by a compaction).
    total_tokens: Option<f64>,
    /// The model replied since the last compaction (`replied_since_last_summary`).
    replied_since_summary: bool,
    /// Response-recovery messages since the last reply with an answer (`response_recovery_attempts`).
    recoveries: u32,
    /// The todo extension's content.
    notes: String,
    /// The tools of the run, with their schemas (for coercion and name recovery).
    tools: Vec<ToolSpec>,
    /// Live: tools are stubs; `--no-tools` answers every call with one text.
    pub tool_stub: Option<String>,
    pub notes_log: Vec<String>,
    /// The attempts of the current request sent again (Fausth 0.7.3 `attempts`).
    again: Vec<String>,
    pub compactions: usize,
}

/// Goose's provider retries (retry.rs): 3 retries of the same body (4 attempts) for any status but 401, 402, 403
/// and a context-length error (the binary: four 5xx answers and Goose exits 1, checks/scenarios/s4b-http-fail);
/// then (reply_parts.rs) up to 3 more rounds when the stream fails before its first item.
const PROVIDER_ATTEMPTS: u32 = 4;
const STREAM_ROUNDS: u32 = 4;

impl<T: Transport> GooseHost<T> {
    pub fn new(wire: Wire, transport: T, values: Map, task: String) -> Self {
        GooseHost {
            wire,
            transport,
            values,
            task,
            asked: false,
            pending: Vec::new(),
            last: Stream::default(),
            total_tokens: None,
            replied_since_summary: true,
            recoveries: 0,
            notes: String::new(),
            tools: Vec::new(),
            tool_stub: None,
            notes_log: Vec::new(),
            again: Vec::new(),
            compactions: 0,
        }
    }

    fn note(&mut self, n: String) {
        self.notes_log.push(n);
    }

    /// One request until Goose keeps an answer or gives up: the response (§14), with `failure` when Goose ends.
    fn exchange(&mut self, what: &str, req: &Request) -> Result<(Value, Stream), HostError> {
        self.again.clear();
        let mut round = 0;
        loop {
            round += 1;
            let mut attempt = 0;
            let why = loop {
                attempt += 1;
                let rec = self.transport.peek().cloned();
                let body = self.wire.body(req, rec.as_ref());
                let ans = self.transport.send(what, &body)?;
                let Some(status) = ans.status else {
                    return Err(HostError::End("no answer was recorded for this request (the trial ended)".into()));
                };
                if status == 200 {
                    let st = parse_stream(&ans.text);
                    let started = !st.text.is_empty() || !st.reasoning.is_empty() || !st.calls.is_empty();
                    if let Some(e) = &st.error {
                        // an error in the stream: after the first item the partial reply is kept and the run ends
                        if started {
                            return Ok((failed_stream(&st, &format!("stream error: {e}")), st));
                        }
                        break (true, format!("stream error: {e}"));
                    }
                    if ans.broken && !st.done {
                        if started {
                            return Ok((failed_stream(&st, "the stream broke off"), st));
                        }
                        break (true, "the stream broke off before its first item".into());
                    }
                    return Ok((self.keep(&st), st));
                }
                let text = ans.text.to_lowercase();
                let context = status == 413
                    || (status == 400
                        && [
                            "context length",
                            "context_length",
                            "maximum context",
                            "too many tokens",
                            "prompt is too long",
                        ]
                        .iter()
                        .any(|m| text.contains(m)));
                if context {
                    return Err(HostError::End(format!(
                        "HTTP {status}: Goose would compact with a standalone summary request (not built: NOTES.md gap 7)"
                    )));
                }
                if [401, 402, 403].contains(&status) {
                    return Ok((failed(&format!("http {status}")), Stream::default()));
                }
                if attempt >= PROVIDER_ATTEMPTS {
                    break (false, format!("HTTP {status}"));
                }
                self.note(format!("{what} request sent again (HTTP {status})"));
                self.again.push(format!("{what}: HTTP {status}, sent again"));
            };
            let (transient, why) = why;
            if !transient || round >= STREAM_ROUNDS {
                return Ok((failed(&format!("retries spent: {why}")), Stream::default()));
            }
            self.note(format!("{what} request sent again ({why})"));
            self.again.push(format!("{what}: {why}, sent again"));
        }
    }

    /// The reply Goose keeps: texts, calls (with the arguments Goose made of them), usage; how each call goes back.
    fn keep(&mut self, st: &Stream) -> Value {
        if let Some(t) = st.usage.as_ref().and_then(|u| u.get("total_tokens")).and_then(Value::as_f64) {
            self.total_tokens = Some(t);
        }
        self.replied_since_summary = true;
        let length = st.finish.as_deref() == Some("length");
        let advertised: Vec<(&str, Option<&str>)> =
            self.tools.iter().map(|t| (t.name.as_str(), goose::tool_owner(&t.name))).collect();
        let mut calls = Vec::new();
        self.pending.clear();
        for (id, name, raw) in st.calls.values() {
            let mut c = Map::new();
            c.insert("tool", s(name));
            c.insert("call_id", s(id));
            match goose::call_arguments(name, id, raw, length) {
                Ok(parsed) => {
                    let tool = if advertised.iter().any(|(n, _)| n == name) {
                        name.clone()
                    } else {
                        goose::recover_mangled_tool_name(name, &advertised).unwrap_or_else(|| name.clone())
                    };
                    let fin = match (parsed, self.tools.iter().find(|t| t.name == tool)) {
                        (serde_json::Value::Object(m), Some(t)) => {
                            let schema: serde_json::Value =
                                serde_json::from_str(&canon(&t.input)).unwrap_or(serde_json::Value::Null);
                            serde_json::Value::Object(goose::coerce_tool_arguments(m, &schema))
                        }
                        (v, _) => v,
                    };
                    let text = goose::to_text(&fin);
                    let mut forms = Vec::new();
                    match parse_json(raw) {
                        Ok(v) if v.as_object().is_some() => {
                            forms.push(canon(&v));
                            c.insert("args", v);
                            c.insert("raw", s(raw));
                        }
                        _ if raw.is_empty() => {
                            c.insert("args", obj([]));
                        }
                        _ => {
                            c.insert("malformed", s(raw));
                            c.insert("parse_error", s(""));
                        }
                    }
                    if let Ok(v) = parse_json(&text) {
                        forms.push(canon(&v));
                    }
                    self.wire
                        .calls
                        .insert(id.clone(), CallText { name: goose::sanitize_function_name(&tool), arguments: text });
                    self.pending.push(Pending { call_id: id.clone(), tool, args: forms });
                }
                Err(msg) => {
                    c.insert("malformed", s(raw));
                    c.insert("parse_error", s(&msg));
                    self.wire
                        .calls
                        .insert(id.clone(), CallText { name: "unparseable_tool_call".into(), arguments: "{}".into() });
                }
            }
            calls.push(Value::Object(c));
        }
        let mut out = Map::new();
        out.insert("text", s(&st.text));
        if !calls.is_empty() {
            out.insert("tool_calls", Value::Array(calls));
        }
        if !st.reasoning.is_empty() {
            out.insert("reasoning", s(&st.reasoning));
        }
        if let Some(u) = &st.usage {
            out.insert("usage", u.clone());
        }
        out.insert("finish", s(st.finish.as_deref().unwrap_or("")));
        if !st.text.trim().is_empty() || !st.calls.is_empty() {
            self.recoveries = 0;
        }
        Value::Object(out)
    }

    /// `goose_turn_context`: the block, unless the turn's last turn context says the same.
    fn turn_context(&mut self, input: &Value) -> Value {
        let block = input.get("with").and_then(|w| w.get_str("block")).unwrap_or("").to_owned();
        if last_turn_context(&context(input)).as_deref() == Some(block.as_str()) {
            return allow();
        }
        decision(obj([("decision", s("add_context")), ("text", s(&block)), ("wrap", Value::Bool(false))]))
    }

    /// `goose_compact`: Goose's proactive in-band compaction.
    fn compact(&mut self, input: &Value) -> Result<Value, HostError> {
        let w = input.get("with").cloned().unwrap_or(Value::Null);
        let limit = w.get("token_limit").and_then(Value::as_f64).unwrap_or(225_000.0);
        let ctx = context(input);
        let by_rule = self.replied_since_summary && self.total_tokens.is_some_and(|t| t > limit) && ctx.len() > 2;
        let go = match self.transport.compacts_next() {
            Some(next) => {
                if next != by_rule {
                    self.note(format!(
                        "compaction trigger: Goose {} here, the reported total alone ({}) says {} (its tool-result estimate decides: gap 8)",
                        if next { "compacted" } else { "did not compact" },
                        self.total_tokens.map(|t| t.to_string()).unwrap_or_else(|| "none".into()),
                        by_rule
                    ));
                }
                next
            }
            None => {
                let fresh: usize = ctx
                    .iter()
                    .rev()
                    .take_while(|m| m.get_str("role") == Some("tool"))
                    .filter_map(|m| m.get_str("text"))
                    .map(|t| t.chars().count() / 4)
                    .sum();
                self.replied_since_summary && self.total_tokens.is_some_and(|t| t + fresh as f64 > limit)
            }
        };
        if !go {
            return Ok(allow());
        }
        let mut request = Request::from_value(&obj([
            ("system", input.get("system").cloned().unwrap_or(s(""))),
            ("tools", input.get("tools").cloned().unwrap_or(Value::Array(vec![]))),
            ("messages", Value::Array(ctx.clone())),
        ]))
        .ok_or_else(|| HostError::Infra("the pre_request input isn't a request".into()))?;
        request.messages.push(Message::User { text: w.get_str("request").unwrap_or("").to_owned() });
        // the compaction inference is prepared as any other: a changed turn context follows the instruction
        let block = w.get_str("block").unwrap_or("").to_owned();
        if last_turn_context(&ctx).as_deref() != Some(block.as_str()) {
            request.messages.push(Message::User { text: block });
        }
        let (resp, st) = self.exchange("compaction", &request)?;
        if resp.get("failure").is_some()
            || st.text.trim().is_empty()
            || !st.calls.is_empty()
            || st.finish.as_deref() == Some("length")
        {
            return Err(HostError::End(
                "the compaction reply is unusable: Goose falls back to a standalone summary request (not built: NOTES.md gap 7)"
                    .into(),
            ));
        }
        let summary = goose::summary_text(&st.text);
        // layout.rs: the summary, the fixed continuation, the task again, and the turn context as it now reads (the
        // binary: after a todo change in the compacting step, the new notes; checks/scenarios/s10-notes)
        let prompt =
            ctx.iter().rposition(|m| m.get_str("role") == Some("user") && m.get_str("text") == Some(&self.task));
        let mut messages = vec![
            obj([("role", s("user")), ("text", s(&summary))]),
            obj([("role", s("assistant")), ("text", s(w.get_str("continuation").unwrap_or("")))]),
        ];
        if let Some(i) = prompt {
            messages.push(obj([("keep", Value::Number(i as f64))]));
        }
        messages.push(obj([("role", s("user")), ("text", s(w.get_str("block").unwrap_or("")))]));
        self.total_tokens = None;
        self.replied_since_summary = false;
        self.compactions += 1;
        Ok(decision(obj([("decision", s("replace_context")), ("messages", Value::Array(messages))])))
    }

    /// `goose_hints`: a subfolder's hints join the system prompt. Which folders have hints is the task folder's state:
    /// replay reads it from Goose's next request, live doesn't look (NOTES.md gap 10).
    fn hints(&mut self, input: &Value) -> Value {
        let heading = input.get("with").and_then(|w| w.get_str("heading")).unwrap_or("").to_owned();
        let system = input.get_str("system").unwrap_or("").to_owned();
        let Some(next) = self
            .transport
            .peek()
            .and_then(|r| r.get("messages")?.as_array()?.first()?.get_str("content").map(str::to_owned))
        else {
            return allow();
        };
        if next == system || !next.starts_with(&system) || !next[system.len()..].starts_with(&heading) {
            return allow();
        }
        let n = context(input).len();
        let keep: Vec<Value> = (0..n).map(|i| obj([("keep", Value::Number(i as f64))])).collect();
        self.note(format!("subdirectory hints join the system prompt ({} characters)", next.len() - system.len()));
        decision(obj([("decision", s("replace_context")), ("messages", Value::Array(keep)), ("system", s(&next))]))
    }

    /// `goose_args`: the arguments Goose runs a call with, when they aren't the model's.
    fn args(&mut self, input: &Value) -> Value {
        let call = input.get("call").cloned().unwrap_or(Value::Null);
        let tool = call.get_str("tool").unwrap_or("");
        let raw = call.get_str("raw").or_else(|| call.get_str("malformed")).unwrap_or("");
        let length = self.last.finish.as_deref() == Some("length");
        let Ok(parsed) = goose::call_arguments(tool, "", raw, length) else { return allow() };
        let fin = match (parsed, self.tools.iter().find(|t| t.name == tool)) {
            (serde_json::Value::Object(m), Some(t)) => {
                let schema: serde_json::Value =
                    serde_json::from_str(&canon(&t.input)).unwrap_or(serde_json::Value::Null);
                serde_json::Value::Object(goose::coerce_tool_arguments(m, &schema))
            }
            (v, _) => v,
        };
        let text = goose::to_text(&fin);
        let Ok(args) = parse_json(&text) else { return allow() };
        let now = call.get("args").map(canon);
        if call.get("malformed").is_none() && now.as_deref() == Some(canon(&args).as_str()) {
            return allow();
        }
        decision(obj([("decision", s("modify")), ("args", args), ("shown", s("modified")), ("args_text", s(&text))]))
    }

    /// `goose_names`: calls under a mangled name run under the declared one.
    fn names(&mut self, input: &Value) -> Value {
        let calls =
            input.get("reply").and_then(|r| r.get("tool_calls")).and_then(Value::as_array).cloned().unwrap_or_default();
        let mut changed = false;
        let mut out = Vec::new();
        for c in &calls {
            let id = c.get_str("call_id").unwrap_or("");
            let tool = c.get_str("tool").unwrap_or("");
            let p = self.pending.iter().find(|p| p.call_id == id);
            let goose_name = p.map(|p| p.tool.as_str()).unwrap_or(tool);
            changed |= goose_name != tool;
            out.push(obj([("call_id", s(id)), ("tool", s(goose_name))]));
        }
        if !changed {
            return allow();
        }
        decision(obj([("decision", s("modify")), ("calls", Value::Array(out))]))
    }

    /// `goose_empty`: an empty or thinking-only reply.
    fn empty(&mut self, input: &Value) -> Value {
        let w = input.get("with").cloned().unwrap_or(Value::Null);
        let max = w.get("max_attempts").and_then(Value::as_f64).unwrap_or(3.0) as u32;
        let st = &self.last;
        if !st.calls.is_empty() || !st.text.trim().is_empty() || st.finish.as_deref() == Some("length") {
            return allow();
        }
        let thinking = !st.reasoning.is_empty() && !st.reasoning.trim().is_empty();
        let text = if thinking {
            w.get_str("thinking").unwrap_or("")
        } else {
            // EmptyResponseOperation: after successful tool results the run simply ends
            let ctx = context(input);
            let after_tools = ctx.iter().rev().nth(1).is_some_and(|m| m.get_str("role") == Some("tool"));
            let ends = match self.transport.continues() {
                Some(more) => !more,
                None => after_tools,
            };
            if after_tools && ends {
                return allow();
            }
            w.get_str("empty").unwrap_or("")
        };
        if self.recoveries >= max {
            self.note("Goose gives up after three recovery messages (the run ends)".into());
            return allow();
        }
        self.recoveries += 1;
        decision(obj([("decision", s("continue")), ("text", s(text)), ("wrap", Value::Bool(false))]))
    }

    /// Take the pending call these arguments belong to.
    fn take(&mut self, tool: &str, args: &Value) -> Option<Pending> {
        let c = canon(args);
        let i = self.pending.iter().position(|p| p.tool == tool && p.args.contains(&c))?;
        Some(self.pending.remove(i))
    }

    fn recorded(&mut self, call_id: &str) -> Option<String> {
        if let Some(stub) = &self.tool_stub {
            return Some(stub.clone());
        }
        self.transport.output(call_id)
    }

    fn refresh_values(&mut self) {
        let blank = self.notes.trim().is_empty();
        self.values.insert("GOOSE_NOTES", s(if blank { "" } else { &self.notes }));
        self.values.insert("GOOSE_NO_NOTES", s(if blank { "1" } else { "" }));
    }
}

/// The text of the context's last turn context.
fn last_turn_context(ctx: &[Value]) -> Option<String> {
    ctx.iter()
        .rev()
        .filter(|m| m.get_str("role") == Some("user"))
        .filter_map(|m| m.get_str("text"))
        .find(|t| t.starts_with("<turn-context>"))
        .map(str::to_owned)
}

fn context(input: &Value) -> Vec<Value> {
    input.get("context").and_then(Value::as_array).cloned().unwrap_or_default()
}


/// A response that failed (§14 `failure`): nothing arrived that Goose keeps.
fn failed(why: &str) -> Value {
    obj([("text", s("")), ("finish", s("error")), ("failure", s(why))])
}

fn failed_stream(st: &Stream, why: &str) -> Value {
    obj([("text", s(&st.text)), ("finish", s("error")), ("failure", s(why))])
}

impl<T: Transport> Host for GooseHost<T> {
    fn user(&mut self) -> Result<Option<String>, HostError> {
        if self.asked {
            return Ok(None);
        }
        self.asked = true;
        Ok(Some(self.task.clone()))
    }

    fn model(&mut self, request: &Request) -> Result<Value, HostError> {
        if self.tools.is_empty() {
            self.tools = request.tools.clone();
        }
        let (resp, st) = self.exchange("main", request)?;
        self.last = st;
        // the attempts sent again reach the log (Fausth 0.7.3 `attempts`)
        let again = std::mem::take(&mut self.again);
        Ok(with_attempts(resp, &again))
    }

    fn call(&mut self, id: &str, input: &Value) -> Result<Value, HostError> {
        match id {
            "goose_turn_context" => return Ok(self.turn_context(input)),
            "goose_compact" => return self.compact(input),
            "goose_reply" => {
                let failure = input.get("reply").and_then(|r| r.get_str("failure"));
                return Ok(match failure {
                    Some(f) => {
                        decision(obj([("decision", s("end")), ("text", s(&format!("Goose ends the run: {f}")))]))
                    }
                    None => allow(),
                });
            }
            "goose_names" => return Ok(self.names(input)),
            "goose_hints" => return Ok(self.hints(input)),
            "goose_args" => return Ok(self.args(input)),
            "goose_empty" => return Ok(self.empty(input)),
            _ => {}
        }
        // Goose checks no schema (`check_arguments: none`, NOTES.md gap 6): serde's message is the tool's result
        let Some(p) = self.take(id, input) else {
            return Err(HostError::Infra(format!("no pending call of {id} with these arguments")));
        };
        let text = self.recorded(&p.call_id).ok_or_else(|| {
            HostError::End(format!("no recorded result for {}: Goose's run ended before its next request", p.call_id))
        })?;
        // the todo extension keeps what it was given (shown in the next turn context)
        if id == "todo__todo_write" && text.starts_with("Updated (") {
            self.notes = input.get_str("content").unwrap_or("").to_owned();
            self.refresh_values();
        }
        let text = if text.is_empty() { "(empty result)".to_owned() } else { text };
        Ok(obj([("ok", Value::Bool(true)), ("result", s(&text))]))
    }

    fn host_values(&mut self) -> Option<Map> {
        self.refresh_values();
        Some(self.values.clone())
    }
}
