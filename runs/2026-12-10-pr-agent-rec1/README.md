# PR-Agent 0.51.0, recording run 1 (recorded 2026-12-10)

**Goal:** the first recordings of the original PR-Agent 0.51.0, replayed through the rebuild
(`harnesses/pr-agent/0.51.0/run.py replay --world …`) for two verdicts: token-identical (every chat request) and
wire-identical (the request sequence, resends included). Specialized round 2, batch 1 (decision 35). Not a scored
study: the reviews' quality isn't judged.

## Setup

| Item | Value |
|---|---|
| Harness | PR-Agent `pr-agent` 0.51.0 (sdist sha256 `9ed88b64…c7c227`), the CLI's `pr_agent.cli.run` through `mouseion_pra.py` (settings as environment variables, GitPython observers for the world log; nothing in PR-Agent changed) |
| Provider | PR-Agent's local git provider: `--pr_url=main`, the PR = the checked-out head branch |
| Image | `python:3.12-slim@sha256:5b5fe805…015016` + git 2.47.3 + `requirements-lock-py312.txt` (94 packages, hash-checked, resolved for 2026-12-01: litellm 1.110.1, openai 3.62.0, httpx 0.29.0); tag `mouseion/pr-agent:0.51.0-rec1`, id `sha256:4a0f74b3…` |
| Model | `openai/z-ai/glm-5.3-flash` (LiteLLM's OpenAI provider; the wire says `z-ai/glm-5.3-flash`), `reasoning_effort: high`, temperature 0.2 (PR-Agent's), through `http://proxy:8789/r/<trial>/v1` → the OpenRouter recording proxy `192.0.2.1:8789` |
| Settings | PR-Agent's defaults except: `git_provider=local`, the model, `fallback_models=[]`, `reasoning_effort=high` with the model in `additional_reasoning_effort_models`, `custom_model_max_tokens=1048576` (clamped by PR-Agent to 256,000), `LITELLM_LOCAL_MODEL_COST_MAP=True` |
| Sandbox | decision 34's pattern (`sandbox.sh`, `keyfwd.py`, `check-sandbox.sh`, copied from AIDE's run): an internal Docker network, placeholder `OPENAI__KEY`, the key forwarder adds the proxy key; the check passed for both jobs; `key_in_out` 0 in every trial |
| World | 11 small repositories from SWE-PRBench (`make_world.py`, bundles in `world/`, pinned by `tasks.json`); each trial runs its task's commands in order (`trial.py`), one process per command, one recording and world log per trial |
| Concurrency, limits | 2 trials at once, 1 CPU and 2 GB each, 30 minutes per trial |

## Tasks

| Task | Source (licence) | Language: dataset / PR-Agent's main | Commands |
|---|---|---|---|
| **spyder__25481** (smoke) | spyder-ide/spyder (MIT) | Python / python | review |
| agents__3608 | livekit/agents (Apache-2.0) | Python / python | describe, review |
| dask__12119 | dask/dask (BSD-3) | Python / python | describe, improve |
| numba__10390 | numba/numba (BSD-2) | Python / python | describe, review, ask |
| coreos-assembler__4394 | coreos/coreos-assembler (Apache-2.0) | Go / shell (a deleted `.patch` file) | describe, improve |
| redis-py__3899 | redis/redis-py (MIT) | Python / python | describe, review |
| protocompile__569 | bufbuild/protocompile (Apache-2.0) | Go / go | describe, improve, ask |
| stylelint__9026 | stylelint/stylelint (MIT) | JavaScript / markdown | describe, review |
| effect__6021 | Effect-TS/effect (MIT) | TypeScript / typescript | describe, improve |
| firebase-android-sdk__7698 | firebase/firebase-android-sdk (Apache-2.0) | Java (Kotlin files) / markdown | describe, review, ask |
| kedro__5352 | kedro-org/kedro (Apache-2.0) | Python / yaml | describe, improve |

PR-Agent's main language comes from the changed files only (the world holds no others; NOTES "For the user" 3).

Data: SWE-PRBench (`foundry-ai/swe-prbench`, CC BY 4.0); file texts from each repository at the PR's base and head
commits. Every repository's `git diff main..pr-<n>` equals the dataset's `diff_patch`.

## How to run (on the PC)

```
mkdir -p ~/mouseion/pr-agent-rec1/world   # then copy this folder's files and world/*.bundle there
cd ~/mouseion/pr-agent-rec1
ONLY=spyder__25481 JOB=pr-agent-0.51.0-smoke ./record-pr-agent.sh   # smoke (builds the image if missing)
./record-pr-agent.sh                                                 # the 10 tasks
```

Out: `~/mouseion/pr-agent/jobs/<job>/<trial>/` (`world.jsonl`, `pra.out`, `trial-commands.json`, `trial.json`).
The script leaves the `fast` pause flag and keep-awake alone: PR-Agent needs no GPU, and the whole run took 4 minutes.

## How to replay

```
python3 -I runs/2026-12-10-pr-agent-rec1/make_manifest.py data/pra-trials/smoke data/pra-trials/rec1  # copies world logs, writes manifest.json
python3 tools/verify.py --run pr-agent-rec1
.venv/bin/python harnesses/pr-agent/0.51.0/run.py replay recordings/openrouter/<trial>.jsonl \
    --world recordings/openrouter/<trial>.world.jsonl
```

## The run

2026-12-10: the smoke at 07:17 UTC (11 s), the 10 tasks 07:18–07:22 UTC. All 24 commands exited 0. 25 requests:
one per command, plus one resend (below). Tokens: 59,841 in, 27,504 out (22,291 reasoning); cost **$0.013** from the
answers' `usage.cost` plus the abandoned request (not reported by OpenRouter; at most a few tenths of a cent).

**A real timeout:** stylelint__9026's review request (seq 2) got its headers after 3 s, then only OpenRouter's
keep-alive whitespace; PR-Agent's client gave up after about 110 s (`litellm.Timeout: APITimeoutError`) and sent the
same request again (seq 3), which was answered in 7 s. The proxy kept seq 2 open until the upstream ended (142 s,
`client_disconnected`), so its line was written after seq 3's. The rebuild orders lines by `seq` (arrival) and
classifies a client disconnect at or past 119 s of upstream time as PR-Agent's timeout (one more try).

## Results

**11 of 11 recordings token- and wire-identical**, 25 of 25 requests byte-identical (`manifest.json`;
`tools/verify.py --run pr-agent-rec1`, 11 of 11 as expected, 2026-12-10). The first replay of stylelint__9026 found
the line order above (fixed in `run.py` before the manifest was written).

## For the user

`harnesses/pr-agent/0.51.0/NOTES.md`, "For the user": `fallback_models = []`, compression and multi-call never
reached (every diff fits 256,000 tokens), the world holds only the changed files, `improve` is `review` in 0.51.
Nothing in this run needs a decision before the next round.
