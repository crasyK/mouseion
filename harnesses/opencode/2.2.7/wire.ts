// OpenCode 2.2.7's Chat Completions wire, as a host adapter for Fausth's neutral request (spec §9).
// Follows packages/ai/src/protocols/openai-chat.ts (fromRequest, lowerMessages, lowerAssistantMessage,
// lowerToolCall, the stream state machine `step` and `finishEvents`), packages/ai/src/route/framing.ts (SSE),
// packages/core/src/session/runner/to-llm-message.ts (history), core/src/session/model-request.ts (outputLimit)
// and core/src/plugin/provider/openai.ts (provider id `openai`: no output limit). MIT, (c) 2025 opencode.
//
// On Fausth 0.6 the engine gives the tools in OpenCode's order (the file's), the provider's call ids and
// OpenCode's argument text (`model_order`, §9.4). Host-side work left here (NOTES.md, gap 8):
// - body keys in fromRequest's order; `store: false` and no output limit for provider id `openai`;
// - `strict: false` on every tool; call ids cut to 40 characters for provider id `openai`;
// - earlier reasoning under the field the server streamed it in, for every assistant message;
// - content `null` on a tool-call turn without text; whitespace-only assistant turns left out;
// - the title request (its own model, reasoning effort and no tools).
import type { Request } from "#fausth/render.js";
import { argsText } from "#fausth/render.js";
import { REASONING_FIELDS } from "#lib/chat.js";

type Obj = Record<string, unknown>;

/** One model answer as OpenCode's stream reader assembles it. */
export interface Answer {
  text: string;
  reasoning: string;
  /** The first field a reasoning delta came in (reasoning_content, reasoning, reasoning_text). */
  reasoningField: string | null;
  toolCalls: { id: string; name: string; raw: string }[];
  finishReason: string | null;
  usage: Obj | null;
  /** The stream failed in OpenCode's reader (an `error` frame, no finish_reason, a bad frame): an AI.Error. */
  error?: string;
}


/** SSE data frames as Effect's decoder yields them (framing.ts sseFraming): blank-line separated events, data
 * lines joined by "\n" (one leading space dropped), empty, `null` and `: keepalive` data skipped. */
export function sseFrames(body: string): string[] {
  const frames: string[] = [];
  let data: string[] = [];
  let has = false;
  const dispatch = () => {
    const d = data.join("\n");
    if (has && d.length > 0 && d !== "null" && d !== ": keepalive") frames.push(d);
    data = [];
    has = false;
  };
  for (const raw of body.replaceAll("\r\n", "\n").replaceAll("\r", "\n").split("\n")) {
    if (raw === "") {
      dispatch();
      continue;
    }
    if (raw.startsWith(":")) continue;
    const colon = raw.indexOf(":");
    const field = colon < 0 ? raw : raw.slice(0, colon);
    let value = colon < 0 ? "" : raw.slice(colon + 1);
    if (value.startsWith(" ")) value = value.slice(1);
    if (field === "data") {
      data.push(value);
      has = true;
    }
  }
  dispatch();
  return frames;
}

/** OpenCode's view of a streamed answer (openai-chat.ts `step`/`finishEvents`; one reasoning channel, one text
 * channel; calls by index, else by id, else by position). */
export function parseStream(body: string): Answer {
  const out: Answer = { text: "", reasoning: "", reasoningField: null, toolCalls: [], finishReason: null, usage: null };
  const tools = new Map<number, { id?: string; name?: string; raw: string }>();
  let latest: number | undefined;
  let next = 0;
  for (const frame of sseFrames(body)) {
    if (frame === "[DONE]") break;
    let event: Obj;
    try {
      event = JSON.parse(frame) as Obj;
    } catch {
      out.error = "invalid provider output (a frame that isn't JSON)";
      return out;
    }
    if (event.error && typeof event.error === "object") {
      out.error = `provider error: ${String((event.error as Obj).message ?? "")}`;
      return out;
    }
    const choice = (Array.isArray(event.choices) ? event.choices[0] : undefined) as Obj | undefined;
    const usage = (event.usage ?? choice?.usage) as Obj | undefined;
    if (usage && typeof usage === "object") out.usage = usage;
    const finish = typeof choice?.finish_reason === "string" && choice.finish_reason ? choice.finish_reason : undefined;
    if (finish === "error" || finish === "network_error") {
      out.error = `provider reported finish_reason ${finish}`;
      return out;
    }
    const delta = (choice?.delta ?? undefined) as Obj | undefined;
    const deltas = (Array.isArray(delta?.tool_calls) ? delta!.tool_calls : []) as Obj[];
    if (out.finishReason !== null && deltas.some((t) => t.id || (t.function as Obj | undefined)?.name || (t.function as Obj | undefined)?.arguments)) {
      out.error = "OpenAI Chat received content after the finish reason";
      return out;
    }
    if (delta) {
      for (const field of REASONING_FIELDS) {
        const v = delta[field];
        if (typeof v === "string" && v.length > 0) {
          out.reasoningField ??= field;
          out.reasoning += v;
          break;
        }
      }
      if (typeof delta.content === "string" && delta.content) out.text += delta.content;
      if (typeof delta.refusal === "string" && delta.refusal) out.text += delta.refusal;
    }
    deltas.forEach((tool, position) => {
      const id = typeof tool.id === "string" && tool.id ? tool.id : undefined;
      let matched: number | undefined;
      if (id) for (const [k, t] of tools) if (t.id === id) matched = k;
      const fallback = deltas.length > 1 ? position : (latest ?? position);
      const fb = tools.get(fallback);
      const index = typeof tool.index === "number" ? tool.index : matched ?? (id && fb?.id && fb.id !== id ? next : fallback);
      const f = (tool.function ?? {}) as Obj;
      const slot = tools.get(index) ?? { raw: "" };
      slot.id ??= id;
      slot.name ??= typeof f.name === "string" && f.name ? f.name : undefined;
      slot.raw += typeof f.arguments === "string" ? f.arguments : "";
      tools.set(index, slot);
      latest = index;
      next = Math.max(next, index + 1);
    });
    if (finish && out.finishReason === null) {
      out.finishReason = finish;
      const incomplete = finish === "length" || finish === "content_filter";
      if (!incomplete && [...tools.values()].some((t) => !t.id || !t.name)) {
        out.error = "OpenAI Chat tool call delta is missing id or name";
        return out;
      }
    }
  }
  if (out.finishReason === null) out.error = "OpenAI Chat stream ended without finish_reason";
  for (const [, t] of [...tools.entries()].sort((a, b) => a[0] - b[0])) {
    if (t.id && t.name) out.toolCalls.push({ id: t.id, name: t.name, raw: t.raw });
  }
  return out;
}

export interface WireConfig {
  model: string;
  /** The session's variant as reasoning_effort ("high"), or null for none. */
  effort: string | null;
  /** The config's provider id. `openai` (Harbor's `-m openai/…`) brings OpenCode's OpenAI plugin: no output limit,
   * `store: false`, call ids cut to 40 characters. */
  providerID: string;
  /** Output limit for another provider id when the model's context limit is unknown: min(limit.output or 32000,
   * 256000) (model-request.ts outputLimit). With a known context limit OpenCode fits it to its prompt estimate,
   * which this rebuild doesn't port (NOTES.md gap 14). */
  outputLimit?: number;
}

/** The adapter: the neutral request plus the answers so far, to OpenCode's request body. */
export class OpenCodeWire {
  readonly answers: Answer[] = [];
  constructor(readonly cfg: WireConfig) {}

  private callID(id: string): string {
    return this.cfg.providerID === "openai" ? id.slice(0, 40) : id;
  }

  /** The main request (fromRequest's key order). */
  body(request: Request): Obj {
    const messages: Obj[] = [{ role: "system", content: request.system }];
    const shown = request.messages.filter((m) => m.role === "assistant").length;
    let k = this.answers.length - shown;
    let history = false;
    for (const m of request.messages) {
      if (m.role === "user") {
        if (m.text.length > 0) messages.push({ role: "user", content: m.text });
      } else if (m.role === "assistant") {
        const a = this.answers[k++];
        // to-llm-message.ts: empty text and empty reasoning are no parts; reasoning is dropped after a failed reply
        const reasoning = m.reasoning !== undefined && m.reasoning !== "" && !a?.error ? m.reasoning : undefined;
        if (m.tool_calls.length > 0) history = true;
        if (m.text === "" && reasoning === undefined && m.tool_calls.length === 0) continue;
        // lowerMessages: an assistant message whose parts are all whitespace-only text is left out
        if (reasoning === undefined && m.tool_calls.length === 0 && m.text.trim() === "") continue;
        const msg: Obj = { role: "assistant", content: m.text === "" && m.tool_calls.length > 0 ? null : m.text };
        if (m.tool_calls.length > 0) {
          msg.tool_calls = m.tool_calls.map((c) => ({
            id: this.callID(c.call_id), type: "function", function: { name: c.tool, arguments: argsText(c) },
          }));
        }
        if (reasoning !== undefined) msg[a?.reasoningField ?? "reasoning_content"] = reasoning;
        messages.push(msg);
      } else if (m.role === "tool") {
        history = true;
        messages.push({ role: "tool", tool_call_id: this.callID(m.call_id), content: m.text });
      }
    }
    const tools = request.tools.map((t) => ({
      type: "function", function: { name: t.name, description: t.description, parameters: t.input, strict: false },
    }));
    const body: Obj = { model: this.cfg.model, messages };
    if (tools.length > 0) body.tools = tools;
    else if (history) body.tools = [];
    body.stream = true;
    body.stream_options = { include_usage: true };
    if (this.cfg.providerID !== "openai") body.max_completion_tokens = this.cfg.outputLimit ?? 32000;
    if (this.cfg.providerID === "openai") body.store = false;
    if (this.cfg.effort) body.reasoning_effort = this.cfg.effort;
    return body;
  }

  /** A title request: the title run's neutral request with the title's own model and effort, no output limit. */
  titleBody(request: Request, model: string, effort: string | null): Obj {
    const messages: Obj[] = [{ role: "system", content: request.system }];
    for (const m of request.messages) if (m.role === "user") messages.push({ role: "user", content: m.text });
    const body: Obj = { model, messages, stream: true, stream_options: { include_usage: true } };
    if (this.cfg.providerID === "openai") body.store = false;
    if (effort) body.reasoning_effort = effort;
    return body;
  }
}

/** The input-failure text OpenCode answers a call with whose arguments aren't JSON (publish-llm-event.ts
 * INPUT_FAILURES, inputFailure: an excerpt of the first 2048 UTF-16 units), as the tool message shows it. */
export function malformedText(raw: string, finishReason: string | null): string {
  const length = finishReason === "length";
  const failure = length
    ? { type: "tool.input-incomplete", message: "The tool call was not executed because the output token limit (stop reason: length) was reached before you could complete the arguments. Break large payloads into smaller tool calls and reissue the call with complete arguments." }
    : { type: "tool.input-json", message: "The tool input could not be parsed as JSON, so the call was not executed. Reissue the call with valid JSON arguments." };
  const excerpt = raw.slice(0, 2048);
  const message = raw.length === 0 ? failure.message
    : `${failure.message}\n\nInput excerpt (first ${excerpt.length} of ${raw.length} characters):\n${excerpt}${raw.length > excerpt.length ? "\n[truncated]" : ""}`;
  return JSON.stringify({ error: { type: failure.type, message }, content: [] });
}

/** OpenCode's error envelope for a tool failure (to-llm-message.ts toolResult, shared.ts toolResultText). */
export function errorEnvelope(type: string, message: string): string {
  return JSON.stringify({ error: { type, message }, content: [] });
}

/** The engine's view of an answer (spec §14 model response): the provider's ids, the model's argument text. */
export function toFausth(a: Answer, malformed: (call: Answer["toolCalls"][number]) => string = (c) => malformedText(c.raw, a.finishReason)): Obj {
  const out: Obj = { text: a.text };
  if (a.toolCalls.length > 0) {
    out.tool_calls = a.toolCalls.map((c) => {
      // shared.ts parseToolInput: raw || "{}" through JSON.parse
      if (c.raw === "") return { tool: c.name, call_id: c.id, args: {} };
      try {
        const parsed = JSON.parse(c.raw) as unknown;
        // publish-llm-event.ts asRecord: a value that isn't an object is stored, and sent back, as {"value": …}
        if (parsed === null || typeof parsed !== "object" || Array.isArray(parsed)) return { tool: c.name, call_id: c.id, args: { value: parsed } };
        return { tool: c.name, call_id: c.id, args: parsed, raw: c.raw };
      } catch {
        return { tool: c.name, call_id: c.id, malformed: c.raw, parse_error: malformed(c) };
      }
    });
  }
  if (a.reasoning) out.reasoning = a.reasoning;
  if (a.usage) out.usage = a.usage;
  return out;
}
