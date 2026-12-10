// omp 19.2.1's tool layer as far as the rebuild needs it. The tools themselves (hashline read/edit/write, the
// in-process bash 5.3, eval, glob, grep, task, wait, todo, web_search) are omp's Rust addon and TypeScript: not ported
// (NOTES.md gap 9). replay feeds the recorded results; live (never run) answers with stubs.
// Ported: the normaliser's cheapest repairs for running a call (packages/ai/src/utils/validation.ts
// validateToolArguments: optional nulls dropped, unknown root keys dropped, scalars coerced to the schema's type) and
// the "Did you mean" suggestion of agent-loop.ts formatToolNotFoundMessage. MIT: Copyright (c) 2025 Mario Zechner;
// Copyright (c) 2025-2026 Can Bölük; Copyright (c) 2026 Stencil Labs, Inc. (notice in NOTES.md).
import { compileSchema } from "#fausth/schema.js";
import type { Json } from "#fausth/values.js";

type Obj = Record<string, any>;

const checks = new Map<string, (v: unknown) => boolean>();
export function fits(tool: string, schema: object, args: unknown): boolean {
  let c = checks.get(tool);
  if (!c) { c = compileSchema(schema); checks.set(tool, c); }
  return c(args);
}

function coerceScalar(value: unknown, type: unknown): unknown {
  const types = Array.isArray(type) ? type : [type];
  if (types.includes("string") && (typeof value === "number" || typeof value === "boolean")) return String(value);
  if ((types.includes("number") || types.includes("integer")) && typeof value === "string" && value.trim() !== "" && Number.isFinite(Number(value))) return Number(value);
  if (types.includes("boolean") && (value === "true" || value === "false")) return value === "true";
  return value;
}

/** Arguments omp's normaliser would run (an approximation: the cheap repairs), or null when they still don't fit. */
export function coerce(tool: string, schema: Obj, args: unknown): Json | null {
  if (!args || typeof args !== "object" || Array.isArray(args)) return null;
  const props = (schema.properties ?? {}) as Obj;
  const required = new Set<string>(schema.required ?? []);
  const out: Obj = {};
  for (const [k, v] of Object.entries(args as Obj)) {
    if (!(k in props)) continue; // an unknown root key of a closed schema is dropped
    if ((v === null || v === "null") && !required.has(k)) continue; // a "no value" placeholder for an optional field
    out[k] = coerceScalar(v, props[k]?.type);
  }
  return fits(tool, schema, out) ? (out as Json) : null;
}

/** omp's validator's words for arguments it rejects, as far as the rebuild knows them (live only; replay takes them
 * from the recording): the header the engine's template adds, then the issues and the arguments. */
export function validationReasons(args: unknown): string {
  return `\nArguments do not match the tool's input schema\n\nReceived arguments:\n${JSON.stringify(args, null, 2)}`;
}

/** formatToolNotFoundMessage: `Tool <name> not found`, with a suggestion when a tool shares the name's last `_`/`__`
 * segment (3+ characters). */
export function toolNotFound(name: string, tools: string[]): string {
  const segments: string[] = [];
  for (const boundary of ["__", "_"]) {
    const idx = name.lastIndexOf(boundary);
    if (idx < 0) continue;
    const seg = name.slice(idx + boundary.length);
    if (seg.length >= 3 && !segments.includes(seg)) segments.push(seg);
  }
  segments.sort((a, b) => b.length - a.length);
  const matches: string[] = [];
  for (const seg of segments) for (const c of tools) {
    if (c === name || matches.includes(c)) continue;
    if (c === seg || c.endsWith(`_${seg}`)) matches.push(c);
  }
  if (matches.length === 0) return `Tool ${name} not found`;
  if (matches.length === 1) return `Tool ${name} not found. Did you mean ${matches[0]}?`;
  return `Tool ${name} not found. Closest available: ${matches.slice(0, 3).join(", ")}`;
}

/** Live stubs (never run against a model): every call gets a fixed text. */
export function runTool(tool: string): { ok: true; result: string } {
  return { ok: true, result: `omp's ${tool} tool is not ported to the rebuild (stub).` };
}
