# MiMo Code 0.1.17, recording run 1 (recorded 2026-11-30)

**Goal:** the first recordings of the original MiMo Code 0.1.17, to replay through the rebuild
(`harnesses/mimo-code/0.1.17/`, TypeScript: `node --import tsx harnesses/mimo-code/0.1.17/run.ts replay`) for two
verdicts: token-identical and wire-identical (every request the proxy recorded is one the copy sent). Not a scored
study: rewards are noted, nothing is compared.

**Decisions it follows:** the brief (`docs/briefs/entry-overnight.md`): the same 10 tasks, model and effort as the
earlier runs; the user's decisions 10–17 (`docs/plan-automation.md` §4) and item 22 of `docs/overnight-2026-11-26.md`:
version 0.1.17, provider id `kit/…`, effort through `--ak variant=high` + a `mimo_config` overlay, install from the
GitHub release asset pinned by sha256, analytics off, the window as shipped (MiMo assumes 1,000,000 and writes a
checkpoint every 45,000 tokens), KIT accepts `max_tokens: 128000` (checked 2026-11-26).

**Licence:** MIT plus Xiaomi's `USE_RESTRICTIONS.md` (`harnesses/mimo-code/0.1.17/NOTES.md`). Recording benchmark runs
in sandboxed containers is within it; the recordings and the entry stay local until the user decides.

## Setup

| Item | Value |
|---|---|
| Harness | MiMo Code `0.1.17`: the release asset `mimocode-linux-x64.tar.gz` from GitHub (archive sha256 `0e08c70e…52b0`, binary `mimo` sha256 `b8967935…e3e4`, both checked at install) via our wrapper `mouseion_mimo.py` on Harbor 0.27.0's `MiMo` adapter (`harbor/agents/installed/mimo.py`, sha256 `584307fd…55ac`) + `mouseion_base.py` (here; on the PC in `~/mouseion/mimo-code-rec1/`) |
| Wrapper changes | the pinned GitHub install in place of `curl https://mimo.xiaomi.com/install \| bash` (unpinned "latest" from Xiaomi's Beijing FDS); the `high` variant overlay in `mimocode.json`; `MIMOCODE_ENABLE_ANALYSIS=false`; after the run `mimo --version` and the binary's sha256 → `agent/install.txt`, `~/.config/mimocode` and `~/.cache/mimocode` → `agent/home.tgz` (the module docstring lists every change and why) |
| Command | `mimo --model=kit/kit.glm-5.3-flash run --format=json --variant high --thinking --dangerously-skip-permissions -- '<task>' 2>&1 </dev/null \| stdbuf -oL tee /logs/agent/mimo.txt`; cwd `/app` |
| Environment | `OPENAI_API_KEY` = the proxy key (Harbor's destination for `--api-key-name MOUSEION_PROXY_KEY`), `MIMOCODE_FAKE_VCS=git`, `XDG_DATA_HOME=/logs/agent/mimo/xdg-data`, `XDG_STATE_HOME=/logs/agent/mimo/xdg-state`, `MIMOCODE_ENABLE_ANALYSIS=false` |
| Config | `{"provider":{"kit":{"models":{"kit.glm-5.3-flash":{"variants":{"high":{"reasoningEffort":"high"}}}},"options":{"baseURL":"http://192.0.2.1:8788/r/<trial>/v1","apiKey":"{env:OPENAI_API_KEY}"},"npm":"@ai-sdk/openai-compatible"}}}` (rendered by Harbor's own code, `check_wrapper.py`) |
| Model | `kit.glm-5.3-flash` through the recording proxy, Chat Completions (`@ai-sdk/openai-compatible` 2.0.41, MiMo's patch), `Authorization: Bearer` |
| Effort | `high` (`--ak variant=high` → `--variant high` → `"reasoning_effort":"high"` on main requests; the title and the checkpoint writer none) |
| Window, limits | as shipped: `max_tokens: 128000`; window assumed 1,000,000 (usable 900,000): a checkpoint writer at 45,000, 90,000, … reported tokens, a context rebuild only at 900,000; no step limit |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` |
| Proxy | the user service on 192.0.2.1:8788 |

**Expected in each recording** (from the static rebuild and its offline check against the released binary,
`harnesses/mimo-code/0.1.17/NOTES.md`):
- only `POST …/chat/completions`, nothing in `_root.jsonl` from MiMo (models.dev and a ripgrep download from GitHub
  go elsewhere, outside the proxy; analytics off);
- the **title** first, ~1.7 KB, 0.1–0.2 s before the first main request: two system messages, the quoted task inside
  `<conversation>`, the one tool `StructuredOutput`, `max_tokens` 128000, no `reasoning_effort`;
- main requests `{"model","max_tokens":128000,"reasoning_effort":"high","messages","tools","tool_choice":"auto",
  "stream":true,"stream_options":{"include_usage":true}}`, the first ~105 KB: the 33k-character system prompt
  (MiMo's default prompt, `# Memory system` with `/logs/agent/mimo/xdg-data/…` paths, 21 built-in skills,
  `Instructions from: …` if the task has AGENTS.md), the user message as three text parts (the task quoted, `"…"` +
  `\n`; the session-environment reminder with `/app` and `Git repository root: /` or the repo root; the memory-paths
  reminder with the project id and `ses_…`), 17 tools;
- earlier replies with `reasoning_content`, `content: ""` when they have calls and no text; argument texts
  re-serialised (`JSON.stringify` of the parsed input); unknown tools and unparseable arguments as calls of
  `invalid` answered `The tool call is invalid: …`; a fourth user part after three identical steps;
- **checkpoint writer requests** once a reply reports 45,000 tokens or more (most GLM trials): the main system prompt
  and the main messages up to MiMo's boundary, then the 15k-character writer task; 19 tools; no `reasoning_effort`;
  its own small loop (reads, writes of `checkpoint.md`/`MEMORY.md`, `task` calls) and up to three validation nudges;
  concurrent with the main loop; again at 90,000, 135,000, …;
- identical re-sends after a 5xx (2 s, then doubling).

**Watch in the smoke:** KIT's answer to `max_tokens: 128000` (accepted in the 2026-11-26 check); MiMo's exit and
`error` events in `mimo.txt` (a non-object argument text ends the session with `UnknownError`, which Harbor's adapter
raises as `NonZeroAgentExitCodeError`); the install on the task image (glibc, AVX2: the static check ran this binary
on the homeserver); a writer's requests if `fix-git` passes 45,000 tokens.

**The rebuild doesn't cover yet** (NOTES.md gaps): the validator's verdicts and the boundary come from the
recording in a replay (live mode can't compute them exactly), sub-agents of the `actor` tool, skill bodies a task
names with `/<skill>`, compaction and context rebuilds (900,000), a second writer queued while one runs.

**Known not pinned:** the task image's shell and tools, the models.dev catalog MiMo refreshes at start (no effect on
the requests with provider `kit`), ripgrep from GitHub on first use.

## Before the run

- Copy this folder to the PC (`~/mouseion/mimo-code-rec1/`). `check_wrapper.py` (a Python with `harbor==0.27.0`,
  `PYTHONPATH=.`, argv `OUTDIR [kwargs json]`) prints every command the wrapper makes against a fake environment;
  checked here on 2026-11-30: the pinned install (both sha256 checks), `mimocode.json` with the trial's URL and the
  `high` variant, the run command with `--variant high --thinking --dangerously-skip-permissions`, the environment
  (`MIMOCODE_FAKE_VCS`, XDG under `/logs/agent/mimo/`, analytics off), `install.txt` and `home.tgz`; without
  `variant=high` it refuses to start.
- The PC's Harbor must be 0.27.0 (the `mimo` adapter's sha256 `584307fd…55ac`).
- github.com must be reachable from the task containers (the install downloads the asset there).

## The run

`record-mimo-code.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs
Harbor, undoes both on exit. Smoke first:

```bash
ONLY="fix-git" JOB=mimo-code-0.1.17-smoke ./record-mimo-code.sh
```

It should confirm: the install (`install.txt`: `0.1.17`, the binary's sha256), the proxy URL with the trial name, the
title first, `max_tokens: 128000`, `reasoning_effort: "high"` and 17 tools in the first main request, no `error` event,
and a replay of the smoke recording:

```bash
cd mouseion && node --import tsx harnesses/mimo-code/0.1.17/run.ts replay <recordings>/<trial>.jsonl
```

Smoke `mimo-code-0.1.17-smoke` (trial `fix-git__9WN6dHS`, reward 1) replayed identical; run 1
(`mimo-code-0.1.17-rec1`) followed the same day.

## Results

**All 11 recordings (smoke + 10 tasks) replay TOKEN-IDENTICAL, every request byte-identical (title and checkpoint
writer included), and WIRE-IDENTICAL: 134 requests.** Rewards: all 10 tasks 1, the smoke 1. Verified 2026-11-30;
`manifest.json` for `tools/verify.py` (`python3 tools/verify.py --run mimo`: 11 of 11), reports in `replay/`.

| Recording | Requests | Main | Title | Writer | Tokens | Wire |
|---|---|---|---|---|---|---|
| fix-git__9WN6dHS (smoke) | 9 | 8 | 1 | 0 | identical | identical |
| cobol-modernization__AXr86Xq | 41 | 33 | 1 | 7 (1 launch) | identical | identical |
| constraints-scheduling__a2DuHLB | 4 | 3 | 1 | 0 | identical | identical |
| fix-git__asUTKCN | 9 | 8 | 1 | 0 | identical | identical |
| log-summary-date-ranges__BrTkXqA | 6 | 5 | 1 | 0 | identical | identical |
| nginx-request-logging__xSVstUn | 11 | 10 | 1 | 0 | identical | identical |
| openssl-selfsigned-cert__QpCwHMQ | 9 | 8 | 1 | 0 | identical | identical |
| overfull-hbox__aUkgukP | 12 | 11 | 1 | 0 | identical | identical |
| polyglot-c-py__2LX5NNV | 13 | 12 | 1 | 0 | identical | identical |
| regex-log__z26FhgS | 12 | 11 | 1 | 0 | identical | identical |
| sqlite-db-truncate__GxWavUx | 8 | 7 | 1 | 0 | identical | identical |

**One fix to the rebuild: MiMo's history order.** Two trials first replayed different, both with MiMo reordering its
history: in `sqlite-db-truncate__GxWavUx` the second assistant step (with its tool result) came before the task
message from main request 3 on; in `polyglot-c-py__2LX5NNV` the step created for main request 9 came before the one
created for main request 8. MiMo loads the history `ORDER BY time_created, id` (`session/message-v2.ts` `page`, read
newest first and reversed); `time_created` is the container's `Date.now()` when a message is first stored and never
changes (`session/projectors.ts`), while ids are monotonic (`id/id.ts`). So a message sorts by its wall-clock birth,
and a clock that steps back between two messages (the PC's WSL/Docker clock, about 24 s and 1.5 s here) puts the newer
one in front for the rest of the session. The wire now orders by such a key (`wire.ts` `MessageClock`): live in
creation order; a replay places each new message where the first recorded request that shows it puts it (between its
recorded neighbours) and then holds that place, so every later request checks it. The reports note it
(`message order: … (MiMo's clock stepped back; placed as recorded)`). The static check stays ALL OK.

cobol-modernization's writer inherits 19 messages as recorded; the copy's boundary estimate says 17 (NOTES.md gap 10:
replay takes the recorded count, live would differ).

Replay each recording:

```bash
cd ~/research/mouseion
node --import tsx harnesses/mimo-code/0.1.17/run.ts replay recordings/<trial>.jsonl --report runs/2026-11-27-mimo-code-rec1/replay/<trial>.report.txt
```
