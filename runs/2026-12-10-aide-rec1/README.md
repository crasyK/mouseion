# AIDE ML 0.2.2, recording run 1 (prepared 2026-12-09, not run)

**Goal:** the first recordings of the original AIDE ML 0.2.2, to replay through the rebuild
(`harnesses/aide/0.2.2/run.py replay --world …`) for two verdicts: token-identical (every chat request) and
wire-identical (the whole request sequence, resends included). Not a scored study: scores are noted, nothing is
compared. First entry of the specialized pilot (`docs/specialized-pilot.md`).

**Decisions for the user** (`harnesses/aide/0.2.2/NOTES.md`, "For the user"): the step budget, the timeout, the
task set, the launcher's observers, the container's network. The files take the conservative option of each.

## Setup

| Item | Value |
|---|---|
| Harness | AIDE ML `aideml` 0.2.2 (wheel sha256 `cdb70422…afce5`), started as `aide data_dir=… goal=… eval=…` through `mouseion_aide.py` (here; in the image at `/opt/mouseion/`): `aide.run.run` plus three observers that write the world log, nothing changed |
| No Harbor | AIDE isn't a terminal agent; one Docker container per trial (`Dockerfile`, `research/aide-versions/wrapper.md`) |
| Image | `python:3.10-slim@sha256:6ff50646…` + `requirements-lock-py310.txt` (237 packages, hash-checked; resolved for 2025-11-06: openai 2.7.1, httpx 0.28.1, black 24.3.0, pandas 2.1.4, torch 2.9.0+cpu); tag `mouseion/aide:0.2.2-rec1`, built by `record-aide.sh` if missing; its id goes to `image.txt` |
| Model | `kit.glm-5.3-flash` for code and review (`agent.code.model`, `agent.feedback.model`), Chat Completions through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1` (`OPENAI_BASE_URL`) |
| Key | **not in AIDE's container** (decision 34): `OPENAI_API_KEY` there is the placeholder `mouseion-sandbox-no-key`; the key (`MOUSEION_PROXY_KEY`, else `~/.config/mouseion/proxy-key` on the PC) goes by name only to the key forwarder (below) |
| Sandbox | decision 34, below: AIDE's container, and with it every script the model writes, on an internal Docker network whose only way out is the key forwarder to the recording proxy |
| Reasoning | none sent: AIDE 0.2.2 has no effort setting (its `query` passes only model, temperature and max tokens; `agent.code`/`agent.feedback` hold only `model` and `temp`), so decision 34's "high everywhere" can't reach AIDE's wire without changing AIDE; recorded without, as fx was (decision 11). Temperature 0.5 on every request, AIDE's default |
| Settings | AIDE's defaults except `agent.steps=8` (default 20), `exec.timeout=300` (default 3600), `generate_report=False` (the report would go to api.openai.com with the key: `research/aide-versions/side-calls.md`), logs and workspaces under `/out` |
| Tasks | 1 smoke + 10 (`make_tasks.py`, built into the image, pinned by `tasks.json`; below) |
| Concurrency, limits | 4 trials at once (`PARALLEL`), 4 CPUs and 8 GB each, 45 minutes per trial (`TRIAL_TIMEOUT`) |
| World log | `<trial>/mouseion-world.jsonl`: task and settings, input-file manifest, `random`'s state before each step, every script run as `Interpreter.run` returned it, the end |
| Out | `~/mouseion/aide/jobs/<job>/<trial>/` on the PC: `mouseion-world.jsonl`, `aide.out`, `logs/` (journal.json, best_solution.py), `workspaces/`, `trial.json`; recordings on the homeserver as `recordings/<trial>.jsonl` |

## Sandbox (decision 34)

The user's decision 34 (2026-12-09): the code the model writes runs without the proxy key and with no network except
the recording proxy. AIDE runs that code in a child process of its own container (`Interpreter`, a
`multiprocessing.Process` forked from AIDE), so the whole container is the sandbox:

- **Network:** each trial runs on `mouseion-aide-sbx`, a Docker network created with `--internal` (no gateway: no
  route to the internet, the LAN, the tailnet or the PC itself) and `--dns 0.0.0.0` (no outside names). Its one other
  member is the **key forwarder** (`keyfwd.py`, one container per job, `mouseion-aide-fwd-<job>`, alias `proxy`, in
  AIDE's own image, stdlib only), which is also on Docker's default bridge and forwards every request to
  `192.0.2.1:8788` and nowhere else. AIDE's base URL is `http://proxy:8788/r/<trial>/v1`.
- **Key:** AIDE's container gets the placeholder `OPENAI_API_KEY=mouseion-sandbox-no-key`; the forwarder replaces
  the `Authorization` header with the proxy key and sets `Host` to the proxy's (so the recording's headers are a
  direct connection's); method, path, body and the other headers pass byte for byte, and no header is added.
  The model's scripts can still send requests to the recording proxy through the forwarder (they'd be recorded under
  the trial's id), and nothing else.
- **Check** (`check-sandbox.sh`, run by `record-aide.sh` before the first trial of every job; `sandbox-check.txt` in
  the job; the job stops if it fails): a container with exactly the trials' flags must fail TCP to 1.1.1.1:443,
  8.8.8.8:53, a Google address, the recording proxy directly, the Spark and the Docker bridge's gateway, fail to
  resolve pypi.org and github.com, and get the recording proxy's own 404 for `GET http://proxy:8788/mouseion-sandbox-check`
  (a path the proxy answers itself: no KIT request). Its environment and every readable file (image, `/tasks`, a
  mounted `/out`) are piped to the host, where `grep -c -F` counts the key: 0 required, and a positive control (the
  key planted in the environment) must count 1, so the zero means something. The key is never printed. After each
  trial its output folder is searched the same way (`trial.json`: `key_in_out`).

## Tasks

| Task | Data | Why |
|---|---|---|
| **iris** (smoke) | `load_iris`, 112/38 rows | tiny and fast; every operator still runs |
| house_prices | AIDE's example (Ames, 1,460 rows, 79 columns, a description `.txt`) | AIDE's own task; the preview's simple form; a text file over 30 lines left out |
| bitcoin_price | AIDE's example (`BTC-USD.csv`) | AIDE's own task; a time series with no test file |
| wine | `load_wine` | small multi-class |
| breast_cancer | `load_breast_cancer` | binary, ROC AUC (probabilities) |
| digits | `load_digits` | 64 columns: the simple preview |
| diabetes | `load_diabetes` | regression, lower is better |
| linnerud | `load_linnerud` | 20 rows, three targets: fragile cross-validation, likely bugs and debug steps |
| friedman1 | `make_friedman1` (seed 0) | synthetic regression |
| imbalanced | `make_classification` 90/10 (seed 0) | F1 on a rare class |
| hastie | `make_hastie_10_2` (seed 0) | larger binary set |

No task needs an account or a download (MLE-bench lite needs Kaggle credentials: `research/aide-versions/README.md`).

## How to run (on the PC, only when the user says it's free)

```
mkdir -p ~/mouseion/aide-rec1 && scp <this folder's files> recording-pc:~/mouseion/aide-rec1/
cd ~/mouseion/aide-rec1
ONLY=iris STEPS=2 JOB=aide-0.2.2-smoke ./record-aide.sh   # smoke: builds the image, 2 steps
./record-aide.sh                                          # the 10 tasks, 4 at a time
```

The script pauses `fast`, keeps Windows awake, and undoes both on exit. Expected time per trial: 8 steps of 2–4
requests each plus scripts of seconds; under 30 minutes unless KIT is slow (the trial is killed at 45).

## How to replay

Copy each trial's `mouseion-world.jsonl` next to its recording, then, on the homeserver:

```
.venv/bin/python harnesses/aide/0.2.2/run.py replay recordings/<trial>.jsonl --world <trial>/mouseion-world.jsonl
# full form: AIDE's own black and pandas rebuild the code and the data preview
harnesses/aide/0.2.2/checks/aide-python.sh <dir>
.venv/bin/python harnesses/aide/0.2.2/run.py replay recordings/<trial>.jsonl --world <trial>/mouseion-world.jsonl \
    --aide-python <dir>/bin/python --data <tasks dir>/<task>/data
```

The tasks directory comes from `make_tasks.py <aide example_tasks dir> <out>`; its `tasks.json` must equal this one.
A `manifest.json` for `tools/verify.py` comes with the recordings.

## The run

Smoke 2026-12-09 on KIT (`iris`); main 2026-12-09 23:08–23:48 UTC on OpenRouter (`z-ai/glm-5.3-flash`) through
`tools/pilot-chain.sh` (PILOT_PROVIDER=openrouter): 10 tasks, all exit 0, 160 requests. The sandbox check passed
(no route to either proxy or anything else; the forwarder reaches port 8789).

## Results

11 of 11 recordings token- and wire-identical (`manifest.json`; `tools/verify.py` 458 of 458, 2026-12-10).

## Provider change (2026-12-09, the user)

The smoke went through KIT (`kit.glm-5.3-flash`, proxy port 8788, `recordings/`). The main run goes through
OpenRouter on the user's credits instead of waiting for KIT's daily quota: model `z-ai/glm-5.3-flash` (OpenRouter's
default provider routing), the second recording proxy `mouseion-recorder-or` on port 8789 (`proxy/README.md`),
recordings in `recordings/openrouter/`, named `openrouter/<trial>` in the manifest. The record script's defaults
(`PROXY_PORT` 8789, `MOUSEION_MODEL`) say so; `PILOT_PROVIDER=openrouter tools/pilot-chain.sh run mains` runs it.
