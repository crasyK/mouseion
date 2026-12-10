# Cline CLI 3.0.75: what Fausth would need (spec diff)

Against Fausth **0.7.2** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-4 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md`. Gap numbers are `NOTES.md`'s; other entries'
items: Hermes D1–D8, OpenCode O1–O7, mini-swe-agent M1–M5, Kimi K1–K5, Qwen Q1–Q8, Codex X1–X6, OpenClaw C1–C6, Grok
G1–G10, fx F1–F6, DeepSeek Harness DS1–DS9.

Nothing here is decided. "Recurs" names the other entries with the same need. Cline needed **no** stand-in for its
opening messages, reminders, nudges, argument repair or run ends: 0.7.2's `wrap: false` on `add_context` and
`continue`, `post_response` `retry` with `keep_reply`, `pre_check` `modify`, `end` on `post_response` and `post_tool`,
and `replace_context` with a `messages` list carry them.

## CL1. The run ends through a completion tool (gaps 10, 11)

- **Cline:** yolo mode requires a completion tool (`submit_and_exit`, `lifecycle.completesRun`): a reply without tool
  calls is answered with the completion reminder as a new user message and the loop goes on, with no limit; the run
  completes after the turn in which `submit_and_exit` succeeded (the turn's other calls still run first).
- **Fausth 0.7.2:** a reply without calls ends the run unless a `stop` hook continues (`max_continues`, default 3, per
  turn); a tool can't end the run by itself.
- **Stand-in:** a `stop` hook (`cline_continue`: `continue`, `wrap: false`) with `limits.max_continues: 1000000`, and a
  `post_tool` hook on every tool whose binding ends the run after the reply's last call that runs when
  `submit_and_exit` succeeded in it.
- **Proposal:** a tool member `ends_run: true` (the run ends with `stop` after the step in which the tool returned
  `ok: true`, the step's other calls finished first) and a run option `require_completion: <text name>`: a reply
  without calls gets that `texts` entry as an unwrapped user message and the loop goes on (no continue limit).
- **Recurs:** mini-swe-agent M2 (ends on a tool's output line), Hermes D3, OpenCode O5 (reply hook that continues).
  First harness whose only normal end is a tool.

## CL2. An end after the batch whose calls all fail before they run (gap 11) — fx F5

- **Cline:** the mistake limit (3 turns in a row whose calls all returned errors: unknown tool, unparseable or
  Zod-rejected arguments, a thrown executor error) and the loop guard (the 5th identical call in a row) stop the run
  after the turn's calls ran, before the next request.
- **Fausth 0.7.2:** `post_tool` doesn't fire for unknown, malformed or schema-failed calls, so a batch of only such
  calls has no hook after it; `end` on `post_response` stops the calls before they run.
- **Stand-in:** `cline_reply` (`post_response`) predicts the calls that fail before running (the same rules the
  `pre_check` binding applies) and ends there when the batch can't succeed or the loop guard trips; otherwise
  `cline_after_tool` (`post_tool`) ends after the last call that runs. The wire is the same (no request follows); the
  log lacks the failed calls' tool entries.
- **Proposal:** fx F5's `end` on `pre_request` (the view holds the batch's failed entries).
- **Recurs:** fx F5, mini M2, Hermes D3: the fourth harness that ends after a batch.

## CL3. Argument text shown that isn't the checked arguments (gap 5)

- **Cline:** an argument text that isn't JSON is repaired (jsonrepair), and the repaired value goes back as
  `JSON.stringify(repaired)`, extra members included (`{"commands":["ls"] trailing` → `{"commands":["ls"],"trailing":null}`);
  the tool then runs with Zod's parse, which drops the extra member.
- **Fausth 0.7.2:** a `pre_check` `modify` with `shown: modified` must give an `args_text` that reads as `args`, and
  `args` are what the schema checks (`additionalProperties: false` rejects `trailing`).
- **Stand-in:** `modify` with the stripped arguments and `shown: model`, and `wire.ts` sends the repaired text for that
  call id (`ClineWire.argsText`).
- **Proposal:** `shown: text` with `args_text` any string, logged and shown as is, while `args` are checked and run.
- **Recurs:** OpenClaw gap (coercion shown as the model's), Hermes D2 (repaired text shown). Custom until a second
  harness shows a repaired text that isn't its checked arguments.

## CL4. A user message as text parts in a `messages` list (gap 3)

- **Cline:** its basic compaction (no model call) rebuilds the first user message as content parts: the task, then
  `<SYSTEM_NOTICE>\nEarlier context was compacted. Summary of your actions after the request above:\n…</SYSTEM_NOTICE>`;
  the Chat Completions body carries them as `[{"type":"text","text":…},…]`.
- **Fausth 0.7.2:** only context messages have `parts`; a new user message of a `messages` list is one text.
- **Stand-in:** the binding joins the parts with `\n\n` and `wire.ts` keeps the joined text → parts map.
- **Proposal:** `{"role": "user", "parts": [<text>, …]}` as a `messages` item (rendered with `parts` and their
  `\n\n`-joined `text`, as a group's context message).
- **Recurs:** Codex X1 (parts in context messages, accepted for 0.7.2). New for conversation messages.

## CL5. Request-time rewriting of old tool results (gap 8) — Grok G7

- **Cline:** core's MessageBuilder rewrites every request: each string inside a tool result's JSON records cut in the
  middle at 8,000 characters (read_files 50,000) with `\n\n...[truncated <n> chars]...\n\n`; superseded full-file reads
  replaced by `[outdated - see the latest file content]` once ≥ 64 KiB would be reclaimed; a 6 MB total budget.
- **Fausth 0.7.2:** the tool message is the result as logged.
- **Stand-in:** `wire.ts` applies the 8,000/50,000 cut (idempotent, so the replay's recorded results pass through);
  the stale-read rewrite and the budget aren't ported.
- **Proposal:** Grok G7's declared `prune` policy, with a per-string mode for JSON results and a "superseded read"
  rule keyed by a tool's path argument.
- **Recurs:** Grok G7, DeepSeek Harness DS3 (pruned in place), Gemini CLI GC2 (masked, persistently): the fourth
  harness; GC2's `rewrite: [{call_id, text}]` on `pre_request` would also carry this.

## Joins existing rows (no new proposal)

- **Attempts that never reach the engine** (gap 7): identical re-sends after a 408/409/429/5xx (the AI SDK's 3 retries
  inside the runtime's 3), an empty reply or a stream without a finish reason (the empty-response middleware, 3
  attempts in all); host retries, unlogged. Grok G10, dsh DS6.
- **Compaction shapes** (gap 3): basic compaction (merged user turns with a summary of dropped tool activity and the
  last three assistant texts) after a provider overflow and at the first text-only reply cut at the output limit, then
  the request again. `post_response` `retry` + `replace_context` `messages` fits; the stand-in takes the messages from
  the recording. Review 3's compaction row.
- **No schema check / lenient schemas** (gaps 5, 6): Zod unions accept aliases, bare strings for lists, numbers as
  strings, extra keys; Zod's prettified error is the result otherwise. `pre_check` `modify` (`shown: model`) maps them
  onto the declared shape; `invalid_arguments: "{reasons}"` with Cline's text. X4's `check_arguments: none` would let the
  host do it all.
- **Host values in the prompt** (gap 2): a locale date (`11/30/2026`, declared `CLINE_DATE`), the rules section as a
  slot (`CLINE_RULES`). Covered by 0.7's host values.

## Custom (no proposal)

- Telemetry (data.cline.bot, otel.cline.bot) and the npm update check leave the container directly; not model traffic.
- The loop guard's soft notice at the 3rd identical call never reaches the model (Cline appends it to a conversation
  store the runtime overwrites): nothing to express.
