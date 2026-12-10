// MiniMax Code (mcode) 0.7.10's Chat Completions wire, as a host adapter for Fausth's neutral request (spec §9).
// mcode's agent loop is pi's: its custom `openai-completions` provider is pi-ai's (bundled in
// chunks/chunk-S4BFTQBS.js of the npm package, its JSON parsing in chunks/chunk-RJFP72G2.js), the HTTP call the
// OpenAI JS SDK 6.26.0's. This file ports what mcode and pi-ai do between the conversation and the bytes for a custom
// provider at an unknown base URL (pi-ai's compat detection: developer role, `store: false`,
// `max_completion_tokens`, `reasoning_effort`, `strict: false` on every tool, usage in the stream):
// - pi-ai: the body's keys and order (fe), the message conversion (Re: the system prompt as `developer`, user content
//   as given, assistant text only when not blank, reasoning sent back under the field it streamed in, `null` content
//   with tool calls, tool results as text or "(see attached image)", lone surrogates dropped), the stream reader (le:
//   reasoning fields, one text and one thinking block, tool calls by index or id, finish reasons, usage) and
//   parseStreamingJson (the argument text parsed with JSON repair, partial-JSON completion of truncated text and
//   unsafe integers kept as their digits): the parsed object is what goes back, as JSON.stringify of it;
// - mcode: which user messages are strings (the deferred-tool catalog, a runaway-guard reminder) and which are text
//   parts (the task, notices, todo reminders, everything a compaction writes), the token-count probe body, and its
//   reading of a failed attempt (pre-output failures are retried with the same request, others end the run).
// MIT License: pi-ai (c) 2025 Mario Zechner; MiniMax Code (c) 2026 MiniMax Code.
import { argsText, type Request } from "#fausth/render.js";

type Obj = Record<string, any>;
const REASONING_FIELDS = ["reasoning_content", "reasoning", "reasoning_text"] as const;

export interface Usage { prompt_tokens: number; completion_tokens: number; cached_tokens: number; cache_write_tokens: number }

/** One model answer as pi-ai's stream reader leaves it, with mcode's reading of a failure. */
export interface Answer {
  text: string;
  reasoning: string;
  reasoningField: string | null;
  toolCalls: { id: string; name: string; rawArgs: string; args: unknown }[];
  finishReason: string | null;
  usage: Usage | null;
  /** pi-ai's stop reason: stop, length, toolUse, error. */
  stopReason: string;
  /** Text, reasoning or a tool call arrived ("committed output": mcode's retry layer never re-sends after that). */
  committed: boolean;
  /** null: a usable reply. `retry`: a failure before any output (HTTP error, error frame, broken stream, empty reply),
   * which mcode's BYOK retry policy sends again; `end`: a failure after output, which ends mcode's run. */
  failure: { kind: "retry" | "end"; message: string } | null;
}

export interface WireConfig {
  model: string;
  /** reasoning_effort: "high" with the wrapper's thinking.defaultEffort, "medium" as Harbor's config leaves it. */
  effort: string | null;
  /** max_completion_tokens: the custom model's default output limit (16,384; NOTES.md gap 12). */
  maxTokens: number;
}

// ---------- parseStreamingJson (pi-ai utils/json-parse.ts, with the partial-json package) ----------

const VALID_ESCAPES = new Set(['"', "\\", "/", "b", "f", "n", "r", "t", "u"]);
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

/** pi-ai's repairJson: raw control characters inside strings escaped, backslashes before invalid escapes doubled. */
export function repairJson(t: string): string {
  let out = "";
  let inString = false;
  for (let e = 0; e < t.length; e++) {
    const n = t[e]!;
    if (!inString) {
      out += n;
      if (n === '"') inString = true;
      continue;
    }
    if (n === '"') {
      out += n;
      inString = false;
      continue;
    }
    if (n === "\\") {
      const next = t[e + 1];
      if (next === undefined) {
        out += "\\\\";
        continue;
      }
      if (next === "u") {
        const digits = t.slice(e + 2, e + 6);
        if (/^[0-9a-fA-F]{4}$/.test(digits)) {
          out += `\\u${digits}`;
          e += 5;
          continue;
        }
      }
      if (VALID_ESCAPES.has(next)) {
        out += `\\${next}`;
        e += 1;
        continue;
      }
      out += "\\\\";
      continue;
    }
    const cp = n.codePointAt(0)!;
    out += cp >= 0 && cp <= 31 ? escapeControl(n) : n;
  }
  return out;
}

const SAFE_DIGITS = /^-?(?:0|[1-9]\d*)$/;
/** The reviver: an integer beyond 2^53 keeps its digits as a string (JSON.parse source text access). */
const keepBigIntegers = (_k: string, v: unknown, ctx?: { source?: string }) =>
  typeof v === "number" && !Number.isSafeInteger(v) && typeof ctx?.source === "string" && SAFE_DIGITS.test(ctx.source) ? ctx.source : v;

function parseWithRepair(t: string): unknown {
  try {
    return JSON.parse(t, keepBigIntegers as any);
  } catch (error) {
    const repaired = repairJson(t);
    if (repaired !== t) return JSON.parse(repaired, keepBigIntegers as any);
    throw error;
  }
}

class PartialJSON extends Error {}
class MalformedJSON extends Error {}

/** partial-json's parse with Allow.ALL: completes truncated strings, numbers, objects and arrays. */
function partialParse(input: string): unknown {
  if (typeof input !== "string") throw new TypeError(`expecting str, got ${typeof input}`);
  if (!input.trim()) throw new Error(`${input} is empty`);
  const t = input.trim();
  const i = t.length;
  let e = 0;
  const partial = (s: string): never => { throw new PartialJSON(`${s} at position ${e}`); };
  const malformed = (s: string): never => { throw new MalformedJSON(`${s} at position ${e}`); };
  const skip = () => { while (e < i && " \n\r\t".includes(t[e]!)) e++; };
  const value = (): unknown => {
    skip();
    if (e >= i) partial("Unexpected end of input");
    if (t[e] === '"') return str();
    if (t[e] === "{") return obj();
    if (t[e] === "[") return arr();
    if (t.substring(e, e + 4) === "null" || (i - e < 4 && "null".startsWith(t.substring(e)))) { e += 4; return null; }
    if (t.substring(e, e + 4) === "true" || (i - e < 4 && "true".startsWith(t.substring(e)))) { e += 4; return true; }
    if (t.substring(e, e + 5) === "false" || (i - e < 5 && "false".startsWith(t.substring(e)))) { e += 5; return false; }
    if (t.substring(e, e + 8) === "Infinity" || (i - e < 8 && "Infinity".startsWith(t.substring(e)))) { e += 8; return Infinity; }
    if (t.substring(e, e + 9) === "-Infinity" || (1 < i - e && i - e < 9 && "-Infinity".startsWith(t.substring(e)))) { e += 9; return -Infinity; }
    if (t.substring(e, e + 3) === "NaN" || (i - e < 3 && "NaN".startsWith(t.substring(e)))) { e += 3; return NaN; }
    return num();
  };
  const str = (): unknown => {
    const s = e;
    let f = false;
    for (e++; e < i && (t[e] !== '"' || (f && t[e - 1] === "\\"));) { f = t[e] === "\\" ? !f : false; e++; }
    if (t.charAt(e) === '"') {
      try {
        return JSON.parse(t.substring(s, ++e - Number(f)));
      } catch (l) {
        malformed(String(l));
      }
    } else {
      try {
        return JSON.parse(t.substring(s, e - Number(f)) + '"');
      } catch {
        return JSON.parse(t.substring(s, t.lastIndexOf("\\")) + '"');
      }
    }
    return partial("Unterminated string literal");
  };
  const obj = (): unknown => {
    e++;
    skip();
    const out: Obj = {};
    try {
      while (t[e] !== "}") {
        skip();
        if (e >= i) return out;
        const key = str() as string;
        skip();
        e++;
        try {
          out[key] = value();
        } catch {
          return out;
        }
        skip();
        if (t[e] === ",") e++;
      }
    } catch {
      return out;
    }
    e++;
    return out;
  };
  const arr = (): unknown => {
    e++;
    const out: unknown[] = [];
    try {
      while (t[e] !== "]") {
        out.push(value());
        skip();
        if (t[e] === ",") e++;
      }
    } catch {
      return out;
    }
    e++;
    return out;
  };
  const num = (): unknown => {
    if (e === 0) {
      if (t === "-") malformed("Not sure what '-' is");
      try {
        return JSON.parse(t);
      } catch (f) {
        try {
          return JSON.parse(t.substring(0, t.lastIndexOf("e")));
        } catch { /* below */ }
        malformed(String(f));
      }
    }
    const s = e;
    if (t[e] === "-") e++;
    while (t[e] && ",]}".indexOf(t[e]!) === -1) e++;
    try {
      return JSON.parse(t.substring(s, e));
    } catch {
      if (t.substring(s, e) === "-") partial("Not sure what '-' is");
      try {
        return JSON.parse(t.substring(s, t.lastIndexOf("e")));
      } catch (l) {
        return malformed(String(l));
      }
    }
  };
  return value();
}

/** pi-ai's parseStreamingJson: `{}` for blank text, else JSON (repaired), else partial-JSON completion, else `{}`. */
export function parseStreamingJson(t: string): unknown {
  if (!t || t.trim() === "") return {};
  try {
    return parseWithRepair(t);
  } catch {
    try {
      return partialParse(t) ?? {};
    } catch {
      try {
        return partialParse(repairJson(t)) ?? {};
      } catch {
        return {};
      }
    }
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

function stopReasonOf(r: string): { stopReason: string; error?: string } {
  switch (r) {
    case "stop":
    case "end": return { stopReason: "stop" };
    case "length": return { stopReason: "length" };
    case "function_call":
    case "tool_calls": return { stopReason: "toolUse" };
    default: return { stopReason: "error", error: `Provider finish_reason: ${r}` };
  }
}

/** The answer of an HTTP error: a failure before any output, which mcode's BYOK policy retries. */
export function httpFailure(status: number, body: string): Answer {
  return {
    text: "", reasoning: "", reasoningField: null, toolCalls: [], finishReason: null, usage: null, stopReason: "error",
    committed: false, failure: { kind: "retry", message: `${status}: ${body}` },
  };
}

/** Parse a streamed body into pi-ai's view of the answer, then mcode's reading of it. */
export function parseStream(body: string): Answer {
  const out: Answer = { text: "", reasoning: "", reasoningField: null, toolCalls: [], finishReason: null, usage: null, stopReason: "stop", committed: false, failure: null };
  let text: string | null = null;
  let thinking: { text: string; field: string } | null = null;
  type Slot = { id: string; name: string; rawArgs: string; streamIndex?: number };
  const slots: Slot[] = [];
  const byIndex = new Map<number, Slot>();
  const byId = new Map<string, Slot>();
  let last: Slot | undefined;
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
      // the OpenAI SDK throws an APIError for an `error` event
      error = typeof chunk.error?.message === "string" ? chunk.error.message : JSON.stringify(chunk.error);
      break;
    }
    if (!chunk || typeof chunk !== "object") continue;
    const usage = (u: Obj) => {
      const details = (u.prompt_tokens_details ?? {}) as Obj;
      out.usage = {
        prompt_tokens: Number(u.prompt_tokens || 0), completion_tokens: Number(u.completion_tokens || 0),
        cached_tokens: Number(details.cached_tokens ?? u.prompt_cache_hit_tokens ?? 0),
        cache_write_tokens: Number(details.cache_write_tokens || 0),
      };
    };
    if (chunk.usage) usage(chunk.usage as Obj);
    const choice = (Array.isArray(chunk.choices) ? chunk.choices[0] : undefined) as Obj | undefined;
    if (!choice) continue;
    if (!chunk.usage && choice.usage) usage(choice.usage as Obj);
    if (choice.finish_reason) {
      out.finishReason = String(choice.finish_reason);
      const r = stopReasonOf(out.finishReason);
      out.stopReason = r.stopReason;
      if (r.error) error = r.error;
      hasFinish = true;
    }
    const delta = choice.delta as Obj | undefined;
    if (!delta) continue;
    if (delta.content !== null && delta.content !== undefined && delta.content.length > 0) {
      text = (text ?? "") + delta.content;
      out.committed = true;
    }
    for (const field of REASONING_FIELDS) {
      const v = delta[field];
      if (typeof v === "string" && v.length > 0) {
        thinking ??= { text: "", field };
        thinking.text += v;
        out.committed = true;
        break;
      }
    }
    for (const tc of Array.isArray(delta.tool_calls) ? (delta.tool_calls as Obj[]) : []) {
      const f = typeof tc.index === "number" ? tc.index : undefined;
      let d = f !== undefined ? byIndex.get(f) : undefined;
      if (!d && tc.id) d = byId.get(tc.id);
      if (!d && f === undefined && !tc.id && last) d = last;
      if (!d) {
        d = { id: tc.id || "", name: tc.function?.name || "", rawArgs: "", streamIndex: f };
        if (f !== undefined) byIndex.set(f, d);
        if (tc.id) byId.set(tc.id, d);
        slots.push(d);
        out.committed = true;
      }
      if (f !== undefined && d.streamIndex === undefined) {
        d.streamIndex = f;
        byIndex.set(f, d);
      }
      if (tc.id) byId.set(tc.id, d);
      last = d;
      if (!d.id && tc.id) {
        d.id = tc.id;
        byId.set(tc.id, d);
      }
      if (!d.name && tc.function?.name) d.name = tc.function.name;
      if (tc.function?.arguments) d.rawArgs += tc.function.arguments;
    }
  }
  out.text = text ?? "";
  out.reasoning = thinking?.text ?? "";
  out.reasoningField = thinking?.field ?? null;
  out.toolCalls = slots.map((s) => ({ id: s.id, name: s.name, rawArgs: s.rawArgs, args: parseStreamingJson(s.rawArgs) }));
  if (!error && !hasFinish) error = "Stream ended without finish_reason";
  if (error) {
    out.stopReason = "error";
    out.failure = { kind: out.committed ? "end" : "retry", message: error };
  } else if (!out.committed) {
    // a completed reply with no text, reasoning or call: mcode sends the request again (observed, s4)
    out.failure = { kind: "retry", message: "empty response" };
  }
  return out;
}

// ---------- the body ----------

/** Strip lone surrogates as pi-ai's sanitizeSurrogates does. */
function sanitize(text: string): string {
  return text.replace(/[\uD800-\uDBFF](?![\uDC00-\uDFFF])|(?<![\uD800-\uDBFF])[\uDC00-\uDFFF]/g, "");
}

/** The texts that tell user messages apart (from the harness file: hooks mcode-steps and mcode-compact). */
export interface MessageRules {
  /** A conversation user message mcode sends as a plain string (its runaway guard's steer messages). */
  isString(text: string): boolean;
}

/** The adapter: the neutral request plus the answers so far, to mcode's request body. */
export class McodeWire {
  readonly answers: Answer[] = [];
  constructor(readonly cfg: WireConfig, readonly rules: MessageRules) {}

  /** The field an assistant message's reasoning streamed in (pi-ai keeps it per reply as the thinking signature). */
  private fieldFor(text: string, reasoning: string): string {
    const a = this.answers.find((x) => x.reasoning === reasoning && x.text === text) ?? this.answers.find((x) => x.reasoning === reasoning);
    return a?.reasoningField ?? "reasoning_content";
  }

  messages(request: Request, extra: string[] = []): Obj[] {
    const out: Obj[] = [{ role: "developer", content: sanitize(request.system) }];
    for (const m of request.messages) {
      if (m.role === "user") {
        if (m.parts || this.rules.isString(m.text)) out.push({ role: "user", content: sanitize(m.text) });
        else out.push({ role: "user", content: [{ type: "text", text: sanitize(m.text) }] });
      } else if (m.role === "assistant") {
        const msg: Obj = { role: "assistant", content: null };
        const text = m.text.trim().length > 0 ? sanitize(m.text) : "";
        const reasoning = m.reasoning ?? "";
        if (reasoning.trim().length > 0) {
          if (text.length > 0) msg.content = text;
          msg[this.fieldFor(m.text, reasoning)] = reasoning;
        } else if (text.length > 0) msg.content = text;
        if (m.tool_calls.length > 0) {
          msg.tool_calls = m.tool_calls.map((c) => ({ id: c.call_id, type: "function", function: { name: c.tool, arguments: argsText(c) } }));
        }
        const c = msg.content as string | null;
        if (!(c != null && c.length > 0) && !msg.tool_calls) continue;
        out.push(msg);
      } else if (m.role === "tool") {
        out.push({ role: "tool", content: sanitize(m.text.length > 0 ? m.text : "(see attached image)"), tool_call_id: m.call_id });
      }
    }
    for (const t of extra) out.push({ role: "user", content: [{ type: "text", text: sanitize(t) }] });
    return out;
  }

  /** The request body. `extra`: user messages after the conversation (the checkpoint instruction). */
  body(request: Request, extra: string[] = []): Obj {
    const messages = this.messages(request, extra);
    const body: Obj = {
      model: this.cfg.model,
      messages,
      stream: true,
      stream_options: { include_usage: true },
      store: false,
      max_completion_tokens: this.cfg.maxTokens,
    };
    if (request.tools.length > 0) {
      // pi-ai adds `strict: false` (compat supportsStrictMode, true for an unknown base URL)
      body.tools = request.tools.map((t) => ({ type: "function", function: { name: t.name, description: t.description, parameters: t.input, strict: false } }));
    } else if (messages.some((m) => m.role === "tool" || (m.role === "assistant" && m.tool_calls))) body.tools = [];
    if (this.cfg.effort) body.reasoning_effort = this.cfg.effort;
    return body;
  }
}

/** The token-count probe mcode sends once per process before its first step: an OpenAI Responses `input_tokens`
 * count of the system prompt and a one-character user turn, `POST {base}/responses/input_tokens`. */
export function probeBody(model: string, system: string): Obj {
  return { model, input: [{ role: "developer", content: system }, { role: "user", content: [{ type: "input_text", text: "." }] }] };
}

/** The engine's view of an answer (spec §14 model response). Arguments are pi-ai's parse (repaired, completed),
 * which mcode stores and writes back as JSON.stringify of the parsed value: Fausth's `model_order` text of `args`
 * (no `raw`, NOTES.md gap 8). */
export function toFausth(a: Answer): Obj {
  const out: Obj = { text: a.text };
  if (a.toolCalls.length > 0) out.tool_calls = a.toolCalls.map((c) => ({ tool: c.name, call_id: c.id, args: c.args }));
  if (a.reasoning) out.reasoning = a.reasoning;
  if (a.usage) out.usage = { ...a.usage };
  if (typeof a.finishReason === "string") out.finish = a.finishReason;
  if (a.failure) out.failure = `${a.failure.kind}: ${a.failure.message}`;
  return out;
}

export { argsText };
