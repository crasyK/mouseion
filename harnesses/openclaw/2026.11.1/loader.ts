// The host values OpenClaw 2026.11.1's prompt names as ${NAME}, which Fausth fills at load (spec 0.7 §2.1; NOTES.md
// gap 4). Replay reads them from the recorded system prompt (`hostValuesFrom`, lib/ts `templateValues`);
// live takes this machine's paths and the eligible skills and deferred tools captured offline (checks/renders/).
import { existsSync, readFileSync } from "node:fs";
import { spawnSync } from "node:child_process";
import { dirname, join, resolve } from "node:path";
import { fileURLToPath } from "node:url";
import { templateValues } from "#lib/harness.js";

const HERE = dirname(fileURLToPath(import.meta.url));
export const HOST_VALUES = ["CWD", "PKG", "SKILLS", "DEFERRED_TOOLS", "PROVIDER", "MODEL", "NEW_WORKSPACE",
  "IDENTITY_NAME", "PROJECT_KEY"] as const;
export type HostValues = Record<(typeof HOST_VALUES)[number], string>;
const MULTILINE = new Set(["SKILLS", "DEFERRED_TOOLS"]);
/** The names of the prompt's line blocks (§2.1): NEW_WORKSPACE "1" for a brand-new workspace, "" for an existing one;
 * PROJECT_KEY the repository's project key inside a git repository, "" outside one (NOTES.md gap 4). */
const FLAGS = ["NEW_WORKSPACE", "PROJECT_KEY"] as const;
type Flags = Record<(typeof FLAGS)[number], boolean>;

/** The template with its line blocks decided (§2.1 step 2), the other placeholders left. */
function decided(template: string, on: Flags): string {
  const lines = template.split("\n");
  const out: string[] = [];
  for (let i = 0; i < lines.length; i++) {
    const flag = FLAGS.find((f) => lines[i] === `\${if ${f}}`);
    const end = flag ? lines.indexOf("${end}", i + 1) : -1;
    if (end < 0) {
      out.push(lines[i]!);
      continue;
    }
    if (on[flag!]) out.push(...lines.slice(i + 1, end));
    i = end;
  }
  return out.join("\n");
}

/** The host values as a recorded system prompt shows them, read against the template (the skills keep their
 * locations, the package directory included: values are not filled again, §2.1). A brand-new workspace's prompt
 * holds the NEW_WORKSPACE blocks' texts, an existing one's none; a prompt written inside a git repository holds the
 * Conversation Context section (its project key the value of PROJECT_KEY), one outside a repository none. */
export function hostValuesFrom(system: string, template: string): HostValues {
  for (const fresh of [false, true]) {
    for (const repo of [true, false]) {
      let v: Omit<HostValues, "NEW_WORKSPACE">;
      try {
        v = valuesFrom(system, decided(template, { NEW_WORKSPACE: fresh, PROJECT_KEY: repo }));
      } catch {
        continue;
      }
      if (repo && !v.PROJECT_KEY) continue;
      return { ...v, NEW_WORKSPACE: fresh ? "1" : "", PROJECT_KEY: repo ? v.PROJECT_KEY : "" } as HostValues;
    }
  }
  throw new Error("the recorded system prompt doesn't fit the template (another config, plugins, workspace files?)");
}

function valuesFrom(system: string, template: string): Omit<HostValues, "NEW_WORKSPACE"> {
  const values = templateValues(system, template, { multiline: MULTILINE, lazy: true });
  if (!values) throw new Error("the recorded system prompt doesn't fit the template (another config, plugins, workspace files?)");
  return values as Omit<HostValues, "NEW_WORKSPACE">;
}

/** Live: this machine's directories; the skills and deferred tools as OpenClaw listed them offline (they depend on
 * the binaries and plugins it finds, NOTES.md gap 4); the brand-new workspace's texts when `openclaw setup` seeded
 * BOOTSTRAP.md in the directory, else an existing workspace's; the project key of the git repository the directory
 * is in (OpenClaw's `path:<root>` when the repository has no origin remote; a remote's `<host>/<path>` key is not
 * ported), "" outside one (gap 4). */
export function liveHostValues(cwd: string, pkg: string, model: string): HostValues {
  const r = (f: string) => readFileSync(join(HERE, "checks", "renders", f), "utf8");
  const fresh = existsSync(join(cwd, "BOOTSTRAP.md"));
  return {
    CWD: cwd, PKG: pkg, PROVIDER: "openai", MODEL: model,
    SKILLS: r("skills.txt").replaceAll("${PKG}", pkg), DEFERRED_TOOLS: r("deferred-tools.txt"),
    NEW_WORKSPACE: fresh ? "1" : "",
    IDENTITY_NAME: fresh ? "- **Name:**" : "- Name: main",
    PROJECT_KEY: projectKey(cwd),
  };
}

/** OpenClaw's project key (src/agents/project-memory-scope.ts) for a repository without an origin remote. */
function projectKey(cwd: string): string {
  let dir = resolve(cwd);
  for (;;) {
    if (existsSync(join(dir, ".git"))) break;
    const up = dirname(dir);
    if (up === dir) return "";
    dir = up;
  }
  const origin = spawnSync("git", ["-C", dir, "config", "--get", "remote.origin.url"], { encoding: "utf8" });
  if (origin.status === 0 && origin.stdout.trim()) {
    throw new Error(`${dir} has an origin remote: OpenClaw's <host>/<path> project key is not ported (NOTES.md gap 4)`);
  }
  const esc = (v: string) => v.replaceAll("%", "%25").replaceAll(";", "%3b").replaceAll("<", "%3c").replaceAll(">", "%3e")
    .replaceAll("\r", "%0d").replaceAll("\n", "%0a");
  return `path:${esc(dir)}`;
}
