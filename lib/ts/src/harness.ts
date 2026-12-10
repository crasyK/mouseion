// The harness file around the Fausth engine, and the runner's command line. The twin of
// lib/py/mouseion_lib/harness.py (Python entries use argparse).
import { fillHostValues, harnessErrors, type Harness } from "#fausth/harness.js";
import type { Log } from "#fausth/log.js";
import { readHarnessFile } from "#fausth/node.js";
import type { Obj } from "./recording.js";

export const ALLOW: { ok: true; result: Obj } = { ok: true, result: { decision: "allow" } };

/** A binding's answer carrying a hook decision. */
export function decision(name: string, members: Obj = {}): { ok: true; result: Obj } {
  return { ok: true, result: { decision: name, ...members } };
}

/** Read a harness file with its `{$include: <path>}` resolved (§2), fill the host's values (§2.1) when given, and
 * refuse an invalid one. `when` maps hook ids to conditions that replace those hooks' `when` (Fausth 0.7.4 §5.5)
 * before the check, as the original's own setting (a configured threshold or window) changes its trigger; a hook id
 * the file doesn't have is an error. */
export function loadHarness(path: string, values?: Record<string, unknown>, when?: Record<string, unknown>): Harness {
  let h = readHarnessFile(path) as unknown as Harness;
  for (const [id, cond] of Object.entries(when ?? {})) setWhen(h, id, cond);
  if (values !== undefined) h = fillHostValues(h, values);
  const errors = harnessErrors(h);
  if (errors.length > 0) throw new Error(`invalid harness: ${errors.join("; ")}`);
  return h;
}

/** Replace the `when` of the hook with this id (an error when there is none). */
export function setWhen(h: Harness, id: string, when: unknown): void {
  const hook = ((h as unknown as { hooks?: Obj[] }).hooks ?? []).find((x) => x.id === id);
  if (!hook) throw new Error(`invalid harness: no hook ${id}`);
  hook.when = when;
}

/** The `when` of the hook with this id in the file at `path`, with `bound` added to its `tokens` count's `min`, which
 * becomes a list of bounds (Fausth 0.7.5 §5.5: the count reaches the smallest), as the original's own setting (a
 * configured threshold) adds one to the file's own; for `loadHarness`'s `when`. An error when the hook has no single
 * `tokens` count with a `min`. */
export function whenWithBound(path: string, id: string, bound: unknown): unknown {
  const hook = ((readHarnessFile(path) as { hooks?: Obj[] }).hooks ?? []).find((x) => x.id === id);
  if (!hook) throw new Error(`invalid harness: no hook ${id}`);
  const list = (Array.isArray(hook.when) ? hook.when : hook.when === undefined ? [] : [hook.when]) as Obj[];
  const counts = list.filter((c) => c.count === "tokens" && c.min !== undefined);
  if (counts.length !== 1) throw new Error(`invalid harness: hook ${id} has no single tokens count with a min`);
  const when = list.map((c) => (c === counts[0] ? { ...c, min: [bound, ...(Array.isArray(c.min) ? c.min : [c.min])] } : c));
  return Array.isArray(hook.when) ? when : when[0];
}

/** The prompt as the harness file holds it (placeholders unfilled): the template `templateValues` reads against. */
export function promptTemplate(path: string): string {
  return String((readHarnessFile(path) as { prompt?: unknown }).prompt ?? "");
}

/** The host values a rendered text shows, read against its template (`${NAME}` placeholders): each value one line
 * (`[^\n]*`), or any text for the names in `multiline`; `lazy` makes the values match as little as they can. A name in
 * several places must have one value. Null when the text doesn't fit the template. */
export function templateValues(text: string, template: string, opt: { multiline?: Iterable<string>; lazy?: boolean } = {}): Record<string, string> | null {
  const multi = new Set(opt.multiline ?? []);
  const q = opt.lazy ? "?" : "";
  const names: string[] = [];
  const pattern = template.split(/\$\{([A-Z_]+)\}/).map((p, i) => {
    if (i % 2 === 0) return p.replace(/[.*+?^${}()|[\]\\]/g, "\\$&");
    names.push(p);
    return multi.has(p) ? `([\\s\\S]*${q})` : `([^\\n]*${q})`;
  }).join("");
  const m = new RegExp(`^${pattern}$`).exec(text);
  if (!m) return null;
  const values: Record<string, string> = {};
  names.forEach((n, i) => {
    if (n in values && values[n] !== m[i + 1]) throw new Error(`host value ${n} differs between its places`);
    values[n] = m[i + 1]!;
  });
  return values;
}

/** The `with` of the hook with this id. */
export function hookWith(h: Harness, id: string): Obj {
  const hook = h.hooks?.find((x) => x.id === id);
  if (!hook) throw new Error(`the harness has no hook ${id}`);
  return (hook.with ?? {}) as Obj;
}

/** The run's end reason (`stop`, `harness_end`, `host_end`, …). */
export function runEnd(log: Log): string {
  return String([...log.entries].reverse().find((e) => e.type === "run_end")?.reason ?? "");
}

/** The text of the hook decision that ended the run (`harness_end`). */
export function endText(log: Log): string {
  return String([...log.entries].reverse().find((e) => e.type === "hook" && e.decision === "end")?.text ?? "");
}

/** `--name value` options and positional words; `--name` before another option or at the end is a switch (""). */
export function flags(argv: string[]): { pos: string[]; opt: Record<string, string> } {
  const pos: string[] = [];
  const opt: Record<string, string> = {};
  for (let i = 0; i < argv.length; i++) {
    const a = argv[i]!;
    if (!a.startsWith("--")) pos.push(a);
    else if (argv[i + 1] === undefined || argv[i + 1]!.startsWith("--")) opt[a.slice(2)] = "";
    else opt[a.slice(2)] = argv[++i]!;
  }
  return { pos, opt };
}
