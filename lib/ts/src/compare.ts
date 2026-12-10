// Comparing the copy's request with the recorded one: JSON first (members by name), then byte for byte.
// The twin of lib/py/mouseion_lib/compare.py.
import type { Obj } from "./recording.js";

export const LIMIT = 20; // differences listed per request

/** Members sorted by name, recursively; arrays keep their order. */
export function normalise(v: unknown): unknown {
  if (Array.isArray(v)) return v.map(normalise);
  if (v && typeof v === "object") return Object.fromEntries(Object.keys(v).sort().map((k) => [k, normalise((v as Obj)[k])]));
  return v;
}

/** The places where `a` (the copy's) and `b` (the original's, named `theirs`) differ, as `path: …` lines. */
export function diff(a: unknown, b: unknown, theirs: string, path = "$", out: string[] = [], width = 160): string[] {
  if (out.length >= LIMIT) return out;
  if (Array.isArray(a) && Array.isArray(b)) {
    if (a.length !== b.length) out.push(`${path}: length ${a.length} (copy) vs ${b.length} (${theirs})`);
    for (let i = 0; i < Math.min(a.length, b.length); i++) diff(a[i], b[i], theirs, `${path}[${i}]`, out, width);
  } else if (a && b && typeof a === "object" && typeof b === "object" && !Array.isArray(a) && !Array.isArray(b)) {
    for (const k of new Set([...Object.keys(a), ...Object.keys(b)])) {
      if (!(k in (a as Obj))) out.push(`${path}.${k}: only in ${theirs}'s`);
      else if (!(k in (b as Obj))) out.push(`${path}.${k}: only in the copy's`);
      else diff((a as Obj)[k], (b as Obj)[k], theirs, `${path}.${k}`, out, width);
    }
  } else if (JSON.stringify(a) !== JSON.stringify(b)) {
    const show = (x: unknown) => { const s = JSON.stringify(x) ?? "undefined"; return s.length > width ? `${s.slice(0, width - 3)}...` : s; };
    out.push(`${path}: ${show(a)} (copy) vs ${show(b)} (${theirs})`);
  }
  return out;
}

/** Where two texts first differ, with 60 characters on each side. */
export function firstByteDifference(a: string, b: string, theirs: string): string {
  let i = 0;
  while (i < a.length && i < b.length && a[i] === b[i]) i++;
  const at = (s: string) => JSON.stringify(s.slice(Math.max(0, i - 60), i + 60));
  return `bytes differ at offset ${i}: ...${at(a)} (copy) vs ...${at(b)} (${theirs})`;
}

/** The comparisons of one replay, as report lines: `<label>: identical, same bytes`, `<label>: identical JSON (bytes
 * differ at offset …)` or `<label>: <n> differences` and the differences indented. Counts feed the verdict lines. */
export class Tally {
  compared = 0;
  sameBytes = 0;
  problems = 0;
  /** `lines`: the report's own list, when the tally's lines go between the entry's other notes. */
  constructor(readonly theirs: string, readonly lines: string[] = [], readonly width = 160) {}

  /** One request: true when the JSON is the same (bytes may still differ). `note` ends the request's line (` [HTTP
   * 500]`); `extra` are further differences the entry found (headers), listed and counted with the body's; `strict`:
   * the same JSON in other bytes is a problem too (entries whose bodies must match byte for byte). */
  compare(label: string, mine: unknown, mineText: string, recorded: unknown, recordedText: string,
    opt: { note?: string; extra?: string[]; strict?: boolean } = {}): boolean {
    this.compared++;
    const d = [...diff(normalise(mine), normalise(recorded), this.theirs, "$", [], this.width), ...(opt.extra ?? [])];
    const note = opt.note ?? "";
    if (d.length > 0) {
      this.problems++;
      this.lines.push(`${label}: ${d.length}${d.length >= LIMIT ? "+" : ""} differences${note}`, ...d.map((x) => `  ${x}`));
      return false;
    }
    if (mineText === recordedText) {
      this.sameBytes++;
      this.lines.push(`${label}: identical, same bytes${note}`);
      return true;
    }
    this.lines.push(`${label}: identical JSON (${firstByteDifference(mineText, recordedText, this.theirs)})${note}`);
    if (opt.strict) {
      this.problems++;
      return false;
    }
    return true;
  }

  /** A problem that isn't a request's difference (the run stopped, requests left over). */
  problem(line: string): void {
    this.problems++;
    this.lines.push(line);
  }
}
