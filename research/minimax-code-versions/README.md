# MiniMax Code (mcode) 0.7.10: the model-facing layer

Phase 1 of Mouseion's round 7, part 2 (`docs/briefs/new-entry.md`, `plan-automation.md` §5 round 7), done 2026-11-26,
offline. Scope: what MiniMax Code sends to the model endpoint, and anywhere else, in a headless single-task run as
Harbor 0.27.0's `mcode` adapter starts it (`mcode provider add …`, then `mcode exec … --output-format stream-json`),
with an OpenAI-compatible custom provider pointed at a local stub. No rebuild, no run files. **No sign-in, no MiniMax
account, no MiniMax service used.** Every run was in a network jail; outside attempts were DNS lookups of
`agent.minimax.cn`, all refused; with that host redirected to a local TLS recorder, they were three catalog/config GETs
and, in longer runs, metrics POSTs (`side-calls.md`).

**It starts without signing in to MiniMax:** BYOK (`provider add --api-key-env`) needs no login. `provider add`,
`exec`, compaction and sub-agents all ran against the stub with exit 0. Not a Round X candidate.

## Sources and version

| Item | Identity |
|---|---|
| npm package | `@minimax-ai/code@0.7.10` (`npm pack`), tgz sha256 `40e783dd6ede61f03f1f7dd8c26cc8547b372ae7d8fa2592d685b10e7e72f7fe`, published 2026-11-26 04:45 UTC, dist-tag `latest`, integrity `sha512-WCo1hFYH…6D8Iw==`, 620 files, 280 MB unpacked (bundled, minified JS in `cli.js` + `chunks/`, templates in `assets/`) |
| Survey's version | `0.7.9` (2026-11-20), tgz sha256 `af4df59d5bc63d71722ce7a627583b08db26d1d66c53330a7576b25ac8c4f358`. **Compared:** the same scripted run sends identical bytes except two labels in the `<agent-context>` reminder (`SESSION ROLE`/`YOUR SESSION ID` in 0.7.9, `sessionRole`/`sessionId` in 0.7.10; run `m6v079`). Changelog 0.7.10: TUI paste, advisor, retries (at most 10 within 300 s), config fallback, ACP |
| Pinned here | **0.7.10**, the latest stable release on 2026-11-26 (the brief's rule); 0.7.9 is a one-line swap (`For the user`) |
| Dependencies | `@trycua/cua-driver 0.34.1`, `@ubjs/node 0.31.0-3`, `@mariozechner/clipboard 0.3.9`, `@vscode/ripgrep 1.18.0`, optional `better-sqlite3 12.11.1` (native; required at run time: without its binding every command fails with "MCode could not load its native SQLite dependency"). Here installed with `--ignore-scripts` plus the prebuilt binding `better-sqlite3-v12.11.1-node-v127-linux-x64.tar.gz` (sha256 `94ce113e…b11`, from the project's GitHub release, what `prebuild-install` fetches); ripgrep's binary was not downloaded |
| Public source | https://github.com/MiniMax-AI/minimax-code, `main` = `3c21163c85a9684030cb147bfef48c6284fa3c46` (2026-11-04), last tag `v0.7.2`: **the public source lags the npm releases** (round 3's Grok Build had the same). Read for structure only; all bytes here come from the 0.7.10 package |
| Inside | the agent loop is **pi's** (`packages/agent-core/src/pi-turn-runner`, pi-ai's `openai-completions` provider, OpenAI JS SDK 6.26.0 for the HTTP call), with MiniMax's runtime ("mavis"), context manager and templates on top |
| Node | the package wants `>=22.19 <23 || >=24 <27`; Harbor installs `nvm install 22` (latest 22.x at install time). Here system Node 22.23.1 |
| Harbor | `harbor==0.27.0`, `harbor/agents/installed/mcode.py` (`harbor.md`) |
| The board | no MiniMax Code row; no trajectories. Verification is offline only |

## Licence

`LICENSE`: MIT ("Copyright (c) 2026 MiniMax Code"), in the npm package's `package.json` (`"license": "MIT"`) and the
repository (GitHub `MIT`); `LICENSE-STATUS.md` lists third-party exceptions; `THIRD_PARTY_NOTICES.md` ships in the
package. Quoting texts is allowed with the notice. (The desktop app is closed; not used.)

## Method (offline)

The jail and stub of round 6 part 2 (`drivers/`), with two additions: `mstub.py` answers `POST …/input_tokens` with 404,
and `logfetch.mjs` + `tlsrec.py` redirect `agent.minimax.cn` to a local TLS recorder to see what is asked. Each run:
Harbor's configure step replayed by `drivers/mm_prep.sh` (provider remove/add under the jail, `sed`, `cp`, Harbor's
`printf`), then `mcode exec` exactly as Harbor runs it, `env -i` with scratch `HOME`, `MINIMAX_DATA_DIR`,
`OPENAI_API_KEY=sk-DUMMY-KEY`. Scripted calls: `read` of scratch files, an unknown tool, truncated arguments, one
`bash echo hi` chosen by me, a `task` to the explore sub-agent.

| Run | What | Result |
|---|---|---|
| `m1` | Harbor's config unchanged, stub never answers | a token-count probe `POST {base}/responses/input_tokens`, then request 1: 65,331 bytes, `developer` + 2 user messages, 20 tools, `reasoning_effort: "medium"`, `max_completion_tokens: 16384` |
| `m2` | + `thinking: {effortOptions, defaultEffort: high}` in the model entry; scripted `read` (spaced args) → unknown `Glob` + truncated arguments → text | `reasoning_effort: "high"`; 3 chat requests, exit 0; nothing after the last reply |
| `m2` (first try) | `--effort high` with Harbor's config | refused: "does not support reasoning effort selection" (the model entry lists no levels) |
| `m3` | `agent.minimax.cn` redirected to `tlsrec.py` | three GETs: models-dev catalog, managed model list, a content-review config |
| `m4cmp` | usage `prompt_tokens: 195000` after round 2 | compaction: a shared-prefix checkpoint request, then a 4-message history |
| `m5sub` | scripted `task` (explore, foreground) | sub-agent requests (9 tools), then the parent |
| `m6v079` | 0.7.9 with `m2`'s script | identical bytes but two labels |
| `m10ws` | Harbor's intended `webSearch: false` written as real YAML | 19 tools (no `web_search`), same system prompt |
| `m8a`/`m8b`, `m9a`/`m9b` | telemetry switches off vs on; `bash echo hi`; `m9*` held 25 s | same model bytes either way; metrics POSTs every few seconds **with or without** `MCODE_DISABLE_TELEMETRY=1` |

## What MiniMax Code sends (short)

First a keyed `POST {base}/responses/input_tokens` (`{"model","input":[developer prompt, user "."]}`, an OpenAI
Responses token-count call that a Chat-only server rejects), then one **streamed** Chat Completions request per step
(pi-ai's `openai-completions` through the OpenAI JS SDK): keys `model`, `messages`, `stream:true`,
`stream_options:{"include_usage":true}`, `store:false`, `max_completion_tokens:16384`, `tools`, `reasoning_effort`.
Messages: the **`developer`** system prompt (19,273 chars: identity, harness rules, web research, judgment,
communication, an environment block with cwd, shell and OS release, model id, locale, region `cn`, data directory, and
15 skills), a user `<deferred-tool-catalog>` reminder (13 on-demand tools), and a user message whose single text part is
the `<agent-context>` reminder (session id, date to the minute) followed by the task. 20 tools (`read`, `write`, `edit`,
`bash`, `grep`, `glob`, `todowrite`, `skill`, `web_fetch`, `web_search`, `task`…`mcp_invoke`). History: assistant
`{role, content (null with calls), reasoning_content, tool_calls}` with arguments re-serialised compact in the model's
key order (truncated JSON **repaired** by the streaming parser), tool `{role, content, tool_call_id}`. Headers: the
OpenAI SDK's `X-Stainless-*` set (Node version included) plus `User-Agent: MiniMaxCode` and `X-Mavis-*`.

## Files

| File | What |
|---|---|
| `system-prompt-0.7.10.txt` | the developer message, host values `${CWD}`, `${SHELL_VERSION}`, `${OS_RELEASE}`, `${OS_VERSION}`, `${DATA_DIR}` |
| `first-messages-0.7.10.txt` | the two user messages of request 1 (`${SESSION_ID}`, `${DATE_TIME}`) |
| `prompt-assembly.md` | sections, host values, the 0.7.9 difference, the sub-agent prompt |
| `tools-0.7.10.json` | the `tools` array as sent with Harbor's config (20, in order) |
| `request-assembly.md`, `example-request-0.7.10.json` | keys, effort, headers, history, argument text; eight captured requests with headers |
| `tool-results.md` | result and error texts seen; caps |
| `side-calls.md` | the token-count probe; `agent.minimax.cn` GETs and metrics; sub-agents; what stays off |
| `compaction.md`, `compaction-request-last-message-0.7.10.txt`, `compaction-after-0.7.10.txt` | trigger (174,435 tokens with the defaults), the checkpoint request, the history after |
| `memory.md` | memory off in Harbor's config; what persists |
| `subagent-explore-*` | the explore sub-agent's prompt, first user message and tools |
| `harbor.md` | the adapter's commands, its `printf` bug, effort, telemetry, what our wrapper changes |
| `drivers/` | jail, stubs, capture, prep/run scripts, preload, TLS recorder, extraction script |

## Rebuild notes (Fausth 0.7)

**What a rebuild needs.** The texts are captured; templates are readable in `assets/`. The host supplies: cwd, git flag,
shell version string, OS release and kernel, model id, locale and region, data directory, session id, the date-time
string, the skills list (built-in, fixed per version), and for headers the Node version. A TypeScript runner; the wire
module writes pi-ai's `openai-completions` body (role `developer`, `store:false`) and the OpenAI SDK's headers. Because
the loop is pi's, much of `harnesses/pi/1.5.2/`'s wire knowledge carries over (pi-ai's message conversion and stream
reader), but MiniMax's runtime replaces pi's prompt, tools, compaction and context.

**What will be hard:**

1. **A probe on a non-Chat path before the first step** (`/responses/input_tokens`), keyed, whose answer (404 from a
   Chat-only server) decides nothing visible; it must be replayed as part of the wire.
2. **The task inside the reminder's text part**, a reminder message as content parts while the other is a string,
   and two user messages not merged.
3. **Truncated arguments repaired by the stream parser** (pi-ai's partial-JSON parse): `{"path": "…"` ran as
   `{"path":"…"}` and went back repaired, so neither `as_sent` nor plain `model_order` of the received text holds.
4. **Compaction as a shared-prefix request** with the tools kept, then a 4-message history with a summary that names
   snapshot files under the data directory (host values) and a verified list of user queries with millisecond
   timestamps.
5. **Remote catalog and config GETs** at startup (unauthenticated, `agent.minimax.cn`): their answers (managed models,
   models.dev catalog, a content-review flag) might change behaviour when reachable; not observable offline.
6. Harbor's config append is broken (`harbor.md`), so `web_search` stays in the tool list although it needs a MiniMax
   login: a tool the model can call that will fail.

**Argument text of earlier calls:** `model_order` of the *parsed* arguments (pi-ai stores the parsed object and sends
`JSON.stringify` of it), where the parser repairs truncated JSON. `{"limit": 5, "path": "…"}` → `{"limit":5,"path":"…"}`;
`{"path": "…"` (no closing brace) → `{"path":"…"}`. Fausth 0.7: `model_order` plus a `pre_check` `modify` with
`shown: modified` for the repaired calls (the repair itself is host code: partial-JSON completion).

**Existing rows in `docs/gaps.md` it adds to:**

| Row | How MiniMax Code adds to it |
|---|---|
| Repair arguments before the schema check (covered in 0.7: `pre_check` `modify`) | truncated JSON completed by the stream parser; the repaired text is what goes back |
| Compaction shapes beyond "one user message + newest n" (review 2) | new shape: developer prompt, a summary user message (with snapshot paths and recent user queries), the deferred-tool catalog and a session-id reminder; nothing of the old history kept |
| System prompt and tools in the `pre_request` input (O6) | the checkpoint request re-sends the main developer prompt, history and tools, with the protocol in the last user message |
| Host values in the prompt (covered in 0.7) | shell version, OS release, data dir, region, locale, session id, minute-precision date; declared names beyond the standard set |
| Engine texts with JSON-escaped values (O3) | unknown tool: `Tool Glob not found`; file errors: raw Node error text (`ENOENT: … access '…'`) |
| Check after the last reply | none: nothing after the last reply |

**New rows (proposals, not entered in `docs/gaps.md`):**

| Need | MiniMax Code | Stand-in meanwhile | Proposal |
|---|---|---|---|
| **A keyed probe on another API path before the first request** (with Claude Code's `HEAD <base>`) | `POST {base}/responses/input_tokens` once per process | recorder keeps it; runner replays it | none in the spec (wire); a `probes` list in the run manifest |
| **System prompt sent under another role** | `developer` (pi-ai compat rule) | wire module maps the system message's role | none (wire); note in the harness file |
| **The task appended inside a reminder's text part** | `<system-reminder>…</system-reminder>\n\n<task>` in one part | `user_prompt` `replace` (0.7) with the composed text | covered by 0.7 `user_prompt` `replace` with host-composed text |
| **Several user messages in a row, not merged** (Kimi, Crush, fx, ZCode) | catalog reminder, then context + task | host wire splits | Kimi's `separate: true` |
| **A config file that silently drops a malformed append** | Harbor's `printf %s` writes `\nagents:…` as one junk key | wrapper writes real YAML | none (wrapper) |

## For the user

- **Version: 0.7.10 vs the survey's 0.7.9.** Identical requests except two labels; 0.7.10 is the latest. Conservative
  per the brief's rule (latest stable on 2026-11-26): **0.7.10**.
- **Effort.** Harbor's adapter has no effort option and `exec --effort` is refused for a custom model without levels.
  The model's own setting is `thinking: {effortOptions: [low, medium, high], defaultEffort: high}` in the model entry of
  `config.yaml` (decision 11: high, through its own settings) → `reasoning_effort: "high"`. As shipped it sends
  `"medium"`. Our wrapper adds the two lines (`harbor.md`).
- **Harbor's web-search switch is broken.** `printf %s '\nagents:…'` appends literal `\n` text, so `webSearch: false`
  never applies and `web_search` (login-backed) stays in the tool list. Options: (a) as Harbor ships (20 tools, a
  failing `web_search`); (b) write the YAML correctly, as Harbor intended: 19 tools, no `web_search`, the system prompt unchanged (run `m10ws`). **Recommendation: (b)**, since it
  is what the adapter's author meant and the board has no MiniMax row to stay comparable with; but it departs from
  "as Harbor ships", so it's yours to decide. Conservative meanwhile: (a).
- **Calls to MiniMax at runtime.** Unauthenticated GETs to `agent.minimax.cn` at start and runtime-metrics POSTs every
  few seconds (`/matrix/api/v1/metrics/batch`: counters with app version, platform, runtime mode; no prompts seen).
  `MCODE_DISABLE_TELEMETRY=1`/`DO_NOT_TRACK=1` switch off usage telemetry and diagnostic uploads but **not** these
  metrics; no setting for them was found. Decision 11 says telemetry off where a setting exists: set
  `MCODE_DISABLE_TELEMETRY=1`, `MCODE_DISABLE_EVAL_CAPTURE=1` and `dataContribution.enabled: false` (no effect on the
  model bytes, runs `m8a`/`m8b`); the metrics remain unless the container can't reach `agent.minimax.cn` (a network
  rule, your call).
- **`developer` role at KIT.** As shipped (pi-ai's compat detection). If KIT rejects it, `compat.supportsDeveloperRole:
  false` in the model entry would switch to `system`; decide only if the recording run shows an error.
- **Window.** As shipped (decision 11): 200,000 / 16,384 defaults for a custom model; compaction at 174,435 tokens.

## Not verified

- No live run and no board data: real replies, long `bash` output and background tasks, `web_fetch`, retries, what KIT
  answers to `/responses/input_tokens` and to role `developer`.
- What `agent.minimax.cn` would answer and whether the answers change anything (models list, content-review flag).
- The tool texts with ripgrep installed (`grep`/`glob` use it; here its binary was missing).

## Corrections (2026-11-30, from the entry)

The entry's static check (`harnesses/minimax-code/0.7.10/NOTES.md`, "Research corrections") corrects two points
above: **Harbor's webSearch line is valid YAML as Harbor runs it** (its Python string has real newlines; the `printf`
bug came from `drivers/mm_prep.sh`, where `'\n'` is two characters), so `web_search` is not offered and the main agent
has **19 tools**; and **every tool carries `strict: false`** (as `tools-0.7.10.json` already shows). It also found the
runaway guard's and todo cadence's messages, background-task notices, and how odd replies end or retry.
