# Kimi Code 2.2.0: compaction

Source: tag `@moonshot-ai/kimi-code@2.2.0`, `packages/agent-core-v2/src/agent/fullCompaction/{strategy,fullCompactionService,compactionInstruction}.ts`,
`compaction-instruction.md`, `context-recovery-footer.md`, `agent/contextMemory/{compactionHandoff.ts,compaction-summary-prefix.md}`.
The three texts are copied verbatim here (`compaction-instruction-2.2.0.md`, `compaction-summary-prefix-2.2.0.md`,
`compaction-recovery-footer-2.2.0.md`; each found in the shipped bundle). The request itself was **not** rebuilt
(a small window did not trigger compaction before the first step offline).

## 1. Trigger

`DEFAULT_COMPACTION_CONFIG`: `triggerRatio 0.85`, `reservedContextSize 50,000`. Compact when
`used ≥ 0.85 × max` **or** `used + 50,000 ≥ max`, where `max` is the model's input window: `KIMI_MODEL_MAX_CONTEXT_SIZE`,
default **262,144** for an environment-defined model.

| Window | Trigger |
|---|---|
| 262,144 (default; Harbor sets nothing) | **212,144** |
| 1,048,576 | 891,290 |
| 1,000,000 (the board's old setting) | 850,000 |

`used` is the request size from the provider's last usage plus estimates. A provider context-overflow error compacts
and retries, up to 3 times (`maxOverflowCompactionAttempts`). The board: 6.3% of trials, at 212k on the 262k models.

## 2. The summary request

- Same requester as the main loop: the **main system prompt and tools**, `prompt_cache_key`, the configured
  `reasoning_effort`.
- Messages: the whole history (dynamic tool context stripped; pre-shrunk to fit `(max − reserve) × safety`), then one
  user message: `compaction-instruction-2.2.0.md` rendered (its `${custom_instruction_block}` empty unless `/compact`
  gave one), trailing whitespace trimmed.
- **`max_tokens`:** `KIMI_MODEL_MAX_OUTPUT_SIZE` if set, else `min(max, 131,072)` (`128 × 1024`), so 131,072 by
  default. The board saw "max 40,000" in runs where it set the output option.
- Retries: up to its own attempt limit; on overflow the oldest messages are dropped and it retries; on a cut-off or
  empty summary the oldest message is dropped.

## 3. History afterwards

The context becomes, as the system prompt's "Context management" section tells the model: the **user's messages
verbatim, as many as fit the retention budget** (kept-message rules in `strategy.ts`: newest messages up to 4 or 20%
of the window at a split point that does not separate calls from results), then **one user message**:
`compaction-summary-prefix-2.2.0.md` + `\n` + the summary (or `(no summary available)`), and when a recovery footer is
rendered, `\n\n` + `compaction-recovery-footer-2.2.0.md` with `${wire_path}` = the agent's `wire.jsonl` path under
`KIMI_CODE_HOME` and `${window_lines}`. The system prompt and tools are unchanged. Board: restarts from ~24k tokens
(21k fixed + summary).

## 4. Not verified

The request bytes, the exact kept set and the footer's `${window_lines}`: no compaction ran offline. A scripted-model
run with a small `KIMI_MODEL_MAX_CONTEXT_SIZE` is the cheapest check.
