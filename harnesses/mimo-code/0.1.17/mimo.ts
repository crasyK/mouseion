// MiMo Code 0.1.17's host bindings for the hooks of harness.yaml and writer.yaml, and the texts MiMo builds outside
// the engine. MIT, (c) 2026 MiMo Code, Xiaomi Corporation, (c) 2025 opencode.
// - mimo_message (user_prompt): cli/cmd/run.ts's quoting of the task + "\n" (stdin), then the two reminders;
// - make_title's user text (session/prompt.ts titleInputText, normalizeTitleInput, titlePromptText);
// - mimo_calls (post_response) and mimo_invalid_args (pre_check): experimental_repairToolCall (session/llm.ts) with
//   util/tool-compat.ts's repair, the hidden `invalid` tool, the crash on a non-object input;
// - mimo_zod (pre_check): zod's strip of undeclared members and read's z.coerce.number();
// - mimo_loop (pre_request): the repeated-step nudge (stepSignature, buildLoopStreakReminderText);
// - mimo_checkpoint (pre_request): session/prune.ts's thresholds and session/checkpoint.ts's computeBoundary.
import type { Harness } from "#fausth/harness.js";
import type { Json } from "#fausth/values.js";
import { userParts } from "./wire.js";

type Obj = { [k: string]: Json };
const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);
export const allow = { ok: true, result: { decision: "allow" } };

// ---------- the message ----------

/** cli/cmd/run.ts: an argv word with a space as `"…"` (only `"` escaped), then "\n" + stdin (empty: </dev/null). */
export function quoteTask(task: string): string {
  return `${task.includes(" ") ? `"${task.replace(/"/g, '\\"')}"` : task}\n`;
}

/** user_prompt: the quoted task, then the hook's reminders (filled when it fired), as one text the wire splits. */
export function message(input: Json): unknown {
  const i = input as { message: string; with: { session_env: string; memory_paths: string } };
  return { ok: true, result: { decision: "replace", text: quoteTask(i.message) + i.with.session_env + i.with.memory_paths } };
}

/** stripLeadingSlashCommands (session/prompt.ts). */
function stripLeadingSlashCommands(text: string): string {
  const lines = String(text || "").replace(/\r\n?/g, "\n").split("\n");
  let i = 0;
  while (i < lines.length) {
    const line = (lines[i] ?? "").trim();
    if (!line) { i++; continue; }
    const rest = line.replace(/^(?:\/[A-Za-z0-9][A-Za-z0-9:_-]*(?:[ \t]+|$))+/, "").trim();
    if (rest === line) break;
    if (!rest) { i++; continue; }
    lines[i] = rest;
    break;
  }
  return lines.slice(i).join("\n").trim();
}

/** The title agent's user text for an admitted message, or null when MiMo makes no request (no letter in it). */
export function titleText(admitted: string, head: string): string | null {
  const own = userParts(admitted)[0]!.replace(/\r\n?/g, "\n").trim();
  const text = stripLeadingSlashCommands(own);
  if (!/\p{L}/u.test(text)) return null;
  return `${head}${text}\n</conversation>`;
}

// ---------- calls: the `invalid` rewrite, the repair, zod ----------

interface ReplyCall { call_id: string; tool: string; args: Json; raw?: string; malformed?: string }

/** util/tool-compat.ts repairUnicodeEscapes: `\u` escapes whose four hex digits were split by whitespace. */
function repairUnicodeEscapes(input: string): string {
  if (!input.includes("\\u")) return input;
  let out = "";
  let i = 0;
  while (i < input.length) {
    const ch = input[i]!;
    if (ch !== "\\") { out += ch; i++; continue; }
    const next = input[i + 1];
    if (next === "\\") { out += "\\\\"; i += 2; continue; }
    if (next !== "u") { out += ch; i++; continue; }
    let j = i + 2;
    const hex: string[] = [];
    while (j < input.length && hex.length < 4) {
      const c = input[j]!;
      if (/[0-9a-fA-F]/.test(c)) { hex.push(c); j++; continue; }
      if (/\s/.test(c)) { j++; continue; }
      break;
    }
    if (hex.length === 4) { out += "\\u" + hex.join(""); i = j; continue; }
    out += ch;
    i++;
  }
  return out;
}

const canon = (name: string) => name.replace(/[-_\s]+/g, "").toLowerCase();

/** util/tool-compat.ts normalizeInput: keys mapped to the schema's names (exact names win), recursively. */
function normalizeInput(input: Json, schema: Obj): Json {
  if (!isObj(input)) return input;
  const props = isObj(schema.properties) ? schema.properties : {};
  const keys = Object.keys(props);
  const branches = (["allOf", "anyOf", "oneOf"] as const).flatMap((k) => (Array.isArray(schema[k]) ? (schema[k] as Json[]).filter(isObj) : []));
  if (keys.length === 0 && branches.length === 0) return input;
  const byCanon = new Map(keys.map((k) => [canon(k), k]));
  const child = (k: string) => (isObj(props[k]) ? (props[k] as Obj) : undefined);
  const value = (v: Json, s: Obj | undefined): Json => {
    if (!s) return v;
    if (Array.isArray(v)) return isObj(s.items) ? v.map((e) => value(e, s.items as Obj)) : v;
    return isObj(v) ? normalizeInput(v, s) : v;
  };
  const out: Obj = {};
  const exact = new Set<string>();
  for (const [k, v] of Object.entries(input)) if (keys.includes(k)) { out[k] = value(v, child(k)); exact.add(k); }
  for (const [k, v] of Object.entries(input)) {
    if (keys.includes(k)) continue;
    const r = byCanon.get(canon(k));
    if (r) { if (exact.has(r) || r in out) continue; out[r] = value(v, child(r)); continue; }
    out[k] = v;
  }
  let result: Json = out;
  for (const b of branches) { const n = normalizeInput(result, b); if (isObj(n)) result = n; }
  return result;
}

/** The arguments MiMo runs a call whose text didn't parse with (repairToolCall), or undefined when it can't. */
export function repaired(harness: Harness, tool: string, text: string): Json | undefined {
  const fixed = repairUnicodeEscapes(text);
  if (fixed === text) return undefined;
  let v: Json;
  try { v = JSON.parse(fixed) as Json; } catch { return undefined; }
  const schema = harness.tools?.[tool]?.input;
  return isObj(schema) ? normalizeInput(v, schema) : v;
}

/** The tools MiMo offers (activeTools: its registry without `invalid`, which the file marks `offered: false`). */
const offered = (harness: Harness) => Object.entries(harness.tools ?? {}).filter(([, t]) => (t as { offered?: unknown }).offered !== false).map(([n]) => n);

/** The AI SDK's NoSuchToolError message. */
export function unavailable(harness: Harness, tool: string): string {
  return `Model tried to call unavailable tool '${tool}'. Available tools: ${offered(harness).join(", ")}.`;
}

/** The AI SDK's InvalidToolInputError message for an argument text that isn't JSON. MiMo's runtime is Bun
 * (JavaScriptCore), whose JSON.parse words its errors otherwise than V8: a replay takes the recorded text. */
export function parseFailure(tool: string, text: string): string {
  let msg = "";
  try { JSON.parse(text); } catch (e) { msg = e instanceof Error ? e.message : String(e); }
  return `Invalid input for tool ${tool}: JSON parsing failed: Text: ${text}.\nError message: ${msg}`;
}

/** The calls' state between post_response and their pre_check hooks: each `invalid` call's {tool, error}, in order. */
export class CallState {
  queue: Obj[] = [];
  constructor(readonly harness: Harness, readonly errorFor: (call: ReplyCall, computed: string) => string) {}

  /** post_response: the reply's calls as MiMo runs them. */
  calls(input: Json): unknown {
    const calls = ((input as { reply: { tool_calls?: ReplyCall[] } }).reply.tool_calls) ?? [];
    const names = offered(this.harness);
    this.queue = [];
    let changed = false;
    const out = calls.map((c) => {
      let error: string | undefined;
      if (!names.includes(c.tool)) error = unavailable(this.harness, c.tool);
      else if (typeof c.malformed === "string") {
        if (repaired(this.harness, c.tool, c.malformed) === undefined) error = this.errorFor(c, parseFailure(c.tool, c.malformed));
      }
      if (error === undefined) return { call_id: c.call_id, tool: c.tool };
      changed = true;
      this.queue.push({ tool: c.tool, error });
      return { call_id: c.call_id, tool: "invalid" };
    });
    // An input that parsed but isn't an object fails MiMo's part schema: the session ends (UnknownError).
    const bad = calls.find((c, i) => out[i]!.tool !== "invalid" && c.malformed === undefined && !isObj(c.args)
      && !(typeof c.raw === "string" && c.raw.trim() === ""));
    if (bad) return { ok: true, result: { decision: "end", text: `the input of ${bad.tool} isn't an object: MiMo's session ends (UnknownError)` } };
    return changed ? { ok: true, result: { decision: "modify", calls: out } } : allow;
  }

  /** pre_check on `invalid`: the arguments MiMo stores, {tool, error}, shown as such. */
  invalidArgs(): unknown {
    const args = this.queue.shift();
    if (!args) return allow;
    return { ok: true, result: { decision: "modify", args, shown: "modified", args_text: JSON.stringify(args) } };
  }

  /** pre_check: a repaired text runs and is shown repaired; otherwise zod's strip (members the schema doesn't
   * declare) and read's coercion (offset, limit) for the check only (the history keeps the model's text). */
  zod(input: Json): unknown {
    const call = (input as { call: { tool: string; args: Json; malformed?: string } }).call;
    const schema = this.harness.tools?.[call.tool]?.input as Obj | undefined;
    if (typeof call.malformed === "string") {
      const r = repaired(this.harness, call.tool, call.malformed);
      if (r !== undefined) return { ok: true, result: { decision: "modify", args: r, shown: "modified", args_text: JSON.stringify(r) } };
      return allow;
    }
    if (!isObj(call.args) || !schema) return allow;
    const props = isObj(schema.properties) ? schema.properties : {};
    const args: Obj = {};
    let changed = false;
    for (const [k, v] of Object.entries(call.args)) {
      if (!(k in props)) { changed = true; continue; }
      if (call.tool === "read" && (k === "offset" || k === "limit") && typeof v === "string" && Number.isFinite(Number(v))) {
        args[k] = Number(v);
        changed = true;
        continue;
      }
      args[k] = v;
    }
    return changed ? { ok: true, result: { decision: "modify", args, shown: "model" } } : allow;
  }
}

// ---------- the repeated-step nudge ----------

interface CtxMessage { role: string; text?: string }

/** pre_request, once its `when` held (three finished steps with the same calls, the first time): the reminder joins the
 * last user message. */
export function loopStreak(input: Json): unknown {
  // the streak (three finished steps with the same calls) and "once" are the hook's `when` (Fausth 0.7.4 §5.5)
  const i = input as unknown as { context: CtxMessage[]; with: { reminder: string } };
  const ctx = i.context;
  const u = ctx.map((m) => m.role).lastIndexOf("user");
  if (u < 0 || (ctx[u]!.text ?? "").includes(i.with.reminder)) return allow;
  const messages = ctx.map((m, k) => (k === u ? { role: "user", text: (m.text ?? "") + i.with.reminder } : { keep: k }));
  return { ok: true, result: { decision: "replace_context", messages } };
}

// ---------- the checkpoint writer ----------

/** session/overflow.ts contextWindow: the usable window, ⌊0.9 × effective⌋, where effective is the configured
 * budget (`compaction.max_context`, MIMOCODE_COMPACTION_MAX_CONTEXT) when it lies above the reserves (33,000 buffer +
 * 20,000 output headroom for a model without an input cap) and below the provider cap, else the cap (1,000,000). */
export function usableWindow(maxContext?: number, hard = 1_000_000, reserved = 33_000 + 20_000): number {
  const effective = maxContext !== undefined && maxContext > reserved && maxContext < hard ? maxContext : hard;
  return Math.floor(effective * 0.9);
}

/** session/prune.ts defaultThresholdsFor + resolveThresholds over the usable window: none below 25,000, 20 % steps
 * up to 200,000, 10 % up to 500,000, else 5 %; values above window − 13,000 are clamped to it (the first) or dropped. */
export function thresholds(usable = 900_000): number[] {
  if (usable < 25_000) return [];
  const step = usable <= 200_000 ? 20 : usable <= 500_000 ? 10 : 5;
  const max = usable - 13_000;
  const raw = Array.from({ length: 100 / step - (step === 5 ? 2 : 1) }, (_, i) => Math.floor((usable * (i + 1) * step) / 100));
  const out: number[] = [];
  let capped = false;
  for (const v of raw) {
    if (v <= max) out.push(v);
    else if (!capped) { out.push(max); capped = true; }
  }
  return [...new Set(out)].sort((a, b) => a - b);
}

interface WireMessage { role: string; content?: unknown; reasoning_content?: string; tool_calls?: unknown[]; tool_call_id?: string }

/** session/checkpoint.ts computeBoundary over MiMo's messages (a user message; an assistant step with its tool
 * results), as wire messages: how many of `msgs` the writer inherits. The token estimate is MiMo's (length / 4 of
 * each part's JSON), here of the parts' wire text, so it can differ near the 10k/20k edges (NOTES.md gap 10). */
export function boundary(msgs: WireMessage[]): number {
  type Step = { start: number; end: number; tokens: number; text: boolean; assistant: boolean };
  const steps: Step[] = [];
  for (let i = 0; i < msgs.length; i++) {
    const m = msgs[i]!;
    const est = (s: string) => Math.max(0, Math.round(s.length / 4));
    if (m.role === "user") {
      const parts = Array.isArray(m.content) ? m.content : [m.content];
      steps.push({ start: i, end: i + 1, tokens: parts.reduce<number>((n, p) => n + est(JSON.stringify(p)), 0), text: true, assistant: false });
    } else if (m.role === "assistant") {
      let j = i + 1;
      let tokens = est(JSON.stringify(m.content ?? "")) + (m.reasoning_content ? est(JSON.stringify(m.reasoning_content)) : 0);
      for (const c of m.tool_calls ?? []) tokens += est(JSON.stringify(c));
      while (j < msgs.length && msgs[j]!.role === "tool") { tokens += est(JSON.stringify(msgs[j]!.content)); j++; }
      steps.push({ start: i, end: j, tokens, text: Boolean(m.content) || Boolean(m.reasoning_content), assistant: true });
      i = j - 1;
    }
  }
  const last = steps.map((s) => s.assistant).lastIndexOf(true);
  const pick = (k: number) => steps[k]!.end;
  if (last <= 0) return pick(last >= 0 ? last : 0);
  let start = last - 1;
  let sum = 0;
  let texts = 0;
  for (let k = start; k < steps.length; k++) { sum += steps[k]!.tokens; if (steps[k]!.text) texts++; }
  if (sum >= 20_000) return pick(start);
  while (start > 0 && sum < 20_000 && (sum < 10_000 || texts < 5)) {
    start--;
    sum += steps[start]!.tokens;
    if (steps[start]!.text) texts++;
  }
  return pick(start);
}

/** fireCheckpoints' bookkeeping: which thresholds have fired, whether a writer runs, a pending one. */
export class Checkpoints {
  crossed = new Set<number>();
  pending = false;
  constructor(readonly running: () => boolean) {}

  /** `usable`: the window the hook's `with.usable` names (a host value, `--max-context`). */

  /** How many writers to start now (0 or 1) for the last reply's reported total; queues the rest. */
  fire(total: number, usable?: number): boolean {
    if (this.running()) return false;
    if (this.pending) { this.pending = false; return true; }
    let start = false;
    for (const t of thresholds(usable)) {
      if (total < t) break;
      if (this.crossed.has(t)) continue;
      if (!start) start = true;
      else this.pending = true;
      this.crossed.add(t);
    }
    return start;
  }
}
