# DR Tulu 2's client: versions and source

| | |
|---|---|
| Repository | `allenai/dr-tulu2` (Apache-2.0, © 2026 Allen Institute for AI) |
| Pinned commit | `9ef5fd0db83cdd7b2c69f9670bd4bfc9e39c8c0a` (main, 2026-12-03 15:20 −08:00) |
| What we rebuild | the evaluation client `drtulu2-client/drtulu2/eval/generate.py` with its environment `drtulu2/environment.py` (`BrowseCompEnvironment`, a Verifiers `StatefulToolEnv`) on the BrowseComp-Plus config `drtulu2/configs/browsecomp-plus.json` |
| Dependencies (lock of the client's Dockerfile) | prime-rl fork `goncalorafaria/prime-rl@171c669da` (prime-rl 0.7.0, prime-rl-configs 0.4.0), Verifiers 0.2.2.dev49 (submodule `f646beb`), renderers 0.1.9.dev10, openai 2.54.0, literegistry-tool-client; Python 3.12.16 |
| Image | `mouseion/drtulu2:9ef5fd0`, built on the PC from the unchanged `drtulu2-client/Dockerfile` (sha256 `9b8b9a452fb5…`, 1.38 GB) |
| Prompts | `drtulu2/prompts/prompt.json` (system message; tuned for DR Tulu 2's own 4B model), the tool descriptions in `environment.py` and `webterminal_config.py` |

## What the client is

`generate.py` reads questions, writes a run folder and calls prime-rl's evaluation loop with one Verifiers
environment. A rollout is a plain tool loop: system prompt + question; the model calls `search` and `webterminal`
(any number per reply, run in order); each tool message may carry budget notices; the rollout ends on a reply without
calls, at the tool budget, the turn limit, the output-token budget, an overlong prompt or an error. A failed rollout
(a model error) is run again, up to three attempts. There is no planner, no sub-agent, no compaction, no memory and
no side call: the training produced a model that drives the loop itself.

Files here:
- `prompt-assembly.md`: the system prompt, the user message, the tool descriptions.
- `request-assembly.md`: the endpoint, the client swap, the body and its key order, sampling, headers, retries.
- `tool-results.md`: how each tool message is written, the budget notices, the error texts.
- `side-calls.md`, `compaction.md`, `memory.md`: none.
- `wrapper.md`: `drtulu_run.py`, the launcher, and what it changes.
- `world.md`: DR Tulu's search-and-terminal service over BrowseComp-Plus, the corpus, the world log.
- `system-prompt-9ef5fd0.txt`, `tools-9ef5fd0.json`, `example-request-9ef5fd0.json`, `example-headers-9ef5fd0.json`:
  from the smoke's first request (`smoke__MwZfQPB`, seq 1).
