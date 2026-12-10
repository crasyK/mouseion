# pine 0.85.0, recording run 1 (prepared 2026-12-09, not run)

**Goal:** the first recordings of pine 0.85.0's daemon, to replay through the rebuild
(`harnesses/pine/0.85.0/run.ts replay`) for the token verdict: every Chat Completions request pine sends (agents
woken by events, routes acting without an agent, a goal's judge) and the decision model's requests. Not a scored
study: nothing is compared but the bytes.

**Decisions it follows:** the user's brief for this entry (2026-12-09): pine as its owner runs it, `pine start`
headless with its HTTP control API, its one model an OpenAI-compatible endpoint (`pine model add`'s
`openai-completions`), woken by events from local sources only; no Harbor and no Terminal-Bench; decision 32 (the
replay reads the world's raw output: `world.json`). Open for the user: `harnesses/pine/0.85.0/NOTES.md`, "For the
user" (nothing blocks the smoke run).

## Setup

| Item | Value |
|---|---|
| Harness | pine 0.85.0 (npm `@pmndre/pine`, tarball sha256 `ac7901a0…`, gitHead `5bf50ede` = tag `v0.85.0`, MIT) on pi 1.8.0 |
| Image | `image/Dockerfile`: `node:24.22.3-bookworm-slim` (digest written to `image.txt` at build), `npm ci --ignore-scripts` of `image/package-lock.json` (173 packages as resolved 2026-12-09: pi 1.8.0, openai 7.59.0, undici 8.14.1), checked to be pine 0.85.0; no bubblewrap, no Chromium |
| Command | `node /opt/mouseion/run_scenario.mjs /opt/mouseion/scenarios/<s>.json` (the entrypoint): `pine init`, the scenario's `pine.json` and `agent.json`, models.json by pine's `addModelServer` (server `kit`, context 200,000, reasoning), then `pine start` (control API on 127.0.0.1:7463), the scenario's steps, a wait until idle, the export, SIGTERM |
| Settings | `defaults.model` `kit/kit.glm-5.3-flash`, `defaults.thinking` `high`; the example home's main agent (tools read, bash, edit, write, grep, find, ls); no MCP servers; TZ=UTC; `PINE_SKIP_DOWNLOADS=1` |
| Model | `kit.glm-5.3-flash` through the recording proxy `http://192.0.2.1:8788/r/<trial>/v1` (the provider's baseUrl), Chat Completions, streamed; the proxy key as `MOUSEION_PROXY_KEY` through `-e` (pine writes it to its `.env` in the container), never on a command line |
| Decision model | a stub of TypeSafe's System One API in the container (127.0.0.1:9009, fixed answers; `decider.jsonl`) |
| Local sources | watched folders under `/work`, webhooks to `POST /hook/<name>` (open, loopback), events through `POST /events`, an RSS feed served in the container (127.0.0.1:8001) |
| Scenarios | `scenarios/`: `00-smoke` (an owner's message), `01-schedule-start`, `02-folder` (two events, one conversation), `03-folder-debounce` (a burst, a one-off conversation), `04-throttle` (the default 10 s throttle: one, then a batch of two), `05-webhook-source`, `06-route-call` (call + publish, then an untrusted wake with the result), `07-route-ask` (yes/no, choice, score), `08-route-wake-untrusted`, `09-route-wake-owner`, `10-goal` (judge between rounds), `11-feed` (a poll a minute), `12-owner-chat` (two messages) |
| Attempts, concurrency | 1 per scenario, **one at a time** (pine's `/props` probes reach the proxy's root, unattributed; sequential runs tie them to a scenario by time); a scenario gets 30 minutes (`TRIAL_TIMEOUT`), 2 CPUs, 4 GB |
| Out (`$JOBS/$JOB/<id>/`) | `world.json` (files at start, events, tasks, decider exchanges), `decider.jsonl`, `steps.jsonl`, `pine.log`, `connects.jsonl` (every TCP connection the daemon opened: logged, not blocked), `files-end/`, `run.out`, `trial.json`; `versions.txt`, `image.txt` per job |

**Expected in each recording** (from the static check, `harnesses/pine/0.85.0/checks/static-check.sh`):
- agents' requests `{model, messages, stream, stream_options, max_tokens: 8192, tools: 26, reasoning_effort:
  "high"}`: system prompt, the head (string) and `I have read my instruction files and work by them.`, then each
  task's message (parts) led by the `<pine-note>` when due; untrusted runs (`06`'s second route, `08`): another
  prompt, five tools;
- route calls (`06`) and judges (`10`): `{model, messages, stream, stream_options, max_tokens}`, no tools, no effort;
- the decision request (`07`) in `decider.jsonl`, not in the proxy's recording;
- outside the trial path: `GET /props` at the proxy's root (404), several per scenario; no other connection
  (`connects.jsonl`: the proxy, 127.0.0.1 only).

**Not pinned:** the minute in the note and the event clocks (host values from `world.json`); the model's answers
and tool results (recorded); the feed poll's timing (a minute after the first poll).

**Not checked before the run:** the image hasn't been built and `run_scenario.mjs` hasn't run (it starts pine's
daemon, which the homeserver doesn't do); in particular `pine init`'s output, the control API's `/tasks` and
`/events` shapes (assumed as pine's store has them, which the static check read in-process), the webhook source's 404
without a subscriber (the scenarios subscribe first), and the feed's first-poll baseline. The smoke run checks them:
`world.json` has the task with its prompt, `connects.jsonl` lists only the proxy and loopback.

## The run

```
# on recording-pc, only when the user says the PC is free; the proxy key in ~/.config/mouseion/proxy-key
mkdir -p ~/mouseion/pine-rec1 && cd ~/mouseion/pine-rec1        # this folder's files
ONLY=00-smoke JOB=pine-0.85.0-smoke ./record-pine.sh
./record-pine.sh
# then, on the homeserver: each trial's world.json next to its recording, and replay
node --import tsx harnesses/pine/0.85.0/run.ts replay recordings/<id>.jsonl --world <job>/<id>/world.json
```

Smoke 2026-12-09 on KIT; main 2026-12-09 23:50 – 2026-12-10 00:03 UTC on OpenRouter through
`tools/pilot-chain.sh`: 12 scenarios, all exit 0. `07-route-ask` has no recording by design: its route asks the
local decision stub (`decider.jsonl`), not the model.

## Results

12 of 12 recordings token-identical (`manifest.json`; `tools/verify.py` 458 of 458, 2026-12-10) after two fixes
to the copy (first replay: 7 of 12):
- pi 1.8 replays OpenRouter's `reasoning_details` (merged from the stream as pi-ai merges them, after the tool
  calls) instead of a reasoning field; KIT sent none (`wire.ts`, a no-op hook in the pi entry's `PiWire`);
- events are replayed in the bus's order, not by time: a folder source stamps the file's time, which can be older
  than the event before it (`events.ts`, `03-folder-debounce`).

## Provider change (2026-12-09, the user)

The smoke went through KIT (`kit.glm-5.3-flash`, proxy port 8788, `recordings/`). The main run goes through
OpenRouter on the user's credits instead of waiting for KIT's daily quota: model `z-ai/glm-5.3-flash` (OpenRouter's
default provider routing), the second recording proxy `mouseion-recorder-or` on port 8789 (`proxy/README.md`),
recordings in `recordings/openrouter/`, named `openrouter/<trial>` in the manifest. The record script's defaults
(`PROXY_PORT` 8789, `MOUSEION_MODEL`) say so; `PILOT_PROVIDER=openrouter tools/pilot-chain.sh run mains` runs it.
