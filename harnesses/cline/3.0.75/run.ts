// Bare runner for the Cline CLI 3.0.75 rebuild: harness.yaml on Fausth's TypeScript engine, Cline's Chat Completions
// wire (wire.ts: @ai-sdk/openai-compatible and core's MessageBuilder), Cline's runtime rules (rules.ts: argument
// repair and coercion, its own argument check, loop guard, mistake limit, output-limit recovery) and stub tools
// (tools.ts); recordings, comparison, verdicts, flags and harness loading from Mouseion's runner library (lib/ts).
//
//   run.ts replay <recording.jsonl> [--report FILE] [--log FILE]
//   run.ts live --task <text|@file> --base-url <url> --model <id> [--key-env NAME] [--effort high] [--cwd DIR]
//               [--log FILE] [--no-tools]
//
// replay checks a recording of the original Cline made by Mouseion's proxy (or by checks/run_cline.sh, which runs
// Cline's published binary offline in front of a scripted model): the copy gets Cline's recorded answers and the tool
// results Cline sent, and every model request the copy builds is compared with the one Cline sent (JSON-normalised,
// then byte for byte). Exit 0 when all match. Never run `live` on a machine you care about; its tools are stubs, and
// `--no-tools` answers every call with a fixed text.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { HostEnd, InfraFailure, run, type Host } from "#fausth/engine.js";
import type { Harness } from "#fausth/harness.js";
import type { Request } from "#fausth/render.js";
import type { Json } from "#fausth/values.js";
import { normalise, Tally } from "#lib/compare.js";
import { main, task as taskText } from "#lib/cli.js";
import { endText, loadHarness } from "#lib/harness.js";
import { baseHost } from "#lib/host.js";
import { finish as liveFinish, post } from "#lib/live.js";
import { readLines, summary, urlPath } from "#lib/recording.js";
import { finish, runRecorded } from "#lib/replay.js";
import { Report } from "#lib/verdict.js";
import { ClineRules, coerce, normalizeJsonLike, parseMalformed, zodError, type PreparedCall } from "./rules.js";
import { runTool } from "./tools.js";
import { ClineWire, httpFailure, parseStream, retryable, toFausth, type Answer, type WireConfig } from "./wire.js";

type Obj = Record<string, any>;
const HERE = dirname(fileURLToPath(import.meta.url));
const HARNESS = join(HERE, "harness.yaml");
const ENV_RE = /2\. Date: ([^\n]*)\n3\. IDE: Terminal Shell\n4\. Working Directory: ([^\n]*)\n/;
const RULES_MARK = "\n\n# Rules\n";
/** Cline's retries of one request: the AI SDK's maxRetries 3 inside the runtime's PROVIDER_ERROR_MAX_RETRIES 3
 * (4 x 4 attempts), the empty-response middleware's 3 attempts. */
const MAX_ATTEMPTS = 16;

const schemasOf = (h: Harness) => new Map(Object.entries(h.tools ?? {}).map(([n, t]) => [n, (t as Obj).input as Obj]));
const same = (a: unknown, b: unknown) => JSON.stringify(normalise(a)) === JSON.stringify(normalise(b));

/** A failed reply after Cline's retries: the engine sees `failure` and the reply hook ends the run. */
function finalAnswer(a: Answer): Obj {
  const out = toFausth(a);
  if (!a.failure && retryable(a)) out.failure = a.finish === null ? "Response stream ended without a finish reason" : "Model returned empty response";
  return out;
}

/** Cline's error text for a call that fails before it runs (an `{"error": …}` tool message): the inner text. */
function errorOf(text: string | undefined): string | null {
  if (text === undefined) return null;
  try {
    const v = JSON.parse(text);
    if (v && typeof v === "object" && !Array.isArray(v) && Object.keys(v).length === 1 && typeof v.error === "string" && JSON.stringify(v) === text) return v.error;
  } catch { /* not an error record */ }
  return null;
}

/** submit_and_exit's result (core/src/extensions/tools/definitions.ts). */
const submitText = (args: Obj) => `Submission recorded (${args.verified ? "verified" : "unverified"}): ${String(args.summary)}`;

// ---------- the bindings both modes share ----------

interface Bindings {
  rules: ClineRules;
  wire: ClineWire;
  /** The current reply's calls as the model sent them (for pre_check: the call id of a malformed call). */
  calls: Answer["toolCalls"];
  /** The reply's calls of declared tools, in order (cline_check takes them one by one), and the calls that run. */
  checks: PreparedCall[];
  runs: PreparedCall[];
  /** The current reply's prepared calls (the replay's submit_and_exit ending). */
  reply: PreparedCall[];
}

function bindings(h: Harness, cfg: WireConfig): Bindings {
  return { rules: new ClineRules(schemasOf(h)), wire: new ClineWire(cfg), calls: [], checks: [], runs: [], reply: [] };
}

/** cline_check (pre_check, after cline_arguments): a call Cline fails before it runs is rejected with its text. */
function checkDecision(b: Bindings, inp: Obj, text: (p: PreparedCall, args: Json) => string | null): Obj {
  const p = b.checks.shift();
  if (!p || p.tool !== (inp.call as Obj).tool || !p.failsEarly) return { decision: "allow" };
  return { decision: "reject", text: text(p, (inp.call as Obj).args as Json) ?? "(not recorded: no later request of Cline shows this result)" };
}

/** cline_arguments (pre_check). */
function argumentsDecision(b: Bindings, inp: Obj): Obj {
  const call = inp.call as Obj;
  const schema = b.rules.schemas.get(String(call.tool));
  if (!schema) return { decision: "allow" };
  if (call.malformed !== undefined) {
    const p = parseMalformed(call.tool, String(call.malformed));
    if (!p.repaired) return { decision: "modify", args: {}, shown: "modified" };
    const text = JSON.stringify(p.args);
    const c = coerce(call.tool, p.args, schema);
    if (!c.ok || same(c.args, p.args)) return { decision: "modify", args: p.args, shown: "modified", args_text: text };
    // the repaired value has more than the declared shape (Zod strips it): checked as declared, shown as repaired
    const id = b.calls.find((x) => x.name === call.tool && x.rawArgs === call.malformed)?.id;
    if (id) b.wire.argsText.set(id, text);
    return { decision: "modify", args: c.args, shown: "model" };
  }
  const c = coerce(call.tool, normalizeJsonLike(call.args, schema), schema);
  if (!c.ok || same(c.args, call.args)) return { decision: "allow" };
  return { decision: "modify", args: c.args, shown: "model" };
}

/** cline_reply (post_response). `compacted` gives the replay's stand-in for Cline's forced basic compaction (null:
 * nothing to compact, or live, where it isn't ported: NOTES.md gap 3). */
function replyDecision(b: Bindings, inp: Obj, compacted: (inp: Obj) => Obj | null): Obj {
  const reply = inp.reply as Obj;
  const w = inp.with as Obj;
  const calls = (reply.tool_calls ?? []) as Obj[];
  b.checks = [];
  b.runs = [];
  if (reply.failure) {
    // a context-window overflow the provider reports: one forced basic compaction per run, and the request again
    // (agent-runtime.ts generateAssistantMessageWithOverflowRecovery)
    if (!b.rules.overflowAttempted && /^HTTP 400\b/.test(String(reply.failure))) {
      const c = compacted({ ...inp, overflow: true });
      if (c) { b.rules.overflowAttempted = true; return c; }
    }
    return { decision: "end", text: String(reply.failure) };
  }
  if (calls.length === 0 && reply.finish === "length") {
    if (!b.rules.maxTokensAttempted) {
      b.rules.maxTokensAttempted = true;
      const c = compacted(inp);
      if (c) return c;
    }
    if (b.rules.maxTokensCount >= 3) return { decision: "end", text: "Model reached the maximum output token limit before completing the turn" };
    b.rules.maxTokensCount++;
    return { decision: "retry", text: String(w.nudge), wrap: false, keep_reply: true };
  }
  if (calls.length === 0) return { decision: "allow" };
  b.rules.maxTokensCount = 0; // a reply with calls ends a run of cut-off replies
  b.reply = calls.map((c) => b.rules.prepare(c as never));
  b.checks = b.reply.filter((p) => b.rules.schemas.has(p.tool));
  b.runs = b.reply.filter((p) => !p.failsEarly);
  return { decision: "allow" };
}

function continueDecision(inp: Obj): Obj {
  return { decision: "continue", text: String((inp.with as Obj).text), wrap: false };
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

interface State {
  report: string[]; tally: Tally; missing: boolean; stopNote: string;
  retries: number; standIns: string[];
  /** requests Cline sent again before the answer the copy gets next (Fausth 0.7.3 `attempts`) */
  attempts: string[];
  fail(msg: string): Error; end(msg: string): Error;
}

class Replayer {
  k = 0;
  constructor(readonly calls: Call[], readonly st: State) {}

  compare(mine: Obj, call: Call, label: string) {
    this.st.tally.compare(`${label} (seq ${call.seq})`, mine, JSON.stringify(mine), call.request, call.raw, { note: call.status !== 200 ? ` [HTTP ${call.status}]` : "" });
  }

  /** The copy's request against Cline's next one; a failed answer Cline retried with the same body consumes the
   * repeats (each compared too). */
  exchange(mine: Obj): Answer {
    for (let attempt = 1; ; attempt++) {
      const call = this.calls[this.k];
      if (!call) throw this.st.fail(`the copy sent request ${this.k + 1}, but Cline sent only ${this.calls.length}`);
      this.compare(mine, call, `main ${this.k + 1}`);
      this.k++;
      if (call.broken) {
        this.st.missing = true;
        throw this.st.end(`Cline's run ended during request seq ${call.seq} (no complete answer recorded)`);
      }
      const nextCall = this.calls[this.k];
      if (!retryable(call.answer) || attempt >= MAX_ATTEMPTS || !nextCall || nextCall.raw !== call.raw) return call.answer;
      this.st.retries++;
      const why = call.answer.failure ?? (call.answer.finish === null ? "no finish reason" : "empty reply");
      this.st.attempts.push(`main ${this.k} (seq ${call.seq}): ${why}, sent again`);
      this.st.report.push(`  seq ${call.seq}: ${why}; Cline sent it again`);
    }
  }

  next(): Call | undefined {
    return this.calls[this.k];
  }

  recordedResult(id: string): string | undefined {
    const msg = (this.next()?.request.messages as Obj[] | undefined)?.find((m) => m.role === "tool" && m.tool_call_id === id);
    return msg === undefined ? undefined : String(msg.content);
  }
}

/** The host values in a recorded system prompt. */
function valuesOf(system: string): Record<string, string> {
  const m = ENV_RE.exec(system);
  if (!m) throw new Error("the recorded system prompt has no <env> block");
  const i = system.indexOf(RULES_MARK);
  return { CWD: m[2]!, CLINE_DATE: m[1]!, CLINE_RULES: i < 0 ? "" : system.slice(i + 2) };
}

// ---------- replay ----------

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const { chat, other } = readRecording(path);
  if (chat.length === 0) throw new Error("no /chat/completions requests in the recording");
  const first = chat[0]!.request;
  const msgs1 = first.messages as Obj[];
  const values = valuesOf(String(msgs1[0]?.content ?? ""));
  const harness = loadHarness(HARNESS, values);
  const task = String(msgs1[1]?.content ?? "");
  const cfg: WireConfig = { model: String(first.model), effort: first.reasoning_effort ?? null };
  const out = new Report(`recording: ${path}`, `requests: ${chat.length + other.length} (main ${chat.length}, other ${other.length})`,
    `host values: ${JSON.stringify({ MODEL: cfg.model, EFFORT: cfg.effort, CWD: values.CWD, CLINE_DATE: values.CLINE_DATE, CLINE_RULES: values.CLINE_RULES ? "yes" : "none" })}`);
  const st: State = {
    report: out.lines, tally: new Tally("Cline", out.lines, 140), missing: false, stopNote: "", retries: 0, standIns: [], attempts: [],
    fail(msg) { this.stopNote = msg; return new InfraFailure(msg); },
    end(msg) { this.stopNote = msg; return new HostEnd(msg); },
  };
  const rep = new Replayer(chat, st);
  const b = bindings(harness, cfg);

  /** Cline's forced basic compaction (the first text-only reply cut at the output limit), taken from the recording:
   * the next recorded request's messages, kept ones by index, rebuilt user messages as new ones (NOTES.md gap 3).
   * The same after a context-window overflow the provider reported (`inp.overflow`). */
  const compacted = (inp: Obj): Obj | null => {
    const next = rep.next();
    if (!next) return null;
    const context = inp.context as Request["messages"];
    const reply = inp.reply as Obj;
    if (inp.overflow && next.raw === rep.calls[rep.k - 1]?.raw) return null; // not compacted: the same request
    const nudged = b.wire.body({ system: "", tools: [], messages: [...context, { role: "assistant", text: String(reply.text ?? ""), tool_calls: [], ...(reply.reasoning ? { reasoning: reply.reasoning } : {}) }, { role: "user", text: String((inp.with as Obj).nudge) }] }).messages.slice(1);
    const recorded = (next.request.messages as Obj[]).slice(1);
    if (!inp.overflow && same(nudged, recorded)) return null; // basic compaction had nothing to remove: Cline nudges
    const mine = b.wire.body({ system: "", tools: [], messages: context }).messages.slice(1) as Obj[];
    const used = new Set<number>();
    const messages: Obj[] = [];
    for (const rm of recorded) {
      const i = mine.findIndex((m, j) => !used.has(j) && same(m, rm));
      if (i >= 0) { used.add(i); messages.push({ keep: i }); continue; }
      if (rm.role === "user") {
        const parts = Array.isArray(rm.content) ? (rm.content as Obj[]).map((p) => String(p.text)) : null;
        const text = parts ? parts.join("\n\n") : String(rm.content);
        if (parts) b.wire.parts.set(text, parts);
        messages.push({ role: "user", text });
      } else if (rm.role === "assistant" && !rm.tool_calls) messages.push({ role: "assistant", text: String(rm.content ?? "") });
      else throw st.fail(`basic compaction kept a ${rm.role} message the copy can't place`);
    }
    st.standIns.push(`basic compaction before seq ${next.seq}: ${messages.filter((m) => "keep" in m).length} message(s) kept, ${messages.filter((m) => !("keep" in m)).length} rebuilt (taken from the recording)`);
    return { decision: "retry", replace_context: { messages } };
  };

  const host: Host = {
    ...baseHost(task, {}),
    async model(request: Request) {
      const answer = rep.exchange(b.wire.body(request));
      b.wire.answers.push(answer);
      b.calls = answer.toolCalls;
      return { ...finalAnswer(answer), ...(st.attempts.length > 0 ? { attempts: st.attempts.splice(0) } : {}) };
    },
    async call(id: string, input: Json) {
      const inp = input as Obj;
      if (id === "cline_arguments") return { ok: true, result: argumentsDecision(b, inp) };
      // Cline's text for a call it fails before it runs, as recorded
      if (id === "cline_check") return { ok: true, result: checkDecision(b, inp, (p) => errorOf(rep.recordedResult(p.id))) };
      if (id === "cline_reply") return { ok: true, result: replyDecision(b, inp, compacted) };
      if (id === "cline_continue") return { ok: true, result: continueDecision(inp) };
      const i = b.runs.findIndex((p) => p.tool === id);
      if (i < 0) throw st.fail(`no call of ${id} expected to run`);
      const [p] = b.runs.splice(i, 1);
      let text = rep.recordedResult(p!.id);
      if (text === undefined && !rep.next() && b.reply.some((c) => c.tool === "submit_and_exit" && !c.failsEarly)) {
        // the reply that submits: no request follows, so no result was recorded; submit_and_exit's own text
        // (core definitions.ts), and for the reply's other calls a placeholder the model never reads
        text = id === "submit_and_exit" ? submitText(inp) : "(not recorded: the run ended at submit_and_exit)";
      }
      if (text === undefined) {
        st.missing = true;
        throw st.end(`the recording has no tool result for ${p!.id}: Cline's run ended before its next request`);
      }
      const err = errorOf(text);
      return err !== null ? { ok: false, error: err } : { ok: true, result: text };
    },
  };

  const { tally } = st;
  const { log } = await runRecorded(() => run(harness, host), tally, () => st.stopNote,
    { harnessEnd: (l) => `the copy ends as Cline did (harness_end): ${endText(l)}` });
  if (rep.k < chat.length) tally.problem(`the copy sent ${rep.k} requests; Cline sent ${chat.length}`);
  for (const e of other) st.report.push(`not a model request: ${summary(e)}`);
  if (st.retries > 0) st.report.push(`requests Cline sent again after a failed answer: ${st.retries}`);
  out.add(...st.standIns.map((s) => `stand-in: ${s}`));
  return finish(out, tally, !st.missing, opt, { log, unsent: other.length });
}

// ---------- live (written, never run: it calls a model) ----------

/** Cline's rules section for a task directory: the workspace AGENTS.md only (.clinerules, global rules and skills
 * aren't ported: NOTES.md gap 4). */
function rulesFor(cwd: string): string {
  try {
    const text = readFileSync(join(cwd, "AGENTS.md"), "utf8").trim();
    return text ? `# Rules\n## Workspace AGENTS.md\n${text}` : "";
  } catch { return ""; }
}

async function live(opt: Record<string, string>): Promise<number> {
  const task = taskText(opt.task);
  if (!task || !opt["base-url"] || !opt.model) throw new Error("live needs --task, --base-url and --model");
  const cwd = opt.cwd ?? process.cwd();
  const harness = loadHarness(HARNESS, { CWD: cwd, CLINE_DATE: new Date().toLocaleDateString("en-US"), CLINE_RULES: rulesFor(cwd) });
  const cfg: WireConfig = { model: opt.model, effort: opt.effort ?? "high" };
  const key = process.env[opt["key-env"] ?? "MOUSEION_PROXY_KEY"] ?? "";
  const url = `${opt["base-url"].replace(/\/+$/, "")}/chat/completions`;
  const b = bindings(harness, cfg);
  const send = async (body: Obj): Promise<Answer> => {
    // one try: Cline's retries read the parsed answer (`retryable`: broken streams, empty replies), below
    const res = await post(url, JSON.stringify(body), { "content-type": "application/json", authorization: `Bearer ${key}`, "user-agent": "ai-sdk-openai-compatible/3.0.67 ai-sdk-provider-utils/5.0.58 bun/1.4.2" });
    return res.status === 200 ? parseStream(res.text) : httpFailure(res.status, res.text);
  };
  const host: Host = {
    ...baseHost(task, {}),
    async model(request: Request) {
      const body = b.wire.body(request);
      let a = await send(body);
      for (let attempt = 1; retryable(a) && attempt < 4; attempt++) {
        await new Promise((r) => setTimeout(r, 1000 * 2 ** (attempt - 1)));
        a = await send(body);
      }
      b.wire.answers.push(a);
      b.calls = a.toolCalls;
      return finalAnswer(a);
    },
    async call(id: string, input: Json) {
      const inp = input as Obj;
      if (id === "cline_arguments") return { ok: true, result: argumentsDecision(b, inp) };
      if (id === "cline_check") {
        return { ok: true, result: checkDecision(b, inp, (p, args) => {
          const raw = b.calls.find((c) => c.id === p.id)?.rawArgs ?? "";
          const parsed = (() => { try { JSON.parse(raw); return true; } catch { return false; } })();
          return (!parsed && parseMalformed(p.tool, raw).error) || zodError(p.tool, args);
        }) };
      }
      if (id === "cline_reply") return { ok: true, result: replyDecision(b, inp, () => null) };
      if (id === "cline_continue") return { ok: true, result: continueDecision(inp) };
      if (opt["no-tools"] !== undefined) return { ok: true, result: "Tools are disabled in this smoke test." };
      return runTool(id, input);
    },
  };
  return liveFinish(await run(harness, host), opt.log);
}

await main(process.argv.slice(2), { replay, live });
