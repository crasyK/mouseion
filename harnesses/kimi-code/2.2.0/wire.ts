// Kimi Code 2.2.0's Chat Completions wire, as a host adapter for Fausth's neutral request (spec §9).
// Ports packages/agent-core-v2/src/human/llm/requester/bases/openai/ (format.ts createOpenAIFormat's stream parser and
// assembleOpenAIRequest, lower.ts lowerMessage, reasoning-key.ts), bases/tool-call-id.ts, human/llm/message.ts
// (createMessageAccumulator, mergeInPlace, isVacuousContentPart) and agent/contextMemory/loopEventFold.ts (how a reply
// becomes the context's assistant message). MIT License, Copyright (c) 2026 Moonshot AI.
//
// What the wire does that the engine doesn't (NOTES.md gaps):
// - body keys in assembleOpenAIRequest's order; prompt_cache_key (the session id) and reasoning_effort in every body,
//   max_tokens on the compaction request (gap 9);
// - the tools as declared (their draft-07 `$schema` member first is in the file, Fausth 0.7.3; gap 2);
// - user messages split at kimi-* hook wrappers into messages of their own, unwrapped (gaps 3 and 6);
// - an assistant message's content and reasoning as Kimi's accumulator left its parts (text parts, think parts
//   stamped with the field they arrived in), with agent/contextProjector/projection.ts's clean-ups: blank text parts
//   dropped from every message, a message without calls whose parts are all vacuous dropped, consecutive user-origin
//   messages joined by "\n\n" (gap 9);
// - call ids sanitised as Kimi's policy does (no effect on KIT's ids).
import type { Request } from "#fausth/render.js";
import { argsText } from "#fausth/render.js";

type Obj = Record<string, unknown>;

const KNOWN_REASONING_KEYS = ["reasoning_content", "reasoning_details", "reasoning"] as const;
const DEFAULT_REASONING_KEY = "reasoning_content";
const REASONING_DETAILS_KEY = "reasoning_details";

/** A content part as Kimi keeps it (human/llm/message.ts ContentPart, text and think only). */
export type Part =
  | { type: "text"; text: string }
  | { type: "think"; think: string; reasoningKey?: string; hidden?: boolean; encrypted?: string; detailsIndex?: number };

/** One model answer as Kimi's stream parser and message accumulator assemble it. */
export interface Answer {
  parts: Part[];
  toolCalls: { id: string; name: string; raw: string | null }[];
  finishReason: string | null;
  usage: Obj | null;
  /** The stream failed (an error frame, a frame that isn't JSON): Kimi retries the request. */
  error?: string;
}

/** human/llm/empty-response.ts: no parts and no calls, or thinking without (non-blank) text and no calls. The main
 * loop retries such a reply (retry.ts: unless the finish was `filtered`); compaction drops its oldest message. */
export function emptyResponse(a: Answer): boolean {
  if (a.toolCalls.length > 0) return false;
  if (a.parts.length === 0) return true;
  return a.parts.some((p) => p.type === "think") && !a.parts.some((p) => p.type === "text" && p.text.trim().length > 0);
}

// ---------- the stream ----------

/** SSE data payloads as the OpenAI SDK's decoder yields them (blank-line separated events; `data:` lines joined
 * by "\n"; one leading space dropped; comment lines skipped). */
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

function isVacuous(part: Part): boolean {
  if (part.type === "text") return part.text.trim().length === 0;
  return part.encrypted === undefined && part.hidden !== true && part.think.trim().length === 0;
}

type Streamed = Part | { type: "function"; id: string; name: string; arguments: string | null; streamIndex?: number | string }
  | { type: "tool_call_part"; argumentsPart: string | null; index?: number | string };

/** mergeInPlace (human/llm/message.ts). */
function merge(target: Streamed, source: Streamed): boolean {
  if (target.type === "text" && source.type === "text") {
    target.text += source.text;
    return true;
  }
  if (target.type === "think" && source.type === "think") {
    if (target.encrypted !== undefined) return false;
    if (target.detailsIndex !== source.detailsIndex) return false;
    if (target.hidden !== source.hidden) return false;
    if (target.reasoningKey !== source.reasoningKey) return false;
    target.think += source.think;
    if (source.encrypted !== undefined) target.encrypted = source.encrypted;
    return true;
  }
  if (target.type === "function" && source.type === "tool_call_part") {
    if (source.argumentsPart !== null) target.arguments = target.arguments === null ? source.argumentsPart : target.arguments + source.argumentsPart;
    return true;
  }
  return false;
}

/** Kimi's view of a streamed answer: format.ts's parser (calls by index, a call without index and with a name starts
 * one, arguments buffered until the name arrives), then createMessageAccumulator. `newId` stands in for
 * crypto.randomUUID() for a call the provider sent without an id. */
export function parseStream(body: string, newId: () => string = () => crypto.randomUUID()): Answer {
  const out: Answer = { parts: [], toolCalls: [], finishReason: null, usage: null };
  const buffered = new Map<number | string, { id?: string; arguments: string; emitted: boolean }>();
  // the accumulator
  const indexMap = new Map<number | string, number>();
  let pending: Streamed | null = null;
  let deferredThink: Part | null = null;
  const flush = () => {
    if (pending !== null) {
      if (pending.type === "text" || pending.type === "think") out.parts.push(pending);
      else if (pending.type === "function") {
        const ordinal = out.toolCalls.length;
        out.toolCalls.push({ id: pending.id, name: pending.name, raw: pending.arguments });
        if (pending.streamIndex !== undefined) indexMap.set(pending.streamIndex, ordinal);
      }
      pending = null;
    }
    if (deferredThink !== null) {
      out.parts.push(deferredThink);
      deferredThink = null;
    }
  };
  const push = (part: Streamed) => {
    if (part.type === "tool_call_part" && part.index !== undefined
      && !(pending !== null && pending.type === "function" && pending.streamIndex === part.index)) {
      const at = indexMap.get(part.index);
      if (at !== undefined) {
        const target = out.toolCalls[at];
        if (target !== undefined && part.argumentsPart !== null) target.raw = target.raw === null ? part.argumentsPart : target.raw + part.argumentsPart;
        return;
      }
    }
    if (part.type === "text") deferredThink = null;
    if (pending === null) {
      pending = structuredClone(part);
      return;
    }
    if (pending.type === "text" && part.type === "think" && isVacuous(part)) {
      deferredThink = structuredClone(part);
      return;
    }
    if (!merge(pending, part)) {
      flush();
      pending = structuredClone(part);
    }
  };
  const toolCall = (tc: Obj): Streamed[] => {
    const f = tc.function as Obj | null | undefined;
    if (f === undefined || f === null) return [];
    const index = tc.index as number | string | undefined;
    const name = f.name;
    const args = f.arguments;
    const hasName = typeof name === "string" && name.length > 0;
    const hasArgs = typeof args === "string" && args.length > 0;
    const id = typeof tc.id === "string" ? tc.id : undefined;
    if (index === undefined) {
      if (hasName) return [{ type: "function", id: id ?? newId(), name: name as string, arguments: (args as string | undefined) ?? null }];
      if (hasArgs) return [{ type: "tool_call_part", argumentsPart: args as string }];
      return [];
    }
    const b = buffered.get(index) ?? { arguments: "", emitted: false };
    if (tc.id !== undefined) b.id = tc.id as string;
    if (!b.emitted) {
      if (!hasName) {
        if (hasArgs) b.arguments += args as string;
        buffered.set(index, b);
        return [];
      }
      b.emitted = true;
      const initial = b.arguments.length > 0 ? b.arguments + ((args as string | undefined) ?? "") : ((args as string | undefined) ?? null);
      b.arguments = "";
      buffered.set(index, b);
      return [{ type: "function", id: b.id ?? id ?? newId(), name: name as string, arguments: initial, streamIndex: index }];
    }
    if (!hasArgs) return [];
    return [{ type: "tool_call_part", argumentsPart: args as string, index }];
  };
  for (const data of sseData(body)) {
    if (data === "[DONE]") break;
    let chunk: Obj;
    try {
      chunk = JSON.parse(data) as Obj;
    } catch {
      out.error = "a stream frame that isn't JSON";
      break;
    }
    if (chunk.error !== undefined && chunk.error !== null) {
      out.error = `error frame: ${JSON.stringify(chunk.error).slice(0, 200)}`;
      break;
    }
    if (chunk.usage && typeof chunk.usage === "object") out.usage = chunk.usage as Obj;
    const choice = (Array.isArray(chunk.choices) ? chunk.choices[0] : undefined) as Obj | undefined;
    if (choice?.finish_reason !== undefined && choice.finish_reason !== null) out.finishReason = String(choice.finish_reason);
    const delta = choice?.delta as Obj | undefined;
    if (!delta) continue;
    for (const key of KNOWN_REASONING_KEYS) {
      const v = delta[key];
      if (typeof v === "string") push({ type: "think", think: v, reasoningKey: key });
    }
    // reasoning_details arrays (OpenRouter-style) are not ported: KIT never sends them (NOTES.md gap 9)
    if (typeof delta.content === "string" && delta.content.length > 0) push({ type: "text", text: delta.content });
    for (const tc of (Array.isArray(delta.tool_calls) ? delta.tool_calls : []) as Obj[]) for (const p of toolCall(tc)) push(p);
  }
  flush();
  return out;
}

export const answerText = (a: Answer) => a.parts.filter((p) => p.type === "text").map((p) => (p as { text: string }).text).join("");
export const answerReasoning = (a: Answer) => a.parts.filter((p) => p.type === "think" && !p.hidden).map((p) => (p as { think: string }).think).join("");

/** loopEventFold.ts settleOpen and projection.ts pairBlocks: a reply without tool calls whose parts are all vacuous
 * leaves the context. */
export const droppedFromContext = (a: Answer) => a.toolCalls.length === 0 && a.parts.every(isVacuous);
const blank = (p: Part) => p.type === "text" && p.text.trim().length === 0;

// ---------- call ids (tool-call-id.ts, policy: [A-Za-z0-9_-], at most 64) ----------

export function sanitizeIds(ids: string[]): Map<string, string> {
  const norm = (id: string) => id.replace(/[^a-zA-Z0-9_-]/g, "_").slice(0, 64);
  const mapped = new Map<string, string>();
  const used = new Set<string>();
  for (const id of ids) {
    const n = norm(id);
    if (n === id && n.length > 0) {
      mapped.set(id, n);
      used.add(n);
    }
  }
  for (const id of ids) {
    if (mapped.has(id)) continue;
    const base = norm(id) || "tool_call";
    let candidate = base.slice(0, 64);
    for (let i = 2; used.has(candidate); i++) candidate = `${base.slice(0, 64 - `_${i}`.length)}_${i}`;
    mapped.set(id, candidate);
    used.add(candidate);
  }
  return mapped;
}

// ---------- user messages: kimi-* wrappers become messages of their own ----------

const WRAPPER = /(^|\n\n)<hook event="[a-z_]+" id="(kimi-[a-zA-Z0-9_.-]+)" decision="[a-z_]+">([\s\S]*?)<\/hook>(?=\n\n|$)/g;

export interface Segment { kind: string; text: string }

/** A user message of the neutral request, split where a kimi-* hook wrapper starts (at the start or after "\n\n")
 * and ends (at the end or before "\n\n"): the user's own text (kind "user") and each wrapper's text, unwrapped
 * (§9.2's one escape undone). */
export function segments(text: string): Segment[] {
  const out: Segment[] = [];
  let last = 0;
  for (const m of text.matchAll(WRAPPER)) {
    const own = text.slice(last, m.index);
    if (own.length > 0) out.push({ kind: "user", text: last === 0 ? own : own.replace(/^\n\n/, "") });
    out.push({ kind: m[2]!, text: m[3]!.replaceAll("&lt;/hook>", "</hook>") });
    last = m.index! + m[0].length;
  }
  const rest = last === 0 ? text : text.slice(last).replace(/^\n\n/, "");
  if (rest.length > 0 || out.length === 0) out.push({ kind: "user", text: rest });
  return out;
}

/** The kimi-* wrapper the wire splits out again (for the compaction binding's replacement text, §9.2's escape). */
export function wrapSegment(kind: string, text: string): string {
  return `<hook event="pre_request" id="${kind}" decision="replace_context">${text.replaceAll("</hook>", "&lt;/hook>")}</hook>`;
}

// ---------- the body ----------

export interface WireConfig {
  model: string;
  /** config.toml [thinking] effort ("high"), or null when thinking isn't enabled. */
  effort: string | null;
  /** prompt_cache_key: the session id (`session_<uuid>`). */
  cacheKey: string;
}

/** The adapter: the neutral request plus the answers so far, to Kimi's request body. One per run (main, subagent). */
export class KimiWire {
  readonly answers: Answer[] = [];
  constructor(readonly cfg: WireConfig) {}

  private lowerAssistant(m: Extract<Request["messages"][number], { role: "assistant" }>, a: Answer | undefined, ids: Map<string, string>): Obj {
    // projection.ts cleanContent: blank text parts are dropped before lowering
    const parts: Part[] = a ? a.parts.filter((p) => !blank(p)) : [
      ...(m.reasoning ? [{ type: "think", think: m.reasoning, reasoningKey: DEFAULT_REASONING_KEY } as Part] : []),
      ...(m.text ? [{ type: "text", text: m.text } as Part] : []),
    ];
    const nonThink = parts.filter((p) => p.type !== "think") as { type: "text"; text: string }[];
    const hasThink = parts.some((p) => p.type === "think");
    let content: unknown;
    if (nonThink.length === 1) content = nonThink[0]!.text;
    else if (nonThink.length > 1) content = nonThink.map((p) => ({ type: "text", text: p.text }));
    const msg: Obj = {
      role: "assistant",
      content: content !== undefined ? content : hasThink && m.tool_calls.length === 0 ? "" : null,
    };
    if (m.tool_calls.length > 0) {
      msg.tool_calls = m.tool_calls.map((c) => ({
        id: ids.get(c.call_id) ?? c.call_id, type: "function", function: { name: c.tool, arguments: argsText(c) },
      }));
    }
    // lower.ts: think parts by the field they arrived in (stamped), else the endpoint's dialect
    const fields = new Map<string, string>();
    let unstamped = "";
    let hasUnstamped = false;
    for (const p of parts) {
      if (p.type !== "think") continue;
      if (p.detailsIndex !== undefined) continue; // reasoning_details: not ported (never from KIT)
      if (p.reasoningKey !== undefined && p.reasoningKey !== REASONING_DETAILS_KEY) {
        fields.set(p.reasoningKey, (fields.get(p.reasoningKey) ?? "") + (p.hidden === true ? "" : p.think));
        continue;
      }
      hasUnstamped = true;
      if (p.hidden !== true) unstamped += p.think;
    }
    if (hasUnstamped) fields.set(DEFAULT_REASONING_KEY, (fields.get(DEFAULT_REASONING_KEY) ?? "") + unstamped);
    for (const [k, v] of fields) msg[k] = v;
    return msg;
  }

  /** The messages of a request (system first). */
  messages(request: Request): Obj[] {
    const out: Obj[] = [{ role: "system", content: request.system }];
    const ids = sanitizeIds(request.messages.flatMap((m) => m.role === "assistant" ? m.tool_calls.map((c) => c.call_id) : m.role === "tool" ? [m.call_id] : []));
    const shown = request.messages.filter((m) => m.role === "assistant").length;
    let k = this.answers.length - shown;
    let merging = false; // projection.ts flattenBlocks: consecutive user-origin messages are joined by "\n\n"
    for (const m of request.messages) {
      if (m.role === "user") {
        // a user message of its own (Fausth 0.7.2: the reminders, unwrapped) starts a new one; within one, the user's
        // own segments merge
        merging = false;
        for (const s of segments(m.text)) {
          if (s.text.trim().length === 0) continue; // a user message left without parts is skipped
          const userOrigin = s.kind === "user" || s.kind === "kimi-kept";
          if (userOrigin && merging) out[out.length - 1]!.content = `${out[out.length - 1]!.content as string}\n\n${s.text}`;
          else out.push({ role: "user", content: s.text });
          merging = userOrigin;
        }
        continue;
      }
      merging = false;
      if (m.role === "assistant") {
        const a = k >= 0 ? this.answers[k] : undefined;
        k++;
        if (a && droppedFromContext(a)) continue;
        out.push(this.lowerAssistant(m, a, ids));
      } else if (m.role === "tool") {
        out.push({ role: "tool", tool_call_id: ids.get(m.call_id) ?? m.call_id, content: m.text });
      }
    }
    return out;
  }

  tools(request: Request): Obj[] {
    return request.tools.map((t) => ({
      type: "function", function: { name: t.name, description: t.description, parameters: t.input },
    }));
  }

  /** assembleOpenAIRequest + prepareOpenAIRequest's kwargs: cache key, then the effort (or the think-history
   * default "medium" when thinking isn't configured and the history holds reasoning), then a cap. */
  body(request: Request, extra: { messages?: Obj[]; maxTokens?: number } = {}): Obj {
    const messages = [...this.messages(request), ...(extra.messages ?? [])];
    const tools = this.tools(request);
    const body: Obj = { model: this.cfg.model, messages };
    if (tools.length > 0) body.tools = tools;
    body.stream = true;
    body.stream_options = { include_usage: true };
    body.prompt_cache_key = this.cfg.cacheKey;
    const hasThink = messages.some((m) => m.role === "assistant" && KNOWN_REASONING_KEYS.some((k) => k in m));
    if (this.cfg.effort) body.reasoning_effort = this.cfg.effort;
    else if (hasThink) body.reasoning_effort = "medium";
    if (extra.maxTokens !== undefined) body.max_tokens = Math.max(1, Math.min(extra.maxTokens, 128 * 1024));
    return body;
  }
}

/** The engine's view of an answer (spec §14 model response): the provider's ids, the model's argument text. */
export function toFausth(a: Answer): Obj {
  const out: Obj = { text: answerText(a) };
  if (a.toolCalls.length > 0) {
    out.tool_calls = a.toolCalls.map((c) => {
      const raw = c.raw ?? "";
      try {
        const args = JSON.parse(raw) as unknown;
        return { tool: c.name, call_id: c.id, args, raw };
      } catch (e) {
        return { tool: c.name, call_id: c.id, malformed: raw, parse_error: e instanceof Error ? e.message : String(e) };
      }
    });
  }
  const reasoning = answerReasoning(a);
  if (reasoning) out.reasoning = reasoning;
  if (a.usage) out.usage = a.usage;
  if (a.finishReason) out.finish = a.finishReason;
  return out;
}
