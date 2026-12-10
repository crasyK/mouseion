# Cline CLI 3.0.75, recording run 1 (prepared 2026-11-30, not run)

**Goal:** the first recordings of the original Cline CLI 3.0.75, to replay through the rebuild
(`harnesses/cline/3.0.75/`, TypeScript: `node --import tsx harnesses/cline/3.0.75/run.ts replay`) for two verdicts:
token-identical and wire-identical (every request the proxy recorded is one the copy sent). Not a scored study: rewards
are noted, nothing is compared.

**Decisions it follows:** the brief (`docs/briefs/entry-overnight.md`): the same 10 tasks, model and effort as the
earlier runs; Harbor's adapter as shipped apart from the wrapper's changes; the user's decisions 11 and 21
(`docs/plan-automation.md` §4, `docs/overnight-2026-11-26.md` items 19, 21): version 3.0.75 pinned, the auto-update off,
Chat Completions through `cline auth -p openai-compatible … -b <proxy>` (Harbor's `-P openai` would be OpenAI's
Responses API, and the adapter refuses a base URL), windows as shipped, side calls as shipped, telemetry off where a
setting exists and no model bytes change.

## Setup

| Item | Value |
|---|---|
| Harness | Cline CLI `3.0.75` (`npm install -g cline@3.0.75`: the Node wrapper `cline` and the Bun binary `@cline/cli-linux-x64@3.0.75`, sha256 `f63e3073…58fe`, checked after install) via Harbor 0.27.0's `ClineCli` adapter, wrapper `mouseion_cline.py` + `mouseion_base.py` (here; on the PC in `~/mouseion/cline-rec1/`) |
| Wrapper changes | provider `openai-compatible` (`-P`, `PROVIDER`) and `cline auth -p openai-compatible -k "$API_KEY" -m "$MODELID" -b http://192.0.2.1:8788/r/<trial>/v1` after Harbor's setup; `cline_version=3.0.75` required, no source-build fallback, the binary's sha256 checked; `CLINE_NO_AUTO_UPDATE=1`; `global-settings.json` `{"telemetryOptOut": true}`; after the run `cline --version`, `npm ls -g cline`, the SDK packages, the binary's sha256 and `providers.json` (key removed) → `agent/install.txt`, `~/.cline/data/{sessions,db,logs,globalState.json,settings/global-settings.json}` → `agent/home.tgz` (never `providers.json`: it holds the key) |
| Command (Harbor's, provider changed) | `cline -P openai-compatible -k "$API_KEY" -m "$MODELID" --json --yolo --thinking high -- '<task>' < /dev/null 2>&1 \| stdbuf -oL tee /logs/agent/cline.txt`; cwd `/app` |
| Environment | `PROVIDER=openai-compatible`, `API_KEY` = the proxy key (Harbor's, from `OPENAI_API_KEY`), `MODELID=kit.glm-5.3-flash`, `CLINE_WRITE_PROMPT_ARTIFACTS=1`, `CLINE_PROMPT_ARTIFACT_DIR=/logs/agent`, `CLINE_NO_AUTO_UPDATE=1` |
| Config | Harbor's `~/.cline/data/globalState.json` (`welcomeViewCompleted`, `isNewUser: false`); `settings/providers.json` from `cline auth` (provider, key, model, base URL); `settings/global-settings.json` (telemetry opt-out) |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions (`@ai-sdk/openai-compatible`), `Authorization: Bearer` |
| Thinking | `high` (`--ak reasoning_effort=high` → `--thinking high` → `"reasoning_effort":"high"`) |
| Window, limits | as shipped: no `max_tokens`; the window unknown to Cline (no auto compaction); no step limit; mistake limit 3, loop guard 5 |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` |
| Proxy | the user service on 192.0.2.1:8788 |

**Expected in each recording** (from the static rebuild and its offline check against the published package):
- only `POST …/chat/completions`, nothing in `_root.jsonl` from Cline (no probe, no title, no model listing);
- first request `{"model","reasoning_effort":"high","messages","tools","tool_choice":"auto","stream":true,
  "stream_options":{"include_usage":true}}`, ~14.4 KB: the yolo system prompt (`/app`, the en-US date, `# Rules` with
  the task's AGENTS.md if it has one), the task, then the `[SYSTEM] This run is not complete …` reminder; 4 tools;
- earlier replies with `reasoning_content` and `content: null` when they have calls and no text; tool results as JSON
  records, strings cut at 8,000 characters (read_files 50,000); the reminder again after every reply without calls;
- identical re-sends after a 408/409/429/5xx, an empty reply or a stream without a finish reason;
- the run ends in the turn that calls `submit_and_exit` (no request after it), or after 3 failing turns in a row, or
  at the 5th identical call; nothing is sent after the last reply, so no wait after exit.

**The rebuild doesn't cover yet** (`harnesses/cline/3.0.75/NOTES.md` gaps 3, 8): basic compaction is taken from the
recording (a provider overflow at KIT's 524,288 tokens, or a text-only reply cut at the output limit); the stale-read
rewrite (≥ 64 KiB of superseded full-file reads) would show as a difference there.

**Known not pinned:** Node 22 from nvm (Harbor's), the task image's shell and tools.

## Before the run

- Copy this folder to the PC (`~/mouseion/cline-rec1/`). `check_wrapper.py` (a Python with `harbor==0.27.0`,
  `PYTHONPATH=.`, argv `OUTDIR`) prints every command the wrapper makes against a fake environment; checked here on
  2026-11-30: the install (no fallback, the sha256 check), the setup with the opt-out and `cline auth` with the trial's
  URL, the run command with `-P openai-compatible` and `--thinking high`, the environment, `install.txt` and `home.tgz`;
  without `cline_version=3.0.75` it refuses to start.
- The PC's Harbor must be 0.27.0 (the adapter's sha256 `af4fe356…7ed2`).

## The run

`record-cline.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs Harbor,
undoes both on exit. Smoke first:

```bash
ONLY="fix-git" JOB=cline-3.0.75-smoke ./record-cline.sh
```

It should confirm: the install (`install.txt`: `3.0.75`, the binary's sha256, `providers.json` with the trial's base
URL and the key removed), the proxy URL with the trial name, `reasoning_effort: "high"` and 4 tools in the first
request, and a replay of the smoke recording:

```bash
cd mouseion && node --import tsx harnesses/cline/3.0.75/run.ts replay <recordings>/<trial>.jsonl
```

(to be filled in after the run)

## Results

(to be filled in after the run)
