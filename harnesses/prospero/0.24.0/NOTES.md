# Prospero 0.24.0

> **Licence and attribution.** This entry is derived from Prospero 0.24.0 (Unlicense (public domain); © the Prospero authors). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

A single-file C++ coding harness for small models (github.com/skeeto/prospero, release 0.24.0 of 2026-12-05,
public domain). GUI-first, but `prospero run PROMPT` is a supported batch mode: one turn, no window. Rebuilt on Fausth
**0.7.5** for Terminal-Bench through our own Harbor wrapper, 2026-12-10 (specialized round 2, batch 4, decision 35).
Research: `research/prospero-versions/` (`README.md` first). Run: `runs/2026-12-10-prospero-rec1/`.

```
# the static check: four captures of the real binary, the replay, a one-byte change caught
harnesses/prospero/0.24.0/checks/static_check.sh [work dir]
# replay a recording with its world
.venv/bin/python harnesses/prospero/0.24.0/run.py replay recordings/openrouter/<trial>.jsonl \
  --world recordings/openrouter/<trial>.world.jsonl
# live (tools are stubs; never in Mouseion's checks)
.venv/bin/python harnesses/prospero/0.24.0/run.py live --task "…" --base-url <url> --model z-ai/glm-5.3-flash
```

**Why a Python runner:** Prospero is C++, and Mouseion has no C++ engine or runner library. The Python library carries
the replay plumbing (Stream, Tally, verdicts, cli), and the pieces of Prospero the copy needs (a JSON reader that keeps
number texts and member order, its validator, the byte-level shell excerpt, the nudge rules) port line for line.

## Status (2026-12-10)

- **Static check: ALL OK** (`checks/static_check.sh`): the release binary in a container with no network against a
  scripted endpoint (`checks/pc/`), four scenarios: s0 hello; s1 shell with exit code and stderr, read, grep, glob,
  write, edit with wrong keys (the argument check), todo_write, a 24 KiB output, an unknown tool, malformed JSON,
  three todo nudges; s2 AGENTS.md and a string timeout; s3 the repeat guard (blocked calls and its nudge), twelve
  changing calls (the todo reminder), the stop, length and empty nudges, a string-wrapped object, a raw tab and empty
  arguments (repair). 38 of 38 requests byte-identical, wire-identical with the model listing; a one-byte change is
  caught. Captures: `checks/captures/` (recording + world each).
- **Recorded: smoke + 10 Terminal-Bench tasks, 11 of 11 TOKEN- and WIRE-IDENTICAL, 114 of 114 requests
  byte-identical** (`python3 tools/verify.py --run prospero`); shell results rebuilt from raw output. 10 of 11 solved.
  $0.082. Details: `runs/2026-12-10-prospero-rec1/README.md`.
- `harness.yaml` is generated: `checks/build_yaml.py` from `research/prospero-versions/` (`--check` compares).

## Files

| File | What |
|---|---|
| `harness.yaml` | prompt with five host values, the 17 tools as sent, `check_arguments: none`, `argument_text: as_sent`, texts `{host}`/`{error}`, 3 `pre_check` hooks, a `stop` hook, 6 `pre_request` slots |
| `wire.py` | encodechat (key order, effort as `reasoning`, compact JSON), applychunk (reasoning fields, call fragments), the response for the engine |
| `tools.py` | Prospero's JSON reader and writer, argument repair and wireargs, the validator (parseargs, argserror), unknown-tool text, call ids, shellresult (clean, excerpt, elapsed), nudge texts, caps and the stop-phrase test |
| `run.py` | the handlers (guard, repair, args, stop, pre), replay with the world log, live |
| `checks/` | static check, capture rig (`pc/`), scenarios, captures, yaml builder, `to_rec.py`, `to_world.py` |

## How the copy maps Prospero

| Prospero 0.24.0 | Fausth |
|---|---|
| systemprompt() + session prefix | `prompt` with `${CWD}`, `${SCRATCH}`, `${MEMDIR}`, `${HOME}`, `${INSTRUCTIONS}` (line block) |
| repeat guard (same call set 5×) | `pre_check` `reject` (`prospero_guard`), the nudge by `pre_request` `add_context` `wrap: false`, `end` past its cap |
| repairargs / wireargs | `pre_check` `modify` `shown: modified` with `args_text` (`prospero_repair`) |
| parseargs / argserror | `check_arguments: none`, `pre_check` `reject` with Prospero's text (`prospero_args`) |
| unknowntool | `texts.unknown_tool: "{host}"` (host_text) |
| a tool's failure text | `texts.tool_error: "{error}"` |
| finalstep: length, empty, stop phrases, todo items left | `stop` `continue` `wrap: false` (`prospero_stop`) with ` (automatic reminder n/cap)` |
| toolsdone: guard nudge, todo reminder; deliver(): notices | `pre_request` `add_context` `wrap: false`, one per slot `pre1`…`pre6` (`prospero_pre`) |
| shell | host: rebuilt from the spill file (raw output) and the exit code in the world log; the run time is the clock reading Prospero logged |
| read, write, edit, grep, glob, todo_write, memory, … | host: the result from the recording's next request (Prospero's own C++ file code, not ported) |

## Gaps

| # | Gap | Where | Stand-in | Status |
|---|---|---|---|---|
| 1 | Several user messages before one request (guard nudge, todo reminder, notices) | SPEC-DIFF P1 | six `pre_request` slots | open |
| 2 | Hook input has no call id; unknown tools run no hook | SPEC-DIFF P2 | a cursor in the host, moved by the guard hook and `host_text` | open |
| 3 | Repeat guard over a reply's call set | SPEC-DIFF P3 | `pre_check` `reject` + `pre_request` | fits |
| 4 | Repaired arguments sent back | SPEC-DIFF P4 | `pre_check` `modify` `args_text` | fits (0.7.0) |
| 5 | The model listing before the first request | host | the replay expects `GET /v1/models` first | host-side |
| 6 | Notices and todo-list state come from Prospero's session log | host | `World` in run.py | host-side |
| 7 | Non-shell tool results taken from the recording (Prospero's file tools not ported); shell results rebuilt from raw output | host | report counts both | host-side (a weaker check than little-coder's) |
| 8 | A shell command over its timeout (moved to a background job, notice later) | host | falls back to the recorded result; the report counts it | host-side |
| 9 | A shell command's run time is a clock reading the event's `ms` doesn't give exactly (it can be 1 ms more) | host | the elapsed text from the logged `tool.end` text; the output itself from the spill file | host-side |
| 10 | Not ported: `task` sub-agent, the cycle nudge, the continue nudge after a broken stream, compaction, images | — | a recording with them fails the replay at that point | not needed so far |
