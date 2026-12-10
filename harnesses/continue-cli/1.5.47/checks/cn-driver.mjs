// Preload (`node --import`, via NODE_OPTIONS) for the offline static check of the Continue CLI 1.5.47 rebuild. cn itself
// runs unchanged under `netjail` (loopback only, every DNS query refused). This file only logs: every process cn starts
// (CN_DRIVER_LOG), so the check can show that the shell commands that ran are the scenario's own harmless ones.
// (As harnesses/minimax-code/0.7.10/checks/mcode-driver.mjs.)
import fs from "node:fs";
import cp from "node:child_process";
import { syncBuiltinESMExports } from "node:module";

const LOG = process.env.CN_DRIVER_LOG;
const log = (rec) => {
  if (!LOG) return;
  try { fs.appendFileSync(LOG, JSON.stringify({ t: Date.now(), pid: process.pid, ...rec }) + "\n"); } catch {}
};
for (const name of ["spawn", "execFile", "exec", "fork", "spawnSync", "execFileSync", "execSync"]) {
  const orig = cp[name];
  cp[name] = function (...a) {
    const argv = Array.isArray(a[1]) ? a[1].map(String) : [];
    log({ kind: name, file: String(a[0]).slice(0, 300), argv: argv.map((s) => s.slice(0, 300)).slice(0, 8) });
    return orig.apply(this, a);
  };
}
syncBuiltinESMExports();
