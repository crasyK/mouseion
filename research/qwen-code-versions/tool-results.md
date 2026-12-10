# Qwen Code 0.25.2: tool results

Source: tag `v0.25.2`, `packages/core/src/tools/*.ts`, `core/coreToolScheduler.ts`, `tools/truncation.ts`,
`config/config.ts`; envelope shapes checked against the board trial's session file (format only).

## 1. Envelope

A tool's `llmContent` becomes a Gemini `functionResponse` part `{id, name, response}` with
`response = {"output": <text>}` on success and `{"error": <text>}` on failure (non-zero exit, validation errors,
unknown tool). The converter sends `output`, else `error`, as the tool message's single text part
(`request-assembly.md` §3). Both read the same to the model; the difference matters for Harbor's ATIF, which reads
only `output`, so failed calls show up empty there (the board's "15.5% empty shell results").

The tool scheduler may append to a result before it is sent: truncation (§3), long-run advisories, file-read caching
notes. Results of parallel calls are sent in call order as consecutive tool messages.

## 2. Per tool (model-facing texts)

| Tool | Success text | Notes |
|---|---|---|
| `run_shell_command` | `Command: <command>\nDirectory: <directory or (root)>\nOutput: <output or (empty)>\nError: <error or (none)>\nExit Code: <code or (none)>\nSignal: <signal or (none)>\nProcess Group PGID: <pid or (none)>` | stdout and stderr merged in `Output`; `Error` is a spawn error only. A non-zero exit is sent under `error` with the same text. Cancel/timeout: `Command was cancelled by user before it could complete.` + output. Background (`is_background: true`): a started-in-background text with a task id (not traced) |
| `read_file` | the file text; when only part is read: `Showing lines <a>-<b> of <n> total lines.\n\n---\n\n<text>`; long lines cut with `... [truncated]` | default window and per-line cap from `read-file.ts`; images on text-only models: `[Unsupported image file: …]` |
| `write_file` | `Successfully created and wrote to new file: <path>.` / `Successfully overwrote file: <path>.` | `record_as_artifact` adds an artifact note |
| `edit` | success plus `Showing lines <a>-<b> of <n> from the edited file:\n\n---\n\n<snippet>` | the board's "edit echoes the edited lines"; requires a prior `read_file` of the file |
| `glob` | file list; none: `No files found matching pattern "<p>" <location>` | |
| `grep_search` | matches grouped by file (ripgrep); none: `No matches found for pattern "<p>" <location><filter>.` | `limit` param |
| `skill` | the skill's body | |
| `tool_search` | schemas of matched deferred tools (`select:<name>` or keywords), each in a `<function>{…}</function>` block | the returned schemas count as "reviewed" for `tool_call` (`syncReviewedDeclarations` re-reads them from the history); the `tools` array stays as it was. Deferred tools are moved into `tools` only at session start (when a resumed history already calls them, or when all fit a preload budget), not by `tool_search` (from source; no recorded `tool_search` turn checked) |
| `tool_call` | the wrapped tool's result | `{"name": …, "arguments": {…}}` |

## 3. Caps and truncation

- **Combined cap:** any string result above 25,000 characters or 1,000 lines (`DEFAULT_TRUNCATE_TOOL_OUTPUT_THRESHOLD`,
  `_LINES`) is saved to `<project temp dir>/<name>.output` and replaced by:

  ```text
  Tool output was too large and has been truncated.
  The full output has been saved to: <file>
  To read the complete output, use the read_file tool with the absolute file path above.
  The truncated output below shows the beginning and end of the content. The marker '... [CONTENT TRUNCATED] ...' indicates where content was removed.

  Truncated part of the output:
  <head>\n\n---\n... [CONTENT TRUNCATED] ...\n---\n\n<tail>
  ```

  (head, tail or both, by tool). If the wrapped text would not be shorter, the original stays. The board saw ~30k
  results and up to 200,000 for `read_file` (its own path).
- **Idle micro-compaction:** after 60 minutes without a request (`clearContextOnIdle.toolResultsThresholdMinutes`),
  old tool results are cleared from the history before the next request (`services/microcompaction`). Rare in a
  benchmark run, but it rewrites earlier tool messages.

## 4. Errors the model sees

| Case | Text |
|---|---|
| Unknown tool | `Tool "<name>" not found in registry. Tools must use the exact names that are registered.` + a Levenshtein suggestion (`Did you mean …?`) |
| Deferred tool called directly | an opt-in "not found" message pointing to `tool_search`/`tool_call` (`getOptInToolNotFoundMessage`; not rendered here) |
| Invalid arguments | schema-validator text in the AJV style (`params/<field> must be …`, `params must have required property '<p>'`), sent under `error` |
| Unparseable argument JSON | repaired or `{}` before validation (`request-assembly.md` §3), so usually a missing-property error |
| Denied (not in yolo) | not reached under `--yolo` |

The board's `loops/` view: Qwen's shell result "repeats the command" (686 chars on average) and `tool_call`
wrapper calls with malformed names happen; the exact repair path for those was not traced.
