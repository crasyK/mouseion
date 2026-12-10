# Stagehand 4.5.0, recording run 1 (2026-12-10)

Specialized round 2, batch 2 (decision 35; brief `docs/briefs/specialized-round2-entry.md`). Stagehand v4's
act/observe/extract under a fixed script per task, on the gaming PC, through the OpenRouter recording proxy: a smoke
and 10 tasks. The rebuild (`harnesses/stagehand/4.5.0/`) replays all 11 recordings **TOKEN- and WIRE-IDENTICAL, 31
of 31 requests byte-identical**.

## For the user

- **v4's loop runs headless and locally: yes.** The SDK loads its extension into Debian's Chromium 156 over CDP and
  everything ran in a container (`chromiumSandbox: false`). But **v4 has no agent loop**: v3's `agent()` is gone; its
  "agents" are other harnesses on Stagehand's tool facade (`packages/integrations`). So this entry records
  Stagehand's own model calls (act, observe, extract) under a fixed script per task (`tasks.json`), which is ours.
  An integration (Stagehand's pi or Claude Code adapter) would be a different entry.
- **The callback is the endpoint, and it is ours** (`research/stagehand-versions/wrapper.md`): it runs the
  extension's own provider code (`generateWithAiSdk`, ai 7.0.155, @ai-sdk/openai 4.0.8) with a base URL and **Chat
  Completions instead of the Responses API** the extension uses for `openai/<model>`; the request leaves from Node,
  so its headers are the AI SDK's on Node, not Chrome's. The body is Stagehand's. Alternatives (Responses API through
  OpenRouter; intercepting the extension's own TLS traffic) are the user's call.
- **Level B of the world is not logged:** the copy reads Stagehand's snapshot (tree, xpath map) from the world log,
  taken with Stagehand's own `page.snapshot()` inside the callback; the CDP answers under it stay inside the
  extension's service worker. Logging them needs a patched copy of the extension's `service-worker.js` (a logging
  wrapper around `chrome.debugger.sendCommand`); not done.
- No effort setting exists in Stagehand (none sent); reasoning comes back from OpenRouter (`reasoning`,
  `reasoning_details`) but no request carries an earlier reply.

## Setup

| | |
|---|---|
| Stagehand | npm `@browserbasehq/stagehand` 4.5.0 (tarball sha256 `362ce821…`), tag commit `a64ed2a8`; extension runtime 1.4.0 (`service-worker.js` sha256 `839acf67…`, checked in the image: `extension-sha256.txt`) |
| Libraries | `driver/package-lock.json` (sha256 `fe669762…`): Stagehand 4.5.0, ai 7.0.155, @ai-sdk/openai 4.0.8 with provider-utils 5.0.5 and provider 4.0.2 as the extension bundles them (overrides), zod 4.6.6; `npm ci --ignore-scripts` |
| Image | `Dockerfile`: `node:22.24.0-trixie-slim@sha256:8aab0e10…`, Chromium 156.0.8078.129 and python3 3.13.5 from snapshot.debian.org `20261209T000000Z`, MiniWoB++ `a7658beb` checked file by file; image `sha256:4d563416…`; user `node` |
| Driver | `driver/run_task.mjs` (the file that ran, also inside the image): `localBrowser.launch({headless: true, chromiumSandbox: false})`, `Stagehand.create({browser, model: {generate}})`, Stagehand's defaults otherwise (no `systemPrompt`, `selfHeal` off, no cache); the callback as above; the world log |
| Model | `z-ai/glm-5.3-flash` on OpenRouter through the proxy `192.0.2.1:8789`, Chat Completions, not streamed; no temperature, token limit or effort (Stagehand sets none) |
| World | `serve_pages.py` (browser-use's `serve_miniwob.py` plus `/pages/`): MiniWoB++ pages seeded per task, an hour per episode, rewards to `rewards.jsonl`; `pages/` three WebVoyager-style pages of our own (a shop table, a recipe with a non-`select` dropdown, a catalogue search); Chromium's other traffic to a dead proxy port |
| Tasks | `tasks.json`: `smoke` (extract a code word, observe a link, act on it); MiniWoB `click-button`, `click-link`, `enter-text`, `choose-list`, `click-tab-2` (act the page's `#query` until the reward, at most 4 times), `click-checkboxes`, `login-user` (observe the query, act every observed action, at most 2 rounds); `shop-extract` (two extracts), `recipe-dropdown` (act on the dropdown, extract), `search-flow` (two acts, observe, extract) |
| Limits | 20 minutes a trial, 2 CPUs, 3 GB, 3 at once |

## The run

```
# on recording-pc, ~/mouseion/stagehand holds this folder's files (rsync, without node_modules)
ONLY=smoke JOB=stagehand-4.5.0-smoke ./record-stagehand.sh    # the smoke
./record-stagehand.sh                                         # the 10 tasks
# on the homeserver: each trial's world log next to its recording, then replay
rsync -a recording-pc:mouseion/stagehand/jobs/ data/stagehand-trials/
cp data/stagehand-trials/<job>/<trial>/world.jsonl recordings/openrouter/<trial>.world.jsonl
python3 tools/verify.py --run 2026-12-10-stagehand-rec1
```

- 2026-12-10 07:20:13 UTC: the image built; the smoke (`smoke__9bQoZFu`, 7 s, 4 calls).
- 07:20:37–07:21:19 UTC: the 10 tasks, all exit 0, 2–30 s each.
- Spend: **$0.006** for the 11 recordings (OpenRouter's `usage.cost`); the key's total was $0.925 after the run
  (other agents share it).

## Results

`python3 tools/verify.py --run 2026-12-10-stagehand-rec1`: 11 of 11 as expected.

| Recording | Calls | Tokens in / out | Reward | Note |
|---|---|---|---|---|
| `smoke__9bQoZFu` | Extraction, Metadata, Observation, Act | 1,765 / 253 | – | every call kind |
| `click-button__hNcH8GA` | Act | 1,068 / 42 | 1 | |
| `click-link__hIl9KAI` | Act | 1,145 / 100 | 1 | |
| `enter-text__wc6F5nd` | Act ×3 | 3,086 / 1,438 | 1 | fill, then the button |
| `click-checkboxes__YqJqj5d` | Observation | 665 / 257 | 1 | three observed actions acted (no calls) |
| `choose-list__HPesYHh` | Act ×3 | 3,107 / 5,181 | 1 | `selectOptionFromDropdown` |
| `login-user__3g8w1rj` | Observation | 697 / 272 | 1 | three observed actions acted |
| `click-tab-2__cQ5P4uA` | Act ×4 | 4,798 / 1,990 | none | one action failed; no reward in 4 acts |
| `shop-extract__Yo8QRbC` | Extraction, Metadata ×2 | 1,960 / 540 | – | array of objects |
| `recipe-dropdown__5d30ucs` | Act, Act (step two), Extraction, Metadata | 2,155 / 402 | – | **two-step act**: the second call sees the tree diff |
| `search-flow__dYRZ0OD` | Act ×2, Observation, Extraction, Metadata | 2,774 / 1,401 | – | |

31 requests, 23,220 tokens in, 11,876 out (reasoning included). No failed read, no retry, nothing outside
`POST /v1/chat/completions`. On every call that shows a whole tree, the tree the driver logged is the tree in the
request.
