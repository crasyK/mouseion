// Preload (node --import): record every outgoing HTTP request OpenClaw makes, body included, to $OC_CAPTURE (JSONL).
// The process runs under nonet (non-Unix sockets refused), so nothing leaves the machine; requests then fail.
import fs from "node:fs";
import dc from "node:diagnostics_channel";
import http from "node:http";
import https from "node:https";
const OUT = process.env.OC_CAPTURE;
let seq = 0;
function rec(kind, o) {
  if (!OUT) return;
  try { fs.appendFileSync(OUT, JSON.stringify({ seq: ++seq, t: Date.now(), pid: process.pid, kind, ...o }) + "\n"); } catch {}
}
function bodyOf(b) {
  if (b == null) return { body: null };
  if (typeof b === "string") return { body: b };
  if (b instanceof Uint8Array || Buffer.isBuffer(b)) return { body_b64: Buffer.from(b).toString("base64"), body_len: b.length };
  if (b instanceof URLSearchParams) return { body: b.toString() };
  return { body_type: Object.prototype.toString.call(b) };
}
function hdrs(h) {
  try {
    if (!h) return null;
    if (typeof Headers !== "undefined" && h instanceof Headers) return [...h.entries()];
    if (Array.isArray(h)) return h;
    return Object.entries(h);
  } catch { return null; }
}
const origFetch = globalThis.fetch;
globalThis.fetch = async function (input, init) {
  try {
    let url = typeof input === "string" ? input : input?.url ?? String(input);
    let method = init?.method ?? input?.method ?? "GET";
    let body = init?.body;
    let headers = init?.headers ?? input?.headers;
    if (body === undefined && input && typeof input === "object" && typeof input.clone === "function") {
      try { body = await input.clone().text(); } catch {}
    }
    rec("fetch", { url, method, headers: hdrs(headers), ...bodyOf(body) });
  } catch (e) { rec("fetch-hook-error", { error: String(e) }); }
  return origFetch.apply(this, arguments);
};
dc.subscribe("undici:request:create", ({ request }) => {
  try { rec("undici", { origin: String(request.origin), method: request.method, path: request.path, headers: request.headers, ...bodyOf(request.body) }); } catch {}
});
for (const [name, mod] of [["http", http], ["https", https]]) {
  for (const fn of ["request", "get"]) {
    const orig = mod[fn];
    mod[fn] = function (...args) {
      try {
        const a0 = args[0];
        const url = typeof a0 === "string" || a0 instanceof URL ? String(a0) : `${a0?.protocol ?? name + ":"}//${a0?.hostname ?? a0?.host}${a0?.port ? ":" + a0.port : ""}${a0?.path ?? ""}`;
        const opts = (typeof a0 === "object" && !(a0 instanceof URL)) ? a0 : args[1];
        rec(name + "." + fn, { url, method: opts?.method ?? "GET", headers: opts?.headers ?? null });
      } catch {}
      return orig.apply(this, args);
    };
  }
}

// Bodies: the OpenAI SDK (model calls) and undici's own fetch (memory embeddings), hooked before OpenClaw loads them.
import { createRequire } from "node:module";
import { pathToFileURL } from "node:url";
const OC_DIR = process.env.OC_PKG_DIR;
if (OC_DIR) {
  const req = createRequire(OC_DIR + "/package.json");
  try {
    const undici = req("undici");
    const uf = undici.fetch;
    undici.fetch = async function (input, init) {
      try {
        const url = typeof input === "string" ? input : input?.url ?? String(input);
        rec("undici.fetch", { url, method: init?.method ?? "GET", headers: hdrs(init?.headers), ...bodyOf(init?.body) });
      } catch {}
      return uf.apply(this, arguments);
    };
  } catch (e) { rec("hook-error", { which: "undici", error: String(e) }); }
  try {
    const p = req.resolve("openai");
    const dir = p.slice(0, p.lastIndexOf("/node_modules/openai/") + "/node_modules/openai/".length);
    const mod = await import(pathToFileURL(dir + "client.mjs").href);
    const OpenAI = mod.OpenAI ?? mod.default;
    const orig = OpenAI.prototype.fetchWithTimeout;
    OpenAI.prototype.fetchWithTimeout = async function (url, init, ms, controller) {
      try {
        let b = init?.body; let extra = {};
        if (b && typeof Blob !== "undefined" && b instanceof Blob) { const ab = Buffer.from(await b.arrayBuffer()); extra = { body_b64: ab.toString("base64"), body_len: ab.length, blob_type: b.type }; }
        else extra = bodyOf(b);
        rec("openai-sdk", { url: String(url), method: init?.method, headers: hdrs(init?.headers), timeout_ms: ms, ...extra });
      } catch (e) { rec("hook-error", { which: "openai-sdk", error: String(e) }); }
      return orig.call(this, url, init, ms, controller);
    };
    rec("hooked", { openai: dir });
  } catch (e) { rec("hook-error", { which: "openai", error: String(e) }); }
}
