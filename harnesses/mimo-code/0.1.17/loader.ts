// The host values MiMo Code 0.1.17's prompt and the hooks' `with` name (spec 0.7.2 §2.1). Replay reads them from the
// recorded first request (`hostValuesFrom`), live computes them (`liveHostValues`). Loading, `$include` included, is
// lib/ts `loadHarness`. MIT, (c) 2026 MiMo Code, Xiaomi Corporation, (c) 2025 opencode.
export const HOST_VALUES = ["CWD", "XDG_DATA_HOME", "INSTRUCTIONS", "GIT_ROOT", "NO_GIT", "PLATFORM", "PROJECT_ID",
  "SESSION_ID"] as const;
export type HostValues = Record<(typeof HOST_VALUES)[number], string>;

export const SESSION_ENV_MARK = "<system-reminder>\nSession environment:\n";
export const MEMORY_MARK = "<system-reminder>\nMemory paths for this conversation";
export const LOOP_MARK = "<system-reminder>\nYour last 3 steps have been identical";

const ENV_RE = /^<system-reminder>\nSession environment:\n- Session directory: ([^\n]*)\n(?:- Git repository root: ([^\n]*)|(- Not inside a git repository))\n- Platform: ([^\n]*)\nRelative paths in tool calls resolve against the session directory\.\n<\/system-reminder>$/;
const MEM_RE = /^<system-reminder>\nMemory paths for this conversation — the real values of `<project_id>` and `<session_id>` in the Memory system instructions:\n- Project memory: (.*)\/mimocode\/memory\/projects\/([^/\n]+)\/MEMORY\.md\n- Current session memory directory: (.*)\/mimocode\/memory\/sessions\/([^/\n]+)\/\n<\/system-reminder>$/;

/** The values a recorded first user message's two reminder parts hold. */
export function reminderValues(env: string, mem: string): Omit<HostValues, "INSTRUCTIONS"> {
  const e = ENV_RE.exec(env);
  if (!e) throw new Error(`not MiMo's session-environment reminder: ${JSON.stringify(env.slice(0, 160))}`);
  const m = MEM_RE.exec(mem);
  if (!m || m[1] !== m[3]) throw new Error(`not MiMo's memory-paths reminder: ${JSON.stringify(mem.slice(0, 160))}`);
  return { CWD: e[1]!, GIT_ROOT: e[2] ?? "", NO_GIT: e[3] ? "yes" : "", PLATFORM: e[4]!, XDG_DATA_HOME: m[1]!, PROJECT_ID: m[2]!, SESSION_ID: m[4]! };
}

/** The host values as a recorded first request shows them: the system prompt read against the template (the data
 * directory, then the instruction files' slot), the user message's reminder parts. */
export function hostValuesFrom(system: string, template: string, env: string, mem: string): HostValues {
  const r = reminderValues(env, mem);
  const SLOT = "\n\n${INSTRUCTIONS}";
  if (!template.endsWith(SLOT)) throw new Error("the template doesn't end with the INSTRUCTIONS slot");
  const head = template.slice(0, -SLOT.length).replaceAll("${XDG_DATA_HOME}", r.XDG_DATA_HOME);
  if (!system.startsWith(head)) throw new Error("the recorded system prompt doesn't fit the template (MCP, user skills, another agent or another MiMo?)");
  const rest = system.slice(head.length);
  if (rest !== "" && !rest.startsWith("\n\nInstructions from: ")) throw new Error(`unexpected text after the skills: ${JSON.stringify(rest.slice(0, 120))}`);
  return { ...r, INSTRUCTIONS: rest.slice(2) };
}

/** Live: what MiMo would write on this machine (no instruction files read: a live smoke runs in a scratch folder). */
export function liveHostValues(cwd: string, dataHome: string, git: boolean): HostValues {
  const id = Array.from({ length: 14 }, () => "0123456789abcdefghijklmnopqrstuvwxyzABCDEFGHIJKLMNOPQRSTUVWXYZ"[Math.floor(Math.random() * 62)]).join("");
  return {
    CWD: cwd, XDG_DATA_HOME: dataHome, INSTRUCTIONS: "", GIT_ROOT: git ? cwd : "", NO_GIT: git ? "" : "yes",
    PLATFORM: process.platform, PROJECT_ID: "global", SESSION_ID: `ses_${Date.now().toString(16)}bare${id}`,
  };
}
