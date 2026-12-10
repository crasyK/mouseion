# Kimi Code 2.2.0: the model-facing layer

Phase 1 of Mouseion's round-2 entry (`docs/briefs/new-entry.md`), done 2026-11-26 from source and the shipped npm
bundle, offline. Scope: what Kimi Code sends to the model endpoint (and anywhere else) in a headless single-task run
as Harbor 0.27.0 starts it (`kimi --prompt <task> --output-format stream-json`), Terminal-Bench, an OpenAI-compatible
Chat Completions endpoint. No Kimi agent loop ran, no model was called, no tool ran.

## Sources

**Canonical repo:** https://github.com/MoonshotAI/kimi-code (pnpm monorepo: `apps/kimi-code` is the CLI,
`packages/agent-core-v2` the harness, `packages/kosong` an older provider layer the CLI's live path no longer uses).
Not the archived Python `kimi-cli`.

| Item | Identity |
|---|---|
| Git tag `@moonshot-ai/kimi-code@2.2.0` | tag object `f9c6b3cfa0c232e651136b801c616df7e710a66b` → commit `472192c34c1efad89a369870eff0da0b708ce9bb` (2026-10-14 15:25 UTC, "ci: release packages (#4220)") |
| npm `@moonshot-ai/kimi-code@2.2.0` | published 2026-10-14 15:35 UTC (published with npm provenance; not checked); tarball sha256 `b7c21c0e4d17b480be9f2c890f14d769244003bf35c80d67f8139d74f5e4d960`, integrity `sha512-I1w2l6JGYEUSwA1DTvYrw/kDJYjJQKHFON+RON61epDeTITvwpXoDn4Kgl4atA82RfwcsMp3KG6k8Yaoj6LT0A==` |
| Bundle | `dist/main.mjs` (22.6 MB, one readable ESM file, sha256 `cc2b87cd…2f0046`); runtime deps `ws` and `qrcode` resolved by npm at install (offline here: ws 8.23.0, qrcode 1.5.4, in a separate directory) |
| Bundled packages | agent-core-v2 0.5.0, kosong 0.5.6, node-sdk 0.21.0, … (repo `package.json`s at the tag) |
| Harbor | `harbor==0.27.0`, adapter `harbor/agents/installed/kimi_code.py` (+ `kimi_code_trajectory.py`) |
| The board | Kimi Code 2.2.0 is the Harness Leaderboard's version; its `HFKimiCode` and settings notes |
| Ground truth | board trial `20261109-165223-glm-5-3-flash-full-high-6f80/…/regex-log__oFvWbrw` (GLM-5.3-Flash via the HF router, effort high): Kimi's own `wire.jsonl` (system prompt, tool schemas, every message with think parts and raw arguments, tool results with durations), `hlb-meter.jsonl`, `hlb-record.jsonl`. Raw board data is not republished here |

Newer releases exist (2.3.0 on 2026-10-21 … 2.8.0 by 2026-11-25); this entry pins the board's 2.2.0.

## License

MIT (repo and npm `LICENSE` identical; `package.json` `"license": "MIT"`). The prompt, tool and compaction texts in
this folder are Moonshot AI's; keep this notice with them:

```text
MIT License

Copyright (c) 2026 Moonshot AI

Permission is hereby granted, free of charge, to any person obtaining a copy
of this software and associated documentation files (the "Software"), to deal
in the Software without restriction, including without limitation the rights
to use, copy, modify, merge, publish, distribute, sublicense, and/or sell
copies of the Software, and to permit persons to whom the Software is
furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all
copies or substantial portions of the Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR
IMPLIED, INCLUDING BUT NOT LIMITED TO THE WARRANTIES OF MERCHANTABILITY,
FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE
AUTHORS OR COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER
LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR OTHERWISE, ARISING FROM,
OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE
SOFTWARE.
```

Harbor is Apache-2.0.

## Method

As for Qwen Code (`../qwen-code-versions/README.md` §Method), with the shared `drivers/capture-preload.mjs`:

1. **`kcap.sh`** runs the package's `dist/main.mjs` with Harbor's argv (`--prompt <task> --output-format stream-json`,
   stdin `/dev/null`) and env (`KIMI_MODEL_PROVIDER_TYPE=openai`, `KIMI_MODEL_BASE_URL=http://127.0.0.1:47811/r/TRIAL/v1`,
   `KIMI_MODEL_API_KEY=dummy`, `KIMI_MODEL_NAME`, `KIMI_CODE_HOME=<scratch>/logs/agent/.kimi-code`,
   `KIMI_DISABLE_TELEMETRY`, `KIMI_CODE_NO_AUTO_UPDATE`, `NO_COLOR`), `env -i`, scratch `HOME` and cwd, optional
   `config.toml`. Kimi uses the global `fetch`, so the preload's fetch recorder captures the request and answers 404,
   which ends the run at once (no retry on 404): no reply is ever processed, no tool runs.
2. **Later requests** (`kimi-patch-bundle.py` + `kimi-hook-inject.mjs`): a copy of `main.mjs` with one hook call at the
   start of `prepareOpenAIRequest`; on the first request the hook appends the board trial's recorded assistant and
   tool messages (Kimi's internal `Message` objects from its `wire.jsonl`), with each tool result re-rendered by the
   rule of `toolResultRender.ts` (as the context projector does at request time), and Kimi's own builder writes the
   request. `kimi-hook-messages.mjs` does the same with the synthetic turn of the example.
3. `ksubst.py` maps scratch paths to `/app`; `kimi-write-artifacts.py` writes this folder's files with placeholders.

## Verification against the board

| Item | Check | Result |
|---|---|---|
| System prompt | board-like render (`zai-org/GLM-5.3-Flash:zai-org`, `[thinking] high`, cwd `/app`) vs the trial's `profile.bind` | **identical** (8,258 chars) |
| Tools | vs the trial's `llm.tools_snapshot` | **identical**, 26 tools in order (with the default capabilities; 25 and a different `Agent` text with `thinking` only) |
| Request 1 | vs meter | **89,429 bytes = 89,429** |
| Requests 2–6 | recorded turns injected, tool results rendered with status line and wall time | **all five equal the meter** (111,516 … 127,644); without the render rule they came out 74–152 bytes short, which is how the rule was found |
| Effort | `config.toml` vs env only vs none | `reasoning_effort: "high"` only with `config.toml`; env alone and Harbor's plain adapter send none on the first request |

## Files

| File | What |
|---|---|
| `system-prompt-2.2.0.txt` | the system prompt (Linux, bash, empty `/app`, no AGENTS.md); placeholder `${CWD}` |
| `system-prompt-2.2.0-git-agents-md.txt` | with a git repo, files and an `AGENTS.md` in the cwd (listing and AGENTS.md block change) |
| `first-messages-2.2.0.txt` | the three user messages (task, date reminder, permission reminder) |
| `prompt-assembly.md` | template, variables, listing and AGENTS.md rules, reminders, capabilities |
| `tools-2.2.0.json` | the `tools` array as sent: 26 tools, alphabetical, 78,915 bytes compact; pretty-printed here |
| `request-assembly.md`, `example-request-2.2.0.json` | body keys and order, `prompt_cache_key`, effort, no `max_tokens`, message shapes, reasoning key, verbatim arguments, ids, retries; the first request and a synthetic second turn |
| `tool-results.md` | the request-time render (status, wall time), per-tool texts, the 50,000-char spill, errors |
| `side-calls.md` | subagents, compaction, nothing else (no title, telemetry off) |
| `compaction.md`, `compaction-instruction-2.2.0.md`, `compaction-summary-prefix-2.2.0.md`, `compaction-recovery-footer-2.2.0.md` | trigger, the summary request, the history afterwards |
| `memory.md` | none between runs; what persists |
| `harbor.md` | install, run, env, what our wrapper changes |
| `drivers/` | the offline capture scripts and the synthetic turn |

## What Kimi Code sends (short)

One streamed Chat Completions request per step: `{"model","messages","tools","stream":true,"stream_options":
{"include_usage":true},"prompt_cache_key":"session_<uuid>","reasoning_effort":"high"}`, no `max_tokens`. An 8.3k-char
system prompt (template with cwd, listing, AGENTS.md, built-in skills), then the task and two `<system-reminder>`
user messages (date, auto permission mode) as separate string messages; 26 tool schemas of 79 KB (most of the 21k
fixed tokens). History is append-only: assistant turns with the reasoning under the key it arrived with and the
model's **raw** argument text; tool results rendered with an error status line and, for Bash/Glob/Grep/Agent/FetchURL,
the measured `Wall time`. No side calls besides subagents and compaction; nothing after the last reply.

## Rebuild notes (for phase 2)

**What will be hard:**

1. **Arguments go back verbatim.** Neither of Fausth's two forms: `model_order` would turn KIT's
   `{"command": "ls"}` into `{"command":"ls"}`, `sorted_ascii` would also sort. A third form (the model's text as
   received) is needed, and the replay must feed the recorded raw text (Fausth's `raw` already carries it, §9.4).
2. **Measured wall time in tool results** (`Wall time: 0.058 seconds`): the bytes depend on how long the tool ran.
   A replay can take it from the recording (the tool stub returns the recorded duration); a live rebuild produces its
   own times, so a live copy is token-identical only up to these numbers.
3. **The reasoning field is chosen per message by what the endpoint sent** (`reasoning` on the board's HF route,
   `reasoning_content` on KIT). Fausth's Chat Completions adapter always writes `reasoning_content`, which is right for
   KIT but not in general.
4. **`prompt_cache_key` = the session id**, a random UUID per run in every body: host-supplied (from the recording
   in replay).
5. **Separate user messages** at the start (task, then two reminders, never merged): Fausth merges consecutive user
   contributions with `"\n\n"` (§9.3). The reminders could be `session_start`/`user_prompt` `add_context`, but they
   would merge into the task's message. Wire or spec.
6. **Compaction** keeps the user messages verbatim (as many as fit), then a summary user message with a fixed prefix
   and a footer naming the session's `wire.jsonl` path; the summary request is the main conversation plus an
   instruction user message with `max_tokens` = min(window, 131,072).
7. **Subagents** (`Agent`, `AgentSwarm` with dozens in parallel): Fausth `core_spawn` (§10) covers a child with its
   own prompt and tools; the swarm's parallel fan-out and the subagent role prefix inside the parent's template are
   the parts to check.
8. Size: 26 tool schemas (79 KB) to carry in the harness file, several with long descriptions; mechanical.

**Existing rows in `docs/gaps.md` it adds to:**

| Row | How Kimi Code adds to it |
|---|---|
| Compaction shapes beyond "one user message + newest n" (pi gap 7, Hermes D4) | kept user messages (not the newest n of all messages) + a summary user message with prefix and footer; summary request = full main request + instruction message with `max_tokens`. **Fourth shape** (with Qwen's) |
| A hook on the reply before its calls run (pi `afterAnswer`, Hermes D3) | a `length` stop re-sends the identical request (board); a call without an id gets a UUID |
| Host values in the prompt (pi gap 6, Hermes D6) | cwd, the cwd tree (Kimi's own two-level format), AGENTS.md files with `<!-- From: … -->`, the ISO date in a reminder message, `prompt_cache_key` |
| Call ids rewritten by the harness (Hermes D5) | sanitise to `[A-Za-z0-9_-]`, ≤64 chars, `_2`… on collisions; KIT's ids pass unchanged, so a stand-in in the host is enough |
| Repair arguments before the schema check (pi gap 4, Hermes D2) | the opposite: no repair at all; unparseable text runs as `{}` and goes back unchanged |

**New rows (proposals, not entered in `docs/gaps.md`):**

| Need | Kimi Code | Stand-in meanwhile | Proposal |
|---|---|---|---|
| **A third `argument_text` form: verbatim** | sends back the arguments string exactly as the model streamed it | host rewrites the argument text in the wire from the recording | `argument_text: verbatim`: the response call's `raw` as is; for a call without `raw`, the `model_order` text. Backed by the board trial's six requests (raw text, byte-exact) and, once recorded, KIT's spaced arguments |
| **Tool results that carry the measured run time** | `Wall time: <s> seconds` on timed tools | tool stubs return the recorded text; live: own timings | none in the spec (it is the tool's output); note in the harness file that `Bash`'s result starts with the wall time, and let the tool pack produce it |
| **Reasoning field as received** | each think part goes back under the field it came in | adapter option in the host wire | Chat Completions adapter `reasoning_key: as_received \| reasoning_content \| reasoning` (Hermes sends both, pi sends what arrived, Kimi what arrived per part): three harnesses now, worth a line in §9 |
| **Several user messages in a row, not merged** | task, date reminder, permission reminder | host splits in the wire | an `add_context` option `separate: true` (its own user message), or keep it in the wire |
| **A per-run request field** | `prompt_cache_key: session_<uuid>` | host wire adds it | none (a provider extra, out of scope per §9) |

## For the user

- **Effort, window, capabilities:** the conservative setup is Harbor as shipped plus `config.toml` `[thinking] enabled
  = true, effort = "high"` (what the board did). That leaves the window at 262,144 (compaction at 212,144; KIT's GLM
  window is larger), no `max_tokens`, and 26 tools with `ReadMediaFile`. My recommendation: as shipped plus the effort.
- **Version:** 2.2.0 is the board's; 2.8.0 is current. Not compared here.
- **Wall times make live copies differ** in a few tokens per timed tool call; replays are unaffected if the tool stubs
  return the recorded text.

## Not verified

- No live run; the board's byte counts and its `wire.jsonl` are the external checks (no bodies beyond those).
- The compaction request and the post-compaction context (no offline trigger found).
- The length-stop re-send, retry timing, overflow recovery.
- Subagent and AgentSwarm requests.
- Tool output formats of Read, Edit, Glob and the task/goal/cron tools.

## Corrections (phase 2, 2026-11-26)

Running Kimi's whole loop offline with a scripted model (`harnesses/kimi-code/2.2.0/checks/`, sockets blocked, shell
commands faked) corrected three points above; details in `harnesses/kimi-code/2.2.0/NOTES.md`, "Research
corrections":
- **Arguments are not sent back verbatim.** Kimi's context stores each call's arguments as `JSON.stringify` of the
  parsed value (`agent/contextMemory/loopEventFold.ts`), so KIT's `{"command": "ls"}` goes back as
  `{"command":"ls"}` (Fausth's `model_order`); empty or unparseable text as `{}`. The injection method of §Method
  bypassed that step, and the board's compact HF arguments couldn't show it. Rebuild note 1 and the "third
  `argument_text` form" row above don't apply to Kimi.
- **Every request passes the context projector** (`agent/contextProjector/projection.ts`): blank text parts dropped,
  vacuous replies dropped, user-origin messages joined, tool results paired with their calls in the executor's call
  order (rejected calls before an unknown tool's).
- **Empty and thinking-only replies are retried unchanged** (`human/llm/empty-response.ts`, `retry.ts`): the likely
  source of the board's identical re-sends after `length`. A `length` stop with text ends the turn.
- **Compaction verified** (the "Not verified" item): texts as in this folder; after it come a continuation reminder
  and the date and permission reminders again; an empty or cut-off summary drops the oldest message and asks again.
- **Subagent requests verified** (`coder`): the main prompt plus the role block, 19 tools, a third reminder, the
  parent's `prompt_cache_key`.
