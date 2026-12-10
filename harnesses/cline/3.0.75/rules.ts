// Cline CLI 3.0.75's runtime rules that decide what the model reads next, ported for the rebuild's host bindings:
// - argument handling (pre_check): the AI SDK repair hook (llms/src/providers/ai-sdk.ts repairMalformedToolCall →
//   shared/src/parse/json.ts parseJsonStream: jsonrepair unless a string is unterminated, then the bare-object repair),
//   Cline's parseToolInput (agents/src/agent-runtime.ts: an empty text is `{}`, an unparseable one `{}` with
//   `Tool call <name> emitted invalid JSON arguments: <reason>`), normalizeJsonLikeStringsForSchema, and the lenient
//   Zod schemas of core's tools (core/src/extensions/tools/schemas.ts: union shapes, aliases, z.coerce.number, unknown
//   keys stripped) mapped onto the declared shape for Fausth's schema check;
// - (the loop guard, the mistake limit and the completion tool's end are the file's since Fausth 0.7.4: harness.yaml);
// - the output-limit recovery (agent-runtime.ts): a text-only reply cut at the limit is retried once per run after a
//   forced basic compaction (retryTruncatedTurnWithCompaction), later ones get the nudge (recoverFromIncompleteMaxTokensTurn,
//   at most 3 in a row, reset by a reply with calls), then the run fails.
// Apache License 2.0, Copyright 2026 Cline Bot Inc. (the rules ported).
import { jsonrepair } from "jsonrepair";
import type { Json } from "#fausth/values.js";

type Obj = Record<string, any>;
const isRecord = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);

// ---------- argument texts ----------

function hasUnterminatedString(text: string): boolean {
  let inDouble = false, inSingle = false, escapeNext = false;
  for (const ch of text) {
    if (escapeNext) { escapeNext = false; continue; }
    if (ch === "\\") { escapeNext = true; continue; }
    if (!inSingle && ch === '"') inDouble = !inDouble;
    else if (!inDouble && ch === "'") inSingle = !inSingle;
  }
  return inDouble || inSingle;
}

const BARE_OBJECT_RE = /^\{\s*"([A-Za-z0-9_.$-]+)"\s*:\s*([\s\S]+?)\s*\}$/;
function repairBareObjectValue(text: string): Obj | undefined {
  const m = BARE_OBJECT_RE.exec(text);
  if (!m) return undefined;
  const value = m[2]!.trim();
  if (!value) return undefined;
  const ch = value[0];
  if (ch === '"' || ch === "{" || ch === "[" || value === "true" || value === "false" || value === "null" || Number.isFinite(Number(value))) return undefined;
  return JSON.parse(`{"${m[1]}":${JSON.stringify(value)}}`);
}

/** shared/src/parse/json.ts parseJsonStream: the repaired value, or the input string when nothing repairs it. */
export function parseJsonStream(input: string): unknown {
  const text = input.trimStart();
  if (text[0] !== "{" && text[0] !== "[") return input;
  try { return JSON.parse(text); } catch { /* repair below */ }
  if (!hasUnterminatedString(text)) {
    try { return JSON.parse(jsonrepair(text)); } catch { /* bare-object repair below */ }
  }
  return repairBareObjectValue(text) ?? input;
}

/** What Cline makes of an argument text that isn't JSON: the repaired value (AI SDK repair hook), or `{}` and the
 * parse error the call is answered with (agent-runtime.ts parseToolInput / parseToolArguments). */
export function parseMalformed(tool: string, text: string): { args: Json; repaired: boolean; error?: string } {
  if (!text.trim()) return { args: {}, repaired: false };
  const r = parseJsonStream(text);
  if (r !== text && typeof r !== "string") return { args: r as Json, repaired: true };
  const t = text.trim();
  const reason = t.startsWith("{") || t.startsWith("[")
    ? "Tool call arguments could not be parsed as JSON. Ensure the outer tool payload is valid JSON and escape embedded quotes/newlines inside string fields."
    : "Tool call arguments must be encoded as a JSON object or array.";
  return { args: {}, repaired: false, error: `Tool call ${tool} emitted invalid JSON arguments: ${reason}` };
}

// ---------- normalizeJsonLikeStringsForSchema (shared/src/parse/json.ts) ----------

function schemaTypes(s: Obj): string[] {
  return typeof s.type === "string" ? [s.type] : Array.isArray(s.type) ? s.type.filter((x: unknown) => typeof x === "string") : [];
}
function accepts(s: Obj, kind: "array" | "object"): boolean {
  if (schemaTypes(s).includes(kind)) return true;
  return (["anyOf", "oneOf", "allOf"] as const).some((k) => Array.isArray(s[k]) && s[k].some((b: unknown) => isRecord(b) && accepts(b, kind)));
}
function parseJsonStringForSchema(value: unknown, s: Obj): unknown {
  if (typeof value !== "string") return value;
  const t = value.trim();
  const arr = accepts(s, "array"), obj = accepts(s, "object");
  if ((!arr || !t.startsWith("[")) && (!obj || !t.startsWith("{"))) return value;
  try {
    const p = JSON.parse(t);
    if (Array.isArray(p)) return arr ? p : value;
    if (isRecord(p)) return obj ? p : value;
    return value;
  } catch { return value; }
}
export function normalizeJsonLike(input: unknown, s: Obj): unknown {
  const value = parseJsonStringForSchema(input, s);
  if (Array.isArray(value)) {
    if (!isRecord(s.items)) return value;
    let changed = false;
    const out = value.map((it) => { const n = normalizeJsonLike(it, s.items); changed ||= n !== it; return n; });
    return changed ? out : value;
  }
  if (!isRecord(value) || !isRecord(s.properties)) return value;
  let changed = false;
  const out: Obj = { ...value };
  for (const [k, ps] of Object.entries(s.properties)) {
    if (!(k in value) || !isRecord(ps)) continue;
    const n = normalizeJsonLike(value[k], ps);
    if (n !== value[k]) { out[k] = n; changed = true; }
  }
  return changed ? out : value;
}

// ---------- the lenient Zod schemas, mapped onto the declared shapes ----------

type Coerced = { ok: true; args: Obj } | { ok: false };
const NO: Coerced = { ok: false };
const str = (v: unknown): v is string => typeof v === "string";

/** z.coerce.number().int().positive().nullable().optional() (read ranges; insert_line without positive). */
function lineNumber(v: unknown, positive: boolean): { ok: boolean; value?: number | null; present: boolean } {
  if (v === undefined) return { ok: true, present: false };
  if (v === null) return { ok: true, value: null, present: true };
  const n = Number(v);
  if (!Number.isInteger(n) || (positive && n <= 0)) return { ok: false, present: true };
  return { ok: true, value: n, present: true };
}

function readRequest(v: unknown): Obj | null {
  if (!isRecord(v)) return null;
  const path = str(v.path) ? v.path : str(v.file_path) ? v.file_path : str(v.filePath) ? v.filePath : null;
  if (path === null) return null;
  const out: Obj = { path };
  for (const k of ["start_line", "end_line"]) {
    const r = lineNumber(v[k], true);
    if (!r.ok) return null;
    if (r.present) out[k] = r.value;
  }
  return out;
}

function readFiles(v: unknown): Coerced {
  const list = (items: unknown[], strings: boolean): Coerced => {
    const files: Obj[] = [];
    for (const it of items) {
      if (strings && str(it)) { files.push({ path: it }); continue; }
      const r = readRequest(it);
      if (!r) return NO;
      files.push(r);
    }
    return { ok: true, args: { files } };
  };
  if (str(v)) return { ok: true, args: { files: [{ path: v }] } };
  if (Array.isArray(v)) return v.every(str) ? list(v, true) : list(v, false);
  if (!isRecord(v)) return NO;
  for (const key of ["files", "paths"]) {
    const x = v[key];
    if (x === undefined) continue;
    if (Array.isArray(x)) { const r = list(x, true); if (r.ok) return r; continue; }
    if (str(x)) return { ok: true, args: { files: [{ path: x }] } };
    const r = readRequest(x);
    if (r) return { ok: true, args: { files: [r] } };
  }
  if (Array.isArray(v.file_paths) && v.file_paths.every(str)) return list(v.file_paths, true);
  if (str(v.file_paths)) return { ok: true, args: { files: [{ path: v.file_paths }] } };
  const r = readRequest(v);
  return r ? { ok: true, args: { files: [r] } } : NO;
}

/** A structured command ({command, args}) runs without a shell; for the check it stands as one string. */
function commandText(v: unknown): string | null {
  if (str(v)) return v;
  if (isRecord(v) && str(v.command) && v.command.length > 0 && (v.args === undefined || (Array.isArray(v.args) && v.args.every(str)))) {
    return [v.command, ...((v.args as string[] | undefined) ?? [])].join(" ");
  }
  return null;
}

function runCommands(v: unknown): Coerced {
  const many = (items: unknown[]): Coerced => {
    const out = items.map(commandText);
    return out.every((c) => c !== null) && out.length > 0 ? { ok: true, args: { commands: out as string[] } } : NO;
  };
  if (str(v)) return { ok: true, args: { commands: [v] } };
  if (Array.isArray(v)) return many(v);
  if (!isRecord(v)) return NO;
  if (v.commands !== undefined) {
    if (Array.isArray(v.commands)) return many(v.commands);
    const c = commandText(v.commands);
    return c === null ? NO : { ok: true, args: { commands: [c] } };
  }
  const single = commandText(v);
  if (single !== null) return { ok: true, args: { commands: [single] } };
  if (str(v.cmd)) return { ok: true, args: { commands: [v.cmd] } };
  return NO;
}

function editor(v: unknown): Coerced {
  if (!isRecord(v) || !str(v.path) || v.path.length === 0 || !str(v.new_text)) return NO;
  const out: Obj = { path: v.path };
  if (v.old_text !== undefined && v.old_text !== null) {
    if (!str(v.old_text)) return NO;
    out.old_text = v.old_text;
  }
  out.new_text = v.new_text;
  const r = lineNumber(v.insert_line, false);
  if (!r.ok) return NO;
  if (r.present) out.insert_line = r.value;
  return { ok: true, args: out };
}

function submit(v: unknown): Coerced {
  if (!isRecord(v) || !str(v.summary) || v.summary.length < 10 || typeof v.verified !== "boolean") return NO;
  return { ok: true, args: { summary: v.summary, verified: v.verified } };
}

const COERCE: Record<string, (v: unknown) => Coerced> = { read_files: readFiles, run_commands: runCommands, editor, submit_and_exit: submit };

/** The arguments Cline's tool would run with, in the declared shape, or { ok: false } when its Zod schema rejects them. */
export function coerce(tool: string, args: unknown, schema: Obj): Coerced {
  const f = COERCE[tool];
  return f ? f(normalizeJsonLike(args, schema)) : NO;
}

/** Zod 4's prettified error for the common cases of the two plain object schemas (editor, submit_and_exit), and the
 * unions' `Invalid input` (live only: the replay takes Cline's own text from the recording; NOTES.md gap 6). */
export function zodError(tool: string, args: unknown): string {
  const issues: string[] = [];
  const kind = (v: unknown) => (v === undefined ? "undefined" : v === null ? "null" : Array.isArray(v) ? "array" : typeof v);
  const fields: Record<string, [string, string][]> = {
    editor: [["path", "string"], ["new_text", "string"]],
    submit_and_exit: [["summary", "string"], ["verified", "boolean"]],
  };
  if (!fields[tool] || !isRecord(args)) return "✖ Invalid input";
  for (const [k, t] of fields[tool]!) {
    const v = (args as Obj)[k];
    if (kind(v) !== t) issues.push(`✖ Invalid input: expected ${t}, received ${kind(v)}\n  → at ${k}`);
    else if (tool === "submit_and_exit" && k === "summary" && (v as string).length < 10) issues.push(`✖ Too small: expected string to have >=10 characters\n  → at summary`);
  }
  return issues.join("\n") || "✖ Invalid input";
}

// ---------- the output-limit recovery ----------

export const MAX_TOKENS_RECOVERIES = 3;

/** One reply's calls as Cline prepares them: the input it checks, and whether the call fails before it runs (unknown
 * tool, unparseable or Zod-rejected arguments). */
export interface PreparedCall { id: string; tool: string; input: unknown; failsEarly: boolean }

export class ClineRules {
  maxTokensAttempted = false;
  overflowAttempted = false;
  maxTokensCount = 0;

  constructor(readonly schemas: Map<string, Obj>) {}

  /** Cline's input for a call (agent-runtime.ts prepareToolExecution) and whether it fails before running. */
  prepare(c: { call_id?: string; tool: string; args?: Json; malformed?: string }): PreparedCall {
    const schema = this.schemas.get(c.tool);
    let input: unknown = c.args;
    let failsEarly = false;
    if (c.malformed !== undefined) {
      const p = parseMalformed(c.tool, c.malformed);
      input = p.args;
      if (p.error) failsEarly = true;
    }
    if (!schema) return { id: String(c.call_id ?? ""), tool: c.tool, input, failsEarly: true };
    input = normalizeJsonLike(input, schema);
    if (!failsEarly && !coerce(c.tool, input, schema).ok) failsEarly = true;
    return { id: String(c.call_id ?? ""), tool: c.tool, input, failsEarly };
  }
}
