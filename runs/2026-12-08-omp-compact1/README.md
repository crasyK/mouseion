# omp: compaction run 1 (2026-12-08, not run)

**Why:** decisions 25 (1) and 26: the 0.7.4 `when` triggers must be proven on real traffic, so the unmodified
original is given a small threshold through its own setting, on long tasks (`docs/compaction-proof-plan.md`).
Batch 1, night 2 of `tools/compact-chain.sh`.

Copied from `runs/2026-11-27-omp-rec1/`. **Only these change:**

| What | Value |
|---|---|
| Setting | omp-models.yml `contextWindow: 48000` (shipped 200,000 → threshold 31,616) and omp-config.yml `model.toolCallLoopGuard.threshold: 3` (shipped 5) |
| Where | `omp-models.yml`, `omp-config.yml` |
| Why this value | the output cap near the threshold changes with the window and the loop guard moves off 5: both accepted by decision 26 (3). Speculative handoffs stay on (as shipped). |
| Tasks | smoke `fix-git` first (its own job, `<job>-smoke`: checks the setting changes nothing else on the wire), then `cobol-modernization`, `make-mips-interpreter`, `path-tracing-reverse` |
| Agent timeout | `--agent-timeout-multiplier 3` (fixed) |

Everything else as rec1 (model `kit.glm-5.3-flash` through the recording proxy, effort, attempts 1, `-n 4`).
`python3 tools/compact_wrapper_diff.py runs/2026-12-08-omp-compact1` (Python with harbor 0.27.0) shows the wrapper's commands
against rec1's: the setting is the only difference.

**Replay** (manifest stub): `replay_args` = `--window 48000`. Copy work first: none for the window (`--window` exists); a loop-guard flag if the copy computes it (today from the recording); o200k in `lib/`. Count source: C
(decision 26 (4)). Estimated requests: ~220 (smoke ~10 + long trials).
