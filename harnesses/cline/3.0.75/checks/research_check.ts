// The research's renders (research/cline-versions/) must come out of the rebuild: the system prompt with ${CWD} and
// ${DATE} left in (with and without the AGENTS.md rules section), the 4 tools as sent, and, as recordings for run.ts
// replay written to <out dir>, the research's first requests (the binary's, with and without AGENTS.md) and its history
// request (built by Cline's own @cline/llms gateway from a synthetic history), each answered by a scripted stream
// that gives the next request's assistant turn.
//   node --import tsx harnesses/cline/3.0.75/checks/research_check.ts <out dir>
import { mkdirSync, readFileSync, writeFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { loadHarness } from "#lib/harness.js";

type Obj = Record<string, any>;
const HERE = dirname(fileURLToPath(import.meta.url));
const ENTRY = dirname(HERE);
const RESEARCH = join(ENTRY, "../../../research/cline-versions");
const out = process.argv[2]!;
mkdirSync(out, { recursive: true });
let fails = 0;
const check = (ok: boolean, what: string) => { console.log(`${ok ? "" : "DIFFERS: "}${what}`); if (!ok) fails++; };

const rules = "# Rules\n## Workspace AGENTS.md\nUse tabs.";
for (const [file, r] of [["system-prompt-3.0.75.txt", ""], ["system-prompt-3.0.75-agents-md.txt", rules]] as const) {
  const h = loadHarness(join(ENTRY, "harness.yaml"), { CWD: "${CWD}", CLINE_DATE: "${DATE}", CLINE_RULES: r });
  check(h.prompt === readFileSync(join(RESEARCH, file), "utf8"), `research ${file}: the file's prompt`);
}
const h = loadHarness(join(ENTRY, "harness.yaml"), { CWD: "/app", CLINE_DATE: "11/26/2026", CLINE_RULES: "" });
const tools = Object.entries(h.tools ?? {}).map(([name, t]) => ({ type: "function", function: { name, description: (t as Obj).description, parameters: (t as Obj).input } }));
check(JSON.stringify(tools) === JSON.stringify(JSON.parse(readFileSync(join(RESEARCH, "tools-3.0.75.json"), "utf8"))), "research tools-3.0.75.json: the file's tools, in order");

/** A KIT-style stream that answers with an assistant message as Cline sends it back. */
function stream(m: Obj): string {
  const ev = (o: Obj) => `data: ${JSON.stringify(o)}\n\n`;
  const head = { id: "chatcmpl-research", object: "chat.completion.chunk", created: 1795700000, model: "kit.glm-5.3-flash" };
  let s = ev({ ...head, choices: [{ index: 0, delta: { role: "assistant", content: "" } }] });
  if (m.reasoning_content) s += ev({ ...head, choices: [{ index: 0, delta: { reasoning_content: m.reasoning_content } }] });
  if (m.content) s += ev({ ...head, choices: [{ index: 0, delta: { content: m.content } }] });
  (m.tool_calls ?? []).forEach((c: Obj, index: number) => {
    s += ev({ ...head, choices: [{ index: 0, delta: { tool_calls: [{ index, id: c.id, type: "function", function: { name: c.function.name, arguments: c.function.arguments } }] } }] });
  });
  s += ev({ ...head, choices: [{ index: 0, delta: {}, finish_reason: m.tool_calls ? "tool_calls" : "stop" }] });
  s += ev({ ...head, choices: [], usage: { prompt_tokens: 4000, completion_tokens: 50, total_tokens: 4050 } });
  return `${s}data: [DONE]\n\n`;
}
const row = (seq: number, body: Obj, resp: string) => JSON.stringify({ seq, ts: seq, method: "POST", path: "/chat/completions", url_path: "/v1/chat/completions", req_headers: {}, req_text: JSON.stringify(body), status: 200, resp_headers: {}, resp_text: resp });

const ex = JSON.parse(readFileSync(join(RESEARCH, "example-request-3.0.75.json"), "utf8")) as Obj;
for (const k of ["first_request", "first_request_agents_md"]) writeFileSync(join(out, `research-${k}.jsonl`), `${row(1, ex[k].body, "")}\n`);
// the history request: its prefixes are the earlier requests, each answered by the next assistant turn
const hist = ex.history_request.body as Obj;
const msgs = hist.messages as Obj[];
const rows: string[] = [];
for (let i = 0, seq = 1; i < msgs.length; i++) {
  if (msgs[i]!.role !== "assistant") continue;
  rows.push(row(seq++, { ...hist, messages: msgs.slice(0, i) }, stream(msgs[i]!)));
}
rows.push(row(rows.length + 1, hist, ""));
writeFileSync(join(out, "research-history_request.jsonl"), `${rows.join("\n")}\n`);
console.log(`research recordings: ${out}/research-{first_request,first_request_agents_md,history_request}.jsonl`);
process.exitCode = fails ? 1 : 0;
