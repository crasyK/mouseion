// The host values Kilo CLI 7.8.32's prompt names as ${NAME}, filled at load (spec 0.7.2 §2.1), plus those of the
// environment hook's `with`, filled when it fires (MESSAGE_TIME, CWD, WORKTREE). Replay reads them from the recorded
// first request (`hostValuesFrom`), live computes them (`liveHostValues`). Loading, `$include` (title.yaml) included,
// is lib/ts `loadHarness`. MIT, (c) 2026 Kilo Code, (c) 2025 opencode.

export const HOST_VALUES = ["MODEL", "PROVIDER", "CWD", "GIT", "DATE_STRING", "XDG_CONFIG_HOME", "INSTRUCTIONS",
  "MESSAGE_TIME", "WORKTREE"] as const;
export type HostValues = Record<(typeof HOST_VALUES)[number], string>;

const esc = (s: string) => s.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
export const ENV_MARK = "\n\n<environment_details>\n";
const ENV_RE = /^\n\n<environment_details>\nMessage time: ([^\n]*)\nWorking directory: ([^\n]*)\nWorkspace root folder: ([^\n]*)\n<\/environment_details>$/;

/** The values a recorded environment part holds (the user message's second text part). */
export function environmentValues(part: string): { MESSAGE_TIME: string; CWD: string; WORKTREE: string } {
  const m = ENV_RE.exec(part);
  if (!m) throw new Error(`not Kilo's <environment_details> part: ${JSON.stringify(part.slice(0, 120))}`);
  return { MESSAGE_TIME: m[1]!, CWD: m[2]!, WORKTREE: m[3]! };
}

/** The host values as a recorded first request shows them: the system prompt read against the template (the
 * instruction files' line block as an optional group), the user message's environment part. */
export function hostValuesFrom(system: string, template: string, envPart: string): HostValues {
  const BLOCK = "\n${if INSTRUCTIONS}\n${INSTRUCTIONS}\n${end}";
  const [before, after] = template.split(BLOCK) as [string, string];
  if (after === undefined) throw new Error("the template has no INSTRUCTIONS line block");
  const names: string[] = [];
  const part = (t: string) => t.split(/\$\{([A-Z_]+)\}/).map((p, i) => {
    if (i % 2 === 0) return esc(p);
    names.push(p);
    return "([^\\n]*)";
  }).join("");
  const head = part(before);
  names.push("INSTRUCTIONS");
  const pattern = `^${head}(?:\\n(Instructions from: [\\s\\S]*?))?${part(after)}$`;
  const m = new RegExp(pattern).exec(system);
  if (!m) throw new Error("the recorded system prompt doesn't fit the template (MCP, memory, user skills, another agent or another Kilo?)");
  const values: Record<string, string> = {};
  names.forEach((n, i) => (values[n] = m[i + 1] ?? ""));
  return { ...values, ...environmentValues(envPart) } as HostValues;
}

/** Kilo's message time: the creation time as ISO UTC without milliseconds (kilocode/editor-context.ts). */
export function messageTime(d = new Date()): string {
  return `${d.toISOString().slice(0, 19)}Z`;
}

/** Live: what Kilo would write on this machine (no instruction files read: a live smoke runs in a scratch folder). */
export function liveHostValues(cwd: string, model: string, providerID: string, git: boolean, configHome: string): HostValues {
  return {
    MODEL: model, PROVIDER: providerID, CWD: cwd, GIT: git ? "yes" : "no", DATE_STRING: new Date().toDateString(),
    XDG_CONFIG_HOME: configHome, INSTRUCTIONS: "", MESSAGE_TIME: messageTime(), WORKTREE: git ? cwd : "/",
  };
}
