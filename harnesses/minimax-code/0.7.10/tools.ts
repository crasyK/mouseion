// The MiniMax Code 0.7.10 rebuild's tools and step rules (host side).
// - The tools are stubs: replay feeds mcode's recorded results; live answers with an error (or, with --no-tools, a
//   fixed text). mcode's own tools (read with line numbers, bash with background promotion after 60 s and its rm shim,
//   edit, write, grep/glob over ripgrep, todowrite, task_*, skill, web_fetch, goals, tool_search, mcp_invoke) are not
//   ported (NOTES.md gap 10).
// - `reasons`: mcode's validator's words for arguments that fail a tool's schema, as far as the scenarios show them
//   (`  - <member>: must be <type>`, `  - <first missing>: must have required properties <all missing>`), for live
//   runs; replay takes them from the recording.
// - The runaway guard's exact-repeat rule and the todo cadence, computed from the view (ported from mcode's bundled
//   agent-modules/runaway-guard and local-runtime-v2 todo cadence; replay checks them against mcode's messages).
// MIT License: MiniMax Code (c) 2026 MiniMax Code.
import type { Json } from "#fausth/values.js";

type Obj = Record<string, any>;

export interface ViewCall { step: number; tool: string; args: Json; ok: boolean; result?: Json; error?: Json }

// ---------- reasons (live) ----------

const typeName = (v: unknown) => (v === null ? "null" : Array.isArray(v) ? "array" : typeof v);
function fits(type: string, v: unknown): boolean {
  switch (type) {
    case "string": return typeof v === "string";
    case "number": return typeof v === "number";
    case "integer": return typeof v === "number" && Number.isInteger(v);
    case "boolean": return typeof v === "boolean";
    case "array": return Array.isArray(v);
    case "object": return typeName(v) === "object";
    case "null": return v === null;
    default: return true;
  }
}

function check(schema: Obj, value: unknown, path: string, out: string[]): void {
  if (typeof schema.type === "string" && !fits(schema.type, value)) {
    out.push(`  - ${path || "root"}: must be ${schema.type}`);
    return;
  }
  if (typeName(value) === "object") {
    const missing = (schema.required ?? []).filter((k: string) => !(k in (value as Obj)));
    if (missing.length > 0) out.push(`  - ${path ? `${path}.` : ""}${missing[0]}: must have required properties ${missing.join(", ")}`);
    for (const [k, sub] of Object.entries((schema.properties ?? {}) as Obj)) {
      if (k in (value as Obj)) check(sub, (value as Obj)[k], path ? `${path}.${k}` : k, out);
    }
  } else if (Array.isArray(value) && schema.items) {
    value.forEach((v, i) => check(schema.items, v, path ? `${path}.${i}` : String(i), out));
  }
}

/** mcode's validator's reasons for arguments that fail the schema (live only), or null when they fit. */
export function reasonsFor(schema: Obj, args: unknown): string | null {
  const out: string[] = [];
  check(schema, args, "", out);
  return out.length > 0 ? out.join("\n") : null;
}

// ---------- the runaway guard: exact repeats (live; replay checks it against the recording) ----------

function sortKeys(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(sortKeys);
  if (v && typeof v === "object") return Object.fromEntries(Object.keys(v).sort().map((k) => [k, sortKeys((v as Obj)[k])]));
  return v;
}
const actionKey = (c: ViewCall) => `${c.tool}\u0000${JSON.stringify(sortKeys(c.args))}`;

/** The step (≥ 1) after whose results the guard's exact-repeat reminder goes out, or null: the same tool call with
 * the same arguments in `threshold` consecutive steps (several in one step count each), once per turn. */
export function guardStep(view: ViewCall[], lastStep: number, threshold = 3): number | null {
  let streaks = new Map<string, number>();
  for (let s = 1; s <= lastStep; s++) {
    const keys = view.filter((v) => v.step === s).map(actionKey);
    const next = new Map<string, number>();
    let hit = false;
    for (const k of keys) {
      const prior = next.get(k) ?? streaks.get(k) ?? 0;
      next.set(k, prior + 1);
      if (prior < threshold && prior + 1 >= threshold) hit = true;
    }
    streaks = next;
    if (hit) return s;
  }
  return null;
}

export function guardText(template: string, threshold = 3): string {
  return template.replace("{n}", String(threshold));
}

// ---------- the todo cadence (replay checks it against the recording; the rule is `todoReminderOf` below) ----------

export const TODO_INTERVAL = 10;
// ---------- the todo state in a compaction summary ----------

/** mcode's cap on the cadence counters it carries (`IM`). */
export const TODO_CAP = 15;
export interface TodoState { todos?: { content: string; status: string; priority: string }[]; sinceWrite: number; sinceReminder: number; userSinceWrite: number }
export const NO_TODOS: TodoState = { sinceWrite: TODO_CAP, sinceReminder: TODO_CAP, userSinceWrite: 0 };

/** mcode's `WBe`: the todo list and its cadence after the history a compaction replaces, carried on from the state the
 * previous summary held. Each assistant message counts one iteration (capped at 15), a successful todowrite sets the
 * list (when every item has content, status and priority) and zeroes the write counters, a todo reminder zeroes the
 * reminder counter, and a typed user query (`query`) counts one user message. */
export function todoState(context: Obj[], prev: TodoState, query: (m: Obj) => boolean, failed: (callId: string) => boolean): TodoState {
  let st = { ...prev };
  const calls = new Map<string, Obj>();
  for (const m of context) {
    if (m.role === "user" && query(m)) st.userSinceWrite++;
    if (m.role === "assistant") {
      st.sinceWrite = Math.min(TODO_CAP, st.sinceWrite + 1);
      st.sinceReminder = Math.min(TODO_CAP, st.sinceReminder + 1);
      for (const c of (m.tool_calls ?? []) as Obj[]) calls.set(String(c.call_id), c);
    }
    if (m.role === "tool") {
      const c = calls.get(String(m.call_id));
      if (c && String(c.tool).toLowerCase() === "todowrite" && !failed(String(m.call_id))) {
        const list = (c.args as Obj | undefined)?.todos;
        const trim = (v: unknown) => (typeof v === "string" && v.trim() ? v.trim() : undefined);
        const todos = Array.isArray(list) ? list.flatMap((t: Obj) => {
          const [content, status, priority] = [trim(t?.content), trim(t?.status), trim(t?.priority)];
          return content && status && priority ? [{ content, status, priority }] : [];
        }) : undefined;
        if (todos && todos.length === list.length) st = { ...st, todos, sinceWrite: 0, userSinceWrite: 0 };
      }
    }
    if (m.role === "user" && String(m.text ?? "").startsWith("<system-reminder>\n<todo-reminder>")) st.sinceReminder = 0;
  }
  return st;
}

/** The todo reminder for the cadence after the conversation so far (`todoState`), or null: open items, and
 * `TODO_INTERVAL` assistant iterations both since the last successful todowrite and since the last reminder. */
export function todoReminderOf(st: TodoState, template: string): string | null {
  const todos = st.todos ?? [];
  const active = todos.filter((t) => t.status === "pending" || t.status === "in_progress").length;
  if (active === 0 || st.sinceWrite < TODO_INTERVAL || st.sinceReminder < TODO_INTERVAL) return null;
  const items = todos.map((t, i) => JSON.stringify({ id: String(i + 1), status: t.status, subject: t.content })).join("\n");
  return template
    .replace("{active}", String(active)).replace("{total}", String(todos.length))
    .replace("{completed}", String(todos.filter((t) => t.status === "completed").length))
    .replace("{cancelled}", String(todos.filter((t) => t.status === "cancelled").length))
    .replace("{items}", items);
}

/** The appendix sections mcode writes for a todo list (`OLc`), or "" without one. */
export function todoSections(st: TodoState): string {
  if (!st.todos) return "";
  const items = st.todos.length === 0 ? "_None_"
    : st.todos.map((t) => `### Todo\n- Content: ${JSON.stringify(t.content)}\n- Status: ${JSON.stringify(t.status)}\n- Priority: ${JSON.stringify(t.priority)}`).join("\n\n");
  return `\n\n## Todo state\n${items}\n\n## Todo cadence\n- Assistant iterations since Todo write: ${st.sinceWrite}\n- Assistant iterations since reminder: ${st.sinceReminder}\n- User messages since Todo write: ${st.userSinceWrite}`;
}

// ---------- live tools ----------

/** Live mode's tools: not ported (the rebuild's runner is for replay; NOTES.md gap 10). */
export function runTool(name: string, _args: Json): { ok: boolean; result?: string; error?: string } {
  return { ok: false, error: `the rebuild doesn't run mcode's tools (${name}); use --no-tools` };
}
