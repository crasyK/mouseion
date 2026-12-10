# Prime Agent 0.10.5: the model-facing layer, diffed against pi 1.5.2

Phase 1 of a round-5 entry (`docs/briefs/new-entry.md`; `docs/plan-automation.md` §5: "what a descendant keeps and
changes, diffed against its parent's rebuild"), done 2026-11-26 from source and the released binary, offline. Scope:
what Prime Agent sends in a headless single-task run (`prime-agent -p --mode json`) as our own Harbor wrapper would
start it (no Harbor adapter), Terminal-Bench, an OpenAI-compatible Chat Completions endpoint. The binary's loop only
ever talked to a scripted stub on `127.0.0.1` under the network jail; no model was called; nothing was signed in to.

**Version (for the user to confirm):** not on the Harness Leaderboard. Latest stable on 2026-11-26: **0.10.5**
(GitHub release 2026-11-18 19:15 UTC; tag `v0.10.5` → `033eea1705c5ae953fe7cd7a5e7e7c45317e0dfe`, "release: v0.10.5
(#4092)"), as the survey said. A rolling `nightly` prerelease exists; not used.

## The headline: a pi 0.74.0 fork, ported to Rust, that keeps pi's request path and config and replaces everything the model reads

Prime Agent began as a **TypeScript fork of pi-mono** (Prime Intellect's repo was created 2026-05-08; the last commit by
pi's author in its history is `0bcaab42`, 2026-05-07 22:56 UTC, after pi's "Release v0.74.0" `1eee081e`, the same
day). Its TS releases 0.6.0–0.9.8 still shipped as `@earendil-works/pi-coding-agent` with `piConfig: {name:
"prime-agent", configDir: ".prime/agent"}` (`packages/coding-agent/package.json` at `v0.9.8`). From 0.9.9-beta it was
**ported to Rust** (crates `pa-ai`, `pa-agent`, `pa-core`, `pa-cli`, …; the crate READMEs name the TS files each one
ports); 0.10.x is the Rust port. The LICENSE says so: "This software is a port of the Prime Agent TypeScript product,
originally Copyright (c) 2025 Mario Zechner, used under the MIT License." So the family line is **pi 0.74.0 (May
2026) → Prime Agent TS → Prime Agent Rust**; our rebuilt pi 1.5.2 (November 2026) is a later sibling of the fork point,
six months on (omp's fork point, pi 0.31.1, is ten months back).

What the port kept, byte for byte where it reaches the wire: **pi-ai's Chat Completions request** (key order `model,
messages, stream, stream_options, store, max_completion_tokens, tools, reasoning_effort`, `content: null` on call-only
turns, reasoning sent back under its streamed field, tool results as `role: tool`, call ids unchanged, "Tool x not
found", pi's validation text), **pi's `models.json`** (same schema, same directory variable idea: `~/.prime/agent`),
pi's **"# Project Context"** block for `AGENTS.md`, pi's **compaction design** (a separate summary request with a
summariser system prompt and the serialised conversation, split-turn prefix summaries, `keepRecentTokens` 20000,
`reserveTokens` 16384; the texts are edited: "an AI **coding** assistant", `<conversation>` tags where pi 1.5.2 writes
`# Conversation`), and pi 0.74's **argument repair** (pi itself later dropped it: 1.5.2 sends `"{}"` and an error). What it
replaced: the whole prompt (32k chars around one tool, `python_repl`), the tools (one instead of four, with
`strict: false`), the first messages (a "harness digest" user message before the task), headers, the compaction
**trigger** (between prompts only), argument repair, and it added post-run side calls (auto-refine review and
`/refine`) and a continual-harness memory.

## Sources

| What | Pin |
|---|---|
| Canonical repo | https://github.com/PrimeIntellect-ai/prime-agent (Rust workspace `crates/pa-*`; Python kernel runtime `prime-agent-runtime/`; bundled skills `skills/`) |
| Tag | `v0.10.5` → `033eea1705c5ae953fe7cd7a5e7e7c45317e0dfe` (2026-11-18 12:39 −05:00) |
| Release archive (what was run) | `prime-agent-0.10.5-linux-x64.tar.gz` sha256 `b9f653f4c32e83a2270f0b52edea6a72c7bdbd1f7b5c3e64c55e75157094f3b3` (matches `SHA256SUMS`); executable `prime-agent` sha256 `610d957b4d5e8ff198e3b73eab85f3865fd1fccaf3483b825e130f06b2464da3` (matches `manifest.json` `executableSha256`) |
| Archive contents | `prime-agent` (Rust binary), `prime-agent-runtime/` (Python package for the kernel), `skills/` (13 bundled skills, 9 with Python packages), `models.bundled.json`, `mcp-services.bundled.json`, `LICENSE`, `THIRD-PARTY-NOTICES.txt` |
| Fork point | pi-mono at v0.74.0 + a few commits the same day (last by pi's author: `0bcaab42`, 2026-05-07 22:56 UTC); TS line ended at `v0.9.8` (`7d442aaf`, 2026-09-29) |
| Harbor 0.27.0 | no adapter |

## License

MIT (`LICENSE`, `Cargo.toml` `license = "MIT"`). GitHub shows **NOASSERTION** because the LICENSE file appends a second
notice after the MIT text (licence detectors then don't match the file): "This software is a port of the Prime Agent
TypeScript product, originally Copyright (c) 2025 Mario Zechner, used under the MIT License." Copying or quoting needs
both copyright lines (`Copyright (c) 2025-2026 Prime Intellect Ltd.` and Mario Zechner's). Release archives carry
`THIRD-PARTY-NOTICES.txt` for the Rust crates; `PHOTON-LICENSE.md` for the bundled image library.

## Method

As for omp (`../omp-versions/README.md` §Method): the release binary under the seccomp network jail (`netjail`, from
`../omp-versions/drivers/`), a scripted SSE stub on `127.0.0.1` (`sstub.py`), `env -i` with a scratch `HOME`.
`drivers/run1.sh` runs one scenario: `prime-agent -p --mode json --provider kit --model kit.glm-5.3-flash --thinking
high "<task>"`, `~/.prime/agent/models.json` from `drivers/scenarios/models.json`.

**The Python kernel.** Prime Agent's only tool runs code in a CPython kernel that it bootstraps on first start (`uv
python install 3.11`, `uv venv --managed-python`, `uv pip install` of `prime-agent-runtime`, `dill`, 12 packages it
promises the model — requests, httpx, PyYAML, tomli, python-dotenv, pandas, numpy, scipy, bs4, lxml, pydantic, tyro —
and the 9 bundled Python skills, editable). Under the jail that needs the network, so I pre-filled a scratch uv cache
(my own `uv python install 3.11` and `uv pip install` of the same packages into a throwaway venv, network to PyPI and
python-build-standalone only) and ran Prime Agent with `UV_OFFLINE=1`; its own bootstrap then completed offline
("✓ ready"). Without a kernel the first request is the same bytes (run `p1` vs `p2`).

| Run | Script | What it shows |
|---|---|---|
| `p1`, `p2` | none (held) | the first request without and with a kernel; DNS at start (only uv's, when uncached) |
| `p3` | none | `DO_NOT_TRACK=1 PI_OFFLINE=1`: same body; header order differs |
| `r2` | none | git repo + `AGENTS.md` |
| `s1` | `s1.script.json` | parallel calls, an expression value, `await bash(...)`, a file write, final text |
| `s2` | `s2.script.json` | unknown tool, malformed JSON, wrong type, a traceback, 60 KB output, `timeout`, missing `code` |
| `s3` | `s3.script.json` | 120 KB output (truncation); threshold compaction after the run, skipped as too short |
| `s4` | `s4.script.json` | a reasoning-only empty reply: the run ends, no retry |
| `s5` | `s5.script.json` | window 64000, 6 turns of 20 KB: compaction after the run (split-turn summary) + auto-refine review |
| `s6` | `s6.script.json` | as `s5` with the review approving: + the `/refine` request |

`drivers/pa-render.py` wrote this folder's files (host values as `${CWD}`, `${HOME}`, `${INSTALL_DIR}`, `${DATE}`,
`${SESSION_ID}`).

## Files

| File | What |
|---|---|
| `system-prompt-0.10.5.txt` | the `developer` message as sent (32,098 chars in `s1`), host values as placeholders |
| `first-messages-0.10.5.txt` | the two user messages before the first reply: the harness digest, then the task |
| `prompt-assembly.md` | the seven layers, model-specific additions, context files, host values |
| `tools-0.10.5.json` | the one tool as sent (977 bytes compact) |
| `request-assembly.md`, `example-request-0.10.5.json` | headers, body, messages, argument text, reasoning, retries; example bodies incl. the post-run side calls |
| `tool-results.md` | what `python_repl` returns: stdout, values, tracebacks, caps; the validation texts |
| `side-calls.md` | compaction summary, auto-refine review, `/refine`, telemetry, catalog, kernel bootstrap |
| `compaction.md` | trigger (between prompts), cut, the summary request, what replaces the history, overflow |
| `memory.md` | the continual harness (digest, refine), sessions, kernel state |
| `harbor.md` | our wrapper: install, kernel, config, command |
| `drivers/` | run script, render script, scenarios (jail and stubs shared with omp's) |

## Prime Agent 0.10.5 against the pi 1.5.2 rebuild (`harnesses/pi/1.5.2/`)

"=" means as pi. Custom `openai-completions` provider from `models.json` without `compat`, `--thinking high`.

| Part | pi 1.5.2 (rebuilt, byte-identical) | Prime Agent 0.10.5 |
|---|---|---|
| Lineage | — | pi **0.74.0** fork (May 2026), TS until 0.9.8, Rust port since 0.9.9 |
| Runtime | Node, esbuild bundle | one Rust binary (`pa-cli`) + a Python 3.11 kernel (uv-managed venv) for the tool |
| Endpoint config | `models.json` (`PI_CODING_AGENT_DIR`) | **=** schema (`providers.<id>.{baseUrl, api, apiKey, headers, compat, models[], modelOverrides}`), in `~/.prime/agent/models.json`; default model in `settings.json` or `--provider`/`--model` |
| Request stack | pi-ai 1.5.2 + OpenAI SDK 7.19 | `pa-ai` (Rust port of pi-ai), `reqwest` |
| Headers | `User-Agent: pi/1.5.2 (…)`, `X-Stainless-*` | lowercase `authorization`, **`idempotency-key: <32 hex>`**, **`x-acp-model-request-id`** (same value), **`x-pi-session-id: <uuidv7>`**, `content-type`, `accept: */*`, `accept-encoding: gzip`; no User-Agent; **the three custom headers in a random order per process** (a Rust `HashMap`) |
| Body key order | `model, messages, stream, stream_options, store, max_completion_tokens, tools, reasoning_effort` | **=** |
| `max_completion_tokens` | `maxTokens`, clamped near the window end by chars/3.5 (pi-ai ≥ 1.5.1) | the configured `maxTokens` unchanged (16384), **no clamp** (a catalog model: min(maxTokens, 32000)) |
| System role | `system` (our wrapper sets `supportsDeveloperRole: false`) | **`developer`** by default (`model.reasoning && supportsDeveloperRole`, true for a custom host); `compat.supportsDeveloperRole: false` in `models.json` gives `system` |
| System prompt | 2.5k chars: tools, guidelines, pi docs, `<cwd>` | **32.1k chars**: the `python_repl` harness (core, usage, opinionated layers), Python packages, a skills inventory (10 bundled skills with install paths), date, cwd, the **session log path with the session id**, image note, recursion state |
| First messages | the task | **two** user messages: `[harness-digest]` (continual harness state, 2.7k chars), then the task |
| User content | list of text parts | = |
| Tools | read, bash, edit, write | **one: `python_repl`** (`code`, `timeout`), `"strict": false` |
| Tool-call-only assistant turn | `content: null` | = |
| Reasoning sent back | every assistant turn, streamed field | = |
| Argument text | `JSON.stringify(parsed)` (`model_order`); malformed → stored `{}`, sent as `"{}"`, result `Invalid arguments for tool …` | `model_order`; malformed JSON **repaired** by a partial parse and run (`{"code": "print(1)"` → `{"code":"print(1)"}`), as pi ≤ 1.2.0 did |
| Wrong argument type | schema error | coerced (`"code": 5` runs `5`) |
| Validation error | pi's TypeBox text | **=** wording ("Validation failed for tool \"python_repl\":\n  - root: Required property 'code' is missing\n\nReceived arguments:\n{}") |
| Tool results | pi's tool texts | the kernel's output: stdout/stderr, then the last expression's `repr`, tracebacks; 65,536-char cap with a head/tail cut |
| Unknown tool | `Tool x not found` | = |
| Empty or reasoning-only reply | run ends | = (no retry, no nudge) |
| Compaction trigger | before each request, window − 16384 | **only at prompt boundaries** (after the run in print mode): `min(max(0.95·W, 52,769), W − maxTokens − 16384)` (200k/16384 → 167,232); mid-run only on a provider overflow (compact-and-retry once) |
| Compaction shape | separate summary request, summary as first user message + newest ~20k | **= design**, edited texts (`compaction.md`); summary request **without** `reasoning_effort`, `max_completion_tokens` 8192 |
| Side calls in print mode | none | after the run: the compaction summary when due, then the **auto-refine review** (and `/refine` if approved) |
| Memory | none | the **continual harness** (prompt notes, memories, skills, subagent specs; local and global), shown as the digest |
| Retries (HTTP) | 3 | 3, base 2000 ms, max 60 s |
| Telemetry | none | **on by default**: pseudonymous events to `https://api.primeintellect.ai/api/v1/agent-analytics/events` (none seen in our short jailed runs); off with `DO_NOT_TRACK=1`, `PRIME_AGENT_TELEMETRY=0`, `PI_OFFLINE=1` |

## What Prime Agent sends (short)

One streamed Chat Completions request per step, pi-ai's body: `{"model","messages","stream":true,"stream_options":
{"include_usage":true},"store":false,"max_completion_tokens":16384,"tools":[python_repl],"reasoning_effort":"high"}`,
headers with a per-request idempotency key and the session id. A `developer` message of 32.1k chars, then two user
messages (harness digest, task). The model works through one tool, `python_repl`, whose results are the kernel's
output. History is append-only (`content: null` on call-only turns, reasoning under `reasoning_content`, arguments
re-serialised). Nothing is compacted during the run; after the final answer, if the context is past the threshold, a
pi-style summary request, then an auto-refine review request, then (if approved) a `/refine` request go out before
the process exits. The first request is 37.6 KB (about 9–10k tokens).

## Rebuild notes

**What carries over from `harnesses/pi/1.5.2/`:** most of `wire.ts`'s body builder (same key order, `content: null`,
reasoning rule, tool results), the stream parser's rules, the compaction **machinery** (cut point, split turn; the prompt texts differ
from pi 1.5.2's and come from the Rust source), the `models.json` writer in the wrapper. With changes: the
`developer` role, `strict: false`, no clamp on `max_completion_tokens`, headers (lowercase, random order, per-request
ids), argument repair. New: the prompt and its host values (session id inside the system prompt), the digest message,
the one-tool pack (a Python kernel), the compaction trigger at prompt boundaries, the post-run review/refine bindings.

**Runner:** Rust on Fausth's Rust engine (`fausth/engines/rs/`), the third Rust entry. The runner rebuilds bytes only;
the tool pack can stub `python_repl` from the recording (its results are a real Python kernel's output).

**Rows of `docs/gaps.md` this adds to:**

| Row | Prime Agent |
|---|---|
| Repair arguments before the schema check | malformed JSON repaired and run (`{"code": "print(1)"` → `{"code":"print(1)"}`); `5` → `"5"` |
| Compaction shapes beyond "one user message + newest n" | pi's shape (`keep`, split-turn prefix summary): covered by 0.6's `keep`/`wrap` as for pi gap 7 |
| Host values in the prompt | date, cwd, **session log path with the session id**, install path of the bundled skills, recursion depth |
| Check after the last reply | **yes**: after the final answer, compaction (if due) → auto-refine review → `/refine`; all before exit |
| Argument text as the model sent it | not this one: `model_order` |
| Engine texts with JSON-escaped values | the validation text is pi's (TypeBox-style) wording |

**New rows proposed (not added to `docs/gaps.md`):**

| Need | Prime Agent | Stand-in | Proposal |
|---|---|---|---|
| **Compaction only at prompt boundaries** | the threshold is checked between prompts, not between steps; in a one-prompt run it fires after the final answer | a `stop` hook with a binding (§13.1) | a `compaction.check: prompt_boundary \| step` setting |
| **A chain of post-run side requests, each fed by the previous reply** | review → (if `shouldRefine`) `/refine` | `stop` hook + bindings (title recipe A.7), chained by the host | binding `then:` with a condition on the previous binding's parsed output |
| **Header order not fixed** | `idempotency-key`, `x-acp-model-request-id`, `x-pi-session-id` in random order per process | the recorder/replayer compares headers as a set (or the host copies the order from the recording) | none (wire) |
| **Per-request random ids in headers** | `idempotency-key` = `x-acp-model-request-id`, 32 hex, new per request | host | none (wire) |
| **A user message before the task, from harness state** | `[harness-digest]` (continual harness state) as its own user message | `user_prompt` hook `add_context` (unwrapped) | covered if `wrap: false` (OpenCode O4's proposal) |
| **Model-id-dependent prompt additions** | `model_prompts.toml`: ids matching `glm-5.3*` get `bash-over-subprocess.md`; `kit.glm-5.3-flash` doesn't match | authoring step | none; note for the wrapper (the model id is part of the bytes) |

**Argument text form for earlier calls:** `model_order` (re-serialised from the parsed or repaired object), as pi.

## For the user

- **Version:** 0.10.5 as in the survey; the stable line moves about weekly.
- **Parent:** pi **0.74.0** (via a TS fork, now a Rust port), not pi 1.5.2. The request path is pi-ai's and matches
  pi 1.5.2's rules except the max-token clamp; the prompt, tool and memory are Prime's own.
- **System role (decision):** as shipped, Prime Agent sends the prompt as `developer`; our pi recordings force
  `system` (`compat.supportsDeveloperRole: false`, the leaderboard's pi setting). Options: (a) as shipped (`developer`)
  — the conservative reading of "the harness as it is"; (b) `system`, like the parent's recordings, for a cleaner
  family diff. Recommendation: (a), unless KIT rejects `developer` for GLM (a single probe in phase 3 would tell).
- **Kernel bootstrap in the container** downloads Python 3.11 and ~300 MB of packages on first start (pandas, scipy,
  lxml, …) unless the wrapper pre-provisions it at install time (`harbor.md`): it must, or every trial spends ~30 s+
  and network on it before the first request.
- **Telemetry** is on by default; the wrapper should set `DO_NOT_TRACK=1` (the request bytes don't change).
- **Model id:** with KIT's id `kit.glm-5.3-flash` the GLM-specific prompt addition is not used; with a provider that
  names the model `glm-5.3-…` it would be.

## Could not determine (offline)

- Whether telemetry delivery happens in a run as short as a Terminal-Bench task (none was attempted in our runs; it
  is batched) — irrelevant to the model endpoint once `DO_NOT_TRACK=1` is set.
- `length` stops with reasoning only (`s4` ended at the first empty reply, so the `length` reply was never served);
  the source shows no retry nudge for either (pi's behaviour).
- Subagents (`rlm.spawn`): child sessions are separate processes with their own requests; not provoked.
- The overflow path (a provider "context too long" error → compact-and-retry) was read, not provoked.
