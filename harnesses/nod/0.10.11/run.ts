// Bare runner for the Nod 0.10.11 rebuild: the Fausth harnesses of this folder on Fausth's TypeScript engine and
// Nod's wire (wire.ts).
//
//   run.ts replay <recording.jsonl> [--world world.jsonl] [--report FILE]
//   run.ts live --task <text|@file> --base-url <url> --model <id> [--key-env NAME] [--no-tools] [--log FILE]
//
// replay checks token identity against a recording of Nod (Mouseion's proxy, runs/2026-12-10-nod-rec1/) and the log
// the run's driver wrote at Nod's ports (world.jsonl: each agent the server opened with its system prompt, owner
// context and workspace, each request message it gave the agent, each curator call). The copy replays the
// conversation as one Fausth run (harness.yaml), a turn per message Nod gave its agent, and each curator call as a
// run of curator.yaml; each request it builds is compared with the one Nod sent (JSON, then bytes, and the headers).
// Curator calls run in parallel with the agent and with each other, so a request is matched with the recorded one it
// equals, else with the next recorded one of its kind (whose difference is reported).
//
// live is a smoke test of one owner's message, with tools or (--no-tools) without; never against Nod's own tools.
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
import { readLines, requests, urlPath } from "#lib/recording.js";
import { Calls, runRecorded } from "#lib/replay.js";
import { Report, token } from "#lib/verdict.js";
import { headers, NodWire, parseStream, toFausth, type Answer, type WireConfig } from "./wire.js";

const HERE = dirname(fileURLToPath(import.meta.url));
type Obj = Record<string, unknown>;

/** The tools as Nod declares them (harness.yaml's order) and the deferred ones among them. */
const DIRECT = JSON.parse(readFileSync(join(HERE, "checks", "direct-tools.json"), "utf8")) as string[];
/** Tools a call activates beside itself (src/runtime/tools: browser's companions). */
const COMPANIONS: Record<string, string[]> = { nod_browser: ["sign_in", "pay", "browser_run"], browser_run: ["nod_browser", "sign_in", "pay"] };
const loadedKey = (name: string) => `LOADED_${name.toUpperCase()}`;

/** pi-schema's reasons for arguments that fail a tool's schema (as harnesses/pi/1.5.2/run.ts). */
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
      for (const [name, sub] of Object.entries((schema.properties as Obj | undefined) ?? {})) if (name in v) walk(sub as Obj, v[name], path ? `${path}.${name}` : name);
    } else if (type === "array") (value as unknown[]).forEach((x, i) => walk(schema.items as Obj | undefined, x, `${path}.${i}`));
  };
  walk(harness.tools?.[tool]?.input as Obj | undefined, args, "");
  return out.length > 0 ? out.map((r) => `  - ${r}`).join("\n") : null;
}

/** The model's limits as Nod's compatible-endpoint entry sets them (models.ts): the catalogue's context length,
 * maxTokens min(32768, half of it). */
function modelLimits(catalogue: string | undefined, model: string): { contextWindow: number; maxTokens: number } {
  let contextWindow = 128000;
  try {
    const m = ((JSON.parse(catalogue ?? "{}") as Obj).data as Obj[] | undefined)?.find((x) => x.id === model);
    if (m && typeof m.context_length === "number") contextWindow = m.context_length;
  } catch { /* the default */ }
  return { contextWindow, maxTokens: Math.min(32768, Math.floor(contextWindow / 2)) };
}

/** The deferred tools a nod_tool_search result says it loaded ("Loaded N tools. ...:\n- name: description"). */
function loadedBy(result: string): string[] {
  if (!/^Loaded \d+ tools?\b/.test(result)) return [];
  return [...result.matchAll(/^- ([A-Za-z0-9_]+): /gm)].map((m) => m[1]!);
}

/** nod_card_aside: send_message's prepareArguments (setCardAside), before pi checks the arguments. */
function cardAside(input: Obj): unknown {
  const args = (input.call as Obj).args;
  if (!args || typeof args !== "object" || Array.isArray(args)) return ALLOW;
  const { presentation, nodCard: _ignored, ...rest } = args as Obj;
  const aside = presentation === undefined ? rest : { ...rest, nodCard: presentation };
  if (JSON.stringify(aside) === JSON.stringify(args)) return ALLOW;
  return decision("modify", { args: aside, shown: "model" });
}

/** send_message's restoreCard: what Nod's tool runs with. */
function restoreCard(args: Obj): Obj {
  const { nodCard, ...rest } = args;
  return nodCard === undefined ? rest : { ...rest, presentation: nodCard };
}

// ---------- the recording ----------

type Kind = "agent" | "curator";
interface Rec { seq: number; body: Obj; raw: string; response: string; headers: Obj; kind: Kind; used: boolean; abandoned: boolean }

class Pool {
  constructor(readonly recs: Rec[]) {}
  unused(kind?: Kind): Rec[] { return this.recs.filter((r) => !r.used && (!kind || r.kind === kind)); }
  take(mine: Obj, kind: Kind): Rec | undefined {
    const text = JSON.stringify(mine);
    const norm = JSON.stringify(normalise(mine));
    const left = this.unused(kind);
    const r = left.find((x) => x.raw === text) ?? left.find((x) => JSON.stringify(normalise(x.body)) === norm) ?? left[0];
    if (r) r.used = true;
    return r;
  }
}

interface WorldLine extends Obj { kind: string; t: number; seq?: number; name?: string; args?: unknown[]; open?: number }

// ---------- replay ----------

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const worldPath = opt.world ?? path.replace(/\.jsonl$/, ".world.jsonl");
  const world = readFileSync(worldPath, "utf8").split("\n").filter((l) => l.trim()).map((l) => JSON.parse(l) as WorldLine);
  const lines = readLines(path);
  const all = requests(lines, { suffix: "/chat/completions" });
  // A request Nod abandoned (client_disconnected: a curator call the turn no longer waited for) is compared too.
  const ok = all.filter((e) => e.status === 200 || (e.status == null && e.client_disconnected));
  const failed = all.filter((e) => !ok.includes(e));
  const kindOf = (b: Obj): Kind => (Array.isArray(b.tools) && b.tools.length > 0 ? "agent" : "curator");
  const pool = new Pool(ok.map((e) => ({ seq: Number(e.seq), body: e.body, raw: e.req_text, response: String(e.resp_text ?? ""), headers: (e.req_headers ?? {}) as Obj, kind: kindOf(e.body), used: false, abandoned: e.status !== 200 })));
  const node = String(pool.recs[0]?.headers["x-stainless-runtime-version"] ?? process.version);
  const scenario = world.find((w) => w.kind === "scenario");
  const opens = world.filter((w) => w.kind === "agent-open");
  const prompts = world.filter((w) => w.kind === "agent-prompt");
  const curators = world.filter((w) => w.kind === "app-call" && String(w.name).endsWith("Curator.curate"));
  const modelLine = world.find((w) => w.kind === "model") as Obj | undefined;
  const model = String(((modelLine?.selection ?? {}) as Obj).modelId ?? pool.recs[0]?.body.model ?? "");
  const catalogue = lines.find((e) => e.method === "GET" && urlPath(e).endsWith("/models") && e.status === 200)?.resp_text;
  const limits = modelLimits(catalogue, model);

  const rep = new Report(
    `recording: ${path}`,
    `world: ${worldPath} (errand ${String(scenario?.id ?? "?")})`,
    `chat requests: ${ok.length} (${pool.recs.filter((r) => r.kind === "agent").length} the agent's, ${pool.recs.filter((r) => r.kind === "curator").length} curators', ${pool.recs.filter((r) => r.abandoned).length} abandoned by Nod); ${failed.length} failed and sent again; agent turns ${opens.length}, curator calls ${curators.length}`,
    ...pool.recs.filter((r) => r.abandoned).map((r) => `seq ${r.seq}: abandoned by Nod before an answer (the copy's request is compared, its run ends there)`),
    ...failed.map((e) => `seq ${e.seq}: HTTP ${e.status}, sent again`),
  );
  const tally = new Tally("Nod", rep.lines);

  // Endpoint discovery (models.ts): the catalogue, then two probes the proxy answers 404; no body, compared by path.
  const gets = lines.filter((e) => e.method === "GET").map((e) => urlPath(e));
  const wantGets = ["/v1/models", "/api/version", "/api/v1/models"];
  if (JSON.stringify(gets) !== JSON.stringify(wantGets)) tally.problem(`Nod's GET requests ${JSON.stringify(gets)}, the copy's ${JSON.stringify(wantGets)}`);
  else rep.add(`endpoint discovery: ${gets.length} GET requests as the copy's (${gets.join(", ")})`);

  const exchange = (mine: Obj, kind: Kind, label: string, timeout = 1800): Rec => {
    const r = pool.take(mine, kind);
    if (!r) throw new InfraFailure(`${label}: the copy sends a ${kind} request Nod didn't send`);
    const want = headers(node, timeout);
    const extra = Object.entries(want).filter(([k, v]) => r.headers[k] !== undefined && r.headers[k] !== v).map(([k, v]) => `header ${k}: ${JSON.stringify(v)} (copy) vs ${JSON.stringify(r.headers[k])} (Nod)`);
    if (Object.keys(r.headers).length > 0) for (const k of Object.keys(want)) if (r.headers[k] === undefined) extra.push(`header ${k}: only in the copy's`);
    tally.compare(`${label} (seq ${r.seq})`, mine, JSON.stringify(mine), r.body, r.raw, { extra });
    return r;
  };

  // 1. Curator calls: one tool-less request each, from the port's log.
  const harnessCurator = join(HERE, "curator.yaml");
  for (const c of curators) {
    const a = (c.args?.[0] ?? {}) as Obj;
    const task = String(a.task);
    const bounded = ["classify", "attention", "activity"].includes(task);
    const values = { INSTRUCTIONS: String(a.instructions) };
    const harness = loadHarness(harnessCurator, values);
    const wire = new NodWire({ model, thinking: "low", contextWindow: limits.contextWindow, maxTokens: bounded ? 512 : task === "ideas" ? 2048 : 8192 }, { stringUser: true });
    let asked = false;
    let note = "";
    const host: Host = {
      async user() { const u = asked ? null : JSON.stringify(a.input); asked = true; return u; },
      interrupts: () => [],
      hostValues: () => values,
      async model(request: Request) {
        const r = exchange(wire.body(request), "curator", `curator ${task} (port seq ${c.seq})`, bounded ? 10 : 1800);
        if (r.abandoned) { note = `Nod abandoned curator ${task} (seq ${r.seq}) before an answer`; throw new HostEnd(note); }
        return toFausth(parseStream(r.response));
      },
      async call(id) { return { ok: false, error: `no binding ${id}` }; },
    };
    await runRecorded(() => run(harness, host), tally, () => note);
  }

  // 2. The conversation: one Fausth run, a turn per agent the server opened.
  if (opens.length > 0) await conversation();

  async function conversation(): Promise<void> {
    const first = opens[0]!;
    const fo = first.options as Obj;
    if (fo.automatic || (fo.lighterEffort !== true)) tally.problem(`the agent ran ${fo.automatic ? "automatic work" : "without the lighter effort"}: the rebuild covers a conversation's turns in chat`);
    const threads = new Set(opens.map((o) => String((o.options as Obj).threadId)));
    if (threads.size > 1) tally.problem(`the server opened agents for ${threads.size} threads: the rebuild replays one conversation`);
    const ws = String((first.workspace as Obj | undefined)?.path ?? "");
    let values: Record<string, string> = { WORKSPACE: ws, OWNER_CONTEXT: String(fo.ownerContext ?? "") };
    for (const name of DECLARED) if (!DIRECT.includes(name)) values[loadedKey(name)] = "";
    const harness = loadHarness(join(HERE, "harness.yaml"), values);
    const wire = new NodWire({ model, thinking: "low", contextWindow: limits.contextWindow, maxTokens: limits.maxTokens });
    const pending = new Calls<Answer["toolCalls"][number]>({ same: (c, args) => JSON.stringify(normalise(c.args)) === JSON.stringify(normalise(args)) });
    const active = new Set(DIRECT);
    const activate = (names: string[]) => {
      for (const n of names) {
        if (active.has(n)) continue;
        if (!DECLARED.includes(n)) { tally.problem(`deferred tool ${n} is not in the copy's tools (checks/collect-tools.py)`); continue; }
        active.add(n);
        wire.order!.push(n);
        values = { ...values, [loadedKey(n)]: "1" };
      }
    };
    const turns = opens.map((o) => ({ open: o, prompt: prompts.find((p) => p.open === o.open) }));
    let turn = -1;
    let n = 0;
    let stopNote = "";
    const end = (msg: string) => { stopNote = msg; return new HostEnd(msg); };
    rep.add(`conversation ${String(fo.threadId)}: ${turns.length} turn(s)`);

    const host: Host = {
      async user() {
        const next = turns[++turn];
        if (!next) return null;
        const o = next.open.options as Obj;
        if (turn > 0 && String(o.systemPrompt) !== String(fo.systemPrompt)) tally.problem(`turn ${turn + 1}: Nod's system prompt changed`);
        // A new turn opens a new pi session: the active tools in the order Nod declares them (getCurrentTools).
        wire.order = DECLARED.filter((x) => active.has(x));
        values = { ...values, OWNER_CONTEXT: String(o.ownerContext ?? "") };
        if (!next.prompt) throw end(`turn ${turn + 1}: no request message in the port's log`);
        return String((next.prompt.args as unknown[])[0]);
      },
      interrupts: () => [],
      hostValues: () => values,
      reasons: (tool, args) => piReasons(harness, tool, args),
      async model(request: Request) {
        const r = exchange(wire.body(request), "agent", `agent request ${++n} (turn ${turn + 1})`);
        if (r.abandoned) throw end(`Nod abandoned agent request ${n} (seq ${r.seq})`);
        const answer = parseStream(r.response);
        wire.answers.push(answer);
        pending.reply(answer.toolCalls);
        return toFausth(answer);
      },
      async call(id: string, input: Json) {
        if (id === "nod_card_aside") return cardAside(input as Obj);
        const c = pending.take(id, id === "send_message" ? restoreCard(input as Obj) as Json : input);
        if (!c) throw new InfraFailure(`no recorded call of ${id} with these arguments`);
        for (const r of pool.unused("agent")) {
          const msg = toolResult(r.body, c.id);
          if (msg === undefined) continue;
          const text = String(msg);
          if (id === "nod_tool_search") activate(loadedBy(text));
          if (COMPANIONS[id]) activate(COMPANIONS[id]!.filter((x) => DECLARED.includes(x)));
          return { ok: true, result: text };
        }
        throw end(`the recording has no result for ${c.id} (${id}): Nod's turn ended before its next request`);
      },
    };
    await runRecorded(() => run(harness, host), tally, () => stopNote);
  }

  for (const r of pool.unused()) tally.problem(`seq ${r.seq} (${r.kind}): Nod sent it, the copy didn't`);
  rep.add(token(tally.problems, true, tally.sameBytes, tally.compared));
  return rep.finish(tally.problems === 0, opt.report);
}

/** harness.yaml's tools in member order. */
const DECLARED = [...readFileSync(join(HERE, "harness.yaml"), "utf8").split(/^tools:$/m)[1]!.matchAll(/^  ([a-z_]+): \{\$include/gm)].map((m) => m[1]!);

// ---------- live ----------

async function live(opt: Record<string, string>): Promise<number> {
  const text = taskText(opt.task);
  if (!text || !opt["base-url"] || !opt.model) throw new Error("live needs --task, --base-url and --model");
  const values: Record<string, string> = { WORKSPACE: "/workspace/live", OWNER_CONTEXT: "" };
  for (const name of DECLARED) if (!DIRECT.includes(name)) values[loadedKey(name)] = "";
  const harness = loadHarness(join(HERE, "harness.yaml"), values);
  const wire = new NodWire({ model: opt.model, thinking: "low", contextWindow: 128000, maxTokens: 32768 });
  const key = process.env[opt["key-env"] ?? "NOD_MODEL_KEY"] ?? "";
  const url = `${opt["base-url"].replace(/\/+$/, "")}/chat/completions`;
  const retry = new Retry({ tries: 4, statuses: [NO_ANSWER, 429, ...Array.from({ length: 100 }, (_, i) => 500 + i)], wait: (k) => 2000 * 2 ** k });
  let asked = false;
  const host: Host = {
    async user() { const u = asked ? null : text; asked = true; return u; },
    interrupts: () => [],
    hostValues: () => values,
    reasons: (tool, args) => piReasons(harness, tool, args),
    async model(request: Request) {
      const res = await httpPost(url, JSON.stringify(wire.body(request)), { ...headers(process.version), Authorization: `Bearer ${key}` }, { retry });
      if (res.status < 200 || res.status >= 300) throw new InfraFailure(res.status === NO_ANSWER ? res.text : `HTTP ${res.status}: ${res.text.slice(0, 300)}`);
      const a = parseStream(res.text);
      wire.answers.push(a);
      return toFausth(a);
    },
    async call(id: string) {
      // This runner has no implementation of Nod's tools: a smoke test only.
      if (opt["no-tools"] !== undefined) return { ok: true, result: "Tools are disabled in this smoke test." };
      return { ok: false, error: `Nod's tool ${id} is not implemented in the bare runner (use --no-tools)` };
    },
  };
  return liveFinish(await run(harness, host), opt.log);
}

await main(process.argv.slice(2), {
  replay, live,
  usage: "usage: run.ts replay <recording.jsonl> [--world world.jsonl] [--report FILE] | run.ts live --task <text|@file> --base-url <url> --model <id> [--no-tools] [...]",
});
