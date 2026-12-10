// OpenCode 2.2.7's automatic compaction, as the binding of the `pre_request` hook `compaction` (handler
// `opencode_compact`). Follows packages/core/src/session/compaction.ts (estimatePrompt, calculateCeiling, due,
// summarize/send, the in-thread form of deliver), core/src/session/usage.ts (tokens), ai/src/protocols/openai-chat.ts
// (mapUsage), core/src/util/token.ts (chars/4) and core/src/session/runner/to-llm-message.ts (the checkpoint).
// MIT, (c) 2025 opencode. research/opencode-versions/compaction.md has the whole policy.
//
// Before every request: the last answer's reported size (its prompt and output tokens) plus chars/4 of everything
// after it (its tool results), the host's count (`count`), against a ceiling of window − max(15% of the window,
// 16,000), the hook's `when` since Fausth 0.7.4; 170,000 for the 200k window OpenCode assumes for a model its catalog
// doesn't know (Harbor's config). Over it: one more request on the
// unchanged thread with the summary prompt appended (a nudge after it if the reply skips the template's headings),
// then the conversation becomes one user message, the checkpoint, and nothing is kept beside it in a one-prompt
// run. Not ported (NOTES.md gap 7): the shorter forms (history without the tail, text transcript), overflow recovery
// after a provider's "context too long", kept tails (a conversation with more than one user message), background
// summaries (off in release builds).
import type { Message, Request } from "#fausth/render.js";
import type { Json } from "#fausth/values.js";
import type { Answer, OpenCodeWire } from "./wire.js";

type Obj = Record<string, unknown>;

/** The hook's `with` (harness.yaml): OpenCode's texts and window. */
export interface CompactionWith {
  window: number; prompt_first: string; prompt_update: string; nudge: string; headings: string[];
  checkpoint_open: string; checkpoint_close: string;
}

/** A summary request as the host sends it, and the reply it gets (the recorded one in replay). */
export type SummaryCall = (body: Obj, kind: "summary" | "nudge") => Promise<Answer>;

export interface Compaction { at: number; measured: number; estimated: number; update: boolean; nudged: boolean; summary: string }

const estimate = (text: string) => Math.max(0, Math.round(text.length / 4));

/** OpenCode's token counts of one answer (mapUsage → SessionUsage.tokens), summed as estimatePrompt's `measured`. */
export function measured(usage: Obj | null | undefined): number {
  if (!usage) return 0;
  const n = (v: unknown) => (typeof v === "number" && Number.isFinite(v) ? v : undefined);
  const details = (usage.prompt_tokens_details ?? {}) as Obj;
  const completionDetails = (usage.completion_tokens_details ?? {}) as Obj;
  const input = n(usage.prompt_tokens);
  const completion = n(usage.completion_tokens);
  const cached = n(details.cached_tokens) ?? n(usage.prompt_cache_hit_tokens) ?? n(usage.cached_tokens) ?? n(usage.cache_read_input_tokens);
  const write = n(details.cache_write_tokens) ?? n(usage.cache_created_input_tokens);
  const reasoning = n(completionDetails.reasoning_tokens) ?? n(usage.reasoning_tokens);
  const output = completion !== undefined && reasoning !== undefined && n(usage.total_tokens) === (input ?? 0) + completion + reasoning
    ? completion + reasoning : completion;
  const nonCached = input === undefined ? 0 : Math.max(0, input - ((cached ?? 0) + (write ?? 0)));
  const visible = Math.max(0, (output ?? 0) - (reasoning ?? 0));
  return nonCached + (cached ?? 0) + (write ?? 0) + visible + (reasoning ?? 0);
}

/** estimateMessage of the neutral messages after the anchor (text, reasoning, tool calls, tool results). */
function estimateMessages(messages: Message[]): number {
  let sum = 0;
  for (const m of messages) {
    if (m.role === "user") sum += estimate(m.text);
    else if (m.role === "tool") sum += estimate(m.text);
    else if (m.role === "assistant") {
      if (m.text !== "") sum += estimate(m.text);
      if (m.reasoning) sum += estimate(m.reasoning);
      for (const c of m.tool_calls) sum += estimate(c.tool + JSON.stringify(c.args));
    }
  }
  return sum;
}

export class OpenCodeCompactor {
  readonly compactions: Compaction[] = [];
  constructor(private readonly wire: OpenCodeWire, private readonly send: SummaryCall) {}

  /** The host's count for the hook's `when` (Fausth 0.7.4 §5.5): OpenCode's estimatePrompt, the newest answer's
   * measured size plus chars/4 of what came after it (`size`, `est`); 0 right after a checkpoint (the runner builds
   * the request from it first: compaction.ts `due`) and without a measured answer (a whole-request estimate, far
   * below any ceiling in practice). */
  count(input: { context: Message[]; with: CompactionWith }): { tokens: number; window: number; size: number; est: number } {
    const w = input.with;
    const context = input.context;
    const none = { tokens: 0, window: w.window, size: 0, est: 0 };
    const first = context[0];
    if (context.length === 1 && first?.role === "user" && first.text.startsWith(w.checkpoint_open)) return none;
    // The anchor: the newest answer with a measured prompt; the answers shown are the newest ones.
    const shown = context.filter((m) => m.role === "assistant").length;
    const offset = this.wire.answers.length - shown;
    let anchor = -1;
    let k = offset;
    let size = 0;
    context.forEach((m, i) => {
      if (m.role !== "assistant") return;
      const a = this.wire.answers[k++];
      const u = a && !a.error ? a.usage : null;
      if (u && typeof u.prompt_tokens === "number" && u.prompt_tokens > 0) {
        anchor = i;
        size = measured(u);
      }
    });
    if (anchor < 0) return none;
    const est = estimateMessages(context.slice(anchor + 1));
    return { tokens: size + est, window: w.window, size, est };
  }

  /** The binding of `opencode_compact`, once the hook's `when` held: a hook decision (§5.4). */
  async handle(input: { context: Message[]; system: string; tools: Request["tools"]; step: number; with: CompactionWith }): Promise<Json> {
    const w = input.with;
    const context = input.context;
    const first = context[0];
    const ceiling = w.window - Math.max(Math.floor(w.window * 0.15), w.window >= 32000 ? 16000 : 0);
    const { size, est } = this.count(input);
    // deliver: the unchanged thread only while it fits window − min(16,000, output limit) less the prompts' overhead
    const update = first?.role === "user" && first.text.startsWith(w.checkpoint_open);
    const prompt = update ? w.prompt_update : w.prompt_first;
    const overhead = estimate(prompt) + estimate(w.nudge);
    if (size + est > Math.max(ceiling, w.window - 16000) - overhead)
      throw new Error(`compaction of ${size + est} tokens needs OpenCode's shorter summary forms, which are not ported (NOTES.md gap 7)`);
    // the request that would go out (the hook input's system, tools and context: Fausth 0.7.2, §5.3; O6)
    const thread: Request = { system: input.system, tools: input.tools, messages: context };
    const base = this.wire.body(thread);
    const prompted = { ...base, messages: [...(base.messages as Obj[]), { role: "user", content: prompt }] };
    // Moves `stream_options`/`store`/`reasoning_effort` after `messages` as fromRequest does: rebuild in order.
    const ordered = (messages: Obj[]) => Object.fromEntries(Object.entries(base).map(([key, v]) => [key, key === "messages" ? messages : v]));
    const filled = (text: string) => text.split("\n").some((line) => w.headings.includes(line.trim()));
    let reply = await this.send(ordered(prompted.messages), "summary");
    let nudged = false;
    if (!filled(reply.text)) {
      nudged = true;
      reply = await this.send(ordered([...prompted.messages, { role: "user", content: w.nudge }]), "nudge");
      if (!filled(reply.text)) throw new Error(reply.text.trim() ? "Compaction summary did not match the required template" : "Compaction produced no summary");
    }
    this.compactions.push({ at: input.step, measured: size, estimated: est, update, nudged, summary: reply.text });
    return {
      decision: "replace_context",
      text: `${w.checkpoint_open}\n\n<summary>\n${reply.text}\n</summary>\n${w.checkpoint_close}`,
      keep: 0,
      wrap: false,
    };
  }
}
