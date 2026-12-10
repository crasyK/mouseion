// Rebuild a compaction request: inject the recorded main history (up to before the
// final answer) into Qwen's chat, then call the chat's own tryCompress(force).
// COMPACT_COUNT: when set, pretend the provider reported that prompt token count
// (enables the cache-sharing form); unset gives the cold side-query form.
import fs from 'node:fs';
const rows = fs.readFileSync(process.env.INJECT_SESSION, 'utf8').split('\n').filter(Boolean).map((l) => JSON.parse(l));
const turns = rows.filter((r) => r.type === 'assistant' || r.type === 'tool_result');
let done = false;
globalThis.__mouseionChatHook = (chat, params, model, promptId) => {
  if (chat.isForkedChat || done) return;
  done = true;
  const msg = Array.isArray(params.message) ? params.message : [params.message];
  chat.addHistory({ role: 'user', parts: msg.map((p) => (typeof p === 'string' ? { text: p } : p)) });
  for (const t of turns.slice(0, -1)) chat.addHistory(structuredClone(t.message));
  if (process.env.COMPACT_COUNT) chat.setLastPromptTokenCount(Number(process.env.COMPACT_COUNT), false);
  chat.tryCompress(promptId + '-compact', true).then((r) => fs.appendFileSync(process.env.CAPTURE_OUT, JSON.stringify({ kind: 'hook-result', r }) + '\n')).catch((e) => fs.appendFileSync(process.env.CAPTURE_OUT, JSON.stringify({ kind: 'hook-error', e: String(e && e.stack) }) + '\n'));
  params.message = ['(hold)'];
};
