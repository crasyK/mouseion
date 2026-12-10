# OpenHands Software Agent SDK 1.64.1

> **Licence and attribution.** This entry is derived from OpenHands software-agent-sdk 1.64.1 (MIT; Copyright (c) 2026 OpenHands contributors). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

**Source:** PyPI `openhands-sdk` and `openhands-tools` 1.64.1 (wheels sha256
`ab4c18cb62ea7de8845ade2149bf2c1caeeba68458c98996bb300bc7d9182e5b` and
`1d7f707cc737eead284a021e51572e2cc9453576af6d8427a1e36f45daade96a`; tag `v1.64.1` of
[OpenHands/software-agent-sdk](https://github.com/OpenHands/software-agent-sdk), commit
`5f1430ebbec30747efe0d0e5e041fb7be36d782e`), run by Harbor 0.27.0's runner script `openhands_sdk_runner.py` (in the
`harbor-0.27.0` wheel, sha256 `79c4eea0…3a00`; the script `4315691…5dea`). MIT, "Copyright (c) 2026 OpenHands
contributors": the prompt, the date block, the tool texts and schemas in `harness.yaml` and the ported logic in
`tools.py`, `wire.py` and `run.py` keep that notice (full text in `harness.yaml` and
`../../../research/openhands-versions/README.md`). Research: `../../../research/openhands-versions/`.

**Scope (the user's decision, overnight item 18):** what Harbor's `openhands-sdk` adapter runs, not OpenHands's own
default agent: `Agent(llm, [terminal, file_editor, task_tracker], AgentContext(skills))` (+ `finish`), **no condenser,
no AGENTS.md**, a local `Conversation` in the task folder; model `openai/kit.glm-5.3-flash` over Chat Completions
(`api_mode: chat`), unstreamed; effort `high` through `capability_overrides.supports_reasoning_effort` (without it
the SDK drops the effort for an unknown model); dependencies frozen at 2026-11-26 (litellm 1.108.18, openai 2.54.0).
Not in scope: MCP, browser tools, images, the agent server, Agent Canvas, the condenser.

**Runner:** Python (the queue's language). **Fausth:** 0.7.2's Python engine (`../fausth/engines/py`, editable in
Mouseion's venv), file version `harness/0.7.2`.

| File | What |
|---|---|
| `harness.yaml` | the rebuild: the static prompt, the date block as a `system` context message (`${DATETIME}`), the four tools as sent (`${CWD}` in file_editor's description), the SDK's error wording in `texts`, the hooks for names, arguments, `finish`, the corrective nudge and the stuck detector, 500 steps (written by `checks/build_yaml.py`; the file of record) |
| `tools.py` | the SDK's tool-call pipeline (parse, sanitise, aliases and rewrites, repair, pydantic-worded validation: `outcome()`), its stuck detector (`StuckDetector`), stub tools that refuse |
| `wire.py` | the request body from the engine's request (`main_body`: the two-part system message, content parts, the SDK's event order and message grouping, the host's per-call record) and the reply as LiteLLM and the SDK read it (`parse_reply`, `to_fausth`) |
| `run.py` | the bare runner: `replay` checks a recording, `live` runs a task (never run); `Rules` binds the hooks |
| `checks/` | `static_check.sh` (the check below), `capture.py` (Harbor's runner on the published wheels, in netjail → test recorder → `kit_stub.py`), `kit_stub.py` (unstreamed answers in KIT's shape), `scenarios/` (11), `port_check.py` (tools.py against the SDK's own `_get_action_event`), `build_yaml.py`, `tamper.py` |

```bash
cd mouseion
.venv/bin/python harnesses/openhands-sdk/1.64.1/run.py replay recordings/<id>.jsonl [--report FILE] [--log FILE] [--grep rg|grep|python]
.venv/bin/python harnesses/openhands-sdk/1.64.1/run.py live --task "..." --base-url <url> --model openai/<id> --effort high --no-tools   # never run
# the static check: the three wheels in one folder (pip download --no-deps openhands-sdk==1.64.1 openhands-tools==1.64.1 harbor==0.27.0),
# needs uv and gcc; downloads the SDK's dependencies into <scratch>/venv-oh the first time
harnesses/openhands-sdk/1.64.1/checks/static_check.sh <wheel dir> <scratch>
```

## Status (2026-11-30)

- **Static check: ALL OK** (`checks/static_check.sh`, ~2 min), on the unpatched published packages:
  - the three wheels sha256-pinned; the venv's resolution is the frozen one (litellm 1.108.18, openai 2.54.0,
    httpx 0.28.1, pydantic 2.14.4, fastapi 0.165.0); all 464 installed files of the two packages equal the wheels'
    RECORD hashes; Harbor's runner script extracted from its wheel, sha256 as researched;
  - `harness.yaml` equals what `build_yaml.py` makes from the research texts;
  - **port check:** `tools.outcome()` against the SDK's own `Agent._get_action_event` on 51 calls (aliases, XML-tailed
    names, `git`/`reset` prefixes, `grep` and bare `ls`/`pwd` rewrites, `Cannot infer` errors, JSON in strings,
    chunked strings, trailing garbage, control characters, unparseable text, non-object JSON, lax coercions,
    `extra_forbidden`, literal and type errors incl. task items, `security_risk` typos and `null`s): the shown name,
    argument text, error text and tool-message name agree byte for byte; the four action models' fields equal
    `tools.FIELDS`;
  - 11 scenarios, each Harbor's runner script with the published SDK under `python -I` in a network jail (loopback
    only, DNS refused: the only refusals are LiteLLM's cost-map lookups of raw.githubusercontent.com) → a test
    `proxy/recorder.py` → `kit_stub.py`; every recording replays **token-identical, byte-identical and
    wire-identical, 75 of 75 requests**: `s01` text with calls, parallel calls, the `bash` alias, unparseable JSON
    (the marker object), a missing field, create, 40,000 lines of output, `str_replace_editor` (inferred `command`),
    `finish`; `s02` key order and `ü`, a list as a string, an unknown tool, a reasoning-only reply (the nudge),
    string booleans and numbers (pydantic accepts them; the wire's stand-in, gap 2), a blank text, an extra key and
    a `null` with a typo'd risk key, bare `ls` and `git status` rewritten, a tab in a command, `[]` arguments and
    `str_replace_editor {}` (Cannot infer: the requested name shown, gap 4), a reply with text ending the run;
    `s03` HTTP 500 twice re-sent identically; `s04` no effort (as shipped, no `reasoning_effort`); `s05` file-editor
    errors (two text parts), a failing command, a reply valid/invalid/valid (the split assistant message and the
    reordered results, gap 5), calls after `finish`; `s06`, `s11` the action-error nudge and STUCK (one call, and three
    parallel calls per reply); `s07` three empty replies (monologue STUCK); `s08` four identical calls (action-
    observation STUCK after the last call ran); `s09` validation nudges with a reasoning-only reply between; `s10` the
    alternating pattern; every request's headers are the SDK's (`user-agent: OpenAI/Python 2.54.0`, `x-title:
    OpenHands`, `x-litellm-session-id` = `prompt_cache_key`), unstreamed, on `/v1/chat/completions`;
  - one byte changed inside an earlier call's argument text: caught at that request by both verdicts; synthetic
    recordings: an abandoned call re-sent (identical), an HTTP 400 that ends the SDK's run (identical, complete), an
    extra request (reported as not replayed).
- **Run files:** `runs/2026-11-27-openhands-sdk-rec1/` (wrapper, record script, README); the wrapper builds the
  intended install and run commands with Harbor 0.27.0 (`check_wrapper.py`). Not run.
- **Live:** never run (the rules). Its pydantic wording is `tools.validate()`, checked by the port check.

## How it maps to Fausth 0.7.2

- **System message:** `prompt` is the static part (15,851 characters, no host values). The dynamic part
  (`<CURRENT_DATETIME>` with `${DATETIME}`, the container's local time to the minute) is a `session_start`
  `core_context` with `message: {role: system, group: dynamic}`; the wire writes the prompt and that context message
  as the two text parts of one `system` message (gap 1).
- **The task** is the one user message (no hook). **Tools** in the SDK's order, schemas as sent; `${CWD}` in
  file_editor's description (§2.1 standard name).
- **Calls:** `post_response` hook `oh-calls` gives each call the name the SDK runs it under (aliases and rewrites,
  `modify` `calls`); `pre_check` hook `oh-args` (every tool) gives a valid call its repaired arguments and the text
  Python's `json.dumps` gives them (`shown: modified`, `args_text`), and makes the engine's check fail for a call the
  SDK rejects (`args: []`, `shown: model`), so the host's text (`reasons`: the SDK's error text) is its result and
  later requests show the model's own text (`argument_text: as_sent`). Text that isn't JSON: the marker object as
  `args_text` (gaps 2–4).
- **Run end:** `finish` → `post_tool` `end` (`harness_end`); a reply with text → the `stop` hook allows, the turn
  ends, the host has no further message → `stop`; a reply with neither calls nor text → `stop` `continue` with the
  nudge, `wrap: false`; the stuck detector's nudge → `pre_request` `add_context`, `wrap: false`; its STUCK verdict →
  the host ends the run before the request (`host_end`, gap 6); an HTTP error the SDK doesn't retry → `host_end`;
  500 steps → `limit`.

## Gaps

| # | Where Fausth and the SDK part | Where it stays | Covered |
|---|---|---|---|
| 1 | **The system message is the prompt and a context message as two parts of one message.** Fausth 0.7.2 renders context messages as messages of their own after the prompt. | wire: the leading `system` context messages become the system message's later parts | yes (wire rule; SPEC-DIFF OH1) |
| 2 | **Argument text: Python's default `json.dumps` of the repaired arguments** (`", "`, `": "`, `\uXXXX` escapes, the model's member order, a repaired call's new members first), not one of Fausth's three forms. | `pre_check` `modify` with `args_text` for every valid call (no stand-in); a value pydantic coerces (`"5"` for a number, `"false"` for a boolean, an unlisted risk level) can't be `args` and `args_text` at once: the call runs with conforming arguments and the wire sends the SDK's text (a counted stand-in, CL3's row) | yes (hook; wire stand-in for coerced values; SPEC-DIFF OH2) |
| 3 | **The SDK's validation is pydantic's, not the JSON schema** (lax coercion, `extra="forbid"`, defaults), and a failed call keeps the model's text or, if that isn't strict JSON, a marker object. | `pre_check` `modify` to `[]` (`shown: model`) fails the engine's check where the SDK's failed; `invalid_arguments: "{reasons}"` with the host's text; the marker as `args_text` when it fails the schema, else (task_tracker, whose schema requires nothing) the wire's stand-in | yes (hook; a stand-in for task_tracker's marker; SPEC-DIFF OH3) |
| 4 | **Tool-name aliases and rewrites.** A call that then fails shows the model's name, and its tool message names the requested (or, for `Cannot infer`, the alias target's) tool; a call with an undeclared name and unparseable JSON gets the validation text, not the unknown-tool text. | `post_response` `modify` renames; the wire sends the requested name and the SDK's error text where they differ (counted stand-ins) | yes (hook + wire stand-ins; SPEC-DIFF OH4; gaps.md "Tool-name aliases") |
| 5 | **A reply's events in the SDK's order:** a failed call's error is written when the call is read, the results of the calls that run after all calls are read, and consecutive action events form one assistant message, so a reply valid/invalid/valid becomes `assistant[a, b]`, `tool b`, `assistant[c]`, `tool a`, `tool c`. Consecutive user messages (the corrective nudge and a stuck nudge) are one message of two parts. | wire (from the host's per-call outcome) | yes (wire rule; SPEC-DIFF OH5; gaps.md "Results in an order other than the calls'") |
| 6 | **The stuck detector:** STUCK ends the conversation before the next request (also after three empty replies in a row); observation equality is the SDK's model equality (metadata included), approximated by the result text. | `pre_request` hook for the nudge; the host raises `host_end` for STUCK; a replay whose recording ends after a call ran (no result sent) takes it to repeat an identical earlier call's and ends complete only if STUCK follows | yes in all six checked patterns (SPEC-DIFF OH6; F5's `end` on `pre_request`) |
| 7 | **Tool results:** a failed observation is two text parts (`[An error occurred during execution.]\n` + the message), blank parts dropped, tool texts over 50,000 characters middle-cut at serialisation; terminal output from the subprocess or tmux backend. | replay: the recording's parts; live: stub tools (one part) | replay yes; live: stubs |
| 8 | **Per-run values in the body:** `prompt_cache_key` (the conversation's uuid4, also the `x-litellm-session-id` header), `max_completion_tokens: 16384`, the model name without `openai/`. | host (`WireConfig`, from the recording) | yes (custom) |
| 9 | **Endpoint errors:** 429/5xx/connection errors re-sent identically (5 retries, 8–64 s); other HTTP errors and a context-window error end the run (no condenser under Harbor). | host | yes (gaps.md "Attempts that never reach the engine", Aider A5) |
| 10 | **Provider call ids** kept as sent, also duplicates or empty ones, which Fausth renames (§7). | wire sends the provider's ids | yes (custom) |
| 11 | **LiteLLM's reply reading:** reasoning from `reasoning_content`, else `reasoning`, else a leading `<think>` block cut out of the text (which then decides "text or not"); non-function calls dropped. | `wire.parse_reply` | ported; KIT's `reasoning_content` path checked |
| 12 | Not rebuilt: images (the vision path), MCP tools, the condenser (not under Harbor), the content-filter and `FunctionCallValidationError` nudges (texts in research `request-assembly.md` §5), `ends_turn` tools, a run across midnight (the date block is fixed at start, as the SDK's). | — | no (a recording with one shows NOT IDENTICAL there) |

## For the user

1. **The argument text is a fourth form** (review 4, with Crush's, Trae's and Code Puppy's, overnight item 37):
   Python's default `json.dumps` of the arguments after the SDK's repairs, for calls that pass; the model's own text
   (`as_sent`) for calls that fail. Options: (a) a fourth closed form `python_dumps` plus a `shown: raw` for failed
   calls (SPEC-DIFF OH2; recommended if Crush and Trae confirm the same bytes: then three harnesses share the form);
   (b) keep the `pre_check` `args_text` stand-in (works today, no stand-in in the wire except pydantic's coerced
   values). Nothing blocks the run.
2. **Three empty replies in a row end the run** (the stuck detector's monologue rule, as shipped): GLM's
   reasoning-only replies each get the nudge, and the third in a row is STUCK. Recorded as the SDK does it; worth
   knowing when reading rewards.
3. **`max_completion_tokens: 16384`** as shipped (decision 11): long GLM reasoning can hit it; a cut reply is taken
   as it came (no recovery in the SDK).
4. **tmux:** Harbor installs none; a Terminal-Bench image that has tmux gets the tmux backend (other output bytes).
   `install.txt` records it; the replay takes results from the recording either way.

## On the runner library and 0.7.3 (2026-12-03)

The user's decision 20 (`lib/README.md`). `run.py` takes recordings, the per-request comparison (`compare.Tally`), the
verdict lines and report, harness loading and hook decisions from `lib/py/mouseion_lib/`; the SDK's re-send rule
(429/5xx and no answer again, other statuses end its run) and the session-header check stay its own. Each request
the SDK sent again is an `attempt` entry. The file's 0.7.3 forms came with the 0.7.3 pilot (`check_arguments: none`
with the `oh-reject` hook's `reject`, `aliases`, `join`, `end` on `pre_request` for the stuck detector). Not moved:
OH2's `python_dumps`: the SDK shows a rejected call's text as the model sent it, which `python_dumps` would rewrite,
so the `oh-args` hook keeps writing each valid call's text (`args_text`). The static check's "identical only as
JSON" grep follows the library's wording. Runner 1,475 → 1,385 lines (`run.py`, `wire.py`, `tools.py`). Static
check ALL OK; verify 11 of 11.

## Library phase 2 and Fausth 0.7.4 (2026-12-04)

The user's decision 24. `run.py` now takes the command line (`cli.main`, `cli.task`, `cli.model_id`), the host's
fixed part (`host.Host`), the replay's end (`replay.finish`) and the live post (`live.post`, LiteLLM's 5 retries on
429/5xx and no answer, 8 × 2^n s clamped to [8, 64], as a `live.Retry`) from `lib/py/mouseion_lib/`.

0.7.4: `finish` ending the conversation is `core_end` on its `post_tool` hook (the binding `oh_finish` went). The
stuck detector stays `StuckDetector` behind `oh_stuck` (nudge) and `oh_stuck_end` (`end`): it fits a `when` only in
part. Its action-observation rule (four identical actions with identical observations) is close to `{streak: calls,
same: result, min: 4}`, but the SDK's action equality also compares the reply's thought (the text on a reply's first
call), its error rule (three) compares pydantic's error types and locations for invalid calls, it counts actions of
one reply once, it looks only at events since the last user message within a window that widens with parallel calls,
and its monologue rule (three agent messages in a row) and alternating rules (six) count replies without calls and
pairs of patterns, which no count or streak says. Moving one rule while the others stay would split one detector over
the file and the host, with the order of its verdicts (nudge before STUCK) across both, so all of it stays.
