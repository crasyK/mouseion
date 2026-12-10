// Qwen Code 0.25.2's automatic compaction, as the binding of the `pre_request` hook `compaction` (handler
// `qwen_compact`). Follows packages/core/src/core/llm-chat.ts (sendMessageStream's gate, tryCompress),
// services/chatCompressionService.ts (computeThresholds, compress: the cache-sharing request and its token
// accounting) and services/postCompactAttachments.ts (composePostCompactHistory, extractRecentFilePaths,
// stripAnalysisBlock, postProcessSummary). Apache-2.0, Copyright 2025 Google LLC, Copyright 2025 Qwen.
//
// Before a send whose effective prompt (last reported prompt + output tokens + chars/4 of the new tool results)
// reaches auto = min(0.85 × window, window − 33,000) (the hook's `when`), Qwen asks the model, on the unchanged conversation plus one
// user message (`prompt` + `shared_tail`), for a <state_snapshot> (max_tokens 20,000), then replaces the whole history
// by: the summary without its <analysis> + `resume` (user), `ack` (model), the recently read files re-read (user),
// the in-flight call (model) and its results. Fausth's replace_context makes the first and keeps the last two; the
// wire adds the ack and the files (NOTES.md gap 7, SPEC-DIFF Q4). Not ported: the cold form (its own system prompt,
// no tools, used when the shared request doesn't fit, fails, calls a tool or has no snapshot), the hard-tier rescue
// (only above window − 23,000), reactive compaction after a provider's overflow error, image restoration.
import type { Message, Request } from "#fausth/render.js";
import type { Json } from "#fausth/values.js";
import { contentTokens, curate, toOpenAI, type Answer, type ChatState, type Content, type QwenWire } from "./wire.js";

type Obj = Record<string, any>;

export interface CompactionWith {
  window: number; max_tokens: number; prompt: string; shared_tail: string; resume: string; ack: string; file_head: string;
}

/** Sends the summary request (the recorded one in replay) and returns the reply. */
export type SummaryCall = (body: Obj) => Promise<Answer>;
/** The restored-file blocks for these paths, newest first (live: re-read from disk; replay: from the recording). */
export type RestoredFiles = (paths: string[]) => string[];

export interface Compaction { step: number; effective: number; newTokens: number; files: number; summary: string }

/** postCompactAttachments.ts stripAnalysisBlock. */
export function stripAnalysis(raw: string): string {
  return raw.replace(/<analysis>[\s\S]*?<\/analysis>\s*/g, "").replace(/<analysis>[\s\S]*$/g, "").trim();
}

function hasStateSnapshot(summary: string): boolean {
  const s = stripAnalysis(summary);
  const start = s.indexOf("<state_snapshot>");
  const end = s.indexOf("</state_snapshot>", start + 16);
  return start >= 0 && end > start + 16 && s.slice(start + 16, end).trim().length > 0;
}

const FILE_TOUCHING = new Set(["read_file", "write_file", "edit", "replace"]);

/** postCompactAttachments.ts extractRecentFilePaths: newest first, successful calls only, at most `max`. */
export function recentFilePaths(history: Content[], max: number): string[] {
  const failed = new Set<string>();
  const bridgedOk = new Set<string>();
  for (const c of history) for (const p of c.parts) {
    const fr = p.functionResponse;
    if (fr?.id && "error" in fr.response && fr.response.error !== undefined) failed.add(fr.id);
    if (fr?.name === "tool_call" && fr.id && fr.response.output !== undefined && fr.response.error === undefined) bridgedOk.add(fr.id);
  }
  const seen: string[] = [];
  for (let i = history.length - 1; i >= 0; i--) {
    const c = history[i]!;
    if (c.role !== "model") continue;
    for (let j = c.parts.length - 1; j >= 0; j--) {
      const fc = c.parts[j]!.functionCall;
      if (!fc) continue;
      if (fc.id && failed.has(fc.id)) continue;
      const bridged = fc.name === "tool_call";
      if (bridged && (!fc.id || !bridgedOk.has(fc.id))) continue;
      const name = bridged ? fc.args?.name : fc.name;
      if (typeof name !== "string" || !FILE_TOUCHING.has(bridged ? name.toLowerCase() : name)) continue;
      const args = bridged ? fc.args?.arguments : fc.args;
      const path = typeof args?.file_path === "string" ? args.file_path : undefined;
      if (!path || seen.includes(path)) continue;
      seen.push(path);
      if (seen.length >= max) return seen;
    }
  }
  return seen;
}

export class QwenCompactor {
  readonly compactions: Compaction[] = [];
  private failures = 0;
  constructor(
    private readonly wire: QwenWire,
    private readonly chat: ChatState,
    private readonly send: SummaryCall,
    private readonly restored: RestoredFiles,
    private readonly cwd: string,
  ) {}

  /** The host's count for the hook's `when` (Fausth 0.7.4 §5.5; its bound is auto = window − 33,000, the lower of
   * computeThresholds' two for any window up to 220,000) and the window (the hook's `with`): Qwen's effective prompt
   * (last reported prompt + output tokens + chars/4 of the new tool results); 0 for a resend of the same request (an
   * invalid stream, the output-limit escalation), which Qwen doesn't check for compaction again. */
  count(input: { context: Message[]; with: CompactionWith }): { tokens: number; window: number } {
    if (this.chat.retry) return { tokens: 0, window: input.with.window };
    const { history, user } = this.wire.split(this.wire.contents(input.context));
    return { tokens: this.chat.tokens.effective(history, user), window: input.with.window };
  }

  /** The binding of `qwen_compact`, once the hook's `when` held: a hook decision (§5.4). */
  async handle(input: { context: Message[]; system: string; tools: Request["tools"]; step: number; with: CompactionWith }): Promise<Json> {
    const w = input.with;
    if (this.failures >= 3) return { decision: "allow" };
    const contents = this.wire.contents(input.context);
    const { history, user } = this.wire.split(contents);
    const effective = Number((input as { tokens?: number }).tokens ?? this.chat.tokens.effective(history, user));
    if (history.length < 2) return { decision: "allow" };

    const pendingResults = user.parts.some((p) => p.functionResponse);
    const lastCurated = history.at(-1);
    const base = !pendingResults && lastCurated?.role === "model" && lastCurated.parts.some((p) => p.functionCall) ? history.slice(0, -1) : history;
    const sideQuery = pendingResults ? [...base, user] : base;
    const sharedText = `${w.prompt}${w.shared_tail}`;
    const fits = effective + Math.ceil(sharedText.length / 4) + w.max_tokens <= w.window;
    if (!(this.chat.tokens.lastPrompt > 0 && !this.chat.tokens.estimated && fits))
      throw new Error("compaction would take Qwen's cold form (its own system prompt, no tools), which is not ported (NOTES.md gap 7)");
    // the main system prompt and tools: the hook input's (Fausth 0.7.2, §5.3; O6)
    const req: Request = { system: input.system, tools: input.tools, messages: [] };
    const body = this.wire.wrap(req, toOpenAI(req.system, curate([...sideQuery, { role: "user", parts: [{ text: sharedText }] }])), w.max_tokens);
    const reply = await this.send(body);
    if (reply.calls.length > 0 || !hasStateSnapshot(reply.text))
      throw new Error("the cache-sharing summary was unusable (a tool call or no <state_snapshot>): Qwen falls back to its cold form, which is not ported (NOTES.md gap 7)");
    const summary = reply.text;
    if (!summary || stripAnalysis(summary).trim().length === 0) {
      this.failures += 1;
      return { decision: "allow" };
    }

    const paths = recentFilePaths(history, 5).filter((p) => p === this.cwd || p.startsWith(`${this.cwd}/`));
    const fileBlocks = this.restored(paths);
    const trailing = lastCurated?.role === "model" && lastCurated.parts.some((p) => p.functionCall) ? lastCurated : undefined;
    const summaryText = `${stripAnalysis(summary) || "[Summary unavailable]"}\n\n${w.resume}`;
    const extra: Content[] = [{ role: "user", parts: [{ text: summaryText }] }];
    if (fileBlocks.length > 0) {
      extra.push({ role: "model", parts: [{ text: w.ack }] }, { role: "user", parts: fileBlocks.map((text) => ({ text })) });
      if (trailing) extra.push(trailing);
    } else if (trailing) extra.push({ role: "model", parts: [{ text: w.ack }, ...trailing.parts.filter((p) => p.functionCall)] });
    else extra.push({ role: "model", parts: [{ text: w.ack }] });

    // The cache-sharing accounting: the reported remainder kept, the visible history's estimate replaced.
    const originalVisible = contentTokens(history);
    const newVisible = contentTokens(extra);
    const newTokens = Math.max(0, effective - originalVisible) + newVisible;
    if (originalVisible <= 0 || newVisible <= 0 || newTokens > effective) {
      this.failures += 1;
      return { decision: "allow" };
    }
    this.failures = 0;
    this.chat.tokens.set(newTokens, true);
    this.wire.summaries.set(summaryText, { fileBlocks });
    this.compactions.push({ step: input.step, effective, newTokens, files: fileBlocks.length, summary });

    const ctx = input.context;
    let keep = 0;
    if (trailing) {
      for (let i = ctx.length - 1; i >= 0; i--) if (ctx[i]!.role === "assistant") { keep = ctx.length - i; break; }
    } else if (ctx.at(-1)?.role === "user") keep = 1;
    return { decision: "replace_context", text: summaryText, keep, wrap: false };
  }
}
