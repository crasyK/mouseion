# Gemini CLI 0.71.1: side calls and other requests

What a headless Harbor run (`gemini --yolo --model=<alias> --prompt=…`, API-key auth, custom base URL) sends besides the
main loop. Established from source and checked offline where marked [captured].

## 1. To the model endpoint

| Request | Happens headless? | When | Model in the URL | Body |
|---|---|---|---|---|
| **LLM loop check** | **yes** | `turnStarted` from the 30th turn of the run's prompt (every tool round-trip counts; the prompt id stays the same for the whole headless run), then every 10 turns, interval re-set to 5–15 by the returned confidence | `gemini-3-flash-preview` (`loop-detection` alias), `:generateContent` | system `loop-detection-prompt-0.71.1.txt`; contents `<original_user_request>\n<task>\n</original_user_request>` + the last 20 history contents (trimmed) + the task prompt `Please analyze the conversation history …`; `generationConfig` temperature 0, topP 1, JSON mime type + schema; `maxAttempts: 2` [captured] |
| loop double check | only after a confidence ≥ 0.9 and if the model is "available" | right after the first check | `gemini-3-pro-preview` (`loop-detection-double-check`) | same contents |
| **Compression summary + probe** | rarely (`compaction.md`) | history ≥ 50% of the assumed 1,048,576-token window (or forced) and a split point exists | `gemini-3.1-pro-preview-customtools` (`chat-compression-default` resolved), `:generateContent` | system `compression-prompt-0.71.1.txt`; the history to compress + `Generate a new <state_snapshot> …`; then a second request with the summary as a model turn + `Critically evaluate the <state_snapshot> …` [captured] |
| `google_web_search` | when the model calls it | tool execution | `gemini-3-flash-preview` with `tools:[{googleSearch:{}}]` (`web-search` alias) | the query |
| `web_fetch` | when the model calls it | tool execution | `gemini-3-flash-preview` with `tools:[{urlContext:{}}]`; fallback: the CLI fetches the URL itself and summarises with `web-fetch-fallback` | prompt + URLs |
| `countTokens` | only for image/PDF parts in a request | before the turn | the run's model, `:countTokens` | the media parts |
| sub-agents (`invoke_agent`) | when the model calls it | tool execution | the agent's configured model | own system prompt and tools (not traced) |
| Next-speaker check | **no** (`model.skipNextSpeakerCheck` default `true`) | after a turn without calls | `gemini-3-flash-preview` | — |
| Model routing classifier | **no**: an explicit `--model` takes the override strategy (`OverrideStrategy`); only `auto` models go to the classifier (`flash-lite`) or the local Gemma router | — | — | — |
| LLM edit fixer / edit corrector | **no** (`tools.disableLLMCorrection` default `true`) | a failed `replace` | — | — |
| Shell output summariser | **no** (`summarizeToolOutput` unset) | — | — | — |
| Session summary | **no**: only `--list-sessions` and interactive resume | — | `flash-lite` | — |
| Auto-memory extraction | **no**: started only in ACP/interactive sessions (`startAutoMemoryIfEnabled`) | — | — | — |
| Fast acknowledgement, prompt completion | **no** (interactive UI) | — | — | — |
| Context-management pipeline (distillation, snapshots, rolling summaries, token calibration) | **no** (`experimental.contextManagement` off) | — | — | — |

**All the Gemini model names above reach the proxy as is.** Through KIT they fail (unknown model). The CLI swallows the
failures: the loop check returns "no loop" (`queryLoopDetectionModel` catches), the compression returns no summary, the
web tools return an `Error: …` result. The rebuild must still send these requests at the same points to be
wire-identical, and the recorder must log them (they are under `/v1beta/models/…`).

Retries of side requests: `baseLlmClient` uses `retryWithBackoff` (429/5xx, network); the loop check passes
`maxAttempts: 2`.

## 2. To other hosts (not through the proxy)

Seen in the offline capture (refused by the jail):

| Request | Process | Effect on the model's bytes |
|---|---|---|
| Clearcut telemetry `https://play.googleapis.com/log?format=json&hasfast=true` | the CLI (parent and relaunched child both resolved the host), batched during and at the end of the run | none; usage statistics on by default (`privacy.usageStatisticsEnabled`) |

Not seen headless: update checks, Code Assist experiments (only with Google login), MCP servers (none configured),
OAuth. Gemini CLI relaunches itself once as a child process with a larger heap (`GEMINI_CLI_NO_RELAUNCH` unset); the
child makes the model requests.

## 3. For the recording

- The main and side requests all go to `<base>/v1beta/models/<model>:<method>`: one prefix for the proxy, with the model
  name in the path, not in the body.
- Nothing happens after the final answer: the process exits once the last streamed reply has no calls (no title, no
  summary, no memory pass), so no post-exit wait is needed.
- A held or slow response is re-sent after 60 s without headers (§8 of `request-assembly.md`): the recorder will see
  duplicates if the proxy delays headers.
