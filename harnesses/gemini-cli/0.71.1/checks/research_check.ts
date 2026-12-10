// The research's renders (research/gemini-cli-versions/, made from the 0.71.1 bundle on 2026-11-26 with their own
// placeholders) must come out of the rebuild's harness file and wire: both system prompt variants, the 15 declarations
// as sent, both session contexts.
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { fillText } from "#fausth/harness.js";
import { loadHarness } from "#lib/harness.js";
import { mainBody, newState } from "../wire.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const R = join(HERE, "../../../../research/gemini-cli-versions");
const read = (f: string) => readFileSync(join(R, f), "utf8");
let bad = 0;
const check = (what: string, ok: boolean) => { console.log(`research ${what}: ${ok ? "equal" : "DIFFERS"}`); if (!ok) bad++; };
const base = { PKG: "${PKG}", HOME: "${HOME}", PROJECT_TEMP_DIR: "${HOME}/.gemini/tmp/app", LOCALE_DATE: "${DATE}", PLATFORM: "linux", CWD: "${CWD}", SESSION_MEMORY: "" };
for (const [git, file] of [["", "system-prompt-0.71.1.txt"], ["yes", "system-prompt-0.71.1-git.txt"]] as const) {
  const h = loadHarness(join(HERE, "../harness.yaml"), { ...base, GIT_REPO: git, FOLDER_STRUCTURE: "" });
  check(file, h.prompt === read(file));
}
const h = loadHarness(join(HERE, "../harness.yaml"), { ...base, GIT_REPO: "", FOLDER_STRUCTURE: "" });
const tools = Object.entries(h.tools ?? {}).map(([name, t]) => ({ name, description: String((t as any).description), input: (t as any).input }));
const body = JSON.parse(mainBody({ system: "", tools, messages: [{ role: "user", text: "x" }] } as any, newState(), {}));
check("tools-0.71.1.json", JSON.stringify(body.tools) === JSON.stringify(JSON.parse(read("tools-0.71.1.json"))));
const ctxTemplate = String((h.hooks ?? []).find((k) => k.id === "gemini-session-context")!.with!.text);
const v = { ...base, PROJECT_TEMP_DIR: "${HOME}/.gemini/tmp/app" };
check("first-user-message-0.71.1.txt", fillText(ctxTemplate, (n) => ({ ...v, FOLDER_STRUCTURE: "Showing up to 200 items (files + folders).\n\n${CWD}/\n" } as any)[n]) === read("first-user-message-0.71.1.txt"));
const tree = read("first-user-message-0.71.1-files.txt").split("- **Directory Structure:**\n\n")[1]!.split("\n\n\n</session_context>")[0]!;
check("first-user-message-0.71.1-files.txt", fillText(ctxTemplate, (n) => ({ ...v, FOLDER_STRUCTURE: tree } as any)[n]) === read("first-user-message-0.71.1-files.txt"));
process.exit(bad ? 1 : 0);
