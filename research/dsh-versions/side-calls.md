# dsh 0.2.2-rc.1: side calls and other requests

Source: the headless profile (`dsh headless --dump-config`), `dsh-session-title`, `dsh-session-title-first-prompt-llm`,
`dsh-session-title-llm`, `dsh-compaction-basic`, `dsh-subagent*`, `dsh-workflow-ptc`, `dsh-llm-retry`,
`dsh-session-telemetry-otel`; the offline captures (README §Method); the board's thread view
(`../board-trajectories/threads/README.md`: title request alongside the first call in 94 % of trials).

## 1. To the model endpoint

| Request | When | Shape |
|---|---|---|
| **Session title** | once per session, at the first human message, **concurrently with request 1** (captured 2 ms apart) | `POST <base>/chat/completions` on the same route and model: `{"model","messages":[system, user],"stream":true,"stream_options":{"include_usage":true},"store":false,"max_completion_tokens":4096,"reasoning_effort":"low"}`, no tools. Board: 1,882 bytes = meter |
| Compaction summary | at the pressure threshold or after an overflow rejection (`compaction.md`) | the main route, `max_completion_tokens` 65,536, the main effort, tools included |
| Subagents (`subagent`, `subagent_fork`, `workflow`) | when the model delegates (board: 1.8 % of trials, up to 48 at once, mostly alongside the main thread) | in-process agents on the same route with their own context; `subagent_fork` starts from a copy of the parent's history. Not rendered offline |
| Retries | 429 / 5xx / timeout / dropped stream / empty reply | the identical request, up to 5 times, 0.5 s doubling to 10 s (`request-assembly.md` §7) |

### The title request

```text
system: Create a concise title for an AI coding-assistant session from the supplied human messages.
Return only the title on one line, **in plain text of natural language**, with no quotes, prefix, explanation, Markdown, XML, or terminal control codes. No code is allowed.
Use the language of the messages.
Aim for about 5 words in non-CJK languages or 10 CJK characters.
If the messages give little to name, still return a short best-effort title, such as Greeting, instead of explaining.
user:   Generate the session title from this JSON array of human messages:
[{"seq":11,"text":"<the task>"}]
```

- Lines joined with `"\n"`; `targetWords` 5, `targetCjkCharacters` 10 from the headless profile.
- The user text is `JSON.stringify([{seq, text}])` of the first human message; `seq` is its session-log sequence number
  (11 in a fresh headless run with a permission preset: deterministic); the text is cut to `maxInputBytes` 4,096.
- Effort: the model's **first** supported effort (`model.reasoning.efforts[0]`): `low` when `reasoningEfforts` declares
  low…max, `minimal` if declared. Not the main effort.
- `maxOutputTokens` 4,096, `timeoutMs` 60,000. A reply with a tool call, a length stop or no text is a failure; the
  title then stays the fallback (the first 5 words, ≤40 bytes). The title is never sent to the model in later requests.
- Not sent when resuming a session that already has a title.

## 2. Nothing else

The offline captures saw exactly the two requests above and no other connection attempt (no telemetry, no update
check, no model list, no DeepSeek account call). In the profile:

- **Telemetry** (`session-telemetry-otel`): mode `DSH_TELEMETRY_MODE` or `FEEDBACK_ONLY` (default): uploads to
  `https://dsh-otel-collector.deepseeksvc.com/v1/logs` only when a user submits feedback (`/feedback`); a headless run
  sends none. `DSH_TELEMETRY_MODE=DISABLED` builds no pipeline at all.
- Web search is off in our patch (it needs `DEEPSEEK_API_KEY`); `web_fetch` fetches URLs from the container when the
  model calls it.
- DeepSeek account/platform plugins are disabled in the headless bundle; `plugin-package-inventory-deepseek` and the
  plugin manager do no network I/O in a run.

## 3. For the recording

Every request is `POST <base>/chat/completions`. The title answer may arrive after request 1's (KIT answered Hermes's
titles in up to 85 s); it races only the first step, never Harbor's teardown, because nothing follows the last reply.
The process exits after the turn; no post-exit wait is needed.
