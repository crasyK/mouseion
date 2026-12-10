# Prime Agent 0.10.5: requests other than the main loop's

Seen in the captures unless marked [source]. pi 1.5.2 sends none in print mode.

## 1. After the final answer: compaction summary → auto-refine review → `/refine`

In print mode the turn boundary runs **after the agent run settles** (`pa-cli/src/print_runtime.rs`:
`prompt_with_images` → `wait_for_idle` → `TurnBoundary::run_at_settled_turn`), i.e. after the final answer:

1. **Threshold compaction** if due (`compaction.md`): one or two pi-style summary requests (history summary and/or a
   split-turn prefix summary). In `s3` it was due but skipped ("Session is too short to compact"); in `s5`/`s6` one
   split-turn summary request went out (`max_completion_tokens` 8192).
2. **Auto-refine review**, armed by a compaction that ran (`AutoRefineGates`: enabled, `compact: true`, cooldown 20
   min; `turn_interval` 25 is a setting but its trigger here is the compaction): system "You are Prime Agent's
   automatic /refine review gate. …Return JSON only: {"shouldRefine": true|false, "rationale": …, "instructions": …}",
   user (a plain string) `<trigger>\ncompact; 7 assistant turns since last auto-refine review\n</trigger>` +
   `<current_harness_state>` + `<refinement_history>` + `<conversation>` (the serialised trajectory, tool results
   included); `max_completion_tokens` 4096.
3. **`/refine`** if the review returns `shouldRefine: true` (`s6`): system "You are Prime Agent's /refine continual
   harness subsystem. …emit precise Create, Update, or Delete edits to reusable state…", user `<current_harness_state>`
   + `<refinement_history>` + `<conversation>`; `max_completion_tokens` 16384. Its edits go to the session's local
   harness state (or global, `~/.prime/agent/harness/`), which a later prompt's digest would show.

All three: headers as the main requests (same `x-pi-session-id`), no `tools`, no `reasoning_effort`, the session model
(an `auxiliaryModel` setting would move them to another model; unset). They run **before the process exits** (`s5`:
summary 0.1 s after the final answer, review 0.15 s, process exit 0); a wrapper's command waits for them.

A model-requested refinement (the `refine` skill's `await refine.run()` from the REPL) also runs after the run settles
(`engine.start_pending_refinement`) [source].

## 2. During the run

None to the model endpoint beyond the main loop: no title, no retries with nudges, no loop guards. A provider overflow
error makes one compact-and-retry (summary request, then the re-issued turn) [source].

Subagents: `rlm.spawn(...)` from the REPL starts **child agent sessions** (own processes, own requests, own session
ids, their replies arriving as harness messages) [source; not provoked]. `rlm` children inherit the telemetry opt-out.

## 3. Other hosts

| What | When | Host | In our runs |
|---|---|---|---|
| Kernel bootstrap (`uv python install 3.11`, `uv pip install` …) | first start in a fresh home, ~30 s | `github.com` / `releases.astral.sh` (python-build-standalone), PyPI | the only DNS lookups seen (`p1`, before the cache was filled) |
| Telemetry | on by default in release builds; batched | `https://api.primeintellect.ai/api/v1/agent-analytics/events` | none attempted in our short runs; off with `DO_NOT_TRACK=1`, `PRIME_AGENT_TELEMETRY=0` or `PI_OFFLINE=1` (body unchanged, run `p3`) |
| Model catalog | startup, hourly | Prime's catalog URLs (`pa-models` `MODEL_CATALOG_URL`, `MCP_SERVICE_CATALOG_URL`) | none seen; `PI_OFFLINE` / `--offline` stop it |
| Update check | interactive/daemon | release bucket | not in print mode |
| `websearch` skill, MCP | when the model calls them from the REPL | providers | not called |

The first-run notice on stderr: "Prime Agent sends pseudonymous usage and performance metrics without prompts,
responses, tool content, file paths, or repository data. Disable this with /telemetry off, telemetry.enabled=false,
PRIME_AGENT_TELEMETRY=0, DO_NOT_TRACK=1, or offline mode."
