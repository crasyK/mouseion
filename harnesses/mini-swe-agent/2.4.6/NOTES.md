# mini-swe-agent 2.4.6

> **Licence and attribution.** This entry is derived from mini-swe-agent 2.4.6 (MIT; Copyright (c) 2025 Kilian A. Lieret and Carlos E. Jimenez). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE.md`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

**Source:** [SWE-agent/mini-swe-agent](https://github.com/SWE-agent/mini-swe-agent), tag `v2.4.6`, commit
`a83fcae82d2a08f0ee0c688f9d137b3566c097f8`; PyPI wheel sha256 `a35463c5…67cd54` (the identity: Harbor installs from
PyPI). With **litellm 1.111.0, openai 3.59.0, httpx 0.28.1** (uv's resolution of 2026-11-25 23:00 UTC, which the
recording wrapper freezes), Python 3.12. MIT, "Copyright (c) 2025 Kilian A. Lieret and Carlos E. Jimenez": the texts
in `harness.yaml` and the ported logic in `wire.py`, `tools.py` and `run.py` keep that notice (full text in
`../../../research/mini-swe-agent-versions/README.md`); `wire.resend` ports part of LiteLLM (MIT, Copyright (c) 2023
Berri AI). Research: `../../../research/mini-swe-agent-versions/`.

**Scope:** what Harbor 0.27.0 runs, `mini-swe-agent --yolo --exit-immediately --cost-limit 0 -c mini -c …` with
`--api-format openai_chat_completions` and `--ak reasoning_effort=high`: LiteLLM's `openai/` client, unstreamed,
`InteractiveAgent` in yolo mode, `LocalEnvironment`, mini.yaml. The board's version and the latest release.

**Fausth:** engine 0.7.0's Python package (branch `feat/v0.7`; 0.6.1 before) (`../fausth/engines/py`, editable in Mouseion's venv). The runner also needs
Jinja2 3.1.6 (mini's own template engine; added to the venv 2026-11-26): the harness file carries mini's Jinja
templates verbatim and the host renders them as mini does.

| File | What |
|---|---|
| `harness.yaml` | the rebuild: mini.yaml's system prompt, the `bash` tool with notes on LocalEnvironment and the observation template as comments, the instance and format-error templates in the `with` of the hooks where mini applies them, the submit hook, no limits (written by `checks/build_yaml.py` from mini.yaml; the file of record) |
| `wire.py` | the request body as LiteLLM 1.111.0 sends it; `resend`: a reply as LiteLLM keeps it and sends it back; mini's format check; CPython 3.12's JSON error texts |
| `tools.py` | the observation template, the timeout and submit rules; `run_command` is a stub that refuses |
| `run.py` | the bare runner: `replay` checks a recording, `live` runs a task (never run); the host's stand-ins for gaps 2–4 |
| `checks/` | `mini_side.py` (mini's own code offline: requests and a synthetic recording per scenario), `scenarios.py`, `build_yaml.py`, `first_check.py` (the static check) |

```bash
cd mouseion
.venv/bin/python harnesses/mini-swe-agent/2.4.6/run.py replay recordings/<id>.jsonl [--report FILE] [--log FILE]
.venv/bin/python harnesses/mini-swe-agent/2.4.6/run.py live --task "..." --base-url <url> --model openai/<id> [--effort high] --no-tools
# the static check (a venv with mini-swe-agent 2.4.6 and the frozen resolution; every connect() refused by strace):
python3 -I harnesses/mini-swe-agent/2.4.6/checks/scenarios.py <scen> [<board trajectory.json>]
for n in main retry format3 roundtrip board; do
  strace -f -qq -e trace=connect -e inject=connect:error=ENETUNREACH -o /dev/null \
    <mini venv>/bin/python -I harnesses/mini-swe-agent/2.4.6/checks/mini_side.py <scratch>/$n <scen>/$n.json <ref>/$n; done
.venv/bin/python harnesses/mini-swe-agent/2.4.6/checks/first_check.py <mini venv>/…/minisweagent/config/mini.yaml <ref> <scen>
```

## On Fausth 0.7 (2026-11-26)

Moved from the runner into the file (spec 0.7, the user's decision 10 of 2026-11-26):
- **The task template (gap 2, SPEC-DIFF M4):** the user_prompt hook `instance` answers `replace` with
  `instance_template` rendered (its binding, `instance_hook`, renders the hook's `with` with the message and uname);
  the host hands the engine the task itself. The `user` entry logs mini's message.
- **Format errors (gap 3, M1):** the post_response hook `format_error` (was a `stop` hook that only answered
  `allow`) answers `retry` with format_error_template rendered and `wrap: false`, so the engine drops the reply from
  later requests and sends the error as a user message of its own; the third in a row is `end`. The binding
  (`FormatCheck`) reads the reply as LiteLLM parsed it (the host's) and the template, limit and finish reason from the
  hook input. `wire.Notes.errors` and the adapter's insertion of error messages are gone. Every reply reaches the
  engine now (`to_fausth`: unreadable arguments as `malformed` with CPython's text, LiteLLM's `finish`).
- **Submit (gap 4, M2):** the post_tool hook `submitted` answers `end`; the run ends with `harness_end` (was
  `host_end`). In replay the submit command's output is not in the recording (it never goes back), so the host
  answers `echo`'s known output for exactly `echo COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT`, which the hook then sees.
- **Argument text (gap 5, M3):** `argument_text: as_sent`; the engine logs every call's text as the model sent it
  (all 374 calls of rec1 differ from the canonical form), and `wire.main_body` takes the assistant message's
  `arguments` from the engine's request, checked against LiteLLM's re-send (`WireMismatch` on "argument text").

Still host-side: LiteLLM's re-send of the reply object (gap 7: provider fields, `refusal`, …), no schema check
(gap 6, M5: `reasons`, review 2), the wire, retries, Jinja. Port check: `python3 tools/verify.py` in a copy of Mouseion on the 0.7 branch (`feat/v0.7`): 51 of 51 recordings as expected, every verdict unchanged; mini's five synthetic
recordings (made by mini's own code: format errors, the third in a row, the submit) also replay token-, byte- and
wire-identical, their logs showing `retry` (`wrap: false`) three times and a post_response `end`.

## Status (2026-11-26)

- **Static check: ALL OK** (`checks/first_check.py`):
  - harness.yaml's system prompt, instance and format-error templates and tools.py's observation template are
    mini.yaml's, string for string;
  - the first request rebuilt from the task and the machine equals mini's byte for byte (3,520 bytes for the main
    scenario; 4,455 for the board's trial, the size its meter logged);
  - `wire.resend` equals what mini + LiteLLM send back for 21 reply shapes (content null/empty, reasoning under
    `reasoning_content`, `reasoning`, both, or in `<think>`, KIT's `provider_specific_fields: {"reasoning": null}`,
    unknown keys, refusal, annotations, thinking blocks, `function_call`, tool-call extras, missing `type`, non-ASCII
    and U+2028 in content);
  - five recordings made by mini's own code replay **token-identical and byte-identical, wire-identical**: `main` (9
    requests: parallel calls, a timeout, output over 10,000 characters, a reply without a call, unparseable arguments,
    an unknown tool, reasoning under three names, a raw argument text with spaces and escapes, the submit), `retry` (6:
    500 ×4 and 429 re-sent identically), `format3` (4: three format errors, the run ends), `roundtrip` (22), `board`
    (8: the leaderboard's trial `regex-log__TtFeroy`, its answers and outputs fed back through mini; all 8 sizes equal
    the board's meter);
  - one byte changed in a recorded request: both verdicts fail at that request.
- **No real recording yet:** recording run 1 is prepared (`runs/2026-11-26-mini-swe-agent-rec1/`). The shape of KIT's
  unstreamed answers with reasoning is the main unknown (research README, "Not verified").

## How it maps to Fausth 0.6

- **Prompt:** mini's system message, one sentence. The real prompt is the first user message (gap 2).
- **Tools:** `bash` as mini declares it (description, schema, key order). Its behaviour (shell, environment, 30-s
  timeout, observation template, 10,000-character head/tail) is in comments at the declaration; `tools.py` renders
  the observation; replay takes the recorded tool messages.
- **Hooks:** `instance` (user_prompt, carries `instance_template`), `format_error` (stop, carries
  `format_error_template` and `max_consecutive: 3`), `submitted` (post_tool on bash, the submit line). The first two
  are where mini acts, but in 0.6 the host acts for them (gaps 2, 3) and their handlers answer `allow`; the third ends
  the run from the host (gap 4).
- **Call ids:** the provider's (§7); mini doesn't rewrite them.
- **Argument text:** the file says `model_order`; the wire sends the model's own text (gap 5).
- **Reasoning:** sent back for every earlier turn (`reasoning_replay: all` in 0.6's words), as `reasoning_content`,
  inside the reply LiteLLM re-sends (gap 7).
- **Engine texts:** never reach the wire (the host turns malformed and unknown calls into format errors first);
  `invalid_arguments: "{reasons}"` shows the tool's own answer for a non-string `command` (gap 6).
- **Limits:** none in mini under Harbor; the file sets 1,000,000.

## Gaps: where Fausth and mini-swe-agent part

| # | Gap | Where it stays | Status |
|---|---|---|---|
| 1 | **Tool order.** One tool. | — | none |
| 2 | **The user's message is a template.** mini renders `instance_template` (Jinja) with the task and the machine's uname (`<system_information>`), and that 2.8 KB message is its real prompt. Fausth sends the user's message as given; a `user_prompt` hook can deny or add context, not rewrite it. | host (`run.py` `instance_message`): the template rides in the `with` of the user_prompt hook `instance` (hashed with the file), the host renders it before the engine sees the message, the handler answers `allow` | covered for tokens; replay reads uname and the task from the recorded message, live from `platform.uname()` |
| 3 | **Format errors drop the reply.** A reply without a valid bash call (none, unparseable arguments, another tool, no `command`) is not kept; the model gets `format_error_template` as a plain user message (several in a row stay separate) and the request goes out again; none of the reply's calls run; the third in a row ends the run. Fausth keeps every reply, answers bad calls with tool results (`unknown_tool`, `malformed_arguments`, `invalid_arguments`), and a reply without calls goes to `stop` hooks, whose `continue` is wrapped and follows the kept reply. | host (`run.py` `ReplyCheck`, `wire.Notes.errors`): checked before the engine sees the reply; the adapter inserts the error messages where they were made | covered for tokens; the log has neither the dropped replies nor the errors (SPEC-DIFF M1) |
| 4 | **Submit ends the run from a tool's output.** A command whose output starts with `COMPLETE_TASK_AND_SUBMIT_FINAL_OUTPUT` (exit 0) ends the run; the reply's later calls don't run. No 0.6 decision ends a run. | host: the post_tool hook `submitted`'s handler ends the run (`host_end`, not `stop`) | covered; in replay the recording simply ends there (that output never goes back), so the replay ends where the recording does and names a submit command when it is one (SPEC-DIFF M2) |
| 5 | **Argument text as the model wrote it.** LiteLLM keeps the provider's `arguments` string and sends it back unchanged (spaces, key order, `\u` escapes). Fausth's two forms re-serialise. | host (`wire.resend`): the assistant message carries the raw text | covered for tokens; the log's `args_text` (`model_order`) differs from what was sent when the model's text isn't in that form (SPEC-DIFF M3) |
| 6 | **Arguments checked only for `command`.** A `command` of another type reaches the shell, which fails (`returncode -1`, an exception text). Fausth checks the schema first. | host (`run.py` `reasons`: the tool's answer, `invalid_arguments: "{reasons}"`) | covered for tokens; the log calls it a failed call (as Hermes D1) |
| 7 | **The history is the provider's reply, not a rendering.** LiteLLM re-sends each reply as it parsed it: `content` left out when null, a `<think>` block moved to `reasoning_content`, `reasoning` renamed, `provider_specific_fields` (the provider's own plus every unknown key), `refusal`, `annotations`, tool-call extras first. | host (`wire.resend`, `Notes.sent`; the engine's entry is checked against it on every request, `WireMismatch`) | covered: 21 shapes against LiteLLM itself |
| 8 | **Wire details** (no spec concept): body key order `model, messages, tools, reasoning_effort` (litellm 1.111.0; 1.103.5 wrote `messages, model, reasoning_effort, tools`), unstreamed, tool results `{content, tool_call_id, role}`, no length limit, `x-session-id` header. | host (`wire.main_body`) | covered; the order holds for the frozen resolution only |
| 9 | **Retries:** the OpenAI SDK's 2 and mini's 10 tenacity attempts send the identical body. | host (`Replay.exchange`, `live`'s loop) | covered in replay (scripted); live retries only on connection errors |
| 10 | **Limits:** none (no step, cost or time limit under Harbor). | file | 1,000,000 |
| 11 | **Compaction, memory, side calls:** none. | — | none |

Not rebuilt: the shell itself (`tools.run_command` refuses); a real environment implements it with LocalEnvironment's
rules as `tools.py` describes them.

## For the user

1. **LiteLLM's version is part of the wire, and Harbor doesn't pin it.** The recording wrapper adds
   `uv tool install --exclude-newer 2026-11-25T23:00:00Z`, so the run gets the resolution the static check used
   (litellm 1.111.0, openai 3.59.0). Options: (a) keep the pin (recommended: the entry then names one LiteLLM, and a
   newer one is a version switch like pi's 1.6.0); (b) `MOUSEION_EXCLUDE_NEWER=` to install as Harbor ships, accepting
   that the replay may first have to learn a new LiteLLM's bytes (key order, or which fields are re-sent).
   I took (a), the conservative one. Either way `install.txt` records the versions.
2. **`run_end` says `host_end` where mini submitted** (gap 4): the reason a Fausth log can't tell a submit from an
   aborted trial. SPEC-DIFF M2 proposes a decision that ends a run.
3. **Two dummy-looking hooks** (`instance`, `format_error`): they carry mini's model-visible texts in the file (so the
   file shows everything the model reads and its hash covers it) and mark where mini applies them; their handlers do
   nothing in 0.6. The alternative is to keep those texts in the runner only. Kept in the file.
4. **The recorder writes U+2028 raw** (`ensure_ascii=False`): a reader that splits a recording with `str.splitlines()`
   (Hermes's `run.py`) breaks on a reply or output containing U+2028/U+2029 (or U+0085, U+001C–U+001E). This runner
   splits on `"\n"` only; not changed elsewhere.

## Fausth 0.7.2 (port, 2026-11-29)

The file declares `spec: harness/0.7.2`; `tools/verify.py` stays as expected for every recording.

Nothing moves (the spec value only).

## On the runner library and 0.7.3 (2026-12-03)

The user's decision 20 (`lib/README.md`). `run.py` takes recordings, the per-request comparison, the re-send loop
(`replay.Stream`), the verdict lines and harness loading from `lib/py/mouseion_lib/`; `wire.py` its Chat Completions
helpers and Fausth's `args_text`. The file says `check_arguments: required` (Fausth 0.7.3, SPEC-DIFF M5): only
`command`'s presence is checked, so the host's `reasons()` (the tool's answer standing in for mini's check) goes; the
requests mini re-sent after a failed answer reach the log as `attempt` entries. `checks/first_check.py` called
`instance_message` with its pre-0.7 signature and had failed since 0.7.0; fixed. Runner 835 → 706 lines (`run.py`,
`wire.py`, `tools.py`). Static check ALL OK; verify 11 of 11.

## Library phase 2 (2026-12-04)

The user's decision 24. `run.py` now takes the command line (`cli.main`), the host's fixed part (`host.Host`), the
reply's calls matched to bindings by tool and canonical arguments (`replay.Calls`, `replay.same_arguments`), the
replay's end (`replay.finish`) and the live post (`live.post`, tenacity's 10 tries as a `live.Retry`) from
`lib/py/mouseion_lib/`. No 0.7.4 form is used: the submit end rule (`mini_submit`) reads the command's output and
exit code from the observation (`LocalEnvironment._check_finished`: the first line after leading whitespace, exit 0);
a `when` pattern over the rendered JSON observation would have to follow its escaping, so the binding stays.
