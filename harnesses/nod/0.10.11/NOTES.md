# Nod 0.10.11

> **Licence and attribution.** This entry is derived from Nod (n8n) 0.10.11 (Apache-2.0; Copyright 2026 n8n GmbH). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`, `UPSTREAM-NOTICE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

n8n's personal assistant (github.com/n8n-io/nod, tag `nod-v0.10.11`, commit `11ace5a9`, Apache-2.0): a server that
runs a pi 1.7.0 agent per turn of a conversation, with connected apps, a browser, a workspace container, memory,
tasks and proactive work, and small tool-less "curator" calls beside it. Rebuilt on Fausth **0.7.5**, 2026-12-10.
Research: `research/nod-versions/README.md`. Run: `runs/2026-12-10-nod-rec1/` (11 recordings, all TOKEN-IDENTICAL).

```
# replay a recording with the port log beside it (<recording>.world.jsonl)
node --import tsx harnesses/nod/0.10.11/run.ts replay recordings/openrouter/<id>.jsonl
# the static check: the smoke replays, a one-byte change is caught
harnesses/nod/0.10.11/checks/static-check.sh <scratch dir>
# a smoke test of one owner's message (never run)
node --import tsx harnesses/nod/0.10.11/run.ts live --task "…" --base-url <url> --model <id> --no-tools
```

## Files

- `harness.yaml`: the owner's conversation in chat: Nod's system prompt (`parts/prompt-chat.yaml`), 27 tools (18
  direct, 9 deferred with `offered: "${LOADED_<TOOL>}"`, refreshed before every request), the owner-context hooks,
  send_message's argument handling (`pre_check`), pi's error texts (`parts/texts.yaml`, the pi entry's; pi 1.7.0's
  validation text checked by one recording).
- `curator.yaml`: one curator call (instructions as the system prompt, the input JSON as the message).
- `wire.ts`: pi 1.5.2's adapter (`harnesses/pi/1.5.2/wire.ts`) with Nod's model compat (`max_tokens`, no `store`),
  pine's `reasoning_details` replay, string messages for curators, and the tools in pi's activation order.
- `run.ts`: replay (the curator calls and the conversation's turns from the port log, requests matched by content)
  and live. `checks/`: the static check, `collect-tools.py` (deferred tools from the recordings), `direct-tools.json`.

## Status (2026-12-10)

- **11 recordings, all TOKEN-IDENTICAL, 124 of 124 requests byte-identical** (smoke + 10 errands of Nod's own
  capability evals, `runs/2026-12-10-nod-rec1/README.md`): 68 agent requests over 16 turns, 56 curator requests of six
  tasks (one abandoned by Nod before an answer, compared all the same), the three discovery GETs. Headers compared.
  `tsc` clean. Static check: the smoke replays, a one-byte change is caught.
- `live` exists (one owner's message, `--no-tools`); never run.

## The cut (where the world ends)

Nod's server reads its database and writes what enters the model layer through two ports, and the run's driver logs
both (`world.jsonl`, `runs/2026-12-10-nod-rec1/driver/run_errand.mts`):
- **the agent port** (`adapters.agent.open`, `.prompt`): the system prompt, the owner context, the workspace and each
  request message as Nod built them for the turn;
- **the curator ports** (`*Curator.curate`): each call's task, instructions and input.
The rebuild holds what the agent layer does with them (the prompt, tools, owner-context placement, deferred
offering, argument handling, the wire), and the system prompt as a file, compared on every request. The request
message and the owner context are the host's (Nod's `prompt.ts` builders over its state: the request data, ledger,
memory index); the curators' instructions likewise. Tool results come from the next recorded request, as in every
entry; app results (fake Gmail, Calendar, Sheets, Slack of Nod's evals) are also in the port log
(`integrations.*`), with the export of Nod's tables at the end (`export.json` in the job folder).

## Gap table

| # | Nod | Fausth 0.7.5 | Here | Proposal (SPEC-DIFF.md) |
|---|---|---|---|---|
| N1 | the request message and owner context built by the server from its state (`prompt.ts`) | a run's messages are the host's | host: the port log; the system prompt is the file's | none |
| N2 | deferred tools offered once loaded, in activation order (a new turn: declaration order) | `offered` (host value, refreshed per request) sets the set, member order the order | `offered: "${LOADED_…}"`; the wire orders by the host's activation list | `offered` tools in the order they became offered (`tool_order: activation`) |
| N3 | a changed owner context re-sent in front of a later turn's request message | an unwrapped `user_prompt` context comes after the message; no "changed" condition | first turn: `core_context` (`when: {count: fired, max: 0}`); later (Fausth 0.7.6): a second `core_context` with `before: true` and `when: {changed: text, of: owner_context}` | `before: true` on an unwrapped `user_prompt` `add_context`; `when: {changed: …}` (pine P4) (both in 0.7.6) |
| N4 | send_message's `presentation` set aside before pi's check, checked by the tool | `pre_check` `modify` `shown: model` | handler `nod_card_aside` | covered |
| N5 | curator calls: tool-less, string message, in parallel with the agent and each other | a run per call (§13.1 launched runs, or the host) | `curator.yaml`, one run per logged call; requests matched by content | none |
| N6 | OpenRouter's `reasoning_details` replayed (pi-ai's merge) | `reasoning_opaque` | the wire (pine's) | as fx F3 (host-side) |
| N7 | chat turns at a lighter effort than the selection (high → low) | request `params` | wire config | none |
| N8 | a curator request abandoned before its answer (the turn moved on) | — | replay compares it and ends that run | none (a replay note) |

Custom (Nod's own, host-side): the request data JSON and its preamble/guide texts, `Local times in <tz>` lines in app
results, the untrusted-result wrapper (in the tool results, recorded), the curators' instructions (`trust.ts`, memory),
Nod's endpoint discovery GETs.

## Raw-output cut, timing, concurrency

- **Raw output.** The world of an errand is Nod's eval fakes (`evals/src/world/apps.ts`): their calls and results
  are logged at the integrations port (`app-call`/`app-result`), and the tables at the end are exported.
- **Time.** `Current local time` and the `Local times` lines are Nod's (host values here: the request message and
  the tool results come from the port log and the recording).
- **Concurrency.** Curator calls run beside the agent (a review before an app call, the access check of each fetched
  email in parallel), so the proxy records them in arrival order; the replay matches each request with the recorded
  one it equals (else the next of its kind, whose difference is reported). One errand at a time.

## For the user

Each took the conservative option; open for your word.

1. **0.10.11, not the survey's 0.10.10.** 0.10.11 was tagged a day after the survey (2026-12-09) and `src/` changed.
   Recommendation: keep the newest tag.
2. **Cut at the agent and curator ports.** Nod's request message and owner context are server code over Postgres
   (several hundred lines of `prompt.ts`); the rebuild takes them from the port log, as pine's tasks come from its
   events. Rebuilding `firstInstruction` as Fausth templates would move most of Nod's runtime into the file.
   Recommendation: keep the cut; a later round could template the common chat form.
3. **Text-only errands from Nod's own capability evals** (fake apps, the evals' scripted user), no websites, no
   events or proactive work, no voice or channels, heartbeat off, analytics off. One errand
   (`onboarding-offers-connectable-senders`) ran no agent turn: only onboarding curators (10 requests).
   Recommendation: keep it (curator coverage); swap for an agent errand if you prefer.
4. **Chat turns run at reasoning effort low** although the selected effort was high: Nod's `lighterEffort` for
   conversation turns (tasks would use high). Recorded as Nod sends it.
5. **The server container has the Docker socket** (Nod starts its workspace and browser containers itself), on an
   internal network whose only way out is the key-holding forwarder to the proxy. The model's commands run in Nod's
   workspace container, not in the server.
6. **Recorded before the copy existed** (the brief's order is smoke replay first): the errands were short and cheap
   and the port log made the replay possible afterwards; all replay identically.
