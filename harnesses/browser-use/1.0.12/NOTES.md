# browser-use 1.0.12

> **Licence and attribution.** This entry is derived from browser-use 1.0.12 (MIT; Copyright (c) 2024 Gregor Zunic). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

A browser agent whose action is code: each turn the model writes Python that a persistent REPL runs against a
local Chromium (Pydantic AI's agent loop with browser-use's capabilities). Static rebuild on Fausth **0.7.5**,
2026-12-09. Research: `research/browser-use-versions/` (start with `README.md`, then `raw-output-cut.md`). Run
files: `runs/2026-12-10-browser-use-rec1/` (not run).

```
# reference bytes from browser-use's own loop (its venv; sockets blocked, a scripted worker, no browser)
python3 -I checks/scenarios.py <scenarios dir>
<bu venv>/bin/python -I checks/bu_side.py <scratch>/<name> <scenarios dir>/<name>.json <out>/<name>   # per scenario
# the static check
.venv/bin/python harnesses/browser-use/1.0.12/checks/first_check.py <out> <scenarios dir>
# replay a recording with its world log
.venv/bin/python harnesses/browser-use/1.0.12/run.py replay <recording.jsonl> --world <world.jsonl>
```

## Status (2026-12-09)

- **Static check: ALL OK** (`checks/first_check.py`, 28 checks): the texts (prompt, delivery, repair, not-run,
  summary, checkpoint, judge) are browser-use's; the first request rendered by the engine is byte-identical for two
  setups (9,003 and 9,052 bytes); the judge's `final_result` tool and the summary request's settings are Pydantic
  AI's and browser-use's; `pydantic_core.to_json` agrees on 320 argument texts (floats); **eight scenarios run
  through browser-use's own loop** (`checks/bu_side.py`: `loop.run` and `Agent._judge` as shipped, sockets blocked,
  a scripted transport and worker) replay token- and wire-identical with every request byte-identical: `main` 7 of 7
  (page reads, a traceback, a 12,000-character clip, a screenshot with vision off, two calls in one reply, Unicode,
  `finish_from_repl`, the cached judge), `delivery` 5 of 5 (the step budget, `NOT_RUN`), `text` 4 of 4 (a text
  answer, the separate judge), `repairs` 9 of 9 (placeholder, split delivery, `<tool_call>` text, unknown tool,
  invalid arguments), `compaction` 6 of 6 (two summaries and checkpoints), `errors` 5 of 5 (a 500 the SDK resends, a
  cell timeout, `SystemExit`, a lost browser), `options` 2 of 2 (`extend_system_message`, `reasoning_effort`, judge
  off), `mixed` 3 of 3 (the end strategy); the compaction trigger's character counts equal `_due`'s at every
  request; a one-byte change in a request and in a cell's raw output is each caught.
- **The run wrapper's world tap** checked offline the same way (`runs/…/check_tap.py`): all eight scenarios replay
  identically from the tap's `world.jsonl`.
- **Not recorded.** The image hasn't been built; the worker tap and the page server's reward beacon haven't run in
  a real worker and browser (no browser on the homeserver).
- `live` exists, runs only with `--no-tools`; never run.

## What browser-use sends

`POST /chat/completions`, not streamed, compact JSON with raw UTF-8, keys `model, stream, messages,
[max_completion_tokens], [reasoning_effort], tool_choice, tools`, with openai 3.66.0's headers under
`pydantic-ai/2.66.0`. Messages: the system prompt (fixed, plus `LOCAL_PROMPT` for a launched browser), a second
system message with the workspace path JSON-quoted, the task, then Pydantic AI's history: assistant messages with
`reasoning_content` sent back (and backfilled as `""`), the provider's call ids, arguments re-serialized by
`pydantic_core.to_json`; tool messages holding a JSON list (`["<cell output>"]`) or `{"error": …}`. Tools
`python`, `finish_from_repl`, `finish`, `tool_choice: "auto"`; no effort unless `ChatOpenAI(reasoning_effort=…)`.
After `max_steps` requests a `DELIVER_NOW` user message and a delivery-only turn (two tools, `required`). Side
calls: a compaction summary past 180,000 characters (12,000 tokens, effort low, no tools), and the judge after the
run: the last request resent with one more user message (content parts), then a separate judge request only if that
gives no verdict.

## How it maps to Fausth

| browser-use | Fausth 0.7.5 | Runner |
|---|---|---|
| system prompt, `extend_system_message` | `prompt` + `${EXTRA}` | `values_from` |
| the workspace message (`@agent.instructions`) | `session_start` hook, `core_context` with `message: {role: system}`, `${WORKSPACE:json}` | — |
| `python`, `finish_from_repl`, `finish` | tools (bindings), `check_arguments: none` | `tools.validate` (Pydantic's lax rules), `tools.python_text`, the delivery checks |
| the REPL and the browser | — (the world) | the world log (`run.World`), `tools.clip`, `tools.error_of` |
| Pydantic AI's graceful end strategy, retry-wins | bindings' results; the run ends at the next `pre_request` | `Run.settle`, `hook_delivered` |
| step budget, `DELIVER_NOW` | `pre_request` hook `deliver` → `add_context` (`wrap: false`, own message) | `hook_deliver`; the narrowing in `wire.main_body` (gap 4) |
| text replies (`<tool_call>` markup, placeholders) | `post_response` hook `reply` → `retry` with `keep_reply`, `request` + `sticky` | `hook_reply` |
| compaction | `pre_request` hook `compaction` → `replace_context` (`keep`, `text`) after a host side call | `side.Trigger`, `side.summary_body`, `Replay.compact` |
| the judge | `stop` hook keeps the context; the requests are host side calls | `side.cached_body`, `side.run_body`, `Replay.judge` |
| reasoning field, backfill, float forms, content-part user message | — | `wire.py`, `tools.to_json` |
| `x-stainless-*` headers, retries | — | the recording; `wire` compares bodies |

Runner code: `run.py` 573 lines (the `Run` state of BrowserLoop and the output tools, 250; `World` and `Replay`,
300), `pai.py` 211 (the Pydantic AI history mirror), `wire.py` 215, `side.py` 291 (compaction and judge), `tools.py`
326 (results, JSON writer, validator).

## Gaps: where Fausth and browser-use part

| # | Gap | Where it stays | Covered |
|---|---|---|---|
| 1 | **The workspace message's path is `json.dumps`'d** (ASCII escapes); `${WORKSPACE:json}` keeps non-ASCII raw | file (`:json`) | yes for an ASCII path (the run's `/out/workspace`); a non-ASCII path differs (B1) |
| 2 | **Argument text is Pydantic's re-serialization:** `pydantic_core.to_json` of the parsed dict, Python float forms (`1e+16`, `1.0`), inf/nan → null, `{}`, `{"INVALID_JSON": raw}` | `wire.py`/`tools.to_json` writes the text; the file says `model_order` | yes, 320 float cases (B2) |
| 3 | **Tool results are a JSON list or `{"error": …}` written by the host**, not text the engine wraps | bindings return the serialized text; `texts.tool_error: "{error}"` | yes |
| 4 | **The delivery-only turn's narrowing** (two tools, `tool_choice: required`, sticky) starts from a `pre_request` hook, which can only add context | `wire.main_body(deliver_only=…)` | yes (bytes); the log doesn't show the narrowing (B3) |
| 5 | **Compaction is a host side call** (the summary request, its archive file with a uuid4 path, an OR trigger on characters or tokens that counts bu-pi's JSON form) | `side.py`, `Replay.compact` reads the path from the next recorded request | yes (scenario `compaction`); the path is the recording's (B4) |
| 6 | **The post-run judge**: a cached turn on the last request's projected history plus a user message with content parts, then maybe a separate request with the whole (unprojected) transcript as text | host side calls after the run, `stop` hook keeps the context | yes (B5) |
| 7 | **Pydantic AI's message model** (part kinds, retry prompts as user or tool messages, timestamps in `_chars`) under the engine's log | `pai.py` mirrors it; `wire.conversation` checks each engine entry against it | yes |
| 8 | **Reasoning sent back in its own field and backfilled** (`""` at the end of later tool-calling assistant messages) | `wire.backfill` | yes (B6) |
| 9 | **Pydantic's error texts**: validation lists and serde's `json_invalid` message | validation: `tools.validate` (missing, extra, string type, bool); `json_invalid` read from the recording | partly (B7) |
| 10 | **Headers** (`x-stainless-read-timeout` follows the time left) | the recording; not compared | — |
| 11 | **The clock**: time-budget delivery, `NO_TIME`, the cell timeout | read from the recording and the world log | yes when recorded |
| 12 | **Graceful end strategy and retry-wins** (later calls answered without running, an output not taken after a retry) | bindings' results in `Run.settle` | yes (scenarios `mixed`, `repairs`) |

**Not ported yet** (the replay reads the tool message from the recording and reports it as "not rebuilt"):
`json_invalid` arguments, non-object JSON arguments; a reply with neither text nor calls, `<think>` tags in text
(reported unported); validation of other member types; vision on; secrets (none configured: `Repl.call`'s and the
pump's redaction change nothing); domain notices (`after_cell`, off without domain lists); a run that ends without
a delivery feeding the judge (its status and text); the reattach notes beyond the three forms.

**Untested edges** (no scenario yet): delivery and compaction before the same request; empty and thinking-only
replies; time-based delivery and `NO_TIME` (read from the recording); the usage-limit end (`request_limit` =
`max_steps + 1`); linked-file checks with files that exist (needs the world's `deliver` entries, which the tap
writes); statuses other than `completed`; a non-ASCII workspace path; tool names with quotes in the unknown-tool
text (Python's `repr`).

## For the user

Decisions that change what the entry is; the conservative option is what the files do.

1. **Mode `default`, not `ultrafast`.** 1.0 has one agent (the REPL loop); `ultrafast` adds the accessibility-tree
   page state and is the default only for Browser Use gateway aliases. With `ChatOpenAI(base_url=…)` users get
   `default`. Recommendation: `default` now; `ultrafast` as a second pass that ports `ax.py`'s formatter (about 330
   lines, a day; `research/browser-use-versions/raw-output-cut.md`).
2. **No reasoning effort.** browser-use sends none to an OpenAI-compatible backend unless
   `ChatOpenAI(reasoning_effort=…)` sets it; the other entries were recorded at `high`. Your brief gives
   `ChatOpenAI(model, base_url=…)`, so the run sends none (`EFFORT=high ./record-browser-use.sh` adds it).
   Recommendation: as the brief, none.
3. **Step budget 25** (default 100). MiniWoB pages need 3–10 steps; 25 leaves room and makes the delivery turn
   (request 26) likely only where the model gets lost. Recommendation: 25; the static check covers the delivery
   turn.
4. **Judge on** (browser-use's default): one or two extra requests after each run, part of the wire.
   Recommendation: on.
5. **Tasks: MiniWoB++ v1.1, served with one injected script** (a seed per task, an hour instead of 10 s per
   episode, no START cover, the reward beaconed out). Without it the pages end each episode after 10 s with reward
   −1 and generate a new random problem. The pages themselves are byte-for-byte the release's. Recommendation: as
   is. Alternative: WebVoyager-style local copies (bigger, unpinned answers judged by a model).
6. **Compaction isn't reached in 25 steps** (180,000 characters). To record one: a long-reading task or
   `max_context_chars` set small for one extra trial (a setting change, so a separate job). Recommendation: decide
   after the first run; the static check covers it.
7. **Level B (the worker's IPC with the browser daemon) is logged in every trial but not replayed.** Replaying it
   means running the model's code again, which Mouseion never does on the homeserver. Recommendation: keep logging;
   decide later whether a sandboxed REPL replay is worth it.
8. **Offline by proxy variables and a socket guard**, not by a Docker network rule: Chromium's background traffic
   goes to a dead proxy, the parent refuses and logs anything but the loopback and the proxy host. Stronger: a
   Docker network that only reaches `192.0.2.1:8788` (a rule on the PC). Recommendation: as is for run 1;
   `connects.jsonl` shows whether anything tried.

## Licence

browser-use is MIT-licensed; `harness.yaml`'s texts and the ports in `tools.py`, `side.py` and `pai.py` copy its
text and code (and Pydantic AI's, MIT, Copyright (c) Pydantic Services Inc.):

```
MIT License

Copyright (c) 2024 Gregor Zunic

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
