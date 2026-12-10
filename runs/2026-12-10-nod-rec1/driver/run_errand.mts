// Mouseion's driver for one Nod 0.10.11 errand (runs/2026-12-10-nod-rec1/README.md).
//
//   node --import tsx run_errand.ts <scenario id> <out dir>
//
// It runs inside the server container (mouseion/nod-server:0.10.11) with Nod's source at $NOD (same path on the PC,
// so the Docker bind mounts Nod's code makes resolve there). Nod runs as a self-hosted owner runs it: the production
// adapters (`createDefaultAdapters(process.env)`: model service, curators, trust check, pi agent, workspace and
// browser containers) with the model set by Nod's own environment variables (LLM_PROVIDER=compatible,
// OPENAI_COMPATIBLE_BASE_URL, LLM_MODEL), and three replacements, all from Nod's own capability evals
// (evals/src/stack.ts does the same): the connected apps are the evals' stateful fakes (world/apps.ts) instead of
// Composio, messaging channels and speech are off. The errand is one of the evals' scenarios, played by the evals'
// scripted user (session.ts: messages, approvals); its world is the scenario's. No judge and no grading.
//
// Differences from evals/src/stack.ts (each because of the recording, decision 34 or the production path):
// - the adapters are production's, not the evals' hand-built ones (the evals' curators and decision model differ);
// - workspace and browser containers join the internal network $SBX_NET (no route out) and get --dns 0.0.0.0;
// - the database is a PostgreSQL container on that network ($PG_URL), one schema per errand, kept for the export;
// - the world log (world.jsonl): every call into the integrations port (Nod's own code ends there) with its result,
//   the scenario's messages and approvals, the clock at each user message; and an export at the end (export.json):
//   the database rows of the errand (messages, turns, turn events, approvals, model usage), pi's session files.
import { randomBytes, randomUUID } from 'node:crypto';
import { createRequire } from 'node:module';
import { appendFileSync, cpSync, existsSync, mkdirSync, writeFileSync } from 'node:fs';
import { mkdir, mkdtemp, realpath } from 'node:fs/promises';
import { join } from 'node:path';
import { pathToFileURL } from 'node:url';

const NOD = process.env.NOD!;
const [scenarioId, outDir] = process.argv.slice(2);
if (!NOD || !scenarioId || !outDir) throw new Error('usage: NOD=<src> run_errand.ts <scenario> <out dir>');
mkdirSync(outDir, { recursive: true });
const worldLog = join(outDir, 'world.jsonl');
const t0 = Date.now();
const log = (kind: string, data: Record<string, unknown>) =>
  appendFileSync(worldLog, JSON.stringify({ t: Date.now(), dt: Date.now() - t0, kind, ...data }, replacer) + '\n');
function replacer(_key: string, value: unknown) {
  if (value instanceof AbortSignal) return '[AbortSignal]';
  if (value instanceof Error) return { error: value.name, message: value.message };
  if (typeof value === 'function') return '[function]';
  if (Buffer.isBuffer(value)) return { buffer: value.toString('base64') };
  if (value instanceof Map) return { map: [...value.entries()] };
  if (value instanceof Set) return { set: [...value] };
  return value;
}
const load = <T>(path: string) => import(pathToFileURL(join(NOD, path)).href) as Promise<T>;
const require = createRequire(join(NOD, 'package.json'));
const pg = require('pg');
const { runProcess } = await load<any>('src/providers/process.ts');

// World log of the integrations port: every method, and the methods of the objects it returns (sessions).
function logged<T extends object>(target: T, path: string, depth = 0): T {
  return new Proxy(target, {
    get(object, key, receiver) {
      const value = Reflect.get(object, key, receiver);
      if (typeof value !== 'function' || typeof key === 'symbol') return value;
      return (...args: unknown[]) => {
        const name = `${path}.${key}`;
        const seq = ++calls;
        log('app-call', { seq, name, args });
        const done = (result: unknown) => {
          log('app-result', { seq, name, result });
          return result && typeof result === 'object' && depth < 2 && !Array.isArray(result)
            ? logged(result as object, `${name}()`, depth + 1)
            : result;
        };
        const fail = (error: unknown) => {
          log('app-error', { seq, name, error });
          throw error;
        };
        try {
          const result = value.apply(object, args);
          return result instanceof Promise ? result.then(done, fail) : done(result);
        } catch (error) {
          return fail(error);
        }
      };
    },
  });
}
let calls = 0;

const { scenarios } = await load<{ scenarios: any[] }>('evals/src/scenarios/index.ts');
const definition = scenarios.find((item) => item.id === scenarioId);
if (!definition) throw new Error(`Unknown scenario ${scenarioId}`);
const timeZone = definition.timeZone ?? 'Europe/Madrid';
const world = definition.world({ now: () => Date.now() });
if (world.sites && Object.keys(world.sites).length) throw new Error('Scenarios with websites are out of scope (text-only).');
if (definition.user?.persona) throw new Error('Scenarios with a model-voiced user are out of scope.');
log('scenario', { id: definition.id, title: definition.title, timeZone, user: definition.user, seconds: definition.seconds });

// Database: one schema per errand in the PostgreSQL container.
const suffix = randomUUID().replaceAll('-', '').slice(0, 12);
const schema = `rec_${suffix}`;
const bossSchema = `rec_boss_${suffix}`;
const admin = new pg.Pool({ connectionString: process.env.PG_URL, max: 2 });
await admin.query(`CREATE SCHEMA ${schema}`);
const database = new URL(process.env.PG_URL!);
database.searchParams.set('options', `-c search_path=${schema}`);

// Data root under the job folder (same path on the PC: the containers' bind mounts resolve there).
const directory = await realpath(await mkdtemp(join(outDir, 'nod-')));
const dataRoot = join(directory, '.local');
const workspaceRoot = join(dataRoot, 'workspaces');
const toolsRoot = join(directory, 'workspace-tools');
await mkdir(workspaceRoot, { recursive: true });
await mkdir(toolsRoot);
const port = 4310;
const container = `nod-workspace-${suffix}`;
const browserContainer = `nod-browser-${suffix}`;
Object.assign(process.env, {
  DATABASE_URL: database.href,
  PGBOSS_SCHEMA: bossSchema,
  PORT: String(port),
  NOD_PUBLIC_URL: `http://localhost:${port}`,
  NOD_DATA_ROOT: dataRoot,
  NODE_ENV: 'production',
  NOD_ENVIRONMENT: 'production',
  WORKSPACE_CONTAINER: container,
  BROWSER_CONTAINER: browserContainer,
  NOD_VAULT_KEY: randomBytes(32).toString('base64'), // as a self-host install sets it (deployment/self-host)
});
process.chdir(NOD);

const net = ['--network', process.env.SBX_NET!, '--dns', '0.0.0.0'];
const docker = async (args: string[]) => {
  const result = await runProcess('docker', args);
  if (result.exitCode) throw new Error(`docker ${args[0]} failed: ${result.stderr}`);
  return result;
};
const stopContainers = async () => {
  for (const name of [browserContainer, container]) await runProcess('docker', ['rm', '-f', name]).catch(() => {});
};
// The workspace (Nod's sandbox: every command the model runs) and the browser, with the evals' flags plus the network.
await docker(['run', '-d', '--name', container, ...net, '--init', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
  '--pids-limit', '4096', '--memory', '4g', '--cpus', '2', '--user', 'node',
  '--mount', `type=bind,source=${workspaceRoot},target=/workspace`, '--mount', `type=bind,source=${toolsRoot},target=/home/node`,
  '--tmpfs', '/tmp:size=268435456', process.env.NOD_WORKSPACE_IMAGE!, 'sleep', 'infinity']);
const worker = join(directory, 'browser-worker');
mkdirSync(join(worker, 'src', 'world'), { recursive: true });
for (const name of ['browser-worker.ts', 'fixture-proxy.ts'])
  cpSync(join(NOD, 'evals', 'src', 'world', name), join(worker, 'src', 'world', name));
await docker(['run', '-d', '--name', browserContainer, ...net, '--init', '--cap-drop', 'ALL', '--security-opt', 'no-new-privileges',
  '--read-only', '--pids-limit', '1024', '--memory', '2g', '--cpus', '2', '--shm-size', '256m', '--user', 'node',
  '--env', 'EVAL_SITE_HOSTS=unused.example.org', '--env', 'EVAL_SITE_UPSTREAM=http://127.0.0.1:9', '--env', 'EVAL_SITE_HERMETIC=1',
  '--mount', `type=bind,source=${worker},target=/app/evals,readonly`, '--mount', `type=bind,source=${join(NOD, 'src')},target=/app/src,readonly`,
  '--tmpfs', '/data:uid=1000,gid=1000,mode=700,size=536870912', '--tmpfs', '/tmp:size=268435456',
  '--tmpfs', '/home/node:uid=1000,gid=1000,mode=700,size=268435456',
  process.env.NOD_BROWSER_IMAGE!, 'node', '--import', 'tsx', '/app/evals/src/world/browser-worker.ts']);
for (let attempt = 0; ; attempt++) {
  const probe = await runProcess('docker', ['exec', browserContainer, 'node', '-e',
    'const s=require("node:net").connect("/data/control.sock");s.on("connect",()=>{s.end();process.exit(0)});s.on("error",()=>process.exit(1))']);
  if (probe.exitCode === 0) break;
  if (attempt > 60) throw new Error('The browser did not become ready.');
  await new Promise((done) => setTimeout(done, 500));
}

let exitCode = 0;
let application: any;
let pool: any;
try {
  const { createApplication, createDefaultAdapters } = await load<any>('src/server/composition.ts');
  ({ pool } = await load<any>('src/server/db.ts'));
  const { activeThread, resetThread } = await load<any>('src/server/thread.ts');
  const { waitingTurnSql } = await load<any>('src/server/turn-chain.ts');
  const { accessCookie, accessKey } = await load<any>('src/server/access.ts');
  const { ChannelSetupFailure } = await load<any>('src/ports/channel-settings.ts');
  const { createApps } = await load<any>('evals/src/world/apps.ts');
  const { createSession } = await load<any>('evals/src/session.ts');
  const { prepare } = await load<any>('evals/src/setup.ts');
  const owner = { name: 'Alex Rivera', email: 'alex.rivera@riveradesign.example' };
  const apps = world.apps ?? createApps(owner, {});
  const adapters = createDefaultAdapters(process.env);
  adapters.integrations = logged(apps.provider, 'integrations');
  // The model layer's two inputs from Nod's server (the cut, README): the agent port (system prompt, owner context,
  // the instruction texts handed to the session) and the curator ports (the side calls' instructions and input).
  for (const key of ['memoryCurator', 'recallCurator', 'trustCurator', 'classificationCurator', 'imageCurator', 'onboardingCurator'])
    if (adapters[key]) adapters[key] = logged(adapters[key], key);
  const agent = adapters.agent;
  let opens = 0;
  adapters.agent = {
    dispose: () => agent.dispose(),
    async open(options: any) {
      const open = ++opens;
      const { workspace, runTool, onEvent, shouldStop, readAudio, nextMessages, keepWarm, ...rest } = options;
      log('agent-open', { open, options: rest, tools: options.tools.map((tool: any) => ({ name: tool.name, eager: tool.eager, deferred: tool.deferred?.namespace, parallel: tool.parallel })), workspace: { path: workspace?.path, instructions: workspace?.instructions } });
      const session = await agent.open({
        ...options,
        ...(nextMessages ? { nextMessages: async (step: unknown) => { const messages = await nextMessages(step); log('agent-next', { open, step, messages }); return messages; } } : {}),
      });
      return new Proxy(session, {
        get(target, key, receiver) {
          const value = Reflect.get(target, key, receiver);
          if (key !== 'prompt' || typeof value !== 'function') return value;
          return (...args: unknown[]) => { log('agent-prompt', { open, args }); return value.apply(target, args); };
        },
      });
    },
  };
  delete adapters.integrationBrowser;
  adapters.messagingSetup = {
    verifier: { verify: async () => { throw new ChannelSetupFailure('invalid_input'); } },
    create: () => ({
      channels: (['telegram', 'whatsapp'] as const).map((id) => ({ id, status: 'disabled', missing: [], accountId: '', allowedSenderIds: [] })),
      receive: async () => ({ status: 404, body: { error: 'Channels are disabled.' } }),
      post: async () => { throw new Error('Channels are disabled.'); },
      close: async () => {},
    }),
  };
  adapters.speech = { id: 'disabled', configured: false, synthesize: async () => { throw new Error('Speech is disabled.'); } };
  log('adapters', { keys: Object.keys(adapters).sort(), model: adapters.model });
  application = await createApplication(adapters, { heartbeat: false });
  await application.app.listen({ host: '127.0.0.1', port });
  // The owner's effort setting (Models): high, as the round asks where the harness sets one.
  const selection = adapters.models.view().selection;
  if (selection && selection.effort !== 'high') await adapters.models.select({ ...selection, effort: 'high' });
  log('model', { selection: adapters.models.view().selection, efforts: adapters.models.view().connections.flatMap((c: any) => c.models.filter((m: any) => m.id === selection?.modelId).map((m: any) => m.efforts)) });
  const baseUrl = `http://localhost:${port}`;
  const cookie = `${accessCookie(port)}=${await accessKey(dataRoot)}`;
  const origin = new URL(baseUrl).origin;
  const stack: any = {
    request: (path: string, init: any = {}) => fetch(new URL(path, baseUrl), { ...init, headers: { ...init.headers, origin, cookie } }),
    origin: baseUrl, directory, container, pool, bossSchema, sessionRoot: join(dataRoot, 'sessions'),
    waiting: waitingTurnSql, observations: [], prompts: [],
    proactivity: {
      view: () => application.proactivity.view(),
      control: (input: unknown) => application.proactivity.control(input),
      async poll() { await pool.query('UPDATE proactive_sources SET next_poll=clock_timestamp()'); return application.proactivity.due(); },
    },
    async exec(command: string, timeoutMs = 120_000) {
      const result = await runProcess('docker', ['exec', '--user', 'node', '--workdir', '/workspace', container, 'bash', '-c', command], { timeoutMs });
      return { exitCode: result.exitCode ?? 1, output: result.stdout + result.stderr };
    },
    async resetConversation() { await resetThread((await activeThread()).id); },
    async event() { throw new Error('Background events are out of scope for rec1.'); },
    stop: async () => {},
  };
  await prepare(stack, world, timeZone);
  log('prepared', { timeZone });
  const session = createSession({ stack, user: definition.user, deadline: Date.now() + definition.seconds * 1000 * 3, world });
  for (const method of ['say', 'sayTogether'] as const) {
    const original = session[method].bind(session);
    (session as any)[method] = async (...args: any[]) => { log('user-says', { method, args }); return original(...args); };
  }
  let failure: string | undefined;
  try {
    await definition.play(session, world);
    await session.followUp();
    await session.settle();
  } catch (error) {
    failure = error instanceof Error ? error.message : String(error);
    exitCode = 2;
  }
  log('played', { failure, interactions: session.interactions, userMessages: session.userMessages });
  // Let background work after the reply (memory, titles) finish before the export.
  for (let i = 0; i < 120; i++) {
    const busy = await pool.query("SELECT 1 FROM turns WHERE status IN ('queued','running') LIMIT 1");
    if (!busy.rowCount) break;
    await new Promise((done) => setTimeout(done, 1000));
  }
  await new Promise((done) => setTimeout(done, 5000));
  const rows: Record<string, unknown> = {};
  const tables = (await pool.query("SELECT table_name FROM information_schema.tables WHERE table_schema=current_schema() ORDER BY 1")).rows.map((r: any) => r.table_name);
  for (const table of tables)
    if (!['model_connections', 'vault_items', 'secrets', 'credentials'].includes(table))
      rows[table] = (await pool.query(`SELECT to_jsonb(t) AS row FROM ${table} t`)).rows.map((r: any) => r.row);
  writeFileSync(join(outDir, 'export.json'), JSON.stringify({ rows, apps: { calls: apps.calls, writes: apps.writes } }, replacer, 1));
} catch (error) {
  log('driver-error', { error });
  exitCode = 1;
  console.error(error);
} finally {
  await Promise.race([application?.app.close().catch(() => {}), new Promise((done) => setTimeout(done, 15_000))]);
  if (existsSync(join(dataRoot, 'sessions'))) cpSync(join(dataRoot, 'sessions'), join(outDir, 'sessions'), { recursive: true });
  const logs = await runProcess('docker', ['logs', '--tail', '200', browserContainer]).catch(() => undefined);
  if (logs) writeFileSync(join(outDir, 'browser.log'), logs.stdout + logs.stderr);
  await stopContainers();
  await pool?.end().catch(() => {});
  if (!process.env.KEEP_SCHEMA)
    await admin.query(`DROP SCHEMA IF EXISTS ${bossSchema} CASCADE; DROP SCHEMA IF EXISTS ${schema} CASCADE`).catch(() => {});
  await admin.end().catch(() => {});
  log('end', { exitCode });
  process.exit(exitCode);
}
