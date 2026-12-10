"""Hermes Agent 0.22.6's wire as a host adapter: the Chat Completions bodies it sends on Harbor's route (provider
`custom`, `api_mode: chat_completions`), its event-stream reading, the per-reply clean-ups it does before tools
run, and its model-metadata probes with their caches.

Ported from Hermes Agent 0.22.6 (github.com/NousResearch/hermes-agent, tag v0.22.6, commit f0d94882), MIT,
Copyright (c) 2025 Nous Research. Sources: agent/transports/chat_completions.py, agent/turn_context.py,
agent/turn_request_assembly.py, agent/message_sanitization.py, agent/conversation_loop.py,
agent/turn_tool_validation.py, agent/agent_runtime_helpers.py, run_agent.py, agent/title_generator.py,
agent/model_metadata.py (research/hermes-versions/request-assembly.md, side-calls.md); the stream reader from
agent/chat_completion_helpers.py, agent/chat_completion_helpers_tool_calls.py, agent/reasoning_summaries.py.
"""
from __future__ import annotations

import hashlib
import json
import re
from dataclasses import dataclass, field
from difflib import get_close_matches
from typing import Any, Callable

from fausth.values import parse_json

REASONING_EFFORTS = ("none", "minimal", "low", "medium", "high", "xhigh", "max")
# agent/title_generator.py `_TITLE_RESPONSE_FORMAT`
TITLE_RESPONSE_FORMAT = {
    "type": "json_schema",
    "json_schema": {"name": "session_title", "strict": True, "schema": {
        "type": "object", "properties": {"title": {"type": "string"}}, "required": ["title"],
        "additionalProperties": False}},
}
# agent/title_generator.py `_CONTROL_WRAPPERS`: stripped from the opening message before it is titled
CONTROL_WRAPPERS = tuple((f"<{t}>", f"</{t}>") for t in (
    "command-message", "command-name", "command-args", "local-command-caveat", "local-command-stderr",
    "local-command-stdout", "task-notification", "system-reminder", "ide_opened_file", "ide_selection"))


def dumps(body: Any) -> str:
    """How httpx 0.28 writes the OpenAI SDK's body: compact, UTF-8 (no ASCII escapes), keys as inserted."""
    return json.dumps(body, ensure_ascii=False, separators=(",", ":"))


# ---------------------------------------------------------------- request bodies

@dataclass
class WireConfig:
    model: str
    effort: str = "medium"  # Harbor passes no --reasoning: the custom profile's default; the wrapper says "high"


@dataclass
class Notes:
    """What the host learnt about calls while the run went on, which only Hermes's wire shows."""
    validation_ids: set[str] = field(default_factory=set)  # results Hermes writes in its validation step
    dropped_ids: set[str] = field(default_factory=set)  # duplicate calls Hermes removes from the reply
    pruned_ids: set[str] = field(default_factory=set)  # calls that came without an id: never on the wire (gap 12)


def main_body(request: dict[str, Any], cfg: WireConfig, notes: Notes | None = None) -> dict[str, Any]:
    """The main-loop body (request-assembly.md §2-§4), from the engine's neutral request.

    Keys: messages, model, reasoning_effort, stream, stream_options, tools. Every string content is stripped.
    Earlier assistant turns carry their reasoning under `reasoning` and `reasoning_content` (the custom route's
    carriers), tool calls the engine's argument text (`sorted_ascii`). Tool results keep the key order of the
    constructor that made them: `role, content, tool_call_id` for a tool's answer, `role, tool_call_id, content`
    for the results Hermes's validation step writes (unknown names, invalid JSON), which also come first in a
    mixed batch. Calls Hermes drops as duplicates never reach the request (the post_response hook's `modify`, Fausth
    0.7). Calls that came without an id (`notes.pruned_ids`) are left out with their results: before the next request Hermes prunes such a call from its assistant row as
    unanswered (agent_runtime_helpers._prune_unanswered_tool_calls, via repair_message_sequence_with_cursor in
    turn_iteration_prep) and drops its result, which carries an empty `tool_call_id`, on the send path
    (agent_runtime_helpers._drop_results_without_ids, in sanitize_api_messages). A row left with neither text nor
    calls goes as thinking-only does.
    """
    notes = notes or Notes()
    messages: list[dict[str, Any]] = [{"role": "system", "content": request["system"].strip()}]
    pending: list[dict[str, Any]] = []  # the tool messages that follow one assistant message

    def flush() -> None:
        first = [m for m in pending if m["tool_call_id"] in notes.validation_ids]
        messages.extend(first + [m for m in pending if m["tool_call_id"] not in notes.validation_ids])
        pending.clear()

    for m in request["messages"]:
        if m["role"] != "tool":
            flush()
        if m["role"] == "user":
            if messages[-1]["role"] == "user":  # adjacent users merge once a thinking-only turn is dropped
                messages[-1]["content"] = (messages[-1]["content"] + "\n\n" + m["text"]).strip()
            else:
                messages.append({"role": "user", "content": m["text"].strip()})
        elif m["role"] == "assistant":
            calls = [c for c in m["tool_calls"] if c["call_id"] not in notes.pruned_ids]
            if not m["text"].strip() and not calls:
                continue  # thinking-only turns are dropped on the wire (drop_thinking_only_and_merge_users)
            out: dict[str, Any] = {"role": "assistant", "content": m["text"].strip()}
            reasoning = m.get("reasoning")
            if isinstance(reasoning, str) and reasoning.strip():
                out["reasoning"] = reasoning
                out["reasoning_content"] = reasoning
            if calls:
                out["tool_calls"] = [{"id": c["call_id"], "type": "function",
                                      "function": {"name": c["tool"], "arguments": _args_text(c)}} for c in calls]
            messages.append(out)
        else:
            if m["call_id"] in notes.pruned_ids:
                continue
            if m["call_id"] in notes.validation_ids:
                pending.append({"role": "tool", "tool_call_id": m["call_id"], "content": m["text"].strip()})
            else:
                pending.append({"role": "tool", "content": m["text"].strip(), "tool_call_id": m["call_id"]})
    flush()
    body: dict[str, Any] = {"messages": messages, "model": cfg.model}
    if cfg.effort:
        body["reasoning_effort"] = cfg.effort
    body["stream"] = True
    body["stream_options"] = {"include_usage": True}
    if request["tools"]:
        body["tools"] = [{"type": "function", "function": {"name": t["name"], "description": t["description"],
                                                           "parameters": t["input"]}} for t in request["tools"]]
    return body


def _args_text(call: dict[str, Any]) -> str:
    from fausth.render import args_text
    return args_text(call)


def title_body(request: dict[str, Any], model: str) -> dict[str, Any]:
    """The title request (side-calls.md §2): not streamed, no tools, no max_tokens (dropped for a custom
    endpoint), `reasoning_effort: "none"` and the JSON-schema `response_format`."""
    messages = [{"role": "system", "content": request["system"]}]
    messages += [{"role": "user", "content": m["text"]} for m in request["messages"] if m["role"] == "user"]
    return {"messages": messages, "model": model, "reasoning_effort": "none", "response_format": TITLE_RESPONSE_FORMAT}


def title_task(text: str, max_chars: int) -> str:
    """build_title_input for a typed opening message: control wrappers stripped (strip_control_wrappers), then cut."""
    current = (text or "").strip()
    for _ in range(len(CONTROL_WRAPPERS) * 2):
        lowered, stripped = current.lower(), current
        for open_tag, close_tag in CONTROL_WRAPPERS:
            if not lowered.startswith(open_tag):
                continue
            end = lowered.find(close_tag)
            if end == -1:
                stripped = current[len(open_tag):].strip()
            else:
                stripped = (current[end + len(close_tag):].strip() or current[len(open_tag):end].strip()).strip()
            break
        if stripped == current:
            break
        current = stripped
    return current[:max_chars]


# ---------------------------------------------------------------- answers

@dataclass
class Answer:
    text: str = ""
    reasoning: str = ""
    tool_calls: list[dict[str, Any]] = field(default_factory=list)  # {id, name, arguments}
    usage: dict[str, Any] | None = None
    finish_reason: str | None = None
    unfed: int = 0  # tool-call deltas Hermes's stream reader never fed (their chunk's text was held back)


SSE_FIELDS = ("event", "data", "id", "retry")  # chat_completion_helpers._PROVIDER_STREAM_SSE_FIELDS
ROUTER_TIMEOUT_SHIM = "Connect timeout, please try again later."  # transports/chat_completions._ROUTER_TIMEOUT_SHIM


def may_be_sse(text: str) -> bool:
    """chat_completion_helpers._provider_stream_text_may_be_sse: True while streamed text still looks like an
    SSE control block. A stripped text starting with `:` (an SSE comment) counts, so does a known field
    (`data:` …) or the unfinished start of one on the last line."""
    stripped = (text or "").lstrip()
    if not stripped:
        return False
    lines = stripped.splitlines()
    trailing_newline = stripped.endswith(("\n", "\r"))
    saw_sse_field = False
    for index, raw_line in enumerate(lines):
        line = raw_line.rstrip("\r")
        if line == "":
            continue
        if line.startswith(":"):
            saw_sse_field = True
            continue
        name, sep, _value = line.partition(":")
        name = name.strip().lower()
        if sep and name in SSE_FIELDS:
            saw_sse_field = True
            continue
        if index == len(lines) - 1 and not trailing_newline and any(f.startswith(name) for f in SSE_FIELDS):
            return True
        return False
    return saw_sse_field


def shim_may_follow(text: str) -> bool:
    """transports/chat_completions.router_timeout_shim_may_follow: the text is still a prefix of a router's
    timeout sentinel (whitespace alone is)."""
    return bool(text) and ROUTER_TIMEOUT_SHIM.startswith(text.lstrip())


def _glue_reasoning(previous: str, delta: str) -> str:
    """reasoning_summaries.separate_glued_reasoning_blocks: a delta that opens a closed bold heading right after
    text that isn't whitespace gets a paragraph break first."""
    glued = previous and delta and not previous[-1].isspace() and delta.startswith("**") and "**" in delta[2:]
    return f"\n\n{delta}" if glued else delta


def _text(content: Any) -> str:
    """message_content.flatten_message_text(…, sep="") for a delta's content: a string, or a list of parts."""
    if content is None:
        return ""
    if isinstance(content, str):
        return content
    if isinstance(content, list):
        parts = (p if isinstance(p, str) else p.get("text") if isinstance(p, dict) else None for p in content)
        return "".join(p for p in parts if isinstance(p, str) and p)
    return content.get("text", "") if isinstance(content, dict) else str(content)


class ToolCalls:
    """chat_completion_helpers_tool_calls._ToolCallAccumulator: streamed tool-call deltas put together into slots.

    A delta lands in the slot of its `index` (0 when it has none). Ollama-style endpoints reuse one index for a
    parallel batch, so a new id at a seen index opens a fresh slot when the delta is named and either names
    another tool or the current call's arguments have closed. A name is assigned, not appended; argument pieces
    are joined at the end (`materialize`). A slot whose first delta never arrived has no id and no name.
    """

    def __init__(self) -> None:
        self.acc: dict[int, dict[str, Any]] = {}
        self._last_id_at_idx: dict[Any, str] = {}
        self._active_slot_by_idx: dict[Any, int] = {}
        self._parts: dict[int, list[str]] = {}
        self._scan: dict[int, tuple[int, int, bool, bool, bool]] = {}

    def _arguments_closed(self, slot: int) -> bool:
        parts = self._parts.get(slot, [])
        done, depth, in_string, escaped, started = self._scan.get(slot, (0, 0, False, False, False))
        for ch in "".join(parts[done:]):
            if in_string:
                if escaped:
                    escaped = False
                elif ch == "\\":
                    escaped = True
                elif ch == '"':
                    in_string = False
            elif ch == '"':
                in_string = True
            elif ch in "{[":
                depth, started = depth + 1, True
            elif ch in "}]":
                depth -= 1
        self._scan[slot] = (len(parts), depth, in_string, escaped, started)
        return started and depth == 0 and not in_string

    def _starts_new_call(self, tc: dict[str, Any], slot: int) -> bool:
        name = (tc.get("function") or {}).get("name")
        if not name:
            return False
        if name != self.acc.get(slot, {}).get("name"):
            return True
        return self._arguments_closed(slot)

    def feed(self, tc: dict[str, Any]) -> None:
        raw_idx = tc.get("index")
        if raw_idx is None:
            raw_idx = 0
        tc_id = tc.get("id")
        delta_id = tc_id or ""
        if isinstance(tc_id, int):
            tc_id = str(tc_id)
        self._active_slot_by_idx.setdefault(raw_idx, raw_idx)
        if (delta_id and raw_idx in self._last_id_at_idx and delta_id != self._last_id_at_idx[raw_idx]
                and self._starts_new_call(tc, self._active_slot_by_idx[raw_idx])):
            self._active_slot_by_idx[raw_idx] = max(self.acc, default=-1) + 1
        if delta_id:
            self._last_id_at_idx[raw_idx] = delta_id
        idx = self._active_slot_by_idx[raw_idx]
        entry = self.acc.setdefault(idx, {"id": tc_id or "", "name": "", "arguments": ""})
        parts = self._parts.setdefault(idx, [])
        if tc_id:
            entry["id"] = tc_id
        f = tc.get("function")
        if f:
            if f.get("name"):
                entry["name"] = f["name"]
            if f.get("arguments"):
                parts.append(f["arguments"])

    def materialize(self) -> list[dict[str, Any]]:
        for idx, parts in self._parts.items():
            self.acc[idx]["arguments"] = "".join(parts)
        return [self.acc[i] for i in sorted(self.acc)]


def parse_stream(text: str) -> Answer:
    """A streamed Chat Completions answer read as Hermes's stream reader reads it
    (chat_completion_helpers._StreamingCall._call_chat_completions and _finish_chat_stream).

    The first choice of each chunk counts. Its finish_reason and usage are read first. Reasoning
    (`reasoning_content`, else `reasoning`) is joined, with a break before a glued bold heading. Text is joined
    whole, but until the first tool call has been fed a text delta can be **held back** for display: one that may
    be an SSE control block (`may_be_sse`; a lone ":" is one), one after held-back text, or, before any text was
    shown, text that is still a prefix of a router's timeout sentinel (`shim_may_follow`; whitespace is). The
    reader then skips the rest of that chunk, so **the tool-call deltas of a chunk whose text was held back are
    never fed**: when they opened a call (its id and name), the later argument pieces land in a slot with no id
    and no name. Held-back text is released when it can no longer be either, or when a chunk brings tool calls.
    """
    a = Answer()
    calls = ToolCalls()
    reasoning_parts: list[str] = []
    pending: list[str] = []  # held-back text (pending_text_parts)
    shown = False  # deltas_were_sent: some text went to the display

    def flush() -> None:  # _flush_pending_stream_text
        nonlocal shown
        if pending and not calls.acc:
            shown = True
        pending.clear()

    for line in text.split("\n"):
        line = line.strip()
        if not line.startswith("data:"):
            continue
        data = line[5:].strip()
        if data == "[DONE]" or not data:
            continue
        chunk = json.loads(data)
        choices = chunk.get("choices") or []
        if not choices:
            if chunk.get("usage"):
                a.usage = chunk["usage"]
            continue
        choice = choices[0]
        delta = choice.get("delta") or {}
        a.finish_reason = choice.get("finish_reason") or a.finish_reason
        if chunk.get("usage"):
            a.usage = chunk["usage"]
        reasoning = delta.get("reasoning_content") or delta.get("reasoning")
        if isinstance(reasoning, str) and reasoning:
            reasoning_parts.append(_glue_reasoning(reasoning_parts[-1] if reasoning_parts else "", reasoning))
        content = _text(delta.get("content"))
        if content:
            a.text += content
            if calls.acc:
                pass  # shown as suppressed text (_route_suppressed_text); the chunk's calls are still fed
            elif pending or may_be_sse(content) or (not shown and shim_may_follow(a.text)):
                pending.append(content)
                held = "".join(pending)
                if not (may_be_sse(held) or shim_may_follow(held)):
                    flush()
                a.unfed += len(delta.get("tool_calls") or [])
                continue
            else:
                shown = True
        if delta.get("tool_calls"):
            flush()
            for tc in delta["tool_calls"]:
                calls.feed(tc)
    a.reasoning = "".join(reasoning_parts)
    a.tool_calls = calls.materialize()
    return a


def parse_plain(text: str) -> Answer:
    body = json.loads(text)
    message = (body.get("choices") or [{}])[0].get("message") or {}
    reasoning = message.get("reasoning_content") or message.get("reasoning") or ""
    return Answer(text=message.get("content") or "", reasoning=reasoning if isinstance(reasoning, str) else "",
                  usage=body.get("usage"), finish_reason=(body.get("choices") or [{}])[0].get("finish_reason"))


def json_error(raw: str) -> str | None:
    """CPython's message for an argument text `json.loads` rejects (Hermes runs on 3.14), else None."""
    try:
        json.loads(raw)
        return None
    except json.JSONDecodeError as e:
        return str(e)


def is_cut_off(raw: str) -> bool:
    """Hermes's test for arguments cut off mid-stream: the stripped text doesn't end in } or ]."""
    return not (raw or "").rstrip().endswith(("}", "]"))


def to_fausth(a: Answer, names: dict[str, str] | None = None) -> dict[str, Any]:
    """The engine's response (spec §14). `names` maps a call id to the name Hermes repaired it to."""
    out: dict[str, Any] = {"text": a.text}
    if a.reasoning:
        out["reasoning"] = a.reasoning
    calls = []
    for c in a.tool_calls:
        name = (names or {}).get(c["id"], c["name"])
        call: dict[str, Any] = {"tool": name}
        if c["id"]:
            call["call_id"] = c["id"]
        raw = c["arguments"]
        if not raw or not raw.strip():
            call["args"] = {}  # Hermes turns empty arguments into "{}"
        else:
            err = json_error(raw)
            try:
                value = parse_json(raw) if err is None else None
            except ValueError as e:  # JSON Python reads but Fausth can't hold (NaN, a lone surrogate): §9.4
                err = str(e)
            if err is None:
                call["args"], call["raw"] = value, raw
            else:
                call["malformed"], call["parse_error"] = raw, err
        calls.append(call)
    if calls:
        out["tool_calls"] = calls
    if isinstance(a.usage, dict):
        out["usage"] = a.usage
    return out


# ---------------------------------------------------------------- what Hermes does to a reply before tools run

def repair_tool_name(name: str, valid: set[str]) -> str | None:
    """agent_runtime_helpers.repair_tool_call_name: a mistyped tool name mapped to a real one, else None."""
    if not name:
        return None
    for sep in ('"', "'", "<", ">"):
        i = name.find(sep)
        if i > 0:
            name = name[:i]
    if not name:
        return None

    def norm(s: str) -> str:
        return s.lower().replace("-", "_").replace(" ", "_")

    def camel(s: str) -> str:
        return re.sub(r"(?<!^)(?=[A-Z])", "_", s).lower()

    def strip_suffix(s: str) -> str | None:
        lc = s.lower()
        return next((s[: -len(sfx)].rstrip("_-") for sfx in ("_tool", "-tool", "tool") if lc.endswith(sfx)), None)

    lowered = name.lower()
    if lowered in valid:
        return lowered
    if norm(name) in valid:
        return norm(name)
    cands = {name, lowered, norm(name), camel(name)}
    for _ in range(2):
        extra: set[str] = set()
        for c in cands:
            s = strip_suffix(c)
            if s:
                extra.update((s, norm(s), camel(s)))
        cands |= extra
    for c in cands:  # Hermes iterates a set too: with two hits the choice follows Python's string hashing
        if c and c in valid:
            return c
    matches = get_close_matches(lowered, valid, n=1, cutoff=0.7)
    return matches[0] if matches else None


def duplicate_ids(a: Answer) -> set[str]:
    """run_agent._deduplicate_tool_calls: a second call with the same name and canonical arguments (first wins)."""
    seen, dropped = set(), set()
    for c in a.tool_calls:
        args = c["arguments"]
        try:
            args = json.dumps(json.loads(args), separators=(",", ":"), sort_keys=True)
        except (TypeError, ValueError):
            pass
        key = (c["name"], args)
        if key in seen:
            dropped.add(c["id"])
        seen.add(key)
    return dropped


def deterministic_call_id(name: str, arguments: str, index: int) -> str:
    """message_sanitization.deterministic_call_id: the id build_assistant_message gives a call that came without
    one (`_assistant_tool_call_dict`)."""
    seed = f"{name}:{arguments}:{index}"
    return f"call_{hashlib.sha256(seed.encode('utf-8', errors='replace')).hexdigest()[:12]}"


def uniquify_ids(calls: list[dict[str, Any]], taken: set[str]) -> None:
    """message_sanitization.uniquify_tool_call_ids: an id already used in the session (or earlier in this reply)
    becomes `<id>_d<n>`, the smallest n >= 2 not taken. Blank ids are left alone. Mutates `calls`."""
    seen = set(taken)
    for c in calls:
        cid = (c["id"] or "").strip().split("|", 1)[0]
        if not cid:
            continue
        if cid not in seen:
            seen.add(cid)
            continue
        new = next(f"{cid}_d{n}" for n in range(2, len(seen) + 3) if f"{cid}_d{n}" not in seen)
        seen.add(new)
        c["id"] = new


PROVIDER_ID_PREFIXES = ("chatcmpl-tool-",)  # message_sanitization._PROVIDER_TOOL_ID_PREFIXES


def normalize_provider_ids(calls: list[dict[str, Any]]) -> None:
    """message_sanitization.normalize_provider_tool_call_ids: in a reply with two or more calls whose ids all start
    with `chatcmpl-tool-` (vLLM-style ids, as KIT sends), each id becomes `call_` + the first 12 hex digits of the
    SHA-256 of the id. A single call keeps its id. Mutates `calls`."""
    if len(calls) < 2 or not all((c["id"] or "").strip().startswith(PROVIDER_ID_PREFIXES) for c in calls):
        return
    for c in calls:
        primary, sep, item = c["id"].strip().partition("|")
        primary = primary.strip()
        if primary.startswith(PROVIDER_ID_PREFIXES):
            digest = hashlib.sha256(primary.encode("utf-8", "surrogatepass")).hexdigest()[:12]
            c["id"] = f"call_{digest}{sep}{item}"


# ---------------------------------------------------------------- model-metadata probes (side-calls.md §1)

CONTEXT_KEYS = ("context_length", "context_window", "context_size", "max_context_length", "max_position_embeddings",
                "max_model_len", "max_input_tokens", "max_sequence_length", "max_seq_len", "n_ctx_train", "n_ctx",
                "ctx_size")
# The one entry of Hermes's DEFAULT_CONTEXT_LENGTHS catalog the recordings need (agent/model_metadata.py).
CATALOG = {"glm-5.3-flash": 1_310_720}
DEFAULT_FALLBACK_CONTEXT = 256_000
MODELS_TTL = 300.0  # _ENDPOINT_MODEL_CACHE_TTL
VERDICT_TTL = 3600.0  # _ENDPOINT_PROBE_TTL_SECONDS, a server type found
NEGATIVE_VERDICT_TTL = 300.0  # _ENDPOINT_PROBE_FAILURE_TTL_SECONDS, none found

Request = tuple[str, str, str]  # (method, url path after /r/<id>, body)
Answers = Callable[[str, str], tuple[int, str]]  # (method, url path) -> (status, body) as recorded


class ProbeProcess:
    """One Hermes process's metadata caches, replayed against recorded answers and times.

    Paths are relative to the proxy's `/r/<id>`, with the base URL ending in `/v1` (Harbor's). The endpoint is local
    (Tailscale CGNAT), so `/models` lookups run the server-type waterfall first, and nothing is memoised on disk.
    `send` receives each request the process sends; `answers` says how the endpoint answered it.
    """

    def __init__(self, model: str, answers: Answers, send: Callable[[Request, float], None]) -> None:
        self.model, self.answers, self.send = model, answers, send
        self.verdict: tuple[str | None, float] | None = None
        self.models: tuple[dict[str, Any], float] | None = None

    def _get(self, path: str, now: float, *, record: bool = True) -> tuple[int, str]:
        if record:
            self.send(("GET", path, ""), now)
        return self.answers("GET", path)

    def detect_server_type(self, now: float, *, recorded: bool = True) -> str | None:
        """detect_local_server_type: the waterfall, stopping at the first verdict; cached in memory."""
        if self.verdict is not None:
            value, t = self.verdict
            if now - t < (VERDICT_TTL if value is not None else NEGATIVE_VERDICT_TTL):
                return value
        result = None
        legs = (("lm-studio", ("/api/v1/models",), lambda b: True),
                ("ollama", ("/api/tags",), lambda b: "models" in _json(b)),
                ("llamacpp", ("/v1/props", "/props"), lambda b: "default_generation_settings" in b),
                ("vllm", ("/version",), lambda b: "version" in _json(b)))
        for name, paths, check in legs:
            status, body = 0, ""
            for p in paths:
                status, body = self._get(p, now, record=recorded)
                if status == 200:
                    break
            if status == 200 and check(body):
                result = name
                break
        self.verdict = (result, now)
        return result

    def fetch_models(self, now: float) -> dict[str, Any]:
        """fetch_endpoint_model_metadata: `/models` after the waterfall, cached 300 s; {} cached too."""
        if self.models is not None and now - self.models[1] < MODELS_TTL:
            return self.models[0]
        self.detect_server_type(now)
        result: dict[str, Any] = {}
        for path in ("/v1/models", "/models"):
            status, body = self._get(path, now)
            if status in (401, 403):
                break
            if 200 <= status < 300:
                result = {m.get("id"): m for m in _json(body).get("data", []) if isinstance(m, dict)}
                break
        self.models = (result, now)
        return result

    def context_length(self, now: float) -> int:
        """get_model_context_length for a custom local endpoint: `/models`, the local probes, Ollama's /api/show,
        then the catalog (agent/model_metadata.py `_resolve_custom_endpoint_context_length`)."""
        found = _context_from(self.fetch_models(now), self.model)
        if found:
            return found
        server_type = self.detect_server_type(now)
        if server_type is None:  # _query_local_context_length: only the /v1/models list for an unknown server
            status, body = self._get("/v1/models", now)
            if status == 200:
                found = _context_from({m.get("id"): m for m in _json(body).get("data", []) if isinstance(m, dict)},
                                      self.model)
                if found:
                    return found
        self.send(("POST", "/api/show", json.dumps({"name": self.model}, separators=(",", ":"))), now)
        status, body = self.answers("POST", "/api/show")
        if status == 200:
            info = _json(body).get("model_info", {})
            for k, v in info.items():
                if "context_length" in k and isinstance(v, (int, float)) and v >= 1024:
                    return int(v)
        lowered = self.model.lower()
        hits = [k for k in CATALOG if k in lowered]
        return CATALOG[max(hits, key=len)] if hits else DEFAULT_FALLBACK_CONTEXT


def _context_from(models: dict[str, Any], model: str) -> int | None:
    entry = models.get(model)
    if entry is None and len(models) == 1:
        entry = next(iter(models.values()))
    elif entry is None and model:
        entry = next((e for k, e in models.items() if isinstance(k, str) and (model in k or k in model)), None)
    value = entry.get("context_length") if isinstance(entry, dict) else None
    return value if isinstance(value, int) else None


def _json(text: str) -> dict[str, Any]:
    try:
        v = json.loads(text)
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}
