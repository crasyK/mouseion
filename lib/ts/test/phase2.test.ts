// Unit tests of lib/ts phase 2 (cli, live, host, replay's Calls, recordedResult, runRecorded, finish), mirroring
// lib/py/tests/test_lib.py's phase-2 tests.
import assert from "node:assert/strict";
import { mkdtempSync, readFileSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { test } from "node:test";
import { HostEnd } from "#fausth/engine.js";
import { Log } from "#fausth/log.js";
import { toolResult } from "../src/chat.js";
import { modelId, task, writeLog } from "../src/cli.js";
import { Tally } from "../src/compare.js";
import { baseHost } from "../src/host.js";
import { NO_ANSWER, OPENAI_SDK, post, Retry } from "../src/live.js";
import { ANY, Calls, finish, recordedResult, runRecorded, sameArguments } from "../src/replay.js";
import { Report } from "../src/verdict.js";

const silently = <T>(f: () => T): T => {
  const write = process.stdout.write;
  process.stdout.write = (() => true) as never;
  try { return f(); } finally { process.stdout.write = write; }
};

test("cli: task, model id, logs", () => {
  const d = mkdtempSync(join(tmpdir(), "lib-ts-"));
  writeFileSync(join(d, "t.txt"), "from a file");
  assert.equal(task(`@${join(d, "t.txt")}`), "from a file");
  assert.equal(task("plain"), "plain");
  assert.equal(modelId("openai/kit.glm"), "kit.glm");
  assert.equal(modelId("kit.glm"), "kit.glm");
  const log = new Log();
  log.entries.push({ type: "run_end", reason: "stop" } as never);
  writeLog(join(d, "log.jsonl"), log, [[".side-1.jsonl", log]]);
  assert.match(readFileSync(join(d, "log.jsonl"), "utf8"), /run_end/);
  assert.match(readFileSync(join(d, "log.jsonl.side-1.jsonl"), "utf8"), /run_end/);
  writeLog(undefined, log); // nothing to write to
});

test("live: the retry policy as data", async () => {
  const r = new Retry({ tries: 3, statuses: OPENAI_SDK, wait: (n) => 10 * 2 ** n });
  assert.ok(r.again(429, 0) && r.again(NO_ANSWER, 1) && r.again(503, 0));
  assert.ok(!r.again(429, 2) && !r.again(400, 0));
  const statuses = [500, 429, 200];
  const waits: number[] = [];
  const attempts: string[] = [];
  const fetcher = (async () => { const s = statuses.shift()!; return new Response(`s${s}`, { status: s }); }) as typeof fetch;
  const a = await post("http://x", "{}", {}, { retry: r, fetcher, attempts, sleep: async (ms) => { waits.push(ms); } });
  assert.deepEqual(a, { status: 200, text: "s200" });
  assert.deepEqual(waits, [10, 20]);
  assert.deepEqual(attempts, ["HTTP 500, sent again", "HTTP 429, sent again"]);
  const down = (async () => { throw new Error("refused"); }) as typeof fetch;
  assert.deepEqual(await post("http://x", "{}", {}, { fetcher: down }), { status: NO_ANSWER, text: "refused" });
  const bad = (async () => new Response("no", { status: 400 })) as typeof fetch;
  assert.equal((await post("http://x", "{}", {}, { retry: r, fetcher: bad })).status, 400);
});

test("host: one task, no interrupts, fixed values", async () => {
  const h = baseHost("do it", { CWD: "/w" });
  assert.equal(await h.user(), "do it");
  assert.equal(await h.user(), null);
  assert.deepEqual(h.interrupts(), []);
  assert.deepEqual(h.hostValues?.(), { CWD: "/w" });
  assert.equal(baseHost(null).hostValues, undefined);
});

test("replay: the calls of a reply", () => {
  assert.ok(sameArguments('{"b":1,"a":2}', { a: 2, b: 1 }));
  assert.ok(!sameArguments("not json", {}));
  assert.ok(sameArguments("", {}, { empty: {} }));
  assert.ok(sameArguments("nope", {}, { empty: {} }));
  const calls = new Calls();
  calls.reply([{ name: "read", arguments: '{"p":"a"}' }, { name: "read", arguments: '{"p":"b"}' }, { name: "bash", arguments: "{}" }]);
  assert.equal(calls.take("read", { p: "b" })?.arguments, '{"p":"b"}');
  assert.equal(calls.length, 2);
  assert.equal(calls.take("read", { p: "z" }), undefined);
  assert.equal(calls.find("bash")?.name, "bash");
  assert.equal(calls.advance("read")?.arguments, '{"p":"a"}');
  assert.equal(calls.advance("read"), undefined);
  assert.equal(calls.advance("bash", ANY)?.name, "bash");
  const custom = new Calls<{ tool: string; args: object }>({ name: (c) => c.tool, same: (c, a) => JSON.stringify(c.args) === JSON.stringify(a) });
  custom.reply([{ tool: "t", args: { x: 1 } }]);
  assert.deepEqual(custom.take("t", { x: 1 }), { tool: "t", args: { x: 1 } });
});

test("replay: a result from a later request", () => {
  const bodies = [{ messages: [] }, undefined, { messages: [{ role: "tool", tool_call_id: "c1", content: "out" }] }];
  assert.equal(recordedResult(bodies, (b) => toolResult(b, "c1")), "out");
  assert.equal(recordedResult(bodies, (b) => toolResult(b, "c2")), undefined);
});

test("replay: how the run ended, and the verdicts", async () => {
  const ended = (reason: string, text = "") => async () => {
    const log = new Log();
    if (text) log.entries.push({ type: "hook", decision: "end", text } as never);
    log.entries.push({ type: "run_end", reason } as never);
    return log;
  };
  let t = new Tally("X");
  assert.equal((await runRecorded(ended("host_end"), t, () => "no more")).reason, "host_end");
  assert.deepEqual(t.lines, ["the copy ends where the recording does (host_end): no more"]);
  assert.equal(t.problems, 0);
  t = new Tally("X");
  await runRecorded(ended("harness_end", "done"), t, () => "");
  assert.equal(t.problems, 1);
  t = new Tally("X");
  await runRecorded(ended("harness_end", "done"), t, () => "", { harnessEnd: (l) => `ended by a hook: ${l.entries.at(0)?.text}` });
  assert.deepEqual(t.lines, ["ended by a hook: done"]);
  t = new Tally("X");
  await runRecorded(async () => { throw new HostEnd("boom"); }, t, () => "");
  assert.deepEqual(t.lines, ["run stopped: boom"]);

  t = new Tally("X");
  t.compare("r1", { a: 1 }, '{"a":1}', { a: 1 }, '{"a":1}');
  const rep = new Report("head");
  assert.equal(silently(() => finish(rep, t, true, {}, { unsent: 0 })), 0);
  assert.deepEqual(rep.lines.slice(-2), ["TOKEN-IDENTICAL (1 of 1 requests also byte-identical)", "WIRE-IDENTICAL (every recorded request is one the copy sent)"]);
  const rep2 = new Report();
  assert.equal(silently(() => finish(rep2, t, false, {}, { unsent: 2 })), 1);
  assert.equal(rep2.lines.at(-1), "WIRE: 2 recorded request(s) the copy doesn't send");
  const rep3 = new Report();
  const line = { seq: 1, method: "POST", url_path: "/v1/chat/completions", req_text: '{"a":1}' };
  assert.equal(silently(() => finish(rep3, t, true, {}, { sequence: { expected: [["POST", "/v1/chat/completions", '{"a":1}']], lines: [line], theirs: "X" } })), 0);
  assert.equal(rep3.lines.at(-1), "WIRE-IDENTICAL (1 requests)");
});
