# SWE-agent main 3ea751c, recording run 1 (prepared 2026-11-30, not run)

**Goal:** the first recordings of the original SWE-agent at commit `3ea751c`, to replay through the rebuild
(`harnesses/swe-agent/3ea751c/run.py replay`) for two verdicts: token-identical (every chat request) and
wire-identical (every request the proxy recorded). Not a scored study: rewards are noted, nothing is compared.

**Decisions it follows:** the brief (`docs/briefs/entry-overnight.md`): the same 10 tasks and model as the round 1
runs; Harbor's adapter as shipped apart from the wrapper's changes; the user's decisions (plan-automation.md §4
decision 13, overnight doc item 32): SWE-agent pinned at main `3ea751c` with `--ak version=<sha>`, `git init` plus one
commit only where the task folder has no repository, `--env.repo.reset=False`, `per_instance_cost_limit=0`, shipped
limits; the proxy never edits requests. Open for the user: `harnesses/swe-agent/3ea751c/NOTES.md`, "For the user"
(nothing blocks the run).

## Setup

| Item | Value |
|---|---|
| Harness | SWE-agent main `3ea751c087f32b16e039a2233dd6eefecef325d5` (GitHub; `sweagent` 1.1.0 by its `__init__`), installed by Harbor 0.27.0's `SweAgent` adapter into `/opt/sweagent-venv` (uv, Python 3.12), wrapper `mouseion_swe_agent.py` + `mouseion_base.py` (here; on the PC in `~/mouseion/swe-agent-rec1/`) |
| Wrapper changes | one recording id per trial (`__TRIAL__` → trial name, in `--agent.model.api_base` and `OPENAI_BASE_URL`); version refused unless `3ea751c…`; `uv pip install --exclude-newer 2026-11-25T23:00:00Z /opt/sweagent-repo 'litellm[mcp]'`; before `sweagent run`: `git init` + `git add -A` + one commit (`mouseion <mouseion@localhost>`, `--allow-empty`) in the repository directory only when it isn't a git work tree (`/logs/agent/mouseion-git.txt` says which); `--env.repo.reset=False`; `per_instance_cost_limit` 0 when `--ak` omits it; after the run the exclude-newer date, SWE-agent's commit, the venv's `uv pip freeze` (the LiteLLM version), uv's version, the git note, `uname -a` → `agent/install.txt`; `/root/.swe-agent-env`, `/root/state.json`, `/root/model.patch` → `agent/home.tgz` |
| Command (Harbor's + the wrapper's) | Harbor's config patch (`runtime-effective.yaml`: `temperature: 1`, `top_p: null`), the instruction heredoc into `/logs/agent/problem_statement.md`, the git prelude, then `sweagent run --env.repo.reset=False --agent.model.name=openai/kit.glm-5.3-flash --problem_statement.path=/logs/agent/problem_statement.md --env.deployment.type=local --output_dir=/logs/agent/swe-agent-output --env.repo.type=preexisting "--env.repo.repo_name=$(if [ -d /testbed ]; then echo /testbed; else pwd; fi)" --config=/opt/sweagent-configs/runtime-effective.yaml --agent.model.per_instance_cost_limit 0 --agent.model.completion_kwargs '{"custom_llm_provider": "openai", "reasoning_effort": "high"}' --agent.model.api_key="$SWE_AGENT_MODEL_API_KEY" --agent.model.api_base=<proxy> 2>&1 \| stdbuf -oL tee /logs/agent/swe-agent.txt` (checked with `check_wrapper.py`) |
| Environment (Harbor's) | `OPENAI_API_KEY`, `SWE_AGENT_MODEL_API_KEY` = the proxy key; `OPENAI_BASE_URL` = the proxy |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions (`-m openai/kit.glm-5.3-flash --api-format openai_chat_completions`) |
| Effort | `--ak reasoning_effort=high` → `"temperature":1.0` and `"reasoning_effort":"high"` in every body |
| Limits | as shipped (decision 13): 30 s per command, 3 command timeouts in a row or 1,800 s of command time end the run, the blocklist refuses `make`, `vim`, `less`, `nohup`, `python -m venv`, …; 3 re-asks in a row end the run; no step limit; LiteLLM's 600-s request timeout (a slower reply is abandoned and the same body sent again) |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` |
| Proxy | as for the round 1 runs (SWE-agent sends nothing outside `/v1/chat/completions`) |

**Expected in each recording** (from the static rebuild and its offline check against SWE-agent's own code):
- unstreamed requests `{"model","messages","temperature":1.0,"tools","reasoning_effort":"high"}` with three tools
  (`bash`, `str_replace_editor`, `submit`), the one-sentence system message, the instance message ("I've uploaded a
  python code repository in the directory /app …" with the task in `<pr_description>`), user-agent `swe-agent/1.1.0`;
- every kept user and tool message a one-part list, the last two with Anthropic-style `cache_control` marks; no
  reasoning sent back; the model's argument text byte for byte;
- a re-ask (a plain assistant and user message pair, one request only) after a reply with no call, two calls, broken
  arguments, a blocked command or a bash syntax error; the run ends at the third in a row;
- the normal end: `submit` (review message), then `submit` again, with no request after it; also `exit`, the third
  command timeout in a row, or the 1,800-s total (no request after the last reply);
- nothing after SWE-agent exits; no probe, title or model list.
- outside the proxy: LiteLLM's cost-map fetch (`raw.githubusercontent.com`) at start, `pip install tree-sitter…`
  from the editor tool's `install.sh` in the task container, and Harbor's own install traffic (GitHub, uv, PyPI).

**Not pinned:** uv's CPython 3.12 patch release; tree-sitter packages the editor's `install.sh` pip-installs (into
whichever `pip` the shell finds; failures ignored).

**The rebuild doesn't cover yet** (NOTES.md gaps 5, 11): a run ended by the 1,800-s total or the trial's timeout
replays "as far as recorded"; a reply SWE-agent's content-policy path resamples, and a marker past 100,000
characters of output, are not modelled.

## The run

`record-swe-agent.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs
Harbor, undoes both on exit. Copy this folder to `~/mouseion/swe-agent-rec1/` on the PC first. Smoke first:

```bash
ONLY="fix-git" JOB=swe-agent-3ea751c-smoke ./record-swe-agent.sh
```

It should confirm: the install (`install.txt` shows the commit `3ea751c…`, `litellm==1.111.0`, `openai==3.59.0`), the
git note (`existing repository: /app` for fix-git), the proxy URL with the trial name, `"reasoning_effort":"high"`
in the first request, and a clean replay (`.venv/bin/python harnesses/swe-agent/3ea751c/run.py replay
recordings/<trial>.jsonl`). Then the 10 tasks:

```bash
./record-swe-agent.sh
```

Wrapper check (Harbor 0.27.0 in a scratch venv; nothing executed but the git prelude in two temporary folders):
`PYTHONPATH=. <harbor venv>/bin/python check_wrapper.py <scratch>`: 14 of 14 ok on 2026-11-30.

## Results

Not run yet.
