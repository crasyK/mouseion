# Prime Agent 0.10.5: compaction

Sources: `crates/pa-core/src/session_engine/compaction.rs` (threshold, estimate, cut point), `compaction_exec.rs`,
`compact_session.rs`, `pa-cli/src/print_boundary.rs` and `print_boundary/compaction_arms.rs` (when, in print mode).
Seen in runs `s3`, `s5`, `s6` (window 64000).

## Against pi 1.5.2

| | pi 1.5.2 | Prime Agent 0.10.5 |
|---|---|---|
| Settings | `reserveTokens` 16384, `keepRecentTokens` 20000 | = (+ `thresholdPercent` 95) |
| Trigger | `contextTokens > window − reserveTokens` | `contextTokens > min(max(⌊W·0.95⌋, keepRecent + 2·reserve + 1), W − maxTokens − max(reserve, 4096))`: 200k / 16384 → **167,232**; 64k → 31,232 (the "combined-limit" reserve for the output budget is a Rust-side change, says the source) |
| Context measure | last usage + chars/3.5 of later messages | last valid usage (`totalTokens`) + an estimate of later messages (chars/4) |
| **When** | after each reply and before each request | **at prompt boundaries only**: before a prompt is admitted and after the agent run settles. In a one-prompt print run: after the final answer. During the run only on a provider overflow error (compact and re-issue the turn, once) |
| Cut point | walk back to keep ≥ 20k tokens, cut at a user/assistant message; split turns summarised separately | = (valid cut points: user, assistant, custom, summaries; never tool results); "Session is too short to compact" when nothing can be cut (`s3`) |
| Summary request | separate, own system prompt, serialised conversation | = design, edited texts (below) |
| After | `[system, summary user message, kept messages]` | = design [source: `compaction_exec.rs`]; not observed on the wire, since in print mode nothing follows the post-run compaction |

## The summary request (`s5` request 8)

```text
developer: You are a context summarization assistant. Your task is to read a conversation between a user and an AI
           coding assistant, then produce a structured summary following the exact format specified.

           Do NOT continue the conversation. Do NOT respond to any questions in the conversation. ONLY output the
           structured summary.
user:      [{text: "<conversation>\n[User]: …\n\n[Assistant thinking]: …\n\n[Assistant tool calls]: #1 python_repl(code=\"…\")
           …\n</conversation>\n\nThis is the PREFIX of a turn that was too large to keep. The SUFFIX (recent work) is
           retained.\n\nSummarize the prefix to provide context for the retained suffix:\n\n## Original Request\n…
           ## Early Progress\n…## Outstanding Work\n- [Running subagents, background bash handles, active
           heartbeats/goal …]\n\n## Context for Suffix\n…"}]
```

Body `model, messages, stream, stream_options, store, max_completion_tokens: 8192` (no tools, no `reasoning_effort`).
pi 1.5.2's texts differ ("an AI assistant"; `# Conversation\n…\n\n# Instructions` instead of `<conversation>` tags; no
"Outstanding Work" section), so the rebuild takes the texts from Prime's source, not from pi's entry. The result
("No prior history.\n\n---\n\n**Turn Context (split turn):**\n\n<summary>") is stored as the compaction entry; the
auto-refine review follows (`side-calls.md`).

## What this means in a Terminal-Bench run

With a 200k window the threshold (167,232) is checked only after the final answer, so the model works with an
uncompacted, growing context until either it finishes or the endpoint rejects a request as too long (then one
compact-and-retry mid-run). A recording of a long task may therefore end with a summary request and a review request
after the final answer.
