# OpenClaw 2026.11.1, recording run 1 (prepared 2026-11-26, run 2026-11-30)

**Goal:** the first recordings of the original OpenClaw 2026.11.1, to replay through the rebuild
(`harnesses/openclaw/2026.11.1/run.ts replay`) for two verdicts: token-identical (model requests and the settled-turn
finalization) and wire-identical (every request the proxy recorded, the memory index's embeddings included). Not a
scored study: rewards are noted, nothing is compared.

**Decisions it follows:** the brief (`docs/briefs/new-entry.md`): the same 10 tasks and model as the round 1 runs;
Harbor's adapter as shipped apart from the wrapper's changes; the user's decision 11 (`docs/plan-automation.md` §4):
OpenClaw as Harbor ships it (setup's workspace files and `git init` in the task directory), its model entry with
`reasoning: true` and KIT's real `maxTokens` and `contextWindow` (the one exception to "windows as shipped"), high
effort through Harbor's own option, the embeddings request as shipped (KIT answers 500), dependencies frozen,
telemetry off (OpenClaw's default). Open for the user: `harnesses/openclaw/2026.11.1/NOTES.md`, "For the user"
(nothing blocks the run; the proposed `maxTokens` is the main point).

## Setup

| Item | Value |
|---|---|
| Harness | OpenClaw `2026.11.1` (npm `openclaw@2026.11.1`, Node 24 via nvm 0.40.2) via Harbor 0.27.0's `OpenClaw` adapter, wrapper `mouseion_openclaw.py` + `mouseion_base.py` (here; on the PC in `~/mouseion/openclaw-rec1/`) |
| Wrapper changes | one recording id per trial (`__TRIAL__` → trial name, in the config Harbor writes in Python: `models.providers.openai.baseUrl`); the model entry `{id, name, reasoning: true, maxTokens: 131072, contextWindow: 524288}` (`_DEFAULT_CONFIG`, merged first); `npm install -g --before=2026-11-26T00:00:00Z` (dependencies as of the research's date); after the run `node --version`, `openclaw --version`, `npm ls -g --all` → `agent/install.txt` and `~/.openclaw` (SQLite state with the session transcript) → `agent/home.tgz` |
| Config (Harbor writes `agent/openclaw.upload.json`) | `{"agents":{"defaults":{"workspace":"."}},"gateway":{"mode":"local"},"models":{"providers":{"openai":{"models":[<entry>],"baseUrl":"http://192.0.2.1:8788/r/<trial>/v1","apiKey":"${OPENAI_API_KEY}"}}},"tools":{"deny":["message"]}}` (built with Harbor's own code, its dependencies stubbed, 2026-11-26) |
| Commands (Harbor's) | `openclaw setup --baseline --workspace .` in `/app` (writes AGENTS.md, SOUL.md, IDENTITY.md, USER.md, BOOTSTRAP.md, runs `git init`); `cp /logs/agent/openclaw.upload.json ~/.openclaw/openclaw.json`; `. ~/.nvm/nvm.sh && nvm use 24 && openclaw agent --local --json --thinking high --agent main --model openai/kit.glm-5.3-flash --message '<task>' 2>&1 </dev/null \| stdbuf -oL tee /logs/agent/openclaw.txt` |
| Environment (Harbor's) | `OPENAI_API_KEY` = the proxy key (from `--api-key-name MOUSEION_PROXY_KEY`); no `OPENAI_BASE_URL` (the config carries the URL) |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions (no `api` field: OpenClaw's default for a custom base URL; no `--api-format`) |
| Thinking | `high` (`--ak reasoning_effort=high` → `--thinking high` → `reasoning_effort: "high"` on every request) |
| Window, limits | the entry's: `contextWindow` 524,288 (KIT's vLLM `max_model_len`), `maxTokens` 131,072 (`max_completion_tokens` on every request until the estimated input passes ~393k tokens, then lowered); no step limit |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` of Harbor's 1,200 s (the install is large: 275 MB package, ~650 MB of dependencies) |
| Proxy | as for the round 1 runs; `POST /v1/embeddings` forwarded, KIT answers 500 (proxy/README.md) |

**Expected in each recording** (from the static rebuild and its offline check against OpenClaw's own code):
- three `POST /v1/embeddings` at the start (`{"model":"text-embedding-3-small","input":[10 chunks of USER.md]}`,
  1,222 bytes, ~0.5 s and ~1 s apart), each answered 500; none later;
- model requests `{"model","messages","stream":true,"tools","tool_choice":"auto","max_completion_tokens":131072,
  "reasoning_effort":"high"}`: a 52 KB system message (44 KB in a task whose `/app` is a repository, such as
  fix-git: no BOOTSTRAP.md, no Bootstrap Pending notes), the task as `[<Www YYYY-MM-DD HH:MM UTC>] <task>\n\nRuntime:
  agent=main | … | shell=bash`, the "OpenClaw runtime context:" user message, 13 tools; earlier calls' arguments
  compact (`{"command":"ls"}`), call ids without dashes (`chatcmpltool…`), no reasoning sent back;
- after an HTTP error, a broken stream, a reasoning-only or empty reply: a request with two more user messages
  (`[<stamp>] <instruction>`, a new runtime context);
- after settled tools without a final text: one or two requests without system message and tools;
- nothing after the last reply; no other host, no probe, no title.

**Known not pinned:** nvm's Node 24.x and npm's resolution of the non-model dependencies (recorded in
`install.txt`); the skills list in the prompt (filtered by the container's binaries; the replay reads it).

**The rebuild doesn't cover yet** (NOTES.md gaps 5, 14, 16, 17): compaction (past ~400k tokens), the loop guards'
own answers in live mode, a system prompt that changes between attempts, an id repeated from an earlier reply. A
recording with one of these shows NOT IDENTICAL at that request; the report names it.

## The run

`record-openclaw.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs
Harbor, undoes both on exit. Copy this folder to `~/mouseion/openclaw-rec1/` on the PC first. Smoke first:

```bash
ONLY="fix-git" JOB=openclaw-2026.11.1-smoke ./record-openclaw.sh
```

It should confirm: the install (`install.txt` shows `2026.11.1`, Node 24), `agent/openclaw.upload.json` with the
trial's URL and the model entry, `reasoning_effort: "high"` and `max_completion_tokens: 131072` in the first request,
the three embeddings requests, and a clean replay (`node --import tsx harnesses/openclaw/2026.11.1/run.ts replay
recordings/<trial>.jsonl`). Then the 10 tasks:

```bash
./record-openclaw.sh
```

## Results

**Smoke 2** (`openclaw-2026.11.1-smoke`, 2026-11-26 23:45 UTC): `fix-git__M2NnmCP`, reward 1. **Run 1**
(`openclaw-2026.11.1-rec1`, on the PC 2026-11-30 from about 06:10 UTC): 10 trials, rewards 9 of 10
(`nginx-request-logging` 0, the rest 1; also in the PC's job). **All 11 recordings replay token-, byte- and
wire-identical** (`manifest.json`; `python3 tools/verify.py --run openclaw`: 11 of 11 as expected, 2026-11-30).

| Recording | Reward | Model requests | Embeddings | Workspace |
|---|---|---|---|---|
| fix-git__M2NnmCP (smoke) | 1 | 7 | 3 (500) | existing (repository) |
| fix-git__AgznD5n | 1 | 8 | 3 (500) | existing (repository) |
| cobol-modernization__UvQnosw | 1 | 241 | 0 | brand-new, no repository |
| constraints-scheduling__NfJq4rf | 1 | 3 | 0 | brand-new, no repository |
| log-summary-date-ranges__yRptbrs | 1 | 6 | 0 | brand-new, no repository |
| nginx-request-logging__4auKkHo | 0 | 8 | 0 | brand-new, no repository |
| openssl-selfsigned-cert__PHvy6zU | 1 | 5 | 0 | brand-new, no repository |
| overfull-hbox__jxFsC9R | 1 | 20 | 0 | brand-new, no repository |
| polyglot-c-py__zB6iuK4 | 1 | 8 | 0 | brand-new, no repository |
| regex-log__KMqTPdZ | 1 | 13 | 0 | brand-new, no repository |
| sqlite-db-truncate__57XWo4j | 1 | 5 | 0 | brand-new, no repository |

No retries, no settled-turn finalization, no compaction in any trial. cobol-modernization's 241st request
(06:52:54 UTC, 41 minutes in) was cut by the client after 0.4 s with no response recorded (`client_disconnected`; the
agent was stopped from outside, presumably Harbor's timeout) and the run ended there; the replay sends the same request
and ends with it (reward 1: the work was done by then).

**Against the expectations above:** the nine task images other than fix-git have **no git** (regex-log's tool
results show `git: not found`), so setup's `git init` fails and `/app` is a brand-new workspace *outside* a
repository, a combination the static check hadn't covered (its brand-new scenario ran with git). OpenClaw then
writes (1) the brand-new texts (Bootstrap Pending notes, `## /app/BOOTSTRAP.md`, `- **Name:**`) but (2) **no
`## Conversation Context` section** (its project key needs a repository), (3) **no `repo=` field** in the Runtime
line, and (4) **no embeddings requests**: the memory index is opened only for the project memory bootstrap, which
returns early without a project key (`prepareProjectMemoryBootstrap`), so the three 500s expected above happen only
in fix-git. The skills list differs by image too (19 or 20 skills: `python-debugpy` only where Python is installed);
the replay reads it. First replays failed at once (`loader.ts`: the recorded prompt didn't fit the template). Fixed
2026-11-30 in the entry (Fausth 0.7.2 constructs only): a host value `PROJECT_KEY` (the repository's project key,
`""` outside one) with a line block `${if PROJECT_KEY}` around the Conversation Context section, the same value in the
memory hook's `with` (no sync without it), `repo=` dropped from the Runtime line like `shell=`; a static scenario
`s15-nogit` runs OpenClaw without git on its PATH and shows the same four differences offline (NOTES.md).
