// Loads the entry's harness files with Fausth's reader and validator (host values filled with sample values).
import { readFileSync } from "node:fs";
import { fillHostValues, harnessErrors, readHarness, type Harness } from "#fausth/harness.js";
for (const f of process.argv.slice(2)) {
  const h = fillHostValues(readHarness(readFileSync(f, "utf8")) as unknown as Harness,
    { CWD: "/app", KIMI_OS: "Linux", KIMI_SHELL: "bash (`/bin/bash`)", CWD_LISTING: "(empty directory)", AGENTS_MD: "" });
  const errors = harnessErrors(h);
  console.log(f, errors.length === 0 ? "valid" : errors);
}
