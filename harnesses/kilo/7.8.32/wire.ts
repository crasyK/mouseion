// Kilo CLI 7.8.32's Chat Completions wire, as a host adapter for Fausth's neutral request (spec §9).
// Kilo sends through the Vercel AI SDK (ai 6.0.235, @ai-sdk/openai-compatible 2.0.54 with Kilo's patch,
// @ai-sdk/provider-utils 4.0.33): the body is the chat model's getArgs (dist/index.mjs), the history
// convertToOpenAICompatibleChatMessages of Kilo's MessageV2.toModelMessagesEffect (session/message-v2.ts), the stream
// reader the chat model's doStream. MIT, (c) 2026 Kilo Code, (c) 2025 opencode; the AI SDK is Apache-2.0 (Vercel).
//
// Host-side work left here (NOTES.md):
// - body keys in getArgs' order: model, max_tokens, reasoning_effort, messages, tools, tool_choice, stream,
//   stream_options; no `strict` on tools; `tool_choice: "auto"` whenever tools are sent (gap 1);
// - the user message as its text parts, the task and Kilo's <environment_details> block (`join: parts`, gap 2);
// - content `null` for an assistant turn without text; earlier reasoning as `reasoning_content` on every turn;
// - the title request (no tools, `reasoning_effort: "none"`).
// - the history in Kilo's store order, which follows the wall clock's readings (gap 16, `KiloWire`).
import type { Message, Request } from "#fausth/render.js";
import { argsText } from "#fausth/render.js";

type Obj = Record<string, unknown>;

/** One model answer as the AI SDK's openai-compatible stream reader assembles it. */
export interface Answer {
  text: string;
  reasoning: string;
  toolCalls: { id: string; name: string; raw: string }[];
  /** The provider's finish_reason, unmapped, or null when none came. */
  finishReason: string | null;
  usage: Obj | null;
  /** The stream failed in the AI SDK's reader (an `error` chunk, a chunk that isn't JSON, a call without id or name):
   * Kilo retries the request (session/retry.ts). */
  error?: string;
}

/** SSE data payloads as eventsource-parser yields them: blank-line separated events, `data:` lines joined by "\n"
 * (one leading space dropped), comments skipped. */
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

/** The AI SDK's view of a streamed answer (openai-compatible doStream): reasoning from `reasoning_content` or
 * `reasoning`, text from `content`, calls by `index` (else appended), the first delta of a call must carry its id
 * and name, and a call is complete once its arguments parse as JSON (later deltas for it are ignored); unfinished
 * calls are flushed at the end as they stand. */
export function parseStream(body: string): Answer {
  const out: Answer = { text: "", reasoning: "", toolCalls: [], finishReason: null, usage: null };
  const calls: { id: string; name: string; raw: string; done: boolean }[] = [];
  for (const data of sseData(body)) {
    if (data === "[DONE]") break;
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
      const f = (tc.function ?? {}) as Obj;
      if (!calls[index]) {
        if (typeof tc.id !== "string") { out.error = "Expected 'id' to be a string."; return out; }
        if (typeof f.name !== "string") { out.error = "Expected 'function.name' to be a string."; return out; }
        const raw = typeof f.arguments === "string" ? f.arguments : "";
        calls[index] = { id: tc.id, name: f.name, raw, done: raw !== "" && parsable(raw) };
        continue;
      }
      const call = calls[index]!;
      if (call.done) continue;
      if (typeof f.arguments === "string") call.raw += f.arguments;
      if (parsable(call.raw)) call.done = true;
    }
  }
  for (const c of calls) if (c) out.toolCalls.push({ id: c.id, name: c.name, raw: c.raw });
  return out;
}

export interface WireConfig {
  model: string;
  /** `max_tokens`: KiloLLM.outputTokens, 32,000 for a model without a known output limit (provider id `kit`). */
  maxTokens: number | null;
  /** The session variant's reasoning_effort ("high"), or null. */
  effort: string | null;
}

/** A clock reading as Kilo's store keeps it: `t` the Date.now() reading, `n` the identifier counter that breaks ties
 * (Identifier.create: the hex of t·0x1000 + counter, so ids sort by reading, then by creation). */
interface Reading { t: number; n: number }
const earlier = (a: Reading, b: Reading) => (a.t !== b.t ? a.t < b.t : a.n < b.n);

/** One message of Kilo's store: a user message, or an assistant message (one model answer) whose parts are the
 * step start, the reasoning, the text and one tool part per call (the tool results live in the tool parts). */
interface Stored { kind: "user" | "assistant"; at: Reading; parts: Map<string, Reading>; observed: boolean }

/** The context grouped as Kilo stores it: a user message, or an assistant message with the tool messages after it. */
interface Group { index: number; items: Message[] }

function groups(messages: Message[]): Group[] {
  const out: Group[] = [];
  messages.forEach((m, index) => {
    const last = out[out.length - 1];
    if (m.role === "tool" && last && last.items[0]!.role === "assistant") last.items.push(m);
    else out.push({ index, items: [m] });
  });
  return out;
}

const callKey = (i: number) => `call:${i}`;

/** The adapter: the neutral request to Kilo's request body.
 *
 * Kilo doesn't send its history in the order things happened but in its store's order (NOTES.md gap 16):
 * MessageV2.page reads messages by `time.created`, then id, and each message's parts by id; ids are
 * Identifier.ascending, the wall clock's reading with a counter. toModelMessagesEffect then turns each assistant
 * message into one AI SDK UI message whose parts convertToModelMessages splits at every `step-start`: one Chat
 * Completions assistant message per block, each followed by the tool results of its own calls. With a clock that only
 * moves forward that is the context's order. When the wall clock steps back (an NTP or VM time sync), an assistant
 * message created after the step sorts before a message created before it, and a part created after it sorts before
 * its message's step start, which splits the answer into two assistant messages. Each message and part therefore gets
 * a clock reading here: live, Date.now() (`clock`); replay, a counter, and where Kilo's next request shows a step
 * back, the readings that request implies (`body`'s `recorded`; see `recover`). */
export class KiloWire {
  private stored: Stored[] = [];
  private counter = 0;
  private lastBuilt = 0;
  /** What `recover` read from Kilo's requests (clock steps), for the replay's report. */
  notes: string[] = [];

  constructor(readonly cfg: WireConfig, readonly clock?: () => number) {}

  private head(): Obj {
    const body: Obj = { model: this.cfg.model };
    if (this.cfg.maxTokens !== null) body.max_tokens = this.cfg.maxTokens;
    return body;
  }

  private read(t?: number): Reading {
    this.counter++;
    return { t: t ?? (this.clock ? this.clock() : this.counter), n: this.counter };
  }

  /** Readings for messages the store doesn't have yet: a user message when it arrives; an assistant message when
   * its request was built (live: the previous `body` call), then its parts in the order the answer made them. */
  private stamp(gs: Group[]): void {
    for (const g of gs) {
      if (this.stored[g.index]) continue;
      const m = g.items[0]!;
      if (m.role !== "assistant") {
        this.stored[g.index] = { kind: "user", at: this.read(), parts: new Map(), observed: false };
        continue;
      }
      const at = this.read(this.clock ? this.lastBuilt : undefined);
      const parts = new Map<string, Reading>([["step", this.read()]]);
      if (m.reasoning) parts.set("reasoning", this.read());
      if (m.text) parts.set("text", this.read());
      m.tool_calls.forEach((_, i) => parts.set(callKey(i), this.read()));
      this.stored[g.index] = { kind: "assistant", at, parts, observed: false };
    }
  }

  /** Replay: Kilo's clock readings aren't recorded, only their effect. For each message the store got since the last
   * request, read from Kilo's request (`recorded`, its messages) where Kilo placed it and, for an answer, which of its
   * parts came before its step start and in which order its calls stand; then choose readings that give exactly that.
   * Only what a clock step can do is read: a new message placed before older ones, a new answer's parts split or
   * reordered. Older messages keep their readings, so every later request checks that Kilo kept the order. */
  private recover(gs: Group[], recorded: Obj[], label: string): void {
    const owner = new Map<number, number>(); // recorded index -> group position in gs
    const callOwner = new Map<string, number>();
    gs.forEach((g, gi) => {
      const m = g.items[0]!;
      if (m.role === "assistant") m.tool_calls.forEach((c) => callOwner.set(c.call_id, gi));
    });
    recorded.forEach((r, j) => {
      if (r.role === "user") {
        const text = Array.isArray(r.content) ? (r.content as Obj[]).map((p) => String(p.text ?? "")).join("") : String(r.content ?? "");
        const own = (m: { text: string; parts?: string[] }) => m.parts?.join("") ?? m.text; // its parts, as sent
        const gi = gs.findIndex((g, i) => g.items[0]!.role === "user" && own(g.items[0] as { text: string }) === text
          && ![...owner.values()].includes(i));
        if (gi >= 0) owner.set(j, gi);
      } else if (r.role === "tool") {
        const gi = callOwner.get(String(r.tool_call_id));
        if (gi !== undefined) owner.set(j, gi);
      } else if (r.role === "assistant") {
        const calls = (Array.isArray(r.tool_calls) ? r.tool_calls : []) as Obj[];
        let gi = calls.length > 0 ? callOwner.get(String(calls[0]!.id)) : undefined;
        // without calls: a reply of text and reasoning only, or the step-start block of a split answer whose calls
        // sorted before it; matched by the reasoning and text it carries (an answer new since the last request first)
        if (gi === undefined && calls.length === 0 && (r.reasoning_content !== undefined || Boolean(r.content))) {
          const fits = (i: number) => {
            const m = gs[i]!.items[0]!;
            return m.role === "assistant"
              && (r.reasoning_content === undefined || m.reasoning === r.reasoning_content)
              && (!r.content || m.text === r.content);
          };
          const order = gs.map((_, i) => i).reverse();
          gi = order.find((i) => fits(i) && !this.stored[gs[i]!.index]!.observed) ?? order.find(fits);
        }
        if (gi !== undefined) owner.set(j, gi);
      }
    });
    const first = (gi: number) => {
      for (const [j, o] of [...owner.entries()].sort((a, b) => a[0] - b[0])) if (o === gi) return j;
      return undefined;
    };
    gs.forEach((g, gi) => {
      const s = this.stored[g.index]!;
      if (s.observed) return;
      const m = g.items[0]!;
      // the answer's parts: before the step start (block A) or after it (block B), calls in Kilo's order
      if (s.kind === "assistant" && m.role === "assistant") {
        const blocks = [...owner.entries()].filter(([j, o]) => o === gi && recorded[j]!.role === "assistant")
          .sort((a, b) => a[0] - b[0]).map(([j]) => recorded[j]!);
        if (blocks.length === 1 || blocks.length === 2) {
          const step = s.parts.get("step")!;
          const keysOf = (b: Obj): string[] => {
            const keys: string[] = [];
            if (m.reasoning && b.reasoning_content !== undefined) keys.push("reasoning");
            if (m.text && typeof b.content === "string" && b.content !== "") keys.push("text");
            for (const c of (Array.isArray(b.tool_calls) ? b.tool_calls : []) as Obj[]) {
              const i = m.tool_calls.findIndex((x) => x.call_id === c.id);
              if (i >= 0) keys.push(callKey(i));
            }
            return keys;
          };
          const a = blocks.length === 2 ? keysOf(blocks[0]!) : [];
          const b = keysOf(blocks[blocks.length - 1]!);
          a.forEach((k, i) => s.parts.set(k, { t: step.t - 1, n: i }));
          const bCalls = b.filter((k) => k.startsWith("call:"));
          const slots = bCalls.map((k) => s.parts.get(k)!).sort((x, y) => (earlier(x, y) ? -1 : 1));
          const moved = bCalls.some((k, i) => s.parts.get(k) !== slots[i]);
          bCalls.forEach((k, i) => s.parts.set(k, slots[i]!));
          const name = (k: string) => {
            if (!k.startsWith("call:")) return k;
            const c = m.tool_calls[Number(k.slice(5))]!;
            return `${c.tool} ${c.call_id}`;
          };
          if (a.length > 0) this.notes.push(`${label}: Kilo's clock stepped back during an answer: ${a.map(name).join(", ")} sorted before its step start (the answer sent as two assistant messages)`);
          if (moved) this.notes.push(`${label}: Kilo's clock stepped back during an answer: its calls sorted as ${bCalls.map(name).join(", ")}`);
        }
      }
      // the message's place among the older ones
      const fx = first(gi);
      if (fx !== undefined) {
        const old = gs.map((og, oi) => ({ s: this.stored[og.index]!, f: first(oi), oi }))
          .filter((o) => o.oi !== gi && o.s.observed && o.f !== undefined)
          .sort((x, y) => (earlier(x.s.at, y.s.at) ? -1 : 1));
        const consistent = old.every((o, i) => i === 0 || o.f! > old[i - 1]!.f!);
        const w = [...old].reverse().find((o) => o.f! < fx);
        const y = old.find((o) => o.f! > fx);
        if (consistent && y && earlier(y.s.at, s.at)) {
          s.at = { t: w ? (w.s.at.t + y.s.at.t) / 2 : y.s.at.t - 1, n: s.at.n };
          const what = (x: Stored) => (x.kind === "user" ? "the user message" : "an earlier assistant message");
          this.notes.push(`${label}: Kilo's clock stepped back before a message was created: the ${s.kind} message sorts before ${what(y.s)}`);
        }
      }
      s.observed = true;
    });
  }

  /** An assistant message's blocks: the parts before its step start, then the step start and the parts after it;
   * each block that holds anything is one Chat Completions assistant message, followed by its calls' results. */
  private assistant(g: Group, s: Stored, out: Obj[]): void {
    const m = g.items[0] as Extract<Message, { role: "assistant" }>;
    const tools = g.items.slice(1) as Extract<Message, { role: "tool" }>[];
    const step = s.parts.get("step")!;
    const keys = [...s.parts.keys()].filter((k) => k !== "step")
      .sort((x, y) => (earlier(s.parts.get(x)!, s.parts.get(y)!) ? -1 : 1));
    const blocks = [keys.filter((k) => earlier(s.parts.get(k)!, step)), keys.filter((k) => !earlier(s.parts.get(k)!, step))];
    const used = new Set<Extract<Message, { role: "tool" }>>();
    blocks.forEach((block, bi) => {
      if (bi === 0 && block.length === 0) return;
      const calls = block.filter((k) => k.startsWith("call:")).map((k) => m.tool_calls[Number(k.slice(5))]!);
      // convertToOpenAICompatibleChatMessages (Kilo's patch): `toolCalls.length > 0 ? text || null : text`
      const text = block.includes("text") ? m.text : "";
      const msg: Obj = { role: "assistant", content: calls.length > 0 ? text || null : text };
      if (m.reasoning && block.includes("reasoning")) msg.reasoning_content = m.reasoning;
      if (calls.length > 0) {
        msg.tool_calls = calls.map((c) => ({ id: c.call_id, type: "function", function: { name: c.tool, arguments: argsText(c) } }));
      }
      out.push(msg);
      for (const c of calls) {
        for (const t of tools) {
          if (t.call_id !== c.call_id || used.has(t)) continue;
          used.add(t);
          out.push({ role: "tool", tool_call_id: t.call_id, content: t.text });
        }
      }
    });
    for (const t of tools) if (!used.has(t)) out.push({ role: "tool", tool_call_id: t.call_id, content: t.text });
  }

  /** A main request (getArgs' key order). `recorded`: replay only, the messages of Kilo's request this one is
   * compared with, read for clock steps (`recover`); `label` names the request in the notes. */
  body(request: Request, recorded?: Obj[], label = "request"): Obj {
    const gs = groups(request.messages);
    this.stamp(gs);
    if (recorded) this.recover(gs, recorded, label);
    if (this.clock) this.lastBuilt = this.clock();
    const order = gs.map((g) => ({ g, s: this.stored[g.index]! })).sort((x, y) => (earlier(x.s.at, y.s.at) ? -1 : 1));
    const messages: Obj[] = [{ role: "system", content: request.system }];
    for (const { g, s } of order) {
      const m = g.items[0]!;
      if (m.role === "user") {
        // its text parts: the task, then the <environment_details> part (`join: parts`, Fausth 0.7.3)
        const parts = (m as { parts?: string[] }).parts ?? [m.text];
        messages.push({ role: "user", content: parts.map((t) => ({ type: "text", text: t })) });
      } else if (m.role === "assistant") this.assistant(g, s, messages);
      else for (const x of g.items) if (x.role === "tool") messages.push({ role: "tool", tool_call_id: x.call_id, content: x.text });
    }
    const body = this.head();
    if (this.cfg.effort) body.reasoning_effort = this.cfg.effort;
    body.messages = messages;
    if (request.tools.length > 0) {
      body.tools = request.tools.map((t) => ({ type: "function", function: { name: t.name, description: t.description, parameters: t.input } }));
      body.tool_choice = "auto";
    }
    body.stream = true;
    body.stream_options = { include_usage: true };
    return body;
  }

  /** The title request: the title run's system prompt and user text as a string, `reasoning_effort` as given. */
  titleBody(request: Request, effort: string | null): Obj {
    const body = this.head();
    if (effort) body.reasoning_effort = effort;
    const messages: Obj[] = [{ role: "system", content: request.system }];
    for (const m of request.messages) if (m.role === "user") messages.push({ role: "user", content: m.text });
    body.messages = messages;
    body.stream = true;
    body.stream_options = { include_usage: true };
    return body;
  }
}

/** The engine's view of an answer (spec §14): the provider's ids, the model's argument text. An empty argument
 * text is `{}` (the AI SDK parses "" as an empty object); text that isn't JSON is `malformed` (the `input` hook makes
 * it {"value": text}). */
export function toFausth(a: Answer): Obj {
  const out: Obj = { text: a.text };
  if (a.toolCalls.length > 0) {
    out.tool_calls = a.toolCalls.map((c) => {
      if (c.raw.trim() === "") return { tool: c.name, call_id: c.id, args: {} };
      try {
        return { tool: c.name, call_id: c.id, args: JSON.parse(c.raw), raw: c.raw };
      } catch (e) {
        return { tool: c.name, call_id: c.id, malformed: c.raw, parse_error: e instanceof Error ? e.message : String(e) };
      }
    });
  }
  if (a.reasoning) out.reasoning = a.reasoning;
  if (a.usage) out.usage = a.usage;
  if (a.finishReason) out.finish = a.finishReason;
  return out;
}
