# Qwen Code 0.25.2, recording run 1 (prepared 2026-11-26, not run)

**Goal:** the first recordings of the original Qwen Code 0.25.2, to replay through the rebuild
(`harnesses/qwen-code/0.25.2/run.ts replay`) for two verdicts: token-identical (main loop, compaction summaries,
memory-extraction agent) and wire-identical (every request the proxy recorded). Not a scored study: rewards are
noted, nothing is compared.

**Decisions it follows:** the brief (`docs/briefs/new-entry.md`); the user's decisions 10–14 (`docs/plan-automation.md`
§4): window and output limit as shipped (Qwen assumes 200,000 and asks 32,000), high effort set the way the board
did (Harbor's `--effort` refuses this agent), failing side calls as shipped, everything pinned and what the install
resolves to recorded, telemetry off where a setting exists and changes no model bytes, the proxy never edits
requests. The same 10 tasks as the round 1 runs.

## Setup

| Item | Value |
|---|---|
| Harness | Qwen Code `0.25.2` (npm `@qwen-code/qwen-code@0.25.2`, a self-contained bundle: no dependencies; `cli.js` sha256 `bbd75859…c72c9f`) via Harbor 0.27.0's `QwenCode` adapter, wrapper `mouseion_qwen_code.py` + `mouseion_base.py` (here; on the PC in `~/mouseion/qwen-code-rec1/`) |
| Install (Harbor's) | nvm 0.40.2 → Node 22 (newest 22.x, not pinned by Harbor; recorded), `npm install -g @qwen-code/qwen-code@0.25.2` (`--ak version=0.25.2`) |
| Wrapper changes | one recording id per trial (`__TRIAL__` → trial name, in `OPENAI_BASE_URL`); a native config, so the adapter writes `~/.qwen/settings.json`: `model.generationConfig.samplingParams.reasoning_effort: "high"` and `privacy.usageStatisticsEnabled: false`; after the run `install.txt` (qwen, Node, `npm ls -g`, the installed `cli.js`'s sha256) and `$HOME/.qwen` → `agent/home.tgz`. No post-exit wait: the extraction agent runs inside the `qwen` process, which waits for it |
| Command (Harbor's) | `qwen --yolo --auth-type openai --model "$OPENAI_MODEL" --openai-api-key "$OPENAI_API_KEY" --openai-base-url "$OPENAI_BASE_URL" --chat-recording --prompt=<task> 2>&1 \| tee /logs/agent/qwen-code.txt` |
| Model | `kit.glm-5.3-flash` (`-m openai/kit.glm-5.3-flash`) through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions |
| Thinking | `reasoning_effort: "high"` in every request body (from settings.json; Qwen spreads it before `max_tokens`) |
| Limits | as shipped: window 200,000 assumed (KIT's model id is unknown to Qwen's catalog), `max_tokens` 32,000 until the prompt estimate passes ~158,000 tokens (~138,000 right after a compaction), compaction at 167,000 estimated |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`), setup × `SETUP_TIMEOUT_X` (default 1) |
| Proxy | as for the round 1 runs (records probes outside `/v1` and keyless requests; Qwen sends neither to the base URL) |

**Expected in each recording** (from the static rebuild; `harnesses/qwen-code/0.25.2/NOTES.md`):
- main requests `{"model","messages","reasoning_effort":"high","max_tokens":32000,"stream":true,"stream_options":
  {"include_usage":true},"tools"}`, 10 tools; a 33.6k-character system prompt; a first user message of six text parts
  (seven in a git repository) whose last part, the memory catalog, moves to the newest user content in each request;
- **after the answer, the memory-extraction agent:** its own system prompt, 5 tools, the history without reasoning,
  up to 5 requests, all before `qwen` exits (none when the main agent wrote a memory file itself);
- a compaction (one more request: the conversation plus the summary prompt, `max_tokens` 20,000) only in a trial
  whose estimated prompt passes 167,000 tokens;
- identical re-sends after HTTP errors or empty replies; one re-send with `max_tokens` 64,000 after a call cut at the
  output limit;
- outside the proxy (direct, not recorded): models.dev's catalog at start; no Aliyun RUM (usage statistics off).

**Known not pinned:** Node 22's minor version (headers only); models.dev's live catalog (no effect for this model id).

## The run

`record-qwen-code.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs
Harbor, undoes both on exit. Before the 10-task run, a smoke run on `fix-git` should confirm: the install
(`install.txt`: `0.25.2`, the cli.js sha256 above), `~/.qwen/settings.json` with the effort and privacy settings
(in `home.tgz`), the proxy URL with the trial name, `reasoning_effort: "high"` and `max_tokens: 32000` in the first
request, the extraction agent's requests after the answer, and a replay:

```bash
cd ~/research/mouseion
node --import tsx harnesses/qwen-code/0.25.2/run.ts replay recordings/<trial>.jsonl
```

Then `manifest.json` here for `tools/verify.py` (not written before real recordings exist).

## Results (written 2026-11-29)

Recorded on recording-pc in the night of 2026-11-26/27 by the recording chain: smoke `fix-git__SYFaYQP` (reward 0), then `qwen-code-0.25.2-rec1`. **Rewards 10/10.** **All 11 recordings replay token-, byte- and wire-identical** (the 10 tasks: 150 requests); `manifest.json` added; `tools/verify.py` (2026-11-29): 117 of 117 as expected.

| Trial | Reward | Requests |
|---|---|---|
| cobol-modernization__pv9acbg | 1 | 19 |
| constraints-scheduling__aV5cF5s | 1 | 7 |
| fix-git__KH5KTud | 1 | 14 |
| log-summary-date-ranges__msKoRWG | 1 | 9 |
| nginx-request-logging__h6VsPPU | 1 | 15 |
| openssl-selfsigned-cert__uiF7nqK | 1 | 12 |
| overfull-hbox__NGQRVpY | 1 | 43 |
| polyglot-c-py__5iaU2zG | 1 | 11 |
| regex-log__UngXKom | 1 | 11 |
| sqlite-db-truncate__qcyxkgS | 1 | 9 |
