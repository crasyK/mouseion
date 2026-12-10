# Stagehand 4.5.0: replies (no tools)

No call offers tools; every reply is JSON text under a strict response format.

1. **The AI SDK** (`Output.object`): the message's `content` (empty when missing) is parsed with secure-json-parse;
   unparseable → `NoObjectGeneratedError: could not parse the response`; then checked with zod against
   `z.fromJSONSchema(<the call's schema>)`; a mismatch (wrong type, missing member, an extra member in a strict object,
   an id that fails the pattern, a method outside the enum) → `NoObjectGeneratedError: response did not match
   schema`. The callback throws; the extension's `generate` rejects; the primitive (`act`, `observe`, `extract`)
   rejects with it. No retry, no repair.
2. **The extension** checks the result again (`createLLMGenerateResultSchema`, then inference's zod schemas: same
   constraints) and keeps zod's output: an object's declared members in schema order, then (loose objects) the
   other members in the reply's order; numbers as JS numbers (`12.50` → `12.5`).
3. **What follows:**
   - Extraction: the Metadata call over `JSON.stringify(output, null, 2)`; its reply (progress, completed) ends
     `extract` (no further chunks in v4).
   - Act: `action: null` → "No action found" (no browser action). Otherwise the element id is looked up in the
     snapshot's xpath map (`trimTrailingTextNode`); unknown id → no action. Otherwise the method runs
     (`performUnderstudyMethod`); its failure ends `act` with `success: false` (self-heal off). `twoStep: true` →
     a new snapshot and the step-two call, whether the first action succeeded or not.
   - Observation: actions with `xpath=` selectors (unknown ids dropped); no further call.

The run had no failed read (31 replies). The copy (`wire.ts readReply`, `run.ts reply`) follows these rules; the
static check compares them with Stagehand's on 13 scenarios (four failures: an extra member, not JSON, a bad id
pattern, a wrong type).
