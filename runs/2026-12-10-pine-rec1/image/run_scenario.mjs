// Mouseion, pine 0.85.0 recording run 1: one scenario in one container. pine as its owner runs it: `pine init`, the
// scenario's configuration, `pine model add`'s models.json entry (written by pine's own models.addModelServer, as
// `pine model add NAME URL --api-key` does, without the interactive key prompt), then `pine start` (the daemon, its
// HTTP control API on 127.0.0.1:7463), then the scenario's events from local sources only: files dropped into
// watched folders, webhooks (POST /hook/<name>), events through the control API (POST /events), an owner's message
// (POST /agents/main/prompt), a goal (POST /agents/main/goal), a local feed served here. Out (/out):
//   world.json     pine's configuration and instruction files as they were when pine started, every event pine
//                  stored, its tasks, the decision model's exchanges (what run.ts replay reads; decision 32)
//   decider.jsonl  each System One request and the stub's answer, as they crossed the wire
//   files-end/     the same files when the scenario ended (a model may write its MEMORY.md)
//   pine.log       the daemon's output; steps.jsonl: when each step ran
// Usage (the image's entrypoint): node /opt/mouseion/run_scenario.mjs <scenario.json>
// Environment: PINE_BASE_URL (the proxy's /r/<trial>/v1), MOUSEION_PROXY_KEY (the key, written to pine's .env by
// addModelServer: never printed), PINE_MODEL (kit.glm-5.3-flash), SCENARIO_TIMEOUT (s, default 1500).
import { spawn, execFileSync } from "node:child_process";
import fs from "node:fs";
import http from "node:http";
import path from "node:path";
import { pathToFileURL } from "node:url";

const PKG = "/opt/mouseion/node_modules/@pmndre/pine";
const PINE = path.join(PKG, "bin", "pine.js");
const OUT = "/out";
const WORK = "/work";
const HOME = path.join(WORK, "home");
const scenario = JSON.parse(fs.readFileSync(process.argv[2], "utf8"));
const deadline = Date.now() + Number(process.env.SCENARIO_TIMEOUT ?? 1500) * 1000;
const steps = fs.createWriteStream(path.join(OUT, "steps.jsonl"));
const step = (what) => steps.write(`${JSON.stringify({ ts: Date.now(), ...what })}\n`);
const sleep = (ms) => new Promise((r) => setTimeout(r, ms));
const fill = (v) => JSON.parse(JSON.stringify(v).replaceAll("{{WORK}}", WORK));
const env = { ...process.env, PINE_HOME: HOME, TZ: "UTC", PINE_SKIP_DOWNLOADS: "1", PINE_CHROME_ACCOUNT: path.join(WORK, "no-browsers"),
  // every TCP connection the daemon opens, to /out/connects.jsonl (connects.cjs: logged, not blocked)
  NODE_OPTIONS: "--require /opt/mouseion/connects.cjs" };
delete env.MOUSEION_PROXY_KEY;

// 1. The home, as `pine init` lays it out, with the scenario's configuration.
fs.mkdirSync(WORK, { recursive: true });
execFileSync(process.execPath, [PINE, "init", HOME], { env, stdio: ["ignore", "inherit", "inherit"] });
const cfgPath = path.join(HOME, "pine.json");
const cfg = JSON.parse(fs.readFileSync(cfgPath, "utf8"));
delete cfg.mcp; // the example's web, browser and computer servers need the internet and Chromium: none in this run
const s = fill(scenario.pine ?? {});
cfg.defaults = { ...(cfg.defaults ?? {}), model: `kit/${process.env.PINE_MODEL ?? "kit.glm-5.3-flash"}`, thinking: "high", ...(s.defaults ?? {}) };
for (const k of ["sources", "routes", "decisions", "limits"]) if (s[k]) cfg[k] = Array.isArray(s[k]) ? s[k] : { ...(cfg[k] ?? {}), ...s[k] };
if (s.http?.hooks) cfg.http = { ...(cfg.http ?? {}), hooks: s.http.hooks };
fs.writeFileSync(cfgPath, `${JSON.stringify(cfg, null, 2)}\n`);
const agentPath = path.join(HOME, "agents", "main", "agent.json");
const agent = { ...JSON.parse(fs.readFileSync(agentPath, "utf8")), ...fill(scenario.agent ?? {}) };
fs.writeFileSync(agentPath, `${JSON.stringify(agent, null, 2)}\n`);
for (const d of scenario.dirs ?? []) fs.mkdirSync(path.join(WORK, d), { recursive: true });
const models = await import(pathToFileURL(path.join(PKG, "src", "models.js")).href);
models.addModelServer(HOME, { name: "kit", baseUrl: process.env.PINE_BASE_URL, key: process.env.MOUSEION_PROXY_KEY, models: [{ id: process.env.PINE_MODEL ?? "kit.glm-5.3-flash", images: false, reasoning: false }], context: 200000, images: false, reasoning: true });

const FILES = ["pine.json", "models.json", "AGENTS.md", "TOOLS.md", "USER.md", "agents/main/agent.json", "agents/main/AGENTS.md",
  ...["AGENTS.md", "CLAUDE.md", "SOUL.md", "TOOLS.md", "MEMORY.md"].map((f) => `agents/main/workspace/${f}`)];
const snapshot = () => Object.fromEntries(FILES.filter((f) => fs.existsSync(path.join(HOME, f))).map((f) => [f, fs.readFileSync(path.join(HOME, f), "utf8")]));
const filesAtStart = snapshot();

// 2. The decision model: a stub of TypeSafe's System One API on 127.0.0.1:9009, answering every question with the
// scenario's fixed answers (decider.answers), else the first option, the middle level, 0.5.
const decided = [];
const deciderLog = fs.createWriteStream(path.join(OUT, "decider.jsonl"));
const decider = http.createServer((req, res) => {
  let body = "";
  req.on("data", (c) => (body += c));
  req.on("end", () => {
    let answers = {};
    try {
      const q = JSON.parse(body).questions ?? {};
      for (const [name, x] of Object.entries(q)) {
        const fixed = scenario.decider?.answers?.[name];
        answers[name] = fixed ?? (x.type === "noul" ? { noul: 0.5 } : x.type === "choice" ? { choice: Object.keys(x.criteria)[0], confidence: 0.5 } : { score: Math.floor((x.criteria.length - 1) / 2), confidence: 0.5 });
      }
    } catch {}
    const text = JSON.stringify({ answers });
    const status = req.url === "/v1/systemone" && req.method === "POST" ? 200 : 404;
    const e = { ts: Date.now(), method: req.method, path: req.url, req_headers: req.headers, req_text: body, status, resp_text: status === 200 ? text : "Not Found" };
    decided.push({ req_text: body, resp_text: e.resp_text, status });
    deciderLog.write(`${JSON.stringify(e)}\n`);
    res.writeHead(status, { "content-type": "application/json" }).end(e.resp_text);
  });
}).listen(9009, "127.0.0.1");

// 3. A local feed (RSS 2.0) on 127.0.0.1:8001/feed.xml, whose entries the steps add.
const feed = [];
const feedServer = http.createServer((req, res) => {
  const items = feed.map((i) => `<item><title>${i.title}</title><link>${i.link}</link><guid>${i.link}</guid><pubDate>${i.date}</pubDate><description>${i.summary}</description></item>`).join("");
  res.writeHead(200, { "content-type": "application/rss+xml" }).end(`<?xml version="1.0"?><rss version="2.0"><channel><title>Office news</title><link>http://127.0.0.1:8001/</link><description>Local feed</description>${items}</channel></rss>`);
}).listen(8001, "127.0.0.1");
for (const i of scenario.feed ?? []) feed.push(i);

// 4. The daemon.
const log = fs.createWriteStream(path.join(OUT, "pine.log"));
const daemon = spawn(process.execPath, [PINE, "start"], { env, stdio: ["ignore", "pipe", "pipe"] });
daemon.stdout.pipe(log);
daemon.stderr.pipe(log);
const api = "http://127.0.0.1:7463";
for (let i = 0; i < 120; i++) {
  try { if ((await fetch(`${api}/health`)).ok) break; } catch {}
  await sleep(500);
}
const token = fs.readFileSync(path.join(HOME, "data", "http-token"), "utf8").trim();
const call = async (method, p, body) => {
  const res = await fetch(`${api}${p}`, { method, headers: { authorization: `Bearer ${token}`, "content-type": "application/json" }, body: body === undefined ? undefined : JSON.stringify(body) });
  const text = await res.text();
  return { status: res.status, json: (() => { try { return JSON.parse(text); } catch { return text; } })() };
};
step({ step: "started" });

/** Idle: no task pending or running (a goal's next round is a task), and no new event for `quiet` ms. */
let lastEvent = 0;
async function idle(quiet = 10_000, most = 900_000) {
  const until = Math.min(deadline, Date.now() + most);
  let since = Date.now();
  while (Date.now() < until) {
    const tasks = (await call("GET", "/tasks?limit=1000")).json;
    const busy = Array.isArray(tasks) && tasks.some((t) => t.status === "pending" || t.status === "running");
    const page = (await call("GET", `/events?after=${lastEvent}&limit=1000`)).json;
    const fresh = Array.isArray(page) && page.length > 0;
    if (fresh) lastEvent = page.at(-1).id;
    if (busy || fresh) since = Date.now();
    else if (Date.now() - since >= quiet) return true;
    await sleep(1000);
  }
  return false;
}

// 5. The steps.
for (const x of scenario.steps ?? []) {
  if (Date.now() > deadline) { step({ step: "timeout" }); break; }
  step({ step: x });
  if (x.sleep) await sleep(x.sleep);
  else if (x.file) fs.writeFileSync(path.join(WORK, x.file), x.text ?? "");
  else if (x.hook) {
    const res = await fetch(`${api}/hook/${x.hook}`, { method: "POST", headers: { "content-type": "application/json" }, body: JSON.stringify(x.body ?? {}) });
    step({ hook: x.hook, status: res.status });
  } else if (x.emit) step({ emit: (await call("POST", "/events", x.emit)).status });
  else if (x.prompt) step({ prompt: (await call("POST", "/agents/main/prompt", { ...x.prompt, wait: false })).status });
  else if (x.goal) step({ goal: (await call("POST", "/agents/main/goal", x.goal)).status });
  else if (x.feed) feed.push(x.feed);
  else if (x.idle !== undefined) step({ idle: await idle(x.quiet ?? 10_000, x.idle || 900_000) });
}
await idle(30_000, 600_000); // a goal's judge runs between a round's end and the next round's task

// 6. The world: everything pine stored, then stop.
const events = [];
for (let after = 0; ;) {
  const page = (await call("GET", `/events?after=${after}&limit=1000`)).json;
  if (!Array.isArray(page) || page.length === 0) break;
  events.push(...page);
  after = page.at(-1).id;
}
const tasks = (await call("GET", "/tasks?limit=1000")).json;
fs.writeFileSync(path.join(OUT, "world.json"), JSON.stringify({ scenario: scenario.name, home: HOME, tz: "UTC", sandbox: false, files: filesAtStart, events, decider: decided, tasks: Array.isArray(tasks) ? tasks : [] }, null, 1));
fs.mkdirSync(path.join(OUT, "files-end"), { recursive: true });
fs.writeFileSync(path.join(OUT, "files-end", "files.json"), JSON.stringify(snapshot(), null, 1));
daemon.kill("SIGTERM");
await new Promise((r) => daemon.on("exit", r));
decider.close();
feedServer.close();
step({ step: "done" });
steps.end();
