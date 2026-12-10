# Codex 0.162.1: tool results and error texts

Source paths relative to `codex-rs/`. Results go back as `function_call_output` items whose `output` is a plain
string (one text part) or an array of content items (images). Nothing is wrapped in JSON.

## 1. The tools (fallback metadata, Harbor's flags)

`exec_command`, `write_stdin` (unified exec, `--enable unified_exec`; also the fallback's `shell_type`),
`request_user_input`, `view_image`, `multi_agent_v1.{close_agent, resume_agent, send_input, spawn_agent, wait_agent}`
(namespace; off on the board), `get_goal`, `create_goal`, `update_goal`, hosted `web_search` (off on the board).
No `apply_patch` (the fallback's `apply_patch_tool_type` is `None`; the board's hidden variant set it to `freeform`),
no `update_plan`, no `shell`.

## 2. `exec_command` and `write_stdin`

Result text (`core/src/tools/context.rs`, `ExecCommandToolOutput::response_text`): a header, a newline, the output.

```text
Chunk ID: <6 random hex digits>
Wall time: <seconds, 4 decimals> seconds
Process exited with code <n>            ← only when the process ended within the yield time
Process running with session ID <id>    ← only when it is still running (poll it with write_stdin)
Original token count: <n>               ← only when known (output was truncated)
Output:
<output>
```

- `Chunk ID` is random per result (`unified_exec/mod.rs` `generate_chunk_id`): a host value for replay.
- `yield_time_ms`: default 10,000 for `exec_command`, clamped to 250–30,000 ms (`clamp_yield_time`); `write_stdin`
  250 ms for non-empty writes, empty polls 5,000–300,000 ms. A command still running after the yield returns
  "Process running with session ID …" (the board's 30 s peak in tool gaps); a 300 s background-terminal timeout
  (`DEFAULT_MAX_BACKGROUND_TERMINAL_TIMEOUT_MS`, semantics not traced) and at most 64 processes.
- Commands run through the user's shell as a login shell by default (`login: true`) in a PTY when `tty: true`,
  else pipes; the shell snapshot taken at start re-creates the login environment.

**Truncation.** Policy = the smaller of the model's request (`max_output_tokens`, default 10,000 tokens ≈ 40,000
bytes at 4 bytes per token) and the model's `truncation_policy` (fallback: **10,000 bytes**). The whole response
text then gets a budget of 1.2 × the policy (`with_serialization_allowance`) minus the header; the output policy
shrinks until it fits. Cutting keeps the first and last halves of the byte budget on character boundaries
(`utils/string/src/truncate.rs`: `split_budget`, `truncate_middle_chars`) and puts a marker in between:

- byte policy: `…<n> chars truncated…` (n = removed characters);
- token policy: `…<n> tokens truncated…` (n = removed bytes / 4, rounded up).

A truncated output is preceded by `Warning: truncated output (original token count: <n>)` and, for plain text,
`Total output lines: <n>` and an empty line (`utils/output-truncation` `formatted_truncate_text`); when the PTY
buffer already dropped bytes (1 MiB cap, `UNIFIED_EXEC_OUTPUT_MAX_BYTES`) a `... <n> bytes omitted ...` line is
added. The board saw results of about 10,207 characters with the warning at the top and the middle marker in 4.4% of
results.

**History truncation.** Every item recorded into history is truncated again with the model's policy
(`ContextManager::record_items` with `truncation_policy`), which the response budget above is sized to survive.

## 3. Other tools (source)

- `view_image`: reads a file and returns an `input_image` content item (data URL); on a text-only model (input
  modalities without `image`) the text `view_image is not allowed because you do not support image inputs`. Errors:
  ``unable to locate image at `<path>`: <err>``, ``image path `<path>` is not a file``,
  ``unable to read image at `<path>`: <err>``.
- `request_user_input`: in `codex exec` (Default mode) `request_user_input is unavailable in Default mode`.
- goals: JSON describing the goal (status, budgets, usage); `create_goal` fails if an unfinished goal exists.
- `multi_agent_v1`: spawns sub-agent threads (their own requests on the same endpoint); off on the board.

## 4. Error texts

| Case | Text sent as the call's output | Where |
|---|---|---|
| Unknown tool name | `unsupported call: <name>` (custom tool: `unsupported custom tool call: <name>`) | `core/src/tools/registry.rs` |
| Arguments not valid JSON, missing or mistyped field | `failed to parse function arguments: <serde_json error>`, e.g. `missing field \`cmd\` at line 1 column 2`, `expected value at line 1 column 1`, `invalid type: integer \`1\`, expected a string at line 1 column 9` | `core/src/tools/handlers/mod.rs` `parse_arguments` |
| `justification` without `sandbox_permissions` | ``\`justification\` requires an explicit \`sandbox_permissions\`; use \`sandbox_permissions: "require_escalated"\` for unsandboxed execution, or omit \`justification\`.`` | same |
| `require_escalated` under approval `never` | `approval policy is Never; reject command — you cannot ask for escalated permissions if the approval policy is Never` | `unified_exec/exec_command.rs` |
| `tty: true` when disabled | `TTY execution is disabled by config; omit \`tty\` or set it to false.` | same |
| `write_stdin` to an unknown session | `Unknown process id <id>` | `core/src/unified_exec/errors.rs` |
| Process could not start | `Failed to create unified exec process: <message>` | same |

There is no JSON Schema validation: the schema is only shown to the model; each handler deserializes the arguments
into its own struct with serde, so serde's error wording is the check. Unknown extra fields are ignored where the
struct allows them. A Rust runner using `serde_json` reproduces these messages exactly; Python or TypeScript would
have to imitate them.
