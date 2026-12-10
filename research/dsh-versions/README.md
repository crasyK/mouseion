# DeepSeek Harness (dsh) 0.2.2-rc.1: the model-facing layer

Phase 1 of Mouseion's round-3 entry (`docs/briefs/new-entry.md`), done 2026-11-26 from source and the npm packages,
offline. Scope: what dsh sends to the model endpoint (and anywhere else) in a headless single-task run, Terminal-Bench,
an OpenAI-compatible Chat Completions endpoint, started the way our own Harbor wrapper will start it (`harbor.md`; Harbor
0.27.0 has no dsh adapter). No dsh agent loop ran against an endpoint, no model was called, no tool ran.

## Sources

**Canonical repo:** https://github.com/deepseek-ai/deepseek-harness (pnpm monorepo of ~330 packages: `apps/cli` is the
`dsh` launcher, `packages/*/*` the plugins; dsh is built on the Cordis plugin framework, and a "profile" is a stack of
plugin-bundle patch layers).

| Item | Identity |
|---|---|
| Git tag `dsh-v0.2.2-rc.1` | commit `66491b05e3f05ad35bcdd4f6cd7ed26041d9e3db` (2026-11-04 15:54 +08:00, "Merge pull request #7870 … release-dsh-0.2.2-rc.1") |
| npm `@deepseek-ai/dsh@0.2.2-rc.1` | published 2026-11-04 09:20 UTC; tarball sha256 `ad21968aed0337a326b853507a23b30eacbbec4d67ab07f3b6fde69b75b19cd6`, integrity `sha512-ijR9UEVYkG15Q/Q79JzvzLBzQOQfc63VLr9n6flpwHPhr5IKn2UxthnSoto/P9l7qGd7pPvI1Ra6TW7LH3oKpg==`; `bin` `lib/bin.js`; `engines.node >=24.9.0` |
| Not a bundle | the CLI is ~330 separately published `@deepseek-ai/dsh-*` packages at `0.2.2-rc.1` (readable ESM with comments), plus third-party ranges resolved by npm at install time. Installed here with `npm install --ignore-scripts` (Node 24.22.3): 654 packages, tree in `drivers/npm-ls-2026-11-26.txt` |
| The LLM layer | `@deepseek-ai/dsh-llm-pi-ai@0.2.2-rc.1` (integrity `sha512-druY5fR7…34A==`, `lib/index.js` sha256 `1a3ae58f…ae8a`) depends on **`@earendil-works/pi-ai` `^1.3.0`** (a caret range): resolved to **pi-ai 1.6.1** (with `openai` 7.59.0) on 2026-11-26. The board's install on 2026-11-09 09:37 UTC got pi-ai **1.5.0** (`openai` 7.19.0) |
| Repo pins (not shipped) | the monorepo builds against pi-ai **1.3.0 with a pnpm patch** (`patches/@earendil-works__pi-ai@1.3.0.patch`: drops per-delta `parseStreamingJson`, adds Gemini `thought_signature` replay). pnpm patches are not published: an npm install runs **unpatched** pi-ai |
| Harbor | `harbor==0.27.0` has **no** dsh adapter |
| The board | dsh 0.2.2-rc.1 is the Harness Leaderboard's version; its `HFDeepSeekHarness` (`hlb/harbor_ext/agents.py`, read in the 2026-11-25 scratchpad) and its wiring (`hlb/wiring.py`) |
| Ground truth | board trial `20261109-093711-glm-5-3-flash-full-low-bfde/…/regex-log__u9g6RMp` (GLM-5.3-Flash via the HF router, effort low): dsh's own session log (`session.v4.jsonl.zstd`: system message, user messages, request header with tools, title request, every assistant message with reasoning and raw arguments, tool results), `hlb-meter.jsonl` (byte counts). Local copy in `data/board-samples/` (git-ignored); raw board data is not republished here |

Newer prereleases exist (0.2.2-rc.2 … rc.5, 0.2.3-alpha.2 by 2026-11-25; npm `latest` = rc.5); this entry pins the
board's rc.1. There is no stable release.

## License

MIT (repo `LICENSE`; every package's `package.json` `"license": "MIT"`). The prompt and tool texts in this folder are
DeepSeek's; keep this notice with them:

```text
MIT License

Copyright (c) 2026 DeepSeek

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

pi-ai (inside dsh's wire path) is MIT, "Copyright (c) 2025 Mario Zechner" (`../pi-versions/README.md`). The repo also
ships `THIRD_PARTY_NOTICES.md`.

## Method

As for Kimi Code (`../kimi-code-versions/README.md` §Method), with the shared `drivers/capture-preload.mjs`:

1. **`dcap.sh`** runs the installed `@deepseek-ai/dsh/lib/bin.js` under Node 24.22.3 with the board's argv
   (`headless --patch <p> --json --permission-mode danger-full-access -- <task>`), `env -i` with a scratch `HOME`,
   `DSH_HOME` and empty cwd, stdin `/dev/null`. dsh reaches the model through pi-ai's OpenAI SDK and the global `fetch`,
   which the preload replaces with a recorder answering 404; every other TCP/UDP/DNS route is blocked and logged. dsh
   does not retry a 404 (`PI_AI_ERROR`, non-retryable), so it exits after its first step: no reply is processed, no
   tool runs. Nothing else was attempted (no blocked connection, no telemetry, no probe, no model list).
2. **Later requests**: dsh resumes a stored session with `--session-id`. `dsh-cut.py` cuts the board's session log after
   step K−1 (header cwd rewritten to the scratch cwd; `zframes.sh` writes one zstd frame per line, the v4 layout), dsh
   resumes it with a new task, and its own builder writes request K plus the appended task (and a runtime-context
   snapshot if it changed); `dstrip.py` removes those and counts bytes. `dsh-synth.py` builds the synthetic turn of
   the example the same way.
3. Variants: `AGENTS.md` + git repo + files in the cwd; the Mouseion patch (KIT model id, effort high, no limits);
   pi-ai swapped to 1.5.0 and 1.5.2 in copies of the install; no `compat` override. `dsh-write-artifacts.py` writes
   this folder's files with placeholders.

## Verification against the board

| Item | Check | Result |
|---|---|---|
| Request 1 (main) | board patch (route `hlb`, model `zai-org/GLM-5.3-Flash:zai-org`, window 1,048,576, max 131,072, effort low, input text+image, web search off), cwd → `/app` | **23,714 bytes = meter 23,714** |
| Title side call | same run | **1,882 bytes = meter 1,882** |
| Requests 2–6 | board session cut after step K−1, resumed, appended messages removed | **36,746 / 38,445 / 39,729 / 40,520 / 42,690 = meter**, all five |
| pi-ai version | requests 1, title and 6 with pi-ai 1.5.0 and 1.5.2 swapped in | **byte-identical** to 1.6.1 (with `compat.supportsDeveloperRole: false`) |
| System prompt, tools | vs the session log's `system/message` and `request/header` | identical (23 tools, same order) |

Byte equality over six main requests (reasoning, a write, an invalid call, a failed command, long outputs) and the
title call makes it very unlikely that a rule in `request-assembly.md` is wrong for this path. Byte content beyond
the session log was not available (the meter keeps no bodies).

## Files

| File | What |
|---|---|
| `system-prompt-0.2.2-rc.1.txt` | the system prompt (2,377 chars for `kit.glm-5.3-flash`); placeholder `${MODEL}` |
| `first-messages-0.2.2-rc.1.txt` | the user messages of the first request: task, optional AGENTS.md reminder, runtime-context snapshot |
| `prompt-assembly.md` | sections, order, sources, runtime context, AGENTS.md, what is absent |
| `tools-0.2.2-rc.1.json` | the `tools` array as sent: 23 tools, alphabetical, 19,533 bytes compact; pretty-printed |
| `request-assembly.md`, `example-request-0.2.2-rc.1.json` | body, messages, reasoning, arguments, max tokens, headers, retries; the first request, a synthetic second turn and the title request (Mouseion setup) |
| `pi-shared.md` | **what dsh shares with pi 1.5.2's request path and what it changes** (for starting the rebuild from pi's) |
| `tool-results.md` | bash/read/write/edit wordings, caps, spill, pruning, reminders, errors |
| `side-calls.md` | the title call, compaction, subagents, retries; telemetry |
| `compaction.md`, `memory.md` | trigger, pruning, summary request, checkpoint; no memory between runs |
| `harbor.md` | what our own wrapper must do (install, command, patch, env, home dirs) |
| `drivers/` | the offline capture scripts, patches, the resolved npm tree |

## What dsh sends (short)

One streamed Chat Completions request per step, built by **pi-ai's own `openai-completions` module** (the same code pi
1.5.2 bundles): `{"model","messages","stream":true,"stream_options":{"include_usage":true},"store":false,
"max_completion_tokens","tools","reasoning_effort"}`. The system prompt is short (2.4k chars: identity, persona with
the model id, one or two lines per tool); then the task and a "Current runtime context" user message (cwd, file
policy, approval policy; an AGENTS.md reminder goes between them). 23 tools of 19.5 KB, alphabetical. History is
append-only: assistant turns with reasoning sent back under the field it arrived in (or as `reasoning_details`), tool
arguments re-serialised from the parsed object, tool results as dsh's tool renders them. Alongside the first request a
**title request** (fixed system prompt, the task as JSON, `max_completion_tokens` 4096, effort `low`). No date, OS,
git or listing anywhere. Compaction only past 80 % of its assumed 1,000,000-token window or after the endpoint rejects a
request as too long.

## Rebuild notes (for phase 2)

Start from pi 1.5.2's TypeScript runner and wire (`harnesses/pi/1.5.2/`): the request serializer is literally the same
module (`pi-shared.md`). What changes is everything above it.

**What will be hard:**

1. **The tool pack and its texts.** 23 tools with dsh's own schemas and renderers (bash with `[exit code: N]` markers,
   background promotion after 60 s, the `[output truncated; full output: …]` notice; read/write/edit in an
   OpenCode-style `<path>/<type>/<content>` envelope; jobs, goals, todo, skill, web_fetch, subagent, subagent_fork,
   workflow, working_directory, read_image). Stubs are fine for replay; their texts must be exact in live mode.
2. **The runtime-context user message** after the task, re-sent only when its rendered text changes ("supersedes
   earlier snapshots"); Fausth would need a host-supplied user contribution that is separate from the task (not
   merged, §9.3) and stateful.
3. **Validation errors** come from dsh's own validator (`Error: invalid arguments: missing required property
   "description"`), not pi-schema's: a new message catalogue.
4. **`max_completion_tokens`** = pi-ai's clamp of the configured or default max (128,000) against a **character
   estimate** of the whole context (dsh hands pi-ai zero usage for every replayed assistant message), not pi's
   usage-based estimate. Inert below ~85 % of the window; needed for an exact live copy near the window.
5. **The title side call** (§13.1 binding) with effort `low` while the main call runs at the route's effort, sent
   concurrently with request 1.
6. **Compaction** (`compaction.md`): tool results pruned in place (head 4,096 + marker + tail 1,024 chars) before a
   summary; the summary request carries only the system message and the span being compacted, plus the tools; the
   span is replaced by one user message of a preamble, `<compacted-summary>`, the summary, `</compacted-summary>`
   concatenated without separators. After an overflow rejection the retained tail is 0.
7. **Repeated-call reminders** (3, 5, 8 identical consecutive calls) and job-completion notices are injected as extra
   user context between steps.
8. **Install-time drift:** the pi-ai and OpenAI SDK versions come from caret ranges at install time; bodies are
   identical across pi-ai 1.5.0/1.5.2/1.6.1 for this setup only because the developer role is pinned off (`harbor.md`).

**Existing rows in `docs/gaps.md` it adds to:**

| Row | How dsh adds to it |
|---|---|
| Compaction shapes beyond "one user message + newest n" | summary over the compacted span only (system + span + instruction, tools kept), span replaced in place by a framed user message, newest ≈16 % of the message budget kept (0 after an overflow); tool results pruned in place first. Another shape |
| Host values in the prompt | `{{model}}` in the persona line; cwd in the runtime-context message (not the system prompt); AGENTS.md as a `<system-reminder>` user message |
| A hook on the reply before its calls run | a `length` stop ends the turn without running the reply's calls; an empty reply is retried (`EMPTY_RESPONSE` is a retryable code) |
| Repair arguments before the schema check | unparseable arguments run as `{}` (pi-ai parse) and go back as `"{}"`; the schema check reports the violations (`invalid arguments: …`), no coercion |
| Check after the last reply | none needed: the title call runs at the start; nothing follows the last reply |
| Engine texts with JSON-escaped values; the host's text for any engine failure | its own error texts (`Error: invalid arguments: …`), empty results `(no output)` |

**New rows (proposals, not entered in `docs/gaps.md`):**

| Need | dsh | Stand-in meanwhile | Proposal |
|---|---|---|---|
| **A separate, stateful context message after the user's task** | the runtime-context snapshot follows the task as its own user message and is re-sent only when its text changes | host adds it in the wire | a `session_start` / `pre_request` `add_context` with `separate: true` and `dedupe: last` (send again only if the text differs from the last one sent); joins Kimi Code's "several user messages in a row" row |
| **Per-call effort on side calls** | title at `low` while main runs at `high` | the title binding's own harness file sets its effort | none if §13.1 bindings already take their own `reasoning_effort` (check); otherwise a binding-level override |
| **A reply limit computed from the request** | `max_completion_tokens` = min(max, window − estimate − margin), estimate by characters | host computes it in the wire (pi-ai's own function) | none (provider extra); note in the harness file |
| **Pruning old tool results in place as a compaction stage** | head/tail cut of every tool result over 8,192 chars, then summary | host | a `compaction` stage `prune_tool_results: {threshold, head, tail, marker}` in the compaction hook's decision; pi-like harnesses (OpenCode's pruning) may share it |

## For the user

- **pi-ai version (install-time drift).** dsh's npm install resolves pi-ai `^1.3.0` to whatever is newest: 1.5.0 on the
  board's day, 1.6.1 now. Request bodies are byte-identical across 1.5.0, 1.5.2 and 1.6.1 *if* the route sets
  `compat.supportsDeveloperRole: false` (as the board did); without it 1.5.x sends the system prompt as `developer`
  and 1.6.x as `system`. Options: (a) install as shipped (newest pi-ai) with the compat flag and record `npm ls`;
  (b) pin pi-ai 1.5.2 (our pi rebuild's version) with npm `overrides` in a local prefix. **Recommendation: (a)**, the
  conservative choice (what an npm user gets); the recording's `install.txt` pins what ran.
- **Limits.** As shipped for an uncatalogued model: window 1,000,000, `max_completion_tokens` 128,000 on every main
  request, pressure compaction only past 800,000, so compaction happens only after KIT rejects a request (the board's
  pattern on its 262k routes). Alternative: declare KIT's window (pi's run used 200,000): threshold 134,464 tokens.
  **Recommendation: as shipped** (as for Kimi Code), unless a smoke trial shows KIT refusing 128,000.
- **Effort** needs `reasoningEfforts` declared on the model: without it dsh treats the model as non-reasoning and a
  route effort fails the run (`UNSUPPORTED_REASONING_EFFORT`).
- **Version:** rc.1 is the board's; rc.5 is npm `latest`. Not compared here.

## Not verified

- No live run; the board's byte counts and session log are the external checks.
- The compaction request and post-compaction context (no offline trigger; code read only).
- The reminder and job-notice message shapes (code read; not rendered offline).
- Subagent and workflow requests (their prompts and tool sets).
- Behaviour on KIT's real stream (reasoning field name, usage chunk, stop reasons) beyond pi-ai's documented parsing.
