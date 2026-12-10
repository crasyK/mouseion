# Goose 1.61.1: compaction

Sources: `crates/goose/src/context_mgmt/mod.rs` (`check_if_compaction_needed`, `auto_compact_threshold`),
`crates/oi-kit-context-management/src/{lib.rs, summarize.rs, templates.rs, prompts/compaction*.md}`. Seen in run
`s2` (`GOOSE_CONTEXT_LIMIT=64000`, a reply reporting 58,040 total tokens).

## Trigger

`session.usage.total_tokens` (the **last** request's reported total; an estimate with a local token counter when
absent) / context limit > `GOOSE_AUTO_COMPACT_THRESHOLD` (default **0.8**; ≤ 0 or ≥ 1 disables). Context limit:
`GOOSE_CONTEXT_LIMIT`, else the model's (canonical registry or the `/models` probe). Checked before each request,
mid-run (`s2`: compaction right after the first reply).

## The compaction request (`s2` request 2)

The **same request** as a main step — system prompt, tools, `tool_choice: "auto"`, `max_tokens` — with the history
and one more user message (`compaction_request.md`): "This conversation is being compacted to free up context. Pause
the work above: your task now is to write a structured summary of the conversation so far … Output exactly one
```json code block and nothing else, matching this schema: { "user_intent": [...], "technical_concepts": [...],
"files": [...], "errors_and_fixes": [...], "problem_solving": [...], "user_messages": [...], "pending_tasks": [...],
"current_work": "...", "next_step": "..." } …" (full text in `example-request-1.61.1.json`).

## What replaces the history (`s2` request 3)

```text
system:    <the system prompt, unchanged>
user:      <the summary reply's text>            (the stub's plain "Stub summary two." went in as is; how a real ```json reply is rendered — `compaction_summary.md` — is to be checked in phase 2)
assistant: "Your context was compacted. The previous message contains a summary of the conversation so far.\nDo not
            mention that you read a summary or that conversation summarization occurred.\nContinue calling tools as
            necessary to complete the task."
user:      <the last user message again: the task + a fresh <turn-context>>
```

No earlier assistant turn or tool result is kept. The summary request's own reasoning is not kept.

## Against the other families

Unlike pi/Prime Agent (separate summariser conversation) and like omp's handoff (in-thread request), but with a fixed
assistant line and the last user message re-appended. A Fausth `replace_context` with a `messages` list (the
existing proposal in `docs/gaps.md`) covers the shape; the in-thread request needs O6 (system and tools in the hook
input).
