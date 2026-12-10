# R&D-Agent 1.0.0: the world

## Tasks

R&D-Agent's data-science scenario reads `<DS_LOCAL_DATA_PATH>/<competition>/description.md` and the data files
beside it (`scenarios/data_science/example/README.md`: the custom-data route, no Kaggle account). The recording run's
11 tasks are made at image build by `runs/2026-12-10-rd-agent-rec1/make_tasks.py` from scikit-learn's bundled and
generated datasets (iris for the smoke; wine, breast_cancer, digits, diabetes, linnerud, friedman1, imbalanced,
hastie, moons, sparse_regression), each with `train.csv`, `test.csv`, `sample_submission.csv` and a description. The
held-out answers are outside the data path. Fixed splits; `tasks.json` pins every file's sha256. No `eval/` folder:
R&D-Agent's test-set grading (`TestEval`) stays off.

## Code environment and sandbox

R&D-Agent runs the model's `main.py` with its `conda` environment type: a child process using the `kaggle` env's
PATH. In the image that env is a venv with the tabular stack and `conda` is a stand-in answering only `conda run -n
kaggle --no-capture-output env` (no conda, no GPU image). Each trial's container sits on an internal Docker network
whose only peer is a key forwarder to the homeserver's recording proxy (AIDE's `sandbox.sh` / `keyfwd.py`): the
container has a placeholder API key and no route out; `check-sandbox.sh` proves it before the first trial.

## The world log (`mouseion-world.jsonl`)

Everything a request depends on that isn't an earlier reply:

| kind | what | why the copy needs it |
|---|---|---|
| `start` | argv, versions, every setting (DS_RD_SETTING, RD_AGENT_SETTINGS, LLM_SETTINGS) | which paths run |
| `description`, `data_folder` | the task's description and R&D-Agent's description of the data folder | the analysis prompt |
| `env_run` | each command run in the code environment: command, timeout, full stdout (R&D-Agent's path replacement applied), exit code, running time, the files it left (`scores.csv`, `submission.csv` texts), `trace.log`'s openat lines | every evaluator and coder prompt |
| `scores` | pandas' reading of `scores.csv` (to_string, columns, index, NaN check, the ensemble value as numpy prints it) | the score checks and feedback texts |
| `tokens` | LiteLLM's token count of the filter prompt for a stdout (sha256 of the messages) | `filter_redundant_text`'s bound |
| `test_eval` | the sample submission's name, whether the test evaluation is on | the evaluator's checks |
| `evolve_step` | seconds since CoSTEER's develop began, at each step, and its limit | the time check that may stop evolving |
| `embed` | each similarity matrix R&D-Agent computed (numpy) | a check, and numpy's sums |
| `rank`, `rank_pick` | pandas' ranking (to_string) and the picked index | the md5 pick |
| `exec` | each subprocess call | a record |
| `end` | the exception, if any | the run's outcome |

Smoke 1 (`iris__27SqxHa`) predates `description`, `tokens`, `test_eval` and `evolve_step`: its replay reads the
description from `task-descriptions.json` (sha256-pinned by `tasks.json`), the two token counts from a supplement
computed offline with the same `litellm.token_counter` (`recordings/openrouter/iris__27SqxHa.tokens.jsonl`), the
sample submission's name from the data folder, and has no time check.
