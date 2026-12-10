// The copy's live mode: one HTTP post with the harness's retry policy as data, and the run's end. Written in every
// entry and run in almost none (Mouseion never runs a harness against a real endpoint in its checks): what differs
// between the entries is the endpoint, the headers and the policy (`Retry`: which statuses are sent again, how often,
// how long to wait), so those are parameters; the body's bytes stay the entry's wire. The twin of
// lib/py/mouseion_lib/live.py, except that `post` gives the last answer, failed or not, where Python's raises: the
// TypeScript entries read a failed answer's body (an error the harness shows the model).
import type { Log } from "#fausth/log.js";
import { writeLog } from "./cli.js";
import { runEnd } from "./harness.js";

/** The status of a request that got no answer at all (a connection error, a timeout). */
export const NO_ANSWER = 0;
export const SERVER_ERRORS: ReadonlySet<number> = new Set(Array.from({ length: 100 }, (_, i) => 500 + i));
/** What the OpenAI SDKs send again: no answer, 408, 409, 429 and 5xx. */
export const OPENAI_SDK: ReadonlySet<number> = new Set([NO_ANSWER, 408, 409, 429, ...SERVER_ERRORS]);

/** A retry policy: `tries` in all, a failed one sent again when its status is in `statuses`, after `wait(n)`
 * milliseconds (n = 0 after the first failure). */
export class Retry {
  readonly tries: number;
  readonly statuses: ReadonlySet<number>;
  readonly wait: (n: number) => number;
  constructor(opt: { tries?: number; statuses?: Iterable<number>; wait?: (n: number) => number } = {}) {
    this.tries = opt.tries ?? 1;
    this.statuses = new Set(opt.statuses ?? [NO_ANSWER, ...SERVER_ERRORS]);
    this.wait = opt.wait ?? (() => 0);
  }
  /** Whether the n-th failure (from 0) with this status is sent again. */
  again(status: number, n: number): boolean {
    return n + 1 < this.tries && this.statuses.has(status);
  }
}

export interface Answer { status: number; text: string }

/** POST `body` and give the answer (status and text; `NO_ANSWER` with the error's message when none came). A failure
 * the policy sends again is noted in `attempts` (`HTTP <status>, sent again`) and waited for. */
export async function post(url: string, body: string, headers: Record<string, string> | [string, string][], opt: {
  retry?: Retry; timeoutMs?: number; attempts?: string[];
  fetcher?: typeof fetch; sleep?: (ms: number) => Promise<void>;
} = {}): Promise<Answer> {
  const retry = opt.retry ?? new Retry();
  const fetcher = opt.fetcher ?? fetch;
  const sleep = opt.sleep ?? ((ms: number) => new Promise<void>((r) => setTimeout(r, ms)));
  for (let n = 0; ; n++) {
    let a: Answer;
    try {
      const res = await fetcher(url, { method: "POST", headers, body, ...(opt.timeoutMs ? { signal: AbortSignal.timeout(opt.timeoutMs) } : {}) });
      a = { status: res.status, text: await res.text() };
    } catch (e) {
      a = { status: NO_ANSWER, text: e instanceof Error ? e.message : String(e) };
    }
    if ((a.status >= 200 && a.status < 300) || !retry.again(a.status, n)) return a;
    opt.attempts?.push(`${a.status === NO_ANSWER ? "no answer" : `HTTP ${a.status}`}, sent again`);
    await sleep(retry.wait(n));
  }
}

/** The live run's end: its log to `--log`, the end reason printed. */
export function finish(log: Log, path: string | undefined, more: [string, Log][] = []): number {
  writeLog(path, log, more);
  process.stdout.write(`run ended: ${runEnd(log)}\n`);
  return 0;
}
