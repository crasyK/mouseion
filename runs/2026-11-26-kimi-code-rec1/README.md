# Kimi Code 2.2.0, recording run 1 (prepared 2026-11-26, not run)

**Goal:** the first recordings of the original Kimi Code 2.2.0, to replay through the rebuild
(`harnesses/kimi-code/2.2.0/run.ts replay`) for two verdicts: token-identical (main, compaction and subagent
requests) and wire-identical (every request the proxy recorded). Not a scored study: rewards are noted, nothing is
compared.

**Decisions it follows:** the brief (`docs/briefs/new-entry.md`): the same 10 tasks and model as the round 1 runs;
Harbor's adapter as shipped apart from the wrapper's changes; the user's decisions 11 (window and limits as shipped,
high effort set the way the board did, dependencies frozen, telemetry off) and the proxy never editing requests.
Open for the user: `harnesses/kimi-code/2.2.0/NOTES.md`, "For the user" (nothing blocks the run).

## Setup

| Item | Value |
|---|---|
| Harness | Kimi Code `2.2.0` (npm `@moonshot-ai/kimi-code@2.2.0`, Node 22 via nvm) via Harbor 0.27.0's `KimiCode` adapter, wrapper `mouseion_kimi_code.py` + `mouseion_base.py` (here; on the PC in `~/mouseion/kimi-code-rec1/`) |
| Wrapper changes | one recording id per trial (`__TRIAL__` → trial name, in `KIMI_MODEL_BASE_URL`); `$KIMI_CODE_HOME/config.toml` = `[thinking] enabled = true, effort = "high"` written right before `kimi` starts (the board's `HFKimiCode` does the same); `npm install --before=2026-11-26T00:00:00Z` (dependencies as of the research's date); after the run `node --version`, `kimi --version` and `npm ls --all` → `agent/install.txt` |
| Command (Harbor's) | `kimi --prompt "$task" --output-format stream-json </dev/null 2>&1 \| tee /logs/agent/kimi-code.txt` (the task through an environment variable, verbatim) |
| Environment (Harbor's) | `KIMI_MODEL_PROVIDER_TYPE=openai`, `KIMI_MODEL_NAME=kit.glm-5.3-flash`, `KIMI_MODEL_BASE_URL` = the proxy, `KIMI_MODEL_API_KEY` = the proxy key, `KIMI_CODE_HOME=/logs/agent/.kimi-code` (sessions, each agent's `wire.jsonl`, `config.toml`, a downloaded `rg`: all in the trial's logs), `KIMI_DISABLE_TELEMETRY=true`, `KIMI_CODE_NO_AUTO_UPDATE=true`, `NO_COLOR=true`; no window, output or capability setting |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions (`-m openai/kit.glm-5.3-flash --api-format openai_chat_completions`) |
| Thinking | `high` through `config.toml` (Harbor's adapter has no effort option: its capabilities lack `reasoning_effort`, and `KIMI_MODEL_THINKING_EFFORT` alone leaves thinking off) |
| Window, limits | as shipped: Kimi assumes 262,144 tokens and compacts at 212,144; no `max_tokens` on main requests (131,072 on a compaction's summary request); no step limit |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` |
| Proxy | as for the round 1 runs (records probes outside `/v1` and keyless requests; Kimi sends neither) |

**Expected in each recording** (from the static rebuild and its offline check against Kimi's own code):
- main requests: `{"model","messages","tools","stream":true,"stream_options":{"include_usage":true},
  "prompt_cache_key":"session_<uuid>","reasoning_effort":"high"}`, 26 tools (each schema starting with draft-07's
  `$schema`), the task followed by two `<system-reminder>` user messages (date, auto permission mode); earlier calls'
  arguments compact (`{"command":"ls"}`, though KIT writes `{"command": "ls"}`); timed tools' results starting
  `Wall time: …`;
- an identical re-send after an HTTP error or an empty / thinking-only reply;
- subagent requests (system prompt with "You are now running as a subagent.", 19 tools, the parent's
  `prompt_cache_key`) only when the model calls `Agent` (board: 6.4% of trials);
- a compaction (a request with `"max_tokens":131072` and the instruction last) only past about 212,144 tokens
  (board: 6.3% of trials);
- nothing after the last reply; no title, no probe, no model list.

**Known not pinned:** nvm's Node 22.x (recorded); whether the task image has `rg` (else Kimi's first `Glob`/`Grep`
downloads it from `code.kimi.com`, outside the proxy).

**The rebuild doesn't cover yet** (NOTES.md gaps 8, 12, 13): background shell tasks and their notifications,
subagent profiles other than `coder`, `AgentSwarm`, images, a run crossing midnight is covered only through the
recording. A recording with one of these shows NOT IDENTICAL at that request; the report names it.

## The run

`record-kimi-code.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs
Harbor, undoes both on exit. Copy this folder to `~/mouseion/kimi-code-rec1/` on the PC first. Smoke first:

```bash
ONLY="fix-git" JOB=kimi-code-2.2.0-smoke ./record-kimi-code.sh
```

It should confirm: the install (`install.txt` shows `2.2.0`, Node 22, `ws` and `qrcode` versions), the proxy URL
with the trial name, `reasoning_effort: "high"` in the first request, and a clean replay
(`node --import tsx harnesses/kimi-code/2.2.0/run.ts replay recordings/<trial>.jsonl`). Then the 10 tasks:

```bash
./record-kimi-code.sh
```

## Results

Run 2026-11-26 evening on recording-pc: smoke `kimi-code-2.2.0-smoke` 21:14–21:16 CET (fix-git, reward 1), then
`kimi-code-2.2.0-rec1` 21:17–21:40 CET.

| Trial | Reward | Requests | Replay |
|---|---|---|---|
| fix-git__MSw74gR (smoke) | 1 | 8 | token-, byte- and wire-identical |
| constraints-scheduling__RKjPa7g | 1 | 4 | identical |
| nginx-request-logging__SCDZxFv | 1 | 8 | identical |
| log-summary-date-ranges__RTGDAzr | 1 | 4 | identical |
| fix-git__NGcgxYo | 1 | 10 | identical |
| openssl-selfsigned-cert__VGTzVMJ | 1 | 6 | identical |
| polyglot-c-py__A9tU7FG | 1 | 9 | identical |
| overfull-hbox__38QmQML | 1 | 33 | identical |
| sqlite-db-truncate__Ggzu883 | 1 | 4 | identical |
| regex-log__sqKT9HT | 1 | 11 | identical |
| cobol-modernization__XK9EmaV | 1 | 66 | identical |

**Rewards 10/10** (smoke 1/1). **All 11 recordings replay token-, byte- and wire-identical (163 requests).** No
compaction and no subagent call occurred. `manifest.json` added; `tools/verify.py --run kimi`: 11 of 11 as expected.
