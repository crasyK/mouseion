# SWE-agent main 3ea751c

> **Licence and attribution.** This entry is derived from SWE-agent 3ea751c (MIT; Copyright (c) 2024 John Yang, Carlos E. Jimenez, Alexander Wettig, Shunyu Yao, Karthik Narasimhan, Ofir Press). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

**Source:** [SWE-agent/SWE-agent](https://github.com/SWE-agent/SWE-agent), branch `main` at commit
`3ea751c087f32b16e039a2233dd6eefecef325d5` (2026-07-16, tree `6cb89148…`; GitHub's codeload tarball sha256
`a02724577cde3c7033343efff74184ad33ca783b9f3b81bea90c13f4c47219a4`): what Harbor 0.27.0 installs (it clones `main`;
the user's decision 13 pins this commit). Package `sweagent` 1.1.0 by its `__init__` (177 commits after the v1.1.0
tag). With **litellm 1.111.0, openai 3.59.0 (httpx2 2.16.2), httpx 0.28.1, swe-rex 1.4.0** (uv's resolution of
2026-11-25 23:00 UTC, which the recording wrapper freezes), Python 3.12. Research: `../../../research/swe-agent-versions/`.

**Licence:** MIT. The texts in `harness.yaml` and the ported logic in `tools.py`, `wire.py` and `run.py` keep this
notice; `wire.py`'s reply handling also ports part of LiteLLM (MIT, Copyright (c) 2023 Berri AI); SWE-agent took the
`str_replace_editor` description from OpenHands (MIT).

```text
MIT License

Copyright (c) 2024 John Yang, Carlos E. Jimenez, Alexander Wettig, Shunyu Yao, Karthik Narasimhan, Ofir Press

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

**Scope:** what Harbor 0.27.0 runs with Mouseion's wrapper (`runs/2026-11-27-swe-agent-rec1/`): `sweagent run
--env.repo.reset=False … --env.deployment.type=local --env.repo.type=preexisting
--config=runtime-effective.yaml --agent.model.per_instance_cost_limit 0 --agent.model.completion_kwargs
'{"custom_llm_provider": "openai", "reasoning_effort": "high"}'`: `config/default.yaml` (Harbor patches only
`temperature: 1`, `top_p: null`), `DefaultAgent`, the function-calling parser, the `cache_control` history processor,
LiteLLM's `openai/` client, unstreamed.

**Fausth:** engine 0.7.2's Python package (`../fausth/engines/py`, editable in Mouseion's venv); the file declares
`spec: harness/0.7.2`. The runner also needs Jinja2 3.1.6 (SWE-agent's template engine, in Mouseion's venv).

| File | What |
|---|---|
| `harness.yaml` | the rebuild: the one-sentence prompt, the three tools as sent (with notes on the shell, the editor and `submit`), the instance template in the user_prompt hook `instance` (`${WORKING_DIR}`), the re-ask templates and blocklists in the post_response hook `reask`, the history hook, the submission and timeout hooks |
| `wire.py` | the request body as LiteLLM 1.111.0 sends it: one-part lists and cache marks, the rebuilt assistant messages, the re-ask's plain messages; the reply as LiteLLM parses it |
| `tools.py` | SWE-agent's parser, call-to-command rule, blocklist and observation, timeout and error templates (ported); the shell and `bash -n` are stubs that refuse |
| `run.py` | the bare runner: `replay` checks a recording, `live` runs a task (never run); the hooks' bindings |
| `checks/` | `static_check.sh` (the static check), `capture.py` + `swe_launch.py` (SWE-agent's own `sweagent run` with a scripted SWE-ReX runtime, through a test recorder), `kit_stub.py`, `scenarios.py` → `scenarios/`, `port_check.py` (texts and logic against SWE-agent's own), `harbor_patch.py` (Harbor's config patch, verbatim), `tamper.py` |

```bash
cd mouseion
.venv/bin/python harnesses/swe-agent/3ea751c/run.py replay recordings/<id>.jsonl [--report FILE] [--log FILE]
.venv/bin/python harnesses/swe-agent/3ea751c/run.py live --task "..." --base-url <url> --model openai/<id> [--effort high] --no-tools
# the static check (downloads the tarball's dependencies once into <scratch>/venv-swe; nothing leaves 127.0.0.1 after that):
curl -L -o <dl>/swe-3ea751c.tar.gz https://codeload.github.com/SWE-agent/SWE-agent/tar.gz/3ea751c087f32b16e039a2233dd6eefecef325d5
harnesses/swe-agent/3ea751c/checks/static_check.sh <dl>/swe-3ea751c.tar.gz <scratch>
```

## Status (2026-11-30)

- **Static check: ALL OK** (`checks/static_check.sh`, about 70 s; s05 waits for tenacity's real back-off):
  - the tarball's sha256; the venv as Harbor's install makes it with the frozen resolution (litellm 1.111.0, openai
    3.59.0, httpx2 2.16.2, swe-rex 1.4.0, pydantic 2.14.4); 162 installed files of `sweagent`, `config` and `tools`
    equal the tarball's (unpatched); `runtime-effective.yaml` made by Harbor's own patch code;
  - `port_check.py`, 16 checks against SWE-agent's own objects: the prompt, the instance template, the three tools as
    sent (byte for byte), the re-ask templates, blocklists, `max_requeries`, the observation, truncation and timeout
    templates and limits, the history processor; `tools.py`'s parser, call-to-command rule, blocklist and re-ask text
    on 49 calls, the observation on 7 outputs;
  - eight scenarios run through SWE-agent's own `sweagent run` (its CLI, config, RunSingle, SWEEnv, DefaultAgent,
    LiteLLM, the OpenAI SDK; only the SWE-ReX deployment scripted: no command runs) in a network jail, through a test
    instance of `proxy/recorder.py` in front of a scripted KIT, **38 requests, all replayed token-, byte- and
    wire-identical**: `s01-basic` (8: all three tools, `<think>` in the content, vLLM's `reasoning`, a call with
    `index`, a spaced and `\u`-escaped argument text, `content: null`, empty output, 120 KB output, a quoted
    `create`, the review and the submission), `s02-reask` (9: no call, two calls, accepted; blocked `vim`, a `bash -n`
    failure, accepted; bad JSON, an unknown tool, an extra argument → exit_format), `s03-args` (6: `/testbed`, two
    missing and two extra names in a Python set's order, a string `insert_line`, a string `view_range`, a bad
    `command`, `exit`), `s04-timeouts` (5: a timeout, a success, three in a row), `s05-retry` (7: 500 ×3, 429, 500
    ×2 re-sent identically), `s06-context` (1: a context-window 400 ends the run; as far as recorded), `s07-nonobject`
    (1: `[1, 2]` as arguments → exit_error), `s08-costlimit` (1: as Harbor ships it, the cost check ends the run after
    the first reply; as far as recorded); request headers (`user-agent: swe-agent/1.1.0`, the SDK's 3.59.0, 600-s
    read timeout), path and body keys checked on every request; the jail logged nothing but LiteLLM's refused
    cost-map lookups;
  - one byte changed in a recorded argument text: both verdicts fail at that request; an abandoned request re-sent:
    identical; an extra recorded request: reported.
  - The research's seven recordings (made by the same code with patched transports) also replay byte-identical.
- **Wrapper check:** 14 of 14 (`runs/2026-11-27-swe-agent-rec1/check_wrapper.py`, Harbor 0.27.0 in a scratch venv).
- **No real recording yet:** recording run 1 is prepared (`runs/2026-11-27-swe-agent-rec1/`).

## How it maps to Fausth 0.7.2

- **Prompt:** the one sentence of `system_template`. The real prompt is the first user message: the user_prompt hook
  `instance` answers `replace` with `instance_template`, its `${WORKING_DIR}` (three times) filled by the engine from
  the host's values when the hook fires (0.7.2), the task inserted by the binding (Jinja, as SWE-agent renders it).
- **Tools:** `bash`, `str_replace_editor`, `submit`, as `ToolConfig.tools` sends them (descriptions, schemas, order).
  Their behaviour (one bash session, 30-s limit, the observation templates, the editor and the review-then-submit
  tool) is in comments and `tools.py`; replay takes the recorded tool messages.
- **Hooks:** `instance` (user_prompt, `replace`); `history` (pre_request, `replace_context` with `messages`); `reask`
  (post_response: `allow`, `retry` with a `replace_context` `messages` list, or `end`); `timeouts` and `submitted`
  (post_tool, `end`).
- **Call ids:** the provider's (§7).
- **Argument text:** `as_sent`.
- **Reasoning:** never sent back (the wire leaves the engine's `reasoning` out; `reasoning_replay: none` in the
  adapter's words).
- **Engine texts:** `tool_error: "{error}"`; no `invalid_arguments`: `check_arguments: required` (gap 7);
  unknown tools and malformed arguments never reach the engine's check (the `reask` hook re-asks first).
- **Limits:** none in SWE-agent under Harbor (no step limit, cost limits off); the file sets 1,000,000.

## Gaps: where Fausth and SWE-agent part

| # | Gap | Where it stays | Status |
|---|---|---|---|
| 1 | **Tool order.** Three tools in `ToolConfig`'s order (bash first). | — | none |
| 2 | **The real prompt is a user-message template** with the working directory three times (`os.getcwd()` read through the state command; `""` if that fails) and the task (with Harbor's trailing newline). | file: user_prompt `replace`, `${WORKING_DIR}` a declared host value in the hook's `with` (0.7.2); the binding renders `{{problem_statement}}` with Jinja | covered (0.7.2); replay reads the directory from the recorded message |
| 3 | **The re-ask is transient.** A reply SWE-agent can't run is not kept; the next request is the kept history plus the reply's text (an assistant string, its calls left out) and the error (a user string); both vanish from every later request, accepted or not; a second failure in a row replaces the first pair. | file: post_response `retry` with `replace_context` `messages` (keep the conversation minus the previous pair, add the two new messages), and a pre_request hook `history` that drops the pair once a tool result follows (`replace_context` `messages`); the binding finds the pair by shape (an assistant message without calls, a user message after the first) | covered (0.7.2), with two hooks for one behaviour (SPEC-DIFF S1) |
| 4 | **What makes a reply unusable** is SWE-agent's: exactly one call; a known tool; arguments that read as JSON (a dict passes as is); required names present; no other names (types not checked); the blocklist on the command line the call becomes; SWE-ReX's `bash -n` in the container; the error texts (Jinja); three in a row end the run, so do `exit` as the whole action and arguments that are JSON but not an object. | binding `swe_reask` (`tools.parse_reply`, `should_block`); `bash -n` is the environment's: replay reads its verdict from the recording (the next request carries the shell-check text), live needs the container | covered; the verdict of `bash -n` is the host's (SPEC-DIFF S2) |
| 5 | **Ends outside a reply's check:** `<<SWE_AGENT_SUBMISSION>>` in an output (post_tool `end`); the third command timeout in a row (post_tool `end`; SWE-agent raises before rendering it); 1,800 s of command time in total, checked before the next request (no `end` on `pre_request` in 0.7.2). | file for the first two; host for the total (`host_end`, live only) | covered; in replay the second `submit`'s and the third timeout's outputs never went back, so the host supplies them (the submission mark, the cancel text); the total time replays "as far as recorded" (SPEC-DIFF S3) |
| 6 | **Argument text as the model wrote it** (LiteLLM keeps the provider's string). | file: `argument_text: as_sent` | covered (0.7.0) |
| 7 | **Arguments checked for names only.** A type or enum mismatch (`"insert_line": "3"`, `"view_range": "1,5"`, `"command": "show"`) runs in SWE-agent; Fausth's schema check fails it. | `check_arguments: required` (0.7.3; before: host `reasons` = what the tool printed, `invalid_arguments: "{reasons}"`, the log calling the call failed) | yes (SPEC-DIFF S4) |
| 8 | **Cache marks change message shapes.** Every kept user and tool message is a one-part list once marked (the processor edits the stored history), the last two carry `cache_control` (in the part for user, on the message for tool); the re-ask's messages stay strings. | wire (`main_body`) | covered (custom; §9 leaves provider caching out) |
| 9 | **The assistant message is rebuilt:** `content` or `""` (a `<think>` block LiteLLM moved out is gone), the one call as LiteLLM's `to_dict()` (provider extras such as `index` first), no reasoning. | wire (`main_body`, checked against the engine's entry: `WireMismatch`) | covered |
| 10 | **Wire details:** body `model, messages, temperature: 1.0, tools, reasoning_effort` (litellm 1.111.0's order; 1.103.5 sorts them), unstreamed, tool messages `{role, content, tool_call_id[, cache_control]}`, headers `swe-agent/1.1.0` + the SDK's; the OpenAI SDK's 2 and tenacity's 20 attempts re-send the same body. | wire, `Replay.exchange` | covered; the key order holds for the frozen resolution only |
| 11 | **Not modelled:** a content-policy error re-samples the same history (counts as a re-ask); the submission mark is checked on the raw output, so a mark past 100,000 characters ends the run although the model's message lacks it; tools' `_RetryWithOutput` tokens (no default tool prints them); `thinking_blocks` (KIT sends none). | — | not covered (none expected with KIT) |
| 12 | **Argument names in a Python set's order** in two error texts (`Required argument(s) missing: …`, `Unexpected argument(s): …`): the order depends on the process's string hashing. | host: replay takes the recorded order, live the declared one | covered for tokens |
| 13 | **Compaction, memory, side calls:** none (no request after the last reply). | — | none |

Not rebuilt: the shell session, the editor script and `submit` (stubs that refuse); a real environment implements
them as `tools.py` describes them.

## For the user

1. **Two hooks for one behaviour (gap 3).** Fausth 0.7.2 expresses the transient re-ask exactly, but only as a
   `retry` that adds two messages plus a `pre_request` hook that removes them again once a tool result follows, and
   that hook has to recognise them by shape. SPEC-DIFF S1 proposes one member (`transient: true`) instead; Junie's
   J4, fx's F6 and Qwen's Q1 ask for the same kind of thing (gaps.md "Messages that leave the history"). Nothing to
   decide before the recording.
2. **LiteLLM's version is part of the wire** (as for mini-swe-agent): the wrapper freezes the resolution at
   2026-11-25T23:00:00Z (litellm 1.111.0), the conservative option the user's "everything pinned" (decision 11)
   implies; `install.txt` records what the install resolved to (decision 13). `MOUSEION_EXCLUDE_NEWER=` installs as
   Harbor ships, at the cost of learning a newer LiteLLM's bytes first.
3. **The git prelude writes `.git` into `/app` where there was none** (decision 13): the model's `ls -la` shows it, and
   `submit`'s diff is against the snapshot. Its commit is authored `mouseion <mouseion@localhost>` and allows an
   empty folder; `/logs/agent/mouseion-git.txt` says which tasks got one.
4. **Shipped limits will end some trials early** (decision 13): builds over 30 s are cancelled, three in a row end the
   run, `make …` is refused by the blocklist (a re-ask, not a run). Expected in `cobol-modernization`,
   `polyglot-c-py` and similar tasks; the replay handles each ending.
5. **LiteLLM's 600-s request timeout** (Harbor passes none, mini's adapter 3,600): a KIT reply slower than that is
   abandoned and the same body sent again (recorded as an abandoned request, which the replay treats as a re-send).
   As shipped; noted in case rec1 shows it.

## On the runner library and 0.7.3 (2026-12-03)

The user's decision 20 (`lib/README.md`). `run.py` takes recordings, the per-request comparison, the re-send loop
(`replay.Stream`), tool results in a recorded request (`chat.tool_result`), the verdict lines and report, harness
loading and hook decisions from `lib/py/mouseion_lib/`. The file says `check_arguments: required` (Fausth 0.7.3,
SPEC-DIFF S4): SWE-agent checks names only (a missing or unknown one is a re-ask), so a type or enum mismatch reaches
the tool and the host's `reasons()` and `invalid_arguments: "{reasons}"` go; the requests SWE-agent re-sent after a
failed answer reach the log as `attempt` entries. S1's `transient` was already in the file (0.7.3 pilot). Not moved:
S3's 1,800 s command-time end (`end` on `pre_request`) is a live-only rule the replay never meets; it stays the live
host's. The static check's "identical only as JSON" grep follows the library's wording. Runner 911 → 786 lines
(`run.py`, `wire.py`, `tools.py`). Static check ALL OK; verify 11 of 11 (byte counts unchanged).

## Library phase 2 (2026-12-04)

The user's decision 24. `run.py` now takes the command line (`cli.main`, `cli.model_id`), the host's fixed part
(`host.Host`), the replay's end (`replay.finish`) and the live post (`live.post`, tenacity's 20 tries as a
`live.Retry`) from `lib/py/mouseion_lib/`. The 0.7.4 forms came with the pilot (`f7bba35`): both end rules are
`core_end` with a `when` streak.
