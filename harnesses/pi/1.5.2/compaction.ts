// pi 1.5.2's automatic context compaction, done by the host (NOTES.md, gap 7). Follows pi's
// packages/coding-agent/src/core/compaction/{compaction,utils}.ts (prepareCompaction, findProjectedCutPoint,
// compact, generateSummaryWithUsage, serializeConversation), core/agent-session.ts
// (_compactBeforeNextAssistantResponse, _checkCompaction, _runAutoCompaction), core/session-manager.ts
// (buildContextEntries) and core/messages.ts (the summary wrapper). MIT, (c) 2025 Mario Zechner.
//
// On Fausth 0.6 this is the binding of the harness's pre_request hook `compaction` (handler `pi_compact`): from the
// hook input's `context` (the request's messages, reasoning included) and `usage` (the last answer's) it decides,
// like pi, whether to summarise, makes pi's summary request(s) through `send`, and returns replace_context with pi's
// summary message (wrap: false) and the newest messages kept (keep). The engine then renders
// [system, summary, kept messages, later messages] itself. Still host-side: pi's check after the run's last reply
// (no hook can replace the context there) and the compact-and-retry after a cut-off reply (an engine step can't be
// asked again), which runs only as far as finding nothing to summarise.
//
// Scope: automatic compaction with default settings (reserveTokens 16384, keepRecentTokens 20000), no extensions:
// the threshold before a request and after the run's last reply, a prompt above the window after the last reply,
// and the compact-and-retry after a reply cut off below maxTokens. Not covered: recovery from a provider's
// context-overflow error, /compact with instructions, branch summaries.
import type { Message, Request } from "#fausth/render.js";
import { clampMaxTokens, usageTotal, type Answer, type PiWire } from "./wire.js";

// pi's reserve (16,384 tokens) and the newest tokens it keeps (20,000) are the file's since Fausth 0.7.4: the hooks'
// `when` and `cut` (harness.yaml).
const TOOL_RESULT_MAX_CHARS = 2000;

export const SUMMARY_PREFIX = `The conversation history before this point was compacted into the following summary:

<summary>
`;
export const SUMMARY_SUFFIX = `
</summary>`;

export const SUMMARIZATION_SYSTEM_PROMPT = `You are a context summarization assistant. Your task is to read a conversation between a user and an AI assistant, then produce a structured summary following the exact format specified.

Do NOT continue the conversation. Do NOT respond to any questions in the conversation. ONLY output the structured summary.`;

const SUMMARIZATION_PROMPT = `The messages above are a conversation to summarize. Create a structured context checkpoint summary that another LLM will use to continue the work.

Use this EXACT format:

## Goal
[What is the user trying to accomplish? Can be multiple items if the session covers different tasks.]

## Constraints & Preferences
- [Any constraints, preferences, or requirements mentioned by user]
- [Or "(none)" if none were mentioned]

## Progress
### Done
- [x] [Completed tasks/changes]

### In Progress
- [ ] [Current work]

### Blocked
- [Issues preventing progress, if any]

## Key Decisions
- **[Decision]**: [Brief rationale]

## Next Steps
1. [Ordered list of what should happen next]

## Critical Context
- [Any data, examples, or references needed to continue]
- [Or "(none)" if not applicable]

Keep each section concise. Preserve exact file paths, function names, and error messages.`;

const UPDATE_SUMMARIZATION_PROMPT = `The messages above are NEW conversation messages to incorporate into the existing summary provided in <previous-summary> tags.

Update the existing structured summary with new information. RULES:
- PRESERVE all existing information from the previous summary
- ADD new progress, decisions, and context from the new messages
- UPDATE the Progress section: move items from "In Progress" to "Done" when completed
- UPDATE "Next Steps" based on what was accomplished
- PRESERVE exact file paths, function names, and error messages
- If something is no longer relevant, you may remove it

Use this EXACT format:

## Goal
[Preserve existing goals, add new ones if the task expanded]

## Constraints & Preferences
- [Preserve existing, add new ones discovered]

## Progress
### Done
- [x] [Include previously done items AND newly completed items]

### In Progress
- [ ] [Current work - update based on progress]

### Blocked
- [Current blockers - remove if resolved]

## Key Decisions
- **[Decision]**: [Brief rationale] (preserve all previous, add new)

## Next Steps
1. [Update based on current state]

## Critical Context
- [Preserve important context, add new if needed]

Keep each section concise. Preserve exact file paths, function names, and error messages.`;

const TURN_PREFIX_SUMMARIZATION_PROMPT = `The messages above are earlier context from an ongoing conversation. Later messages are stored separately and do not need to be reconstructed.

Create a concise checkpoint of the user's request and the progress shown above. This checkpoint will be placed before the later messages so the conversation can continue with the necessary context.

## Original Request
[What did the user ask for?]

## Progress So Far
- [Key decisions and work completed in these messages]

## Context Needed to Continue
- [Information from these messages needed to understand the later work]

Only summarize information explicitly present above. Do not infer or recreate later messages.`;

/** One compaction as pi's session keeps it (CompactionEntry): where the kept messages start, and the summary. */
export interface Compaction {
  /** How many of the newest messages of the context stay (pi's firstKeptEntryId, counted from the end). */
  keep: number;
  /** The summary as stored, file lists included. */
  summary: string;
  readFiles: string[];
  modifiedFiles: string[];
  /** Model answers before the compaction: only later answers' usage describes the compacted context. */
  answersBefore: number;
  /** threshold: above window − reserve; overflow: a reply cut off below maxTokens, or a prompt above the window. */
  reason: "threshold" | "overflow";
  /** pi's estimate of the context when it compacted (CompactionEntry.tokensBefore). */
  tokensBefore: number;
  /** Where it happened: before the n-th main request (summary requests not counted), or after the last reply. */
  at: string;
}

export interface SummaryCall { kind: "history" | "turn-prefix"; body: Record<string, unknown> }
/** Sends one summary request and returns pi's view of the answer (replay: the recorded one). */
export type Send = (call: SummaryCall) => Promise<Answer>;

/** pi refused the summary (getSummarizationFailure): the compaction fails and the context stays as it was. */
export class SummaryFailed extends Error {}

/** pi's note for the images of a tool result when the model takes no images (ai transform-messages.ts). */
export const TOOL_IMAGE_PLACEHOLDER = "(tool image omitted: model does not support images)";
const PLACEHOLDER_BLOCK = /(^|\n)\(tool image omitted: model does not support images\)(?=\n|$)/g;
/** pi's estimates count an image as this many characters (estimate.ts, compaction.ts). */
export const IMAGE_CHARS = 4800;

/**
 * What a tool message held inside pi, from its text on the wire: empty or whitespace-only output reads
 * "(no tool output)", and an image (pi's `read` of a picture) became a placeholder block after the text, joined
 * by "\n". pi estimates the image as 4800 characters and leaves it out of the summary text. A run of several
 * images shares one placeholder; one image per placeholder is assumed (a `read` returns one).
 */
export function piToolContent(wire: string): { text: string; images: number } {
  if (wire === "(no tool output)") return { text: "", images: 0 };
  if (!wire.includes(TOOL_IMAGE_PLACEHOLDER)) return { text: wire, images: 0 };
  let images = 0;
  const text = wire.replace(PLACEHOLDER_BLOCK, () => { images++; return ""; });
  return { text, images };
}

/** Characters pi's estimates count for a tool message. */
export function piToolChars(wire: string): number {
  const { text, images } = piToolContent(wire);
  return text.length + images * IMAGE_CHARS;
}

const est4 = (chars: number) => Math.ceil(chars / 4);

/** pi's chars/4 estimate of one message (compaction.ts estimateTokens). */
function estimate4(m: Message): number {
  if (m.role === "user") return est4(m.text.length);
  if (m.role === "tool") return est4(piToolChars(m.text));
  if (m.role !== "assistant") return est4(m.text.length); // a context message (Fausth 0.7.2): pi has none
  let chars = m.text.length + (m.reasoning?.length ?? 0);
  for (const c of m.tool_calls) chars += c.tool.length + JSON.stringify(c.args).length;
  return est4(chars);
}

/** serializeConversation: the conversation as text, so the summariser doesn't continue it. Thinking is left out. */
export function serializeConversation(messages: Message[]): string {
  const parts: string[] = [];
  for (const m of messages) {
    if (m.role === "user") {
      if (m.text) parts.push(`[User]: ${m.text}`);
    } else if (m.role === "assistant") {
      const calls = m.tool_calls.map((c) => {
        const args = Object.entries((c.args ?? {}) as Record<string, unknown>).map(([k, v]) => `${k}=${JSON.stringify(v)}`);
        return `${c.tool}(${args.join(", ")})`;
      });
      // pi 1.5.2 opens a text block only for non-empty streamed content
      if (m.text.length > 0) parts.push(`[Assistant]: ${m.text}`);
      if (calls.length > 0) parts.push(`[Assistant tool calls]: ${calls.join("; ")}`);
    } else {
      const { text } = piToolContent(m.text);
      if (text) parts.push(`[Tool result]: ${truncateForSummary(text, TOOL_RESULT_MAX_CHARS)}`);
    }
  }
  return parts.join("\n\n");
}

function truncateForSummary(text: string, maxChars: number): string {
  if (text.length <= maxChars) return text;
  // sliceHead: never leave half a surrogate pair at the cut
  const high = (c: number) => c >= 0xd800 && c <= 0xdbff;
  const low = (c: number) => c >= 0xdc00 && c <= 0xdfff;
  const head = high(text.charCodeAt(maxChars - 1)) && low(text.charCodeAt(maxChars)) ? text.slice(0, maxChars - 1) : text.slice(0, maxChars);
  return `${head}\n\n[... ${text.length - maxChars} more characters truncated]`;
}

interface FileOps { read: Set<string>; written: Set<string>; edited: Set<string> }

function addFileOps(m: Message, ops: FileOps): void {
  if (m.role !== "assistant") return;
  for (const c of m.tool_calls) {
    const path = (c.args as { path?: unknown } | null)?.path;
    if (typeof path !== "string" || !path) continue;
    if (c.tool === "read") ops.read.add(path);
    else if (c.tool === "write") ops.written.add(path);
    else if (c.tool === "edit") ops.edited.add(path);
  }
}

function fileLists(ops: FileOps): { readFiles: string[]; modifiedFiles: string[] } {
  const modified = new Set([...ops.edited, ...ops.written]);
  return { readFiles: [...ops.read].filter((f) => !modified.has(f)).sort(), modifiedFiles: [...modified].sort() };
}

function formatFileOperations(readFiles: string[], modifiedFiles: string[]): string {
  const sections: string[] = [];
  if (readFiles.length > 0) sections.push(`<read-files>\n${readFiles.join("\n")}\n</read-files>`);
  if (modifiedFiles.length > 0) sections.push(`<modified-files>\n${modifiedFiles.join("\n")}\n</modified-files>`);
  return sections.length === 0 ? "" : `\n\n${sections.join("\n\n")}`;
}

/** One entry of pi's projected session: the latest compaction (the context's first message), or one message. */
type Entry = { compaction: true } | { compaction: false; index: number; m: Message };

/** The decision the hook returns (spec 0.6 §5.4). */
export type Decision = { decision: "allow" } | { decision: "replace_context"; text: string; keep: number; wrap: false };
/** The post_response hook's decision (spec 0.7 §5.4): allow, or drop the reply, compact, and ask again. */
export type AfterAnswerDecision =
  | { decision: "allow" }
  | { decision: "retry"; replace_context: { text: string; keep: number; wrap: false } };

/** The hook input's cut (Fausth 0.7.4 §5.6): the first kept message, how many are kept, the start of a split turn. */
export interface Cut { index: number; keep: number; turn_start?: number }

export class PiCompactor {
  /** pi's compactions so far; the latest one's summary and file lists carry into the next. */
  readonly compactions: Compaction[] = [];
  /** Requests the copy has sent on the main thread, to name where a compaction happened. */
  mainRequests = 0;
  /** pi's _overflowRecoveryAttempted: one compact-and-retry per run of cut-off replies. */
  private recoveryAttempted = false;
  /** pi's check after the last reply already ran (as the recovery from a cut-off reply). */
  private checkedAfterLastReply = false;
  /** What the copy decided besides storing compactions, for the replay report. */
  readonly notes: string[] = [];
  constructor(readonly wire: PiWire, readonly send: Send) {
    wire.compactor = this;
  }

  /** The host's token count for the hooks (Fausth 0.7.4 §5.5): before a request, pi's projected count of the context
   * (estimateProjectedContextTokens; the last answer's usage is always newer than the latest compaction there); after
   * the run's last reply, that answer's usage total; each message's chars/4 estimate for the cut (the latest
   * compaction's summary counts 0); the model's window (0 when unknown: pi never compacts then). */
  count(input: { event: string; context: Message[]; usage?: unknown }): { tokens: number; window: number; messages: number[] } {
    const last = this.wire.answers.at(-1)?.usage;
    const tokens = input.event === "stop" ? (last ? usageTotal(last) : 0) : this.contextTokens(input.context, (input.usage ?? null) as Answer["usage"]);
    return { tokens, window: Math.max(0, this.window), messages: this.entries(input.context).map((e) => (e.compaction ? 0 : estimate4(e.m))) };
  }

  /** The hook's binding: before a request whose count is over the window less pi's reserve (the hook's `when`; pi's
   * _compactBeforeNextAssistantResponse; not before a run's first). */
  async handle(input: { context: Message[]; usage?: unknown; step: number; cut: Cut }): Promise<Decision> {
    this.mainRequests = input.step + 1;
    const usage = (input.usage ?? null) as Answer["usage"];
    const done = await this.compact(input.context, usage, input.cut, "threshold", `before main request ${this.mainRequests}`);
    if (!done) return { decision: "allow" };
    const latest = this.compactions.at(-1)!;
    return { decision: "replace_context", text: SUMMARY_PREFIX + latest.summary + SUMMARY_SUFFIX, keep: latest.keep, wrap: false };
  }

  /** The usage that describes `messages`: the last answer's, if it came after the latest compaction (estimate.ts). */
  private lastUsage(): Answer["usage"] {
    const latest = this.compactions.at(-1);
    const index = this.wire.answers.length - 1;
    return latest && index < latest.answersBefore ? null : (this.wire.answers.at(-1)?.usage ?? null);
  }

  /**
   * After each main answer, before the engine sees it (pi's _checkCompaction, case 1). A reply cut off at `length`
   * below maxTokens (the request's limit was clamped to the context) and without tool calls ends pi's run; pi then
   * drops it from the context, compacts, and if that worked asks again with the same request (once, until a reply
   * that isn't cut off). "retry": send the same request again, now compacted, and forget this answer; "keep": hand
   * the answer to the engine. A cut-off reply with tool calls doesn't end the run: pi fails the calls with its own
   * text and goes on, and the threshold check before the next request applies.
   */
  async afterAnswer(request: Request, answer: Answer, cut: Cut): Promise<"retry" | "keep"> {
    const output = answer.usage?.completion_tokens ?? 0;
    const recoverable = answer.finishReason === "length" && answer.toolCalls.length === 0
      && this.wire.cfg.maxTokens > 0 && output < this.wire.cfg.maxTokens;
    if (!recoverable) {
      if (answer.finishReason !== "length" && answer.finishReason !== "error") this.recoveryAttempted = false;
      return "keep";
    }
    this.checkedAfterLastReply = true; // pi's run ends with this reply unless the recovery retries
    if (this.recoveryAttempted) {
      this.notes.push(`main request ${this.mainRequests}: reply cut off at ${output} tokens again; pi gives up (one retry)`);
      return "keep"; // "Truncated response recovery failed after one compact-and-retry attempt."
    }
    this.recoveryAttempted = true;
    const at = `after main request ${this.mainRequests} (reply cut off at ${output} tokens), before asking again`;
    if (!this.findsSomething(request.messages, cut)) {
      this.notes.push(`main request ${this.mainRequests}: reply cut off at ${output} tokens; pi drops it, finds nothing to summarise and stops`);
      return "keep";
    }
    // pi drops the reply, compacts the conversation it answered and asks again (Fausth 0.7: the post_response hook's
    // retry with a replace_context). Built from research/pi-versions/compaction.md ("a `length` stop below the
    // model's own limit compacts and retries the turn once"); no recording has reached it.
    const dropped = this.wire.answers.pop();
    if (!(await this.compact(request.messages, this.lastUsage(), cut, "overflow", at))) {
      if (dropped) this.wire.answers.push(dropped); // a failed summary leaves the context as it was: pi keeps the reply
      return "keep";
    }
    return "retry";
  }

  /** The binding of `pi_after_answer`: `afterAnswer` on the reply just handed to the engine (the host's last answer)
   * and the request it answered (the hook input's `context`). */
  async afterAnswerDecision(input: { context: Message[]; step: number; cut: Cut }): Promise<AfterAnswerDecision> {
    this.mainRequests = input.step;
    const answer = this.wire.answers.at(-1);
    if (!answer || (await this.afterAnswer({ messages: input.context } as Request, answer, input.cut)) === "keep") return { decision: "allow" };
    const latest = this.compactions.at(-1)!;
    return { decision: "retry", replace_context: { text: SUMMARY_PREFIX + latest.summary + SUMMARY_SUFFIX, keep: latest.keep, wrap: false } };
  }

  private get window(): number { return this.wire.cfg.contextWindow; }

  /** buildContextEntries, from the engine's context: after a compaction its first message is pi's summary. */
  private entries(messages: Message[]): Entry[] {
    const latest = this.compactions.at(-1);
    return messages.map((m, index) => (latest && index === 0 ? { compaction: true } : { compaction: false, index, m }));
  }

  /** estimateProjectedContextTokens: the last answer's usage (if valid and newer than the latest compaction) plus
   * chars/4 of the messages after it; else an estimate of everything. */
  contextTokens(messages: Message[], usage: Answer["usage"]): number {
    const latest = this.compactions.at(-1);
    const entries = this.entries(messages);
    const last = entries.findLastIndex((e) => !e.compaction && e.m.role === "assistant");
    if (last >= 0 && usage && usageTotal(usage) > 0) {
      let tokens = usageTotal(usage);
      for (const later of entries.slice(last + 1)) if (!later.compaction) tokens += estimate4(later.m);
      return tokens;
    }
    // No usage that describes this context: estimate all of it (system prompt approximated as in wire.ts).
    let tokens = this.wire.systemEstimate4();
    for (const e of entries) tokens += e.compaction ? est4(latest!.summary.length) : estimate4(e.m);
    return tokens;
  }

  /** After the run's last reply, when its usage total is over the window less pi's reserve (the hook's `when`; pi's
   * _handlePostAgentRun → _checkCompaction, cases 2 and 3: a silent overflow is over it too). */
  async afterRun(messages: Message[], cut: Cut): Promise<boolean> {
    const answer = this.wire.answers.at(-1);
    if (this.checkedAfterLastReply || !answer?.usage) return false;
    const u = answer.usage;
    const silentOverflow = answer.finishReason === "stop" && u.prompt_tokens - u.cache_write_tokens > this.window;
    return this.compact(messages, this.lastUsage(), cut, silentOverflow ? "overflow" : "threshold", "after the last reply");
  }

  /** What goes into the summary at the hook's cut (prepareCompaction; the cut is pi's findProjectedCutPoint, the file's
   * since Fausth 0.7.4): a split turn starts at a user message of its own, not at the latest summary. */
  private plan(messages: Message[], cut: Cut) {
    const entries = this.entries(messages);
    const start = this.compactions.length > 0 ? 1 : 0;
    const turnStart = cut.turn_start !== undefined && !entries[cut.turn_start]!.compaction ? cut.turn_start : -1;
    const isSplitTurn = turnStart !== -1;
    const first = entries[cut.index];
    if (!first || first.compaction) return null;
    const pick = (from: number, to: number) => entries.slice(from, to).flatMap((e) => (e.compaction ? [] : [e.m]));
    const toSummarize = pick(start, isSplitTurn ? turnStart : cut.index);
    const turnPrefix = isSplitTurn ? pick(turnStart, cut.index) : [];
    if (toSummarize.length === 0 && turnPrefix.length === 0) return null;
    return { isSplitTurn, first: first as Extract<Entry, { compaction: false }>, toSummarize, turnPrefix };
  }

  /** Whether pi would find anything to summarise in `messages`. */
  private findsSomething(messages: Message[], cut: Cut): boolean {
    return this.plan(messages, cut) !== null;
  }

  /** prepareCompaction + compact. Returns whether a compaction was stored; a failed summary leaves the context as it was. */
  private async compact(messages: Message[], usage: Answer["usage"], cut: Cut, reason: Compaction["reason"], at: string): Promise<boolean> {
    const tokensBefore = this.contextTokens(messages, usage);
    const prev = this.compactions.at(-1);
    const planned = this.plan(messages, cut);
    if (planned === null) return false;
    const { isSplitTurn, first, toSummarize, turnPrefix } = planned;

    const ops: FileOps = { read: new Set(prev?.readFiles ?? []), written: new Set(), edited: new Set(prev?.modifiedFiles ?? []) };
    for (const m of [...toSummarize, ...turnPrefix]) addFileOps(m, ops);

    let summary: string;
    try {
      if (isSplitTurn && turnPrefix.length > 0) {
        let history = prev?.summary ?? "No prior history.";
        if (toSummarize.length > 0) history = await this.summarise("history", historyPrompt(toSummarize, prev?.summary));
        const prefix = await this.summarise("turn-prefix", `# Conversation\n${serializeConversation(turnPrefix)}\n\n# Instructions\n${TURN_PREFIX_SUMMARIZATION_PROMPT}`);
        summary = `${history}\n\n---\n\n**Turn Context (split turn):**\n\n${prefix}`;
      } else {
        summary = await this.summarise("history", historyPrompt(toSummarize, prev?.summary));
      }
    } catch (e) {
      if (e instanceof SummaryFailed) return false; // pi: "Auto-compaction failed: …", the request goes out uncompacted
      throw e;
    }
    const { readFiles, modifiedFiles } = fileLists(ops);
    summary += formatFileOperations(readFiles, modifiedFiles);
    this.compactions.push({ keep: messages.length - first.index, summary, readFiles, modifiedFiles, answersBefore: this.wire.answers.length, reason, tokensBefore, at });
    return true;
  }

  /** One summary request (completeSummarization); pi refuses an answer that stopped at `length`, failed, or called a tool. */
  private async summarise(kind: SummaryCall["kind"], prompt: string): Promise<string> {
    const answer = await this.send({ kind, body: this.summaryBody(prompt) });
    if (answer.finishReason === "length") throw new SummaryFailed("generation hit the token cap and the summary is incomplete");
    if (answer.finishReason === null || answer.finishReason === "error") throw new SummaryFailed("summary failed");
    if (answer.toolCalls.length > 0) throw new SummaryFailed("summarization attempted to call a tool");
    return answer.text;
  }

  /** The summary request: the summariser's system prompt, one user message, no tools; maxTokens clamped to it. */
  summaryBody(prompt: string): Record<string, unknown> {
    const cfg = this.wire.cfg;
    const input = Math.ceil(SUMMARIZATION_SYSTEM_PROMPT.length / 3.5) + Math.ceil(prompt.length / 3.5);
    const body: Record<string, unknown> = {
      model: cfg.model,
      messages: [
        { role: "system", content: SUMMARIZATION_SYSTEM_PROMPT },
        { role: "user", content: [{ type: "text", text: prompt }] },
      ],
      stream: true,
      stream_options: { include_usage: true },
      store: false,
      max_completion_tokens: clampMaxTokens(cfg, input),
    };
    if (cfg.thinking !== "off") body.reasoning_effort = cfg.thinking;
    return body;
  }
}

function historyPrompt(messages: Message[], previous: string | undefined): string {
  let prompt = `<conversation>\n${serializeConversation(messages)}\n</conversation>\n\n`;
  if (previous) prompt += `<previous-summary>\n${previous}\n</previous-summary>\n\n`;
  return prompt + (previous ? UPDATE_SUMMARIZATION_PROMPT : SUMMARIZATION_PROMPT);
}

