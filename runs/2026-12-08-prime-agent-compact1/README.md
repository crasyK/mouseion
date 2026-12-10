# prime-agent: compaction run 1 (2026-12-08, not run)

**Why:** decisions 25 (1) and 26: the 0.7.4 `when` triggers must be proven on real traffic, so the unmodified
original is given a small threshold through its own setting, on long tasks (`docs/compaction-proof-plan.md`).
Batch 1, night 2 of `tools/compact-chain.sh`.

Copied from `runs/2026-11-27-prime-agent-rec1/`. **Only these change:**

| What | Value |
|---|---|
| Setting | the wrapper's models.json `contextWindow: 64000` (shipped/rec1 200,000 → 167,232; now 31,232) |
| Where | `mouseion_compact.py` (a subclass of the rec1 wrapper; the wrapper itself is byte-identical) |
| Why this value | Prime compacts only at prompt boundaries: one compaction after the final answer, in trials past 31k (mid-run compaction is the overflow run, `2026-12-08-prime-agent-midrun-compact1`). |
| Tasks | smoke `fix-git` first (its own job, `<job>-smoke`: checks the setting changes nothing else on the wire), then `cobol-modernization`, `make-mips-interpreter`, `overfull-hbox` |
| Agent timeout | `--agent-timeout-multiplier 3` (fixed) |

Everything else as rec1 (model `kit.glm-5.3-flash` through the recording proxy, effort, attempts 1, `-n 4`).
`python3 tools/compact_wrapper_diff.py runs/2026-12-08-prime-agent-compact1` (Python with harbor 0.27.0) shows the wrapper's commands
against rec1's: the setting is the only difference.

**Replay** (manifest stub): `replay_args` = `--context-window 64000`. Copy work first: nothing: `--context-window` exists. Count source: C
(decision 26 (4)). Estimated requests: ~220 (smoke ~10 + long trials).
