// Bare runner for the Kimi Code 2.2.0 rebuild: harness.yaml (+ subagent-coder.yaml) on Fausth's TypeScript engine,
// Kimi's Chat Completions wire (wire.ts), its compaction (compaction.ts) and stub tools (tools.ts); recordings,
// comparison, verdicts, flags and harness loading from Mouseion's runner library (lib/ts).
//
//   run.ts replay <recording.jsonl> [--report FILE] [--log FILE]
//   run.ts live --task <text|@file> --base-url <url> --model <id> [--key-env NAME] [--effort high] [--cwd DIR]
//               [--log FILE] [--no-tools]
//
// replay checks a recording of the original Kimi Code made by Mouseion's proxy (or by checks/driver.mjs, which runs
// Kimi's own code offline with a scripted model): the copy gets Kimi's recorded answers and the tool results Kimi
// sent, and every model request the copy builds (main, compaction summary, subagent) is compared with the one Kimi
// sent (JSON-normalised, then byte for byte). Exit 0 when all match. Never run `live` with tools on a machine you
// care about; the tools are stubs anyway, and `--no-tools` answers every call with a fixed text.
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { HostEnd, InfraFailure, run, type Host } from "#fausth/engine.js";
import type { Harness } from "#fausth/harness.js";
import { harnessBinding } from "#fausth/launch.js";
import type { Log } from "#fausth/log.js";
import type { Request } from "#fausth/render.js";
import type { Json } from "#fausth/values.js";
import { KimiCompactor, recoveryFrom, type CompactWith, type Recovery, type Todo } from "./compaction.js";
import { main, task as taskText } from "#lib/cli.js";
import { Tally } from "#lib/compare.js";
import { ALLOW as allow, loadHarness, promptTemplate } from "#lib/harness.js";
import { baseHost } from "#lib/host.js";
import { finish as liveFinish, post as httpPost, Retry } from "#lib/live.js";
import { readLines, summary, urlPath } from "#lib/recording.js";
import { Calls, finish, runRecorded, sameArguments } from "#lib/replay.js";
import { Report } from "#lib/verdict.js";
import { hostValuesFrom, liveHostValues, type HostValues } from "./loader.js";
import { runTool } from "./tools.js";
import { emptyResponse, KimiWire, parseStream, toFausth, type Answer, type WireConfig } from "./wire.js";

type Obj = Record<string, any>;
const HERE = dirname(fileURLToPath(import.meta.url));
const HARNESS = join(HERE, "harness.yaml");
const SUBAGENT = join(HERE, "subagent-coder.yaml");
const SUB_MARK = "\n\nYou are now running as a subagent.";
const isError = (text: string) => /^(Wall time: \d+\.\d{3} seconds\n)?<system>ERROR: Tool execution failed\./.test(text);

// ---------- recordings ----------

interface Call { seq: number; status: number; raw: string; request: Obj; answer: Answer }

function readRecording(path: string): { chat: Call[]; other: Obj[] } {
  const chat: Call[] = [];
  const other: Obj[] = [];
  let n = 0;
  for (const e of readLines(path) as Obj[]) {
    if (e.answered_by === "driver") continue; // checks/driver.mjs: a request to another host, which a proxy never sees
    if (e.method === "POST" && urlPath(e) === "/v1/chat/completions" && typeof e.req_text === "string") {
      chat.push({ seq: e.seq, status: e.status, raw: e.req_text, request: JSON.parse(e.req_text), answer: parseStream(e.resp_text ?? "", () => `missing-id-${++n}`) });
    } else other.push(e);
  }
  return { chat, other };
}

const failed = (c: Call) => c.status !== 200 || Boolean(c.answer.error);
/** A main-loop reply Kimi asks again for: an HTTP error, a broken stream, an empty reply (retry.ts). */
const retried = (c: Call) => failed(c) || (emptyResponse(c.answer) && c.answer.finishReason !== "filtered");
const isSub = (c: Call) => String(c.request.messages?.[0]?.content ?? "").includes(SUB_MARK);

/** The recorded requests of one run (main or subagents), consumed in order. */
class Replayer {
  k = 0;
  /** requests Kimi sent again before the answer the copy gets next (Fausth 0.7.3 `attempts`) */
  attempts: string[] = [];
  constructor(readonly label: string, readonly calls: Call[], readonly st: State) {}

  compare(mine: Obj, call: Call, label: string) {
    this.st.tally.compare(`${label} (seq ${call.seq})`, mine, JSON.stringify(mine), call.request, call.raw, { note: call.status !== 200 ? ` [HTTP ${call.status}]` : "" });
  }

  /** The copy's request against Kimi's next one; a failed one is sent again unchanged by Kimi's retry. */
  exchange(mine: Obj, kind = ""): Answer {
    const again = kind === "" ? retried : failed; // a compaction handles an empty summary itself
    for (;;) {
      const call = this.calls[this.k];
      if (!call) throw this.st.fail(`the copy sent ${this.label} request ${this.k + 1}${kind}, but Kimi sent only ${this.calls.length}`);
      this.compare(mine, call, `${this.label} ${this.k + 1}${kind}`);
      this.k++;
      if (!again(call)) return call.answer;
      if (this.k >= this.calls.length) {
        this.st.missing = true;
        throw this.st.end(`Kimi's run ended at a failed request (seq ${call.seq}: HTTP ${call.status}${call.answer.error ? `, ${call.answer.error}` : ""})`);
      }
      const why = `HTTP ${call.status}${call.answer.error ? `, ${call.answer.error}` : failed(call) ? "" : ", an empty reply"}`;
      this.attempts.push(`${this.label} ${this.k}${kind} (seq ${call.seq}): ${why}, sent again`);
      this.st.report.push(`  seq ${call.seq} failed (${why}); Kimi retried`);
    }
  }

  /** Kimi's next successful request of this run (it holds the results of the calls just made). */
  next(): Call | undefined {
    return this.calls.slice(this.k).find((c) => !retried(c)) ?? this.calls[this.k];
  }

  recordedResult(id: string): string | undefined {
    const msg = (this.next()?.request.messages as Obj[] | undefined)?.find((m) => m.role === "tool" && m.tool_call_id === id);
    return msg === undefined ? undefined : String(msg.content);
  }

  /** The order of a reply's calls in Kimi's next request (its tool messages follow in the same order). */
  recordedOrder(ids: string[]): string[] | undefined {
    const msgs = (this.next()?.request.messages as Obj[] | undefined) ?? [];
    const m = msgs.find((x) => x.role === "assistant" && (x.tool_calls as Obj[] | undefined)?.some((c) => ids.includes(c.id)));
    return m ? (m.tool_calls as Obj[]).map((c) => String(c.id)) : undefined;
  }
}

interface State {
  report: string[]; tally: Tally; missing: boolean; stopNote: string;
  fail(msg: string): Error; end(msg: string): Error; orders: number; dateChanges: number;
}

// ---------- the host of one run (main or a subagent) ----------

interface RunCtx {
  rep: Replayer; wire: KimiWire; values: HostValues; date: string; st: State;
  todos: Todo[];
  compactor: KimiCompactor; pending: Calls<Answer["toolCalls"][number]>;
  agent?: (input: Json) => Promise<unknown>;
}

/** The reply's calls by tool and arguments: an empty or unparseable text stands for {} (kimi_parse). */
function pendingCalls(): Calls<Answer["toolCalls"][number]> {
  return new Calls({ same: (c, args) => sameArguments(c.raw ?? "", args, { empty: {} }) });
}

function take(ctx: RunCtx, tool: string, args: Json) {
  return ctx.pending.take(tool, args);
}

/** The reminders the file's hooks add (core_context on user_prompt, `wrap: false`), ${DATE} filled with `date`: the
 * date and permission reminders a compaction states again. */
function remindersOf(h: Harness, date: string): [string, string][] {
  return (h.hooks ?? []).filter((k) => k.id === "kimi-date" || k.id === "kimi-permission")
    .map((k) => [k.id, String(k.with!.text).replace("${DATE}", date)]);
}

/** Whether a user message is a reminder the file's hooks add (any date), not the user's own. */
function reminderTest(h: Harness): (text: string) => boolean {
  const esc = (t: string) => t.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
  const texts = (h.hooks ?? []).filter((k) => k.id === "kimi-date" || k.id === "kimi-permission" || k.id === "kimi-subagent"
    || k.id === "kimi-date-change").map((k) => String(k.with!.text));
  const patterns = texts.map((t) => new RegExp(`^${esc(t).replaceAll(esc("${DATE}"), "\\d{4}-\\d{2}-\\d{2}").replaceAll(esc("{date}"), "\\d{4}-\\d{2}-\\d{2}")}$`));
  return (text) => patterns.some((p) => p.test(text));
}

function compactWith(h: Harness): CompactWith {
  return (h.hooks ?? []).find((k) => k.id === "kimi-compaction")!.with as unknown as CompactWith;
}

function makeHost(ctx: RunCtx, harness: Harness, task: string | null): Host {
  const w = compactWith(harness);
  return {
    // the values the engine fills the hooks' `with` strings with when they fire (§2.1): DATE, Kimi's date at the start
    ...baseHost(task, () => ({ ...ctx.values, DATE: ctx.date })),
    tokens: (input) => ctx.compactor.count(input as never),
    async model(request: Request) {
      const answer = ctx.rep.exchange(ctx.wire.body(request));
      ctx.wire.answers.push(answer);
      ctx.pending.reply(answer.toolCalls);
      return { ...toFausth(answer), ...(ctx.rep.attempts.length > 0 ? { attempts: ctx.rep.attempts.splice(0) } : {}) };
    },
    // Kimi's schema failures: its own (ajv) wording, as the recorded tool message has it.
    reasons(tool: string, args: Json) {
      const c = take(ctx, tool, args);
      return c ? (ctx.rep.recordedResult(c.id) ?? null) : null;
    },
    async call(id: string, input: Json) {
      const inp = input as Obj;
      if (id === "kimi_date_change") {
        // replay: Kimi stated a new date when its next request has one more such reminder than the copy sent
        const next = (ctx.rep.next()?.request.messages as Obj[] | undefined) ?? [];
        const changes = next.filter((m) => m.role === "user" && String(m.content).startsWith("<system-reminder>\nThe date has changed."));
        if (changes.length > ctx.st.dateChanges) {
          const date = /now (\d{4}-\d{2}-\d{2})\./.exec(String(changes[ctx.st.dateChanges]!.content))![1]!;
          ctx.st.dateChanges++;
          ctx.date = date;
          return { ok: true, result: { decision: "add_context", text: String(inp.with.text).replace("{date}", date), wrap: false } };
        }
        return allow;
      }
      if (id === "kimi_compact") return { ok: true, result: await ctx.compactor.handle(inp as never) };
      if (id === "kimi_parse") {
        return inp.call?.malformed !== undefined ? { ok: true, result: { decision: "modify", args: {}, shown: "model" } } : allow;
      }
      if (id === "kimi_order") {
        const calls = ((inp.reply?.tool_calls ?? []) as Obj[]).map((c) => ({ call_id: String(c.call_id), tool: String(c.tool) }));
        if (calls.length === 0) return allow;
        const rec = ctx.rep.recordedOrder(calls.map((c) => c.call_id));
        if (!rec || rec.join() === calls.map((c) => c.call_id).join() || rec.length !== calls.length
          || !rec.every((cid) => calls.some((c) => c.call_id === cid))) return allow;
        ctx.st.orders++;
        return { ok: true, result: { decision: "modify", calls: rec.map((cid) => calls.find((c) => c.call_id === cid)!) } };
      }
      if (id === "Agent" && ctx.agent) return ctx.agent(input);
      const c = take(ctx, id, input);
      if (!c) throw ctx.st.fail(`no recorded call of ${id} with these arguments`);
      const text = ctx.rep.recordedResult(c.id);
      if (text === undefined) {
        ctx.st.missing = true;
        throw ctx.st.end(`the recording has no tool result for ${c.id}: Kimi's run ended before its next request`);
      }
      if (id === "TodoList" && !isError(text) && Array.isArray(inp.todos)) ctx.todos.splice(0, ctx.todos.length, ...(inp.todos as Todo[]));
      return isError(text) ? { ok: false, error: text } : { ok: true, result: text };
    },
  };
}

function makeCtx(rep: Replayer, cfg: WireConfig, values: HostValues, date: string, st: State, h: Harness): RunCtx {
  const w = compactWith(h);
  const wire = new KimiWire(cfg);
  const ctx = { rep, wire, values, date, st, todos: [], pending: pendingCalls() } as unknown as RunCtx;
  ctx.compactor = new KimiCompactor(wire, async (body, kind) => {
    st.report.push(`  (${kind} request of a compaction)`);
    return rep.exchange(body, " (summary)");
  }, {
    decide: (used, port) => {
      const next = rep.calls[rep.k];
      const msgs = (next?.request.messages as Obj[] | undefined) ?? [];
      const kimi = next !== undefined && "max_tokens" in next.request && msgs.at(-1)?.role === "user" && msgs.at(-1)?.content === w.instruction;
      if (kimi !== port) st.report.push(`  note: the trigger port says ${port ? "compact" : "don't compact"} at ${used} tokens; Kimi ${kimi ? "compacted" : "didn't"}`);
      return kimi;
    },
    recovery: (): Recovery => {
      const msgs = (rep.next()?.request.messages as Obj[] | undefined) ?? [];
      const summary = msgs.find((m) => m.role === "user" && String(m.content).startsWith(w.summary_prefix));
      const r = summary ? recoveryFrom(String(summary.content)) : undefined;
      if (!r) throw st.fail("no recorded summary message with a recovery footer after the compaction request");
      return r;
    },
    todos: () => ctx.todos,
    reminders: () => remindersOf(h, ctx.date),
    isReminder: reminderTest(h),
  });
  return ctx;
}

// ---------- replay ----------

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const { chat, other } = readRecording(path);
  const main = chat.filter((c) => !isSub(c));
  const subs = chat.filter(isSub);
  if (main.length === 0) throw new Error("no main /chat/completions requests in the recording");
  const first = main[0]!.request;
  const values = hostValuesFrom(String(first.messages[0].content), promptTemplate(HARNESS));
  const date = /Today's date is (\d{4}-\d{2}-\d{2})\./.exec(JSON.stringify(first.messages))?.[1] ?? "";
  const cfg: WireConfig = { model: first.model, effort: first.reasoning_effort ?? null, cacheKey: first.prompt_cache_key };
  // DATE: Kimi's date at the start, which the reminders' `with` uses (filled when they fire, §2.1)
  const harness = loadHarness(HARNESS, { ...values, DATE: date } as HostValues);
  const subHarness = loadHarness(SUBAGENT, { ...values, DATE: date } as HostValues);
  const out = new Report(`recording: ${path}`, `requests: ${chat.length + other.length} (main ${main.length}, subagent ${subs.length}, other ${other.length})`,
    `host values: ${JSON.stringify({ ...values, DATE: date, SESSION: cfg.cacheKey, EFFORT: cfg.effort })}`);
  const st: State = {
    report: out.lines, tally: new Tally("Kimi", out.lines, 140), missing: false, stopNote: "", orders: 0, dateChanges: 0,
    fail(msg) { this.stopNote = msg; return new InfraFailure(msg); },
    end(msg) { this.stopNote = msg; return new HostEnd(msg); },
  };
  const mainRep = new Replayer("main", main, st);
  const subRep = new Replayer("subagent", subs, st);
  const ctx = makeCtx(mainRep, cfg, values, date, st, harness);
  const subLogs: Log[] = [];
  let launches = 0;
  // Agent (profile coder): a run of subagent-coder.yaml whose task is the prompt (§13.1); its answer is Kimi's
  // recorded tool message, checked against the subagent's last text.
  ctx.agent = async (input: Json) => {
    const inp = input as Obj;
    const c = take(ctx, "Agent", input);
    if (!c) throw st.fail("no recorded Agent call with these arguments");
    if (inp.run_in_background === true || inp.resume !== undefined || (inp.subagent_type ?? "coder") !== "coder") {
      throw st.fail("an Agent call this rebuild doesn't launch (background, resume or a type other than coder; NOTES.md gap 8)");
    }
    launches++;
    const subCtx = makeCtx(subRep, cfg, values, ctx.date, st, subHarness);
    const binding = harnessBinding(makeHost(subCtx, subHarness, null), (i) => (i as Obj).prompt, {
      harness: () => subHarness, onLog: (l) => subLogs.push(l),
      answer: (log) => {
        const last = [...log.entries].reverse().find((e) => e.type === "assistant");
        const text = ctx.rep.recordedResult(c.id);
        if (text === undefined) {
          st.missing = true;
          throw st.end(`the recording has no Agent result for ${c.id}`);
        }
        const child = String(last?.text ?? "");
        if (!text.includes(`\n\n[summary]\n${child}\n\nresume_hint:`)) st.tally.problem(`  Agent ${c.id}: the recorded result doesn't carry the subagent's last text`);
        return isError(text) ? { ok: false, error: text } : { ok: true, result: text };
      },
    });
    return binding(input);
  };
  const task = String(first.messages[1]?.content ?? "");
  const { tally } = st;
  const { log } = await runRecorded(() => run(harness, makeHost(ctx, harness, task)), tally, () => st.stopNote);
  if (mainRep.k < main.length) tally.problem(`the copy sent ${mainRep.k} main requests; Kimi sent ${main.length}`);
  if (subRep.k < subs.length) tally.problem(`the copy sent ${subRep.k} subagent requests; Kimi sent ${subs.length}`);
  for (const e of other) st.report.push(`not a model request: ${summary(e)}`);
  for (const c of ctx.compactor.compactions) st.report.push(`compaction before step ${c.at + 1}: ${c.used} tokens measured (port: ${c.port ? "compact" : "no"}), ${c.kept} user message(s) kept, summary message ${c.summary.length} chars`);
  if (st.orders > 0) st.report.push(`calls reordered as Kimi's executor wrote them: ${st.orders} repl${st.orders === 1 ? "y" : "ies"}`);
  if (launches > 0) st.report.push(`subagents launched: ${launches}`);
  return finish(out, tally, !st.missing, opt, { log, logs: subLogs.map((l, i) => [`.subagent-${i + 1}.jsonl`, l]), unsent: other.length });
}

// ---------- live (written, never run: it calls a model) ----------

async function live(opt: Record<string, string>): Promise<number> {
  const task = taskText(opt.task);
  if (!task || !opt["base-url"] || !opt.model) throw new Error("live needs --task, --base-url and --model");
  const cfg: WireConfig = { model: opt.model, effort: opt.effort ?? "high", cacheKey: `session_${crypto.randomUUID()}` };
  const values = liveHostValues(opt.cwd ?? process.cwd());
  const date = new Date().toISOString().slice(0, 10);
  const harness = loadHarness(HARNESS, { ...values, DATE: date } as HostValues);
  const key = process.env[opt["key-env"] ?? "KIMI_MODEL_API_KEY"] ?? "";
  const url = `${opt["base-url"].replace(/\/+$/, "")}/chat/completions`;
  const sentAgain: string[] = [];
  // Kimi's retries: ten tries, 0.5 s doubling to 32 s; an answer whose stream carries an error is sent again too, so
  // each post is one try and the loop is Kimi's
  const wait = new Retry({ wait: (n) => Math.min(32000, 500 * 2 ** n) }).wait;
  const post = async (body: Obj): Promise<Answer> => {
    for (let attempt = 0; ; attempt++) {
      const res = await httpPost(url, JSON.stringify(body), { "content-type": "application/json", authorization: `Bearer ${key}`, "user-agent": "kimi-code-cli/2.2.0" });
      const answer = parseStream(res.text);
      if (res.status === 200 && !answer.error) return answer;
      if (attempt >= 9) throw new InfraFailure(`HTTP ${res.status}`);
      sentAgain.push(`HTTP ${res.status}${answer.error ? `, ${answer.error}` : ""}, sent again`);
      await new Promise((r) => setTimeout(r, wait(attempt)));
    }
  };
  const wire = new KimiWire(cfg);
  const todos: Todo[] = [];
  const compactor = new KimiCompactor(wire, (body) => post(body), {
    recovery: () => ({ wirePath: opt.log ?? "(no log)", windows: [{ start: 1, end: 1 }] }),
    todos: () => todos,
    reminders: () => remindersOf(harness, date),
    isReminder: reminderTest(harness),
  });
  const host: Host = {
    ...baseHost(task, () => ({ ...values, DATE: date })),
    tokens: (input) => compactor.count(input as never),
    async model(request: Request) {
      const answer = await post(wire.body(request));
      wire.answers.push(answer);
      return { ...toFausth(answer), ...(sentAgain.length > 0 ? { attempts: sentAgain.splice(0) } : {}) };
    },
    async call(id: string, input: Json) {
      const inp = input as Obj;
      if (id === "kimi_date_change" || id === "kimi_order") return allow;
      if (id === "kimi_compact") return { ok: true, result: await compactor.handle(inp as never) };
      if (id === "kimi_parse") return inp.call?.malformed !== undefined ? { ok: true, result: { decision: "modify", args: {}, shown: "model" } } : allow;
      if (opt["no-tools"] !== undefined) return { ok: true, result: "Tools are disabled in this smoke test." };
      return runTool(id, input);
    },
  };
  return liveFinish(await run(harness, host), opt.log);
}

await main(process.argv.slice(2), { replay, live });
