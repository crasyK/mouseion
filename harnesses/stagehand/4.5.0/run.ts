// Bare runner for the Stagehand 4.5.0 rebuild: harness.yaml on Fausth's TypeScript engine, Stagehand's wire (wire.ts)
// and the extension services' rules for which call comes next.
//
//   run.ts replay <recording.jsonl> --world <world.jsonl> [--report FILE] [--log FILE]
//   run.ts live ...   (refused: Stagehand's calls need a browser; Mouseion never starts one here)
//
// replay checks token identity against a recording of Stagehand (runs/2026-12-10-stagehand-rec1/) and the world log
// the driver wrote next to it (world.jsonl: per model call the page's hybrid snapshot and the params the extension
// handed the callback; per script step what Stagehand answered). The copy walks the script's steps as turns (the step
// is the user's message, never sent); for each primitive it decides the calls itself, as actService, observeService
// and extractService do (inference.ts): act = an Act call, a second Act call (step two) when the first named an
// element the snapshot's xpath map knows and set twoStep; observe = an Observation call; extract = an Extraction
// call, then a Metadata call over the parsed extraction. It builds each request from texts.yaml and the snapshot,
// compares it with the recorded one (JSON, then bytes, and the AI SDK's headers) and with the params the extension
// handed the callback (the same text), and reads the recorded reply as Stagehand reads it. The browser's side (the
// tree, the xpath map, whether an action ran) comes from the world log.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { InfraFailure, run, type Host } from "#fausth/engine.js";
import type { Request } from "#fausth/render.js";
import type { Json } from "#fausth/values.js";
import { main, writeLog } from "#lib/cli.js";
import { Tally } from "#lib/compare.js";
import { ALLOW, decision, loadHarness } from "#lib/harness.js";
import { readLines, requests, type RequestLine } from "#lib/recording.js";
import { Report, token, wireSequence } from "#lib/verdict.js";
import {
  body, describeAction, diffCombinedTrees, extractSchema, HEADERS, ReadError, readReply, SCHEMAS, trimTrailingTextNode, type Obj,
} from "./wire.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const TASKS = JSON.parse(readFileSync(join(HERE, "../../../runs/2026-12-10-stagehand-rec1/tasks.json"), "utf8")) as Obj[];
const DROPDOWN = "selectOptionFromDropdown";
const DRAG = "dragAndDrop";

type Kind = "act" | "step_two" | "observe" | "extract" | "metadata";
const NAME: Record<Kind, string> = { act: "Act", step_two: "Act", observe: "Observation", extract: "Extraction", metadata: "Metadata" };
type World = Obj & { kind: string; seq: number };
type Step = { op: string; instruction: string; schema?: Obj; entry: World };
type Snapshot = { tree?: string; xpathMap?: Record<string, string>; error?: string };
type Action = { selector: string; description: string; method: string; arguments: string[] };

/** The script's primitive steps from the world log (act_action steps act an observed element: no model call). */
function steps(world: World[], task: Obj): Step[] {
  const out: Step[] = [];
  const byInstruction = new Map<string, Obj>();
  for (const s of task.steps as Obj[]) byInstruction.set(s.instruction as string, s);
  for (const e of world) {
    if (e.kind !== "step" || e.op === "act_action") continue;
    const planned = (task.steps as Obj[]).find((s) => s.op === e.op && (s.instruction === e.instruction || s.instruction === "{query}"));
    if (!planned) throw new Error(`world step ${e.seq}: ${String(e.op)} "${String(e.instruction)}" is not in tasks.json's ${String(task.name)}`);
    out.push({ op: e.op as string, instruction: e.instruction as string, schema: planned.schema as Obj | undefined, entry: e });
  }
  return out;
}

/** actService normalizeActInferenceElement: the element's xpath from the snapshot's map, else no action. */
function normalise(element: Obj, xpathMap: Record<string, string>): Action | undefined {
  const xpath = trimTrailingTextNode(xpathMap[element.elementId as string]);
  if (!xpath) return undefined;
  let args = element.arguments as string[];
  if (element.method === DRAG && args.length > 0) {
    const target = args[0];
    if (!target || !/^\d+-\d+$/.test(target)) return undefined;
    const targetXpath = trimTrailingTextNode(xpathMap[target]);
    if (!targetXpath) return undefined;
    args = [`xpath=${targetXpath}`, ...args.slice(1)];
  }
  return { selector: `xpath=${xpath}`, description: element.description as string, method: element.method as string, arguments: args };
}

class Replay implements Host {
  readonly tally = new Tally("recorded");
  readonly report: string[] = [];
  readonly sent: [string, string, string][] = [];
  private n = 0;              // the next request
  private stepIndex = -1;
  private kind: Kind = "act";
  private values: Record<string, string> = { ACTION: "", PREVIOUS_ACTION: "", INSTRUCTION: "", DOM: "", EXTRACTED: "" };
  private firstTree = "";
  private schema: Obj = {};
  private pendingAction: Action | undefined;

  constructor(readonly model_: string, readonly recorded: RequestLine[], readonly calls: World[], readonly results: World[], readonly plan: Step[]) {}

  async user(): Promise<string | null> {
    this.stepIndex++;
    const step = this.plan[this.stepIndex];
    if (!step) return null;
    this.kind = step.op === "act" ? "act" : step.op === "observe" ? "observe" : "extract";
    this.prepare(step);
    return `${step.op}: ${step.instruction}`;
  }

  /** The host's values for the call about to be made (the hook `call` fills `with` with them). */
  private prepare(step: Step): void {
    const snap = this.snapshot();
    const tree = snap?.tree ?? "";
    const v = this.values;
    v.INSTRUCTION = step.instruction;
    if (this.kind === "act") {
      v.ACTION = step.instruction; v.DOM = tree; this.firstTree = tree; this.schema = SCHEMAS.Act;
    } else if (this.kind === "step_two") {
      const changed = diffCombinedTrees(this.firstTree, tree);
      v.DOM = changed.trim() ? changed : tree; this.schema = SCHEMAS.Act;
    } else if (this.kind === "observe") {
      v.DOM = tree; this.schema = SCHEMAS.Observation;
    } else if (this.kind === "extract") {
      v.DOM = tree; this.schema = extractSchema(step.schema!);
    } else {
      v.DOM = ""; this.schema = SCHEMAS.Metadata;
    }
  }

  private snapshot(): Snapshot | undefined {
    if (this.kind === "metadata") return undefined;
    const c = this.calls[this.n];
    return c ? (c.snapshot as Snapshot) : undefined;
  }

  hostValues(): Record<string, unknown> { return { ...this.values }; }

  async call(id: string, input: Json): Promise<unknown> {
    const i = input as Obj;
    const w = i.with as Record<string, string>;
    if (id === "stagehand_call") {
      const key = this.kind;
      return decision("replace_context", { system: w[`${key}_system` === "step_two_system" ? "act_system" : `${key}_system`], messages: [{ role: "user", text: w[`${key}_user`] }] });
    }
    if (id === "stagehand_reply") return this.reply((i.reply as Obj).text as string);
    return { ok: false, error: `no binding ${id}` };
  }

  /** The services' reading of a reply; `retry` for the primitive's next call, else `allow`. */
  private reply(text: string): unknown {
    const step = this.plan[this.stepIndex]!;
    const result = this.results[this.n - 1];
    let value: unknown;
    try {
      value = readReply(this.schema, text);
    } catch (e) {
      if (!(e instanceof ReadError)) throw e;
      this.report.push(`  request ${this.n}: the reply fails Stagehand's read (${e.message}); the primitive fails${result?.error ? " (so did the callback)" : " (the callback didn't fail: a difference)"}`);
      if (!result?.error) this.tally.problem(`request ${this.n}: the copy fails a reply the callback read`);
      return ALLOW;
    }
    if (result?.error) this.tally.problem(`request ${this.n}: the callback failed (${String(result.error).split("\n")[0]}) on a reply the copy reads`);
    const v = value as Obj;
    if (this.kind === "extract") {
      // inference.extract: the Metadata call over the parsed extraction, JSON.stringify(data, null, 2)
      this.kind = "metadata";
      this.values.EXTRACTED = JSON.stringify(v, null, 2);
      this.prepare(step);
      return decision("retry");
    }
    if (this.kind === "act" && v.action !== null && v.twoStep === true) {
      const snap = (this.calls[this.n - 1]!.snapshot as Snapshot);
      const action = normalise(v.action as Obj, snap.xpathMap ?? {});
      if (action) {
        // the browser acts (the world), then the second call
        this.values.PREVIOUS_ACTION = describeAction(action);
        this.kind = "step_two";
        this.prepare(step);
        return decision("retry");
      }
    }
    return ALLOW;
  }

  interrupts(): [] { return []; }

  async model(request: Request): Promise<unknown> {
    const i = this.n++;
    const rec = this.recorded[i];
    const label = `request ${i + 1} (${NAME[this.kind]}${this.kind === "step_two" ? ", step two" : ""})`;
    if (request.messages.length !== 1 || request.messages[0]!.role !== "user") throw new InfraFailure(`${label}: the context isn't one user message`);
    const user = String((request.messages[0] as Obj).content ?? (request.messages[0] as Obj).text);
    const mine = body(this.model_, NAME[this.kind], this.schema, request.system, user);
    this.sent.push(["POST", "/v1/chat/completions", mine]);
    if (!rec) {
      this.tally.problem(`${label}: the copy sends a request the recording doesn't have`);
      throw new InfraFailure("no recorded request");
    }
    const headers = (rec.req_headers ?? {}) as Record<string, string>;
    const extra = Object.entries(HEADERS).filter(([k, val]) => headers[k] !== val).map(([k, val]) => `header ${k}: ${val} (copy) vs ${headers[k]} (recorded)`);
    this.tally.compare(label, JSON.parse(mine), mine, rec.body, rec.req_text, { extra });
    // the world log's params: what the extension handed the callback (the same system and user text)
    const call = this.calls[i];
    if (!call) this.tally.problem(`${label}: no call in the world log`);
    else {
      const p = call.params as Obj;
      const u = ((p.messages as Obj[])[0]!.content as Obj).text;
      if (call.name !== NAME[this.kind] || p.systemPrompt !== request.system || u !== user) {
        this.tally.problem(`${label}: the world log's call ${String(call.n)} (${String(call.name)}) isn't the copy's`);
      }
    }
    const resp = JSON.parse(rec.resp_text as string) as Obj;
    const message = ((resp.choices as Obj[])[0]!.message ?? {}) as Obj;
    return { text: typeof message.content === "string" ? message.content : "", tool_calls: [], finish: "stop" };
  }
}

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  if (!opt.world) throw new Error("replay needs --world <world.jsonl>");
  const lines = readLines(path);
  const recorded = requests(lines, { method: "POST", suffix: "/chat/completions" });
  const world = readFileSync(opt.world, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l) as World);
  const start = world.find((e) => e.kind === "start");
  if (!start) throw new Error("the world log has no start");
  const task = TASKS.find((t) => t.name === start.task);
  if (!task) throw new Error(`no task ${String(start.task)} in tasks.json`);
  const calls = world.filter((e) => e.kind === "call");
  const results = world.filter((e) => e.kind === "result");
  const plan = steps(world, task);
  const host = new Replay(start.model as string, recorded, calls, results, plan);
  const harness = loadHarness(join(HERE, "harness.yaml"));
  const report = new Report(`Stagehand 4.5.0 replay of ${path} (task ${String(task.name)}, ${plan.length} primitive steps, ${recorded.length} recorded requests)`);
  let log;
  try {
    log = await run(harness, host);
  } catch (e) {
    host.tally.problem(`the copy's run failed: ${e instanceof Error ? e.message : String(e)}`);
  }
  if (host.sent.length < recorded.length) host.tally.problem(`${recorded.length - host.sent.length} recorded request(s) the copy doesn't send`);
  for (const c of calls) {
    const snap = c.snapshot as Snapshot;
    if (snap?.error) host.tally.problem(`world call ${String(c.n)}: the snapshot failed (${snap.error.split("\n")[0]})`);
  }
  report.add(...host.tally.lines, ...host.report);
  const all = lines.filter((e) => e.method).map((e) => [e.method as string, e.url_path as string ?? e.path as string, e.req_text as string ?? ""] as [string, string, string]);
  const w = wireSequence(host.sent, all, true, "recorded");
  report.add(token(host.tally.problems, true, host.tally.sameBytes, host.tally.compared), ...w.lines);
  writeLog(opt.log, log);
  return report.finish(host.tally.problems === 0 && w.ok, opt.report);
}

async function live(): Promise<number> {
  console.error("live is not built: Stagehand's calls need its extension in a browser (runs/2026-12-10-stagehand-rec1/ records them)");
  return 2;
}

await main(process.argv.slice(2), { replay, live });
