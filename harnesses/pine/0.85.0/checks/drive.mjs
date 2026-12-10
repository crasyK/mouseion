// Runs pine 0.85.0's own code (the npm package, installed with --ignore-scripts) in-process with every
// TCP socket refused and an undici MockAgent as the only transport. No model, no endpoint: the mock
// answers chat completions with a fixed text, /props with 404, /v1/systemone with fixed answers.
// Usage: node drive.mjs <install-dir> <work-dir> <scenario>   (scenario: see SCENARIOS below)
import fs from "node:fs";
import net from "node:net";
import path from "node:path";
import { pathToFileURL } from "node:url";
let callN = 0;

const [install, work, scenario = "all"] = process.argv.slice(2);
const pkg = path.join(install, "node_modules", "@pmndre", "pine");
const imp = (rel) => import(pathToFileURL(path.join(pkg, rel)).href);

// 1. Sockets: only Unix sockets (pipes) may connect.
const connect = net.Socket.prototype.connect;
net.Socket.prototype.connect = function (...args) {
	const o = args[0];
	const unix = (typeof o === "object" && o && typeof o.path === "string") || (typeof o === "string" && isNaN(Number(o)));
	if (!unix) throw new Error(`socket blocked: ${JSON.stringify(o)}`);
	return connect.apply(this, args);
};

const home = path.join(work, "home");
fs.rmSync(work, { recursive: true, force: true });
fs.mkdirSync(home, { recursive: true, mode: 0o700 });
process.env.PINE_CHROME_ACCOUNT = path.join(work, "no-browsers");
process.env.PINE_SKIP_DOWNLOADS = "1";
process.env.PINE_HOME = home;
process.env.TZ ??= "UTC";

// 2. The home, as `pine init` lays it out (examples/home), with the scenario's pine.json.
const example = path.join(pkg, "examples", "home");
fs.cpSync(example, home, { recursive: true, filter: (src) => !src.includes(`${path.sep}themes`) && !src.includes(`${path.sep}views`) });
fs.renameSync(path.join(home, ".env.example"), path.join(home, ".env"));
const BASE = process.env.MOCK_BASE ?? "http://192.0.2.1:8788/r/static/v1";
const inbox = path.join(work, "inbox");
fs.mkdirSync(inbox, { recursive: true });
const pineJson = JSON.parse(fs.readFileSync(path.join(home, "pine.json"), "utf8"));
delete pineJson.mcp;
pineJson.defaults = { model: "kit/kit.glm-5.3-flash", thinking: "high" };
const drop = path.join(work, "drop");
fs.mkdirSync(drop, { recursive: true });
pineJson.sources = { inbox: { type: "folder", dir: inbox, description: "documents dropped for filing" }, drop: { type: "folder", dir: drop, description: "scans from the office scanner" } };
pineJson.decisions = { decider: { url: "http://127.0.0.1:9009", model: "decider", local: true } };
pineJson.routes = [
	{ name: "summarise", on: "hook/notes", call: { system: "Answer in one line.", prompt: "Summarise this note: {{payload.text}}" }, publish: { topic: "notes/summary" } },
	{ name: "triage", on: "hook/mail", ask: { model: "decider", data: "From {{payload.from}}: {{payload.subject}}\n{{payload.text}}", questions: { urgent: { type: "yesno", question: "Does this need an answer today?" }, kind: { type: "choice", question: "What is it?", options: { invoice: "A bill to pay", personal: "From a person I know", other: "Anything else" } }, tone: { type: "score", question: "How upset is the sender?", levels: ["calm", "annoyed", "angry"] } } }, publish: { topic: "mail/judged" } },
	{ name: "wake", on: "hook/alarm", agent: "main", session: "alarms" },
	{ name: "report", on: "report/daily", agent: "main", session: "reports", prompt: "Daily report from the office: {{payload.text}}" },
];
fs.writeFileSync(path.join(home, "pine.json"), `${JSON.stringify(pineJson, null, 2)}\n`);
const agentJson = JSON.parse(fs.readFileSync(path.join(home, "agents", "main", "agent.json"), "utf8"));
agentJson.subscribe = [{ source: "inbox", note: "Say in one line what arrived." }, { source: "drop", note: "List the scans that arrived.", debounce: "2s", session: "new" }];
agentJson.schedules = [{ name: "hello", start: true, session: "boot", task: "Say hello in one line." }];
fs.writeFileSync(path.join(home, "agents", "main", "agent.json"), `${JSON.stringify(agentJson, null, 2)}\n`);
// models.json and .env exactly as `pine model add kit <BASE> --context 200000 --no-images --reasoning` writes them.
const models = await imp("src/models.js");
models.addModelServer(home, { name: "kit", baseUrl: BASE, key: "mock-key-not-real", models: [{ id: "kit.glm-5.3-flash", images: false, reasoning: false }], context: 200000, images: false, reasoning: true });

// 3. The transport.
// Built-in fetch hands its body to the dispatcher as a stream: the text is taken here, in send order.
const bodies = [];
const realFetch = globalThis.fetch;
globalThis.fetch = async (input, init) => {
	const b = init?.body ?? (input instanceof Request ? await input.clone().text() : undefined);
	if (b != null) bodies.push(typeof b === "string" ? b : `<<${b?.constructor?.name}>>`);
	return realFetch(input, init);
};
const undici = await import(pathToFileURL(path.join(install, "node_modules", "undici", "index.js")).href);
const log = [];
let seq = 0;
const T0 = 1765300000;
const chunk = (id, delta, finish) => `data: ${JSON.stringify({ id, object: "chat.completion.chunk", created: T0, model: "kit.glm-5.3-flash", choices: [{ index: 0, delta, finish_reason: finish }] })}\n\n`;
const usage = (id) => `data: ${JSON.stringify({ id, object: "chat.completion.chunk", created: T0, model: "kit.glm-5.3-flash", choices: [], usage: { prompt_tokens: 100, completion_tokens: 5, total_tokens: 105 } })}\n\n`;
/** A scripted answer: reasoning (as KIT streams it), text, and tool calls. */
const sse = (id, { reasoning, text, calls }) =>
	chunk(id, { role: "assistant", content: "" }, null) +
	(reasoning ? chunk(id, { reasoning_content: reasoning }, null) : "") +
	(text ? chunk(id, { content: text }, null) : "") +
	(calls ?? []).map((c, i) => chunk(id, { tool_calls: [{ index: i, id: c.id, type: "function", function: { name: c.name, arguments: c.args } }] }, null)).join("") +
	chunk(id, {}, calls?.length ? "tool_calls" : "stop") + usage(id) + "data: [DONE]\n\n";
let judged = 0;
const textOfContent = (c) => (typeof c === "string" ? c : (c ?? []).map((x) => x.text ?? "").join(""));
const answerFor = (body) => {
	const msgs = body?.messages ?? [];
	const sys = textOfContent(msgs.find((m) => m.role === "system")?.content);
	const last = msgs.at(-1);
	if (sys.startsWith("You check whether an AI agent")) return { text: judged++ === 0 ? "CONTINUE: the agent did not show the file." : "MET: the agent says the file was written." };
	if (sys === "Answer in one line.") return { text: "A short note about lunch." };
	const lastText = textOfContent(last?.content);
	if (last?.role === "user" && lastText.includes("invoice-0142.txt") && lastText.includes("source/inbox/added")) {
		const p = JSON.parse(lastText.slice(lastText.indexOf("{"))).path;
		return { reasoning: "The file arrived; read it first.", calls: [{ id: `call_read_${++callN}`, name: "read", args: JSON.stringify({ path: p }) }] };
	}
	if (last?.role === "user" && lastText.includes("Write the word ready")) return { reasoning: "Write it.", calls: [{ id: `call_write_${++callN}`, name: "write", args: JSON.stringify({ path: "ready.txt", content: "ready\n" }) }] };
	if (last?.role === "tool") return { reasoning: "Done with the tool.", text: "Invoice 0142 arrived: 120 EUR, due 2026-12-20." };
	return { reasoning: "Short answer.", text: "Done: noted." };
};
const decided = [];
function mockAgent() {
	const agent = new undici.MockAgent();
	agent.disableNetConnect();
	for (const origin of [new URL(BASE).origin, "http://127.0.0.1:9009"]) {
		agent
			.get(origin)
			.intercept({ path: () => true, method: () => true })
			.reply((opts) => {
				const n = ++seq;
				const url = `${origin}${opts.path}`;
				const b = opts.body;
				// undici's own fetch (pine's System One call) gives the text; the built-in one a stream, whose text the wrapper kept.
				const body = typeof b === "string" ? b : b == null ? null : b instanceof Uint8Array || Buffer.isBuffer(b) ? Buffer.from(b).toString("utf8") : bodies.shift() ?? null;
				const entry = { seq: n, ts: Date.now() / 1000, method: opts.method, url, headers: opts.headers, body };
				log.push(entry);
				const reply = (status, text, type) => ((entry.status = status), (entry.resp_text = text), { statusCode: status, data: text, responseOptions: { headers: type ? { "content-type": type } : {} } });
				if (opts.path.endsWith("/v1/systemone")) {
					const r = reply(200, JSON.stringify({ answers: { urgent: { noul: 0.9 }, kind: { choice: "invoice", confidence: 0.8 }, tone: { score: 1, confidence: 0.7 } } }), "application/json");
					decided.push({ req_text: body, resp_text: entry.resp_text, status: 200 });
					return r;
				}
				if (opts.path.endsWith("/chat/completions")) return reply(200, sse(`chatcmpl-${n}`, answerFor(JSON.parse(body))), "text/event-stream");
				return reply(404, "Not Found", "text/plain");
			})
			.persist();
	}
	return agent;
}
// The mock before pine starts (a start schedule calls the model at once), and kept: pine's own setGlobalDispatcher
// then fails quietly (undici keeps it as a fallback that is never asked).
undici.setGlobalDispatcher(mockAgent());
for (const v of [1, 2]) Object.defineProperty(globalThis, Symbol.for(`undici.globalDispatcher.${v}`), { writable: false });

const { startPine } = await imp("src/pine.js");
const { createLogger } = await imp("src/util.js");
const lines = [];
const pine = await startPine({ home, http: false, log: createLogger("info", "pine", (l) => lines.push(l)) });

const wait = (ms) => new Promise((r) => setTimeout(r, ms));
async function idle(maxMs = 30000) {
	const t0 = Date.now();
	let quiet = 0;
	let last = -1;
	while (Date.now() - t0 < maxMs) {
		await wait(250);
		const busy = pine.tasks.list({ status: "running" }).length + pine.tasks.list({ status: "pending" }).length;
		if (log.length === last && !busy) quiet += 250;
		else quiet = 0;
		last = log.length;
		if (quiet >= 4000) return;
	}
}
const hook = (topic, payload) => pine.bus.publish(topic, payload, { source: "http", trust: "untrusted" });

const SCENARIOS = {
	// The start schedule (fired while pine started).
	boot: async () => idle(),
	// An agent woken by a folder event (subscription); one tool call.
	folder: async () => {
		fs.writeFileSync(path.join(inbox, "invoice-0142.txt"), "Invoice 0142\nAmount: 120 EUR\nDue: 2026-12-20\n");
		await idle();
	},
	// A second event into the same conversation, past the subscription's 10 s throttle: the note is not said again.
	folder2: async () => {
		await wait(11000);
		fs.writeFileSync(path.join(inbox, "letter.txt"), "Dear owner, the lease ends in March.\n");
		await idle();
	},
	// A burst into a debounced subscription with a fresh conversation per wake.
	debounce: async () => {
		for (const name of ["scan-1.txt", "scan-2.txt", "scan-3.txt"]) {
			fs.writeFileSync(path.join(drop, name), `${name}\n`);
			await wait(300);
		}
		await idle();
	},
	// A route's tool-less call.
	call: async () => {
		hook("hook/notes", { text: "Lunch with Ana moved to Friday." });
		await idle();
	},
	// A route's typed questions (System One).
	ask: async () => {
		hook("hook/mail", { from: "billing@example.org", subject: "Invoice 0142 overdue", text: "Please pay invoice 0142 today." });
		await idle();
	},
	// A route that wakes an agent with an untrusted event: a run apart (~u).
	wake: async () => {
		hook("hook/alarm", { text: "Smoke alarm in the kitchen went off at 12:01." });
		await idle();
	},
	// An owner-trusted event (pine emit) that wakes an agent through a route with a prompt template.
	report: async () => {
		pine.bus.publish("report/daily", { text: "Two parcels came, one for accounting." }, { source: "api", trust: "owner" });
		await idle();
	},
	// /goal with its judge: one round not met, the second met.
	goal: async () => {
		pine.agents.goals.set("main", "goaltest", "Write the word ready into ready.txt.");
		await idle(40000);
	},
	// The owner's own messages (as POST /agents/main/prompt makes them): two in one conversation, the note said once.
	chat: async () => {
		pine.agents.submit({ agent: "main", prompt: "What is on my desk today?", session: "chat", kind: "prompt", trust: "owner" });
		await idle();
		pine.agents.submit({ agent: "main", prompt: "Thanks. And tomorrow?", session: "chat", kind: "prompt", trust: "owner" });
		await idle();
	},
};

const which = scenario === "all" ? Object.keys(SCENARIOS) : scenario.split(",");
const marks = [];
for (const name of which) {
	marks.push({ scenario: name, from: log.length + 1 });
	try {
		await SCENARIOS[name]();
	} catch (e) {
		marks.push({ scenario: name, error: String(e?.stack ?? e) });
	}
}
const events = pine.bus.query({ after: 0, limit: 1000 });
const taskList = pine.tasks.list({ limit: 1000 }).reverse();
await pine.stop();

// The outputs, in the recorder's format (proxy/README.md): chat requests under the trial, probes at the root.
const pathOf = (u) => new URL(u).pathname;
const trial = (u) => pathOf(u).match(/^\/r\/[^/]+(\/.*)$/)?.[1];
const line = (e, extra) => JSON.stringify({ seq: e.seq, ts: e.ts, method: e.method, ...extra, req_headers: Object.fromEntries(Object.entries(e.headers ?? {}).filter(([k]) => k.toLowerCase() !== "authorization")), req_text: e.body ?? "", status: e.status, resp_headers: {}, resp_text: e.resp_text ?? "" });
const rec = log.filter((e) => trial(e.url)).map((e) => line(e, { path: trial(e.url).replace(/^\/v1/, ""), url_path: trial(e.url) }));
const root = log.filter((e) => !trial(e.url) && !e.url.startsWith("http://127.0.0.1:9009")).map((e) => line(e, { path: pathOf(e.url), answered_by: "proxy" }));
fs.writeFileSync(path.join(work, "recording.jsonl"), rec.join("\n") + "\n");
fs.writeFileSync(path.join(work, "root.jsonl"), root.join("\n") + "\n");
// The world as the run's wrapper exports it (export-world.mjs): config, instruction files, events, decider exchanges.
const files = {};
for (const rel of ["pine.json", "models.json", "agents/main/agent.json", "AGENTS.md", "TOOLS.md", "USER.md", "agents/main/workspace/AGENTS.md", "agents/main/workspace/SOUL.md", "agents/main/workspace/TOOLS.md", "agents/main/workspace/MEMORY.md"]) {
	const f = path.join(home, rel);
	if (fs.existsSync(f)) files[rel] = fs.readFileSync(f, "utf8");
}
const world = { home, tz: process.env.TZ, sandbox: false, files, events, decider: decided, tasks: taskList };
fs.writeFileSync(path.join(work, "world.json"), JSON.stringify(world, null, 1));
fs.writeFileSync(path.join(work, "requests.json"), JSON.stringify({ marks, log }, null, 1));
fs.writeFileSync(path.join(work, "pine.log"), lines.join("\n"));
console.log(`${log.length} requests; marks ${JSON.stringify(marks)}`);
process.exit(0);
