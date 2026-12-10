# pi: what tool results look like to the model

Source: `packages/coding-agent/src/core/tools/{truncate,bash,output-accumulator,read,edit,edit-diff,write}.ts`,
`packages/agent/src/agent-loop.ts` (errors), `packages/ai/src/utils/validation.ts` and `json-parse.ts` (argument
errors), `packages/ai/src/api/openai-completions.ts` (how the result becomes a `tool` message). Tags `v1.2.0`, `v1.5.2`,
`v1.6.0`. The tool schemas and descriptions are in `tools-<version>.json` (identical in all three).

The `tool` message carries only text; `isError` is not visible to the model on Chat Completions. Text blocks are joined
with `\n`; empty text becomes `(no tool output)` (or `(see attached image)`); whitespace-only text is sent as-is in
1.2.0 but becomes `(no tool output)` in 1.5.2/1.6.0.

## Limits (all three versions)

| Constant | Value |
|---|---|
| `DEFAULT_MAX_LINES` | 2000 |
| `DEFAULT_MAX_BYTES` | 51200 (50 KB; `formatSize` prints `50.0KB`) |
| `GREP_MAX_LINE_LENGTH` | 500 chars |
| bash structured output for scripts (not model-facing) | 1 MiB |

Lines are counted by splitting on `\n` (a trailing newline does not count as a line). Bytes are UTF-8 bytes.

## bash

- Runs `bash -c <command>` (or the configured shell) in the cwd, stdout and stderr interleaved as they arrive,
  decoded as UTF-8 by a streaming `TextDecoder` (invalid bytes become U+FFFD). No ANSI stripping, no `\r` handling.
- Env: the shell env plus `PI_SESSION_ID`, `PI_SESSION_FILE`, `PI_PROVIDER`, `PI_MODEL`, `PI_REASONING_LEVEL`.
- No default timeout; the model may pass `timeout` in seconds.
- **Tail truncation**: the last 2000 lines or 50 KB, whichever is hit first. When truncated, the full output is kept in
  `<tmpdir>/pi-bash-<16 hex chars>.log` and a notice is appended after a blank line:
  - by lines: `[Showing lines <s>-<e> of <total>. Full output: <path>]`
  - by bytes: `[Showing lines <s>-<e> of <total> (50.0KB limit). Full output: <path>]`
  - one line longer than 50 KB at the end: `[Showing last <size> of line <e> (line is <size>). Full output: <path>]`
- Empty output: `(no output)`.
- Exit code ≠ 0: `<output or (no output)>\n\nCommand exited with code <n>` (error result).
- Killed by a signal: exit code 128 + signal number.
- Timeout: `<output, if any>\n\nCommand timed out after <n> seconds`; 1.5.2/1.6.0 add
  `. The shell exited with code <x> after <y> seconds, but background processes it started kept writing output until the timeout.`
  when the shell itself had already exited (changelog 1.5.1, #11613).
- 1.6.0 only: when the retained tail is the end of one over-long line with no newline, that end is shown instead of an
  empty string (`output-accumulator.ts` `snapshot()`).

The temp-file path is random per call: a host-supplied value for a copy.

## read

- Text files: no line numbers, no prefixes; the selected lines verbatim (`offset` is 1-based; `limit` lines).
  **Head truncation** to 2000 lines / 50 KB, never cutting a line. Notices after a blank line:
  - by lines: `[Showing lines <s>-<e> of <total>. Use offset=<next> to continue.]`
  - by bytes: `[Showing lines <s>-<e> of <total> (50.0KB limit). Use offset=<next> to continue.]`
  - user limit stopped early: `[<remaining> more lines in file. Use offset=<next> to continue.]`
  - first selected line alone over 50 KB (whole text replaced):
    `[Line <n> is <size>, exceeds 50.0KB limit. Use bash: sed -n '<n>p' <path> | head -c 51200]`
  - offset past the end (error): `Offset <offset> is beyond end of file (<lines> lines total)`
  - `<total>` is `content.split("\n").length` (a trailing newline counts as an extra empty line here).
- 1.5.2/1.6.0 stream the file instead of reading it whole (changelog 1.5.1, #9654); the text and notices are meant to be
  identical. Not verified byte-for-byte on edge cases (fractional or negative `offset`/`limit` fall back to the old path).
- Images (jpg, png, gif, webp, bmp by content sniffing): `Read image file [<mime>]` plus resize hints on new lines, and
  the image itself (auto-resized). For a model without image input:
  - 1.2.0 and 1.5.2 append `[Current model does not support images. The image will be omitted from this request.]`
    to the text, and pi-ai replaces the image with `(tool image omitted: model does not support images)`;
  - 1.6.0 no longer stores that note (changelog 1.6.0, #12131); only the placeholder remains.
  For a vision model the image goes in a separate user message after the tool messages (`request-assembly.md`).
- File errors are Node's messages, e.g. `ENOENT: no such file or directory, access '<abs path>'`.

## edit

- Success: `Successfully replaced <n> block(s) in <path>.` (`<path>` as the model wrote it). Same in all three.
- Errors (same text in all three):
  - `Could not find the exact text in <path>. The old text must match exactly including all whitespace and newlines.`
    (several edits: `Could not find edits[<i>] in <path>. The oldText must match exactly including all whitespace and newlines.`)
  - `Found <k> occurrences of the text in <path>. The text must be unique. Please provide more context to make it unique.`
    (several: `Found <k> occurrences of edits[<i>] in <path>. Each oldText must be unique. Please provide more context to make it unique.`)
  - `oldText must not be empty in <path>.` / `edits[<i>].oldText must not be empty in <path>.`
  - `No changes made to <path>. The replacement produced identical content. This might indicate an issue with special characters or the text not existing as expected.`
    (several: `No changes made to <path>. The replacements produced identical content.`)
  - `edits[<a>] and edits[<b>] overlap in <path>. Merge them into one edit or target disjoint regions.`
  - `Could not edit file: <path>. Error code: <code>.`
  - `Edit tool input is invalid. edits must contain at least one replacement.`
- Arguments are normalised before validation: `edits` given as a JSON string or a single object, and top-level
  `oldText`/`newText`, are turned into an `edits` array.
- Matching runs on LF-normalised text with a BOM stripped; a fuzzy fallback exists. 1.5.x changed how the result is
  written back (only touched lines take the file's line ending; changelog 1.5.1, #8544). That changes the file on disk
  for CRLF or mixed files, not the tool result text.

## write

`Successfully wrote to <path>` (same in all three). Parent directories are created.

## Errors outside the tools (agent loop, `agent-loop.ts`)

| Case | Text |
|---|---|
| unknown tool | `Tool <name> not found` |
| aborted | `Operation aborted` (1.6.0 also gives skipped calls of an aborted batch this result) |
| a tool throws | the error's message |
| invalid arguments | `Validation failed for tool "<name>":\n  - <dotted path>: <message>\n\nReceived arguments:\n<JSON.stringify(args, null, 2)>` |
| malformed argument JSON (1.5.2/1.6.0 only) | `Invalid arguments for tool "<name>": <parse error>\n\nReceived arguments:\n<raw text>` |

The validation messages changed with the validator (changelog 1.5.0: TypeBox replaced by pi-schema):

| Case | 1.2.0 (TypeBox 1.3.27) | 1.5.2 / 1.6.0 (pi-schema) |
|---|---|---|
| missing required `path` | `  - path: must have required properties path` | `  - path: missing` |
| wrong type | `must be string` | `expected string` |

Coercion also changed (1.2.0: TypeBox `Value.Convert` plus pi's own coercion; 1.5.x: pi-schema `parse()` with coercion),
so some arguments accepted by one version are rejected by the other. In 1.2.0 a malformed argument JSON is repaired or
partially parsed and the tool may run with partial arguments (changelog 1.3.0, #10897).
Only these two message texts were checked in the bundles; other pi-schema and TypeBox messages were not catalogued.
