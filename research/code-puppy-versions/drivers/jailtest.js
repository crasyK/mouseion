const dns = require('dns'); const net = require('net');
dns.lookup('example.com', (e, a) => console.log('node dns.lookup:', e ? 'failed ' + e.code : 'SUCCEEDED ' + a));
dns.resolve4('example.com', (e, a) => console.log('node dns.resolve4 (c-ares):', e ? 'failed ' + e.code : 'SUCCEEDED ' + a));
const r = new dns.Resolver(); r.setServers(['8.8.8.8']);
r.resolve4('example.com', (e, a) => console.log('node resolver 8.8.8.8:', e ? 'failed ' + e.code : 'SUCCEEDED ' + a));
const s = net.connect(443, '1.1.1.1'); s.on('connect', () => console.log('node tcp 1.1.1.1: SUCCEEDED')); s.on('error', e => console.log('node tcp 1.1.1.1: failed', e.code));
fetch('https://example.com').then(() => console.log('node fetch: SUCCEEDED')).catch(e => console.log('node fetch: failed', e.cause && e.cause.code));
