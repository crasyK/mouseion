# Qwen Code 0.25.2: the model-facing layer

Phase 1 of Mouseion's round-2 entry (`docs/briefs/new-entry.md`), done 2026-11-25/26 from source and the shipped npm
bundle, offline. Scope: what Qwen Code sends to the model endpoint (and anywhere else) in a headless single-task run
as Harbor 0.27.0 starts it (`qwen --yolo --auth-type openai … --prompt=<task>`), Terminal-Bench, an
OpenAI-compatible Chat Completions endpoint. No Qwen agent loop ran, no model was called, no tool ran.

## Sources

**Canonical repo:** https://github.com/QwenLM/qwen-code (monorepo; the CLI is `packages/cli`, the harness
`packages/core`). Qwen Code is a fork of Google's Gemini CLI (`prompt-assembly.md` §6).

| Item | Identity |
|---|---|
| Git tag `v0.25.2` | commit `8a415cb628db88844e0196bdfdcce83b4f88d812` (2026-10-15 15:27 UTC, "chore(release): v0.25.2"; lightweight tag, same commit as `desktop-v0.25.2`) |
| npm `@qwen-code/qwen-code@0.25.2` | published 2026-10-15 15:46 UTC; tarball sha256 `4ff46c2e249b41cf342b14d83b31cae24b0ddd57f77bcbabfeb396241738cf25`, integrity `sha512-Why8rpC3RY20L07sqwsFph/BMjzCDxF0HMmqyIl4mfhCVLCHWnD/swVIwSN/iUugqEWnm2G5Zrl+qwndprN9kQ==` |
| Bundle files used | `cli.js` sha256 `bbd75859…c72c9f`; `chunks/chunk-IFAUFERF.js` (chat, client, memory, compaction) `be107298…4415`; 671 ESM chunks, names kept, no external dependencies (`dependencies: {}`) |
| Harbor | `harbor==0.27.0` (Apache-2.0), adapter `harbor/agents/installed/qwen_code.py` |
| The board | Qwen Code 0.25.2 is the Harness Leaderboard's version; its adapter `HFQwenCode` and settings notes (`hlb/harbor_ext/agents.py`, `harness_settings.json`) |
| Ground truth | board trial `20261018-191102-glm-5-3-flash-full-high-0df9/…/regex-log__6gJULLQ` (GLM-5.3-Flash, effort high): session JSONL, `hlb-meter.jsonl` (request byte counts), memory files. Local copy in the 2026-11-25 scratchpad; raw board data is not republished here |

Newer releases exist (0.25.3 … 0.26.9 by 2026-11-25); this entry pins the board's 0.25.2.

## License

Apache-2.0 (repo and npm `LICENSE` identical; the appendix notice reads "Copyright 2025 Google LLC / Copyright 2025
Qwen"). The prompt and tool texts copied into this folder are Qwen Code's (and in part Google's), under Apache-2.0;
keep this notice with them:

```text
Copyright 2025 Google LLC
Copyright 2025 Qwen

Licensed under the Apache License, Version 2.0 (the "License"); you may not use this file except in compliance
with the License. You may obtain a copy of the License at http://www.apache.org/licenses/LICENSE-2.0
Unless required by applicable law or agreed to in writing, software distributed under the License is distributed
on an "AS IS" BASIS, WITHOUT WARRANTIES OR CONDITIONS OF ANY KIND, either express or implied.
```

No `NOTICE` file in the repo or package. Harbor is Apache-2.0 too.

## Method

The prompt and request code is spread over many conditional paths (interaction mode, declared tools, model id,
provider, settings), so instead of re-typing it the shipped bundle produced every byte, offline (`drivers/`):

1. **`capture-preload.mjs`** (loaded with `node --import`): blocks every TCP/UDP/DNS route except an in-process
   loopback HTTP recorder on `127.0.0.1:47811` (the mock transport), and replaces `globalThis.fetch` with a recorder.
   When the first matching `/chat/completions` request arrives it is written to `capture.jsonl` and the process exits:
   no model reply is ever processed and no tool runs. Qwen sends model requests through its own bundled undici, hence
   the loopback recorder instead of a fetch stub.
2. **`qcap.sh`**: runs the package's `cli.js` with Harbor's exact argv (`--yolo --auth-type openai --model …
   --openai-api-key dummy --openai-base-url http://127.0.0.1:47811/r/TRIAL/v1 --chat-recording --prompt=<task>`),
   `env -i` with a scratch `HOME` and an empty scratch cwd, stdin `/dev/null`, optional `settings.json`.
3. **Later requests and side sessions** (`patch-bundle.py` + hooks): a copy of the bundle with one hook call at the
   start of the chat's `sendMessageStream` and the extraction/compaction functions exposed on `globalThis`. The hooks
   put recorded or synthetic turns into Qwen's **own** chat history (`addHistory`) on the first send, then let the
   chat build the request: `qwen-hook-inject.mjs` (request K of a recorded run), `qwen-hook-extract.mjs` (the memory
   extraction agent's first request), `qwen-hook-compact.mjs` (`tryCompress(force)`).
4. `qsubst.py` maps the scratch paths to `/app`, `/root`, `-app` and a fixed date for comparisons;
   `qwen-write-artifacts.py` writes this folder's prompt, tool and example files with `${…}` placeholders.

## Verification against the board

| Item | Check | Result |
|---|---|---|
| First request | board-like render (model `zai-org/GLM-5.3-Flash:zai-org`, settings `reasoning_effort: high`, cwd `/app`, home `/root`, date "Monday, October 19, 2026") vs the meter | **66,430 bytes = 66,430** |
| Requests 2–8 | the board session's turns injected into the chat, each request built by Qwen | **all seven equal the meter's byte counts** (87,498 … 104,607) |
| Memory extraction, first request | the session's full history, extraction agent called directly | **45,095 bytes = 45,095** |
| `max_tokens`, effort | rendered vs meter `req` | 32,000 and `high` on every call, as metered |
| What moves between requests | diff of request 1 and 2 | only the auto-memory catalog part (`prompt-assembly.md` §4) |

Byte-count equality over eight main requests and a side session, with reasoning, tool calls, a failed command and
long outputs, makes it very unlikely that any rule in `request-assembly.md` is wrong for this path; byte content was
not available on the board (the meter keeps no bodies).

## Files

| File | What |
|---|---|
| `system-prompt-0.25.2.txt` | the system prompt (headless, ten declared tools, not a git repo); placeholders `${HOME}`, `${CWD_SLUG}`, `${OUTPUT_LANGUAGE_REL}` |
| `system-prompt-0.25.2-git.txt` | the same when the cwd is a git repository (+ `# Git Repository`) |
| `first-user-message-0.25.2.txt`, `-git.txt` | the six (seven) text parts of the first user message; `${DATE}`, `${CWD}` |
| `prompt-assembly.md` | where the prompt lives, section order, gating, host values, what moves per request, Gemini CLI heritage |
| `tools-0.25.2.json` | the `tools` array as sent: 10 tools, alphabetical (`edit`, `glob`, `grep_search`, `notebook_edit`, `read_file`, `run_shell_command`, `skill`, `tool_call`, `tool_search`, `write_file`); pretty-printed, sent compact; 19,764 bytes compact |
| `request-assembly.md`, `example-request-0.25.2.json` | body keys and order, effort, `max_tokens` rule, message shapes, reasoning replay, argument text, ids, headers, stream reader, retries; the first request and a synthetic second turn |
| `tool-results.md` | envelopes, per-tool texts, the 25,000-char/1,000-line spill, error texts |
| `side-calls.md` | the post-answer memory extraction, compaction, subagents, recall; models.dev and telemetry |
| `compaction.md`, `compaction-prompt-0.25.2.txt`, `compaction-request-text-shared-0.25.2.txt` | trigger, the two request forms (both rebuilt), the history afterwards |
| `memory.md`, `memory-extraction-system-prompt-0.25.2.txt`, `memory-extraction-task-prompt-0.25.2.txt` | managed auto-memory, the extraction agent (rebuilt), carrying memory |
| `harbor.md` | install, run, settings, what our wrapper changes |
| `drivers/` | the offline capture scripts (paths point at the session scratchpad) |

## What Qwen Code sends (short)

One streamed Chat Completions request per step: `{"model","messages","reasoning_effort"?,"max_tokens","stream":true,
"stream_options":{"include_usage":true},"tools"}`. A 33.6k-char system prompt; a first user message of six text
parts (skills list, environment and cwd listing, the 18 deferred tools' one-liners, the date, the task, the memory
catalog); ten tools; assistant turns with `reasoning_content` replayed for the whole run; tool results as one-part
arrays; the memory catalog re-attached to the newest user content each request. After the answer, a memory-extraction
agent (own prompt, history without reasoning, 5 tools, ≤5 turns) runs before the process exits. No probes, no title,
no `/models`. Effort only via `settings.json`; `max_tokens` 32,000 under an assumed 200k window.

## Rebuild notes (for phase 2)

**What will be hard:**

1. **The first user message is six parts, and the last part moves.** Fausth renders one user text (contributions
   merged with `"\n\n"`, §9.3) and stores everything it adds. Qwen keeps separate text parts and appends a
   request-only part (the memory catalog) to whichever user content is last, as a trailing user message after tool
   messages from step 2 on. The wire can split parts if the host knows the boundaries, but the moving part needs either
   a host-side rewrite of every request or a spec concept for request-only context.
2. **`max_tokens` per request from usage:** `min(32,000, 200,000 − prompt − 10,000)`, with `prompt` = last reported
   prompt tokens + an estimate of the additions (Qwen's own estimator). Constant until ~158k tokens, so recordings
   below that replay with a constant; above it, the host must reproduce Qwen's estimator.
3. **The post-answer memory extraction session** is a second agent in the same process: another system prompt,
   the parent's history transformed (reasoning and `<system-reminder>` blocks stripped, `Acknowledged.` appended),
   a task prompt with today's date and the memory files' summaries, five tools in a fixed non-alphabetical order, up
   to 5 turns. Fausth 0.6's `stop` hook + a launching binding (§13.1) can start it, but the history transform has no
   spec expression.
4. **Compaction replaces the whole history** with summary + fixed ack + re-read files (+ the rebuilt preamble), and
   the summary request is the main conversation plus a user message, with `max_tokens` 20,000 (cache-sharing form),
   falling back to a different system prompt without tools. Gap 7 / D4 territory.
5. **Host values beyond pi's and Hermes's:** the cwd's file tree (Gemini's folder-structure walker), a git snapshot,
   the cwd-relative path of `~/.qwen/output-language.md`, the project slug, the date twice, and the memory catalog's
   file contents.
6. **Argument repair:** arguments are parsed with auto-closing of unclosed strings and a `safeJsonParse` fallback,
   then re-serialised; otherwise it is exactly Fausth's `model_order` (`JSON.stringify(JSON.parse)`, integer-like
   keys first).
7. **Tool results as one-element part arrays** and user content always as part arrays: wire work in the runner,
   like Hermes's stripping.

**Existing rows in `docs/gaps.md` it adds to:**

| Row | How Qwen Code adds to it |
|---|---|
| Repair arguments before the schema check (pi gap 4, Hermes D2) | unclosed-string auto-close and `safeJsonParse` fallback; the repaired text is what goes back. **Third harness.** |
| A hook on the reply before its calls run (pi `afterAnswer`, Hermes D3) | nameless calls invalidate the stream, incomplete arguments after `length`, `<think>` leaks moved out of content, duplicate ids dropped (not all traced) |
| Compaction shapes beyond "one user message + newest n" (pi gap 7, Hermes D4) | whole history replaced by summary (user) + ack (model) + restored files (user) + pending call; summary request = main context + instruction user message, or a separate system prompt. **Third harness.** |
| Host values in the prompt (pi gap 6, Hermes D6) | cwd listing, git snapshot, relative context-file path, project slug, date (2×), memory catalog |
| Check after the last reply (pi `afterRun`; Hermes title via `stop` + §13.1) | the memory-extraction agent, before exit, with a transformed copy of the history |
| Call ids rewritten by the harness (Hermes D5) | not needed: ids kept (only `call_<n>` for a missing id) |

**New rows (proposals, not entered in `docs/gaps.md`):**

| Need | Qwen Code | Stand-in meanwhile | Proposal |
|---|---|---|---|
| **Request-only context** that is re-attached to the newest user message of every request and never stored | the auto-memory catalog | host rewrites each request in the wire (remove from the previous position, append to the last user content) | an `add_context` placement `volatile: true` on `pre_request`: rendered on the last user message (or as a trailing user message after tool messages) of that request only, not logged as context |
| **User messages with several text parts** | first user message: six `<system-reminder>`/task parts; tool results as part arrays | host wire splits at known part boundaries | let `add_context` and the user prompt render as separate parts of one message (a `parts` list in the neutral request) instead of `"\n\n"` joining; or keep it in the wire |
| **A child run whose history is derived from the parent's** | extraction agent: parent's history minus reasoning and reminder blocks, plus an ack | host builds the child's initial messages | §13.1 launch with `initial_messages: parent` and a filter (`drop_reasoning`, `strip_blocks: <system-reminder>`), or leave to the host |
| **`max_tokens` from the provider's usage** | `min(ceiling, window − prompt − margin)` per request | host computes it from the last `usage` | a request parameter fed by a `pre_request` hook (input has `usage`, 0.6), output `request: {max_tokens}`; Hermes and pi had constant values, so this is new |

## For the user

- **Effort and limits:** the conservative setup gives Qwen only the effort (`samplingParams.reasoning_effort:
  "high"`, as the board's sample trial did), leaving the assumed window at 200,000 and `max_tokens` at 32,000. The
  board later also set the real window and longest reply (`contextWindowSize`, `samplingParams.max_tokens`); that
  changes `max_tokens` in every request and the compaction point. My recommendation: as shipped plus effort only.
- **Version:** 0.25.2 is the board's; 0.26.9 is current. Not compared here.
- **The extraction session writes files in the container** (`~/.qwen/…/memory`), in every trial, after the answer;
  it is part of the harness as shipped and part of the wire.

## Not verified

- No live run; the board's byte counts are the only external check (no bodies).
- ~~Post-compaction request bytes~~ (phase 2: rebuilt byte for byte from the bundle, cache-sharing form); the cold
  form's later requests, the reactive (overflow) compaction texts, idle micro-compaction.
- Recovery paths of the stream reader: ~~invalid streams, cut-off arguments~~ (phase 2: traced and replayed); nameless
  calls, leaked tags, XML tool calls in text, recovery turns after the escalation.
- The ~2.5k-token side requests the board saw with malformed `tool_call` names.
- Subagent (`agent`) requests and the `web_fetch` summariser.
- Folder-structure listing for larger task directories (Gemini's walker with ignore rules): empty, two files with a
  subfolder, and a git repo rendered; the rebuild's replay reads Qwen's listing from the recording.

## Phase 2 checks and corrections (2026-11-26)

The rebuild (`harnesses/qwen-code/0.25.2/`) drove the shipped `cli.js` through whole runs offline with a scripted
model (`checks/drive.sh`, `model-preload.mjs`: sockets blocked, a loopback model answering from a script, tools run
on scratch files with the script's arguments) and replays all 11 scenarios byte for byte (108 requests). What that
settled or corrected here:

- **Compaction** (`compaction.md`, corrected): no initial context is rebuilt; the ack merges with the in-flight calls
  when no file is restored; the post-compaction token count is an estimate that pads the next `max_tokens`.
- **Extraction agent** (`memory.md`, `side-calls.md`): skipped when the main agent's latest turn holds a successful
  `write_file`/`edit` (direct or via `tool_call`) into either memory directory (`memory/manager.ts scheduleExtract`);
  a reply without calls or text gets `Please provide the final result now and stop calling tools.` (kept reply, plain
  user message; `agents/runtime/agent-core.ts`); at most 5 model requests; its history is the last 40 curated entries,
  so a long run's prefix starts mid-way and the converter drops the orphaned results at the cut; text parts are
  trimmed; its requests carry no memory catalog and the same `max_tokens` clamp (a fresh chat: estimate + 20,000).
- **Stream reader and per-reply clean-ups** (`request-assembly.md` §6, now traced): consecutive text and reasoning
  deltas are joined into one part each (a cumulative-snapshot detector guards against providers that resend the
  whole text); the default provider's `TrailingThinkingTagFilter` drops a trailing `\n</think>` line from content; a
  reply without calls and without visible text after a tool result (or without any content, or without a finish
  reason) is an invalid stream, asked again unchanged up to 4 times (2 s × n apart), then accepted quietly
  (no progress, finish `stop`) or failed; a reply with `finish_reason: length` is asked again once with
  `max_tokens` = min(64,000, room left), the cut reply discarded (`Retrying provider attempt (1 buffered tool call(s)
  discarded)`); after that, text cut again gets up to 3 recovery turns (`Output token limit hit. Resume directly — …`),
  not traced further. Leaked `<think>` tags elsewhere, nameless calls and XML tool calls written as text take further
  paths (protocol-tag retries ×2, XML recovery into real calls) the rebuild doesn't port.
- **Tool-call parser:** `StreamingToolCallParser` routes chunks by index, id and depth; at the finish a buffer that
  isn't JSON is read with an unclosed string closed, else `jsonrepair` 3.13.1, else `{}` (non-objects too), and the
  re-serialised value is what goes back. Duplicate ids are dropped.
- **Errors the model sees** (`tool-results.md` §4): an unknown tool's text ends with ` Did you mean one of: "<a>",
  "<b>", "<c>"?` (Levenshtein over all 30 registered tools, deferred and memory tools included, prefix matches first,
  ties in registry order); a deferred tool called directly runs (it is registered).
- **Telemetry:** `privacy.usageStatisticsEnabled: false` stops the Aliyun RUM traffic and changes no request byte
  (checked: s1 with and without it). models.dev is fetched either way.
- **Loop detection** (`services/loopDetectionService.ts`: 5 identical calls, 10 content repeats, 3 thought repeats,
  stagnation 8, …) ends a headless run with exit 1, before the turn's tools run; not ported.
