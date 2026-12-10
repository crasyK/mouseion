// The research's renders (research/dsh-versions/, made 2026-11-26 from dsh's own code offline, board-checked by size)
// must come out of the rebuild: the system prompt and the 23 tools of the files, the runtime-context snapshot of the
// file's template, and the example's first request, its synthetic second request and its title request, built by the
// engine, the wire and the runner's bindings.
//   node --import tsx harnesses/dsh/0.2.2-rc.1/checks/research_check.ts
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { HostEnd, run, type Host } from "#fausth/engine.js";
import { fillFrom } from "#fausth/harness.js";
import type { Request } from "#fausth/render.js";
import { loadHarness } from "#lib/harness.js";
import { DshWire, parseStream, toFausth } from "../wire.js";

type Obj = Record<string, any>;
const HERE = dirname(fileURLToPath(import.meta.url));
const RESEARCH = join(HERE, "../../../../research/dsh-versions");
const ex = JSON.parse(readFileSync(join(RESEARCH, "example-request-0.2.2-rc.1.json"), "utf8")) as Obj;
const model = String(ex.first_request.model);
// CWD: the research's placeholder, as the snapshot's `"${CWD:json}"` writes it
const values = { MODEL: model, CWD: "${CWD}" };
const harness = loadHarness(join(HERE, "../harness.yaml"), values);
const hook = (id: string) => (harness.hooks ?? []).find((h) => h.id === id)!.with as Obj;
let fails = 0;
const check = (what: string, ok: boolean) => {
  console.log(`research: ${what}: ${ok ? "equal" : "DIFFERS"}`);
  if (!ok) fails++;
};

const promptFile = readFileSync(join(RESEARCH, "system-prompt-0.2.2-rc.1.txt"), "utf8");
check("system prompt", promptFile === `${String(harness.prompt).replace(model, "${MODEL}")}\n`);
const toolsFile = JSON.parse(readFileSync(join(RESEARCH, "tools-0.2.2-rc.1.json"), "utf8"));
const mine = Object.entries(harness.tools ?? {}).map(([name, t]) => ({ type: "function", function: { name, description: (t as Obj).description, parameters: (t as Obj).input } }));
check("23 tools in order", JSON.stringify(toolsFile) === JSON.stringify(mine));
const firstMessages = readFileSync(join(RESEARCH, "first-messages-0.2.2-rc.1.txt"), "utf8");
check("runtime-context snapshot", firstMessages.includes(fillFrom(String(hook("dsh-runtime-context").text), values)));

// the example's requests, built by the engine (cwd written as the research's placeholder)
const cfg = { model, effort: "high", contextWindow: 1_000_000, maxTokens: 128_000 };
const wire = new DshWire(cfg);
const titleWire = new DshWire({ ...cfg, maxTokens: 4096 });
const task = String(ex.first_request.messages[1].content);
const synthetic = "data: " + JSON.stringify({ choices: [{ index: 0, delta: { reasoning_content: "I should look at what is in /app first.", content: "Let me look at the working directory.", tool_calls: [{ index: 0, id: "call_mouseion_0001", type: "function", function: { name: "bash", arguments: "{\"description\": \"List files in /app\", \"command\": \"ls -la /app\"}" } }] } }] }) + "\n\ndata: " + JSON.stringify({ choices: [{ index: 0, delta: {}, finish_reason: "tool_calls" }] }) + "\n\ndata: [DONE]\n\n";
const bodies: Obj[] = [];
let titleBody: Obj | undefined;
let asked = false;
const host: Host = {
  hostValues: () => values,
  async user() { if (asked) return null; asked = true; return task; },
  async model(request: Request) {
    bodies.push(wire.body(request));
    if (bodies.length === 2) throw new HostEnd("enough");
    const a = parseStream(synthetic);
    wire.answers.push(a);
    return toFausth(a);
  },
  async call(id: string, input: unknown) {
    const inp = input as Obj;
    if (id === "dsh_title") {
      const w = inp.with as Obj;
      const req: Request = { system: String(w.harness.prompt), tools: [], messages: [{ role: "user", text: `${w.frame}${JSON.stringify([{ seq: w.seq, text: inp.message }])}` } as Request["messages"][number]] };
      titleBody = titleWire.body(req, { effort: "low" });
      return { ok: true, result: { decision: "allow" } };
    }
    if (id === "bash") return { ok: true, result: String(ex.second_request_messages_after_the_first_three[1].content) };
    return { ok: true, result: { decision: "allow" } };
  },
  interrupts: () => [],
};
await run(harness, host);
check("example first request", JSON.stringify(bodies[0]) === JSON.stringify(ex.first_request));
check("example second request (synthetic turn)", JSON.stringify(bodies[1]?.messages.slice(3)) === JSON.stringify(ex.second_request_messages_after_the_first_three)
  && JSON.stringify({ ...bodies[1], messages: undefined }) === JSON.stringify({ ...bodies[0], messages: undefined }));
check("example title request", JSON.stringify(titleBody) === JSON.stringify(ex.title_request));
process.exitCode = fails === 0 ? 0 : 1;
