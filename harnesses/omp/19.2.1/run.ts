// Bare runner for the omp (oh-my-pi) 19.2.1 rebuild: harness.yaml (+ title.yaml, card.yaml) on Fausth's TypeScript
// engine (spec 0.7.2), omp's Chat Completions wire (wire.ts), its title inputs (title.ts) and its tool layer as far as
// ported (tools.ts).
//
//   run.ts replay <recording.jsonl> [--report FILE] [--log FILE] [--window N] [--first-event-timeout-ms N]
//   run.ts live --task <text|@file> --base-url <url> [--model kit.glm-5.3-flash] [--provider kit] [--key-env NAME]
//               [--effort high] [--cwd DIR] [--log FILE] [--no-tools] [--first-event-timeout-ms N]
//
// --first-event-timeout-ms: omp's PI_OPENAI_STREAM_FIRST_EVENT_TIMEOUT_MS (default 900000), when the recorded run set
// it; omp sends it as X-Stainless-Timeout and gives up on a request without an answer after it (NOTES.md gap 19).
//
// replay checks a recording of the original omp made by Mouseion's proxy (or by checks/run_omp.sh, which runs omp's
// released binary offline in front of a scripted model): the copy gets omp's recorded answers and the tool results omp
// sent, and every model request the copy builds (main, handoff, title, card) is compared with the one omp sent
// (JSON-normalised, then byte for byte), and its headers' shapes (x-session-id, User-Agent, Accept, X-Stainless-Timeout). Exit 0 when all
// match. Never run `live` with tools on a machine you care about; the tools are stubs anyway, and `--no-tools` answers
// every call with a fixed text. `live` was written, never run: it calls a model.
import { existsSync, readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { HostEnd, InfraFailure, run, type Host } from "#fausth/engine.js";
import type { Harness } from "#fausth/harness.js";
import { harnessBinding } from "#fausth/launch.js";
import type { Log } from "#fausth/log.js";
import type { Message, Request } from "#fausth/render.js";
import { canonical, type Json } from "#fausth/values.js";
import { main as cli, task as taskText } from "#lib/cli.js";
import { Tally } from "#lib/compare.js";
import { ALLOW as allow, hookWith as withOf, loadHarness } from "#lib/harness.js";
import { baseHost as hostBase } from "#lib/host.js";
import { finish as liveFinish } from "#lib/live.js";
import { readLines, summary, urlPath } from "#lib/recording.js";
import { finish, runRecorded } from "#lib/replay.js";
import { Report } from "#lib/verdict.js";
import { cardInput, parseTitle, replanTitleContext, turnOf, type Turn } from "./title.js";
import { coerce, fits, runTool, toolNotFound, validationReasons } from "./tools.js";
import {
  diagnostic, httpFailure, isRetryable, MAX_HTTP_RETRIES, OmpWire, parseStream, SIDE, toFausth, USER_AGENT, UUID7,
  type Answer, type Call, type WireConfig, localBaseUrl,
} from "./wire.js";

type Obj = Record<string, any>;
const HERE = dirname(fileURLToPath(import.meta.url));
const HARNESS = join(HERE, "harness.yaml");
/** harness.yaml with the eval tool for JavaScript only: reloaded (§12.3) once omp finds no Python (gap 20). */
const HARNESS_NOPY = join(HERE, "harness-nopy.yaml");
const SSH_LINE = "\n- ssh://host/<path>: remote UTF-8 file/dir for read/write/grep; bare lists hosts.\n";
const PY_UNAVAILABLE = "Python backend is unavailable in this session.";
/** An eval result after which omp advertises JavaScript only: its Python probe failed definitively (cached for the
 * session, eval/py/kernel.ts); a cancelled or timed-out probe is transient and changes nothing. */
const pythonGone = (text: string) => text.startsWith(PY_UNAVAILABLE)
  && !/Python availability probe was cancelled\.|\(probe timed out\)|\(probe budget exhausted\)/.test(text);
const TITLE_START = "You name coding-agent sessions.";
const CARD_START = "You head coding-agent session titles";
const HANDOFF_MARK = "Write a handoff document for another instance of yourself.";
const CONTEXT_REPLACED = "Context replaced.";
const SUPERSEDED = "[Superseded by a newer read of this file]";
const USELESS = "[Uneventful result elided]";
const LEFTOVER = "<system-reminder>\nYour bash calls left ";
const NUDGE = /^<system-reminder>\n\d+ todo items? still open\./;
const TOOL_LOOP = '<system-interrupt reason="tool_call_loop_detected">\n';
const THINKING_LOOP = '<system-interrupt reason="thinking_loop_detected">\n';
const JOB_NOTICE = "<system-notice>\nBackground job ";
const DEFAULTS = { contextWindow: 200_000, maxTokens: 16_384 };
const TITLE_PARAMS = { title: true, maxTokens: 1024, effort: "minimal" } as const;
/** The host's part of the unknown-tool text (`{host}`): omp's "Did you mean" (agent-loop.ts formatToolNotFoundMessage)
 * over the tools the harness declares. */
const notFoundSuffix = (tools: () => string[]) => (text: string, tool: string): string | null =>
  text === "unknown_tool" ? toolNotFound(tool, tools()).slice(`Tool ${tool} not found`.length) : null;

const hookWith = (h: Harness, id: string) => withOf(h, id) as Obj;
const textsOf = (content: unknown): string[] => typeof content === "string" ? [content] : Array.isArray(content) ? content.map((p: Obj) => String(p.text ?? "")) : [];
const fillAttempt = (t: string, n: number, max: number, tokens = 0) => t.replace("{n}", String(n)).replace("{max}", String(max)).replace("{tokens}", String(tokens));
const nonBlank = (s: string | undefined) => (s ?? "").trim().length > 0;

/** The host values of a run, read from omp's first main request (replay) or the machine (live). */
type Values = { OS_RELEASE: string; PROVIDER: string; MODEL: string; CONTEXT_FILES: string; SSH_ON_PATH: string; DATE: string; CWD: string };

function valuesFrom(first: Obj): { values: Values; task: string } {
  const system = String(first.messages[0].content);
  const ws = /\n- OS: linux ([^\n]+)\n- Arch: x64\n- Model: ([^/\n]+)\/([^\n]+)\n<\/workstation>\n/.exec(system);
  const files = /\nMUST follow these context files for all tasks:\n([\s\S]*)\n<\/repo-rules>\n/.exec(system);
  const parts = textsOf(first.messages[1]?.content);
  const rm = /^<system-reminder>\nToday: (\d{4}-\d{2}-\d{2}); current working directory: '([^\n]*)'\./.exec(parts[0] ?? "");
  return {
    values: {
      OS_RELEASE: ws?.[1] ?? "", PROVIDER: ws?.[2] ?? "kit", MODEL: ws?.[3] ?? String(first.model), CONTEXT_FILES: files?.[1] ?? "",
      SSH_ON_PATH: system.includes(SSH_LINE) ? "yes" : "", DATE: rm?.[1] ?? "", CWD: rm?.[2] ?? "",
    },
    task: parts.slice(1).join("\n\n"),
  };
}

// ---------- recordings ----------

type Kind = "main" | "handoff" | "title" | "card";
interface Rec {
  seq: number; status: number; raw: string; request: Obj; headers: Record<string, string>; answer: Answer; broken: boolean; kind: Kind;
  /** No status line and no byte of an answer reached omp (the proxy's `status: null`, empty `resp_text`). */
  unanswered: boolean; latency: number | null;
}

function kindOf(body: Obj): Kind {
  const msgs = (body.messages ?? []) as Obj[];
  const first = textsOf(msgs[0]?.content)[0] ?? "";
  if (first.startsWith(TITLE_START)) return "title";
  if (first.startsWith(CARD_START)) return "card";
  const last = msgs.at(-1);
  if (body.tool_choice === "none" && last?.role === "user" && textsOf(last.content).join("").includes(HANDOFF_MARK)) return "handoff";
  return "main";
}

function readRecording(path: string): { chat: Rec[]; other: Obj[] } {
  const chat: Rec[] = [];
  const other: Obj[] = [];
  for (const e of readLines(path) as Obj[]) {
    if (e.method === "POST" && urlPath(e) === "/v1/chat/completions" && typeof e.req_text === "string") {
      const broken = Boolean(e.client_disconnected || e.error || e.proxy_shutdown);
      const answer = e.status === 200 ? parseStream(e.resp_text ?? "") : httpFailure(e.status ?? 0, e.resp_text ?? "");
      const request = JSON.parse(e.req_text) as Obj;
      const headers = Object.fromEntries(Object.entries((e.req_headers ?? {}) as Obj).map(([k, v]) => [k.toLowerCase(), String(v)]));
      const unanswered = e.status == null && !(e.resp_text ?? "");
      chat.push({ seq: e.seq, status: e.status, raw: e.req_text, request, headers, answer, broken, kind: kindOf(request), unanswered, latency: typeof e.latency_s === "number" ? e.latency_s : null });
    } else other.push(e);
  }
  chat.sort((a, b) => a.seq - b.seq);
  return { chat, other };
}

interface State {
  report: string[]; notes: string[]; tally: Tally; missing: boolean; stopNote: string;
  /** omp's first-event timeout (ms): PI_OPENAI_STREAM_FIRST_EVENT_TIMEOUT_MS of the recorded run, default 900,000. */
  firstEventMs: number;
  fail(msg: string): Error; end(msg: string): Error;
}

/** The recorded requests of one kind, consumed in order. */
class Replayer {
  k = 0;
  /** requests omp sent again before the answer the copy gets next (Fausth 0.7.3 `attempts`) */
  attempts: string[] = [];
  constructor(readonly label: Kind, readonly calls: Rec[], readonly st: State, readonly sid: (r: Rec) => string | null) {}

  /** The response's `attempts` member for the requests sent again before it. */
  sent(): { attempts?: string[] } {
    return this.attempts.length > 0 ? { attempts: this.attempts.splice(0) } : {};
  }

  peek(): Rec | undefined { return this.calls[this.k]; }

  compare(mine: Obj, call: Rec) {
    this.st.tally.compare(`${this.label} ${this.k + 1} (seq ${call.seq})`, mine, JSON.stringify(mine), call.request, call.raw,
      { note: call.status !== 200 ? ` [HTTP ${call.status}]` : "", extra: this.headerProblems(call) });
  }

  headerProblems(call: Rec): string[] {
    const out: string[] = [];
    if (call.headers["user-agent"] !== undefined && call.headers["user-agent"] !== USER_AGENT) out.push(`header user-agent: ${call.headers["user-agent"]} (omp) vs ${USER_AGENT}`);
    if (call.headers.accept !== undefined && call.headers.accept !== "text/event-stream") out.push(`header accept: ${call.headers.accept}`);
    const xt = call.headers["x-stainless-timeout"];
    if (xt !== undefined && xt !== stainlessTimeout(this.st.firstEventMs)) out.push(`header x-stainless-timeout: ${xt} (omp) vs ${stainlessTimeout(this.st.firstEventMs)} (--first-event-timeout-ms ${this.st.firstEventMs})`);
    const problem = this.sid(call);
    if (problem) out.push(problem);
    return out;
  }

  /** The copy's request against omp's next one; omp re-sends the same body on a retryable failure (HTTP 408, 429,
   * 5xx, a transport failure, a stream cut before any text, a request that got no answer within omp's first-event
   * timeout), up to `retries` times (NOTES.md gaps 14, 19). */
  exchange(mine: Obj, retries: number, endOnBroken = true): Answer | null {
    for (let attempt = 0; ; attempt++) {
      const call = this.calls[this.k];
      if (!call) throw this.st.fail(`the copy sent ${this.label} request ${this.k + 1}, but omp sent only ${this.calls.length}`);
      this.compare(mine, call);
      this.k++;
      // No answer at all (no status line, not a byte) and the client gone, then the same bytes again: omp gave up at its
      // first-event timeout (900 s, X-Stainless-Timeout; or a dropped connection) and its retry sent the request again
      // (gap 19). Without the same bytes next, omp's run ended there (the trial's own timeout).
      const again = this.calls[this.k];
      if (call.broken && call.unanswered && again && again.raw === call.raw && attempt < retries) {
        const after = call.latency === null ? "" : ` after ${call.latency} s`;
        this.attempts.push(`${this.label} ${this.k} (seq ${call.seq}): no answer${after}, sent again`);
        this.st.report.push(`  seq ${call.seq}: no answer; omp gave up${after} (its first-event timeout, ${this.st.firstEventMs / 1000} s by its own clock, or a dropped connection) and sent it again`);
        continue;
      }
      if (call.broken) {
        if (!endOnBroken) { this.st.notes.push(`${this.label} request seq ${call.seq} has no complete answer (cut when omp exited)`); return null; }
        this.st.missing = true;
        throw this.st.end(`omp's run ended during ${this.label} request seq ${call.seq} (no complete answer recorded)`);
      }
      const a = call.answer;
      const transport = a.failure?.code === "stream_cut" && !nonBlank(a.text) && a.toolCalls.length === 0;
      if (!(isRetryable(a.failure) || transport) || attempt >= retries) return a;
      if (this.k >= this.calls.length) {
        this.st.missing = true;
        throw this.st.end(`omp's run ended at a failed request it would retry (seq ${call.seq}: ${a.failure!.code})`);
      }
      this.attempts.push(`${this.label} ${this.k} (seq ${call.seq}): ${a.failure!.code}, sent again`);
      this.st.report.push(`  seq ${call.seq} failed (${a.failure!.code}); omp retried`);
    }
  }
}

/** omp's first-event timeout (packages/ai/src/utils/idle-iterator.ts getOpenAIStreamFirstEventTimeoutMs): 900 s unless
 * the run set PI_OPENAI_STREAM_FIRST_EVENT_TIMEOUT_MS (or PI_STREAM_FIRST_EVENT_TIMEOUT_MS); replay takes the recorded
 * run's value from --first-event-timeout-ms. omp sends it, in whole seconds, as X-Stainless-Timeout. */
const firstEventTimeoutMs = (opt: Record<string, string>) => Number(opt["first-event-timeout-ms"] || 900_000);
const stainlessTimeout = (ms: number) => String(Math.floor(ms / 1000));

/** A call of the reply being answered, as the host tracks it. */
interface Pending extends Call { checked: boolean; done: boolean }

// ---------- replay ----------

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const { chat, other } = readRecording(path);
  const byKind = (k: Kind) => chat.filter((c) => c.kind === k);
  const mainRecs = byKind("main");
  if (mainRecs.length === 0) throw new Error("no main /chat/completions requests in the recording");
  const first = mainRecs[0]!.request;
  const { values, task } = valuesFrom(first);
  let harness = loadHarness(HARNESS, { ...values });
  let pyGone = false;
  let reloads = 0;
  const titleHarness = hookWith(harness, "omp-title").title as Harness;
  const cardHarness = hookWith(harness, "omp-title").card as Harness;
  const rw = hookWith(harness, "omp-reply");
  const mw = hookWith(harness, "omp-maintenance");
  // The base URL's host, from the Host header omp sent (older recordings without headers: assumed local).
  const hostHeader = Object.entries(mainRecs[0]!.headers).find(([k]) => k.toLowerCase() === "host")?.[1];
  const baseHost = hostHeader ? new URL(`http://${hostHeader}`).hostname : undefined;
  const replayReasoning = baseHost === undefined ? true : localBaseUrl(baseHost);
  const cfg: WireConfig = { model: values.MODEL, effort: String(first.reasoning_effort ?? "high"), contextWindow: Number(opt.window ?? DEFAULTS.contextWindow), maxTokens: DEFAULTS.maxTokens, replayReasoning };
  const mainSid = mainRecs[0]!.headers["x-session-id"] ?? "";
  const titleSid = byKind("title")[0]?.headers["x-session-id"] ?? byKind("card")[0]?.headers["x-session-id"] ?? "";
  const out = new Report(`recording: ${path}`,
    `requests: ${chat.length + other.length} (main ${mainRecs.length}, handoff ${byKind("handoff").length}, title ${byKind("title").length}, card ${byKind("card").length}, other ${other.length})`,
    `host values: ${JSON.stringify({ ...values, CONTEXT_FILES: values.CONTEXT_FILES ? `${values.CONTEXT_FILES.length} chars` : "" })}`,
    `base URL host: ${baseHost ?? "unknown (no Host header)"}; earlier reasoning sent back: ${replayReasoning ? "yes (local)" : "no"}`);
  const st: State = {
    report: out.lines, notes: [], tally: new Tally("omp", out.lines), missing: false, stopNote: "", firstEventMs: firstEventTimeoutMs(opt),
    fail(msg) { this.stopNote = msg; return new InfraFailure(msg); },
    end(msg) { this.stopNote = msg; return new HostEnd(msg); },
  };
  const sidCheck = (want: (sid: string) => boolean, what: string) => (r: Rec) => {
    const sid = r.headers["x-session-id"];
    if (sid === undefined) return null; // older recordings without headers
    return want(sid) ? null : `header x-session-id: ${sid} is not ${what}`;
  };
  const main = new Replayer("main", mainRecs, st, sidCheck((s) => s === mainSid && UUID7.test(s), "the session's UUIDv7"));
  const handoffs = new Replayer("handoff", byKind("handoff"), st, sidCheck((s) => SIDE(mainSid).test(s), `${mainSid}:side:<16 hex>`));
  const titleSidOk = (s: string) => s === titleSid && UUID7.test(s) && s !== mainSid;
  const titles = new Replayer("title", byKind("title"), st, sidCheck(titleSidOk, "the title's own UUIDv7"));
  const cards = new Replayer("card", byKind("card"), st, sidCheck(titleSidOk, "the title's own UUIDv7"));
  const wire = new OmpWire(cfg);
  const titleWire = new OmpWire(cfg);
  const toolNames = Object.keys(harness.tools ?? {});
  let pending: Pending[] = [];
  let current: Pending | undefined;
  let lastRequest: Request | undefined;
  let lastAnswer: Answer | undefined;
  const counts = { empty: 0, unexpected: 0, incomplete: 0, stall: 0 };
  const handoffAnswers: Answer[] = [];
  let compactions = 0;
  let pruned = 0;
  let capsFromRecording = 0;
  const titleLogs: Log[] = [];

  /** omp's next main request holds the results of the calls just made. */
  const recordedResult = (id: string): string | undefined => {
    const msg = ((main.peek()?.request.messages ?? []) as Obj[]).find((m) => m.role === "tool" && m.tool_call_id === id);
    return msg === undefined ? undefined : String(msg.content);
  };

  // per-turn pruning (NOTES.md gap 8): a result omp shows as a notice where the copy has the text
  const applyPruning = (rec: Rec | undefined) => {
    for (const m of (rec?.request.messages ?? []) as Obj[]) {
      if (m.role !== "tool" || (m.content !== SUPERSEDED && m.content !== USELESS) || wire.overrides.get(m.tool_call_id) === m.content) continue;
      wire.overrides.set(m.tool_call_id, String(m.content));
      pruned++;
      st.notes.push(`pruned by omp (from the recording): ${m.tool_call_id} → ${m.content}`);
    }
  };

  /** The output cap where omp's o200k count decides it: the recorded value, if inside the copy's bounds. */
  const capFromRecording = (mine: Obj, rec: Rec | undefined) => {
    const range = wire.lastCap.range;
    const theirs = rec?.request.max_completion_tokens;
    if (range && typeof theirs === "number" && theirs >= range[0] && theirs <= range[1]) {
      mine.max_completion_tokens = theirs;
      capsFromRecording++;
    }
  };

  // ----- title and card (launched bindings, §13.1) -----
  const titleHost = (rep: Replayer): Host => ({
    ...hostBase(null),
    async model(request: Request) {
      const body = titleWire.body(request, TITLE_PARAMS);
      const a = rep.exchange(body, MAX_HTTP_RETRIES, false);
      if (a === null) throw new HostEnd("cut when omp exited");
      return { ...toFausth(a), ...rep.sent() };
    },
    async call() { return allow; },
  });
  const lastTitle = { text: "" };
  const titleBinding = harnessBinding(titleHost(titles), (i) => String((i as Obj).digest), {
    harness: () => titleHarness, onLog: (l) => titleLogs.push(l),
    answer: (l) => { lastTitle.text = String(l.entries.findLast((e) => e.type === "assistant")?.text ?? ""); return { ok: true, result: lastTitle.text }; },
  });
  const cardBinding = harnessBinding(titleHost(cards), (i) => String((i as Obj).title), { harness: () => cardHarness, onLog: (l) => titleLogs.push(l) });

  const digest = (): string => {
    const turns: (Turn | undefined)[] = [];
    let taskSeen = false;
    for (const m of lastRequest?.messages ?? []) {
      if (m.role === "user" && !m.parts && !taskSeen && m.text === task) { taskSeen = true; turns.push(turnOf("user", m.text)); }
      else if (m.role === "assistant") turns.push(turnOf("assistant", m.text, m.reasoning ?? ""));
      else turns.push(undefined);
    }
    if (lastAnswer) turns.push(turnOf("assistant", lastAnswer.text, lastAnswer.reasoning));
    return replanTitleContext(turns);
  };

  async function titleDecision(inp: Obj): Promise<Obj> {
    if ((inp.call?.args as Obj)?.op !== "init") return { decision: "allow" };
    if (!titles.peek()) { st.notes.push(`step ${inp.step}: todo init without a recorded title request (omp skips one while another runs)`); return { decision: "allow" }; }
    try {
      await titleBinding({ digest: digest() } as Json);
    } catch (e) {
      st.notes.push(`title: ${e instanceof Error ? e.message : String(e)}`);
      return { decision: "allow" };
    }
    const t = parseTitle(lastTitle.text);
    if (t && cards.peek()) {
      try { await cardBinding({ title: cardInput(t) } as Json); } catch (e) { st.notes.push(`card: ${e instanceof Error ? e.message : String(e)}`); }
    } else if (t) st.notes.push(`title "${t}": no recorded card request`);
    return { decision: "allow" };
  }

  // ----- the main run's host -----
  const host: Host = {
    ...hostBase(task, values),
    hostText: notFoundSuffix(() => Object.keys(harness.tools ?? {})),
    harness() {
      if (!pyGone || reloads > 0) return null;
      reloads++;
      st.notes.push(`before main request ${main.k + 1}: no Python found by an eval call; the eval tool offers JavaScript only from here (harness-nopy.yaml reloaded, §12.3; gap 20)`);
      harness = loadHarness(HARNESS_NOPY, { ...values });
      return harness;
    },
    async model(request: Request) {
      applyPruning(main.peek());
      const body = wire.body(request);
      capFromRecording(body, main.peek());
      const answer = main.exchange(body, MAX_HTTP_RETRIES)!;
      const kept = !answer.failure || (answer.failure.code === "stream_cut" && (nonBlank(answer.text) || answer.toolCalls.length > 0));
      if (kept) wire.answers.push(answer);
      pending = answer.toolCalls.map((c) => ({ ...c, checked: false, done: false }));
      lastRequest = request;
      lastAnswer = answer;
      return { ...toFausth(answer), ...main.sent() };
    },
    reasons(tool: string, args: Json) {
      const a = args as Obj;
      if (a && typeof a === "object" && "__parseError" in a) return ` Tool call arguments are not valid JSON.\nParse Error: ${a.__parseError}\nRaw JSON:\n${a.__rawJson}`;
      const text = current ? recordedResult(current.id) : undefined;
      const prefix = `Validation failed for tool "${tool}":`;
      return text?.startsWith(prefix) ? text.slice(prefix.length) : null;
    },
    async call(id: string, input: Json) {
      const inp = input as Obj;
      if (id === "omp_arguments") return { ok: true, result: argumentsDecision(inp) };
      if (id === "omp_reply") return { ok: true, result: replyDecision(inp) };
      if (id === "omp_maintenance") return { ok: true, result: await maintenanceDecision(inp) };
      if (id === "omp_title") return { ok: true, result: await titleDecision(inp) };
      if (id === "omp_stop") return { ok: true, result: await stopDecision(inp) };
      const c = current && current.name === id && !current.done ? current : pending.find((p) => p.name === id && !p.done);
      if (!c) throw st.fail(`no pending call of ${id}`);
      c.done = true;
      const text = recordedResult(c.id);
      if (text === undefined) {
        st.missing = true;
        throw st.end(`the recording has no tool result for ${c.id}: omp's run ended before its next request`);
      }
      if (c.name === "eval" && pythonGone(text)) pyGone = true;
      return { ok: true, result: text };
    },
  };

  /** omp_arguments (pre_check): the diagnostic object for text that didn't parse; coercion where omp ran the call. */
  function argumentsDecision(inp: Obj): Obj {
    const call = inp.call as Obj;
    const c = pending.find((p) => !p.checked && p.name === call.tool
      && (call.malformed !== undefined ? p.parseError !== undefined && p.rawArgs === call.malformed : p.parseError === undefined && canonical(p.args as Json) === canonical(call.args)));
    if (!c) throw st.fail(`pre_check: no pending call of ${call.tool} with these arguments`);
    c.checked = true;
    current = c;
    if (c.parseError !== undefined) {
      const d = diagnostic(c.rawArgs, c.parseError);
      return { decision: "modify", args: d, shown: "modified", args_text: JSON.stringify(d) };
    }
    const schema = (harness.tools![call.tool]!.input ?? {}) as Obj;
    if (fits(call.tool, schema, call.args)) return { decision: "allow" };
    const text = recordedResult(c.id);
    if (text?.startsWith(`Validation failed for tool "${call.tool}":`)) return { decision: "allow" };
    const fixed = coerce(call.tool, schema, call.args);
    if (fixed === null) {
      // a tool that refuses its arguments itself (lenientArgValidation, e.g. `task`): Fausth's schema check can't be
      // skipped (SPEC-DIFF O6), so the engine logs its own text and the wire shows omp's
      if (text !== undefined) wire.overrides.set(c.id, text);
      st.notes.push(`${c.id}: arguments that don't fit the schema; omp's own refusal shown in place of the engine's text`);
      return { decision: "allow" };
    }
    st.notes.push(`${c.id}: arguments coerced for running (shown as the model sent them)`);
    return { decision: "modify", args: fixed, shown: "model" };
  }

  /** omp_reply (post_response): the retry injections. */
  function replyDecision(inp: Obj): Obj {
    const reply = inp.reply as Obj;
    // omp's thinking-loop guard (model.loopGuard; the detector is not ported, NOTES.md gap 10): the reply was cut and
    // dropped, and the notice follows the context it answered; when it fired is taken from the recording
    const next = main.peek();
    const before = wire.messages({ system: "", tools: [], messages: inp.context as Message[] }).length;
    const nextMsgs = (next?.request.messages ?? []) as Obj[];
    const notice = textsOf(nextMsgs.at(-1)?.content).join("");
    if (nextMsgs.length === before + 1 && nextMsgs.at(-1)?.role === "user" && notice.startsWith(THINKING_LOOP)) {
      if (notice !== rw.thinking_loop) st.notes.push(`step ${inp.step}: thinking-loop notice differs from the file's`);
      st.notes.push(`step ${inp.step}: thinking-loop guard fired (from the recording)`);
      return { decision: "retry", keep_reply: false, text: notice, wrap: false };
    }
    const a = lastAnswer!;
    const max = Number(rw.max_retries);
    const calls = (reply.tool_calls ?? []) as Obj[];
    const hasText = nonBlank(reply.text);
    const hasReasoning = nonBlank(reply.reasoning);
    if (a.failure) {
      if (a.failure.code === "stream_cut" && hasText && calls.length === 0) {
        if (++counts.stall <= max) return { decision: "retry", keep_reply: true, text: fillAttempt(rw.stream_stall, counts.stall, max), wrap: false };
        counts.stall = 0;
      }
      st.stopNote = `omp's run ends at a failed reply (${a.failure.code})`;
      return { decision: "end", text: `${a.failure.code}: ${a.failure.message}` };
    }
    counts.stall = 0;
    if (a.finishReason === "length") {
      if (hasText || calls.length > 0) { counts.incomplete = 0; return { decision: "allow" }; }
      if (++counts.incomplete > max) { counts.incomplete = 0; st.stopNote = "omp gives up after repeated length stops"; return { decision: "end", text: "length-stop recovery gave up" }; }
      const out = a.usage?.completion_tokens ?? 0;
      return out > 0
        ? { decision: "retry", keep_reply: false, text: fillAttempt(rw.length_stop, counts.incomplete, max, out), wrap: false }
        : { decision: "retry", keep_reply: false };
    }
    counts.incomplete = 0;
    if (calls.length > 0) { counts.empty = 0; counts.unexpected = 0; return { decision: "allow" }; }
    if (!hasText && !hasReasoning) {
      if (++counts.empty > max) { counts.empty = 0; st.stopNote = "omp ends after repeated empty stops"; return { decision: "end", text: "empty stop after retry cap" }; }
      return { decision: "retry", keep_reply: false, text: fillAttempt(rw.empty_stop, counts.empty, max), wrap: false };
    }
    counts.empty = 0;
    if (!hasText) {
      if (++counts.unexpected <= max) return { decision: "retry", keep_reply: true, text: fillAttempt(rw.unexpected_stop, counts.unexpected, max), wrap: false };
      counts.unexpected = 0;
      return { decision: "allow" };
    }
    counts.unexpected = 0;
    return { decision: "allow" };
  }

  /** Handoff requests omp sent before its next main request: the copy builds each on its own context. */
  function sendHandoffs(inp: Obj, before: number) {
    while (handoffs.peek() && handoffs.peek()!.seq < before) {
      const request: Request = { system: String(inp.system), tools: inp.tools as Request["tools"], messages: [...(inp.context as Message[]), { role: "user", text: String(mw.handoff_instruction) }] };
      const body = wire.body(request, { toolChoice: "none" });
      capFromRecording(body, handoffs.peek());
      const a = handoffs.exchange(body, MAX_HTTP_RETRIES, false);
      if (a && !a.failure) handoffAnswers.push(a);
    }
  }

  /** omp_maintenance (pre_request): handoffs, the history replaced by one, recorded nudges. */
  async function maintenanceDecision(inp: Obj): Promise<Obj> {
    const next = main.peek();
    sendHandoffs(inp, next?.seq ?? Number.MAX_SAFE_INTEGER);
    if (!next) return { decision: "allow" };
    const theirs = next.request.messages as Obj[];
    const firstParts = textsOf(theirs[1]?.content);
    const context = inp.context as Message[];
    const mineFirst = wire.messages({ system: "", tools: [], messages: context })[1];
    const replaced = firstParts.length === 2 && firstParts[1]!.startsWith(CONTEXT_REPLACED) && JSON.stringify(mineFirst?.content) !== JSON.stringify(theirs[1]?.content);
    if (replaced && context.length > 0) {
      const frame = String(mw.handoff_frame);
      const used = handoffAnswers.findLast((h) => frame.replace("{handoff}", h.text) === firstParts[1]) ?? handoffAnswers.at(-1);
      if (!used) { st.notes.push("history replaced without a recorded handoff"); return { decision: "allow" }; }
      // the kept tail: the newest messages that render as omp's kept ones
      const want = theirs.length - 2;
      let keep = 0;
      while (keep < context.length && wire.messages({ system: "", tools: [], messages: context.slice(context.length - keep) }).length - 1 < want) keep++;
      compactions++;
      wire.anchorFrom = wire.answers.length;
      const firstConversation = context.findIndex((m) => !(m.role === "user" && m.parts));
      const start = Math.max(context.length - keep, firstConversation < 0 ? 0 : firstConversation);
      const messages: Obj[] = [{ role: "user", text: frame.replace("{handoff}", used.text) }];
      for (let i = start; i < context.length; i++) messages.push({ keep: i });
      return { decision: "replace_context", messages };
    }
    const mine = wire.messages({ system: "", tools: [], messages: context }).length;
    const extra = theirs.slice(mine).filter((m) => m.role === "user");
    if (theirs.length > mine && extra.length === theirs.length - mine) {
      const t = textsOf(extra[0]!.content).join("\n\n");
      if (extra.length > 1) st.notes.push(`step ${inp.step}: omp added ${extra.length} messages; the copy adds the first`);
      if (t.startsWith(TOOL_LOOP)) st.notes.push(`step ${inp.step}: tool-call loop guard (from the recording)`);
      else if (t.startsWith(JOB_NOTICE)) st.notes.push(`step ${inp.step}: background-job notice (from the recording)`);
      else if (!NUDGE.test(t)) st.notes.push(`step ${inp.step}: a user message omp added that the rebuild doesn't know: ${JSON.stringify(t.slice(0, 80))}`);
      else st.notes.push(`step ${inp.step}: mid-run todo nudge (from the recording)`);
      return { decision: "add_context", text: t, wrap: false };
    }
    return { decision: "allow" };
  }

  /** omp_stop (stop): the leftover-processes reminder; trailing handoffs after the final answer. */
  async function stopDecision(inp: Obj): Promise<Obj> {
    const next = main.peek();
    if (!next) {
      sendHandoffs({ ...inp, system: lastRequest?.system ?? "", tools: lastRequest?.tools ?? [] }, Number.MAX_SAFE_INTEGER);
      return { decision: "allow" };
    }
    const theirs = next.request.messages as Obj[];
    const last = theirs.at(-1)!;
    const t = textsOf(last.content).join("\n\n");
    if (last.role === "user" && t.startsWith(LEFTOVER)) {
      st.notes.push(`step ${inp.step}: leftover-processes reminder (from the recording)`);
      return { decision: "continue", text: t, wrap: false };
    }
    if (last.role === "user") {
      st.notes.push(`step ${inp.step}: omp continued after a final answer with a message the rebuild doesn't know: ${JSON.stringify(t.slice(0, 80))}`);
      return { decision: "continue", text: t, wrap: false };
    }
    return { decision: "allow" };
  }

  const { log } = await runRecorded(() => run(harness, host), st.tally, () => st.stopNote,
    { harnessEnd: () => `the copy ends as omp did (harness_end): ${st.stopNote}` });
  for (const r of [main, handoffs, titles, cards]) {
    if (r.k < r.calls.length) st.tally.problem(`the copy sent ${r.k} ${r.label} requests; omp sent ${r.calls.length}`);
  }
  for (const e of other) st.report.push(`not a model request: ${summary(e as never)}`);
  if (compactions > 0) st.report.push(`handoff compactions: ${compactions} (handoff requests: ${handoffs.calls.length})`);
  if (pruned > 0) st.report.push(`results pruned by omp, taken from the recording: ${pruned}`);
  if (capsFromRecording > 0) st.report.push(`output caps decided by omp's o200k count, taken from the recording within the copy's bounds: ${capsFromRecording}`);
  const { tally } = st;
  out.add(...st.notes.map((n) => `note: ${n}`));
  return finish(out, tally, !st.missing, opt, { log, logs: titleLogs.map((l, i) => [`.side-${i + 1}.jsonl`, l]), unsent: other.length });
}

// ---------- live (written, never run: it calls a model) ----------

function uuid7(): string {
  const b = new Uint8Array(16);
  crypto.getRandomValues(b);
  const ms = BigInt(Date.now());
  for (let i = 0; i < 6; i++) b[i] = Number((ms >> BigInt(8 * (5 - i))) & 0xffn);
  b[6] = (b[6]! & 0x0f) | 0x70;
  b[8] = (b[8]! & 0x3f) | 0x80;
  const h = [...b].map((x) => x.toString(16).padStart(2, "0")).join("");
  return `${h.slice(0, 8)}-${h.slice(8, 12)}-${h.slice(12, 16)}-${h.slice(16, 20)}-${h.slice(20)}`;
}

async function live(opt: Record<string, string>): Promise<number> {
  const task = taskText(opt.task);
  if (!task || !opt["base-url"]) throw new Error("live needs --task and --base-url");
  const cwd = opt.cwd ?? process.cwd();
  const os = await import("node:os");
  const now = new Date();
  const pad = (n: number) => String(n).padStart(2, "0");
  const values: Values = {
    OS_RELEASE: os.release(), PROVIDER: opt.provider ?? "kit", MODEL: opt.model ?? "kit.glm-5.3-flash", CONTEXT_FILES: contextFiles(cwd),
    SSH_ON_PATH: (process.env.PATH ?? "").split(":").some((d) => d !== "" && existsSync(join(d, "ssh"))) ? "yes" : "",
    DATE: `${now.getFullYear()}-${pad(now.getMonth() + 1)}-${pad(now.getDate())}`, CWD: cwd,
  };
  let harness = loadHarness(HARNESS, { ...values });
  let pyGone = false;
  let reloaded = false;
  const rw = hookWith(harness, "omp-reply");
  const mw = hookWith(harness, "omp-maintenance");
  const cfg: WireConfig = { model: values.MODEL, effort: opt.effort ?? "high", ...DEFAULTS, replayReasoning: localBaseUrl(new URL(opt["base-url"]).hostname) };
  const key = process.env[opt["key-env"] ?? "MOUSEION_PROXY_KEY"] ?? "";
  const url = `${opt["base-url"].replace(/\/+$/, "")}/chat/completions`;
  const mainSid = uuid7();
  let titleSid: string | undefined;
  const firstEventMs = firstEventTimeoutMs(opt);
  const send = async (body: Obj, sid: string): Promise<Answer> => {
    for (let attempt = 0; ; attempt++) {
      let a: Answer;
      // omp's first-event watchdog: no response headers within the timeout aborts the request, a retryable failure
      // (gap 19); once they arrive the stream is left alone (omp's idle watchdog isn't ported).
      const abort = new AbortController();
      const timer = setTimeout(() => abort.abort(new Error("OpenAI completions stream timed out while waiting for the first event")), firstEventMs);
      try {
        const res = await fetch(url, {
          method: "POST",
          headers: { Accept: "text/event-stream", Authorization: `Bearer ${key}`, "Content-Type": "application/json", "User-Agent": USER_AGENT, "X-Stainless-Timeout": stainlessTimeout(firstEventMs), "x-session-id": sid },
          body: JSON.stringify(body),
          signal: abort.signal,
        });
        clearTimeout(timer);
        const text = await res.text();
        a = res.status === 200 ? parseStream(text) : httpFailure(res.status, text);
      } catch (e) {
        a = httpFailure(0, e instanceof Error ? e.message : String(e));
      } finally {
        clearTimeout(timer);
      }
      const transport = a.failure?.code === "stream_cut" && !nonBlank(a.text) && a.toolCalls.length === 0;
      if (!(isRetryable(a.failure) || transport) || attempt >= MAX_HTTP_RETRIES) return a;
      await new Promise((r) => setTimeout(r, Math.min(500 * 2 ** attempt, 300_000)));
    }
  };
  const side = () => `${mainSid}:side:${[...crypto.getRandomValues(new Uint8Array(8))].map((x) => x.toString(16).padStart(2, "0")).join("")}`;
  const wire = new OmpWire(cfg);
  const titleWire = new OmpWire(cfg);
  const titleHost: Host = {
    ...hostBase(null),
    async model(request: Request) { titleSid ??= uuid7(); return toFausth(await send(titleWire.body(request, TITLE_PARAMS), titleSid)); },
    async call() { return allow; },
  };
  const lastTitle = { text: "" };
  const hw = hookWith(harness, "omp-title");
  const titleBinding = harnessBinding(titleHost, (i) => String((i as Obj).digest), {
    harness: () => hw.title, answer: (l) => { lastTitle.text = String(l.entries.findLast((e) => e.type === "assistant")?.text ?? ""); return { ok: true, result: lastTitle.text }; },
  });
  const cardBinding = harnessBinding(titleHost, (i) => String((i as Obj).title), { harness: () => hw.card });
  let lastRequest: Request | undefined;
  let lastAnswer: Answer | undefined;
  let lengthCut = false;
  const counts = { empty: 0, unexpected: 0, incomplete: 0, stall: 0 };
  const threshold = cfg.contextWindow - Math.max(16_384, Math.floor(0.15 * cfg.contextWindow));
  const host: Host = {
    ...hostBase(task, values),
    hostText: notFoundSuffix(() => Object.keys(harness.tools ?? {})),
    harness() {
      if (!pyGone || reloaded) return null;
      reloaded = true;
      harness = loadHarness(HARNESS_NOPY, { ...values });
      return harness;
    },
    async model(request: Request) {
      const a = await send(wire.body(request), mainSid);
      if (!a.failure || nonBlank(a.text)) wire.answers.push(a);
      lastRequest = request;
      lastAnswer = a;
      lengthCut = a.finishReason === "length";
      return toFausth(a);
    },
    reasons(_tool: string, args: Json) {
      const a = args as Obj;
      if (a && typeof a === "object" && "__parseError" in a) return ` Tool call arguments are not valid JSON.\nParse Error: ${a.__parseError}\nRaw JSON:\n${a.__rawJson}`;
      return validationReasons(args);
    },
    async call(id: string, input: Json) {
      const inp = input as Obj;
      if (id === "omp_arguments") {
        const call = inp.call as Obj;
        if (call.malformed !== undefined) {
          const c = lastAnswer?.toolCalls.find((x) => x.rawArgs === call.malformed && x.parseError !== undefined);
          const d = diagnostic(String(call.malformed), c?.parseError ?? "");
          return { ok: true, result: { decision: "modify", args: d, shown: "modified", args_text: JSON.stringify(d) } };
        }
        const schema = (harness.tools![call.tool]!.input ?? {}) as Obj;
        if (fits(call.tool, schema, call.args)) return allow;
        const fixed = coerce(call.tool, schema, call.args);
        return fixed === null ? allow : { ok: true, result: { decision: "modify", args: fixed, shown: "model" } };
      }
      if (id === "omp_reply") {
        const a = lastAnswer!;
        const max = Number(rw.max_retries);
        const calls = a.toolCalls;
        const hasText = nonBlank(a.text);
        if (a.failure) {
          if (a.failure.code === "stream_cut" && hasText && calls.length === 0 && ++counts.stall <= max) {
            return { ok: true, result: { decision: "retry", keep_reply: true, text: fillAttempt(rw.stream_stall, counts.stall, max), wrap: false } };
          }
          return { ok: true, result: { decision: "end", text: `${a.failure.code}: ${a.failure.message}` } };
        }
        counts.stall = 0;
        if (a.finishReason === "length") {
          if (hasText || calls.length > 0) { counts.incomplete = 0; return allow; }
          if (++counts.incomplete > max) return { ok: true, result: { decision: "end", text: "length-stop recovery gave up" } };
          const out = a.usage?.completion_tokens ?? 0;
          return { ok: true, result: out > 0 ? { decision: "retry", keep_reply: false, text: fillAttempt(rw.length_stop, counts.incomplete, max, out), wrap: false } : { decision: "retry", keep_reply: false } };
        }
        counts.incomplete = 0;
        if (calls.length > 0) { counts.empty = 0; counts.unexpected = 0; return allow; }
        if (!hasText && !nonBlank(a.reasoning)) {
          if (++counts.empty > max) return { ok: true, result: { decision: "end", text: "empty stop after retry cap" } };
          return { ok: true, result: { decision: "retry", keep_reply: false, text: fillAttempt(rw.empty_stop, counts.empty, max), wrap: false } };
        }
        counts.empty = 0;
        if (!hasText && ++counts.unexpected <= max) return { ok: true, result: { decision: "retry", keep_reply: true, text: fillAttempt(rw.unexpected_stop, counts.unexpected, max), wrap: false } };
        counts.unexpected = 0;
        return allow;
      }
      if (id === "omp_maintenance") {
        // blocking handoff past the threshold (speculative handoffs: not built for live, NOTES.md gap 6)
        const u = lastAnswer?.usage?.total_tokens ?? 0;
        const context = inp.context as Message[];
        if (u < threshold || context.length === 0) return allow;
        const request: Request = { system: String(inp.system), tools: inp.tools as Request["tools"], messages: [...context, { role: "user", text: String(mw.handoff_instruction) }] };
        const h = await send(wire.body(request, { toolChoice: "none" }), side());
        if (h.failure || !nonBlank(h.text)) return allow;
        const firstConversation = Math.max(0, context.findIndex((m) => !(m.role === "user" && m.parts)));
        const lastAssistant = context.findLastIndex((m) => m.role === "assistant");
        const messages: Obj[] = [{ role: "user", text: String(mw.handoff_frame).replace("{handoff}", h.text) }];
        for (let i = Math.max(lastAssistant, firstConversation); i < context.length && lastAssistant >= 0; i++) messages.push({ keep: i });
        wire.anchorFrom = wire.answers.length;
        return { ok: true, result: { decision: "replace_context", messages } };
      }
      if (id === "omp_title") {
        if ((inp.call?.args as Obj)?.op !== "init") return allow;
        const turns: (Turn | undefined)[] = (lastRequest?.messages ?? []).map((m) => m.role === "assistant" ? turnOf("assistant", m.text, m.reasoning ?? "")
          : m.role === "user" && !m.parts && m.text === task ? turnOf("user", m.text) : undefined);
        if (lastAnswer) turns.push(turnOf("assistant", lastAnswer.text, lastAnswer.reasoning));
        void titleBinding({ digest: replanTitleContext(turns) } as Json).then(() => {
          const t = parseTitle(lastTitle.text);
          return t ? cardBinding({ title: cardInput(t) } as Json) : undefined;
        }).catch(() => undefined); // in the background, as omp
        return allow;
      }
      if (id === "omp_stop") return allow;
      if (lengthCut) return { ok: true, result: String(rw.length_not_executed) };
      if (opt["no-tools"] !== undefined) return { ok: true, result: "Tools are disabled in this smoke test." };
      const r = runTool(id);
      if (id === "eval" && typeof (r as Obj)?.result === "string" && pythonGone((r as Obj).result)) pyGone = true;
      return r;
    },
  };
  return liveFinish(await run(harness, host), opt.log);
}

/** AGENTS.md / CLAUDE.md in the working directory as omp's project prompt lists them (live only; nested and
 * ancestor files, and the 5 s preparation deadline, not ported: NOTES.md gap 4). */
function contextFiles(cwd: string): string {
  const out: string[] = [];
  for (const name of ["AGENTS.md", "CLAUDE.md"]) {
    try { out.push(`<file path="${join(cwd, name)}">\n${readFileSync(join(cwd, name), "utf8").trimEnd()}\n</file>`); } catch { /* absent */ }
  }
  return out.join("\n");
}

await cli(process.argv.slice(2), {
  replay, live,
  usage: "usage: run.ts replay <recording.jsonl> [--report FILE] [--log FILE] [--window N] | run.ts live --task <text|@file> --base-url <url> [...]",
});
