# mistral-vibe: compaction run 1 (2026-12-08, not run)

**Why:** decisions 25 (1) and 26: the 0.7.4 `when` triggers must be proven on real traffic, so the unmodified
original is given a small threshold through its own setting, on long tasks (`docs/compaction-proof-plan.md`).
Batch 1, night 1 of `tools/compact-chain.sh`.

Copied from `runs/2026-11-27-mistral-vibe-rec1/`. **Only these change:**

| What | Value |
|---|---|
| Setting | config.toml `[[models]]` `auto_compact_threshold = 50000` (shipped: none, so min(256k, W−60k) = 202,144) |
| Where | `mouseion_compact.py` (a subclass of the rec1 wrapper; the wrapper itself is byte-identical) |
| Why this value | 50,000 is the lowest the default 262,144 window allows, so the window and every other number stay as shipped; after a compaction ≈ 12–15k, so cobol-modernization should compact 3–4 times. |
| Tasks | smoke `fix-git` first (its own job, `<job>-smoke`: checks the setting changes nothing else on the wire), then `cobol-modernization`, `make-mips-interpreter`, `path-tracing-reverse` |
| Agent timeout | `--agent-timeout-multiplier 3` (fixed) |

Everything else as rec1 (model `kit.glm-5.3-flash` through the recording proxy, effort, attempts 1, `-n 4`).
`python3 tools/compact_wrapper_diff.py runs/2026-12-08-mistral-vibe-compact1` (Python with harbor 0.27.0) shows the wrapper's commands
against rec1's: the setting is the only difference.

**Replay** (manifest stub): `replay_args` = `--auto-compact-threshold 50000`. Copy work first: a `--auto-compact-threshold` flag (run.py has only `--window`; `Tracker` already takes it). Count source: C
(decision 26 (4)). Estimated requests: ~220 (smoke ~10 + long trials).
