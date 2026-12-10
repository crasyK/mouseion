// Bare runner for the Continue CLI (`cn`) 1.5.47 rebuild: harness.yaml (harness-rg.yaml with ripgrep on the PATH) on
// Fausth's TypeScript engine, cn's Chat Completions wire (wire.ts), stub tools and cn's tool-side rules (tools.ts);
// recordings, comparison, verdicts, flags and harness loading from Mouseion's runner library (lib/ts).
//
//   run.ts replay <recording.jsonl> [--report FILE] [--log FILE] [--context-window N]
//   run.ts live --task <text|@file> --base-url <url> --model <id> [--key-env NAME] [--effort high] [--cwd DIR]
//               [--log FILE] [--no-tools] [--context-window N]
//
// --context-window: cn-config.yaml's `defaultCompletionOptions.contextLength` (default 200,000): the window the host
// gives with its count, against which the compaction hook's `when` holds cn's threshold, W − maxTokens − min(max(maxTokens,
// ⌈0.2 (W − maxTokens)⌉), 15,000), as three conditions (Fausth 0.7.5; NOTES.md); the count is cn's own (count.ts).
//
// replay checks a recording of the original cn made by Mouseion's proxy (or by checks/run_cn.sh, which runs cn's own
// code offline in front of a scripted model): the copy gets cn's recorded answers and the tool results cn sent, and
// every request the copy builds (main steps and compaction summaries) is compared with the one cn sent (JSON-normalised,
// then byte for byte), and so are its headers. Exit 0 when all match. Never run `live` with tools on a machine you care
// about; the tools are stubs anyway, and `--no-tools` answers every call with a fixed text.
import { execSync } from "node:child_process";
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { HostEnd, InfraFailure, run, type Host } from "#fausth/engine.js";
import type { Request } from "#fausth/render.js";
import type { Json } from "#fausth/values.js";
import { normalise, Tally } from "#lib/compare.js";
import { main, task as taskText } from "#lib/cli.js";
import { ALLOW as allow, loadHarness } from "#lib/harness.js";
import { baseHost } from "#lib/host.js";
import { finish as liveFinish } from "#lib/live.js";
import { readLines, summary, urlPath } from "#lib/recording.js";
import { finish, runRecorded } from "#lib/replay.js";
import { Report } from "#lib/verdict.js";
import { BLOCKED, ENDING_TOOLS, blocked, requiredReasons, runTool } from "./tools.js";
import { inputTokens, prunesBefore, prunesBeforeSummary, thresholds } from "./count.js";
import { CnWire, answerOf, httpFailure, parseResponse, pruneLast, toFausth, type Answer, type WireConfig } from "./wire.js";

type Obj = Record<string, any>;
const HERE = dirname(fileURLToPath(import.meta.url));
const FILES = { plain: join(HERE, "harness.yaml"), rg: join(HERE, "harness-rg.yaml") };
/** The context window cn assumes for a model it has no info on (its default, tokenizer.ts DEFAULT_CONTEXT_LENGTH). */
const CN_WINDOW = 200_000;

/** The window `--context-window` gives (cn-config.yaml's contextLength). */
function windowOf(opt: Record<string, string>): number {
  const window = opt["context-window"] === undefined ? CN_WINDOW : Number(opt["context-window"]);
  if (!Number.isInteger(window) || window <= 0) throw new Error(`--context-window: not a positive integer: ${opt["context-window"]}`);
  return window;
}
const NODE = "v22.23.1";
const COMPACTION_START = "Please provide a concise summary of our conversation so far,";
const HEADLESS_END = "Be direct and concise.";
const RULES_OPEN = '\n\n<context name="userRules">\n';
const RULES_CLOSE = "\n</context>";
const GIT_HEAD = "This is the git status at the start of the conversation. Note that this status is a snapshot in time, and will not update during the conversation.\n\n";
const SKILLS_HEAD = "The skill name should match one of the available skills listed below:\n";
const NOT_RECORDED = "(not recorded: cn's run ended after this reply's calls)";
const NEVER_SHOWN = "(not recorded: no later request of cn shows this result)";

/** The host values a request shows (checks/build_yaml.py reads them the same way), and which file it needs. */
interface Values { values: Record<string, string>; variant: "plain" | "rg" }
function valuesOf(body: Obj): Values {
  const system = String(body.messages[0].content);
  const line = (re: RegExp) => re.exec(system)?.[1] ?? "";
  const values: Record<string, string> = {
    CWD: line(/^Working directory: (.*)$/m), GIT_REPO: line(/^Is directory a git repo: (.*)$/m), DATE_UTC: line(/^Today's date: (.*)$/m),
  };
  const i = system.indexOf(GIT_HEAD) + GIT_HEAD.length;
  values.GIT_STATUS = system.slice(i, system.indexOf('\n</context>\n<context name="commitSignature">', i));
  const rest = system.slice(system.indexOf(HEADLESS_END) + HEADLESS_END.length);
  values.USER_RULES = rest.startsWith(RULES_OPEN) && rest.endsWith(RULES_CLOSE) ? rest.slice(RULES_OPEN.length, -RULES_CLOSE.length) : "";
  const skills = String((body.tools as Obj[]).find((t) => t.function.name === "Skills")?.function.description ?? "");
  values.SKILLS = skills.includes(SKILLS_HEAD) ? skills.slice(skills.indexOf(SKILLS_HEAD) + SKILLS_HEAD.length) : "";
  return { values, variant: (body.tools as Obj[]).some((t) => t.function.name === "Search") ? "rg" : "plain" };
}
const keyOf = (v: Values) => JSON.stringify([v.variant, v.values]);

// ---------- recordings ----------

interface Call { seq: number; status: number; raw: string; request: Obj; headers: Obj; answer: Answer; broken: boolean; kind: string }

function readRecording(path: string): { chat: Call[]; other: Obj[] } {
  const chat: Call[] = [];
  const other: Obj[] = [];
  for (const e of readLines(path) as Obj[]) {
    if (e.method === "POST" && urlPath(e) === "/v1/chat/completions" && typeof e.req_text === "string") {
      const request = JSON.parse(e.req_text) as Obj;
      const last = (request.messages as Obj[]).at(-1);
      const kind = last?.role === "user" && String(last.content).startsWith(COMPACTION_START) ? "compaction" : "main";
      chat.push({
        seq: e.seq, status: e.status ?? 0, raw: e.req_text, request, headers: e.req_headers ?? {}, kind,
        answer: parseResponse(e.status ?? 0, e.resp_text ?? ""), broken: Boolean(e.client_disconnected || e.error || e.proxy_shutdown),
      });
    } else other.push(e);
  }
  chat.sort((a, b) => a.seq - b.seq);
  return { chat, other };
}

interface State {
  report: string[]; tally: Tally; headersSame: number; missing: boolean; stopNote: string;
  /** requests cn sent again before the answer the copy gets next (Fausth 0.7.3 `attempts`) */
  attempts: string[];
  fail(msg: string): Error; end(msg: string): Error;
}

/** cn's main and compaction requests, consumed in recorded order. */
class Replayer {
  k = 0;
  constructor(readonly calls: Call[], readonly st: State, readonly wire: CnWire) {}

  next(): Call | undefined { return this.calls[this.k]; }

  private compare(mine: Obj, call: Call, label: string, retry: number) {
    const bytes = this.wire.bytes(mine);
    const want = this.wire.headers(bytes, retry);
    const got = Object.entries(call.headers).map(([k, v]) => [k, String(v)] as [string, string]);
    const hd: string[] = [];
    if (want.map((h) => h[0]).join() !== got.map((h) => h[0]).join()) hd.push(`headers: ${got.map((h) => h[0]).join(", ")} (cn) vs ${want.map((h) => h[0]).join(", ")} (copy)`);
    else for (const [i, [k, v]] of want.entries()) if (k !== "Host" && got[i]![1] !== v) hd.push(`header ${k}: ${JSON.stringify(v)} (copy) vs ${JSON.stringify(got[i]![1])} (cn)`);
    if (hd.length === 0) this.st.headersSame++;
    this.st.tally.compare(`${label} (seq ${call.seq})`, mine, bytes, call.request, call.raw,
      { note: call.status !== 200 ? ` [HTTP ${call.status}]` : "", extra: hd, strict: true });
  }

  /** The copy's request of `kind` against cn's next one. A failure cn sent again unchanged (the next recorded request
   * has the same bytes) is a retry, compared again: the OpenAI SDK's (x-stainless-retry-count 1, 2 after an HTTP
   * error) or cn's backoff (count 0 again); a broken stream's chunks stay in the reply (cn's backoff re-yields into
   * it). */
  exchange(mine: Obj, kind: string): Answer {
    let retry = 0;
    const kept: Obj[] = [];
    for (;;) {
      const call = this.calls[this.k];
      if (!call) throw this.st.fail(`the copy sent ${kind} request ${this.k + 1}, but cn sent only ${this.calls.length}`);
      if (call.kind !== kind) throw this.st.fail(`the copy sent a ${kind} request where cn sent a ${call.kind} request (seq ${call.seq})`);
      this.compare(mine, call, `${kind} ${this.k + 1}`, retry);
      this.k++;
      if (call.broken) {
        const again = this.calls[this.k];
        // abandoned before any response reached cn (the SDK's timeout, 600 s by default, or a dropped connection):
        // the SDK sends the same bytes again, x-stainless-retry-count 1, then 2 (NOTES.md gap 14)
        if (call.status === 0 && call.answer.chunks.length === 0 && again && again.raw === call.raw) {
          this.st.report.push(`  seq ${call.seq} abandoned before any response (the OpenAI SDK's timeout or a dropped connection); cn sent it again`);
          this.st.attempts.push(`${kind} (seq ${call.seq}): abandoned before any response, sent again`);
          retry = retry < 2 ? retry + 1 : 0;
          continue;
        }
        this.st.missing = true;
        throw this.st.end(call.status === 0 && retry === 2
          ? `cn's run ended during request seq ${call.seq}, the SDK's last attempt, abandoned before any response (cn ends with "Connection error.", exit 1)`
          : `cn's run ended during request seq ${call.seq} (no complete answer recorded)`);
      }
      const f = call.answer.failure;
      if (!f) return kept.length > 0 ? { ...call.answer, ...reread([...kept, ...call.answer.chunks]) } : call.answer;
      const again = this.calls[this.k];
      if (!again || again.raw !== call.raw) return kept.length > 0 ? { ...call.answer, ...reread([...kept, ...call.answer.chunks]), failure: f } : call.answer;
      this.st.report.push(`  seq ${call.seq} failed (${f.message.slice(0, 80)}); cn sent it again`);
      this.st.attempts.push(`${kind} (seq ${call.seq}): ${f.message.slice(0, 80)}, sent again`);
      kept.push(...call.answer.chunks);
      retry = call.status !== 200 && retry < 2 ? retry + 1 : 0;
    }
  }

  /** The tool message cn sent for a call (in its next request, or a later one when cn pruned it from the next). */
  recordedResult(id: string): string | undefined {
    for (const c of this.calls.slice(this.k)) {
      const msg = (c.request.messages as Obj[]).find((m) => m.role === "tool" && m.tool_call_id === id);
      if (msg !== undefined) return String(msg.content);
    }
    return undefined;
  }

  /** How many times cn pruned the history before `call` (its history is shorter than the copy's): read from the
   * recording, only where a result cn never sent makes cn's own count impossible. */
  pruneFor(history: Obj[], call: Call | undefined, tail: number): number {
    if (!call) return 0;
    const want = (call.request.messages as Obj[]).length - 1 - tail;
    let h = history;
    for (let n = 0; n < 1000 && h.length > want; n++) {
      if (h.length === want) return n;
      const p = pruneLast(h);
      if (p.length === h.length) return 0;
      h = p;
      if (h.length === want) return n + 1;
    }
    return 0;
  }
}

/** A reply made of the chunks of every attempt (cn's backoff yields a retried stream into the same reply). */
function reread(chunks: Obj[]): Partial<Answer> {
  const { text, reasoning, calls, usage, finish } = answerOf(chunks);
  return { text, reasoning, calls, usage, finish, chunks };
}

/** A pending reply's calls, matched to the engine's calls by tool and arguments, in order. */
class Pending {
  calls: { id: string; name: string; args: Json; used: boolean }[] = [];
  set(a: Answer) {
    this.calls = a.calls.map((c) => ({ id: c.id, name: c.name, args: JSON.parse(JSON.stringify(c.args) ?? "null") as Json, used: false }));
  }
  take(tool: string, args: Json) {
    const key = JSON.stringify(normalise(args));
    const c = this.calls.find((x) => !x.used && x.name === tool && JSON.stringify(normalise(x.args)) === key);
    if (c) c.used = true;
    return c;
  }
  /** cn ends its run after this reply's calls: Exit, AskQuestion, or a Bash command its policy disables. */
  ends(names: Set<string>): boolean {
    return this.calls.some((c) => names.has(c.name) && (ENDING_TOOLS.has(c.name)
      || (c.name === "Bash" && c.args !== null && typeof c.args === "object" && blocked((c.args as Obj).command))));
  }
}

// ---------- replay ----------

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const { chat, other } = readRecording(path);
  const firstMain = chat.find((c) => c.kind === "main");
  if (!firstMain) throw new Error("no main /chat/completions requests in the recording");
  let current = valuesOf(firstMain.request);
  const task = String((firstMain.request.messages as Obj[])[1]?.content ?? "");
  const window = windowOf(opt);
  const load = (v: Values) => loadHarness(FILES[v.variant], v.values);
  let harness = load(current);
  const extra: Obj = {};
  for (const k of Object.keys(firstMain.request).slice(5)) extra[k] = firstMain.request[k];
  const cfg: WireConfig = { model: String(firstMain.request.model), extra, node: NODE };
  const out = new Report(`recording: ${path}`,
    `requests: ${chat.length + other.length} (main ${chat.filter((c) => c.kind === "main").length}, compaction ${chat.filter((c) => c.kind === "compaction").length}, other ${other.length})`,
    `host values: ${JSON.stringify({ ...current.values, variant: current.variant })}`);
  const st: State = {
    report: out.lines, tally: new Tally("cn", out.lines, 140), headersSame: 0, missing: false, stopNote: "", attempts: [],
    fail(msg) { this.stopNote = msg; return new InfraFailure(msg); },
    end(msg) { this.stopNote = msg; return new HostEnd(msg); },
  };
  const wire = new CnWire(cfg);
  const rep = new Replayer(chat, st, wire);
  const pending = new Pending();
  const notes: string[] = [];
  let compacted = false;
  let compactions = 0;
  let reloads = 0;
  const tokenLog: number[] = [];
  const recordedDecisions: string[] = [];
  let replyEnds = false;
  let toolNames = new Set(Object.keys(harness.tools ?? {}));

  const host: Host = {
    ...baseHost(task),
    // the compaction hook's count (its `when`, Fausth 0.7.4 §5.5): cn's own, gpt-tokenizer over the request as cn
    // would send it before pruning (count.ts); logged per request
    // A context that holds a result cn never sent (NEVER_SHOWN: cn pruned it before its summary request, which then
    // compacted it away) can't be counted: below the threshold with cn's summary request next, the recorded decision
    // is taken, and the report says so (the only count not computed).
    tokens: (input) => {
      const i = input as Obj;
      const n = inputTokens(wire.body({ system: i.system, tools: i.tools, messages: i.context }));
      tokenLog.push(n);
      const unseen = (i.context as Obj[]).some((m) => m.role === "tool" && m.text === NEVER_SHOWN);
      if (unseen && n < thresholds(window).compactAt && rep.next()?.kind === "compaction") {
        recordedDecisions.push(`seq ${rep.next()!.seq}: the count can't be computed (a tool result cn never sent: ${n} without it); cn's compaction taken from the recording`);
        return { tokens: thresholds(window).compactAt, window };
      }
      return { tokens: n, window };
    },
    harness() {
      const next = rep.next();
      if (!next) return null;
      const v = valuesOf(next.request);
      if (keyOf(v) === keyOf(current)) return null;
      const changed = Object.keys(v.values).filter((k) => v.values[k] !== current.values[k]);
      notes.push(`seq ${next.seq}: cn's ${[...(v.variant !== current.variant ? ["tool set (ripgrep)"] : []), ...changed].join(", ")} changed: the file is reloaded (§12.3)`);
      current = v;
      harness = load(v);
      toolNames = new Set(Object.keys(harness.tools ?? {}));
      reloads++;
      return harness;
    },
    async model(request: Request) {
      const unseen = request.messages.some((m) => m.role === "tool" && m.text === NEVER_SHOWN);
      let prune = prunesBefore(wire.body(request), window, pruneLast);
      if (unseen && rep.next()?.kind === "main") {
        const recorded = rep.pruneFor(wire.history(request), rep.next(), 0);
        if (recorded !== prune) recordedDecisions.push(`seq ${rep.next()!.seq}: the prune count can't be computed (a tool result cn never sent); cn's (${recorded}) taken from the recording`);
        prune = recorded;
      }
      if (prune > 0) notes.push(`seq ${rep.next()?.seq}: cn drops its newest history (pruneLastMessage ×${prune}) before sending, by its count`);
      const answer = rep.exchange(wire.body(request, { prune }), "main");
      if (!answer.failure) wire.answers.push(answer);
      pending.set(answer);
      replyEnds = pending.ends(toolNames);
      return { ...toFausth(answer), ...(st.attempts.length > 0 ? { attempts: st.attempts.splice(0) } : {}) };
    },
    // cn's words for a call it refuses before running it (check_arguments required: a missing required parameter),
    // as its recorded tool message has them; a wrong type reaches the tool (its recorded error)
    reasons(tool: string, args: Json) {
      const c = pending.take(tool, args);
      const text = c ? rep.recordedResult(c.id) : undefined;
      if (text === undefined) return replyEnds ? NOT_RECORDED : rep.next() ? NEVER_SHOWN : null;
      return text;
    },
    hostValues: () => current.values,
    async call(id: string, input: Json) {
      const inp = input as Obj;
      if (id === "cn_compact") return { ok: true, result: compactDecision(inp) };
      if (id === "cn_reply") {
        const reply = inp.reply as Obj;
        if (typeof reply.failure === "string") {
          st.stopNote = `cn's run ends at a failed request it didn't send again (${reply.failure.slice(0, 100)})`;
          return { ok: true, result: { decision: "end", text: reply.failure } };
        }
        return allow;
      }
      if (id === "cn_continue") {
        if (!compacted) return allow;
        compacted = false;
        notes.push(`step ${inp.step}: a reply without calls after a compaction: cn's \`continue\``);
        return { ok: true, result: { decision: "continue", text: String(inp.with.text), wrap: false } };
      }
      if (id === "cn_after") {
        if (replyEnds) {
          st.stopNote = "cn's run ends after this reply's calls (Exit, AskQuestion or a command its policy blocks)";
          return { ok: true, result: { decision: "end", text: st.stopNote } };
        }
        return allow;
      }
      const c = pending.take(id, input);
      if (!c) throw st.fail(`no recorded call of ${id} with these arguments`);
      if (id === "Bash" && blocked(inp.command)) {
        const text = rep.recordedResult(c.id);
        if (text !== undefined && text !== BLOCKED) st.tally.problem(`  ${c.id}: the ported policy blocks it, cn ran it`);
        notes.push(`${c.id}: Bash command blocked by cn's policy (ported rule agrees${text === undefined ? "; the run ended there" : ""})`);
        return { ok: false, error: BLOCKED };
      }
      const text = rep.recordedResult(c.id);
      if (text === undefined) {
        if (replyEnds) return { ok: true, result: NOT_RECORDED };
        if (rep.next()) {
          // cn sent more requests, none with this result: pruned before a summary request, then compacted away
          notes.push(`${c.id}: its result is in none of cn's later requests (pruned, then compacted away)`);
          return { ok: true, result: NEVER_SHOWN };
        }
        st.missing = true;
        throw st.end(`the recording has no tool result for ${c.id}: cn's run ended before its next request`);
      }
      if (text === BLOCKED) st.tally.problem(`  ${c.id}: cn blocked it, the ported policy doesn't`);
      return text.startsWith(`Error executing tool ${id}: `) ? { ok: false, error: text } : { ok: true, result: text };
    },
  };

  /** cn_compact, once the hook's `when` held: cn's next request is the summary request; send it (this request plus
   * the prompt), then replace the conversation with the summary, an assistant message. */
  function compactDecision(inp: Obj): Obj {
    const next = rep.next();
    if (!next || next.kind !== "compaction") throw st.fail("the copy compacts here; cn didn't");
    const request: Request = { system: inp.system, tools: inp.tools, messages: inp.context };
    const prompt = String(inp.with.prompt);
    let prune = prunesBeforeSummary(wire.body(request), prompt, window, pruneLast);
    if ((inp.context as Obj[]).some((m) => m.role === "tool" && m.text === NEVER_SHOWN)) {
      const recorded = rep.pruneFor(wire.history(request), next, 1);
      if (recorded !== prune) recordedDecisions.push(`seq ${next.seq}: the prune count can't be computed (a tool result cn never sent); cn's (${recorded}) taken from the recording`);
      prune = recorded;
    }
    if (prune > 0) notes.push(`seq ${next.seq}: cn drops its newest history (pruneLastMessage ×${prune}) before the summary request, by its count`);
    const body = wire.body(request, { extra: [prompt], prune });
    if (prunesBefore(body, window, pruneLast) > 0) throw st.fail("cn would prune the summary request once more (with its prompt): not rebuilt");
    const a = rep.exchange(body, "compaction");
    if (a.failure) throw st.fail(`the summary request failed (${a.failure.message.slice(0, 80)}): not rebuilt`);
    if (a.calls.length > 0) throw st.fail("the summary reply has tool calls (cn would run them inside its compaction loop): not rebuilt");
    compacted = true;
    compactions++;
    return { decision: "replace_context", messages: [{ role: "assistant", text: a.text }] };
  }

  const { tally } = st;
  const { log } = await runRecorded(() => run(harness, host), tally, () => st.stopNote,
    { harnessEnd: () => `the copy ends as cn did (harness_end): ${st.stopNote}` });
  if (rep.k < chat.length) tally.problem(`the copy sent ${rep.k} main/compaction requests; cn sent ${chat.length}`);
  for (const e of other) st.report.push(`not a model request: ${summary(e)}`);
  if (compactions > 0) st.report.push(`compactions: ${compactions}`);
  st.report.push(`cn's count before each request (threshold ${thresholds(window).compactAt} at window ${window}): ${tokenLog.join(", ")}`);
  if (reloads > 0) st.report.push(`reloads: ${reloads}`);
  out.add(...notes, ...recordedDecisions);
  const decided = recordedDecisions.length > 0 ? `; ${recordedDecisions.length} decision(s) read from the recording: a tool result cn never sent` : "";
  return finish(out, tally, !st.missing, opt, { log, unsent: other.length, extra: `${st.headersSame} with the same headers${decided}` });
}

// ---------- live (written, never run: it calls a model) ----------

/** The host values cn computes at start-up and before each request (systemMessage.ts, loadMarkdownSkills.ts). */
function machineValues(cwd: string): Values {
  const sh = (cmd: string) => { try { return execSync(cmd, { cwd, encoding: "utf8", stdio: ["ignore", "pipe", "ignore"] }); } catch { return null; } };
  const git = sh("git rev-parse --is-inside-work-tree") !== null;
  const status = git ? (sh("git status --porcelain") ?? null) : null;
  const frontmatter = (t: string) => {
    const m = /^---\r?\n([\s\S]*?)\r?\n---\r?\n?([\s\S]*)$/.exec(t);
    const fm: Obj = {};
    if (m) for (const l of m[1]!.split(/\r?\n/)) { const kv = /^(\w+):\s*(.*)$/.exec(l); if (kv) fm[kv[1]!] = kv[2] === "true" ? true : kv[2] === "false" ? false : kv[2]; }
    return { fm, md: m ? m[2]! : t };
  };
  let agent = "";
  for (const f of ["AGENTS.md", "AGENT.md", "CLAUDE.md", "CODEX.md"]) if (existsSync(join(cwd, f))) { agent = readFileSync(join(cwd, f), "utf8"); break; }
  const rules: string[] = [];
  for (const dir of [join(cwd, ".continue", "rules"), join(process.env.HOME ?? "", ".continue", "rules")]) {
    if (!existsSync(dir)) continue;
    for (const f of readdirSync(dir, { recursive: true }) as string[]) {
      const p = join(dir, String(f));
      if (!String(f).endsWith(".md") || !statSync(p).isFile()) continue;
      const { fm, md } = frontmatter(readFileSync(p, "utf8"));
      if (fm.invokable) continue;
      if ((fm.alwaysApply === true || (fm.alwaysApply === undefined && !fm.globs && !fm.regex)) && md.trim() && !rules.includes(md)) rules.push(md);
    }
  }
  const userRules = agent || rules.length > 0 ? `${agent}${rules.length > 0 ? `${agent ? "\n\n" : ""}${rules.join("\n\n")}` : ""}` : "";
  const skills: string[] = [];
  for (const dir of [join(cwd, ".continue", "skills"), join(cwd, ".claude", "skills"), join(process.env.HOME ?? "", ".continue", "skills")]) {
    if (!existsSync(dir)) continue;
    for (const d of readdirSync(dir)) {
      const p = join(dir, d, "SKILL.md");
      if (!existsSync(p)) continue;
      const { fm } = frontmatter(readFileSync(p, "utf8"));
      if (fm.name && fm.description) skills.push(`\nname: ${fm.name}\ndescription: ${fm.description}\n`);
    }
  }
  return {
    values: {
      CWD: cwd, GIT_REPO: String(git), DATE_UTC: new Date().toISOString().split("T")[0]!,
      GIT_STATUS: !git ? "Not a git repository" : status === null ? "Git status not available" : status.trim() || "Working tree clean",
      USER_RULES: userRules, SKILLS: skills.join(","),
    },
    variant: sh("rg --version") !== null ? "rg" : "plain",
  };
}

async function live(opt: Record<string, string>): Promise<number> {
  const task = taskText(opt.task);
  if (!task || !opt["base-url"] || !opt.model) throw new Error("live needs --task, --base-url and --model");
  const cwd = opt.cwd ?? process.cwd();
  const start = machineValues(cwd);
  let current = start;
  const window = windowOf(opt);
  const load = (v: Values) => loadHarness(FILES[v.variant], v.values);
  let harness = load(current);
  const wire = new CnWire({ model: opt.model, extra: { reasoning_effort: opt.effort ?? "high" }, node: process.version });
  const key = process.env[opt["key-env"] ?? "MOUSEION_PROXY_KEY"] ?? "";
  const url = `${opt["base-url"].replace(/\/+$/, "")}/chat/completions`;
  const post = async (body: Obj): Promise<Answer> => {
    // the OpenAI SDK's retries (408, 409, 429, 5xx and a request abandoned before its response headers: its 600 s
    // timeout or a connection error; 2 more) inside cn's backoff (429, 502-504, a broken stream: 10 more, 1 s × 1.6^n;
    // not "Connection error.", what the SDK throws after three abandoned attempts)
    for (let cli = 0; ; cli++) {
      let a: Answer = httpFailure(0, "not sent");
      let noResponse = false;
      for (let sdk = 0; sdk < 3; sdk++) {
        const bytes = wire.bytes(body);
        const timer = new AbortController();
        const t = setTimeout(() => timer.abort(), 600_000);
        let res: Response | undefined;
        try {
          res = await fetch(url, { method: "POST", signal: timer.signal, headers: [...wire.headers(bytes, sdk).filter(([k]) => !["Host", "content-length", "Connection"].includes(k)), ["authorization", `Bearer ${key}`]], body: bytes });
        } catch {
          res = undefined;
        } finally {
          clearTimeout(t);
        }
        noResponse = res === undefined;
        if (res === undefined) a = httpFailure(0, "Connection error.");
        else {
          try { a = parseResponse(res.status, await res.text()); } catch (e) { a = httpFailure(0, e instanceof Error ? e.message : String(e)); }
          if (a.failure && a.failure.status === 0) break; // a stream broken after the headers: cn's backoff, not the SDK's
        }
        if (!a.failure || !(noResponse || [408, 409, 429].includes(a.failure.status) || a.failure.status >= 500)) break;
        await new Promise((r) => setTimeout(r, 500 * 2 ** sdk * (1 - Math.random() * 0.25)));
      }
      if (!a.failure || cli >= 10 || noResponse || ![0, 429, 502, 503, 504].includes(a.failure.status)) return a;
      await new Promise((r) => setTimeout(r, Math.min(30_000, 1000 * 1.6 ** cli)));
    }
  };
  const schemas = () => new Map(Object.entries(harness.tools ?? {}).map(([n, t]) => [n, (t as Obj).input as Obj]));
  const pending = new Pending();
  let compacted = false;
  let replyEnds = false;
  const host: Host = {
    ...baseHost(task),
    tokens: (input) => {
      const i = input as Obj;
      return { tokens: inputTokens(wire.body({ system: i.system, tools: i.tools, messages: i.context })), window };
    },
    harness() {
      const v = machineValues(cwd);
      v.values.CWD = start.values.CWD; v.values.GIT_REPO = start.values.GIT_REPO; v.values.DATE_UTC = start.values.DATE_UTC; v.values.GIT_STATUS = start.values.GIT_STATUS;
      if (keyOf(v) === keyOf(current)) return null;
      current = v;
      harness = load(v);
      return harness;
    },
    async model(request: Request) {
      const a = await post(wire.body(request, { prune: prunesBefore(wire.body(request), window, pruneLast) }));
      if (!a.failure) wire.answers.push(a);
      pending.set(a);
      replyEnds = pending.ends(new Set(Object.keys(harness.tools ?? {})));
      return toFausth(a);
    },
    reasons(tool: string, args: Json) {
      pending.take(tool, args);
      return requiredReasons(tool, schemas().get(tool), args);
    },
    hostValues: () => current.values,
    async call(id: string, input: Json) {
      const inp = input as Obj;
      if (id === "cn_compact") {
        const r: Request = { system: inp.system, tools: inp.tools, messages: inp.context };
        const prompt = String(inp.with.prompt);
        const a = await post(wire.body(r, { extra: [prompt], prune: prunesBeforeSummary(wire.body(r), prompt, window, pruneLast) }));
        if (a.failure || a.calls.length > 0) return allow;
        compacted = true;
        return { ok: true, result: { decision: "replace_context", messages: [{ role: "assistant", text: a.text }] } };
      }
      if (id === "cn_reply") {
        const reply = inp.reply as Obj;
        return typeof reply.failure === "string" ? { ok: true, result: { decision: "end", text: reply.failure } } : allow;
      }
      if (id === "cn_continue") {
        if (!compacted) return allow;
        compacted = false;
        return { ok: true, result: { decision: "continue", text: String(inp.with.text), wrap: false } };
      }
      if (id === "cn_after") return replyEnds ? { ok: true, result: { decision: "end", text: "cn's run ends after this reply's calls" } } : allow;
      pending.take(id, input);
      return runTool(id, inp, opt["no-tools"] !== undefined);
    },
  };
  return liveFinish(await run(harness, host), opt.log);
}

await main(process.argv.slice(2), { replay, live });
