# Kilo CLI 7.8.32, recording run 1 (prepared 2026-11-30, recorded 2026-12-01)

**Goal:** the first recordings of the original Kilo CLI 7.8.32, to replay through the rebuild
(`harnesses/kilo/7.8.32/`, TypeScript: `node --import tsx harnesses/kilo/7.8.32/run.ts replay`) for two verdicts:
token-identical and wire-identical (every request the proxy recorded is one the copy sent). Not a scored study: rewards
are noted, nothing is compared.

**Decisions it follows:** the brief (`docs/briefs/entry-overnight.md`): the same 10 tasks, model and effort as the
earlier runs; the user's decisions 11 and 22 (`docs/plan-automation.md` §4, `docs/overnight-2026-11-26.md` item 22):
version 7.8.32 pinned, provider id `kit/…`, effort through a model entry with `reasoning: true` and `--variant high`,
telemetry off, the window as shipped (Kilo never compacts), the title modelled as the recording shows it. Harbor has no
Kilo adapter: our wrapper sits on Harbor's legacy `opencode` adapter (Kilo is an OpenCode 1.x descendant).

## Setup

| Item | Value |
|---|---|
| Harness | Kilo CLI `7.8.32` (`npm i -g @kilocode/cli@7.8.32`: the Node wrapper and, via its postinstall, the Bun binary of `@kilocode/cli-linux-x64@7.8.32`, sha256 `474675d0…3046`, checked after install) via our wrapper `mouseion_kilo.py` on Harbor 0.27.0's `OpenCode` adapter (`harbor/agents/installed/opencode.py`, sha256 `961a507d…e58d`) + `mouseion_base.py` (here; on the PC in `~/mouseion/kilo-rec1/`) |
| Wrapper changes | Kilo's package and binary check; config `~/.config/kilo/kilo.json` (Harbor's content + `reasoning: true`); `kilo` and `--auto` in the command; `KILO_FAKE_VCS=git`, XDG dirs under `/logs/agent/kilo/`, `KILO_TELEMETRY_LEVEL=off`; after the run `kilo --version`, `npm ls -g @kilocode/cli`, the binary's sha256 → `agent/install.txt`, `~/.config/kilo` and `~/.cache/kilo` → `agent/home.tgz` (the module docstring lists every change and why) |
| Command | `kilo --model=kit/kit.glm-5.3-flash run --format=json --variant high --thinking --auto -- '<task>' 2>&1 </dev/null \| stdbuf -oL tee /logs/agent/opencode.txt`; cwd `/app` |
| Environment | `OPENAI_API_KEY` = the proxy key (Harbor's destination for `--api-key-name MOUSEION_PROXY_KEY`), `KILO_FAKE_VCS=git`, `XDG_DATA_HOME=/logs/agent/kilo/xdg-data`, `XDG_STATE_HOME=/logs/agent/kilo/xdg-state`, `KILO_TELEMETRY_LEVEL=off` |
| Config | `{"provider":{"kit":{"models":{"kit.glm-5.3-flash":{"reasoning":true}},"options":{"baseURL":"http://192.0.2.1:8788/r/<trial>/v1","apiKey":"{env:OPENAI_API_KEY}"},"npm":"@ai-sdk/openai-compatible"}}}` |
| Model | `kit.glm-5.3-flash` through the recording proxy, Chat Completions (`@ai-sdk/openai-compatible`), `Authorization: Bearer` |
| Effort | `high` (`--ak reasoning_effort=high` → `--variant high` → `"reasoning_effort":"high"`; the title `"none"`) |
| Window, limits | as shipped: `max_tokens: 32000`; no window (context 0: no compaction); payload pruning past 1.25 MB of messages; no step limit |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` in the smoke and rec1, × 3 by default from 2026-12-01 (`${SETUP_TIMEOUT_X:-3}`: Harbor's 360 s ran out in one rec1 trial) |
| Proxy | the user service on 192.0.2.1:8788 |

**Expected in each recording** (from the static rebuild and its offline check against the shipped binary,
`harnesses/kilo/7.8.32/NOTES.md`):
- only `POST …/chat/completions`, nothing in `_root.jsonl` from Kilo (models.dev, ai-gateway.kilo.ai and a ripgrep
  download from GitHub go elsewhere, outside the proxy);
- first request `{"model","max_tokens":32000,"reasoning_effort":"high","messages","tools","tool_choice":"auto",
  "stream":true,"stream_options":{"include_usage":true}}`, ~65 KB: the system prompt (soul, default prompt, `<env>`
  with `Is directory a git repo: yes`, the date, `Global config: /root/.config/kilo/`, the board's instructions,
  `Instructions from: …` if the task has AGENTS.md/CLAUDE.md, the kilo-config skill), the user message as two text
  parts (the task; `<environment_details>` with the message time, `/app`, `/` or the repo root), 23 tools;
- earlier replies with `reasoning_content` and `content: null` when they have calls and no text; argument texts
  re-serialised (`JSON.stringify` of the parsed input) or `{"value": …}`; tool results as plain text;
- identical re-sends after a 5xx/429; a stream KIT cuts before its finish reason ends the turn;
- **no title request** (telemetry off: Kilo exits about 0.1 s after its last reply, before the forked title goes out).
  If one appears it is cut off (`client_disconnected`) or complete; the replay accepts all three.

**Watch in the smoke:** Kilo's exit code. In a task folder that isn't a git repository, `KILO_FAKE_VCS=git` made
`kilo run` exit 1 offline (an EPIPE from a git child at exit, after all requests); with Harbor's `pipefail` the trial
would then end with `NonZeroAgentExitCodeError` (NOTES.md "For the user" item 2). `fix-git` has a repository, so check
the exit in `trial.log` / `result.json` of a second task too (e.g. `ONLY="regex-log"`).

**The rebuild doesn't cover yet** (NOTES.md gaps 7, 12): titles of tools other than bash/read/write/edit/glob/grep/
task/skill/todowrite in a title's user text (only matters if a title is sent), payload pruning past 1.25 MB.

**Known not pinned:** Node 22 from nvm (Harbor's), the task image's shell and tools, the models.dev catalog Kilo
refreshes at start (no effect on the requests with provider `kit`).

## Before the run

- Copy this folder to the PC (`~/mouseion/kilo-rec1/`). `check_wrapper.py` (a Python with `harbor==0.27.0`,
  `PYTHONPATH=.`, argv `OUTDIR [kwargs json]`) prints every command the wrapper makes against a fake environment;
  checked here on 2026-11-30: the install (Kilo's package, the binary's sha256), `kilo.json` with the trial's URL and
  `reasoning: true`, the run command with `--variant high --thinking --auto`, the environment (`KILO_FAKE_VCS`, XDG
  under `/logs/agent/kilo/`, telemetry off), `install.txt` and `home.tgz`; without `version=7.8.32` it refuses to
  start.
- The PC's Harbor must be 0.27.0 (the `opencode` adapter's sha256 `961a507d…e58d`).

## The run

`record-kilo.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs Harbor,
undoes both on exit. Smoke first:

```bash
ONLY="fix-git" JOB=kilo-7.8.32-smoke ./record-kilo.sh
```

It should confirm: the install (`install.txt`: `7.8.32`, the binary's sha256), the proxy URL with the trial name,
`max_tokens: 32000`, `reasoning_effort: "high"` and 23 tools in the first request, Kilo's exit code, and a replay of
the smoke recording:

```bash
cd mouseion && node --import tsx harnesses/kilo/7.8.32/run.ts replay <recordings>/<trial>.jsonl
```

- **Smoke** `kilo-7.8.32-smoke` (fix-git), 2026-12-01 12:12–12:35 UTC: reward 1; fix-git__2AJ5CA8, 12 requests,
  TOKEN- and WIRE-IDENTICAL, all byte-identical.
- **The run** `kilo-7.8.32-rec1` (10 tasks, 4 at once), 12:35–13:42 UTC: 6 trials ran, **4 failed in Harbor's setup
  and sent nothing** (constraints-scheduling, overfull-hbox, polyglot-c-py, regex-log: apt's "Package 'nodejs' has no
  installation candidate", an `AgentSetupTimeoutError` after 360 s, a `NetworkConnectionError`). KIT left 7 requests
  without an answer until Kilo's 300 s request timeout (seen by the proxy as `client_disconnected` after 272.5 s; see
  below); Kilo retried each 5 s later, as the replay expects.

## Results

**All 7 recordings (smoke + 6 tasks) replay TOKEN-IDENTICAL and WIRE-IDENTICAL, every request byte-identical: 86
requests** (verified 2026-12-01, after the rebuild's gap-16 fix; cobol-modernization's ends where Harbor's agent
timeout cut Kilo off: AS FAR AS RECORDED). Rewards 5 of 6 that ran (cobol-modernization 0). No title request (telemetry
off, as expected); nothing but `POST …/chat/completions`.

| Recording | Reward | Main requests (failed, retried) | Tokens | Wire |
|---|---|---|---|---|
| fix-git__2AJ5CA8 (smoke) | 1 | 12 | identical | identical |
| cobol-modernization__k9fQ8wU | 0 | 17 (6 without answer) | identical as far as recorded | identical as far as recorded |
| fix-git__mq2qbk3 | 1 | 10 | identical | identical |
| log-summary-date-ranges__N6Bg4g6 | 1 | 7 (2 without answer) | identical | identical |
| nginx-request-logging__4Eo3SxW | 1 | 17 | identical | identical |
| openssl-selfsigned-cert__7MMNB6M | 1 | 11 | identical | identical |
| sqlite-db-truncate__noPzuaZ | 1 | 12 | identical | identical |

**What the first replay found** (2026-12-01; `harnesses/kilo/7.8.32/NOTES.md` gap 16, SPEC-DIFF K7): two recordings
differed from their third and fourth request on, both because the PC's wall clock stepped back while Kilo created a
message or part. Kilo sends its history in its store's order: messages by `time.created`, parts by clock-based ids,
each answer split at its step start. In log-summary__N6Bg4g6 the first answer was created after a step and sorts
before the user's task (Kilo's request 4 starts with the assistant message, the task third); in cobol__k9fQ8wU the
third call of the first answer (bash) sorts before the answer's step start, so Kilo sends it as an assistant message
of its own before the other two calls (read, read) and their reasoning. Neither came from the retries. The wire now
rebuilds the store order; the replay reads each step from Kilo's request and reports it
(`main 4: Kilo's clock stepped back before a message was created: …`). The static check reproduces both with the
shipped binary (scenarios s10-clock-parts, s11-clock-message, the clock stepped through an LD_PRELOAD shim): ALL OK.

**The PC's clock** (for the user, NOTES.md "For the user" item 5): in the five clean trials Kilo's `Message time` lay
1–3 s before the first request reached the proxy; in the two that differ, 4–6 s after it. Kilo's 300 s timeout fired
after 272.5 s by the proxy's clock in all 7 cases, and its 5 s retry pause took about 4.8 s: consistent with the WSL
clock running about 10 % fast and being stepped back by a time sync.

**The 4 setup failures** (a note): Harbor's `OpenCode` adapter, which the wrapper keeps, runs `apt-get update &&
apt-get install -y curl nodejs npm` (`ensure_system_dependencies`, for images without them; on glibc images nvm's
Node 22 is then installed and used, the apt Node only matters on musl), then nvm and `npm i -g @kilocode/cli@7.8.32`.
`apt-get update` already comes first, so "no installation candidate" means the update itself didn't get the package
lists (the same minutes as the `NetworkConnectionError` and KIT's unanswered requests): a network failure, not the
wrapper's. Changes considered: a longer setup timeout is safe (it changes nothing Kilo sends) and is now the default
(`SETUP_TIMEOUT_X` 3, as OpenCode 2.2.7's re-run used); skipping apt's `nodejs`/`npm` on glibc images would remove the
slowest step but changes the task container the model works in (apt's npm brings further packages), so not made.
Re-run the four alone, after copying `record-kilo.sh` to the PC:

```bash
ONLY="constraints-scheduling overfull-hbox polyglot-c-py regex-log" JOB=kilo-7.8.32-rec1-rest ./record-kilo.sh
```

**Second run, night of 2026-12-01/02 (smoke fix-git__WfieK5f + 10 tasks, all ran): all 11 replay TOKEN- and
WIRE-IDENTICAL, every request byte-identical** (`python3 tools/verify.py --run kilo`: 11 of 11, 2026-12-02). Three
recordings show clock steps again (cobol-modernization__8LzCtZj, fix-git__ssBUfTX, constraints-scheduling__mmVyGtc);
fix-git__ssBUfTX needed one more case in the replay's reader (a step between an answer's reasoning and its text,
leaving a block without calls; scenario s12-clock-text). `manifest.json` lists this run's 11 recordings; the first
run's 7 replay identically too but stay out of the manifest.
