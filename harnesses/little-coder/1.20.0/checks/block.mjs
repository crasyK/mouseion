// Refuse every TCP connection except to 127.0.0.1:<MOCK_PORT> (the mock endpoint).
import net from "node:net";
const port = Number(process.env.MOCK_PORT || 0);
const orig = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) {
  let o = args[0];
  if (Array.isArray(o)) o = o[0];
  let p, h;
  if (typeof o === "object" && o !== null) { p = Number(o.port); h = o.host; if (o.path) { return orig.apply(this, args); } }
  else { p = Number(o); h = typeof args[1] === "string" ? args[1] : "localhost"; }
  if (p === port && (h === "127.0.0.1" || h === "localhost")) return orig.apply(this, args);
  process.stderr.write(`[block] refused ${h}:${p}\n`);
  const err = new Error(`blocked ${h}:${p}`); err.code = "ECONNREFUSED";
  process.nextTick(() => this.destroy(err));
  return this;
};
