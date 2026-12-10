# OpenHands SDK 1.64.1, recording run 1 (prepared 2026-11-30, not run)

**Goal:** the first recordings of the original OpenHands Software Agent SDK 1.64.1 as Harbor runs it, to replay
through the rebuild (`harnesses/openhands-sdk/1.64.1/run.py replay`) for two verdicts: token-identical (every chat
request) and wire-identical (every request the proxy recorded). Not a scored study: rewards are noted, nothing is
compared.

**Decisions it follows:** the brief (`docs/briefs/entry-overnight.md`): the same 10 tasks and model as the round 1
runs; Harbor's adapter as shipped apart from the wrapper's changes; the user's decisions 11 (windows and limits as
shipped, high effort set through the harness's own settings, everything pinned and frozen) and overnight item 18
(Harbor's `openhands-sdk` adapter, not OpenHands's own default agent; `--ak version=1.64.1`; `--exclude-newer
2026-11-26T00:00:00Z`; effort through `capability_overrides`). Open for the user:
`harnesses/openhands-sdk/1.64.1/NOTES.md`, "For the user" (nothing blocks the run).

## Setup

| Item | Value |
|---|---|
| Harness | OpenHands Software Agent SDK `1.64.1` (PyPI `openhands-sdk` and `openhands-tools` 1.64.1, Python 3.12 in `/opt/openhands-sdk-venv`, installed with uv) via Harbor 0.27.0's `OpenHandsSDK` adapter and its runner script `openhands_sdk_runner.py` (uploaded as `/installed-agent/run_agent.py`), wrapper `mouseion_openhands_sdk.py` + `mouseion_base.py` (here; on the PC in `~/mouseion/openhands-sdk-rec1/`) |
| Wrapper changes | one recording id per trial (`__TRIAL__` → trial name, in `LLM_BASE_URL`); `uv pip install --exclude-newer 2026-11-26T00:00:00Z openhands-sdk==1.64.1 openhands-tools==1.64.1 fastapi` (the resolution the static check used: litellm 1.108.18, openai 2.54.0, httpx 0.28.1, pydantic 2.14.4); after the run uv's version, the SDK's version, the venv's `uv pip freeze`, whether tmux exists and `uname -a` → `agent/install.txt`; `$HOME/.openhands` → `agent/home.tgz` |
| Command (Harbor's) | `/opt/openhands-sdk-venv/bin/python /installed-agent/run_agent.py --instruction-file=/installed-agent/instruction.txt --logs-dir="$AGENT_LOGS_DIR" --trajectory-path="$TRAJECTORY_PATH" 2>&1 \| stdbuf -oL tee /logs/agent/openhands_sdk.txt` (the task from a file, verbatim) |
| Environment (Harbor's) | `LLM_API_KEY` = the proxy key, `LLM_BASE_URL` = the proxy, `LLM_MODEL=openai/kit.glm-5.3-flash`, `LLM_REASONING_EFFORT=high`, `LLM_CONFIG={"capability_overrides": {"supports_reasoning_effort": true}, "api_mode": "chat"}`, `AGENT_LOGS_DIR=/logs/agent`, `TRAJECTORY_PATH=/logs/agent/trajectory.json`, `LOAD_SKILLS=1`, `SKILL_PATHS` = the eight user skill folders (checked by `check_wrapper.py` with Harbor 0.27.0) |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions (`-m openai/kit.glm-5.3-flash --api-format openai_chat_completions`) |
| Effort | `high`: `--ak reasoning_effort=high` plus `--ak 'config={"capability_overrides":{"supports_reasoning_effort":true}}'` (without the override the SDK drops it for a model it doesn't know) |
| Window, limits | as shipped: `max_completion_tokens: 16384` on every request (the SDK's cap for a model of unknown output limit), no condenser (a trial that outgrows the window ends with the error), 500 steps |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` |
| Proxy | as for the round 1 runs (records probes outside `/v1` and keyless requests; the SDK sends neither) |

**Expected in each recording** (from the static rebuild and its offline check against the SDK's own code):
- main requests, unstreamed: `{"model":"kit.glm-5.3-flash","messages","max_completion_tokens":16384,"tools",
  "reasoning_effort":"high","prompt_cache_key":"<uuid4>"}` with headers `x-litellm-session-id` (the same uuid),
  `x-title: OpenHands`, `http-referer: https://docs.all-hands.dev/`, `user-agent: OpenAI/Python 2.54.0`;
- one `system` message of two text parts (the 15,851-character prompt and the `<CURRENT_DATETIME>` block, the
  container's local time to the minute), the task as the one user message, four tools (`terminal`, `file_editor` with
  `/app` in its description, `task_tracker`, `finish`);
- earlier calls' arguments as Python's `json.dumps` (`{"command": "ls", "security_risk": "LOW"}`), a failed call's
  as the model sent them; no reasoning sent back;
- terminal results with bash's bracketed-paste codes (`\u001b[?2004l` … `\u001b[?2004h`) and the
  `[The command completed with exit code N.]` / `[Current working directory: /app]` lines (the subprocess backend:
  Harbor installs no tmux; `install.txt` records whether the image had one);
- an identical re-send after an HTTP 429/5xx or a dropped connection (up to 5, 8–64 s apart);
- the run ends at a `finish` call, at a reply with text, or at the stuck detector's verdict; nothing after the last
  reply; no title, no probe, no model list. LiteLLM's cost-map fetch goes to GitHub, not through the proxy.

**Known not pinned:** the 3.12 patch release uv installs (only the `x-stainless-runtime-version` header shows it);
the container's time zone (the date block shows local time; the replay takes it from the recording).

**The rebuild doesn't cover yet** (NOTES.md gaps 7–9): the tmux backend's output (taken from the recording in
replay), images, a context-window error (the run ends; replayed as the SDK's end only when it is the last request),
MCP. A recording with one of these shows NOT IDENTICAL at that request; the report names it.

## The run

`record-openhands-sdk.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake,
runs Harbor, undoes both on exit. Copy this folder to `~/mouseion/openhands-sdk-rec1/` on the PC first. Smoke first:

```bash
ONLY="fix-git" JOB=openhands-sdk-1.64.1-smoke ./record-openhands-sdk.sh
```

It should confirm: the install (`install.txt` shows `openhands-sdk 1.64.1`, litellm 1.108.18, openai 2.54.0, and
whether tmux exists), the proxy URL with the trial name, `"reasoning_effort":"high"` in the first request, and a clean
replay (`.venv/bin/python harnesses/openhands-sdk/1.64.1/run.py replay recordings/<trial>.jsonl`). Then the 10 tasks:

```bash
./record-openhands-sdk.sh
```

## Results

(to be filled in after the run)
