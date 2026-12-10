# Kilo CLI 7.8.32: the model-facing layer, diffed against OpenCode

Phase 1 of a round-5 entry (`docs/briefs/new-entry.md`, `docs/plan-automation.md` §5: "what a descendant keeps and
changes, diffed against its parent's rebuild"), done 2026-11-26 from source, offline. Scope: what Kilo CLI sends to the
model endpoint (and any other host) in a headless single-task run, `kilo run --format=json --auto -- <task>`, as our
own Harbor wrapper would start it (Kilo has no Harbor adapter), Terminal-Bench, Chat Completions through Mouseion's
proxy. TUI, VS Code/JetBrains extensions, Agent Manager, cloud sessions and the Kilo gateway are out of scope except
where they change those bytes. Nothing was committed; Kilo's loop never talked to any endpoint; no model was called;
nothing was signed in to.

**Version (for the user to confirm):** not on the Harness Leaderboard; the latest stable release as of 2026-11-26 is
**7.8.32** (npm dist-tag `latest`, published 2026-11-20; `rc` is 7.8.31, and a separate `kilo-v2` preview channel,
`0.0.0-v2-239`, was not examined).

## The headline: Kilo descends from OpenCode **1.x**, not from the 2.x we rebuilt

Kilo's CLI (`packages/opencode/`, "Fork of upstream OpenCode" in its `AGENTS.md`) tracks **OpenCode 1.x** (npm
`opencode-ai`) by scripted upstream merges (`script/upstream/merge.ts`, `kilocode_change` markers on every edited
upstream line). The last merged upstream is recorded in `.opencode-version`: **`v1.18.26`** (OpenCode commit
`774cc7c1914e4329eefde5a669f938b0cf566661`, 2026-09-01). OpenCode 2.x (`@opencode/cli`, our rebuilt 2.2.7) is a
rewrite with its own provider layer; 1.x, and so Kilo, sends requests through the **Vercel AI SDK**
(`@ai-sdk/openai-compatible` → `streamText`). So the diff against `harnesses/opencode/2.2.7/` mixes two things, kept
apart below wherever it matters:

- **1.x vs 2.x** (inherited from upstream): measured by running OpenCode **1.18.26** itself through the same offline
  driver (`driver/run-oc1.sh`).
- **Kilo's own changes** on top of 1.18.26.

## Sources

| What | Pin |
|---|---|
| Canonical repo | https://github.com/Kilo-Org/kilocode (monorepo: CLI, VS Code, JetBrains, gateway, …) |
| Tag | `v7.8.32` → `2aa002cc0ab69d89f591f8174631152efa720877` ("release: v7.8.32", 2026-11-20 14:45 UTC) |
| npm `@kilocode/cli@7.8.32` (wrapper, 6 files, `bin: kilo, kilocode`) | shasum `434cd38812c71c59ee09fa5fa5067352fc412dba`, integrity `sha512-lbW+z4wMioOFejeJy0eSEdaYj9BdOt/QUbQMVLFmuaqJSluBSxlmJPSEaHCKrwU/7NVEH1wnA/K1o1Ol9nWz2A==`, SLSA provenance |
| npm `@kilocode/cli-linux-x64@7.8.32` (the native binary package the wrapper selects) | shasum `565165512c56c3d94d20c915dc97d2203da92436`, integrity `sha512-uCJSztb0qkJY102BwZ5zfVC8ZYnHY0T5FMKB1Ixj2FBeHkyNNPmjc/60dk5pyvmcNsyBI8cEjjbJF3lveoHgsQ==` |
| GitHub release asset `kilo-linux-x64.tar.gz` | sha256 `88bd622110ec61ae92661b208d495e2d53f72b43c4c6bc9b6fa5380c8d3447a4` |
| Upstream parent | OpenCode `v1.18.26` (`.opencode-version`), commit `774cc7c1…`, npm `opencode-ai@1.18.26` |
| Release build | Bun 1.4.4 (`packageManager`), `bun build --compile`, defines `KILO_VERSION`, `KILO_CHANNEL=latest`, `KILO_BUILD_KIND=release`, `KILO_MODELS_DEV` (a models.dev snapshot taken at build time) |

## License

MIT (`LICENSE`; `packages/opencode/package.json` `"license": "MIT"`), two copyright lines. Copying or quoting prompts,
tool texts or logic requires keeping this notice:

```text
MIT License

Copyright (c) 2026 Kilo Code
Copyright (c) 2025 opencode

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

## How the bytes were captured: Kilo's own `kilo run`, offline

OpenCode 2.2.7's driver embedded its server through the SDK; for 1.x descendants a simpler and closer path works:
**run the CLI itself** (`packages/opencode/src/index.ts run …`, the same code `bun build --compile` packs) under a Bun
preload. `kilo run` serves its session from an in-process server (`Server.Default().app.fetch`), so every outbound
request goes through the global `fetch`.

- Downloads in the session scratchpad, own directories: a shallow clone of `v7.8.32` with `bun install
  --ignore-scripts --frozen-lockfile --filter @kilocode/cli` (1,180 packages, no lifecycle scripts); OpenCode
  `v1.18.26` and `v1.14.19` the same way; a models.dev `api.json` (2026-11-26, sha256 `57f04a38…5be9c5`) standing in
  for the build-time snapshot (`KILO_MODELS_PATH`).
- `driver/preload.ts` (Bun 1.4.0): blocks every outbound socket (net/tls/http/https/dns, `Bun.connect`, WebSocket;
  Unix sockets and child processes stay), replaces `globalThis.fetch` with a mock that answers requests under the
  scenario's base URL from a script (KIT-style SSE: `reasoning_content`, tool-call deltas, usage frames, HTTP errors,
  optional delays) and answers every other host 404 (`answered_by: "driver"`), writes every request in the proxy's
  recorder format (`recording.jsonl`) plus arrival times (`arrivals.txt`), and defines the release globals
  (`KILO_VERSION=7.8.32`, `KILO_CHANNEL=latest`, `KILO_BUILD_KIND=release`).
- `driver/run-kilo.sh <scenario> <out> kit --model=kit/kit.glm-5.3-flash --variant=high --auto`: a clean `HOME`/XDG
  tree, the wrapper's `kilo.json` (scenario `config`), the task as one argv element after `--` (as Harbor passes it),
  stdin `/dev/null`. `driver/run-oc1.sh` does the same for OpenCode 1.x. Tools run for real on scratch files with the
  script's arguments (never a model's); `rg` from the local VS Code install so `glob`/`grep` work (else Kilo downloads
  ripgrep from GitHub, which the driver answers 404).
- `driver/capture.py` wrote `system-prompt-7.8.32.txt`, `tools-7.8.32.json`, `example-request-7.8.32.json` from
  scenario `Fks1`; `driver/summ.py` prints a recording.

Scenarios (`driver/scenarios/`): `Fks1` (shell, parallel read+glob, write, final text; non-ASCII, `2.0e1`),
`Fks2-git` (git repo, AGENTS.md), `Fks3-quirks` (malformed/empty/non-object arguments, unknown tool, wrong type,
missing file, failing command, whitespace text), `Fks5-slowtitle` (title reply delayed 8 s), `ks6-compact`
(a configured 50k window, compaction provoked), `ks1` (no `reasoning: true`), `os1`/`os3-quirks` (the same for
OpenCode 1.x). All with the config the wrapper would write (`harbor.md`): provider id `kit`, package
`@ai-sdk/openai-compatible`, the model registered with `reasoning: true`, `--variant=high`.

## Files

| File | What |
|---|---|
| `prompt-assembly.md`, `system-prompt-7.8.32.txt` | the system prompt's parts, the per-message `<environment_details>`, host values |
| `tools-7.8.32.json` | the 23 tools as sent, Kilo's order (sorted by name) |
| `request-assembly.md`, `example-request-7.8.32.json` | body keys and order, messages, argument text, reasoning, the stream reader, retries |
| `tool-results.md` | result and error wording, caps, the failure paths |
| `side-calls.md` | title (deferred, after the last reply), telemetry, catalogs, downloads |
| `compaction.md` | none with the wrapper's config; what a configured window does; payload pruning |
| `memory.md` | Kilo Memory (off by default), `kilo_local_recall`, board, goals |
| `harbor.md` | our wrapper: install, config, command, environment, what differs from Harbor's `opencode` adapter |
| `driver/` | the offline driver, run scripts, scenarios, capture |

## Kilo against the OpenCode 2.2.7 rebuild (`harnesses/opencode/2.2.7/`)

Columns: OpenCode 2.2.7 (rebuilt, byte-identical offline), OpenCode 1.18.26 (Kilo's parent, measured with the same
driver), Kilo 7.8.32. "=" means as the column to its left.

| Part | OpenCode 2.2.7 | OpenCode 1.18.26 | Kilo 7.8.32 |
|---|---|---|---|
| Request stack | own provider layer `@opencode/ai` (Effect) | Vercel AI SDK `@ai-sdk/openai-compatible` | = (AI SDK 6, `@ai-sdk/provider-utils` 4.0.33) |
| Body keys (custom provider id) | `model, messages, tools, stream, stream_options, [max_completion_tokens], [store], reasoning_effort` | `model, max_tokens, messages, tools, tool_choice, stream, stream_options` | `model, max_tokens, reasoning_effort, messages, tools, tool_choice, stream, stream_options` |
| Output limit | none (provider `openai`) / `max_completion_tokens` | `max_tokens: 32000` | `max_tokens: 32000` (provider `kit`); none for provider `openai` |
| `tool_choice` | absent | `"auto"` | `"auto"` |
| Reasoning effort for a config-registered model | `#high` variant | **none** (no variants for a model the catalog doesn't know) | `reasoning_effort: "high"` with `reasoning: true` + `--variant high` |
| System prompt | agent prompt + `# Your Model` + instructions (≈8.8k chars) | `default.txt` + env + skills (≈9.7k) | **soul** (Kilo persona) + `default.txt` rebranded + env (new lines) + board instructions + skills (≈13.8k) |
| User message | the task as a string | the task **quoted** (`"…"`, `"`→`\"`) as a string | the task unquoted, **as two text parts**: task + `<environment_details>` (message time, cwd, root) |
| Tools | 13, sorted by id + `execute`, `strict: false` | 10, sorted by name | **23**, sorted by name; no `strict` |
| Tool names/arguments | `shell`, `path` | `bash`, `filePath` | `bash`, `filePath` (= 1.x) |
| Argument text | `JSON.stringify(parse(text))` | = | = |
| Unparseable arguments | `{}` + JSON error envelope | call rewritten to tool **`invalid`** `{"tool","error"}` | call **kept**, argument text `{"value":"<raw text>"}`, AI SDK error text |
| Unknown tool | JSON envelope | rewritten to `invalid` | call kept, `Model tried to call unavailable tool 'x'. Available tools: …` |
| Schema failures | repaired before validation; JSON envelope | `The read tool was called with invalid arguments: SchemaError(…)` | `… invalid arguments: ["offset"]: Expected number \| undefined, got "2".` (no repair) |
| Tool-call turn without text | `content: null` | `content: ""` | `content: null` |
| Reasoning sent back | every turn, streamed field | `reasoning_content` every turn | = |
| Title | at turn start, catalog small model, fallback | at turn start, own request (`title.txt`) | **deferred to turn end**: after the last reply, cut by the process exit |
| Shell result | `Exit code: N` lines | output or `(no output)`; exit code not shown | = 1.x |
| Compaction (no `limit` configured) | at 170k estimated (200k default) | never (context 0) | never; plus **payload pruning** at 1.25 MB |
| Side hosts | `models.opencode.ai` | `models.opencode.ai`/`models.dev` | models.dev, **PostHog telemetry**, **ai-gateway.kilo.ai** model list, GitHub (ripgrep) |
| Harbor | `opencode-v2` adapter | legacy `opencode` adapter | **none**: our wrapper |

## What a rebuild has to get right (in order of risk)

1. **The title goes out after the last reply** (`side-calls.md` §1): Kilo defers it to the end of the turn, forks it,
   and `kilo run` exits about 1.5 s later, abandoning it. In a recording it is a request whose client hung up (or is
   missing). This is Hermes's problem again, with no way for `POST_EXIT_WAIT` to help (the process ends itself).
2. **The user message is an array of text parts**, the second one an `<environment_details>` block with a timestamp
   taken from the message's creation time (UTC, seconds); every user message gets one, also synthetic ones after
   compaction.
3. **Malformed and non-object arguments are sent back as `{"value": …}`** with the raw text as a string: a third
   argument-text form beside `model_order`.
4. **Body key order** is the AI SDK's `getArgs` order, with `reasoning_effort` between `max_tokens` and `messages`,
   and `tool_choice: "auto"` always with tools.
5. **23 tools, many of them product features** (board, cron, wake-ups, goals, PR linking, Agent Manager models):
   stubs, but every description byte matters (51 KB of the 65 KB first request).
6. **Host values:** model id, provider id, date, git yes/no, the global config path in the system prompt; message time,
   cwd and worktree root (`/` outside git) in the user message; AGENTS.md as `Instructions from: <path>`.

## Rebuild notes: what `harnesses/opencode/2.2.7/` gives, what must change

**Runner language:** TypeScript (the original's), on Fausth's TS engine as OpenCode's and pi's runners.

**Reusable from the 2.2.7 entry (roughly a third):**
- `run.ts`'s structure: `replay`/`live`, recording reader, verdicts, the title host (launching `title.yaml` through a
  hook, §13.1), host-value loader (`loader.ts`, `{$include}`).
- The stream reader's *contract* (SSE frames, `reasoning_content`, call deltas by index, usage frame) — but the
  AI SDK's reader has different edge rules (finish reasons, missing ids); port from `@ai-sdk/openai-compatible`, not
  from `@opencode/ai`.
- `checks/`: the static-check shape (driver → recording → replay → one-byte change), now with this `driver/`
  (CLI-under-preload) instead of `EmbeddedHost`.
- Argument text `model_order` (Fausth's default) for valid JSON; reasoning on every earlier turn under its field.

**Must change:**
- `wire.ts`: AI SDK body (`max_tokens`, `reasoning_effort` position, `tool_choice`, no `strict`, no `store` unless
  provider `openai`), user content as text parts, `content: null` rule, `{"value": raw}` arguments.
- `harness.yaml`: new prompt (soul + Kilo default + env + board + skills), 23 tools in name order, Kilo's result
  wording, the title agent's prompt and its user text (`Generate a title for this conversation: … Work done so far`).
- The title hook moves from `user_prompt` to **`stop`** (after the last reply), and the replay must accept a title
  request that has no recorded answer.
- Compaction: none with the wrapper's config; if the user sets a window, Kilo's anchored-summary request (a text
  transcript, its own system prompt) and the `What did we do so far?` / summary / `Continue …` shape replace 2.2.7's
  in-thread summary and checkpoint (`compaction.md`).
- Engine texts: plain-text failures (not 2.2.7's JSON envelopes); validator messages from Effect Schema's formatter.

**Rows of `docs/gaps.md` it adds to:**
- *Argument text as the model sent it* (mini's M3): Kilo needs a third form, `{"value": "<raw>"}` for unparseable
  text and `{"value": <json>}` for non-objects (2.2.7 sends the latter too, but `{}` for the former).
- *Host values in the prompt*: date, model, provider, git, config path (system); message time, cwd, root (user, per
  message).
- *A hook's user text without the wrapper* (O4): `<environment_details>` on every user message, the agent-switch
  `<system-reminder>` after compaction, `Continue if you have next steps…`.
- *Check after the last reply*: the deferred title (Hermes's case, covered by `stop` + §13.1), but cut by the exit.
- *Compaction shapes beyond "one user message + newest n"*: Kilo's summary is a separate request over a rendered
  transcript; the new history is a synthetic question, the summary as an assistant turn, and a continue prompt.
- *Include another file*: `title.yaml` again.
- *Engine texts with JSON-escaped values; the host's text for any engine failure* (O3): unknown-tool text lists all
  tool names; schema texts come from Kilo's own formatter.

**New rows proposed (not entered in `docs/gaps.md`):**

| Need | Kilo | Stand-in meanwhile | Proposal |
|---|---|---|---|
| A user message as several content parts (task + host block) | `<environment_details>` as a second text part on every user message | the wire splits the rendered user text at a marker | a host-wire concern only; or `user_prompt`/`pre_request` `add_context` with `part: separate` |
| A side request the harness abandons at exit | the deferred title, cut ~1.5 s after it starts | the replay accepts a request without an answer | none in the spec; a recording flag `abandoned` the verifier accepts for side requests |
| Clearing old tool results in place (pruning) | at 1.25 MB of messages JSON, tool outputs older than the newest 40k tokens become a placeholder (`compaction.prune`) | none (not reached in short runs) | `pre_request` decision that rewrites earlier results (`replace_context` with `messages` refs, the compaction row's proposal) |

## Not verified

- No run of the released binary: bytes come from the tag's TypeScript in Bun 1.4.0 (release: Bun 1.4.4). The
  recording run is the check.
- The build-time models.dev snapshot (stood in by the 2026-11-26 file); with provider id `kit` the catalog doesn't
  change any request (the model is config-only).
- KIT's answer to `reasoning_effort: "none"` in the title request (sent because the model is marked `reasoning: true`;
  `ProviderTransform.smallOptions`).
- The install on a task image (npm, the platform package), ripgrep's download from github.com inside a container.
- Headers are not compared (`user-agent: Kilo-Code/7.8.32 ai-sdk/provider-utils/4.0.33 runtime/bun/…`,
  `http-referer: https://kilocode.ai`, `x-title: Kilo Code`, `x-session-affinity`, `x-session-id`).
