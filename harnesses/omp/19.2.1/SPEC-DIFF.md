# omp (oh-my-pi) 19.2.1: what Fausth would need (spec diff)

Against Fausth **0.7.2** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec changes
are **collected, not applied** per harness; each item is a concrete proposal for the round-5 review, with the host code
that stands in meanwhile. Cross-harness view: `docs/gaps.md`. Gap numbers are `NOTES.md`'s; other entries' items:
Hermes D, OpenCode O, mini-swe-agent M, Kimi K, Qwen Q, Codex X, OpenClaw C, Grok G, fx F, DeepSeek Harness DS, Claude
Code CC, Gemini CLI GC, Cline CL, Aider A, OpenHands OH; round 5: Kilo K1–K6, MiMo M1–M4.

Nothing here is decided. "Recurs" names the other entries with the same need. What 0.7.2 already covers is listed at
the end, so the review sees what this entry did *not* need a stand-in for.

## OM1. A context message as the leading parts of the first user message (gap 3)

- **omp:** the first user message is one message of two text parts: the date/cwd `<system-reminder>` (`Today: …; current
  working directory: '…'.`), then the task. After a handoff compaction the replacement is again one message of two
  parts: the same reminder, then `Context replaced. … <handoff>…</handoff>`.
- **Fausth 0.7.2:** a `session_start` `add_context` with `message: {role: user, group}` is a context message of its own,
  "never merged with … the conversation's first message" (§5.4, §9.3).
- **Stand-in:** the reminder is such a context message (`core_context`, `${DATE}` and `${CWD}` filled when the hook
  fires); `wire.ts` joins a `user` context message with the user message right after it into one message of parts.
  Because `replace_context` keeps context messages in front, the same rule gives omp's post-compaction message.
- **Proposal:** `message: {role: user, group, lead: true}`: the group's texts are the leading parts of the next user
  message of the conversation (the task; after a `replace_context`, its first new user message), which the neutral
  request carries as `parts` (as context messages already do). A Chat Completions adapter sends them as content parts.
- **Recurs:** Kilo K1 and MiMo M1 (several text parts in user messages), Qwen Q2, Cline CL4, Codex X1 (parts in context
  messages). The fifth harness whose user content is a parts list; the first whose context joins the task's message.

## OM2. A tool that refuses its arguments itself: no schema check (gap 5)

- **omp:** tools with lenient validation (`task`; omp's `lenientArgValidation`) skip omp's schema validator and answer
  with their own words (`Task 1 is missing \`task\`. Every task needs complete, self-contained instructions.`); other
  tools run omp's normaliser first (optional nulls dropped, unknown keys dropped, scalars coerced: `{"path": 5}` reads
  file `5`) and only then report `Validation failed for tool "<name>":\n<issues>\n\nReceived arguments:\n<json>`.
- **Fausth 0.7.2:** every declared tool's arguments are checked against its input schema (§8); a `pre_check` `modify`
  can only hand the check other arguments.
- **Stand-in:** `pre_check` (`omp-arguments`) coerces where omp ran the call (`shown: model`, the model's text kept);
  where nothing fits the schema, the engine logs its `invalid_arguments` text and the wire shows omp's own refusal
  (replay: from the recording). Validator wording: host `reasons` (replay: from the recording).
- **Proposal:** Codex X4's per-tool `check_arguments: none` (the binding answers for any arguments).
- **Recurs:** Hermes D1, mini M5, Codex X4, Grok, fx, Cline CL gaps 5–6, OpenHands OH3, MiMo gaps 6–7: the tenth.

## OM3. An unknown-tool text with a host-computed suggestion (gap 7)

- **omp:** `Tool <name> not found`, plus `. Did you mean <tool>?` or `. Closest available: a, b, c` when a tool shares the
  name's last `_`/`__` segment (3+ characters).
- **Fausth 0.7.2:** `unknown_tool` has `{tool}`, `{args}`, `{args_indented}` only.
- **Stand-in:** `unknown_tool: "Tool {tool} not found"`; the wire replaces the text when omp's rule (ported,
  `tools.ts`) gives a suggestion.
- **Proposal:** Qwen Q7's `{host}` placeholder in `unknown_tool`, filled by a host callback.
- **Recurs:** Qwen Q7, Gemini CLI GC4, Grok G5 (four harnesses).

## OM4. Side requests that run concurrently with the main loop (gap 6)

- **omp:** between 87.5 % of the compaction threshold and the threshold (148,750–170,000 tokens on a 200k window) omp
  sends handoff requests **in the background** on a snapshot of the conversation, while the next main request is in
  flight; a result is "armed" and spliced in at the threshold if still valid, else discarded and a blocking handoff runs;
  past the threshold a blocking pass is deferred while a speculation runs. Title and card requests on `todo init` also
  run in the background.
- **Fausth 0.7.2:** a binding launched from a hook (§13.1) runs inside the hook; the engine has no notion of a request
  whose answer a later hook adopts.
- **Stand-in:** replay sends each recorded handoff from the `pre_request` hook of the step it was sent before (by the
  recording's order) and builds its body on the copy's own context (byte-checked); which handoff replaces the history,
  and when, is taken from the recording. Live (never run) has the blocking handoff only.
- **Proposal:** a binding that runs `async` from a hook (its answer not awaited), with the run's later hooks able to
  read its finished answers (`view` entries of kind `side`), and a recording format in which overlapping requests are
  ordered by start. Large; only omp so far (Gemini CLI GC7 and Aider A4 send side requests whose timing matters).
- **Recurs:** Aider A4 (a background summary applied by timing), Gemini GC7.

## OM5. Calls of a reply answered without running (gap 11)

- **omp:** a reply cut at `length` keeps its calls in the history, but none runs: each gets `Tool call was not executed
  because the assistant hit its output token limit (stop_reason: length) … .`
- **Fausth 0.7.2:** a `post_response` `modify` can drop calls (no tool message) or rename them; a call that stays runs.
- **Stand-in:** the calls run through the host, which answers with omp's text (replay: from the recording). A call whose
  arguments fail the schema would get the engine's text instead (not covered).
- **Proposal:** `post_response` `modify` items may carry `result` (a text): the call is logged with that result and
  doesn't run, no `pre_check`/`pre_tool` hooks.
- **Recurs:** OpenClaw (calls of a `length` reply dropped), DeepSeek Harness gap 7 (dropped): the same trigger, a third
  outcome.

## OM6. Earlier tool results rewritten between turns (gap 8)

- **omp:** a pass after every turn rewrites earlier `read` results of a file read again to `[Superseded by a newer read of
  this file]`, and results their tool flagged useless to `[Uneventful result elided]` (≥ 50 tokens, within the newest
  8,000 tokens, or anywhere after 30 min idle). Not provoked offline (two scripted re-reads, one across a turn end, kept
  their text): the conditions are cache-aware and depend on omp's own token counts.
- **Fausth 0.7.2:** a tool message is the logged result; only `replace_context` changes what earlier requests showed.
- **Stand-in:** the wire replaces a tool message's text by call id where the recording shows one of the two notices.
- **Proposal:** Grok G7's declared `prune` policy, with a `supersede` rule: `{tool: read, key: [path], text: …}`, or
  DeepSeek DS3's `rewrite: [{call_id, text}]` on `replace_context`.
- **Recurs:** Grok G7, DeepSeek DS3, Gemini GC2, Cline CL5 (superseded full-file reads), Kilo K6: the sixth.

## OM7. A `post_tool` hook that needs the conversation (gap 13)

- **omp:** the title request's user message is a digest of the conversation at the `todo` result (the opening request,
  the last six user/assistant turns with their reasoning, cleaned and cut to 2,000 characters).
- **Fausth 0.7.2:** `context` is in the `pre_request`, `post_response` and `stop` inputs, not in `post_tool`'s.
- **Stand-in:** the host keeps its last request and answer.
- **Proposal:** `context` (the request the reply answered, plus the reply) on `post_tool` too.
- **Recurs:** none so far (titles of other entries fire at `user_prompt` or `stop`).

## OM8. Several session ids and a hook-sent request's own parameters (gaps 6, 13)

- **omp:** `x-session-id` is the session's UUIDv7 on main requests, `<id>:side:<16 hex>` on handoffs, a second UUIDv7 on
  title and card requests; the handoff request adds `tool_choice: "none"`, the title requests `temperature: 0`,
  `max_completion_tokens: 1024`, `reasoning_effort: "minimal"`, string user content.
- **Stand-in:** wire options per request kind; headers checked by shape in replay.
- **Proposal:** none for the spec (wire); DeepSeek DS5's request parameters for hook-sent requests if that row moves.
- **Recurs:** Claude Code CC8, Codex X6, Qwen Q4 (parameters of summary requests).

## Custom (no proposal)

- **The output cap from a local tokenizer** (gap 12): `max_completion_tokens` = 16,384 unless the window's room after
  the prompt (the newest post-compaction turn's reported total + omp's o200k count of later messages, +10 %, +16 per
  message, −64) is smaller. The copy bounds the count; replay takes the recorded value where the bound decides it.
- **Messages from the world** (gap 10): loop-guard notices (`<system-interrupt reason="thinking_loop_detected">` after a
  cut, dropped reply; `tool_call_loop_detected` after the 6th identical call), background-job notices (`<system-notice>`),
  leftover-process and mid-run todo reminders: `add_context`/`continue`/`retry` with `wrap: false`, their texts and timing
  from the recording (detectors not ported).
- **Lone surrogates:** omp sends text well-formed and reasoning raw (JSON-escaped); the engine gets both well-formed,
  the wire writes the raw reasoning.

## Covered by 0.7.2 (no stand-in)

- `<system-injection>` retries after a reasoning-only stop (reply kept), an empty stop (reply dropped), a reasoning-only
  `length` stop (dropped; no notice when the reply reported no output tokens), a stream cut after text (kept): 
  `post_response` `retry` with `keep_reply` and `wrap: false`, each cap 3; the empty-stop cap ends the run (`end`).
- The diagnostic argument text of an unparseable call (`{"__parseError":…,"__rawJson":…}`, raw text cut at 512
  characters): `pre_check` `modify` with `shown: modified` and `args_text`; its error text through `reasons`.
- omp's JSON repair (trailing commas, single quotes, raw control characters): the host's parse, `model_order` of the
  repaired arguments.
- The handoff request on the request itself (`system`, `tools` and `context` in the `pre_request` input) and the history
  replaced by a new user message plus kept messages (`replace_context` `messages` with `keep`), the context message kept
  in front.
- Title and card as launched runs (§13.1), chained in one handler; the date/cwd reminder's values filled when the hook
  fires (`${DATE}`, `${CWD}` in `with`); the context-files block as a line block (`${if CONTEXT_FILES}`).
