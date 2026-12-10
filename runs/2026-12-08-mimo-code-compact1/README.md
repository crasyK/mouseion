# mimo-code: compaction run 1 (2026-12-08, not run)

**Why:** decisions 25 (1) and 26: the 0.7.4 `when` triggers must be proven on real traffic, so the unmodified
original is given a small threshold through its own setting, on long tasks (`docs/compaction-proof-plan.md`).
Batch 2, night 3 of `tools/compact-chain.sh`.

Copied from `runs/2026-11-27-mimo-code-rec1/`. **Only these change:**

| What | Value |
|---|---|
| Setting | env `MIMOCODE_COMPACTION_MAX_CONTEXT=70000` (shipped: 1,000,000 → usable 900,000; now 63,000) |
| Where | `mouseion_compact.py` (a subclass of the rec1 wrapper; the wrapper itself is byte-identical) |
| Why this value | checkpoints then fall at 12.6k/25.2k/37.8k/50k and the rebuild at 63k; qemu-startup added for the repeat nudge. |
| Tasks | smoke `fix-git` first (its own job, `<job>-smoke`: checks the setting changes nothing else on the wire), then `cobol-modernization`, `make-mips-interpreter`, `path-tracing-reverse`, `qemu-startup` |
| Agent timeout | `--agent-timeout-multiplier 3` (fixed) |

Everything else as rec1 (model `kit.glm-5.3-flash` through the recording proxy, effort, attempts 1, `-n 4`).
`python3 tools/compact_wrapper_diff.py runs/2026-12-08-mimo-code-compact1` (Python with harbor 0.27.0) shows the wrapper's commands
against rec1's: the setting is the only difference.

**Replay** (manifest stub): `replay_args` = `--max-context 70000`. Copy work first: the rebuild (gap 19) and `defaultThresholdsFor(usable)` with a `--max-context` flag. Count source: C
(decision 26 (4)). Estimated requests: ~260 (smoke ~10 + long trials).
