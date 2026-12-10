// Qwen Code 0.25.2's Chat Completions wire, as a host adapter for Fausth's neutral request (spec 0.7 §9).
//
// Qwen keeps its history as Gemini Contents (role user/model, parts: text, thought, functionCall, functionResponse) and
// converts them to Chat Completions per request. This module does the same: the neutral messages become Qwen's
// Contents (`QwenWire.contents`), which are curated, given the request-only memory catalog and converted to Qwen's
// messages (`toOpenAI`). Ported from packages/core/src (Apache-2.0, Copyright 2025 Google LLC, Copyright 2025 Qwen):
// core/llm-chat.ts (extractCuratedHistory, appendCuratedContent, the send path's output clamp), memory/request-context.ts,
// core/openaiContentGenerator/converter.ts (processContent, createToolMessage, cleanOrphanedToolCalls,
// mergeConsecutiveAssistantMessages, the chunk reader's text/reasoning path), .../streamingToolCallParser.ts,
// .../trailing-thinking-tag-filter.ts, core/tokenLimits.ts (clampOutputTokensToWindow),
// services/tokenEstimation.ts + compactionInputSlimming.ts (estimators), core/coreToolScheduler.ts (getToolSuggestion),
// memory/extractionAgentPlanner.ts (buildAgentHistory), core/environmentContext.ts (stripSystemReminderBlocks).
//
// What the engine can't say and this module stands in for (NOTES.md gaps): the first user message's separate parts
// (gap 3), the request-only memory catalog (gap 4), the compaction's acknowledgement and restored files (gap 7), the
// extraction agent's inherited history (gap 8), max_tokens per request (gap 9), the unknown-tool suggestion (gap 6).
import { jsonrepair } from "jsonrepair";
import type { Message, Request, ToolCall } from "#fausth/render.js";
import { argsText } from "#fausth/render.js";

export type Obj = Record<string, any>;

export interface Part {
  text?: string;
  thought?: boolean;
  functionCall?: { id?: string; name: string; args: Obj; text: string };
  functionResponse?: { id: string; name: string; response: { output?: string; error?: string } };
}
export interface Content { role: "user" | "model"; parts: Part[] }

// ---------------------------------------------------------------- the stream reader

const CUMULATIVE_DETECTION_WINDOW_BYTES = 1024;
const CUMULATIVE_DELTA_EXACT_REPEAT_MIN_LENGTH = 64;
interface DeltaState { emittedText: string; emittedLength: number; cumulativeMode: boolean }

/** converter.ts normalizeStreamingTextDelta: a provider that sends cumulative snapshots instead of deltas. */
function normalizeDelta(raw: string, s: DeltaState): string {
  if (raw.length === 0) return "";
  if (s.emittedText.length === 0) {
    s.emittedText = raw;
    s.emittedLength = raw.length;
    return raw;
  }
  if (s.cumulativeMode) {
    if (raw.startsWith(s.emittedText)) {
      const suffix = raw.slice(s.emittedText.length);
      s.emittedText = raw;
      s.emittedLength = raw.length;
      return suffix;
    }
    if (s.emittedText.startsWith(raw)) return "";
    s.cumulativeMode = false;
    s.emittedText = raw;
    s.emittedLength += raw.length;
    return raw;
  }
  if (raw.length > s.emittedText.length && raw.startsWith(s.emittedText)) {
    const baselineLen = s.emittedText.length;
    const frozen = baselineLen >= CUMULATIVE_DETECTION_WINDOW_BYTES && s.emittedLength > baselineLen;
    const sliceFrom = frozen ? s.emittedLength : baselineLen;
    if (raw.length > sliceFrom) {
      const suffix = raw.slice(sliceFrom);
      s.emittedText = raw;
      s.emittedLength = raw.length;
      s.cumulativeMode = true;
      return suffix;
    }
  }
  if (raw === s.emittedText) {
    if (raw.length >= CUMULATIVE_DELTA_EXACT_REPEAT_MIN_LENGTH) {
      s.cumulativeMode = true;
      return "";
    }
    s.emittedLength += raw.length;
    return raw;
  }
  if (s.emittedText.length < CUMULATIVE_DETECTION_WINDOW_BYTES) s.emittedText += raw;
  s.emittedLength += raw.length;
  return raw;
}

const CLOSING_TAG_LINE = /\r?\n[ \t]*<\/(think|thinking)[ \t]*>[ \t\r\n]*$/i;
const RELEASED_CLOSING_MARKUP = /<\//;
const LITERAL_OPENING_MARKUP = /<(?!(?:t|th|thi|thin|thinki|thinkin)\s*(?=<|$)|think(?=$)|thinking(?=$))[a-z!?]/i;

/** trailing-thinking-tag-filter.ts: drops a trailing `\n</think>` line from content (the default provider's
 * contentOnlyThinkingTagLeaks). Verbatim port. */
class TrailingThinkingTagFilter {
  private pending = "";
  private hasVisibleText = false;
  private literalContent = false;
  private markerTail = "";
  private emittedTail = "";
  private previousLineBlank = true;
  private currentLineBlank = true;
  private lineIndent = 0;
  sanitized = false;

  parse(text: string, final: boolean, completed: boolean): string {
    this.pending += text;
    const markers = this.markerTail + text;
    this.literalContent ||= /`|~{3}/.test(markers) || LITERAL_OPENING_MARKUP.test(markers);
    this.markerTail = markers.replace(/\s+$/, " ").slice(-12);
    for (const ch of text) {
      if (ch === "\n") {
        this.previousLineBlank = this.currentLineBlank;
        this.currentLineBlank = true;
        this.lineIndent = 0;
      } else if (this.currentLineBlank && /[ \t\r]/.test(ch)) {
        if (ch !== "\r") this.lineIndent = Math.min(4, this.lineIndent + (ch === "\t" ? 4 - (this.lineIndent % 4) : 1));
      } else {
        this.literalContent ||= this.currentLineBlank && this.previousLineBlank && this.lineIndent >= 4;
        this.currentLineBlank = false;
      }
    }
    const closing = CLOSING_TAG_LINE.exec(this.pending);
    let start = closing?.index ?? this.pending.lastIndexOf("\n");
    if (!closing && this.pending.endsWith("\r")) start = Math.max(start, this.pending.length - 1);
    else if (!closing && this.pending[start - 1] === "\r") start--;
    if (!closing && start >= 0) {
      const candidate = this.pending.slice(start).trimStart();
      if (!["</think>", "</thinking>"].some((t) => t.startsWith(candidate.toLowerCase()))
        && !/^<\/(?:think|thinking)[ \t]*>?[ \t\r\n]*$/i.test(candidate)) start = -1;
    }
    const prefix = start >= 0 ? this.pending.slice(0, start) : this.pending;
    this.literalContent ||= RELEASED_CLOSING_MARKUP.test(this.emittedTail + prefix);
    const eligible = !this.literalContent && start >= 0 && (this.hasVisibleText || /\S/.test(prefix)) && this.pending.length - start <= 128;
    if (eligible && (!final || (completed && closing))) {
      if (final && closing) this.sanitized = true;
      this.pending = final ? "" : this.pending.slice(start);
      this.hasVisibleText ||= /\S/.test(prefix);
      this.emittedTail = (this.emittedTail + prefix).slice(-12);
      return prefix;
    }
    const result = this.pending;
    this.pending = "";
    this.literalContent ||= RELEASED_CLOSING_MARKUP.test(this.emittedTail + result);
    this.hasVisibleText ||= /\S/.test(result);
    this.emittedTail = (this.emittedTail + result).slice(-12);
    return result;
  }
}

const THINKING_TAG = /<\/?think(?:ing)?\s*>/i;

/** streamingToolCallParser.ts StreamingToolCallParser, ported for the paths a Chat Completions stream takes. */
export class ToolCallParser {
  private buffers = new Map<number, string>();
  private depths = new Map<number, number>();
  private inStrings = new Map<number, boolean>();
  private escapes = new Map<number, boolean>();
  private meta = new Map<number, { id?: string; name?: string }>();
  private nameless = new Set<number>();
  private idToIndex = new Map<string, number>();
  private remaps = new Map<number, number>();
  private nextAvailable = 0;
  conflicting = false;

  addChunk(index: number, chunk: string, id?: string, name?: string): void {
    const validName = name?.trim() || undefined;
    if (!Number.isSafeInteger(index) || index < 0) {
      this.conflicting = true;
      return;
    }
    if (!id && !validName && !chunk.trim()) {
      const depth = this.depths.get(index) ?? 0;
      const inString = this.inStrings.get(index) ?? false;
      if (!this.buffers.has(index) || (depth === 0 && !inString)) return;
    }
    let actual = index;
    const knownId = Boolean(id && this.idToIndex.has(id));
    const existingName = this.meta.get(index)?.name;
    const nameOnly = Boolean(validName && chunk.length === 0 && (!existingName || existingName === validName));
    const parses = (b: string) => { try { JSON.parse(b); return true; } catch { return false; } };
    if (id) {
      if (this.idToIndex.has(id)) actual = this.idToIndex.get(id)!;
      else if (this.remaps.has(index) && !this.meta.get(this.remaps.get(index)!)?.id) {
        actual = this.remaps.get(index)!;
        this.idToIndex.set(id, actual);
      } else {
        if (this.buffers.has(index)) {
          const buf = this.buffers.get(index)!;
          const depth = this.depths.get(index)!;
          const m = this.meta.get(index);
          if (m?.id && m.id !== id) {
            let complete = depth === 0;
            if (complete && buf.trim() && !parses(buf)) complete = false;
            if (complete) {
              actual = 0;
              while (this.buffers.has(actual)) actual += 1;
              if (!m.name) this.conflicting = true;
            } else this.conflicting = true;
          }
        }
        this.idToIndex.set(id, actual);
      }
    } else if (!nameOnly) {
      if (this.remaps.has(index)) {
        actual = this.remaps.get(index)!;
        const buf = this.buffers.get(actual)!;
        if (this.depths.get(actual)! === 0 && buf.trim() && parses(buf)) actual = this.mostRecentIncomplete();
      } else if (this.buffers.has(index)) {
        const buf = this.buffers.get(index)!;
        const depth = this.depths.get(index)!;
        if (depth > 0 || !buf.trim()) actual = index;
        else actual = parses(buf) ? this.mostRecentIncomplete() : index;
      }
    }
    if (!this.buffers.has(actual)) {
      this.buffers.set(actual, "");
      this.depths.set(actual, 0);
      this.inStrings.set(actual, false);
      this.escapes.set(actual, false);
      this.meta.set(actual, {});
    }
    const buffer = this.buffers.get(actual)!;
    const m = this.meta.get(actual)!;
    if (chunk.length === 0 && (id || validName)) {
      if (id) m.id = id;
      if (validName && !m.name) m.name = validName;
      if (!m.name && m.id) this.nameless.add(actual);
      else this.nameless.delete(actual);
      if (actual !== index) this.remaps.set(index, actual);
      return;
    }
    if (knownId && this.depths.get(actual)! === 0 && buffer.trim() && parses(buffer)) return;
    const identityChanged = Boolean(id && m.id && m.id !== id);
    if (id) m.id = id;
    if (validName) {
      if (!identityChanged && m.name && m.name !== validName) this.conflicting = true;
      else m.name = validName;
    }
    if (actual !== index) this.remaps.set(index, actual);
    const next = buffer + chunk;
    this.buffers.set(actual, next);
    if (!m.name && (m.id || /\S/.test(next))) this.nameless.add(actual);
    else this.nameless.delete(actual);
    let depth = this.depths.get(actual)!;
    let inString = this.inStrings.get(actual)!;
    let escape = this.escapes.get(actual)!;
    for (const ch of chunk) {
      if (!inString) {
        if (ch === "{" || ch === "[") depth++;
        else if (ch === "}" || ch === "]") depth--;
      }
      if (ch === '"' && !escape) inString = !inString;
      escape = ch === "\\" && !escape;
    }
    this.depths.set(actual, depth);
    this.inStrings.set(actual, inString);
    this.escapes.set(actual, escape);
  }

  hasNameless(): boolean {
    return this.nameless.size > 0;
  }

  /** getCompletedToolCalls: calls with a name, ids unique, the buffer as the model sent it. */
  completed(): { id?: string; name: string; buffer: string; inString: boolean }[] {
    const out: { id?: string; name: string; buffer: string; inString: boolean }[] = [];
    const emitted = new Set<string>();
    for (const [index, buffer] of this.buffers.entries()) {
      const m = this.meta.get(index);
      if (!m?.name) continue;
      if (m.id) {
        if (emitted.has(m.id)) continue;
        emitted.add(m.id);
      }
      out.push({ id: m.id, name: m.name, buffer, inString: this.inStrings.get(index) ?? false });
    }
    return out;
  }

  private nextAvailableIndex(): number {
    while (this.buffers.has(this.nextAvailable)) {
      const buf = this.buffers.get(this.nextAvailable)!;
      const m = this.meta.get(this.nextAvailable);
      if (!m?.name || this.depths.get(this.nextAvailable)! > 0 || !m?.id) return this.nextAvailable;
      if (buf.trim()) {
        try { JSON.parse(buf); } catch { return this.nextAvailable; }
      }
      this.nextAvailable++;
    }
    return this.nextAvailable++;
  }

  private mostRecentIncomplete(): number {
    let max = -1;
    for (const [index, buf] of this.buffers.entries()) {
      const m = this.meta.get(index);
      if (m?.id && (this.depths.get(index)! > 0 || (!buf.trim() && !m?.name))) max = Math.max(max, index);
      else if (buf.trim()) {
        try { JSON.parse(buf); } catch { max = Math.max(max, index); }
      }
    }
    return max >= 0 ? max : this.nextAvailableIndex();
  }
}

/** How Qwen reads a call's argument text (getCompletedToolCalls): JSON, else with an unclosed string closed, else
 * jsonrepair (utils/safeJsonParse.ts), else {}; a value that isn't an object becomes {}. */
export function qwenArgs(buffer: string, inString: boolean): { args: Obj; how: "json" | "closed" | "jsonrepair" | "fallback" | "empty" } {
  if (!buffer.trim()) return { args: {}, how: "empty" };
  const object = (v: unknown) => (typeof v === "object" && v !== null && !Array.isArray(v) ? (v as Obj) : undefined);
  try {
    const v = JSON.parse(buffer);
    return object(v) ? { args: v, how: "json" } : { args: {}, how: "fallback" };
  } catch { /* below */ }
  if (inString) {
    try {
      const v = JSON.parse(buffer + '"');
      return object(v) ? { args: v, how: "closed" } : { args: {}, how: "fallback" };
    } catch { /* below */ }
  }
  try {
    const v = JSON.parse(jsonrepair(buffer));
    return object(v) ? { args: v, how: "jsonrepair" } : { args: {}, how: "fallback" };
  } catch {
    return { args: {}, how: "fallback" };
  }
}

/** A model reply as Qwen's stream reader assembles it. */
export interface Answer {
  text: string;
  reasoning: string;
  calls: { id?: string; name: string; buffer: string; inString: boolean }[];
  finish: string | null;
  usage: Obj | null;
  /** A path of Qwen's reader this rebuild doesn't port (leaked think tags, nameless calls, an error frame). */
  notPorted?: string;
}

/** SSE as the OpenAI SDK 5.x decodes it: blank-line separated events, data lines joined by "\n", `[DONE]` ends. */
export function sseData(body: string): string[] {
  const out: string[] = [];
  let data: string[] = [];
  const flush = () => {
    if (data.length) out.push(data.join("\n"));
    data = [];
  };
  for (const line of body.replaceAll("\r\n", "\n").split("\n")) {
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

export function parseStream(body: string): Answer {
  const a: Answer = { text: "", reasoning: "", calls: [], finish: null, usage: null };
  const parser = new ToolCallParser();
  const textState: DeltaState = { emittedText: "", emittedLength: 0, cumulativeMode: false };
  const reasoningState: DeltaState = { emittedText: "", emittedLength: 0, cumulativeMode: false };
  const filter = new TrailingThinkingTagFilter();
  let tagInReasoning = false;
  let rawText = "";
  for (const data of sseData(body)) {
    if (data === "[DONE]") break;
    let chunk: Obj;
    try {
      chunk = JSON.parse(data);
    } catch {
      a.notPorted ??= "a stream frame that isn't JSON";
      continue;
    }
    if (chunk.error) {
      a.notPorted ??= `an error frame in the stream (${JSON.stringify(chunk.error).slice(0, 120)})`;
      continue;
    }
    if (chunk.usage) a.usage = chunk.usage;
    const choice = chunk.choices?.[0];
    if (!choice) continue;
    const delta = choice.delta ?? {};
    const reasoning = delta.reasoning_content ?? delta.reasoning;
    if (typeof reasoning === "string" && THINKING_TAG.test(reasoning)) tagInReasoning = true;
    const finish: string | null = choice.finish_reason ?? null;
    const completedNormally = (["stop", "tool_calls", "function_call"].includes(String(finish ?? "stop").toLowerCase())) && !tagInReasoning;
    if (typeof delta.content === "string") {
      rawText += delta.content;
      const norm = normalizeDelta(delta.content, textState);
      if (norm || finish) a.text += filter.parse(norm, Boolean(finish) || tagInReasoning, completedNormally && !tagInReasoning);
    } else if (finish) {
      a.text += filter.parse("", true, completedNormally && !tagInReasoning);
    }
    if (typeof reasoning === "string") {
      const norm = normalizeDelta(reasoning, reasoningState);
      if (norm) a.reasoning += norm;
    }
    for (const tc of delta.tool_calls ?? []) {
      const index = tc.index ?? 0;
      parser.addChunk(index, tc.function?.arguments ? tc.function.arguments : "", tc.id, tc.function?.name);
    }
    if (finish && a.finish === null) a.finish = finish;
  }
  a.calls = parser.completed();
  if (parser.hasNameless()) a.notPorted ??= "a tool call without a name (Qwen treats the stream as invalid)";
  if (parser.conflicting) a.notPorted ??= "conflicting tool call identities in the stream";
  if (tagInReasoning) a.notPorted ??= "think tags in the reasoning";
  // Leaked tags other than the trailing `\n</think>` line the filter drops: Qwen's candidate logic, not ported.
  if (THINKING_TAG.test(a.text) || (THINKING_TAG.test(rawText) && !filter.sanitized) || /^\s*</.test(rawText) && THINKING_TAG.test(rawText))
    a.notPorted ??= "think tags in the content";
  return a;
}

// ---------------------------------------------------------------- estimates and the output clamp

/** compactionInputSlimming.ts estimatePartChars, for the parts this rebuild makes. */
export function partChars(p: Part): number {
  if (typeof p.text === "string") return p.text.length;
  if (p.functionResponse) {
    const r = p.functionResponse.response;
    return (typeof r.output === "string" ? r.output.length : typeof r.error === "string" ? r.error.length : 0) + 64;
  }
  if (p.functionCall) {
    // JSON.stringify(part): {"functionCall":{"id":…,"name":…,"args":…}}
    const fc = p.functionCall;
    return `{"functionCall":{${fc.id !== undefined ? `"id":${JSON.stringify(fc.id)},` : ""}"name":${JSON.stringify(fc.name)},"args":${fc.text}}}`.length;
  }
  return 2;
}
export const contentTokens = (contents: Content[]) => Math.ceil(contents.reduce((s, c) => s + c.parts.reduce((t, p) => t + partChars(p), 0), 0) / 4);

/** tokenLimits.ts clampOutputTokensToWindow. */
export function clampOutput(ceiling: number, window: number, prompt: number): number {
  const room = window - prompt - Math.max(10_000, Math.round(0.05 * window));
  const floor = Math.max(1, Math.min(4_000, window - prompt));
  return Math.min(ceiling, Math.max(floor, room));
}

/** One chat's token counts (LlmChat lastPromptTokenCount / lastOutputTokenCount / estimated). */
export class TokenState {
  lastPrompt = 0;
  lastOutput = 0;
  estimated = false;
  /** llm-chat.ts: a reply's usage, when it has a prompt count. */
  fromUsage(u: Obj | null | undefined): void {
    if (!u) return;
    const prompt = u.prompt_tokens || 0;
    const completion = u.completion_tokens || 0;
    const total = u.total_tokens || 0;
    const breakdown = total === 0 || prompt !== 0 || completion !== 0;
    const last = breakdown ? prompt : total;
    if (!last) return;
    this.lastPrompt = last;
    this.estimated = false;
    this.lastOutput = breakdown ? Math.max(0, total - prompt) : 0;
  }
  set(count: number, estimated: boolean): void {
    this.lastPrompt = count;
    this.estimated = estimated;
    this.lastOutput = 0;
  }
  /** estimatePromptTokens: the effective prompt of a send (history only when no count was reported yet). */
  effective(history: Content[], user: Content): number {
    return this.lastPrompt > 0 ? this.lastPrompt + this.lastOutput + contentTokens([user]) : contentTokens([...history, user]);
  }
  /** The send path's prompt size for the clamp: the conservative estimate, + 20,000 while estimate-derived. */
  forClamp(history: Content[], user: Content): number {
    const base = this.lastPrompt > 0 ? this.lastPrompt + this.lastOutput + Math.ceil(contentTokens([user]) * 1.5) : this.effective(history, user);
    return base + (this.lastPrompt === 0 || this.estimated ? 20_000 : 0);
  }
}

// ---------------------------------------------------------------- Contents → Chat Completions

const SYSTEM_REMINDER_OPEN = "<system-reminder>";
const SYSTEM_REMINDER_CLOSE = "</system-reminder>";

/** environmentContext.ts stripSystemReminderBlocks. */
export function stripReminders(text: string): string {
  let out = "";
  let offset = 0;
  while (offset < text.length) {
    const open = text.indexOf(SYSTEM_REMINDER_OPEN, offset);
    if (open === -1) return out + text.slice(offset);
    const close = text.indexOf(SYSTEM_REMINDER_CLOSE, open + SYSTEM_REMINDER_OPEN.length);
    if (close === -1) return out + text.slice(offset, open);
    out += text.slice(offset, open);
    offset = close + SYSTEM_REMINDER_CLOSE.length;
  }
  return out;
}

/** extractCuratedHistory + appendCuratedContent: consecutive user Contents merge; model Contents without parts go. */
export function curate(contents: Content[]): Content[] {
  const out: Content[] = [];
  for (const c of contents) {
    const last = out.at(-1);
    if (c.role === "user" && last?.role === "user") out[out.length - 1] = { role: "user", parts: [...last.parts, ...c.parts] };
    else if (c.role === "model" && c.parts.length === 0) continue;
    else out.push(c);
  }
  return out;
}

/** memory/request-context.ts appendAutoMemoryContext. */
export function withCatalog(contents: Content[], catalog: string): Content[] {
  if (!catalog) return contents;
  const last = contents.at(-1);
  return last?.role === "user"
    ? [...contents.slice(0, -1), { role: "user", parts: [...last.parts, { text: catalog }] }]
    : [...contents, { role: "user", parts: [{ text: catalog }] }];
}

/** converter.ts processContent for one Content. */
function processContent(c: Content, messages: Obj[]): void {
  const role = c.role === "model" ? "assistant" : "user";
  const contentParts: Obj[] = [];
  const reasoning: string[] = [];
  const toolCalls: Obj[] = [];
  let callIndex = 0;
  const callIds = new Set<string>();
  const responseIds = new Set<string>();
  for (const p of c.parts) {
    if (p.text !== undefined && p.thought) {
      if (role === "assistant" && p.text) reasoning.push(p.text);
    }
    if (p.text && !p.thought) contentParts.push({ type: "text", text: p.text });
    if (p.functionCall && role === "assistant") {
      const id = p.functionCall.id;
      if (id) {
        if (callIds.has(id)) continue;
        callIds.add(id);
      }
      toolCalls.push({ id: id || `call_${callIndex}`, type: "function", function: { name: p.functionCall.name || "", arguments: p.functionCall.text } });
      callIndex += 1;
    }
    if (p.functionResponse && role === "user") {
      const id = p.functionResponse.id;
      if (id) {
        if (responseIds.has(id)) continue;
        responseIds.add(id);
      }
      const r = p.functionResponse.response;
      const text = typeof r.output === "string" ? r.output : typeof r.error === "string" ? r.error : "";
      messages.push({ role: "tool", tool_call_id: id || "", content: text ? [{ type: "text", text }] : "" });
    }
  }
  if (role === "assistant") {
    if (contentParts.length === 0 && toolCalls.length === 0 && reasoning.length === 0) return;
    const text = contentParts.map((p) => p.text).join("");
    const msg: Obj = { role: "assistant", content: text || (reasoning.length > 0 ? "" : null) };
    if (toolCalls.length > 0) msg.tool_calls = toolCalls;
    const r = reasoning.join("");
    if (r) msg.reasoning_content = r;
    messages.push(msg);
    return;
  }
  if (contentParts.length > 0) messages.push({ role: "user", content: contentParts });
}

const hasCalls = (m: Obj) => m.role === "assistant" && Array.isArray(m.tool_calls) && m.tool_calls.length > 0;

/** converter.ts mergeConsecutiveAssistantMessages (string contents only: this rebuild sends no media). */
function mergeAssistants(messages: Obj[]): Obj[] {
  const merged: Obj[] = [];
  for (const m of messages) {
    const last = merged.at(-1);
    if (m.role === "assistant" && last?.role === "assistant") {
      const lastCalls = last.tool_calls ?? [];
      const curCalls = m.tool_calls ?? [];
      const text = [typeof last.content === "string" ? last.content : "", typeof m.content === "string" ? m.content : ""].filter(Boolean).join("");
      last.content = text || null;
      if (lastCalls.length + curCalls.length > 0) last.tool_calls = [...lastCalls, ...curCalls];
      const r = [last.reasoning_content, m.reasoning_content].filter(Boolean).join("");
      if (r) last.reasoning_content = r;
      continue;
    }
    merged.push(m);
  }
  return merged;
}

/** converter.ts cleanOrphanedToolCalls: calls without an adjacent result and results without their call go. */
function cleanOrphans(messages: Obj[]): Obj[] {
  const valid = new Map<number, Obj[]>();
  const responses = new Map<number, number[]>();
  const surviving = new Set<string>();
  messages.forEach((m, index) => {
    if (!hasCalls(m)) return;
    const candidates: Obj[] = [];
    const ids = new Set<string>();
    for (const tc of m.tool_calls) {
      if (!tc.id || surviving.has(tc.id) || ids.has(tc.id)) continue;
      ids.add(tc.id);
      candidates.push(tc);
    }
    const adjacent = new Set<string>();
    const idx: number[] = [];
    for (let n = index + 1; n < messages.length; n++) {
      const next = messages[n]!;
      if (next.role === "tool") {
        if (next.tool_call_id && ids.has(next.tool_call_id) && !adjacent.has(next.tool_call_id)) {
          adjacent.add(next.tool_call_id);
          idx.push(n);
        }
        continue;
      }
      if (next.role === "assistant" && !hasCalls(next)) continue;
      break;
    }
    const ok = candidates.filter((tc) => adjacent.has(tc.id));
    for (const tc of ok) surviving.add(tc.id);
    valid.set(index, ok);
    responses.set(index, idx);
  });
  const emitted = new Set<number>();
  const cleaned: Obj[] = [];
  messages.forEach((m, index) => {
    if (emitted.has(index)) return;
    if (hasCalls(m)) {
      const ok = valid.get(index) ?? [];
      if (ok.length > 0) {
        cleaned.push({ ...m, tool_calls: ok });
        for (const r of responses.get(index) ?? []) {
          cleaned.push(messages[r]!);
          emitted.add(r);
        }
      } else if ((typeof m.content === "string" && m.content.trim()) || m.reasoning_content) {
        const copy = { ...m };
        delete copy.tool_calls;
        cleaned.push(copy);
      }
    } else if (m.role === "tool") {
      // an orphaned result: dropped
    } else cleaned.push(m);
  });
  return cleaned;
}

/** convertLlmRequestToOpenAI: system, the Contents, assistants merged, orphans cleaned, merged again. */
export function toOpenAI(system: string, contents: Content[]): Obj[] {
  let messages: Obj[] = [{ role: "system", content: system }];
  for (const c of contents) processContent(c, messages);
  messages = mergeAssistants(messages);
  messages = cleanOrphans(messages);
  return mergeAssistants(messages);
}

// ---------------------------------------------------------------- the unknown-tool suggestion

function levenshtein(a: string, b: string): number {
  if (a === b) return 0;
  const row = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    let prev = row[0]!;
    row[0] = i;
    for (let j = 1; j <= b.length; j++) {
      const tmp = row[j]!;
      row[j] = Math.min(row[j]! + 1, row[j - 1]! + 1, prev + (a[i - 1] === b[j - 1] ? 0 : 1));
      prev = tmp;
    }
  }
  return row[b.length]!;
}

/** coreToolScheduler.ts getToolSuggestion over Qwen's whole registry (deferred tools included), in registry order. */
export function toolSuggestion(name: string, registry: string[], topN = 3): string {
  const matches = registry.map((n) => ({ name: n, distance: levenshtein(name, n) }));
  matches.sort((a, b) => {
    const ap = name.startsWith(a.name);
    const bp = name.startsWith(b.name);
    if (ap !== bp) return ap ? -1 : 1;
    return a.distance - b.distance;
  });
  const top = matches.slice(0, topN);
  if (top.length === 0) return "";
  const names = top.map((m) => `"${m.name}"`).join(", ");
  return top.length > 1 ? ` Did you mean one of: ${names}?` : ` Did you mean ${names}?`;
}

// ---------------------------------------------------------------- the wire

export interface WireConfig {
  model: string;
  /** settings.json samplingParams, spread into the body before max_tokens ({reasoning_effort: "high"}). */
  sampling: Obj;
  window: number;
  ceiling: number;
}

/** What a compaction left that the engine's one replacing message doesn't say (gap 7). */
export interface CompactionMark { fileBlocks: string[] }

/** A send's output budget, kept for the retries of the same send (invalid streams, the escalation). */
export interface SendState { maxTokens: number; promptForClamp: number; escalated: boolean; invalidRetries: number }

/** One LlmChat (the main loop's, or the extraction agent's): its token counts, the current send, the last reply. */
export class ChatState {
  readonly tokens = new TokenState();
  send?: SendState;
  /** Set by the reply check for the next model call: the same send again (`escalate`: with the raised budget). */
  retry?: "same" | "escalate";
  last?: Answer;
}

export class QwenWire {
  /** The first user message's parts, by the text the engine renders them as (joined with "\n\n"). */
  readonly firstParts = new Map<string, string[]>();
  /** The context parts of the first message (skills, environment, git, deferred tools): the chat's initial history. */
  readonly initialParts = new Set<string>();
  readonly summaries = new Map<string, CompactionMark>();
  /** Whether a call's result was Qwen's `output` (true) or `error`. */
  catalog = "";
  /** Deferred tools: declared to the engine so a direct call runs, left out of the request's `tools` (gap 11). */

  constructor(readonly cfg: WireConfig) {}

  /** The neutral messages as Qwen's Contents (not yet curated). */
  contents(messages: Message[]): Content[] {
    const out: Content[] = [];
    let mergeAck = false;
    for (let i = 0; i < messages.length; i++) {
      const m = messages[i]!;
      if (m.role === "user") {
        const parts = this.firstParts.get(m.text);
        if (parts) {
          const initial = parts.filter((p) => this.initialParts.has(p));
          const turn = parts.filter((p) => !this.initialParts.has(p));
          if (initial.length) out.push({ role: "user", parts: initial.map((text) => ({ text })) });
          out.push({ role: "user", parts: turn.map((text) => ({ text })) });
          continue;
        }
        const mark = this.summaries.get(m.text);
        out.push({ role: "user", parts: [{ text: m.text }] });
        if (mark) {
          const next = messages[i + 1];
          if (mark.fileBlocks.length > 0) {
            out.push({ role: "model", parts: [{ text: "Got it. Thanks for the additional context!" }] });
            out.push({ role: "user", parts: mark.fileBlocks.map((text) => ({ text })) });
          } else if (next?.role === "assistant" && next.tool_calls.length > 0) mergeAck = true;
          else out.push({ role: "model", parts: [{ text: "Got it. Thanks for the additional context!" }] });
        }
        continue;
      }
      if (m.role === "assistant") {
        const parts: Part[] = [];
        if (mergeAck) {
          parts.push({ text: "Got it. Thanks for the additional context!" });
          for (const c of m.tool_calls) parts.push({ functionCall: call(c) });
          mergeAck = false;
        } else {
          if (m.reasoning) parts.push({ text: m.reasoning, thought: true });
          if (m.text) parts.push({ text: m.text });
          for (const c of m.tool_calls) parts.push({ functionCall: call(c) });
        }
        out.push({ role: "model", parts });
        continue;
      }
      if (m.role !== "tool") continue; // a context message (Fausth 0.7.2): Qwen has none
      const ok = (m as { ok?: boolean }).ok !== false; // a failed result is `ok: false` (Fausth 0.7.3 §9)
      const text = m.text;
      const part: Part = { functionResponse: { id: m.call_id, name: m.tool, response: ok ? { output: text } : { error: text } } };
      const last = out.at(-1);
      // Qwen sends a step's results as one user Content
      if (last?.role === "user" && last.parts.every((p) => p.functionResponse)) last.parts.push(part);
      else out.push({ role: "user", parts: [part] });
    }
    return out;
  }

  /** The newest user Content of a send (Qwen's `userContent`) and what precedes it. */
  split(contents: Content[]): { history: Content[]; user: Content } {
    // the first send: the initial context is history, the date reminder and the task are the message
    const last = contents.at(-1);
    if (!last || last.role !== "user") return { history: contents, user: { role: "user", parts: [] } };
    return { history: curate(contents.slice(0, -1)), user: last };
  }

  /** The main request body (pipeline.buildRequest + the default provider: key order model, messages, sampling
   * params, max_tokens, stream, stream_options, tools). */
  body(request: Request, maxTokens: number, catalog = this.catalog): Obj {
    const contents = withCatalog(curate(this.contents(request.messages)), catalog);
    return this.wrap(request, toOpenAI(request.system, contents), maxTokens);
  }

  wrap(request: Request, messages: Obj[], maxTokens: number, withTools = true): Obj {
    const body: Obj = { model: this.cfg.model, messages, ...this.cfg.sampling, max_tokens: maxTokens, stream: true, stream_options: { include_usage: true } };
    const tools = request.tools.map((t) => ({ type: "function", function: { name: t.name, description: t.description, parameters: t.input } }));
    if (withTools && tools.length > 0) body.tools = tools;
    return body;
  }

  /** The output budget of a new send (llm-chat.ts sendMessageStream), from this chat's token counts. */
  budget(tokens: TokenState, contents: Content[]): SendState {
    const { history, user } = this.split(contents);
    const promptForClamp = tokens.forClamp(history, user);
    return { maxTokens: clampOutput(this.cfg.ceiling, this.cfg.window, promptForClamp), promptForClamp, escalated: false, invalidRetries: 0 };
  }

  /** The escalated budget of a reply cut at the output limit (OUTPUT_TOKEN_CEILING 64,000), or null when it
   * wouldn't raise the budget. */
  escalation(send: SendState, ceiling: number): number | null {
    const raised = clampOutput(ceiling, this.cfg.window, send.promptForClamp);
    return send.maxTokens < raised ? raised : null;
  }
}

function call(c: ToolCall): { id: string; name: string; args: Obj; text: string } {
  return { id: c.call_id, name: c.tool, args: c.args as Obj, text: argsText(c) };
}

// ---------------------------------------------------------------- the extraction's skip rule

const WRITE_TOOLS = new Set(["write_file", "edit", "replace", "create_file"]);

/** memory/manager.ts scheduleExtract: no extraction when the latest turn (after the last user query) holds a
 * successful write of the main agent into either memory directory (historyWritesToMemory). */
export function turnWroteMemory(contents: Content[], roots: string[], cwd: string): boolean {
  const q = contents.findLastIndex((c) => c.role === "user" && c.parts.some((p) => typeof p.text === "string" && p.text.trim().length > 0)
    && !c.parts.some((p) => p.functionResponse));
  const turn = q < 0 ? contents : contents.slice(q + 1);
  const ok = new Set<string>();
  for (const c of turn) for (const p of c.parts) if (p.functionResponse?.id && p.functionResponse.response.error === undefined) ok.add(p.functionResponse.id);
  const under = (path: string) => {
    const abs = path.startsWith("/") ? path : `${cwd}/${path}`;
    const norm = abs.split("/").reduce<string[]>((acc, seg) => (seg === ".." ? acc.slice(0, -1) : seg === "." || seg === "" ? acc : [...acc, seg]), []).join("/");
    return roots.some((r) => `/${norm}` === r || `/${norm}`.startsWith(`${r}/`));
  };
  return turn.some((c) => c.parts.some((p) => {
    const fc = p.functionCall;
    if (!fc) return false;
    let name = fc.name;
    let args = fc.args;
    if (name === "tool_call" && typeof args?.name === "string") {
      name = args.name;
      args = typeof args.arguments === "object" && args.arguments !== null ? args.arguments : {};
    }
    if (name === "manage_memory" && args?.action === "remember") return Boolean(fc.id && ok.has(fc.id));
    if (!WRITE_TOOLS.has(name)) return false;
    const path = args?.file_path ?? args?.path ?? args?.target_file;
    if (typeof path !== "string") return false;
    if (fc.id && !ok.has(fc.id)) return false;
    return under(path);
  }));
}
