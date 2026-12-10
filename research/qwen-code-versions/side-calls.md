# Qwen Code 0.25.2: side calls and other requests

Source: tag `v0.25.2` and the offline captures (`drivers/`); what a headless Harbor run (`--prompt`, `--yolo`,
OpenAI auth, no settings besides the effort) sends besides the main loop.

## 1. To the model endpoint

| Request | When | Body | Seen on the board |
|---|---|---|---|
| **Memory extraction session** (`memory.md`) | after the final answer of every user query, when managed auto-memory is on (default) and the run's history has new content; the headless CLI **waits** for it before exiting (`nonInteractiveCli.ts:3257`); **skipped** when the main agent's latest turn wrote a memory file itself (`memory/manager.ts scheduleExtract`; phase 2) | a forked agent: own system prompt, the main history without reasoning and reminders, a task prompt, 5 tools; up to 5 turns, 2 min (`memory-extraction-*.txt`) | the "post-answer session" in 50% of trials, ~4 calls, ~17k tokens in; our rebuild of its first request = the meter's 45,095 bytes |
| **Compaction summary** (`compaction.md`) | when the prompt passes the auto threshold (167,000 with the assumed 200k window), or after a context-overflow error | cache-sharing form (main system + tools, `max_tokens` 20,000) or cold form (summary system prompt, no tools) | 3.3% of trials, "in-thread, max 20,000" |
| **Subagents** (`agent` via `tool_call`) | when the model delegates | a fresh thread per agent; ignores `samplingParams.reasoning_effort` per the board's adapter note | 3% of trials |
| **Memory recall selector** | before a turn, only when memory files exist (never in a fresh trial) | `runSideQuery` picking relevant memory docs (`memory/relevanceSelector.ts`) | none (memory empty per trial) |
| Next-speaker check | after a text-only turn, **only if** `model.skipNextSpeakerCheck: false` (default true) | JSON side query | none |
| Dream (memory consolidation) | ≥24 h and ≥5 sessions since the last one | forked agent | none in a single trial |
| Web fetch summary | `web_fetch` (deferred) processes pages with the model | side query | rare |

The board also saw small side requests (~2.5k tokens in, `max_tokens` 393,216) in 2.8% of trials, correlated with
malformed `tool_call` names: possibly a repair or classifier query; **not identified** in source.

Nothing is sent at start: no `/models` listing, no probe, no title (`chatRecordingService`'s auto-title is an
interactive feature).

## 2. To other hosts (not through the proxy)

Seen in the offline capture (all blocked there):

| Request | Process | Effect on the model's bytes |
|---|---|---|
| `GET https://models.dev/api.json` (global `fetch`) | the CLI, at start; a background refresh of the model catalog cached for a day in `~/.qwen/model-registry.json` | **none for this model**: `kit.glm-5.3-flash` is not a models.dev id; the bundled snapshot (2026-10-03) and the refresh both miss it, so window 200,000 and output 32,000 stay. A model id that matches (e.g. `glm-5.3-flash`) would get 1,000,000 / 131,072 → ceiling 64,000 and image input. Set `QWEN_CODE_MODELS_DEV=off` to pin it. |
| Aliyun RUM telemetry `gb4w8c3ygj-default-sea.rum.aliyuncs.com` (HTTPS, node `https`) | the CLI, at start and during the run (usage statistics, on by default) | none |

## 3. For the recording

- Every model request goes to `<base>/chat/completions`; nothing else hits the proxy. The extraction session's
  requests come **after the last main reply but before the process exits**, so Harbor's command (and the recording)
  include them without a post-exit wait.
- Request ordering: the extraction starts after the final answer is printed; its requests can still be running when
  the answer is visible in `qwen-code.txt`.
- The models.dev and telemetry calls leave the container directly; the proxy never sees them.
