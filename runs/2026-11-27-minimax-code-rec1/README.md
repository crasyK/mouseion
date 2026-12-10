# MiniMax Code (mcode) 0.7.10, recording run 1 (prepared 2026-11-30, not run)

**Goal:** the first recordings of the original MiniMax Code 0.7.10, to replay through the rebuild
(`harnesses/minimax-code/0.7.10/run.ts replay`) for two verdicts: token-identical (the token-count probe, main and
checkpoint requests) and wire-identical (every request the proxy recorded). Not a scored study: rewards are noted,
nothing is compared.

**Decisions it follows:** the brief (`docs/briefs/entry-overnight.md`): the same 10 tasks and model as the earlier runs;
the user's decision 11 and item 38 of `docs/overnight-2026-11-26.md`: version 0.7.10, effort high through
`thinking.defaultEffort` in the model entry, Harbor's `mcode` adapter as it ships, MiniMax's metrics as shipped (no
network rule), windows as shipped, everything pinned (the npm tarball by sha256). **Item 38's premise about Harbor's
`printf` was wrong** (`harnesses/minimax-code/0.7.10/NOTES.md`, correction 1): as Harbor really runs it, the line
writes valid YAML and `web_search` is *not* offered (19 tools). The wrapper keeps the adapter as it ships, which is
what item 38 asks; the tool list differs from what the item expected. Open for the user: NOTES.md, "For the user".

## Setup

| Item | Value |
|---|---|
| Harness | MiniMax Code `0.7.10` (npm `@minimax-ai/code@0.7.10`, tarball sha256 `40e783dd6ede61f03f1f7dd8c26cc8547b372ae7d8fa2592d685b10e7e72f7fe`), Harbor 0.27.0's `MCode` adapter with the `mouseion_base.py` mixin: `mouseion_minimax_code.py` (`MouseionMCode`) and `config-patch.awk` (both here; on the PC in `~/mouseion/minimax-code-rec1/`) |
| Install | as root `curl`, `coreutils` if missing; as the agent nvm 0.40.2, **`nvm install 22.23.1`** (Harbor: the newest 22.x), `npm pack @minimax-ai/code@0.7.10` into /tmp, **`sha256sum -c`** against the pin, `npm install -g --before=2026-11-26T17:00:00Z /tmp/minimax-ai-code-0.7.10.tgz` (scripts on, as Harbor runs them: better-sqlite3's prebuilt binding and ripgrep's binary come from GitHub), `mcode --version` |
| Configure | Harbor's: `mcode provider remove/add` (custom provider `harbor-openai`, `--base-url` = the proxy with the trial's name, `--api-format openai-completions`, `--model kit.glm-5.3-flash`, `--api-key-env OPENAI_API_KEY`), `sed` of defaultModel, `cp` to `harbor-config.yaml`, the append of `agents.default.features.webSearch: false`; then the wrapper's `config-patch.awk`: `thinking: {effortOptions: [low, medium, high], defaultEffort: high}` under the model, `dataContribution.enabled: false` (fails the trial if the layout differs) |
| Command | `export MCODE_DISABLE_TELEMETRY=1 MCODE_DISABLE_EVAL_CAPTURE=1; . ~/.nvm/nvm.sh; mcode exec --model custom_provider:harbor-openai/kit.glm-5.3-flash --config /tmp/harbor-mcode/harbor-config.yaml --permission full --output-format stream-json '<task>' 2> >(tee /logs/agent/mcode.stderr >&2) < /dev/null \| tee /logs/agent/mcode.jsonl`, with `OPENAI_API_KEY` (the proxy key) and `MINIMAX_DATA_DIR=/tmp/harbor-mcode` |
| After the run | `agent/install.txt` (Node, `mcode --version`, the tarball's sha256, `npm ls -g --all`, harbor-config.yaml with the apiKey line redacted), `agent/home.tgz` (`/tmp/harbor-mcode` without `config.yaml` and `harbor-config.yaml`, which hold the key in plain text: sessions, compaction snapshots, tool outputs, observability logs) |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions (`-m openai/kit.glm-5.3-flash --api-format openai_chat_completions`) |
| Effort | `reasoning_effort: "high"` on every request (as Harbor ships it: `"medium"`) |
| Window, limits | as shipped for a custom model: 200,000 / 16,384 (`max_completion_tokens: 16384`), compaction when the context passes 174,435 tokens |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` |
| Proxy | as for the earlier runs; it forwards mcode's `POST …/v1/responses/input_tokens` probe as is (not `/v1/responses`): KIT's answer (404 or 405 expected) is recorded as shipped |
| Outside the proxy | mcode's unauthenticated GETs to `agent.minimax.cn` at start (models.dev catalog, managed model list, a content-review flag) and its runtime-metrics POSTs every few seconds go out from the container (item 38: they stay); install-time downloads from npm and GitHub |

**Expected in each recording** (from the static rebuild and its offline check against mcode's own code):
- first, keyed, `POST /v1/responses/input_tokens` with `{"model","input":[{"role":"developer",…},{"role":"user","content":[{"type":"input_text","text":"."}]}]}`
  (once per trial, concurrently with the first chat request);
- main requests: `{"model","messages","stream":true,"stream_options":{"include_usage":true},"store":false,
  "max_completion_tokens":16384,"tools","reasoning_effort":"high"}`, the developer prompt (about 19,300 characters,
  with `/app`, `Is a git repository: true|false`, the container's bash and OS, `activeDataDir: /tmp/harbor-mcode`,
  the `mcode-tools-master` skill listed: mcode-tools starts, its lease socket fits under the short data dir),
  the deferred-tool catalog (a string), the agent context with the task in one text part; 19 tools with
  `strict: false`; earlier calls' arguments compact (`{"command":"ls"}` though KIT writes spaces; truncated text
  completed); reasoning back as `reasoning_content`; `User-Agent: MiniMaxCode`, `X-Mavis-*`, the OpenAI SDK's
  `X-Stainless-*` (`X-Stainless-Runtime-Version: v22.23.1`);
- an identical re-send after any failure before output (HTTP error, error frame, broken stream, empty reply), at most
  10 within 300 s;
- user messages between steps: a runaway-guard reminder (a string; the third identical call in a row, once per
  run), a todo reminder (text parts; ten iterations after the last todowrite while items are open), a
  background-task-finished notice (text parts; a command over 60 s moves to the background);
- past 174,435 tokens: a checkpoint request (the main request plus the checkpoint instruction, tools kept), then
  developer, summary, catalog, session-id reminder;
- nothing after the last reply.

**The rebuild doesn't cover** (NOTES.md gaps 11, 12, 13): the explore and other sub-agents (`task`), a lowered
`max_completion_tokens` near the window, tool-result archiving in place (not seen up to 431 KB of context). A recording
with one of these shows NOT IDENTICAL at that request, or names the sub-agent's requests as not rebuilt.

## The run

`record-minimax-code.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs
Harbor, undoes both on exit. Copy this folder to `~/mouseion/minimax-code-rec1/` on the PC first. Smoke first:

```bash
ONLY="fix-git" JOB=minimax-code-0.7.10-smoke ./record-minimax-code.sh
```

It should confirm: the install (`install.txt`: `0.7.10`, `v22.23.1`, the sha256 check passed), the patched config
(thinking high, webSearch false, dataContribution false), the probe and KIT's answer to it, `reasoning_effort: "high"`
and role `developer` accepted by KIT, `reasoning_content` in KIT's stream, and a clean replay
(`node --import tsx harnesses/minimax-code/0.7.10/run.ts replay recordings/<trial>.jsonl`). Then the 10 tasks:

```bash
./record-minimax-code.sh
```

`test_mouseion_minimax_code.py` (run in a Harbor 0.27.0 venv) checks the wrapper offline: Harbor's `AgentFactory`
builds it from the run's options, a fake environment records the install, configure and run commands, and the
configure step's tail (Harbor's `sed`, `cp`, `printf` and the wrapper's patch) runs for real on a config laid out as
`mcode provider add` 0.7.10 writes it (checked 2026-11-30: all as intended; another layout fails the step).

## Results

**Smoke (2026-11-30):** `recordings/fix-git__bfoesG5.jsonl`, reward 1, 11 requests (the probe, KIT answered 405, and
10 main). Its first replay was NOT IDENTICAL in every request: the developer prompt listed the `mcode-tools-master`
skill and the agent context carried mcode's long mcode-tools reminder, because in Harbor's container mcode's
mcode-tools integration starts (its lease socket fits under `/tmp/harbor-mcode`), whereas the research's and the
static check's runs used a data dir too long for it (NOTES.md gap 22, correction 8). After the fix (host values
`MCODE_TOOLS` / `MCODE_TOOLS_OFF`, a short data dir in the static check, which is ALL OK again with 12 scenarios):
**token-identical (11 of 11 byte-identical) and wire-identical.** Host values seen: `/app/personal-site`, git `true`,
bash 5.2.15, Debian 12 on kernel `6.18.58.1-microsoft-standard-WSL2`; no compaction. The wrapper is unchanged.

The 10 tasks: not run yet.
