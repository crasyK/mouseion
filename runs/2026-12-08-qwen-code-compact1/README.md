# qwen-code: compaction run 1 (2026-12-08, not run)

**Why:** decisions 25 (1) and 26: the 0.7.4 `when` triggers must be proven on real traffic, so the unmodified
original is given a small threshold through its own setting, on long tasks (`docs/compaction-proof-plan.md`).
Batch 1, night 1 of `tools/compact-chain.sh`.

Copied from `runs/2026-11-26-qwen-code-rec1/`. **Only these change:**

| What | Value |
|---|---|
| Setting | settings.json `context.autoCompactThreshold: 0.2` (shipped 0.85 → 167,000; now 40,000) |
| Where | `mouseion_compact.py` (a subclass of the rec1 wrapper; the wrapper itself is byte-identical) |
| Why this value | the window stays 200,000, so `max_tokens` on the wire is unchanged; after a compaction ≈ 18–24k. |
| Tasks | smoke `fix-git` first (its own job, `<job>-smoke`: checks the setting changes nothing else on the wire), then `cobol-modernization`, `make-mips-interpreter`, `overfull-hbox` |
| Agent timeout | `--agent-timeout-multiplier 3` (fixed) |

Everything else as rec1 (model `kit.glm-5.3-flash` through the recording proxy, effort, attempts 1, `-n 4`).
`python3 tools/compact_wrapper_diff.py runs/2026-12-08-qwen-code-compact1` (Python with harbor 0.27.0) shows the wrapper's commands
against rec1's: the setting is the only difference.

**Replay** (manifest stub): `replay_args` = `--auto-compact-threshold 0.2`. Copy work first: a flag for the hook's `when` (harness.yaml:321). Count source: C
(decision 26 (4)). Estimated requests: ~220 (smoke ~10 + long trials).
