# Codex 0.162.1, recording run 1 (prepared 2026-11-26, not run)

**Goal:** the first recordings of the original Codex 0.162.1, to replay through the rebuild
(`harnesses/codex/0.162.1/`, Rust: `target/release/codex-rebuild replay`) for two verdicts: token-identical and
wire-identical (every request the proxy recorded). Not a scored study: rewards are noted, nothing is compared.

**Decisions it follows:** the brief (`docs/briefs/new-entry.md`): the same 10 tasks, model and effort as pi's,
Hermes's and OpenCode's run 1; Harbor's adapter as shipped apart from the wrapper's changes; the user's decision 11
(`docs/plan-automation.md` §4): the board's Codex settings, the window as shipped, telemetry off where a setting
exists and no model bytes change, everything pinned. Codex speaks only the Responses API: the proxy translates it to
KIT's Chat Completions and records Codex's own bytes (`proxy/README.md`, "Responses ↔ Chat Completions").

## Setup

| Item | Value |
|---|---|
| Harness | Codex `0.162.1` (npm `@openai/codex@0.162.1` → `@openai/codex-linux-x64` = `0.162.1-linux-x64`, static musl binary, sha256 `628e3548…92e1`, checked after install) via Harbor 0.27.0's `Codex` adapter, wrapper `mouseion_codex.py` + `mouseion_base.py` (here; on the PC in `~/mouseion/codex-rec1/`) |
| Wrapper changes | one recording id per trial (`__TRIAL__` → trial name in `config.toml`, which Harbor writes in Python, and in `OPENAI_BASE_URL`); the board config required (refuses to start without it); the binary's sha256 checked after install; after the run `codex --version`, `npm ls -g`, the binary's path and sha256 → `agent/install.txt`, and `config.toml` + `installation_id` → `agent/codex-home/` (copied in the run command, before Harbor deletes `$CODEX_HOME`) |
| Command (Harbor's) | `codex exec --dangerously-bypass-approvals-and-sandbox --skip-git-repo-check --model kit.glm-5.3-flash --json --enable unified_exec -c model_reasoning_effort=high -- <task>`, `CODEX_HOME=/installed-agent/codex-home`, cwd `/app` |
| Config (`--ak config=…`, written by Harbor to `config.toml`) | `model_provider = "mouseion"`; `[model_providers.mouseion]` `name`, `base_url` = the proxy, `env_key = "OPENAI_API_KEY"`, `wire_api = "responses"`; `web_search = "disabled"`; `[features] multi_agent = false`; `[analytics] enabled = false`. No model catalog |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Responses API (translated) |
| Thinking | `high` (`--ak reasoning_effort=high` → `-c model_reasoning_effort=high` → `reasoning: {"effort": "high", "summary": "auto"}`) |
| Window | as shipped: Codex's fallback metadata, 272,000 tokens, compaction at 244,800 (KIT's real window is not declared) |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `SETUP_TIMEOUT_X` (default 1) |
| Proxy | the user service on 192.0.2.1:8788 with the Responses translation (restarted on it 2026-11-26 evening) |

**Expected in each recording** (from the static rebuild; `harnesses/codex/0.162.1/NOTES.md`):
- only `POST /r/<trial>/v1/responses`, `translated: "responses"`; no WebSocket attempt, no model list, no title, no
  probe, nothing after the last reply;
- the first request about 29.5–30.7 KB: `model`, `stream`, `input` (base instructions as a `developer` message, the
  skills + permissions `developer` message, the `<environment_context>` user message with cwd `/app`, shell, date,
  `Etc/UTC`, then the task), 7 tools, `tool_choice`, `parallel_tool_calls: true`, `reasoning`, `store: false`,
  `include`, `prompt_cache_key`, `client_metadata` (key order differs per request);
- every later request: the history with the model's items under the proxy's ids (`rs_/msg_/fc_<hex>_<n>`) and
  `function_call_output` items with Codex's `fco_<UUIDv7>` ids;
- after KIT's `length` finish (`response.incomplete`): the same request again with what arrived; after a KIT 5xx:
  the same bytes again (up to 5 transport attempts, 6 stream attempts);
- a compaction (`request_kind: "compaction"`, `tools: []`) only if a trial's reported tokens pass 244,800. KIT's
  context window is probably smaller: an over-long request then gets KIT's 400, which Codex treats as a failed turn
  (`codex exec` exits 1), as it would any 400 (NOTES.md, "For the user").

**Known not pinned:** the curated-plugin sync at start (`git ls-remote` of github.com/openai/plugins, then
chatgpt.com; fails or succeeds independently; source says it can't change an API-key login's prompt or tools; the
first request shows it if it does); nvm's Node version. `install.txt` records the installed packages and the binary.

## Before the run

- Copy this folder to the PC (`~/mouseion/codex-rec1/`). `check_wrapper.py` (a Python with `harbor==0.27.0`,
  `PYTHONPATH=.`) prints every command and upload the wrapper makes, against a fake environment; checked here on
  2026-11-26 (config.toml with the trial's URL, the binary check, Harbor's command plus the copy).
- Build the replay runner on the homeserver: `cd harnesses/codex/0.162.1 && cargo build --release -j 4`.

## The run

`record-codex.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs Harbor,
undoes both on exit. Smoke first, on `fix-git` (`ONLY="fix-git" JOB=codex-0.162.1-smoke ./record-codex.sh`), to
confirm: the install (`install.txt`: `codex-cli 0.162.1`, the binary's sha256), the proxy URL with the trial name
(`agent/codex-home/config.toml`), `reasoning.effort: "high"` and the 7 tools in the first request, and a replay.

(to fill in)

## Results (written 2026-11-29)

Recorded on recording-pc in the night of 2026-11-26/27 by the recording chain: smoke `fix-git__eeLn6eE` (reward 1), then `codex-0.162.1-rec1`. **Rewards 8/10.** **All 11 recordings replay token-, byte- and wire-identical** (the 10 tasks: 155 requests); `manifest.json` added; `tools/verify.py` (2026-11-29): 117 of 117 as expected.

| Trial | Reward | Requests |
|---|---|---|
| cobol-modernization__zngGzpy | 1 | 17 |
| constraints-scheduling__da4rJAX | 0 | 5 |
| fix-git__vh5SxnQ | 1 | 10 |
| log-summary-date-ranges__dpArwqE | 0 | 6 |
| nginx-request-logging__kzddNP9 | 1 | 20 |
| openssl-selfsigned-cert__AgNcdQd | 1 | 7 |
| overfull-hbox__y7LnGy2 | 1 | 64 |
| polyglot-c-py__bs8zXL3 | 1 | 10 |
| regex-log__fV2H2zE | 1 | 5 |
| sqlite-db-truncate__gmnPocj | 1 | 11 |
