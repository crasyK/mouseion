# prime-agent-midrun: compaction run 1 (2026-12-08, not run)

**Why:** decisions 25 (1) and 26: the 0.7.4 `when` triggers must be proven on real traffic, so the unmodified
original is given a small threshold through its own setting, on long tasks (`docs/compaction-proof-plan.md`).
Batch 3, night 3 of `tools/compact-chain.sh`.

Copied from `runs/2026-11-27-prime-agent-rec1/`. **Only these change:**

| What | Value |
|---|---|
| Setting | the proxy's overflow mode: base URL `/r/__TRIAL__/_overflow/20000/v1` (window as shipped, 200,000) |
| Where | the base URL in the record script (the proxy's overflow mode) |
| Why this value | Prime compacts mid-run only after a provider overflow error, once per prompt (a second overflow fails the run). rec1's requests start at ~9,200 and reached 35,581 (overfull-hbox) on this estimate; fix-git ≤ 18,121. |
| Tasks | smoke `fix-git` first (its own job, `<job>-smoke`: checks the setting changes nothing else on the wire), then `cobol-modernization`, `make-mips-interpreter`, `overfull-hbox` |
| Agent timeout | `--agent-timeout-multiplier 3` (fixed) |

Everything else as rec1 (model `kit.glm-5.3-flash` through the recording proxy, effort, attempts 1, `-n 4`).
`python3 tools/compact_wrapper_diff.py runs/2026-12-08-prime-agent-midrun-compact1` (Python with harbor 0.27.0) shows the wrapper's commands
against rec1's: the setting is the only difference.

**Replay** (manifest stub): `replay_args` = `(none)`. Copy work first: the overflow compact-and-retry (gap 8). Count source: C
(decision 26 (4)). Estimated requests: ~200 (smoke ~10 + long trials).
