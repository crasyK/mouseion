# R&D-Agent 1.0.0, recording run 1 (2026-12-10)

Specialized round 3 (decision 39). The original R&D-Agent (`rdagent data_science --competition <task> --loop-n 2`,
PyPI `rdagent` 1.0.0) on scikit-learn datasets in the custom-data scenario, recorded through the homeserver's
OpenRouter proxy (`z-ai/glm-5.3-flash`, effort high; embeddings `openai/text-embedding-3-small`), replayed by
`harnesses/rd-agent/1.0.0/run.py`.

## Setup

| File | What |
|---|---|
| `Dockerfile`, `requirements-lock-py311.txt`, `kenv-lock-py311.txt` | R&D-Agent 1.0.0 with its dependencies as resolved the day after the release (hashed); the code environment (a venv as the `kaggle` env behind a `conda` stand-in); `strace` |
| `make_tasks.py`, `tasks.json`, `task-descriptions.json` | the 11 tasks made at build from scikit-learn's datasets (iris for the smoke; wine, breast_cancer, digits, diabetes, linnerud, friedman1, imbalanced, hastie, moons, sparse_regression), sha256-pinned; the descriptions (smoke 1's replay reads iris's) |
| `mouseion_rd-agent.py` | the launcher: R&D-Agent's CLI plus observers writing the world log (`research/rd-agent-versions/world.md`) |
| `sandbox.sh`, `keyfwd.py`, `check-sandbox.sh` | AIDE's sandbox: an internal Docker network, a placeholder key, a key forwarder to the proxy as the only peer; proven before each job |
| `record-rd-agent.sh` | the job: one container per trial (3 CPUs, 6 GB, 60 minutes), 3 at a time |
| `budget_guard.py` | the spending guard (on the homeserver): a trial whose recording passes $0.18 is stopped (none was) |

Settings: R&D-Agent's defaults except the models, the custom-data scenario, the `conda` code environment,
`DS_CODER_MAX_LOOP=3` (default 10), `DS_RUNNER_MAX_LOOP=1` (default 3), `--loop-n 2`, and
`LITELLM_LOCAL_MODEL_COST_MAP=True`. The model's code runs only on the gaming PC inside the trial's container.

## The run

```bash
# on recording-pc (~/mouseion/rd-agent/run holds this folder's files)
ONLY=iris JOB=rd-agent-1.0.0-smoke ./record-rd-agent.sh     # smoke 1 (the first image)
ONLY=iris JOB=rd-agent-1.0.0-smoke2 ./record-rd-agent.sh    # smoke 2 (the image with every observer)
./record-rd-agent.sh                                        # the 10 tasks
# on the homeserver
python3 budget_guard.py --job rd-agent-1.0.0-rec1 --cap 0.18
.venv/bin/python harnesses/rd-agent/1.0.0/run.py replay recordings/openrouter/<id>.jsonl --world recordings/openrouter/<id>.world.jsonl
python3 tools/verify.py --run rd-agent-rec1
```

## Results

| Trial | Requests | R&D-Agent's run | Replay |
|---|---|---|---|
| smoke 1 `iris__27SqxHa` | 27 (19 chat, 8 embeddings) | two loops, ended without an error | **TOKEN-IDENTICAL, WIRE-IDENTICAL**, 27 of 27 byte-identical (with `--tokens`: the two token counts this early world log lacks, computed offline with LiteLLM 1.102.1's `token_counter`) |
| smoke 2 `iris__0Y4HYXP` | 10 chat | RuntimeError "Failed to create chat completion after 10 retries.": the proxy stopped at 15:11:42 UTC during call 10's answer; R&D-Agent's next tries were refused | **TOKEN-IDENTICAL AS FAR AS RECORDED, WIRE-IDENTICAL AS FAR AS RECORDED**, 10 of 10 byte-identical (one parse retry inside: call 6) |
| first job `rd-agent-1.0.0-rec1` | — | started 16:12 CET; every trial's requests refused (the proxy was down), stopped by hand at 16:14 | none recorded (manifest: `unrecorded`) |
| wine `wine__ve9BveQ` | 22 | two loops, no error | **TOKEN-, WIRE-IDENTICAL**, 22 of 22 byte-identical |
| breast_cancer `breast_cancer__9N2PjCj` | 24 | two loops, no error | **identical**, 24 of 24 |
| digits `digits__EtZndZc` | 25 | two loops, no error; a 25,000-character stdout went to R&D-Agent's LLM stdout filter (one call), hypotheses retried once by wait_retry (names not aligned) | **identical**, 25 of 25 |
| diabetes `diabetes__S7SsP30` | 24 | two loops, no error | **identical**, 24 of 24 |
| linnerud `linnerud__cp1ALwx` | 21 | two loops, no error | **identical**, 21 of 21 |
| friedman1 `friedman1__IJFn0JM` | 21 | two loops, no error | **identical**, 21 of 21 |
| imbalanced `imbalanced__Q0mEBO8` | 21 | two loops, no error | **identical**, 21 of 21 |
| hastie `hastie__lAeblPZ` | 29 | two loops, no error | **identical**, 29 of 29 |
| moons `moons__ag99BEK` | 25 | two loops, no error | **identical**, 25 of 25 |
| sparse_regression `sparse_regression__7fEb2yQ` | 21 | two loops, no error | **identical**, 21 of 21 |

The 10 tasks: job `rd-agent-1.0.0-rec1b` (16:31–17:29 CET), 3 at a time; the guard stopped none. `tools/verify.py --run
rd-agent-rec1`: **12 of 12 as expected** (11 token- and wire-identical, smoke 2 identical as far as recorded); 270
requests, every one byte-identical.

Spend: **$0.50** (OpenRouter's `usage.cost` in the recordings: smoke 1 $0.042, smoke 2 $0.019, tasks $0.033–0.058
each).

## For the user

- **The recording proxies were down 15:11–15:31 local.** The DB-GPT agent's `pkill -f "recorder.py --listen
  127.0.0.1"` (meant for its own test recorder) stopped both shared proxies; it restarted them. Smoke 2 ended inside
  that window (recorded as far as it got) and the first task job's trials recorded nothing; the tasks were recorded
  again afterwards. Other jobs running then may have been hit too.
- **Short loop budget.** `DS_CODER_MAX_LOOP=3` (default 10), `DS_RUNNER_MAX_LOOP=1` (default 3, so the runner's
  debugging step with its chat session is never reached), two loops per task: what keeps a trial well under $0.20.
  The alternative is R&D-Agent's defaults with a time budget (its usual `--timeout`), far costlier.
- **No conda, no Kaggle image.** R&D-Agent's `conda` environment type runs the model's code in a venv behind a
  stand-in `conda` that answers only the PATH question; Docker-in-Docker (its default) was avoided.
- **GLM and output limits.** R&D-Agent sends no `max_tokens`; replies cut at the provider's limit are continued by
  R&D-Agent itself (up to 6 parts), as recorded.
