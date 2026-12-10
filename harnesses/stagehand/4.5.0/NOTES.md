# Stagehand 4.5.0

> **Licence and attribution.** This entry is derived from Stagehand (Browserbase) 4.5.0 (MIT; Copyright (c) 2024 Browserbase Inc.). The
> original's licence and notices are in this folder: `UPSTREAM-LICENSE`. Changes: the original's model-facing texts are
> carried into Fausth harness files and its request logic is ported into a bare replay runner (this folder,
> 2026); SPEC-DIFF.md and the files' headers say what differs.

Specialized round 2, batch 2 (decision 35): the browser SDK whose v4 moved its logic into a browser extension and
reaches a custom endpoint only through a bring-your-own-LLM callback. Static rebuild on Fausth **0.7.5**,
2026-12-10. Research: `research/stagehand-versions/`. Run: `runs/2026-12-10-stagehand-rec1/` (recorded).

```
# replay a recording with its world log
node --import tsx harnesses/stagehand/4.5.0/run.ts replay recordings/openrouter/<trial>.jsonl --world recordings/openrouter/<trial>.world.jsonl
# the static check: Stagehand's own builders offline, then the copy against them
node --import tsx harnesses/stagehand/4.5.0/checks/capture.ts <work dir with the driver's node_modules> <stagehand checkout> harnesses/stagehand/4.5.0/checks/scenarios.json <out>
node --import tsx harnesses/stagehand/4.5.0/checks/first_check.ts <out> <stagehand checkout> [<recording> <world>]...
# all recordings
python3 tools/verify.py --run 2026-12-10-stagehand-rec1
```

## Status (2026-12-10)

- **Recorded:** smoke + 10 tasks (7 MiniWoB++ pages, 3 local WebVoyager-style pages), 31 requests, $0.006.
- **Replay: 11 of 11 TOKEN- and WIRE-IDENTICAL, 31 of 31 requests byte-identical** (`tools/verify.py --run
  2026-12-10-stagehand-rec1`), every call kind and the two-step act included.
- **Static check: ALL OK** (`checks/first_check.ts`): `texts.yaml` is what `prompt.ts` makes; `schemas.json` is what
  Stagehand's code sends; 13 scenarios through Stagehand's own `inference.ts` and the callback over the real AI SDK
  with a mock fetch (act, null act, step two, observe, five extract schemas with out-of-order members, an extra member
  and `12.50`, four failed reads): 18 of 18 requests byte-identical with the same headers, every read agreeing; two
  recordings replayed and a one-byte change in a request and in a world tree each caught.
- `live` is refused (Stagehand's calls need its extension in a browser; Mouseion starts no browser here).

## What Stagehand sends

Per primitive, one or two Chat Completions requests, each `{"model", "response_format": {json_schema, strict, name},
"messages": [system, user]}`, not streamed, no sampling or effort: act → `Act` (a second `Act` with the step-two
prompt and a tree diff when the reply sets `twoStep`), observe → `Observation`, extract → `Extraction` then
`Metadata` over the parsed extraction. The user text carries the instruction and the page's hybrid accessibility tree.
No call sees an earlier reply as a message; nothing compacts; no side requests.

## How it maps to Fausth

| Stagehand | Fausth 0.7.5 | Runner |
|---|---|---|
| the script's primitives (act, observe, extract) | one turn each; the user's message is the step, never sent | `Replay.user` from the world log's steps |
| the nine request texts | the `call` hook's `with` (`texts.yaml`, made by `checks/build_texts.ts`), `${ACTION}`, `${INSTRUCTION}`, `${DOM}`, `${PREVIOUS_ACTION}`, `${EXTRACTED}` | `hostValues()` |
| one system + one user message per call | `pre_request` `call` → `replace_context {system, messages: [user]}` | `stagehand_call` picks the call kind's two texts |
| the next call inside a primitive (Metadata after Extraction, step two after a two-step act) | `post_response` `reply` → `retry`, else `allow` (the turn ends) | `Replay.reply` (services' rules, `wire.readReply`) |
| response_format (the call's schema) | — (host) | `wire.ts` `body`, `SCHEMAS`, `extractSchema` |
| the tree, the xpath map, whether an action ran | — (the world) | the world log (`world.jsonl`) |
| the step-two tree diff | — | `wire.diffCombinedTrees` (Stagehand's, ported) |

## Gaps: where Fausth and Stagehand part

| # | Gap | Where it stays | Covered |
|---|---|---|---|
| 1 | **No loop of its own.** v4 is three primitives; the script that calls them is the user's (here `tasks.json` via the driver). The copy follows the world log's steps as turns | host (`Replay.user`) | yes |
| 2 | **Every request is built afresh:** one system and one user message; the turn's own message (the step) never reaches the model | engine, as is (`replace_context` with `system` and `messages`) | yes (AIDE's form, with a user message) |
| 3 | **A JSON-schema response format** on every request (named, `strict: true`); Fausth's request parameters (§9.5) have none | `wire.ts` | yes (bytes) (SPEC-DIFF S1) |
| 4 | **Reading a structured reply:** JSON parse, the schema's checks (types, required, enum, pattern, strict or loose objects), zod's member order; a failed read fails the primitive | `wire.readReply`, `Replay.reply` → `allow` | yes (static check, four failures) (S2) |
| 5 | **The next call depends on the parsed reply and the world:** Metadata after any read Extraction; step two when `twoStep` and the element id resolves in the snapshot's xpath map | `Replay.reply` → `retry` | yes |
| 6 | **Values made from the reply:** the step-two prompt's description of the first action, the Metadata prompt's `JSON.stringify(extraction, null, 2)` in zod's order | host values `${PREVIOUS_ACTION}`, `${EXTRACTED}` | yes (A2's logged values would show them) |
| 7 | **The page-to-text step** (the hybrid snapshot) is taken from the world log as Stagehand's output, not rebuilt from CDP answers | world log level A | yes for the bytes; level B not logged (run README, For the user) |
| 8 | **The extract schema's zod round trips** (`additionalProperties: {}`, draft-07 `$schema`) | `wire.extractSchema` for the run's subset; URL fields (numeric ids) and other keywords refused | for the run's schemas |
| 9 | **The callback is ours:** a base URL, Chat Completions instead of the Responses API, Node's headers | the driver (`runs/…/driver/run_task.mjs`) | n/a (research/stagehand-versions/wrapper.md) |
| 10 | The AI SDK's retries (`maxRetries` 2 on 429/5xx/network) | not built (none in the run) | no |
| 11 | Self-heal (a third act call after a failed action), variables, `systemPrompt`, extract screenshots, the Browserbase cache and Model Gateway | off by default and in the run; texts would need their blocks (the builders have them) | no |

## For the user

Decisions that change what the entry is; the conservative option is what the files do.

1. **What "Stagehand" is in v4.** v4 has no agent; its agents are other harnesses on its tool facade
   (`packages/integrations`). The entry records Stagehand's own model calls (act, observe, extract) under a fixed
   script. Alternative: an integration (e.g. its pi or Claude Code adapter) would record another harness's loop with
   Stagehand's tool texts; that is a different entry.
2. **The callback's client.** Taken: the extension's own AI SDK path in chat mode (`research/stagehand-versions/
   wrapper.md`). Alternatives: the Responses API (what `openai/<model>` uses; needs `/v1/responses` through OpenRouter),
   or intercepting the extension's own traffic (its own headers, a TLS man-in-the-middle).
3. **Level B of the world** (the CDP answers under the snapshot) is not logged; see the run README.

## Licence

Stagehand is MIT licensed:

```
MIT License

Copyright (c) 2024 Browserbase Inc.

Permission is hereby granted, free of charge, to any person obtaining a copy of this software and associated
documentation files (the "Software"), to deal in the Software without restriction, including without limitation the
rights to use, copy, modify, merge, publish, distribute, sublicense, and/or sell copies of the Software, and to permit
persons to whom the Software is furnished to do so, subject to the following conditions:

The above copyright notice and this permission notice shall be included in all copies or substantial portions of the
Software.

THE SOFTWARE IS PROVIDED "AS IS", WITHOUT WARRANTY OF ANY KIND, EXPRESS OR IMPLIED, INCLUDING BUT NOT LIMITED TO THE
WARRANTIES OF MERCHANTABILITY, FITNESS FOR A PARTICULAR PURPOSE AND NONINFRINGEMENT. IN NO EVENT SHALL THE AUTHORS OR
COPYRIGHT HOLDERS BE LIABLE FOR ANY CLAIM, DAMAGES OR OTHER LIABILITY, WHETHER IN AN ACTION OF CONTRACT, TORT OR
OTHERWISE, ARISING FROM, OUT OF OR IN CONNECTION WITH THE SOFTWARE OR THE USE OR OTHER DEALINGS IN THE SOFTWARE.
```

`texts.yaml` quotes `packages/extension/prompt.ts`; `wire.ts` ports `diffCombinedTrees`, `trimTrailingTextNode` and
`describeAction`; the run's driver copies `llm/aiSdkClient.ts`'s provider path.
