# ChatDev 2.2.0: research

Batch 4 of specialized round 2 (decision 35, `docs/specialized-round2.md`; the user chose ChatDev 2.0 over MetaGPT),
the multi-agent role system. The rebuild is `harnesses/chatdev/2.2.0/`, the recording run
`runs/2026-12-10-chatdev-rec1/`.

## Sources and version

| Item | Value |
|---|---|
| Release | github.com/OpenBMB/ChatDev, tag `v2.2.0` (2026-03-23, the latest release on 2026-12-10; `main` is 50 commits ahead, unreleased), commit `3c72d860d2553f05129b7dff0fd4efdde5b01d2f`; tarball `archive/refs/tags/v2.2.0.tar.gz` sha256 `1b99bb7e25549834b746dbcb8b22eb6902362b263dec67791303c0e53da56a6d` |
| What it is | "ChatDev 2.0 (DevAll)": the 2023 ChatDev's company of role agents rebuilt as a general workflow engine. A YAML graph of nodes (agent, literal, passthrough, loop counter, python, subgraph, …) and edges (conditions, context rules) that a scheduler runs; `yaml_instance/ChatDev_v1.yaml` is the original software company as such a graph. Not on PyPI (pyproject name `DevAll`, Python 3.12) |
| Licence | Apache License 2.0 (the repository's LICENSE). The copy quotes the workflow file, the role prompts, the tool schemas and the texts under it (`harnesses/chatdev/2.2.0/NOTES.md`) |
| How it is meant to run | `python run.py --path yaml_instance/ChatDev_v1.yaml --name <name>`, the task typed on stdin; `${BASE_URL}` and `${API_KEY}` from the environment (the workflow's `vars`); every agent node `provider: openai, name: gpt-4o`. Also a FastAPI server with a web console (`server/`), not used |
| Dependencies | `uv.lock` at the tag: openai 2.26.0, httpx 0.28.1, pydantic 2.12.5, tenacity 9.1.4, PyYAML 6.0.3 (the run's image: `runs/2026-12-10-chatdev-rec1/requirements-lock-py312.txt`, the lock exported less pycairo/rlpycairo and ddgs/primp, plus uv 0.10.12) |
| Harbor | none: ChatDev is a workflow runner, not a terminal agent (`world.md`) |

## The workflow (ChatDev_v1)

26 nodes: 9 agents, 9 literal prompts, 5 loop counters, 3 passthrough (USER, PSEUDO, FINAL); 4 cycles, the test cycle with one nested in it. The order the
scheduler finds (`graph.md`): USER and the coding prompt → **Programmer Coding** → the code-complete cycle (Programmer
Code Complete, up to 5 rounds) → the code-review cycle (Code Reviewer ⇄ Programmer Code Review, up to 10) → the test
cycle (Software Test Engineer runs the program, Programmer Test Error Summary, Programmer Test Modification; 3 rounds
of up to 5) → the manual cycle (Chief Product Officer writes manual.md, Chief Executive Officer checks it, 1 round) →
FINAL. Agents leave a cycle by writing `<INFO> Finished` (or `<INFO> FINISHED`, the edges' keyword conditions).

Each agent node's execution is one tool loop: system prompt (the role) + the node's input queue → the model, its
calls run, again, until a reply without calls or 50 rounds. Seven agents have the 11 tools (uv's three and eight file
tools), Code Reviewer and Programmer Test Error Summary the 7 read-only ones.

## Files

| File | What |
|---|---|
| `graph.md` | the scheduler: cycles, layers, triggers, edges (conditions, carried messages, context rules), what each node kind does, the threads of a layer |
| `prompt-assembly.md`, `system-prompts-2.2.0.txt` | the nine role prompts (the workflow's `vars` filled in), the literal prompts, what an agent's conversation is |
| `tools-2.2.0.json` | the eleven tools as sent (ToolManager.get_tool_specs, ToolSpec.to_openai_dict) |
| `request-assembly.md`, `example-request-2.2.0.json` | the Responses API body, key order, the timeline, reasoning sent back, retries and the chat fallback |
| `tool-results.md` | how a result reaches the model; the uv tools' dicts, errors, the loop limit |
| `memory.md` | context windows and what's restored; no compaction, no memory store, no side calls |
| `world.md` | the world (ChatDev's own workspace and uv), where it is cut, the launcher, the sandbox |

## How the research was done

From the tarball, offline. ChatDev itself (its loader, scheduler, executors, provider and tools) ran only in the
static check: the recording run's launcher in a venv made from the lock (`uv sync --frozen --python 3.12
--no-install-package pycairo --no-install-package rlpycairo`), with every non-loopback connection refused, against
a scripted stand-in model (`harnesses/chatdev/2.2.0/checks/chatdev_stub.py`) behind Mouseion's test recorder.
