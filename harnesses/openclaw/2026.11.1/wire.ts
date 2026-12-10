// OpenClaw 2026.11.1's Chat Completions wire, as a host adapter for Fausth's neutral request (spec §9).
// Ports packages/ai/src/transports/openai-completions-stream.ts (processCompletionsStream: text, thinking and tool-call
// blocks, the queue of text after a call), providers/openai-completions-tool-calls.ts (finalizeOpenAICompletionsToolCalls:
// which calls survive), providers/openai-stop-reason.ts, openai-completions-params.ts (the body's keys),
// openai-completions-messages.ts (convertMessages: text blocks joined by "\n", `null` content, `(no output)`, the
// runtime-context message) and src/agents/tool-call-id.ts (sanitizeToolCallIdsForCloudCodeAssist, mode `strict`, the
// `openai` duplicate style: what the openai provider plugin's replay policy asks for on every request).
// MIT License, Copyright (c) 2026 OpenClaw Foundation.
//
// What the wire does that the engine doesn't (NOTES.md gaps):
// - body keys in OpenClaw's order: model, messages, stream, tools, tool_choice, max_completion_tokens,
//   reasoning_effort; a text-only request (the settled-turn finalization) has neither tools nor tool_choice (gap 9);
// - user messages split at openclaw-* hook wrappers into messages of their own, unwrapped (gap 3);
// - an assistant message's content: its non-blank text blocks joined by "\n" (blocks split where reasoning or a call
//   intervened), `null` without text; reasoning never goes back (the thinking block has no signature) (gap 9);
// - every call id rewritten to OpenClaw's `strict` form (letters and digits, at most 40, unique) in every request:
//   KIT's `chatcmpl-tool-<hex>` goes back as `chatcmpltool<hex>` (gap 5).
import { createHash } from "node:crypto";
import type { Request } from "#fausth/render.js";
import { argsText } from "#fausth/render.js";

type Obj = Record<string, unknown>;

// ---------- the stream ----------

export type Block = { type: "text"; text: string } | { type: "thinking"; text: string }
  | { type: "toolCall"; id: string; name: string; raw: string };

/** One reply as OpenClaw's stream processor and tool-call finalizer leave it. */
export interface Answer {
  blocks: Block[];
  /** stop | length | toolUse | error (mapOpenAIStopReason, then finalizeOpenAICompletionsToolCalls). */
  stop: string;
  finishReason: string | null;
  usage: Obj | null;
  /** Why the reply failed (stopReason error): a malformed call, an HTTP error, a broken stream. */
  error?: string;
  /** The HTTP status when the request itself failed. */
  status?: number;
}

/** SSE data payloads as the OpenAI SDK's decoder yields them. */
export function sseData(body: string): string[] {
  const out: string[] = [];
  let data: string[] = [];
  const flush = () => {
    if (data.length > 0) out.push(data.join("\n"));
    data = [];
  };
  for (const line of body.replaceAll("\r\n", "\n").replaceAll("\r", "\n").split("\n")) {
    if (line === "") {
      flush();
      continue;
    }
    if (line.startsWith(":")) continue;
    const colon = line.indexOf(":");
    const field = colon < 0 ? line : line.slice(0, colon);
    let value = colon < 0 ? "" : line.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "data") data.push(value);
  }
  flush();
  return out;
}

function mapStop(reason: string): { stop: string; error?: string } {
  switch (reason) {
    case "stop": case "end": return { stop: "stop" };
    case "length": return { stop: "length" };
    case "function_call": case "tool_calls": case "tool_call": return { stop: "toolUse" };
    default: return { stop: "error", error: `Provider finish_reason: ${reason}` };
  }
}

const REASONING_FIELDS = ["reasoning_content", "reasoning", "reasoning_text"] as const;

/** processCompletionsStream (managed mode, reasoning emitted: `--thinking high` on a `reasoning: true` model), then
 * finalizeOpenAICompletionsToolCalls. Text after a call's first delta waits in a queue and becomes a block of its
 * own when the next call starts or the stream ends; a reasoning delta closes the open text block. */
export function parseStream(body: string, status = 200): Answer {
  const out: Answer = { blocks: [], stop: "stop", finishReason: null, usage: null };
  if (status !== 200) {
    out.stop = "error";
    out.status = status;
    out.error = `HTTP ${status}`;
    return out;
  }
  const box: { current: Block | null } = { current: null }; // not narrowed across the closures below
  let queue: { type: "text" | "thinking"; text: string }[] = [];
  const byIndex = new Map<number, Extract<Block, { type: "toolCall" }>>();
  const byId = new Map<string, Extract<Block, { type: "toolCall" }>>();
  let finish: string | null = null;
  let sawDone = false;
  let sawCall = false;
  const append = (kind: "text" | "thinking", text: string) => {
    flushQueue();
    if (!box.current || box.current.type !== kind) {
      const block: Block = { type: kind, text: "" };
      box.current = block;
      out.blocks.push(block);
    }
    (box.current as { text: string }).text += text;
  };
  const flushQueue = () => {
    if (box.current?.type === "toolCall" || queue.length === 0) return;
    const q = queue;
    queue = [];
    for (const d of q) append(d.type, d.text);
  };
  const deferOrAppend = (kind: "text" | "thinking", text: string) => {
    if (box.current?.type === "toolCall") {
      const last = queue.at(-1);
      if (last && last.type === kind) last.text += text;
      else queue.push({ type: kind, text });
    } else append(kind, text);
  };
  for (const data of sseData(body)) {
    if (data === "[DONE]") {
      sawDone = true;
      continue;
    }
    let chunk: Obj;
    try {
      chunk = JSON.parse(data) as Obj;
    } catch {
      out.stop = "error";
      out.error = "a stream frame that isn't JSON";
      return out;
    }
    if (chunk.error !== undefined && chunk.error !== null) {
      out.stop = "error";
      out.error = `error frame: ${JSON.stringify(chunk.error).slice(0, 200)}`;
      return out;
    }
    const choice = (Array.isArray(chunk.choices) ? chunk.choices[0] : undefined) as Obj | undefined;
    const usage = (chunk.usage ?? choice?.usage) as Obj | undefined;
    if (usage && typeof usage === "object") out.usage = usage;
    if (!choice) continue;
    if (typeof choice.finish_reason === "string" && choice.finish_reason) {
      finish = choice.finish_reason;
      const m = mapStop(finish);
      out.stop = m.stop;
      if (m.error) out.error = m.error;
    }
    const delta = (choice.delta ?? choice.message) as Obj | undefined;
    if (!delta) continue;
    const reasoning = REASONING_FIELDS.map((k) => delta[k]).filter((v): v is string => typeof v === "string" && v.length > 0);
    if (reasoning.length > 0) {
      if (box.current?.type === "text") box.current = null; // sealTextBeforeReasoning
      for (const r of reasoning) deferOrAppend("thinking", r);
    }
    if (typeof delta.content === "string" && delta.content.length > 0) {
      if (box.current?.type === "toolCall") deferOrAppend("text", delta.content);
      else append("text", delta.content);
    }
    for (const tc of (Array.isArray(delta.tool_calls) ? delta.tool_calls : []) as Obj[]) {
      sawCall = true;
      const index = typeof tc.index === "number" ? tc.index : undefined;
      const f = (tc.function ?? {}) as Obj;
      const id = typeof tc.id === "string" ? tc.id : "";
      let block = index !== undefined ? byIndex.get(index) : undefined;
      if (!block && id) block = byId.get(id);
      if (!block) {
        if (box.current?.type === "toolCall") {
          box.current = null;
          flushQueue();
        }
        block = { type: "toolCall", id, name: typeof f.name === "string" ? f.name : "", raw: "" };
        out.blocks.push(block);
      }
      if (index !== undefined && !byIndex.has(index)) byIndex.set(index, block);
      if (id) {
        block.id = id;
        byId.set(id, block);
      }
      box.current = block;
      if (typeof f.name === "string" && f.name) block.name = f.name;
      if (typeof f.arguments === "string" && f.arguments) block.raw += f.arguments;
    }
    flushQueue();
  }
  if (!finish && !sawDone) {
    // failTransportStream: the reply failed; finalizeOpenAICompletionsToolCalls then drops its calls
    out.stop = "error";
    out.error = "Stream ended without finish_reason";
    box.current = null;
    flushQueue();
    out.blocks = out.blocks.filter((b) => b.type !== "toolCall");
    return out;
  }
  out.finishReason = finish;
  box.current = null;
  flushQueue();
  // finalizeOpenAICompletionsToolCalls
  const calls = out.blocks.filter((b): b is Extract<Block, { type: "toolCall" }> => b.type === "toolCall");
  if (out.stop === "toolUse" && calls.length === 0) out.stop = "stop";
  const allowPromotion = finish === "stop" || (sawCall && sawDone);
  if (out.stop === "stop" && calls.length > 0 && allowPromotion
    && !out.blocks.some((b) => b.type === "text" && b.text.trim().length > 0)) out.stop = "toolUse";
  if (out.stop !== "toolUse") {
    out.blocks = out.blocks.filter((b) => b.type !== "toolCall");
    return out;
  }
  const bad = calls.some((c) => c.name.trim().length === 0 || c.raw.trim().length === 0 || !parses(c.raw));
  if (bad) {
    out.stop = "error";
    out.error = "Provider returned an incomplete or malformed tool call";
    out.blocks = out.blocks.filter((b) => b.type !== "toolCall");
  }
  return out;
}

function parses(raw: string): boolean {
  try {
    JSON.parse(raw);
    return true;
  } catch {
    return false;
  }
}

/** The visible text as convertMessages sends it back: non-blank text blocks joined by "\n". */
export const answerText = (a: Answer) => a.blocks.filter((b) => b.type === "text" && b.text.trim().length > 0)
  .map((b) => (b as { text: string }).text).join("\n");
export const answerReasoning = (a: Answer) => a.blocks.filter((b) => b.type === "thinking").map((b) => (b as { text: string }).text).join("");
export const answerCalls = (a: Answer) => a.blocks.filter((b): b is Extract<Block, { type: "toolCall" }> => b.type === "toolCall");

/** replay-turn-classification.ts: what a failed reply with visible text goes back as (one without is dropped). */
export const FAILED_ASSISTANT_REPLAY_TEXT =
  "[This turn failed before it completed. Do not redo its work without confirming with the user first.]";

/** The engine's view of a reply (spec §14 model response): the provider's ids, the model's argument text. A failed
 * reply (stopReason error) keeps no calls, and its visible text is OpenClaw's marker: what later requests show when
 * the reply is kept (resolveFailedAssistantReplay, NOTES.md gap 10). */
export function toFausth(a: Answer): Obj {
  const failedWithText = a.stop === "error" && answerText(a).trim().length > 0;
  const out: Obj = { text: failedWithText ? FAILED_ASSISTANT_REPLAY_TEXT : answerText(a) };
  const calls = a.stop === "error" ? [] : answerCalls(a);
  if (calls.length > 0) {
    out.tool_calls = calls.map((c) => ({ tool: c.name, call_id: c.id, args: JSON.parse(c.raw) as unknown, raw: c.raw }));
  }
  const reasoning = answerReasoning(a);
  if (reasoning) out.reasoning = reasoning;
  if (a.usage) out.usage = a.usage;
  if (a.finishReason) out.finish = a.finishReason;
  if (a.stop === "error") out.failure = a.error ?? "error";
  return out;
}

// ---------- call ids (tool-call-id.ts, mode strict, duplicate style openai) ----------

const sha = (s: string, n: number) => createHash("sha256").update(s).digest("hex").slice(0, n);

function strict(id: string): string {
  if (!id) return "defaulttoolid";
  if (/^functions\.[A-Za-z0-9_-]+:\d+$/.test(id)) return id;
  const alnum = id.replace(/[^a-zA-Z0-9]/g, "");
  return alnum.length > 0 ? alnum : "sanitizedtoolid";
}

function uniqueId(id: string, used: Set<string>): string {
  const MAX = 40;
  const base = strict(id).slice(0, MAX);
  if (!used.has(base)) return base;
  const hash = sha(id, 8);
  const candidate = `${base.slice(0, MAX - hash.length)}${hash}`;
  if (!used.has(candidate)) return candidate;
  for (let i = 2; i < 1000; i++) {
    const suffix = `x${i}`;
    const next = `${candidate.slice(0, MAX - suffix.length)}${suffix}`;
    if (!used.has(next)) return next;
  }
  return `${candidate.slice(0, MAX - 14)}t${Date.now()}`;
}

/** sanitizeToolCallIdsForCloudCodeAssist over a request's wire messages (in place). */
export function sanitizeIds(messages: Obj[]): void {
  const used = new Set<string>();
  const occurrences = new Map<string, number>();
  const orphans = new Map<string, number>();
  const pending = new Map<string, string[]>();
  const allocate = (seed: string) => {
    const next = uniqueId(seed, used);
    used.add(next);
    return next;
  };
  const assistantId = (id: string) => {
    const occurrence = (occurrences.get(id) ?? 0) + 1;
    occurrences.set(id, occurrence);
    let next: string;
    if (occurrence > 1) {
      for (let attempt = 0; ; attempt++) {
        const c = `call_${sha(`${id}:${occurrence}:${attempt}`, 24)}`;
        if (!used.has(c)) {
          used.add(c);
          next = c;
          break;
        }
      }
    } else if (/^call_[A-Za-z0-9_-]+$/.test(id) && !used.has(id)) {
      used.add(id);
      next = id;
    } else next = allocate(id);
    pending.set(id, [...(pending.get(id) ?? []), next]);
    return next;
  };
  const resultId = (id: string) => {
    const q = pending.get(id);
    if (q && q.length > 0) return q.shift()!;
    const occurrence = (orphans.get(id) ?? 0) + 1;
    orphans.set(id, occurrence);
    return allocate(`${id}:tool_result:${occurrence}`);
  };
  for (const m of messages) {
    if (m.role === "assistant" && Array.isArray(m.tool_calls)) {
      for (const c of m.tool_calls as Obj[]) if (typeof c.id === "string" && c.id) c.id = assistantId(c.id);
    } else if (m.role === "tool" && typeof m.tool_call_id === "string" && m.tool_call_id) {
      m.tool_call_id = resultId(m.tool_call_id);
    }
  }
}

// ---------- user messages: openclaw-* wrappers become messages of their own ----------

const WRAPPER = /(^|\n\n)<hook event="[a-z_]+" id="(openclaw-[a-zA-Z0-9_.-]+)" decision="[a-z_]+">([\s\S]*?)<\/hook>(?=\n\n|$)/g;

/** A user message of the neutral request, split where an openclaw-* hook wrapper starts and ends: the text around
 * them and each wrapper's text, unwrapped (§9.2's one escape undone). */
export function segments(text: string): string[] {
  const out: string[] = [];
  let last = 0;
  for (const m of text.matchAll(WRAPPER)) {
    const own = text.slice(last, m.index);
    if (own.length > 0) out.push(last === 0 ? own : own.replace(/^\n\n/, ""));
    out.push(m[3]!.replaceAll("&lt;/hook>", "</hook>"));
    last = m.index! + m[0].length;
  }
  const rest = last === 0 ? text : text.slice(last).replace(/^\n\n/, "");
  if (rest.length > 0 || out.length === 0) out.push(rest);
  return out;
}

// ---------- the body ----------

export interface WireConfig {
  model: string;
  /** `--thinking high` on a `reasoning: true` model entry; null without thinking. */
  effort: string | null;
  /** The model entry's maxTokens (OpenClaw's default 8192 without one). */
  maxTokens: number;
  /** The model entry's contextWindow: the output limit is lowered so that the estimated input fits (0: no clamp). */
  contextWindow: number;
}

// openai-completions-params.ts estimateOpenAICompletionsInputTokens: characters / 4 × 1.25 (CJK weighted more).
const CJK = /[\u3000-\u303f\u3040-\u30ff\u3400-\u4dbf\u4e00-\u9fff\uac00-\ud7af\uf900-\ufaff]/u;
const chars = (s: string) => (CJK.test(s) ? [...s].reduce((n, ch) => n + (CJK.test(ch) ? 4 : ch.length), 0) : s.length);
const jsonChars = (v: unknown, fallback: number) => {
  try { return chars(JSON.stringify(v)); } catch { return fallback; }
};
function contentChars(v: unknown): number {
  if (typeof v === "string") return chars(v);
  if (!Array.isArray(v)) return 0;
  let n = 0;
  for (const b of v as Obj[]) {
    if (!b || typeof b !== "object") continue;
    if (b.type === "image_url" || b.type === "input_image") n += 8000;
    else if (typeof b.text === "string") n += chars(b.text);
    else n += jsonChars(b, 256);
  }
  return n;
}
export function estimateInputTokens(body: Obj): number {
  let n = 0;
  for (const m of (body.messages ?? []) as Obj[]) {
    n += contentChars(m.content);
    for (const f of ["reasoning_content", "reasoning", "reasoning_text"]) n += contentChars(m[f]);
    if (m.tool_calls !== undefined) n += jsonChars(m.tool_calls, 256);
  }
  if (Array.isArray(body.tools) && body.tools.length > 0) n += jsonChars(body.tools, 1024);
  return Math.ceil((n / 4) * 1.25);
}

/** The adapter: the neutral request to OpenClaw's request body. */
export class OpenClawWire {
  constructor(readonly cfg: WireConfig) {}

  /** convertMessages: the system prompt, then the conversation. */
  messages(request: Request, system = true): Obj[] {
    const out: Obj[] = system ? [{ role: "system", content: request.system }] : [];
    for (const m of request.messages) {
      if (m.role === "user") {
        for (const s of segments(m.text)) out.push({ role: "user", content: s });
      } else if (m.role === "assistant") {
        const msg: Obj = { role: "assistant", content: m.text.length > 0 ? m.text : null };
        if (m.tool_calls.length > 0) {
          msg.tool_calls = m.tool_calls.map((c) => ({ id: c.call_id, type: "function", function: { name: c.tool, arguments: argsText(c) } }));
        }
        if (msg.content === null && !msg.tool_calls) continue;
        out.push(msg);
      } else if (m.role === "tool") {
        out.push({ role: "tool", content: m.text.trim() ? m.text : "(no output)", tool_call_id: m.call_id });
      }
    }
    sanitizeIds(out);
    return out;
  }

  tools(request: Request): Obj[] {
    return request.tools.map((t) => ({ type: "function", function: { name: t.name, description: t.description, parameters: t.input } }));
  }

  /** buildOpenAICompletionsParams: the keys in OpenClaw's order. */
  body(request: Request): Obj {
    const body: Obj = { model: this.cfg.model, messages: this.messages(request), stream: true };
    const tools = this.tools(request);
    if (tools.length > 0) {
      body.tools = tools;
      body.tool_choice = "auto";
    }
    body.max_completion_tokens = this.limit(body);
    if (this.cfg.effort) body.reasoning_effort = this.cfg.effort;
    return body;
  }

  /** The output limit, lowered below the window's room for the estimated input (a custom endpoint is "proxy-like"). */
  limit(body: Obj): number {
    if (!this.cfg.contextWindow) return this.cfg.maxTokens;
    const room = Math.max(0, this.cfg.contextWindow - estimateInputTokens(body) - 1);
    return Math.min(this.cfg.maxTokens, room);
  }

  /** A text-only request of wire messages (the settled-turn finalization): no tools, no tool_choice. */
  textOnly(messages: Obj[]): Obj {
    const body: Obj = { model: this.cfg.model, messages, stream: true };
    body.max_completion_tokens = this.limit(body);
    if (this.cfg.effort) body.reasoning_effort = this.cfg.effort;
    return body;
  }
}
