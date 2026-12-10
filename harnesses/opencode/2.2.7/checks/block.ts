// Preload: no socket leaves this process. Every outbound connection path throws; the driver hands OpenCode a mock
// fetch (ServerOptions.fetch) instead. Unix sockets and child processes stay (bash for the shell tool).
import net from "node:net"
import tls from "node:tls"
import http from "node:http"
import https from "node:https"
import dns from "node:dns"

const deny = (what: string) => () => {
  throw new Error(`mouseion: network blocked (${what})`)
}
const realFetch = globalThis.fetch
;(globalThis as any).__mouseionRealFetch = realFetch
globalThis.fetch = (async (input: any) => {
  const url = typeof input === "string" ? input : input instanceof URL ? input.href : input?.url
  ;(globalThis as any).__mouseionBlocked?.push(String(url))
  throw new Error(`mouseion: network blocked (global fetch ${url})`)
}) as any
const origConnect = net.Socket.prototype.connect
net.Socket.prototype.connect = function (this: net.Socket, ...args: any[]) {
  const first = args[0]
  const path = typeof first === "object" && first !== null ? first.path : typeof first === "string" && isNaN(Number(first)) ? first : undefined
  if (path) return (origConnect as any).apply(this, args)
  throw new Error("mouseion: network blocked (net.Socket.connect)")
} as any
;(net as any).connect = ((...a: any[]) => {
  const first = a[0]
  if (typeof first === "object" && first?.path) return net.createConnection(first)
  throw new Error("mouseion: network blocked (net.connect)")
}) as any
;(tls as any).connect = deny("tls.connect")
;(http as any).request = deny("http.request")
;(http as any).get = deny("http.get")
;(https as any).request = deny("https.request")
;(https as any).get = deny("https.get")
;(dns as any).lookup = deny("dns.lookup")
;(dns as any).resolve = deny("dns.resolve")
const bun = (globalThis as any).Bun
if (bun) bun.connect = deny("Bun.connect")
;(globalThis as any).WebSocket = class {
  constructor() {
    throw new Error("mouseion: network blocked (WebSocket)")
  }
}
