// Bare runner for the MiMo Code 0.1.17 rebuild: harness.yaml (+ title.yaml, writer.yaml) on Fausth's TypeScript
// engine, MiMo's Chat Completions wire (wire.ts), its hook bindings (mimo.ts) and stub tools (tools.ts).
//
//   run.ts replay <recording.jsonl> [--report FILE] [--log FILE]
//   run.ts live --task <text|@file> --base-url <url> --model <id> [--key-env NAME] [--effort high]
//               [--max-tokens 128000] [--cwd DIR] [--git] [--data-home DIR] [--log FILE] [--no-tools]
//   either takes --max-context N: MiMo's MIMOCODE_COMPACTION_MAX_CONTEXT (the checkpoint ladder is over ⌊0.9 × N⌋,
//   the host value USABLE_CONTEXT; without it the assumed 1,000,000 window)
//
// replay checks a recording of the original MiMo made by Mouseion's proxy (or by checks/capture.py, which runs MiMo's
// released binary offline through a test instance of the proxy): the copy gets MiMo's recorded answers and the tool
// results MiMo sent, and every model request the copy builds (main, title, checkpoint writer) is compared with the
// one MiMo sent (JSON-normalised, then byte for byte). The title and the writer run beside the main loop in MiMo;
// the replay runs each launch to its end when it is launched and matches it with its own recorded requests. Exit 0
// when all match. Never run `live` with tools on a machine you care about; the tools are stubs anyway, and
// `--no-tools` answers every call with a fixed text. MIT, (c) 2026 MiMo Code, Xiaomi Corporation, (c) 2025 opencode.
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { HostEnd, InfraFailure, run, type Host } from "#fausth/engine.js";
import type { Harness } from "#fausth/harness.js";
import { harnessBinding } from "#fausth/launch.js";
import type { Log } from "#fausth/log.js";
import type { Request } from "#fausth/render.js";
import type { Json } from "#fausth/values.js";
import { main as cli, task as taskText } from "#lib/cli.js";
import { Tally } from "#lib/compare.js";
import { loadHarness, promptTemplate } from "#lib/harness.js";
import { baseHost } from "#lib/host.js";
import { finish as liveFinish, post as httpPost } from "#lib/live.js";
import { readLines, summary, urlPath } from "#lib/recording.js";
import { finish, runRecorded } from "#lib/replay.js";
import { Report } from "#lib/verdict.js";
import { hostValuesFrom, liveHostValues, type HostValues } from "./loader.js";
import { allow, boundary, CallState, Checkpoints, loopStreak, message, quoteTask, titleText, usableWindow } from "./mimo.js";
import { invalidAnswer, notPermitted, runTool, WRITER_TOOLS } from "./tools.js";
import { chatMessages, MimoWire, parseStream, reportedTotal, toFausth, type Answer, type WireConfig } from "./wire.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const HARNESS = join(HERE, "harness.yaml");
const TITLE_MARK = "Generate only a title";
const WRITER_MARK = "<system-reminder>\nYou are now operating in checkpoint-writer mode.";
const NUDGE_HEAD = "<system-reminder>\nThe previous attempt at this checkpoint had validation errors.";

type Obj = Record<string, any>;

function writerValues(system: string, v: HostValues): Record<string, string> {
  return { PARENT_SYSTEM: system, XDG_DATA_HOME: v.XDG_DATA_HOME, PROJECT_ID: v.PROJECT_ID, SESSION_ID: v.SESSION_ID, CHECKPOINT_ISSUES: "" };
}

/** The issues of a recorded nudge (buildReflectionMessage), or null when it isn't one. */
function nudgeIssues(text: string): string | null {
  if (!text.startsWith(NUDGE_HEAD)) return null;
  const a = text.indexOf("same.\n\n");
  const b = text.lastIndexOf("\n\nCHECKPOINT_PATH = ");
  return a < 0 || b < a ? null : text.slice(a + 7, b);
}

// ---------- live (never run by Mouseion's checks) ----------

/** MiMo's usable window for `--max-context` (MIMOCODE_COMPACTION_MAX_CONTEXT; absent: the assumed 1,000,000). */
function usableOf(opt: Record<string, string>): number {
  const n = opt["max-context"];
  if (n !== undefined && !/^[1-9]\d*$/.test(n)) throw new Error("--max-context takes a positive whole number");
  return usableWindow(n === undefined ? undefined : Number(n));
}

/** The host value the checkpoint hook's `with.usable` names (its threshold ladder). */
function windowValues(opt: Record<string, string>): { USABLE_CONTEXT: string } {
  return { USABLE_CONTEXT: String(usableOf(opt)) };
}

/** The rebuild hook's `when`: MiMo rebuilds when the last reply's reported total reaches the usable window. */
function rebuildWhen(opt: Record<string, string>): Record<string, Json> {
  return { rebuild: { count: "tokens", min: usableOf(opt) } };
}

/** The hooks' token count (§5.5): MiMo's, the last finished reply's reported total (overflow.ts isOverflow). */
const lastTotal = (input: Json) => ({ tokens: reportedTotal((input as Obj).usage as Obj | null) });

/** MiMo's rebuilt context: one user message whose first part opens with this (session/checkpoint.ts). */
const REBUILT = "Summary of previous conversation from checkpoint files:";

async function live(opt: Record<string, string>): Promise<number> {
  const task = taskText(opt.task);
  if (!task || !opt["base-url"] || !opt.model) throw new Error("live needs --task, --base-url and --model");
  const cfg: WireConfig = { model: opt.model, maxTokens: Number(opt["max-tokens"] ?? 128000), effort: opt.effort ?? "high" };
  const wire = new MimoWire(cfg);
  const key = process.env[opt["key-env"] ?? "MOUSEION_PROXY_KEY"] ?? "";
  const url = `${opt["base-url"].replace(/\/+$/, "")}/chat/completions`;
  const cwd = opt.cwd ?? process.cwd();
  const values = { ...liveHostValues(cwd, opt["data-home"] ?? `${process.env.HOME}/.local/share`, opt.git !== undefined), ...windowValues(opt) };
  const headers = {
    "content-type": "application/json", authorization: `Bearer ${key}`,
    "user-agent": "mimocode/0.1.17 ai-sdk/provider-utils/4.0.23 runtime/node", "x-session-affinity": values.SESSION_ID,
  };
  // one try each: MiMo's retries (`ask`) also send again an answer whose stream carries an error
  const post = async (payload: unknown): Promise<{ status: number; answer: Answer }> => {
    const res = await httpPost(url, JSON.stringify(payload), headers);
    return { status: res.status, answer: parseStream(res.text) };
  };
  const sentAgain: string[] = [];
  const ask = async (payload: unknown, tries: number): Promise<Answer> => {
    for (let attempt = 0; ; attempt++) {
      const r = await post(payload).catch(() => undefined);
      if (r && r.status === 200 && !r.answer.error) return r.answer;
      if (attempt >= tries) throw new InfraFailure(`HTTP ${r?.status ?? "error"}${r?.answer.error ? `: ${r.answer.error}` : ""}`);
      sentAgain.push(`HTTP ${r?.status ?? "error"}${r?.answer.error ? `: ${r.answer.error}` : ""}, sent again`);
      await new Promise((res) => setTimeout(res, Math.min(30000, 2000 * 2 ** attempt)));
    }
  };
  const harness = loadHarness(HARNESS, values, rebuildWhen(opt));
  const state = new CallState(harness, (_c, computed) => computed);
  const background: Promise<unknown>[] = [];
  const titleHost: Host = {
    ...baseHost(null),
    async model(request: Request) { return toFausth(await ask(wire.titleBody(request), 0)); },
    async call() { return { ok: true, result: "ok" }; },
  };
  let writerRunning = false;
  const checkpoints = new Checkpoints(() => writerRunning);
  const launchWriter = (input: Obj) => {
    const handed = input.with.harness as Harness;
    const wv = writerValues(input.system, values);
    const history = wire.history(input.context);
    const inherited = history.slice(0, boundary(history));
    const wstate = new CallState(handed, (_c, computed) => computed);
    const writerHost: Host = {
      ...baseHost(null, () => wv),
      async model(request: Request) { return toFausth(await ask(wire.writerBody(request, inherited), 5)); },
      async call(id: string, i: Json) {
        if (id === "mimo_calls") return wstate.calls(i);
        if (id === "mimo_invalid_args") return wstate.invalidArgs();
        if (id === "mimo_zod") return wstate.zod(i);
        if (id === "mimo_validate") return allow; // checkpoint.md can't be checked: the tools are stubs
        if (id === "invalid") return invalidAnswer(i);
        if (!WRITER_TOOLS.includes(id)) return { ok: false, error: notPermitted(id) };
        return runTool(id, i);
      },
    };
    writerRunning = true;
    background.push(harnessBinding(writerHost, () => input.with.task as string, { values: wv, answer: () => allow })(input as Json)
      .catch(() => undefined).finally(() => { writerRunning = false; }));
  };
  const host: Host = {
    ...baseHost(task, () => values),
    tokens: lastTotal,
    async model(request: Request) {
      const a = await ask(wire.body(request), 5);
      return { ...toFausth(a), ...(sentAgain.length > 0 ? { attempts: sentAgain.splice(0) } : {}) };
    },
    async call(id: string, input: Json) {
      const i = input as Obj;
      if (id === "mimo_message") return message(input);
      if (id === "make_title") {
        const text = titleText(i.message, i.with.head);
        if (text !== null) background.push(harnessBinding(titleHost, () => text, { answer: () => allow })(input).catch(() => undefined));
        return allow;
      }
      if (id === "mimo_checkpoint") {
        if (checkpoints.fire(reportedTotal(i.usage), Number(i.with.usable))) launchWriter(i);
        return allow;
      }
      if (id === "mimo_rebuild") {
        process.stderr.write(`MiMo would rebuild its context from checkpoint.md here (reported total ${reportedTotal(i.usage)}); not built (NOTES.md gap 19), so the run ends\n`);
        return { ok: true, result: { decision: "end" } };
      }
      if (id === "mimo_loop") return loopStreak(input);
      if (id === "mimo_calls") return state.calls(input);
      if (id === "mimo_invalid_args") return state.invalidArgs();
      if (id === "mimo_zod") return state.zod(input);
      if (id === "invalid") return invalidAnswer(input);
      if (opt["no-tools"] !== undefined) return { ok: true, result: "Tools are disabled in this smoke test." };
      return runTool(id, input);
    },
  };
  const log = await run(harness, host);
  await Promise.all(background); // `mimo run` waits for a writer in flight
  return liveFinish(log, opt.log);
}

// ---------- replay ----------

interface Call {
  seq: number; ts: number; end: number; status: number | null; raw: string; request: Obj; answer: Answer; gone: boolean;
}

function readRecording(path: string): { chat: Call[]; other: Obj[] } {
  const chat: Call[] = [];
  const other: Obj[] = [];
  for (const e of readLines(path) as Obj[]) {
    if (e.method === "POST" && urlPath(e) === "/v1/chat/completions" && typeof e.req_text === "string") {
      chat.push({
        seq: e.seq, ts: e.ts ?? 0, end: (e.ts ?? 0) + (e.latency_s ?? 0), status: e.status ?? null, raw: e.req_text,
        request: JSON.parse(e.req_text), answer: parseStream((e.resp_text as string) ?? ""),
        gone: Boolean(e.client_disconnected || e.proxy_shutdown),
      });
    } else other.push(e);
  }
  chat.sort((a, b) => a.seq - b.seq);
  return { chat, other };
}

const contentText = (m: Obj | undefined) => (m === undefined ? "" : typeof m.content === "string" ? m.content : JSON.stringify(m.content ?? ""));
const isTitle = (c: Call) => contentText(c.request.messages?.[1]).startsWith(TITLE_MARK);
const writerTaskIndex = (c: Call) => (c.request.messages as Obj[]).findIndex((m, i) => i > 0 && m.role === "user" && contentText(m).startsWith(WRITER_MARK));
const failed = (c: Call) => c.status !== 200 || c.gone || Boolean(c.answer.error);
const why = (c: Call) => (c.gone ? `client gone after ${c.status === null ? "no answer" : `HTTP ${c.status}`}` : `HTTP ${c.status}`) + (c.answer.error ? `, ${c.answer.error}` : "");

/** A recorded stream of requests (main, title, or one writer launch) the copy's requests are matched with in order;
 * a failed request is followed by the same request again (MiMo's retries). */
class Stream {
  k = 0;
  missing = false;
  /** requests MiMo sent again before the answer the copy gets next (Fausth 0.7.3 `attempts`) */
  attempts: string[] = [];
  constructor(readonly name: string, readonly calls: Call[], readonly compare: (mine: Obj, c: Call, label: string) => void) {}

  /** The response's `attempts` member for the requests sent again before it. */
  sent(): { attempts?: string[] } {
    return this.attempts.length > 0 ? { attempts: this.attempts.splice(0) } : {};
  }

  /** The answer to the copy's request, or HostEnd where MiMo's recording ends. */
  exchange(mine: Obj, onEnd: (msg: string) => Error): Answer {
    for (;;) {
      const call = this.calls[this.k];
      if (!call) throw onEnd(`the copy sent ${this.name} request ${this.k + 1}, but MiMo sent only ${this.calls.length}`);
      this.compare(mine, call, `${this.name} ${this.k + 1}`);
      this.k++;
      if (!failed(call)) return call.answer;
      if (this.k >= this.calls.length) {
        this.missing = true;
        throw new HostEnd(`MiMo's ${this.name} ended at a failed request (seq ${call.seq}: ${why(call)})`);
      }
      this.attempts.push(`${this.name} ${this.k} (seq ${call.seq}): ${why(call)}, sent again`);
    }
  }

  /** The tool message MiMo sent for a call, from this stream's next successful request. */
  result(callId: string): string | undefined {
    const next = this.calls.slice(this.k).find((c) => !failed(c)) ?? this.calls[this.k];
    const msg = (next?.request.messages as Obj[] | undefined)?.find((m) => m.role === "tool" && m.tool_call_id === callId);
    return msg === undefined ? undefined : String(msg.content);
  }

  /** The arguments MiMo sent back for an earlier call, from this stream's next request. */
  sentArgs(callId: string): Obj | undefined {
    const next = this.calls.slice(this.k).find((c) => !failed(c)) ?? this.calls[this.k];
    for (const m of (next?.request.messages as Obj[] | undefined) ?? []) {
      for (const c of (m.tool_calls as Obj[] | undefined) ?? []) if (c.id === callId) {
        try { return JSON.parse(c.function.arguments); } catch { return undefined; }
      }
    }
    return undefined;
  }
}

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const { chat, other } = readRecording(path);
  const titles = chat.filter(isTitle);
  const writerCalls = chat.filter((c) => !isTitle(c) && writerTaskIndex(c) > 0);
  const main = chat.filter((c) => !isTitle(c) && writerTaskIndex(c) < 0);
  if (main.length === 0) throw new Error("no main /chat/completions requests in the recording");
  // writer launches: a request whose writer task is its last message starts one
  const writers: Call[][] = [];
  for (const c of writerCalls) {
    if (writerTaskIndex(c) === c.request.messages.length - 1 || writers.length === 0) writers.push([c]);
    else writers.at(-1)!.push(c);
  }
  const first = main[0]!.request;
  const system = String(first.messages[0].content);
  const parts = (first.messages as Obj[]).find((m) => m.role === "user")?.content as { type: string; text: string }[] | undefined;
  if (!Array.isArray(parts) || parts.length !== 3) throw new Error("the first user message isn't MiMo's three text parts");
  const values = { ...hostValuesFrom(system, promptTemplate(HARNESS), parts[1]!.text, parts[2]!.text), ...windowValues(opt) };
  const part1 = parts[0]!.text;
  const quoted = part1.endsWith("\n") ? part1.slice(0, -1) : part1;
  const task = quoted.startsWith('"') && quoted.endsWith('"') && quoted.includes(" ") ? quoted.slice(1, -1).replace(/\\"/g, '"') : quoted;
  if (quoteTask(task) !== part1) throw new Error("the task part isn't `mimo run`'s quoting of one argument");
  const cfg: WireConfig = { model: first.model, maxTokens: typeof first.max_tokens === "number" ? first.max_tokens : null, effort: first.reasoning_effort ?? null };
  const wire = new MimoWire(cfg);
  const harness: Harness = loadHarness(HARNESS, values, rebuildWhen(opt));
  const rep = new Report(
    `recording: ${path}`,
    `requests: ${chat.length + other.length} (main ${main.length}, title ${titles.length}, checkpoint writer ${writerCalls.length} in ${writers.length} launch(es), other ${other.length})`,
    `host values: ${JSON.stringify({ ...values, INSTRUCTIONS: values.INSTRUCTIONS ? `${values.INSTRUCTIONS.length} chars` : "" })}`,
  );
  const report = rep.lines;
  const tally = new Tally("MiMo", report, 140);
  let stopNote = "";
  const notes: string[] = [];
  const compare = (mine: Obj, call: Call, label: string) =>
    tally.compare(`${label} (seq ${call.seq})`, mine, JSON.stringify(mine), call.request, call.raw, { note: failed(call) ? ` [${why(call)}]` : "" });
  const mainStream = new Stream("main", main, compare);
  const titleStream = new Stream("title", titles, compare);
  const end = (msg: string) => { stopNote = msg; return new HostEnd(msg); };

  /** A host's tool calls answered from a stream: the reply's calls in order, each ending in reasons() or call(). */
  const recordedTools = (stream: Stream) => {
    let pending: string[] = [];
    return {
      set(ids: string[]) { pending = [...ids]; },
      reasons(): string | null {
        const id = pending.shift();
        return id === undefined ? null : (stream.result(id) ?? null);
      },
      answer(): unknown {
        const id = pending.shift();
        if (id === undefined) throw new InfraFailure("a tool call the copy didn't expect");
        const text = stream.result(id);
        // MiMo's next main request is its rebuilt context, which drops the result: the copy's rebuild hook ends the
        // run before a request could carry this stand-in (a copy that doesn't would send it, and differ).
        if (text === undefined && stream === mainStream && rebuilt(stream.k)) return { ok: true, result: "(not recorded: MiMo rebuilt its context next)" };
        if (text === undefined) {
          stream.missing = true;
          throw end(`the recording has no tool result for ${id}: MiMo's ${stream.name} ended before its next request`);
        }
        return { ok: true, result: text };
      },
    };
  };
  /** The `invalid` call's recorded error (the runtime's JSON.parse wording), else the computed one. */
  const errorFrom = (stream: Stream) => (c: { call_id: string }, computed: string) => {
    const sent = stream.sentArgs(c.call_id);
    return typeof sent?.error === "string" ? sent.error : computed;
  };

  // ---- the title ----
  const titleHost: Host = {
    ...baseHost(null),
    async model(request: Request) {
      const a = titleStream.exchange(wire.titleBody(request), (msg) => new HostEnd(msg));
      return { ...toFausth(a), ...titleStream.sent() };
    },
    async call() { return { ok: true, result: "ok" }; },
  };
  let titleNote = "";
  const makeTitle = async (input: Obj) => {
    const text = titleText(input.message, input.with.head);
    if (text === null) { titleNote = "MiMo makes no title request (no letter in the task)"; return allow; }
    try {
      await harnessBinding(titleHost, () => text, { answer: () => allow })(input as Json);
      titleNote = titles.length === 0 ? "" : `the title request ${failed(titles.at(-1)!) ? `was cut off as recorded (${why(titles.at(-1)!)})` : "completed"}`;
    } catch (e) {
      titleNote = e instanceof Error ? e.message : String(e);
    }
    return allow;
  };

  // ---- the checkpoint writer ----
  let w = 0;
  let writerEnd = -Infinity;
  let writerShort = "";
  // Whether a writer runs when MiMo decides, before main request k: when k was sent, unless k is a rebuilt context
  // (MiMo waited for the writer before rebuilding: then when the last reply ended, the tools' seconds unknown).
  const decidedAt = (k: number) => (rebuilt(k) ? (main[k - 1]?.end ?? -Infinity) : (main[k]?.ts ?? Infinity));
  const checkpoints = new Checkpoints(() => writerEnd > decidedAt(mainStream.k));
  const writerLogs: Log[] = [];
  const launchWriter = async (input: Obj) => {
    const group = writers[w];
    if (!group) {
      notes.push(`checkpoint writer ${w + 1}: the copy launched one at main request ${mainStream.k + 1}, MiMo's recording has none`);
      if (mainStream.k < main.length) tally.problems++;
      w++;
      return;
    }
    w++;
    writerEnd = Math.max(...group.map((c) => c.end));
    const n = writerTaskIndex(group[0]!) - 1;
    const history = wire.history(input.context, recordedHistory());
    const ours = boundary(history);
    notes.push(`checkpoint writer ${w}: launched before main request ${mainStream.k + 1}; inherits ${n} message(s) as recorded${ours === n ? "" : ` (the copy's estimate: ${ours})`}`);
    if (n > input.context.length) { tally.problems++; notes.push(`  the recorded writer inherits more messages than the context has`); return; }
    const inherited = history.slice(0, n);
    const stream = new Stream(`writer ${w}`, group, compare);
    const wv = writerValues(input.system, values);
    const handed = input.with.harness as Harness;
    const wstate = new CallState(handed, errorFrom(stream));
    const tools = recordedTools(stream);
    const writerHost: Host = {
      ...baseHost(null, () => wv),
      async model(request: Request) {
        const a = stream.exchange(wire.writerBody(request, inherited, stream.calls[stream.k]?.request.messages as Obj[] | undefined), (msg) => { writerShort ||= msg; return new HostEnd(msg); });
        const f = Object.assign(toFausth(a), stream.sent());
        tools.set(((f.tool_calls as Obj[] | undefined) ?? []).map((c) => c.call_id));
        // the validator's verdict for this reply, as MiMo's next request shows it
        const next = stream.calls[stream.k];
        const last = (next?.request.messages as Obj[] | undefined)?.at(-1);
        wv.CHECKPOINT_ISSUES = last && last.role === "user" && typeof last.content === "string" ? (nudgeIssues(last.content) ?? "") : "";
        return f;
      },
      reasons: () => tools.reasons(),
      async call(id: string, i: Json) {
        if (id === "mimo_calls") return wstate.calls(i);
        if (id === "mimo_invalid_args") return wstate.invalidArgs();
        if (id === "mimo_zod") return wstate.zod(i);
        if (id === "mimo_validate") {
          if (!wv.CHECKPOINT_ISSUES) return allow;
          return { ok: true, result: { decision: "continue", text: (i as Obj).with.text, wrap: false } };
        }
        if (id === "invalid") { tools.answer(); return invalidAnswer(i); }
        return tools.answer();
      },
    };
    try {
      await harnessBinding(writerHost, () => input.with.task as string, { values: wv, answer: () => allow, onLog: (l) => writerLogs.push(l) })(input as Json);
    } catch (e) {
      notes.push(`  writer ${w}: ${e instanceof Error ? e.message : String(e)}`);
    }
    if (stream.k < group.length) { tally.problems++; notes.push(`  writer ${w}: the copy sent ${stream.k} request(s); MiMo sent ${group.length}`); }
  };

  /** The messages after the system prompt of MiMo's next main request: where it put new messages (wire.MessageClock). */
  const recordedHistory = () => (main[mainStream.k]?.request.messages as Obj[] | undefined)?.slice(1);

  // ---- the rebuild (not built: NOTES.md gap 19) ----
  let rebuildAt: { k: number; total: number } | undefined;
  /** Whether MiMo's main request k is a rebuilt context (one user message after the system prompt, REBUILT first). */
  const rebuilt = (k: number) => {
    const ms = main[k]?.request.messages as Obj[] | undefined;
    const c = ms?.[1]?.content;
    const first = Array.isArray(c) ? (c[0] as Obj | undefined)?.text : c;
    return ms?.length === 2 && typeof first === "string" && first.startsWith(REBUILT);
  };
  const rebuildNote = () => {
    if (!rebuildAt) return "the copy ends the session as MiMo does (harness_end)";
    const at = `the copy's rebuild trigger fired before main request ${rebuildAt.k + 1} (reported total ${rebuildAt.total} ≥ usable ${values.USABLE_CONTEXT})`;
    if (rebuildAt.k >= main.length) { tally.problem(`${at}; MiMo sent no request after it`); return at; }
    if (!rebuilt(rebuildAt.k)) { tally.problem(`${at}; MiMo's request ${rebuildAt.k + 1} (seq ${main[rebuildAt.k]!.seq}) is no rebuilt context`); return at; }
    return `${at}: MiMo's request ${rebuildAt.k + 1} (seq ${main[rebuildAt.k]!.seq}) is its rebuilt context, the same request; the copy ends there (the rebuild isn't built, NOTES.md gap 19)`;
  };

  // ---- the main loop ----
  const state = new CallState(harness, errorFrom(mainStream));
  const tools = recordedTools(mainStream);
  const host: Host = {
    ...baseHost(task, () => values),
    tokens: lastTotal,
    async model(request: Request) {
      const answer = mainStream.exchange(wire.body(request, recordedHistory()), end);
      const f = Object.assign(toFausth(answer), mainStream.sent());
      tools.set(((f.tool_calls as Obj[] | undefined) ?? []).map((c) => c.call_id));
      return f;
    },
    // Arguments zod rejects: MiMo's text as recorded (NOTES.md gap 6).
    reasons: () => tools.reasons(),
    async call(id: string, input: Json) {
      const i = input as Obj;
      if (id === "mimo_message") return message(input);
      if (id === "make_title") return makeTitle(i);
      if (id === "mimo_checkpoint") {
        if (checkpoints.fire(reportedTotal(i.usage), Number(i.with.usable))) await launchWriter(i);
        return allow;
      }
      if (id === "mimo_rebuild") { rebuildAt = { k: mainStream.k, total: reportedTotal(i.usage) }; return { ok: true, result: { decision: "end" } }; }
      if (id === "mimo_loop") return loopStreak(input);
      if (id === "mimo_calls") return state.calls(input);
      if (id === "mimo_invalid_args") return state.invalidArgs();
      if (id === "mimo_zod") return state.zod(input);
      if (id === "invalid") { tools.answer(); return invalidAnswer(input); }
      return tools.answer();
    },
  };

  const { log } = await runRecorded(() => run(harness, host), tally, () => stopNote, { harnessEnd: () => rebuildNote() });
  if (mainStream.k < main.length) tally.problem(`the copy sent ${mainStream.k} main requests; MiMo sent ${main.length}`);
  if (titleStream.k < titles.length) tally.problem(`the copy sent ${titleStream.k} title requests; MiMo sent ${titles.length}`);
  if (w < writers.length) tally.problem(`the copy launched ${w} checkpoint writer(s); MiMo ${writers.length}`);
  // `mimo run` waits for a writer in flight: a writer cut short is a difference unless the whole recording is.
  if (writerShort && !mainStream.missing) tally.problem(`checkpoint writer: ${writerShort}, though MiMo's main loop ended normally`);
  report.push(...notes);
  for (const m of wire.clock.moved) report.push(`message order: ${m} (MiMo's clock stepped back; placed as recorded)`);
  for (const [id, l] of wire.layouts) report.push(`reply order: the reply with call ${id} reaches MiMo's history as ${l.map((b) => `[${[...b.calls.map((c) => c.slice(-6)), ...(b.reasoning ? ["reasoning"] : [])].join(", ")}]`).join(" ")} (MiMo's clock stepped back while it streamed; placed as recorded)`);
  if (titleNote) report.push(`title: ${titleNote}`);
  for (const e of other) report.push(`not a model request: ${summary(e)}`);
  const complete = !mainStream.missing;
  return finish(rep, tally, complete, opt, { log, logs: writerLogs.map((l, i) => [`.writer-${i + 1}.jsonl`, l]), unsent: other.length });
}

await cli(process.argv.slice(2), { replay, live });
