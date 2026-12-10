// The part of a Fausth host every runner wrote the same way: one task, no interrupts, fixed host values. An entry's
// replay and live hosts spread it and add `model` and `call`. The twin of lib/py/mouseion_lib/host.py.

export interface BaseHost {
  user(): Promise<string | null>;
  interrupts(): never[];
  hostValues?(): Record<string, unknown>;
}

/** `user`: the task once, then nothing (null: a host for a launched run, which has no user); `hostValues`: `values`
 * (a function: asked each time), none when not given. */
export function baseHost(task: string | null, values?: Record<string, unknown> | (() => Record<string, unknown>)): BaseHost {
  let next: string | null = task;
  return {
    async user() {
      const t = next;
      next = null;
      return t;
    },
    interrupts: () => [],
    ...(values === undefined ? {} : { hostValues: typeof values === "function" ? values : () => ({ ...values }) }),
  };
}
