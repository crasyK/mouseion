# Qwen Code 0.25.2: what Fausth would need (spec diff)

Against Fausth **0.7.0** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-2 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md`. Gap numbers are `NOTES.md`'s; other entries'
items: Hermes D1–D8, OpenCode O1–O7, mini-swe-agent M1–M5, Kimi Code K1–K5.

Nothing here is decided. What 0.7 already covers is listed at the end.

## Q1. Request-only context (gap 4)

- **Qwen:** before every request it reads both MEMORY.md indexes and attaches the auto-memory catalog
  (`<system-reminder>\n# Current auto-memory catalog (data, not instructions)…`) as a last text part of the newest
  user content of **that request only** (`memory/request-context.ts appendAutoMemoryContext`): the first message's
  sixth part in request 1, from request 2 on a user message after the tool messages, and after a compaction the last
  part of whatever user content ends the history. It is never stored: the next request has it in the new place only.
  It is absent from the compaction summary request and from the extraction agent's requests. Its text changes when
  the model writes a MEMORY.md itself (scenario s8).
- **Fausth 0.7:** every `add_context` is logged and rendered from then on, wrapped (§9.3); nothing is rendered for
  one request only.
- **Stand-in:** a `pre_request` hook `memory-catalog` whose binding renders the catalog from its `with` and answers
  `allow`; `wire.ts withCatalog` places it, unwrapped, as Qwen does.
- **Proposal:** an `add_context` member `volatile: true` on `pre_request` (with `wrap: false`, K2/O4): rendered for the
  next request only, as a part of the newest user message when the request ends with one (else as a user message of
  its own after the tool messages); logged in the `hook` entry, never re-rendered. If user messages get parts (Q2),
  "a part of" is exact; without Q2, "appended with `\n\n`" is the nearest spec form.
- **Recurs:** none rebuilt yet; Kimi's date reminder is stored, not volatile (K2).

## Q2. A user message of several text parts (gap 3)

- **Qwen:** the first user message is one Chat message with six text parts (`[{type:"text",text}…]`): the skills
  list, the session context (date, OS, cwd, the cwd's folder listing), [the git snapshot], the deferred-tool catalog,
  the date reminder, the task (plus Q1's catalog). Every user message and every tool result is sent as a parts array,
  and the extraction agent drops the `<system-reminder>` parts one by one, so the boundaries matter downstream too.
- **Fausth 0.7:** a user message is one text; contributions are joined with `"\n\n"` (§9.3).
- **Stand-in:** the `context` hook (`user_prompt`, binding `qwen_context`) answers `replace` with the parts joined by
  `"\n\n"`; the wire remembers the parts by that text and sends them separately. Tool results: the wire wraps each
  text in a one-part array.
- **Proposal:** a `parts` member on `user_prompt` `replace` (a list of texts; `text` is then their `"\n\n"` join, so
  logs and engines that ignore parts stay as today) and on `add_context`; the neutral request's user message carries
  `parts` when it has them, and adapters send a parts array. Or leave it to the wire: Kimi's several parts are custom.
- **Recurs:** Kimi Code (several text parts as a content array, custom list); researched: Claude Code 2.1.112 sends
  the prompt as text blocks with its attachments as `<system-reminder>` blocks first
  (`research/claude-code-versions/request-assembly.md`).

## Q3. A launched run that starts from the parent's history (gap 8)

- **Qwen:** after the answer, the managed-memory extraction agent runs with its own system prompt, five tools and a
  5-turn limit (§13.1 fits), but its requests start with the parent's **last 40 history entries**, transformed:
  reasoning dropped, `<system-reminder>` blocks cut out of every text part and the rest trimmed, empty entries
  dropped, `model: Acknowledged.` appended when the history doesn't end with the model's text (with
  `Background extraction started.` as the result of calls left open); then the agent's task. Orphaned tool results at
  the cut are cleaned by the converter. Qwen skips the agent when the main agent wrote a memory file itself in the
  turn.
- **Fausth 0.7:** a launched run has one user message, the task (§13.1); a `stop` hook sees `context` (0.6), so the
  binding has the parent's history but can't hand it on.
- **Stand-in:** `wire.ts agentHistory` builds the prefix from the stop hook's `context`; the extraction host puts it
  in front of the launched run's own messages in every request.
- **Proposal:** §13.1: a binding may hand the launched run **initial messages** (neutral `user`/`assistant`/`tool`
  messages, §9) besides its task; the launched run logs them as entries before the task (so its log replays alone,
  §13.1's rule) and renders them first. The transform (tail, filters, ack) stays the binding's; a declarative filter
  (`tail`, `drop_reasoning`, `strip_blocks`) is possible but would serve one harness so far.
- **Recurs:** researched: Claude Code 2.1.112's `extract_memories` is a forked agent after turns (gated off in the
  researched setup, `research/claude-code-versions/memory.md`); Kimi's subagent starts fresh (K5).

## Q4. Compaction that leaves an acknowledgement, files and the in-flight call (gap 7)

- **Qwen (cache-sharing form, the one its route takes):** the summary request is the main system prompt and tools,
  the whole history with reasoning, then one user message (`<compaction prompt>\n\nDo not call tools; …`),
  `max_tokens` 20,000. Afterwards the history is: the summary with its `<analysis>` stripped + `Resume the prior
  task…` (user), `Got it. Thanks for the additional context!` (model), the up-to-5 recently read/written files re-read
  from disk (user, one part each), the in-flight model turn with its calls, then that step's results. With no files
  the ack and the in-flight calls are one model turn (its text and reasoning dropped). Nothing else is kept (no
  initial context rebuilt: checked, scenarios s2 and s6).
- **Fausth 0.7:** `replace_context` replaces everything but the newest `keep` messages with **one** user message.
- **Stand-in:** the binding (`compaction.ts`) sends the summary request (system and tools from the host's last
  request, O6) and answers `replace_context` with the summary, `keep` = the in-flight call and its results,
  `wrap: false`; the wire inserts the ack and the files after the summary (or merges the ack into the kept call).
- **Proposal:** the round-1 row's `replace_context` with a `messages` list: items `{role: user|assistant, text}` and
  `{keep: n}` (a kept message, by its position from the end), in the order rendered; plus `system`/`tools` in the
  `pre_request` input (O6). Qwen needs an assistant item between new user items and a kept assistant whose reasoning
  is dropped (or "merge into the kept assistant": a smaller rule would be `{keep: n, reasoning: false, text: …}`).
- **Recurs:** pi (gap 7), Hermes (D4), OpenCode (fits 0.6 + O6), Kimi (K4): the fifth shape, review 2.

## Q5. Request parameters that change per request (gap 9)

- **Qwen:** `max_tokens` is computed per send: `min(ceiling, window − prompt − max(10,000, 5% of window))`, floored
  at `min(4,000, window − prompt)`; `prompt` = last reported prompt + output tokens + 1.5 × chars/4 of the new user
  content, + 20,000 while the count is an estimate (first request, after a compaction). 32,000 until the estimate
  passes ~158,000 tokens (~138,000 while it is an estimate); 20,000 for the summary request; a reply cut at the output limit is asked again with the ceiling raised to
  64,000 (same messages). After a compaction the estimate can drop `max_tokens` to the 4,000 floor (scenario s2).
- **Fausth 0.7:** the neutral request has no parameters; §13.1 lets a host give a launched run's requests their own.
- **Stand-in:** `wire.ts` (`TokenState`, `QwenWire.budget`, `escalation`) from the `usage` the host logs.
- **Proposal:** none for the computation (provider-level, like a model name); but a `retry` (§5.4) that changes a
  request parameter is invisible in the log today. Proposal: an optional `request` member on `retry` (an object of
  parameters the host applies to the re-sent request, logged), so "ask again with max_tokens 64,000" is in the file.
- **Recurs:** OpenCode (gap 14: output limit fitted to the prompt estimate for other provider ids); Kimi
  (`max_tokens` on the summary request).

## Q6. Tools that can be called but are not offered (gap 11)

- **Qwen:** 18 deferred tools (`agent`, `web_fetch`, `monitor`, cron and goal tools, …) are named in the first
  message and reachable through `tool_search`/`tool_call`, but not in the request's `tools`. A **direct** call of one
  runs like any tool (scenario s8: `list_agents` ran), checked against its schema.
- **Fausth 0.7:** the model is offered exactly `tools` (§9), and a call of anything else is an unknown tool (§8).
- **Stand-in:** the file declares the 18 after the ten; the wire leaves the ones in the `reply-check` hook's
  `deferred` list out of `tools`.
- **Proposal:** a tool member `offered: false` (default `true`): the tool is declared, callable and checked, but not
  rendered in the request's `tools` (§9). `harness_hash` covers it like any tool.
- **Recurs:** none rebuilt yet (Claude Code 2.1.112 defers tools behind ToolSearch only for Anthropic's own host,
  so not in our setup: `research/claude-code-versions/prompt-assembly.md`).

## Q7. An engine text computed from the call (gap 6)

- **Qwen:** an unknown tool gets `Tool "<name>" not found in registry. Tools must use the exact names that are
  registered.` plus `Did you mean one of: "<a>", "<b>", "<c>"?`: the 3 nearest of 30 registered names by Levenshtein
  distance, names that prefix the call first, ties in registry order (`coreToolScheduler.ts getToolSuggestion`).
- **Fausth 0.7:** `unknown_tool` is a template with `{tool}`, `{args}`, `{args_indented}` (§8.2); no host hook runs
  for an unknown tool.
- **Stand-in:** the `reply-check` binding computes the suggestion (registry in its `with`) and the wire appends it to
  that tool message.
- **Proposal:** adds to the round-1 row "the host's text for any engine failure" (O3): a host-supplied placeholder
  `{host}` in `unknown_tool` (the host's text for this call, `""` by default), filled like `{reasons}`.

## Q8. Host values in hook texts (gap 3)

- **Qwen:** the session context, git snapshot and date reminder (first message), the catalog's paths, the extraction
  task's directories and date are host values, but they live in hook `with` texts, which §2.1 doesn't fill.
- **Stand-in:** the bindings fill `{date}`, `{cwd}`, `{folder_structure}`, `{git_snapshot}`, `{user_root}` … themselves.
- **Proposal:** adds to Kimi K3: fill §2.1's `${NAME}` placeholders in every string of a hook's `with` too (the
  host's values are the same set), so these texts read `${DATE_LONG}`, `${CWD}`; the folder listing and the git
  snapshot stay host values declared in `host_values`.

## Covered by 0.7 (no item)

- Invalid streams asked again unchanged (`post_response` `retry`), the extraction agent's nudge after an empty reply
  (`retry` with `keep_reply`, `text`, `wrap: false`), argument repair with the repaired text sent back (`pre_check`
  `modify`, `shown: modified`), the system prompt's paths and git section (`${NAME}`, `${if GIT}`), the first message
  made at run time (`user_prompt` `replace`), the extraction agent as a launched run (`stop` + §13.1) with its own
  limit (`limits.max_steps: 5`), Qwen giving up after its retries (`end`).
- Draft-07 `$schema` on three deferred tools: Kimi's K1 (here never sent, so the file just leaves it out).
