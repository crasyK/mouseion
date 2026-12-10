// The static check's first half: Stagehand's own request builders, offline. Runs Stagehand 4.5.0's inference.ts
// (act, observe, extract: the extension's prompts, schemas and reading of replies) with the recording run's callback
// (runs/2026-12-10-stagehand-rec1/driver/run_task.mjs: its section "the extension's own AI SDK path", taken from the
// file as it is) over the AI SDK's chat model with a mock fetch: no socket is opened, each request's bytes and headers
// are captured and a scripted reply is returned. Writes captured.json (the scenarios, each call's request and what
// Stagehand made of the reply) and schemas.json's three fixed schemas as they went on the wire.
//
//   node --import tsx checks/capture.ts <work dir> <stagehand checkout> <scenarios.json> <out dir>
//
// <work dir>: a directory holding the driver's node_modules (npm ci of driver/package-lock.json); the extension's
// inference.ts, prompt.ts and types/private/handlers.ts are copied into <work dir>/ext/ so that their `zod/v4` import
// resolves to the driver's zod 4.6.6, and the callback section into <work dir>/callback.mjs.
import { copyFileSync, mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath, pathToFileURL } from "node:url";

const [work, checkout, scenariosPath, outDir] = process.argv.slice(2);
if (!outDir) throw new Error("usage: capture.ts <work dir> <stagehand checkout> <scenarios.json> <out dir>");
const HERE = dirname(fileURLToPath(import.meta.url));
const ext = join(checkout, "packages/extension");
for (const f of ["inference.ts", "prompt.ts", "types/private/handlers.ts"]) {
  mkdirSync(dirname(join(work, "ext", f)), { recursive: true });
  copyFileSync(join(ext, f), join(work, "ext", f));
}
const driver = readFileSync(join(HERE, "../../../../runs/2026-12-10-stagehand-rec1/driver/run_task.mjs"), "utf8");
const a = driver.indexOf("// ---------- the extension's own AI SDK path");
const b = driver.indexOf("// ---------- the run ----------");
if (a < 0 || b < 0) throw new Error("run_task.mjs: the callback section's markers are missing");
writeFileSync(join(work, "callback.mjs"), [
  'import { generateText, jsonSchema, Output } from "ai";', 'import { z } from "zod/v4";',
  'import { createOpenAI } from "@ai-sdk/openai";',
  driver.slice(a, b), "export { aiSdkMessages, generateWithAiSdk, createOpenAI, z };", ""].join("\n"));

const inference = await import(pathToFileURL(join(work, "ext/inference.ts")).href);
const prompt = await import(pathToFileURL(join(work, "ext/prompt.ts")).href);
const handlers = await import(pathToFileURL(join(work, "ext/types/private/handlers.ts")).href);
const ALL: string[] = Object.values(handlers.SupportedUnderstudyAction);
const STEP2 = ALL.filter((x) => x !== handlers.SupportedUnderstudyAction.SELECT_OPTION_FROM_DROPDOWN);
const { generateWithAiSdk, createOpenAI, z } = await import(pathToFileURL(join(work, "callback.mjs")).href);

type Obj = Record<string, unknown>;
const scenarios = JSON.parse(readFileSync(scenariosPath, "utf8")) as Obj[];
const out: Obj[] = [];
const fixed: Obj = {};
for (const sc of scenarios) {
  const replies = [...(sc.replies as string[])];
  const captured: Obj[] = [];
  const fetch = async (url: string, init: { body: string; headers: Record<string, string> }) => {
    const headers = Object.fromEntries(Object.entries(init.headers ?? {}).map(([k, v]) => [k.toLowerCase(), v]));
    delete headers.authorization;
    captured.push({ url, body: init.body, headers });
    const content = replies.shift();
    if (content === undefined) throw new Error(`${String(sc.name)}: no scripted reply left`);
    return new Response(JSON.stringify({ id: "x", object: "chat.completion", created: 0, model: "m",
      choices: [{ index: 0, message: { role: "assistant", content }, finish_reason: "stop" }],
      usage: { prompt_tokens: 1, completion_tokens: 1, total_tokens: 2 } }), { status: 200, headers: { "content-type": "application/json" } });
  };
  const model = createOpenAI({ baseURL: "http://stub.invalid/v1", apiKey: "stub", fetch }).chat(sc.model as string);
  const generate = (params: Obj) => generateWithAiSdk(model, params);
  let result: unknown = null;
  let error: string | null = null;
  try {
    // actService: the first call's instruction is buildActPrompt(...), the second's buildStepTwoPrompt(...)
    if (sc.kind === "act") result = await inference.act({ instruction: prompt.buildActPrompt(sc.action, ALL, undefined), domElements: sc.dom, generate, userProvidedInstructions: "" });
    else if (sc.kind === "step_two") result = await inference.act({ instruction: prompt.buildStepTwoPrompt(sc.action, sc.previous, STEP2, undefined), domElements: sc.dom, generate, userProvidedInstructions: "" });
    else if (sc.kind === "observe") result = await inference.observe({ instruction: sc.instruction, domElements: sc.dom, generate, userProvidedInstructions: "", supportedActions: ALL });
    else if (sc.kind === "extract") {
      // the SDK's z.toJSONSchema of the script's schema, then the extension's z.fromJSONSchema (transformUrlStringsToNumericIds
      // changes nothing without url fields)
      const sdk = z.json().parse(z.toJSONSchema(z.fromJSONSchema(sc.schema)));
      result = await inference.extract({ instruction: sc.instruction, domElements: sc.dom, schema: z.fromJSONSchema(sdk), generate, userProvidedInstructions: "" });
    } else throw new Error(`kind ${String(sc.kind)}`);
  } catch (e) {
    error = e instanceof Error ? `${e.name}: ${e.message.split("\n")[0]}` : String(e);
  }
  for (const c of captured) {
    const js = (JSON.parse(c.body as string) as Obj).response_format as Obj;
    const name = (js.json_schema as Obj).name as string;
    if (["Act", "Observation", "Metadata"].includes(name)) fixed[name] = (js.json_schema as Obj).schema;
  }
  out.push({ ...sc, captured, result, error });
}
mkdirSync(outDir, { recursive: true });
writeFileSync(join(outDir, "captured.json"), JSON.stringify(out, null, 1));
writeFileSync(join(outDir, "schemas.json"), JSON.stringify({ Act: fixed.Act, Observation: fixed.Observation, Metadata: fixed.Metadata }, null, 1));
console.log(`captured ${out.reduce((n, s) => n + (s.captured as unknown[]).length, 0)} requests in ${out.length} scenarios`);
