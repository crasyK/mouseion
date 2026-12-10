# DeepSeek Harness (dsh) 0.2.2-rc.1, recording run 1 (prepared 2026-11-27, not run)

**Goal:** the first recordings of the original dsh 0.2.2-rc.1, to replay through the rebuild
(`harnesses/dsh/0.2.2-rc.1/run.ts replay`) for two verdicts: token-identical (main, title and compaction-summary
requests) and wire-identical (every request the proxy recorded). Not a scored study: rewards are noted, nothing is
compared.

**Decisions it follows:** the brief (`docs/briefs/entry-overnight.md`): the same 10 tasks and model as the earlier runs;
the user's decision 11 and item 16 of `docs/overnight-2026-11-26.md`: dsh installed as shipped with pi-ai resolved by its
caret range and `npm ls` recorded, `compat.supportsDeveloperRole: false`, limits as shipped (1,000,000 window, 128,000
per request), the model entry declaring `reasoningEfforts` so `high` reaches the wire; the proxy never edits requests.
Harbor 0.27.0 has no dsh adapter, so the wrapper is ours (modelled on the board's `HFDeepSeekHarness`). Open for the
user: `harnesses/dsh/0.2.2-rc.1/NOTES.md`, "For the user" (nothing blocks the run).

## Setup

| Item | Value |
|---|---|
| Harness | dsh `0.2.2-rc.1` (npm `@deepseek-ai/dsh@0.2.2-rc.1`, Node 24 via nvm 0.40.2), our own Harbor 0.27.0 agent `mouseion_dsh.py` (`DshHeadless` + the `mouseion_base.py` mixin) with `dsh-patch.yml` (here; on the PC in `~/mouseion/dsh-rec1/`) |
| Install | as root `curl` if missing; as the agent `nvm install 24`, `npm install -g @deepseek-ai/dsh@0.2.2-rc.1` (scripts on, as an npm user gets it), `dsh --version`; dependencies by their ranges on the day (static check: pi-ai 1.6.1, openai 7.59.0) |
| Patch (`/tmp/mouseion-dsh-patch.yml`) | route `mouseion`: `api: openai-completions`, `baseURL` = the proxy with the trial's name, `apiKeyEnv: MOUSEION_PROXY_KEY`, `reasoning: high`, `compat.supportsDeveloperRole: false`, model `kit.glm-5.3-flash` with `reasoningEfforts` low…max (no `contextWindow`, `maxTokens`, `input`); `agent-default-model` → it; `tool-web` search off, fetch on |
| Command | `. ~/.nvm/nvm.sh --no-use && nvm use 24 >/dev/null && DSH_HOME=/tmp/mouseion-dsh-home dsh headless --patch /tmp/mouseion-dsh-patch.yml --json --permission-mode danger-full-access -- '<task>' </dev/null 2>/logs/agent/dsh-stderr.txt \| stdbuf -oL tee /logs/agent/dsh.jsonl` (the board's), `MOUSEION_PROXY_KEY` in its environment |
| After the run | `agent/install.txt` (Node, `dsh --version`, `npm ls -g --all`), `agent/home.tgz` (`/tmp/mouseion-dsh-home`: the zstd session log with every message, reasoning, raw arguments and the title request; no key in it, checked) |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1`, Chat Completions (`-m openai/kit.glm-5.3-flash --api-format openai_chat_completions`) |
| Effort | `high` on every main request (the route's `reasoning`); the title request `low` (the model's first declared effort) |
| Window, limits | as shipped: dsh assumes 1,000,000 tokens and sends `max_completion_tokens: 128000`; on KIT a request overflows at about 396,000 input tokens, and dsh then compacts and re-sends once |
| Tasks | `fix-git`, `cobol-modernization`, `overfull-hbox`, `regex-log`, `log-summary-date-ranges`, `sqlite-db-truncate`, `nginx-request-logging`, `openssl-selfsigned-cert`, `polyglot-c-py`, `constraints-scheduling` |
| Attempts, concurrency | 1 per task, 4 at once |
| Timeouts | agent timeout × 3 (`--agent-timeout-multiplier 3`); setup × `${SETUP_TIMEOUT_X:-1}` |
| Proxy | as for the earlier runs (dsh sends no probe, no keyless request, nothing outside `/v1/chat/completions`) |

**Expected in each recording** (from the static rebuild and its offline check against dsh's own code):
- main requests: `{"model","messages","stream":true,"stream_options":{"include_usage":true},"store":false,
  "max_completion_tokens":128000,"tools","reasoning_effort":"high"}`, the 2,377-character system prompt, 23 tools
  (sorted by name), then the task and the runtime-context snapshot (`Current working directory: "/app".`) as two user
  messages (three with an AGENTS.md); earlier calls' arguments compact (`{"command":"ls"}` though KIT writes spaces);
  reasoning back as `reasoning_content`; `User-Agent: deepseek-harness/0.2.2-rc.1 (+…)`;
- one title request alongside the first (`max_completion_tokens: 4096`, `reasoning_effort: "low"`, no tools), none
  when the task is over about 4,000 bytes;
- an identical re-send after a 429/5xx, an empty reply or a broken stream (up to 5 per step);
- user messages of their own between steps: repeat-tool reminders (3rd, 5th, 8th identical call), background-job
  notices (a command over 60 s moves to the background), the working-directory note;
- after a context-overflow 400: a summary request (`max_completion_tokens: 65536`, the instruction last), then the
  request again with the checkpoint;
- nothing after the last reply.

**Known not pinned:** nvm's Node 24.x and npm's resolution of the caret ranges on the day (recorded in `install.txt`).

**The rebuild doesn't cover** (NOTES.md gaps 12, 15, 7): subagents (`subagent`, `subagent_fork`, `workflow`; board:
1.8 % of trials), the 300 s stream idle timeout (replays "as far as recorded"), the pressure compaction (unreachable on
KIT). A recording with one of these shows NOT IDENTICAL (or AS FAR AS RECORDED) at that request; the report names it.

## The run

`record-dsh.sh` (`ONLY="<task>"` and `JOB=<name>` for a smoke run): pauses `fast`, keeps Windows awake, runs Harbor,
undoes both on exit. Copy this folder to `~/mouseion/dsh-rec1/` on the PC first. Smoke first:

```bash
ONLY="fix-git" JOB=dsh-0.2.2-rc.1-smoke ./record-dsh.sh
```

It should confirm: the install (`install.txt`: `0.2.2-rc.1`, Node 24, the pi-ai and openai versions), the proxy URL
with the trial name, `reasoning_effort: "high"` and `max_completion_tokens: 128000` accepted by KIT on the first
request, the title request, `reasoning_content` in KIT's stream, and a clean replay
(`node --import tsx harnesses/dsh/0.2.2-rc.1/run.ts replay recordings/<trial>.jsonl`). Then the 10 tasks:

```bash
./record-dsh.sh
```

`test_mouseion_dsh.py` (run in a Harbor 0.27.0 venv) checks the wrapper offline: Harbor's `AgentFactory` builds it from
the run's options; a fake environment records the install, the uploaded patch and the run command.

## Results (written 2026-11-29)

Recorded on recording-pc in the night of 2026-11-26/27 by the recording chain: smoke `fix-git__hY3q6DW` (reward 1), then `dsh-0.2.2-rc.1-rec1`. **Rewards 10/10.** **All 11 recordings replay token-, byte- and wire-identical** (the 10 tasks: 171 requests); `manifest.json` added; `tools/verify.py` (2026-11-29): 117 of 117 as expected.

| Trial | Reward | Requests |
|---|---|---|
| cobol-modernization__LjincPs | 1 | 68 |
| constraints-scheduling__t8RXToh | 1 | 5 |
| fix-git__vDTTUs7 | 1 | 14 |
| log-summary-date-ranges__hunso5M | 1 | 11 |
| nginx-request-logging__eUAf5MC | 1 | 11 |
| openssl-selfsigned-cert__g9izGww | 1 | 9 |
| overfull-hbox__tG4utL4 | 1 | 27 |
| polyglot-c-py__wRwpVgM | 1 | 10 |
| regex-log__GneM358 | 1 | 8 |
| sqlite-db-truncate__HbhFF4N | 1 | 8 |
