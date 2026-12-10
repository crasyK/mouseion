# cline: compaction run 1 (2026-12-08, not run)

**Why:** decisions 25 (1) and 26: the 0.7.4 `when` triggers must be proven on real traffic, so the unmodified
original is given a small threshold through its own setting, on long tasks (`docs/compaction-proof-plan.md`).
Batch 2, night 3 of `tools/compact-chain.sh`.

Copied from `runs/2026-11-27-cline-rec1/`. **Only these change:**

| What | Value |
|---|---|
| Setting | providers.json `providers["openai-compatible"].settings.contextWindow: 40000` (shipped: unknown window → auto compaction off) |
| Where | `mouseion_compact.py` (a subclass of the rec1 wrapper; the wrapper itself is byte-identical) |
| Why this value | makes the window known, so agentic compaction runs at ~36k real tokens; the loop guard and mistake limit stay as shipped (both only end a run); qemu-startup added for them. |
| Tasks | smoke `fix-git` first (its own job, `<job>-smoke`: checks the setting changes nothing else on the wire), then `cobol-modernization`, `make-mips-interpreter`, `path-tracing-reverse`, `qemu-startup` |
| Agent timeout | `--agent-timeout-multiplier 3` (fixed) |

Everything else as rec1 (model `kit.glm-5.3-flash` through the recording proxy, effort, attempts 1, `-n 4`).
`python3 tools/compact_wrapper_diff.py runs/2026-12-08-cline-compact1` (Python with harbor 0.27.0) shows the wrapper's commands
against rec1's: the setting is the only difference.

**Replay** (manifest stub): `replay_args` = `--context-window 40000`. Copy work first: agentic compaction not built; a trigger hook and window flag; the internal message-JSON estimate. Count source: C
(decision 26 (4)). Estimated requests: ~260 (smoke ~10 + long trials).
