// The replay loop's shared part: the copy's requests walk one recorded request stream; an unanswered recorded
// request is, when the entry's harness re-sends it unchanged (`resend`), sent again, and becomes an `attempt` text
// for the engine (Fausth 0.7.3 §7, the response's `attempts`). The twin of lib/py/mouseion_lib/replay.py.
import { HostEnd } from "#fausth/engine.js";
import type { Log } from "#fausth/log.js";
import { canonical, type Json } from "#fausth/values.js";
import { writeLog } from "./cli.js";
import type { Tally } from "./compare.js";
import { runEnd } from "./harness.js";
import { answered, sequence, type Line, type Obj, type RequestLine } from "./recording.js";
import { type Report, token, wireCoverage, wireSequence } from "./verdict.js";

export interface StreamOptions {
  method?: string;
  /** the path the copy's requests go to (for the wire verdict) */
  path?: string;
  /** an unanswered request is sent again unchanged */
  resend?: boolean;
  resendNote?: string;
  attemptText?: (e: RequestLine) => string;
  label?: (n: number, e: RequestLine) => string;
}

export class Stream {
  k = 0;
  resent = 0;
  ended = "";
  readonly expected: [string, string, string][] = [];
  private readonly o: Required<StreamOptions>;
  constructor(readonly lines: RequestLine[], readonly tally: Tally, opt: StreamOptions = {}) {
    this.o = {
      method: "POST", path: "/v1/chat/completions", resend: true, resendNote: "sends the same request again",
      attemptText: (e) => `seq ${e.seq}: no answer (status ${e.status}, ${String(e.error ?? "") || "disconnected"})`,
      label: (n, e) => `request ${n} (seq ${e.seq})`, ...opt,
    };
  }

  /** The recorded request that answered the copy's `mine` (written as `text`) and the attempts before it. Throws
   * HostEnd where the recording ends. */
  send(mine: unknown, text: string): { line: RequestLine; attempts: string[] } {
    const attempts: string[] = [];
    for (;;) {
      const e = this.lines[this.k];
      if (!e) {
        this.ended = `the recording ends before the copy's request ${this.k + 1}`;
        throw new HostEnd(this.ended);
      }
      this.k++;
      this.expected.push([this.o.method, this.o.path, text]);
      this.tally.compare(this.o.label(this.k, e), mine, text, e.body, e.req_text);
      if (answered(e) || !this.o.resend) return { line: e, attempts };
      this.resent++;
      attempts.push(this.o.attemptText(e));
      this.tally.lines.push(`  no answer (status ${e.status}, ${String(e.error ?? "") || "disconnected"}): ${this.o.resendNote}`);
    }
  }

  /** The next recorded request without using it. */
  peek(): RequestLine | undefined { return this.lines[this.k]; }
  /** Recorded requests the copy never sent. */
  left(): number { return this.lines.length - this.k; }
  /** The next recorded request's body (where a tool result the copy needs is). */
  nextBody(): Obj | undefined { return this.lines[this.k]?.body; }
}

// ---------- the calls of a reply ----------

/** `Calls.take`/`advance` without arguments to match. */
export const ANY: unique symbol = Symbol("any arguments");

/** Whether a call's argument text (as the model sent it) reads as the arguments the engine ran it with, by canonical
 * form (Fausth §1). `empty`: what an empty or blank text stands for (`{}` for harnesses that read it so); a text that
 * isn't JSON matches only that too. */
export function sameArguments(text: string, args: Json, opt: { loads?: (t: string) => Json; empty?: Json | typeof ANY } = {}): boolean {
  const empty = opt.empty ?? ANY;
  const asEmpty = () => empty !== ANY && canonical(empty as Json) === canonical(args);
  if (!text.trim()) return asEmpty();
  try {
    return canonical((opt.loads ?? ((t: string) => JSON.parse(t) as Json))(text)) === canonical(args);
  } catch {
    return asEmpty();
  }
}

/** The calls of the reply the engine is working through, so that a binding (a tool's, `pre_check`'s) finds the
 * recorded call it stands for: by tool name and, when given, by arguments. `take` removes the first match (calls may
 * run in any order); `advance` walks forward from the last one found (the engine's order, nothing removed). */
export class Calls<C = { name: string; arguments: string }> {
  items: C[] = [];
  cursor = -1;
  constructor(private readonly o: {
    name?: (c: C) => string;
    /** whether the call was sent with the arguments the engine runs it with */
    same?: (c: C, args: Json) => boolean;
  } = {}) {}

  private nameOf(c: C): string { return this.o.name ? this.o.name(c) : String((c as { name?: unknown }).name); }
  private fits(c: C, tool: string, args: Json | typeof ANY): boolean {
    if (this.nameOf(c) !== tool) return false;
    if (args === ANY) return true;
    return this.o.same ? this.o.same(c, args as Json) : sameArguments(String((c as { arguments?: unknown }).arguments ?? ""), args as Json);
  }

  /** A new reply's calls, in order. */
  reply(calls: Iterable<C>): void {
    this.items = [...calls];
    this.cursor = -1;
  }
  /** The first call of `tool` (with these arguments; and `where`), removed; undefined when none. */
  take(tool: string, args: Json | typeof ANY = ANY, where?: (c: C) => boolean): C | undefined {
    const i = this.items.findIndex((c) => this.fits(c, tool, args) && (!where || where(c)));
    return i < 0 ? undefined : this.items.splice(i, 1)[0];
  }
  /** The first call of `tool` (with these arguments), left in place. */
  find(tool: string, args: Json | typeof ANY = ANY): C | undefined {
    return this.items.find((c) => this.fits(c, tool, args));
  }
  /** The next call of `tool` (with these arguments) after the last one found; it becomes the current one. */
  advance(tool: string, args: Json | typeof ANY = ANY): C | undefined {
    for (let i = this.cursor + 1; i < this.items.length; i++) {
      if (this.fits(this.items[i]!, tool, args)) {
        this.cursor = i;
        return this.items[i];
      }
    }
    return undefined;
  }
  get length(): number { return this.items.length; }
}

/** A call's result as the original sent it: from the first of the later recorded requests that carries it (`find`:
 * how the entry's wire shows a result in a request body). */
export function recordedResult<T>(bodies: Iterable<Obj | undefined>, find: (body: Obj) => T | undefined): T | undefined {
  for (const b of bodies) {
    if (!b) continue;
    const r = find(b);
    if (r !== undefined) return r;
  }
  return undefined;
}

// ---------- the replay's end ----------

/** Run the copy and note how its run ended: where the recording ends (`host_end`, a report line), at a hook's end
 * (`harness_end`: the entry's line, or a problem without one), at the end of the conversation (`stop`), or else a
 * problem; a thrown error is a problem too. `stop` gives the host's note on why it stopped. */
export async function runRecorded(go: () => Promise<Log>, tally: Tally, stop: () => string,
  opt: { harnessEnd?: (log: Log) => string } = {}): Promise<{ log?: Log; reason: string }> {
  try {
    const log = await go();
    const reason = runEnd(log);
    if (reason === "host_end") tally.lines.push(`the copy ends where the recording does (host_end): ${stop()}`);
    else if (reason === "harness_end" && opt.harnessEnd) tally.lines.push(opt.harnessEnd(log));
    else if (reason !== "stop") tally.problem(`run stopped (${reason}): ${stop()}`);
    return { log, reason };
  } catch (e) {
    tally.problem(`run stopped: ${e instanceof Error ? e.message : String(e)}`);
    return { reason: "" };
  }
}

/** The verdicts of a replay: the token line and the wire line(s), the log to `--log` (and `logs`, a side run's, to
 * `--log` + suffix), the report to `--report`; the exit code. The wire is either the copy's requests against every
 * recorded one in order (`sequence`: Python's `finish`) or every recorded request one the copy sent, `unsent` the
 * recorded ones it doesn't send (`how`: by what rules). */
export function finish(report: Report, tally: Tally, complete: boolean, opt: Record<string, string | undefined>, w: {
  log?: Log; logs?: [string, Log][]; what?: string; extra?: string;
  sequence?: { expected: [string, string, string][]; lines: Line[]; theirs: string };
  unsent?: number; how?: string;
}): number {
  report.add(token(tally.problems, complete, tally.sameBytes, tally.compared, { what: w.what, extra: w.extra }));
  let ok: boolean;
  if (w.sequence) {
    const s = wireSequence(w.sequence.expected, sequence(w.sequence.lines), complete, w.sequence.theirs);
    report.add(...s.lines);
    ok = tally.problems === 0 && s.ok;
  } else {
    const unsent = w.unsent ?? 0;
    report.add(wireCoverage(tally.problems, unsent, complete, w.how ?? "every recorded request is one the copy sent"));
    ok = tally.problems === 0 && unsent === 0;
  }
  writeLog(opt.log, w.log, w.logs);
  return report.finish(ok, opt.report);
}
