// Bare runner for the DeepSeek Harness (dsh) 0.2.2-rc.1 rebuild: harness.yaml (+ title.yaml) on Fausth's TypeScript
// engine, dsh's Chat Completions wire (wire.ts: pi-ai's request path), its overflow compaction (compaction.ts) and stub
// tools (tools.ts).
//
//   run.ts replay <recording.jsonl> [--report FILE] [--log FILE] [--window N --max-tokens N]
//   run.ts live --task <text|@file> --base-url <url> --model <id> [--key-env NAME] [--effort high] [--cwd DIR]
//               [--log FILE] [--no-tools]
//
// replay checks a recording of the original dsh made by Mouseion's proxy (or by checks/run_dsh.sh, which runs dsh's own
// code offline in front of a scripted model): the copy gets dsh's recorded answers and the tool results dsh sent, and
// every model request the copy builds (main, title, compaction summary) is compared with the one dsh sent
// (JSON-normalised, then byte for byte). Exit 0 when all match. Never run `live` with tools on a machine you care
// about; the tools are stubs anyway, and `--no-tools` answers every call with a fixed text.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { HostEnd, InfraFailure, run, type Host } from "#fausth/engine.js";
import { fillFrom, type Harness } from "#fausth/harness.js";
import { harnessBinding } from "#fausth/launch.js";
import type { Log } from "#fausth/log.js";
import type { Request } from "#fausth/render.js";
import type { Json } from "#fausth/values.js";
import { checkpointOf, overflowPlan, retryDecision, type CompactWith } from "./compaction.js";
import { main, task as taskText } from "#lib/cli.js";
import { normalise, Tally } from "#lib/compare.js";
import { ALLOW as allow, hookWith, loadHarness } from "#lib/harness.js";
import { baseHost } from "#lib/host.js";
import { finish as liveFinish, post as httpPost } from "#lib/live.js";
import { readLines, summary, urlPath } from "#lib/recording.js";
import { Calls, finish, runRecorded } from "#lib/replay.js";
import { Report } from "#lib/verdict.js";
import { repeatReminders, runTool, violations } from "./tools.js";
import { DshWire, httpFailure, MAX_RETRIES, parseStream, RETRYABLE, toFausth, type Answer, type WireConfig } from "./wire.js";

type Obj = Record<string, any>;
const HERE = dirname(fileURLToPath(import.meta.url));
const HARNESS = join(HERE, "harness.yaml");
const TITLE_START = "Create a concise title for an AI coding-assistant session";
const INSTRUCTIONS_START = "<system-reminder>\nThe following workspace instructions";
const CONTEXT_HEAD = "Current runtime context. This snapshot supersedes earlier runtime-context snapshots.";
const DEFAULTS = { contextWindow: 1_000_000, maxTokens: 128_000 };

/** dsh_prune (pre_request): the tool results the last overflow compaction pruned in place that the conversation still
 * holds, rewritten to their pruned text for this and every later request (`rewrite`, Fausth 0.7.3; NOTES.md gap 7). */
function pruneDecision(pruned: Map<string, string>, inp: Obj): Obj {
  const held = new Set((inp.context as Obj[]).filter((m) => m.role === "tool").map((m) => String(m.call_id)));
  const results = [...pruned].filter(([id]) => held.has(id)).map(([call_id, text]) => ({ call_id, text }));
  pruned.clear();
  return results.length > 0 ? { decision: "rewrite", results } : { decision: "allow" };
}

const isSnapshot = (t: string) => t.startsWith(CONTEXT_HEAD);
const failureCode = (reply: Obj) => (typeof reply.failure === "string" ? reply.failure.split(":")[0]! : null);

/** The runtime-context snapshot for a working directory, as the engine fills the hook's text (`"${CWD:json}"`), for
 * the snapshot a compaction writes again. */
const snapshotFor = (h: Harness, cwd: string) => fillFrom(String(hookWith(h, "dsh-runtime-context").text), { CWD: cwd });

/** dsh-agent-instructions' reminder for the instruction files found (AGENTS.md, CLAUDE.md and their .local overlays
 * in the working directory; budget truncation not ported, NOTES.md gap 4). */
function instructionsFor(h: Harness, files: { name: string; content: string }[]): string | null {
  if (files.length === 0) return null;
  const w = hookWith(h, "dsh-instructions");
  const blocks = files.map((f) => String(w.file).replace("{name}", f.name).replace("{content}", f.content.replaceAll("</system-reminder>", "<\\/system-reminder>")));
  return `${w.head}${w.separator}${blocks.join(String(w.separator))}${w.tail}`;
}

/** The title binding's task: dsh's frame and JSON.stringify([{seq, text}]), or null when it is over max_input_bytes
 * (dsh then sends no title request at all; research corrected, NOTES.md). */
function titleTask(h: Harness, task: string): string | null {
  const w = hookWith(h, "dsh-title");
  const text = `${w.frame}${JSON.stringify([{ seq: w.seq, text: task }])}`;
  return Buffer.byteLength(text, "utf8") <= Number(w.max_input_bytes) ? text : null;
}

// ---------- recordings ----------

interface Call { seq: number; status: number; raw: string; request: Obj; answer: Answer; broken: boolean }

function readRecording(path: string): { chat: Call[]; other: Obj[] } {
  const chat: Call[] = [];
  const other: Obj[] = [];
  for (const e of readLines(path) as Obj[]) {
    if (e.method === "POST" && urlPath(e) === "/v1/chat/completions" && typeof e.req_text === "string") {
      const broken = Boolean(e.client_disconnected || e.error || e.proxy_shutdown);
      const answer = e.status === 200 ? parseStream(e.resp_text ?? "") : httpFailure(e.status ?? 0, e.resp_text ?? "");
      chat.push({ seq: e.seq, status: e.status, raw: e.req_text, request: JSON.parse(e.req_text), answer, broken });
    } else other.push(e);
  }
  chat.sort((a, b) => a.seq - b.seq);
  return { chat, other };
}

const kindOf = (c: Call, instruction: string) => {
  const msgs = (c.request.messages ?? []) as Obj[];
  if (String(msgs[0]?.content ?? "").startsWith(TITLE_START)) return "title";
  if (msgs.at(-1)?.role === "user" && msgs.at(-1)?.content === instruction) return "summary";
  return "main";
};

interface State {
  report: string[]; tally: Tally; missing: boolean; stopNote: string;
  fail(msg: string): Error; end(msg: string): Error;
}

/** The recorded requests of one kind (main, title, summary), consumed in order. */
class Replayer {
  k = 0;
  /** requests dsh sent again before the answer the copy gets next (Fausth 0.7.3 `attempts`) */
  attempts: string[] = [];
  constructor(readonly label: string, readonly calls: Call[], readonly st: State) {}

  compare(mine: Obj, call: Call, label: string) {
    this.st.tally.compare(`${label} (seq ${call.seq})`, mine, JSON.stringify(mine), call.request, call.raw, { note: call.status !== 200 ? ` [HTTP ${call.status}]` : "" });
  }

  /** The response's `attempts` member for the requests sent again before it. */
  sent(): { attempts?: string[] } {
    return this.attempts.length > 0 ? { attempts: this.attempts.splice(0) } : {};
  }

  /** The copy's request against dsh's next one. `retries` > 0: dsh's retry policy (dsh-llm-retry, normal mode: 5
   * retries per step of EMPTY_RESPONSE, RATE_LIMIT, SERVER, TIMEOUT, TRANSPORT) sends the same request again. */
  exchange(mine: Obj, retries: number): Answer {
    for (let attempt = 0; ; attempt++) {
      const call = this.calls[this.k];
      if (!call) throw this.st.fail(`the copy sent ${this.label} request ${this.k + 1}, but dsh sent only ${this.calls.length}`);
      this.compare(mine, call, `${this.label} ${this.k + 1}`);
      this.k++;
      if (call.broken) {
        this.st.missing = true;
        throw this.st.end(`dsh's run ended during ${this.label} request seq ${call.seq} (no complete answer recorded)`);
      }
      const f = call.answer.failure;
      if (!f || !RETRYABLE.has(f.code) || attempt >= retries) return call.answer;
      if (this.k >= this.calls.length) {
        this.st.missing = true;
        throw this.st.end(`dsh's run ended at a failed request it would retry (seq ${call.seq}: ${f.code})`);
      }
      this.attempts.push(`${this.label} ${this.k} (seq ${call.seq}): ${f.code}${call.status !== 200 ? `, HTTP ${call.status}` : ""}, sent again`);
      this.st.report.push(`  seq ${call.seq} failed (${f.code}${call.status !== 200 ? `, HTTP ${call.status}` : ""}); dsh retried`);
    }
  }

  /** dsh's next request of this kind (it holds the results of the calls just made). */
  next(): Call | undefined {
    return this.calls[this.k];
  }

  recordedResult(id: string): string | undefined {
    const msg = (this.next()?.request.messages as Obj[] | undefined)?.find((m) => m.role === "tool" && m.tool_call_id === id);
    return msg === undefined ? undefined : String(msg.content);
  }
}

// ---------- replay ----------

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const probe = loadHarness(HARNESS, { MODEL: "probe", CWD: "probe" });
  const cw = hookWith(probe, "dsh-reply") as unknown as CompactWith;
  const { chat, other } = readRecording(path);
  const main = chat.filter((c) => kindOf(c, cw.instruction) === "main");
  const titles = chat.filter((c) => kindOf(c, cw.instruction) === "title");
  const summaries = chat.filter((c) => kindOf(c, cw.instruction) === "summary");
  if (main.length === 0) throw new Error("no main /chat/completions requests in the recording");
  const first = main[0]!.request;
  const model = String(first.model);
  const msgs1 = first.messages as Obj[];
  const task = String(msgs1[1]?.content ?? "");
  const ctxMsg = msgs1.find((m, i) => i > 0 && m.role === "user" && String(m.content).startsWith(CONTEXT_HEAD));
  const cwd = ctxMsg ? JSON.parse(/Current working directory: ("(?:[^"\\]|\\.)*")\./.exec(String(ctxMsg.content))?.[1] ?? '""') as string : "";
  const harness = loadHarness(HARNESS, { MODEL: model, CWD: cwd });
  const instructions = msgs1.find((m, i) => i > 1 && m.role === "user" && String(m.content).startsWith(INSTRUCTIONS_START));
  // dsh's defaults for a model pi-ai's catalog doesn't know; a recording made with a declared window passes them
  const cfg: WireConfig = { model, effort: first.reasoning_effort ?? null, contextWindow: Number(opt.window ?? DEFAULTS.contextWindow), maxTokens: Number(opt["max-tokens"] ?? DEFAULTS.maxTokens) };
  const out = new Report(`recording: ${path}`, `requests: ${chat.length + other.length} (main ${main.length}, title ${titles.length}, summary ${summaries.length}, other ${other.length})`,
    `host values: ${JSON.stringify({ MODEL: model, CWD: cwd, EFFORT: cfg.effort, INSTRUCTIONS: instructions ? "yes" : "none" })}`);
  const st: State = {
    report: out.lines, tally: new Tally("dsh", out.lines, 140), missing: false, stopNote: "",
    fail(msg) { this.stopNote = msg; return new InfraFailure(msg); },
    end(msg) { this.stopNote = msg; return new HostEnd(msg); },
  };
  const rep = new Replayer("main", main, st);
  const titleRep = new Replayer("title", titles, st);
  const sumRep = new Replayer("summary", summaries, st);
  const wire = new DshWire(cfg);
  const titleWire = new DshWire({ ...cfg, maxTokens: Number(hookWith(harness, "dsh-title").max_output_tokens) });
  const pending = new Calls<Answer["toolCalls"][number]>({ same: (c, args) => JSON.stringify(normalise(c.args)) === JSON.stringify(normalise(args)) });
  let overflowRetries = 0;
  const pruned = new Map<string, string>(); // results the last overflow compaction pruned, for dsh_prune
  let compactions = 0;
  const titleLogs: Log[] = [];
  const reminderNotes: string[] = [];

  const takeCall = (tool: string, args: Json) => pending.take(tool, args);

  const titleHost: Host = {
    ...baseHost(null),
    async model(request: Request) {
      const a = titleRep.exchange(titleWire.body(request, { effort: "low" }), 0);
      return { ...toFausth(a), ...titleRep.sent() };
    },
    async call() { return allow; },
  };
  const titleBinding = harnessBinding(titleHost, (i) => titleTask(harness, String((i as Obj).message)), { onLog: (l) => titleLogs.push(l) });

  const host: Host = {
    ...baseHost(task, { MODEL: model, CWD: cwd }),
    async model(request: Request) {
      const answer = rep.exchange(wire.body(request), MAX_RETRIES);
      if (!answer.failure) {
        wire.answers.push(answer);
        overflowRetries = 0;
      }
      pending.reply(answer.toolCalls);
      return { ...toFausth(answer), ...rep.sent() };
    },
    // dsh's validator's words, as the recorded tool message has them
    reasons(tool: string, args: Json) {
      const c = takeCall(tool, args); // an invalid call never runs: it leaves the pending list here
      const text = c ? rep.recordedResult(c.id) : undefined;
      const prefix = "Error: invalid arguments: ";
      return text?.startsWith(prefix) ? text.slice(prefix.length) : null;
    },
    async call(id: string, input: Json) {
      const inp = input as Obj;
      if (id === "dsh_instructions") {
        if (!instructions) return allow;
        const text = String(instructions.content);
        const w = inp.with as Obj;
        if (!text.startsWith(String(w.head) + String(w.separator)) || !text.endsWith(String(w.tail))) st.tally.problem("  the recorded instruction reminder doesn't fit the file's frame");
        return { ok: true, result: { decision: "add_context", text, wrap: false } };
      }
      if (id === "dsh_title") {
        if (titleTask(harness, String(inp.message)) === null) return allow;
        const r = await titleBinding(input) as Obj;
        return r.ok === false ? r : allow;
      }
      if (id === "dsh_reply") return { ok: true, result: await replyDecision(inp) };
      if (id === "dsh_context") return { ok: true, result: contextDecision(inp) };
      if (id === "dsh_prune") return { ok: true, result: pruneDecision(pruned, inp) };
      const c = takeCall(id, input);
      if (!c) throw st.fail(`no recorded call of ${id} with these arguments`);
      const text = rep.recordedResult(c.id);
      if (text === undefined) {
        st.missing = true;
        throw st.end(`the recording has no tool result for ${c.id}: dsh's run ended before its next request`);
      }
      return text.startsWith("Error: ") ? { ok: false, error: text } : { ok: true, result: text };
    },
  };

  /** dsh_reply: dsh's verdict on the reply (post_response). */
  async function replyDecision(inp: Obj): Promise<Obj> {
    const reply = inp.reply as Obj;
    const code = failureCode(reply);
    if (code === null) {
      if (reply.finish === "length" && (reply.tool_calls ?? []).length > 0) return { decision: "modify", calls: [] };
      return { decision: "allow" };
    }
    if (code === "CONTEXT_WINDOW_EXCEEDED" && overflowRetries < 1) {
      const plan = overflowPlan(harnessSystem(), harnessTools(), inp.context as Request["messages"], cw, isSnapshot);
      if (plan === null) return { decision: "end", text: "context overflow: nothing to compact" };
      for (const [id, t] of plan.pruned) pruned.set(id, t);
      const a = sumRep.exchange(wire.body(plan.request, { maxTokens: cw.max_tokens }), 0);
      const cp = checkpointOf(a, cw, plan);
      if ("error" in cp) return { decision: "end", text: `context-overflow compaction failed: ${cp.error}` };
      compactions++;
      overflowRetries++;
      return retryDecision(plan, cp.text, snapshotFor(harness, cwd));
    }
    st.stopNote = `dsh's run ends at a failed reply (${reply.failure})`;
    return { decision: "end", text: String(reply.failure) };
  }

  /** dsh_context: the k-th user message dsh added before the next request (taken from the recording: reminders,
   * notices, a changed snapshot); the repeat-tool reminders among them are checked against the ported rule. */
  function contextDecision(inp: Obj): Obj {
    const next = rep.next();
    if (!next) return { decision: "allow" };
    const mineCount = wire.body({ system: "", tools: [], messages: inp.context }).messages.length;
    const theirs = next.request.messages as Obj[];
    const m = theirs[mineCount];
    if (Number(inp.with.k) === 1) {
      const extras = theirs.slice(mineCount).filter((x, i) => x.role === "user" && theirs.slice(mineCount, mineCount + i).every((y) => y.role === "user"));
      const recorded = extras.map((x) => String(x.content)).filter((t) => t.startsWith("You are repeating the exact same tool call") || t.startsWith("Repeated tool call detected:"));
      const view = (inp.view as Obj[]).filter((v) => typeof v.tool === "string");
      const computed = repeatReminders(view.map((v) => ({ step: v.step, tool: v.tool, args: v.args })), Number(inp.step));
      if (JSON.stringify(recorded) !== JSON.stringify(computed)) {
        st.tally.problem(`  step ${inp.step}: repeat-tool reminders: dsh sent ${recorded.length}, the ported rule gives ${computed.length}`);
      } else if (computed.length > 0) reminderNotes.push(`step ${inp.step}: ${computed.length} repeat-tool reminder(s), as the ported rule gives them`);
    }
    if (!m || m.role !== "user") return { decision: "allow" };
    return { decision: "add_context", text: String(m.content), wrap: false };
  }

  const harnessSystem = () => String(harness.prompt);
  const harnessTools = () => Object.entries(harness.tools ?? {}).map(([name, t]) => ({ name, description: String((t as Obj).description), input: (t as Obj).input as Json }));

  const { tally } = st;
  const { log } = await runRecorded(() => run(harness, host), tally, () => st.stopNote,
    { harnessEnd: () => `the copy ends as dsh did (harness_end): ${st.stopNote}` });
  for (const [r, n] of [[rep, main.length], [titleRep, titles.length], [sumRep, summaries.length]] as const) {
    if (r.k < n) tally.problem(`the copy sent ${r.k} ${r.label} requests; dsh sent ${n}`);
  }
  for (const e of other) st.report.push(`not a model request: ${summary(e)}`);
  if (compactions > 0) st.report.push(`context-overflow compactions: ${compactions}`);
  out.add(...reminderNotes);
  return finish(out, tally, !st.missing, opt, { log, logs: titleLogs.map((l, i) => [`.title-${i + 1}.jsonl`, l]), unsent: other.length });
}

// ---------- live (written, never run: it calls a model) ----------

async function live(opt: Record<string, string>): Promise<number> {
  const task = taskText(opt.task);
  if (!task || !opt["base-url"] || !opt.model) throw new Error("live needs --task, --base-url and --model");
  const cwd = opt.cwd ?? process.cwd();
  const harness = loadHarness(HARNESS, { MODEL: opt.model, CWD: cwd });
  const cw = hookWith(harness, "dsh-reply") as unknown as CompactWith;
  const cfg: WireConfig = { model: opt.model, effort: opt.effort ?? "high", ...DEFAULTS };
  const key = process.env[opt["key-env"] ?? "MOUSEION_PROXY_KEY"] ?? "";
  const url = `${opt["base-url"].replace(/\/+$/, "")}/chat/completions`;
  const send = async (body: Obj): Promise<Answer> => {
    // one try: dsh's retries (below) go by the failure's code, not only the status
    const res = await httpPost(url, JSON.stringify(body), { "content-type": "application/json", authorization: `Bearer ${key}`, "user-agent": "deepseek-harness/0.2.2-rc.1 (+https://github.com/deepseek-ai/deepseek-harness)" });
    return res.status === 200 ? parseStream(res.text) : httpFailure(res.status, res.text);
  };
  // dsh-llm-retry: 0.5 s doubling to 10 s, ±10 % jitter, 5 retries per step of the retryable codes
  const sentAgain: string[] = [];
  const post = async (body: Obj, retries: number): Promise<Answer> => {
    for (let attempt = 0; ; attempt++) {
      const a = await send(body);
      if (!a.failure || !RETRYABLE.has(a.failure.code) || attempt >= retries) return a;
      sentAgain.push(`${a.failure.code}, sent again`);
      const delay = Math.min(500 * 2 ** attempt, 10_000) * (0.9 + 0.2 * Math.random());
      await new Promise((r) => setTimeout(r, Math.min(delay, 10_000)));
    }
  };
  const wire = new DshWire(cfg);
  const titleWire = new DshWire({ ...cfg, maxTokens: Number(hookWith(harness, "dsh-title").max_output_tokens) });
  let overflowRetries = 0;
  const pruned = new Map<string, string>(); // results the last overflow compaction pruned, for dsh_prune
  const titleHost: Host = {
    ...baseHost(null),
    async model(request: Request) { return toFausth(await send(titleWire.body(request, { effort: "low" }))); },
    async call() { return allow; },
  };
  const titleBinding = harnessBinding(titleHost, (i) => titleTask(harness, String((i as Obj).message)));
  const instructionFiles = () => {
    const out: { name: string; content: string }[] = [];
    for (const name of ["AGENTS.md", "AGENTS.local.md", "CLAUDE.md", "CLAUDE.local.md"]) {
      try { out.push({ name, content: readFileSync(join(cwd, name), "utf8") }); } catch { /* absent */ }
    }
    return out;
  };
  const schemas = new Map(Object.entries(harness.tools ?? {}).map(([n, t]) => [n, (t as Obj).input as Obj]));
  const host: Host = {
    ...baseHost(task, { MODEL: opt.model!, CWD: cwd }),
    async model(request: Request) {
      const a = await post(wire.body(request), 5);
      if (!a.failure) { wire.answers.push(a); overflowRetries = 0; }
      return { ...toFausth(a), ...(sentAgain.length > 0 ? { attempts: sentAgain.splice(0) } : {}) };
    },
    reasons(tool: string, args: Json) {
      const s = schemas.get(tool);
      return s ? violations(s, args).join("; ") || null : null;
    },
    async call(id: string, input: Json) {
      const inp = input as Obj;
      if (id === "dsh_instructions") {
        const text = instructionsFor(harness, instructionFiles());
        return text === null ? allow : { ok: true, result: { decision: "add_context", text, wrap: false } };
      }
      if (id === "dsh_title") {
        if (titleTask(harness, String(inp.message)) !== null) void titleBinding(input).catch(() => undefined); // in the background, as dsh
        return allow;
      }
      if (id === "dsh_reply") {
        const reply = inp.reply as Obj;
        const code = failureCode(reply);
        if (code === null) return { ok: true, result: reply.finish === "length" && (reply.tool_calls ?? []).length > 0 ? { decision: "modify", calls: [] } : { decision: "allow" } };
        if (code === "CONTEXT_WINDOW_EXCEEDED" && overflowRetries < 1) {
          const system = String(harness.prompt);
          const tools = Object.entries(harness.tools ?? {}).map(([name, t]) => ({ name, description: String((t as Obj).description), input: (t as Obj).input as Json }));
          const plan = overflowPlan(system, tools, inp.context as Request["messages"], cw, isSnapshot);
          if (plan === null) return { ok: true, result: { decision: "end", text: "context overflow: nothing to compact" } };
          for (const [cid, t] of plan.pruned) pruned.set(cid, t);
          const cp = checkpointOf(await send(wire.body(plan.request, { maxTokens: cw.max_tokens })), cw, plan);
          if ("error" in cp) return { ok: true, result: { decision: "end", text: cp.error } };
          overflowRetries++;
          return { ok: true, result: retryDecision(plan, cp.text, snapshotFor(harness, cwd)) };
        }
        return { ok: true, result: { decision: "end", text: String(reply.failure) } };
      }
      if (id === "dsh_prune") return { ok: true, result: pruneDecision(pruned, inp) };
      if (id === "dsh_context") {
        const view = (inp.view as Obj[]).filter((v) => typeof v.tool === "string");
        const texts = repeatReminders(view.map((v) => ({ step: v.step, tool: v.tool, args: v.args })), Number(inp.step));
        const t = texts[Number(inp.with.k) - 1];
        return { ok: true, result: t === undefined ? { decision: "allow" } : { decision: "add_context", text: t, wrap: false } };
      }
      if (opt["no-tools"] !== undefined) return { ok: true, result: "Tools are disabled in this smoke test." };
      return runTool(id, input);
    },
  };
  return liveFinish(await run(harness, host), opt.log);
}

await main(process.argv.slice(2), { replay, live });
