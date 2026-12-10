// OpenCode 2.2.7's repair of a call's arguments before they are checked (core/src/plugin/tool-input-repair.ts, the
// `execute.before` hook), as the binding of the pre_check hook `repair` (Fausth 0.7 §5.4; NOTES.md gap 4). The
// repaired arguments run; the model's own text is what later requests show (`shown: model`). Ported from OpenCode
// 2.2.7 (MIT, Copyright (c) 2025 opencode). Not ported: the `bash` → `shell` alias and its note (gap 3, SPEC-DIFF O1).
//
// Repairs apply only when the input schema unambiguously supports them:
// - Stringified root or nested object: '{"limit":"20"}' -> { limit: 20 }
// - Closed object: { limit: "20", extra: true } -> { limit: 20 }
// - Optional null or empty-object placeholder: { limit: null } -> {}
// - Numeric or boolean string: { limit: "20", enabled: "false" } -> { limit: 20, enabled: false }
// - Nullable field: { count: "2" } -> { count: 2 }
// - Stringified array or compatible item: { tags: '["a"]', count: "2" } -> { tags: ["a"], count: [2] }
// - Positional tuple: { pair: ["2", "false"] } -> { pair: [2, false] }
// - Typed dictionary: { counts: { first: "2" } } -> { counts: { first: 2 } }
// - Nested fields and local references: { items: [{ count: "2" }] } -> { items: [{ count: 2 }] }
import type { Harness } from "#fausth/harness.js";
import type { Json } from "#fausth/values.js";

type Schema = { [k: string]: unknown };

const maxDepth = 6;

/** Effect's Predicate.isObject: a record, an array or a function. */
const isObject = (v: unknown): v is Record<string, any> => (typeof v === "object" && v !== null) || typeof v === "function";

/** Effect's Schema.fromJsonString(Schema.Unknown), decoded as an option. */
function decodeJson(text: string): unknown {
  try {
    return JSON.parse(text);
  } catch {
    return undefined;
  }
}

/** The repaired arguments of a call of `tool`, or the same value when nothing applies. */
export function repairArgs(harness: Harness, tool: string, args: unknown): unknown {
  // The outer Code Mode tool is not repaired (its `{ code }` input is trivial; the tools it calls are).
  if (tool === "execute") return args;
  const schema = harness.tools?.[tool]?.input as Schema | undefined;
  if (!schema || schema.type !== "object") return args;
  return repair(args, schema, schema, 0);
}

/** The binding of `opencode_repair`: `modify` with the repaired arguments, shown as the model wrote them. */
export function repairDecision(harness: Harness, input: Json): { ok: true; result: Json } {
  const call = (input as { call: { tool: string; args: Json } }).call;
  const repaired = repairArgs(harness, call.tool, call.args);
  if (repaired === call.args) return { ok: true, result: { decision: "allow" } };
  return { ok: true, result: { decision: "modify", args: repaired as Json, shown: "model" } };
}

function repair(value: unknown, schema: Schema, root: Schema, depth: number): unknown {
  if (depth > maxDepth) return value;

  if (typeof schema.$ref === "string") {
    const definitions = /^#\/\$defs\/[^/]+$/.test(schema.$ref)
      ? root.$defs
      : /^#\/definitions\/[^/]+$/.test(schema.$ref)
        ? root.definitions
        : undefined;
    if (!isObject(definitions)) return value;
    const target = Object.fromEntries(Object.entries(definitions).filter((entry) => isObject(entry[1])))[
      schema.$ref.slice(schema.$ref.lastIndexOf("/") + 1).replaceAll("~1", "/").replaceAll("~0", "~")
    ] as Schema | undefined;
    return target ? repair(value, target, root, depth + 1) : value;
  }

  if (Array.isArray(schema.type)) {
    if (value === null && schema.type.includes("null")) return value;
    if (schema.type.includes(typeof value)) return value;
    const types = schema.type.filter((type) => type !== "null");
    return types.length === 1 ? repair(value, { ...schema, type: types[0] }, root, depth + 1) : value;
  }

  if (schema.type === undefined) {
    if (Array.isArray(schema.anyOf) && Array.isArray(schema.oneOf)) return value;
    const branches = Array.isArray(schema.anyOf) ? schema.anyOf : schema.oneOf;
    if (!Array.isArray(branches) || value === null) return value;
    if (branches.some((branch) => !isObject(branch) || branch.type === typeof value)) return value;
    const candidates = branches.filter((branch) => isObject(branch) && branch.type !== "null");
    return candidates.length === 1 ? repair(value, candidates[0] as Schema, root, depth + 1) : value;
  }

  if (schema.type === "number" || schema.type === "integer") {
    if (typeof value !== "string" || value.trim() === "") return value;
    const parsed = Number(value);
    return Number.isFinite(parsed) && (schema.type !== "integer" || Number.isSafeInteger(parsed)) ? parsed : value;
  }
  if (schema.type === "boolean") return value === "true" ? true : value === "false" ? false : value;
  if (schema.type === "object") return repairObject(value, schema, root, depth);
  if (schema.type === "array") return repairArray(value, schema, root, depth);
  return value;
}

function repairObject(value: unknown, schema: Schema, root: Schema, depth: number): unknown {
  const parsed = typeof value === "string" ? decodeJson(value) : value;
  if (!isObject(parsed)) return value;

  const properties = isObject(schema.properties) ? schema.properties : {};
  const required = Array.isArray(schema.required) ? schema.required : [];
  const patterned = isObject(schema.patternProperties);
  const composed = Array.isArray(schema.allOf) || Array.isArray(schema.anyOf) || Array.isArray(schema.oneOf);

  return Object.keys(parsed).reduce<Record<string, unknown>>((result, key) => {
    const current = result[key];
    const declared = Object.hasOwn(properties, key);
    const property = declared ? properties[key] : !patterned ? schema.additionalProperties : undefined;

    if (!declared && schema.additionalProperties === false && !patterned && !composed) {
      const next = { ...result };
      delete next[key];
      return next;
    }
    if (!isObject(property)) return result;

    // Only a bare single-type property provably rejects null and `{}`. Compositions, enums,
    // constants, references and nullable flags may accept them, so those are left alone.
    const plain = typeof property.type === "string" && property.type !== "null" && !composed
      && ["anyOf", "oneOf", "allOf", "enum", "const", "$ref", "nullable"].every((keyword) => !(keyword in property));
    const placeholder = isObject(current) && Object.keys(current).length === 0 && property.type !== "object";
    if (declared && !required.includes(key) && plain && (current === null || placeholder)) {
      const next = { ...result };
      delete next[key];
      return next;
    }

    const repaired = repair(current, property as Schema, root, depth + 1);
    return repaired === current ? result : { ...result, [key]: repaired };
  }, parsed as Record<string, unknown>);
}

function repairArray(value: unknown, schema: Schema, root: Schema, depth: number): unknown {
  const parsed = typeof value === "string" ? decodeJson(value) : value;
  const tuple = Array.isArray(schema.prefixItems) ? schema.prefixItems : Array.isArray(schema.items) ? schema.items : undefined;

  if (Array.isArray(parsed)) {
    const repaired = parsed.map((item, index) => {
      const member = tuple ? (tuple[index] ?? (Array.isArray(schema.prefixItems) ? schema.items : schema.additionalItems)) : schema.items;
      return isObject(member) ? repair(item, member as Schema, root, depth + 1) : item;
    });
    return repaired.every((item, index) => item === parsed[index]) ? parsed : repaired;
  }

  if (tuple || !isObject(schema.items)) return value;
  const items = schema.items as Schema;
  const repaired = repair(value, items, root, depth + 1);
  const type = items.type;
  const compatible = type === "object"
    ? isObject(repaired)
    : type === "array"
      ? Array.isArray(repaired)
      : type === "integer"
        ? typeof repaired === "number" && Number.isSafeInteger(repaired)
        : type === "number"
          ? typeof repaired === "number" && Number.isFinite(repaired)
          : (type === "string" || type === "boolean") && typeof repaired === type;
  return compatible ? [repaired] : value;
}
