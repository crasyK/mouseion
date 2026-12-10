// MiMo Code 0.1.17's Chat Completions wire, as a host adapter for Fausth's neutral request (spec §9).
// MiMo sends through the Vercel AI SDK (ai 6.0.168, @ai-sdk/openai-compatible 2.0.41 with MiMo's own patch,
// patches/@ai-sdk%2Fopenai-compatible@2.0.41.patch): the body is the chat model's getArgs, the history
// convertToOpenAICompatibleChatMessages of MiMo's MessageV2.toModelMessages (session/message-v2.ts), the stream reader
// the patched doStream. Built from Kilo CLI 7.8.32's wire.ts (the same SDK family), with MiMo's differences.
// MIT, (c) 2026 MiMo Code, Xiaomi Corporation, (c) 2025 opencode; the AI SDK is Apache-2.0 (Vercel).
//
// Host-side work left here (NOTES.md):
// - body keys in getArgs' order: model, max_tokens, reasoning_effort, messages, tools, tool_choice, stream,
//   stream_options; no `strict` on tools; `tool_choice: "auto"` whenever tools are sent (gap 1);
// - the tools the request offers (the hidden `invalid` is `offered: false` in the file, gap 3);
// - a user message of several parts (the task and MiMo's reminders) split at the reminders' first lines; a message of
//   one part is a string (the AI SDK's rule) (gap 2);
// - content "" for an assistant turn without text; earlier reasoning as `reasoning_content` on every turn;
// - the checkpoint writer's requests: the parent's messages up to the boundary in front of the writer's own (gap 9);
// - the title request (no reasoning_effort);
// - MiMo's history order by each message's creation time (MessageClock; a stepped-back clock reorders).
import type { Request } from "#fausth/render.js";
import { argsText } from "#fausth/render.js";
import { LOOP_MARK, MEMORY_MARK, SESSION_ENV_MARK } from "./loader.js";

type Obj = Record<string, unknown>;

/** One model answer as MiMo's patched openai-compatible stream reader assembles it. */
export interface Answer {
  text: string;
  reasoning: string;
  /** `id` null: the provider sent none and the reader generated one (unknown to a replay until the next request). */
  toolCalls: { id: string | null; name: string; raw: string }[];
  finishReason: string | null;
  usage: Obj | null;
  /** The stream failed in the reader (an `error` chunk, a chunk that isn't JSON, a call without a name). */
  error?: string;
}

/** SSE data payloads as eventsource-parser yields them. */
export function sseData(body: string): string[] {
  const out: string[] = [];
  let data: string[] = [];
  let has = false;
  const dispatch = () => {
    if (has) out.push(data.join("\n"));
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
  return out;
}

function parsable(text: string): boolean {
  try {
    JSON.parse(text);
    return true;
  } catch {
    return false;
  }
}

/** MiMo's patched reader: calls by `index` (else appended); id and name are the first non-empty values (`||=`);
 * every argument fragment is appended (no early finish); the last fragment that parses as JSON on its own is
 * remembered; at the end a call without a name fails the stream, one without an id gets a generated one, and its
 * input is the whole text if it parses, else that last parsable fragment, else the whole text. */
export function parseStream(body: string): Answer {
  const out: Answer = { text: "", reasoning: "", toolCalls: [], finishReason: null, usage: null };
  const calls: { id: string; name: string; raw: string; lastValid?: string }[] = [];
  for (const data of sseData(body)) {
    if (data === "[DONE]") continue;
    let chunk: Obj;
    try {
      chunk = JSON.parse(data) as Obj;
    } catch {
      out.error = "a chunk that isn't JSON";
      continue;
    }
    if ("error" in chunk) {
      out.error = `provider error: ${JSON.stringify(chunk.error)}`;
      continue;
    }
    if (chunk.usage && typeof chunk.usage === "object") out.usage = chunk.usage as Obj;
    const choice = (Array.isArray(chunk.choices) ? chunk.choices[0] : undefined) as Obj | undefined;
    if (!choice) continue;
    if (choice.finish_reason !== undefined && choice.finish_reason !== null) out.finishReason = String(choice.finish_reason);
    const delta = choice.delta as Obj | undefined;
    if (!delta) continue;
    const reasoning = delta.reasoning_content ?? delta.reasoning;
    if (typeof reasoning === "string" && reasoning) out.reasoning += reasoning;
    if (typeof delta.content === "string" && delta.content) out.text += delta.content;
    for (const tc of (Array.isArray(delta.tool_calls) ? delta.tool_calls : []) as Obj[]) {
      const index = typeof tc.index === "number" ? tc.index : calls.length;
      const f = tc.function as Obj | undefined;
      if (!f) { out.error = "a tool call delta without `function`"; return out; }
      const call = (calls[index] ??= { id: "", name: "", raw: "" });
      if (!call.id && typeof tc.id === "string") call.id = tc.id;
      if (!call.name && typeof f.name === "string") call.name = f.name;
      const args = typeof f.arguments === "string" ? f.arguments : "";
      call.raw += args;
      if (typeof f.arguments === "string" && parsable(f.arguments)) call.lastValid = f.arguments;
    }
  }
  for (const c of calls) {
    if (!c) continue;
    if (!c.name) { out.error = "Expected 'function.name' to be a string."; return out; }
    const raw = parsable(c.raw) ? c.raw : (c.lastValid ?? c.raw);
    out.toolCalls.push({ id: c.id || null, name: c.name, raw });
  }
  return out;
}

export interface WireConfig {
  model: string;
  /** `max_tokens`: ProviderTransform.DEFAULT_OUTPUT_TOKEN_LIMIT, 128,000 for a model without a known limit. */
  maxTokens: number | null;
  /** The session variant's reasoning_effort ("high"), or null. */
  effort: string | null;
}

/** A user message's text parts: the task part, then MiMo's reminder parts, at the reminders' first lines. */
export function userParts(text: string): string[] {
  const cuts: number[] = [];
  let from = 0;
  for (const mark of [SESSION_ENV_MARK, MEMORY_MARK, LOOP_MARK]) {
    const i = text.indexOf(mark, from);
    if (i > 0) {
      cuts.push(i);
      from = i + 1;
    }
  }
  const parts: string[] = [];
  let at = 0;
  for (const c of cuts) {
    parts.push(text.slice(at, c));
    at = c;
  }
  parts.push(text.slice(at));
  return parts;
}

/** The AI SDK's user message: one text part as a string, several as an array of text parts. */
function userContent(parts: string[]): unknown {
  return parts.length === 1 ? parts[0] : parts.map((t) => ({ type: "text", text: t }));
}

type NeutralMessage = Request["messages"][number];

/** How a reply reaches MiMo's history when its parts don't sort in stream order (`MimoWire.noteLayouts`): assistant
 * messages in order, each with its share of the reply's calls (in that order), whether it carries the reasoning and
 * whether the text. */
export interface Block { calls: string[]; reasoning: boolean; text: boolean }

/** The messages after the system prompt, as MiMo writes them. `layouts` (by a reply's first call id): a reply laid out
 * as recorded, each block an assistant message followed by its calls' results; a last block with no calls goes out
 * only once anything comes after the reply (MiMo sends none while it would be last). */
export function chatMessages(messages: NeutralMessage[], layouts: ReadonlyMap<string, Block[]> = new Map()): Obj[] {
  const out: Obj[] = [];
  const call = (c: { call_id: string; tool: string }) => ({ id: c.call_id, type: "function", function: { name: c.tool, arguments: argsText(c as never) } });
  for (let i = 0; i < messages.length; i++) {
    const m = messages[i]!;
    if (m.role === "user") out.push({ role: "user", content: userContent(userParts(m.text)) });
    else if (m.role === "system" || m.role === "developer") out.push({ role: "system", content: m.text });
    else if (m.role === "assistant") {
      const layout = m.tool_calls.length > 0 ? layouts.get(m.tool_calls[0]!.call_id) : undefined;
      if (!layout) {
        const msg: Obj = { role: "assistant", content: m.text };
        if (m.reasoning) msg.reasoning_content = m.reasoning;
        if (m.tool_calls.length > 0) msg.tool_calls = m.tool_calls.map(call);
        out.push(msg);
        continue;
      }
      const results = new Map<string, Obj>();
      let j = i + 1;
      for (; j < messages.length && messages[j]!.role === "tool"; j++) {
        const t = messages[j]! as { call_id: string; text: string };
        results.set(t.call_id, { role: "tool", tool_call_id: t.call_id, content: t.text });
      }
      const byId = new Map(m.tool_calls.map((c) => [c.call_id, c]));
      layout.forEach((b, k) => {
        if (b.calls.length === 0 && k === layout.length - 1 && j >= messages.length) return;
        const msg: Obj = { role: "assistant", content: b.text ? m.text : "" };
        if (b.reasoning && m.reasoning) msg.reasoning_content = m.reasoning;
        const calls = b.calls.filter((id) => byId.has(id));
        if (calls.length > 0) msg.tool_calls = calls.map((id) => call(byId.get(id)!));
        out.push(msg);
        for (const id of calls) if (results.has(id)) out.push(results.get(id)!);
      });
      i = j - 1;
    } else if (m.role === "tool") out.push({ role: "tool", tool_call_id: m.call_id, content: m.text });
  }
  return out;
}

/** MiMo's messages in a chat history: a user (or system) message, or an assistant step with its tool results (MiMo
 * keeps a step's tool results as parts of the assistant message). */
export function groups(messages: Obj[]): Obj[][] {
  const out: Obj[][] = [];
  for (const m of messages) {
    if (m.role === "tool" && out.length > 0) out.at(-1)!.push(m);
    else out.push([m]);
  }
  return out;
}

/** What identifies a MiMo message across requests (a user message gains a loop reminder part later). */
function identity(g: Obj[]): string {
  const m = g[0]!;
  if (m.role === "user") return `user:${typeof m.content === "string" ? m.content : String((m.content as Obj[])[0]?.text)}`;
  const ids = ((m.tool_calls as Obj[] | undefined) ?? []).map((c) => c.id).join(",");
  return `${m.role}:${ids}:${JSON.stringify(m.content)}:${String(m.reasoning_content ?? "")}`;
}

/** MiMo's history order (session/message-v2.ts `page`: `ORDER BY time_created, id`, read newest first and reversed).
 * `time_created` is the container's `Date.now()` when a message is first stored, never updated; ids are monotonic.
 * So a message sorts by its wall-clock creation time, and a clock that steps back (seen on the PC's WSL containers)
 * puts a new message in front of older ones, for the rest of the session. Live: creation order. Replay: a new
 * message's key comes from where the first recorded request that shows it puts it (between its recorded
 * neighbours); later requests then check that place. */
export class MessageClock {
  private keys = new Map<string, number>();
  private top = 0;
  /** Messages placed before an older one (a replay reports them). */
  readonly moved: string[] = [];

  /** Keys for the messages, placing new ones (from `recorded`, the request MiMo sent, when given). */
  order(messages: Obj[], recorded?: Obj[]): Obj[] {
    const gs = groups(messages);
    const ids = gs.map(identity);
    const rec = recorded ? groups(recorded).map(identity) : [];
    gs.forEach((_, i) => {
      const id = ids[i]!;
      if (this.keys.has(id)) return;
      const j = rec.indexOf(id);
      let key = this.top + 1;
      if (j >= 0) {
        const after = rec.slice(j + 1).map((r) => this.keys.get(r)).find((k) => k !== undefined);
        const before = rec.slice(0, j).map((r) => this.keys.get(r)).filter((k) => k !== undefined).at(-1);
        if (after !== undefined) {
          key = before !== undefined ? (before + after) / 2 : after - 1;
          this.moved.push(`message ${i + 1} of ${gs.length} (by creation) sorts at place ${j + 1}`);
        }
      }
      this.keys.set(id, key);
      this.top = Math.max(this.top, key);
    });
    // a stable sort: equal keys keep creation order (ids are monotonic)
    return gs.map((g, i) => ({ g, k: this.keys.get(ids[i]!)!, i })).sort((a, b) => a.k - b.k || a.i - b.i).flatMap((x) => x.g);
  }
}

/** The adapter: the neutral request to MiMo's request body. */
export class MimoWire {
  readonly clock = new MessageClock();
  /** Replies laid out as recorded (by their first call id), as a replay finds them. */
  readonly layouts = new Map<string, Block[]>();
  constructor(readonly cfg: WireConfig) {}

  /** A reply's parts sort by id (`ORDER BY id`), and part ids carry the wall clock, so a clock that steps back while
   * a reply streams puts the parts made after the step in front of the earlier ones, the step-start part included,
   * which then splits the reply into two assistant messages (the AI SDK starts a message at each step-start). Seen on
   * the PC's WSL containers, in two containers in the same seconds. Live: stream order. Replay: a reply that the
   * first recorded request showing its calls lays out otherwise keeps that layout (`chatMessages`). */
  noteLayouts(messages: NeutralMessage[], recorded?: Obj[]): void {
    if (!recorded) return;
    for (const m of messages) {
      if (m.role !== "assistant" || m.tool_calls.length === 0 || this.layouts.has(m.tool_calls[0]!.call_id)) continue;
      const ids = new Set(m.tool_calls.map((c) => c.call_id));
      const blocks: Block[] = [];
      let reasoning = false;
      for (const r of recorded) {
        if (r.role !== "assistant") continue;
        const calls = ((r.tool_calls as Obj[] | undefined) ?? []).map((c) => String(c.id)).filter((id) => ids.has(id));
        const own = calls.length > 0 || (Boolean(m.reasoning) && r.reasoning_content === m.reasoning && !r.tool_calls);
        if (!own) continue;
        const b = { calls, reasoning: Boolean(r.reasoning_content) && r.reasoning_content === m.reasoning, text: Boolean(r.content) && r.content === m.text };
        reasoning ||= b.reasoning;
        blocks.push(b);
      }
      if (blocks.length === 0) continue; // not shown yet
      if (m.reasoning && !reasoning) blocks.push({ calls: [], reasoning: true, text: false });
      const plain = blocks.length === 1 && blocks[0]!.calls.join() === m.tool_calls.map((c) => c.call_id).join();
      if (!plain) this.layouts.set(m.tool_calls[0]!.call_id, blocks);
    }
  }

  /** The main history in MiMo's order (`recorded`: the messages after the system prompt of the request MiMo sent, for a replay). */
  history(messages: NeutralMessage[], recorded?: Obj[]): Obj[] {
    this.noteLayouts(messages, recorded);
    return this.clock.order(chatMessages(messages, this.layouts), recorded);
  }

  private build(system: string | string[], messages: Obj[], tools: Request["tools"], effort: string | null): Obj {
    const body: Obj = { model: this.cfg.model };
    if (this.cfg.maxTokens !== null) body.max_tokens = this.cfg.maxTokens;
    if (effort) body.reasoning_effort = effort;
    const sys = (Array.isArray(system) ? system : [system]).map((s) => ({ role: "system", content: s }));
    body.messages = [...sys, ...messages];
    if (tools.length > 0) {
      body.tools = tools.map((t) => ({ type: "function", function: { name: t.name, description: t.description, parameters: t.input } }));
      body.tool_choice = "auto";
    }
    body.stream = true;
    body.stream_options = { include_usage: true };
    return body;
  }

  /** A main request (getArgs' key order). */
  body(request: Request, recorded?: Obj[]): Obj {
    return this.build(request.system, this.history(request.messages, recorded), request.tools, this.cfg.effort);
  }

  /** The title request: its system prompt and the instruction context message as two system messages; no variant. */
  titleBody(request: Request): Obj {
    const sys = request.messages.filter((m) => m.role === "system").map((m) => m.text);
    const rest = request.messages.filter((m) => m.role !== "system");
    return this.build([request.system, ...sys], chatMessages(rest), request.tools, null);
  }

  /** A checkpoint writer request: the parent's prefix (its messages up to the boundary, as the main request writes
   * them) in front of the writer's own conversation; no variant. */
  writerBody(request: Request, inherited: Obj[], recorded?: Obj[]): Obj {
    this.noteLayouts(request.messages, recorded);
    return this.build(request.system, [...inherited, ...chatMessages(request.messages, this.layouts)], request.tools, null);
  }
}

/** The engine's view of an answer (spec §14): the provider's ids, the model's argument text. An empty argument
 * text is `{}` (the AI SDK parses "" as an empty object); text that isn't JSON is `malformed` (the post_response hook
 * repairs it or renames the call). A call without a provider id gets `genId` (a replay's: the id the recording's
 * next request shows). */
export function toFausth(a: Answer, genId: (i: number) => string = (i) => `mimo_gen_${i}`): Obj {
  const out: Obj = { text: a.text };
  if (a.toolCalls.length > 0) {
    out.tool_calls = a.toolCalls.map((c, i) => {
      const id = c.id ?? genId(i);
      if (c.raw.trim() === "") return { tool: c.name, call_id: id, args: {} };
      try {
        return { tool: c.name, call_id: id, args: JSON.parse(c.raw), raw: c.raw };
      } catch (e) {
        return { tool: c.name, call_id: id, malformed: c.raw, parse_error: e instanceof Error ? e.message : String(e) };
      }
    });
  }
  if (a.reasoning) out.reasoning = a.reasoning;
  if (a.usage) out.usage = a.usage;
  if (a.finishReason) out.finish = a.finishReason;
  return out;
}

/** The token count MiMo's thresholds read (tokens.total, else the parts' sum). */
export function reportedTotal(usage: Obj | null | undefined): number {
  if (!usage) return 0;
  const n = (k: string) => (typeof usage[k] === "number" ? (usage[k] as number) : 0);
  return n("total_tokens") || n("prompt_tokens") + n("completion_tokens");
}
