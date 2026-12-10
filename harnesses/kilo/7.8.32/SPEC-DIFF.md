# Kilo CLI 7.8.32: what Fausth would need (spec diff)

Against Fausth **0.7.2** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-5 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md` (round 5). Gap numbers are `NOTES.md`'s.

Kilo needed fewer stand-ins than any earlier OpenCode-family entry: 0.7's `pre_check` (`{"value": …}` argument text),
`post_response` `modify` (the name repair), host values with line blocks and `${NAME}` in a hook's `with` (the
environment part with the message time) and §13.1's binding on `stop` (the deferred title) carry it. Nothing here is
decided. "Recurs" names other entries with the same need.

## K1. A user message of several text parts (gap 2)

- **Kilo:** before every request it appends a synthetic text part to each user message, `\n\n<environment_details>…`
  (the message's creation time, cwd, worktree root); the AI SDK sends the user content as an array of two
  `{"type":"text"}` parts. Every user message has it, also the synthetic ones after a compaction.
- **Fausth 0.7.2:** a conversation user message is one text; `parts` exist only on context messages (§9, a
  `session_start` `message` group). A `user_prompt` `add_context` is appended to the text (`"\n\n"` + wrapper) or is a
  message of its own (`wrap: false`).
- **Stand-in:** the `user_prompt` hook `replace`s the message with message + block (the block's `${MESSAGE_TIME}` filled
  when the hook fires); the wire splits the text at `\n\n<environment_details>\n` into two parts.
- **Proposal:** `add_context` on `user_prompt` takes `part: true`: the text, as it is and unwrapped, becomes a further
  part of the same user message; the neutral request's user message then carries `parts` (and `text` = the parts
  joined with `""`, so a one-text adapter sends exactly Kilo's concatenation). Kept by `replace_context` `keep` like
  the message it belongs to.
- **Recurs:** Codex X1 (parts in context messages, adopted for `session_start` in 0.7.2), Cline CL4 (parts in a
  `messages` item), Kimi Code (several text parts as a content array), Qwen Code (parts arrays for user content).
  **Five harnesses** send user content as parts.

## K2. A `pre_check` decision that fails the call with a text (gap 3)

- **Kilo:** a call whose text isn't JSON, or isn't an object, fails before its tool runs, whatever the tool's schema
  (the AI SDK's `InvalidToolInputError` / Kilo's own check), and goes back as `{"value": …}`.
- **Fausth 0.7.2:** `pre_check` `modify` gives the `{"value": …}` argument text (`shown: modified`), but the call is then
  checked against the schema with `{"value": …}`: for the three tools without required members it passes, and the
  engine runs the call. The failure text has to come through `reasons()` (the host's text for a schema failure).
- **Stand-in:** `pre_check` `modify` + `invalid_arguments: "{reasons}"`; replay gives Kilo's recorded text, so the
  tokens match; the log calls the three tools' calls executed.
- **Proposal:** a `pre_check` decision `reject` with `text` and optional `args`/`shown`/`args_text` (as `modify`): the
  call isn't checked or run; its tool message is `text` (unwrapped, as the engine's own failure texts are), and the
  argument text follows `shown`. This also replaces the `reasons()` detour for parse failures.
- **Recurs:** Hermes (repairs it can't finish fail with its own text), Cline CL3 (shown text apart from the checked
  arguments), OpenCode 2.2.7 (input-failure envelopes from the host).

## K3. A tool's metadata beside its result (gap 7)

- **Kilo:** every tool returns `{title, output, metadata}`; only `output` reaches the model, but the title request's
  user text lists `- <tool>: <title>` for the turn's first two successful calls (bash: its `description`; read/write/
  edit: the path relative to the worktree; glob: the searched dir; webfetch: `<url> (<content type>)`).
- **Fausth 0.7.2:** a binding answers `{ok, result}` or `{ok, error}`; the view (§5.3) has `tool`, `args`, `ok`,
  `result`.
- **Stand-in:** `kilo.ts toolTitle` recomputes the titles from the arguments (webfetch's content type and background
  processes' titles are lost: `""`).
- **Proposal:** a binding's answer may carry `meta` (any JSON, logged, never rendered); view entries include it. A
  `stop` binding that names the session (Kilo, Hermes, OpenCode) then reads what the tools said about themselves.
- **Recurs:** none so far (custom).

## K4. Whether a result failed, in a replay (gap 7)

- **Kilo:** a failed tool part is sent as plain text, like a successful one; only the title's excerpt list skips it.
- **Fausth 0.7.2:** `ok` comes from the binding; a replay's host must decide it from the recorded text.
- **Stand-in:** `kilo.ts isKiloError` matches Kilo's failure wordings.
- **Proposal:** none in the spec (the recording simply lacks it); the recorder can't see it either. Noted beside
  Gemini CLI GC5 ("failed results as a member").

## K5. A side request the harness abandons at exit (gap 7)

- **Kilo:** the title is forked after the last reply; `kilo run` exits ~1.5 s later (telemetry on) or at once
  (telemetry off) without waiting, so the request is cut off or never sent.
- **Fausth 0.7.2:** §13.1 launches the title run from the `stop` hook; whether the host waits for it is the host's
  matter.
- **Stand-in:** the live host waits at most 1.5 s; the replay accepts a title complete, cut off (the proxy writes the
  abandoned request) or absent, and still compares what was sent.
- **Proposal:** none in the spec; `tools/verify.py` could note "side request abandoned" as its own verdict line.
- **Recurs:** Hermes (title races Harbor's teardown), OpenCode 2.2.7 (title cut by a short run).

## K6. Earlier tool results cleared in place (gap 12)

- **Kilo:** past 1,250,000 bytes of messages JSON, completed tool outputs older than the newest 40k estimated tokens
  (last two user turns and `skill` results kept) are replaced by `[Old tool result content cleared]` when that frees
  more than 20k tokens; persistently.
- **Fausth 0.7.2:** `replace_context` `messages` can keep or replace whole messages, not rewrite a kept tool message's
  text.
- **Stand-in:** none (not built; never reached in a short run).
- **Proposal:** Gemini CLI GC2's `pre_request` decision `rewrite: [{call_id, text}]`, logged.
- **Recurs:** Grok G7, DeepSeek DS3, Gemini CLI GC2, Cline CL5. **Five harnesses.**

## K7. The history in an order the host's clock decides (gap 16; found in the recordings, 2026-12-01)

- **Kilo:** sends its history in its store's order: messages by `time.created`, then id; parts by id, ids being the
  wall clock's reading with a counter. Each answer's parts are split at its step start into one assistant message per
  block. When the wall clock steps back, a newer message or part sorts before older ones, and keeps that place in
  every later request (two of the first seven recordings).
- **Fausth 0.7.2:** the neutral request's messages are in log order (§9); nothing in the conversation carries the
  host's clock readings.
- **Stand-in:** `wire.ts` keeps a reading per message and part and rebuilds Kilo's order: live from `Date.now()`, in a
  replay from Kilo's next request where it shows a step (the readings are host input the recording doesn't hold, as
  `MESSAGE_TIME` is), reported per step.
- **Proposal:** none in the spec: the order is the host's store projection, not harness behaviour, and with a clock
  that only moves forward it is log order. For Mouseion: the recorder (or the wrapper) could record the client's clock
  beside the proxy's, so a replay could take the readings rather than infer them.
- **Recurs:** OpenCode 1.x upstream has the same store (`MessageV2.page`); not checked in OpenCode 2.2.7's.
