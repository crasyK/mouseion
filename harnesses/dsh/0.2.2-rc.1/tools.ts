// dsh 0.2.2-rc.1's tools: stubs (replay feeds the tool messages dsh sent; live answers every call with an error, as the
// rebuild doesn't run model-chosen commands), plus the parts of dsh's tool layer that shape what the model reads and
// don't depend on the world: the argument validator's messages (@deepseek-ai/dsh-tools validateJsonSchemaValue) and the
// repeat-tool reminders (@deepseek-ai/dsh-repeat-tool-reminder). How dsh's own tools answer is in
// research/dsh-versions/tool-results.md. MIT License, Copyright (c) 2026 DeepSeek (the rules ported below).
import type { Json } from "#fausth/values.js";

export type ToolAnswer = { ok: true; result: string } | { ok: false; error: string };
type Obj = Record<string, any>;

/** A stub: dsh's tools are not rebuilt (NOTES.md gap 9). The text follows dsh's `Error: <message>` form. */
export async function runTool(id: string, _input: Json): Promise<ToolAnswer> {
  return { ok: false, error: `Error: the ${id} tool is not rebuilt in Mouseion's dsh 0.2.2-rc.1 runner` };
}

// ---------- the argument validator (dsh-tools json-schema.ts checkValue) ----------

const diagnosticPath = (path: string) => (path === "" ? "arguments" : path);
const propertyPath = (path: string, key: string) => (path === "" ? key : `${path}.${key}`);
const isRecord = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);

function checkScalar(node: Obj, value: unknown, path: string): string[] {
  if (Array.isArray(node.enum) && !node.enum.includes(value)) return [`"${diagnosticPath(path)}" must be one of ${JSON.stringify(node.enum)}`];
  if ("const" in node && value !== node.const) return [`"${diagnosticPath(path)}" must be ${JSON.stringify(node.const)}`];
  return [];
}

/** The violations dsh reports for `value` against a tool's parameter schema, in its walk order: the object's missing
 * required properties, then each declared property's own violations in declaration order, then undeclared
 * properties (additionalProperties: false). Covers the schema subset dsh's tools use (type, properties, required,
 * additionalProperties, items, enum, const, oneOf). */
export function violations(node: Obj, value: unknown, path = ""): string[] {
  if (Array.isArray(node.oneOf)) {
    const matches = node.oneOf.filter((b: Obj) => violations(b, value, path).length === 0).length;
    return matches === 1 ? [] : [`"${diagnosticPath(path)}" must match exactly one oneOf branch (matched ${matches})`];
  }
  switch (node.type) {
    case undefined: return [];
    case "object": {
      if (!isRecord(value)) return [`"${diagnosticPath(path)}" must be an object`];
      const props: Obj = node.properties ?? {};
      const out: string[] = [];
      for (const key of (node.required ?? []) as string[]) if (!Object.hasOwn(value, key)) out.push(`missing required property "${propertyPath(path, key)}"`);
      for (const [key, child] of Object.entries(props)) if (Object.hasOwn(value, key)) out.push(...violations(child as Obj, value[key], propertyPath(path, key)));
      if (node.additionalProperties === false) for (const key of Object.keys(value)) if (!Object.hasOwn(props, key)) out.push(`"${propertyPath(path, key)}" is not a declared property (additionalProperties: false)`);
      return out;
    }
    case "array": {
      if (!Array.isArray(value)) return [`"${diagnosticPath(path)}" must be an array`];
      return node.items === undefined ? [] : value.flatMap((v, i) => violations(node.items, v, `${path}[${i}]`));
    }
    case "string": return typeof value === "string" ? checkScalar(node, value, path) : [`"${diagnosticPath(path)}" must be a string`];
    case "number": return typeof value !== "number" ? [`"${diagnosticPath(path)}" must be a number`] : checkScalar(node, value, path);
    case "integer": return typeof value !== "number" || !Number.isInteger(value) ? [`"${diagnosticPath(path)}" must be an integer`] : checkScalar(node, value, path);
    case "boolean": return typeof value === "boolean" ? checkScalar(node, value, path) : [`"${diagnosticPath(path)}" must be a boolean`];
    case "null": return value === null ? checkScalar(node, value, path) : [`"${diagnosticPath(path)}" must be null`];
    default: return [];
  }
}

// ---------- repeat-tool reminders (dsh-repeat-tool-reminder) ----------

const THRESHOLDS = [3, 5, 8];
const PREVIEW = 500;
export const GENTLE_REMINDER = "You are repeating the exact same tool call with identical arguments. Carefully analyze the previous result before calling again: if the task is not complete, try a different approach or different arguments instead of repeating the call.";

function sortJson(value: unknown): unknown {
  if (Array.isArray(value)) return value.map(sortJson);
  if (isRecord(value)) {
    const out: Obj = {};
    for (const k of Object.keys(value).sort()) out[k] = sortJson(value[k]);
    return out;
  }
  return value;
}

function detailed(tool: string, count: number, canonical: string): string {
  const preview = canonical.length <= PREVIEW ? canonical : `${canonical.slice(0, PREVIEW)}… (+${canonical.length - PREVIEW} more chars)`;
  return `Repeated tool call detected:\n- tool: ${tool}\n- consecutive_calls: ${count}\n- arguments: ${preview}\nThe repeated calls are not making progress. Do not call this tool with these exact arguments again. Inspect the latest result and choose a different action, different arguments, or finish the task if enough evidence has been gathered.`;
}

/** The reminders dsh adds after the calls of step `step`: one per call whose run of identical consecutive calls (same
 * tool, same arguments after a deep key sort; counted over the turn in call order) reaches 3, 5 or 8. `calls` are the
 * view's entries (spec 0.7 §5.3) in order. */
export function repeatReminders(calls: { step: number; tool: string; args: unknown }[], step: number): string[] {
  const out: string[] = [];
  let key = "";
  let count = 0;
  for (const c of calls) {
    const canonical = JSON.stringify(sortJson(c.args));
    const k = JSON.stringify([c.tool, canonical]);
    count = k === key ? count + 1 : 1;
    key = k;
    if (c.step === step && THRESHOLDS.includes(count)) out.push(count === THRESHOLDS[0] ? GENTLE_REMINDER : detailed(c.tool, count, canonical));
  }
  return out;
}
