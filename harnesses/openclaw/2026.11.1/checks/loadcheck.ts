// Loads harness.yaml with the values of a recorded first request and checks the filled prompt is the recorded one.
import { readFileSync } from "node:fs";
import { loadHarness, promptTemplate } from "#lib/harness.js";
import { hostValuesFrom } from "../loader.js";
const HARNESS = new URL("../harness.yaml", import.meta.url).pathname;
for (const line of readFileSync(process.argv[2]!, "utf8").split("\n")) {
  if (!line) continue;
  const e = JSON.parse(line);
  if (e.url_path !== "/v1/chat/completions") continue;
  const system = JSON.parse(e.req_text).messages[0].content as string;
  const v = hostValuesFrom(system, promptTemplate(HARNESS));
  const h = loadHarness(HARNESS, v);
  console.log(h.prompt === system ? "prompt: identical" : "prompt: DIFFERS", Object.keys(h.tools ?? {}).length, "tools", JSON.stringify({ CWD: v.CWD, PKG: v.PKG, MODEL: v.MODEL, PROVIDER: v.PROVIDER }));
  break;
}
