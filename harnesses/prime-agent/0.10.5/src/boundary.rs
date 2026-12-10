//! Prime Agent 0.10.5's turn boundary after a print-mode run settles (pa-cli/src/print_boundary.rs and
//! print_boundary/autorefine.rs): threshold compaction (pa-core session_engine/compaction.rs, compact_session.rs,
//! compact_session/prepare.rs, compaction_exec.rs, compaction_utils.rs), then the automatic /refine review and the
//! /refine plan (refinement/executor.rs, planner.rs, session_engine/refine.rs). Ported from the Rust source; the texts
//! are Prime's. Copyright (c) 2025-2026 Prime Intellect Ltd., MIT license; a port of the Prime Agent TypeScript
//! product, originally Copyright (c) 2025 Mario Zechner, MIT license.
//!
//! In a one-prompt print run nothing reads the new history (the process exits), so all of this is side requests: the
//! host makes them from the `stop` hook (or after a failed reply), and the engine's conversation stays as it was.

use crate::wire::{side_body, Config, Kind, Reply, SideUser};
use fausth::HostError;
use serde_json::{Map as JMap, Value as J};

const RESERVE_TOKENS: u64 = 16_384;
const KEEP_RECENT_TOKENS: u64 = 20_000;
const THRESHOLD_PERCENT: f64 = 95.0;
const HEADROOM_FLOOR: u64 = 4_096;
const TOOL_RESULT_MAX_CHARS: usize = 2_000;
const TOOL_RESULT_TAIL_CHARS: usize = 500;
const RECENT_STATE_ANCHOR_MAX_CHARS: usize = 2_000;
const REVIEW_MAX_OUTPUT_TOKENS: u64 = 4_096;
const REFINE_MAX_OUTPUT_TOKENS: u64 = 32_000;
const REFINE_CONTEXT_OVERHEAD_TOKENS: u64 = 1_024;

pub const SUMMARIZATION_SYSTEM_PROMPT: &str = "You are a context summarization assistant. Your task is to read a conversation between a user and an AI coding assistant, then produce a structured summary following the exact format specified.\n\nDo NOT continue the conversation. Do NOT respond to any questions in the conversation. ONLY output the structured summary.";
const SUMMARIZATION_PROMPT: &str = "The messages above are a conversation to summarize. Create a structured context checkpoint summary that another LLM will use to continue the work.\n\nUse this EXACT format:\n\n## Goal\n[What is the user trying to accomplish? Can be multiple items if the session covers different tasks.]\n\n## Constraints & Preferences\n- [Any constraints, preferences, or requirements mentioned by user]\n- [Or \"(none)\" if none were mentioned]\n\n## Progress\n### Done\n- [x] [Completed tasks/changes]\n\n### In Progress\n- [ ] [Current work]\n\n### Blocked\n- [Issues preventing progress, if any]\n\n## Outstanding Work\n- [Running subagents: name / task / status (recovery pointer: rlm.list_subagents())]\n- [Background bash handles: command / status (recovery: the [bash-done] notification; a lost handle cannot be re-awaited)]\n- [Active heartbeats and the goal: schedule / objective (recovery pointers: rlm_heartbeat.list() and goal.get())]\n- [Or \"(none)\" if nothing is in flight]\n\n## Key Decisions\n- **[Decision]**: [Brief rationale]\n\n## Next Steps\n1. [Ordered list of what should happen next]\n\n## Critical Context\n- [Any data, examples, or references needed to continue]\n- [Or \"(none)\" if not applicable]\n\nKeep each section concise. Preserve exact file paths, function names, and error messages.";
const KERNEL_PERSIST_SUMMARY_NOTE: &str = "Note: the Python kernel keeps running after this summary — every Python variable, import, and helper you defined stays available. The cells that defined them won't appear above, so record in the summary any names worth remembering so you reuse them instead of redefining them.";
const TURN_PREFIX_SUMMARIZATION_PROMPT: &str = "This is the PREFIX of a turn that was too large to keep. The SUFFIX (recent work) is retained.\n\nSummarize the prefix to provide context for the retained suffix:\n\n## Original Request\n[What did the user ask for in this turn?]\n\n## Early Progress\n- [Key decisions and work done in the prefix]\n\n## Outstanding Work\n- [Running subagents, background bash handles, active heartbeats/goal started in the prefix and still in flight; or \"(none)\"]\n\n## Context for Suffix\n- [Information needed to understand the retained recent work]\n\nBe concise. Focus on what's needed to understand the kept suffix.";
const SHORTER_SUMMARY_INSTRUCTION: &str = "Your previous summary was cut off at the output limit. Write a shorter summary that fits: keep every required section and compress the detail.";
const REVIEW_SYSTEM_PROMPT: &str = "You are Prime Agent's automatic /refine review gate.\n\nDecide whether this checkpoint should run /refine. Auto /refine writes local continual harness state by default, so approve when the trajectory contains evidence useful to this session's future turns.\nReject one-off noise, unsupported hypotheses, and transient tool outputs. Ask for global refinement only for durable cross-session lessons or explicitly project-qualified lessons likely to be reused in future sessions.\n\nReturn JSON only:\n{\n  \"shouldRefine\": true|false,\n  \"rationale\": \"short reason\",\n  \"instructions\": \"optional concise instructions for /refine if shouldRefine is true\"\n}";
const REFINEMENT_SYSTEM_PROMPT: &str = include_str!("refinement-system-prompt.txt");
const REFINEMENT_KINDS: [&str; 5] = ["prompt", "memory", "skill", "subagent", "factory"];

/// A session file entry as far as the boundary reads it (pa-types session FileEntry).
#[derive(Clone, Debug)]
pub enum Entry {
    /// The session header, model/thinking-level/service-tier changes, `tool_started`: no messages.
    Other,
    /// A `custom_message` entry: the harness digest (`digest` true) or a steered harness message ([bash-done]).
    Custom { text: String, digest: bool },
    Message(Msg),
}

#[derive(Clone, Debug)]
pub enum Msg {
    User(String),
    Assistant(Assistant),
    ToolResult { call_id: String, name: String, text: String, is_error: bool },
}

#[derive(Clone, Debug, Default)]
pub struct Assistant {
    pub text: String,
    pub thinking: String,
    /// (provider id, name, the arguments as Prime's parser read them, in the model's member order)
    pub calls: Vec<(String, String, JMap<String, J>)>,
    /// Prime's usage total (None for a failed reply: its usage doesn't count, compaction.rs assistant_usage)
    pub total: Option<u64>,
    pub failed: bool,
}

/// A message of the session context (session build_session_context): custom entries become messages there.
#[derive(Clone, Debug)]
enum CtxMsg<'a> {
    Custom(&'a str),
    Msg(&'a Msg),
}

fn chars(t: &str) -> u64 {
    t.chars().count() as u64
}

/// compaction.rs estimate_tokens: chars/4, rounded up.
fn estimate(m: &CtxMsg) -> u64 {
    let n = match m {
        CtxMsg::Custom(t) => chars(t),
        CtxMsg::Msg(Msg::User(t)) => chars(t),
        CtxMsg::Msg(Msg::Assistant(a)) => {
            chars(&a.text)
                + chars(&a.thinking)
                + a.calls
                    .iter()
                    .map(|(_, name, args)| chars(name) + chars(&serde_json::to_string(args).unwrap_or_default()))
                    .sum::<u64>()
        }
        CtxMsg::Msg(Msg::ToolResult { text, .. }) => chars(text),
    };
    n.div_ceil(4)
}

fn estimate_msg(m: &Msg) -> u64 {
    estimate(&CtxMsg::Msg(m))
}

/// compaction.rs compaction_threshold.
pub fn threshold(window: u64, max_output: u64) -> u64 {
    let requested = (window as f64 * (THRESHOLD_PERCENT / 100.0)) as u64;
    let floor = KEEP_RECENT_TOKENS + RESERVE_TOKENS * 2 + 1;
    let headroom = RESERVE_TOKENS.max(HEADROOM_FLOOR);
    requested.max(floor).min(window.saturating_sub(max_output).saturating_sub(headroom))
}

/// compaction.rs threshold_compaction_due on the session context (no earlier compaction in a one-prompt run).
fn context_tokens(entries: &[Entry]) -> Option<u64> {
    let ctx: Vec<CtxMsg> = entries
        .iter()
        .filter_map(|e| match e {
            Entry::Other => None,
            Entry::Custom { text, .. } => Some(CtxMsg::Custom(text)),
            Entry::Message(m) => Some(CtxMsg::Msg(m)),
        })
        .collect();
    let last = ctx.iter().rposition(|m| matches!(m, CtxMsg::Msg(Msg::Assistant(a)) if !a.failed));
    match last {
        Some(i) => {
            let CtxMsg::Msg(Msg::Assistant(a)) = &ctx[i] else { unreachable!() };
            // usage.total_tokens, else the sum of its parts: the same number for Chat Completions
            Some(a.total.unwrap_or(0) + ctx[i + 1..].iter().map(estimate).sum::<u64>())
        }
        None => None,
    }
}

fn is_cut_point(e: &Entry) -> bool {
    match e {
        Entry::Message(Msg::ToolResult { .. }) | Entry::Other => false,
        Entry::Message(_) | Entry::Custom { .. } => true,
    }
}

/// compaction.rs find_cut_point: (first kept index, turn start, split turn).
fn find_cut_point(entries: &[Entry], start: usize, keep: u64) -> (usize, Option<usize>, bool) {
    let points: Vec<usize> = (start..entries.len()).filter(|&i| is_cut_point(&entries[i])).collect();
    if points.is_empty() {
        return (start, None, false);
    }
    let mut accumulated = 0u64;
    let mut cut = points[0];
    for i in (start..entries.len()).rev() {
        let Entry::Message(m) = &entries[i] else { continue };
        accumulated = accumulated.saturating_add(estimate_msg(m));
        if accumulated >= keep {
            cut = *points.last().unwrap();
            for &p in &points {
                if p >= i {
                    cut = p;
                    break;
                }
            }
            break;
        }
    }
    while cut > start {
        match &entries[cut - 1] {
            Entry::Message(_) => break,
            _ => cut -= 1,
        }
    }
    let is_user = matches!(&entries[cut], Entry::Message(Msg::User(_)));
    let turn_start = if is_user {
        None
    } else {
        (start..=cut).rev().find(|&i| matches!(&entries[i], Entry::Custom { .. } | Entry::Message(Msg::User(_))))
    };
    (cut, turn_start, !is_user && turn_start.is_some())
}

/// compact_session.rs message_from_entry: no tool results, no digest.
fn from_entry(e: &Entry) -> Option<Item> {
    match e {
        Entry::Other | Entry::Message(Msg::ToolResult { .. }) | Entry::Custom { digest: true, .. } => None,
        Entry::Custom { text, .. } => Some(Item::Custom(text.clone())),
        Entry::Message(m) => Some(Item::Msg(m.clone())),
    }
}

/// An AgentMessage the serializer reads.
#[derive(Clone, Debug)]
enum Item {
    Custom(String),
    Msg(Msg),
}

fn truncate_for_summary(text: &str, max_chars: usize) -> String {
    let count = text.chars().count();
    if count <= max_chars {
        return text.to_owned();
    }
    let cs: Vec<char> = text.chars().collect();
    let marker = format!("[... {count} characters truncated; first {max_chars} and last {TOOL_RESULT_TAIL_CHARS} kept ...]");
    let head_chars = max_chars.saturating_sub(TOOL_RESULT_TAIL_CHARS + marker.chars().count() + 4);
    let elided = count - head_chars - TOOL_RESULT_TAIL_CHARS;
    let head: String = cs[..head_chars].iter().collect();
    let tail: String = cs[count - TOOL_RESULT_TAIL_CHARS..].iter().collect();
    format!("{head}\n\n[... {elided} characters truncated; first {head_chars} and last {TOOL_RESULT_TAIL_CHARS} kept ...]\n\n{tail}")
}

/// compaction_utils.rs serialize_conversation; `to_llm` first turns custom messages into user messages
/// (messages.rs convert_to_llm), as the summary requests do; the refine calls don't (`[Custom]: …`).
fn serialize(items: &[Item], to_llm: bool) -> String {
    let mut parts: Vec<String> = Vec::new();
    let mut indices: Vec<(String, usize)> = Vec::new();
    let mut index = 0usize;
    for it in items {
        match it {
            Item::Custom(t) if to_llm => {
                if !t.is_empty() {
                    parts.push(format!("[User]: {t}"));
                }
            }
            Item::Custom(t) => {
                if !t.is_empty() {
                    parts.push(format!("[Custom]: {t}"));
                }
            }
            Item::Msg(Msg::User(t)) => {
                if !t.is_empty() {
                    parts.push(format!("[User]: {t}"));
                }
            }
            Item::Msg(Msg::Assistant(a)) => {
                if !a.thinking.is_empty() {
                    parts.push(format!("[Assistant thinking]: {}", a.thinking));
                }
                if !a.text.is_empty() {
                    parts.push(format!("[Assistant]: {}", a.text));
                }
                let mut calls = Vec::new();
                for (id, name, args) in &a.calls {
                    let args = args
                        .iter()
                        .map(|(k, v)| format!("{k}={}", serde_json::to_value(v).unwrap_or_default()))
                        .collect::<Vec<_>>()
                        .join(", ");
                    index += 1;
                    indices.retain(|(k, _)| k != id);
                    indices.push((id.clone(), index));
                    calls.push(format!("#{index} {name}({args})"));
                }
                if !calls.is_empty() {
                    parts.push(format!("[Assistant tool calls]: {}", calls.join("; ")));
                }
            }
            Item::Msg(Msg::ToolResult { call_id, name, text, is_error }) => {
                if !text.is_empty() {
                    let suffix =
                        indices.iter().find(|(k, _)| k == call_id).map(|(_, i)| format!(" #{i}")).unwrap_or_default();
                    let label = if *is_error {
                        format!("[Tool result ({name}, error){suffix}]")
                    } else {
                        format!("[Tool result ({name}){suffix}]")
                    };
                    parts.push(format!("{label}: {}", truncate_for_summary(text, TOOL_RESULT_MAX_CHARS)));
                }
            }
        }
    }
    parts.join("\n\n")
}

/// What the boundary did, for the replay report.
#[derive(Default)]
pub struct Outcome {
    pub notes: Vec<String>,
}

/// The run's settled turn: Prime's print boundary. `send` makes one side request and returns its answer.
pub fn run(
    cfg: &Config, entries: &[Entry], turns: u32, send: &mut dyn FnMut(Kind, String) -> Result<Reply, HostError>,
) -> Result<Outcome, HostError> {
    let mut out = Outcome::default();
    let t = threshold(cfg.context_window, cfg.max_tokens);
    let Some(tokens) = context_tokens(entries) else {
        out.notes.push("no reply with usage: no threshold compaction".into());
        return Ok(out);
    };
    if tokens <= t {
        out.notes.push(format!("context {tokens} tokens, threshold {t}: no compaction"));
        return Ok(out);
    }
    // prepare.rs: the header is entry 0; no earlier compaction in a one-prompt run
    let start = 1usize.min(entries.len());
    let (first_kept, turn_start, split) = find_cut_point(entries, start, KEEP_RECENT_TOKENS);
    let history_end = if split { turn_start.unwrap_or(first_kept) } else { first_kept };
    let history: Vec<Item> = entries[start..history_end].iter().filter_map(from_entry).collect();
    let prefix: Vec<Item> = entries[history_end..first_kept].iter().filter_map(from_entry).collect();
    if history.is_empty() && prefix.is_empty() {
        out.notes.push(format!("context {tokens} tokens over {t}: compaction skipped, too short"));
        return Ok(out);
    }
    let anchor = entries[first_kept..].iter().rev().find_map(|e| match from_entry(e) {
        Some(Item::Msg(Msg::Assistant(a))) => {
            let text = a.text.trim().to_owned();
            if text.is_empty() {
                return None;
            }
            let n = text.chars().count();
            Some(if n > RECENT_STATE_ANCHOR_MAX_CHARS {
                text.chars().skip(n - RECENT_STATE_ANCHOR_MAX_CHARS).collect()
            } else {
                text
            })
        }
        _ => None,
    });
    // compact_session.rs summarize_attempt: the history and the split turn's prefix are summarized at once
    // (tokio::join!: the two requests race; the replay matches them by kind)
    let mut ok = true;
    if !(split && !prefix.is_empty() && history.is_empty()) {
        let mut text = format!("<conversation>\n{}\n</conversation>\n\n", serialize(&history, true));
        if let Some(a) = &anchor {
            text.push_str(&format!("<recent-state-anchor>\nNewest assistant message that stays retained below the summary. The conversation to summarize is older than this anchor; the retained messages below are authoritative, so treat this anchor, not the conversation above, as the current state.\n\n{a}\n</recent-state-anchor>\n\n"));
        }
        text.push_str(&format!("{SUMMARIZATION_PROMPT}\n\n{KERNEL_PERSIST_SUMMARY_NOTE}"));
        ok &= summary(cfg, Kind::SummaryHistory, text, RESERVE_TOKENS * 4 / 5, send, &mut out)?;
    }
    if split && !prefix.is_empty() {
        let text = format!(
            "<conversation>\n{}\n</conversation>\n\n{TURN_PREFIX_SUMMARIZATION_PROMPT}",
            serialize(&prefix, true)
        );
        ok &= summary(cfg, Kind::SummaryPrefix, text, RESERVE_TOKENS / 2, send, &mut out)?;
    }
    out.notes.push(format!(
        "context {tokens} tokens over {t}: compaction{} (first kept entry {first_kept}, split turn {split}, history {} \
         messages, prefix {})",
        if ok { "" } else { " failed" },
        history.len(),
        prefix.len()
    ));
    if !ok {
        return Ok(out);
    }
    // autorefine.rs at disposal: the review after a compaction (gates on, no cooldown in a fresh run)
    let messages: Vec<Item> = entries
        .iter()
        .filter_map(|e| match e {
            Entry::Message(m) => Some(Item::Msg(m.clone())),
            _ => None,
        })
        .collect();
    let overview = REFINEMENT_KINDS.iter().map(|k| format!("{k}: 0")).collect::<Vec<_>>().join("\n");
    let history_text = "No prior refinement history.";
    let conv = last_chars(&serialize(&messages, false), 40_000);
    let review_prompt = |c: &str| {
        [
            format!("<trigger>\ncompact; {turns} assistant turns since last auto-refine review\n</trigger>"),
            format!("<current_harness_state>\n{overview}\n</current_harness_state>"),
            format!("<refinement_history>\n{history_text}\n</refinement_history>"),
            format!("<conversation>\n{c}\n</conversation>"),
            "Return shouldRefine=true when the trajectory contains evidence useful to this session's future turns. Prefer local harness edits for current task progress, temporary blockers, and current-run coordination. Ask for global refinement only for durable cross-session lessons or explicitly project-qualified lessons likely to be reused in future sessions.".to_string(),
        ]
        .join("\n\n")
    };
    let Some((max, user)) = refinement_request(cfg, REVIEW_SYSTEM_PROMPT, &conv, &review_prompt, REVIEW_MAX_OUTPUT_TOKENS)
    else {
        out.notes.push("refine review: no room".into());
        return Ok(out);
    };
    let reply = send(Kind::Review, side_body(cfg, REVIEW_SYSTEM_PROMPT, SideUser::Text(user), max.min(REVIEW_MAX_OUTPUT_TOKENS)))?;
    let Some(text) = reply_text(&reply) else {
        out.notes.push("refine review failed".into());
        return Ok(out);
    };
    let review = extract_json_object(&text).ok().and_then(|v| v.as_object().cloned()).unwrap_or_default();
    if review.get("shouldRefine") != Some(&J::Bool(true)) {
        out.notes.push("refine review: no refinement".into());
        return Ok(out);
    }
    let rationale = review.get("rationale").and_then(J::as_str).unwrap_or("No rationale provided.");
    let detail = review
        .get("instructions")
        .and_then(J::as_str)
        .map(|i| format!("\n\nReviewer instructions: {i}"))
        .unwrap_or_default();
    let instructions = format!("Automatic refine review triggered by compact. Only create/update/delete local harness entries if there is clear evidence that should help this session continue. Prefer an empty edits array over speculative or one-off memories. Do not promote anything global unless explicitly requested. Reviewer rationale: {rationale}{detail}");
    let conv = last_chars(&serialize(&messages, false), 80_000);
    let scope = "Requested refinement scope: local. Prefer local continual harness edits for current task progress, temporary blockers, current-run coordination, and project facts that are not clearly reusable across Prime Agent sessions. Global entries in the overview are read-only context: do not propose update or delete edits for them; create a local entry instead if an override is needed.";
    let refine_prompt = |c: &str| {
        [
            format!("<current_harness_state>\n{overview}\n</current_harness_state>"),
            format!("<refinement_history>\n{history_text}\n</refinement_history>"),
            format!("<conversation>\n{c}\n</conversation>"),
            format!("<scope_policy>\n{scope}\n</scope_policy>"),
            format!("<user_refine_instructions>\n{instructions}\n</user_refine_instructions>"),
            "Return only JSON edits. If no useful edit is justified, return an empty edits array with a rationale.".to_string(),
        ]
        .join("\n\n")
    };
    let Some((max, user)) =
        refinement_request(cfg, REFINEMENT_SYSTEM_PROMPT, &conv, &refine_prompt, REFINE_MAX_OUTPUT_TOKENS)
    else {
        out.notes.push("refine: no room".into());
        return Ok(out);
    };
    send(Kind::Refine, side_body(cfg, REFINEMENT_SYSTEM_PROMPT, SideUser::Text(user), max.min(REFINE_MAX_OUTPUT_TOKENS)))?;
    out.notes.push("refine review approved: /refine sent".into());
    Ok(out)
}

/// One summary request, and once more with the shorter-summary instruction when it was cut off at `length`
/// (compact_session.rs summary_call_with_retry). False when it failed (the compaction fails: no review follows).
fn summary(
    cfg: &Config, kind: Kind, text: String, max: u64, send: &mut dyn FnMut(Kind, String) -> Result<Reply, HostError>,
    out: &mut Outcome,
) -> Result<bool, HostError> {
    let mut parts = vec![text];
    let r = send(kind, side_body(cfg, SUMMARIZATION_SYSTEM_PROMPT, SideUser::Parts(parts.clone()), max))?;
    let Some(summary) = summary_text(&r) else {
        out.notes.push(format!("{} failed", kind.label()));
        return Ok(false);
    };
    if r.finish.as_deref() != Some("length") {
        return Ok(!summary.trim().is_empty());
    }
    parts.push(SHORTER_SUMMARY_INSTRUCTION.to_owned());
    let r = send(kind, side_body(cfg, SUMMARIZATION_SYSTEM_PROMPT, SideUser::Parts(parts), max))?;
    Ok(summary_text(&r).is_some_and(|t| !t.trim().is_empty()))
}

/// The summary's text, None when the call failed (an error, a tool-use stop) or came back empty.
fn summary_text(r: &Reply) -> Option<String> {
    if r.error.is_some() || matches!(r.finish.as_deref(), Some("tool_calls" | "function_call")) {
        return None;
    }
    (!r.text.trim().is_empty()).then(|| r.text.clone())
}

/// executor.rs reply_text: a reply cut off at its limit or failed gives nothing.
fn reply_text(r: &Reply) -> Option<String> {
    if r.error.is_some() || r.finish.as_deref() == Some("length") {
        return None;
    }
    Some(r.text.clone())
}

fn last_chars(s: &str, cap: usize) -> String {
    let n = s.chars().count();
    if n <= cap {
        s.to_owned()
    } else {
        s.chars().skip(n - cap).collect()
    }
}

/// planner.rs refinement_request: the prompt cut from the front to fit the window (bytes as tokens), and the output
/// budget left.
fn refinement_request(
    cfg: &Config, system: &str, conv: &str, build: &dyn Fn(&str) -> String, output_reserve: u64,
) -> Option<(u64, String)> {
    let system_reserve = system.len() as u64 + REFINE_CONTEXT_OVERHEAD_TOKENS;
    let cw = cfg.context_window;
    let budget = cw.saturating_sub(cfg.max_tokens.min(output_reserve).min(cw / 2));
    let mut prompt = build(conv);
    if system_reserve + prompt.len() as u64 > budget && !conv.is_empty() {
        let for_length = |length: usize| -> String {
            let mut start = conv.len().saturating_sub(length).min(conv.len());
            while start < conv.len() && !conv.is_char_boundary(start) {
                start += 1;
            }
            build(&format!("[Earlier conversation omitted to fit the model context.]\n{}", &conv[start..]))
        };
        let (mut low, mut high) = (0usize, conv.len());
        while low < high {
            let length = (low + high).div_ceil(2);
            if system_reserve + for_length(length).len() as u64 <= budget {
                low = length;
            } else {
                high = length - 1;
            }
        }
        prompt = for_length(low);
    }
    let max = cfg.max_tokens.min(cw.saturating_sub(system_reserve + prompt.len() as u64));
    (max > 0).then_some((max, prompt))
}

/// planner.rs extract_json_object (the review's verdict).
fn extract_json_object(text: &str) -> Result<J, ()> {
    let trimmed = text.trim();
    if trimmed.starts_with('{') && trimmed.ends_with('}') {
        return serde_json::from_str(trimmed).map_err(|_| ());
    }
    if let Some(start) = trimmed.find("```") {
        let after = trimmed[start + 3..].trim_start_matches("json").trim_start();
        if let Some(end) = after.find("```") {
            return serde_json::from_str(after[..end].trim()).map_err(|_| ());
        }
    }
    if let (Some(start), Some(end)) = (trimmed.find('{'), trimmed.rfind('}')) {
        if end > start {
            if let Ok(v) = serde_json::from_str(&trimmed[start..=end]) {
                return Ok(v);
            }
            return serde_json::from_str(&trimmed[start..]).map_err(|_| ());
        }
    }
    Err(())
}
