// Mouseion: every TCP connection a Node process in the pine container opens, appended to /out/connects.jsonl
// (host, port, the process's argv[2]). Logged, never blocked: the run's network check (README) reads it.
const fs = require("node:fs");
const net = require("node:net");
const connect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) {
  try {
    const o = args[0];
    const to = typeof o === "object" && o !== null ? (o.path ? { path: o.path } : { host: o.host ?? "localhost", port: o.port }) : { port: o, host: typeof args[1] === "string" ? args[1] : "localhost" };
    if (!to.path) fs.appendFileSync("/out/connects.jsonl", `${JSON.stringify({ ts: Date.now(), ...to, proc: process.argv[2] ?? "" })}\n`);
  } catch {}
  return connect.apply(this, args);
};
