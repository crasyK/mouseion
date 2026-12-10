# AgentLab 0.4.2 (GenericAgent)

> **Licence and attribution.** This entry is derived from AgentLab (ServiceNow) 0.4.2 (Apache-2.0; Copyright 2024 ServiceNow). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

Batch 2 of the specialized round (`docs/briefs/specialized-round2-entry.md`, decision 35): a **browser** harness
whose loop is not a conversation. Rebuild on Fausth **0.7.5**, 2026-12-10. Research: `research/agentlab-versions/`
(start with `README.md`). Recordings: `runs/2026-12-10-agentlab-rec1/`.

```
# the side Python (BrowserGym's serializers and AgentLab's parser need bs4, lxml, pyparsing)
harnesses/agentlab/0.4.2/checks/side-python.sh            # makes data/side (hash-locked, gitignored)
# the static check (AgentLab's Python: a venv from runs/2026-12-10-agentlab-rec1/requirements-lock-py312.txt)
.venv/bin/python harnesses/agentlab/0.4.2/checks/first_check.py <agentlab python> <scratch dir>
# replay a recording with its world log
.venv/bin/python harnesses/agentlab/0.4.2/run.py replay <recording.jsonl> --world <world.jsonl> [--side-python <py>]
```

## Status (2026-12-10)

- **Recorded and verified:** smoke + 10 MiniWoB++ tasks through OpenRouter (`z-ai/glm-5.3-flash`), 18 requests,
  every episode reward 1.0. `tools/verify.py --run agentlab`: **11 of 11 TOKEN- and WIRE-IDENTICAL**, every request
  byte-identical.
- **Static check: ALL OK** (`checks/first_check.py`): `step.yaml` is what AgentLab's own `MainPrompt` makes (8
  variants: focused element, a call log cut to 10 lines, history, non-ASCII, `${…}` in page text); the vendored
  parser agrees with AgentLab's on 28 replies plus `None`; three scenarios run through **AgentLab's own loop** on the
  PC (BrowserGym, Chromium, a scripted stub model; `checks/pc_check.sh`) replay byte-identical with and without the
  side Python: `main` 6 of 6 requests (two parse retries, an HTTP 500 the SDK resends, a bid that doesn't exist and
  its error in the next step, a code-block action, non-ASCII, OpenRouter's `reasoning`), `busted` 4 of 4 (four
  unparsable replies: no action, the episode truncated), `trunc` 10 of 10 (the benchmark's `max_steps`). A one-byte
  change in a request and in an AXTree are each caught.
- The real runs had no parse retries and no action errors; the scenarios cover those paths.
- `live` runs `--no-tools` only, against a fixed empty page (Mouseion never drives a browser from the homeserver).

## What GenericAgent sends

Every step is one request built afresh: a system message (`dp.SystemPrompt`) and one user message of five text parts
(instructions, the goal, the observation with the history of actions and the action space, an abstract and a concrete
example of the answer). No tools: the reply's `<action>` is a BrowserGym action (`click('13')`), checked by a
pyparsing grammar and run by the environment. A reply that doesn't parse is appended with the error as a user message
and sent again, up to 4 requests per step. Body: `messages, model, logprobs:false, max_completion_tokens:16384, n:1,
temperature:0.1`, not streamed; the reply's assistant message carries `"log_probs": null`. Reasoning is never sent
back.

## How it maps to Fausth

| AgentLab | Fausth 0.7.5 | Runner |
|---|---|---|
| `dp.SystemPrompt` | `prompt` | — |
| MainPrompt's five parts | the `step` hook's `with` (`step.yaml`, made by `checks/build_yaml.py`); `${GOAL}`, `${HTML}`, `${AXTREE}`, `${FOCUSED}`, `${ERROR}` (a `${if ERROR}` line block), `${HISTORY}` | `texts.values()` |
| a fresh request per step | `pre_request` hook `step` → `replace_context` (first part, then `join: parts`) at a step's first request, `allow` within a step | `Agent.on_step` |
| `retry()` and `_parse_answer` | `post_response` hook `reply` → `retry {keep_reply, text: <ParseError>, wrap: false}`; `end` at the 4th failure | `side.py parse` (vendored parser) |
| the action and the episode | `reply` → `retry` (next step) or `end` (env done, `max_steps`) | `Agent.execute`, the world log |
| the observation's texts | host values | `side.py serialize` (BrowserGym's flatten/prune, vendored) |
| `max_retry: 4` | the `reply` hook's `with` | — |
| temperature, `max_completion_tokens`, `logprobs`, `n` | — (§9.5 sampling is the host's) | `wire.WireConfig` |
| the SDK's and ChatModel's retries | — | not compared (gap 10) |

Runner code: `run.py` 417 lines (the agent's step state 80, the replay and its cross-checks 170, live 30),
`texts.py` 56, `wire.py` 82; `side.py` 496 is vendored AgentLab/BrowserGym code.

## Gaps: where Fausth and AgentLab part

| # | Gap | Where it stays | Covered |
|---|---|---|---|
| 1 | **Each step is a fresh request built from state.** The step's message is rebuilt from the observation and the action history; the engine's conversation never reaches the model (`replace_context` each step). Same shape as AIDE's A2 | the file (`replace_context`) + host values | yes |
| 2 | **The action is text, not a tool call.** It's extracted from `<action>` and checked inside the `post_response` handler, which answers `retry` with `call: {tool: act, input: {action}}` (Fausth 0.7.7); the engine logs the call (`c<seq>-0`) and its result, the host's `act` binding runs the environment's step, and nothing is rendered into the context | `call` on `post_response` (Fausth 0.7.7), the tool `act` (`offered: false`), host (`Agent.act`, the world) | yes (SPEC-DIFF A1) |
| 3 | **The history is a list.** `## step i` / `<action>` per earlier action; Fausth fills a placeholder with one string and has no repetition, so the host renders it | host (`texts.STEP`) | yes (SPEC-DIFF A2) |
| 4 | **An empty slot drops its paragraph.** Fausth's slot rule removes a line whose only content is an empty `${AXTREE}`, AgentLab keeps the empty line. Not seen on MiniWoB (every page has an AXTree); a replay would show it as a byte difference | `${AXTREE:keep}` (Fausth 0.7.6): no slot, its paragraph stays | yes (SPEC-DIFF A3) |
| 5 | **The observation serializer is harness code.** BrowserGym's `flatten_dom_to_str`, `prune_html` (bs4 + lxml) and `flatten_axtree_to_str` run in a side Python on the raw observation from the world log; replay cross-checks them against AgentLab's own texts logged at the cut | host (`side.py`) | yes |
| 6 | **The reply parser and the action grammar.** `parse_html_tags_raise`, the pyparsing grammar of `to_python_code_check` | host (`side.py parse`) | yes (28 replies + `None`) |
| 7 | **`fit_tokens`.** Over 40,000 cl100k tokens the prompt shrinks (history, observation, 30% of lines per round). Not reached; the runner stops (`Unported`) if a prompt's bytes exceed the budget | host check | no (SPEC-DIFF A5) |
| 8 | **Wire quirks.** The kept reply is `{"role":"assistant","content":…,"log_probs":null}`; the user message is a parts list even for one part; `logprobs:false, n:1` in the body | `wire.py` | yes (note, A4) |
| 9 | **Reasoning never goes back.** OpenRouter's `reasoning` / `reasoning_details` are dropped | fits `reasoning_replay: none` | yes |
| 10 | **Retries and headers.** The SDK's two retries (`x-stainless-retry-count`) and ChatModel's 60 s sleep; headers aren't compared | `wire.py` (the 500 in `main` replays) | partly |
| 11 | **Null content crashes AgentLab** (`TypeError` in the parser); the copy ends the run the same way | host | parse check only |
| 12 | **The episode ends by the environment** (reward, `max_steps`), read from the world log | host | yes |

## Licence

AgentLab and BrowserGym are Apache License 2.0, Copyright 2024 ServiceNow. `step.yaml`, the `prompt`, `side.py` and
`texts.py` copy or port their texts and code; the notices stay in each file's header.

## For the user

- The recording image `mouseion/agentlab:0.4.2-rec1` is 5.2 GB on the PC (CPU torch is an AgentLab dependency).
  Remove it with `docker image rm` when the PC needs the space; `record-agentlab.sh` rebuilds it.
- `record-agentlab.sh` removes the pause flag only when its own run created it, so a parallel entry's run keeps its
  pause.
- Optional: harder tasks (e.g. MiniWoB's `book-flight`, `search-engine`) would put parse retries and action errors
  into real recordings; today only the PC scenarios exercise them.
