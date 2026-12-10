// Offline driver for OpenCode 2.2.7's own request path (Mouseion static check).
//
//   bun --preload ./block.ts driver.ts <repo> <scenario.json> <outdir>
//
// Embeds OpenCode's server (packages/sdk EmbeddedHost: the same makeRoutes as `opencode serve`) with
// ServerOptions.fetch = a mock transport, then runs one prompt the way `opencode run` does (session.create with the
// model ref, session.prompt with delivery "steer", wait for idle). The mock answers model requests from a script and
// writes every request it sees in Mouseion's recorder format (<outdir>/recording.jsonl). Sockets are blocked by the
// preload; tools run for real on scratch files with the script's (not a model's) arguments.
import { mkdirSync, writeFileSync, readFileSync, appendFileSync, rmSync } from "node:fs"
import path from "node:path"

const [repo, scenarioPath, outdir] = process.argv.slice(2)
if (!repo || !scenarioPath || !outdir) throw new Error("usage: driver.ts <repo> <scenario.json> <outdir>")
const scenario = JSON.parse(readFileSync(scenarioPath, "utf8"))
rmSync(outdir, { recursive: true, force: true })
mkdirSync(outdir, { recursive: true })
const root = path.resolve(outdir)
const home = path.join(root, "home")
const work = path.resolve(scenario.cwd ?? path.join(root, "app"))
const xdg = path.join(root, "xdg")
for (const d of [home, work, path.join(xdg, "config", "opencode"), path.join(xdg, "data"), path.join(xdg, "state")])
  mkdirSync(d, { recursive: true })
for (const [name, text] of Object.entries(scenario.files ?? {})) writeFileSync(path.join(work, name), String(text))
if (scenario.gitInit) (await import("node:child_process")).execFileSync("git", ["init", "-q", work])
const cwd = scenario.subdir ? path.join(work, scenario.subdir) : work
mkdirSync(cwd, { recursive: true })

// Harbor 0.27.0's opencode_v2 config for `-m openai/kit.glm-5.3-flash --base-url <url> --api-key-name X
// --api-format openai_chat_completions` (research/opencode-versions/harbor.md), plus the scenario's overlay.
const baseURL = scenario.baseURL ?? "http://192.0.2.1:8788/r/SYNTH/v1"
const config = scenario.config ?? {
  providers: {
    openai: {
      models: { "kit.glm-5.3-flash": {} },
      settings: { baseURL, apiKey: "{env:MOUSEION_PROXY_KEY}" },
      package: "@opencode/ai/providers/openai-compatible",
    },
  },
}
writeFileSync(path.join(xdg, "config", "opencode", "opencode.json"), JSON.stringify(config, null, 2) + "\n")
Object.assign(process.env, {
  HOME: home,
  OPENCODE_FAKE_VCS: "git",
  XDG_CONFIG_HOME: path.join(xdg, "config"),
  XDG_DATA_HOME: path.join(xdg, "data"),
  XDG_STATE_HOME: path.join(xdg, "state"),
  MOUSEION_PROXY_KEY: "proxy-key-placeholder",
  ...(scenario.env ?? {}),
})
process.chdir(cwd)

const recording = path.join(root, "recording.jsonl")
let seq = 0
const blocked: string[] = []
;(globalThis as any).__mouseionBlocked = blocked

// ---- scripted model ----
type Call = { id: string; name: string; args: string; pieces?: number }
type Reply = { reasoning?: string; text?: string; calls?: Call[]; finish?: string; usage?: Record<string, unknown>; status?: number; errorBody?: string; sse?: string[] }
const mainReplies: Reply[] = scenario.replies
let mainIndex = 0
const titleReplies: Reply[] = scenario.titles ?? [{ text: "Synthetic test title" }]
let titleIndex = 0

function sse(reply: Reply, model: string): string {
  if (reply.sse) return reply.sse.map((d) => `data: ${d}\n\n`).join("")
  const id = `chatcmpl-${(seq * 7919).toString(16).padStart(8, "0")}-synthetic`
  const created = 1795600000 + seq
  const chunk = (delta: Record<string, unknown>, extra: Record<string, unknown> = {}) =>
    `data: ${JSON.stringify({ id, object: "chat.completion.chunk", created, model, choices: [{ index: 0, delta, ...extra }] })}\n\n`
  let out = chunk({ role: "assistant", content: "" })
  const split = (s: string, n: number) => {
    const size = Math.max(1, Math.ceil(s.length / n))
    const parts: string[] = []
    for (let i = 0; i < s.length; i += size) parts.push(s.slice(i, i + size))
    return parts.length ? parts : [""]
  }
  for (const p of split(reply.reasoning ?? "", 3)) if (p) out += chunk({ reasoning_content: p })
  for (const p of split(reply.text ?? "", 3)) if (p) out += chunk({ content: p })
  ;(reply.calls ?? []).forEach((c, index) => {
    out += chunk({ tool_calls: [{ id: c.id, function: { arguments: "", name: c.name }, type: "function", index }] })
    for (const p of split(c.args, c.pieces ?? 3)) out += chunk({ tool_calls: [{ function: { arguments: p }, type: "function", index }] })
  })
  const finish = reply.finish ?? ((reply.calls ?? []).length ? "tool_calls" : "stop")
  out += chunk({}, { finish_reason: finish })
  const usage = reply.usage ?? { completion_tokens: 50, prompt_tokens: 1000 + seq, total_tokens: 1050 + seq, completion_tokens_details: { reasoning_tokens: 20 }, prompt_tokens_details: { cached_tokens: 0 } }
  out += `data: ${JSON.stringify({ id, object: "chat.completion.chunk", created, model, choices: [], usage })}\n\n`
  out += "data: [DONE]\n\n"
  return out
}

function record(entry: Record<string, unknown>) {
  appendFileSync(recording, JSON.stringify(entry) + "\n")
}

const mockFetch = async (input: any, init?: any): Promise<Response> => {
  const req = input instanceof Request ? input : new Request(input, init)
  const url = new URL(req.url)
  const body = req.method === "GET" || req.method === "HEAD" ? "" : await req.text()
  const headers: Record<string, string> = {}
  req.headers.forEach((v, k) => {
    if (k.toLowerCase() !== "authorization") headers[k] = v
  })
  const auth = req.headers.get("authorization")
  seq++
  const ts = Date.now() / 1000
  const proxied = url.href.startsWith(baseURL.replace(/\/v1$/, ""))
  const urlPath = proxied ? url.pathname.replace(/^\/r\/[^/]+/, "") : url.pathname
  let status = 404
  let text = ""
  let contentType = "application/json"
  if (proxied && req.method === "POST" && urlPath === "/v1/chat/completions") {
    const parsed = JSON.parse(body)
    const system = String(parsed.messages?.[0]?.content ?? "")
    const isTitle = system.startsWith("You name conversations")
    const reply = isTitle ? (titleReplies[titleIndex++] ?? titleReplies.at(-1)!) : mainReplies[mainIndex++]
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
  }
  record({
    seq, ts, method: req.method, url: proxied ? undefined : url.href,
    path: proxied ? urlPath.replace(/^\/v1/, "") || "/" : url.pathname,
    url_path: urlPath, req_headers: headers, auth: auth ? (auth === "Bearer proxy-key-placeholder" ? "bearer" : "other") : "missing",
    req_text: body, status, resp_headers: { "content-type": contentType }, resp_text: text, ttfb_s: 0.01, latency_s: 0.02,
    ...(proxied ? {} : { answered_by: "driver" }),
  })
  return new Response(text, { status, headers: { "content-type": contentType } })
}

// ---- OpenCode itself ----
const { EmbeddedHost } = await import(`${repo}/packages/sdk/src/internal/host.ts`)
const { Effect } = await import(`${repo}/packages/sdk/node_modules/effect/dist/index.js`).catch(() => import(`${repo}/packages/sdk/node_modules/effect/src/index.ts`))
const { OpenCode } = await import(`${repo}/packages/client/src/promise/index.ts`)

const host = await Effect.runPromise(
  EmbeddedHost.create({
    app: { name: "opencode", version: "2.2.7", channel: "latest" },
    fetch: mockFetch,
    models: { fetch: scenario.modelsFetch ?? true },
    config: { project: true, claude: true },
    fs: { filewatcher: false },
  }),
)
const client = OpenCode.make({ baseUrl: "http://opencode.local", fetch: host.fetch })
const location = await client.location.get({ location: { directory: cwd } })
const [providerID, rest] = [scenario.provider ?? "openai", scenario.model ?? "kit.glm-5.3-flash"]
const model = { providerID, id: rest, ...(scenario.variant ? { variant: scenario.variant } : {}) }
const session = await client.session.create({ agent: undefined, model, location: { directory: location.directory } })
writeFileSync(path.join(root, "session.json"), JSON.stringify(session, null, 2))
const messageID = scenario.messageID
await client.session.prompt({ sessionID: session.id, ...(messageID ? { id: messageID } : {}), text: scenario.task, files: [], delivery: "steer" })

// wait for idle (the run's exit condition), with a deadline
const deadline = Date.now() + (scenario.timeoutMs ?? 60000)
let messages: any[] = []
while (Date.now() < deadline) {
  const page = await client.message.list({ sessionID: session.id, limit: 200, order: "asc" }).catch((e: unknown) => ({ error: String(e) }))
  messages = (page as any)?.data ?? (Array.isArray(page) ? page : (page as any)?.items ?? [])
  if (Array.isArray(messages) && messages.some((m: any) => m.type === "idle")) break
  await new Promise((r) => setTimeout(r, 200))
}
await new Promise((r) => setTimeout(r, scenario.settleMs ?? 1500))
writeFileSync(path.join(root, "messages.json"), JSON.stringify(messages, null, 2))
writeFileSync(path.join(root, "blocked.json"), JSON.stringify(blocked, null, 2))
await host.close().catch(() => {})
console.log(`requests: ${seq}, main replies used: ${mainIndex}/${mainReplies.length}, blocked global fetches: ${blocked.length}`)
process.exit(0)
