// The host values Qwen Code 0.25.2's prompt names as ${NAME}, which Fausth fills at load (spec 0.7 §2.1; NOTES.md gap
// 2). Qwen derives them all from two facts, the cwd and the home directory, plus whether the cwd is in a git
// repository; replay reads those from the recorded first request, live from the machine. Loading, `$include`
// (extraction.yaml) included, is lib/ts `loadHarness`.
import { join, relative } from "node:path";

export interface HostValues { CWD: string; HOME: string; CWD_SLUG: string; OUTPUT_LANGUAGE_REL: string; GIT: string }

/** Qwen's values from the cwd, the home directory and git (core/prompts.ts, memory/paths.ts sanitizeCwd). */
export function hostValues(cwd: string, home: string, git: boolean): HostValues {
  return {
    CWD: cwd,
    HOME: home,
    CWD_SLUG: cwd.replace(/[^a-zA-Z0-9]/g, "-"),
    OUTPUT_LANGUAGE_REL: relative(cwd, join(home, ".qwen", "output-language.md")),
    GIT: git ? "yes" : "",
  };
}
