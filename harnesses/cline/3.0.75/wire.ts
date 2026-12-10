// Cline CLI 3.0.75's Chat Completions wire, as a host adapter for Fausth's neutral request (spec §9). Provider
// `openai-compatible` → @cline/llms's AI SDK gateway → @ai-sdk/openai-compatible 3.0.67 (`getArgs`, `doStream`,
// `convertToOpenAICompatibleChatMessages`); before every request core's MessageBuilder.buildForApi
// (session/services/message-builder.ts) rewrites the messages. This file ports what lies between the conversation and
// the bytes:
// - the body: `{model, reasoning_effort, messages, tools, tool_choice: "auto", stream: true, stream_options:
//   {include_usage: true}}` (no max_tokens, no temperature; `reasoning_effort` from `--thinking`);
// - messages: system string; user string (or text parts, for a message basic compaction rebuilt); assistant
//   `{content, reasoning_content?, tool_calls?}` with content `null` when it has calls and no text, else the text;
//   `{role: "tool", tool_call_id, content}` per result;
// - buildForApi: user text trimmed (normalizeUserInput), assistant text cut in the middle at 200,000 chars, tool
//   results' strings (each string inside the JSON records of run_commands, read_files, editor and errors) cut in the
//   middle at 8,000 chars (read_files: 50,000) with `\n\n...[truncated <n> chars]...\n\n`. Not ported: the stale-read
//   rewrite (`[outdated - see the latest file content]` once ≥ 64 KiB of superseded reads would be reclaimed), the
//   6 MB total budget, media budgets (NOTES.md gap 8);
// - the stream parser: `reasoning_content`/`reasoning` deltas, `content`, tool calls by index (a call is complete,
//   and later fragments ignored, as soon as its arguments parse as JSON: the AI SDK's isParsableJson rule), the
//   finish reason, usage.
// Apache License 2.0, Copyright 2026 Cline Bot Inc. (the rules ported); the AI SDK is Apache-2.0, Copyright Vercel, Inc.
import type { Request } from "#fausth/render.js";

type Obj = Record<string, any>;

export interface Answer {
  text: string;
  reasoning: string;
  toolCalls: { id: string; name: string; rawArgs: string }[];
  /** The stream's finish_reason as sent, or null when the stream had none. */
  finish: string | null;
  usage: Obj | null;
  /** An HTTP error or an error frame: the reply failed. */
  failure: string | null;
}

export interface WireConfig { model: string; effort: string | null }

const TOOL_RESULT_CHARS = 8_000;
const READ_RESULT_CHARS = 50_000;
const ASSISTANT_TEXT_CHARS = 200_000;
const truncatedMarker = (n: number) => `\n\n...[truncated ${n} chars]...\n\n`;
const assistantMarker = (n: number) => `\n\n...[assistant text truncated: omitted ${n} chars]...\n\n`;

/** message-builder.ts truncateMiddleByChars. */
export function truncateMiddle(text: string, maxChars: number, marker: (n: number) => string = truncatedMarker): string {
  if (text.length <= maxChars) return text;
  const tentative = marker(text.length - maxChars);
  const tentativeKeep = Math.max(0, Math.floor((maxChars - tentative.length) / 2));
  const removed = Math.max(0, text.length - tentativeKeep * 2);
  const m = marker(removed);
  const keep = Math.max(0, Math.floor((maxChars - m.length) / 2));
  return `${text.slice(0, keep)}${m}${keep > 0 ? text.slice(-keep) : ""}`;
}

function truncateNested(value: unknown, max: number): unknown {
  if (typeof value === "string") return truncateMiddle(value, max);
  if (Array.isArray(value)) {
    let changed = false;
    const next = value.map((v) => { const o = truncateNested(v, max); if (o !== v) changed = true; return o; });
    return changed ? next : value;
  }
  if (value !== null && typeof value === "object") {
    let changed = false;
    const next: Obj = {};
    for (const [k, v] of Object.entries(value)) { const o = truncateNested(v, max); if (o !== v) changed = true; next[k] = o; }
    return changed ? next : value;
  }
  return value;
}

/** A tool message's content as buildForApi leaves it: the executor's records (JSON) cut string by string. */
export function toolContent(text: string, tool: string): string {
  const max = tool === "read_files" ? READ_RESULT_CHARS : TOOL_RESULT_CHARS;
  let value: unknown;
  try { value = JSON.parse(text); } catch { return truncateMiddle(text, max); }
  if (value === null || typeof value !== "object") return truncateMiddle(text, max);
  const next = truncateNested(value, max);
  return next === value ? text : JSON.stringify(next);
}

/** shared/src/prompt/format.ts normalizeUserInput, for the texts this run's user messages can hold: trimmed, and
 * `<user_input …>` / `<user_command …>` tags removed (the CLI wraps the task in `<user_input mode="yolo">`). */
export function normalizeUserInput(text: string): string {
  if (!text.trim()) return "";
  let next = text.trim();
  for (const tag of ["user_input", "user_command"]) {
    const re = new RegExp(`^<${tag}[^>]*>([\\s\\S]*)</${tag}>$`);
    const m = re.exec(next);
    next = (m ? m[1]! : next.replace(new RegExp(`<${tag}[^>]*>`, "g"), "")).trim();
  }
  return next;
}

export class ClineWire {
  readonly answers: Answer[] = [];
  /** User texts that go out as text parts (basic compaction's rebuilt messages): joined text → parts. */
  readonly parts = new Map<string, string[]>();
  /** Argument texts the request shows instead of the call's own (a repaired call whose checked arguments differ:
   * NOTES.md gap 5): call id → text. */
  readonly argsText = new Map<string, string>();
  constructor(readonly cfg: WireConfig) {}

  message(m: Request["messages"][number], tools: Map<string, string>): Obj {
    if (m.role === "user") {
      const parts = this.parts.get(m.text);
      if (parts) return { role: "user", content: parts.map((t) => ({ type: "text", text: t })) };
      return { role: "user", content: normalizeUserInput(m.text) };
    }
    if (m.role === "assistant") {
      const text = truncateMiddle(m.text, ASSISTANT_TEXT_CHARS, assistantMarker);
      const msg: Obj = { role: "assistant", content: m.tool_calls.length > 0 && text === "" ? null : text };
      if (m.reasoning) msg.reasoning_content = m.reasoning;
      if (m.tool_calls.length > 0) {
        msg.tool_calls = m.tool_calls.map((c) => {
          tools.set(c.call_id, c.tool);
          const args = this.argsText.get(c.call_id) ?? c.args_text ?? JSON.stringify(c.args);
          return { id: c.call_id, type: "function", function: { name: c.tool, arguments: args } };
        });
      }
      return msg;
    }
    if (m.role === "tool") return { role: "tool", tool_call_id: m.call_id, content: toolContent(m.text, tools.get(m.call_id) ?? m.tool) };
    return { role: m.role, content: m.text };
  }

  body(request: Request): Obj {
    const tools = new Map<string, string>();
    const body: Obj = { model: this.cfg.model };
    if (this.cfg.effort) body.reasoning_effort = this.cfg.effort;
    body.messages = [{ role: "system", content: request.system }, ...request.messages.map((m) => this.message(m, tools))];
    if (request.tools.length > 0) {
      body.tools = request.tools.map((t) => ({ type: "function", function: { name: t.name, description: t.description, parameters: t.input } }));
      body.tool_choice = "auto";
    }
    body.stream = true;
    body.stream_options = { include_usage: true };
    return body;
  }
}

// ---------- the stream (@ai-sdk/openai-compatible doStream) ----------

function parsable(text: string): boolean {
  try { JSON.parse(text); return true; } catch { return false; }
}

export function httpFailure(status: number, body: string): Answer {
  return { text: "", reasoning: "", toolCalls: [], finish: null, usage: null, failure: `HTTP ${status}: ${body.slice(0, 300)}` };
}

export function parseStream(body: string): Answer {
  const a: Answer = { text: "", reasoning: "", toolCalls: [], finish: null, usage: null, failure: null };
  const calls: { id: string; name: string; args: string; done: boolean }[] = [];
  for (const line of body.split("\n")) {
    if (!line.startsWith("data:")) continue;
    const data = line.slice(5).trim();
    if (data === "" || data === "[DONE]") continue;
    let chunk: Obj;
    try { chunk = JSON.parse(data); } catch { a.failure = `stream: unparseable chunk ${data.slice(0, 120)}`; continue; }
    if (chunk.error) { a.failure = `stream error: ${JSON.stringify(chunk.error).slice(0, 300)}`; continue; }
    if (chunk.usage) a.usage = chunk.usage;
    const choice = chunk.choices?.[0];
    if (!choice) continue;
    if (choice.finish_reason != null) a.finish = choice.finish_reason;
    const d = choice.delta;
    if (!d) continue;
    const r = d.reasoning_content ?? d.reasoning;
    if (typeof r === "string") a.reasoning += r;
    if (typeof d.content === "string") a.text += d.content;
    for (const tc of d.tool_calls ?? []) {
      const index = tc.index ?? calls.length;
      if (calls[index] === undefined) {
        calls[index] = { id: tc.id ?? "", name: tc.function?.name ?? "", args: tc.function?.arguments ?? "", done: false };
        const c = calls[index]!;
        if (c.name && c.args && parsable(c.args)) c.done = true;
        continue;
      }
      const c = calls[index]!;
      if (c.done) continue;
      if (tc.function?.arguments != null) c.args += tc.function.arguments;
      if (c.name && parsable(c.args)) c.done = true;
    }
  }
  a.toolCalls = calls.filter((c) => c !== undefined && c.name).map((c) => ({ id: c.id, name: c.name, rawArgs: c.args }));
  return a;
}

/** Cline retries these with the same body: an HTTP error the AI SDK and the runtime retry (408, 409, 429, 5xx),
 * a stream without a finish reason, and an empty reply (the empty-response middleware: no text, reasoning or call).
 * The replay counts the recorded repeats (NOTES.md gap 7). */
export function retryable(a: Answer): boolean {
  if (a.failure) return /^HTTP (408|409|429|5\d\d)\b/.test(a.failure) || a.failure.startsWith("stream");
  if (a.finish === null) return true;
  return a.text === "" && a.reasoning === "" && a.toolCalls.length === 0 && ["stop", "other"].includes(a.finish);
}

/** The engine's view of an answer (spec §14): arguments with the model's text as `raw` (Fausth's `model_order` gives
 * JSON.stringify(JSON.parse(raw)), what Cline sends back); a text that isn't JSON as `malformed`. */
export function toFausth(a: Answer): Obj {
  const out: Obj = { text: a.text };
  if (a.toolCalls.length > 0) {
    out.tool_calls = a.toolCalls.map((c) => {
      try { return { tool: c.name, call_id: c.id, args: JSON.parse(c.rawArgs), raw: c.rawArgs }; } catch (e) {
        return { tool: c.name, call_id: c.id, malformed: c.rawArgs, parse_error: e instanceof Error ? e.message : String(e) };
      }
    });
  }
  if (a.reasoning) out.reasoning = a.reasoning;
  if (a.usage) out.usage = { ...a.usage };
  if (a.finish !== null) out.finish = a.finish;
  if (a.failure) out.failure = a.failure;
  return out;
}
