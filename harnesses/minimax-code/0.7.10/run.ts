// Bare runner for the MiniMax Code (mcode) 0.7.10 rebuild: harness.yaml on Fausth's TypeScript engine, mcode's Chat
// Completions wire (wire.ts: pi-ai's request path with mcode's message kinds and probe), stub tools and step rules
// (tools.ts); recordings, comparison, verdicts, flags and harness loading from Mouseion's runner library (lib/ts).
//
//   run.ts replay <recording.jsonl> [--compaction-trigger-at N] [--report FILE] [--log FILE]
//   run.ts live --task <text|@file> --base-url <url> --model <id> [--key-env NAME] [--effort high] [--cwd DIR]
//               [--data-dir DIR] [--mcode-tools on|off] [--compaction-trigger-at N] [--log FILE] [--no-tools]
//
// --compaction-trigger-at N is mcode's `contextManagement.compactionTriggerAt`: the compaction hook's `when` is set at
// load to past min(N, mcode's automatic trigger) (count.ts); the count is the copy's own port of mcode's (count.ts).
//
// replay checks a recording of the original mcode made by Mouseion's proxy (or by checks/run_mcode.sh, which runs
// mcode's own code offline in front of a scripted model): the copy gets mcode's recorded answers and the tool results
// mcode sent, and every request the copy builds (the token-count probe, main steps, checkpoint requests) is compared
// with the one mcode sent (JSON-normalised, then byte for byte). Exit 0 when all match. Never run `live` with tools on
// a machine you care about; the tools are stubs anyway, and `--no-tools` answers every call with a fixed text.
import { readFileSync } from "node:fs";
import { randomBytes } from "node:crypto";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { HostEnd, InfraFailure, run, type Host } from "#fausth/engine.js";
import { fillText, type Harness } from "#fausth/harness.js";
import type { Request } from "#fausth/render.js";
type Msg = Request["messages"][number];
import type { Json } from "#fausth/values.js";
import { main, task as taskText } from "#lib/cli.js";
import { normalise, Tally } from "#lib/compare.js";
import { ALLOW as allow, hookWith, loadHarness, whenWithBound } from "#lib/harness.js";
import { baseHost } from "#lib/host.js";
import { finish as liveFinish, post as httpPost } from "#lib/live.js";
import { readLines, summary, urlPath } from "#lib/recording.js";
import { Calls, finish, runRecorded } from "#lib/replay.js";
import { Report } from "#lib/verdict.js";
import { Anchors, laterCandidates } from "./count.js";
import { guardStep, guardText, NO_TODOS, reasonsFor, runTool, todoReminderOf, todoSections, todoState, type TodoState, type ViewCall } from "./tools.js";
import { httpFailure, McodeWire, parseStream, probeBody, toFausth, type Answer, type MessageRules, type WireConfig } from "./wire.js";

type Obj = Record<string, any>;
const HERE = dirname(fileURLToPath(import.meta.url));
const HARNESS = join(HERE, "harness.yaml");
const CHECKPOINT_HEAD = "CRITICAL: Respond with TEXT ONLY.";
const NOTICE_HEAD = "<background-task-finished>";
const EXPLORE_HEAD = "Evidence-first and precise.";
const MAX_TOKENS = 16_384;
/** The compaction hook's `when` for --compaction-trigger-at N (absent: the file's, mcode's automatic trigger): mcode
 * compacts when its count is greater than the smaller of the two, so N + 1 joins the file's list (Fausth 0.7.5). */
function compactWhen(opt: Record<string, string>): Record<string, unknown> | undefined {
  const n = opt["compaction-trigger-at"];
  if (n === undefined) return undefined;
  if (!/^[1-9]\d*$/.test(n)) throw new Error("--compaction-trigger-at takes a positive whole number");
  return { "mcode-compact": whenWithBound(HARNESS, "mcode-compact", Number(n) + 1) };
}

/** The summary: the checkpoint's text between the file's head and tail, with the todo sections mcode adds to its
 * appendix (`OLc`) before the appendix closes. */
function summaryText(w: Obj, text: string, todos: TodoState): string {
  const tail = String(w.summary_tail);
  const close = "\n</mavis-context-appendix>";
  const at = tail.lastIndexOf(close);
  return `${w.summary_head}${text}${at < 0 ? tail : tail.slice(0, at) + todoSections(todos) + tail.slice(at)}`;
}

/** The todo state after the history in `inp.context` (`todoState` in tools.ts); `query` is the task as typed. */
function todosAfter(inp: Obj, prev: TodoState, query: string): TodoState {
  const failed = new Set(((inp.view ?? []) as Obj[]).filter((v) => v.ok === false && v.call_id).map((v) => String(v.call_id)));
  return todoState(inp.context as Obj[], prev, (m) => query.length > 0 && String(m.text ?? "").endsWith(query), (id) => failed.has(id));
}

/** mcode's output-limit recovery (`Gsn`): a reply cut off at the output limit with no text is dropped and asked again
 * with a reminder as a message of its own, until `cut_tries` reminders stand in a row at the end of the conversation
 * (then the run ends); null for any other reply. */
function cutDecision(inp: Obj): Obj | null {
  const reply = inp.reply as Obj;
  if (reply.finish !== "length" || String(reply.text ?? "").trim().length > 0) return null;
  const w = inp.with as Obj;
  const reminders = new Set([String(w.cut_reasoning), String(w.cut_tool_call)]);
  const ctx = inp.context as Obj[];
  let n = 0;
  for (let i = ctx.length - 1; i >= 0 && ctx[i]!.role === "user" && reminders.has(String(ctx[i]!.text)); i--) n++;
  if (n >= Number(w.cut_tries)) return { decision: "end", text: "output_limit_exhausted" };
  const call = ((reply.tool_calls ?? []) as Obj[]).length > 0;
  return { decision: "retry", text: String(call ? w.cut_tool_call : w.cut_reasoning), wrap: false };
}

/** mcode's reading of a checkpoint reply (`NSn`, `Kqc`): "exhausted" when it stopped at the length limit before any
 * text (the next candidate is tried), "invalid" when it isn't a summary (no compaction this turn), else the summary. */
function checkpointReply(a: Answer): { kind: "exhausted" | "invalid"; why: string } | { kind: "summary"; text: string } {
  if (a.stopReason === "length" && a.text.trim() === "") return { kind: "exhausted", why: "length limit before any text" };
  if ((a.stopReason !== "stop" && a.stopReason !== "length") || a.toolCalls.length > 0) return { kind: "invalid", why: "a non-terminal or tool-calling reply" };
  if (a.text.trim() === "") return { kind: "invalid", why: "an empty reply" };
  return { kind: "summary", text: a.text.trim() };
}
/** Host values a load needs before the recording or the machine gives the real ones (spec 0.7.2 §2.1). */
const PLACEHOLDERS = ["CWD", "MODEL", "GIT_REPO", "SHELL_VERSION", "OS_RELEASE", "OS_VERSION", "DATA_DIR", "MCODE_TOOLS",
  "SESSION_ID", "DATE_TIME", "SESSION_DIR", "QUERY", "QUERY_TIME_MS"];
/** mcode-tools ready (its integration started: the skill in the prompt, the long reminder in the agent context) or not
 * (the file's `${else}` and `${if !MCODE_TOOLS}` blocks). */
const mcodeTools = (ready: boolean) => ({ MCODE_TOOLS: ready ? "true" : "" });

const textOf = (content: unknown) => (typeof content === "string" ? content : Array.isArray(content) ? content.map((p: Obj) => String(p.text ?? "")).join("") : "");
/** A hook's `with` string filled as the engine fills it when the hook fires (spec 0.7.2 §2.1). */
const fillValues = (t: string, v: Record<string, string>) => fillText(t, (n) => { if (!(n in v)) throw new Error(`no value for \${${n}}`); return v[n]!; });

/** The wire's message rules from the harness file: the guard's texts are strings. */
function rulesOf(h: Harness): MessageRules {
  const guard = Object.values(hookWith(h, "mcode-steps-1").guard as Record<string, string>);
  const heads = guard.map((g) => g.slice(0, g.search(/\{n\}|\{count\}/)));
  return {
    isString: (t) => heads.some((p) => t.startsWith(p)) && (t.startsWith("[runaway guard]") || /^<system-reminder>\n(Three|\d+) consecutive reads/.test(t)),
  };
}

/** A compaction's messages: the summary, then the deferred-tool catalog (moved out of the front the first time:
 * `{context: catalog}`, Fausth 0.7.3; kept where it stands after that), then the session-id reminder (NOTES.md gap 6). */
function compacted(ctx: Obj[], summary: string, reminder: string): Obj[] {
  const at = ctx.findIndex((m) => m.role === "user" && Array.isArray(m.parts));
  const catalog = at === 0 ? { context: "catalog" } : { keep: at };
  return [{ role: "user", text: summary }, catalog, { role: "user", text: reminder }];
}

/** The view's finished calls (spec §5.3), for the step rules. */
const viewCalls = (view: Obj[]): ViewCall[] => view.filter((v) => typeof v.tool === "string") as ViewCall[];

// ---------- recordings ----------

interface Call { seq: number; status: number; raw: string; request: Obj; answer: Answer; broken: boolean; kind: string }

function readRecording(path: string): { chat: Call[]; probes: Obj[]; other: Obj[] } {
  const chat: Call[] = [];
  const probes: Obj[] = [];
  const other: Obj[] = [];
  for (const e of readLines(path) as Obj[]) {
    if (e.method === "POST" && urlPath(e) === "/v1/chat/completions" && typeof e.req_text === "string") {
      const broken = Boolean(e.client_disconnected || e.error || e.proxy_shutdown);
      const answer = e.status === 200 ? parseStream(e.resp_text ?? "") : httpFailure(e.status ?? 0, e.resp_text ?? "");
      const request = JSON.parse(e.req_text) as Obj;
      const msgs = (request.messages ?? []) as Obj[];
      const last = msgs.at(-1);
      const kind = textOf(msgs[0]?.content).startsWith(EXPLORE_HEAD) ? "explore"
        : last?.role === "user" && textOf(last.content).startsWith(CHECKPOINT_HEAD) ? "checkpoint" : "main";
      chat.push({ seq: e.seq, status: e.status, raw: e.req_text, request, answer, broken, kind });
    } else if (e.method === "POST" && urlPath(e) === "/v1/responses/input_tokens") probes.push(e);
    else other.push(e);
  }
  chat.sort((a, b) => a.seq - b.seq);
  return { chat, probes, other };
}

interface State {
  report: string[]; tally: Tally; missing: boolean; stopNote: string;
  /** requests mcode sent again before the answer the copy gets next (Fausth 0.7.3 `attempts`) */
  attempts: string[];
  fail(msg: string): Error; end(msg: string): Error;
}

/** mcode's main and checkpoint requests, consumed in recorded order. */
class Replayer {
  k = 0;
  constructor(readonly calls: Call[], readonly st: State) {}

  compare(mine: Obj, raw: string | null, call: Call, label: string) {
    this.st.tally.compare(`${label} (seq ${call.seq})`, mine, raw ?? JSON.stringify(mine), call.request, call.raw, { note: call.status !== 200 ? ` [HTTP ${call.status}]` : "" });
  }

  /** mcode's next main or checkpoint request. */
  next(): Call | undefined {
    return this.calls[this.k];
  }

  /** The copy's request of `kind` against mcode's next one. A failure before any output that mcode sent again
   * unchanged (the next recorded request has the same bytes) is its BYOK retry policy: compared again. */
  exchange(mine: Obj, kind: string): Answer {
    for (;;) {
      const call = this.calls[this.k];
      if (!call) throw this.st.fail(`the copy sent ${kind} request ${this.k + 1}, but mcode sent only ${this.calls.length}`);
      if (call.kind !== kind) throw this.st.fail(`the copy sent a ${kind} request where mcode sent a ${call.kind} request (seq ${call.seq})`);
      this.compare(mine, null, call, `${kind} ${this.k + 1}`);
      this.k++;
      if (call.broken && this.calls[this.k]?.raw === call.raw) {
        // no answer before mcode gave up on the request (a failure before any output), and mcode sent it again
        // unchanged: its BYOK retry policy, as for an HTTP failure
        this.st.attempts.push(`${kind} (seq ${call.seq}): no answer, sent again`);
        this.st.report.push(`  seq ${call.seq} got no answer before mcode dropped it; mcode sent it again`);
        continue;
      }
      if (call.broken) {
        this.st.missing = true;
        throw this.st.end(`mcode's run ended during request seq ${call.seq} (no complete answer recorded)`);
      }
      const f = call.answer.failure;
      if (!f || f.kind !== "retry") return call.answer;
      const again = this.calls[this.k];
      if (!again || again.raw !== call.raw) return call.answer;
      this.st.attempts.push(`${kind} (seq ${call.seq}): ${f.message.slice(0, 80)}, sent again`);
      this.st.report.push(`  seq ${call.seq} failed before any output (${f.message.slice(0, 80)}); mcode sent it again`);
    }
  }

  recordedResult(id: string): string | undefined {
    const msg = (this.next()?.request.messages as Obj[] | undefined)?.find((m) => m.role === "tool" && m.tool_call_id === id);
    return msg === undefined ? undefined : textOf(msg.content);
  }
}

/** The host values a recording shows: the developer prompt's environment lines and whether it lists the
 * mcode-tools-master skill (mcode-tools ready), the agent context's session id and minute stamp, the task, and (after a
 * compaction) the summary's session folder and timestamp. */
function recordedValues(h: Harness, chat: Call[]): { values: Record<string, string>; task: string; problems: string[] } {
  const problems: string[] = [];
  const first = chat.find((c) => c.kind === "main")!.request;
  const sys = String(first.messages[0].content);
  const line = (re: RegExp) => re.exec(sys)?.slice(1) ?? (problems.push(`no ${re.source} in the developer prompt`), [""]);
  const [cwd] = line(/^- Primary working directory: (.*)$/m);
  const [git] = line(/^- Is a git repository: (.*)$/m);
  const [shell] = line(/^- Shell: (.*)$/m);
  const [osRelease, osVersion] = line(/^- OS Version: (.*) \((linux [^)]*)\)$/m);
  const [dataDir] = line(/^- activeDataDir: (.*)$/m);
  const ctx = textOf(first.messages[2]?.content);
  const sid = /^ {2}sessionId: (.*)$/m.exec(ctx)?.[1] ?? "";
  const date = /^ {2}date: (.*)$/m.exec(ctx)?.[1] ?? "";
  const values: Record<string, string> = {
    CWD: cwd!, MODEL: String(first.model), GIT_REPO: git!, SHELL_VERSION: shell!, OS_RELEASE: osRelease!, OS_VERSION: osVersion ?? "",
    DATA_DIR: dataDir!, ...mcodeTools(/^- mcode-tools-master: /m.test(sys)), SESSION_ID: sid, DATE_TIME: date, SESSION_DIR: "",
    QUERY: "", QUERY_TIME_MS: "",
  };
  const head = fillValues(String(hookWith(h, "mcode-context").text), values);
  if (!ctx.startsWith(head)) problems.push("the recorded agent context doesn't fit the file's template");
  const task = ctx.startsWith(head) ? ctx.slice(head.length) : ctx;
  values.QUERY = task;
  const summaryHead = String(hookWith(h, "mcode-compact").summary_head);
  for (const c of chat) {
    const s = textOf((c.request.messages as Obj[])[1]?.content);
    if (c.kind !== "main" || !s.startsWith(summaryHead)) continue;
    values.SESSION_DIR = /: (\S+)\/snapshots\n/.exec(s)?.[1] ?? "";
    values.QUERY_TIME_MS = /^- Timestamp ms: (\d+)$/m.exec(s)?.[1] ?? "";
    break;
  }
  return { values, task, problems };
}

// ---------- replay ----------

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const probeH = loadHarness(HARNESS, Object.fromEntries(PLACEHOLDERS.map((n) => [n, "-"])));
  const { chat, probes, other } = readRecording(path);
  const steps = chat.filter((c) => c.kind !== "explore");
  const explore = chat.filter((c) => c.kind === "explore");
  if (!steps.some((c) => c.kind === "main")) throw new Error("no main /chat/completions requests in the recording");
  const { values, task, problems } = recordedValues(probeH, steps);
  const harness = loadHarness(HARNESS, values, compactWhen(opt));
  const rules = rulesOf(harness);
  const first = steps[0]!.request;
  const cfg: WireConfig = { model: values.MODEL!, effort: first.reasoning_effort ?? null, maxTokens: MAX_TOKENS };
  const out = new Report(`recording: ${path}`,
    `requests: ${chat.length + probes.length + other.length} (main ${steps.filter((c) => c.kind === "main").length}, checkpoint ${steps.filter((c) => c.kind === "checkpoint").length}, probe ${probes.length}, explore ${explore.length}, other ${other.length})`,
    `host values: ${JSON.stringify({ ...values, QUERY: values.QUERY!.length > 60 ? `${values.QUERY!.slice(0, 57)}...` : values.QUERY })}`);
  const st: State = {
    report: out.lines, tally: new Tally("mcode", out.lines, 140), missing: false, stopNote: "", attempts: [],
    fail(msg) { this.stopNote = msg; return new InfraFailure(msg); },
    end(msg) { this.stopNote = msg; return new HostEnd(msg); },
  };
  const { tally } = st;
  for (const p of problems) tally.problem(`  ${p}`);
  const rep = new Replayer(steps, st);
  const wire = new McodeWire(cfg, rules);
  const notes: string[] = [];

  // the token-count probe: once per process, the developer prompt and "." (its answer changes nothing)
  const probe = JSON.stringify(probeBody(values.MODEL!, String(harness.prompt)));
  if (probes.length === 0) tally.problem("probe: mcode's token-count probe is missing from the recording");
  for (const [i, p] of probes.entries()) {
    if (i > 0) { tally.compared++; tally.problem(`probe (seq ${p.seq}): a second probe (mcode sends one per process)`); continue; }
    tally.compare(`probe (seq ${p.seq})`, JSON.parse(probe), probe, JSON.parse(String(p.req_text ?? "null")), String(p.req_text ?? ""), { note: ` [HTTP ${p.status}]`, strict: true });
  }

  const pending = new Calls<Answer["toolCalls"][number]>({ same: (c, args) => JSON.stringify(normalise(c.args)) === JSON.stringify(normalise(args)) });
  const takeCall = (tool: string, args: Json) => pending.take(tool, args);
  let compactions = 0;
  let todos = NO_TODOS;
  const anchors = new Anchors();
  const host: Host = {
    ...baseHost(task, values),
    // the compaction hook's count (its `when`): the copy's port of mcode's measurer (count.ts)
    tokens: (input) => {
      const inp = input as Obj;
      return { tokens: anchors.count(wire.body({ system: inp.system, tools: inp.tools, messages: inp.context })) };
    },
    async model(request: Request) {
      const body = wire.body(request);
      const answer = rep.exchange(body, "main");
      if (!answer.failure) wire.answers.push(answer);
      if (!answer.failure && answer.stopReason !== "error") anchors.record(body, answer.usage?.prompt_tokens);
      pending.reply(answer.toolCalls);
      return { ...toFausth(answer), ...(st.attempts.length > 0 ? { attempts: st.attempts.splice(0) } : {}) };
    },
    // mcode's validator's words, as the recorded tool message has them
    reasons(tool: string, args: Json) {
      const c = takeCall(tool, args); // an invalid call never runs: it leaves the pending list here
      const text = c ? rep.recordedResult(c.id) : undefined;
      const m = text === undefined ? null : /^Validation failed for tool "[^"]*":\n([\s\S]*?)\n\nReceived arguments:\n/.exec(text);
      return m ? m[1]! : null;
    },
    async call(id: string, input: Json) {
      const inp = input as Obj;
      if (id === "mcode_context") return { ok: true, result: { decision: "replace", text: `${inp.with.text}${inp.message}` } };
      if (id === "mcode_steps") return { ok: true, result: stepsDecision(inp) };
      if (id === "mcode_notices") return { ok: true, result: noticeDecision(inp) };
      if (id === "mcode_compact") return { ok: true, result: compactDecision(inp) };
      if (id === "mcode_reply") return { ok: true, result: replyDecision(inp) };
      const c = takeCall(id, input);
      if (!c) throw st.fail(`no recorded call of ${id} with these arguments`);
      const text = rep.recordedResult(c.id);
      if (text === undefined) {
        st.missing = true;
        throw st.end(`the recording has no tool result for ${c.id}: mcode's run ended before its next request`);
      }
      return { ok: true, result: text };
    },
  };

  /** mcode_reply: a failure that wasn't retried ends mcode's run; so do arguments that aren't a JSON object. */
  function replyDecision(inp: Obj): Obj {
    const reply = inp.reply as Obj;
    if (typeof reply.failure === "string") {
      st.stopNote = `mcode's run ends at a failed reply (${reply.failure.slice(0, 100)})`;
      return { decision: "end", text: reply.failure };
    }
    const cut = cutDecision(inp);
    if (cut) {
      notes.push(`a reply cut off at the output limit before any text: ${cut.decision === "retry" ? "asked again with mcode's reminder" : "the run ends"}`);
      if (cut.decision === "end") st.stopNote = "mcode's output-limit recovery gave up";
      return cut;
    }
    const bad = ((reply.tool_calls ?? []) as Obj[]).find((c) => c.args === null || typeof c.args !== "object" || Array.isArray(c.args));
    if (bad) {
      st.stopNote = `mcode's run ends: the arguments of ${bad.call_id} aren't a JSON object`;
      return { decision: "end", text: "Conversation history could not be safely updated." };
    }
    return { decision: "allow" };
  }

  /** mcode_notices: a background-task-finished notice mcode added before its next request, from the recording. */
  function noticeDecision(inp: Obj): Obj {
    const next = rep.next();
    const m = next ? (next.request.messages as Obj[])[wire.messages({ system: "", tools: [], messages: inp.context }).length] : undefined;
    const text = m?.role === "user" ? textOf(m.content) : "";
    return text.startsWith(NOTICE_HEAD) ? { decision: "add_context", text, wrap: false } : { decision: "allow" };
  }

  /** mcode_steps: the k-th user message mcode added before its next request (taken from the recording); the guard's
   * and the todo cadence's are checked against the ported rules. */
  function stepsDecision(inp: Obj): Obj {
    const next = rep.next();
    if (!next) return { decision: "allow" };
    const mine = wire.messages({ system: "", tools: [], messages: inp.context }).length;
    const theirs = next.request.messages as Obj[];
    const k = Number(inp.with.k);
    if (k === 1) {
      const added: string[] = [];
      for (let i = mine; i < theirs.length && theirs[i]!.role === "user"; i++) added.push(textOf(theirs[i]!.content));
      const step = Number(inp.step);
      const view = viewCalls(inp.view as Obj[]);
      const g = guardStep(view, step);
      const guard = g === step ? guardText(String((inp.with.guard as Obj).exact_action_repeat)) : null;
      const todo = todoReminderOf(todosAfter(inp, todos, task), String(inp.with.todo));
      for (const [name, text, prefix] of [["runaway guard", guard, "[runaway guard] The immediately repeated"], ["todo reminder", todo, "<system-reminder>\n<todo-reminder>"]] as const) {
        const got = added.find((t) => t.startsWith(prefix));
        if ((got ?? null) !== text) {
          tally.problem(`  step ${step}: ${name}: mcode ${got === undefined ? "sent none" : "sent one"}, the ported rule gives ${text === null ? "none" : got === undefined ? "one" : "another text"}`);
        } else if (text !== null) notes.push(`step ${step}: ${name}, as the ported rule gives it`);
      }
    }
    const m = theirs[mine];
    if (!m || m.role !== "user") return { decision: "allow" };
    const text = textOf(m.content);
    if (next.kind === "checkpoint" && mine === theirs.length - 1) return { decision: "allow" };
    return { decision: "add_context", text, wrap: false };
  }

  /** mcode_compact, once the hook's `when` held: mcode's next request is the checkpoint request; send it (this request
   * plus the instruction), then replace the conversation with the summary and the session-id reminder. A reply cut off
   * before any text is asked again with every tool result replaced by a placeholder (mcode's `hall` candidate); a reply
   * that isn't a summary leaves the conversation as it is for this request (mcode's compaction fails, the turn goes on). */
  function compactDecision(inp: Obj): Obj {
    const next = rep.next();
    if (!next || next.kind !== "checkpoint") throw st.fail("the copy compacts here; mcode didn't");
    const w = inp.with as Obj;
    const ask = (messages: Msg[]) => rep.exchange(wire.body({ system: inp.system, tools: inp.tools, messages }, [String(w.instruction)]), "checkpoint");
    let a = ask(inp.context as Msg[]);
    let r = a.failure ? null : checkpointReply(a);
    for (const c of laterCandidates(inp.context as Msg[], { role: "user", text: task } as Msg)) {
      if (r?.kind !== "exhausted") break;
      notes.push(`checkpoint: ${r.why}; asked again with mcode's ${c.name} candidate`);
      a = ask(c.messages);
      r = a.failure ? null : checkpointReply(a);
    }
    if (r?.kind === "exhausted") {
      notes.push("checkpoint: every candidate ran out of output, no compaction (the request goes on as it was)");
      return { decision: "allow" };
    }
    if (a.failure) {
      st.stopNote = `the checkpoint request failed (${a.failure.message.slice(0, 80)})`;
      return { decision: "allow" };
    }
    if (r!.kind !== "summary") {
      notes.push(`checkpoint: ${r!.why}, no compaction (the request goes on as it was)`);
      return { decision: "allow" };
    }
    compactions++;
    todos = todosAfter(inp, todos, task);
    const summary = summaryText(w, r!.text, todos);
    // the step hooks run after it on the compacted context (Fausth 0.7.5 §5.2): mcode compacts first
    return { decision: "replace_context", messages: compacted(inp.context as Obj[], summary, String(w.session_reminder)) };
  }

  const { log } = await runRecorded(() => run(harness, host), tally, () => st.stopNote,
    { harnessEnd: () => `the copy ends as mcode did (harness_end): ${st.stopNote}` });
  if (rep.k < steps.length) tally.problem(`the copy sent ${rep.k} main/checkpoint requests; mcode sent ${steps.length}`);
  for (const e of explore) st.report.push(`not rebuilt: seq ${e.seq}, a request of the explore sub-agent (NOTES.md gap 11)`);
  for (const e of other) st.report.push(`not a model request: ${summary(e)}`);
  if (compactions > 0) st.report.push(`compactions: ${compactions}`);
  const unsent = explore.length + other.length;
  out.add(...notes);
  return finish(out, tally, !st.missing, opt, { log, unsent });
}

// ---------- live (written, never run: it calls a model) ----------

/** JS Date.toString() without seconds, as mcode's agent context writes the date. */
const minuteStamp = (d: Date) => d.toString().replace(/^(\w{3} \w{3} \d{2} \d{4} \d{2}:\d{2}):\d{2}/, "$1");

async function live(opt: Record<string, string>): Promise<number> {
  const task = taskText(opt.task);
  if (!task || !opt["base-url"] || !opt.model) throw new Error("live needs --task, --base-url and --model");
  const cwd = opt.cwd ?? process.cwd();
  const started = new Date();
  const sid = `mvs_${randomBytes(16).toString("hex")}`;
  const dataDir = opt["data-dir"] ?? join(process.env.HOME ?? "/tmp", ".minimax");
  const p2 = (n: number, w = 2) => String(n).padStart(w, "0");
  const sessionDir = `${dataDir}/v2/sessions/${started.getFullYear()}/${p2(started.getMonth() + 1)}/${p2(started.getDate())}/`
    + `${p2(started.getHours())}-${p2(started.getMinutes())}-${p2(started.getSeconds())}-${p2(started.getMilliseconds(), 3)}-session_${Buffer.from(sid).toString("base64url")}`;
  const osRelease = (() => { try { return /^PRETTY_NAME="?(.*?)"?$/m.exec(readFileSync("/etc/os-release", "utf8"))?.[1] ?? "Linux"; } catch { return "Linux"; } })();
  const { release, arch } = await import("node:os");
  const values: Record<string, string> = {
    CWD: cwd, MODEL: opt.model, GIT_REPO: "false", SHELL_VERSION: "bash (/bin/bash)", OS_RELEASE: osRelease,
    OS_VERSION: `linux ${release()} ${arch()}`, DATA_DIR: dataDir, ...mcodeTools(opt["mcode-tools"] !== "off"), SESSION_ID: sid,
    DATE_TIME: minuteStamp(started),
    SESSION_DIR: sessionDir, QUERY: task, QUERY_TIME_MS: String(started.getTime()),
  };
  const harness = loadHarness(HARNESS, values, compactWhen(opt));
  const cfg: WireConfig = { model: opt.model, effort: opt.effort ?? "high", maxTokens: MAX_TOKENS };
  const wire = new McodeWire(cfg, rulesOf(harness));
  const key = process.env[opt["key-env"] ?? "MOUSEION_PROXY_KEY"] ?? "";
  const base = opt["base-url"].replace(/\/+$/, "");
  const headers = { "content-type": "application/json", authorization: `Bearer ${key}`, "user-agent": "MiniMaxCode", "x-mavis-session-id": sid, "x-mavis-agent-id": "main", "x-mavis-timezone-offset": "0" };
  void httpPost(`${base}/responses/input_tokens`, JSON.stringify(probeBody(opt.model, String(harness.prompt))), headers);
  // one try each: mcode's policy (below) reads the failure's kind, not only the status
  const send = async (body: Obj): Promise<Answer> => {
    const res = await httpPost(`${base}/chat/completions`, JSON.stringify(body), headers);
    return res.status === 200 ? parseStream(res.text) : httpFailure(res.status, res.text) /* NO_ANSWER is 0, mcode's status for no answer */;
  };
  // mcode 0.7.10's BYOK retry policy: every failure before output again, at most 10 times within 300 s, backoff from
  // 1 s doubling to 30 s with jitter (NOTES.md gap 7)
  const sentAgain: string[] = [];
  const post = async (body: Obj): Promise<Answer> => {
    const t0 = Date.now();
    for (let attempt = 1; ; attempt++) {
      const a = await send(body);
      if (!a.failure || a.failure.kind !== "retry" || attempt > 10 || Date.now() - t0 > 300_000) return a;
      sentAgain.push(`${a.failure.message.slice(0, 80)}, sent again`);
      const exp = Math.min(30_000, 1_000 * 2 ** (attempt - 1));
      await new Promise((r) => setTimeout(r, Math.floor(exp / 2 + (Math.random() * exp) / 2)));
    }
  };
  const schemas = new Map(Object.entries(harness.tools ?? {}).map(([n, t]) => [n, (t as Obj).input as Obj]));
  const anchors = new Anchors();
  let todos = NO_TODOS;
  const host: Host = {
    ...baseHost(task, values),
    // the compaction hook's count: the port of mcode's measurer (count.ts), as in replay
    tokens: (input) => {
      const inp = input as Obj;
      return { tokens: anchors.count(wire.body({ system: inp.system, tools: inp.tools, messages: inp.context })) };
    },
    async model(request: Request) {
      const body = wire.body(request);
      const a = await post(body);
      if (!a.failure) wire.answers.push(a);
      if (!a.failure && a.stopReason !== "error") anchors.record(body, a.usage?.prompt_tokens);
      return { ...toFausth(a), ...(sentAgain.length > 0 ? { attempts: sentAgain.splice(0) } : {}) };
    },
    reasons(tool: string, args: Json) {
      const s = schemas.get(tool);
      return s ? reasonsFor(s, args) : null;
    },
    async call(id: string, input: Json) {
      const inp = input as Obj;
      if (id === "mcode_context") return { ok: true, result: { decision: "replace", text: `${inp.with.text}${inp.message}` } };
      if (id === "mcode_notices") return allow;
      if (id === "mcode_steps") {
        if (Number(inp.with.k) !== 1) return allow;
        const view = viewCalls(inp.view as Obj[]);
        const step = Number(inp.step);
        const texts = [guardStep(view, step) === step ? guardText(String(inp.with.guard.exact_action_repeat)) : null, todoReminderOf(todosAfter(inp, todos, task), String(inp.with.todo))]
          .filter((t): t is string => t !== null);
        // two messages in one step are rare; the second waits for hook k = 2 in mcode, here they share one hook
        return texts.length === 0 ? allow : { ok: true, result: { decision: "add_context", text: texts[0], wrap: false } };
      }
      if (id === "mcode_compact") {
        // the hook's `when` held (the host's count, `tokens` above, past the trigger)
        const ctx = inp.context as Msg[];
        const ask = (messages: Msg[]) => post(wire.body({ system: inp.system, tools: inp.tools, messages }, [String(inp.with.instruction)]));
        let a = await ask(ctx);
        let r = a.failure ? null : checkpointReply(a);
        for (const c of laterCandidates(ctx, { role: "user", text: task } as Msg)) {
          if (r?.kind !== "exhausted") break;
          a = await ask(c.messages);
          r = a.failure ? null : checkpointReply(a);
        }
        // a failure, an invalid reply or every candidate cut off: no compaction
        if (r?.kind !== "summary") return allow;
        todos = todosAfter(inp, todos, task);
        const summary = summaryText(inp.with, r.text, todos);
        // the step hooks add this request's step messages after it (Fausth 0.7.5 §5.2)
        return { ok: true, result: { decision: "replace_context", messages: compacted(ctx, summary, String(inp.with.session_reminder)) } };
      }
      if (id === "mcode_reply") {
        const reply = inp.reply as Obj;
        if (typeof reply.failure === "string") return { ok: true, result: { decision: "end", text: reply.failure } };
        const cut = cutDecision(inp);
        if (cut) return { ok: true, result: cut };
        const bad = ((reply.tool_calls ?? []) as Obj[]).some((c) => c.args === null || typeof c.args !== "object" || Array.isArray(c.args));
        return { ok: true, result: bad ? { decision: "end", text: "Conversation history could not be safely updated." } : { decision: "allow" } };
      }
      if (opt["no-tools"] !== undefined) return { ok: true, result: "Tools are disabled in this smoke test." };
      return runTool(id, input);
    },
  };
  return liveFinish(await run(harness, host), opt.log);
}

await main(process.argv.slice(2), { replay, live });
