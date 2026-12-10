# Continue CLI 1.5.47, recording run 1 (prepared 2026-11-30; smoke recorded 2026-12-01)

**Goal:** the first recordings of the original Continue CLI (`cn`) 1.5.47, to replay through the rebuild
(`harnesses/continue-cli/1.5.47/run.ts replay`) for two verdicts: token-identical (main and compaction-summary
requests, with cn's headers) and wire-identical (every recorded request is one the copy sends). Not a scored study:
rewards are noted, nothing is compared.

**Decisions it follows:** the brief (`docs/briefs/entry-overnight.md`): the same 10 tasks and model as the earlier runs;
decision 11 (effort high through the harness's own settings, everything pinned, telemetry off where a setting exists,
windows as shipped) and item 36 of `docs/overnight-2026-11-26.md`: `--auto` (without it headless mode has no Write or
Edit), effort via `requestOptions.extraBodyProperties: {reasoning_effort: high}`, Node 22.23.1 and the tarball pinned,
the start-up `api.continue.dev/cn/info` fetch stays. Harbor 0.27.0 has no Continue adapter, so the wrapper is ours
(research/continue-cli-versions/harbor.md). Open for the user: `harnesses/continue-cli/1.5.47/NOTES.md`, "For the user"
(nothing blocks the run).

## Setup

| Item | Value |
|---|---|
| Harness | Continue CLI `1.5.47` (npm `@continuedev/cli`, tarball sha256 `bcf43fd5…3724`, bundle `dist/index.js` sha256 `500cf1ae…e5d6`), our own Harbor 0.27.0 agent `mouseion_continue.py` (`ContinueHeadless` + the `mouseion_base.py` mixin) |
| Install | `curl` as root if missing; as the agent: nvm v0.40.2 + Node **22.23.1** (Harbor's snippet), `~/.mouseion-cn/` with `cn-package.json` + `cn-package-lock.json` (this folder; the static check's `checks/install/`, compared by it), `npm ci --ignore-scripts` (checks the tarball's sha512), the bundle's sha256, `cn` linked into `~/.local/bin`, `cn --version`. git is not installed (NOTES "For the user" 2) |
| Config (`~/.mouseion-cn/config.yaml`) | `cn-config.yaml` (this folder) with the model and the base URL filled in, written by a shell command (the trial's name in the URL): one model `kit.glm-5.3-flash`, `provider: openai`, `apiBase` = the proxy, `apiKey: ${{ secrets.MOUSEION_PROXY_KEY }}` (from the environment; no key in the file), role `chat`, `requestOptions.extraBodyProperties: {reasoning_effort: high}`; no `contextLength`/`maxTokens`, rules, MCP or hub blocks |
| Command | `cn -p --auto --config ~/.mouseion-cn/config.yaml '<task>' </dev/null 2>/logs/agent/cn-stderr.txt \| stdbuf -oL tee /logs/agent/cn.txt` in the task's working directory, Node 22.23.1 (`nvm use`), with `MOUSEION_PROXY_KEY` and `CONTINUE_CLI_ENABLE_TELEMETRY=0` |
| After the run | `agent/install.txt` (Node, `cn --version`, the bundle's sha256, `npm ls --all`, the config), `agent/home.tgz` (`~/.continue`: the session with the whole history, `logs/cn.log`, `permissions.yaml`; no key in them, checked offline) |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions (`-m openai/kit.glm-5.3-flash --api-format openai_chat_completions`) |
| Effort | `"reasoning_effort":"high"`, the last key of every request (main and summary) |
| Window, limits | as shipped: 200,000-token window, compaction at about 121,000 estimated tokens, no `max_tokens` on the wire, no step limit |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` |
| Proxy | as for the earlier runs (cn sends nothing to the proxy but `POST /v1/chat/completions`) |

**Expected in each recording** (from the static rebuild and its offline check against the package):
- steps: `{"model","messages","stream":true,"tools","stream_options":{"include_usage":true},"reasoning_effort":"high"}`,
  headers `user-agent: ls/JS 5.23.2`, `x-stainless-runtime-version: v22.23.1`; the 1.4 KB system prompt
  (`Working directory: /app`, `Is directory a git repo` from the image's git, the UTC date, the git status snapshot,
  any AGENTS.md/CLAUDE.md), the task verbatim, 11 tools (12 with Search if the image has `rg`); earlier calls'
  arguments compact in the model's key order; no reasoning sent back;
- identical re-sends after HTTP errors and after a request abandoned without a response (the SDK's 600 s timeout;
  `x-stainless-retry-count` 1, 2) and cn's backoff (count 0);
- a compaction only past ~121,000 estimated tokens: the conversation plus Continue's summary prompt, then
  `[system, assistant(summary)]` (the task gone) and a `continue` message when the model stops;
- endings: the model's final answer; Exit (exit 1); AskQuestion (exit 0, the trial stops at once); a Bash command
  cn's security policy blocks (`sudo`, `chmod 775/777`, `cp -rf … /usr/…`, `exec`, `eval`, …) answered `Command
  blocked by security policy`, then the run ends (NOTES correction 1);
- outside the endpoint: the start-up GET to `api.continue.dev/cn/info` (not recorded by the proxy);
- nothing after the last reply.

**The rebuild doesn't cover** (NOTES.md gaps 16–17): a summary reply with tool calls, reused call ids; pruning before a
main request is ported but not provoked offline.

## The run

`record-continue-cli.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs
Harbor, undoes both on exit. Copy this folder to `~/mouseion/continue-cli-rec1/` on the PC first. The key comes from
`MOUSEION_PROXY_KEY`, else `~/.config/mouseion/proxy-key`. Smoke first:

```bash
ONLY="fix-git" JOB=continue-cli-1.5.47-smoke ./record-continue-cli.sh
```

It should confirm: the install (`install.txt`: `v22.23.1`, `1.5.47`, the bundle's sha256 `OK`), the proxy URL with the
trial name, `reasoning_effort: "high"` accepted by KIT, KIT's ids and stream read by cn, and a clean replay
(`node --import tsx harnesses/continue-cli/1.5.47/run.ts replay recordings/<trial>.jsonl`). Then the 10 tasks:

```bash
./record-continue-cli.sh
```

`test_mouseion_continue.py` (run in a Harbor 0.27.0 venv) checks the wrapper offline: Harbor's `AgentFactory` builds
it from the run's options; a fake environment records the install, the config command (run for real into a scratch
HOME) and the run command (checked 2026-11-30: WRAPPER OK).

## Results

**Smoke (2026-12-01), `fix-git__aZXiJ7n`:** reward 1, 9 requests, all `POST /v1/chat/completions` (main). Replay:
**TOKEN-IDENTICAL and WIRE-IDENTICAL** (9 of 9 byte-identical, all with cn's headers):

```bash
node --import tsx harnesses/continue-cli/1.5.47/run.ts replay recordings/fix-git__aZXiJ7n.jsonl
```

The first replay stopped at seq 6 ("cn's run ended during request seq 6"): KIT was slow, and cn abandoned seq 6
after 559 s without any response (`status: null`, `client_disconnected`); 0.6 s later seq 7 sent the same 14,261 bytes
with `x-stainless-retry-count: 1`, got its answer, and the run went on (seqs 8–9). That is the OpenAI SDK's retry of a
request abandoned before its response headers (its 600 s timeout, or a dropped connection, which takes the same
path), not the end of the run; the runner now checks such a resend (bytes and retry count) and continues
(`harnesses/continue-cli/1.5.47/NOTES.md`, correction 6, gap 14; static check scenarios s14 and s15). Expect it again
whenever KIT takes about 10 minutes to start a reply; three abandoned attempts in a row end a trial (`Connection
error.`, exit 1). The 10 tasks: not run yet.
