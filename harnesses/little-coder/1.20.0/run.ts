// Bare runner for the little-coder 1.20.0 rebuild: harness.yaml on Fausth's TypeScript engine, pi 0.83's wire
// (wire.ts), little-coder's extensions and the Harbor adapter's shell proxy (tools.ts).
//
//   run.ts replay <recording.jsonl> [--world FILE] [--files FILE[.gz]] [--fs-diff FILE] [--context-window N]
//                 [--max-tokens N] [--report FILE] [--log FILE]
//   run.ts live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--container NAME]
//               [--files FILE[.gz]] [--context-window N] [--max-tokens N] [--log FILE] [--no-tools]
//
// replay checks token identity against a recording of little-coder by Mouseion's proxy: the copy gets the recorded
// answers and the tool results pi sent, and every request the copy builds is compared with the one pi sent (JSON,
// then bytes). --files is the controller image's file list (the write guard's existsSync; default: the run
// folder's), --fs-diff the container's `docker diff` after the run, --world the wrapper's world log: each recorded
// exec is formatted by the copy's proxy and compared with the tool result pi sent (and gives the session id).
// live runs a task for real; never on the homeserver (model-chosen commands), and --no-tools answers every call
// with a fixed text.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { gunzipSync } from "node:zlib";
import { execFile } from "node:child_process";
import { HostEnd, InfraFailure, run, type Host } from "#fausth/engine.js";
import type { Request } from "#fausth/render.js";
import type { Json } from "#fausth/values.js";
import { toolResult } from "#lib/chat.js";
import { main, task as taskText, writeLog } from "#lib/cli.js";
import { normalise, Tally } from "#lib/compare.js";
import { ALLOW, decision, loadHarness as load } from "#lib/harness.js";
import { baseHost } from "#lib/host.js";
import { finish as liveFinish, NO_ANSWER, post as httpPost, Retry } from "#lib/live.js";
import { incomplete, readLines, requests, summary, urlPath, type Line, type RequestLine } from "#lib/recording.js";
import { Calls, runRecorded } from "#lib/replay.js";
import { Report, token } from "#lib/verdict.js";
import {
  assess, correction, FileTree, FINALIZE_FOLLOW_UP, knowledgeBlock, loadKnowledge, overThinkingBudget, parserFollowUp,
  shellTool, shellWriteRefusal, ShellProxy, skillBlock, THINKING_FOLLOW_UP, truncatedCallText, type Exec,
  type ExecResult, type ToolCallLike,
} from "./tools.js";
import { abortedPrefix, answerChars, LcWire, parseStream, toFausth, usageTotal, type Answer, type WireConfig } from "./wire.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const RUN_FOLDER = join(HERE, "../../../runs/2026-12-10-little-coder-rec1");
/** The adapter's allowed tools (LITTLE_CODER_ALLOWED_TOOLS). */
const ALLOWED = new Set(["ShellSession", "ShellSessionCwd", "ShellSessionReset"]);
/** pi's cwd in the controller container (the wrapper's `-w /work`). */
const DEFAULT_CWD = "/work";
const MAX_TURNS = 40;
const WARN_REMAINING = 5;

type Obj = Record<string, unknown>;

/** pi 0.83's validator (ajv-style) messages for the cases its three tools can meet: not an object, a missing
 * required property, a property of the wrong type. */
function piReasons(schema: Obj | undefined, args: Json): string | null {
  if (!schema) return null;
  if (typeof args !== "object" || args === null || Array.isArray(args)) return "  - root: must be object";
  const out: string[] = [];
  const v = args as Obj;
  for (const name of (schema.required as string[] | undefined) ?? []) if (!(name in v)) out.push(`  - ${name}: must have required properties ${name}`);
  for (const [name, sub] of Object.entries((schema.properties as Record<string, Obj> | undefined) ?? {})) {
    if (!(name in v)) continue;
    const t = sub.type as string;
    const x = v[name];
    const ok = t === "integer" ? Number.isInteger(x) : t === "number" ? typeof x === "number" : t === "string" ? typeof x === "string" : true;
    if (!ok) out.push(`  - ${name}: must be ${t}`);
  }
  return out.length > 0 ? out.join("\n") : null;
}

/** pi-ai 0.83's coerceWithJsonSchema for flat object schemas: each declared property of a primitive type is
 * converted as its coercePrimitiveByType does (null → the type's zero, numeric strings → numbers, …). */
function coercePrimitive(value: unknown, type: string): unknown {
  switch (type) {
    case "number":
    case "integer": {
      if (value === null) return 0;
      if (typeof value === "string" && value.trim() !== "") {
        const n = Number(value);
        if (type === "number" ? Number.isFinite(n) : Number.isInteger(n)) return n;
      }
      if (typeof value === "boolean") return value ? 1 : 0;
      return value;
    }
    case "boolean":
      if (value === null) return false;
      if (value === "true" || value === 1) return true;
      if (value === "false" || value === 0) return false;
      return value;
    case "string":
      if (value === null) return "";
      if (typeof value === "number" || typeof value === "boolean") return String(value);
      return value;
    default: return value;
  }
}

function piCoerce(schema: Obj | undefined, args: Json): Json | null {
  if (!schema || typeof args !== "object" || args === null || Array.isArray(args)) return null;
  const out: Obj = { ...(args as Obj) };
  let changed = false;
  for (const [name, sub] of Object.entries((schema.properties as Record<string, Obj> | undefined) ?? {})) {
    if (!(name in out) || typeof sub.type !== "string") continue;
    const next = coercePrimitive(out[name], sub.type);
    if (next !== out[name]) { out[name] = next; changed = true; }
  }
  return changed ? (out as Json) : null;
}

/** The controller image's file list (plain or gzipped) with docker diff applied. */
function fileTree(path: string, diff?: string): FileTree {
  const raw = readFileSync(path);
  const tree = new FileTree((path.endsWith(".gz") ? gunzipSync(raw) : raw).toString("utf8"));
  if (diff) tree.applyDiff(readFileSync(diff, "utf8"));
  return tree;
}

/** little-coder's extensions and pi's loop between requests: the hooks' handlers. */
class Loop {
  private readonly knowledge = loadKnowledge(join(HERE, "skills"));
  private previous: ToolCallLike[] = [];
  private failures = 0;
  private steer: string | null = null;
  private readonly followUps: string[] = [];
  private truncated = false;
  readonly notes: string[] = [];

  constructor(readonly wire: LcWire, readonly system: string, readonly files: FileTree, readonly cwd: string,
    /** a declared tool's input schema */ readonly schemas: (tool: string) => Obj | undefined,
    /** the streamed body of the last answer (for thinking-budget's abort point) */ readonly lastBody: () => string) {}

  handle(id: string, input: Obj): { ok: true; result: Obj } | null {
    switch (id) {
      case "lc_knowledge": {
        const text = knowledgeBlock(this.knowledge, String(input.message ?? ""), this.system, ALLOWED);
        return text ? decision("add_context", { text, wrap: false }) : ALLOW;
      }
      case "lc_skills": {
        const text = skillBlock(String(input.message ?? ""), ALLOWED);
        return text ? decision("add_context", { text, wrap: false }) : ALLOW;
      }
      case "lc_turn_start": {
        // turn_start of request step+1: finalize-warn queues its follow-up at the 36th
        if (Number(input.step) + 1 === MAX_TURNS - WARN_REMAINING + 1) this.followUps.push(FINALIZE_FOLLOW_UP);
        // context-watchdog compacts mid-run at 80% of the window (getContextUsage at turn_start); not ported: say so
        const last = this.wire.answers.at(-1);
        const window = this.wire.cfg.contextWindow;
        if (last?.usage && window > 0 && usageTotal(last.usage) >= 0.8 * window)
          this.notes.push(`context-watchdog would compact here (usage ${usageTotal(last.usage)} of ${window}): not modelled`);
        if (this.steer === null) return ALLOW;
        const text = this.steer;
        this.steer = null;
        return decision("add_context", { text, wrap: false });
      }
      case "lc_truncated": {
        const call = input.call as { tool: string };
        return this.truncated ? decision("reject", { text: truncatedCallText(call.tool) }) : ALLOW;
      }
      case "lc_coerce": {
        // pi validates (and coerces) every call before any beforeToolCall; the model's text is resent as sent
        const call = input.call as { tool: string; args?: Json };
        const args = piCoerce(this.schemas(call.tool), call.args ?? null);
        return args === null ? ALLOW : decision("modify", { args, shown: "model" });
      }
      case "lc_write_guard": {
        // write-guard is a beforeToolCall: a pre_tool hook, so it sees only calls that passed the argument check
        const call = input.call as { tool: string; args?: Json };
        const cmd = (call.args as Obj).command;
        if (typeof cmd !== "string" || !cmd) return ALLOW;
        const text = shellWriteRefusal(cmd, this.cwd, this.files);
        if (text) this.notes.push(`write-guard refused: ${JSON.stringify(cmd.slice(0, 120))}`);
        return text ? decision("deny", { text, wrap: false }) : ALLOW;
      }
      case "lc_turn_end": return this.turnEnd(input);
      case "lc_stop": {
        if (this.steer !== null) {
          const text = this.steer;
          this.steer = null;
          return decision("continue", { text, wrap: false });
        }
        const next = this.followUps.shift();
        return next !== undefined ? decision("continue", { text: next, wrap: false }) : ALLOW;
      }
      default: return null;
    }
  }

  /** turn_end of one reply: thinking-budget's abort (it acted mid-stream), output-parser, quality-monitor. */
  private turnEnd(input: Obj): { ok: true; result: Obj } {
    const answer = this.wire.answers.at(-1)!;
    const context = (input.context as unknown[]) ?? [];
    const prefix = abortedPrefix(this.lastBody(), overThinkingBudget);
    if (prefix) {
      // pi drops the aborted reply from the wire but keeps it in its messages (its estimate counts it); the
      // follow-up was queued behind any earlier one, and agent.continue() delivers the oldest
      this.wire.answers.pop();
      this.wire.aborted.push({ at: context.length, tokens: Math.ceil(answerChars(prefix) / 4) });
      this.notes.push(`thinking budget: reply aborted at ${prefix.reasoning.length} reasoning chars`);
      if (prefix.toolCalls.length === 0) {
        const f = parserFollowUp(prefix.text);
        if (f) this.followUps.push(f);
      }
      this.followUps.push(THINKING_FOLLOW_UP);
      this.truncated = false;
      return decision("retry", { text: this.followUps.shift()!, wrap: false });
    }
    this.truncated = answer.stopReason === "length" && answer.toolCalls.length > 0;
    if (answer.toolCalls.length === 0) {
      const f = parserFollowUp(answer.text);
      if (f) this.followUps.push(f);
    }
    if (answer.stopReason === "error") return ALLOW;
    const calls = answer.toolCalls.map((c) => ({ name: c.name, input: c.args }));
    const verdict = assess(answer.text, calls, this.previous);
    this.previous = calls;
    if (verdict === null) {
      this.failures = 0;
      return ALLOW;
    }
    this.failures++;
    if (this.failures > 2) return ALLOW; // quality-monitor backs off after two corrections in a row
    this.steer = correction(verdict);
    return ALLOW;
  }
}

function loadHarness(cwd: string) {
  return load(join(HERE, "harness.yaml"), { CWD: cwd });
}

function hostCommon(harness: ReturnType<typeof loadHarness>) {
  return { reasons: (tool: string, args: Json) => piReasons(harness.tools?.[tool]?.input as Obj | undefined, args) };
}

// ---------- live ----------

/** Harbor's environment.exec stand-in: `docker exec <container> bash -c` (the task container). */
function dockerExec(container: string): Exec {
  return (command, timeoutSec) => new Promise<ExecResult>((resolve) => {
    execFile("docker", ["exec", container, "bash", "-c", command], { timeout: timeoutSec * 1000, maxBuffer: 64 << 20 }, (err, stdout, stderr) => {
      if (err && (err as { killed?: boolean }).killed) return resolve({ error: "timeout" });
      resolve({ stdout, stderr, return_code: err ? Number((err as { code?: number }).code ?? 1) : 0 });
    });
  });
}

async function live(opt: Record<string, string>): Promise<number> {
  const instruction = taskText(opt.task);
  if (!instruction || !opt["base-url"] || !opt.model) throw new Error("live needs --task, --base-url and --model");
  if (opt["no-tools"] === undefined && !opt.container) throw new Error("live needs --container (the task container) or --no-tools");
  const cfg: WireConfig = {
    model: opt.model, effort: "medium", temperature: 0.3,
    contextWindow: Number(opt["context-window"] ?? 32768), maxTokens: Number(opt["max-tokens"] ?? 4096),
  };
  const key = process.env[opt["key-env"] ?? "LLAMACPP_API_KEY"] ?? "";
  const url = `${opt["base-url"].replace(/\/+$/, "")}/chat/completions`;
  const wire = new LcWire(cfg);
  const harness = loadHarness(DEFAULT_CWD);
  let lastBody = "";
  const loop = new Loop(wire, String(harness.prompt ?? ""), fileTree(opt.files ?? join(RUN_FOLDER, "controller-fs.txt.gz")), DEFAULT_CWD, (t) => harness.tools?.[t]?.input as Obj | undefined, () => lastBody);
  const sessionId = `hb-${Array.from({ length: 10 }, () => Math.floor(Math.random() * 16).toString(16)).join("")}`;
  const proxy = new ShellProxy(opt.container ? dockerExec(opt.container) : async () => ({ error: "no container" }),
    () => `__LC_END_${Array.from({ length: 8 }, () => Math.floor(Math.random() * 16).toString(16)).join("")}__`);
  // pi-ai's OpenAI SDK retries (2) plus pi's own retry setting (2); the bare runner: three more tries, 2 s doubling
  const retry = new Retry({ tries: 4, statuses: [NO_ANSWER, 408, 409, 429, ...Array.from({ length: 100 }, (_, i) => 500 + i)], wait: (n) => 2000 * 2 ** n });
  let aborted = false;
  const host: Host = {
    ...baseHost(adapterPrompt(instruction)),
    ...hostCommon(harness),
    async model(request: Request) {
      // the adapter ends the trial at the first agent_end: after a thinking-budget abort no request follows
      if (aborted) throw new HostEnd("the adapter ended the trial at agent_end (thinking budget)");
      const res = await httpPost(url, JSON.stringify(wire.body(request)), { "Content-Type": "application/json", Authorization: `Bearer ${key}` }, { retry });
      if (res.status < 200 || res.status >= 300) throw new InfraFailure(res.status === NO_ANSWER ? res.text : `HTTP ${res.status}: ${res.text.slice(0, 300)}`);
      lastBody = res.text;
      const answer = parseStream(res.text);
      wire.answers.push(answer);
      return toFausth(answer);
    },
    async call(id: string, input: Json) {
      const bound = loop.handle(id, input as Obj);
      if (bound) {
        if (id === "lc_turn_end" && bound.result.decision === "retry") aborted = true;
        return bound;
      }
      if (opt["no-tools"] !== undefined) return { ok: true, result: "Tools are disabled in this smoke test." };
      return { ok: true, result: await shellTool(id, input as Obj, proxy, sessionId) };
    },
  };
  const log = await run(harness, host);
  return liveFinish(log, opt.log);
}

/** The adapter's prompt around the task (little_coder_agent.py). */
export function adapterPrompt(instruction: string): string {
  return "You are solving a Terminal-Bench 2.0 task inside a Linux container.\n"
    + "The ONLY way to interact with the container is the ShellSession tool; its cwd persists between calls (tracked by the adapter).\n"
    + "Default working directory is /app.\n"
    + "File tools like Read/Write/Edit are NOT available — use shell commands (cat, sed -i, heredoc 'cat > file <<EOF') through ShellSession instead.\n\n"
    + `TASK:\n${instruction}\n\n`
    + "When the task is complete, stop calling tools and say 'done'.";
}

// ---------- replay ----------

type Call = RequestLine & { response: string; incomplete: boolean };

interface World { sessionId: string | null; execs: Obj[] }

function readWorld(path: string): World {
  const out: World = { sessionId: null, execs: [] };
  for (const line of readFileSync(path, "utf8").split("\n")) {
    if (!line.trim()) continue;
    const e = JSON.parse(line) as Obj;
    if (typeof e.session_id === "string") out.sessionId = e.session_id;
    else if (typeof e.command === "string") out.execs.push(e);
  }
  return out;
}

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const lines = readLines(path);
  const chat = requests(lines, { suffix: "/chat/completions" });
  const all: Call[] = chat.map((e) => ({ ...e, response: String(e.resp_text ?? ""), incomplete: incomplete(e) }));
  // pi resends a failed request (pi-ai's SDK retries, pi's retry setting); keep the answered calls, note the rest
  const calls = all.filter((c) => Number(c.status) === 200);
  const notes: string[] = [];
  const compared = new Set(chat.map((e) => e.seq));
  for (const e of lines) if (!compared.has(e.seq)) notes.push(`not compared: ${summary(e)}`);
  notes.push(...all.filter((c) => Number(c.status) !== 200).map((c) => `seq ${c.seq}: HTTP ${c.status}, sent again`));
  notes.push(...calls.filter((c) => c.incomplete).map((c) => `seq ${c.seq}: the answer broke off (pi never got all of it)`));
  if (calls.length === 0) throw new Error("no answered /chat/completions calls in the recording");

  const first = calls[0]!.body as { model: string; messages: { role: string; content: unknown }[]; reasoning_effort?: string; temperature?: number; max_completion_tokens?: number };
  const system = String(first.messages[0]?.content ?? "");
  const cwd = /\nCurrent working directory: ([^\n]*)$/.exec(system)?.[1] ?? DEFAULT_CWD;
  const userMsg = first.messages.find((m) => m.role === "user");
  const prompt = Array.isArray(userMsg?.content)
    ? (userMsg!.content as { type: string; text?: string }[]).filter((p) => p.type === "text").map((p) => p.text).join("")
    : String(userMsg?.content ?? "");
  const cfg: WireConfig = {
    model: first.model, effort: first.reasoning_effort ?? null, temperature: first.temperature ?? null,
    contextWindow: Number(opt["context-window"] ?? 32768), maxTokens: Number(opt["max-tokens"] ?? 4096),
  };
  const wire = new LcWire(cfg);
  const world = opt.world ? readWorld(opt.world) : null;
  const files = fileTree(opt.files ?? join(RUN_FOLDER, "controller-fs.txt.gz"), opt["fs-diff"]);
  const rep = new Report(
    `recording: ${path}`,
    `calls: ${calls.length} (${all.length - calls.length} failed and sent again)`,
    `context window ${cfg.contextWindow}, max tokens ${cfg.maxTokens}, cwd ${cwd}`,
    ...notes,
  );
  const report = rep.lines;
  const tally = new Tally("little-coder", report);
  let k = 0;
  let lastBody = "";
  let stopNote = "";
  let missingToolResult = false;
  const fail = (msg: string) => { stopNote = msg; return new InfraFailure(msg); };
  const end = (msg: string) => { stopNote = msg; return new HostEnd(msg); };
  const pending = new Calls<Answer["toolCalls"][number]>({ same: (c, args) => JSON.stringify(normalise(c.args)) === JSON.stringify(normalise(args))
    // a call lc_coerce converted runs with the converted arguments
    || JSON.stringify(normalise(piCoerce(harness.tools?.[c.name]?.input as Obj | undefined, c.args as Json) ?? c.args)) === JSON.stringify(normalise(args)) });
  const harness = loadHarness(cwd);
  const loop = new Loop(wire, String(harness.prompt ?? ""), files, cwd, (t) => harness.tools?.[t]?.input as Obj | undefined, () => lastBody);

  // The world log: the copy's proxy formats each recorded exec, the result must be the one pi sent.
  const proxy = new ShellProxy(async () => ({ error: "replay" }), () => "");
  let execIndex = 0;
  let worldChecked = 0;
  const checkWorld = (tool: string, args: Obj, recorded: string): void => {
    if (!world) return;
    if (tool === "ShellSessionReset") {
      proxy.reset();
      const want = `Session '${world.sessionId}' unstuck and reinitialized.`;
      if (recorded !== want) tally.problem(`world: ShellSessionReset's text differs (${JSON.stringify(recorded)})`);
      else worldChecked++;
      return;
    }
    if (tool === "ShellSession" && !String(args.command ?? "").trim()) return; // the extension's own error
    const e = world.execs[execIndex++];
    if (!e) {
      tally.problem(`world: no recorded exec for a ${tool} call`);
      return;
    }
    const sentinel = /printf '\\n(__LC_END_[0-9a-f]+__):%d:'/.exec(String(e.command))?.[1] ?? "";
    const expectCmd = proxy.wrap(tool === "ShellSessionCwd" ? "pwd" : String(args.command ?? "").trim(), sentinel);
    if (expectCmd !== e.command) tally.problem(`world: exec ${execIndex}: the copy's wrapped command differs`);
    const r: ExecResult = typeof e.exception === "string"
      ? { error: e.exception === "TimeoutError" ? "timeout" : String(e.message ?? "") }
      : { stdout: (e.stdout as string | null) ?? null, stderr: (e.stderr as string | null) ?? null, return_code: (e.return_code as number | null) ?? null };
    const mine = proxy.finish(r, sentinel);
    if (mine !== recorded) tally.problem(`world: exec ${execIndex}: the copy's result text differs from pi's (${JSON.stringify(mine.slice(-120))} vs ${JSON.stringify(recorded.slice(-120))})`);
    else worldChecked++;
  };

  const host: Host = {
    ...baseHost(prompt),
    ...hostCommon(harness),
    async model(request: Request) {
      const mine = wire.body(request);
      const call = calls[k];
      if (!call) throw end(`the copy would send request ${k + 1}; pi sent ${calls.length} (the adapter ended the trial at agent_end)`);
      tally.compare(`request ${k + 1} (seq ${call.seq})`, mine, JSON.stringify(mine), call.body, call.req_text);
      k++;
      if (call.incomplete && !abortedPrefix(call.response, overThinkingBudget)) throw end(`pi's run ended during request ${k} (seq ${call.seq})`);
      lastBody = call.response;
      const answer = parseStream(call.response);
      wire.answers.push(answer);
      pending.reply(answer.toolCalls);
      return toFausth(answer);
    },
    async call(id: string, input: Json) {
      const bound = loop.handle(id, input as Obj);
      if (bound) {
        report.push(...loop.notes.splice(0));
        return bound;
      }
      const c = pending.take(id, input);
      if (!c) throw fail(`no recorded call of ${id} with these arguments`);
      const msg = toolResult(calls[k]?.body, c.id);
      if (msg === undefined) {
        missingToolResult = true;
        throw end(`the recording has no tool result for ${c.id}: pi's run ended before its next request`);
      }
      checkWorld(id, input as Obj, String(msg));
      return { ok: true, result: String(msg) };
    },
  };

  const ended = await runRecorded(() => run(harness, host), tally, () => stopNote);
  report.push(...loop.notes.splice(0));
  if (k < calls.length) tally.problem(`the copy stopped after ${k} requests; pi sent ${calls.length}`);
  if (world) report.push(`world: ${worldChecked} tool result(s) rebuilt from the recorded execs${execIndex < world.execs.length ? `; ${world.execs.length - execIndex} exec(s) after the last compared request` : ""}`);
  void missingToolResult;
  writeLog(opt.log, ended.log);
  rep.add(token(tally.problems, true, tally.sameBytes, k));
  return rep.finish(tally.problems === 0, opt.report);
}

void urlPath;
void ({} as Line);

await main(process.argv.slice(2), {
  replay, live,
  usage: "usage: run.ts replay <recording.jsonl> [--world FILE] [--files FILE] [...] | run.ts live --task <text|@file> --base-url <url> --model <id> [...]",
});
