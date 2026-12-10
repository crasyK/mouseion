// pi 1.5.2's Chat Completions wire format, as a host adapter for Fausth's neutral request (spec §9).
// Follows pi's packages/ai/src/api/openai-completions.ts (buildParams, convertMessages, parseChunkUsage),
// api/simple-options.ts (clampMaxTokensToContext) and utils/estimate.ts, for a custom OpenAI-compatible host with
// compat.supportsDeveloperRole false. MIT, (c) 2025 Mario Zechner.
//
// On Fausth 0.6 the engine gives the tools in pi's order (the file's), the provider's call ids and pi's argument
// text (§9.4), and after a compaction the history pi sends (replace_context with keep). Host-side work left here:
// - earlier reasoning goes back under the field the server streamed it in, for every assistant message;
// - user messages as text parts, empty assistant turns left out, "(no tool output)";
// - max_completion_tokens from pi's estimate, where only answers after the latest compaction count as usage.
import { argsText, type Request } from "#fausth/render.js";
import { parseStream as chatStream, tools as chatTools } from "#lib/chat.js";
import { piToolChars, type PiCompactor } from "./compaction.js";

export const PI_TOOL_ORDER = ["read", "bash", "edit", "write"];
const REASONING_FIELDS = ["reasoning_content", "reasoning", "reasoning_text"] as const;

export interface Usage { prompt_tokens: number; completion_tokens: number; cached_tokens: number; cache_write_tokens: number }

/** One model answer as pi keeps it. */
export interface Answer {
  text: string;
  reasoning: string;
  reasoningField: string | null;
  toolCalls: { id: string; name: string; rawArgs: string; args: unknown; parseError?: string }[];
  finishReason: string | null;
  usage: Usage | null;
}

export interface WireConfig {
  model: string;
  thinking: "off" | "minimal" | "low" | "medium" | "high";
  contextWindow: number;
  maxTokens: number;
}

type Obj = Record<string, unknown>;

/** Parse a server-sent-events body into pi's view of the answer: reasoning under the first of pi's fields a delta
 * carries, usage in pi's four counts, arguments parsed (pi 1.5.2 stores {} for malformed arguments and reports the
 * error in the tool result; the engine does both). */
export function parseStream(body: string): Answer {
  const r = chatStream(body, { reasoningFields: REASONING_FIELDS });
  const u = r.usage;
  const details = (u?.prompt_tokens_details ?? {}) as Obj;
  const usage: Usage | null = u ? {
    prompt_tokens: Number(u.prompt_tokens ?? 0),
    completion_tokens: Number(u.completion_tokens ?? 0),
    cached_tokens: Number(details.cached_tokens ?? u.prompt_cache_hit_tokens ?? u.cached_tokens ?? 0),
    cache_write_tokens: Number(details.cache_write_tokens ?? 0),
  } : null;
  const toolCalls = r.calls.map((c): Answer["toolCalls"][number] => {
    const s = { id: c.id, name: c.name, rawArgs: c.arguments };
    try {
      return { ...s, args: c.arguments.trim() === "" ? {} : JSON.parse(c.arguments) };
    } catch (e) {
      return { ...s, args: {}, parseError: e instanceof Error ? e.message : String(e) };
    }
  });
  return { text: r.text, reasoning: r.reasoning, reasoningField: r.reasoningField, toolCalls, finishReason: r.finish, usage };
}

/** pi's usage total: input + output + cacheRead + cacheWrite, with input = prompt - cacheRead - cacheWrite. */
export function usageTotal(u: Usage): number {
  const input = Math.max(0, u.prompt_tokens - u.cached_tokens - u.cache_write_tokens);
  return input + u.completion_tokens + u.cached_tokens + u.cache_write_tokens;
}

const est = (chars: number) => Math.ceil(chars / 3.5);

/** clampMaxTokensToContext (1.5.2): margin max(4096, 15% of input), at least 32768 of room when the window allows. */
export function clampMaxTokens(cfg: WireConfig, input: number): number {
  const { contextWindow, maxTokens } = cfg;
  if (contextWindow <= 0) return Math.max(1, maxTokens);
  const margin = Math.max(4096, Math.ceil(input * 0.15));
  let room = contextWindow - input - margin;
  if (room < 32768) room = Math.min(32768, contextWindow - input - 4096);
  return Math.min(maxTokens, Math.max(1, room));
}

/**
 * pi's tool declarations as its system message keeps them: {name, description, parameters} plus
 * constrainedSampling, which pi's four tools set ({type: "json_schema", strict: "prefer"}, core/tools/*.ts) and the
 * wire leaves out (no strict mode for a custom host). Only pi's estimates see them: 252 chars, 72 tokens at chars/3.5.
 */
function piDeclarations(tools: Obj[]): Obj[] {
  return tools.map((t) => {
    const f = t.function as Obj;
    const ours = PI_TOOL_ORDER.includes(String(f.name));
    return { ...f, ...(ours ? { constrainedSampling: { type: "json_schema", strict: "prefer" } } : {}) };
  });
}

/** The adapter: the neutral request plus the answers so far, to pi's request body. */
export class PiWire {
  readonly answers: Answer[] = [];
  /** The compactor, whose latest compaction says which answers' usage still describes the context. */
  compactor?: PiCompactor;
  private lastSystem = "";
  private lastTools: Obj[] = [];
  constructor(readonly cfg: WireConfig) {}

  body(request: Request): Obj {
    const tools = this.declaredTools(request);
    this.lastSystem = request.system;
    this.lastTools = tools;
    const messages: Obj[] = [{ role: "system", content: request.system }];
    // pi's context estimate (utils/estimate.ts), per message: [tokens, usage-or-null]. pi's system message holds
    // the prompt and the tools as declarations (toToolDeclaration), each estimated on its own.
    const declarations = piDeclarations(tools);
    const estimates: { tokens: number; usage: Usage | null }[] = [
      { tokens: est(request.system.length) + est(JSON.stringify(declarations).length), usage: null },
    ];
    // After a compaction the engine's messages are pi's: [summary, kept messages, later messages]. They hold the
    // newest answers, in order; only answers after the latest compaction count as usage (estimate.ts).
    const latest = this.compactor?.compactions.at(-1);
    const shown = request.messages.filter((m) => m.role === "assistant").length;
    let k = this.answers.length - shown;
    request.messages.forEach((m) => {
      if (m.role === "user") {
        if (m.text.length > 0) messages.push({ role: "user", content: [{ type: "text", text: m.text }] });
        estimates.push({ tokens: est(m.text.length), usage: null });
      } else if (m.role === "assistant") {
        const index = k++;
        const a = this.answers[index];
        const msg: Obj = { role: "assistant", content: null };
        if (m.text.trim().length > 0) msg.content = m.text;
        if (m.reasoning && m.reasoning.trim().length > 0 && a?.reasoningField) msg[a.reasoningField] = m.reasoning;
        if (m.tool_calls.length > 0) {
          msg.tool_calls = m.tool_calls.map((c) => ({ id: c.call_id, type: "function", function: { name: c.tool, arguments: argsText(c) } }));
        }
        this.finishAssistant(msg, a);
        if (msg.content !== null || msg.tool_calls) messages.push(msg);
        const chars = m.text.length + (m.reasoning?.length ?? 0)
          + m.tool_calls.reduce((n, c) => n + c.tool.length + argsText(c).length, 0);
        const counts = !latest || index >= latest.answersBefore;
        estimates.push({ tokens: est(chars), usage: counts ? (a?.usage ?? null) : null });
      } else if (m.role === "tool") {
        const text = m.text.trim().length > 0 ? m.text : "(no tool output)";
        messages.push({ role: "tool", content: text, tool_call_id: m.call_id });
        estimates.push({ tokens: est(piToolChars(m.text)), usage: null });
      }
    });
    const body: Obj = {
      model: this.cfg.model,
      messages,
      stream: true,
      stream_options: { include_usage: true },
      store: false,
      max_completion_tokens: this.maxTokens(estimates),
    };
    if (tools.length > 0) body.tools = tools;
    if (this.cfg.thinking !== "off") body.reasoning_effort = this.cfg.thinking;
    return body;
  }

  /** A descendant's last word on an assistant message (pine: pi 1.8's reasoning_details); pi 1.5.2 adds nothing. */
  protected finishAssistant(_msg: Obj, _answer: Answer | undefined): void {}

  /** pi's chars/4 estimate of its system message (compaction.ts). Approximate: pi sums its prompt sections without
   * the "\n\n" between them. Used only when no reply's usage describes the context, which the trigger never meets. */
  systemEstimate4(): number {
    const declarations = piDeclarations(this.lastTools);
    return Math.ceil((this.lastSystem.length + JSON.stringify(declarations).length) / 4);
  }

  /** The tools as pi sends them (no `strict`), in the engine's order, which is the file's (§9). */
  private declaredTools(request: Request): Obj[] {
    return chatTools(request.tools);
  }

  /** max_completion_tokens: the input as estimate.ts counts it, then clampMaxTokens. */
  private maxTokens(estimates: { tokens: number; usage: Usage | null }[]): number {
    let last = -1;
    for (let i = 0; i < estimates.length; i++) if (estimates[i]!.usage && usageTotal(estimates[i]!.usage!) > 0) last = i;
    const input = last >= 0
      ? usageTotal(estimates[last]!.usage!) + estimates.slice(last + 1).reduce((n, e) => n + e.tokens, 0)
      : estimates.reduce((n, e) => n + e.tokens, 0);
    return clampMaxTokens(this.cfg, input);
  }
}

/** The engine's view of an answer (spec §14 model response): the provider's ids, malformed text, the usage. */
export function toFausth(a: Answer): Obj {
  const out: Obj = { text: a.text };
  if (a.toolCalls.length > 0) {
    out.tool_calls = a.toolCalls.map((c) => ({
      tool: c.name, call_id: c.id,
      ...(c.parseError === undefined ? { args: c.args } : { malformed: c.rawArgs, parse_error: c.parseError }),
    }));
  }
  if (a.reasoning) out.reasoning = a.reasoning;
  if (a.usage) out.usage = { ...a.usage };
  if (typeof a.finishReason === "string") out.finish = a.finishReason; // for the post_response hook (spec 0.7 §14)
  return out;
}
