// Preload (`node --import`, via NODE_OPTIONS so OpenClaw's workers and child Node processes load it too) for the
// offline static check of the OpenClaw 2026.11.1 rebuild. OpenClaw itself runs unchanged under `nonet` (seccomp:
// every socket but AF_UNIX refused), as Harbor starts it.
//
// - A TCP connection to the recording proxy's address (OC_PROXY, default 192.0.2.1:8788) is redirected to the
//   Unix socket OC_SOCK, where checks/jail_model.py serves Mouseion's recorder in front of a scripted model. Every
//   other connection attempt is logged and refused (nonet would refuse it anyway). So OpenClaw's own HTTP stack
//   (undici, its SSRF guard, the OpenAI SDK) runs as in a trial, and nothing leaves the machine.
// - Every process OpenClaw starts is logged (OC_LOG). The model's shell commands are the scenario's own, harmless
//   ones (printf, cat, ls, false, sleep), run in the scratch task directory inside the same jail.
import fs from "node:fs";
import net from "node:net";
import tls from "node:tls";
import cp from "node:child_process";
import { syncBuiltinESMExports } from "node:module";
import { threadId } from "node:worker_threads";

const SOCK = process.env.OC_SOCK?.startsWith("@") ? "\0" + process.env.OC_SOCK.slice(1) : process.env.OC_SOCK;
const [PHOST, PPORT] = (process.env.OC_PROXY ?? "192.0.2.1:8788").split(":");
const LOG = process.env.OC_LOG;
const log = (rec) => {
  if (!LOG) return;
  try { fs.appendFileSync(LOG, JSON.stringify({ t: Date.now(), pid: process.pid, thread: threadId, ...rec }) + "\n"); } catch {}
};
const where = () => new Error().stack.split("\n").slice(3, 7).map((s) => s.trim()).join(" | ");

const origConnect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...a) {
  let o = a[0];
  if (Array.isArray(o)) o = o[0];
  if (o && typeof o === "object") {
    if (o.path) return origConnect.apply(this, a);
    if (String(o.host) === PHOST && String(o.port) === PPORT && SOCK) {
      log({ kind: "redirect", to: SOCK });
      const cb = typeof a[1] === "function" ? a[1] : typeof a.at(-1) === "function" ? a.at(-1) : undefined;
      return cb ? origConnect.call(this, { path: SOCK }, cb) : origConnect.call(this, { path: SOCK });
    }
    log({ kind: "refused-connect", host: o.host, port: o.port, at: where() });
  } else {
    log({ kind: "refused-connect", arg: String(o), at: where() });
  }
  throw Object.assign(new Error("mouseion driver: network blocked"), { code: "EACCES" });
};
const origTls = tls.connect;
tls.connect = function (...a) {
  log({ kind: "refused-tls", arg: JSON.stringify(a[0]?.host ?? a[0]).slice(0, 200), at: where() });
  return origTls.apply(this, a); // fails under nonet
};

for (const name of ["spawn", "execFile", "exec", "fork", "spawnSync", "execFileSync", "execSync"]) {
  const orig = cp[name];
  cp[name] = function (...a) {
    const argv = Array.isArray(a[1]) ? a[1].map(String) : [];
    log({ kind: name, file: String(a[0]).slice(0, 300), argv: argv.map((s) => s.slice(0, 300)).slice(0, 8), cwd: a.find((x) => x && typeof x === "object" && !Array.isArray(x) && "cwd" in x)?.cwd });
    return orig.apply(this, a);
  };
}
syncBuiltinESMExports();
log({ kind: "driver", argv: process.argv.slice(1, 4) });
