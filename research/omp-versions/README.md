# omp (oh-my-pi) 19.2.1: the model-facing layer, diffed against pi 1.5.2

Phase 1 of a round-5 entry (`docs/briefs/new-entry.md`; `docs/plan-automation.md` §5: "what a descendant keeps and
changes, diffed against its parent's rebuild"), done 2026-11-26 from source and the released binary, offline. Scope:
what omp sends to the model endpoint (and anywhere else) in a headless single-task run, `omp -p --mode json`, as our
own Harbor wrapper would start it (omp has no Harbor adapter), Terminal-Bench, an OpenAI-compatible Chat Completions
endpoint. Nothing was committed; omp's loop never talked to any endpoint but a scripted stub on `127.0.0.1` under a
network jail; no model was called; nothing was signed in to.

**Version (for the user to confirm):** not on the Harness Leaderboard. The latest stable release on 2026-11-26 is
**19.2.1** (GitHub release 2026-11-25 17:10 UTC, npm 17:25 UTC). The survey's 19.2.0 (same day, 08:32 UTC) is
superseded; in this layer 19.2.1 changes the system prompt (a new `agent://<id>/model` and `/effort` line under
Internal URLs), the `bash` tool description (one new line on `o2ctl services`) and adds the leftover-processes reminder
(`side-calls.md` §3), checked with `git diff v19.2.0 v19.2.1 -- packages/coding-agent/src/prompts` (6 files). omp releases several times a week (19.0.0 on 2026-11-18 → 19.2.1 on
11-25), so the pin will be stale within days; the brief's rule (latest stable when the round starts) gives 19.2.1.

## The headline: omp forked from pi **0.31.1**, ten months before pi 1.5.2, and kept almost nothing of its bytes

omp's history contains pi-mono's: the last upstream commit is Mario Zechner's `97d081a2` (2026-01-02 09:45 UTC, pi
**v0.31.1** plus two commits: an `[Unreleased]` changelog stub and one Gemini retry fix), merged as `b85d3f6a` "merge(pi/main): integrate upstream changes through v0.31.1" the same
day. No commit by pi's author after that date is in omp's history, and every "Merge upstream main" since is omp's own
`main` into contributor branches. So the parent in the family tree is **pi 0.31.1** (January 2026, npm scope
`@mariozechner`); our rebuilt pi 1.5.2 (November 2026, `@earendil-works`) is a ten-month-later sibling of that parent.
The GitHub repo is not marked as a fork (`fork: false`). Checked again on 2026-11-26 with the GitHub API
(`commits?author=badlogic`: newest 2026-01-02; `b85d3f6a`'s parents `1cee37cf…`, `97d081a2…`). pi-mono's own history
was rewritten later (its tag `v0.31.1` is `d78a245c`, the same release commit omp carries as `e3266778`, same time
and message), so the fork point is named by version and date, not by a hash in today's pi repo.

What survived is the skeleton, not the text: the package names (`pi-ai`, `pi-agent-core`, `pi-coding-agent`, `pi-tui`
under `@oh-my-pi/*`, all at 19.2.1), the `PI_*` environment variables (`PI_CODING_AGENT_DIR`, `PI_NO_TITLE`, …), the
provider abstraction and its request rules (stream + usage, `store: false`, `reasoning_effort`, reasoning sent back
under the field it streamed in, arguments re-serialised from the parsed object), "Tool X not found", "Validation
failed for tool", compaction's `keepRecentTokens` 20000 and its split-turn summary format. Everything the model reads
is new: system prompt (13.1k chars vs pi's 2.5k), 11 tools (vs 4), tool result formats, the first user message,
compaction's default shape, retry injections. **Reuse of the pi rebuild is limited to the wire skeleton** (`wire.ts`'s
stream parser and reasoning rules, with changed key order and content rules); the harness file, tools and compaction
are new work.

## Sources

| What | Pin |
|---|---|
| Canonical repo | https://github.com/can1357/oh-my-pi (Bun monorepo: `packages/{ai,agent,coding-agent,catalog,natives,snapcompact,…}`, Rust crates in `crates/`) |
| Tag | `v19.2.1` → `b55cd1bb664d8ab46ddc77f2a34eb47555dbf1ac` (2026-11-25 16:17 +01:00) |
| Release binary (what was run) | `omp-linux-x64` (Bun `--compile` single file, 308,578,480 bytes) sha256 `e8b937f9bf023baa147bdd300ad5421af0a6ef8b1f350c47a9a93d5fca94feca` (matches the release's `SHA256SUMS.txt`) |
| npm `@oh-my-pi/pi-coding-agent@19.2.1` | shasum `c35516b9d09c003d1760736bc520ed93e702cb4f`, integrity `sha512-9bDPzpbdwNhsW/PoLwdATmZltxxt50ab9uh0gTTXIlLJkajdwGhJwgdVCZE/WCRMadG0cVN2EkdOuKnhQUShRg==` (`bin: omp → src/cli.ts`, TypeScript run by Bun) |
| npm `@oh-my-pi/pi-ai@19.2.1` | shasum `dff8eaae9a35b8b3caf4ca18eb0f8fc31a4e734a` |
| npm `@oh-my-pi/pi-agent-core@19.2.1` | shasum `3f3312d2f038f16c298ef31a35abd52e81ae86c4` |
| npm `@oh-my-pi/pi-natives@19.2.1` (the Rust N-API addon loader) | shasum `b616ba65fc7393adc08cb1812aa955d8570dbe71` |
| Fork point | pi-mono `97d081a298ff1bec2f74e81df913b50a4c5c028f` (v0.31.1 + 1), merged in omp `b85d3f6aa4ed` (2026-01-02) |
| Harbor 0.27.0 | no omp adapter (`harbor/agents/installed/` has `pi.py`, which omp's config dir variable still matches) |

## License

MIT (`LICENSE`, root and `packages/coding-agent/package.json` `"license": "MIT"`), three copyright lines. Copying or
quoting prompts, tool texts or logic requires keeping this notice; `crates/builtins` carries ported third-party code
under its own licences (`crates/builtins/LICENSE`, `THIRD-PARTY-NOTICES.txt`):

```text
MIT License

Copyright (c) 2025 Mario Zechner
Copyright (c) 2025-2026 Can Bölük
Copyright (c) 2026 Stencil Labs, Inc.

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

## Method: the release binary, offline, against a scripted stub

No user namespaces on this host, and the binary is a Bun single-file executable (no JS preload), so the captures
reuse round 3's seccomp jail (`drivers/netjail.c`, from `../grok-build-versions/drivers/`): every `connect`/`send*` to
anything but loopback or a Unix socket is refused and logged, DNS queries are parsed, logged and refused, `io_uring`
is off. `drivers/sstub.py` is a scripted endpoint on `127.0.0.1`: it records every request (request line, headers in
order, raw body) and answers model requests from a JSON script with KIT-style SSE (`reasoning_content` deltas, content,
tool-call deltas by index, a usage chunk) or holds them open; `drivers/scap.py` starts both (`env -i`, scratch `HOME`
with the wrapper's `models.yml`/`config.yml` from `drivers/scenarios/`), waits, and ends the process group.
Tools ran for real on scratch files with the script's arguments (never a model's), in omp's own in-process bash.

| Run | Script | What it shows |
|---|---|---|
| `r1` | none (held) | the first request alone; external DNS lookups at start |
| `r2` | none | git repo + `AGENTS.md` in the cwd |
| `s1` | `s1.script.json` | parallel `bash`+`read`, `write`, final text: requests 1–3 |
| `s2` | `s2.script.json` | unknown tool, malformed JSON, wrong type, failing command, missing file, 3000-line output, `todo init` (→ a title side call), stale-tag `edit` |
| `s3` | `s3.script.json` | window 64000, reported usage 58,040 → mid-turn **handoff** compaction |
| `s4` | `s4.script.json` | empty reply and a reasoning-only `length` stop → retry injections |
| `s5` | `s5.script.json` | window 64000, usage stepping 42k → 53k → **speculative** handoffs in the background, then a blocking one |
| `s6` | `s6.script.json` | 108 KB bash output (spill), parallel bash calls (busy-shell copy), 3000-line read (paging), valid `edit`, `glob`, `grep` |
| `s7` | `s7.script.json` | the same file read twice (per-turn pruning; did not fire on a small file) |

`drivers/run1.sh` runs one scenario (`SP=<scratch> run1.sh <label> <port> <script|-> <task>`; `WIN=` sets the window,
`AGENTS=1` adds a git repo and `AGENTS.md`); the command is `omp -p --mode json --thinking high "<task>"` with
`env -i HOME=<scratch home> PATH=… MOUSEION_PROXY_KEY=stub-key TERM=dumb`. `drivers/omp-render.py` wrote this
folder's files (host values as `${CWD}`, `${DATE}`, `${OS_RELEASE}`).

**Re-checked 2026-11-26 (resumed session).** The first attempt's downloads were gone; the binary was fetched again
(same sha256), the source re-cloned at the tag, and every scenario re-run. The system prompt, the tools and the first
message re-render **byte-identical** to the first attempt's files. Corrections from the re-check: a context file is
written as `<file path=…>\n<text>\n</file>` (no `<content>` tag; `prompt-assembly.md`); title side calls carry their
**own** `x-session-id`, and each title is followed by a second **card** request (`side-calls.md` §1); handoffs carry
`<id>:side:<hex>`; compaction also runs **speculatively** (`compaction.md`); stop-time reminders and per-turn
pruning of earlier `read` results exist (`side-calls.md` §3, `compaction.md`). Run `s2`'s script gained a title entry
(the first attempt's title request had consumed the `edit` reply, so the stale-tag case never ran).
`drivers/omp-config-defaults-19.2.1.json` is `omp config list --json` (648 settings, defaults) from the same binary.

## Files

| File | What |
|---|---|
| `system-prompt-19.2.1.txt` | the system message as sent (13,122 chars with placeholders; 13,126 in run `s1` with its cwd-free host values), host values as placeholders |
| `first-messages-19.2.1.txt` | the first user message: a date/cwd `<system-reminder>` part, then the task part |
| `prompt-assembly.md` | the Handlebars template, its 40-odd switches and their defaults, the blocks after it, host values |
| `tools-19.2.1.json` | the 11 tools exactly as sent, in order (18,367 bytes compact) |
| `request-assembly.md`, `example-request-19.2.1.json` | body keys and order, headers, messages, argument text, reasoning, max tokens, retries; example bodies from the captures |
| `tool-results.md` | wordings of read/bash/write/edit/glob/grep/todo results and of the failure paths; caps, spill, host state in the texts |
| `side-calls.md` | title + card on `todo init`, handoffs, retry injections and stop-time reminders, subagents, other hosts |
| `compaction.md` | threshold, method chain, blocking and speculative handoffs, what replaces the history, per-turn pruning |
| `memory.md` | memory systems (all off by default); what persists |
| `harbor.md` | our wrapper: install, config, command, what differs from Harbor's `pi` adapter |
| `drivers/` | jail, stubs, capture and render scripts, scenarios, the settings dump |

## omp 19.2.1 against the pi 1.5.2 rebuild (`harnesses/pi/1.5.2/`)

"=" means as pi. Everything is for a custom `openai-completions` provider without `compat` overrides, `--thinking high`.

| Part | pi 1.5.2 (rebuilt, byte-identical) | omp 19.2.1 |
|---|---|---|
| Lineage | — | fork of pi **0.31.1** (2026-01-02), no upstream merges since |
| Runtime | Node, esbuild bundle (`dist/bundle/cli.js`) | Bun-compiled single binary + Rust N-API addon (`pi-natives`: shell, search, AST, tokenizer) |
| Endpoint config | `models.json` (`PI_CODING_AGENT_DIR`) | `models.yml` (same variable; a `models.json` is migrated to YAML), default role in `config.yml` |
| Request stack | pi-ai 1.5.2 + OpenAI SDK 7.19 | `@oh-my-pi/pi-ai` 19.2.1, own `fetch` |
| Headers | `User-Agent: pi/1.5.2 (linux; node/…; x64)`, `X-Stainless-*` | `Accept: text/event-stream`, `User-Agent: omp/19.2.1`, **`x-session-id`**: the session's UUIDv7 on main requests, `<it>:side:<16 hex>` on handoffs, a second UUIDv7 on title/card requests; no `X-Stainless-*` |
| Body key order | `model, messages, stream, stream_options, store, max_completion_tokens, tools, reasoning_effort` | `model, messages, stream, stream_options, store, tools, [tool_choice], max_completion_tokens, reasoning_effort` |
| `max_completion_tokens` | `maxTokens` clamped by a chars/3.5 estimate | `maxTokens`, fitted near the window end with a **local BPE tokenizer** (+10 % margin, 16 per message, −64 headway) |
| System role | `system` (with `supportsDeveloperRole: false`) | `system` by default for a custom host; blocks joined with `\n\n` into one message |
| System prompt | 2.5k chars: tool list, rules, pi docs paths, `<cwd>` | **13.1k chars**: persona, engineering rules, internal URLs, tool inventory, mounted bash commands, tool policy, delegation, workflow, delivery, eval-prelude guidance, `<project-context>` (OS release, arch, model, AGENTS.md) |
| Date / cwd | cwd in the system prompt, no date | **in the first user message**: `<system-reminder>Today: …; current working directory: '…'…` |
| User content | list of text parts | = (list of text parts; reminder + task) |
| Tools | read, bash, edit, write (4) | read, bash, edit, eval, glob, grep, task, wait, todo, web_search, write (11, 18.4 KB); `edit` takes a hashline patch language; `bash` is omp's in-process bash 5.3 with 90+ builtins |
| Tool-call-only assistant turn | `content: null` | `content: ""` |
| Reasoning sent back | every assistant turn, streamed field name | = |
| Argument text | `JSON.stringify(parsed)` (`model_order`); malformed → `"{}"` | `JSON.stringify(parsed or repaired)`; unrepairable → **`{"__parseError":"…","__rawJson":"…"}`** (raw text bounded to 512 chars) |
| Wrong argument type | pi-schema error | coerced where possible (`"path": 5` read as `"5"`) |
| Tool results | pi's texts (`(no tool output)`, 2000 lines / 50 KB) | hashline reads `[file#TAG]\nN:line`, raw bash output + `\n\nCommand exited with code N`, `(no output, exit code 0)`, spill to `local://N.log` above 50 KB |
| Unknown tool | `Tool x not found` | = (plus "Did you mean …" when a name is close) |
| Retries of a bad reply | none (pi drops or compacts) | **`<system-injection>` user messages**: empty stop, reasoning-only `length` stop (reply dropped), unexpected stop, tool-call loop (5 identical), thinking loop |
| Compaction trigger | window − 16384 | window − max(16384, 15 % of window) (200k → 170,000) |
| Compaction shape | separate summary request (own system prompt), summary as first user message + newest ~20k | method chain `remote → snapcompact → handoff → shake → soft`; for a text-only custom model the **handoff**: the conversation itself + a handoff instruction, `tool_choice: "none"`; then `[system, user: reminder + "Context replaced…<handoff>…</handoff>", kept messages]`; **speculative** handoffs in the background from 87.5 % of the threshold, concurrent with main requests |
| Earlier tool results | never changed | **pruned every turn**: a superseded `read` (≥ 50 tokens, within the newest 8k tokens) becomes `[Superseded by a newer read of this file]` |
| Stop-time checks | none | final answer with open todo items → `<system-reminder>` and continue (3×); leftover background processes → reminder |
| Side calls in print mode | none | **title + card** on every `todo init` (`title.refreshOnReplan`): own system prompts, `<chat>` digest, `temperature: 0`, 1024 tokens, effort `minimal`, own session id; **subagents** (`task`) run whole child sessions in-process |
| Retries (HTTP) | 3 agent retries | `retry.maxRetries` 10, base 500 ms |
| Other hosts | none | model-catalog refreshes at start (`catalog.stencil.so`, `hyper.charm.land`, `coding-intl.dashscope.aliyuncs.com` seen in DNS), none to the model endpoint |
| Prompt perturbation | — | per-install paraphrases of prompt and tool texts, keyed by install id; **off** unless a catalog rule or `OMP_PROMPT_PERTURBATION=1` |

## What omp sends (short)

One streamed Chat Completions request per step: `{"model","messages","stream":true,"stream_options":{"include_usage":
true},"store":false,"tools","max_completion_tokens","reasoning_effort"}`, headers with `x-session-id`. One system
message of 13.1k chars (`system-prompt-19.2.1.txt`); the first user message has two text parts, a date/cwd
`<system-reminder>` and the task. 11 tools (18.4 KB). History is append-only: assistant turns with `content` (`""` when
only calls), `reasoning_content` and `tool_calls` whose arguments are the parsed object re-serialised; `tool` messages
with omp's result texts. A reply with no text and no call, or a reasoning-only reply cut at `length`, gets a
`<system-injection>` user message and the request goes again. Past window − max(16384, 15 %) it asks the same model,
in-thread with `tool_choice: "none"`, for a handoff document, and restarts the history from it; between 87.5 % of that threshold and the threshold the same handoff request runs in the
background, concurrently with the main loop. A `todo init` call starts a title request and, after its reply, a
title-card request (own session id). Earlier `read` results can be overwritten by a placeholder when the file is read
again; a final answer with open todo items gets a reminder and another turn. The first request of a 32 KB body (13.1k system + 18.4k tools) is about 8–9k tokens.

## Rebuild notes

**What carries over from `harnesses/pi/1.5.2/`:** the stream parser (pi-ai's lineage: `reasoning_content` /
`reasoning`, tool-call deltas by index, usage chunk), reasoning sent back under its streamed field on every assistant
turn, user content as a list of text parts, call ids unchanged, `role: tool` results, "Tool X not found". With changes:
the key order (`tools` before `max_completion_tokens`), `content: ""`, headers (`x-session-id`, no Stainless), and the
max-tokens rule. Everything else is new: prompt and its template switches, the 11 tools and their result formats, the
retry injections and stop-time reminders, the handoff compaction (blocking and speculative), per-turn pruning, the
title + card bindings, and the argument text of malformed calls. Measured against what the rebuild has to carry, omp is
much closer to a new harness than to a pi variant: pi's `wire.ts` is the only file worth copying.

**Runner:** TypeScript on Fausth's TS engine, as pi's. omp itself runs on Bun; the runner needs no Bun (it rebuilds the
request bytes, not omp's runtime). The tokenizer used for `max_completion_tokens` near the window end lives in the Rust
addon (`pi-natives`); a TS runner needs the same BPE (which one is to be read from `packages/agent/src/tokenizer.ts`
before phase 2) or must leave the last ~10 % of the window uncovered.

**Rows of `docs/gaps.md` this adds to:**

| Row | omp |
|---|---|
| Repair arguments before the schema check | `parseJsonWithRepair` repairs some malformed JSON and runs the tool with the result; type coercion (`5` → `"5"` for a string path) |
| A hook on the reply before its calls run | **yes, 5 kinds**: empty stop, reasoning-only `length` stop (dropped), unexpected stop, tool-call loop, thinking loop: each a `<system-injection>` user message and a re-send (`retry` + nudge, unwrapped) |
| Compaction shapes beyond "one user message + newest n" | handoff: an in-thread request (`system`, `tools` and `tool_choice: "none"` needed in the hook input, as OpenCode's O6) and a replacement user message that **merges** the date reminder with the handoff text, then kept messages |
| Host values in the prompt | OS release, arch, model in `<project-context>`; date and cwd in the first user message's first part |
| A hook's user text without the wrapper | the injections and the handoff message are omp's own wrappers (`<system-injection>`, "Context replaced…") |
| System prompt and tools in the `pre_request` input | the handoff request re-sends the main system prompt and tools |
| Argument text as the model sent it | not this one: omp re-serialises (`model_order`) |
| Calls left out of later requests | a reasoning-only reply cut at `length` is dropped from history |
| Check after the last reply | **yes**: a final answer with open todo items gets a `<system-reminder>` user message and another turn (≤ 3); leftover background processes likewise (`side-calls.md` §3). Nothing is sent after exit (in-flight titles are aborted) |

**New rows proposed (not added to `docs/gaps.md`):**

| Need | omp | Stand-in | Proposal |
|---|---|---|---|
| **Argument text of an unparseable call is a diagnostic object** | `{"__parseError":"<message>","__rawJson":"<raw, ≤512 chars + "… [truncated N chars]">"}` re-sent as the call's arguments | host rewrites the call before the engine (as Hermes's id rewrite) | a third `argument_text` form, or `pre_check` `modify` with `args_text` (the repair row's proposal already carries it) |
| **Output cap from a local tokenizer** | `max_completion_tokens` fitted with omp's BPE count near the window end | host computes it in `wire` | none (host value), as pi's chars/3.5 clamp |
| **Session header** | `x-session-id: <uuidv7>` on every request | host | none (wire) |
| **Side requests from a tool call** | `todo` with `op: init` starts a title request, then a card request fed by the title's reply (and `task` runs whole sub-sessions) | binding | §13.1 binding launched from a `post_tool` hook (title recipe A.7), chained: the second binding's input is the first's output |
| **Side requests concurrent with the main loop** | speculative handoff requests from 87.5 % of the compaction threshold, sent while the next main request is in flight; their result is spliced in later or discarded | replay from the recording (order by arrival, not by step) | a binding that runs `async` from a `post_response` hook and a later hook that may adopt its result; recording format must allow overlapping requests |
| **Earlier tool results rewritten in later requests** | per-turn pruning: a superseded `read` result (≥ 50 tokens, within the newest 8,000 tokens) becomes `[Superseded by a newer read of this file]`; flagged results `[Uneventful result elided]` | host edits the context before rendering | a `pre_request` decision that replaces a past tool result's text (by call id), or a declarative `supersede: {tool: read, key: path, text: …}` rule |
| **Tool result depends on parallel execution** | a second `bash` call made while another runs gets `Ran in a copy of the busy session shell; changes here won't persist.` | tool pack (host), from the recording | none (tool behaviour); note for the tool pack |
| **Several session ids on the wire** | `x-session-id`: main UUIDv7; handoffs `<id>:side:<16 hex>`; title/card a second UUIDv7 | host | none (wire) |

**Argument text form for earlier calls:** `model_order` (Fausth's default) for every call that parses or is repaired;
the diagnostic object above for the rest (new form, see the table).

## Could not determine (offline)

- (Resolved on re-check.) The tokenizer behind `max_completion_tokens` and the compaction floor is **o200k_base**
  for a model omp doesn't know (`packages/agent/src/tokenizer.ts`: the model's own encoding when known, o200k_base
  otherwise), counted in the Rust addon (`crates/natives/src/utok/`). A TS runner can use a JS o200k_base BPE; that
  the counts agree token for token is to be checked in phase 2 (handoff request seen: 5,499).
- Subagent requests (`task`): their system prompt (`prompts/system/subagent-system-prompt.md`) and tools were read,
  not captured; a scripted `task` call would show them (phase 2's scripted static check).
- Which `<system-injection>` texts the tool-call loop guard and thinking-loop guard send (templates read:
  `tool-call-loop-redirect.md`, `thinking-loop-redirect.md`; not provoked).
- Whether a Terminal-Bench container changes the prompt beyond the host values: the eval prelude blocks (browser,
  commit, `dsm`) appeared on this host without Chrome; whether a missing `python3` changes the `eval` tool was not
  tried.
- The external hosts contacted at start vary per run (catalog refreshes); none is the model endpoint.

## For the user

- **Version:** 19.2.1 (2026-11-25 17:10 UTC), not the survey's 19.2.0; it changes three texts in this layer. omp
  releases several times a week, so a later round would face a new version.
- **Parent:** omp's parent is pi **0.31.1** (January 2026), not our rebuilt pi 1.5.2; the family diff above is
  against 1.5.2 because that is the rebuild we have. A diff against 0.31.1 would show the same picture (omp's text
  and tools are its own).
- **Scope (decision):** "omp as shipped" (11 tools incl. `web_search` with keyless engines, titles + cards, all
  defaults) or a trimmed omp (`--no-title`, `--tools` without `web_search`/`task`): trimming makes the recording
  simpler but changes the prompt and the tool list. Conservative choice, kept here: as shipped.
- **Hard parts for phase 2:** concurrent speculative handoffs, per-turn pruning of earlier results, the in-process
  bash's texts (busy-shell copies, spills, hashline tags from the Rust addon), and the o200k_base count behind
  `max_completion_tokens` near the window end.

