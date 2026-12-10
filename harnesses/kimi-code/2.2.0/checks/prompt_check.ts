// The research's renders of Kimi's system prompt (research/kimi-code-versions/: the board-like one in /app, and one
// with a git repository and an AGENTS.md) read against harness.yaml's template and filled back in: each must come out
// byte for byte (the board's trial recorded the first one; README there, §Verification).
import { readFileSync } from "node:fs";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { fillHostValues, readHarness, type Harness } from "#fausth/harness.js";
import { promptTemplate } from "#lib/harness.js";
import { hostValuesFrom } from "../loader.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const RESEARCH = join(HERE, "../../../../research/kimi-code-versions");
const harness = join(HERE, "../harness.yaml");
let fails = 0;
for (const f of ["system-prompt-2.2.0.txt", "system-prompt-2.2.0-git-agents-md.txt"]) {
  const system = readFileSync(join(RESEARCH, f), "utf8").replaceAll("${CWD}", "/app").replace(/\n$/, "");
  const values = hostValuesFrom(system, promptTemplate(harness));
  // DATE: the reminders' value in the hooks' `with` (given at load too, §2.1); the prompt doesn't use it
  const filled = fillHostValues(readHarness(readFileSync(harness, "utf8")) as unknown as Harness, { ...values, DATE: "2026-01-01" }).prompt;
  const ok = filled === system;
  if (!ok) fails++;
  console.log(`${f}: ${ok ? "identical" : "DIFFERS"} (${system.length} chars)`);
}
process.exitCode = fails;
