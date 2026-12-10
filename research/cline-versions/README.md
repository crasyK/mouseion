# Cline CLI 3.0.75: the model-facing layer

Phase 1 of Mouseion's round-4 entry (`docs/briefs/new-entry.md`), done 2026-11-26 from source, the shipped npm packages
and the shipped linux-x64 binary, offline. Scope: what the Cline CLI sends to the model endpoint (and anywhere else) in
a headless single-task run as Harbor 0.27.0 starts it (`cline -P <provider> -k … -m … --json --yolo [--thinking <e>] --
<task>`), Terminal-Bench, an OpenAI-compatible Chat Completions endpoint. No Cline agent loop ran against any endpoint,
no model was called, no tool ran.

**The answer to the plan's main question:** the 3.x CLI is a new program built on the Cline SDK (`@cline/core`,
`@cline/agents`, `@cline/llms` on the Vercel AI SDK 7), not the VS Code extension's XML-tool loop. Against an
OpenAI-compatible endpoint it sends **native `tools` with `tool_choice: "auto"`**; no tool instructions in the prompt,
no XML parsing. It maps onto Fausth's tool calls directly.

**Corrected in phase 2 (2026-11-30, the published package run offline in front of a scripted model;
`harnesses/cline/3.0.75/NOTES.md`, "Research corrections"):** no auto compaction on this route (the window of an
`openai-compatible` model is unknown; compaction is basic, without a request, after a provider overflow and at the
first text-only reply cut at the output limit); every request is rewritten by core's MessageBuilder (tool-result strings
cut at 8,000 characters, stale reads replaced); the loop guard's notice never reaches the model; empty replies and
streams without a finish reason are sent again; several result texts (unknown tool, Zod errors, failing commands, the
editor's queries) differ from what `tool-results.md` says; telemetry can be turned off (`telemetryOptOut` in
`~/.cline/data/settings/global-settings.json`). The files below are as written in phase 1.

## Version (for the user to confirm or move)

Cline is not on the Harness Leaderboard, and the plan fixes versions when a round starts. Pinned here: **the latest
stable CLI release on 2026-11-26, 3.0.75** (npm `cline` `latest`, 2026-11-21 05:31 UTC; `nightly` is the older
3.0.73-nightly.1792632285). **Harbor's adapter installs `cline@nightly` unless told otherwise**: our wrapper must pass
`cline_version=3.0.75` (`harbor.md`).

## Sources

**Canonical repo:** https://github.com/cline/cline (monorepo: `apps/cli` the CLI, `sdk/packages/{core,agents,llms,shared}`
the harness, `apps/vscode` the extension v4.1.27, unrelated here).

| Item | Identity |
|---|---|
| Git tag `cli-v3.0.75` | annotated tag object `1251ebc26344ef730bfa0fac883c02f2dc071475` → commit **`06f0ec711ea417430d552b98e7911fdac6f495a1`** (tagged 2026-11-21 05:20 UTC, "CLI v3.0.75"); same day as `sdk/sdk/v0.2.1` (→ commit `0905e828…`) |
| npm `cline@3.0.75` (Node wrapper `bin/cline`, finds the platform binary) | tarball sha256 `af993327bd5ffa017293fc0efcd19372710c722009e252fdcb63e13658a3f336`, shasum `3c6209632a17afc345d471e5d05135725f14ff63`, integrity `sha512-pPS9viwLrFN+gsepAqPo8lVv5wrjp8CzVB9UbRHwV0RbpvsrRSHxtoHoxMN2tvONuOLvTIWiEYPE3h3KWHqV0g==`, SLSA provenance attestation |
| npm `@cline/cli-linux-x64@3.0.75` (the binary: Bun 1.4.2 single-file executable, 165 MB, not stripped) | tarball sha256 `e2fee40340a2bb248830f8e2a361e4b93b148a9ed90d246e69af3627176ea96d` |
| npm SDK packages 0.2.1 (dependencies of `cline`; the binary bundles the same code) | `@cline/core` `bf8e4891…7195`, `@cline/llms` `df9fdaaf…3971`, `@cline/agents` `1b33cba4…fb1b`, `@cline/shared` `6fb6b2f0…44fc`, `@cline/sdk` `ddec7bc8…d84e` (tarball sha256, full in `drivers/README.md`) |
| AI SDK (bun.lock at the tag) | `ai` 7.0.136, `@ai-sdk/openai-compatible` 3.0.67, `@ai-sdk/provider-utils` 5.0.58, `@ai-sdk/openai` 4.0.91 |
| Harbor | `harbor==0.27.0`, `harbor/agents/installed/cline/cline.py` (sha256 `af4fe3562a477fe6bf57f2c86177a54dfe48ca9fbdb203e983941692455e7ed2`) |
| Ground truth | none on the board; the offline captures below |

## Licence

Apache-2.0 (`LICENSE` identical in repo and npm, sha256 `f704446a…f6b8`, "Copyright 2026 Cline Bot Inc."; no `NOTICE`
file; the binary package adds `THIRD_PARTY_NOTICES.txt` for Bun and bundled libraries). Texts copied here are Cline's,
under Apache-2.0; keep this notice with them:

```text
Copyright 2026 Cline Bot Inc.

Licensed under the Apache License, Version 2.0 (the "License"); you may not use this file except in compliance
with the License. You may obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
Unless required by applicable law or agreed to in writing, software distributed under the License is distributed
on an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
```

## Method (offline)

`drivers/` (paths point at the 2026-11-26 session scratchpad):

1. **The binary under the jail** (`netjail.c`, `stub.py`, `capture.py` from Grok Build's research; `ccap.sh`):
   `cline auth -p openai-compatible -k sk-DUMMY-KEY -m kit.glm-5.3-flash -b http://127.0.0.1:<port>/r/TRIAL/v1` writes
   `~/.cline/data/settings/providers.json` (no request made); then Harbor's run command with `-P openai-compatible`,
   `--json --yolo --thinking high`, Harbor's env (`PROVIDER`, `API_KEY`, `MODELID`, `CLINE_WRITE_PROMPT_ARTIFACTS=1`,
   `CLINE_PROMPT_ARTIFACT_DIR`), Harbor's `globalState.json`, scratch `HOME`, empty cwd (and a git repo with `AGENTS.md`
   for the variant). The stub records the first request and never answers; the process is killed.
2. **Later requests** (`cline-wire.mjs`): the CLI cannot resume a session headless (`--id` forces the TUI), so request 2
   was built by Cline's **own `@cline/llms` 0.2.1 gateway** (installed from npm with `--ignore-scripts`, run with Bun
   under the jail), fed the captured system prompt, tools and messages plus a synthetic history in Cline's `AgentMessage`
   form. Check: the gateway driver rebuilds the binary's **first request byte for byte (14,531 = 14,531 bytes)**.
3. `cline-write-artifacts.py` writes this folder's files (scratch cwd → `${CWD}` / `/app`, date → `${DATE}`).

## Files

| File | What |
|---|---|
| `system-prompt-3.0.75.txt`, `-agents-md.txt` | the system message (yolo template); with `AGENTS.md` in the cwd (`# Rules`). `${CWD}`, `${DATE}` |
| `prompt-assembly.md` | template, placeholders, rules, the two user messages, what moves |
| `tools-3.0.75.json` | the `tools` array as sent: 4 tools (`read_files`, `run_commands`, `editor`, `submit_and_exit`) |
| `request-assembly.md`, `example-request-3.0.75.json` | body keys and order, effort, messages, reasoning replay, tool results, argument text, ids, headers, stream reader, retries; four captured requests |
| `tool-results.md` | result envelopes (JSON of `{query, result, success, error}` records), per-tool texts, caps |
| `side-calls.md` | the compaction summary request; telemetry and the npm update check |
| `compaction.md`, `memory.md`, `harbor.md` | |
| `drivers/` | the offline capture scripts |

## What Cline sends (short)

One streamed Chat Completions request per step: `{"model","reasoning_effort","messages","tools","tool_choice":"auto",
"stream":true,"stream_options":{"include_usage":true}}` to `<baseUrl>/chat/completions`. A 4.5k-char system prompt
(the "yolo" template: background agent, rules, `<env>` with platform, date, IDE `Terminal Shell`, cwd; `AGENTS.md`
appended as `# Rules`); the task as a plain user message plus a second user message `[SYSTEM] This run is not complete
until you call one of these terminal completion tools: submit_and_exit. …` (also re-added after every reply without
tool calls); 4 tools with JSON Schema parameters. History: assistant `{content, reasoning_content, tool_calls}` with
arguments `JSON.stringify(input)`, one `tool` message per result whose content is the JSON of the tool's result records.
No `max_tokens`, no temperature. No probes, no title, no model listing; telemetry to `*.cline.bot` and an npm update
check leave the container directly.

## Rebuild notes (for phase 2)

**What will be hard:**

1. **The run only ends through a tool.** `submit_and_exit` completes the run; a reply without tool calls gets the
   `[SYSTEM] …` reminder appended as a new user message and the loop continues (no step cap in yolo mode beyond
   `maxIterations`, not set by the CLI). Fausth's run ends on a text-only reply; this needs a `post_response`-style
   continue with a user text (OpenCode O5, mini M1) or a completion-tool rule.
2. **Tool results are JSON of result records**, not text: `run_commands` and `read_files` take arrays and answer with
   `[{"query":…,"result":…,"success":…[,"error":…]}]`, errors keep `success:false` and an `error` field; only a thrown
   executor error becomes `{"error": "…"}`. The host tools must return these exact structures (key order included).
3. **Batched tools:** one `run_commands` call runs several shell commands **concurrently** (`Promise.all`), one
   `read_files` call reads several files; parallel tool calls in one reply are allowed too.
4. **Host values:** cwd, platform, `toLocaleDateString()` date (`11/26/2026` in an en-US runtime), workspace rules files
   (`AGENTS.md`, `.clinerules`), and file mentions (`@/path`) expanded into the prompt.
5. **Reasoning replay** of every earlier assistant turn as `reasoning_content` (no `reasoning_replay` gap: Fausth's
   `all`), and empty content handling: `content: null` when an assistant turn has calls and no text, `""` otherwise.
6. **Compaction** at 90% of an assumed 128,000-token input limit (estimated with 4 chars per token, scaled by the
   provider's last count): reachable on long runs (`compaction.md`).

**Existing rows in `docs/gaps.md` it adds to:**

| Row | How Cline adds to it |
|---|---|
| A hook on the reply before its calls run (pi `afterAnswer`, Hermes D3, mini M1, OpenCode O5) | a reply without calls → the completion reminder as a user message and another request; max-tokens cut-offs recovered with a continuation (`recoverFromIncompleteMaxTokensTurn`) |
| A decision that ends the run (Hermes D3 `end`, mini M2) | the run ends when the completion tool `submit_and_exit` returns; later calls of the same reply still run first (not traced in detail) |
| Repair arguments before the schema check (pi gap 4, Hermes D2, OpenCode O2, Qwen) | AI SDK `repairToolCall`: unparseable argument text is repaired with `jsonrepair`-style strategies, then `JSON.stringify` of the repaired value goes back as the arguments; schema checking is left to the tools' lenient Zod schemas ("a bare string for a string[]") |
| No schema check at all (Hermes D1, mini M5) | no check at the model layer; the executors validate leniently |
| Compaction shapes beyond "one user message + newest n" (pi gap 7, Hermes D4) | a summary request with a serialised transcript (`[User]: …`, `[Bot tool calls]: name(k=v)`, `[Tool result]: …`), then `[user "Context summary:\n\n…", recent tail ≥ 20k tokens]` |
| Host values in the prompt (pi gap 6, Hermes D6, OpenCode O7, mini M4) | cwd, platform, locale date, rules files; `@/path` file mentions inlined into the task |
| Call ids rewritten by the harness (Hermes D5) | none: provider ids kept |

**New rows (proposals, not entered in `docs/gaps.md`):**

| Need | Cline | Stand-in meanwhile | Proposal |
|---|---|---|---|
| **A completion tool that ends the run; text-only replies don't** | `submit_and_exit` (`lifecycle.completesRun`), reminder after text-only replies | host: a `post_response` handler that appends the reminder and continues; a `post_tool` handler that ends after `submit_and_exit` | a tool flag `ends_run: true` plus a run option `require_completion_tool: <text>` (the reminder text in `texts`) |
| **Structured tool results** (JSON records instead of text) | `run_commands`, `read_files`, `editor` results | host tools return the JSON string | none in the spec (a tool returns a string; the host serialises); note it in the entry's tool comments |
| **Concurrent commands inside one call** | `run_commands` runs its array with `Promise.all` | host tool | none (tool-pack behaviour) |

## For the user

- **Version:** 3.0.75 as above. Harbor defaults to `cline@nightly` (older: 3.0.73-nightly); pass the version.
- **Provider:** Harbor passes `-P openai` (from `openai/kit.glm-5.3-flash`). In Cline 3.x provider `openai` means the
  **Responses API** (`inferProtocol`: family `openai` → `openai-responses`) at `api.openai.com`; KIT serves no Responses.
  Our wrapper must use provider **`openai-compatible`** (Chat Completions) and write the base URL with
  `cline auth -p openai-compatible -k … -m … -b <proxy>` before the run (Harbor's adapter has no base-URL route and
  refuses `--base-url`). Recommendation: exactly that; it changes nothing else in the request.
- **Effort:** Harbor's `reasoning_effort=high` becomes `--thinking high` → `"reasoning_effort":"high"`. Without it the
  CLI sends no effort.
- **Auto-update:** an npm-installed CLI checks `registry.npmjs.org/cline/<tag>` at start and, if newer, runs
  `npm update -g cline --tag <tag>` (pending until exit). It cannot change the running process's requests, but it can
  replace the binary in the container. Recommendation: set `CLINE_NO_AUTO_UPDATE=1` in our wrapper (no wire change).
- **Telemetry** (`data.cline.bot`, `otel.cline.bot`) leaves the container directly; as shipped.

## Not verified

- No live run; replies, tool runs and their result texts were never exercised.
- Request 2 was built by the SDK's gateway with a synthetic history, not by the CLI binary (the CLI's agent runtime adds
  its own prepare-turn steps; the first request matched byte for byte, later ones assume the runtime passes its
  messages unchanged, which the source shows for runs without compaction).
- Recovery paths (empty replies, max-tokens continuation, invalid tool calls), compaction bytes, subagents and team
  tools (off in yolo), the `act` mode's larger tool set (not used by Harbor).
