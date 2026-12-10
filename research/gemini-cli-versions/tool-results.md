# Gemini CLI 0.71.1: tool results

Source: tag `v0.71.1`, `packages/core/src/utils/generateContentResponseUtilities.ts` (`convertToFunctionResponse`),
`scheduler/tool-executor.ts`, `scheduler/scheduler.ts`, `tools/*.ts`, `utils/fileUtils.ts`, `utils/textUtils.ts`,
`context/toolOutputMaskingService.ts`, `context/chatCompressionService.ts`. From source; the envelope was checked in the
captured request 2.

## 1. Envelope

Each tool's `llmContent` becomes one `functionResponse` part (plus sibling parts for media):

```json
{"functionResponse":{"id":"<call id>","name":"<tool>","response":{"output":"<text>"}}}
```

- Text `llmContent` → `{"output": text}`; parts → text parts joined with `\n` into `output`; images → `inlineData`
  siblings (or nested `parts` for models with multimodal function responses); audio/video from `read_file` →
  `Binary content (<mime>) read successfully. Content will be injected for analysis in the next sequence.` and a
  binary-injection turn.
- **Errors** (validation failure, tool exception, unknown tool, policy denial): `{"error": "<message>"}` instead of
  `output` (`createErrorResponse`). A cancelled call keeps its partial output and gains `"error"`.
- All results of one model turn go in one user content, in request order. Only the calls of the turn are answered;
  a model turn with no calls ends the run (headless).

## 2. Per tool (model-facing texts)

| Tool | Success `output` | Notes |
|---|---|---|
| `run_shell_command` | `<untrusted_context>\nOutput: <stdout+stderr or (empty)>[\nError: <spawn error>][\nExit Code: <n>][\nSignal: <s>][\nBackground PIDs: …][\nProcess Group PGID: <pid>]\n</untrusted_context>` | exit code only when non-zero; `</untrusted_context>` inside the output escaped to `&lt;/untrusted_context&gt;`; commands that fetch remote content (`curl`, `wget`, …) get `<untrusted_context source="…">`. Timeout: `Command was automatically cancelled because it exceeded the timeout of <m> minutes without output.` + ` Below is the output before it was cancelled:\n…` / ` There was no output before it was cancelled.`; background: `Command moved to background (PID: <pid>). Output hidden. Press Ctrl+B to view.` |
| `read_file` | the file text; truncated: `\nIMPORTANT: The file content has been truncated.\nStatus: Showing lines <a>-<b> of <n> total lines.\nAction: To read more of the file, you can use the 'start_line' and 'end_line' parameters …\n\n--- FILE CONTENT (truncated) ---\n<text>` | JIT context from subdirectory `GEMINI.md` files appended (`appendJitContext`) |
| `write_file` | `Successfully created and wrote to new file: <path>.` / `Successfully overwrote file: <path>.` (+ more sentences joined with spaces) | JIT context appended |
| `replace` | `Successfully modified file: <path> (<n> replacements).` | ambiguity / not found errors as `error`; the LLM edit fixer is **off** by default (`disableLLMCorrection: true`) |
| `glob` | `Found <n> file(s) matching "<pattern>" …` + paths; none: `No files found matching pattern "<p>"…` | |
| `grep_search` | matches grouped by file; errors `Path is not a directory: …`, `Path does not exist: …` | the JS `GrepTool` here (no `rg`); with `rg` on a trusted path `RipGrepTool` (other parameters) |
| `list_directory` | listing; empty: `Directory <path> is empty.` | |
| `update_topic` | new topic: `Current topic: "<title>"\nTopic summary: <summary>` (+ `\n\nStrategic Intent: <intent>`); same topic: `Strategic Intent: <intent>` | sets the topic state |
| `list_background_processes`, `read_background_output` | process list / log text; `No background processes found.`, `Log is empty.` | |
| `activate_skill` | `<activated_skill name="<skill>">…<instructions>…</instructions><available_resources>…` | exempt from masking |
| `enter_plan_mode` | `Switching to Plan mode.` | changes the approval mode → the system instruction is rebuilt |
| `web_fetch`, `google_web_search` | the model-made summary wrapped in `<untrusted_context>`; search: `Web search results for "<q>":\n\n…` | both call a **side request** to a Gemini model (`side-calls.md`); errors `Error: <message>` |
| `invoke_agent` | the sub-agent's final report | a sub-agent loop with its own requests (not traced) |

## 3. Caps and truncation (before the result enters the history)

- **Shell output** above `min(40,000, 4 × (1,048,576 − last prompt tokens))` characters is saved to
  `~/.gemini/tmp/<slug>/tool-outputs/session-<id>/run_shell_command_<callId>.txt` and replaced by
  `Output too large. Showing first <8,000> and last <32,000> characters. For full output see: <file>\n<head>\n\n... [<n>
  characters omitted] ...\n\n<tail>` (counts with thousands separators); the session id in the path is the prompt id.
- Any stored result above 64 KB (`MAX_STORED_TOOL_OUTPUT_BYTES`) is cut again (`truncateFunctionResponsePart`).
- MCP text results get the same treatment; other tools rely on their own limits (`read_file` paging).

## 4. Rewrites of older results (history, per request)

Run before every turn (`client.tryMaskToolOutputs`), on the stored history:

1. **Masking** (`ToolOutputMaskingService`, always on): scanning backwards from the turn before the newest, the newest
   50,000 estimated tool tokens are protected; if the older tool outputs total more than 30,000 estimated tokens, each
   (except `activate_skill`, `ask_user`, plan-mode tools) is saved to `~/.gemini/tmp/<slug>/tool-outputs/…/<tool>_<callId>_<random>.txt`
   and replaced by `{"output": "<tool_output_masked …>…preview…"}` (shell: section-aware preview; others: first and last
   250 characters around `\n... [TRUNCATED] ...\n`), only if that saves tokens. **The file name has a `Math.random()`
   suffix**, so a rebuild must take masked texts from the recording. Remote flags can change the thresholds (not with an
   API key).
2. **Collapsing** (`collapseOlderFunctionResponses`): when the history's text and payload bytes reach 256 KB, every
   function response older than the newest 3 tool turns is cut to its first 2,048 bytes (grapheme-safe) +
   `\n... [Tool output collapsed from previous turn: <n> bytes omitted to conserve memory] ...`, except retrieval tools
   (`read_file`, `grep`, `glob`, … and names ending in `read_file(s)`) within a 64 KB budget; old inline images become
   `[Binary content omitted from previous turn to conserve memory]`.

Both change earlier request bytes (the history is not append-only once they fire): with Terminal-Bench outputs the
masking threshold (~80k estimated tool tokens) is reachable in long runs; collapsing at 256 KB more so.
