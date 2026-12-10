// pi 0.83's Chat Completions wire as little-coder 1.20.0 sends it, as a host adapter for Fausth's neutral request
// (spec §9). pi-ai 0.83 (api/openai-completions.js, api/simple-options.js, utils/estimate.js) for a custom provider
// at an unknown base URL: the system prompt as a `developer` message (the model entry has reasoning: true),
// `store: false`, `max_completion_tokens`, `strict: false` on every tool, `reasoning_effort` pi's default "medium"
// (the adapter passes no --thinking). little-coder's benchmark-profiles extension appends `temperature: 0.3` (its
// default profile; `llamacpp` is a provider it sends temperature to).
//
// The stream reader is pi-ai's (one text block, one thinking block under the first reasoning field a chunk carries,
// tool calls by index or id, arguments parsed with parseStreamingJson), as MiniMax Code's copy ports it (pi-ai of the
// same family); pi 0.83 adds `reasoning_details` of type reasoning.encrypted kept per tool call and sent back
// with the calls.
//
// max_completion_tokens: min(4096, max(1, window − estimate − 4096)) (clampMaxTokensToContext), the estimate
// over pi's messages: the last answer's usage (not aborted, total > 0) plus chars/4 of each later message, or, with
// no usage yet, every message plus the system prompt and the tools.
// MIT License: pi-ai (c) 2025 Mario Zechner. Apache License 2.0: little-coder (c) 2026 Itay Inbar.
import { argsText, type Request } from "#fausth/render.js";
import { parseStream as piParseStream, sseData } from "../../minimax-code/0.7.10/wire.js";

type Obj = Record<string, unknown>;

export interface Usage { prompt_tokens: number; completion_tokens: number; cached_tokens: number; cache_write_tokens: number }

/** One answer as pi-ai 0.83 keeps it. */
export interface Answer {
  text: string;
  reasoning: string;
  reasoningField: string | null;
  toolCalls: { id: string; name: string; rawArgs: string; args: unknown; detail?: Obj }[];
  finishReason: string | null;
  usage: Usage | null;
  /** pi's stopReason: stop, length, toolUse, error. */
  stopReason: string;
}

export interface WireConfig {
  model: string;
  effort: string | null;
  temperature: number | null;
  contextWindow: number;
  maxTokens: number;
}

const isObj = (v: unknown): v is Obj => typeof v === "object" && v !== null && !Array.isArray(v);

/** pi-ai's isEncryptedReasoningDetail. */
const encrypted = (d: unknown): d is Obj => isObj(d) && d.type === "reasoning.encrypted" && typeof d.id === "string" && d.id.length > 0 && typeof d.data === "string";

/** A streamed body, read as pi-ai 0.83 reads it. `upTo`: only the chunks up to that index (a reply pi aborted). */
export function parseStream(body: string): Answer {
  const a = piParseStream(body);
  const details = new Map<string, Obj>();
  for (const data of sseData(body)) {
    if (data.startsWith("[DONE]")) break;
    let chunk: unknown;
    try {
      chunk = JSON.parse(data);
    } catch {
      break;
    }
    const choice = isObj(chunk) && Array.isArray(chunk.choices) ? chunk.choices[0] : undefined;
    const delta = isObj(choice) && isObj(choice.delta) ? choice.delta : undefined;
    if (!delta || !Array.isArray(delta.reasoning_details)) continue;
    for (const d of delta.reasoning_details) if (encrypted(d)) details.set(String(d.id), d);
  }
  const stop = a.stopReason === "toolUse" || a.stopReason === "length" || a.stopReason === "stop" ? a.stopReason : (a.failure ? "error" : a.stopReason);
  return {
    text: a.text, reasoning: a.reasoning, reasoningField: a.reasoningField, finishReason: a.finishReason,
    usage: a.usage, stopReason: stop,
    toolCalls: a.toolCalls.map((c) => ({ ...c, ...(details.has(c.id) ? { detail: details.get(c.id) } : {}) })),
  };
}

/** The reply as pi held it when thinking-budget aborted it: the chunks up to the first whose reasoning takes the
 * total over `limitChars` (pi aborts inside that chunk's message_update). Null when the budget isn't crossed. */
export function abortedPrefix(body: string, over: (chars: number) => boolean): Answer | null {
  const fields = ["reasoning_content", "reasoning", "reasoning_text"];
  let chars = 0;
  const kept: string[] = [];
  for (const data of sseData(body)) {
    if (data.startsWith("[DONE]")) break;
    kept.push(data);
    let chunk: unknown;
    try {
      chunk = JSON.parse(data);
    } catch {
      return null;
    }
    const choice = isObj(chunk) && Array.isArray(chunk.choices) ? chunk.choices[0] : undefined;
    const delta = isObj(choice) && isObj(choice.delta) ? choice.delta : undefined;
    if (!delta) continue;
    for (const f of fields) {
      const v = delta[f];
      if (typeof v === "string" && v.length > 0) {
        chars += v.length;
        break;
      }
    }
    if (over(chars)) return parseStream(kept.map((d) => `data: ${d}\n\n`).join(""));
  }
  return null;
}

/** pi-ai's sanitizeSurrogates. */
const sanitize = (text: string) => text.replace(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g, "");

/** calculateContextTokens. */
export function usageTotal(u: Usage): number {
  const input = Math.max(0, u.prompt_tokens - u.cached_tokens - u.cache_write_tokens);
  return input + u.completion_tokens + u.cached_tokens + u.cache_write_tokens;
}

const est4 = (chars: number) => Math.ceil(chars / 4);

/** An answer's chars as estimateMessageTokens counts them: text, thinking, name + JSON of the parsed arguments. */
export function answerChars(a: { text: string; reasoning: string; toolCalls: { name: string; args: unknown }[] }): number {
  return a.text.length + a.reasoning.length + a.toolCalls.reduce((n, c) => n + c.name.length + (JSON.stringify(c.args) ?? "undefined").length, 0);
}

/** pi's tools as estimateToolsTokens stringifies them (AgentTool objects: name, label, description, parameters;
 * functions drop out). Only counted before the first answer's usage, where the clamp never binds in this setting. */
function toolsJson(request: Request): string {
  return JSON.stringify(request.tools.map((t) => ({ name: t.name, label: t.name, description: t.description, parameters: t.input })));
}

export class LcWire {
  /** The answers the conversation shows, in order (a reply thinking-budget aborted is taken out). */
  readonly answers: Answer[] = [];
  /** Replies pi aborted: they stay in pi's messages (and its estimate), never on the wire. `at`: how many of the
   * request's messages came before it. */
  readonly aborted: { at: number; tokens: number }[] = [];
  constructor(readonly cfg: WireConfig) {}

  body(request: Request): Obj {
    const messages: Obj[] = [{ role: "developer", content: sanitize(request.system) }];
    // pi's messages for the estimate: tokens and the usage of an answer
    const est: { tokens: number; usage: Usage | null }[] = [];
    let k = 0;
    request.messages.forEach((m, i) => {
      for (const a of this.aborted) if (a.at === i) est.push({ tokens: a.tokens, usage: null });
      if (m.role === "user") {
        messages.push({ role: "user", content: [{ type: "text", text: sanitize(m.text) }] });
        est.push({ tokens: est4(m.text.length), usage: null });
      } else if (m.role === "assistant") {
        const a = this.answers[k++];
        const msg: Obj = { role: "assistant", content: null };
        const text = m.text.trim().length > 0 ? sanitize(m.text) : "";
        const reasoning = m.reasoning ?? "";
        if (text.length > 0) msg.content = text;
        if (reasoning.trim().length > 0 && a?.reasoningField) msg[a.reasoningField] = reasoning;
        if (m.tool_calls.length > 0) {
          msg.tool_calls = m.tool_calls.map((c) => ({ id: c.call_id, type: "function", function: { name: c.tool, arguments: argsText(c) } }));
          const details = m.tool_calls.map((c) => a?.toolCalls.find((x) => x.id === c.call_id)?.detail).filter((d): d is Obj => d !== undefined);
          if (details.length > 0) msg.reasoning_details = details;
        }
        if (msg.content !== null || msg.tool_calls) messages.push(msg);
        const chars = m.text.length + reasoning.length + m.tool_calls.reduce((n, c) => n + c.tool.length + argsText(c).length, 0);
        const counts = a && a.stopReason !== "error" && a.usage && usageTotal(a.usage) > 0;
        est.push({ tokens: est4(chars), usage: counts ? a!.usage : null });
      } else if (m.role === "tool") {
        messages.push({ role: "tool", content: sanitize(m.text.length > 0 ? m.text : "(no tool output)"), tool_call_id: m.call_id });
        est.push({ tokens: est4(m.text.length), usage: null });
      }
    });
    for (const a of this.aborted) if (a.at === request.messages.length) est.push({ tokens: a.tokens, usage: null });
    const body: Obj = {
      model: this.cfg.model,
      messages,
      stream: true,
      stream_options: { include_usage: true },
      store: false,
      max_completion_tokens: this.maxTokens(est, request),
    };
    if (request.tools.length > 0) {
      body.tools = request.tools.map((t) => ({ type: "function", function: { name: t.name, description: t.description, parameters: t.input, strict: false } }));
    }
    if (this.cfg.effort) body.reasoning_effort = this.cfg.effort;
    if (this.cfg.temperature !== null) body.temperature = this.cfg.temperature;
    return body;
  }

  private maxTokens(est: { tokens: number; usage: Usage | null }[], request: Request): number {
    const { contextWindow, maxTokens } = this.cfg;
    if (contextWindow <= 0) return Math.max(1, maxTokens);
    let last = -1;
    for (let i = 0; i < est.length; i++) if (est[i]!.usage) last = i;
    const input = last >= 0
      ? usageTotal(est[last]!.usage!) + est.slice(last + 1).reduce((n, e) => n + e.tokens, 0)
      : est.reduce((n, e) => n + e.tokens, 0) + est4(request.system.length) + est4(toolsJson(request).length);
    return Math.min(maxTokens, Math.max(1, contextWindow - input - 4096));
  }
}

/** The engine's view of an answer (spec §14): the provider's ids, pi's parsed arguments, the usage, the finish. */
export function toFausth(a: Answer): Obj {
  const out: Obj = { text: a.text };
  if (a.toolCalls.length > 0) out.tool_calls = a.toolCalls.map((c) => ({ tool: c.name, call_id: c.id, args: c.args }));
  if (a.reasoning) out.reasoning = a.reasoning;
  if (a.usage) out.usage = { ...a.usage };
  if (typeof a.finishReason === "string") out.finish = a.finishReason;
  return out;
}
