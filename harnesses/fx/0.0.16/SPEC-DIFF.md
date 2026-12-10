# fx 0.0.16: what Fausth would need (spec diff)

Against Fausth **0.7.0** (`docs/spec-v0.7.md`). The user's rule (2026-11-25, `docs/plan-automation.md` §4): spec
changes are **collected, not applied** per harness; each item is a concrete proposal for the round-3 review, with the
host code that stands in meanwhile. Cross-harness view: `docs/gaps.md`. Gap numbers are `NOTES.md`'s; other entries'
items: Hermes D1–D8, OpenCode O1–O7, mini-swe-agent M1–M5, Kimi Code K1–K5, Qwen Code Q1–Q8, Codex X1–X6, OpenClaw
C1–C6.

Nothing here is decided. fx's needs are mostly about **where text goes**: separate system messages, values in them,
text appended to tool results, a message for one request only, and an end after a batch.

## F1. Several system messages before the task (gap 1) — Codex X1

- **fx:** seven `system` messages, never merged: the prompt, the web-search guidance, the project-instructions
  guidance, the MCP list, the turn context, the permission note, the language rule (prompt-assembly.md); then the task.
  A subagent's child sends the first six.
- **Fausth 0.7:** `session_start` `add_context` is appended to `system` with the wrapper (§9.1): one system text.
- **Stand-in:** six `session_start` hooks (`fx-web-search` … `fx-language`); `wire.split_system` takes their wrappers
  out of `system` and writes each text as a `system` message of its own (§9.2's escape undone).
- **Proposal:** X1's `message` member on a `session_start` `add_context`, with `role: "system"` allowed: the text is
  rendered unwrapped as a message of that role after the prompt, in hook order; texts with the same `group` are the
  parts of one message, texts without a group are messages of their own and never merge. The neutral request then
  carries `system` as a list (the prompt first), which a Chat Completions adapter writes as consecutive `system`
  messages. fx is the case X1 didn't cover: same role, separate messages.
- **Recurs:** Codex X1 (a `developer` message of parts, a `user` message of parts), Kimi K2, Qwen Q2, OpenClaw C1.
  Fifth harness with context messages of its own before the conversation.

## F2. Host values in hook texts, and an optional line (gap 2) — Codex X2, Kimi K3, Qwen Q8, OpenClaw C2, C6

- **fx:** the turn context holds the workspace root, cwd, `<uname -s> <uname -r>`, the shell path, the UTC date, the
  home directory and git lines; `git_branch: <b>` is a line of its own only in a repository, with no blank lines
  around it (context.zig buildTurnContextFragment).
- **Fausth 0.7:** §2.1 fills `prompt` and tool descriptions only; its blocks and slots are paragraphs.
- **Stand-in:** `host_values: [WORKSPACE_ROOT, KERNEL_RELEASE, SHELL_PATH, DATE_UTC, GIT_CONTEXT]` with `${CWD}`,
  `${HOME}`, `${OS}`; the binding `fx_context` fills `with.text`; `GIT_CONTEXT` holds all git lines (so the file
  doesn't hold `git_branch: `).
- **Proposal:** X2's (fill `with` texts of `session_start` and `user_prompt` hooks as §2.1 fills the prompt) plus C6's
  line form of the block: `${if GIT_BRANCH}` / `${end}` on lines of their own, so the file says
  `${if GIT_BRANCH}\ngit_branch: ${GIT_BRANCH}\n${end}` and a standard `DATE_UTC` (`YYYY-MM-DD` in UTC; fx, Kimi and
  Codex differ only in the zone) could join `DATE`.
- **Recurs:** five harnesses now (Kimi, Qwen, Codex, OpenClaw, fx); C6's line form is needed a second time.

## F3. The provider's reasoning fields, sent back as received (gap 3) — Kimi gap 9

- **fx:** every reply's `reasoning`, `reasoning_content` and `reasoning_details` are kept with their presence (a field
  seen only as `null` goes back as `null`) and sent back in that fixed order, under their own names, while provider,
  model and the reply's call ids are unchanged; otherwise they are dropped (chat_completions_protocol.zig
  reasoning_state, write_replay, project_replay).
- **Fausth 0.7:** a response has one `reasoning` text and an opaque `reasoning_opaque` that the Chat Completions
  adapter never sends back (§9); the adapter names the reasoning `reasoning_content`.
- **Stand-in:** `wire.Notes` keeps each reply's fields; `main_body` writes them and checks the engine's `reasoning`
  against them. On KIT (only `reasoning_content`) the adapter's default would produce the same bytes for replies with
  reasoning, but not for a field present as `null` or `""`.
- **Proposal:** a Chat Completions adapter option `reasoning_replay_fields: as_received`: the host puts the provider's
  reasoning fields in `reasoning_opaque` as `{"chat_fields": [[name, value], …]}` (values as received, `null`
  included), and the adapter writes them back in that order instead of `reasoning_content` (with `reasoning_replay`
  deciding which replies). Model and provider changes don't happen inside one Fausth run, so the drop rule needs no
  spec text.
- **Recurs:** Kimi (reasoning back under the field each part arrived in; wire), mini-swe-agent (LiteLLM's
  `provider_specific_fields`; wire). Third harness re-sending the provider's own fields.

## F4. Text appended to a tool result, unwrapped (gap 6) — OpenCode O4, Kimi K2

- **fx:** appends to a tool result, as plain text: the identical-failure suffix (`\n\nThis exact call has already failed
  <n> times this turn with the same arguments. Do not retry it unchanged.`), `<fx-context-update>` blocks when cwd,
  date or permissions changed, `<scoped-rules>` with an AGENTS.md a tool first reached.
- **Fausth 0.7:** `post_tool` `add_context` appends `"\n\n"` + the wrapper (§9.3); `replace` can rewrite the whole
  text, but its wrapper is the whole message.
- **Stand-in:** none needed in replay (fx's recorded tool text includes it); live doesn't add it.
- **Proposal:** O4's `wrap: false` on `add_context`, for tool events too: `"\n\n"` + the text as it is. A handler that
  counts identical failures reads `view` (failed entries with the same tool and arguments this turn).
- **Recurs:** OpenCode O4 (`<system-update>` and continuation texts), Kimi K2 (unwrapped reminders), Qwen Q1.

## F5. An end after a batch, before the next request (gap 10) — mini M2, Hermes D3

- **fx:** after a batch of calls, three conditions end the turn without another request: the third batch in a row
  whose calls all had arguments that weren't JSON objects; a shell call that failed with the same stored arguments as a
  failed shell call of the previous batch; a repeated shell validation correction (tool_admission.zig, orchestrator.zig
  after the batch).
- **Fausth 0.7:** `end` exists on `post_response` and `post_tool`. `post_tool` doesn't fire for malformed or
  schema-failed calls (§8 step 3.5), and its `end` stops the batch's later calls, which fx runs.
- **Stand-in:** the host's `BatchRules` decides at the next `model()` call and ends the run there (`host_end`).
- **Proposal:** `end` allowed on `pre_request`: the run ends with `harness_end` before the request is made. The
  hook input's `view` shows the batch's results (failed entries for malformed and schema-failed calls, §5.3), `context`
  the calls' argument texts, so a handler can count malformed batches and compare failed shell calls.
- **Recurs:** mini M2 (end from a tool's output), Hermes D3 (end after replies of unknown tools). First harness that
  ends after the batch as a whole.

## F6. A message in one request only (gap 9) — Qwen Q1

- **fx:** a stream the transport broke after output is re-sent with a recovery prompt (`The previous response was
  interrupted. …`, or three others for an incomplete or uncertain tool call) as a user message at the end of that
  request; once an answer arrives, later requests no longer have it (orchestrator.zig appendRecoveryConversationContext,
  an overlay per attempt).
- **Fausth 0.7:** a `retry` text is logged and rendered from then on.
- **Stand-in:** the host re-sends in the wire, the engine never sees the failed attempt (synthetic check only: through
  Mouseion's proxy such a stream ends cleanly and fx reads it as incomplete).
- **Proposal:** Q1's `volatile: true`, on `retry` as well (`text` rendered for the next request only, `wrap: false`),
  with the failed response handed to the engine as `failure` so the log shows the attempt.
- **Recurs:** Qwen Q1 (the auto-memory catalog in every request, never stored).

## Joins existing rows (no new proposal)

- **No schema check** (gap 4): each tool decodes its own arguments; joins D1, M5, X4.
- **Argument repairs shown repaired** (gap 5): covered by 0.7's `pre_check` `modify` with `shown: modified`.
- **The continuation after silent tool steps** (gap 8): covered by 0.7's `post_response` `retry` (`wrap: false`,
  `keep_reply`).
- **Subagents** (gap 11): `run` is a §13.1 binding to the file's own sub-agent (Kimi K5); `message` (named persistent
  children with results arriving later) has no spec concept yet.
- **Call ids** (gap 12): joins "Call ids rewritten by the harness" (D5, OpenCode gap 2, OpenClaw gap 5).
- **Compaction** (gap 14): not rebuilt; a sixth shape for the compaction rows (exact user messages and final replies,
  model-written notes, record handles).

## Custom (no proposal)

- The hand-written body and headers (gap 15), measured values in shell results (gap 7), fx's failure JSON for
  arguments that aren't JSON (Zig's scanner offsets: the host's `parse_error`), the HTTP retry classes (gap 9).
