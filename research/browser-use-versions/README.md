# browser-use: versions and sources

Research for the Mouseion entry `harnesses/browser-use/1.0.12/` (2026-12-09), from source, offline. Run files:
`runs/2026-12-10-browser-use-rec1/`.

## The version

| Item | Value |
|---|---|
| Package | `browser-use` 1.0.12 on PyPI, released 2026-12-08; GitHub browser-use/browser-use tag `1.0.12` |
| Wheel | `browser_use-1.0.12-py3-none-any.whl`, sha256 `af66ab646bb28658841d8f047b358e3c99f347531ddc81a54fe30c6d61fd48ce` |
| Licence | MIT ("Copyright (c) 2024 Gregor Zunic"); texts quoted here and in the rebuild are browser-use's |
| Python | `requires-python >=3.11`; researched on CPython 3.12.13 |
| Dependencies | 59, `freeze-1.0.12.txt` (`uv pip compile browser-use==1.0.12 --exclude-newer 2026-12-09`, the same set): pydantic-ai-slim 2.66.0 (the agent loop), pydantic 2.14.3, pydantic-core 2.50.4, openai 3.66.0, httpx2 2.18.1 (Pydantic AI's transport), httpx 0.29.0, browser-harness 0.1.16 (the browser daemon and the cell helpers), cdp-use 1.4.5, websockets 15.0.1, regex 2026.12.8 |

## Which agent 1.0 runs

**One agent loop: Pydantic AI's, with browser-use's capabilities** (`agent/loop.py`: `BrowserLoop`, `Compaction`,
`Recording`). The model writes Python; a persistent REPL worker (`repl/worker.py`, a subprocess) runs it against a
browser through browser-harness's daemon. `browser_use/legacy.py` holds only 0.x names that raise an `ImportError` with a
migration hint (`Controller`, `BrowserSession`, `ChatBrowserUse`, …): there is no legacy action-JSON loop left to
record. `Agent(mode=…)` has `default` and `ultrafast`; `ultrafast` adds the accessibility-tree page state (`ax.py`,
`AX_PROMPT`, the `bu` helpers) and is the default only for Browser Use gateway model aliases. With
`ChatOpenAI(model, base_url=…)` the mode is `default`. **Recommendation: record `default`** (what a user of the
library with their own OpenAI-compatible endpoint gets); `ultrafast` is a second entry if wanted (NOTES.md, For the
user).

## How the run is driven (no Harbor)

browser-use is a library, not a terminal agent; Harbor has no adapter and Terminal-Bench is not its world. The
entry records it as a user script runs it (`wrapper.md`): `Agent(task, llm=ChatOpenAI(model, base_url=…),
browser=Browser('chromium', headless=True), use_vision=False).run(max_steps=…)`, a local headless Chromium, tasks on
MiniWoB++ pages served in the container.

## Files

| File | What |
|---|---|
| `prompt-assembly.md`, `system-prompt-1.0.12.txt`, `workspace-message-1.0.12.txt` | the system prompt and the workspace message (the run's path written as `/out/workspace`) |
| `tools-1.0.12.json` | the three tools as sent, in order |
| `request-assembly.md`, `example-request-1.0.12.json` | the body, its key order, history and tool results, reasoning, arguments, the delivery turn |
| `tool-results.md` | the `python` cell's text, errors, timeouts, the output tools and Pydantic AI's end strategy |
| `side-calls.md` | every other request and every outbound connection |
| `compaction.md`, `memory.md` | the summary/checkpoint compaction; what persists within and between runs |
| `wrapper.md` | the run wrapper instead of Harbor: settings, environment, world log |
| `raw-output-cut.md` | decision 32: where the world's raw answers are cut, the serializer's CDP calls, the port estimate |
| `freeze-1.0.12.txt` | the dependency set |

## How the research ran

The wheel and its dependencies in their own scratch directory (`pip download`, then a venv); Python with `-I`.
Only browser-use's own builders ran, never against an endpoint and never with a browser
(`harnesses/browser-use/1.0.12/checks/bu_side.py`): `Agent._build()` as shipped, the agent loop (`loop.run`) and
the judge as shipped, with every non-Unix socket connect raising, httpx2's transport answering from a script, and
the REPL worker replaced by a scripted one whose answers go through the worker's own `clip` and traceback filter and
the parent's own `Repl.call`. That is the pattern of `research/hermes-versions/README.md` (sockets blocked, a mock
transport). No browser was started on this machine.
