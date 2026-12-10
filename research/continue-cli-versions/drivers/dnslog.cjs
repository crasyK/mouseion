// Research only: log every host name Node tries to resolve (the jail refuses them anyway).
const dns = require('dns'); const fs = require('fs'); const out = process.env.CN_HOSTLOG;
function log(kind, host) { if (!out) return; const st = (new Error().stack || '').split('\n').slice(3, 9).map(s => s.trim()).join(' | ');
  fs.appendFileSync(out, `${kind} ${host} pid=${process.pid} ${st}\n`); }
const ol = dns.lookup; dns.lookup = function (h, ...a) { log('lookup', h); return ol.call(this, h, ...a); };
const opl = dns.promises.lookup; dns.promises.lookup = function (h, ...a) { log('plookup', h); return opl.call(this, h, ...a); };
for (const k of ['resolve', 'resolve4', 'resolve6']) { const o = dns[k]; dns[k] = function (h, ...a) { log(k, h); return o.call(this, h, ...a); }; }
const http = require('http'), https = require('https');
function wrapReq(mod, name) { const o = mod.request; mod.request = function (...a) { try { const x = a[0]; const u = typeof x === 'string' ? x : (x instanceof URL ? x.href : `${(x && (x.protocol||''))}//${x && (x.hostname||x.host)}${x && x.path || ''}`);
  log(name + '.request ' + (x && x.method || ''), u + '  STACK ' + (new Error().stack || '').split('\n').slice(2, 14).map(s => s.trim()).join(' | ')); } catch (e) {} return o.apply(this, a); }; }
wrapReq(http, 'http'); wrapReq(https, 'https');
if (globalThis.fetch) { const of = globalThis.fetch; globalThis.fetch = function (i, init) { try { const u = typeof i === 'string' ? i : (i && (i.url || i.href)); log('fetch ' + ((init && init.method) || 'GET'), u + '  STACK ' + (new Error().stack || '').split('\n').slice(2, 14).map(s => s.trim()).join(' | ')); } catch (e) {} return of.apply(this, arguments); }; }
