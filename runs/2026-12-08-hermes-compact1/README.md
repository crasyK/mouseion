# hermes: compaction run 1 (2026-12-08, not run)

**Why:** decisions 25 (1) and 26: the 0.7.4 `when` triggers must be proven on real traffic, so the unmodified
original is given a small threshold through its own setting, on long tasks (`docs/compaction-proof-plan.md`).
Batch 2, night 3 of `tools/compact-chain.sh`.

Copied from `runs/2026-11-25-hermes-rec1/`. **Only these change:**

| What | Value |
|---|---|
| Setting | config.yaml `custom_providers[0].models.kit.glm-5.3-flash.context_length: 64000` and `compression.threshold_tokens: 40000` (shipped: catalogue 1,310,720 → 655,360) |
| Where | `mouseion_compact.py` (a subclass of the rec1 wrapper; the wrapper itself is byte-identical) |
| Why this value | Hermes refuses windows below 64,000; the threshold alone with the 1.31M window would thrash. After a compaction ≈ 27–29k. |
| Tasks | smoke `fix-git` first (its own job, `<job>-smoke`: checks the setting changes nothing else on the wire), then `cobol-modernization`, `make-mips-interpreter`, `path-tracing-reverse` |
| Agent timeout | `--agent-timeout-multiplier 3` (fixed) |

Everything else as rec1 (model `kit.glm-5.3-flash` through the recording proxy, effort, attempts 1, `-n 4`).
`python3 tools/compact_wrapper_diff.py runs/2026-12-08-hermes-compact1` (Python with harbor 0.27.0) shows the wrapper's commands
against rec1's: the setting is the only difference.

**Replay** (manifest stub): `replay_args` = `--context-length 64000 --threshold-tokens 40000`. Copy work first: compaction not built (gap 7); window and threshold flags; the configured window skips the /models lookups. Count source: C
(decision 26 (4)). Estimated requests: ~250 (smoke ~10 + long trials).
