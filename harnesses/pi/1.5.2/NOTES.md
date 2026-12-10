# pi 1.5.2

> **Licence and attribution.** This entry is derived from pi 1.5.2 (MIT; Copyright (c) 2025 Mario Zechner). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

**Source:** [earendil-works/pi](https://github.com/earendil-works/pi), tag `v1.5.2`, commit
`b4afdddf44e059c67ccf5097e5317d913521b470`; npm `@earendil-works/pi-coding-agent@1.5.2`. MIT, "Copyright (c) 2025
Mario Zechner": the prompt, tool texts and the ported logic in `wire.ts`, `tools.ts` and `compaction.ts` keep that
notice.
Research behind it: `../../../research/pi-versions/`.

**Scope:** `pi --print --mode json`, default tools (read, bash, edit, write), a custom OpenAI Chat Completions
provider with `compat.supportsDeveloperRole: false`, no AGENTS.md or CLAUDE.md, no skills, no extensions.

**Fausth:** engine 0.7.0 (branch `feat/v0.7`; 0.6.0 before, tag `v0.6.0`, `a5fd2dd`), imported from the sibling
checkout `../fausth`. A 0.7 engine runs only `harness/0.7` files; the port from 0.5.6 is described under "Gaps"
below, the move to 0.7 under "On Fausth 0.7".

| File | What |
|---|---|
| `harness.yaml` | the rebuild; the reference tools' behaviour as comments at each tool |
| `wire.ts` | pi's Chat Completions format as a host adapter |
| `tools.ts` | pi's four tools |
| `compaction.ts` | pi's automatic compaction: the binding of the `pre_request` hook `compaction` (handler `pi_compact`), plus pi's check after the last reply (gap 7) |
| `run.ts` | the bare runner: `live` runs a task, `replay` checks a recording of the original pi |

```bash
cd mouseion && pnpm install
node --import tsx harnesses/pi/1.5.2/run.ts live --task "..." --base-url <url> --model <id> --key-env <VAR> --cwd <dir>
node --import tsx harnesses/pi/1.5.2/run.ts replay recordings/<id>.jsonl [--context-window N] [--max-tokens N] [--session F]
```

`--context-window` and `--max-tokens` must be the values in pi's `models.json` for that run (pi's defaults: 128000
and 16384); they set `max_completion_tokens` and, with the window, when pi compacts. `--session` takes pi's session file
for tool results the recording lacks (a run stopped during a compaction). Never run `live` with tools on a machine you care about: the model
chooses the shell commands (`--no-tools` answers every call with a fixed text, for smoke tests).

## On Fausth 0.7 (2026-11-26)

Moved from the runner into the file (spec 0.7, the user's decision 10 of 2026-11-26):
- **Host values (gap 6):** `${CWD}` is a standard name, `${PKG}` is declared in `host_values`; Fausth fills them at
  load (`fillHostValues`, §2.1) with the values `run.ts` supplies, instead of `run.ts` replacing them in the prompt.
- **Compact-and-retry after a cut-off reply (`afterAnswer`, spec 0.6 Appendix B open point 3):** the post_response
  hook `after_answer` runs `pi_after_answer`, whose binding (`PiCompactor.afterAnswerDecision`) applies pi's rule
  to the hook input (`context`: the request the reply answered) and the host's last answer: `allow`, or `retry`
  with a `replace_context` (pi's summary, `keep`, `wrap: false`) when pi would drop the reply, compact and ask
  again. The compaction step itself was not built before (the copy threw); it now calls the same `compact` as the
  threshold path with reason `overflow`, from `research/pi-versions/compaction.md`. No recording reaches it, so it
  is unverified; every recording's hook answers `allow`.

Still host-side: pi-schema's own reasons (gap 5, `reasons`), pi's repairs before the check (gap 4: `pre_check`
could hold them now, but no stand-in existed and no recording needs one), the check after the last reply (`afterRun`,
open point 2), the wire. Port check: `python3 tools/verify.py` in a copy of Mouseion on the 0.7 branch (`feat/v0.7`): 51 of 51 recordings as expected, every verdict unchanged; this entry's 18 recordings byte-identical as before.

## Status (2026-11-25)

- **Static check: identical.** The rendered system prompt is byte-identical to pi's (checked against the text
  rebuilt from the npm bundle), the tools match pi's in content and order, and a first request has pi's messages
  and keys in pi's order.
- **Tools:** the four tools give pi's texts on the cases tried (reads with and without limits, missing files,
  offsets past the end, edits that succeed, miss or match several times, bash output, empty output, exit codes,
  2000-line truncation, timeouts).
- **Replay machinery:** a live run of the copy through the recording proxy (KIT GLM-5.3-Flash, tools off) replays
  as token-identical, including the server's tool-call ids.
- **Compaction: byte-identical** (2026-11-25, `runs/2026-11-25-pi-compaction/`). Four Terminal-Bench 2.1 trials of
  pi 1.5.2 with a small context window in models.json (64000 and 56000) compacted 25 times between them; every
  request the copy sends in replay, summary requests included, is the byte string pi sent (314 requests, 25 of them
  summary requests; one more, cut off by a time limit, can't be rebuilt), and its `tokensBefore` equals pi's session
  file for every compaction. Paths seen: first compaction as a split turn,
  history updates with the previous summary, compaction before consecutive requests, a summary after the last reply,
  and a cut-off last reply that pi dropped without anything left to summarise.
- **On Fausth 0.6: byte-identical on all 18 recordings** (2026-11-25, before the tag, engine of `feat/v0.6`). The
  ten of `runs/2026-11-25-pi-rec1/` (window 200000) and the eight of `runs/2026-11-25-pi-compaction/` (their windows,
  56000 or 64000) replay with every compared request the bytes pi sent: 468 requests, 25 compactions; the cut-off
  summary request of make-mips-interpreter__jrgT5hp stays not comparable. cobol-modernization__5ewGafh, which
  differed under 0.5.6 by gap 5 (requests 18–20), is identical now: pi's texts are in `harness.yaml` and `run.ts`
  gives pi-schema's reasons.
- **Against the original pi: token-identical, byte for byte** (2026-11-25, `runs/2026-11-25-pi-rec1/`). Ten
  Terminal-Bench 2.1 trials of pi 1.5.2 (KIT GLM-5.3-Flash, thinking high): all 123 requests the rebuild sends in
  replay are the bytes pi sent, across 125 tool calls (bash 102, write 11, edit 8, read 4), parallel calls, tool
  errors and returned reasoning. Replay feeds the recorded tool results, so this proves the harness and wire side,
  not `tools.ts`; the tools are checked only by the cases above.

## Gaps: where Fausth and pi part

On Fausth 0.5.6, host-side workarounds kept the copy token-identical. In recording run 1, gaps 1, 2, 3 and 6 came up
in every trial and the workarounds held; 4, 5 and 7 never came up (no malformed, unknown or invalid tool call; the
largest prompt was 119,551 tokens, far from compaction). The compaction run (`runs/2026-11-25-pi-compaction/`)
brought up gap 7 (now covered) and, once, gap 5 (an `edit` call with nested `edits`: pi answers "Validation failed
for tool \"edit\": …" with the received arguments, Fausth "invalid arguments: does not match the input schema").

**Decided (the user, 2026-11-25):** candidates 1, 2, 3, 5 and 7 go into **Fausth 0.6**: tools in declared order,
the provider's call ids kept, arguments sent back in the model's key order, the engine's error texts wordable in the
harness file, and for compaction `replace_context` with `keep` and `wrap: false` plus `usage` and reasoning in the
`pre_request` hook input. Gaps 4 and 6 get no spec change.

**Done: the copy runs on Fausth 0.6** (2026-11-25). The workarounds for gaps 1, 2 and 3 left `wire.ts`, gap 5 is
covered, and compaction is a hook in `harness.yaml`; the column "On 0.6" says what is left. pi's argument text is
0.6's default form, `model_order` (spec §9.4; the second form, `sorted_ascii`, is Hermes's), so the file names no
`argument_text`.

| # | Gap | On 0.5.6 | On 0.6 |
|---|---|---|---|
| 1 | **Tool order.** Fausth 0.5 rendered tools sorted by id (bash, edit, read, write, §9); pi sends read, bash, edit, write. | `wire.ts` put them back in pi's order. | **Gone.** The engine offers the file's order (§9), which is pi's; `wire.ts` sends the tools as the request lists them. |
| 2 | **Tool-call ids.** The engine named calls `c<seq>-<i>` and dropped the server's ids; pi sends the server's ids back. | `wire.ts` mapped them back by position. | **Gone.** `toFausth` passes the server's id as `call_id` and the engine keeps it (§7); `wire.ts` sends the request's ids. |
| 3 | **Argument text.** Fausth's adapter wrote arguments as canonical JSON (sorted keys); pi writes them in the model's key order. | `wire.ts` used `JSON.stringify` of the parsed arguments. | **Gone.** The engine writes pi's text, `JSON.stringify` of the parsed arguments (§9.4, form `model_order`, the default), and logs it as `args_text`; `wire.ts` sends `argsText`. A malformed call is the engine's too: `toFausth` passes the text and pi's parse error (`malformed`, `parse_error`) and the call goes back as `{}`. |
| 4 | **Repair before checking.** pi coerces types and repairs `edit` arguments (`edits` as a string, top-level oldText/newText) before checking them; Fausth checks first. | Not covered: such calls end differently. | Unchanged on 0.6. Since 0.7 a `pre_check` hook can repair (§5.4); not built (no recording needs it). |
| 5 | **Texts the engine writes.** Unknown tool, invalid arguments and malformed JSON got Fausth's texts (§8.1); pi has its own ("Tool <name> not found", "Validation failed for tool ...", "Invalid arguments for tool ..."). | Not covered. | **Covered.** `harness.yaml` has pi's words in `texts` (§8.2); `run.ts` gives pi-schema's reasons through the host's `reasons` (§8.1) for a missing member and a wrong type, the messages checked against pi's bundle; any other failure falls back to Fausth's reasons. |
| 6 | **Host values in the prompt.** pi's prompt holds the working directory and its install path; Fausth renders the prompt as written. | `run.ts` fills `${CWD}` and `${PKG}` before loading. | Unchanged on 0.6. **In the file on 0.7:** `${CWD}` (standard) and `${PKG}` (declared), filled at load (§2.1). |
| 7 | **Compaction.** Above context window − 16384 tokens (the last reply's usage plus chars/4 of later messages) pi summarises everything but the newest ~20,000 chars/4 with a separate request to the same model (its own system prompt and instructions, no tools) and sends `[system, summary as a user message, kept messages]` from then on. | `compaction.ts` on the host: the same trigger, cut, summary requests and projection; `wire.ts` sent the projected history. | **In the file.** The `pre_request` hook `compaction` runs `pi_compact`, whose binding (`compaction.ts`) reads `context` (reasoning included) and `usage` from the hook input, makes pi's summary request(s) and returns `replace_context` with pi's summary message, `wrap: false` and `keep`; the engine renders pi's history itself. Still host-side: pi's check after the last reply (`afterRun`) and its compact-and-retry after a cut-off reply (`afterAnswer`): spec 0.6 Appendix B, open points 2 and 3. |

Smaller host-side items handled in `wire.ts`: user messages go out as a list of text parts; an assistant turn with
neither text nor tool calls is left out; earlier reasoning goes back under the field the server streamed it in, for
every assistant message (Fausth's adapter: `reasoning_content`, current turn only; the same within one task);
empty tool output becomes `(no tool output)`; `max_completion_tokens` follows pi's estimate (the last reply's usage
plus chars/3.5 of later messages; with no usable usage, the whole context, its system message counted as the prompt
plus the tools as declarations `{name, description, parameters}`; an image in a tool result, which the wire shows as
`(tool image omitted: model does not support images)`, counts 4800 chars).

Not rebuilt in `tools.ts`: image reads (answered with pi's text-only note and the wire's placeholder line for the
image, as pi sends them to a text-only model), edit's fuzzy matching, bash's live output.

## Compaction (gap 7)

**What pi 1.5.2 does** (source: `core/compaction/compaction.ts`, `utils.ts`, `core/agent-session.ts`,
`core/session-manager.ts`, `core/messages.ts`; `../../../research/pi-versions/compaction.md`):

1. **When.** Before every request but a run's first (`_compactBeforeNextAssistantResponse`): the last reply's usage
   (prompt + completion tokens as the server reported them) plus `ceil(chars/4)` of each later message (the tool
   results) `> contextWindow − 16384`. Once more after the run's last reply (`_checkCompaction`): that reply's usage
   alone, or its prompt above the window (silent overflow); a last reply cut off at `length` below maxTokens is
   dropped instead, then pi compacts and, if that worked, asks again (once).
2. **Where to cut.** Walk back from the newest message summing `ceil(chars/4)` (text, thinking, tool name and
   arguments, tool output) until 20,000; cut at the nearest user or assistant message at or after that point. A
   Terminal-Bench run is one turn, so the first cut splits it: no history request ("No prior history."), one
   turn-prefix request. Later cuts find no user message to split at: one history request with the update prompt and
   the previous summary.
3. **The summary request.** Same endpoint and model; `system` = the summariser's prompt; one user message with the
   conversation as text (`[User]:`, `[Assistant]:`, `[Assistant tool calls]: name(k=<JSON>, …)`, `[Tool result]:`
   cut to 2000 chars; thinking left out) and the instructions; no tools; `reasoning_effort` as the session;
   `max_completion_tokens` = maxTokens clamped to that request; streamed. A `length` stop, an error or a tool call
   fails the compaction and the request goes out uncompacted.
4. **After.** `[system, user: "The conversation history before this point was compacted into the following
   summary:\n\n<summary>\n…\n</summary>", kept messages, later messages]`. The stored summary is the model's
   text (split turn: `No prior history.\n\n---\n\n**Turn Context (split turn):**\n\n` + text) plus
   `<read-files>`/`<modified-files>` lists from read/write/edit calls, carried into later compactions. Kept replies'
   usage no longer counts (their timestamps predate the summary), so the first request after a compaction estimates
   its whole input by chars/3.5 for `max_completion_tokens`.

**In the copy** (on Fausth 0.6): the `pre_request` hook `compaction` calls `PiCompactor.handle` (the binding of
`pi_compact`), which runs pi's trigger on the hook input's `context` and `usage`; `compact` finds pi's cut, builds
pi's summary request(s) and sends them through the host (replay: compared with the recording, answered with pi's
recorded summary); the result goes into `compactor.compactions`, and the decision `replace_context` (pi's summary
message, `wrap: false`, `keep` = the kept messages) makes the engine render pi's history. (On 0.5.6,
`PiCompactor.beforeRequest` ran before `wire.body` and `PiWire.body` projected the history itself.) `afterRun`
repeats pi's check after the last reply; `afterAnswer` does pi's recovery from a reply cut off at `length` below
maxTokens without tool calls (drop it, compact, ask again once; the engine never sees the dropped reply). The engine
keeps the whole conversation in its log; `live --log` writes the compactions next to it. pi's estimates see two
things the wire doesn't show, both rebuilt: its tools' `constrainedSampling` field in the system message, and images
in tool results (4800 chars each; the wire has a placeholder line). Not covered: recovery after a provider's
context-overflow error, the `isRecoveryOmissionSuffix` corner of the cut, several images in one result, `/compact`,
extensions.

**How it mapped onto Fausth 0.5** (kept for the record; 0.6 solved 1–3). The spec's recipe (Appendix A.3) is a
`pre_request` hook whose handler counts the tokens in `context`, asks a model for a summary and returns
`replace_context`. The trigger point fits (pi checks before every request) and the summary request can live in the
handler's binding, with pi's prompts as the hook's `with`. Four things kept it from reproducing pi:

1. `replace_context` replaces *all* messages after the system prompt with one user message; pi keeps the newest
   ~20,000 chars/4 as they were (assistant messages with tool calls and reasoning, tool results).
2. The text is wrapped (`<hook event="pre_request" id="…" decision="replace_context">…</hook>`, §9.2) and excerpted
   to `limits.max_hook_text` (default 4000 code points; pi's summaries here ran 4.7–10.6k chars); pi's message is its
   own wrapper around the summary.
3. The hook input has `context` without reasoning and no token usage; pi's trigger uses the server's reported usage
   and counts reasoning in its estimates, so a handler can't compute pi's decision.
4. pi's check after the last reply has no event: `stop` allows only `continue` and `add_context`.

**Done in Fausth 0.6** (the user's decision, 2026-11-25): `replace_context` takes `keep` (the newest messages of
`context` that stay) and `wrap: false` (the text is the message as it is, and not excerpted to `max_hook_text`), and
the `pre_request` hook input has `usage` (the last answer's) and `context` with reasoning. That solves 1–3; pi's check
after the last reply (4) stays outside the file (`afterRun`), as does its compact-and-retry after a cut-off reply.

## Fausth 0.7.2 (port, 2026-11-29)

The file declares `spec: harness/0.7.2`; `tools/verify.py` stays as expected for every recording.

Nothing moves: pi's compaction already fits `replace_context` (`text`, `keep`, `wrap: false`), and its summary request brings its own system prompt and no tools. `wire.ts` and `compaction.ts` name the tool role explicitly where they assumed every non-user, non-assistant message is a tool message (0.7.2's context messages have roles `system`, `developer`, `user`; pi has none).

## On the runner library (2026-12-03)

The user's decision 20 (`lib/README.md`). `run.ts` takes its flags, harness loading, recording reading, the
per-request comparison (`Tally`, sharing the report's lines so compaction notes stay in order) and the verdict line
from `lib/ts/src/`; `wire.ts` reads the stream with `lib/ts/src/chat.ts` (pi's three reasoning fields, first one
wins) and writes the tools with its helper. pi's check after the run's last reply, which the runner used to call
after the engine returned, is now the `stop` hook `after_run` (binding `pi_after_run` on the hook's `context`); the
threshold compaction after the last reply in the compaction run stays byte-identical. Runner 1,406 → 1,289 lines
(`run.ts`, `wire.ts`, `compaction.ts`, `tools.ts`); harness.yaml 199 → 206. verify: 18 of 18.

## On the runner library, phase 2 (2026-12-07)

The command line (`cli.main`, `cli.task`), the host's task (`host.baseHost`), the reply's calls by tool and
normalised arguments (`replay.Calls`), a call's result in the next main request (`chat.toolResult`), how the copy's
run ended (`replay.runRecorded`), and live's post (`live.post` with the bare runner's own policy as a `live.Retry`:
any failure, three more times, 2 s doubling) and end (`live.finish`) now come from `lib/ts`. The verdict stays pi's
own (token only, with the compactions and the summary requests a stopped run can't rebuild). The 0.7.4 forms were
already in the file since the pilot (2026-12-04: the compaction triggers as `when`s with the host's count). Runner
1,278 → 1,233 lines; harness.yaml 219 → 219. verify 18 of 18 (rec1 and compaction).
