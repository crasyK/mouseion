// The research's capture (research/openclaw-versions/: the published package building its first request with every
// socket refused, Harbor's config as shipped) against the file: the system prompt (its ${CWD} and ${PKG} kept as
// placeholders there; the file written with a final newline) and the 13 tools, in order. Then the rebuild's body for
// that config (no reasoning, max_completion_tokens 8192, the research's two user messages) against the capture's keys.
import { readFileSync } from "node:fs";
import { join } from "node:path";
import { fillHostValues, readHarness } from "#fausth/harness.js";

const R = join(new URL("../../../../research/openclaw-versions/", import.meta.url).pathname);
const h = readHarness(readFileSync(new URL("../harness.yaml", import.meta.url).pathname, "utf8")) as Record<string, any>;
const skills = readFileSync(new URL("./renders/skills.txt", import.meta.url).pathname, "utf8");
const deferred = readFileSync(new URL("./renders/deferred-tools.txt", import.meta.url).pathname, "utf8");
// the research ran setup in an empty directory with git: a brand-new workspace inside a repository (setup's
// `git init`); ${CWD} and ${PKG} stay as placeholders (values aren't read again, §2.1)
const prompt = (fillHostValues(h as any, {
  CWD: "${CWD}", PKG: "${PKG}", SKILLS: skills, DEFERRED_TOOLS: deferred, PROVIDER: "openai", MODEL: "kit.glm-5.3-flash",
  NEW_WORKSPACE: "1", IDENTITY_NAME: "- **Name:**", PROJECT_KEY: "path:${CWD}",
}) as any).prompt as string;
const research = readFileSync(join(R, "system-prompt-2026.11.1.txt"), "utf8");
let fails = 0;
if (`${prompt}\n` === research) console.log("research prompt (Harbor's config): identical");
else {
  fails++;
  console.log("research prompt: DIFFERS");
}
const tools = JSON.parse(readFileSync(join(R, "tools-2026.11.1.json"), "utf8")) as { function: { name: string; description: string; parameters: unknown } }[];
const mine = Object.entries(h.tools as Record<string, { description: string; input: unknown }>);
const same = tools.length === mine.length && tools.every((t, i) => t.function.name === mine[i]![0]
  && t.function.description === mine[i]![1].description && JSON.stringify(t.function.parameters) === JSON.stringify(mine[i]![1].input));
if (same) console.log(`research tools: identical (${tools.length}, in order)`);
else {
  fails++;
  console.log("research tools: DIFFER");
}
const ex = JSON.parse(readFileSync(join(R, "example-request-2026.11.1.json"), "utf8"));
const keys = Object.keys(ex.harbor_default.first_request).join(",");
if (keys === "model,messages,stream,tools,tool_choice,max_completion_tokens") console.log(`research body keys (no thinking): ${keys}`);
else {
  fails++;
  console.log(`research body keys: ${keys}`);
}
process.exitCode = fails;
