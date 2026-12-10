// MiniMax Code 0.7.10's compaction count, ported (decision 26 (4): the copy computes it). mcode's context measurer
// (`Z7` in its bundle) gives the prompt tokens of the last reply still in the history (its provider usage anchor:
// `prompt_tokens`, as pi-ai's input + cacheRead + cacheWrite add up) plus a local estimate of that reply and every
// message after it; with no such reply (the run's first request, or after a compaction replaced the history) it
// estimates the system prompt, the tools and all messages. The local estimate (`ple`) counts each message as 4 plus
// its texts with gpt-tokenizer 3.4.0's o200k_base (`countTokens(text, {allowedSpecial: "all"})`, lib `o200k`
// split `gpt-tokenizer-3`), a text over 256 UTF-16 units in pieces of one character class, or its UTF-8 byte length
// when a run of letters and digits is longer than 4096. An assistant message counts its text, the tool calls' names
// and arguments, and its other string fields (the reasoning sent back), as the wire message has them.
// The trigger (`$D`): `min(automaticTriggerAt, compactionTriggerAt)`, where automaticTriggerAt is
// ⌊(W − min(maxTokens, ⌊W/4⌋)) · 95/100⌋ (174,435 for W 200,000 and max_completion_tokens 16,384), and mcode
// compacts when the count is greater than that (`jIs`).
import { shared } from "#lib/o200k.js";

type Obj = Record<string, any>;

const tok = shared("gpt-tokenizer-3");

// the measurer's character classes (`z_a`): space, letter, number, mark, other
const SPACE = 1, LETTER = 2, NUMBER = 3, MARK = 4, OTHER = 5;
function cls(ch: string): number {
  if (/\s/u.test(ch)) return SPACE;
  if (/\p{L}/u.test(ch)) return LETTER;
  if (/\p{N}/u.test(ch)) return NUMBER;
  if (/\p{M}/u.test(ch)) return MARK;
  return OTHER;
}
const limit = (c: number) => (c === NUMBER ? Infinity : c === LETTER ? 4096 : 256);

/** `Q_a`: the text cut where a run of one class grows past its limit; undefined when letters and digits run past 4096. */
function pieces(text: string): string[] | undefined {
  const out: string[] = [];
  let start = 0, at = 0, alnum = 0, prev = 0, run = 0;
  for (const ch of text) {
    const c = cls(ch);
    if (c === LETTER || c === NUMBER) {
      if (++alnum > 4096) return undefined;
    } else alnum = 0;
    const d = c !== MARK ? c : prev === OTHER ? OTHER : LETTER;
    run = d === prev ? run + 1 : 1;
    prev = d;
    if (run > limit(prev)) {
      out.push(text.slice(start, at));
      start = at;
      run = 1;
    }
    at += ch.length;
  }
  out.push(text.slice(start));
  return out;
}

/** `estimateTextTokens`. */
export function textTokens(text: string): number {
  if (!text) return 0;
  if (!tok) throw new Error("lib/data/o200k_base.tiktoken is missing (lib/README.md)");
  if (text.length <= 256) return tok.count(text);
  const p = pieces(text);
  if (!p) return Buffer.byteLength(text, "utf8");
  return p.reduce((n, s) => n + tok.count(s), 0);
}

const texts = (content: unknown): string[] =>
  typeof content === "string" ? [content]
    : Array.isArray(content) ? content.filter((p: Obj) => p?.type === "text" && p.text).map((p: Obj) => String(p.text)) : [];

/** One wire message's estimate (`kwa` for a reply, `d9` for the rest). */
export function messageTokens(m: Obj): number {
  let n = 4;
  if (m.role !== "assistant") {
    for (const t of texts(m.content)) n += textTokens(t);
    return n;
  }
  for (const t of texts(m.content)) n += textTokens(t);
  for (const c of (m.tool_calls ?? []) as Obj[]) {
    if (c.type !== "function") continue;
    n += textTokens(String(c.function?.name ?? ""));
    n += textTokens(String(c.function?.arguments ?? ""));
  }
  for (const [k, v] of Object.entries(m)) if (!["role", "content", "name", "refusal"].includes(k) && typeof v === "string") n += textTokens(v);
  return n;
}

/** The count mcode compares with its trigger before sending `body` (its wire request: system message first).
 * `anchor` is the prompt tokens of the reply at `anchorAt` (the index in body.messages of the last reply mcode recorded
 * usage for), or undefined for none. */
export function count(body: Obj, anchor?: { at: number; promptTokens: number }): number {
  const msgs = body.messages as Obj[];
  if (anchor && anchor.promptTokens > 0) {
    let n = anchor.promptTokens;
    for (const m of msgs.slice(anchor.at)) n += messageTokens(m);
    return n;
  }
  const system = msgs[0]?.role === "system" || msgs[0]?.role === "developer" ? texts(msgs[0]!.content).join("") : "";
  const tools = ((body.tools ?? []) as Obj[]).map((t) => ({ name: t.function?.name, description: t.function?.description, parameters: t.function?.parameters }));
  let n = (system ? 4 + textTokens(system) : 0) + (tools.length > 0 ? 4 + textTokens(JSON.stringify(tools)) : 0);
  for (const m of msgs.slice(system ? 1 : 0)) n += messageTokens(m);
  return n;
}

/** mcode's usage anchor as the copy keeps it: the prompt tokens of each reply that came back with usage, by the
 * request it answered. The reply that counts is the one at the body's last assistant message (a reply mcode dropped,
 * such as one cut off before any output, is in no later request, so it never counts). */
export class Anchors {
  private sent: { n: number; prefix: string; usage: number }[] = [];

  /** A reply to `body` with these prompt tokens (an error or abort isn't one: mcode records no usage for it). */
  record(body: Obj, promptTokens: number | undefined) {
    if (promptTokens && promptTokens > 0) this.sent.push({ n: body.messages.length, prefix: JSON.stringify(body.messages), usage: promptTokens });
  }

  count(body: Obj): number {
    const msgs = body.messages as Obj[];
    let at = -1;
    for (let i = msgs.length - 1; i >= 0; i--) if (msgs[i]!.role === "assistant") { at = i; break; }
    if (at < 0) return count(body);
    const prefix = JSON.stringify(msgs.slice(0, at));
    const p = [...this.sent].reverse().find((s) => s.n === at && s.prefix === prefix);
    return count(body, p && { at, promptTokens: p.usage });
  }
}

/** The checkpoint's second candidate (`hall`, mcode's `XEs`): every tool result replaced by a placeholder, when the
 * first one ran out of output before any text. Undefined when no result changes (mcode has no `hall` then). */
export const REMOVED = "[Tool result removed by context compaction.]";
export function withoutResults<M extends { role: string; text?: string }>(context: M[]): M[] | undefined {
  let n = 0;
  const out = context.map((m) => (m.role === "tool" && m.text !== REMOVED ? (n++, { ...m, text: REMOVED }) : m));
  return n > 0 ? out : undefined;
}

/** mcode's checkpoint candidates after the full history (`cqc`, `fIs`, `oIs`), each tried when the one before ran out
 * of output before any text: `hall` (every tool result replaced, when one is), `hmid` (from `hall`'s messages, or the
 * history's when there is none: one tool round removed, the middle one of the rounds; the first message and user
 * messages are kept), `hmin` (the task as typed, alone). `hvideo` (media removed) has nothing to remove here. */
export function laterCandidates<M extends { role: string; text?: string }>(context: M[], task: M): { name: string; messages: M[] }[] {
  const out: { name: string; messages: M[] }[] = [];
  const hall = withoutResults(context);
  if (hall) out.push({ name: "hall", messages: hall });
  const base = hall ?? context;
  // groups (`rIs`): an assistant message with the tool messages after it, else one message each; kept (`tIs`): the
  // first group and every group with a user message
  const groups: number[][] = [];
  for (let i = 0; i < base.length; i++) {
    const g = [i];
    if (base[i]!.role === "assistant") while (base[i + 1]?.role === "tool") g.push(++i);
    groups.push(g);
  }
  const removable = groups.flatMap((g, k) => (k === 0 || g.some((i) => base[i]!.role === "user") ? [] : [k]));
  if (removable.length > 0) {
    // `ZBc`: the middle one first; `ZEs` tries removing one group first, and it always fits here
    const drop = new Set(groups[removable[Math.floor((removable.length - 1) / 2)]!]);
    out.push({ name: "hmid", messages: base.filter((_, i) => !drop.has(i)) });
  }
  out.push({ name: "hmin", messages: [task] });
  return out;
}
