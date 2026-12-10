# goose: compaction run 1 (2026-12-08, not run)

**Why:** decisions 25 (1) and 26: the 0.7.4 `when` triggers must be proven on real traffic, so the unmodified
original is given a small threshold through its own setting, on long tasks (`docs/compaction-proof-plan.md`).
Batch 1, night 1 of `tools/compact-chain.sh`.

Copied from `runs/2026-11-27-goose-rec1/`. **Only these change:**

| What | Value |
|---|---|
| Setting | env `GOOSE_AUTO_COMPACT_TOKEN_LIMIT=16000` (shipped 225,000) |
| Where | `mouseion_compact.py` (a subclass of the rec1 wrapper; the wrapper itself is byte-identical) |
| Why this value | caps the trigger whatever the limit, so the window, the probe and `max_tokens` stay as shipped; after a compaction ≈ 5–6k. |
| Tasks | smoke `fix-git` first (its own job, `<job>-smoke`: checks the setting changes nothing else on the wire), then `cobol-modernization`, `make-mips-interpreter`, `path-tracing-reverse` |
| Agent timeout | `--agent-timeout-multiplier 3` (fixed) |

Everything else as rec1 (model `kit.glm-5.3-flash` through the recording proxy, effort, attempts 1, `-n 4`).
`python3 tools/compact_wrapper_diff.py runs/2026-12-08-goose-compact1` (Python with harbor 0.27.0) shows the wrapper's commands
against rec1's: the setting is the only difference.

**Replay** (manifest stub): `replay_args` = `--token-limit 16000`. Copy work first: a `--token-limit` override of `with.token_limit` (host.rs:268); o200k in `lib/` (decision 26 (4)). Count source: C
(decision 26 (4)). Estimated requests: ~220 (smoke ~10 + long trials).
