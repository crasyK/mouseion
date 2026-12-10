# codex: compaction run 1 (2026-12-08, not run)

**Why:** decisions 25 (1) and 26: the 0.7.4 `when` triggers must be proven on real traffic, so the unmodified
original is given a small threshold through its own setting, on long tasks (`docs/compaction-proof-plan.md`).
Batch 1, night 1 of `tools/compact-chain.sh`.

Copied from `runs/2026-11-26-codex-rec1/`. **Only these change:**

| What | Value |
|---|---|
| Setting | config.toml `model_auto_compact_token_limit = 20000` through Harbor's `--ak config=` (record script's CONFIG) |
| Where | the record script |
| Why this value | an absolute limit that leaves the 272,000 window alone (no catalogue); after a compaction ≈ 8–9k, leaving ~11k. |
| Tasks | smoke `fix-git` first (its own job, `<job>-smoke`: checks the setting changes nothing else on the wire), then `cobol-modernization`, `make-mips-interpreter`, `overfull-hbox` |
| Agent timeout | `--agent-timeout-multiplier 3` (fixed) |

Everything else as rec1 (model `kit.glm-5.3-flash` through the recording proxy, effort, attempts 1, `-n 4`).
`python3 tools/compact_wrapper_diff.py runs/2026-12-08-codex-compact1` (Python with harbor 0.27.0) shows the wrapper's commands
against rec1's: the setting is the only difference.

**Replay** (manifest stub): `replay_args` = `--auto-compact-limit 20000`. Copy work first: an absolute threshold flag (`when` is `{window: 0.9}`, harness.yaml:342). Count source: C
(decision 26 (4)). Estimated requests: ~220 (smoke ~10 + long trials).
