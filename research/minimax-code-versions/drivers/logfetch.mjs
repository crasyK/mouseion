// Preload (round 7): log every fetch URL and DNS lookup with a short stack, then let it proceed (the jail refuses it).
import fs from "node:fs";
import dns from "node:dns";
const LOG = process.env.LOGFETCH_FILE;
const w = (o) => { try { fs.appendFileSync(LOG, JSON.stringify({ pid: process.pid, t: Date.now(), ...o }) + "\n"); } catch {} };
const st = () => (new Error().stack || "").split("\n").slice(2, 9).map((s) => s.trim().slice(0, 160));
const of = globalThis.fetch;
if (of) globalThis.fetch = function (input, init) {
  const url = typeof input === "string" ? input : input?.url ?? String(input);
  if (!/^https?:\/\/127\./.test(url)) w({ kind: "fetch", method: init?.method ?? input?.method ?? "GET", url, stack: st() });
  return of.apply(this, arguments);
};
const ol = dns.lookup;
dns.lookup = function (host, ...rest) { if (!/^127\.|^localhost$/.test(host)) w({ kind: "dns", host, stack: st() }); return ol.call(this, host, ...rest); };
import http from "node:http";
import https from "node:https";
import net from "node:net";
for (const [name, mod] of [["http", http], ["https", https]]) {
  const orq = mod.request;
  mod.request = function (a, b, c) {
    let u = a;
    try { u = typeof a === "string" || a instanceof URL ? String(a) : `${a.protocol ?? name + ":"}//${a.hostname ?? a.host}${a.path ?? ""}`; } catch {}
    if (!/\/\/(127\.|localhost)/.test(u)) w({ kind: name + ".request", method: a?.method ?? b?.method ?? "GET", url: u, stack: (new Error().stack || "").split("\n").slice(2, 14).map((s) => s.trim().slice(0, 200)) });
    return orq.apply(this, arguments);
  };
}
const oc = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) {
  const o = args[0]; const host = typeof o === "object" ? o.host : args[1];
  if (host && !/^(127\.|localhost)/.test(String(host))) w({ kind: "net.connect", host, port: typeof o === "object" ? o.port : o, stack: (new Error().stack || "").split("\n").slice(2, 16).map((s) => s.trim().slice(0, 200)) });
  return oc.apply(this, args);
};
// Optional redirect: REDIRECT_HOSTS=host1,host2 and REDIRECT_PORT=p send those TLS connections to 127.0.0.1:p.
const RH = (process.env.REDIRECT_HOSTS || "").split(",").filter(Boolean);
const RP = Number(process.env.REDIRECT_PORT || 0);
if (RH.length && RP) {
  const oc2 = net.Socket.prototype.connect;
  net.Socket.prototype.connect = function (...args) {
    const o = args[0];
    if (o && typeof o === "object" && RH.includes(String(o.host))) { args[0] = { ...o, host: "127.0.0.1", port: RP }; }
    return oc2.apply(this, args);
  };
}
