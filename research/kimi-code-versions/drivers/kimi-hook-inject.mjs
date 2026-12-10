// Rebuild request K of a recorded Kimi run: on the first main-loop request, append the recorded
// assistant/tool messages of steps 1..K-1 to the messages Kimi built, then let prepareOpenAIRequest
// build the request. Tool messages are re-rendered from the recorded tool.result loop events with the
// rule of contextMemory/toolResultRender.ts (error status line, "Wall time" for the timed tools), as the
// context projector does at request time. No reply is processed.
import fs from 'node:fs';
const K = Number(process.env.INJECT_K);
const rows = fs.readFileSync(process.env.INJECT_WIRE, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l));
const msgs = rows.filter((r) => r.type === 'agent.message.appended').map((r) => r.message.message).filter((m) => m.role === 'assistant' || m.role === 'tool');
const results = new Map(); const names = new Map();
for (const r of rows) {
  if (r.type !== 'context.append_loop_event') continue;
  if (r.event.type === 'tool.call') names.set(r.event.toolCallId, r.event.name);
  if (r.event.type === 'tool.result') results.set(r.event.toolCallId, r.event.result);
}
const TIMED = new Set(['Agent', 'AgentSwarm', 'Bash', 'FetchURL', 'Glob', 'Grep', 'WebSearch']);
function render(id) {
  const res = results.get(id); const name = names.get(id);
  let text = typeof res.output === 'string' ? res.output : res.output.map((p) => p.text).join('');
  if (res.isError) text = text.length === 0 ? '<system>ERROR: Tool execution failed. Tool output is empty.</system>' : '<system>ERROR: Tool execution failed.</system>\n' + text;
  else if (text.trim().length === 0 || text.trim() === 'Tool output is empty.') text = '<system>Tool output is empty.</system>';
  if (TIMED.has(name) && res.durationMs !== undefined) text = `Wall time: ${(res.durationMs / 1000).toFixed(3)} seconds\n${text}`;
  if (res.note) text += '\n' + res.note;
  return text;
}
let done = false;
globalThis.__mouseionKimiHook = (input) => {
  if (done) return input;
  done = true;
  const out = [];
  let a = 0;
  for (const m of msgs) {
    if (m.role === 'assistant') { a++; if (a > K - 1) break; }
    const c = structuredClone(m);
    if (c.role === 'tool') c.content = [{ type: 'text', text: render(c.toolCallId) }];
    out.push(c);
  }
  return { ...input, messages: [...input.messages, ...out] };
};
