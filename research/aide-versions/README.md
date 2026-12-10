# AIDE ML 0.2.2: research for the Mouseion entry

First entry of the specialized pilot (`docs/specialized-pilot.md`, the user's decision 33). Research from source,
offline, 2026-12-09. Nothing was run against an endpoint; AIDE's own code ran only with sockets blocked, a recording
transport and a scripted sandbox (`harnesses/aide/0.2.2/checks/aide_side.py`).

| File | What |
|---|---|
| `README.md` | sources, versions, licence, how it is started headless, the drivers, the task set |
| `tree-search.md` | **the new pattern**: how each request is built from the solution tree, the operators, the review, the node choice, randomness, where the world is cut |
| `prompt-assembly.md`, `system-prompt-0.2.2-{draft,improve,debug,review}.txt` | the four request texts (AIDE's own bytes from the `main` scenario) and every value in them |
| `tools-0.2.2.json` | the one function (`submit_review`) and the `tool_choice` naming it, as sent |
| `request-assembly.md`, `example-request-0.2.2.json`, `example-review-request-0.2.2.json`, `example-headers-0.2.2.json` | the body, key order, parameters, headers (key masked); what is read from the answer |
| `tool-results.md` | the script's run as the model sees it: chunks, the time line, the trim, the fence (AIDE has no tools in the coding sense) |
| `side-calls.md` | retries, the tool fallback, the final report call (off in the run, and why it must be) |
| `compaction.md`, `memory.md` | no compaction (no conversation); the memory section and the journal |
| `wrapper.md` | in place of `harbor.md`: no Harbor; the container, the launcher's world log, the run's settings |

## Sources and versions

| Item | Value |
|---|---|
| Harness | AIDE ML (Weco AI), `aideml` **0.2.2** |
| PyPI wheel | `aideml-0.2.2-py3-none-any.whl`, sha256 `cdb7042207fc6e4ad15a29f45ccfb0015e1fe7c510e0fab8656e4df7163afce5` (uploaded 2025-11-05) |
| GitHub | `WecoAI/aideml`, tag `v0.2.2` = commit `6568c8bc27af51fe90ac83cdc87eb59512e4f527` (committed 2025-09-23); the wheel's `aide/` equals the tag's except `webui/style.css` (not in the wheel); `main` is 13 commits ahead (not used) |
| Licence | MIT, "Copyright (c) 2024 Weco AI Ltd" (`LICENSE`; quoted in the entry's NOTES.md) |
| Python | AIDE's Dockerfile: `python:3.10-slim`; `python_requires >=3.10` |
| Dependencies | `install_requires` is the whole `requirements.txt`: AIDE's own (black 24.3.0, humanize 4.8.0, pandas 2.1.4, numpy 1.26.2, `openai>=1.69.0`, ...) and ~60 packages "the agent might need" (torch, transformers, lightgbm, ...). Frozen for the run as uv resolved them **as of the release date** (`--exclude-newer 2025-11-06`, Python 3.10, PyTorch's CPU index): `runs/2026-12-10-aide-rec1/requirements-lock-py310.txt`, 237 packages with hashes; **openai 2.7.1, httpx 0.28.1**, anthropic 0.72.0, torch 2.9.0+cpu (torchtext 0.18.0 declares torch 2.3; AIDE never imports it) |
| Size | 3,305 lines of Python (`agent.py` 339, `interpreter.py` 311, `backend/` 662, `journal.py` 192, `run.py` 149, `utils/` ~850, webui 616) |

Downloads (untrusted, their own directory): `<scratchpad>/aide/dl/` (the wheel), `<scratchpad>/aide/git/aideml/`
(the tag, depth 50). Scratch venv for the drivers: `harnesses/aide/0.2.2/checks/aide-python.sh <dir>` (Python 3.10,
aideml without dependencies, the builders' dependencies at the lock's versions; no torch).

## How it starts headless

`aide data_dir=… goal=… eval=…` (console script `aide = aide.run:run`). The overrides are OmegaConf dot-list
arguments on top of `aide/utils/config.yaml`, **parsed YAML-typed**: `goal=Metric: accuracy` becomes a dict, `goal=a #
b` becomes `a`, `goal=123` an int (checked; `make_tasks.py` asserts every goal and eval survives). `data_dir` is
copied into `workspaces/<n>-<name>/input` (archives extracted), `working/` is created; `logs/<n>-<name>/` gets
`journal.json`, `config.yaml`, `tree_plot.html` and `best_solution.py` after every step. The run is
`agent.steps` (20) steps, each one node; then, with `generate_report: True` (the default), one report request.
`rich.live.Live(screen=True)` draws the tree; without a terminal it draws nothing.

**The endpoint.** `backend.determine_provider`: `gpt-*`, `o<n>[-*]`, `codex-mini-latest` → openai; `claude-*` →
anthropic; `gemini-*` → gemini; **any other name → openai when `OPENAI_BASE_URL` is set**, else openrouter. In
`backend_openai.query` a model that isn't `^(gpt-|o\d-|codex-mini-latest$)` with `OPENAI_BASE_URL` set goes to
**Chat Completions** at that URL (`OpenAI(api_key=$OPENAI_API_KEY, base_url=$OPENAI_BASE_URL, max_retries=0)`);
an OpenAI name goes to the **Responses API at `https://api.openai.com/v1`, hard-coded**, whatever `OPENAI_BASE_URL`
says. The defaults are `agent.code.model: o4-mini`, `agent.feedback.model: gpt-4.1-mini`, `report.model: gpt-4.1`:
all three must be overridden (or the report switched off) or AIDE sends to OpenAI with the proxy's key
(`side-calls.md`). With `kit.glm-5.3-flash` for code and feedback, every request is a Chat Completions call to the
proxy. AIDE sends no reasoning effort and no `max_tokens`; `temperature` 0.5 (both stages' default).

## The drivers (harnesses/aide/0.2.2/checks/)

| Script | Runs in | What |
|---|---|---|
| `aide_side.py` | AIDE's Python | AIDE's whole loop (`aide.run.run` through the run's launcher `mouseion_aide.py`, so the world log is made too) with every socket connect failing, httpx's transport recording each request and answering from a scenario, `Interpreter.run` returning the scenario's sandbox answers (nothing executes), `random` seeded and backoff's sleeps skipped. Writes the requests, a recording in the proxy's format, the world log and AIDE's `journal.json` |
| `scenarios.py` | any | four scenarios: `main` (7 steps, 2 drafts: extraction retry, black, two blocks, exception, buggy review, integer metric, timeout, long non-ASCII output, two calls; the policy drafts, debugs and improves), `house` (the run's settings, the simple data preview), `crash` (review answered with text), `retry` (500, 429, a 400 naming tools) |
| `build_yaml.py` | AIDE's Python | `node.yaml`: AIDE's four texts made by its own `_draft`, `_improve`, `_debug`, `parse_exec_result` with a sentinel per value |
| `world_check.py` | AIDE's Python | the ports against AIDE's functions: the data preview of all 11 tasks, 24 reply shapes, naturaldelta, trim, compile, time line, search policy and shuffle on 300 random trees, the memory summary |
| `first_check.py` | Mouseion's venv | all of the above, the replays, three one-byte changes (`NOTES.md`, "Static check") |
| `report_probe.py` (scratch only) | AIDE's Python | the report path: `gpt-4.1` → two `POST https://api.openai.com/v1/responses`; `kit.glm-5.3-flash` → `TypeError: Completions.create() got an unexpected keyword argument 'max_output_tokens'` before any request |

## The task set (runs/2026-12-10-aide-rec1/make_tasks.py)

**MLE-bench lite is out:** its 22 "low complexity" competitions (158 GB) are all Kaggle competitions, downloaded
and prepared with the Kaggle API and the user's credentials (`mlebench prepare --lite`; the repo's README, read
2026-12-09). None needs no account. So the run uses AIDE's own two examples and scikit-learn 1.5.0's bundled data
(shipped inside the wheel: no download), split into Kaggle-like `train.csv` / `test.csv` / `sample_submission.csv`
with fixed seeds, the held-out answers outside `data_dir`:

| Task | Source | Kind | Rows (train) | Eval |
|---|---|---|---|---|
| **iris** (smoke) | `load_iris` | 3 classes, names | 112 | accuracy |
| house_prices | AIDE's example (Kaggle's Ames data as AIDE ships it) | regression, 79 columns | 1,460 | RMSE of logs |
| bitcoin_price | AIDE's example (`BTC-USD.csv`, no split: AIDE's own task) | time series | 499 | RMSE of logs |
| wine | `load_wine` | 3 classes | 133 | accuracy |
| breast_cancer | `load_breast_cancer` | binary, probability | 426 | ROC AUC |
| digits | `load_digits` | 10 classes, 64 pixels | 1,347 | accuracy |
| diabetes | `load_diabetes` | regression | 331 | RMSE |
| linnerud | `load_linnerud` | 3-target regression, 20 rows | 15 | MAE |
| friedman1 | `make_friedman1` (seed 0) | regression, synthetic | 1,500 | RMSE |
| imbalanced | `make_classification` (90/10, seed 0) | binary, rare class | 2,250 | F1 |
| hastie | `make_hastie_10_2` (seed 0) | binary | 3,000 | accuracy |

Why these: no account and no download (the image builds them; `tasks.json` pins every file's sha256), small enough
that a script runs in seconds on the PC's CPU, and varied where AIDE's text changes: the data preview's detailed
form (most) and its simple form over 6,000 characters (house_prices, digits), a `.txt` file over 30 lines left out
(house_prices), regression and classification metrics (lower/higher is better, which the review reports), a time
series without a test file (bitcoin), a tiny set where cross-validation is fragile (linnerud), class imbalance.
