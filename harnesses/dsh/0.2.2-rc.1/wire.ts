// DeepSeek Harness (dsh) 0.2.2-rc.1's Chat Completions wire, as a host adapter for Fausth's neutral request (spec §9).
// dsh hands every model call to pi-ai's `openai-completions` module (@earendil-works/pi-ai, resolved by its caret range
// at install time: 1.6.1 on 2026-11-26/27); this file ports what dsh and pi-ai do between the conversation and the
// bytes, for a custom OpenAI-compatible route with compat.supportsDeveloperRole false:
// - pi-ai: buildParams (body keys and order), convertMessages (system/user/assistant/tool shapes, reasoning sent back
//   under the field it streamed in, `(no tool output)`), the stream parser (reasoning fields, one text and one thinking
//   block, tool calls by index, finish reasons, usage), parseToolCallArguments with its JSON repair, the max-token
//   clamp (clampMaxTokensToContext over estimateContextTokens; dsh replays every earlier reply with zero usage, so the
//   estimate is chars/3.5 of the whole context);
// - dsh (@deepseek-ai/dsh-llm-pi-ai, dsh-llm, dsh-agent-loop): user messages as plain strings, one message per
//   contribution (the task, the AGENTS.md reminder, the runtime-context snapshot, reminders and notices: the wire
//   splits the engine's merged user message at dsh-* hook wrappers, NOTES.md gap 3), an empty tool result as
//   `(no output)`, the finish mapping (an empty reply is EMPTY_RESPONSE, arguments that don't parse end the turn with
//   MALFORMED_RESPONSE, `length` drops the reply's calls), pi-ai's error classification for retries.
// MIT License: pi-ai (c) 2025 Mario Zechner; DeepSeek Harness (c) 2026 DeepSeek.
import { argsText, type Request } from "#fausth/render.js";

type Obj = Record<string, any>;
const REASONING_FIELDS = ["reasoning_content", "reasoning", "reasoning_text"] as const;

export interface Usage { prompt_tokens: number; completion_tokens: number; cached_tokens: number; cache_write_tokens: number }

/** One model answer as pi-ai's stream parser and dsh's BlockAssembler leave it. */
export interface Answer {
  /** pi-ai's content blocks in order of first appearance (one text block, one thinking block at most). */
  blocks: ({ type: "text"; text: string } | { type: "thinking"; thinking: string; field: string } | { type: "toolCall"; index: number })[];
  text: string;
  reasoning: string;
  reasoningField: string | null;
  toolCalls: { id: string; name: string; rawArgs: string; args: Obj; argumentsError?: string }[];
  finishReason: string | null;
  usage: Usage | null;
  /** dsh's verdict on the reply (dsh-llm-pi-ai mapStopReason, the stream's errors): null when it is usable. */
  failure: { code: string; message: string } | null;
  /** pi-ai's stop reason: stop, length, toolUse, error. */
  stopReason: string;
}

export interface WireConfig {
  model: string;
  /** The route's effort as dsh's reasoningEfforts map writes it ("high"; the title takes the model's first, "low"). */
  effort: string | null;
  /** The window dsh assumes for the route model (1,000,000 for a model pi-ai's catalog doesn't know). */
  contextWindow: number;
  /** pi-ai's maxTokens input: the configured value, else dsh's default model maxTokens (128,000). */
  maxTokens: number;
}

// ---------- JSON repair and argument parsing (pi-ai utils/json-parse.ts) ----------

const VALID_JSON_ESCAPES = new Set(['"', "\\", "/", "b", "f", "n", "r", "t"]);
function escapeControl(ch: string): string {
  switch (ch) {
    case "\b": return "\\b";
    case "\f": return "\\f";
    case "\n": return "\\n";
    case "\r": return "\\r";
    case "\t": return "\\t";
    default: return `\\u${ch.codePointAt(0)!.toString(16).padStart(4, "0")}`;
  }
}

/** repairJson: raw control characters inside strings escaped, backslashes before invalid escapes doubled. */
export function repairJson(json: string): string {
  let out = "";
  let inString = false;
  for (let i = 0; i < json.length; i++) {
    const ch = json[i]!;
    if (!inString) {
      out += ch;
      if (ch === '"') inString = true;
      continue;
    }
    if (ch === '"') {
      out += ch;
      inString = false;
      continue;
    }
    if (ch === "\\") {
      const next = json[i + 1];
      if (next === undefined) {
        out += "\\\\";
        continue;
      }
      if (next === "u") {
        const digits = json.slice(i + 2, i + 6);
        if (/^[0-9a-fA-F]{4}$/.test(digits)) {
          out += `\\u${digits}`;
          i += 5;
          continue;
        }
      }
      if (VALID_JSON_ESCAPES.has(next)) {
        out += `\\${next}`;
        i += 1;
        continue;
      }
      out += "\\\\";
      continue;
    }
    const cp = ch.codePointAt(0)!;
    out += cp <= 0x1f ? escapeControl(ch) : ch;
  }
  return out;
}

function parseJsonWithRepair(json: string): unknown {
  try {
    return JSON.parse(json);
  } catch (error) {
    const repaired = repairJson(json);
    if (repaired !== json) return JSON.parse(repaired);
    throw error;
  }
}

/** parseToolCallArguments: `{}` for blank text; an object, else `{}` and the error pi-ai reports. */
export function parseToolCallArguments(json: string): { args: Obj; argumentsError?: string } {
  if (!json.trim()) return { args: {} };
  try {
    const parsed = parseJsonWithRepair(json);
    if (typeof parsed !== "object" || parsed === null || Array.isArray(parsed)) throw new Error("Tool arguments must be a JSON object");
    return { args: parsed as Obj };
  } catch (error) {
    return { args: {}, argumentsError: `${error instanceof Error ? error.message : String(error)}\n\nReceived arguments:\n${json}` };
  }
}

// ---------- the stream ----------

/** SSE data payloads as the OpenAI SDK's decoder yields them (events separated by a blank line; `data:` lines
 * joined by "\n"; one leading space dropped; comments and other fields skipped). */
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
    const i = line.indexOf(":");
    const field = i < 0 ? line : line.slice(0, i);
    let value = i < 0 ? "" : line.slice(i + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "data") data.push(value);
  }
  flush();
  return out;
}

function classify(message: string): string {
  if (/\b(?:401|403)\b/.test(message)) return "AUTH";
  if (isQuota(message)) return "QUOTA_EXCEEDED";
  if (/\b429\b|rate.?limit/i.test(message)) return "RATE_LIMIT";
  if (/\b413\b|failed to buffer the request body:\s*length limit exceeded|payload too large|request body too large/i.test(message)) return "INVALID_REQUEST";
  if (/\b400\b|invalid.?request/i.test(message)) return "INVALID_REQUEST";
  if (/\b5\d\d\b/.test(message)) return "SERVER";
  if (/\btime(?:d)?\s*out\b|timeout/i.test(message)) return "TIMEOUT";
  if (/stream ended (?:before|without)\b/i.test(message)) return "TRANSPORT";
  if (/\b(?:network|connection|socket|fetch)\b|\bECONN[A-Z]+\b/i.test(message) || /\b(?:other side closed|HTTP2 request did not get a response|WebSocket closed unexpectedly)\b/i.test(message) || /\bterminated\b|premature close/i.test(message)) return "TRANSPORT";
  return "PI_AI_ERROR";
}

/** dsh-llm's default retry policy (normal mode): these codes are retried, 5 times at most per step. */
export const RETRYABLE = new Set(["EMPTY_RESPONSE", "RATE_LIMIT", "SERVER", "TIMEOUT", "TRANSPORT"]);
export const MAX_RETRIES = 5;

/** pi-ai's overflow detection (utils/overflow.ts isContextOverflow) and dsh's own (dsh-llm isContextWindowExceededError). */
const OVERFLOW_PATTERNS = [
  /prompt (?:is )?too long/i, /prompt exceeds max length/i, /(?<![a-z0-9_])request_too_large(?![a-z0-9_])/i,
  /input is too long for requested model/i, /exceeds the context window/i,
  /exceeds (?:the )?(?:model'?s )?maximum context length(?: of [\d,]+ tokens?|\s*\([\d,]+\))/i, /context window exceeded/i,
  /input token count.*exceeds the maximum/i, /maximum prompt length is \d+/i, /reduce the length of the messages/i,
  /maximum context length is \d+ tokens/i, /exceeds (?:the )?maximum allowed input length of [\d,]+ tokens?/i,
  /input \(\d+ tokens\) is longer than the model'?s context length \(\d+ tokens\)/i, /exceeds the limit of \d+/i,
  /exceeds the available context size/i, /greater than the context length/i, /context window exceeds limit/i,
  /exceeded model token limit/i, /too large for model with \d+ maximum context length/i,
  /prompt has [\d,]+ tokens?, but the configured context size is [\d,]+ tokens?/i, /model_context_window_exceeded/i,
  /prompt too long; exceeded (?:max )?context length/i, /range of input length should be/i, /context[_ ]length[_ ]exceeded/i,
  /too many tokens/i, /token limit exceeded/i, /^(?:[\w -]+ API error \(413\):|413(?:\s|:|$))/i,
];
const NON_OVERFLOW_PATTERNS = [/^(Throttling error|Service unavailable):/i, /rate limit/i, /too many requests/i];
const STRUCTURED_CONTEXT_OVERFLOW = new RegExp(String.raw`(?:^|[^a-z0-9])context[\s_-](?:length|window)[\s_-]` + String.raw`(?:exceed(?:ed|s)?|overflow(?:ed)?|limit[\s_-]exceeded)(?:$|[^a-z0-9])`, "i");
const TOO_LARGE_FOR_CONTEXT = new RegExp(String.raw`\b(?:request|prompt|input|messages?)\s+(?:is\s+|are\s+)?` + String.raw`too\s+(?:large|long)\s+for\s+(?:(?:this|the)\s+)?` + String.raw`(?:model(?:'s)?\s+)?context(?:\s+window)?\b`, "i");
const EXCEEDS_MODEL_CONTEXT = new RegExp(String.raw`\b(?:input|prompt|request|messages?)\b.{0,40}` + String.raw`\b(?:exceed(?:s|ed)?|overflows?|is\s+larger\s+than)\b.{0,40}` + String.raw`\b(?:the\s+)?(?:model(?:'s)?\s+)?context(?:\s+(?:length|window))?\b`, "i");
function dshOverflowText(detail: string): boolean {
  return STRUCTURED_CONTEXT_OVERFLOW.test(detail) || /\b(?:maximum|max)(?:\s+(?:allowed|supported))?\s+context\s+(?:length|window)\b/i.test(detail)
    || TOO_LARGE_FOR_CONTEXT.test(detail) || /\b(?:input|prompt|request)\s+(?:is\s+)?too\s+(?:long|large)\s+for\s+(?:this|the)\s+model\b/i.test(detail)
    || EXCEEDS_MODEL_CONTEXT.test(detail);
}
/** An error stop's text read as a context overflow (by pi-ai's patterns or dsh's). */
export function isOverflowText(text: string): boolean {
  const pi = !NON_OVERFLOW_PATTERNS.some((p) => p.test(text)) && OVERFLOW_PATTERNS.some((p) => p.test(text));
  return pi || dshOverflowText(text);
}
function isQuota(detail: string): boolean {
  return /\binsufficient[\s_-]+(?:quota|balance|credits?)\b/i.test(detail) || /\b(?:quota|usage[\s_-]+limit)[\s_-]+(?:exceeded|exhausted|reached)\b/i.test(detail)
    || /\bexceed(?:ed|s)?[\s_-]+(?:(?:your|the)[\s_-]+)?(?:current[\s_-]+)?quota\b/i.test(detail) || /\b(?:balance|credits?)[\s_-]+(?:exhausted|depleted)\b/i.test(detail)
    || /\bout[\s_-]+of[\s_-]+(?:credits?|budget)\b/i.test(detail);
}

/** The answer of an HTTP error (no stream). pi-ai's error text: the SDK's message when it carries the body, else
 * `<status>: <body>`; only its code matters here (retry, compaction or end). */
export function httpFailure(status: number, body: string): Answer {
  const message = `${status}: ${body}`;
  return {
    blocks: [], text: "", reasoning: "", reasoningField: null, toolCalls: [], finishReason: null, usage: null, stopReason: "error",
    failure: { code: isOverflowText(message) ? "CONTEXT_WINDOW_EXCEEDED" : classify(message), message },
  };
}

/** Parse a streamed body into pi-ai's view of the answer, then dsh's verdict. */
export function parseStream(body: string, window = 1_000_000): Answer {
  const out: Answer = { blocks: [], text: "", reasoning: "", reasoningField: null, toolCalls: [], finishReason: null, usage: null, failure: null, stopReason: "pending" };
  let textBlock: { type: "text"; text: string } | null = null;
  let thinkingBlock: { type: "thinking"; thinking: string; field: string } | null = null;
  const byIndex = new Map<number, { id: string; name: string; rawArgs: string; index: number }>();
  const byId = new Map<string, { id: string; name: string; rawArgs: string; index: number }>();
  let hasFinish = false;
  let error: string | null = null;
  for (const data of sseData(body)) {
    if (data.startsWith("[DONE]")) break;
    let chunk: Obj;
    try {
      chunk = JSON.parse(data) as Obj;
    } catch (e) {
      error = e instanceof Error ? e.message : String(e);
      break;
    }
    if (chunk && typeof chunk === "object" && chunk.error) {
      error = typeof chunk.error?.message === "string" ? chunk.error.message : JSON.stringify(chunk.error);
      break;
    }
    if (!chunk || typeof chunk !== "object") continue;
    const choice = (Array.isArray(chunk.choices) ? chunk.choices[0] : undefined) as Obj | undefined;
    const u = (chunk.usage ?? (choice ? choice.usage : undefined)) as Obj | undefined;
    if (u) {
      const details = (u.prompt_tokens_details ?? {}) as Obj;
      out.usage = {
        prompt_tokens: Number(u.prompt_tokens || 0), completion_tokens: Number(u.completion_tokens || 0),
        cached_tokens: Number(details.cached_tokens ?? u.prompt_cache_hit_tokens ?? u.cached_tokens ?? 0),
        cache_write_tokens: Number(details.cache_write_tokens || 0),
      };
    }
    if (!choice) continue;
    if (choice.finish_reason) {
      out.finishReason = String(choice.finish_reason);
      const r = out.finishReason;
      out.stopReason = r === "stop" || r === "end" ? "stop" : r === "length" ? "length" : r === "function_call" || r === "tool_calls" ? "toolUse" : "error";
      if (out.stopReason === "error") error = `Provider finish_reason: ${r}`;
      hasFinish = true;
    }
    const delta = choice.delta as Obj | undefined;
    if (!delta) continue;
    for (const field of REASONING_FIELDS) {
      const v = delta[field];
      if (typeof v === "string" && v.length > 0) {
        if (!thinkingBlock) {
          thinkingBlock = { type: "thinking", thinking: "", field };
          out.blocks.push(thinkingBlock);
        }
        thinkingBlock.thinking += v;
        break;
      }
    }
    if (delta.content !== null && delta.content !== undefined && String(delta.content).length > 0) {
      if (!textBlock) {
        textBlock = { type: "text", text: "" };
        out.blocks.push(textBlock);
      }
      textBlock.text += delta.content;
    }
    for (const tc of Array.isArray(delta.tool_calls) ? (delta.tool_calls as Obj[]) : []) {
      const index = typeof tc.index === "number" ? tc.index : undefined;
      let slot = index !== undefined ? byIndex.get(index) : undefined;
      if (!slot && tc.id) slot = byId.get(tc.id);
      if (!slot) {
        slot = { id: tc.id || "", name: tc.function?.name ?? "", rawArgs: "", index: out.blocks.length };
        out.blocks.push({ type: "toolCall", index: byIndex.size + byId.size });
        if (index !== undefined) byIndex.set(index, slot);
        if (tc.id) byId.set(tc.id, slot);
        (out as any)._calls = [...((out as any)._calls ?? []), slot];
      }
      if (tc.id) byId.set(tc.id, slot);
      if (!slot.id && tc.id) slot.id = tc.id;
      const name = tc.function?.name;
      if (!slot.name && name) slot.name = name;
      if (tc.function?.arguments) slot.rawArgs += tc.function.arguments;
    }
  }
  if (!error && !hasFinish) error = "Stream ended without finish_reason";
  const calls = ((out as any)._calls ?? []) as { id: string; name: string; rawArgs: string }[];
  delete (out as any)._calls;
  let argumentsError: string | undefined;
  for (const c of calls) {
    const parsed = parseToolCallArguments(c.rawArgs);
    if (parsed.argumentsError !== undefined) argumentsError ??= `Tool call "${c.name}": ${parsed.argumentsError}`;
    out.toolCalls.push({ id: c.id, name: c.name, rawArgs: c.rawArgs, args: parsed.args, ...(parsed.argumentsError !== undefined && { argumentsError: parsed.argumentsError }) });
  }
  out.text = textBlock?.text ?? "";
  out.reasoning = thinkingBlock?.thinking ?? "";
  out.reasoningField = thinkingBlock?.field ?? null;
  if (error) {
    out.stopReason = "error";
    out.failure = { code: isOverflowText(error) ? "CONTEXT_WINDOW_EXCEEDED" : classify(error), message: error };
    return out;
  }
  // dsh-llm-pi-ai toStreamChunks / mapStopReason (usage-based overflow: pi-ai's isContextOverflow with dsh's window)
  const input = out.usage ? out.usage.prompt_tokens - out.usage.cache_write_tokens : 0;
  if (argumentsError !== undefined && out.stopReason !== "length") {
    out.failure = { code: "MALFORMED_RESPONSE", message: argumentsError };
  } else if (window && ((out.stopReason === "stop" && input > window) || (out.stopReason === "length" && out.usage?.completion_tokens === 0 && input >= window * 0.99))) {
    out.failure = { code: "CONTEXT_WINDOW_EXCEEDED", message: "pi-ai detected context overflow" };
  } else if (out.stopReason === "stop" && out.blocks.length === 0) {
    out.failure = { code: "EMPTY_RESPONSE", message: `model returned a completed response with no content` };
  }
  return out;
}

// ---------- user messages: dsh-* wrappers become messages of their own ----------

const WRAPPER = /(^|\n\n)<hook event="[a-z_]+" id="(dsh-[a-zA-Z0-9_.-]+)" decision="[a-z_]+">([\s\S]*?)<\/hook>(?=\n\n|$)/g;

export interface Segment { kind: string; text: string }

/** A user message of the neutral request, split where a dsh-* hook wrapper starts (at the start or after "\n\n") and
 * ends (at the end or before "\n\n"): the user's own text (kind "user") and each wrapper's text, unwrapped (§9.2's one
 * escape undone). */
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

/** The wrapper the wire splits out again, for texts a binding writes itself (a compaction's checkpoint). */
export function wrapSegment(id: string, text: string, event = "pre_request", decision = "replace_context"): string {
  return `<hook event="${event}" id="${id}" decision="${decision}">${text.replaceAll("</hook>", "&lt;/hook>")}</hook>`;
}

// ---------- the body ----------

const est = (chars: number) => Math.ceil(chars / 3.5);

/** clampMaxTokensToContext (pi-ai ≥1.5.1): margin max(4096, 15% of input), at least 32768 of room when it fits. */
export function clampMaxTokens(cfg: WireConfig, input: number): number {
  const { contextWindow, maxTokens } = cfg;
  if (contextWindow <= 0) return Math.max(1, maxTokens);
  const margin = Math.max(4096, Math.ceil(input * 0.15));
  let room = contextWindow - input - margin;
  if (room < 32768) room = Math.min(32768, contextWindow - input - 4096);
  return Math.min(maxTokens, Math.max(1, room));
}

/** Strip lone surrogates as pi-ai's sanitizeSurrogates does. */
function sanitize(text: string): string {
  return text.replace(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g, "");
}

export interface BodyOptions {
  /** max tokens for this request: the main route's (128,000 by default), the title's 4,096, the summary's 65,536. */
  maxTokens?: number;
  /** effort for this request (the title's first supported effort). */
  effort?: string | null;
}

/** The adapter: the neutral request plus the answers so far, to dsh's request body. One per run (main, title). */
export class DshWire {
  readonly answers: Answer[] = [];
  constructor(readonly cfg: WireConfig) {}

  /** The field an assistant message's reasoning streamed in (dsh's replay state keeps it per reply). */
  private fieldFor(text: string, reasoning: string): string {
    const a = this.answers.find((x) => x.reasoning === reasoning && x.text === text) ?? this.answers.find((x) => x.reasoning === reasoning);
    return a?.reasoningField ?? "reasoning_content";
  }

  body(request: Request, opts: BodyOptions = {}): Obj {
    const tools = request.tools.map((t) => ({ type: "function", function: { name: t.name, description: t.description, parameters: t.input } }));
    const messages: Obj[] = [{ role: "system", content: sanitize(request.system) }];
    // pi-ai's estimate: the initial system message (prompt + the tools as {name, description, parameters}), then
    // every message at chars/3.5, rounded up per message; dsh gives every replayed reply zero usage.
    const piTools = request.tools.map((t) => ({ name: t.name, description: t.description, parameters: t.input }));
    let estimate = est(request.system.length) + (piTools.length > 0 ? est(JSON.stringify(piTools).length) : 0);
    for (const m of request.messages) {
      if (m.role === "user") {
        for (const s of segments(m.text)) {
          messages.push({ role: "user", content: sanitize(s.text) });
          estimate += est(s.text.length);
        }
      } else if (m.role === "assistant") {
        const msg: Obj = { role: "assistant", content: null };
        const text = m.text;
        const reasoning = m.reasoning ?? "";
        if (reasoning.trim().length > 0) {
          if (text.trim().length > 0) msg.content = sanitize(text);
          msg[this.fieldFor(text, reasoning)] = reasoning;
        } else if (text.trim().length > 0) msg.content = sanitize(text);
        if (m.tool_calls.length > 0) {
          msg.tool_calls = m.tool_calls.map((c) => ({ id: c.call_id, type: "function", function: { name: c.tool, arguments: argsText(c) } }));
        }
        if ((msg.content !== null && msg.content.length > 0) || msg.tool_calls) messages.push(msg);
        const chars = text.length + reasoning.length + m.tool_calls.reduce((n, c) => n + c.tool.length + argsText(c).length, 0);
        estimate += est(chars);
      } else if (m.role === "tool") {
        const raw = m.text.length > 0 ? m.text : "(no output)";
        messages.push({ role: "tool", content: sanitize(raw.trim().length > 0 ? raw : "(no tool output)"), tool_call_id: m.call_id });
        estimate += est(raw.length);
      }
    }
    const body: Obj = {
      model: this.cfg.model,
      messages,
      stream: true,
      stream_options: { include_usage: true },
      store: false,
      max_completion_tokens: clampMaxTokens({ ...this.cfg, maxTokens: opts.maxTokens ?? this.cfg.maxTokens }, estimate),
    };
    if (tools.length > 0) body.tools = tools;
    const effort = opts.effort === undefined ? this.cfg.effort : opts.effort;
    if (effort) body.reasoning_effort = effort;
    return body;
  }
}

/** The engine's view of an answer (spec §14 model response). Arguments are pi-ai's parse (with its JSON repair),
 * which dsh stores as JSON.stringify of the parsed object: Fausth's `model_order` text of `args` (no `raw`). */
export function toFausth(a: Answer): Obj {
  const out: Obj = { text: a.text };
  if (a.toolCalls.length > 0) out.tool_calls = a.toolCalls.map((c) => ({ tool: c.name, call_id: c.id, args: c.args }));
  if (a.reasoning) out.reasoning = a.reasoning;
  if (a.usage) out.usage = { ...a.usage };
  if (typeof a.finishReason === "string") out.finish = a.finishReason;
  if (a.failure) out.failure = `${a.failure.code}: ${a.failure.message}`;
  return out;
}
