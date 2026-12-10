# Stagehand 4.5.0: request assembly

As the run's callback sends it (the extension's `generateWithAiSdk` over ai 7.0.155 / @ai-sdk/openai 4.0.8 chat),
`POST <base>/chat/completions`, not streamed:

```
{"model":"z-ai/glm-5.3-flash","response_format":{"type":"json_schema","json_schema":{"schema":{…},"strict":true,"name":"Act"}},
 "messages":[{"role":"system","content":"…"},{"role":"user","content":"…"}]}
```

- Compact JSON (`JSON.stringify`), raw UTF-8; key order `model`, `response_format`, `messages`. No `temperature`,
  `max_tokens`, `reasoning_effort`, `tools`, `stream`: Stagehand's services set none (`inference.ts`
  `generateStructured`: `systemPrompt`, one message, `responseFormat` only). `response_format.json_schema` has
  `schema`, `strict: true`, `name` (`description` would follow when given; never given).
- The user message is one text part, so the AI SDK writes `content` as a string.
- **Schemas** (`schemas-4.5.0.json`): Stagehand writes `z.toJSONSchema(<zod schema>)` (draft 2020-12) into the params;
  the callback reads it back with `z.fromJSONSchema` (as the extension's own path does) and the AI SDK writes it as
  draft-07 (`"$schema":"http://json-schema.org/draft-07/schema#"` first). Act, Observation and Metadata are fixed and
  strict (`additionalProperties: false`), with `pattern` `^\d+-\d+$` on element ids and the method `enum`; Act's
  `action` is `anyOf: [object, null]`. Extraction is the script's schema after four zod round trips (the SDK's
  `z.toJSONSchema(schema)`, the extension's `z.fromJSONSchema` and `transformUrlStringsToNumericIds`, inference's
  `z.toJSONSchema`, the callback's `z.fromJSONSchema`): every object gets `additionalProperties: {}` (zod's loose
  object) after its members. URL fields (`z.string().url()`) would become numeric ids; the run has none.
- **Headers** (Node, undici): `content-type: application/json`, `user-agent: ai/7.0.155 ai-sdk/provider-utils/5.0.5
  runtime/node.js/22`, `authorization: Bearer …`, plus undici's `accept: */*`, `accept-language: *`,
  `sec-fetch-mode: cors`, `accept-encoding: gzip, deflate`. From the extension itself the user agent and origin would
  be Chrome's (`wrapper.md`).
- **Reasoning:** OpenRouter returns `reasoning` and `reasoning_details` on GLM's replies; nothing is sent back, because
  no request carries an earlier reply (each call is one-shot). Effort: none set (Stagehand has no setting; the
  callback adds none).
- **History:** none. Each call is built from the current snapshot; the only carry-over is inside one primitive: the
  first act's action described in the step-two prompt and its tree diffed against the new one, and the parsed
  extraction in the Metadata prompt.
- **Order:** calls are sequential inside a primitive and between primitives (the script awaits each).
- **Retries:** `generateText`'s default `maxRetries: 2` (429, 5xx, network errors, with backoff) in the callback, as in
  the extension's own path; none happened in the run; the copy doesn't rebuild them.
