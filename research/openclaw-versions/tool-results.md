# OpenClaw 2026.11.1: tool results and error texts

From source (`src/agents/bash-tools.*.ts`, `src/agents/embedded-agent-runner/tool-result-truncation.ts`,
`context-truncation-notice.ts`, `packages/llm-core/src/validation.ts`, `packages/tool-call-repair/`) and the board's
aggregates; no tool ran here. Results go back as plain-text `tool` messages (`(no output)` when empty).

## 1. Sent tools (Harbor's config)

`apply_patch`, `dispatch_action` (calls a deferred tool: `{id, args}`), `edit`, `exec`, `heartbeat_respond`, `ls`,
`openclaw` (gateway/system setup), `process` (control background exec sessions: list, poll, log, write, send-keys,
submit, paste, kill, clear, remove), `read` (text caps 2,000 lines or 50 KB, as pi; images attach), `sessions_yield`,
`tool_describe`, `tool_search`, `write`; with an image-capable model entry also `computer` and `view_image`. The
`message` tool is denied by Harbor (`tools.deny: ["message"]`). The board saw `exec` 74%, `process` 16%, `write`,
`edit`, `read`, `view_image`, `dispatch_action`, `ls`, `tool_search` (Terminal-Bench).

## 2. `exec`

- Runs the command in the user's shell; returns after `yieldMs` (default 10,000 ms) with a handle if still running:
  `Command still running (session <id>, pid <pid>) …`; continue with `process poll`.
- Completed: the output; a non-zero exit appends `\n\n(Command exited with code <n>)`
  (`bash-tools.exec-runtime.ts`).
- Failures (`formatExecFailureReason`): `Command not found` (exit 127), `Command not executable (permission denied)`
  (126), `Command timed out after <n> seconds.` (+ retry guidance and, when continuation is possible, "If it should
  keep running, start it with exec background=true or yieldMs so OpenClaw can register a pollable process session.
  Do not rely on shell backgrounding with a trailing &."), `Command timed out waiting for output.`,
  `Command aborted by signal <sig>`, `Command aborted before exit code was captured`.

## 3. `process`

`poll` of a running session: the new output or `(no new output)`, then an input-wait hint or
`\n\nProcess still running.`; of a finished one: output + `\n\nProcess exited with <code/signal>.` (or "Process
stopped by request (…)."), prefixed by `[earlier output is omitted from this poll; use action=log with offset and
limit to inspect retained output]` when output was dropped (`bash-tools.process.ts`). The board saw half of the
polls repeat the previous call exactly.

## 4. Caps and truncation

- Per result, a budget derived from the context window (`tool-result-truncation.ts`: at most half of the context
  for all tool results together, `MIN_KEEP_CHARS` 2,000). The board saw **64,000 characters**, head and tail, with
  `\n\n⚠️ [... middle content omitted — showing head and tail ...]\n\n` in the middle; the tail is kept when it holds
  error words or exit facts (`hasImportantTail`).
- Elsewhere the notice `[... <n> more characters truncated; rerun with narrower args if needed]`
  (`context-truncation-notice.ts`).
- `read` keeps pi's caps and notices.
- Old tool results can be cleared from the context: `[Old tool result content cleared]`, images
  `[image removed during context pruning]` (cache-TTL pruning).

## 5. Errors

| Case | Text | Where |
|---|---|---|
| Arguments fail the schema | `Validation failed for tool "<name>":\n<errors>\n\nReceived arguments:\n<JSON.stringify(args, null, 2)>` | `packages/llm-core/src/validation.ts` |
| Malformed or misnamed calls | repaired where possible before validation (`packages/tool-call-repair`) | not exercised |
| Unknown tool, deferred tool called directly | an error result naming the tool; deferred tools must go through `dispatch_action` (prompt: "Deferred names are not directly callable") | source |
| Repeated identical calls | loop detection (`src/agents/tool-loop-detection.ts`) may answer instead of running | source |

The board saw `exec` with empty arguments (1,557 calls, 1,515 in one turn) on flint, and an identical-retry rate of
0.20 for OpenClaw, the highest.

**Update 2026-11-26:** see README.md, "Corrections and additions" (OpenClaw's own loop run offline).
