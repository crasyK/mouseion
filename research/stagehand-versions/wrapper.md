# Stagehand 4.5.0: the run's wrapper and the callback

**The endpoint.** Stagehand v4 has three ways to a model (`research/stagehand-versions/README.md`): built-in providers
called from the extension's service worker (`openai/…` etc., fixed provider URLs, no base URL), Browserbase's Model
Gateway, or the client LLM callback (`model: {generate}`). Only the callback reaches the recording proxy without
interception. Options considered:

1. **The callback with the extension's own provider path** (taken): `generateWithAiSdk` and the message transform
   copied from `llm/aiSdkClient.ts` (MIT), the AI SDK versions the extension bundles, `createOpenAI({baseURL, apiKey})
   .chat(model)`. The request body is what the extension builds for an `openai/<model>` model in chat mode; the
   prompts, schemas and reading of replies are Stagehand's.
2. The callback as Stagehand's docs example writes it (`packages/sdk-ts/examples/customLlm.ts`: the `openai` package's
   Responses API, `strict: true`): not taken; it's an example, not Stagehand's code, and it throws on anything but
   structured calls.
3. The built-in `openai/<model>` path with its traffic redirected (`--host-resolver-rules` to a local TLS terminator,
   `--ignore-certificate-errors`): the extension's own bytes and headers, but over the Responses API
   (`/v1/responses`, which the proxy and GLM's OpenRouter route would have to take) and a man-in-the-middle of the
   browser. Not taken (the brief names the callback).

**What the callback adds or changes** against the extension's `openai/<model>` path:
- a base URL (the proxy's `/r/<trial>/v1`); the extension's providers have none;
- `openai.chat(model)` (Chat Completions) instead of `openai.responses(model)`, which the extension uses unless the
  call has stop sequences (none of Stagehand's calls have);
- the request leaves from Node's fetch in the SDK process, not the service worker's: headers differ (`user-agent:
  ai/7.0.155 ai-sdk/provider-utils/5.0.5 runtime/node.js/22` and undici's set instead of Chrome's), the body doesn't;
- the protocol package's zod checks of the params and result (`LLMGenerateParamsSchema`, `LLMGenerateResultSchema`)
  are left out of the copy (the package isn't published); the extension runs its own checks on the result anyway.
Nothing else: no temperature, effort, token limit or system text of its own.

**The driver.** `localBrowser.launch({headless: true, chromiumSandbox: false, executablePath: /usr/bin/chromium})`,
`Stagehand.create({browser, model: {generate}})` with every other setting at its default (no `systemPrompt`,
`selfHeal` off, no cache, `domSettleTimeoutMs` default), then the task's steps in order: `act(text)`, `observe(text)`
(then `act(action)` for each observed action: no model call), `extract(text, z.fromJSONSchema(schema))`. MiniWoB
steps repeat until the page posts its reward (act up to 4 times, observe-then-act up to 2 rounds); the instruction is
the page's `#query` text, read with `page.locator('#query').innerText()`. The script is ours: Stagehand has no loop.
