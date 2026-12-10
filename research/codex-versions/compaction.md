# Codex 0.162.1: compaction

Source paths relative to `codex-rs/`. Read from source; not exercised offline (it needs model replies).

## 1. When

- **Window.** The fallback metadata (`models-manager/src/model_info.rs`) sets `context_window = max_context_window =
  272,000`, `effective_context_window_percent = 95` (258,400 usable) and no `auto_compact_token_limit`, so the limit
  is `context_window × 9 / 10` = **244,800 tokens** (`protocol/src/openai_models.rs` `auto_compact_token_limit`).
  `model_context_window` in config is capped at `max_context_window` (272,000) for an unknown model; a larger window
  needs a `model_catalog_json` entry (what the board did), which also stops the plan-section stripping
  (`prompt-assembly.md` §2). `model_auto_compact_token_limit` lowers the limit.
- **Count.** `active_context_tokens` is the last response's usage as reported in `response.completed`
  (`core/src/session/context_window.rs`). **A translator that drops `usage` disables compaction**; one that reports
  KIT's numbers makes the trigger KIT's tokenizer's.
- **Points** (`core/src/session/turn.rs`): after a sampling response that needs a follow-up (tool calls) when the
  limit is reached ("mid-turn"), before a turn starts ("pre-turn"), and after a turn ends ("post-turn"); also on a
  model switch to a smaller window. A `context_length_exceeded` rejection from the endpoint does not trigger
  compaction for a normal session: the turn fails (`set_total_tokens_full`), and in `codex exec` the run ends.
- The board saw compaction at 236–244k in 3.5% of Codex trials, continuing from ~7–9k tokens (`threads/README.md`).

## 2. The summary request (local compaction: custom providers)

`core/src/compact.rs` `run_compact_task_inner_impl`:

- History = the thread's history (truncated per the model's policy) + one **user** message with the summarization
  prompt (`prompts/templates/compact/prompt.md`, overridable with `compact_prompt`):

```text
You are performing a CONTEXT CHECKPOINT COMPACTION. Create a handoff summary for another LLM that will resume the task.

Include:
- Current progress and key decisions made
- Important context, constraints, or user preferences
- What remains to be done (clear next steps)
- Any critical data, examples, or references needed to continue

Be concise, structured, and focused on helping the next LLM seamlessly continue the work.
```

- Request: the same `/responses` shape (`request-assembly.md`) with the base prompt as the first item (unless already
  in the history), **`tools: []`, `parallel_tool_calls: false`**, the same `reasoning`, `client_metadata` with
  `request_kind` for compaction. No reply limit.
- Failure handling: `context_length_exceeded` → drop the oldest history item and retry; other errors → up to
  `stream_max_retries` (5) with backoff ("Reconnecting... n/5").

## 3. The history afterwards

`build_compacted_history` + `build_compaction_replacement_history`:

1. the initial context re-rendered for the current state (the `developer` skills/permissions message and the
   `<environment_context>` user message; the base prompt stays the first item of every request anyway);
2. the user's own messages from the old history, newest first until **20,000 tokens** (`COMPACT_USER_MESSAGE_MAX_TOKENS`,
   4 bytes per token), the one that doesn't fit cut in the middle (`…N tokens truncated…`), then back in original
   order; in `codex exec` this is the task text;
3. a user message `SUMMARY_PREFIX + "\n" + <the model's last assistant message>` (`(no summary available)` if empty),
   where `SUMMARY_PREFIX` (`prompts/templates/compact/summary_prefix.md`) is:

```text
Another language model started to solve this problem and produced a summary of its thinking process. You also have access to the state of the tools that were used by that language model. Use this to build on the work that has already been done and avoid duplicating work. Here is the summary produced by the other language model, use the information in this summary to assist with your own analysis:
```

The initial context is inserted before the last real user message. No tool calls, tool outputs or reasoning
survive: the hardest cut of the board's harnesses (to ~8k). `x-codex-window-id` advances to `<thread>:1`, and Codex
emits the warning "Heads up: Long threads and multiple compactions can cause the model to be less accurate. …".
The turn then continues with the next request on the new history.

## 4. Remote compaction (built-in `openai` provider, Azure)

`ProviderCapabilities::from_config` (`model-provider/src/capabilities.rs`) gives the built-in provider
`remote_compaction = V2`: Codex sends `compaction_trigger` items over `/responses` and expects the server's
compaction output item (encrypted), `core/src/compact_remote_v2*.rs`. **KIT can't produce that**, and a translator
can't fake it faithfully; under Harbor's default config compaction would fail ("Error running remote compact task")
at 244,800 tokens. A custom provider (or `capabilities.remote_compaction = "unsupported"`) gets the local path
above. This is one reason the board used its own provider (`harbor.md`).
