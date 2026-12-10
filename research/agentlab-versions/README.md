# AgentLab 0.4.2 (GenericAgent): sources and how a study runs

Batch 2 of the specialized round (`docs/briefs/specialized-round2-entry.md`, decision 35). Researched 2026-12-10.

| | |
|---|---|
| Package | `agentlab` 0.4.2 on PyPI, released 2026-01-20 (the survey's pin) |
| Wheel | `agentlab-0.4.2-py3-none-any.whl`, sha256 `82de01c9…` (full hash in `runs/2026-12-10-agentlab-rec1/requirements-lock-py312.txt`) |
| Licence | Apache-2.0, Copyright 2024 ServiceNow |
| Agent | `agentlab.agents.generic_agent.GenericAgent` with `FLAGS_GPT_4o`, after `set_benchmark(miniwob)` |
| World | BrowserGym MiniWoB++ (`bgym.DEFAULT_BENCHMARKS["miniwob"]()`), MiniWoB++ commit `7fd85d71` loaded from `file://` |
| Model | `SelfHostedModelArgs(backend="vllm")`: the OpenAI SDK 1.109.1 against `VLLM_API_URL` with `VLLM_API_KEY` |

## How a study runs

AgentLab's `ExpArgs.run()` drives one episode: `env_args.make_env()` (BrowserGym gym env, Playwright 1.44 Chromium),
`env.reset(seed)`, then per step `agent.obs_preprocessor(obs)` → `agent.get_action(obs)` → `env.step(action)` until
the env says terminated/truncated or `max_steps` (10 for MiniWoB) is reached. `GenericAgent.get_action` builds a
`MainPrompt` (`dynamic_prompting.py`, `generic_agent_prompt.py`), shrinks it to the token budget with `fit_tokens`,
and calls `retry(chat, messages, n_retry=4, parser=main_prompt._parse_answer)`.

Our driver (`runs/2026-12-10-agentlab-rec1/run_task.py`) builds the benchmark's `EnvArgs` for one task and seed and
runs `ExpArgs` as AgentLab's study would, without importing `agentlab.experiments.study` (it imports
`browsergym.webarena`, which downloads NLTK data). The image pins Python 3.12.13, a Debian snapshot for
Playwright's packages, CPU torch, the tiktoken cl100k cache, `HF_HUB_OFFLINE=1`; egress only to the proxy.

## Files here

| File | What |
|---|---|
| `prompt-assembly.md` | the system prompt and the five user parts, which flags turn what on |
| `request-assembly.md` | the body, its key order, the parse retry, the SDK's and AgentLab's retries |
| `system-prompt-0.4.2.txt` | `dp.SystemPrompt` verbatim |
| `step-parts-0.4.2-smoke.txt` | the five user parts of the smoke's first request |
| `example-request-0.4.2.json` | the smoke's first request body (from the recording) |
| `tools-0.4.2.json` | `[]`: no tools are offered; actions are Python call text in `<action>` |
| `tool-results.md` | how an action's effect returns (the next observation) |
| `side-calls.md`, `compaction.md`, `memory.md`, `raw-output-cut.md` | the remaining questions of the checklist |
