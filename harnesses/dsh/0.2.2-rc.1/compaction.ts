// dsh 0.2.2-rc.1's compaction after a context overflow, as part of the binding of `dsh_reply` (a post_response hook that
// answers `retry` with a `replace_context`, spec 0.7 §5.4). Ports @deepseek-ai/dsh-compaction-basic (the request-error
// listener, compactIfNeeded("context-overflow"), selectCompactableRange with retainTokens 0, summarizeWithLlm,
// frameSummary, finishError, summaryText), @deepseek-ai/dsh-compaction (toolPairingBalancedBefore),
// @deepseek-ai/dsh-compaction-tool-result-pruner (pruneSession) and the agent loop's runtime-context projection.
// MIT License, Copyright (c) 2026 DeepSeek.
//
// When the endpoint rejects a request as too long (CONTEXT_WINDOW_EXCEEDED), dsh
// 1. prunes every tool result of the conversation over 8,192 code points to its first 4,096 + a marker + its last
//    1,024, in place: later requests show the pruned text too (the wire keeps the set, NOTES.md gap 7);
// 2. selects the span to summarise: every message after the system prompt except the newest one, moved back so no
//    assistant tool call is cut from its results (the last reply and its results stay, or the last user message);
// 3. summarises the span with one request: the system prompt, the span, the instruction as a last user message, the
//    tools, max tokens 65,536, the route's effort;
// 4. replaces the span with one user message: preamble + "\n\n<compacted-summary>", the summary's text,
//    "</compacted-summary>" (joined without separators); the kept messages follow; the runtime-context snapshot is sent
//    again after them when the latest one was inside the span; then the failed request is sent once more. A second
//    overflow before the next successful reply ends the run (maxOverflowRetries 1).
//
// Not ported (NOTES.md gap 7): the pressure trigger before a step (80 % of dsh's assumed 1,000,000-token window, a
// retained tail of 16 % priced by dsh's token meter): with KIT's 524,288-token window the endpoint rejects a request
// long before dsh's meter can reach 800,000, so only the overflow path occurs in our runs.
import type { Request } from "#fausth/render.js";
import { segments, wrapSegment, type Answer } from "./wire.js";

type Obj = Record<string, any>;
type Message = Request["messages"][number];

export interface CompactWith {
  instruction: string;
  preamble: string;
  open: string;
  close: string;
  max_tokens: number;
  prune: { threshold: number; head: number; tail: number; marker: string };
}

/** pruneContent for one text tool result (code points, not UTF-16 units); null when it is within the threshold. */
export function prune(text: string, p: CompactWith["prune"]): string | null {
  const points = Array.from(text);
  if (points.length <= p.threshold) return null;
  return points.slice(0, p.head).join("") + p.marker + points.slice(points.length - p.tail).join("");
}

/** One node of dsh's surface after the system message: a user message (one contribution), an assistant message, a
 * tool result. `msg` is the index of the neutral message it comes from; `kind` is the hook id of a user contribution. */
interface Node { msg: number; role: "user" | "assistant" | "tool"; text: string; kind?: string; ids?: string[]; callId?: string }

function nodesOf(context: Message[]): Node[] {
  const out: Node[] = [];
  context.forEach((m, i) => {
    if (m.role === "user") for (const s of segments(m.text)) out.push({ msg: i, role: "user", text: s.text, kind: s.kind });
    else if (m.role === "assistant") out.push({ msg: i, role: "assistant", text: m.text, ids: m.tool_calls.map((c) => c.call_id) });
    else if (m.role === "tool") out.push({ msg: i, role: "tool", text: m.text, callId: m.call_id });
  });
  return out;
}

/** toolPairingBalancedBefore: no call made before node `at` is still without its result there. */
function balancedBefore(nodes: Node[], at: number): boolean {
  const open = new Set<string>();
  for (let i = 0; i < at; i++) {
    const n = nodes[i]!;
    if (n.role === "assistant") for (const id of n.ids ?? []) open.add(id);
    else if (n.role === "tool" && n.callId) open.delete(n.callId);
  }
  return open.size === 0;
}

export interface Plan {
  /** the summary request (neutral; the wire renders it) */
  request: Request;
  /** tool call ids whose results dsh pruned in place */
  pruned: Map<string, string>;
  /** neutral messages kept at the end, and retained user contributions that must follow the checkpoint as wrappers */
  keep: number;
  carried: Node[];
  /** whether the latest runtime-context snapshot was inside the span (dsh then sends it again) */
  snapshotCompacted: boolean;
  /** dsh's token-meter estimate of the span (the shrink check's bound) */
  spanTokens: number;
}

/** compactIfNeeded("context-overflow") up to the summary request, for the hook input's `context` (the failed
 * request's messages). Null when no span can be compacted (dsh then ends the run with the original error). */
export function overflowPlan(system: string, tools: Request["tools"], context: Message[], w: CompactWith, isSnapshot: (t: string) => boolean): Plan | null {
  const nodes = nodesOf(context);
  const pruned = new Map<string, string>();
  for (const n of nodes) {
    if (n.role !== "tool" || !n.callId) continue;
    const p = prune(n.text, w.prune);
    if (p !== null) {
      pruned.set(n.callId, p);
      n.text = p;
    }
  }
  if (nodes.length === 0) return null;
  let keepFrom = nodes.length - 1; // retainTokens 0: the newest node is the whole retained tail
  while (keepFrom > 0 && !balancedBefore(nodes, keepFrom)) keepFrom--;
  if (keepFrom <= 0) return null;
  const span = nodes.slice(0, keepFrom);
  const messages: Message[] = span.map((n) => {
    if (n.role === "user") return { role: "user", text: n.text } as Message;
    if (n.role === "tool") return { ...(context[n.msg] as Obj), text: n.text } as Message;
    return context[n.msg]!;
  });
  messages.push({ role: "user", text: w.instruction } as Message);
  const first = nodes[keepFrom]!;
  const firstOfMsg = nodes.findIndex((n) => n.msg === first.msg) === keepFrom;
  const carried = firstOfMsg ? [] : nodes.slice(keepFrom).filter((n) => n.msg === first.msg);
  const keep = context.length - first.msg - (firstOfMsg ? 0 : 1);
  const lastSnapshot = nodes.map((n, i) => (n.role === "user" && isSnapshot(n.text) ? i : -1)).filter((i) => i >= 0).at(-1);
  const spanTokens = span.reduce((t, n) => t + nodeTokens(n, context, w), 0);
  return { request: { system, tools, messages }, pruned, keep, carried, snapshotCompacted: lastSnapshot !== undefined && lastSnapshot < keepFrom, spanTokens };
}

// dsh-token-meter estimate.ts: ceil(chars/4) + 4 per text, reasoning or tool-call block (a call: its name and its
// stored argument text, each rounded up), + 4 per message.
const blockTokens = (text: string) => Math.ceil(text.length / 4) + 4;
function nodeTokens(n: Node, context: Message[], w: CompactWith): number {
  if (n.role === "user") return checkpointBlocks(n.text, w).reduce((t, b) => t + blockTokens(b), 0) + 4;
  if (n.role === "tool") return blockTokens(n.text) + 4; // one text block per result (NOTES.md gap 7)
  const m = context[n.msg] as Extract<Message, { role: "assistant" }>;
  let t = 4;
  if (m.reasoning) t += blockTokens(m.reasoning);
  if (m.text) t += blockTokens(m.text);
  for (const c of m.tool_calls) t += Math.ceil(c.tool.length / 4) + Math.ceil((c.args_text ?? JSON.stringify(c.args)).length / 4) + 4;
  return t;
}

/** A checkpoint message's text blocks (frameSummary); any other user message is one block. */
function checkpointBlocks(text: string, w: CompactWith): string[] {
  const head = `${w.preamble}\n\n${w.open}`;
  if (text.startsWith(head) && text.endsWith(w.close)) return [head, text.slice(head.length, text.length - w.close.length), w.close];
  return [text];
}

/** summarizeWithLlm's checks on the answer, frameSummary, and compactSurfaceRegion's shrink check (the framed summary's
 * estimate must be below the span's): the checkpoint text, or the reason it failed. */
export function checkpointOf(a: Answer, w: CompactWith, plan?: Plan): { text: string } | { error: string } {
  if (a.failure) return { error: `${a.failure.code}: ${a.failure.message}` };
  if (a.stopReason === "length") return { error: "summarization truncated at the token cap (incomplete checkpoint)" };
  if (a.text.trim().length === 0) return { error: "summarization produced no text summary content" };
  const head = `${w.preamble}\n\n${w.open}`;
  const framed = [head, a.text, w.close].reduce((t, b) => t + blockTokens(b), 0) + 4;
  if (plan && framed >= plan.spanTokens) return { error: `summary is not smaller than the shadowed content (${framed} estimated framed tokens >= ${plan.spanTokens})` };
  return { text: `${head}${a.text}${w.close}` };
}

/** The decision after a successful compaction: the span replaced by the checkpoint (unwrapped; retained user
 * contributions of a merged message follow it as dsh-* wrappers, which the wire splits again), the kept messages, the
 * runtime-context snapshot as a message of its own when it was compacted, and the failed request asked again. */
export function retryDecision(plan: Plan, checkpoint: string, snapshot: string): Obj {
  const text = [checkpoint, ...plan.carried.map((n) => wrapSegment(n.kind && n.kind !== "user" ? n.kind : "dsh-carried", n.text))].join("\n\n");
  const out: Obj = { decision: "retry", replace_context: { text, keep: plan.keep, wrap: false } };
  if (plan.snapshotCompacted) {
    out.text = snapshot;
    out.wrap = false;
  }
  return out;
}
