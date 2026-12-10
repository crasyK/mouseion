// Bare runner for the pi 1.5.2 rebuild: harness.yaml on Fausth's TypeScript engine, pi's wire format (wire.ts)
// and pi's four tools (tools.ts).
//
//   run.ts live --task <text | @file> --base-url <url> --model <id> [--key-env NAME] [--cwd DIR] [--pkg DIR]
//               [--thinking off|minimal|low|medium|high] [--context-window N] [--max-tokens N] [--log FILE] [--no-tools]
//   run.ts replay <recording.jsonl> [--context-window N] [--max-tokens N] [--report FILE] [--session FILE]
//
// live runs a task for real. replay checks token identity against a recording of the original pi made by
// Mouseion's proxy: the copy gets pi's recorded answers and the tool results pi sent, and every request the copy
// builds is compared with the one pi sent (JSON-normalised, then byte for byte). Exit 0 when all match.
// Both modes compact like pi (compaction.ts): the summary requests are compared like the others, and the copy
// goes on with pi's recorded summary. --context-window must be the value in pi's models.json for that run.
import { readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { HostEnd, InfraFailure, run, type Host } from "#fausth/engine.js";
import type { Harness } from "#fausth/harness.js";
import type { Message, Request } from "#fausth/render.js";
import type { Json } from "#fausth/values.js";
import { toolResult } from "#lib/chat.js";
import { main, task as taskText } from "#lib/cli.js";
import { normalise, Tally } from "#lib/compare.js";
import { ALLOW, loadHarness as load } from "#lib/harness.js";
import { baseHost } from "#lib/host.js";
import { finish as liveFinish, NO_ANSWER, post as httpPost, Retry } from "#lib/live.js";
import { incomplete, readLines, requests, type RequestLine } from "#lib/recording.js";
import { Calls, runRecorded } from "#lib/replay.js";
import { Report, token } from "#lib/verdict.js";
import { PiCompactor, TOOL_IMAGE_PLACEHOLDER, type Cut, type SummaryCall } from "./compaction.js";
import { TOOLS, type ToolEnv } from "./tools.js";
import { parseStream, PiWire, toFausth, type Answer, type WireConfig } from "./wire.js";

const HERE = dirname(fileURLToPath(import.meta.url));

/**
 * pi-schema's reasons for arguments that fail a tool's schema (pi's agent-loop: "  - <path>: <message>" per line),
 * for the cases checked against pi's bundle: a missing required member ("missing") and a wrong type ("expected
 * <type>"). Other pi-schema messages aren't known; then the engine's own reasons (§8.1) are used.
 */
function piReasons(harness: Harness, tool: string, args: Json): string | null {
  const out: string[] = [];
  const walk = (schema: Record<string, unknown> | undefined, value: unknown, path: string): void => {
    if (!schema) return;
    const type = schema.type as string | undefined;
    const is = (t: string) => t === "object" ? typeof value === "object" && value !== null && !Array.isArray(value)
      : t === "array" ? Array.isArray(value) : t === "integer" ? Number.isInteger(value) : typeof value === t;
    if (type && !is(type)) {
      out.push(`${path || "root"}: expected ${type}`);
      return;
    }
    if (type === "object") {
      const v = value as Record<string, unknown>;
      for (const name of (schema.required as string[] | undefined) ?? []) if (!(name in v)) out.push(`${path ? `${path}.` : ""}${name}: missing`);
      for (const [name, sub] of Object.entries((schema.properties as Record<string, Record<string, unknown>> | undefined) ?? {})) {
        if (name in v) walk(sub, v[name], path ? `${path}.${name}` : name);
      }
    } else if (type === "array") {
      (value as unknown[]).forEach((x, i) => walk(schema.items as Record<string, unknown> | undefined, x, `${path}.${i}`));
    }
  };
  walk(harness.tools?.[tool]?.input as Record<string, unknown> | undefined, args, "");
  return out.length > 0 ? out.map((r) => `  - ${r}`).join("\n") : null;
}
const DEFAULT_PKG = "/usr/local/lib/node_modules/@earendil-works/pi-coding-agent";

/** The harness with the host's two values filled in (spec 0.7 §2.1; gap 6). */
function loadHarness(cwd: string, pkg: string): Harness {
  return load(join(HERE, "harness.yaml"), { PKG: pkg, CWD: cwd.replaceAll("\\", "/") });
}

/** The bindings both modes share: pi's compaction before a request, its check after each reply, and after the run's
 * last reply (the stop hook `after_run`: pi checks once more and may compact; nobody reads that summary in a one-shot
 * run). */
async function compaction(compactor: PiCompactor, id: string, input: Json): Promise<{ ok: true; result: unknown } | null> {
  if (id === "pi_compact") return { ok: true, result: await compactor.handle(input as never) };
  if (id === "pi_after_answer") return { ok: true, result: await compactor.afterAnswerDecision(input as never) };
  if (id === "pi_after_run") {
    const i = input as unknown as { context: Message[]; cut: Cut };
    await compactor.afterRun(i.context, i.cut);
    return ALLOW;
  }
  return null;
}

// ---------- live ----------

async function live(opt: Record<string, string>): Promise<number> {
  const task = taskText(opt.task);
  if (!task || !opt["base-url"] || !opt.model) throw new Error("live needs --task, --base-url and --model");
  const cwd = opt.cwd ?? process.cwd();
  const cfg: WireConfig = {
    model: opt.model,
    thinking: (opt.thinking ?? "medium") as WireConfig["thinking"],
    contextWindow: Number(opt["context-window"] ?? 128000),
    maxTokens: Number(opt["max-tokens"] ?? 16384),
  };
  const key = process.env[opt["key-env"] ?? "PI_API_KEY"] ?? "";
  const url = `${opt["base-url"].replace(/\/+$/, "")}/chat/completions`;
  const wire = new PiWire(cfg);
  const toolEnv: ToolEnv = {
    cwd,
    env: { PI_SESSION_ID: "bare-runner", PI_SESSION_FILE: "", PI_PROVIDER: "custom", PI_MODEL: cfg.model, PI_REASONING_LEVEL: cfg.thinking },
  };
  // the bare runner's own policy (not pi's): any failure sent again three times, 2 s doubling
  const retry = new Retry({ tries: 4, statuses: [NO_ANSWER, ...Array.from({ length: 300 }, (_, i) => 300 + i)], wait: (n) => 2000 * 2 ** n });
  const post = async (payload: unknown): Promise<Answer> => {
    const res = await httpPost(url, JSON.stringify(payload), { "Content-Type": "application/json", Authorization: `Bearer ${key}`, "User-Agent": "pi/1.5.2 (bare-runner)" }, { retry });
    if (res.status < 200 || res.status >= 300) throw new InfraFailure(res.status === NO_ANSWER ? res.text : `HTTP ${res.status}: ${res.text.slice(0, 300)}`);
    return parseStream(res.text);
  };
  const compactor = new PiCompactor(wire, (call: SummaryCall) => post(call.body));
  const harness = loadHarness(cwd, opt.pkg ?? DEFAULT_PKG);
  const host: Host = {
    ...baseHost(task),
    reasons: (tool, args) => piReasons(harness, tool, args),
    tokens: (input) => compactor.count(input as never),
    async model(request: Request) {
      const answer = await post(wire.body(request));
      wire.answers.push(answer); // a reply cut off below maxTokens: the post_response hook after_answer decides
      return toFausth(answer);
    },
    async call(id: string, input: Json) {
      const bound = await compaction(compactor, id, input);
      if (bound) return bound;
      // --no-tools: a smoke test on a machine where model-chosen commands must not run (not pi's behaviour)
      if (opt["no-tools"] !== undefined) return { ok: true, result: "Tools are disabled in this smoke test." };
      const tool = TOOLS[id as keyof typeof TOOLS];
      if (!tool) return { ok: false, error: `Tool ${id} not found` };
      return { ok: true, result: await tool(input as never, toolEnv) };
    },
  };
  const log = await run(harness, host);
  // The engine's log holds the compactions (replace_context); pi's file lists etc. go next to it.
  if (opt.log && compactor.compactions.length > 0) writeFileSync(`${opt.log}.compactions.json`, `${JSON.stringify(compactor.compactions, null, 2)}\n`);
  return liveFinish(log, opt.log);
}

// ---------- replay ----------

type Call = RequestLine & { request: Record<string, unknown>; raw: string; response: string;
  /** The stream broke off (Harbor's timeout, a dropped connection): pi never got this answer. */
  incomplete: boolean };

function readRecording(path: string): Call[] {
  return requests(readLines(path), { path: "/v1/chat/completions" }).map((e) => ({
    ...e, request: e.body, raw: e.req_text, response: String(e.resp_text ?? ""), incomplete: incomplete(e),
  }));
}

/**
 * Tool results from pi's session file, as pi sends them (text blocks joined by "\n", a run of images as one
 * placeholder, "(no tool output)" when empty). For a recording that ends during a compaction: the summary request
 * serialises the last tool results, which no later request of pi's carries.
 */
function readSessionToolResults(path: string): Map<string, string> {
  const out = new Map<string, string>();
  for (const line of readFileSync(path, "utf8").split("\n")) {
    if (!line.trim()) continue;
    const e = JSON.parse(line) as { type?: string; message?: { role?: string; toolCallId?: string; content?: { type: string; text?: string }[] } };
    const m = e.message;
    if (e.type !== "message" || m?.role !== "toolResult" || !m.toolCallId) continue;
    const parts: string[] = [];
    for (const b of m.content ?? []) {
      if (b.type === "text") parts.push(b.text ?? "");
      else if (b.type === "image" && parts.at(-1) !== TOOL_IMAGE_PLACEHOLDER) parts.push(TOOL_IMAGE_PLACEHOLDER);
    }
    const text = parts.join("\n");
    out.set(m.toolCallId, text.trim().length > 0 ? text : "(no tool output)");
  }
  return out;
}

/** A summary request has no tools and the summariser's system prompt; main requests carry pi's tools. */
function isSummaryRequest(r: Record<string, unknown>): boolean {
  const m = (r.messages as { role: string; content: unknown }[] | undefined)?.[0];
  return r.tools === undefined && typeof m?.content === "string" && m.content.startsWith("You are a context summarization assistant.");
}

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const all = readRecording(path);
  // pi resends a failed request unchanged; keep the successful calls, note the retries.
  const calls = all.filter((c) => c.status === 200);
  const notes: string[] = all.filter((c) => c.status !== 200).map((c) => `seq ${c.seq}: HTTP ${c.status}, retried`);
  notes.push(...calls.filter((c) => c.incomplete).map((c) => `seq ${c.seq}: the answer broke off (pi never got it)`));
  if (calls.length === 0) throw new Error("no successful /chat/completions calls in the recording");

  const first = calls[0]!.request as { model: string; messages: { role: string; content: unknown }[]; reasoning_effort?: string; max_completion_tokens?: number };
  const system = String(first.messages[0]?.content ?? "");
  const cwd = /<cwd>\n([\s\S]*?)\n<\/cwd>/.exec(system)?.[1] ?? "/";
  const pkg = /Main documentation: (.*)\/README\.md/.exec(system)?.[1] ?? DEFAULT_PKG;
  const userMsg = first.messages.find((m) => m.role === "user");
  const task = Array.isArray(userMsg?.content)
    ? (userMsg!.content as { type: string; text?: string }[]).filter((p) => p.type === "text").map((p) => p.text).join("")
    : String(userMsg?.content ?? "");
  const cfg: WireConfig = {
    model: first.model,
    thinking: (first.reasoning_effort ?? "off") as WireConfig["thinking"],
    contextWindow: Number(opt["context-window"] ?? 128000),
    maxTokens: Number(opt["max-tokens"] ?? first.max_completion_tokens ?? 16384),
  };
  const wire = new PiWire(cfg);
  const session = opt.session ? readSessionToolResults(opt.session) : undefined;
  const summaries = calls.filter((c) => isSummaryRequest(c.request)).length;
  const rep = new Report(
    `recording: ${path}`,
    `calls: ${calls.length} (${summaries} summary requests; ${all.length - calls.length} failed and retried)`,
    `context window ${cfg.contextWindow}, max tokens ${cfg.maxTokens}`,
    ...notes,
  );
  const report = rep.lines;
  const tally = new Tally("pi", report);
  let k = 0;
  const pending = new Calls<Answer["toolCalls"][number]>({ same: (c, args) => JSON.stringify(normalise(c.args)) === JSON.stringify(normalise(args)) });
  let stopNote = "";
  let missingToolResult = false;
  const fail = (msg: string) => { stopNote = msg; return new InfraFailure(msg); };
  const end = (msg: string) => { stopNote = msg; return new HostEnd(msg); };

  /** Compare the copy's next request with pi's and hand back pi's answer. */
  function exchange(mine: Record<string, unknown>, kind: string): Answer {
    const call = calls[k];
    if (!call) throw fail(`the copy sent request ${k + 1} (${kind}), but pi sent only ${calls.length}`);
    const theirs = isSummaryRequest(call.request);
    if (theirs !== (kind !== "main")) {
      tally.problem(`request ${k + 1} (seq ${call.seq}): the copy sends a ${kind} request, pi a ${theirs ? "summary" : "main"} request`);
      throw fail(theirs ? "pi compacted here and the copy didn't" : "the copy compacted here and pi didn't");
    }
    const label = kind === "main" ? "" : ` [summary: ${kind}]`;
    // Same JSON, then the bytes (key order and spacing can change how a server renders the prompt).
    tally.compare(`request ${k + 1} (seq ${call.seq})${label}`, mine, JSON.stringify(mine), call.request, call.raw);
    k++;
    if (call.incomplete) throw end(`pi's run ended during request ${k} (seq ${call.seq})`);
    return parseStream(call.response);
  }

  const compactor = new PiCompactor(wire, async (call: SummaryCall) => exchange(call.body, call.kind));
  let reported = 0;
  const noteCompactions = () => {
    for (const c of compactor.compactions.slice(reported)) {
      report.push(`compaction (${c.reason}) ${c.at}: ${c.tokensBefore} tokens before, ${c.keep} newest messages kept, summary ${c.summary.length} chars, files read ${c.readFiles.length}, modified ${c.modifiedFiles.length}`);
    }
    reported = compactor.compactions.length;
    report.push(...compactor.notes.splice(0));
  };

  const harness = loadHarness(cwd, pkg);
  const host: Host = {
    ...baseHost(task),
    reasons: (tool, args) => piReasons(harness, tool, args),
    tokens: (input) => compactor.count(input as never),
    async model(request: Request) {
      noteCompactions();
      const answer = exchange(wire.body(request), "main");
      wire.answers.push(answer); // a reply cut off below maxTokens: the post_response hook after_answer decides
      pending.reply(answer.toolCalls);
      return toFausth(answer);
    },
    async call(id: string, input: Json) {
      const bound = await compaction(compactor, id, input);
      if (bound) return bound;
      const c = pending.take(id, input);
      if (!c) throw fail(`no recorded call of ${id} with these arguments`);
      // pi's next main request carries the result (a summary request may come first)
      const msg = toolResult(calls.slice(k).find((x) => !isSummaryRequest(x.request))?.request, c.id);
      if (msg !== undefined) return { ok: true, result: String(msg) };
      const fromSession = session?.get(c.id);
      if (fromSession !== undefined) {
        report.push(`tool result for ${c.id} taken from pi's session file`);
        return { ok: true, result: fromSession };
      }
      const left = calls.length - k;
      missingToolResult = true;
      throw end(`the recording has no tool result for ${c.id}: pi's run ended before its next request`
        + (left > 0 ? ` (${left} later request(s) can't be rebuilt without it; --session <pi's session file> supplies it)` : ""));
    },
  };

  const ended = (await runRecorded(() => run(harness, host), tally, () => stopNote)).reason === "host_end";
  noteCompactions();
  // A run stopped during a compaction leaves summary requests whose input (the last tool results) no later
  // request carries: they can't be rebuilt, which is not a difference.
  let uncomparable = 0;
  if (k < calls.length) {
    const rest = calls.slice(k);
    if (ended && missingToolResult && rest.every((c) => isSummaryRequest(c.request))) {
      uncomparable = rest.length;
      report.push(`not comparable: ${rest.map((c) => `seq ${c.seq}`).join(", ")} (summary request(s) of a compaction pi was stopped in; they serialise a tool result no later request or file holds)`);
    } else {
      tally.problem(`the copy stopped after ${k} requests; pi sent ${calls.length}`);
    }
  }
  const n = compactor.compactions.length;
  rep.add(uncomparable > 0
    ? token(tally.problems, false, tally.sameBytes, k, { what: "compared requests", extra: `${uncomparable} not comparable; ${n} compactions` })
    : token(tally.problems, true, tally.sameBytes, calls.length, { extra: `${n} compactions` }));
  return rep.finish(tally.problems === 0, opt.report);
}

await main(process.argv.slice(2), {
  replay, live,
  usage: "usage: run.ts live --task <text|@file> --base-url <url> --model <id> [...] | run.ts replay <recording.jsonl> [...]",
});
