# continue-cli: compaction run 1 (2026-12-08, not run)

**Why:** decisions 25 (1) and 26: the 0.7.4 `when` triggers must be proven on real traffic, so the unmodified
original is given a small threshold through its own setting, on long tasks (`docs/compaction-proof-plan.md`).
Batch 1, night 2 of `tools/compact-chain.sh`.

Copied from `runs/2026-11-27-continue-cli-rec1/`. **Only these change:**

| What | Value |
|---|---|
| Setting | cn-config.yaml `defaultCompletionOptions.contextLength: 40000` (shipped 200,000 → 121,000; now 12,000 o200k) |
| Where | `cn-config.yaml` |
| Why this value | `maxTokens` is left unset (it would go on the wire); Continue's runs are short, so the window must be this small. |
| Tasks | smoke `fix-git` first (its own job, `<job>-smoke`: checks the setting changes nothing else on the wire), then `cobol-modernization`, `make-mips-interpreter`, `overfull-hbox` |
| Agent timeout | `--agent-timeout-multiplier 3` (fixed) |

Everything else as rec1 (model `kit.glm-5.3-flash` through the recording proxy, effort, attempts 1, `-n 4`).
`python3 tools/compact_wrapper_diff.py runs/2026-12-08-continue-cli-compact1` (Python with harbor 0.27.0) shows the wrapper's commands
against rec1's: the setting is the only difference.

**Replay** (manifest stub): `replay_args` = `--context-window 40000`. Copy work first: `--context-window` and the piecewise threshold (the `when` W − 79,000 is wrong below 182,857); o200k in `lib/`. Count source: C
(decision 26 (4)). Estimated requests: ~220 (smoke ~10 + long trials).
