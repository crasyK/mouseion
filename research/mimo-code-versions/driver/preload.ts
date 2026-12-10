// Mouseion offline driver preload for OpenCode-1.x descendants (Kilo CLI, MiMo Code).
//   MOUSEION_SCENARIO=<scenario.json> MOUSEION_OUT=<dir> bun --preload preload.ts <cli entry> run ...
// 1. Blocks every outbound socket (net/tls/http/https/dns, Bun.connect, WebSocket); Unix sockets and child
//    processes stay.
// 2. Replaces globalThis.fetch with a mock: requests under the scenario's base URL are answered from the scenario's
//    script (KIT-style SSE, like the OpenCode 2.2.7 driver), every other request gets 404 and is marked
//    answered_by "driver". Every request is written to <out>/recording.jsonl in the proxy's recorder format.
// 3. Defines the release-build globals (version, channel) the CLI reads, given in MOUSEION_DEFINES (JSON).
import net from "node:net"
import tls from "node:tls"
import http from "node:http"
import https from "node:https"
import dns from "node:dns"
import { appendFileSync, readFileSync } from "node:fs"
import path from "node:path"

const deny = (what: string) => () => {
  throw new Error(`mouseion: network blocked (${what})`)
}
const origConnect = net.Socket.prototype.connect
net.Socket.prototype.connect = function (this: net.Socket, ...args: any[]) {
  const first = args[0]
  const p = typeof first === "object" && first !== null ? first.path : typeof first === "string" && isNaN(Number(first)) ? first : undefined
  if (p) return (origConnect as any).apply(this, args)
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
  constructor(u: any) {
    throw new Error(`mouseion: network blocked (WebSocket ${u})`)
  }
}

for (const [k, v] of Object.entries(JSON.parse(process.env.MOUSEION_DEFINES ?? "{}"))) (globalThis as any)[k] = v

const scenario = JSON.parse(readFileSync(process.env.MOUSEION_SCENARIO!, "utf8"))
const out = process.env.MOUSEION_OUT!
const recording = path.join(out, "recording.jsonl")
const baseURL: string = scenario.baseURL ?? "http://192.0.2.1:8788/r/SYNTH/v1"
const titleMarker: string[] = scenario.titleMarkers ?? ["You are a title generator", "Generate only a title"]
type Call = { id: string; name: string; args: string; pieces?: number }
type Reply = { delayMs?: number; reasoning?: string; text?: string; calls?: Call[]; finish?: string; usage?: Record<string, unknown>; status?: number; errorBody?: string; sse?: string[] }
const mainReplies: Reply[] = scenario.replies
let mainIndex = 0
const sideReplies: Reply[] = scenario.titles ?? [{ text: "Synthetic test title" }]
let sideIndex = 0
let seq = 0

function sse(reply: Reply, model: string): string {
  if (reply.sse) return reply.sse.map((d) => `data: ${d}\n\n`).join("")
  const id = `chatcmpl-${(seq * 7919).toString(16).padStart(8, "0")}-synthetic`
  const created = 1795600000 + seq
  const chunk = (delta: Record<string, unknown>, extra: Record<string, unknown> = {}) =>
    `data: ${JSON.stringify({ id, object: "chat.completion.chunk", created, model, choices: [{ index: 0, delta, ...extra }] })}\n\n`
  let s = chunk({ role: "assistant", content: "" })
  const split = (t: string, n: number) => {
    const size = Math.max(1, Math.ceil(t.length / n))
    const parts: string[] = []
    for (let i = 0; i < t.length; i += size) parts.push(t.slice(i, i + size))
    return parts.length ? parts : [""]
  }
  for (const p of split(reply.reasoning ?? "", 3)) if (p) s += chunk({ reasoning_content: p })
  for (const p of split(reply.text ?? "", 3)) if (p) s += chunk({ content: p })
  ;(reply.calls ?? []).forEach((c, index) => {
    s += chunk({ tool_calls: [{ id: c.id, function: { arguments: "", name: c.name }, type: "function", index }] })
    for (const p of split(c.args, c.pieces ?? 3)) s += chunk({ tool_calls: [{ function: { arguments: p }, type: "function", index }] })
  })
  const finish = reply.finish ?? ((reply.calls ?? []).length ? "tool_calls" : "stop")
  s += chunk({}, { finish_reason: finish })
  const usage = reply.usage ?? { completion_tokens: 50, prompt_tokens: 1000 + seq, total_tokens: 1050 + seq, completion_tokens_details: { reasoning_tokens: 20 }, prompt_tokens_details: { cached_tokens: 0 } }
  s += `data: ${JSON.stringify({ id, object: "chat.completion.chunk", created, model, choices: [], usage })}\n\n`
  s += "data: [DONE]\n\n"
  return s
}

const blocked: string[] = []
;(globalThis as any).__mouseionBlocked = blocked
const realFetch = globalThis.fetch
const mockFetch = async (input: any, init?: any): Promise<Response> => {
  const href = typeof input === "string" ? input : input instanceof URL ? input.href : input?.url
  if (/^(data|file|blob):/.test(String(href))) return realFetch(input, init) // local, no socket
  const req = input instanceof Request ? new Request(input, init) : new Request(input, init)
  const url = new URL(req.url)
  if (url.hostname.endsWith(".internal") || url.hostname === "opencode.local") {
    throw new Error(`mouseion: unexpected in-process URL through global fetch: ${url.href}`)
  }
  const body = req.method === "GET" || req.method === "HEAD" ? "" : await req.text()
  const headers: Record<string, string> = {}
  req.headers.forEach((v, k) => {
    if (k.toLowerCase() !== "authorization") headers[k] = v
  })
  const auth = req.headers.get("authorization")
  seq++
  const ts = Date.now() / 1000
  appendFileSync(path.join(out, "arrivals.txt"), `${seq} ${ts} ${req.method} ${url.href.slice(0, 120)} ${body.length}\n`)
  const root = baseURL.replace(/\/v1$/, "")
  const proxied = url.href.startsWith(root)
  const urlPath = proxied ? url.pathname.replace(/^\/r\/[^/]+/, "") : url.pathname
  let status = 404
  let text = ""
  let contentType = "application/json"
  if (proxied && req.method === "POST" && urlPath === "/v1/chat/completions") {
    const parsed = JSON.parse(body)
    const firstSystem = JSON.stringify(parsed.messages?.slice(0, 2) ?? [])
    const isSide = titleMarker.some((m) => firstSystem.includes(m))
    const route = (scenario.routes ?? []).find((r: any) => body.includes(r.marker))
    if (route) route.used = (route.used ?? 0) + 1
    const reply = route
      ? (route.replies[route.used - 1] ?? route.replies.at(-1))
      : isSide
        ? (sideReplies[sideIndex++] ?? sideReplies.at(-1)!)
        : mainReplies[mainIndex++]
    if (reply?.delayMs) await new Promise((r) => setTimeout(r, reply.delayMs))
    if (!reply) {
      status = 500
      text = JSON.stringify({ error: { message: "script exhausted" } })
    } else if (reply.status && reply.status !== 200) {
      status = reply.status
      text = reply.errorBody ?? JSON.stringify({ error: { message: "synthetic error", type: "None", param: "None", code: String(reply.status) } })
    } else {
      status = 200
      contentType = "text/event-stream"
      text = sse(reply, parsed.model)
    }
  } else if (proxied) {
    text = JSON.stringify({ detail: "Not Found" })
  } else {
    text = "blocked by mouseion driver"
    blocked.push(`${req.method} ${url.href}`)
  }
  appendFileSync(
    recording,
    JSON.stringify({
      seq, ts, method: req.method, url: proxied ? undefined : url.href,
      path: proxied ? urlPath.replace(/^\/v1/, "") || "/" : url.pathname,
      url_path: urlPath, req_headers: headers,
      auth: auth ? (auth === "Bearer proxy-key-placeholder" ? "bearer" : "other") : "missing",
      req_text: body, status, t_req: ts, t_resp: Date.now() / 1000, resp_headers: { "content-type": contentType }, resp_text: text, ttfb_s: 0.01, latency_s: 0.02,
      ...(proxied ? {} : { answered_by: "driver" }),
    }) + "\n",
  )
  return new Response(text, { status, headers: { "content-type": contentType } })
}
;(mockFetch as any).preconnect = () => {}
globalThis.fetch = mockFetch as any
process.on("exit", () => {
  appendFileSync(path.join(out, "driver-summary.txt"), `exit at ${Date.now() / 1000}; requests: ${seq}, main replies used: ${mainIndex}/${mainReplies.length}, side replies used: ${sideIndex}, non-proxy fetches: ${blocked.length}\n${blocked.join("\n")}\n`)
})
