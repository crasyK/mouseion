// Kimi Code 2.2.0's automatic compaction as the binding of `kimi_compact` (a pre_request hook, spec 0.7 §5.4).
// Ports packages/agent-core-v2/src/agent/fullCompaction/ (strategy.ts DefaultCompactionStrategy.shouldCompact,
// fullCompactionService.ts compactionRound, contextRecovery.ts renderContextRecoveryPointer),
// agent/contextMemory/compactionHandoff.ts (buildContextCompactionShape, selectCompactionUserMessages,
// buildCompactionSummaryText), llm-adapter/contract/tokens.ts (estimateTokens) and human/todo/todoItem.ts
// (renderTodoList). MIT License, Copyright (c) 2026 Moonshot AI.
//
// Kimi's context after a compaction is several user messages (the user's own, kept verbatim; the summary with its
// recovery footer; the continuation reminder; the date and permission reminders again). replace_context makes one
// message (§9.3), so the binding returns them as kimi-* wrappers in one unwrapped text and the wire splits them
// (NOTES.md gap 6, SPEC-DIFF K5). Not ported: the history's pre-shrinking to the window, the retries that drop the
// oldest message after a cut-off or empty summary or an overflow, overflow-triggered compaction, the
// lastCompactedTokenCount guard's exact measure (gap 6).
import type { Request } from "#fausth/render.js";
import type { Json } from "#fausth/values.js";
import { answerText, KimiWire, segments, wrapSegment, type Answer } from "./wire.js";

type Obj = Record<string, unknown>;

export interface CompactWith {
  window: number; trigger_ratio: number; reserved: number; max_output: number;
  kept_max_tokens: number; kept_head_tokens: number;
  instruction: string; summary_prefix: string; no_summary: string; todo_title: string;
  recovery_footer: string; continuation: string; elision: string;
}

export interface Todo { title: string; status: string }
export interface Recovery { wirePath: string; windows: { start: number; end: number }[] }

/** tokens.ts estimateTokens: ASCII characters / 4 (rounded up) plus one per other code point. */
export function estimateTokens(text: string): number {
  let ascii = 0;
  let other = 0;
  for (const ch of text) (ch.codePointAt(0)! <= 127 ? ascii++ : other++);
  return Math.ceil(ascii / 4) + other;
}
const estimateUser = (text: string) => estimateTokens("user") + estimateTokens(text);

function cutTo(text: string, max: number): string {
  if (max <= 0) return "";
  let ascii = 0;
  let other = 0;
  let end = 0;
  for (const ch of text) {
    (ch.codePointAt(0)! <= 127 ? ascii++ : other++);
    if (Math.ceil(ascii / 4) + other > max) break;
    end += ch.length;
  }
  return text.slice(0, end);
}

function cutFromEnd(text: string, max: number): string {
  if (max <= 0) return "";
  let ascii = 0;
  let other = 0;
  let start = text.length;
  for (let i = text.length - 1; i >= 0; i--) {
    let isAscii = false;
    const code = text.charCodeAt(i);
    if (code >= 0xdc00 && code <= 0xdfff && i > 0) {
      const high = text.charCodeAt(i - 1);
      if (high >= 0xd800 && high <= 0xdbff) i--;
    } else isAscii = code <= 127;
    (isAscii ? ascii++ : other++);
    if (Math.ceil(ascii / 4) + other > max) break;
    start = i;
  }
  return text.slice(start);
}

/** selectCompactionUserMessages: all of them within `max` tokens, else a head of `head` tokens and the newest tail,
 * with the omitted estimate. */
export function selectKept(texts: string[], max: number, head: number): { head: string[]; tail: string[]; omitted: number } | { all: string[] } {
  const total = texts.reduce((n, t) => n + estimateUser(t), 0);
  if (total <= max) return { all: texts };
  const headBudget = Math.min(Math.max(head, 0), max);
  let tailLeft = max - headBudget;
  const tail: string[] = [];
  let headEnd = texts.length;
  let droppedPrefix: string | null = null;
  for (let i = texts.length - 1; i >= 0 && tailLeft > 0; i--) {
    const tokens = estimateUser(texts[i]!);
    if (tokens <= tailLeft) {
      tail.push(texts[i]!);
      tailLeft -= tokens;
      headEnd = i;
      continue;
    }
    const kept = cutFromEnd(texts[i]!, tailLeft);
    tail.push(kept);
    headEnd = i;
    const prefix = texts[i]!.slice(0, texts[i]!.length - kept.length);
    if (prefix.length > 0) droppedPrefix = prefix;
    break;
  }
  tail.reverse();
  const candidates = texts.slice(0, headEnd);
  if (droppedPrefix !== null) candidates.push(droppedPrefix);
  const heads: string[] = [];
  let headLeft = headBudget;
  for (const t of candidates) {
    if (headLeft <= 0) break;
    const tokens = estimateUser(t);
    if (tokens <= headLeft) {
      heads.push(t);
      headLeft -= tokens;
      continue;
    }
    heads.push(cutTo(t, headLeft));
    break;
  }
  const keptTokens = [...heads, ...tail].reduce((n, t) => n + estimateUser(t), 0);
  return { head: heads, tail, omitted: Math.max(0, total - keptTokens) };
}

/** buildCompactionSummaryText after postProcessSummary (the TODO list appended when there is one). */
export function summaryText(w: CompactWith, summary: string, todos: Todo[]): string {
  const processed = todos.length === 0 ? summary
    : `${summary.trim()}\n\n${[w.todo_title, ...todos.map((t) => `  [${t.status}] ${t.title}`)].join("\n")}`;
  const suffix = processed.trim();
  return `${w.summary_prefix}\n${suffix.length > 0 ? suffix : w.no_summary}`;
}

/** contextRecovery.ts renderContextRecoveryPointer. */
export function recoveryFooter(w: CompactWith, r: Recovery): string {
  const last = r.windows.length - 1;
  const lines = r.windows.map((range, i) => {
    const label = `window ${i + 1}: lines ${range.start}–${range.end}`;
    return i === last ? `${label}   ← the conversation this note summarizes` : label;
  });
  lines.push(`window ${r.windows.length + 1} (the one you are in now) starts at line ${r.windows[last]!.end + 1} with the \`context.apply_compaction\` record that carries this note — it is already in your context; no need to read it.`);
  return w.recovery_footer.replace("{wire_path}", () => r.wirePath).replace("{window_lines}", () => lines.map((l) => `  ${l}`).join("\n")).trimEnd();
}

/** The footer's values as a recorded summary message shows them (replay). */
export function recoveryFrom(text: string): Recovery | undefined {
  const m = /\n## Context Recovery\n[^\n]*\n {2}(\/[^\n]*)\n((?: {2}window \d+: lines \d+–\d+[^\n]*\n)+)/.exec(text);
  if (!m) return undefined;
  const windows = [...m[2]!.matchAll(/window \d+: lines (\d+)–(\d+)/g)].map((x) => ({ start: Number(x[1]), end: Number(x[2]) }));
  return { wirePath: m[1]!, windows };
}

export interface Compaction { at: number; used: number; port: boolean; summary: string; kept: number }

/** A request's system prompt and tools (the `pre_request` hook input has both: Fausth 0.7.2, §5.3). */
type Head = { system: string; tools: Request["tools"] };

export class KimiCompactor {
  readonly compactions: Compaction[] = [];
  private lastCompacted: number | null = null;

  constructor(
    private readonly wire: KimiWire,
    private readonly send: (body: Obj, kind: string) => Promise<Answer>,
    private readonly opts: {
      /** Replay: whether Kimi compacted here (the recording), given the port's own decision. */
      decide?: (used: number, port: boolean) => boolean;
      recovery: () => Recovery;
      todos: () => Todo[];
      /** The reminders Kimi states again after a compaction, as [kind, text]. */
      reminders: () => [string, string][];
      /** Whether a user message is one of the reminders the hooks add (user messages of their own, unwrapped since
       * Fausth 0.7.2), not the user's own. */
      isReminder: (text: string) => boolean;
    },
  ) {}

  /** The context's size as Kimi's token counting would see it: the last reply's reported tokens plus an estimate of
   * what came after it (an approximation of agent/tokenCounting; NOTES.md gap 6). */
  measure(head: Head, context: Request["messages"], usage: Obj | undefined): number {
    let lastAssistant = -1;
    context.forEach((m, i) => { if (m.role === "assistant") lastAssistant = i; });
    // no reply since the context began (or since a compaction replaced it): nothing measured yet, all estimated
    const measured = lastAssistant < 0 ? this.overhead(head) : Number(usage?.prompt_tokens ?? 0) + Number(usage?.completion_tokens ?? 0);
    let pending = 0;
    for (const m of context.slice(lastAssistant + 1)) pending += estimateTokens(m.role) + estimateTokens(m.text);
    return measured + pending;
  }

  /** requestTokens([]): the system prompt and the tools, estimated. */
  private overhead(r: Head): number {
    return estimateTokens("system") + estimateTokens(r.system)
      + r.tools.reduce((n, t) => n + estimateTokens(t.name) + estimateTokens(t.description) + estimateTokens(JSON.stringify(t.input)), 0);
  }

  /** Kimi's own rule (strategy.ts), the `when`'s bound and the guard; for the report's "port" note and live. */
  shouldCompact(w: CompactWith, used: number): boolean {
    if (this.lastCompacted !== null && used <= this.lastCompacted) return false;
    if (w.window <= 0) return false;
    return used >= w.window * w.trigger_ratio || (w.reserved > 0 && w.reserved < w.window && used + w.reserved >= w.window);
  }

  /** The host's count for the hook's `when` (Fausth 0.7.4 §5.5) and the window it is read against (the hook's
   * `with`). Replay: Kimi's decision from the recording (`decide`; the copy's measure is an approximation, gap 6),
   * the window when Kimi compacted, else 0. */
  count(input: { with: CompactWith; context: Request["messages"]; system: string; tools: Request["tools"]; usage?: Obj }): { tokens: number; window: number } {
    const w = input.with;
    const used = this.measure(input, input.context, input.usage);
    if (this.opts.decide) return { tokens: this.opts.decide(used, this.shouldCompact(w, used)) ? w.window : 0, window: w.window };
    return { tokens: used, window: w.window };
  }

  /** The binding, once the hook's `when` held. */
  async handle(input: { with: CompactWith; context: Request["messages"]; system: string; tools: Request["tools"]; usage?: Obj; step: number }): Promise<Json> {
    const w = input.with;
    const used = this.measure(input, input.context, input.usage);
    const port = this.shouldCompact(w, used);
    // live: the when held, but a count not past the one after the last compaction doesn't compact (Kimi's
    // lastCompactedTokenCount guard), nor does trigger_ratio x window alone where it is the higher bound
    if (!this.opts.decide && !port) return { decision: "allow" };
    // the request that would go out (the hook input's system, tools and context: Fausth 0.7.2, §5.3; O6)
    const request: Request = { system: input.system, tools: input.tools, messages: input.context };
    // compactionRound: the history plus the instruction; a cut-off (`length`) or empty summary drops the oldest
    // message (and tool results then leading) and asks again, up to MAX_COMPACTION_RETRY_ATTEMPTS (5)
    const full = this.wire.body(request, { maxTokens: Math.min(w.window, w.max_output) });
    const [system, ...rest] = full.messages as Obj[];
    let history = rest;
    let answer: Answer;
    for (let attempt = 1; ; attempt++) {
      answer = await this.send({ ...full, messages: [system, ...history, { role: "user", content: w.instruction }] }, "summary");
      const bad = answer.finishReason === "length" || answerText(answer).trim().length === 0;
      if (!bad) break;
      if (history.length <= 1 || attempt >= 5) throw new Error("Kimi's compaction found no usable summary (it then fails the turn; not ported)");
      history = history.slice(1);
      while (history[0]?.role === "tool") history = history.slice(1);
    }
    const summary = answerText(answer).trim();
    const contextSummary = `${summaryText(w, summary, this.opts.todos())}\n\n${recoveryFooter(w, this.opts.recovery())}`;
    // the user's own messages (and those kept by an earlier compaction), oldest first
    const own = input.context.filter((m) => m.role === "user")
      .flatMap((m) => segments(m.text).filter((s) => (s.kind === "user" && !this.opts.isReminder(s.text)) || s.kind === "kimi-kept")
        .map((s) => s.text));
    const sel = selectKept(own, w.kept_max_tokens, w.kept_head_tokens);
    const kept = "all" in sel ? sel.all.map((t) => wrapSegment("kimi-kept", t))
      : [...sel.head.map((t) => wrapSegment("kimi-kept", t)), wrapSegment("kimi-elision", w.elision.replace("{tokens}", String(sel.omitted))),
        ...sel.tail.map((t) => wrapSegment("kimi-kept", t))];
    const text = [...kept, wrapSegment("kimi-summary", contextSummary), wrapSegment("kimi-continuation", w.continuation),
      ...this.opts.reminders().map(([kind, t]) => wrapSegment(kind, t))].join("\n\n");
    this.lastCompacted = this.overhead(input) + estimateTokens(contextSummary); // about Kimi's tokensAfter (gap 6)
    this.compactions.push({ at: input.step, used, port, summary: contextSummary, kept: "all" in sel ? sel.all.length : sel.head.length + sel.tail.length });
    return { decision: "replace_context", text, wrap: false };
  }
}
