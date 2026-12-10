# Kilo CLI 7.8.32

> **Licence and attribution.** This entry is derived from Kilo CLI 7.8.32 (MIT; Copyright (c) 2026 Kilo Code; Copyright (c) 2025 opencode). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.
>
> **Provenance.** Some of the upstream's model-facing texts match texts of Anthropic's Claude Code. They are
> published here as the upstream publishes them, under its licence.

**Status (2026-11-30):** static rebuild done; the static check against Kilo's **shipped, unpatched binary** passes
(**ALL OK**: 9 scenarios, every request token- and byte-identical, the one-byte change caught, the synthetic
recordings as expected). Not recorded yet: run files in `../../../runs/2026-11-27-kilo-rec1/`.

**Recorded (2026-12-01):** the smoke and 6 of 10 tasks (`../../../runs/2026-11-27-kilo-rec1/`; 4 failed in Harbor's
setup and sent nothing). Two recordings first replayed with differences: in both, the PC's wall clock had stepped
back while Kilo created a message or a part, and Kilo sends its history in its store's order, which follows the wall
clock (gap 16, found in Kilo's code: `MessageV2.page`, `Identifier.create`). The wire now models that order and the
replay reads the clock steps from Kilo's requests; **all 7 recordings replay TOKEN- and WIRE-IDENTICAL**, every
request byte-identical. The static check gained two scenarios that step the shipped binary's clock back (s10, s11)
and still says **ALL OK** (2026-12-01).

**Second run (night of 2026-12-01/02):** smoke + all 10 tasks recorded; all 11 replay TOKEN- and WIRE-IDENTICAL
(`runs/2026-11-27-kilo-rec1/manifest.json`, `tools/verify.py --run kilo`: 11 of 11). Three show clock steps
(cobol__8LzCtZj 6, fix-git__ssBUfTX 6, constraints-scheduling__mmVyGtc 1). fix-git__ssBUfTX added one case to
gap 16: a step between an answer's reasoning and its text or calls leaves the step-start block with no call, sent as
an assistant message of its own (`content` `""` when it has no text: Kilo's patched converter writes
`toolCalls.length > 0 ? text || null : text`); scenario s12-clock-text. Static check ALL OK with 12 scenarios.

**Source:** [Kilo-Org/kilocode](https://github.com/Kilo-Org/kilocode), tag `v7.8.32`, commit
`2aa002cc0ab69d89f591f8174631152efa720877` (2026-11-20). Binary: npm `@kilocode/cli-linux-x64@7.8.32` (tarball shasum
`565165512c56c3d94d20c915dc97d2203da92436`), `package/bin/kilo` sha256
`474675d07e520067440df780a239f05bded6da2ae9b78bb2b5d2c2291ab03046` (Bun 1.4.4, `bun build --compile`), installed by the
wrapper package `@kilocode/cli@7.8.32` (shasum `434cd388…dba`). Kilo descends from **OpenCode 1.x** (it tracks
v1.18.26), not from the 2.x we rebuilt; the three-column diff is in `../../../research/kilo-versions/README.md`.

**Licence:** MIT. The prompt, tool texts, title prompt and result wording in `harness.yaml`/`title.yaml` and the logic
ported into `wire.ts`, `kilo.ts`, `run.ts` keep this notice:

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

**Scope:** what our wrapper runs (Harbor 0.27.0 has no Kilo adapter): `kilo --model=kit/kit.glm-5.3-flash run
--format=json --variant high --thinking --auto -- <task>` with `~/.config/kilo/kilo.json` = provider `kit`
(`@ai-sdk/openai-compatible`, the proxy's base URL, the key as `{env:…}`), the model registered with `reasoning: true`
and no limit, `KILO_FAKE_VCS=git`, `KILO_TELEMETRY_LEVEL=off` (the user's decision 22). The `code` agent with its 23
tools, no MCP, no Kilo Memory, the built-in `kilo-config` skill only, instruction files (AGENTS.md, CLAUDE.md,
CONTEXT.md) when the task has them, Linux. Not in scope: subagents' own conversations (`task`), images, `--continue`,
the TUI and IDE extensions.

**Fausth:** 0.7.2 (TypeScript engine, imported from the sibling checkout `../fausth` as the other TS runners do).

## What Kilo sends

Only `POST <base>/chat/completions` reaches the proxy. Every main request is
`{"model","max_tokens":32000,"reasoning_effort":"high","messages","tools","tool_choice":"auto","stream":true,
"stream_options":{"include_usage":true}}` in that key order (the AI SDK's `getArgs`): one system message (Kilo's soul,
OpenCode's `default.txt` rebranded, the environment with the model, git yes/no, the date and the config dir, the
board's instructions, instruction files, the skills; 13.8k characters), the user message as **two text parts** (the
task, then `<environment_details>` with the message's time, the working directory and the worktree root, `/` outside
git), 23 tools sorted by name without `strict`. Earlier replies go back with `content` (`null` without text),
`reasoning_content` on every turn, and calls whose argument text is `JSON.stringify` of the parsed input (the model's
key order, compact, ECMAScript numbers: `2.0e1` → `20`), or `{"value":"<raw text>"}` / `{"value":<json>}` when the
text isn't JSON / isn't an object; tool results are plain text, failures included. A 5xx/429 or an `error` chunk is
sent again unchanged; a stream cut before its finish reason ends the turn with what arrived (no retry). After the last
reply Kilo forks a **title** request (`{"model","max_tokens":32000,"reasoning_effort":"none","messages":[system: the
title prompt, user: a built text],"stream","stream_options"}`) and `kilo run` exits: with telemetry off at once (the
title is never sent in any telemetry-off capture), with telemetry on about 1.5 s later (the title is sent and, unless
the answer comes quicker, abandoned: the proxy writes it as `client_disconnected`).

## How it maps to Fausth

| Kilo | Fausth 0.7.2 |
|---|---|
| system prompt | `prompt`, host values `${MODEL}` `${PROVIDER}` (standard), `${GIT}` `${DATE_STRING}` `${XDG_CONFIG_HOME}` `${INSTRUCTIONS}` (declared; the instruction files as a line block, §2.1) |
| `<environment_details>` on every user message | `user_prompt` hook `environment` → `replace` with the message + the hook's `details`, `${MESSAGE_TIME}` `${CWD}` `${WORKTREE}` filled when it fires; the wire splits the text into the two parts (gap 2) |
| 23 tools, sorted | `tools` in that order (§9) |
| argument text | `argument_text: model_order` |
| `{"value": …}` for non-JSON / non-object input | `pre_check` hook `input` → `modify` `{value: …}`, `shown: modified` |
| `Read` → `read` (experimental_repairToolCall) | `post_response` hook `tool-names` → `modify` with the renamed calls |
| unknown tool | `texts.unknown_tool` (the AI SDK's text with all 23 names) |
| schema and parse failures | `texts.invalid_arguments: "{reasons}"`, the host's `reasons()` (gaps 4, 5) |
| tool failures | `texts.tool_error: "{error}"` |
| the deferred title | `stop` hook `title` → `make_title`, a binding that launches `title.yaml` (§13.1); the binding builds the user text from the hook's `context` and `view` (gap 7) |
| no step limit | `limits` 1,000,000 |
| no compaction (context 0) | nothing (gap 12) |
| history in the store's order (by the wall clock's readings) | `wire.ts` readings per message and part; replay reads clock steps from Kilo's requests (gap 16) |

## Files

| File | What |
|---|---|
| `harness.yaml` | the rebuild: prompt, the four hooks, the 23 tools (generated by `checks/build_yaml.py` from Kilo's renders; the file of record) |
| `title.yaml` | the title agent, included into the title hook's `with` |
| `loader.ts` | `{$include}`, host values (replay: from the recorded first request's system prompt and environment part) |
| `wire.ts` | the AI SDK's body (main and title), its stream reader, the user parts, the answer for the engine, Kilo's store order (gap 16) |
| `kilo.ts` | the hook bindings, the title's user text and tool titles, Kilo's failure texts (live) and which results are failures |
| `tools.ts` | stubs |
| `run.ts` | `replay <recording>` and `live` (never run) |
| `SPEC-DIFF.md` | what Fausth would need (K1–K6) |
| `checks/` | `static_check.sh`, `capture.py` (Kilo's binary in netjail → test recorder → `kit_stub.py`), `scenarios/`, `tamper.py`, `build_yaml.py`, `clockstep.c` (an LD_PRELOAD shim through which the stub steps Kilo's wall clock back) |

## Gap table

Where the rebuild and Kilo part, where each gap lives, and whether it is covered (replay = the recordings replay
identically; live = a live run would send the same).

| # | Gap | Where it stays | Covered |
|---|---|---|---|
| 1 | Body keys in the AI SDK's order, `tool_choice: "auto"`, no `strict`, `max_tokens`, `content: null`, `reasoning_content` on every turn | `wire.ts` | yes |
| 2 | The user message as two text parts (task, `<environment_details>`); Fausth's user message is one text | hook `replace` + `wire.ts` splits at `\n\n<environment_details>\n` (a task that itself contains that marker would split wrongly) | yes (stand-in; SPEC-DIFF K1) |
| 3 | `{"value": …}` argument text for non-JSON / non-object input | `pre_check` `modify` `shown: modified` | yes. Except: for a tool without required members (`agent_manager_models`, `board_read`, `cron_list`) `{"value": …}` passes the schema check and the engine runs the call, where Kilo fails it; replay still gives Kilo's text, the log differs (SPEC-DIFF K2) |
| 4 | Schema failure texts from Kilo's Effect Schema formatter (`["offset"]: Expected number \| undefined, got "2".`) | host `reasons()`: replay the recorded text; live `kilo.ts liveReasons` (missing member, wrong type, not an object) | replay yes; live for common issues |
| 5 | Unparseable arguments: the AI SDK's `Invalid input for tool …` with JavaScriptCore's `JSON Parse error: …` message | host `reasons()` (replay recorded); live has V8's message | replay yes; live no |
| 6 | Unknown tool: the AI SDK's text listing every tool | `texts.unknown_tool` | yes |
| 7 | The title: after the last reply, cut off or never sent by Kilo's own exit; its user text needs each tool's title (metadata Kilo's tools return, not model-visible) and whether a call succeeded | `stop` hook + §13.1 binding; `kilo.ts` computes tool titles (bash, read, write, edit, glob, grep, task, skill, todowrite; `""` for others, e.g. webfetch's content type) and reads failures from Kilo's wording (`isKiloError`); replay accepts a title complete, cut off or absent | replay yes for the covered tools (a mismatch shows as a difference); SPEC-DIFF K3, K4 |
| 8 | `Read` → `read` name repair | `post_response` `modify` | yes |
| 9 | Identical re-sends (5xx, 429, `error` chunks; up to 5, backoff 2 s × 2ⁿ, cap 30 s); the title's up to 2 (never seen: Kilo exits first) | host, unlogged | yes (gaps.md "Attempts that never reach the engine") |
| 10 | A stream cut before its finish reason ends the turn with the text that arrived (the research expected another request; the binary shows none, scenario s8-cut) | `wire.ts parseStream` treats it as an answer | yes |
| 11 | A call finished once its arguments parse (later deltas ignored); a first call delta without id or name fails the stream | `wire.ts` | yes (not seen from KIT) |
| 12 | Payload pruning: past 1.25 MB of messages JSON, tool outputs older than the newest 40k estimated tokens become `[Old tool result content cleared]`, persistently | not built (≈300k tokens: never in a short run) | no (gaps.md "Earlier tool results rewritten") |
| 13 | Compaction: none (a config-only model has context 0). If the user ever sets a window: a separate summary request over a text transcript, then three new messages | nothing built | n/a (research `compaction.md`) |
| 14 | Instruction files: global `AGENTS.md`, `~/.claude/CLAUDE.md`, the first of `AGENTS.md`/`CLAUDE.md`/`CONTEXT.md` walking up | host value `INSTRUCTIONS` (replay: recorded) | replay yes (scenario s2-git) |
| 15 | Board notices appended to results, images from `read` as a following user message, `MAX_STEPS`, mode reminders, MCP, Kilo Memory | not built (none occurs in a single-agent `kilo run`) | no |
| 16 | **History in the store's order, which follows the wall clock.** Kilo reads messages by `time.created`, then id, and each message's parts by id (`MessageV2.page`, `parts`); ids are the wall clock's reading with a counter (`Identifier.create`). Each assistant message (one answer) becomes one AI SDK UI message, which `convertToModelMessages` splits at its `step-start` part: one Chat Completions assistant message per block, each followed by its own calls' results. When the wall clock steps back (an NTP or VM time sync), an assistant message created after the step sorts before older messages (log-summary__N6Bg4g6: the first answer before the user's task), and a part created after it sorts before its answer's step start, which splits the answer in two (cobol__k9fQ8wU: the third call of the first answer sent as an assistant message of its own, before the other two; fix-git__ssBUfTX: text and call before the step start, the reasoning after it in a message without calls, `content: ""`) | `wire.ts`: a reading per message and part, the store order rebuilt from them. Live: `Date.now()` (parts stamped when the answer is parsed, not as each chunk arrives, so a step inside one stream isn't reproduced). Replay: a counter, and for each message new since the last request, the place and part blocks Kilo's request shows, turned into readings (`recover`; only what a step can do: a new message before older ones, a new answer split or its calls reordered; older readings stay, so later requests check that Kilo kept the order). The report names each step it read | yes (replay: scenarios s10, s11 and both recordings; the check also asserts no step is read where none was made). Not built: Kilo picks the "last" assistant message by `time.created` (`KiloSessionMessageOrder.latest`), so a final answer that sorts before an older one would not end Kilo's loop (another request would follow); a replay would show it as a request the copy doesn't send |

## The static check

`checks/static_check.sh <kilo binary> <scratch dir>` (about 2.5 min): checks the binary's sha256, builds netjail
(`tools/netjail/netjail.c`: loopback only, DNS refused), regenerates the YAML (round trip), runs
each scenario with `capture.py`: Kilo's binary in the jail, with the wrapper's config, environment and flags → a test
instance of `proxy/recorder.py` (127.0.0.1) → `kit_stub.py` (scripted KIT-style SSE). Then each recording is
replayed; the jail log may show only refused DNS lookups of models.dev, ai-gateway.kilo.ai and (telemetry on)
us.i.posthog.com. Then the title per scenario, the telemetry comparison, the one-byte change and the synthetic
recordings. Scenarios with `"clock": true` run Kilo with `clockstep.so` (built from `checks/clockstep.c`) preloaded: the
realtime clocks read an offset from a file the stub lowers at a scripted moment; the monotonic clocks are untouched.
The check asserts that the replay reads a clock step in s10 and s11 and in no other scenario. Result on 2026-11-30:
**ALL OK**; again on 2026-12-01 with s10 and s11 (11 scenarios): **ALL OK**.

| Scenario | What | Requests | Title |
|---|---|---|---|
| s1-basic | bash, parallel read + glob, write, final text; non-ASCII, `2.0e1`, a `1e…` limit | 4 | never sent (telemetry off) |
| s2-git | git repo with AGENTS.md, `Read` → `read` | 3 + title | completed (telemetry on) |
| s3-quirks | unparseable, empty, non-object arguments, unknown tool, wrong type, missing file, failing command, whitespace text with a call | 8 + title | completed |
| s4-slowtitle | title answer delayed 8 s | 2 + title | cut off at 1.5 s (client gone) |
| s5-title | s1 with telemetry on | 4 + title | completed |
| s6-retry | HTTP 500, then the same request again | 3 | never sent |
| s7-short | `hi`, Los Angeles time zone (date one day back) | 1 | not made (short task, no tool) |
| s8-cut | a stream cut before its finish reason | 1 + title | HTTP 500, not retried before exit |
| s9-edges | 900-char task with non-BMP text, early-complete call, interleaved reasoning/text deltas, `finish: length` | 3 + title | completed (task cut at 1,000, output at 500) |
| s10-clock-parts | three calls in one answer; the clock steps back 5 s before the third arrives (`clockstep.so`): the third call is sent first, as an assistant message of its own (gap 16, as cobol__k9fQ8wU) | 3 | never sent |
| s12-clock-text | the clock steps back 5 s after the reasoning, before the text and the call: text and call sent first, the reasoning after them as an assistant message without calls, `content: ""` (gap 16, as fix-git__ssBUfTX) | 3 | never sent |
| s11-clock-message | the clock steps back 8 s at the end of the first answer: the second answer sorts before the user's task (gap 16, as log-summary__N6Bg4g6); the third, 10 s later, after everything | 4 | never sent |

Plus: `onebyte` (`wc -l` → `wc -L` in request 2's argument text: caught as exactly that difference),
`synthetic-cut` (request 4 abandoned: AS FAR AS RECORDED), `synthetic-notitle`, `synthetic-extra` (a keyless probe:
tokens identical, wire names the extra request), and telemetry off vs on: the four main requests byte-equal apart from
paths and the message time.

Re-run: `npm pack @kilocode/cli-linux-x64@7.8.32` into a fresh directory, unpack, then
`harnesses/kilo/7.8.32/checks/static_check.sh <dir>/package/bin/kilo <scratch>` from the Mouseion root (needs gcc,
git, node with tsx, `.venv` with PyYAML; uses `rg` from PATH or a VS Code/Cursor install so `glob` doesn't try GitHub).

Replay a recording: `node --import tsx harnesses/kilo/7.8.32/run.ts replay <recording.jsonl>`.

## For the user

1. **Telemetry off removes the title request** (found by the static check; decision 22 assumed no model bytes change).
   `kilo run` waits at exit only for its shutdown tasks; with `KILO_TELEMETRY_LEVEL=off` there is no PostHog flush and
   the process ends about 0.1 s after the last reply, before the forked title request is sent (s1-basic, s6-retry
   and five more telemetry-off captures made while building the check). With telemetry on the flush keeps it about 1.5 s: the title goes out and is abandoned unless KIT answers
   within that time. The main requests are byte-identical either way (checked). Options: (a) keep telemetry off as
   decided: no title in the recordings (taken; the replay accepts either); (b) telemetry on, as shipped: a cut-off
   title request in nearly every recording, and PostHog gets `CLI Start` and session events with a machine id.
   Recommendation: (a): the title is a side request Kilo nearly always abandons anyway, and the runs stay out of
   Kilo's analytics.
2. **`KILO_FAKE_VCS=git` in a folder that isn't a git repository makes `kilo run` exit 1** (an EPIPE from a git child
   at exit; the requests and the title are unaffected; gone without the flag or in a real repository). Harbor runs the
   command with `pipefail`, so such a trial would end with `NonZeroAgentExitCodeError` after the agent has finished.
   Whether it happens in the task containers is timing-dependent (it vanished under strace here): the smoke run will
   show it. Options: (a) as is (taken); (b) the wrapper turns exit 1 into 0 when Kilo's event stream has no `error`
   event; (c) drop `KILO_FAKE_VCS` (the prompt then says `Is directory a git repo: no` for a plain `/app`).
   Recommendation: (b) if the smoke shows it, since it changes no byte Kilo sends.
3. **Pruning (gap 12)** isn't built: a trial that grows past 1.25 MB of messages would differ from that request on.
   Not expected in these tasks; build it if a recording reaches it.
4. Not examined (from the research): the `kilo-v2` npm channel (`0.0.0-v2-239`).
5. **The PC's clock stepped during the 2026-12-01 run** (gap 16). Evidence from the recordings: the user message's
   time (Kilo's `Message time`) was 1–3 s *before* the first request reached the proxy in five trials, but 4–6 s
   *after* it in the two that differ (cobol__k9fQ8wU at 12:37:58 UTC, log-summary__N6Bg4g6 at 12:38:09), two seconds
   after fix-git__mq2qbk3 had shown the normal lag; and Kilo's 300 s request timeout fired after 272.5 s by the proxy's
   clock (all 7 aborted requests, ±0.1 s), its 5 s retry pause took about 4.8 s: consistent with a WSL clock running
   about 10 % fast and being stepped back by a time sync. Nothing to do for the replay (it now follows Kilo's order
   whatever the clock does), but every harness that orders by the wall clock or measures timeouts on the PC sees it.
   Options: (a) leave it; (b) before the next runs check the clock in WSL against the homeserver (`date +%s.%N` on
   both; `wsl --shutdown` resets the VM's clock) and note it in the run README; (c) the record scripts log
   `date +%s.%N` beside the homeserver's time at start and end. Recommendation: (b), and (c) as a one-line addition
   when the scripts are next touched.

## On the runner library (2026-12-03)

The user's decisions 20 and 21 (`lib/README.md`). `run.ts` takes its flags, harness loading (`title.yaml` by the
engine's `$include`), recording lines, the per-request comparison (`Tally`, the failure as the line's note) and the
verdict lines from `lib/ts/src/`; `loader.ts` keeps Kilo's host values; the stream reader and the store order stay
Kilo's. 0.7.3 forms (`checks/build_yaml.py` writes them): `join: parts` (K1, already in the 0.7.3 pilot) and now K2's
`reject`: a second `pre_check` hook, `input-check`, fails the call the `input` hook made `{"value": …}` with Kilo's text
(from the recording in replay, `liveReasons` live), so such a call fails whatever the tool's schema says (the hook sees
the modified arguments, so the host remembers which call it repaired). Schema failures keep the host's `{reasons}`
(Kilo's formatter's words). A main request Kilo sent again is an `attempt` entry with the next response (gap 9). Not
taken up: K6's `rewrite` (Kilo clears old tool outputs past 1.25 MB of messages; never reached in a short run). Runner
1,048 → 977 lines (`run.ts`, `wire.ts`, `kilo.ts`, `loader.ts`, `tools.ts`); harness.yaml 1,127 → 1,133 (+ title.yaml
64). verify: 11 of 11; static check ALL OK (a second run: the first, under load, caught Kilo exiting before its title
in s4-slowtitle and s5-title, a race in Kilo's own captures that NOTES.md gap 7 describes).

**Static check on a quiet machine (2026-12-04, decision 22).** Run it when the machine is quiet (`uptime`): whether Kilo sends its title before it exits is its own race (gap 7); the check now captures a scenario whose title line isn't as expected once more before the failure counts. Everything else stays as strict.

## On the runner library, phase 2 (2026-12-07)

The command line (`cli.main`, `cli.task`), the hosts' task and values (`host.baseHost`; live adds Kilo's message
time when it gives the task; the title host has no user), the reply's calls by tool (Kilo's lower-cased name repair)
and the argument forms the engine checks (`replay.Calls`), a call's result in the next successful request
(`chat.toolResult`), how the copy's run ended (`replay.runRecorded`), the verdicts and the logs with the title runs'
(`replay.finish`), and live's post and end (`live.post`, one try; `live.finish`) now come from `lib/ts`. Live's retries
stay Kilo's loops: they also send again an answer whose stream carries an error. No 0.7.4 form applies (the anatomy
has no block of this entry for the spec). Runner 977 → 937 lines; harness.yaml 1,133 → 1,133. verify 11 of 11. Static
check not run (Kilo's binary is no longer on this machine).
