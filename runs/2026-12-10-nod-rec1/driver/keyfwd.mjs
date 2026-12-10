// The key forwarder for Nod's errands (decision 34; AIDE's keyfwd.py, in Node and streaming).
//
//   MOUSEION_PROXY_KEY=… node keyfwd.mjs [--listen 0.0.0.0:8789] [--upstream 192.0.2.1:8789]
//
// Nod's server, its workspace (every command the model runs) and its browser sit on an internal Docker network with
// no route out and no proxy key: Nod's OPENAI_COMPATIBLE_API_KEY is a placeholder. This forwarder is the one member
// of that network that is also on Docker's default bridge (alias `proxy`); it forwards every request to the recording
// proxy and nowhere else:
// - method, path and body byte for byte; the request headers in their order and spelling (raw), except
//   `authorization` (replaced by `Bearer <proxy key>`) and `host` (set to the upstream's, as a direct connection would
//   send it); nothing is added;
// - the proxy's status, headers and body back, streamed as they arrive (Nod streams: pi's openai-completions).
// It runs no model-written code. Node's standard library only.
import http from 'node:http';

const arg = (name, fallback) => {
  const i = process.argv.indexOf(name);
  return i > 0 ? process.argv[i + 1] : fallback;
};
const [listenHost, listenPort] = arg('--listen', '0.0.0.0:8789').split(':');
const [upHost, upPort] = arg('--upstream', '192.0.2.1:8789').split(':');
const key = process.env.MOUSEION_PROXY_KEY?.trim();
if (!key) throw new Error('MOUSEION_PROXY_KEY is not set');
// Request headers pass in their order, `connection` and `transfer-encoding` included (Node then keeps them as given);
// only these never pass. The answer drops the hop-by-hop ones Node sets itself.
const dropIn = new Set(['keep-alive', 'proxy-connection', 'te', 'trailer', 'upgrade']);
const hop = new Set(['connection', 'keep-alive', 'proxy-connection', 'transfer-encoding', 'te', 'trailer', 'upgrade']);
const agent = new http.Agent({ keepAlive: true });

http
  .createServer((req, res) => {
    const headers = [];
    for (let i = 0; i < req.rawHeaders.length; i += 2) {
      const name = req.rawHeaders[i];
      const lower = name.toLowerCase();
      if (dropIn.has(lower)) continue;
      if (lower === 'authorization') headers.push(name, `Bearer ${key}`);
      else if (lower === 'host') headers.push(name, `${upHost}:${upPort}`);
      else headers.push(name, req.rawHeaders[i + 1]);
    }
    const upstream = http.request(
      { host: upHost, port: Number(upPort), method: req.method, path: req.url, headers, agent, timeout: 31 * 60_000 },
      (answer) => {
        const back = [];
        for (let i = 0; i < answer.rawHeaders.length; i += 2)
          if (!hop.has(answer.rawHeaders[i].toLowerCase())) back.push(answer.rawHeaders[i], answer.rawHeaders[i + 1]);
        res.writeHead(answer.statusCode ?? 502, answer.statusMessage, back);
        answer.pipe(res);
      },
    );
    upstream.on('timeout', () => upstream.destroy(new Error('upstream timeout')));
    upstream.on('error', (error) => {
      process.stderr.write(`${new Date().toISOString()} ${req.method} ${req.url} upstream error ${error.message}\n`);
      if (!res.headersSent) res.writeHead(502, { 'content-type': 'application/json' });
      res.end(JSON.stringify({ error: { message: `keyfwd: ${error.message}` } }));
    });
    res.on('close', () => { if (!res.writableFinished) upstream.destroy(); });
    req.pipe(upstream);
    process.stderr.write(`${new Date().toISOString()} ${req.method} ${req.url}\n`);
  })
  .listen(Number(listenPort), listenHost);
