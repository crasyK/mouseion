// The research's renders of MiniMax Code 0.7.10 (research/minimax-code-versions/, captured 2026-11-26 from the same
// package) must come out of the rebuild's file: the developer prompt, the tools (the research's 20 with Harbor's
// webSearch line read as written there; as Harbor really runs, web_search is not offered: NOTES.md, correction 1), the
// first messages, the checkpoint instruction, the summary's frame, and the first request's body built by the wire.
// The research's renders were made with mcode-tools not ready (its data dir was too long for the integration's lease
// socket; NOTES.md, correction 8), so they are compared with that state of the file (MCODE_TOOLS "").
//   node --import tsx harnesses/minimax-code/0.7.10/checks/research_check.ts
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { fillText } from "#fausth/harness.js";
import { loadHarness } from "#lib/harness.js";

type Obj = Record<string, any>;
const HERE = dirname(fileURLToPath(import.meta.url));
const R = join(HERE, "../../../../research/minimax-code-versions");
const read = (f: string) => readFileSync(join(R, f), "utf8");
const values: Record<string, string> = {
  CWD: "${CWD}", MODEL: "kit.glm-5.3-flash", GIT_REPO: "false", SHELL_VERSION: "${SHELL_VERSION}", OS_RELEASE: "${OS_RELEASE}",
  OS_VERSION: "${OS_VERSION}", DATA_DIR: "${DATA_DIR}", MCODE_TOOLS: "", SESSION_ID: "${SESSION_ID}", DATE_TIME: "${DATE_TIME}",
  SESSION_DIR: "-", QUERY: "-", QUERY_TIME_MS: "-",
};
const h = loadHarness(join(HERE, "../harness.yaml"), values);
const hookWith = (id: string) => ((h.hooks ?? []).find((k) => k.id === id)!.with ?? {}) as Obj;
const fill = (t: string) => fillText(t, (n) => values[n]!);
let bad = 0;
const check = (name: string, ok: boolean) => {
  if (!ok) bad++;
  console.log(`research ${name}: ${ok ? "equal" : "DIFFERS"}`);
};

check("system prompt", String(h.prompt) === read("system-prompt-0.7.10.txt").replace(/\n$/, "") || String(h.prompt) === read("system-prompt-0.7.10.txt"));
const tools = JSON.parse(read("tools-0.7.10.json")) as Obj[];
const mine = Object.entries(h.tools ?? {}).map(([name, t]) => ({ type: "function", function: { name, description: (t as Obj).description, parameters: (t as Obj).input, strict: false } }));
check("tools (the research's 20 without web_search, in order)", JSON.stringify(mine) === JSON.stringify(tools.filter((t) => t.function.name !== "web_search")));
const first = read("first-messages-0.7.10.txt");
const parts = first.split(/^===== message \d+ \(user, content as [^)]*\) =====\n/m).slice(1);
check("deferred-tool catalog", parts[0]!.replace(/\n$/, "") === String(hookWith("mcode-catalog").text));
check("agent context", parts[1]!.startsWith(fill(String(hookWith("mcode-context").text))));
const last = read("compaction-request-last-message-0.7.10.txt");
check("checkpoint instruction", last.replace(/\n$/, "") === String(hookWith("mcode-compact").instruction) || last === String(hookWith("mcode-compact").instruction));
const after = read("compaction-after-0.7.10.txt");
const head = String(hookWith("mcode-compact").summary_head);
check("summary frame (head)", after.includes(head));
const tail = String(hookWith("mcode-compact").summary_tail);
// the lines without host values (the session folder, the task, its timestamp differ between the runs)
const fixed = tail.split("\n").filter((l) => !l.includes("${"));
check("summary frame (tail lines)", fixed.every((l) => after.includes(l)));
const sid = String(hookWith("mcode-compact").session_reminder);
check("session-id reminder", after.includes(sid));
process.exit(bad === 0 ? 0 : 1);
