# browser-use 1.0.12, recording run 1 (prepared 2026-12-09, not run)

**Goal:** the first recordings of browser-use 1.0.12's own agent, to replay through the rebuild
(`harnesses/browser-use/1.0.12/run.py replay`) for two verdicts: token-identical (every Chat Completions request) and
wire-identical (every request the proxy recorded). Not a scored study: the pages' rewards are noted, nothing is
compared.

**Decisions it follows:** the user's brief for this entry (2026-12-09): browser-use as a Python user runs it,
`Agent(task, llm=ChatOpenAI(model, base_url=…), browser=Browser('chromium', headless=True), use_vision=False)`, a local
headless Chromium (no Browser Use Cloud, no Browser Use gateway), `ANONYMIZED_TELEMETRY=false`; no Harbor and no
Terminal-Bench (browser-use isn't a terminal agent); tasks on pages served inside the container, so the world is
offline and pinned; decision 32 (the replay reads the world's raw answers): the world log below. Open for the user:
`harnesses/browser-use/1.0.12/NOTES.md`, "For the user" (nothing blocks the smoke run).

## Setup

| Item | Value |
|---|---|
| Harness | browser-use 1.0.12 (PyPI wheel, sha256 `af66ab64…`, MIT), its default agent: the Pydantic AI REPL loop (`agent/loop.py`), mode `default` |
| Image | `Dockerfile`: `python:3.12.13-slim-trixie@sha256:229a2c5b…` (2026-12-09); `requirements-lock-py312.txt`: browser-use and its 59 dependencies, hash-checked (pydantic-ai-slim 2.66.0, openai 3.66.0, httpx2 2.18.1, browser-harness 0.1.16, cdp-use 1.4.5); Chromium, fonts-liberation and fonts-dejavu-core from Debian trixie at snapshot.debian.org `20261209T000000Z` (the version lands in `chromium-version.txt`); MiniWoB++ `a7658beb` (v1.1) `miniwob/html`, the archive's sha256 and every file's (`miniwob-html.sha256`) checked; a non-root user |
| Command | `python /opt/mouseion/run_task.py <task>` (the image's entrypoint): starts `serve_miniwob.py` on 127.0.0.1:8000, then `Agent(task, llm=ChatOpenAI('kit.glm-5.3-flash', base_url=<proxy>/r/<id>/v1, api_key=<proxy key>), browser=Browser('chromium', headless=True), use_vision=False, workspace='/out/workspace').run(max_steps=25)`, then `agent.close()` |
| Settings | browser-use's defaults apart from those: `timeout` 1700 s, judge on, mode `default`, no `max_context_chars` (so compaction at 180,000 characters), cell timeout 120 s, no secrets, no allowed domains, no web search; **`reasoning_effort` high** (decision 34, the user, 2026-12-09): browser-use's own setting, `ChatOpenAI(…, reasoning_effort="high")`, from `EFFORT` (default `high` in `record-browser-use.sh`; `EFFORT=` sends none); its judge and compaction calls keep their own `low` |
| Environment | `ANONYMIZED_TELEMETRY=false`, `BROWSER_USE_NO_UPDATE_CHECK=1`, `BROWSER_USE_AUTO_LOGIN=false`, `BH_CHROME_PATH=/usr/bin/chromium`; proxy variables pointing at a dead port with `no_proxy` = loopback and `192.0.2.1` (Chromium's own traffic and cells' `http_get` stay offline); `PYTHONPATH=/opt/mouseion/worker_site` (the worker tap); the key as `OPENAI_API_KEY` through `-e`, never on a command line |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions, not streamed |
| Limits | `max_steps` 25 (`MAX_STEPS`): request 26 is the forced delivery turn; `timeout` 1700 s; a container gets 40 min (`TRIAL_TIMEOUT`), 2 CPUs, 4 GB, `--shm-size 1g` |
| Tasks (`tasks.json`) | `smoke` (`smoke.html`: report a code word), then 10 MiniWoB++ pages: `click-button`, `click-link`, `enter-text`, `click-checkboxes`, `choose-list`, `login-user`, `click-tab-2`, `use-autocomplete`, `navigate-tree`, `email-inbox` |
| Attempts, concurrency | 1 per task, 4 at once (`PARALLEL`) |
| Proxy | the recording service as it is (no translation); browser-use sends nothing outside `/v1/chat/completions` |

**Why MiniWoB++ and how it's served.** The world must be offline and pinned, and the tasks short enough for 25 steps
of a flash model. MiniWoB++ (Farama Foundation, MIT; v1.1) is that: 130 single-page tasks in static HTML and
JavaScript, no server, no network, each with a built-in reward. WebVoyager-style tasks need copies of live sites
(dozens of resources each, logins, cookies; a copy is a snapshot nobody else can check), and their answers are judged
by a model. The ten chosen are text-solvable (no canvas, drawing or drag): clicking, typing, checkboxes, a select,
a login form, tabs, an autocomplete, a tree and an inbox. `serve_miniwob.py` serves the pages as committed plus one
script per task page: the problem seeded by the task name (`Math.seedrandom`; the same problem in every trial and
after a reload), an episode of an hour instead of 10 s, the START cover skipped, and the first episode's reward
posted to `/__reward` (→ `rewards.jsonl`). The model reads the instruction on the page (`#query`) as a MiniWoB agent
does; the task text only says to open the page and follow it. The page shows MiniWoB's own "Last reward" box after
the episode, as it always does.

**Expected in each recording** (from the static rebuild and its offline check against browser-use's own loop):
- `POST /v1/chat/completions` bodies `{"model","stream":false,"messages",["max_completion_tokens"],["reasoning_effort"],"tool_choice","tools"}`,
  compact JSON, raw UTF-8, headers of openai 3.66.0 under Pydantic AI (`User-Agent: pydantic-ai/2.66.0`, the
  `x-stainless-*` set); `messages`: the system prompt, the workspace message (a second `system` message), the task;
  three tools `python`, `finish_from_repl`, `finish` (no `strict`), `tool_choice: "auto"`;
- each reply's calls in order, arguments as Pydantic writes them back (`pydantic_core.to_json`); tool results JSON
  lists or `{"error": …}`; reasoning (`reasoning_content`) sent back, with `""` backfilled where needed;
- request 26 (after 25 steps) the delivery turn: a `DELIVER_NOW` user message, tools narrowed to `finish_from_repl`,
  `finish`, `tool_choice: "required"`;
- after the run the judge: the cached turn (the last request's history + one user message with a content-part list),
  and the separate judge request (`final_result` tool, `required`, effort `low`) only when the cached turn gives no
  verdict;
- compaction (a summary request with `max_completion_tokens` 12000, effort `low`, no tools) only past 180,000
  characters: not expected in 25 steps;
- outside the proxy: nothing (`connects.jsonl` should not exist).

**The world log (decision 32).** `run_task.py` wraps `Repl._call`, `Repl.call` and `loop.check_delivery` and writes
`world.jsonl`: a header (the worker's `INSTALLED` traceback prefixes, the settings) and per REPL call the cell's
whole output file, the raw traceback lines, the worker's one-line errors, value, images, timeout, reattach note, and
the worker's and `Repl.call`'s answers for cross-checking; per delivery check, which linked files exist. The worker
tap (`worker_site/sitecustomize.py`, active only in the REPL worker) writes the raw traceback lines (`tap/exc.jsonl`)
and every browser-harness IPC request and answer (`tap/ipc.jsonl`, Level B of the raw-output cut,
`research/browser-use-versions/raw-output-cut.md`; not read by the replay yet). None of them changes an argument, a
return value or the order of anything browser-use does. **Checked offline** (`check_tap.py`, no browser): the eight
scenarios of the static check run through browser-use's own loop with the tap on the scripted worker, and all eight
replay token- and wire-identical from the tap's `world.jsonl` (2026-12-09):

```
for s in compaction delivery errors main mixed options repairs text; do
  <bu venv>/bin/python -I check_tap.py ../../harnesses/browser-use/1.0.12/checks/bu_side.py <scratch>/$s <scenarios>/$s.json <out>/$s
  .venv/bin/python harnesses/browser-use/1.0.12/run.py replay <out>/$s/recording.jsonl --world <out>/$s/tap-world.jsonl
done
```

**Not pinned:** the cell timeout's clock (`min(120 + grace, time left)`, recorded per cell); whatever the model's
code does with time and randomness inside a cell (its output is recorded).

**Not checked before the run:** the image has not been built; the worker tap and the reward beacon have not run in a
real worker and a real Chromium (Mouseion never starts a browser on the homeserver). The smoke run checks them:
`tap/exc.jsonl` and `tap/ipc.jsonl` exist, `world.jsonl` has a cell per `python` call, `connects.jsonl` doesn't exist.

## The run

```
# on recording-pc, only when the user says the PC is free; the proxy key in ~/.config/mouseion/proxy-key
mkdir -p ~/mouseion/browser-use-rec1 && cd ~/mouseion/browser-use-rec1    # this folder's files
ONLY=smoke JOB=browser-use-1.0.12-smoke ./record-browser-use.sh
./record-browser-use.sh
# then, on the homeserver: copy each trial's world.jsonl next to its recording and replay
.venv/bin/python harnesses/browser-use/1.0.12/run.py replay recordings/<id>.jsonl --world <job>/<id>/world.jsonl
```

Smoke 2026-12-09 on KIT; main 2026-12-09 23:48–23:50 UTC on OpenRouter through `tools/pilot-chain.sh`: 10
MiniWoB++ tasks, all exit 0, 94 requests (the static pages need few steps).

## Results

11 of 11 recordings token- and wire-identical (`manifest.json`; `tools/verify.py` 458 of 458, 2026-12-10).

## Provider change (2026-12-09, the user)

The smoke went through KIT (`kit.glm-5.3-flash`, proxy port 8788, `recordings/`). The main run goes through
OpenRouter on the user's credits instead of waiting for KIT's daily quota: model `z-ai/glm-5.3-flash` (OpenRouter's
default provider routing), the second recording proxy `mouseion-recorder-or` on port 8789 (`proxy/README.md`),
recordings in `recordings/openrouter/`, named `openrouter/<trial>` in the manifest. The record script's defaults
(`PROXY_PORT` 8789, `MOUSEION_MODEL`) say so; `PILOT_PROVIDER=openrouter tools/pilot-chain.sh run mains` runs it.
