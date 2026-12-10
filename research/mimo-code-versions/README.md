# MiMo Code 0.1.17: the model-facing layer, diffed against OpenCode

Phase 1 of a round-5 entry (`docs/briefs/new-entry.md`, `docs/plan-automation.md` §5), done 2026-11-26 from source,
offline. Scope: what MiMo Code sends to the model endpoint (and any other host) in a headless single-task run as
Harbor 0.27.0's `mimo` adapter starts it, `mimo --model=<p>/<m> run --format=json --thinking
--dangerously-skip-permissions -- <task>`, Terminal-Bench, Chat Completions through Mouseion's proxy. TUI, desktop,
ACP, MCP, teams/actors beyond what a single task triggers are out of scope except where they change those bytes.
Nothing was committed; MiMo's loop never talked to any endpoint; no model was called; nothing was signed in to.

**Version (for the user to confirm):** not on the Harness Leaderboard; the latest stable release as of 2026-11-26 is
**0.1.17** (GitHub release 2026-11-13, npm `@mimo-ai/cli` dist-tag `latest`; `preview` is 0.1.15).

## The headline: MiMo forked OpenCode **1.14** once and diverged

MiMo Code is "a fork of OpenCode" (`README.md` § Relationship to OpenCode) published as one squashed commit
("Initial open-source release of MiMo Code", 2026-06-11, 3,940 files). It does **not** merge upstream (no
`.opencode-version`, no merge tooling; single upstream changes are ported by hand, e.g. "bump ai-sdk providers to
match upstream opencode dev"). The fork point, by matching file hashes of `packages/opencode/src` in the initial
commit against every OpenCode 1.x tag (`git ls-tree` blob ids): **OpenCode `v1.14.19`** (commit
`27db54c859be74aa4caed3e58ae14ecc8bc34b30`, 2026-04-20) is the closest tag, 280 of its 521 files identical
(v1.14.17–20 within 4 files; later and earlier tags fall off). At 0.1.17 (source moved to `packages/cli/src`, 1,137
files) 186 files are still identical to v1.14.19. Like Kilo, MiMo sends requests through the **Vercel AI SDK**
(`@ai-sdk/openai-compatible` 2.0.41, **patched**), not 2.x's provider layer. The diff below therefore has three
columns: OpenCode 2.2.7 (rebuilt), OpenCode 1.14.19 (the fork point, run through the same offline driver), MiMo 0.1.17.

MiMo then rebuilt much of the harness around **long-running agents**: a file-based memory system in the system
prompt, a **checkpoint-writer sub-agent** that fires at token thresholds, checkpoint-based context rebuilds instead
of plain compaction, actors/teams, cron, goals ("dream"/"distill" self-improvement, off by default), and a
Claude-Code-like tool set.

## Sources

| What | Pin |
|---|---|
| Canonical repo | https://github.com/XiaomiMiMo/MiMo-Code |
| Tag | `v0.1.17` → `3704f8d8854cb5c4d4a73ff82c0a1d1008b8a564` ("chore: bump version to 0.1.17 (#2803)", 2026-11-13 15:46 +0800) |
| npm `@mimo-ai/cli@0.1.17` (thin launcher, 6 files; the binary comes from Xiaomi FDS or GitHub) | shasum `31a65d1bb8c868bb7002e4db1044b6fc605c28a5`, integrity `sha512-W3pI7a/2OEPp37lZ8mnGR81/cYlVFHTNlMGdduSk7CBosgpvBfkdSOfuQeXR/V0ctrIOQ3z/nsGu57Ah9etPdA==` |
| GitHub release asset `mimocode-linux-x64.tar.gz` (what Harbor's install script fetches, from FDS) | sha256 `0e08c70e20a67995f0da7ed32af28a8f3621e7269213db6f29fd26cb64cd52b0` (musl: `55e3e693…0e60`, baseline: `92b0d0e5…d66a`) |
| Fork point | OpenCode `v1.14.19`, `27db54c8…` (2026-04-20); MiMo's initial commit `8e5cc8a84b91af38eefde2d2bf054216d880d82f` |
| Release build | Bun 1.3.14 (`packageManager`), `bun build --compile`, defines `MIMOCODE_VERSION`, `MIMOCODE_CHANNEL`, `MIMOCODE_MIGRATIONS`; models.dev snapshot generated at build time |

## License

MIT (`LICENSE`; `packages/cli/package.json` `"license": "MIT"`), two copyright lines; the repo also ships
`USE_RESTRICTIONS.md` (Xiaomi's use restrictions: no unlawful, military, malicious-cyber use, no "autonomously
executes high-risk actions without appropriate human oversight", …). It is not part of the MIT text; it reads as
terms of use of MiMo Code. Our use (offline source reading, recording benchmark runs in sandboxed containers) fits
it, but **the user may want to read it** (`--dangerously-skip-permissions` runs are autonomous by design).
Copying or quoting prompts, tool texts or logic requires keeping this notice:

```text
MIT License

Copyright (c) 2026 MiMo Code, Xiaomi Corporation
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

## How the bytes were captured: MiMo's own `mimo run`, offline

The same approach as Kilo's (`../kilo-versions/README.md`): the CLI itself (`packages/cli/src/index.ts`, with
`packages/cli/bunfig.toml`'s preload and `--conditions=browser` as MiMo's dev launcher) under `driver/preload.ts`
(every outbound socket blocked, `globalThis.fetch` mocked: scripted SSE for the proxy's base URL, 404 for every other
host, recorder-format `recording.jsonl`, `arrivals.txt`; release globals `MIMOCODE_VERSION=0.1.17`,
`MIMOCODE_CHANNEL=latest`). Downloads in the scratchpad: a shallow clone of `v0.1.17` with `bun install
--ignore-scripts --frozen-lockfile --filter @mimo-ai/cli` (1,013 packages; bun applies `patchedDependencies`, so the
patched AI SDK is what ran), a blobless clone of OpenCode's history for the fork-point search, OpenCode `v1.14.19`
installed the same way, the models.dev `api.json` of 2026-11-26 (`MIMOCODE_MODELS_PATH`). Harbor's own config and
command were rendered offline from `mimo.py` (`harbor.md`) and `driver/run-mimo.sh` reproduces them: the config at
`$XDG_CONFIG_HOME/mimocode/mimocode.json`, `MIMOCODE_FAKE_VCS=git`, the task as one argv element, stdin `/dev/null`,
`--thinking --dangerously-skip-permissions`.

Scenarios (`driver/scenarios/`), all with provider id **`kit`** (Harbor's default `openai/…` crashes, below) and the
model's `variants: {high: {reasoningEffort: "high"}}` + `--variant high`: `Fms1` (shell, parallel read+glob, write,
final text), `Fms2-git` (git repo, AGENTS.md), `Fms3-quirks` (malformed/empty/non-object arguments, unknown tool,
wrong type), `Fms5-slowtitle` (title delayed 8 s), `Fms6-checkpoint` (a reply reporting 61,000 prompt tokens: the
checkpoint writer fires), `Fms7-repair` (camelCase keys, a capitalised tool name), `Fms8-delete` (`rm` under
`--dangerously-skip-permissions`), `mr-variants`/`mr-options` (the two ways to set the effort), `ms1` (no variants); `os1`/`os3-quirks` for OpenCode 1.14.19. `driver/capture.py` wrote
`system-prompt-0.1.17.txt`, `tools-0.1.17.json`, `example-request-0.1.17.json` from `Fms1`.

## Files

| File | What |
|---|---|
| `prompt-assembly.md`, `system-prompt-0.1.17.txt` | the system prompt (35k chars), the user-side `<system-reminder>`s, the frozen prefix, host values |
| `tools-0.1.17.json` | the 17 tools as sent, MiMo's order |
| `request-assembly.md`, `example-request-0.1.17.json` | body keys and order, messages, argument text, the `invalid` rewrite, the stream reader |
| `tool-results.md` | result and error wording, caps, the crash on non-object arguments |
| `side-calls.md` | the title (structured output, at turn start), the checkpoint writer, analytics, catalogs |
| `compaction.md` | checkpoints at 5 % steps, context rebuilds, compaction at 900k, elision |
| `memory.md` | the memory system (MEMORY.md, notes, checkpoints, `memory`/`history` tools), dream/distill |
| `harbor.md` | Harbor's `mimo` adapter: unpinned install, the `openai` crash, effort; what our wrapper must change |
| `driver/` | the offline driver, run scripts, scenarios, capture |

## MiMo against the OpenCode 2.2.7 rebuild (`harnesses/opencode/2.2.7/`)

"=" means as the column to its left.

| Part | OpenCode 2.2.7 | OpenCode 1.14.19 (fork point) | MiMo 0.1.17 |
|---|---|---|---|
| Request stack | `@opencode/ai` (Effect) | Vercel AI SDK, openai-compatible | = (AI SDK 6.0.168, openai-compatible 2.0.41 **patched**: lenient tool-call stream, generated ids, audio/video parts) |
| Provider id `openai` + openai-compatible (Harbor's default) | works | crashes (`sdk.responses is not a function`) | **crashes** the same way |
| Body keys (custom id) | `model, messages, tools, stream, stream_options, [max_completion_tokens], [store], reasoning_effort` | `model, max_tokens, messages, tools, tool_choice, stream, stream_options` | `model, max_tokens, reasoning_effort, messages, tools, tool_choice, stream, stream_options` |
| Output limit | none (`openai`) | `max_tokens: 32000` | `max_tokens: 128000` (`DEFAULT_OUTPUT_TOKEN_LIMIT` for an unknown model) |
| Reasoning effort | `#high` variant | none for a config-only model | only with configured `variants` (or model `options.reasoningEffort`) + `--variant high`; levels otherwise come from models.dev's `capabilities.efforts` |
| System prompt | agent prompt + `# Your Model` + instructions (≈8.8k) | `default.txt` + env + skills (≈9.3k) | MiMo's `default.txt` (Claude-Code-like) + **`# Memory system`** + 21 built-in skills + AGENTS.md, joined by `\n\n` (≈35k); **no date, no model name, no env block** |
| Frozen prefix | — | — | the system prompt is frozen per session (`SessionPrefixSnapshot`); changes go to user-side reminders |
| User message | the task as a string | the task **quoted** (`"…"\n`) as a string | the task quoted (`"…"\n`) + 2 `<system-reminder>` parts (session env; memory paths) |
| Tools | 13, sorted by id + `execute`, `strict: false` | 10, registry order | **17**, registry order: `bash, read, glob, grep, edit, write, notebook_edit, actor, webfetch, mcp_tool_search, skill_search, skill, memory, history, task, cron, mcp_tool_use` |
| Tool parameter names | `path`, `command` | `filePath`, `oldString` | `file_path`, `old_string`, `new_string`, `replace_all` (Claude Code's) |
| Unparseable arguments / unknown tool | JSON envelope | call rewritten to **`invalid`** `{"tool","error"}`, answered `The arguments provided to the tool are invalid: …` | the same rewrite, answered `The tool call is invalid: …` |
| Wrong type (`"2"` for a number) | repaired | accepted as a string (line labels become `02:`) | = 1.14.19 |
| Arguments not an object | `{"value": …}` | sent back raw (`[1,2]`) | **the session crashes** (`UnknownError … expected record, received array`), Harbor raises |
| Tool-call turn without text | `content: null` | `content: ""` | `""` |
| Title | turn start, catalog small model, fallback | turn start, `title.txt`, plain text | turn start, **a `StructuredOutput` tool call**, 2 system messages, `max_tokens` 128000 |
| Context management | compaction at 170k | compaction (none without a window) | **checkpoint writer** every 5 % of the window (50k tokens for an unknown model); at 900k a rebuild from the checkpoint (compaction only as a fallback) |
| Side hosts | `models.opencode.ai` | `models.dev` | models.dev, **`tracking.miui.com` analytics** (per model call, tool call, agent request), GitHub (ripgrep) |
| Harbor | `opencode-v2` adapter | legacy `opencode` adapter | `mimo` adapter, but it installs **"latest" unpinned** from Xiaomi's FDS |

## What a rebuild has to get right (in order of risk)

1. **The checkpoint writer** (`side-calls.md` §2, `compaction.md`): a sub-agent request that **reuses the main
   request's system prompt and first user message byte for byte** (prefix-cache parity), appends a 15.7k-char
   checkpoint prompt, offers a narrower tool set, runs a small agent loop (read/write checkpoint.md, MEMORY.md), and
   gets up to three validation nudges. It fires each time the reported context crosses another 50,000 tokens:
   most Terminal-Bench runs with GLM will hit it, concurrently with the main loop.
2. **The frozen system prefix** and the user-side `<system-reminder>`s (session environment, memory paths with the
   session id and project id, later loop-streak and other reminders).
3. **The task quoting** (`"` + task with `"` → `\"` + `"` + `"\n"`, from 1.x's argv handling and the empty stdin).
4. **The `invalid` rewrite** of failed calls in the history (name and argument text replaced).
5. **Body:** AI SDK order with `max_tokens: 128000`; reasoning on every turn under `reasoning_content`.
6. **The title as a forced tool call**, sent first, concurrent with the first main request.

## Rebuild notes: what `harnesses/opencode/2.2.7/` gives, what must change

**Runner language:** TypeScript, on Fausth's TS engine.

**Reusable (less than for Kilo, perhaps a quarter):** `run.ts`'s replay/live skeleton, recording reader, verdicts;
the title-host pattern (a hook launching `title.yaml`, §13.1); `loader.ts` (`{$include}`, host values); the
`checks/` shape with this `driver/`. A Kilo rebuild, if done first, shares the whole AI-SDK wire (`wire.ts`: key order,
user parts, the stream reader, `reasoning_content`): **build Kilo's wire first and reuse it here**.

**Must change:** everything prompt- and tool-related (MiMo's own prompt, memory section, skills, 17 tools with
Claude-Code parameters), the user-message reminders, the `invalid` rewrite (a `post_response` rename with new
argument text), the title (structured output: a title harness with one tool and a host-side check of the call), and
a new binding for the **checkpoint writer** (a side run forking the main prefix, launched from a `pre_request` hook
on reported tokens, with its own loop and nudges). Compaction proper (900k) can stay unbuilt for Terminal-Bench.

**Rows of `docs/gaps.md` it adds to:**
- *A hook on the reply before its calls run* (rename, drop, re-send): the `invalid` rewrite of unknown tools and
  unparseable arguments (2.2.7's O5/O1 neighbourhood; Hermes D3).
- *Host values in the prompt*: the task quoting (like mini's M4, known only at run time), session dir, git root,
  platform, memory paths with ids in the user message; data paths in the system prompt.
- *A hook's user text without the wrapper* (O4): MiMo's `<system-reminder>` parts (session env, memory paths,
  loop-streak, uncommitted-changes hints).
- *Compaction shapes beyond "one user message + newest n"*: checkpoint-based rebuilds (`compaction.md`).
- *A decision that ends the run*: a non-object argument ends the session with an error.
- *Include another file*: `title.yaml`, the writer's file.
- *No schema check at all* / *Repair arguments*: MiMo accepts a string where a number is expected (zod coercion is
  absent: the value passes as a string).

**New rows proposed (not entered in `docs/gaps.md`):**

| Need | MiMo | Stand-in meanwhile | Proposal |
|---|---|---|---|
| A side run that forks the parent's context (same system prompt and leading messages, then its own prompt, tools and loop) | the checkpoint writer (and actor forks) | the host builds the child's first request from the parent's last one | §13.1 launch with `context: inherit_prefix` (the parent's system + messages up to a boundary) and its own `tools`; a token-threshold trigger as a `post_response` condition on `usage` |
| A system prompt frozen at session start; later changes as user-side reminders | `SessionPrefixSnapshot` | authoring step (the prompt is fixed per run anyway) | none needed for single runs; O4 for the reminders |
| A side request whose answer must be a tool call (structured output) | the title (`StructuredOutput`, `tool_choice: auto`), the writer's `CHECKPOINT_COMPLETE` | title harness with one tool; host checks the call | none: fits §13.1 with a one-tool harness |
| A user message as several content parts | task + 2 reminders | wire splits at markers | as in Kilo's README (host-wire concern) |

## Not verified

- No run of the released binary (Bun 1.3.14 build); bytes come from the tag's TypeScript in Bun 1.4.0.
- The FDS download and what "latest" resolves to on a given day (Harbor's install is unpinned, `harbor.md`).
- The checkpoint writer beyond its first requests and nudges (its tool calls on real files, task-state ops), the
  context rebuild at overflow, compaction at 900k.
- KIT's answer to `max_tokens: 128000` (GLM-5.3-Flash's real output limit may be lower: a 400 would make every
  request fail; check in the smoke run).
- Headers are not compared (`user-agent: mimocode/0.1.17 ai-sdk/provider-utils/4.0.23 runtime/bun/…`,
  `x-session-affinity`).
