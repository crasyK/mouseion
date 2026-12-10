# code-puppy: compaction run 1 (2026-12-08, not run)

**Why:** decisions 25 (1) and 26: the 0.7.4 `when` triggers must be proven on real traffic, so the unmodified
original is given a small threshold through its own setting, on long tasks (`docs/compaction-proof-plan.md`).
Batch 1, night 1 of `tools/compact-chain.sh`.

Copied from `runs/2026-11-27-code-puppy-rec1/`. **Only these change:**

| What | Value |
|---|---|
| Setting | extra_models.json `context_length: 20000` + `max_output_tokens: 19200`, puppy.cfg `protected_token_count = 4000` (shipped: 128,000 window → 108,800 trigger, 50,000 protected) |
| Where | `mouseion_compact.py` (a subclass of the rec1 wrapper; the wrapper itself is byte-identical) |
| Why this value | the threshold can't go below 0.5 × window, so the window must shrink; the output cap is pinned at rec1's 19,200 (decision 26 (3) accepts it) and the protected tail lowered so a compaction frees room. Trigger 17,000. |
| Tasks | smoke `fix-git` first (its own job, `<job>-smoke`: checks the setting changes nothing else on the wire), then `cobol-modernization`, `make-mips-interpreter`, `path-tracing-reverse` |
| Agent timeout | `--agent-timeout-multiplier 3` (fixed) |

Everything else as rec1 (model `kit.glm-5.3-flash` through the recording proxy, effort, attempts 1, `-n 4`).
`python3 tools/compact_wrapper_diff.py runs/2026-12-08-code-puppy-compact1` (Python with harbor 0.27.0) shows the wrapper's commands
against rec1's: the setting is the only difference.

**Replay** (manifest stub): `replay_args` = `--window 20000 --protected-tokens 4000`. Copy work first: flags for window, protected tokens and `when.min` (replay already takes both from the recording). Count source: R
(decision 26 (4)). Estimated requests: ~220 (smoke ~10 + long trials).
