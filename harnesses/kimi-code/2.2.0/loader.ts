// The host values Kimi Code 2.2.0's prompt names as ${NAME}, which Fausth fills at load (spec 0.7 §2.1; NOTES.md gap
// 4). Replay reads them from the recorded system prompt (`hostValuesFrom`, lib/ts `templateValues`); live computes them
// (`liveHostValues`). Loading is lib/ts `loadHarness`.
import { existsSync, readdirSync, readFileSync, statSync } from "node:fs";
import { join } from "node:path";
import { templateValues } from "#lib/harness.js";

export const HOST_VALUES = ["CWD", "KIMI_OS", "KIMI_SHELL", "CWD_LISTING", "AGENTS_MD"] as const;
export type HostValues = Record<(typeof HOST_VALUES)[number], string>;

/** The host values as a recorded system prompt shows them, read against the template (multi-line values: the
 * listing and the AGENTS.md block). */
export function hostValuesFrom(system: string, template: string): HostValues {
  const values = templateValues(system, template, { multiline: ["CWD_LISTING", "AGENTS_MD"], lazy: true });
  if (!values) throw new Error("the recorded system prompt doesn't fit the template (MCP, skills, Windows, another profile?)");
  return values as HostValues;
}

/** Live: Kimi's values on this machine, approximately (the listing's sort and caps, AGENTS.md from the cwd only;
 * NOTES.md gap 4). */
export function liveHostValues(cwd: string): HostValues {
  const shell = process.env.SHELL || "/bin/bash";
  const names = existsSync(cwd) ? readdirSync(cwd) : [];
  const dirs = names.filter((n) => statSync(join(cwd, n)).isDirectory()).sort((a, b) => a.localeCompare(b));
  const files = names.filter((n) => !dirs.includes(n)).sort((a, b) => a.localeCompare(b));
  const entries = [...dirs.map((d) => `${d}/`), ...files];
  const listing = entries.length === 0 ? "(empty directory)"
    : entries.map((e, i) => `${i === entries.length - 1 ? "└── " : "├── "}${e}`).join("\n");
  const agents = join(cwd, "AGENTS.md");
  return {
    CWD: cwd, KIMI_OS: process.platform === "linux" ? "Linux" : process.platform, KIMI_SHELL: `${shell.split("/").pop()} (\`${shell}\`)`,
    CWD_LISTING: listing, AGENTS_MD: existsSync(agents) ? `<!-- From: ${agents} -->\n${readFileSync(agents, "utf8").trim()}` : "",
  };
}
