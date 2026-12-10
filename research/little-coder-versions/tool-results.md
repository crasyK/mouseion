# little-coder 1.20.0: tools and their results (Terminal-Bench)

Three tools (`tools-1.20.0.json`), all served by the Harbor adapter's shell proxy (`_HarborShellProxy`) through pi's
RPC extension-UI requests.

## ShellSession `{command: string, timeout?: integer}`

- No or blank command: `Error: command is required`.
- `timeout` clamped to 5..600 (default 30).
- The command runs in the task container as
  `cd <cwd> 2>/dev/null; { <command> ; } ; __rc=$? ; printf '\n<__LC_END_<hex>__>:%d:' $__rc ; pwd`
  (`environment.exec`), so the proxy keeps the cwd (first `/app`) and the exit code from the sentinel.
- Result (`_format_output`): stdout, then `"\n[stderr]\n" + stderr`; ANSI sequences and `\r` removed; runs of equal
  lines collapsed to `  [... N duplicate line(s) collapsed ...]`; over 200 lines, the first 100 and last 50 around
  `  [... N lines truncated ...]`; then a footer `[exit=<code> cwd=<cwd> timed_out=<bool>[ output_truncated=true]
  backend=harbor-env]`. A timeout gives `command timed out` with `exit=-1 … timed_out=true`; another exec error
  `env.exec error: <message>`.

## ShellSessionCwd `{}`, ShellSessionReset `{}`

Cwd runs `pwd` the same way (a footer only when the output is empty). Reset sets the cwd back to `/app` and answers
`Session '<session id>' unstuck and reinitialized.`

## Before a call runs (pi-agent-core 0.83, tools in "parallel" mode)

All of a reply's calls are prepared before any executes; the adapter's proxy then answers them one at a time in call
order.

1. A reply that ended at `length` with calls: none runs; each gets `Tool call "<name>" was not executed: the response
   hit the output token limit, so its arguments may be truncated. Re-issue the tool call with complete arguments.`
2. An unknown tool: `Tool <name> not found`.
3. Arguments: parsed by pi's streaming JSON parser (repairs, partial JSON), then **coerced** by the schema
   (`coerceWithJsonSchema`: a numeric string to an integer/number, null to the type's zero, "true"/"false" to booleans,
   a number to a string) and validated; failures read
   `Validation failed for tool "<name>":\n  - <path>: <message>\n\nReceived arguments:\n<JSON, 2-space indent>`
   (`must have required properties command`, `must be string`, `must be integer`). The coerced arguments run; the
   model's own argument text is sent back.
4. `beforeToolCall` extensions: tool-gating (other tools blocked; none offered), permission-gate (accept-all: off),
   **write-guard**: for each path a shell command writes to (`>`, `>|`, `tee` (with `-a` too), `dd of=`; not `>>`,
   fd duplications, `/dev/*`, quoted text or heredoc bodies), resolved against **pi's** cwd (`/work`), if it exists
   where pi runs (`existsSync` in the controller container), the call is blocked with the guard's text:
   `Write refused — <path> already exists.\n\nWrite is for creating NEW files only. To change an existing file, use
   Edit: …` plus `(This applies to shell redirection too …)`. The blocked call's result is that text, bare.

None of the guards fired in the 11 recordings; the static check's scenario `s6-guards-arguments` exercises them
through little-coder's own code.
