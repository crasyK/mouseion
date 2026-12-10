# pi 1.5.2, compaction run (2026-11-25)

**Goal:** recordings of the original pi 1.5.2 compacting its context, and a rebuild whose `run.ts replay` reproduces
them token for token: the request where pi decides to compact, the summary request, and the requests after it.
None of the ten trials of recording run 1 (`../2026-11-25-pi-rec1/`) compacted (largest prompt 119,551 tokens at a
200,000 window). Not a scored study: rewards are noted, nothing is compared.

## What pi 1.5.2 does (from source, tag v1.5.2)

- **Trigger** (`agent-session.ts` `_compactBeforeNextAssistantResponse`, before every request after the first):
  the last reply's reported usage (prompt + completion tokens) plus `ceil(chars/4)` of each later message (the tool
  results) `> contextWindow − 16384`. Also after the run's last reply (`_handlePostAgentRun` → `_checkCompaction`):
  that reply's usage alone, or, for a reply cut off at `length` below maxTokens, drop that reply, compact and ask
  again (once).
- **Cut** (`compaction.ts` `findProjectedCutPoint`): walk back from the newest message summing `ceil(chars/4)`
  (thinking included) until 20,000; cut at the next user or assistant message. In a Terminal-Bench run everything is
  one turn, so the first compaction is a split turn: no history call ("No prior history."), one turn-prefix call.
  Later compactions have no user message left to split at: one history call with the update prompt and
  `<previous-summary>`.
- **Summary call:** the same endpoint and model, `system` = the summarisation prompt, one user message (the
  serialised conversation plus instructions), no tools, `reasoning_effort` as the session, `max_completion_tokens` =
  maxTokens clamped to the context, streamed.
- **After:** `[system, user: "The conversation history before this point was compacted …<summary>…</summary>", kept
  messages …]`.

## Setup

| Item | Value |
|---|---|
| Harness | pi 1.5.2 via Harbor 0.27.0, wrapper `~/mouseion/harbor_ext/mouseion_pi.py` (as run 1) |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, thinking `high` |
| Limits in pi's models.json | **contextWindow 64000**, maxTokens 16384 → compaction above 47,616 tokens |
| Why 64000 | After a compaction the context holds the system prompt (~1.9k tokens), the summary (~2k) and up to 20,000 chars/4 of kept messages (~25k real tokens at GLM's ~3.2 chars per token): about 30k. A threshold near 48k leaves room to grow again, so long tasks compact more than once, without compacting every turn. maxTokens 16384 as in run 1: near the threshold pi clamps it to about 12k (64000 − input − 4096), which the replay must also reproduce; GLM's longest reply in run 1 was about 8k tokens. |
| Tasks | `cobol-modernization` (reached 119k tokens in run 1, so it should compact two or three times), `make-mips-interpreter`, `schemelike-metacircular-eval`, `circuit-fibsqrt` (long tasks with large reads, writes and outputs) |
| Attempts, concurrency | 1, 2 |
| Agent timeout | ×2 (`--agent-timeout-multiplier 2`): summary calls add time, and the reward doesn't matter here |
| Script | `record-compact.sh` (copied to `~/mouseion/bin/`), started as user unit `mouseion-compact1` with `ExecStopPost` removing the pause flag; pauses `fast` with `/mnt/c/llm/control/pause.flag` and keeps Windows awake (`keepawake.ps1`) like run 1 |

If a trial doesn't compact: another run with other long tasks (or a smaller window), at most three runs in all.
Afterwards: replay each recording with its window (`run.ts replay --context-window <w> --max-tokens 16384`), compare
the compactions with pi's session files (`agent/pi/sessions/` in each trial folder), and replay run 1's ten
recordings again (regression).

## Results (2026-11-25)

### Run 1 (`pi-1.5.2-compact1`, window 64000)

**Ran** 08:38–09:03 Berlin (unit `mouseion-compact1`; pause flag removed 09:03:05). Replay reports in `replays/`,
numbers from `stats.py`.

| Trial | Reward | Requests (summary) | Peak prompt | Compactions | Replay |
|---|---|---|---|---|---|
| make-mips-interpreter__yuYiRZR | 1 | 98 (7) | 48,189 | 7: before main requests 21, 26, 39, 49, 63, 69, 91 | **identical, 98/98 same bytes** |
| cobol-modernization__5ewGafh | 1 | 20 (0) | 25,426 | none | 17/20 same bytes; 18–20 differ by gap 5 (below) |
| schemelike-metacircular-eval__xVSFh9n | 0 | 3 (0) | 7,576 | none (ended on a reply cut at 16,384 tokens) | identical, 3/3 |
| circuit-fibsqrt__jrVGfSu | 0 | 2 (0) | 4,337 | none (same) | identical, 2/2 |

Only make-mips-interpreter got long enough: GLM-5.3-Flash solved cobol in 20 requests this time (run 1 of the
recordings: 52 requests, 119k tokens) and gave up on the other two after one overlong reply each.

**make-mips-interpreter, the seven compactions** (pi's session file has the same seven `compaction` entries; the
copy's `tokensBefore` and summary lengths equal pi's for all seven):

| # | Before main request (recording request) | pi's estimate (tokensBefore) | Kind | Summary prompt | Summary answer | Prompt of the next request (tokens) |
|---|---|---|---|---|---|---|
| 1 | 21 (21) | 54,009 | turn prefix (split turn, "No prior history.") | 33,146 chars, 13,345 tokens | 4,693 chars, 1,518 tokens, no reasoning, 8 s | 34,008 |
| 2 | 26 (27) | 50,106 | history update | 11,334 chars, 3,549 tokens | 5,425 chars, 2,063 tokens | 35,430 |
| 3 | 39 (41) | 48,460 | history update | 38,758 chars, 13,513 tokens | 7,519 chars, 2,837 tokens | 32,773 |
| 4 | 49 (52) | 48,274 | history update | 45,504 chars, 15,271 tokens | 7,224 chars, 2,599 tokens | 35,091 |
| 5 | 63 (67) | 47,982 | history update | 17,269 chars, 4,891 tokens | 8,807 chars, 3,269 tokens | 40,373 |
| 6 | 69 (74) | 47,788 | history update | 21,118 chars, 8,965 tokens | 10,260 chars, 3,755 tokens | 36,917 |
| 7 | 91 (97) | 48,561 | history update | 28,906 chars, 13,215 tokens | 10,027 chars, 6,175 tokens (9,751 chars reasoning), 110 s | 30,929 |

The first was set off by a 16,384-token reply (request 20: 37,617 + 16,384 tokens). Every summary request had
`max_completion_tokens` 16384 and `reasoning_effort: high`, no `tools`; all stopped normally. The summaries carried
`<modified-files>\n/app/vm.js` from the third on (written twice, edited six times; it was also read twice, so it
never shows under `<read-files>`). After the last reply (30,929 + 718 tokens) pi did not compact again. 34 of the 91
main requests had `max_completion_tokens` clamped below 16384 (12,351–16,321); the first request after each
compaction was not clamped. Tool calls: bash 92, edit 6, read 3 (one a PNG frame), write 2.

**Replay fixes found on the way.** The first replay of the finished recording parted at the seventh compaction: the
copy cut four messages earlier than pi. pi's `read` of `/tmp/frame0.png` (a frame the interpreter wrote) keeps the
image in its message; on the wire it is a placeholder line, `(tool image omitted: model does not support images)`,
but pi's estimates count the image as 4,800 characters (1,200 tokens at chars/4), which moved the cut. The copy now
reads the placeholder back as an image in all of pi's estimates and leaves it out of the summary text (pi's
`contentText`). Also fixed before the run ended: pi's system-message estimate counts the tools as declarations
`{name, description, parameters}`, not the wire's `{type, function}` objects (about 33 tokens; it matters only when
the clamp binds on a request no usage covers).

**Checks that the decision point is pinned:** the same recording replayed with window 200000 stops at request 21
("pi compacted here and the copy didn't"); with 63000 the copy compacts before pi (request 25); with 65000 it misses
pi's third compaction (request 41). make-doom-for-mips (window 56000) replayed at 55000 or 57000 differs from
request 15 or 16 on.

**Gap 5 in cobol-modernization** (not compaction): request 17's reply called `edit` with `edits` nested twice. pi
answered `Validation failed for tool "edit":\n  - edits.0.oldText: missing\n  - edits.0.newText: missing\n\nReceived
arguments:\n{…}` (arguments pretty-printed); Fausth's engine writes `{"error":"invalid arguments: does not match the
input schema"}` (§8.1 finds no reason for a nested schema). Requests 18–20 differ only in that tool message.

### Run 2 (`pi-1.5.2-compact2`, window 56000)

**Why:** only one trial of run 1 compacted. Run 2 took tasks like it (large reads and outputs) and a second window,
56000 (threshold 39,616), so the trigger is checked at two settings. **Ran** 09:06–10:06 Berlin (unit
`mouseion-compact2`).

| Trial | Reward | Requests (summary) | Peak prompt | Compactions | Replay |
|---|---|---|---|---|---|
| make-mips-interpreter__jrgT5hp | 1 (stopped at its 60-minute limit; the tests passed) | 134 (11) | 41,441 | 10: before main requests 37, 38, 52, 60, 67, 73, 85, 88, 93, 112; an 11th cut off by the time limit | **identical as far as recorded, 133/133 same bytes**; seq 134 not comparable (below) |
| make-doom-for-mips__HtMgq2c | 0 | 64 (4) | 40,482 | 4: before main requests 19, 27, 29, 46; then a cut-off last reply (below) | **identical, 64/64 same bytes** |
| path-tracing-reverse__BCXWy3i | 0 | 19 (4) | 46,271 | 4: before main requests 13, 14, 15, and **after the last reply** | **identical, 19/19 same bytes** |
| extract-elf__y5AVzyZ | 1 | 6 (0) | 7,587 | none | identical, 6/6 |

All compactions match pi's session files (`tokensBefore`, summary length, file lists): doom's carry
`<read-files>` (`/app/doomgeneric/doomgeneric/doomgeneric_img.c`) and, from the fourth, `<modified-files>`.

- **path-tracing-reverse** compacted before three consecutive requests: its kept tail (objdump output) alone was
  about 45k tokens, above the threshold, so each new reply crossed it again. Its last reply ran to 16,384 tokens and
  stopped at `length`, exactly maxTokens, which pi doesn't treat as recoverable; the threshold check after the run
  (46,271 + 16,384 = 62,655) then made one more summary request, which nobody reads. The copy makes it too.
- **make-doom-for-mips** ended on a reply cut off at 11,781 tokens, the clamped limit (`length` below maxTokens).
  pi's recovery: drop that reply from the context, compact, ask again. Without the dropped reply's 11k tokens of
  reasoning, the newest messages after the fourth summary came to less than 20,000 chars/4 before the first kept
  message, so there was nothing to summarise; pi made no request and the run ended. The copy first compacted here
  (counting the dropped reply), so this path was built (`afterAnswer`) and now matches.
- **The second mips trial** was stopped by Harbor (60-minute limit) during its eleventh compaction: the summary
  request (seq 134) went out and its answer broke off. The tool result before it is in no file: pi's next main
  request was never sent, its session file stops at 09:03:34 (the last entries weren't written before the kill) and
  the JSON output lacks it too. The copy needs it (its length counts in the trigger and the cut), so seq 134 can't
  be rebuilt; the replay reports it as not comparable rather than different. It also compacted before two
  consecutive requests (37, 38): right after the first, pi's estimate was still 44,324 tokens, above the threshold.
  59 of its 123 main requests had a clamped limit (10,618–16,323).
- **The first request after a compaction** is estimated without usage (chars/3.5 of everything). In the second mips
  trial its limit was clamped (request 55: 16292), and the copy's was 72 tokens higher: pi's system message keeps
  its four tools with `constrainedSampling: {type: "json_schema", strict: "prefer"}`, 63 characters each that never
  reach the wire. Fixed in `wire.ts`.

## What pi's compaction does on the wire

1. Main request *n* goes out as usual. Before request *n*+1, pi adds the last reply's reported usage (prompt +
   completion tokens) and `ceil(chars/4)` of each tool result after it; above window − 16384 it compacts.
2. **Summary request(s)** to the same endpoint, between the two main requests: keys `model, messages, stream,
   stream_options, store, max_completion_tokens, reasoning_effort` (the main request's keys without `tools`);
   `messages` = `[system: "You are a context summarization assistant. …", user: [text: <prompt>]]`; streamed;
   `max_completion_tokens` = 16384 (maxTokens clamped by the same rule; it never bound here); `reasoning_effort` as
   the session (`high`). The first compaction of a Terminal-Bench run is a split turn: one request whose prompt is
   `# Conversation\n[User]: <task>\n\n[Assistant tool calls]: bash(command="…")\n\n[Tool result]: …\n\n# Instructions\n<turn
   prefix prompt>`. Later ones: one request with `<conversation>\n…\n</conversation>\n\n<previous-summary>\n…\n
   </previous-summary>\n\n<update prompt>`. GLM answered in 6–117 s with 0.6k–6.2k completion tokens, mostly
   little reasoning.
3. Main request *n*+1 = `[system, user: [text: "The conversation history before this point was compacted into the
   following summary:\n\n<summary>\n" + summary + "\n</summary>"], kept messages …]`. The kept part starts at an
   assistant message (with its `reasoning_content` and tool calls); the task text survives only inside the summary.
   For a split turn the summary is `No prior history.\n\n---\n\n**Turn Context (split turn):**\n\n` + the model's text;
   file lists follow. This request's `max_completion_tokens` is estimated from characters, not usage.
4. Once more after the last reply: the same test on that reply's usage (a summary request at the very end), or, for
   a reply cut off below maxTokens, drop it, compact and ask again.

## What the rebuild reproduces

- **Byte for byte** in every recording where pi compacted (98 + 64 + 19 + 133 = 314 requests, 25 of them summary
  requests, 25 compactions): the point of each compaction (same request), every summary request (turn prefix and history update), the
  requests after it given pi's recorded summary, the clamped `max_completion_tokens` around it, the summary
  after the last reply (path-tracing-reverse) and the dropped cut-off reply (make-doom-for-mips). The copy's
  `tokensBefore` equals pi's session file for all of them.
- The only request that can't be compared is the cut-off summary request of the second mips trial (seq 134, above).
  The only difference in the eight recordings is gap 5 (one invalid `edit` call in cobol-modernization), not part of
  compaction.
- **Not seen in a recording, so built but unchecked or not built:** a reply cut off below maxTokens followed by a
  successful compaction and retry (built; doom's attempt found nothing to summarise); a failed summary (`length`,
  error, tool call: built, never happened); several images in one tool result (one assumed per placeholder);
  recovery after a provider's context-overflow error (not built); `isRecoveryOmissionSuffix`, where the dropped
  reply directly follows the cut (not built).
- `tools.ts` is not tested by replay. Its image read now ends in pi's placeholder line, so live runs count the image
  like pi.

## Regression

The ten recordings of run 1 (`replays/regression-*.txt`): all token-identical, 123 of 123 requests byte-identical.
`npx tsc --noEmit -p .` passes. A live run of the copy without tools (`recordings/copy-smoke-compaction-1.jsonl`)
replays identical.

## Files

`record-compact.sh` (the PC script), `keepawake.ps1`, `stats.py` (per-trial numbers), `replays/` (one report per
recording, `regression-*` for run 1). pi's session files stay in the trial folders on the PC
(`~/mouseion/tb/jobs/pi-1.5.2-compact{1,2}/<trial>/agent/pi/sessions/`).
