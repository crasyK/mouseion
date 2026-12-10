// Offline capture preload (Mouseion research). Blocks every TCP/UDP/DNS route
// except an in-process loopback recorder on 127.0.0.1:$CAPTURE_PORT (the mock
// transport), and replaces globalThis.fetch with a recorder. On the first
// request whose path contains CAPTURE_EXIT_ON (default /chat/completions) it
// writes the request and exits, so no model reply is ever processed and no
// tool runs.
import fs from 'node:fs';
import net from 'node:net';
import tls from 'node:tls';
import dns from 'node:dns';
import dgram from 'node:dgram';
import http from 'node:http';
const OUT = process.env.CAPTURE_OUT;
const PORT = Number(process.env.CAPTURE_PORT ?? 47811);
const EXIT_ON = process.env.CAPTURE_EXIT_ON ?? '/chat/completions';
const KEEP = Number(process.env.CAPTURE_EXIT_AFTER ?? 1);
let n = 0, hits = 0;
function log(rec) { fs.appendFileSync(OUT, JSON.stringify(rec) + '\n'); }
const blocked = (what) => function (...a) { log({ kind: 'blocked', what, arg: String(a[0] && (a[0].host || a[0].path || a[0])).slice(0, 200), stack: new Error().stack.split('\n').slice(2, 9).join(' | ') }); throw new Error('mouseion capture: network blocked (' + what + ')'); };
const origConnect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...a) {
  let o = a[0];
  if (Array.isArray(o)) o = o[0];
  if (o && typeof o === 'object' && o.path) return origConnect.apply(this, a);
  const port = Number(o && typeof o === 'object' ? o.port : o);
  const host = o && typeof o === 'object' ? (o.host ?? 'localhost') : a[1];
  if (port === PORT && (host === '127.0.0.1' || host === 'localhost' || host === undefined)) return origConnect.apply(this, a);
  log({ kind: 'blocked', what: 'net.connect', arg: `${host}:${port}`, stack: new Error().stack.split('\n').slice(2, 9).join(' | ') });
  throw new Error('mouseion capture: network blocked');
};
tls.connect = blocked('tls.connect');
const origLookup = dns.lookup;
dns.lookup = function (host, ...rest) { if (host === '127.0.0.1' || host === 'localhost') return origLookup.call(this, '127.0.0.1', ...rest); return blocked('dns.lookup').call(this, host, ...rest); };
dns.resolve = blocked('dns.resolve');
if (dns.promises) { dns.promises.lookup = blocked('dns.promises.lookup'); dns.promises.resolve = blocked('dns.promises.resolve'); }
dgram.createSocket = blocked('dgram.createSocket');
const server = http.createServer((req, res) => {
  const chunks = [];
  req.on('data', (c) => chunks.push(c));
  req.on('end', () => {
    const headers = { ...req.headers };
    for (const k of Object.keys(headers)) if (/authorization|api-key/i.test(k)) headers[k] = '<redacted>';
    const raw = Buffer.concat(chunks);
    log({ kind: 'http', i: n++, t: Date.now(), method: req.method, url: req.url, rawHeaders: req.rawHeaders.map((v, i) => (i % 2 === 1 && /authorization|api-key/i.test(req.rawHeaders[i - 1])) ? '<redacted>' : v), headers, body: raw.toString('utf8'), bodyBytes: raw.length });
    if (req.url.includes(EXIT_ON) && (process.env.CAPTURE_EXIT_BODY ? raw.toString('utf8').includes(process.env.CAPTURE_EXIT_BODY) : ++hits >= KEEP)) { process.exit(0); }
    res.writeHead(404, { 'content-type': 'application/json' });
    res.end(JSON.stringify({ error: { message: 'mouseion capture: offline', type: 'offline' } }));
  });
});
server.listen(PORT, '127.0.0.1');
server.unref();
globalThis.fetch = async function (input, init = {}) {
  const url = typeof input === 'string' ? input : (input.url ?? String(input));
  let headers = {};
  const h = init.headers ?? (input && input.headers);
  if (h) { if (typeof h.forEach === 'function') h.forEach((v, k) => { headers[k] = v; }); else if (Array.isArray(h)) for (const [k, v] of h) headers[k] = v; else headers = { ...h }; }
  for (const k of Object.keys(headers)) if (/authorization|api-key/i.test(k)) headers[k] = '<redacted>';
  let body = init.body;
  if (body && typeof body !== 'string') { try { body = Buffer.from(await new Response(body).arrayBuffer()).toString('utf8'); } catch { body = '<non-text body>'; } }
  log({ kind: 'fetch', i: n++, t: Date.now(), method: init.method ?? 'GET', url, headers, body });
  return new Response(JSON.stringify({ error: { message: 'mouseion capture: offline' } }), { status: 404, headers: { 'content-type': 'application/json' } });
};
