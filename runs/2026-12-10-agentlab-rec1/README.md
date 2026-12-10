# AgentLab 0.4.2 (GenericAgent), recording run 1 (2026-12-10)

**Goal:** the first recordings of AgentLab's GenericAgent, replayed through the rebuild
(`harnesses/agentlab/0.4.2/run.py replay`) for two verdicts: token-identical and wire-identical. Not a scored study:
the rewards are noted, nothing is compared.

**Decisions it follows:** the brief `docs/briefs/specialized-round2-entry.md` (batch 2, decision 35): AgentLab as a
study runs it (`ExpArgs`, GenericAgent with `FLAGS_GPT_4o` after `set_benchmark(miniwob)`, the self-hosted `vllm`
backend via `VLLM_API_URL`), BrowserGym MiniWoB++ text/AXTree only, smoke + 10 tasks, the browser-use world reused;
decision 32: the world log is taken where AgentLab's code begins (`GenericAgent.obs_preprocessor`).

## Setup

| Item | Value |
|---|---|
| Harness | AgentLab 0.4.2 (PyPI wheel sha256 `82de01c9…`, Apache-2.0), GenericAgent, `max_retry` 4 |
| Image | `Dockerfile`: `python:3.12.13-slim-bookworm@sha256:4766d8b5…` (bookworm: Playwright 1.44's Chromium build 1117 wants Debian 12 packages, from snapshot.debian.org `20261210T000000Z`); `requirements-lock-py312.txt` (uv, 243 packages hash-locked, CPU torch, exclude-newer 2026-12-10); git; tiktoken's cl100k cache; MiniWoB++ `7fd85d71` (archive sha256 `89cc878f…`, 361 files in `miniwob-html.sha256`) via `MINIWOB_URL=file://…`; image `mouseion/agentlab:0.4.2-rec1`, 5.2 GB |
| Command | `record-agentlab.sh` → per task a container running `run_task.py <task> <seed>`: the benchmark's `EnvArgs` for that task and seed, `ExpArgs(agent_args, env_args).run()` |
| Tap | `run_task.py` patches `GenericAgent.obs_preprocessor` (the raw obs and AgentLab's own texts), `StepInfo.from_reset`/`from_step` (rewards, ends), `MainPrompt._parse_answer` (parses) into `/out/world.jsonl` |
| Environment | `HF_HUB_OFFLINE=1`; proxy variables to a dead port plus a socket guard (egress only to the recording proxy; `connects.jsonl` would list anything else, none was written); the key as `VLLM_API_KEY` through `-e` |
| Model | `z-ai/glm-5.3-flash` through the OpenRouter recording proxy `192.0.2.1:8789` (`recordings/openrouter/`), temperature 0.1 (AgentLab's default), `max_completion_tokens` 16384 |
| Tasks (`tasks.json`) | smoke `miniwob.click-test` seed 25; `click-button` 13, `click-link` 10, `enter-text` 0, `click-checkboxes` 0, `choose-list` 3, `login-user` 0, `click-tab-2` 2, `use-autocomplete` 28, `navigate-tree` 2, `email-inbox` 24 (the benchmark's first seed per task, RandomState(42)) |
| Limits | MiniWoB's `max_steps` 10; a container 30 min (`TRIAL_TIMEOUT`), modest CPU and memory (the pilot chain shares the PC) |
| Concurrency | 4 tasks at once |

## The run

Job `agentlab-0.4.2-rec1` on the gaming PC, 2026-12-10. 11 trials, 18 requests, no proxy errors, no retries.

| Trial | Requests | Reward | Cost ($) |
|---|---|---|---|
| smoke__Wa38kld | 1 | 1.0 | 0.00016 |
| choose-list__CqescZC | 1 | 1.0 | 0.00017 |
| click-button__ym7naYQ | 1 | 1.0 | 0.00012 |
| click-checkboxes__B3AkuUR | 2 | 1.0 | 0.00029 |
| click-link__MTFrtPA | 1 | 1.0 | 0.00004 |
| click-tab-2__J8ewQse | 2 | 1.0 | 0.00075 |
| email-inbox__YQ4sxOw | 1 | 1.0 | 0.00019 |
| enter-text__KCqEIUm | 2 | 1.0 | 0.00032 |
| login-user__asg0M6x | 3 | 1.0 | 0.00076 |
| navigate-tree__LNSD3I6 | 1 | 1.0 | 0.00018 |
| use-autocomplete__OfwcaI8 | 3 | 1.0 | 0.00084 |
| **total** | **18** | | **0.0038** |

## Results

`python3 tools/verify.py --run agentlab`: **11 of 11 TOKEN-IDENTICAL and WIRE-IDENTICAL**, every request
byte-identical; the replay's cross-checks (observation texts and parses against AgentLab's logged ones, each action
against the env's) all agree. Expectations in `manifest.json`.

No step needed a parse retry and no action failed, so those paths are covered by the PC scenarios of the static check
(`harnesses/agentlab/0.4.2/NOTES.md`, Status), not by these recordings. OpenRouter returned `reasoning` /
`reasoning_details`; AgentLab never sent them back.

## For the user

- The image `mouseion/agentlab:0.4.2-rec1` (5.2 GB) stays on the PC; remove it when the space is needed.
- Optional: a second run on harder MiniWoB++ tasks would put parse retries and action errors into real recordings.
