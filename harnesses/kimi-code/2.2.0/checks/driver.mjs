// Offline driver for Kimi Code 2.2.0's own code (Mouseion static check). Loaded with `node --import` before the
// shipped dist/main.mjs, which then runs as Harbor starts it (`--prompt <task> --output-format stream-json`).
//
// - Every TCP/UDP/TLS/DNS route is blocked (as research/kimi-code-versions/drivers/capture-preload.mjs).
// - globalThis.fetch (which the OpenAI SDK inside Kimi uses) is a scripted model: each POST .../chat/completions gets
//   the next reply of the scenario (KIT-shaped SSE chunks, or an HTTP error), and the exchange is written as a line
//   in the recording proxy's format (proxy/README.md), so the rebuild's `run.ts replay` reads it like a real
//   recording. No request leaves the process.
// - child_process.spawn is wrapped: a shell command (`<shell> -c "cd … && <command>"`) that carries a scenario
//   marker `#K:<key>` gets a fake process that prints the scenario's canned output and exit code; any other `-c`
//   command throws (no model-chosen or scripted command ever runs). Other spawns are logged and refused too.
//
// Env: KDRV_SCENARIO (scenario JSON), KDRV_OUT (recording .jsonl), KDRV_LOG (driver log .jsonl).
import fs from 'node:fs';
import net from 'node:net';
import tls from 'node:tls';
import dns from 'node:dns';
import dgram from 'node:dgram';
import cp from 'node:child_process';
import { syncBuiltinESMExports } from 'node:module';
import { EventEmitter } from 'node:events';
import { PassThrough, Writable } from 'node:stream';

const scenario = JSON.parse(fs.readFileSync(process.env.KDRV_SCENARIO, 'utf8'));
const OUT = process.env.KDRV_OUT;
const LOG = process.env.KDRV_LOG;
const log = (rec) => fs.appendFileSync(LOG, JSON.stringify(rec) + '\n');
const stack = () => new Error().stack.split('\n').slice(2, 8).join(' | ');

// ---- network: blocked ----
const refuse = (what) => function (...a) {
  log({ kind: 'blocked', what, arg: String(a[0] && (a[0].host || a[0].path || a[0])).slice(0, 200), stack: stack() });
  throw new Error(`mouseion driver: network blocked (${what})`);
};
const origConnect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...a) {
  let o = a[0];
  if (Array.isArray(o)) o = o[0];
  if (o && typeof o === 'object' && o.path) return origConnect.apply(this, a); // unix sockets (Node internals)
  log({ kind: 'blocked', what: 'net.connect', arg: JSON.stringify(o).slice(0, 200), stack: stack() });
  throw new Error('mouseion driver: network blocked');
};
tls.connect = refuse('tls.connect');
dns.lookup = refuse('dns.lookup');
dns.resolve = refuse('dns.resolve');
if (dns.promises) { dns.promises.lookup = refuse('dns.promises.lookup'); dns.promises.resolve = refuse('dns.promises.resolve'); }
dgram.createSocket = refuse('dgram.createSocket');

// ---- processes: only scripted fakes ----
const origSpawn = cp.spawn;
let fakePid = 0;
function fakeProcess(spec) {
  const child = new EventEmitter();
  child.stdin = new Writable({ write(_c, _e, cb) { cb(); } });
  child.stdout = new PassThrough();
  child.stderr = new PassThrough();
  child.pid = undefined; // HostProcess.kill() then does nothing (never signals a real process group)
  child.exitCode = null;
  child.kill = () => true;
  child.unref = () => {};
  child.ref = () => {};
  fakePid++;
  process.nextTick(() => {
    child.emit('spawn');
    setTimeout(() => {
      if (spec.stdout) child.stdout.write(spec.stdout);
      if (spec.stderr) child.stderr.write(spec.stderr);
      child.stdout.end();
      child.stderr.end();
      child.exitCode = spec.code ?? 0;
      setImmediate(() => {
        child.emit('exit', child.exitCode, null);
        child.emit('close', child.exitCode, null);
      });
    }, spec.delay ?? 0);
  });
  return child;
}
cp.spawn = function (file, args, options) {
  const argv = Array.isArray(args) ? args : [];
  const cmd = argv[0] === '-c' ? String(argv[1] ?? '') : null;
  const key = cmd && /#K:([A-Za-z0-9_-]+)/.exec(cmd)?.[1];
  if (key && scenario.bash?.[key]) {
    log({ kind: 'fake-spawn', key, cmd });
    return fakeProcess(scenario.bash[key]);
  }
  if (cmd !== null) {
    log({ kind: 'refused-spawn', file: String(file), argv: argv.map(String).slice(0, 4), stack: stack() });
    throw new Error(`mouseion driver: shell command refused (${String(file)})`);
  }
  log({ kind: 'spawn', file: String(file), argv: argv.map(String).slice(0, 6) });
  return origSpawn.call(this, file, args, options);
};
// Kimi's own start-up probes (shell path, git root) are read-only; they run and are logged. A shell `-c` through
// them is refused as above.
for (const name of ['execFile', 'execFileSync', 'spawnSync', 'exec', 'execSync']) {
  const orig = cp[name];
  cp[name] = function (...a) {
    const argv = Array.isArray(a[1]) ? a[1].map(String) : [];
    if (name === 'exec' || name === 'execSync' || argv[0] === '-c') {
      log({ kind: 'refused-' + name, arg: String(a[0]).slice(0, 200), argv: argv.slice(0, 4), stack: stack() });
      throw Object.assign(new Error(`mouseion driver: ${name} refused`), { code: 'ENOENT', status: 1 });
    }
    log({ kind: name, file: String(a[0]), argv: argv.slice(0, 6) });
    return orig.apply(this, a);
  };
}
syncBuiltinESMExports();

// ---- the scripted model ----
let seq = 0;
let next = 0;
const created = 1795700000;
function sseFrom(reply, n) {
  const id = `chatcmpl-mouseion-${n}`;
  const model = reply.model ?? 'kit.glm-5.3-flash';
  const chunk = (choices, extra = {}) => `data: ${JSON.stringify({ id, created, model, object: 'chat.completion.chunk', ...extra, choices })}\n\n`;
  let out = `data: ${JSON.stringify({ id, object: 'chat.completion.chunk', created, model, choices: [{ index: 0, delta: { role: 'assistant', content: '' } }] })}\n\n`;
  const deltas = reply.deltas ?? [];
  if (!reply.deltas) {
    for (const r of reply.reasoning ?? []) deltas.push({ reasoning_content: r });
    for (const c of reply.content ?? []) deltas.push({ content: c });
    (reply.calls ?? []).forEach((call, index) => {
      const parts = Array.isArray(call.args) ? call.args : [call.args];
      parts.forEach((p, i) => {
        deltas.push({ tool_calls: [i === 0
          ? { id: call.id, function: { arguments: p, name: call.name }, type: 'function', index }
          : { function: { arguments: p }, type: 'function', index }] });
      });
    });
  }
  for (const d of deltas) out += chunk([{ index: 0, delta: d }]);
  const finish = reply.finish ?? ((reply.calls ?? []).length > 0 ? 'tool_calls' : 'stop');
  if (finish !== null) {
    out += chunk([{ finish_reason: finish, index: 0, delta: {} }], { system_fingerprint: 'mouseion-driver' });
    out += chunk([{ finish_reason: finish, index: 0, delta: {} }], { system_fingerprint: 'mouseion-driver' });
  }
  const usage = reply.usage ?? { completion_tokens: 50, prompt_tokens: 20000 };
  out += chunk([], { system_fingerprint: 'mouseion-driver', usage: { ...usage, total_tokens: usage.prompt_tokens + usage.completion_tokens } });
  if (reply.done !== false) out += 'data: [DONE]\n\n';
  return out;
}

globalThis.fetch = async function (input, init = {}) {
  const url = typeof input === 'string' ? input : (input.url ?? String(input));
  const method = init.method ?? (typeof input === 'object' && input.method ? input.method : 'GET');
  let headers = {};
  const h = init.headers ?? (typeof input === 'object' ? input.headers : undefined);
  if (h) {
    if (typeof h.forEach === 'function') h.forEach((v, k) => { headers[k] = v; });
    else if (Array.isArray(h)) for (const [k, v] of h) headers[k] = v;
    else headers = { ...h };
  }
  for (const k of Object.keys(headers)) if (/^authorization$|api-key/i.test(k)) delete headers[k];
  let body = init.body;
  if (body && typeof body !== 'string') body = Buffer.from(await new Response(body).arrayBuffer()).toString('utf8');
  const u = new URL(url);
  const m = /^\/r\/[^/]+(\/.*)$/.exec(u.pathname);
  const urlPath = m ? m[1] : u.pathname;
  const toModel = u.hostname === '127.0.0.1' && u.port === '47811';
  const entry = {
    ...(toModel ? {} : { answered_by: 'driver', url }),
    seq: ++seq, ts: Date.now() / 1000, method, path: urlPath.replace(/^\/v1/, ''), url_path: urlPath,
    req_headers: headers, req_text: body ?? '',
  };
  let status = 404;
  let text = JSON.stringify({ error: { message: 'mouseion driver: no such route', type: 'offline' } });
  let ctype = 'application/json';
  if (toModel && method === 'POST' && urlPath === '/v1/chat/completions') {
    const reply = scenario.replies[next];
    const n = next++;
    if (!reply) {
      status = 400;
      text = JSON.stringify({ error: { message: 'mouseion driver: the scenario has no more replies', type: 'invalid_request_error' } });
    } else if (reply.status && reply.status !== 200) {
      status = reply.status;
      text = JSON.stringify(reply.error ?? { error: { message: `scripted HTTP ${reply.status}`, type: 'server_error' } });
    } else {
      status = 200;
      text = sseFrom(reply, n);
      ctype = 'text/event-stream; charset=utf-8';
    }
  }
  fs.appendFileSync(OUT, JSON.stringify({ ...entry, status, resp_headers: { 'content-type': ctype }, ttfb_s: 0.001, latency_s: 0.002, resp_text: text }) + '\n');
  return new Response(text, { status, headers: { 'content-type': ctype } });
};
log({ kind: 'driver', scenario: process.env.KDRV_SCENARIO });
