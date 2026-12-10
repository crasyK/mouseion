// Stagehand 4.5.0's wire, as the bring-your-own-LLM callback of the recording run sends it (runs/2026-12-10-stagehand-rec1/
// driver/run_task.mjs: the extension's own generateWithAiSdk with ai 7.0.155 and @ai-sdk/openai 4.0.8's chat model),
// and Stagehand's reading of a reply (research/stagehand-versions/request-assembly.md, tool-results.md).
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";

export type Obj = Record<string, unknown>;
const HERE = dirname(fileURLToPath(import.meta.url));

/** The three fixed schemas as the AI SDK sends them (z.toJSONSchema of inference.ts's zod schemas, read back with
 * z.fromJSONSchema in the callback and written as draft-07 by the AI SDK); schemas.json, made by checks/capture.ts. */
export const SCHEMAS = JSON.parse(readFileSync(join(HERE, "schemas.json"), "utf8")) as Record<"Act" | "Observation" | "Metadata", Obj>;

/** The headers the AI SDK sets on Node (ai 7.0.155, provider-utils 5.0.5); undici adds the rest. */
export const HEADERS: Record<string, string> = {
  "content-type": "application/json",
  "user-agent": "ai/7.0.155 ai-sdk/provider-utils/5.0.5 runtime/node.js/22",
};

/** An extract schema on the wire, from the JSON schema the script gave extract() (tasks.json's `schema`): the SDK's
 * z.toJSONSchema(z.fromJSONSchema(...)), the extension's z.fromJSONSchema and z.toJSONSchema, the callback's
 * z.fromJSONSchema and the AI SDK's draft-07 writer. For the subset the run uses (object, array, string, number,
 * boolean; properties, required, items): every object gets `additionalProperties: {}` (zod's loose object) after its
 * members, and the root `$schema` first. Checked against the real chain by checks/capture.ts. */
export function extractSchema(user: Obj): Obj {
  const walk = (s: Obj): Obj => {
    const out: Obj = {};
    for (const k of Object.keys(s)) {
      if (!["type", "properties", "required", "items", "description"].includes(k)) throw new Error(`extract schema: ${k} is not covered`);
    }
    if (s.type === "object") {
      out.type = "object";
      out.properties = Object.fromEntries(Object.entries((s.properties ?? {}) as Obj).map(([k, v]) => [k, walk(v as Obj)]));
      if (s.required) out.required = s.required;
      out.additionalProperties = {};
    } else if (s.type === "array") {
      out.type = "array";
      out.items = walk(s.items as Obj);
    } else if (["string", "number", "boolean"].includes(s.type as string)) {
      out.type = s.type;
    } else throw new Error(`extract schema: type ${String(s.type)} is not covered`);
    if (s.description !== undefined) out.description = s.description;
    return out;
  };
  return { $schema: "http://json-schema.org/draft-07/schema#", ...walk(user) };
}

/** The request body the AI SDK's chat model writes for a structured call (Output.object, no tools, no temperature,
 * no stop sequences): model, response_format, messages; a one-part user message as a string. */
export function body(model: string, name: string, schema: Obj, system: string, user: string): string {
  return JSON.stringify({
    model,
    response_format: { type: "json_schema", json_schema: { schema, strict: true, name } },
    messages: [{ role: "system", content: system }, { role: "user", content: user }],
  });
}

export class ReadError extends Error {}

/** zod 4.6.6's parse of a value against one of these JSON schemas, as z.fromJSONSchema builds it: types, required
 * members, enum, pattern, anyOf with null, strict (`additionalProperties: false`) or loose (`{}`) objects. The output
 * has an object's declared members in schema order, then (loose) the others in the reply's order. */
export function parse(schema: Obj, value: unknown, path = "$"): unknown {
  if (Array.isArray(schema.anyOf)) {
    for (const option of schema.anyOf as Obj[]) {
      try { return parse(option, value, path); } catch (e) { if (!(e instanceof ReadError)) throw e; }
    }
    throw new ReadError(`${path}: no option fits`);
  }
  switch (schema.type) {
    case "null":
      if (value !== null) throw new ReadError(`${path}: expected null`);
      return null;
    case "string":
      if (typeof value !== "string") throw new ReadError(`${path}: expected string`);
      if (Array.isArray(schema.enum) && !(schema.enum as unknown[]).includes(value)) throw new ReadError(`${path}: not in enum`);
      if (typeof schema.pattern === "string" && !new RegExp(schema.pattern).test(value)) throw new ReadError(`${path}: pattern`);
      return value;
    case "number":
      if (typeof value !== "number" || !Number.isFinite(value)) throw new ReadError(`${path}: expected number`);
      return value;
    case "boolean":
      if (typeof value !== "boolean") throw new ReadError(`${path}: expected boolean`);
      return value;
    case "array":
      if (!Array.isArray(value)) throw new ReadError(`${path}: expected array`);
      return value.map((v, i) => parse(schema.items as Obj, v, `${path}[${i}]`));
    case "object": {
      if (typeof value !== "object" || value === null || Array.isArray(value)) throw new ReadError(`${path}: expected object`);
      const v = value as Obj;
      const props = (schema.properties ?? {}) as Obj;
      const required = (schema.required ?? []) as string[];
      const out: Obj = {};
      for (const [k, sub] of Object.entries(props)) {
        if (!(k in v) || v[k] === undefined) {
          if (required.includes(k)) throw new ReadError(`${path}.${k}: missing`);
          continue;
        }
        out[k] = parse(sub as Obj, v[k], `${path}.${k}`);
      }
      const extra = Object.keys(v).filter((k) => !(k in props));
      if (schema.additionalProperties === false && extra.length > 0) throw new ReadError(`${path}: unrecognized keys ${extra.join(", ")}`);
      for (const k of extra) out[k] = v[k];
      return out;
    }
    default:
      throw new Error(`schema type ${String(schema.type)} is not covered`);
  }
}

/** The AI SDK's Output.object on a chat reply: the message's text (content, else ""), parsed as JSON and checked
 * against the call's schema; a failure is NoObjectGeneratedError, so the callback throws and the primitive fails. */
export function readReply(schema: Obj, text: string): unknown {
  let value: unknown;
  try { value = JSON.parse(text); } catch { throw new ReadError("the reply is not JSON"); }
  return parse(schema, value);
}

/** packages/extension/understudy/a11y/snapshot/treeFormatUtils.ts diffCombinedTrees (4.5.0): the lines of the new
 * tree whose trimmed text the old tree lacks, with their common indent removed; "" when none. */
export function diffCombinedTrees(prevTree: string, nextTree: string): string {
  const prevSet = new Set((prevTree || "").split("\n").map((l) => l.trim()).filter((l) => l.length > 0));
  const added: string[] = [];
  for (const line of (nextTree || "").split("\n")) {
    const core = line.trim();
    if (!core) continue;
    if (!prevSet.has(core)) added.push(line);
  }
  if (added.length === 0) return "";
  let minIndent = Infinity;
  for (const l of added) {
    if (!l.trim()) continue;
    const m = l.match(/^\s*/);
    const indentLen = m ? m[0]!.length : 0;
    if (indentLen < minIndent) minIndent = indentLen;
  }
  if (!isFinite(minIndent)) minIndent = 0;
  return added.map((l) => (l.length >= minIndent ? l.slice(minIndent) : l)).join("\n");
}

/** utils.ts trimTrailingTextNode (4.5.0). */
export function trimTrailingTextNode(path: string | undefined): string | undefined {
  return path?.replace(/\/text\(\)(\[\d+\])?$/iu, "");
}

/** actService.ts describeAction (4.5.0), of the normalised first action. */
export function describeAction(action: { method: string; description: string; arguments: string[] }): string {
  return `method: ${action.method}, description: ${action.description}, arguments: ${action.arguments?.join(", ") ?? ""}`;
}
