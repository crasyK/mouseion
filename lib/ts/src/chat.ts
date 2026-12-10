// Chat Completions: the streamed answer accumulated, an unstreamed one, the tool results a recorded request carries,
// tool declarations. Quirks stay options or stay in the entry. The twin of lib/py/mouseion_lib/chat.py.
import type { Obj } from "./recording.js";
import { objects } from "./sse.js";

export const REASONING_FIELDS = ["reasoning_content", "reasoning", "reasoning_text"] as const;

export interface Call { index: number; id: string; name: string; arguments: string }
export interface Reply {
  text: string;
  reasoning: string;
  /** the field reasoning first came in */
  reasoningField: string | null;
  calls: Call[];
  /** the last finish_reason */
  finish: string | null;
  /** the last usage object */
  usage: Obj | null;
  model: string | null;
  id: string | null;
  done: boolean;
  chunks: number;
}

/** Chunks to a reply: content joined, reasoning from the first of `reasoningFields` a delta carries (non-empty),
 * calls by `index` (id and name from the first delta that has them, arguments joined), the last finish reason and
 * usage (top level or inside the choice). */
export function accumulate(chunks: Obj[], opt: { reasoningFields?: readonly string[] } = {}): Reply {
  const fields = opt.reasoningFields ?? REASONING_FIELDS;
  const out: Reply = { text: "", reasoning: "", reasoningField: null, calls: [], finish: null, usage: null, model: null, id: null, done: false, chunks: 0 };
  const slots = new Map<number, Call>();
  for (const chunk of chunks) {
    out.chunks++;
    if (out.model === null && typeof chunk.model === "string") out.model = chunk.model;
    if (out.id === null && typeof chunk.id === "string") out.id = chunk.id;
    const choice = (Array.isArray(chunk.choices) ? chunk.choices[0] : undefined) as Obj | undefined;
    const usage = (chunk.usage ?? choice?.usage) as Obj | undefined;
    if (usage && typeof usage === "object") out.usage = usage;
    if (!choice || typeof choice !== "object") continue;
    if (typeof choice.finish_reason === "string") out.finish = choice.finish_reason;
    const delta = (choice.delta ?? {}) as Obj;
    for (const f of fields) {
      const v = delta[f];
      if (typeof v === "string" && v.length > 0) {
        out.reasoningField ??= f;
        out.reasoning += v;
        break;
      }
    }
    if (typeof delta.content === "string") out.text += delta.content;
    for (const tc of Array.isArray(delta.tool_calls) ? (delta.tool_calls as Obj[]) : []) {
      const i = Number(tc.index ?? 0);
      const slot = slots.get(i) ?? { index: i, id: "", name: "", arguments: "" };
      slots.set(i, slot);
      if (!slot.id && typeof tc.id === "string") slot.id = tc.id;
      const fn = (tc.function ?? {}) as Obj;
      if (!slot.name && typeof fn.name === "string") slot.name = fn.name;
      if (typeof fn.arguments === "string") slot.arguments += fn.arguments;
    }
  }
  out.calls = [...slots.entries()].sort((a, b) => a[0] - b[0]).map(([, c]) => c);
  return out;
}

/** A streamed answer's body (server-sent events) to a reply. */
export function parseStream(text: string, opt: { reasoningFields?: readonly string[] } = {}): Reply {
  const { objects: objs, done } = objects(text);
  return { ...accumulate(objs, opt), done };
}

/** An unstreamed answer: `choices[0].message` as sent, its finish reason and usage. */
export function parsePlain(text: string): { message: Obj; finish: string | null; usage: Obj | null; body: Obj } {
  const body = JSON.parse(text) as Obj;
  const choice = (body.choices as Obj[])[0]!;
  const usage = body.usage;
  return { message: choice.message as Obj, finish: (choice.finish_reason as string | undefined) ?? null, usage: usage && typeof usage === "object" ? (usage as Obj) : null, body };
}

/** The `content` of the tool message answering `callId` in a recorded request body, or undefined. */
export function toolResult(body: Obj | undefined, callId: string): unknown {
  for (const m of ((body?.messages ?? []) as Obj[])) if (m.role === "tool" && m.tool_call_id === callId) return m.content;
  return undefined;
}

/** The neutral request's tools as Chat Completions declarations, `extra` members after `parameters`. */
export function tools(requestTools: { name: string; description: string; input: unknown }[], extra: Obj = {}): Obj[] {
  return requestTools.map((t) => ({ type: "function", function: { name: t.name, description: t.description, parameters: t.input, ...extra } }));
}
