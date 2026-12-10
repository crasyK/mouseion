// Offline scripted model for Qwen Code 0.25.2's own request path (Mouseion static check).
//
//   node --import ./model-preload.mjs <package>/cli.js <Harbor's argv>      (checks/drive.sh does this)
//
// Blocks every TCP/UDP/DNS route except an in-process loopback server on 127.0.0.1:$MOUSEION_PORT, and replaces
// globalThis.fetch with a stub that answers 404 (models.dev, telemetry): nothing leaves the machine. The loopback
// server plays the model: it answers each POST …/chat/completions from the scenario's script (KIT's SSE framing:
// `data: {chunk}\n\n\n`, usage in a last chunk without choices, `data: [DONE]`) and writes every request it sees in
// the recorder's format (proxy/README.md) to $MOUSEION_OUT. Which script answers is chosen by the request: the
// memory-extraction agent (its system prompt), a compaction summary (its last user text), else the main loop.
// Tools run for real inside the scenario's scratch directories with the script's arguments, never a model's.
import fs from 'node:fs';
import net from 'node:net';
import tls from 'node:tls';
import dns from 'node:dns';
import dgram from 'node:dgram';
import http from 'node:http';

const OUT = process.env.MOUSEION_OUT;
const SIDE = process.env.MOUSEION_SIDE ?? `${OUT}.side.jsonl`;
const PORT = Number(process.env.MOUSEION_PORT ?? 47811);
const scenario = JSON.parse(fs.readFileSync(process.env.MOUSEION_SCENARIO, 'utf8'));
const queues = { main: [...(scenario.replies ?? [])], extract: [...(scenario.extraction ?? [])], compact: [...(scenario.compaction ?? [])] };
const EXTRACT_START = 'You are now acting as the managed memory extraction subagent';
const COMPACT_MARK = 'produce the <state_snapshot> XML.';
let seq = 0;
const t0 = Date.now();
const side = (rec) => fs.appendFileSync(SIDE, JSON.stringify(rec) + '\n');

const stack = () => new Error().stack.split('\n').slice(2, 7).join(' | ');
const blocked = (what) => function (...a) {
  side({ kind: 'blocked', what, arg: String(a[0] && (a[0].host || a[0].path || a[0])).slice(0, 200), stack: stack() });
  throw new Error('mouseion: network blocked (' + what + ')');
};
const origConnect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...a) {
  let o = a[0];
  if (Array.isArray(o)) o = o[0];
  if (o && typeof o === 'object' && o.path) return origConnect.apply(this, a);
  const port = Number(o && typeof o === 'object' ? o.port : o);
  const host = o && typeof o === 'object' ? (o.host ?? 'localhost') : a[1];
  if (port === PORT && (host === '127.0.0.1' || host === 'localhost' || host === undefined)) return origConnect.apply(this, a);
  side({ kind: 'blocked', what: 'net.connect', arg: `${host}:${port}`, stack: stack() });
  throw new Error('mouseion: network blocked');
};
tls.connect = blocked('tls.connect');
const origLookup = dns.lookup;
dns.lookup = function (host, ...rest) {
  if (host === '127.0.0.1' || host === 'localhost') return origLookup.call(this, '127.0.0.1', ...rest);
  return blocked('dns.lookup').call(this, host, ...rest);
};
dns.resolve = blocked('dns.resolve');
if (dns.promises) { dns.promises.lookup = blocked('dns.promises.lookup'); dns.promises.resolve = blocked('dns.promises.resolve'); }
dgram.createSocket = blocked('dgram.createSocket');

function kind(body) {
  const sys = body?.messages?.[0]?.content;
  if (typeof sys === 'string' && sys.startsWith(EXTRACT_START)) return 'extract';
  const last = body?.messages?.at(-1);
  const parts = Array.isArray(last?.content) ? last.content.map((p) => p.text ?? '').join('') : String(last?.content ?? '');
  if (last?.role === 'user' && parts.includes(COMPACT_MARK)) return 'compact';
  return 'main';
}

function split(s, n) {
  if (!s) return [];
  const size = Math.max(1, Math.ceil(s.length / n));
  const out = [];
  for (let i = 0; i < s.length; i += size) out.push(s.slice(i, i + size));
  return out;
}

/** `__APP__` and `__HOME__` in a script's call arguments become the scenario's scratch cwd and HOME (JSON-escaped). */
const subst = (s) => s.replaceAll('__APP__', JSON.stringify(process.cwd()).slice(1, -1)).replaceAll('__HOME__', JSON.stringify(process.env.HOME).slice(1, -1));

/** A scripted reply as KIT's vLLM/LiteLLM streams it. */
function sse(reply, model, n) {
  if (reply.calls) reply = { ...reply, calls: reply.calls.map((c) => ({ ...c, args: subst(c.args) })) };
  if (reply.sse) return reply.sse.map((d) => `data: ${d}\n\n\n`).join('');
  const id = `chatcmpl-synthetic-${String(n).padStart(4, '0')}`;
  const created = 1795700000 + n;
  const chunk = (delta, extra = {}) => `data: ${JSON.stringify({ id, object: 'chat.completion.chunk', created, model, choices: [{ index: 0, delta, ...extra }] })}\n\n\n`;
  let out = chunk({ role: 'assistant', content: '' });
  for (const p of split(reply.reasoning ?? '', 3)) out += chunk({ reasoning_content: p });
  for (const p of split(reply.text ?? '', 3)) out += chunk({ content: p });
  (reply.calls ?? []).forEach((c, index) => {
    const pieces = split(c.args, c.pieces ?? 3);
    out += chunk({ tool_calls: [{ index, id: c.id, type: 'function', function: { name: c.name, arguments: pieces[0] ?? '' } }] });
    for (const p of pieces.slice(1)) out += chunk({ tool_calls: [{ index, function: { arguments: p } }] });
  });
  const finish = reply.finish ?? ((reply.calls ?? []).length ? 'tool_calls' : 'stop');
  out += `data: ${JSON.stringify({ id, created, model, object: 'chat.completion.chunk', choices: [{ finish_reason: finish, index: 0, delta: {} }] })}\n\n\n`;
  const usage = reply.usage ?? { completion_tokens: 50, prompt_tokens: 1000 + 10 * n, total_tokens: 1050 + 10 * n };
  out += `data: ${JSON.stringify({ id, created, model, object: 'chat.completion.chunk', choices: [], usage })}\n\n\n`;
  out += 'data: [DONE]\n\n';
  return out;
}

const server = http.createServer((req, res) => {
  const chunks = [];
  req.on('data', (c) => chunks.push(c));
  req.on('end', () => {
    const text = Buffer.concat(chunks).toString('utf8');
    const headers = {};
    for (let i = 0; i < req.rawHeaders.length; i += 2) {
      if (!/^authorization$/i.test(req.rawHeaders[i])) headers[req.rawHeaders[i]] = req.rawHeaders[i + 1];
    }
    const m = /^\/r\/[^/]+(\/.*)$/.exec(req.url);
    const urlPath = m ? m[1] : req.url;
    const n = ++seq;
    let status = 200;
    let resp;
    let respHeaders = { 'content-type': 'text/event-stream; charset=utf-8' };
    let delay = 0;
    if (req.method === 'POST' && urlPath === '/v1/chat/completions') {
      let body;
      try { body = JSON.parse(text); } catch { body = null; }
      const q = queues[kind(body)];
      const reply = q.shift();
      if (!reply) {
        status = 500;
        resp = JSON.stringify({ error: { message: `mouseion: the script has no more ${kind(body)} replies` } });
        respHeaders = { 'content-type': 'application/json' };
      } else if (reply.status) {
        status = reply.status;
        resp = reply.errorBody ?? JSON.stringify({ error: { message: 'scripted error' } });
        respHeaders = { 'content-type': 'application/json' };
      } else resp = sse(reply, body?.model ?? 'model', n);
      delay = reply?.delayMs ?? 0;
    } else {
      status = 404;
      resp = JSON.stringify({ error: { message: 'mouseion: not a model route' } });
      respHeaders = { 'content-type': 'application/json' };
    }
    const entry = {
      seq: n, ts: (t0 + n) / 1000, method: req.method, path: urlPath.replace(/^\/v1/, ''), url_path: urlPath,
      req_headers: headers, req_text: text, status, resp_headers: respHeaders, resp_text: resp,
    };
    fs.appendFileSync(OUT, JSON.stringify(entry) + '\n');
    setTimeout(() => {
      res.writeHead(status, respHeaders);
      res.end(resp);
    }, delay);
  });
});
server.listen(PORT, '127.0.0.1');
server.unref();

globalThis.fetch = async function (input, init = {}) {
  const url = typeof input === 'string' ? input : (input.url ?? String(input));
  side({ kind: 'fetch', method: init.method ?? 'GET', url });
  return new Response(JSON.stringify({ error: { message: 'mouseion: offline' } }), { status: 404, headers: { 'content-type': 'application/json' } });
};
