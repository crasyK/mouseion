# mini-swe-agent 2.4.6, recording run 1 (prepared 2026-11-26, not run)

**Goal:** the first recordings of the original mini-swe-agent 2.4.6, to replay through the rebuild
(`harnesses/mini-swe-agent/2.4.6/run.py replay`) for two verdicts: token-identical (model requests) and
wire-identical (every request). Not a scored study: rewards are noted, nothing is compared.

**Prepared by** the mini-swe-agent entry's agent (brief `docs/briefs/new-entry.md`); the run itself is the main
session's (the gaming PC from 07:00 on 2026-11-26). Nothing here has been run on the PC; the wrapper was checked
offline by building Harbor 0.27.0's commands through it with a stand-in environment
(`research/mini-swe-agent-versions/harbor.md` §4).

## Setup

| Item | Value |
|---|---|
| Harness | mini-swe-agent `2.4.6` (PyPI; tag `v2.4.6`, commit `a83fcae8`) via Harbor 0.27.0's `MiniSweAgent` adapter, wrapper `mouseion_mini.py` + `mouseion_base.py` (here; on the PC in `~/mouseion/mini-rec1/`, the PYTHONPATH) |
| Wrapper changes | one recording id per trial (`__TRIAL__` → trial name, in `-c model.model_kwargs.api_base=…` and `OPENAI_BASE_URL`); `uv tool install --exclude-newer 2026-11-25T23:00:00Z` so LiteLLM and the OpenAI SDK are the versions the static check used (litellm 1.111.0, openai 3.59.0; `MOUSEION_EXCLUDE_NEWER=` turns it off); saves `install.txt` (uv, tool list, full freeze, `uname -a`) and `home.tgz` (`~/.config/mini-swe-agent`) in the trial's `agent/` folder. No wait after the run: mini-swe-agent sends nothing after its last reply |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions (`--api-format openai_chat_completions` → LiteLLM `openai/kit.glm-5.3-flash`, `custom_llm_provider=openai`, `api_base`), **not streamed** |
| Thinking | `high`: `--ak reasoning_effort=high` → `-c model.model_kwargs.reasoning_effort=high`; LiteLLM 1.111.0 forwards it for an unknown `openai/` model (`"reasoning_effort":"high"` in every request, checked offline) |
| Config | Harbor's as shipped: `-c mini` (the packaged `mini.yaml`) plus `timeout=3600`, `X-Session-ID: <trial>__agent`, the effort, the key, `custom_llm_provider`, `model_class=litellm`, `api_base`; `--cost-limit 0` (no limit), no step limit, `--yolo --exit-immediately`; commands time out after 30 s (mini.yaml sets none, LocalEnvironment's default) |
| Tasks | pi's and Hermes's run-1 tasks: `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`), as Hermes's run |
| Proxy | as for Hermes's run 1 (records keyless requests and probes outside `/v1`; mini-swe-agent sends neither) |

**What to expect on the wire** (`research/mini-swe-agent-versions/`): only `POST /v1/chat/completions`, one per step,
unstreamed, `{"model","messages","tools","reasoning_effort"}` with one `bash` tool; no probes, no title, no
summary. A failed request (429/5xx, timeouts) is re-sent identically by the OpenAI SDK (2 retries, header
`x-stainless-retry-count`) and by mini-swe-agent's tenacity loop (up to 10 attempts, 4–60 s apart). The process
also fetches LiteLLM's model cost map from `raw.githubusercontent.com` at import (not through the proxy, not
recorded).

**Known not pinned:** uv itself (Harbor installs the newest with `curl … | sh`) and the Python patch release
(`uv python install 3.12`); neither changes the request bytes as far as the static check can tell. Without the
wrapper's `--exclude-newer`, LiteLLM and the OpenAI SDK would not be pinned either.

## The run

`record-mini.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run; `MOUSEION_EXCLUDE_NEWER=` to install as
Harbor ships): pauses `fast`, keeps Windows awake, runs Harbor, undoes both on exit. Copy this folder to
`~/mouseion/mini-rec1/` on the PC first (the script finds `mouseion_mini.py`, `mouseion_base.py` and
`keepawake.ps1` next to itself).

Suggested order: a smoke run on `fix-git` (`ONLY=fix-git JOB=mini-swe-agent-2.4.6-smoke`), check that
`agent/install.txt` lists `litellm==1.111.0` and that the recording's requests carry `"reasoning_effort":"high"`,
replay it, then the 10 tasks. Replay on the homeserver:

```bash
cd mouseion
.venv/bin/python harnesses/mini-swe-agent/2.4.6/run.py replay recordings/<trial>.jsonl --report runs/2026-11-26-mini-swe-agent-rec1/replay/<trial>.report.txt
```

A trial ends with the reply whose command submitted; that output never goes back to the model, so a complete trial
replays as "TOKEN-IDENTICAL" with "the last reply's call is the submit command". The first real thing to look at is
the shape of KIT's unstreamed answers with reasoning (`research/mini-swe-agent-versions/README.md`, "Not verified").
Before the run, the rebuild's static check passed (`harnesses/mini-swe-agent/2.4.6/NOTES.md`, "Status": ALL OK on
five recordings made by mini's own code, including the board's trial).

- **Smoke** `mini-swe-agent-2.4.6-smoke` (fix-git), 2026-11-26 07:00 Berlin: reward 1 in 1 min 34 s; installed
  `mini-swe-agent==2.4.6`, `litellm==1.111.0`, `openai==3.59.0` (the pin held); its 13 requests replay token-,
  byte- and wire-identical.
- **The run** `mini-swe-agent-2.4.6-rec1` (10 tasks), 07:12–07:40 Berlin, KIT fast (first byte 0.9 s at 07:00).
  Rewards: **10 of 10** (smoke: 1 of 1). Not a study: nothing compared.

## Results

**All 11 recordings (smoke + 10 tasks) replay TOKEN-IDENTICAL, every request byte-identical, and WIRE-IDENTICAL:
319 requests.** Verified by me on 2026-11-26; reports in `replay/`, `manifest.json` for `tools/verify.py`. The first
real recordings of mini-swe-agent needed no change to the rebuild: KIT's unstreamed answers with reasoning are re-sent
exactly as `wire.resend` predicted.

| Recording | Requests | Tokens | Wire |
|---|---|---|---|
| cobol-modernization__NfEwU3z | 101 | identical | identical |
| constraints-scheduling__ypYGv74 | 10 | identical | identical |
| fix-git__LHfLoRp | 13 | identical | identical |
| fix-git__NdaLisy | 14 | identical | identical |
| log-summary-date-ranges__DtDhc6j | 8 | identical | identical |
| nginx-request-logging__d2Ay4sb | 16 | identical | identical |
| openssl-selfsigned-cert__3cusMJw | 16 | identical | identical |
| overfull-hbox__yfLD7bt | 89 | identical | identical |
| polyglot-c-py__QqEfj7z | 23 | identical | identical |
| regex-log__5WCXj26 | 21 | identical | identical |
| sqlite-db-truncate__kqCVXHk | 8 | identical | identical |

