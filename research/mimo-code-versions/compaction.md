# MiMo Code 0.1.17: context management (checkpoints, rebuilds, compaction)

From source (`session/overflow.ts`, `session/prune.ts`, `session/checkpoint*.ts`, `session/compaction.ts`,
`session/prompt.ts` `rebuildFromCheckpoint`; paths under `packages/cli/src/`) and one provoked capture
(`Fms6-checkpoint`). MiMo replaced OpenCode's "summarise when full" with three layers; only the first one is reachable
in a Terminal-Bench run with the config Harbor writes.

## The window MiMo assumes

A config-only model (Harbor registers `kit.glm-5.3-flash` with no `limit`) gets `limit.context` =
**1,000,000** (`DEFAULT_CONTEXT_WINDOW`, `provider/provider.ts:36`, with a logged warning "limit.context not
configured and not found in models.dev") and `limit.output` = 128,000. OpenCode 1.14.19 gives such a model 0 (no
compaction at all), 2.2.7 assumes 200,000, Kilo 0.

## 1. Checkpoint writer (every 5 % of the window: 50k, 100k, …)

At the start of each loop iteration (`prune.ts`), every threshold the reported context has crossed since the last one
spawns the **checkpoint-writer sub-agent** (`side-calls.md` §2): it forks the main conversation's prefix, writes
`<data>/mimocode/memory/sessions/<session>/checkpoint.md` (11 sections: active intent, next action, directives, task
tree, current work, files, learnings, errors, live resources, design decisions, open notes) and may update the
project `MEMORY.md`. Thresholds for window `w`: `< 25k` none; `≤ 200k` 20/40/60/80 %; `≤ 500k` every 10 %; larger every
5 % (`defaultThresholdsFor`); clamped to `w − 13,000`; `checkpoint.thresholds` in config overrides;
`MIMOCODE_DISABLE_CHECKPOINT` turns the subsystem off (and drops the checkpoint lines from the system prompt).
**The main requests don't change** when a checkpoint is written; the writer's own requests are side calls.

## 2. Context rebuild (at overflow, checkpoints on)

`isOverflow`: the last reply's `tokens.total` (or input + output + cache) ≥ `usable` = ⌊effective × 0.9⌋, where
effective = the model's window, lowered by `compaction.max_context` / `MIMOCODE_COMPACTION_MAX_CONTEXT`, and 0.9 is
`MIMOCODE_COMPACTION_TRIGGER_RATIO`. For the default 1M window: **900,000 tokens**, out of reach for a Terminal-Bench
run. Then `rebuildFromCheckpoint` (`session/prompt.ts:896-1000`) replaces the history with a context built from the
freshest `checkpoint.md` (writing one first if needed, with a time limit), the project memory, the global memory
(`# Global memory`), a digest of the tail (`tail-digest.ts`) and the verbatim user messages since the boundary, long
ones cut to 60 % head + 30 % tail with `[…elided N tokens; messageID=…; use the history tool with operation=around
then get part_id to recover full content]`. The once-per-window reminders (`prompt-assembly.md`) are attached again.
Not provoked (it needs a configured small window and a checkpoint writer that succeeds).

## 3. Compaction (fallback)

With checkpoints off, or when a rebuild can't be done, MiMo falls back to OpenCode-style compaction
(`session/compaction.ts`, `agent/prompt/compaction.txt`): a summary request and a summary-as-history continuation, as in
OpenCode 1.x. Not provoked.

## For a rebuild

For Terminal-Bench as configured: only the writer (side runs) matters; the main history is never rewritten. If the
user gives MiMo KIT's real window (e.g. `limit.context` 200k), thresholds become 40k/80k/120k/160k and the rebuild
fires at 180k: that would need the rebuild's message shapes (gaps.md row *Compaction shapes*, new row *fork a side run*
in `README.md`).
