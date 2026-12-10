// Writes texts.yaml (the `call` hook's `with`) from Stagehand's own prompt builders.
//
//   node --import tsx checks/build_texts.ts <stagehand checkout>/packages/extension > texts.yaml
//
// <stagehand checkout>: github.com/browserbase/stagehand at tag @browserbasehq/stagehand@4.5.0 (a64ed2a8). prompt.ts
// is pure string building (its imports are types only), so it runs as it is. Each builder is called with sentinels
// that become the host values ${ACTION}, ${INSTRUCTION}, ${DOM}, ${PREVIOUS_ACTION}, ${EXTRACTED}; the supported
// actions are the enum's values as the services pass them (act and observe: all; step two: all but
// selectOptionFromDropdown); no variables and no user instructions (the run sets neither: their blocks are empty).
import { pathToFileURL } from "node:url";

const dir = process.argv[2];
if (!dir) throw new Error("usage: build_texts.ts <stagehand>/packages/extension");
const p = await import(pathToFileURL(`${dir}/prompt.ts`).href);
const h = await import(pathToFileURL(`${dir}/types/private/handlers.ts`).href);
const ALL: string[] = Object.values(h.SupportedUnderstudyAction);
const STEP2 = ALL.filter((a) => a !== h.SupportedUnderstudyAction.SELECT_OPTION_FROM_DROPDOWN);
const S = (n: string) => `\u0000${n}\u0000`;
const out: Record<string, string> = {
  act_system: p.buildActSystemPrompt("").content,
  observe_system: p.buildObserveSystemPrompt("", ALL, undefined).content,
  extract_system: p.buildExtractSystemPrompt(false, "", false).content,
  metadata_system: p.buildMetadataSystemPrompt().content,
  // act: buildObserveUserMessage(buildActPrompt(action, actions, variables), tree) (actService, inference.act)
  act_user: p.buildObserveUserMessage(p.buildActPrompt(S("ACTION"), ALL, undefined), S("DOM")).content,
  // the second act call of a two-step action: buildStepTwoPrompt(instruction, describeAction(first), actions - dropdown)
  step_two_user: p.buildObserveUserMessage(p.buildStepTwoPrompt(S("ACTION"), S("PREVIOUS_ACTION"), STEP2, undefined), S("DOM")).content,
  observe_user: p.buildObserveUserMessage(S("INSTRUCTION"), S("DOM")).content,
  extract_user: p.buildExtractUserPrompt(S("INSTRUCTION"), S("DOM"), false, undefined).content.text,
  metadata_user: p.buildMetadataPrompt(S("INSTRUCTION"), { "@@EXTRACTED@@": 0 }).content,
};
// buildMetadataPrompt writes JSON.stringify(extraction, null, 2): the sentinel object stands for the whole JSON text
out.metadata_user = out.metadata_user.replace(`{\n  "@@EXTRACTED@@": 0\n}`, S("EXTRACTED"));
if (!out.metadata_user.includes(S("EXTRACTED"))) throw new Error("metadata_user: the sentinel object was not found");
const lines = ["# Stagehand 4.5.0's request texts (packages/extension/prompt.ts at tag @browserbasehq/stagehand@4.5.0, MIT,",
  "# Copyright (c) 2024 Browserbase Inc.), written by checks/build_texts.ts from Stagehand's own builders; do not edit by hand.",
  "# ${NAME} are the host's values when the `call` hook fires (harness.yaml)."];
for (const [k, v] of Object.entries(out)) {
  if (v.includes("${")) throw new Error(`${k}: a literal \${ would need $\${`);
  const text = v.replace(/\u0000([A-Z_]+)\u0000/g, (_, n) => `\${${n}}`);
  if (text.includes("\u0000")) throw new Error(`${k}: a sentinel was not replaced`);
  lines.push(`${k}: ${JSON.stringify(text)}`);
}
console.log(lines.join("\n"));
