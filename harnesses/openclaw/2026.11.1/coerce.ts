// OpenClaw's schema-gated coercion before it validates a call's arguments (packages/llm-core/src/validation.ts,
// coerceWithJsonSchema and coercePrimitiveByType), ported for plain JSON Schemas (the 13 tools hold no $ref).
// MIT License, Copyright (c) 2026 OpenClaw Foundation.
//
// The pre_check binding (run.ts) modifies a call only when the coerced arguments pass the schema: OpenClaw runs the
// call with them and later requests show the model's own text (`shown: model`). Arguments that still fail keep the
// model's values, so the engine's `{args_indented}` shows what OpenClaw shows (`JSON.stringify(toolCall.arguments,
// null, 2)`, before coercion). TypeBox's own Convert step (numeric enums, records) is not ported (NOTES.md gap 7).
import { compileSchema } from "#fausth/schema.js";

type S = Record<string, unknown>;
const MAX_JSON = 64 * 1024;
const isObj = (v: unknown): v is Record<string, unknown> => typeof v === "object" && v !== null;

function matches(value: unknown, type: string): boolean {
  switch (type) {
    case "number": return typeof value === "number";
    case "integer": return typeof value === "number" && Number.isInteger(value);
    case "boolean": return typeof value === "boolean";
    case "string": return typeof value === "string";
    case "null": return value === null;
    case "array": return Array.isArray(value);
    case "object": return isObj(value) && !Array.isArray(value);
    default: return false;
  }
}

/** parseStrictFiniteNumber: a decimal number literal (no blanks, no hex), finite. */
function strictNumber(s: string): number | undefined {
  if (!/^[+-]?(\d+\.?\d*|\.\d+)([eE][+-]?\d+)?$/.test(s)) return undefined;
  const n = Number(s);
  return Number.isFinite(n) ? n : undefined;
}

function primitive(value: unknown, type: string): unknown {
  switch (type) {
    case "number": case "integer":
      if (value === null) return 0;
      if (typeof value === "string") {
        const n = strictNumber(value);
        if (n !== undefined && (type === "number" || Number.isSafeInteger(n))) return n;
      }
      if (typeof value === "boolean") return value ? 1 : 0;
      return value;
    case "boolean":
      if (value === null || value === "false" || value === 0) return false;
      if (value === "true" || value === 1) return true;
      return value;
    case "string":
      if (value === null) return "";
      if (typeof value === "number" || typeof value === "boolean") return String(value);
      return value;
    case "array": case "object":
      if (typeof value === "string" && value.trim() !== "" && value.length <= MAX_JSON) {
        try {
          const parsed: unknown = JSON.parse(value);
          if (matches(parsed, type)) return parsed;
        } catch { /* left for the validator */ }
      }
      return value;
    case "null":
      return value === "" || value === 0 || value === false ? null : value;
    default:
      return value;
  }
}

const types = (s: S): string[] => typeof s.type === "string" ? [s.type] : Array.isArray(s.type) ? (s.type as unknown[]).filter((t): t is string => typeof t === "string") : [];

function check(schema: S, value: unknown): boolean {
  try {
    return compileSchema(schema)(value);
  } catch {
    return false;
  }
}

export function coerce(value: unknown, schema: unknown): unknown {
  if (!isObj(schema)) return value;
  const s = schema as S;
  let next = value;
  if (Array.isArray(s.allOf)) for (const n of s.allOf) next = coerce(next, n);
  for (const k of ["anyOf", "oneOf"]) {
    const branches = s[k];
    if (!Array.isArray(branches)) continue;
    if (branches.some((b) => isObj(b) && check(b as S, next))) continue;
    for (const b of branches) {
      if (!isObj(b)) continue;
      const t = types(b as S);
      if (next !== null && t.length === 1 && t[0] === "null") continue;
      const c = coerce(structuredClone(next), b);
      if (check(b as S, c)) {
        next = c;
        break;
      }
    }
  }
  const t = types(s);
  const unionMember = t.length > 1 && t.some((x) => matches(next, x));
  if (t.length > 0 && !unionMember) {
    for (const x of t) {
      if (x === "null" && next !== null && t.length > 1) continue;
      const c = primitive(next, x);
      if (c !== next) {
        next = c;
        break;
      }
    }
  }
  if (t.includes("object") && isObj(next) && !Array.isArray(next)) {
    const props = isObj(s.properties) ? (s.properties as Record<string, unknown>) : undefined;
    const out = next as Record<string, unknown>;
    if (props) for (const [k, p] of Object.entries(props)) if (k in out) out[k] = coerce(out[k], p);
    if (isObj(s.additionalProperties)) {
      for (const k of Object.keys(out)) if (!props || !(k in props)) out[k] = coerce(out[k], s.additionalProperties);
    }
  }
  if (t.includes("array") && Array.isArray(next) && isObj(s.items)) {
    next = (next as unknown[]).map((item) => coerce(item, s.items));
  }
  return next;
}

/** The arguments OpenClaw runs a call with, or undefined when it would run them as they are (or reject them). */
export function coercedArgs(schema: unknown, args: unknown): unknown {
  const before = JSON.stringify(args);
  const after = coerce(structuredClone(args), schema);
  if (JSON.stringify(after) === before) return undefined;
  return isObj(schema) && check(schema as S, after) ? after : undefined;
}
