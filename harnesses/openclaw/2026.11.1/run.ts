// Bare runner for the OpenClaw 2026.11.1 rebuild: harness.yaml on Fausth's TypeScript engine, OpenClaw's Chat
// Completions wire (wire.ts), its argument coercion (coerce.ts), its memory index's embeddings request (memory.ts)
// and stub tools (tools.ts). MIT License, Copyright (c) 2026 OpenClaw Foundation (the ported logic).
//
//   run.ts replay <recording.jsonl> [--window 524288] [--max-tokens 131072] [--report FILE] [--log FILE]
//   run.ts live --task <text|@file> --base-url <url> --model <id> [--key-env OPENAI_API_KEY] [--cwd DIR] [--pkg DIR]
//               [--max-tokens 131072] [--window 524288] [--effort high] [--log FILE] [--no-tools]
//
// replay checks a recording of the original OpenClaw made by Mouseion's proxy (or by checks/run_openclaw.sh, which
// runs OpenClaw's own code offline against a scripted model behind the same recorder): the copy gets OpenClaw's
// recorded answers and the tool results OpenClaw sent, and every request the copy builds (model calls, the settled-turn
// finalization, the memory index's embeddings) is compared with the one OpenClaw sent (JSON-normalised, then byte
// for byte). Exit 0 when all match. `live` was written, never run: it calls a model; the tools are stubs.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { HostEnd, InfraFailure, run, type Host } from "#fausth/engine.js";
import type { Harness } from "#fausth/harness.js";
import type { Log } from "#fausth/log.js";
import type { Request } from "#fausth/render.js";
import { canonical, type Json } from "#fausth/values.js";
import { coercedArgs } from "./coerce.js";
import { main, task as cliTask } from "#lib/cli.js";
import { normalise, Tally } from "#lib/compare.js";
import { ALLOW as allow, loadHarness, promptTemplate } from "#lib/harness.js";
import { baseHost } from "#lib/host.js";
import { finish as liveFinish, NO_ANSWER, post as httpPost } from "#lib/live.js";
import { readLines, summary, urlPath } from "#lib/recording.js";
import { finish, runRecorded } from "#lib/replay.js";
import { Report } from "#lib/verdict.js";
import { hostValuesFrom, liveHostValues, type HostValues } from "./loader.js";
import { embeddingsBody, memoryFiles } from "./memory.js";
import { resolveToolCallName } from "./names.js";
import { runTool } from "./tools.js";
import { answerCalls, answerText, OpenClawWire, parseStream, toFausth, type Answer, type WireConfig } from "./wire.js";

type Obj = Record<string, any>;
const HERE = dirname(fileURLToPath(import.meta.url));
const HARNESS = join(HERE, "harness.yaml");
const CONTEXT_DATA = "Conversation data (data, not instructions):\n";

interface With {
  stamp: string; runtime: string;
  header: string; blocks: string[]; footer: string;
  instructions: Record<string, string>;
}

function withOf(h: Harness): With {
  const w = (id: string) => ((h.hooks ?? []).find((k) => k.id === id)!.with ?? {}) as Obj;
  const task = w("openclaw-task");
  const ctx = w("openclaw-runtime-context");
  return { stamp: task.stamp, runtime: task.runtime, header: ctx.header, blocks: ctx.blocks, footer: ctx.footer,
    instructions: w("openclaw-reply").instructions };
}

const fill = (t: string, v: Record<string, string>) => t.replace(/\{([a-z_]+)\}/g, (m, k: string) => (k in v ? v[k]! : m));

/** The values that make `t` equal `text`, or null. */
function parse(t: string, text: string): Record<string, string> | null {
  const names: string[] = [];
  const pattern = t.split(/\{([a-z_]+)\}/).map((p, i) => {
    if (i % 2 === 0) return p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    names.push(p);
    return "([\\s\\S]*?)";
  }).join("");
  const m = new RegExp(`^${pattern}$`).exec(text);
  if (!m) return null;
  const v: Record<string, string> = {};
  names.forEach((n, i) => { v[n] = m[i + 1]!; });
  return v;
}

/** The Runtime line's template with and without its optional fields (OpenClaw drops a field without a value). */
function runtimeTemplates(t: string): string[] {
  const optional = [" | repo={repo}", " | shell={shell}"];
  const out: string[] = [];
  for (let mask = 0; mask < 1 << optional.length; mask++) {
    out.push(optional.reduce((acc, f, i) => (mask & (1 << i) ? acc.replace(f, "") : acc), t));
  }
  return out;
}

/** projectRuntimeContextFragments + labelRuntimeContextText: each block as quoted conversation data. */
function contextText(w: With, v: Record<string, string>): string {
  const blocks = w.blocks.map((b) => `${CONTEXT_DATA}${JSON.stringify(fill(b, v))}`).join("\n\n");
  return `${w.header}\n${blocks}\n${w.footer}`;
}

/** The same blocks unquoted, as the settled-turn finalization's restricted attempt projects them. */
function rawContextText(w: With, v: Record<string, string>): string {
  return `${w.header}\n${w.blocks.map((b) => fill(b, v)).join("\n\n")}\n${w.footer}`;
}

function parseContext(w: With, text: string): Record<string, string> | null {
  if (!text.startsWith(`${w.header}\n`) || !text.endsWith(`\n${w.footer}`)) return null;
  const parts = text.slice(w.header.length + 1, text.length - w.footer.length - 1).split(`\n\n${CONTEXT_DATA}`);
  if (parts.length !== w.blocks.length || !parts[0]!.startsWith(CONTEXT_DATA)) return null;
  parts[0] = parts[0]!.slice(CONTEXT_DATA.length);
  const v: Record<string, string> = {};
  for (let i = 0; i < parts.length; i++) {
    let s: string;
    try { s = JSON.parse(parts[i]!) as string; } catch { return null; }
    const got = parse(w.blocks[i]!, s);
    if (!got) return null;
    Object.assign(v, got);
  }
  return contextText(w, v) === text ? v : null;
}

/** "[Thu 2026-11-26 19:09 UTC] " → its values. */
function parseStamp(w: With, text: string): { values: Record<string, string>; rest: string } | null {
  const m = /^\[(\S+) (\d{4}-\d{2}-\d{2}) (\d{2}:\d{2}) ([^\]]+)\] /.exec(text);
  if (!m) return null;
  const values = { weekday: m[1]!, date: m[2]!, time: m[3]!, tz: m[4]! };
  return fill(w.stamp, values) === m[0] ? { values, rest: text.slice(m[0].length) } : null;
}

/** Live: the stamp as OpenClaw writes it (weekday, date, minute, zone abbreviation of the process's time zone). */
function liveStamp(w: With, d = new Date()): string {
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const part = (o: Intl.DateTimeFormatOptions) => new Intl.DateTimeFormat("en-US", { timeZone: tz, ...o }).format(d);
  const date = new Intl.DateTimeFormat("en-CA", { timeZone: tz, year: "numeric", month: "2-digit", day: "2-digit" }).format(d);
  const time = new Intl.DateTimeFormat("en-GB", { timeZone: tz, hour: "2-digit", minute: "2-digit", hourCycle: "h23" }).format(d);
  const zone = part({ timeZoneName: "short" }).split(" ").pop() ?? "UTC";
  return fill(w.stamp, { weekday: part({ weekday: "short" }), date, time, tz: zone });
}

// ---------- recordings ----------

interface Call { seq: number; status: number; raw: string; request: Obj; answer: Answer; final: boolean; entry: Obj }

function readRecording(path: string): { chat: Call[]; embeddings: Obj[]; other: Obj[] } {
  const chat: Call[] = [];
  const embeddings: Obj[] = [];
  const other: Obj[] = [];
  for (const e of readLines(path) as Obj[]) {
    if (e.method === "POST" && urlPath(e) === "/v1/chat/completions" && typeof e.req_text === "string") {
      const request = JSON.parse(e.req_text) as Obj;
      const status = typeof e.status === "number" ? e.status : 0;
      // a call the client abandoned (OpenClaw's own timeout, Harbor's teardown) or the proxy cut: what had arrived,
      // as a failed reply (its text, if any, comes back as OpenClaw's marker; its calls are dropped)
      let answer = parseStream(e.resp_text ?? "", status || 200);
      if (e.client_disconnected || e.proxy_shutdown || status === 0) {
        answer = { ...answer, stop: "error", error: e.client_disconnected ? "the client hung up" : "no answer",
          blocks: answer.blocks.filter((b) => b.type !== "toolCall") };
      }
      chat.push({ seq: e.seq, status, raw: e.req_text, request, answer, final: request.messages?.[0]?.role !== "system", entry: e });
    } else if (e.method === "POST" && urlPath(e) === "/v1/embeddings") embeddings.push(e);
    else other.push(e);
  }
  return { chat, embeddings, other };
}

interface State {
  report: string[]; tally: Tally; missing: boolean; stopNote: string;
  fail(msg: string): Error; end(msg: string): Error;
}

/** The recorded requests, consumed in order. */
class Replayer {
  k = 0;
  constructor(readonly calls: Call[], readonly st: State, readonly allowed: Set<string>) {}

  compareBody(mine: Obj, call: Call, label: string) {
    this.st.tally.compare(`${label} (seq ${call.seq})`, mine, JSON.stringify(mine), call.request, call.raw,
      { note: call.status !== 200 ? ` [HTTP ${call.status}]` : call.answer.error ? ` [${call.answer.error}]` : "" });
  }

  exchange(mine: Obj, final: boolean): Call {
    const call = this.calls[this.k];
    const label = `${final ? "finalization" : "request"} ${this.k + 1}`;
    if (!call) throw this.st.fail(`the copy sent ${label}, but OpenClaw sent only ${this.calls.length}`);
    if (call.final !== final) this.st.report.push(`  note: OpenClaw's request ${this.k + 1} is ${call.final ? "a finalization" : "a main request"}`);
    this.compareBody(mine, call, label);
    this.k++;
    return call;
  }

  /** OpenClaw's next request (it holds what came after the copy's last one). */
  next(): Call | undefined {
    return this.calls[this.k];
  }

  /** The text OpenClaw sent back for call `index` of the reply that `reply` is (its calls in order, by name and
   * arguments), from the first later request that holds it. */
  recordedResult(callIds: string[], index: number, reply: Answer): string | undefined {
    const calls = answerCalls(reply);
    // the assistant message that is this reply: its calls by name and arguments; failing that (a recording whose
    // arguments differ, which the request comparison then reports), by name alone
    const args = (c: Obj) => { try { return canonical(JSON.parse(c.function?.arguments ?? "null")); } catch { return "?"; } };
    for (const strict of [true, false]) {
      for (let j = this.k; j < this.calls.length; j++) {
        const msgs = (this.calls[j]!.request.messages ?? []) as Obj[];
        for (let i = msgs.length - 1; i >= 0; i--) {
          const m = msgs[i]!;
          const tc = m.tool_calls as Obj[] | undefined;
          if (m.role !== "assistant" || !tc || tc.length !== calls.length) continue;
          if (!tc.every((c, n) => c.function?.name === resolveToolCallName(calls[n]!.name, this.allowed)
            && (!strict || args(c) === canonical(JSON.parse(calls[n]!.raw))))) continue;
          const id = tc[index]!.id;
          const res = msgs.slice(i + 1).find((x) => x.role === "tool" && x.tool_call_id === id);
          return res === undefined ? undefined : String(res.content);
        }
      }
    }
    void callIds;
    return undefined;
  }
}

// ---------- the host ----------

interface Ctx {
  w: With; wire: OpenClawWire; harness: Harness; values: HostValues; st?: State; rep?: Replayer;
  needContext: boolean; contextText?: string; lastBody?: Obj; lastAnswer?: Answer;
  toolsRanThisAttempt: boolean; retries: Record<string, number>;
  live?: { post: (body: Obj) => Promise<Answer>; embeddings: () => Promise<void>; contextValues: () => Record<string, string>; stamp: () => string };
}

/** The finalization's messages: the last request's conversation in the restricted attempt's projection (no system
 * prompt; the task without its stamp and Runtime line; runtime context unquoted), then the instruction. */
function finalizationMessages(ctx: Ctx, task: string, instruction: string, times: number): Obj[] {
  const msgs = structuredClone((ctx.lastBody?.messages ?? []) as Obj[]).slice(1);
  const out: Obj[] = [];
  let first = true;
  for (const m of msgs) {
    if (m.role === "user" && typeof m.content === "string") {
      const v = parseContext(ctx.w, m.content);
      if (v) {
        out.push({ role: "user", content: rawContextText(ctx.w, v) });
        continue;
      }
      if (first) {
        out.push({ role: "user", content: task });
        first = false;
        continue;
      }
    }
    out.push(m);
  }
  for (let i = 0; i < times; i++) out.push({ role: "user", content: instruction });
  return out;
}

function makeHost(ctx: Ctx, task: string, taskText: string): Host {
  const w = ctx.w;
  const st = ctx.st;
  const rep = ctx.rep;
  let pendingAnswer: Answer | undefined;
  return {
    ...baseHost(task, () => ctx.values),
    async model(request: Request) {
      const body = ctx.wire.body(request);
      ctx.lastBody = body;
      let answer: Answer;
      if (rep) answer = rep.exchange(body, false).answer;
      else answer = await ctx.live!.post(body);
      ctx.lastAnswer = answer;
      pendingAnswer = answer;
      (ctx as Obj).taken = new Set<number>();
      return toFausth(answer);
    },
    reasons(tool: string, args: Json) {
      if (!rep || !pendingAnswer) return null;
      const calls = answerCalls(pendingAnswer);
      const allowed = new Set(Object.keys(ctx.harness.tools ?? {}));
      const i = calls.findIndex((c) => resolveToolCallName(c.name, allowed) === tool && canonical(JSON.parse(c.raw)) === canonical(args));
      if (i < 0) return null;
      const text = rep.recordedResult([], i, pendingAnswer);
      const m = text === undefined ? null : /^Validation failed for tool "[^"]*":\n([\s\S]*)\n\nReceived arguments:\n[\s\S]*$/.exec(text);
      return m ? m[1]! : null;
    },
    async call(id: string, input: Json) {
      const inp = input as Obj;
      if (id === "openclaw_task") {
        return { ok: true, result: { decision: "replace", text: taskText } };
      }
      if (id === "openclaw_memory") {
        // OpenClaw opens the memory provider (whose start-up sync embeds) only for the project memory bootstrap, which
        // needs a project key (prepareProjectMemoryBootstrap): outside a git repository there is no sync
        if (!inp.with.project_key) {
          if (rep) ctx.st!.report.push("memory: no start-up sync (no git repository, no project key)");
          return allow;
        }
        if (rep) {
          const body = embeddingsBody(String(inp.with.model), [{ path: "USER.md", text: readFileSync(join(HERE, "checks", "renders", "USER.md"), "utf8") }]);
          ctx.st!.report.push(`memory: the start-up sync's embeddings request (${body.length} bytes) is compared with OpenClaw's below`);
          (ctx as Obj).embeddingsBody = body;
        } else await ctx.live!.embeddings();
        return allow;
      }
      if (id === "openclaw_runtime_context") {
        if (!ctx.needContext) return allow;
        ctx.needContext = false;
        ctx.toolsRanThisAttempt = false;
        let text: string;
        if (rep) {
          text = ctx.contextText ?? "";
          if (!text) throw st!.fail("no recorded runtime-context message for this attempt");
        } else text = contextText(w, ctx.live!.contextValues());
        return { ok: true, result: { decision: "add_context", text, wrap: false } };
      }
      if (id === "openclaw_coerce") {
        const call = inp.call as Obj;
        const schema = ctx.harness.tools?.[String(call.tool)]?.input;
        const coerced = coercedArgs(schema, call.args);
        return coerced === undefined ? allow : { ok: true, result: { decision: "modify", args: coerced, shown: "model" } };
      }
      if (id === "openclaw_reply") return { ok: true, result: await replyDecision(ctx, inp, task) };
      if (id === "openclaw_names") {
        const calls = ((inp.reply?.tool_calls ?? []) as Obj[]).map((c) => ({ call_id: String(c.call_id), tool: String(c.tool) }));
        const allowed = new Set(Object.keys(ctx.harness.tools ?? {}));
        const renamed = calls.map((c) => ({ call_id: c.call_id, tool: resolveToolCallName(c.tool, allowed) }));
        if (renamed.every((c, i) => c.tool === calls[i]!.tool)) return allow;
        return { ok: true, result: { decision: "modify", calls: renamed } };
      }
      // a tool
      ctx.toolsRanThisAttempt = true;
      if (rep) {
        const calls = pendingAnswer ? answerCalls(pendingAnswer) : [];
        const allowed = new Set(Object.keys(ctx.harness.tools ?? {}));
        const named = (c: { name: string }) => resolveToolCallName(c.name, allowed) === id;
        const taken = (ctx as Obj).taken ??= new Set<number>();
        const i = calls.findIndex((c, n) => !taken.has(n) && named(c) && canonical(JSON.parse(c.raw)) === canonical(inp));
        let text = i < 0 ? undefined : rep.recordedResult([], i, pendingAnswer!);
        if (i < 0) {
          // coerced arguments: the call whose coerced arguments are these
          const j = calls.findIndex((c, n) => !taken.has(n) && named(c) && canonical(coercedArgs(ctx.harness.tools?.[id]?.input, JSON.parse(c.raw)) as Json ?? null) === canonical(inp));
          if (j >= 0) text = rep.recordedResult([], j, pendingAnswer!);
          if (j < 0) throw st!.fail(`no recorded call of ${id} with these arguments`);
          taken.add(j);
        } else taken.add(i);
        if (text === undefined) {
          st!.missing = true;
          throw st!.end("the recording has no tool result for this call: OpenClaw's run ended before its next request");
        }
        return { ok: true, result: text };
      }
      return runTool(id, input);
    },
  };
}

/** The post_response binding: what OpenClaw does with a reply before (or instead of) running its calls. */
async function replyDecision(ctx: Ctx, inp: Obj, task: string): Promise<Obj> {
  const w = ctx.w;
  const reply = inp.reply as Obj;
  const answer = ctx.lastAnswer!;
  const failed = typeof reply.failure === "string";
  const calls = (reply.tool_calls ?? []) as Obj[];
  if (!failed && calls.length > 0) return { decision: "allow" };
  const visible = answerText(answer).trim().length > 0;
  if (ctx.rep) {
    const st = ctx.st!;
    const next = ctx.rep.next();
    if (!next) {
      if (failed) {
        st.report.push(`  OpenClaw ended the run after a failed reply (${answer.error ?? reply.failure})`);
        return { decision: "end", text: `OpenClaw ended the run: ${String(answer.error ?? reply.failure)}` };
      }
      return { decision: "allow" };
    }
    if (next.final) return finalize(ctx, task, inp);
    // another attempt: [stamp] <instruction>, then a fresh runtime-context message
    const msgs = next.request.messages as Obj[];
    const ctxMsg = msgs.at(-1);
    const instr = msgs.at(-2);
    const v = ctxMsg && typeof ctxMsg.content === "string" ? parseContext(w, ctxMsg.content) : null;
    const stamped = instr && typeof instr.content === "string" ? parseStamp(w, instr.content) : null;
    if (!v || !stamped) throw st.fail(`OpenClaw's next request (seq ${next.seq}) doesn't end with an instruction and a runtime-context message`);
    const key = Object.entries(w.instructions).find(([, t]) => t === stamped.rest)?.[0]
      ?? (stamped.rest === `${w.instructions.settled_finalization} ${w.instructions.tool_failure}` ? "settled_finalization+tool_failure" : undefined);
    if (!key) st.tally.problem(`  OpenClaw's instruction isn't one of the file's: ${JSON.stringify(stamped.rest.slice(0, 120))}`);
    const port = classify(ctx, answer, failed, visible);
    if (port !== key) st.report.push(`  note: the recovery port says ${port ?? "no retry"}; OpenClaw retried with ${key ?? "another text"}`);
    st.report.push(`  OpenClaw started another attempt: ${key ?? "?"}${failed ? ` (after ${answer.error})` : ""}`);
    ctx.needContext = true;
    ctx.contextText = String(ctxMsg!.content);
    return { decision: "retry", text: fill(w.stamp, stamped.values) + stamped.rest, wrap: false, ...keep(answer) };
  }
  // live
  const key = classify(ctx, answer, failed, visible);
  if (key === undefined) return failed ? { decision: "end", text: `OpenClaw ends the run: ${String(answer.error)}` } : { decision: "allow" };
  if (key === "settled_finalization") return finalize(ctx, task, inp);
  ctx.retries[key] = (ctx.retries[key] ?? 0) + 1;
  if (key === "continue") await new Promise((r) => setTimeout(r, Math.min(30000, 1500 * 2 ** (ctx.retries[key]! - 1))));
  ctx.needContext = true;
  return { decision: "retry", text: ctx.live!.stamp() + w.instructions[key]!, wrap: false, ...keep(answer) };
}

/** A failed reply with visible text stays in the conversation as OpenClaw's marker (toFausth); others are dropped. */
const keep = (a: Answer) => (a.stop === "error" && answerText(a).trim().length > 0 ? { keep_reply: true } : {});

/** run/incomplete-turn-recovery.ts and the failover loop, approximately (NOTES.md gap 6): which instruction OpenClaw
 * starts another attempt with, or undefined (the run ends, or the turn ends normally). */
function classify(ctx: Ctx, a: Answer, failed: boolean, visible: boolean): string | undefined {
  const n = (k: string) => ctx.retries[k] ?? 0;
  if (failed) {
    if (a.status !== undefined || /stream|frame|hung up|no answer/i.test(a.error ?? "")) return n("continue") < 8 ? "continue" : undefined;
    if (/malformed tool call/.test(a.error ?? "")) return ctx.toolsRanThisAttempt && !visible ? "rejected_tool_call" : undefined;
    return undefined;
  }
  if (visible || a.stop === "length") return undefined;
  if (ctx.toolsRanThisAttempt) return "settled_finalization";
  const reasoning = a.blocks.some((b) => b.type === "thinking");
  if (reasoning) return n("reasoning_only") < 2 ? "reasoning_only" : undefined;
  return n("empty") < 1 ? "empty" : undefined;
}

/** The settled-turn finalization: a restricted attempt without system prompt and tools, asked up to twice; its text
 * ends the run. */
async function finalize(ctx: Ctx, task: string, inp: Obj): Promise<Obj> {
  const w = ctx.w;
  void inp;
  const instruction = w.instructions.settled_finalization!;
  for (let times = 1; times <= 2; times++) {
    const body = ctx.wire.textOnly(finalizationMessages(ctx, task, instruction, times));
    let answer: Answer;
    if (ctx.rep) {
      if (!ctx.rep.next()) break;
      answer = ctx.rep.exchange(body, true).answer;
    } else answer = await ctx.live!.post(body);
    if (answerText(answer).trim()) return { decision: "end", text: `finalization: ${answerText(answer).slice(0, 200)}` };
  }
  return { decision: "end", text: "finalization produced no visible answer" };
}

// ---------- replay ----------

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const { chat, embeddings, other } = readRecording(path);
  const main = chat.filter((c) => !c.final);
  if (main.length === 0) throw new Error("no main /chat/completions requests in the recording");
  const first = main[0]!.request;
  const values = hostValuesFrom(String(first.messages[0].content), promptTemplate(HARNESS));
  const harness = loadHarness(HARNESS, values);
  const w = withOf(harness);
  // the model entry's limits (decision 11): maxTokens 131072, contextWindow 524288 unless --max-tokens/--window say
  const cfg: WireConfig = { model: first.model, effort: first.reasoning_effort ?? null,
    maxTokens: Number(opt["max-tokens"] ?? 131072), contextWindow: Number(opt.window ?? 524288) };
  const out = new Report(`recording: ${path}`, `requests: ${chat.length + embeddings.length + other.length} (model ${main.length}, finalization ${chat.length - main.length}, embeddings ${embeddings.length}, other ${other.length})`,
    `host values: ${JSON.stringify({ CWD: values.CWD, PKG: values.PKG, PROVIDER: values.PROVIDER, MODEL: values.MODEL, skills: (values.SKILLS.match(/<skill>/g) ?? []).length, deferred: values.DEFERRED_TOOLS.split("\n").length })}`);
  const st: State = {
    report: out.lines, tally: new Tally("OpenClaw", out.lines, 140), missing: false, stopNote: "",
    fail(msg) { this.stopNote = msg; return new InfraFailure(msg); },
    end(msg) { this.stopNote = msg; return new HostEnd(msg); },
  };
  // the task as OpenClaw admitted it: [stamp] <task>\n\n<Runtime line>
  const taskMsg = String(first.messages[1]?.content ?? "");
  const stamped = parseStamp(w, taskMsg);
  const cut = taskMsg.lastIndexOf("\n\nRuntime: ");
  if (!stamped || cut < 0) throw new Error("the first user message isn't `[stamp] <task>\\n\\nRuntime: …`");
  // OpenClaw leaves out a field it has no value for (buildRuntimeLine): " | shell=<name>" when it can't tell the shell
  // (no $SHELL: the PC's trial containers, 2026-11-26), " | repo=<root>" outside a git repository (2026-11-30)
  const runtimeTpl = runtimeTemplates(w.runtime).find((t) => parse(t, taskMsg.slice(cut + 2)));
  const runtimeValues = runtimeTpl ? parse(runtimeTpl, taskMsg.slice(cut + 2)) : null;
  if (!runtimeTpl || !runtimeValues) throw new Error("the recorded Runtime line doesn't fit the file's template");
  const task = stamped.rest.slice(0, cut - (taskMsg.length - stamped.rest.length));
  const taskText = fill(w.stamp, stamped.values) + task + "\n\n" + fill(runtimeTpl, runtimeValues);
  st.report.push(`task: ${JSON.stringify(task.slice(0, 80))}…; stamp ${JSON.stringify(stamped.values)}; runtime ${JSON.stringify(runtimeValues)}`);
  const firstContext = String(first.messages[2]?.content ?? "");
  const { tally } = st;
  if (!parseContext(w, firstContext)) tally.problem("the first runtime-context message doesn't fit the file's template");
  const rep = new Replayer(chat, st, new Set(Object.keys(harness.tools ?? {})));
  const ctx: Ctx = { w, wire: new OpenClawWire(cfg), harness, values, st, rep, needContext: true, contextText: firstContext, toolsRanThisAttempt: false, retries: {} };
  const { log } = await runRecorded(() => run(harness, makeHost(ctx, task, taskText)), tally, () => st.stopNote,
    { harnessEnd: () => "the copy ends as OpenClaw did (harness_end)" });
  if (rep.k < chat.length) tally.problem(`the copy sent ${rep.k} model requests; OpenClaw sent ${chat.length}`);
  // the memory index's embeddings: the start-up sync's attempts, each the same body
  const mine = (ctx as Obj).embeddingsBody as string | undefined;
  let embOk = 0;
  for (const e of embeddings) {
    if (mine !== undefined && e.req_text === mine) embOk++;
    else tally.problem(`embeddings (seq ${e.seq}): ${mine === undefined ? "the copy sent none" : "differs from the copy's start-up sync body"}`);
  }
  if (mine !== undefined && embeddings.length === 0) tally.problem("embeddings: the copy's start-up sync sent a request OpenClaw didn't");
  if (embeddings.length > 0) st.report.push(`embeddings: ${embOk} of ${embeddings.length} identical to the copy's start-up sync (HTTP ${[...new Set(embeddings.map((e) => e.status))].join(", ")}; ${embeddings.length} attempt(s))`);
  if (embeddings.length > 3) st.report.push("  note: more than three embeddings attempts (a second sync); the copy's binding sends one sync");
  for (const e of other) st.report.push(`not a model request: ${summary(e)}`);
  return finish(out, tally, !st.missing, opt, { log, unsent: other.length });
}

// ---------- live (written, never run: it calls a model) ----------

async function live(opt: Record<string, string>): Promise<number> {
  const task = cliTask(opt.task);
  if (!task || !opt["base-url"] || !opt.model) throw new Error("live needs --task, --base-url and --model");
  const cwd = opt.cwd ?? process.cwd();
  const values: HostValues = liveHostValues(cwd, opt.pkg ?? "/usr/lib/node_modules/openclaw", opt.model);
  const harness = loadHarness(HARNESS, values);
  const w = withOf(harness);
  const cfg: WireConfig = { model: opt.model, effort: opt.effort ?? "high", maxTokens: Number(opt["max-tokens"] ?? 131072),
    contextWindow: Number(opt.window ?? 524288) };
  const key = process.env[opt["key-env"] ?? "OPENAI_API_KEY"] ?? "";
  const base = opt["base-url"].replace(/\/+$/, "");
  const headers = { "content-type": "application/json", authorization: `Bearer ${key}` };
  const post = async (body: Obj): Promise<Answer> => {
    const res = await httpPost(`${base}/chat/completions`, JSON.stringify(body), headers);
    if (res.status === NO_ANSWER) return { blocks: [], stop: "error", finishReason: null, usage: null, error: `Connection error. ${res.text}` };
    return parseStream(res.text, res.status);
  };
  const embeddings = async () => {
    const body = embeddingsBody("text-embedding-3-small", memoryFiles(cwd));
    for (let attempt = 0; attempt < 3; attempt++) {
      const res = await httpPost(`${base}/embeddings`, body, headers);
      if (res.status >= 200 && res.status < 300) return;
      await new Promise((r) => setTimeout(r, 500 * (attempt + 1)));
    }
  };
  const date = new Date().toISOString().slice(0, 10);
  const tz = Intl.DateTimeFormat().resolvedOptions().timeZone;
  const ctx: Ctx = {
    w, wire: new OpenClawWire(cfg), harness, values, needContext: true, toolsRanThisAttempt: false, retries: {},
    live: { post, embeddings, contextValues: () => ({ exec_sessions: "none", date, timezone: tz }), stamp: () => liveStamp(w) },
  };
  const os = await import("node:os");
  // repo=<root> only inside a git repository (the root PROJECT_KEY names)
  const repo = values.PROJECT_KEY.startsWith("path:") ? decodeURIComponent(values.PROJECT_KEY.slice(5)) : "";
  const runtime = fill(repo ? w.runtime : w.runtime.replace(" | repo={repo}", ""), {
    host: os.hostname(), repo, os: os.type(), kernel: os.release(), arch: os.arch(), node: process.version,
    model: `openai/${opt.model}`, shell: (process.env.SHELL ?? "/bin/bash").split("/").pop() ?? "bash",
  });
  const taskText = `${liveStamp(w)}${task}\n\n${runtime}`;
  const host = makeHost(ctx, task, taskText);
  if (opt["no-tools"] !== undefined) {
    const call = host.call.bind(host);
    host.call = async (id, input) => (id.startsWith("openclaw_") ? call(id, input) : { ok: true, result: "Tools are disabled in this smoke test." });
  }
  return liveFinish(await run(harness, host), opt.log);
}

await main(process.argv.slice(2), { replay, live });
