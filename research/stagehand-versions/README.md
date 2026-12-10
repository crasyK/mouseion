# Stagehand 4.5.0: research (2026-12-10)

Specialized round 2, batch 2 (decision 35). Entry `harnesses/stagehand/4.5.0/`, run `runs/2026-12-10-stagehand-rec1/`.

## Sources

| What | Value |
|---|---|
| npm | `@browserbasehq/stagehand@4.5.0` (latest stable on 2026-12-10; 4.6.0-alpha.* daily), tarball sha256 `362ce821cf82f42ffd9734c16f38bd7dfa2f33ec065451fbf5b00ad75333aabd`, sha512 `D2t2DCkC…` (npm `dist.integrity`), SLSA provenance; 18 files |
| Source | github.com/browserbase/stagehand, tag `@browserbasehq/stagehand@4.5.0` → commit `a64ed2a87f4128a918f8ab2dca6f59f0c5aed1a7` (2026-11-25); monorepo: `packages/sdk-ts` (the npm package), `packages/extension` (the "Stagehand Runtime" extension 1.4.0, protocol 3.2.0), `packages/protocol`, `packages/integrations` |
| Bundled extension | `dist/extension/` (manifest v3, `debugger`/`scripting`/`tabs` permissions, `minimum_chrome_version` 137), `service-worker.js` sha256 `839acf67…` (1.45 MB, AI SDK providers inside); build fingerprint `49e09418…` (`dist/assets/extension-build.json`) |
| Licence | MIT, "Copyright (c) 2024 Browserbase Inc." (`LICENSE`; the README says "Copyright 2026 Browserbase, Inc.", as the driver's comment quotes it); "Stagehand" is a trademark of Browserbase |
| Survey row | `research/specialized/README.md` (browser; "v4 logic moved into a browser extension; endpoint only via a bring-your-own-LLM callback") |

Downloads stayed in the session scratchpad (`sh-dl/pkg`, `sh-dl/src`); nothing of the original ran on the homeserver
except its pure builders (`prompt.ts`, `inference.ts`) and the AI SDK against a mock fetch (`harnesses/stagehand/4.5.0/
checks/capture.ts`), sockets never opened.

## What v4 is

**No agent loop.** v3's `agent()` is gone in v4; `buildOperatorSystemPrompt` and the CUA prompts still sit in
`prompt.ts` but nothing calls them. v4 is three AI primitives on a Playwright-like driver:

- `act(instruction)`: snapshot → one `Act` call → the extension performs the chosen method on the element; if the
  reply sets `twoStep` (a non-`select` dropdown), a second snapshot, a diff of the two trees, and a second `Act`
  call with the step-two prompt (`services/actService.ts`). `act(action)` with an observed action makes no call;
  self-heal (a third call after a failed action) only with `selfHeal: true` (default off).
- `observe(instruction)`: snapshot → one `Observation` call → actions with xpath selectors.
- `extract(instruction, schema)`: snapshot → an `Extraction` call → a `Metadata` call over the parsed extraction
  (`inference.ts`).

"Agents" in v4 are other harnesses using Stagehand's tool facade (`packages/integrations`: `run`, `snapshot`,
`screenshot` tools for Claude Code, Codex, pi, Mastra…); their loop is theirs, not Stagehand's.

**The extension does the work.** The SDK (`Stagehand.create`) loads the extension into Chrome over CDP
(`Extensions.loadUnpacked`, Chrome started with `--enable-unsafe-extension-debugging`), attaches to its service worker
and sends it RPCs. The service worker takes the snapshots (CDP through `chrome.debugger`), builds the prompts and
calls the model itself: `model: {modelName: "openai/…", apiKey}` → the AI SDK's providers from the service worker,
**no base URL setting** (openai, anthropic, google, groq, cerebras only); `model: {generate}` → the **client LLM
callback**: the extension hands its `LLMGenerateParams` (`systemPrompt`, `messages`, `responseFormat`,
`temperature?`, `stopSequences?`, `tools?`) to the SDK process, which calls the consumer's function; with no model and
a Browserbase session, Browserbase's Model Gateway.

**Headless and local: yes.** `localBrowser.launch({headless: true})` with Debian's Chromium 156 in Docker worked on the
first try (`chromiumSandbox: false` in a non-root container). The smoke and 10 tasks recorded in under two minutes.

## How the run drives it (no Harbor)

`runs/2026-12-10-stagehand-rec1/driver/run_task.mjs`: a fixed script per task (`tasks.json`), Stagehand's defaults,
and the callback. The callback is **the extension's own provider path** copied (`llm/aiSdkClient.ts`:
`AiSdkMessagesSchema`'s transform and `generateWithAiSdk`) with the AI SDK versions the extension bundles (ai 7.0.155,
@ai-sdk/openai 4.0.8, provider-utils 5.0.5; pnpm-lock at the tag), over `createOpenAI({baseURL: <proxy>, apiKey})
.chat(model)`. What the callback changes against `openai/<model>` (`wrapper.md`): a base URL, Chat Completions instead
of the Responses API, Node's fetch instead of the service worker's (headers).

## Files

| File | What |
|---|---|
| `prompt-assembly.md` | the four system texts, the five user texts, their values |
| `request-assembly.md` | the request body, schemas, key order, headers; reasoning; what each call kind sends |
| `tool-results.md` | how replies are read (no tools): JSON, schema checks, failures; what the services do next |
| `side-calls.md` | other requests (none) |
| `compaction.md`, `memory.md` | none (one-shot calls; the cache is Browserbase's) |
| `world.md` | the raw-output cut: where Stagehand's code begins, what the world log holds |
| `wrapper.md` | the callback and what it adds; the driver; options considered |
| `example-request-4.5.0.json`, `example-request-step-two-4.5.0.json`, `schemas-4.5.0.json` | from the recording `recipe-dropdown__5d30ucs` and Stagehand's code |
