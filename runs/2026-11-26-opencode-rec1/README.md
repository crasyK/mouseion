# OpenCode 2.2.7, recording run 1 (prepared 2026-11-26, not run)

**Goal:** the first recordings of the original OpenCode 2.2.7, to replay through the rebuild
(`harnesses/opencode/2.2.7/run.ts replay`) for two verdicts: token-identical (main and title requests) and
wire-identical (every request the proxy recorded). Not a scored study: rewards are noted, nothing is compared.

**Decisions it follows:** the brief (`docs/briefs/new-entry.md`): the same 10 tasks, model and effort as pi's and
Hermes's run 1; Harbor's adapter as shipped apart from the wrapper's changes. Open for the user: the provider id and
the live catalog (`harnesses/opencode/2.2.7/NOTES.md`, "For the user"); the run uses the conservative choices.

## Setup

| Item | Value |
|---|---|
| Harness | OpenCode `2.2.7` (npm `@opencode/cli@2.2.7`, native binary) via Harbor 0.27.0's `OpenCodeV2` adapter, wrapper `mouseion_opencode.py` + `mouseion_base.py` (here; on the PC in `~/mouseion/opencode-rec1/`) |
| Wrapper changes | one recording id per trial (`__TRIAL__` → trial name, in the config command); after the run the installed package versions → `agent/install.txt` and `/tmp/opencode` → `agent/home.tgz`; a condition-based wait after `opencode run` exits until OpenCode's server child (`serve --stdio --port 0`) is gone, at most 30 s, keeping the exit status |
| Command (Harbor's) | `opencode run --standalone --model='openai/kit.glm-5.3-flash#high' --format=json --thinking --auto -- <task>` |
| Config (Harbor's) | `providers.openai`: package `@opencode/ai/providers/openai-compatible`, `settings.baseURL` = the proxy, `apiKey` `{env:OPENAI_API_KEY}`, `models: {kit.glm-5.3-flash: {}}` (no limit: OpenCode assumes 200k/32k); XDG dirs under `/logs/agent/opencode-v2/` (session DB, log); `OPENCODE_FAKE_VCS=git` |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions |
| Thinking | `high` (`--ak reasoning_effort=high` → variant `#high` → `reasoning_effort: "high"`) |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`) |
| Proxy | as for Hermes's run (records probes outside `/v1` and keyless requests; OpenCode sends neither to the base URL) |

**Expected in each recording** (from the static rebuild, `research/opencode-versions/`):
- main requests: `{"model","messages","tools","stream","stream_options","store":false,"reasoning_effort":"high"}`,
  13 tools, no `max_completion_tokens`;
- **two title requests** near the start, concurrent with the first main request: `gpt-6-luna` (or whatever OpenAI
  small model the live catalog names) at `reasoning_effort: "none"`, which KIT should reject, then
  `kit.glm-5.3-flash` at `high`;
- a compaction (one more request: the thread plus the summary prompt) only in a trial whose prompt passes about
  170,000 estimated tokens;
- nothing after the last reply.

**Known not pinned:** the live model catalog (`models.opencode.ai`, fetched at start): it decides the title's first
model and whether `experimental_image_generate` is offered; nvm's Node version; whether the image has `rg` (else the
first glob/grep downloads ripgrep from github.com). `install.txt` records the installed packages.

## The run

`record-opencode.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs
Harbor, undoes both on exit. Before the 10-task run, a smoke run on `fix-git` should confirm: the install
(`install.txt` shows `2.2.7` and `@opencode/cli-linux-x64`), the proxy URL with the trial name, two title requests,
`reasoning_effort: "high"`.

- **Smoke** `opencode-2.2.7-smoke` (fix-git), 2026-11-26 08:13 Berlin, queued on the PC right after mini-swe-agent's
  run: reward 1 in 2 min 47 s; `install.txt`: `opencode v2.2.7`, `@opencode/cli-linux-x64-baseline` 2.2.7. Its 12
  requests replay byte-identical, including the title sent first to `gpt-6-luna` (KIT answered 400, as predicted)
  and its fallback to GLM.
- **The run** `opencode-2.2.7-rec1` (10 tasks), 09:21–09:34 Berlin: rewards 9 of 9 that ran. **overfull-hbox never
  started:** Harbor's agent setup timed out after 360 s in `apt-get install -y curl nodejs npm` (infrastructure; no
  request was sent, so no recording). Re-run alone with `--agent-setup-timeout-multiplier 3` (`SETUP_TIMEOUT_X`,
  added to `record-opencode.sh`) as job `opencode-2.2.7-rec1-overfull`, 09:35–09:40: reward 1. **Rewards 10 of 10.**

## Results

**All 11 recordings (smoke + 10 tasks) replay TOKEN-IDENTICAL, every request byte-identical (incl. both title
requests of every trial), and WIRE-IDENTICAL: 139 requests.** Verified by me on 2026-11-26; `manifest.json` for
`tools/verify.py`. The first real recordings of OpenCode 2.2.7 needed no change to the rebuild. No trial compacted
(OpenCode assumes 200k and compacts at ~170k).

| Recording | Requests | Main | Title | Tokens | Wire |
|---|---|---|---|---|---|
| cobol-modernization__QYq9nX8 | 43 | 41 | 2 | identical | identical |
| constraints-scheduling__SMhssNs | 5 | 3 | 2 | identical | identical |
| fix-git__EYC3ocZ | 9 | 7 | 2 | identical | identical |
| fix-git__g22CV4o | 12 | 10 | 2 | identical | identical |
| log-summary-date-ranges__967RSGU | 6 | 4 | 2 | identical | identical |
| nginx-request-logging__mwt9bnw | 13 | 11 | 2 | identical | identical |
| openssl-selfsigned-cert__Um6xHfh | 11 | 9 | 2 | identical | identical |
| polyglot-c-py__ubXZxre | 5 | 3 | 2 | identical | identical |
| regex-log__VwGtUzs | 10 | 8 | 2 | identical | identical |
| overfull-hbox__mKPR5zd | 19 | 17 | 2 | identical | identical |
| sqlite-db-truncate__YUyvM8v | 6 | 4 | 2 | identical | identical |

Replay each recording:

```bash
cd ~/research/mouseion
node --import tsx harnesses/opencode/2.2.7/run.ts replay recordings/<trial>.jsonl --report runs/2026-11-26-opencode-rec1/replay/<trial>.report.txt --log runs/2026-11-26-opencode-rec1/replay/<trial>.log.jsonl
```
