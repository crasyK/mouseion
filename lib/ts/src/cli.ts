// The runner's command line, the same in every entry:
//   run.ts replay <recording.jsonl> [--report FILE] [--log FILE] [entry options]
//   run.ts live --task <text|@file> --base-url <url> [--model <id>] [--key-env NAME] [--log FILE] [--no-tools] [entry options]
// `main` parses it (harness.flags) and calls the entry's `replay(path, opt)` or `live(opt)`, the exit code theirs, 2
// for a usage error or a thrown error. The twin of lib/py/mouseion_lib/cli.py (argparse there).
import { readFileSync, writeFileSync } from "node:fs";
import type { Log } from "#fausth/log.js";
import { flags } from "./harness.js";

export type Options = Record<string, string>;

export const USAGE = "usage: run.ts replay <recording.jsonl> [--report FILE] [--log FILE] | run.ts live --task <text|@file> --base-url <url> --model <id> [...]";

/** Parse `argv` and run the mode; sets `process.exitCode`. `before` sees the options first (an entry's `--harness`). */
export async function main(argv: string[], modes: {
  replay: (path: string, opt: Options) => Promise<number>;
  live: (opt: Options) => Promise<number>;
  usage?: string;
  before?: (opt: Options) => void;
}): Promise<void> {
  const { pos, opt } = flags(argv);
  const [mode, file] = pos;
  try {
    modes.before?.(opt);
    if (mode === "live") process.exitCode = await modes.live(opt);
    else if (mode === "replay" && file) process.exitCode = await modes.replay(file, opt);
    else {
      console.error(modes.usage ?? USAGE);
      process.exitCode = 2;
    }
  } catch (e) {
    console.error(e instanceof Error ? e.stack ?? e.message : String(e));
    process.exitCode = 2;
  }
}

/** `--task`: the text, or a file's text when it starts with `@`. */
export function task(text: string | undefined): string | undefined {
  return text?.startsWith("@") ? readFileSync(text.slice(1), "utf8") : text;
}

/** The model id the wire carries: `--model` without a LiteLLM-style provider prefix. */
export function modelId(name: string, prefix = "openai/"): string {
  return prefix && name.startsWith(prefix) ? name.slice(prefix.length) : name;
}

/** The run's log to `--log`, when given and the run got that far; `more`: further logs (a side run's, a child's) to
 * `<path><suffix>`. */
export function writeLog(path: string | undefined, log: Log | undefined, more: [string, Log][] = []): void {
  if (!path || !log) return;
  writeFileSync(path, log.text());
  for (const [suffix, l] of more) writeFileSync(`${path}${suffix}`, l.text());
}
