// Kilo CLI 7.8.32's host bindings for harness.yaml's hooks, and the texts Kilo builds outside the engine:
// - kilo_tool_names (post_response): experimental_repairToolCall's lower-casing (session/llm.ts);
// - kilo_input (pre_check): the AI SDK's input for a text that isn't a JSON object, sent back as {"value": …};
// - the title's user text (kilocode/session/title.ts build, shouldGenerate) and each tool's title (tool/*.ts);
// - Kilo's failure texts for live runs (schema issues, JSON parse failures) and which results are failures.
// MIT, (c) 2026 Kilo Code, (c) 2025 opencode.
import { relative, resolve } from "node:path";
import type { Harness } from "#fausth/harness.js";
import { canonical, type Json } from "#fausth/values.js";

type Obj = { [k: string]: Json };
const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
import { ALLOW as allow } from "#lib/harness.js";

/** post_response: a call whose name isn't a tool's but is one trimmed and lower-cased runs under that name. */
export function toolNames(harness: Harness, input: Json): unknown {
  const calls = ((input as { reply: { tool_calls: { call_id: string; tool: string }[] } }).reply.tool_calls) ?? [];
  const tools = harness.tools ?? {};
  let changed = false;
  const out = calls.map((c) => {
    const lower = c.tool.trim().toLowerCase();
    if (lower !== c.tool && !(c.tool in tools) && lower in tools) {
      changed = true;
      return { call_id: c.call_id, tool: lower };
    }
    return { call_id: c.call_id, tool: c.tool };
  });
  return changed ? { ok: true, result: { decision: "modify", calls: out } } : allow;
}

/** The call the `input` hook just made {"value": …} (its arguments, canonical), for the `input-check` hook after it. */
export interface Repaired { args: string | null }

/** pre_check: text that isn't JSON, or JSON that isn't an object, is sent back as {"value": …}. */
export function inputRepair(input: Json, repaired: Repaired = { args: null }): unknown {
  const call = (input as { call: { args: Json; malformed?: string } }).call;
  const value = typeof call.malformed === "string" ? call.malformed : isObj(call.args) ? undefined : call.args;
  repaired.args = value === undefined ? null : canonical({ value } as Json);
  return value === undefined ? allow : { ok: true, result: { decision: "modify", args: { value }, shown: "modified" } };
}

/** pre_check `input-check`: the call the `input` hook made {"value": …} fails with Kilo's text for it (`reject`,
 * Fausth 0.7.3), whatever the tool's schema says; `text` gives that text (replay: the recording's; live: Kilo's
 * formatter). The hook sees the modified arguments: the host remembers which call it repaired. */
export function inputCheck(input: Json, repaired: Repaired, text: (tool: string, args: Json) => string | null): unknown {
  const call = (input as { call: { tool: string; args: Json } }).call;
  if (repaired.args === null || repaired.args !== canonical(call.args)) return allow;
  repaired.args = null;
  const t = text(call.tool, call.args);
  return t === null ? allow : { ok: true, result: { decision: "reject", text: t } };
}

// ---------- the title ----------

/** A tool's title as Kilo stores it (state.title), from its arguments; "" where it depends on the run (webfetch's
 * content type, background processes) or for a tool this rebuild doesn't know. */
export function toolTitle(tool: string, args: Json, cwd: string, worktree: string): string {
  const a = isObj(args) ? args : {};
  const str = (k: string) => (typeof a[k] === "string" ? (a[k] as string) : undefined);
  const rel = (p: string | undefined) => relative(worktree, resolve(cwd, p ?? "."));
  switch (tool) {
    case "bash": return str("description") ?? "";
    case "read": case "write": case "edit": return rel(str("filePath"));
    case "glob": return rel(str("path"));
    case "grep": return str("pattern") ?? "";
    case "task": return str("description") ?? "";
    case "skill": return `Loaded skill: ${str("name") ?? ""}`;
    case "todowrite": return `${Array.isArray(a.todos) ? a.todos.filter((t) => !isObj(t) || t.status !== "completed").length : 0} todos`;
    default: return "";
  }
}

interface ViewEntry { tool: string; args: Json; ok: boolean; result?: Json; error?: Json }
interface CtxMessage { role: string; text?: string; tool_calls?: { call_id: string; tool: string; args: Json }[]; call_id?: string }

/** The title's user text for a stop hook's input, or null when Kilo wouldn't name the session yet
 * (KiloSessionTitle.shouldGenerate: one user message, no successful tool call this turn, a task under 200 chars). */
export function titleText(input: Json, task: string, cwd: string, worktree: string): string | null {
  const i = input as unknown as { with: { head: string; work: string }; view: ViewEntry[]; context: CtxMessage[] };
  const ctx = i.context;
  const lastUser = ctx.map((m) => m.role).lastIndexOf("user");
  const users = ctx.filter((m) => m.role === "user").length;
  // the turn's successful calls in Kilo's part order (the calls' order in their messages), up to two
  const unused = [...i.view];
  const done: { tool: string; args: Json; output: string }[] = [];
  for (const m of ctx.slice(lastUser + 1)) {
    for (const c of m.role === "assistant" ? m.tool_calls ?? [] : []) {
      const k = unused.findIndex((v) => v.tool === c.tool && canonical(v.args) === canonical(c.args));
      if (k < 0) continue;
      const v = unused.splice(k, 1)[0]!;
      if (v.ok) done.push({ tool: c.tool, args: c.args, output: typeof v.result === "string" ? v.result : canonical(v.result ?? null) });
    }
  }
  const text = task.trim();
  if (users < 2 && done.length === 0 && text.length < 200) return null;
  const body = [i.with.head, `1. ${text.slice(0, 1000)}`];
  if (done.length > 0) {
    body.push("", i.with.work);
    for (const d of done.slice(0, 2)) {
      const output = d.output.slice(0, 500).trim();
      body.push(`- ${d.tool}: ${toolTitle(d.tool, d.args, cwd, worktree)}${output ? `\n${output}` : ""}`);
    }
  }
  return body.join("\n");
}

/** The title Kilo keeps from a reply: the first non-empty line after <think> blocks, cut to 100 characters. */
export function cleanTitle(text: string): string {
  const line = text.replace(/<think>[\s\S]*?<\/think>\s*/g, "").split("\n").map((l) => l.trim()).find((l) => l.length > 0) ?? "";
  return line.length > 100 ? `${line.slice(0, 97)}...` : line;
}

// ---------- failure texts ----------

/** Whether a tool message is one of Kilo's failure texts (a part in state `error`): the title counts only successful
 * calls. From the wording of the engine-side failures and the tools' own errors (tool/*.ts); a failure worded
 * otherwise counts as success here (NOTES.md gap 7). */
export function isKiloError(text: string): boolean {
  return [
    /^Invalid input for tool /, /^The \S+ tool was called with invalid arguments: /, /^Model tried to call unavailable tool /,
    /^File not found: /, /^File .* not found$/, /^Cannot read binary file: /, /^Offset \d+ is out of range /,
    /^Directory attachments cannot be expanded: /, /^Path is a directory, not a file: /, /^No changes to apply: /,
    /^Found multiple matches for oldString/, /^Could not find oldString/, /^oldString not found/, /^filePath is required$/,
    /^pattern is required$/, /^glob path must be a directory: /, /^ripgrep execution failed/, /^URL must start with /,
    /^Request timed out$/, /^Response too large/, /^Unsupported image format: /, /^Invalid timeout value: /,
    /^Unknown agent type: /, /^The user rejected permission/, /^Failed to parse command$/, /^\[Tool execution was interrupted\]$/,
  ].some((re) => re.test(text));
}

const TYPE: Record<string, string> = { string: "string", number: "number", integer: "number", boolean: "boolean", object: "object", array: "array" };

/** Live only: Kilo's text for arguments its schema rejects (tool/tool.ts with Effect Schema's formatter), for the
 * common issues (a missing member, a member of the wrong type, a value that isn't an object); and the AI SDK's text
 * for an argument text that isn't JSON (with V8's JSON.parse message where Kilo shows JavaScriptCore's, gap 5). */
export function liveReasons(harness: Harness, tool: string, args: Json): string | null {
  const schema = harness.tools?.[tool]?.input as Obj | undefined;
  if (!schema) return null;
  const props = (isObj(schema.properties) ? schema.properties : {}) as Obj;
  const tail = "\nPlease rewrite the input so it satisfies the expected schema.";
  const head = `The ${tool} tool was called with invalid arguments: `;
  if (isObj(args) && Object.keys(args).length === 1 && "value" in args && !("value" in props)) {
    const v = args.value;
    if (typeof v === "string") {
      try {
        JSON.parse(v);
      } catch (e) {
        return `Invalid input for tool ${tool}: JSON parsing failed: Text: ${v}.\nError message: ${e instanceof Error ? e.message : String(e)}`;
      }
    }
    return `${head}input: Expected object, got ${JSON.stringify(v)}.${tail}`;
  }
  if (!isObj(args)) return `${head}input: Expected object, got ${JSON.stringify(args)}.${tail}`;
  const required = Array.isArray(schema.required) ? (schema.required as string[]) : [];
  for (const name of required) if (!(name in args)) return `${head}[${JSON.stringify(name)}]: is missing and is required.${tail}`;
  for (const [name, p] of Object.entries(props)) {
    if (!(name in args) || !isObj(p) || typeof p.type !== "string") continue;
    const v = args[name];
    const t = p.type;
    const okType = t === "string" ? typeof v === "string" : t === "number" || t === "integer" ? typeof v === "number"
      : t === "boolean" ? typeof v === "boolean" : t === "array" ? Array.isArray(v) : t === "object" ? isObj(v) : true;
    if (!okType) return `${head}[${JSON.stringify(name)}]: Expected ${TYPE[t] ?? t}${required.includes(name) ? "" : " | undefined"}, got ${JSON.stringify(v)}.${tail}`;
  }
  return null;
}
