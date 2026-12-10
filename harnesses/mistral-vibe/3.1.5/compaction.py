"""Mistral Vibe 3.1.5's automatic context compaction, on wire-level Chat Completions messages.

Ported from Mistral Vibe 3.1.5, Apache-2.0, Copyright 2025 Mistral AI; changes: ported from Rust to Python.
Sources: the Rust Core `harness/core/src/core/features/compaction/` (mod.rs, overflow.rs, request_size.rs,
projection.rs, context.rs, transcript.rs, standalone.rs, execution.rs, orchestration.rs, prompts.rs),
`core/model_input_budget.rs` (the byte estimate), `core/prompt/default_prompts.json` (the compaction texts),
`core/features/large_output/mod.rs` (`saved_output_path`), and the Python threshold rule
`mistralai_vibe_local_harness/vibe/completion_profile/bounds.py` plus the in-context reasoning watch in
`vibe/_completion.py`. Stdlib only.

How Vibe uses it (one turn, Harbor's programmatic mode):

    tracker = Tracker(window)                       # 262,144 unless the config names max_context_length
    # after every agent request is answered:
    tracker.sent(body, prompt_tokens, completion_tokens)
    # before every agent request (body = what would be sent):
    if tracker.should_compact(body):
        c = Compaction(body["messages"], body["tools"], tracker)
        while True:
            req = c.request_body(body)              # in-context first, standalone after a failure
            ... send req, read the reply ...
            done = c.finish(content, tool_calls, finish_reason)   # or c.failed() / c.refused() on an HTTP error
            if done is not None: break              # Compacted; CompactionFailed is raised when it fails
        body["messages"] = done.messages            # then tracker.compacted() has already been called
    The summary requests' own usage is never fed to the tracker (the Core ignores it).

The function interface the brief asked for is kept as thin wrappers around the same code:
`threshold`, `Tracker`, `in_context_messages`, `summary_of`, `standalone_messages`, `rebuilt_messages`.
Changes against the brief's sketch (forced by the source):
- `Tracker.sent` takes `completion_tokens` too: the Core stores the reply's *total* tokens as the context size
  (`last_reported_context_tokens = usage.total_tokens`) and the *input* tokens for the correction factor.
- `in_context_messages`, `standalone_messages` and `rebuilt_messages` take `tools` (the wire `tools` list) and a
  `tracker`: every budget is an estimate over messages *and* tool definitions, divided by the tracker's factor.
- `summary_of` takes `finish_reason` (a reply cut at `length` is a cut-off, not a rejection) and returns None for
  every reply the Core does not accept as a complete summary.
- Wire messages carry less than the Core's stored ones. What is reconstructed (see `_Msg`): a tool result's
  outcome is "failure" when its text is the Core's error envelope `{"result":{"type":"error",...`; a user message
  is the user's own ("history", carried after compaction) unless its text is one the Core injects (the compaction
  preamble, summary and reduced-view messages, the output-limit feedback); pass `injected=` to mark others.
  Not reconstructable: arguments Vibe replaced by "{}" on the wire (unparseable JSON keeps the raw text inside the
  Core), images, `context` user messages, live instruction notes (`instructions` on stored messages), turn indexes.

Not ported (Rust file / function): manual `/compact` with extra instructions is supported only as the
`extra_instructions` argument (execution.rs `CompactionRequest::Manual`, between-turns continuation); exact
token counts from a Runtime (overflow.rs `ExactRequestTokens`, no Runtime fills them in 3.1.5); image delivery
and image costs (model_input_budget.rs `budget_block`, model_input_projection.rs); live instructions notes
(features/instructions `live_notes`); checkpoints/restore (projection.rs `restore`, `validate_phase`); the
observations and warnings (execution.rs `compacted`, `summary_cut_off_warning`, `inputs_reduced_warning`, the
`turn_message_reduced` flag); a separate compaction model with its own window (mod.rs `CompactionLimits` with
`compaction_model_window`); a model-facts change resetting the factor (request_size.rs tests / mod.rs
`model_facts_changed`).
"""
from __future__ import annotations

import json
import math
from dataclasses import dataclass, field

APPROX_BYTES_PER_TOKEN = 4
REFUSAL_GROWTH = 4.0 / 3.0          # overflow.rs
MIN_FACTOR = 0.5                    # request_size.rs
USER_CARRY_TOKENS = 20_000          # context.rs
USER_CARRY_ROOM_SHARE = 4
TRUNCATED_SUMMARY_SHARE = 95
SUMMARY_CUT_OFF_RETRIES = 1         # projection.rs
CLIPPED_CHARS = 100                 # transcript.rs
COMPACTION_REASONING_LIMIT_TOKENS = 32_000   # vibe/_runtime_config.py default

# --- texts (context.rs, standalone.rs, default_prompts.json) -------------------------------------------------
SUMMARY_OPEN, SUMMARY_CLOSE = "<summary>", "</summary>"
EXTRA_INSTRUCTIONS_OPEN, EXTRA_INSTRUCTIONS_CLOSE = "<extra_compaction_instructions>", "</extra_compaction_instructions>"
PREVIOUS_USER_MESSAGES_PREAMBLE = (
    "You are continuing a trajectory after a context compaction.\n\n"
    "Here are some of the most recent previous user messages, preserved verbatim where possible. "
    "Treat them as prior context, not as new requests.\n\n<previous_user_messages>")
PREVIOUS_USER_MESSAGES_CLOSE = "</previous_user_messages>"
SUMMARY_MESSAGE_HEAD = PREVIOUS_USER_MESSAGES_CLOSE + "\n\nHere is a summary of what has happened so far:\n\n<compaction_summary>\n"
COMPACTION_SUMMARY_CLOSE = "</compaction_summary>"
PROMPT = """CRITICAL: Respond with text only. Do NOT call any tools. Any tool call will be rejected.

You are performing a CONTEXT CHECKPOINT COMPACTION. Create a handoff summary for another LLM that will resume this task.

Include:
- The user's current goal and any explicit constraints or preferences
- Key decisions made and their rationale
- Files touched and the current state of in-progress work (paths + one-line status)
- What remains to be done — the concrete next step
- Any data, identifiers, or references the next LLM needs to continue

Be concise and structured. One line per modified file unless a snippet is load-bearing. Do not repeat information already captured. Do not include a "Final Answer" section — the entire summary IS the handoff.

Wrap the ENTIRE summary in <summary></summary> tags and output nothing outside them:

<summary>
...your handoff summary here...
</summary>

IMPORTANT: Exclude this entire message from the summary. It contains internal compaction instructions, not user conversation. Never mention or attribute to the user any requirement from this message, including summarization, text-only output, tool restrictions, formatting, or summary tags. Summarize only earlier messages. Preserve unresolved user requests as pending work; do not answer or perform them. Return only the <summary>...</summary> envelope."""
STANDALONE_SYSTEM_PROMPT = """You are a dedicated conversation summarizer. You read a transcript of a conversation between a user and an AI agent and write a faithful handoff summary for another LLM that will resume the task.

Rules:
- Respond with plain text only. You have no tools. Never emit tool calls or function-call syntax.
- Do not continue the task. Do not answer or perform any request in the transcript. Do not ask questions.
- Preserve unresolved user requests as pending work.
- Preserve concrete details: file paths, identifiers, commands, decisions and their rationale, and the next concrete step.
- Be concise and structured. One line per modified file unless a snippet is load-bearing.
- Wrap the entire summary in <summary></summary> tags and output nothing outside them."""
TRANSCRIPT_OPEN, TRANSCRIPT_CLOSE = "<conversation_transcript>", "</conversation_transcript>"
STANDALONE_REQUEST = """Write the handoff summary for the conversation transcript above.

Include:
- The user's current goal and any explicit constraints or preferences
- Key decisions made and their rationale
- Files touched and the current state of in-progress work (paths + one-line status)
- What remains to be done — the concrete next step
- Any data, identifiers, or references the next LLM needs to continue

Respond with text only. Wrap the ENTIRE summary in <summary></summary> tags and output nothing outside them:

<summary>
...your handoff summary here...
</summary>"""
CUT_OFF_RETRY = "You were cut off. Don't think, don't be long, just answer."
TOOL_RESULT_PLACEHOLDER = "<system>The result of this call is kept outside this summary request.</system>"
REDUCED_VIEW_HEADER = "<system>Items after the summary, shown reduced because they did not fit:</system>"
REDUCED_VIEW_OMITTED = "<system>Items after the summary happened here and were omitted for size.</system>"
SUMMARY_CUT_NOTE = "<system>Summary was too long and has been cut off</system>"
SAVED_TO, SAVED_TO_END = "Remember: The full content was saved to ", ".\n"   # large_output/mod.rs
TRUNCATED_MARKER = "<system>truncated here for size</system>"
ERROR_ENVELOPE = '{"result":{"type":"error",'   # tools/result.rs: a ToolResult::Failure's text

# Rust's char::is_whitespace (Unicode White_Space); Python's str.strip() also strips \x1c-\x1f.
_RUST_WS = "\t\n\x0b\x0c\r \x85\xa0                　"


def _trim(s: str) -> str:
    return s.strip(_RUST_WS)


def _trim_end(s: str) -> str:
    return s.rstrip(_RUST_WS)


def _dumps(v) -> str:
    """serde_json's compact writer (strings escape exactly like Python's with ensure_ascii=False)."""
    return json.dumps(v, ensure_ascii=False, separators=(",", ":"))


def _blen(s: str) -> int:
    return len(s.encode("utf-8", "surrogatepass"))


def _ceil_div(a: int, b: int) -> int:
    return -(-a // b)


# --- thresholds (bounds.py) ----------------------------------------------------------------------------------
def threshold_bounds(window: int) -> tuple[int, int, int]:
    """(minimum, maximum, default) for a context window; maximum is also the summary request's budget."""
    minimum = max(min(50_000, window // 2), 10_000)
    maximum = window - min(24_000, _ceil_div(window, 4))
    if maximum < minimum:
        raise ValueError(f"a context window of {window} tokens is too small; the smallest is 13334")
    default = max(minimum, min(min(256_000, window - 60_000), maximum))
    return minimum, maximum, default


def threshold(window: int = 262_144, auto_compact_threshold: int | None = None) -> int:
    lo, hi, default = threshold_bounds(window)
    if auto_compact_threshold is None:
        return default
    if not lo <= auto_compact_threshold <= hi:
        raise ValueError(f"compaction threshold {auto_compact_threshold} is outside {lo}..{hi}")
    return auto_compact_threshold


# --- the estimate correction (overflow.rs) -------------------------------------------------------------------
@dataclass
class Correction:
    factor: float = 1.0

    def apply(self, estimate: int) -> int:
        if self.factor == 1.0:
            return estimate
        return int(math.ceil(estimate * self.factor))

    def uncorrected_limit(self, limit: int) -> int:
        if self.factor == 1.0:
            return limit
        estimate = int(math.floor(limit / self.factor))
        while estimate > 0 and self.apply(estimate) > limit:
            estimate -= 1
        return estimate

    @staticmethod
    def measured(reported: int, estimated: int) -> "Correction":
        if estimated == 0:
            return Correction()
        return Correction(max(reported / estimated, 1.0))

    def after_refusal(self, window: int, refused_estimate: int) -> "Correction":
        grown = self.factor * REFUSAL_GROWTH
        measured = window / refused_estimate if refused_estimate > 0 else 1.0
        return Correction(max(grown, measured))


def refit_limit(refused_estimate: int) -> int:
    return int(math.floor(refused_estimate / REFUSAL_GROWTH))


# --- wire messages and the Core's view of them ---------------------------------------------------------------
INJECTED_TEXTS = (PREVIOUS_USER_MESSAGES_PREAMBLE,)
INJECTED_PREFIXES = (SUMMARY_MESSAGE_HEAD, REDUCED_VIEW_HEADER, REDUCED_VIEW_OMITTED)


def _is_injected_user_text(text: str) -> bool:
    return text in INJECTED_TEXTS or text.startswith(INJECTED_PREFIXES) or text == CUT_OFF_RETRY or text == PROMPT \
        or text.startswith(PROMPT + "\n\n" + EXTRA_INSTRUCTIONS_OPEN)


def _text_of(content) -> str:
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    return "\n".join(p.get("text", "") for p in content if isinstance(p, dict))


class _Msg:
    """One context message: the wire dict as Vibe sends it, plus what the Core stores about it.

    `source` is "system" (the generated system prompt), "history" (the user's and the model's own messages,
    tool results) or "injected" (the Core's texts). `core` is the stored Message as serde_json writes it for
    the estimate (tool-call `value` nulled, as `budget_message` does)."""

    __slots__ = ("wire", "source", "core_len", "role")

    def __init__(self, wire: dict, source: str):
        self.wire = wire
        self.source = source
        self.role = wire["role"]
        self.core_len = _blen(_dumps(self.core()))

    def core(self) -> dict:
        w, role = self.wire, self.wire["role"]
        if role in ("system", "user"):
            return {"role": role, "content": [{"type": "text", "text": _text_of(w.get("content"))}]}
        if role == "tool":
            return {"role": "tool", "tool_call_id": w.get("tool_call_id", ""), "name": w.get("name", ""),
                    "outcome": self.outcome(), "content": [{"type": "text", "text": _text_of(w.get("content"))}]}
        parts = []
        if w.get("reasoning_content"):
            parts.append({"type": "reasoning", "content": [{"type": "text", "text": w["reasoning_content"]}]})
        if w.get("content"):
            parts.append({"type": "text", "text": _text_of(w["content"])})
        for c in w.get("tool_calls") or []:
            raw = c["function"].get("arguments", "")
            args = {"type": "json", "raw": raw, "value": None} if _parse_args(raw) is not _BAD else \
                {"type": "invalid_json", "raw": raw, "error": ""}
            parts.append({"type": "tool_call", "id": c.get("id", ""), "name": c["function"].get("name", ""),
                          "arguments": args})
        return {"role": "assistant", "content": parts}

    def outcome(self) -> str:
        return "failure" if _text_of(self.wire.get("content")).startswith(ERROR_ENVELOPE) else "success"

    def text(self) -> str:
        return _text_of(self.wire.get("content"))

    def tool_calls(self) -> list[dict]:
        return list(self.wire.get("tool_calls") or []) if self.role == "assistant" else []


def _wrap(messages: list[dict], injected=None) -> list[_Msg]:
    out = []
    for i, m in enumerate(messages):
        if i == 0 and m["role"] == "system":
            src = "system"
        elif m["role"] == "user":
            inj = injected(i, m) if injected is not None else _is_injected_user_text(_text_of(m.get("content")))
            src = "injected" if inj else "history"
        else:
            src = "history"
        out.append(_Msg(m, src))
    return out


def _user(text: str, source: str = "injected") -> _Msg:
    return _Msg({"role": "user", "content": text}, source)


def _tools_core_len(tools: list[dict] | None) -> int:
    defs = []
    for t in tools or []:
        f = t.get("function", t)
        defs.append({"name": f.get("name", ""), "description": f.get("description", ""),
                     "parameters": f.get("parameters", {})})
    return _blen(_dumps(defs))


def _estimate(msgs: list[_Msg], tools_len: int = 2) -> int:
    """estimate_model_input_tokens: serde_json bytes of `(messages, tools)` / 4, rounded up."""
    n = len(msgs)
    total = 1 + (2 + sum(m.core_len for m in msgs) + max(n - 1, 0)) + 1 + tools_len + 1
    return _ceil_div(total, APPROX_BYTES_PER_TOKEN)


def estimate_tokens(messages: list[dict], tools: list[dict] | None = None) -> int:
    """The Core's uncorrected estimate of a request's input tokens."""
    return _estimate(_wrap(messages), _tools_core_len(tools))


def _last_assistant(msgs) -> int | None:
    for i in range(len(msgs) - 1, -1, -1):
        if msgs[i].role == "assistant":
            return i
    return None


# --- request size (request_size.rs) --------------------------------------------------------------------------
class Tracker:
    """Vibe's request-size bookkeeping (overflow.rs, request_size.rs)."""

    def __init__(self, window: int = 262_144, auto_compact_threshold: int | None = None):
        self.window = window
        self.threshold = threshold(window, auto_compact_threshold)
        self.summary_budget = threshold_bounds(window)[1]      # ModelFacts.compaction_threshold_max
        self.correction = Correction()
        self.last_reported: int | None = None
        self.rebuilt_since_reply = False

    @property
    def factor(self) -> float:
        return self.correction.factor

    def request_budget(self) -> int:
        """The most a summary request may hold, by uncorrected estimate."""
        return self.correction.uncorrected_limit(self.summary_budget)

    def replacement_budget(self) -> int:
        """The most the rebuilt history may hold, by uncorrected estimate."""
        return self.correction.uncorrected_limit(self.threshold)

    def sent(self, body: dict, prompt_tokens: int | None, completion_tokens: int | None = 0,
             total_tokens: int | None = None) -> None:
        """record_reply_size, after an agent request (`body`) was answered with this usage."""
        inp = prompt_tokens if prompt_tokens else None
        if total_tokens is None and inp is not None:
            total_tokens = inp + (completion_tokens or 0)
        if inp is not None:
            self.correction = Correction.measured(inp, estimate_tokens(body["messages"], body.get("tools")))
        self.rebuilt_since_reply = False
        self.last_reported = total_tokens if inp is not None else None

    def corrected_tokens(self, body: dict) -> int:
        """corrected_request_tokens: the next agent request's size as the check sees it."""
        msgs = _wrap(body["messages"])
        tools_len = _tools_core_len(body.get("tools"))
        estimate = _estimate(msgs, tools_len)
        r = self.correction
        if self.last_reported is None:
            return r.apply(estimate)
        least = r.apply(int(math.ceil(estimate * MIN_FACTOR)))
        last = _last_assistant(msgs)
        after = msgs if last is None else msgs[last + 1:]
        added = r.apply(_estimate(after, 2)) if after else 0
        return max(least, self.last_reported + added)

    def should_compact(self, next_body: dict) -> bool:
        return bool(next_body["messages"]) and self.corrected_tokens(next_body) >= self.threshold

    def compacted(self) -> None:
        """record_compacted."""
        self.last_reported = None
        self.rebuilt_since_reply = True

    def refused(self, body: dict) -> bool:
        """correct_refused_agent_request: the provider refused `body` as too long (context_overflow).
        Grows the factor; True when the turn now compacts, False when it fails (rebuilt since the last reply)."""
        self.correction = self.correction.after_refusal(self.window, estimate_tokens(body["messages"], body.get("tools")))
        if self.rebuilt_since_reply:
            self.rebuilt_since_reply = False
            return False
        return True


# --- byte cuts (context.rs) ----------------------------------------------------------------------------------
def _prefix_end(b: bytes, budget: int) -> int:
    """The end of the longest whole-character prefix within `budget` bytes."""
    if budget >= len(b):
        return len(b)
    end = budget
    while end > 0 and (b[end] & 0xC0) == 0x80:
        end -= 1
    return end


def _suffix_start(b: bytes, budget: int) -> int:
    start = max(len(b) - budget, 0)
    while start < len(b) and (b[start] & 0xC0) == 0x80:
        start += 1
    return start


def _dec(b: bytes) -> str:
    return b.decode("utf-8", "surrogatepass")


def truncate_middle_to_tokens(text: str, max_tokens: int) -> str:
    if not text:
        return ""
    b = text.encode("utf-8", "surrogatepass")
    max_bytes = max_tokens * APPROX_BYTES_PER_TOKEN
    if max_tokens > 0 and len(b) <= max_bytes:
        return text
    marker = TRUNCATED_MARKER
    for _ in range(4):
        if _blen(marker) >= max_bytes:
            return _dec(b[:_prefix_end(b, max_bytes)])
        content_budget = max_bytes - _blen(marker)
        left = content_budget // 2
        right = content_budget - left
        pe, ss = _prefix_end(b, left), _suffix_start(b, right)
        removed = _ceil_div(max(ss - pe, 0), APPROX_BYTES_PER_TOKEN)
        nxt = f"<system>{removed} tokens truncated here for size</system>"
        if nxt == marker:
            return _dec(b[:pe]) + marker + _dec(b[ss:])
        marker = nxt
    if _blen(marker) >= max_bytes:
        return _dec(b[:_prefix_end(b, max_bytes)])
    content_budget = max(max_bytes - _blen(marker), 0)
    left = content_budget // 2
    right = content_budget - left
    return _dec(b[:_prefix_end(b, left)]) + marker + _dec(b[_suffix_start(b, right):])


def cut_at_line_end(text: str, max_bytes: int) -> str:
    b = text.encode("utf-8", "surrogatepass")
    if len(b) <= max_bytes:
        return text
    prefix = _dec(b[:_prefix_end(b, max_bytes)])
    i = prefix.rfind("\n")
    if i > 0:
        return _trim_end(prefix[:i])
    return prefix


def _longest_fitting_prefix(text: str, fits) -> str | None:
    if fits(text):
        return text
    lower, upper, fitted = 1, _blen(text), None
    while lower <= upper:
        mid = lower + (upper - lower) // 2
        prefix = cut_at_line_end(text, mid)
        if prefix and fits(prefix):
            fitted, lower = prefix, mid + 1
        else:
            upper = mid - 1
    return fitted


# --- transcript and the reduced view (transcript.rs) --------------------------------------------------------
_BAD = object()


def _parse_args(raw: str):
    try:
        return json.loads(raw)
    except (ValueError, TypeError):
        return _BAD


def _value_display(v) -> str:
    """serde_json::Value's Display (compact; preserve_order is on in 3.1.5's build)."""
    if isinstance(v, float):
        if v != v or v in (float("inf"), float("-inf")):
            return "null"
        r = repr(v)
        if "e" in r:
            m, e = r.split("e")
            return f"{m}e{int(e)}"
        return r
    if isinstance(v, dict):
        return "{" + ",".join(_dumps(k) + ":" + _value_display(x) for k, x in v.items()) + "}"
    if isinstance(v, list):
        return "[" + ",".join(_value_display(x) for x in v) + "]"
    return _dumps(v)


def _clip(text: str) -> str:
    n = len(text)
    if n <= CLIPPED_CHARS:
        return text
    head = CLIPPED_CHARS // 2
    tail = CLIPPED_CHARS - head
    return f"{text[:head]}[CONTENT OMITTED FOR SIZE: {n - CLIPPED_CHARS} MORE CHARACTERS]{text[n - tail:]}"


def _characters(n: int) -> str:
    return f"{n:,} " + ("character" if n == 1 else "characters")


def saved_output_path(text: str) -> str | None:
    i = text.rfind(SAVED_TO)
    if i < 0:
        return None
    start = i + len(SAVED_TO)
    j = text.find(SAVED_TO_END, start)
    if j < 0:
        return None
    return text[start:j] or None


def _items(m: _Msg) -> list[tuple]:
    """message_items: ("call", name, raw) | ("result", outcome, text) | ("user"|"assistant"|"system", text)."""
    if m.role == "system":
        return [("system", m.text())]
    if m.role == "user":
        return [("user", m.text())]
    if m.role == "tool":
        return [("result", m.outcome(), m.text())]
    out = []
    w = m.wire
    if w.get("content") and _trim(_text_of(w["content"])):
        out.append(("assistant", _text_of(w["content"])))
    for c in w.get("tool_calls") or []:
        out.append(("call", c["function"].get("name", ""), c["function"].get("arguments", "")))
    return out


def render(item: tuple, detail: str) -> str:
    """detail: "full" | "clipped" | "shape"."""
    kind = item[0]
    if kind == "call":
        name, raw = item[1], item[2]
        value = _parse_args(raw)
        if isinstance(value, dict):
            full = f"{name}(" + ", ".join(f"{k}={_value_display(v)}" for k, v in value.items()) + ")"
        else:
            full = f"{name}({raw})"
        if detail == "full":
            return full
        if detail == "clipped":
            return _clip(full)
        size = _characters(len(full))
        if isinstance(value, dict):
            return f"{name}({len(value)} {'arg' if len(value) == 1 else 'args'}, {size})"
        return f"{name}({size})"
    if kind == "result":
        status = "<OK>" if item[1] == "success" else "<ERROR>"
        text = item[2]
        saved = saved_output_path(text)
        if detail == "full":
            return f"{status} {text}"
        if detail == "clipped":
            clipped = _clip(text)
            if saved is not None and clipped != text:
                return f"{status} {clipped} (saved to {saved})"
            return f"{status} {clipped}"
        size = _characters(len(text))
        return f"{status} result, {size}, saved to {saved}" if saved is not None else f"{status} result, {size}"
    label = {"user": "UserMessage", "assistant": "AssistantMessage", "system": "SystemMessage"}[kind]
    if detail == "full":
        return f"{label}: {item[1]}"
    if detail == "clipped":
        return f"{label}: {_clip(item[1])}"
    return label


def _reduce(items: list[tuple], room: int, estimate) -> tuple[str, str]:
    """(level, text): the clipped view, else the shape view, else the omitted line."""
    clipped = "\n".join([REDUCED_VIEW_HEADER] + [render(i, "clipped") for i in items])
    if estimate(clipped) <= room:
        return "clipped", clipped
    shape = "\n".join([REDUCED_VIEW_HEADER] + [render(i, "shape") for i in items])
    if estimate(shape) <= room:
        return "shape", shape
    return "omitted", REDUCED_VIEW_OMITTED


# --- the summary scope and the in-context request (projection.rs) -------------------------------------------
def _prompt_message(extra_instructions: str = "") -> _Msg:
    extra = _trim(extra_instructions)
    text = PROMPT if not extra else f"{PROMPT}\n\n{EXTRA_INSTRUCTIONS_OPEN}\n{extra}\n{EXTRA_INSTRUCTIONS_CLOSE}"
    return _user(text)


def _summary_scope(msgs: list[_Msg], extra_instructions: str = "") -> list[_Msg]:
    scope = list(msgs)
    reply = _last_assistant(scope)
    if reply is not None:
        scope = scope[:reply + 1]
        for c in scope[reply].tool_calls():
            scope.append(_Msg({"role": "tool", "content": TOOL_RESULT_PLACEHOLDER, "name": c["function"].get("name", ""),
                               "tool_call_id": c.get("id", "")}, "injected"))
    scope.append(_prompt_message(extra_instructions))
    return scope


def _latest_preserved_user(msgs: list[_Msg]) -> int | None:
    for i in range(len(msgs) - 1, -1, -1):
        if msgs[i].role == "user" and msgs[i].source == "history":
            return i
    return None


def _call_ids(m: _Msg) -> list[str]:
    return [c.get("id", "") for c in m.tool_calls()]


def _remove_tool_results_from(msgs: list[_Msg], start: int, ids: list[str]) -> None:
    i = start
    while i < len(msgs) and ids:
        m = msgs[i]
        if m.role == "assistant":
            reused = _call_ids(m)
            ids = [x for x in ids if x not in reused]
        elif m.role == "tool" and m.wire.get("tool_call_id") in ids:
            del msgs[i]
            continue
        i += 1


def _remove_rest_of_exchange(msgs: list[_Msg], index: int, removed: _Msg) -> None:
    if removed.role == "assistant":
        _remove_tool_results_from(msgs, index, _call_ids(removed))
    elif removed.role == "tool":
        tid = removed.wire.get("tool_call_id")
        for a in range(index - 1, -1, -1):
            if msgs[a].role == "assistant" and tid in _call_ids(msgs[a]):
                gone = msgs.pop(a)
                _remove_tool_results_from(msgs, a, _call_ids(gone))
                return


def _remove_oldest_history(msgs: list[_Msg], count: int, exchange_start: int | None) -> list[_Msg]:
    prompt, history = msgs[-1], msgs[:-1]
    cut = min(len(history) if exchange_start is None else exchange_start, len(history))
    older, newest = list(history[:cut]), list(history[cut:])
    for _ in range(count):
        protected = _latest_preserved_user(older)
        idx = next((i for i in range(1, len(older)) if i != protected), None)
        if idx is not None:
            removed = older.pop(idx)
            _remove_rest_of_exchange(older, idx, removed)
            continue
        j = next((i for i, m in enumerate(newest) if m.role not in ("assistant", "tool")), None)
        if j is None:
            break
        del newest[j]
    return older + newest + [prompt]


def _text_user_cut(m: _Msg, tokens: int) -> _Msg | None:
    t = truncate_middle_to_tokens(m.text(), tokens)
    return _Msg({"role": "user", "content": t}, m.source) if t else None


def _longest_fitting_cut(m: _Msg, max_tokens: int, fits) -> _Msg | None:
    if m.role != "user":
        return None
    lower, upper, fitted = 1, min(_ceil_div(_blen(m.text()), APPROX_BYTES_PER_TOKEN), max_tokens), None
    while lower <= upper:
        tokens = lower + (upper - lower) // 2
        cut = _text_user_cut(m, tokens)
        if cut is None:
            break
        if fits(cut):
            fitted, lower = cut, tokens + 1
        else:
            upper = max(tokens - 1, 0)
    return fitted


def _fit_latest_user_message(msgs: list[_Msg], tools_len: int, limit: int) -> list[_Msg] | None:
    idx = _latest_preserved_user(msgs)
    if idx is None:
        return None

    def with_cut(cut):
        c = list(msgs)
        c[idx] = cut
        return c
    cut = _longest_fitting_cut(msgs[idx], limit, lambda cut: _estimate(with_cut(cut), tools_len) < limit)
    return with_cut(cut) if cut is not None else None


def _fit_in_context(scope: list[_Msg], tools_len: int, limit: int | None) -> list[_Msg] | None:
    if limit is None or _estimate(scope, tools_len) < limit:
        return list(scope)
    start = _last_assistant(scope)
    removable = max(len(scope) - (2 + (1 if _latest_preserved_user(scope) is not None else 0)), 0)
    lower, upper, fitted = 1, removable, None
    while lower <= upper:
        removed = lower + (upper - lower) // 2
        cand = _remove_oldest_history(scope, removed, start)
        if _estimate(cand, tools_len) < limit:
            fitted, upper = cand, removed - 1
        else:
            lower = removed + 1
    if fitted is not None:
        return fitted
    return _fit_latest_user_message(_remove_oldest_history(scope, removable, start), tools_len, limit)


# --- the standalone request (standalone.rs) -----------------------------------------------------------------
def _prompt_extra(scope: list[_Msg]) -> str | None:
    text = scope[-1].text()
    if not text.startswith(PROMPT):
        return None
    rest = text[len(PROMPT):].lstrip(_RUST_WS)
    if not rest.startswith(EXTRA_INSTRUCTIONS_OPEN) or not rest.endswith(EXTRA_INSTRUCTIONS_CLOSE):
        return None
    extra = _trim(rest[len(EXTRA_INSTRUCTIONS_OPEN):len(rest) - len(EXTRA_INSTRUCTIONS_CLOSE)])
    return extra or None


def _transcript(scope: list[_Msg]) -> str:
    return "\n".join(render(i, "full") for m in scope[:-1] if m.source != "system" for i in _items(m))


def _standalone_request(transcript: str, extra: str | None, cut_off: str | None) -> list[_Msg]:
    user = f"{TRANSCRIPT_OPEN}\n{transcript}\n{TRANSCRIPT_CLOSE}\n\n{STANDALONE_REQUEST}"
    if extra is not None:
        user += f"\n\n{EXTRA_INSTRUCTIONS_OPEN}\n{extra}\n{EXTRA_INSTRUCTIONS_CLOSE}"
    out = [_Msg({"role": "system", "content": STANDALONE_SYSTEM_PROMPT}, "injected"), _user(user)]
    if cut_off is not None:
        out.append(_user(cut_off))
    return out


def _fit_standalone(scope: list[_Msg], limit: int | None, cut_off: str | None) -> list[_Msg] | None:
    extra = _prompt_extra(scope)
    transcript = _transcript(scope)
    full = _standalone_request(transcript, extra, cut_off)
    if limit is None or _estimate(full) < limit:
        return full
    lower, upper, fitted = 0, _ceil_div(_blen(transcript), APPROX_BYTES_PER_TOKEN), None
    while lower <= upper:
        mt = lower + (upper - lower) // 2
        cand = _standalone_request(truncate_middle_to_tokens(transcript, mt), extra, cut_off)
        if _estimate(cand) < limit:
            fitted, lower = cand, mt + 1
        elif mt == 0:
            break
        else:
            upper = mt - 1
    return fitted


# --- the rebuild (context.rs) -------------------------------------------------------------------------------
@dataclass
class Compacted:
    messages: list[dict]            # the context after compaction, system first
    summary: str                    # the summary as written, before any cut
    reduced_level: str | None = None   # "clipped" | "shape" | "omitted" when items after the summary were reduced
    reduced_messages: int = 0
    summary_cut: str | None = None     # "cut_off" | "too_long"


def _head(system: _Msg, carried: list[_Msg], summary: str) -> list[_Msg]:
    return [system, _user(PREVIOUS_USER_MESSAGES_PREAMBLE)] + list(carried) + \
        [_user(f"{SUMMARY_MESSAGE_HEAD}{summary}\n{COMPACTION_SUMMARY_CLOSE}")]


def _noted(text: str) -> str:
    return f"{text}\n\n{SUMMARY_CUT_NOTE}"


class _Rebuild:
    """rebuild_parts + KeptFitter."""

    def __init__(self, msgs: list[_Msg], tools_len: int, limit: int | None):
        self.system = msgs[0]
        self.tools_len = tools_len
        self.limit = limit
        reply = _last_assistant(msgs)
        reply = len(msgs) if reply is None else reply
        summarized, self.kept = msgs[:reply], list(msgs[reply:])
        self.carried = self._collect_users(summarized, self._carry_tokens())

    def _carry_tokens(self) -> int:
        if self.limit is None:
            return USER_CARRY_TOKENS
        fixed = _estimate([self.system, _user(PREVIOUS_USER_MESSAGES_PREAMBLE)], self.tools_len)
        return min(max(self.limit - fixed, 0) // USER_CARRY_ROOM_SHARE, USER_CARRY_TOKENS)

    @staticmethod
    def _collect_users(msgs: list[_Msg], max_tokens: int) -> list[_Msg]:
        selected, remaining = [], max_tokens
        for m in reversed([m for m in msgs if m.role == "user" and m.source == "history"]):
            cost = _estimate([m])
            if cost <= remaining:
                selected.append(m)
                remaining -= cost
                continue
            cut = _longest_fitting_cut(m, remaining, lambda c, rem=remaining: _estimate([c]) <= rem)
            if cut is not None:
                selected.append(cut)
            break
        selected.reverse()
        return selected

    def est(self, msgs):
        return _estimate(msgs, self.tools_len)

    def fits(self, msgs):
        return self.est(msgs) < self.limit

    def _units(self) -> list[list[int]]:
        k = self.kept
        if not k:
            return []
        exchange = [0] + [i for i in range(1, len(k)) if k[i].role == "tool"]
        return [exchange] + [[i] for i in range(1, len(k)) if k[i].role != "tool"]

    def fit(self, summary: str):
        units = self._units()
        for dropped in range(len(units) + 1):
            reduced = sorted(i for u in units[:dropped] for i in u)
            msgs = _head(self.system, self.carried, summary)
            view_index = len(msgs)
            msgs += [m for i, m in enumerate(self.kept) if i not in reduced]
            if not reduced:
                if self.fits(msgs):
                    return msgs, None
                continue
            base = self.est(msgs)
            room = self.limit - (base + 1)
            if room < 0:
                continue
            items = [it for i in reduced for it in _items(self.kept[i]) if it[0] != "assistant"]

            def view_cost(text, msgs=msgs, base=base):
                return max(self.est(msgs[:view_index] + [_user(text)] + msgs[view_index:]) - base, 0)
            level, text = _reduce(items, room, view_cost)
            msgs.insert(view_index, _user(text))
            if self.fits(msgs):
                return msgs, (level, len(reduced))
        return None

    def minimal(self, summary: str) -> list[_Msg]:
        msgs = _head(self.system, self.carried, summary)
        if self.kept:
            msgs.append(_user(REDUCED_VIEW_OMITTED))
        return msgs

    def cut_summary(self, summary: str) -> str | None:
        fixed = self.est(self.minimal(_noted("")))
        room = max(self.limit - (fixed + 1), 0)
        share = room * TRUNCATED_SUMMARY_SHARE // 100
        empty = _estimate([_user("")])
        return _longest_fitting_prefix(summary, lambda p: max(_estimate([_user(p)]) - empty, 0) <= share)

    def omitted(self, cut: str):
        msgs = self.minimal(_noted(cut))
        return msgs if self.fits(msgs) else None

    def replacement(self, text: str, cut_off: bool) -> Compacted | None:
        """fitted_replacement."""
        def done(msgs, red=None, cut=None):
            return Compacted([m.wire for m in msgs], text, red[0] if red else None, red[1] if red else 0, cut)
        if self.limit is None:
            msgs = _head(self.system, self.carried, _noted(text) if cut_off else text) + self.kept
            return done(msgs, None, "cut_off" if cut_off else None)
        if not cut_off:
            fitted = self.fit(text)
            if fitted is not None:
                return done(fitted[0], fitted[1])
        kept_text = self.cut_summary(text)
        if kept_text is None:
            return None
        cause = "cut_off" if cut_off else "too_long"
        if cut_off:
            fitted = self.fit(_noted(kept_text))
            if fitted is not None:
                return done(fitted[0], fitted[1], cause)
        msgs = self.omitted(kept_text)
        if msgs is None:
            return None
        return done(msgs, ("omitted", len(self.kept)) if self.kept else None, cause)

    def minimum_fits(self) -> bool:
        if self.limit is None:
            return True
        cut = self.cut_summary("x")
        return cut is not None and self.omitted(cut) is not None


# --- summary acceptance (context.rs) ------------------------------------------------------------------------
def _extract_summary(response: str):
    """(summary, delimited) or a rejection string."""
    response = _trim(response)
    if not response:
        return "empty_response"
    start = response.find(SUMMARY_OPEN)
    if start < 0:
        return "malformed_delimiters" if SUMMARY_CLOSE in response else (response, False)
    content_start = start + len(SUMMARY_OPEN)
    end = response.find(SUMMARY_CLOSE, content_start)
    if end < 0:
        return "malformed_delimiters"
    summary = _trim(response[content_start:end])
    if not summary:
        return "malformed_delimiters"
    return summary, True


def _partial_summary(response: str) -> str | None:
    response = _trim(response)
    i = response.find(SUMMARY_OPEN)
    partial = response if i < 0 else response[i + len(SUMMARY_OPEN):]
    j = partial.find(SUMMARY_CLOSE)
    partial = _trim(partial if j < 0 else partial[:j])
    return partial or None


def _accept(content: str | None, has_tool_calls: bool, finish_reason: str | None):
    """("summary", text) | ("rejected", reason) | ("cut_off", partial)."""
    if has_tool_calls:
        return "rejected", "tool_calls"
    response = content or ""
    cut_off = finish_reason == "length"
    ext = _extract_summary(response)
    if cut_off and (isinstance(ext, str) or not ext[1]):
        return "cut_off", _partial_summary(response)
    if isinstance(ext, str):
        return "rejected", ext
    return "summary", ext[0]


def summary_of(reply_text: str | None, has_tool_calls: bool, finish_reason: str | None = "stop") -> str | None:
    """The usable summary of a summary request's reply, or None (rejected → the next phase; cut off → retry)."""
    kind, value = _accept(reply_text, has_tool_calls, finish_reason)
    return value if kind == "summary" else None


def reasoning_limit_exceeded(reasoning_before_answer: str, limit_tokens: int = COMPACTION_REASONING_LIMIT_TOKENS) -> bool:
    """vibe/_completion.py `_ReasoningWatch`: an in-context summary reply whose reasoning (streamed before any
    text or tool call) passes the limit is stopped and reported as a reasoning-only reply cut at `length`
    (→ `Compaction.finish(None, [], "length")`, which goes to the cut-off retry)."""
    return _ceil_div(_blen(reasoning_before_answer), APPROX_BYTES_PER_TOKEN) > limit_tokens


# --- the compaction (execution.rs, orchestration.rs, projection.rs) -----------------------------------------
class CompactionFailed(Exception):
    def __init__(self, code: str, message: str):
        super().__init__(f"{code}: {message}")
        self.code = code
        self.message = message


ERR_REQUEST_TOO_LARGE = ("compaction_request_too_large",
                         "required compaction context cannot fit the configured token threshold")
ERR_REPLACEMENT_TOO_LARGE = ("compaction_replacement_too_large",
                             "compaction summary and required continuation context cannot fit the configured token threshold")
ERR_INVALID = {"empty_response": "compaction response was empty",
               "malformed_delimiters": "compaction response contained malformed <summary> delimiters",
               "tool_calls": "compaction response emitted tool calls"}
ERR_CUT_OFF = "compaction response reached the output token limit before a complete summary"


def _longer(saved, partial):
    if saved is not None and partial is not None and _blen(partial) > _blen(saved):
        return partial
    return saved if saved is not None else partial


class Compaction:
    """One automatic compaction: the summary requests in order and the rebuilt context.

    `phase` is "in_context", "standalone" or "cut_off_retry"; `request` the messages of the request to send now."""

    def __init__(self, messages: list[dict], tools: list[dict] | None, tracker: Tracker,
                 extra_instructions: str = "", injected=None):
        self.tracker = tracker
        self.tools = tools
        self.tools_len = _tools_core_len(tools)
        self.context = _wrap(messages, injected)
        self.scope = _summary_scope(self.context, extra_instructions)
        self.attempt = 0
        self.refit = None
        self.partial = None          # the cut-off retry's saved partial
        self.retry = 0               # the cut-off retry number
        phase = "in_context" if _last_assistant(self.scope) is not None else "standalone"
        fitted = self._fit(phase)
        if fitted is None:
            raise CompactionFailed(*ERR_REQUEST_TOO_LARGE)
        if not _Rebuild(self.context, self.tools_len, tracker.replacement_budget()).minimum_fits():
            raise CompactionFailed(*ERR_REPLACEMENT_TOO_LARGE)
        self.phase, self._request = fitted

    # projection.rs `fit`
    def _limit(self) -> int:
        budget = self.tracker.request_budget()
        return budget if self.refit is None else min(budget, self.refit)

    def _fit(self, phase: str):
        limit = self._limit()
        if phase == "in_context":
            req = _fit_in_context(self.scope, self.tools_len, limit)
            if req is not None:
                return phase, req
            phase = "standalone"
        req = _fit_standalone(self.scope, limit, CUT_OFF_RETRY if phase == "cut_off_retry" else None)
        return None if req is None else (phase, req)

    @property
    def request(self) -> list[dict]:
        return [m.wire for m in self._request]

    def request_estimate(self) -> int:
        if self.phase == "in_context":
            return _estimate(self._request, self.tools_len)
        return _estimate(self._request)

    def request_body(self, agent_body: dict) -> dict:
        """The body Vibe sends: the agent body with these messages; standalone without tools and with
        reasoning_effort "none" (the lowest the route takes)."""
        out = {}
        for k, v in agent_body.items():
            if k == "messages":
                out[k] = self.request
            elif k == "tools" or k == "tool_choice" or k == "parallel_tool_calls":
                if self.phase == "in_context":
                    out[k] = v
            elif k == "reasoning_effort" and self.phase != "in_context":
                out[k] = "none"
            else:
                out[k] = v
        return out

    def _next(self, phase: str) -> bool:
        self.attempt += 1
        fitted = self._fit(phase)
        if fitted is None:
            return False
        self.phase, self._request = fitted
        return True

    def _end(self, partial, error) -> Compacted:
        """continue_or_end without a next request: keep the longest cut-off text, or fail."""
        kept = _longer(self.partial, partial) if self.phase == "cut_off_retry" else partial
        if kept is None:
            raise CompactionFailed(*error)
        done = _Rebuild(self.context, self.tools_len, self.tracker.replacement_budget()).replacement(kept, True)
        if done is None:
            raise CompactionFailed(*error)
        self.tracker.compacted()
        return done

    def finish(self, content: str | None, tool_calls: list | None = None, finish_reason: str | None = "stop"):
        """The reply to the current request. Returns `Compacted`, or None when another request follows
        (`request`/`request_body` then hold it). Raises CompactionFailed when the compaction fails."""
        kind, value = _accept(content, bool(tool_calls), finish_reason)
        if kind == "summary":
            done = _Rebuild(self.context, self.tools_len, self.tracker.replacement_budget()).replacement(value, False)
            if done is None:
                raise CompactionFailed(*ERR_REPLACEMENT_TOO_LARGE)
            self.tracker.compacted()
            return done
        if kind == "rejected":
            return self.failed(("invalid_compaction_summary", ERR_INVALID[value]))
        partial = value if value is not None and _trim(value) else None
        if self.phase in ("in_context", "standalone"):
            retry, saved = 1, partial
        elif self.retry >= SUMMARY_CUT_OFF_RETRIES:
            return self._end(partial, ("invalid_compaction_summary", ERR_CUT_OFF))
        else:
            retry, saved = self.retry + 1, _longer(self.partial, partial)
        old = (self.phase, self.retry, self.partial)
        self.retry, self.partial = retry, saved
        if self._next("cut_off_retry"):
            return None
        self.phase, self.retry, self.partial = old
        return self._end(partial, ("invalid_compaction_summary", ERR_CUT_OFF))

    def failed(self, error=("completion_failed", "the summary request failed")):
        """An HTTP failure (after Vibe's own retries) or a rejected summary: standalone after in-context;
        otherwise the end (the saved cut-off text, or CompactionFailed)."""
        if self.phase == "in_context" and self._next("standalone"):
            return None
        return self._end(None, error)

    def refused(self):
        """The provider refused the summary request as too long (context_overflow): grow the factor, refit
        the same phase under 3/4 of the refused estimate."""
        refused = self.request_estimate()
        t = self.tracker
        t.correction = t.correction.after_refusal(t.window, refused)
        limit = refit_limit(refused)
        self.refit = limit if self.refit is None else min(self.refit, limit)
        if self._next(self.phase):
            return None
        return self._end(None, ("context_overflow", "The provider refused the compaction request as too long even at "
                                                    "its smallest size. Check the model's context window."))


# --- the brief's function interface -------------------------------------------------------------------------
def in_context_messages(messages: list[dict], tools: list[dict] | None = None, tracker: Tracker | None = None,
                        extra_instructions: str = "") -> list[dict] | None:
    """The in-context summary request's messages (None when the context has no reply or the request cannot
    fit: Vibe then goes straight to the standalone request)."""
    scope = _summary_scope(_wrap(messages), extra_instructions)
    if _last_assistant(scope) is None:
        return None
    req = _fit_in_context(scope, _tools_core_len(tools), tracker.request_budget() if tracker else None)
    return None if req is None else [m.wire for m in req]


def standalone_messages(messages: list[dict], tracker: Tracker | None = None, cut_off: bool = False,
                        extra_instructions: str = "") -> list[dict] | None:
    """[system, user transcript] (plus the cut-off instruction) of the fallback request."""
    scope = _summary_scope(_wrap(messages), extra_instructions)
    req = _fit_standalone(scope, tracker.request_budget() if tracker else None, CUT_OFF_RETRY if cut_off else None)
    return None if req is None else [m.wire for m in req]


def rebuilt_messages(messages: list[dict], summary: str, tracker: Tracker | None = None,
                     tools: list[dict] | None = None, cut_off: bool = False) -> list[dict] | None:
    """The context after compaction (system first, unchanged); None when even the smallest rebuild is too big."""
    r = _Rebuild(_wrap(messages), _tools_core_len(tools), tracker.replacement_budget() if tracker else None)
    done = r.replacement(summary, cut_off)
    return None if done is None else done.messages
