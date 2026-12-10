# omp (oh-my-pi) 19.2.1, recording run 1 (prepared 2026-11-30, not run)

**Goal:** the first recordings of the original omp 19.2.1, to replay through the rebuild
(`harnesses/omp/19.2.1/run.ts replay`) for two verdicts: token-identical (main, handoff, title and card requests) and
wire-identical (every request the proxy recorded). Not a scored study: rewards are noted, nothing is compared.

**Decisions it follows:** the brief (`docs/briefs/entry-overnight.md`): the same 10 tasks and model as the earlier runs;
the user's decisions 10–17 and items 23–25 of `docs/overnight-2026-11-26.md`: version 19.2.1, as shipped (11 tools
with `web_search`, titles and title cards on), window and output limit as shipped (omp's 200,000 / 16,384 for an unknown
custom model, written into models.yml), high effort through omp's own settings (`--thinking high` on a model declared
`reasoning: true`), telemetry off where a setting exists and no model byte changes (OTLP export), everything pinned (the
release binary by sha256). Harbor 0.27.0 has no omp adapter, so the wrapper is ours (modelled on Harbor's `pi`
adapter and `runs/2026-11-25-pi-rec1/mouseion_pi.py`). Open for the user: `harnesses/omp/19.2.1/NOTES.md`, "For the
user" (nothing blocks the run).

## Setup

| Item | Value |
|---|---|
| Harness | omp `19.2.1`, the release binary `omp-linux-x64` (sha256 `e8b937f9…ca94feca`), our own Harbor 0.27.0 agent `mouseion_omp.py` (`OmpPrint` + the `mouseion_base.py` mixin) with `omp-models.yml` and `omp-config.yml` (here; on the PC in `~/mouseion/omp-rec1/`) |
| Install | as root `curl` if missing, then the binary from the GitHub release to `/usr/local/bin/omp`, checked by sha256 (the install fails on any other); as the agent `omp --version` (the Rust addon unpacks to `~/.omp/natives/19.2.1`, 145 MB, on the first start) |
| Config (`/tmp/harbor-omp-agent`, `PI_CODING_AGENT_DIR`) | `models.yml`: provider `kit`, `api: openai-completions`, `baseUrl` = the proxy with the trial's name, `apiKey: MOUSEION_PROXY_KEY` (the variable's name), model `kit.glm-5.3-flash` with `reasoning: true`, `contextWindow: 200000`, `maxTokens: 16384`; `config.yml`: `modelRoles.default: kit/kit.glm-5.3-flash`, `telemetry.otlpExportEnabled: false`, `startup.checkUpdate: false` |
| Command | `PI_CODING_AGENT_DIR=/tmp/harbor-omp-agent OMP_PROMPT_PERTURBATION=0 omp -p --mode json --model kit/kit.glm-5.3-flash --thinking high --session-dir /logs/agent/omp/sessions -- '<task>' </dev/null 2>/logs/agent/omp-stderr.txt \| { grep --line-buffered -v '"type":"message_update"' \|\| true; } > /logs/agent/omp.jsonl`, `MOUSEION_PROXY_KEY` in its environment |
| After the run | `agent/install.txt` (`omp --version`, the binary's sha256), `agent/home.tgz` (`/tmp/harbor-omp-agent`: omp's databases; `~/.omp/logs`), `agent/omp/sessions/*.jsonl` (omp's session with every message, reasoning, the title/card usage records), `agent/omp.jsonl` (print mode's events) |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions (`-m openai/kit.glm-5.3-flash --api-format openai_chat_completions`) |
| Effort | `high` on every main and handoff request; title and card requests `minimal` (omp's own) |
| Window, limits | omp's for an unknown custom model: 200,000 / 16,384; handoff compaction past 170,000 context tokens, speculative handoffs in the background from 148,750; `max_completion_tokens` lowered only when the prompt passes about 183,500 |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` |
| Proxy | as for the earlier runs (omp sends no probe and nothing outside `/v1/chat/completions` to the model endpoint; it looks up model-catalog hosts at start, which don't touch the proxy) |

**Expected in each recording** (from the static rebuild and its offline check against omp's own binary):
- main requests: `{"model","messages","stream":true,"stream_options":{"include_usage":true},"store":false,"tools",
  "max_completion_tokens":16384,"reasoning_effort":"high"}`, headers `User-Agent: omp/19.2.1`, `Accept:
  text/event-stream`, `X-Stainless-Timeout: 900`, `x-session-id: <UUIDv7>`; the 13.1k-character system prompt (with `- OS: linux <the PC's WSL
  kernel>` and `- Model: kit/kit.glm-5.3-flash`), 11 tools; the first user message in two text parts (the date/cwd
  `<system-reminder>`, then the task); earlier calls' arguments compact; reasoning back as `reasoning_content`;
  `content: ""` on tool-call turns;
- `<system-injection>` user messages and a re-send after a reasoning-only stop, an empty stop (reply dropped), a
  reasoning-only `length` stop (reply dropped), a stream cut after text; an identical re-send after a 429/5xx (up to 10), and after a request that got no answer within omp's 900 s
  first-event timeout (by the WSL clock, which runs fast: 5–10 % less by the proxy's; NOTES.md gap 19);
- on every `todo` call with `op: init`: a title request and then a card request (`temperature: 0`,
  `max_completion_tokens: 1024`, `reasoning_effort: "minimal"`, no tools, a second UUIDv7 session id), in the
  background;
- past 148,750 context tokens: handoff requests (`tool_choice: "none"`, `x-session-id: <id>:side:<16 hex>`), possibly
  concurrent with a main request, then the history replaced by "Context replaced. … <handoff>…</handoff>" plus the
  newest turn;
- loop-guard notices (`<system-interrupt …>`) and background-job notices (`<system-notice>`) as user messages;
- nothing after the last reply (a title or card still open is cut by omp itself).

**The rebuild doesn't cover** (NOTES.md gaps): subagents (`task`: whole child sessions with their own session ids;
a recording with one shows NOT IDENTICAL at the first child request), the stop-time decisions it takes from the
recording rather than computing (loop guards, which handoffs run when, per-turn pruning, leftover-process and
mid-run-todo reminders, background-job notices: replayed and prefix-checked), the exact o200k count behind
`max_completion_tokens` above ~183,500 tokens (taken from the recording within the copy's bounds).

## The run

`record-omp.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs Harbor,
undoes both on exit. Copy this folder to `~/mouseion/omp-rec1/` on the PC first. Smoke first:

```bash
ONLY="fix-git" JOB=omp-19.2.1-smoke ./record-omp.sh
```

It should confirm: the install (`install.txt`: `omp/19.2.1` and the sha256), the proxy URL with the trial name,
`reasoning_effort: "high"` accepted by KIT, `reasoning_content` in KIT's stream, the `<workstation>` OS line the
container reports, and a clean replay:

```bash
cd mouseion && node --import tsx harnesses/omp/19.2.1/run.ts replay recordings/<trial>.jsonl
```

Then the 10 tasks:

```bash
./record-omp.sh
```

`test_mouseion_omp.py` (run in a Harbor 0.27.0 venv) checks the wrapper offline: Harbor's `AgentFactory` builds it from
the run's options; a fake environment records the install, the uploaded models.yml and config.yml and the run command
(checked 2026-11-30: the install command with the sha256 check, both files equal to the templates with the trial's
URL, the key only in the run's environment, `install.txt` and `home.tgz` saved).

## Results

- Smoke `omp-19.2.1-smoke` (2026-11-30): `fix-git__gXjGh7F`, reward 1, 7 main requests: TOKEN-IDENTICAL, 7 of 7
  byte-identical, WIRE-IDENTICAL (`manifest.json`), after research correction 9 (earlier reasoning goes back only to a
  local base URL).
- `fix-git__SKhfa8P` (2026-12-01), reward 1, 13 main requests: TOKEN-IDENTICAL, 13 of 13 byte-identical,
  WIRE-IDENTICAL, after the fix for NOTES.md gap 19: seq 2 got no answer from KIT, omp gave up after 819.6 s by the
  proxy's clock (its 900 s first-event timeout) and sent the same bytes again as seq 3 (a 200). Not in `manifest.json`
  yet.

- Recording run 1 (2026-12-02): the smoke `fix-git__3shi9GV` and the 10 tasks of `omp-19.2.1-rec1`
  (cobol-modernization__kxKuPvB, constraints-scheduling__GGLbYbV, fix-git__2dxznoo, log-summary-date-ranges__h6KoRwB,
  nginx-request-logging__JJRSTCv, openssl-selfsigned-cert__JpYo5a8, overfull-hbox__TfjPyRe, polyglot-c-py__Mb24LGu,
  regex-log__eVJiGo5, sqlite-db-truncate__tVute5q): all TOKEN-IDENTICAL, every request byte-identical, WIRE-IDENTICAL
  (`manifest.json`; `python3 tools/verify.py --run omp-rec1`), after two fixes (NOTES.md gaps 2 and 20): without an
  `ssh` client in the container (every task but fix-git) omp's prompt leaves out the ssh:// line, and after an eval
  call in Python that finds no interpreter (regex-log, main 3 on) the eval tool offers JavaScript only.
