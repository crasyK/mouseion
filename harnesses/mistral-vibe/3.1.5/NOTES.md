# Mistral Vibe 3.1.5

> **Licence and attribution.** This entry is derived from Mistral Vibe 3.1.5 (Apache-2.0; Copyright 2025 Mistral AI). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

**Source:** [mistralai/mistral-vibe](https://github.com/mistralai/mistral-vibe) (a release mirror), tag `v3.1.5`,
commit `fb7511a791f80516a57b06525707215b6a00ebd1`; PyPI wheel `mistral_vibe-3.1.5-cp312-abi3-manylinux_2_28_x86_64.whl`,
sha256 `ff9237c3457ef74341fd99f1847649d769d976f3f93bba2a31f950369303e7ca` (what Harbor's x86-64 containers install;
all 100 dependencies pinned exactly, the wire's writer `httpx2==2.16.0`, no LiteLLM, no OpenAI SDK), Python 3.12.
Apache-2.0, Copyright 2025 Mistral AI: the texts in `harness.yaml` and the logic ported into `wire.py`,
`prompt_values.py`, `compaction.py` and `run.py` keep that notice (Apache-2.0 §4: changes are the Fausth placeholders
named in `checks/build_yaml.py` and the ports from Rust and Python to this runner). **Nothing from the proprietary
dependency `mistralai-vibe-harness==0.1.22` is quoted or copied** (the user's decision, overnight doc item 33); the
request path is in the Apache-2.0 `mistralai_vibe_local_harness` and the Rust Core's source. Research:
`../../../research/mistral-vibe-versions/`.

**Scope:** what Harbor 0.27.0 runs: `vibe --auto-approve --trust --output text --prompt=<task>` with Harbor's
`config.toml` (backend `generic`, OpenAI style, `temperature = 0.2`, `thinking = "high"`), one task, Terminal-Bench,
Chat Completions. `vibe` execs the Rust `vibe-rs`, which starts the Python `vibe-app-server`; every byte to the
endpoint comes from Python. The user's decisions (overnight doc item 33, plan-automation §4 decisions 10–17):
version 3.1.5, Harbor's temperature 0.2, no `trajectory.json` for Vibe 3.x.

**Fausth:** engine 0.7.2's Python package (`../fausth/engines/py`, editable in Mouseion's venv); the file declares
`spec: harness/0.7.2`.

| File | What |
|---|---|
| `harness.yaml` | the 19 KB system prompt with host values (`${CWD}`, `${VIBE_HOME}`, `${GIT_CONTEXT}`, a paragraph block with line blocks for the AGENTS.md files), the 10 tools with Vibe's descriptions and schemas in Vibe's order, `argument_text: as_sent`, the engine texts as Vibe's error envelopes, the `output-limit` (post_response) and `compaction` (pre_request) hooks; written by `checks/build_yaml.py` from Vibe's own renders plus `checks/hooks.yaml` |
| `wire.py` | the body as Vibe's adapter writes it (`json.dumps` default separators, `build_chat_payload` order), Vibe's SSE reading and accumulation, retry causes, the error messages the host supplies |
| `prompt_values.py` | the prompt's host values: read back from a recorded prompt, or collected as Vibe does (git metadata, AGENTS.md) |
| `compaction.py` | the Core's automatic compaction, ported from Rust: trigger, in-context / standalone / cut-off-retry summary requests, the rebuilt context with verbatim or reduced in-flight items |
| `tools.py` | live mode's tool stand-in (refuses every call) |
| `run.py` | the bare runner: `replay` checks a recording, `live` runs a task (never run) |
| `checks/` | `static_check.sh` (Vibe's own program offline through the recorder), `capture.py`, `kit_stub.py`, `scenarios/`, `compaction-captures/` (recordings, scenarios and Vibe's own session checkpoints), `compaction_check.py`, `build_yaml.py`, `hooks.yaml` |

```bash
cd mouseion
.venv/bin/python harnesses/mistral-vibe/3.1.5/run.py replay recordings/<id>.jsonl [--report FILE] [--log FILE]
.venv/bin/python harnesses/mistral-vibe/3.1.5/run.py live --task "..." --base-url <url> --model openai/<id> --no-tools
# the static check (the wheel's pinned dependencies into a scratch venv with uv; gcc for netjail):
harnesses/mistral-vibe/3.1.5/checks/static_check.sh <mistral_vibe-3.1.5-cp312-abi3-manylinux_2_28_x86_64.whl> <scratch dir>
```

## Status (2026-11-30)

Static rebuild done; the static check passes (**ALL OK**, below). Not yet recorded against KIT: the run folder is
`runs/2026-11-27-mistral-vibe-rec1/` (wrapper checked against Harbor 0.27.0 offline).

**Static check:** Vibe 3.1.5's own unpatched program (the wheel above, `vibe` → `vibe-rs` → the Python app server),
started with Harbor's argv and `config.toml`, inside `netjail` (only loopback; DNS refused and logged; nothing was
attempted), talking to a test instance of `proxy/recorder.py` in front of `checks/kit_stub.py` (KIT's streamed shape).
Twelve scenarios, each recording replayed token-, byte- and wire-identical:

| Scenario | What it covers |
|---|---|
| `text` | one answer; non-ASCII and quotes in the task |
| `tools` | text + reasoning + call; parallel calls; `edit`; a failing command; an unknown tool; unparseable arguments (`"{}"` back, serde's EOF message); `run_typescript`; a large output saved to a file (excerpt and inferred type); a schema violation (`at /command: 5 is not of type "string"`) |
| `git` | a repository, a user-level and a project AGENTS.md; reasoning under vLLM's `reasoning` (not sent back); a 500 and a 429 re-sent unchanged |
| `agents-user`, `agents-project` | the AGENTS.md section with only one of the two files (whitespace stripped) |
| `quirks` | output-limit recovery in all three wordings (answer, inside a `write_file` call, reasoning only); a reply with only a nameless call (re-sent once); a call without an id (`tool_call_1`); empty arguments (`{}`, `"command" is a required property`); a reply with no output at all ending the run |
| `compact`, `compact2`, `verbatim`, `chain`, `reduced`, `cutoff` | compaction: in context; standalone after a tool call; in-flight call kept verbatim; parallel calls in flight and a second compaction (empty summary → standalone); a reduced view; summary cut at `length` twice (cut-off retry, the longer partial kept) |

Plus: `harness.yaml` equals what `build_yaml.py` writes from Vibe's renders; the prompt without git or AGENTS.md
equals the research's capture; `compaction_check.py` passes on fresh and stored captures, and the stored ones' final
correction factor and reported size equal Vibe's own session checkpoints to the last digit (so the byte estimate is
the Core's); a one-byte change is caught; a cut recording is reported as such.

## How it maps to Fausth

- **Prompt:** one system message, fixed for the run; host values filled at load (gap 10).
- **Task:** the first user message, verbatim.
- **Tools:** the ten, as Vibe declares them; their results are the environment's (gap 7).
- **Arguments:** `as_sent` (Vibe sends the streamed text back unchanged); Fausth's `{}` for unparseable text is
  Vibe's `"{}"`; a JSON value that isn't an object also goes back as `"{}"` (wire, gap 5).
- **Reasoning:** logged always; sent back as `reasoning_content` when the reply streamed it under that key (gap 3).
- **A reply cut at the output limit:** `post_response` `retry` with `wrap: false` (the feedback is a user message of
  its own, kept), `end` after the sixth (gap 9).
- **Compaction:** a `pre_request` hook whose binding sends Vibe's summary requests and answers `replace_context` with a
  `messages` list (kept in-flight messages by index, new user messages); `system` and `tools` from the hook input
  (Fausth 0.7.2) (gap 8).
- **Retries and the wire:** host (gaps 1, 2, 4, 11).

## Gaps: where Fausth and Vibe part

| # | Gap | Where it stays | Status |
|---|---|---|---|
| 1 | **The body's bytes:** Python's `json.dumps(payload, ensure_ascii=False)` with default separators (`", "`, `": "`), keys in `build_chat_payload` order; tool messages `{role, content, name, tool_call_id}`; assistant `content` left out when empty. | wire (`wire.dumps`, `wire_messages`) | covered (every scenario byte-identical) |
| 2 | **Headers:** `user-agent: Mistral-Vibe/3.1.5`, `x-affinity: <session id>` (a random UUID per run, constant). | wire (live sets them; replay compares bodies, as `tools/verify.py` does) | covered in live only; the recorder keeps them |
| 3 | **Reasoning sent back only when streamed under the provider's reasoning field** (`reasoning_content` by default; KIT always uses it): a reply whose reasoning came as `reasoning` is logged but sends none back. | wire (`Notes`) | covered (`git`) (SPEC-DIFF V4) |
| 4 | **Reply accumulation:** calls by stream `index`, the wire `index` their position, a missing id becomes `tool_call_<index>`, nameless calls dropped and a reply of only nameless calls re-sent once, a stream of chunks without output is the text `" "` (it ends the run), a stream without chunks or without a finish reason is re-sent. | wire (`parse_stream`, `retryable`) | covered (`quirks`) |
| 5 | **Arguments that are JSON but not an object** go back as `"{}"`; Fausth's `as_sent` would send them as written. | wire (`wire_arguments`) | covered on the wire; the result text such a call gets (Vibe's schema error) only in replay |
| 6 | **Error envelopes** `{"result":{"type":"error","error":{"name":"InvalidToolCall","message":…}}}`: the unknown tool's (`texts.unknown_tool`, the name unescaped inside JSON), the schema validator's (jsonschema crate messages, `texts.invalid_arguments` with `{reasons:json}` and the host's reasons), unparseable arguments' (serde_json's message and a second sentence only for "EOF while parsing": the whole message from the host as `parse_error`, written with `{parse_error:json}`). | texts (0.7.3's `{name:json}`) + host (replay: the recorded messages; live: `wire.schema_reasons`, `wire.invalid_json_reason`, approximations of the common cases) | covered in replay (`tools`, `quirks`) (SPEC-DIFF V1, V2) |
| 7 | **Tool results are the environment's:** each tool's structured result as compact JSON with sorted keys; past 16,000 characters a file under `$VIBE_HOME/logs/session/unified/<id>/tool-results/` with a `<system>` note, an ~8,000-character excerpt and an inferred TypeScript type; `run_typescript` runs an embedded sandbox whose own `tools.*` calls never reach the wire; `search_tool_functions`; `wait` refuses to share a reply. | replay: the recorded results; live: refused (`tools.py`) | covered in replay; not ported (the brief: stubs are fine) |
| 8 | **Compaction** (Core `features/compaction/`): trigger = last reported total tokens + r × the estimate of what was added (r = reported ÷ byte estimate, ≥ 1) against 202,144 (the configured `auto_compact_threshold` within the window's bounds: `--auto-compact-threshold`); the in-context request (newest results stubbed, the instruction last), on failure the standalone summarizer (own system prompt, a transcript, no tools, `reasoning_effort: "none"`), a cut-off retry; the rebuilt context (preamble, the user's earlier messages, the summary, the in-flight reply and results verbatim or as a reduced view within a budget). Its texts live in `compaction.py`, not in the file. | `pre_request` hook + binding (`compaction.py`, `run.compact`) | covered (6 captures; compact1: 15 compactions on the copy's own count); a result that went out only inside a reduced view isn't in the recording, so replay then takes the rebuilt context, and the next trigger decision, from the recording and says so; not ported: images, exact token counts, checkpoints, a separate compaction model, live instruction notes, the context-overflow refusal path in the runner (`Tracker.refused` exists) (SPEC-DIFF V3) |
| 9 | **Output-limit recovery:** a reply with `finish_reason: length` is discarded with its calls and re-asked with feedback ("after N tokens" from the usage, three wordings by where it stopped), at most 6 times, then exit 3. | the file (`output-limit`, texts in `with`) + handler | covered (`quirks`) |
| 10 | **Prompt host values:** `Absolute path`, the git snapshot (branch, `main`/`master`, 5 commits), the user-level and the working directory's AGENTS.md (stripped), `$VIBE_HOME` in the plugin path. | the file (`${…}`, paragraph and line blocks) + `prompt_values.py` | covered (`text`, `git`, `agents-*`); not covered: AGENTS.md files in parent directories (`--trust` makes the working directory the trust root, so none under Harbor), Git Bash paths (Windows) |
| 11 | **Retries resend the same body:** HTTP 5xx/429, connection errors, stalls, empty streams, nameless calls; backoff `0.5 × 1.5^(n−1)` s, ≤ 30 s, within a 300 s budget. | host | covered (`git`, `quirks`) |
| 12 | **Malformed arguments inside a compaction transcript:** the Core keeps the raw text of unparseable arguments and the standalone transcript renders it; the wire (and so the runner) only has `"{}"`. | compaction binding | not covered (needs a malformed call in flight during a standalone compaction) |
| 13 | **Not in scope / not covered:** child agents (`tools.agents.*` inside `run_typescript`: their requests would interleave), background processes and their end notifications, the stream-stall recovery, the repeated-identical-failure stop (off unless configured), MCP, images, refusals, more than one user turn. | — | a recording with one of them shows NOT IDENTICAL at that request; the report names it |

## Compaction proof (2026-12-09, `runs/2026-12-08-mistral-vibe-compact1/`)

Recorded with `auto_compact_threshold = 50000`. The runner takes `--auto-compact-threshold N` (and `--window N`),
replay and live; `load` sets the compaction hook's `when` from them. **A fault fixed:** the replay's `tokens` used to
return a count past or below the trigger as the recording's next request showed ("the replay follows Vibe"), so the
trigger was never the copy's own; now it is the port's corrected estimate (count source C), and the recording is read
only where a tool result in the context went out only in a reduced view (its size can't be counted; the report counts
those decisions).

| Recording | Compactions | Trigger | Verdict |
|---|---|---|---|
| fix-git__toxvkXJ | 0 | none due | TOKEN-/WIRE-IDENTICAL 7/7 |
| cobol-modernization__kZ7REaT | 1 | same request, 1/1 | TOKEN-/WIRE-IDENTICAL 34/34 |
| make-mips-interpreter__mM8iNH3 | 3 | same request, 3/3 | TOKEN-/WIRE-IDENTICAL 90/90 |
| path-tracing-reverse__uKSTcxQ | 11 | same request, 10/10 computed, the 11th read (port without the unrecorded result: 49,978) | identical as far as recorded 110/110 (the 11th's standalone summary has no answer) |

## For the user

1. **Compaction's texts are host code.** The compaction module holds Vibe's texts (instruction, standalone system
   prompt, continuation messages, reduced-view headers) as constants, because the Core's budget algorithm builds
   them deep inside; the file's `compaction` hook carries only the window. Options: (a) as now; (b) move the texts
   into the hook's `with` and pass them to the module (mechanical, no wire change). I recommend (b) before the
   round-7 review; I took (a) for now.
2. **Reduced views in replay.** When Vibe's correction factor is far above 1 the in-flight results are shown only
   reduced after a compaction, so the recording never holds their full text; replay then takes the rebuilt context
   from the recording (the report says so). With KIT's usage r stays near 1, so this should be rare.
3. **Error texts in live mode** (serde_json's and the jsonschema crate's messages) are approximated for the common
   cases; replay uses the recorded ones. Live mode is never run.
4. Nothing blocks the recording run.

## On the runner library and 0.7.3 (2026-12-03)

The user's decision 20 (`lib/README.md`). `run.py` takes recordings, the per-request comparison (`compare.Tally`), the
verdict lines and report, harness loading, `hook_with` and hook decisions from `lib/py/mouseion_lib/`; Vibe's re-send
rule (an unusable answer is sent again) stays its own. 0.7.3 forms in the file (`build_yaml.py` writes it): V1's
`{reasons:json}` and `{parse_error:json}` inside the error envelopes, so the host gives the validator's and serde's
messages as written and the engine escapes them (before, the host escaped them; replay unescapes the recorded
ones); each request Vibe sent again is an `attempt` entry (the compaction's summary requests re-sent inside the
binding are not, being the binding's own). Not moved: `unknown_tool` keeps `{tool}`: Vibe quotes the name with Rust's
`{:?}`, which `:json` doesn't write; the strict schema check stays Fausth's with the host's reasons (Vibe validates
against the schema it sends). Runner 2,185 → 2,102 lines (`run.py`, `wire.py`, `tools.py`, `compaction.py`,
`prompt_values.py`). Static check ALL OK; verify 11 of 11.

## Library phase 2 and Fausth 0.7.4 (2026-12-04)

The user's decision 24. `run.py` now takes the command line (`cli.main`, `cli.task`, `cli.model_id`), the host's
fixed part (`host.Host`), the reply's calls by tool and canonical arguments (`replay.Calls`), the replay's end
(`replay.finish`) and the live run's end (`live.finish`) from `lib/py/mouseion_lib/`; the live post stays Vibe's own
(its retry rules read the answer: empty replies, nameless calls, a time budget).

0.7.4: the compaction's trigger is the hook's `when: {count: tokens, min: {window: 1, less: 60000}}` (§5.5), Vibe's
default threshold for a window of 110,000 to 316,000 tokens (202,144 for the assumed 262,144); `load` sets the
absolute threshold for a `--window` outside that range, where bounds.py follows other rules. The host's count is
Vibe's corrected estimate of the next request (`Tracker.corrected_tokens`) with the window; in replay it is past the
trigger exactly where the recording's next request is a summary request (§14), and the report still notes where the
port's own count disagrees, as before. The six stored compaction captures (`checks/compaction-captures`, with and
without their windows) replay with the same reports as before the change. Only the trigger moves: the rest of the
406 lines (the estimate's correction after a refusal, the summary requests and their fallbacks, the rebuilt context
of earlier user messages, the summary and reduced items) is Vibe's own and isn't a cut of the newest messages, so
`cut` doesn't apply.
