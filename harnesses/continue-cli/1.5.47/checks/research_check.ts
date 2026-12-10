// The research's renders of Continue CLI 1.5.47 (research/continue-cli-versions/, captured 2026-11-26 from the same
// package) must come out of the rebuild's file: the two system prompts (no git; a git repository with an untracked file
// and an AGENTS.md), the 11 tools, the example request's system prompt, tools and key order, and the compaction prompt.
//   node --import tsx harnesses/continue-cli/1.5.47/checks/research_check.ts
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { loadHarness } from "#lib/harness.js";

type Obj = Record<string, any>;
const HERE = dirname(fileURLToPath(import.meta.url));
const R = join(HERE, "../../../../research/continue-cli-versions");
const read = (f: string) => readFileSync(join(R, f), "utf8");
const base = { CWD: "${CWD}", GIT_REPO: "false", DATE_UTC: "${DATE}", GIT_STATUS: "Not a git repository", USER_RULES: "", SKILLS: "" };
const h = loadHarness(join(HERE, "../harness.yaml"), base);
let bad = 0;
const check = (name: string, ok: boolean) => {
  if (!ok) bad++;
  console.log(`research ${name}: ${ok ? "equal" : "DIFFERS"}`);
};

check("system prompt (no git)", String(h.prompt) === read("system-prompt-1.5.47.txt"));
const git = read("system-prompt-1.5.47-git-agents-md.txt");
const gitStatus = /will not update during the conversation\.\n\n([\s\S]*?)\n<\/context>\n<context name="commitSignature">/.exec(git)![1]!;
const rules = /\n\n<context name="userRules">\n([\s\S]*)\n<\/context>$/.exec(git)![1]!;
const hg = loadHarness(join(HERE, "../harness.yaml"), { ...base, GIT_REPO: "true", GIT_STATUS: gitStatus, USER_RULES: rules });
check("system prompt (git repository, AGENTS.md)", String(hg.prompt) === git);
const tools = JSON.parse(read("tools-1.5.47.json")) as Obj[];
const mine = Object.entries(h.tools ?? {}).map(([name, t]) => ({ type: "function", function: { name, description: (t as Obj).description, parameters: (t as Obj).input } }));
check("tools (11, in order)", JSON.stringify(mine) === JSON.stringify(tools));
const ex = JSON.parse(read("example-request-1.5.47.json")) as Obj;
check("example request: keys", JSON.stringify(Object.keys(ex)) === JSON.stringify(["model", "messages", "stream", "tools", "stream_options", "reasoning_effort"])
  && ex.stream === true && JSON.stringify(ex.stream_options) === '{"include_usage":true}' && ex.reasoning_effort === "high");
check("example request: system prompt", ex.messages[0].content === String(h.prompt));
check("example request: tools", JSON.stringify(ex.tools) === JSON.stringify(mine));
const comp = JSON.parse(read("compaction-request-1.5.47.json")) as Obj;
const prompt = String(((h.hooks ?? []).find((k) => k.id === "cn-compact")!.with as Obj).prompt);
check("compaction prompt", comp.messages.at(-1).role === "user" && comp.messages.at(-1).content === prompt);
process.exit(bad === 0 ? 0 : 1);
