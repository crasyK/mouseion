// Bare runner for the OpenCode 2.2.7 rebuild: harness.yaml (+ title.yaml) on Fausth's TypeScript engine,
// OpenCode's Chat Completions wire (wire.ts) and stub tools (tools.ts); recordings, comparison, verdicts, flags and
// harness loading from Mouseion's runner library (lib/ts).
//
//   run.ts replay <recording.jsonl> [--report FILE] [--log FILE]
//   run.ts live --task <text|@file> --base-url <url> --model <id> [--key-env NAME] [--effort high] [--provider openai]
//               [--title-model gpt-6-luna] [--title-effort none] [--cwd DIR] [--git] [--log FILE] [--no-tools]
//
// replay checks a recording of the original OpenCode made by Mouseion's proxy (or by checks/driver.ts, which drives
// OpenCode's own request path offline): the copy gets OpenCode's recorded answers and the tool results OpenCode sent,
// and every model request the copy builds, main and title, is compared with the one OpenCode sent (JSON-normalised,
// then byte for byte). Exit 0 when all match. Never run `live` with tools on a machine you care about; the tools are
// stubs anyway, and `--no-tools` answers every call with a fixed text.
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
import { OpenCodeCompactor } from "./compaction.js";
import { repairArgs, repairDecision } from "./repair.js";
import { hostValuesFrom, liveHostValues } from "./loader.js";
import { runTool } from "./tools.js";
import { malformedText, OpenCodeWire, parseStream, toFausth, type Answer, type WireConfig } from "./wire.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const HARNESS = join(HERE, "harness.yaml");
const TITLE_SYSTEM_START = "You name conversations";

/** The task the title binding makes: the hook's `with.task` with the user's message filled in (title.ts). */
function titleTask(input: Json): string {
  const i = input as { message?: string; with?: { task?: string } };
  return String(i.with?.task ?? "{message}").replaceAll("{message}", String(i.message ?? ""));
}

/** The names a call of this tool may carry: its id and its `aliases` (Fausth 0.7.3 §8.3). */
function names(harness: Harness, tool: string): string[] {
  return [tool, ...((harness.tools?.[tool] as { aliases?: string[] } | undefined)?.aliases ?? [])];
}

/** OpenCode's note on a call that ran under another tool's name (tool-input-repair.ts). */
const aliasNote = (asked: string, tool: string) => `\n\nThere is no "${asked}" tool, so this ran as "${tool}". Call "${tool}" directly.`;

// ---------- live ----------

async function live(opt: Record<string, string>): Promise<number> {
  const task = taskText(opt.task);
  if (!task || !opt["base-url"] || !opt.model) throw new Error("live needs --task, --base-url and --model");
  const providerID = opt.provider ?? "openai";
  const cfg: WireConfig = { model: opt.model, effort: opt.effort ?? null, providerID };
  const wire = new OpenCodeWire(cfg);
  const key = process.env[opt["key-env"] ?? "OPENCODE_API_KEY"] ?? "";
  const url = `${opt["base-url"].replace(/\/+$/, "")}/chat/completions`;
  const session = `ses_bare${Date.now().toString(16)}`;
  const headers = {
    "content-type": "application/json", authorization: `Bearer ${key}`, "user-agent": "opencode/latest/2.2.7/opencode",
    "x-opencode-client": "opencode", "x-opencode-session": session, "x-opencode-session-id": session,
    "x-session-affinity": session, "x-session-id": session,
  };
  const post = async (payload: unknown): Promise<{ status: number; answer: Answer }> => {
    const res = await httpPost(url, JSON.stringify(payload), headers);
    return { status: res.status, answer: parseStream(res.text) };
  };
  const cwd = opt.cwd ?? process.cwd();
  const harness = loadHarness(HARNESS, liveHostValues(cwd, opt.model, providerID, opt.git !== undefined));
  const titleModel = opt["title-model"] ?? (providerID === "openai" ? "gpt-6-luna" : opt.model);
  const titleEffort = opt["title-effort"] ?? (providerID === "openai" ? "none" : "low");
  const titleHost: Host = {
    ...baseHost(null),
    async model(request: Request) {
      let r = await post(wire.titleBody(request, titleModel, titleEffort)).catch(() => undefined);
      if (!r || r.status !== 200 || r.answer.error) r = await post(wire.titleBody(request, cfg.model, cfg.effort));
      return toFausth(r.answer);
    },
    async call() { return allow; },
  };
  const titles: Promise<unknown>[] = [];
  const makeTitle = harnessBinding(titleHost, titleTask, { answer: () => allow });
  const compactor = new OpenCodeCompactor(wire, async (body) => {
    const { status, answer } = await post(body);
    if (status !== 200 || answer.error) throw new InfraFailure(`summary request: HTTP ${status}${answer.error ? `: ${answer.error}` : ""}`);
    return answer;
  });
  let calls: Answer["toolCalls"] = [];
  const host: Host = {
    ...baseHost(task),
    tokens: (input) => { const { tokens, window } = compactor.count(input as never); return { tokens, window }; },
    async model(request: Request) {
      const attempts: string[] = [];
      for (let attempt = 0; ; attempt++) {
        const { status, answer } = await post(wire.body(request));
        if (status === 200 && !answer.error) {
          wire.answers.push(answer);
          calls = [...answer.toolCalls];
          return { ...toFausth(answer), ...(attempts.length > 0 ? { attempts } : {}) };
        }
        if (attempt >= 3) throw new InfraFailure(`HTTP ${status}${answer.error ? `: ${answer.error}` : ""}`);
        attempts.push(`HTTP ${status}${answer.error ? `: ${answer.error}` : ""}, sent again`);
        await new Promise((r) => setTimeout(r, 2000 * 2 ** attempt));
      }
    },
    async call(id: string, input: Json) {
      if (id === "make_title") {
        titles.push(makeTitle(input).catch(() => undefined)); // in the background, as OpenCode's FiberMap
        return allow;
      }
      if (id === "opencode_compact") return { ok: true, result: await compactor.handle(input as never) };
      if (id === "opencode_repair") return repairDecision(harness, input);
      if (opt["no-tools"] !== undefined) return { ok: true, result: "Tools are disabled in this smoke test." };
      const answer = await runTool(id, input);
      // a call by an alias (`bash`): OpenCode appends its note to the result
      const byAlias = calls.find((c) => c.name !== id && names(harness, id).includes(c.name));
      return byAlias && answer.ok ? { ok: true, result: `${String(answer.result)}${aliasNote(byAlias.name, id)}` } : answer;
    },
  };
  const log = await run(harness, host);
  await Promise.all(titles);
  return liveFinish(log, opt.log);
}

// ---------- replay ----------

interface Call {
  seq: number; status: number; raw: string; request: Record<string, any>; response: string; answer: Answer;
}

function readRecording(path: string): { chat: Call[]; other: Record<string, unknown>[] } {
  const chat: Call[] = [];
  const other: Record<string, unknown>[] = [];
  for (const e of readLines(path) as Record<string, any>[]) {
    if (e.answered_by === "driver") continue; // checks/driver.ts: a request to another host, which a proxy never sees
    if (e.method === "POST" && urlPath(e) === "/v1/chat/completions" && typeof e.req_text === "string") {
      const response = (e.resp_text as string) ?? "";
      chat.push({ seq: e.seq, status: e.status, raw: e.req_text, request: JSON.parse(e.req_text), response, answer: parseStream(response) });
    } else other.push(e);
  }
  return { chat, other };
}

const isTitle = (c: Call) => String(c.request.messages?.[0]?.content ?? "").startsWith(TITLE_SYSTEM_START);
const failed = (c: Call) => c.status !== 200 || Boolean(c.answer.error);

async function replay(path: string, opt: Record<string, string>): Promise<number> {
  const { chat, other } = readRecording(path);
  const main = chat.filter((c) => !isTitle(c));
  const titles = chat.filter(isTitle);
  if (main.length === 0) throw new Error("no main /chat/completions requests in the recording");
  const first = main[0]!.request;
  const system = String(first.messages[0].content);
  const year = /The current year is (\d{4})\./.exec(JSON.stringify(first.tools ?? []))?.[1];
  const values = hostValuesFrom(system, promptTemplate(HARNESS), year);
  const cfg: WireConfig = {
    model: first.model, effort: first.reasoning_effort ?? null, providerID: values.PROVIDER,
    ...(typeof first.max_completion_tokens === "number" ? { outputLimit: first.max_completion_tokens } : {}),
  };
  const wire = new OpenCodeWire(cfg);
  const harness: Harness = loadHarness(HARNESS, values);
  const rep = new Report(
    `recording: ${path}`,
    `requests: ${chat.length + other.length} (main ${main.length}, title ${titles.length}, other ${other.length})`,
    `host values: ${JSON.stringify(values)}`,
  );
  const report = rep.lines;
  const tally = new Tally("OpenCode", report, 140);
  let stopNote = "";
  const fail = (msg: string) => { stopNote = msg; return new InfraFailure(msg); };
  const end = (msg: string) => { stopNote = msg; return new HostEnd(msg); };

  const compare = (mine: Record<string, unknown>, call: Call, label: string) =>
    tally.compare(`${label} (seq ${call.seq})`, mine, JSON.stringify(mine), call.request, call.raw, { note: call.status !== 200 ? ` [HTTP ${call.status}]` : "" });

  let missing = false;
  // Main requests in order; a failed one (an HTTP error, a broken stream) is sent again unchanged by OpenCode's retry:
  // each an `attempt` with the next response (Fausth 0.7.3 §7).
  let k = 0;
  let attempts: string[] = [];
  const exchange = (mine: Record<string, unknown>): Answer => {
    for (;;) {
      const call = main[k];
      if (!call) throw fail(`the copy sent main request ${k + 1}, but OpenCode sent only ${main.length}`);
      compare(mine, call, `main ${k + 1}`);
      k++;
      if (!failed(call)) return call.answer;
      const why = `HTTP ${call.status}${call.answer.error ? `, ${call.answer.error}` : ""}`;
      if (k >= main.length) {
        missing = true;
        throw end(`OpenCode's run ended at a failed request (seq ${call.seq}: ${why})`);
      }
      attempts.push(`main ${k} (seq ${call.seq}): ${why}, sent again`);
      report.push(`  seq ${call.seq} failed (${why}); OpenCode retried`);
    }
  };
  /** OpenCode's tool message for a call, from its next successful main request. */
  const recordedResult = (callId: string): string | undefined => {
    const shown = cfg.providerID === "openai" ? callId.slice(0, 40) : callId;
    const next = main.slice(k).find((c) => !failed(c)) ?? main.slice(k)[0];
    const r = toolResult(next?.request, shown);
    return r === undefined ? undefined : String(r);
  };

  // Title requests: the catalog's small model first; when that fails, once more with the session's model.
  let t = 0;
  const titleHost: Host = {
    ...baseHost(null),
    async model(request: Request) {
      const call = titles[t];
      if (!call) throw fail("the copy sent a title request, but OpenCode sent none (or fewer)");
      compare(wire.titleBody(request, call.request.model, call.request.reasoning_effort ?? null), call, `title ${t + 1}`);
      t++;
      if (!failed(call)) return toFausth(call.answer);
      const again = titles[t];
      // cut off when OpenCode exited (a run shorter than the title's answer): no fallback follows, the hook is skipped
      if (!again) throw end(`OpenCode's title request failed or was cut off (seq ${call.seq}, HTTP ${call.status}) and nothing followed`);
      compare(wire.titleBody(request, cfg.model, cfg.effort), again, `title ${t + 1} (fallback)`);
      t++;
      return toFausth(again.answer);
    },
    async call() { return allow; },
  };
  const titleLogs: Log[] = [];
  const makeTitle = harnessBinding(titleHost, titleTask, { answer: () => allow, onLog: (l) => titleLogs.push(l) });

  const compactor = new OpenCodeCompactor(wire, async (body, kind) => {
    report.push(`  (${kind} request of a compaction)`);
    return exchange(body);
  });
  // The pending call these arguments belong to: the model's, or as OpenCode's repair (the pre_check hook) left them;
  // a call by an alias runs as its tool (`take(tool, args)` matches any of its names).
  const pending = new Calls<Answer["toolCalls"][number]>({ same: (c, args) => {
    try {
      const given = (c.raw === "" ? {} : JSON.parse(c.raw)) as Json;
      return canonical(given) === canonical(args) || canonical(repairArgs(harness, tool(c), given) as Json) === canonical(args);
    } catch {
      return false;
    }
  }, name: (c) => tool(c) });
  /** The tool a call's name runs as (its id or one of its aliases). */
  const tool = (c: { name: string }) => Object.keys(harness.tools ?? {}).find((id) => names(harness, id).includes(c.name)) ?? c.name;
  const take = (id: string, args: Json) => pending.take(id, args);
  const userMsg = (first.messages as { role: string; content: unknown }[]).find((m) => m.role === "user");
  const host: Host = {
    ...baseHost(String(userMsg?.content ?? "")),
    tokens: (input) => { const { tokens, window } = compactor.count(input as never); return { tokens, window }; },
    async model(request: Request) {
      const answer = exchange(wire.body(request));
      wire.answers.push(answer);
      pending.reply(answer.toolCalls);
      const sent = attempts.length > 0 ? { attempts: attempts.splice(0) } : {};
      return { ...toFausth(answer, (c) => recordedResult(c.id) ?? malformedText(c.raw, answer.finishReason)), ...sent };
    },
    // Arguments still invalid after the repair: OpenCode's answer, its validator's envelope (NOTES.md gaps 4, 5).
    reasons(tool: string, args: Json) {
      const c = take(tool, args);
      return c ? (recordedResult(c.id) ?? null) : null;
    },
    async call(id: string, input: Json) {
      if (id === "make_title") return makeTitle(input);
      if (id === "opencode_compact") return { ok: true, result: await compactor.handle(input as never) };
      if (id === "opencode_repair") return repairDecision(harness, input);
      const c = take(id, input);
      if (!c) throw fail(`no recorded call of ${id} with these arguments`);
      const text = recordedResult(c.id);
      if (text === undefined) {
        missing = true;
        throw end(`the recording has no tool result for ${c.id}: OpenCode's run ended before its next request`);
      }
      return /^\{"error":\{"type":/.test(text) ? { ok: false, error: text } : { ok: true, result: text };
    },
  };

  const { log } = await runRecorded(() => run(harness, host), tally, () => stopNote);
  if (k < main.length) tally.problem(`the copy sent ${k} main requests; OpenCode sent ${main.length}`);
  if (t < titles.length) tally.problem(`the copy sent ${t} title requests; OpenCode sent ${titles.length}`);
  for (const e of other) report.push(`not a model request: ${summary(e)}`);
  for (const c of compactor.compactions) report.push(`compaction before step ${c.at + 1}: ${c.measured} measured + ${c.estimated} estimated tokens${c.update ? ", update prompt" : ""}${c.nudged ? ", nudged" : ""}, summary ${c.summary.length} chars`);
  return finish(rep, tally, !missing, opt, { log, logs: titleLogs.map((l, i) => [`.title-${i + 1}.jsonl`, l]), unsent: other.length });
}

await cli(process.argv.slice(2), { replay, live });
