// The host values OpenCode 2.2.7's prompt and websearch description name as ${NAME}, which Fausth fills at load (spec
// 0.7 §2.1; NOTES.md gap 6). Replay reads them from the recorded system prompt (`hostValuesFrom`, against the
// template with lib/ts `templateValues`), live computes them (`liveHostValues`). Loading, `$include` (title.yaml)
// included, is lib/ts `loadHarness`.
import { templateValues } from "#lib/harness.js";

export const HOST_VALUES = ["MODEL_NAME", "PROVIDER", "MODEL", "DATE_STRING", "CWD", "ROOT", "GIT", "YEAR"] as const;
export type HostValues = Record<(typeof HOST_VALUES)[number], string>;

/** The host values as a recorded system prompt shows them, read against the template in harness.yaml. */
export function hostValuesFrom(system: string, template: string, year?: string): HostValues {
  const values = templateValues(system, template);
  if (!values) throw new Error("the recorded system prompt doesn't fit the template (AGENTS.md, MCP, skills or another OpenCode?)");
  values.YEAR = year ?? /(\d{4})$/.exec(values.DATE ?? "")?.[1] ?? String(new Date().getFullYear());
  return values as HostValues;
}

/** Live: what OpenCode's instruction built-ins and identity plugin would write on this machine. */
export function liveHostValues(cwd: string, model: string, providerID: string, git: boolean): HostValues {
  const now = new Date();
  return {
    MODEL_NAME: model, PROVIDER: providerID, MODEL: model, DATE_STRING: now.toDateString(), CWD: cwd, ROOT: cwd,
    GIT: git ? "yes" : "no", YEAR: String(now.getFullYear()),
  };
}
