# dsh 0.2.2-rc.1: tool results

Source: `@deepseek-ai/dsh-tool-bash` (`render.js`), `dsh-tool-fs` (read/write/edit), `dsh-tool-fs-search`,
`dsh-tool-jobs`, `dsh-jobs-local`, `dsh-bash-sandbox` (profile `timeoutMs` 60,000), `dsh-spill-policy` (profile
`maxInlineTokens` 12,500), `dsh-output-retention`, `dsh-compaction-tool-result-pruner`, `dsh-repeat-tool-reminder`,
`dsh-tools` (argument validation), `dsh-llm-pi-ai` `context.ts`. Board trial results (write, failed command, long
listing, invalid call) were reproduced byte for byte (README §Verification).

## 1. How a result reaches the wire

The tool returns text blocks; dsh stores them as a `tool/result` message; at request time the text blocks are joined
with `""` into one string (`flattenText`), an empty string becomes `(no output)`, and pi-ai writes
`{"role":"tool","content":<text>,"tool_call_id":<id>}` (whitespace-only text → `(no tool output)`). Errors are not
flagged on the wire (`isError` stays in dsh). Results come in call order, one message per call.

## 2. bash

`renderResult`: stdout, then (if any) `[stderr]\n<stderr>` (a newline inserted if stdout lacks one), else
`(no output)`; then markers, each on its own line:

| Case | Marker |
|---|---|
| exit code ≠ 0 | `[exit code: N]` (none for exit 0) |
| killed | `[killed by signal: SIG…]` |
| timeout without promotion | `[timed out after <ms>ms]` |
| stopped | `[stopped: <reason>]` |
| sandbox denial | `[sandbox: file access denied under <mode> mode]` (not under danger-full-access) |

Example (board): `[stderr]\nbash: line 17: python3: command not found\n[exit code: 127]`.

- **Timeout = background.** The profile's bash timeout is 60,000 ms (`bash-sandbox.timeoutMs`; the model may pass
  `timeoutMs`, capped by the executor). On expiry the command is not killed but promoted to a background job:
  `<output so far>\n[still running after 60000ms; moved to background job <id>]`. `run_in_background: true` returns
  `started background job <id>` at once. Collected later with `job_output` (`job_kill`, `job_list`).
- **Truncation.** Each stream keeps its tail; if bytes were dropped: `<tail>\n[output truncated; full output: <spill
  path>]` (`(unavailable)` without a path). Job rings keep 256 KiB while running, 16 KiB once settled; a read that
  lost bytes adds `[some output was dropped from memory; full output: <paths>]`.
- Each call is a fresh `bash -c` in `workdir` (default the cwd); `$DSH_*` variables describe the harness environment.

## 3. read, write, edit (OpenCode-style envelope)

```text
<path>/app/regex.txt</path>
<type>file</type>
<content>
1: first line
2: second line

(End of file - total 2 lines)
</content>
```

- read: lines numbered `N: text`; footer `(End of file - total N lines)`, or `(Showing lines A-B of N. Use offset=B+1
  to continue.)`, or `(Output capped. Showing lines A-B. Use offset=B+1 to continue.)` at the 50 KiB cap
  (`READ_MAX_BYTES`). Images through `read_image` (`<type>image</type>`; refused for a text-only model).
- write: `<path>…</path>\n<type>file</type>\n<content>\nCreated file\n</content>` (or `Updated file`); no content
  echoed.
- edit: `The file <path> has been updated successfully.` / `… All occurrences were successfully replaced.`
  (`replace_all`).

## 4. glob, grep

`dsh-tool-fs-search` (ripgrep-backed): grep lines capped at 2,000 bytes each, raw output capped at 20 MB, results then
bounded by the spill policy; over-cap glob results are not sampled (`sampleOverCapGlobResults: false`). Exact footers
not rendered offline.

## 5. Spill policy (every tool)

A result whose estimated size exceeds 12,500 tokens (dsh's estimate: `ceil(chars/4)` + 4 per block) keeps a head and a
tail of half the budget each, joined by `\n\n[...]\n\n`, plus the notice
`(Omitted <n> bytes. Full formatted result stored at: <path>. <retrieval hint>)`; the full text goes to a spill file.

## 6. Pruning (only during compaction)

When compaction runs (`compaction.md`), every stored tool result over 8,192 code points is rewritten in place: first
4,096 + `\n\n[... tool result middle pruned ...]\n\n` + last 1,024. Earlier requests are unaffected; after it the
pruned text is what the model sees.

## 7. Errors and reminders

- **Invalid arguments** (schema violations, `dsh-tools`): `Error: invalid arguments: <violation>; <violation>`, e.g.
  `Error: invalid arguments: missing required property "description"` (board: a bash call without `description`).
  No coercion or repair; the call does not run.
- **Unparseable argument JSON**: the call's arguments are stored raw; execution sees the validator's verdict on the
  parsed value (pi-ai's parse falls back to `{}` for the wire).
- Thrown tool errors render as `Error: <message>`.
- **Repeated identical calls** (`repeat-tool-reminder`, thresholds 3, 5, 8, arguments compared after a deep key sort):
  at 3, a context message `You are repeating the exact same tool call with identical arguments. Carefully analyze the
  previous result before calling again: if the task is not complete, try a different approach or different arguments
  instead of repeating the call.`; at 5 and 8, `Repeated tool call detected:\n- tool: <name>\n- consecutive_calls:
  <n>\n- arguments: <canonical JSON, first 500 chars…>\nThe repeated calls are not making progress. Do not call this
  tool with these exact arguments again. …`. Injected between steps as extra user context (exact framing not rendered
  offline).
- **Job completion**: background jobs notify in-session when they finish (system prompt §tool:jobs); the notice text was
  not rendered offline.

## 8. Caps summary

| Cap | Value |
|---|---|
| bash foreground wait | 60 s, then background |
| read | 50 KiB per call |
| any result inline | 12,500 estimated tokens (head/tail + spill notice) |
| pruning at compaction | > 8,192 code points → 4,096 + marker + 1,024 |
| grep line | 2,000 bytes |

The board's ATIF showed outputs "cut at exactly 8,192 chars, no notice" (`../board-trajectories/context/README.md`):
that is the `--json` event stream's own 8 KiB string cap (the board adapter's docstring), not what the model saw.
