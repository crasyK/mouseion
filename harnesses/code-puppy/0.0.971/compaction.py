"""Code Puppy 0.0.971's history compaction: pydantic-ai-harness 0.64.0's SummarizingCompaction as Code Puppy configures
it (capabilities/compaction.py: threshold 0.85 of the window, 128,000 tokens assumed; protected tail
`protected_token_count`, default 50,000, capped at 75 % of the window).

Ported from pydantic-ai-harness 0.64.0 (compaction/_summarizing_compaction.py format_transcript, write_summary,
_message_element; _message_text.py) and pydantic-ai 2.64.0 (_framing.py neutralize_tags), MIT License, Copyright (c)
Pydantic Services Inc. Research: research/code-puppy-versions/compaction.md.

The summary request: the summarizer's own system prompt and one user message, the summary prompt with an XML
transcript of the messages being dropped (the task included), the previous summary anchored after it from the
second compaction on. Each part of the dropped history is one `<message>` element: the user's text, the no-output
feedback (`retry_feedback`, cause `no_output`), an assistant's text, each call's `call.args` as Python holds it
(`json.dumps` of the validated arguments for a call that ran, else the text), each result as `str()` of the object
the tool returned, and a failed call's feedback (`retry_feedback`, causes `validation_error` and `unknown_tool`),
which comes before the results of its reply. Results and feedback are cut at 500 characters with `[...]`. The
compacted context is the task, the summary as a user message of its own, and the protected tail.

When it compacts and how much it keeps are what the original's token estimate decides (context_accounting.py and
pydantic-ai-harness's estimator). A replay takes both from the recording (NOTES.md gap 6); live mode estimates with
2.5 characters per token over the request's texts, an approximation.
"""
from __future__ import annotations

import html
import json
import re
from typing import Any

import tools
import wire

PROMPT = """\
You are a context summarization assistant.  The conversation below will be replaced by your summary, so it must \
carry everything needed to continue the task.

Write the summary under these exact section headings, omitting a section only if it has no content:

## Intent
The user's overall goal and any standing constraints or preferences.

## Key decisions
Choices made and the reasoning, so they are not relitigated.

## Artifacts
Files, paths, identifiers, commands, and APIs touched -- quote exact names.

## Current state
What is done and what is in progress right now.

## Next steps
The immediate actions still required to finish the task.

## Open questions
Unresolved questions or blockers.

Focus on results, not a replay of completed actions.  Respond ONLY with the summary -- no preamble, no markdown \
fences.

<messages>
{messages}
</messages>"""
INCREMENTAL = ("An anchored summary from earlier compaction is provided below in <previous-summary>. Update it using "
               "the conversation above: preserve still-true details, remove stale details, and merge in new facts.  "
               "Keep the same section structure.")
TOOL_RETURN_MAX = 500

_FRAMING = ("system", "tool_result", "assistant_thinking", "context", "context_diff", "validation_errors",
            "retry_feedback", "conversation_summary")


def _openers(*tags: str) -> re.Pattern[str]:
    names = "|".join(re.escape(t) for t in tags)
    return re.compile(rf"<(?=\s*(?:/\s*)?(?:{names})(?=[\s/>]|$))", re.IGNORECASE)


DATA_TAGS = _openers(*_FRAMING)
TRANSCRIPT_TAGS = re.compile(r"<(?=\s*(?:/\s*)?(?:messages?|previous-summary|harness_data)(?:[\s/>]|$))", re.IGNORECASE)


def neutralize(text: str) -> str:
    return TRANSCRIPT_TAGS.sub("&lt;", DATA_TAGS.sub("&lt;", text))


def _cut(text: str, n: int | None) -> str:
    if n is None or len(text) <= n:
        return text
    return "[...]"[:n] if n <= 5 else text[:n - 5] + "[...]"


def element(role: str, content: str, name: str | None = None, cause: str | None = None,
            max_chars: int | None = None, core_framed: bool = False) -> str:
    attrs = "".join(f' {k}="{html.escape(v)}"' for k, v in (("name", name), ("cause", cause)) if v is not None)
    body = TRANSCRIPT_TAGS.sub("&lt;", content) if core_framed else neutralize(content)
    return f'<message role="{role}"{attrs}>\n{_cut(body, max_chars)}\n</message>'


def wrap_summary(summary: str) -> str:
    return wire.SUMMARY_PREFIX + DATA_TAGS.sub("&lt;", summary) + wire.SUMMARY_SUFFIX


def is_summary(m: dict[str, Any]) -> bool:
    return m["role"] == "user" and m["text"].startswith(wire.SUMMARY_PREFIX) and m["text"].endswith(wire.SUMMARY_SUFFIX)


def transcript(messages: list[dict[str, Any]], notes: wire.Notes) -> str:
    """format_transcript(…, skip_previous_summary=True) of the engine's context messages."""
    els: list[str] = []
    i = 0
    while i < len(messages):
        m = messages[i]
        if m["role"] == "user":
            if is_summary(m):
                pass
            elif m["text"] == wire.NO_OUTPUT and i > 0:
                els.append(element("retry_feedback", m["text"], cause="no_output", max_chars=TOOL_RETURN_MAX,
                                   core_framed=True))
            else:
                els.append(element("user", m["text"]))
            i += 1
            continue
        if m["role"] == "assistant":
            calls = {c["call_id"]: c for c in m.get("tool_calls") or []}
            kept = notes.kept(m)
            # the response's parts in order: each TextPart as kept (emoji_filter, wire.py), each call
            order = kept.order if kept is not None else (
                ([("text", m["text"])] if m.get("text") else []) + [("call", c) for c in calls])
            for kind, v in order:
                if kind == "text":
                    els.append(element("assistant", v))
                elif v in calls:
                    c = calls[v]
                    o = notes.outcomes.get(v)
                    els.append(element("tool_call", o.call_args if o else c.get("raw", ""), name=c["tool"]))
            j = i + 1
            retried, returned = [], []
            while j < len(messages) and messages[j]["role"] == "tool":
                t = messages[j]
                c = calls.get(t["call_id"], {"tool": t.get("tool", "")})
                o = notes.outcomes.get(t["call_id"])
                if o is not None and o.status != "ok":
                    try:
                        err = json.loads(t["text"])["error"]
                    except (ValueError, KeyError, TypeError):
                        err = t["text"]
                    cause = "unknown_tool" if o.status == "unknown" else "validation_error"
                    retried.append(element("retry_feedback", err if isinstance(err, str) else str(err),
                                           name=c["tool"], cause=cause, max_chars=TOOL_RETURN_MAX))
                else:
                    returned.append(element("tool_return", tools.result_str(c["tool"], t["text"]), name=c["tool"],
                                            max_chars=TOOL_RETURN_MAX))
                j += 1
            els += retried + returned
            for t in messages[i + 1:j]:  # an image tool's ToolReturn content: a user prompt part, its texts only
                image = notes.images.get(t["call_id"])
                if image is not None:
                    els.append(element("user", " ".join(p["text"] for p in image["content"] if p.get("type") == "text")))
            i = j
            continue
        i += 1  # a stray tool message
    return "\n".join(els)


def summary_prompt(dropped: list[dict[str, Any]], notes: wire.Notes, previous: str | None) -> str:
    prompt = PROMPT.format(messages=transcript(dropped, notes))
    if previous is not None:
        prompt = (f"{prompt}\n\n{INCREMENTAL}\n\n"
                  f"<previous-summary>\n{TRANSCRIPT_TAGS.sub('&lt;', DATA_TAGS.sub('&lt;', previous))}\n</previous-summary>")
    return prompt


def previous_summary(context: list[dict[str, Any]], raw_summaries: dict[str, str]) -> str | None:
    for m in reversed(context):
        if is_summary(m):
            return raw_summaries.get(m["text"], m["text"][len(wire.SUMMARY_PREFIX):-len(wire.SUMMARY_SUFFIX)])
    return None


def decision(context: list[dict[str, Any]], keep: int, summary_text: str) -> dict[str, Any]:
    """replace_context: the task (context[0]), the summary as a user message of its own, the newest `keep`."""
    n = len(context)
    items: list[dict[str, Any]] = [{"keep": 0}, {"role": "user", "text": wrap_summary(summary_text)}]
    items += [{"keep": k} for k in range(max(1, n - keep), n)]
    return {"decision": "replace_context", "messages": items}


# ---------------------------------------------------------------- live mode's estimate (approximate)

def estimate(system: str, tool_defs: list[dict[str, Any]], context: list[dict[str, Any]]) -> int:
    chars = len(system) + len(json.dumps(tool_defs))
    for m in context:
        chars += len(m.get("text") or "") + len(m.get("reasoning") or "")
        chars += sum(len(c.get("args_text") or json.dumps(c.get("args"))) for c in m.get("tool_calls") or [])
    return int(chars / 2.5)


def tail_for(context: list[dict[str, Any]], budget_tokens: int) -> int:
    """How many newest messages fit the protected budget, never splitting a reply from its results."""
    used, keep = 0, 0
    for k in range(len(context) - 1, 0, -1):
        m = context[k]
        used += int((len(m.get("text") or "") + sum(len(json.dumps(c.get("args"))) for c in m.get("tool_calls") or []))
                    / 2.5)
        if used > budget_tokens and keep:
            break
        keep = len(context) - k
    while keep and context[len(context) - keep]["role"] == "tool":
        keep += 1
    return min(keep, len(context) - 1)
