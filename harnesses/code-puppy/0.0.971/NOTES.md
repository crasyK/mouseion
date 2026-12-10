# Code Puppy 0.0.971

> **Licence and attribution.** This entry is derived from Code Puppy (with code-puppy-plugins) 0.0.971 (MIT; Copyright (c) 2025 Mike Pfaffenberger). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`, `UPSTREAM-LICENSE-plugins`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

**Status (2026-12-01):** the smoke recording `fix-git__ESYh9NF` (reward 1, 16 requests, 6 abandoned and re-sent)
replays TOKEN- and WIRE-IDENTICAL after the emoji_filter correction (gap 5); static check **ALL OK** (13 scenarios of
Code Puppy's own program replay token-, byte- and wire-identical, 67 requests incl. 8 sub-agents, 4 compactions, a 500/429/400 sequence, the
retry budget; harness files equal their build; port check 82 calls + 20,013 floats; tampering caught). Recording run in
`runs/2026-11-27-code-puppy-rec1/` (smoke done; the 10 tasks not yet).

**Source:** [mpfaffenberger/code_puppy](https://github.com/mpfaffenberger/code_puppy), tag `v0.0.971`, commit
`887194dc8809ed2ef9c90578f8b87b99dbade0f4`; PyPI wheel `code_puppy-0.0.971-py3-none-any.whl`, sha256
`3d4f05debd0e28e5f2d2e548a5be417243a24d3036ab9ead2dcdd0d9f0e3b88a`; plugins `code_puppy_core_plugins-0.0.110`
(sha256 `943eeb7b5bcb70047e294158a42ccc5554977c065434167829150ecf3f9be196`). The request path: pydantic-ai 2.64.0
(`OpenAIChatModel`) through the OpenAI Python SDK 3.60.0 on httpx2 2.16.2, Python 3.13.14; no LiteLLM. MIT
(Copyright (c) 2025 Mike Pfaffenberger; plugins: same author; pydantic-ai and pydantic-ai-harness: Copyright (c)
Pydantic Services Inc.): the texts in the harness files and the logic ported into `wire.py`, `tools.py`,
`compaction.py`, `prompt_values.py` and `run.py` keep that notice. Research: `../../../research/code-puppy-versions/`.

**Scope:** what Harbor 0.27.0 runs with Mouseion's wrapper: `code-puppy --yolo true --disable-ask-user-question
--usage-file … --model openai/kit.glm-5.3-flash --prompt <task>` with Harbor's `extra_models.json` (`custom_openai`)
and `puppy.cfg` plus `…_glm_reasoning_effort = high`, one task, Terminal-Bench, Chat Completions. The user's
decisions (overnight doc items 35–36, plan-automation §4 decisions 10–17): frozen at the 2026-11-26 resolution
(every capture used it); effort via `glm_reasoning_effort = high`; the task flattening kept and flagged; window and
output cap as shipped.

**Fausth:** engine 0.7.2's Python package (`../fausth/engines/py`, editable in Mouseion's venv); the files declare
`spec: harness/0.7.2`.

| File | What |
|---|---|
| `harness.yaml` | the main agent: the 3.9 KB system prompt (`${PUPPY_RULES}` for AGENTS.md, `${AGENT_ID6}`), its 17 tools in Code Puppy's order, pydantic-ai's engine texts, the hooks `task` (user_prompt), `compaction` (pre_request), `reply` (post_response), `args` (pre_check); written by `checks/build_yaml.py` from Code Puppy's own requests plus `checks/hooks.yaml` |
| `agents/*.yaml` | the eight agents `invoke_agent` runs (`code-puppy`, `agent-creator`, `helios`, `model-judge`, `planning-agent`, `qa-kitten`, `web-retriever`, `obsidian-agent`): each one's prompt (`${AGENT_ID6}`, `${SUBAGENT_DEPTH}`, `${SUBAGENT_CHAIN}`, agent-creator also `${HOME}`) and tools (5 to 53), the same hooks |
| `wire.py` | pydantic-ai's body and message mapping (reasoning under its field, the empty back-fill, the no-output feedback as a system message, the reply's text and thinking parts as pydantic-ai keeps them after emoji_filter), the SSE reading, the summary request |
| `tools.py` | Code Puppy's tool-call pipeline (json_repair stand-in, envelope and placeholder clean-up, pydantic's lax validation, emoji_filter, the write-back, `pydantic_core.to_json`), the error texts, the transcript's `str()` of results, live mode's refusing stubs |
| `compaction.py` | SummarizingCompaction: the transcript of dropped messages, the summary prompt (anchored previous summary), the compacted context; live mode's approximate trigger |
| `prompt_values.py` | the host values, read back from a recorded prompt or computed (AGENTS.md as load_puppy_rules reads it) |
| `run.py` | the bare runner: `replay` checks a recording, `live` runs a task (never run) |
| `checks/` | `static_check.sh`, `capture.py`, `kit_stub.py`, `scenarios/` (13), `build_yaml.py`, `hooks.yaml`, `port_check.py`, `tamper.py` |

```bash
cd mouseion
.venv/bin/python harnesses/code-puppy/0.0.971/run.py replay recordings/<id>.jsonl [--report FILE] [--log FILE]
.venv/bin/python harnesses/code-puppy/0.0.971/run.py live --task "..." --base-url <url> --model openai/<id> --no-tools
# the static check (needs uv, gcc, network once for the pinned dependencies; a fresh scratch dir builds the venv):
harnesses/code-puppy/0.0.971/checks/static_check.sh <dir with the two wheels> <scratch dir>
```

## How it maps

- **Prompt:** one system message, static per run. `${PUPPY_RULES}` = "\n" + the global and project AGENTS.md joined
  with a blank line (empty without any), right after the authored prompt; sub-agents get none. `${AGENT_ID6}` is a
  fresh uuid4's first 6 hex characters per agent instance.
- **Task:** `user_prompt` `replace` with Code Puppy's attachment parser's text (shlex tokens joined with single
  spaces; whitespace split when quotes don't balance). A replay gets the text Code Puppy sent, so the hook allows it.
- **Arguments:** `pre_check` `modify` (`shown: modified`, `args_text`) for every call of a declared tool; the shown
  schema checks nothing (`check_arguments: none`); a call pydantic refuses is answered by the `reject` hook with its
  error list (replay: the recorded text).
- **Replies:** `post_response`: no text and no calls → `retry` with the no-output text (`wrap: false`; the wire sends
  it as a system message), the fourth such reply → `end`; a call over its tool's retry budget → `end`.
- **Compaction:** `pre_request` binding: the summary request (host-built, compared byte for byte), then
  `replace_context` with `messages` `[{keep: 0}, {role: user, text: <conversation_summary>…}, {keep: …}]`.
- **Sub-agents:** `invoke_agent`'s binding launches `agents/<agent_name>.yaml` (a §13.1 launched run; the replay
  matches a sub-agent's requests by its agent id); its result comes from the recording.

## Gaps

| # | Where Code Puppy and Fausth part | Where it stays | Covered |
|---|---|---|---|
| 1 | Earlier calls' argument text: validated arguments (schema order, defaults, coercions, emoji stripped) for a call that ran, the parse for one that failed, `{"INVALID_JSON": …}` for a non-object; pydantic_core's number forms | `cp_args` (`pre_check` `args_text`, tools.py); unknown tools' number forms in the wire (SPEC-DIFF PU1) | yes (host; port check 82 calls) |
| 2 | json_repair on unparseable text (a repair that reads as an object runs and goes back validated) | not ported: a replay takes the repaired arguments from the recording; live mode only closes brackets and drops a trailing comma | replay yes (stand-in), live partly |
| 3 | pydantic's lax verdict and wording (`{"error":[{type, loc, msg, input}]}`); nested objects (replace_in_file's items) taken as any object although the sent schema closes them | `check_arguments: none` and `pre_check` `reject` with pydantic's error list (0.7.3; replay: the recorded text; live: ported messages, serde's JSON-error text approximated); a call pydantic accepts and the schema rejects runs as sent (before: host `reasons`, conforming arguments as a stand-in) | yes |
| 4 | The no-output feedback is a mid-conversation system message | `retry` `wrap: false` + the wire's role (SPEC-DIFF PU2) | yes (wire) |
| 5 | The reply's text as pydantic-ai keeps it: emoji_filter's `stream_event` callback (an `asyncio.create_task`) strips emoji only from the **first `content` chunk of each text part** (the PartStartEvent's TextPart is the kept object; later deltas are buffered as strings before the callback runs), so emoji in later chunks stay; text parts (split by reasoning or a tool call) joined by `\n\n`, thinking parts per field likewise. Until 2026-12-01 the rebuild stripped every emoji: the first real recording (fix-git, "changes! 🐶" in a later chunk) failed at request 2 | wire: `parse_stream` keeps the parts, `Notes.note_reply`/`history_text` (SPEC-DIFF PU3); compaction's transcript takes the parts in order | yes (wire; s03, s13 with emoji in first and later chunks, one write and paced) |
| 6 | Compaction: when (pydantic-ai-harness's token estimate at 85 % of 128,000) and how much it keeps (50,000-token tail) | a replay takes both from the recording; the summary request and the compacted context are rebuilt and compared; live mode estimates at 2.5 characters per token | replay yes (stand-in), live approximate |
| 7 | Sub-agents: chosen by name; a continued session (`session_id` from an earlier result); `background: true`; parallel calls interleave | binding in the host (SPEC-DIFF PU6); continued sessions and background runs not built | partly |
| 8 | The task flattened to one line (attachments: existing image/video paths become content parts) | `user_prompt` `replace` (live); attachments not built; an image tool's result (`load_image_for_analysis`: a ToolReturn whose content becomes a user message with the image after the request's tool messages, and a `user` element of its texts in a summary transcript) from the recording | yes; attachments no; an image tool's message replay only (live's tools refuse) |
| 9 | Reasoning sent back under the field it came in, empty back-fill on the current turn's tool calls | wire (SPEC-DIFF PU4) | yes (wire) |
| 10 | Retry budgets: 3 failing steps in a row per tool name; 3 no-output replies per run | `post_response` `end` (host counts) | yes |
| 11 | ModelRetry raised inside a tool also spends the budget | not built (results come from the recording; the budget may end a replay later than Code Puppy did) | no |
| 12 | The body: `stream`, `max_completion_tokens` 19,200, `stream_options`, `tool_choice`, then Zhipu's `thinking` and `reasoning_effort` (the model name holds `glm-5.3`) | wire | yes |
| 13 | The unknown-tool text quotes the name with Python's `repr` inside a JSON string | `texts.unknown_tool` (plain names); odd names not handled (SPEC-DIFF PU5) | plain names |
| 14 | HTTP retries: transport (`RetryingAsyncClient`: 429/502/503/504 and `ConnectError`/`ReadTimeout`/`PoolTimeout`, 5×, waits 1, 2, 4 … s, `x-stainless-retry-count` unchanged), SDK (408/409/429/5xx, connection, 2×, the header counts), run-level stream retries. fix-git's 6 abandoned requests are the transport's: no first byte within the 180 s read timeout (the proxy saw the disconnect at ~163.5 s), the same bytes again after 1 s (after 2 s for a second one in a row), header `0` | replay follows the recording (an abandoned request must be followed by the same bytes); live mode retries 3× without waits | replay yes |
| 15 | Tool-call ids outside `[a-zA-Z0-9_-]` rewritten with Python's salted `hash` at compaction | not built (KIT's `chatcmpl-tool-…` ids pass unchanged) | no |
| 16 | Results: spilled past 10,000 characters to a `read_tool_result` handle (a per-run UUIDv7), emoji notes as `[hook context]`, guard blocks | the world's (results come from the recording) | yes |

## Compaction proof (2026-12-09, `runs/2026-12-08-code-puppy-compact1/`)

Recorded with `context_length: 20000` and `protected_token_count = 4000` (trigger: the estimate past 17,000). The
runner takes `--window N` and `--protected-tokens N` (replay and live): they set every agent's compaction hook at load,
its `when` (`min` = ⌊0.85 × N⌋ + 1) and its `with`. The count is **read from the recording** (count source R, decision
26 (4); gap 6): the hook fires where the recording's next request is a summary request, and how much is kept comes
from the request after it. The summary requests and the compacted contexts are the copy's own. Found and fixed: an
image tool's result (`load_image_for_analysis`, in two trials) adds a user message with the image after the request's
tool messages, which also moves pydantic-ai's reasoning back-fill and adds a `user` element to a summary's transcript;
the replay now takes that message from the recording (gap 8).

| Recording | Compactions | Trigger (R) | Verdict |
|---|---|---|---|
| fix-git__AVF7uip | 0 | none | TOKEN-/WIRE-IDENTICAL 9/9 |
| cobol-modernization__dwsZXfA | 41 | read, 41/41 | TOKEN-/WIRE-IDENTICAL 162/162 |
| make-mips-interpreter__eJ8i435 | 47 | read, 47/47 | TOKEN-/WIRE-IDENTICAL 232/232 |
| path-tracing-reverse__whKpkhk | 75 | read, 75/75 | identical as far as recorded 215/215 |

## For the user

1. **Nothing blocks the recording run.** The wrapper pins uv 0.11.29, Python 3.13.14 and the 2026-11-26 resolution
   (your decision); the static check's venv equals it package for package.
2. **Task flattening** stays as shipped (your decision) and is flagged in the run README: every multi-line
   Terminal-Bench instruction reaches the model as one line, balanced quotes and backslashes removed.
3. **Live-mode compaction** is an approximation (gap 6). Replays are exact because they take the compaction points
   from the recording. Porting the estimator (context_accounting.py plus pydantic-ai-harness's token counting) would
   make live runs compact where Code Puppy does. Recommendation: only if a live run is ever wanted.
4. **Continued sub-agent sessions** (gap 7) aren't built. If a recording shows one, the report names it at that
   request. Recommendation: build it only if the recordings show it.

## On the runner library and 0.7.3 (2026-12-03)

The user's decision 20 (`lib/README.md`). `run.py` takes recordings, the per-request comparison (`compare.Tally`), the
verdict lines and report, harness loading and hook decisions from `lib/py/mouseion_lib/`; the per-agent request
streams and Code Puppy's re-send rule (SDK and transport retries; other statuses end its run) stay its own. 0.7.3
forms in the nine files (`build_yaml.py` and `checks/hooks.yaml` write them): `check_arguments: none` and a second
`pre_check` hook `reject` that answers a call pydantic refuses with its error list (gap 3), so the host's `reasons()`,
`invalid_arguments`, `conform()` and the two stand-ins (conforming arguments for a call pydantic took; failing
arguments for one it refused) go; each request Code Puppy sent again is an `attempt` entry. A call pydantic took and
the shown schema refuses now runs as sent; the report says how many (`… call(s) with arguments pydantic accepted and
the schema doesn't: run as sent`), and the static check's s03-shapes grep follows that line (it grepped the old
stand-in note). Already in the files: `role: system` (PU2). Not moved: PU5's `{tool:json}` (the name is
`repr`-quoted inside the JSON string, which `:json` doesn't write; the wire stands in for unusual names as before);
PU6's background sub-agents (a continued session is not rebuilt). Runner 1,642 → 1,542 lines (`run.py`, `wire.py`,
`tools.py`, `compaction.py`, `prompt_values.py`). Static check ALL OK; verify 11 of 11.

## Library phase 2 and Fausth 0.7.4 (2026-12-04)

The user's decision 24. `run.py` now takes the command line (`cli.main`, `cli.task`, `cli.model_id`), the host's
fixed part (`host.Host`, for every agent's run in replay and live), the log (`cli.write_log`) and the live post
(`live.post`, 3 tries on the SDK's statuses, as a `live.Retry`) from `lib/py/mouseion_lib/`.

0.7.4: the compaction's trigger is the hook's `when: {count: tokens, min: 108801}` (§5.5: past 85 % of the assumed
128,000-token window) in harness.yaml and every agent file (checks/hooks.yaml), and the host counts: live, Code
Puppy's estimate (characters / 2.5 of the system prompt, tools and messages); in replay, from the recording (§14),
past the trigger exactly when Code Puppy's next request is a summary request, as before. Partly: the cut stays the
binding's. Code Puppy's tail drops the message that would pass its budget and then walks *back* to the reply whose
results it would otherwise split, where `cut` walks forward to the next cut point; and in replay the kept count is
read from Code Puppy's next request.
