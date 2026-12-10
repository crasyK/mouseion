# Gemini CLI 0.71.1: the model-facing layer

Phase 1 of Mouseion's round-4 entry (`docs/briefs/new-entry.md`), done 2026-11-26 from source and the shipped npm
bundle, offline. Scope: what Gemini CLI sends to the model endpoint (and anywhere else) in a headless single-task run
as Harbor 0.27.0 starts it (`gemini --yolo --model=<alias> --prompt=<task>`), Terminal-Bench. Gemini CLI speaks only
Google's **generateContent** API, so this folder also writes down the exact request and response formats the
recording proxy must translate to and from Chat Completions (`docs/plan-automation.md` §3 step 7). No Gemini agent
loop ran, no model was called, no tool ran.

## Version (for the user to confirm or move)

Gemini CLI is not on the Harness Leaderboard, and the plan fixes versions when a round starts. Pinned here: **the
latest stable release on 2026-11-26, 0.71.1** (npm `latest`, 2026-11-24 03:57 UTC; `preview` is 0.72.0-preview.0,
`nightly` 0.71.0-nightly.20261124). The survey's version is the same.

## Sources

**Canonical repo:** https://github.com/google-gemini/gemini-cli (monorepo; the CLI is `packages/cli`, the harness
`packages/core`; the bundle also carries `@google/genai` 1.30.0, the SDK that writes the wire).

| Item | Identity |
|---|---|
| Git tag `v0.71.1` | commit `7059de513d5987eba0f3a89932ff5cb8d66aa8f0` (2026-11-24 03:42 UTC, "chore(release): v0.71.1"; lightweight tag) |
| npm `@google/gemini-cli@0.71.1` | tarball sha256 `3381cebd8a58b43ab161fd9302d5b1f097ab2eb010278176e8afd3533d1c98bc`, shasum `a46ea50ed0b9875ae51f41ffaba9fe969a3cea28`, integrity `sha512-FYDTjU+9BFPYKBcFS3vCjJol8pFyV0iHVigUNr2wZqk4vYNFgacGB5ubyrySFGM5jWxCK+1EFdcDJiEQjNomaw==`; 473 files, `bin: bundle/gemini.js`, `engines.node >=20`, no runtime dependencies (esbuild bundle, names kept) |
| Bundle files used | `bundle/gemini.js` sha256 `ff83fe9c1188aae0835d12cc70a29954dfb9430cd34a9571e61eafde7325982e`; the core lives in four identical-size chunks (`chunk-4UW3VJTT.js` and siblings, 17.5 MB each) |
| Harbor | `harbor==0.27.0` (Apache-2.0), adapter `harbor/agents/installed/gemini_cli.py` (sha256 `e80019538b90ecf37d81c5c503156c5fa2da839056e9632d933948b52c9fd7a0`) |
| Ground truth | none on the board (Gemini CLI is not a board harness); the offline captures below are the only bytes |

## Licence

Apache-2.0 (`LICENSE` identical in repo and npm, sha256 `58d1e17f…99d8bd`; no `NOTICE` file). Source files carry
`Copyright 2025 Google LLC` / `SPDX-License-Identifier: Apache-2.0` (newer ones 2026). The prompt and tool texts
copied into this folder are Google's, under Apache-2.0; keep this notice with them:

```text
Copyright 2025 Google LLC

Licensed under the Apache License, Version 2.0 (the "License"); you may not use this file except in compliance
with the License. You may obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
Unless required by applicable law or agreed to in writing, software distributed under the License is distributed
on an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
```

## Method (offline)

`drivers/` (paths point at the 2026-11-26 session scratchpad):

1. **`netjail.c` + `stub.py` + `capture.py`** (from Grok Build's research): the shipped `bundle/gemini.js` runs under a
   seccomp filter that refuses every non-loopback `connect`/`send*` and every DNS query (logged); `stub.py` on
   `127.0.0.1` records each request (request line, headers in order, raw body) and **holds model requests open
   without replying**; `capture.py` kills the process a few seconds after the first model request.
2. **`gcap.sh`**: Harbor 0.27.0's exact setup (`harbor_cmd.py` printed it): `~/.gemini/settings.json` as Harbor writes it
   (`harbor-settings.json`: auth `gemini-api-key`, the effort alias `runtime-kit.glm-5.3-flash-high` with
   `thinkingLevel: HIGH`, skills on), env `GEMINI_CLI_TRUST_WORKSPACE=true`, `GEMINI_API_KEY`, `GOOGLE_GEMINI_BASE_URL`,
   argv `--yolo --model=runtime-kit.glm-5.3-flash-high --prompt=<task>`, stdin `/dev/null`, `env -i`, scratch `HOME` and
   an empty scratch cwd (or a small git repo for the variant).
3. **Later requests and side requests** (`patch-gemini.py`, `gcap-hook.mjs`): a copy of the bundle with one hook line at
   the start of `GeminiClient.processTurn` and a switch on the compression check. The hook appends synthetic turns to
   the chat's **own** history (`chat.setHistory`) and replaces the request with function responses, so Gemini CLI builds
   request 2 itself; with `forceCompress` it runs its own compression (the stub answered the two non-streaming
   compression requests with a canned `<state_snapshot>` text, `--reply-if`; never a main-loop request, no tool ran);
   with `loopCheck` it calls its own `checkForLoopWithLLM`.
4. **`gemini-write-artifacts.py`** writes this folder's files; scratch paths become `${CWD}`/`${HOME}`/`${PKG}` in the
   placeholder files and `/app`, `/root`, `/root/.nvm/versions/node/v22.X.Y/lib/node_modules/@google/gemini-cli` in the
   example JSON.

## Files

| File | What |
|---|---|
| `system-prompt-0.71.1.txt`, `-git.txt` | the `systemInstruction` text (headless, YOLO, 15 tools, two built-in skills); git variant adds `# Git Repository`. Placeholders `${HOME}`, `${PKG}` |
| `first-user-message-0.71.1.txt`, `-files.txt` | the `<session_context>` part (empty cwd; cwd with files and `.git`). `${DATE}`, `${HOME}`, `${CWD}` |
| `prompt-assembly.md` | sections, gating, host values, what moves between requests |
| `tools-0.71.1.json` | the `tools` array as sent: one `{functionDeclarations: [...]}` with 15 declarations in registry order, `parametersJsonSchema` |
| `request-assembly.md`, `example-request-0.71.1.json` | URL, headers, body keys and order, part key order (the SDK's), history, ids, thought signatures, streaming response format, retries; seven captured requests (first, second, no-effort, compression ×2 + after, loop check) |
| `tool-results.md` | `functionResponse` envelopes, per-tool texts, truncation, masking, collapsing |
| `side-calls.md` | loop check, compression, next speaker (off), routing (bypassed), web tools, telemetry |
| `compaction.md`, `compression-prompt-0.71.1.txt` | the state-snapshot compression, its trigger and why it almost never fires headless; masking and collapsing |
| `memory.md`, `loop-detection-prompt-0.71.1.txt` | GEMINI.md/MEMORY.md tiers (nothing in a fresh trial), auto-memory off headless |
| `lineage-qwen.md` | what Qwen Code 0.25.2 kept from Gemini CLI and what each side changed since |
| `harbor.md` | install, settings, command, what our wrapper must change |
| `drivers/` | the offline capture scripts |

## What Gemini CLI sends (short)

One streamed request per step: `POST <GOOGLE_GEMINI_BASE_URL>/v1beta/models/kit.glm-5.3-flash:streamGenerateContent?alt=sse`,
header `x-goog-api-key`, body `{"contents","systemInstruction","tools","generationConfig"}`. A 30.2k-char system
instruction; the first user content has two text parts (`<session_context>` with date, OS, temp dir, workspace and a
directory tree; the task); 15 function declarations; `generationConfig: {"thinkingConfig":{"includeThoughts":true,
"thinkingLevel":"HIGH"}}` under Harbor's effort alias (no temperature, topP, topK, maxOutputTokens). Model turns go back
**without their thoughts** but with `thoughtSignature: "skip_thought_signature_validator"` on each turn's first
function call; tool results are `functionResponse` parts `{id, name, response: {output}}` in one user content. Side
requests to Gemini model names (`gemini-3-flash-preview` loop check from turn 30; compression to
`gemini-3.1-pro-preview-customtools`) and the web tools; Clearcut telemetry to `play.googleapis.com` every run.

## Rebuild notes (for phase 2)

**What will be hard:**

1. **A second wire format.** The rebuild's wire speaks generateContent (URL with the model in the path, `contents`/`parts`,
   `systemInstruction`, `functionDeclarations`, `generationConfig`) with the SDK's key orders (`request-assembly.md` §3).
   The recorder sees these bytes before translation, so the rebuild must produce them, not Chat Completions. The SSE
   reply the CLI parsed was written by our proxy, so the replay feeds the proxy's translated chunks.
2. **History rewrites in the request, three kinds:** (a) thoughts dropped from every model turn, synthetic
   `thoughtSignature` added to each turn's first function call, empty-text keys stripped, `<name>__` id prefixes
   removed, consecutive same-role contents merged; (b) **tool-output masking** once prunable tool outputs pass 30k
   estimated tokens beyond a 50k protected window: old outputs replaced by a `<tool_output_masked>` snippet naming a
   saved file with a **random suffix** (`Math.random`); (c) **collapsing** of older function responses to 2 KB once the
   history passes 256 KB, sparing the last 3 tool turns and 64 KB of retrieval tools. All three are deterministic except
   the masked file names, which only a recording can supply.
3. **Ids the proxy decides.** Gemini's `functionCall.id` is optional. If the translated reply carries no id, the CLI
   writes `call_<Date.now()>_<n>` into history and sends it back: a timestamp in the wire. The proxy should always set
   the id (the Chat Completions `tool_calls[].id`); then the rebuild keeps provider ids as Fausth §7 wants.
4. **Side requests with other model names** that fail at KIT unless the proxy or the settings map them (`side-calls.md`).
   As shipped they are part of the wire and must be reproduced as failing requests with no effect.
5. **Retry and nudge paths:** a reply with only thoughts, no text and no call, or no finish reason is an
   `InvalidStreamError`: the request is re-sent (up to 4 attempts) with a `[System: …]` nudge appended to the last user
   turn; KIT/GLM thinking-only replies make this likely. A request without response headers for 60 s is re-sent
   identical (observed: 66 s).
6. **Host values:** date in the user's locale (`Thursday, November 26, 2026`), OS, `~/.gemini/tmp/<project slug>`, the
   workspace path and a directory tree of up to 200 entries (Gemini's `getFolderStructure` with ignore rules), the npm
   install path inside two skill `<location>`s (depends on the nvm Node version), the memory paths, the git section,
   GEMINI.md files; headers carry a per-install UUID (`x-gemini-api-privileged-user-id`) and the Node version.
7. **`@` in the task** is processed as file inclusion (`handleAtCommand`) before the first request; a task with `@path`
   text can change the first user content (not traced in detail).

**Existing rows in `docs/gaps.md` it adds to:**

| Row | How Gemini CLI adds to it |
|---|---|
| Compaction shapes beyond "one user message + newest n" (pi gap 7, Hermes D4) | a **summary + probe** pair of requests, then `[session_context + summary (user), "Got it. Thanks for the additional context!" (model), kept tail]`; the split point can only be a plain user turn, so headless it almost never fires (`compaction.md`) |
| A hook on the reply before its calls run (pi `afterAnswer`, Hermes D3, mini M1, OpenCode O5) | thinking-only / empty / no-finish replies re-sent with a nudge text appended to the last user turn; malformed-call finish reasons retried |
| Host values in the prompt (pi gap 6, Hermes D6, OpenCode O7, mini M4) | locale date, temp dir, workspace tree, install path in skill locations, memory paths; a per-install UUID header |
| Call ids rewritten by the harness (Hermes D5, OpenCode gap 2) | `<name>__<id>` inside, stripped on the wire; `call_<timestamp>_<n>` when the reply has no id; `synth_<name>_<hash>` on `setHistory` |
| Check after the last reply (pi `afterRun`) | none: nothing after the last reply in headless mode (session summary and auto-memory are interactive/ACP only) |
| Calls left out of later requests (Hermes D8) | not left out, but **thoughts** are left out of every model turn (Fausth renders reasoning per `reasoning_replay`; `none` fits if that drops it from the wire) |
| Engine texts with JSON-escaped values (OpenCode O3) | errors go back as `{"error": "<message>"}` inside `functionResponse.response`, not as text |

**New rows (proposals, not entered in `docs/gaps.md`):**

| Need | Gemini CLI | Stand-in meanwhile | Proposal |
|---|---|---|---|
| **A non-Chat-Completions wire** (generateContent; also Responses for Codex, Messages for Claude Code) | the whole request | the runner's `wire` module writes generateContent from the engine's neutral request | none in the spec: a wire is host code (§ wire is outside Fausth); record it as the first entry whose wire is not OpenAI-shaped, and share one `wire_gemini` across Gemini CLI and Antigravity |
| **Request-time rewriting of old tool results** (with Grok Build's pruning) | masking (random file name) and collapsing (2 KB previews) | host rewrites `contents` per request from the recording | Grok Build's proposed `pre_request` decision that rewrites earlier results, or a declared `prune:` policy; now **2 harnesses** (Grok Build, Gemini CLI) |
| **A per-part marker on replayed calls** | `thoughtSignature` on the first `functionCall` of every model turn | wire adds it | none (wire detail, like Grok's `model_id`) |
| **Side requests to a model other than the run's** | loop check `gemini-3-flash-preview`, compression `gemini-3.1-pro-preview-customtools` | bindings with a fixed model name; host passes the name | §13.1 bindings already name their harness; let a bound harness carry its own `model` (or `model: inherit`) |
| **System prompt that changes mid-run** | `[Active Topic: …]` appended when the system instruction is rebuilt (after compression or a memory refresh) | host re-renders the system prompt | none yet (rare headless) |

## For the user

- **Version:** 0.71.1 as above; move it if you want the 0.72 preview or the round's start date to decide.
- **Side calls to Gemini model names:** as shipped, the loop check (from turn 30 of a run, then every 5–15 turns), the
  compression pair, `google_web_search` and `web_fetch` ask for `gemini-3-flash-preview` / `gemini-3.1-pro-preview-
  customtools`. Through our proxy KIT will reject them. Options: (a) keep them failing (the original as shipped behind a
  non-Google endpoint; the rebuild reproduces failing requests), (b) the proxy maps every model name to the run's
  model, (c) the wrapper's `settings.json` re-points those aliases to `kit.glm-5.3-flash`. **Recommendation: (a)**,
  conservative and true to the shipped config; (b) changes what the loop check does, (c) changes the harness's config.
- **Harbor's effort alias drops the sampling defaults:** with `reasoning_effort` set, Harbor's alias sends only
  `thinkingConfig` (no `temperature: 1, topP: 0.95, topK: 64`, which a plain `--model=kit.glm-5.3-flash` would send).
  Conservative: keep Harbor's alias (effort high is the run's setting).
- **Telemetry:** Clearcut usage statistics go to `play.googleapis.com` from every trial (on by default); turning them
  off (`privacy.usageStatisticsEnabled: false`) also removes the install-UUID header from model requests. Recommendation:
  as shipped.
- **Proxy work** is the precondition for a recording run (`request-assembly.md` §7 is its checklist): generateContent
  in, Chat Completions to KIT, SSE `GenerateContentResponse` chunks back, thoughts as `thought: true` parts, function
  calls complete with ids, a finish reason on the last chunk, response headers within 60 s.

## Not verified

- No live run, no board data: every byte here comes from the bundle offline; replies and tool runs never happened.
- The translated reply format is our proxy's to define; how the CLI reacts to each reply shape was read from source
  (`geminiChat.ts` `processStreamResponse`), not exercised.
- The RipGrep variant of `grep_search` (used when `rg` is on a trusted system path) was not captured: here `rg` was
  absent, as in most Terminal-Bench images.
- `@` file inclusion in tasks, JIT context from subdirectory GEMINI.md files, the web tools' fallback paths,
  subagents (`invoke_agent`), background shells.

## Corrections from the rebuild (2026-11-30)

- **Effort after the first request.** `example-request-0.71.1.json`'s `second_request` was made inside the first turn
  (a hook in `processTurn`), so it carries `thinkingLevel: HIGH`. In a real run every later request is a new
  `processTurn` whose model config key is the resolved `kit.glm-5.3-flash`, not Harbor's alias: it falls back to
  `chat-base` (`{"temperature":1,"topP":0.95,"topK":64,"thinkingConfig":{"includeThoughts":true}}`). Checked by
  running the unpatched package (`harnesses/gemini-cli/0.71.1/checks/`, scenario s1 with Harbor's settings). The
  wrapper adds an alias named after the resolved model (`harnesses/gemini-cli/0.71.1/NOTES.md`, "For the user").
- **The LLM loop check has no `<original_user_request>` content** in a headless run (captured at turns 30 and 40); its
  contents are the trimmed last 20 stored contents with Gemini CLI's internal `<tool>__<id>` call ids, then the task
  prompt.
- **Telemetry off** changes no body byte; it drops the `x-gemini-api-privileged-user-id` header and the Clearcut
  lookups.
