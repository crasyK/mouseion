# OpenClaw 2026.11.1: the model-facing layer

Phase 1 of Mouseion's OpenClaw entry (round 2, `docs/plan-automation.md` §5; brief `docs/briefs/new-entry.md`). Done
2026-11-26 from source and from the published npm package's own code, offline. Scope: what OpenClaw sends to the
model endpoint (and anywhere else) in a headless single-task run as Harbor 0.27.0 starts it
(`openclaw agent --local --json --model openai/<m> --message <task>`), Terminal-Bench, an OpenAI-compatible endpoint.
The gateway, channels, apps and plugins are out of scope except where they change those bytes. Nothing was committed;
no model was called; no request left the machine.

## Sources

**Canonical repo:** https://github.com/openclaw/openclaw (pnpm monorepo, TypeScript; `packages/ai` = `@openclaw/ai`,
its own LLM layer; `packages/agent-core` = the agent loop and compaction, both descended from pi's `pi-ai` /
`pi-agent-core`: same compaction prompts, same Chat Completions message conversion).

| Item | Identity |
|---|---|
| Git tag | `v2026.11.1`, tag object `08d4ded27a1de5af3b60734f7673d4cb594efe78`, commit `4ffdd2047d192dd65554de3c8c46c0e0197c6e2a` (2026-11-04) |
| npm `openclaw@2026.11.1` | published 2026-11-05T09:41:26Z; tarball sha256 `611282534d576e12f10b0ac5a1ac0d2825aac360637e92815a56eb71fb5a0301`, npm shasum `f518f4d7aa615e97f5bcc67934a5518567d1b971`, integrity `sha512-2pSbt/taBKM/…TVXptw==`; 15,180 files, 275 MB unpacked; `engines.node` `>=24.16.0 <25 \|\| >=26.1.0` |
| Bundled `openai` SDK | `openai@7.28.0` (model calls); `undici@8.12.2` (embeddings and other fetches) |
| Harbor | `harbor==0.27.0`, adapter `harbor/agents/installed/openclaw.py` |
| The board's OpenClaw | 2026.11.1 through `HFOpenClaw` (`hlb/harbor_ext/agents.py`) and `hlb/wiring.py` `_openclaw` (read 2026-11-26) |

Downloads (untrusted) are in the session scratchpad
(`/tmp/claude-1000/-home-mark-research/87b146b9-a738-4c73-beed-733ee9eeea5a/scratchpad/dl/openclaw-2026.11.1`, and the
npm install in `…/scratchpad/oc/inst`, installed with `npm install --ignore-scripts`, so no install script ran).

## License

MIT (repo `LICENSE`, `package.json` `"license": "MIT"`), "Copyright (c) 2026 OpenClaw Foundation". Copying or quoting
the prompts, tool texts or logic requires keeping the notice:

```text
MIT License

Copyright (c) 2026 OpenClaw Foundation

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

`THIRD_PARTY_NOTICES.md` lists bundled third-party code; the workspace templates and skills ship in the package
under the same licence. Since much of `packages/ai` and `packages/agent-core` derives from pi (MIT, Mario Zechner),
a rebuild that copies those parts keeps pi's notice too.

## How the request bytes were produced (driver)

The published package ran exactly as Harbor runs it: `openclaw setup --baseline --workspace .` in a scratch `app/`,
Harbor's `openclaw.json` copied to `~/.openclaw/openclaw.json`, then `openclaw agent --local --json [flags]
--model openai/kit.glm-5.3-flash --message <task>`, under Node 24.22.3 and the same seccomp launcher as for Codex
(`nonet`: every socket except `AF_UNIX` refused), so DNS and TCP fail and nothing leaves the machine. A preload
(`node --import`) records each outgoing request before it fails: the OpenAI SDK's `fetchWithTimeout` (exact body
bytes of model calls), undici's `fetch` (embeddings) and undici's `request:create` diagnostics channel (every
request, as a completeness check). No model reply ever arrives, so no tool runs. OpenClaw's own startup did run:
workspace bootstrap files and `git init` in `app/`, a SQLite state store, the memory indexer. Scripts in `drivers/`:

| File | What |
|---|---|
| `nonet.c` | seccomp-bpf launcher (also used for Codex) |
| `oc-capture-preload.mjs` | the request recorder (writes `capture.jsonl`) |
| `oc-capture.sh <run> <openclaw.json> <agent flags>` | setup + agent as Harbor does, under `nonet` with the preload |
| `oc-render.py` | turns the captures into this folder's files, host values as `${…}` |
| `openclaw-A-harbor.json`, `openclaw-C-board.json` | the two configurations captured |

Runs (the machine was heavily loaded, load average ~20): `oc-run1` = Harbor's config for `-m openai/kit.glm-5.3-flash
--base-url …` without `--thinking` (with `--thinking high` OpenClaw refuses: "Thinking level "high" is not supported
for openai/kit.glm-5.3-flash. Use one of: off, ultra."); `oc-run2` = the board's provider config + `--thinking high`.

## Files

| File | What |
|---|---|
| `harbor.md` | install, config, command, the `--thinking` trap, what setup writes into `/app`, what the wrapper must change |
| `system-prompt-2026.11.1.txt` | the system message as sent with Harbor's config (52,292 characters), host values as `${…}` |
| `system-prompt-2026.11.1-board.txt` | the same with the board's config (two more tools listed, `view_image` leaves the deferred list) |
| `first-messages-2026.11.1.txt` | the two user messages after it (task with timestamp and `Runtime:` line; runtime context), and the two a failed attempt adds |
| `prompt-assembly.md` | sections, sources, workspace files, skills, deferred tools, host values |
| `tools-2026.11.1.json`, `tools-2026.11.1-board.json` | the `tools` array as sent (13 and 15 entries) |
| `request-assembly.md` | body keys, history messages, reasoning, argument text, headers, retries (the growing re-send) |
| `example-request-2026.11.1.json` | first requests for both configs, the retry's added messages, the embeddings request |
| `tool-results.md` | exec/process/read result texts, caps, error and validation texts |
| `side-calls.md` | embeddings (memory search), retries, other hosts |
| `compaction.md` | trigger, the summary request (prompts verbatim), what is kept |
| `memory.md` | workspace memory files, memory search, dreaming, what persists |

## What OpenClaw sends, in one paragraph

One streamed `POST <baseUrl>/chat/completions` per model call through the OpenAI SDK 7.28.0 (`User-Agent: OpenAI/JS
7.28.0`, `x-stainless-*` headers, a `traceparent`), body keys `model`, `messages`, `stream`, `tools`, `tool_choice:
"auto"`, `max_completion_tokens` (8,192 unless the model entry sets `maxTokens`), and `reasoning_effort` only when the
model entry says `reasoning: true` and a thinking level is set; no `stream_options`, `temperature` or `parallel_tool_calls`.
Messages: a 52 KB **system** message (role `system`; OpenClaw's agent prompt with the workspace files that `setup`
wrote into the task directory — AGENTS.md, SOUL.md, IDENTITY.md, USER.md and a pending BOOTSTRAP.md "birth
sequence" — a skills catalogue and a catalogue of 49 deferred tools), then the task as a **user** message prefixed
`[Thu 2026-11-26 01:07 UTC] ` and suffixed with a `Runtime:` line (host name, cwd, OS and kernel, Node version,
model, shell), then a separate **user** message "OpenClaw runtime context:" (exec sessions, subagents, media tasks,
interrupted inputs, date and time zone). 13 tools (15 with the board's config): `apply_patch`, `dispatch_action`, `edit`,
`exec`, `heartbeat_respond`, `ls`, `openclaw`, `process`, `read`, `sessions_yield`, `tool_describe`, `tool_search`,
`write` (+ `view_image`, `computer`). A failed request is not re-sent: the next attempt appends a "Continue the
current task from the existing transcript …" user message and a fresh runtime-context message (+1,083 bytes each
time). Memory search sends `POST <baseUrl>/embeddings` with `{"model":"text-embedding-3-small","input":[…]}`
to the same endpoint and key, at session start and whenever the indexed Markdown files change.

## What the board's numbers say, explained

- **15.1k tokens of first input**: the system prompt is 52,292 characters here (49,503 with paths as placeholders):
  the injected workspace files 18.5k, the deferred-tool catalogue and tooling notes 12.0k, the skills list 6.5k, the
  rest ~12.5k; plus 11.8k of tool schemas (`prompt-assembly.md`).
- **Embeddings in 66% of trials, 78% mid-run**: the memory indexer watches the workspace, which Harbor makes the task
  directory (`/app`); writing a Markdown file there re-indexes and embeds it (`side-calls.md`).
- **The only harness whose re-send is never identical (+~1.3 KB)**: the retry path appends a continuation message and
  a new runtime-context message (`request-assembly.md` §5).
- **`max_completion_tokens` 8,192 unless set; no reasoning sent back**: OpenClaw's defaults for an unknown model on a
  custom endpoint (`request-assembly.md`).
- **Tool output 64,000 characters head + tail with `⚠️ [... middle content omitted — showing head and tail ...]`**:
  the context-share truncation in `tool-result-truncation.ts` (`tool-results.md`).
- **Compaction at 0.75–0.78 of the window, separate summary request (max 16,000) and a merge (max 10,000)**: pi-style
  summary requests with OpenClaw's safeguard mode (`compaction.md`).
- **`process` 16% of calls, 30 s and 305 s peaks**: `exec` yields after `yieldMs` (default 10,000 ms) and long
  commands are polled with `process`.

## Not verified

- No live run: every byte is from the published package building its first request offline; there is no second
  turn with a tool result (OpenClaw keeps sessions in SQLite, so no crafted transcript was resumed). History shapes
  come from source (`openai-completions-messages.ts`).
- Which skills a Terminal-Bench container lists (skills are filtered by installed binaries and OS; the capture ran on
  this host), and the package path (`${PKG}`, under nvm's global `node_modules` in Harbor).
- The exact compaction trigger for the configs used (source defaults not traced to a number; the board's 0.75–0.78).
- Whether the board's statement that reasoning is never sent back holds for KIT's `reasoning_content` stream (the
  conversion sends a thinking block back under its stream field name when it has a signature).
- Any request after the last reply (docs: one-shot `--local` skips optional post-turn work).

## Rebuild notes (for phase 2)

**What will be hard.**

1. **The size and volatility of the prompt.** 52 KB built from ~10 sources, each with host values (cwd in every
   workspace-file heading, package path in every bundled skill location, host name, kernel, Node version, minute
   timestamps). The skills list and the deferred-tool catalogue depend on the environment (installed binaries,
   plugins, config). A rebuild must take them from the recording, or reproduce OpenClaw's filters.
2. **`setup` changes the task.** The workspace files and `git init` live in `/app` (the cwd); the system prompt then
   says "Bootstrap Pending … First visible reply must follow BOOTSTRAP.md" and "Reminder: commit your changes in this
   workspace after edits". The rebuild has to create the same files for byte identity, which changes the
   environment, not just the bytes.
3. **Retries rewrite the conversation**: every failed attempt adds two user messages that stay in the history. A
   replay must reproduce failures, not just replies.
4. **Deferred tools behind `dispatch_action`**: 49 tools exist only as catalogue lines in the prompt; the model
   calls `tool_search`/`tool_describe` and then `dispatch_action {id, args}`. A rebuild needs the catalogue and the
   two-step dispatch, or treats them as one tool with free-form arguments.
5. **Memory as a side channel**: embeddings requests interleave with model calls, triggered by file writes.
6. **Compaction** with safeguard audits, corrective attempts, a memory-flush reminder and a two-request merge.

**Existing rows in `docs/gaps.md` it adds to:**

| Row | OpenClaw |
|---|---|
| Host values in the prompt | timestamp prefix and `Runtime:` line in the task message; date and zone in the runtime context; cwd and package path in the system prompt (K1) |
| A hook on the reply before its calls run / Repair arguments | tool-call repair (`packages/tool-call-repair`), validation text with the received arguments pretty-printed (K5) |
| Compaction shapes beyond "one user message + newest n" | pi-style separate summary request + "Continue the current task" message after compaction; kept recent turns (~20k) (K6) |
| Engine texts with JSON-escaped values; the host's text for any engine failure | `Validation failed for tool "<n>":\n<errors>\n\nReceived arguments:\n<JSON, 2-space indent>` (K5) |
| A hook's user text without the wrapper | the runtime-context user message and the continuation message are plain user messages (K2, K3) |
| Calls left out of later requests | assistant messages with neither text nor calls are dropped; calls of a non-tool model become text (source) |
| Argument text as the model sent it | not needed: `JSON.stringify(parsed arguments)` = `model_order` (as pi) |
| Check after the last reply | nothing after the last reply in `--local` (docs) |

**New rows to propose (not added to `docs/gaps.md`):**

| # | Need | OpenClaw | Stand-in | Proposal |
|---|---|---|---|---|
| K1 | **A per-turn user message the harness adds after the user's** | "OpenClaw runtime context:" (role `user`, or `developer` if supported) after each user turn and each retry | host | `user_prompt` `add_context` with `as: message`, `wrap: false` (shares C1's shape: a separate message, not appended text) |
| K2 | **Retry as a conversation step** | a failed request makes the next attempt append "Continue the current task…" + runtime context; the history keeps them | host | `pre_request` after a failed attempt (`attempt` in the hook input) with `add_context` `wrap: false`; or a `retry` decision on a `request_failed` event |
| K3 | **Deferred tools** | a catalogue in the prompt, `tool_search`/`tool_describe`/`dispatch_action` as the only way to call them | tools in the file, host-side dispatch | a `deferred: true` tool flag (rendered in a catalogue, called through a dispatcher tool) — Hermes's `tool_search` bridge looks alike (check its `tools-0.22.6.json`) |
| K4 | **Embeddings requests** | `POST /embeddings` from the memory indexer, independent of turns | host | none in the spec (environment side); the recording keeps them; the replay checks them as side calls |
| K5 | Argument validation text with the received arguments | pretty-printed received args | host `reasons` | joins the engine-texts row |
| K6 | Compaction as pi's plus a merge request and a continuation message | `packages/agent-core/src/harness/compaction/*`, `src/agents/agent-hooks/compaction-safeguard*` | host | joins the compaction rows (pi's gap 7 family) |
| K7 | **Workspace files written by the harness before the run** | `setup --baseline` writes 5 Markdown files + `git init` into the cwd and the prompt embeds them | environment preparation in the runner | none (environment); note for the habitat side |

## Corrections and additions (2026-11-26, from OpenClaw's own loop run offline)

Phase 2 ran the published package's whole agent loop, as Harbor starts it with Mouseion's model entry, against a
scripted model behind Mouseion's own recorder (`harnesses/openclaw/2026.11.1/checks/`: `run_openclaw.sh`,
`oc-driver.mjs`, `jail_model.py`; every process under `nonet`, connections to the proxy's address redirected to a
Unix socket; 16 scenarios). What that showed beyond the first request:

1. **Call ids are rewritten in every request** (`src/agents/tool-call-id.ts`, mode `strict`, the openai provider
   plugin's replay policy for `openai-completions`): letters and digits only, at most 40, unique; a raw id seen again
   gets `call_<sha256[:24]>`. KIT's `chatcmpl-tool-a1b2…` goes back as `chatcmpltoola1b2…`, in the assistant
   message and its tool message alike. Not in `request-assembly.md` §3 ("the provider's, unless …").
2. **Arguments go back re-serialised** (`JSON.stringify(toolCall.arguments)`): KIT's `{"command": "ls"}` returns as
   `{"command":"ls"}`, `1.0e0` as `1`, non-ASCII unescaped: Fausth's `model_order`. Traced end to end: the stream's
   `partialJson` is parsed once at the end (`finalizeOpenAICompletionsToolCalls`), the transcript keeps the object,
   `convertMessages` writes it; no path keeps the raw text.
3. **Reasoning never goes back**: with `--thinking high` the stream keeps thinking blocks, but they carry no signature
   for `reasoning_content`, so `convertMessages` writes no reasoning field (the board's observation holds for KIT).
   A thinking delta still closes the open text block, and text that arrives after a call's first delta waits and
   becomes a block of its own: the assistant `content` is the non-blank text blocks joined by `"\n"`
   (`"A\nB\nCD\nE\nF"` in scenario s8), `null` without text.
4. **Which calls survive a reply** (`finalizeOpenAICompletionsToolCalls`): `finish_reason: stop` with calls and text,
   and `length`, drop the calls (they never run, never show); `stop` with calls and no text runs them; a call with an
   empty name, empty or unparseable arguments, or two calls sharing an id (merged by id into one broken text) fail
   the whole reply ("Provider returned an incomplete or malformed tool call").
5. **Recovery is a new attempt, not a re-send** (`run/incomplete-turn-recovery.ts`, `run/session-prompt-state.ts`):
   after a failed request (HTTP 500, 429, a stream without `finish_reason`), a reasoning-only reply (up to 2) or an
   empty one (1), OpenClaw appends `[<Www YYYY-MM-DD HH:MM TZ>] <instruction>` and a fresh runtime-context message;
   the failed reply is dropped, or kept as `[This turn failed before it completed. Do not redo its work without
   confirming with the user first.]` when it had text. A malformed call after text ends the run (no retry). Seven
   instruction texts in all (`harness.yaml`, hook `openclaw-reply`).
6. **The settled-turn finalization**: a reply without visible text after the attempt's calls all settled starts an
   isolated request **without system prompt and without tools**: the raw task (no stamp, no Runtime line), the
   runtime context unquoted, the calls and results, then "The previous assistant turn completed its tool calls but
   did not produce a user-visible answer. … Tools are unavailable in this step …"; asked twice at most; its text ends
   the run (scenario s5).
7. **Names are resolved before calls run** (`run/attempt-tool-call-name-resolution.ts`): trimmed, aliases
   (`bash` → `exec`, `apply-patch` → `apply_patch`), case-insensitive, structured (`functions.exec`); later requests
   show the resolved name. **Values are coerced** before the schema check (`packages/llm-core/src/validation.ts`).
8. **`max_completion_tokens` is lowered near the window** (`openai-completions-params.ts`): `min(maxTokens, window −
   ceil(chars / 4 × 1.25) − 1)`, the characters of the messages and tools; with KIT's 524,288 and 131,072 that starts
   above about 393,000 estimated input tokens.
9. **Embeddings** (`side-calls.md`): the start-up sync embeds USER.md's 10 per-entry chunks (one batch, 1,222 bytes)
   three times (~0.5 s, ~1 s apart) and gives up; **no later sync sends a request** after that failure (a MEMORY.md
   written mid-run is indexed without vectors: "no vector dimensions resolved"). The board's mid-run embeddings were
   not reproduced here (a refusal rather than KIT's 500, or the start-up sync finishing after the first model call).
10. **No other host**: across the 16 scenarios no connection to anything but the model endpoint was attempted.
11. **KIT's limits** (2026-11-26, `kit-limits-2026-11-26.jsonl`): `/v1/models` gives no numbers ("Context length ≈
    512K" in the description); KIT's vLLM rejects `max_tokens` above `max_model_len=max_total_tokens=524288` and a
    prompt + output above 524,288; 131,072 is accepted. KIT streams `usage` without `stream_options`.
12. **The workspace's state changes the prompt** (`src/agents/workspace.ts`): `openclaw setup` treats a task
    directory that already has `.git` (or AGENTS.md, SOUL.md, IDENTITY.md, USER.md, memory/) as an existing workspace:
    no BOOTSTRAP.md, no `git init`, no "Reminder: commit your changes …" / "## Bootstrap Pending" notes, and IDENTITY.md
    with `- Name: main` (scenario s14). Other files in the directory don't count. So a Terminal-Bench task whose
    `/app` is a repository (fix-git) gets the shorter prompt; the research's capture (an empty `app/`) is the other
    variant. `prompt-assembly.md` §2's "the model is told to follow BOOTSTRAP.md" holds only for the first.
