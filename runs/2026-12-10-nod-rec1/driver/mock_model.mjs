// The mock model for the static drive (no model, no endpoint): it stands where the forwarder (alias `proxy`) stands
// in a real run and writes what it receives in the recording proxy's format (proxy/README.md), one file per trial.
//
//   node mock_model.mjs --listen 0.0.0.0:8789 --out <dir> --models <models.json> [--script <script.json>]
//
// GET  /r/<id>/v1/models            the catalog file (OpenRouter's entry for the model, saved by the static check)
// POST /r/<id>/v1/chat/completions  streamed answers: the script's next answer for the request's kind (by the first
//                                   matching `match` substring of the body), else a fixed text
// anything else under /r/<id>/      404 answered by the "proxy", as the recording proxy does for probes outside /v1
import http from 'node:http';
import { appendFileSync, mkdirSync, readFileSync } from 'node:fs';
import { join } from 'node:path';

const arg = (name, fallback) => {
  const i = process.argv.indexOf(name);
  return i > 0 ? process.argv[i + 1] : fallback;
};
const [host, port] = arg('--listen', '0.0.0.0:8789').split(':');
const out = arg('--out', '.');
mkdirSync(out, { recursive: true });
const catalog = readFileSync(arg('--models'), 'utf8');
const script = arg('--script') ? JSON.parse(readFileSync(arg('--script'), 'utf8')) : [];
const used = new Map();
let seq = 0;

function sse(chunks) {
  return chunks.map((c) => `data: ${JSON.stringify(c)}\n\n`).join('') + 'data: [DONE]\n\n';
}
function answer(body) {
  const id = `gen-mock-${seq}`;
  const base = { id, object: 'chat.completion.chunk', created: 1765400000, model: 'z-ai/glm-5.3-flash' };
  const step = script.find((s) => body.includes(s.match) && (used.get(s) ?? 0) < (s.times ?? 1));
  if (step) used.set(step, (used.get(step) ?? 0) + 1);
  const reply = step?.reply ?? { content: 'Done.' };
  const chunks = [];
  if (reply.reasoning) chunks.push({ ...base, choices: [{ index: 0, delta: { role: 'assistant', content: '', reasoning: reply.reasoning }, finish_reason: null }] });
  if (reply.content) chunks.push({ ...base, choices: [{ index: 0, delta: { role: 'assistant', content: reply.content }, finish_reason: null }] });
  for (const [i, call] of (reply.tool_calls ?? []).entries())
    chunks.push({ ...base, choices: [{ index: 0, delta: { tool_calls: [{ index: i, id: call.id, type: 'function', function: { name: call.name, arguments: JSON.stringify(call.arguments) } }] }, finish_reason: null }] });
  chunks.push({ ...base, choices: [{ index: 0, delta: {}, finish_reason: reply.tool_calls ? 'tool_calls' : 'stop' }] });
  chunks.push({ ...base, choices: [], usage: { prompt_tokens: Math.ceil(body.length / 4), completion_tokens: 10, total_tokens: Math.ceil(body.length / 4) + 10 } });
  return sse(chunks);
}

http
  .createServer((req, res) => {
    const parts = [];
    req.on('data', (c) => parts.push(c));
    req.on('end', () => {
      const req_text = Buffer.concat(parts).toString('utf8');
      const m = /^\/r\/([A-Za-z0-9][A-Za-z0-9._-]*)(\/.*)$/.exec(req.url ?? '');
      const trial = m?.[1] ?? '_root';
      const url_path = m?.[2] ?? req.url;
      const headers = {};
      for (let i = 0; i < req.rawHeaders.length; i += 2)
        if (req.rawHeaders[i].toLowerCase() !== 'authorization') headers[req.rawHeaders[i]] = req.rawHeaders[i + 1];
      let status = 404;
      let type = 'application/json';
      let resp_text = '{"error":{"message":"not found"}}';
      let answered_by = 'proxy';
      if (m && url_path.startsWith('/v1/')) {
        answered_by = undefined;
        if (req.method === 'GET' && url_path === '/v1/models') [status, resp_text] = [200, catalog];
        else if (req.method === 'POST' && url_path === '/v1/chat/completions') {
          status = 200;
          type = 'text/event-stream';
          resp_text = answer(req_text);
        }
      }
      const entry = { seq: ++seq, ts: Date.now() / 1000, method: req.method, path: url_path.replace(/^\/v1/, '') || '/', url_path, req_headers: headers, req_text, status, resp_headers: { 'content-type': type }, resp_text, ...(answered_by ? { answered_by } : {}) };
      appendFileSync(join(out, `${trial}.jsonl`), JSON.stringify(entry) + '\n');
      res.writeHead(status, { 'content-type': type });
      res.end(resp_text);
    });
  })
  .listen(Number(port), host);
