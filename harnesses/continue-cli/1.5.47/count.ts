// cn's token count (extensions/cli/src/util/tokenizer.ts, compaction.ts shouldAutoCompact): gpt-tokenizer's
// o200k_base over its history items, the system message and the tool definitions, with its structure overheads. The
// count the compaction hook's `when` compares with cn's threshold (Fausth 0.7.4 §5.5), computed by the copy
// (decision 26 (4)): lib/ts o200k with gpt-tokenizer's split.
import { shared } from "#lib/o200k.js";

type Obj = Record<string, any>;

function encodeCount(text: string): number {
  const t = shared("gpt-tokenizer");
  if (!t) throw new Error("no lib/data/o200k_base.tiktoken: cn's count can't be computed (lib/README.md)");
  return t.count(text); // throws on a special token, as gpt-tokenizer's encode does
}

/** getAdjustedTokenCountFromModel (core/llm/getAdjustedTokenCount.ts): safety multipliers by model name. */
function adjusted(n: number, model: string): number {
  const m = model.toLowerCase();
  const k = m.includes("claude") ? 1.23 : m.includes("gemini") ? 1.18 : m.includes("stral") || m.includes("mixtral") ? 1.26 : 1;
  return Math.ceil(n * k);
}

/** One ChatHistoryItem as cn keeps it, read off the wire's history (system message left out, as cn's history has
 * none): a user message; an assistant message with its tool messages as `toolCallStates` outputs. */
interface Item { role: string; content: string; calls?: { name: string; args: string; output?: string }[] }

export function items(history: Obj[]): Item[] {
  const out: Item[] = [];
  for (let i = 0; i < history.length; i++) {
    const m = history[i]!;
    if (m.role === "tool") continue; // part of the assistant item before it
    const it: Item = { role: m.role, content: String(m.content ?? "") };
    if (m.role === "assistant" && Array.isArray(m.tool_calls) && m.tool_calls.length > 0) {
      const results = new Map<string, string>();
      for (let j = i + 1; j < history.length && history[j]!.role === "tool"; j++) results.set(String(history[j]!.tool_call_id), String(history[j]!.content));
      it.calls = m.tool_calls.map((c: Obj) => ({ name: String(c.function.name), args: String(c.function.arguments), output: results.get(String(c.id)) }));
    }
    out.push(it);
  }
  return out;
}

/** countChatHistoryItemTokens; an encode error (a special token in the text) falls back to the content's length / 4,
 * tool outputs left out, as cn's catch does. */
function itemTokens(it: Item, model: string): number {
  try {
    let n = adjusted(encodeCount(it.content), model) + 2;
    for (const c of it.calls ?? []) {
      n += encodeCount(c.name) + 10 + encodeCount(c.args);
      if (c.output !== undefined) n += (c.output ? encodeCount(c.output) : 0) + 5;
    }
    return n;
  } catch {
    return Math.ceil(it.content.length / 4);
  }
}

/** countChatHistoryTokens: the items plus 3 for each. */
export function historyTokens(history: Obj[], model: string): number {
  const its = items(history);
  return its.reduce((n, it) => n + itemTokens(it, model), 0) + its.length * 3;
}

/** countToolDefinitionTokens over the request's tools (`{type: function, function: {name, description, parameters}}`). */
export function toolTokens(tools: Obj[]): number {
  if (tools.length === 0) return 0;
  let n = 12;
  for (const t of tools) {
    const f = t.function as Obj;
    n += encodeCount(String(f.name));
    if (f.description) n += encodeCount(String(f.description));
    const props = (f.parameters as Obj | undefined)?.properties as Obj | undefined;
    for (const key in props ?? {}) {
      n += encodeCount(key);
      const p = props![key] as Obj | undefined;
      if (!p) continue;
      if (typeof p.type === "string") n += 2 + encodeCount(p.type);
      if (typeof p.description === "string" && p.description) n += 2 + encodeCount(p.description);
      if (Array.isArray(p.enum) && p.enum.length > 0) {
        n -= 3;
        for (const e of p.enum) n += 3 + (typeof e === "string" ? encodeCount(e) : 5);
      }
    }
  }
  return n + 12;
}

/** countTotalInputTokens of a request body as cn sends it (`messages[0]` its system message). */
export function inputTokens(body: Obj): number {
  const [system, ...history] = body.messages as Obj[];
  const model = String(body.model ?? "");
  let n = historyTokens(history, model);
  const sys = String(system?.content ?? "");
  if (sys) n += encodeCount(sys) + 4;
  return n + toolTokens((body.tools ?? []) as Obj[]);
}

/** cn's numbers for a context window W (tokenizer.ts getModelMaxTokens, compaction.ts shouldAutoCompact):
 * maxTokens ⌈min(0.35 W, 64,000)⌉ (no maxTokens configured), threshold W − maxTokens − min(max(maxTokens,
 * ⌈0.2 (W − maxTokens)⌉), 15,000). */
export function thresholds(window: number): { maxTokens: number; compactAt: number } {
  const maxTokens = Math.ceil(Math.min(window * 0.35, 64000));
  const buffer = Math.min(Math.max(maxTokens, Math.ceil((1 - 0.8) * (window - maxTokens))), 15000);
  return { maxTokens, compactAt: window - maxTokens - buffer };
}

/** The items of a wire history (an assistant message with its tool messages is one). */
function itemCount(history: Obj[]): number {
  return history.filter((m) => m.role !== "tool").length;
}

/** How often cn's pruneLastMessage runs before it sends `body` (streamChatResponse.ts processStreamingResponse:
 * while the input plus the output reserve, ⌈0.35 W⌉ with no maxTokens configured, plus 100 is over W, and more than one
 * item is left). `prune` is the copy's pruneLast on a wire history. */
export function prunesBefore(body: Obj, window: number, prune: (h: Obj[]) => Obj[]): number {
  const [system, ...first] = body.messages as Obj[];
  const reserve = Math.ceil(window * 0.35);
  let history = first, n = 0;
  while (itemCount(history) > 1 && inputTokens({ ...body, messages: [system, ...history] }) + reserve + 100 > window) {
    const p = prune(history);
    if (p.length === history.length) break;
    history = p;
    n++;
  }
  return n;
}

/** How often compactChatHistory prunes the history before its summary request: while the history with the prompt
 * (system and tools not counted) is over W − maxTokens − the system message's item count − 150. */
export function prunesBeforeSummary(body: Obj, prompt: string, window: number, prune: (h: Obj[]) => Obj[]): number {
  const [system, ...first] = body.messages as Obj[];
  const model = String(body.model ?? "");
  const sys = String(system?.content ?? "");
  let sysItem: number;
  try {
    sysItem = adjusted(encodeCount(sys), model) + 2;
  } catch {
    sysItem = Math.ceil(sys.length / 4);
  }
  const available = window - thresholds(window).maxTokens - sysItem - 150;
  const withPrompt = (h: Obj[]) => [...h, { role: "user", content: prompt }];
  let history = first, n = 0;
  while (itemCount(history) > 0 && historyTokens(withPrompt(history), model) > available) {
    const p = prune(history);
    if (p.length === history.length) break;
    history = p;
    n++;
  }
  return n;
}
