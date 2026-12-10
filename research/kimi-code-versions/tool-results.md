# Kimi Code 2.2.0: tool results

Source: tag `@moonshot-ai/kimi-code@2.2.0`, `packages/agent-core-v2/src/agent/contextMemory/toolResultRender.ts`,
`agent/toolResultTruncation/toolResultTruncationService.ts`, `agent/toolExecutor/toolExecutorService.ts`,
`agent/tools/*`, `tool/toolContract.ts`; the rendering rule checked by rebuilding the board trial's requests 3–6
byte for byte.

## 1. Rendering (at request time)

The stored result (`output`, `isError`, `durationMs`, `note`) is rendered into the tool message each time a request is
built (`renderToolResultForModel`):

1. **Status:** error with text → `<system>ERROR: Tool execution failed.</system>\n<output>`; error without text →
   `<system>ERROR: Tool execution failed. Tool output is empty.</system>`; success with empty (or "Tool output is
   empty.") text → `<system>Tool output is empty.</system>`; otherwise the output.
2. **Wall time:** for `Agent`, `AgentSwarm`, `Bash`, `FetchURL`, `Glob`, `Grep`, `WebSearch` and MCP tools, a first
   line `Wall time: <durationMs/1000 with 3 decimals> seconds` (e.g. `Wall time: 0.058 seconds`). **The measured
   run time of the tool is part of the bytes.**
3. **Note:** appended after a newline when the tool set one.

Write, Read, Edit and the other tools get no wall-time line (`Wrote 305 bytes to /app/regex.txt`).

## 2. Per tool (texts seen or in source)

| Tool | Text |
|---|---|
| `Bash` | stdout and stderr as produced. Exit 0 with no output: `Command executed successfully.` (with output: the output alone, as in the board trial). Non-zero exit: the output (or `Process exited with code <n>` when there is none), then `Command failed with exit code: <n>.`, as an error (so after the status line); the board shows `…command not found\nCommand failed with exit code: 127.` (the joiner was not traced). Timeout: `Command killed by timeout (<label>)`; cancel: `Interrupted by user` |
| `Write` | `Wrote <n> bytes to <path>` |
| `Read` | parameters `path`, `line_offset`, `column_offset`, `n_lines`, `max_chars`; output format not rendered here (source `agent/tools/os/read`); image files are refused with a pointer to `ReadMediaFile` (or without `image_in`: "is an image file. The current model does not support image input …", the board's probe) |
| `Grep` | ripgrep results; `Results truncated to <n> lines (total: <t>). Use offset=<o> to see more.` |
| `Edit`, `Glob`, `TodoList`, `Task*`, `Cron*`, goals | per tool (source `agent/tools/**`; not rendered here) |

## 3. Cap and spill

Any result whose text exceeds **50,000 characters** (`DEFAULT_TOOL_RESULT_MAX_CHARS`) is saved under the session
directory and replaced by:

```text
Tool output exceeded 50000 characters; the full output was saved to a file.
tool_name: <name>
tool_call_id: <id>
output_size_chars: <n>
output_size_bytes: <bytes>
output_path: <file>
next_step: Use Read with output_path to page through the saved output, or Grep to search it.

[preview: chars [0, 4096)]
<first 4,096 chars>

[elided: chars [4096, <n−1024>)]

[preview: chars [<n−1024>, <n>)]
<last 1,024 chars>
```

(variants for partial saves, media, and when saving fails). Per-line truncation adds `[Per-line truncation occurred;
…]`. Board: previews of ~5.8k chars; `Read` returned up to 499,756 chars in one case (paged reads below the cap each).

## 4. Errors before execution

| Case | Text (as an error result, so prefixed by the error status line) |
|---|---|
| Unknown tool | `Tool "<name>" not found` (or a describer's text for known-but-unavailable tools) |
| Invalid arguments (schema) | `Invalid args for tool "<name>": <validation message>` |
| Unparseable argument JSON | parsed as `{}` (logged), then usually the schema error above; the raw text still goes back in the assistant message |
| Denied by a guard / plan mode | the guard's text |

The board's `loops/` view: Kimi's refusals name the schema rule; `Bash` failures read
`<out>\nCommand failed with exit code: 127.`.
