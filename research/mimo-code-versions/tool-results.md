# MiMo Code 0.1.17: tool results and errors

From the offline captures (`Fms1`, `Fms3-quirks`, `Fms7-repair`; OpenCode 1.14.19's `os3-quirks`) and source
(`packages/cli/src/tool/*.ts`). MiMo replaced OpenCode's tool set with a Claude-Code-like one (snake_case parameters,
`file_path`/`old_string`/`new_string`, `notebook_edit`, `actor`, `memory`, `history`, `cron`, MCP tools behind a
search tool). Not every tool was exercised.

## The tools (17, as sent, MiMo's registry order)

| Tool | Parameters (required in bold) | Notes |
|---|---|---|
| `bash` | **`command`**, **`description`**, `timeout`, `max_output_tokens`, `workdir`, `interactive` | output budget in tokens (default 30,000 ≈ 120 KB); interactive commands via a PTY |
| `read` | **`file_path`**, `offset`, `limit` | 2,000 lines, 2,000 chars per line, 50 KB |
| `glob`, `grep` | **`pattern`**, `path` (+ `include`) | ripgrep |
| `edit` | **`file_path`**, **`old_string`**, **`new_string`**, `replace_all` | |
| `write` | **`content`**, **`file_path`** | |
| `notebook_edit` | **`notebook_path`**, `cell_id`, `new_source`, `cell_type`, `edit_mode` | Jupyter |
| `actor` | **`operation`** | sub-agents (spawn/run/list/models, vision models) |
| `webfetch` | **`url`**, **`format`**, `timeout` | |
| `mcp_tool_search`, `mcp_tool_use` | **`query`** / **`name`**, `arguments` | MCP tools are found and called through these two (none configured) |
| `skill_search`, `skill` | **`query`** / **`name`** | the 21 built-in skills (`prompt-assembly.md`) |
| `memory` | **`operation`**, **`query`**, `scope`, `scope_id`, `type`, `limit` | the memory store (`memory.md`) |
| `history` | **`operation`**, `query`, `session_id`, `tool_name`, time and paging fields, `part_id`, `attachment` | searches stored sessions (SQLite), recovers elided results |
| `task` | **`operation`** | task tree (create/start/progress/done/…), also used by the checkpoint writer |
| `cron` | **`operation`** | scheduled prompts |

Not offered under `run --dangerously-skip-permissions`: `question`, `plan_exit` (the checkpoint writer's request
lists them: 19 tools, `side-calls.md`). OpenCode 1.14.19 offered 10 (`bash, read, glob, grep, edit, write, task,
webfetch, todowrite, skill`). The tool list is 68 KB of the 105 KB first request (compact JSON).

## Results (captured unless marked "source")

| Case | Text sent back |
|---|---|
| `bash` with output | the output (`3 notes.txt\n`) |
| `bash` without output | `(no output)`; the exit code is not in the text (source; = 1.x) |
| `bash` long output (source) | `Warning: truncated output (original token count: N)\n\n<head>\n…M tokens truncated…\n<tail>` within `max_output_tokens × 4` bytes, full output saved to a file (1.x and Kilo keep only the tail) |
| `bash` timeout/abort (source) | `\n\n<bash_metadata>\n…\n</bash_metadata>` appended |
| `read` | `<path>{abs}</path>\n<type>file</type>\n<content>\n1: alpha\n2: beta é\n3: gamma 🙂\n\n(End of file - total 3 lines)\n</content>` (= 1.x) |
| `read` with `"offset": "2"` | accepted as a string: `<content>\n02: two\n…` (the line label is the string `"2"` concatenated with `0`; = 1.14.19) |
| `glob` | absolute paths, one per line |
| `write` | `Wrote file successfully.` |

## Failures before a tool runs

| Case | Sent-back call | Result text |
|---|---|---|
| unparseable arguments | rewritten: name **`invalid`**, arguments `{"tool":"bash","error":"Invalid input for tool bash: JSON parsing failed: Text: …\nError message: JSON Parse error: Unexpected EOF"}` | `The tool call is invalid: Invalid input for tool bash: …` |
| unknown tool (`shell`, also `Read`) | rewritten to `invalid`, `{"tool":"shell","error":"Model tried to call unavailable tool 'shell'. Available tools: bash, read, …, mcp_tool_use."}` | `The tool call is invalid: Model tried to call unavailable tool 'shell'. Available tools: …` |
| empty arguments | `{}` | `Invalid arguments for the read tool:\n✖ Invalid input: expected string, received undefined\n  → at file_path` (zod's `prettifyError`) |
| a camelCase key (`filePath`) | as sent | the same missing-`file_path` text (no key repair reached, `request-assembly.md`) |
| arguments not an object (`[1, 2]`) | — | **no result: the session ends** with `{"type":"error","error":{"name":"UnknownError","data":{"message":"[ { \"expected\": \"record\", … \"path\": [\"part\",\"state\",\"input\"] … } ]"}}}` on stdout; later calls of that reply are aborted (`Tool execution aborted`) |

OpenCode 1.14.19 for comparison: the same `invalid` rewrite answered `The arguments provided to the tool are invalid:
…`; schema errors as zod's raw JSON issue list (`The read tool was called with invalid arguments: [\n  {\n
"expected": "string", …`); `[1,2]` sent back raw and answered with a schema error.

## Other injected text (source)

- **Fail cascade:** after a tool failure the rest of a parallel batch is cancelled unless
  `MIMOCODE_DISABLE_FAIL_CASCADE` (the `Tool execution aborted` results).
- **Deletions:** `bash` routes `rm`, `git reset --hard`, `git clean -f`, `push --force`, … through an extra
  `bash_delete` permission unless `MIMOCODE_AUTO_APPROVE_DELETE`; under Harbor's `--dangerously-skip-permissions`
  it is approved (captured, `Fms8-delete`: `rm a.txt` ran and answered `(no output)`).
- **Elision:** in a rebuilt context long user messages are cut with `[…elided N tokens; messageID=…; use the history
  tool with operation=around then get part_id to recover full content]` (`compaction.md`).
- **Git conflict hint** after a command leaves a merge in progress (`bash.ts`).
