# little-coder 1.20.0

> **Licence and attribution.** This entry is derived from little-coder 1.20.0 (Apache-2.0; © the little-coder authors). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`, `UPSTREAM-NOTICE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

A coding agent for small local models (github.com/itayinbarr/little-coder, npm `little-coder@1.20.0`, Apache-2.0):
pi 0.83.0 plus 31 extensions and its own system prompt. Rebuilt on Fausth **0.7.5** for Terminal-Bench through
little-coder's own Harbor adapter, 2026-12-10 (specialized round 2, decision 35). Research:
`research/little-coder-versions/` (`README.md` first). Run: `runs/2026-12-10-little-coder-rec1/`.

```
# the static check: little-coder's own code offline (six scenarios), the replay, a one-byte change caught
harnesses/little-coder/1.20.0/checks/static_check.sh <dir of npm install --ignore-scripts little-coder@1.20.0> [work dir]
# replay a recording with its world
node --import tsx harnesses/little-coder/1.20.0/run.ts replay recordings/openrouter/<trial>.jsonl \
  --world recordings/openrouter/<trial>.world.jsonl --fs-diff runs/2026-12-10-little-coder-rec1/fs-diff/<trial>.txt
# live, against a container (docker exec), tools or --no-tools
node --import tsx harnesses/little-coder/1.20.0/run.ts live --task "…" --base-url <url> --model z-ai/glm-5.3-flash
```

## Status (2026-12-10)

- **Static check: ALL OK** (`checks/static_check.sh`): `capture.py` runs pi with little-coder's extensions offline
  against a scripted server (`block.mjs` refuses every other socket), six scenarios: s1 tools, s2 thinking budget,
  s3 turn cap (40 requests), s4 knowledge and skill injections, steers and follow-ups, s5 the output clamp, s6 the
  guards and argument checks (write guard, coercion, missing/blank command, truncated JSON, a `length` reply's calls,
  reset/cwd, an unknown tool). 67 of 67 requests byte-identical; a one-byte change is caught.
- **Recorded: smoke + 10 Terminal-Bench tasks, 11 of 11 TOKEN-IDENTICAL, 83 of 83 requests byte-identical**
  (`python3 tools/verify.py --run little-coder`), every tool result rebuilt from the raw execs of the world log.
  GLM-5.3-flash solved 10 of the 11 trials (nginx-request-logging failed). $0.031.
- `harness.yaml` is generated: `checks/build_yaml.py <pkg>/AGENTS.md` (from `checks/harness-head.yaml`; `--check`
  compares).

## Files

| File | What |
|---|---|
| `harness.yaml` | prompt (AGENTS.md + cwd line), the three tools with TB-mode descriptions, texts in pi's words, limits (40 steps), 8 hooks |
| `wire.ts` | pi-ai 0.83's Chat Completions body (`developer`, key order, `strict: false`, the clamp and its estimate, `reasoning_details`), stream parsing |
| `tools.ts` | the adapter's shell proxy and `_format_output`, write-guard's path detection and a file tree of the controller image, knowledge-inject, skill-inject, quality-monitor, output-parser, follow-up texts |
| `run.ts` | the handlers (pi's loop between requests), `live`, `replay` with the world check |
| `skills/` | little-coder's knowledge and protocol entries (vendored, Apache-2.0, LICENSE and NOTICE) |
| `checks/` | static check, capture (offline pi), scenarios, yaml builder |

## How the copy maps little-coder

| little-coder / pi 0.83 | Fausth |
|---|---|
| AGENTS.md + `Current working directory: <cwd>` | `prompt` with `${CWD}` |
| knowledge-inject, skill-inject (`before_agent_start` custom messages) | `user_prompt` `add_context` `wrap: false` (`lc_knowledge`, `lc_skills`) |
| quality-monitor steer (after the tool results) | `post_response` notes it (`lc_turn_end`), `pre_request` `add_context` `wrap: false` (`lc_turn_start`) |
| follow-ups (output-parser, finalize-warn, thinking-budget), one at a time where the loop stops | `stop` `continue` `wrap: false` (`lc_stop`) |
| thinking-budget's mid-stream abort, then `agent.continue()` with the follow-up | `post_response` `retry` with the follow-up `wrap: false`; the aborted part counts in the wire's estimate |
| turn-cap (41st turn aborted) | `limits.max_steps: 40` |
| a `length` reply's calls not executed | `pre_check` `reject` with pi's text (`lc_truncated`) |
| schema coercion before the check | `pre_check` `modify` `shown: model` (`lc_coerce`) |
| write-guard (`beforeToolCall` block, bare text) | `pre_tool` `deny` with `wrap: false` (Fausth 0.7.6; `lc_write_guard`) |
| argument check words | `texts.invalid_arguments` with host `reasons` (pi's ajv-style messages) |
| shell proxy, output format | host (`tools.ts`), checked against the world log |

## Gaps

| # | Gap | Where | Stand-in | Status |
|---|---|---|---|---|
| 1 | A guard's refusal as the bare result: `pre_tool` `deny` always renders inside the hook wrapper | write-guard | in Fausth 0.7.6: `pre_tool` `deny` with `wrap: false` (before: `pre_check` `reject`, the handler repeating pi's argument check) | SPEC-DIFF L1 |
| 2 | A cut-off reply's calls answered without running, unknown tools included (`pre_check` runs only for declared tools) | pi's loop, `length` | `pre_check` `reject` per declared call; an unknown tool would get `Tool X not found` instead of pi's text (never seen) | SPEC-DIFF L2 |
| 3 | A reply aborted mid-stream by a reasoning budget, kept in the estimate but never sent | thinking-budget | `post_response` `retry`; the wire counts the aborted part | host-side (L3) |
| 4 | Follow-ups delivered after `agent_end` inside the adapter's 3 s (thinking-budget's) | adapter + pi | the run ends after that one request (`live` too) | host-side (L4) |
| 5 | `max_completion_tokens` from an estimate of the context | pi-ai | the wire | host-side (L5) |
| 6 | Mid-run compaction at 80% of the window (context-watchdog) and pi's post-run compaction | context-watchdog, pi | **not ported**: never reached (largest prompt 13039 of 26214); the replay notes where it would fire | open (L6) |
| 7 | Schema coercion before the check | pi-ai `validateToolArguments` | `pre_check` `modify` `shown: model` | covered by 0.7.0 |
| 8 | A guard that reads the filesystem where the harness runs (not the task container) | write-guard | the controller image's file list + `docker diff` (`--files`, `--fs-diff`) | host-side (world) |
| 9 | Keyword-scored reference entries in the first turn | knowledge-inject | handler | custom |
| 10 | Startup probes (`/props`, `/v1/models`) that set the window | llama-cpp-provider | recorded, not compared | host-side |
| 11 | Code shared with another entry: the stream parser and pi's JSON repair imported from `harnesses/minimax-code/0.7.10/wire.ts` | — | the import | a `lib/` candidate (not a spec gap) |
| 12 | `max_continues` default 3 is below pi's unbounded follow-ups | limits | `max_continues: 1000` | covered (a limit) |

## The 31 extensions

See `research/little-coder-versions/README.md` ("Extensions (31)"): 11 active and modelled, context-watchdog and pi's
post-run compaction active but not reached, 18 without effect with these tools in RPC mode.
