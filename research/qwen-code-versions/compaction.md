# Qwen Code 0.25.2: compaction

Source: tag `v0.25.2`, `services/chatCompressionService.ts`, `services/postCompactAttachments.ts`,
`services/microcompaction/microcompact.ts`, `core/llm-chat.ts` (`tryCompress`), `core/tokenLimits.ts`. Both request
forms were rebuilt offline by calling the chat's own `tryCompress(force)` on an injected history
(`drivers/qwen-hook-compact.mjs`); their texts are in `compaction-prompt-0.25.2.txt` (cold system prompt) and
`compaction-request-text-shared-0.25.2.txt` (cache-sharing user message).

## 1. Trigger

`computeThresholds(window, pct = 0.85)`: `auto = min(0.85 × window, window − 20,000 − 13,000)`; `hard =
max(window − 20,000 − 3,000, auto + 3,000)`. Before each send the chat compares the effective prompt (last
provider-reported prompt tokens + estimated additions) with `auto`.

| Window | auto | hard |
|---|---|---|
| 200,000 (assumed for `kit.glm-5.3-flash`, the board's trials) | **167,000** | 177,000 |
| 262,144 | 222,823 | 239,144 |
| 1,000,000 | 850,000 | 977,000 |

Also: a provider "context length exceeded" error triggers a reactive compaction (`observedServerCeiling`), a 413
payload error a slimmed one. `MAX_CONSECUTIVE_FAILURES = 3` stops retrying.

## 2. The summary request

Two forms; the first is used when the provider supports cache sharing and a provider-reported token count exists (true
for this route after the first reply), the second as fallback or when the shared request would not fit:

| | Cache-sharing ("in-thread") | Cold side query |
|---|---|---|
| system | the main system prompt | `compaction-prompt-0.25.2.txt` (3,582 chars: "You are the component that summarizes a conversation when its context window is about to overflow. …", `<analysis>` then `<state_snapshot>` XML) |
| messages | the full curated history as in the main loop (reasoning kept), then a user message: `<compaction prompt>\n\nDo not call tools; tool execution is disabled for this request. First, reason in your <analysis> block. Then, produce the <state_snapshot> XML.` | the slimmed history (images/documents replaced by placeholders, long texts cut), then a user message `First, reason in your <analysis> block. Then, produce the <state_snapshot> XML.` |
| `tools` | the main tools (cache key) | none |
| `reasoning_effort` | as configured | **absent** (thinking disabled) |
| `max_tokens` | 20,000 | `min(20,000, room left − 1,024)` |
| streamed, retries | yes, 1 attempt | yes, 1 attempt |

The board's 3.3% compactions are this request "in-thread with max 20,000 against 32,000". If the shared reply has a
tool call or no `<state_snapshot>`, the cold form runs next.

## 3. History afterwards

`composePostCompactHistory`: the **whole** history is replaced (no kept tail):

1. `user`: the summary with its `<analysis>` block stripped, then `\n\nResume the prior task using the summary above.
   Continue from the last in-flight step; do not acknowledge the summary, do not re-introduce, do not greet the user
   again.`
2. `model`: `Got it. Thanks for the additional context!`
3. `user` (only if any): state reminders (plan mode, running subagents), then up to **5 recently read files**
   re-read from disk (≤5,000 tokens each, 50,000 total) and up to 3 recent images.
4. a trailing `model` function call if one was pending (its response follows).

**Corrected 2026-11-26 (phase 2, scenarios s2/s6 of `harnesses/qwen-code/0.25.2/checks`):** nothing is rebuilt in front;
the history after a compaction starts with the summary. Without a restored file, the ack and the in-flight calls are
one model turn (`Got it. …` + the calls, the turn's own text and reasoning dropped); with files: ack, files (one part
each: `Recently accessed file (full current content embedded):\n\n## <path>\n\n```\n<content>\n```), then the in-flight
turn as it was. The memory catalog is absent from the summary request and back on the next request. The token count
afterwards is an estimate (the reported remainder kept, the visible history's chars/4 replaced), so the next
`max_tokens` gets the +20,000 pad and can drop to the 4,000 floor (s2) or, e.g., 5,609 (s6). The board measured
restarts at 18–24k tokens.

## 4. Other shortening

- **Idle micro-compaction:** old tool results are cleared after 60 minutes idle (`tool-results.md` §3).
- **Thought stripping** (`stripThoughtsFromHistory`) and `compressFast` (micro-compaction forced + thoughts
  stripped) exist for model switches and the hard tier; not on the normal path.

## 5. Not verified

The post-compaction request bytes (needs a model reply), the reactive path's texts, and which form KIT's endpoint
gets in practice (`supportsCompressionCacheSharing` for this route returned true offline).
