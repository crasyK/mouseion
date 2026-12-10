// The research's renders (research/omp-versions/, captured 2026-11-26 from the same binary) must come out of the
// rebuild's files: the system prompt and the first user message with their placeholders, the 11 tools, and the example
// first request of run s1 byte for byte (the copy's wire on the research run's host values).
//   node --import tsx harnesses/omp/19.2.1/checks/research_check.ts
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { loadHarness } from "#lib/harness.js";
import { OmpWire } from "../wire.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const RES = join(HERE, "../../../../research/omp-versions");
const ph = { OS_RELEASE: "${OS_RELEASE}", PROVIDER: "kit", MODEL: "kit.glm-5.3-flash", CONTEXT_FILES: "", SSH_ON_PATH: "yes", DATE: "${DATE}", CWD: "${CWD}" };
const h = loadHarness(join(HERE, "../harness.yaml"), ph);
let bad = 0;
const check = (what: string, ok: boolean) => { if (!ok) { bad++; console.log(`research: ${what} DIFFERS`); } };

check("system-prompt-19.2.1.txt", h.prompt === readFileSync(join(RES, "system-prompt-19.2.1.txt"), "utf8").replace(/\n$/, ""));
const tools = Object.entries(h.tools ?? {}).map(([name, t]) => ({ type: "function", function: { name, description: t.description, parameters: t.input } }));
check("tools-19.2.1.json", JSON.stringify(tools) === JSON.stringify(JSON.parse(readFileSync(join(RES, "tools-19.2.1.json"), "utf8"))));
const reminderT = String((h.hooks ?? []).find((k) => k.id === "omp-date-cwd")!.with!.text);
const firstLine = readFileSync(join(RES, "first-messages-19.2.1.txt"), "utf8").split("\n").find((l) => l.startsWith("{"))!;
const first = JSON.parse(firstLine);
check("first-messages-19.2.1.txt", first.content[0].text === reminderT.replace("$${", "${") && first.content[1].text === "Write hello to out.txt");

// the example first request of run s1: system prompt and tools elided there (they are the two files above), host
// values as placeholders; everything else (keys, their order, the user message's two parts, the parameters) must be
// what the copy's wire writes
const ex = JSON.parse(readFileSync(join(RES, "example-request-19.2.1.json"), "utf8")).first_request_s1_1;
const reminder = reminderT.replace("$${", "${");
const wire = new OmpWire({ model: "kit.glm-5.3-flash", effort: "high", contextWindow: 200_000, maxTokens: 16_384 });
const body = wire.body({
  system: h.prompt!,
  tools: Object.entries(h.tools ?? {}).map(([name, t]) => ({ name, description: t.description!, input: t.input! })),
  messages: [{ role: "user", text: reminder, parts: [reminder] }, { role: "user", text: ex.messages[1].content[1].text }],
});
body.messages[0].content = ex.messages[0].content;
body.tools = ex.tools;
check("example-request-19.2.1.json first_request_s1_1", JSON.stringify(body) === JSON.stringify(ex));
console.log(bad === 0 ? "research: prompt, tools, first message and the example first request come out of the files" : `research: ${bad} differ`);
process.exitCode = bad === 0 ? 0 : 1;
