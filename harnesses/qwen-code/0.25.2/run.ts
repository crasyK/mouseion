// Bare runner for the Qwen Code 0.25.2 rebuild: harness.yaml (+ extraction.yaml) on Fausth's TypeScript engine,
// Qwen's Chat Completions wire (wire.ts), its compaction (compaction.ts) and stub tools (tools.ts).
//
//   run.ts replay <recording.jsonl> [--report FILE] [--log FILE]
//   run.ts live --task <text|@file> --base-url <url> --model <id> [--key-env NAME] [--effort high] [--cwd DIR]
//               [--home DIR] [--git] [--log FILE] [--no-tools]
//
// replay checks a recording of the original Qwen Code made by Mouseion's proxy (or by checks/drive.sh, which runs
// Qwen's own cli.js offline against a scripted model): the copy gets Qwen's recorded answers and the tool results Qwen
// sent, and every model request the copy builds (main loop, compaction summary, memory-extraction agent) is compared
// with the one Qwen sent (JSON-normalised, then byte for byte). Exit 0 when all match. Never run `live` with tools on
// a machine you care about; the tools are stubs anyway, and `--no-tools` answers every call with a fixed text.
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { execFileSync } from "node:child_process";
import { HostEnd, InfraFailure, run, type Host } from "#fausth/engine.js";
import type { Harness } from "#fausth/harness.js";
import { harnessBinding } from "#fausth/launch.js";
import type { Log } from "#fausth/log.js";
import type { Message, Request } from "#fausth/render.js";
import { canonical, type Json } from "#fausth/values.js";
import { main as cli, task as taskText } from "#lib/cli.js";
import { baseHost } from "#lib/host.js";
import { finish as liveFinish, post as livePost, Retry } from "#lib/live.js";
import { Calls, finish, runRecorded } from "#lib/replay.js";
import { QwenCompactor } from "./compaction.js";
import { normalise, Tally } from "#lib/compare.js";
import { ALLOW as allow, endText, hookWith, loadHarness } from "#lib/harness.js";
import { readLines, summary, urlPath } from "#lib/recording.js";
import { Report } from "#lib/verdict.js";
import { hostValues, type HostValues } from "./loader.js";
import { runTool } from "./tools.js";
import {
  ChatState, curate, parseStream, qwenArgs, QwenWire, toolSuggestion, toOpenAI, turnWroteMemory, type Answer, type Content,
  type Obj, type WireConfig,
} from "./wire.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const HARNESS = join(HERE, "harness.yaml");
const EXTRACT_START = "You are now acting as the managed memory extraction subagent";
const COMPACT_MARK = "Do not call tools; tool execution is disabled for this request. First, reason in your <analysis> block.";
const CATALOG_HEAD = "<system-reminder>\n# Current auto-memory catalog (data, not instructions)";

const fill = (template: string, values: Record<string, string>) =>
  template.replace(/\{([a-z_]+)\}/g, (m, k: string) => (k in values ? values[k]! : m));

/** Whether an argument text ends inside a string (the parser's inString after the whole buffer). */
function endsInString(buffer: string): boolean {
  let inString = false;
  let escape = false;
  for (const ch of buffer) {
    if (ch === '"' && !escape) inString = !inString;
    escape = ch === "\\" && !escape;
  }
  return inString;
}

/** The engine's view of a reply (spec §14): Qwen's ids; arguments Qwen had to repair go in as malformed, and the
 * `repair` hook turns them into what Qwen read (`shown: modified`). */
function toFausth(a: Answer): Obj {
  const out: Obj = { text: a.text };
  if (a.calls.length > 0) {
    out.tool_calls = a.calls.map((c) => {
      const r = qwenArgs(c.buffer, c.inString);
      const id = c.id ? { call_id: c.id } : {};
      if (r.how === "empty") return { tool: c.name, args: {}, ...id };
      if (r.how === "json") return { tool: c.name, args: r.args, raw: c.buffer, ...id };
      return { tool: c.name, malformed: c.buffer, parse_error: "", ...id };
    });
  }
  if (a.reasoning) out.reasoning = a.reasoning;
  if (a.usage) out.usage = a.usage;
  if (a.finish) out.finish = a.finish;
  return out;
}

/** What the session-context binding needs from the machine (live) or the recording (replay). */
interface Env {
  values: HostValues;
  date: string;
  folderStructure: string;
  gitSnapshot: string | null;
  /** The two MEMORY.md bodies for the catalog, just before a request (null: empty). */
  indexes(): { user: string | null; project: string | null };
  /** The restored-file blocks for these paths (compaction). */
  restored(paths: string[]): string[];
  /** The extraction task's existing-memory summaries and keyword vocabulary when memory files exist (live: not
   * ported, the empty texts; replay: from the recorded task). */
  existingMemory?(): { summaries: string; vocabulary: string } | null;
}

interface Bindings { wire: QwenWire; main: ChatState; harness: Harness; env: Env; compactor: QwenCompactor }

/** The host values the context hook's `with` strings name, filled when it fires (Fausth 0.7.2, §2.1): the run's,
 * Qwen's long date, the folder listing and the git snapshot (empty when there is none: the binding leaves it out). */
function contextValues(env: Pick<Env, "values" | "date" | "folderStructure" | "gitSnapshot">): HostValues {
  return { ...env.values, DATE_LONG: env.date, FOLDER_STRUCTURE: env.folderStructure, GIT_SNAPSHOT: env.gitSnapshot ?? "" } as HostValues;
}

/** Hook bindings shared by replay and live (the extraction launch is wired by each). */
function hookCall(b: Bindings, chat: ChatState, id: string, input: Json, harness: Harness): Obj | undefined {
  const i = input as Obj;
  if (id === "qwen_context") {
    const w = i.with as Record<string, string>;
    // the engine has filled the host values in `with` (DATE_LONG, CWD, FOLDER_STRUCTURE, GIT_SNAPSHOT: Fausth 0.7.2, §2.1)
    const initial = [w.skills!, w.environment!, ...(b.env.gitSnapshot !== null ? [w.git_snapshot!] : []), w.deferred_tools!];
    const parts = [...initial, w.date_reminder!, String(i.message)];
    const text = parts.join("\n\n");
    b.wire.firstParts.set(text, parts);
    for (const p of initial) b.wire.initialParts.add(p);
    return { ok: true, result: { decision: "replace", text } };
  }
  if (id === "qwen_memory_catalog") {
    const w = i.with as Record<string, string>;
    const { user, project } = b.env.indexes();
    const v = b.env.values;
    b.wire.catalog = fill(w.catalog!, {
      user_index_path: `${v.HOME}/.qwen/memories/MEMORY.md`, user_index: user ?? w.empty_index!,
      project_index_path: `${v.HOME}/.qwen/projects/${v.CWD_SLUG}/memory/MEMORY.md`, project_index: project ?? w.empty_index!,
    });
    return allow;
  }
  if (id === "qwen_reply_check") return { ok: true, result: replyCheck(b.wire, chat, i, harness) };
  if (id === "qwen_extraction_nudge") {
    const reply = i.reply as Obj;
    if ((reply.tool_calls as unknown[]).length === 0 && !String(reply.text ?? "").trim())
      return { ok: true, result: { decision: "retry", keep_reply: true, text: String((i.with as Obj).text), wrap: false } };
    return allow;
  }
  if (id === "qwen_repair") {
    const c = i.call as Obj;
    if (typeof c.malformed !== "string") return allow;
    return { ok: true, result: { decision: "modify", args: qwenArgs(c.malformed, endsInString(c.malformed)).args, shown: "modified" } };
  }
  return undefined;
}

/** Qwen's checks of a reply (llm-chat.ts: InvalidStreamError and the MAX_TOKENS escalation), as a post_response
 * decision. Unknown tool names get their suggestion noted for the wire. */
function replyCheck(wire: QwenWire, chat: ChatState, input: Obj, harness: Harness): Obj {
  const a = chat.last!;
  const send = chat.send!;
  const w = input.with as Obj;
  const reply = input.reply as Obj;
  const calls = reply.tool_calls as { call_id: string; tool: string }[];
  if (a.notPorted) return { decision: "end", text: `not ported: ${a.notPorted}` };
  const finish = (a.finish ?? "").toLowerCase();
  if (finish === "length" || finish === "max_tokens") {
    if (!send.escalated) {
      const raised = wire.escalation(send, Number(w.escalated_ceiling));
      if (raised !== null) {
        send.escalated = true;
        send.maxTokens = raised;
        chat.retry = "escalate";
        return { decision: "retry" };
      }
    }
    return { decision: "end", text: "not ported: a reply cut at the output limit after the escalation (Qwen's recovery turns)" };
  }
  if (calls.length > 0) return { decision: "allow" };
  const context = input.context as Message[];
  const continuation = context.at(-1)?.role === "tool";
  let kind: string | null = null;
  if (!a.finish) kind = "NO_FINISH_REASON";
  else if (continuation && !a.text) kind = "NO_TOOL_RESULT_PROGRESS";
  else if (!a.text && !a.reasoning) kind = "NO_RESPONSE_TEXT";
  if (!kind) return { decision: "allow" };
  if (send.invalidRetries < Number(w.invalid_stream_retries)) {
    send.invalidRetries += 1;
    chat.retry = "same";
    return { decision: "retry" };
  }
  if (kind === "NO_TOOL_RESULT_PROGRESS" && finish === "stop") return { decision: "allow" };
  return { decision: "end", text: `Qwen gives up: ${kind} after ${send.invalidRetries} retries` };
}

/** The model call of one chat: a new send gets its output budget; a retry reuses the send's. */
function prepare(wire: QwenWire, chat: ChatState, contents: Content[]): number {
  if (chat.retry && chat.send) {
    chat.retry = undefined;
    return chat.send.maxTokens;
  }
  chat.retry = undefined;
  chat.send = wire.budget(chat.tokens, contents);
  return chat.send.maxTokens;
}

/** The extraction agent's request: the inherited history, then its own conversation (task first). */
function extractionBody(wire: QwenWire, chat: ChatState, request: Request): Obj {
  const contents = wire.contents(request.messages);
  const maxTokens = prepare(wire, chat, contents);
  return wire.wrap(request, toOpenAI(request.system, curate(contents)), maxTokens);
}

function extractionTask(w: Obj, env: Env): string {
  const v = env.values;
  const existing = env.existingMemory?.();
  return fill(String(w.task), {
    user_root: `${v.HOME}/.qwen/memories`, project_root: `${v.HOME}/.qwen/projects/${v.CWD_SLUG}/memory`, date: env.date,
    summaries: existing?.summaries ?? String(w.summaries_empty), vocabulary: existing?.vocabulary ?? String(w.vocabulary_empty),
  });
}

// ---------- live ----------

function liveEnv(cwd: string, home: string, git: boolean): Env {
  const now = new Date();
  const date = now.toLocaleDateString("en-US", { weekday: "long", year: "numeric", month: "long", day: "numeric" });
  const values = hostValues(cwd, home, git);
  const read = (p: string) => (existsSync(p) ? readFileSync(p, "utf8").trim() || null : null);
  let gitSnapshot: string | null = null;
  if (git) {
    const g = (...a: string[]) => { try { return execFileSync("git", a, { cwd, encoding: "utf8" }).trim(); } catch { return ""; } };
    const status = g("status", "--short");
    gitSnapshot = [`git: Current branch: ${g("branch", "--show-current")}`, "git: Status:", ...(status ? status.split("\n").map((l) => `git: ${l}`) : ["git: (clean)"]),
      "git: Recent commits:", ...g("log", "--oneline", "-n", "3").split("\n").filter(Boolean).map((l) => `git: ${l}`)].join("\n");
  }
  return {
    values, date, gitSnapshot,
    folderStructure: folderStructure(cwd),
    indexes: () => ({ user: read(join(home, ".qwen", "memories", "MEMORY.md")), project: read(join(home, ".qwen", "projects", values.CWD_SLUG, "memory", "MEMORY.md")) }),
    restored: (paths) => paths.flatMap((p) => {
      try {
        if (statSync(p).size > 5000 * 4 * 4) return [];
        const content = readFileSync(p, "utf8");
        const fence = "`".repeat(Math.max(3, (content.match(/`+/g) ?? []).reduce((m, s) => Math.max(m, s.length + 1), 0)));
        return [`Recently accessed file (full current content embedded):\n\n## ${p.replace(/[\r\n\t]/g, "")}\n\n${fence}\n${content}\n${fence}`];
      } catch { return []; }
    }),
  };
}

/** Gemini CLI's folder listing, simplified (live only; replay reads Qwen's from the recording): up to 20 entries,
 * breadth first, folders first, `.git` and `node_modules` not opened. Not checked against Qwen. */
function folderStructure(root: string): string {
  const lines = [`${root}/`];
  let count = 0;
  const walk = (dir: string, prefix: string) => {
    let names: string[] = [];
    try { names = readdirSync(dir).sort(); } catch { return; }
    names.forEach((n, idx) => {
      if (count >= 20) return;
      count++;
      const last = idx === names.length - 1;
      const full = join(dir, n);
      let isDir = false;
      try { isDir = statSync(full).isDirectory(); } catch { /* skip */ }
      const skip = n === ".git" || n === "node_modules";
      lines.push(`${prefix}${last ? "└───" : "├───"}${n}${isDir ? (skip ? "/..." : "/") : ""}`);
      if (isDir && !skip) walk(full, prefix + (last ? "    " : "│   "));
    });
  };
  walk(root, "");
  return lines.join("\n");
}

async function live(opt: Record<string, string>): Promise<number> {
  const task = taskText(opt.task);
  if (!task || !opt["base-url"] || !opt.model) throw new Error("live needs --task, --base-url and --model");
  const cwd = opt.cwd ?? process.cwd();
  const home = opt.home ?? process.env.HOME ?? "/root";
  const env = liveEnv(cwd, home, opt.git !== undefined);
  const cfg: WireConfig = { model: opt.model, sampling: opt.effort ? { reasoning_effort: opt.effort } : {}, window: 200_000, ceiling: 32_000 };
  const wire = new QwenWire(cfg);
  const main = new ChatState();
  const key = process.env[opt["key-env"] ?? "OPENAI_API_KEY"] ?? "";
  const url = `${opt["base-url"].replace(/\/+$/, "")}/chat/completions`;
  const headers = { "content-type": "application/json", accept: "application/json", authorization: `Bearer ${key}`, "user-agent": "QwenCode/0.25.2 (linux; x64)" };
  const retry = new Retry({ tries: 7, statuses: [429, ...Array.from({ length: 100 }, (_, i) => 500 + i)], wait: (n) => Math.min(30_000, 1500 * 2 ** n) });
  const post = async (payload: Obj): Promise<{ status: number; answer: Answer }> => {
    const res = await livePost(url, JSON.stringify(payload), headers, { retry });
    if (res.status === 200) return { status: 200, answer: parseStream(res.text) };
    throw new InfraFailure(`HTTP ${res.status}`);
  };
  const harness = loadHarness(HARNESS, { ...contextValues(env) });
  const compactor = new QwenCompactor(wire, main, async (body) => (await post(body)).answer, env.restored, cwd);
  const b: Bindings = { wire, main, harness, env, compactor };
  const extraction = (input: Json) => {
    const w = (input as Obj).with as Obj;
    const chat = new ChatState();
    const ext: Host = {
      ...baseHost(null),
      async model(request: Request) {
        const { answer } = await post(extractionBody(wire, chat, request));
        chat.last = answer;
        chat.tokens.fromUsage(answer.usage);
        return toFausth(answer);
      },
      async call(id: string, i: Json) {
        const handled = hookCall(b, chat, id, i, extHarness(input));
        if (handled) return handled;
        return opt["no-tools"] !== undefined ? { ok: true, result: "Tools are disabled in this smoke test." } : runTool(id, i);
      },
    };
    return harnessBinding(ext, () => extractionTask(w, env), {
      values: env.values as unknown as Record<string, string>, answer: () => allow, history: harness.handlers!.qwen_memory_extraction!.history,
    })(input);
  };
  const host: Host = {
    ...baseHost(task, () => ({ ...contextValues(env) })),
    hostText: suggestion(harness),
    tokens: (input) => compactor.count(input as never),
    async model(request: Request) {
      const maxTokens = prepare(wire, main, wire.contents(request.messages));
      const { answer } = await post(wire.body(request, maxTokens));
      main.last = answer;
      main.tokens.fromUsage(answer.usage);
      return toFausth(answer);
    },
    async call(id: string, input: Json) {
      if (id === "qwen_compact") return { ok: true, result: await compactor.handle(input as never) };
      if (id === "qwen_memory_extraction") {
        if (skipsExtraction(wire, (input as Obj).context as Message[], env.values)) return allow;
        await extraction(input).catch(() => undefined); // Qwen swallows the agent's failures
        return allow;
      }
      const handled = hookCall(b, main, id, input, harness);
      if (handled) return handled;
      const r = opt["no-tools"] !== undefined ? { ok: true as const, result: "Tools are disabled in this smoke test." } : await runTool(id, input);
      return r;
    },
  };
  return liveFinish(await run(harness, host), opt.log);
}

/** The host's part of the unknown-tool text (`{host}`): Qwen's suggestion over its whole registry. */
function suggestion(harness: Harness): (text: string, tool: string) => string | null {
  const registry = hookWith(harness, "reply-check").registry as string[];
  return (text, tool) => (text === "unknown_tool" ? toolSuggestion(tool, registry) : null);
}

/** Whether Qwen skips the extraction: the main agent wrote memory itself in this turn. */
function skipsExtraction(wire: QwenWire, context: Message[], v: HostValues): boolean {
  return turnWroteMemory(wire.contents(context), [`${v.HOME}/.qwen/memories`, `${v.HOME}/.qwen/projects/${v.CWD_SLUG}/memory`], v.CWD);
}

/** The extraction harness as the memory-extraction hook hands it (for its tool list). */
function extHarness(input: Json): Harness {
  return ((input as Obj).with as Obj).harness as Harness;
}

// ---------- replay ----------

interface Call { seq: number; status: number; raw: string; request: Obj; answer: Answer }

function readRecording(path: string): { main: Call[]; compact: Call[]; extract: Call[]; other: Obj[] } {
  const main: Call[] = [];
  const compact: Call[] = [];
  const extract: Call[] = [];
  const other: Obj[] = [];
  for (const e of readLines(path) as Obj[]) {
    if (e.method === "POST" && urlPath(e) === "/v1/chat/completions" && typeof e.req_text === "string") {
      const request = JSON.parse(e.req_text) as Obj;
      const c: Call = { seq: e.seq, status: e.status, raw: e.req_text, request, answer: parseStream(e.status === 200 ? String(e.resp_text ?? "") : "") };
      const sys = String(request.messages?.[0]?.content ?? "");
      const last = request.messages?.at(-1);
      const lastText = Array.isArray(last?.content) ? last.content.map((p: Obj) => p.text ?? "").join("") : String(last?.content ?? "");
      if (sys.startsWith(EXTRACT_START)) extract.push(c);
      else if (last?.role === "user" && lastText.includes(COMPACT_MARK)) compact.push(c);
      else main.push(c);
    } else other.push(e);
  }
  return { main, compact, extract, other };
}

const partsOf = (m: Obj | undefined): string[] => (Array.isArray(m?.content) ? m!.content.map((p: Obj) => String(p.text ?? "")) : []);

/** The first request's facts: cwd, home, date, folder listing, git snapshot, task. */
function recordedEnv(first: Obj): { env: Omit<Env, "indexes" | "restored">; task: string } {
  const parts = partsOf(first.messages[1]);
  const envPart = parts.find((p) => p.startsWith("<system-reminder>\nThis is the Qwen Code. We are setting up the context"));
  if (!envPart) throw new Error("the first request has no session-context part (another Qwen, or not a headless run?)");
  const cwd = /\nI'm currently working in the directory: ([^\n]*)\n/.exec(envPart)?.[1];
  const date = /\nToday's date is ([^\n]*)\.\n/.exec(envPart)?.[1];
  const folder = envPart.split("Showing up to 20 items:\n\n", 2)[1]?.replace(/\n<\/system-reminder>$/, "");
  const catalog = parts.find((p) => p.startsWith(CATALOG_HEAD)) ?? "";
  const home = /\n## ([^\n]*)\/\.qwen\/memories\/MEMORY\.md\n/.exec(catalog)?.[1];
  if (!cwd || !date || folder === undefined || !home) throw new Error("can't read cwd, date, folder listing or home from the first request");
  const gitPart = parts.find((p) => p.startsWith("<system-reminder>\nGit snapshot at conversation start."));
  const gitSnapshot = gitPart ? gitPart.split("```text\n", 2)[1]!.replace(/\n```\n<\/system-reminder>$/, "") : null;
  const reminderIdx = parts.findIndex((p) => p.startsWith("<system-reminder>\nThe current date is: "));
  const task = parts[reminderIdx + 1];
  if (reminderIdx < 0 || task === undefined) throw new Error("can't find the task in the first request");
  return { env: { values: hostValues(cwd, home, gitPart !== undefined), date, folderStructure: folder, gitSnapshot }, task };
}

/** The two index bodies of a recorded catalog (null: the empty sentence). */
function catalogIndexes(catalog: string, values: HostValues, empty: string): { user: string | null; project: string | null } {
  const u = `## ${values.HOME}/.qwen/memories/MEMORY.md\n\n`;
  const p = `\n\n## ${values.HOME}/.qwen/projects/${values.CWD_SLUG}/memory/MEMORY.md\n\n`;
  const i = catalog.indexOf(u);
  const j = catalog.indexOf(p);
  if (i < 0 || j < 0 || !catalog.endsWith("\n</system-reminder>")) return { user: null, project: null };
  const user = catalog.slice(i + u.length, j);
  const project = catalog.slice(j + p.length, -"\n</system-reminder>".length);
  return { user: user === empty ? null : user, project: project === empty ? null : project };
}

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const { main, compact, extract, other } = readRecording(path);
  if (main.length === 0) throw new Error("no main /chat/completions requests in the recording");
  const first = main[0]!.request;
  const { env: base, task } = recordedEnv(first);
  const sampling: Obj = {};
  for (const k of Object.keys(first)) if (!["model", "messages", "max_tokens", "stream", "stream_options", "tools"].includes(k)) sampling[k] = first[k];
  const cfg: WireConfig = { model: first.model, sampling, window: 200_000, ceiling: 32_000 };
  const wire = new QwenWire(cfg);
  const mainChat = new ChatState();
  const harness = loadHarness(HARNESS, { ...contextValues(base) });
  const rep = new Report(
    `recording: ${path}`,
    `requests: ${main.length + compact.length + extract.length + other.length} (main ${main.length}, compaction ${compact.length}, extraction ${extract.length}, other ${other.length})`,
    `host values: ${JSON.stringify({ ...base.values, DATE: base.date, git: base.gitSnapshot !== null })}`,
  );
  const report = rep.lines;
  const tally = new Tally("Qwen", report, 140);
  let stopNote = "";
  let missing = false;
  const fail = (msg: string) => { stopNote = msg; return new InfraFailure(msg); };
  const end = (msg: string) => { stopNote = msg; return new HostEnd(msg); };
  const failed = (c: Call) => c.status !== 200;

  const compare = (mine: Obj, call: Call, label: string) =>
    tally.compare(`${label} (seq ${call.seq})`, mine, JSON.stringify(mine), call.request, call.raw, { note: call.status !== 200 ? ` [HTTP ${call.status}]` : "" });

  /** One send of a stream of recorded requests: compared, and re-sent unchanged after an HTTP failure. */
  const exchanger = (list: Call[], name: string) => {
    let k = 0;
    /** requests Qwen sent again before the answer the copy gets next (Fausth 0.7.3 `attempts`) */
    const attempts: string[] = [];
    const next = () => list[k];
    const exchange = (mine: Obj): Answer => {
      for (;;) {
        const call = list[k];
        if (!call && name === "extraction") {
          // Qwen stops waiting for the agent after 2 minutes, and Harbor may end the process: as far as recorded.
          missing = true;
          throw end(`the copy's extraction agent asks again (request ${k + 1}), Qwen's recorded ${list.length} (its 2-minute limit or the process ended)`);
        }
        if (!call) throw fail(`the copy sent ${name} request ${k + 1}, but Qwen sent only ${list.length}`);
        compare(mine, call, `${name} ${k + 1}`);
        k++;
        if (!failed(call)) return call.answer;
        if (k >= list.length) {
          missing = true;
          throw end(`Qwen's ${name} requests end at a failed one (seq ${call.seq}: HTTP ${call.status})`);
        }
        attempts.push(`${name} ${k} (seq ${call.seq}): HTTP ${call.status}, sent again`);
        report.push(`  seq ${call.seq} failed (HTTP ${call.status}); Qwen retried`);
      }
    };
    /** The tool message for a call in the next successful request of this stream. */
    const recorded = (callId: string): string | undefined => {
      const n = list.slice(k).find((c) => !failed(c)) ?? list[k];
      const msg = (n?.request.messages as Obj[] | undefined)?.find((m) => m.role === "tool" && m.tool_call_id === callId);
      if (msg === undefined) return undefined;
      return Array.isArray(msg.content) ? msg.content.map((p: Obj) => p.text).join("") : String(msg.content);
    };
    /** The response's `attempts` member for the requests sent again before it. */
    const sentAgain = () => (attempts.length > 0 ? { attempts: attempts.splice(0) } : {});
    return { exchange, recorded, next, sent: () => k, total: list.length, sentAgain };
  };
  const M = exchanger(main, "main");
  const C = exchanger(compact, "compaction");
  const X = exchanger(extract, "extraction");

  const env: Env = {
    ...base,
    indexes: () => {
      const n = M.next();
      const parts = n ? (n.request.messages as Obj[]).flatMap((m) => (m.role === "user" ? partsOf(m) : [])) : [];
      const catalog = [...parts].reverse().find((p) => p.startsWith(CATALOG_HEAD)) ?? "";
      const empty = String((harness.hooks!.find((h) => h.id === "memory-catalog")!.with as Obj).empty_index);
      return catalogIndexes(catalog, base.values, empty);
    },
    existingMemory: () => {
      const t = partsOf((extract[0]?.request.messages as Obj[] | undefined)?.find((m) => m.role === "user" && partsOf(m)[0]?.startsWith("Managed memory has TWO directories."))).join("");
      const head = "## Existing memory files (across both directories)\n\n";
      const i = t.indexOf(head);
      const j = t.lastIndexOf("\n\n## Existing keyword vocabulary");
      if (i < 0 || j < i) return null;
      return { summaries: t.slice(i + head.length, j), vocabulary: t.slice(j + 2) };
    },
    restored: (paths) => {
      const n = M.next();
      const msgs = (n?.request.messages ?? []) as Obj[];
      if (msgs[2]?.role === "assistant" && !msgs[2].tool_calls && msgs[3]?.role === "user") {
        const blocks = partsOf(msgs[3]).filter((p) => p.startsWith("Recently accessed file"));
        if (blocks.length > paths.length) report.push(`  compaction: ${blocks.length} restored files recorded, ${paths.length} candidate paths`);
        return blocks;
      }
      return [];
    },
  };

  const compactor = new QwenCompactor(wire, mainChat, async (body) => C.exchange(body), env.restored, base.values.CWD);
  const b: Bindings = { wire, main: mainChat, harness, env, compactor };

  /** Pending calls of a chat's last reply, matched by tool and (repaired) arguments. */
  const taker = () => new Calls<Answer["calls"][number]>({ same: (c, args) => canonical(qwenArgs(c.buffer, c.inString).args as Json) === canonical(args) });
  const mainCalls = taker();

  const extractionLogs: Log[] = [];
  const launchExtraction = (input: Json) => {
    const w = (input as Obj).with as Obj;
    const chat = new ChatState();
    const calls = taker();
    const ext: Host = {
      ...baseHost(null),
      async model(request: Request) {
        const answer = X.exchange(extractionBody(wire, chat, request));
        const again = X.sentAgain();
        chat.last = answer;
        chat.tokens.fromUsage(answer.usage);
        calls.reply(answer.calls);
        return { ...toFausth(answer), ...again };
      },
      reasons(tool: string, args: Json) {
        const c = calls.take(tool, args);
        return c?.id ? (X.recorded(c.id) ?? null) : null;
      },
      async call(id: string, i: Json) {
        const handled = hookCall(b, chat, id, i, extHarness(input));
        if (handled) return handled;
        const c = calls.take(id, i);
        if (!c) throw fail(`no recorded extraction call of ${id} with these arguments`);
        const text = c.id ? X.recorded(c.id) : undefined;
        if (text === undefined && X.sent() === X.total && X.sent() === Number((extHarness(input).limits as Obj | undefined)?.max_steps)) {
          // The agent's last turn (AgentHeadless max_turns): its results are never shown to the model.
          return { ok: true, result: "" };
        }
        if (text === undefined) {
          missing = true;
          throw end(`the recording has no result for the extraction's ${c.id}: its run ended before its next request`);
        }
        return { ok: true, result: text };
      },
    };
    return harnessBinding(ext, () => extractionTask(w, env), {
      values: base.values as unknown as Record<string, string>, answer: () => allow, onLog: (l) => extractionLogs.push(l),
      history: harness.handlers!.qwen_memory_extraction!.history,
    })(input);
  };

  const host: Host = {
    ...baseHost(task, () => ({ ...contextValues(env) })),
    hostText: suggestion(harness),
    tokens: (input) => compactor.count(input as never),
    async model(request: Request) {
      const maxTokens = prepare(wire, mainChat, wire.contents(request.messages));
      const answer = M.exchange(wire.body(request, maxTokens));
      mainChat.last = answer;
      mainChat.tokens.fromUsage(answer.usage);
      mainCalls.reply(answer.calls);
      return { ...toFausth(answer), ...M.sentAgain() };
    },
    // Arguments that fail the schema: Qwen's validator's words, as the recording shows them (NOTES.md gap 5).
    reasons(tool: string, args: Json) {
      const c = mainCalls.take(tool, args);
      return c?.id ? (M.recorded(c.id) ?? null) : null;
    },
    async call(id: string, input: Json) {
      if (id === "qwen_compact") return { ok: true, result: await compactor.handle(input as never) };
      if (id === "qwen_memory_extraction") {
        if (skipsExtraction(wire, (input as Obj).context as Message[], base.values)) {
          report.push("  no extraction: the main agent wrote memory itself this turn (Qwen skips it)");
          return allow;
        }
        if (extract.length === 0) {
          report.push("  no extraction requests recorded (Qwen's process ended before the agent asked)");
          return allow;
        }
        try {
          await launchExtraction(input);
        } catch (e) {
          if (!(e instanceof InfraFailure) || !missing) report.push(`  extraction run: ${e instanceof Error ? e.message : String(e)}`);
        }
        return allow;
      }
      const handled = hookCall(b, mainChat, id, input, harness);
      if (handled) return handled;
      const c = mainCalls.take(id, input);
      if (!c) throw fail(`no recorded call of ${id} with these arguments`);
      const text = c.id ? M.recorded(c.id) : undefined;
      if (text === undefined) {
        missing = true;
        throw end(`the recording has no tool result for ${c.id}: Qwen's run ended before its next request`);
      }
      // Output or error isn't on the wire (both are the tool message's text); replay counts every recorded result as
      // output, which only changes which files a compaction would re-read (and those come from the recording).
      return { ok: true, result: text };
    },
  };

  const { log } = await runRecorded(() => run(harness, host), tally, () => stopNote, {
    harnessEnd: (l) => {
      if (M.sent() < main.length) tally.problems++;
      return `run ended by a hook: ${endText(l)}`;
    },
  });
  for (const [name, x] of [["main", M], ["compaction", C], ["extraction", X]] as const) {
    if (x.sent() < x.total) tally.problem(`the copy sent ${x.sent()} ${name} requests; Qwen sent ${x.total}`);
  }
  for (const e of other) report.push(`not a model request: ${summary(e as never)}`);
  for (const c of compactor.compactions) report.push(`compaction before step ${c.step + 1}: effective ${c.effective} tokens, after ${c.newTokens} (estimated), ${c.files} restored file(s)`);
  return finish(rep, tally, !missing, opt, {
    log, logs: extractionLogs.map((l, i) => [`.extraction-${i + 1}.jsonl`, l] as [string, Log]), unsent: other.length,
  });
}

await cli(process.argv.slice(2), { replay, live });
