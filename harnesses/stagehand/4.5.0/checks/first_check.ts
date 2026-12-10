// The static check's second half: the copy against what Stagehand's own code sent (checks/capture.ts's captured.json).
//
//   node --import tsx checks/first_check.ts <capture out dir> <stagehand checkout> [<recording> <world>]...
//
// 1. texts.yaml is what Stagehand's prompt builders make (build_texts.ts run again, compared byte for byte);
// 2. schemas.json is what capture.ts saw on the wire for Act, Observation and Metadata;
// 3. every captured request: the copy's (texts.yaml filled by Fausth's fillWith, as the engine fills the hook `call`'s
//    `with`; wire.ts's schema and body) byte for byte, and the AI SDK's headers;
// 4. every scripted reply: the copy's read (wire.ts readReply) fails where Stagehand's failed, and for an extraction
//    the Metadata request the copy builds from its own parse is the captured one (key order, extra members, numbers);
// 5. each given recording replays (run.ts) TOKEN- and WIRE-IDENTICAL, and a one-byte change in its second request and
//    in its world log's first tree is each caught.
import { execFileSync, spawnSync } from "node:child_process";
import { readFileSync, writeFileSync, mkdtempSync } from "node:fs";
import { tmpdir } from "node:os";
import { dirname, join } from "node:path";
import { fileURLToPath } from "node:url";
import { fillWith } from "#fausth/harness.js";
import type { Json } from "#fausth/values.js";
import { hookWith, loadHarness } from "#lib/harness.js";
import { body, describeAction, extractSchema, HEADERS, ReadError, readReply, SCHEMAS, type Obj } from "../wire.js";

const HERE = dirname(fileURLToPath(import.meta.url));
const ROOT = join(HERE, "../../../..");
const [capDir, checkout, ...pairs] = process.argv.slice(2);
if (!checkout) throw new Error("usage: first_check.ts <capture out dir> <stagehand checkout> [<recording> <world>]...");
const lines: string[] = [];
let bad = 0;
const ok = (cond: boolean, what: string) => { lines.push(`${cond ? "OK  " : "FAIL"} ${what}`); if (!cond) bad++; };

// 1, 2
const texts = execFileSync("node", ["--import", "tsx", join(HERE, "build_texts.ts"), join(checkout, "packages/extension")], { cwd: ROOT, encoding: "utf8" });
ok(texts === readFileSync(join(HERE, "../texts.yaml"), "utf8"), "texts.yaml is what Stagehand's prompt builders make");
ok(JSON.stringify(JSON.parse(readFileSync(join(capDir, "schemas.json"), "utf8"))) === JSON.stringify(SCHEMAS), "schemas.json is what Stagehand's code sent for Act, Observation, Metadata");

// 3, 4
const harness = loadHarness(join(HERE, "../harness.yaml"));
const w = hookWith(harness, "call") as { [k: string]: Json };
const texts2 = (kind: string, values: Record<string, string>) => {
  const v = { ACTION: "", PREVIOUS_ACTION: "", INSTRUCTION: "", DOM: "", EXTRACTED: "", ...values };
  const f = fillWith(harness, w, v) as Record<string, string>;
  return { system: f[kind === "step_two" ? "act_system" : `${kind}_system`]!, user: f[`${kind}_user`]! };
};
const scenarios = JSON.parse(readFileSync(join(capDir, "captured.json"), "utf8")) as Obj[];
let requests = 0, same = 0;
for (const sc of scenarios) {
  const captured = sc.captured as { body: string; headers: Record<string, string> }[];
  const kind = sc.kind as string;
  const mine: string[] = [];
  const schema = kind === "act" || kind === "step_two" ? SCHEMAS.Act : kind === "observe" ? SCHEMAS.Observation : extractSchema(sc.schema as Obj);
  const name = kind === "observe" ? "Observation" : kind === "extract" ? "Extraction" : "Act";
  const t = texts2(kind, { ACTION: (sc.action as string) ?? "", PREVIOUS_ACTION: (sc.previous as string) ?? "", INSTRUCTION: (sc.instruction as string) ?? "", DOM: sc.dom as string });
  mine.push(body(sc.model as string, name, schema, t.system, t.user));
  let readFailed = false;
  try {
    const parsed = readReply(schema, (sc.replies as string[])[0]!);
    if (kind === "extract") {
      const m = texts2("metadata", { INSTRUCTION: sc.instruction as string, EXTRACTED: JSON.stringify(parsed, null, 2) });
      mine.push(body(sc.model as string, "Metadata", SCHEMAS.Metadata, m.system, m.user));
      readReply(SCHEMAS.Metadata, (sc.replies as string[])[1]!);
    }
  } catch (e) {
    if (!(e instanceof ReadError)) throw e;
    readFailed = true;
  }
  ok(readFailed === (sc.error !== null), `${String(sc.name)}: the copy's read ${readFailed ? "fails" : "succeeds"} as Stagehand's did${sc.error ? ` (${String(sc.error)})` : ""}`);
  ok(mine.length === captured.length, `${String(sc.name)}: ${captured.length} request(s), the copy ${mine.length}`);
  for (let i = 0; i < Math.min(mine.length, captured.length); i++) {
    requests++;
    const sameBytes = mine[i] === captured[i]!.body;
    if (sameBytes) same++;
    const hdr = Object.entries(HEADERS).every(([k, v]) => captured[i]!.headers[k] === v);
    ok(sameBytes && hdr, `${String(sc.name)} request ${i + 1}: same bytes${hdr ? ", same headers" : ", HEADERS DIFFER"}`);
  }
}
ok(describeAction({ method: "click", description: "Size", arguments: ["left"] }) === "method: click, description: Size, arguments: left", "describeAction");
lines.push(`captured requests: ${same} of ${requests} byte-identical`);

// 5
const tmp = mkdtempSync(join(tmpdir(), "stagehand-check-"));
const replay = (rec: string, world: string) => spawnSync("node", ["--import", "tsx", join(HERE, "../run.ts"), "replay", rec, "--world", world], { cwd: ROOT, encoding: "utf8" }).stdout;
for (let i = 0; i + 1 < pairs.length; i += 2) {
  const [rec, world] = [pairs[i]!, pairs[i + 1]!];
  const out = replay(rec, world);
  ok(/^TOKEN-IDENTICAL/m.test(out) && /^WIRE-IDENTICAL/m.test(out), `${rec}: ${out.split("\n").filter((l) => /IDENTICAL/.test(l)).join(" | ")}`);
  const recLines = readFileSync(rec, "utf8").split("\n");
  const target = recLines.length > 2 ? 1 : 0;
  const e = JSON.parse(recLines[target]!) as Obj;
  const text = e.req_text as string;
  const at = text.indexOf("\"content\":\"") + 12;
  e.req_text = text.slice(0, at) + (text[at] === "x" ? "y" : "x") + text.slice(at + 1);
  recLines[target] = JSON.stringify(e);
  writeFileSync(join(tmp, "rec.jsonl"), recLines.join("\n"));
  ok(/^NOT TOKEN-IDENTICAL/m.test(replay(join(tmp, "rec.jsonl"), world)), `${rec}: a one-byte change in request ${target + 1} is caught`);
  const wl = readFileSync(world, "utf8").split("\n").filter(Boolean).map((l) => JSON.parse(l) as Obj);
  const first = wl.find((x) => x.kind === "call" && (x.snapshot as Obj)?.tree && x.name !== "Metadata")!;
  const tree = (first.snapshot as Obj).tree as string;
  (first.snapshot as Obj).tree = tree.replace(/: (\S)/, (_, c: string) => `: ${c === "x" ? "y" : "x"}`);
  writeFileSync(join(tmp, "world.jsonl"), wl.map((x) => JSON.stringify(x)).join("\n") + "\n");
  ok(/^NOT TOKEN-IDENTICAL/m.test(replay(rec, join(tmp, "world.jsonl"))), `${rec}: a one-byte change in the world log's first tree is caught`);
}
lines.push(bad === 0 ? "ALL OK" : `${bad} FAILED`);
console.log(lines.join("\n"));
process.exitCode = bad === 0 ? 0 : 1;
