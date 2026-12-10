# dsh: compaction run 1 (2026-12-08, not run)

**Why:** decisions 25 (1) and 26: the 0.7.4 `when` triggers must be proven on real traffic, so the unmodified
original is given a small threshold through its own setting, on long tasks (`docs/compaction-proof-plan.md`).
Batch 2, night 3 of `tools/compact-chain.sh`.

Copied from `runs/2026-11-27-dsh-rec1/`. **Only these change:**

| What | Value |
|---|---|
| Setting | dsh-patch.yml: `compaction-basic` `{thresholdRatio: 0.048, retainTokens: 16000}` (shipped 0.8 of 1,000,000) and `repeat-tool-reminder` `{thresholds: [2, 3, 5]}` (shipped [3, 5, 8]) |
| Where | `dsh-patch.yml` |
| Why this value | pressure compaction at 48,000 with W and maxTokens undeclared (wire unchanged); the reminder at the 2nd identical call (decision 26 (3)); qemu-startup added. |
| Tasks | smoke `fix-git` first (its own job, `<job>-smoke`: checks the setting changes nothing else on the wire), then `cobol-modernization`, `make-mips-interpreter`, `path-tracing-reverse`, `qemu-startup` |
| Agent timeout | `--agent-timeout-multiplier 3` (fixed) |

Everything else as rec1 (model `kit.glm-5.3-flash` through the recording proxy, effort, attempts 1, `-n 4`).
`python3 tools/compact_wrapper_diff.py runs/2026-12-08-dsh-compact1` (Python with harbor 0.27.0) shows the wrapper's commands
against rec1's: the setting is the only difference.

**Replay** (manifest stub): `replay_args` = `--threshold-ratio 0.048 --retain-tokens 16000 --repeat-thresholds 2,3,5`. Copy work first: pressure path not built (overflow only); flags for threshold, retain and the reminder (tools.ts:63). Count source: C
(decision 26 (4)). Estimated requests: ~260 (smoke ~10 + long trials).
