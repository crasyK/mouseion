// Bare runner for the Kilo CLI 7.8.32 rebuild: harness.yaml (+ title.yaml) on Fausth's TypeScript engine, Kilo's
// Chat Completions wire (wire.ts), its hook bindings (kilo.ts) and stub tools (tools.ts); recordings, comparison,
// verdicts, flags and harness loading from Mouseion's runner library (lib/ts).
//
//   run.ts replay <recording.jsonl> [--report FILE] [--log FILE]
//   run.ts live --task <text|@file> --base-url <url> --model <id> [--key-env NAME] [--provider kit] [--effort high]
//               [--max-tokens 32000] [--cwd DIR] [--git] [--config-home DIR] [--log FILE] [--no-tools]
//
// replay checks a recording of the original Kilo made by Mouseion's proxy (or by checks/capture.py, which runs Kilo's
// shipped binary offline through a test instance of the proxy): the copy gets Kilo's recorded answers and the tool
// results Kilo sent, and every model request the copy builds, main and title, is compared with the one Kilo sent
// (JSON-normalised, then byte for byte). Kilo sends its title after the last reply and exits soon after, so a
// recording may hold the title complete, cut off (the proxy writes the abandoned request) or not at all: all three
// are as recorded (NOTES.md gap 7). Exit 0 when all match. Never run `live` with tools on a machine you care about;
// the tools are stubs anyway, and `--no-tools` answers every call with a fixed text. MIT, (c) 2026 Kilo Code,
// (c) 2025 opencode.
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { HostEnd, InfraFailure, run, type Host } from "#fausth/engine.js";
import type { Harness } from "#fausth/harness.js";
import { harnessBinding } from "#fausth/launch.js";
import type { Log } from "#fausth/log.js";
import type { Request } from "#fausth/render.js";
import { canonical, type Json } from "#fausth/values.js";
import { toolResult } from "#lib/chat.js";
import { main as cli, task as taskText } from "#lib/cli.js";
import { Tally } from "#lib/compare.js";
import { ALLOW as allow, loadHarness, promptTemplate } from "#lib/harness.js";
import { baseHost } from "#lib/host.js";
import { finish as liveFinish, post as httpPost } from "#lib/live.js";
import { readLines, summary, urlPath } from "#lib/recording.js";
import { Calls, finish, runRecorded } from "#lib/replay.js";
import { Report } from "#lib/verdict.js";
import { inputCheck, inputRepair, isKiloError, liveReasons, titleText, toolNames, type Repaired } from "./kilo.js";
import { hostValuesFrom, liveHostValues, messageTime, type HostValues } from "./loader.js";
import { runTool } from "./tools.js";
import { KiloWire, parseStream, toFausth, type Answer, type WireConfig } from "./wire.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const HARNESS = join(HERE, "harness.yaml");
const TITLE_SYSTEM_START = "You are a title generator";
const TITLE_EFFORT = "none"; // ProviderTransform.smallOptions for a model marked `reasoning: true`

/** The hook bindings both modes share; anything else is a tool. `rejectText`: Kilo's text for a call the input
 * hook made {"value": …}. */
const repaired: Repaired = { args: null };
function hookCall(harness: Harness, id: string, input: Json, rejectText: (tool: string, args: Json) => string | null = () => null): unknown | undefined {
  if (id === "kilo_tool_names") return toolNames(harness, input);
  if (id === "kilo_input") return inputRepair(input, repaired);
  if (id === "kilo_input_check") return inputCheck(input, repaired, rejectText);
  if (id === "save_title") return allow;
  return undefined;
}

// ---------- live ----------

async function live(opt: Record<string, string>): Promise<number> {
  const task = taskText(opt.task);
  if (!task || !opt["base-url"] || !opt.model) throw new Error("live needs --task, --base-url and --model");
  const providerID = opt.provider ?? "kit";
  const cfg: WireConfig = { model: opt.model, maxTokens: Number(opt["max-tokens"] ?? 32000), effort: opt.effort ?? "high" };
  const wire = new KiloWire(cfg, Date.now); // Kilo's store order follows the wall clock (NOTES.md gap 16)
  const key = process.env[opt["key-env"] ?? "MOUSEION_PROXY_KEY"] ?? "";
  const url = `${opt["base-url"].replace(/\/+$/, "")}/chat/completions`;
  const session = `ses_bare${Date.now().toString(16)}`;
  const headers = {
    "content-type": "application/json", authorization: `Bearer ${key}`,
    "user-agent": "Kilo-Code/7.8.32 ai-sdk/provider-utils/4.0.33 runtime/node", "http-referer": "https://kilocode.ai",
    "x-session-affinity": session, "x-session-id": session, "x-title": "Kilo Code",
  };
  // one try each: Kilo's retries (below) also send again an answer whose stream carries an error
  const post = async (payload: unknown): Promise<{ status: number; answer: Answer }> => {
    const res = await httpPost(url, JSON.stringify(payload), headers);
    return { status: res.status, answer: parseStream(res.text) };
  };
  const cwd = opt.cwd ?? process.cwd();
  const values: HostValues = liveHostValues(cwd, opt.model, providerID, opt.git !== undefined, opt["config-home"] ?? `${process.env.HOME}/.config`);
  const harness = loadHarness(HARNESS, values);
  const titleHost: Host = {
    ...baseHost(null),
    async model(request: Request) {
      for (let attempt = 0; ; attempt++) {
        const r = await post(wire.titleBody(request, TITLE_EFFORT)).catch(() => undefined);
        if (r && r.status === 200 && !r.answer.error) return toFausth(r.answer);
        if (attempt >= 2) throw new InfraFailure("title request failed");
        await new Promise((res) => setTimeout(res, 2000 * 2 ** attempt));
      }
    },
    async call(id: string, input: Json) { return hookCall(harness, id, input) ?? allow; },
  };
  const titles: Promise<unknown>[] = [];
  const base = baseHost(task, () => values);
  const host: Host = {
    ...base,
    async user() {
      const t = await base.user();
      if (t !== null) values.MESSAGE_TIME = messageTime();
      return t;
    },
    async model(request: Request) {
      const attempts: string[] = [];
      for (let attempt = 0; ; attempt++) {
        const { status, answer } = await post(wire.body(request));
        if (status === 200 && !answer.error) return { ...toFausth(answer), ...(attempts.length > 0 ? { attempts } : {}) };
        if (attempt >= 5) throw new InfraFailure(`HTTP ${status}${answer.error ? `: ${answer.error}` : ""}`);
        attempts.push(`HTTP ${status}${answer.error ? `: ${answer.error}` : ""}, sent again`);
        await new Promise((r) => setTimeout(r, Math.min(30000, 2000 * 2 ** attempt)));
      }
    },
    reasons: (tool: string, args: Json) => liveReasons(harness, tool, args),
    async call(id: string, input: Json) {
      if (id === "make_title") {
        const text = titleText(input, task, values.CWD, values.WORKTREE);
        if (text !== null) titles.push(harnessBinding(titleHost, () => text, { answer: () => allow })(input).catch(() => undefined));
        return allow; // forked, as Kilo's Effect.forkIn: `kilo run` doesn't wait for it
      }
      const own = hookCall(harness, id, input, (tool, args) => liveReasons(harness, tool, args));
      if (own !== undefined) return own;
      if (opt["no-tools"] !== undefined) return { ok: true, result: "Tools are disabled in this smoke test." };
      return runTool(id, input);
    },
  };
  const log = await run(harness, host);
  // Kilo exits about 1.5 s after its last reply (telemetry on) whether the title is done or not.
  await Promise.race([Promise.all(titles), new Promise((r) => setTimeout(r, 1500))]);
  return liveFinish(log, opt.log);
}

// ---------- replay ----------

interface Call {
  seq: number; status: number | null; raw: string; request: Record<string, any>; response: string; answer: Answer;
  gone: boolean;
}

function readRecording(path: string): { chat: Call[]; other: Record<string, unknown>[] } {
  const chat: Call[] = [];
  const other: Record<string, unknown>[] = [];
  for (const e of readLines(path) as Record<string, any>[]) {
    if (e.method === "POST" && urlPath(e) === "/v1/chat/completions" && typeof e.req_text === "string") {
      const response = (e.resp_text as string) ?? "";
      chat.push({
        seq: e.seq, status: e.status ?? null, raw: e.req_text, request: JSON.parse(e.req_text), response,
        answer: parseStream(response), gone: Boolean(e.client_disconnected || e.proxy_shutdown),
      });
    } else other.push(e);
  }
  chat.sort((a, b) => a.seq - b.seq);
  return { chat, other };
}

const isTitle = (c: Call) => String(c.request.messages?.[0]?.content ?? "").startsWith(TITLE_SYSTEM_START);
const failed = (c: Call) => c.status !== 200 || c.gone || Boolean(c.answer.error);
const why = (c: Call) => (c.gone ? `client gone after ${c.status === null ? "no answer" : `HTTP ${c.status}`}` : `HTTP ${c.status}`) + (c.answer.error ? `, ${c.answer.error}` : "");

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const { chat, other } = readRecording(path);
  const main = chat.filter((c) => !isTitle(c));
  const titles = chat.filter(isTitle);
  if (main.length === 0) throw new Error("no main /chat/completions requests in the recording");
  const first = main[0]!.request;
  const system = String(first.messages[0].content);
  const userMsg = (first.messages as { role: string; content: unknown }[]).find((m) => m.role === "user");
  const parts = userMsg?.content as { type: string; text: string }[] | undefined;
  if (!Array.isArray(parts) || parts.length !== 2) throw new Error("the first user message isn't Kilo's two text parts");
  const task = parts[0]!.text;
  const values = hostValuesFrom(system, promptTemplate(HARNESS), parts[1]!.text);
  const cfg: WireConfig = { model: first.model, maxTokens: typeof first.max_tokens === "number" ? first.max_tokens : null, effort: first.reasoning_effort ?? null };
  const wire = new KiloWire(cfg);
  const harness: Harness = loadHarness(HARNESS, values);
  const rep = new Report(
    `recording: ${path}`,
    `requests: ${chat.length + other.length} (main ${main.length}, title ${titles.length}, other ${other.length})`,
    `host values: ${JSON.stringify({ ...values, INSTRUCTIONS: values.INSTRUCTIONS ? `${values.INSTRUCTIONS.length} chars` : "" })}`,
  );
  const report = rep.lines;
  const tally = new Tally("Kilo", report, 140);
  let stopNote = "";
  let titleNote = "";
  const fail = (msg: string) => { stopNote = msg; return new InfraFailure(msg); };
  const end = (msg: string) => { stopNote = msg; return new HostEnd(msg); };

  const compare = (mine: Record<string, unknown>, call: Call, label: string) =>
    tally.compare(`${label} (seq ${call.seq})`, mine, JSON.stringify(mine), call.request, call.raw, { note: failed(call) ? ` [${why(call)}]` : "" });

  let missing = false;
  // Main requests in order; a failed one (an HTTP error, a broken stream) is sent again unchanged (session/retry.ts):
  // each an `attempt` with the next response (Fausth 0.7.3 §7).
  let k = 0;
  const attempts: string[] = [];
  const exchange = (mine: Record<string, unknown>): Answer => {
    for (;;) {
      const call = main[k];
      if (!call) throw fail(`the copy sent main request ${k + 1}, but Kilo sent only ${main.length}`);
      compare(mine, call, `main ${k + 1}`);
      k++;
      if (!failed(call)) return call.answer;
      if (k >= main.length) {
        missing = true;
        throw end(`Kilo's run ended at a failed request (seq ${call.seq}: ${why(call)})`);
      }
      attempts.push(`main ${k} (seq ${call.seq}): ${why(call)}, sent again`);
      report.push(`  seq ${call.seq} failed (${why(call)}); Kilo retried`);
    }
  };
  /** Kilo's tool message for a call, from its next successful main request. */
  const recordedResult = (callId: string): string | undefined => {
    const next = main.slice(k).find((c) => !failed(c)) ?? main.slice(k)[0];
    const r = toolResult(next?.request, callId);
    return r === undefined ? undefined : String(r);
  };

  // The title: after the last reply; a failed attempt is repeated (maxRetries: 2); the last one may be cut off.
  let t = 0;
  const titleHost: Host = {
    ...baseHost(null),
    async model(request: Request) {
      const mine = wire.titleBody(request, TITLE_EFFORT);
      for (;;) {
        const call = titles[t];
        if (!call) {
          titleNote = t === 0 ? "Kilo exited before it sent the title (the copy built one)" : "Kilo sent no further title attempt";
          throw new HostEnd(titleNote);
        }
        compare(mine, call, `title ${t + 1}`);
        t++;
        if (!failed(call)) {
          titleNote = "the title request completed";
          return toFausth(call.answer);
        }
        if (t >= titles.length) {
          titleNote = `the title request was cut off as recorded (seq ${call.seq}: ${why(call)})`;
          throw new HostEnd(titleNote);
        }
      }
    },
    async call(id: string, input: Json) { return hookCall(harness, id, input) ?? allow; },
  };
  const titleLogs: Log[] = [];
  const makeTitle = async (input: Json) => {
    const text = titleText(input, task, values.CWD, values.WORKTREE);
    if (text === null) {
      titleNote = "Kilo wouldn't name the session (short task, no successful tool call)";
      return allow;
    }
    return harnessBinding(titleHost, () => text, { answer: () => allow, onLog: (l) => titleLogs.push(l) })(input);
  };

  // The pending call these arguments belong to: by name (or its lower-cased repair) and by the arguments the engine
  // checks (the model's, or {"value": …} after the input hook).
  const pending = new Calls<Answer["toolCalls"][number]>({
    name: (c) => (harness.tools?.[c.name] ? c.name : c.name.trim().toLowerCase()),
    same: (c, args) => {
      const forms: Json[] = [];
      if (c.raw.trim() === "") forms.push({});
      else {
        try {
          const v = JSON.parse(c.raw) as Json;
          forms.push(v, { value: v });
        } catch {
          forms.push({ value: c.raw });
        }
      }
      return forms.some((f) => canonical(f) === canonical(args));
    },
  });
  const take = (tool: string, args: Json) => pending.take(tool, args);
  const recordedFor = (tool: string, args: Json): string | null => {
    const c = take(tool, args);
    return c ? (recordedResult(c.id) ?? null) : null;
  };
  const host: Host = {
    ...baseHost(task, () => values),
    async model(request: Request) {
      // Kilo's clock readings aren't recorded: where its store order shows a step back, the request it sent says so
      const mine = wire.body(request, main[k]?.request.messages as Record<string, unknown>[] | undefined, `main ${k + 1}`);
      for (const note of wire.notes.splice(0)) report.push(note);
      const answer = exchange(mine);
      pending.reply(answer.toolCalls);
      return { ...toFausth(answer), ...(attempts.length > 0 ? { attempts: attempts.splice(0) } : {}) };
    },
    // Arguments the schema rejects: Kilo's text as recorded (NOTES.md gap 4).
    reasons: (tool: string, args: Json) => recordedFor(tool, args),
    async call(id: string, input: Json) {
      if (id === "make_title") return makeTitle(input);
      // a call the input hook made {"value": …}: rejected with Kilo's text as recorded (gaps 4, 5)
      const own = hookCall(harness, id, input, recordedFor);
      if (own !== undefined) return own;
      const c = take(id, input);
      if (!c) throw fail(`no recorded call of ${id} with these arguments`);
      const text = recordedResult(c.id);
      if (text === undefined) {
        missing = true;
        throw end(`the recording has no tool result for ${c.id}: Kilo's run ended before its next request`);
      }
      return isKiloError(text) ? { ok: false, error: text } : { ok: true, result: text };
    },
  };

  const { log } = await runRecorded(() => run(harness, host), tally, () => stopNote);
  if (k < main.length) tally.problem(`the copy sent ${k} main requests; Kilo sent ${main.length}`);
  if (t < titles.length) tally.problem(`the copy sent ${t} title requests; Kilo sent ${titles.length}`);
  if (titleNote) report.push(`title: ${titleNote}`);
  for (const e of other) report.push(`not a model request: ${summary(e)}`);
  return finish(rep, tally, !missing, opt, { log, logs: titleLogs.map((l, i) => [`.title-${i + 1}.jsonl`, l]), unsent: other.length });
}

await cli(process.argv.slice(2), { replay, live });
