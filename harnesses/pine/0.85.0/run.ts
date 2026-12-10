// Bare runner for the pine 0.85.0 rebuild: the Fausth harnesses of this folder on Fausth's TypeScript engine, pine's
// wire (wire.ts) and pine's trigger table (events.ts).
//
//   run.ts replay <recording.jsonl> [--world world.json] [--report FILE]
//   run.ts live --task <text|@file> --base-url <url> --model <id> [--key-env NAME] [--home DIR] [--agent ID]
//               [--thinking off|low|medium|high] [--no-tools] [--log FILE]
//
// replay checks token identity against a recording of pine (Mouseion's proxy, runs/2026-12-10-pine-rec1/) and the
// world the run wrapper exported next to it (world.json: pine's configuration and instruction files as they were when
// pine started, its events, its tasks, the decision model's exchanges). The copy routes pine's events itself
// (events.ts), checks that it gives the agents the tasks pine gave them, and replays every conversation, route call
// and goal judge as a Fausth run: each request it builds is compared with the one pine sent (JSON, then bytes, and
// the headers pi's SDK sets); the decision model's requests (not Chat Completions) are compared as bytes.
// Requests of different conversations may interleave in a recording: each request the copy builds is matched with
// the recorded one it equals, else with the next recorded one of its conversation (whose difference is reported).
//
// live is a smoke test of one owner's message, with tools or (--no-tools) without; never against pine's own tools.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { HostEnd, InfraFailure, run, type Host } from "#fausth/engine.js";
import type { Harness } from "#fausth/harness.js";
import type { Request } from "#fausth/render.js";
import type { Json } from "#fausth/values.js";
import { toolResult } from "#lib/chat.js";
import { main, task as taskText } from "#lib/cli.js";
import { normalise, Tally } from "#lib/compare.js";
import { ALLOW, decision, loadHarness } from "#lib/harness.js";
import { finish as liveFinish, NO_ANSWER, post as httpPost, Retry } from "#lib/live.js";
import { readLines, requests } from "#lib/recording.js";
import { Calls, runRecorded } from "#lib/replay.js";
import { Report, token } from "#lib/verdict.js";
import {
  agentsOf, answersOf, continuePrompt, judgeValues, parseJudgement, pineJson, plan, type Obj, type PlannedTask, type World,
} from "./events.js";
import { headers, parseStream, PineWire, toFausth, type Answer, type WireConfig } from "./wire.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const FILES = { owner: "harness.yaml", oneOff: "harness-new.yaml", untrusted: "untrusted.yaml", call: "call.yaml", judge: "judge.yaml" };

// ---------- the host's values ----------

/** pi-schema's reasons for arguments that fail a tool's schema (as harnesses/pi/1.5.2/run.ts; pi 1.8.0's are the same). */
function piReasons(harness: Harness, tool: string, args: Json): string | null {
  const out: string[] = [];
  const walk = (schema: Obj | undefined, value: unknown, path: string): void => {
    if (!schema) return;
    const type = schema.type as string | undefined;
    const is = (t: string) => t === "object" ? typeof value === "object" && value !== null && !Array.isArray(value)
      : t === "array" ? Array.isArray(value) : t === "integer" ? Number.isInteger(value) : typeof value === t;
    if (type && !is(type)) return void out.push(`${path || "root"}: expected ${type}`);
    if (type === "object") {
      const v = value as Obj;
      for (const name of (schema.required as string[] | undefined) ?? []) if (!(name in v)) out.push(`${path ? `${path}.` : ""}${name}: missing`);
      for (const [name, sub] of Object.entries((schema.properties as Obj | undefined) ?? {})) if (name in v) walk(sub, v[name], path ? `${path}.${name}` : name);
    } else if (type === "array") (value as unknown[]).forEach((x, i) => walk(schema.items as Obj | undefined, x, `${path}.${i}`));
  };
  walk(harness.tools?.[tool]?.input as Obj | undefined, args, "");
  return out.length > 0 ? out.map((r) => `  - ${r}`).join("\n") : null;
}

/** An agent's values that hold for all its conversations (agents.ts basePrompt, contextBlock, steady, contextNote). */
function agentValues(world: World, agentId: string): Record<string, string> {
  const cfg = pineJson(world);
  const agent = agentsOf(world).find((a) => a.id === agentId);
  if (!agent) throw new Error(`no agent ${agentId} in world.json`);
  const home = world.home;
  const rel = (abs: string) => (abs.startsWith(`${home}/`) ? abs.slice(home.length + 1) : abs);
  const ws = agent.workspace;
  // instructionFiles(): what is for all agents before the agent's own file of the same name; empty files left out.
  const order = [`${home}/AGENTS.md`, `${home}/agents/${agentId}/AGENTS.md`, `${ws}/AGENTS.md`, `${ws}/CLAUDE.md`, `${ws}/SOUL.md`, `${home}/TOOLS.md`, `${ws}/TOOLS.md`, `${home}/USER.md`, `${ws}/MEMORY.md`];
  if ((agent.json.context ?? []).length) throw new Error(`agent ${agentId}: extra context files are not covered`);
  const blocks: string[] = [];
  for (const f of order) {
    const text = world.files[rel(f)];
    if (typeof text !== "string" || text.trim() === "") continue;
    blocks.push(`<project_instructions path="${f}">\n${text}\n</project_instructions>`);
  }
  // sources.available(): the agent's own sources, then the global ones it may use; a source of one conversation only there.
  const sources: string[] = [];
  const seen = new Set<string>();
  for (const [name, s] of [...Object.entries((agent.json.sources ?? {}) as Obj), ...Object.entries((cfg.sources ?? {}) as Obj)] as [string, Obj][]) {
    if (seen.has(name) || s.enabled === false || s.session || (s.agents && !s.agents.includes("*") && !s.agents.includes(agentId))) continue;
    seen.add(name);
    sources.push(`${name} (${s.type ?? "custom"}${s.description ? `: ${s.description}` : ""})`);
  }
  return {
    AGENT: agentId, PINE_HOME: home, WORKSPACE: ws, PROJECT_FILES: blocks.join("\n\n"), SOURCES: sources.join("; "),
    MODEL_NAME: String(agent.json.model ?? cfg.defaults?.model ?? ""), TAINTED: "", INTRODUCE: "", CLOCK: "", DAY: "",
  };
}

/** The note's clock: "HH:MM" and "YYYY-MM-DD (Weekday, TZ)" at `ts` in the daemon's time zone. */
function noteTime(ts: number, tz: string): { CLOCK: string; DAY: string } {
  const d = new Date(ts);
  return {
    CLOCK: d.toLocaleTimeString("sv-SE", { hour: "2-digit", minute: "2-digit", timeZone: tz }),
    DAY: `${d.toLocaleDateString("sv-SE", { timeZone: tz })} (${d.toLocaleDateString("en-US", { weekday: "long", timeZone: tz })}, ${tz})`,
  };
}

/** The model as pi names it in a request, and pine's models.json entry for it (models.ts addModelServer). */
function wireConfig(world: World, ref: string, thinking: string): WireConfig {
  const [provider, ...rest] = ref.split("/");
  const id = rest.join("/");
  let contextWindow = 200000;
  let maxTokens = 8192;
  const models = world.files["models.json"];
  if (typeof models === "string") {
    const m = (JSON.parse(models).providers?.[provider!]?.models ?? []).find((x: Obj) => x.id === id);
    if (m) { contextWindow = m.contextWindow ?? contextWindow; maxTokens = m.maxTokens ?? maxTokens; }
  }
  return { model: id, thinking: thinking as WireConfig["thinking"], contextWindow, maxTokens };
}

/** pine_introduce (hatch.ts INTRODUCE): the introduction as a note of its own, when the `note` hook (`when: {changed:
 * key}`) doesn't fire because the note says nothing new. */
function introduceDecision(input: Obj, state: { key?: string }): unknown {
  const w = input.with as { key: string; text: string };
  const due = w.key !== state.key;
  state.key = w.key;
  return due || !w.text ? ALLOW : decision("add_context", { text: w.text, wrap: false, lead: true, join: "\n\n" });
}

// ---------- the recording ----------

type Kind = "agent" | "call" | "judge";
interface Rec { seq: number; body: Obj; raw: string; response: string; headers: Obj; kind: Kind; used: boolean }

const userText = (m: Obj | undefined): string => (m === undefined ? "" : typeof m.content === "string" ? m.content : Array.isArray(m.content) ? (m.content as Obj[]).map((p) => p.text ?? "").join("") : "");

class Pool {
  constructor(readonly recs: Rec[]) {}
  unused(kind?: Kind): Rec[] { return this.recs.filter((r) => !r.used && (!kind || r.kind === kind)); }
  /** The recorded request the copy's equals, else the first one `prefer` picks, else the first of its kind. */
  take(mine: Obj, kind: Kind, prefer?: (r: Rec) => boolean): Rec | undefined {
    const text = JSON.stringify(mine);
    const norm = JSON.stringify(normalise(mine));
    const left = this.unused(kind);
    const r = left.find((x) => x.raw === text) ?? left.find((x) => JSON.stringify(normalise(x.body)) === norm) ?? (prefer && left.find(prefer)) ?? left[0];
    if (r) r.used = true;
    return r;
  }
}

/** The messages of `a` are the first messages of `b`. */
const prefixOf = (a: Obj[], b: Obj[]) => a.length <= b.length && a.every((m, i) => JSON.stringify(normalise(m)) === JSON.stringify(normalise(b[i])));

// ---------- replay ----------

interface Conv { key: string; agent: string; session: string; trust: string; tasks: { t: PlannedTask; w?: Obj }[] }

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const world = JSON.parse(readFileSync(opt.world ?? join(dirname(path), "world.json"), "utf8")) as World;
  const judgeHarnessText = loadHarness(join(HERE, FILES.judge), { GOAL: "", ANSWER: "", TOOLS: "" }).prompt;
  const lines = readLines(path);
  const all = requests(lines, { suffix: "/chat/completions" });
  const ok = all.filter((e) => e.status === 200);
  const classify = (b: Obj): Kind => (Array.isArray(b.tools) && b.tools.length > 0 ? "agent" : userText((b.messages as Obj[])[0]) === judgeHarnessText && (b.messages as Obj[])[0]?.role === "system" ? "judge" : "call");
  const pool = new Pool(ok.map((e) => ({ seq: Number(e.seq), body: e.body, raw: e.req_text, response: String(e.resp_text ?? ""), headers: (e.req_headers ?? {}) as Obj, kind: classify(e.body), used: false })));
  const node = String(pool.recs[0]?.headers["x-stainless-runtime-version"] ?? process.version);
  const cfg = pineJson(world);
  const tz = world.tz;

  const rep = new Report(
    `recording: ${path}`,
    `chat requests: ${ok.length} (${pool.recs.filter((r) => r.kind === "agent").length} agents', ${pool.recs.filter((r) => r.kind === "call").length} route calls, ${pool.recs.filter((r) => r.kind === "judge").length} judges); ${all.length - ok.length} failed and sent again; decision model: ${world.decider.length}`,
    ...all.filter((e) => e.status !== 200).map((e) => `seq ${e.seq}: HTTP ${e.status}, sent again`),
  );
  const tally = new Tally("pine", rep.lines);
  if (world.sandbox) tally.problem("pine ran with a sandbox (bubblewrap): the rebuild covers the run without one");

  /** One request: the copy's against the recorded one it is matched with, body and headers. */
  const exchange = (mine: Obj, kind: Kind, label: string, prefer?: (r: Rec) => boolean): Rec => {
    const r = pool.take(mine, kind, prefer);
    if (!r) throw new InfraFailure(`${label}: the copy sends a ${kind} request pine didn't send`);
    const want = headers(kind === "agent" ? "agent" : "call", node);
    const extra = Object.entries(want).filter(([k, v]) => r.headers[k] !== undefined && r.headers[k] !== v).map(([k, v]) => `header ${k}: ${JSON.stringify(v)} (copy) vs ${JSON.stringify(r.headers[k])} (pine)`);
    if (Object.keys(r.headers).length > 0) for (const k of Object.keys(want)) if (r.headers[k] === undefined) extra.push(`header ${k}: only in the copy's`);
    tally.compare(`${label} (seq ${r.seq})`, mine, JSON.stringify(mine), r.body, r.raw, { extra });
    return r;
  };

  // 1. The trigger table: the tasks, route calls and questions the copy derives from pine's events.
  const p = plan(world);
  rep.add(`events: ${world.events.length}; the copy's tasks ${p.tasks.length}, route calls ${p.calls.length}, decision questions ${p.asks.length}; pine's tasks ${world.tasks.length}`);
  const wtasks = [...world.tasks].sort((a, b) => a.id - b.id).map((w) => ({ w, used: false }));
  const sameSession = (planned: string, theirs: string) => (planned === "new" ? /^_t\d+$/.test(theirs) : planned === theirs);
  const matchTask = (t: PlannedTask): Obj | undefined => {
    const fits = (x: { w: Obj; used: boolean }) => !x.used && x.w.agent === t.agent && x.w.kind === t.kind && sameSession(t.session, x.w.session);
    const exact = wtasks.find((x) => fits(x) && x.w.prompt === t.prompt);
    const found = exact ?? wtasks.find(fits);
    if (!found) {
      tally.problem(`task (${t.route}, ${t.agent}/${t.session}): pine gave no such task`);
      return undefined;
    }
    found.used = true;
    if (!exact) tally.problem(`task ${found.w.id} (${t.route}, ${t.agent}/${found.w.session}): pine's message differs:\n  copy: ${JSON.stringify(t.prompt).slice(0, process.env.PINE_DIFF_FULL ? undefined : 400)}\n  pine: ${JSON.stringify(found.w.prompt).slice(0, process.env.PINE_DIFF_FULL ? undefined : 400)}`);
    else rep.add(`task ${found.w.id} (${t.route} -> ${t.agent}/${found.w.session}, ${t.trust}): the same message`);
    return found.w;
  };
  const given: { t: PlannedTask; w?: Obj }[] = p.tasks.map((t) => ({ t, w: matchTask(t) }));
  // The owner's own messages (POST /agents/<id>/prompt, the app, the terminal) are not events: they are the run's
  // input, as a task is in other entries, taken from pine's tasks.
  for (const x of wtasks.filter((x) => !x.used && x.w.kind === "prompt" && x.w.meta?.trust === "owner")) {
    x.used = true;
    given.push({ t: { agent: x.w.agent, session: x.w.session, trust: "owner", kind: "prompt", prompt: String(x.w.prompt), at: Number(x.w.created ?? 0), route: "owner" }, w: x.w });
    rep.add(`task ${x.w.id} (the owner's message -> ${x.w.agent}/${x.w.session})`);
  }
  given.sort((a, b) => (a.w?.started ?? a.t.at) - (b.w?.started ?? b.t.at));
  const convs = new Map<string, Conv>();
  for (const { t, w } of given) {
    const session = String(w?.session ?? t.session);
    const key = `${t.agent}:${session}`;
    if (!convs.has(key)) convs.set(key, { key, agent: t.agent, session, trust: t.trust, tasks: [] });
    convs.get(key)!.tasks.push({ t, w });
  }
  // The owner's first message to an agent introduces it (hatch.ts), once: the first such task by pine's clock.
  const introduced = new Set<string>();
  const introducing = new Set<PlannedTask>();
  if (cfg.defaults?.introduce !== false) {
    for (const { t, w } of [...convs.values()].flatMap((c) => c.tasks).sort((a, b) => (a.w?.started ?? a.t.at) - (b.w?.started ?? b.t.at))) {
      if (t.kind !== "prompt" || t.trust !== "owner" || introduced.has(t.agent)) continue;
      introducing.add(t);
      if (w?.status === "done") introduced.add(t.agent);
    }
  }

  // 2. Route calls: one tool-less request each.
  for (const c of p.calls) {
    const wire = new PineWire(wireConfig(world, c.model ?? String(cfg.defaults?.model), "off"), { head: false });
    const harness = loadHarness(join(HERE, FILES.call), { CALL_SYSTEM: c.system ?? "" });
    let text = "";
    let asked = false;
    const host: Host = {
      async user() { const u = asked ? null : c.prompt; asked = true; return u; },
      interrupts: () => [],
      async model(request: Request) {
        const r = exchange(wire.body(request), "call", `route ${c.route} (event ${c.event})`);
        const a = parseStream(r.response);
        text = a.text;
        return toFausth(a);
      },
      async call(id) { return { ok: false, error: `no binding ${id}` }; },
    };
    await runRecorded(() => run(harness, host), tally, () => "");
    if (c.publish) {
      const ev = world.events.find((e) => e.source === `route:${c.route}` && e.cause === c.event);
      const want = { text, of: world.events.find((e) => e.id === c.event)?.payload };
      if (!ev) tally.problem(`route ${c.route}: pine published nothing on ${c.publish}`);
      else if (JSON.stringify(normalise(ev.payload)) !== JSON.stringify(normalise(want))) tally.problem(`route ${c.route}: pine published ${JSON.stringify(ev.payload).slice(0, 300)}, the copy ${JSON.stringify(want).slice(0, 300)}`);
    }
  }

  // 3. Decision questions (System One API): the body as bytes, the answers as pine publishes them.
  const decider = world.decider.map((d) => ({ ...d, used: false }));
  for (const a of p.asks) {
    const d = decider.find((x) => !x.used && x.req_text === a.body) ?? decider.find((x) => !x.used);
    if (!d) { tally.problem(`route ${a.route}: the copy asks the decision model, pine didn't`); continue; }
    d.used = true;
    tally.compare(`route ${a.route} (event ${a.event}) -> decision model`, JSON.parse(a.body), a.body, JSON.parse(d.req_text), d.req_text, { strict: true });
    if (!a.publish) continue;
    const ev = world.events.find((e) => e.source === `route:${a.route}` && e.cause === a.event);
    let want: unknown;
    try { want = { answers: answersOf(JSON.parse(d.resp_text), a.questions), of: world.events.find((e) => e.id === a.event)?.payload }; } catch { want = undefined; }
    if (JSON.stringify(normalise(ev?.payload)) !== JSON.stringify(normalise(want))) tally.problem(`route ${a.route}: pine published ${JSON.stringify(ev?.payload ?? null).slice(0, 300)}, the copy ${JSON.stringify(want ?? null).slice(0, 300)}`);
  }
  for (const d of decider.filter((x) => !x.used)) tally.problem(`pine asked the decision model ${d.req_text.slice(0, 120)}, the copy didn't`);

  // 4. The agents' conversations, each a Fausth run of the tasks pine gave it, in pine's order.
  const order = [...convs.values()].sort((a, b) => (a.tasks[0]!.w?.started ?? a.tasks[0]!.t.at) - (b.tasks[0]!.w?.started ?? b.tasks[0]!.t.at));
  for (const conv of order) await conversation(conv);

  async function conversation(conv: Conv): Promise<void> {
    const untrusted = conv.trust === "untrusted";
    const file = untrusted ? FILES.untrusted : conv.session.startsWith("_t") ? FILES.oneOff : FILES.owner;
    const base = agentValues(world, conv.agent);
    let values: Record<string, string> = { ...base, ...noteTime(conv.tasks[0]!.w?.started ?? conv.tasks[0]!.t.at, tz) };
    const harness = loadHarness(join(HERE, file), values);
    const agentJson = agentsOf(world).find((a) => a.id === conv.agent)!.json;
    const wire = new PineWire(wireConfig(world, base.MODEL_NAME, String(agentJson.thinking ?? cfg.defaults?.thinking ?? "medium")), { head: !untrusted });
    const pending = new Calls<Answer["toolCalls"][number]>({ same: (c, args) => JSON.stringify(normalise(c.args)) === JSON.stringify(normalise(args)) });
    const note: { key?: string } = {};
    const queue = [...conv.tasks];
    let current: { t: PlannedTask; w?: Obj; answer: string; tools: Set<string> } | undefined;
    let goal: { objective: string; until: number; round: number; idle: number } | undefined;
    let last: Obj[] | undefined; // the messages of the conversation's last request
    let stopNote = "";
    let n = 0;
    const end = (msg: string) => { stopNote = msg; return new HostEnd(msg); };
    rep.add(`conversation ${conv.key} (${file}): ${conv.tasks.length} task(s)`);

    /** A goal's judge after a round (goals.ts judge()); the next round's task when it is not met. */
    async function judge(): Promise<void> {
      if (!current || !goal) return;
      const jv = judgeValues(goal.objective, current.answer, current.tools.size);
      const h = loadHarness(join(HERE, FILES.judge), jv);
      const jw = new PineWire(wireConfig(world, base.MODEL_NAME, "off"), { head: false });
      let said = "";
      let asked = false;
      const host: Host = {
        async user() { const u = asked ? null : goal!.objective; asked = true; return u; },
        interrupts: () => [],
        hostValues: () => jv,
        async model(request: Request) {
          const r = exchange(jw.body(request), "judge", `${conv.key} goal round ${goal!.round}: judge`);
          const a = parseStream(r.response);
          said = a.text;
          return toFausth(a);
        },
        async call(id) {
          return { ok: false, error: `no binding ${id}` };
        },
      };
      await runRecorded(() => run(h, host), tally, () => "");
      const v = parseJudgement(said);
      const idle = current.tools.size ? 0 : goal.idle + 1;
      const most = Number(cfg.limits?.goalIdleRounds ?? 3);
      rep.add(`  goal round ${goal.round}: ${v?.verdict ?? "no verdict"}`);
      if (!v || v.verdict !== "continue" || (most > 0 && idle >= most) || goal.round >= goal.until) { goal = undefined; return; }
      goal = { ...goal, round: goal.round + 1, idle };
      const t: PlannedTask = { agent: conv.agent, session: conv.session, trust: "owner", kind: "notify", prompt: continuePrompt(goal.objective), at: 0, route: "goal" };
      queue.unshift({ t, w: matchTask(t) });
    }

    const host: Host = {
      async user() {
        if (current?.t.goal || (current && goal)) await judge();
        const next = queue.shift();
        if (!next) return null;
        current = { ...next, answer: "", tools: new Set() };
        if (next.t.goal) goal = { ...next.t.goal, round: 1, idle: 0 };
        // agents.ts: the taint of the task before the note; the clock when the task began.
        if (next.t.tainted && !values.TAINTED) values = { ...values, TAINTED: next.t.tainted };
        values = { ...values, ...noteTime(next.w?.started ?? next.t.at, tz), INTRODUCE: introducing.has(next.t) ? "1" : "" };
        return next.t.prompt.replace(/<(\/?)pine-note>/gi, "<$1pine_note>");
      },
      interrupts: () => [],
      hostValues: () => values,
      reasons: (tool, args) => piReasons(harness, tool, args),
      async model(request: Request) {
        const mine = wire.body(request);
        const prompt = current?.t.prompt ?? "";
        const prefer = (r: Rec) => (last ? prefixOf(last, r.body.messages as Obj[]) : userText((r.body.messages as Obj[]).at(-1)).endsWith(prompt));
        const r = exchange(mine, "agent", `${conv.key} request ${++n}`, prefer);
        last = r.body.messages as Obj[];
        const answer = parseStream(r.response);
        wire.answers.push(answer);
        pending.reply(answer.toolCalls);
        for (const c of answer.toolCalls) current?.tools.add(c.name);
        if (answer.toolCalls.length === 0 && current) current.answer = answer.text;
        return toFausth(answer);
      },
      async call(id: string, input: Json) {
        if (id === "pine_introduce") return introduceDecision(input as Obj, note);
        const c = pending.take(id, input);
        if (!c) throw new InfraFailure(`no recorded call of ${id} with these arguments`);
        for (const r of pool.unused("agent")) {
          const msg = toolResult(r.body, c.id);
          if (msg !== undefined) return { ok: true, result: String(msg) };
        }
        throw end(`the recording has no result for ${c.id} (${id}): pine's run ended before its next request`);
      },
    };
    await runRecorded(() => run(harness, host), tally, () => stopNote);
  }

  for (const x of wtasks.filter((x) => !x.used)) tally.problem(`pine's task ${x.w.id} (${x.w.agent}/${x.w.session}, ${x.w.kind}) has no task of the copy's: ${JSON.stringify(x.w.prompt).slice(0, 200)}`);
  for (const r of pool.unused()) tally.problem(`seq ${r.seq} (${r.kind}): pine sent it, the copy didn't`);
  rep.add(token(tally.problems, true, tally.sameBytes, tally.compared));
  return rep.finish(tally.problems === 0, opt.report);
}

// ---------- live ----------

async function live(opt: Record<string, string>): Promise<number> {
  const text = taskText(opt.task);
  if (!text || !opt["base-url"] || !opt.model) throw new Error("live needs --task, --base-url and --model");
  const home = opt.home ?? "/root/.pine";
  const agent = opt.agent ?? "main";
  const ws = `${home}/agents/${agent}/workspace`;
  const values: Record<string, string> = {
    AGENT: agent, PINE_HOME: home, WORKSPACE: ws, PROJECT_FILES: "", SOURCES: "", TAINTED: "", INTRODUCE: "",
    MODEL_NAME: opt.model, ...noteTime(Date.now(), Intl.DateTimeFormat().resolvedOptions().timeZone),
  };
  const harness = loadHarness(join(HERE, FILES.owner), values);
  const wire = new PineWire({ model: opt.model.split("/").slice(1).join("/") || opt.model, thinking: (opt.thinking ?? "high") as WireConfig["thinking"], contextWindow: 200000, maxTokens: 8192 }, { head: true });
  const key = process.env[opt["key-env"] ?? "PINE_MODEL_KEY"] ?? "";
  const url = `${opt["base-url"].replace(/\/+$/, "")}/chat/completions`;
  const retry = new Retry({ tries: 4, statuses: [NO_ANSWER, 429, ...Array.from({ length: 100 }, (_, i) => 500 + i)], wait: (n) => 2000 * 2 ** n });
  const note: { key?: string } = {};
  let asked = false;
  const host: Host = {
    async user() { const u = asked ? null : text; asked = true; return u; },
    interrupts: () => [],
    hostValues: () => values,
    reasons: (tool, args) => piReasons(harness, tool, args),
    async model(request: Request) {
      const res = await httpPost(url, JSON.stringify(wire.body(request)), { ...headers("agent", process.version), Authorization: `Bearer ${key}` }, { retry });
      if (res.status < 200 || res.status >= 300) throw new InfraFailure(res.status === NO_ANSWER ? res.text : `HTTP ${res.status}: ${res.text.slice(0, 300)}`);
      const a = parseStream(res.text);
      wire.answers.push(a);
      return toFausth(a);
    },
    async call(id: string, input: Json) {
      if (id === "pine_introduce") return introduceDecision(input as Obj, note);
      // This runner has no implementation of pine's tools: a smoke test only.
      if (opt["no-tools"] !== undefined) return { ok: true, result: "Tools are disabled in this smoke test." };
      return { ok: false, error: `pine's tool ${id} is not implemented in the bare runner (use --no-tools)` };
    },
  };
  return liveFinish(await run(harness, host), opt.log);
}

await main(process.argv.slice(2), {
  replay, live,
  usage: "usage: run.ts replay <recording.jsonl> [--world world.json] [--report FILE] | run.ts live --task <text|@file> --base-url <url> --model <provider/id> [--no-tools] [...]",
});
