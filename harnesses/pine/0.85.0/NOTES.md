# pine 0.85.0

> **Licence and attribution.** This entry is derived from pine 0.85.0 (MIT; Copyright (c) 2026 Paul Henschel). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

An event-driven multi-agent daemon on pi's SDK (github.com/pmndre/pine, tag `v0.85.0`, commit `5bf50ede`, npm
`@pmndre/pine@0.85.0`, MIT): agents woken by events from watched folders, webhooks, feeds, schedules and chat
channels; routes that act on events with or without an agent; typed decision models; goals with a judge. Static
rebuild on Fausth **0.7.5**, 2026-12-09. Research: `research/pine-versions/` (`README.md`, then
`pi-1.5.2-to-1.8.0.md`). Run files: `runs/2026-12-10-pine-rec1/` (not run).

```
# the static check: pine's own code offline (sockets refused, mock transport), the replay, a one-byte change caught
harnesses/pine/0.85.0/checks/static-check.sh <dir with npm install --ignore-scripts @pmndre/pine@0.85.0> <scratch dir>
# replay a recording with the world its run exported
node --import tsx harnesses/pine/0.85.0/run.ts replay recordings/<id>.jsonl --world <job>/<id>/world.json
# a smoke test of one owner's message (never run)
node --import tsx harnesses/pine/0.85.0/run.ts live --task "…" --base-url <url> --model kit/kit.glm-5.3-flash --no-tools
```

## Status (2026-12-09)

- **Static check: TOKEN-IDENTICAL, 17 of 17 requests byte-identical** (`checks/static-check.sh`): pine's own code
  (`startPine` in-process, every TCP socket refused, undici's MockAgent as the only transport, scripted answers) ran
  ten scenarios: a start schedule; a folder subscription with a tool call and reasoning sent back, and a second event
  into the same conversation without the note; a debounced burst into a one-off conversation; a route `call`; a route
  `ask` (System One); an untrusted route wake (`~u`, five tools); an owner-trusted route wake with a template; a goal
  with two rounds and two judges; the owner's two messages in one conversation. The copy derived the same 8 event
  tasks from pine's events (the trigger table), sent the same 16 chat requests and the same decision request, and
  published the same results; a one-byte change in a recorded request is caught (NOT TOKEN-IDENTICAL). The headers
  pi's SDK sets are compared too. `tsc` clean.
- **Not recorded.** The image hasn't been built; the run wrapper (`run_scenario.mjs`) hasn't run (it starts pine's
  daemon, which this machine doesn't do).
- `live` exists, a smoke of one owner's message; never run. pine's tools aren't implemented in the bare runner:
  `--no-tools` answers every call with a fixed text.

## What pine sends

(In full: `research/pine-versions/README.md`.) Streamed Chat Completions through pi 1.8.0's OpenAI SDK: an agent's
request `{model, messages, stream, stream_options, max_tokens: 8192, tools, reasoning_effort: "high"}`, the system
prompt pine's (4 KB) with the `<pine>` block, then a head message with the instruction files (string content) and
the fixed reply `I have read my instruction files and work by them.`, then the conversation, each task's message led
by a `<pine-note>` (time, mode and reach, event sources, taint, model, the introduction) when what it says changed;
26 tools (52.5 KB). Untrusted runs: another prompt with the files inside, five tools, mode safe. A route's `call` and
the goal judge: tool-less, no reasoning effort, `max_tokens` 8192. Typed decisions: `POST /v1/systemone` (not chat).
Side traffic: `GET /props` at the server's root (llama.cpp slots; 404 from the proxy, so no `id_slot` and no warm-up).

## Gap table

| # | pine | Fausth 0.7.5 | Here | Proposal (SPEC-DIFF.md) |
|---|---|---|---|---|
| P1 | events start and continue conversations (routes, subscriptions, schedules, goals): a trigger table | a harness is one run; the deployment starts it | host: `events.ts` routes pine's recorded events into tasks; one Fausth run per conversation fed by `host.user()`; the replay checks the copy's tasks against pine's | none in the harness (a deployment document, if ever) |
| P2 | router texts: data framing, batches, prefaces, goal texts | task texts are the host's input | host: `events.ts` (pine's texts) | none |
| P3 | head + assistant acknowledgement opening every owner conversation | context messages are system/developer/user | head: `session_start` `core_context` `message: {role: user}`; acknowledgement: a second `core_context` `message: {role: assistant}` (Fausth 0.7.6; the wire still moves both out of pi's estimate) | `message: {role: assistant}` (in 0.7.6) |
| P4 | the note: leads the message, said only when it changed; the introduction inside it or alone | line blocks and host values express the lines; no `lead` on `user_prompt`, no "changed" condition | Fausth 0.7.6: `core_context` `when: {changed: key}`, `lead`, `join: "\n\n"`, `wrap: false`; the introduction alone, when the note is not due, by the handler `pine_introduce` (run.ts) | `lead` on `user_prompt` `add_context`; `when: {changed: <member>}` (in 0.7.6) |
| P5 | a route's model call without an agent; no system message when none | expressible as its own harness | `call.yaml`; the wire drops an empty system prompt | an empty `prompt` renders no system message (in 0.7.6's spec; pi's wire keeps dropping it) |
| P6 | typed decisions over System One (`/v1/systemone`) | not a model call Fausth renders | host: `events.ts` builds the body, the replay compares bytes and published answers | none (a binding) |
| P7 | a judge between a goal's rounds; the next round a new task | `stop` hook + launched run (§13.1) | host loop in `run.ts`; `judge.yaml` its own run, its question `core_replace` (Fausth 0.7.6) | built-in `core_replace` (in 0.7.6) |
| P8 | `subagent` without `wait` in one-off conversations | `offered` can't change a schema | two files sharing parts by `$include` (`harness.yaml`, `harness-new.yaml`) | none |

Custom (pine's own, host-side): the clock and time zone in texts (`sv-SE` forms), the event payloads (folder
`{path, file, size}`, webhook `{body, headers}`, feed entries) as pine stored them (decision 32: the world's raw
output is `world.json`'s events), System One's answer checks, pine's `<pine-note>` escaping of incoming text
(`<pine_note>`), pi's argument validation texts (the pi entry's).

## Raw-output cut, timing, concurrency

- **Raw output.** What reaches the model from the world: event payloads as the sources delivered them (pine stores
  every event; the wrapper exports them all, `GET /events`), tool results (the next recorded request carries them,
  as in every entry), the decision stub's answers (`decider.jsonl`, `world.json`). The instruction files are taken
  as they were when pine started; a model that writes its own MEMORY.md or AGENTS.md mid-run makes pine say the
  change in a later note (`changedFiles`), which the rebuild doesn't: such a run shows a difference (`files-end/`
  tells).
- **Time that reaches the wire.** The note's `HH:MM` and day (host values: when the task began, pine's
  `tasks[].started`, in the daemon's zone, TZ=UTC), the event clocks in the framing (`HH:MM:SS` of the event's `ts`).
  A task that began at :59.9 and built its note in the next minute would show as a one-minute difference (rare;
  reported, not hidden; reading the value from the recording would be the fix if it happens).
- **Throttle and debounce** run on the events' own timestamps in the copy (pine's timers): a burst pine split
  differently because a timer ran late shows as a task difference, not silently.
- **Concurrency.** pine runs conversations at once (a limiter, priority 10 for the owner's tasks), and the proxy
  records requests in the order they arrive. The replay doesn't need that order across conversations: each request
  the copy builds is matched with the recorded one it equals, else with the next recorded one of its conversation
  (whose difference is then reported); within a conversation the order is pine's. The run is sequential (one
  scenario per container, scenarios one after another) so the proxy's unattributed `/props` probes can be tied to a
  scenario by time; steering (an event into a busy conversation) is avoided by the scenarios' waits.

## For the user

Decisions that change what the entry is; each took the conservative option, open for your word.

1. **No sandbox (bubblewrap) in the container.** Recommendation: keep it so for rec1. pine's agents then run in mode
   "auto" with their tools reaching the container's whole account (the note says so); the sandboxed modes have other
   note lines and tools that the rebuild doesn't cover. Command sources and `run` routes need the sandbox and are left
   out. Inside Docker the model's commands touch only the container.
2. **No MCP servers** (the example home's web, browser and computer servers need the internet and Chromium): the
   agent's 26 tools are pine's own. Recommendation: keep.
3. **The decision model is a local System One stub** answering fixed values inside the container, since KIT doesn't
   speak `/v1/systemone`. Alternative: point it at the proxy (every `ask` route then fails with 404 and pine publishes
   `pine/route-failed`). Recommendation: the stub (the request pine sends is what's recorded and compared).
4. **models.json is written by pine's own `addModelServer`** (what `pine model add NAME URL --api-key` does) rather
   than by the interactive `pine model add`, which first asks the server for `/models` (and `/props`) and prompts for
   a key on 401: the proxy needs the key, so the prompt would block. Same file, same request bytes.
5. **One scenario at a time**, so the root `/props` probes can be attributed. Recommendation: keep (13 scenarios,
   about 30–60 minutes).
6. **Compaction, boards and /swarm are not covered.** A 200,000-token window isn't reached by the scenarios; a swarm
   needs boards and sub-agents (more requests of the same shapes). Recommendation: a later round if wanted.
