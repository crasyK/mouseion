# Hermes Agent 0.22.6: what Fausth would need (spec diff)

Against Fausth **0.6.1** (`docs/spec-v0.6.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness. Each entry is a concrete proposal for the round-1 review, with
the host code that stands in meanwhile. What recurs across harnesses becomes standard spec; what stays with one
harness stays custom. The cross-harness view is `docs/gaps.md`. Gap numbers are `NOTES.md`'s.

Nothing here is decided. "Recurs" names the other entries with the same need so far.

## D1. Argument checking can be switched off (gap 4)

- **Hermes:** checks no schema. Missing or mistyped arguments reach the tool (after coercing `"42"` → 42 and the
  like), and the tool answers in its own words.
- **Fausth 0.6:** checks every call against the tool's input schema before any hook (§8 step 3.4); a failure is
  answered with `invalid_arguments`.
- **Stand-in:** `run.py` `reasons` (§8.1) returns what Hermes's tool answered (in replay, the recorded result), and
  `texts.invalid_arguments: "{reasons}"` shows it as is. Tokens match; the log calls a failed call what Hermes ran.
- **Proposal:** a per-tool member `check_arguments: schema | none` (default `schema`). With `none` the engine skips
  the schema check and the call goes to `pre_tool` and the binding with the model's arguments. `harness_hash`
  covers it as part of the tool.
- **Recurs:** pi gap 4 (repair before checking) is the opposite side of the same step: both harnesses do something
  to the arguments before, or instead of, a schema check. See D2.

## D2. Arguments repaired before they are checked (gaps 3, 4)

**Fausth 0.7 (the user, 2026-11-26): adopted** as `pre_check` (§5.4), with `shown: modified` and an optional
`args_text` for Hermes's repaired text. Not used in the port: Hermes had no stand-in for its repaired text (it shows
only after the third invalid-JSON reply in a row, never seen), and coercion goes with D1, which waits for review 2.

- **Hermes:** `_repair_tool_call_arguments` rewrites unparseable JSON and sends the *repaired* text back to the
  model; it also coerces string numbers and booleans.
- **Fausth 0.6:** a text that isn't JSON is logged `args: {}` with `malformed` and goes back as `{}` (§9.4, known
  differences); nothing can rewrite arguments before the check (`pre_tool` `modify` runs after it).
- **Stand-in:** none for the repaired text (it shows only after the third invalid-JSON reply in a row, never seen);
  coercion is covered for tokens by D1's stand-in.
- **Proposal:** a `pre_check` event (match: tool ids), before the schema check, with the decision `modify` (new
  `args`, optionally a new argument text `args_text` that must read as `args`). Its input carries the model's raw
  text and, if it isn't JSON, `malformed`. A modified call is checked afterwards as usual (unless D1 says `none`).
  The repaired text is what goes back to the model.
- **Recurs:** pi gap 4 (coerces types, repairs `edit` arguments before checking). The user decided no spec change
  for pi alone; with Hermes it is the first duplicate.

## D3. A hook on the model's reply, before its calls run (gaps 5, 10)

**Fausth 0.7 (the user, 2026-11-26): adopted** as `post_response` (§5.4: `modify` with `calls`, `retry`, `end`;
`harness_end`). The port: the hook `reply_check`; `ReplyCheck`'s verdict becomes the decision (NOTES.md, "On Fausth
0.7"). The recovery paths (gap 10: nudges after empty, thinking-only and cut-off replies) are now expressible
(`retry` with `text`, `keep_reply`) but not built: none had a stand-in, and none came up in rec1.

- **Hermes:** checks each reply before running anything: repairs mistyped tool names, answers a blank name with its
  own text, removes a duplicate call (same name, same canonical arguments), sends the same request again (twice) on
  invalid JSON before answering, ends the run after three replies with only unknown names, and recovers from empty,
  thinking-only and cut-off replies by re-sending with a nudge (a user message the model sees).
- **Fausth 0.6:** no event between the model's response and its first call; the reply is logged and its calls run
  in order (§8 step 3.3–3.4). Re-sending is not something a harness can say.
- **Stand-in:** `run.py` `ReplyCheck` and `wire.py` decide before the reply reaches the engine (checked on stand-in
  replies only).
- **Proposal:** a `post_response` event (no match), after the `assistant` entry is logged and before the first call.
  Hook input: the reply (text, reasoning, calls with raw texts) plus `context` and `usage`. Decisions:
  `allow`; `modify` with `calls` (a new list: renamed, removed, reordered; logged as a `hook` entry so the log shows
  what the model sent and what ran); `retry` with optional `text` (the reply is dropped from what the model sees,
  `text` is added as a user message if given, and the request is made again; counts toward `max_steps`); `end`
  (the run ends with a new reason `harness_end`).
- **Recurs:** pi's compact-and-retry after a cut-off reply (`afterAnswer`, spec 0.6 Appendix B open point 3) is a
  `retry` after a different action. Candidate for standard if OpenCode or mini-swe-agent also re-send.

## D4. Compaction that keeps a head, uses an assistant summary and appends after the tail (gap 7)

- **Hermes:** keeps the first three messages (each rewritten as a one-line summary), inserts the summary as an
  **assistant** message with a long preamble, keeps a token-budgeted tail (old tool output shortened), **appends** the
  restated task after the tail, and rebuilds the system prompt. The summary request has no system message and no
  tools.
- **Fausth 0.6:** `replace_context` replaces everything before the newest `keep` messages with one user message
  (§5.4). No head, no assistant role, nothing after the tail, no change to the system prompt.
- **Stand-in:** none (the binding fails and the run ends with a note). Not reached on Terminal-Bench: the trigger is
  655,360 tokens with Harbor's window.
- **Proposal:** generalise `replace_context` to a list. The decision carries `messages`: each item is either
  `{"keep": <index into the hook input's context>}` (that message as it is, optionally with `content` replaced) or a
  new message `{"role": "user" | "assistant", "content": <string>, "wrap": <bool>}`. Optional `system`: a new system
  prompt text for the rest of the run. pi's form is the special case `[new user message (wrap false), keep n…]`.
- **Recurs:** pi gap 7 (now in the file with `keep` and `wrap`). One shape for both would replace the two members.

## D5. Call ids Hermes rewrites (gap 2)

- **Hermes:** renames an id already used to `<id>_d<n>`, and rewrites the vLLM-style ids of a parallel batch
  (`chatcmpl-tool-…`, two or more calls) to `call_<sha256[:12]>`. The rewritten ids are what the model sees. The
  second came up in 6 of rec1's 10 trials.
- **Fausth 0.6:** keeps the `call_id` the response gives (§7).
- **Stand-in:** the host rewrites the ids before it hands the response to the engine (`wire.py`, `ReplyCheck`); the
  engine keeps them. Token-identical on every rec1 trial with a parallel batch.
- **Proposal:** none: §7's rule (keep what the response gives) lets the host apply any deterministic rewrite. Recorded
  because other harnesses may rewrite ids too; if several do the same rewrite, a named rule could move into the spec.

## D6. Host values in the prompt (gap 6)

**Fausth 0.7 (the user, 2026-11-26): adopted** as §2.1 (`${NAME}`, slots, `${if NAME}` blocks, standard names and
`host_values`). The port: `loader.py` supplies the values; the file's placeholders are the spec's.

- **Hermes:** date and zone, model, host OS, home, cwd, toolchain paragraph, coding brief and git snapshot, project
  context files, a WSL note, with paragraphs that vanish when empty.
- **Fausth 0.6:** renders the prompt as written.
- **Stand-in:** `loader.py`: `${NAME}`, empty paragraphs vanish, `${if NAME}…${end}`, filled before the file is read.
- **Proposal:** none for now: the user decided "an authoring step" for pi gap 6. Recorded because it recurs (pi
  fills `${CWD}` and `${PKG}` the same way), so the review sees it twice.

## D7. Include (authoring)

- **Hermes:** its title agent is its own file (`title.yaml`), as the user wanted ("a single file per agent").
- **Fausth 0.6:** §2 leaves includes to authoring tools.
- **Stand-in:** `loader.py` replaces an object that is exactly `{$include: <path>}` with that file, relative to the
  including file, before reading.
- **Proposal:** define `{$include: <path>}` in §2 (a path relative to the including file, read with Fausth's reader,
  a cycle is an error), so every engine reads multi-file harnesses alike and the hash rules are the spec's.
- **Recurs:** not yet (pi needs none). Likely with OpenCode (its title and summary agents) and every harness with
  subagents.

## D8. Calls left out of later requests (gaps 8, 12)

- **Hermes:** some calls the model made never appear in a later request. A duplicate (same name, same canonical
  arguments) is removed from the reply before it runs (gap 5). A call that came without an id (Hermes's stream reader
  skipped its opening delta, which KIT sent in the same chunk as a ":" of text; 4 calls in 2 of rec1's 10 trials)
  has no name either: Hermes answers it with its blank-name rejection and makes the next request at once, but before
  that request it prunes the call from its assistant row as unanswered and drops the result, whose `tool_call_id`
  is empty (`_prune_unanswered_tool_calls`, `_drop_results_without_ids`). The model sees its reply's text and
  reasoning, then its own next reply: two assistant messages in a row, no user message between them.
- **Fausth 0.6:** an unknown tool's call gets the `unknown_tool` result and the run goes on to the next request with
  no hook (§8 step 3.4–3.5): the same course as Hermes's. But every logged call and result is rendered (§9), and an
  adapter maps the request "without changing any text".
- **Stand-in:** the host hands the engine the call (tool `""`) under the id Hermes's assistant row gives it
  (`deterministic_call_id`) and notes it; the adapter leaves the call and its result out (`wire.main_body`,
  `Notes.pruned_ids`), as it does for duplicates (`Notes.dropped_ids`). Tokens match on both rec1 trials; the log
  shows a call and an error result the model never saw. Not used, and why: a reply with the call removed has no
  calls, so `stop` hooks run, and a `continue` adds a user message (the wrapper) Hermes doesn't send; D3's
  `post_response` `modify` would remove the call before it runs, with the same result.
- **Proposal:** none yet. Recorded because the adapter leaves messages out, which §9 doesn't foresee. If another
  harness withdraws calls from later requests, a hook decision could do it in the log: the call runs (or is
  answered) as now, and a `hook` entry marks it and its result as not rendered from the next request on.
- **Recurs:** not yet. pi doesn't lose these calls: Hermes's reader loses 37 more in pi's KIT recordings, which pi's
  rebuild replays byte-identical.

## Custom, not spec (stay in the runner)

- **Wire details** (gap 8): every string content stripped, reasoning sent back under `reasoning` and
  `reasoning_content`, tool-result key order, thinking-only turns dropped, `stream_options`, the title unstreamed.
  Adapter work (`wire.py`). Leaving calls out is D8.
- **Stream reading** (gap 12): Hermes's chunk loop (held-back text, which skips a chunk's calls) and its tool-call
  accumulator. Adapter work (`wire.parse_stream`), checked against Hermes's own reader (`checks/stream_check.py`).
- **Probes** (gap 9): model-metadata waterfall, `/models` lookups and their caches, Ollama's `/api/show`. Wire only
  (`wire.ProbeProcess`).
- **Limits** (gap 11): Hermes has none; the file sets 1,000,000.
