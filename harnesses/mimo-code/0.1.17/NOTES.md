# MiMo Code 0.1.17

> **Licence and attribution.** This entry is derived from MiMo Code (Xiaomi) 0.1.17 (MIT, with Xiaomi's use restrictions; Copyright (c) 2026 MiMo Code, Xiaomi Corporation; Copyright (c) 2025 opencode). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`, `USE_RESTRICTIONS.md`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.
>
> **Provenance.** Some of the upstream's model-facing texts match texts of Anthropic's Claude Code. They are
> published here as the upstream publishes them, under its licence.
>
> **Use restrictions.** Xiaomi's `USE_RESTRICTIONS.md` (in this folder) applies to this derivative as it
> applies to MiMo Code itself.

Mouseion's round 5 entry for Xiaomi's MiMo Code 0.1.17 (XiaomiMiMo/MiMo-Code `v0.1.17`, `3704f8d`, 2026-11-13), on
Fausth **0.7.2** (`spec: harness/0.7.2`), TypeScript runner on Fausth's TS engine. Research:
`research/mimo-code-versions/` (MiMo forked OpenCode at `v1.14.19` and diverged). Recording run 1 (2026-11-30, all identical):
`runs/2026-11-27-mimo-code-rec1/`. **Local only until the user decides** ("For the user", item 1).

## Licence and use restrictions

MiMo Code is MIT (`LICENSE`, two copyright lines). The texts in `harness.yaml`, `title.yaml`, `writer.yaml` and the
wording in `mimo.ts`/`tools.ts` are MiMo's (and OpenCode's), copied under this notice:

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

**`USE_RESTRICTIONS.md`** (read 2026-11-30 at the tag, beside `LICENSE`): "Xiaomi MiMoCode Use Restrictions". It
**allows** any use not on its list and asks nothing in return (no attribution, no notice, no permission). It makes
the user "solely responsible" for MiMo Code's use, outputs and consequences, and forbids using MiMo Code **"or any
derivatives thereof"**: for unlawful, fraudulent or malicious purposes; to infringe third parties' rights (IP,
privacy, publicity); to harm, harass, defame or unlawfully discriminate; for any military purpose; for malicious cyber
activity (malware, phishing, credential theft, unauthorized access); to process personal data without authorization
or to scrape/automate third-party services against their terms; and "in a manner that autonomously executes high-risk
actions without appropriate human oversight or authorization". It doesn't restrict copying, modifying or
redistributing (that is MIT's), names no licence change, and isn't part of the MIT text.

What it means for Mouseion: our use (reading the source offline, running the released binary offline against a
scripted stub, recording Terminal-Bench tasks in sandboxed containers on our own proxy) is on none of the lists. Two
points are the user's to weigh: the rebuild (the prompts and tool texts in these files) is arguably a "derivative", so
the restrictions would travel with it if published; and Harbor runs MiMo with `--dangerously-skip-permissions`
(autonomous by design), which is fine for throwaway benchmark containers, not for "high-risk actions". Hence: the entry
and the recordings stay in this local folder until the user decides (item 1 below).

## Status (2026-11-30)

- **Static check: ALL OK** on MiMo's **unpatched released binary** (`mimo` from the GitHub asset, sha256 `b8967935…`),
  offline: 11 scenarios run by `checks/capture.py` (MiMo in `netjail` → a test instance of `proxy/recorder.py` →
  `checks/kit_stub.py`), every recorded request (title, main, checkpoint writer) **byte-identical** in the replay; the
  one-byte change caught; synthetic recordings (cut at an agent timeout, an extra keyless probe, a gap in a writer's
  requests) reported as expected; analytics on/off byte-equal for the model. The binary's system prompt and tools are
  identical to the research's (from source).
- Scenarios: `s1-basic` (bash, parallel read + glob, write, final text), `s2-git` (repository with a commit,
  AGENTS.md), `s3-quirks` (unparseable JSON, empty arguments, unknown tool, `"offset":"2"`, an extra member, `Read`, a
  split `\u` escape MiMo repairs, a wrong type zod rejects, whitespace text with a call), `s4-crash` (`[1, 2]`: the
  session ends), `s5-checkpoint` (44,999 then 45,000 reported tokens: one writer, a writer tool call, a call outside
  its whitelist, three validation nudges), `s6-boundary` (a large tool output: the writer inherits the task and the
  first step), `s7-loop` (three identical steps: the reminder joins the task message), `s8-slowtitle` (the title
  abandoned at exit), `s9-retry` (HTTP 500, re-sent after 2 s), `s10-writers` (two writers; a threshold crossed while
  one runs fires after it ends), `s11-analytics` (analytics on: same model bytes).
- `runs/2026-11-27-mimo-code-rec1/`: recorded on the PC 2026-11-30 (smoke + 10 tasks, rewards all 1): all 11
  recordings replay token-, byte- and wire-identical (134 requests, one checkpoint writer), after porting MiMo's
  history order (gap 22). `tools/verify.py --run mimo`: 11 of 11.
- `live` exists and was never run.

**Re-run the check** (needs the release asset; nothing leaves the machine):

```bash
d=$(mktemp -d); cd "$d"
curl -fsSLO https://github.com/XiaomiMiMo/MiMo-Code/releases/download/v0.1.17/mimocode-linux-x64.tar.gz
echo "0e08c70e20a67995f0da7ed32af28a8f3621e7269213db6f29fd26cb64cd52b0  mimocode-linux-x64.tar.gz" | sha256sum -c -
tar -xzf mimocode-linux-x64.tar.gz mimo
cd <mouseion> && harnesses/mimo-code/0.1.17/checks/static_check.sh "$d/mimo" "$d/check"
```

## What MiMo sends (headless, as Harbor starts it)

One process, three kinds of model request, all `POST <base>/chat/completions`, streamed: (1) the **title**, first and
concurrent with the first main request: two system messages (the structured-output instruction, `Generate only a
title…`), the quoted task inside `<conversation>`, the one tool `StructuredOutput`, no effort; (2) the **main loop**:
`{model, max_tokens: 128000, reasoning_effort: "high", messages, tools (17), tool_choice: "auto", stream,
stream_options}`, a frozen 33k-character system prompt (MiMo's Claude-Code-like default prompt, the `# Memory system`
section with data-dir paths, 21 built-in skills, instruction files), the task quoted as `mimo run` quotes an argv word
(`"…"` + `\n`) plus two `<system-reminder>` parts (session environment; memory paths with project and session ids),
earlier turns with `reasoning_content` and `content: ""`, argument texts `JSON.stringify`'d, failed calls rewritten to
the hidden `invalid` tool; (3) the **checkpoint writer**, a sub-agent fired each time the last reply's reported total
crosses another 45,000 tokens: the main system prompt and the main messages up to a computed boundary, then a
15k-character writer task, 19 tools, no effort, its own loop and up to three validation nudges, beside the main loop.
Analytics (tracking.miui.com), models.dev and ripgrep from GitHub go elsewhere.

## How it maps to Fausth 0.7.2

| MiMo | Fausth |
|---|---|
| system prompt (frozen per session) | `prompt` with `${XDG_DATA_HOME}` and the `${INSTRUCTIONS}` slot (§2.1) |
| 17 tools in registry order | `tools` in that order; `invalid` last (dropped by the wire: gap 3) |
| `"<task>"\n` + 2 reminder parts | `user_prompt` `replace` (binding `mimo_message`, the reminders in `with` with `${CWD}`, `${GIT_ROOT}`/`${NO_GIT}` line blocks, `${PLATFORM}`, `${PROJECT_ID}`, `${SESSION_ID}`, filled when it fires) |
| title (forked at the first prompt) | `user_prompt` hook launching `title.yaml` (§13.1); its second system message a `session_start` context message (`message: {role: system}`, 0.7.2) |
| experimental_repairToolCall → `invalid` | `post_response` `modify` (rename) + `pre_check` on `invalid` with `shown: modified` (0.7) |
| `\u`-escape repair | `pre_check` `modify`, `shown: modified` |
| non-object input crashes the session | `post_response` `end` → `harness_end` |
| zod strips members, coerces read's offset/limit | `pre_check` `modify`, `shown: model` |
| repeated-step nudge (a 4th part of the task message) | `pre_request` `replace_context` with `messages` (0.7.2) |
| checkpoint writer | `pre_request` hook launching `writer.yaml` (§13.1) with `${PARENT_SYSTEM}`; task in `with`, filled when it fires; nudges as `stop` `continue` with `wrap: false` and `${CHECKPOINT_ISSUES}` |
| `model_order` argument text | `argument_text: model_order` |

## Gaps: where Fausth and MiMo part

| # | Gap | Where it stays | Covered? |
|---|---|---|---|
| 1 | **Wire details** (no spec concept): the AI SDK's key order (`model, max_tokens, reasoning_effort, messages, tools, tool_choice, stream, stream_options`), `max_tokens` 128,000, `tool_choice: "auto"`, no `strict`; `content: ""` on a tool-call turn without text, whitespace kept; `reasoning_content` on every earlier turn; a one-part user message as a string; MiMo's patched stream reader (calls by index, first non-empty id/name, arguments never finished early, the last parsable fragment kept, a call without a name fails the stream). | host (`wire.ts`) | covered |
| 2 | **A user message of several parts** (task, session environment, memory paths, later the loop reminder). Fausth's user message is one text: the binding concatenates, the wire splits at the reminders' first lines. | host (wire), spec (SPEC-DIFF M1) | covered; a task holding a reminder's exact first line would split wrongly |
| 3 | **A registered tool that is never offered** (`invalid`, tool/invalid.ts): the rename needs it declared (so it runs and `pre_check` can give it MiMo's arguments), and the wire leaves it out of `tools`. | host (wire), spec (SPEC-DIFF M2) | covered |
| 4 | **The `invalid` rewrite's error text** for an argument text that isn't JSON: the AI SDK's message with Bun's (JavaScriptCore's) `JSON.parse` wording (`JSON Parse error: Unexpected EOF`). | host (`mimo.ts`) | covered in replay (the recorded text); live writes V8's wording. Unknown-tool texts are computed and match |
| 5 | **A non-object input ends the session** (`UnknownError`, Harbor raises). | file (`post_response` `end`) | covered (s4) |
| 6 | **Schema failures** are zod's `prettifyError` behind `Invalid arguments for the <tool> tool:\n` (`✖ Invalid input: expected string, received undefined\n  → at file_path`). | host (`reasons`) | covered in replay (recorded); live falls back to the engine's §8.1 wording |
| 7 | **zod is more lenient than the sent schema** (`additionalProperties: false`, `type: number`): undeclared members are stripped, read's `offset`/`limit` coerced; the tool runs with the model's own arguments. | file (`pre_check` `shown: model`) | covered (s3); nested objects aren't stripped (no case seen) |
| 8 | **The task quoting** (`"…"` with `\"`, then `\n` for the empty stdin) is code, not a template. | host (`mimo_message`) | covered |
| 9 | **A side run that forks the parent's context:** the writer's requests carry the main request's system prompt and messages up to the boundary, then its own. A launched run (§13.1) starts from one task: the system prompt comes in as `${PARENT_SYSTEM}`, the inherited messages are put in front by the wire. | host (`wire.writerBody`), spec (SPEC-DIFF M3) | covered in replay (s5, s6, s10 byte-identical) |
| 10 | **The fork boundary** (computeBoundary: tail of 10k–20k estimated tokens and five text messages) estimates MiMo's internal parts as JSON (ids, timestamps, a bash output twice), which the rebuild doesn't have. | host | replay takes the inherited count from the recording and notes the copy's estimate when it differs (it agreed in all scenarios); live uses the estimate on the wire text |
| 11 | **Hook order:** MiMo appends the loop reminder before it fires the checkpoint writer, so in a step where both fire the writer sees it. Until Fausth 0.7.5 `loop-streak`'s `replace_context` ended the `pre_request` chain, so `checkpoint` ran first; since 0.7.5 (§5.2: the chain goes on) `loop-streak` comes first, as in MiMo. | spec (SPEC-DIFF M4, in 0.7.5) | built; not covered (needs both in one step) |
| 12 | **The validator's verdict** on `checkpoint.md` (the files the writer wrote with real tools) decides the nudges. The nudge's frame is in `writer.yaml`; its issues (`${CHECKPOINT_ISSUES}`) come from the recording; budget "EXTRACTION REQUIRED" reflections aren't built. | host | covered in replay; live never nudges (stub tools); a writer cut at its end can't be told from one the validator let go |
| 13 | **Writer timing:** it runs beside the main loop, and "a writer is running" decides whether a crossed threshold fires (else it fires later). Replay reads it from the recorded timestamps; a second writer queued in the same step (two thresholds at once) starts in the copy at the next step, in MiMo when the first ends. | host | covered (s10); the queued case not. Before a rebuilt request MiMo decides before it waits for the writer, so the replay judges "running" at the last reply's end there |
| 14 | **The writer's whitelist** (read, write, edit, apply_patch, glob, grep, task): other calls get `The "<tool>" tool is not in this actor's whitelist. …` as their result. | host (`tools.ts`) | covered (s5) |
| 15 | **Title** at turn start with a `StructuredOutput` call; its fallback (no request when the task has no letter). | file + host | covered (all scenarios; abandoned in s8) |
| 16 | **Recovery:** identical re-send after a 5xx (deadline-based retries, `session/retry.ts`). | host | covered (s9); `length` finishes, mid-stream breaks and KIT's context-overflow answer not traced |
| 17 | **Reminders not built:** skill bodies when the task names a built-in skill as ` /<name>`, office-file attachments, plan mode, MCP, the uncommitted-changes and text-loop reminders. | spec (O4-like) | not covered; a replay reports the difference |
| 18 | **Sub-agents** of the `actor` tool (their own requests through the proxy). | not built | their requests would show as extra (WIRE not identical); results come from the recording |
| 19 | **Context rebuild** (session/prompt.ts: when the last reply's reported total reaches the usable window, ⌊0.9 × the window⌋, MiMo rebuilds the context from checkpoint.md: one user message with the checkpoint, the tasks ledger, MEMORY.md and the reminders). The trigger is the `rebuild` hook's `when` (`--max-context` sets `min`); the rebuilt message needs the writer's file writes replayed (write, edit with MiMo's replacers, apply_patch), the `task` tool's ledger and checkpoint.ts's layout. | file (`when`) + not built | trigger covered (compact1: same request, 3 of 3); the rebuild isn't built: the binding ends the run there |
| 20 | **A call without a provider id** gets a generated id. | host | not covered (KIT always sends ids) |
| 21 | **Images and attachments.** | spec (Appendix B) | not covered |
| 22 | **History order by wall clock:** MiMo sorts its messages by `time_created` (`Date.now()` at first store), then id; a clock that steps back puts a newer message before older ones (2 of 11 real trials, 2026-11-30). | host (`wire.MessageClock`) | covered in replay (each new message placed as the first recorded request shows it, then held); live uses creation order |
| 23 | **A reply's part order by wall clock:** parts sort by id and ids carry the clock, so a step back while a reply streams puts the later parts first, the step-start part among them; the AI SDK then sends the reply as two assistant messages (its tool calls split, or its reasoning after its tool results, sent only once something follows). 2 of 4 compact1 trials, both in the same seconds in two containers. | host (`wire.noteLayouts`) | covered in replay (a reply laid out as the first recorded request showing it); live uses stream order |

## Compaction proof (2026-12-09, `runs/2026-12-08-mimo-code-compact1/`)

Recorded with `MIMOCODE_COMPACTION_MAX_CONTEXT=70000`: usable 63,000, checkpoint ladder 20 % steps (12,600, 25,200,
37,800, 50,400 clamped to 63,000 − 13,000 = 50,000), rebuild at ≥ 63,000. The copy takes `--max-context N`
(replay and live): it sets the host value `USABLE_CONTEXT` (⌊0.9 × N⌋ when N lies above the reserves and below the
1,000,000 cap, as overflow.ts) that the checkpoint hook's `with.usable` names (prune.ts defaultThresholdsFor and
resolveThresholds over it), and the `rebuild` hook's `when` `min` at load. The count is MiMo's own: the last reply's
reported total (provider usage), which the copy gets with the reply, live as in a replay.

| Recording | Rebuilds in MiMo | Writers | Copy's rebuild trigger | Verdict |
|---|---|---|---|---|
| fix-git__G4fMTb5 | 0 | 1 | none due, none fired | TOKEN-/WIRE-IDENTICAL 19/19 |
| cobol-modernization__7HbthBo | 1 (seq 52) | 5 | same request (63,526) | every request before it identical (17 main, 4 writers); NOT TOKEN-IDENTICAL from the rebuild |
| make-mips-interpreter__2nchFSZ | 4 (first seq 41) | 19 | same request (63,058) | every request before it identical (17 main, 1 writer); NOT from the rebuild |
| path-tracing-reverse__xVSGMdN | 12 (first seq 44) | 6 | same request (71,184) | every request before it identical (21 main, 2 writers); NOT from the rebuild |

Fixed on the way: the replay judged "a writer is running" at the next request's send time; before a rebuilt request
MiMo had waited for that writer, so the copy launched a writer MiMo didn't (gap 13). Found: a reply's parts reordered
by a clock step (gap 23), placed as recorded. The rebuild itself (gap 19) stays unbuilt: it is host work (files the
writer wrote, the task ledger), not a spec gap; the ladder (thresholds crossed once, a writer lock, a queue) is a
host binding, as no `when` form holds several thresholds.

## For the user

1. **Publishing (USE_RESTRICTIONS.md).** Options: (a) keep the entry and recordings local (taken); (b) publish with
   the MIT notice and a pointer to `USE_RESTRICTIONS.md`, stating that the restrictions apply to derivatives;
   (c) publish only the code (wire, bindings) without MiMo's texts. Recommendation: (b) once you've read the file
   (summary above); nothing in it forbids research use or redistribution.
2. **KIT's window vs MiMo's assumption.** As shipped (decision 22) MiMo assumes 1,000,000 tokens; KIT serves 524,288.
   A trial that grows past KIT's window gets KIT's error before MiMo would rebuild (900,000), so it ends there. The
   option (not taken): `limit.context: 524288` in the overlay (thresholds every 10 % of 471,859, a rebuild at
   471,859, which needs gap 19 built). Recommendation: keep as shipped; such trials are rare at 3× the timeout.
3. **The first checkpoint fires at 45,000, not 50,000** (the research's figure): the thresholds are 5 % of the usable
   900,000. The first main request is already ~30k tokens, so most GLM trials will have one or two writers. No
   decision needed.
4. **Analytics off** as decided; checked that the model bytes don't change (s11).

## Not verified

- The install inside a task image (glibc, AVX2) and github.com's reachability from the PC's containers.
- The writer beyond scripted replies: real `write`/`edit` of `checkpoint.md`, `task` calls, a passing validation,
  extraction reflections; sub-agents; compaction/rebuild.
- KIT's real answers to these requests (the stub speaks KIT's shape; `max_tokens: 128000` was accepted on 2026-11-26).
- Headers (not compared): `user-agent: mimocode/0.1.17 ai-sdk/provider-utils/4.0.23 runtime/bun/…`,
  `x-session-affinity: <session id>`.

## Files

| File | What |
|---|---|
| `harness.yaml`, `title.yaml`, `writer.yaml` | the files of record (generated by `checks/build_yaml.py`) |
| `run.ts` | `replay` (main, title, writer streams) and `live` (never run) |
| `wire.ts` | MiMo's request bodies and stream reader |
| `mimo.ts` | the hook bindings (message, title text, `invalid` rewrite, zod, loop streak, thresholds, boundary) |
| `loader.ts`, `tools.ts` | includes and host values; tool stubs, the writer's whitelist |
| `checks/` | `static_check.sh`, `capture.py`, `kit_stub.py`, `tamper.py`, `build_yaml.py`, `scenarios/`, `data/` (the writer's task and extra tools, from the released binary's own request) |
| `SPEC-DIFF.md` | what Fausth would need |

## On the runner library (2026-12-03)

The user's decisions 20 and 21 (`lib/README.md`). `run.ts` takes its flags, harness loading (`title.yaml` and
`writer.yaml` by the engine's `$include`), recording lines, the per-request comparison (`Tally`) and the verdict lines
from `lib/ts/src/`; `loader.ts` keeps MiMo's host values; the stream reader and the store order stay MiMo's. 0.7.3 form
in the files (`checks/build_yaml.py` writes them): the hidden `invalid` tool is `offered: false` (M2; the wire no longer
drops it from `tools`, and the unknown-tool text lists the offered tools from the file). A request MiMo sent again is an
`attempt` entry with the next response, for the main loop, the title and each checkpoint writer (gap 16). The static
check's writer-gap step now accepts the library's `NOT TOKEN-IDENTICAL` verdict. Not taken up: M1's parts (`join:
parts`; the wire still splits the first user message at the reminders), the lenient-schema `reject` (gaps 6, 7: the
host's `reasons` stay). `checks/build_yaml.py` reads `checks/data/` (git-ignored; linked from the main checkout for this
port). Runner 1,229 → 1,154 lines (`run.ts`, `wire.ts`, `mimo.ts`, `loader.ts`, `tools.ts`); harness.yaml 2,079 → 2,080,
writer.yaml 1,656 → 1,657. verify: 11 of 11; static check ALL OK.

## On the runner library, phase 2, and Fausth 0.7.4's forms (2026-12-07)

The command line (`cli.main`, `cli.task`), the hosts' task and values (`host.baseHost`; the title and writer hosts have
no user, the writer's values are its own), how the copy's run ended (`replay.runRecorded`), the verdicts and the logs
with the writers' (`replay.finish`), and live's post and end (`live.post`, one try each; `live.finish`) now come from
`lib/ts`. The request streams stay MiMo's own `Stream` (title and writer streams beside the main one, clock order).
Live's retries stay MiMo's `ask`: an answer whose stream carries an error is sent again too. The repeated-step nudge
moved into the file as the `loop-streak` hook's `when`: `[{streak: steps, same: call, min: 3}, {count: fired, max:
0}]` (three finished steps with the same calls; once, since `mimo run` has one user message and it then carries the
reminder); the binding only appends the reminder to that message. Kept as code: the checkpoint writer's trigger
(each 5 % of the usable window the reported tokens cross, with a queue while a writer runs: no count of the log) and
what it inherits (the boundary is MiMo's own token budget over steps, 20,000, or 10,000 with five texts, not a plain
newest-messages budget, so `history` doesn't hold it). Runner 1,154 → 1,093 lines; harness.yaml 2,080 → 2,082. verify 11
of 11 (no recording repeats a step three times); `build_yaml.py` writes the files of record. Static check not run
(MiMo's binary is no longer on this machine).
