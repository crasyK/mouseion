# fx 0.0.16: tool results

From the board trial's session resumed through the 0.0.16 binary (message shapes and byte counts, 8 of 8 requests),
the board aggregates (`research/board-trajectories/context/`, `loops/`) and source at tag `v0.0.16`
(`src/core/tooling/`, `src/builtins/tools.zig`). No tool ran offline.

## 1. Envelope

`{"role":"tool","content":"<text>","tool_call_id":"<id>"}`; one message per call in call order (fx asks for parallel
calls rarely: 0% of steps on the board). The content is the tool's model-facing text, stored in the session as a blob
(`artifact_ref`, `blobs/<sha256>`) when large.

## 2. Per tool

| Tool | Model-facing text |
|---|---|
| `shell` (`action: run`) | a JSON object, keys in this order: `session_id, state, backend, persistence, output_truncated, output_incomplete, output_terminal_safe, full_output_handle, exit_code, signal, termination_indeterminate, duration_ms, accepted_bytes, error, retry_guidance, output_delta`; e.g. `"state":"completed"`, `"backend":"captured"`, `"persistence":"process"`, **`duration_ms` measured**, `full_output_handle` a handle for `read_tool_result`, the output in `output_delta`. Board: output cut at **16,384 chars** with `"output_truncated":true`; a nonzero exit marks the result `failure` |
| `write_file` | `wrote <name> (<n> bytes)` |
| `edit_file` | `edited <name> (<n> bytes)` |
| `read_file` | numbered lines; trailer like `… [showing N of N lines; use start_line… to read more.]` (board: 400-line windows most often) |
| `read_tool_result` | slices of a stored result by handle (byte ranges, search) |
| `web_fetch` | fetched text, uncapped on the board (up to 1.7 M chars once) |
| `subagent` | the child's final text and ids (`side-calls.md`) |

## 3. Errors

| Case | Text | Basis |
|---|---|---|
| Unknown tool | `Unsupported tool: <name>` | board (1,495 calls, mostly `bash`), source `tool_runtime.zig` |
| Arguments not JSON | a failure JSON from `toolExecutionFailureJson`: tool name, "Tool arguments were not valid JSON.", suggestion "Reissue the tool call with complete valid JSON arguments matching the tool schema.", details `failure`, `received_bytes`, `error_offset`; the call itself is resent with `{}` | source `tool_result_errors.zig` |
| Permission denied | not in `--yolo` | — |

## 4. Additions inside results

- `<scoped-rules from="…" scope="…">` with a folder's AGENTS.md text, appended to the step's last tool result when a
  tool first reaches that folder (none below `/root` in Terminal-Bench).
- `<fx-context-update>` when runtime context changed (`prompt-assembly.md` §2).
- fx escapes its own tags in tool output (`&lt;` for `<` where a file contains the tag).

## 5. For the rebuild

Replay must take `duration_ms` and `full_output_handle` from the recording (both differ per run). The envelope's key
order and booleans are fixed; build it as a dict in this order and dump per `request-assembly.md` §6.
