// Gemini CLI 0.71.1's wire: the generateContent bodies it writes (through @google/genai 1.30.0) from Fausth's neutral
// request, the SSE answers it reads, and the history rewrites Gemini CLI applies on its side of the request: coalesced
// roles, synthetic thought signatures, the scheduler's result order, masked and collapsed tool outputs (NOTES gaps
// 2-7). Ported from tag v0.71.1: core/geminiChat.ts, context/toolOutputMaskingService.ts,
// context/chatCompressionService.ts, utils/tokenCalculation.ts, utils/tool-utils.ts, scheduler/scheduler.ts.
// Apache-2.0, Copyright 2025 Google LLC (the notice is in NOTES.md).
import type { Request } from "#fausth/render.js";

type Obj = Record<string, any>;
export type Part = Obj;
export interface Content { parts: Part[]; role: "user" | "model" }

export const MODEL = "kit.glm-5.3-flash";
export const SYNTHETIC_THOUGHT_SIGNATURE = "skip_thought_signature_validator";
const UPDATE_TOPIC = "update_topic";

/** generationConfig per settings profile: the first turn keys on Harbor's alias, later turns on the resolved model
 * (GeminiClient.processTurn), which without our wrapper's alias falls back to chat-base (NOTES "For the user" 1). */
const HIGH = { thinkingConfig: { includeThoughts: true, thinkingLevel: "HIGH" } };
const CHAT_BASE = { temperature: 1, topP: 0.95, topK: 64, thinkingConfig: { includeThoughts: true } };
export const PROFILES: Record<string, { first: Obj; later: Obj; alias: string }> = {
  wrapper: { first: HIGH, later: HIGH, alias: "runtime-kit.glm-5.3-flash-high" },
  "harbor-alias": { first: HIGH, later: HIGH, alias: "runtime-kit.glm-5.3-flash-high" },
  harbor: { first: HIGH, later: CHAT_BASE, alias: "runtime-kit.glm-5.3-flash-high" },
  noeffort: { first: CHAT_BASE, later: CHAT_BASE, alias: MODEL },
};

// ---------------------------------------------------------------------------------------------------------------
// The answer: Gemini SSE events as the proxy wrote them
// ---------------------------------------------------------------------------------------------------------------

export interface Call { id: string; name: string; args: Obj }
export interface Answer {
  /** Text of the non-thought text parts of each event, in order (the Content events of Gemini CLI's Turn). */
  chunks: string[];
  text: string;
  thoughts: string;
  hasThoughts: boolean;
  calls: Call[];
  finish?: string;
  usage?: Obj;
  /** An error the SDK raises (a bare JSON error object in the stream, or an HTTP error). */
  error?: { code: number; message: string; status?: string };
}

/** Reads a streamGenerateContent?alt=sse body (`data: <json>` events; a bare `{"error": …}` is an in-stream error). */
export function parseSse(body: string): Answer {
  const a: Answer = { chunks: [], text: "", thoughts: "", hasThoughts: false, calls: [] };
  for (const block of body.split(/\r\n\r\n|\n\n|\r\r/)) {
    const t = block.trim();
    if (!t) continue;
    let obj: Obj;
    try {
      obj = JSON.parse(t.startsWith("data: ") ? t.slice(6) : t);
    } catch {
      continue;
    }
    if (obj.error && typeof obj.error === "object") {
      a.error = { code: Number(obj.error.code), message: String(obj.error.message ?? ""), status: obj.error.status };
      continue;
    }
    const cand = obj.candidates?.[0];
    if (cand?.finishReason) a.finish = String(cand.finishReason);
    if (obj.usageMetadata) a.usage = obj.usageMetadata;
    let chunkText = "";
    for (const p of (cand?.content?.parts ?? []) as Part[]) {
      if (p.thought) {
        a.hasThoughts = true;
        a.thoughts += typeof p.text === "string" ? p.text : "";
      } else if (typeof p.text === "string") chunkText += p.text;
      else if (p.functionCall) a.calls.push({ id: p.functionCall.id, name: p.functionCall.name, args: p.functionCall.args ?? {} });
    }
    if (chunkText) a.chunks.push(chunkText);
    a.text += chunkText;
  }
  return a;
}

/** An HTTP error answer (`{"error": {code, message, status}}`). */
export function httpError(status: number, body: string): Answer {
  let message = body;
  let st: string | undefined;
  try {
    const e = JSON.parse(body).error;
    message = String(e?.message ?? body);
    st = e?.status;
  } catch { /* not JSON */ }
  return { chunks: [], text: "", thoughts: "", hasThoughts: false, calls: [], error: { code: status, message, status: st } };
}

/** The response for Fausth (§14): calls with Gemini's ids and their args as the JSON text of the object. */
export function toFausth(a: Answer): Obj {
  return {
    text: a.text,
    tool_calls: a.calls.map((c) => ({ tool: c.name, args: c.args, raw: JSON.stringify(c.args), call_id: c.id })),
    ...(a.hasThoughts && { reasoning: a.thoughts }),
    ...(a.usage && { usage: a.usage }),
    ...(a.finish && { finish: a.finish }),
    ...(a.error && { failure: `api_error ${a.error.code}: ${a.error.message}` }),
  };
}

// ---------------------------------------------------------------------------------------------------------------
// The request
// ---------------------------------------------------------------------------------------------------------------

/** fast-levenshtein 2.0.6's get(): edit distance in UTF-16 code units. */
function levenshtein(a: string, b: string): number {
  if (a === b) return 0;
  let prev = Array.from({ length: b.length + 1 }, (_, i) => i);
  for (let i = 1; i <= a.length; i++) {
    const cur = [i];
    for (let j = 1; j <= b.length; j++) {
      cur[j] = Math.min(prev[j]! + 1, cur[j - 1]! + 1, prev[j - 1]! + (a[i - 1] === b[j - 1] ? 0 : 1));
    }
    prev = cur;
  }
  return prev[b.length]!;
}

/** tool-utils.ts getToolSuggestion: the three nearest names (stable sort), as the scheduler appends it. */
export function toolSuggestion(name: string, names: string[]): string {
  const m = names.map((n) => ({ n, d: levenshtein(name, n) }));
  m.sort((x, y) => x.d - y.d);
  const top = m.slice(0, 3);
  if (top.length === 0) return "";
  const s = top.map((x) => `"${x.n}"`).join(", ");
  return top.length > 1 ? ` Did you mean one of: ${s}?` : ` Did you mean ${s}?`;
}

export interface WireState {
  /** Responses Gemini CLI rewrote in its stored history (masking, collapsing), by call id: they replace the result. */
  overrides: Map<string, Obj>;
}
export const newState = (): WireState => ({ overrides: new Map() });

/** The neutral request as Gemini CLI's history: contents in order, consecutive roles coalesced (coalesceConsecutiveRoles).
 * `internal`: the ids as Gemini CLI stores them (`<tool>__<id>`, stripped only on the main wire). */
export function historyOf(req: Request, st: WireState, internal = false): Content[] {
  const out: Content[] = [];
  const push = (role: "user" | "model", parts: Part[]) => {
    const last = out.at(-1);
    if (last && last.role === role) last.parts.push(...parts);
    else out.push({ parts, role });
  };
  const id = (name: string, cid: string) => (internal && !cid.startsWith(`${name}__`) ? `${name}__${cid}` : cid);
  const msgs = req.messages as Obj[];
  for (let i = 0; i < msgs.length; i++) {
    const m = msgs[i]!;
    if (m.role === "assistant") {
      const parts: Part[] = [];
      if (m.text) parts.push({ text: m.text });
      for (const c of m.tool_calls as Obj[]) {
        const args = JSON.parse(c.args_text ?? JSON.stringify(c.args));
        parts.push({ functionCall: { id: id(c.tool, c.call_id), args, name: c.tool } });
      }
      push("model", parts);
    } else if (m.role === "tool") {
      // one model turn's results: the scheduler runs update_topic first (scheduler.ts _startBatch), otherwise in order
      const group: Obj[] = [];
      while (i < msgs.length && msgs[i]!.role === "tool") group.push(msgs[i++]!);
      i--;
      const sorted = [...group].sort((a, b) => (a.tool === UPDATE_TOPIC ? -1 : b.tool === UPDATE_TOPIC ? 1 : 0));
      push("user", sorted.map((t) => ({ functionResponse: { id: id(t.tool, t.call_id), name: t.tool, response: responseOf(t, st) } })));
    } else {
      const texts: string[] = m.parts ?? [m.text];
      push("user", texts.map((text) => ({ text })));
    }
  }
  return out;
}

/** A tool message as functionResponse.response: `output`, or `error` for a failed call (its `ok: false`, Fausth 0.7.3). */
function responseOf(t: Obj, st: WireState): Obj {
  const o = st.overrides.get(t.call_id);
  if (o) return o;
  if (t.ok !== false) return { output: t.text };
  let error: string;
  try {
    const e = JSON.parse(t.text);
    error = typeof e?.error === "string" && Object.keys(e).length === 1 ? e.error : t.text;
  } catch {
    error = t.text;
  }
  return { error };
}

/** ensureActiveLoopHasThoughtSignatures: the first functionCall of every model content gets the synthetic signature. */
function withSignatures(contents: Content[]): Content[] {
  return contents.map((c) => {
    if (c.role !== "model") return c;
    const j = c.parts.findIndex((p) => p.functionCall);
    if (j < 0 || c.parts[j]!.thoughtSignature) return c;
    const parts = c.parts.slice();
    parts[j] = { ...parts[j], thoughtSignature: SYNTHETIC_THOUGHT_SIGNATURE };
    return { ...c, parts };
  });
}

/** The SDK's part converter writes members in its own order (partToMldev): functionCall {id, args, name}, then the
 * rest; the CLI's objects are passed through otherwise. */
function partOut(p: Part): Part {
  const o: Part = {};
  if (p.functionCall) o.functionCall = { id: p.functionCall.id, args: p.functionCall.args, name: p.functionCall.name };
  if (p.functionResponse) o.functionResponse = p.functionResponse;
  if (p.text !== undefined) o.text = p.text;
  if (p.thought !== undefined) o.thought = p.thought;
  if (p.thoughtSignature !== undefined) o.thoughtSignature = p.thoughtSignature;
  return o;
}
const contentOut = (c: Content) => ({ parts: c.parts.map(partOut), role: c.role });

function declarations(req: Request): Obj[] {
  return req.tools.map((t) => ({
    name: t.name, description: t.description,
    parametersJsonSchema: t.input, // activate_skill's draft-07 `$schema` is in the file, last (Fausth 0.7.3 §3.2)
  }));
}

/** The main loop's body (streamGenerateContent): what Gemini CLI sends for this neutral request. */
export function mainBody(req: Request, st: WireState, generationConfig: Obj): string {
  let contents = withSignatures(historyOf(req, st));
  // ensureTerminalUserTurn: never needed here (every request ends with a user turn); checked, not repaired
  const last = contents.at(-1);
  if (!last || last.role !== "user") throw new Error("the request doesn't end with a user turn");
  return JSON.stringify({
    contents: contents.map(contentOut),
    systemInstruction: { parts: [{ text: req.system }], role: "user" },
    tools: [{ functionDeclarations: declarations(req) }],
    generationConfig,
  });
}

/** baseLlmClient's side requests (generateContent): contents as given, the system instruction, optional tools. */
export function sideBody(contents: Content[], system: string, generationConfig: Obj, tools?: Obj[]): string {
  return JSON.stringify({
    contents: contents.map(contentOut),
    systemInstruction: { parts: [{ text: system }], role: "user" },
    ...(tools && { tools }),
    generationConfig,
  });
}

// ---------------------------------------------------------------------------------------------------------------
// History rewrites at the start of a turn (GeminiClient.tryMaskToolOutputs)
// ---------------------------------------------------------------------------------------------------------------

const PROTECTION_TOKENS = 50_000;
const MIN_PRUNABLE_TOKENS = 30_000;
const MASK_EXEMPT = new Set(["activate_skill", "ask_user", "enter_plan_mode", "exit_plan_mode"]);
const SHELL = "run_shell_command";
export const COLLAPSE_HISTORY_BYTES = 256 * 1024;
const COLLAPSED_MAX_BYTES = 2048;
const EXEMPT_RETRIEVAL_BYTES = 64 * 1024;
const RECENT_TURNS_PROTECTED = 3;
const RETRIEVAL_TOOLS = new Set(["read_file", "read_many_files", "get_internal_docs", "read_mcp_resource", "grep", "rip_grep", "glob", "search_file_content", "find_files"]);

/** tokenCalculation.ts estimateTokenCountSync for one part (chars per token 4). */
function estimateTokens(parts: Part[], depth = 0): number {
  if (depth > 3) return 0;
  let total = 0;
  for (const p of parts) {
    if (typeof p.text === "string") {
      if (p.text.length > 100_000) total += p.text.length / 4;
      else for (let i = 0; i < p.text.length; i++) total += p.text.charCodeAt(i) <= 127 ? 0.25 : 1.5;
    } else if (p.functionResponse) {
      const fr = p.functionResponse;
      total += (fr.name?.length ?? 0) / 4;
      const r = fr.response;
      if (typeof r === "string") total += r.length / 4;
      else if (r !== undefined && r !== null) total += JSON.stringify(r).length / 4;
      if (fr.parts?.length) total += estimateTokens(fr.parts, depth + 1);
    } else total += JSON.stringify(p).length / 4;
  }
  return Math.floor(total);
}

const sanitize = (s: string) => s.replace(/[^a-zA-Z0-9_-]/g, "_");

function simplePreview(content: string): string {
  const lines = content.split("\n");
  if (lines.length <= 20) return content;
  const head = lines.slice(0, 10);
  const tail = lines.slice(-10);
  return `${head.join("\n")}\n\n... [${lines.length - head.length - tail.length} lines omitted] ...\n\n${tail.join("\n")}`;
}

function shellPreview(response: Obj): string {
  const content = response.output || response.stdout || "";
  if (typeof content !== "string") return typeof content === "object" ? JSON.stringify(content) : String(content);
  const parts = content.split(/^(Output|Error|Exit Code|Signal|Background PIDs|Process Group PGID): /m);
  if (parts.length < 3) return simplePreview(content);
  const out: string[] = [];
  if (parts[0]!.trim()) out.push(simplePreview(parts[0]!.trim()));
  for (let i = 1; i < parts.length; i += 2) {
    const name = parts[i]!;
    const section = parts[i + 1]?.trim() || "";
    out.push(name === "Output" ? `Output: ${simplePreview(section)}` : `${name}: ${section}`);
  }
  let preview = out.join("\n");
  const exitCode = response.exitCode ?? response.exit_code;
  const error = response.error;
  if (exitCode !== undefined && exitCode !== 0 && exitCode !== null && !content.includes(`Exit Code: ${exitCode}`)) preview += `\n[Exit Code: ${exitCode}]`;
  if (error && !content.includes(`Error: ${error}`)) preview += `\n[Error: ${error}]`;
  return preview;
}

/** ToolOutputMaskingService.mask over the stored history (internal ids). `pathFor(tool, internalId)` gives the file
 * the output was saved to (its name ends in a Math.random() suffix: from the recording in a replay). Returns the
 * masked responses by internal id. */
export function mask(history: Content[], pathFor: (tool: string, id: string) => string): Map<string, Obj> {
  const out = new Map<string, Obj>();
  if (history.length === 0) return out;
  let cumulative = 0;
  let boundary = false;
  let prunable = 0;
  const items: { part: Part; tokens: number; content: string }[] = [];
  for (let i = history.length - 2; i >= 0; i--) {
    const parts = history[i]!.parts;
    for (let j = parts.length - 1; j >= 0; j--) {
      const part = parts[j]!;
      if (!part.functionResponse) continue;
      const name = part.functionResponse.name;
      if (name && MASK_EXEMPT.has(name)) continue;
      const resp = part.functionResponse.response;
      if (!resp) continue;
      const content = JSON.stringify(resp, null, 2);
      if (!content || content.includes("<tool_output_masked")) continue;
      const tokens = estimateTokens([part]);
      if (!boundary) {
        cumulative += tokens;
        if (cumulative > PROTECTION_TOKENS) {
          boundary = true;
          prunable += tokens;
          items.push({ part, tokens, content });
        }
      } else {
        prunable += tokens;
        items.push({ part, tokens, content });
      }
    }
  }
  if (prunable < MIN_PRUNABLE_TOKENS) return out;
  for (const { part, tokens, content } of items) {
    const fr = part.functionResponse;
    const tool = fr.name || "unknown_tool";
    const filePath = pathFor(tool, fr.id);
    const preview = tool === SHELL ? shellPreview(fr.response ?? {})
      : content.length > 500 ? `${content.slice(0, 250)}\n... [TRUNCATED] ...\n${content.slice(-250)}` : content;
    const snippet = `<tool_output_masked>\n${preview}\n\nOutput too large. Full output available at: ${filePath}\n</tool_output_masked>`;
    const { parts: _p, ...clean } = fr;
    const masked = { ...part, functionResponse: { ...clean, response: { output: snippet } } };
    if (tokens - estimateTokens([masked]) > 0) out.set(fr.id, { output: snippet });
  }
  return out;
}

/** The masked file's name: `<tool>_<call id>_<random>.txt` (sanitized, lower-cased) in the session's tool-outputs. */
export const maskedFileName = (tool: string, id: string, rand: string) => `${sanitize(tool).toLowerCase()}_${sanitize(id).toLowerCase()}_${rand}.txt`;

/** chatCompressionService.ts calculateHistoryByteSize. */
export function historyBytes(history: Content[]): number {
  let bytes = 0;
  for (const turn of history) {
    for (const part of turn.parts) {
      if (part.text) bytes += Buffer.byteLength(part.text, "utf8");
      const r = part.functionResponse?.response;
      if (r) bytes += Buffer.byteLength(typeof r === "string" ? r : JSON.stringify(r), "utf8");
      for (const n of part.functionResponse?.parts ?? []) {
        if (typeof n?.text === "string" && n.text) bytes += Buffer.byteLength(n.text, "utf8");
        if (n?.inlineData?.data) bytes += Buffer.byteLength(n.inlineData.data, "utf8");
      }
      if (part.inlineData?.data) bytes += Buffer.byteLength(part.inlineData.data, "utf8");
    }
  }
  return bytes;
}

function isRetrieval(name?: string): boolean {
  if (!name) return false;
  const n = name.toLowerCase();
  return RETRIEVAL_TOOLS.has(n) || n.endsWith("read_file") || n.endsWith("read_files") || n.endsWith("read_many_files") || n.endsWith("read_resource");
}

const segmenter = new Intl.Segmenter(undefined, { granularity: "grapheme" });

function collapseString(s: string): string {
  const total = Buffer.byteLength(s, "utf8");
  if (total <= COLLAPSED_MAX_BYTES) return s;
  let preview = "";
  let cur = 0;
  for (const { segment } of segmenter.segment(s)) {
    const b = Buffer.byteLength(segment, "utf8");
    if (cur + b > COLLAPSED_MAX_BYTES) break;
    preview += segment;
    cur += b;
  }
  return `${preview}\n... [Tool output collapsed from previous turn: ${total - cur} bytes omitted to conserve memory] ...`;
}

function collapseValue(v: unknown): unknown {
  if (typeof v === "string") return collapseString(v);
  if (Array.isArray(v)) {
    let changed = false;
    const n = v.map((x) => { const c = collapseValue(x); if (c !== x) changed = true; return c; });
    return changed ? n : v;
  }
  if (v && typeof v === "object") {
    let changed = false;
    const copy: Obj = {};
    for (const [k, x] of Object.entries(v)) { const c = collapseValue(x); if (c !== x) changed = true; copy[k] = c; }
    return changed ? copy : v;
  }
  return v;
}

/** collapseOlderFunctionResponses (defaults), over the stored history: the collapsed responses by internal id. */
export function collapse(history: Content[]): Map<string, Obj> {
  const out = new Map<string, Obj>();
  const toolIdx = history.map((c, i) => (c.role === "user" && c.parts.some((p) => p.functionResponse) ? i : -1)).filter((i) => i >= 0);
  if (toolIdx.length <= RECENT_TURNS_PROTECTED) return out;
  const cutoff = toolIdx[toolIdx.length - RECENT_TURNS_PROTECTED]!;
  let remaining = EXEMPT_RETRIEVAL_BYTES;
  const preserved = new Set<number>();
  for (let i = cutoff - 1; i >= 0; i--) {
    if (remaining <= 0) break;
    const turn = history[i]!;
    if (turn.role !== "user") continue;
    if (!turn.parts.some((p) => p.functionResponse && isRetrieval(p.functionResponse.name))) continue;
    const b = historyBytes([turn]);
    if (b <= remaining) { preserved.add(i); remaining -= b; } else { remaining = 0; break; }
  }
  history.forEach((c, idx) => {
    if (idx >= cutoff || c.role !== "user") return;
    for (const p of c.parts) {
      const fr = p.functionResponse;
      if (!fr?.response) continue;
      if (isRetrieval(fr.name) && preserved.has(idx)) continue;
      const n = collapseValue(fr.response);
      if (n !== fr.response) out.set(fr.id, n as Obj);
    }
  });
  return out;
}

/** The ids of the internal history are `<tool>__<id>`: the provider id back. */
export const providerId = (tool: string, id: string) => (id.startsWith(`${tool}__`) ? id.slice(tool.length + 2) : id);

// ---------------------------------------------------------------------------------------------------------------
// The LLM loop check's request (LoopDetectionService.checkForLoopWithLLM)
// ---------------------------------------------------------------------------------------------------------------

const isFunctionCall = (c: Content) => c.role === "model" && c.parts.length > 0 && c.parts.every((p) => p.functionCall);
const isFunctionResponse = (c: Content) => c.role === "user" && c.parts.some((p) => p.functionResponse);

export function loopCheckContents(history: Content[], count: number, taskPrompt: string, userPrompt = ""): Content[] {
  const recent = history.slice(-count);
  while (recent.length > 0 && isFunctionCall(recent.at(-1)!)) recent.pop();
  while (recent.length > 0 && isFunctionResponse(recent[0]!)) recent.shift();
  const contents: Content[] = [
    ...(userPrompt ? [{ role: "user" as const, parts: [{ text: `<original_user_request>\n${userPrompt}\n</original_user_request>` }] }] : []),
    ...recent,
    { role: "user", parts: [{ text: taskPrompt }] },
  ];
  if (contents.length > 0 && isFunctionCall(contents[0]!)) contents.unshift({ role: "user", parts: [{ text: "Recent conversation history:" }] });
  return contents;
}

// ---------------------------------------------------------------------------------------------------------------
// The web tools' side requests (tools/web-search.ts, tools/web-fetch.ts), to gemini-3-flash-preview
// ---------------------------------------------------------------------------------------------------------------

export const WEB_MODEL = "gemini-3-flash-preview";
const WEB_GEN = { temperature: 0, topP: 1 };

export function webSearchBody(query: string, system: string): string {
  return sideBody([{ role: "user", parts: [{ text: query }] }], system, WEB_GEN, [{ googleSearch: {} }]);
}

/** web-fetch.ts: the prompt with its URLs (sanitizeXml), to the `web-fetch` alias (urlContext). */
export function webFetchBody(prompt: string, urls: string[], system: string): string {
  const text = `Follow the user's instructions to process the authorized URLs.\n\n<user_instructions>\n${sanitizeXml(prompt)}\n</user_instructions>\n\n<authorized_urls>\n${urls.join("\n")}\n</authorized_urls>\n`;
  return sideBody([{ role: "user", parts: [{ text }] }], system, WEB_GEN, [{ urlContext: {} }]);
}

const sanitizeXml = (s: string) => s.replace(/&/g, "&amp;").replace(/</g, "&lt;").replace(/>/g, "&gt;").replace(/"/g, "&quot;").replace(/'/g, "&apos;");

/** web-fetch.ts normalizeUrl. */
function normalizeUrl(s: string): string {
  try {
    const u = new URL(s);
    u.hostname = u.hostname.toLowerCase();
    if (u.pathname.endsWith("/") && u.pathname.length > 1) u.pathname = u.pathname.slice(0, -1);
    if ((u.protocol === "http:" && u.port === "80") || (u.protocol === "https:" && u.port === "443")) u.port = "";
    return u.href;
  } catch {
    return s;
  }
}

/** web-fetch.ts parsePrompt + filterAndValidateUrls' dedup: the http(s) URLs of the prompt, normalized, unique. Which
 * of them Gemini CLI then skips as private or local hosts is a fact of the machine's DNS (NOTES gap 11). */
export function promptUrls(prompt: string): string[] {
  const out: string[] = [];
  for (const tok of prompt.split(/\s+/)) {
    if (!tok || !tok.includes("://")) continue;
    try {
      const u = new URL(tok);
      if (u.protocol === "http:" || u.protocol === "https:") out.push(u.href);
    } catch { /* malformed */ }
  }
  return [...new Set(out.map(normalizeUrl))];
}
