# pi 0.83.0 (little-coder 1.20.0) against Mouseion's pi 1.5.2 rebuild

little-coder pins `@earendil-works/pi-coding-agent` 0.83.0 (pi-ai and pi-agent-core 0.83). Mouseion's pi entry
(`harnesses/pi/1.5.2/`) is a later pi. What the little-coder copy could not take over from it, as seen on the wire and
in the 0.83 sources (`pi-ai/dist/api/openai-completions.js`, `utils/estimate.js`, `utils/validation.js`,
`pi-agent-core/dist/agent-loop.js`):

| | pi 1.5.2 (Mouseion's rebuild) | pi 0.83.0 (little-coder) |
|---|---|---|
| System message role for this provider | `system` (custom host, `supportsDeveloperRole` false) | `developer` (`models.json` says `reasoning: true`) |
| System prompt from `--system-prompt` | pi's own prompt assembly | the file plus `"\nCurrent working directory: <cwd>"` only |
| Tool entries | no `strict` | `strict: false` on each function |
| `reasoning_effort` | from the thinking level | the same (`medium`, pi's default here) |
| Extra body keys | — | `temperature` (benchmark-profiles) |
| Estimate for the clamp | tools at chars/3.5; usage only after the latest compaction | messages chars/4; with no usage yet also system prompt and tools JSON at chars/4; aborted replies counted |
| Malformed argument text | stored as `{}` with a parse error | parsed by `parseStreamingJson` (repairs, partial objects) |
| Argument check | schema check | `coerceWithJsonSchema` first (numeric strings, nulls, booleans), then the check; the model's text is sent back |
| `reasoning_details` | — (no-op `finishAssistant` since 6ce2c56) | only `reasoning.encrypted` details tied to a call id, sent after `tool_calls` |
| Cut-off replies | — | calls of a `length` reply are answered "was not executed …" without running |
| Extension hooks | — | `before_agent_start` custom messages, steer and follow-up queues (one at a time), `beforeToolCall` blocks with bare text |

The copy's wire (`harnesses/little-coder/1.20.0/wire.ts`) is written for 0.83 and imports only the stream parser
(`parseStream`, `sseData`) and pi's JSON repair from `harnesses/minimax-code/0.7.10/wire.ts`, which ports the same
pi-ai code.
