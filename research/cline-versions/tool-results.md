# Cline CLI 3.0.75: tool results

Source: tag `cli-v3.0.75`, `sdk/packages/core/src/extensions/tools/definitions.ts` (tool factories),
`extensions/tools/executors/{bash,file-read,editor,output-limits}.ts`, `agents/src/agent-runtime.ts` (tool execution,
error results), `shared/src/llms/ai-sdk-format.ts` (wire form). From source; the wire form was checked with the gateway
driver (`example-request-3.0.75.json`, `history_request`).

## 1. Envelope

Every result is one `tool` message, content = the result serialised (`request-assembly.md` §5):

- the executor's value: string → as is; object/array → compact `JSON.stringify` in the executor's key order;
- a thrown error, an unknown tool, a skipped call: `isError: true` with output `{"error":"<message>"}` →
  `{"error":"Unknown tool: <name>"}` etc.

The three working tools return **records** `{query, result, success}` (+ `error` on failure, key order `query, result,
error, success`):

| Tool | Result | Notes |
|---|---|---|
| `run_commands` `{commands: string[]}` | an array, one record per command: `{"query":"<command, ≤ preview limit>","result":"<stdout>[\n[stderr]\n<stderr>]","success":true}`; non-zero exit: `{"query":…,"result":"<output>","error":"Command exited with code <n>","success":false}`; signal: `Command terminated by signal <s>`; other failures `result:""`, `error:"Command failed: <msg>"`; timeout `Command timed out after <ms>ms` | the commands run **concurrently** (`Promise.all`); output middle-truncated at 48,000 chars: head 24,000 + `\n[... output truncated: <n> chars total. Refine the command (grep, head, tail) to view the elided middle ...]\n` + tail; long commands in `query` cut with ` ... [command truncated: <n> more chars; full command is in the tool call input]` |
| `read_files` `{files: [{path, start_line?, end_line?}]}` | an array, one record per file: `{"query":"<path>[:<a>-<b>]","result":"<numbered lines>","success":true}`; errors `Error reading file: <msg>`, `Invalid file range: <msg>` | lines as `<n padded> \| <text>` (line numbers on by default); at most 2,000 lines / 48,000 chars; lines over 2,000 chars end in ` [line truncated]`; partial reads end in `\n\n[Showing lines <a>-<b> of <n>. Use start_line/end_line to read other sections.]`; images become content parts (placeholder text for text-only models) |
| `editor` `{path, old_text?, new_text, insert_line?}` | one record: `{"query":"<operation>:<path>","result":"<text>","success":true}` with `File created successfully at: <path>`, `Edited <path>\n<diff>`, `Inserted content at line <n> in <path>.`; errors `Editor operation failed: No replacement performed: text not found in <path>.` and size errors | paths must stay within the cwd |
| `submit_and_exit` `{summary, verified}` | the executor's string | ends the run after this turn's tools; no request follows |

## 2. Caps

- Command output 48,000 chars (above); file reads 2,000 lines / 48,000 chars; search output 48,000 (search not in yolo).
- Compaction's transcript cuts tool results to 2,000 chars (`TOOL_RESULT_CHAR_LIMIT`), only inside the summary request.
- No later rewriting of old results in the request (no masking or pruning); only compaction changes history.

## 3. For the rebuild

The host tools must produce the records exactly (field order `query, result, error, success`; `success` last), and the
wire must `JSON.stringify` them compactly. A command's output and exit code come from the recording; the record shape
and the truncation marker are the tool pack's.
