# gemini-cli: compaction run 1 (2026-12-08, not run)

**Why:** decisions 25 (1) and 26: the 0.7.4 `when` triggers must be proven on real traffic, so the unmodified
original is given a small threshold through its own setting, on long tasks (`docs/compaction-proof-plan.md`).
Batch 2, night 3 of `tools/compact-chain.sh`.

Copied from `runs/2026-11-27-gemini-cli-rec1/`. **Only these change:**

| What | Value |
|---|---|
| Setting | settings.json `model.compressionThreshold: 0.03` (shipped 0.5 of 1,048,576; now 31,458) and `modelConfigs.customAliases["chat-compression-default"] = {modelConfig: {model: "kit.glm-5.3-flash"}}` (this run only; rec1 keeps the shipped alias) |
| Where | `mouseion_compact.py` (a subclass of the rec1 wrapper; the wrapper itself is byte-identical) |
| Why this value | decision 26 (2): with the shipped alias the summary request fails at KIT and, per source, ends the run. Compaction still needs a plain user turn late in the history, which headless only a loop nudge makes: qemu-startup added. |
| Tasks | smoke `fix-git` first (its own job, `<job>-smoke`: checks the setting changes nothing else on the wire), then `cobol-modernization`, `make-mips-interpreter`, `path-tracing-reverse`, `qemu-startup` |
| Agent timeout | `--agent-timeout-multiplier 3` (fixed) |

Everything else as rec1 (model `kit.glm-5.3-flash` through the recording proxy, effort, attempts 1, `-n 4`).
`python3 tools/compact_wrapper_diff.py runs/2026-12-08-gemini-cli-compact1` (Python with harbor 0.27.0) shows the wrapper's commands
against rec1's: the setting is the only difference.

**Replay** (manifest stub): `replay_args` = `--compression-threshold 0.03`. Copy work first: compaction not modelled (gap 15): a hook, the split rule, two side requests, a threshold flag. Count source: C
(decision 26 (4)). Estimated requests: ~260 (smoke ~10 + long trials).
