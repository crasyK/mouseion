# Continue CLI 1.5.47: tool results

Source: `extensions/cli/src/tools/*.ts`, `util/truncateOutput.ts`, `stream/streamChatResponse.helpers.ts`; captures
`cntools`, `cnshapes`, `cnask`, `cnexit`.

## 1. Shape

Plain text in `{"role":"tool","content":…,"tool_call_id":…}`. A tool's thrown error becomes
`Error executing tool <name>: <message>`; checks before the tool runs give their own sentence.

| Tool | Result seen / worded in the source |
|---|---|
| `List` | `Files in <abs dir>:\nnotes.txt (file, 24 bytes)` (one line per entry, `(directory)` for dirs); not a directory: error `Error: Path is not a directory: <dir>` |
| `Read` | `Content of notes.txt:\nhello world\nsecond line\n` (the path as given); missing: `Error executing tool Read: File does not exist: missing.txt`; too large (over 100,000 characters or 5,000 lines, both divided by the reply's call count): `File is too large to read: <path> (<n> characters, <m> lines). Maximum allowed: …` with the parallel note. Marks the file as read |
| `Write` | `Successfully created file: <path>` or `Successfully wrote to file: <path>\nDiff:\n<unified diff>` |
| `Edit` | `Successfully edited <abs path>\nDiff:\nIndex: <abs>\n===…===\n--- <abs>\n+++ <abs>\n@@ -1,2 +1,2 @@\n hello world\n-second line\n+2nd line\n`; a file not `Read` earlier in the run: `You must use the Read tool to read notes.txt before editing it.` |
| `Bash` | stdout; stdout + `\nStderr: <stderr>` when stderr is non-empty and the exit code 0; exit ≠ 0 **with** stderr: `Error executing tool Bash: Error (exit code 3): err\n`; exit ≠ 0 without stderr: just stdout (not an error) |
| `Checklist` | `Task list status:\n<checklist>` |
| `AskQuestion` | never returns in headless mode (below) |
| `Exit` | ends the process with status 1 (`gracefulExit(1)`); no result is sent |
| `Skills` | the skill's content; unknown: a `ContinueError` listing the available names |
| `Fetch` | the URL converted to markdown, truncated (`CONTINUE_CLI_FETCH_MAX_OUTPUT_LENGTH`) |
| `CheckBackgroundJob` | job status and output; unknown id: `Job <id> not found` |

Engine-like texts: unknown tool `Tool bash not found`; a missing required parameter
`Required parameter "filepath" missing for tool "Read"` (also for `[1,2]`, `{}`, the `{"arguments":…}` envelope:
only presence is checked); a wrong type reaches the tool (`{"filepath":5}` → `t.startsWith is not a function`, a
minified name).

## 2. Bash

`$SHELL -l -c <command>` (login shell; `/bin/bash` if `SHELL` is unset), in the working directory. Timeout 180 s by
default, the model's `timeout` (seconds) capped at 600; on timeout: output so far +
`\n\n[Command timed out after 180 seconds of no output]`. Background jobs (≤ 5) through `CheckBackgroundJob`.

**Truncation from the start**, limits **divided by the number of calls in the reply**: 1,000 lines and 50,000
characters (`CONTINUE_CLI_BASH_MAX_OUTPUT_LINES`/`_CHARS`) → `(previous <n> lines truncated)\n\n<last lines>`, and,
when the reply had more than one call, `\n\n(Note: output limit reduced due to <k> parallel tool calls. Single-tool
limit: 50,000 characters or 1,000 lines.)`. Seen: `seq 1 40000` as one of three calls kept the last 332 lines
(`floor(1000/3)` = 333 lines split on `\n`, the last one empty) with `(previous 39668 lines truncated)`. Character
truncation snaps to a line boundary within 1,000 characters.

## 3. Endings caused by tools

- `Exit`: status 1, immediately.
- `AskQuestion` (allowed by default) in headless mode: the answer promise is never resolved, nothing else keeps Node's
  event loop busy, and the process **exits 0 right after the call** without another request (`cnask`: one request,
  exit 0).
