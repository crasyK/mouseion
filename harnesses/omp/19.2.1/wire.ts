// omp 19.2.1's Chat Completions wire, as a host adapter for Fausth's neutral request (spec 0.7.2 §9).
// Follows oh-my-pi's packages/ai/src/providers/openai-completions.ts (buildParams, convertMessages, convertTools and
// the stream reader streamOpenAICompletionsOnce, for a custom `openai-completions` provider without compat overrides),
// utils/tool-call-arguments.ts and packages/agent/src/output-budget.ts. MIT: Copyright (c) 2025 Mario Zechner;
// Copyright (c) 2025-2026 Can Bölük; Copyright (c) 2026 Stencil Labs, Inc. (notice in NOTES.md).
//
// What pi 1.5.2's wire (../../pi/1.5.2/wire.ts) gave this file: the stream reader's lineage (reasoning under the
// first non-empty of reasoning_content / reasoning / reasoning_text, tool-call deltas merged by index, the usage
// chunk), reasoning sent back under the field it streamed in (omp: only to a local base URL, `localBaseUrl`), user content as text parts, provider call ids kept.
// What omp changed: the key order (tools before max_completion_tokens, tool_choice between them), `content: ""`
// instead of null, blank text parts and blank user messages left out, every text made well-formed (lone surrogates
// become U+FFFD), JSON repair (vendor/json-parse.ts, omp's own relaxed parser) with its error message, the output
// cap fitted near the window end from a local token count, string user content in title and card requests.
// Host-side work left here (no spec concept): the first user message's two parts (the date/cwd context message
// joined with the task, NOTES.md gap 3), the body's key order and fixed members, the output cap.
import { argsText, type Message, type Request } from "#fausth/render.js";
import { parseJsonWithRepair } from "./vendor/json-parse.js";

type Obj = Record<string, any>;
const wellFormed = (s: string) => (s as any).toWellFormed() as string;
const REASONING_FIELDS = ["reasoning_content", "reasoning", "reasoning_text"] as const;

export interface Usage { prompt_tokens: number; completion_tokens: number; total_tokens: number }

export interface Call { id: string; name: string; rawArgs: string; args?: unknown; parseError?: string }

/** One model answer as omp keeps it. */
export interface Answer {
  text: string;
  reasoning: string;
  reasoningField: string | null;
  toolCalls: Call[];
  finishReason: string | null;
  usage: Usage | null;
  /** The request failed (HTTP status) or the stream ended before a finish_reason ("stream_cut"). */
  failure?: { code: string; status: number; message: string };
}

export interface WireConfig {
  model: string;
  effort: string;
  contextWindow: number;
  maxTokens: number;
  /** omp sends earlier replies' reasoning back (compat `replayReasoningContent`) only for a local backend: see
   * `localBaseUrl`. Otherwise (KIT's glm on a non-local URL: no zai host, no `requires*` flag) it drops it. */
  replayReasoning: boolean;
}

/** hasLocalLoopbackBaseUrl (packages/catalog/src/compat/resolve.ts), which sets `replayReasoningContent` for the
 * provider `kit` (not in omp's local or proxy provider lists): the base URL's host is `localhost`, `127.0.0.1`,
 * `0.0.0.0`, `::1`, in 10/8, 192.168/16, 172.16/12 or ends in `.local`; exact strings, so 127.0.0.2 or a Tailscale
 * 100.x address is not local. */
export function localBaseUrl(hostname: string): boolean {
  let h = hostname.toLowerCase();
  if (h.endsWith(".")) h = h.slice(0, -1);
  if (["localhost", "127.0.0.1", "0.0.0.0", "::1", "[::1]"].includes(h)) return true;
  if (h.startsWith("10.") || h.startsWith("192.168.")) return true;
  if (/^172\.(1[6-9]|2[0-9]|3[01])\./.test(h)) return true;
  return h.endsWith(".local");
}

/** omp's retries on a failed request (retry.maxRetries 10, base 500 ms doubling, max 300 s; AIError.retriable):
 * transport failures, 408, 429 and 5xx. A 400 and other 4xx end the run. */
export const MAX_HTTP_RETRIES = 10;
export const isRetryable = (f: Answer["failure"]) =>
  f !== undefined && f.code !== "stream_cut" && (f.status === 0 || f.status === 408 || f.status === 429 || f.status >= 500);

/** The final parse of a call's argument text (parseToolCallArguments): `{}` for blank text, else JSON.parse, else
 * omp's relaxed parser (repairs trailing commas, single quotes, raw control characters, ...); unrepairable text keeps
 * the parser's message. */
export function parseArguments(raw: string): { args?: unknown; parseError?: string } {
  if (!raw.trim()) return { args: {} };
  try {
    return { args: parseJsonWithRepair(raw) };
  } catch (e) {
    return { parseError: e instanceof Error ? e.message : String(e) };
  }
}

/** Longest raw argument text kept in the parse-error diagnostic (INVALID_ARGUMENTS_RAW_LIMIT). */
const RAW_LIMIT = 512;
export function boundRaw(raw: string): string {
  if (raw.length <= RAW_LIMIT) return raw;
  return `${raw.slice(0, RAW_LIMIT)}… [truncated ${raw.length - RAW_LIMIT} chars]`;
}

/** invalidToolCallArguments: what omp stores, and sends back, as the arguments of a call whose text didn't parse. */
export const diagnostic = (raw: string, parseError: string) => ({ __parseError: parseError, __rawJson: boundRaw(raw) });

/** Parse a server-sent-events body into omp's view of the answer (the main path of streamOpenAICompletionsOnce). */
export function parseStream(body: string): Answer {
  const out: Answer = { text: "", reasoning: "", reasoningField: null, toolCalls: [], finishReason: null, usage: null };
  const byIndex = new Map<number, { id: string; name: string; rawArgs: string }>();
  for (const line of body.split("\n")) {
    const l = line.trim();
    if (!l.startsWith("data:")) continue;
    const data = l.slice(5).trim();
    if (data === "[DONE]" || data === "") continue;
    let chunk: Obj;
    try {
      chunk = JSON.parse(data) as Obj;
    } catch {
      continue;
    }
    const choice = (Array.isArray(chunk.choices) ? chunk.choices[0] : undefined) as Obj | undefined;
    const u = (chunk.usage ?? choice?.usage) as Obj | undefined;
    if (u) {
      const prompt = Number(u.prompt_tokens ?? 0);
      const completion = Number(u.completion_tokens ?? 0);
      out.usage = { prompt_tokens: prompt, completion_tokens: completion, total_tokens: Number(u.total_tokens ?? prompt + completion) };
    }
    if (!choice) continue;
    if (typeof choice.finish_reason === "string" && choice.finish_reason) out.finishReason = choice.finish_reason;
    const delta = (choice.delta ?? {}) as Obj;
    for (const field of REASONING_FIELDS) {
      const v = delta[field];
      if (typeof v === "string" && v.length > 0) {
        out.reasoningField ??= field;
        out.reasoning += v;
        break;
      }
    }
    if (typeof delta.content === "string") out.text += delta.content;
    for (const tc of Array.isArray(delta.tool_calls) ? (delta.tool_calls as Obj[]) : []) {
      const index = Number(tc.index ?? 0);
      const slot = byIndex.get(index) ?? { id: "", name: "", rawArgs: "" };
      byIndex.set(index, slot);
      if (!slot.id && typeof tc.id === "string") slot.id = tc.id;
      const f = (tc.function ?? {}) as Obj;
      if (!slot.name && typeof f.name === "string") slot.name = f.name;
      if (typeof f.arguments === "string") slot.rawArgs += f.arguments;
    }
  }
  for (const [, s] of [...byIndex.entries()].sort((a, b) => a[0] - b[0])) out.toolCalls.push({ ...s, ...parseArguments(s.rawArgs) });
  if (out.finishReason === null) out.failure = { code: "stream_cut", status: 200, message: "OpenAI completions stream closed before a finish_reason was received" };
  return out;
}

/** A request the endpoint refused (HTTP status other than 200). */
export function httpFailure(status: number, body: string): Answer {
  return { text: "", reasoning: "", reasoningField: null, toolCalls: [], finishReason: null, usage: null, failure: { code: `http_${status}`, status, message: body.slice(0, 500) } };
}

/** The engine's view of an answer (spec §14). Unparseable argument text goes to the engine as `malformed` with
 * omp's parse error; the pre_check hook `omp-arguments` turns it into omp's diagnostic object. */
export function toFausth(a: Answer): Obj {
  // A lone surrogate has no canonical form (spec §1): the engine gets the texts well-formed. omp sends text
  // well-formed too; reasoning goes back raw (JSON.stringify escapes it), which the wire takes from the answer.
  const out: Obj = { text: wellFormed(a.text) };
  if (a.toolCalls.length > 0) {
    out.tool_calls = a.toolCalls.map((c) => ({
      tool: c.name, call_id: c.id,
      ...(c.parseError === undefined ? { args: c.args } : { malformed: c.rawArgs, parse_error: c.parseError }),
    }));
  }
  if (a.reasoning) out.reasoning = wellFormed(a.reasoning);
  if (a.usage) out.usage = { ...a.usage };
  if (a.finishReason) out.finish = a.finishReason;
  if (a.failure) out.failure = `${a.failure.code}: ${a.failure.message}`;
  return out;
}

const blank = (s: string) => s.trim().length === 0;

export interface BodyOptions {
  /** Title and card requests: user content as a string, temperature 0, no tools, their own effort and cap. */
  title?: boolean;
  toolChoice?: "none";
  maxTokens?: number;
  effort?: string;
}

/** A local token estimate (omp counts with o200k_base in its Rust addon, NOTES.md gap 12): low and high bounds. */
const estimate = (chars: number) => ({ lo: Math.floor(chars / 6), hi: Math.ceil(chars / 2) });

/** The adapter: the neutral request plus the answers so far, to omp's request body. */
export class OmpWire {
  readonly answers: Answer[] = [];
  /** Tool-message texts the host sets in place of the engine's, by call id (NOTES.md gaps 7 and 8): omp's "Did you
   * mean" on an unknown tool, and earlier results omp prunes to a notice. */
  readonly overrides = new Map<string, string>();
  /** Answers before this index came before the latest handoff compaction: their usage no longer describes the
   * context (findRequestUsageAnchor), so they don't anchor the output cap. */
  anchorFrom = 0;
  /** The output cap of the last body: exact, or a range when the local token count decides it. */
  lastCap: { value: number; range?: [number, number] } = { value: 0 };
  constructor(readonly cfg: WireConfig) {}

  /** The answer an assistant message came from: by its first call id, else by its texts (newest first). */
  answerFor(m: Extract<Message, { role: "assistant" }>): Answer | undefined {
    const id = m.tool_calls[0]?.call_id;
    if (id !== undefined) return this.answers.findLast((a) => a.toolCalls[0]?.id === id);
    return this.answers.findLast((a) => a.toolCalls.length === 0 && wellFormed(a.text) === m.text && wellFormed(a.reasoning) === (m.reasoning ?? ""));
  }

  messages(request: Request, opts: BodyOptions = {}): Obj[] {
    const out: Obj[] = [{ role: "system", content: wellFormed(request.system) }];
    const userMsg = (texts: string[]): Obj | null => {
      if (opts.title) {
        const t = wellFormed(texts.join("\n\n"));
        return blank(t) ? null : { role: "user", content: t };
      }
      const parts = texts.map(wellFormed).filter((t) => !blank(t)).map((text) => ({ type: "text", text }));
      return parts.length === 0 ? null : { role: "user", content: parts };
    };
    let held: string[] | null = null; // a user context message (the date/cwd reminder), joined with the next user message
    const flush = () => {
      if (held) { const u = userMsg(held); if (u) out.push(u); held = null; }
    };
    for (const m of request.messages) {
      if (m.role === "user" || m.role === "system" || m.role === "developer") {
        if (m.role === "user" && m.parts) { flush(); held = [...m.parts]; continue; }
        if (m.role !== "user") { flush(); out.push({ role: "system", content: wellFormed(m.text) }); continue; }
        const texts = held ? [...held, m.text] : [m.text];
        held = null;
        const u = userMsg(texts);
        if (u) out.push(u);
      } else if (m.role === "assistant") {
        flush();
        const a = this.answerFor(m);
        const msg: Obj = { role: "assistant", content: null };
        if (!blank(m.text)) msg.content = wellFormed(m.text);
        const reasoning = a && wellFormed(a.reasoning) === m.reasoning ? a.reasoning : m.reasoning ?? "";
        const field = a?.reasoningField ?? "reasoning_content";
        if (this.cfg.replayReasoning && !blank(reasoning)) msg[field] = reasoning;
        if (m.tool_calls.length > 0) {
          msg.tool_calls = m.tool_calls.map((c) => ({ id: c.call_id, type: "function", function: { name: c.tool, arguments: argsText(c) } }));
        }
        const hasReasoning = msg[field] !== undefined;
        if (msg.content === null && (hasReasoning || msg.tool_calls)) msg.content = "";
        if (msg.content === null) continue; // nothing to send back: omp leaves the turn out
        out.push(msg);
      } else if (m.role === "tool") {
        flush();
        out.push({ role: "tool", content: wellFormed(this.overrides.get(m.call_id) ?? m.text), tool_call_id: m.call_id });
      }
    }
    flush();
    return out;
  }

  body(request: Request, opts: BodyOptions = {}): Obj {
    const messages = this.messages(request, opts);
    const body: Obj = { model: this.cfg.model, messages, stream: true, stream_options: { include_usage: true }, store: false };
    if (opts.title) body.temperature = 0;
    if (!opts.title && request.tools.length > 0) {
      body.tools = request.tools.map((t) => ({ type: "function", function: { name: t.name, description: t.description, parameters: t.input } }));
    }
    if (opts.toolChoice && body.tools) body.tool_choice = opts.toolChoice;
    const requested = opts.maxTokens ?? this.cfg.maxTokens;
    this.lastCap = opts.title ? { value: requested } : this.fitOutput(request, messages, requested);
    body.max_completion_tokens = this.lastCap.value;
    body.reasoning_effort = opts.effort ?? this.cfg.effort;
    return body;
  }

  /** fitOutputTokensToContextWindow: room = window - prompt - 64; the cap is `requested` while room allows, else
   * max(1024, room). prompt = the newest assistant turn's reported total tokens + the later messages' local count
   * (+1/10 margin, +16 per message), or the whole context's local count when no turn reports usage. omp counts with
   * o200k_base (Rust addon); this copy bounds the count and reports a range where the bound decides the cap. */
  fitOutput(request: Request, wireMessages: Obj[], requested: number): { value: number; range?: [number, number] } {
    const msgs = request.messages;
    let anchor = -1;
    let anchorTokens = 0;
    for (let i = msgs.length - 1; i >= 0; i--) {
      const m = msgs[i]!;
      if (m.role !== "assistant") continue;
      const a = this.answerFor(m);
      const u = a && this.answers.indexOf(a) >= this.anchorFrom ? a.usage : null;
      if (u && u.total_tokens > 0) { anchor = i; anchorTokens = u.total_tokens; break; }
    }
    const chars = (m: Message) => m.role === "assistant"
      ? m.text.length + (this.cfg.replayReasoning ? m.reasoning?.length ?? 0 : 0) + m.tool_calls.reduce((n, c) => n + c.tool.length + argsText(c).length, 0)
      : m.role === "user" && m.parts ? m.parts.reduce((n, p) => n + p.length, 0) : m.text.length;
    let lo: number;
    let hi: number;
    if (anchor >= 0) {
      const tail = msgs.slice(anchor + 1);
      const e = estimate(tail.reduce((n, m) => n + chars(m), 0));
      const margin = (t: number) => t + Math.ceil(t / 10) + tail.length * 16;
      lo = anchorTokens + margin(e.lo);
      hi = anchorTokens + margin(e.hi);
    } else {
      const framing = request.system.length + request.tools.reduce((n, t) => n + t.name.length + t.description.length + JSON.stringify(t.input).length, 0);
      const e = estimate(framing + msgs.reduce((n, m) => n + chars(m), 0));
      lo = e.lo + Math.ceil(e.lo / 10) + wireMessages.length * 16;
      hi = e.hi + Math.ceil(e.hi / 10) + wireMessages.length * 16;
    }
    const cap = (prompt: number) => {
      const room = this.cfg.contextWindow - prompt - 64;
      return room >= requested ? requested : Math.max(1024, room);
    };
    const best = cap(lo);
    const worst = cap(hi);
    return best === worst ? { value: best } : { value: best, range: [worst, best] };
  }
}

/** The x-session-id shapes omp sends (README of research/omp-versions): a UUIDv7 for the session, `<id>:side:<16
 * hex>` for handoff requests, a second UUIDv7 for title and card requests. */
export const UUID7 = /^[0-9a-f]{8}-[0-9a-f]{4}-7[0-9a-f]{3}-[89ab][0-9a-f]{3}-[0-9a-f]{12}$/;
export const SIDE = (main: string) => new RegExp(`^${main}:side:[0-9a-f]{16}$`);
export const USER_AGENT = "omp/19.2.1";
