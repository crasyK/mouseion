# Trae Agent main e839e559

> **Licence and attribution.** This entry is derived from Trae Agent (ByteDance) e839e55 (MIT; Copyright 2025 ByteDance Ltd. and/or its affiliates). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

**Source:** [bytedance/trae-agent](https://github.com/bytedance/trae-agent), commit
`e839e559ac61bdd0e057c375dd1dee391fee797d` (main, 2026-02-05; package version `0.1.0`; **no tags, no releases**: this
is the branch head Harbor installs today), archive
`https://codeload.github.com/bytedance/trae-agent/tar.gz/e839e559ac61bdd0e057c375dd1dee391fee797d`, sha256
`4d5e918ca543d983fd07c5cdee5802de65fb37e05209151e47eac5de59a268a3`. Dependencies: the repo's own `uv.lock` as
constraints (110 packages; openai 1.86.0, httpx 0.28.1, pydantic 2.11.5; the user's decision, overnight item 34).
MIT, "Copyright 2025 ByteDance Ltd. and/or its affiliates": the prompt, task template, nudge, tool and error texts in
`harness.yaml`, `wire.py`, `tools.py` and the ported logic keep that notice (full text in
`../../../research/trae-agent-versions/README.md`). Research: `../../../research/trae-agent-versions/`.

**Scope:** what Harbor 0.27.0's `trae-agent` adapter runs for `openai/kit.glm-5.3-flash`: `trae-cli run
--config-file /logs/agent/trae_config.yaml --working-dir . … --console-type simple '<task>'` with Trae's `openai`
provider, i.e. **the Responses API, not streamed** (the user's decision 14), through Mouseion's proxy, which
translates Responses ↔ KIT's Chat Completions. Harbor's config: the four tools `bash`, `str_replace_based_edit_tool`,
`sequentialthinking`, `task_done`; temperature 0.7, top_p 0.95, 16,384 output tokens, 10 retries, parallel calls, 200
steps, Lakeview off; **no effort** (Trae has no setting; as fx, decision 11). Not in scope: the Chat Completions route
(`openrouter/…`, with Python's default `json.dumps` argument text), Lakeview, MCP, Docker mode, the CKG and JSON-edit
tools, `must_patch`.

**Runner:** Python (plan §5 round 8). **Fausth:** engine 0.7.2's Python package (`../fausth/engines/py`, editable in
Mouseion's venv), file version `harness/0.7.2`.

| File | What |
|---|---|
| `harness.yaml` | the rebuild: Trae's prompt, the four tools (Responses schemas as sent: `strict`, every member required, optional ones nullable; notes on each tool's answers as comments), Trae's error wording in `texts`, the task hook (`user_prompt` `replace` with `${CWD}`), the reply hook (nudge, `task_done`, unparseable arguments, name normalisation), `max_steps` 200 (written by `checks/build_yaml.py`; the file of record) |
| `wire.py` | the Responses body as the OpenAI SDK 1.86.0 and httpx write it from the engine's request and Trae's kept items (`body`), and Trae's reading of the Response (`parse_response`, `to_fausth`) |
| `tools.py` | Trae's result join (`result_text`); the tools themselves are stubs that refuse |
| `run.py` | the bare runner: `replay` checks a recording, `live` runs a task (never run) |
| `checks/` | `static_check.sh` (the check below), `capture.py` (Trae's own `trae-cli` in a jail → a test recorder → `kit_stub.py`), `scenarios/` (5), `build_yaml.py`, `tamper.py`, `kit_stub.py` |

```bash
cd mouseion
.venv/bin/python harnesses/trae-agent/e839e55/run.py replay recordings/<id>.jsonl [--report FILE] [--log FILE]
.venv/bin/python harnesses/trae-agent/e839e55/run.py live --task "..." --base-url <url> --model <id> --no-tools   # never run
# the static check: the archive of the commit, then an install into the scratch dir (needs PyPI unless a uv cache is
# given: UV_CACHE_DIR=… TRAE_UV_OFFLINE=1)
curl -fsSLo <scratch>/trae.tar.gz https://codeload.github.com/bytedance/trae-agent/tar.gz/e839e559ac61bdd0e057c375dd1dee391fee797d
harnesses/trae-agent/e839e55/checks/static_check.sh <scratch>/trae.tar.gz <scratch>
```

## Status (2026-11-30)

- **Static check: ALL OK** (`checks/static_check.sh`, ~45 s after the install), on Trae's own code, unpatched:
  - the archive by sha256; installed as the run's wrapper installs it (`uv tool install --python 3.12 -c
    constraints-uvlock.txt`, Python 3.12.13); the installed `trae_agent` package equals the archive's files byte for
    byte (50 files); the installed versions equal research's `freeze-uvlock.txt` (104 packages besides Trae);
  - `harness.yaml` equals what `build_yaml.py` makes from research's texts;
  - 5 scenarios, each `trae-cli run` with Harbor's command line and config in a network jail (loopback only, DNS
    refused; every jail log empty) → a test `proxy/recorder.py` (its Responses translation, not streamed) →
    `kit_stub.py` (KIT's stream shape); every recording replays **token-, byte- and wire-identical, 14 of 14
    requests**: `s1` reasoning, text and six parallel calls (schema-failing views, a valid bash call, a partial and a
    full `sequentialthinking`, a missing file, an unknown tool), a text-only reply (the nudge after the kept text),
    `task_done`; `s2` compact non-ASCII argument text, reordered keys, a float in `view_range`, an escaped surrogate
    pair, `Str_Replace_Based_Edit_Tool` and `sequential_thinking` (run under the declared names, sent back as the
    model spelled them), stderr as `Error:`, then unparseable arguments (the run ends); `s3` a reasoning-only reply
    (the nudge, nothing kept), empty argument text (`{}`, sent back as `""`), `[1]` (reaches the tool), `BASH`,
    `Task_Done` (runs: `Task done.`), then text + `task_done`; `s4` HTTP 500 (the SDK's retry, `x-stainless-retry-count:
    1`) then HTTP 400 (Trae's own retry after 3–30 s, retry count 0); `s5` `length` with text (nudge), then `length`
    with a cut call (unparseable: the run ends); every request's headers are the OpenAI SDK 1.86.0's in its order;
  - one byte changed in a recorded request (an earlier call's argument text): caught at that request and member;
    synthetic recordings: the last request abandoned (as far as recorded), a request failing 33 times (Trae's retries
    used up: complete), 32 times (as far as recorded), a request Trae never sends (reported, wire not identical).
- **Recording run:** `runs/2026-11-27-trae-agent-rec1/` prepared (wrapper checked against Harbor 0.27.0 in a scratch
  venv: 9 of 9), not run.

## How it maps

- **The request.** `wire.body`: `{"input","model","max_output_tokens":16384,"temperature":0.7,"tools","top_p":0.95}`
  (the SDK 1.86.0's keyword order), compact JSON with raw UTF-8. `input`: the prompt as `{"role":"system",
  "content"}`, the task message as `{"role":"user","content"}`, then per reply its `function_call` items **as the
  Response gave them** (`arguments` as sent, `call_id`, `name` as the model spelled it, `type`, `status`, `id`) and
  after them its text as `{"content","role":"assistant","type":"message"}` when not empty; results as
  `{"type":"function_call_output","call_id","output"}`; the nudge as a user item. Tools as
  `{"name","description","parameters","strict":true,"type":"function"}`. No reasoning goes back (the reasoning item
  is logged).
- **The task message** (`user_prompt` `replace`): `[Project root path]:\n${CWD}\n\n[Problem statement]: We're
  currently solving the following issue within our repository. Here's the issue text:\n<task>\n`; `${CWD}` is
  `--working-dir .` made absolute (`/app` under Harbor), filled when the hook fires (0.7.2). The prompt has no host
  values.
- **The reply hook** (`post_response`, Trae's order): any call whose text Python's `json.loads` rejects → `end` (the
  client parses every call before the step goes on; the step raises and the run ends); no calls → `retry` with the
  nudge (`wrap: false`), the reply kept iff it has text; a call named exactly `task_done` → `end` (before any call
  runs); names that normalise to a declared tool but are spelled otherwise → `modify` with all calls under the
  declared names; else `allow`.
- **Tool results** come from the recording (the next request's `function_call_output`); calls that fail the strict
  schema (KIT's model leaves optional members out) reach their binding too (`check_arguments: none`, 0.7.3).
- **Retries** (host; each re-sent or abandoned request is an `attempt` log entry since 0.7.3): a failed answer is sent again unchanged, by the SDK twice for a connection error,
  408, 409, 429 or 5xx, inside Trae's `retry_with` (1 + 10 attempts, 3–30 s apart, any exception: a 400 too); when
  they are used up the step fails (`infra_failure`, as Trae's run ends).

## Gaps

| # | Where Trae and Fausth part | Where it stays | Covered? |
|---|---|---|---|
| 1 | The task inside a template with the working directory | `user_prompt` `replace`, `${CWD}` in the hook's `with` | yes (0.7.2) |
| 2 | The nudge after a reply without calls: a plain user message after the reply's text (if any) | `post_response` `retry` (`text`, `wrap: false`, `keep_reply` iff text) | yes (0.7.0) |
| 3 | **No schema check**: strict schemas are sent, but arguments reach the tool as parsed; missing members fail inside the tool (`No command provided for the bash tool`) or not at all | `check_arguments: none` (0.7.3; before: host `reasons` = the recorded text, `invalid_arguments: "{reasons}"`, the log marking these calls `ok: false`) | yes (SPEC-DIFF T1) |
| 4 | **Tool names normalised** (lower-case, `_` removed) before lookup; the history keeps the model's spelling | `post_response` `modify` renames for running; `wire.py` writes the model's name from the kept item | tokens yes, through the wire (SPEC-DIFF T2) |
| 5 | **Responses history items with provider fields**: each `function_call` keeps the Response's `id` and `status`; the text item goes after the calls (even when the model wrote it first); only the last `message` item's text counts; reasoning items are dropped | `wire.py` (`Notes`: each reply's items) | tokens yes, through the wire (SPEC-DIFF T3) |
| 6 | **Argument texts the engine can't carry**: an empty text is read as `{}` and goes back as `""`; a valid non-object text (`[1]`) reaches the tool, which fails; Python also reads `NaN`/`Infinity` | the wire writes the item's own text; non-object (and non-finite) calls are `malformed` with the tool's recorded text as `parse_error` (`malformed_arguments: "{parse_error}"`) | tokens yes; NaN untested (SPEC-DIFF T4) |
| 7 | `task_done` (exactly that name) in a reply ends the run before any call runs; `Task_Done` runs the tool (`Task done.`) | `post_response` `end` | yes (0.7.0) |
| 8 | Unparseable arguments end the run (the error only in Trae's trajectory) | `post_response` `end` | yes (0.7.0) |
| 9 | **Retries the engine never sees**: up to 33 identical requests per step (SDK 2 × Trae 10 + 1), 3–30 s apart, a 400 included | host (`Session.exchange`), replay follows the recorded stream | tokens yes (SPEC-DIFF T5) |
| 10 | Unknown tool: `Error: Tool '<name>' not found. Available tools: [<repr of the list>]` | `texts.unknown_tool` with the config's list written out | yes |
| 11 | Results joined as `result` + `\nError: <error>`, stripped; stderr counts as an error; no exit code | tool-side text (from the recording; `tools.result_text` for live) | n/a (tool behaviour) |
| 12 | Parallel calls run concurrently in one bash session: at the session's start they race (`s3`: `Error running bash command: Session has not started.`) | tool-side text from the recording | n/a (as shipped) |
| 13 | Body key order and headers depend on the OpenAI SDK version (1.x, 2.x, 3.x differ) | pinned 1.86.0 (wrapper constraints); `wire.TOP_KEYS` | yes (pinned) |
| 14 | `max_steps` 200: a step is one request, retries not counted | `limits.max_steps: 200` | yes |

Not modelled (off under Harbor's config): Lakeview's two side calls per step, MCP tools, Docker mode's user message,
`must_patch`'s "Your Patch is empty" message.

## For the user

1. **uv's Python patch release is not pinned** (`--python 3.12` as Harbor ships it; 3.12.13 in the static check).
   Only `X-Stainless-Runtime-Version` depends on it, never the body. Options: (a) leave it and record it in
   `install.txt` (done); (b) `--python 3.12.13`. Recommendation: (a).
2. **Parallel bash calls race at the session's start** (gap 12): a reply whose first bash call is not the first to
   start may get `Session has not started.` That is Trae as shipped; the replay takes the text from the recording.
   Nothing to decide; noted because it will show in the recordings.
3. The **Chat Completions route** (`openrouter/…`) is not built (decision 14); its argument-text form (Python's default
   `json.dumps`) stays a proposal in `docs/gaps.md` (OH2's row).

## On the runner library and 0.7.3 (2026-12-03)

The user's decision 20 (`lib/README.md`). `run.py` takes recordings, the per-request comparison (`compare.Tally`), the
verdict lines and report, harness loading and hook decisions from `lib/py/mouseion_lib/`; Trae's retry loop (the
SDK's 2 retries inside `retry_with`'s 1 + 10, an unreadable answer as a 400) stays its own, since `replay.Stream`
has no budget. The file says `check_arguments: none` (Fausth 0.7.3, SPEC-DIFF T1), so the host's `reasons()` and
`invalid_arguments: "{reasons}"` go; every request sent again or abandoned reaches the log as an `attempt` entry (the
synthetic recording with 33 failures: 33 attempts). The static check's "identical only as JSON" grep follows the
library's wording (`identical JSON (bytes differ`). Runner 705 → 612 lines (`run.py`, `wire.py`, `tools.py`). Static
check ALL OK; verify 11 of 11 (byte counts unchanged).

## Library phase 2 and Fausth 0.7.4 (2026-12-04)

The user's decision 24. `run.py` now takes the command line (`cli.main`, `cli.task`), the host's fixed part
(`host.Host`: the task once, no interrupts, the host values), the replay's end (`replay.finish`: token and wire
lines, log, report) and the live post (`live.post` with the OpenAI SDK's policy as data, `live.Retry`) from
`lib/py/mouseion_lib/`; `retry_with`'s outer loop around it stays Trae's own. No 0.7.4 form applies: Trae has no
compaction, reminder, repeat guard or end rule beyond its reply check, whose `task_done` and unparseable-arguments
ends read the reply Trae parsed (a `when` can't see a call's name before Fausth's own name matching).
