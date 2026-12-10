// The verdict lines tools/verify.py reads, and the report around them. The twin of lib/py/mouseion_lib/verdict.py.
//   TOKEN-IDENTICAL[ AS FAR AS RECORDED] (<s> of <n> requests also byte-identical[; <extra>]) | NOT TOKEN-IDENTICAL: <k> problem(s)
//   WIRE-IDENTICAL[ AS FAR AS RECORDED] (…) | NOT WIRE-IDENTICAL… | WIRE: <n> recorded request(s) the copy doesn't send
import { writeFileSync } from "node:fs";

export function token(problems: number, complete: boolean, sameBytes: number, compared: number, opt: { what?: string; extra?: string } = {}): string {
  if (problems > 0) return `NOT TOKEN-IDENTICAL: ${problems} problem(s)`;
  return `TOKEN-IDENTICAL${complete ? "" : " AS FAR AS RECORDED"} (${sameBytes} of ${compared} ${opt.what ?? "requests"} also byte-identical${opt.extra ? `; ${opt.extra}` : ""})`;
}

/** The copy's requests [method, path, body] against every recorded one, in order; on a difference, the first one
 * and two requests around it. */
export function wireSequence(expected: [string, string, string][], recorded: [string, string, string][], complete: boolean, theirs: string): { ok: boolean; lines: string[] } {
  const same = (a: [string, string, string], b: [string, string, string]) => a[0] === b[0] && a[1] === b[1] && a[2] === b[2];
  let first = -1;
  for (let i = 0; i < Math.min(expected.length, recorded.length); i++) if (!same(expected[i]!, recorded[i]!)) { first = i; break; }
  if (first < 0 && expected.length === recorded.length) return { ok: true, lines: [`WIRE-IDENTICAL${complete ? "" : " AS FAR AS RECORDED"} (${recorded.length} requests)`] };
  const i = first >= 0 ? first : Math.min(expected.length, recorded.length);
  const lines = [`NOT WIRE-IDENTICAL: first difference at request ${i + 1} of ${recorded.length} recorded, ${expected.length} from the copy`];
  const show = (x: [string, string, string] | undefined) => (x ? `${x[0]} ${x[1]} (${Buffer.byteLength(x[2])} bytes)` : "-");
  for (let j = Math.max(0, i - 2); j < Math.min(Math.max(expected.length, recorded.length), i + 3); j++) {
    lines.push(`  ${j === i ? ">" : " "} ${String(j + 1).padStart(3)}  copy ${show(expected[j]).padEnd(48)} ${theirs} ${show(recorded[j])}`);
  }
  return { ok: false, lines };
}

/** Every recorded request is one the copy sent (`how`: by what rules), or how many it doesn't send. */
export function wireCoverage(problems: number, unsent: number, complete: boolean, how: string): string {
  if (problems > 0) return "NOT WIRE-IDENTICAL";
  if (unsent > 0) return `WIRE: ${unsent} recorded request(s) the copy doesn't send`;
  return `WIRE-IDENTICAL${complete ? "" : " AS FAR AS RECORDED"} (${how})`;
}

/** The report's lines; `finish` writes them to `--report`, prints them and gives the exit code. */
export class Report {
  readonly lines: string[];
  constructor(...head: string[]) { this.lines = [...head]; }
  add(...lines: string[]): void { this.lines.push(...lines); }
  text(): string { return `${this.lines.join("\n")}\n`; }
  finish(ok: boolean, path?: string): number {
    const text = this.text();
    if (path) writeFileSync(path, text);
    process.stdout.write(text);
    return ok ? 0 : 1;
  }
}
