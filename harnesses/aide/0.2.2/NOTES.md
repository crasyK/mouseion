# AIDE ML 0.2.2

> **Licence and attribution.** This entry is derived from AIDE (Weco AI) 0.2.2 (MIT; Copyright (c) 2024 Weco AI Ltd). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

First entry of the specialized pilot (`docs/specialized-pilot.md`): a harness whose loop is a **tree search**, not a
conversation. Static rebuild on Fausth **0.7.5**, 2026-12-09. Research: `research/aide-versions/` (start with
`tree-search.md`). Run files: `runs/2026-12-10-aide-rec1/` (not run).

```
# the static check (AIDE's Python: checks/aide-python.sh <dir>; tasks: runs/2026-12-10-aide-rec1/make_tasks.py)
.venv/bin/python harnesses/aide/0.2.2/checks/first_check.py <aide python> <scratch dir> <tasks dir>
# replay a recording with its world log
.venv/bin/python harnesses/aide/0.2.2/run.py replay <recording.jsonl> --world <mouseion-world.jsonl> \
    [--aide-python <py> --data <task data dir>]
```

## Status (2026-12-09)

- **Static check: ALL OK** (17 lines, `checks/first_check.py`): `node.yaml` is what AIDE's own prompt code makes;
  `world_check.py` 102 of 102 (the ports against AIDE's functions); four scenarios run through **AIDE's own loop**
  (sockets blocked, a recording transport, a scripted sandbox, `checks/aide_side.py`) replay token- and
  wire-identical with every request byte-identical, with and without AIDE's Python: `main` 15 of 15 requests (two
  drafts, a debug, three improves, a second debug; extraction retry, black, two code blocks, an exception, an integer
  metric, a timeout, a trimmed non-ASCII output, a review with two calls), `house` 2 of 2 (the run's settings, the
  simple data preview), `crash` 2 of 2 (a text review: AIDE dies with `TypeError`, so does the copy), `retry` 5 of 5
  (500, 429, the 400 tools fallback); a one-byte change in a request, in an execution's output and in a random state
  is each caught.
- **Not recorded.** The run files are ready (`runs/2026-12-10-aide-rec1/README.md`); the image hasn't been built.
- `live` exists but its sandbox refuses to execute (Mouseion never runs model-written code); never run.

## What AIDE sends

Every request is one system message, built afresh from the solution tree, `{"messages":[{"role":"system",…}],
"model":…,"temperature":0.5}` to `$OPENAI_BASE_URL/chat/completions`, not streamed. A step sends a code request
(draft, improve or debug, by the search policy; resent with the same text up to 3 times while the reply has no plan
or no code), runs the script, then sends a review request that adds `tools: [submit_review]` and a `tool_choice`
naming it. Nothing of a reply goes back as a message: the plan, code, output, summary and metric become the node,
and later requests show them as text (the memory of good nodes, the parent's code, a buggy node's output).

## How it maps to Fausth

| AIDE | Fausth 0.7.5 | Runner |
|---|---|---|
| the four request texts | the `node` hook's `with` (`node.yaml`, made by `checks/build_yaml.py`), `${NAME}` host values | `host_values()` |
| choosing the next request (`search_policy`, the operator) | `pre_request` hook `node` → `replace_context {messages: [], system: <text>}`, or `end` after `steps` nodes | `tree.search_policy`, decided when the engine asks for host values |
| plan/code extraction and its retries | `post_response` hook `reply` → `retry` (same request) | `world.py extract` (AIDE's black) or the world log |
| running the script | — (the world) | the world log (`mouseion_aide.py`) |
| the review request | `reply` → `retry` with `request: {tools: [submit_review], tool_choice: required}` | `wire.py` names the function |
| reading the review | `reply` → `modify` (first call) or `end` (AIDE dies); the `submit_review` binding | `tree.review`, `tree.after_append` |
| memory, data preview, packages, timeout | host values | `tree.Journal.summary`, `world.py preview`, `tree.packages`, `tree.naturaldelta` |
| temperature | — (§9.5: sampling is the host's) | `WireConfig` |
| retries, the tools fallback | — | `wire.retried`, `wire.falls_back` |

Runner code the tree search takes: about 170 lines in `tree.py` (node, journal, metric, policy, review) and 120 in
`run.py`'s `Aide` class (the plan, the hooks' handlers). Extraction and the data preview (`world.py`, 175) and the
replay (`Replay`, `World`, 200) are as for any entry.

## Gaps: where Fausth and AIDE part

| # | Gap | Where it stays | Covered |
|---|---|---|---|
| 1 | **The next request is the host's choice.** The search policy, the operator and the node (and so which text, with which values) are decided in the host while the engine fills host values (`host_values()` is called when the `node` hook fires, §2.1); the hook's handler then picks the text the host already chose. The log shows the filled text, not the choice or the node | host (`Aide.next_plan`) | yes (bytes); the choice isn't in the log (SPEC-DIFF A2) |
| 2 | **A request with no user message.** `start: request` (Fausth 0.7.6): the run starts without one; every request is `replace_context` with no messages and `system` | engine, as is | yes |
| 3 | **A named `tool_choice`.** AIDE forces one function by name; §9.5 has `auto`, `none`, `required` | `wire.py` sends `required` as the named form | yes (with one offered tool they mean the same) (A1) |
| 4 | **Code extraction:** fences, `compile()` under Python 3.10, black 24.3.0 twice | `world.py extract` in AIDE's Python, or the code from the world log | yes |
| 5 | **The sandbox.** Running model-written code is the world | the world log (`Interpreter.run`'s return); the copy rebuilds the time line, join, trim, fence | yes, from the log |
| 6 | **Reading the review:** first call only, `json.loads`, a float metric or buggy, crashes on text, a missing key, bad JSON, a flipped `lower_is_better` | `tree.review`, `review_output`; `reply` answers `end` where AIDE dies | yes |
| 7 | **The data preview** (pandas 2.1.4's formatting, a 6,000-character switch) | `world.py preview` with the task's data, or the first recorded request | yes |
| 8 | **Unseeded `random`** (policy coin, which buggy leaf, the package shuffle, backoff jitter) | the launcher logs the state before each step; `tree.rng_from` | yes, from the log (A2's log would show the draws) |
| 9 | Temperature 0.5 on every request | host (`WireConfig`), §9.5 leaves sampling to the host | yes |
| 10 | **Retries:** backoff without limit on 429/5xx/connection; the 400 that names tools resends without them | `wire.py`, replay's model stub | yes (`retry` scenario) |
| 11 | **Deaths:** where AIDE's process raises, the run ends | `reply`'s `end` (`AIDE's process dies here: …`); `same_death` compares class names (3.10 and the runner's Python word some messages differently) | yes |
| 12 | **The report request** (`gpt-4.1` to api.openai.com, or a `TypeError` with any other model) | not sent: `generate_report=False` in the run | not built |
| 13 | **Settings the texts freeze** (`k_fold_validation` 5, `expose_prediction` False, `data_preview` True) | `run.load` refuses others | for the run's settings |
| 14 | Per-stage models (`agent.code.model`, `agent.feedback.model`) | `WireConfig` has one; the run sets both the same | not built for two (A4) |

## For the user

Decisions that change what the entry is; the conservative option is what the files do.

1. **Step budget: `agent.steps=8`** (default 20). Brief: under ~30 minutes per task. 8 steps = the 5 drafts
   plus 3 debug/improve steps, so the run exercises every operator and the policy's coin a few times, not the long
   tail (deep debug chains, a large memory). Recommendation: 8 now; a 20-step run on 2–3 tasks later if the copy
   holds.
2. **`exec.timeout=300`** (default 3600): bounds a trial at about 8 × (5 min + requests); `TRIAL_TIMEOUT` 45 min
   kills the rest. Changes the texts' "within 5 minutes" (a host value, covered).
3. **`generate_report=False`, required.** With the default the last request goes to api.openai.com with the proxy's
   key; with `report.model=kit.…` AIDE crashes before sending. Not a choice so much as a fix; the report request
   stays unbuilt (gap 12).
4. **Tasks:** MLE-bench lite needs a Kaggle account (all 22 competitions via the Kaggle API). The run uses AIDE's two
   examples and nine tasks from scikit-learn's bundled data (`research/aide-versions/README.md`). Recommendation:
   this set; MLE-bench only if you want to give the PC a Kaggle token.
5. **The launcher observes AIDE** (three wrappers that log, change nothing): without the world log a replay can't
   know the random state or an untrimmed output. Alternative: seed `random` (a patch: no longer AIDE as shipped).
   Recommendation: the observers.
6. **Model-written code runs in the container with the network and the proxy key in its environment**, as a Harbor
   agent's shell does. Alternative: `--network` limited to the proxy (needs a Docker network rule on the PC).
   Recommendation: as is for run 1; say if you want it closed.
7. **Dependencies frozen at the release date** (uv `--exclude-newer 2025-11-06`). AIDE's own Dockerfile installs
   `requirements.txt` unpinned (today's openai, pandas, ...), which would change headers, maybe the data preview.
   Recommendation: frozen. Known: torchtext 0.18 declares torch 2.3 (lock: 2.9); scripts that import torchtext fail.
8. **Verify needs AIDE's Python** for the byte-exact preview and code: without it the replay takes both from the
   run (reported as taken). Recommendation: once recorded, `tools/verify.py` replays without it (Mouseion's venv only, as
   for every entry), and the full form (`checks/aide-python.sh` plus `--aide-python --data`) runs once per
   recording and is noted in the run's README. No `manifest.json` yet: it comes with the recordings.

## Licence

AIDE ML is MIT-licensed; `node.yaml`'s texts and the ports in `tree.py` and `world.py` copy its code and text:

```
MIT License

Copyright (c) 2024 Weco AI Ltd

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
