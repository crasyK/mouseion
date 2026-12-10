// Continue CLI (`cn`) 1.5.47's Chat Completions wire, as a host adapter for Fausth's neutral request (spec §9).
// Ported from cn's source at d3f60ba (extensions/cli/src, bundled into dist/index.js of the npm package with the
// monorepo's core/, packages/openai-adapters, packages/fetch and the `openai` SDK 5.23.2):
// - the body (stream/streamChatResponse.ts processStreamingResponse; openai-adapters OpenAIApi.modifyChatBody;
//   @continuedev/fetch's extraBodyProperties): `model, messages, stream: true, tools, stream_options:
//   {include_usage: true}`, then the config's extraBodyProperties (our `reasoning_effort: "high"`), JSON.stringify;
// - the messages (core/util/messageConversion.ts convertFromUnifiedHistoryWithSystemMessage): one `system` message,
//   user messages as strings, an assistant message `{role, content, tool_calls}` (`content` "" without text, no
//   `tool_calls` key without calls, never reasoning; a reply with neither text nor calls is never stored), tool
//   messages `{role, content, tool_call_id}` in call order;
// - the stream reader (streamChatResponse.ts processChunk, .helpers.ts processToolCallDelta): content deltas
//   concatenated; tool-call deltas grouped by id (a delta without id goes to the id first seen at its index; one with
//   neither is dropped); after every argument delta the whole text is JSON.parse'd and a success replaces the
//   arguments (initially {}); calls without a name are dropped; reasoning and finish_reason ignored;
// - the headers of the OpenAI SDK 5.23.2 as minified in the bundle (`user-agent: ls/JS 5.23.2`), with the SDK's
//   retry count;
// - pruneLastMessage (compaction.ts), which cn applies to the newest history items before a request that its
//   estimate says doesn't fit (NOTES.md gap 9).
// Apache License 2.0: Continue (c) Continue Dev, Inc.; changes: ported to Fausth's request shape.
import { argsText, type Request } from "#fausth/render.js";

type Obj = Record<string, any>;

export interface Usage { prompt_tokens: number; completion_tokens: number }
export interface Call { id: string; name: string; text: string; args: unknown; extra?: unknown }

/** One model answer as cn's stream reader leaves it. */
export interface Answer {
  text: string;
  /** Reasoning deltas, logged (cn ignores them: never stored, never sent back). */
  reasoning: string;
  calls: Call[];
  usage: Usage | null;
  finish: string | null;
  /** The parsed chunks, in order (a retried broken stream keeps them: cn's backoff re-yields into the same reply). */
  chunks: Obj[];
  /** null: a usable reply; else why the request failed (HTTP status 0 for a broken stream). */
  failure: { status: number; message: string } | null;
}

export interface WireConfig {
  model: string;
  /** The config's requestOptions.extraBodyProperties, appended in order (our wrapper: {reasoning_effort: "high"}). */
  extra: Obj;
  /** x-stainless-runtime-version (the Node version cn runs on: v22.23.1 as the wrapper pins it). */
  node: string;
}

// ---------- the stream ----------

/** SSE data payloads as the OpenAI SDK's decoder yields them (events end at a blank line; `data:` lines joined by
 * "\n"; one leading space dropped; comments and other fields skipped). */
export function sseData(body: string): string[] {
  const out: string[] = [];
  let data: string[] = [];
  const flush = () => {
    if (data.length > 0) out.push(data.join("\n"));
    data = [];
  };
  for (const line of body.replaceAll("\r\n", "\n").replaceAll("\r", "\n").split("\n")) {
    if (line === "") { flush(); continue; }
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

/** The chunks the SDK yields for a streamed body, and the error it throws (a frame that isn't JSON, an `error`
 * frame), if any. */
export function chunksOf(body: string): { chunks: Obj[]; error: string | null } {
  const chunks: Obj[] = [];
  for (const data of sseData(body)) {
    if (data.startsWith("[DONE]")) break;
    let chunk: any;
    try {
      chunk = JSON.parse(data);
    } catch (e) {
      return { chunks, error: e instanceof Error ? e.message : String(e) };
    }
    if (chunk && chunk.error) return { chunks, error: typeof chunk.error?.message === "string" ? chunk.error.message : JSON.stringify(chunk.error) };
    chunks.push(chunk);
  }
  return { chunks, error: null };
}

/** cn's reading of the chunks of one reply (all attempts of a retried broken stream, in order). */
export function answerOf(chunks: Obj[], failure: Answer["failure"] = null): Answer {
  let text = "";
  let reasoning = "";
  let usage: Usage | null = null;
  let finish: string | null = null;
  const byId = new Map<string, { id: string; name: string; argumentsStr: string; args: unknown; extra?: unknown }>();
  const indexToId = new Map<number, string>();
  for (const chunk of chunks) {
    if (chunk?.usage) usage = { prompt_tokens: chunk.usage.prompt_tokens || 0, completion_tokens: chunk.usage.completion_tokens || 0 };
    const choice = chunk?.choices?.[0];
    if (!choice) continue;
    if (typeof choice.finish_reason === "string") finish = choice.finish_reason;
    const delta = choice.delta;
    if (!delta) continue;
    for (const f of ["reasoning_content", "reasoning"]) if (typeof delta[f] === "string") reasoning += delta[f];
    if (delta.content) text += delta.content;
    if (delta.tool_calls) {
      for (const tc of delta.tool_calls as Obj[]) {
        let id: string | undefined;
        if (tc.id) {
          id = tc.id as string;
          if (tc.index !== undefined) indexToId.set(tc.index, id);
        } else if (tc.index !== undefined) id = indexToId.get(tc.index);
        if (!id) continue; // "Tool call delta without ID or valid index mapping": dropped
        if (!byId.has(id)) byId.set(id, { id, name: "", argumentsStr: "", args: {} });
        const c = byId.get(id)!;
        if (tc.function?.name) c.name = tc.function.name;
        if (tc.function?.arguments) {
          c.argumentsStr += tc.function.arguments;
          try { c.args = JSON.parse(c.argumentsStr); } catch { /* not complete yet */ }
        }
        if (tc.extra_content) c.extra = tc.extra_content;
      }
    }
  }
  const calls = [...byId.values()].filter((c) => c.name).map((c) => ({ id: c.id, name: c.name, text: c.argumentsStr, args: c.args, extra: c.extra }));
  return { text, reasoning, calls, usage, finish, chunks, failure };
}

export function httpFailure(status: number, body: string): Answer {
  return answerOf([], { status, message: `${status} ${body.slice(0, 200)}` });
}

/** Parse a recorded response: a streamed 200 (its chunks; a broken stream is a failure that keeps them) or an error. */
export function parseResponse(status: number, body: string): Answer {
  if (status !== 200) return httpFailure(status, body);
  const { chunks, error } = chunksOf(body);
  return answerOf(chunks, error ? { status: 0, message: error } : null);
}

// ---------- the body ----------

/** The history items behind the messages (an assistant with calls and its tool messages are one item). */
function items(messages: Obj[]): Obj[][] {
  const out: Obj[][] = [];
  for (const m of messages) {
    if (m.role === "tool" && out.length > 0 && out.at(-1)![0]!.role === "assistant") out.at(-1)!.push(m);
    else out.push([m]);
  }
  return out;
}

/** cn's pruneLastMessage on the history (compaction.ts): drop the last item, or the last two when the one before is
 * an assistant message with calls or a user message. */
export function pruneLast(messages: Obj[]): Obj[] {
  const it = items(messages);
  if (it.length === 0) return messages;
  if (it.length === 1) return [];
  const before = it[it.length - 2]![0]!;
  const n = (before.role === "assistant" && before.tool_calls?.length > 0) || before.role === "user" ? 2 : 1;
  return it.slice(0, -n).flat();
}

export class CnWire {
  readonly answers: Answer[] = [];
  constructor(readonly cfg: WireConfig) {}

  /** extra_content a provider streamed for a call, by the call's id (cn sends it back with the call). */
  private extraFor(id: string): unknown {
    for (let i = this.answers.length - 1; i >= 0; i--) {
      const c = this.answers[i]!.calls.find((x) => x.id === id);
      if (c) return c.extra;
    }
    return undefined;
  }

  /** The provider's id of a call the engine renamed (Fausth 0.7.4 §7: an id an earlier call in the log has gets the
   * engine's `c<seq>-<index>`; KIT's GLM reused a reply's ids in a later reply, and cn sends them as given): the
   * latest answer whose call at that index has the same tool and arguments (as cn writes them back). */
  private providerId(id: string, tool: string, args: string): string {
    const m = /^c\d+-(\d+)$/.exec(id);
    if (!m) return id;
    const i = Number(m[1]);
    for (let k = this.answers.length - 1; k >= 0; k--) {
      const c = this.answers[k]!.calls[i];
      if (c && c.name === tool && JSON.stringify(c.args) === args) return c.id;
    }
    return id;
  }

  /** The history in cn's message form (without the system message). */
  history(request: Request): Obj[] {
    const out: Obj[] = [];
    const ids = new Map<string, string>();
    for (const m of request.messages) {
      if (m.role === "user") out.push({ role: "user", content: m.text });
      else if (m.role === "assistant") {
        if (m.tool_calls.length === 0 && m.text === "") continue; // cn stores no empty reply
        const msg: Obj = { role: "assistant", content: m.text };
        if (m.tool_calls.length > 0) {
          msg.tool_calls = m.tool_calls.map((c) => {
            const id = this.providerId(c.call_id, c.tool, argsText(c));
            const extra = this.extraFor(id);
            ids.set(c.call_id, id);
            return { id, type: "function", function: { name: c.tool, arguments: argsText(c) }, ...(extra ? { extra_content: extra } : {}) };
          });
        }
        out.push(msg);
      } else if (m.role === "tool") out.push({ role: "tool", content: m.text, tool_call_id: ids.get(m.call_id) ?? m.call_id });
      else out.push({ role: m.role, content: m.text }); // context messages: none in this harness
    }
    return out;
  }

  /** The request body. `extra`: user messages after the history (the compaction prompt); `prune`: how many times
   * cn's pruneLastMessage ran on the history before this request (0 unless its estimate said it doesn't fit). */
  body(request: Request, opts: { extra?: string[]; prune?: number } = {}): Obj {
    let history = this.history(request);
    for (let i = 0; i < (opts.prune ?? 0); i++) history = pruneLast(history);
    for (const t of opts.extra ?? []) history.push({ role: "user", content: t });
    const body: Obj = {
      model: this.cfg.model,
      messages: [{ role: "system", content: request.system }, ...history],
      stream: true,
      tools: request.tools.map((t) => ({ type: "function", function: { name: t.name, description: t.description, parameters: t.input } })),
      stream_options: { include_usage: true },
    };
    for (const [k, v] of Object.entries(this.cfg.extra)) body[k] = v;
    return body;
  }

  /** The bytes cn sends: JSON.stringify of the body (the fetch wrapper re-stringifies it once more with the extra
   * properties: the same bytes). */
  bytes(body: Obj): string {
    return JSON.stringify(body);
  }

  /** The headers in the order the proxy receives them (Authorization left out, as the recorder drops it; Host is
   * the proxy's address). */
  headers(bytes: string, retryCount: number): [string, string][] {
    return [
      ["accept", "application/json"],
      ["accept-encoding", "gzip, deflate, br"],
      ["content-length", String(Buffer.byteLength(bytes, "utf8"))],
      ["content-type", "application/json"],
      ["user-agent", "ls/JS 5.23.2"],
      ["x-stainless-arch", "x64"],
      ["x-stainless-lang", "js"],
      ["x-stainless-os", "Linux"],
      ["x-stainless-package-version", "5.23.2"],
      ["x-stainless-retry-count", String(retryCount)],
      ["x-stainless-runtime", "node"],
      ["x-stainless-runtime-version", this.cfg.node],
      ["Host", "*"],
      ["Connection", "keep-alive"],
    ];
  }
}

/** The engine's view of an answer (spec §14 model response): cn's parse as `args`, no `raw` (so `model_order` writes
 * JSON.stringify of it back; JSON.stringify's own reading of non-finite numbers and -0 applied, as cn sends them). */
export function toFausth(a: Answer): Obj {
  const out: Obj = { text: a.text };
  if (a.calls.length > 0) out.tool_calls = a.calls.map((c) => ({ tool: c.name, call_id: c.id, args: JSON.parse(JSON.stringify(c.args) ?? "null") }));
  if (a.reasoning) out.reasoning = a.reasoning;
  if (a.usage) out.usage = { ...a.usage };
  if (a.finish) out.finish = a.finish;
  if (a.failure) out.failure = a.failure.message;
  return out;
}
