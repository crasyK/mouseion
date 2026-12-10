# Kilo CLI 7.8.32: tool results and errors

From the offline captures (`Fks1`, `Fks3-quirks`, OpenCode 1.18.26's `os3-quirks`) and source (`packages/opencode/src/
tool/*.ts`, `kilocode/tool/*.ts`, `session/llm.ts`, `session/processor.ts`). Kilo keeps OpenCode **1.x**'s tools and
their texts (`filePath`, `oldString`, `bash`, `todowrite`, …) and adds its own; none of 2.2.7's tool rewrites (`shell`,
`path`, Code Mode, JSON failure envelopes) apply. Not every tool was exercised: the table marks what was captured.

## The tools (23, as sent, sorted by name)

| Tool | Origin | Notes |
|---|---|---|
| `bash` | 1.x (`tool/shell.ts`, Kilo edits) | `command`, `timeout` (ms), `workdir`, `description`; output tail-truncated |
| `read` | 1.x (`tool/read.ts`) | `filePath`, `offset`, `limit`; directories listed |
| `write`, `edit` | 1.x | `filePath`, `content` / `oldString`, `newString`, `replaceAll` |
| `glob`, `grep` | 1.x (ripgrep) | Kilo: absolute glob patterns, regex flag notes |
| `task` | 1.x + Kilo (`kilocode/tool/task.ts`) | subagents (`general`, `explore`, …), background tasks, board participants |
| `todowrite`, `webfetch`, `skill` | 1.x | `websearch` is not offered with this config |
| `background_process` | Kilo | long-running processes |
| `board_post`, `board_read` | Kilo | a shared board between the main agent and its task children |
| `cron_create`, `cron_delete`, `cron_list`, `schedule_wakeup`, `cancel_wakeup` | Kilo | scheduled prompts and wake-ups |
| `goal`, `goal_report` | Kilo | goal-driven runs (`kilocode/session/goal`) |
| `kilo_local_recall` | Kilo (`kilocode/tool/memory-recall.ts`) | searches this machine's earlier Kilo transcripts (`memory.md`) |
| `link_pr` | Kilo | links a PR to the session |
| `agent_manager_models` | Kilo | lists models for Agent Manager worktrees |

Left out under `kilo run`: `question`, `suggest`, `plan_enter`, `plan_exit` (denied by `run`'s headless rules),
`kilo_memory_save`/`kilo_memory_recall` (Kilo Memory off), MCP tools (none); `lsp`, `apply_patch` and `websearch`
are not offered for this model and config (from source, conditions not traced in detail). The tool list is 51 KB of the 65 KB first request (compact JSON).

## Results (captured unless marked "source")

| Case | Text sent back |
|---|---|
| `bash` with output | the output as is (`3 notes.txt\n`, trailing newline kept) |
| `bash` with no output (also on a non-zero exit) | `(no output)`; **the exit code is not in the text** (only in metadata; = 1.x; 2.2.7 writes `Exit code: N`) |
| `bash` timeout (source) | output + `\n\n<shell_metadata>\nshell tool terminated command after exceeding timeout <ms> ms. If this command is expected to take longer and is not waiting for interactive input, retry with a larger timeout value in milliseconds.\n</shell_metadata>` (1.x: `<bash_metadata>` with another text) |
| `bash` long output (source) | the **last** 2,000 lines / 50 KB (`Truncate` `tail`), prefixed `...output truncated...\n\nFull output saved to: <file>\n\n` |
| `read` | `<path>{abs}</path>\n<type>file</type>\n<content>\n1: alpha\n2: beta é\n…\n\n(End of file - total N lines)\n</content>`; default 2,000 lines, lines cut at 2,000 chars with `... (line truncated to 2000 chars)`, 50 KB cap |
| `read` of a missing file | `File not found: <abs path>` (plain text; 1.x the same; 2.2.7 adds suggestions) |
| `glob` | absolute paths, one per line; `No files found`; over the limit `(Results are truncated: showing first N results. …)` |
| `write` | `Wrote file successfully.` |
| `glob`/`grep` without `rg` | `ripgrep execution failed: StatusCode: non 2xx status code (404 GET https://github.com/BurntSushi/ripgrep/releases/download/15.1.0/ripgrep-15.1.0-x86_64-unknown-linux-musl.tar.gz)` (the driver's 404; in a container Kilo downloads ripgrep on first use, `side-calls.md`) |

## Failures before a tool runs

| Case | Sent-back call | Result text |
|---|---|---|
| unparseable arguments (`{"command": "ls", "description": `) | name kept, arguments `{"value":"<raw text>"}` | `Invalid input for tool bash: JSON parsing failed: Text: <raw>.\nError message: JSON Parse error: Unexpected EOF` (the AI SDK's `InvalidToolInputError` message) |
| empty arguments | `{}` | `The read tool was called with invalid arguments: ["filePath"]: is missing and is required.\nPlease rewrite the input so it satisfies the expected schema.` |
| wrong type (`"offset": "2"`) | as sent | `The read tool was called with invalid arguments: ["offset"]: Expected number \| undefined, got "2".\nPlease rewrite …` (**no repair**; 2.2.7 coerces) |
| arguments not an object (`[1, 2]`) | `{"value":[1,2]}` | `The bash tool was called with invalid arguments: input: Expected object, got [1,2].\nPlease rewrite …` |
| unknown tool (`shell`) | name kept | `Model tried to call unavailable tool 'shell'. Available tools: <all 23, comma-separated>.` (AI SDK `NoSuchToolError`) |
| a name differing only in case (`Read`) | repaired to `read` and sent back so (source, `experimental_repairToolCall`) | the tool's result |

OpenCode 1.18.26 for the same cases (scenario `os3-quirks`): unparseable arguments and unknown tools become a call of
the hidden **`invalid`** tool, `{"tool":"bash","error":"…"}`, answered `The arguments provided to the tool are
invalid: <message>`; schema texts read `SchemaError(Missing key\n  at ["filePath"])`. Kilo removed the `invalid`
rewrite ("surface the original tool-name error", `session/llm.ts:427`) and formats schema issues itself.

## Permission answers

`kilo run --auto` approves everything not explicitly denied; `question`, `suggest`, `plan_enter`, `plan_exit` are
denied (and so not offered). External-directory reads (outside the worktree) are asked and auto-approved. A denial
is not expected with `--auto` (not exercised).

## Board and memory notices

After board activity, results may get a fixed notice appended (`BoardNotice.output`); none in a single-agent run.
A pruned result reads `[Old tool result content cleared]` (`compaction.md`).
