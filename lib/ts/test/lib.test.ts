// Unit tests of lib/ts (run: node --import tsx --test lib/ts/test/*.test.ts), mirroring lib/py/tests/test_lib.py.
import assert from "node:assert/strict";
import { test } from "node:test";
import { HostEnd } from "#fausth/engine.js";
import { parsePlain, parseStream, toolResult, tools } from "../src/chat.js";
import { diff, Tally } from "../src/compare.js";
import { mkdtempSync, writeFileSync } from "node:fs";
import { tmpdir } from "node:os";
import { join } from "node:path";
import { flags, loadHarness, promptTemplate, templateValues, whenWithBound } from "../src/harness.js";
import { shared } from "../src/o200k.js";
import { answered, requests, sequence, summary, urlPath, type Line } from "../src/recording.js";
import { Stream } from "../src/replay.js";
import { events, objects } from "../src/sse.js";
import { token, wireCoverage, wireSequence } from "../src/verdict.js";

const chunk = (delta?: object, finish?: string, usage?: object) =>
  `data: ${JSON.stringify({ id: "c1", model: "m", choices: delta === undefined ? [] : [{ index: 0, delta, ...(finish ? { finish_reason: finish } : {}) }], ...(usage ? { usage } : {}) })}\n\n`;

test("recording: paths and selection", () => {
  const lines: Line[] = [
    { seq: 1, method: "POST", path: "/chat/completions", req_text: "{\"a\":1}", status: 200 },
    { seq: 2, method: "GET", url_path: "/v1/models", status: 200 },
    { seq: 3, method: "POST", path: "/x", answered_by: "proxy", req_text: "{}", status: 500 },
  ];
  assert.deepEqual(lines.map(urlPath), ["/v1/chat/completions", "/v1/models", "/x"]);
  const chats = requests(lines, { suffix: "/chat/completions" });
  assert.deepEqual(chats.map((e) => [e.seq, e.body]), [[1, { a: 1 }]]);
  assert.equal(answered(lines[0]!), true);
  assert.equal(answered(lines[2]!), false);
  assert.deepEqual(sequence(lines)[1], ["GET", "/v1/models", ""]);
});

test("recording: summary", () => {
  assert.equal(summary({ seq: 7, method: "GET", path: "/models", status: 404 }), "seq 7 GET /v1/models (HTTP 404)");
  assert.equal(summary({ seq: 8, method: "POST", url_path: "/x" }), "seq 8 POST /x (HTTP )");
});
test("compare: diff and tally", () => {
  assert.deepEqual(diff({ a: 1, b: [1, 2] }, { a: 2, b: [1], c: null }, "X"),
    ["$.a: 1 (copy) vs 2 (X)", "$.b: length 2 (copy) vs 1 (X)", "$.c: only in X's"]);
  assert.equal(diff([...Array(30).keys()], [...Array(30).keys()].map((x) => x + 1), "X").length, 20);
  const t = new Tally("X");
  assert.equal(t.compare("r 1", { a: 1, b: 2 }, "{\"a\":1,\"b\":2}", { b: 2, a: 1 }, "{\"a\":1,\"b\":2}"), true);
  assert.equal(t.compare("r 2", { a: 1 }, "{\"a\":1}", { a: 1 }, "{\"a\": 1}"), true);
  assert.equal(t.compare("r 3", { a: 1 }, "", { a: 2 }, ""), false);
  assert.deepEqual([t.compared, t.sameBytes, t.problems], [3, 1, 1]);
  assert.equal(t.lines[0], "r 1: identical, same bytes");
  assert.ok(t.lines[1]!.startsWith("r 2: identical JSON (bytes differ at offset 5:"));
  assert.deepEqual(t.lines.slice(2), ["r 3: 1 differences", "  $.a: 1 (copy) vs 2 (X)"]);
});

test("compare: notes, extra differences, strict bytes", () => {
  const t = new Tally("X");
  assert.equal(t.compare("r 1", { a: 1 }, "{\"a\":1}", { a: 1 }, "{\"a\":1}", { note: " [HTTP 500]" }), true);
  assert.equal(t.compare("r 2", { a: 1 }, "{\"a\":1}", { a: 1 }, "{\"a\":1}", { extra: ["headers: x"] }), false);
  assert.equal(t.compare("r 3", { a: 1 }, "{\"a\":1}", { a: 1 }, "{\"a\": 1}", { strict: true }), false);
  assert.deepEqual([t.compared, t.sameBytes, t.problems], [3, 1, 2]);
  assert.deepEqual(t.lines.slice(0, 3), ["r 1: identical, same bytes [HTTP 500]", "r 2: 1 differences", "  headers: x"]);
  assert.ok(t.lines[3]!.startsWith("r 3: identical JSON (bytes differ at offset 5:"));
});

test("harness: includes, templates", () => {
  const d = mkdtempSync(join(tmpdir(), "mlib-"));
  writeFileSync(join(d, "side.yaml"), "spec: harness/0.7.7\nname: side\nprompt: side\n");
  writeFileSync(join(d, "h.yaml"), "spec: harness/0.7.7\nname: h\nprompt: \"cwd ${CWD}\"\nhandlers:\n  t: {description: d}\nhooks:\n  - id: t\n    on: stop\n    run: t\n    with: {agent: {$include: side.yaml}}\n");
  const h = loadHarness(join(d, "h.yaml"), { CWD: "/w" });
  assert.equal(h.prompt, "cwd /w");
  assert.deepEqual((h.hooks![0]!.with as { agent: unknown }).agent, { spec: "harness/0.7.7", name: "side", prompt: "side" });
  assert.equal(promptTemplate(join(d, "h.yaml")), "cwd ${CWD}");
  assert.deepEqual(templateValues("a /x b\nc\nd /x", "a ${CWD} b\n${LIST}\nd ${CWD}", { multiline: ["LIST"], lazy: true }), { CWD: "/x", LIST: "c" });
  assert.equal(templateValues("a\nb", "${X}"), null);
  assert.throws(() => templateValues("1 2", "${X} ${X}"), /differs/);
});

test("verdict lines", () => {
  assert.equal(token(0, true, 3, 4), "TOKEN-IDENTICAL (3 of 4 requests also byte-identical)");
  assert.equal(token(0, false, 3, 4, { what: "chat requests", extra: "2 compactions" }),
    "TOKEN-IDENTICAL AS FAR AS RECORDED (3 of 4 chat requests also byte-identical; 2 compactions)");
  assert.equal(token(2, true, 3, 4), "NOT TOKEN-IDENTICAL: 2 problem(s)");
  const a: [string, string, string][] = [["POST", "/v1/x", "1"], ["POST", "/v1/x", "2"]];
  assert.deepEqual(wireSequence(a, a, true, "X"), { ok: true, lines: ["WIRE-IDENTICAL (2 requests)"] });
  const w = wireSequence(a.slice(0, 1), a, false, "X");
  assert.equal(w.ok, false);
  assert.equal(w.lines[0], "NOT WIRE-IDENTICAL: first difference at request 2 of 2 recorded, 1 from the copy");
  assert.equal(wireCoverage(0, 1, true, "h"), "WIRE: 1 recorded request(s) the copy doesn't send");
  assert.equal(wireCoverage(0, 0, false, "h"), "WIRE-IDENTICAL AS FAR AS RECORDED (h)");
});

test("sse and chat", () => {
  const text = "event: a\r\ndata: {\"x\":1}\r\n\r\n: comment\n\ndata: [DONE]\n\ndata: {\"y\"\ndata: :2}";
  assert.deepEqual(events(text), [{ name: "a", data: "{\"x\":1}" }, { name: "", data: "[DONE]" }, { name: "", data: "{\"y\"\n:2}" }]);
  assert.deepEqual(objects(text), { objects: [{ x: 1 }, { y: 2 }], done: true });
  assert.equal(events("data: {\"s\":\"a b\"}\n\n")[0]!.data, "{\"s\":\"a b\"}");
  const body = chunk({ role: "assistant", content: "" }) + chunk({ reasoning: "th" }) + chunk({ reasoning_content: "x", reasoning: "y" })
    + chunk({ content: "Hi" }) + chunk({ tool_calls: [{ index: 1, id: "b", function: { name: "g", arguments: "" } }] })
    + chunk({ tool_calls: [{ index: 0, id: "a", function: { name: "f", arguments: "{\"k\"" } }] })
    + chunk({ tool_calls: [{ index: 0, function: { arguments: ":1}" } }] }) + chunk({}, "tool_calls")
    + chunk(undefined, undefined, { prompt_tokens: 5 }) + "data: [DONE]\n\n";
  const r = parseStream(body);
  assert.deepEqual([r.text, r.reasoning, r.reasoningField, r.finish, r.usage, r.done, r.model],
    ["Hi", "thx", "reasoning", "tool_calls", { prompt_tokens: 5 }, true, "m"]);
  assert.deepEqual(r.calls.map((c) => [c.id, c.name, c.arguments]), [["a", "f", "{\"k\":1}"], ["b", "g", ""]]);
  assert.equal(parseStream(chunk({ reasoning: "a" }), { reasoningFields: ["reasoning_content"] }).reasoning, "");
  const p = parsePlain("{\"choices\":[{\"message\":{\"content\":\"x\"},\"finish_reason\":\"stop\"}],\"usage\":{\"a\":1}}");
  assert.deepEqual([p.message, p.finish, p.usage], [{ content: "x" }, "stop", { a: 1 }]);
  const req = { messages: [{ role: "tool", tool_call_id: "a", content: "out" }] };
  assert.equal(toolResult(req, "a"), "out");
  assert.equal(toolResult(req, "b"), undefined);
  assert.deepEqual(tools([{ name: "n", description: "d", input: {} }], { strict: false }),
    [{ type: "function", function: { name: "n", description: "d", parameters: {}, strict: false } }]);
});

test("replay stream re-sends", () => {
  const lines = requests([
    { seq: 1, method: "POST", url_path: "/v1/x", status: 500, error: "x", req_text: "{\"a\":1}" },
    { seq: 2, method: "POST", url_path: "/v1/x", status: 200, req_text: "{\"a\":1}", resp_text: "R" },
    { seq: 3, method: "POST", url_path: "/v1/x", status: 200, req_text: "{\"a\":2}" },
  ]);
  const t = new Tally("X");
  const s = new Stream(lines, t);
  const { line, attempts } = s.send({ a: 1 }, "{\"a\":1}");
  assert.deepEqual([line.seq, attempts, s.resent], [2, ["seq 1: no answer (status 500, x)"], 1]);
  assert.deepEqual(s.nextBody(), { a: 2 });
  assert.equal(s.left(), 1);
  s.send({ a: 2 }, "{\"a\":2}");
  assert.throws(() => s.send({ a: 3 }, "{\"a\":3}"), HostEnd);
  assert.equal(s.expected.length, 3);
  assert.deepEqual([t.compared, t.sameBytes, t.problems], [3, 3, 0]);
});

test("flags", () => {
  assert.deepEqual(flags(["replay", "f", "--report", "r", "--x", "--y", "1"]), { pos: ["replay", "f"], opt: { report: "r", x: "", y: "1" } });
});

test("o200k counts", (t) => {
  const tok = shared();
  if (!tok) return t.skip("no lib/data/o200k_base.tiktoken");
  for (const [text, n] of [
    ["hello world", 2],
    ["Héllo wörld ſtuff I'LL we'Re  \n\n\t x  ", 18],
    ["12345678 3.14159 0x1F", 13],
    ["  \r\n\r\n  foo/bar\n//", 6],
    ["<|endoftext|> literal", 8],
    ["\u001c\u001d spaces nbsp　ideo", 7],
    ["日本語のテキスト、中文测试 😀👍🏽   abc", 15],
  ] as [string, number][]) assert.equal(tok.count(text), n, text);
  const g = shared("gpt-tokenizer")!;
  assert.equal(g.count("H\u00e9llo w\u00f6rld \u017ftuff I'LL we'Re  \n\n\t x  "), 19);
  assert.throws(() => g.count("<|endoftext|> literal"), /endoftext/);
  // gpt-tokenizer 3.4.0 (MiniMax Code), checked against its own code
  const g3 = shared("gpt-tokenizer-3")!;
  for (const [text, n] of [["H\u00e9llo w\u00f6rld \u017ftuff I'LL we'Re  \n\n\t x  ", 18], ["\ufeffusing x", 4], ["<|endoftext|> literal", 2],
    ["a<|endoftext|>b", 9], ["<|endoftext|><|im_end|>abc", 9]] as [string, number][]) assert.equal(g3.count(text), n, text);
});

test("harness: a hook's when set at load", () => {
  const d = mkdtempSync(join(tmpdir(), "mlib-"));
  writeFileSync(join(d, "h.yaml"), "spec: harness/0.7.7\nname: h\nprompt: p\nhandlers:\n  x: {description: d}\nhooks:\n  - {id: c, on: pre_request, run: x, when: {count: tokens, min: {window: 0.9}}}\n");
  const h = loadHarness(join(d, "h.yaml"), {}, { c: { count: "tokens", min: 20000 } });
  assert.deepEqual(h.hooks![0]!.when, { count: "tokens", min: 20000 });
  assert.throws(() => loadHarness(join(d, "h.yaml"), {}, { z: { count: "steps", min: 1 } }), /no hook z/);
  assert.throws(() => loadHarness(join(d, "h.yaml"), {}, { c: { count: "tokens" } }), /invalid harness/);
  // a configured threshold added to the file's bound (Fausth 0.7.5: a list, the smallest holds)
  const bounded = whenWithBound(join(d, "h.yaml"), "c", 20000);
  assert.deepEqual(bounded, { count: "tokens", min: [20000, { window: 0.9 }] });
  assert.deepEqual(loadHarness(join(d, "h.yaml"), {}, { c: bounded }).hooks![0]!.when, bounded);
  assert.deepEqual(whenWithBound(join(d, "h.yaml"), "c", { window: 0.5 }), { count: "tokens", min: [{ window: 0.5 }, { window: 0.9 }] });
  assert.throws(() => whenWithBound(join(d, "h.yaml"), "z", 1), /no hook z/);
});
